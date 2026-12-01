/**
 * The planner's seat, observed without a provider and without the network.
 *
 * Two seams are injected and nothing else is replaced: the model client, which
 * answers from a script and records every request it was handed, and the opener
 * that builds one conversation's Harness, which a recording function wraps so the
 * change the seat opened can be read back. Everything under test is the real
 * seat over the real driver and a real store.
 *
 * The store is not a seam: every case runs over a real SQLite file in a
 * throwaway directory, so what the seat recorded stays readable beside what the
 * model was told.
 */

import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import {
  createModels,
  fauxAssistantMessage,
  fauxProvider,
  fauxText,
  fauxToolCall,
} from "@earendil-works/pi-ai";
import type { FauxContentBlock, Message, Models } from "@earendil-works/pi-ai";
import { Harness } from "@earendil-works/pi-durable";
import type { AgentChange, ToolExecutionApi, ToolRegistration } from "@earendil-works/pi-durable";
import { NodeExecutionEnv } from "@earendil-works/pi-durable/env/node";

import { WorkerRefused } from "../src/agents.ts";
import type { ExecutionContext } from "../src/agents.ts";
import type { GoalProjection } from "../src/goal.ts";
import type { AttemptSetup, HarnessOpener } from "../src/harness.ts";
import {
  DERIVATION_TOOL,
  PLANNER_INSTRUCTIONS,
  PLANNER_SEAT,
  createPlannerSeat,
  plannerPrompt,
} from "../src/planner.ts";
import type { PlannerInput, PlannerSeat } from "../src/planner.ts";
import { SEAT_TOOL_NAMES } from "../src/seats.ts";
import type { DerivedTicketDoc, Result } from "../src/schema.ts";

// --- The goal one derivation is asked for ---

const GOAL = [
  "# Goal: the greeting function",
  "",
  "Expose greet(name) in the public API, and prove it with the suite.",
  "",
  "```json projection",
  JSON.stringify(
    {
      areaScope: ["src", "test"],
      check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
    },
    null,
    2,
  ),
  "```",
  "",
].join("\n");

