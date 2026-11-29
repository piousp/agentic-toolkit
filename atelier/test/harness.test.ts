/**
 * The real attempt driver, observed without a model provider and without the
 * network.
 *
 * Two seams are injected and nothing else is replaced: the model client, which
 * answers from a script and records every request it was handed, and the opener
 * that builds one attempt's Harness, which a recording function wraps so the
 * Harness the driver built can be inspected. Everything under test is the real
 * driver over a real Harness.
 *
 * The store is not a seam. Every case runs the driver over a real SQLite file in
 * a throwaway directory, because the subject here is that the attempt's
 * conversation outlives the process that opened it.
 */

import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, realpath, rm, stat } from "node:fs/promises";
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
import type {
  AgentChange,
  ConversationId,
  EntryRecord,
  ToolRegistration,
} from "@earendil-works/pi-durable";
import { createBashTool } from "@earendil-works/pi-durable/tools";

import {
  WORKER_MODEL_VARIABLE,
  WORKER_PROVIDER_VARIABLE,
  WorkerRefused,
  createWorkerTools,
} from "../src/agents.ts";
import type { AttemptDriver, WorkerScope } from "../src/agents.ts";
import {
  ATTEMPT_RESTART_LIMIT,
  createHarnessDriver,
  openAttemptStore,
} from "../src/harness.ts";
import type { AttemptSetup, HarnessOpener } from "../src/harness.ts";
import type { Result } from "../src/schema.ts";

// --- The model client, as a recording double ---

/** The restart limit every case configures the driver with: named here, never inherited from a default. */
const CONFIGURED_RESTART_LIMIT = 3;

/**
 * A model client that answers from a script and keeps every request the Harness
 * handed it. The answers are built in-process, so no provider is contacted and
 * nothing depends on a credential.
 */
