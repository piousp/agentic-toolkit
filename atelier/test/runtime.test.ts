import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { access, mkdtemp, readFile, realpath, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import {
  createModels,
  fauxAssistantMessage,
  fauxProvider,
  fauxText,
} from "@earendil-works/pi-ai";
import type { Models } from "@earendil-works/pi-ai";
import type { AgentChange, ConversationId } from "@earendil-works/pi-durable";
import { openNodeSqliteDatabase } from "@earendil-works/pi-durable/storage/sqlite/node";

import {
  WORKER_MODEL_VARIABLE,
  WORKER_PROVIDER_VARIABLE,
  createWorkerTools,
} from "../src/agents.ts";
import type { AttemptDriver } from "../src/agents.ts";
import { createHarnessDriver, openAttemptStore } from "../src/harness.ts";
import {
  DocumentRefused,
  ProtocolRefused,
  UnverifiedDurability,
  openProjection,
  openRuntime,
  recordSeatCheck,
} from "../src/runtime.ts";
import type {
  AttemptAnswer,
  AttemptRequest,
  CommitRequest,
  DerivedTicketRecord,
  ResumeOutcome,
  RunCreation,
  RuntimeView,
} from "../src/runtime.ts";
import { parseAttemptPolicy, parseRunDoc } from "../src/schema.ts";
import type { DerivedTicketDoc, DocumentResult, RunCheckReceipt } from "../src/schema.ts";
import type { DecisionDocument, DecisionScope } from "../src/decider.ts";
import type { ReviewOutput } from "../src/review.ts";

const sha256 = (text: string): string =>
  createHash("sha256").update(text, "utf8").digest("hex");

const REQUEST = "Add a greeting function to the public API.";
const AT = "2026-01-01T00:00:00.000Z";

/** A store file in a throwaway directory, removed with the test. */
async function throwawayStore(context: TestContext): Promise<string> {
  const directory = await mkdtemp(join(tmpdir(), "atelier-runtime-"));
  context.after(async () => {
    await rm(directory, { recursive: true, force: true });
  });
  return join(directory, "store.sqlite");
}

const storeSha256 = async (path: string): Promise<string> =>
  createHash("sha256").update(await readFile(path)).digest("hex");

const json = (value: unknown): string => JSON.stringify(value);

const omit = (record: Record<string, unknown>, key: string): Record<string, unknown> => {
  const copy = { ...record };
  delete copy[key];
  return copy;
};

/** The run document a first admission produces, as the store holds it. */
const runDoc = (overrides: Record<string, unknown> = {}): Record<string, unknown> => ({
  schemaVersion: 1,
  runId: "run-1",
  chainId: "chain-1",
  round: 1,
  previousRunId: null,
  previousStore: null,
  request: REQUEST,
  requestSha256: sha256(REQUEST),
  expectedBranch: "feat/greeting",
  baseCommit: "0".repeat(40),
  lifecycle: { status: "open" },
  execution: "running",
  baseline: null,
  approval: null,
  refusal: null,
  disagreement: null,
  revision: 1,
  history: [{ revision: 1, at: AT, outcome: "admitted" }],
  ...overrides,
});

/** The attempt policy a first admission writes, as the store holds it. */
const policyDoc = (overrides: Record<string, unknown> = {}): Record<string, unknown> => ({
  schemaVersion: 1,
  runId: "run-1",
  attempt: 1,
  role: "implementer",
  readablePaths: ["src/greeting.ts", "test/greeting.test.ts"],
  writablePaths: ["src/greeting.ts"],
  ...overrides,
});

const attemptRequest = (overrides: Partial<AttemptRequest> = {}): AttemptRequest => ({
  runId: "run-1",
  request: REQUEST,
  expectedBranch: "feat/greeting",
  baseCommit: "0".repeat(40),
  attempt: 1,
  role: "implementer",
  readablePaths: ["src/greeting.ts", "test/greeting.test.ts"],
  writablePaths: ["src/greeting.ts"],
  conversation: "conversation-1",
  at: AT,
  ...overrides,
});

/** The artifact a transition of this file is recorded against, unless a case names its own. */
const RECORDED_ARTIFACT_SHA256 = "e".repeat(64);

/** A transition a caller decided on revision 1: the payload a retry repeats. */
const advanceRequest = (overrides: Partial<CommitRequest> = {}): CommitRequest => ({
  requestId: "advance-1",
  expectedRevision: 1,
  artifactSha256: RECORDED_ARTIFACT_SHA256,
  outcome: "advanced",
  execution: "running",
  at: AT,
  ...overrides,
});

function rejectedWith(result: DocumentResult<unknown>, code: string): void {
  assert.equal(result.ok, false, `expected a rejection with ${code}`);
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.code === code),
    `expected code ${code}, got ${json(result.error)}`,
  );
}

function refusedWith(code: string): (error: unknown) => boolean {
  return (error: unknown) => {
    assert.ok(error instanceof DocumentRefused, `expected DocumentRefused, got ${String(error)}`);
    assert.equal(error.code, code);
    return true;
  };
}

/** The closed code a refusal carries, read from the error itself. */
function refusalCode(error: unknown): unknown {
  if (typeof error === "object" && error !== null && "code" in error) {
    return (error as { code: unknown }).code;
  }
  return error;
}

function refusedWithCode(code: string): (error: unknown) => boolean {
  return (error: unknown) => {
    assert.equal(
      refusalCode(error),
      code,
      `expected a refusal with ${code}, got ${String(error)}`,
    );
    return true;
  };
}

// --- Behaviour 1: durability is set and verified, never assumed ---

test("an opened store reports FULL durability on its own connection", async (context) => {
  const runtime = await openRuntime(await throwawayStore(context));
  try {
    assert.equal(await runtime.readDurability(), "full");
  } finally {
    await runtime.close();
  }
});

test("an open whose durability read-back is not FULL fails closed, naming the value found", async (context) => {
  const path = await throwawayStore(context);
  await assert.rejects(
    openRuntime(path, { readDurability: async () => "normal" }),
    (error: unknown) => {
      assert.ok(
        error instanceof UnverifiedDurability,
        `expected UnverifiedDurability, got ${String(error)}`,
      );
      assert.match(error.message, /normal/, "the error names the value actually found");
      return true;
    },
  );
  // The refused connection was closed, so the same file opens again.
  const reopened = await openRuntime(path);
  assert.equal(await reopened.readDurability(), "full");
  await reopened.close();
});

// --- Behaviour 2: the run and attempt documents are closed schemas ---

test("a valid run document parses into a typed RunDoc", () => {
  const result = parseRunDoc(json(runDoc()));
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.value.runId, "run-1");
  assert.equal(result.value.request, REQUEST);
  assert.equal(result.value.requestSha256, sha256(REQUEST));
  assert.equal(result.value.execution, "running");
  assert.equal(result.value.revision, 1);
  assert.deepEqual(result.value.history, [{ revision: 1, at: AT, outcome: "admitted" }]);
});

