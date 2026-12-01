/**
 * The worker agent: what one attempt runs with, what it is offered, and what it
 * may touch.
 *
 * The worker is a model in one durable conversation. Everything about it that
 * the pipeline must be able to justify is fixed from outside the repository:
 * the provider and the model arrive as environment variables, the approved
 * paths arrive as the attempt policy the store admitted, and the workspace
 * arrives as the directory the attempt was admitted on. Nothing here names a
 * provider, a model or a path of its own, so an identical build runs on another
 * account without an edit.
 *
 * The module keeps three boundaries explicit, because each one has to be
 * observed without a real model:
 *
 * - the model client, asked whether it holds the configured pair;
 * - the driver, which opens one conversation per attempt, answers one question in
 *   it, and reopens that same conversation when an interrupted attempt is
 *   continued;
 * - the file system view, reached through the durable package's `ExecutionEnv`,
 *   which is where the path policy canonicalizes before it decides.
 */

import type { Model, Api } from "@earendil-works/pi-ai";
import { defineExtension, defineTool } from "@earendil-works/pi-durable";
import type {
  AgentChange,
  ModelRef,
  Registry,
  ToolExecutionApi,
  ToolRegistration,
} from "@earendil-works/pi-durable";
import type { ExecutionEnv } from "@earendil-works/pi-durable/env";
import { createEditTool, createReadTool, createWriteTool } from "@earendil-works/pi-durable/tools";
import { isAbsolute, join, relative, sep } from "node:path";

import { evaluatePathPolicy } from "./guards.ts";
import type { CheckReceipt } from "./guards.ts";

import type { DomainRejectionCode } from "./codes.ts";
import type {
  AttemptPolicyDoc,
  Result,
  Ticket,
  TicketCheck,
  ValidationError,
} from "./schema.ts";

/** The variable the worker's provider is read from. */
export const WORKER_PROVIDER_VARIABLE = "ATELIER_WORKER_PROVIDER";

/** The variable the worker's model is read from. */
export const WORKER_MODEL_VARIABLE = "ATELIER_WORKER_MODEL";

/**
 * What the worker asks of the model client: whether the pair it resolved is one
 * the client holds. The pi-ai `Models` collection satisfies it as it stands.
 */
export interface ModelLibrary {
  getModel(provider: string, modelId: string): Model<Api> | undefined;
}

/**
 * Resolve the pair the worker runs with, from the environment and from nothing
 * else.
 *
 * Both halves are required. A missing half is refused with MODEL_UNAVAILABLE
 * instead of being completed from a default: a default would run the worker on
 * whichever account this repository happened to be written on. A pair the model
 * client does not hold is refused the same way, because the attempt would then
 * end without a model while the pipeline believed it had one.
 */
export function resolveWorkerModel(
  environment: Readonly<Record<string, string | undefined>>,
  library: ModelLibrary,
): Result<ModelRef> {
  const provider = readVariable(environment, WORKER_PROVIDER_VARIABLE);
  const modelId = readVariable(environment, WORKER_MODEL_VARIABLE);
  const missing = [
    provider === undefined ? WORKER_PROVIDER_VARIABLE : null,
    modelId === undefined ? WORKER_MODEL_VARIABLE : null,
  ].filter((name): name is string => name !== null);
  if (provider === undefined || modelId === undefined) {
    return unavailable(
      `the worker's model is not configured: ${missing.join(" and ")} ${missing.length === 1 ? "is" : "are"} unset, and no default is chosen`,
    );
  }
  if (library.getModel(provider, modelId) === undefined) {
    return unavailable(
      `the model client holds no ${provider}/${modelId}, and no other pair is substituted`,
    );
  }
  return { ok: true, value: { provider, modelId } };
}

/** One configuration variable, or undefined when it is absent, empty or blank. */
function readVariable(
  environment: Readonly<Record<string, string | undefined>>,
  name: string,
): string | undefined {
  const value = environment[name]?.trim() ?? "";
  return value.length === 0 ? undefined : value;
}

