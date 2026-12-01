import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { access, mkdir, mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test, type TestContext } from "node:test";

import { createModels } from "@earendil-works/pi-ai";
import type { Models } from "@earendil-works/pi-ai";

import { chainView, nextStorePath } from "../src/chain.ts";
import type { RoundReader } from "../src/chain.ts";
import type { CommandRunner, GitRunner } from "../src/guards.ts";
import { showRun } from "../src/pipeline.ts";
import type { PipelineOptions } from "../src/pipeline.ts";
import { openRuntime } from "../src/runtime.ts";

/** A throwaway directory, removed with the test. */
async function throwawayDirectory(context: TestContext): Promise<string> {
  const directory = await mkdtemp(join(tmpdir(), "atelier-chain-"));
  context.after(async () => {
    await rm(directory, { recursive: true, force: true });
  });
  return directory;
}

const REQUEST = "Carry the goal into the next round.";
const AT = "2026-01-01T00:00:00.000Z";
const BASE_COMMIT = "a".repeat(40);
const CHAIN_ID = "chain-1";

const sha256 = (text: string): string => createHash("sha256").update(text, "utf8").digest("hex");

/** One round's place in the chain, as the run document holds it. */
interface RoundLink {
  readonly round: number;
  readonly runId: string;
  readonly previousRunId: string | null;
  readonly previousStore: string | null;
  readonly chainId?: string;
}

/** A real store holding one run, in the round directory its own path names. */
async function createRound(store: string, link: RoundLink): Promise<void> {
  await mkdir(dirname(store), { recursive: true });
  const runtime = await openRuntime(store, { restartLimit: 1 });
  try {
    await runtime.create({
      runId: link.runId,
      chainId: link.chainId ?? CHAIN_ID,
      round: link.round,
      previousRunId: link.previousRunId,
      previousStore: link.previousStore,
      request: REQUEST,
      requestSha256: sha256(REQUEST),
      expectedBranch: "feat/chain",
      baseCommit: BASE_COMMIT,
      at: AT,
    });
  } finally {
    await runtime.close();
  }
}

/** The artifacts one driven round was judged and closed on, as the case computes them: two distinct hashes. */
const JUDGED = sha256("the change the decision seat judged");
const SEAL = sha256("the area the detection detected");

/**
 * Drive one round through the phases the pipeline walks and close it: four advances,
 * each recorded against its own artifact, and the closure against the seal it closed
 * with, so the store holds the receipts and the judgement the chain view reads.
 */
async function driveRound(store: string): Promise<void> {
  const runtime = await openRuntime(store, { restartLimit: 1 });
  try {
    for (let advance = 1; advance <= 4; advance += 1) {
      const run = (await runtime.show()).run;
      if (run === null) throw new Error("the fixture holds no run to advance");
      await runtime.commit({
        requestId: `advance ${advance}`,
        expectedRevision: run.revision,
        artifactSha256: advance === 4 ? JUDGED : sha256(`the artifact of advance ${advance}`),
        outcome: "advanced",
        execution: "idle",
        at: AT,
      });
    }
    const run = (await runtime.show()).run;
    if (run === null) throw new Error("the fixture holds no run to close");
    await runtime.commit({
      requestId: "close the round",
      expectedRevision: run.revision,
      artifactSha256: SEAL,
      outcome: "completed",
      execution: "idle",
      judgement: { kind: "verdict", verdict: "verified", artifactSha256: SEAL },
      at: AT,
    });
  } finally {
    await runtime.close();
  }
}

/** The candidate block a round's detection answered with: one candidate, the id the ending names. */
const ONE_CANDIDATE = [
  "### Findings",
  "",
  "#### [RF-1] A2 Weak encapsulation: P1",
  "- Evidence: `src/greeting.ts:1` (the module state is reachable)",
  "",
].join("\n");

/** The plan texts a plan seat answers with, verbatim: the round planned, the round refused, and both in one document. */
const PLANNED_PLAN = ["## PLAN", "", "- Step 1: let the type that owns the state guard it.", ""].join("\n");
const BLOCKED_PLAN = ["## BLOCKED", "", "- Missing: the module boundary the round would need", ""].join("\n");
const PLANNED_THEN_BLOCKED = [PLANNED_PLAN.trimEnd(), "", BLOCKED_PLAN].join("\n");

/**
 * Close one round the way the pipeline closes a round that found candidates: the block the
 * detection answered with, the plan the plan seat answered with, then the closure.
 */
