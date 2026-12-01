import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test, type TestContext } from "node:test";

import {
  createModels,
  fauxAssistantMessage,
  fauxProvider,
  fauxText,
} from "@earendil-works/pi-ai";
import type { FauxContentBlock, Message, Models } from "@earendil-works/pi-ai";
import { Harness } from "@earendil-works/pi-durable";
import type { AgentChange, ToolRegistration } from "@earendil-works/pi-durable";

import { sha256Hex } from "../src/bytes.ts";
import type { GitResult, GitRunner } from "../src/guards.ts";
import type { AttemptSetup, HarnessOpener } from "../src/harness.ts";
import {
  REFACTOR_REFERENCES,
  REFACTOR_SEAT,
  createRefactorSeat,
  cycleBand,
  detectionDispatch,
  loadRefactorInstructions,
  parseCandidates,
  partitionCandidates,
  planDispatch,
  planStatusOf,
} from "../src/refactorLane.ts";
import type { RefactorSeat } from "../src/refactorLane.ts";
import { SEAT_TOOL_NAMES, loadSeatPrompt } from "../src/seats.ts";
import type { Result, RunConventions } from "../src/schema.ts";

// --- Fixtures: a worktree of real files, a git that lists its tracked paths, and the area the goal declared ---

const referencesDirectory = "agents/coding/refactor-planner/references";

/** A throwaway worktree under the system temp directory, holding one file per entry and its bytes. */
const fixtureTree = async (files: readonly (readonly [string, string | Buffer])[]): Promise<string> => {
  const root = await mkdtemp(join(tmpdir(), "atelier-detect-"));
  for (const [path, content] of files) {
    await mkdir(dirname(join(root, path)), { recursive: true });
    await writeFile(join(root, path), content, "utf8");
  }
  return root;
};

/** A git bound to one worktree, answering every command with one fixed NUL-separated listing. */
const gitListing = (root: string, stdout: string, calls: string[][] = []): GitRunner => ({
  root,
  run: async (args) => {
    calls.push([...args]);
    return { status: 0, stdout, stderr: "" };
  },
});

/** The worktree of the module scope: the bytes each tracked path of the area holds. */
const moduleFiles: readonly (readonly [string, string])[] = [
  ["src/server/cart.ts", "export const cart: string[] = [];\n"],
  ["src/server/router.ts", 'export const route = "/cart";\n'],
];

/** The worktree of the repository scope: the root's two tracked files and their bytes. */
const repositoryFiles: readonly (readonly [string, string])[] = [
  ["README.md", "# atelier\n"],
  ["src/atelier.ts", 'export const version = "atelier";\n'],
];

/** The module listing, unsorted as `git ls-files --full-name -z` emits it: paths only, NUL-separated. */
const moduleListing = "src/server/router.ts\0src/server/cart.ts\0";

/** The repository listing, unsorted as `git ls-files --full-name -z` emits it: paths only, NUL-separated. */
const repositoryListing = "src/atelier.ts\0README.md\0";

/**
 * The manifest detection seals for the module scope, as the `pablo-refactor` build of the law
 * renders it: one `<sha256>  <path>` line per tracked file, sorted by path, each digest the
 * `sha256sum` of that file's bytes on disk.
 */
const serverManifest = [
  "10ca3bfd452e43de115e9b63f4e2e871f301ebbd2fcf2e746aa497b870b8ba78  src/server/cart.ts",
  "3ce980d3ddad8bfeadc0ce67106803714e209bb542e87aba69b506bf7f846897  src/server/router.ts",
].join("\n") + "\n";

/** The manifest detection seals for the repository scope, in the same shape. */
const repositoryManifest = [
  "efde79b698dcdd500da515fda5088166cef5cd695ad227e3d8d29c75e5d61838  README.md",
  "78559723906dc0235e71824364f3b4800497f5b76f72bcbc0aff09d02b595542  src/atelier.ts",
].join("\n") + "\n";

/** The seal over each manifest: the `sha256sum` of that exact text, pinned rather than recomputed. */
const serverSeal = "4c528640f4ee929932be016335982df085d851c9465b1a1e51e43b624cf198b5";
const repositorySeal = "0a731dc48d0f511a1231e5606499a20dbc286a33ec1131728d10003fc251045f";