/** The refusal a worker without a usable model ends with. */
function unavailable(detail: string): Result<never> {
  return { ok: false, error: [{ code: "MODEL_UNAVAILABLE", detail }] };
}

/**
 * One conversation of one attempt, as the worker drives it: it was opened for
 * this attempt and it answers exactly one question.
 */
export interface AttemptConversation {
  /** The conversation's identity, as the driver minted it. */
  readonly id: string;
  /** Ask the question this attempt is about, and return the answer text. */
  ask(input: string): Promise<string>;
}

/**
 * The boundary the worker opens its conversations through: one fresh
 * conversation per attempt, configured with what the worker decided, and the way
 * back into a conversation an interrupted attempt left behind.
 */
export interface AttemptDriver {
  open(agent: AgentChange): Promise<AttemptConversation>;
  /**
   * Attach to the conversation an admitted attempt was opened in, and answer in
   * it, so a resume continues the conversation that was interrupted instead of
   * starting a fresh one. A driver that cannot attach leaves this out, and the
   * step that would have continued the attempt is blocked rather than restarted.
   */
  readonly reopen?: AttemptReopener;
}

/** The way back into the conversation an admitted attempt was opened in. */
export type AttemptReopener = (
  conversation: string,
  agent: AgentChange,
) => Promise<AttemptConversation>;

/** What every attempt of one run shares: the configured model and the workspace. */
export interface WorkerSetup {
  readonly model: ModelRef;
  /** The workspace root the attempt runs in and may touch nothing outside of. */
  readonly workspace: string;
}

/**
 * What the worker's check tool runs, and where its receipt goes: the one check
 * the ticket approved, the way to run it, and the way to record that it ran.
 */
export interface WorkerCheck {
  /** The one check the ticket approved: its argv, run from the repository root. */
  readonly check: TicketCheck;
  /** Run that check, and only it. */
  run(): Promise<CheckReceipt>;
  /** Record the receipt of the run, so an audit reads it beside the attempt. */
  record(receipt: CheckReceipt): Promise<void>;
}

/**
 * What one attempt is given: the policy the store admitted, the approved ticket,
 * the ticket's check, and the artifacts of the attempts before it. A transcript
 * is never one of them.
 */
export interface AttemptTask {
  readonly policy: AttemptPolicyDoc;
  readonly ticket: Ticket;
  /** The ticket's check, as the one tool of the surface runs it. */
  readonly check: WorkerCheck;
  /** The diff the previous attempt produced, verbatim, when one exists. */
  readonly previousDiff: string | null;
  /** The last refusal, verbatim, when an attempt was refused. */
  readonly refusal: string | null;
}

/** What one attempt leaves behind, for the store to keep. */
export interface AttemptResult {
  readonly attempt: number;
  /** The conversation this attempt ran in, which no later attempt reuses. */
  readonly conversation: string;
  /** The answer, verbatim: this module never interprets it. */
  readonly answer: string;
}

/**
 * The text one attempt's conversation receives: the ticket, and the artifacts of
 * the attempts before it.
 *
 * The artifacts are rendered here and nowhere else, so a retry is described by
 * what was produced and refused instead of by what was said about it: the
 * previous conversation is never read back, and its transcript never travels.
 */
function attemptPrompt(task: AttemptTask): string {
  const lines = [
    `# Attempt ${task.policy.attempt} (${task.policy.role})`,
    "",
    `## Ticket ${task.ticket.id}: ${task.ticket.title}`,
    "",
    task.ticket.objective,
    "",
    "## Test intent",
    "",
    task.ticket.testIntent,
    "",
    "## Approved paths",
    "",
    ...task.ticket.allowedPaths.map((path) => `- ${path}`),
    "",
    "## Context paths (read only)",
    "",
    ...task.ticket.contextPaths.map((path) => `- ${path}`),
    "",
    "## Check",
    "",
    `\`${task.ticket.check.argv.join(" ")}\` from the repository root, timeout ${task.ticket.check.timeoutMs} ms`,
    "",
    "## Previous diff",
    "",
    task.previousDiff ?? "None: this is the first attempt.",
    "",
    "## Last refusal",
    "",
    task.refusal ?? "None: no attempt has been refused yet.",
    "",
  ];
  return lines.join("\n");
}

