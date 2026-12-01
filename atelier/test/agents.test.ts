import assert from "node:assert/strict";
import { access, mkdir, mkdtemp, readFile, realpath, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import type { Api, Model } from "@earendil-works/pi-ai";
import { createRegistry } from "@earendil-works/pi-durable";
import type {
  AgentChange,
  ToolExecutionApi,
  ToolRegistration,
} from "@earendil-works/pi-durable";
import { NodeExecutionEnv } from "@earendil-works/pi-durable/env/node";
import { createBashTool } from "@earendil-works/pi-durable/tools";

import {
  WORKER_MODEL_VARIABLE,
  WORKER_PROVIDER_VARIABLE,
  WorkerRefused,
  createWorkerTools,
  installWorkerSurface,
  readScope,
  resolveReadPath,
  resolveWorkerModel,
  resolveWritePath,
  runAttempt,
  writeScope,
} from "../src/agents.ts";
import type {
  AttemptConversation,
  AttemptDriver,
  AttemptResult,
  ExecutionContext,
  ModelLibrary,
  WorkerCheck,
  WorkerScope,
  WorkerSetup,
} from "../src/agents.ts";
import type { CheckReceipt } from "../src/guards.ts";
import type { AttemptPolicyDoc, Ticket } from "../src/schema.ts";

// --- The model client, as a recording double ---

/**
 * A model client that records the pair it was asked for. The worker's
 * configuration is only observable through what the client receives, so the
 * double keeps every question instead of answering from a catalog.
 */
interface RecordingLibrary extends ModelLibrary {
  readonly asked: { provider: string; modelId: string }[];
}

function recordingLibrary(knowsPair = true): RecordingLibrary {
  const asked: { provider: string; modelId: string }[] = [];
  return {
    asked,
    getModel(provider: string, modelId: string): Model<Api> | undefined {
      asked.push({ provider, modelId });
      // The pair is the whole claim of this test: no catalog is consulted.
      return knowsPair ? ({} as Model<Api>) : undefined;
    },
  };
}

const environment = (
  entries: Readonly<Record<string, string | undefined>>,
): Readonly<Record<string, string | undefined>> => entries;

/** A refusal names the closed code and touches no catalog. */
function expectUnavailable(
  result: ReturnType<typeof resolveWorkerModel>,
): void {
  assert.equal(result.ok, false, "the worker must fail closed, not pick a default");
  if (result.ok) return;
  assert.equal(result.error[0]?.code, "MODEL_UNAVAILABLE");
}

// --- Behaviour 1: the model comes from the environment, never from a literal ---

test("a worker with no configured provider and no configured model fails closed", () => {
  const library = recordingLibrary();
  const resolved = resolveWorkerModel(environment({}), library);
  expectUnavailable(resolved);
  assert.deepEqual(library.asked, [], "no pair may be looked up when none was configured");
});

test("a worker configured with a provider but no model fails closed", () => {
  const library = recordingLibrary();
  const resolved = resolveWorkerModel(
    environment({ [WORKER_PROVIDER_VARIABLE]: "some-provider" }),
    library,
  );
  expectUnavailable(resolved);
  assert.deepEqual(library.asked, []);
});

test("a worker configured with a model but no provider fails closed", () => {
  const library = recordingLibrary();
  const resolved = resolveWorkerModel(
    environment({ [WORKER_MODEL_VARIABLE]: "some-model" }),
    library,
  );
  expectUnavailable(resolved);
  assert.deepEqual(library.asked, []);
});

test("the configured provider and model are the pair the model client receives", () => {
  const library = recordingLibrary();
  const resolved = resolveWorkerModel(
    environment({
      [WORKER_PROVIDER_VARIABLE]: "configured-provider",
      [WORKER_MODEL_VARIABLE]: "configured-model",
    }),
    library,
  );
  assert.equal(resolved.ok, true);
  if (!resolved.ok) return;
  assert.deepEqual(
    resolved.value,
    { provider: "configured-provider", modelId: "configured-model" },
    "the worker runs with the configured pair, verbatim",
  );
  assert.deepEqual(
    library.asked,
    [{ provider: "configured-provider", modelId: "configured-model" }],
    "the model client is asked about exactly the configured pair",
  );
});

test("a configured pair the model client does not hold fails closed", () => {
  const library = recordingLibrary(false);
  const resolved = resolveWorkerModel(
    environment({
      [WORKER_PROVIDER_VARIABLE]: "unknown-provider",
      [WORKER_MODEL_VARIABLE]: "unknown-model",
    }),
    library,
  );
  expectUnavailable(resolved);
  assert.deepEqual(library.asked, [
    { provider: "unknown-provider", modelId: "unknown-model" },
  ]);
});

test("no provider or model identifier is written into the worker's source", async () => {
  const source = await readFile(new URL("../src/agents.ts", import.meta.url), "utf8");
  const lowered = source.toLowerCase();
  // Identities a default would plausibly name. A provider-specific id in the
  // source is the same defect as a hardcoded fallback: the build would only run
  // on one account.
  const identifiers = [
    "openai",
    "anthropic",
    "azure",
    "bedrock",
    "vertex",
    "gemini",
    "claude",
    "gpt-",
    "mistral",
    "groq",
    "ollama",
    "vendor-",
    "llama",
    "xai",
  ];
  for (const identifier of identifiers) {
    assert.equal(
      lowered.includes(identifier),
      false,
      `the worker's source names ${identifier}, so the configuration would not be portable`,
    );
  }
});

// --- Behaviour 2: every attempt gets a fresh conversation ---

/** The conversation a recording driver opened, and what was asked in it. */
interface RecordingConversation {
  readonly id: string;
  readonly asks: string[];
}

/** A driver that records the configuration and the input of every conversation. */
interface RecordingDriver extends AttemptDriver {
  readonly opened: {
    readonly agent: AgentChange;
    readonly conversation: RecordingConversation;
  }[];
}

function recordingDriver(answers: readonly string[]): RecordingDriver {
  const opened: {
    agent: AgentChange;
    conversation: RecordingConversation;
  }[] = [];
  return {
    opened,
    async open(agent: AgentChange): Promise<AttemptConversation> {
      const index = opened.length;
      const conversation: RecordingConversation = {
        id: `conversation-${index + 1}`,
        asks: [],
      };
      opened.push({ agent, conversation });
      return {
        id: conversation.id,
        async ask(input: string): Promise<string> {
          conversation.asks.push(input);
          return answers[index] ?? "";
        },
      };
    },
  };
}

const TICKET: Ticket = {
  id: "ticket-1",
  title: "Add a greeting function",
  objective: "Expose greet(name) in the public API.",
  testIntent: "greet returns a greeting for a name.",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 120000 },
};

