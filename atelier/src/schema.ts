import {
  DIFF_MAX_BYTES,
  JUDGE_OUTPUT_MAX_BYTES,
  TICKET_MAX_BYTES,
  byteSize,
  sha256Hex,
} from "./bytes.ts";
import type { DomainRejectionCode, ProtocolErrorCode } from "./codes.ts";
import { DOMAIN_REJECTION_CODES, PROTOCOL_ERROR_CODES } from "./codes.ts";

/** Closed vocabulary of pipeline phases. */
export type Phase = "ticket" | "implementation" | "verdict";

/**
 * The pipeline phases, in the order the run walks them: the index of a phase is
 * the number of advances the run's history holds when it is there. Declared once,
 * beside the type it enumerates, so a reader and a runner cannot disagree.
 */
export const PHASES: readonly Phase[] = ["ticket", "implementation", "verdict"];

/** Closed vocabulary of final judge verdicts. */
export type FinalVerdict = "verified" | "partial" | "failed";

/** Closed vocabulary of objective-guard outcomes. */
export type GuardStatus = "passed" | "failed";

/** A parser rejection: a domain rejection code plus the prose of the defect. */
export interface ValidationError {
  code: DomainRejectionCode;
  detail: string;
}

/** Closed result union: either a value or a list of validation errors. */
export type Result<T> =
  | { ok: true; value: T }
  | { ok: false; error: ValidationError[] };

export interface TicketCheck {
  argv: string[];
  /** The check always runs from the repository root. */
  cwd: ".";
  timeoutMs: number;
}

export interface Ticket {
  id: string;
  title: string;
  objective: string;
  testIntent: string;
  allowedPaths: string[];
  contextPaths: string[];
  check: TicketCheck;
}

export interface ConventionFact {
  value: string;
  evidence: string;
}

/** The four facts the derivation freezes for the refactor lane, each with its evidence. */
export interface RunConventions {
  test_framework: ConventionFact;
  test_layout_naming: ConventionFact;
  source_layout_naming: ConventionFact;
  full_suite_command: ConventionFact;
}

export interface DerivedTicketDoc extends Ticket {
  conventions: RunConventions;
}

export type JudgeFindingArea = "scope" | "risk";

export interface JudgeFinding {
  area: JudgeFindingArea;
  path: string;
  message: string;
}

export interface JudgeOutput {
  verdict: FinalVerdict;
  summary: string;
  findings: JudgeFinding[];
}

const TICKET_KEYS: readonly string[] = [
  "schemaVersion",
  "id",
  "title",
  "objective",
  "testIntent",
  "allowedPaths",
  "contextPaths",
  "check",
];
const CHECK_KEYS: readonly string[] = ["argv", "cwd", "timeoutMs"];
const DERIVED_TICKET_KEYS: readonly string[] = [...TICKET_KEYS, "conventions"];
const CONVENTION_KEYS: readonly string[] = [
  "test_framework",
  "test_layout_naming",
  "source_layout_naming",
  "full_suite_command",
];
const CONVENTION_FACT_KEYS: readonly string[] = ["value", "evidence"];
const JUDGE_KEYS: readonly string[] = ["schemaVersion", "verdict", "summary", "findings"];
const FINDING_KEYS: readonly string[] = ["area", "path", "message"];

const FINAL_VERDICTS: readonly string[] = ["verified", "partial", "failed"];
const FINDING_AREAS: readonly string[] = ["scope", "risk"];

type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

type JsonObject = { [key: string]: JsonValue };

