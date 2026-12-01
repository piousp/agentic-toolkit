import type { DomainRejectionCode, ProtocolErrorCode } from "./codes.ts";
import type { DecisionDocument } from "./decider.ts";
import type { ContainmentResult, GoalProjection } from "./goal.ts";
import type { FixSeam, SeverityOutcome } from "./review.ts";
import type {
  DerivedTicketDoc,
  FinalVerdict,
  GuardStatus,
  Phase,
  Result,
  ValidationError,
} from "./schema.ts";

/**
 * The codes a receipt can carry: a domain rejection, which is recorded and keeps
 * the state, or a protocol error, which mutates nothing. Both families live in
 * codes.ts; this alias only composes them for the receipt.
 */
export type TransitionRejectionCode = DomainRejectionCode | ProtocolErrorCode;

/** A request either names the next phase or closes the lifecycle. */
export type PhaseRequest = Phase | "completed";

/**
 * How many fix attempts one review round opens: the severity rule's own ceiling,
 * and the whole of it. A round still blocked after them closes the run failed.
 */
export const REVIEW_FIX_ATTEMPTS = 1;

export interface TransitionRequest {
  requestId: string;
  /** Phase the caller believes the lifecycle is in; a stale value is rejected. */
  from: Phase;
  /** Phase the caller asks to reach. */
  requested: PhaseRequest;
}

export type LifecycleStatus =
  | { status: "open" }
  | { status: "completed"; verdict: FinalVerdict };

export interface ExecutionState {
  /** Revision of the last persisted transition; a new receipt carries revision + 1. */
  revision: number;
  /**
   * Attempts already consumed per phase, counted by the runner and never by this
   * module. An attempt is filed under the phase the run was in when it was
   * admitted, so the fix attempt a blocked review round opens is a review attempt.
   */
  attempts: Readonly<Record<Phase, number>>;
  /**
   * The attempt the runner is executing right now, or "none" when it is idle.
   * The runner starts, ends and counts attempts; this module only reads this
   * field, so a request that arrives during an attempt is refused instead of
   * reported as a phase change the attempt in flight would contradict.
   */
  inFlight: AttemptRef;
}

export type HumanApproval =
  | { status: "pending" }
  /**
   * An approval is bound to the exact goal it was granted for: the hash of the goal
   * bytes the approver saw. Nothing else binds it to the goal under decision.
   */
  | {
      status: "approved";
      approver: string;
      approvedAt: string;
      goalSha256: string;
    };

/**
 * The implementation guard: a status, and the rejection behind a failure. A
 * failed status always names the code and the paths the objective guard
 * reported, so the receipt carries the reason instead of a generic failure.
 */
export type ImplementationGuard =
  | { status: "passed" }
  | { status: "failed"; code: DomainRejectionCode; paths: readonly string[] };

/** Objective guard results, measured outside the model. */
export interface GuardResults {
  baseline: GuardStatus;
  implementation: ImplementationGuard;
  objectiveRecheck: GuardStatus;
}

export type ReceiptOutcome = "advanced" | "rejected" | "completed";

export type AttemptRef = { phase: Phase; attempt: number } | "none";

export interface TransitionReceipt {
  requestId: string;
  revision: number;
  from: Phase;
  requested: PhaseRequest;
  outcome: ReceiptOutcome;
  /**
   * The code that decided the transition, so an audit reconstructs the reason
   * without reading the prose. Required: null where no rejection code exists — an
   * advance, and a completion the decision seat's verdict closed.
   */
  code: TransitionRejectionCode | null;
  reason: string;
  /** The paths the rejection blamed; empty when the rejection named none. */
  paths: readonly string[];
  attemptRef: AttemptRef;
  artifactSha256: string;
  createdAt: string;
}

export type TransitionDecision =
  | { kind: "advance"; next: Phase }
  /**
   * Completion, with the code that closed the run when a rule closed it: a review
   * round that stayed blocked with its fix attempts spent completes `failed` and
   * carries REVIEW_BLOCKED, and a verdict the decision seat returned carries no code.
   */
  | {
      kind: "complete";
      verdict: FinalVerdict;
      code: TransitionRejectionCode | null;
      reason: string;
    }
  | { kind: "stay"; receipt: TransitionReceipt }
  | { kind: "reject"; code: TransitionRejectionCode; receipt: TransitionReceipt };

/**
 * The gate detection measured over the area the goal owns: closed when it found no
 * candidate above the threshold, open with the ids it found, and null while no
 * detection answered. A gate nobody measured never reads as closed.
 */
