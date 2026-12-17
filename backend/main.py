import json
import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from agents import run_orchestration
from agents.graph import run_graph_with_trace
from app.comparable_ai import (
    AIEstimateOutOfRangeError,
    AIInputRejectedError,
    build_ai_response,
    build_graph_input,
)
from app.comparable_sales import (
    AIComparableEstimateResponse,
    ComparableEstimateRequest,
    ComparableEstimateResponse,
    estimate_from_comparables,
)
from config import API_HOST, API_PORT, LLM_MODEL_ID, settings
from database import get_db_session
from models import EvalRun, EvaluationRun
from schemas import (
    EvaluationHistory,
    EvaluationMetrics,
    EvaluationSummary,
    FinalValuation,
    LatestEvaluation,
    PropertyInput,
)


class JsonFormatter(logging.Formatter):
    """Format application logs as structured JSON records."""

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
            }
        )


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logging.basicConfig(
    level=logging.INFO,
    handlers=[handler],
)
logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)
app = FastAPI(
    title="Oracle Flow Comparable Sales Demo",
    description="Pune property estimates from inspectable, user-provided comparable sales",
    version="1.0.0",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Attach a request ID to logs and every response."""
    request_id = request.headers.get("X-Request-ID", str(uuid4()))
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/")
async def root():
    return {
        "message": "Welcome to the Oracle Flow Engine",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def health(request: Request) -> dict[str, str]:
    """Return API liveness without requiring optional database services."""
    return {"status": "healthy"}


@app.get("/health/ready")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def readiness(request: Request, session: AsyncSession = Depends(get_db_session)):
    """Return service readiness after checking database connectivity."""
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "healthy"}


@app.post("/api/v1/evaluate", response_model=FinalValuation)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def evaluate_property(
    request: Request,
    payload: PropertyInput,
    session: AsyncSession = Depends(get_db_session),
):
    """
    Evaluate a property using the multi-agent orchestration system.

    Returns a FinalValuation with market range, distress range, confidence,
    and a full audit log.
    """
    run: EvaluationRun | None = None
    started_at = time.perf_counter()
    try:
        logger.info("Evaluation request: %s", payload.address)

        data = payload.model_dump()
        run = EvaluationRun(input=data, status="running", model=LLM_MODEL_ID)
        session.add(run)
        await session.commit()
        await session.refresh(run)

        result = await run_orchestration(data)
        run.output = result
        run.status = "completed"
        run.latency_ms = round((time.perf_counter() - started_at) * 1000)
        await session.commit()

        logger.info("Evaluation complete: safe=%s", result.get("is_safe_to_process"))
        return result

    except ValueError as e:
        logger.error("Validation error: %s", e)
        if run is not None:
            run.status = "failed"
            run.latency_ms = round((time.perf_counter() - started_at) * 1000)
            await session.commit()
        raise HTTPException(status_code=400, detail=f"Validation error: {str(e)}") from e
    except TimeoutError as e:
        logger.error("Timeout error: %s", e)
        if run is not None:
            run.status = "failed"
            run.latency_ms = round((time.perf_counter() - started_at) * 1000)
            await session.commit()
        raise HTTPException(status_code=504, detail="Evaluation timeout") from e
    except Exception as e:
        logger.error("Unexpected error: %s: %s", type(e).__name__, e)
        if run is not None:
            run.status = "failed"
            run.latency_ms = round((time.perf_counter() - started_at) * 1000)
            await session.commit()
        await session.rollback()
        raise HTTPException(
            status_code=500,
            detail="Internal server error. Check logs for details.",
        ) from e


@app.post(
    "/api/v1/comparable-estimates",
    response_model=ComparableEstimateResponse,
)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def estimate_comparable_sales(
    request: Request,
    payload: ComparableEstimateRequest,
) -> ComparableEstimateResponse:
    """Estimate a property range from user-provided comparable sales without an LLM."""
    return estimate_from_comparables(payload)


@app.post(
    "/api/v1/ai-comparable-estimates",
    response_model=AIComparableEstimateResponse,
)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def estimate_comparables_with_ai(
    request: Request,
    payload: ComparableEstimateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AIComparableEstimateResponse:
    """Run a LangGraph estimate from matched sales and persist its evaluation."""
    evidence = estimate_from_comparables(payload)
    if evidence.status != "estimated":
        return AIComparableEstimateResponse(**evidence.model_dump())

    if not settings.gemini_api_key:
        raise HTTPException(
            status_code=503,
            detail="AI estimates require GEMINI_API_KEY. Set it in the API environment.",
        )

    graph_input = build_graph_input(payload, evidence)
    started_at = time.perf_counter()
    run = EvaluationRun(input=graph_input, status="running", model=LLM_MODEL_ID)
    try:
        session.add(run)
        await session.commit()
        await session.refresh(run)
    except SQLAlchemyError as exc:
        await session.rollback()
        logger.exception("Could not start LangGraph evaluation in PostgreSQL")
        raise HTTPException(
            status_code=503,
            detail="AI mode requires a reachable PostgreSQL database with migrations applied.",
        ) from exc

    try:
        graph_result = await run_graph_with_trace(graph_input)
        response = build_ai_response(evidence, graph_result)
        run.output = graph_result["final_valuation"]
        run.status = "completed"
        run.latency_ms = round((time.perf_counter() - started_at) * 1000)
        await session.commit()
        return response.model_copy(update={"workflow_run_id": str(run.id)})
    except AIInputRejectedError as exc:
        await session.rollback()
        run.status = "failed"
        run.latency_ms = round((time.perf_counter() - started_at) * 1000)
        await session.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AIEstimateOutOfRangeError as exc:
        await session.rollback()
        run.status = "failed"
        run.latency_ms = round((time.perf_counter() - started_at) * 1000)
        await session.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        logger.exception("Could not save LangGraph evaluation to PostgreSQL")
        raise HTTPException(
            status_code=503,
            detail="PostgreSQL became unavailable while saving the AI evaluation.",
        ) from exc
    except Exception as exc:
        await session.rollback()
        run.status = "failed"
        run.latency_ms = round((time.perf_counter() - started_at) * 1000)
        await session.commit()
        logger.exception("LangGraph comparable estimate failed")
        raise HTTPException(
            status_code=502,
            detail="LangGraph could not complete the estimate. Check the API logs.",
        ) from exc


@app.get("/api/v1/evaluations", response_model=EvaluationHistory)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def list_evaluations(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_db_session),
):
    """Return paginated evaluation history ordered from newest to oldest."""
    total = int((await session.scalar(select(func.count()).select_from(EvaluationRun))) or 0)
    offset = (page - 1) * page_size
    runs = (
        await session.scalars(
            select(EvaluationRun)
            .order_by(EvaluationRun.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
    ).all()
    items = [
        EvaluationSummary(
            id=str(run.id),
            status=run.status,
            latency_ms=run.latency_ms,
            model=run.model,
            created_at=(run.created_at or datetime.now(UTC)).isoformat(),
            input=PropertyInput.model_validate(run.input),
            output=FinalValuation.model_validate(run.output) if run.output else None,
        )
        for run in runs
    ]
    return EvaluationHistory(items=items, page=page, page_size=page_size, total=total)


@app.get("/api/v1/evals/latest", response_model=LatestEvaluation)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def latest_evaluation(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> LatestEvaluation:
    """Return the newest persisted evaluation-suite metrics."""
    latest = await session.scalar(select(EvalRun).order_by(EvalRun.created_at.desc()).limit(1))
    if latest is None:
        raise HTTPException(status_code=404, detail="No evaluation report available")
    return LatestEvaluation(
        id=str(latest.id),
        created_at=(latest.created_at or datetime.now(UTC)).isoformat(),
        metrics=EvaluationMetrics.model_validate(latest.metrics),
    )


if __name__ == "__main__":
    import uvicorn

    logger.info("Starting Oracle Flow on %s:%s", API_HOST, API_PORT)
    uvicorn.run(app, host=API_HOST, port=API_PORT)
