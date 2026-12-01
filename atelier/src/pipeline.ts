/**
 * The pipeline: one run, walked from `ticket` to a completed verdict.
 *
 * This module composes the pieces the rest of the build already has and decides
 * nothing they can decide themselves: the machine owns the transition rules, the
 * guards own the objective evidence, the durable runtime owns the record, the
 * agents module owns the worker attempt and the decision seats own the judgement.
 * What
 * lives here is the order they run in, the state a step is executed from, and the
 * two kinds of artifact none of those modules keeps.
 *
 * Four things hold for every step, and each one is why the code looks the way it
 * does:
 *
 * - A step executes the phase it names and nothing else. The caller's phase is
 *   checked before any work runs, so a stale request consults no model, writes no
 *   attempt and moves nothing.
 * - The phase itself is read from the run's own history: the store records the
 *   outcome of every transition, and a phase is the number of advances it holds.
 *   No second record of the phase exists, so two records cannot disagree.
 * - The retry limit is the runtime's. The same number is handed to the worker
 *   driver the pipeline builds, so the count the store enforces and the limit the
 *   attempt is configured with are one value, never two.
 * - Nothing the guards did not measure reads as green. A guard with no
 *   measurement on record is handed to the machine as `failed`, because a step
 *   that never ran a check has not passed it.
 *
 * The two artifacts the runtime's closed schema models live in the run document
 * itself, and nowhere else: the human approval, bound to the hash of the goal
 * bytes it was granted for and carrying the baseline it was granted over, and the
 * last refusal, with the closed code, the phase it occurred in, the reason and
 * the paths the machine reported. A retry is answered with that refusal and never
 * with a transcript, and a reader needs no file beside the store to find either.
 */

import { mkdir, stat } from "node:fs/promises";
import { dirname } from "node:path";

import type { Models } from "@earendil-works/pi-ai";
import type { ModelRef } from "@earendil-works/pi-durable";
import { openNodeSqliteDatabase } from "@earendil-works/pi-durable/storage/sqlite/node";

import { resolveWorkerModel, resumeAttempt, runAttempt } from "./agents.ts";
import type { AttemptDriver, AttemptResult, AttemptTask, WorkerSetup } from "./agents.ts";
import { sha256Hex } from "./bytes.ts";
import { chainView, nextStorePath, runDocOf } from "./chain.ts";
import type { ChainView } from "./chain.ts";
import type { DomainRejectionCode } from "./codes.ts";
import { containTicket, parseGoalDoc } from "./goal.ts";
import type { GoalProjection } from "./goal.ts";
import {
  evaluateImplementation,
  evaluateWorkspace,
  recheckObjective,
  runCheck,
} from "./guards.ts";
import type {
  BaselineEvidence,
  CheckOutcome,
  DiffEvidence,
  CheckReceipt,
  CommandRunner,
  GitRunner,
  ImplementationOutcome,
  WorkspaceRecord,
} from "./guards.ts";
import { createHarnessDriver } from "./harness.ts";
import {
  DECIDER_SEAT,
  DECIDER_STRONG_SEAT,
} from "./decider.ts";
import {
  CYCLE_CEILING,
  CYCLE_FLOOR,
  REFACTOR_REFERENCES,
  REFACTOR_SEAT,
  cycleBand,
  detectionDispatch,
  partitionCandidates,
  planDispatch,
} from "./refactorLane.ts";
import type { Candidate, RefactorSeat } from "./refactorLane.ts";
import type {
  DeciderDispatch,
  DeciderEngine,
  DecisionDocument,
} from "./decider.ts";
import { decideTransition, transitionReceipt } from "./machine.ts";
import { REVIEW_FIX_ATTEMPTS } from "./machine.ts";
import type {
  AttemptRef,
  ExecutionState,
  GuardResults,
  HumanApproval,
  ImplementationGuard,
  PhaseRequest,
  TransitionDecision,
  TransitionInput,
  TransitionRejectionCode,
} from "./machine.ts";
import { createPlannerSeat } from "./planner.ts";
import type { PlannerSeat } from "./planner.ts";
import { openProjection, openRuntime, recordSeatCheck } from "./runtime.ts";
import type {
  AttemptAnswer,
  DecisionRecord,
  Judgement,
  Runtime,
  RuntimeView,
  SeatCheckRecord,
  VerdictRecord,
} from "./runtime.ts";
import { severityRule } from "./review.ts";
import type { ReviewOutput, ReviewSeat, SeatedReview, SeverityOutcome } from "./review.ts";
import { PHASES } from "./schema.ts";
import type {
  AttemptPolicyDoc,
  AttemptRole,
  CheckDisagreement,
  DerivedTicketDoc,
  DocumentResult,
  FinalVerdict,
  Phase,
  Result,
  RunApproval,
  RunDoc,
  RunExecution,
  RunOutcome,
  RunRefusal,
  RunTransition,
  Ticket,
  TicketCheck,
  ValidationError,
} from "./schema.ts";

// --- The run's vocabulary: the phases, and the one step out of each ---

/** The phase one step asks the machine for. */
const NEXT_REQUEST: Readonly<Record<Phase, PhaseRequest>> = {
  ticket: "implementation",
  implementation: "review",
  review: "verdict",
  verdict: "refactor",
  refactor: "completed",
};

/** A guard that measured nothing never reads as green: it fails with the code of a check that did not run. */
const UNMEASURED_IMPLEMENTATION: ImplementationGuard = {
  status: "failed",
  code: "CHECK_FAILED",
  paths: [],
};

/** The guards of a step that measured nothing. */
const UNMEASURED: GuardResults = {
  baseline: "failed",
  implementation: UNMEASURED_IMPLEMENTATION,
  objectiveRecheck: "failed",
};

// --- The options this module needs ---

/**
 * The worker driver factory. It takes the run's retry limit, so the limit the
 * store counts and the limit the driver is configured with cannot drift apart.
 */
export interface WorkerFactory {
  (restartLimit: number): Result<AttemptDriver>;
}

/** Everything a pipeline step needs, and nothing it may resolve by itself. */
export interface PipelineOptions {
  /** The repository root the run works in. */
  readonly workspace: string;
  /** The store the run is recorded in: one SQLite file, one run. */
  readonly store: string;
  readonly git: GitRunner;
  readonly runner: CommandRunner;
  /** The environment the worker's model pair is resolved from, and nothing else. */
  readonly environment: Readonly<Record<string, string | undefined>>;
  /** The model client: the pair is resolved here and the attempt's harness runs here. */
  readonly models: Models;
  /**
   * How many times an attempt may be cut off before it ends: the runtime's count,
   * the worker's harness limit, and the count every seat's conversation is built
   * with and records in the commit that creates it.
   */
  readonly restartLimit: number;
  /** How the worker driver is built. Default: the real one, over the run's store. */
  readonly worker?: WorkerFactory;
  /**
   * The two decision seats the verdict phase consults: the ordinary one, and the
   * appeal seat an escalation is handed to. Without the ordinary one the run cannot
   * complete; without the appeal one an escalation is blocked. Both are built for
   * the restarts this run counts by the shell that configures them.
   */
  readonly decider?: DeciderEngine;
  readonly deciderStrong?: DeciderEngine;
  /** The planner. Without one the run derives through the seat built over its own boundaries. */
  readonly planner?: PlannerSeat;
  /**
   * The two review seats. Without them the review step is blocked before it writes
   * anything, and the seat that is missing is the one it names.
   */
  readonly reviewer?: SeatedReview;
  readonly qa?: SeatedReview;
  /**
   * The detection seat the refactor phase consults. Without one the phase is
   * blocked before it writes anything, and the seat that is missing is the one it
   * names.
   */
  readonly refactor?: RefactorSeat;
  /** Clock value the caller supplies: no step reads a clock of its own. */
  readonly clock?: () => string;
}

/** The human approval the run document holds, bound to the hash of the goal bytes it was granted for. */
export type ApprovalRecord = RunApproval;

/** The last refusal the run document holds: its closed code and the phase it occurred in. */
export type RefusalRecord = RunRefusal;

/** One attempt of the run, as the run exposes it. */
export interface AttemptView {
  readonly attempt: number;
  readonly role: AttemptRole;
  /** The conversation the attempt ran in, or null when it named none. */
  readonly conversation: string | null;
  /** The answer the attempt produced, verbatim, or null when it produced none. */
  readonly answer: string | null;
}

/**
 * One receipt the store holds: the request id it answered, the revision that request
 * produced and the artifact the transition it recorded was recorded against.
 */
export interface ReceiptView {
  readonly requestId: string;
  readonly revision: number;
  readonly artifactSha256: string;
}

/** The run as a caller reads it. */
export interface RunView {
  readonly runId: string;
  readonly request: string;
  readonly requestSha256: string;
  readonly expectedBranch: string;
  readonly baseCommit: string;
  readonly phase: Phase;
  readonly status: "open" | "completed";
  readonly verdict: FinalVerdict | null;
  readonly revision: number;
  readonly restartLimit: number;
  /** The reference of the current attempt's conversation, or null while none is recorded. */
  readonly conversation: string | null;
  readonly attempts: readonly AttemptView[];
  readonly approval: ApprovalRecord | null;
  readonly refusal: RefusalRecord | null;
  /** The judgement the run closed on, or the one it was last refused with. */
  readonly judgement: VerdictRecord | null;
  /**
   * The transitions the run document holds, oldest first, with the outcome, the
   * revision each one produced and the instant it was recorded at: the record the
   * store keeps is the record the view shows, and no other list is derived here.
   */
  readonly history: readonly RunTransition[];
  /**
   * The receipts the store holds, in commit order: one per request id that
   * passed the commit path, with the revision that request produced and the
   * artifact its transition was recorded against. A revision the store answered is
   * a transition it holds, but the converse does not hold: creating the run,
   * admitting an attempt and refusing one at its restart limit each record a
   * transition without passing that path, so the receipts are the commits that
   * passed it, not the whole history.
   */
  readonly receipts: readonly ReceiptView[];
}

/** What one command did to the run. */
export type StepKind =
  | "initialised"
  | "approved"
  | "advanced"
  | "completed"
  | "resumed"
  | "refused"
  | "blocked";

export interface StepResult {
  readonly kind: StepKind;
  /** The phase the run is in when the step returns. */
  readonly phase: Phase;
  /** The verdict the run closed with, when the step completed it. */
  readonly verdict: FinalVerdict | null;
  /** The closed code the step recorded, or null when nothing was refused. */
  readonly code: TransitionRejectionCode | null;
  readonly reason: string;
  readonly view: RunView | null;
}

/** A store artifact the pipeline cannot read: the step fails closed and writes nothing. */
export class PipelineRefused extends Error {
  readonly code: TransitionRejectionCode;