/**
 * The worktree of the byte scope: one text file and one whose bytes are not valid UTF-8,
 * holding `89 ff fe 00 01`, which a decoded string would carry as replacement characters.
 */
const byteFiles: readonly (readonly [string, string | Buffer])[] = [
  ["src/server/cart.ts", "export const cart: string[] = [];\n"],
  ["src/server/logo.bin", Buffer.from([0x89, 0xff, 0xfe, 0x00, 0x01])],
];

/** The byte scope's listing, unsorted as `git ls-files --full-name -z` emits it. */
const byteListing = "src/server/logo.bin\0src/server/cart.ts\0";

/**
 * The manifest for that worktree, as the `pablo-refactor` build of the law renders it: the
 * `sha256sum` of each file's bytes, so `logo.bin` carries the digest of `89 ff fe 00 01`
 * and never the digest of the replacement characters a UTF-8 decode would produce.
 */
const byteManifest = [
  "10ca3bfd452e43de115e9b63f4e2e871f301ebbd2fcf2e746aa497b870b8ba78  src/server/cart.ts",
  "14b57a9130a56d8d1d589869547b230c33203a3b574eca73cd54eb1a9fb9871e  src/server/logo.bin",
].join("\n") + "\n";

/** The seal over that manifest: the `sha256sum` of its exact text, pinned rather than recomputed. */
const byteSeal = "80509b058166c94a6e4a3b5b825a8c6b0f088d7e2f49ee641433d35a80f3a22e";

/** The `mode: detect` envelope, as the planner's entry contract renders it. */
const detectEnvelope = (
  granularity: string,
  targets: readonly string[],
  sealed: string,
): string =>
  [
    "mode: detect",
    "selector:",
    "  area:",
    "    mode: area",
    `    granularity: ${granularity}`,
    `    targets: ${JSON.stringify(targets)}`,
    `    sealed: ${sealed}`,
    `references: ${referencesDirectory}`,
  ].join("\n") + "\n";

/** The three finding rows of one detection answer plus the row that is no finding. */
const rf1Row = [
  "#### [RF-1] A2 Weak encapsulation: P1",
  "- Evidence: `src/server/cart.ts:12` (1 occurrence, a mutable field escapes)",
  "- Anchored in scope: `src/server/cart.ts:12` (line inside the selector)",
  "- Gate: passes; closest row N8 doesn't apply because a field guard is structural",
  "- Priority basis: root-file",
  "- Refactor direction: let the type that owns the state guard it",
].join("\n");

const rf2Row = [
  "#### [RF-2] A3 Poor data types: P2",
  "- Evidence: `src/server/money.ts:4` (2 occurrences, the amount is validated in 2 places)",
  "- Anchored in scope: `src/server/money.ts:4` (line inside the selector)",
  "- Gate: passes; closest row N7 doesn't apply because the value crosses two signatures",
  "- Priority basis: multi-file-in-selector",
  "- Refactor direction: carry the amount as one value of its own",
].join("\n");

const rf3Row = [
  "#### [RF-3] A4 Flag/enum-modeled variants: P3",
  "- Evidence: `src/server/ship.ts:30` (2 dispatch sites over 3 variants)",
  "- Anchored in scope: `src/server/ship.ts:30` (line inside the selector)",
  "- Gate: passes; closest row N5 doesn't apply because the variants carry data",
  "- Priority basis: crosses-selector",
  "- Refactor direction: express the variants as one closed set",
].join("\n");

const unresolvedRow =
  "- [RF-U1] A1 Missing or misplaced abstractions at `src/server/report.ts:8`, missing fact: the producer of the totals";

const filteredRow =
  "- Public mutable field at `src/server/config.ts:3`, filtered by N8 (a rename in disguise)";

