import type {
  SqliteDatabase,
  SqliteExecutor,
} from "@earendil-works/pi-durable/storage/sqlite";
import { openNodeSqliteDatabase } from "@earendil-works/pi-durable/storage/sqlite/node";

import { sha256Hex } from "./bytes.ts";
import { DOMAIN_REJECTION_CODES } from "./codes.ts";
import type { DomainRejectionCode, ProtocolErrorCode } from "./codes.ts";
import { isEngine, parseDecisionDocument } from "./decider.ts";
import type { DecisionDocument, DecisionScope, Engine } from "./decider.ts";
import { parseReviewOutput } from "./review.ts";
import type { ReviewOutput, ReviewSeat } from "./review.ts";
import { parseAttemptPolicy, parseDerivedTicket, parseRunDoc } from "./schema.ts";
import type {
  AttemptPolicyDoc,
  AttemptRole,
  CheckDisagreement,
  DerivedTicketDoc,
  DocumentError,
  DocumentRejectionCode,
  DocumentResult,
  FinalVerdict,
  GuardStatus,
  RunApproval,
  RunCheckReceipt,
  RunDoc,
  RunExecution,
  RunLifecycle,
  RunOutcome,
  RunRefusal,
  RunTransition,
} from "./schema.ts";

/**
 * The durable runtime: the store the rest of the pipeline commits through.
 *
 * It owns one SQLite file, opened through the durable package's own adapter, and
 * keeps its artifacts in that file beside the package's schema: the run
 * document, one attempt policy document per admitted attempt, the reference of
 * the conversation the run works in, one answer and one interruption count per
 * attempt, the judgement the verdict phase closed on, and the receipt of every
 * request id the store has answered. Every artifact is a closed document or a
 * STRICT row, validated on the way in and on the way out, so the store never
 * holds a shape the code does not know.
 *
 * The runtime decides nothing about the work: it records the transition a caller
 * decided against the revision it was decided on, answers a replayed request
 * with the receipt it already holds, and resumes the attempt a dead process left
 * behind. It consults no model, runs no tool and keeps no clock of its own, so
 * every effect it stores arrives from the caller.
 */

/**
 * What SQLite's `synchronous` pragma numbers, under the names the runtime
 * reports and refuses by.
 */
const SYNCHRONOUS_LEVELS: Readonly<Record<number, string>> = {
  0: "off",
  1: "normal",
  2: "full",
  3: "extra",
};

/** The durability this runtime requires: a commit waits for the disk. */
const REQUIRED_SYNCHRONOUS = "full";

/**
 * How many interruptions an attempt survives before it ends: the durable task's
 * restart limit. The default matches the durable package's own default, so an
 * attempt is not retried forever by accident.
 */
const RESTART_LIMIT_DEFAULT = 5;

/**
 * The closed code an attempt ends with when it is cut off as often as the limit
 * allows: the answer it was waiting for never arrived, so no model was consulted
 * and the code names the limit that ended it instead.
 */
const ATTEMPT_LOST: DomainRejectionCode = "RESTART_LIMIT_REACHED";

/** The run is one per store, so its row is the only row. */
const RUN_SINGLETON = 1;

/**
 * An open refused because the connection did not report the durability the
 * runtime requires. `observed` is the value the connection actually reported.
 */
export class UnverifiedDurability extends Error {
  readonly observed: string;

  constructor(observed: string) {
    super(
      `durability is not verified: PRAGMA synchronous reads "${observed}", not "${REQUIRED_SYNCHRONOUS}"`,
    );
    this.name = "UnverifiedDurability";
    this.observed = observed;
  }
}

/**
 * A request refused at the protocol level, before any rule ran: it mutates
 * nothing, so the store is exactly as it was and the caller may retry.
 */
export class ProtocolRefused extends Error {
  readonly code: ProtocolErrorCode;

  constructor(code: ProtocolErrorCode, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "ProtocolRefused";
    this.code = code;
  }
}

/** A store document that does not match its closed schema, read or about to be written. */
export class DocumentRefused extends Error {
  readonly code: DocumentRejectionCode;
  readonly errors: readonly DocumentError[];

  constructor(errors: readonly DocumentError[]) {
    const first = errors[0];
    super(
      first === undefined
        ? "the document does not match its closed schema"
        : `${first.code}: ${first.detail}`,
    );
    this.name = "DocumentRefused";
    this.errors = errors;
    this.code = first === undefined ? "STORE_INCONSISTENT" : first.code;
  }
}

/** What one creation needs: the run, bound to the request bytes it was started for. */
export interface RunCreation {
  runId: string;
  /**
   * The chain this run belongs to, and the place it holds in it. A creation that
   * names neither starts a chain of one round whose only run is this one.
   */
  chainId?: string;
  round?: number;
  previousRunId?: string | null;
  previousStore?: string | null;
  /** The ticket's raw bytes, verbatim: the run is bound to their hash. */
  request: string;
  /**
   * The sha256 the caller binds the run to. The store writes the document through
   * the same reader it reads with, so a hash that does not match the bytes it
   * names is refused instead of stored.
   */
  requestSha256: string;
  expectedBranch: string;
  baseCommit: string;
  /**
   * The baseline this round measured before its first attempt, exactly as the check
   * ran. A creation that measured none leaves it null: the round has no baseline on
   * record and no attempt of it reads as green.
   */
  baseline?: RunCheckReceipt;
  /** Clock value supplied by the caller: this module never reads a clock. */
  at: string;
}

/** What one approval records: who granted it, when, and the goal hash it binds. */
export interface ApprovalRequest {
  runId: string;
  approver: string;
  /** Clock value supplied by the caller: this module never reads a clock. */
  approvedAt: string;
  /** The hash of the goal the approval was granted for. */
  goalSha256: string;
  /** The baseline the approval was granted over, exactly as the check ran. */
  baseline: RunCheckReceipt;
}

/** What one admission needs: the run it belongs to, and the attempt it starts. */
export interface AttemptRequest {
  runId: string;
  request: string;
  expectedBranch: string;
  baseCommit: string;
  attempt: number;
  role: AttemptRole;
  readablePaths: string[];
  writablePaths: string[];
  /**
   * The durable conversation this attempt runs in, as the harness reported it. The
   * runtime mints no identity of its own, so the reference an auditor follows names
   * the conversation that produced the answer.
   */
  conversation: string;
  /** Clock value supplied by the caller: this module never reads a clock. */
  at: string;
}

/** What one admission committed: the run, the attempt policy and the conversation. */
export interface Admission {
  run: RunDoc;
  attempt: AttemptPolicyDoc;
  /** The durable conversation the attempt runs in, as the request named it. */
  conversation: string;
}

/**
 * One derivation frozen by the derive seat, as the store keeps it: the version it
 * took and the document it froze.
 */
export interface DerivedTicketRecord {
  version: number;
  doc: DerivedTicketDoc;
}

/** What one derivation asks the store for: the closed ticket document it froze. */
export interface DeriveRequest {
  ticket: DerivedTicketDoc;
}

/**
 * The review one seat returned, as the store keeps it: the version it took, the
 * diff it answered and the document it returned.
 */
export interface ReviewRecord {
  version: number;
  seat: ReviewSeat;
  diffFiles: readonly string[];
  output: ReviewOutput;
}