  constructor(code: TransitionRejectionCode, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "PipelineRefused";
    this.code = code;
  }
}

export interface InitInput {
  readonly runId: string;
  /** The goal document's raw bytes, verbatim: the run is bound to them. */
  readonly request: string;
  readonly expectedBranch: string;
  readonly baseCommit: string;
}

export interface ApproveInput {
  readonly approver: string;
}

export interface AdvanceInput {
  /** The phase the caller believes the run is in. */
  readonly from: Phase;
}

// --- The state one step is executed from ---

interface RunState {
  readonly runtimeView: RuntimeView;
  readonly run: RunDoc;
  readonly phase: Phase;
  readonly answers: readonly AttemptAnswer[];
}

/** The phase the run is in: the number of advances its history holds. */
function phaseOf(run: RunDoc): Phase {
  const advanced = run.history.filter((entry) => entry.outcome === "advanced").length;
  const phase = PHASES[advanced];
  if (phase === undefined) {
    throw new PipelineRefused(
      "STORE_INCONSISTENT",
      `the run records ${advanced} advances, and this build walks ${PHASES.length} phases`,
    );
  }
  return phase;
}

async function readState(runtime: Runtime): Promise<RunState | null> {
  const runtimeView = await runtime.show();
  const run = runtimeView.run;
  if (run === null) return null;
  const answers = await runtime.answers();
  return { runtimeView, run, phase: phaseOf(run), answers };
}

/** What the run is executing right now: the newest attempt, while it has no answer. */
function executionOf(state: RunState): ExecutionState {
  const newest = state.runtimeView.attempts.at(-1);
  const answered =
    newest === undefined ||
    state.answers.some((entry) => entry.attempt === newest.attempt);
  const inFlight: AttemptRef =
    state.run.execution === "running" && newest !== undefined && !answered
      ? { phase: state.phase, attempt: newest.attempt }
      : "none";
  return {
    revision: state.run.revision,
    attempts: attemptsByPhase(state.run.history),
    inFlight,
  };
}

/**
 * How many attempts each phase consumed, read from the history alone: an admission
 * is filed under the phase the run was in when it happened.
 *
 * Counting by attempt role would file the fix attempt a blocked review round opens
 * under the implementation phase, because a fix attempt is an implementer attempt
 * like any other. The phase the run stood in is the fact the counter is about.
 */
function attemptsByPhase(history: readonly RunTransition[]): Record<Phase, number> {
  const counts = {} as Record<Phase, number>;
  for (const phase of PHASES) counts[phase] = 0;
  let index = 0;
  for (const entry of history) {
    if (entry.outcome === "advanced") {
      index += 1;
      continue;
    }
    if (entry.outcome !== "admitted") continue;
    const phase = PHASES[index];
    if (phase === undefined) {
      throw new PipelineRefused(
        "STORE_INCONSISTENT",
        `the run records an admission ${index} phases in, and this build walks ${PHASES.length} phases`,
      );
    }
    counts[phase] += 1;
  }
  return counts;
}

/** The approval, as the run document holds it, or null while none was granted. */
function approvalOf(state: RunState): HumanApproval {
  const approval = state.run.approval;
  if (approval === null) return { status: "pending" };
  return {
    status: "approved",
    approver: approval.approver,
    approvedAt: approval.approvedAt,
    goalSha256: approval.goalSha256,
  };
}

/** The baseline the guards run against: the one the approval carries, or none. */
function baselineOf(state: RunState): BaselineEvidence {
  const approval = state.run.approval;
  if (approval === null) {
    // Nothing passed: no check ran, so the gate the guards apply stays red.
    return { argv: [], outcome: { kind: "exit", code: 1 } };
  }
  return { argv: [...approval.baseline.argv], outcome: approval.baseline.outcome };
}

/** The workspace identity the ticket gate recorded: the branch and commit the run started on. */
function recordedWorkspace(state: RunState): WorkspaceRecord {
  return { branch: state.run.expectedBranch, head: state.run.baseCommit };
}

/** The newest derivation the store holds, or the refusal a run with none earns. */
function derivedOf(state: RunState): Result<DerivedTicketDoc> {
  const newest = state.runtimeView.tickets.at(-1);
  if (newest === undefined) {
    return {
      ok: false,
      error: [
        {
          code: "DERIVATION_PENDING",
          detail: "the approved goal has no derived ticket, so nothing is executed yet",
        },
      ],
    };
  }
  return { ok: true, value: newest.doc };
}

/** Whether the derivation the store holds stays inside the goal and runs the check it names. */
function containedIn(goal: GoalProjection, derived: DerivedTicketDoc): boolean {
  const paths = [...derived.allowedPaths, ...derived.contextPaths];
  return containTicket(goal, paths, derived.check).ok;
}

function describeErrors(errors: readonly ValidationError[]): string {
  return errors.map((error) => `${error.code}: ${error.detail}`).join("; ");
}

function describeOutcome(outcome: CheckOutcome): string {
  switch (outcome.kind) {
    case "exit":
      return `exit ${outcome.code}`;
    case "timeout":
      return "timeout";
    case "spawn_error":
      return `spawn error: ${outcome.message}`;
    default:
      return "an outcome this build does not know";
  }
}

function uniqueSorted(values: readonly string[]): string[] {
  return [...new Set(values)].sort();
}

/**
 * The receipts the store holds, read from the store alone: the request id of every
 * request it has answered, in the order the transitions those requests produced
 * were recorded. The read opens the store read-only and closes it again, so
 * reading a receipt list writes nothing.
 */
async function receiptsOf(store: string): Promise<ReceiptView[]> {
  const db = await openNodeSqliteDatabase(store, { mode: "read-only" });
  try {
    const rows = await db.all<{
      request_id: string;
      revision: number;
      artifact_sha256: string;
    }>("SELECT request_id, revision, artifact_sha256 FROM atelier_receipt ORDER BY revision");
    return rows.map((row) => ({
      requestId: row.request_id,
      revision: row.revision,
      artifactSha256: row.artifact_sha256,
    }));
  } finally {
    await db.close();
  }
}

/**
 * The view of one committed state: the receipts the store holds are read first and
 * handed to the assembly, so the store read and the render are two named steps and
 * neither hides the other.
 */
async function viewOf(state: RunState, options: PipelineOptions): Promise<RunView> {
  return viewOfState(state, options, await receiptsOf(options.store));
}

/** The view itself: the run's state and the receipts the store holds, field by field. */
function viewOfState(
  state: RunState,
  options: PipelineOptions,
  receipts: readonly ReceiptView[],
): RunView {
  const runtimeView = state.runtimeView;
  const current = runtimeView.conversation;
  const newest = runtimeView.attempts.at(-1)?.attempt;
  const attempts: AttemptView[] = runtimeView.attempts.map((policy) => {
    const answer = state.answers.find((entry) => entry.attempt === policy.attempt);
    return {
      attempt: policy.attempt,
      role: policy.role,
      conversation: answer?.conversation ?? (policy.attempt === newest ? current : null),
      answer: answer?.answer ?? null,
    };
  });
  const lifecycle = state.run.lifecycle;
  return {
    runId: state.run.runId,
    request: state.run.request,
    requestSha256: state.run.requestSha256,
    expectedBranch: state.run.expectedBranch,
    baseCommit: state.run.baseCommit,
    phase: state.phase,
    status: lifecycle.status,
    verdict: lifecycle.status === "completed" ? lifecycle.verdict : null,
    revision: state.run.revision,
    restartLimit: options.restartLimit,
    conversation: current,
    attempts,
    approval: state.run.approval,
    refusal: state.run.refusal,
    judgement: runtimeView.verdict,
    history: state.run.history,
    receipts,
  };
}

/**
 * Run one step's body over the store, and close the store whatever the body does.
 * Opening the writable runtime and closing it are one resource scope, and every
 * step that writes needs exactly that scope.
 */
async function withRuntime<T>(
  options: PipelineOptions,
  body: (runtime: Runtime) => Promise<T>,
): Promise<T> {
  const runtime = await openRuntime(options.store, { restartLimit: options.restartLimit });
  try {
    return await body(runtime);
  } finally {
    await runtime.close();
  }
}

// --- The step results, and the one place a decision is recorded ---

function clockOf(options: PipelineOptions): string {
  return (options.clock ?? (() => new Date().toISOString()))();
}

function blocked(
  phase: Phase,
  code: TransitionRejectionCode | null,
  reason: string,
  view: RunView | null,
): StepResult {
  return { kind: "blocked", phase, verdict: null, code, reason, view };
}

function refusal(
  phase: Phase,
  code: TransitionRejectionCode,
  reason: string,
  view: RunView | null,
): StepResult {
  return { kind: "refused", phase, verdict: null, code, reason, view };
}

/**
 * One commit, decided: what it records, what it says, what it leaves behind and the
 * artifact it was recorded against.
 */
interface Plan {
  readonly command: string;
  readonly outcome: RunOutcome;
  readonly code: TransitionRejectionCode | null;
  readonly reason: string;
  readonly paths: readonly string[];
  readonly verdict: FinalVerdict | null;
  /** The hash of the artifact this transition is recorded against. */
  readonly artifactSha256: string;
  readonly judgement?: Judgement;
  readonly disagreement?: CheckDisagreement;
}

function machineInputOf(input: {
  readonly state: RunState;
  readonly from: Phase;
  readonly at: string;
  readonly guards: GuardResults;
  readonly artifactSha256: string;
  readonly decision: DecisionDocument | null;
  readonly review: SeverityOutcome | null;
}): TransitionInput {
  const goal = parseGoalDoc(input.state.run.request);
  const derived = input.state.runtimeView.tickets.at(-1)?.doc ?? null;
  const containment =
    derived === null || !goal.ok
      ? null
      : containTicket(
          { areaScope: goal.value.areaScope, check: goal.value.check },
          [...derived.allowedPaths, ...derived.contextPaths],
          derived.check,
        );
  return {
    request: {
      requestId: `${input.from}@${input.state.run.revision}`,
      from: input.from,
      requested: NEXT_REQUEST[input.from],
    },
    phase: input.state.phase,
    status: input.state.run.lifecycle,
    execution: executionOf(input.state),
    approval: approvalOf(input.state),
    guards: input.guards,
    goal,
    derived,
    containment,
    decision: input.decision,
    review: input.review,
    artifactSha256: input.artifactSha256,
    createdAt: input.at,
  };
}

