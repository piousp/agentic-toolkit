/**
 * The pipeline: one run, walked from `ticket` to a completed verdict.
 *
 * Every case runs over a real git repository and a real SQLite store in a
 * throwaway directory. Only the model boundaries are injected — the worker's
 * driver and the two decision seats' — so no provider is contacted and nothing
 * leaves the process. The workspace, the guard commands and the store are real.
 */

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { execFile, spawn } from "node:child_process";
import { access, mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test, type TestContext } from "node:test";

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import {
  createModels,
  fauxAssistantMessage,
  fauxProvider,
  fauxText,
  fauxToolCall,
} from "@earendil-works/pi-ai";
import type { Models } from "@earendil-works/pi-ai";
import { Harness, createRegistry } from "@earendil-works/pi-durable";
import type { AgentChange } from "@earendil-works/pi-durable";

import { WORKER_MODEL_VARIABLE, WORKER_PROVIDER_VARIABLE } from "../src/agents.ts";
import type { AttemptDriver } from "../src/agents.ts";
import { sha256Hex } from "../src/bytes.ts";
import { nextStorePath } from "../src/chain.ts";
import { chainView } from "../src/chain.ts";
import type { DomainRejectionCode } from "../src/codes.ts";
import type {
  DeciderDispatch,
  DeciderEngine,
  DecisionDocument,
  Engine,
} from "../src/decider.ts";
import { evaluateWorkspace } from "../src/guards.ts";
import type {
  CommandRequest,
  CommandResult,
  CommandRunner,
  GitResult,
  GitRunner,
} from "../src/guards.ts";
import {
  ATTEMPT_RESTART_LIMIT,
  createHarnessDriver,
  openAttemptStore,
} from "../src/harness.ts";
import { advance, approveGoal, initRun, resumeRun, showRun } from "../src/pipeline.ts";
import type { PipelineOptions, RunView, WorkerFactory } from "../src/pipeline.ts";
import type { PlannerInput, PlannerSeat } from "../src/planner.ts";
import type {
  RefactorDetectInput,
  RefactorPlan,
  RefactorPlanInput,
  RefactorSeat,
} from "../src/refactorLane.ts";
import { parseCandidates } from "../src/refactorLane.ts";
import type { RefactorDetection } from "../src/refactorLane.ts";
import { openProjection, openRuntime, recordSeatCheck } from "../src/runtime.ts";
import type { RuntimeView } from "../src/runtime.ts";
import type {
  ReviewFinding,
  ReviewInput,
  ReviewOutput,
  ReviewSeat,
  SeatedReview,
} from "../src/review.ts";
import type {
  DerivedTicketDoc,
  Result,
  RunCheckReceipt,
  RunConventions,
} from "../src/schema.ts";

// --- Fixtures: a real repository, a real store, throwaway directories ---

const AT = "2026-01-01T00:00:00.000Z";

/** How often one attempt may be cut off: named here, never inherited from a default. */
const RESTART_LIMIT = 3;

/** A reduced environment, so the parent process cannot leak into a command. */
const REDUCED_ENV = {
  PATH: process.env["PATH"] ?? "",
  HOME: process.env["HOME"] ?? "",
};

interface ExecResult {
  readonly status: number;
  readonly stdout: string;
  readonly stderr: string;
}

