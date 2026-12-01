/**
 * The judge, observed without a provider and without the network.
 *
 * The model client is a recording double and nothing else is replaced: the
 * judge's driver records the conversation it was asked to open, the change it
 * was opened with, and every question asked in it. So "no model was consulted"
 * and "the model was handed this evidence and no message from the worker" are
 * read from the client's own record instead of from the judge's word.
 */

import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import { createRegistry } from "@earendil-works/pi-durable";
import type { AgentChange, ToolExecutionApi, ToolRegistration } from "@earendil-works/pi-durable";
import { NodeExecutionEnv } from "@earendil-works/pi-durable/env/node";
import { createBashTool, createWriteTool } from "@earendil-works/pi-durable/tools";

import { sha256Hex } from "../src/bytes.ts";
import type { ExecutionContext } from "../src/agents.ts";
import {
  JUDGE_TOOL_NAMES,
  VERDICT_TOOL,
  JudgeRefused,
  createJudge,
  installJudgeSurface,
  verdictInput,
} from "../src/judge.ts";
import type { Judge, JudgeDriver, JudgeEvidence, JudgeSetup } from "../src/judge.ts";
import { decideTransition } from "../src/machine.ts";
import type { TransitionInput } from "../src/machine.ts";
import type { CheckReceipt, DiffEvidence } from "../src/guards.ts";
import type { FinalVerdict, JudgeOutput, Result, Ticket } from "../src/schema.ts";

// --- The model client, as a recording double ---

/** The conversation a driver opened, and every question asked in it. */
interface RecordingConsultation {
  readonly id: string;
  readonly asks: string[];
}

/** What the judge asked for, kept in the client's own record. */
interface RecordingJudge extends JudgeDriver {
  readonly opened: {
    readonly agent: AgentChange;
    readonly conversation: RecordingConsultation;
  }[];
}

function recordingJudge(answer = "JUDGE-ANSWER"): RecordingJudge {
  const opened: {
    agent: AgentChange;
    conversation: RecordingConsultation;
  }[] = [];
  return {
    opened,
    async open(agent: AgentChange) {
      const conversation: RecordingConsultation = {
        id: `consultation-${opened.length + 1}`,
        asks: [],
      };
      opened.push({ agent, conversation });
      return {
        id: conversation.id,
        async ask(input: string): Promise<string> {
          conversation.asks.push(input);
          return answer;
        },
      };
    },
  };
}

// --- The evidence one judge is handed, and the worker artefacts it never sees ---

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
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 120000 },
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

const SETUP: JudgeSetup = {
  model: { provider: "judge-provider", modelId: "judge-model" },
  workspace: "/workspace",
};

/** What the worker said, which is a transcript and never evidence. */
const WORKER_ANSWER = "WORKER-ANSWER: I added greet to src/greeting.ts";
const WORKER_MESSAGE = "## Attempt 1 (implementer)";

function expectJudge(result: Result<Judge>): Judge {
  assert.equal(result.ok, true, "a judge is constructed over a passed recheck");
  if (!result.ok) throw new assert.AssertionError({ message: "unreachable" });
  return result.value;
}

function passingJudge(driver: JudgeDriver): Judge {
  return expectJudge(
    createJudge({ recheck: "passed", evidence: EVIDENCE, setup: SETUP, driver }),
  );
}

function expectInvalid(result: Result<JudgeOutput>, why: string): void {
  assert.equal(result.ok, false, why);
  if (result.ok) return;
  assert.equal(result.error[0]?.code, "JUDGE_OUTPUT_INVALID", why);
}

/** The one action of the judge's surface, as the model reaches it. */
function verdictAction(judge: Judge): ToolRegistration {
  const tool = judge.tools.find((candidate) => candidate.name === VERDICT_TOOL);
  assert.ok(tool !== undefined, "the judge's surface carries the one action");
  return tool;
}

