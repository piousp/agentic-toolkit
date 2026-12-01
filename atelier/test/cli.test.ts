/**
 * The CLI: a thin shell over the pipeline.
 *
 * Every case drives the shell in process over a real git repository and a real
 * store in a throwaway directory. Which seam a case replaces is the case's own
 * subject: a case about one command replaces the model boundaries and the clock,
 * a case about the boundaries themselves lets the shell build them from the
 * environment it is handed, and the walk from init to verdict replaces neither the
 * worker driver nor the two decision seats, so all three are the ones the shell
 * builds; the planner's seat is scripted there, because the walk asserts the
 * conversations the worker and the decision seats keep.
 */

import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, readFile, realpath, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test, type TestContext } from "node:test";
import { fileURLToPath } from "node:url";

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import {
  createModels,
  fauxAssistantMessage,
  fauxProvider,
  fauxText,
  fauxToolCall,
} from "@earendil-works/pi-ai";
import { builtinModels } from "@earendil-works/pi-ai/providers/all";
import { Harness, createRegistry } from "@earendil-works/pi-durable";
import type {
  AgentChange,
  ConversationId,
  EntryRecord,
  ToolExecutionApi,
  ToolRegistration,
} from "@earendil-works/pi-durable";

import { WORKER_MODEL_VARIABLE, WORKER_PROVIDER_VARIABLE } from "../src/agents.ts";
import { sha256Hex } from "../src/bytes.ts";
import { PROVIDERS_FILE_VARIABLE } from "../src/catalog.ts";
import { EXIT_ADVANCED, EXIT_BLOCKED, EXIT_REFUSED, USAGE, main } from "../src/cli.ts";
import type { CliIo, CliSeams } from "../src/cli.ts";
import { DECIDER_SEAT, DECIDER_STRONG_SEAT } from "../src/decider.ts";
import type { DeciderEngine, DecisionDocument } from "../src/decider.ts";
import { ATTEMPT_RESTART_LIMIT, openAttemptStore } from "../src/harness.ts";
import type { AttemptDriver } from "../src/agents.ts";
import { PLANNER_SEAT } from "../src/planner.ts";
import { REFACTOR_SEAT, parseCandidates } from "../src/refactorLane.ts";
import type { RefactorDetection, RefactorPlan, RefactorSeat } from "../src/refactorLane.ts";
import type { PlannerSeat } from "../src/planner.ts";
import { QA_SEAT, REVIEWER_SEAT, REVIEW_TOOL } from "../src/review.ts";
import type { ReviewFinding, ReviewOutput, ReviewSeat, SeatedReview } from "../src/review.ts";
import { openRuntime } from "../src/runtime.ts";
import type { DerivedTicketDoc, Result, TicketCheck } from "../src/schema.ts";
import type { WorkerFactory } from "../src/pipeline.ts";

const AT = "2026-01-01T00:00:00.000Z";
const RESTART_LIMIT = 3;

const REDUCED_ENV = {
  PATH: process.env["PATH"] ?? "",
  HOME: process.env["HOME"] ?? "",
};

async function exec(
  command: string,
  argv: readonly string[],
  cwd: string,
): Promise<{ status: number; stdout: string; stderr: string }> {
  return new Promise((resolve) => {
    execFile(
      command,
      [...argv],
      { cwd, env: REDUCED_ENV, encoding: "utf8" },
      (error, stdout, stderr) => {
        if (error === null) {
          resolve({ status: 0, stdout, stderr });
          return;
        }
        resolve({
          status: typeof error.code === "number" ? error.code : 1,
          stdout,
          stderr,
        });
      },
    );
  });
}

async function writeRepoFile(root: string, path: string, content: string): Promise<void> {
  const absolute = join(root, path);
  await mkdir(dirname(absolute), { recursive: true });
  await writeFile(absolute, content, "utf8");
}

interface Fixture {
  readonly root: string;
  readonly store: string;
  readonly goal: string;
  readonly baseCommit: string;
}

const COMMITTED_GREETING = 'export const greeting = (): string => "hello";\n';
const NEW_GREETING =
  'export const greeting = (name: string): string => `hello ${name}`;\n';

/** The area the goal owns: the tree the derivation may reach into, and no other. */
const GOAL_AREA = ["src"];

/** The check the goal approves: the command the fixture already ran. */
const GOAL_CHECK: TicketCheck = {
  argv: [process.execPath, "-e", "process.exit(0)"],
  cwd: ".",
  timeoutMs: 20_000,
};

/** The prose the goal carries, and the literal every reading of the request is checked for. */
const GOAL_PROSE =
  "Expose greet(name) in the public API, and prove it with the check the projection names.";

/**
 * The goal document the run is started for: the prose a human reads, and exactly
 * one `json projection` block naming the area the goal owns and the check that
 * proves it.
 */
function goalText(): string {
  return [
    "# Goal: the greeting function",
    "",
    GOAL_PROSE,
    "",
    "```json projection",
    JSON.stringify({ areaScope: [...GOAL_AREA], check: GOAL_CHECK }, null, 2),
    "```",
    "",
  ].join("\n");
}

async function fixture(context: TestContext): Promise<Fixture> {
  const directory = await mkdtemp(join(tmpdir(), "atelier-cli-"));
  context.after(async () => {
    await rm(directory, { recursive: true, force: true });
  });
  const created = join(directory, "repo");
  await mkdir(created);
  await exec("git", ["init", "--quiet", "--initial-branch=main"], created);
  await writeRepoFile(created, "src/greeting.ts", COMMITTED_GREETING);
  await exec("git", ["add", "--all"], created);
  const committed = await exec(
    "git",
    [
      "-c",
      "user.name=atelier",
      "-c",
      "user.email=none",
      "commit",
      "--quiet",
      "--message",
      "initial commit",
    ],
    created,
  );
  assert.equal(committed.status, 0, `git commit failed: ${committed.stderr}`);
  const head = await exec("git", ["rev-parse", "HEAD"], created);
  const goal = join(directory, "goal.md");
  await writeFile(goal, goalText(), "utf8");
  return {
    root: await realpath(created),
    store: join(directory, "store.sqlite"),
    goal,
    baseCommit: head.stdout.trim(),
  };
}

// --- The model boundaries, replaced ---

/** The two variables the planner's pair is read from, named after the seat it belongs to. */
const PLANNER_PROVIDER_VARIABLE = `${PLANNER_SEAT}_PROVIDER`;
const PLANNER_MODEL_VARIABLE = `${PLANNER_SEAT}_MODEL`;

/** The two variables the detection seat's pair is read from, named after that seat. */
const DETECT_PROVIDER_VARIABLE = `${REFACTOR_SEAT}_PROVIDER`;
const DETECT_MODEL_VARIABLE = `${REFACTOR_SEAT}_MODEL`;

/** The two variables each review seat's pair is read from, named after that seat. */
const REVIEWER_PROVIDER_VARIABLE = `${REVIEWER_SEAT}_PROVIDER`;
const REVIEWER_MODEL_VARIABLE = `${REVIEWER_SEAT}_MODEL`;
const QA_PROVIDER_VARIABLE = `${QA_SEAT}_PROVIDER`;
const QA_MODEL_VARIABLE = `${QA_SEAT}_MODEL`;

/**
 * The model client the shell is handed, and an environment naming the six values
 * it reads the three pairs from: the catalog and the environment a caller
 * configures.
 */
function modelSeams(): {
  readonly models: ReturnType<typeof createModels>;
  readonly environment: Readonly<Record<string, string>>;
} {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  const pair = { provider: faux.provider.id, modelId: faux.getModel().id };
  return {
    models,
    environment: {
      [WORKER_PROVIDER_VARIABLE]: pair.provider,
      [WORKER_MODEL_VARIABLE]: pair.modelId,
      [DECIDER_PROVIDER]: pair.provider,
      [DECIDER_MODEL]: pair.modelId,
      [DECIDER_STRONG_PROVIDER]: pair.provider,
      [DECIDER_STRONG_MODEL]: pair.modelId,
      [PLANNER_PROVIDER_VARIABLE]: pair.provider,
      [PLANNER_MODEL_VARIABLE]: pair.modelId,
      [REVIEWER_PROVIDER_VARIABLE]: pair.provider,
      [REVIEWER_MODEL_VARIABLE]: pair.modelId,
      [QA_PROVIDER_VARIABLE]: pair.provider,
      [QA_MODEL_VARIABLE]: pair.modelId,
    },
  };
}

interface ScriptedWorker {
  readonly factory: WorkerFactory;
  readonly writes: { readonly path: string; readonly content: string }[];
}

