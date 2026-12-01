import { GOAL_MAX_BYTES, byteSize } from "./bytes.ts";
import type { DomainRejectionCode } from "./codes.ts";
import type { Result, TicketCheck, ValidationError } from "./schema.ts";

/** The two verifiable declarations the goal document carries in its projection. */
export interface GoalProjection {
  areaScope: readonly string[];
  check: TicketCheck;
}

const PROJECTION_LABEL = "json projection";
const FENCE = "```";

function fail(code: DomainRejectionCode, detail: string): Result<never> {
  return { ok: false, error: [{ code, detail }] };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((entry) => typeof entry === "string");
}

/** The bodies of the fenced blocks the document labels `json projection`. */
function projectionBodies(raw: string): string[] {
  const bodies: string[] = [];
  let label: string | null = null;
  let lines: string[] = [];
  for (const line of raw.split("\n")) {
    if (!line.trimStart().startsWith(FENCE)) {
      if (label !== null) lines.push(line);
      continue;
    }
    if (label === null) {
      label = line.trimStart().slice(FENCE.length).trim();
      lines = [];
      continue;
    }
    if (label === PROJECTION_LABEL) bodies.push(lines.join("\n"));
    label = null;
  }
  return bodies;
}

/** An area scope entry names a path inside the repository and nothing above it. */
function isInsideRepository(path: string): boolean {
  if (path.length === 0 || path.startsWith("/") || path.includes("\\")) {
    return false;
  }
  if (/^[A-Za-z]:[\\/]/.test(path)) return false;
  const segments = path.split("/");
  return !segments.includes("..") && !segments.includes(".git");
}

function readAreaScope(
  projection: Record<string, unknown>,
  errors: ValidationError[],
): string[] | undefined {
  const value = projection["areaScope"];
  if (!isStringArray(value)) {
    errors.push({ code: "GOAL_INVALID", detail: "areaScope must be an array of strings" });
    return undefined;
  }
  if (value.length === 0) {
    errors.push({ code: "GOAL_INVALID", detail: "areaScope must not be empty" });
  }
  if (new Set(value).size !== value.length) {
    errors.push({
      code: "GOAL_INVALID",
      detail: "areaScope must not contain duplicate entries",
    });
  }
  for (const entry of value) {
    if (!isInsideRepository(entry)) {
      errors.push({
        code: "GOAL_INVALID",
        detail: `areaScope entry escapes the repository: ${entry}`,
      });
    }
  }
  return value;
}

function readCheck(
  projection: Record<string, unknown>,
  errors: ValidationError[],
): TicketCheck | undefined {
  const value = projection["check"];
  if (!isRecord(value)) {
    errors.push({ code: "GOAL_INVALID", detail: "check must be a JSON object" });
    return undefined;
  }
  const argv = value["argv"];
  if (!isStringArray(argv) || argv.length === 0) {
    errors.push({
      code: "GOAL_INVALID",
      detail: "check.argv must be a non-empty array of strings",
    });
  }
  const cwd = value["cwd"];
  if (cwd !== ".") {
    errors.push({
      code: "GOAL_INVALID",
      detail: `check.cwd must be ".", got ${JSON.stringify(cwd)}`,
    });
  }
  const timeoutMs = value["timeoutMs"];
  if (typeof timeoutMs !== "number" || !Number.isInteger(timeoutMs) || timeoutMs <= 0) {
    errors.push({
      code: "GOAL_INVALID",
      detail: "check.timeoutMs must be a positive integer",
    });
  }
  if (isStringArray(argv) && argv.length > 0 && typeof timeoutMs === "number") {
    return { argv, cwd: ".", timeoutMs };
  }
  return undefined;
}

/**
 * Parse the raw goal document (already read by the caller) into its typed
 * projection. The document is the approved prose plus exactly one `json
 * projection` fence: the area the goal owns and the check that proves it.
 */
export function parseGoalDoc(raw: string): Result<GoalProjection> {
  const size = byteSize(raw);
  if (size > GOAL_MAX_BYTES) {
    return fail(
      "EVIDENCE_TOO_LARGE",
      `goal document is ${size} bytes, limit is ${GOAL_MAX_BYTES}`,
    );
  }
  const bodies = projectionBodies(raw);
  const [body = ""] = bodies;
  if (bodies.length !== 1) {
    return fail(
      "GOAL_INVALID",
      `a goal document carries exactly one ${PROJECTION_LABEL} block, found ${bodies.length}`,
    );
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(body);
  } catch {
    return fail("GOAL_INVALID", "the json projection block is not valid JSON");
  }
  if (!isRecord(parsed)) {
    return fail("GOAL_INVALID", "the json projection block is not a JSON object");
  }

  const errors: ValidationError[] = [];
  const areaScope = readAreaScope(parsed, errors);
  const check = readCheck(parsed, errors);
  if (errors.length > 0) return { ok: false, error: errors };
  if (areaScope === undefined || check === undefined) {
    return fail("GOAL_INVALID", "invalid goal projection");
  }
  return { ok: true, value: { areaScope, check } };
}