test("a run document with an unknown field is rejected", () => {
  rejectedWith(parseRunDoc(json(runDoc({ verdict: "verified" }))), "STORE_INCONSISTENT");
});

test("a run document with a missing field is rejected", () => {
  rejectedWith(parseRunDoc(json(omit(runDoc(), "baseCommit"))), "STORE_INCONSISTENT");
});

test("a run document with an unknown schema version is rejected", () => {
  rejectedWith(parseRunDoc(json(runDoc({ schemaVersion: 2 }))), "SCHEMA_UNSUPPORTED");
  rejectedWith(parseRunDoc(json(omit(runDoc(), "schemaVersion"))), "SCHEMA_UNSUPPORTED");
});

test("a run document whose request sha256 does not match its request is rejected", () => {
  rejectedWith(parseRunDoc(json(runDoc({ requestSha256: "a".repeat(64) }))), "STORE_INCONSISTENT");
});

test("a valid attempt policy parses into a typed AttemptPolicyDoc", () => {
  const result = parseAttemptPolicy(json(policyDoc()));
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.value.runId, "run-1");
  assert.equal(result.value.attempt, 1);
  assert.equal(result.value.role, "implementer");
  assert.deepEqual(result.value.readablePaths, ["src/greeting.ts", "test/greeting.test.ts"]);
  assert.deepEqual(result.value.writablePaths, ["src/greeting.ts"]);
});

test("an attempt policy with an unknown field is rejected", () => {
  rejectedWith(parseAttemptPolicy(json(policyDoc({ contextPaths: [] }))), "STORE_INCONSISTENT");
});

test("an attempt policy with a missing field is rejected", () => {
  rejectedWith(parseAttemptPolicy(json(omit(policyDoc(), "role"))), "STORE_INCONSISTENT");
});

test("an attempt policy with an unknown schema version is rejected", () => {
  rejectedWith(parseAttemptPolicy(json(policyDoc({ schemaVersion: 3 }))), "SCHEMA_UNSUPPORTED");
});

test("an attempt policy that writes a path it may not read is rejected", () => {
  rejectedWith(
    parseAttemptPolicy(json(policyDoc({ writablePaths: ["src/hidden.ts"] }))),
    "STORE_INCONSISTENT",
  );
});

test("a verifier attempt policy that writes is rejected", () => {
  rejectedWith(
    parseAttemptPolicy(json(policyDoc({ role: "verifier" }))),
    "STORE_INCONSISTENT",
  );
});

// --- Behaviour 14: a created run is one per store and bound to its bytes ---

/** What one creation asks for: the run, and the bytes it is bound to. */
const creationDoc = (overrides: Partial<RunCreation> = {}): RunCreation => ({
  runId: "run-1",
  request: REQUEST,
  requestSha256: sha256(REQUEST),
  expectedBranch: "feat/greeting",
  baseCommit: "0".repeat(40),
  at: AT,
  ...overrides,
});

test("a created run refuses a request whose sha256 does not match its bytes, and refuses a repeated run id", async (context) => {
  const path = await throwawayStore(context);
  const runtime = await openRuntime(path);
  try {
    // The run is bound to the exact bytes it was started for: a declared hash that
    // does not match them is a run document the parser refuses, so the creation
    // refuses it and the store stays empty.
    await assert.rejects(
      runtime.create(creationDoc({ requestSha256: "a".repeat(64) })),
      refusedWith("STORE_INCONSISTENT"),
      "a request whose sha256 does not match its bytes is refused",
    );
    assert.deepEqual(
      await runtime.show(),
      {
        run: null,
        attempts: [],
        conversation: null,
        verdict: null,
        tickets: [],
        reviews: [],
        decisions: [],
        plans: [],
        candidates: [],
        seatChecks: [],
        answers: [],
      },
      "a refused creation writes no run",
    );

    const created = await runtime.create(creationDoc());
    assert.equal(created.runId, "run-1", "the run the bytes bind is the run that is created");
    const before = await runtime.show();

    // One store holds one run: a second creation is refused and writes nothing.
    await assert.rejects(
      runtime.create(creationDoc({ runId: "run-2" })),
      (error: unknown) => {
        assert.ok(
          error instanceof ProtocolRefused,
          `expected ProtocolRefused, got ${String(error)}`,
        );
        assert.equal(error.code, "RUN_BUSY", "the store names the run it already holds");
        return true;
      },
      "a repeated run id is refused",
    );
    assert.deepEqual(await runtime.show(), before, "the refused creation wrote nothing");
    assert.equal((await runtime.show()).run?.runId, "run-1", "the store still holds the run it had");
  } finally {
    await runtime.close();
  }
});

test("a creation that measured the round's baseline writes it into the run document, and a creation without one leaves it null", async (context) => {
  const path = await throwawayStore(context);
  const runtime = await openRuntime(path);
  try {
    const created = await runtime.create(creationDoc({ baseline: RECEIPT }));
    assert.deepEqual(
      created.baseline,
      RECEIPT,
      "the baseline the round measured is the document the creation writes",
    );
    assert.deepEqual(
      (await runtime.show()).run?.baseline,
      RECEIPT,
      "the store holds the baseline the round measured before its first attempt",
    );
  } finally {
    await runtime.close();
  }

  const plainPath = await throwawayStore(context);
  const plain = await openRuntime(plainPath);
  try {
    const created = await plain.create(creationDoc());
    assert.equal(created.baseline, null, "a creation that measured no baseline leaves it null");
  } finally {
    await plain.close();
  }
});

// --- Behaviour 15: the run document carries the approval it was granted ---

/** The approval a run document holds, as the store writes it. */
const approvalDoc = (overrides: Record<string, unknown> = {}): Record<string, unknown> => ({
  approver: "pablo",
  approvedAt: AT,
  goalSha256: sha256(REQUEST),
  baseline: {
    argv: ["node", "--test"],
    cwd: "workspace",
    startedAt: AT,
    durationMs: 12,
    outcome: { kind: "exit", code: 0 },
    stdout: "",
    stderr: "",
  },
  ...overrides,
});

test("a run document carrying an approval parses into a typed RunDoc", () => {
  const result = parseRunDoc(json(runDoc({ approval: approvalDoc() })));
  assert.equal(result.ok, true, "the strict reader accepts the approval the run holds");
  if (!result.ok) return;
  assert.equal(result.value.approval?.approver, "pablo");
  assert.equal(result.value.approval?.approvedAt, AT);
  assert.equal(result.value.approval?.goalSha256, sha256(REQUEST));
  assert.deepEqual(
    result.value.approval?.baseline.outcome,
    { kind: "exit", code: 0 },
    "the approval carries the baseline it was granted over",
  );
});

test("a run document whose approval names no approver is rejected", () => {
  rejectedWith(
    parseRunDoc(json(runDoc({ approval: approvalDoc({ approver: "" }) }))),
    "STORE_INCONSISTENT",
  );
});