/**
 * Ask the follow-up one admitted attempt still owes, in the conversation it was
 * asked in.
 *
 * A resume reopens the conversation the interrupted process left behind and asks
 * this there, so no second conversation is created and the transcript the attempt
 * already holds is the one the model answers from. Nothing about the ticket is
 * repeated: the request it was already handed is in that transcript.
 */
export function resumePrompt(policy: AttemptPolicyDoc): string {
  const lines = [
    `# Attempt ${policy.attempt} (${policy.role}) resumed`,
    "",
    "The process running this attempt was interrupted before it answered, and this is the conversation it was asked in.",
    "",
    "Answer this attempt now with what you changed and why.",
    "",
  ];
  return lines.join("\n");
}

/** The change one attempt's conversation is opened, or reopened, with. */
function attemptChange(setup: WorkerSetup, task: AttemptTask): AgentChange {
  return {
    model: setup.model,
    tools: createWorkerTools(scopeOf(setup, task), task.check),
    instructions: WORKER_INSTRUCTIONS,
    cwd: setup.workspace,
  };
}

/**
 * Run one attempt: open a conversation of its own, ask it the artifacts, and
 * report the answer with the conversation it was answered in.
 *
 * Nothing outlives the call but its result, so a retry cannot inherit the
 * refused attempt's conversation: a fresh attempt opens a fresh one, and the
 * only thing it carries over is the artifacts it is handed.
 */
export async function runAttempt(
  driver: AttemptDriver,
  setup: WorkerSetup,
  task: AttemptTask,
): Promise<AttemptResult> {
  const conversation = await driver.open(attemptChange(setup, task));
  const answer = await conversation.ask(attemptPrompt(task));
  return { attempt: task.policy.attempt, conversation: conversation.id, answer };
}

/**
 * Continue one admitted attempt in the conversation it was asked in: reopen that
 * conversation and ask the follow-up there.
 *
 * The answer comes back with the conversation it was answered in, which is the
 * one the attempt was admitted with, so a caller records one conversation for the
 * attempt and not two. The reopen itself is handed in, so a caller that decided
 * how the attempt is continued cannot have it start a fresh conversation instead.
 */
export async function resumeAttempt(
  reopen: AttemptReopener,
  setup: WorkerSetup,
  task: AttemptTask,
  conversation: string,
): Promise<AttemptResult> {
  const reopened = await reopen(conversation, attemptChange(setup, task));
  const answer = await reopened.ask(resumePrompt(task.policy));
  return { attempt: task.policy.attempt, conversation: reopened.id, answer };
}

// --- Behaviour 3: the tool surface a worker can be given ---

/**
 * The closed surface of the worker: read a file, write a file, edit a file.
 * Nothing else. No shell, no code execution, no MCP server, no subagent: each of
 * those is a way out of the workspace or a second model, and neither belongs to
 * an attempt that is judged on a diff.
 */
export const WORKER_TOOL_NAMES = ["read", "write", "edit"] as const;

/** One name of the closed surface. */
export type WorkerToolName = (typeof WORKER_TOOL_NAMES)[number];

/**
 * The closed list of the worker's check tools, sister to `WORKER_TOOL_NAMES`:
 * the only tools of the surface that execute anything, and only the check the
 * ticket approved.
 */
export const WORKER_CHECK_TOOL_NAMES = ["run_check"] as const;

/** One name of the check surface. */
export type WorkerCheckToolName = (typeof WORKER_CHECK_TOOL_NAMES)[number];

/** The name the ticket's check is run through. */
const CHECK_TOOL_NAME: WorkerCheckToolName = "run_check";

/** The name of the extension the worker's tools are installed as. */
export const WORKER_EXTENSION = "atelier-worker";