export function isRecord(value: unknown): value is JsonObject {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

export function isStringArray(value: unknown): value is string[] {
  return (
    Array.isArray(value) && value.every((entry) => typeof entry === "string")
  );
}

function isFinalVerdict(value: JsonValue | undefined): value is FinalVerdict {
  return typeof value === "string" && FINAL_VERDICTS.includes(value);
}

function isFindingArea(value: JsonValue | undefined): value is JudgeFindingArea {
  return typeof value === "string" && FINDING_AREAS.includes(value);
}

function unknownFields(record: JsonObject, allowed: readonly string[]): string[] {
  return Object.keys(record).filter((key) => !allowed.includes(key));
}

/**
 * A path is safe when it stays inside the repository: relative, no
 * parent-directory segments, never inside the .git directory.
 */
export function isSafeRepositoryPath(path: string): boolean {
  if (path.length === 0 || path.startsWith("/") || path.includes("\\")) {
    return false;
  }
  if (/^[A-Za-z]:[\\/]/.test(path)) {
    return false;
  }
  const segments = path.split("/");
  return !segments.includes("..") && !segments.includes(".git");
}

/**
 * A rejection a reader pushes: a code from the closed vocabulary in codes.ts
 * plus the prose of the defect. Both error families share this shape, so one
 * reader serves a parser that rejects with a domain code and one that rejects
 * with a store code.
 */
export interface Rejection<C> {
  code: C;
  detail: string;
}

export function readNonEmptyString<C>(
  record: Readonly<Record<string, unknown>>,
  key: string,
  label: string,
  code: C,
  errors: Rejection<C>[],
): string | undefined {
  const value = record[key];
  if (isNonEmptyString(value)) return value;
  errors.push({ code, detail: `${label} must be a non-empty string` });
  return undefined;
}

export function readPathList<C>(
  record: Readonly<Record<string, unknown>>,
  key: string,
  label: string,
  code: C,
  errors: Rejection<C>[],
  allowEmpty: boolean,
): string[] | undefined {
  const value = record[key];
  if (!isStringArray(value)) {
    errors.push({ code, detail: `${label} must be an array of strings` });
    return undefined;
  }
  if (!allowEmpty && value.length === 0) {
    errors.push({ code, detail: `${label} must not be empty` });
  }
  if (new Set(value).size !== value.length) {
    errors.push({ code, detail: `${label} must not contain duplicate entries` });
  }
  for (const entry of value) {
    if (!isSafeRepositoryPath(entry)) {
      errors.push({
        code,
        detail: `${label} entry escapes the repository: ${entry}`,
      });
    }
  }
  return value;
}

/**
 * Read a check: the argv it runs, the repository root it always runs from and
 * the timeout it must finish within. A caller that passes the closed key list
 * rejects any other field of the check object.
 */
export function readCheck<C>(
  record: Readonly<Record<string, unknown>>,
  key: string,
  code: C,
  errors: Rejection<C>[],
  allowedKeys?: readonly string[],
): TicketCheck | undefined {
  const value = record[key];
  if (!isRecord(value)) {
    errors.push({ code, detail: "check must be a JSON object" });
    return undefined;
  }
  if (allowedKeys !== undefined) {
    for (const field of unknownFields(value, allowedKeys)) {
      errors.push({ code, detail: `unknown field in check: ${field}` });
    }
  }
  const argv = value["argv"];
  if (!isStringArray(argv) || argv.length === 0) {
    errors.push({
      code,
      detail: "check.argv must be a non-empty array of strings",
    });
  }
  const cwd = value["cwd"];
  if (cwd !== ".") {
    errors.push({
      code,
      detail: `check.cwd must be ".", got ${JSON.stringify(cwd)}`,
    });
  }
  const timeoutMs = value["timeoutMs"];
  if (
    typeof timeoutMs !== "number" ||
    !Number.isInteger(timeoutMs) ||
    timeoutMs <= 0
  ) {
    errors.push({
      code,
      detail: "check.timeoutMs must be a positive integer",
    });
  }
  if (isStringArray(argv) && argv.length > 0 && typeof timeoutMs === "number") {
    return { argv, cwd: ".", timeoutMs };
  }
  return undefined;
}

function failJson(code: DomainRejectionCode, detail: string): Result<never> {
  return { ok: false, error: [{ code, detail }] };
}

/**
 * Shared envelope for raw JSON artifacts: parse the text, require a JSON
 * object, and require schemaVersion 1. The rejection code and label are
 * caller-specific; the SCHEMA_UNSUPPORTED gate is shared verbatim.
 */
function parseSchemaJson(
  raw: string,
  code: DomainRejectionCode,
  label: string,
): Result<JsonObject> {
  let parsed: JsonValue;
  try {
    parsed = JSON.parse(raw) as JsonValue;
  } catch {
    return failJson(code, `${label} is not valid JSON`);
  }
  if (!isRecord(parsed)) {
    return failJson(code, `${label} is not a JSON object`);
  }
  if (parsed["schemaVersion"] !== 1) {
    return failJson(
      "SCHEMA_UNSUPPORTED",
      `schemaVersion must be exactly 1, got ${JSON.stringify(parsed["schemaVersion"])}`,
    );
  }
  return { ok: true, value: parsed };
}

function readTicketFields(
  record: Readonly<Record<string, unknown>>,
  errors: ValidationError[],
): Ticket | undefined {
  const id = readNonEmptyString(record, "id", "id", "TICKET_INVALID", errors);
  const title = readNonEmptyString(record, "title", "title", "TICKET_INVALID", errors);
  const objective = readNonEmptyString(record, "objective", "objective", "TICKET_INVALID", errors);
  const testIntent = readNonEmptyString(record, "testIntent", "testIntent", "TICKET_INVALID", errors);
  const allowedPaths = readPathList(record, "allowedPaths", "allowedPaths", "TICKET_INVALID", errors, false);
  const contextPaths = readPathList(record, "contextPaths", "contextPaths", "TICKET_INVALID", errors, true);
  const check = readCheck(record, "check", "TICKET_INVALID", errors, CHECK_KEYS);
  if (
    id === undefined ||
    title === undefined ||
    objective === undefined ||
    testIntent === undefined ||
    allowedPaths === undefined ||
    contextPaths === undefined ||
    check === undefined
  ) {
    return undefined;
  }
  return { id, title, objective, testIntent, allowedPaths, contextPaths, check };
}

/**
 * Parse the raw ticket text (already read by the caller) into a typed Ticket.
 * The requestSha256 must match the sha256 of the raw text, binding the ticket
 * to the exact bytes that were approved.
 */
export function parseTicket(raw: string, requestSha256: string): Result<Ticket> {
  const size = byteSize(raw);
  if (size > TICKET_MAX_BYTES) {
    return failJson(
      "EVIDENCE_TOO_LARGE",
      `raw ticket is ${size} bytes, limit is ${TICKET_MAX_BYTES}`,
    );
  }
  if (sha256Hex(raw) !== requestSha256) {
    return failJson(
      "TICKET_INVALID",
      "requestSha256 does not match the sha256 of the raw ticket text",
    );
  }
  const envelope = parseSchemaJson(raw, "TICKET_INVALID", "raw ticket");
  if (!envelope.ok) return envelope;
  const parsed = envelope.value;

  const errors: ValidationError[] = [];
  for (const key of unknownFields(parsed, TICKET_KEYS)) {
    errors.push({ code: "TICKET_INVALID", detail: `unknown field: ${key}` });
  }

  const ticket = readTicketFields(parsed, errors);
  if (errors.length > 0) {
    return { ok: false, error: errors };
  }
  if (ticket === undefined) {
    return failJson("TICKET_INVALID", "invalid ticket");
  }
  return { ok: true, value: ticket };
}

/**
 * Read the evidence of a convention fact: the repository path it was read from
 * and the line inside that path.
 */
function readEvidence<C>(
  record: Readonly<Record<string, unknown>>,
  key: string,
  label: string,
  code: C,
  errors: Rejection<C>[],
): string | undefined {
  const evidence = readNonEmptyString(record, key, label, code, errors);
  if (evidence === undefined) return undefined;
  const split = evidence.lastIndexOf(":");
  const path = evidence.slice(0, split);
  const line = evidence.slice(split + 1);
  if (split === -1 || !isSafeRepositoryPath(path) || !/^[1-9][0-9]*$/.test(line)) {
    errors.push({
      code,
      detail: `${label} must be path:line, got ${JSON.stringify(evidence)}`,
    });
    return undefined;
  }
  return evidence;
}

function readConventionFact<C>(
  record: Readonly<Record<string, unknown>>,
  key: string,
  code: C,
  errors: Rejection<C>[],
): ConventionFact | undefined {
  const value = record[key];
  if (!isRecord(value)) {
    errors.push({ code, detail: `${key} must be a JSON object` });
    return undefined;
  }
  for (const field of unknownFields(value, CONVENTION_FACT_KEYS)) {
    errors.push({ code, detail: `unknown field in ${key}: ${field}` });
  }
  const factValue = readNonEmptyString(value, "value", `${key}.value`, code, errors);
  const evidence = readEvidence(value, "evidence", `${key}.evidence`, code, errors);
  if (factValue === undefined || evidence === undefined) return undefined;
  return { value: factValue, evidence };
}

function readConventions<C>(
  record: Readonly<Record<string, unknown>>,
  key: string,
  code: C,
  errors: Rejection<C>[],
): RunConventions | undefined {
  const value = record[key];
  if (!isRecord(value)) {
    errors.push({ code, detail: `${key} must be a JSON object` });
    return undefined;
  }
  for (const field of unknownFields(value, CONVENTION_KEYS)) {
    errors.push({ code, detail: `unknown field in ${key}: ${field}` });
  }
  const test_framework = readConventionFact(value, "test_framework", code, errors);
  const test_layout_naming = readConventionFact(value, "test_layout_naming", code, errors);
  const source_layout_naming = readConventionFact(value, "source_layout_naming", code, errors);
  const full_suite_command = readConventionFact(value, "full_suite_command", code, errors);
  if (
    test_framework === undefined ||
    test_layout_naming === undefined ||
    source_layout_naming === undefined ||
    full_suite_command === undefined
  ) {
    return undefined;
  }
  return {
    test_framework,
    test_layout_naming,
    source_layout_naming,
    full_suite_command,
  };
}

/**
 * Parse the raw derived ticket text into a typed DerivedTicketDoc: the ticket
 * fields plus the four run conventions the derivation froze.
 */
export function parseDerivedTicket(raw: string): Result<DerivedTicketDoc> {
  const size = byteSize(raw);
  if (size > TICKET_MAX_BYTES) {
    return failJson(
      "EVIDENCE_TOO_LARGE",
      `raw ticket is ${size} bytes, limit is ${TICKET_MAX_BYTES}`,
    );
  }
  const envelope = parseSchemaJson(raw, "TICKET_INVALID", "raw ticket");
  if (!envelope.ok) return envelope;
  const parsed = envelope.value;

  const errors: ValidationError[] = [];
  for (const key of unknownFields(parsed, DERIVED_TICKET_KEYS)) {
    errors.push({ code: "TICKET_INVALID", detail: `unknown field: ${key}` });
  }
  const ticket = readTicketFields(parsed, errors);
  const conventions = readConventions(parsed, "conventions", "TICKET_INVALID", errors);
  if (errors.length > 0) {
    return { ok: false, error: errors };
  }
  if (ticket === undefined || conventions === undefined) {
    return failJson("TICKET_INVALID", "invalid derived ticket");
  }
  return { ok: true, value: { ...ticket, conventions } };
}

/**
 * Parse the raw judge output into a typed JudgeOutput. Findings are coherent
 * when they point inside the diff and match the verdict: verified carries no
 * findings, failed carries at least one.
 */
export function parseJudgeOutput(raw: string, diffFiles: string[]): Result<JudgeOutput> {
  const size = byteSize(raw);
  if (size > JUDGE_OUTPUT_MAX_BYTES) {
    return failJson(
      "EVIDENCE_TOO_LARGE",
      `judge output is ${size} bytes, limit is ${JUDGE_OUTPUT_MAX_BYTES}`,
    );
  }
  const envelope = parseSchemaJson(raw, "JUDGE_OUTPUT_INVALID", "judge output");
  if (!envelope.ok) return envelope;
  const parsed = envelope.value;

  const errors: ValidationError[] = [];
  for (const key of unknownFields(parsed, JUDGE_KEYS)) {
    errors.push({ code: "JUDGE_OUTPUT_INVALID", detail: `unknown field: ${key}` });
  }

  const verdict = parsed["verdict"];
  if (!isFinalVerdict(verdict)) {
    errors.push({
      code: "JUDGE_OUTPUT_INVALID",
      detail: `verdict must be one of ${FINAL_VERDICTS.join(", ")}, got ${JSON.stringify(verdict)}`,
    });
  }
  const summary = readNonEmptyString(parsed, "summary", "summary", "JUDGE_OUTPUT_INVALID", errors);

  const findings: JudgeFinding[] = [];
  const findingsValue = parsed["findings"];
  if (!Array.isArray(findingsValue)) {
    errors.push({ code: "JUDGE_OUTPUT_INVALID", detail: "findings must be an array" });
  } else {
    const diffPaths = new Set(diffFiles);
    for (const entry of findingsValue) {
      if (!isRecord(entry)) {
        errors.push({ code: "JUDGE_OUTPUT_INVALID", detail: "each finding must be a JSON object" });
        continue;
      }
      for (const key of unknownFields(entry, FINDING_KEYS)) {
        errors.push({ code: "JUDGE_OUTPUT_INVALID", detail: `unknown field in finding: ${key}` });
      }
      const area = entry["area"];
      if (!isFindingArea(area)) {
        errors.push({
          code: "JUDGE_OUTPUT_INVALID",
          detail: `finding area must be "scope" or "risk", got ${JSON.stringify(area)}`,
        });
      }
      const path = readNonEmptyString(entry, "path", "finding path", "JUDGE_OUTPUT_INVALID", errors);
      const message = readNonEmptyString(entry, "message", "finding message", "JUDGE_OUTPUT_INVALID", errors);
      if (path !== undefined && !diffPaths.has(path)) {
        errors.push({
          code: "JUDGE_OUTPUT_INVALID",
          detail: `finding path is not part of the diff: ${path}`,
        });
      }
      if (isFindingArea(area) && path !== undefined && message !== undefined) {
        findings.push({ area, path, message });
      }
    }
  }

  if (isFinalVerdict(verdict)) {
    if (verdict === "verified" && findings.length > 0) {
      errors.push({
        code: "JUDGE_OUTPUT_INVALID",
        detail: "a verified verdict must not carry findings",
      });
    }
    if (verdict === "failed" && findings.length === 0) {
      errors.push({
        code: "JUDGE_OUTPUT_INVALID",
        detail: "a failed verdict must carry at least one finding",
      });
    }
  }

  if (errors.length > 0) {
    return { ok: false, error: errors };
  }
  if (summary === undefined || !isFinalVerdict(verdict)) {
    return failJson("JUDGE_OUTPUT_INVALID", "invalid judge output");
  }
  return { ok: true, value: { verdict, summary, findings } };
}

/**
 * Check the raw diff against its evidence size limit. The diff is never
 * truncated: oversize fails closed.
 */
export function parseDiff(raw: string): Result<string> {
  const size = byteSize(raw);
  if (size > DIFF_MAX_BYTES) {
    return failJson(
      "EVIDENCE_TOO_LARGE",
      `diff is ${size} bytes, limit is ${DIFF_MAX_BYTES}`,
    );
  }
  return { ok: true, value: raw };
}

// --- Run and attempt documents: the closed schemas the durable runtime keeps ---

/**
 * Closed vocabulary of run lifecycle states. An open run names no verdict; a
 * completed one carries the final verdict that closed it.
 */
export type RunLifecycle =
  | { status: "open" }
  | { status: "completed"; verdict: FinalVerdict };

/** Closed vocabulary of run execution states. */
export type RunExecution = "idle" | "running";

/** Closed vocabulary of what one recorded transition did. */
export type RunOutcome = "admitted" | "advanced" | "completed" | "rejected";

/**
 * One entry of the run's transition history. The revision it records is the one
 * the transition produced, so the history carries the run's monotonic revision
 * entry by entry and its newest entry carries the current one.
 */
export interface RunTransition {
  revision: number;
  at: string;
  outcome: RunOutcome;
}

/** Closed vocabulary of how one check ended, as an approval carries it. */
export type RunCheckOutcome =
  | { kind: "exit"; code: number }
  | { kind: "timeout" }
  | { kind: "spawn_error"; message: string };

/** One check exactly as it ran: the baseline an approval was granted over. */
export interface RunCheckReceipt {
  argv: string[];
  cwd: string;
  startedAt: string;
  durationMs: number;
  outcome: RunCheckOutcome;
  stdout: string;
  stderr: string;
}

/**
 * The human approval the run document holds: who granted it, the instant it was
 * granted, the hash of the goal it binds and the baseline it was granted over.
 * One run holds at most one, so an approval is never replaced behind the back
 * of the human who granted it.
 */
export interface RunApproval {
  approver: string;
  approvedAt: string;
  goalSha256: string;
  baseline: RunCheckReceipt;
}

/**
 * What the seat's check and the guard's measurement found when they did not
 * agree: both outcomes are kept, so the disagreement is reported instead of
 * resolved by dropping one of them.
 */
export interface CheckDisagreement {
  code: "CHECK_DISAGREEMENT";
  seat: RunCheckOutcome;
  guard: RunCheckOutcome;
}

/**
 * The last refusal the run document holds: the closed code the step recorded and
 * the phase it occurred in, with the prose that explains it, the paths the
 * rejection blamed and the instant it was recorded.
 */
export interface RunRefusal {
  phase: Phase;
  code: DomainRejectionCode | ProtocolErrorCode;
  reason: string;
  paths: string[];
  at: string;
}

/** The run document: one run, from its first admission to the verdict that closes it. */
export interface RunDoc {
  schemaVersion: 1;
  runId: string;
  /** The chain of rounds this run belongs to, and the place this run holds in it. */
  chainId: string;
  round: number;
  /** The run this one follows, and the store it left, or null on the first round. */
  previousRunId: string | null;
  previousStore: string | null;
  /** The request, verbatim, and the sha256 that binds the run to those exact bytes. */
  request: string;
  requestSha256: string;
  expectedBranch: string;
  baseCommit: string;
  lifecycle: RunLifecycle;
  execution: RunExecution;
  /** The baseline this round measured before its first attempt, or null until it did. */
  baseline: RunCheckReceipt | null;
  /** The human approval the run holds, or null while none was granted. */
  approval: RunApproval | null;
  /** The last refusal the run recorded, or null while nothing was refused. */
  refusal: RunRefusal | null;
  /** Where the seat's check and the guard's measurement parted ways, or null while they agree. */
  disagreement: CheckDisagreement | null;
  revision: number;
  history: RunTransition[];
}

/** Closed vocabulary of attempt roles: what an attempt is allowed to touch. */
export type AttemptRole = "implementer" | "verifier";

/** What one attempt may read and write; a verifier writes nothing. */
export interface AttemptPolicyDoc {
  schemaVersion: 1;
  runId: string;
  attempt: number;
  role: AttemptRole;
  readablePaths: string[];
  writablePaths: string[];
}

/**
 * The codes a store document can be rejected with. A document that does not
 * match its closed schema mutates nothing, so the protocol family applies, and a
 * version this build cannot read reuses the shared SCHEMA_UNSUPPORTED gate.
 */
export type DocumentRejectionCode = DomainRejectionCode | ProtocolErrorCode;

/** A store document rejection: a closed code plus the prose of the defect. */
export interface DocumentError {
  code: DocumentRejectionCode;
  detail: string;
}

/** Closed result union for the store documents: either a value or its defects. */
export type DocumentResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: DocumentError[] };