/** The candidate block the detect seat answers with, as its output template renders it. */
const detectionAnswer = [
  "## Refactor Candidates: main",
  "",
  "### Scope",
  "- Area: module src/server | Targets: 1 | Manifest: 4a1f0c2e",
  "- Files in scope: 3 | Context files read (1-hop): 1",
  "- Coverage: complete",
  "- Out of language scope: (none)",
  "",
  "### Findings",
  "",
  rf1Row,
  "",
  rf2Row,
  "",
  rf3Row,
  "",
  "### Unresolved (needs out-of-scope evidence)",
  unresolvedRow,
  "",
  "### Filtered out",
  filteredRow,
  "",
  "### Summary: 3 candidates (1 P1, 1 P2, 1 P3), 1 unresolved, 1 filtered out",
  "",
].join("\n");

// --- T35: a detect dispatch renders the area selector the goal declared and its seal ---

test("a detect dispatch seals the sha256 manifest of the tracked files' bytes and lists the paths only", async (t) => {
  const moduleRoot = await fixtureTree(moduleFiles);
  t.after(() => rm(moduleRoot, { recursive: true, force: true }));
  const moduleCalls: string[][] = [];
  const moduleScope = await detectionDispatch({
    areaScope: ["src/server"],
    references: referencesDirectory,
    git: gitListing(moduleRoot, moduleListing, moduleCalls),
  });
  assert.equal(moduleScope.ok, true, `expected a dispatch, got ${JSON.stringify(moduleScope)}`);
  if (!moduleScope.ok) return;
  assert.deepEqual(
    moduleScope.value,
    {
      prompt: detectEnvelope("module", ["src/server"], serverSeal),
      selector: { granularity: "module", targets: ["src/server"], sealed: serverSeal },
    },
    `expected the seal of\n${serverManifest}`,
  );
  assert.deepEqual(moduleCalls, [["ls-files", "--full-name", "-z", "--", "src/server"]]);

  const repositoryRoot = await fixtureTree(repositoryFiles);
  t.after(() => rm(repositoryRoot, { recursive: true, force: true }));
  const repositoryCalls: string[][] = [];
  const repositoryScope = await detectionDispatch({
    areaScope: [""],
    references: referencesDirectory,
    git: gitListing(repositoryRoot, repositoryListing, repositoryCalls),
  });
  assert.equal(
    repositoryScope.ok,
    true,
    `expected a dispatch, got ${JSON.stringify(repositoryScope)}`,
  );
  if (!repositoryScope.ok) return;
  assert.deepEqual(
    repositoryScope.value,
    {
      prompt: detectEnvelope("repository", [""], repositorySeal),
      selector: { granularity: "repository", targets: [""], sealed: repositorySeal },
    },
    `expected the seal of\n${repositoryManifest}`,
  );
  assert.deepEqual(repositoryCalls, [["ls-files", "--full-name", "-z"]]);
});

// --- T35 (raw bytes): a tracked file that is not valid UTF-8 is sealed by the bytes it holds ---

