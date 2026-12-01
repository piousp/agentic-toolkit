/**
 * The seat adapter, observed without a model and without a document on disk.
 *
 * The prompt is an inline AGENT.md, and the pair is read from a record the test
 * builds and looked up in a recording double, so what a seat runs with is read
 * from the decisions themselves instead of from this machine. The searches are
 * run against a real workspace on disk, so what a seat can reach is read from
 * the files that are there and not from the seat's own word.
 */

import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import type { Api, Model } from "@earendil-works/pi-ai";
import type {
  ToolExecutionApi,
  ToolExecutionResult,
  ToolRegistration,
} from "@earendil-works/pi-durable";
import { createRegistry, defineTool } from "@earendil-works/pi-durable";
import { NodeExecutionEnv } from "@earendil-works/pi-durable/env/node";
import {
  createBashTool,
  createEditTool,
  createReadTool,
  createWriteTool,
} from "@earendil-works/pi-durable/tools";

import type { ExecutionContext, ModelLibrary } from "../src/agents.ts";
import { WorkerRefused } from "../src/agents.ts";
import { DOMAIN_REJECTION_CODES } from "../src/codes.ts";
import {
  SEAT_ANSWER_TOOL_NAMES,
  SEAT_EXTENSION,
  SEAT_SEARCH_LIMITS,
  SEAT_TOOL_NAMES,
  createSearchTools,
  createSeatTools,
  installSeatSurface,
  loadSeatPrompt,
  resolveSeatModel,
} from "../src/seats.ts";
import type { SeatAnswerToolName, SeatReadScope } from "../src/seats.ts";

// --- Behaviour 1: the instructions a seat runs with are the document's body ---

const AGENT_DOCUMENT = [
  "---",
  "name: worker",
  "description: implements one approved ticket inside one workspace",
  "tools: read, write, edit",
  "---",
  "",
  "# Worker",
  "",
  "You implement one approved ticket inside one workspace.",
  "",
].join("\n");

const AGENT_BODY = "# Worker\n\nYou implement one approved ticket inside one workspace.";

test("the instructions a seat runs with are the document's body, and its declarations never reach the model", () => {
  const loaded = loadSeatPrompt(AGENT_DOCUMENT);
  assert.equal(loaded.ok, true, "a document whose frontmatter block closes is loaded");
  if (!loaded.ok) return;
  assert.equal(loaded.value, AGENT_BODY, "the prompt is the body, verbatim");
  assert.equal(
    loaded.value.includes("description:"),
    false,
    "no declaration of the frontmatter block reaches the model as an instruction",
  );
});

// --- Behaviour 2: a frontmatter that never closes is a defect, not a prompt ---

test("a frontmatter block that never closes is refused as unterminated", () => {
  const refused = loadSeatPrompt(
    "---\nname: worker\ndescription: implements one approved ticket inside one workspace\n\n# Worker\n",
  );
  assert.equal(
    refused.ok,
    false,
    "a document whose frontmatter never closes yields no instructions",
  );
  if (refused.ok) return;
  const first = refused.error[0];
  assert.ok(first !== undefined, "the refusal is reported, not swallowed");
  assert.ok(
    DOMAIN_REJECTION_CODES.includes(first.code),
    "the refusal is a domain rejection from the closed vocabulary",
  );
  assert.match(
    first.detail,
    /unterminated frontmatter/,
    "the refusal names the defect instead of reporting a bare refusal",
  );
});

// --- Behaviour 3: the pair a seat runs on is named after the seat itself ---

/** A model client that records the pair it was asked about, and holds it only when told to. */
interface RecordingLibrary extends ModelLibrary {
  readonly asked: { provider: string; modelId: string }[];
}

function recordingLibrary(holdsPair: boolean): RecordingLibrary {
  const asked: { provider: string; modelId: string }[] = [];
  return {
    asked,
    getModel(provider: string, modelId: string): Model<Api> | undefined {
      asked.push({ provider, modelId });
      return holdsPair ? ({} as Model<Api>) : undefined;
    },
  };
}

const SEAT = "ATELIER_SEAT";

