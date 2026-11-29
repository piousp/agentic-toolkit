/**
 * The CLI: a thin shell over the pipeline.
 *
 * Every case drives the shell in process over a real git repository and a real
 * store in a throwaway directory. Which seam a case replaces is the case's own
 * subject: a case about one command replaces the model boundaries and the clock,
 * a case about the boundaries themselves lets the shell build them from the
 * environment it is handed, and the walk from init to verdict replaces neither the
 * worker driver nor the judge's seat, so both are the ones the shell builds.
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
import { openAttemptStore } from "../src/harness.ts";
import { VERDICT_TOOL } from "../src/judge.ts";
import type { JudgeDriver } from "../src/judge.ts";
import type { AttemptDriver } from "../src/agents.ts";
import { openRuntime } from "../src/runtime.ts";
import type { JudgeSeat, WorkerFactory } from "../src/pipeline.ts";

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
  readonly ticket: string;
  readonly baseCommit: string;
}

const COMMITTED_GREETING = 'export const greeting = (): string => "hello";\n';
const NEW_GREETING =
  'export const greeting = (name: string): string => `hello ${name}`;\n';

function ticketText(): string {
  return JSON.stringify({
    schemaVersion: 1,
    id: "T-001",
    title: "Add a greeting function",
    objective: "Expose greet(name) in the public API.",
    testIntent: "greet returns a greeting for a name.",
    allowedPaths: ["src/greeting.ts"],
    contextPaths: ["src/index.ts"],
    check: {
      argv: [process.execPath, "-e", "process.exit(0)"],
      cwd: ".",
      timeoutMs: 20_000,
    },
  });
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
  const ticket = join(directory, "ticket.json");
  await writeFile(ticket, ticketText(), "utf8");
  return {
    root: await realpath(created),
    store: join(directory, "store.sqlite"),
    ticket,
    baseCommit: head.stdout.trim(),
  };
}

// --- The model boundaries, replaced ---

/**
 * The model client the shell is handed, and an environment naming the four values
 * it reads the two pairs from: the catalog and the environment a caller configures.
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
      [JUDGE_PROVIDER]: pair.provider,
      [JUDGE_MODEL]: pair.modelId,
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

function scriptedJudge(verdict: "verified" | "partial"): JudgeSeat {
  const document = {
    schemaVersion: 1,
    verdict,
    summary: `the judge answers ${verdict}`,
    findings:
      verdict === "verified"
        ? []
        : [{ area: "risk", path: "src/greeting.ts", message: "no check covers a missing name" }],
  };
  const driver: JudgeDriver = {
    async open(change: AgentChange) {
      const id = "judge-consultation-1";
      return {
        id,
        async ask(_question: string): Promise<string> {
          const surface = change.tools as readonly ToolRegistration[];
          const emit = surface.find((tool) => tool.name === VERDICT_TOOL);
          if (emit === undefined) throw new Error("the judge's surface carries no emit_verdict");
          await emit.execute(document as object, {} as unknown as ToolExecutionApi, BACKGROUND_CONTEXT);
          return "JUDGE-ANSWER";
        },
      };
    },
  };
  return { model: { provider: "judge-provider", modelId: "judge-model" }, driver };
}

function seamsFor(
  worker: ScriptedWorker,
  judge: JudgeSeat,
): CliSeams {
  const model = modelSeams();
  return {
    models: model.models,
    environment: model.environment,
    worker: worker.factory,
    judge,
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
 * The two variables the judge's pair is read from, named here as the shell's own
 * contract: a caller configures a run by naming them, so a test that drives the
 * shell as a caller does names them and nothing else.
 */
const JUDGE_PROVIDER = "ATELIER_JUDGE_PROVIDER";
const JUDGE_MODEL = "ATELIER_JUDGE_MODEL";