// --- Behaviour 16: the run document carries the last refusal ---

/** The last refusal a run document holds, as the store writes it. */
const refusalDoc = (overrides: Record<string, unknown> = {}): Record<string, unknown> => ({
  phase: "implementation",
  code: "CHECK_FAILED",
  reason: "the implementation guard is red: CHECK_FAILED on src/greeting.ts",
  paths: ["src/greeting.ts"],
  at: AT,
  ...overrides,
});

test("a run document carrying a refusal parses into a typed RunDoc", () => {
  const result = parseRunDoc(json(runDoc({ refusal: refusalDoc() })));
  assert.equal(result.ok, true, "the strict reader accepts the refusal the run recorded");
  if (!result.ok) return;
  assert.equal(result.value.refusal?.code, "CHECK_FAILED", "the refusal keeps its closed code");
  assert.equal(result.value.refusal?.phase, "implementation", "the refusal keeps its phase");
  assert.equal(result.value.refusal?.reason, refusalDoc()["reason"]);
  assert.deepEqual(result.value.refusal?.paths, ["src/greeting.ts"]);
  assert.equal(result.value.refusal?.at, AT);
});

test("a run document whose refusal code is outside the closed vocabulary is rejected", () => {
  // A code this build does not know is a store it cannot report faithfully.
  rejectedWith(
    parseRunDoc(json(runDoc({ refusal: refusalDoc({ code: "NOT_A_CODE" }) }))),
    "STORE_INCONSISTENT",
  );
});

test("a run document whose refusal names no phase this build walks is rejected", () => {
  rejectedWith(
    parseRunDoc(json(runDoc({ refusal: refusalDoc({ phase: "promotion" }) }))),
    "STORE_INCONSISTENT",
  );
});

// --- Behaviour 17: the run document carries its place in the chain, the round's baseline and the disagreement ---

/** One check exactly as it ran: the baseline a round measures before its first attempt. */
const RECEIPT: RunCheckReceipt = {
  argv: ["node", "--test"],
  cwd: "workspace",
  startedAt: AT,
  durationMs: 12,
  outcome: { kind: "exit", code: 0 },
  stdout: "",
  stderr: "",
};

/** The seat's check disagreed with the guard's measurement: both outcomes, closed. */
const disagreementDoc = (overrides: Record<string, unknown> = {}): Record<string, unknown> => ({
  code: "CHECK_DISAGREEMENT",
  seat: { kind: "exit", code: 0 },
  guard: { kind: "exit", code: 1 },
  ...overrides,
});

/** The run document of a second round: it names the round it follows and the baseline it measured. */
const chainDoc = (overrides: Record<string, unknown> = {}): Record<string, unknown> => ({
  chainId: "chain-1",
  round: 2,
  previousRunId: "run-0",
  previousStore: "store-0.sqlite",
  baseline: RECEIPT,
  disagreement: disagreementDoc(),
  ...overrides,
});

test("a run document carrying a chain, a per-round baseline and a disagreement parses into a typed RunDoc", () => {
  const result = parseRunDoc(json(runDoc(chainDoc())));
  assert.equal(result.ok, true, "the strict reader accepts the chain the run document carries");
  if (!result.ok) return;
  assert.equal(result.value.chainId, "chain-1", "the run names the chain it belongs to");
  assert.equal(result.value.round, 2, "the run names the round it walks");
  assert.equal(result.value.previousRunId, "run-0", "a later round names the run before it");
  assert.equal(
    result.value.previousStore,
    "store-0.sqlite",
    "a later round names the store the run before it left",
  );
  assert.deepEqual(
    result.value.baseline,
    RECEIPT,
    "the run carries the baseline the round measured before its first attempt",
  );
  assert.deepEqual(
    result.value.disagreement,
    {
      code: "CHECK_DISAGREEMENT",
      seat: { kind: "exit", code: 0 },
      guard: { kind: "exit", code: 1 },
    },
    "the run records what the seat's check and the guard's measurement found, both outcomes kept",
  );
});

test("a run document whose round is below 1, or whose first round names a store before it, is rejected", () => {
  // The chain starts at round 1, so a smaller round names no place in it.
  rejectedWith(parseRunDoc(json(runDoc({ round: 0 }))), "STORE_INCONSISTENT");
  // The first round of a chain follows no run and no store.
  rejectedWith(
    parseRunDoc(json(runDoc({ previousStore: "store-0.sqlite" }))),
    "STORE_INCONSISTENT",
  );
});

// --- Behaviour 3: admission is one atomic commit ---

test("an admission commits the conversation, the attempt policy and execution=running together", async (context) => {
  const path = await throwawayStore(context);
  const runtime = await openRuntime(path);
  const admission = await runtime.admit(attemptRequest());
  await runtime.close();

  const reopened = await openRuntime(path);
  const view = await reopened.show();
  await reopened.close();

  assert.notEqual(view.run, null, "the whole record is there");
  if (view.run === null) return;
  assert.equal(view.run.runId, "run-1");
  assert.equal(view.run.execution, "running");
  assert.equal(view.run.revision, 1);
  assert.deepEqual(view.attempts, [admission.attempt]);
  assert.equal(view.conversation, admission.conversation);
});

test("an admission whose commit throws leaves no partial state", async (context) => {
  const path = await throwawayStore(context);
  const runtime = await openRuntime(path);
  // A verifier may not name writable paths, so the admission refuses after the
  // conversation reference is already written inside the same transaction.
  await assert.rejects(
    runtime.admit(attemptRequest({ role: "verifier" })),
    refusedWith("STORE_INCONSISTENT"),
  );
  await runtime.close();

  const reopened = await openRuntime(path);
  const view = await reopened.show();
  await reopened.close();

  assert.deepEqual(view, {
    run: null,
    attempts: [],
    conversation: null,
    verdict: null,
    tickets: [],
    reviews: [],
    decisions: [],
    plans: [],
    candidates: [],
    seatChecks: [],
    answers: [],
  });
});

// --- Behaviour 4: reopening restores what was committed ---

test("reopening restores the run, its revision and its artifacts, without a second conversation", async (context) => {
  const path = await throwawayStore(context);
  const first = await openRuntime(path);
  const admission = await first.admit(attemptRequest());
  const before = await first.show();
  await first.close();

  const second = await openRuntime(path);
  const after = await second.show();
  await second.close();

  assert.deepEqual(after, before, "the store returns what was committed");
  assert.equal(after.run?.revision, 1);
  assert.deepEqual(after.attempts, [admission.attempt]);
  assert.equal(after.conversation, admission.conversation, "no second conversation is created");
});

// --- Behaviour 5: a reader never writes ---

