/**
 * Objective guards for one implementation slice: baseline, workspace identity,
 * path policy, diff evidence and the ticket check. Every rejection names a
 * rejection code; evidence is recorded verbatim and never truncated.
 *
 * The guards own no process, clock or shell. Git and the ticket check arrive as
 * injected runners, so the same code runs against a real repository in a test
 * and against the working tree in production.
 */

import { devNull } from "node:os";

import {
  CHECK_STREAM_MAX_BYTES,
  DIFF_MAX_BYTES,
  byteSize,
  sha256Hex,
} from "./bytes.ts";
import type { DomainRejectionCode } from "./codes.ts";
import type {
  GuardStatus,
  Ticket,
  TicketCheck,
  ValidationError,
} from "./schema.ts";

/**
 * A guard rejection: a domain rejection code from the one vocabulary, a human
 * detail and the paths the guard blamed.
 */
export interface GuardError {
  code: DomainRejectionCode;
  detail: string;
  paths?: readonly string[];
}

/**
 * Guard result: the schema result shape carrying the paths a guard can name.
 * Every schema ValidationError is assignable to a GuardError, so a schema-level
 * rejection reads the same way.
 */
export type GuardResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: GuardError[] };

/** How a command ended, as observed by the injected runner. */
export type CheckOutcome =
  | { kind: "exit"; code: number }
  | { kind: "timeout" }
  | { kind: "spawn_error"; message: string };

/** Receipt of one ticket check, exactly as it ran. */
export interface CheckReceipt {
  argv: string[];
  cwd: string;
  startedAt: string;
  durationMs: number;
  outcome: CheckOutcome;
  stdout: string;
  stderr: string;
}

export interface CommandRequest {
  argv: readonly string[];
  cwd: string;
  timeoutMs: number;
}

export interface CommandResult {
  startedAt: string;
  durationMs: number;
  outcome: CheckOutcome;
  stdout: string;
  stderr: string;
}

/**
 * Injected executor for the ticket check. An implementation runs argv as an
 * argument vector, never through a shell, with a reduced environment, and kills
 * the child process when the timeout elapses.
 */
export interface CommandRunner {
  /** Absolute repository root the checks run from; ticket checks always use ".". */
  readonly root: string;
  run(request: CommandRequest): Promise<CommandResult>;
}

/** Result of one git invocation. */
export interface GitResult {
  status: number;
  stdout: string;
  stderr: string;
}

/** Injected git executor, bound to one repository root. */
export interface GitRunner {
  readonly root: string;
  run(args: readonly string[]): Promise<GitResult>;
}

/** Branch and HEAD recorded when the ticket was approved. */
export interface WorkspaceRecord {
  branch: string;
  head: string;
}

/** Baseline check recorded before the work started. */
export interface BaselineEvidence {
  argv: string[];
  outcome: CheckOutcome;
}

/**
 * Outcome of the whitespace check over the whole evidence: the tracked changes
 * and the new files git does not track. `exitCode` is 0 when no run reported
 * damage, because `--no-index` exits non-zero merely because two paths differ.
 */
export interface DiffCheckOutcome {
  exitCode: number;
  output: string;
}

/** What the workspace looks like now, next to the recorded identity. */
export interface WorkspaceEvidence {
  branch: string;
  head: string;
  baseRef: string;
  patch: string;
  changedFiles: string[];
  untrackedFiles: string[];
  diffCheck: DiffCheckOutcome;
}

/** The diff as evidence: the patch, its hash and the files it touches. */
export interface DiffEvidence {
  patch: string;
  sha256: string;
  files: string[];
}

/** One guard that ran, and how it ended. */
export interface GuardCheckEntry {
  name: string;
  status: GuardStatus;
  detail: string;
}

/** The objective verdict of the guard set. */
export interface GuardReceipt {
  status: GuardStatus;
  checks: GuardCheckEntry[];
}

/** Everything the guards observed for one implementation slice. */
export interface ImplementationEvidence {
  diff: DiffEvidence;
  diffCheck: DiffCheckOutcome;
  ticketCheck: CheckReceipt;
  guard: GuardReceipt;
}

export interface WorkspaceInput {
  git: GitRunner;
  recorded: WorkspaceRecord;
  baseRef: string;
  baseline: BaselineEvidence;
}

export interface PathPolicyInput {
  allowedPaths: readonly string[];
  contextPaths: readonly string[];
  changedFiles: readonly string[];
}