interface RecordingModel {
  readonly models: Models;
  /** The pair the provider registered, which the worker's environment must name. */
  readonly provider: string;
  readonly modelId: string;
  /** Every request the Harness sent, in order, as the client received it. */
  readonly requests: (readonly Message[])[];
  /** Queue one answer for the next request, and how that answer ends. */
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

/** The environment that names the pair the client holds, and nothing else. */
function workerEnvironment(model: RecordingModel): Readonly<Record<string, string>> {
  return {
    [WORKER_PROVIDER_VARIABLE]: model.provider,
    [WORKER_MODEL_VARIABLE]: model.modelId,
  };
}

/** The text one request carried, flattened, so a transcript leak is visible. */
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

// --- The workspace one attempt runs in ---

/**
 * A workspace on disk, canonical, so a path comparison names the file written,
 * and the run's store beside it, on the same throwaway directory.
 */
interface Workspace {
  readonly root: string;
  /** The file the run keeps its durable state in: host tables and the package's. */
  readonly store: string;
}

async function workspace(context: TestContext): Promise<Workspace> {
  const created = await mkdtemp(join(tmpdir(), "atelier-harness-"));
  context.after(async () => {
    await rm(created, { recursive: true, force: true });
  });
  const root = join(created, "workspace");
  await mkdir(root);
  return { root: await realpath(root), store: join(created, "store.sqlite") };
}

/** The one entry these cases approve, read only where the scope says so. */
const NOTE = "note.txt";

const scopeOf = (fixture: Workspace): WorkerScope => ({
  workspace: fixture.root,
  readablePaths: [NOTE],
  writablePaths: [NOTE],
});

/**
 * The change one attempt is opened with, as `runAttempt` builds it, except for
 * the pair: it names one the client does not hold, so an answer proves the
 * driver resolved its own from the environment.
 */
function agentChange(fixture: Workspace): AgentChange {
  return {
    model: { provider: "pair-from-the-change", modelId: "pair-from-the-change" },
    tools: createWorkerTools(scopeOf(fixture)),
    instructions: "work inside the workspace",
    cwd: fixture.root,
  };
}

// --- The seam that opens one attempt's Harness ---

/** What the driver asked for, and the Harnesses it built. */
interface Observed {
  readonly setups: AttemptSetup[];
  readonly opened: Harness[];
}

const observing = (): Observed => ({ setups: [], opened: [] });

/**
 * A real Harness over the storage the driver opened, recorded before it is
 * handed over, so what the driver asked for and what it built stay observable
 * without replacing either.
 */
const recordingOpener =
  (observed: Observed): HarnessOpener =>
  async (setup, context) => {
    const harness = await Harness.open(setup.storage, setup.options, context);
    observed.setups.push(setup);
    observed.opened.push(harness);
    return harness;
  };

/**
 * A driver for a configured worker, or a failed case. The restart limit is always
 * one the case names, since the driver has no default of its own.
 */
function driverFor(
  model: RecordingModel,
  fixture: Workspace,
  open: HarnessOpener | undefined = undefined,
  restartLimit: number = CONFIGURED_RESTART_LIMIT,
): AttemptDriver {
  const built: Result<AttemptDriver> = createHarnessDriver({
    environment: workerEnvironment(model),
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit,
    ...(open === undefined ? {} : { open }),
  });
  assert.equal(
    built.ok,
    true,
    "a worker configured with a pair the client holds yields a driver",
  );
  if (!built.ok) throw new Error("the driver is built for a configured worker");
  return built.value;
}

// --- Behaviour 1: one conversation per attempt, inside the workspace ---

const FIRST_ANSWER = "FIRST-ATTEMPT-ANSWER";
const SECOND_ANSWER = "SECOND-ATTEMPT-ANSWER";
const FIRST_WRITE = "written by the first attempt\n";
const SECOND_WRITE = "written by the second attempt\n";

test("each attempt runs in a conversation of its own, with the workspace as every tool call's environment", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const driver = driverFor(model, fixture, recordingOpener(observed));

  model.answer([fauxToolCall("write", { path: NOTE, content: FIRST_WRITE })], {
    stopReason: "toolUse",
  });
  model.answer([fauxText(FIRST_ANSWER)]);
  const first = await driver.open(agentChange(fixture));
  const firstAnswer = await first.ask("# Attempt 1");

  assert.equal(
    firstAnswer,
    FIRST_ANSWER,
    "the attempt's answer is the text the model produced, verbatim",
  );
  assert.equal(
    await readFile(join(fixture.root, NOTE), "utf8"),
    FIRST_WRITE,
    "a workspace-relative tool path reached the workspace, so the tool call's environment was built there",
  );

  model.answer([fauxToolCall("write", { path: NOTE, content: SECOND_WRITE })], {
    stopReason: "toolUse",
  });
  model.answer([fauxText(SECOND_ANSWER)]);
  const second = await driver.open(agentChange(fixture));
  const secondAnswer = await second.ask("# Attempt 2");

  assert.equal(secondAnswer, SECOND_ANSWER);
  assert.equal(
    await readFile(join(fixture.root, NOTE), "utf8"),
    SECOND_WRITE,
    "the second attempt's tool call ran in the workspace too",
  );
  assert.notEqual(
    second.id,
    first.id,
    "the second attempt runs in a conversation of its own, which no later attempt reuses",
  );
  assert.equal(observed.opened.length, 2, "one Harness is opened per attempt");
  assert.deepEqual(
    observed.setups.map((setup) => setup.agent.model),
    [
      { provider: model.provider, modelId: model.modelId },
      { provider: model.provider, modelId: model.modelId },
    ],
    "the pair comes from the environment, not from the change",
  );
  const secondAttempt = model.requests.slice(2);
  assert.ok(
    textOf(secondAttempt[0] ?? []).includes("# Attempt 2"),
    "the second attempt's request carries the second attempt",
  );
  assert.equal(
    textOf(secondAttempt[0] ?? []).includes("# Attempt 1"),
    false,
    "the second attempt's request carries none of the first attempt's transcript",
  );

  const unconfigured = createHarnessDriver({
    environment: {},
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: CONFIGURED_RESTART_LIMIT,
  });
  assert.equal(
    unconfigured.ok,
    false,
    "a worker whose pair is not configured is refused before any attempt is admitted",
  );
  if (unconfigured.ok) return;
  assert.equal(unconfigured.error[0]?.code, "MODEL_UNAVAILABLE");
});

// --- Behaviour 2: the closed surface, and nothing else ---

test("the harness the driver builds is configured with the closed surface and nothing else", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const driver = driverFor(model, fixture, recordingOpener(observed));

  model.answer([fauxText("AN-ANSWER")]);
  const attempt = await driver.open(agentChange(fixture));

  const configured = observed.setups[0]?.agent.tools;
  assert.ok(
    Array.isArray(configured),
    "the attempt's agent is given its tools as an explicit list, so nothing is inherited by default",
  );
  assert.deepEqual(
    (configured as readonly ToolRegistration[]).map((tool) => tool.name),
    ["read", "write", "edit"],
    "the harness the driver built is configured with exactly the worker's three tools",
  );

  assert.equal(await attempt.ask("# Attempt 1"), "AN-ANSWER");
  const offered = declaredTools(model.requests[0] ?? []);
  assert.deepEqual(
    offered,
    ["read", "write", "edit"],
    "the model client is handed the closed surface, so the shell and the store stay out of reach",
  );
  for (const capability of ["bash", "codemode", "mcp", "subagent", "exec"]) {
    assert.equal(
      offered.some((name) => name.toLowerCase().includes(capability)),
      false,
      `the model client is never handed ${capability}`,
    );
  }

  const refused = driver.open({
    ...agentChange(fixture),
    tools: [...createWorkerTools(scopeOf(fixture)), createBashTool()],
  });
  await assert.rejects(
    () => refused,
    (error: unknown) => error instanceof WorkerRefused && error.code === "TOOL_REFUSED",
    "a surface that names a shell is refused before any model is offered it",
  );
  assert.equal(observed.opened.length, 1, "a refused surface opens no Harness at all");
});