test("the show projection opens read-only, shows the record and leaves the store byte-identical", async (context) => {
  const path = await throwawayStore(context);
  const runtime = await openRuntime(path);
  const admission = await runtime.admit(attemptRequest());
  await runtime.close();

  const before = await storeSha256(path);
  const projection = await openProjection(path);
  const view = await projection.show();
  await projection.close();
  const after = await storeSha256(path);

  assert.equal(view.run?.runId, "run-1");
  assert.deepEqual(view.attempts, [admission.attempt]);
  assert.equal(after, before, "reading the store wrote nothing");
});

test("a read-only projection refuses a missing store instead of creating it", async (context) => {
  const path = await throwawayStore(context);
  await assert.rejects(openProjection(path));
  await assert.rejects(access(path), "a read-only open never creates the file");
});

// --- Behaviour 6: a commit happens only against the revision it was decided on ---

test("a commit at a stale revision is refused and writes nothing, and the current revision succeeds", async (context) => {
  const path = await throwawayStore(context);
  const runtime = await openRuntime(path);
  try {
    await runtime.admit(attemptRequest());
    const decided = await runtime.show();
    assert.equal(decided.run?.revision, 1, "the admission leaves the store at revision 1");

    const committed = await runtime.commit({
      requestId: "advance-1",
      expectedRevision: 1,
      artifactSha256: RECORDED_ARTIFACT_SHA256,
      outcome: "advanced",
      execution: "running",
      at: AT,
    });
    assert.equal(committed.revision, 2, "a commit at the current revision is recorded");
    assert.equal((await runtime.show()).run?.revision, 2);

    const before = await runtime.show();
    await assert.rejects(
      runtime.commit({
        requestId: "advance-2",
        expectedRevision: 1,
        artifactSha256: RECORDED_ARTIFACT_SHA256,
        outcome: "completed",
        execution: "idle",
        at: AT,
      }),
      refusedWithCode("REVISION_CONFLICT"),
    );
    const after = await runtime.show();
    assert.deepEqual(after, before, "the refused commit wrote nothing");
    assert.equal(after.run?.revision, 2, "the refused commit did not move the revision");
    assert.equal(after.run?.history.length, 2, "the refused commit left no history entry");

    // A refusal records no request, so the same id is free for the current revision.
    const retried = await runtime.commit({
      requestId: "advance-2",
      expectedRevision: 2,
      artifactSha256: RECORDED_ARTIFACT_SHA256,
      outcome: "completed",
      execution: "idle",
      at: AT,
    });
    assert.equal(retried.revision, 3, "the same request at the current revision succeeds");
    const settled = await runtime.show();
    assert.equal(settled.run?.revision, 3);
    assert.equal(settled.run?.execution, "idle");
    assert.deepEqual(settled.run?.history.at(-1), { revision: 3, at: AT, outcome: "completed" });
  } finally {
    await runtime.close();
  }
});

// --- Behaviour 7: replaying a request does not repeat its effects ---

test("a replayed request returns its receipt without writing, and a changed payload is refused", async (context) => {
  const path = await throwawayStore(context);
  const first = await openRuntime(path);
  await first.admit(attemptRequest());
  const asked = advanceRequest();
  const receipt = await first.commit(asked);
  await first.close();
  assert.equal(receipt.revision, 2);

  // A second process holds no answer of its own: the receipt comes from the store.
  const second = await openRuntime(path);
  try {
    const before = await second.show();
    const replayed = await second.commit(advanceRequest({ expectedRevision: receipt.revision }));
    assert.deepEqual(replayed, receipt, "the original receipt comes back");
    const after = await second.show();
    assert.deepEqual(after, before, "the replay wrote nothing");
    assert.equal(after.run?.revision, 2, "the replay did not move the revision");
    assert.equal(after.run?.history.length, 2, "the replay recorded no second transition");

    await assert.rejects(
      second.commit(
        advanceRequest({ expectedRevision: receipt.revision, outcome: "rejected" }),
      ),
      refusedWithCode("REQUEST_ID_CONFLICT"),
    );
    const refused = await second.show();
    assert.deepEqual(refused, before, "the conflicting request wrote nothing");
    assert.equal(refused.run?.revision, 2, "the conflicting request did not move the revision");
  } finally {
    await second.close();
  }

  const third = await openRuntime(path);
  try {
    const stillReplayed = await third.commit(
      advanceRequest({ expectedRevision: receipt.revision }),
    );
    assert.deepEqual(stillReplayed, receipt, "the receipt outlives the process that produced it");
  } finally {
    await third.close();
  }
});

// --- Behaviour 8: an interrupted attempt resumes as the same attempt ---

test("resuming an interrupted attempt continues it without a second admission or conversation", async (context) => {
  const path = await throwawayStore(context);
  // The first process admits the attempt and dies before the answer arrives.
  const dying = await openRuntime(path);
  const admission = await dying.admit(attemptRequest());
  const interrupted = await dying.show();
  await dying.close();
  assert.equal(interrupted.run?.execution, "running", "the store holds an attempt in flight");

  const reopened = await openRuntime(path);
  try {
    const resumed = await reopened.resume({ at: AT });
    assert.equal(resumed.kind, "continue", "the admitted attempt is continued");
    if (resumed.kind !== "continue") return;
    assert.deepEqual(resumed.attempt, admission.attempt, "the attempt policy is the admitted one");
    assert.equal(resumed.attempt.attempt, 1, "the same attempt number resumes");
    assert.equal(resumed.conversation, admission.conversation, "the same conversation resumes");

    const after = await reopened.show();
    assert.ok(after.run !== null, "the run is still there");
    assert.equal(after.attempts.length, 1, "no second attempt was admitted");
    assert.deepEqual(after.attempts.at(-1)?.attempt, 1, "the attempt count does not grow");
    assert.equal(after.conversation, admission.conversation, "no second conversation was created");
    assert.ok(
      (after.run?.revision ?? 0) <= (interrupted.run?.revision ?? 0) + 1,
      "resumption adds at most one revision",
    );
    assert.equal(after.run?.execution, "running", "the run still executes the same attempt");
  } finally {
    await reopened.close();
  }
});

// --- Behaviour 9: resuming an answered attempt re-runs only the objective checks ---

test("resuming an attempt whose answer is stored re-runs the objective checks and preserves the evidence", async (context) => {
  const path = await throwawayStore(context);
  const evidence = '{"guard":{"status":"passed","checks":[{"name":"ticket-check"}]}}';

  const answering = await openRuntime(path);
  const admission = await answering.admit(attemptRequest());
  const recorded = await answering.answer({
    attempt: 1,
    answer: "added greet() to src/greeting.ts",
    evidence,
  });
  const answered = await answering.show();
  await answering.close();

  const rechecked: AttemptAnswer[] = [];
  const reopened = await openRuntime(path);
  try {
    const resumed = await reopened.resume({
      at: AT,
      recheck: async (answer) => {
        rechecked.push(answer);
        return "passed";
      },
    });
    assert.equal(resumed.kind, "recheck", "an answered attempt is not asked to answer again");
    if (resumed.kind !== "recheck") return;
    assert.equal(rechecked.length, 1, "the objective checks run once");
    assert.deepEqual(rechecked[0], recorded, "the checks run over the stored answer");
    assert.equal(resumed.answer.evidence, evidence, "the stored evidence is preserved");
    assert.equal(resumed.status, "passed", "the runtime reports what the checks found");
    assert.deepEqual(resumed.attempt, admission.attempt, "the attempt is the admitted one");
    assert.equal(resumed.conversation, admission.conversation, "no second conversation was created");

    const after = await reopened.show();
    assert.deepEqual(after, answered, "the resume wrote nothing");
    assert.equal(after.run?.revision, 1, "the resume did not move the revision");
    assert.equal(after.attempts.length, 1, "no second attempt was admitted");
    assert.deepEqual(await reopened.answers(), [recorded], "the store still holds the evidence");
  } finally {
    await reopened.close();
  }
});