const RUN_KEYS: readonly string[] = [
  "schemaVersion",
  "runId",
  "chainId",
  "round",
  "previousRunId",
  "previousStore",
  "request",
  "requestSha256",
  "expectedBranch",
  "baseCommit",
  "lifecycle",
  "execution",
  "baseline",
  "approval",
  "refusal",
  "disagreement",
  "revision",
  "history",
];
const TRANSITION_KEYS: readonly string[] = ["revision", "at", "outcome"];
const LIFECYCLE_KEYS: readonly string[] = ["status", "verdict"];
const APPROVAL_KEYS: readonly string[] = ["approver", "approvedAt", "goalSha256", "baseline"];
const DISAGREEMENT_KEYS: readonly string[] = ["code", "seat", "guard"];
const REFUSAL_KEYS: readonly string[] = ["phase", "code", "reason", "paths", "at"];
const RECEIPT_KEYS: readonly string[] = [
  "argv",
  "cwd",
  "startedAt",
  "durationMs",
  "outcome",
  "stdout",
  "stderr",
];
const EXIT_OUTCOME_KEYS: readonly string[] = ["kind", "code"];
const TIMEOUT_OUTCOME_KEYS: readonly string[] = ["kind"];
const SPAWN_ERROR_OUTCOME_KEYS: readonly string[] = ["kind", "message"];
const ATTEMPT_KEYS: readonly string[] = [
  "schemaVersion",
  "runId",
  "attempt",
  "role",
  "readablePaths",
  "writablePaths",
];

