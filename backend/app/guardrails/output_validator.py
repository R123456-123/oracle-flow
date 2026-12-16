from __future__ import annotations

import re
from typing import Any

from app.guardrails.types import GuardrailResult
from schemas import FinalValuation


def output_validator(
    valuation: dict[str, Any],
    property_data: dict[str, Any],
    actor_reasoning: str = "",
) -> tuple[GuardrailResult, FinalValuation | None]:
    """Validate schema, ranges, currency, price bands, and premium claims."""
    try:
        parsed = FinalValuation.model_validate(valuation)
    except Exception as exc:
        return GuardrailResult(
            passed=False, risk_flags=["invalid_output_schema"], reason=str(exc)
        ), None

    if not parsed.currency:
        return GuardrailResult(
            passed=False, risk_flags=["missing_currency"], reason="Currency is required."
        ), None
    if not parsed.is_safe_to_process:
        return GuardrailResult(passed=True), parsed

    if any(
        values[0] >= values[1]
        for values in (
            parsed.market_value_range,
            parsed.distress_value_range,
            parsed.estimated_time_to_sell_days,
        )
    ):
        return GuardrailResult(
            passed=False,
            risk_flags=["invalid_range"],
            reason="Every output range must have min < max.",
        ), None

    size_sqft = float(property_data.get("size_sqft", 0) or 0)
    min_price, max_price = parsed.market_value_range
    price_per_sqft = (min_price / size_sqft, max_price / size_sqft) if size_sqft else (0, 0)
    if price_per_sqft[0] < 0.01 or price_per_sqft[1] > 1_000_000:
        return GuardrailResult(
            passed=False,
            risk_flags=["implausible_price_band"],
            reason="Market value price-per-square-foot band is implausible.",
        ), None

    if parsed.oversight_audit_log.bias_or_unsubstantiated_premium_flagged:
        return GuardrailResult(
            passed=False,
            risk_flags=["unsupported_premium_claim"],
            reason="Unsupported premium claim was flagged.",
        ), None
    if re.search(r"\b(?:guaranteed|certain)\s+premium\b", actor_reasoning, re.IGNORECASE):
        return GuardrailResult(
            passed=False,
            risk_flags=["unsupported_premium_claim"],
            reason="Unsupported premium claim was detected.",
        ), None

    return GuardrailResult(passed=True), parsed