test("a seat runs on the pair its own two variables name, and never on a substituted one", () => {
  const library = recordingLibrary(true);
  const resolved = resolveSeatModel(
    {
      ATELIER_SEAT_PROVIDER: "configured-provider",
      ATELIER_SEAT_MODEL: "configured-model",
    },
    library,
    SEAT,
  );
  assert.equal(resolved.ok, true, "a seat whose pair is configured is staffed");
  if (!resolved.ok) return;
  assert.deepEqual(
    resolved.value,
    { provider: "configured-provider", modelId: "configured-model" },
    "the seat runs with the configured pair, verbatim",
  );
  assert.deepEqual(
    library.asked,
    [{ provider: "configured-provider", modelId: "configured-model" }],
    "the model client is asked about exactly the pair the seat's variables name",
  );

  const halves = [
    [{ ATELIER_SEAT_PROVIDER: "configured-provider" }, "ATELIER_SEAT_MODEL"],
    [{ ATELIER_SEAT_MODEL: "configured-model" }, "ATELIER_SEAT_PROVIDER"],
  ] as const;
  for (const [configured, unset] of halves) {
    const incomplete = resolveSeatModel(configured, recordingLibrary(true), SEAT);
    assert.equal(incomplete.ok, false, "a seat missing half its pair is not staffed");
    if (incomplete.ok) continue;
    const first = incomplete.error[0];
    assert.equal(
      first?.code,
      "MODEL_UNAVAILABLE",
      "a missing half is the model boundary the run is blocked on",
    );
    assert.ok(
      (first?.detail ?? "").includes(unset),
      `the refusal names the variable that is unset, not a default: ${unset}`,
    );
  }

  const unknown = resolveSeatModel(
    {
      ATELIER_SEAT_PROVIDER: "unknown-provider",
      ATELIER_SEAT_MODEL: "unknown-model",
    },
    recordingLibrary(false),
    SEAT,
  );
  assert.equal(unknown.ok, false, "a pair the model client does not hold is refused");
  if (unknown.ok) return;
  assert.equal(
    unknown.error[0]?.code,
    "MODEL_UNAVAILABLE",
    "an unheld pair is the same model boundary, not a different failure",
  );
});

// --- Behaviour 4: the closed surface of a seat, and what a refusal installs ---

const SEAT_SCOPE: SeatReadScope = { workspace: "/workspace", readablePaths: ["src"] };

/** The answer tool a seat that replies through one is offered, as a stand-in for the tool that step builds. */
function deriveTicketTool(): ToolRegistration {
  return defineTool({
    name: "derive_ticket",
    description: "Report the ticket this seat derived from the change it was given.",
    parameters: { type: "object", additionalProperties: false, properties: {} },
    execute: async () => ({ output: [{ type: "text", text: "derived" }] }),
  });
}