/**
 * The decision one seat returned, as the store keeps it: the version it took, the
 * offers it answered and the document it returned.
 */
export interface DecisionRecord {
  version: number;
  /** The engine that produced the decision: the machine's vocabulary, not the seat's. */
  engine: Engine;
  scope: DecisionScope;
  document: DecisionDocument;
}

/** The plan the plan seat wrote, as the store keeps it: the version it took and the prose. */
export interface PlanRecord {
  version: number;
  text: string;
}

/** The candidates block the seat returned, as the store keeps it. */
export interface CandidatesRecord {
  version: number;
  text: string;
}

/** The check one seat ran, as the projection reads it: the attempt and its receipt. */
export interface SeatCheckRecord {
  attempt: number;
  receipt: RunCheckReceipt;
}

/** What one seat check left: the attempt it ran for and the receipt of the check. */
export interface SeatCheckRequest {
  readonly attempt: number;
  readonly receipt: RunCheckReceipt;
}

/** What one review asks the store for: the seat, the diff it answered and its document. */
export interface RecordReviewRequest {
  seat: ReviewSeat;
  diffFiles: readonly string[];
  output: ReviewOutput;
}

/** What one decision asks the store for: the offers it answered and its document. */
export interface RecordDecisionRequest {
  /** The engine that produced the decision, as this build names it. */
  engine: Engine;
  scope: DecisionScope;
  document: DecisionDocument;
}

/** What one prose artifact asks the store for: the text the seat wrote, verbatim. */
export interface RecordTextRequest {
  text: string;
}

/** Everything the store holds, as one committed state. */
export interface RuntimeView {
  run: RunDoc | null;
  attempts: AttemptPolicyDoc[];
  conversation: string | null;
  /** The judgement the run closed on, or null while none is recorded. */
  verdict: VerdictRecord | null;
  /** Every derivation the store holds, oldest version first. */
  tickets: DerivedTicketRecord[];
  /** Every review the seats returned, oldest version first. */
  reviews: ReviewRecord[];
  /** Every decision the decision seat returned, oldest version first. */
  decisions: DecisionRecord[];
  /** Every plan the plan seat wrote, oldest version first. */
  plans: PlanRecord[];
  /** Every candidates block a seat returned, oldest version first. */
  candidates: CandidatesRecord[];
  /** Every check a seat ran, oldest attempt first. */
  seatChecks: SeatCheckRecord[];
  /** Every answer the store holds, oldest attempt first. */
  answers: AttemptAnswer[];
}

/**
 * One transition the caller decided, carried to the store with the revision it
 * was decided on: the store never accepts a decision the run has moved past.
 */
export interface CommitRequest {
  /** Identity of the request, so a retry is answered instead of applied twice. */
  requestId: string;
  /** The revision the caller read before deciding. */
  expectedRevision: number;
  /** What the transition did to the run. */
  outcome: RunOutcome;
  /** The execution the transition leaves the run in. */
  execution: RunExecution;
  /**
   * The judgement this transition records, when it decides one. A verdict closes
   * the run with that verdict; a refusal records its code and leaves the run
   * open, so the phase stays where it was.
   */
  judgement?: Judgement;
  /**
   * The refusal this transition records, when it decides one. A refusal replaces
   * the last refusal the run held; a transition that decides none clears it.
   */
  refusal?: RunRefusal;
  /**
   * The disagreement this transition records, when the seat's check and the
   * guard's measurement parted ways. A transition that decides none clears it.
   */
  disagreement?: CheckDisagreement;
  /** Clock value supplied by the caller: this module never reads a clock. */
  at: string;
}

/**
 * What one commit recorded: the transition that ran under one request id, as
 * the run's history holds it.
 */
export interface Receipt {
  schemaVersion: 1;
  runId: string;
  requestId: string;
  /** The revision the transition produced. */
  revision: number;
  outcome: RunOutcome;
  at: string;
}

/** The answer one attempt produced: what it replied and the evidence that justifies it. */
export interface AnswerRequest {
  attempt: number;
  /** The model's answer, verbatim: the runtime stores it and never interprets it. */
  answer: string;
  /** The evidence the attempt gathered, verbatim, kept beside the answer. */
  evidence: string;
}

/** The answer the store holds for one attempt. */
export interface AttemptAnswer {
  schemaVersion: 1;
  runId: string;
  attempt: number;
  /** The conversation the attempt answered in. */
  conversation: string;
  answer: string;
  evidence: string;
}

/**
 * The judgement one transition records: the verdict the judge gave, with the hash
 * of the artifact it judged, or the closed code a refused output earned. The two
 * are one union, so a refusal cannot carry a verdict and a verdict cannot carry a
 * code: the store records one or the other and never both.
 */
export type Judgement =
  | {
      readonly kind: "verdict";
      /** The verdict that closes the run. */
      readonly verdict: FinalVerdict;
      /** The hash of the artifact the judge judged. */
      readonly artifactSha256: string;
    }
  | {
      readonly kind: "refused";
      /** The closed code the judge output was refused with. */
      readonly code: DomainRejectionCode;
      /** The hash of the artifact the judge was asked about. */
      readonly artifactSha256: string;
    };

/**
 * The judgement the store holds for the run, as an audit reads it back: the
 * judgement one transition recorded, with the identity of the run it judged. The
 * record carries the same union the write takes, so a refused record has no
 * verdict field at all and a completed one has no code.
 */
export type VerdictRecord = Judgement & { readonly schemaVersion: 1; readonly runId: string };

/** What one call to the runtime asks it to pick up where the last process stopped. */
export interface ResumeRequest {
  /** Clock value supplied by the caller: this module never reads a clock. */
  at: string;
  /**
   * Re-runs the objective checks over an answer the store already holds. The
   * runtime consults no model itself, and an answer on record is never asked for
   * again, so this is the only work a resume of an answered attempt has left.
   */
  recheck?: (answer: AttemptAnswer) => Promise<GuardStatus>;
}

/** What a resume leaves the caller to do next. */
export type ResumeOutcome =
  | { kind: "idle" }
  | { kind: "continue"; attempt: AttemptPolicyDoc; conversation: string; restarts: number }
  | {
      kind: "rejected";
      attempt: AttemptPolicyDoc;
      /** The closed code the attempt ended with. */
      code: DomainRejectionCode;
      /** How often the attempt was cut off when it ended. */
      restarts: number;
    }
  | {
      kind: "recheck";
      attempt: AttemptPolicyDoc;
      conversation: string;
      /** The answer the store holds, verbatim. */
      answer: AttemptAnswer;
      /** What the objective checks found. */
      status: GuardStatus;
    };

export interface OpenOptions {
  /**
   * How many times one attempt may be cut off before it ends rejected. Default:
   * the durable package's own restart limit.
   */
  restartLimit?: number;
  /**
   * Reads the durability setting back from the open connection. The default
   * reads `PRAGMA synchronous` on that connection; a test replaces it to observe
   * a connection that did not take the setting.
   */
  readDurability?: (db: SqliteExecutor) => Promise<string>;
}