function planOf(
  command: string,
  input: TransitionInput,
  decision: TransitionDecision,
): Plan {
  const receipt = transitionReceipt(input, decision);
  switch (decision.kind) {
    case "advance":
      return {
        command,
        outcome: "advanced",
        code: null,
        reason: receipt.reason,
        paths: [],
        verdict: null,
        artifactSha256: input.artifactSha256,
      };
    case "complete":
      return {
        command,
        outcome: "completed",
        code: receipt.code,
        reason: receipt.reason,
        paths: [],
        verdict: decision.verdict,
        artifactSha256: input.artifactSha256,
      };
    case "stay":
    case "reject":
      return {
        command,
        outcome: "rejected",
        code: receipt.code,
        reason: receipt.reason,
        paths: receipt.paths,
        verdict: null,
        artifactSha256: input.artifactSha256,
      };
    default:
      throw new PipelineRefused("STORE_INCONSISTENT", "the machine answered with no decision");
  }
}

function refusalPlan(
  command: string,
  code: TransitionRejectionCode,
  reason: string,
  artifactSha256: string,
  paths: readonly string[] = [],
): Plan {
  return { command, outcome: "rejected", code, reason, paths, verdict: null, artifactSha256 };
}

/**
 * Record one decided step: the transition in the store and the view the run is in
 * afterwards. The refusal the step decided is part of the same commit, so an audit
 * reads one story and not two: a transition that decides none clears the last one.
 */
async function record(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  plan: Plan,
  at: string,
): Promise<StepResult> {
  const judgement = plan.judgement;
  // A refusal that found an attempt in flight did not end it: the run keeps
  // executing, so the attempt it names is still the attempt a resume picks up.
  const execution: RunExecution = plan.code === "ATTEMPT_IN_FLIGHT" ? "running" : "idle";
  await runtime.commit({
    requestId: `${plan.command}@${state.run.revision}`,
    expectedRevision: state.run.revision,
    artifactSha256: plan.artifactSha256,
    outcome: plan.outcome,
    execution,
    at,
    ...(judgement === undefined ? {} : { judgement }),
    ...(plan.disagreement === undefined ? {} : { disagreement: plan.disagreement }),
    ...(plan.code === null
      ? {}
      : {
          refusal: {
            phase: state.phase,
            code: plan.code,
            reason: plan.reason,
            paths: [...plan.paths],
            at,
          },
        }),
  });
  const after = await readState(runtime);
  if (after === null) {
    throw new PipelineRefused("STORE_INCONSISTENT", "the store lost the run it just committed");
  }
  const kind: StepKind =
    plan.outcome === "advanced"
      ? "advanced"
      : plan.outcome === "completed"
        ? "completed"
        : "refused";
  return {
    kind,
    phase: after.phase,
    verdict: plan.verdict,
    code: plan.code,
    reason: plan.reason,
    view: await viewOf(after, options),
  };
}

// --- The worker seat, and the artifact a retry inherits ---

interface WorkerSeat {
  readonly driver: AttemptDriver;
  readonly model: ModelRef;
}

/** The worker driver of this run: the run's retry limit, and a pair the client holds. */
function workerSeat(options: PipelineOptions): Result<WorkerSeat> {
  const model = resolveWorkerModel(options.environment, options.models);
  if (!model.ok) return model;
  const factory = options.worker ?? harnessWorker(options);
  const driver = factory(options.restartLimit);
  if (!driver.ok) return driver;
  return { ok: true, value: { driver: driver.value, model: model.value } };
}

/** The real driver: pi-durable's Harness, one attempt at a time, over the run's store. */
function harnessWorker(options: PipelineOptions): WorkerFactory {
  return (restartLimit) =>
    createHarnessDriver({
      environment: options.environment,
      models: options.models,
      workspace: options.workspace,
      store: options.store,
      restartLimit,
    });
}

/** The diff the workspace carries right now, or null when the guards cannot establish one. */
async function measuredDiff(options: PipelineOptions, state: RunState): Promise<string | null> {
  const workspace = await evaluateWorkspace({
    git: options.git,
    recorded: recordedWorkspace(state),
    baseRef: state.run.baseCommit,
    baseline: baselineOf(state),
  });
  return workspace.ok ? workspace.value.patch : null;
}

/** The evidence one attempt leaves in the store, verbatim. */
function evidenceText(outcome: ImplementationOutcome): string {
  return JSON.stringify(outcome.ok ? outcome.value : outcome.evidence);
}

// --- Init: the run is created here and starts nowhere else ---

async function gitText(git: GitRunner, args: readonly string[]): Promise<string> {
  const result = await git.run(args);
  if (result.status !== 0) {
    throw new PipelineRefused(
      "WORKSPACE_MISMATCH",
      `git ${args.join(" ")} exited ${result.status}: ${result.stderr.trim()}`,
    );
  }
  return result.stdout.trim();
}

/** Why this workspace cannot start a run, or null when it can. */
async function startRefusal(
  options: PipelineOptions,
  input: InitInput,
): Promise<string | null> {
  const branch = await gitText(options.git, ["rev-parse", "--abbrev-ref", "HEAD"]);
  if (branch !== input.expectedBranch) {
    return `the worktree is on ${branch}, and the run starts on ${input.expectedBranch}`;
  }
  const head = await gitText(options.git, ["rev-parse", "HEAD"]);
  if (head !== input.baseCommit) {
    return `HEAD is ${head}, and the run starts at ${input.baseCommit}`;
  }
  const status = await gitText(options.git, ["status", "--porcelain"]);
  if (status.length > 0) {
    return `the worktree is dirty, so the run cannot start on it: ${status}`;
  }
  return null;
}

export async function initRun(
  options: PipelineOptions,
  input: InitInput,
): Promise<StepResult> {
  const detail = await startRefusal(options, input);
  if (detail !== null) {
    return refusal("ticket", "WORKSPACE_MISMATCH", detail, null);
  }
  const at = clockOf(options);
  return await withRuntime(options, async (runtime) => {
  const existing = await runtime.show();
  if (existing.run !== null) {
    return refusal(
      "ticket",
      "RUN_BUSY",
      `the store already holds run ${existing.run.runId}, so ${input.runId} starts nowhere`,
      null,
    );
  }
  // The store creates the run itself: the document, its lifecycle and
  // execution=idle, with no attempt behind it. No attempt is fabricated to give
  // the run an identity, so the first worker attempt is attempt 1.
  await runtime.create({
    runId: input.runId,
    request: input.request,
    requestSha256: sha256Hex(input.request),
    expectedBranch: input.expectedBranch,
    baseCommit: input.baseCommit,
    at,
  });
  const state = await readState(runtime);
  if (state === null) {
    throw new PipelineRefused("STORE_INCONSISTENT", "the store lost the run it just created");
  }
  return {
    kind: "initialised",
    phase: state.phase,
    verdict: null,
    code: null,
    reason: `the run starts on ${input.expectedBranch} at ${input.baseCommit}`,
    view: await viewOf(state, options),
  };
  });
}

// --- Approve-goal: the human gate ---

