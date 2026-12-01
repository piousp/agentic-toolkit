import type { Models } from "@earendil-works/pi-ai";
import { defineTool } from "@earendil-works/pi-durable";
import type { ModelRef, ToolRegistration } from "@earendil-works/pi-durable";

import { JUDGE_OUTPUT_MAX_BYTES, byteSize } from "./bytes.ts";
import type { DomainRejectionCode } from "./codes.ts";
import type { HarnessOpener } from "./harness.ts";
import { createSeatDriver } from "./seatDriver.ts";
import { createSeatTools, resolveSeatModel } from "./seats.ts";
import type { SeatAnswerToolName } from "./seats.ts";
import type { Result, Ticket, ValidationError } from "./schema.ts";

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

// --- The review seat ---

/** The environment prefix the reviewer's pair is named after. */
export const REVIEWER_SEAT = "ATELIER_REVIEWER";

/** The environment prefix the qa seat's pair is named after. */
export const QA_SEAT = "ATELIER_QA";

/** The answer tool a review seat replies through. */
export const REVIEW_TOOL: SeatAnswerToolName = "report_review";

/** The environment prefix each review seat's pair is named after. */
const SEAT_PREFIXES: Readonly<Record<ReviewSeat, string>> = {
  reviewer: REVIEWER_SEAT,
  qa: QA_SEAT,
};

/** The standing instruction of a review seat: its job, and nothing about one call. */
export const REVIEW_INSTRUCTIONS =
  "You are reviewing one change and you change nothing in the workspace: every tool you are given reads it, and a review that edits a file is not a review.\n" +
  "Read what you need inside the workspace, and answer with report_review and nothing else: the seat you answer for, a summary of the change, and one finding for each defect you found, each pointing at a path and a line of the change.\n" +
  "A review you only describe in prose is not recorded: nothing reads your answer, so the pass ends with no review.";

/** The change one review pass is consulted about: the patch, and the paths it touched. */
export interface ReviewDiff {
  /** The diff itself, written out, so the seat reviews the change instead of a summary of it. */
  readonly patch: string;
  /** The workspace-relative paths the diff touched, which every finding must name one of. */
  readonly files: readonly string[];
}

/** What one review pass is handed: the ticket it reviews against, and the change. */
export interface ReviewInput {
  readonly ticket: Ticket;
  readonly diff: ReviewDiff;
}

/** The handle one review pass is consulted through: the pair it runs on and the one way it answers. */
export interface SeatedReview {
  readonly model: ModelRef;
  review(input: ReviewInput): Promise<Result<ReviewOutput>>;
}

/** The entries of a list, without repetitions and in one order, as a scope is built from them. */
function uniqueSorted(values: readonly string[]): string[] {
  return [...new Set(values)].sort();
}

/** What the shell hands a review seat. */
export interface ReviewSeatOptions {
  /** Which of the two review seats is staffed. */
  readonly seat: ReviewSeat;
  /** The environment variables the seat's pair is resolved from, and nothing else. */
  readonly environment: Readonly<Record<string, string | undefined>>;
  /** The model client every conversation's generation runs through. */
  readonly models: Models;
  /** The workspace root: the directory the seat runs in and may not leave. */
  readonly workspace: string;
  /** The run's store: the file this seat keeps its conversation in. */
  readonly store: string;
  /** How many times one conversation may be cut off before the package ends it. */
  readonly restartLimit: number;
  /** How one conversation's Harness is opened. Default: over the run's store. */
  readonly open?: HarnessOpener;
}

/**
 * Build one review seat, or refuse it.
 *
 * A missing or unheld pair is refused here, before any conversation exists, and
 * the review a conversation that recorded nothing ends with is the seat's own.
 */
export function createReviewSeat(options: ReviewSeatOptions): Result<SeatedReview> {
  const prefix = SEAT_PREFIXES[options.seat];
  const resolved = resolveSeatModel(options.environment, options.models, prefix);
  if (!resolved.ok) return resolved;
  const built = createSeatDriver({
    seat: prefix,
    environment: options.environment,
    models: options.models,
    workspace: options.workspace,
    store: options.store,
    restartLimit: options.restartLimit,
    answerTool: REVIEW_TOOL,
    ...(options.open === undefined ? {} : { open: options.open }),
  });
  if (!built.ok) return built;
  const conversations = built.value;
  const model = resolved.value;
  const workspace = options.workspace;
  return {
    ok: true,
    value: {
      model,
      async review(input: ReviewInput): Promise<Result<ReviewOutput>> {
        const recorded: RecordedReview = { doc: null };
        const tools = [
          ...createSeatTools({
            workspace,
            readablePaths: uniqueSorted([
              ...input.ticket.allowedPaths,
              ...input.ticket.contextPaths,
            ]),
          }),
          reviewTool(recorded, input.diff.files, options.seat),
        ];
        const conversation = await conversations.open({
          model,
          tools,
          instructions: REVIEW_INSTRUCTIONS,
          cwd: workspace,
        });
        await conversation.ask(reviewPrompt(input, workspace, options.seat));
        const doc = recorded.doc;
        if (doc === null) return pending();
        return { ok: true, value: doc };
      },
    },
  };
}