export interface Runtime {
  /** The durability the open connection reports right now. */
  readDurability(): Promise<string>;
  /** Create the run: its document, its lifecycle and execution=idle, with no attempt behind it. */
  create(request: RunCreation): Promise<RunDoc>;
  /** Record the human approval in the run document, bound to the goal hash it was granted for. */
  approve(request: ApprovalRequest): Promise<RunDoc>;
  /** Start one attempt: the conversation reference, its policy and execution=running, in one commit. */
  admit(request: AttemptRequest): Promise<Admission>;
  /** Record one decided transition, against the revision it was decided on. */
  commit(request: CommitRequest): Promise<Receipt>;
  /** Pick up where an interrupted process stopped. */
  resume(request: ResumeRequest): Promise<ResumeOutcome>;
  /** Record the answer one attempt produced, verbatim, with its evidence. */
  answer(request: AnswerRequest): Promise<AttemptAnswer>;
  /** The answers the store holds, oldest attempt first. */
  answers(): Promise<AttemptAnswer[]>;
  /** Record the ticket one derivation froze, as a new version of it. */
  derive(request: DeriveRequest): Promise<DerivedTicketRecord>;
  /** Record the review one seat returned, with the diff it answered. */
  recordReview(request: RecordReviewRequest): Promise<ReviewRecord>;
  /** Record the decision one seat returned, with the offers it answered. */
  recordDecision(request: RecordDecisionRequest): Promise<DecisionRecord>;
  /** Record the plan the plan seat wrote, verbatim, as a new version of it. */
  recordPlan(request: RecordTextRequest): Promise<PlanRecord>;
  /** Record the candidates block the seat returned, verbatim, as a new version of it. */
  recordCandidates(request: RecordTextRequest): Promise<CandidatesRecord>;
  /** Record the receipt of one seat check, insert-only: a second one for the attempt is refused. */
  recordSeatCheck(request: SeatCheckRequest): Promise<SeatCheckRecord>;
  show(): Promise<RuntimeView>;
  close(): Promise<void>;
}

/** A reader over the store: it opens read-only and offers no way to write. */
export interface Projection {
  show(): Promise<RuntimeView>;
  close(): Promise<void>;
}

/**
 * The runtime's own tables, kept in the durable file beside the package's
 * schema. The documents are closed JSON documents, so the parsers stay the
 * schema and the columns stay their addresses.
 */
const SCHEMA_STATEMENTS: readonly string[] = [
  `CREATE TABLE IF NOT EXISTS atelier_conversation (
     run_id TEXT PRIMARY KEY,
     id TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_run (
     singleton INTEGER PRIMARY KEY CHECK (singleton = ${RUN_SINGLETON}),
     doc TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_attempt (
     attempt INTEGER PRIMARY KEY,
     doc TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_receipt (
     request_id TEXT PRIMARY KEY,
     fingerprint TEXT NOT NULL,
     revision INTEGER NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_answer (
     attempt INTEGER PRIMARY KEY,
     run_id TEXT NOT NULL,
     conversation TEXT NOT NULL,
     answer TEXT NOT NULL,
     evidence TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_attempt_state (
     attempt INTEGER PRIMARY KEY,
     restarts INTEGER NOT NULL,
     code TEXT
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_verdict (
     run_id TEXT PRIMARY KEY,
     verdict TEXT,
     code TEXT,
     artifact_sha256 TEXT NOT NULL,
     CHECK ((verdict IS NULL) <> (code IS NULL))
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_ticket (
     version INTEGER PRIMARY KEY,
     doc TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_review (
     version INTEGER PRIMARY KEY,
     seat TEXT NOT NULL,
     diff TEXT NOT NULL,
     doc TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_decision (
     version INTEGER PRIMARY KEY,
     engine TEXT NOT NULL,
     scope TEXT NOT NULL,
     doc TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_plan (
     version INTEGER PRIMARY KEY,
     doc TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_candidates (
     version INTEGER PRIMARY KEY,
     doc TEXT NOT NULL
   ) STRICT`,
  `CREATE TABLE IF NOT EXISTS atelier_seat_check (
     attempt INTEGER PRIMARY KEY,
     doc TEXT NOT NULL
   ) STRICT`,
];

/**
 * Read the durability of `db` back from the pragma itself. The adapter opens the
 * file with WAL and synchronous = NORMAL and Node's documentation does not state
 * its default, so the value is observed here instead of assumed.
 */
async function readSynchronous(db: SqliteExecutor): Promise<string> {
  const row = await db.get<{ synchronous: number }>("PRAGMA synchronous");
  if (row === undefined) return "unreported";
  return SYNCHRONOUS_LEVELS[row.synchronous] ?? `unknown(${row.synchronous})`;
}

async function createSchema(db: SqliteDatabase): Promise<void> {
  await db.transaction(async (transaction) => {
    for (const statement of SCHEMA_STATEMENTS) {
      await transaction.exec(statement);
    }
  });
}

/**
 * A stored document, validated as it is read or written: one rule for every
 * closed document the store keeps, whatever its parser answers.
 */
function requireParsed<T>(
  raw: string,
  parse: (raw: string) => DocumentResult<T>,
): T {
  const parsed = parse(raw);
  if (!parsed.ok) throw new DocumentRefused(parsed.error);
  return parsed.value;
}

async function readRun(db: SqliteExecutor): Promise<RunDoc | null> {
  const row = await db.get<{ doc: string }>(
    "SELECT doc FROM atelier_run WHERE singleton = ?",
    RUN_SINGLETON,
  );
  return row === undefined ? null : requireParsed(row.doc, parseRunDoc);
}

async function readAttempts(db: SqliteExecutor): Promise<AttemptPolicyDoc[]> {
  const rows = await db.all<{ doc: string }>(
    "SELECT doc FROM atelier_attempt ORDER BY attempt ASC",
  );
  return rows.map((row) => requireParsed(row.doc, parseAttemptPolicy));
}

/**
 * The conversation reference the run works in. A store holds one, and a second
 * one is an inconsistency the reader refuses rather than reports.
 */
async function readConversationRow(
  db: SqliteExecutor,
): Promise<{ runId: string; id: string } | null> {
  const rows = await db.all<{ run_id: string; id: string }>(
    "SELECT run_id, id FROM atelier_conversation",
  );
  const first = rows[0];
  if (first === undefined) return null;
  if (rows.length > 1) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `the store holds ${rows.length} conversation references, not one`,
      },
    ]);
  }
  return { runId: first.run_id, id: first.id };
}

/**
 * Everything the store held at one committed moment. The reads run on the
 * executor they are given, so a caller already inside a transaction reads a
 * snapshot no concurrent admission can tear.
 */
async function readSnapshot(db: SqliteExecutor): Promise<RuntimeView> {
  const run = await readRun(db);
  const attempts = await readAttempts(db);
  const conversation = await readConversationRow(db);
  const verdict = run === null ? null : await readVerdict(db, run.runId);
  const tickets = await readTickets(db);
  const reviews = await readReviews(db);
  const decisions = await readDecisions(db);
  const plans = await readPlans(db);
  const candidates = await readCandidates(db);
  const seatChecks = await readSeatChecks(db);
  const answers = await readAnswers(db);
  return {
    run,
    attempts,
    conversation: conversation === null ? null : conversation.id,
    verdict,
    tickets,
    reviews,
    decisions,
    plans,
    candidates,
    seatChecks,
    answers,
  };
}

/**
 * Read everything the store holds from one committed state: the snapshot runs in
 * one transaction, so a concurrent admission cannot tear the view. The
 * transaction writes nothing.
 */