async function closeRoundWith(store: string, plan: string): Promise<void> {
  const runtime = await openRuntime(store, { restartLimit: 1 });
  try {
    await runtime.recordCandidates({ text: ONE_CANDIDATE });
    await runtime.recordPlan({ text: plan });
    const run = (await runtime.show()).run;
    if (run === null) throw new Error("the fixture holds no run to close");
    await runtime.commit({
      requestId: "close the round",
      expectedRevision: run.revision,
      artifactSha256: SEAL,
      outcome: "completed",
      execution: "idle",
      judgement: { kind: "verdict", verdict: "verified", artifactSha256: SEAL },
      at: AT,
    });
  } finally {
    await runtime.close();
  }
}

/**
 * A round that planned and that no round followed: the view refuses to name an ending at all,
 * because a round that planned is not the refusal the plan seat's blocked form ends a chain with.
 */
function expectNotRefused(result: Awaited<ReturnType<typeof chainView>>, label: string): void {
  assert.equal(result.ok, false, `${label}, so the view names the contradiction`);
  if (result.ok) return;
  assert.deepEqual(
    result.error.map((entry) => entry.code),
    ["STORE_INCONSISTENT"],
    `${label}: the chain holds no count to say why no round followed it, and the record is what the view blames`,
  );
}

/** Three rounds of one chain, each store a sibling directory built from the round before it. */
async function threeRoundChain(directory: string): Promise<readonly [string, string, string]> {
  const first = join(directory, "round-1", "run.sqlite");
  await createRound(first, { round: 1, runId: "run-1", previousRunId: null, previousStore: null });
  const second = nextStorePath(first, 1);
  await createRound(second, { round: 2, runId: "run-2", previousRunId: "run-1", previousStore: first });
  const third = nextStorePath(second, 2);
  await createRound(third, { round: 3, runId: "run-3", previousRunId: "run-2", previousStore: second });
  return [first, second, third];
}

const MODELS: Models = createModels();

/** A view shells out to nothing: a git or command call is a test failure, not a delay. */
const shellingOutIsRefused = async (): Promise<never> => {
  throw new Error("showing a chain round shells out to nothing");
};

const GIT: GitRunner = { root: ".", run: shellingOutIsRefused };
const COMMANDS: CommandRunner = { root: ".", run: shellingOutIsRefused };

/** The reader the real caller passes: the run's own view, over the store it is asked about. */
const read: RoundReader = (store) =>
  showRun({
    workspace: dirname(dirname(store)),
    store,
    git: GIT,
    runner: COMMANDS,
    environment: {},
    models: MODELS,
    restartLimit: 1,
    clock: () => AT,
  } satisfies PipelineOptions);

test("the next round's store is a sibling directory named after the round it holds, computed without touching the file system", async (context) => {
  const directory = await throwawayDirectory(context);
  const store = join(directory, "round-2", "run.sqlite");
  const next = nextStorePath(store, 2);

  assert.equal(next, join(directory, "round-3", "run.sqlite"), "the store after round 2 is the store of round 3");
  assert.equal(
    nextStorePath("/base/round-2/run.sqlite", 2),
    "/base/round-3/run.sqlite",
    "the store after round 2 is the store of round 3, beside round 2 and not inside it",
  );
  assert.equal(
    nextStorePath(store, 5),
    join(directory, "round-6", "run.sqlite"),
    "the round the caller read drives the name, never the name of the directory the store sits in",
  );
  assert.equal(
    dirname(dirname(next)),
    directory,
    "the next round's directory hangs from the same base, never from the current one",
  );
  await assert.rejects(
    access(join(directory, "round-3")),
    "computing the path reads nothing, checks nothing and creates nothing",
  );
});

test("a store that holds no run is no chain at all, whether its file is missing or holds nothing", async (context) => {
  const directory = await throwawayDirectory(context);
  const missing = join(directory, "round-1", "run.sqlite");
  const empty = join(directory, "round-8", "run.sqlite");
  await mkdir(dirname(empty), { recursive: true });
  const runtime = await openRuntime(empty, { restartLimit: 1 });
  await runtime.close();

  for (const store of [missing, empty]) {
    const result = await chainView(store, read);
    assert.equal(result.ok, true, `a store that holds no run is not a refusal: ${store}`);
    if (!result.ok) return;
    assert.equal(result.value, null, `a store that holds no run has no chain: ${store}`);
  }
});