test("a detect dispatch seals a tracked file that is not valid UTF-8 by the sha256 of its bytes", async (t) => {
  const root = await fixtureTree(byteFiles);
  t.after(() => rm(root, { recursive: true, force: true }));
  const result = await detectionDispatch({
    areaScope: ["src/server"],
    references: referencesDirectory,
    git: gitListing(root, byteListing),
  });
  assert.equal(result.ok, true, `expected a dispatch, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(
    result.value,
    {
      prompt: detectEnvelope("module", ["src/server"], byteSeal),
      selector: { granularity: "module", targets: ["src/server"], sealed: byteSeal },
    },
    `expected the seal of\n${byteManifest}`,
  );
});

// --- T35 (refusal): a listed path whose bytes are not on disk leaves the workspace unknown ---

test("a listed path whose file is not on disk is refused as a workspace mismatch that blames it, with no dispatch", async (t) => {
  const root = await fixtureTree(moduleFiles);
  t.after(() => rm(root, { recursive: true, force: true }));
  const result = await detectionDispatch({
    areaScope: ["src/server"],
    references: referencesDirectory,
    git: gitListing(root, "src/server/cart.ts\0src/server/missing.ts\0"),
  });
  assert.equal(result.ok, false, `expected a refusal, got ${JSON.stringify(result)}`);
  if (result.ok) return;
  assert.equal(result.error.length, 1, `the refusal carries exactly one error: ${JSON.stringify(result.error)}`);
  assert.equal(
    result.error[0]?.code,
    "WORKSPACE_MISMATCH",
    `expected WORKSPACE_MISMATCH, got ${JSON.stringify(result.error)}`,
  );
  assert.deepEqual(
    result.error[0]?.paths,
    ["src/server/missing.ts"],
    `the refusal must blame the path it could not read: ${JSON.stringify(result.error)}`,
  );
});

// --- T36: P1 and P2 travel to the plan, P3 to the decider, and RF-U is no candidate ---

test("a mixed candidate block sends P1 and P2 to the plan in order, P3 to the decider, and keeps an unresolved finding out of both", () => {
  const parsed = parseCandidates(detectionAnswer);
  assert.equal(parsed.ok, true, `expected the answer to parse, got ${JSON.stringify(parsed)}`);
  if (!parsed.ok) return;
  assert.deepEqual(
    parsed.value.candidates.map((candidate) => [candidate.id, candidate.category, candidate.priority]),
    [
      ["RF-1", "Weak encapsulation", "P1"],
      ["RF-2", "Poor data types", "P2"],
      ["RF-3", "Flag/enum-modeled variants", "P3"],
    ],
  );

  const partition = partitionCandidates(parsed.value.candidates);
  assert.deepEqual(
    [
      partition.plan.map((candidate) => candidate.id),
      partition.decider.map((candidate) => candidate.id),
    ],
    [["RF-1", "RF-2"], ["RF-3"]],
  );
  assert.deepEqual(parsed.value.unresolved, [{ id: "RF-U1", line: unresolvedRow }]);
});

// --- A detection answer that is not a candidate block is refused, the defect named ---

/** A refusal of the detection answer: one error, the code of the closed vocabulary, the defect named. */
const expectRefused = (answer: string, token: string, label: string): void => {
  const result = parseCandidates(answer);
  assert.equal(result.ok, false, `${label}: expected a refusal, got ${JSON.stringify(result)}`);
  if (result.ok) return;
  assert.equal(result.error.length, 1, `${label}: the refusal carries exactly one error`);
  assert.equal(
    result.error[0]?.code,
    "SCHEMA_UNSUPPORTED",
    `${label}: expected SCHEMA_UNSUPPORTED, got ${JSON.stringify(result.error)}`,
  );
  assert.ok(
    result.error[0]?.detail.includes(token),
    `${label}: the refusal must name ${token}, got ${JSON.stringify(result.error)}`,
  );
};

test("a blocked answer, a findings row outside the template and a row without its evidence are refused", () => {
  expectRefused(
    ["## BLOCKED", "Missing: the selector", "Needed to proceed: the selector", ""].join("\n"),
    "BLOCKED",
    "the blocked form",
  );

  expectRefused(
    detectionAnswer.replace("A2 Weak encapsulation: P1", "Weak encapsulation: P1"),
    "RF-1",
    "a findings row with no category prefix",
  );

  expectRefused(
    detectionAnswer.replace("Flag/enum-modeled variants: P3", "Flag/enum-modeled variants: P4"),
    "RF-3",
    "a findings row outside the priority vocabulary",
  );

  expectRefused(
    [
      "### Findings",
      "",
      "#### [RF-1] A2 Weak encapsulation: P1",
      "- Anchored in scope: `src/server/cart.ts:12` (line inside the selector)",
      "",
    ].join("\n"),
    "Evidence",
    "a findings row with no evidence bullet",
  );

  expectRefused(
    ["### Findings", "", "#### [RF-1] A2 Weak encapsulation: P1", "- Evidence:", ""].join("\n"),
    "Evidence",
    "a findings row with an empty evidence bullet",
  );

  expectRefused(
    ["## Refactor Candidates: main", "", "### Scope", "- Area: module src/server", ""].join("\n"),
    "Findings",
    "an answer with no findings section",
  );
});

// --- T37: a plan dispatch carries the sealed selector, the candidates and the conventions ---

/** The four facts the derived ticket froze for this run, each with the line it was read from. */
const conventions: RunConventions = {
  test_framework: { value: "node --test", evidence: "package.json:8" },
  test_layout_naming: { value: "test/<name>.test.ts", evidence: "AGENTS.md:12" },
  source_layout_naming: { value: "src/<name>.ts", evidence: "AGENTS.md:9" },
  full_suite_command: { value: "npm test", evidence: "package.json:9" },
};

/** The `mode: plan` envelope: the selector detection froze, the selected rows, the conventions. */
const expectedPlanPrompt = [
  "mode: plan",
  "selector:",
  "  area:",
  "    mode: area",
  "    granularity: module",
  '    targets: ["src/server"]',
  `    sealed: ${serverSeal}`,
  "candidates:",
  rf1Row,
  "",
  rf2Row,
  "conventions:",
  '  test_framework: "node --test" (evidence: package.json:8)',
  '  test_layout_naming: "test/<name>.test.ts" (evidence: AGENTS.md:12)',
  '  source_layout_naming: "src/<name>.ts" (evidence: AGENTS.md:9)',
  '  full_suite_command: "npm test" (evidence: package.json:9)',
].join("\n") + "\n";

test("a plan dispatch renders the sealed selector, the selected candidates byte for byte and the conventions with their evidence", () => {
  const parsed = parseCandidates(detectionAnswer);
  assert.equal(parsed.ok, true, `expected the answer to parse, got ${JSON.stringify(parsed)}`);
  if (!parsed.ok) return;
  const prompt = planDispatch({
    selector: { granularity: "module", targets: ["src/server"], sealed: serverSeal },
    candidates: partitionCandidates(parsed.value.candidates).plan,
    conventions,
  });
  assert.equal(prompt, expectedPlanPrompt);
});

// --- The plan status: one rule, and it is the heading the document states first ---

/** The plan texts a plan seat answers with, verbatim: one per heading its document can open with. */
const PLANNED_TEXT = ["## PLAN", "", "- Step 1: let the type that owns the state guard it.", ""].join("\n");
const BLOCKED_TEXT = ["## BLOCKED", "", "- Missing: the module boundary the round would need", ""].join("\n");
const PLANNED_THEN_BLOCKED = [PLANNED_TEXT.trimEnd(), "", BLOCKED_TEXT].join("\n");

test("a plan document that states ## BLOCKED is blocked", () => {
  assert.equal(
    planStatusOf(BLOCKED_TEXT),
    "blocked",
    "the round the seat refused to plan is the round the document refuses",
  );
});

test("a plan document that states ## PLAN is planned", () => {
  assert.equal(
    planStatusOf(PLANNED_TEXT),
    "planned",
    "the round the seat planned is the round the document plans",
  );
});

test("a plan document that states ## PLAN before ## BLOCKED is planned, because the first heading is its status", () => {
  assert.equal(
    planStatusOf(PLANNED_THEN_BLOCKED),
    "planned",
    "a document is the status of the heading it states first, and the heading below it does not overturn that",
  );
});

// --- T38: the requested count is clamped to the band the run still has ---

/** Requested count and remaining band, and what the band makes of the pair. */
const bandCases: readonly (readonly [number, number, number, boolean])[] = [
  [9, 2, 2, true], // nine asked for, two left: the band is what remains
  [4, 10, 4, false], // four asked for: the ceiling is four however much remains
  [2, 4, 2, false], // inside the band, untouched
  [0, 3, 1, true], // nothing asked for: the floor is one
  [NaN, 3, 1, true], // a request that is not a number counts as the floor
  [5, 0, 0, true], // a spent band: the chain closes instead of running again
  [0, 0, 0, false], // a spent band and nothing asked for is no disagreement
];

test("a count over the remaining band is clamped to it, and the clamp records that the two disagreed", () => {
  assert.deepEqual(
    bandCases.map(([requested, remaining]) => cycleBand(requested, remaining)),
    bandCases.map(([, , count, clamped]) => ({ count, clamped })),
  );
});

// --- The detect seat: the published contract's body, the envelope, one answer ---

interface RecordingModel {
  readonly models: Models;
  readonly provider: string;
  readonly modelId: string;
  readonly requests: (readonly Message[])[];
  answer(content: readonly FauxContentBlock[]): void;
}

function recordingModel(): RecordingModel {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  const requests: Message[][] = [];
  return {
    models,
    provider: faux.provider.id,
    modelId: faux.getModel().id,
    requests,
    answer(content) {
      faux.appendResponses([
        (context) => {
          requests.push([...context.messages]);
          return fauxAssistantMessage([...content]);
        },
      ]);
    },
  };
}

interface Workspace {
  readonly root: string;
  readonly store: string;
}

async function workspace(context: TestContext): Promise<Workspace> {
  const created = await mkdtemp(join(tmpdir(), "atelier-refactor-lane-"));
  context.after(async () => {
    await rm(created, { recursive: true, force: true });
  });
  const root = join(created, "workspace");
  await mkdir(join(root, "src/server"), { recursive: true });
  for (const [path, content] of moduleFiles) {
    await writeFile(join(root, path), content, "utf8");
  }
  return { root: await realpath(root), store: join(created, "store.sqlite") };
}

interface Observed {
  readonly setups: AttemptSetup[];
}

const observing = (): Observed => ({ setups: [] });

const recordingOpener =
  (observed: Observed): HarnessOpener =>
  async (setup, context) => {
    const harness = await Harness.open(setup.storage, setup.options, context);
    observed.setups.push(setup);
    return harness;
  };

/** The tools the change names, when it names a list of them. */
function toolNames(change: AgentChange | undefined): string[] {
  const tools = change?.tools;
  return Array.isArray(tools) ? (tools as readonly ToolRegistration[]).map((tool) => tool.name) : [];
}

/** The text one request carried, flattened, so what the seat was told is visible. */
function textOf(messages: readonly Message[]): string {
  const texts: string[] = [];
  for (const message of messages) {
    if (typeof message.content === "string") {
      texts.push(message.content);
      continue;
    }
    for (const block of message.content) {
      if (block.type === "text") texts.push(block.text);
    }
  }
  return texts.join("\n");
}

/** The seat one detection is asked through, or a failed case. */
function seatFor(
  model: RecordingModel,
  fixture: Workspace,
  instructions: string,
  open: HarnessOpener | undefined = undefined,
): RefactorSeat {
  const built: Result<RefactorSeat> = createRefactorSeat({
    instructions,
    environment: {
      [`${REFACTOR_SEAT}_PROVIDER`]: model.provider,
      [`${REFACTOR_SEAT}_MODEL`]: model.modelId,
    },
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: 3,
    ...(open === undefined ? {} : { open }),
  });
  assert.equal(built.ok, true, "a detection seat configured with a pair the client holds is built");
  if (!built.ok) throw new Error("the seat is built for a configured detection");
  return built.value;
}

test("the refactor seat runs the published contract's body as its instructions and hands back the block it answered, parsed and verbatim", async (context) => {
  assert.equal(
    REFACTOR_SEAT,
    "ATELIER_REFACTOR",
    "the detection seat's pair is named after this prefix",
  );
  assert.equal(
    REFACTOR_REFERENCES,
    "agents/coding/refactor-planner/references",
    "the detection is handed the directory its own reference files live in",
  );

  const instructions = await loadRefactorInstructions((path) => readFile(path, "utf8"));
  assert.equal(
    instructions.ok,
    true,
    `expected the contract's body, got ${JSON.stringify(instructions)}`,
  );
  if (!instructions.ok) return;
  const body = instructions.value;
  assert.ok(
    body.startsWith("You are **refactor-planner**"),
    "the body starts at the line the frontmatter block ends before",
  );
  assert.equal(
    body.includes("systemPromptMode: replace"),
    false,
    "the frontmatter block is stripped, so the seat runs with the contract and not with its metadata",
  );

  const fixture = await workspace(context);
  const dispatched = await detectionDispatch({
    areaScope: ["src/server"],
    references: REFACTOR_REFERENCES,
    git: gitListing(fixture.root, moduleListing),
  });
  assert.equal(dispatched.ok, true, `expected a dispatch, got ${JSON.stringify(dispatched)}`);
  if (!dispatched.ok) return;
  const model = recordingModel();
  const observed = observing();
  const seat = seatFor(model, fixture, body, recordingOpener(observed));

  model.answer([fauxText(detectionAnswer)]);
  const detected = await seat.detect({
    prompt: dispatched.value.prompt,
    areaScope: ["src/server"],
  });

  assert.equal(detected.ok, true, `expected a detection, got ${JSON.stringify(detected)}`);
  if (!detected.ok) return;
  assert.equal(
    detected.value.raw,
    detectionAnswer,
    "the block is kept byte for byte, so the run can record what the seat answered",
  );
  assert.deepEqual(
    detected.value.parsed.candidates.map((candidate) => candidate.id),
    ["RF-1", "RF-2", "RF-3"],
    "the candidates the parser reads are the answer's findings",
  );
  assert.deepEqual(
    detected.value.parsed.unresolved.map((finding) => finding.id),
    ["RF-U1"],
    "a finding detection could not settle travels outside the candidates",
  );

  const configured = observed.setups[0]?.agent;
  assert.equal(observed.setups.length, 1, "one conversation is opened for the one detection");
  assert.equal(configured?.instructions, body, "the conversation runs with the contract's body");
  assert.equal(configured?.cwd, fixture.root, "the seat runs in the workspace it was configured with");
  assert.deepEqual(
    toolNames(configured),
    [...SEAT_TOOL_NAMES],
    "a detection reads and answers in prose, so it is offered no answer tool at all",
  );

  const request = textOf(model.requests[0] ?? []);
  assert.ok(
    request.includes("mode: detect"),
    "the question is the mode: detect envelope the lane rendered",
  );
  assert.ok(
    request.includes(serverSeal),
    "the envelope carries the seal of the area, so the seat reads the scope it was handed",
  );
  assert.ok(
    request.includes(REFACTOR_REFERENCES),
    "the envelope names the directory the detection's own references resolve in",
  );
});