const RUN_OUTCOMES: readonly string[] = ["admitted", "advanced", "completed", "rejected"];
const RUN_EXECUTIONS: readonly string[] = ["idle", "running"];
const ATTEMPT_ROLES: readonly string[] = ["implementer", "verifier"];
const LIFECYCLE_STATUSES: readonly string[] = ["open", "completed"];

/**
 * The closed vocabulary a recorded refusal names: both families a receipt can
 * carry, read from the one declaration in codes.ts rather than restated here.
 */
const REFUSAL_CODES: readonly string[] = [...DOMAIN_REJECTION_CODES, ...PROTOCOL_ERROR_CODES];

function failDocument(code: DocumentRejectionCode, detail: string): DocumentResult<never> {
  return { ok: false, error: [{ code, detail }] };
}

/**
 * Shared envelope for the store documents: parse the text, require a JSON
 * object, and refuse a schemaVersion this build does not read.
 */
function parseDocumentJson(raw: string, label: string): DocumentResult<JsonObject> {
  let parsed: JsonValue;
  try {
    parsed = JSON.parse(raw) as JsonValue;
  } catch {
    return failDocument("STORE_INCONSISTENT", `${label} is not valid JSON`);
  }
  if (!isRecord(parsed)) {
    return failDocument("STORE_INCONSISTENT", `${label} is not a JSON object`);
  }
  if (parsed["schemaVersion"] !== 1) {
    return failDocument(
      "SCHEMA_UNSUPPORTED",
      `schemaVersion must be exactly 1, got ${JSON.stringify(parsed["schemaVersion"])}`,
    );
  }
  return { ok: true, value: parsed };
}