function scriptedWorker(
  root: string,
  writes: readonly { path: string; content: string }[],
): ScriptedWorker {
  const queue = [...writes];
  let opened = 0;
  const driver: AttemptDriver = {
    async open(_change: AgentChange) {
      opened += 1;
      const id = `conversation-${opened}`;
      return {
        id,
        async ask(_question: string): Promise<string> {
          const write = queue.shift();
          if (write === undefined) throw new Error(`attempt ${id} was asked without a script`);
          await writeRepoFile(root, write.path, write.content);
          return `wrote ${write.path}`;
        },
      };
    },
  };
  return { factory: () => ({ ok: true, value: driver }), writes: [...writes] };
}

function scriptedDecider(verdict: "verified" | "partial"): DeciderEngine {
  const document: DecisionDocument = {
    decision: "verdict",
    verdict,
    summary: `the decision seat answers ${verdict}`,
  };
  return {
    engine: "chat",
    async decide() {
      return { ok: true, value: document };
    },
  };
}

/** One review document, with the findings a case scripts. */
function reviewDocument(seat: ReviewSeat, findings: readonly ReviewFinding[] = []): ReviewOutput {
  return {
    schemaVersion: 1,
    seat,
    summary: `the ${seat} seat reviewed the change`,
    findings: [...findings],
  };
}

/**
 * A review seat that answers from a script: the document the case names, and no
 * finding at all by default, so a case about another command is never a case about
 * a review finding.
 */
function scriptedReview(
  seat: ReviewSeat,
  findings: readonly ReviewFinding[] = [],
): SeatedReview {
  return {
    model: { provider: `${seat}-provider`, modelId: `${seat}-model` },
    review: async (): Promise<Result<ReviewOutput>> => ({
      ok: true,
      value: reviewDocument(seat, findings),
    }),
  };
}

/**
 * The ticket the scripted planner derives: the paths inside the goal's area, and
 * the check the goal itself names, so the derivation is one the goal contains.
 */
const DERIVED_TICKET: DerivedTicketDoc = {
  id: "T-001",
  title: "Add a greeting function",
  objective: "Expose greet(name) in the public API.",
  testIntent: "greet returns a greeting for a name.",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: GOAL_CHECK,
  conventions: {
    test_framework: { value: "node --test", evidence: "package.json:6" },
    test_layout_naming: { value: "test/<module>.test.ts", evidence: "test/cli.test.ts:1" },
    source_layout_naming: { value: "src/<module>.ts", evidence: "src/cli.ts:1" },
    full_suite_command: { value: "npm test", evidence: "package.json:6" },
  },
};

/**
 * The planner's seat, scripted the way the worker and the decision seats are: it answers
 * with the one ticket the goal approves, so a case about another command is never
 * a case about the derivation.
 */
function scriptedPlanner(): PlannerSeat {
  return {
    model: { provider: "planner-provider", modelId: "planner-model" },
    derive: async (): Promise<Result<DerivedTicketDoc>> => ({ ok: true, value: DERIVED_TICKET }),
  };
}

/** The block a detection that found nothing to refactor answers with. */
const NO_CANDIDATES = [
  "## Refactor Candidates: src",
  "",
  "### Scope",
  "- Area: module src | Targets: 1 | Manifest: 4a1f0c2e",
  "",
  "### Findings",
  "",
  "### Summary: 0 candidates, 0 unresolved, 0 filtered out",
  "",
].join("\n");

/**
 * The detection seat a case scripts: it answers with a block that carries no
 * candidate, so a case about another command is never a case about a round.
 */
function scriptedDetection(): RefactorSeat {
  return {
    model: { provider: "detect-provider", modelId: "detect-model" },
    detect: async (): Promise<Result<RefactorDetection>> => {
      const parsed = parseCandidates(NO_CANDIDATES);
      if (!parsed.ok) throw new Error("the scripted block does not parse");
      return { ok: true, value: { raw: NO_CANDIDATES, parsed: parsed.value } };
    },
    plan: async (): Promise<Result<RefactorPlan>> => {
      throw new Error("a detection that found no candidate plans no round");
    },
  };
}

function seamsFor(
  worker: ScriptedWorker,
  decider: DeciderEngine,
): CliSeams {
  const model = modelSeams();
  return {
    models: model.models,
    environment: model.environment,
    worker: worker.factory,
    decider,
    deciderStrong: decider,
    planner: scriptedPlanner(),
    reviewer: scriptedReview("reviewer"),
    qa: scriptedReview("qa"),
    refactor: scriptedDetection(),
    clock: () => AT,
  };
}

// --- A recorded shell: every line it printed, in order ---

interface Recording extends CliIo {
  readonly lines: string[];
  readonly errors: string[];
}

function recording(): Recording {
  const lines: string[] = [];
  const errors: string[] = [];
  return {
    lines,
    errors,
    out: (line: string) => {
      lines.push(line);
    },
    err: (line: string) => {
      errors.push(line);
    },
  };
}

function storeFlags(f: Fixture): string[] {
  return ["--store", f.store, "--workspace", f.root];
}

/** A digest of the store's own bytes, so a blocked step can be shown to have written nothing. */
async function storeDigest(path: string): Promise<string> {
  return createHash("sha256").update(await readFile(path)).digest("hex");
}

/** Whether the store the command was pointed at exists at all. */
async function storeExists(path: string): Promise<boolean> {
  try {
    await stat(path);
    return true;
  } catch {
    return false;
  }
}

// --- Behaviour 1: the model catalog comes from the environment, and it fails closed ---

/**
 * The four variables the two decision seats' pairs are read from, named here as the
 * shell's own contract: a caller configures a run by naming them, so a test that
 * drives the shell as a caller does names them and nothing else.
 */
const DECIDER_PROVIDER = `${DECIDER_SEAT}_PROVIDER`;
const DECIDER_MODEL = `${DECIDER_SEAT}_MODEL`;
const DECIDER_STRONG_PROVIDER = `${DECIDER_STRONG_SEAT}_PROVIDER`;
const DECIDER_STRONG_MODEL = `${DECIDER_STRONG_SEAT}_MODEL`;

