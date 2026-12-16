import type { ComparableSaleInput } from "./api";

const REQUIRED_HEADERS = [
  "locality",
  "property_type",
  "area_sqft",
  "sale_price_inr",
  "sold_on",
] as const;

function parseRows(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;

  for (let index = 0; index < text.length; index += 1) {
    const character = text[index];
    if (quoted) {
      if (character === '"') {
        if (text[index + 1] === '"') {
          field += '"';
          index += 1;
        } else {
          quoted = false;
        }
      } else {
        field += character;
      }
      continue;
    }

    if (character === '"' && field.length === 0) {
      quoted = true;
    } else if (character === ",") {
      row.push(field);
      field = "";
    } else if (character === "\n" || character === "\r") {
      if (character === "\r" && text[index + 1] === "\n") index += 1;
      row.push(field);
      if (row.some((cell) => cell.trim())) rows.push(row);
      row = [];
      field = "";
    } else if (character === '"') {
      throw new Error("CSV contains a quote in an unquoted field.");
    } else {
      field += character;
    }
  }

  if (quoted) throw new Error("CSV contains an unclosed quoted field.");
  row.push(field);
  if (row.some((cell) => cell.trim())) rows.push(row);
  return rows;
}

function parsePositiveNumber(value: string, label: string, rowNumber: number): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    throw new Error(`Row ${rowNumber}: ${label} must be a positive number.`);
  }
  return parsed;
}

export function parseComparableSalesCsv(text: string): ComparableSaleInput[] {
  const rows = parseRows(text.replace(/^\uFEFF/, ""));
  if (rows.length < 2) throw new Error("CSV needs a header and at least one sale.");

  const headers = rows[0].map((header) => header.trim().toLowerCase());
  const headerIndexes = new Map(headers.map((header, index) => [header, index]));
  const missing = REQUIRED_HEADERS.filter((header) => !headerIndexes.has(header));
  if (missing.length) {
    throw new Error(`CSV is missing required columns: ${missing.join(", ")}.`);
  }

  const cell = (row: string[], header: string) => {
    const column = headerIndexes.get(header);
    return column === undefined ? "" : row[column]?.trim() ?? "";
  };

  const sales = rows.slice(1).map((row, index): ComparableSaleInput => {
    const rowNumber = index + 2;
    const locality = cell(row, "locality");
    const propertyType = cell(row, "property_type");
    const soldOn = cell(row, "sold_on");
    const area = parsePositiveNumber(cell(row, "area_sqft"), "area_sqft", rowNumber);
    const salePrice = parsePositiveNumber(
      cell(row, "sale_price_inr"),
      "sale_price_inr",
      rowNumber,
    );
    if (!Number.isInteger(salePrice)) {
      throw new Error(`Row ${rowNumber}: sale_price_inr must be a whole number.`);
    }

    if (!locality || !propertyType) {
      throw new Error(`Row ${rowNumber}: locality and property_type are required.`);
    }
    const parsedDate = new Date(`${soldOn}T00:00:00.000Z`);
    if (
      !/^\d{4}-\d{2}-\d{2}$/.test(soldOn) ||
      Number.isNaN(parsedDate.getTime()) ||
      parsedDate.toISOString().slice(0, 10) !== soldOn
    ) {
      throw new Error(`Row ${rowNumber}: sold_on must use YYYY-MM-DD.`);
    }

    const sourceReference = headerIndexes.has("source_reference")
      ? cell(row, "source_reference")
      : "";
    return {
      locality,
      property_type: propertyType,
      area_sqft: area,
      sale_price_inr: salePrice,
      sold_on: soldOn,
      source_reference: sourceReference || null,
    };
  });

  if (sales.length > 100) throw new Error("Upload no more than 100 comparable sales.");
  return sales;
}