export async function approveGoal(
  options: PipelineOptions,
  input: ApproveInput,
): Promise<StepResult> {
  const at = clockOf(options);
  return await withRuntime(options, async (runtime) => {
  const state = await readState(runtime);
  if (state === null) {
    return blocked("ticket", null, "the store holds no run: init starts one", null);
  }
  const recorded = state.run.approval;
  if (recorded !== null) {
    // One run holds one approval: a second one is refused, and the store refuses
    // it too. The step records the refusal the gate names.
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "approve-goal",
        "HUMAN_APPROVAL_REQUIRED",
        `the run already holds the approval ${recorded.approver} granted at ${recorded.approvedAt} for goal ${recorded.goalSha256}, so a second approval is refused`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  const goal = parseGoalDoc(state.run.request);
  if (!goal.ok) {
    const first = goal.error[0];
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "approve-goal",
        first?.code ?? "GOAL_INVALID",
        `goal rejected: ${describeErrors(goal.error)}`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  const baseline = await runCheck(goal.value.check, options.runner);
  if (!baseline.ok) {
    const first = baseline.error[0];
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "approve-goal",
        first?.code ?? "CHECK_FAILED",
        `the baseline check could not be recorded: ${first?.detail ?? "the parser named no defect"}`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  const outcome = baseline.value.outcome;
  if (!(outcome.kind === "exit" && outcome.code === 0)) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "approve-goal",
        "BASELINE_FAILED",
        `the baseline check \`${baseline.value.argv.join(" ")}\` did not pass (${describeOutcome(outcome)}), so the goal is not approved`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  await runtime.approve({
    runId: state.run.runId,
    approver: input.approver,
    approvedAt: at,
    goalSha256: state.run.requestSha256,
    baseline: baseline.value,
  });
  const after = await readState(runtime);
  if (after === null) {
    throw new PipelineRefused("STORE_INCONSISTENT", "the store lost the run it just approved");
  }
  return {
    kind: "approved",
    phase: after.phase,
    verdict: null,
    code: null,
    reason: `${input.approver} approved goal ${state.run.requestSha256} over a green baseline (${describeOutcome(outcome)})`,
    view: await viewOf(after, options),
  };
  });
}

// --- Advance: exactly the phase it names, one step, and stop ---

export async function advance(
  options: PipelineOptions,
  input: AdvanceInput,
): Promise<StepResult> {
  const at = clockOf(options);
  return await withRuntime(options, async (runtime) => {
  const state = await readState(runtime);
  if (state === null) {
    return blocked("ticket", null, "the store holds no run: init starts one", null);
  }
  // The request is checked against the run before any work runs: a stale phase,
  // a closed lifecycle or an attempt in flight is answered without consulting a
  // model, admitting an attempt or moving anything.
  const probe = machineInputOf({
    state,
    from: input.from,
    at,
    guards: UNMEASURED,
    artifactSha256: state.run.requestSha256,
    decision: null,
    review: null,
  });
  const currency = decideTransition(probe);
  if (currency.kind !== "advance" && currency.kind !== "complete") {
    const code = currency.kind === "reject" ? currency.code : currency.receipt.code;
    if (code === "INVALID_TRANSITION" || code === "ATTEMPT_IN_FLIGHT") {
      return await record(options, runtime, state, planOf("advance", probe, currency), at);
    }
  }
  switch (state.phase) {
    case "ticket":
      return await advanceTicket(options, runtime, state, input.from, at);
    case "implementation":
      return await advanceImplementation(options, runtime, state, input.from, at);
    case "review":
      return await advanceReview(options, runtime, state, input.from, at);
    case "verdict":
      return await advanceVerdict(options, runtime, state, input.from, at);
    case "refactor":
      return await advanceRefactor(options, runtime, state, input.from, at);
    default:
      throw new PipelineRefused(
        "STORE_INCONSISTENT",
        `the run is in ${JSON.stringify(state.phase)}, which this build does not walk`,
      );
  }
  });
}

async function advanceTicket(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  from: Phase,
  at: string,
): Promise<StepResult> {
  if (state.run.approval === null) {
    // No approval means no measured baseline: the machine would report a baseline
    // that never ran as red, so the refusal names the gate that is missing.
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "advance",
        "HUMAN_APPROVAL_REQUIRED",
        "the run holds no approval on record, so no baseline was measured and no ticket advances",
        state.run.requestSha256,
      ),
      at,
    );
  }
  const current = await derivedRun(options, runtime, state);
  if (!current.ok) return current.blocked;
  const input = machineInputOf({
    state: current.value,
    from,
    at,
    guards: {
      baseline: "passed",
      implementation: UNMEASURED_IMPLEMENTATION,
      objectiveRecheck: "failed",
    },
    artifactSha256: current.value.run.requestSha256,
    decision: null,
    review: null,
  });
  return await record(
    options,
    runtime,
    current.value,
    planOf("advance", input, decideTransition(input)),
    at,
  );
}

/**
 * The state the ticket step decides from: the one it was handed while the store
 * already holds a derivation the goal contains, and the state after one derivation
 * otherwise, so a retry the goal refused derives again instead of re-deciding a
 * ticket the goal does not contain.
 */
async function derivedRun(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
): Promise<{ readonly ok: true; readonly value: RunState } | { readonly ok: false; readonly blocked: StepResult }> {
  const goal = parseGoalDoc(state.run.request);
  if (!goal.ok) return { ok: true, value: state };
  const stored = derivedOf(state);
  if (stored.ok && containedIn(goal.value, stored.value)) return { ok: true, value: state };
  const asked = await derivationOf(options, state, goal.value);
  if (!asked.ok) {
    return {
      ok: false,
      blocked: blocked(
        state.phase,
        asked.error[0]?.code ?? "DERIVATION_PENDING",
        `the goal is not derived: ${describeErrors(asked.error)}`,
        await viewOf(state, options),
      ),
    };
  }
  await runtime.derive({ ticket: asked.value });
  const reread = await readState(runtime);
  if (reread === null) {
    throw new PipelineRefused("STORE_INCONSISTENT", "the store lost the run it just derived for");
  }
  return { ok: true, value: reread };
}

/** The planner's seat: the one the options name, or the real one over the run's boundaries. */
function plannerSeatFor(options: PipelineOptions): Result<PlannerSeat> {
  const supplied = options.planner;
  if (supplied !== undefined) return { ok: true, value: supplied };
  return createPlannerSeat({
    environment: options.environment,
    models: options.models,
    workspace: options.workspace,
    store: options.store,
    restartLimit: options.restartLimit,
  });
}

/** The derivation the step asks the planner for: the approved goal, the projection it declares, and the refusal the last one earned. */
async function derivationOf(
  options: PipelineOptions,
  state: RunState,
  projection: GoalProjection,
): Promise<Result<DerivedTicketDoc>> {
  const seat = plannerSeatFor(options);
  if (!seat.ok) return seat;
  return await seat.value.derive({
    goal: state.run.request,
    projection,
    refusal: state.run.refusal?.reason ?? null,
  });
}

/**
 * What a step owes before it may consult a model: a run whose goal is approved but
 * whose derivation the store does not hold, or no approval on record, is refused
 * with its own code and no attempt is opened, and a step that may proceed is handed
 * the derived ticket it may act on.
 */
type Gate =
  | { readonly ok: true; readonly ticket: DerivedTicketDoc; readonly approval: RunApproval }
  | { readonly ok: false; readonly code: TransitionRejectionCode; readonly reason: string };

function gateOf(state: RunState, noApproval: string): Gate {
  const derived = derivedOf(state);
  if (!derived.ok) {
    const first = derived.error[0];
    return {
      ok: false,
      code: first?.code ?? "DERIVATION_PENDING",
      reason: `no derivation before any model is consulted: ${describeErrors(derived.error)}`,
    };
  }
  if (state.run.approval === null) {
    return { ok: false, code: "HUMAN_APPROVAL_REQUIRED", reason: noApproval };
  }
  return { ok: true, ticket: derived.value, approval: state.run.approval };
}

async function advanceImplementation(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  from: Phase,
  at: string,
): Promise<StepResult> {
  const gate = gateOf(
    state,
    "the run holds no approval on record, so no baseline was measured for this attempt",
  );
  if (!gate.ok) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan("advance", gate.code, gate.reason, state.run.requestSha256),
      at,
    );
  }
  const ticket = gate.ticket;
  const seat = workerSeat(options);
  if (!seat.ok) {
    return blocked(
      state.phase,
      seat.error[0]?.code ?? "MODEL_UNAVAILABLE",
      `the worker cannot run: ${describeErrors(seat.error)}`,
      await viewOf(state, options),
    );
  }
  const attempt = state.runtimeView.attempts.length + 1;
  const readablePaths = uniqueSorted([...ticket.allowedPaths, ...ticket.contextPaths]);
  const writablePaths = [...ticket.allowedPaths];
  const policy: AttemptPolicyDoc = {
    schemaVersion: 1,
    runId: state.run.runId,
    attempt,
    role: "implementer",
    readablePaths,
    writablePaths,
  };
  const worker = await runAttempt(
    seat.value.driver,
    workerSetupOf(options, seat.value),
    await attemptTaskOf(options, state, policy, ticket),
  );
  await runtime.admit({
    runId: state.run.runId,
    request: state.run.request,
    expectedBranch: state.run.expectedBranch,
    baseCommit: state.run.baseCommit,
    attempt,
    role: "implementer",
    readablePaths,
    writablePaths,
    conversation: worker.conversation,
    at,
  });
  return await completeAttempt(options, runtime, state, ticket, from, at, worker);
}

/**
 * The guard one measurement earns, and the artifact the transition it decides is
 * recorded against: the diff it measured when it passed, and the diff it still
 * gathered when it failed, or the ticket when it gathered none.
 *
 * The step that stores an answer and the resume that finds one already stored are
 * measured by the same guards, so both commit the transition from one derivation
 * and a recovery cannot record a guard the interrupted step would not have.
 */
function measurementOf(
  evaluation: ImplementationOutcome,
  fallbackSha256: string,
): { readonly guard: ImplementationGuard; readonly artifactSha256: string } {
  const guard: ImplementationGuard = evaluation.ok
    ? { status: "passed" }
    : {
        status: "failed",
        code: evaluation.error[0]?.code ?? "CHECK_FAILED",
        paths: evaluation.error[0]?.paths ?? [],
      };
  const artifactSha256 = evaluation.ok
    ? evaluation.value.diff.sha256
    : (evaluation.evidence.diff?.sha256 ?? fallbackSha256);
  return { guard, artifactSha256 };
}

/**
 * The disagreement one attempt leaves, or null when the two runs agree or one of
 * them measured no check at all.
 */
function disagreementOf(
  evaluation: ImplementationOutcome,
  seatCheck: SeatCheckRecord | undefined,
): CheckDisagreement | null {
  const guard = evaluation.ok ? evaluation.value.ticketCheck : evaluation.evidence.ticketCheck;
  if (guard === undefined || seatCheck === undefined) return null;
  if (sameOutcome(seatCheck.receipt.outcome, guard.outcome)) return null;
  return { code: "CHECK_DISAGREEMENT", seat: seatCheck.receipt.outcome, guard: guard.outcome };
}

/** Whether two runs of one check reported the same outcome. */
function sameOutcome(left: CheckOutcome, right: CheckOutcome): boolean {
  if (left.kind !== right.kind) return false;
  if (left.kind === "exit" && right.kind === "exit") return left.code === right.code;
  if (left.kind === "spawn_error" && right.kind === "spawn_error") {
    return left.message === right.message;
  }
  return true;
}

/**
 * Record the answer one attempt produced: measure what it left in the workspace,
 * store the answer with that evidence, and decide the transition the answer earns.
 *
 * A fresh attempt and a resumed one both end here, because a resumed attempt is
 * held to the same measurement and moves the run the same way.
 */
async function completeAttempt(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  ticket: Ticket,
  from: Phase,
  at: string,
  answered: AttemptResult,
): Promise<StepResult> {
  const evaluation = await evaluateImplementation({
    ticket,
    git: options.git,
    runner: options.runner,
    recorded: recordedWorkspace(state),
    baseRef: state.run.baseCommit,
    baseline: baselineOf(state),
  });
  await runtime.answer({
    attempt: answered.attempt,
    answer: answered.answer,
    evidence: evidenceText(evaluation),
  });
  const measured = measurementOf(evaluation, state.run.requestSha256);
  const current = await readState(runtime);
  if (current === null) {
    throw new PipelineRefused("STORE_INCONSISTENT", "the store lost the run it just admitted");
  }
  const input = machineInputOf({
    state: current,
    from,
    at,
    guards: {
      baseline: "passed",
      implementation: measured.guard,
      objectiveRecheck: "failed",
    },
    artifactSha256: measured.artifactSha256,
    decision: null,
    review: null,
  });
  const disagreement = disagreementOf(
    evaluation,
    current.runtimeView.seatChecks.find((entry) => entry.attempt === answered.attempt),
  );
  const plan = planOf("advance", input, decideTransition(input));
  return await record(
    options,
    runtime,
    current,
    disagreement === null ? plan : { ...plan, disagreement },
    at,
  );
}

/** What one attempt is handed to its driver: the pair the seat declares, and the workspace. */
function workerSetupOf(options: PipelineOptions, seat: WorkerSeat): WorkerSetup {
  return { model: seat.model, workspace: options.workspace };
}

/**
 * What one attempt is handed: the policy the store admitted, the ticket with the
 * check it approved, and the artifacts of the attempts before it — never a
 * transcript.
 *
 * A fresh attempt and a resumed one are handed the same artifacts, so a resume
 * cannot be given less to work from than the attempt it continues.
 */
async function attemptTaskOf(
  options: PipelineOptions,
  state: RunState,
  policy: AttemptPolicyDoc,
  ticket: Ticket,
): Promise<AttemptTask> {
  return {
    policy,
    ticket,
    previousDiff: await measuredDiff(options, state),
    refusal: state.run.refusal === null ? null : state.run.refusal.reason,
    check: {
      check: ticket.check,
      run: async () => {
        const measured = await runCheck(ticket.check, options.runner);
        if (measured.ok) return measured.value;
        const first = measured.error[0];
        throw new PipelineRefused(
          first?.code ?? "CHECK_FAILED",
          first?.detail ??
            `the ticket's check ${ticket.check.argv.join(" ")} could not be measured`,
        );
      },
      record: async (receipt) => {
        await recordSeatCheck(options.store, { attempt: policy.attempt, receipt });
      },
    },
  };
}