const POLICY: AttemptPolicyDoc = {
  schemaVersion: 1,
  runId: "run-1",
  attempt: 1,
  role: "implementer",
  readablePaths: ["src/greeting.ts", "src/index.ts"],
  writablePaths: ["src/greeting.ts"],
};

const SETUP: WorkerSetup = {
  model: { provider: "configured-provider", modelId: "configured-model" },
  workspace: "/workspace",
};

const FIRST_ANSWER = "FIRST-ATTEMPT-ANSWER";
const PREVIOUS_DIFF = "diff --git a/src/greeting.ts b/src/greeting.ts\n+export const greet = () => 1;\n";
const LAST_REFUSAL = "DIFF_OUTSIDE_PATHS: change is outside allowedPaths: src/other.ts";

/** Two attempts over one run: the first unrefused, the second a retry. */
async function twoAttempts(): Promise<{
  driver: RecordingDriver;
  first: AttemptResult;
  second: AttemptResult;
  firstInput: string;
  secondInput: string;
}> {
  const driver = recordingDriver([FIRST_ANSWER, "SECOND-ATTEMPT-ANSWER"]);
  const first = await runAttempt(driver, SETUP, {
    policy: { ...POLICY, attempt: 1 },
    ticket: TICKET,
    previousDiff: null,
    refusal: null,
    check: recordingCheck().check,
  });
  const second = await runAttempt(driver, SETUP, {
    policy: { ...POLICY, attempt: 2 },
    ticket: TICKET,
    previousDiff: PREVIOUS_DIFF,
    refusal: LAST_REFUSAL,
    check: recordingCheck().check,
  });
  return {
    driver,
    first,
    second,
    firstInput: driver.opened[0]?.conversation.asks[0] ?? "",
    secondInput: driver.opened[1]?.conversation.asks[0] ?? "",
  };
}