test("a chain whose link leads to a store holding no run is refused instead of ending early", async (context) => {
  const directory = await throwawayDirectory(context);

  const emptyChain = join(directory, "empty-link");
  const empty = join(emptyChain, "round-1", "run.sqlite");
  await mkdir(dirname(empty), { recursive: true });
  const schemaOnly = await openRuntime(empty, { restartLimit: 1 });
  await schemaOnly.close();
  const overEmpty = join(emptyChain, "round-2", "run.sqlite");
  await createRound(overEmpty, { round: 2, runId: "run-2", previousRunId: "run-1", previousStore: empty });

  const absentChain = join(directory, "absent-link");
  const absent = join(absentChain, "round-1", "run.sqlite");
  const overAbsent = join(absentChain, "round-2", "run.sqlite");
  await createRound(overAbsent, { round: 2, runId: "run-2", previousRunId: "run-1", previousStore: absent });

  for (const store of [overEmpty, overAbsent]) {
    const result = await chainView(store, read);
    assert.equal(result.ok, false, `a chain cannot close over a store holding no run: ${store}`);
    if (result.ok) return;
    assert.deepEqual(
      result.error.map((entry) => entry.code),
      ["STORE_INCONSISTENT"],
      `the refusal names the store the chain cannot read: ${store}`,
    );
  }
});

test("a round that follows a round other than the one before it is refused, never spliced in", async (context) => {
  const directory = await throwawayDirectory(context);
  const first = join(directory, "round-1", "run.sqlite");
  await createRound(first, { round: 1, runId: "run-1", previousRunId: null, previousStore: null });
  const third = join(directory, "round-3", "run.sqlite");
  await createRound(third, { round: 3, runId: "run-3", previousRunId: "run-1", previousStore: first });

  const result = await chainView(third, read);

  assert.equal(result.ok, false, "round 3 that follows round 1 leaves round 2 out, so the chain cannot close");
  if (result.ok) return;
  assert.deepEqual(
    result.error.map((entry) => entry.code),
    ["STORE_INCONSISTENT"],
    "the refusal names the round that does not fit",
  );
});

test("a round whose document names another chain is refused, so two chains never merge into one view", async (context) => {
  const directory = await throwawayDirectory(context);
  const first = join(directory, "round-1", "run.sqlite");
  await createRound(first, { round: 1, runId: "run-1", previousRunId: null, previousStore: null });
  const second = join(directory, "round-2", "run.sqlite");
  await createRound(second, {
    round: 2,
    runId: "run-2",
    previousRunId: "run-1",
    previousStore: first,
    chainId: "chain-2",
  });

  const result = await chainView(second, read);

  assert.equal(result.ok, false, "the rounds behind a store belong to its chain, and to nothing else");
  if (result.ok) return;
  assert.deepEqual(
    result.error.map((entry) => entry.code),
    ["STORE_INCONSISTENT"],
    "the refusal names the chain that does not match",
  );
});

test("a round above the first that follows no store is refused, so no chain is invented behind it", async (context) => {
  const directory = await throwawayDirectory(context);
  const second = join(directory, "round-2", "run.sqlite");
  await createRound(second, { round: 2, runId: "run-2", previousRunId: null, previousStore: null });

  const result = await chainView(second, read);

  assert.equal(result.ok, false, "round 2 that follows nothing is a round torn out of a chain, not a chain of one");
  if (result.ok) return;
  assert.deepEqual(
    result.error.map((entry) => entry.code),
    ["STORE_INCONSISTENT"],
    "the refusal names the round that lost its store",
  );
});

test("the chain view walks a store back to round 1 and returns every round in order, each with its own view", async (context) => {
  const directory = await throwawayDirectory(context);
  const [first, second, third] = await threeRoundChain(directory);

  const result = await chainView(third, read);

  assert.equal(result.ok, true, "a chain that closes is not a refusal");
  if (!result.ok) return;
  const chain = result.value;
  assert.notEqual(chain, null, "the store holds a run, so it holds a chain");
  if (chain === null) return;

  assert.equal(chain.chainId, CHAIN_ID, "the chain id is the one every round's document holds");
  assert.deepEqual(
    chain.rounds.map((round) => round.round),
    [1, 2, 3],
    "the walk returns round 1 first, whatever store it started from",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.runId),
    ["run-1", "run-2", "run-3"],
    "each round carries the run its own document names",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.store),
    [first, second, third],
    "each round carries the store the walk reached, the given one last",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.view.runId),
    ["run-1", "run-2", "run-3"],
    "every round carries the view the reader returned for its store",
  );
  assert.deepEqual(
    chain.rounds.map((round) => round.view.request),
    [REQUEST, REQUEST, REQUEST],
    "the views are the run documents' own, not a second reading of the chain facts",
  );

  const fromTheMiddle = await chainView(second, read);
  assert.equal(fromTheMiddle.ok, true, "a store in the middle of a chain closes the rounds behind it");
  if (!fromTheMiddle.ok) return;
  const middle = fromTheMiddle.value;
  assert.notEqual(middle, null, "the middle store holds a run, so it holds a chain");
  if (middle === null) return;
  assert.deepEqual(
    middle.rounds.map((round) => round.round),
    [1, 2],
    "the walk starts at the store it was given and never reaches the rounds ahead of it",
  );
});