test("a model pair the environment does not name blocks the step that consults it before anything is written, and a pair the catalog does not hold blocks it the same way", async (context) => {
  const f = await fixture(context);
  const io = recording();
  // The catalog the shell builds for itself: no model client is injected here, so
  // what resolves the pairs is the catalog a caller's process gets.
  const catalog = builtinModels();
  const [workerPair, judgePair] = catalog.getModels();
  assert.notEqual(workerPair, undefined, "the catalog holds a model to name for the worker");
  assert.notEqual(judgePair, undefined, "the catalog holds a model to name for the judge");
  if (workerPair === undefined || judgePair === undefined) return;

  const present: Record<string, string> = {
    [WORKER_PROVIDER_VARIABLE]: workerPair.provider,
    [WORKER_MODEL_VARIABLE]: workerPair.id,
    [JUDGE_PROVIDER]: judgePair.provider,
    [JUDGE_MODEL]: judgePair.id,
  };
  const initAt = (store: string, run: string): string[] => [
    "init",
    "--store",
    store,
    "--workspace",
    f.root,
    "--run",
    run,
    "--ticket",
    f.ticket,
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
  delete unset[JUDGE_MODEL];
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
  assert.match(io.lines.at(-1) ?? "", new RegExp(JUDGE_MODEL), "the block names the variable that is unset");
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

test("with no ATELIER_* variable at all, init, approve-ticket and show read and write the record and none of the three needs a model pair", async (context) => {
  const f = await fixture(context);
  const io = recording();
  // Neither a model client nor an environment is supplied beyond an empty one: the
  // shell builds its own catalog, and no command here may consult a pair from it.
  const seams: CliSeams = { environment: NO_MODEL_VARIABLES, clock: () => AT };

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(
    started,
    EXIT_ADVANCED,
    `init starts a run without a model pair: ${io.lines.at(-1)}${io.errors.join(" ")}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^initialised phase=ticket/);

  const approved = await main(["approve-ticket", ...storeFlags(f), "--approver", "pablo"], io, seams);
  assert.equal(
    approved,
    EXIT_ADVANCED,
    `approve-ticket records the approval without a model pair: ${io.lines.at(-1)}${io.errors.join(" ")}`,
  );
  assert.match(io.lines.at(-1) ?? "", /^approved/);

  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED, `show reads the run without a model pair: ${io.lines.at(-1)}`);
  const view = JSON.parse(io.lines.at(-1) ?? "{}") as {
    phase?: string;
    request?: string;
    approval?: { approver?: string } | null;
  };
  assert.equal(view.phase, "ticket", "show prints the run the two commands left behind");
  assert.equal(view.approval?.approver, "pablo", "show prints the approval the record holds");
  assert.ok(
    (view.request ?? "").includes('"id":"T-001"'),
    "show prints the ticket the run was started on",
  );

  // Not one of the three mentions the boundary it does not resolve.
  const printed = [...io.lines, ...io.errors].join("\n");
  assert.equal(
    /MODEL_UNAVAILABLE/.test(printed),
    false,
    "no command that reads or writes the record reports a model boundary",
  );
  assert.equal(
    /ATELIER_(WORKER|JUDGE)_(PROVIDER|MODEL)/.test(printed),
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
    ["init", ...storeFlags(f), "--run", "run-1", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
    io,
    seamsFor(scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]), scriptedJudge("verified")),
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
    clock: () => AT,
  };
  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(started, EXIT_ADVANCED, `init: ${io.lines.at(-1)}${io.errors.join(" ")}`);
  await main(["approve-ticket", ...storeFlags(f), "--approver", "pablo"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);
  const advanced = await main(["advance", ...storeFlags(f), "--from", "implementation"], io, seams);
  assert.equal(advanced, EXIT_ADVANCED, `the resolved credential walks the step: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=verdict/);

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

/** The answer the judge's faux provider produces once it has emitted its verdict. */
const JUDGE_ANSWER = "JUDGE-ANSWER: the diff does what the ticket asks";

/** The document the judge's faux provider emits through the one action of its surface. */
const VERIFIED_JUDGEMENT = {
  schemaVersion: 1,
  verdict: "verified",
  summary: "the diff does what the ticket asks and the checks hold",
  findings: [],
};

test("the shell walks a run end to end through the real Harness, over a real store and a real repository, with a faux provider standing in for both models", async (context) => {
  const f = await fixture(context);
  const io = recording();

  // Two faux providers in process: one for the worker, one for the judge, so each
  // script is its own flow and no credential or network is involved.
  const worker = fauxProvider({ provider: "faux-worker" });
  const judge = fauxProvider({ provider: "faux-judge" });
  const models = createModels();
  models.setProvider(worker.provider);
  models.setProvider(judge.provider);

  worker.setResponses([
    fauxAssistantMessage([fauxToolCall("write", { path: "src/greeting.ts", content: NEW_GREETING })], {
      stopReason: "toolUse",
    }),
    fauxAssistantMessage([fauxText(WORKER_ANSWER)]),
  ]);
  judge.setResponses([
    fauxAssistantMessage([fauxToolCall(VERDICT_TOOL, VERIFIED_JUDGEMENT)], {
      stopReason: "toolUse",
    }),
    fauxAssistantMessage([fauxText(JUDGE_ANSWER)]),
  ]);

  // Only the model client, the environment and the clock are supplied: the worker
  // driver, the judge's seat, the git executor and the check executor are the ones
  // the shell builds for itself, and the store is a file under the same throwaway
  // directory as the repository.
  const seams: CliSeams = {
    models,
    environment: {
      [WORKER_PROVIDER_VARIABLE]: worker.provider.id,
      [WORKER_MODEL_VARIABLE]: worker.getModel().id,
      [JUDGE_PROVIDER]: judge.provider.id,
      [JUDGE_MODEL]: judge.getModel().id,
    },
    clock: () => AT,
  };

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(started, EXIT_ADVANCED, `init: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^initialised phase=ticket/);

  const approved = await main(["approve-ticket", ...storeFlags(f), "--approver", "pablo"], io, seams);
  assert.equal(approved, EXIT_ADVANCED, `approve-ticket: ${io.errors.join(" ")}${io.lines.at(-1)}`);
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
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=verdict/, "the attempt moved the run to verdict");

  const verdict = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, seams);
  assert.equal(verdict, EXIT_ADVANCED, `advance verdict: ${io.errors.join(" ")}${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^completed phase=verdict verdict=verified/);

  // The run as the store holds it: the read-only projection, over the files the
  // commands left behind.
  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED);
  const view = JSON.parse(io.lines.at(-1) ?? "{}") as {
    status?: string;
    verdict?: string;
    request?: string;
    requestSha256?: string;
    approval?: { approver?: string } | null;
    judgement?: { kind?: string; verdict?: string } | null;
    attempts?: { conversation?: string | null; answer?: string | null }[];
  };
  assert.equal(view.status, "completed", "the lifecycle closed");
  assert.equal(view.verdict, "verified", "the lifecycle closed with the judge's verdict");
  assert.equal(view.approval?.approver, "pablo", "the store holds the human approval");
  assert.equal(
    view.judgement?.verdict,
    "verified",
    "the store holds the judgement the completion was decided on",
  );
  assert.ok(
    (view.request ?? "").includes('"id":"T-001"'),
    "the store holds the ticket the run was started on",
  );
  assert.equal(
    view.requestSha256,
    sha256Hex(view.request ?? ""),
    "the hash on record is the hash of the ticket bytes the store holds",
  );
  const attempt = view.attempts?.[0];
  assert.notEqual(attempt?.conversation, null, "the store names the worker's conversation");

  // The receipts and the diff the guards measured, and the answer the worker gave,
  // as the runtime publishes them: `show` reads no answer, by design.
  const runtime = await openRuntime(f.store);
  let answers;
  try {
    answers = await runtime.answers();
  } finally {
    await runtime.close();
  }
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
    assert.equal(scanned.items.length, 2, "the store holds the worker's conversation and the judge's");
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
    const judgeTranscript = transcripts.find((entry) => entry.text.includes(JUDGE_ANSWER));
    assert.notEqual(judgeTranscript, undefined, "an auditor finds the judge's conversation");
    assert.ok(
      judgeTranscript?.text.includes("## Final diff"),
      "the judge's conversation still holds the evidence it was handed",
    );
  } finally {
    await store.close();
  }

  assert.deepEqual(io.errors, [], "no command wrote to the error stream");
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
  const seams = seamsFor(worker, scriptedJudge("verified"));

  const started = await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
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

  const approved = await main(["approve-ticket", ...storeFlags(f), "--approver", "pablo"], io, seams);
  assert.equal(approved, EXIT_ADVANCED, `approve-ticket: ${io.errors.join(" ")}`);
  assert.match(io.lines.at(-1) ?? "", /^approved/, "approve-ticket says it recorded the approval");

  const ticket = await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);
  assert.equal(ticket, EXIT_ADVANCED);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=implementation/, "advance names the phase it reached");

  const implementation = await main(
    ["advance", ...storeFlags(f), "--from", "implementation"],
    io,
    seams,
  );
  assert.equal(implementation, EXIT_ADVANCED, `advance implementation: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^advanced phase=verdict/);

  const verdict = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, seams);
  assert.equal(verdict, EXIT_ADVANCED, `advance verdict: ${io.lines.at(-1)}`);
  assert.match(io.lines.at(-1) ?? "", /^completed phase=verdict verdict=verified/);

  await main(["show", ...storeFlags(f)], io, seams);
  const view = JSON.parse(io.lines.at(-1) ?? "{}") as { status?: string; verdict?: string };
  assert.equal(view.status, "completed", "show reports the closed lifecycle");
  assert.equal(view.verdict, "verified", "show reports the verdict it closed with");

  const again = await main(
    ["init", ...storeFlags(f), "--run", "run-2", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  assert.equal(again, EXIT_REFUSED, "a second run over the same store is refused");

  const idle = await main(["resume", ...storeFlags(f)], io, seams);
  assert.equal(idle, EXIT_BLOCKED, "a run with nothing to resume is blocked, not refused");
  assert.match(io.lines.at(-1) ?? "", /^blocked/);
});

// --- Behaviour 9: the view `show` prints is the record the store holds ---

test("show prints the transitions and the receipts the store holds, so the record is read from the artifact alone", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f.root, [{ path: "src/greeting.ts", content: NEW_GREETING }]);
  const io = recording();
  const seams = seamsFor(worker, scriptedJudge("verified"));

  await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  await main(["approve-ticket", ...storeFlags(f), "--approver", "pablo"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);

  const shown = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(shown, EXIT_ADVANCED, "show reads the run it prints");
  const printed = JSON.parse(io.lines.at(-1) ?? "{}") as {
    history?: { revision?: number; outcome?: string }[];
    receipts?: { requestId?: string; revision?: number }[];
  };
  assert.deepEqual(
    printed.history?.map((entry) => entry.outcome),
    ["admitted", "advanced"],
    "the printed view carries the transitions the run document holds, in order",
  );
  assert.deepEqual(
    printed.receipts,
    [{ requestId: "advance@1", revision: 2 }],
    "the printed view carries the receipts the store holds, with their request ids and revisions",
  );

  // A second reading process prints the same record: nothing is kept between reads.
  const again = await main(["show", ...storeFlags(f)], io, seams);
  assert.equal(again, EXIT_ADVANCED, "the second read is not blocked");
  const reread = JSON.parse(io.lines.at(-1) ?? "{}") as typeof printed;
  assert.deepEqual(reread.history, printed.history, "a second process prints the same transitions");
  assert.deepEqual(reread.receipts, printed.receipts, "a second process prints the same receipts");
});

test("the CLI refuses an unknown command with the usage, and a store it cannot read as blocked", async (context) => {
  const f = await fixture(context);
  const io = recording();
  const seams = seamsFor(scriptedWorker(f.root, []), scriptedJudge("verified"));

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
  const seams = seamsFor(worker, scriptedJudge("partial"));

  await main(
    ["init", ...storeFlags(f), "--run", "run-1", "--ticket", f.ticket, "--branch", "main", "--base", f.baseCommit],
    io,
    seams,
  );
  await main(["approve-ticket", ...storeFlags(f), "--approver", "pablo"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "ticket"], io, seams);
  await main(["advance", ...storeFlags(f), "--from", "implementation"], io, seams);
  const verdict = await main(["advance", ...storeFlags(f), "--from", "verdict"], io, seams);

  assert.equal(verdict, EXIT_REFUSED, "a partial verdict is not a passing outcome");
  assert.match(io.lines.at(-1) ?? "", /^completed phase=verdict verdict=partial/);
});