/** Read a whole number that is at least `min`, never a fraction and never a string. */
function readInteger(
  value: JsonValue | undefined,
  label: string,
  min: number,
  errors: DocumentError[],
): number | undefined {
  if (typeof value === "number" && Number.isSafeInteger(value) && value >= min) return value;
  errors.push({
    code: "STORE_INCONSISTENT",
    detail: `${label} must be an integer of at least ${min}, got ${JSON.stringify(value)}`,
  });
  return undefined;
}

function readLifecycle(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunLifecycle | undefined {
  if (!isRecord(value)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: "lifecycle must be a JSON object" });
    return undefined;
  }
  for (const key of unknownFields(value, LIFECYCLE_KEYS)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in lifecycle: ${key}` });
  }
  const status = value["status"];
  if (status === "open") {
    if (Object.hasOwn(value, "verdict")) {
      errors.push({
        code: "STORE_INCONSISTENT",
        detail: "an open lifecycle carries no verdict",
      });
      return undefined;
    }
    return { status: "open" };
  }
  if (status === "completed") {
    const verdict = value["verdict"];
    if (!isFinalVerdict(verdict)) {
      errors.push({
        code: "STORE_INCONSISTENT",
        detail: `a completed lifecycle needs a verdict of ${FINAL_VERDICTS.join(", ")}, got ${JSON.stringify(verdict)}`,
      });
      return undefined;
    }
    return { status: "completed", verdict };
  }
  errors.push({
    code: "STORE_INCONSISTENT",
    detail: `lifecycle status must be one of ${LIFECYCLE_STATUSES.join(", ")}, got ${JSON.stringify(status)}`,
  });
  return undefined;
}

function readRunExecution(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunExecution | undefined {
  if (typeof value === "string" && RUN_EXECUTIONS.includes(value)) return value as RunExecution;
  errors.push({
    code: "STORE_INCONSISTENT",
    detail: `execution must be one of ${RUN_EXECUTIONS.join(", ")}, got ${JSON.stringify(value)}`,
  });
  return undefined;
}

/** Read a whole number of any sign, as a check's exit code carries. */
function readWholeNumber(
  value: JsonValue | undefined,
  label: string,
  errors: DocumentError[],
): number | undefined {
  if (typeof value === "number" && Number.isSafeInteger(value)) return value;
  errors.push({
    code: "STORE_INCONSISTENT",
    detail: `${label} must be a whole number, got ${JSON.stringify(value)}`,
  });
  return undefined;
}

/** Read a non-negative number of milliseconds, as a check receipt records one. */
function readMilliseconds(
  value: JsonValue | undefined,
  label: string,
  errors: DocumentError[],
): number | undefined {
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) return value;
  errors.push({
    code: "STORE_INCONSISTENT",
    detail: `${label} must be a number of milliseconds, got ${JSON.stringify(value)}`,
  });
  return undefined;
}

/** Read a list of strings that names no repository paths, such as a command's argv. */
function readTextList(
  record: JsonObject,
  key: string,
  label: string,
  errors: DocumentError[],
  allowEmpty: boolean,
): string[] | undefined {
  const value = record[key];
  if (!isStringArray(value)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `${label} must be an array of strings` });
    return undefined;
  }
  if (!allowEmpty && value.length === 0) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `${label} must not be empty` });
  }
  return [...value];
}

/** Read a string that may be empty, such as a check's captured output. */
function readString(
  record: JsonObject,
  key: string,
  label: string,
  errors: DocumentError[],
): string | undefined {
  const value = record[key];
  if (typeof value === "string") return value;
  errors.push({ code: "STORE_INCONSISTENT", detail: `${label} must be a string` });
  return undefined;
}

/** One check outcome, as the closed vocabulary holds it. */
function readCheckOutcome(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunCheckOutcome | undefined {
  if (!isRecord(value)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: "a check outcome must be a JSON object" });
    return undefined;
  }
  const kind = value["kind"];
  if (kind === "exit") {
    for (const key of unknownFields(value, EXIT_OUTCOME_KEYS)) {
      errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in check outcome: ${key}` });
    }
    const code = readWholeNumber(value["code"], "a check exit code", errors);
    return code === undefined ? undefined : { kind: "exit", code };
  }
  if (kind === "timeout") {
    for (const key of unknownFields(value, TIMEOUT_OUTCOME_KEYS)) {
      errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in check outcome: ${key}` });
    }
    return { kind: "timeout" };
  }
  if (kind === "spawn_error") {
    for (const key of unknownFields(value, SPAWN_ERROR_OUTCOME_KEYS)) {
      errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in check outcome: ${key}` });
    }
    const message = readNonEmptyString(
      value,
      "message",
      "a spawn error message",
      "STORE_INCONSISTENT",
      errors,
    );
    return message === undefined ? undefined : { kind: "spawn_error", message };
  }
  errors.push({
    code: "STORE_INCONSISTENT",
    detail: `a check outcome names no kind this build knows: ${JSON.stringify(kind)}`,
  });
  return undefined;
}