async function readView(db: SqliteDatabase): Promise<RuntimeView> {
  return db.transaction(readSnapshot);
}

/** The policy document an admission writes: what the attempt may read and write. */
function attemptPolicyOf(request: AttemptRequest): AttemptPolicyDoc {
  return {
    schemaVersion: 1,
    runId: request.runId,
    attempt: request.attempt,
    role: request.role,
    readablePaths: request.readablePaths,
    writablePaths: request.writablePaths,
  };
}

/**
 * The run document an admission writes: the run as it was, one revision further,
 * with the admission recorded in its history and its execution running.
 */
function runDocOf(
  previous: RunDoc | null,
  request: AttemptRequest,
  revision: number,
): RunDoc {
  const transition: RunTransition = { revision, at: request.at, outcome: "admitted" };
  return {
    schemaVersion: 1,
    runId: request.runId,
    chainId: previous === null ? request.runId : previous.chainId,
    round: previous === null ? 1 : previous.round,
    previousRunId: previous === null ? null : previous.previousRunId,
    previousStore: previous === null ? null : previous.previousStore,
    request: request.request,
    requestSha256: sha256Hex(request.request),
    expectedBranch: request.expectedBranch,
    baseCommit: request.baseCommit,
    lifecycle: previous === null ? { status: "open" } : previous.lifecycle,
    execution: "running",
    baseline: previous === null ? null : previous.baseline,
    approval: previous === null ? null : previous.approval,
    refusal: previous === null ? null : previous.refusal,
    disagreement: previous === null ? null : previous.disagreement,
    revision,
    history: previous === null ? [transition] : [...previous.history, transition],
  };
}

/** A run is bound to one request: a second request needs a second run. */
function assertSameRequest(previous: RunDoc, request: AttemptRequest): void {
  if (previous.runId !== request.runId) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `the store holds run ${previous.runId}, not ${request.runId}`,
      },
    ]);
  }
  if (previous.request !== request.request) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `the store holds run ${previous.runId} for another request`,
      },
    ]);
  }
}

/**
 * The run document one creation writes: the run at its first revision, open,
 * idle and with no attempt behind it. The transition it records is the admission
 * of the run itself, so the revision the first worker attempt continues from is
 * the one an audit reads, and the attempt count starts where the attempts start.
 * A creation that names no chain starts a chain of one round, whose only run is
 * this one and which follows no run and no store.
 */
function createdRunDoc(request: RunCreation): RunDoc {
  const transition: RunTransition = { revision: 1, at: request.at, outcome: "admitted" };
  return {
    schemaVersion: 1,
    runId: request.runId,
    chainId: request.chainId ?? request.runId,
    round: request.round ?? 1,
    previousRunId: request.previousRunId ?? null,
    previousStore: request.previousStore ?? null,
    request: request.request,
    requestSha256: request.requestSha256,
    expectedBranch: request.expectedBranch,
    baseCommit: request.baseCommit,
    lifecycle: { status: "open" },
    execution: "idle",
    baseline: request.baseline ?? null,
    approval: null,
    refusal: null,
    disagreement: null,
    revision: 1,
    history: [transition],
  };
}

/**
 * Create the run in one commit: the document, its lifecycle and execution=idle,
 * written through the same strict reader an admission writes through, so a store
 * never gains a run document its parser would refuse. No attempt is admitted and
 * no conversation is named: the run exists before any attempt does.
 *
 * One store holds one run, so a second creation is refused before anything is
 * written. A binding that does not match the bytes it names is refused by the
 * reader, inside the same transaction, so the store keeps exactly the run it had.
 */
async function createRun(db: SqliteDatabase, request: RunCreation): Promise<RunDoc> {
  return db.transaction(async (transaction) => {
    const previous = await readRun(transaction);
    if (previous !== null) {
      throw new ProtocolRefused(
        "RUN_BUSY",
        `the store already holds run ${previous.runId}, so ${request.runId} starts nowhere`,
      );
    }
    return writeRun(transaction, createdRunDoc(request));
  });
}

/**
 * Write the run document, validated as it is written: a document the parser
 * refuses throws here, before the row is replaced, so the store never gains a
 * shape its parsers would refuse.
 */
async function writeRun(db: SqliteExecutor, doc: RunDoc): Promise<RunDoc> {
  const run = requireParsed(JSON.stringify(doc), parseRunDoc);
  await db.run(
    `INSERT INTO atelier_run (singleton, doc) VALUES (?, ?)
     ON CONFLICT(singleton) DO UPDATE SET doc = excluded.doc`,
    RUN_SINGLETON,
    JSON.stringify(run),
  );
  return run;
}

/**
 * Record the human approval in the run document: the approver, the instant, the
 * goal hash it binds and the baseline it was granted over. One run holds one
 * approval, so a second one is refused before anything is written: the approval a
 * human granted is never replaced behind their back. The revision does not move,
 * because approving the ticket executes no step.
 */
async function approveRun(db: SqliteDatabase, request: ApprovalRequest): Promise<RunDoc> {
  return db.transaction(async (transaction) => {
    const run = await readRun(transaction);
    if (run === null) {
      throw new DocumentRefused([
        { code: "STORE_INCONSISTENT", detail: "the store holds no run to approve" },
      ]);
    }
    if (run.runId !== request.runId) {
      throw new DocumentRefused([
        {
          code: "STORE_INCONSISTENT",
          detail: `the store holds run ${run.runId}, not ${request.runId}`,
        },
      ]);
    }
    const held: RunApproval | null = run.approval;
    if (held !== null) {
      throw new DocumentRefused([
        {
          code: "HUMAN_APPROVAL_REQUIRED",
          detail: `the run already holds the approval ${held.approver} granted at ${held.approvedAt} for ticket ${held.goalSha256}`,
        },
      ]);
    }
    return writeRun(transaction, {
      ...run,
      approval: {
        approver: request.approver,
        approvedAt: request.approvedAt,
        goalSha256: request.goalSha256,
        baseline: request.baseline,
      },
      refusal: null,
    });
  });
}

/**
 * Admit one attempt as a single commit: the conversation reference, the attempt
 * policy and the run at execution=running are written in one transaction, so an
 * interruption leaves either nothing or the complete admission. Both documents
 * are re-validated as they are written, so the store never gains a shape its
 * parsers would refuse: a defect throws here and rolls the whole commit back,
 * the conversation reference included.
 *
 * The reference is the one the request names, which is the durable conversation
 * the attempt runs in: a later attempt of the same run runs in a conversation of
 * its own, so the run's reference follows the newest admission and the store still
 * holds exactly one.
 */
async function admit(db: SqliteDatabase, request: AttemptRequest): Promise<Admission> {
  return db.transaction(async (transaction) => {
    const previous = await readRun(transaction);
    if (previous !== null) assertSameRequest(previous, request);
    const conversation = request.conversation;
    await transaction.run(
      `INSERT INTO atelier_conversation (run_id, id) VALUES (?, ?)
       ON CONFLICT(run_id) DO UPDATE SET id = excluded.id`,
      request.runId,
      conversation,
    );

    const policy = requireParsed(
      JSON.stringify(attemptPolicyOf(request)),
      parseAttemptPolicy,
    );
    await transaction.run(
      "INSERT INTO atelier_attempt (attempt, doc) VALUES (?, ?)",
      policy.attempt,
      JSON.stringify(policy),
    );

    const revision = previous === null ? 1 : previous.revision + 1;
    const run = await writeRun(transaction, runDocOf(previous, request, revision));

    return { run, attempt: policy, conversation };
  });
}

