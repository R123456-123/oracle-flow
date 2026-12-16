import { describe, expect, it } from "vitest";

import { parseApiError } from "./api";

describe("parseApiError", () => {
  it("preserves a string guardrail detail", () => {
    expect(parseApiError({ detail: "Input blocked by prompt injection guardrail" }, 422)).toEqual({
      message: "Input blocked by prompt injection guardrail",
      kind: "guardrail",
    });
  });

  it("formats Pydantic validation details", () => {
    expect(
      parseApiError(
        { detail: [{ loc: ["body", "size"], msg: "Input should be greater than 0" }] },
        422,
      ),
    ).toEqual({
      message: "Invalid Size: Input should be greater than 0",
      kind: "validation",
    });
  });

  it("uses a fallback for malformed or missing details", () => {
    expect(parseApiError(null, 422)).toEqual({
      message: "The API returned status 422.",
      kind: "validation",
    });
    expect(parseApiError({ detail: [{ message: "unknown" }] }, 500)).toEqual({
      message: "The API returned status 500.",
      kind: "server",
    });
  });
});
