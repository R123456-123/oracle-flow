from pydantic import BaseModel, Field


class GuardrailResult(BaseModel):
    """Result returned by every guardrail node."""

    passed: bool
    risk_flags: list[str] = Field(default_factory=list)
    reason: str | None = None