/**
 * The run document a commit writes: the run as it was, one revision further, in
 * the execution the transition leaves it in, with the transition recorded.
 */
function nextRunDoc(
  previous: RunDoc,
  effect: {
    outcome: RunOutcome;
    execution: RunExecution;
    at: string;
    verdict?: FinalVerdict;
    /** The refusal the transition records, or null when it decides none. */
    refusal: RunRefusal | null;
    /** The disagreement the transition records, or null when it decides none. */
    disagreement: CheckDisagreement | null;
  },
  revision: number,
): RunDoc {
  const transition: RunTransition = {
    revision,
    at: effect.at,
    outcome: effect.outcome,
  };
  const lifecycle: RunLifecycle =
    effect.verdict === undefined
      ? previous.lifecycle
      : { status: "completed", verdict: effect.verdict };
  return {
    ...previous,
    lifecycle,
    execution: effect.execution,
    refusal: effect.refusal,
    disagreement: effect.disagreement,
    revision,
    history: [...previous.history, transition],
  };
}

/**
 * The receipt a request id already holds, or null when the id is new. The
 * revision is the address of the transition the request produced: the run's own
 * history keeps it, so the store holds no second copy of a document it has.
 */
async function readReceipt(
  db: SqliteExecutor,
  requestId: string,
): Promise<{ fingerprint: string; revision: number } | null> {
  const row = await db.get<{ fingerprint: string; revision: number }>(
    "SELECT fingerprint, revision FROM atelier_receipt WHERE request_id = ?",
    requestId,
  );
  return row === undefined ? null : row;
}

/**
 * The receipt of one request id: the run's transition at the revision the
 * request produced. A store whose history lacks that revision cannot answer the
 * replay, so it refuses instead of inventing one.
 */
function receiptOf(run: RunDoc, requestId: string, revision: number): Receipt {
  const transition = run.history.find((entry) => entry.revision === revision);
  if (transition === undefined) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `the store holds no transition at revision ${revision} for request ${requestId}`,
      },
    ]);
  }
  return {
    schemaVersion: 1,
    runId: run.runId,
    requestId,
    revision,
    outcome: transition.outcome,
    at: transition.at,
  };
}

/**
 * Identity of the payload a request carries: the effect it asks the run for. The
 * revision it was decided on and the clock it arrived with stay out of it, so a
 * retry that arrives after a restart still names the same payload.
 */
function payloadFingerprint(request: CommitRequest): string {
  return sha256Hex(
    JSON.stringify({
      outcome: request.outcome,
      execution: request.execution,
      judgement: request.judgement ?? null,
    }),
  );
}

/**
 * The closed vocabulary of verdicts, as the store reads one back. The run document
 * carries the same vocabulary; a verdict this build does not know is a store it
 * cannot report faithfully.
 */
const VERDICTS: readonly FinalVerdict[] = ["verified", "partial", "failed"];

/** A verdict read back from the store, or the store it cannot report faithfully. */
function readFinalVerdict(raw: string): FinalVerdict {
  const known = VERDICTS.find((verdict) => verdict === raw);
  if (known === undefined) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `the store holds ${raw} as a verdict, which this build does not know`,
      },
    ]);
  }
  return known;
}

/**
 * A judgement a request may record, checked against the transition it arrived
 * with: a verdict is the one that closes the run, and a refusal is one that
 * leaves it open. A request that contradicts itself writes nothing.
 */
function requireJudgement(request: CommitRequest): void {
  const judgement = request.judgement;
  if (judgement === undefined) return;
  if (judgement.kind === "verdict" && request.outcome !== "completed") {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `a ${judgement.verdict} verdict closes the run, and the transition it arrived with is "${request.outcome}"`,
      },
    ]);
  }
  if (judgement.kind === "refused" && request.outcome === "completed") {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `a refusal records ${judgement.code} without closing the run, and the transition it arrived with is "completed"`,
      },
    ]);
  }
}

/**
 * A disagreement a request may record: the run document keeps the disagreement
 * between the seat's check and the guard's, and its code is the one that names
 * it. A request that names another code writes nothing.
 */
function requireDisagreement(request: CommitRequest): void {
  const disagreement = request.disagreement;
  if (disagreement === undefined) return;
  if (disagreement.code !== "CHECK_DISAGREEMENT") {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `a disagreement is recorded as CHECK_DISAGREEMENT, and the request names ${JSON.stringify(disagreement.code)}`,
      },
    ]);
  }
}

/**
 * Record the judgement of one run. A verdict and its artifact hash are written
 * together, so the audit never finds one without the other; a refusal replaces
 * the record with its code and no verdict, because the phase it left open is
 * still waiting for one.
 */
async function writeJudgement(
  db: SqliteExecutor,
  runId: string,
  judgement: Judgement,
): Promise<void> {
  await db.run(
    `INSERT INTO atelier_verdict (run_id, verdict, code, artifact_sha256) VALUES (?, ?, ?, ?)
     ON CONFLICT(run_id) DO UPDATE SET
       verdict = excluded.verdict,
       code = excluded.code,
       artifact_sha256 = excluded.artifact_sha256`,
    runId,
    judgement.kind === "verdict" ? judgement.verdict : null,
    judgement.kind === "verdict" ? null : judgement.code,
    judgement.artifactSha256,
  );
}

/** The judgement the store holds for one run, or null when it holds none. */
async function readVerdict(db: SqliteExecutor, runId: string): Promise<VerdictRecord | null> {
  const row = await db.get<{
    run_id: string;
    verdict: string | null;
    code: string | null;
    artifact_sha256: string;
  }>(
    "SELECT run_id, verdict, code, artifact_sha256 FROM atelier_verdict WHERE run_id = ?",
    runId,
  );
  if (row === undefined) return null;
  if (row.verdict !== null) {
    return {
      schemaVersion: 1,
      runId: row.run_id,
      kind: "verdict",
      verdict: readFinalVerdict(row.verdict),
      artifactSha256: row.artifact_sha256,
    };
  }
  const code = readEndCode(row.code);
  if (code === null) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: "the store holds a verdict row with neither a verdict nor a code",
      },
    ]);
  }
  return {
    schemaVersion: 1,
    runId: row.run_id,
    kind: "refused",
    code,
    artifactSha256: row.artifact_sha256,
  };
}

/**
 * Record one decided transition, once per request id. A request id the store has
 * already answered replays its receipt instead of applying the effect again; the
 * same id with a different payload is a conflict, which writes nothing. Both
 * refusals leave the store exactly as it was.
 */