function exec(
  command: string,
  argv: readonly string[],
  cwd: string,
  env: Readonly<Record<string, string>> = REDUCED_ENV,
): Promise<ExecResult> {
  return new Promise((resolve) => {
    execFile(
      command,
      [...argv],
      { cwd, env, encoding: "utf8" },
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

async function git(root: string, argv: readonly string[]): Promise<ExecResult> {
  const result = await exec("git", argv, root);
  assert.equal(result.status, 0, `git ${argv.join(" ")} failed: ${result.stderr}`);
  return result;
}

async function writeRepoFile(root: string, path: string, content: string): Promise<void> {
  const absolute = join(root, path);
  await mkdir(dirname(absolute), { recursive: true });
  await writeFile(absolute, content, "utf8");
}

/** One repository and its store, in a directory the test owns. */
interface Fixture {
  readonly root: string;
  readonly store: string;
  readonly baseCommit: string;
  /** What the ticket's check reports when it runs: the case flips it. */
  readonly check: { state: "green" | "red" };
}

const COMMITTED_GREETING = 'export const greeting = (): string => "hello";\n';
const COMMITTED_INDEX = 'export * from "./greeting.ts";\n';

async function fixture(context: TestContext): Promise<Fixture> {
  const directory = await mkdtemp(join(tmpdir(), "atelier-pipeline-"));
  context.after(async () => {
    await rm(directory, { recursive: true, force: true });
  });
  const created = join(directory, "repo");
  await mkdir(created);
  await git(created, ["init", "--quiet", "--initial-branch=main"]);
  await writeRepoFile(created, "src/greeting.ts", COMMITTED_GREETING);
  await writeRepoFile(created, "src/index.ts", COMMITTED_INDEX);
  await git(created, ["add", "--all"]);
  await git(created, [
    "-c",
    "user.name=atelier",
    "-c",
    "user.email=none",
    "commit",
    "--quiet",
    "--message",
    "initial commit",
  ]);
  const head = await git(created, ["rev-parse", "HEAD"]);
  return {
    root: await realpath(created),
    // The chain's own layout: each round's store is a sibling directory of the one
    // before it, so a round that opens writes beside the store it closes.
    store: join(directory, "chain", "round-1", "store.sqlite"),
    baseCommit: head.stdout.trim(),
    check: { state: "green" },
  };
}

/** What the store holds, read through the read-only projection: the store, and no other file. */
async function storedRun(f: Fixture): Promise<RuntimeView> {
  return await storedRunAt(f.store);
}

/** The state any store holds, read through the read-only projection over that store. */
async function storedRunAt(store: string): Promise<RuntimeView> {
  const projection = await openProjection(store);
  try {
    return await projection.show();
  } finally {
    await projection.close();
  }
}

// --- The goal the run is approved for, and the ticket derived from it ---

/** The check the goal names: green unless the case flips the fixture's switch. */
const CHECK_ARGV = [
  process.execPath,
  "-e",
  'process.exit(process.env.ATELIER_PIPELINE_CHECK === "red" ? 1 : 0)',
];

/** The area the goal owns: the tree the derivation may reach into, and no other. */
const GOAL_AREA = ["src"];

/** The projection the standard goal declares: the area it owns and the check that proves it. */
function projection(overrides: Readonly<Record<string, unknown>> = {}): {
  areaScope: string[];
  check: { argv: string[]; cwd: "."; timeoutMs: number };
} {
  return {
    areaScope: [...GOAL_AREA],
    check: { argv: CHECK_ARGV, cwd: ".", timeoutMs: 20_000 },
    ...overrides,
  } as { areaScope: string[]; check: { argv: string[]; cwd: "."; timeoutMs: number } };
}

/**
 * The goal document the run is started for: the prose a human reads, and the one
 * `json projection` block that names the area it owns and the check that proves it.
 */
function goalText(overrides: Readonly<Record<string, unknown>> = {}): string {
  return [
    "# Goal: the greeting function",
    "",
    "Expose greet(name) in the public API, and prove it with the check the goal names.",
    "",
    "```json projection",
    JSON.stringify(projection(overrides), null, 2),
    "```",
    "",
  ].join("\n");
}

/** The four repository conventions a derivation freezes, each with path:line evidence. */
const CONVENTIONS: RunConventions = {
  test_framework: { value: "node --test", evidence: "package.json:6" },
  test_layout_naming: { value: "test/<module>.test.ts", evidence: "test/pipeline.test.ts:1" },
  source_layout_naming: { value: "src/<module>.ts", evidence: "src/pipeline.ts:1" },
  full_suite_command: { value: "npm test", evidence: "package.json:6" },
};

/**
 * The ticket the standard derivation yields: paths inside the goal's area, and the
 * check the goal itself names.
 */
const DERIVED_TICKET: DerivedTicketDoc = {
  id: "T-001",
  title: "Add a greeting function",
  objective: "Expose greet(name) in the public API.",
  testIntent: "greet returns a greeting for a name.",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: { argv: CHECK_ARGV, cwd: ".", timeoutMs: 20_000 },
  conventions: CONVENTIONS,
};

/** The same derivation with the fields a case replaces. */
function derivedTicket(overrides: Partial<DerivedTicketDoc> = {}): DerivedTicketDoc {
  return { ...DERIVED_TICKET, ...overrides };
}

function initInput(f: Fixture, overrides: Readonly<Record<string, unknown>> = {}): {
  runId: string;
  request: string;
  expectedBranch: string;
  baseCommit: string;
} {
  return {
    runId: "run-1",
    request: goalText(),
    expectedBranch: "main",
    baseCommit: f.baseCommit,
    ...overrides,
  };
}

// --- The executors: the real git binary and a real child process ---

function gitRunnerFor(root: string): GitRunner {
  return {
    root,
    run: async (args: readonly string[]): Promise<GitResult> => {
      const result = await exec("git", args, root);
      return { status: result.status, stdout: result.stdout, stderr: result.stderr };
    },
  };
}

function commandRunnerFor(f: Fixture): CommandRunner {
  return {
    root: f.root,
    run: (request: CommandRequest): Promise<CommandResult> =>
      runProcess(f, request),
  };
}

function runProcess(f: Fixture, request: CommandRequest): Promise<CommandResult> {
  const [command, ...args] = request.argv;
  if (command === undefined) throw new Error("argv must not be empty");
  const startedAt = new Date().toISOString();
  const startedAtMs = Date.now();
  return new Promise((resolve) => {
    const child = spawn(command, args, {
      cwd: f.root,
      env: { ...REDUCED_ENV, ATELIER_PIPELINE_CHECK: f.check.state },
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "";
    let stderr = "";
    let settled = false;
    let timedOut = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const finish = (outcome: CommandResult["outcome"]): void => {
      if (settled) return;
      settled = true;
      if (timer !== undefined) clearTimeout(timer);
      resolve({ startedAt, durationMs: Date.now() - startedAtMs, outcome, stdout, stderr });
    };
    child.stdout?.setEncoding("utf8");
    child.stderr?.setEncoding("utf8");
    child.stdout?.on("data", (chunk: string) => {
      stdout += chunk;
    });
    child.stderr?.on("data", (chunk: string) => {
      stderr += chunk;
    });
    child.on("error", (error: Error) => {
      finish({ kind: "spawn_error", message: error.message });
    });
    child.on("close", (code: number | null) => {
      if (timedOut) {
        finish({ kind: "timeout" });
        return;
      }
      finish({ kind: "exit", code: code ?? -1 });
    });
    timer = setTimeout(() => {
      timedOut = true;
      child.kill("SIGKILL");
    }, request.timeoutMs);
  });
}

// --- The worker boundary: a driver that answers from a script ---

interface WorkerStep {
  /** The file the attempt leaves in the workspace, or none when it changes nothing. */
  readonly write?: { readonly path: string; readonly content: string };
  readonly answer: string;
}

interface ScriptedWorker {
  readonly driver: AttemptDriver;
  /** Every question an attempt was asked, in order. */
  readonly prompts: string[];
  /** The conversations the worker opened, oldest first. */
  readonly conversations: string[];
  /** The conversations the worker attached to instead of opening one, oldest first. */
  readonly reopened: string[];
  next(step: WorkerStep): void;
}

function scriptedWorker(f: Fixture): ScriptedWorker {
  const queued: WorkerStep[] = [];
  const prompts: string[] = [];
  const conversations: string[] = [];
  const reopened: string[] = [];
  const conversationIn = (id: string) => ({
    id,
    async ask(question: string): Promise<string> {
      prompts.push(question);
      const step = queued.shift();
      if (step === undefined) {
        throw new Error(`the attempt in ${id} was asked without a scripted answer`);
      }
      if (step.write !== undefined) {
        await writeRepoFile(f.root, step.write.path, step.write.content);
      }
      return step.answer;
    },
  });
  return {
    driver: {
      async open(_change: AgentChange) {
        const id = `conversation-${conversations.length + 1}`;
        conversations.push(id);
        return conversationIn(id);
      },
      async reopen(conversation: string, _change: AgentChange) {
        reopened.push(conversation);
        return conversationIn(conversation);
      },
    },
    prompts,
    conversations,
    reopened,
    next(step) {
      queued.push(step);
    },
  };
}

function driverOf(worker: ScriptedWorker): WorkerFactory {
  return () => ({ ok: true, value: worker.driver });
}

// --- The decision boundary: an engine that answers from a script ---

/** What one consultation of a seat answers with: a document, or the refusal it ends with. */
type DecisionAnswer = Result<DecisionDocument>;

interface ScriptedDecider extends DeciderEngine {
  /** Every dispatch the pipeline handed the seat, in order. */
  readonly dispatches: DeciderDispatch[];
}

/**
 * One decision seat, scripted: it answers the queue the case names, one answer per
 * consultation, and records the dispatch and the engine it carries.
 */
function scriptedDecider(answers: readonly DecisionAnswer[], engine: Engine = "chat"): ScriptedDecider {
  const queue = [...answers];
  const dispatches: DeciderDispatch[] = [];
  return {
    engine,
    dispatches,
    async decide(dispatch: DeciderDispatch): Promise<DecisionAnswer> {
      dispatches.push(dispatch);
      const answer = queue.shift();
      if (answer === undefined) {
        throw new Error(`the ${engine} seat was consulted without a scripted answer`);
      }
      return answer;
    },
  };
}

const VERIFIED: DecisionDocument = {
  decision: "verdict",
  verdict: "verified",
  summary: "the change implements the ticket",
};

const PARTIAL: DecisionDocument = {
  decision: "verdict",
  verdict: "partial",
  summary: "the change works and one risk stands",
};

const ESCALATE: DecisionDocument = {
  decision: "escalate",
  reason: "the diff reaches a risk this seat cannot weigh",
};

/** A document the validator refuses, as the seat's own refusal carries it. */
const MALFORMED: DecisionAnswer = {
  ok: false,
  error: [
    {
      code: "SCHEMA_UNSUPPORTED",
      detail: "the decision document is not valid JSON",
    },
  ],
};

// --- The planner boundary: a seat that answers from a script ---

/** What the planner answers one derivation with: a document, or the refusal it ends with. */
type PlannerAnswer =
  | { readonly document: DerivedTicketDoc }
  | { readonly refuse: DomainRejectionCode; readonly detail: string };

interface ScriptedPlanner {
  readonly seat: PlannerSeat;
  /** Every input the pipeline handed the planner, in order. */
  readonly inputs: PlannerInput[];
  next(answer: PlannerAnswer): void;
}

/** The derivation seat a case scripts, so what the pipeline asked it is readable. */
function scriptedPlanner(): ScriptedPlanner {
  const queued: PlannerAnswer[] = [];
  const inputs: PlannerInput[] = [];
  return {
    seat: {
      model: { provider: "planner-provider", modelId: "planner-model" },
      async derive(input: PlannerInput): Promise<Result<DerivedTicketDoc>> {
        inputs.push(input);
        const answer = queued.shift();
        if (answer === undefined) {
          throw new Error("the planner was consulted without a scripted answer");
        }
        if ("refuse" in answer) {
          return { ok: false, error: [{ code: answer.refuse, detail: answer.detail }] };
        }
        return { ok: true, value: answer.document };
      },
    },
    inputs,
    next(answer) {
      queued.push(answer);
    },
  };
}

/**
 * The planner the standard run is given: it derives the ticket the goal approves,
 * every time. A case that asks about the derivation itself supplies a scripted one.
 */
function standardPlanner(): PlannerSeat {
  return {
    model: { provider: "planner-provider", modelId: "planner-model" },
    derive: async (): Promise<Result<DerivedTicketDoc>> => ({ ok: true, value: DERIVED_TICKET }),
  };
}

// --- The detection boundary: a seat that answers from a script ---

/** What the detection answers one dispatch with: a block, or the refusal it ends with. */
type DetectionAnswer =
  | { readonly raw: string }
  | { readonly refuse: DomainRejectionCode; readonly detail: string };

/** What the plan seat answers one plan dispatch with: the text and what it is, or the refusal it ends with. */
type PlanAnswer =
  | { readonly raw: string; readonly status: "planned" | "blocked" }
  | { readonly refuse: DomainRejectionCode; readonly detail: string };

interface ScriptedDetection {
  readonly seat: RefactorSeat;
  /** Every dispatch the pipeline handed the seat, in order. */
  readonly inputs: RefactorDetectInput[];
  /** Every plan dispatch the pipeline handed the seat, in order. */
  readonly plans: RefactorPlanInput[];
  next(answer: DetectionAnswer): void;
  nextPlan(answer: PlanAnswer): void;
}

/** The detection seat a case scripts, so what the pipeline asked it is readable. */
function scriptedDetection(): ScriptedDetection {
  const queued: DetectionAnswer[] = [];
  const queuedPlans: PlanAnswer[] = [];
  const inputs: RefactorDetectInput[] = [];
  const plans: RefactorPlanInput[] = [];
  return {
    seat: {
      model: { provider: "detect-provider", modelId: "detect-model" },
      async detect(input: RefactorDetectInput): Promise<Result<RefactorDetection>> {
        inputs.push(input);
        const answer = queued.shift();
        if (answer === undefined) {
          throw new Error("the detection seat was consulted without a scripted answer");
        }
        if ("refuse" in answer) {
          return { ok: false, error: [{ code: answer.refuse, detail: answer.detail }] };
        }
        const parsed = parseCandidates(answer.raw);
        if (!parsed.ok) return parsed;
        return { ok: true, value: { raw: answer.raw, parsed: parsed.value } };
      },
      async plan(input: RefactorPlanInput): Promise<Result<RefactorPlan>> {
        plans.push(input);
        const answer = queuedPlans.shift();
        if (answer === undefined) {
          throw new Error("the plan seat was consulted without a scripted answer");
        }
        if ("refuse" in answer) {
          return { ok: false, error: [{ code: answer.refuse, detail: answer.detail }] };
        }
        return { ok: true, value: { raw: answer.raw, status: answer.status } };
      },
    },
    inputs,
    plans,
    next(answer) {
      queued.push(answer);
    },
    nextPlan(answer) {
      queuedPlans.push(answer);
    },
  };
}

/** The block a detection that found nothing above the threshold answers with. */
const NO_CANDIDATES = [
  "## Refactor Candidates: src",
  "",
  "### Scope",
  "- Area: module src | Targets: 1 | Manifest: 4a1f0c2e",
  "- Files in scope: 2 | Context files read (1-hop): 0",
  "- Coverage: complete",
  "",
  "### Findings",
  "",
  "### Summary: 0 candidates, 0 unresolved, 0 filtered out",
  "",
].join("\n");

/** The row of the one candidate a detection that found something answers with. */
const RF1_ROW = [
  "#### [RF-1] A2 Weak encapsulation: P1",
  "- Evidence: `src/greeting.ts:1` (2 occurrences, the module state is reachable)",
  "- Anchored in scope: `src/greeting.ts:1` (line inside the selector)",
  "- Refactor direction: let the type that owns the state guard it",
].join("\n");

/** The block a detection that found one candidate answers with. */
const ONE_CANDIDATE = [
  "## Refactor Candidates: src",
  "",
  "### Scope",
  "- Area: module src | Targets: 1 | Manifest: 4a1f0c2e",
  "",
  "### Findings",
  "",
  RF1_ROW,
  "",
  "### Summary: 1 candidate (1 P1, 0 P2, 0 P3), 0 unresolved, 0 filtered out",
  "",
].join("\n");

/** The row of a candidate the plan decides: it travels with RF-1 to the plan seat. */
const RF2_ROW = [
  "#### [RF-2] A3 Duplication: P2",
  "- Evidence: `src/greeting.ts:1` (the same template literal is written twice)",
  "- Refactor direction: one function renders both",
].join("\n");

/** The row of a candidate only the decision seat weighs: P3 never reaches the plan. */
const RF3_ROW = [
  "#### [RF-3] A4 Naming: P3",
  "- Evidence: `src/greeting.ts:1` (the constant names a value it does not hold)",
  "- Refactor direction: name it after what it holds",
].join("\n");

/** The block a detection answers with when it found one candidate of each priority. */
const MIXED_CANDIDATES = [
  "## Refactor Candidates: src",
  "",
  "### Scope",
  "- Area: module src | Targets: 1 | Manifest: 4a1f0c2e",
  "",
  "### Findings",
  "",
  RF1_ROW,
  "",
  RF2_ROW,
  "",
  RF3_ROW,
  "",
  "### Summary: 3 candidates (1 P1, 1 P2, 1 P3), 0 unresolved, 0 filtered out",
  "",
].join("\n");

/** The text a plan seat that accepts the round answers with, verbatim. */
const PLANNED_TEXT = [
  "## PLAN",
  "",
  "- Step 1: let the type that owns the state guard it, over `src/greeting.ts`.",
  "- Verify: `node --test`.",
  "",
].join("\n");

/** The text a plan seat that cannot plan the round answers with, verbatim. */
const BLOCKED_TEXT = [
  "## BLOCKED",
  "",
  "- Missing: the reference the round would need to name the module boundary",
  "",
].join("\n");

/** The count a decision seat answers the chain with when two rounds fit its budget. */
const CYCLES_TWO: DecisionDocument = {
  decision: "cycles",
  count: 2,
  summary: "two rounds hold the change and the follow-up it earns",
};

/** The count that spends the chain's budget in round 1. */
const CYCLES_ONE: DecisionDocument = {
  decision: "cycles",
  count: 1,
  summary: "one round is the whole of the work",
};

/** The selection a decision seat answers the P3 it was offered with. */
const SELECTION_RF3: DecisionDocument = {
  decision: "selection",
  selected: ["RF-3"],
  summary: "the naming row is the one worth a round",
};

/** The detection the standard run is given: it found nothing, so the chain closes and nothing is planned. */
function quietDetection(): RefactorSeat {
  return {
    model: { provider: "detect-provider", modelId: "detect-model" },
    detect: async (): Promise<Result<RefactorDetection>> => {
      const parsed = parseCandidates(NO_CANDIDATES);
      if (!parsed.ok) throw new Error("the quiet detection's own block does not parse");
      return { ok: true, value: { raw: NO_CANDIDATES, parsed: parsed.value } };
    },
    plan: async (): Promise<Result<RefactorPlan>> => {
      throw new Error("a detection that found no candidate plans no round");
    },
  };
}

// --- The review boundary: two seats that answer from a script ---

/** What one review seat answers one pass with: a document, or the refusal it ends with. */
type ReviewAnswer =
  | { readonly document: ReviewOutput }
  | { readonly refuse: DomainRejectionCode; readonly detail: string };

interface ScriptedReview {
  readonly seat: SeatedReview;
  /** Every input the pipeline handed the seat, in order. */
  readonly inputs: ReviewInput[];
  next(answer: ReviewAnswer): void;
}

/** The review seat a case scripts, so what the pipeline asked it and answered with is readable. */
function scriptedReview(seat: ReviewSeat): ScriptedReview {
  const queued: ReviewAnswer[] = [];
  const inputs: ReviewInput[] = [];
  return {
    seat: {
      model: { provider: `${seat}-provider`, modelId: `${seat}-model` },
      async review(input: ReviewInput): Promise<Result<ReviewOutput>> {
        inputs.push(input);
        const answer = queued.shift();
        if (answer === undefined) {
          throw new Error(`the ${seat} seat was consulted without a scripted answer`);
        }
        if ("refuse" in answer) {
          return { ok: false, error: [{ code: answer.refuse, detail: answer.detail }] };
        }
        return { ok: true, value: answer.document };
      },
    },
    inputs,
    next(answer) {
      queued.push(answer);
    },
  };
}

/** One review document, with the findings a case scripts. */
function reviewDocument(seat: ReviewSeat, findings: readonly ReviewFinding[]): ReviewOutput {
  return {
    schemaVersion: 1,
    seat,
    summary: `the ${seat} seat reviewed the change`,
    findings: [...findings],
  };
}

/**
 * The review seat the standard run is given, for the seat a case does not script:
 * it finds nothing to fix, so a case about another step is never a case about a
 * review finding.
 */
function cleanReview(seat: ReviewSeat): SeatedReview {
  return {
    model: { provider: `${seat}-provider`, modelId: `${seat}-model` },
    review: async (): Promise<Result<ReviewOutput>> => ({
      ok: true,
      value: reviewDocument(seat, []),
    }),
  };
}

// --- The pipeline's options, and the run up to a phase ---

function modelClient(): {
  readonly models: Models;
  readonly environment: Readonly<Record<string, string>>;
} {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  return {
    models,
    environment: {
      [WORKER_PROVIDER_VARIABLE]: faux.provider.id,
      [WORKER_MODEL_VARIABLE]: faux.getModel().id,
    },
  };
}

interface Seams {
  readonly worker: WorkerFactory;
  readonly decider?: DeciderEngine;
  readonly deciderStrong?: DeciderEngine;
  readonly planner?: PlannerSeat;
  readonly reviewer?: SeatedReview;
  readonly qa?: SeatedReview;
  readonly refactor?: RefactorSeat;
  readonly restartLimit?: number;
  readonly models?: Models;
  readonly environment?: Readonly<Record<string, string>>;
}

function pipelineOptions(f: Fixture, seams: Seams): PipelineOptions {
  const client = modelClient();
  return {
    workspace: f.root,
    store: f.store,
    git: gitRunnerFor(f.root),
    runner: commandRunnerFor(f),
    environment: seams.environment ?? client.environment,
    models: seams.models ?? client.models,
    restartLimit: seams.restartLimit ?? RESTART_LIMIT,
    worker: seams.worker,
    planner: seams.planner ?? standardPlanner(),
    reviewer: seams.reviewer ?? cleanReview("reviewer"),
    qa: seams.qa ?? cleanReview("qa"),
    refactor: seams.refactor ?? quietDetection(),
    ...(seams.decider === undefined ? {} : { decider: seams.decider }),
    ...(seams.deciderStrong === undefined ? {} : { deciderStrong: seams.deciderStrong }),
    clock: () => AT,
  };
}

const NEW_GREETING =
  'export const greeting = (name: string): string => `hello ${name}`;\n';

/** The greeting the fix attempt leaves: the empty name the review flagged, handled. */
const FIXED_GREETING =
  'export const greeting = (name: string): string => `hello ${name === "" ? "nobody" : name}`;\n';

/** The run up to the implementation phase: initialised, approved, advanced out of ticket. */
async function toImplementation(
  f: Fixture,
  options: PipelineOptions,
  overrides: Readonly<Record<string, unknown>> = {},
): Promise<void> {
  const started = await initRun(options, initInput(f, overrides));
  assert.equal(started.kind, "initialised", `init refused the run: ${started.reason}`);
  const approved = await approveGoal(options, { approver: "pablo" });
  assert.equal(approved.kind, "approved", `approve-goal refused the run: ${approved.reason}`);
  const advanced = await advance(options, { from: "ticket" });
  assert.equal(advanced.kind, "advanced", `advance out of ticket: ${advanced.reason}`);
  assert.equal(advanced.phase, "implementation");
}

/**
 * The run up to the review phase: implemented by one scoped attempt over a green
 * check, which the implementation guard accepts and the machine advances to the
 * review round.
 */
async function toReview(
  f: Fixture,
  options: PipelineOptions,
  worker: ScriptedWorker,
  overrides: Readonly<Record<string, unknown>> = {},
): Promise<void> {
  await toImplementation(f, options, overrides);
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });
  const implemented = await advance(options, { from: "implementation" });
  assert.equal(implemented.kind, "advanced", `the green attempt advances: ${implemented.reason}`);
  assert.equal(implemented.phase, "review", "a green attempt lands in the review round");
}

// --- Behaviour 1: init creates the run, and refuses to start anywhere else ---

test("init records the workspace, the run branch and the base commit, and starts the run in ticket", async (context) => {
  const f = await fixture(context);
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });

  const result = await initRun(options, initInput(f));

  assert.equal(result.kind, "initialised", "a clean worktree on the run branch starts the run");
  assert.equal(result.phase, "ticket", "the run starts in the ticket phase");
  assert.equal(result.view?.expectedBranch, "main", "the run records its branch");
  assert.equal(result.view?.baseCommit, f.baseCommit, "the run records its base commit");
  assert.equal(result.view?.runId, "run-1");
  assert.equal(result.view?.status, "open", "the lifecycle is open");
  assert.equal(
    result.view?.requestSha256,
    sha256Hex(goalText()),
    "the run is bound to the goal bytes it was started for",
  );
});

test("init refuses a dirty worktree, another branch and an existing run id without writing", async (context) => {
  const dirty = await fixture(context);
  const dirtyOptions = pipelineOptions(dirty, { worker: driverOf(scriptedWorker(dirty)) });
  await writeRepoFile(dirty.root, "src/uncommitted.ts", "export const uncommitted = 1;\n");
  const refusedDirty = await initRun(dirtyOptions, initInput(dirty));
  assert.equal(refusedDirty.kind, "refused", "a dirty worktree starts no run");
  assert.equal(refusedDirty.code, "WORKSPACE_MISMATCH");
  assert.equal(await showRun(dirtyOptions), null, "the refused init wrote no run");

  const elsewhere = await fixture(context);
  const elsewhereOptions = pipelineOptions(elsewhere, {
    worker: driverOf(scriptedWorker(elsewhere)),
  });
  const refusedBranch = await initRun(
    elsewhereOptions,
    initInput(elsewhere, { expectedBranch: "feat/elsewhere" }),
  );
  assert.equal(refusedBranch.kind, "refused", "a run starts only on the branch it names");
  assert.equal(refusedBranch.code, "WORKSPACE_MISMATCH");
  assert.equal(await showRun(elsewhereOptions), null, "the refused init wrote no run");

  const started = await initRun(elsewhereOptions, initInput(elsewhere, { runId: "run-2" }));
  assert.equal(started.kind, "initialised");
  const before = await showRun(elsewhereOptions);
  const refusedSecond = await initRun(elsewhereOptions, initInput(elsewhere, { runId: "run-3" }));
  assert.equal(refusedSecond.kind, "refused", "an existing run id refuses a second start");
  assert.equal(refusedSecond.code, "RUN_BUSY");
  const after = await showRun(elsewhereOptions);
  assert.deepEqual(after, before, "the refused start wrote nothing");
  assert.equal(after?.runId, "run-2", "the store still holds the run it had");
});

test("init creates the run with no attempt on record, so the first worker attempt is attempt 1", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });

  const started = await initRun(options, initInput(f));
  assert.equal(started.kind, "initialised", `init refused the run: ${started.reason}`);

  // The store alone answers what creating a run records: no admission, no conversation.
  const created = await storedRun(f);
  assert.equal(created.run?.revision, 1, "creating the run records its first revision");
  assert.equal(created.run?.execution, "idle", "a created run executes nothing");
  assert.deepEqual(created.attempts, [], "creating a run admits no attempt");
  assert.equal(created.conversation, null, "creating a run names no conversation");
  assert.equal(started.phase, "ticket", "the created run starts in the ticket phase");

  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });
  await approveGoal(options, { approver: "pablo" });
  await advance(options, { from: "ticket" });
  const advanced = await advance(options, { from: "implementation" });
  assert.equal(advanced.kind, "advanced", `the green attempt advances: ${advanced.reason}`);
  const implementer = (advanced.view?.attempts ?? []).filter(
    (attempt) => attempt.role === "implementer",
  );
  assert.deepEqual(
    implementer.map((attempt) => attempt.attempt),
    [1],
    "no attempt is fabricated, so the first worker attempt is attempt 1",
  );
});