test("a retry runs in a fresh conversation instead of the refused one", async () => {
  const { driver, first, second } = await twoAttempts();
  assert.equal(
    driver.opened.length,
    2,
    "one conversation is opened per attempt, and the retry opens its own",
  );
  assert.notEqual(
    second.conversation,
    first.conversation,
    "the second attempt runs in a conversation of its own",
  );
  assert.deepEqual(
    driver.opened.map((entry) => entry.conversation.asks.length),
    [1, 1],
    "no attempt asks a question in a conversation an earlier attempt used",
  );
});

test("the retry is fed the ticket, the previous diff and the last refusal", async () => {
  const { firstInput, secondInput } = await twoAttempts();
  assert.ok(
    secondInput.includes(TICKET.objective),
    "the retry is given the ticket",
  );
  assert.ok(
    secondInput.includes(PREVIOUS_DIFF),
    "the retry is given the previous attempt's diff",
  );
  assert.ok(
    secondInput.includes(LAST_REFUSAL),
    "the retry is given the last refusal",
  );
  assert.equal(
    firstInput.includes(PREVIOUS_DIFF),
    false,
    "the first attempt has no diff to be given",
  );
});

test("the retry is never fed the previous attempt's transcript", async () => {
  const { firstInput, secondInput } = await twoAttempts();
  assert.equal(
    secondInput.includes(FIRST_ANSWER),
    false,
    "the previous answer is a transcript, not an artifact",
  );
  assert.equal(
    firstInput.includes(FIRST_ANSWER),
    false,
    "the first attempt cannot be given its own answer either",
  );
});

// --- Behaviour 3: the worker's tool surface is closed ---

const SCOPE: WorkerScope = {
  workspace: "/workspace",
  readablePaths: ["src/greeting.ts", "src/index.ts"],
  writablePaths: ["src/greeting.ts"],
};

/** The receipt the ticket's check left, exactly as the runner reported it. */
const CHECK_RECEIPT: CheckReceipt = {
  argv: ["npm", "test"],
  cwd: ".",
  startedAt: "2026-01-01T00:00:00.000Z",
  durationMs: 1200,
  outcome: { kind: "exit", code: 0 },
  stdout: "all tests passed",
  stderr: "one deprecation warning",
};

/** The ticket's check as the surface runs it: what it ran, and what it recorded. */
interface RecordingCheck {
  readonly check: WorkerCheck;
  readonly runs: () => number;
  readonly recorded: readonly CheckReceipt[];
}

function recordingCheck(receipt: CheckReceipt = CHECK_RECEIPT): RecordingCheck {
  const recorded: CheckReceipt[] = [];
  let runs = 0;
  return {
    recorded,
    runs: () => runs,
    check: {
      check: TICKET.check,
      async run(): Promise<CheckReceipt> {
        runs += 1;
        return receipt;
      },
      async record(value: CheckReceipt): Promise<void> {
        recorded.push(value);
      },
    },
  };
}

/** The text a tool result hands the model. */
function resultText(
  result: Awaited<ReturnType<ToolRegistration["execute"]>>,
): string {
  return (result.output ?? [])
    .map((block) => (block.type === "text" ? block.text : ""))
    .join("");
}

test("the worker is offered the files and the ticket's check, and nothing else", async () => {
  const registry = createRegistry();
  const tools = createWorkerTools(SCOPE, recordingCheck().check);
  assert.deepEqual(
    tools.map((tool) => tool.name),
    ["read", "write", "edit", "run_check"],
    "the closed set is the three file tools plus the ticket's check",
  );
  const installed = installWorkerSurface(registry, tools);
  assert.equal(installed.ok, true, "a surface of the four is admitted");
  assert.deepEqual(
    registry.snapshot().tools().map((entry) => entry.tool.name),
    ["read", "write", "edit", "run_check"],
    "the registry holds the closed surface and no other tool",
  );

  const driver = recordingDriver(["an answer"]);
  await runAttempt(driver, SETUP, {
    policy: POLICY,
    ticket: TICKET,
    previousDiff: null,
    refusal: null,
    check: recordingCheck().check,
  });
  const offered = driver.opened[0]?.agent.tools;
  assert.ok(Array.isArray(offered), "the attempt's agent is given its tools as an array");
  assert.deepEqual(
    (offered as readonly ToolRegistration[]).map((tool) => tool.name),
    ["read", "write", "edit", "run_check"],
    "the model is offered the files and the ticket's check, so the shell and the store stay out of reach",
  );
  assert.deepEqual(
    createWorkerTools(SCOPE).map((tool) => tool.name),
    ["read", "write", "edit"],
    "a seat with no check to run is never offered a run_check tool",
  );
});