export interface ImplementationInput {
  ticket: Ticket;
  git: GitRunner;
  runner: CommandRunner;
  recorded: WorkspaceRecord;
  baseRef: string;
  baseline: BaselineEvidence;
}

/**
 * Implementation evaluation: the evidence on success, or the rejections plus
 * whatever evidence was already gathered on failure.
 */
export type ImplementationOutcome =
  | { ok: true; value: ImplementationEvidence }
  | {
      ok: false;
      error: GuardError[];
      evidence: Partial<ImplementationEvidence>;
    };

/**
 * Evaluate the workspace: the recorded identity, the diff against a named base
 * and the whitespace check. The patch includes new files git does not track.
 */
export async function evaluateWorkspace(
  input: WorkspaceInput,
): Promise<GuardResult<WorkspaceEvidence>> {
  const baseline = baselineRejection(input.baseline);
  if (baseline !== null) {
    return { ok: false, error: [baseline] };
  }
  const branch = await readGit(input.git, ["rev-parse", "--abbrev-ref", "HEAD"]);
  if (!branch.ok) return branch;
  const head = await readGit(input.git, ["rev-parse", "HEAD"]);
  if (!head.ok) return head;
  const mismatches = workspaceMismatches(input.recorded, branch.value, head.value);
  if (mismatches.length > 0) {
    return { ok: false, error: mismatches };
  }
  const changed = await readGit(input.git, ["diff", "--name-only", "--no-color", input.baseRef]);
  if (!changed.ok) return changed;
  const untracked = await readGit(input.git, ["ls-files", "--others", "--exclude-standard"]);
  if (!untracked.ok) return untracked;
  const changedFiles = splitLines(changed.value);
  const untrackedFiles = splitLines(untracked.value);
  const empty = emptyDiffRejection(changedFiles, untrackedFiles, input.baseRef);
  if (empty !== null) {
    return { ok: false, error: [empty] };
  }
  const rendered = await renderPatch(input.git, untrackedFiles, input.baseRef);
  if (!rendered.ok) return rendered;
  const patch = rendered.value;
  const patchBytes = byteSize(patch);
  if (patchBytes > DIFF_MAX_BYTES) {
    return { ok: false, error: [oversizeDiff(patchBytes)] };
  }
  const binary = binaryRejection(patch);
  if (binary !== null) {
    return { ok: false, error: [binary] };
  }
  const diffCheck = await checkWhitespace(input.git, untrackedFiles, input.baseRef);
  if (!diffCheck.ok) return diffCheck;
  const damage = whitespaceRejection(diffCheck.value);
  if (damage !== null) {
    return { ok: false, error: [damage] };
  }
  return {
    ok: true,
    value: {
      branch: branch.value,
      head: head.value,
      baseRef: input.baseRef,
      patch,
      changedFiles,
      untrackedFiles,
      diffCheck: diffCheck.value,
    },
  };
}

/** Sorting and de-duplicating the paths the diff touches. */
function uniqueSorted(values: readonly string[]): string[] {
  return [...new Set(values)].sort();
}

/** The receipt of a set of guards that did not pass, one entry per rejection. */
function failedGuard(
  name: string,
  errors: readonly GuardError[],
): GuardReceipt {
  return {
    status: "failed",
    checks: errors.map((error) => ({
      name,
      status: "failed",
      detail: `${error.code}: ${error.detail}`,
    })),
  };
}

interface CheckClassification {
  entry: GuardCheckEntry;
  error: GuardError | null;
}

/** A check that did not pass: the entry says how it ended, the error names the code. */
function checkFailed(
  command: string,
  entryDetail: string,
  rejectionDetail: string,
  code: DomainRejectionCode = "CHECK_FAILED",
): CheckClassification {
  return {
    entry: { name: "ticket-check", status: "failed", detail: `${command} ${entryDetail}` },
    error: { code, detail: rejectionDetail },
  };
}

/**
 * Map a check receipt to its guard entry and to the rejection it implies. A
 * check that did not run to completion never counts as success, and an outcome
 * kind this build cannot classify fails closed instead of passing.
 */