async function commitTransition(
  db: SqliteDatabase,
  request: CommitRequest,
): Promise<Receipt> {
  requireJudgement(request);
  requireDisagreement(request);
  return db.transaction(async (transaction) => {
    const previous = await readRun(transaction);
    if (previous === null) {
      throw new DocumentRefused([
        { code: "STORE_INCONSISTENT", detail: "the store holds no run to commit against" },
      ]);
    }
    const fingerprint = payloadFingerprint(request);
    const answered = await readReceipt(transaction, request.requestId);
    if (answered !== null) {
      if (answered.fingerprint !== fingerprint) {
        throw new ProtocolRefused(
          "REQUEST_ID_CONFLICT",
          `request id ${request.requestId} was already applied with a different payload`,
        );
      }
      // The effect is applied already, so the replay answers it and the
      // revision guard has nothing to guard: the store may have moved on.
      return receiptOf(previous, request.requestId, answered.revision);
    }
    if (previous.revision !== request.expectedRevision) {
      throw new ProtocolRefused(
        "REVISION_CONFLICT",
        `the transition was decided on revision ${request.expectedRevision}, the store is at ${previous.revision}`,
      );
    }
    const revision = previous.revision + 1;
    const judgement = request.judgement;
    const run = await writeRun(
      transaction,
      nextRunDoc(
        previous,
        judgement !== undefined && judgement.kind === "verdict"
          ? {
              outcome: request.outcome,
              execution: request.execution,
              at: request.at,
              verdict: judgement.verdict,
              refusal: request.refusal ?? null,
              disagreement: request.disagreement ?? null,
            }
          : {
              outcome: request.outcome,
              execution: request.execution,
              at: request.at,
              refusal: request.refusal ?? null,
              disagreement: request.disagreement ?? null,
            },
        revision,
      ),
    );
    if (judgement !== undefined) {
      await writeJudgement(transaction, run.runId, judgement);
    }
    await transaction.run(
      "INSERT INTO atelier_receipt (request_id, fingerprint, revision) VALUES (?, ?, ?)",
      request.requestId,
      fingerprint,
      revision,
    );
    return receiptOf(run, request.requestId, revision);
  });
}

/** How often one attempt was cut off, and the code it ended with when it did. */
interface AttemptState {
  restarts: number;
  code: DomainRejectionCode | null;
}

/**
 * The closed code an ended attempt names. A code this build does not know is a
 * store it cannot report faithfully, so the reader refuses instead.
 */
function readEndCode(raw: string | null): DomainRejectionCode | null {
  if (raw === null) return null;
  const known = DOMAIN_REJECTION_CODES.find((code) => code === raw);
  if (known === undefined) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `the store holds ${raw} as the code an attempt ended with, which this build does not know`,
      },
    ]);
  }
  return known;
}

/** How often one attempt was cut off, and the code it ended with, as the store holds them. */
async function readAttemptState(
  db: SqliteExecutor,
  attempt: number,
): Promise<AttemptState> {
  const row = await db.get<{ restarts: number; code: string | null }>(
    "SELECT restarts, code FROM atelier_attempt_state WHERE attempt = ?",
    attempt,
  );
  if (row === undefined) return { restarts: 0, code: null };
  return { restarts: row.restarts, code: readEndCode(row.code) };
}

/** Count one interruption of an attempt, and record the code it ended with when it did. */
async function writeAttemptState(
  db: SqliteExecutor,
  attempt: number,
  restarts: number,
  code: DomainRejectionCode | null,
): Promise<void> {
  await db.run(
    `INSERT INTO atelier_attempt_state (attempt, restarts, code) VALUES (?, ?, ?)
     ON CONFLICT(attempt) DO UPDATE SET restarts = excluded.restarts, code = excluded.code`,
    attempt,
    restarts,
    code,
  );
}

/** What one committed decision about an interrupted run leaves the caller to do. */
type ResumePlan =
  | { kind: "idle" }
  | { kind: "continue"; attempt: AttemptPolicyDoc; conversation: string; restarts: number }
  | {
      kind: "rejected";
      attempt: AttemptPolicyDoc;
      code: DomainRejectionCode;
      restarts: number;
    }
  | { kind: "recheck"; attempt: AttemptPolicyDoc; conversation: string; answer: AttemptAnswer };

/**
 * Pick up where an interrupted process stopped: the attempt that resumes is the
 * attempt that was admitted, in the conversation it was admitted with. Nothing
 * is admitted again and no identity is minted again, because a second attempt
 * would count an interruption as a new attempt and the count belongs to the
 * caller.
 *
 * Each resume of an unanswered attempt counts one interruption. At the restart
 * limit the attempt ends rejected with the closed code, the run stops executing,
 * and the phase stays where it was: the count, the code and the transition are
 * one commit, so no reader sees an interruption counted without its outcome.
 *
 * An attempt whose answer is already stored is not asked for one again: the
 * answer stands, no conversation is created, and the only work left is the
 * objective checks over the evidence on record.
 */
async function resumeRun(
  db: SqliteDatabase,
  request: ResumeRequest,
  restartLimit: number,
): Promise<ResumeOutcome> {
  const plan = await db.transaction(async (transaction): Promise<ResumePlan> => {
    const snapshot = await readSnapshot(transaction);
    const run = snapshot.run;
    if (run === null || run.lifecycle.status === "completed") return { kind: "idle" };
    const attempt = snapshot.attempts.at(-1);
    const conversation = snapshot.conversation;
    if (attempt === undefined || conversation === null) return { kind: "idle" };
    const state = await readAttemptState(transaction, attempt.attempt);
    if (state.code !== null) {
      return { kind: "rejected", attempt, code: state.code, restarts: state.restarts };
    }
    const answer = await readAnswer(transaction, attempt.attempt);
    if (answer !== null) {
      return { kind: "recheck", attempt, conversation, answer };
    }
    if (run.execution === "idle") return { kind: "idle" };
    const restarts = state.restarts + 1;
    if (restarts < restartLimit) {
      await writeAttemptState(transaction, attempt.attempt, restarts, null);
      return { kind: "continue", attempt, conversation, restarts };
    }
    await writeAttemptState(transaction, attempt.attempt, restarts, ATTEMPT_LOST);
    const revision = run.revision + 1;
    await writeRun(
      transaction,
      nextRunDoc(
        run,
        {
          outcome: "rejected",
          execution: "idle",
          at: request.at,
          // Ending an attempt at its restart limit records the attempt's own code,
          // not a refusal: the last refusal the run holds stays where it was.
          refusal: run.refusal,
          disagreement: run.disagreement,
        },
        revision,
      ),
    );
    return { kind: "rejected", attempt, code: ATTEMPT_LOST, restarts };
  });
  if (plan.kind !== "recheck") return plan;
  const recheck = request.recheck;
  if (recheck === undefined) {
    throw new Error(
      `attempt ${plan.attempt.attempt} already has an answer, so a resume needs the objective checks to re-run it`,
    );
  }
  return { ...plan, status: await recheck(plan.answer) };
}

/**
 * The answer one attempt produced. Its shape is the table, which STRICT enforces
 * on the way in and on the way out, so an answer cannot arrive with a field the
 * store does not hold and a reader cannot read a missing one.
 */
