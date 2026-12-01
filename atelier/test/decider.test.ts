import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import { createModels, fauxAssistantMessage, fauxProvider, fauxText, fauxToolCall } from "@earendil-works/pi-ai";
import type { FauxContentBlock, Message, Models } from "@earendil-works/pi-ai";
import { Harness } from "@earendil-works/pi-durable";
import type { AgentChange, ToolRegistration } from "@earendil-works/pi-durable";

import type { DomainRejectionCode } from "../src/codes.ts";
import {
  DECIDER_SEAT,
  DECIDER_STRONG_SEAT,
  createChatDeciderEngine,
  loadDeciderInstructions,
  parseDecisionDocument,
} from "../src/decider.ts";
import type { ChatDeciderOptions, DeciderDispatch, DeciderEngine } from "../src/decider.ts";
import type { AttemptSetup, HarnessOpener } from "../src/harness.ts";
import { SEAT_TOOL_NAMES } from "../src/seats.ts";
import type { Result } from "../src/schema.ts";

function expectRejected(
  result: Result<unknown>,
  code: DomainRejectionCode,
  label: string,
): void {
  assert.equal(result.ok, false, `${label}: expected rejection with ${code}`);
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.code === code),
    `${label}: expected code ${code}, got ${JSON.stringify(result.error)}`,
  );
}

// --- T32: each member of the decision union is a document ---

test("a verdict document with verified is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "verdict",
      verdict: "verified",
      summary: "every item of the objective holds.",
    }),
    {},
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "verdict",
    verdict: "verified",
    summary: "every item of the objective holds.",
  });
});

test("a verdict document with partial is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "verdict",
      verdict: "partial",
      summary: "one item of the objective holds and one does not.",
    }),
    {},
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "verdict",
    verdict: "partial",
    summary: "one item of the objective holds and one does not.",
  });
});

// --- T33: the boundaries of the verdict and the band ---

test("a failed verdict is not a verdict this seat can give", () => {
  expectRejected(
    parseDecisionDocument(
      JSON.stringify({
        decision: "verdict",
        verdict: "failed",
        summary: "the objective check did not pass.",
      }),
      {},
    ),
    "SCHEMA_UNSUPPORTED",
    "failed verdict",
  );
});

// --- T32: the selection, cycles and escalate members ---

test("a selection document naming offered ids is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "selection",
      selected: ["RF-1", "RF-3"],
      summary: "both candidates meet the published criterion.",
    }),
    { offeredIds: ["RF-1", "RF-2", "RF-3"] },
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "selection",
    selected: ["RF-1", "RF-3"],
    summary: "both candidates meet the published criterion.",
  });
});

// --- T34: a selection is drawn only from the offered set ---

test("a selected id that was not offered is refused", () => {
  expectRejected(
    parseDecisionDocument(
      JSON.stringify({
        decision: "selection",
        selected: ["RF-9"],
        summary: "the ninth candidate meets the published criterion.",
      }),
      { offeredIds: ["RF-1", "RF-2"] },
    ),
    "SCHEMA_UNSUPPORTED",
    "unoffered id",
  );
});

// --- T32 / T33: the cycle count lives inside the offered band ---

test("a cycle count inside the offered band is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "cycles",
      count: 3,
      summary: "the evidence describes three repetitions of the step.",
    }),
    { band: { floor: 1, ceiling: 5 } },
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "cycles",
    count: 3,
    summary: "the evidence describes three repetitions of the step.",
  });
});

test("a cycle count outside the offered band is refused", () => {
  expectRejected(
    parseDecisionDocument(
      JSON.stringify({
        decision: "cycles",
        count: 5,
        summary: "the evidence describes five repetitions of the step.",
      }),
      { band: { floor: 1, ceiling: 3 } },
    ),
    "SCHEMA_UNSUPPORTED",
    "count above the band",
  );
});

// --- T32: an escalation is an answer, with its reason and no summary ---

test("an escalation carries its reason and no summary", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "escalate",
      reason: "the dispatch does not name the criterion the evidence was measured against.",
    }),
    {},
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "escalate",
    reason: "the dispatch does not name the criterion the evidence was measured against.",
  });
});

// --- The decision seat's chat engine, observed without a provider and without the network ---

/** The instructions a case hands the engine when it is not exercising the loader. */
const CHAT_INSTRUCTIONS =
  "You are the decision seat: answer the dispatch as one JSON document and nothing else.";