/** The receipt of one check, exactly as it ran: the baseline an approval carries. */
function readCheckReceipt(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunCheckReceipt | undefined {
  if (!isRecord(value)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: "the baseline receipt must be a JSON object" });
    return undefined;
  }
  for (const key of unknownFields(value, RECEIPT_KEYS)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in the baseline receipt: ${key}` });
  }
  const argv = readTextList(value, "argv", "the baseline argv", errors, false);
  const cwd = readNonEmptyString(value, "cwd", "the baseline cwd", "STORE_INCONSISTENT", errors);
  const startedAt = readNonEmptyString(
    value,
    "startedAt",
    "the baseline startedAt",
    "STORE_INCONSISTENT",
    errors,
  );
  const durationMs = readMilliseconds(value["durationMs"], "the baseline durationMs", errors);
  const outcome = readCheckOutcome(value["outcome"], errors);
  const stdout = readString(value, "stdout", "the baseline stdout", errors);
  const stderr = readString(value, "stderr", "the baseline stderr", errors);
  if (
    argv === undefined ||
    cwd === undefined ||
    startedAt === undefined ||
    durationMs === undefined ||
    outcome === undefined ||
    stdout === undefined ||
    stderr === undefined
  ) {
    return undefined;
  }
  return { argv, cwd, startedAt, durationMs, outcome, stdout, stderr };
}

/**
 * A field that names a run or a store, or null when it names none: the first
 * round of a chain follows no run and no store.
 */
function readNullableString(
  record: JsonObject,
  key: string,
  label: string,
  errors: DocumentError[],
): string | null | undefined {
  if (record[key] === null) return null;
  return readNonEmptyString(record, key, label, "STORE_INCONSISTENT", errors);
}

/** The baseline a round measured before its first attempt, or null until it measured one. */
function readRoundBaseline(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunCheckReceipt | null | undefined {
  if (value === null) return null;
  return readCheckReceipt(value, errors);
}

/**
 * Where the seat's check and the guard's measurement parted ways, or null while
 * they agree: both outcomes are read through the closed vocabulary a receipt carries.
 */
function readDisagreement(
  value: JsonValue | undefined,
  errors: DocumentError[],
): CheckDisagreement | null | undefined {
  if (value === null) return null;
  if (!isRecord(value)) {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: "the disagreement must be a JSON object or null",
    });
    return undefined;
  }
  for (const key of unknownFields(value, DISAGREEMENT_KEYS)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in the disagreement: ${key}` });
  }
  const code = value["code"];
  if (code !== "CHECK_DISAGREEMENT") {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: `the disagreement code must be CHECK_DISAGREEMENT, got ${JSON.stringify(code)}`,
    });
    return undefined;
  }
  const seat = readCheckOutcome(value["seat"], errors);
  const guard = readCheckOutcome(value["guard"], errors);
  if (seat === undefined || guard === undefined) return undefined;
  return { code: "CHECK_DISAGREEMENT", seat, guard };
}

