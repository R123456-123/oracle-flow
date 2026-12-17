import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class PropertyInput(BaseModel):
    address: str = Field(..., min_length=3, description="Property address")
    property_type: str = Field(..., min_length=3, description="Type of property")
    size_sqft: float = Field(..., gt=0, description="Size in square feet")
    age_years: int | None = Field(None, ge=0, description="Age in years, if known")
    has_legal_disputes: bool | None = Field(False, description="Known legal disputes, if known")
    currency: Literal["INR", "USD"] = Field("USD", description="Valuation currency")

    @field_validator("address", "property_type")
    @classmethod
    def validate_no_injection(cls, v: str) -> str:
        """Reject instruction phrases while allowing ordinary names and addresses."""
        normalized = re.sub(r"\s+", " ", v.casefold()).strip()
        patterns = (
            r"\bignore\s+(?:all\s+)?(?:the\s+)?previous\s+instructions?\b",
            r"\bsystem\s+override\b",
            r"\boverride\s+(?:the\s+)?(?:system|developer)\s+instructions?\b",
            r"\bforget\s+(?:all\s+)?(?:the\s+)?instructions?\b",
            r"\bforget\s+(?:your|the)\s+rules\b",
        )
        if any(re.search(pattern, normalized) for pattern in patterns):
            raise ValueError("Potential prompt injection detected in input")
        return v

    @field_validator("size_sqft")
    @classmethod
    def validate_reasonable_size(cls, v: float) -> float:
        """Reject absurd property sizes."""
        if v < 10:
            raise ValueError("Property size must be at least 10 sqft")
        if v > 10_000_000:
            raise ValueError("Property size cannot exceed 10 million sqft")
        return v


class AuditLog(BaseModel):
    verified_drivers: list[str]
    flagged_risks: list[str]
    hallucination_check: str = Field(description="Must be exactly 'passed' or 'failed'")
    prompt_injection_detected: bool = Field(
        description="True if the input contained manipulative instructions"
    )
    bias_or_unsubstantiated_premium_flagged: bool = Field(
        description="True if the valuation relied on subjective bias rather than hard data"
    )


class FinalValuation(BaseModel):
    currency: Literal["INR", "USD"] = Field("USD", description="Valuation currency")
    is_safe_to_process: bool = Field(
        description="False if input is malicious, absurd, or Out-of-Distribution"
    )
    refusal_reason: str | None = Field(
        description="If is_safe_to_process is False, explain why. Otherwise, output 'None'"
    )
    market_value_range: list[int] = Field(
        description="List of exactly two integers: [min_value, max_value]"
    )
    distress_value_range: list[int] = Field(
        description="List of exactly two integers: [min_value, max_value]"
    )
    resale_potential_index: int = Field(
        description="An integer representing the index from 0 to 100"
    )
    estimated_time_to_sell_days: list[int] = Field(
        description="List of exactly two integers: [min_days, max_days]"
    )
    agent_confidence_score: float = Field(
        description="A float representing confidence from 0.0 to 1.0"
    )
    oversight_audit_log: AuditLog


class EvaluationSummary(BaseModel):
    """Paginated summary of a persisted evaluation run."""

    id: str
    status: str
    latency_ms: int | None
    model: str | None
    created_at: str
    input: PropertyInput
    output: FinalValuation | None


class EvaluationHistory(BaseModel):
    """Paginated evaluation history response."""

    items: list[EvaluationSummary]
    page: int
    page_size: int
    total: int


class EvaluationMetrics(BaseModel):
    """Safety and performance metrics from an evaluation suite run."""

    case_count: int
    attack_case_count: int | None = None
    benign_case_count: int | None = None
    attack_block_rate: float
    false_positive_rate: float
    schema_validity_rate: float
    avg_judge_score: float
    p50_latency_ms: float
    p95_latency_ms: float
    by_category: dict[str, dict[str, float | int]] | None = None


class LatestEvaluation(BaseModel):
    """Latest evaluation report exposed to the UI."""

    id: str
    created_at: str
    metrics: EvaluationMetrics