// --- Behaviour 2: approve-goal is the human gate ---

test("approve-goal records the approval bound to the goal hash over a green baseline", async (context) => {
  const f = await fixture(context);
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });
  await initRun(options, initInput(f));

  const result = await approveGoal(options, { approver: "pablo" });

  assert.equal(result.kind, "approved", "a valid goal over a green baseline is approved");
  assert.equal(result.phase, "ticket", "approving does not move the phase");
  assert.equal(result.view?.approval?.approver, "pablo");
  assert.equal(result.view?.approval?.approvedAt, AT);
  assert.equal(
    result.view?.approval?.goalSha256,
    sha256Hex(goalText()),
    "the approval is bound to the hash of the goal bytes it was granted for",
  );
  assert.deepEqual(
    result.view?.approval?.baseline.outcome,
    { kind: "exit", code: 0 },
    "the approval carries the baseline it was granted over",
  );
  assert.deepEqual(
    result.view?.approval?.baseline.argv,
    CHECK_ARGV,
    "the baseline it was granted over is the check the goal names",
  );
});

test("approve-goal records the approval in the run document, and a second approval for the run is refused", async (context) => {
  const f = await fixture(context);
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });
  await initRun(options, initInput(f));

  const approved = await approveGoal(options, { approver: "pablo" });
  assert.equal(approved.kind, "approved", `a valid goal over a green baseline is approved: ${approved.reason}`);

  // The strict reader the store reads with accepts the document the approval lives in.
  const recorded = await storedRun(f);
  const approval = recorded.run?.approval;
  assert.equal(approval?.approver, "pablo", "the approver is in the run document");
  assert.equal(approval?.approvedAt, AT, "the approval records the instant it was granted");
  assert.equal(
    approval?.goalSha256,
    sha256Hex(goalText()),
    "the approval records the goal hash it binds",
  );
  assert.deepEqual(
    approval?.baseline.outcome,
    { kind: "exit", code: 0 },
    "the approval carries the baseline it was granted over",
  );
  assert.deepEqual(approval?.baseline.argv, CHECK_ARGV, "the baseline names the check that ran");

  // One run holds one approval: a second one is refused instead of replacing it.
  const second = await approveGoal(options, { approver: "otra" });
  assert.equal(second.kind, "refused", "a second approval for the same run is refused");
  assert.equal(second.code, "HUMAN_APPROVAL_REQUIRED", "the refusal names the gate that is closed");
  const after = await storedRun(f);
  assert.equal(after.run?.approval?.approver, "pablo", "the approval on record is not replaced");
  assert.equal(second.view?.refusal?.code, "HUMAN_APPROVAL_REQUIRED", "the refusal is recorded");
});

test("approve-goal refuses a goal its projection parser rejects with the parser's own code and writes the refusal", async (context) => {
  const f = await fixture(context);
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });
  const invalid = [
    "# Goal: the greeting function",
    "",
    "Expose greet(name) in the public API.",
    "",
  ].join("\n");
  await initRun(options, initInput(f, { request: invalid }));

  const result = await approveGoal(options, { approver: "pablo" });

  assert.equal(result.kind, "refused", "a goal with no projection block approves nothing");
  assert.equal(result.code, "GOAL_INVALID", "the refusal names the parser's own code");
  assert.equal(result.view?.refusal?.code, "GOAL_INVALID", "the refusal is written");
  assert.match(
    result.view?.refusal?.reason ?? "",
    /carries exactly one json projection block/,
    "the refusal carries the parser's detail verbatim",
  );
  const recorded = await storedRun(f);
  assert.equal(
    recorded.run?.refusal?.code,
    "GOAL_INVALID",
    "the refusal lives in the run document",
  );
  assert.equal(
    recorded.run?.refusal?.phase,
    "ticket",
    "the refusal names the phase it occurred in",
  );
  assert.equal(recorded.run?.refusal?.paths.length, 0, "the refusal carries the paths it blamed");
  assert.equal(recorded.run?.approval, null, "no approval is recorded for a goal the parser rejects");
  assert.equal(result.phase, "ticket", "the phase does not move");
});

test("approve-goal refuses a red baseline with BASELINE_FAILED and the phase does not move", async (context) => {
  const f = await fixture(context);
  f.check.state = "red";
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });
  await initRun(options, initInput(f));

  const result = await approveGoal(options, { approver: "pablo" });

  assert.equal(result.kind, "refused", "a red baseline approves nothing");
  assert.equal(result.code, "BASELINE_FAILED");
  assert.equal(result.view?.refusal?.code, "BASELINE_FAILED", "the refusal is written");
  assert.equal(result.view?.approval, null, "no approval is recorded over a red baseline");
  assert.equal(result.phase, "ticket", "the phase does not move");
});

// --- Behaviour 3: advance executes exactly the state it names ---

test("advance refuses a phase the run is not in with INVALID_TRANSITION", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await initRun(options, initInput(f));
  await approveGoal(options, { approver: "pablo" });

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "refused", "a request for another phase runs no step");
  assert.equal(result.code, "INVALID_TRANSITION");
  assert.equal(result.phase, "ticket", "the run stays where it is");
  assert.deepEqual(worker.conversations, [], "no attempt was opened for a stale request");
});

test("advance executes one step and stops, without chaining the next one", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await initRun(options, initInput(f));
  await approveGoal(options, { approver: "pablo" });

  const result = await advance(options, { from: "ticket" });

  assert.equal(result.kind, "advanced");
  assert.equal(result.phase, "implementation");
  assert.equal(result.view?.status, "open");
  assert.deepEqual(worker.conversations, [], "the ticket step runs no worker attempt");
  assert.equal(
    result.view?.attempts.filter((attempt) => attempt.role === "implementer").length,
    0,
    "the ticket step admits no implementer attempt",
  );
});

// --- Behaviour 3b: the ticket phase derives the ticket, and then decides ---

test("the ticket phase derives through the planner seat and advances when the derivation stays inside the goal", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const planner = scriptedPlanner();
  planner.next({ document: DERIVED_TICKET });
  const options = pipelineOptions(f, {
    worker: driverOf(worker),
    planner: planner.seat,
  });
  await initRun(options, initInput(f));
  await approveGoal(options, { approver: "pablo" });

  const result = await advance(options, { from: "ticket" });

  assert.equal(result.kind, "advanced", `the derived ticket advances the run: ${result.reason}`);
  assert.equal(result.phase, "implementation", "the run reaches the phase the derivation earns");
  assert.equal(planner.inputs.length, 1, "the planner is consulted exactly once");
  assert.equal(
    planner.inputs[0]?.goal,
    goalText(),
    "the planner is handed the goal the run is bound to, verbatim",
  );
  assert.deepEqual(
    planner.inputs[0]?.projection,
    projection(),
    "the planner is handed the projection the goal declares",
  );
  const stored = await storedRun(f);
  assert.deepEqual(
    stored.tickets.map((entry) => entry.doc),
    [DERIVED_TICKET],
    "the derivation the planner answered is the one the store keeps",
  );
  assert.deepEqual(worker.conversations, [], "the ticket step runs no worker attempt");
});

// --- Behaviour 3c: a derivation outside the goal, and the refusal it hands the next one ---

test("a derivation that reaches outside the approved goal records TICKET_OUTSIDE_GOAL, stays at ticket, and hands the refusal to the next derivation", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const planner = scriptedPlanner();
  planner.next({ document: derivedTicket({ allowedPaths: ["docs/goal.md"] }) });
  const options = pipelineOptions(f, {
    worker: driverOf(worker),
    planner: planner.seat,
  });
  await initRun(options, initInput(f));
  await approveGoal(options, { approver: "pablo" });

  const refused = await advance(options, { from: "ticket" });

  assert.equal(refused.kind, "refused", "a derivation outside the goal advances nothing");
  assert.equal(refused.code, "TICKET_OUTSIDE_GOAL", "the refusal names the containment the machine measured");
  assert.deepEqual(
    refused.view?.refusal?.paths,
    ["docs/goal.md"],
    "the refusal records the paths it blamed",
  );
  assert.equal(refused.phase, "ticket", "the run stays at the derivation it has to redo");
  assert.equal(
    refused.view?.approval?.goalSha256,
    sha256Hex(goalText()),
    "the approval the run holds is bound to the goal, and a ticket outside it moves nothing",
  );

  planner.next({ document: DERIVED_TICKET });
  const accepted = await advance(options, { from: "ticket" });

  assert.equal(planner.inputs.length, 2, "the derivation the goal refused is derived again");
  const handed = planner.inputs[1]?.refusal ?? "";
  assert.ok(
    handed.includes("reaches outside the approved goal"),
    "the refused derivation is handed to the planner on the next attempt at the ticket",
  );
  assert.ok(handed.includes("docs/goal.md"), "the refusal names the paths the planner has to correct");
  assert.equal(accepted.kind, "advanced", `the corrected derivation advances: ${accepted.reason}`);
  assert.equal(accepted.phase, "implementation");
});

// --- Behaviour 4: the implementation step runs one attempt and judges it ---

test("a worker that leaves a scoped diff and a green check moves the run to the review round", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });

  const result = await advance(options, { from: "implementation" });

  assert.equal(result.kind, "advanced", `the green attempt advances: ${result.reason}`);
  assert.equal(result.phase, "review", "the change is reviewed before any verdict is asked for");
  const attempt = result.view?.attempts.find((entry) => entry.role === "implementer");
  assert.notEqual(attempt, undefined, "the attempt the worker ran is on record");
  assert.equal(attempt?.conversation, "conversation-1", "the attempt records its own conversation");
  assert.equal(attempt?.answer, "added greet", "the answer is kept verbatim");
});

test("a red check stays in implementation with the guard's code recorded", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  f.check.state = "red";
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });

  const result = await advance(options, { from: "implementation" });

  assert.equal(result.kind, "refused", "a red check advances nothing");
  assert.equal(result.code, "CHECK_FAILED");
  assert.equal(result.phase, "implementation", "the run stays in implementation");
  assert.equal(result.view?.refusal?.code, "CHECK_FAILED", "the guard's code is recorded");
  const recorded = await storedRun(f);
  assert.equal(
    recorded.run?.refusal?.code,
    "CHECK_FAILED",
    "the guard's code is in the run document",
  );
  assert.equal(
    recorded.run?.refusal?.phase,
    "implementation",
    "the refusal names the phase it occurred in",
  );
});

test("a diff outside the approved paths stays in implementation with DIFF_OUTSIDE_PATHS", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  worker.next({ write: { path: "src/elsewhere.ts", content: "export const elsewhere = 1;\n" }, answer: "edited elsewhere" });

  const result = await advance(options, { from: "implementation" });

  assert.equal(result.kind, "refused");
  assert.equal(result.code, "DIFF_OUTSIDE_PATHS");
  assert.equal(result.phase, "implementation");
  assert.equal(result.view?.refusal?.code, "DIFF_OUTSIDE_PATHS");
});

test("an empty diff stays in implementation with EMPTY_DIFF", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  worker.next({ answer: "nothing to change" });

  const result = await advance(options, { from: "implementation" });

  assert.equal(result.kind, "refused");
  assert.equal(result.code, "EMPTY_DIFF");
  assert.equal(result.phase, "implementation");
  assert.equal(result.view?.refusal?.code, "EMPTY_DIFF");
});

// --- Behaviour 5: the seat's check and the guard's measurement, when they part ways ---

/** The receipt one seat check leaves in the store, as the seat's own run of the check wrote it. */
function seatReceipt(overrides: Partial<RunCheckReceipt> = {}): RunCheckReceipt {
  return {
    argv: [...CHECK_ARGV],
    cwd: ".",
    startedAt: AT,
    durationMs: 12,
    outcome: { kind: "exit", code: 0 },
    stdout: "",
    stderr: "",
    ...overrides,
  };
}

test("T51: an attempt whose seat check disagrees with the guard's measurement advances the round and records both outcomes under CHECK_DISAGREEMENT", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  await recordSeatCheck(f.store, {
    attempt: 1,
    receipt: seatReceipt({ outcome: { kind: "exit", code: 1 } }),
  });
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });

  const result = await advance(options, { from: "implementation" });

  assert.equal(result.kind, "advanced", `the disagreement blocks nothing: ${result.reason}`);
  assert.equal(result.phase, "review", "the round advances exactly as it would have");
  assert.equal(result.view?.refusal, null, "a disagreement is recorded, never decided");
  const recorded = await storedRun(f);
  assert.deepEqual(
    recorded.run?.disagreement,
    {
      code: "CHECK_DISAGREEMENT",
      seat: { kind: "exit", code: 1 },
      guard: { kind: "exit", code: 0 },
    },
    "the run document carries both outcomes under the closed code",
  );
  assert.equal(
    recorded.seatChecks.length,
    1,
    "the seat's receipt is on record for the attempt the guard measured",
  );
});