/** The human approval the run holds, or null while none was granted. */
function readApproval(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunApproval | null | undefined {
  if (value === null) return null;
  if (!isRecord(value)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: "approval must be a JSON object or null" });
    return undefined;
  }
  for (const key of unknownFields(value, APPROVAL_KEYS)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in approval: ${key}` });
  }
  const approver = readNonEmptyString(
    value,
    "approver",
    "the approver",
    "STORE_INCONSISTENT",
    errors,
  );
  const approvedAt = readNonEmptyString(
    value,
    "approvedAt",
    "the approval instant",
    "STORE_INCONSISTENT",
    errors,
  );
  const goalSha256 = readNonEmptyString(
    value,
    "goalSha256",
    "the approval's goal hash",
    "STORE_INCONSISTENT",
    errors,
  );
  const baseline = readCheckReceipt(value["baseline"], errors);
  if (
    approver === undefined ||
    approvedAt === undefined ||
    goalSha256 === undefined ||
    baseline === undefined
  ) {
    return undefined;
  }
  return { approver, approvedAt, goalSha256, baseline };
}

/** The last refusal the run recorded, or null while nothing was refused. */
function readRefusal(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunRefusal | null | undefined {
  if (value === null) return null;
  if (!isRecord(value)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: "refusal must be a JSON object or null" });
    return undefined;
  }
  for (const key of unknownFields(value, REFUSAL_KEYS)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in refusal: ${key}` });
  }
  const phaseValue = value["phase"];
  const phase =
    typeof phaseValue === "string" && PHASES.some((candidate) => candidate === phaseValue)
      ? (phaseValue as Phase)
      : undefined;
  if (phase === undefined) {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: `a refusal names one of ${PHASES.join(", ")}, got ${JSON.stringify(phaseValue)}`,
    });
  }
  const codeValue = value["code"];
  const code =
    typeof codeValue === "string" && REFUSAL_CODES.includes(codeValue)
      ? (codeValue as DomainRejectionCode | ProtocolErrorCode)
      : undefined;
  if (code === undefined) {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: `the refusal code names no code of the closed vocabulary: ${JSON.stringify(codeValue)}`,
    });
  }
  const reason = readNonEmptyString(
    value,
    "reason",
    "the refusal reason",
    "STORE_INCONSISTENT",
    errors,
  );
  const paths = readPathList(
    value,
    "paths",
    "the refusal paths",
    "STORE_INCONSISTENT",
    errors,
    true,
  );
  const at = readNonEmptyString(
    value,
    "at",
    "the refusal instant",
    "STORE_INCONSISTENT",
    errors,
  );
  if (
    phase === undefined ||
    code === undefined ||
    reason === undefined ||
    paths === undefined ||
    at === undefined
  ) {
    return undefined;
  }
  return { phase, code, reason, paths, at };
}