test("a model pair the environment does not name blocks the step that consults it before anything is written, and a pair the catalog does not hold blocks it the same way", async (context) => {
  const f = await fixture(context);
  const io = recording();
  // The catalog the shell builds for itself: no model client is injected here, so
  // what resolves the pairs is the catalog a caller's process gets.
  const catalog = builtinModels();
  const [workerPair, deciderPair] = catalog.getModels();
  assert.notEqual(workerPair, undefined, "the catalog holds a model to name for the worker");
  assert.notEqual(deciderPair, undefined, "the catalog holds a model to name for the decision seat");
  if (workerPair === undefined || deciderPair === undefined) return;

  const present: Record<string, string> = {
    [WORKER_PROVIDER_VARIABLE]: workerPair.provider,
    [WORKER_MODEL_VARIABLE]: workerPair.id,
    [DECIDER_PROVIDER]: deciderPair.provider,
    [DECIDER_MODEL]: deciderPair.id,
    [DECIDER_STRONG_PROVIDER]: deciderPair.provider,
    [DECIDER_STRONG_MODEL]: deciderPair.id,
  };
  const initAt = (store: string, run: string): string[] => [
    "init",
    "--store",
    store,
    "--workspace",
    f.root,
    "--run",
    run,
    "--goal",
    f.goal,
    "--branch",
    "main",
    "--base",
    f.baseCommit,
  ];
  const advanceAt = (store: string, phase: string): string[] => [
    "advance",
    "--store",
    store,
    "--workspace",
    f.root,
    "--from",
    phase,
  ];

  // Four values the catalog holds resolve the pair the implementation step needs,
  // which is the step that consults it: the store it is pointed at holds no run.
  const heldStore = join(dirname(f.store), "held.sqlite");
  const held = await main(advanceAt(heldStore, "implementation"), io, {
    environment: present,
    clock: () => AT,
  });
  assert.equal(held, EXIT_BLOCKED, `the step is blocked by the store, not by the pair: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /the store holds no run/, "a pair the catalog holds is not blocked");
  assert.equal(
    /MODEL_UNAVAILABLE/.test(io.lines.at(-1) ?? ""),
    false,
    "a pair the catalog holds never reads as an unavailable boundary",
  );

  const started = await main(initAt(f.store, "run-1"), io, {
    environment: present,
    clock: () => AT,
  });
  assert.equal(
    started,
    EXIT_ADVANCED,
    `four values the catalog holds start a run: ${io.errors.join(" ")}`,
  );
  assert.equal(await storeExists(f.store), true, "a command whose pairs resolve writes its store");

  const unsetStore = join(dirname(f.store), "unset.sqlite");
  const unset = { ...present };
  delete unset[DECIDER_MODEL];
  const blockedUnset = await main(advanceAt(unsetStore, "verdict"), io, {
    environment: unset,
    clock: () => AT,
  });
  assert.equal(
    blockedUnset,
    EXIT_BLOCKED,
    `a pair the environment does not name blocks the command: ${io.lines.at(-1)}`,
  );
  assert.match(
    io.lines.at(-1) ?? "",
    /^blocked phase=verdict code=MODEL_UNAVAILABLE/,
    "the block names the model boundary that is missing",
  );
  assert.match(io.lines.at(-1) ?? "", new RegExp(DECIDER_MODEL), "the block names the variable that is unset");
  assert.equal(
    await storeExists(unsetStore),
    false,
    "a command blocked on its model boundary writes nothing at all",
  );

  const unknownStore = join(dirname(f.store), "unknown.sqlite");
  const unknown = { ...present, [WORKER_MODEL_VARIABLE]: "no-such-model-in-the-catalog" };
  const blockedUnknown = await main(advanceAt(unknownStore, "implementation"), io, {
    environment: unknown,
    clock: () => AT,
  });
  assert.equal(
    blockedUnknown,
    EXIT_BLOCKED,
    `a pair the catalog does not hold blocks the command: ${io.lines.at(-1)}`,
  );
  assert.match(
    io.lines.at(-1) ?? "",
    /^blocked phase=implementation code=MODEL_UNAVAILABLE/,
    "the block names the model boundary that is unusable",
  );
  assert.match(
    io.lines.at(-1) ?? "",
    /no-such-model-in-the-catalog/,
    "the block names the model the catalog does not hold",
  );
  assert.equal(
    await storeExists(unknownStore),
    false,
    "a command blocked on its model boundary writes nothing at all",
  );
});

// --- Behaviour 1 of this slice: the commands that read and write the record need no pair ---

/** No configuration at all: not one `ATELIER_*` variable is named. */
const NO_MODEL_VARIABLES: Readonly<Record<string, string>> = {};

test("with no ATELIER_* variable at all, init, approve-goal and show read and write the record and none of the three needs a model pair", async (context) => {
  const f = await fixture(context);
  const io = recording();
  // Neither a model client nor an environment is supplied beyond an empty one: the
  // shell builds its own catalog, and no command here may consult a pair from it.
  const seams: CliSeams = { environment: NO_MODEL_VARIABLES, clock: () => AT };

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(
    started,
    EXIT_ADVANCED,
    `init starts a run without a model pair: ${io.lines.at(-1)}${io.errors.join(" ")}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^initialised phase=ticket/);

  const approved = await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  assert.equal(
    approved,
    EXIT_ADVANCED,
    `approve-goal records the approval without a model pair: ${io.lines.at(-1)}${io.errors.join(" ")}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^approved/);

  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED, `show reads the run without a model pair: ${io.lines.at(-1)}`);
  const chain = JSON.parse(io.lines.at(-1) ?? "{}") as {
    rounds?: {
      view?: { phase?: string; request?: string; approval?: { approver?: string } | null };
    }[];
  };
  const view = chain.rounds?.at(-1)?.view ?? {};
  assert.equal(view.phase, "ticket", "show prints the run the two commands left behind");
  assert.equal(view.approval?.approver, "pablo", "show prints the approval the record holds");
  assert.ok(
    (view.request ?? "").includes(GOAL_PROSE),
    "show prints the goal the run was started on",
  );

  // Not one of the three mentions the boundary it does not resolve.
  const printed = [...io.lines, ...io.errors].join("\n");
  assert.equal(
    /MODEL_UNAVAILABLE/.test(printed),
    false,
    "no command that reads or writes the record reports a model boundary",
  );
  assert.equal(
    /ATELIER_(WORKER|DECIDER|DECIDER_STRONG|PLANNER)_(PROVIDER|MODEL)/.test(printed),
    false,
    "no command that reads or writes the record asks for a model pair",
  );
});

// --- Behaviour 2 of this slice: the two steps that consult a model still block on it ---

test("the two advance steps that consult a model block with MODEL_UNAVAILABLE when the pair is unset, and write nothing at all", async (context) => {
  const f = await fixture(context);
  const io = recording();
  // The run on record is written with the four values a caller configures, so this
  // case observes the two advance steps alone, whatever init does with a pair.
  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seamsFor(scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]), scriptedDecider("verified")),
  );
  assert.equal(started, EXIT_ADVANCED, `init writes the run to read: ${io.lines.at(-1)}`);
  const recorded = await storeDigest(f.store);
  // Nothing is configured from here on: no pair, and no model client injected.
  const seams: CliSeams = { environment: NO_MODEL_VARIABLES, clock: () => AT };

  const idleStore = join(dirname(f.store), "idle.sqlite");
  const implementation = await main(
    ["advance", "--store", idleStore, "--workspace", f.root, "--from", "implementation"],
    io,
    seams,
  );
  assert.equal(
    implementation,
    EXIT_BLOCKED,
    `the implementation step blocks on its unset pair: ${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=implementation code=MODEL_UNAVAILABLE/);
  assert.equal(
    await storeExists(idleStore),
    false,
    "a step blocked on its unset pair creates no store",
  );

  const verdict = await main(
    ["advance", "--store", idleStore, "--workspace", f.root, "--from", "verdict"],
    io,
    seams,
  );
  assert.equal(verdict, EXIT_BLOCKED, `the verdict step blocks on its unset pair: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=verdict code=MODEL_UNAVAILABLE/);
  assert.equal(
    await storeExists(idleStore),
    false,
    "a step blocked on its unset pair creates no store",
  );

  // The record that does exist is not touched: the boundary is settled before the
  // store is opened, so a blocked step appends nothing to it.
  const touched = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, seams);
  assert.equal(touched, EXIT_BLOCKED, `a run on record is blocked too: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=implementation code=MODEL_UNAVAILABLE/);
  assert.equal(
    await storeDigest(f.store),
    recorded,
    "a step blocked on its unset pair writes nothing to the run on record",
  );

  // A pair the catalog does not hold blocks the same way, and names the model.
  const unknown = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, {
    environment: {
      [WORKER_PROVIDER_VARIABLE]: "pablo-nowhere",
      [WORKER_MODEL_VARIABLE]: "no-such-model-in-the-catalog",
    },
    clock: () => AT,
  });
  assert.equal(unknown, EXIT_BLOCKED, `a pair the catalog does not hold blocks: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=implementation code=MODEL_UNAVAILABLE/);
  assert.match(io.lines.at(-1) ?? "", /no-such-model-in-the-catalog/);
});

// --- Behaviour 2b of this slice: the review step blocks on either review seat's pair ---

test("advance --from review blocks with MODEL_UNAVAILABLE when either review seat's pair is unset, prints the phase and the code, and writes nothing", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const model = modelSeams();
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const walking: CliSeams = {
    models: model.models,
    environment: model.environment,
    worker: worker.factory,
    planner: scriptedPlanner(),
    clock: () => AT,
  };

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    walking,
  );
  assert.equal(started, EXIT_ADVANCED, `init writes the run to walk: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, walking);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, walking);
  const implemented = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, walking);
  assert.equal(
    implemented,
    EXIT_ADVANCED,
    `the attempt lands the run in the review round: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=review/);
  const recorded = await storeDigest(f.store);

  // One case per seat: with the reviewer's pair unset the step blocks naming the
  // reviewer, and with the qa's unset it blocks naming the qa. Nothing is written
  // either time, and no seat is supplied, so what resolves is the shell's own.
  const unset = [
    { variable: REVIEWER_MODEL_VARIABLE, seat: "reviewer" },
    { variable: QA_MODEL_VARIABLE, seat: "qa" },
  ];
  for (const blocked of unset) {
    const environment: Record<string, string> = { ...model.environment };
    delete environment[blocked.variable];
    const result = await main(["advance", ...storeFlags(f), "--from", "review"], io, {
      models: model.models,
      environment,
      clock: () => AT,
    });
    assert.equal(
      result,
      EXIT_BLOCKED,
      `the ${blocked.seat} seat's unset pair blocks the review step: ${io.lines.at(-1)}`,
    );
    assert.match(
      io.lines.at(-1) ?? "",
      /^blocked phase=review code=MODEL_UNAVAILABLE/,
      "the block prints the phase the step runs in and the code that blocked it",
    );
    assert.match(
      io.lines.at(-1) ?? "",
      new RegExp(blocked.variable),
      `the block names the ${blocked.seat} seat's unset variable`,
    );
    assert.equal(
      await storeDigest(f.store),
      recorded,
      "a review step blocked on its review pair writes nothing to the record",
    );
  }
});

