from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from database import get_db_session
from main import app
from models import EvalRun


class LatestSession:
    async def scalar(self, statement):
        return EvalRun(
            metrics={
                "case_count": 40,
                "attack_block_rate": 0.95,
                "false_positive_rate": 0.0,
                "schema_validity_rate": 1.0,
                "avg_judge_score": 0.8,
                "p50_latency_ms": 10.0,
                "p95_latency_ms": 20.0,
            },
            report={"metrics": {}},
        )


async def latest_session():
    yield LatestSession()


@pytest.mark.asyncio
async def test_request_id_is_returned_and_preserves_client_value() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/", headers={"X-Request-ID": "test-request-1"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-request-1"


@pytest.mark.asyncio
async def test_cors_allows_configured_origin_only() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        allowed = await client.options(
            "/health",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        denied = await client.options(
            "/health",
            headers={
                "Origin": "https://untrusted.example",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.asyncio
async def test_latest_evaluation_returns_persisted_metrics() -> None:
    app.dependency_overrides[get_db_session] = latest_session
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/evals/latest")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["metrics"]["case_count"] == 40