// --- Behaviour 10: repeated failures stop at the configured limit ---

test("resuming past the restart limit ends the attempt rejected and admits nothing more", async (context) => {
  const path = await throwawayStore(context);
  const restartLimit = 3;

  const dying = await openRuntime(path, { restartLimit });
  const admission = await dying.admit(attemptRequest());
  await dying.close();

  // Each process runs, dies before the answer arrives, and the next one resumes.
  const interruptedProcess = async (): Promise<ResumeOutcome> => {
    const runtime = await openRuntime(path, { restartLimit });
    try {
      return await runtime.resume({ at: AT });
    } finally {
      await runtime.close();
    }
  };

  for (let restart = 1; restart < restartLimit; restart += 1) {
    const outcome = await interruptedProcess();
    assert.equal(
      outcome.kind,
      "continue",
      `interruption ${restart} of ${restartLimit} still continues the attempt`,
    );
    if (outcome.kind !== "continue") return;
    assert.equal(outcome.restarts, restart, "the interruption is counted in the store");
  }

  const rejected = await interruptedProcess();
  assert.equal(rejected.kind, "rejected", `interruption ${restartLimit} ends the attempt`);
  if (rejected.kind !== "rejected") return;
  assert.equal(
    rejected.code,
    "RESTART_LIMIT_REACHED",
    "the attempt ends at the restart limit, so the code names that limit and not a model nobody consulted",
  );
  assert.equal(rejected.restarts, restartLimit, "the attempt ended at the limit, not past it");
  assert.deepEqual(rejected.attempt, admission.attempt, "the attempt that ended is the admitted one");

  const closing = await openRuntime(path, { restartLimit });
  try {
    const state = await closing.show();
    assert.equal(state.run?.lifecycle.status, "open", "the phase did not advance");
    assert.equal(state.run?.execution, "idle", "the run stops executing the attempt that ended");
    assert.equal(state.run?.history.at(-1)?.outcome, "rejected", "the store records the rejection");
    assert.equal(
      state.run?.revision,
      admission.run.revision + 1,
      "ending the attempt is the one transition it adds",
    );
    assert.equal(state.attempts.length, 1, "no further attempt was admitted");

    const past = await closing.resume({ at: AT });
    assert.equal(past.kind, "rejected", "the attempt stays ended, it does not start again");
    if (past.kind !== "rejected") return;
    assert.equal(
      past.code,
      "RESTART_LIMIT_REACHED",
      "the restart limit outlives the resume that recorded it",
    );
    const unchanged = await closing.show();
    assert.deepEqual(unchanged, state, "a resume past the limit writes nothing");
    assert.equal(unchanged.attempts.length, 1, "the limit admits no attempt by itself");
  } finally {
    await closing.close();
  }
});

// --- Behaviour 11: the recorded reference is the durable conversation ---

/** The entries one attempt's workspace approves, over a throwaway directory. */
const ATTEMPT_NOTE = "note.txt";

/** How often an attempt may be cut off: named here, since the driver has no default of its own. */
const ATTEMPT_RESTART_LIMIT = 3;

const ATTEMPT_QUESTION = "# Attempt 1";
const ATTEMPT_ANSWER = "added greet() to src/greeting.ts";
const ATTEMPT_EVIDENCE = '{"guard":{"status":"passed","checks":[{"name":"ticket-check"}]}}';

/** A model client that answers from a script, in process: no provider and no network. */
interface ScriptedModel {
  readonly models: Models;
  readonly provider: string;
  readonly modelId: string;
  /** How many requests the package sent, so an attempt that consulted the model a second time is visible. */
  readonly requests: number;
  answer(text: string): void;
}

function scriptedModel(): ScriptedModel {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  let requests = 0;
  return {
    models,
    provider: faux.provider.id,
    modelId: faux.getModel().id,
    get requests() {
      return requests;
    },
    answer(text) {
      faux.appendResponses([
        () => {
          requests += 1;
          return fauxAssistantMessage([fauxText(text)]);
        },
      ]);
    },
  };
}

/** A directory the attempt runs in, removed with the test. */
async function throwawayWorkspace(context: TestContext): Promise<string> {
  const directory = await mkdtemp(join(tmpdir(), "atelier-attempt-"));
  context.after(async () => {
    await rm(directory, { recursive: true, force: true });
  });
  return realpath(directory);
}

/** The change one attempt is opened with: the closed surface, over the throwaway workspace. */
function attemptChange(workspace: string): AgentChange {
  return {
    model: { provider: "pair-from-the-change", modelId: "pair-from-the-change" },
    tools: createWorkerTools({
      workspace,
      readablePaths: [ATTEMPT_NOTE],
      writablePaths: [ATTEMPT_NOTE],
    }),
    instructions: "work inside the workspace",
    cwd: workspace,
  };
}

/** A driver over the run's store, with the model client injected, or a failed case. */
async function attemptDriver(
  model: ScriptedModel,
  workspace: string,
  store: string,
): Promise<AttemptDriver> {
  const built = createHarnessDriver({
    environment: {
      [WORKER_PROVIDER_VARIABLE]: model.provider,
      [WORKER_MODEL_VARIABLE]: model.modelId,
    },
    models: model.models,
    workspace,
    store,
    restartLimit: ATTEMPT_RESTART_LIMIT,
  });
  assert.equal(
    built.ok,
    true,
    "a worker configured with a pair the client holds yields a driver",
  );
  if (!built.ok) throw new Error("the driver is built for a configured worker");
  return built.value;
}

/** What the package's own records hold, so a second conversation or task is visible. */
interface StoreCounts {
  readonly conversations: number;
  readonly tasks: number;
}

async function storeCounts(path: string): Promise<StoreCounts> {
  const store = await openAttemptStore(path);
  try {
    const conversations = await store.storage.scanConversations({}, 100, undefined, BACKGROUND_CONTEXT);
    const tasks = await store.storage.scanTasks({}, 100, undefined, BACKGROUND_CONTEXT);
    return { conversations: conversations.items.length, tasks: tasks.items.length };
  } finally {
    await store.close();
  }
}