function classifyCheck(receipt: CheckReceipt): CheckClassification {
  const command = receipt.argv.join(" ");
  const outcome = receipt.outcome;
  switch (outcome.kind) {
    case "exit":
      if (outcome.code === 0) {
        return {
          entry: { name: "ticket-check", status: "passed", detail: `${command} finished` },
          error: null,
        };
      }
      return checkFailed(
        command,
        `exited ${outcome.code}`,
        `check ${command} exited ${outcome.code}`,
      );
    case "timeout":
      return checkFailed(
        command,
        "timed out",
        `check ${command} did not finish before its timeout`,
        "CHECK_TIMEOUT",
      );
    case "spawn_error":
      return checkFailed(
        command,
        `did not start: ${outcome.message}`,
        `check ${command} did not start: ${outcome.message}`,
      );
    default: {
      // Exhaustive on purpose: a new outcome kind does not compile until it gets
      // a decision, and an unknown kind that arrives at runtime never passes.
      const unclassified: never = outcome;
      const described = JSON.stringify(unclassified);
      return checkFailed(
        command,
        `reported an outcome this build does not recognise: ${described}`,
        `check ${command} reported an outcome this build does not recognise: ${described}`,
      );
    }
  }
}

/** Split command output into non-empty lines. */
function splitLines(text: string): string[] {
  return text.split("\n").filter((line) => line.length > 0);
}

/** Git markers that mean a hunk is binary, not text. */
const BINARY_PATCH_MARKERS: readonly RegExp[] = [
  /^Binary files .* differ$/m,
  /^GIT binary patch$/m,
];

/** Git exits 128 for a fatal error and 129 for a usage error, never for a finding. */
const GIT_FATAL_STATUS = 128;

/** The text gate: a patch git reports as binary is not reviewable evidence. */
function binaryRejection(patch: string): GuardError | null {
  for (const marker of BINARY_PATCH_MARKERS) {
    const found = marker.exec(patch);
    if (found !== null) {
      return {
        code: "DIFF_INVALID",
        detail: `diff carries binary content and cannot be reviewed: ${found[0]}`,
      };
    }
  }
  return null;
}

/** The schema-level rejection for evidence that exceeds its size limit. */
function oversizeDiff(size: number): ValidationError {
  return {
    code: "EVIDENCE_TOO_LARGE",
    detail: `diff is ${size} bytes, limit is ${DIFF_MAX_BYTES}`,
  };
}

/**
 * Render the diff against the named base, including the new files git does not
 * track. Output is kept verbatim: no trimming, no truncation.
 */
async function renderPatch(
  git: GitRunner,
  untrackedFiles: readonly string[],
  baseRef: string,
): Promise<GuardResult<string>> {
  const tracked = await readGitRaw(git, ["diff", "--no-color", "--no-ext-diff", baseRef]);
  if (!tracked.ok) return tracked;
  let patch = tracked.value;
  for (const file of untrackedFiles) {
    const added = await readGitRaw(
      git,
      ["diff", "--no-color", "--no-ext-diff", "--no-index", "--", devNull, file],
      [0, 1],
    );
    if (!added.ok) return added;
    patch += added.value;
  }
  return { ok: true, value: patch };
}

/** A git invocation that could not run: the workspace cannot be established. */
function gitFailure(args: readonly string[], result: GitResult): GuardError {
  return {
    code: "WORKSPACE_MISMATCH",
    detail: `git ${args.join(" ")} exited ${result.status}: ${result.stderr.trim()}`,
  };
}

/**
 * Run one git command and return its stdout verbatim. A status outside the
 * tolerated list means the workspace cannot be established, so the review rejects.
 */
async function readGitRaw(
  git: GitRunner,
  args: readonly string[],
  tolerated: readonly number[] = [0],
): Promise<GuardResult<string>> {
  const result = await git.run(args);
  if (tolerated.includes(result.status)) {
    return { ok: true, value: result.stdout };
  }
  return { ok: false, error: [gitFailure(args, result)] };
}

/**
 * Run `git diff --check` over the tracked changes and, one file at a time, over
 * the new files git does not track: the same check the patch renders, so a file
 * the worker created cannot hide whitespace damage. Everything a run printed is
 * kept verbatim; a run that could not start leaves the workspace unknown.
 */