test("a tool outside the closed surface cannot be registered", () => {
  const registry = createRegistry();
  const refused = installWorkerSurface(registry, [
    ...createWorkerTools(SCOPE),
    createBashTool(),
  ]);
  assert.equal(refused.ok, false, "the shell is not part of the worker surface");
  if (refused.ok) return;
  assert.equal(
    refused.error[0]?.code,
    "TOOL_REFUSED",
    "a tool outside the closed surface is refused as a tool, not as an unreadable schema",
  );
  assert.match(refused.error[0]?.detail ?? "", /bash/);
  assert.deepEqual(
    registry.snapshot().tools(),
    [],
    "a refused surface installs nothing at all",
  );
});

test("a surface missing one of the three tools is refused", () => {
  const registry = createRegistry();
  const [reader] = createWorkerTools(SCOPE);
  assert.ok(reader !== undefined);
  const refused = installWorkerSurface(registry, [reader]);
  assert.equal(refused.ok, false, "the worker is offered all three tools or none");
  if (refused.ok) return;
  assert.equal(
    refused.error[0]?.code,
    "TOOL_REFUSED",
    "a surface that cannot be offered is refused as a capability, not as an unreadable schema",
  );
  assert.match(refused.error[0]?.detail ?? "", /missing write/);
  assert.deepEqual(registry.snapshot().tools(), []);
});

test("a surface that names a tool twice is refused", () => {
  const registry = createRegistry();
  const tools = createWorkerTools(SCOPE);
  const reader = tools[0];
  assert.ok(reader !== undefined);
  const refused = installWorkerSurface(registry, [...tools, reader]);
  assert.equal(refused.ok, false, "the worker is offered one tool of each kind or none");
  if (refused.ok) return;
  assert.equal(
    refused.error[0]?.code,
    "TOOL_REFUSED",
    "a surface that names a tool twice is refused as a capability, not as an unreadable schema",
  );
  assert.match(refused.error[0]?.detail ?? "", /twice/);
  assert.deepEqual(registry.snapshot().tools(), []);
});

/** The check tool of the surface, as a conversation's call would reach it. */
function checkTool(check: WorkerCheck): ToolRegistration {
  const tool = createWorkerTools(SCOPE, check).find(
    (candidate) => candidate.name === "run_check",
  );
  assert.ok(tool !== undefined, "the worker surface has a run_check tool");
  return tool;
}

/** The API a check tool call reaches, which runs no file system call of its own. */
const NO_ENVIRONMENT = {} as unknown as ToolExecutionApi;

test("the check tool runs the ticket's approved check and records the receipt it produced", async () => {
  const recording = recordingCheck();
  const tool = checkTool(recording.check);
  const result = await tool.execute({}, NO_ENVIRONMENT, CONTEXT);
  assert.equal(recording.runs(), 1, "the tool runs the ticket's check once");
  assert.deepEqual(
    recording.recorded,
    [CHECK_RECEIPT],
    "the receipt the run produced is the one the tool records",
  );
  const text = resultText(result);
  assert.match(text, /outcome: exit 0/, "the model reads how the check ended");
  assert.match(text, /exit code: 0/, "the model reads the exit code the receipt carries");
  assert.match(text, /all tests passed/, "the model reads the stdout the receipt carries");
  assert.match(text, /one deprecation warning/, "the model reads the stderr the receipt carries");
});

test("a run_check call naming another argv is refused with TOOL_REFUSED and runs and records nothing", async () => {
  const recording = recordingCheck();
  const tool = checkTool(recording.check);

  const approved = await tool.execute(
    { argv: TICKET.check.argv },
    NO_ENVIRONMENT,
    CONTEXT,
  );
  assert.equal(recording.runs(), 1, "the argv the ticket approved names the check the tool runs");
  assert.match(resultText(approved), /exit code: 0/);

  const refused = await tool
    .execute({ argv: ["npm", "run", "lint"] }, NO_ENVIRONMENT, CONTEXT)
    .then(
      () => null,
      (error: unknown) => error,
    );
  assert.ok(refused instanceof WorkerRefused, "a call naming another argv ends as a domain rejection");
  assert.equal(refused.code, "TOOL_REFUSED", "the refusal is a tool refusal, not a check failure");
  assert.match(
    refused.message,
    /npm test/,
    "the refusal names the argv the ticket approved",
  );
  assert.equal(recording.runs(), 1, "a refused call runs nothing");
  assert.deepEqual(
    recording.recorded,
    [CHECK_RECEIPT],
    "a refused call records nothing",
  );
});