/**
 * The two review seats a round is measured by, or the seat whose boundary the run
 * does not hold: a round nobody can staff is blocked before it writes anything.
 */
type ReviewSeats =
  | { readonly ok: true; readonly reviewer: SeatedReview; readonly qa: SeatedReview }
  | { readonly ok: false; readonly detail: string };

function reviewSeatsFor(options: PipelineOptions): ReviewSeats {
  if (options.reviewer === undefined) {
    return { ok: false, detail: "the reviewer seat is not configured, so no review round runs" };
  }
  if (options.qa === undefined) {
    return { ok: false, detail: "the qa seat is not configured, so no review round runs" };
  }
  return { ok: true, reviewer: options.reviewer, qa: options.qa };
}

/** The diff of the change as the guards measure it, or the code the refusal records. */
type DiffMeasurement =
  | { readonly ok: true; readonly diff: DiffEvidence }
  | { readonly ok: false; readonly code: DomainRejectionCode; readonly detail: string };

async function measureDiffOf(
  options: PipelineOptions,
  state: RunState,
): Promise<DiffMeasurement> {
  const workspace = await evaluateWorkspace({
    git: options.git,
    recorded: recordedWorkspace(state),
    baseRef: state.run.baseCommit,
    baseline: baselineOf(state),
  });
  if (!workspace.ok) {
    return {
      ok: false,
      code: workspace.error[0]?.code ?? "CHECK_FAILED",
      detail: `the diff the review round reviews cannot be established: ${describeErrors(workspace.error)}`,
    };
  }
  const patch = workspace.value.patch;
  return {
    ok: true,
    diff: {
      patch,
      sha256: sha256Hex(patch),
      files: uniqueSorted([...workspace.value.changedFiles, ...workspace.value.untrackedFiles]),
    },
  };
}

/** What the fix attempt left: the run it moved, or the refusal it is recorded with. */
type FixOutcome =
  | { readonly ok: true; readonly state: RunState }
  | { readonly ok: false; readonly result: StepResult };

/**
 * The one fix attempt a blocked review round opens: an implementer attempt over the
 * ticket's scope, handed the round's refusal as its seam, and measured by the same
 * objective guards as the attempt the ticket earned.
 *
 * A red measurement is recorded with the guard's own code and the run stays at the
 * review round: the diff a refused fix left is never re-reviewed in the same call.
 */
async function fixAttempt(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  ticket: Ticket,
  at: string,
): Promise<FixOutcome> {
  const seat = workerSeat(options);
  if (!seat.ok) {
    return {
      ok: false,
      result: blocked(
        state.phase,
        seat.error[0]?.code ?? "MODEL_UNAVAILABLE",
        `the worker cannot run the fix attempt: ${describeErrors(seat.error)}`,
        await viewOf(state, options),
      ),
    };
  }
  const attempt = state.runtimeView.attempts.length + 1;
  const readablePaths = uniqueSorted([...ticket.allowedPaths, ...ticket.contextPaths]);
  const writablePaths = [...ticket.allowedPaths];
  const policy: AttemptPolicyDoc = {
    schemaVersion: 1,
    runId: state.run.runId,
    attempt,
    role: "implementer",
    readablePaths,
    writablePaths,
  };
  const worker = await runAttempt(
    seat.value.driver,
    workerSetupOf(options, seat.value),
    await attemptTaskOf(options, state, policy, ticket),
  );
  await runtime.admit({
    runId: state.run.runId,
    request: state.run.request,
    expectedBranch: state.run.expectedBranch,
    baseCommit: state.run.baseCommit,
    attempt,
    role: "implementer",
    readablePaths,
    writablePaths,
    conversation: worker.conversation,
    at,
  });
  const evaluation = await evaluateImplementation({
    ticket,
    git: options.git,
    runner: options.runner,
    recorded: recordedWorkspace(state),
    baseRef: state.run.baseCommit,
    baseline: baselineOf(state),
  });
  await runtime.answer({
    attempt: worker.attempt,
    answer: worker.answer,
    evidence: evidenceText(evaluation),
  });
  const current = await readState(runtime);
  if (current === null) {
    throw new PipelineRefused("STORE_INCONSISTENT", "the store lost the run it just admitted");
  }
  if (evaluation.ok) return { ok: true, state: current };
  const first = evaluation.error[0];
  return {
    ok: false,
    result: await record(
      options,
      runtime,
      current,
      refusalPlan(
        "advance",
        first?.code ?? "CHECK_FAILED",
        `the fix attempt left a diff the guards refuse: ${first?.detail ?? "the guards named no defect"}`,
        current.run.requestSha256,
        first?.paths ?? [],
      ),
      at,
    ),
  };
}

/** One seat's answer to the round, with the seat it belongs to. */
interface ReviewSeatAnswer {
  readonly seat: ReviewSeat;
  readonly answer: Result<ReviewOutput>;
}

/**
 * The review phase: the round a blocked gate opens a fix attempt from, and the
 * gate both seats measure the change by.
 *
 * The round records one document per seat, and the severity rule over the two is
 * the gate the machine decides with. Both seats are consulted over the same diff,
 * in parallel, and a seat that produced no document refuses the round with its own
 * code: a round with one document is not a review, and none is invented.
 */
async function advanceReview(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  from: Phase,
  at: string,
): Promise<StepResult> {
  const gate = gateOf(
    state,
    "the run holds no approval on record, so no baseline was measured for this review",
  );
  if (!gate.ok) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan("advance", gate.code, gate.reason, state.run.requestSha256),
      at,
    );
  }
  const ticket = gate.ticket;
  const seats = reviewSeatsFor(options);
  if (!seats.ok) {
    return blocked(
      state.phase,
      "MODEL_UNAVAILABLE",
      `${seats.detail}, so the run cannot be reviewed`,
      await viewOf(state, options),
    );
  }
  const spent = executionOf(state).attempts.review;
  const pendingFix = state.run.refusal?.code === "REVIEW_BLOCKED";
  let current = state;
  if (pendingFix && spent < REVIEW_FIX_ATTEMPTS) {
    const fixed = await fixAttempt(options, runtime, state, ticket, at);
    if (!fixed.ok) return fixed.result;
    current = fixed.state;
  }
  const measured = await measureDiffOf(options, current);
  if (!measured.ok) {
    const input = machineInputOf({
      state: current,
      from,
      at,
      guards: {
        baseline: "passed",
        implementation: UNMEASURED_IMPLEMENTATION,
        objectiveRecheck: "failed",
      },
      artifactSha256: current.run.requestSha256,
      decision: null,
      review: null,
    });
    const plan = planOf("advance", input, decideTransition(input));
    return await record(
      options,
      runtime,
      current,
      { ...plan, code: measured.code, reason: `${plan.reason}: ${measured.detail}` },
      at,
    );
  }
  const diff = measured.diff;
  const subject = { ticket, diff: { patch: diff.patch, files: diff.files } };
  const answers = await Promise.all([
    seats.reviewer.review(subject),
    seats.qa.review(subject),
  ]);
  const documents: ReviewOutput[] = [];
  const consulted: readonly ReviewSeatAnswer[] = [
    { seat: "reviewer", answer: answers[0] },
    { seat: "qa", answer: answers[1] },
  ];
  for (const entry of consulted) {
    if (!entry.answer.ok) continue;
    documents.push(entry.answer.value);
    await runtime.recordReview({
      seat: entry.seat,
      diffFiles: diff.files,
      output: entry.answer.value,
    });
  }
  const missing = consulted.find((entry) => !entry.answer.ok);
  if (missing !== undefined && !missing.answer.ok) {
    const first = missing.answer.error[0];
    return await record(
      options,
      runtime,
      current,
      refusalPlan(
        "advance",
        first?.code ?? "SCHEMA_UNSUPPORTED",
        `the ${missing.seat} seat produced no review document: ${first?.detail ?? "the seat named no defect"}`,
        current.run.requestSha256,
      ),
      at,
    );
  }
  const input = machineInputOf({
    state: current,
    from,
    at,
    guards: {
      baseline: "passed",
      implementation: UNMEASURED_IMPLEMENTATION,
      objectiveRecheck: "failed",
    },
    artifactSha256: diff.sha256,
    decision: null,
    review: severityRule(documents),
  });
  const decision = decideTransition(input);
  const plan = planOf("advance", input, decision);
  // A completion the rule closed still closes the lifecycle, and the judgement it
  // closes on is the verdict it recorded; the code it was closed with travels in
  // the refusal the same commit writes.
  if (decision.kind !== "complete") {
    return await record(options, runtime, current, plan, at);
  }
  return await record(
    options,
    runtime,
    current,
    {
      ...plan,
      judgement: { kind: "verdict", verdict: decision.verdict, artifactSha256: diff.sha256 },
    },
    at,
  );
}

/** What the verdict step measures before it may consult a decision seat. */
type VerdictMeasurement =
  | {
      readonly ok: true;
      readonly diff: DiffEvidence;
      /** The receipt of the check that just ran, which the seat is handed. */
      readonly receipt: CheckReceipt;
    }
  | {
      readonly ok: false;
      readonly code: DomainRejectionCode;
      readonly detail: string;
      /** The artifact the refusal is recorded against: the diff, or the ticket when none exists. */
      readonly artifactSha256: string;
    };

/** The newest review document one seat returned, or null when that seat has not answered. */
function newestReviewOf(state: RunState, seat: ReviewSeat): ReviewOutput | null {
  const answered = state.runtimeView.reviews.filter((record) => record.seat === seat);
  return answered.at(-1)?.output ?? null;
}

/** One review document as the dispatch carries it: verbatim, or the fact that it is missing. */
function reviewBlock(document: ReviewOutput | null): string[] {
  if (document === null) return ["no document from this seat", ""];
  return ["```json", JSON.stringify(document, null, 2), "```", ""];
}

/** What one verdict dispatch is built from: the run's evidence, whole and in one place. */
interface VerdictEvidence {
  readonly state: RunState;
  readonly ticket: Ticket;
  readonly baseline: BaselineEvidence;
  readonly recheck: CheckReceipt;
  readonly diff: DiffEvidence;
  readonly workspace: string;
  /** The reason the ordinary seat escalated with, when this is the appeal's dispatch. */
  readonly appeal?: string;
}

/**
 * The text one verdict dispatch carries: the question, the ticket verbatim, the
 * objective receipts, the paths and the patch, the newest review document of each
 * seat, the refusal the run holds, the workspace and the one way to answer.
 *
 * The patch is written out and every document travels verbatim, because a seat
 * handed a summary of the evidence is judging the summary. The dispatch offers no
 * id and no band, so a selection or a count is a document this phase did not ask
 * for.
 */