async function checkWhitespace(
  git: GitRunner,
  untrackedFiles: readonly string[],
  baseRef: string,
): Promise<GuardResult<DiffCheckOutcome>> {
  const commands: (readonly string[])[] = [["diff", "--check", baseRef]];
  for (const file of untrackedFiles) {
    commands.push(["diff", "--check", "--no-index", "--", devNull, file]);
  }
  const reports: string[] = [];
  let exitCode = 0;
  for (const args of commands) {
    const result = await git.run(args);
    if (result.status >= GIT_FATAL_STATUS) {
      return { ok: false, error: [gitFailure(args, result)] };
    }
    const report = result.stdout + result.stderr;
    if (report.trim().length === 0) continue;
    reports.push(report);
    if (exitCode === 0) exitCode = result.status;
  }
  return { ok: true, value: { exitCode, output: reports.join("") } };
}

/**
 * The whitespace gate: a diff git reports as damaged is not evidence. Trailing
 * whitespace and a leftover conflict marker arrive here the same way, from the
 * tracked changes and from the new files the worker created.
 */
function whitespaceRejection(outcome: DiffCheckOutcome): GuardError | null {
  if (outcome.output.trim().length === 0) return null;
  return {
    code: "DIFF_INVALID",
    detail: `diff carries whitespace damage or a conflict marker and cannot be reviewed: ${outcome.output.trim()}`,
  };
}

/**
 * The baseline gate: work cannot be judged against a baseline that did not pass.
 */
function baselineRejection(baseline: BaselineEvidence): GuardError | null {
  const outcome = baseline.outcome;
  if (outcome.kind === "exit" && outcome.code === 0) return null;
  return {
    code: "BASELINE_FAILED",
    detail: `baseline check ${baseline.argv.join(" ")} did not pass: ${describeOutcome(outcome)}`,
  };
}

/**
 * The identity gate: the workspace must be the one the ticket was approved on.
 */
function workspaceMismatches(
  recorded: WorkspaceRecord,
  branch: string,
  head: string,
): GuardError[] {
  const mismatches: GuardError[] = [];
  if (branch !== recorded.branch) {
    mismatches.push({
      code: "WORKSPACE_MISMATCH",
      detail: `branch is ${branch}, recorded ${recorded.branch}`,
    });
  }
  if (head !== recorded.head) {
    mismatches.push({
      code: "WORKSPACE_MISMATCH",
      detail: `HEAD is ${head}, recorded ${recorded.head}`,
    });
  }
  return mismatches;
}

/**
 * The emptiness gate: a diff with no changed and no untracked file is no evidence.
 */
function emptyDiffRejection(
  changedFiles: readonly string[],
  untrackedFiles: readonly string[],
  baseRef: string,
): GuardError | null {
  if (changedFiles.length > 0 || untrackedFiles.length > 0) return null;
  return {
    code: "EMPTY_DIFF",
    detail: `no changed and no untracked file against base ${baseRef}`,
  };
}

/**
 * Run one git command and return its trimmed stdout. A git failure means the
 * workspace cannot be established, so the review rejects.
 */
async function readGit(
  git: GitRunner,
  args: readonly string[],
): Promise<GuardResult<string>> {
  const raw = await readGitRaw(git, args);
  if (!raw.ok) return raw;
  return { ok: true, value: raw.value.trim() };
}

/** Render a check outcome without dropping any of its content. */
function describeOutcome(outcome: CheckOutcome): string {
  switch (outcome.kind) {
    case "exit":
      return `exit ${outcome.code}`;
    case "timeout":
      return "timeout";
    case "spawn_error":
      return `spawn error: ${outcome.message}`;
  }
}

/**
 * Run the ticket check once and record exactly how it ended. Each stream is
 * measured against its own limit: an oversize stream rejects the check instead
 * of being cut down, because a truncated receipt is not the evidence that ran.
 */
export async function runCheck(
  check: TicketCheck,
  runner: CommandRunner,
): Promise<GuardResult<CheckReceipt>> {
  const result = await runner.run({
    argv: check.argv,
    cwd: runner.root,
    timeoutMs: check.timeoutMs,
  });
  const receipt: CheckReceipt = {
    argv: [...check.argv],
    cwd: runner.root,
    startedAt: result.startedAt,
    durationMs: result.durationMs,
    outcome: result.outcome,
    stdout: result.stdout,
    stderr: result.stderr,
  };
  for (const stream of ["stdout", "stderr"] as const) {
    const size = byteSize(receipt[stream]);
    if (size > CHECK_STREAM_MAX_BYTES) {
      return {
        ok: false,
        error: [
          {
            code: "EVIDENCE_TOO_LARGE",
            detail: `check ${stream} is ${size} bytes, limit is ${CHECK_STREAM_MAX_BYTES}`,
          },
        ],
      };
    }
  }
  return { ok: true, value: receipt };
}