export type DetectionGate =
  | { status: "closed" }
  | { status: "open"; candidates: readonly string[] };

export interface TransitionInput {
  request: TransitionRequest;
  /** Phase the lifecycle is in right now, as persisted. */
  phase: Phase;
  status: LifecycleStatus;
  execution: ExecutionState;
  approval: HumanApproval;
  guards: GuardResults;
  /** The approved goal under decision, or the parser errors that rejected it. */
  goal: Result<GoalProjection>;
  /** The newest derivation the store holds, or null while none was frozen. */
  derived: DerivedTicketDoc | null;
  /** The derivation's containment verdict against the goal; null while unmeasured. */
  containment: ContainmentResult | null;
  /** The decision seat's document once it has answered; null while it has not. */
  decision: DecisionDocument | null;
  /**
   * The gate the review round measured through the severity rule, or null while
   * no round measured one: a gate nobody measured never reads as clean.
   */
  review: SeverityOutcome | null;
  /**
   * The gate the detection measured over the area the goal owns, or null while no
   * detection answered: a round about to open is no completion.
   */
  detection: DetectionGate | null;
  /** Identity of the artifact the request concerns, such as the sha256 of the goal bytes. */
  artifactSha256: string;
  /** Clock value supplied by the caller: this module never reads a clock. */
  createdAt: string;
}

function assertNever(value: never): never {
  throw new Error(`unhandled member of a closed vocabulary: ${JSON.stringify(value)}`);
}

function attemptRefFor(input: TransitionInput): AttemptRef {
  const attempt = input.execution.attempts[input.phase];
  return attempt > 0 ? { phase: input.phase, attempt } : "none";
}

function makeReceipt(
  input: TransitionInput,
  outcome: ReceiptOutcome,
  code: TransitionRejectionCode | null,
  reason: string,
  paths: readonly string[] = [],
): TransitionReceipt {
  return {
    requestId: input.request.requestId,
    revision: input.execution.revision + 1,
    from: input.phase,
    requested: input.request.requested,
    outcome,
    code,
    reason,
    paths,
    attemptRef: attemptRefFor(input),
    artifactSha256: input.artifactSha256,
    createdAt: input.createdAt,
  };
}

function reject(
  input: TransitionInput,
  code: TransitionRejectionCode,
  reason: string,
  paths: readonly string[] = [],
): TransitionDecision {
  return {
    kind: "reject",
    code,
    receipt: makeReceipt(input, "rejected", code, reason, paths),
  };
}

function stay(
  input: TransitionInput,
  code: TransitionRejectionCode,
  reason: string,
  paths: readonly string[] = [],
): TransitionDecision {
  return { kind: "stay", receipt: makeReceipt(input, "rejected", code, reason, paths) };
}

function describeErrors(errors: readonly ValidationError[]): string {
  return errors.map((error) => `${error.code}: ${error.detail}`).join("; ");
}

/** The paths a rejection blamed, rendered for the receipt reason. */
function describePaths(paths: readonly string[]): string {
  return paths.length === 0 ? "" : ` on ${paths.join(", ")}`;
}

function decideTicket(input: TransitionInput): TransitionDecision {
  if (input.request.requested !== "implementation") {
    return reject(
      input,
      "INVALID_TRANSITION",
      `phase ticket can only advance to implementation, not to ${input.request.requested}`,
    );
  }
  const baseline = input.guards.baseline;
  switch (baseline) {
    case "passed":
      break;
    case "failed":
      return reject(
        input,
        "BASELINE_FAILED",
        "the baseline check is red, so no ticket advances until the baseline is green",
      );
    default:
      return assertNever(baseline);
  }
  const approval = input.approval;
  switch (approval.status) {
    case "approved":
      break;
    case "pending":
      return reject(
        input,
        "HUMAN_APPROVAL_REQUIRED",
        "advancing out of ticket requires a human approval",
      );
    default:
      return assertNever(approval);
  }
  if (approval.goalSha256 !== input.artifactSha256) {
    return reject(
      input,
      "HUMAN_APPROVAL_REQUIRED",
      `the human approval is bound to artifact ${approval.goalSha256}, not to the artifact under decision ${input.artifactSha256}`,
    );
  }
  const goal = input.goal;
  if (!goal.ok) {
    return rejectInvalidGoal(input, goal.error);
  }
  const derived = input.derived;
  if (derived === null) {
    return reject(
      input,
      "DERIVATION_PENDING",
      "the approved goal has no derived ticket, so there is nothing to execute",
    );
  }
  const containment = input.containment;
  if (containment === null) {
    return reject(
      input,
      "DERIVATION_PENDING",
      "the derived ticket was never measured against the approved goal",
    );
  }
  if (!containment.ok) {
    switch (containment.reason) {
      case "pathOutsideGoal":
        return reject(
          input,
          "TICKET_OUTSIDE_GOAL",
          `the derived ticket reaches outside the approved goal${describePaths(containment.paths)}`,
          containment.paths,
        );
      case "checkMismatch":
        return reject(
          input,
          "TICKET_OUTSIDE_GOAL",
          "the derived ticket runs a check other than the one the approved goal names",
        );
      default:
        return assertNever(containment);
    }
  }
  return { kind: "advance", next: "implementation" };
}

