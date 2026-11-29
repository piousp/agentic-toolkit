/**
 * The judge's model boundary, observed without a provider and without the
 * network.
 *
 * The model client is a faux provider, and nothing else is replaced: the store is
 * a real SQLite file in a throwaway directory, the judge is the real one, and the
 * driver under test is the one the shell builds. So "the conversation outlives the
 * consultation", "the surface is the judge's and nothing else" and "the verdict
 * reaches the caller" are read from the store and from the client's own record
 * instead of from the driver's word.
 */

import assert from "node:assert/strict";
import { mkdir, mkdtemp, realpath, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import {
  createModels,
  fauxAssistantMessage,
  fauxProvider,
  fauxText,
  fauxToolCall,
} from "@earendil-works/pi-ai";
import type { FauxContentBlock, Message, Models } from "@earendil-works/pi-ai";
import { Harness, createRegistry } from "@earendil-works/pi-durable";
import type { ConversationId, EntryRecord } from "@earendil-works/pi-durable";

import { sha256Hex } from "../src/bytes.ts";
import { ATTEMPT_RESTART_LIMIT, openAttemptStore } from "../src/harness.ts";
import {
  JUDGE_TOOL_NAMES,
  VERDICT_TOOL,
  createJudge,
} from "../src/judge.ts";
import type { Judge, JudgeEvidence } from "../src/judge.ts";
import {
  JUDGE_MODEL_VARIABLE,
  JUDGE_PROVIDER_VARIABLE,
  createJudgeSeat,
} from "../src/judgeDriver.ts";
import type { JudgeSeat } from "../src/pipeline.ts";
import type { CheckReceipt, DiffEvidence } from "../src/guards.ts";
import type { Result, Ticket } from "../src/schema.ts";

// --- The evidence one judgement is handed ---

const PATCH = [
  "diff --git a/src/greeting.ts b/src/greeting.ts",
  "--- a/src/greeting.ts",
  "+++ b/src/greeting.ts",
  "+export const greet = (name: string): string => `hello ${name}`;",
  "",
].join("\n");

const TICKET: Ticket = {
  id: "ticket-1",
  title: "Add a greeting function",
  objective: "Expose greet(name) in the public API.",
  testIntent: "greet returns a greeting for a name.",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 120_000 },
};

const DIFF: DiffEvidence = {
  patch: PATCH,
  sha256: sha256Hex(PATCH),
  files: ["src/greeting.ts"],
};

const RECEIPT: CheckReceipt = {
  argv: ["npm", "test"],
  cwd: ".",
  startedAt: "2026-01-01T00:00:00.000Z",
  durationMs: 1234,
  outcome: { kind: "exit", code: 0 },
  stdout: "RECEIPT-STDOUT: 119 tests pass",
  stderr: "",
};

const EVIDENCE: JudgeEvidence = { ticket: TICKET, diff: DIFF, receipts: [RECEIPT] };

/** The document a judge answers with when nothing is open. */
const VERIFIED = {
  schemaVersion: 1,
  verdict: "verified",
  summary: "the diff does what the ticket asks and the checks hold",
  findings: [],
};

/** The document a judge answers with when a finding points outside the diff. */
const OUTSIDE = {
  schemaVersion: 1,
  verdict: "partial",
  summary: "the change works and one file was never touched",
  findings: [
    { area: "scope", path: "src/untouched.ts", message: "the diff does not touch this file" },
  ],
};

/** What the judge's answer text is: the driver reports it verbatim. */
const ANSWER = "JUDGE-ANSWER";

// --- The model client, as a recording double over the faux provider ---

interface RecordingModel {
  readonly models: Models;
  /** The pair the provider registered, which the judge's environment must name. */
  readonly provider: string;
  readonly modelId: string;
  /** Every request the Harness sent, in order, as the client received it. */
  readonly requests: (readonly Message[])[];
  answer(content: readonly FauxContentBlock[], options?: Parameters<typeof fauxAssistantMessage>[1]): void;
}

function recordingModel(): RecordingModel {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  const provider = faux.provider.id;
  const modelId = faux.getModel().id;
  const requests: Message[][] = [];
  return {
    models,
    provider,
    modelId,
    requests,
    answer(content, options) {
      faux.appendResponses([
        (context) => {
          requests.push([...context.messages]);
          return fauxAssistantMessage([...content], options);
        },
      ]);
    },
  };
}

