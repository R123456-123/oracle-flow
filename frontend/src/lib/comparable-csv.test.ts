import { describe, expect, it } from "vitest";

import { parseComparableSalesCsv } from "./comparable-csv";

describe("parseComparableSalesCsv", () => {
  it("parses standard rows and quoted commas", () => {
    const sales = parseComparableSalesCsv(
      'locality,property_type,area_sqft,sale_price_inr,sold_on,source_reference\r\n' +
        '"Baner, Pune",Apartment,1000,12500000,2026-06-01,"Public, row 1"\r\n',
    );

    expect(sales).toEqual([
      {
        locality: "Baner, Pune",
        property_type: "Apartment",
        area_sqft: 1000,
        sale_price_inr: 12_500_000,
        sold_on: "2026-06-01",
        source_reference: "Public, row 1",
      },
    ]);
  });

  it("rejects CSV files missing required columns", () => {
    expect(() =>
      parseComparableSalesCsv("locality,area_sqft\nBaner,1000\n"),
    ).toThrow("CSV is missing required columns");
  });

  it("rejects invalid sale dates and amounts with row numbers", () => {
    expect(() =>
      parseComparableSalesCsv(
        "locality,property_type,area_sqft,sale_price_inr,sold_on\n" +
          "Baner,Apartment,0,10000000,2026-06-01\n",
      ),
    ).toThrow("Row 2: area_sqft must be a positive number");
  });
});
