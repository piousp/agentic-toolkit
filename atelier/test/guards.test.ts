import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";

import {
  evaluateImplementation,
  evaluatePathPolicy,
  evaluateWorkspace,
  recheckObjective,
} from "../src/guards.ts";
import type {
  BaselineEvidence,
  CheckOutcome,
  CommandRequest,
  CommandResult,
  CommandRunner,
  GitResult,
  GitRunner,
  WorkspaceRecord,
} from "../src/guards.ts";
import type { DomainRejectionCode } from "../src/codes.ts";
import type { Ticket } from "../src/schema.ts";

// --- Fixtures: throwaway git repositories under the OS temporary directory ---

/** A reduced environment, so the parent process cannot leak into a command. */
const REDUCED_ENV = {
  PATH: process.env["PATH"] ?? "",
  HOME: process.env["HOME"] ?? "",
};

interface ExecResult {
  status: number;
  stdout: string;
  stderr: string;
}

function exec(
  command: string,
  argv: readonly string[],
  cwd: string,
): Promise<ExecResult> {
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

async function createRepo(): Promise<string> {
  const root = await mkdtemp(join(tmpdir(), "atelier-guards-"));
  const init = await exec("git", ["init", "--quiet", "--initial-branch=main"], root);
  assert.equal(init.status, 0, `git init failed: ${init.stderr}`);
  return root;
}

async function writeRepoFile(
  root: string,
  path: string,
  content: string,
): Promise<void> {
  const absolute = join(root, path);
  await mkdir(dirname(absolute), { recursive: true });
  await writeFile(absolute, content, "utf8");
}

async function commitAll(root: string, message: string): Promise<string> {
  const added = await exec("git", ["add", "--all"], root);
  assert.equal(added.status, 0, `git add failed: ${added.stderr}`);
  const committed = await exec(
    "git",
    ["-c", "user.name=atelier", "-c", "user.email=none", "commit", "--quiet", "--message", message],
    root,
  );
  assert.equal(committed.status, 0, `git commit failed: ${committed.stderr}`);
  return currentHead(root);
}

async function currentHead(root: string): Promise<string> {
  const head = await exec("git", ["rev-parse", "HEAD"], root);
  assert.equal(head.status, 0, `git rev-parse failed: ${head.stderr}`);
  return head.stdout.trim();
}

async function currentBranch(root: string): Promise<string> {
  const branch = await exec("git", ["rev-parse", "--abbrev-ref", "HEAD"], root);
  assert.equal(branch.status, 0, `git rev-parse failed: ${branch.stderr}`);
  return branch.stdout.trim();
}

async function recordedWorkspace(root: string): Promise<WorkspaceRecord> {
  return { branch: await currentBranch(root), head: await currentHead(root) };
}

/** The git seam, implemented over the real git binary. */
function gitRunnerFor(root: string): GitRunner {
  return {
    root,
    run: async (args: readonly string[]): Promise<GitResult> => {
      const result = await exec("git", args, root);
      return { status: result.status, stdout: result.stdout, stderr: result.stderr };
    },
  };
}

interface RecordingCommandRunner extends CommandRunner {
  readonly pids: number[];
}

/** The check seam: an argument vector, a reduced environment, a hard timeout. */
function commandRunnerFor(root: string): RecordingCommandRunner {
  const pids: number[] = [];
  return {
    root,
    pids,
    run: (request: CommandRequest): Promise<CommandResult> =>
      runProcess(root, request, pids),
  };
}

function runProcess(
  root: string,
  request: CommandRequest,
  pids: number[],
): Promise<CommandResult> {
  const [command, ...args] = request.argv;
  if (command === undefined) {
    throw new Error("argv must not be empty");
  }
  const startedAt = new Date().toISOString();
  const startedAtMs = Date.now();
  return new Promise((resolve) => {
    const child = spawn(command, args, {
      cwd: root,
      env: REDUCED_ENV,
      stdio: ["ignore", "pipe", "pipe"],
    });
    if (child.pid !== undefined) {
      pids.push(child.pid);
    }
    let stdout = "";
    let stderr = "";
    let settled = false;
    let timedOut = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const finish = (outcome: CheckOutcome): void => {
      if (settled) return;
      settled = true;
      if (timer !== undefined) clearTimeout(timer);
      resolve({
        startedAt,
        durationMs: Date.now() - startedAtMs,
        outcome,
        stdout,
        stderr,
      });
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

function greenBaseline(): BaselineEvidence {
  return { argv: ["node", "--test"], outcome: { kind: "exit", code: 0 } };
}

function ticketFor(argv: string[]): Ticket {
  return {
    id: "T-001",
    title: "Add greeting function",
    objective: "Add a greeting function to the public API.",
    testIntent: "greeting() returns the expected string",
    allowedPaths: ["src/greeting.ts"],
    contextPaths: ["src/index.ts"],
    check: { argv, cwd: ".", timeoutMs: 5_000 },
  };
}

function expectRejected(
  result: { ok: true } | { ok: false; error: readonly { code: string; detail: string }[] },
  code: DomainRejectionCode,
): void {
  if (result.ok) {
    assert.fail(`expected rejection with ${code}, got a successful result`);
  }
  assert.ok(
    result.error.some((error) => error.code === code),
    `expected code ${code}, got ${JSON.stringify(result.error)}`,
  );
}

// --- Behaviour 1: a baseline check that fails stops the evaluation ---

test("a baseline check that exits non-zero rejects with BASELINE_FAILED", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");

  const result = await evaluateWorkspace({
    git: gitRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: { argv: ["node", "--test"], outcome: { kind: "exit", code: 1 } },
  });

  expectRejected(result, "BASELINE_FAILED");
});

// --- Behaviour 2: the workspace must be the one the ticket was approved on ---

test("a branch or HEAD different from the recorded one rejects with WORKSPACE_MISMATCH", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  const head = await commitAll(root, "initial commit");
  const branch = await currentBranch(root);
  const git = gitRunnerFor(root);

  const otherHead = await evaluateWorkspace({
    git,
    recorded: { branch, head: "1".repeat(40) },
    baseRef: "main",
    baseline: greenBaseline(),
  });
  expectRejected(otherHead, "WORKSPACE_MISMATCH");

  const otherBranch = await evaluateWorkspace({
    git,
    recorded: { branch: "feature/ticket", head },
    baseRef: "main",
    baseline: greenBaseline(),
  });
  expectRejected(otherBranch, "WORKSPACE_MISMATCH");
});

// --- Behaviour 3: a diff with no work in it is not evidence ---

test("a workspace whose diff against the base is empty rejects with EMPTY_DIFF", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");

  const result = await evaluateWorkspace({
    git: gitRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(result, "EMPTY_DIFF");
});

// --- Behaviour 9a: an oversized diff fails closed instead of being cut down ---

test("a diff over the evidence limit rejects with EVIDENCE_TOO_LARGE and names the limit", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  const lines: string[] = [];
  for (let index = 0; index < 4_000; index += 1) {
    lines.push(`export const value${index} = "${"x".repeat(80)}";`);
  }
  await writeRepoFile(root, "src/greeting.ts", `${lines.join("\n")}\n`);

  const result = await evaluateWorkspace({
    git: gitRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(result, "EVIDENCE_TOO_LARGE");
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.detail.includes("262144")),
    `the rejection must name the 256 KiB limit, got ${JSON.stringify(result.error)}`,
  );
});

// --- Behaviour 9b: a binary diff is not reviewable evidence ---

test("a binary diff rejects with DIFF_INVALID", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/logo.bin", "PNG\u0000first payload");
  await commitAll(root, "initial commit");
  await writeRepoFile(root, "src/logo.bin", "PNG\u0000second payload");

  const result = await evaluateWorkspace({
    git: gitRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(result, "DIFF_INVALID");
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.detail.toLowerCase().includes("binary")),
    `the rejection must say the diff is binary, got ${JSON.stringify(result.error)}`,
  );
});

// --- Behaviour 4a: the diff must stay inside the ticket scope ---

test("a change outside allowedPaths is rejected and the offending path is returned", () => {
  const result = evaluatePathPolicy({
    allowedPaths: ["src/greeting.ts"],
    contextPaths: ["src/index.ts"],
    changedFiles: ["src/greeting.ts", "src/other.ts"],
  });

  expectRejected(result, "DIFF_OUTSIDE_PATHS");
  if (result.ok) return;
  assert.deepEqual(
    result.error.flatMap((error) => error.paths ?? []),
    ["src/other.ts"],
    `only the offending path is reported, got ${JSON.stringify(result.error)}`,
  );
});

// --- Behaviour 4b: a context path is readable, never writable ---

test("a change to a contextPaths file is rejected even when it is also allowed", () => {
  const result = evaluatePathPolicy({
    allowedPaths: ["src/greeting.ts", "src/index.ts"],
    contextPaths: ["src/index.ts"],
    changedFiles: ["src/greeting.ts", "src/index.ts"],
  });

  expectRejected(result, "DIFF_OUTSIDE_PATHS");
  if (result.ok) return;
  assert.deepEqual(
    result.error.flatMap((error) => error.paths ?? []),
    ["src/index.ts"],
    `only the context path is reported, got ${JSON.stringify(result.error)}`,
  );
  assert.ok(
    result.error.some((error) => error.detail.includes("context")),
    `the rejection must say the path is context, got ${JSON.stringify(result.error)}`,
  );
});

// --- Behaviour 10: a scoped diff and a green check pass, with the argv on record ---

test("a scoped diff and a green check yield a passed receipt with the exact argv that ran", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello, world\";\n",
  );
  const argv = [process.execPath, "-e", "process.exitCode = 0;"];

  const outcome = await evaluateImplementation({
    ticket: ticketFor(argv),
    git: gitRunnerFor(root),
    runner: commandRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  assert.equal(outcome.ok, true, `expected a passing guard, got ${JSON.stringify(outcome)}`);
  if (!outcome.ok) return;
  assert.equal(outcome.value.guard.status, "passed");
  assert.deepEqual(outcome.value.diff.files, ["src/greeting.ts"]);
  assert.deepEqual(outcome.value.ticketCheck.argv, argv);
  assert.deepEqual(outcome.value.ticketCheck.outcome, { kind: "exit", code: 0 });
  assert.equal(outcome.value.ticketCheck.cwd, root);
  assert.ok(
    outcome.value.guard.checks.length > 0,
    "the receipt must list the guards that ran",
  );
  assert.ok(
    outcome.value.guard.checks.every((check) => check.status === "passed"),
    `every guard must pass, got ${JSON.stringify(outcome.value.guard.checks)}`,
  );
});

// --- Behaviour 6: a failing check is recorded verbatim, not summarised ---

test("a failing check rejects with CHECK_FAILED and keeps code, stdout and stderr verbatim", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello, world\";\n",
  );
  const argv = [
    process.execPath,
    "-e",
    "process.stdout.write('out\\n'); process.stderr.write('err\\n'); process.exitCode = 3;",
  ];

  const outcome = await evaluateImplementation({
    ticket: ticketFor(argv),
    git: gitRunnerFor(root),
    runner: commandRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(outcome, "CHECK_FAILED");
  if (outcome.ok) return;
  const receipt = outcome.evidence.ticketCheck;
  assert.ok(receipt !== undefined, "the failing receipt must be kept as evidence");
  if (receipt === undefined) return;
  assert.deepEqual(receipt.outcome, { kind: "exit", code: 3 });
  assert.equal(receipt.stdout, "out\n");
  assert.equal(receipt.stderr, "err\n");
  assert.deepEqual(receipt.argv, argv);
  assert.equal(outcome.evidence.guard?.status, "failed");
});

// --- Behaviour 7: a check that never finishes is killed and rejected ---

test("a check that exceeds its timeout rejects with CHECK_TIMEOUT and the child is killed", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello again\";\n",
  );
  const argv = [process.execPath, "-e", "setTimeout(() => {}, 60000);"];
  const runner = commandRunnerFor(root);

  const outcome = await evaluateImplementation({
    ticket: {
      ...ticketFor(argv),
      check: { argv, cwd: ".", timeoutMs: 100 },
    },
    git: gitRunnerFor(root),
    runner,
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(outcome, "CHECK_TIMEOUT");
  if (outcome.ok) return;
  assert.deepEqual(outcome.evidence.ticketCheck?.outcome, { kind: "timeout" });
  const pid = runner.pids[0];
  assert.ok(pid !== undefined, "the runner must have spawned a child process");
  if (pid === undefined) return;
  assert.throws(
    () => process.kill(pid, 0),
    { code: "ESRCH" },
    "the child process must be dead once the timeout fires",
  );
});

// --- Behaviour 8: a check that cannot start is a failure, never a pass ---

test("a check whose executable is missing rejects with CHECK_FAILED instead of passing", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello once more\";\n",
  );
  const argv = ["atelier-missing-executable", "--version"];

  const outcome = await evaluateImplementation({
    ticket: ticketFor(argv),
    git: gitRunnerFor(root),
    runner: commandRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(outcome, "CHECK_FAILED");
  if (outcome.ok) return;
  const receipt = outcome.evidence.ticketCheck;
  assert.ok(receipt !== undefined, "the spawn error must be kept as evidence");
  if (receipt === undefined) return;
  assert.equal(receipt.outcome.kind, "spawn_error");
  assert.equal(outcome.evidence.guard?.status, "failed");
});

// --- Behaviour 5: a new untracked file is part of the diff evidence ---

test("a new untracked file inside allowedPaths appears in the patch and in its hash", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(root, "src/created.ts", "export const created = (): string => \"brand new\";\n");
  const argv = [process.execPath, "-e", "process.exitCode = 0;"];

  const outcome = await evaluateImplementation({
    ticket: { ...ticketFor(argv), allowedPaths: ["src/greeting.ts", "src/created.ts"] },
    git: gitRunnerFor(root),
    runner: commandRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  assert.equal(outcome.ok, true, `expected a passing guard, got ${JSON.stringify(outcome)}`);
  if (!outcome.ok) return;
  assert.deepEqual(outcome.value.diff.files, ["src/created.ts"]);
  assert.ok(
    outcome.value.diff.patch.includes('+export const created = (): string => "brand new";'),
    `the patch must carry the new file content, got ${JSON.stringify(outcome.value.diff.patch)}`,
  );
  assert.match(outcome.value.diff.sha256, /^[0-9a-f]{64}$/);
  assert.equal(
    outcome.value.diff.sha256,
    createHash("sha256").update(outcome.value.diff.patch, "utf8").digest("hex"),
    "the hash must bind the recorded patch",
  );
});

// --- Fail closed: an outcome kind this build does not know is never a pass ---

/**
 * The check seam is untrusted input: the runner can report an outcome this
 * build has no case for, as an older or newer runner would.
 */
function fixedOutcomeRunner(root: string, outcome: CheckOutcome): CommandRunner {
  return {
    root,
    run: async (): Promise<CommandResult> => ({
      startedAt: "2026-01-01T00:00:00.000Z",
      durationMs: 7,
      outcome,
      stdout: "",
      stderr: "",
    }),
  };
}

test("a check that reports an outcome kind this build does not know rejects with CHECK_FAILED", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello, unknown outcome\";\n",
  );
  const argv = [process.execPath, "-e", "process.exitCode = 0;"];
  const unknownOutcome = { kind: "crashed" } as unknown as CheckOutcome;

  const outcome = await evaluateImplementation({
    ticket: ticketFor(argv),
    git: gitRunnerFor(root),
    runner: fixedOutcomeRunner(root, unknownOutcome),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(outcome, "CHECK_FAILED");
  if (outcome.ok) return;
  assert.equal(outcome.evidence.guard?.status, "failed");
  assert.ok(
    outcome.evidence.guard?.checks.some((check) => check.detail.includes("crashed")),
    `the rejection must name the unknown outcome, got ${JSON.stringify(outcome.evidence.guard)}`,
  );
});

// --- Evidence limit: one MiB per stream, and the limit is not applied by truncation ---

const MIB = 1024 * 1024;

test("a check that writes more than 1 MiB on one stream rejects with EVIDENCE_TOO_LARGE instead of truncating", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello, loud stream\";\n",
  );
  const git = gitRunnerFor(root);
  const recorded = await recordedWorkspace(root);
  const loud = [process.execPath, "-e", `process.stdout.write("x".repeat(${MIB + 1}));`];

  const rejected = await evaluateImplementation({
    ticket: ticketFor(loud),
    git,
    runner: commandRunnerFor(root),
    recorded,
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(rejected, "EVIDENCE_TOO_LARGE");
  if (rejected.ok) return;
  assert.ok(
    rejected.error.some((error) => error.detail.includes(String(MIB))),
    `the rejection must name the ${MIB} byte limit, got ${JSON.stringify(rejected.error)}`,
  );

  const exact = [process.execPath, "-e", `process.stdout.write("y".repeat(${MIB}));`];
  const accepted = await evaluateImplementation({
    ticket: ticketFor(exact),
    git,
    runner: commandRunnerFor(root),
    recorded,
    baseRef: "main",
    baseline: greenBaseline(),
  });

  assert.equal(
    accepted.ok,
    true,
    `a stream of exactly ${MIB} bytes must still be evidence, got ${JSON.stringify(accepted)}`,
  );
  if (!accepted.ok) return;
  assert.equal(
    accepted.value.ticketCheck.stdout.length,
    MIB,
    "the stream must be recorded verbatim, never truncated",
  );
});

// --- Behaviour 1: the objective recheck reruns the ticket check over the current workspace ---

test("an objective recheck yields failed on a red workspace and passed on a green one, with the command and output it ran", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  const argv = [
    process.execPath,
    "-e",
    'const text = require("node:fs").readFileSync("src/greeting.ts", "utf8"); process.stdout.write("greeting: " + text.trim() + "\\n"); process.exitCode = text.includes("hello, world") ? 0 : 1;',
  ];
  const runner = commandRunnerFor(root);

  const red = await recheckObjective({ ticket: ticketFor(argv), runner });
  assert.equal(red.ok, true, `the recheck must report a status, got ${JSON.stringify(red)}`);
  if (!red.ok) return;
  assert.equal(
    red.value.status,
    "failed",
    `a workspace whose check fails must recheck as failed, got ${JSON.stringify(red.value)}`,
  );
  assert.deepEqual(red.value.check.argv, argv);
  assert.deepEqual(red.value.check.outcome, { kind: "exit", code: 1 });
  assert.equal(red.value.check.cwd, root);
  assert.ok(
    red.value.check.stdout.includes('=> "hello";'),
    `the evidence must carry the output the check produced, got ${JSON.stringify(red.value.check.stdout)}`,
  );

  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello, world\";\n",
  );
  const green = await recheckObjective({ ticket: ticketFor(argv), runner });
  assert.equal(green.ok, true, `the recheck must report a status, got ${JSON.stringify(green)}`);
  if (!green.ok) return;
  assert.equal(
    green.value.status,
    "passed",
    `a workspace whose check is green must recheck as passed, got ${JSON.stringify(green.value)}`,
  );
  assert.deepEqual(green.value.check.outcome, { kind: "exit", code: 0 });
  assert.ok(
    green.value.check.stdout.includes('=> "hello, world";'),
    `the evidence must carry the output of the current workspace, got ${JSON.stringify(green.value.check.stdout)}`,
  );
});

// --- Behaviour 2: whitespace damage in the diff is not reviewable evidence ---

test("a diff that carries trailing whitespace rejects with DIFF_INVALID and names the damaged file", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/greeting.ts",
    "export const greeting = (): string => \"hello, world\";  \n",
  );

  const result = await evaluateWorkspace({
    git: gitRunnerFor(root),
    recorded: await recordedWorkspace(root),
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(result, "DIFF_INVALID");
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.detail.includes("src/greeting.ts")),
    `the rejection must name the damaged file, got ${JSON.stringify(result.error)}`,
  );
});