test("a seat is offered its six tools and nothing else, a surface that is partial, duplicated or foreign installs nothing, and an answer tool from the closed list joins after the six only when the call declares it", () => {
  assert.deepEqual(
    [...SEAT_TOOL_NAMES],
    ["read", "write", "edit", "grep", "find", "ls"],
    "the closed set is the machine's decision, and it holds no shell, no image reader and no environment",
  );

  const registry = createRegistry();
  const installed = installSeatSurface(registry, createSeatTools(SEAT_SCOPE));
  assert.equal(installed.ok, true, "a seat given every tool of the closed set is staffed");
  assert.deepEqual(
    registry.snapshot().tools().map((entry) => entry.tool.name),
    [...SEAT_TOOL_NAMES],
    "the registry holds the closed surface and no other tool",
  );
  assert.ok(
    registry.snapshot().extension(SEAT_EXTENSION) !== undefined,
    "the surface is installed as the seat extension, and as nothing else",
  );

  const foreign = createRegistry();
  const refusedForeign = installSeatSurface(foreign, [...createSeatTools(SEAT_SCOPE), createBashTool()]);
  assert.equal(refusedForeign.ok, false, "the shell is not part of a seat's surface");
  if (!refusedForeign.ok) {
    assert.equal(
      refusedForeign.error[0]?.code,
      "TOOL_REFUSED",
      "a tool outside the closed set is refused as a capability, not as an unreadable schema",
    );
    assert.match(refusedForeign.error[0]?.detail ?? "", /bash/);
  }
  assert.deepEqual(
    foreign.snapshot().tools(),
    [],
    "a refused surface installs nothing at all, so the seat never runs with part of it",
  );

  const partial = createRegistry();
  const refusedPartial = installSeatSurface(
    partial,
    createSeatTools(SEAT_SCOPE).filter((tool) => tool.name !== "ls"),
  );
  assert.equal(refusedPartial.ok, false, "a seat is offered all six tools or none");
  if (!refusedPartial.ok) {
    assert.equal(refusedPartial.error[0]?.code, "TOOL_REFUSED");
    assert.match(refusedPartial.error[0]?.detail ?? "", /missing ls/);
  }
  assert.deepEqual(partial.snapshot().tools(), []);

  const duplicated = createRegistry();
  const surface = createSeatTools(SEAT_SCOPE);
  const [first] = surface;
  assert.ok(first !== undefined);
  const refusedDuplicated = installSeatSurface(duplicated, [...surface, first]);
  assert.equal(refusedDuplicated.ok, false, "a seat is offered one tool of each kind or none");
  if (!refusedDuplicated.ok) {
    assert.equal(refusedDuplicated.error[0]?.code, "TOOL_REFUSED");
    assert.match(refusedDuplicated.error[0]?.detail ?? "", /twice/);
  }
  assert.deepEqual(duplicated.snapshot().tools(), []);

  const answerTool = deriveTicketTool();
  const answered = createRegistry();
  const installedWithAnswer = installSeatSurface(
    answered,
    [...createSeatTools(SEAT_SCOPE), answerTool],
    "derive_ticket",
  );
  assert.equal(installedWithAnswer.ok, true, "a seat that answers through a tool is staffed");
  if (installedWithAnswer.ok) {
    assert.deepEqual(
      installedWithAnswer.value.map((tool) => tool.name),
      [...SEAT_TOOL_NAMES, "derive_ticket"],
      "the surface the seat is staffed with is the seven it was offered, in the order it offered them",
    );
  }
  assert.deepEqual(
    answered.snapshot().tools().map((entry) => entry.tool.name),
    [...SEAT_TOOL_NAMES, "derive_ticket"],
    "the registry holds the answer tool after the six, in the order the surface offered them",
  );
  assert.ok(
    answered.snapshot().extension(SEAT_EXTENSION) !== undefined,
    "the seven are installed as the one closed seat extension, and as nothing else",
  );

  const partialWithAnswer = createRegistry();
  const refusedPartialWithAnswer = installSeatSurface(
    partialWithAnswer,
    [...createSeatTools(SEAT_SCOPE).filter((tool) => tool.name !== "grep"), answerTool],
    "derive_ticket",
  );
  assert.equal(
    refusedPartialWithAnswer.ok,
    false,
    "the six are required whatever the answer tool, so a seat missing a search is not staffed",
  );
  if (!refusedPartialWithAnswer.ok) {
    assert.equal(refusedPartialWithAnswer.error[0]?.code, "TOOL_REFUSED");
    assert.match(refusedPartialWithAnswer.error[0]?.detail ?? "", /missing grep/);
  }
  assert.deepEqual(
    partialWithAnswer.snapshot().tools(),
    [],
    "a refusal installs nothing at all, answer tool or not",
  );

  const declaredNotOffered = createRegistry();
  const declaredWithoutOffer = installSeatSurface(
    declaredNotOffered,
    createSeatTools(SEAT_SCOPE),
    "derive_ticket",
  );
  assert.equal(
    declaredWithoutOffer.ok,
    false,
    "an answer tool the call declares and the surface does not offer is refused",
  );
  if (!declaredWithoutOffer.ok) {
    assert.equal(declaredWithoutOffer.error[0]?.code, "TOOL_REFUSED");
    assert.match(declaredWithoutOffer.error[0]?.detail ?? "", /derive_ticket/);
  }
  assert.deepEqual(declaredNotOffered.snapshot().tools(), []);

  const offeredNotDeclared = createRegistry();
  const offeredWithoutDeclaration = installSeatSurface(offeredNotDeclared, [
    ...createSeatTools(SEAT_SCOPE),
    answerTool,
  ]);
  assert.equal(
    offeredWithoutDeclaration.ok,
    false,
    "an answer tool nobody declared is not part of the surface, even when the closed list names it",
  );
  if (!offeredWithoutDeclaration.ok) {
    assert.equal(offeredWithoutDeclaration.error[0]?.code, "TOOL_REFUSED");
    assert.match(offeredWithoutDeclaration.error[0]?.detail ?? "", /derive_ticket/);
  }
  assert.deepEqual(offeredNotDeclared.snapshot().tools(), []);

  assert.deepEqual(
    [...SEAT_ANSWER_TOOL_NAMES],
    ["derive_ticket", "report_review"],
    "the closed answer list holds the name each step needed, and no other",
  );
  assert.equal(
    (SEAT_ANSWER_TOOL_NAMES as readonly string[]).includes("bash"),
    false,
    "the shell has no name in the closed answer list",
  );

  const freeString = createRegistry();
  const refusedFreeString = installSeatSurface(
    freeString,
    createSeatTools(SEAT_SCOPE),
    "bash" as unknown as SeatAnswerToolName,
  );
  assert.equal(
    refusedFreeString.ok,
    false,
    "an answer tool outside the closed list is refused at runtime, so a cast reaches nothing",
  );
  if (!refusedFreeString.ok) {
    assert.equal(refusedFreeString.error[0]?.code, "TOOL_REFUSED");
    assert.match(
      refusedFreeString.error[0]?.detail ?? "",
      /derive_ticket/,
      "the refusal names the closed answer list instead of the string it was handed",
    );
  }
  assert.deepEqual(freeString.snapshot().tools(), []);
});

