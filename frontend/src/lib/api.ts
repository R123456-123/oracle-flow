export interface ComparableSaleInput {
  locality: string;
  property_type: string;
  area_sqft: number;
  sale_price_inr: number;
  sold_on: string;
  source_reference?: string | null;
}

export interface ComparableEstimateInput {
  locality: string;
  property_type: string;
  size_sqft: number;
  comparables: ComparableSaleInput[];
}

export interface ComparableSaleEvidence extends ComparableSaleInput {
  price_per_sqft_inr: number;
}

export interface ExcludedSale {
  sale: ComparableSaleInput;
  reason: "locality_mismatch" | "property_type_mismatch" | "sale_date_outside_window";
}

export interface ComparableEstimateResult {
  status: "estimated" | "insufficient_data";
  message: string;
  currency: "INR";
  locality: string;
  property_type: string;
  size_sqft: number;
  comparable_count: number;
  excluded_count: number;
  estimate_inr: number | null;
  range_inr: [number, number] | null;
  comparables: ComparableSaleEvidence[];
  excluded_sales: ExcludedSale[];
  methodology: string;
  data_disclaimer: string;
}

export interface AIComparableEstimateResult extends ComparableEstimateResult {
  ai_reasoning: string | null;
  ai_confidence: number | null;
  ai_engine: "langgraph" | null;
  workflow_run_id: string | null;
}

export type ApiErrorKind =
  | "validation"
  | "guardrail"
  | "rate_limit"
  | "server"
  | "network"
  | "unknown";

export class ApiError extends Error {
  readonly status: number | null;
  readonly kind: ApiErrorKind;

  constructor(
    message: string,
    kind: ApiErrorKind,
    status: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
  }
}

type ValidationErrorDetail = {
  loc?: unknown;
  msg?: unknown;
};

const isGuardrailMessage = (message: string) =>
  /prompt injection|guardrail|out[- ]of[- ]distribution|unsafe input|security block/i.test(message);

const formatFieldName = (field: string) =>
  field
    .replace(/_/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());

const formatValidationErrors = (detail: unknown): string | null => {
  if (!Array.isArray(detail)) return null;

  const messages = detail.flatMap((item: ValidationErrorDetail) => {
    if (typeof item !== "object" || item === null || typeof item.msg !== "string") return [];
    const locations = Array.isArray(item.loc)
      ? item.loc.filter((part): part is string => typeof part === "string" && part !== "body")
      : [];
    const field = locations.at(-1);
    return [`Invalid ${field ? formatFieldName(field) : "input"}: ${item.msg}`];
  });

  return messages.length > 0 ? messages.join(" ") : null;
};

export const parseApiError = (
  body: unknown,
  status: number,
): { message: string; kind: ApiErrorKind } => {
  const fallback = `The API returned status ${status}.`;
  const detail =
    typeof body === "object" && body !== null && "detail" in body ? body.detail : undefined;

  if (typeof detail === "string" && detail.trim()) {
    return {
      message: detail,
      kind: isGuardrailMessage(detail) ? "guardrail" : status === 422 ? "validation" : "unknown",
    };
  }

  const validationMessage = formatValidationErrors(detail);
  if (validationMessage) {
    return { message: validationMessage, kind: "validation" };
  }

  return {
    message: fallback,
    kind:
      status === 422
        ? "validation"
        : status === 429
          ? "rate_limit"
          : status >= 500
            ? "server"
            : "unknown",
  };
};

const apiBaseUrl = () =>
  (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl()}${path}`, init);
  } catch {
    throw new ApiError(
      "The Oracle Flow API is unreachable. Check that the backend is running.",
      "network",
    );
  }

  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const error = parseApiError(body, response.status);
    throw new ApiError(error.message, error.kind, response.status);
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => request<{ status: string }>("/health"),
  estimateComparables: (input: ComparableEstimateInput) =>
    request<ComparableEstimateResult>("/api/v1/comparable-estimates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),
  estimateComparablesWithAI: (input: ComparableEstimateInput) =>
    request<AIComparableEstimateResult>("/api/v1/ai-comparable-estimates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),
};