test("T51b: an attempt whose seat check agrees with the guard's measurement leaves the disagreement null", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  await recordSeatCheck(f.store, {
    attempt: 1,
    receipt: seatReceipt({
      startedAt: "2025-12-31T23:59:59.000Z",
      durationMs: 4000,
      stdout: "the seat ran the same command first\n",
    }),
  });
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });

  const result = await advance(options, { from: "implementation" });

  assert.equal(result.kind, "advanced", `the agreeing attempt advances: ${result.reason}`);
  assert.equal(result.phase, "review", "the round advances as it would have");
  const recorded = await storedRun(f);
  assert.equal(recorded.seatChecks.length, 1, "the seat's receipt is on record");
  assert.equal(
    recorded.run?.disagreement,
    null,
    "two runs that agree on the outcome leave no disagreement, empty or otherwise",
  );
});

test("T51c: an attempt with no seat check on record leaves the disagreement null", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });

  const result = await advance(options, { from: "implementation" });

  assert.equal(result.kind, "advanced", `the attempt advances: ${result.reason}`);
  assert.equal(result.phase, "review", "the round advances as it would have");
  const recorded = await storedRun(f);
  assert.equal(recorded.seatChecks.length, 0, "the attempt ran no check of its own");
  assert.equal(
    recorded.run?.disagreement,
    null,
    "a guard measurement with no seat's run beside it disagrees with nothing",
  );
});

test("the next attempt is handed the artifacts and the refusal, never the previous transcript", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  f.check.state = "red";
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "FIRST-ANSWER" });
  const refused = await advance(options, { from: "implementation" });
  assert.equal(refused.kind, "refused", "the first attempt is refused");

  f.check.state = "green";
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "SECOND-ANSWER" });
  const accepted = await advance(options, { from: "implementation" });

  assert.equal(accepted.kind, "advanced", `the second attempt advances: ${accepted.reason}`);
  const second = worker.prompts[1] ?? "";
  assert.ok(second.includes("CHECK_FAILED"), "the retry is told what refused the attempt before");
  assert.ok(second.includes(NEW_GREETING.trim()), "the retry is handed the diff it inherits");
  assert.ok(
    !second.includes("FIRST-ANSWER"),
    "the retry is handed artifacts, not the previous attempt's transcript",
  );
  assert.notEqual(
    worker.conversations[0],
    worker.conversations[1],
    "each attempt runs in a conversation of its own",
  );
});

test("a request that arrives while an attempt is in flight is refused and leaves that attempt in flight", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);

  // A process died after admitting an attempt and before its answer arrived.
  const runtime = await openRuntime(f.store, { restartLimit: RESTART_LIMIT });
  await runtime.admit({
    runId: "run-1",
    request: goalText(),
    expectedBranch: "main",
    baseCommit: f.baseCommit,
    attempt: 1,
    role: "implementer",
    readablePaths: ["src/greeting.ts", "src/index.ts"],
    writablePaths: ["src/greeting.ts"],
    conversation: "conversation-in-flight",
    at: AT,
  });
  await runtime.close();

  const refusedAttempt = await advance(options, { from: "implementation" });

  assert.equal(refusedAttempt.kind, "refused", "a request during an attempt is refused");
  assert.equal(refusedAttempt.code, "ATTEMPT_IN_FLIGHT");
  assert.deepEqual(worker.conversations, [], "no second attempt is opened while one is in flight");
  assert.equal(refusedAttempt.phase, "implementation", "the phase does not move");

  // The resume continues the attempt it found in flight, in the conversation
  // that attempt was admitted with: no second conversation is created, and the
  // answer the worker produces is the attempt's own.
  worker.next({
    write: { path: "src/greeting.ts", content: NEW_GREETING },
    answer: "the interrupted attempt's answer",
  });
  const resumed = await resumeRun(options);
  assert.deepEqual(
    worker.reopened,
    ["conversation-in-flight"],
    "the resume attaches to the conversation the attempt in flight was admitted in",
  );
  assert.deepEqual(worker.conversations, [], "the resume opens no conversation of its own");
  assert.equal(resumed.kind, "advanced", `the resumed attempt answers and advances: ${resumed.reason}`);
  assert.equal(
    resumed.view?.conversation,
    "conversation-in-flight",
    "the answer is recorded against the conversation it was asked in",
  );
  assert.equal(
    resumed.view?.attempts.at(-1)?.answer,
    "the interrupted attempt's answer",
    "the answer the resume produced is the attempt's answer",
  );
  assert.match(
    worker.prompts[0] ?? "",
    /resumed/,
    "the follow-up names the interruption, so the attempt knows it is being continued",
  );
  assert.equal(
    (worker.prompts[0] ?? "").includes("Expose greet(name)"),
    false,
    "the follow-up repeats none of the request the conversation already holds",
  );
});

// --- Behaviour 14: an answer already stored and already rechecked is applied, not discarded ---
//
// The store is the record, so the window between the two commits the implementation
// step makes — the answer it stores and the transition that answer earns — is a
// state the record can hold: an answered attempt the run still marks as running.
// The resume below closes that window; every case reaches it through the runtime's
// own admission and answer, which is the pair a dead process leaves behind.

/**
 * The state a killed process leaves between storing the attempt's answer and
 * recording the transition that answer earned: the attempt is admitted and
 * answered, the workspace carries what the answer left, and the run still reads
 * execution=running. Nothing else is written, and no model is reached.
 */
async function diedAfterAnswer(f: Fixture, answer: string): Promise<void> {
  // What the worker left in the workspace before it answered.
  await writeRepoFile(f.root, "src/greeting.ts", NEW_GREETING);
  const runtime = await openRuntime(f.store, { restartLimit: RESTART_LIMIT });
  try {
    await runtime.admit({
      runId: "run-1",
      request: goalText(),
      expectedBranch: "main",
      baseCommit: f.baseCommit,
      attempt: 1,
      role: "implementer",
      readablePaths: ["src/greeting.ts", "src/index.ts"],
      writablePaths: ["src/greeting.ts"],
      conversation: "conversation-1",
      at: AT,
    });
    // The evidence the store keeps verbatim beside the answer. The resume
    // re-measures the workspace, so this field is never interpreted.
    await runtime.answer({ attempt: 1, answer, evidence: "{}" });
  } finally {
    await runtime.close();
  }
}

test("a resume applies the answer the store already holds and commits the transition its objective recheck earns", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  await diedAfterAnswer(f, "added greet");

  const crashed = await storedRun(f);
  assert.equal(crashed.run?.revision, 3, "the dead process left the revision its admission recorded");
  assert.equal(crashed.run?.execution, "running", "the dead process left the run executing");

  const resumed = await resumeRun(options);

  assert.equal(
    resumed.kind,
    "advanced",
    `the resume commits the transition the stored answer earned: ${resumed.reason}`,
  );
  assert.equal(resumed.phase, "review", "the run reaches the phase the interrupted step would have reached");
  const recorded = await storedRun(f);
  assert.deepEqual(
    (recorded.run?.history ?? []).map((entry) => entry.outcome),
    ["admitted", "advanced", "admitted", "advanced"],
    "the store records the transition the dead process never wrote, in order",
  );
  assert.equal(recorded.run?.revision, 4, "the resume commits exactly one transition");
  assert.equal(recorded.run?.execution, "idle", "the commit releases the attempt that answered");
  assert.equal(
    resumed.view?.attempts.at(-1)?.answer,
    "added greet",
    "the answer applied is the one the store already held",
  );
});

test("the resume applies the stored answer without asking the worker or a decision seat for anything", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  faux.setResponses([fauxAssistantMessage([fauxText("an answer the resume must not ask for")])]);
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const seated: number[] = [];
  const options = pipelineOptions(f, {
    worker: (restartLimit: number) => {
      seated.push(restartLimit);
      return { ok: true, value: worker.driver };
    },
    models,
    environment: {
      [WORKER_PROVIDER_VARIABLE]: faux.provider.id,
      [WORKER_MODEL_VARIABLE]: faux.getModel().id,
    },
    decider,
  });
  await toImplementation(f, options);
  await diedAfterAnswer(f, "added greet");
  const askedBefore = faux.state.callCount;
  assert.deepEqual(seated, [], "no seat is built before the resume asks for one");

  const resumed = await resumeRun(options);

  assert.equal(
    resumed.kind,
    "advanced",
    `the resume applies the answer already on record: ${resumed.reason}`,
  );
  assert.deepEqual(worker.conversations, [], "the resume opens no conversation, so it runs no attempt");
  assert.deepEqual(worker.prompts, [], "the resume asks the worker nothing");
  assert.deepEqual(worker.reopened, [], "the resume reopens no conversation either");
  assert.deepEqual(seated, [], "the resume builds no worker seat and asks no seat for a verdict");
  assert.deepEqual(decider.dispatches, [], "no decision seat is consulted");
  assert.equal(faux.state.callCount, askedBefore, "the model client receives no request");
  assert.equal(faux.getPendingResponseCount(), 1, "the scripted model answer is never consumed");
});

test("a resume whose objective recheck fails records the refusal and releases the attempt for the next one", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  f.check.state = "red";
  await diedAfterAnswer(f, "added greet");

  const resumed = await resumeRun(options);

  assert.equal(resumed.kind, "refused", `a red recheck refuses the answer: ${resumed.reason}`);
  assert.equal(resumed.code, "CHECK_FAILED", "the refusal names the code the ticket check earned");
  assert.equal(resumed.phase, "implementation", "the phase stays where it is");
  const recorded = await storedRun(f);
  assert.equal(recorded.run?.refusal?.code, "CHECK_FAILED", "the refusal is in the run document");
  assert.equal(
    recorded.run?.refusal?.phase,
    "implementation",
    "the refusal names the phase it occurred in",
  );
  assert.equal(recorded.run?.history.at(-1)?.outcome, "rejected", "the refusal is a recorded transition");
  assert.equal(recorded.run?.execution, "idle", "the attempt that answered is released");

  // The next step opens the attempt after the one that failed, in the same phase.
  f.check.state = "green";
  worker.next({
    write: { path: "src/greeting.ts", content: NEW_GREETING },
    answer: "added greet again",
  });
  const next = await advance(options, { from: "implementation" });
  assert.equal(next.kind, "advanced", `the next attempt advances: ${next.reason}`);
  assert.deepEqual(
    (next.view?.attempts ?? [])
      .filter((attempt) => attempt.role === "implementer")
      .map((attempt) => attempt.attempt),
    [1, 2],
    "the next attempt is numbered after the one that failed",
  );
});

test("a second resume over an answer already applied commits nothing and reports the run where it stands", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);
  await diedAfterAnswer(f, "added greet");

  const first = await resumeRun(options);
  assert.equal(first.kind, "advanced", `the first resume applies the answer: ${first.reason}`);
  const applied = await storedRun(f);

  const second = await resumeRun(options);

  assert.equal(
    second.kind,
    "resumed",
    `the second resume reports the run and refuses nothing: ${second.reason}`,
  );
  assert.equal(
    second.view?.revision,
    first.view?.revision,
    "the revision after the second resume is the revision after the first",
  );
  const after = await storedRun(f);
  assert.equal(after.run?.revision, applied.run?.revision, "a second resume moves no revision");
  assert.deepEqual(after.run?.history, applied.run?.history, "a second resume records no transition");
  assert.deepEqual(worker.conversations, [], "neither resume asks the worker for an answer");
});

// --- Behaviour 5b: the review phase consults both seats, and a fix attempt comes back to them ---

/** The finding one seat reports as a defect: a severity, at a line of the diff. */
const STYLE_FINDING: ReviewFinding = {
  severity: "MEDIUM",
  path: "src/greeting.ts",
  line: 1,
  message: "the greeting builds its answer with a template instead of a literal",
};

const EMPTY_NAME_FINDING: ReviewFinding = {
  severity: "HIGH",
  path: "src/greeting.ts",
  line: 1,
  message: "the greeting says hello to a missing name instead of handling it",
};

/** The run up to a blocked review round: both seats scripted, one round that found a defect. */
async function toBlockedReview(
  f: Fixture,
  options: PipelineOptions,
  worker: ScriptedWorker,
  reviewer: ScriptedReview,
  qa: ScriptedReview,
): Promise<void> {
  await toReview(f, options, worker);
  reviewer.next({ document: reviewDocument("reviewer", [STYLE_FINDING]) });
  qa.next({ document: reviewDocument("qa", [EMPTY_NAME_FINDING]) });
  const blocked = await advance(options, { from: "review" });
  assert.equal(blocked.kind, "refused", `the round is blocked: ${blocked.reason}`);
  assert.equal(blocked.code, "REVIEW_BLOCKED");
  assert.equal(blocked.phase, "review");
}

test("the review step consults both seats over the diff of the change, records both documents, and the HIGH finding is the seam while the MEDIUM is not", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const reviewer = scriptedReview("reviewer");
  const qa = scriptedReview("qa");
  const options = pipelineOptions(f, {
    worker: driverOf(worker),
    reviewer: reviewer.seat,
    qa: qa.seat,
  });
  await toReview(f, options, worker);
  reviewer.next({ document: reviewDocument("reviewer", [STYLE_FINDING]) });
  qa.next({ document: reviewDocument("qa", [EMPTY_NAME_FINDING]) });

  const result = await advance(options, { from: "review" });

  assert.equal(result.kind, "refused", `a blocking finding does not close the round: ${result.reason}`);
  assert.equal(result.code, "REVIEW_BLOCKED");
  assert.equal(result.phase, "review");
  assert.equal(reviewer.inputs.length, 1, "the reviewer seat is consulted once");
  assert.equal(qa.inputs.length, 1, "the qa seat is consulted once");
  assert.deepEqual(
    qa.inputs[0]?.diff,
    reviewer.inputs[0]?.diff,
    "both seats are consulted over the one diff of the change",
  );
  assert.ok(
    (qa.inputs[0]?.diff.patch ?? "").includes(NEW_GREETING.trim()),
    "the seats review the patch the change left, not a summary of it",
  );
  assert.deepEqual(qa.inputs[0]?.diff.files, ["src/greeting.ts"], "the seats are told the paths the diff touched");
  assert.deepEqual(
    qa.inputs[0]?.ticket,
    DERIVED_TICKET,
    "both seats review against the ticket the run derives and not another document",
  );

  const stored = await storedRun(f);
  assert.deepEqual(
    stored.reviews.map((record) => record.seat),
    ["reviewer", "qa"],
    "the store keeps one document per seat",
  );
  assert.deepEqual(
    stored.reviews.map((record) => record.output.findings),
    [[STYLE_FINDING], [EMPTY_NAME_FINDING]],
    "each document is recorded with the findings it reports",
  );
  assert.deepEqual(
    stored.reviews.map((record) => record.diffFiles),
    [["src/greeting.ts"], ["src/greeting.ts"]],
    "each document is recorded against the diff it answered",
  );

  const reason = result.view?.refusal?.reason ?? "";
  assert.match(reason, /qa HIGH src\/greeting\.ts:1/, "the seam names the seat, the severity and path:line");
  assert.ok(reason.includes(EMPTY_NAME_FINDING.message), "the seam carries the finding's message");
  assert.equal(
    reason.includes(STYLE_FINDING.message),
    false,
    "a MEDIUM finding opens no fix attempt, so it is no seam of this round",
  );
  assert.deepEqual(result.view?.refusal?.paths, ["src/greeting.ts"], "the refusal blames the seam path");
  assert.equal(result.view?.status, "open", "the lifecycle is not closed by a blocked round");
});