// --- Behaviour 3 of this slice: the catalog is the one the configuration declares ---

/**
 * The provider and model a case's providers file declares, and the variable that
 * file names as its credential source: the shell reads the pair from the
 * environment, and the catalog it resolves it in from the file the environment
 * names.
 */
const CONFIGURED_PROVIDER = "acme";
const CONFIGURED_MODEL = "acme-chat";
const CONFIGURED_BASE_URL = "https://models.example.invalid/v1";
const CONFIGURED_TOKEN_VARIABLE = "ATELIER_ACME_TOKEN";
const CONFIGURED_SECRET = "acme-credential-4e1c-nothing-real";

/** A providers file in the library's own shape, written beside the run's store. */
async function providersFileBeside(store: string): Promise<string> {
  const file = join(dirname(store), "providers.json");
  await writeFile(
    file,
    JSON.stringify(
      {
        providers: {
          [CONFIGURED_PROVIDER]: {
            name: "Acme",
            baseUrl: CONFIGURED_BASE_URL,
            api: "openai-completions",
            apiKey: `$${CONFIGURED_TOKEN_VARIABLE}`,
            models: [
              {
                id: CONFIGURED_MODEL,
                name: "Acme Chat",
                contextWindow: 200_000,
                maxTokens: 8_192,
                cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
              },
            ],
          },
        },
      },
      null,
      2,
    ),
    "utf8",
  );
  return file;
}

test("with a providers file naming a provider and a model, the pair it declares resolves the step's pair and the shell stops blocking on the catalog", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const providers = await providersFileBeside(f.store);
  const store = join(dirname(f.store), "configured.sqlite");

  const advanced = await main(
    ["advance", "--store", store, "--workspace", f.root, "--from", "implementation"],
    io,
    {
      environment: {
        [PROVIDERS_FILE_VARIABLE]: providers,
        [WORKER_PROVIDER_VARIABLE]: CONFIGURED_PROVIDER,
        [WORKER_MODEL_VARIABLE]: CONFIGURED_MODEL,
        [CONFIGURED_TOKEN_VARIABLE]: CONFIGURED_SECRET,
      },
      clock: () => AT,
    },
  );
  assert.equal(advanced, EXIT_BLOCKED, `the empty store blocks the step: ${io.lines.at(-1)}`);
  assert.match(
    io.lines.at(-1) ?? "",
    /the store holds no run/,
    "the configured pair resolves, and the store alone blocks the step",
  );
  assert.equal(
    /MODEL_UNAVAILABLE/.test(io.lines.at(-1) ?? ""),
    false,
    "a pair the configuration declares never reads as an unavailable boundary",
  );
});

// --- Behaviour 4 of this slice: a credential that does not resolve fails closed, and a resolved one is never reported ---

test("a credential the configuration cannot resolve blocks the step, and a resolved one never reaches an error message or a byte of the record", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const providers = await providersFileBeside(f.store);
  const pair: Record<string, string> = {
    [PROVIDERS_FILE_VARIABLE]: providers,
    [WORKER_PROVIDER_VARIABLE]: CONFIGURED_PROVIDER,
    [WORKER_MODEL_VARIABLE]: CONFIGURED_MODEL,
    [PLANNER_PROVIDER_VARIABLE]: CONFIGURED_PROVIDER,
    [PLANNER_MODEL_VARIABLE]: CONFIGURED_MODEL,
  };
  const blockedStore = join(dirname(f.store), "unresolvable.sqlite");

  // The variable the file names is unset: the step blocks instead of sending a
  // request no endpoint would authenticate.
  const unresolvable = await main(
    ["advance", "--store", blockedStore, "--workspace", f.root, "--from", "implementation"],
    io,
    { environment: pair, clock: () => AT },
  );
  assert.equal(unresolvable, EXIT_BLOCKED, `an unresolvable credential blocks: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=implementation code=MODEL_UNAVAILABLE/);
  assert.match(
    io.lines.at(-1) ?? "",
    new RegExp(CONFIGURED_TOKEN_VARIABLE),
    "the block names the source that did not resolve",
  );
  assert.equal(
    await storeExists(blockedStore),
    false,
    "a step blocked on its credential writes nothing at all",
  );

  // With the variable set the same boundary resolves, the scripted attempt runs,
  // and the record keeps what the attempt produced and not the credential.
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const seams: CliSeams = {
    environment: { ...pair, [CONFIGURED_TOKEN_VARIABLE]: CONFIGURED_SECRET },
    worker: worker.factory,
    planner: scriptedPlanner(),
    clock: () => AT,
  };
  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(started, EXIT_ADVANCED, `init: ${io.lines.at(-1)}${io.errors.join(" ")}`);
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);
  const advanced = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, seams);
  assert.equal(advanced, EXIT_ADVANCED, `the resolved credential walks the step: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=review/);

  const printed = [...io.lines, ...io.errors].join("\n");
  assert.equal(
    printed.includes(CONFIGURED_SECRET),
    false,
    "no command echoes, prints or reports the credential it resolved",
  );
  const bytes = await readFile(f.store);
  assert.equal(
    bytes.includes(CONFIGURED_SECRET),
    false,
    "the credential never reaches a byte of the record",
  );
});

// --- Behaviour 3: the shell walks a run through the real Harness ---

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

/** The answer the worker's faux provider produces once it has written the file. */
const WORKER_ANSWER = "WORKER-ANSWER: added greet to src/greeting.ts";

/** The answer the decision seat's faux provider produces: the document, as text. */
const DECIDER_ANSWER = '{"decision": "verdict", "verdict": "verified", "summary": "the diff does what the ticket asks"}';

/** The answers the two review seats' faux providers produce once they reported. */
const REVIEWER_ANSWER = "REVIEWER-ANSWER: the change is the one the ticket asks for";
const QA_ANSWER = "QA-ANSWER: nothing in the change needs fixing";