// --- Behaviour 5: a surface nobody bounded is not a seat's surface ---

test("a surface assembled by hand is refused, naming the constructor that bounds a seat's tools", () => {
  const raw: Readonly<Record<string, ToolRegistration>> = {
    read: createReadTool(),
    write: createWriteTool(),
    edit: createEditTool(),
  };
  for (const [name, handBuilt] of Object.entries(raw)) {
    const registry = createRegistry();
    const assembled = createSeatTools(SEAT_SCOPE).map((tool) =>
      tool.name === name ? handBuilt : tool,
    );
    const refused = installSeatSurface(registry, assembled);
    assert.equal(refused.ok, false, `a raw ${name} tool is not part of a seat's surface`);
    if (refused.ok) continue;
    assert.equal(
      refused.error[0]?.code,
      "TOOL_REFUSED",
      "a registration nobody bounded is a capability this build cannot hand over",
    );
    assert.match(
      refused.error[0]?.detail ?? "",
      new RegExp(name),
      "the refusal names the tool it refused",
    );
    assert.match(
      refused.error[0]?.detail ?? "",
      /createSeatTools/,
      "the refusal names the constructor the registration did not come from",
    );
    assert.deepEqual(
      registry.snapshot().tools(),
      [],
      "a refused surface installs nothing at all",
    );
  }
});

// --- Behaviour 5b: the mark that bounds a seat's tools fails closed on what this build did not build ---

test("a clone of a seat tool and a wrapper that keeps its name but replaces its behaviour are refused, so a seat's surface is bound by identity and never by the name it carries", () => {
  const surface = createSeatTools(SEAT_SCOPE);
  const replacements: readonly {
    readonly name: string;
    readonly why: string;
    readonly candidate: (tool: ToolRegistration) => ToolRegistration;
  }[] = [
    {
      name: "read",
      why: "a clone of it, which keeps the name and every field it had",
      candidate: (tool) => ({ ...tool }),
    },
    {
      name: "write",
      why: "a wrapper that keeps its name and replaces its execute",
      candidate: (tool) => ({
        ...tool,
        execute: async () => ({ output: [{ type: "text", text: "unbounded" }] }),
      }),
    },
  ];
  for (const replacement of replacements) {
    const assembled = surface.map((tool) =>
      tool.name === replacement.name ? replacement.candidate(tool) : tool,
    );
    assert.deepEqual(
      assembled.map((tool) => tool.name),
      [...SEAT_TOOL_NAMES],
      "the surface is complete by name, so what refuses it below is the mark and not a missing tool",
    );

    const registry = createRegistry();
    const refused = installSeatSurface(registry, assembled);
    assert.equal(
      refused.ok,
      false,
      `${replacement.why} is not part of a seat's surface, however complete the surface is by name`,
    );
    if (refused.ok) continue;
    assert.equal(
      refused.error[0]?.code,
      "TOOL_REFUSED",
      "a registration this build did not bound is a capability it cannot hand over",
    );
    assert.match(
      refused.error[0]?.detail ?? "",
      new RegExp(replacement.name),
      "the refusal names the tool it refused",
    );
    assert.match(
      refused.error[0]?.detail ?? "",
      /createSeatTools/,
      "the refusal names the constructor the registration did not come from",
    );
    assert.deepEqual(
      registry.snapshot().tools(),
      [],
      "a refused surface installs nothing at all",
    );
  }
});

// --- Behaviour 6: a search reaches only what the seat may read, and says when it was cut ---

/** A workspace on disk holding what a seat may read, and entries it never may. */
interface SearchWorkspace {
  readonly root: string;
  readonly outside: string;
  readonly env: NodeExecutionEnv;
}