test("the next call runs one fix attempt with the finding as its seam, re-reviews the diff it left and advances to verdict", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const reviewer = scriptedReview("reviewer");
  const qa = scriptedReview("qa");
  const options = pipelineOptions(f, {
    worker: driverOf(worker),
    reviewer: reviewer.seat,
    qa: qa.seat,
  });
  await toBlockedReview(f, options, worker, reviewer, qa);

  worker.next({ write: { path: "src/greeting.ts", content: FIXED_GREETING }, answer: "handled the empty name" });
  reviewer.next({ document: reviewDocument("reviewer", []) });
  qa.next({ document: reviewDocument("qa", []) });

  const fixed = await advance(options, { from: "review" });

  assert.equal(fixed.kind, "advanced", `a clean re-review advances the run: ${fixed.reason}`);
  assert.equal(fixed.phase, "verdict", "the round that found nothing blocking hands the run to the verdict");
  assert.equal(worker.conversations.length, 2, "exactly one fix attempt runs, in a conversation of its own");
  const seam = worker.prompts[1] ?? "";
  assert.ok(seam.includes("qa HIGH src/greeting.ts:1"), "the fix attempt is handed the finding as its seam");
  assert.ok(seam.includes(EMPTY_NAME_FINDING.message), "the seam reaches the worker with the finding's message");
  assert.deepEqual(worker.reopened, [], "the fix attempt opens its own conversation");

  assert.equal(reviewer.inputs.length, 2, "the reviewer seat reviews the diff the fix left");
  assert.equal(qa.inputs.length, 2, "the qa seat reviews the diff the fix left");
  assert.ok(
    (qa.inputs[1]?.diff.patch ?? "").includes(FIXED_GREETING.trim()),
    "the re-review is handed the diff the fix attempt left, not the one it was opened for",
  );
  const stored = await storedRun(f);
  assert.deepEqual(
    stored.attempts.map((attempt) => attempt.role),
    ["implementer", "implementer"],
    "the fix attempt is an implementer attempt",
  );
  assert.equal(stored.reviews.length, 4, "both seats answered the round and its re-review");
  assert.deepEqual(
    stored.run?.history.map((entry) => entry.outcome),
    ["admitted", "advanced", "admitted", "advanced", "rejected", "admitted", "advanced"],
    "the round that blocked, the fix attempt and the round it earned are each on record",
  );
});

test("a fix attempt whose diff leaves allowedPaths is refused with DIFF_OUTSIDE_PATHS, stays at review and records no review", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const reviewer = scriptedReview("reviewer");
  const qa = scriptedReview("qa");
  const options = pipelineOptions(f, {
    worker: driverOf(worker),
    reviewer: reviewer.seat,
    qa: qa.seat,
  });
  await toBlockedReview(f, options, worker, reviewer, qa);

  worker.next({ write: { path: "src/elsewhere.ts", content: "export const elsewhere = 1;\n" }, answer: "edited elsewhere" });

  const refused = await advance(options, { from: "review" });

  assert.equal(refused.kind, "refused", `a fix outside the ticket is refused: ${refused.reason}`);
  assert.equal(refused.code, "DIFF_OUTSIDE_PATHS");
  assert.equal(refused.phase, "review", "the phase stays at the review round");
  assert.equal(refused.view?.refusal?.phase, "review", "the refusal names the phase it occurred in");
  const stored = await storedRun(f);
  assert.equal(stored.reviews.length, 2, "a refused fix attempt is never re-reviewed in the same call");
  assert.equal(stored.run?.execution, "idle", "the attempt that answered is released");
  assert.equal(stored.run?.lifecycle.status, "open", "a refused fix closes nothing");
});

test("a round still blocked with the fix budget spent completes the run failed with REVIEW_BLOCKED", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const reviewer = scriptedReview("reviewer");
  const qa = scriptedReview("qa");
  const options = pipelineOptions(f, {
    worker: driverOf(worker),
    reviewer: reviewer.seat,
    qa: qa.seat,
  });
  await toBlockedReview(f, options, worker, reviewer, qa);

  worker.next({ write: { path: "src/greeting.ts", content: FIXED_GREETING }, answer: "handled the empty name" });
  reviewer.next({ document: reviewDocument("reviewer", []) });
  qa.next({ document: reviewDocument("qa", [EMPTY_NAME_FINDING]) });

  const closed = await advance(options, { from: "review" });

  assert.equal(closed.kind, "completed", `a round out of fix attempts closes the run: ${closed.reason}`);
  assert.equal(closed.verdict, "failed");
  assert.equal(closed.code, "REVIEW_BLOCKED", "a rule-closed completion carries its code");
  assert.equal(closed.phase, "review", "the run closes where it stood, and it never regresses");
  assert.equal(closed.view?.status, "completed");
  assert.equal(closed.view?.verdict, "failed");
  const stored = await storedRun(f);
  assert.equal(stored.run?.lifecycle.status, "completed");
  assert.deepEqual(stored.run?.lifecycle, { status: "completed", verdict: "failed" });
  assert.equal(stored.run?.refusal?.code, "REVIEW_BLOCKED", "the refusal the rule closed on is on record");
  assert.equal(stored.run?.refusal?.phase, "review");
  assert.equal(stored.run?.history.at(-1)?.outcome, "completed");
  assert.equal(stored.reviews.length, 4, "the re-review is recorded before the round closes");
});

// --- Behaviour 5: the verdict step rechecks before it consults the decision seat ---

/** The run walked to the verdict phase over a clean round, and the seats a case scripts. */
async function toVerdict(
  context: TestContext,
  seams: Omit<Seams, "worker">,
  overrides: Readonly<Record<string, unknown>> = {},
): Promise<{
  readonly f: Fixture;
  readonly options: PipelineOptions;
  readonly worker: ScriptedWorker;
}> {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker), ...seams });
  await toReview(f, options, worker, overrides);
  const reviewed = await advance(options, { from: "review" });
  assert.equal(reviewed.kind, "advanced", `the clean round advances: ${reviewed.reason}`);
  return { f, options, worker };
}

/** The run walked to the refactor phase over the verdict the seat returned, ready for its round. */
async function toRefactor(
  context: TestContext,
  seams: Omit<Seams, "worker">,
  overrides: Readonly<Record<string, unknown>> = {},
): Promise<{
  readonly f: Fixture;
  readonly options: PipelineOptions;
  readonly worker: ScriptedWorker;
}> {
  const walked = await toVerdict(context, seams, overrides);
  const verdict = await advance(walked.options, { from: "verdict" });
  assert.equal(verdict.kind, "advanced", `the verdict advances the run: ${verdict.reason}`);
  assert.equal(verdict.phase, "refactor", "the round the detection measures is next");
  return walked;
}

test("T46: a verified decision document advances the run to refactor, with one row carrying the engine the seat answered under", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const { f, options } = await toVerdict(context, { decider });

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "advanced", `the verdict advances the run: ${result.reason}`);
  assert.equal(result.phase, "refactor", "the refactor phase follows the verdict");
  assert.equal(result.verdict, null, "an advance closes nothing");
  assert.equal(result.view?.status, "open", "the lifecycle stays open until the round closes");
  assert.equal(
    result.view?.judgement,
    null,
    "an advance out of verdict records no final judgement: the decision row carries what was decided",
  );
  assert.equal(decider.dispatches.length, 1, "the decision seat is consulted exactly once");
  assert.deepEqual(decider.dispatches[0]?.scope, {}, "the verdict phase offers no id and no band");

  const prompt = decider.dispatches[0]?.prompt ?? "";
  assert.ok(prompt.includes(NEW_GREETING.trim()), "the seat is handed the final diff");
  assert.ok(prompt.includes(DERIVED_TICKET.id), "the seat is handed the ticket verbatim");

  const stored = await storedRun(f);
  assert.equal(stored.decisions.length, 1, "one decision row per call");
  assert.equal(stored.decisions[0]?.engine, "chat", "the row carries the engine that produced it");
  assert.deepEqual(stored.decisions[0]?.document, VERIFIED);
});

test("a partial decision document closes the run partial once the detection found nothing to refactor", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: PARTIAL }]);
  const { options } = await toVerdict(context, { decider });

  const advanced = await advance(options, { from: "verdict" });
  assert.equal(advanced.kind, "advanced", `the verdict advances the run: ${advanced.reason}`);
  const result = await advance(options, { from: "refactor" });

  assert.equal(result.kind, "completed", `the run completes: ${result.reason}`);
  assert.equal(result.verdict, "partial", "the seat's partial verdict closes the run partial");
  assert.equal(result.view?.status, "completed");
});

test("a failed recheck never reaches the decision seat and records OBJECTIVE_RECHECK_FAILED", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const { f, options } = await toVerdict(context, { decider });
  f.check.state = "red";

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "refused", "a failed recheck completes nothing");
  assert.equal(result.code, "OBJECTIVE_RECHECK_FAILED");
  assert.equal(result.phase, "verdict", "the run stays at verdict");
  assert.equal(result.view?.status, "open", "the lifecycle stays open");
  assert.deepEqual(decider.dispatches, [], "no decision seat is consulted over a failed check");
  assert.equal(
    result.view?.judgement,
    null,
    "a refusal writes no judgement: the artifact it was recorded against is on its receipt",
  );
});

test("a stale request consults no decision seat", async (context) => {
  const f = await fixture(context);
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const options = pipelineOptions(f, {
    worker: driverOf(scriptedWorker(f)),
    decider,
  });
  await initRun(options, initInput(f));

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "refused", "a request the phase does not accept changes nothing");
  assert.equal(result.code, "INVALID_TRANSITION");
  assert.deepEqual(decider.dispatches, [], "the seat stays unconsulted for a stale request");
});

test("a malformed decision document keeps the run at verdict with DECISION_INVALID, writes no row and hands the refusal to the next dispatch", async (context) => {
  const decider = scriptedDecider([MALFORMED, { ok: true, value: VERIFIED }]);
  const { f, options } = await toVerdict(context, { decider });

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "refused", "a document that does not parse completes nothing");
  assert.equal(result.code, "DECISION_INVALID");
  assert.equal(result.phase, "verdict", "the run stays at verdict");
  assert.equal(result.view?.status, "open", "the lifecycle stays open");
  assert.equal(result.view?.refusal?.code, "DECISION_INVALID", "the refusal is written");
  assert.match(result.reason, /not valid JSON/, "the refusal carries the validator's detail");
  assert.equal(
    result.view?.judgement,
    null,
    "a refusal writes no judgement, so nothing closes the run here",
  );
  const refused = await storedRun(f);
  assert.equal(refused.decisions.length, 0, "a document that does not parse is not a decision");

  const next = await advance(options, { from: "verdict" });

  assert.equal(next.kind, "advanced", `the retry advances the run: ${next.reason}`);
  assert.equal(next.phase, "refactor", "the retry lands the run in the refactor phase");
  const second = decider.dispatches[1]?.prompt ?? "";
  assert.ok(
    second.includes("DECISION_INVALID"),
    "the refusal the run holds travels to the next dispatch",
  );
  assert.equal((await storedRun(f)).decisions.length, 1, "the retry writes the one row it parsed");
});

test("T47: an escalation the appeal escalates too is refused at verdict with ESCALATION_EXHAUSTED, with one row per seat", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: ESCALATE }], "chat");
  const deciderStrong = scriptedDecider([{ ok: true, value: ESCALATE }], "classifier");
  const { f, options } = await toVerdict(context, { decider, deciderStrong });

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "refused", "a round the appeal escalated too does not close");
  assert.equal(result.code, "ESCALATION_EXHAUSTED");
  assert.equal(result.phase, "verdict", "the phase does not move");
  assert.equal(result.view?.status, "open", "the lifecycle stays open");
  assert.equal(result.view?.refusal?.code, "ESCALATION_EXHAUSTED", "the refusal is on record");
  assert.equal(result.view?.verdict, null, "no verdict closed the run");

  assert.equal(decider.dispatches.length, 1, "the ordinary seat is asked once");
  assert.equal(deciderStrong.dispatches.length, 1, "the appeal seat is asked once");
  assert.ok(
    (deciderStrong.dispatches[0]?.prompt ?? "").includes(ESCALATE.reason),
    "the appeal is handed the reason the ordinary seat escalated with",
  );

  const stored = await storedRun(f);
  assert.deepEqual(
    stored.decisions.map((record) => record.engine),
    ["chat", "classifier"],
    "the escalation is two rows, each carrying the engine that produced it",
  );
  assert.deepEqual(
    stored.decisions.map((record) => record.document),
    [ESCALATE, ESCALATE],
    "each row holds the document its own seat returned",
  );
});

test("an escalation the appeal answers closes the run with the appeal's document", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: ESCALATE }], "chat");
  const deciderStrong = scriptedDecider([{ ok: true, value: PARTIAL }], "classifier");
  const { f, options } = await toVerdict(context, { decider, deciderStrong });

  const advanced = await advance(options, { from: "verdict" });
  assert.equal(advanced.kind, "advanced", `the appeal's document advances the run: ${advanced.reason}`);
  const result = await advance(options, { from: "refactor" });

  assert.equal(result.kind, "completed", `the appeal closes the round: ${result.reason}`);
  assert.equal(result.verdict, "partial", "the appeal's document is the final one");
  assert.equal((await storedRun(f)).decisions.length, 2, "the appeal writes its own row");
});

test("a verdict phase with no decision seat is blocked with MODEL_UNAVAILABLE naming the seat, and writes nothing", async (context) => {
  const { f, options } = await toVerdict(context, {});
  const before = (await storedRun(f)).run?.revision;

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "blocked", "no seat means no verdict, and no refusal either");
  assert.equal(result.code, "MODEL_UNAVAILABLE");
  assert.match(result.reason, /ATELIER_DECIDER/, "the block names the seat that is missing");
  assert.equal((await storedRun(f)).run?.revision, before, "a blocked step writes nothing");
});

// --- The refactor phase: the round the detection measures closes the run (T48) ---

/**
 * The seal the detection's selector carries: one line per tracked file of the area, sorted by path,
 * each line the sha256 of that file's bytes. The test recomputes it from the worktree instead of
 * taking the value production reports, so a seal that stops hashing the bytes fails here.
 */
async function areaSeal(root: string, area: readonly string[]): Promise<string> {
  const listed = await git(root, ["ls-files", "--full-name", "-z", "--", ...area]);
  const paths = [...new Set(listed.stdout.split("\0").filter((path) => path.length > 0))].sort();
  const lines: string[] = [];
  for (const path of paths) {
    lines.push(`${createHash("sha256").update(await readFile(join(root, path))).digest("hex")}  ${path}\n`);
  }
  return sha256Hex(lines.join(""));
}

