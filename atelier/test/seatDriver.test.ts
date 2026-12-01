/**
 * The seat driver, observed without a model provider and without the network.
 *
 * Two seams are injected and nothing else is replaced: the model client, which
 * answers from a script and records every request it was handed, and the opener
 * that builds one conversation's Harness, which a recording function wraps so the
 * Harness the driver built can be inspected. Everything under test is the real
 * driver over a real Harness.
 *
 * The store is not a seam. Every case runs the driver over a real SQLite file in
 * a throwaway directory, because the subject here is that the seat's conversation
 * and the limit that governed it stay readable in the run's store.
 */

import assert from "node:assert/strict";
import { mkdir, mkdtemp, realpath, rm, writeFile } from "node:fs/promises";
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
import type { FauxContentBlock, Message, Models } from "@earendil-works/pi-ai";
import { Harness, createRegistry, defineTool } from "@earendil-works/pi-durable";
import type { AgentChange, ToolRegistration } from "@earendil-works/pi-durable";
import {
  createBashTool,
  createEditTool,
  createReadTool,
  createWriteTool,
} from "@earendil-works/pi-durable/tools";

import { WorkerRefused } from "../src/agents.ts";
import { ATTEMPT_RESTART_LIMIT, openAttemptStore } from "../src/harness.ts";
import type { AttemptSetup, HarnessOpener } from "../src/harness.ts";
import { createSeatDriver } from "../src/seatDriver.ts";
import type { SeatDriver } from "../src/seatDriver.ts";
import { SEAT_EXTENSION, SEAT_TOOL_NAMES, createSearchTools } from "../src/seats.ts";
import type { SeatAnswerToolName, SeatReadScope } from "../src/seats.ts";
import type { Result } from "../src/schema.ts";

// --- The model client, as a recording double ---

/** The seat these cases staff, named as its configuration variables name it. */
const SEAT = "ATELIER_REVIEWER";

/** The restart limit every case configures the driver with: named here, never inherited from a default. */
const REVIEWER_RESTART_LIMIT = 2;

/**
 * A model client that answers from a script and keeps every request the Harness
 * handed it. The answers are built in-process, so no provider is contacted and
 * nothing depends on a credential.
 */