function decisionPrompt(evidence: VerdictEvidence): string {
  const refusal = evidence.state.run.refusal;
  const lines = [
    "# Verdict",
    "",
    "## Question",
    "",
    "Does the change this run made answer the ticket, with the objective guards green? Answer verified or partial, or escalate when the stronger seat must decide.",
    "",
    "## Ticket",
    "",
    "```json",
    JSON.stringify(evidence.ticket, null, 2),
    "```",
    "",
    "## Objective guard receipts",
    "",
    `- baseline: \`${evidence.baseline.argv.join(" ")}\` -> ${describeOutcome(evidence.baseline.outcome)}`,
    `- recheck: \`${evidence.recheck.argv.join(" ")}\` -> ${describeOutcome(evidence.recheck.outcome)}`,
    "",
    "## Diff paths",
    "",
    ...evidence.diff.files.map((path) => `- ${path}`),
    "",
    "## Patch",
    "",
    "```diff",
    evidence.diff.patch,
    "```",
    "",
    "## Reviewer seat",
    "",
    ...reviewBlock(newestReviewOf(evidence.state, "reviewer")),
    "## QA seat",
    "",
    ...reviewBlock(newestReviewOf(evidence.state, "qa")),
  ];
  if (refusal !== null) {
    lines.push(
      "## The refusal this run holds",
      "",
      "```json",
      JSON.stringify(refusal, null, 2),
      "```",
      "",
    );
  }
  lines.push("## Workspace", "", evidence.workspace, "");
  if (evidence.appeal !== undefined) {
    lines.push("## The appeal", "", `The decision seat escalated this run: ${evidence.appeal}`, "");
  }
  lines.push(
    "## The one way to answer",
    "",
    'Answer with one JSON document as text and nothing else: `{"decision": "verdict", "verdict": "verified" | "partial", "summary": "..."}`, or `{"decision": "escalate", "reason": "..."}` when the stronger seat must decide. No tool answers for you: a document that does not parse closes nothing.',
    "",
  );
  return lines.join("\n");
}

/**
 * Measure the run objectively: the approved ticket's check, and the diff the
 * guards can establish. A seat is consulted over a passed recheck and nothing
 * else, so the measurement answers whether there is anything to consult it about
 * and, when there is not, the code and the prose the refusal records.
 */
async function measureVerdict(
  options: PipelineOptions,
  state: RunState,
  ticket: Ticket,
): Promise<VerdictMeasurement> {
  const recheck = await recheckObjective({ ticket, runner: options.runner });
  const workspace = await evaluateWorkspace({
    git: options.git,
    recorded: recordedWorkspace(state),
    baseRef: state.run.baseCommit,
    baseline: baselineOf(state),
  });
  const diff: DiffEvidence | null = workspace.ok
    ? {
        patch: workspace.value.patch,
        sha256: sha256Hex(workspace.value.patch),
        files: uniqueSorted([
          ...workspace.value.changedFiles,
          ...workspace.value.untrackedFiles,
        ]),
      }
    : null;
  const artifactSha256 = diff?.sha256 ?? state.run.requestSha256;
  if (diff !== null && recheck.ok && recheck.value.status === "passed") {
    return { ok: true, diff, receipt: recheck.value.check };
  }
  const code: DomainRejectionCode =
    diff === null
      ? (workspace.ok ? "CHECK_FAILED" : (workspace.error[0]?.code ?? "CHECK_FAILED"))
      : recheck.ok
        ? "OBJECTIVE_RECHECK_FAILED"
        : (recheck.error[0]?.code ?? "CHECK_FAILED");
  const detail =
    diff === null
      ? `the diff cannot be established: ${workspace.ok ? "unknown defect" : describeErrors(workspace.error)}`
      : recheck.ok
        ? `the objective recheck reported ${recheck.value.status} for \`${recheck.value.check.argv.join(" ")}\`, so no decision seat is consulted`
        : `the objective recheck could not be recorded: ${describeErrors(recheck.error)}`;
  return { ok: false, code, detail, artifactSha256 };
}

async function advanceVerdict(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  from: Phase,
  at: string,
): Promise<StepResult> {
  const gate = gateOf(
    state,
    "the run holds no approval on record, so no baseline was measured for this judgement",
  );
  if (!gate.ok) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan("advance", gate.code, gate.reason, state.run.requestSha256),
      at,
    );
  }
  const ticket = gate.ticket;
  const measured = await measureVerdict(options, state, ticket);
  const artifactSha256 = measured.ok ? measured.diff.sha256 : measured.artifactSha256;
  if (!measured.ok) {
    const input = machineInputOf({
      state,
      from,
      at,
      guards: {
        baseline: "passed",
        implementation: UNMEASURED_IMPLEMENTATION,
        objectiveRecheck: "failed",
      },
      artifactSha256,
      decision: null,
      review: null,
    });
    const plan = planOf("advance", input, decideTransition(input));
    return await record(
      options,
      runtime,
      state,
      {
        ...plan,
        code: measured.code,
        reason: `${plan.reason}: ${measured.detail}`,
      },
      at,
    );
  }
  if (options.decider === undefined) {
    return blocked(
      "verdict",
      "MODEL_UNAVAILABLE",
      `no decision seat is configured for ${DECIDER_SEAT}, so the run cannot complete`,
      await viewOf(state, options),
    );
  }
  const seat = options.decider;
  const prompt = decisionPrompt({
    state,
    ticket,
    baseline: baselineOf(state),
    recheck: measured.receipt,
    diff: measured.diff,
    workspace: options.workspace,
  });
  const first = await consultDecider(runtime, seat, { prompt, scope: {} });
  if (!first.ok) {
    return await refuseDecision(
      options,
      runtime,
      state,
      first.error[0]?.detail ?? "the seat returned no document",
      artifactSha256,
      at,
    );
  }
  let document = first.value;
  if (document.decision === "escalate") {
    const appeal = options.deciderStrong;
    if (appeal === undefined) {
      return blocked(
        "verdict",
        "MODEL_UNAVAILABLE",
        `the decision seat escalated, and no appeal seat is configured for ${DECIDER_STRONG_SEAT}`,
        await viewOf(state, options),
      );
    }
    const appealed = await consultDecider(runtime, appeal, {
      prompt: decisionPrompt({
        state,
        ticket,
        baseline: baselineOf(state),
        recheck: measured.receipt,
        diff: measured.diff,
        workspace: options.workspace,
        appeal: document.reason,
      }),
      scope: {},
    });
    if (!appealed.ok) {
      return await refuseDecision(
        options,
        runtime,
        state,
        appealed.error[0]?.detail ?? "the appeal returned no document",
        artifactSha256,
        at,
      );
    }
    document = appealed.value;
  }
  const input = machineInputOf({
    state,
    from,
    at,
    guards: {
      baseline: "passed",
      implementation: UNMEASURED_IMPLEMENTATION,
      objectiveRecheck: "passed",
    },
    artifactSha256: measured.diff.sha256,
    decision: document,
    review: null,
  });
  const decision = decideTransition(input);
  return await record(options, runtime, state, planOf("advance", input, decision), at);
}

// --- The refactor phase: the round this run closes, and the round that follows ---

/** The band a chain's cycle count must fall in, offered to the decision seat once, in round 1. */
const CYCLE_BAND = { floor: CYCLE_FLOOR, ceiling: CYCLE_CEILING };

/**
 * The decision rows the chain behind this store holds, round 1 first: this run's
 * own rows and those of every store its `previousStore` link walks back through,
 * each read through the read-only projection of the store that keeps it.
 *
 * Null when a store the chain follows holds no run: the count and the verdict of a
 * round are the chain's, and a chain that cannot be walked has neither.
 */
async function chainDecisions(
  options: PipelineOptions,
  state: RunState,
): Promise<DecisionRecord[] | null> {
  const stores: string[] = [];
  let current: string | null = options.store;
  while (current !== null) {
    const run = await runDocOf(current);
    if (run === null) return null;
    stores.push(current);
    current = run.previousStore;
  }
  const rows: DecisionRecord[] = [];
  for (const path of stores.reverse()) {
    const projection = await openProjection(path);
    try {
      rows.push(...(await projection.show()).decisions);
    } finally {
      await projection.close();
    }
  }
  return rows;
}

/** The newest decision document of one shape the rows hold, or null when no seat answered that shape. */
function newestDecision(
  rows: readonly DecisionRecord[],
  shape: DecisionDocument["decision"],
): DecisionDocument | null {
  let found: DecisionDocument | null = null;
  for (const row of rows) {
    if (row.document.decision === shape) found = row.document;
  }
  return found;
}

/** The text the cycle-count dispatch carries: the goal, the round the run holds and the band. */
function cyclesPrompt(state: RunState, found: readonly Candidate[]): string {
  return [
    "# Cycle count",
    "",
    "## Goal",
    "",
    state.run.request,
    "",
    "## Round",
    "",
    `This run walks round ${state.run.round} of chain ${state.run.chainId}.`,
    "",
    "## The candidates detection found",
    "",
    ...found.map((candidate) => `- ${candidate.id} (${candidate.category}, ${candidate.priority})`),
    "",
    "## The band",
    "",
    `Answer with a count between ${CYCLE_BAND.floor} and ${CYCLE_BAND.ceiling}, both bounds included: the count covers the whole chain and is decided once.`,
    "",
    "## The one way to answer",
    "",
    'Answer with one JSON document as text and nothing else: `{"decision": "cycles", "count": <integer>, "summary": "..."}`. It offers no id, so a selection is a document this dispatch did not ask for.',
    "",
  ].join("\n");
}

/** The text the P3 dispatch carries: the rows only the decision seat weighs, and the ids on offer. */
function selectionPrompt(state: RunState, offered: readonly Candidate[]): string {
  return [
    "# Candidate selection",
    "",
    "## Goal",
    "",
    state.run.request,
    "",
    "## The candidates only this seat weighs",
    "",
    ...offered.map((candidate) => `${candidate.block}\n`),
    "## The ids on offer",
    "",
    ...offered.map((candidate) => `- ${candidate.id}`),
    "",
    "## The one way to answer",
    "",
    `Answer with one JSON document as text and nothing else: \`{"decision": "selection", "selected": [<ids>], "summary": "..."}\`, naming only the ${offered.length} id(s) offered above.`,
    "",
  ].join("\n");
}

/** What one step that may open a round answered: the store it created, or the result that ended the step. */
type Opening =
  | { readonly ok: true; readonly store: string }
  | { readonly ok: false; readonly result: StepResult };

/** What the count one chain runs answered: the count, or the result that ended the step. */
type Counted =
  | { readonly ok: true; readonly count: number }
  | { readonly ok: false; readonly result: StepResult };