/** The standing instruction of the worker: its job, and nothing about one attempt. */
export const WORKER_INSTRUCTIONS =
  "You are implementing one approved ticket inside one workspace. \n" +
  "Change only the approved paths, and only through the read, write and edit tools.\n" +
  "You may run the ticket's check through the run_check tool, and that tool runs nothing else: there is no shell, no code execution and no other agent.\n" +
  "The objective checks run outside this conversation; you cannot pass or fail them yourself.";

/**
 * What one attempt is approved for: where the workspace is, and the entries each
 * access names. It is what `createWorkerTools` builds the two scopes from.
 */
export interface WorkerScope {
  /** The workspace root, canonical: nothing outside it is reachable. */
  readonly workspace: string;
  /** The entries the attempt may read, workspace-relative. */
  readonly readablePaths: readonly string[];
  /** The entries the attempt may write and edit, workspace-relative. */
  readonly writablePaths: readonly string[];
}

/** The workspace and the entries a scope of one access is built from. */
export interface ScopeInput {
  /** The workspace root, canonical: nothing outside it is reachable. */
  readonly workspace: string;
  /** The entries this access names, workspace-relative. */
  readonly entries: readonly string[];
}

/**
 * The mark a read scope carries: a symbol only this module holds, used as a
 * property key, so no other module can present an object as a read scope.
 */
const READABLE: unique symbol = Symbol("atelier.readScope");

/**
 * The mark a write scope carries, in its own right: a scope of one access is
 * never accepted where the other belongs.
 */
const WRITABLE: unique symbol = Symbol("atelier.writeScope");

/**
 * What one attempt may read: each entry is the subtree it names, so a directory
 * an approved area names is the whole area below it, at any depth.
 */
export interface ReadScope extends ScopeInput {
  readonly [READABLE]: true;
}

/**
 * What one attempt may write and edit: each entry is the file it names, and
 * nothing below it. The diff is bounded per file, so a directory entry that
 * granted a subtree would turn the approval of one file into the approval of
 * every file beside it.
 */
export interface WriteScope extends ScopeInput {
  readonly [WRITABLE]: true;
}

/** The scope an attempt reads with: each entry is the subtree it names. */
export function readScope(input: ScopeInput): ReadScope {
  return { [READABLE]: true, workspace: input.workspace, entries: [...input.entries] };
}

/** The scope an attempt writes with: each entry is the file it names. */
export function writeScope(input: ScopeInput): WriteScope {
  return { [WRITABLE]: true, workspace: input.workspace, entries: [...input.entries] };
}

/**
 * Whether a workspace-relative name is an entry itself, or lies below it at a
 * segment boundary. This is the one rule that decides membership: `src/foobar`
 * is not inside `src/foo`, however much of its text `src/foo` is.
 */
export function holdsEntry(name: string, entry: string): boolean {
  return name === entry || name.startsWith(`${entry}/`);
}

/**
 * The tools of the worker surface, in the order the model is offered them: the
 * three file tools, and the ticket's check when the surface has one to run.
 */
export function createWorkerTools(
  scope: WorkerScope,
  check?: WorkerCheck,
): readonly ToolRegistration[] {
  const readable = readScope({ workspace: scope.workspace, entries: scope.readablePaths });
  const writable = writeScope({ workspace: scope.workspace, entries: scope.writablePaths });
  const files = [
    guardedTool(createReadTool(), "read", readable),
    guardedTool(createWriteTool(), "write", writable),
    guardedTool(createEditTool(), "write", writable),
  ];
  return check === undefined ? files : [...files, checkTool(check)];
}

/**
 * The parameter object of the check tool: a closed object holding one optional
 * argv, so the model says which check it means instead of what to execute.
 */
const CHECK_TOOL_PARAMETERS = {
  type: "object",
  properties: {
    argv: {
      type: "array",
      items: { type: "string" },
      description:
        "The approved check's argv, when you say which check you run; omit it to run the ticket's check",
    },
  },
  additionalProperties: false,
} as const;

/** The description the check tool is offered with. */
const CHECK_TOOL_DESCRIPTION =
  "Run the check the ticket approved, and nothing else: no other command, no shell, no other agent. " +
  "Its receipt is recorded beside the attempt.";