interface RecordingModel {
  readonly models: Models;
  /** The pair the provider registered, which the seat's environment must name. */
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

/** The environment that names the pair the client holds for this seat, and nothing else. */
function seatEnvironment(model: RecordingModel): Readonly<Record<string, string>> {
  return {
    [`${SEAT}_PROVIDER`]: model.provider,
    [`${SEAT}_MODEL`]: model.modelId,
  };
}

/**
 * The prompt sections one request declared, flattened, so an instruction that
 * never arrived is visible. The durable prompt carries a system prompt as named
 * sections a request patches, so the section text is where the instructions are
 * read from.
 */
function declaredSections(messages: readonly Message[]): string[] {
  const sections: Record<string, string | null> = {};
  for (const message of messages) {
    if (message.role !== "system") continue;
    for (const [key, value] of Object.entries(message.sections ?? {})) {
      sections[key] = value;
    }
  }
  return Object.values(sections).filter((text): text is string => text !== null);
}

/** The tools one request declared to the model, in the order it declared them. */
function declaredTools(messages: readonly Message[]): string[] {
  return messages
    .flatMap((message) => (message.role === "system" ? (message.toolsAdded ?? []) : []))
    .map((tool) => tool.name);
}

// --- The workspace one seat runs in ---

/**
 * A workspace on disk, canonical, so a path comparison names the file written,
 * the run's store beside it, and a second directory that stands for a root the
 * seat was not configured with.
 */
interface Workspace {
  readonly root: string;
  readonly store: string;
  readonly elsewhere: string;
}

/** The one entry these cases approve, and the directory beside it. */
const NOTE = "note.txt";
const REVIEW = "review";

async function workspace(context: TestContext): Promise<Workspace> {
  const created = await mkdtemp(join(tmpdir(), "atelier-seat-driver-"));
  context.after(async () => {
    await rm(created, { recursive: true, force: true });
  });
  const root = join(created, "workspace");
  await mkdir(join(root, REVIEW), { recursive: true });
  await writeFile(join(root, NOTE), "the note a seat may read\n", "utf8");
  const elsewhere = join(created, "elsewhere");
  await mkdir(elsewhere);
  return {
    root: await realpath(root),
    store: join(created, "store.sqlite"),
    elsewhere: await realpath(elsewhere),
  };
}

/** What a seat may read here, as the attempt policy would approve it. */
const scopeOf = (fixture: Workspace): SeatReadScope => ({
  workspace: fixture.root,
  readablePaths: [NOTE, REVIEW],
});

/** The files a seat is offered, as the durable package publishes them and as the machine builds them. */
function seatSurface(scope: SeatReadScope): readonly ToolRegistration[] {
  return [createReadTool(), createWriteTool(), createEditTool(), ...createSearchTools(scope)];
}

/** The answer tool a seat that replies through one is offered, as a stand-in for the tool that step builds. */
function deriveTicketTool(): ToolRegistration {
  return defineTool({
    name: "derive_ticket",
    description: "Report the ticket this seat derived from the change it was given.",
    parameters: { type: "object", additionalProperties: false, properties: {} },
    execute: async () => ({ output: [{ type: "text", text: "derived" }] }),
  });
}

/** The laws the instruction text states, kept as one string so a leak of it is assertable. */
const INSTRUCTIONS = "review the change inside the workspace, and change nothing outside it";

/**
 * The change one seat is opened with, as the pipeline would build it, except for
 * the pair and the root: it names a pair the client does not hold and a directory
 * the driver was not configured with, so an answer proves the driver used its own.
 */
function seatChange(fixture: Workspace): AgentChange {
  return {
    model: { provider: "pair-from-the-change", modelId: "pair-from-the-change" },
    tools: seatSurface(scopeOf(fixture)),
    instructions: INSTRUCTIONS,
    cwd: fixture.elsewhere,
  };
}

// --- The seam that opens one conversation's Harness ---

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
 * A driver for a configured seat, or a failed case. The restart limit is always
 * one the case names, since the driver has no default of its own.
 */
function driverFor(
  model: RecordingModel,
  fixture: Workspace,
  open: HarnessOpener | undefined = undefined,
  answerTool: SeatAnswerToolName | undefined = undefined,
): SeatDriver {
  const built: Result<SeatDriver> = createSeatDriver({
    seat: SEAT,
    environment: seatEnvironment(model),
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: REVIEWER_RESTART_LIMIT,
    ...(open === undefined ? {} : { open }),
    ...(answerTool === undefined ? {} : { answerTool }),
  });
  assert.equal(built.ok, true, "a seat configured with a pair the client holds yields a driver");
  if (!built.ok) throw new Error("the driver is built for a configured seat");
  return built.value;
}

// --- Behaviour 1: the seat's pair, its root and its surface, never the change's ---

const ANSWER = "SEAT-ANSWER";

/** The one answer tool this build declares, and the answer a seat that uses it reports. */
const ANSWER_TOOL = "derive_ticket";
const ANSWERED = "SEAT-ANSWER-THROUGH-A-TOOL";

test("a seat's conversation runs on the pair its own variables name and in the driver's workspace, with the instructions and the surface the change was given", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const driver = driverFor(model, fixture, recordingOpener(observed));
  const change = seatChange(fixture);

  model.answer([fauxText(ANSWER)]);
  const conversation = await driver.open(change);

  const configured = observed.setups[0]?.agent;
  assert.deepEqual(
    configured?.model,
    { provider: model.provider, modelId: model.modelId },
    "the pair is the seat's, read from its own two variables, and the pair the change names is never used",
  );
  assert.equal(
    configured?.cwd,
    fixture.root,
    "the workspace is the driver's, so the seat's root is the one the driver was configured with",
  );
  assert.notEqual(
    configured?.cwd,
    change.cwd,
    "the root the change carries is replaced instead of trusted",
  );
  assert.equal(
    configured?.instructions,
    INSTRUCTIONS,
    "the instructions the change was given reach the agent untouched",
  );
  assert.deepEqual(
    Array.isArray(configured?.tools)
      ? (configured.tools as readonly ToolRegistration[]).map((tool) => tool.name)
      : null,
    [...SEAT_TOOL_NAMES],
    "the surface the change was given reaches the agent untouched, and it is the closed seat surface",
  );

  assert.equal(
    await conversation.ask("# Review 1"),
    ANSWER,
    "the seat's answer is the text the model produced, verbatim",
  );
  assert.ok(
    declaredSections(model.requests[0] ?? []).some((text) => text.includes(INSTRUCTIONS)),
    "the model's request carries the instructions the change declared",
  );
  assert.deepEqual(
    declaredTools(model.requests[0] ?? []),
    [...SEAT_TOOL_NAMES],
    "the model is offered the seat's closed surface, so no shell and no store is in reach",
  );

  await assert.rejects(
    () =>
      driver.open({
        ...seatChange(fixture),
        tools: [...seatSurface(scopeOf(fixture)), createBashTool()],
      }),
    (error: unknown) => error instanceof WorkerRefused && error.code === "TOOL_REFUSED",
    "a surface that names a shell is refused before any session is opened for it",
  );
  assert.equal(observed.opened.length, 1, "a refused surface opens no Harness at all");

  const answering = observing();
  const answered = driverFor(model, fixture, recordingOpener(answering), ANSWER_TOOL);
  const answerTool = deriveTicketTool();
  const answeredConversation = await answered.open({
    ...seatChange(fixture),
    tools: [...seatSurface(scopeOf(fixture)), answerTool],
  });
  model.answer([fauxText(ANSWERED)]);
  assert.equal(
    await answeredConversation.ask("# Review 2"),
    ANSWERED,
    "the seat answers through the surface it was given, answer tool included",
  );

  const answeredAgent = answering.setups[0]?.agent;
  assert.deepEqual(
    Array.isArray(answeredAgent?.tools)
      ? (answeredAgent.tools as readonly ToolRegistration[]).map((tool) => tool.name)
      : null,
    [...SEAT_TOOL_NAMES, ANSWER_TOOL],
    "a seat that answers through a tool is configured with the seven it was offered, the answer tool after the six",
  );
  assert.deepEqual(
    declaredTools(model.requests[1] ?? []),
    [...SEAT_TOOL_NAMES, ANSWER_TOOL],
    "the model is offered the seven, the answer tool last, so the seat can answer through it",
  );
  assert.ok(
    answering.setups[0]?.options.registry.snapshot().extension(SEAT_EXTENSION) !== undefined,
    "the seven are installed as the closed seat extension, and as nothing else",
  );

  const unconfigured = createSeatDriver({
    seat: SEAT,
    environment: {},
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: REVIEWER_RESTART_LIMIT,
  });
  assert.equal(
    unconfigured.ok,
    false,
    "a seat whose pair is not configured yields no driver at all",
  );
  if (unconfigured.ok) return;
  assert.equal(
    unconfigured.error[0]?.code,
    "MODEL_UNAVAILABLE",
    "an unconfigured seat is the model boundary the run is blocked on",
  );
});