// --- Behaviour 4: every read and write stays inside the workspace ---

/** A workspace on disk, and a directory beside it that only a symlink reaches. */
interface WorkspaceFixture {
  readonly root: string;
  readonly canonicalRoot: string;
  readonly outside: string;
  readonly env: NodeExecutionEnv;
}

async function workspace(context: TestContext): Promise<WorkspaceFixture> {
  const base = await mkdtemp(join(tmpdir(), "atelier-agents-"));
  context.after(async () => {
    await rm(base, { recursive: true, force: true });
  });
  const root = join(base, "workspace");
  const outside = join(base, "outside");
  await mkdir(join(root, "src"), { recursive: true });
  await mkdir(join(outside, "src"), { recursive: true });
  await writeFile(join(outside, "secret.ts"), "nothing to see here\n", "utf8");
  await symlink(outside, join(root, "escape"));
  return {
    root,
    canonicalRoot: await realpath(root),
    outside,
    env: new NodeExecutionEnv({ cwd: root }),
  };
}

const CONTEXT = { abortSignal: undefined } as unknown as ExecutionContext;

/** The scope of the attempt these cases run: one writable entry, one readable one. */
/** The entries these cases approve: two readable, and one of them writable. */
const READABLE_ENTRIES = ["src/greeting.ts", "src/index.ts"] as const;
const WRITABLE_ENTRIES = ["src/greeting.ts"] as const;

const WORKSPACE_SCOPE = (fixture: WorkspaceFixture): WorkerScope => ({
  workspace: fixture.root,
  readablePaths: READABLE_ENTRIES,
  writablePaths: WRITABLE_ENTRIES,
});

/** What these cases read with, and what they write with. */
const readScopeOf = (fixture: WorkspaceFixture) =>
  readScope({ workspace: fixture.root, entries: READABLE_ENTRIES });

const writeScopeOf = (fixture: WorkspaceFixture) =>
  writeScope({ workspace: fixture.root, entries: WRITABLE_ENTRIES });

/**
 * The workspace the entry cases run in: two directories of the workspace, one of
 * them the prefix of the other's name.
 */
interface TreeFixture {
  readonly root: string;
  readonly canonicalRoot: string;
  readonly env: NodeExecutionEnv;
}

async function tree(context: TestContext): Promise<TreeFixture> {
  const base = await mkdtemp(join(tmpdir(), "atelier-tree-"));
  context.after(async () => {
    await rm(base, { recursive: true, force: true });
  });
  const root = join(base, "workspace");
  await mkdir(join(root, "src", "foo", "deep"), { recursive: true });
  await mkdir(join(root, "src", "foobar"), { recursive: true });
  await writeFile(join(root, "src", "foo", "greeting.ts"), CONTENT, "utf8");
  await writeFile(join(root, "src", "foo", "deep", "nested.ts"), CONTENT, "utf8");
  await writeFile(join(root, "src", "foobar", "sibling.ts"), CONTENT, "utf8");
  return {
    root,
    canonicalRoot: await realpath(root),
    env: new NodeExecutionEnv({ cwd: root }),
  };
}

const CONTENT = "export const greet = (name: string): string => `hello ${name}`;\n";

/** The worker's write tool, as a conversation's call would reach it. */
function writer(
  fixture: WorkspaceFixture,
): { tool: ToolRegistration; api: ToolExecutionApi } {
  const tool = createWorkerTools(WORKSPACE_SCOPE(fixture)).find(
    (candidate) => candidate.name === "write",
  );
  assert.ok(tool !== undefined, "the worker surface has a write tool");
  return { tool, api: { env: fixture.env } as unknown as ToolExecutionApi };
}