/** The description the answer tool is offered with: what to call, and with what. */
const REVIEW_DESCRIPTION =
  "Report the review you made of the change. Call it once, with the whole review: the seat you answer for, a summary of the change, and one finding for each defect, each naming a path the diff touched and a line of it.";

/**
 * The parameters of the answer tool: the closed review document, so a field the
 * parser does not read is refused by the tool's own schema before the document is
 * ever validated.
 */
const REVIEW_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  required: ["schemaVersion", "seat", "summary", "findings"],
  properties: {
    schemaVersion: { type: "integer", const: 1 },
    seat: { type: "string", enum: ["reviewer", "qa"] },
    summary: { type: "string", minLength: 1 },
    findings: {
      type: "array",
      items: {
        type: "object",
        additionalProperties: false,
        required: ["severity", "path", "line", "message"],
        properties: {
          severity: { type: "string", enum: ["BLOCK", "HIGH", "MEDIUM", "LOW"] },
          path: { type: "string", minLength: 1 },
          line: { type: "integer" },
          message: { type: "string", minLength: 1 },
        },
      },
    },
  },
} as const;

/** The document one review pass has recorded so far: the review the tool validated. */
interface RecordedReview {
  doc: ReviewOutput | null;
}

/**
 * The one way a review seat answers: the document, validated against the paths the
 * diff touched, and recorded.
 *
 * The arguments are read back as the text the parser takes, so a model that
 * answered with the document as an object and one that answered with it as text
 * are read the same way. The parsed document is what the review keeps, and the
 * model is told which review it recorded. A document the parser refuses records
 * nothing, and neither does a document of the other seat: the conversation goes on
 * and the pass ends with no review.
 */
function reviewTool(
  recorded: RecordedReview,
  diffFiles: readonly string[],
  seat: ReviewSeat,
): ToolRegistration {
  return defineTool({
    name: REVIEW_TOOL,
    description: REVIEW_DESCRIPTION,
    parameters: REVIEW_PARAMETERS,
    execute: async (args: unknown) => {
      const parsed = parseReviewOutput(argumentText(args), diffFiles);
      if (!parsed.ok) throw refusedDocument(parsed.error);
      if (parsed.value.seat !== seat) {
        throw new ReviewRefused(
          "SCHEMA_UNSUPPORTED",
          `the review of the ${parsed.value.seat} seat, reported to the ${seat} seat: a seat reports the seat it is`,
        );
      }
      recorded.doc = parsed.value;
      return {
        output: [
          {
            type: "text" as const,
            text: `recorded the review of ${parsed.value.seat}: ${parsed.value.summary}`,
          },
        ],
      };
    },
  });
}

/** The refusal an invalid document earns: the closed code, with its first defect. */
function refusedDocument(errors: readonly ValidationError[]): ReviewRefused {
  const first = errors[0];
  return new ReviewRefused(
    first?.code ?? "SCHEMA_UNSUPPORTED",
    first?.detail ?? "the review does not match its closed document",
  );
}

/** The answer tool's arguments, read back as the document text the parser takes. */
function argumentText(args: unknown): string {
  if (typeof args === "string") return args;
  return JSON.stringify(args ?? null) ?? "null";
}

/**
 * The refusal a review pass that recorded no document ends with: the run keeps no
 * review, because none was recorded and none is invented from the prose the model
 * wrote instead.
 */
function pending(): Result<never> {
  return {
    ok: false,
    error: [
      {
        code: "SCHEMA_UNSUPPORTED",
        detail: "the review seat answered without a review document",
      },
    ],
  };
}

/**
 * The text one review pass receives: the seat it answers for, the ticket it reviews
 * against verbatim, the paths the diff touched, the patch itself, the workspace the
 * seat reads inside, and the one way to answer.
 *
 * The patch is written out, so the seat reviews the change instead of a summary of
 * it: a seat that cannot see the diff cannot review it.
 */
export function reviewPrompt(
  input: ReviewInput,
  workspace: string,
  seat: ReviewSeat,
): string {
  return [
    "# Review",
    "",
    "## Seat",
    "",
    seat,
    "",
    "## Ticket",
    "",
    "```json",
    JSON.stringify(input.ticket, null, 2),
    "```",
    "",
    "## Diff paths",
    "",
    ...input.diff.files.map((path) => `- ${path}`),
    "",
    "## Patch",
    "",
    "```diff",
    input.diff.patch,
    "```",
    "",
    "## Workspace",
    "",
    workspace,
    "",
    `Answer with ${REVIEW_TOOL} and nothing else, and report the seat you answer for: ${seat}. Every finding names a path the diff touched and a line of it.`,
    "",
  ].join("\n");
}

/** A refusal a review seat raises: a closed code and the prose that goes with it. */
export class ReviewRefused extends Error {
  readonly code: DomainRejectionCode;

  constructor(code: DomainRejectionCode, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "ReviewRefused";
    this.code = code;
  }
}
