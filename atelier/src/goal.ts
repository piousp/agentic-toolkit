import { GOAL_MAX_BYTES, byteSize } from "./bytes.ts";
import type { DomainRejectionCode } from "./codes.ts";
import { isRecord, readCheck, readPathList } from "./schema.ts";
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

/** The verdict of a ticket's paths and check against the goal's own declarations. */
export type ContainmentResult =
  | { ok: true }
  | { ok: false; reason: "pathOutsideGoal"; paths: string[] }
  | { ok: false; reason: "checkMismatch" };

/** Two checks run the same command with the same arguments and the same limit. */
function sameCheck(left: TicketCheck, right: TicketCheck): boolean {
  return (
    left.timeoutMs === right.timeoutMs &&
    left.argv.length === right.argv.length &&
    left.argv.every((arg, index) => arg === right.argv[index])
  );
}

/** Check the ticket's paths and check against what the goal approves. */
export function containTicket(
  goal: GoalProjection,
  paths: readonly string[],
  check: TicketCheck,
): ContainmentResult {
  const outside = paths.filter(
    (path) => !goal.areaScope.some((area) => path === area || path.startsWith(`${area}/`)),
  );
  if (outside.length > 0) {
    return { ok: false, reason: "pathOutsideGoal", paths: outside };
  }
  if (!sameCheck(goal.check, check)) return { ok: false, reason: "checkMismatch" };
  return { ok: true };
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
  const areaScope = readPathList(parsed, "areaScope", "areaScope", "GOAL_INVALID", errors, false);
  const check = readCheck(parsed, "check", "GOAL_INVALID", errors);
  if (errors.length > 0) return { ok: false, error: errors };
  if (areaScope === undefined || check === undefined) {
    return fail("GOAL_INVALID", "invalid goal projection");
  }
  return { ok: true, value: { areaScope, check } };
}