async function recordAnswer(
  db: SqliteDatabase,
  request: AnswerRequest,
): Promise<AttemptAnswer> {
  return db.transaction(async (transaction) => {
    const snapshot = await readSnapshot(transaction);
    const run = snapshot.run;
    if (run === null) {
      throw new DocumentRefused([
        { code: "STORE_INCONSISTENT", detail: "the store holds no run to answer for" },
      ]);
    }
    if (!snapshot.attempts.some((attempt) => attempt.attempt === request.attempt)) {
      throw new DocumentRefused([
        {
          code: "STORE_INCONSISTENT",
          detail: `attempt ${request.attempt} was never admitted`,
        },
      ]);
    }
    const conversation = snapshot.conversation;
    if (conversation === null) {
      throw new DocumentRefused([
        { code: "STORE_INCONSISTENT", detail: "the store holds no conversation to answer in" },
      ]);
    }
    const stored = await readAnswer(transaction, request.attempt);
    if (stored !== null) {
      throw new DocumentRefused([
        {
          code: "STORE_INCONSISTENT",
          detail: `attempt ${request.attempt} already has an answer, which is preserved`,
        },
      ]);
    }
    await transaction.run(
      `INSERT INTO atelier_answer (attempt, run_id, conversation, answer, evidence)
       VALUES (?, ?, ?, ?, ?)`,
      request.attempt,
      run.runId,
      conversation,
      request.answer,
      request.evidence,
    );
    return {
      schemaVersion: 1,
      runId: run.runId,
      attempt: request.attempt,
      conversation,
      answer: request.answer,
      evidence: request.evidence,
    };
  });
}

/** The answer the store holds for one attempt, or null when it holds none. */
async function readAnswer(
  db: SqliteExecutor,
  attempt: number,
): Promise<AttemptAnswer | null> {
  const row = await db.get<{
    attempt: number;
    run_id: string;
    conversation: string;
    answer: string;
    evidence: string;
  }>(
    "SELECT attempt, run_id, conversation, answer, evidence FROM atelier_answer WHERE attempt = ?",
    attempt,
  );
  return row === undefined ? null : answerOf(row);
}

/** Every answer the store holds, oldest attempt first. */
async function readAnswers(db: SqliteExecutor): Promise<AttemptAnswer[]> {
  const rows = await db.all<{
    attempt: number;
    run_id: string;
    conversation: string;
    answer: string;
    evidence: string;
  }>(
    "SELECT attempt, run_id, conversation, answer, evidence FROM atelier_answer ORDER BY attempt ASC",
  );
  return rows.map(answerOf);
}

/** One stored answer row, as the runtime reports it. */
function answerOf(row: {
  attempt: number;
  run_id: string;
  conversation: string;
  answer: string;
  evidence: string;
}): AttemptAnswer {
  return {
    schemaVersion: 1,
    runId: row.run_id,
    attempt: row.attempt,
    conversation: row.conversation,
    answer: row.answer,
    evidence: row.evidence,
  };
}

/** The table a versioned artifact family lives in: one row per version it ever took. */
type VersionedFamily =
  | "atelier_ticket"
  | "atelier_review"
  | "atelier_decision"
  | "atelier_plan"
  | "atelier_candidates";

/**
 * The version the next write of a family takes: one past the newest row, inside
 * the transaction that writes it, so two derivations of one store never share a
 * version and the older one is never replaced.
 */
async function nextVersion(db: SqliteExecutor, family: VersionedFamily): Promise<number> {
  const row = await db.get<{ next: number }>(
    `SELECT COALESCE(MAX(version), 0) + 1 AS next FROM ${family}`,
  );
  return row?.next ?? 1;
}

/** The text a derived ticket is stored as: the closed ticket document with its schema version. */
function derivedTicketText(doc: DerivedTicketDoc): string {
  return JSON.stringify({ schemaVersion: 1, ...doc });
}

/**
 * Record the ticket one derivation froze as a new version of it. The document is
 * written through the same parser it is read with, inside the transaction that
 * takes the version, so the store never gains a derivation its parser refuses and
 * a second derivation is a second row.
 */
async function deriveTicket(
  db: SqliteDatabase,
  request: DeriveRequest,
): Promise<DerivedTicketRecord> {
  return db.transaction(async (transaction) => {
    const doc = requireParsed(derivedTicketText(request.ticket), parseDerivedTicket);
    const version = await nextVersion(transaction, "atelier_ticket");
    await transaction.run(
      "INSERT INTO atelier_ticket (version, doc) VALUES (?, ?)",
      version,
      derivedTicketText(doc),
    );
    return { version, doc };
  });
}

/** Every derivation the store holds, oldest version first, each read through its parser. */
async function readTickets(db: SqliteExecutor): Promise<DerivedTicketRecord[]> {
  const rows = await db.all<{ version: number; doc: string }>(
    "SELECT version, doc FROM atelier_ticket ORDER BY version ASC",
  );
  return rows.map((row) => ({
    version: row.version,
    doc: requireParsed(row.doc, parseDerivedTicket),
  }));
}

/** A JSON value the store keeps beside a document, refused when the row does not hold one. */
function readStoredJson<T>(raw: string, label: string): T {
  try {
    return JSON.parse(raw) as T;
  } catch {
    throw new DocumentRefused([
      { code: "STORE_INCONSISTENT", detail: `the store holds ${label} that is not valid JSON` },
    ]);
  }
}

/**
 * Record the review one seat returned as a new version of it: the document is
 * written through the same parser it is read with, bound to the diff it answered,
 * and a re-run of the review is a second row.
 */
async function writeReview(
  db: SqliteDatabase,
  request: RecordReviewRequest,
): Promise<ReviewRecord> {
  return db.transaction(async (transaction) => {
    const output = requireParsed(JSON.stringify(request.output), (raw) =>
      parseReviewOutput(raw, request.diffFiles),
    );
    const version = await nextVersion(transaction, "atelier_review");
    await transaction.run(
      "INSERT INTO atelier_review (version, seat, diff, doc) VALUES (?, ?, ?, ?)",
      version,
      output.seat,
      JSON.stringify(request.diffFiles),
      JSON.stringify(output),
    );
    return { version, seat: output.seat, diffFiles: request.diffFiles, output };
  });
}

/**
 * The engine that produced one decision, as the store holds it. The seat cannot
 * declare it, so a value outside the closed list is a store this build cannot
 * report faithfully.
 */
function readEngine(raw: string): Engine {
  if (!isEngine(raw)) {
    throw new DocumentRefused([
      {
        code: "STORE_INCONSISTENT",
        detail: `the store holds ${raw} as a decision engine, which this build does not know`,
      },
    ]);
  }
  return raw;
}

/**
 * Record the decision one seat returned as a new version of it: the document is
 * written through the same parser it is read with, bound to the offers it
 * answered, because a selection or a count is only valid against them.
 */
async function writeDecision(
  db: SqliteDatabase,
  request: RecordDecisionRequest,
): Promise<DecisionRecord> {
  return db.transaction(async (transaction) => {
    const engine = readEngine(request.engine);
    const document = requireParsed(JSON.stringify(request.document), (raw) =>
      parseDecisionDocument(raw, request.scope),
    );
    const version = await nextVersion(transaction, "atelier_decision");
    await transaction.run(
      "INSERT INTO atelier_decision (version, engine, scope, doc) VALUES (?, ?, ?, ?)",
      version,
      engine,
      JSON.stringify(request.scope),
      JSON.stringify(document),
    );
    return { version, engine, scope: request.scope, document };
  });
}

/**
 * Record the plan the plan seat wrote as a new version of it, verbatim: the prose
 * is the artifact, and the runtime interprets none of it.
 */