test("a detection answer the parser rejects ends with SCHEMA_UNSUPPORTED naming the defect, and no detection is invented", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatFor(model, fixture, "You are **refactor-planner**.", recordingOpener(observing()));

  model.answer([fauxText("## BLOCKED\n\n- Missing: the references directory")]);
  const detected = await seat.detect({ prompt: "mode: detect\n", areaScope: ["src/server"] });

  assert.equal(detected.ok, false, "a block with no candidates is no detection");
  if (detected.ok) return;
  assert.equal(
    detected.error[0]?.code,
    "SCHEMA_UNSUPPORTED",
    "the parser's own code is the code the seat ends with",
  );
  assert.match(
    detected.error[0]?.detail ?? "",
    /blocked form/,
    "the refusal names the defect it read",
  );
});

// --- T18b: the instructions loader fails closed on what it was handed ---

test("T18b-5: a contract the reader cannot produce is refused as SCHEMA_UNSUPPORTED naming the document, and an unterminated frontmatter keeps loadSeatPrompt's code and detail", async () => {
  const unreadable = await loadRefactorInstructions(async (path) => {
    throw new Error(`EACCES: permission denied, open '${path}'`);
  });

  assert.equal(unreadable.ok, false, "a contract that cannot be read yields no instructions");
  if (unreadable.ok) return;
  const missing = unreadable.error[0];
  assert.equal(missing?.code, "SCHEMA_UNSUPPORTED");
  assert.match(
    missing?.detail ?? "",
    /agents\/coding\/refactor-planner\/AGENT\.md/,
    "the refusal names the contract it could not read",
  );

  const unterminated = "---\nname: refactor-planner\ndescription: detection\n\n# Refactor\n";
  const expected = loadSeatPrompt(unterminated);
  assert.equal(expected.ok, false, "the case rests on loadSeatPrompt refusing this document");
  if (expected.ok) return;

  const refused = await loadRefactorInstructions(async () => unterminated);

  assert.equal(refused.ok, false, "a document whose frontmatter never closes yields no instructions");
  if (refused.ok) return;
  assert.equal(
    refused.error[0]?.code,
    expected.error[0]?.code,
    "the loader keeps the code loadSeatPrompt answered with",
  );
  assert.equal(
    refused.error[0]?.detail,
    expected.error[0]?.detail,
    "the loader keeps the detail loadSeatPrompt answered with",
  );
});
