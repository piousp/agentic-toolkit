import assert from "node:assert/strict";
import { test } from "node:test";

import { sha256Hex } from "../src/bytes.ts";
import type { GitResult, GitRunner } from "../src/guards.ts";
import {
  cycleBand,
  detectionDispatch,
  parseCandidates,
  partitionCandidates,
  planDispatch,
} from "../src/refactorLane.ts";
import type { RunConventions } from "../src/schema.ts";

// --- Fixtures: a git that answers from one fixed listing, and the area the goal declared ---

const referencesDirectory = "agents/coding/refactor-planner/references";

/** One `git ls-files -s` listing: `<mode> <blob-sha> <stage>\t<path>` per tracked file. */
const listing = (entries: readonly (readonly [string, string])[]): string =>
  entries.map(([path, blob]) => `100644 ${blob} 0\t${path}`).join("\n") + "\n";

/** A git runner answering every command with one fixed result, recording what it ran. */
const gitAnswering = (result: GitResult, calls: string[][] = []): GitRunner => ({
  root: "workspace",
  run: async (args) => {
    calls.push([...args]);
    return result;
  },
});

const serverListing = listing([
  ["src/server/router.ts", "5c2b1a09f8e7d6c5b4a3928170f6e5d4c3b2a190"],
  ["src/server/cart.ts", "9f8e7d6c5b4a3928170f6e5d4c3b2a1905c2b1a09"],
]);

const repositoryListing = listing([
  ["src/atelier.ts", "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"],
  ["README.md", "0f9e8d7c6b5a49382716f5e4d3c2b1a09f8e7d6c"],
]);

/** The manifest detection seals: one line per tracked file, sorted by path, two spaces. */
const serverManifest = [
  "9f8e7d6c5b4a3928170f6e5d4c3b2a1905c2b1a09  src/server/cart.ts",
  "5c2b1a09f8e7d6c5b4a3928170f6e5d4c3b2a190  src/server/router.ts",
].join("\n") + "\n";

const repositoryManifest = [
  "0f9e8d7c6b5a49382716f5e4d3c2b1a09f8e7d6c  README.md",
  "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d  src/atelier.ts",
].join("\n") + "\n";

const serverSeal = sha256Hex(serverManifest);
const repositorySeal = sha256Hex(repositoryManifest);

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

test("a detect dispatch renders the area selector the goal declared and the seal of the tracked files", async () => {
  const moduleCalls: string[][] = [];
  const moduleScope = await detectionDispatch({
    areaScope: ["src/server"],
    references: referencesDirectory,
    git: gitAnswering({ status: 0, stdout: serverListing, stderr: "" }, moduleCalls),
  });
  assert.equal(moduleScope.ok, true, `expected a dispatch, got ${JSON.stringify(moduleScope)}`);
  if (!moduleScope.ok) return;
  assert.deepEqual(moduleScope.value, {
    prompt: detectEnvelope("module", ["src/server"], serverSeal),
    selector: { granularity: "module", targets: ["src/server"], sealed: serverSeal },
  });
  assert.deepEqual(moduleCalls, [["ls-files", "-s", "--", "src/server"]]);

  const repositoryCalls: string[][] = [];
  const repositoryScope = await detectionDispatch({
    areaScope: [""],
    references: referencesDirectory,
    git: gitAnswering({ status: 0, stdout: repositoryListing, stderr: "" }, repositoryCalls),
  });
  assert.equal(
    repositoryScope.ok,
    true,
    `expected a dispatch, got ${JSON.stringify(repositoryScope)}`,
  );
  if (!repositoryScope.ok) return;
  assert.deepEqual(repositoryScope.value, {
    prompt: detectEnvelope("repository", [""], repositorySeal),
    selector: { granularity: "repository", targets: [""], sealed: repositorySeal },
  });
  assert.deepEqual(repositoryCalls, [["ls-files", "-s"]]);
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
