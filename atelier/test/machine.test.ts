import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import {
  REVIEW_FIX_ATTEMPTS,
  decideTransition,
  transitionReceipt,
} from "../src/machine.ts";
import type {
  DetectionGate,
  ExecutionState,
  GuardResults,
  HumanApproval,
  LifecycleStatus,
  PhaseRequest,
  TransitionDecision,
  TransitionInput,
} from "../src/machine.ts";
import type { ContainmentResult, GoalProjection } from "../src/goal.ts";
import type { DecisionDocument, DecisionVerdict } from "../src/decider.ts";
import type { DerivedTicketDoc, Phase, Result, Ticket } from "../src/schema.ts";
import type { SeverityOutcome } from "../src/review.ts";

const ticket: Ticket = {
  id: "T-001",
  title: "Add greeting function",
  objective: "Add a greeting function to the public API.",
  testIntent: "greeting() returns the expected string",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: [],
  check: { argv: ["node", "--test", "test/greeting.test.ts"], cwd: ".", timeoutMs: 60_000 },
};

/** The goal under decision: the area the approval covers and the check it names. */
const goal: GoalProjection = {
  areaScope: ["src/greeting.ts"],
  check: ticket.check,
};

/** The newest derivation the store holds for that goal. */
const derived: DerivedTicketDoc = {
  ...ticket,
  conventions: {
    test_framework: { value: "node --test", evidence: "atelier/package.json:8" },
    test_layout_naming: {
      value: "test/<module>.test.ts",
      evidence: "atelier/test/machine.test.ts:1",
    },
    source_layout_naming: { value: "src/<module>.ts", evidence: "atelier/src/machine.ts:1" },
    full_suite_command: { value: "npm test", evidence: "atelier/package.json:8" },
  },
};

const greenGuards: GuardResults = {
  baseline: "passed",
  implementation: { status: "passed" },
  objectiveRecheck: "passed",
};

const artifactSha256 = "a".repeat(64);

/** Approval bound to the goal the decision concerns. */
const approved: HumanApproval = {
  status: "approved",
  approver: "human",
  approvedAt: "2026-01-01T00:00:00.000Z",
  goalSha256: artifactSha256,
};

const freshExecution = (): ExecutionState => ({
  revision: 0,
  attempts: { ticket: 0, implementation: 0, review: 0, verdict: 0, refactor: 0 },
  inFlight: "none",
});

const attemptsAfter = (phase: Phase, attempt: number): ExecutionState => ({
  revision: 1,
  attempts: {
    ticket: phase === "ticket" ? attempt : 0,
    implementation: phase === "implementation" ? attempt : 0,
    review: phase === "review" ? attempt : 0,
    verdict: phase === "verdict" ? attempt : 0,
    refactor: phase === "refactor" ? attempt : 0,
  },
  inFlight: "none",
});

interface InputOverrides {
  requestId?: string;
  from?: Phase;
  requested?: PhaseRequest;
  phase?: Phase;
  status?: LifecycleStatus;
  execution?: ExecutionState;
  approval?: HumanApproval;
  guards?: GuardResults;
  goal?: Result<GoalProjection>;
  derived?: DerivedTicketDoc | null;
  containment?: ContainmentResult | null;
  decision?: DecisionDocument | null;
  review?: SeverityOutcome | null;
  detection?: DetectionGate | null;
}

function makeInput(overrides: InputOverrides = {}): TransitionInput {
  return {
    request: {
      requestId: overrides.requestId ?? "req-1",
      from: overrides.from ?? "ticket",
      requested: overrides.requested ?? "implementation",
    },
    phase: overrides.phase ?? "ticket",
    status: overrides.status ?? { status: "open" },
    execution: overrides.execution ?? freshExecution(),
    approval: overrides.approval ?? approved,
    guards: overrides.guards ?? greenGuards,
    goal: overrides.goal ?? { ok: true, value: goal },
    derived: overrides.derived === undefined ? derived : overrides.derived,
    containment: overrides.containment === undefined ? { ok: true } : overrides.containment,
    decision: overrides.decision ?? null,
    review: overrides.review ?? null,
    detection: overrides.detection ?? null,
    artifactSha256,
    createdAt: "2026-01-01T00:00:01.000Z",
  };
}

/**
 * The machine must consume the guard evidence: a well-formed input never makes
 * it throw, it answers with a decision.
 */