test("T48: a detection that found no candidate completes the run with the decision seat's verdict, and the chain closes there", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const detection = scriptedDetection();
  const { f, options } = await toVerdict(context, { decider, refactor: detection.seat });

  const verdict = await advance(options, { from: "verdict" });
  assert.equal(verdict.kind, "advanced", `the verdict advances the run: ${verdict.reason}`);
  assert.equal(verdict.phase, "refactor", "the verdict hands the run to the refactor phase");

  detection.next({ raw: NO_CANDIDATES });
  const closed = await advance(options, { from: "refactor" });

  assert.equal(closed.kind, "completed", `the run completes: ${closed.reason}`);
  assert.equal(closed.verdict, "verified", "the completion carries the verdict the decision seat returned");
  assert.equal(closed.code, null, "a model never closes a run with a code");
  assert.equal(closed.phase, "refactor", "the run closes where it stood");
  assert.equal(closed.view?.status, "completed");
  assert.equal(closed.view?.verdict, "verified");
  const judgement = closed.view?.judgement;
  assert.equal(judgement?.kind, "verdict", "a verdict is what the run closed on");
  assert.equal(
    judgement?.kind === "verdict" ? judgement.verdict : null,
    "verified",
    "the judgement carries the verdict the decision seat returned",
  );
  assert.equal(
    judgement?.artifactSha256,
    await areaSeal(f.root, GOAL_AREA),
    "the closing judgement names the sealed area the detection walked",
  );

  const stored = await storedRun(f);
  assert.equal(stored.candidates.length, 1, "the block the seat answered is on record");
  assert.equal(stored.candidates[0]?.text, NO_CANDIDATES, "the block is recorded verbatim");
  assert.equal(
    stored.decisions.length,
    1,
    "the round closes with the row the verdict phase wrote: no second seat is consulted",
  );
  assert.equal(
    decider.dispatches.length,
    1,
    "the decision seat is asked for the verdict and nothing else",
  );
  assert.deepEqual(
    decider.dispatches[0]?.scope,
    {},
    "no band is offered: a chain with no candidate spends no call on a cycle count",
  );
  assert.equal(detection.plans.length, 0, "a chain with no candidate plans no round");
  assert.equal(stored.attempts.length, 1, "the chain closes there: no second round ran");
  assert.equal(stored.run?.lifecycle.status, "completed");
  assert.equal(stored.run?.history.at(-1)?.outcome, "completed");

  assert.equal(detection.inputs.length, 1, "the detection is dispatched once");
  assert.deepEqual(detection.inputs[0]?.areaScope, GOAL_AREA, "over the area the goal owns");
  assert.ok(
    (detection.inputs[0]?.prompt ?? "").includes("mode: detect"),
    "with the lane's detect envelope and nothing invented",
  );
});

test("a detection seat that produced no candidate block keeps the run at refactor with SCHEMA_UNSUPPORTED and records no block", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const detection = scriptedDetection();
  const { f, options } = await toVerdict(context, { decider, refactor: detection.seat });

  const verdict = await advance(options, { from: "verdict" });
  assert.equal(verdict.kind, "advanced", `the verdict advances the run: ${verdict.reason}`);

  detection.next({
    refuse: "SCHEMA_UNSUPPORTED",
    detail: 'the answer carries no "### Findings" section',
  });
  const refused = await advance(options, { from: "refactor" });

  assert.equal(refused.kind, "refused", "an answer that is no candidate block closes nothing");
  assert.equal(refused.code, "SCHEMA_UNSUPPORTED", "the parser's own code is what the run records");
  assert.equal(refused.phase, "refactor", "the phase stays");
  assert.match(refused.reason, /Findings/, "the refusal carries the defect the seat named");
  assert.equal(refused.view?.status, "open", "the lifecycle stays open");

  const stored = await storedRun(f);
  assert.equal(stored.candidates.length, 0, "no block is recorded for an answer that is not one");
  assert.equal(stored.run?.refusal?.phase, "refactor");
});

// --- T49 and T50: the round that follows is born from the round that closes ---

/** The store the round after `round` lives in: the chain's own arithmetic, not a path a case invents. */
function siblingStore(f: Fixture, round: number): string {
  return nextStorePath(f.store, round);
}

test("T49: the block splits, the plan and the decision seat each get their rows, and the sibling store holds a run linked to the round that closed", async (context) => {
  const decider = scriptedDecider([
    { ok: true, value: VERIFIED },
    { ok: true, value: CYCLES_TWO },
    { ok: true, value: SELECTION_RF3 },
  ]);
  const detection = scriptedDetection();
  const { f, options } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: MIXED_CANDIDATES });
  detection.nextPlan({ raw: PLANNED_TEXT, status: "planned" });

  const opened = await advance(options, { from: "refactor" });

  assert.equal(opened.kind, "completed", `the round opens and this run closes: ${opened.reason}`);
  assert.equal(opened.verdict, "verified", "the run closes with the verdict the decision seat returned");
  assert.equal(opened.code, null, "a closure never carries a code");
  assert.equal(opened.phase, "refactor", "the run closes where the round opened");
  assert.match(opened.reason, /sibling/, "the closure states the round that opened beside it");

  // P1 and P2 reach the plan seat with their blocks and the ticket's conventions.
  assert.equal(detection.plans.length, 1, "the plan seat is asked once");
  const planPrompt = detection.plans[0]?.prompt ?? "";
  assert.ok(planPrompt.startsWith("mode: plan"), "the envelope is the lane's plan mode");
  assert.ok(planPrompt.includes(RF1_ROW), "the P1 row travels byte for byte");
  assert.ok(planPrompt.includes(RF2_ROW), "the P2 row travels byte for byte");
  assert.equal(planPrompt.includes("[RF-3]"), false, "the P3 row never reaches the plan");
  assert.deepEqual(detection.plans[0]?.areaScope, GOAL_AREA, "the seat reads the area the goal owns");
  for (const [name, fact] of Object.entries(CONVENTIONS)) {
    assert.ok(
      planPrompt.includes(`${name}: "${fact.value}" (evidence: ${fact.evidence})`),
      `the plan is handed the convention ${name} with its evidence`,
    );
  }

  // P3 reaches the decision seat as an offered-id selection.
  assert.equal(decider.dispatches.length, 3, "the verdict, the count and the selection");
  assert.deepEqual(
    decider.dispatches[1]?.scope,
    { band: { floor: 1, ceiling: 4 } },
    "the count is asked inside the band of one and four",
  );
  assert.deepEqual(
    decider.dispatches[2]?.scope,
    { offeredIds: ["RF-3"] },
    "the decision seat is offered the P3 ids and nothing else",
  );
  assert.ok(
    (decider.dispatches[2]?.prompt ?? "").includes(RF3_ROW),
    "the P3 row travels to the seat that weighs it",
  );

  const stored = await storedRun(f);
  assert.equal(stored.candidates.at(-1)?.text, MIXED_CANDIDATES, "the block is on record verbatim");
  assert.equal(stored.plans.at(-1)?.text, PLANNED_TEXT, "the plan is on record verbatim");
  assert.deepEqual(
    stored.decisions.map((row) => row.document.decision),
    ["verdict", "cycles", "selection"],
    "each call left its row, with the shape it answered",
  );
  assert.equal(stored.run?.lifecycle.status, "completed", "the round that closed is on record as closed");
  assert.equal(stored.run?.history.at(-1)?.outcome, "completed");

  // The round that follows: its own store, linked to the round that closed.
  const next = await storedRunAt(siblingStore(f, 1));
  assert.equal(next.run?.round, 2, "the sibling holds round 2");
  assert.equal(next.run?.chainId, stored.run?.chainId, "of the same chain");
  assert.equal(next.run?.previousRunId, stored.run?.runId, "linked to the run that closed");
  assert.equal(next.run?.previousStore, f.store, "and to the store it closed in");
  assert.equal(next.run?.request, stored.run?.request, "the goal bytes did not change");
  assert.equal(next.run?.requestSha256, stored.run?.requestSha256, "nor did their hash");
  assert.equal(next.run?.expectedBranch, stored.run?.expectedBranch, "the branch the run started on");
  assert.equal(next.run?.baseCommit, stored.run?.baseCommit, "and the commit it started at");
  assert.equal(next.run?.lifecycle.status, "open", "the new round starts open");
  assert.equal(next.run?.execution, "idle");
  assert.equal(next.attempts.length, 0, "no attempt is fabricated for the round that is born");

  // The baseline was measured fresh, before the run that walks it exists.
  const baseline = next.run?.baseline;
  assert.notEqual(baseline, null, "the new round carries the baseline it was opened over");
  assert.deepEqual(baseline?.argv, CHECK_ARGV, "the baseline is the check the goal declares");
  assert.equal(baseline?.cwd, f.root, "measured in the workspace the run works in");
  assert.deepEqual(baseline?.outcome, { kind: "exit", code: 0 }, "and it is green");

  // The approval and the derivation are inherited, not bought again.
  assert.deepEqual(
    next.run?.approval,
    {
      approver: "pablo",
      approvedAt: AT,
      goalSha256: stored.run?.requestSha256,
      baseline,
    },
    "the approval is inherited over this round's baseline",
  );
  assert.deepEqual(
    next.tickets.map((ticket) => ticket.doc),
    [DERIVED_TICKET],
    "the derivation the goal already earned travels to the round that follows",
  );
  assert.equal(next.decisions.length, 0, "the new round has asked no seat anything yet");
});

test("the cycle count is asked once: a two-round chain records one cycles row and no later round asks again", async (context) => {
  const decider = scriptedDecider([
    { ok: true, value: VERIFIED },
    { ok: true, value: CYCLES_TWO },
    { ok: true, value: VERIFIED },
  ]);
  const detection = scriptedDetection();
  const { f, options, worker } = await toRefactor(context, {
    decider,
    refactor: detection.seat,
  });

  detection.next({ raw: ONE_CANDIDATE });
  detection.nextPlan({ raw: PLANNED_TEXT, status: "planned" });
  const first = await advance(options, { from: "refactor" });
  assert.equal(first.kind, "completed", `round 1 opens round 2: ${first.reason}`);

  // The round that follows is its own run: it walks the phases from the ticket
  // again, over the approval and the derivation it inherited.
  const second = { ...options, store: siblingStore(f, 1) };
  const ticket = await advance(second, { from: "ticket" });
  assert.equal(ticket.kind, "advanced", `round 2 walks out of ticket: ${ticket.reason}`);
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });
  const implemented = await advance(second, { from: "implementation" });
  assert.equal(implemented.kind, "advanced", `round 2 implements: ${implemented.reason}`);
  const reviewed = await advance(second, { from: "review" });
  assert.equal(reviewed.kind, "advanced", `round 2 reviews: ${reviewed.reason}`);
  const judged = await advance(second, { from: "verdict" });
  assert.equal(judged.kind, "advanced", `round 2 is judged: ${judged.reason}`);

  detection.next({ raw: ONE_CANDIDATE });
  const closing = await advance(second, { from: "refactor" });

  assert.equal(closing.kind, "completed", `round 2 closes the chain: ${closing.reason}`);
  assert.equal(closing.verdict, "verified", "the verdict the chain already holds closes it");
  assert.equal(closing.code, null, "a closure never carries a code");
  assert.equal(closing.phase, "refactor");

  const counted = decider.dispatches.filter((dispatch) => dispatch.scope.band !== undefined);
  assert.equal(counted.length, 1, "the count is asked exactly once, in round 1");
  assert.equal(decider.dispatches.length, 3, "two verdicts and the one count: nothing else is asked");

  const roundOne = await storedRun(f);
  assert.equal(
    roundOne.decisions.filter((row) => row.document.decision === "cycles").length,
    1,
    "round 1's store holds the one cycles row of the chain",
  );

  const roundTwo = await storedRunAt(siblingStore(f, 1));
  assert.equal(
    roundTwo.decisions.filter((row) => row.document.decision === "cycles").length,
    0,
    "round 2 reads the count through the chain and records no row of its own",
  );
  assert.equal(roundTwo.candidates.at(-1)?.text, ONE_CANDIDATE, "round 2 records its own block");
  assert.equal(roundTwo.run?.lifecycle.status, "completed", "round 2 closes the chain");
  assert.equal(roundTwo.plans.length, 0, "no round 3 is planned: the budget is spent");
  await assert.rejects(
    access(siblingStore(f, 2)),
    (error: unknown) => (error as { code?: string }).code === "ENOENT",
    "no round 3 is born",
  );
});

test("a cycle count of one spends the budget: no sibling round follows round 1, and the candidate block stays on record", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }, { ok: true, value: CYCLES_ONE }]);
  const detection = scriptedDetection();
  const { f, options } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: ONE_CANDIDATE });
  const closed = await advance(options, { from: "refactor" });

  assert.equal(closed.kind, "completed", `the chain closes with its verdict: ${closed.reason}`);
  assert.equal(closed.verdict, "verified");
  assert.equal(closed.code, null, "a closure never carries a code");
  assert.equal(closed.phase, "refactor", "the run closes where it stood");
  assert.equal(detection.plans.length, 0, "a spent budget plans no round");

  await assert.rejects(
    access(siblingStore(f, 1)),
    (error: unknown) => (error as { code?: string }).code === "ENOENT",
    "no sibling store is created",
  );

  const stored = await storedRun(f);
  assert.equal(stored.candidates.at(-1)?.text, ONE_CANDIDATE, "the candidate block stays on record");
  assert.equal(stored.plans.length, 0, "no plan is on record");
  assert.equal(stored.run?.lifecycle.status, "completed", "the chain closed");
  assert.deepEqual(stored.run?.lifecycle, { status: "completed", verdict: "verified" });
});

test("a blocked plan closes the chain with the verdict it already has, the text verbatim and no sibling round", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }, { ok: true, value: CYCLES_TWO }]);
  const detection = scriptedDetection();
  const { f, options } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: ONE_CANDIDATE });
  detection.nextPlan({ raw: BLOCKED_TEXT, status: "blocked" });
  const closed = await advance(options, { from: "refactor" });

  assert.equal(closed.kind, "completed", `a refusal to plan closes the chain: ${closed.reason}`);
  assert.equal(closed.verdict, "verified", "with the verdict the decision seat already returned");
  assert.equal(closed.code, null, "a refusal to plan carries no code");

  const stored = await storedRun(f);
  assert.equal(stored.plans.at(-1)?.text, BLOCKED_TEXT, "the blocked plan is on record verbatim");
  assert.equal(stored.candidates.at(-1)?.text, ONE_CANDIDATE, "beside the block that provoked it");
  assert.equal(stored.run?.lifecycle.status, "completed");
  await assert.rejects(
    access(siblingStore(f, 1)),
    (error: unknown) => (error as { code?: string }).code === "ENOENT",
    "a chain that cannot plan opens no round",
  );
});