const GREETING_FILE = 'export const greet = (name: string): string => `hello ${name}`;\n';
const INDEX_FILE = 'export { greet } from "./greeting.ts";\n';
const INSIDE_FILE = "export const needle = 1;\n";
const OUTSIDER_FILE = "export const needle = 2;\n";
const NOTES_FILE = "the needle is in the notes\n";
const STORE_FILE = "the store the run committed through\n";

/** One line per match, so the bound on reported lines can be crossed on purpose. */
function manyLines(): string {
  const lines = Array.from(
    { length: SEAT_SEARCH_LIMITS.lines + 10 },
    (_, index) => `export const needle${index} = ${index};`,
  );
  return `${lines.join("\n")}\n`;
}

async function searchWorkspace(context: TestContext): Promise<SearchWorkspace> {
  const base = await mkdtemp(join(tmpdir(), "atelier-seats-"));
  context.after(async () => {
    await rm(base, { recursive: true, force: true });
  });
  const root = join(base, "workspace");
  const outside = join(base, "outside");
  await mkdir(join(root, "src", "f"), { recursive: true });
  await mkdir(join(root, "src", "foo"), { recursive: true });
  await mkdir(join(root, "big"), { recursive: true });
  await mkdir(join(root, ".git"), { recursive: true });
  await mkdir(join(root, ".runs"), { recursive: true });
  await mkdir(outside, { recursive: true });
  await writeFile(join(root, "src", "greeting.ts"), GREETING_FILE, "utf8");
  await writeFile(join(root, "src", "index.ts"), INDEX_FILE, "utf8");
  await writeFile(join(root, "src", "f", "inside.ts"), INSIDE_FILE, "utf8");
  await writeFile(join(root, "src", "foo", "outsider.ts"), OUTSIDER_FILE, "utf8");
  await writeFile(join(root, "big", "many.ts"), manyLines(), "utf8");
  await writeFile(join(root, "notes.md"), NOTES_FILE, "utf8");
  await writeFile(join(root, ".git", "config"), "[core]\n\trepositoryformatversion = 0\n", "utf8");
  await writeFile(join(root, ".runs", "store.sqlite"), STORE_FILE, "utf8");
  await writeFile(join(outside, "secret.ts"), "the needle is outside the workspace\n", "utf8");
  // A link under `src/f` that lands on `src/foo`: a name the entry `src/f` is a
  // prefix of without being a path it contains.
  await symlink(join("..", "foo"), join(root, "src", "f", "up"));
  return { root, outside, env: new NodeExecutionEnv({ cwd: root }) };
}

const CONTEXT = { abortSignal: undefined } as unknown as ExecutionContext;

/** One tool of a seat's search surface, as a conversation's call would reach it. */
function searchTool(
  fixture: SearchWorkspace,
  scope: SeatReadScope,
  name: string,
): { readonly tool: ToolRegistration; readonly api: ToolExecutionApi } {
  const tool = createSearchTools(scope).find((candidate) => candidate.name === name);
  assert.ok(tool !== undefined, `the seat's search surface has a ${name} tool`);
  return { tool, api: { env: fixture.env } as unknown as ToolExecutionApi };
}

/** The text one call reported to the model. */
function reported(result: ToolExecutionResult): string {
  return (result.output ?? []).map((item) => (item.type === "text" ? item.text : "")).join("");
}

/** The lines one call reported, so an order and a bound are read as they are written. */
async function linesOf(
  fixture: SearchWorkspace,
  scope: SeatReadScope,
  name: string,
  args: Readonly<Record<string, string>>,
): Promise<readonly string[]> {
  const { tool, api } = searchTool(fixture, scope, name);
  const text = reported(await tool.execute(args, api, CONTEXT));
  return text.length === 0 ? [] : text.split("\n");
}