function decideOrFail(input: TransitionInput): TransitionDecision {
  try {
    return decideTransition(input);
  } catch (error) {
    assert.fail(`the machine must consume the guard evidence instead of throwing: ${String(error)}`);
    throw error;
  }
}

// --- Behaviour 1: an approved ticket with a green baseline advances ---

test("an approved ticket with a green baseline advances ticket to implementation", () => {
  const input = makeInput({
    execution: {
      revision: 4,
      attempts: { ticket: 0, implementation: 0, review: 0, verdict: 0, refactor: 0 },
      inFlight: "none",
    },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "advance");
  if (decision.kind !== "advance") return;
  assert.equal(decision.next, "implementation");

  const receipt = transitionReceipt(input, decision);
  assert.equal(receipt.requestId, "req-1");
  assert.equal(receipt.outcome, "advanced");
  assert.equal(receipt.from, "ticket");
  assert.equal(receipt.requested, "implementation");
  assert.equal(receipt.revision, 5);
  assert.equal(receipt.attemptRef, "none");
  assert.equal(receipt.artifactSha256, artifactSha256);
  assert.equal(receipt.createdAt, "2026-01-01T00:00:01.000Z");
});

// --- The ticket phase is decided over the approved goal (T20) ---

test("a goal-bound approval with the derivation inside the goal and a green baseline advances ticket to implementation", () => {
  const input = makeInput({ requestId: "req-t20" });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "advance");
  if (decision.kind !== "advance") return;
  assert.equal(decision.next, "implementation");

  const receipt = transitionReceipt(input, decision);
  assert.equal(receipt.outcome, "advanced");
  assert.equal(receipt.code, null);
  assert.equal(
    receipt.artifactSha256,
    artifactSha256,
    "the artifact under decision is the goal the approval is bound to",
  );
});

// --- An approved goal with no derivation has nothing to execute (T21) ---

test("an approved goal with no derived ticket is rejected with DERIVATION_PENDING and stays at ticket", () => {
  const input = makeInput({ requestId: "req-t21", derived: null });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "DERIVATION_PENDING");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "ticket");
  assert.equal(decision.receipt.requested, "implementation");
  assert.deepEqual(decision.receipt.paths, [], "the rejection blames no path");
});

// --- A derivation that reaches outside the goal is rejected (T22) ---

test("a derived ticket that reaches outside the goal is rejected with TICKET_OUTSIDE_GOAL and names the paths", () => {
  const input = makeInput({
    requestId: "req-t22",
    containment: {
      ok: false,
      reason: "pathOutsideGoal",
      paths: ["src/other.ts", "docs/notes.md"],
    },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "TICKET_OUTSIDE_GOAL");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "ticket");
  assert.deepEqual(
    decision.receipt.paths,
    ["src/other.ts", "docs/notes.md"],
    "the receipt names the paths the containment blamed",
  );
  assert.match(decision.receipt.reason, /outside the approved goal/);
});

// --- Behaviour 2: an invalid goal stays at ticket and is rejected ---

test("an invalid goal keeps the phase at ticket and returns a rejected receipt carrying the errors", () => {
  const input = makeInput({
    requestId: "req-2",
    goal: {
      ok: false,
      error: [
        { code: "GOAL_INVALID", detail: "areaScope must not be empty" },
        { code: "GOAL_INVALID", detail: "check.argv must not be empty" },
      ],
    },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "GOAL_INVALID");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "ticket");
  assert.match(decision.receipt.reason, /areaScope must not be empty/);
  assert.match(decision.receipt.reason, /check.argv must not be empty/);
});

// --- Behaviour 7: no advance out of ticket without a human approval ---

test("advancing out of ticket without a human approval is rejected", () => {
  const input = makeInput({ requestId: "req-7", approval: { status: "pending" } });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "HUMAN_APPROVAL_REQUIRED");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "ticket");
  assert.equal(decision.receipt.requested, "implementation");
});

// --- Behaviour 3: a green implementation guard advances to review ---