async function writePlan(db: SqliteDatabase, request: RecordTextRequest): Promise<PlanRecord> {
  return db.transaction(async (transaction) => {
    const text = request.text;
    const version = await nextVersion(transaction, "atelier_plan");
    await transaction.run("INSERT INTO atelier_plan (version, doc) VALUES (?, ?)", version, text);
    return { version, text };
  });
}

/** Record the candidates block a seat returned as a new version of it, verbatim. */
async function writeCandidates(
  db: SqliteDatabase,
  request: RecordTextRequest,
): Promise<CandidatesRecord> {
  return db.transaction(async (transaction) => {
    const text = request.text;
    const version = await nextVersion(transaction, "atelier_candidates");
    await transaction.run(
      "INSERT INTO atelier_candidates (version, doc) VALUES (?, ?)",
      version,
      text,
    );
    return { version, text };
  });
}

/**
 * Record the receipt of one seat check for its attempt. The table is insert-only,
 * the same way an answer is: a second receipt for an attempt is refused, so the
 * one the check left is never replaced behind the back of the audit.
 */
async function writeSeatCheck(
  db: SqliteDatabase,
  request: SeatCheckRequest,
): Promise<SeatCheckRecord> {
  return db.transaction(async (transaction) => {
    const stored = await transaction.get<{ attempt: number }>(
      "SELECT attempt FROM atelier_seat_check WHERE attempt = ?",
      request.attempt,
    );
    if (stored !== undefined) {
      throw new DocumentRefused([
        {
          code: "STORE_INCONSISTENT",
          detail: `attempt ${request.attempt} already has a check receipt, which is preserved`,
        },
      ]);
    }
    const doc = JSON.stringify(request.receipt);
    await transaction.run(
      "INSERT INTO atelier_seat_check (attempt, doc) VALUES (?, ?)",
      request.attempt,
      doc,
    );
    return {
      attempt: request.attempt,
      receipt: readStoredJson<RunCheckReceipt>(doc, "a seat check receipt"),
    };
  });
}

/** Every review the store holds, oldest version first, each read with the diff it answered. */
async function readReviews(db: SqliteExecutor): Promise<ReviewRecord[]> {
  const rows = await db.all<{ version: number; diff: string; doc: string }>(
    "SELECT version, diff, doc FROM atelier_review ORDER BY version ASC",
  );
  return rows.map((row) => {
    const diffFiles = readStoredJson<readonly string[]>(row.diff, "a review diff");
    const output = requireParsed(row.doc, (raw) => parseReviewOutput(raw, diffFiles));
    return { version: row.version, seat: output.seat, diffFiles, output };
  });
}

/** Every decision the store holds, oldest version first, each read with the offers it answered. */
async function readDecisions(db: SqliteExecutor): Promise<DecisionRecord[]> {
  const rows = await db.all<{ version: number; engine: string; scope: string; doc: string }>(
    "SELECT version, engine, scope, doc FROM atelier_decision ORDER BY version ASC",
  );
  return rows.map((row) => {
    const scope = readStoredJson<DecisionScope>(row.scope, "a decision scope");
    const document = requireParsed(row.doc, (raw) => parseDecisionDocument(raw, scope));
    return { version: row.version, engine: readEngine(row.engine), scope, document };
  });
}

/** Every plan the store holds, oldest version first, read as the seat wrote it. */
async function readPlans(db: SqliteExecutor): Promise<PlanRecord[]> {
  const rows = await db.all<{ version: number; doc: string }>(
    "SELECT version, doc FROM atelier_plan ORDER BY version ASC",
  );
  return rows.map((row) => ({ version: row.version, text: row.doc }));
}

/** Every candidates block the store holds, oldest version first, read as the seat returned it. */
async function readCandidates(db: SqliteExecutor): Promise<CandidatesRecord[]> {
  const rows = await db.all<{ version: number; doc: string }>(
    "SELECT version, doc FROM atelier_candidates ORDER BY version ASC",
  );
  return rows.map((row) => ({ version: row.version, text: row.doc }));
}

/** Every check a seat ran, oldest attempt first, read as the seat recorded it. */
async function readSeatChecks(db: SqliteExecutor): Promise<SeatCheckRecord[]> {
  const rows = await db.all<{ attempt: number; doc: string }>(
    "SELECT attempt, doc FROM atelier_seat_check ORDER BY attempt ASC",
  );
  return rows.map((row) => ({
    attempt: row.attempt,
    receipt: readStoredJson<RunCheckReceipt>(row.doc, "a seat check receipt"),
  }));
}

/** A close the caller may ask for more than once, over the same connection. */
function closeOnce(db: SqliteDatabase): () => Promise<void> {
  let closing: Promise<void> | undefined;
  return () => {
    closing ??= db.close();
    return closing;
  };
}

/** The writable runtime over one open database. */
function runtimeOver(db: SqliteDatabase, restartLimit: number): Runtime {
  return {
    readDurability: () => readSynchronous(db),
    create: (request) => createRun(db, request),
    approve: (request) => approveRun(db, request),
    admit: (request) => admit(db, request),
    commit: (request) => commitTransition(db, request),
    resume: (request) => resumeRun(db, request, restartLimit),
    answer: (request) => recordAnswer(db, request),
    answers: () => readAnswers(db),
    derive: (request) => deriveTicket(db, request),
    recordReview: (request) => writeReview(db, request),
    recordDecision: (request) => writeDecision(db, request),
    recordPlan: (request) => writePlan(db, request),
    recordCandidates: (request) => writeCandidates(db, request),
    recordSeatCheck: (request) => writeSeatCheck(db, request),
    show: () => readView(db),
    close: closeOnce(db),
  };
}

/**
 * Open the store: set the durability, read it back from the same connection, and
 * refuse to continue unless it reads FULL. Nothing is written before the
 * verification passes, and a refused open closes its connection.
 */
export async function openRuntime(
  path: string,
  options: OpenOptions = {},
): Promise<Runtime> {
  const db = await openNodeSqliteDatabase(path);
  try {
    await db.exec("PRAGMA synchronous = FULL");
    const observed = await (options.readDurability ?? readSynchronous)(db);
    if (observed !== REQUIRED_SYNCHRONOUS) throw new UnverifiedDurability(observed);
    await createSchema(db);
  } catch (error) {
    try {
      await db.close();
    } catch {
      // The refusal is the error to report; a close failure must not replace it.
    }
    throw error;
  }
  return runtimeOver(db, options.restartLimit ?? RESTART_LIMIT_DEFAULT);
}

/**
 * Open the store for reading only. The read-only adapter configures nothing and
 * checkpoints nothing, so the projection leaves the store file exactly as it
 * found it, and there is no way to write through it.
 */
export async function openProjection(path: string): Promise<Projection> {
  const db = await openNodeSqliteDatabase(path, { mode: "read-only" });
  return { show: () => readView(db), close: closeOnce(db) };
}

/**
 * Record one seat check receipt from its own connection: the tool that ran the
 * check calls this while the run's runtime is open, and the table is
 * insert-only, so WAL lets the two connections coexist.
 */
export async function recordSeatCheck(
  store: string,
  request: SeatCheckRequest,
): Promise<SeatCheckRecord> {
  const runtime = await openRuntime(store);
  try {
    return await runtime.recordSeatCheck(request);
  } finally {
    await runtime.close();
  }
}