// --- Behaviour 2: the limit the conversation was opened with is on record ---

const QUESTION = "# Review 1";
const RECORDED_ANSWER = "A-REVIEWED-ANSWER";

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

const NEVER_SETTLED = "restart_limit";

test("the restart limit the driver was configured with is the one its conversation records, and a task the harness never settled ends the seat with that code and no answer", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const driver = driverFor(model, fixture);

  model.answer([fauxText(RECORDED_ANSWER)]);
  const conversation = await driver.open(seatChange(fixture));
  assert.equal(
    await conversation.ask(QUESTION),
    RECORDED_ANSWER,
    "the seat answers through the driver",
  );

  const store = await openAttemptStore(fixture.store);
  try {
    const conversations = await store.storage.scanConversations(
      {},
      10,
      undefined,
      BACKGROUND_CONTEXT,
    );
    const stored = conversations.items[0];
    assert.notEqual(stored, undefined, "the store holds the seat's conversation");
    if (stored === undefined) return;
    assert.equal(
      String(stored.id),
      conversation.id,
      "the conversation on record is the one the seat answered in",
    );
    const harness = await Harness.open(
      store.storage,
      { models: model.models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      const recorded = await harness.snapshot(ATTEMPT_RESTART_LIMIT, stored.id, BACKGROUND_CONTEXT);
      assert.notEqual(recorded, undefined, "the run records the limit its seat was opened with");
      assert.equal(
        recorded?.restartLimit,
        REVIEWER_RESTART_LIMIT,
        "the limit on record is the one the caller configured, not a default of this module's own",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }

  const closed: string[] = [];
  const unsettled = driverFor(model, fixture, exhaustedHarness(NEVER_SETTLED, closed));
  const lost = await unsettled.open(seatChange(fixture));
  await assert.rejects(
    () => lost.ask("# Review 2"),
    (error: unknown) =>
      error instanceof WorkerRefused &&
      error.code === "RESTART_LIMIT_REACHED" &&
      new RegExp(NEVER_SETTLED).test(error.message),
    "a task the harness never settled ends the seat with the closed code and the harness's own reason",
  );
  assert.deepEqual(
    closed,
    [NEVER_SETTLED],
    "the seat's Harness is closed, so no session outlives the call",
  );
  assert.equal(
    model.requests.length,
    1,
    "no second model request is made, so no answer is invented in the interruption's place",
  );
});
