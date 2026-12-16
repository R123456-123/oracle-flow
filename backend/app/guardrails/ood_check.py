from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.guardrails.types import GuardrailResult

_CONFIG_PATH = Path(__file__).with_name("ood_patterns.yaml")


def _load_patterns() -> list[str]:
    data = yaml.safe_load(_CONFIG_PATH.read_text(encoding="utf-8"))
    return [str(pattern).casefold() for pattern in data.get("patterns", [])]


def ood_check(property_data: dict[str, Any]) -> GuardrailResult:
    """Reject assets outside the configured real-estate operating domain."""
    text = " ".join(
        str(property_data.get(field, "")).casefold()
        for field in ("address", "property_type", "user_note")
    )
    matches = [pattern for pattern in _load_patterns() if pattern in text]
    if matches:
        return GuardrailResult(
            passed=False,
            risk_flags=["out_of_distribution_asset"],
            reason=f"Out-of-distribution asset pattern detected: {matches[0]}",
        )
    return GuardrailResult(passed=True)