/** How often one conversation may be cut off: named here, never inherited from a default. */
const CHAT_RESTART_LIMIT = 2;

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
  answer(
    content: readonly FauxContentBlock[],
    options?: Parameters<typeof fauxAssistantMessage>[1],
  ): void;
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

// --- The workspace one decision runs in, and the store it is kept in ---

interface Workspace {
  readonly root: string;
  readonly store: string;
}

async function workspace(context: TestContext): Promise<Workspace> {
  const created = await mkdtemp(join(tmpdir(), "atelier-decider-"));
  context.after(async () => {
    await rm(created, { recursive: true, force: true });
  });
  const root = join(created, "workspace");
  await mkdir(join(root, "src"), { recursive: true });
  await writeFile(join(root, "src/greeting.ts"), "export const greeting = 1;\n", "utf8");
  return { root: await realpath(root), store: join(created, "store.sqlite") };
}

// --- The two pairs a decision may be staffed under ---

/** The pair the client holds for the ordinary seat. */
function ordinaryPair(model: RecordingModel): Readonly<Record<string, string>> {
  return {
    [`${DECIDER_SEAT}_PROVIDER`]: model.provider,
    [`${DECIDER_SEAT}_MODEL`]: model.modelId,
  };
}

/** The pair the client holds for the appeal seat. */
function strongPair(model: RecordingModel): Readonly<Record<string, string>> {
  return {
    [`${DECIDER_STRONG_SEAT}_PROVIDER`]: model.provider,
    [`${DECIDER_STRONG_SEAT}_MODEL`]: model.modelId,
  };
}

/** What one case hands the engine: the prefix, the environment its pair is read from, and the workspace. */
function chatOptions(
  model: RecordingModel,
  fixture: Workspace,
  environment: Readonly<Record<string, string>>,
  seat: string = DECIDER_SEAT,
): ChatDeciderOptions {
  return {
    seat,
    instructions: CHAT_INSTRUCTIONS,
    environment,
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: CHAT_RESTART_LIMIT,
  };
}

// --- T16a-3: each prefix is its own ---

test("a decider's pair is read from its own prefix, and the strong pair never stands in for the ordinary one", async (context) => {
  assert.equal(
    DECIDER_SEAT,
    "ATELIER_DECIDER",
    "the ordinary decision seat's pair is named after this prefix",
  );
  assert.equal(
    DECIDER_STRONG_SEAT,
    "ATELIER_DECIDER_STRONG",
    "the appeal seat's pair is named after this one",
  );

  const fixture = await workspace(context);
  const model = recordingModel();

  const besideStrongOnly = createChatDeciderEngine(
    chatOptions(model, fixture, strongPair(model)),
  );
  assert.equal(
    besideStrongOnly.ok,
    false,
    "a strong pair and no ordinary pair staff no ordinary seat",
  );
  if (besideStrongOnly.ok) return;
  assert.equal(
    besideStrongOnly.error[0]?.code,
    "MODEL_UNAVAILABLE",
    "the seat is refused at its model boundary, before any conversation exists",
  );
  assert.match(
    besideStrongOnly.error[0]?.detail ?? "",
    /ATELIER_DECIDER_PROVIDER/,
    "the refusal names the ordinary variables that are unset instead of reaching for the strong pair",
  );

  for (const [environment, label] of [
    [{ ...strongPair(model), ...ordinaryPair(model) }, "the strong pair is set beside it"],
    [ordinaryPair(model), "the strong pair is unset"],
  ] as const) {
    const built = createChatDeciderEngine(chatOptions(model, fixture, environment));
    assert.equal(
      built.ok,
      true,
      `the ordinary pair staffs the seat whatever the strong pair holds: ${label}`,
    );
    if (!built.ok) return;
    assert.equal(
      built.value.engine,
      "chat",
      `${label}: the engine that answers is the chat engine`,
    );
  }

  const strongWithoutItsOwn = createChatDeciderEngine(
    chatOptions(model, fixture, ordinaryPair(model), DECIDER_STRONG_SEAT),
  );
  assert.equal(
    strongWithoutItsOwn.ok,
    false,
    "the appeal seat reads no other prefix either, so the ordinary pair does not staff it",
  );
  if (strongWithoutItsOwn.ok) return;
  assert.equal(
    strongWithoutItsOwn.error[0]?.code,
    "MODEL_UNAVAILABLE",
    "the appeal seat is refused at its own model boundary",
  );
  assert.match(
    strongWithoutItsOwn.error[0]?.detail ?? "",
    /ATELIER_DECIDER_STRONG_PROVIDER/,
    "and its refusal names its own variables",
  );
});