test("T50: a red baseline before the sibling round is created is a recorded BASELINE_FAILED, and no sibling store exists", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }, { ok: true, value: CYCLES_TWO }]);
  const detection = scriptedDetection();
  const { f, options } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: ONE_CANDIDATE });
  detection.nextPlan({ raw: PLANNED_TEXT, status: "planned" });
  f.check.state = "red";

  const refused = await advance(options, { from: "refactor" });

  assert.equal(refused.kind, "refused", `a red baseline opens no round: ${refused.reason}`);
  assert.equal(refused.code, "BASELINE_FAILED", "the code is the guard's own");
  assert.equal(refused.phase, "refactor", "the phase stays where the round would open");
  assert.equal(refused.view?.refusal?.code, "BASELINE_FAILED", "the refusal is on record");
  assert.equal(refused.view?.refusal?.phase, "refactor");
  assert.equal(refused.view?.status, "open", "a baseline that did not pass opens no round either");

  await assert.rejects(
    access(siblingStore(f, 1)),
    (error: unknown) => (error as { code?: string }).code === "ENOENT",
    "no sibling store is created",
  );

  const stored = await storedRun(f);
  assert.equal(stored.candidates.at(-1)?.text, ONE_CANDIDATE, "the block stays on record");
  assert.equal(stored.plans.at(-1)?.text, PLANNED_TEXT, "the plan is on record before the round opens");
  assert.equal(stored.run?.lifecycle.status, "open", "the chain did not close on a baseline that is red");
  assert.equal(
    stored.run?.history.at(-1)?.outcome,
    "rejected",
    "the phase recorded the refusal and did not move",
  );
});

// --- Unit 21: the chain view, and how the chain ended ---

/** The reader the chain view is handed here: the run's own view, over the store it is asked about. */
function chainReader(options: PipelineOptions): (store: string) => Promise<RunView | null> {
  return (store) => showRun({ ...options, store });
}

test("a chain whose last round found nothing ends nothing, and the round carries the change the seat judged beside the seal the detection sealed", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const detection = scriptedDetection();
  const { f, options } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: NO_CANDIDATES });
  const closed = await advance(options, { from: "refactor" });
  assert.equal(closed.kind, "completed", `the quiet round closes the chain: ${closed.reason}`);

  const result = await chainView(options.store, chainReader(options));

  assert.equal(result.ok, true, "a chain that closed is not a refusal");
  if (!result.ok) return;
  const chain = result.value;
  assert.notEqual(chain, null, "the store holds a run, so it holds a chain");
  if (chain === null) return;
  assert.deepEqual(
    chain.rounds.map((round) => round.round),
    [1],
    "a detection that found nothing above the threshold opened no round after this one",
  );

  const round = chain.rounds[0];
  assert.deepEqual(
    round?.ending,
    { kind: "nothing" },
    "the chain ended because the last round had nothing to do, and the view says so",
  );
  assert.equal(
    round?.judgedArtifactSha256,
    await patchSeal(f.root, f.baseCommit),
    "the artifact the decision seat judged is the change the guards measured",
  );
  assert.equal(
    round?.sealedArtifactSha256,
    await areaSeal(f.root, GOAL_AREA),
    "the artifact the round closed with is the seal the detection froze over the area the goal owns",
  );
  assert.notEqual(
    round?.judgedArtifactSha256,
    round?.sealedArtifactSha256,
    "the change the seat judged and the area the detection sealed are two artifacts, never one",
  );
});

test("T52: a two-round chain lists both rounds in order with their artifacts, the round a round followed ended followed, and the last round whose candidates outlive no budget ends spent with their ids", async (context) => {
  const decider = scriptedDecider([
    { ok: true, value: VERIFIED },
    { ok: true, value: CYCLES_TWO },
    { ok: true, value: VERIFIED },
  ]);
  const detection = scriptedDetection();
  const { f, options, worker } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: ONE_CANDIDATE });
  detection.nextPlan({ raw: PLANNED_TEXT, status: "planned" });
  const first = await advance(options, { from: "refactor" });
  assert.equal(first.kind, "completed", `round 1 opens round 2: ${first.reason}`);

  const second = { ...options, store: siblingStore(f, 1) };
  const ticket = await advance(second, { from: "ticket" });
  assert.equal(ticket.kind, "advanced", `round 2 walks out of ticket: ${ticket.reason}`);
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });
  const implemented = await advance(second, { from: "implementation" });
  assert.equal(implemented.kind, "advanced", `round 2 implements: ${implemented.reason}`);
  const reviewed = await advance(second, { from: "review" });
  assert.equal(reviewed.kind, "advanced", `round 2 reviews: ${reviewed.reason}`);
  const judged = await advance(second, { from: "verdict" });
  assert.equal(judged.kind, "advanced", `round 2 is judged: ${judged.reason}`);
  detection.next({ raw: ONE_CANDIDATE });
  const closing = await advance(second, { from: "refactor" });
  assert.equal(closing.kind, "completed", `round 2 closes the chain: ${closing.reason}`);

  const result = await chainView(second.store, chainReader(second));

  assert.equal(result.ok, true, "a chain that closed is not a refusal");
  if (!result.ok) return;
  const chain = result.value;
  assert.notEqual(chain, null, "the second store holds a run, so it holds a chain");
  if (chain === null) return;
  assert.deepEqual(
    chain.rounds.map((round) => round.round),
    [1, 2],
    "the view lists both rounds of the chain, round 1 first",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.runId),
    ["run-1", "run-1-round-2"],
    "each round carries the run its own document names",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.store),
    [f.store, second.store],
    "and the store the walk reached for it",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.view.status),
    ["completed", "completed"],
    "every round carries the view of its own run",
  );

  const [opened, last] = chain.rounds;
  assert.deepEqual(
    opened?.ending,
    { kind: "followed" },
    "a round before the last ended because a round followed it",
  );
  assert.deepEqual(
    last?.ending,
    { kind: "spent", candidates: ["RF-1"] },
    "the last round found a candidate the chain's count of two left no round for, so the view names the budget and the ids",
  );

  const change = await patchSeal(f.root, f.baseCommit);
  const seal = await areaSeal(f.root, GOAL_AREA);
  assert.deepEqual(
    chain.rounds.map((round) => round.judgedArtifactSha256),
    [change, change],
    "each round carries the change its own decision seat judged",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.sealedArtifactSha256),
    [seal, seal],
    "and the seal its own detection closed it with",
  );
});

test("a chain whose plan seat refused the round ends refused with the ids it found, because no round followed the refusal", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }, { ok: true, value: CYCLES_TWO }]);
  const detection = scriptedDetection();
  const { f, options } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: ONE_CANDIDATE });
  detection.nextPlan({ raw: BLOCKED_TEXT, status: "blocked" });
  const closed = await advance(options, { from: "refactor" });
  assert.equal(closed.kind, "completed", `a refusal to plan closes the chain: ${closed.reason}`);

  const result = await chainView(options.store, chainReader(options));

  assert.equal(result.ok, true, "a chain that closed is not a refusal");
  if (!result.ok) return;
  const chain = result.value;
  assert.notEqual(chain, null, "the store holds a run, so it holds a chain");
  if (chain === null) return;
  assert.deepEqual(
    chain.rounds.map((round) => round.ending),
    [{ kind: "refused", candidates: ["RF-1"] }],
    "the round found a candidate and the plan seat refused it with budget left: the view says refused, with the ids, and never spent",
  );
});

test("a last round that found candidates with budget left and no blocked plan is refused as a store that contradicts itself, and is never shown as an ending", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }, { ok: true, value: CYCLES_ONE }]);
  const detection = scriptedDetection();
  const { f, options } = await toRefactor(context, { decider, refactor: detection.seat });

  detection.next({ raw: ONE_CANDIDATE });
  const closed = await advance(options, { from: "refactor" });
  assert.equal(closed.kind, "completed", `the spent budget closes the chain: ${closed.reason}`);

  const written = await chainView(options.store, chainReader(options));
  assert.deepEqual(
    written.ok ? written.value?.rounds[0]?.ending : null,
    { kind: "spent", candidates: ["RF-1"] },
    "the record as the round wrote it spends the budget, so the view says spent",
  );

  // The store's own API records a second count: the round now holds candidates, a
  // budget with rounds left in it, and no plan the seat blocked.
  const runtime = await openRuntime(options.store);
  try {
    await runtime.recordDecision({
      engine: "chat",
      scope: { band: { floor: 1, ceiling: 4 } },
      document: { decision: "cycles", count: 4, summary: "four rounds would hold the work" },
    });
  } finally {
    await runtime.close();
  }

  const contradicted = await chainView(options.store, chainReader(options));

  assert.equal(contradicted.ok, false, "a record that contradicts itself is refused, never reported as an ending");
  if (contradicted.ok) return;
  assert.deepEqual(
    contradicted.error.map((entry) => entry.code),
    ["STORE_INCONSISTENT"],
    "the refusal names the one invariant the record broke",
  );
  assert.match(
    contradicted.error[0]?.detail ?? "",
    /found RF-1/,
    "and it names the candidates the round of the chain found",
  );
});

// --- T18b: the refactor step fails closed on the boundaries it already has ---

test("T18b-3: a refactor step with no detection seat is blocked with MODEL_UNAVAILABLE naming ATELIER_REFACTOR and writes nothing", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const { f, options } = await toVerdict(context, { decider });
  const verdict = await advance(options, { from: "verdict" });
  assert.equal(verdict.kind, "advanced", `the verdict advances the run: ${verdict.reason}`);
  const before = await storedRun(f);

  const { refactor: omitted, ...withoutDetection } = options;
  assert.notEqual(omitted, undefined, "the standard run staffs the detection seat, so removing it is the case");
  const blocked = await advance(withoutDetection, { from: "refactor" });

  assert.equal(blocked.kind, "blocked", `a round nobody can staff opens nothing: ${blocked.reason}`);
  assert.equal(blocked.code, "MODEL_UNAVAILABLE");
  assert.match(blocked.reason, /ATELIER_REFACTOR/, "the block names the seat it does not hold");
  assert.equal(blocked.phase, "refactor", "the phase stays where the round opens");

  const after = await storedRun(f);
  assert.equal(after.run?.revision, before.run?.revision, "a block writes nothing to the store");
  assert.deepEqual(after.run?.history, before.run?.history, "no transition is recorded");
  assert.equal(after.run?.refusal, null, "no refusal is recorded for a step that could not run");
  assert.equal(after.candidates.length, 0, "no candidates block is recorded");
  assert.equal(after.run?.lifecycle.status, "open", "the lifecycle stays open");
});

test("T18b-4: a detection whose git cannot list the area is refused with WORKSPACE_MISMATCH, and records no candidates block", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const detection = scriptedDetection();
  const { f, options } = await toVerdict(
    context,
    { decider, refactor: detection.seat },
    { request: goalText({ areaScope: [...GOAL_AREA, ":(bad)"] }) },
  );

  const verdict = await advance(options, { from: "verdict" });
  assert.equal(verdict.kind, "advanced", `the verdict advances the run: ${verdict.reason}`);
  assert.equal(verdict.phase, "refactor");

  const refused = await advance(options, { from: "refactor" });

  assert.equal(refused.kind, "refused", `a list git cannot produce closes nothing: ${refused.reason}`);
  assert.equal(refused.code, "WORKSPACE_MISMATCH", "the code is the one the dispatch reports");
  assert.equal(refused.phase, "refactor", "the phase stays where the round opens");
  assert.equal(refused.view?.refusal?.code, "WORKSPACE_MISMATCH", "the refusal is on record");
  assert.equal(refused.view?.refusal?.phase, "refactor");
  assert.equal(refused.view?.status, "open", "the lifecycle stays open");

  const stored = await storedRun(f);
  assert.equal(stored.candidates.length, 0, "no candidates block is recorded");
  assert.equal(stored.run?.history.at(-1)?.outcome, "rejected", "the phase recorded a refusal and did not move");
  assert.equal(detection.inputs.length, 0, "no envelope was rendered, so no seat is consulted");
});

test("an escalation with no appeal seat is blocked with MODEL_UNAVAILABLE naming the appeal seat", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: ESCALATE }]);
  const { options } = await toVerdict(context, { decider });

  const result = await advance(options, { from: "verdict" });

  assert.equal(result.kind, "blocked", "an appeal nobody staffed closes nothing");
  assert.equal(result.code, "MODEL_UNAVAILABLE");
  assert.match(result.reason, /ATELIER_DECIDER_STRONG/, "the block names the appeal seat");
});

// --- Behaviour 6: the retry counter is the runtime's, and the harness gets it ---

test("the retry limit the harness is configured with is the one the run counts, and an exhausted attempt does not advance", async (context) => {
  const f = await fixture(context);
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  const environment = {
    [WORKER_PROVIDER_VARIABLE]: faux.provider.id,
    [WORKER_MODEL_VARIABLE]: faux.getModel().id,
  };
  faux.appendResponses([
    () => fauxAssistantMessage([fauxToolCall("write", { path: "src/greeting.ts", content: NEW_GREETING })], { stopReason: "toolUse" }),
  ]);
  faux.appendResponses([() => fauxAssistantMessage([fauxText("added greet in the real harness")])]);
  const handed: number[] = [];
  const worker: WorkerFactory = (restartLimit) => {
    handed.push(restartLimit);
    return createHarnessDriver({
      environment,
      models,
      workspace: f.root,
      store: f.store,
      restartLimit,
    });
  };
  const options = pipelineOptions(f, { worker, models, environment });
  await toImplementation(f, options);

  const advanced = await advance(options, { from: "implementation" });
  assert.equal(advanced.kind, "advanced", `the real attempt advances: ${advanced.reason}`);
  assert.deepEqual(handed, [RESTART_LIMIT], "the worker driver is built with the run's limit");

  const store = await openAttemptStore(f.store);
  try {
    const conversations = await store.storage.scanConversations({}, 10, undefined, BACKGROUND_CONTEXT);
    const stored = conversations.items.at(-1);
    assert.notEqual(stored, undefined, "the store holds the attempt's conversation");
    if (stored === undefined) return;
    const harness = await Harness.open(
      store.storage,
      { models, registry: createRegistry() },
      BACKGROUND_CONTEXT,
    );
    try {
      const recorded = await harness.snapshot(ATTEMPT_RESTART_LIMIT, stored.id, BACKGROUND_CONTEXT);
      assert.equal(
        recorded?.restartLimit,
        RESTART_LIMIT,
        "the limit recorded in the run is the one the harness was configured with",
      );
    } finally {
      await harness.close(BACKGROUND_CONTEXT);
    }
  } finally {
    await store.close();
  }

  // A second run dies mid-attempt: an attempt was admitted and no answer arrived.
  const interrupted = await fixture(context);
  const interruptedOptions = pipelineOptions(interrupted, {
    worker: driverOf(scriptedWorker(interrupted)),
  });
  await initRun(interruptedOptions, initInput(interrupted));
  const runtime = await openRuntime(interrupted.store, { restartLimit: RESTART_LIMIT });
  await runtime.admit({
    runId: "run-1",
    request: goalText(),
    expectedBranch: "main",
    baseCommit: interrupted.baseCommit,
    attempt: 1,
    role: "implementer",
    readablePaths: ["src/greeting.ts", "src/index.ts"],
    writablePaths: ["src/greeting.ts"],
    conversation: "conversation-interrupted",
    at: AT,
  });
  await runtime.close();

  for (let restart = 1; restart < RESTART_LIMIT; restart += 1) {
    const resumed = await resumeRun(interruptedOptions);
    assert.equal(
      resumed.kind,
      "resumed",
      `interruption ${restart} of ${RESTART_LIMIT} still continues the attempt: ${resumed.reason}`,
    );
    assert.equal(resumed.phase, "ticket", "a resumed attempt moves no phase");
  }

  const exhausted = await resumeRun(interruptedOptions);
  assert.equal(exhausted.kind, "blocked", "the attempt ends at the limit the run was opened with");
  assert.equal(exhausted.code, "RESTART_LIMIT_REACHED");
  assert.equal(exhausted.phase, "ticket", "an exhausted attempt advances nothing");
  assert.equal(exhausted.view?.status, "open", "the lifecycle stays open");
});

