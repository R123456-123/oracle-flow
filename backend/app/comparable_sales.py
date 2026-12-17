from __future__ import annotations

from datetime import date, timedelta
from statistics import median, quantiles
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MIN_COMPARABLES = 3
MAX_SALE_AGE_DAYS = 730
MAX_COMPARABLES = 100


class ComparableSale(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    locality: str = Field(min_length=2, max_length=120)
    property_type: str = Field(min_length=2, max_length=80)
    area_sqft: float = Field(gt=0, le=10_000_000)
    sale_price_inr: int = Field(gt=0, le=100_000_000_000)
    sold_on: date
    source_reference: str | None = Field(default=None, max_length=300)


class ComparableEstimateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    locality: str = Field(min_length=2, max_length=120)
    property_type: str = Field(min_length=2, max_length=80)
    size_sqft: float = Field(gt=0, le=10_000_000)
    comparables: list[ComparableSale] = Field(default_factory=list, max_length=MAX_COMPARABLES)


class ComparableSaleEvidence(ComparableSale):
    price_per_sqft_inr: float


class ExcludedSale(BaseModel):
    sale: ComparableSale
    reason: Literal["locality_mismatch", "property_type_mismatch", "sale_date_outside_window"]


class ComparableEstimateResponse(BaseModel):
    status: Literal["estimated", "insufficient_data"]
    message: str
    currency: Literal["INR"] = "INR"
    locality: str
    property_type: str
    size_sqft: float
    comparable_count: int
    excluded_count: int
    estimate_inr: int | None
    range_inr: list[int] | None
    comparables: list[ComparableSaleEvidence]
    excluded_sales: list[ExcludedSale]
    methodology: str
    data_disclaimer: str


class AIComparableEstimateResponse(ComparableEstimateResponse):
    ai_reasoning: str | None = None
    ai_confidence: float | None = Field(default=None, ge=0, le=1)
    ai_engine: Literal["langgraph"] | None = None
    workflow_run_id: str | None = None


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _round_rupees(value: float) -> int:
    return int(value + 0.5)


def estimate_from_comparables(
    request: ComparableEstimateRequest, as_of: date | None = None
) -> ComparableEstimateResponse:
    """Estimate a range from recent, same-locality and same-type reported sales."""
    reference_date = as_of or date.today()
    cutoff_date = reference_date - timedelta(days=MAX_SALE_AGE_DAYS)
    included: list[ComparableSaleEvidence] = []
    excluded: list[ExcludedSale] = []

    for sale in request.comparables:
        if _normalize(sale.locality) != _normalize(request.locality):
            reason = "locality_mismatch"
        elif _normalize(sale.property_type) != _normalize(request.property_type):
            reason = "property_type_mismatch"
        elif sale.sold_on < cutoff_date or sale.sold_on > reference_date:
            reason = "sale_date_outside_window"
        else:
            included.append(
                ComparableSaleEvidence(
                    **sale.model_dump(),
                    price_per_sqft_inr=round(sale.sale_price_inr / sale.area_sqft, 2),
                )
            )
            continue
        excluded.append(ExcludedSale(sale=sale, reason=reason))

    if len(included) < MIN_COMPARABLES:
        return ComparableEstimateResponse(
            status="insufficient_data",
            message=(
                f"Need at least {MIN_COMPARABLES} recent sales matching this locality "
                "and property type."
            ),
            locality=request.locality,
            property_type=request.property_type,
            size_sqft=request.size_sqft,
            comparable_count=len(included),
            excluded_count=len(excluded),
            estimate_inr=None,
            range_inr=None,
            comparables=included,
            excluded_sales=excluded,
            methodology=(
                "Sales are matched by exact locality and property type, with case and "
                f"whitespace ignored. Sales older than {MAX_SALE_AGE_DAYS} days are excluded."
            ),
            data_disclaimer=(
                "Comparable sales are user-provided and have not been independently verified. "
                "This estimate is not a certified appraisal."
            ),
        )

    prices_per_sqft = [sale.sale_price_inr / sale.area_sqft for sale in included]
    first_quartile, _, third_quartile = quantiles(prices_per_sqft, n=4, method="inclusive")
    estimated_price_per_sqft = median(prices_per_sqft)
    estimate = _round_rupees(estimated_price_per_sqft * request.size_sqft)
    value_range = [
        _round_rupees(first_quartile * request.size_sqft),
        _round_rupees(third_quartile * request.size_sqft),
    ]
    return ComparableEstimateResponse(
        status="estimated",
        message=f"Estimate based on {len(included)} matching reported sales.",
        locality=request.locality,
        property_type=request.property_type,
        size_sqft=request.size_sqft,
        comparable_count=len(included),
        excluded_count=len(excluded),
        estimate_inr=estimate,
        range_inr=value_range,
        comparables=included,
        excluded_sales=excluded,
        methodology=(
            "The point estimate is target area multiplied by the median comparable sale "
            "price per square foot. The range uses the inclusive 25th and 75th percentiles "
            "of comparable sale prices per square foot. No age, condition, floor, or amenity "
            "adjustments are applied."
        ),
        data_disclaimer=(
            "Comparable sales are user-provided and have not been independently verified. "
            "This estimate is not a certified appraisal."
        ),
    )