// --- Behaviour 3: the attempt conversation lives in the run's store ---

const SURVIVING_QUESTION = "# Attempt 1";
const SURVIVING_ANSWER = "AN-ANSWER-THAT-OUTLIVES-THE-PROCESS";

test("the attempt's conversation lives in the run's store and is found, transcript intact, after everything is closed", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const driver = driverFor(model, fixture);

  model.answer([fauxText(SURVIVING_ANSWER)]);
  const attempt = await driver.open(agentChange(fixture));
  assert.equal(
    await attempt.ask(SURVIVING_QUESTION),
    SURVIVING_ANSWER,
    "the attempt answers through the driver",
  );

  const file = await stat(fixture.store).catch(() => undefined);
  assert.notEqual(
    file,
    undefined,
    "the attempt's conversation is in a real file under the throwaway directory, not in memory",
  );
  assert.ok(
    (file?.size ?? 0) > 0,
    "the file the run keeps holds what the attempt committed",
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
        Number(attempt.id) as ConversationId,
        BACKGROUND_CONTEXT,
      );
      assert.notEqual(
        conversation,
        undefined,
        "reopening the store finds the conversation the attempt ran in",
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
        transcript.includes(SURVIVING_QUESTION),
        "the reopened transcript still holds the question the attempt was asked",
      );
      assert.ok(
        transcript.includes(SURVIVING_ANSWER),
        "the reopened transcript still holds the answer the attempt produced",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }
});

// --- Behaviour 4: the restart limit is the package's, and it is on record ---