const PARTIAL = {
  schemaVersion: 1,
  verdict: "partial",
  summary: "the change works and one risk stands",
  findings: [
    {
      area: "risk",
      path: "src/greeting.ts",
      message: "no check runs the greeting for a missing name",
    },
  ],
};

// --- Behaviour 1: the judge never runs against a failed objective check ---

test("a judge is never constructed against a recheck that did not pass", () => {
  const driver = recordingJudge();
  const refused = createJudge({
    recheck: "failed",
    evidence: EVIDENCE,
    setup: SETUP,
    driver,
  });
  assert.equal(refused.ok, false, "the judge is refused before it exists");
  if (refused.ok) return;
  assert.equal(
    refused.error[0]?.code,
    "OBJECTIVE_RECHECK_FAILED",
    "the refusal names the objective check that did not pass",
  );
  assert.deepEqual(
    driver.opened,
    [],
    "no conversation is opened, so no model is consulted against a failed check",
  );
});

// --- Behaviour 2: the judge's input is the evidence, never a conversation ---

test("the judge is handed the ticket, the final diff and the receipts, and no worker message", async () => {
  const driver = recordingJudge();
  const judge = passingJudge(driver);
  assert.equal(driver.opened.length, 0, "constructing the judge consults no model");
  const report = await judge.consult();
  assert.equal(driver.opened.length, 1, "the judge consults the model once");
  const request = driver.opened[0]?.conversation.asks[0] ?? "";
  assert.ok(request.includes(TICKET.objective), "the model receives the ticket");
  assert.ok(request.includes(PATCH), "the model receives the final diff, verbatim");
  assert.ok(
    request.includes(RECEIPT.stdout),
    "the model receives the receipts the checks produced",
  );
  assert.equal(
    request.includes(WORKER_ANSWER),
    false,
    "the worker's answer is a transcript, not evidence",
  );
  assert.equal(
    request.includes(WORKER_MESSAGE),
    false,
    "the worker's own prompt is never handed to the judge",
  );
  assert.equal(report.answer, "JUDGE-ANSWER", "the answer comes back verbatim");
  assert.equal(judge.verdict(), null, "consulting the model records no verdict");
});

// --- Behaviour 3: the surface is reading plus exactly one action ---

test("the judge's surface is reading and exactly one action, and nothing else", () => {
  const judge = passingJudge(recordingJudge());
  const registry = createRegistry();
  const installed = installJudgeSurface(registry, judge.tools);
  assert.equal(installed.ok, true, "the judge's own surface is inside the closed set");
  assert.deepEqual([...JUDGE_TOOL_NAMES], ["read", "emit_verdict"], "the closed set");
  assert.deepEqual(
    registry.snapshot().tools().map((entry) => entry.tool.name),
    ["read", VERDICT_TOOL],
    "the registered names are reading plus the one action",
  );

  const writing = createRegistry();
  const refusedWrite = installJudgeSurface(writing, [...judge.tools, createWriteTool()]);
  assert.equal(refusedWrite.ok, false, "a file write is not part of the judge's surface");
  if (!refusedWrite.ok) {
    assert.equal(refusedWrite.error[0]?.code, "TOOL_REFUSED");
    assert.match(refusedWrite.error[0]?.detail ?? "", /write/);
  }
  assert.deepEqual(writing.snapshot().tools(), [], "a refused surface installs nothing");

  const shelling = createRegistry();
  const refusedShell = installJudgeSurface(shelling, [createBashTool()]);
  assert.equal(refusedShell.ok, false, "the shell is not part of the judge's surface");
  assert.deepEqual(shelling.snapshot().tools(), []);
});

test("the action's schema is closed and accepts the three verdicts and no other value", () => {
  const judge = passingJudge(recordingJudge());
  const tool = verdictAction(judge);
  const schema = tool.parameters as {
    additionalProperties?: unknown;
    properties?: { verdict?: { enum?: unknown } };
  };
  assert.equal(
    schema.additionalProperties,
    false,
    "the action's schema declares no field it does not read back",
  );
  assert.deepEqual(
    schema.properties?.verdict?.enum,
    ["verified", "partial", "failed"],
    "the action's schema accepts the closed vocabulary of verdicts",
  );
});