function expectPathRefused(
  result: Awaited<ReturnType<typeof resolveReadPath>>,
  why = "the path must be refused",
): void {
  assert.equal(result.ok, false, why);
  if (result.ok) return;
  assert.equal(
    result.error[0]?.code,
    "DIFF_OUTSIDE_PATHS",
    "a refused path is a domain rejection from the closed vocabulary",
  );
}

test("an absolute path is refused", async (context) => {
  const fixture = await workspace(context);
  expectPathRefused(
    await resolveWritePath({
      scope: writeScopeOf(fixture),
      path: join(fixture.root, "src", "greeting.ts"),
      env: fixture.env,
      context: CONTEXT,
    }),
  );
});

test("a path that steps out with .. is refused", async (context) => {
  const fixture = await workspace(context);
  for (const path of ["../outside/src/greeting.ts", "src/../../outside/secret.ts"]) {
    expectPathRefused(
      await resolveReadPath({
        scope: readScopeOf(fixture),
        path,
        env: fixture.env,
        context: CONTEXT,
      }),
    );
  }
});

test("a path inside .git is refused", async (context) => {
  const fixture = await workspace(context);
  expectPathRefused(
    await resolveReadPath({
      scope: readScopeOf(fixture),
      path: ".git/config",
      env: fixture.env,
      context: CONTEXT,
    }),
  );
});

test("a path inside .runs is refused", async (context) => {
  const fixture = await workspace(context);
  expectPathRefused(
    await resolveReadPath({
      scope: readScopeOf(fixture),
      path: ".runs/attempt-1.json",
      env: fixture.env,
      context: CONTEXT,
    }),
  );
});

test("a symbolic link that leaves the workspace is refused", async (context) => {
  const fixture = await workspace(context);
  expectPathRefused(
    await resolveReadPath({
      scope: readScopeOf(fixture),
      path: "escape/secret.ts",
      env: fixture.env,
      context: CONTEXT,
    }),
  );
});

test("a path inside the workspace that no entry approves is refused", async (context) => {
  const fixture = await workspace(context);
  expectPathRefused(
    await resolveWritePath({
      scope: writeScopeOf(fixture),
      path: "src/index.ts",
      env: fixture.env,
      context: CONTEXT,
    }),
  );
});

test("the refusal a tool raises is a domain rejection naming the vocabulary code", async (context) => {
  const fixture = await workspace(context);
  const { tool, api } = writer(fixture);
  await assert.rejects(
    () => tool.execute({ path: ".git/config", content: "x" }, api, CONTEXT),
    (error: unknown) =>
      error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
    "the tool refuses a path outside the policy with a domain rejection",
  );
  assert.equal(
    await access(join(fixture.canonicalRoot, ".git", "config")).then(
      () => true,
      () => false,
    ),
    false,
    "a refused write touches no file",
  );
});

test("a tool call with no environment is refused as a missing tool environment", async () => {
  const tool = createWorkerTools(SCOPE).find(
    (candidate) => candidate.name === "write",
  );
  assert.ok(tool !== undefined, "the worker surface has a write tool");
  const withoutEnvironment = {} as unknown as ToolExecutionApi;
  await assert.rejects(
    () =>
      tool.execute(
        { path: "src/greeting.ts", content: CONTENT },
        withoutEnvironment,
        CONTEXT,
      ),
    (error: unknown) =>
      error instanceof WorkerRefused && error.code === "TOOL_ENV_MISSING",
    "a tool call that cannot reach any workspace names the missing environment, not a branch or HEAD drift",
  );
});

test("a new file inside allowedPaths is written and resolves inside the workspace", async (context) => {
  const fixture = await workspace(context);
  const resolved = await resolveWritePath({
    scope: writeScopeOf(fixture),
    path: "src/greeting.ts",
    env: fixture.env,
    context: CONTEXT,
  });
  assert.equal(resolved.ok, true, "an approved new file resolves");
  if (!resolved.ok) return;
  assert.equal(
    resolved.value,
    join(fixture.canonicalRoot, "src", "greeting.ts"),
    "the path the tool acts on is canonical and absolute",
  );

  const { tool, api } = writer(fixture);
  await tool.execute({ path: "src/greeting.ts", content: CONTENT }, api, CONTEXT);
  assert.equal(
    await readFile(join(fixture.canonicalRoot, "src", "greeting.ts"), "utf8"),
    CONTENT,
    "the approved write reaches the file",
  );
});