const PROJECTION: GoalProjection = {
  areaScope: ["src", "test"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
};

const INPUT: PlannerInput = { goal: GOAL, projection: PROJECTION };

/** The document a derivation reports when the goal is clear enough to derive one. */
const DERIVED = {
  schemaVersion: 1,
  id: "T-010",
  title: "Add the greeting function",
  objective: "Expose greet(name) in the public API.",
  testIntent: "greet returns a greeting for a name.",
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
};

/**
 * The same document as the parser hands it back: the ticket fields and the four
 * conventions the derivation freezes, written out here as the specification the
 * seat is measured against.
 */
const EXPECTED: DerivedTicketDoc = {
  id: "T-010",
  title: "Add the greeting function",
  objective: "Expose greet(name) in the public API.",
  testIntent: "greet returns a greeting for a name.",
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
};

/** How often one derivation may be cut off: named here, never inherited from a default. */
const PLANNER_RESTART_LIMIT = 3;

// --- The model client, as a recording double over the faux provider ---

interface RecordingModel {
  readonly models: Models;
  /** The pair the provider registered, which the planner's environment must name. */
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

/** The environment that names the pair the client holds for the planner, and nothing else. */
function plannerEnvironment(
  model: RecordingModel,
): Readonly<Record<string, string>> {
  return {
    [`${PLANNER_SEAT}_PROVIDER`]: model.provider,
    [`${PLANNER_SEAT}_MODEL`]: model.modelId,
  };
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

/** The tools the change names, when it names a list of them. */
function toolNames(change: AgentChange | undefined): string[] {
  const tools = change?.tools;
  return Array.isArray(tools) ? (tools as readonly ToolRegistration[]).map((tool) => tool.name) : [];
}

/** The text one request carried, flattened, so what the planner was told is visible. */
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

// --- The workspace one derivation runs in ---

interface Workspace {
  readonly root: string;
  readonly store: string;
}

async function workspace(context: TestContext): Promise<Workspace> {
  const created = await mkdtemp(join(tmpdir(), "atelier-planner-"));
  context.after(async () => {
    await rm(created, { recursive: true, force: true });
  });
  const root = join(created, "workspace");
  await mkdir(join(root, "src"), { recursive: true });
  await mkdir(join(root, "test"), { recursive: true });
  await writeFile(join(root, "src/greeting.ts"), "export const greeting = 1;\n", "utf8");
  await writeFile(
    join(root, "test/greeting.test.ts"),
    "test('greeting returns a greeting', () => {});\n",
    "utf8",
  );
  return { root: await realpath(root), store: join(created, "store.sqlite") };
}

// --- The seam that opens one conversation's Harness ---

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

/** The seat one derivation is asked through, or a failed case. */
function seatFor(
  model: RecordingModel,
  fixture: Workspace,
  open: HarnessOpener | undefined = undefined,
): PlannerSeat {
  const built: Result<PlannerSeat> = createPlannerSeat({
    environment: plannerEnvironment(model),
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: PLANNER_RESTART_LIMIT,
    ...(open === undefined ? {} : { open }),
  });
  assert.equal(built.ok, true, "a planner configured with a pair the client holds yields a seat");
  if (!built.ok) throw new Error("the seat is built for a configured planner");
  return built.value;
}

// --- Behaviour 1: the surface the planner is offered, and the instructions it runs with ---

test("the planner's seat is offered the six seat tools and derive_ticket in that order, and it runs with the planner's own instructions", async (context) => {
  // A caller configures the planner by naming these two variables, so the test
  // names them as the documentation does.
  assert.equal(PLANNER_SEAT, "ATELIER_PLANNER", "the planner's pair is named after this prefix");
  assert.equal(DERIVATION_TOOL, "derive_ticket", "the planner answers through this one tool");

  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const seat = seatFor(model, fixture, recordingOpener(observed));

  model.answer([fauxText("I would rather describe the ticket than report it")]);
  await seat.derive(INPUT);

  const configured = observed.setups[0]?.agent;
  assert.equal(observed.opened.length, 1, "one conversation is opened for the one derivation");
  assert.deepEqual(
    toolNames(configured),
    [...SEAT_TOOL_NAMES, DERIVATION_TOOL],
    "the seat is offered the six seat tools and derive_ticket, the answer tool after the six",
  );
  assert.deepEqual(
    declaredTools(model.requests[0] ?? []),
    [...SEAT_TOOL_NAMES, DERIVATION_TOOL],
    "the model is offered the same seven in the same order, so the answer tool is the last one it sees",
  );
  assert.equal(
    configured?.instructions,
    PLANNER_INSTRUCTIONS,
    "the change runs with the planner's own instructions",
  );
  assert.ok(
    !PLANNER_INSTRUCTIONS.includes("greet(name)"),
    "the instructions are the seat's and not the caller's goal text",
  );
  assert.equal(
    configured?.cwd,
    fixture.root,
    "the seat runs in the workspace it was configured with",
  );
});

// --- Behaviour 2: what the planner is asked ---

test("the prompt carries the approved goal verbatim, the projection it declares and the workspace root", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatFor(model, fixture, recordingOpener(observing()));

  model.answer([fauxText("I would rather describe the ticket than report it")]);
  await seat.derive(INPUT);

  const request = textOf(model.requests[0] ?? []);
  assert.ok(
    request.includes(GOAL),
    "the approved goal reaches the planner verbatim, and nothing rewrites it on the way",
  );

  const besideTheGoal = request.slice(request.indexOf(GOAL) + GOAL.length);
  assert.ok(
    besideTheGoal.includes('"areaScope"'),
    "the projection is rendered beside the goal, so the area it owns is not only the goal's own block",
  );
  for (const entry of PROJECTION.areaScope) {
    assert.ok(
      besideTheGoal.includes(`"${entry}"`),
      `the projection names the area ${entry}`,
    );
  }
  assert.match(
    besideTheGoal,
    /"timeoutMs":\s*60000/,
    "the projection names the check the goal owns, with its limit",
  );
  assert.ok(
    besideTheGoal.includes("npm"),
    "the projection names the check's argument vector",
  );
  assert.ok(
    request.includes(fixture.root),
    "the prompt names the workspace root the planner reads inside",
  );
});

// --- Behaviour 3: the document the answer tool records is the derivation ---

test("a conversation that reports a valid document derives the typed ticket the parser accepted, and the document is the one the tool validated", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatFor(model, fixture, recordingOpener(observing()));

  model.answer([fauxToolCall(DERIVATION_TOOL, DERIVED)], { stopReason: "toolUse" });
  model.answer([fauxText("the ticket is reported")]);
  const derived = await seat.derive(INPUT);

  assert.equal(derived.ok, true, `expected a derived ticket, got ${JSON.stringify(derived)}`);
  if (!derived.ok) return;
  assert.deepEqual(
    derived.value,
    EXPECTED,
    "the seat hands back the parsed document, field for field",
  );

  const recorded = toolResults(model.requests[1] ?? []);
  assert.equal(recorded.length, 1, "the answer tool answered the model once");
  assert.equal(recorded[0]?.name, DERIVATION_TOOL);
  assert.equal(recorded[0]?.isError, false, "a document the parser accepts is no error result");
  assert.ok(
    (recorded[0]?.text ?? "").includes(DERIVED.id),
    "the model is told which ticket was recorded, by id",
  );
  assert.ok(
    (recorded[0]?.text ?? "").includes(DERIVED.title),
    "the model is told which ticket was recorded, by title",
  );
});

// --- Behaviour 4: a conversation that never reports the document ---

test("a conversation that answers without calling the tool is refused with DERIVATION_PENDING", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatFor(model, fixture, recordingOpener(observing()));

  model.answer([
    fauxText("The ticket is: add greet(name) to src/greeting.ts, and check it with npm test."),
  ]);
  const derived = await seat.derive(INPUT);

  assert.equal(derived.ok, false, "a prose answer derives no ticket, so nothing is handed back");
  if (derived.ok) return;
  assert.equal(
    derived.error.length,
    1,
    "one refusal is reported, and it is the one the derivation ended with",
  );
  assert.equal(
    derived.error[0]?.code,
    "DERIVATION_PENDING",
    "the run stays at the derivation it never got",
  );
  assert.match(
    derived.error[0]?.detail ?? "",
    /without a derived ticket/,
    "the detail says the planner answered without a derived ticket",
  );
});

