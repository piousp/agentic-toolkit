import type { Result, ValidationError } from "./schema.ts";

/** The two verdicts the decision seat can give; a run reaches it only when its guards are green. */
export type DecisionVerdict = "verified" | "partial";

/**
 * The decision document of the chain's decision seat: a closed union keyed by
 * `decision`, each member carrying exactly its own fields.
 */
export type DecisionDocument =
  | { decision: "verdict"; verdict: DecisionVerdict; summary: string }
  | { decision: "selection"; selected: string[]; summary: string }
  | { decision: "cycles"; count: number; summary: string }
  | { decision: "escalate"; reason: string };

/** The closed integer range a dispatch offers for a cycle count, both bounds included. */
export interface DecisionBand {
  readonly floor: number;
  readonly ceiling: number;
}

/** What the dispatch offers the decision seat: the ids it may select and the band it may count in. */
export interface DecisionScope {
  readonly offeredIds?: readonly string[];
  readonly band?: DecisionBand;
}

/** One dispatch to the decision seat: the prompt that carries the evidence and the scope it offers. */
export interface DeciderDispatch {
  readonly prompt: string;
  readonly scope: DecisionScope;
}

/** The engine that answers a dispatch with one decision document. */
export interface DeciderEngine {
  decide(dispatch: DeciderDispatch): Promise<Result<DecisionDocument>>;
}

const CODE = "SCHEMA_UNSUPPORTED";
const DECISION_KINDS: readonly string[] = ["verdict", "selection", "cycles", "escalate"];
const VERDICTS: readonly string[] = ["verified", "partial"];
const SELECTION_KEYS: readonly string[] = ["decision", "selected", "summary"];
const CYCLES_KEYS: readonly string[] = ["decision", "count", "summary"];
const ESCALATE_KEYS: readonly string[] = ["decision", "reason"];
const VERDICT_KEYS: readonly string[] = ["decision", "verdict", "summary"];

function fail(detail: string): Result<never> {
  return { ok: false, error: [{ code: CODE, detail }] };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function isJsonInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function unknownFields(parsed: Record<string, unknown>, allowed: readonly string[]): string[] {
  return Object.keys(parsed).filter((key) => !allowed.includes(key));
}

function readNonEmptyString(
  parsed: Record<string, unknown>,
  key: string,
  label: string,
  errors: ValidationError[],
): string | undefined {
  const value = parsed[key];
  if (isNonEmptyString(value)) return value;
  errors.push({ code: CODE, detail: `${label} must be a non-empty string` });
  return undefined;
}

function isDecisionVerdict(value: unknown): value is DecisionVerdict {
  return typeof value === "string" && VERDICTS.includes(value);
}

function readSelected(
  parsed: Record<string, unknown>,
  errors: ValidationError[],
): string[] | undefined {
  const value = parsed["selected"];
  if (!Array.isArray(value)) {
    errors.push({ code: CODE, detail: "selected must be an array of ids" });
    return undefined;
  }
  const ids: unknown[] = value;
  if (!ids.every(isNonEmptyString)) {
    errors.push({ code: CODE, detail: "every selected id must be a non-empty string" });
    return undefined;
  }
  return ids;
}

function readVerdict(
  parsed: Record<string, unknown>,
  errors: ValidationError[],
): DecisionDocument | undefined {
  for (const key of unknownFields(parsed, VERDICT_KEYS)) {
    errors.push({ code: CODE, detail: `unknown field: ${key}` });
  }
  const verdict = parsed["verdict"];
  if (!isDecisionVerdict(verdict)) {
    errors.push({
      code: CODE,
      detail: `verdict must be one of ${VERDICTS.join(", ")}, got ${JSON.stringify(verdict)}`,
    });
  }
  const summary = readNonEmptyString(parsed, "summary", "summary", errors);
  if (isDecisionVerdict(verdict) && summary !== undefined) {
    return { decision: "verdict", verdict, summary };
  }
  return undefined;
}

function readSelection(
  parsed: Record<string, unknown>,
  scope: DecisionScope,
  errors: ValidationError[],
): DecisionDocument | undefined {
  for (const key of unknownFields(parsed, SELECTION_KEYS)) {
    errors.push({ code: CODE, detail: `unknown field: ${key}` });
  }
  if (scope.offeredIds === undefined) {
    errors.push({ code: CODE, detail: "a selection document needs the offered ids" });
  }
  const selected = readSelected(parsed, errors);
  const summary = readNonEmptyString(parsed, "summary", "summary", errors);
  if (selected !== undefined && scope.offeredIds !== undefined) {
    const offered = new Set(scope.offeredIds);
    for (const id of selected) {
      if (!offered.has(id)) {
        errors.push({ code: CODE, detail: `selected id was not offered: ${id}` });
      }
    }
  }
  if (selected !== undefined && summary !== undefined) {
    return { decision: "selection", selected, summary };
  }
  return undefined;
}

function readCycles(
  parsed: Record<string, unknown>,
  scope: DecisionScope,
  errors: ValidationError[],
): DecisionDocument | undefined {
  for (const key of unknownFields(parsed, CYCLES_KEYS)) {
    errors.push({ code: CODE, detail: `unknown field: ${key}` });
  }
  if (scope.band === undefined) {
    errors.push({ code: CODE, detail: "a cycles document needs the offered band" });
  }
  const count = parsed["count"];
  if (!isJsonInteger(count)) {
    errors.push({ code: CODE, detail: `count must be a JSON integer, got ${JSON.stringify(count)}` });
  }
  const band = scope.band;
  if (band !== undefined && isJsonInteger(count) && (count < band.floor || count > band.ceiling)) {
    errors.push({
      code: CODE,
      detail: `count must fall between ${band.floor} and ${band.ceiling}, got ${count}`,
    });
  }
  const summary = readNonEmptyString(parsed, "summary", "summary", errors);
  if (isJsonInteger(count) && summary !== undefined) {
    return { decision: "cycles", count, summary };
  }
  return undefined;
}

function readEscalate(
  parsed: Record<string, unknown>,
  errors: ValidationError[],
): DecisionDocument | undefined {
  for (const key of unknownFields(parsed, ESCALATE_KEYS)) {
    errors.push({ code: CODE, detail: `unknown field: ${key}` });
  }
  const reason = readNonEmptyString(parsed, "reason", "reason", errors);
  if (reason !== undefined) return { decision: "escalate", reason };
  return undefined;
}

/** Parse the raw answer of the decision seat into its typed document. */
export function parseDecisionDocument(
  raw: string,
  scope: DecisionScope,
): Result<DecisionDocument> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw) as unknown;
  } catch {
    return fail("the decision document is not valid JSON");
  }
  if (!isRecord(parsed)) return fail("the decision document is not a JSON object");

  const errors: ValidationError[] = [];
  let value: DecisionDocument | undefined;
  switch (parsed["decision"]) {
    case "verdict":
      value = readVerdict(parsed, errors);
      break;
    case "selection":
      value = readSelection(parsed, scope, errors);
      break;
    case "cycles":
      value = readCycles(parsed, scope, errors);
      break;
    case "escalate":
      value = readEscalate(parsed, errors);
      break;
    default:
      errors.push({
        code: CODE,
        detail: `decision must be one of ${DECISION_KINDS.join(", ")}, got ${JSON.stringify(parsed["decision"])}`,
      });
  }

  if (errors.length > 0) return { ok: false, error: errors };
  if (value === undefined) return fail("invalid decision document");
  return { ok: true, value };
}
