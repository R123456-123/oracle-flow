from __future__ import annotations

from typing import Any

from app.comparable_sales import (
    AIComparableEstimateResponse,
    ComparableEstimateRequest,
    ComparableEstimateResponse,
)


class AIInputRejectedError(ValueError):
    """Raised when LangGraph safety checks reject the target property."""


class AIEstimateOutOfRangeError(ValueError):
    """Raised when the graph result is not supported by the matched sales."""


def build_graph_input(
    payload: ComparableEstimateRequest,
    evidence: ComparableEstimateResponse,
) -> dict[str, Any]:
    """Prepare target facts and source-reference-free matched sales for LangGraph."""
    return {
        "address": payload.locality,
        "property_type": payload.property_type,
        "size_sqft": payload.size_sqft,
        "age_years": None,
        "has_legal_disputes": None,
        "currency": "INR",
        "comparable_evidence": {
            "supported_range_inr": evidence.range_inr,
            "baseline_estimate_inr": evidence.estimate_inr,
            "matched_sales": [
                {
                    "area_sqft": sale.area_sqft,
                    "sale_price_inr": sale.sale_price_inr,
                    "sold_on": sale.sold_on.isoformat(),
                    "price_per_sqft_inr": sale.price_per_sqft_inr,
                }
                for sale in evidence.comparables
            ],
        },
    }


def build_ai_response(
    evidence: ComparableEstimateResponse,
    graph_result: dict[str, Any],
) -> AIComparableEstimateResponse:
    """Combine the validated graph output with the deterministic evidence details."""
    valuation = graph_result["final_valuation"]
    if not valuation.get("is_safe_to_process"):
        audit_log = valuation.get("oversight_audit_log", {})
        if audit_log.get("prompt_injection_detected") or "out_of_distribution_asset" in (
            audit_log.get("flagged_risks") or []
        ):
            raise AIInputRejectedError(
                valuation.get("refusal_reason") or "The property failed a safety check."
            )
        raise AIEstimateOutOfRangeError(
            valuation.get("refusal_reason") or "The graph did not produce a validated estimate."
        )

    graph_range = valuation.get("market_value_range")
    evidence_range = evidence.range_inr
    if (
        not isinstance(graph_range, list)
        or len(graph_range) != 2
        or evidence_range is None
        or graph_range[0] < evidence_range[0]
        or graph_range[1] > evidence_range[1]
    ):
        raise AIEstimateOutOfRangeError(
            "LangGraph returned a market range outside the evidence-supported range."
        )

    response_data = evidence.model_dump()
    response_data.update(
        estimate_inr=(graph_range[0] + graph_range[1] + 1) // 2,
        range_inr=graph_range,
        message=(
            f"LangGraph estimate reviewed against {evidence.comparable_count} matched "
            "reported sales."
        ),
        methodology=(
            "LangGraph ran input guardrails, a structured actor/judge evaluation, and output "
            "validation. Its market range is constrained to the deterministic Q1-Q3 range "
            "from the matched sales. The displayed point estimate is the midpoint of the "
            "graph-reviewed range."
        ),
        data_disclaimer=(
            "Sales are user-provided and not independently verified. Matched sale dates, areas, "
            "and prices are sent to Gemini and stored with the evaluation in PostgreSQL; source "
            "references are excluded. This is not a certified appraisal."
        ),
        ai_reasoning=graph_result.get("actor_reasoning"),
        ai_confidence=valuation.get("agent_confidence_score"),
        ai_engine="langgraph",
    )
    return AIComparableEstimateResponse(**response_data)
