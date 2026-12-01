/**
 * The seat adapter: the instructions one seat runs with, and the pair it runs on.
 *
 * Every seat the pipeline staffs is configured the same way, and this module is
 * where that is decided once: the instructions are the body of an AGENT.md
 * document, and the model is a provider and a model identifier read from two
 * environment variables named after the seat. Both are decided from arguments and
 * from nothing else, so a seat carries no provider, no model and no account of
 * its own.
 */

import { defineExtension, defineTool } from "@earendil-works/pi-durable";
import type {
  ModelRef,
  Registry,
  ToolExecutionApi,
  ToolRegistration,
} from "@earendil-works/pi-durable";
import type { ExecutionEnv, FileInfo } from "@earendil-works/pi-durable/env";
import { createEditTool, createReadTool, createWriteTool } from "@earendil-works/pi-durable/tools";
import { isAbsolute, join, relative, sep } from "node:path";

import { WorkerRefused, guardedTool, holdsEntry, readScope, resolveReadPath, writeScope } from "./agents.ts";
import type { ExecutionContext, ModelLibrary, ReadScope } from "./agents.ts";
import type { Result, ValidationError } from "./schema.ts";

/** The delimiter that opens and closes a document's frontmatter block. */
const FRONTMATTER_DELIMITER = "---";

/**
 * The instructions a seat runs with: the body of its AGENT.md document, which is
 * what follows the frontmatter block that declares the seat.
 */
export function loadSeatPrompt(raw: string): Result<string> {
  const lines = raw.split("\n");
  if (lines[0]?.trim() !== FRONTMATTER_DELIMITER) {
    return { ok: true, value: raw.trim() };
  }
  const closing = lines.findIndex(
    (line, index) => index > 0 && line.trim() === FRONTMATTER_DELIMITER,
  );
  if (closing === -1) {
    return {
      ok: false,
      error: [
        {
          code: "SCHEMA_UNSUPPORTED",
          detail:
            "the seat prompt has an unterminated frontmatter block, so where its body starts cannot be located",
        },
      ],
    };
  }
  return { ok: true, value: lines.slice(closing + 1).join("\n").trim() };
}

// --- The pair a seat runs on ---

/**
 * The pair one seat runs with, read from the two variables named after the seat
 * itself. Both halves are required, and a pair the model client does not hold is
 * refused: no default is chosen and no other pair is substituted.
 */