/**
 * The tool that runs the ticket's check: it runs the approved check and records
 * the receipt of that run, and a call naming another argv is refused before
 * anything runs.
 */
function checkTool(check: WorkerCheck): ToolRegistration {
  return defineTool({
    name: CHECK_TOOL_NAME,
    description: CHECK_TOOL_DESCRIPTION,
    parameters: CHECK_TOOL_PARAMETERS,
    execute: async (args) => {
      const named = requestedArgv(args);
      if (named !== undefined && !sameArgv(named, check.check.argv)) {
        throw new WorkerRefused(
          "TOOL_REFUSED",
          `run_check runs the ticket's approved check (${check.check.argv.join(" ")}) and nothing else: ${named.join(" ")} is not it`,
        );
      }
      const receipt = await check.run();
      await check.record(receipt);
      return { output: [{ type: "text", text: receiptText(receipt) }] };
    },
  });
}

/** The argv a call named for the check, or undefined when it named none. */
function requestedArgv(args: unknown): readonly string[] | undefined {
  const named = (args as { readonly argv?: readonly string[] }).argv;
  return Array.isArray(named) ? named : undefined;
}

/** Whether two argv vectors name the same command, element for element. */
function sameArgv(left: readonly string[], right: readonly string[]): boolean {
  return (
    left.length === right.length &&
    left.every((element, index) => element === right[index])
  );
}

/** The receipt as one tool result: how the check ended, and what it printed. */
function receiptText(receipt: CheckReceipt): string {
  return [
    `check: ${receipt.argv.join(" ")} from ${receipt.cwd}`,
    `outcome: ${outcomeText(receipt.outcome)}`,
    `exit code: ${receipt.outcome.kind === "exit" ? String(receipt.outcome.code) : "none"}`,
    `stdout: ${receipt.stdout}`,
    `stderr: ${receipt.stderr}`,
  ].join("\n");
}

/** How a check ended, in the words the model reads. */
function outcomeText(outcome: CheckReceipt["outcome"]): string {
  switch (outcome.kind) {
    case "exit":
      return `exit ${outcome.code}`;
    case "timeout":
      return "timeout";
    case "spawn_error":
      return `spawn error: ${outcome.message}`;
  }
}

/** One path a tool was handed, admitted as the canonical absolute path it may act on. */
type PathAdmission = (
  path: string,
  env: ExecutionEnv,
  context: ExecutionContext,
) => Promise<Result<string>>;

/** The admission a read tool is bound to: the subtree each entry of its scope names. */
function readAdmission(scope: ScopeInput): PathAdmission {
  const readable = readScope(scope);
  return (path, env, context) => resolveReadPath({ scope: readable, path, env, context });
}

/** The admission a write tool is bound to: the file each entry of its scope names. */
function writeAdmission(scope: ScopeInput): PathAdmission {
  const writable = writeScope(scope);
  return (path, env, context) => resolveWritePath({ scope: writable, path, env, context });
}

/**
 * The path a call may act on, or the refusal it gets instead.
 *
 * Each tool asks this before it delegates, so the durable tool underneath only
 * ever receives a canonical path inside the workspace: the policy is not a
 * description of what the worker promises, it is the only way in.
 */
async function approvedPath(
  admission: PathAdmission,
  api: ToolExecutionApi,
  context: ExecutionContext,
  path: string,
): Promise<string> {
  const env = api.env;
  if (env === undefined) {
    throw new WorkerRefused(
      "TOOL_ENV_MISSING",
      "the worker's tools have no environment, so there is no workspace to stay inside",
    );
  }
  const resolved = await admission(path, env, context);
  if (resolved.ok) return resolved.value;
  const first = resolved.error[0];
  throw new WorkerRefused(
    first?.code ?? "DIFF_OUTSIDE_PATHS",
    first?.detail ?? `${path} cannot be resolved inside the workspace`,
  );
}