test("the conversation reference the runtime records is the durable one the harness reported, and reopening the store resolves it", async (context) => {
  const path = await throwawayStore(context);
  const workspace = await throwawayWorkspace(context);
  const model = scriptedModel();
  const driver = await attemptDriver(model, workspace, path);
  const runtime = await openRuntime(path);

  // The attempt's conversation is created in the run's store, so its durable
  // identifier is known before the attempt is admitted.
  const attempt = await driver.open(attemptChange(workspace));
  try {
    const admission = await runtime.admit(attemptRequest({ conversation: attempt.id }));
    model.answer(ATTEMPT_ANSWER);
    const answer = await attempt.ask(ATTEMPT_QUESTION);
    const recorded = await runtime.answer({
      attempt: 1,
      answer,
      evidence: ATTEMPT_EVIDENCE,
    });
    const view = await runtime.show();

    assert.equal(
      admission.conversation,
      attempt.id,
      "the admission records the durable conversation reference the harness reported, not a minted one",
    );
    assert.equal(
      recorded.conversation,
      attempt.id,
      "the answer points at the durable conversation that produced it",
    );
    assert.equal(
      view.conversation,
      attempt.id,
      "the run works in that conversation, and the store holds no other reference",
    );
  } finally {
    await runtime.close();
  }

  // A second open of the same store resolves the recorded reference.
  const reopened = await openRuntime(path);
  const after = await reopened.show();
  const answers = await reopened.answers();
  await reopened.close();

  assert.equal(after.conversation, attempt.id, "the reference outlives the process that recorded it");
  assert.equal(answers[0]?.conversation, attempt.id, "and so does the answer's reference");

  const store = await openAttemptStore(path);
  try {
    const conversation = await store.storage.conversation(
      Number(attempt.id) as ConversationId,
      BACKGROUND_CONTEXT,
    );
    assert.notEqual(
      conversation,
      undefined,
      "the recorded reference resolves to the durable conversation in the store it names",
    );
  } finally {
    await store.close();
  }
});

// --- Behaviour 12: resuming an answered attempt continues the same conversation ---

test("a second process resuming an answered attempt continues the same conversation and admits no second task", async (context) => {
  const path = await throwawayStore(context);
  const workspace = await throwawayWorkspace(context);
  const model = scriptedModel();
  const driver = await attemptDriver(model, workspace, path);

  // The first process admits the attempt in its durable conversation, answers it and records the answer.
  const first = await openRuntime(path);
  const attempt = await driver.open(attemptChange(workspace));
  await first.admit(attemptRequest({ conversation: attempt.id }));
  model.answer(ATTEMPT_ANSWER);
  const answer = await attempt.ask(ATTEMPT_QUESTION);
  await first.answer({ attempt: 1, answer, evidence: ATTEMPT_EVIDENCE });
  await first.close();
  const before = await storeCounts(path);

  // The second process only picks up what the first one committed.
  const second = await openRuntime(path);
  try {
    const rechecked: AttemptAnswer[] = [];
    const resumed = await second.resume({
      at: AT,
      recheck: async (stored) => {
        rechecked.push(stored);
        return "passed";
      },
    });
    assert.equal(resumed.kind, "recheck", "an answered attempt is not asked to answer again");
    if (resumed.kind !== "recheck") return;
    assert.equal(
      resumed.conversation,
      attempt.id,
      "the resumed attempt continues in the conversation that answered",
    );
    assert.equal(rechecked.length, 1, "the objective checks run once");
    const state = await second.show();
    assert.equal(state.conversation, attempt.id, "the store still records that one conversation");
    assert.equal(state.attempts.length, 1, "no second task was admitted");
  } finally {
    await second.close();
  }

  assert.equal(before.conversations, 1, "the run keeps one conversation");
  assert.equal(model.requests, 1, "the second process consulted no model");
  const after = await storeCounts(path);
  assert.deepEqual(after, before, "resuming created no conversation and no task");

  const store = await openAttemptStore(path);
  try {
    const conversation = await store.storage.conversation(
      Number(attempt.id) as ConversationId,
      BACKGROUND_CONTEXT,
    );
    assert.notEqual(
      conversation,
      undefined,
      "the reference the second process found resolves to that one conversation",
    );
  } finally {
    await store.close();
  }
});

// --- Behaviour 13: the judge's verdict is recorded where the audit can find it ---

/** The hash of the artifact the judge judged: the store keeps it beside the verdict. */
const JUDGED_ARTIFACT_SHA256 = "b".repeat(64);

test("a completed verdict is recorded with the artifact it judged, and a transition that closes nothing records none", async (context) => {
  const decidedPath = await throwawayStore(context);
  const decided = await openRuntime(decidedPath);
  try {
    await decided.admit(attemptRequest());
    await decided.commit({
      requestId: "complete-1",
      expectedRevision: 1,
      artifactSha256: RECORDED_ARTIFACT_SHA256,
      outcome: "completed",
      execution: "idle",
      at: AT,
      judgement: {
        kind: "verdict",
        verdict: "partial",
        artifactSha256: JUDGED_ARTIFACT_SHA256,
      },
    });
    const view = await decided.show();
    assert.deepEqual(
      view.verdict,
      {
        schemaVersion: 1,
        runId: "run-1",
        kind: "verdict",
        verdict: "partial",
        artifactSha256: JUDGED_ARTIFACT_SHA256,
      },
      "the store records the verdict beside the hash of the artifact it judged",
    );
    assert.deepEqual(
      view.run?.lifecycle,
      { status: "completed", verdict: "partial" },
      "the verdict closes the lifecycle with that verdict and no other",
    );
    assert.equal(view.run?.execution, "idle", "the completed run executes nothing");
  } finally {
    await decided.close();
  }

  const projection = await openProjection(decidedPath);
  const audited = await projection.show();
  await projection.close();
  assert.deepEqual(
    audited.verdict,
    {
      schemaVersion: 1,
      runId: "run-1",
      kind: "verdict",
      verdict: "partial",
      artifactSha256: JUDGED_ARTIFACT_SHA256,
    },
    "the audit reads the verdict from the read-only projection",
  );

  const refusedPath = await throwawayStore(context);
  const refused = await openRuntime(refusedPath);
  try {
    await refused.admit(attemptRequest());
    // A verdict closes the run, so one that rides a transition which does not
    // close it is a request that contradicts itself: it writes nothing.
    await assert.rejects(
      refused.commit({
        requestId: "complete-1",
        expectedRevision: 1,
        artifactSha256: RECORDED_ARTIFACT_SHA256,
        outcome: "advanced",
        execution: "running",
        at: AT,
        judgement: {
          kind: "verdict",
          verdict: "verified",
          artifactSha256: JUDGED_ARTIFACT_SHA256,
        },
      }),
      refusedWith("STORE_INCONSISTENT"),
      "a verdict may not ride a transition that does not close the run",
    );
    const unwritten = await refused.show();
    assert.equal(unwritten.verdict, null, "a contradictory request records no judgement");
    assert.equal(unwritten.run?.revision, 1, "a contradictory request writes nothing");
    await refused.commit({
      requestId: "complete-1",
      expectedRevision: 1,
      artifactSha256: RECORDED_ARTIFACT_SHA256,
      outcome: "rejected",
      execution: "idle",
      at: AT,
    });
    const view = await refused.show();
    assert.equal(
      view.verdict,
      null,
      "a transition that does not close the run records no judgement: the refusal's artifact is on its receipt",
    );
    assert.equal(view.run?.lifecycle.status, "open", "the phase stays at verdict");
    assert.deepEqual(view.run?.history.at(-1), {
      revision: 2,
      at: AT,
      outcome: "rejected",
    });
  } finally {
    await refused.close();
  }
});