test("the shell walks a run end to end through the real Harness, over a real store and a real repository, with a faux provider standing in for both models", async (context) => {
  const f = await fixture(context);
  const io = recording();

  // One faux provider per seat in process: the worker's and the decision seat's, so
  // each script is its own flow and no credential or network is involved.
  const worker = fauxProvider({ provider: "faux-worker" });
  const decider = fauxProvider({ provider: "faux-decider" });
  const models = createModels();
  models.setProvider(worker.provider);
  models.setProvider(decider.provider);

  worker.setResponses([
    fauxAssistantMessage([fauxToolCall("write", { path: "src/greeting.ts", content: NEW_GREETING })], {
      stopReason: "toolUse",
    }),
    fauxAssistantMessage([fauxText(WORKER_ANSWER)]),
  ]);
  decider.setResponses([fauxAssistantMessage([fauxText(DECIDER_ANSWER)])]);
  // The two review seats answer through report_review, one script per seat, so the
  // round the shell walks without a seat supplied is the one it builds itself.
  const reviewer = fauxProvider({ provider: "faux-reviewer" });
  const qa = fauxProvider({ provider: "faux-qa" });
  models.setProvider(reviewer.provider);
  models.setProvider(qa.provider);
  reviewer.setResponses([
    fauxAssistantMessage(
      [
        fauxToolCall(REVIEW_TOOL, {
          schemaVersion: 1,
          seat: "reviewer",
          summary: "the reviewer seat reviewed the change",
          findings: [],
        }),
      ],
      { stopReason: "toolUse" },
    ),
    fauxAssistantMessage([fauxText(REVIEWER_ANSWER)]),
  ]);
  qa.setResponses([
    fauxAssistantMessage(
      [
        fauxToolCall(REVIEW_TOOL, {
          schemaVersion: 1,
          seat: "qa",
          summary: "the qa seat reviewed the change",
          findings: [],
        }),
      ],
      { stopReason: "toolUse" },
    ),
    fauxAssistantMessage([fauxText(QA_ANSWER)]),
  ]);

  // The detection seat is the shell's too, so its provider answers the one block a
  // run with nothing to refactor reads.
  const detect = fauxProvider({ provider: "faux-detect" });
  models.setProvider(detect.provider);
  detect.setResponses([fauxAssistantMessage([fauxText(NO_CANDIDATES)])]);

  // Only the model client, the environment, the planner's seat and the clock are
  // supplied: the worker driver, the two decision seats, the detection seat, the git
  // executor and the check executor are the ones the shell builds for itself, and the
  // store is a file under the same throwaway directory as the repository.
  const seams: CliSeams = {
    models,
    environment: {
      [WORKER_PROVIDER_VARIABLE]: worker.provider.id,
      [WORKER_MODEL_VARIABLE]: worker.getModel().id,
      [DECIDER_PROVIDER]: decider.provider.id,
      [DECIDER_MODEL]: decider.getModel().id,
      [DECIDER_STRONG_PROVIDER]: decider.provider.id,
      [DECIDER_STRONG_MODEL]: decider.getModel().id,
      [PLANNER_PROVIDER_VARIABLE]: worker.provider.id,
      [PLANNER_MODEL_VARIABLE]: worker.getModel().id,
      [REVIEWER_PROVIDER_VARIABLE]: reviewer.provider.id,
      [REVIEWER_MODEL_VARIABLE]: reviewer.getModel().id,
      [QA_PROVIDER_VARIABLE]: qa.provider.id,
      [QA_MODEL_VARIABLE]: qa.getModel().id,
      [DETECT_PROVIDER_VARIABLE]: detect.provider.id,
      [DETECT_MODEL_VARIABLE]: detect.getModel().id,
    },
    planner: scriptedPlanner(),
    clock: () => AT,
  };

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(started, EXIT_ADVANCED, `init: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^initialised phase=ticket/);

  const approved = await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  assert.equal(approved, EXIT_ADVANCED, `approve-goal: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^approved/);

  const ticket = await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);
  assert.equal(ticket, EXIT_ADVANCED, `advance ticket: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=implementation/);

  const implementation = await main(
    ["advance", ...storeFlags(f), "--from", "implementation"],
    io,
    seams,
  );
  assert.equal(
    implementation,
    EXIT_ADVANCED,
    `advance implementation: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=review/, "the attempt moved the run to the review round");

  const review = await main(["advance", ...storeFlags(f), "--from", "review"], io, seams);
  assert.equal(review, EXIT_ADVANCED, `advance review: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=verdict/, "the clean round moved the run to verdict");

  const verdict = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, seams);
  assert.equal(verdict, EXIT_ADVANCED, `advance verdict: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(
    io.lines.at(-1) ?? "",
    /^advanced phase=refactor/,
    "the verdict hands the run to the refactor phase",
  );

  const refactor = await main(["advance", ...storeFlags(f), "--from", "refactor"], io, seams);
  assert.equal(
    refactor,
    EXIT_ADVANCED,
    `advance refactor: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );
  assert.match(
    io.lines.at(-1) ?? "",
    /^completed phase=refactor verdict=verified/,
    "a detection with nothing to refactor closes the chain",
  );

  // The run as the store holds it: the read-only projection, over the files the
  // commands left behind.
  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED);
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    rounds?: {
      view?: {
        status?: string;
        verdict?: string;
        request?: string;
        requestSha256?: string;
        approval?: { approver?: string } | null;
        judgement?: { kind?: string; verdict?: string } | null;
        attempts?: { conversation?: string | null; answer?: string | null }[];
      };
    }[];
  };
  const view = printed.rounds?.at(-1)?.view ?? {};
  assert.equal(view.status, "completed", "the lifecycle closed");
  assert.equal(view.verdict, "verified", "the lifecycle closed with the decision seat's verdict");
  assert.equal(view.approval?.approver, "pablo", "the store holds the human approval");
  assert.equal(
    view.judgement?.verdict,
    "verified",
    "the store holds the judgement the completion was decided on",
  );
  assert.ok(
    (view.request ?? "").includes(GOAL_PROSE),
    "the store holds the goal the run was started on",
  );
  assert.equal(
    view.requestSha256,
    sha256Hex(view.request ?? ""),
    "the hash on record is the hash of the goal bytes the store holds",
  );
  const attempt = view.attempts?.[0];
  assert.notEqual(attempt?.conversation, null, "the store names the worker's conversation");

  // The receipts and the diff the guards measured, and the answer the worker gave,
  // as the runtime publishes them: `show` reads no answer, by design.
  const runtime = await openRuntime(f.store);
  let answers;
  let reviews;
  try {
    answers = await runtime.answers();
    reviews = (await runtime.show()).reviews;
  } finally {
    await runtime.close();
  }
  assert.equal(reviews.length, 2, "the store holds one review document per seat");
  assert.deepEqual(
    reviews.map((record) => record.seat),
    ["reviewer", "qa"],
    "each review document names the seat that answered it",
  );
  assert.equal(answers.length, 1, "one attempt answered");
  assert.equal(answers[0]?.answer, WORKER_ANSWER, "the store holds the answer the worker produced");
  const evidence = JSON.parse(answers[0]?.evidence ?? "{}") as {
    diff?: { patch?: string; files?: string[] };
    ticketCheck?: { argv?: string[]; stdout?: string };
  };
  assert.ok(
    (evidence.diff?.patch ?? "").includes("+export const greeting = (name: string): string"),
    "the store holds the diff the guards measured, with the line the worker wrote",
  );
  assert.deepEqual(
    evidence.diff?.files,
    ["src/greeting.ts"],
    "the store holds the files the diff touched",
  );
  assert.deepEqual(
    evidence.ticketCheck?.argv,
    [process.execPath, "-e", "process.exit(0)"],
    "the store holds the receipt of the check that ran",
  );

  // Both conversations, read back from the store after every command closed it.
  const store = await openAttemptStore(f.store);
  try {
    const scanned = await store.storage.scanConversations({}, 10, undefined, BACKGROUND_CONTEXT);
    assert.equal(
      scanned.items.length,
      5,
      "the store holds the worker's conversation, the decision seat's, one per review seat and the detection's",
    );
    const transcripts: { id: string; text: string }[] = [];
    const harness = await Harness.open(
      store.storage,
      { models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      for (const stored of scanned.items) {
        const conversation = await harness.conversation(stored.id, BACKGROUND_CONTEXT);
        if (conversation === undefined) continue;
        const page = await conversation.entries(
          { order: "ascending" },
          200,
          undefined,
          BACKGROUND_CONTEXT,
        );
        transcripts.push({ id: String(stored.id), text: textOfEntries(page.items) });
      }
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }

    const workerTranscript = transcripts.find((entry) => entry.text.includes(WORKER_ANSWER));
    assert.notEqual(workerTranscript, undefined, "an auditor finds the worker's conversation");
    assert.ok(
      workerTranscript?.text.includes("# Attempt 1 (implementer)"),
      "the worker's conversation still holds the question it was asked",
    );
    assert.equal(
      workerTranscript?.id,
      attempt?.conversation,
      "the conversation the store names is the one the worker answered in",
    );
    const deciderTranscript = transcripts.find((entry) => entry.text.includes(DECIDER_ANSWER));
    assert.notEqual(deciderTranscript, undefined, "an auditor finds the decision seat's conversation");
    assert.ok(
      deciderTranscript?.text.includes("## Patch"),
      "the decision seat's conversation still holds the evidence it was handed",
    );
    const reviewerTranscript = transcripts.find((entry) => entry.text.includes(REVIEWER_ANSWER));
    assert.notEqual(reviewerTranscript, undefined, "an auditor finds the reviewer's conversation");
    assert.ok(
      reviewerTranscript?.text.includes("## Patch"),
      "the reviewer's conversation holds the patch it reviewed",
    );
    const qaTranscript = transcripts.find((entry) => entry.text.includes(QA_ANSWER));
    assert.notEqual(qaTranscript, undefined, "an auditor finds the qa seat's conversation");
    assert.ok(
      qaTranscript?.text.includes("## Patch"),
      "the qa seat's conversation holds the patch it reviewed",
    );
    const detectTranscript = transcripts.find((entry) => entry.text.includes("### Findings"));
    assert.notEqual(
      detectTranscript,
      undefined,
      "an auditor finds the detection's conversation, with the block it answered",
    );
    assert.ok(
      detectTranscript?.text.includes("mode: detect"),
      "the detection's conversation holds the envelope it was handed",
    );
  } finally {
    await store.close();
  }

  assert.deepEqual(io.errors, [], "no command wrote to the error stream");
});

test("a decision seat whose contract cannot be read blocks the command with SCHEMA_UNSUPPORTED, naming it, and writes nothing", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const model = modelSeams();
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const walkable: CliSeams = {
    models: model.models,
    environment: model.environment,
    worker: worker.factory,
    planner: scriptedPlanner(),
    reviewer: scriptedReview("reviewer"),
    qa: scriptedReview("qa"),
    clock: () => AT,
  };
  await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    walkable,
  );
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, walkable);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, walkable);
  await main(["advance", ...storeFlags(f), "--from", "implementation"], io, walkable);
  await main(["advance", ...storeFlags(f), "--from", "review"], io, walkable);
  const recorded = await storeDigest(f.store);

  const unreadable = await main(
    ["advance", ...storeFlags(f), "--from", "verdict"],
    io,
    {
      models: model.models,
      environment: model.environment,
      clock: () => AT,
      readFile: async () => {
        throw new Error("ENOENT: no such file or directory");
      },
    },
  );

  assert.equal(unreadable, EXIT_BLOCKED, `the unreadable contract blocks the command: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=verdict code=SCHEMA_UNSUPPORTED/);
  assert.match(
    io.lines.at(-1) ?? "",
    /agents\/coding\/chain-decider\/AGENT\.md/,
    "the block names the document the seat could not be given",
  );
  assert.equal(await storeDigest(f.store), recorded, "a seat built without instructions writes nothing");
});