test("an action naming an unknown verdict or carrying an unknown field is refused", async () => {
  const judge = passingJudge(recordingJudge());
  const tool = verdictAction(judge);
  const api = {} as unknown as ToolExecutionApi;
  await assert.rejects(
    () => tool.execute({ ...PARTIAL, verdict: "approved" }, api, BACKGROUND_CONTEXT),
    (error: unknown) =>
      error instanceof JudgeRefused && error.code === "JUDGE_OUTPUT_INVALID",
    "a verdict outside the closed vocabulary is refused as invalid output",
  );
  await assert.rejects(
    () => tool.execute({ ...PARTIAL, confidence: 0.9 }, api, BACKGROUND_CONTEXT),
    (error: unknown) =>
      error instanceof JudgeRefused && error.code === "JUDGE_OUTPUT_INVALID",
    "a field the document does not declare is refused as invalid output",
  );
  assert.equal(judge.verdict(), null, "a refused action records no verdict");
});

// --- Behaviour 4: a finding must point inside the diff ---

test("a finding whose path the diff never touched is refused", () => {
  const judge = passingJudge(recordingJudge());
  expectInvalid(
    judge.emit({
      schemaVersion: 1,
      verdict: "partial",
      summary: "the change works",
      findings: [
        {
          area: "scope",
          path: "src/untouched.ts",
          message: "the diff does not touch this file",
        },
      ],
    }),
    "a finding must point inside the files the diff touched",
  );
});

test("a verified verdict carrying a finding is refused", () => {
  const judge = passingJudge(recordingJudge());
  expectInvalid(
    judge.emit({
      schemaVersion: 1,
      verdict: "verified",
      summary: "everything holds",
      findings: PARTIAL.findings,
    }),
    "a verified verdict closes the work with no finding open",
  );
});

test("a partial verdict carrying no finding is refused", () => {
  const judge = passingJudge(recordingJudge());
  expectInvalid(
    judge.emit({
      schemaVersion: 1,
      verdict: "partial",
      summary: "something is open",
      findings: [],
    }),
    "a partial verdict names at least one finding or it is not partial",
  );
});

test("a failed verdict carrying no finding is refused", () => {
  const judge = passingJudge(recordingJudge());
  expectInvalid(
    judge.emit({
      schemaVersion: 1,
      verdict: "failed",
      summary: "the objective does not hold",
      findings: [],
    }),
    "a failed verdict names at least one finding or it is not failed",
  );
});

// --- Behaviour 5: the action writes nothing; the host decides ---

test("an invalid action records no verdict and leaves the caller in the verdict state", async () => {
  const driver = recordingJudge();
  const judge = passingJudge(driver);
  const tool = verdictAction(judge);
  const api = {} as unknown as ToolExecutionApi;
  await assert.rejects(
    () =>
      tool.execute(
        { schemaVersion: 1, verdict: "partial", summary: "", findings: [] },
        api,
        BACKGROUND_CONTEXT,
      ),
    (error: unknown) =>
      error instanceof JudgeRefused && error.code === "JUDGE_OUTPUT_INVALID",
    "invalid output is refused with JUDGE_OUTPUT_INVALID",
  );
  assert.equal(judge.verdict(), null, "no verdict is recorded, so the caller stays at verdict");
  assert.deepEqual(driver.opened, [], "the action consults no model and writes no store");
});

test("a valid action returns the parsed output and hands the verdict to the host", () => {
  const driver = recordingJudge();
  const judge = passingJudge(driver);
  const returned = judge.emit(PARTIAL);
  assert.equal(returned.ok, true, "a finding inside the diff is accepted");
  if (!returned.ok) return;
  assert.deepEqual(
    returned.value,
    {
      verdict: PARTIAL.verdict,
      summary: PARTIAL.summary,
      findings: PARTIAL.findings,
    },
    "the action returns the parsed output, built from the arguments it read back",
  );
  assert.equal(
    judge.verdict(),
    returned.value.verdict,
    "the verdict the host reads is the one the action validated",
  );
  assert.deepEqual(
    driver.opened,
    [],
    "the action itself writes nothing and consults no model",
  );
});