test("T52: a round carries the hash the decision seat judged and the seal it closed with, and a round the pipeline did not write carries null for both", async (context) => {
  const directory = await throwawayDirectory(context);
  const first = join(directory, "round-1", "run.sqlite");
  await createRound(first, { round: 1, runId: "run-1", previousRunId: null, previousStore: null });
  const second = nextStorePath(first, 1);
  await createRound(second, { round: 2, runId: "run-2", previousRunId: "run-1", previousStore: first });
  await driveRound(second);

  const result = await chainView(second, read);

  assert.equal(result.ok, true, "a chain that closes is not a refusal");
  if (!result.ok) return;
  const chain = result.value;
  assert.notEqual(chain, null, "the store holds a run, so it holds a chain");
  if (chain === null) return;
  assert.deepEqual(
    chain.rounds.map((round) => round.store),
    [first, second],
    "both rounds are listed in order, each with its store",
  );

  const [opened, driven] = chain.rounds;
  assert.equal(
    opened?.judgedArtifactSha256,
    null,
    "a store the pipeline did not write left no receipt, so the round carries null and guesses no artifact",
  );
  assert.equal(
    opened?.sealedArtifactSha256,
    null,
    "and it recorded no judgement, so the seal it closed with is null too",
  );
  assert.equal(
    driven?.judgedArtifactSha256,
    JUDGED,
    "the artifact the decision seat judged is the one the receipt of the verdict advance names",
  );
  assert.equal(
    driven?.sealedArtifactSha256,
    SEAL,
    "the artifact the round closed with is the seal the judgement recorded",
  );
  assert.equal(
    driven?.view.judgement?.artifactSha256,
    SEAL,
    "the seal is read from the judgement the store holds, and from nothing else",
  );

  const bare = await chainView(first, read);
  assert.equal(bare.ok, true, "the first round alone is a chain of one");
  if (!bare.ok) return;
  assert.deepEqual(
    bare.value?.rounds.map((round) => round.judgedArtifactSha256),
    [null],
    "a round with no verdict advance carries null, not a hash computed from something else",
  );
});

test("a plan document that states ## PLAN before ## BLOCKED planned the round, so the chain view does not end it refused", async (context) => {
  const directory = await throwawayDirectory(context);
  const store = join(directory, "round-1", "run.sqlite");
  await createRound(store, { round: 1, runId: "run-1", previousRunId: null, previousStore: null });
  await closeRoundWith(store, PLANNED_THEN_BLOCKED);

  expectNotRefused(
    await chainView(store, read),
    "the heading the plan opened with says it planned, and the refusal below it does not overturn that",
  );
});

test("a plan document that states ## BLOCKED ended the round refused, with the ids the round found", async (context) => {
  const directory = await throwawayDirectory(context);
  const store = join(directory, "round-1", "run.sqlite");
  await createRound(store, { round: 1, runId: "run-1", previousRunId: null, previousStore: null });
  await closeRoundWith(store, BLOCKED_PLAN);

  const result = await chainView(store, read);

  assert.equal(result.ok, true, "a chain that closed is not a refusal");
  if (!result.ok) return;
  assert.deepEqual(
    result.value?.rounds.map((round) => round.ending),
    [{ kind: "refused", candidates: ["RF-1"] }],
    "a round the plan seat refused to plan is the round the chain ended refused, with the ids it found",
  );
});

test("a plan document that states ## PLAN planned the round, so the chain view does not end it refused", async (context) => {
  const directory = await throwawayDirectory(context);
  const store = join(directory, "round-1", "run.sqlite");
  await createRound(store, { round: 1, runId: "run-1", previousRunId: null, previousStore: null });
  await closeRoundWith(store, PLANNED_PLAN);

  expectNotRefused(
    await chainView(store, read),
    "a plan the seat wrote is not the refusal the blocked form is",
  );
});

