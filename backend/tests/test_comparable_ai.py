import json
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError

from app.comparable_ai import (
    AIEstimateOutOfRangeError,
    build_ai_response,
    build_graph_input,
)
from app.comparable_sales import ComparableEstimateRequest, estimate_from_comparables
from database import get_db_session
from main import app
from models import EvaluationRun


def make_sale(price: int, *, locality: str = "Baner") -> dict[str, Any]:
    return {
        "locality": locality,
        "property_type": "Apartment",
        "area_sqft": 1000,
        "sale_price_inr": price,
        "sold_on": date.today().isoformat(),
        "source_reference": "private source ref",
    }


def make_request() -> ComparableEstimateRequest:
    return ComparableEstimateRequest(
        locality="Baner",
        property_type="Apartment",
        size_sqft=1000,
        comparables=[
            make_sale(10_000_000),
            make_sale(11_000_000),
            make_sale(12_000_000),
        ],
    )


def make_graph_result(market_range: list[int] | None = None) -> dict[str, Any]:
    return {
        "final_valuation": {
            "currency": "INR",
            "is_safe_to_process": True,
            "refusal_reason": None,
            "market_value_range": market_range or [10_500_000, 11_500_000],
            "distress_value_range": [8_000_000, 9_000_000],
            "resale_potential_index": 70,
            "estimated_time_to_sell_days": [30, 60],
            "agent_confidence_score": 0.8,
            "oversight_audit_log": {
                "verified_drivers": ["size_sqft", "comparable_sales"],
                "flagged_risks": [],
                "hallucination_check": "passed",
                "prompt_injection_detected": False,
                "bias_or_unsubstantiated_premium_flagged": False,
            },
        },
        "actor_reasoning": "The estimate is supported by the matched sale prices.",
    }


def test_graph_input_contains_only_matched_sale_facts() -> None:
    request = make_request()
    evidence = estimate_from_comparables(request)

    graph_input = build_graph_input(request, evidence)
    serialized = json.dumps(graph_input)

    assert len(graph_input["comparable_evidence"]["matched_sales"]) == 3
    assert graph_input["comparable_evidence"]["supported_range_inr"] == [10_500_000, 11_500_000]
    assert "private source ref" not in serialized
    assert "source_reference" not in serialized


def test_langgraph_response_uses_graph_range_and_reasoning() -> None:
    evidence = estimate_from_comparables(make_request())

    result = build_ai_response(evidence, make_graph_result())

    assert result.status == "estimated"
    assert result.estimate_inr == 11_000_000
    assert result.range_inr == [10_500_000, 11_500_000]
    assert result.ai_reasoning == "The estimate is supported by the matched sale prices."
    assert result.ai_confidence == 0.8
    assert result.ai_engine == "langgraph"


def test_langgraph_response_rejects_range_outside_matched_sales() -> None:
    evidence = estimate_from_comparables(make_request())

    with pytest.raises(AIEstimateOutOfRangeError, match="outside"):
        build_ai_response(evidence, make_graph_result([9_000_000, 12_000_000]))


class RecordingSession:
    def __init__(self) -> None:
        self.runs: list[EvaluationRun] = []

    def add(self, instance: EvaluationRun) -> None:
        self.runs.append(instance)

    async def commit(self) -> None:
        return None

    async def refresh(self, instance: EvaluationRun) -> None:
        instance.id = instance.id or uuid4()
        instance.created_at = instance.created_at or datetime.now(UTC)

    async def rollback(self) -> None:
        return None


@pytest.mark.asyncio
async def test_ai_endpoint_runs_langgraph_and_persists_to_database(monkeypatch) -> None:
    import main

    session = RecordingSession()

    async def override_session():
        yield session

    async def fake_graph(property_data: dict[str, Any]) -> dict[str, Any]:
        assert property_data["comparable_evidence"]["matched_sales"]
        return make_graph_result()

    monkeypatch.setattr(main, "run_graph_with_trace", fake_graph)
    monkeypatch.setattr(main.settings, "gemini_api_key", "test-key")
    app.dependency_overrides[get_db_session] = override_session
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/v1/ai-comparable-estimates",
                json=make_request().model_dump(mode="json"),
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["ai_engine"] == "langgraph"
    assert response.json()["workflow_run_id"]
    assert len(session.runs) == 1
    assert session.runs[0].status == "completed"
    assert session.runs[0].output["market_value_range"] == [10_500_000, 11_500_000]
    assert "source_reference" not in json.dumps(session.runs[0].input)


@pytest.mark.asyncio
async def test_ai_endpoint_reports_unavailable_database(monkeypatch) -> None:
    import main

    class UnavailableSession(RecordingSession):
        async def commit(self) -> None:
            raise OperationalError("commit", {}, RuntimeError("database unavailable"))

    async def override_session():
        yield UnavailableSession()

    monkeypatch.setattr(main.settings, "gemini_api_key", "test-key")
    app.dependency_overrides[get_db_session] = override_session
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/v1/ai-comparable-estimates",
                json=make_request().model_dump(mode="json"),
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert "PostgreSQL database" in response.json()["detail"]