// --- Behaviour 6: the judge reads the evidence and nothing else ---

/** A workspace on disk holding the files the evidence names, and files it never names. */
interface EvidenceWorkspace {
  readonly root: string;
  readonly outside: string;
  readonly env: NodeExecutionEnv;
}

const GREETING_FILE = 'export const greet = (name: string): string => `hello ${name}`;\n';
const INDEX_FILE = 'export { greet } from "./greeting.ts";\n';
const UNDECLARED_FILE = "export const internal = true;\n";
const STORE_FILE = "the store the run committed through\n";

async function evidenceWorkspace(context: TestContext): Promise<EvidenceWorkspace> {
  const base = await mkdtemp(join(tmpdir(), "atelier-judge-"));
  context.after(async () => {
    await rm(base, { recursive: true, force: true });
  });
  const root = join(base, "workspace");
  const outside = join(base, "outside");
  await mkdir(join(root, "src"), { recursive: true });
  await mkdir(join(root, ".git"), { recursive: true });
  await mkdir(join(root, ".runs"), { recursive: true });
  await mkdir(outside, { recursive: true });
  await writeFile(join(root, "src", "greeting.ts"), GREETING_FILE, "utf8");
  await writeFile(join(root, "src", "index.ts"), INDEX_FILE, "utf8");
  await writeFile(join(root, "src", "internal.ts"), UNDECLARED_FILE, "utf8");
  await writeFile(join(root, ".git", "config"), "[core]\n\trepositoryformatversion = 0\n", "utf8");
  await writeFile(join(root, ".runs", "store.sqlite"), STORE_FILE, "utf8");
  await writeFile(join(outside, "secret.ts"), "nothing to judge here\n", "utf8");
  return { root, outside, env: new NodeExecutionEnv({ cwd: root }) };
}

/** The judge opened over the workspace the evidence names, with the model client injected. */
function judgeOver(workspace: string): Judge {
  return expectJudge(
    createJudge({
      recheck: "passed",
      evidence: EVIDENCE,
      setup: { model: SETUP.model, workspace },
      driver: recordingJudge(),
    }),
  );
}

/** The judge's read tool, as a conversation's call would reach it. */
function judgeReader(fixture: EvidenceWorkspace): {
  tool: ToolRegistration;
  api: ToolExecutionApi;
} {
  const tool = judgeOver(fixture.root).tools.find((candidate) => candidate.name === "read");
  assert.ok(tool !== undefined, "the judge's surface has a read tool");
  return { tool, api: { env: fixture.env } as unknown as ToolExecutionApi };
}

const CONTEXT = { abortSignal: undefined } as unknown as ExecutionContext;

test("the judge reads the diff and the ticket's context, and refuses every path outside that set", async (context) => {
  const fixture = await evidenceWorkspace(context);
  const { tool, api } = judgeReader(fixture);

  const touched = await tool.execute({ path: "src/greeting.ts" }, api, CONTEXT);
  assert.equal(
    touched.structuredOutput,
    GREETING_FILE,
    "a file the final diff touched is readable",
  );
  const declared = await tool.execute({ path: "src/index.ts" }, api, CONTEXT);
  assert.equal(
    declared.structuredOutput,
    INDEX_FILE,
    "a context path the ticket declared is readable",
  );

  const refused = [
    join(fixture.root, "src", "greeting.ts"),
    join(fixture.outside, "secret.ts"),
    "../outside/secret.ts",
    ".git/config",
    ".runs/store.sqlite",
    "src/internal.ts",
  ];
  for (const path of refused) {
    await assert.rejects(
      () => tool.execute({ path }, api, CONTEXT),
      (error: unknown) => error instanceof JudgeRefused && error.code === "DIFF_OUTSIDE_PATHS",
      `${path} is outside the approved set the evidence names`,
    );
  }
});