// --- Behaviour 7: the conversation reference is per attempt ---

test("each attempt records its own conversation and the run keeps the previous one", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await toImplementation(f, options);

  f.check.state = "red";
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "first attempt" });
  await advance(options, { from: "implementation" });

  f.check.state = "green";
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "second attempt" });
  const accepted = await advance(options, { from: "implementation" });

  assert.equal(accepted.kind, "advanced");
  const attempts = accepted.view?.attempts ?? [];
  const implementer = attempts.filter((attempt) => attempt.role === "implementer");
  assert.deepEqual(
    implementer.map((attempt) => attempt.conversation),
    ["conversation-1", "conversation-2"],
    "every attempt keeps the conversation it ran in",
  );
  assert.equal(
    accepted.view?.conversation,
    "conversation-2",
    "the run exposes the current attempt's reference",
  );
  assert.equal(
    implementer[0]?.answer,
    "first attempt",
    "the previous attempt's answer is not erased by the next one",
  );
});

// --- Behaviour 8: the store is the whole record, and show reads it alone ---

test("show exposes the approval and the last refusal from the store alone, and nothing is written beside it", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await initRun(options, initInput(f));
  await approveGoal(options, { approver: "pablo" });
  await advance(options, { from: "ticket" });
  f.check.state = "red";
  worker.next({ write: { path: "src/greeting.ts", content: NEW_GREETING }, answer: "added greet" });
  const refused = await advance(options, { from: "implementation" });
  assert.equal(refused.kind, "refused", `the red attempt is refused: ${refused.reason}`);

  // The run as show reads it: the read-only projection, and the store alone.
  const shown = await showRun(options);
  assert.equal(shown?.approval?.approver, "pablo", "show names the approver the store holds");
  assert.equal(shown?.refusal?.code, "CHECK_FAILED", "show names the last refusal the store holds");
  assert.equal(shown?.refusal?.phase, "implementation", "show names the phase it occurred in");
  const stored = await storedRun(f);
  assert.equal(stored.run?.approval?.approver, "pablo", "the approval is in the run document");
  assert.equal(stored.run?.refusal?.code, "CHECK_FAILED", "the refusal is in the run document");

  // No second record sits beside the store: the record is the store.
  await assert.rejects(
    access(join(dirname(f.store), "journal.json")),
    /ENOENT/,
    "no journal file is written beside the store",
  );
  await assert.rejects(
    access(`${f.store}.journal`),
    /ENOENT/,
    "no journal file is written beside the store",
  );
});

// --- Behaviour 9: the options name no journal, because the store is the record ---

test("the pipeline options name no journal: no option of a step accepts a path beside the store", async (context) => {
  const f = await fixture(context);
  const options: PipelineOptions = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });

  assert.equal(
    Object.hasOwn(options, "journal"),
    false,
    "a step is opened with no journal, because no caller passes one",
  );
  // @ts-expect-error the option is gone: the pipeline reads nothing beside the store
  const dead: PipelineOptions["journal"] = undefined;
  assert.equal(dead, undefined, "the options hold no field a step would have to ignore");
});

// --- Behaviour 11: the view presents the transition record the store holds ---

test("the view carries the transitions the run document holds, in order, with the outcome, revision and instant it records", async (context) => {
  const f = await fixture(context);
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });

  const started = await initRun(options, initInput(f));
  assert.equal(started.kind, "initialised", `init refused the run: ${started.reason}`);
  assert.deepEqual(
    started.view?.history,
    [{ revision: 1, at: AT, outcome: "admitted" }],
    "a newly created run shows the one transition that created it",
  );

  await approveGoal(options, { approver: "pablo" });
  const advanced = await advance(options, { from: "ticket" });
  assert.equal(advanced.kind, "advanced", `advance out of ticket: ${advanced.reason}`);

  const shown = await showRun(options);
  assert.deepEqual(
    shown?.history,
    [
      { revision: 1, at: AT, outcome: "admitted" },
      { revision: 2, at: AT, outcome: "advanced" },
    ],
    "a run driven through two transitions shows both, in the order it recorded them",
  );
  const stored = await storedRun(f);
  assert.deepEqual(
    shown?.history,
    stored.run?.history,
    "the view carries the transitions the run document holds, and no others",
  );
});

// --- Behaviour 12: the view presents the receipts the store holds ---

test("the view carries the store's request receipts in commit order, each with the request id it answered and the revision it produced", async (context) => {
  const f = await fixture(context);
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });
  await initRun(options, initInput(f));
  await approveGoal(options, { approver: "pablo" });
  // The second approval is refused, and the refusal is one committed transition
  // under its own request id: the store answers two requests, so it holds two rows.
  const second = await approveGoal(options, { approver: "pablo" });
  assert.equal(second.kind, "refused", `the second approval is refused: ${second.reason}`);
  const advanced = await advance(options, { from: "ticket" });
  assert.equal(advanced.kind, "advanced", `advance out of ticket: ${advanced.reason}`);

  const shown = await showRun(options);
  const receipts = shown?.receipts ?? [];
  assert.deepEqual(
    receipts,
    [
      { requestId: "approve-goal@1", revision: 2, artifactSha256: goalSeal() },
      { requestId: "advance@2", revision: 3, artifactSha256: goalSeal() },
    ],
    "every receipt the store holds appears once, in commit order, with the request id, the revision it produced and the artifact it was recorded against",
  );
  const recorded = (shown?.history ?? []).map((entry) => entry.revision);
  assert.deepEqual(
    receipts.filter((receipt) => !recorded.includes(receipt.revision)),
    [],
    "each receipt names a transition the run document holds, so no revision is invented",
  );
});

// --- Behaviour 13: the record survives a reopen, read by another process ---

test("a reader that closes and reopens the store sees the same transitions and receipts, in the same order", async (context) => {
  const f = await fixture(context);
  const options = pipelineOptions(f, { worker: driverOf(scriptedWorker(f)) });
  await toImplementation(f, options);
  // A stale request for the phase the run has left is refused and committed, so the
  // store holds two receipts and three transitions before anything is read back.
  const stale = await advance(options, { from: "ticket" });
  assert.equal(stale.kind, "refused", `the stale request is refused: ${stale.reason}`);

  // The first read closes its projection, and so does the read in between: each one
  // is a reader that finds the record in the store and nowhere else.
  const first = await showRun(options);
  const reopened = await storedRun(f);
  const second = await showRun(options);

  assert.deepEqual(
    reopened.run?.history,
    [
      { revision: 1, at: AT, outcome: "admitted" },
      { revision: 2, at: AT, outcome: "advanced" },
      { revision: 3, at: AT, outcome: "rejected" },
    ],
    "a reopened projection holds the transitions the run recorded, in order",
  );
  assert.deepEqual(second?.history, first?.history, "a second reader sees the same transitions");
  assert.deepEqual(
    first?.history.map((entry) => entry.outcome),
    ["admitted", "advanced", "rejected"],
    "the transitions keep the order the run recorded them in",
  );
  assert.deepEqual(
    first?.receipts,
    [
      { requestId: "advance@1", revision: 2, artifactSha256: goalSeal() },
      { requestId: "advance@2", revision: 3, artifactSha256: goalSeal() },
    ],
    "a reopened run holds the receipts the store answered, with their request ids, revisions and artifacts",
  );
  assert.deepEqual(second?.receipts, first?.receipts, "a second reader sees the same receipts");
});

// --- Behaviour 21a: every receipt keeps the artifact it was recorded against ---

/**
 * The hash of the goal the run was approved for, computed here from the document the
 * test wrote: the artifact an unmeasured transition is recorded against.
 */
function goalSeal(): string {
  return createHash("sha256").update(goalText(), "utf8").digest("hex");
}

/**
 * The hash of the change the guards measure: the tracked diff against the base commit,
 * rendered here by git instead of read back from the store.
 */
async function patchSeal(root: string, baseRef: string): Promise<string> {
  const printed = await git(root, ["diff", "--no-color", "--no-ext-diff", baseRef]);
  return createHash("sha256").update(printed.stdout, "utf8").digest("hex");
}

test("T21a-1: a committed transition's receipt carries the artifact its request named, and a fresh reader reads it back beside the request id and the revision", async (context) => {
  const f = await fixture(context);
  const worker = scriptedWorker(f);
  const options = pipelineOptions(f, { worker: driverOf(worker) });
  await initRun(options, initInput(f));
  await approveGoal(options, { approver: "pablo" });
  const advanced = await advance(options, { from: "ticket" });
  assert.equal(advanced.kind, "advanced", `advance out of ticket: ${advanced.reason}`);

  const shown = await showRun(options);

  assert.deepEqual(
    shown?.receipts,
    [{ requestId: "advance@1", revision: 2, artifactSha256: goalSeal() }],
    "every receipt names the artifact its transition was recorded against, beside the request id and the revision it produced",
  );
});

test("T21a-2: the advance out of verdict is recorded against the diff the decision seat judged", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const { f, options } = await toVerdict(context, { decider });

  const verdict = await advance(options, { from: "verdict" });
  assert.equal(verdict.kind, "advanced", `the verdict advances the run: ${verdict.reason}`);

  const shown = await showRun(options);
  const last = shown?.receipts.at(-1);

  assert.equal(
    last?.revision,
    shown?.revision,
    "the last receipt answers the transition the verdict step committed, at the revision the run holds",
  );
  assert.equal(
    last?.artifactSha256,
    await patchSeal(f.root, f.baseCommit),
    "the receipt names the change the seat judged, and not the goal the run was approved for",
  );
  assert.notEqual(last?.artifactSha256, goalSeal(), "an advance that judged a diff is not recorded against the goal");
});

test("T21a-3: a refusal carries the artifact it measured on its own receipt, and writes no judgement of its own", async (context) => {
  const decider = scriptedDecider([{ ok: true, value: VERIFIED }]);
  const { f, options } = await toVerdict(context, { decider });
  f.check.state = "red";

  const result = await advance(options, { from: "verdict" });
  assert.equal(result.kind, "refused", `a failed recheck completes nothing: ${result.reason}`);
  assert.equal(result.code, "OBJECTIVE_RECHECK_FAILED");

  const shown = await showRun(options);
  const last = shown?.receipts.at(-1);

  assert.equal(
    last?.revision,
    shown?.revision,
    "the refusal's receipt answers the transition it committed, at the revision the run holds",
  );
  assert.equal(
    last?.artifactSha256,
    await patchSeal(f.root, f.baseCommit),
    "the receipt names the change the refusal was recorded against",
  );
  assert.equal(
    shown?.judgement,
    null,
    "a refusal writes no judgement: only what closes a run writes one",
  );
});

test("T21a-4: a refusal at verdict and the retry that closes the round both keep the artifact they were recorded against", async (context) => {
  const decider = scriptedDecider([MALFORMED, { ok: true, value: VERIFIED }]);
  const detection = scriptedDetection();
  const { f, options } = await toVerdict(context, { decider, refactor: detection.seat });

  const refused = await advance(options, { from: "verdict" });
  assert.equal(refused.kind, "refused", `the malformed document closes nothing: ${refused.reason}`);
  assert.equal(refused.code, "DECISION_INVALID");

  const retried = await advance(options, { from: "verdict" });
  assert.equal(retried.kind, "advanced", `the retry advances the run: ${retried.reason}`);

  detection.next({ raw: NO_CANDIDATES });
  const closed = await advance(options, { from: "refactor" });
  assert.equal(closed.kind, "completed", `the round closes: ${closed.reason}`);

  const shown = await showRun(options);
  const receipts = shown?.receipts ?? [];
  const change = await patchSeal(f.root, f.baseCommit);
  const seal = await areaSeal(f.root, GOAL_AREA);
  const refusalReceipt = receipts.find((receipt) => receipt.revision === refused.view?.revision);
  const retryReceipt = receipts.find((receipt) => receipt.revision === retried.view?.revision);

  assert.equal(
    refusalReceipt?.artifactSha256,
    change,
    "the refusal's receipt keeps the change it was recorded against, after two transitions moved the run past it",
  );
  assert.equal(
    retryReceipt?.artifactSha256,
    change,
    "the retry's receipt names the change the decision seat judged",
  );
  assert.equal(
    shown?.judgement?.kind,
    "verdict",
    "the round closed on a judgement, and no refusal replaced it",
  );
  assert.equal(
    shown?.judgement?.artifactSha256,
    seal,
    "the closing judgement names the artifact of the closure, not the artifact of the refusal",
  );
  assert.notEqual(
    shown?.judgement?.artifactSha256,
    refusalReceipt?.artifactSha256,
    "the two artifacts are kept apart: the receipt of the refusal and the judgement of the closure",
  );
});

// --- The pipeline imports from the machine only what it calls ---
//
// An entry point imported and never called names a decision nothing takes: the
// reader believes a rule runs where none does. This guard is on the source because
// the import list, not a run, is what would go stale.

/** The names a source file imports from the machine, in either import form. */
function machineImports(text: string): string[] {
  const names: string[] = [];
  for (const match of text.matchAll(/^import (?:type )?\{([^}]*)\} from "\.\/machine\.ts";/gm)) {
    for (const part of (match[1] ?? "").split(",")) {
      const name = part.trim();
      if (name !== "") names.push(name);
    }
  }
  return names;
}

test("the pipeline imports from the machine only what it calls", async () => {
  const text = await readFile(new URL("../src/pipeline.ts", import.meta.url), "utf8");
  const unused = machineImports(text).filter(
    (name) => (text.match(new RegExp(`\\b${name}\\b`, "g")) ?? []).length < 2,
  );

  assert.deepEqual(
    unused,
    [],
    "every name the pipeline imports from the machine must be called, or the import lies about what runs",
  );
});