/** Input of the objective recheck: the approved ticket and the check executor. */
export interface ObjectiveRecheckInput {
  ticket: Ticket;
  runner: CommandRunner;
}

/** The closed guard status of a recheck, next to the receipt that justifies it. */
export interface ObjectiveRecheck {
  status: GuardStatus;
  check: CheckReceipt;
}

/**
 * Rerun the approved ticket's check over the current workspace and report the
 * closed guard status, next to the receipt that justifies it: the status a
 * caller would otherwise have to invent, and the command and output that ran.
 * The check executor is the one the implementation guard already uses.
 */
export async function recheckObjective(
  input: ObjectiveRecheckInput,
): Promise<GuardResult<ObjectiveRecheck>> {
  const checked = await runCheck(input.ticket.check, input.runner);
  if (!checked.ok) return { ok: false, error: checked.error };
  const classified = classifyCheck(checked.value);
  return {
    ok: true,
    value: { status: classified.entry.status, check: checked.value },
  };
}

/**
 * Check the changed paths against the ticket scope. The returned value holds the
 * offending paths; a non-empty set rejects with DIFF_OUTSIDE_PATHS.
 */
export function evaluatePathPolicy(input: PathPolicyInput): GuardResult<string[]> {
  const allowed = new Set(input.allowedPaths);
  const context = new Set(input.contextPaths);
  const errors: GuardError[] = [];
  for (const file of input.changedFiles) {
    if (context.has(file)) {
      errors.push({
        code: "DIFF_OUTSIDE_PATHS",
        detail: `change touches a contextPaths file: ${file}`,
        paths: [file],
      });
    } else if (!allowed.has(file)) {
      errors.push({
        code: "DIFF_OUTSIDE_PATHS",
        detail: `change is outside allowedPaths: ${file}`,
        paths: [file],
      });
    }
  }
  if (errors.length === 0) return { ok: true, value: [] };
  return { ok: false, error: errors };
}

/** Evaluate one implementation slice end to end. */
export async function evaluateImplementation(
  input: ImplementationInput,
): Promise<ImplementationOutcome> {
  const workspace = await evaluateWorkspace(input);
  if (!workspace.ok) {
    return {
      ok: false,
      error: workspace.error,
      evidence: { guard: failedGuard("workspace", workspace.error) },
    };
  }
  const files = uniqueSorted([
    ...workspace.value.changedFiles,
    ...workspace.value.untrackedFiles,
  ]);
  const diff: DiffEvidence = {
    patch: workspace.value.patch,
    sha256: sha256Hex(workspace.value.patch),
    files,
  };
  const policy = evaluatePathPolicy({
    allowedPaths: input.ticket.allowedPaths,
    contextPaths: input.ticket.contextPaths,
    changedFiles: files,
  });
  if (!policy.ok) {
    return {
      ok: false,
      error: policy.error,
      evidence: {
        diff,
        diffCheck: workspace.value.diffCheck,
        guard: failedGuard("path-policy", policy.error),
      },
    };
  }
  const checked = await runCheck(input.ticket.check, input.runner);
  if (!checked.ok) {
    return {
      ok: false,
      error: checked.error,
      evidence: {
        diff,
        diffCheck: workspace.value.diffCheck,
        guard: failedGuard("ticket-check", checked.error),
      },
    };
  }
  const ticketCheck = checked.value;
  const classified = classifyCheck(ticketCheck);
  const checks: GuardCheckEntry[] = [
    {
      name: "workspace",
      status: "passed",
      detail: `branch ${workspace.value.branch} at ${workspace.value.head}, ${files.length} file(s) against ${input.baseRef}`,
    },
    {
      name: "path-policy",
      status: "passed",
      detail: `${files.length} file(s) inside the ticket scope`,
    },
    classified.entry,
  ];
  if (classified.error !== null) {
    return {
      ok: false,
      error: [classified.error],
      evidence: {
        diff,
        diffCheck: workspace.value.diffCheck,
        ticketCheck,
        guard: { status: "failed", checks },
      },
    };
  }
  return {
    ok: true,
    value: {
      diff,
      diffCheck: workspace.value.diffCheck,
      ticketCheck,
      guard: { status: "passed", checks },
    },
  };
}