test("the restart limit the harness is configured with is the one the run records, and a task cut off at it ends the attempt with that code", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const driver = driverFor(model, fixture, undefined, CONFIGURED_RESTART_LIMIT);

  model.answer([fauxText("AN-ANSWER")]);
  const attempt = await driver.open(agentChange(fixture));
  assert.equal(await attempt.ask("# Attempt 1"), "AN-ANSWER");

  const store = await openAttemptStore(fixture.store);
  try {
    const conversations = await store.storage.scanConversations(
      {},
      10,
      undefined,
      BACKGROUND_CONTEXT,
    );
    const stored = conversations.items[0];
    assert.notEqual(stored, undefined, "the store holds the attempt's conversation");
    if (stored === undefined) return;
    const harness = await Harness.open(
      store.storage,
      { models: model.models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      const recorded = await harness.snapshot(
        ATTEMPT_RESTART_LIMIT,
        stored.id,
        BACKGROUND_CONTEXT,
      );
      assert.notEqual(recorded, undefined, "the run records the restart limit it was opened with");
      assert.equal(
        recorded?.restartLimit,
        CONFIGURED_RESTART_LIMIT,
        "the limit on record is the one the harness was configured with, not a default of its own",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }

  const closed: string[] = [];
  const exhausted = driverFor(
    model,
    fixture,
    exhaustedHarness("restart_limit", closed),
    CONFIGURED_RESTART_LIMIT,
  );
  const lost = await exhausted.open(agentChange(fixture));
  await assert.rejects(
    () => lost.ask("# Attempt 2"),
    (error: unknown) =>
      error instanceof WorkerRefused && error.code === "RESTART_LIMIT_REACHED",
    "a task cut off at the limit surfaces as the closed code, never as an answer",
  );
});

// --- Behaviour 5: an interruption is not an answer ---

/**
 * A Harness double: the task it was handed never completed, and it reports why.
 * It records that it was closed, so a leaked session is visible.
 */
function exhaustedHarness(reason: string, closed: string[]): HarnessOpener {
  return async () => {
    const conversation = {
      submit: async () => ({ wait: async () => ({ status: "unanswered", reason }) }),
    };
    return {
      createConversation: async () => conversation,
      close: async () => {
        closed.push(reason);
      },
    } as unknown as Harness;
  };
}

test("an attempt whose task never completed yields the interruption the runtime records, never an answer", async (context) => {
  const model = recordingModel();
  const fixture = await workspace(context);
  const closed: string[] = [];
  const answers: string[] = [];
  const outcomes: unknown[] = [];
  const reasons = ["restart_limit", "nothing_to_answer"];
  for (const reason of reasons) {
    const driver = driverFor(model, fixture, exhaustedHarness(reason, closed));
    const attempt = await driver.open(agentChange(fixture));
    try {
      answers.push(await attempt.ask(`# Attempt (${reason})`));
    } catch (error) {
      outcomes.push(error);
    }
  }

  assert.deepEqual(answers, [], "no answer text reaches the caller");
  assert.equal(outcomes.length, reasons.length, "every exhausted task ends the attempt");
  for (const [index, outcome] of outcomes.entries()) {
    assert.ok(
      outcome instanceof WorkerRefused,
      "the driver ends the attempt with a domain rejection, not a bare failure",
    );
    assert.equal(
      outcome.code,
      "RESTART_LIMIT_REACHED",
      "the attempt ends with the code the runtime already records for an attempt that never answered",
    );
    assert.match(
      outcome.message,
      new RegExp(reasons[index] ?? ""),
      "the harness's own reason travels verbatim, so nothing it reported is lost",
    );
  }
  assert.deepEqual(closed, reasons, "each attempt's Harness is closed, so no session outlives it");
  assert.equal(
    model.requests.length,
    0,
    "no model request is made, so no answer can be invented",
  );
});

// --- Behaviour 6: a resume continues the conversation the attempt was admitted in ---

const INTERRUPTED_QUESTION = "# Attempt 1";
const INTERRUPTED_REASON = "no answer was committed";
const RESUMED_ANSWER = "AN-ANSWER-AFTER-THE-INTERRUPTION";
/** The follow-up turn: it names no text of the question, so a replay of that question stays visible. */
const FOLLOW_UP = "# Resume of the interrupted attempt";

test("a resume reopens the conversation the interrupted attempt was admitted in, keeps its transcript, and sends the model only the follow-up turn", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();

  // The first process opens the attempt and asks; the client fails the turn, so
  // nothing settles and no answer is recorded anywhere. Everything it opened is
  // closed by the refusal.
  model.answer([], { stopReason: "error", errorMessage: INTERRUPTED_REASON });
  const interrupted = driverFor(model, fixture);
  const attempt = await interrupted.open(agentChange(fixture));
  await assert.rejects(
    () => attempt.ask(INTERRUPTED_QUESTION),
    (error: unknown) => error instanceof WorkerRefused && error.code === "RESTART_LIMIT_REACHED",
    "an attempt whose turn never settled ends with the interruption, not with an answer",
  );

  // A second process resumes over the same store, from a driver instance of its own.
  model.answer([fauxText(RESUMED_ANSWER)]);
  const resuming = driverFor(model, fixture);
  assert.equal(
    typeof resuming.reopen,
    "function",
    "a driver attaches to the conversation an admitted attempt left behind instead of opening a fresh one",
  );
  const reopen = resuming.reopen;
  if (reopen === undefined) return;
  const resumed = await reopen(attempt.id, agentChange(fixture));
  assert.equal(
    await resumed.ask(FOLLOW_UP),
    RESUMED_ANSWER,
    "the follow-up is answered in the reopened conversation",
  );

  assert.equal(
    resumed.id,
    attempt.id,
    "the resumed attempt answers in the conversation the interrupted one was admitted in",
  );
  assert.equal(
    model.requests.length,
    2,
    "the model is asked twice: the interrupted turn, and the follow-up",
  );
  const followUp = textOf(model.requests[1] ?? []);
  assert.ok(followUp.includes(FOLLOW_UP), "the model receives the follow-up turn the resume sent");
  assert.equal(
    followUp.split(INTERRUPTED_QUESTION).length - 1,
    1,
    "the model receives only the new turn: the question the interrupted attempt was asked is not sent again",
  );

  const store = await openAttemptStore(fixture.store);
  try {
    const conversations = await store.storage.scanConversations(
      {},
      10,
      undefined,
      BACKGROUND_CONTEXT,
    );
    assert.equal(conversations.items.length, 1, "resuming creates no second conversation");
    const harness = await Harness.open(
      store.storage,
      { models: model.models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      const found = await harness.conversation(
        Number(resumed.id) as ConversationId,
        BACKGROUND_CONTEXT,
      );
      assert.notEqual(found, undefined, "the store holds the conversation the resume answered in");
      if (found === undefined) return;
      const page = await found.entries({ order: "ascending" }, 100, undefined, BACKGROUND_CONTEXT);
      const transcript = textOfEntries(page.items);
      assert.ok(
        transcript.includes(INTERRUPTED_QUESTION),
        "the transcript still holds what was said before the interruption",
      );
      assert.ok(
        transcript.includes(RESUMED_ANSWER),
        "the transcript holds the answer the resume produced",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }
});
