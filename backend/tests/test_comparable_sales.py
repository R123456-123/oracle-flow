from datetime import date

import pytest
from pydantic import ValidationError

from app.comparable_sales import (
    ComparableEstimateRequest,
    estimate_from_comparables,
)


def make_sale(
    *,
    locality: str = "Baner",
    property_type: str = "Apartment",
    area_sqft: float = 1000,
    sale_price_inr: int = 10_000_000,
    sold_on: date = date(2026, 6, 1),
) -> dict:
    return {
        "locality": locality,
        "property_type": property_type,
        "area_sqft": area_sqft,
        "sale_price_inr": sale_price_inr,
        "sold_on": sold_on.isoformat(),
        "source_reference": "Public register row 1",
    }


def test_estimate_uses_median_and_interquartile_price_per_sqft() -> None:
    request = ComparableEstimateRequest(
        locality="Baner",
        property_type="Apartment",
        size_sqft=1000,
        comparables=[
            make_sale(sale_price_inr=10_000_000),
            make_sale(sale_price_inr=20_000_000),
            make_sale(sale_price_inr=30_000_000),
            make_sale(sale_price_inr=40_000_000),
        ],
    )

    result = estimate_from_comparables(request, as_of=date(2026, 12, 1))

    assert result.status == "estimated"
    assert result.estimate_inr == 25_000_000
    assert result.range_inr == [17_500_000, 32_500_000]
    assert result.comparable_count == 4
    assert result.currency == "INR"


def test_estimate_excludes_nonmatching_and_stale_sales() -> None:
    request = ComparableEstimateRequest(
        locality="Baner",
        property_type="Apartment",
        size_sqft=1000,
        comparables=[
            make_sale(sale_price_inr=10_000_000),
            make_sale(sale_price_inr=11_000_000),
            make_sale(sale_price_inr=12_000_000),
            make_sale(locality="Kothrud"),
            make_sale(property_type="Villa"),
            make_sale(sold_on=date(2023, 1, 1)),
        ],
    )

    result = estimate_from_comparables(request, as_of=date(2026, 12, 1))

    assert result.status == "estimated"
    assert result.comparable_count == 3
    assert result.excluded_count == 3
    assert {item.reason for item in result.excluded_sales} == {
        "locality_mismatch",
        "property_type_mismatch",
        "sale_date_outside_window",
    }


def test_returns_insufficient_data_instead_of_guessing() -> None:
    request = ComparableEstimateRequest(
        locality="Baner",
        property_type="Apartment",
        size_sqft=1000,
        comparables=[make_sale(), make_sale(sale_price_inr=11_000_000)],
    )

    result = estimate_from_comparables(request, as_of=date(2026, 12, 1))

    assert result.status == "insufficient_data"
    assert result.estimate_inr is None
    assert result.range_inr is None
    assert result.comparable_count == 2
    assert "at least 3" in result.message


def test_excludes_future_sales() -> None:
    request = ComparableEstimateRequest(
        locality="Baner",
        property_type="Apartment",
        size_sqft=1000,
        comparables=[make_sale(sold_on=date(2026, 12, 2))],
    )

    result = estimate_from_comparables(request, as_of=date(2026, 12, 1))

    assert result.status == "insufficient_data"
    assert result.excluded_sales[0].reason == "sale_date_outside_window"


def test_rejects_non_positive_sale_price() -> None:
    with pytest.raises(ValidationError):
        ComparableEstimateRequest(
            locality="Baner",
            property_type="Apartment",
            size_sqft=1000,
            comparables=[make_sale(sale_price_inr=0)],
        )


@pytest.mark.asyncio
async def test_comparable_estimate_api_does_not_require_database_or_llm() -> None:
    from httpx import ASGITransport, AsyncClient

    from main import app

    payload = {
        "locality": "Baner",
        "property_type": "Apartment",
        "size_sqft": 1000,
        "comparables": [
            make_sale(sale_price_inr=10_000_000),
            make_sale(sale_price_inr=11_000_000),
            make_sale(sale_price_inr=12_000_000),
        ],
    }
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/v1/comparable-estimates", json=payload)

    assert response.status_code == 200
    assert response.json()["status"] == "estimated"
