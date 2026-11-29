import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import {
  decideTransition,
  judgeRequest,
  transitionReceipt,
} from "../src/machine.ts";
import type {
  ExecutionState,
  GuardResults,
  HumanApproval,
  LifecycleStatus,
  PhaseRequest,
  TransitionDecision,
  TransitionInput,
} from "../src/machine.ts";
import type { FinalVerdict, Phase, Result, Ticket } from "../src/schema.ts";

const ticket: Ticket = {
  id: "T-001",
  title: "Add greeting function",
  objective: "Add a greeting function to the public API.",
  testIntent: "greeting() returns the expected string",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: [],
  check: { argv: ["node", "--test", "test/greeting.test.ts"], cwd: ".", timeoutMs: 60_000 },
};

const greenGuards: GuardResults = {
  baseline: "passed",
  implementation: { status: "passed" },
  objectiveRecheck: "passed",
};

const artifactSha256 = "a".repeat(64);

/** Approval bound to the artifact the decision concerns. */
const approved: HumanApproval = {
  status: "approved",
  approver: "human",
  approvedAt: "2026-01-01T00:00:00.000Z",
  ticketSha256: artifactSha256,
};

const freshExecution = (): ExecutionState => ({
  revision: 0,
  attempts: { ticket: 0, implementation: 0, verdict: 0 },
  inFlight: "none",
});