/** The history is the run's revision, entry by entry: strictly increasing, oldest first. */
function readHistory(
  value: JsonValue | undefined,
  errors: DocumentError[],
): RunTransition[] | undefined {
  if (!Array.isArray(value)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: "history must be an array" });
    return undefined;
  }
  const transitions: RunTransition[] = [];
  for (const entry of value) {
    if (!isRecord(entry)) {
      errors.push({ code: "STORE_INCONSISTENT", detail: "each transition must be a JSON object" });
      continue;
    }
    for (const key of unknownFields(entry, TRANSITION_KEYS)) {
      errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field in transition: ${key}` });
    }
    const revision = readInteger(entry["revision"], "transition revision", 1, errors);
    const at = readNonEmptyString(entry, "at", "transition at", "STORE_INCONSISTENT", errors);
    const outcome = entry["outcome"];
    if (!(typeof outcome === "string" && RUN_OUTCOMES.includes(outcome))) {
      errors.push({
        code: "STORE_INCONSISTENT",
        detail: `transition outcome must be one of ${RUN_OUTCOMES.join(", ")}, got ${JSON.stringify(outcome)}`,
      });
      continue;
    }
    if (revision === undefined || at === undefined) continue;
    const previous = transitions.at(-1);
    if (previous !== undefined && revision <= previous.revision) {
      errors.push({
        code: "STORE_INCONSISTENT",
        detail: `transition revisions must increase, got ${previous.revision} then ${revision}`,
      });
      continue;
    }
    transitions.push({ revision, at, outcome: outcome as RunOutcome });
  }
  return transitions;
}

/**
 * The first round of a chain starts it: it follows no run and no store.
 */
function checkRoundLinks(
  round: number,
  previousRunId: string | null,
  previousStore: string | null,
  errors: DocumentError[],
): void {
  if (round !== 1) return;
  if (previousRunId === null && previousStore === null) return;
  errors.push({
    code: "STORE_INCONSISTENT",
    detail: `the first round of a chain follows no run and no store, got ${JSON.stringify(previousRunId)} and ${JSON.stringify(previousStore)}`,
  });
}

/** The revision counts the transitions recorded so far, and the newest entry carries it. */
function checkRevision(
  revision: number,
  history: readonly RunTransition[],
  errors: DocumentError[],
): void {
  const newest = history.at(-1);
  if (revision === 0) {
    if (history.length > 0) {
      errors.push({
        code: "STORE_INCONSISTENT",
        detail: "a run at revision 0 has no transition history",
      });
    }
    return;
  }
  if (newest === undefined || newest.revision !== revision) {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: `revision ${revision} must be the newest recorded transition, got ${newest?.revision ?? "none"}`,
    });
  }
}

/**
 * Parse the stored run document into a typed RunDoc. The requestSha256 must
 * match the sha256 of the request, binding the run to the exact bytes it was
 * admitted for.
 */
export function parseRunDoc(raw: string): DocumentResult<RunDoc> {
  const envelope = parseDocumentJson(raw, "run document");
  if (!envelope.ok) return envelope;
  const parsed = envelope.value;

  const errors: DocumentError[] = [];
  for (const key of unknownFields(parsed, RUN_KEYS)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field: ${key}` });
  }

  const runId = readNonEmptyString(parsed, "runId", "runId", "STORE_INCONSISTENT", errors);
  const chainId = readNonEmptyString(
    parsed,
    "chainId",
    "chainId",
    "STORE_INCONSISTENT",
    errors,
  );
  const round = readInteger(parsed["round"], "round", 1, errors);
  const previousRunId = readNullableString(parsed, "previousRunId", "previousRunId", errors);
  const previousStore = readNullableString(parsed, "previousStore", "previousStore", errors);
  const request = readNonEmptyString(parsed, "request", "request", "STORE_INCONSISTENT", errors);
  const requestSha256 = readNonEmptyString(
    parsed,
    "requestSha256",
    "requestSha256",
    "STORE_INCONSISTENT",
    errors,
  );
  const expectedBranch = readNonEmptyString(
    parsed,
    "expectedBranch",
    "expectedBranch",
    "STORE_INCONSISTENT",
    errors,
  );
  const baseCommit = readNonEmptyString(
    parsed,
    "baseCommit",
    "baseCommit",
    "STORE_INCONSISTENT",
    errors,
  );
  const lifecycle = readLifecycle(parsed["lifecycle"], errors);
  const execution = readRunExecution(parsed["execution"], errors);
  const baseline = readRoundBaseline(parsed["baseline"], errors);
  const approval = readApproval(parsed["approval"], errors);
  const refusal = readRefusal(parsed["refusal"], errors);
  const disagreement = readDisagreement(parsed["disagreement"], errors);
  const revision = readInteger(parsed["revision"], "revision", 0, errors);
  const history = readHistory(parsed["history"], errors);

  if (request !== undefined && requestSha256 !== undefined && sha256Hex(request) !== requestSha256) {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: "requestSha256 does not match the sha256 of the request",
    });
  }
  if (revision !== undefined && history !== undefined) {
    checkRevision(revision, history, errors);
  }
  if (round !== undefined && previousRunId !== undefined && previousStore !== undefined) {
    checkRoundLinks(round, previousRunId, previousStore, errors);
  }

  if (errors.length > 0) return { ok: false, error: errors };
  if (
    runId === undefined ||
    chainId === undefined ||
    round === undefined ||
    previousRunId === undefined ||
    previousStore === undefined ||
    request === undefined ||
    requestSha256 === undefined ||
    expectedBranch === undefined ||
    baseCommit === undefined ||
    lifecycle === undefined ||
    execution === undefined ||
    baseline === undefined ||
    approval === undefined ||
    refusal === undefined ||
    disagreement === undefined ||
    revision === undefined ||
    history === undefined
  ) {
    return failDocument("STORE_INCONSISTENT", "invalid run document");
  }
  return {
    ok: true,
    value: {
      schemaVersion: 1,
      runId,
      chainId,
      round,
      previousRunId,
      previousStore,
      request,
      requestSha256,
      expectedBranch,
      baseCommit,
      lifecycle,
      execution,
      baseline,
      approval,
      refusal,
      disagreement,
      revision,
      history,
    },
  };
}

/**
 * Parse the stored attempt policy into a typed AttemptPolicyDoc. An attempt can
 * write only what it may read, and a verifier attempt writes nothing.
 */
export function parseAttemptPolicy(raw: string): DocumentResult<AttemptPolicyDoc> {
  const envelope = parseDocumentJson(raw, "attempt policy");
  if (!envelope.ok) return envelope;
  const parsed = envelope.value;

  const errors: DocumentError[] = [];
  for (const key of unknownFields(parsed, ATTEMPT_KEYS)) {
    errors.push({ code: "STORE_INCONSISTENT", detail: `unknown field: ${key}` });
  }

  const runId = readNonEmptyString(parsed, "runId", "runId", "STORE_INCONSISTENT", errors);
  const attempt = readInteger(parsed["attempt"], "attempt", 1, errors);
  const roleValue = parsed["role"];
  const role =
    typeof roleValue === "string" && ATTEMPT_ROLES.includes(roleValue)
      ? (roleValue as AttemptRole)
      : undefined;
  if (role === undefined) {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: `role must be one of ${ATTEMPT_ROLES.join(", ")}, got ${JSON.stringify(roleValue)}`,
    });
  }
  const readablePaths = readPathList(
    parsed,
    "readablePaths",
    "readablePaths",
    "STORE_INCONSISTENT",
    errors,
    false,
  );
  const writablePaths = readPathList(
    parsed,
    "writablePaths",
    "writablePaths",
    "STORE_INCONSISTENT",
    errors,
    true,
  );

  if (readablePaths !== undefined && writablePaths !== undefined) {
    const readable = new Set(readablePaths);
    for (const path of writablePaths) {
      if (!readable.has(path)) {
        errors.push({
          code: "STORE_INCONSISTENT",
          detail: `writable path is not readable: ${path}`,
        });
      }
    }
  }
  if (role === "verifier" && writablePaths !== undefined && writablePaths.length > 0) {
    errors.push({
      code: "STORE_INCONSISTENT",
      detail: "a verifier attempt may not name writable paths",
    });
  }

  if (errors.length > 0) return { ok: false, error: errors };
  if (
    runId === undefined ||
    attempt === undefined ||
    role === undefined ||
    readablePaths === undefined ||
    writablePaths === undefined
  ) {
    return failDocument("STORE_INCONSISTENT", "invalid attempt policy");
  }
  return {
    ok: true,
    value: { schemaVersion: 1, runId, attempt, role, readablePaths, writablePaths },
  };
}