// --- Behaviour 7: the judge's outcome is the verdict input the machine consumes ---

/** The verdict phase as the caller hands it to the machine: everything the judge does not decide. */
function verdictPhase(): TransitionInput {
  return {
    request: { requestId: "complete-1", from: "verdict", requested: "completed" },
    phase: "verdict",
    status: { status: "open" },
    execution: {
      revision: 2,
      attempts: { ticket: 1, implementation: 1, review: 1, verdict: 1 },
      inFlight: "none",
    },
    approval: { status: "pending" },
    guards: {
      baseline: "passed",
      implementation: { status: "passed" },
      objectiveRecheck: "passed",
    },
    goal: { ok: true, value: { areaScope: ["src/greeting.ts"], check: TICKET.check } },
    derived: {
      ...TICKET,
      conventions: {
        test_framework: { value: "npm test", evidence: "atelier/package.json:8" },
        test_layout_naming: {
          value: "test/<module>.test.ts",
          evidence: "atelier/test/judge.test.ts:1",
        },
        source_layout_naming: { value: "src/<module>.ts", evidence: "atelier/src/schema.ts:1" },
        full_suite_command: { value: "npm test", evidence: "atelier/package.json:8" },
      },
    },
    containment: { ok: true },
    verdict: null,
    review: null,
    artifactSha256: sha256Hex(PATCH),
    createdAt: "2026-01-01T00:00:00.000Z",
  };
}

/** The three documents the action accepts, as the judge's outcome carries them. */
const JUDGE_OUTPUTS: Readonly<Record<FinalVerdict, JudgeOutput>> = {
  verified: { verdict: "verified", summary: "the objective holds", findings: [] },
  partial: {
    verdict: "partial",
    summary: "the change works and one risk stands",
    findings: [
      {
        area: "risk",
        path: "src/greeting.ts",
        message: "no check runs the greeting for a missing name",
      },
    ],
  },
  failed: {
    verdict: "failed",
    summary: "the objective does not hold",
    findings: [
      {
        area: "scope",
        path: "src/greeting.ts",
        message: "the public API does not expose the greeting",
      },
    ],
  },
};

test("each verdict the judge emits completes the lifecycle, and no verdict keeps the phase at verdict", () => {
  for (const verdict of ["verified", "partial", "failed"] as const) {
    const decided = decideTransition(
      verdictInput(verdictPhase(), {
        recheck: "passed",
        outcome: { kind: "verdict", output: JUDGE_OUTPUTS[verdict] },
      }),
    );
    assert.equal(decided.kind, "complete", `a ${verdict} verdict completes the lifecycle`);
    if (decided.kind !== "complete") continue;
    assert.equal(
      decided.verdict,
      verdict,
      "the lifecycle completes with the verdict the judge gave, and no other",
    );
  }

  const refused = decideTransition(
    verdictInput(verdictPhase(), {
      recheck: "passed",
      outcome: { kind: "refused", code: "JUDGE_OUTPUT_INVALID" },
    }),
  );
  assert.equal(refused.kind, "stay", "a judge that produced no verdict completes nothing");
  if (refused.kind !== "stay") return;
  assert.equal(refused.receipt.code, "JUDGE_PENDING", "the phase stays at verdict, waiting");
  assert.equal(refused.receipt.from, "verdict");
  assert.equal(refused.receipt.requested, "completed");

  const overruled = decideTransition(
    verdictInput(verdictPhase(), {
      recheck: "failed",
      outcome: { kind: "verdict", output: JUDGE_OUTPUTS.verified },
    }),
  );
  assert.equal(overruled.kind, "stay", "a verdict never completes over a failed objective recheck");
  if (overruled.kind !== "stay") return;
  assert.equal(overruled.receipt.code, "OBJECTIVE_RECHECK_FAILED");
});