/**
 * One tool of the surface: the durable tool itself, with the attempt's path
 * policy in front of it and nothing else changed. Its name, its description and
 * its argument schema stay the durable tool's, so the model is offered a file
 * tool it already knows how to call.
 *
 * The access a tool is guarded by decides the scope it accepts, so a write tool
 * cannot be handed what an attempt may read.
 */
export function guardedTool<TBase extends ToolRegistration>(
  base: TBase,
  access: "read",
  scope: ReadScope,
): ToolRegistration;
export function guardedTool<TBase extends ToolRegistration>(
  base: TBase,
  access: "write",
  scope: WriteScope,
): ToolRegistration;
export function guardedTool(
  base: ToolRegistration,
  access: "read" | "write",
  scope: ScopeInput,
): ToolRegistration {
  const admission = access === "read" ? readAdmission(scope) : writeAdmission(scope);
  return defineTool({
    name: base.name,
    description: base.description,
    parameters: base.parameters,
    execute: async (args, api, context) => {
      const { path } = args as { path: string };
      const approved = await approvedPath(admission, api, context, path);
      return base.execute(Object.assign({}, args, { path: approved }), api, context);
    },
  });
}

/**
 * Install the worker's tools, and nothing but them.
 *
 * The surface is checked against the closed set before anything is installed, so
 * a candidate that reaches for the shell, for code execution, for an MCP server
 * or for a subagent is refused with TOOL_REFUSED: this build has no capability
 * to declare for such a tool, so it cannot be part of an attempt. A partial
 * surface is refused the same way, because a worker missing its editor would be
 * told to change files with tools it was never given, and so is a surface that
 * names one tool twice, because it offers nothing the closed set does not. The
 * closed set is the three file tools always, plus the check tool when the
 * surface offers one: a surface that runs no check is complete without it. Each
 * refusal is a capability this build cannot hand over, not a schema it cannot
 * read. A refusal installs nothing.
 */
export function installWorkerSurface(
  registry: Registry,
  candidates: readonly ToolRegistration[],
): Result<readonly ToolRegistration[]> {
  const closed: ReadonlySet<string> = new Set<string>([
    ...WORKER_TOOL_NAMES,
    ...WORKER_CHECK_TOOL_NAMES,
  ]);
  const names = candidates.map((candidate) => candidate.name);
  const error: ValidationError[] = [];
  for (const name of names) {
    if (!closed.has(name)) {
      error.push({
        code: "TOOL_REFUSED",
        detail: `${name} is not part of the worker's surface, which is ${WORKER_TOOL_NAMES.join(", ")} and, when the ticket has a check, ${WORKER_CHECK_TOOL_NAMES.join(", ")}`,
      });
    }
  }
  for (const required of WORKER_TOOL_NAMES) {
    if (!names.includes(required)) {
      error.push({
        code: "TOOL_REFUSED",
        detail: `the worker's surface is missing ${required}`,
      });
    }
  }
  if (new Set(names).size !== names.length) {
    error.push({
      code: "TOOL_REFUSED",
      detail: `the worker's surface names a tool twice: ${names.join(", ")}`,
    });
  }
  if (error.length > 0) return { ok: false, error };
  registry.install(defineExtension({ name: WORKER_EXTENSION, tools: candidates }));
  return { ok: true, value: candidates };
}

/** The scope one attempt runs in, taken from its admitted policy. */
function scopeOf(setup: WorkerSetup, task: AttemptTask): WorkerScope {
  return {
    workspace: setup.workspace,
    readablePaths: task.policy.readablePaths,
    writablePaths: task.policy.writablePaths,
  };
}

// --- Behaviour 4: the path policy the tool layer applies ---

/**
 * A refusal the worker raises: a domain rejection from the closed vocabulary, so
 * the receipt records why the path was refused instead of reporting a bare
 * failure. The tool layer throws it, which is how a tool call ends as an error
 * result the model reads, and how the attempt stays where it was.
 */
export class WorkerRefused extends Error {
  readonly code: DomainRejectionCode;

  constructor(code: DomainRejectionCode, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "WorkerRefused";
    this.code = code;
  }
}

