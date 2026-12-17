"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import {
  ApiError,
  api,
  type AIComparableEstimateResult,
  type ComparableEstimateResult,
  type ComparableSaleInput,
} from "@/lib/api";
import { parseComparableSalesCsv } from "@/lib/comparable-csv";

type ApiStatus = "checking" | "ready" | "offline";
type EstimateMode = "comparable" | "ai";
type EstimateResult = ComparableEstimateResult | AIComparableEstimateResult;

const formatRupees = (value: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);

export default function Home() {
  const [estimateMode, setEstimateMode] = useState<EstimateMode>("comparable");
  const [locality, setLocality] = useState("");
  const [propertyType, setPropertyType] = useState("Apartment");
  const [sizeSqft, setSizeSqft] = useState("");
  const [sales, setSales] = useState<ComparableSaleInput[]>([]);
  const [fileName, setFileName] = useState("");
  const [apiStatus, setApiStatus] = useState<ApiStatus>("checking");
  const [isLoadingFile, setIsLoadingFile] = useState(false);
  const [isEstimating, setIsEstimating] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<EstimateResult | null>(null);

  useEffect(() => {
    let active = true;
    void api.health().then(
      () => active && setApiStatus("ready"),
      () => active && setApiStatus("offline"),
    );
    return () => {
      active = false;
    };
  }, []);

  const loadSalesFile = async (file: File | undefined) => {
    if (!file) return;
    setError("");
    setResult(null);
    if (file.size > 2_000_000) {
      setError("CSV file must be smaller than 2 MB.");
      return;
    }

    setIsLoadingFile(true);
    try {
      const parsed = parseComparableSalesCsv(await file.text());
      setSales(parsed);
      setFileName(file.name);
    } catch (loadError) {
      setSales([]);
      setFileName("");
      setError(loadError instanceof Error ? loadError.message : "Could not read this CSV.");
    } finally {
      setIsLoadingFile(false);
    }
  };

  const estimate = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setResult(null);

    if (locality.trim().length < 2) {
      setError("Enter the property's Pune locality.");
      return;
    }
    if (propertyType.trim().length < 2) {
      setError("Enter a property type.");
      return;
    }
    const area = Number(sizeSqft);
    if (!Number.isFinite(area) || area <= 0) {
      setError("Enter a positive property area in square feet.");
      return;
    }
    if (!sales.length) {
      setError("Upload a CSV with reported comparable sales first.");
      return;
    }

    setIsEstimating(true);
    try {
      const input = {
        locality: locality.trim(),
        property_type: propertyType.trim(),
        size_sqft: area,
        comparables: sales,
      };
      const response =
        estimateMode === "ai"
          ? await api.estimateComparablesWithAI(input)
          : await api.estimateComparables(input);
      setResult(response);
    } catch (requestError) {
      setError(
        requestError instanceof ApiError
          ? requestError.message
          : "The estimate could not be calculated.",
      );
    } finally {
      setIsEstimating(false);
    }
  };

  return (
    <main className="page-shell">
      <header className="page-header">
        <Link className="wordmark" href="/" aria-label="Oracle Flow home">
          <span className="wordmark-mark">OF</span>
          <span>Oracle Flow</span>
        </Link>
        <span className={`api-status api-${apiStatus}`} role="status">
          <span aria-hidden="true" />
          {apiStatus === "ready"
            ? "API connected"
            : apiStatus === "offline"
              ? "API unavailable"
              : "Checking API"}
        </span>
      </header>

      <section className="intro">
        <p className="eyebrow">PUNE · COMPARABLE SALES</p>
        <h1>A property estimate you can inspect.</h1>
        <p className="intro-copy">
          Compare a Pune property with recent reported sales from the same locality and property
          type. Choose a transparent formula or a LangGraph + Gemini workflow grounded in those
          matched sales.
        </p>
      </section>

      <div className="workspace">
        <form className="estimate-form" onSubmit={estimate}>
          <section className="form-section">
            <div className="section-heading">
              <span className="step-number">01</span>
              <div>
                <h2>Property to estimate</h2>
                <p>Use the same locality spelling as the sales file.</p>
              </div>
            </div>
            <fieldset className="method-selector">
              <legend>Estimate method</legend>
              <label
                className={
                  estimateMode === "comparable"
                    ? "method-option method-option-selected"
                    : "method-option"
                }
              >
                <input
                  checked={estimateMode === "comparable"}
                  name="estimate-method"
                  onChange={() => {
                    setEstimateMode("comparable");
                    setError("");
                    setResult(null);
                  }}
                  type="radio"
                  value="comparable"
                />
                <span>
                  <strong>Comparable sales</strong>
                  <small>Fixed, transparent formula</small>
                </span>
              </label>
              <label
                className={
                  estimateMode === "ai" ? "method-option method-option-selected" : "method-option"
                }
              >
                <input
                  checked={estimateMode === "ai"}
                  name="estimate-method"
                  onChange={() => {
                    setEstimateMode("ai");
                    setError("");
                    setResult(null);
                  }}
                  type="radio"
                  value="ai"
                />
                <span>
                  <strong>LangGraph + Gemini</strong>
                  <small>Guarded AI workflow, saved to PostgreSQL</small>
                </span>
              </label>
            </fieldset>
            {estimateMode === "ai" && (
              <p className="ai-disclosure">
                LangGraph runs the AI evaluation and saves its result and matched sales in
                PostgreSQL. Property details and matched sale dates, areas, and prices are sent to
                Google Gemini; source references are excluded. Use only data you are permitted to
                share. This is not a certified appraisal.
              </p>
            )}
            <div className="target-fields">
              <label>
                Pune locality
                <input
                  autoComplete="address-level3"
                  placeholder="e.g. Baner"
                  required
                  value={locality}
                  onChange={(event) => setLocality(event.target.value)}
                />
              </label>
              <label>
                Property type
                <input
                  placeholder="e.g. Apartment"
                  required
                  value={propertyType}
                  onChange={(event) => setPropertyType(event.target.value)}
                />
              </label>
              <label>
                Area (sq ft)
                <input
                  inputMode="decimal"
                  min="1"
                  placeholder="e.g. 1000"
                  required
                  type="number"
                  value={sizeSqft}
                  onChange={(event) => setSizeSqft(event.target.value)}
                />
              </label>
            </div>
          </section>

          <section className="form-section">
            <div className="section-heading">
              <span className="step-number">02</span>
              <div>
                <h2>Reported comparable sales</h2>
                <p>Upload an open dataset or your own documented sales.</p>
              </div>
            </div>
            <div className="upload-box">
              <label className="file-picker">
                <span>{isLoadingFile ? "Reading CSV…" : "Choose sales CSV"}</span>
                <input
                  accept=".csv,text/csv"
                  aria-label="Upload comparable sales CSV"
                  disabled={isLoadingFile}
                  onChange={(event) => {
                    void loadSalesFile(event.currentTarget.files?.[0]);
                    event.currentTarget.value = "";
                  }}
                  type="file"
                />
              </label>
              <div className="file-details">
                {fileName ? (
                  <>
                    <strong>{fileName}</strong>
                    <span>
                      {sales.length} sales loaded ·{" "}
                      {estimateMode === "ai" ? "matched sales sent to Gemini" : "not saved by the app"}
                    </span>
                  </>
                ) : (
                  <span>CSV only · up to 100 sales · 2 MB maximum</span>
                )}
              </div>
              <a className="template-link" download href="/comparable-sales-template.csv">
                Download blank template
              </a>
              <a className="template-link" download href="/pune-comparable-sales-example.csv">
                Download Pune sample data
              </a>
            </div>
            <p className="csv-help">
              Required columns: <code>locality</code>, <code>property_type</code>,{" "}
              <code>area_sqft</code>, <code>sale_price_inr</code>, <code>sold_on</code>.
              Optional: <code>source_reference</code>.
            </p>
            {sales.length > 0 && (
              <p className="loaded-summary" role="status">
                {sales.length} reported sales ready · {sales.filter((sale) => sale.source_reference).length}{" "}
                with a source reference
              </p>
            )}
          </section>

          <button className="estimate-button" disabled={isEstimating || isLoadingFile} type="submit">
            {isEstimating
              ? estimateMode === "ai"
                ? "Running LangGraph…"
                : "Comparing sales…"
              : estimateMode === "ai"
                ? "Run AI evaluation"
                : "Calculate estimate"}
            <span aria-hidden="true">→</span>
          </button>
          {error && (
            <p className="error-message" role="alert">
              {error}
            </p>
          )}
        </form>

        <section className="result-card" aria-live="polite">
          {!result && (
            <div className="empty-result">
              <span className="result-mark" aria-hidden="true">
                ₹
              </span>
              <p className="eyebrow">YOUR RESULT</p>
              <h2>Evidence first.</h2>
              <p>
                Add a property and a sales CSV. If fewer than three recent matching sales are
                available, Oracle Flow will say so instead of guessing.
              </p>
            </div>
          )}

          {result && (
            <div className="result-content">
              <p className="eyebrow">
                {result.status === "estimated"
                  ? estimateMode === "ai"
                    ? "LANGGRAPH AI ESTIMATE"
                    : "COMPARABLE-SALES ESTIMATE"
                  : "MORE EVIDENCE NEEDED"}
              </p>
              <h2>{result.status === "estimated" ? formatRupees(result.estimate_inr ?? 0) : "No estimate"}</h2>
              {result.range_inr && (
                <p className="estimate-range">
                  Indicative range: {formatRupees(result.range_inr[0])} –{" "}
                  {formatRupees(result.range_inr[1])}
                </p>
              )}
              <p className="result-message">{result.message}</p>
              {"workflow_run_id" in result && result.workflow_run_id && (
                <p className="result-message">
                  Saved to PostgreSQL · Run ID {result.workflow_run_id}
                </p>
              )}
              <div className="evidence-counts">
                <div>
                  <strong>{result.comparable_count}</strong>
                  <span>matched sales</span>
                </div>
                <div>
                  <strong>{result.excluded_count}</strong>
                  <span>excluded sales</span>
                </div>
              </div>

              {result.comparables.length > 0 && (
                <div className="evidence-table-wrap">
                  <h3>Evidence used</h3>
                  <table>
                    <thead>
                      <tr>
                        <th>Sale date</th>
                        <th>Area</th>
                        <th>Price</th>
                        <th>₹ / sq ft</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.comparables.map((sale, index) => (
                        <tr key={`${sale.sold_on}-${sale.sale_price_inr}-${index}`}>
                          <td>{sale.sold_on}</td>
                          <td>{sale.area_sqft.toLocaleString("en-IN")}</td>
                          <td>{formatRupees(sale.sale_price_inr)}</td>
                          <td>{formatRupees(sale.price_per_sqft_inr)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {result.excluded_sales.length > 0 && (
                <details className="excluded-details">
                  <summary>Why {result.excluded_count} sales were excluded</summary>
                  <ul>
                    {result.excluded_sales.map((item, index) => (
                      <li key={`${item.sale.sold_on}-${index}`}>
                        {item.sale.locality} · {item.sale.property_type} —{" "}
                        {item.reason.replace(/_/g, " ")}
                      </li>
                    ))}
                  </ul>
                </details>
              )}

              {"ai_reasoning" in result && result.ai_reasoning && (
                <div className="ai-reasoning">
                  <h3>LangGraph actor reasoning</h3>
                  <p>{result.ai_reasoning}</p>
                  {result.ai_confidence !== null && (
                    <p className="ai-confidence">
                      Model self-assessed confidence: {Math.round(result.ai_confidence * 100)}%
                    </p>
                  )}
                </div>
              )}

              <div className="method-note">
                <h3>How this was calculated</h3>
                <p>{result.methodology}</p>
                <p className="disclaimer">{result.data_disclaimer}</p>
              </div>
            </div>
          )}
        </section>
      </div>

      <footer className="page-footer">
        <span>Decision support only · not a certified appraisal</span>
        <span>Sales are user-provided and not independently verified</span>
      </footer>
    </main>
  );
}