/**
 * The count the chain runs, decided once.
 *
 * Round 1 asks the decision seat inside the band and records the row with the
 * engine that answered it. Every later round reads round 1's row through the
 * chain and asks nothing: a moving ceiling is not auditable, and a chain that
 * cannot produce the row has no count to run a round on.
 */
async function cycleCountOf(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  rows: readonly DecisionRecord[],
  found: readonly Candidate[],
  at: string,
): Promise<Counted> {
  if (state.run.round > 1) {
    const row = newestDecision(rows, "cycles");
    if (row === null || row.decision !== "cycles") {
      return {
        ok: false,
        result: await record(
          options,
          runtime,
          state,
          refusalPlan(
            "advance",
            "STORE_INCONSISTENT",
            `the chain ${state.run.chainId} holds no cycle count, so round ${state.run.round} runs on none`,
            state.run.requestSha256,
          ),
          at,
        ),
      };
    }
    return { ok: true, count: row.count };
  }
  const seat = options.decider;
  if (seat === undefined) {
    return {
      ok: false,
      result: blocked(
        "refactor",
        "MODEL_UNAVAILABLE",
        `no decision seat is configured for ${DECIDER_SEAT}, so the chain has no cycle count`,
        await viewOf(state, options),
      ),
    };
  }
  const answered = await consultDecider(runtime, seat, {
    prompt: cyclesPrompt(state, found),
    scope: { band: { ...CYCLE_BAND } },
  });
  if (!answered.ok) {
    return {
      ok: false,
      result: await record(
        options,
        runtime,
        state,
        refusalPlan(
          "advance",
          "DECISION_INVALID",
          `the cycle count is no decision document: ${answered.error[0]?.detail ?? "the seat named no defect"}`,
          state.run.requestSha256,
        ),
        at,
      ),
    };
  }
  if (answered.value.decision !== "cycles") {
    return {
      ok: false,
      result: await record(
        options,
        runtime,
        state,
        refusalPlan(
          "advance",
          "DECISION_INVALID",
          `the decision seat answered a ${answered.value.decision} document, and the phase asked for a cycle count`,
          state.run.requestSha256,
        ),
        at,
      ),
    };
  }
  return { ok: true, count: answered.value.count };
}

/** The P3 rows offered to the decision seat, recorded with the engine that answered them. */
async function selectCandidates(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  offered: readonly Candidate[],
  at: string,
): Promise<{ readonly ok: true } | { readonly ok: false; readonly result: StepResult }> {
  const seat = options.decider;
  if (seat === undefined) {
    return {
      ok: false,
      result: blocked(
        "refactor",
        "MODEL_UNAVAILABLE",
        `no decision seat is configured for ${DECIDER_SEAT}, so the ${offered.length} P3 candidate(s) cannot be offered`,
        await viewOf(state, options),
      ),
    };
  }
  const answered = await consultDecider(runtime, seat, {
    prompt: selectionPrompt(state, offered),
    scope: { offeredIds: offered.map((candidate) => candidate.id) },
  });
  if (!answered.ok) {
    return {
      ok: false,
      result: await record(
        options,
        runtime,
        state,
        refusalPlan(
          "advance",
          "DECISION_INVALID",
          `the candidate selection is no decision document: ${answered.error[0]?.detail ?? "the seat named no defect"}`,
          state.run.requestSha256,
        ),
        at,
      ),
    };
  }
  if (answered.value.decision !== "selection") {
    return {
      ok: false,
      result: await record(
        options,
        runtime,
        state,
        refusalPlan(
          "advance",
          "DECISION_INVALID",
          `the decision seat answered a ${answered.value.decision} document, and the phase offered it ${offered.map((candidate) => candidate.id).join(", ")} to select from`,
          state.run.requestSha256,
        ),
        at,
      ),
    };
  }
  return { ok: true };
}

/**
 * The round that follows: a fresh measurement of the goal's check, the sibling
 * store that measurement buys, and the run that walks it.
 *
 * The next round's run carries the chain the closed round belongs to, the link
 * back to it, the same goal bytes and hash, the same branch and base commit, the
 * baseline just measured, the approval the goal was already granted — inherited,
 * because the approval binds the goal bytes and they did not change — and the
 * derivation the goal already earned, so the new round pays no planner call for
 * a ticket the goal already has.
 */
async function openSibling(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  gate: { readonly ticket: DerivedTicketDoc; readonly approval: RunApproval },
  check: TicketCheck,
  at: string,
): Promise<Opening> {
  const next = state.run.round + 1;
  const measured = await runCheck(check, options.runner);
  if (!measured.ok) {
    const first = measured.error[0];
    return {
      ok: false,
      result: await record(
        options,
        runtime,
        state,
        refusalPlan(
          "advance",
          first?.code ?? "CHECK_FAILED",
          `the baseline of round ${next} could not be measured: ${first?.detail ?? "the guard named no defect"}`,
          state.run.requestSha256,
        ),
        at,
      ),
    };
  }
  const outcome = measured.value.outcome;
  if (!(outcome.kind === "exit" && outcome.code === 0)) {
    return {
      ok: false,
      result: await record(
        options,
        runtime,
        state,
        refusalPlan(
          "advance",
          "BASELINE_FAILED",
          `the baseline check \`${measured.value.argv.join(" ")}\` did not pass (${describeOutcome(outcome)}), so round ${next} does not open`,
          state.run.requestSha256,
        ),
        at,
      ),
    };
  }
  const approval = gate.approval;
  const store = nextStorePath(options.store, state.run.round);
  await mkdir(dirname(store), { recursive: true });
  const runId = `${state.run.runId}-round-${next}`;
  const opened = await openRuntime(store, { restartLimit: options.restartLimit });
  try {
    await opened.create({
      runId,
      chainId: state.run.chainId,
      round: next,
      previousRunId: state.run.runId,
      previousStore: options.store,
      request: state.run.request,
      requestSha256: state.run.requestSha256,
      expectedBranch: state.run.expectedBranch,
      baseCommit: state.run.baseCommit,
      baseline: measured.value,
      at,
    });
    await opened.approve({
      runId,
      approver: approval.approver,
      approvedAt: approval.approvedAt,
      goalSha256: approval.goalSha256,
      baseline: measured.value,
    });
    await opened.derive({ ticket: gate.ticket });
  } finally {
    await opened.close();
  }
  return { ok: true, store };
}

/**
 * Close the round: the machine decides the completion over the verdict the chain
 * already holds, and the closure records it. A round whose sibling was created
 * says so, because the round opened as the sibling and this run keeps no record
 * of it: the next run's own document names the round it follows.
 */
async function closeRound(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  from: Phase,
  at: string,
  sealed: string,
  document: DecisionDocument | null,
  sibling: string | null,
): Promise<StepResult> {
  const input = machineInputOf({
    state,
    from,
    at,
    guards: {
      baseline: "passed",
      implementation: UNMEASURED_IMPLEMENTATION,
      objectiveRecheck: "passed",
    },
    artifactSha256: sealed,
    decision: document,
    review: null,
  });
  const decision = decideTransition(input);
  const plan = planOf("advance", input, decision);
  if (decision.kind !== "complete") {
    return await record(options, runtime, state, plan, at);
  }
  const reason =
    sibling === null
      ? plan.reason
      : `${plan.reason}, and round ${state.run.round + 1} opened as the sibling store ${sibling}`;
  return await record(
    options,
    runtime,
    state,
    {
      ...plan,
      reason,
      judgement: { kind: "verdict", verdict: decision.verdict, artifactSha256: sealed },
    },
    at,
  );
}

/**
 * The refactor phase: the detection over the area the goal owns, the round this
 * run closes, and the round that follows it.
 *
 * The block the detect seat answered with is recorded verbatim whether it carried
 * candidates or none. A detection that found nothing closes the run with the
 * verdict the decision seat already returned. A candidate spends the part of the
 * chain's cycle budget this run still holds: with nothing left the run closes here
 * with that verdict and the block stays on record, and while a round remains the
 * P1 and P2 rows reach the plan seat, the P3 ids reach the decision seat, a fresh
 * baseline is measured, and the sibling round's run is created before this one
 * completes.
 */
async function advanceRefactor(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  from: Phase,
  at: string,
): Promise<StepResult> {
  const gate = gateOf(
    state,
    "the run holds no approval on record, so no baseline was measured for this round",
  );
  if (!gate.ok) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan("advance", gate.code, gate.reason, state.run.requestSha256),
      at,
    );
  }
  const goal = parseGoalDoc(state.run.request);
  if (!goal.ok) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "advance",
        "GOAL_INVALID",
        `the goal the run holds names no area to detect in: ${describeErrors(goal.error)}`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  const areaScope = goal.value.areaScope;
  const dispatched = await detectionDispatch({
    areaScope,
    references: REFACTOR_REFERENCES,
    git: options.git,
  });
  if (!dispatched.ok) {
    const first = dispatched.error[0];
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "advance",
        first?.code ?? "WORKSPACE_MISMATCH",
        `the detection cannot be dispatched over the area the goal owns: ${first?.detail ?? "the dispatch named no defect"}`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  const seat = options.refactor;
  if (seat === undefined) {
    return blocked(
      "refactor",
      "MODEL_UNAVAILABLE",
      `no detection seat is configured for ${REFACTOR_SEAT}, so no refactor round can open`,
      await viewOf(state, options),
    );
  }
  const detected = await seat.detect({ prompt: dispatched.value.prompt, areaScope });
  if (!detected.ok) {
    const first = detected.error[0];
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "advance",
        first?.code ?? "SCHEMA_UNSUPPORTED",
        `the detection seat produced no candidate block: ${first?.detail ?? "the seat named no defect"}`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  await runtime.recordCandidates({ text: detected.value.raw });
  const found = detected.value.parsed.candidates;
  const sealed = dispatched.value.selector.sealed;
  const rows = await chainDecisions(options, state);
  if (rows === null) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan(
        "advance",
        "STORE_INCONSISTENT",
        `the chain ${state.run.chainId} follows a store that holds no run, so round ${state.run.round} has no verdict to close with`,
        state.run.requestSha256,
      ),
      at,
    );
  }
  const verdict = newestDecision(rows, "verdict");
  if (found.length === 0) {
    return await closeRound(options, runtime, state, from, at, sealed, verdict, null);
  }
  const counted = await cycleCountOf(options, runtime, state, rows, found, at);
  if (!counted.ok) return counted.result;
  const band = cycleBand(counted.count, counted.count - state.run.round);
  if (band.count === 0) {
    return await closeRound(options, runtime, state, from, at, sealed, verdict, null);
  }
  const partition = partitionCandidates(found);
  if (partition.plan.length > 0) {
    const planned = await seat.plan({
      prompt: planDispatch({
        selector: dispatched.value.selector,
        candidates: partition.plan,
        conventions: gate.ticket.conventions,
      }),
      areaScope,
    });
    if (!planned.ok) {
      const first = planned.error[0];
      return await record(
        options,
        runtime,
        state,
        refusalPlan(
          "advance",
          first?.code ?? "SCHEMA_UNSUPPORTED",
          `the plan seat produced no plan: ${first?.detail ?? "the seat named no defect"}`,
          state.run.requestSha256,
        ),
        at,
      );
    }
    await runtime.recordPlan({ text: planned.value.raw });
    if (planned.value.status === "blocked") {
      return await closeRound(options, runtime, state, from, at, sealed, verdict, null);
    }
  }
  if (partition.decider.length > 0) {
    const chosen = await selectCandidates(options, runtime, state, partition.decider, at);
    if (!chosen.ok) return chosen.result;
  }
  const opening = await openSibling(options, runtime, state, gate, goal.value.check, at);
  if (!opening.ok) return opening.result;
  return await closeRound(options, runtime, state, from, at, sealed, verdict, opening.store);
}