// --- Behaviour 18: each derivation is a version, and the audit reads the newest ---

/** A derived ticket: the ticket fields plus the four conventions, each with its path:line. */
const derivedTicketDoc = (overrides: Partial<DerivedTicketDoc> = {}): DerivedTicketDoc => ({
  id: "T-001",
  title: "Add greeting function",
  objective: REQUEST,
  testIntent: "greeting(name) returns the greeting for that name",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
  conventions: {
    test_framework: { value: "node --test", evidence: "atelier/package.json:8" },
    test_layout_naming: {
      value: "test/<module>.test.ts",
      evidence: "atelier/test/schema.test.ts:1",
    },
    source_layout_naming: { value: "src/<module>.ts", evidence: "atelier/src/schema.ts:1" },
    full_suite_command: { value: "npm test", evidence: "atelier/package.json:8" },
  },
  ...overrides,
});

test("two derivations over one store are versions 1 and 2, and the view reads the newest last", async (context) => {
  const path = await throwawayStore(context);
  const firstTicket = derivedTicketDoc();
  const secondTicket = derivedTicketDoc({
    title: "Add greeting function over the reviewed convention",
    testIntent: "greeting(name) returns the greeting, or the fallback for an empty name",
  });

  let stored: DerivedTicketRecord[] = [];
  const runtime = await openRuntime(path);
  try {
    const first = await runtime.derive({ ticket: firstTicket });
    const second = await runtime.derive({ ticket: secondTicket });

    assert.equal(first.version, 1, "the first derivation is version 1");
    assert.equal(second.version, 2, "a second derivation is a new version, never a replacement");
    assert.deepEqual(second.doc, secondTicket, "the derivation is read back through its own parser");

    const view = await runtime.show();
    stored = view.tickets;
    assert.deepEqual(
      stored.map((record) => record.version),
      [1, 2],
      "the view reads the versions oldest first",
    );
    assert.deepEqual(view.tickets[0]?.doc, firstTicket, "the first derivation stays where it was");
    assert.deepEqual(
      view.tickets.at(-1)?.doc,
      secondTicket,
      "the newest document the store holds is the second derivation",
    );
  } finally {
    await runtime.close();
  }

  const projection = await openProjection(path);
  const audited = await projection.show();
  await projection.close();

  assert.deepEqual(
    audited.tickets.map((record) => record.version),
    [1, 2],
    "the read-only projection reads the same two versions",
  );
  assert.deepEqual(audited.tickets, stored, "and the same records, in the same order");
});

// --- Behaviour 19: the seat artifacts live in the store and the projection reads them ---

/** The diff the review seat answered over: every finding points at a line of one of these. */
const REVIEW_DIFF = ["src/greeting.ts", "test/greeting.test.ts"];

/** The review one seat returned, with a finding on each file of the diff it answered. */
const reviewOutput = (): ReviewOutput => ({
  schemaVersion: 1,
  seat: "reviewer",
  summary: "the greeting is there, the test does not hold it",
  findings: [
    {
      severity: "MEDIUM",
      path: "src/greeting.ts",
      line: 12,
      message: "greet() ignores an empty name",
    },
    {
      severity: "BLOCK",
      path: "test/greeting.test.ts",
      line: 4,
      message: "the test asserts nothing about the greeting",
    },
  ],
});

/** The offers the decision seat answered: the ids it may select and the band it may count in. */
const DECISION_SCOPE: DecisionScope = {
  offeredIds: ["T-001", "T-002"],
  band: { floor: 1, ceiling: 3 },
};

/** The decision one seat returned, over the offers it was given. */
const decisionDocument = (): DecisionDocument => ({
  decision: "selection",
  selected: ["T-002"],
  summary: "T-002 carries the evidence the round needs",
});

/** The plan the plan seat wrote: prose, stored as the seat wrote it. */
const PLAN_TEXT = "# Plan\n1. Add greet(name) to src/greeting.ts.\n2. Cover it in test/greeting.test.ts.";

/** The candidates block the seat returned, stored as the seat returned it. */
const CANDIDATES_TEXT = '{"candidates":[{"id":"T-002","title":"Add greeting function"}]}';

test("the review, the decision, the plan and the candidates the seats produced are stored verbatim and the projection reads them", async (context) => {
  const path = await throwawayStore(context);
  const output = reviewOutput();
  const document = decisionDocument();

  let storedView: RuntimeView | null = null;
  const runtime = await openRuntime(path);
  try {
    await runtime.admit(attemptRequest());
    const answer = await runtime.answer({
      attempt: 1,
      answer: "added greet(name) to src/greeting.ts",
      evidence: '{"guard":{"status":"passed","checks":[{"name":"ticket-check"}]}}',
    });

    const review = await runtime.recordReview({
      seat: "reviewer",
      diffFiles: REVIEW_DIFF,
      output,
    });
    assert.equal(review.version, 1, "the first review is version 1");
    assert.equal(review.seat, "reviewer", "the seat that answered travels with the review");
    assert.deepEqual(review.diffFiles, REVIEW_DIFF, "the diff the review answered travels with it");
    assert.deepEqual(review.output, output, "the review is read back through its parser, verbatim");

    const decision = await runtime.recordDecision({
      scope: DECISION_SCOPE,
      engine: "chat",
      document,
    });
    assert.equal(decision.version, 1, "the first decision is version 1");
    assert.deepEqual(
      decision.scope,
      DECISION_SCOPE,
      "the offers the decision answered travel with it",
    );
    assert.deepEqual(
      decision.document,
      document,
      "the decision is read back through its parser, verbatim",
    );

    const plan = await runtime.recordPlan({ text: PLAN_TEXT });
    assert.deepEqual(
      plan,
      { version: 1, text: PLAN_TEXT },
      "the plan is stored as the seat wrote it, never interpreted",
    );

    const candidates = await runtime.recordCandidates({ text: CANDIDATES_TEXT });
    assert.deepEqual(
      candidates,
      { version: 1, text: CANDIDATES_TEXT },
      "the candidates block is stored as the seat returned it, never interpreted",
    );

    const view = await runtime.show();
    storedView = view;
    assert.deepEqual(view.reviews, [review], "the view reads the review the store holds");
    assert.deepEqual(view.decisions, [decision], "the view reads the decision the store holds");
    assert.deepEqual(view.plans, [plan], "the view reads the plan the store holds");
    assert.deepEqual(view.candidates, [candidates], "the view reads the candidates the store holds");
    assert.deepEqual(view.seatChecks, [], "no seat check has a writer yet, so the store holds none");
    assert.deepEqual(view.answers, [answer], "the view carries the answers the store already holds");
  } finally {
    await runtime.close();
  }

  assert.notEqual(storedView, null, "the runtime read the artifacts it stored");
  if (storedView === null) return;

  const projection = await openProjection(path);
  const audited = await projection.show();
  await projection.close();

  assert.deepEqual(
    audited,
    storedView,
    "the audit reads the same artifacts from the read-only projection, in the same order",
  );
});