// --- Behaviour 5: a document the parser refuses ---

/**
 * The same ticket with a convention whose evidence carries no line: the closed
 * schema accepts every field it declares, so the document reaches the parser and
 * it is the parser that refuses it.
 */
const NOT_PATH_LINE = {
  ...DERIVED,
  id: "T-012",
  conventions: {
    ...DERIVED.conventions,
    test_framework: { value: "node --test", evidence: "atelier/package.json" },
  },
};

/** The same ticket without the four conventions the derivation has to freeze. */
const WITHOUT_CONVENTIONS = {
  schemaVersion: 1,
  id: "T-011",
  title: "Add the greeting function",
  objective: "Expose greet(name) in the public API.",
  testIntent: "greet returns a greeting for a name.",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
};

/**
 * The documents these cases report, and the code a refusal carries: the parser's
 * own for a document that reached it, none for one the tool's schema already
 * refused.
 */
const REFUSED_DOCUMENTS = [
  {
    label: "a document whose evidence is not path:line",
    document: NOT_PATH_LINE,
    code: "TICKET_INVALID",
  },
  { label: "a document without the conventions", document: WITHOUT_CONVENTIONS, code: null },
];

test("a document the parser refuses is handed back to the model as an error result, and the derivation records nothing", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatFor(model, fixture, recordingOpener(observing()));

  for (const refused of REFUSED_DOCUMENTS) {
    model.answer([fauxToolCall(DERIVATION_TOOL, refused.document)], { stopReason: "toolUse" });
    model.answer([fauxText("I could not report the ticket")]);
    const before = model.requests.length;
    const derived = await seat.derive(INPUT);

    const handedBack = toolResults(model.requests[before + 1] ?? []);
    assert.equal(
      handedBack.length,
      1,
      `${refused.label}: the tool answered the one call it was handed`,
    );
    assert.equal(
      handedBack[0]?.name,
      DERIVATION_TOOL,
      `${refused.label}: the answer tool is the one that answered`,
    );
    assert.equal(
      handedBack[0]?.isError,
      true,
      `${refused.label}: the refusal reaches the model as an error result, so the conversation goes on`,
    );
    if (refused.code !== null) {
      assert.ok(
        (handedBack[0]?.text ?? "").includes(refused.code),
        `${refused.label}: the error result names the parser's own code`,
      );
      assert.match(
        handedBack[0]?.text ?? "",
        /path:line/,
        `${refused.label}: the error result names the defect, so the model can correct it`,
      );
    }

    assert.equal(
      derived.ok,
      false,
      `${refused.label}: a refused document records nothing, so no ticket is derived`,
    );
    if (derived.ok) return;
    assert.equal(
      derived.error[0]?.code,
      "DERIVATION_PENDING",
      `${refused.label}: the derivation stays where it was`,
    );
  }
});