const attemptsAfter = (phase: Phase, attempt: number): ExecutionState => ({
  revision: 1,
  attempts: {
    ticket: phase === "ticket" ? attempt : 0,
    implementation: phase === "implementation" ? attempt : 0,
    verdict: phase === "verdict" ? attempt : 0,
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
  ticket?: Result<Ticket>;
  verdict?: FinalVerdict | null;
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
    ticket: overrides.ticket ?? { ok: true, value: ticket },
    verdict: overrides.verdict ?? null,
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
      attempts: { ticket: 0, implementation: 0, verdict: 0 },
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

// --- Behaviour 2: an invalid ticket stays at ticket and is rejected ---

test("an invalid ticket keeps the phase at ticket and returns a rejected receipt carrying the errors", () => {
  const input = makeInput({
    requestId: "req-2",
    ticket: {
      ok: false,
      error: [
        { code: "TICKET_INVALID", detail: "id must be a non-empty string" },
        { code: "TICKET_INVALID", detail: "allowedPaths must not be empty" },
      ],
    },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "TICKET_INVALID");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "ticket");
  assert.match(decision.receipt.reason, /id must be a non-empty string/);
  assert.match(decision.receipt.reason, /allowedPaths must not be empty/);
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

// --- Behaviour 3: a green implementation guard advances to verdict ---

test("a green implementation guard advances implementation to verdict", () => {
  const input = makeInput({
    requestId: "req-3",
    phase: "implementation",
    from: "implementation",
    requested: "verdict",
    execution: attemptsAfter("implementation", 1),
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "advance");
  if (decision.kind !== "advance") return;
  assert.equal(decision.next, "verdict");
  const receipt = transitionReceipt(input, decision);
  assert.equal(receipt.outcome, "advanced");
  assert.equal(receipt.from, "implementation");
  assert.equal(receipt.requested, "verdict");
  assert.deepEqual(receipt.attemptRef, { phase: "implementation", attempt: 1 });
});

// --- Behaviour 4: a red test keeps the phase at implementation ---

test("a red test leaves the phase at implementation and returns a rejected receipt", () => {
  const input = makeInput({
    requestId: "req-4",
    phase: "implementation",
    from: "implementation",
    requested: "verdict",
    execution: attemptsAfter("implementation", 1),
    guards: { ...greenGuards, implementation: { status: "failed", code: "CHECK_FAILED", paths: [] } },
  });
  const decision = decideTransition(input);

  assert.equal(decision.kind, "reject");
  if (decision.kind !== "reject") return;
  assert.equal(decision.code, "CHECK_FAILED");
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "implementation");
  assert.equal(decision.receipt.requested, "verdict");
  assert.deepEqual(decision.receipt.attemptRef, { phase: "implementation", attempt: 1 });
});

// --- Behaviour 5: every valid final verdict completes the lifecycle ---

const finalVerdicts: readonly FinalVerdict[] = ["verified", "partial", "failed"];

test("each valid final verdict completes the lifecycle with that verdict", () => {
  for (const verdict of finalVerdicts) {
    const input = makeInput({
      requestId: `req-5-${verdict}`,
      phase: "verdict",
      from: "verdict",
      requested: "completed",
      execution: attemptsAfter("verdict", 1),
      verdict,
    });
    const decision = decideTransition(input);

    assert.equal(decision.kind, "complete", `expected completion for ${verdict}`);
    if (decision.kind !== "complete") return;
    assert.equal(decision.verdict, verdict);
    const receipt = transitionReceipt(input, decision);
    assert.equal(receipt.outcome, "completed");
    assert.equal(receipt.from, "verdict");
    assert.equal(receipt.requested, "completed");
  }
});

// --- Behaviour 6: a stale request is an invalid transition and consults no judge ---

test("advancing out of verdict while the phase is ticket is an invalid transition and consults no judge", () => {
  const input = makeInput({ requestId: "req-6", from: "verdict", requested: "completed" });

  assert.equal(judgeRequest(input), null, "the judge must not be consulted for a stale request");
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

// --- Behaviour 8: the judge never overrides a failed objective guard ---

test("a failed objective recheck blocks the verdict even when the judge would say verified", () => {
  const input = makeInput({
    requestId: "req-8",
    phase: "verdict",
    from: "verdict",
    requested: "completed",
    execution: attemptsAfter("verdict", 1),
    guards: { ...greenGuards, objectiveRecheck: "failed" },
    verdict: "verified",
  });

  assert.equal(judgeRequest(input), null, "the judge must stay unconsulted when the objective guard failed");
  const decision = decideTransition(input);

  assert.equal(decision.kind, "stay");
  if (decision.kind !== "stay") return;
  assert.equal(decision.receipt.outcome, "rejected");
  assert.equal(decision.receipt.from, "verdict");
  assert.equal(decision.receipt.requested, "completed");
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

// --- Defect 2: the human approval is bound to the artifact hash ---

test("an approval bound to another artifact hash is rejected with HUMAN_APPROVAL_REQUIRED and stays at ticket", () => {
  const mismatched = makeInput({
    requestId: "req-defect-2-mismatch",
    approval: {
      status: "approved",
      approver: "human",
      approvedAt: "2026-01-01T00:00:00.000Z",
      ticketSha256: "b".repeat(64),
    },
  });
  const rejected = decideTransition(mismatched);

  assert.equal(rejected.kind, "reject", "an approval for another artifact must not advance this ticket");
  if (rejected.kind !== "reject") return;
  assert.equal(rejected.code, "HUMAN_APPROVAL_REQUIRED");
  assert.equal(rejected.receipt.outcome, "rejected");
  assert.equal(rejected.receipt.from, "ticket");

  const matching = makeInput({ requestId: "req-defect-2-match" });
  const advanced = decideTransition(matching);

  assert.equal(advanced.kind, "advance", "an approval carrying the artifact hash must advance");
  if (advanced.kind !== "advance") return;
  assert.equal(advanced.next, "implementation");
});

// --- Defect 3: the receipt carries the code that decided the outcome ---

test("the receipt carries the decision code for a stay, a rejection and an advance", () => {
  const stayInput = makeInput({
    requestId: "req-defect-3-stay",
    phase: "verdict",
    from: "verdict",
    requested: "completed",
    execution: attemptsAfter("verdict", 1),
    guards: { ...greenGuards, objectiveRecheck: "failed" },
    verdict: "verified",
  });
  const stayReceipt = transitionReceipt(stayInput, decideTransition(stayInput));
  assert.equal(stayReceipt.outcome, "rejected");
  assert.equal(stayReceipt.code, "OBJECTIVE_RECHECK_FAILED");

  const rejectInput = makeInput({
    requestId: "req-defect-3-reject",
    phase: "implementation",
    from: "implementation",
    requested: "verdict",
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
    requested: "verdict",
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
  assert.equal(receipt.requested, "verdict");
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