/** The environment that names the pair the client holds for the judge, and nothing else. */
function judgeEnvironment(model: RecordingModel): Readonly<Record<string, string>> {
  return {
    [JUDGE_PROVIDER_VARIABLE]: model.provider,
    [JUDGE_MODEL_VARIABLE]: model.modelId,
  };
}

/** The text one request carried, flattened, so a leaked transcript is visible. */
function textOf(messages: readonly Message[]): string {
  const texts: string[] = [];
  for (const message of messages) {
    if (typeof message.content === "string") {
      texts.push(message.content);
      continue;
    }
    for (const block of message.content) {
      if (block.type === "text") texts.push(block.text);
    }
  }
  return texts.join("\n");
}

/** The tools one request declared to the model, in the order it declared them. */
function declaredTools(messages: readonly Message[]): string[] {
  return messages
    .flatMap((message) => (message.role === "system" ? (message.toolsAdded ?? []) : []))
    .map((tool) => tool.name);
}

/** The text one entry carried, flattened, so a transcript read back from disk is visible. */
function textOfEntries(items: readonly EntryRecord[]): string {
  const texts: string[] = [];
  for (const entry of items) {
    if (typeof entry.model === "string") {
      texts.push(entry.model);
      continue;
    }
    for (const message of entry.model ?? []) {
      if (typeof message.content === "string") {
        texts.push(message.content);
        continue;
      }
      for (const block of message.content) {
        if (block.type === "text") texts.push(block.text);
      }
    }
  }
  return texts.join("\n");
}

// --- The workspace one judgement reads, and the run's store beside it ---

interface Workspace {
  readonly root: string;
  readonly store: string;
}

async function workspace(context: TestContext): Promise<Workspace> {
  const created = await mkdtemp(join(tmpdir(), "atelier-judge-driver-"));
  context.after(async () => {
    await rm(created, { recursive: true, force: true });
  });
  const root = join(created, "workspace");
  await mkdir(join(root, "src"), { recursive: true });
  await writeFile(join(root, "src/greeting.ts"), "export const greeting = 1;\n", "utf8");
  await writeFile(join(root, "src/index.ts"), "export const index = 1;\n", "utf8");
  return { root: await realpath(root), store: join(created, "store.sqlite") };
}

/** How often one judgement may be cut off: named here, never inherited from a default. */
const JUDGE_RESTART_LIMIT = 4;

/** The seat one judgement is consulted through, or a failed case. */
function seatFor(
  model: RecordingModel,
  fixture: Workspace,
  restartLimit: number = JUDGE_RESTART_LIMIT,
): JudgeSeat {
  const built: Result<JudgeSeat> = createJudgeSeat({
    environment: judgeEnvironment(model),
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit,
  });
  assert.equal(built.ok, true, "a judge configured with a pair the client holds yields a seat");
  if (!built.ok) throw new Error("the seat is built for a configured judge");
  return built.value;
}

/** The judge of one judgement, consulted through the seat the shell built. */
function judgeFor(seat: JudgeSeat, fixture: Workspace): Judge {
  const constructed = createJudge({
    recheck: "passed",
    evidence: EVIDENCE,
    setup: { model: seat.model, workspace: fixture.root },
    driver: seat.driver,
  });
  assert.equal(constructed.ok, true, "a judge is constructed over a passed recheck");
  if (!constructed.ok) throw new Error("the judge is constructed");
  return constructed.value;
}

// --- Behaviour 2: one conversation per judgement, over the run's store ---