/** Errors from the goal parser travel into the receipt reason, verbatim. */
function rejectInvalidGoal(
  input: TransitionInput,
  errors: readonly ValidationError[],
): TransitionDecision {
  const first = errors[0];
  const code = first === undefined ? "GOAL_INVALID" : first.code;
  return reject(input, code, `goal rejected: ${describeErrors(errors)}`);
}

function decideImplementation(input: TransitionInput): TransitionDecision {
  if (input.request.requested !== "review") {
    return reject(
      input,
      "INVALID_TRANSITION",
      `phase implementation can only advance to review, not to ${input.request.requested}`,
    );
  }
  const guard = input.guards.implementation;
  switch (guard.status) {
    case "passed":
      return { kind: "advance", next: "review" };
    case "failed":
      return reject(
        input,
        guard.code,
        `the implementation guard is red: ${guard.code}${describePaths(guard.paths)}`,
        guard.paths,
      );
    default:
      return assertNever(guard);
  }
}

/** One blocking seam, rendered as the receipt reason names it. */
function describeSeam(seam: FixSeam): string {
  const finding = seam.finding;
  return `${seam.seat} ${finding.severity} ${finding.path}:${finding.line} ${finding.message}`;
}

/** Every blocking seam of one round, so none is dropped from the reason. */
function describeSeams(seams: readonly FixSeam[]): string {
  return seams.map(describeSeam).join("; ");
}

/**
 * The review phase: the severity rule's gate, and the fix attempt it opens.
 *
 * A finding that blocks does not close the round: it opens a fix attempt and the
 * diff comes back to both seats. The round closes `failed` with REVIEW_BLOCKED
 * only once the fix attempts are spent, and a gate nobody measured reads as
 * blocked rather than as clean.
 */
function decideReview(input: TransitionInput): TransitionDecision {
  if (input.request.requested !== "verdict") {
    return reject(
      input,
      "INVALID_TRANSITION",
      `phase review can only advance to verdict, not to ${input.request.requested}`,
    );
  }
  const review = input.review;
  if (review === null) {
    return stay(
      input,
      "REVIEW_BLOCKED",
      "no measured gate; a gate nobody measured never reads as clean",
    );
  }
  if (!review.opensFixAttempt) {
    return { kind: "advance", next: "verdict" };
  }
  const spent = input.execution.attempts.review;
  if (spent >= REVIEW_FIX_ATTEMPTS) {
    return {
      kind: "complete",
      verdict: "failed",
      code: "REVIEW_BLOCKED",
      reason: `the review round is still blocked by ${describeSeams(review.seams)} with ${spent} of ${REVIEW_FIX_ATTEMPTS} fix attempts spent`,
    };
  }
  return stay(
    input,
    "REVIEW_BLOCKED",
    `the review round found ${describeSeams(review.seams)}, so a fix attempt opens with them as its seam`,
    review.seams.map((seam) => seam.finding.path),
  );
}

function decideVerdict(input: TransitionInput): TransitionDecision {
  if (input.request.requested !== "refactor") {
    return reject(
      input,
      "INVALID_TRANSITION",
      `phase verdict can only advance to refactor, not move to ${input.request.requested}`,
    );
  }
  const recheck = input.guards.objectiveRecheck;
  switch (recheck) {
    case "failed":
      return stay(
        input,
        "OBJECTIVE_RECHECK_FAILED",
        "objective recheck failed, so no seat is consulted and the phase stays at verdict",
      );
    case "passed":
      break;
    default:
      return assertNever(recheck);
  }
  const document = input.decision;
  if (document === null) {
    return stay(
      input,
      "DECISION_PENDING",
      "the decision seat has not answered",
    );
  }
  switch (document.decision) {
    case "verdict":
      return { kind: "advance", next: "refactor" };
    case "escalate":
      return reject(
        input,
        "ESCALATION_EXHAUSTED",
        "the seat escalated and the appeal escalated too, so the round does not close",
      );
    case "selection":
    case "cycles":
      return reject(
        input,
        "DECISION_INVALID",
        `the decision seat answered a ${document.decision} document, and the verdict phase asked for a verdict or an escalation`,
      );
    default:
      return assertNever(document);
  }
}