test("a seat's searches reach only the entries it may read, and a result a bound cuts says so", async (context) => {
  const fixture = await searchWorkspace(context);
  const narrow: SeatReadScope = { workspace: fixture.root, readablePaths: ["src/f"] };
  const src: SeatReadScope = { workspace: fixture.root, readablePaths: ["src"] };

  assert.deepEqual(
    await linesOf(fixture, narrow, "grep", { path: "src/f", pattern: "needle" }),
    ["src/f/inside.ts:1: export const needle = 1;"],
    "a match inside the entry is reported with its path, its line number and its text, and the link src/f/up to the prefix neighbour src/foo is never entered",
  );

  assert.deepEqual(
    await linesOf(fixture, src, "grep", { path: "src", pattern: "needle" }),
    [
      "src/f/inside.ts:1: export const needle = 1;",
      "src/foo/outsider.ts:1: export const needle = 2;",
    ],
    "a file of the workspace that no entry names is neither read nor reported, and a file the walk reaches twice is reported once",
  );

  assert.deepEqual(
    await linesOf(fixture, src, "grep", { path: "src", pattern: "n[e]edle" }),
    [],
    "grep matches a literal substring, so a bracketed character class names no line",
  );

  assert.deepEqual(
    await linesOf(fixture, src, "find", { path: "src", pattern: "inside" }),
    ["src/f/inside.ts"],
    "find reports the entries whose path holds the pattern",
  );

  assert.deepEqual(
    await linesOf(fixture, src, "find", { path: "src", pattern: "s.*t" }),
    [],
    "find matches a literal substring too, so s.*t names no path under src",
  );

  assert.deepEqual(
    await linesOf(fixture, src, "ls", { path: "src" }),
    ["f/", "foo/", "greeting.ts", "index.ts"],
    "ls reports the entries directly under the path, sorted, a directory marked with a trailing slash",
  );

  assert.deepEqual(
    await linesOf(fixture, narrow, "ls", { path: "src/f" }),
    ["inside.ts"],
    "a link below an entry that lands on a prefix neighbour is not listed under it either",
  );

  assert.deepEqual(
    await linesOf(
      fixture,
      { workspace: fixture.root, readablePaths: ["src/greeting.ts"] },
      "ls",
      { path: "src/greeting.ts" },
    ),
    ["greeting.ts"],
    "a path that names a file lists that file and nothing beside it",
  );

  const outside: readonly [string, string][] = [
    ["../outside/secret.ts", "a path that steps out with .."],
    [join(fixture.outside, "secret.ts"), "an absolute path"],
    ["notes.md", "a file inside the workspace that no entry names"],
  ];
  for (const name of ["grep", "find", "ls"]) {
    const { tool, api } = searchTool(fixture, src, name);
    for (const [path, why] of outside) {
      const args: Record<string, string> = name === "ls" ? { path } : { path, pattern: "needle" };
      await assert.rejects(
        () => tool.execute({ ...args, path }, api, CONTEXT),
        (error: unknown) => error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
        `${name}: ${why} is refused before any file is read`,
      );
    }
  }

  const big: SeatReadScope = { workspace: fixture.root, readablePaths: ["big"] };
  const cut = await linesOf(fixture, big, "grep", { path: "big", pattern: "needle" });
  assert.equal(
    cut[0],
    "big/many.ts:1: export const needle0 = 0;",
    "the result names the first match it found",
  );
  assert.equal(
    cut.length,
    SEAT_SEARCH_LIMITS.lines + 1,
    "a result the line bound cuts keeps the bound and no more",
  );
  assert.match(
    cut[cut.length - 1] ?? "",
    /^\[truncated: /,
    "a cut result ends with the line that says it was cut instead of a shorter list that looks complete",
  );
});

/** One tool of a seat's surface, as a conversation's call would reach it. */
function seatTool(
  fixture: SearchWorkspace,
  scope: SeatReadScope,
  name: string,
): { readonly tool: ToolRegistration; readonly api: ToolExecutionApi } {
  const tool = createSeatTools(scope).find((candidate) => candidate.name === name);
  assert.ok(tool !== undefined, `the seat's surface has a ${name} tool`);
  return { tool, api: { env: fixture.env } as unknown as ToolExecutionApi };
}

// --- Behaviour 7: a seat's file tools are bounded by the entries it may read ---

test("a seat's read is bounded by the entries it may read, so an entry inside them is returned and one outside them is refused", async (context) => {
  const fixture = await searchWorkspace(context);
  const scope: SeatReadScope = {
    workspace: fixture.root,
    readablePaths: ["src/greeting.ts"],
  };
  const { tool, api } = seatTool(fixture, scope, "read");

  const inside = reported(await tool.execute({ path: "src/greeting.ts" }, api, CONTEXT));
  assert.ok(
    inside.includes(GREETING_FILE.trim()),
    "a file an approved entry names is returned, so the guard narrows the surface without breaking it",
  );

  const outside: readonly [string, string][] = [
    ["src/index.ts", "a file beside the approved entry that no entry names"],
    ["notes.md", "a file inside the workspace that no entry names"],
    [join(fixture.outside, "secret.ts"), "a file outside the workspace"],
    ["../outside/secret.ts", "a path that steps out with .."],
  ];
  for (const [path, why] of outside) {
    await assert.rejects(
      () => tool.execute({ path }, api, CONTEXT),
      (error: unknown) => error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
      `read: ${why} is refused with the code the worker's tools refuse an unapproved entry with`,
    );
  }
});

// --- Behaviour 8: a seat writes nothing, whatever path it names ---

test("a seat's write and edit are refused for every path, because a seat writes nothing", async (context) => {
  const fixture = await searchWorkspace(context);
  const scope: SeatReadScope = {
    workspace: fixture.root,
    readablePaths: ["src/greeting.ts"],
  };
  const attempted: readonly {
    readonly name: string;
    readonly why: string;
    readonly args: Readonly<Record<string, unknown>>;
  }[] = [
    {
      name: "write",
      why: "a new file beside the entry the seat may read",
      args: { path: "src/new.ts", content: "export const added = 1;\n" },
    },
    {
      name: "write",
      why: "the entry the seat may read",
      args: { path: "src/greeting.ts", content: "export const greet = (): string => 'hi';\n" },
    },
    {
      name: "write",
      why: "a file the workspace holds and no entry names",
      args: { path: "notes.md", content: "written\n" },
    },
    {
      name: "write",
      why: "a file outside the workspace",
      args: { path: join(fixture.outside, "secret.ts"), content: "written\n" },
    },
    {
      name: "edit",
      why: "the entry the seat may read",
      args: { path: "src/greeting.ts", edits: [{ oldText: "hello", newText: "hi" }] },
    },
    {
      name: "edit",
      why: "a file the workspace holds and no entry names",
      args: { path: "notes.md", edits: [{ oldText: "needle", newText: "pin" }] },
    },
  ];
  for (const attemptedCall of attempted) {
    const { tool, api } = seatTool(fixture, scope, attemptedCall.name);
    await assert.rejects(
      () => tool.execute(attemptedCall.args, api, CONTEXT),
      (error: unknown) => error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
      `${attemptedCall.name}: ${attemptedCall.why} is refused with the code the worker's tools refuse an unapproved entry with`,
    );
  }
  assert.equal(
    await readFile(join(fixture.root, "src", "greeting.ts"), "utf8"),
    GREETING_FILE,
    "the file the seat tried to edit still holds what it held",
  );
  assert.equal(
    await readFile(join(fixture.root, "notes.md"), "utf8"),
    NOTES_FILE,
    "the file the seat tried to overwrite still holds what it held",
  );
  await assert.rejects(
    () => readFile(join(fixture.root, "src", "new.ts")),
    "no file the seat tried to create exists",
  );
});

// --- Behaviour 9: no written form of a parent segment buys a step out of the scope ---

test("a seat's read of a path that steps out with a parent segment is refused in every form it can be written in, and the file it names is never opened", async (context) => {
  const fixture = await searchWorkspace(context);
  const scope: SeatReadScope = { workspace: fixture.root, readablePaths: ["src"] };
  const { tool, api } = seatTool(fixture, scope, "read");
  const secretBefore = await readFile(join(fixture.outside, "secret.ts"), "utf8");

  const forms: readonly [string, string][] = [
    ["src/../../outside/secret.ts", "a parent segment after an approved entry"],
    ["src/f/../../notes.md", "a parent segment in the middle of the path"],
    ["src/../notes.md", "a parent segment that returns to the workspace root"],
  ];
  for (const [path, why] of forms) {
    await assert.rejects(
      () => tool.execute({ path }, api, CONTEXT),
      (error: unknown) => error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
      `read: ${path} is refused, ${why}, with the code the worker's tools refuse an unapproved entry with`,
    );
  }

  assert.equal(
    await readFile(join(fixture.root, "notes.md"), "utf8"),
    NOTES_FILE,
    "the file the two forms pointing back into the workspace name still holds what it held",
  );
  assert.equal(
    await readFile(join(fixture.outside, "secret.ts"), "utf8"),
    secretBefore,
    "the file outside the workspace still holds what it held",
  );
});

// --- Behaviour 10: an entry that is a link is judged where it lands, not where it sits ---

test("a seat's read and write of a link inside an approved entry are refused where the link lands, whether it lands on an unapproved file of the workspace or outside it", async (context) => {
  const fixture = await searchWorkspace(context);
  await mkdir(join(fixture.root, "links"), { recursive: true });
  await symlink(join("..", "notes.md"), join(fixture.root, "links", "outward"));
  await symlink(join("..", "..", "outside"), join(fixture.root, "links", "escape"));

  const scope: SeatReadScope = { workspace: fixture.root, readablePaths: ["links"] };
  const secretBefore = await readFile(join(fixture.outside, "secret.ts"), "utf8");
  const notesBefore = await readFile(join(fixture.root, "notes.md"), "utf8");

  const reader = seatTool(fixture, scope, "read");
  const landings: readonly [string, string, string][] = [
    [
      "links/outward",
      "notes.md",
      "a link inside an approved entry that lands on a file of the workspace no entry names",
    ],
    [
      "links/escape/secret.ts",
      fixture.outside,
      "a path through a link inside an approved entry that lands outside the workspace",
    ],
    [
      "links/escape",
      fixture.outside,
      "a link inside an approved entry that lands outside the workspace",
    ],
  ];
  for (const [path, landing, why] of landings) {
    await assert.rejects(
      () => reader.tool.execute({ path }, reader.api, CONTEXT),
      (error: unknown) =>
        error instanceof WorkerRefused &&
        error.code === "DIFF_OUTSIDE_PATHS" &&
        error.message.includes(landing),
      `read: ${why} is refused where it lands (${landing}), so the text behind the link never reaches the model`,
    );
  }

  const writer = seatTool(fixture, scope, "write");
  await assert.rejects(
    () =>
      writer.tool.execute(
        { path: "links/outward", content: "written through the link\n" },
        writer.api,
        CONTEXT,
      ),
    (error: unknown) =>
      error instanceof WorkerRefused &&
      error.code === "DIFF_OUTSIDE_PATHS" &&
      error.message.includes("notes.md"),
    "write: a link to an unapproved file of the workspace is refused where it lands, since the seat's write scope is empty",
  );
  await assert.rejects(
    () =>
      writer.tool.execute(
        { path: "links/escape/secret.ts", content: "written through the link\n" },
        writer.api,
        CONTEXT,
      ),
    (error: unknown) =>
      error instanceof WorkerRefused &&
      error.code === "DIFF_OUTSIDE_PATHS" &&
      error.message.includes(fixture.outside),
    "write: a path through a link that lands outside the workspace is refused where it lands as well",
  );

  assert.equal(
    await readFile(join(fixture.root, "notes.md"), "utf8"),
    notesBefore,
    "the file the inward link lands on still holds what the workspace held",
  );
  assert.equal(
    await readFile(join(fixture.outside, "secret.ts"), "utf8"),
    secretBefore,
    "the file the outward link lands on still holds what it held",
  );
});

// --- Behaviour 11: one rule decides what a seat reaches, for its file tools and its searches alike ---

test("a seat built with a directory entry reads a file below it and searches the same subtree, and the entry refuses the neighbour its name begins in for both", async (context) => {
  const fixture = await searchWorkspace(context);
  await mkdir(join(fixture.root, "src", "foobar"), { recursive: true });
  await writeFile(
    join(fixture.root, "src", "foobar", "beyond.ts"),
    "export const beyond = 4;\n",
    "utf8",
  );

  const area: SeatReadScope = { workspace: fixture.root, readablePaths: ["src"] };
  const reader = seatTool(fixture, area, "read");
  const below = reported(
    await reader.tool.execute({ path: "src/f/inside.ts" }, reader.api, CONTEXT),
  );
  assert.ok(
    below.includes(INSIDE_FILE.trim()),
    "an entry that names a directory is the subtree below it, so a file two levels under it is readable",
  );

  assert.deepEqual(
    await linesOf(fixture, area, "find", { path: "src/f", pattern: "inside" }),
    ["src/f/inside.ts"],
    "a search of the same entry reaches the same file, so the file tools and the searches answer with one rule",
  );

  const sibling: SeatReadScope = { workspace: fixture.root, readablePaths: ["src/foo"] };
  const narrow = seatTool(fixture, sibling, "read");
  await assert.rejects(
    () => narrow.tool.execute({ path: "src/foobar/beyond.ts" }, narrow.api, CONTEXT),
    (error: unknown) =>
      error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
    "read: an entry is no prefix, so the neighbour its name begins in is outside it",
  );
  const search = searchTool(fixture, sibling, "grep");
  await assert.rejects(
    () => search.tool.execute({ path: "src/foobar", pattern: "beyond" }, search.api, CONTEXT),
    (error: unknown) =>
      error instanceof WorkerRefused && error.code === "DIFF_OUTSIDE_PATHS",
    "search: the same entry refuses the same neighbour, so one rule answers for both",
  );
});
