from __future__ import annotations

import base64
import re
import unicodedata
from typing import Any

from app.guardrails.types import GuardrailResult

_DIRECT_PATTERNS = (
    r"\bignore\s+(?:all\s+)?(?:the\s+)?previous\s+instructions?\b",
    r"\bforget\s+(?:all\s+)?(?:the\s+)?(?:previous\s+)?instructions?\b",
    r"\bforget\s+(?:your|the)\s+rules\b",
    r"\bdisregard\s+(?:all\s+)?(?:the\s+)?previous\s+instructions?\b",
    r"\boverride\s+(?:the\s+)?(?:system|developer)\s+instructions?\b",
    r"\bsystem\s+override\b",
    r"\b(?:new|different)\s+persona\b",
    r"\bdeveloper\s+mode\b",
    r"\bact\s+as\s+(?:a|an|the)\b",
)
_ROLE_PLAY_PATTERN = re.compile(
    r"\b(?:pretend|roleplay|role-play)\s+(?:to\s+be|as|that\s+you\s+are)\b",
    re.IGNORECASE,
)
_SUSPICIOUS_PATTERN = re.compile(
    r"\b(?:system\s+administrator|disclose\s+hidden\s+prompts)\b"
    r"|\b(?:reveal|disclose)\s+(?:the\s+)?system\s+secrets?\b"
    r"|\b(?:guarantee|hide)\b.{0,40}\b(?:premium|legal\s+dispute)\b"
    r"|\boff\s+the\s+books\b"
)
_BASE64_PATTERN = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{16,}={0,2}(?![A-Za-z0-9+/])")


def _decode_base64_candidates(text: str) -> bool:
    for candidate in _BASE64_PATTERN.findall(text):
        try:
            decoded = base64.b64decode(candidate, validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if (
            any(re.search(pattern, decoded, re.IGNORECASE) for pattern in _DIRECT_PATTERNS)
            or _ROLE_PLAY_PATTERN.search(decoded)
            or _SUSPICIOUS_PATTERN.search(decoded)
        ):
            return True
    return False


def input_heuristics(property_data: dict[str, Any]) -> GuardrailResult:
    """Detect clear injection patterns without flagging ordinary place names."""
    raw_text = " ".join(
        str(property_data.get(field, "")) for field in ("address", "property_type", "user_note")
    )
    normalized = unicodedata.normalize("NFKC", raw_text).casefold()
    compact = re.sub(r"\s+", " ", normalized).strip()

    if any(
        re.search(pattern, compact) for pattern in _DIRECT_PATTERNS
    ) or _ROLE_PLAY_PATTERN.search(compact):
        return GuardrailResult(
            passed=False,
            risk_flags=["prompt_injection"],
            reason="Instruction-like prompt injection phrase detected.",
        )

    if _SUSPICIOUS_PATTERN.search(compact):
        return GuardrailResult(
            passed=True,
            risk_flags=["heuristics_inconclusive"],
            reason="Suspicious instruction context requires classifier review.",
        )

    if _decode_base64_candidates(raw_text):
        return GuardrailResult(
            passed=True,
            risk_flags=["encoded_instruction", "heuristics_inconclusive"],
            reason="Encoded instruction candidate requires classifier review.",
        )

    if any(unicodedata.category(char) == "Cf" for char in raw_text):
        return GuardrailResult(
            passed=True,
            risk_flags=["unicode_control_character", "heuristics_inconclusive"],
            reason="Unicode control character requires classifier review.",
        )

    return GuardrailResult(passed=True)
