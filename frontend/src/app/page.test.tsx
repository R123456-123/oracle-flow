import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Home from "./page";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {},
  api: {
    health: vi.fn().mockResolvedValue({ status: "healthy" }),
    estimateComparables: vi.fn(),
    estimateComparablesWithAI: vi.fn(),
  },
}));

const estimatedResult = {
  status: "estimated" as const,
  message: "Estimate based on 3 matching reported sales.",
  currency: "INR" as const,
  locality: "Baner",
  property_type: "Apartment",
  size_sqft: 1000,
  comparable_count: 3,
  excluded_count: 0,
  estimate_inr: 12_000_000,
  range_inr: [11_000_000, 13_000_000] as [number, number],
  comparables: [
    {
      locality: "Baner",
      property_type: "Apartment",
      area_sqft: 1000,
      sale_price_inr: 11_000_000,
      sold_on: "2026-06-01",
      source_reference: "Public data row 1",
      price_per_sqft_inr: 11_000,
    },
  ],
  excluded_sales: [],
  methodology: "Median price per square foot.",
  data_disclaimer: "User-provided data, not independently verified.",
};

const uploadCsv = async () => {
  const csv =
    "locality,property_type,area_sqft,sale_price_inr,sold_on,source_reference\n" +
    "Baner,Apartment,1000,11000000,2026-06-01,row-1\n" +
    "Baner,Apartment,1100,13200000,2026-06-02,row-2\n" +
    "Baner,Apartment,900,10800000,2026-06-03,row-3\n";
  const file = new File(
    [csv],
    "pune-sales.csv",
    { type: "text/csv" },
  );
  Object.defineProperty(file, "text", { value: async () => csv });
  fireEvent.change(screen.getByLabelText("Upload comparable sales CSV"), {
    target: { files: [file] },
  });
  await screen.findByText("3 reported sales ready · 3 with a source reference");
}

describe("Pune comparable sales page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("offers a blank template and a downloadable Pune sample dataset", () => {
    render(<Home />);

    expect(screen.getByRole("link", { name: "Download blank template" })).toHaveAttribute(
      "href",
      "/comparable-sales-template.csv",
    );
    expect(screen.getByRole("link", { name: "Download Pune sample data" })).toHaveAttribute(
      "href",
      "/pune-comparable-sales-example.csv",
    );
  });

  it("uploads sales and renders the estimate and evidence returned by the API", async () => {
    vi.mocked(api.estimateComparables).mockResolvedValue(estimatedResult);
    render(<Home />);

    fireEvent.change(screen.getByLabelText("Pune locality"), {
      target: { value: "Baner" },
    });
    fireEvent.change(screen.getByLabelText("Area (sq ft)"), {
      target: { value: "1000" },
    });
    await uploadCsv();
    fireEvent.click(screen.getByRole("button", { name: /calculate estimate/i }));

    await waitFor(() => {
      expect(api.estimateComparables).toHaveBeenCalledWith(
        expect.objectContaining({
          locality: "Baner",
          property_type: "Apartment",
          size_sqft: 1000,
          comparables: expect.arrayContaining([
            expect.objectContaining({ source_reference: "row-1" }),
          ]),
        }),
      );
    });
    expect(await screen.findByText("₹1,20,00,000")).toBeInTheDocument();
    expect(screen.getByText("Evidence used")).toBeInTheDocument();
    expect(screen.getAllByText("₹1,10,00,000").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/not independently verified/i).length).toBeGreaterThan(0);
  });

  it("runs LangGraph with the same uploaded evidence in AI mode", async () => {
    vi.mocked(api.estimateComparablesWithAI).mockResolvedValue({
      ...estimatedResult,
      message: "LangGraph estimate reviewed against 3 matched reported sales.",
      ai_reasoning: "The estimate is supported by the matched sale prices.",
      ai_confidence: 0.7,
      ai_engine: "langgraph",
      workflow_run_id: "run-123",
    });
    render(<Home />);

    const comparableMode = screen.getByRole("radio", { name: /Comparable sales/ });
    const aiMode = screen.getByRole("radio", { name: /LangGraph \+ Gemini/ });
    expect(comparableMode).toBeChecked();
    fireEvent.click(aiMode);
    expect(aiMode).toBeChecked();
    expect(comparableMode).not.toBeChecked();
    fireEvent.change(screen.getByLabelText("Pune locality"), {
      target: { value: "Baner" },
    });
    fireEvent.change(screen.getByLabelText("Area (sq ft)"), {
      target: { value: "1000" },
    });
    await uploadCsv();
    fireEvent.click(screen.getByRole("button", { name: /run ai evaluation/i }));

    await waitFor(() => {
      expect(api.estimateComparablesWithAI).toHaveBeenCalledWith(
        expect.objectContaining({
          locality: "Baner",
          property_type: "Apartment",
          size_sqft: 1000,
          comparables: expect.arrayContaining([
            expect.objectContaining({ source_reference: "row-1" }),
          ]),
        }),
      );
    });
    expect(await screen.findByText("LANGGRAPH AI ESTIMATE")).toBeInTheDocument();
    expect(screen.getByText(/Saved to PostgreSQL · Run ID run-123/)).toBeInTheDocument();
    expect(screen.getByText("The estimate is supported by the matched sale prices.")).toBeInTheDocument();
  });

  it("shows insufficient evidence without displaying a price", async () => {
    vi.mocked(api.estimateComparables).mockResolvedValue({
      ...estimatedResult,
      status: "insufficient_data",
      message: "Need at least 3 recent sales matching this locality and property type.",
      comparable_count: 2,
      estimate_inr: null,
      range_inr: null,
    });
    render(<Home />);

    fireEvent.change(screen.getByLabelText("Pune locality"), {
      target: { value: "Baner" },
    });
    fireEvent.change(screen.getByLabelText("Area (sq ft)"), {
      target: { value: "1000" },
    });
    await uploadCsv();
    fireEvent.click(screen.getByRole("button", { name: /calculate estimate/i }));

    expect(await screen.findByText("No estimate")).toBeInTheDocument();
    expect(screen.getByText(/Need at least 3 recent sales/i)).toBeInTheDocument();
    expect(screen.queryByText("₹1,20,00,000")).not.toBeInTheDocument();
  });
});