// --- The seam that opens one conversation's Harness ---

/** The dispatch every case asks the seat to answer, and the scope it offers. */
const DISPATCH: DeciderDispatch = {
  prompt: "# Decision\n\nThe baseline came back green and the diff is the one under discussion.\n",
  scope: {},
};

interface Observed {
  readonly setups: AttemptSetup[];
  readonly opened: Harness[];
}

const observing = (): Observed => ({ setups: [], opened: [] });

const recordingOpener =
  (observed: Observed): HarnessOpener =>
  async (setup, context) => {
    const harness = await Harness.open(setup.storage, setup.options, context);
    observed.setups.push(setup);
    observed.opened.push(harness);
    return harness;
  };

/** The tools the change names, when it names a list of them. */
function toolNames(change: AgentChange | undefined): string[] {
  const tools = change?.tools;
  return Array.isArray(tools) ? (tools as readonly ToolRegistration[]).map((tool) => tool.name) : [];
}

/** The tools one request declared to the model, in the order it declared them. */
function declaredTools(messages: readonly Message[]): string[] {
  return messages
    .flatMap((message) => (message.role === "system" ? (message.toolsAdded ?? []) : []))
    .map((tool) => tool.name);
}

/** What the model was told one of its tool calls did, as the conversation recorded it. */
interface ToolResult {
  readonly name: string;
  readonly text: string;
  readonly isError: boolean;
}

/** The tool results one request carried, in the order the conversation ran them. */
function toolResults(messages: readonly Message[]): ToolResult[] {
  return messages
    .filter((message) => message.role === "toolResult")
    .map((message) => ({
      name: message.toolName,
      text: message.content
        .map((block) => (block.type === "text" ? block.text : ""))
        .join("\n"),
      isError: message.isError,
    }));
}

/** The text one request carried, flattened, so what the seat was told is visible. */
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

/** The chat engine one case is asked through, or a failed case. */
function engineFor(
  model: RecordingModel,
  fixture: Workspace,
  observed: Observed,
): DeciderEngine {
  const built = createChatDeciderEngine({
    ...chatOptions(model, fixture, ordinaryPair(model)),
    open: recordingOpener(observed),
  });
  assert.equal(built.ok, true, "a decider configured with a pair the client holds yields an engine");
  if (!built.ok) throw new Error("the engine is built for a configured decider");
  return built.value;
}

// --- T16a-1: the surface the decider is offered, and what it runs with ---

test("the chat engine is offered the six seat tools and no answer tool, runs with the instructions and the workspace it was handed, and reports itself as the chat engine", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const engine = engineFor(model, fixture, observed);

  assert.equal(
    engine.engine,
    "chat",
    "the engine that produced the decision is named by this build, not by the seat",
  );

  model.answer([
    fauxText(JSON.stringify({ decision: "escalate", reason: "the dispatch names no criterion." })),
  ]);
  await engine.decide(DISPATCH);

  const configured = observed.setups[0]?.agent;
  assert.equal(observed.opened.length, 1, "one conversation is opened for the one dispatch");
  assert.deepEqual(
    toolNames(configured),
    [...SEAT_TOOL_NAMES],
    "the seat is offered the six seat tools and no answer tool",
  );
  assert.deepEqual(
    declaredTools(model.requests[0] ?? []),
    [...SEAT_TOOL_NAMES],
    "the model is offered the same six, so nothing it can call answers in the document's place",
  );
  assert.equal(
    configured?.instructions,
    CHAT_INSTRUCTIONS,
    "the change runs with the instructions the engine was handed",
  );
  assert.ok(
    !CHAT_INSTRUCTIONS.includes(DISPATCH.prompt),
    "the instructions are the seat's contract and not the dispatch text",
  );
  assert.equal(
    configured?.cwd,
    fixture.root,
    "the seat runs in the workspace the engine was handed",
  );
  assert.ok(
    textOf(model.requests[0] ?? []).includes(DISPATCH.prompt.trim()),
    "the dispatch prompt is the question the conversation is asked",
  );
});

// --- T16a-2: the reply is the decision, and prose is no decision ---