export function resolveSeatModel(
  environment: Readonly<Record<string, string | undefined>>,
  library: ModelLibrary,
  seat: string,
): Result<ModelRef> {
  const providerVariable = `${seat}_PROVIDER`;
  const modelVariable = `${seat}_MODEL`;
  const provider = readVariable(environment, providerVariable);
  const modelId = readVariable(environment, modelVariable);
  const missing = [
    provider === undefined ? providerVariable : null,
    modelId === undefined ? modelVariable : null,
  ].filter((name): name is string => name !== null);
  if (provider === undefined || modelId === undefined) {
    return unavailable(
      `the seat ${seat} has no model configured: ${missing.join(" and ")} ${missing.length === 1 ? "is" : "are"} unset, and no default is chosen`,
    );
  }
  if (library.getModel(provider, modelId) === undefined) {
    return unavailable(
      `the model client holds no ${provider}/${modelId} for the seat ${seat}, and no other pair is substituted`,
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

/** The refusal a seat without a usable model ends with. */
function unavailable(detail: string): Result<never> {
  return { ok: false, error: [{ code: "MODEL_UNAVAILABLE", detail }] };
}

// --- The closed surface of a seat, and the searches the machine builds itself ---

/**
 * The closed surface of a seat: read a file, write a file, edit a file, and the
 * three searches the machine builds. Nothing else. No shell, no image reader and
 * no environment: the closed set is this machine's decision, and a seat is
 * offered all of it or none of it.
 *
 * A seat that may not change the workspace is made read-only by its scope, which
 * is `writablePaths: []`, and never by a smaller surface: the same surface is
 * installed for every seat, and what it may touch lives in the policy the tools
 * apply.
 */
export const SEAT_TOOL_NAMES = ["read", "write", "edit", "grep", "find", "ls"] as const;

/** One name of the closed surface. */
export type SeatToolName = (typeof SEAT_TOOL_NAMES)[number];

/**
 * The closed list of answer tools: the tools a seat may answer through, one of
 * them per seat, sister to SEAT_TOOL_NAMES.
 *
 * The six are offered to every seat. An answer tool is offered only by the call
 * that declares one, and only from this list: a step adds its name here when that
 * step needs it, so no free string can name a tool this build has not decided a
 * seat may be offered.
 */
export const SEAT_ANSWER_TOOL_NAMES = ["derive_ticket", "report_review"] as const;

/** One name of the closed answer list. */
export type SeatAnswerToolName = (typeof SEAT_ANSWER_TOOL_NAMES)[number];

/** The name of the extension a seat's tools are installed as. */
export const SEAT_EXTENSION = "atelier-seat";

/**
 * The registrations `createSeatTools` built, by identity. A seat surface holds
 * these six, and the answer tool beside them only when its call declares one.
 */
const BOUND_TO_SEAT: WeakSet<ToolRegistration> = new WeakSet();

/**
 * Install the seat's tools, and nothing but them.
 *
 * The surface is checked against the closed set before anything is installed, so
 * a candidate that reaches for the shell, for an image reader or for the
 * environment is refused with TOOL_REFUSED: this build has no capability to
 * declare for such a tool, so it cannot be part of a seat. A partial surface is
 * refused the same way, because a seat missing one of its searches would be told
 * to reach the workspace with a tool it was never given, and so is a surface that
 * names one tool twice, because it offers nothing the closed set does not. Each
 * of those is a capability this build cannot hand over, not a schema it cannot
 * read. A refusal installs nothing.
 *
 * A candidate of the closed surface this build did not build itself is refused as
 * well, because only `createSeatTools` puts the seat's path policy in front of a
 * file tool: a registration assembled by hand is a tool nothing bounds, whatever
 * its name says.
 *
 * A call may declare the one answer tool its seat replies through, and only from
 * the closed answer list: the tool joins the surface after the six, never in their
 * place, and only when the call that opens the seat declares it. A name outside
 * the list is refused like any other capability this build does not decide a seat
 * may be offered, and so is a declaration the surface does not answer.
 */
export function installSeatSurface(
  registry: Registry,
  candidates: readonly ToolRegistration[],
  answerTool?: SeatAnswerToolName,
): Result<readonly ToolRegistration[]> {
  const closed: ReadonlySet<string> = new Set(SEAT_TOOL_NAMES);
  const answers: ReadonlySet<string> = new Set(SEAT_ANSWER_TOOL_NAMES);
  const names = candidates.map((candidate) => candidate.name);
  const error: ValidationError[] = [];
  if (answerTool !== undefined && !answers.has(answerTool)) {
    error.push({
      code: "TOOL_REFUSED",
      detail: `${answerTool} is not an answer tool a seat may be offered, which is ${SEAT_ANSWER_TOOL_NAMES.join(", ")}`,
    });
  }
  for (const name of names) {
    if (!closed.has(name) && name !== answerTool) {
      error.push({
        code: "TOOL_REFUSED",
        detail: `${name} is not part of a seat's surface, which is ${SEAT_TOOL_NAMES.join(", ")}`,
      });
    }
  }
  for (const candidate of candidates) {
    if (closed.has(candidate.name) && !BOUND_TO_SEAT.has(candidate)) {
      error.push({
        code: "TOOL_REFUSED",
        detail: `${candidate.name} was not built by createSeatTools, so nothing bounds it to the entries the seat may read`,
      });
    }
  }
  for (const required of SEAT_TOOL_NAMES) {
    if (!names.includes(required)) {
      error.push({
        code: "TOOL_REFUSED",
        detail: `a seat's surface is missing ${required}`,
      });
    }
  }
  if (answerTool !== undefined && !names.includes(answerTool)) {
    error.push({
      code: "TOOL_REFUSED",
      detail: `the seat's surface does not offer the answer tool it declares: ${answerTool}`,
    });
  }
  if (new Set(names).size !== names.length) {
    error.push({
      code: "TOOL_REFUSED",
      detail: `a seat's surface names a tool twice: ${names.join(", ")}`,
    });
  }
  if (error.length > 0) return { ok: false, error };
  registry.install(defineExtension({ name: SEAT_EXTENSION, tools: candidates }));
  return { ok: true, value: candidates };
}

/**
 * What a seat may read, and where: the workspace root, and the entries the
 * attempt policy approved. There is no writable entry here, because a seat writes
 * nothing: the write and edit tools are built over an empty write scope, so a
 * seat's call cannot write anywhere, whatever path it names.
 */
export interface SeatReadScope {
  /** The workspace root, canonical: nothing outside it is reachable. */
  readonly workspace: string;
  /** The entries the seat may read, workspace-relative. */
  readonly readablePaths: readonly string[];
}

/** The bounds one search may not cross, and the words it says it reached. */
export const SEAT_SEARCH_LIMITS = {
  /** The most files one walk reaches. */
  files: 200,
  /** The most lines one result reports. */
  lines: 100,
  /** The most UTF-8 bytes one result keeps. */
  bytes: 8_192,
} as const;

/** The parameters of a search that names the entry it searches and nothing else. */
const PATH_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  required: ["path"],
  properties: { path: { type: "string", minLength: 1 } },
} as const;

/** The parameters of a search that names the entry and the literal pattern to look for. */
const PATTERN_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  required: ["path", "pattern"],
  properties: {
    path: { type: "string", minLength: 1 },
    pattern: { type: "string", minLength: 1 },
  },
} as const;

/**
 * The tools of the seat's search surface, in the order the model is offered them.
 *
 * The machine builds these three itself, because the durable package publishes no
 * search tool. Each one walks only the entries the seat may read, so a pattern
 * cannot be pointed at the rest of the workspace, at the store, or past the
 * workspace at all.
 */
export function createSearchTools(scope: SeatReadScope): readonly ToolRegistration[] {
  return searchesOf(readScope({ workspace: scope.workspace, entries: scope.readablePaths }));
}

/**
 * The three searches over one read scope. A search applies the rule the read tool
 * applies, so what it walks is what the seat may open.
 */
function searchesOf(readable: ReadScope): readonly ToolRegistration[] {
  return [grepTool(readable), findTool(readable), lsTool(readable)];
}

/**
 * The tools every seat is offered, in the order the model is offered them: the
 * three durable file tools, and the three searches the machine builds for the
 * entries the seat may read. Each file tool is built through `guardedTool`, so the
 * seat's policy resolves its path before the tool sees one, and the six this
 * function returns are the only registrations a seat surface may hold.
 *
 * The names and the order are `SEAT_TOOL_NAMES`, so a caller that opens a seat
 * offers the closed surface by building it here instead of assembling the six
 * itself and hoping the two lists agree.
 */
export function createSeatTools(scope: SeatReadScope): readonly ToolRegistration[] {
  const readable = readScope({ workspace: scope.workspace, entries: scope.readablePaths });
  const unwritable = writeScope({ workspace: scope.workspace, entries: [] });
  const surface: readonly ToolRegistration[] = [
    guardedTool(createReadTool(), "read", readable),
    guardedTool(createWriteTool(), "write", unwritable),
    guardedTool(createEditTool(), "write", unwritable),
    ...searchesOf(readable),
  ];
  for (const tool of surface) BOUND_TO_SEAT.add(tool);
  return surface;
}

/** One search, resolved before a single file is read. */
interface Search {
  readonly scope: ReadScope;
  readonly env: ExecutionEnv;
  readonly context: ExecutionContext;
  /** The canonical workspace root, which no reported path leaves. */
  readonly root: string;
  /** The entry the search starts at, workspace-relative and canonical. */
  readonly start: string;
  /** The absolute form of `start`. */
  readonly absolute: string;
}

/** One file a walk reached, under the name it is reported by. */
interface ReachedFile {
  readonly name: string;
  readonly absolute: string;
}

/** What one walk reached, and the bound that ended it when one did. */
interface Walk {
  readonly files: readonly ReachedFile[];
  readonly stopped: string | null;
}

/** The tool that reports one line per match of a literal substring. */
function grepTool(scope: ReadScope): ToolRegistration {
  return defineTool({
    name: "grep",
    description:
      "Search the files under one entry this seat may read for a literal substring (not a regular expression), reporting one line per match as <path>:<line number>: <line>.",
    parameters: PATTERN_PARAMETERS,
    execute: async (args, api, context) => {
      const { path, pattern } = args as { path: string; pattern: string };
      const search = await searchOf(scope, api, context, path);
      const walk = await reachableFiles(search);
      const text = await bounded(grepLines(search, walk.files, pattern), walk.stopped);
      return { output: [{ type: "text", text }] };
    },
  });
}

/** The tool that reports the paths of an entry whose name holds a literal substring. */
function findTool(scope: ReadScope): ToolRegistration {
  return defineTool({
    name: "find",
    description:
      "List the files under one entry this seat may read whose workspace-relative path holds a literal substring (not a regular expression), one path per line.",
    parameters: PATTERN_PARAMETERS,
    execute: async (args, api, context) => {
      const { path, pattern } = args as { path: string; pattern: string };
      const search = await searchOf(scope, api, context, path);
      const walk = await reachableFiles(search);
      const text = await bounded(findPaths(walk.files, pattern), walk.stopped);
      return { output: [{ type: "text", text }] };
    },
  });
}

/** The tool that reports what one entry holds directly, and nothing below it. */
function lsTool(scope: ReadScope): ToolRegistration {
  return defineTool({
    name: "ls",
    description:
      "List the entries directly under one entry this seat may read, sorted, with a trailing slash on a directory. A path that names a file lists that file.",
    parameters: PATH_PARAMETERS,
    execute: async (args, api, context) => {
      const { path } = args as { path: string };
      const search = await searchOf(scope, api, context, path);
      const text = await bounded(lsEntries(search), null);
      return { output: [{ type: "text", text }] };
    },
  });
}

/**
 * The path a search may start at, or the refusal it gets instead.
 *
 * The argument goes through the same policy the read tool applies, so an absolute
 * path, a `..` escape, a reserved segment and an entry nobody approved are
 * refused before the walk touches the file system. The workspace root is
 * resolved here as well, because every child the walk reaches is checked against
 * it and a reported path has to be named relative to it.
 */
async function searchOf(
  scope: ReadScope,
  api: ToolExecutionApi,
  context: ExecutionContext,
  path: string,
): Promise<Search> {
  const env = api.env;
  if (env === undefined) {
    throw new WorkerRefused(
      "TOOL_ENV_MISSING",
      "the seat's search tools have no environment, so there is no workspace to search inside",
    );
  }
  const resolved = await resolveReadPath({ scope, path, env, context });
  if (!resolved.ok) {
    const first = resolved.error[0];
    throw new WorkerRefused(
      first?.code ?? "DIFF_OUTSIDE_PATHS",
      first?.detail ?? `${path} is outside the entries the seat may read`,
    );
  }
  const root = await env.canonicalPath(scope.workspace, context);
  if (!root.ok) {
    throw new WorkerRefused(
      "DIFF_OUTSIDE_PATHS",
      `the workspace ${scope.workspace} cannot be resolved (${root.error.code})`,
    );
  }
  const start = insideName(root.value, resolved.value);
  if (start === null) {
    throw new WorkerRefused(
      "DIFF_OUTSIDE_PATHS",
      `${path} resolves outside the workspace ${root.value}`,
    );
  }
  return { scope, env, context, root: root.value, start, absolute: resolved.value };
}

/**
 * Every file one search may report, and the bound that ended the walk.
 *
 * An entry is the subtree it names, so the walk below it applies that rule to
 * every child: a child is kept only when its canonical name is still inside an
 * approved entry, at a segment boundary, and inside the workspace once every link
 * is resolved. A child that fails either is skipped and never read, so a link
 * below an entry cannot carry a search out of it.
 */
async function reachableFiles(search: Search): Promise<Walk> {
  const files: ReachedFile[] = [];
  const seen: Set<string> = new Set();
  let stopped: string | null = null;
  const visit = async (reached: ReachedFile): Promise<void> => {
    if (stopped !== null || seen.has(reached.name)) return;
    seen.add(reached.name);
    if (files.length >= SEAT_SEARCH_LIMITS.files) {
      stopped = `a search reads at most ${SEAT_SEARCH_LIMITS.files} files`;
      return;
    }
    const info = await search.env.fileInfo(reached.absolute, search.context);
    if (!info.ok) return;
    if (info.value.kind !== "directory") {
      files.push(reached);
      return;
    }
    const listed = await search.env.listDir(reached.absolute, search.context);
    if (!listed.ok) return;
    for (const child of sortedByName(listed.value)) {
      const walked = await childOf(search, reached, child.name);
      if (walked !== null) await visit(walked);
      if (stopped !== null) return;
    }
  };
  await visit({ name: search.start, absolute: search.absolute });
  files.sort((left, right) => byName(left.name, right.name));
  return { files, stopped };
}

/**
 * The child of one reached entry a search may go on with, or null when the scope
 * does not hold it.
 *
 * Both conditions are read on the canonical name, because that is what the policy
 * and the workspace containment are about: a name as written is not enough when a
 * link can put a different file behind it.
 */
async function childOf(
  search: Search,
  parent: ReachedFile,
  name: string,
): Promise<ReachedFile | null> {
  const child = await search.env.canonicalPath(join(parent.absolute, name), search.context);
  if (!child.ok) return null;
  const reached = insideName(search.root, child.value);
  if (reached === null) return null;
  if (!search.scope.entries.some((entry) => holdsEntry(reached, entry))) return null;
  return { name: reached, absolute: child.value };
}

/** One line per match of a literal substring, in path order and by ascending line. */
async function* grepLines(
  search: Search,
  files: readonly ReachedFile[],
  pattern: string,
): AsyncGenerator<string> {
  for (const file of files) {
    const text = await search.env.readTextFile(file.absolute, search.context);
    if (!text.ok) continue;
    const lines = text.value.split("\n");
    for (let index = 0; index < lines.length; index += 1) {
      const line = lines[index] ?? "";
      if (line.includes(pattern)) yield `${file.name}:${index + 1}: ${line}`;
    }
  }
}

/** The paths whose name holds a literal substring, in path order. */
async function* findPaths(
  files: readonly ReachedFile[],
  pattern: string,
): AsyncGenerator<string> {
  for (const file of files) {
    if (file.name.includes(pattern)) yield file.name;
  }
}

/** What one entry holds directly, or the entry itself when it names a file. */
async function* lsEntries(search: Search): AsyncGenerator<string> {
  const info = await search.env.fileInfo(search.absolute, search.context);
  if (!info.ok) return;
  if (info.value.kind !== "directory") {
    yield lastSegment(search.start);
    return;
  }
  const listed = await search.env.listDir(search.absolute, search.context);
  if (!listed.ok) return;
  for (const child of sortedByName(listed.value)) {
    const reached = await childOf(
      search,
      { name: search.start, absolute: search.absolute },
      child.name,
    );
    if (reached === null) continue;
    yield `${child.name}${child.kind === "directory" ? "/" : ""}`;
  }
}

/**
 * The text one result reports: at most the bounds allow, and the line that says
 * so when a bound ended it. A cut result never reads as a complete one.
 */
async function bounded(
  found: AsyncGenerator<string>,
  stopped: string | null,
): Promise<string> {
  const kept: string[] = [];
  let bytes = 0;
  let ended = stopped;
  for await (const line of found) {
    if (kept.length >= SEAT_SEARCH_LIMITS.lines) {
      ended = `a result reports at most ${SEAT_SEARCH_LIMITS.lines} lines`;
      break;
    }
    const size = Buffer.byteLength(line, "utf8");
    if (bytes + size > SEAT_SEARCH_LIMITS.bytes) {
      ended = `a result keeps at most ${SEAT_SEARCH_LIMITS.bytes} bytes`;
      break;
    }
    kept.push(line);
    bytes += size + 1;
  }
  if (ended !== null) kept.push(`[truncated: ${ended}, so this result is not complete]`);
  return kept.join("\n");
}

/** `candidate` as a workspace-relative name, or null when it lies outside `root`. */
function insideName(root: string, candidate: string): string | null {
  const fromRoot = relative(root, candidate);
  if (fromRoot.length === 0) return "";
  if (fromRoot === ".." || fromRoot.startsWith(`..${sep}`) || isAbsolute(fromRoot)) return null;
  return fromRoot.split(sep).join("/");
}

/** The last segment of a workspace-relative name. */
function lastSegment(name: string): string {
  const segments = name.split("/");
  return segments[segments.length - 1] ?? name;
}

/** Entries in byte order of their names, as the search reports them. */
function sortedByName(entries: readonly FileInfo[]): readonly FileInfo[] {
  return [...entries].sort((left, right) => byName(left.name, right.name));
}

/** Byte order of two names, which is the order a result is written in. */
function byName(left: string, right: string): number {
  return left < right ? -1 : left > right ? 1 : 0;
}