test("a green implementation guard advances implementation to review", () => {
  const input = makeInput({
    requestId: "req-3",
    phase: "implementation",
    from: "implementation",
    requested: "review",
    execution: attemptsAfter("implementation", 1),
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "advance");
  if (decision.kind !== "advance") return;
  assert.equal(decision.next, "review");
  const receipt = transitionReceipt(input, decision);
  assert.equal(receipt.outcome, "advanced");
  assert.equal(receipt.from, "implementation");
  assert.equal(receipt.requested, "review");
  assert.deepEqual(receipt.attemptRef, { phase: "implementation", attempt: 1 });
});

// --- Behaviour 4: a red test keeps the phase at implementation ---

test("a red test leaves the phase at implementation and returns a rejected receipt", () => {
  const input = makeInput({
    requestId: "req-4",
    phase: "implementation",
    from: "implementation",
    requested: "review",
    execution: attemptsAfter("implementation", 1),
    guards: { ...greenGuards, implementation: { status: "failed", code: "CHECK_FAILED", paths: [] } },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "CHECK_FAILED");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "implementation");
  assert.equal(decision.receipt.requested, "review");
  assert.deepEqual(decision.receipt.attemptRef, { phase: "implementation", attempt: 1 });
});

// --- T23: a blocked review gate stays at review, with the seams in the receipt ---

/** The gate a review round that found something blocking hands the machine. */
const blockedGate: SeverityOutcome = {
  opensFixAttempt: true,
  seams: [
    {
      seat: "reviewer",
      finding: {
        severity: "HIGH",
        path: "src/greeting.ts",
        line: 3,
        message: "the greeting ignores an empty name",
      },
    },
    {
      seat: "qa",
      finding: {
        severity: "BLOCK",
        path: "test/greeting.test.ts",
        line: 9,
        message: "no test covers the empty name",
      },
    },
  ],
};

test("a blocked review gate stays at review with REVIEW_BLOCKED, the seam paths in the receipt and every seam named", () => {
  const input = makeInput({
    requestId: "req-t23",
    phase: "review",
    from: "review",
    requested: "verdict",
    execution: attemptsAfter("review", 0),
    review: blockedGate,
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "stay", "a blocked gate opens a fix attempt instead of closing the round");
  if (decision.kind !== "stay") return;
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.code, "REVIEW_BLOCKED");
  assert.equal(decision.receipt.from, "review");
  assert.equal(decision.receipt.requested, "verdict");
  assert.deepEqual(
    decision.receipt.paths,
    ["src/greeting.ts", "test/greeting.test.ts"],
    "the receipt carries the paths the seams point at",
  );
  assert.match(decision.receipt.reason, /reviewer HIGH src\/greeting\.ts:3/);
  assert.match(decision.receipt.reason, /qa BLOCK test\/greeting\.test\.ts:9/);
  assert.match(decision.receipt.reason, /the greeting ignores an empty name/);
  assert.match(decision.receipt.reason, /no test covers the empty name/);
  assert.equal(
    decision.receipt.attemptRef,
    "none",
    "the machine consumes no attempt: the count is the caller's, and none is spent by this decision",
  );
  assert.deepEqual(
    transitionReceipt(input, decision),
    decision.receipt,
    "the receipt a caller persists is the one the stay carries",
  );
});

// --- T23b: a gate nobody measured never reads as clean ---

test("a review round with no measured gate is a stay with REVIEW_BLOCKED, never an advance and never a completion", () => {
  const input = makeInput({
    requestId: "req-t23b",
    phase: "review",
    from: "review",
    requested: "verdict",
    execution: attemptsAfter("review", 1),
    review: null,
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "stay");
  if (decision.kind !== "stay") return;
  assert.equal(decision.receipt.code, "REVIEW_BLOCKED");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.match(decision.receipt.reason, /no measured gate/);
});

// --- T23c: a round still blocked with its budget spent closes the run failed ---

test("a round blocked with the fix attempts spent completes with verdict failed and REVIEW_BLOCKED in the receipt", () => {
  const input = makeInput({
    requestId: "req-t23c",
    phase: "review",
    from: "review",
    requested: "verdict",
    execution: attemptsAfter("review", REVIEW_FIX_ATTEMPTS),
    review: blockedGate,
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "complete");
  if (decision.kind !== "complete") return;
  assert.equal(decision.verdict, "failed");
  assert.equal(decision.code, "REVIEW_BLOCKED");
  const receipt = transitionReceipt(input, decision);
  assert.equal(receipt.outcome, "completed");
  assert.equal(receipt.code, "REVIEW_BLOCKED", "a rule-closed completion carries its code");
  assert.equal(receipt.from, "review");
  assert.match(receipt.reason, /reviewer HIGH src\/greeting\.ts:3/);
  assert.match(receipt.reason, /qa BLOCK test\/greeting\.test\.ts:9/);
});

// --- T24: a gate the rule found nothing blocking in advances to the verdict ---

test("a gate the severity rule found nothing blocking in advances review to verdict", () => {
  const input = makeInput({
    requestId: "req-t24",
    phase: "review",
    from: "review",
    requested: "verdict",
    execution: attemptsAfter("review", 1),
    review: { opensFixAttempt: false },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "advance");
  if (decision.kind !== "advance") return;
  assert.equal(decision.next, "verdict");
  const receipt = transitionReceipt(input, decision);
  assert.equal(receipt.outcome, "advanced");
  assert.equal(receipt.code, null);
});

// --- T25: the decision seat's verdict document completes the lifecycle ---

/** The document the decision seat answers a verdict question with. */
function verdictDocument(verdict: DecisionVerdict): DecisionDocument {
  return { decision: "verdict", verdict, summary: `the seat returned ${verdict}` };
}

const decisionVerdicts: readonly DecisionVerdict[] = ["verified", "partial"];

test("a verdict document advances verdict to refactor, and completing out of verdict is no request the phase accepts", () => {
  for (const verdict of decisionVerdicts) {
    const input = makeInput({
      requestId: `req-5-${verdict}`,
      phase: "verdict",
      from: "verdict",
      requested: "refactor",
      execution: attemptsAfter("verdict", 1),
      decision: verdictDocument(verdict),
    });
    const decision = decideTransition(input);

    assert.equal(
      decision.kind,
      "advance",
      `a verdict document is the advance out of verdict, for ${verdict}`,
    );
    if (decision.kind !== "advance") return;
    assert.equal(decision.next, "refactor", "the only phase the verdict advances to is the refactor");
    const receipt = transitionReceipt(input, decision);
    assert.equal(receipt.outcome, "advanced");
    assert.equal(receipt.code, null, "an advance is decided by no rejection code");
    assert.equal(receipt.from, "verdict");
    assert.equal(receipt.requested, "refactor");
  }

  const closes = makeInput({
    requestId: "req-5-completed",
    phase: "verdict",
    from: "verdict",
    requested: "completed",
    execution: attemptsAfter("verdict", 1),
    decision: verdictDocument("verified"),
  });
  const refused = decideTransition(closes);

  assert.equal(refused.kind, "reject", "the verdict phase no longer closes the lifecycle");
  if (refused.kind !== "reject") return;
  assert.equal(refused.code, "INVALID_TRANSITION");
  assert.equal(refused.receipt.from, "verdict", "the phase does not move");
  assert.match(refused.receipt.reason, /refactor/, "the refusal names the only phase it advances to");
});

test("a verdict phase with no decision document stays at verdict with DECISION_PENDING and closes nothing", () => {
  const input = makeInput({
    requestId: "req-pending",
    phase: "verdict",
    from: "verdict",
    requested: "refactor",
    execution: attemptsAfter("verdict", 1),
    decision: null,
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "stay", "a seat that has not answered closes nothing");
  if (decision.kind !== "stay") return;
  assert.equal(decision.receipt.code, "DECISION_PENDING");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "verdict");
  assert.match(decision.receipt.reason, /has not answered/);
});

test("an escalation document is rejected with ESCALATION_EXHAUSTED and the lifecycle stays open", () => {
  const input = makeInput({
    requestId: "req-escalate",
    phase: "verdict",
    from: "verdict",
    requested: "refactor",
    execution: attemptsAfter("verdict", 1),
    decision: { decision: "escalate", reason: "the diff needs a stronger seat" },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject", "a round the appeal escalated too does not close");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "ESCALATION_EXHAUSTED");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "verdict", "the phase does not move");
  assert.equal(input.status.status, "open", "the lifecycle stays open");
  assert.match(decision.receipt.reason, /does not close/);
});

const foreignDocuments: readonly DecisionDocument[] = [
  { decision: "selection", selected: [], summary: "a selection the verdict phase never asked for" },
  { decision: "cycles", count: 1, summary: "a count the verdict phase never asked for" },
];

test("a document the verdict phase did not ask for is rejected with DECISION_INVALID", () => {
  for (const document of foreignDocuments) {
    const input = makeInput({
      requestId: `req-foreign-${document.decision}`,
      phase: "verdict",
      from: "verdict",
      requested: "refactor",
      execution: attemptsAfter("verdict", 1),
      decision: document,
    });
    const decision = decideTransition(input);

    assert.equal(decision.kind, "reject", `a ${document.decision} document closes nothing`);
    if (decision.kind !== "reject") return;
    assert.equal(decision.code, "DECISION_INVALID");
    assert.equal(decision.receipt.from, "verdict");
    assert.ok(
      decision.receipt.reason.includes(document.decision),
      "the refusal names the shape the phase did not ask for",
    );
  }
});

// --- T27: the refactor phase is decided over the gate the detection measured ---

/** The gate a case hands the refactor phase: closed when detection found nothing. */
const CLOSED_GATE: DetectionGate = { status: "closed" };

/** The gate of a detection that found candidates: open, with the ids it found. */
const openGate = (coincidences: readonly string[]): DetectionGate => ({
  status: "open",
  candidates: [...coincidences],
});

test("T27: a closed gate completes the run with the decision seat's verdict, and an unmeasured or open gate keeps the phase at refactor with ROUND_PENDING", () => {
  for (const verdict of decisionVerdicts) {
    const against = makeInput({
      requestId: `req-t27-closed-${verdict}`,
      phase: "refactor",
      from: "refactor",
      requested: "completed",
      execution: attemptsAfter("refactor", 0),
      detection: CLOSED_GATE,
      decision: verdictDocument(verdict),
    });
    const decision = decideOrFail(against);

    assert.equal(
      decision.kind,
      "complete",
      `a closed gate closes the run with the verdict the seat returned, for ${verdict}`,
    );
    if (decision.kind !== "complete") return;
    assert.equal(decision.verdict, verdict);
    assert.equal(decision.code, null, "a model never closes a run with a code");
    const receipt = transitionReceipt(against, decision);
    assert.equal(receipt.outcome, "completed");
    assert.equal(receipt.from, "refactor");
    assert.equal(receipt.requested, "completed");
    assert.match(receipt.reason, /refactor round/, "the reason names the round that closed");
  }

  const unmeasured = makeInput({
    requestId: "req-t27-unmeasured",
    phase: "refactor",
    from: "refactor",
    requested: "completed",
    execution: attemptsAfter("refactor", 0),
    detection: null,
    decision: verdictDocument("verified"),
  });
  const pending = decideOrFail(unmeasured);

  assert.equal(pending.kind, "stay", "a gate nobody measured closes nothing");
  if (pending.kind !== "stay") return;
  assert.equal(pending.receipt.code, "ROUND_PENDING", "a round about to open is no completion");
  assert.equal(pending.receipt.outcome, "rejected");
  assert.equal(pending.receipt.from, "refactor", "the phase does not move");
  assert.match(pending.receipt.reason, /has not answered/, "the refusal names what is missing");

  const open = makeInput({
    requestId: "req-t27-open",
    phase: "refactor",
    from: "refactor",
    requested: "completed",
    execution: attemptsAfter("refactor", 0),
    detection: openGate(["RF-1", "RF-3"]),
    decision: verdictDocument("verified"),
  });
  const opening = decideOrFail(open);

  assert.equal(opening.kind, "stay", "a gate the detection left open closes nothing");
  if (opening.kind !== "stay") return;
  assert.equal(opening.receipt.code, "ROUND_PENDING", "the round that opens is no completion either");
  assert.equal(opening.receipt.from, "refactor");
  for (const id of ["RF-1", "RF-3"]) {
    assert.ok(
      opening.receipt.reason.includes(id),
      `the refusal names the candidate ${id} the round is about`,
    );
  }
});

test("a document other than a verdict at the refactor phase is rejected with DECISION_INVALID and closes nothing", () => {
  for (const document of foreignDocuments) {
    const input = makeInput({
      requestId: `req-refactor-foreign-${document.decision}`,
      phase: "refactor",
      from: "refactor",
      requested: "completed",
      execution: attemptsAfter("refactor", 0),
      detection: CLOSED_GATE,
      decision: document,
    });
    const decision = decideOrFail(input);

    assert.equal(decision.kind, "reject", `a ${document.decision} document closes nothing`);
    if (decision.kind !== "reject") return;
    assert.equal(decision.code, "DECISION_INVALID");
    assert.equal(decision.receipt.from, "refactor", "the phase does not move");
    assert.ok(
      decision.receipt.reason.includes(document.decision),
      "the refusal names the shape the phase did not ask for",
    );
  }
});

// --- T18b: the refactor phase fails closed on the branches it already has ---

test("T18b-1: a closed gate with no decision document keeps the run at refactor with DECISION_PENDING", () => {
  const input = makeInput({
    requestId: "req-t18b-1",
    phase: "refactor",
    from: "refactor",
    requested: "completed",
    execution: attemptsAfter("refactor", 0),
    detection: CLOSED_GATE,
    decision: null,
  });

  const decision = decideOrFail(input);

  assert.equal(decision.kind, "stay", "a verdict nobody returned closes nothing");
  if (decision.kind !== "stay") return;
  assert.equal(decision.receipt.code, "DECISION_PENDING");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "refactor", "the phase does not move");
  assert.equal(decision.receipt.requested, "completed");
  assert.equal(input.status.status, "open", "the lifecycle stays open");
  assert.match(decision.receipt.reason, /has not answered/);
});

test("T18b-2: an escalate document at the refactor phase is rejected with DECISION_INVALID and completes nothing", () => {
  const escalated: DecisionDocument = {
    decision: "escalate",
    reason: "the change reaches a risk this seat cannot weigh",
  };

  for (const document of [escalated, ...foreignDocuments]) {
    const input = makeInput({
      requestId: `req-t18b-2-${document.decision}`,
      phase: "refactor",
      from: "refactor",
      requested: "completed",
      execution: attemptsAfter("refactor", 0),
      detection: CLOSED_GATE,
      decision: document,
    });

    const decision = decideOrFail(input);

    assert.notEqual(decision.kind, "complete", `a ${document.decision} document closes nothing`);
    assert.equal(decision.kind, "reject", `a ${document.decision} document is rejected`);
    if (decision.kind !== "reject") return;
    assert.equal(decision.code, "DECISION_INVALID");
    assert.equal(decision.receipt.outcome, "rejected");
    assert.equal(decision.receipt.from, "refactor", "the phase does not move");
    assert.equal(decision.receipt.requested, "completed");
    assert.equal(input.status.status, "open", "the lifecycle stays open");
    assert.ok(
      decision.receipt.reason.includes(document.decision),
      `the refusal names the ${document.decision} shape the phase did not ask for`,
    );
  }
});

// --- Behaviour 6: a stale request is an invalid transition ---

test("advancing out of verdict while the phase is ticket is an invalid transition", () => {
  const input = makeInput({ requestId: "req-6", from: "verdict", requested: "completed" });

  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "INVALID_TRANSITION");
  assert.equal(decision.receipt.from, "ticket");
  assert.equal(decision.receipt.requested, "completed");
  assert.match(decision.receipt.reason, /from verdict/);
});

test("a completed lifecycle rejects any further request", () => {
  const input = makeInput({
    requestId: "req-6b",
    status: { status: "completed", verdict: "verified" },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "INVALID_TRANSITION");
  assert.equal(decision.receipt.outcome, "rejected");
});

// --- Behaviour 8: no document overrides a failed objective guard ---

test("a failed objective recheck blocks the verdict even when the seat would say verified", () => {
  const input = makeInput({
    requestId: "req-8",
    phase: "verdict",
    from: "verdict",
    requested: "refactor",
    execution: attemptsAfter("verdict", 1),
    guards: { ...greenGuards, objectiveRecheck: "failed" },
    decision: verdictDocument("verified"),
  });

  const decision = decideTransition(input);

  assert.equal(decision.kind, "stay");
  if (decision.kind !== "stay") return;
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "verdict");
  assert.equal(decision.receipt.requested, "refactor");
  assert.match(decision.receipt.reason, /objective recheck/);
});

// --- Behaviour 9 and 10: replay and request-id conflicts belong to the store ---
//
// The machine keeps no ledger, so a repeated request id is the store's question
// and only the store can answer it atomically: it replays the receipt of an id it
// has answered and refuses the same id carrying another payload. Both guarantees
// are asserted at the store level, where two processes share the answer:
// "a replayed request returns its receipt without writing, and a changed payload
// is refused" (test/runtime.test.ts) holds the replay, the REQUEST_ID_CONFLICT
// refusal and the untouched revision. Nothing the two removed tests asserted is
// left unasserted there.

// --- Defect 1: the ticket border reads the baseline gate ---

test("an approved ticket with a failed baseline is rejected with BASELINE_FAILED and stays at ticket", () => {
  const input = makeInput({
    requestId: "req-defect-1",
    guards: { ...greenGuards, baseline: "failed" },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject", "a red baseline must not let the ticket advance");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "BASELINE_FAILED");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "ticket");
  assert.equal(decision.receipt.requested, "implementation");
});

// --- Defect 2: the human approval is bound to the goal hash ---

test("an approval bound to another goal hash is rejected with HUMAN_APPROVAL_REQUIRED and stays at ticket", () => {
  const mismatched = makeInput({
    requestId: "req-defect-2-mismatch",
    approval: {
      status: "approved",
      approver: "human",
      approvedAt: "2026-01-01T00:00:00.000Z",
      goalSha256: "b".repeat(64),
    },
  });
  const rejected = decideTransition(mismatched);

  assert.equal(rejected.kind, "reject", "an approval for another goal must not advance this ticket");
  if (rejected.kind !== "reject") return;
  assert.equal(rejected.code, "HUMAN_APPROVAL_REQUIRED");
  assert.equal(rejected.receipt.outcome, "rejected");
  assert.equal(rejected.receipt.from, "ticket");

  const matching = makeInput({ requestId: "req-defect-2-match" });
  const advanced = decideTransition(matching);

  assert.equal(advanced.kind, "advance", "an approval bound to the goal under decision must advance");
  if (advanced.kind !== "advance") return;
  assert.equal(advanced.next, "implementation");
});

// --- Defect 3: the receipt carries the code that decided the outcome ---

test("the receipt carries the decision code for a stay, a rejection and an advance", () => {
  const stayInput = makeInput({
    requestId: "req-defect-3-stay",
    phase: "verdict",
    from: "verdict",
    requested: "refactor",
    execution: attemptsAfter("verdict", 1),
    guards: { ...greenGuards, objectiveRecheck: "failed" },
    decision: verdictDocument("verified"),
  });
  const stayReceipt = transitionReceipt(stayInput, decideTransition(stayInput));
  assert.equal(stayReceipt.outcome, "rejected");
  assert.equal(stayReceipt.code, "OBJECTIVE_RECHECK_FAILED");

  const rejectInput = makeInput({
    requestId: "req-defect-3-reject",
    phase: "implementation",
    from: "implementation",
    requested: "review",
    execution: attemptsAfter("implementation", 1),
    guards: { ...greenGuards, implementation: { status: "failed", code: "CHECK_FAILED", paths: [] } },
  });
  const rejectReceipt = transitionReceipt(rejectInput, decideTransition(rejectInput));
  assert.equal(rejectReceipt.outcome, "rejected");
  assert.equal(rejectReceipt.code, "CHECK_FAILED");

  const advanceInput = makeInput({ requestId: "req-defect-3-advance" });
  const advanceReceipt = transitionReceipt(advanceInput, decideTransition(advanceInput));
  assert.equal(advanceReceipt.outcome, "advanced");
  assert.equal(advanceReceipt.code, null);
});

// --- Defect 4: the ordering rule itself rejects an out-of-order advance ---
//
// The request names the phase the current phase would accept, so only the
// ordering rule can reject it: a stale `completed` request is also rejected by
// the ticket rule with the same code, and that rejection hides the rule under
// test.

test("an advance requested from another phase is rejected by the ordering rule and leaves the phase at ticket", () => {
  const input = makeInput({
    requestId: "req-defect-4",
    from: "verdict",
    requested: "implementation",
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject", "an out-of-order request must not advance");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "INVALID_TRANSITION");
  assert.equal(decision.receipt.from, "ticket");
  assert.equal(decision.receipt.requested, "implementation");
});

// --- Guard evidence: the specific guard rejection reaches the receipt the caller persists ---

test("an implementation guard rejected with DIFF_OUTSIDE_PATHS carries that code and the offending paths in the receipt", () => {
  const input = makeInput({
    requestId: "req-guard-evidence",
    phase: "implementation",
    from: "implementation",
    requested: "review",
    execution: attemptsAfter("implementation", 1),
    guards: {
      ...greenGuards,
      implementation: {
        status: "failed",
        code: "DIFF_OUTSIDE_PATHS",
        paths: ["src/other.ts", "src/index.ts"],
      },
    },
  });
  const decision = decideOrFail(input);
  const receipt = transitionReceipt(input, decision);

  assert.equal(receipt.outcome, "rejected");
  assert.equal(receipt.from, "implementation");
  assert.equal(receipt.requested, "review");
  assert.equal(
    receipt.code,
    "DIFF_OUTSIDE_PATHS",
    "the receipt must carry the guard code that decided the rejection",
  );
  assert.deepEqual(
    receipt.paths,
    ["src/other.ts", "src/index.ts"],
    "the receipt must carry the offending paths the guard named",
  );
});

// --- Behaviour 11: no request is accepted while an attempt is in flight ---
//
// The runner owns the attempts and reports the one it is executing. A request
// that arrives during an attempt must not be answered with an advance: the
// phase it would report is the one the attempt in flight is contradicting.

test("a request that arrives while an attempt is in flight is rejected with ATTEMPT_IN_FLIGHT and consumes no attempt", () => {
  const idle = makeInput({ requestId: "req-in-flight-idle", execution: attemptsAfter("ticket", 2) });
  const control = decideTransition(idle);
  assert.equal(control.kind, "advance", "the same request must advance when no attempt is in flight");

  const input = makeInput({
    requestId: "req-in-flight",
    execution: { ...attemptsAfter("ticket", 2), inFlight: { phase: "ticket", attempt: 2 } },
  });
  const decision = decideTransition(input);

  assert.equal(
    decision.kind,
    "reject",
    "a request that arrives while another attempt is running must not be accepted",
  );
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "ATTEMPT_IN_FLIGHT");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "ticket", "the phase must not change");
  assert.equal(decision.receipt.requested, "implementation");
  assert.deepEqual(
    decision.receipt.attemptRef,
    { phase: "ticket", attempt: 2 },
    "the attempt number comes from the caller and is never counted here",
  );

  const receipt = transitionReceipt(input, decision);
  assert.deepEqual(
    receipt,
    decision.receipt,
    "the receipt a caller persists is the one the decision refused with, so no attempt is started here",
  );
  assert.equal(receipt.code, "ATTEMPT_IN_FLIGHT");
});

// --- Behaviour 12: a refused request id is retried, not replayed ---
//
// The retry belongs to the store as much as the replay does. A refusal records a
// transition and leaves the phase where it was, so the retry names a request id
// the store has not answered and its rules run again: "the next attempt is handed
// the artifacts and the refusal, never the previous transcript"
// (test/pipeline.test.ts) drives a refused request and the retry that advances the
// same run, and "a failed recheck never reaches the judge and records
// OBJECTIVE_RECHECK_FAILED" holds the refusal it is retried after. The code the
// refusal carries is asserted above, in the receipt tests.

// --- The machine carries no ledger of its own ---
//
// The store is the only replay record that can be atomic and survive the process,
// and it answers a request id across processes. The machine used to keep a second
// ledger in memory; no caller in this build ever fed it, so the fields, the
// fingerprint and the commit that wrote them are gone. This guard is on the source
// because the surface, not a run, is what changed.

/** The names a source file declares as its public surface. */
function exportedNames(text: string): string[] {
  return [...text.matchAll(/^export (?:type|interface|function|const|class) (\w+)/gm)].map(
    (match) => match[1] ?? "",
  );
}

/** One exported type or interface, from its first line to its closing brace. */
function declarationBody(text: string, name: string): string {
  const start = text.search(new RegExp(`^export (?:type|interface) ${name}\\b`, "m"));
  if (start < 0) return "";
  const end = text.indexOf("\n}", start);
  return end < 0 ? text.slice(start) : text.slice(start, end);
}

/** The ledger the machine carried and this build never fed. */
const REPLAY_LEDGER = ["AppliedRequest", "CommitResult", "commitTransition", "fingerprint"];

test("the machine carries no in-memory replay ledger: no history reaches it and it commits nothing", async () => {
  const text = await readFile(new URL("../src/machine.ts", import.meta.url), "utf8");
  const violations = [
    ...exportedNames(text)
      .filter((name) => REPLAY_LEDGER.includes(name))
      .map((name) => `machine.ts exports ${name}`),
    ...(declarationBody(text, "TransitionInput").includes("history")
      ? ["TransitionInput declares a history field"]
      : []),
  ];

  assert.deepEqual(
    violations,
    [],
    "the machine must decide from the request and the evidence alone: the store is the only replay ledger",
  );
});