// --- Behaviour 3: the whitespace check also covers the files the worker created ---

test("a new untracked file with trailing whitespace rejects with DIFF_INVALID while an identical clean new file passes", async () => {
  const root = await createRepo();
  await writeRepoFile(root, "src/greeting.ts", "export const greeting = (): string => \"hello\";\n");
  await commitAll(root, "initial commit");
  await writeRepoFile(
    root,
    "src/created.ts",
    "export const created = (): string => \"brand new\";  \n",
  );
  const argv = [process.execPath, "-e", "process.exitCode = 0;"];
  const ticket = { ...ticketFor(argv), allowedPaths: ["src/greeting.ts", "src/created.ts"] };
  const git = gitRunnerFor(root);
  const recorded = await recordedWorkspace(root);

  const damaged = await evaluateImplementation({
    ticket,
    git,
    runner: commandRunnerFor(root),
    recorded,
    baseRef: "main",
    baseline: greenBaseline(),
  });

  expectRejected(damaged, "DIFF_INVALID");
  if (damaged.ok) return;
  assert.ok(
    damaged.evidence.guard?.checks.some((check) => check.detail.includes("src/created.ts")),
    `the rejection must name the new file, got ${JSON.stringify(damaged.evidence.guard)}`,
  );

  await writeRepoFile(
    root,
    "src/created.ts",
    "export const created = (): string => \"brand new\";\n",
  );
  const clean = await evaluateImplementation({
    ticket,
    git,
    runner: commandRunnerFor(root),
    recorded,
    baseRef: "main",
    baseline: greenBaseline(),
  });

  assert.equal(clean.ok, true, `a clean new file must still pass, got ${JSON.stringify(clean)}`);
  if (!clean.ok) return;
  assert.deepEqual(clean.value.diff.files, ["src/created.ts"]);
});