// --- Behaviour 10: both decision seats are built for the restarts the run counts ---

/** One faux provider's answer, as the decision seat's text document. */
function documentText(verdict: "verified" | "partial" | "escalate"): string {
  return verdict === "escalate"
    ? '{"decision": "escalate", "reason": "the appeal must weigh this change"}'
    : `{"decision": "verdict", "verdict": "${verdict}", "summary": "the seat answered ${verdict}"}`;
}

test("advance --from verdict builds both decision seats with the run's --restart-limit", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const limit = String(RESTART_LIMIT);
  // The worker, the planner and the two review seats are scripted, so the only
  // conversations the store holds are the ones the two decision seats keep.
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const model = modelSeams();
  const walkable: CliSeams = {
    models: model.models,
    environment: model.environment,
    worker: worker.factory,
    planner: scriptedPlanner(),
    reviewer: scriptedReview("reviewer"),
    qa: scriptedReview("qa"),
    clock: () => AT,
  };

  const started = await main(
    [
      "init",
      ...storeFlags(f),
      "--restart-limit",
      limit,
      "--run",
      "run-1",
      "--goal",
      f.goal,
      "--branch",
      "main",
      "--base",
      f.baseCommit,
    ],
    io,
    walkable,
  );
  assert.equal(started, EXIT_ADVANCED, `init: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, walkable);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, walkable);
  await main(["advance", ...storeFlags(f), "--from", "implementation"], io, walkable);
  await main(["advance", ...storeFlags(f), "--from", "review"], io, walkable);

  // Two decision seats the shell builds itself: the ordinary one escalates and the
  // appeal answers, so both are consulted and both keep a conversation.
  const ordinary = fauxProvider({ provider: "faux-decider" });
  const appeal = fauxProvider({ provider: "faux-decider-strong" });
  const models = model.models;
  models.setProvider(ordinary.provider);
  models.setProvider(appeal.provider);
  ordinary.setResponses([fauxAssistantMessage([fauxText(documentText("escalate"))])]);
  appeal.setResponses([fauxAssistantMessage([fauxText(documentText("verified"))])]);
  const verdict = await main(
    ["advance", ...storeFlags(f), "--restart-limit", limit, "--from", "verdict"],
    io,
    {
      models,
      environment: {
        ...model.environment,
        [DECIDER_PROVIDER]: ordinary.provider.id,
        [DECIDER_MODEL]: ordinary.getModel().id,
        [DECIDER_STRONG_PROVIDER]: appeal.provider.id,
        [DECIDER_STRONG_MODEL]: appeal.getModel().id,
      },
      clock: () => AT,
    },
  );

  assert.equal(verdict, EXIT_ADVANCED, `advance verdict: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(
    io.lines.at(-1) ?? "",
    /^advanced phase=refactor/,
    "the verdict advances the run and consults no other seat",
  );
  const shown = await main(
    ["show", ...storeFlags(f), "--restart-limit", limit],
    io,
    walkable,
  );
  assert.equal(shown, EXIT_ADVANCED);
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    rounds?: { view?: { restartLimit?: number } }[];
  };
  assert.equal(
    printed.rounds?.at(-1)?.view?.restartLimit,
    RESTART_LIMIT,
    "the run is walked under the limit the flag names",
  );

  const store = await openAttemptStore(f.store);
  try {
    const scanned = await store.storage.scanConversations({}, 10, undefined, BACKGROUND_CONTEXT);
    assert.equal(
      scanned.items.length,
      2,
      "the store holds one conversation per decision seat and no other",
    );
    const harness = await Harness.open(
      store.storage,
      { models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      const recorded: (number | null)[] = [];
      for (const conversation of scanned.items) {
        const snapshot = await harness.snapshot(
          ATTEMPT_RESTART_LIMIT,
          conversation.id,
          BACKGROUND_CONTEXT,
        );
        recorded.push(snapshot?.restartLimit ?? null);
      }
      assert.deepEqual(
        recorded,
        [RESTART_LIMIT, RESTART_LIMIT],
        "both decision seats are built with the limit the run's --restart-limit names",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }
});

// --- Behaviour 4: the journal is gone, and nothing names it ---

/** The shell's own source, read from disk, so a name no run can observe is still checked. */
async function cliSource(): Promise<string> {
  return await readFile(fileURLToPath(new URL("../src/cli.ts", import.meta.url)), "utf8");
}

test("the shell names no journal: the store is the whole record, and no option points at a file beside it", async () => {
  const source = await cliSource();
  assert.equal(
    /journal/i.test(source),
    false,
    "no code path of the shell names a journal file, so no option names a file that no longer exists",
  );
  assert.equal(
    /journal/i.test(USAGE),
    false,
    "the usage describes what the shell does, and the journal it used to keep is not part of it",
  );
});

// --- Behaviour 8: the shell exposes the pipeline, one step per command ---

test("the CLI walks a run from init to a completed verdict and gives each command its own exit code", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const io = recording();
  const seams = seamsFor(worker, scriptedDecider("verified"));

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(started, EXIT_ADVANCED, `init: ${io.errors.join(" ")}`);
  assert.match(io.lines[0] ?? "", /^initialised phase=ticket/, "init says what it did");

  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED, "show prints the view");
  assert.match(io.lines.at(-1) ?? "", /"phase":"ticket"/, "show reports the phase the run is in");

  const stale = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, seams);
  assert.equal(stale, EXIT_REFUSED, "a request for another phase is refused");
  assert.match(io.lines.at(-1) ?? "", /code=INVALID_TRANSITION/);

  const approved = await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  assert.equal(approved, EXIT_ADVANCED, `approve-goal: ${io.errors.join(" ")}`);
  assert.match(io.lines.at(-1) ?? "", /^approved/, "approve-goal says it recorded the approval");

  const ticket = await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);
  assert.equal(ticket, EXIT_ADVANCED);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=implementation/, "advance names the phase it reached");

  const implementation = await main(
    ["advance", ...storeFlags(f), "--from", "implementation"],
    io,
    seams,
  );
  assert.equal(implementation, EXIT_ADVANCED, `advance implementation: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=review/);

  const review = await main(["advance", ...storeFlags(f), "--from", "review"], io, seams);
  assert.equal(review, EXIT_ADVANCED, `advance review: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=verdict/);

  const verdict = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, seams);
  assert.equal(verdict, EXIT_ADVANCED, `advance verdict: ${io.lines.at(-1)}`);
  assert.match(
    io.lines.at(-1) ?? "",
    /^advanced phase=refactor/,
    "the verdict hands the run to the refactor phase",
  );

  const closed = await main(["advance", ...storeFlags(f), "--from", "refactor"], io, seams);
  assert.equal(closed, EXIT_ADVANCED, `advance refactor: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^completed phase=refactor verdict=verified/);

  await main(["show", ...storeFlags(f)], io, seams);
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    rounds?: { view?: { status?: string; verdict?: string } }[];
  };
  const view = printed.rounds?.at(-1)?.view ?? {};
  assert.equal(view.status, "completed", "show reports the closed lifecycle");
  assert.equal(view.verdict, "verified", "show reports the verdict it closed with");

  const again = await main(
    ["init", ...storeFlags(f), "--run", "run-2", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(again, EXIT_REFUSED, "a second run over the same store is refused");

  const idle = await main(["resume", ...storeFlags(f)], io, seams);
  assert.equal(idle, EXIT_BLOCKED, "a run with nothing to resume is blocked, not refused");
  assert.match(io.lines.at(-1) ?? "", /^blocked/);
});

// --- T56: `show` prints the chain, read through the read-only projection ---

test("T56: show prints the chain view of the store, with its rounds and their artifacts, and printing writes nothing", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const io = recording();
  const seams = seamsFor(worker, scriptedDecider("verified"));

  await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  for (const from of ["ticket", "implementation", "review", "verdict", "refactor"]) {
    const step = await main(["advance", ...storeFlags(f), "--from", from], io, seams);
    assert.equal(step, EXIT_ADVANCED, `advance from ${from}: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  }

  const before = await storeDigest(f.store);
  const shown = await main(["show", ...storeFlags(f)], io, seams);
  const after = await storeDigest(f.store);

  assert.equal(shown, EXIT_ADVANCED, "show reads the chain it prints");
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    chainId?: string;
    rounds?: {
      round?: number;
      runId?: string;
      store?: string;
      judgedArtifactSha256?: string | null;
      sealedArtifactSha256?: string | null;
      ending?: { kind?: string; candidates?: string[] } | null;
      view?: { status?: string; verdict?: string; judgement?: { artifactSha256?: string } | null };
    }[];
  };
  assert.equal(printed.chainId, "run-1", "the printed view is the chain the run belongs to");
  assert.equal(printed.rounds?.length, 1, "the chain of this run is one round");

  const round = printed.rounds?.[0];
  assert.equal(round?.round, 1, "the round carries the place it holds in the chain");
  assert.equal(round?.runId, "run-1", "and the run it holds");
  assert.equal(round?.store, f.store, "and the store it is read from");
  assert.deepEqual(
    round?.ending,
    { kind: "nothing" },
    "the detection found nothing above the threshold, so the chain ended with nothing to do",
  );
  assert.match(
    round?.judgedArtifactSha256 ?? "",
    /^[0-9a-f]{64}$/,
    "the round carries the artifact the decision seat judged",
  );
  assert.equal(
    round?.sealedArtifactSha256,
    round?.view?.judgement?.artifactSha256,
    "and the artifact it closed with, which is the seal its judgement records",
  );
  assert.notEqual(
    round?.judgedArtifactSha256,
    round?.sealedArtifactSha256,
    "the change the seat judged and the area the detection sealed are two artifacts, not one",
  );
  assert.equal(round?.view?.status, "completed", "the round carries the run view inside the chain view");
  assert.equal(round?.view?.verdict, "verified", "and the verdict the run closed with");
  assert.equal(after, before, "printing the chain writes nothing to the store");
});