test("a verdict reply and an escalation reply are the documents they parse to, and a prose reply is refused with the validator's own code", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const engine = engineFor(model, fixture, observing());

  const verdict = {
    decision: "verdict",
    verdict: "verified",
    summary: "every item of the objective holds.",
  };
  model.answer([fauxText(JSON.stringify(verdict))]);
  const decided = await engine.decide(DISPATCH);
  assert.equal(decided.ok, true, `expected a decision, got ${JSON.stringify(decided)}`);
  if (!decided.ok) return;
  assert.deepEqual(decided.value, verdict, "the seat hands back the document the validator read");

  const escalation = {
    decision: "escalate",
    reason: "the dispatch names no criterion the evidence was measured against.",
  };
  model.answer([fauxText(JSON.stringify(escalation))]);
  const escalated = await engine.decide(DISPATCH);
  assert.equal(escalated.ok, true, `expected an escalation, got ${JSON.stringify(escalated)}`);
  if (!escalated.ok) return;
  assert.deepEqual(escalated.value, escalation, "an escalation is an answer, and it comes back typed");

  model.answer([
    fauxText("Verified: the baseline came back green and the diff is the one under discussion."),
  ]);
  const refused = await engine.decide(DISPATCH);
  expectRejected(refused, "SCHEMA_UNSUPPORTED", "prose reply");
  assert.ok(
    !("decision" in (refused as object)),
    "no decision is invented in the place of the reply the validator refused",
  );
});

// --- T16a-5: the instructions the seat runs with are the published contract ---

test("loadDeciderInstructions hands back the body of the published contract, and that body is the instructions the conversation runs with", async (context) => {
  const instructions = await loadDeciderInstructions((path) => readFile(path, "utf8"));
  assert.equal(
    instructions.ok,
    true,
    `expected the contract's body, got ${JSON.stringify(instructions)}`,
  );
  if (!instructions.ok) return;
  const body = instructions.value;

  assert.ok(
    body.startsWith("You are **chain-decider**"),
    "the body starts at the line the frontmatter block ends before",
  );
  assert.equal(
    body.includes("systemPromptMode: replace"),
    false,
    "the frontmatter block is stripped, so the seat runs with the contract and not with its metadata",
  );
  assert.ok(
    body.includes("## The contract"),
    "the published contract's own sections are the body that comes back",
  );

  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const built = createChatDeciderEngine({
    ...chatOptions(model, fixture, ordinaryPair(model)),
    instructions: body,
    open: recordingOpener(observed),
  });
  assert.equal(built.ok, true, "the engine is built from the contract's body");
  if (!built.ok) return;

  model.answer([
    fauxText(JSON.stringify({ decision: "escalate", reason: "the dispatch names no criterion." })),
  ]);
  await built.value.decide(DISPATCH);

  assert.equal(
    observed.setups[0]?.agent.instructions,
    body,
    "the conversation runs with the body the loader handed back, unrewritten",
  );
  const handed = (model.requests[0] ?? []).flatMap((message) =>
    message.role === "system" ? [message.sections?.["instructions"] ?? ""] : [],
  );
  assert.equal(handed.length, 1, "the leading message carries the one instructions section");
  assert.ok(
    handed[0]?.includes(body),
    "the model is handed that body whole and unrewritten, so the seat runs the published contract",
  );
});

// --- T16a-4: the seat opens no file ---

test("a read inside the decider's conversation is refused with DIFF_OUTSIDE_PATHS, the code the seat surface refuses an unapproved entry with", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const engine = engineFor(model, fixture, observing());

  model.answer([fauxToolCall("read", { path: "src/greeting.ts" })], { stopReason: "toolUse" });
  model.answer([
    fauxText(JSON.stringify({ decision: "escalate", reason: "the path the dispatch names cannot be opened." })),
  ]);
  await engine.decide(DISPATCH);

  const results = toolResults(model.requests[1] ?? []);
  assert.equal(results.length, 1, "the seat called one tool");
  assert.equal(results[0]?.name, "read", "and the tool it called is the read tool");
  assert.equal(results[0]?.isError, true, "the call is refused, so the conversation is told so");
  assert.ok(
    (results[0]?.text ?? "").includes("DIFF_OUTSIDE_PATHS"),
    `the refusal carries the code the seat surface refuses an unapproved entry with, got ${JSON.stringify(results[0]?.text)}`,
  );
  assert.equal(
    (results[0]?.text ?? "").includes("export const greeting"),
    false,
    "no byte of the file reaches the model",
  );
});