// --- Behaviour 6: the refusal the last derivation earned ---

/** The refusal a derivation that reached outside the goal leaves on record. */
const REFUSAL = "the derived ticket reaches outside the approved goal on docs/goal.md";

test("the prompt hands the planner the refusal the last derivation earned, and nothing when the run holds none", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatFor(model, fixture, recordingOpener(observing()));

  model.answer([fauxText("I would rather describe the ticket than report it")]);
  await seat.derive({ ...INPUT, refusal: REFUSAL });
  const told = textOf(model.requests[0] ?? []);
  assert.ok(
    told.includes(REFUSAL),
    "the refusal the last derivation earned reaches the planner verbatim",
  );

  model.answer([fauxText("I would rather describe the ticket than report it")]);
  await seat.derive({ ...INPUT, refusal: null });
  const silent = textOf(model.requests[1] ?? []);
  assert.equal(
    silent.includes(REFUSAL),
    false,
    "a run with no refusal on record hands the planner none",
  );

  const refused = plannerPrompt({ ...INPUT, refusal: REFUSAL }, fixture.root);
  assert.ok(refused.includes(REFUSAL), "the prompt renders the refusal the run recorded");
  assert.equal(
    plannerPrompt({ ...INPUT, refusal: null }, fixture.root),
    plannerPrompt(INPUT, fixture.root),
    "a derivation with no refusal is handed the prompt a first derivation is handed",
  );
  assert.equal(
    plannerPrompt(INPUT, fixture.root).includes(REFUSAL),
    false,
    "the prompt of a run with no refusal carries none",
  );
});

// --- Behaviour 8: the planner reads inside the area its projection owns ---

const CONTEXT = { abortSignal: undefined } as unknown as ExecutionContext;

/** The text one tool result reported to the model. */
function reportedText(result: { readonly output?: readonly { readonly type: string; readonly text?: string }[] }): string {
  return (result.output ?? [])
    .map((item) => (item.type === "text" ? (item.text ?? "") : ""))
    .join("");
}

test("the planner's seat reads a file below the area directory its projection owns, since an entry is the subtree it names", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const seat = seatFor(model, fixture, recordingOpener(observed));

  model.answer([fauxText("I would rather describe the ticket than report it")]);
  await seat.derive(INPUT);

  const tools = observed.setups[0]?.agent.tools;
  const reader = (Array.isArray(tools) ? (tools as readonly ToolRegistration[]) : []).find(
    (tool) => tool.name === "read",
  );
  assert.ok(reader !== undefined, "the planner's seat is offered a read tool");

  const api = { env: new NodeExecutionEnv({ cwd: fixture.root }) } as unknown as ToolExecutionApi;
  const below = await reader.execute({ path: "src/greeting.ts" }, api, CONTEXT);
  assert.ok(
    reportedText(below).includes("export const greeting = 1;"),
    "the area the goal's projection names is a directory, so the planner reads the files below it instead of none of them",
  );

  await assert.rejects(
    () => reader.execute({ path: "outside/greeting.ts" }, api, CONTEXT),
    "a path no entry of the area names is refused, so the read is bounded by the projection as well",
  );
});