/** The cancellation context the durable environment's calls take. */
export type ExecutionContext = Parameters<ExecutionEnv["canonicalPath"]>[1];

/** One read the tool layer resolves: the entries it may act on, and one path. */
export interface ReadPathQuery {
  /** What the attempt may read, and where the workspace is. */
  readonly scope: ReadScope;
  /** The path exactly as the tool received it. */
  readonly path: string;
  /** The environment the conversation touches files through. */
  readonly env: ExecutionEnv;
  readonly context: ExecutionContext;
}

/** One write the tool layer resolves: the entries it may act on, and one path. */
export interface WritePathQuery {
  /** What the attempt may write, and where the workspace is. */
  readonly scope: WriteScope;
  /** The path exactly as the tool received it. */
  readonly path: string;
  /** The environment the conversation touches files through. */
  readonly env: ExecutionEnv;
  readonly context: ExecutionContext;
}

/** One path to resolve, and everything a resolution reads besides the entries. */
interface Resolution {
  /** The workspace root, canonical: nothing outside it is reachable. */
  readonly scope: { readonly workspace: string };
  /** The path exactly as the tool received it. */
  readonly path: string;
  /** The environment the conversation touches files through. */
  readonly env: ExecutionEnv;
  readonly context: ExecutionContext;
}

/** Segments no attempt passes through, whatever the ticket approved. */
const RESERVED_SEGMENTS: readonly string[] = [".git", ".runs"];

/**
 * Resolve the path a read was given into the canonical absolute path it may act
 * on, or refuse it.
 *
 * A read scope's entries are the subtrees they name: a file below an entry is
 * readable at any depth, and a name the entry is only a prefix of is not.
 */
export async function resolveReadPath(query: ReadPathQuery): Promise<Result<string>> {
  return resolvePath(query, (inside) =>
    readRefusal(query.scope.entries, query.path, inside),
  );
}

/**
 * Resolve the path a write was given, or refuse it. A write scope's entries are
 * exact: the file an entry names is writable, and nothing below it is.
 */
export async function resolveWritePath(query: WritePathQuery): Promise<Result<string>> {
  return resolvePath(query, (inside) =>
    writeRefusal(query.scope.entries, query.path, inside),
  );
}

/**
 * The one resolution both accesses run. The policy runs in the tool layer, before
 * any tool touches the file system, so nothing the model can name reaches a read,
 * a write or an edit unfiltered. A path is accepted only when all of this holds:
 *
 * - it is written relative to the workspace, with no parent segment, no reserved
 *   segment and no drive or backslash form, because an approved entry is a
 *   workspace-relative name and an absolute path is not one;
 * - what it resolves to, symbolic links included, is still inside the workspace;
 * - the name it resolves to is one `admit` finds no refusal for.
 */
async function resolvePath(
  query: Resolution,
  admit: (inside: string) => readonly ValidationError[],
): Promise<Result<string>> {
  const written = writtenPath(query.path);
  if (!written.ok) return written;
  const root = await query.env.canonicalPath(query.scope.workspace, query.context);
  if (!root.ok) {
    return pathRefused(
      `the workspace ${query.scope.workspace} cannot be resolved (${root.error.code})`,
    );
  }
  const canonical = await canonicalPathOf(root.value, written.value, query);
  if (!canonical.ok) return canonical;
  const inside = workspaceRelative(root.value, canonical.value);
  if (inside === null) {
    return pathRefused(
      `${query.path} resolves outside the workspace ${root.value}`,
    );
  }
  const segments = inside.split("/");
  const reserved = RESERVED_SEGMENTS.find((segment) => segments.includes(segment));
  if (reserved !== undefined) {
    return pathRefused(
      `${query.path} resolves into ${inside}, and ${reserved} is never part of an attempt`,
    );
  }
  const refused = admit(inside);
  if (refused.length > 0) return { ok: false, error: [...refused] };
  return { ok: true, value: canonical.value };
}

/**
 * The refusal a read earns: no entry of its scope is the name it resolves to, or
 * holds it. It names both the path as written and the name it resolves to,
 * because a link can put a different entry behind the written one, and where it
 * lands is what was refused.
 */