// --- Behaviour 9: the view `show` prints is the record the store holds ---

test("show prints the transitions and the receipts the store holds, so the record is read from the artifact alone", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const io = recording();
  const seams = seamsFor(worker, scriptedDecider("verified"));

  await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);

  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED, "show reads the run it prints");
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    rounds?: {
      view?: {
        history?: { revision?: number; outcome?: string }[];
        receipts?: { requestId?: string; revision?: number; artifactSha256?: string }[];
      };
    }[];
  };
  const printedView = printed.rounds?.at(-1)?.view ?? {};
  assert.deepEqual(
    printedView.history?.map((entry) => entry.outcome),
    ["admitted", "advanced"],
    "the printed view carries the transitions the run document holds, in order",
  );
  assert.deepEqual(
    printedView.receipts,
    [{ requestId: "advance@1", revision: 2, artifactSha256: sha256Hex(goalText()) }],
    "the printed view carries the receipts the store holds, with their request ids, revisions and artifacts",
  );

  // A second reading process prints the same record: nothing is kept between reads.
  const again = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(again, EXIT_ADVANCED, "the second read is not blocked");
  const reread = JSON.parse(io.lines.at(-1) ?? "{}") as typeof printed;
  const rereadView = reread.rounds?.at(-1)?.view ?? {};
  assert.deepEqual(rereadView.history, printedView.history, "a second process prints the same transitions");
  assert.deepEqual(rereadView.receipts, printedView.receipts, "a second process prints the same receipts");
});

test("the CLI refuses an unknown command with the usage, and a store it cannot read as blocked", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const seams = seamsFor(scriptedWorker(f.root, []), scriptedDecider("verified"));

  const unknown = await main(["promote", ...storeFlags(f)], io, seams);
  assert.equal(unknown, EXIT_REFUSED, "an unknown command is refused");
  assert.ok(io.errors.join("\n").includes(USAGE), "the refusal carries the usage");

  const missing = await main(["show", "--store", join(f.root, "absent.sqlite"), "--workspace", f.root], io, seams);
  assert.equal(missing, EXIT_BLOCKED, "a store that holds no run is blocked, not refused");
});

test("a run that completes without a passing verdict exits non-zero", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const io = recording();
  const seams = seamsFor(worker, scriptedDecider("partial"));

  await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "implementation"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "review"], io, seams);
  const verdict = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, seams);
  assert.equal(verdict, EXIT_ADVANCED, `advance verdict: ${io.lines.at(-1)}`);
  const closed = await main(["advance", ...storeFlags(f), "--from", "refactor"], io, seams);

  assert.equal(closed, EXIT_REFUSED, "a partial verdict is not a passing outcome");
  assert.match(io.lines.at(-1) ?? "", /^completed phase=refactor verdict=partial/);
});

// --- The step's own commands: the run is started on a goal, and `--goal` is the flag ---