test("a readable entry that names a directory grants reading the subtree it names at any depth, and a name it is only a prefix of is outside it", async (context) => {
  const fixture = await tree(context);
  const readable = readScope({ workspace: fixture.root, entries: ["src/foo"] });

  const below = await resolveReadPath({
    scope: readable,
    path: "src/foo/greeting.ts",
    env: fixture.env,
    context: CONTEXT,
  });
  assert.equal(
    below.ok,
    true,
    "a file directly below an entry that names a directory is inside that entry",
  );
  if (!below.ok) return;
  assert.equal(
    below.value,
    join(fixture.canonicalRoot, "src", "foo", "greeting.ts"),
    "the path the tool acts on is canonical and absolute",
  );

  const deep = await resolveReadPath({
    scope: readable,
    path: "src/foo/deep/nested.ts",
    env: fixture.env,
    context: CONTEXT,
  });
  assert.equal(
    deep.ok,
    true,
    "an entry that names a directory is the whole subtree below it, so a file at any depth is readable",
  );

  expectPathRefused(
    await resolveReadPath({
      scope: readable,
      path: "src/foobar/sibling.ts",
      env: fixture.env,
      context: CONTEXT,
    }),
  );
});

test("a writable entry that names a directory grants that entry and nothing below it, so a file under it and a name it is a prefix of are both outside", async (context) => {
  const fixture = await tree(context);

  const exact = writeScope({ workspace: fixture.root, entries: ["src/foo/greeting.ts"] });
  const admitted = await resolveWritePath({
    scope: exact,
    path: "src/foo/greeting.ts",
    env: fixture.env,
    context: CONTEXT,
  });
  assert.equal(admitted.ok, true, "the file a writable entry names is writable");
  if (!admitted.ok) return;
  assert.equal(
    admitted.value,
    join(fixture.canonicalRoot, "src", "foo", "greeting.ts"),
    "the path the tool acts on is canonical and absolute",
  );

  const directory = writeScope({ workspace: fixture.root, entries: ["src/foo"] });
  expectPathRefused(
    await resolveWritePath({
      scope: directory,
      path: "src/foo/greeting.ts",
      env: fixture.env,
      context: CONTEXT,
    }),
    "a writable entry is exact, so the file below the directory it names is not writable",
  );
  expectPathRefused(
    await resolveWritePath({
      scope: directory,
      path: "src/foo/deep/nested.ts",
      env: fixture.env,
      context: CONTEXT,
    }),
    "nothing below a writable entry is writable, at any depth",
  );
  expectPathRefused(
    await resolveWritePath({
      scope: directory,
      path: "src/foobar/sibling.ts",
      env: fixture.env,
      context: CONTEXT,
    }),
    "a writable entry is no prefix either, so the neighbour whose name it begins is outside",
  );
});

test("the two scopes cannot be handed one for the other, and each is built by its own constructor", async (context) => {
  const fixture = await tree(context);
  const readable = readScope({ workspace: fixture.root, entries: ["src/foo"] });
  const writable = writeScope({ workspace: fixture.root, entries: ["src/foo"] });

  const asRead = await resolveReadPath({
    scope: readable,
    path: "src/foo/greeting.ts",
    env: fixture.env,
    context: CONTEXT,
  });
  assert.equal(
    asRead.ok,
    true,
    "a read scope is what a read resolves against, and it grants the subtree its entry names",
  );

  const asWrite = await resolveWritePath({
    scope: writable,
    path: "src/foo/greeting.ts",
    env: fixture.env,
    context: CONTEXT,
  });
  assert.equal(
    asWrite.ok,
    false,
    "a write scope is what a write resolves against, and its entry is exact",
  );

  const exchanged: (() => unknown)[] = [
    () =>
      resolveWritePath({
        // @ts-expect-error a read scope is not what a write resolves against
        scope: readable,
        path: "src/foo/greeting.ts",
        env: fixture.env,
        context: CONTEXT,
      }),
    () =>
      resolveReadPath({
        // @ts-expect-error a write scope is not what a read resolves against
        scope: writable,
        path: "src/foo/greeting.ts",
        env: fixture.env,
        context: CONTEXT,
      }),
  ];
  assert.equal(
    exchanged.length,
    2,
    "both exchanges are written, so the compiler is what keeps the two scopes apart",
  );
});
