import { JUDGE_OUTPUT_MAX_BYTES, byteSize } from "./bytes.ts";
import type { Result, ValidationError } from "./schema.ts";

/** Closed vocabulary of the seats the pipeline staffs for a review. */
export type ReviewSeat = "reviewer" | "qa";

/** Closed vocabulary of finding severities. */
export type Severity = "BLOCK" | "HIGH" | "MEDIUM" | "LOW";

/** One finding, pointing at a line of a path the diff touched. */
export interface ReviewFinding {
  severity: Severity;
  path: string;
  line: number;
  message: string;
}

/** The document one review seat returns. */
export interface ReviewOutput {
  schemaVersion: 1;
  seat: ReviewSeat;
  summary: string;
  findings: ReviewFinding[];
}

/** One blocking finding, carried as the seam a fix attempt must address. */
export interface FixSeam {
  seat: ReviewSeat;
  finding: ReviewFinding;
}

/** What the severity rule decides: the seams that open a fix attempt, or none. */
export type SeverityOutcome =
  | { opensFixAttempt: true; seams: readonly FixSeam[] }
  | { opensFixAttempt: false };

const REVIEW_KEYS: readonly string[] = ["schemaVersion", "seat", "summary", "findings"];
const FINDING_KEYS: readonly string[] = ["severity", "path", "line", "message"];

const SEATS: readonly string[] = ["reviewer", "qa"];
const SEVERITIES: readonly string[] = ["BLOCK", "HIGH", "MEDIUM", "LOW"];
const BLOCKING_SEVERITIES: readonly string[] = ["BLOCK", "HIGH"];

type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

type JsonObject = { [key: string]: JsonValue };

function isRecord(value: JsonValue | undefined): value is JsonObject {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: JsonValue | undefined): value is string {
  return typeof value === "string" && value.length > 0;
}

function unknownFields(record: JsonObject, allowed: readonly string[]): string[] {
  return Object.keys(record).filter((key) => !allowed.includes(key));
}

function isSeat(value: JsonValue | undefined): value is ReviewSeat {
  return typeof value === "string" && SEATS.includes(value);
}

function isSeverity(value: JsonValue | undefined): value is Severity {
  return typeof value === "string" && SEVERITIES.includes(value);
}

function fail(detail: string): Result<never> {
  return { ok: false, error: [{ code: "SCHEMA_UNSUPPORTED", detail }] };
}

function readNonEmptyString(
  record: JsonObject,
  key: string,
  label: string,
  errors: ValidationError[],
): string | undefined {
  const value = record[key];
  if (isNonEmptyString(value)) return value;
  errors.push({ code: "SCHEMA_UNSUPPORTED", detail: `${label} must be a non-empty string` });
  return undefined;
}

function readPositiveInteger(
  value: JsonValue | undefined,
  label: string,
  errors: ValidationError[],
): number | undefined {
  if (typeof value === "number" && Number.isSafeInteger(value) && value > 0) return value;
  errors.push({
    code: "SCHEMA_UNSUPPORTED",
    detail: `${label} must be a positive integer, got ${JSON.stringify(value)}`,
  });
  return undefined;
}

/** One finding, coherent only if it names a path the diff touched. */
function readFinding(
  entry: JsonValue,
  diffPaths: ReadonlySet<string>,
  errors: ValidationError[],
): ReviewFinding | undefined {
  if (!isRecord(entry)) {
    errors.push({ code: "SCHEMA_UNSUPPORTED", detail: "each finding must be a JSON object" });
    return undefined;
  }
  for (const key of unknownFields(entry, FINDING_KEYS)) {
    errors.push({ code: "SCHEMA_UNSUPPORTED", detail: `unknown field in finding: ${key}` });
  }
  const severity = entry["severity"];
  if (!isSeverity(severity)) {
    errors.push({
      code: "SCHEMA_UNSUPPORTED",
      detail: `finding severity must be one of ${SEVERITIES.join(", ")}, got ${JSON.stringify(severity)}`,
    });
  }
  const path = readNonEmptyString(entry, "path", "finding path", errors);
  const line = readPositiveInteger(entry["line"], "finding line", errors);
  const message = readNonEmptyString(entry, "message", "finding message", errors);
  if (path !== undefined && !diffPaths.has(path)) {
    errors.push({
      code: "SCHEMA_UNSUPPORTED",
      detail: `finding path is not part of the diff: ${path}`,
    });
  }
  if (!isSeverity(severity) || path === undefined || line === undefined || message === undefined) {
    return undefined;
  }
  return { severity, path, line, message };
}

/**
 * Parse the raw review output of one seat into its typed document. Every
 * finding points at a line of a path the diff touched, and the seat and the
 * severity are read from their closed vocabulary, never coerced.
 */
export function parseReviewOutput(
  raw: string,
  diffFiles: readonly string[],
): Result<ReviewOutput> {
  const size = byteSize(raw);
  if (size > JUDGE_OUTPUT_MAX_BYTES) {
    return {
      ok: false,
      error: [
        {
          code: "EVIDENCE_TOO_LARGE",
          detail: `review output is ${size} bytes, limit is ${JUDGE_OUTPUT_MAX_BYTES}`,
        },
      ],
    };
  }

  let parsed: JsonValue;
  try {
    parsed = JSON.parse(raw) as JsonValue;
  } catch {
    return fail("review output is not valid JSON");
  }
  if (!isRecord(parsed)) {
    return fail("review output is not a JSON object");
  }
  if (parsed["schemaVersion"] !== 1) {
    return fail(
      `schemaVersion must be exactly 1, got ${JSON.stringify(parsed["schemaVersion"])}`,
    );
  }

  const errors: ValidationError[] = [];
  for (const key of unknownFields(parsed, REVIEW_KEYS)) {
    errors.push({ code: "SCHEMA_UNSUPPORTED", detail: `unknown field: ${key}` });
  }

  const seat = parsed["seat"];
  if (!isSeat(seat)) {
    errors.push({
      code: "SCHEMA_UNSUPPORTED",
      detail: `seat must be one of ${SEATS.join(", ")}, got ${JSON.stringify(seat)}`,
    });
  }
  const summary = readNonEmptyString(parsed, "summary", "summary", errors);

  const findings: ReviewFinding[] = [];
  const findingsValue = parsed["findings"];
  if (!Array.isArray(findingsValue)) {
    errors.push({ code: "SCHEMA_UNSUPPORTED", detail: "findings must be an array" });
  } else {
    const diffPaths = new Set(diffFiles);
    for (const entry of findingsValue) {
      const finding = readFinding(entry, diffPaths, errors);
      if (finding !== undefined) findings.push(finding);
    }
  }

  if (errors.length > 0) return { ok: false, error: errors };
  if (!isSeat(seat) || summary === undefined) {
    return fail("invalid review output");
  }
  return { ok: true, value: { schemaVersion: 1, seat, summary, findings } };
}

/**
 * The severity rule: a BLOCK or HIGH finding of either seat opens a fix
 * attempt and travels as its seam; MEDIUM and LOW never do.
 */
export function severityRule(outputs: readonly ReviewOutput[]): SeverityOutcome {
  const seams: FixSeam[] = [];
  for (const output of outputs) {
    for (const finding of output.findings) {
      if (BLOCKING_SEVERITIES.includes(finding.severity)) {
        seams.push({ seat: output.seat, finding });
      }
    }
  }
  if (seams.length === 0) return { opensFixAttempt: false };
  return { opensFixAttempt: true, seams };
}