/**
 * The refactor phase: the gate detection measured, and the round it opens.
 *
 * The phase closes the lifecycle with the decision seat's verdict, and only when
 * the detection found nothing to refactor: a candidate the detection found is a
 * round the chain step owns, so the phase stays and the refusal names the ids.
 * The verdict is the decision seat's own document, the one that advanced the run
 * out of the verdict phase, so no second judgement is invented here.
 */
function decideRefactor(input: TransitionInput): TransitionDecision {
  if (input.request.requested !== "completed") {
    return reject(
      input,
      "INVALID_TRANSITION",
      `phase refactor can only complete the lifecycle, not move to ${input.request.requested}`,
    );
  }
  const detection = input.detection;
  if (detection === null) {
    return stay(input, "ROUND_PENDING", "the detection has not answered");
  }
  switch (detection.status) {
    case "closed":
      break;
    case "open":
      return stay(
        input,
        "ROUND_PENDING",
        `the refactor round is about to open with ${detection.candidates.join(", ")}, and the round belongs to the chain step`,
      );
    default:
      return assertNever(detection);
  }
  const document = input.decision;
  if (document === null) {
    return stay(input, "DECISION_PENDING", "the decision seat has not answered");
  }
  switch (document.decision) {
    case "verdict":
      return {
        kind: "complete",
        verdict: document.verdict,
        code: null,
        reason: `the decision seat returned ${document.verdict}, and the refactor round closed with no candidate to open`,
      };
    case "escalate":
    case "selection":
    case "cycles":
      return reject(
        input,
        "DECISION_INVALID",
        `the decision seat answered a ${document.decision} document, and the refactor phase asked for the verdict that closes the round`,
      );
    default:
      return assertNever(document);
  }
}

/**
 * The runner reports the attempt it is executing. While one is in flight no
 * request is answered with an advance, and no attempt is created, because the
 * counter belongs to the caller. Null means the machine is idle.
 */
function inFlightDecision(input: TransitionInput): TransitionDecision | null {
  const inFlight = input.execution.inFlight;
  if (inFlight === "none") return null;
  return reject(
    input,
    "ATTEMPT_IN_FLIGHT",
    `attempt ${inFlight.attempt} of phase ${inFlight.phase} is still in flight, so this request changes nothing`,
  );
}

/**
 * A closed lifecycle, or a request that names another phase, cannot proceed.
 * Null means the request is current.
 */
function staleRequestDecision(input: TransitionInput): TransitionDecision | null {
  const status = input.status;
  switch (status.status) {
    case "completed":
      return reject(
        input,
        "INVALID_TRANSITION",
        `the lifecycle is already completed with verdict ${status.verdict}`,
      );
    case "open":
      break;
    default:
      return assertNever(status);
  }
  if (input.request.from !== input.phase) {
    return reject(
      input,
      "INVALID_TRANSITION",
      `request from ${input.request.from} does not match the current phase ${input.phase}`,
    );
  }
  return null;
}

/**
 * Decide what a command does to the lifecycle. Pure: it reads the input only,
 * performs no I/O and consults no model.
 */
export function decideTransition(input: TransitionInput): TransitionDecision {
  const inFlight = inFlightDecision(input);
  if (inFlight !== null) return inFlight;
  const stale = staleRequestDecision(input);
  if (stale !== null) return stale;
  switch (input.phase) {
    case "ticket":
      return decideTicket(input);
    case "implementation":
      return decideImplementation(input);
    case "review":
      return decideReview(input);
    case "verdict":
      return decideVerdict(input);
    case "refactor":
      return decideRefactor(input);
    default:
      return assertNever(input.phase);
  }
}

/** The receipt to persist for any decision, including the ones that carry none. */
export function transitionReceipt(
  input: TransitionInput,
  decision: TransitionDecision,
): TransitionReceipt {
  switch (decision.kind) {
    case "advance":
      return makeReceipt(
        input,
        "advanced",
        null,
        `advanced from ${input.phase} to ${decision.next}`,
      );
    case "complete":
      return makeReceipt(input, "completed", decision.code, decision.reason);
    case "stay":
      return decision.receipt;
    case "reject":
      return decision.receipt;
    default:
      return assertNever(decision);
  }
}