/**
 * One consultation of a decision seat, with the row the document earns.
 *
 * The store is written before the transition the document produces, so an audit
 * reads the decision and then what it caused. A seat that answers with a document
 * the validator refuses leaves no row: a document that does not parse is not a
 * decision, and the refusal is what the step records instead.
 */
async function consultDecider(
  runtime: Runtime,
  seat: DeciderEngine,
  dispatch: DeciderDispatch,
): Promise<Result<DecisionDocument>> {
  const answered = await seat.decide(dispatch);
  if (!answered.ok) return answered;
  await runtime.recordDecision({
    engine: seat.engine,
    scope: dispatch.scope,
    document: answered.value,
  });
  return answered;
}

/** The refusal a seat whose document does not parse earns: the phase stays and the code is on record. */
async function refuseDecision(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  detail: string,
  artifactSha256: string,
  at: string,
): Promise<StepResult> {
  const code: DomainRejectionCode = "DECISION_INVALID";
  return await record(
    options,
    runtime,
    state,
    refusalPlan(
      "advance",
      code,
      `the decision seat's answer is not a decision document: ${detail}`,
      artifactSha256,
    ),
    at,
  );
}

// --- Resume: pick up where a dead process stopped ---

export async function resumeRun(options: PipelineOptions): Promise<StepResult> {
  const at = clockOf(options);
  return await withRuntime(options, async (runtime) => {
  const state = await readState(runtime);
  if (state === null) {
    return blocked("ticket", null, "the store holds no run: init starts one", null);
  }
  const gate = gateOf(
    state,
    "the run holds no approval on record, so the answer the store holds is not measured",
  );
  // The objective recheck a resume of an answered attempt owes, run once and kept
  // for the commit it earns: a run in the implementation phase is measured by the
  // implementation guard, which is that recheck over the workspace the answer left
  // and the scope that workspace carries, and a store in another phase is rechecked
  // by the ticket's own check alone.
  let measured: ImplementationOutcome | null = null;
  const resumed = await runtime.resume({
    at,
    recheck: async () => {
      if (!gate.ok) return "failed";
      if (state.phase !== "implementation") {
        const checked = await recheckObjective({ ticket: gate.ticket, runner: options.runner });
        return checked.ok ? checked.value.status : "failed";
      }
      measured = await evaluateImplementation({
        ticket: gate.ticket,
        git: options.git,
        runner: options.runner,
        recorded: recordedWorkspace(state),
        baseRef: state.run.baseCommit,
        baseline: baselineOf(state),
      });
      return measured.ok ? "passed" : "failed";
    },
  });
  const after = await readState(runtime);
  if (after === null) {
    throw new PipelineRefused("STORE_INCONSISTENT", "the store lost the run it just resumed");
  }
  const view = await viewOf(after, options);
  switch (resumed.kind) {
    case "idle":
      return blocked(after.phase, null, "the run has nothing to resume", view);
    case "continue":
      // The attempt the run was executing is continued where the dead process
      // left it: a run in the phase that attempt works in reopens its
      // conversation and asks the follow-up there. An attempt in flight in any
      // other phase — the fix attempt a blocked review round opens is one — is
      // not continued: the interruption is counted, nothing is asked, and the
      // attempt ends at the restart limit the run was opened with.
      if (after.phase !== "implementation") {
        return {
          kind: "resumed",
          phase: after.phase,
          verdict: null,
          code: null,
          reason: `attempt ${resumed.attempt.attempt} continues after interruption ${resumed.restarts} of ${options.restartLimit}`,
          view,
        };
      }
      return await continueAttempt(options, runtime, after, resumed, at);
    case "rejected":
      return blocked(
        after.phase,
        resumed.code,
        `attempt ${resumed.attempt.attempt} ended with ${resumed.code} after ${resumed.restarts} interruptions, so the run does not advance`,
        view,
      );
    case "recheck":
      // An answered attempt the run still marks as running is the window between
      // the two commits the implementation step makes: the answer was stored and
      // the transition it earned never was. The resume closes that window here,
      // over the workspace the answer left, instead of reporting it and dropping
      // the answer a model was already paid for.
      if (after.phase === "implementation" && after.run.execution === "running") {
        return await applyStoredAnswer(options, runtime, after, gate, resumed.attempt, measured, at);
      }
      // The transition the answer earned is on record already, so a run that is not
      // executing has nothing left to apply and this resume commits nothing.
      if (resumed.status === "passed") {
        return {
          kind: "resumed",
          phase: after.phase,
          verdict: null,
          code: null,
          reason: `attempt ${resumed.attempt.attempt} keeps the answer on record and the objective checks hold, so the resume leaves the run at revision ${after.run.revision}`,
          view,
        };
      }
      return refusal(
        after.phase,
        "OBJECTIVE_RECHECK_FAILED",
        `attempt ${resumed.attempt.attempt} keeps an answer the objective checks no longer hold, so the run stands where it is`,
        view,
      );
    default:
      throw new PipelineRefused("STORE_INCONSISTENT", "the runtime answered a resume with no outcome");
  }
  });
}

/**
 * Continue the attempt a resume found in flight, in the conversation that attempt
 * was admitted in: the worker is asked the follow-up there and the answer is
 * recorded as the attempt's own, so no second conversation is created and the
 * attempt is not started over.
 */
async function continueAttempt(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  resumed: { readonly attempt: AttemptPolicyDoc; readonly conversation: string; readonly restarts: number },
  at: string,
): Promise<StepResult> {
  const gate = gateOf(
    state,
    "the run holds no approval on record, so the interrupted attempt is not measured and not continued",
  );
  if (!gate.ok) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan("resume", gate.code, gate.reason, state.run.requestSha256),
      at,
    );
  }
  const seat = workerSeat(options);
  if (!seat.ok) {
    return blocked(
      state.phase,
      seat.error[0]?.code ?? "MODEL_UNAVAILABLE",
      `the worker cannot continue the interrupted attempt: ${describeErrors(seat.error)}`,
      await viewOf(state, options),
    );
  }
  const reopen = seat.value.driver.reopen;
  if (reopen === undefined) {
    return blocked(
      state.phase,
      "MODEL_UNAVAILABLE",
      `the worker cannot reopen conversation ${resumed.conversation}, so attempt ${resumed.attempt.attempt} is not continued in it and is not started over either`,
      await viewOf(state, options),
    );
  }
  const ticket = gate.ticket;
  const continued = await resumeAttempt(
    reopen,
    workerSetupOf(options, seat.value),
    await attemptTaskOf(options, state, resumed.attempt, ticket),
    resumed.conversation,
  );
  return await completeAttempt(options, runtime, state, ticket, state.phase, at, continued);
}

/**
 * Apply the answer the store already holds: measure the workspace that answer
 * left, and commit the transition that measurement earns, exactly as the step
 * that stored the answer would have committed it.
 *
 * No model is asked anything here, because the answer is on record: the only work
 * the dead process left is the objective recheck and the transition it decides. A
 * passed recheck advances the run; a failed one is recorded with the code the
 * measurement earned and the attempt is released, so the next step opens the
 * attempt after it instead of reusing one that already answered.
 */
async function applyStoredAnswer(
  options: PipelineOptions,
  runtime: Runtime,
  state: RunState,
  gate: Gate,
  answered: AttemptPolicyDoc,
  evaluation: ImplementationOutcome | null,
  at: string,
): Promise<StepResult> {
  if (!gate.ok) {
    return await record(
      options,
      runtime,
      state,
      refusalPlan("resume", gate.code, gate.reason, state.run.requestSha256),
      at,
    );
  }
  if (evaluation === null) {
    throw new PipelineRefused(
      "STORE_INCONSISTENT",
      `attempt ${answered.attempt} holds an answer the resume did not measure`,
    );
  }
  const measured = measurementOf(evaluation, state.run.requestSha256);
  const input = machineInputOf({
    state,
    from: state.phase,
    at,
    guards: {
      baseline: "passed",
      implementation: measured.guard,
      objectiveRecheck: "failed",
    },
    artifactSha256: measured.artifactSha256,
    decision: null,
    review: null,
  });
  return await record(options, runtime, state, planOf("resume", input, decideTransition(input)), at);
}

// --- Show: the run, read only ---

async function exists(path: string): Promise<boolean> {
  try {
    await stat(path);
    return true;
  } catch (error) {
    if ((error as { code?: string }).code === "ENOENT") return false;
    throw error;
  }
}

/**
 * The run as the store holds it, read through the read-only projection: it
 * configures nothing, checkpoints nothing and offers no way to write. The
 * projection exposes the run, its attempt policies, its conversation and its
 * judgement, and no attempt answer, so a step's view names every attempt's own
 * conversation while this one names only the current attempt's.
 */
export async function showRun(options: PipelineOptions): Promise<RunView | null> {
  if (!(await exists(options.store))) {
    return null;
  }
  const projection = await openProjection(options.store);
  try {
    const runtimeView = await projection.show();
    const run = runtimeView.run;
    if (run === null) return null;
    return await viewOf({ runtimeView, run, phase: phaseOf(run), answers: [] }, options);
  } finally {
    await projection.close();
  }
}

/**
 * The chain the store belongs to, as `show` prints it: the run view of every round
 * behind this store, each with the artifacts it was judged and closed on and the
 * reason the record gives for the chain stopping where it did.
 */
export async function showChain(
  options: PipelineOptions,
): Promise<DocumentResult<ChainView | null>> {
  return await chainView(options.store, (store) => showRun({ ...options, store }));
}