test("a judgement runs in a conversation of its own over the run's store, with the judge's surface and nothing else, and the verdict it emits reaches the caller", async (context) => {
  // The names are the shell's contract: a caller configures the judge by naming
  // these two variables, so the test names them as the documentation does.
  assert.equal(JUDGE_PROVIDER_VARIABLE, "ATELIER_JUDGE_PROVIDER");
  assert.equal(JUDGE_MODEL_VARIABLE, "ATELIER_JUDGE_MODEL");

  const fixture = await workspace(context);
  const model = recordingModel();
  const judge = judgeFor(seatFor(model, fixture), fixture);

  model.answer([fauxToolCall(VERDICT_TOOL, VERIFIED)], { stopReason: "toolUse" });
  model.answer([fauxText(ANSWER)]);
  const report = await judge.consult();

  assert.equal(
    judge.verdict(),
    "verified",
    "the verdict the action validated in the conversation reaches the caller",
  );
  assert.equal(report.answer, ANSWER, "the answer comes back verbatim");
  assert.notEqual(report.consultation, "", "the consultation is named by the conversation it ran in");

  const request = textOf(model.requests[0] ?? []);
  assert.ok(request.includes(PATCH), "the judge is handed the final diff, verbatim");
  assert.ok(
    request.includes(RECEIPT.stdout),
    "the judge is handed the receipts the checks produced",
  );
  assert.deepEqual(
    declaredTools(model.requests[0] ?? []),
    [...JUDGE_TOOL_NAMES],
    "the model is offered exactly the judge's closed surface",
  );

  const file = await stat(fixture.store).catch(() => undefined);
  assert.notEqual(
    file,
    undefined,
    "the judgement is recorded in a real file under the throwaway directory, not in memory",
  );
  assert.ok(
    (file?.size ?? 0) > 0,
    "the file the run keeps holds what the judgement committed",
  );

  const store = await openAttemptStore(fixture.store);
  try {
    const harness = await Harness.open(
      store.storage,
      { models: model.models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      const conversation = await harness.conversation(
        Number(report.consultation) as ConversationId,
        BACKGROUND_CONTEXT,
      );
      assert.notEqual(
        conversation,
        undefined,
        "an auditor reopening the store finds the conversation the judgement ran in",
      );
      if (conversation === undefined) return;
      const page = await conversation.entries(
        { order: "ascending" },
        100,
        undefined,
        BACKGROUND_CONTEXT,
      );
      const transcript = textOfEntries(page.items);
      assert.ok(
        transcript.includes(PATCH),
        "the recorded conversation still holds the evidence the judge was handed",
      );
      assert.ok(
        transcript.includes(ANSWER),
        "the recorded conversation still holds the answer the judge produced",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }
});

test("a verdict the document refuses reaches the caller as no verdict, and a pair the environment does not name yields no seat", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const judge = judgeFor(seatFor(model, fixture), fixture);

  model.answer([fauxToolCall(VERDICT_TOOL, OUTSIDE)], { stopReason: "toolUse" });
  model.answer([fauxText(ANSWER)]);
  const report = await judge.consult();

  assert.equal(
    judge.verdict(),
    null,
    "a document whose finding points outside the diff records no verdict, so the phase stays at verdict",
  );
  assert.equal(report.answer, ANSWER, "the model's answer still comes back verbatim");

  const unconfigured = createJudgeSeat({
    environment: {},
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
  });
  assert.equal(
    unconfigured.ok,
    false,
    "a judge whose pair is not configured yields no seat, so no conversation is opened",
  );
  if (unconfigured.ok) return;
  assert.equal(unconfigured.error[0]?.code, "MODEL_UNAVAILABLE");
  assert.match(
    unconfigured.error[0]?.detail ?? "",
    new RegExp(`${JUDGE_PROVIDER_VARIABLE} and ${JUDGE_MODEL_VARIABLE}`),
    "the refusal names the two variables that are unset",
  );
});

// --- Behaviour 3: the judge's restart limit is explicit, and it is on record ---

test("the restart limit the judge's harness is configured with is the one the run records", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const judge = judgeFor(seatFor(model, fixture, JUDGE_RESTART_LIMIT), fixture);

  model.answer([fauxToolCall(VERDICT_TOOL, VERIFIED)], { stopReason: "toolUse" });
  model.answer([fauxText(ANSWER)]);
  const report = await judge.consult();

  const store = await openAttemptStore(fixture.store);
  try {
    const harness = await Harness.open(
      store.storage,
      { models: model.models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      const recorded = await harness.snapshot(
        ATTEMPT_RESTART_LIMIT,
        Number(report.consultation) as ConversationId,
        BACKGROUND_CONTEXT,
      );
      assert.notEqual(
        recorded,
        undefined,
        "the judgement's conversation records the restart limit that governed it",
      );
      assert.equal(
        recorded?.restartLimit,
        JUDGE_RESTART_LIMIT,
        "the limit on record is the one the judge's harness was configured with, not a default of its own",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }
});