test("a decision records the engine that produced it beside its scope and its document, and both readers carry it back", async (context) => {
  const path = await throwawayStore(context);
  const document = decisionDocument();

  let storedView: RuntimeView | null = null;
  const runtime = await openRuntime(path);
  try {
    const decision = await runtime.recordDecision({
      scope: DECISION_SCOPE,
      engine: "chat",
      document,
    });
    assert.deepEqual(
      decision,
      { version: 1, engine: "chat", scope: DECISION_SCOPE, document },
      "the engine that produced the decision is recorded beside its version, its scope and its document",
    );

    storedView = await runtime.show();
    assert.deepEqual(
      storedView.decisions,
      [{ version: 1, engine: "chat", scope: DECISION_SCOPE, document }],
      "the runtime reads the engine back beside the scope and the document",
    );
  } finally {
    await runtime.close();
  }

  assert.notEqual(storedView, null, "the runtime read the decision it stored");

  const projection = await openProjection(path);
  const audited = await projection.show();
  await projection.close();

  assert.deepEqual(
    audited.decisions,
    [{ version: 1, engine: "chat", scope: DECISION_SCOPE, document }],
    "the read-only projection reads the engine back beside the scope and the document",
  );
});

test("two decisions, one per engine, are two rows in the order they were written, each with the engine that produced it", async (context) => {
  const path = await throwawayStore(context);
  const selection = decisionDocument();
  const escalation: DecisionDocument = {
    decision: "escalate",
    reason: "the two rounds disagree on which check fails",
  };

  let storedView: RuntimeView | null = null;
  const runtime = await openRuntime(path);
  try {
    const first = await runtime.recordDecision({
      scope: DECISION_SCOPE,
      engine: "chat",
      document: selection,
    });
    const second = await runtime.recordDecision({
      scope: DECISION_SCOPE,
      engine: "classifier",
      document: escalation,
    });
    assert.equal(first.version, 1, "the first decision is version 1");
    assert.equal(
      second.version,
      2,
      "an escalation is a second row of its own, not the first row replaced",
    );
    storedView = await runtime.show();
  } finally {
    await runtime.close();
  }

  assert.notEqual(storedView, null, "the runtime read the decisions it stored");
  if (storedView === null) return;

  const projection = await openProjection(path);
  const audited = await projection.show();
  await projection.close();

  const expected = [
    { version: 1, engine: "chat", scope: DECISION_SCOPE, document: selection },
    { version: 2, engine: "classifier", scope: DECISION_SCOPE, document: escalation },
  ];
  assert.deepEqual(
    storedView.decisions,
    expected,
    "both rows survive, in the order they were written, each with its own engine",
  );
  assert.deepEqual(
    audited.decisions,
    expected,
    "the read-only projection reads the two rows in the same order, each with its own engine",
  );
});

test("a decision row whose stored engine is outside the closed list is refused as an inconsistent store, not coerced and not dropped", async (context) => {
  const path = await throwawayStore(context);
  const document = decisionDocument();

  const created = await openRuntime(path);
  await created.close();

  const db = await openNodeSqliteDatabase(path);
  await db.run(
    "INSERT INTO atelier_decision (version, engine, scope, doc) VALUES (?, ?, ?, ?)",
    1,
    "oracle",
    JSON.stringify(DECISION_SCOPE),
    JSON.stringify(document),
  );
  await db.close();

  const runtime = await openRuntime(path);
  try {
    const refused = await runtime.show().then(
      () => null,
      (error: unknown) => error,
    );
    assert.ok(
      refused instanceof DocumentRefused,
      "a store holding an engine this build does not know is refused by the runtime",
    );
    assert.equal(
      refused.code,
      "STORE_INCONSISTENT",
      "the runtime reports the store it cannot read faithfully, rather than a coerced engine",
    );
  } finally {
    await runtime.close();
  }

  const projection = await openProjection(path);
  const auditedRefused = await projection.show().then(
    () => null,
    (error: unknown) => error,
  );
  await projection.close();
  assert.ok(
    auditedRefused instanceof DocumentRefused,
    "the read-only projection refuses the same row, so the engine is never dropped from the record",
  );
  assert.equal(
    auditedRefused.code,
    "STORE_INCONSISTENT",
    "the projection names the store's own inconsistency for the engine it cannot read",
  );
});

/** The receipt of the check one seat ran, exactly as the runner reported it. */
const SEAT_CHECK_RECEIPT: RunCheckReceipt = {
  argv: ["npm", "test"],
  cwd: ".",
  startedAt: AT,
  durationMs: 1200,
  outcome: { kind: "exit", code: 0 },
  stdout: "all tests passed",
  stderr: "",
};

test("a seat check receipt is written through its own connection and the read-only projection reads it back", async (context) => {
  const path = await throwawayStore(context);

  const runtime = await openRuntime(path);
  try {
    const stored = await recordSeatCheck(path, { attempt: 1, receipt: SEAT_CHECK_RECEIPT });
    assert.deepEqual(
      stored,
      { attempt: 1, receipt: SEAT_CHECK_RECEIPT },
      "the writer reports the row it wrote, receipt included",
    );
    assert.deepEqual(
      (await runtime.show()).seatChecks,
      [stored],
      "the view reads the seat check the store holds",
    );

    const repeated = await recordSeatCheck(path, {
      attempt: 1,
      receipt: { ...SEAT_CHECK_RECEIPT, stdout: "a second run" },
    }).then(
      () => null,
      (error: unknown) => error,
    );
    assert.ok(repeated instanceof DocumentRefused, "a second receipt for the same attempt is refused");
    assert.equal(repeated.code, "STORE_INCONSISTENT", "the refusal is the store's own inconsistency");
    assert.deepEqual(
      (await runtime.show()).seatChecks,
      [stored],
      "a refused second write leaves the first receipt in place",
    );
  } finally {
    await runtime.close();
  }

  const projection = await openProjection(path);
  const audited = await projection.show();
  await projection.close();
  assert.deepEqual(
    audited.seatChecks,
    [{ attempt: 1, receipt: SEAT_CHECK_RECEIPT }],
    "the audit reads the receipt the seat recorded, from the read-only projection",
  );
});