function readRefusal(
  entries: readonly string[],
  path: string,
  inside: string,
): readonly ValidationError[] {
  if (entries.some((entry) => holdsEntry(inside, entry))) return [];
  const approved = entries.length === 0 ? "none" : entries.join(", ");
  return [
    {
      code: "DIFF_OUTSIDE_PATHS",
      detail: `${path}: ${inside} is outside the entries this attempt may read (${approved})`,
    },
  ];
}

/**
 * The refusal a write earns: the name it resolves to is not one of the entries
 * exactly, judged by the guard the diff itself is judged by.
 */
function writeRefusal(
  entries: readonly string[],
  path: string,
  inside: string,
): readonly ValidationError[] {
  const policy = evaluatePathPolicy({
    allowedPaths: entries,
    contextPaths: [],
    changedFiles: [inside],
  });
  if (policy.ok) return [];
  return policy.error.map((error) => ({
    code: error.code,
    detail: `${path}: ${error.detail}`,
  }));
}

/**
 * The workspace-relative segments a tool path names, or the refusal its written
 * form earns on its own, before the file system is consulted at all.
 */
function writtenPath(path: string): Result<string[]> {
  if (path.length === 0) return pathRefused("a tool path cannot be empty");
  if (path.startsWith("/") || /^[A-Za-z]:[\\/]/.test(path)) {
    return pathRefused(
      `${path} is absolute, and an attempt names its entries relative to the workspace`,
    );
  }
  if (path.includes("\\")) {
    return pathRefused(
      `${path} uses a backslash separator, which no approved entry has`,
    );
  }
  const segments = path
    .split("/")
    .filter((segment) => segment.length > 0 && segment !== ".");
  if (segments.length === 0) return pathRefused(`${path} names no entry`);
  for (const segment of segments) {
    if (segment === "..") {
      return pathRefused(`${path} steps out of the workspace with ..`);
    }
    if (RESERVED_SEGMENTS.includes(segment)) {
      return pathRefused(
        `${path} reaches into ${segment}, which is never part of an attempt`,
      );
    }
  }
  return { ok: true, value: segments };
}

/**
 * The canonical absolute path of `segments` below `root`: every component that
 * exists is resolved through the environment, so a symbolic link is followed and
 * reported where it lands. The first component that does not exist ends the
 * walk, because nothing below it can be a link yet: a write creates the rest.
 */
async function canonicalPathOf(
  root: string,
  segments: readonly string[],
  query: Resolution,
): Promise<Result<string>> {
  let current = root;
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index] ?? "";
    const candidate = join(current, segment);
    const exists = await query.env.exists(candidate, query.context);
    if (!exists.ok) {
      return pathRefused(
        `${query.path}: ${candidate} cannot be inspected (${exists.error.code})`,
      );
    }
    if (!exists.value) {
      return { ok: true, value: join(candidate, ...segments.slice(index + 1)) };
    }
    const canonical = await query.env.canonicalPath(candidate, query.context);
    if (!canonical.ok) {
      return pathRefused(
        `${query.path}: ${candidate} cannot be resolved (${canonical.error.code})`,
      );
    }
    current = canonical.value;
    if (workspaceRelative(root, current) === null) {
      return pathRefused(
        `${query.path} leaves the workspace ${root} through ${current}`,
      );
    }
  }
  return { ok: true, value: current };
}

/**
 * `candidate` as a workspace-relative name, or null when it is not below
 * `root`.
 */
function workspaceRelative(root: string, candidate: string): string | null {
  const fromRoot = relative(root, candidate);
  if (fromRoot.length === 0) return "";
  if (fromRoot === ".." || fromRoot.startsWith(`..${sep}`) || isAbsolute(fromRoot)) {
    return null;
  }
  return fromRoot.split(sep).join("/");
}

/** A refusal the policy reports: a domain rejection naming the offending path. */
function pathRefused(detail: string): Result<never> {
  return { ok: false, error: [{ code: "DIFF_OUTSIDE_PATHS", detail }] };
}