test("init --goal starts a run from a goal document, and init --ticket is refused with the usage", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const seams: CliSeams = { environment: NO_MODEL_VARIABLES, clock: () => AT };

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(
    started,
    EXIT_ADVANCED,
    `init starts a run from a goal: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^initialised phase=ticket/, "init says what it did");

  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED, "show reads the run init wrote");
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    rounds?: { view?: { request?: string } }[];
  };
  assert.ok(
    (printed.rounds?.at(-1)?.view?.request ?? "").includes(GOAL_PROSE),
    "the run is bound to the goal bytes the command was pointed at",
  );

  const retiredStore = join(dirname(f.store), "retired.sqlite");
  const retired = await main(
    [
      "init",
      "--store",
      retiredStore,
      "--workspace",
      f.root,
      "--run",
      "run-1",
      "--ticket",
      f.goal,
      "--branch",
      "main",
      "--base",
      f.baseCommit,
    ],
    io,
    seams,
  );
  assert.equal(retired, EXIT_REFUSED, "init --ticket is refused, not walked");
  assert.ok(io.errors.join("\n").includes(USAGE), "the refusal carries the usage");
  assert.equal(
    await storeExists(retiredStore),
    false,
    "a command line the shell cannot run writes nothing at all",
  );
});

test("approve-goal records the approval with no model pair at all, and approve-ticket is refused with the usage and writes nothing", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const seams: CliSeams = { environment: NO_MODEL_VARIABLES, clock: () => AT };

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(
    started,
    EXIT_ADVANCED,
    `init starts the run the gate approves: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );

  const approved = await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, seams);
  assert.equal(
    approved,
    EXIT_ADVANCED,
    `approve-goal records the approval without a model pair: ${io.lines.at(-1)}${io.errors.join(" ")}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^approved/);
  assert.equal(
    /MODEL_UNAVAILABLE/.test([...io.lines, ...io.errors].join("\n")),
    false,
    "approving a goal resolves no model pair",
  );

  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED, "show reads the approval the gate recorded");
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    rounds?: { view?: { approval?: { approver?: string } | null } }[];
  };
  const view = printed.rounds?.at(-1)?.view ?? {};
  assert.equal(view.approval?.approver, "pablo", "the record holds the approval approve-goal granted");

  const recorded = await storeDigest(f.store);
  const retiredStore = join(dirname(f.store), "retired.sqlite");
  const retired = await main(
    ["approve-ticket", "--store", retiredStore, "--workspace", f.root, "--approver", "pablo"],
    io,
    seams,
  );
  assert.equal(retired, EXIT_REFUSED, "approve-ticket is refused, not walked");
  assert.ok(io.errors.join("\n").includes(USAGE), "the refusal carries the usage");
  assert.equal(
    await storeExists(retiredStore),
    false,
    "a command this shell cannot run opens no store",
  );
  assert.equal(await storeDigest(f.store), recorded, "a command this shell cannot run writes nothing to the record");
});

test("advance --from refactor blocks with MODEL_UNAVAILABLE on an unset ATELIER_REFACTOR pair, names the variable and writes nothing", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const model = modelSeams();
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);

  // Every pair but the detection's is configured: the run is walked to the refactor
  // phase through the shell's own worker, two review seats and decision seat.
  const walked: CliSeams = {
    models: model.models,
    environment: model.environment,
    worker: worker.factory,
    planner: scriptedPlanner(),
    reviewer: scriptedReview("reviewer"),
    qa: scriptedReview("qa"),
    decider: scriptedDecider("verified"),
    deciderStrong: scriptedDecider("verified"),
    clock: () => AT,
  };
  await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    walked,
  );
  await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, walked);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, walked);
  await main(["advance", ...storeFlags(f), "--from", "implementation"], io, walked);
  await main(["advance", ...storeFlags(f), "--from", "review"], io, walked);
  const atRefactor = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, walked);
  assert.equal(atRefactor, EXIT_ADVANCED, `advance verdict: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=refactor/);

  const recorded = await storeDigest(f.store);
  assert.equal(DETECT_MODEL_VARIABLE, "ATELIER_REFACTOR_MODEL", "the detection's pair is named after its seat");
  const blockedStep = await main(["advance", ...storeFlags(f), "--from", "refactor"], io, {
    models: model.models,
    environment: model.environment,
    clock: () => AT,
  });

  assert.equal(
    blockedStep,
    EXIT_BLOCKED,
    `the refactor phase blocks on the detection's missing pair: ${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=refactor code=MODEL_UNAVAILABLE/);
  assert.match(
    io.lines.at(-1) ?? "",
    new RegExp(DETECT_MODEL_VARIABLE),
    "the block names the variable the detection's pair is read from",
  );
  assert.equal(await storeDigest(f.store), recorded, "a blocked refactor phase writes nothing to the record");
});

test("each phase resolves only the pairs its own step consults, so a phase whose pair is missing blocks before it writes", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const model = modelSeams();
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);

  // The environment every seat is configured with, and three reductions of it: the
  // pairs a phase does not consult are named in none of them.
  const withoutPlanner = { ...model.environment };
  delete withoutPlanner[PLANNER_PROVIDER_VARIABLE];
  delete withoutPlanner[PLANNER_MODEL_VARIABLE];
  const plannerOnly = { ...model.environment };
  delete plannerOnly[WORKER_PROVIDER_VARIABLE];
  delete plannerOnly[WORKER_MODEL_VARIABLE];
  delete plannerOnly[DECIDER_PROVIDER];
  delete plannerOnly[DECIDER_MODEL];
  delete plannerOnly[DECIDER_STRONG_PROVIDER];
  delete plannerOnly[DECIDER_STRONG_MODEL];
  const workerOnly = { ...model.environment };
  delete workerOnly[DECIDER_PROVIDER];
  delete workerOnly[DECIDER_MODEL];
  delete workerOnly[DECIDER_STRONG_PROVIDER];
  delete workerOnly[DECIDER_STRONG_MODEL];
  delete workerOnly[PLANNER_PROVIDER_VARIABLE];
  delete workerOnly[PLANNER_MODEL_VARIABLE];
  delete workerOnly[REVIEWER_PROVIDER_VARIABLE];
  delete workerOnly[REVIEWER_MODEL_VARIABLE];
  delete workerOnly[QA_PROVIDER_VARIABLE];
  delete workerOnly[QA_MODEL_VARIABLE];

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--goal", f.goal, "--branch", "main", "--base", f.baseCommit],
    io,
    { models: model.models, environment: withoutPlanner, clock: () => AT },
  );
  assert.equal(started, EXIT_ADVANCED, `init resolves no pair: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  const approved = await main(["approve-goal", ...storeFlags(f), "--approver", "pablo"], io, {
    models: model.models,
    environment: withoutPlanner,
    clock: () => AT,
  });
  assert.equal(approved, EXIT_ADVANCED, `approve-goal resolves no pair: ${io.errors.join(" ")}${io.lines.at(-1)}`);

  // The ticket phase consults the planner and no other seat: the worker's pair and
  // the decision seats' are configured, and the step still blocks on the one it consults.
  const atTicket = await storeDigest(f.store);
  const unplanned = await main(["advance", ...storeFlags(f), "--from", "ticket"], io, {
    models: model.models,
    environment: withoutPlanner,
    clock: () => AT,
  });
  assert.equal(
    unplanned,
    EXIT_BLOCKED,
    `the ticket phase blocks on the planner's missing pair: ${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=ticket code=MODEL_UNAVAILABLE/);
  assert.match(
    io.lines.at(-1) ?? "",
    new RegExp(PLANNER_MODEL_VARIABLE),
    "the block names the pair the ticket phase consults",
  );
  assert.equal(await storeDigest(f.store), atTicket, "a blocked ticket phase writes nothing to the record");

  // With the planner's pair configured the ticket phase derives and advances, and
  // the seat is the scripted one: this case is about which pairs resolve, and the
  // derivation itself is another case's subject.
  const walked = await main(["advance", ...storeFlags(f), "--from", "ticket"], io, {
    models: model.models,
    environment: plannerOnly,
    planner: scriptedPlanner(),
    clock: () => AT,
  });
  assert.equal(
    walked,
    EXIT_ADVANCED,
    `the ticket phase advances on the planner's pair: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=implementation/);

  // The implementation phase consults the worker alone: the planner's pair is
  // configured and the worker's is not, and the step blocks naming the worker.
  const atImplementation = await storeDigest(f.store);
  const unworked = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, {
    models: model.models,
    environment: plannerOnly,
    clock: () => AT,
  });
  assert.equal(
    unworked,
    EXIT_BLOCKED,
    `the implementation phase blocks on the worker's missing pair: ${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=implementation code=MODEL_UNAVAILABLE/);
  assert.match(
    io.lines.at(-1) ?? "",
    new RegExp(WORKER_MODEL_VARIABLE),
    "the block names the pair the implementation phase consults",
  );
  assert.equal(
    await storeDigest(f.store),
    atImplementation,
    "a blocked implementation phase writes nothing to the record",
  );

  const attempted = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, {
    models: model.models,
    environment: workerOnly,
    worker: worker.factory,
    clock: () => AT,
  });
  assert.equal(
    attempted,
    EXIT_ADVANCED,
    `the implementation phase advances on the worker's pair: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=review/);

  // The review phase consults the worker and both review seats: the worker's pair is
  // configured and neither review seat's is, so the step blocks naming the seat that
  // has no pair of its own.
  const atReview = await storeDigest(f.store);
  const unreviewed = await main(["advance", ...storeFlags(f), "--from", "review"], io, {
    models: model.models,
    environment: workerOnly,
    clock: () => AT,
  });
  assert.equal(
    unreviewed,
    EXIT_BLOCKED,
    `the review phase blocks on the review seats' missing pairs: ${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=review code=MODEL_UNAVAILABLE/);
  assert.match(
    io.lines.at(-1) ?? "",
    new RegExp(REVIEWER_MODEL_VARIABLE),
    "the block names the pair the review phase consults",
  );
  assert.equal(await storeDigest(f.store), atReview, "a blocked review phase writes nothing to the record");

  const reviewed = await main(["advance", ...storeFlags(f), "--from", "review"], io, {
    models: model.models,
    environment: workerOnly,
    reviewer: scriptedReview("reviewer"),
    qa: scriptedReview("qa"),
    clock: () => AT,
  });
  assert.equal(
    reviewed,
    EXIT_ADVANCED,
    `the review phase advances on its own pairs: ${io.errors.join(" ")}${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=verdict/);

  // The verdict phase consults both decision seats and no other seat: with neither
  // of their pairs configured it blocks naming the ordinary one, and with the
  // ordinary one configured alone it blocks naming the appeal.
  const atVerdict = await storeDigest(f.store);
  const undecided = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, {
    models: model.models,
    environment: workerOnly,
    clock: () => AT,
  });
  assert.equal(
    undecided,
    EXIT_BLOCKED,
    `the verdict phase blocks on the ordinary seat's missing pair: ${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=verdict code=MODEL_UNAVAILABLE/);
  assert.match(
    io.lines.at(-1) ?? "",
    new RegExp(DECIDER_MODEL),
    "the block names the pair the verdict phase consults first",
  );
  assert.equal(await storeDigest(f.store), atVerdict, "a blocked verdict phase writes nothing to the record");

  const withoutAppeal = { ...workerOnly };
  withoutAppeal[DECIDER_PROVIDER] = model.environment[DECIDER_PROVIDER] ?? "";
  withoutAppeal[DECIDER_MODEL] = model.environment[DECIDER_MODEL] ?? "";
  const unappealed = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, {
    models: model.models,
    environment: withoutAppeal,
    clock: () => AT,
  });
  assert.equal(
    unappealed,
    EXIT_BLOCKED,
    `the verdict phase blocks on the appeal seat's missing pair: ${io.lines.at(-1)}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^blocked phase=verdict code=MODEL_UNAVAILABLE/);
  assert.match(
    io.lines.at(-1) ?? "",
    new RegExp(DECIDER_STRONG_MODEL),
    "the block names the appeal seat the verdict phase is configured with",
  );
  assert.equal(
    await storeDigest(f.store),
    atVerdict,
    "a verdict phase blocked on its appeal seat writes nothing to the record",
  );
});