/** One tool of the surface the opened seat declared, found by the name it was offered under. */
function offeredTool(observed: Observed, name: string): ToolRegistration {
  const tools = observed.setups[0]?.agent.tools;
  const offered = (Array.isArray(tools) ? (tools as readonly ToolRegistration[]) : []).find(
    (tool) => tool.name === name,
  );
  assert.ok(offered !== undefined, `the planner's seat is offered a ${name} tool`);
  return offered;
}

/** The api a tool of the opened seat runs against: the real one, over the workspace it was opened in. */
function toolApi(fixture: Workspace): ToolExecutionApi {
  return { env: new NodeExecutionEnv({ cwd: fixture.root }) } as unknown as ToolExecutionApi;
}

// --- Behaviour 9 (T16a4-2): the surface the opened seat runs with reads below the area, and writes nowhere in it ---

test("the surface the planner's seat opens reads a file below the area directory its projection owns and refuses to write or edit inside that same area, whatever path inside it is named", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const seat = seatFor(model, fixture, recordingOpener(observed));
  const greeting = join(fixture.root, "src", "greeting.ts");
  const before = await readFile(greeting, "utf8");

  model.answer([fauxText("I would rather describe the ticket than report it")]);
  await seat.derive(INPUT);

  const api = toolApi(fixture);
  const reader = offeredTool(observed, "read");
  const read = reportedText(await reader.execute({ path: "src/greeting.ts" }, api, CONTEXT));
  assert.ok(
    read.includes(before.trim()),
    "an entry of the area is the subtree it names, so the seat reads the file below the area directory instead of none",
  );

  const attempted: readonly {
    readonly name: string;
    readonly why: string;
    readonly args: Readonly<Record<string, unknown>>;
  }[] = [
    {
      name: "write",
      why: "a new file inside the area the projection owns",
      args: { path: "src/added.ts", content: "export const added = 1;\n" },
    },
    {
      name: "write",
      why: "the file inside the area the seat just read",
      args: { path: "src/greeting.ts", content: "export const greeting = 2;\n" },
    },
    {
      name: "edit",
      why: "the file inside the area the seat just read",
      args: {
        path: "src/greeting.ts",
        edits: [{ oldText: "greeting = 1", newText: "greeting = 2" }],
      },
    },
  ];
  for (const call of attempted) {
    const tool = offeredTool(observed, call.name);
    await assert.rejects(
      () => tool.execute(call.args, api, CONTEXT),
      (error: unknown) => error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
      `${call.name}: ${call.why} is refused with the code the worker's tools refuse an unapproved path with, and the path is inside the area on purpose, so the empty write scope is what refused it`,
    );
  }

  assert.equal(
    await readFile(greeting, "utf8"),
    before,
    "the file the refused write and edit named still holds what it held",
  );
  await assert.rejects(
    () => readFile(join(fixture.root, "src", "added.ts")),
    "no file the refused write named was created",
  );
});

// --- Behaviour 10 (T16a4-3): a file at the workspace root the area does not name is out of the seat's reach ---

test("a file at the workspace root that no entry of the area names is refused to the planner's seat with DIFF_OUTSIDE_PATHS, so a store placed there is out of its reach through the path policy", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const seat = seatFor(model, fixture, recordingOpener(observed));
  const store = join(fixture.root, "store.sqlite");
  const content = "the run's store, placed inside the workspace\n";
  await writeFile(store, content, "utf8");

  model.answer([fauxText("I would rather describe the ticket than report it")]);
  await seat.derive(INPUT);

  const reader = offeredTool(observed, "read");
  await assert.rejects(
    () => reader.execute({ path: "store.sqlite" }, toolApi(fixture), CONTEXT),
    (error: unknown) => {
      assert.ok(
        error instanceof WorkerRefused,
        "the refusal is the seat's own, not a failure to read the file",
      );
      assert.equal(
        error.code,
        "DIFF_OUTSIDE_PATHS",
        "a path no entry names is refused with the code the seat's tools refuse an unapproved path with",
      );
      assert.match(
        error.message,
        /is outside the entries this attempt may read \(src, test\)/,
        "the refusal is the path policy's and names the entries the projection approved, not the reserved-segment guard's",
      );
      return true;
    },
    "the store sits inside the workspace, and the area the seat's entries name does not hold it",
  );
  assert.equal(await readFile(store, "utf8"), content, "the store still holds what it held");
});
