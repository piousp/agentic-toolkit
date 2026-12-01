import { stat } from "node:fs/promises";
import { basename, dirname, join } from "node:path";

import type { RunView } from "./pipeline.ts";
import { parseCandidates } from "./refactorLane.ts";
import { openProjection } from "./runtime.ts";
import type { RuntimeView } from "./runtime.ts";
import { PHASES } from "./schema.ts";
import type { DocumentResult, RunDoc, RunTransition } from "./schema.ts";

/** The reader a chain round's view comes from: the caller's own, over the store it is handed. */
export type RoundReader = (store: string) => Promise<RunView | null>;

/** How a round ended: the reason the record gives for the chain stopping there. */
export type ChainEnding =
  | { readonly kind: "followed" }
  | { readonly kind: "nothing" }
  | { readonly kind: "spent"; readonly candidates: readonly string[] }
  | { readonly kind: "refused"; readonly candidates: readonly string[] };

/** One round of the chain: the place it holds, the run it carries and the view of that run. */
export interface ChainRound {
  readonly round: number;
  readonly runId: string;
  readonly store: string;
  /**
   * The artifact the decision seat judged in this round: the hash the receipt of the
   * verdict advance names, or null when no receipt of that transition is on record.
   */
  readonly judgedArtifactSha256: string | null;
  /** The artifact this round closed with: the seal its judgement records, or null when it closed on none. */
  readonly sealedArtifactSha256: string | null;
  /** How this round ended, or null when the record does not say. */
  readonly ending: ChainEnding | null;
  readonly view: RunView;
}

/** The chain one store belongs to, from round 1 up to the store the walk started at. */
export interface ChainView {
  readonly chainId: string;
  readonly rounds: readonly ChainRound[];
}

/**
 * The store of the round that follows the given one: the sibling directory named
 * after that round, holding the same file name. The round is the caller's, read
 * from the run document, and the path is string arithmetic alone.
 */
export function nextStorePath(store: string, round: number): string {
  return join(dirname(dirname(store)), `round-${round + 1}`, basename(store));
}

/** Whether a store file is there at all: a path that is not is a store holding nothing. */
async function holdsStore(store: string): Promise<boolean> {
  try {
    await stat(store);
    return true;
  } catch (error) {
    if ((error as { code?: string }).code === "ENOENT") return false;
    throw error;
  }
}

/** The run document one store holds, read through the read-only projection. */
export async function runDocOf(store: string): Promise<RunDoc | null> {
  return (await recordOf(store))?.run ?? null;
}

/** One store's whole record, read through the read-only projection, or null when the store file is not there. */
async function recordOf(store: string): Promise<RuntimeView | null> {
  if (!(await holdsStore(store))) return null;
  const projection = await openProjection(store);
  try {
    return await projection.show();
  } finally {
    await projection.close();
  }
}

/** The advance out of the verdict phase: the transition the decision seat's judgement was recorded against. */
const VERDICT_ADVANCE = PHASES.indexOf("verdict") + 1;

/** The revision the advance out of the verdict phase produced, or null when the record holds none. */
function verdictAdvanceRevision(history: readonly RunTransition[]): number | null {
  let advances = 0;
  for (const entry of history) {
    if (entry.outcome !== "advanced") continue;
    advances += 1;
    if (advances === VERDICT_ADVANCE) return entry.revision;
  }
  return null;
}

/** The artifact the decision seat judged: the one the verdict advance's receipt was recorded against. */
function judgedArtifactOf(view: RunView): string | null {
  const revision = verdictAdvanceRevision(view.history);
  if (revision === null) return null;
  return view.receipts.find((receipt) => receipt.revision === revision)?.artifactSha256 ?? null;
}

/** The artifact the round closed with: the seal the judgement recorded, or null when it closed on none. */
function sealedArtifactOf(view: RunView): string | null {
  return view.judgement?.artifactSha256 ?? null;
}

/** A chain that cannot close: the code names the invariant and the detail the store that broke it. */
function inconsistent<T>(detail: string): DocumentResult<T> {
  return { ok: false, error: [{ code: "STORE_INCONSISTENT", detail }] };
}

/** The candidates one round's detection answered with, or null when the store recorded no block for the round. */
function detectedOf(record: RuntimeView): DocumentResult<readonly string[] | null> {
  const text = record.candidates.at(-1)?.text;
  if (text === undefined) return { ok: true, value: null };
  const parsed = parseCandidates(text);
  if (!parsed.ok) {
    return inconsistent(
      `the candidates block on record is no block this build can read: ${parsed.error[0]?.detail ?? "the parser named no defect"}`,
    );
  }
  return { ok: true, value: parsed.value.candidates.map((candidate) => candidate.id) };
}

/** The count the chain runs, read from the `cycles` row round 1 recorded, or null when the store holds none. */
function cyclesOf(record: RuntimeView): number | null {
  let count: number | null = null;
  for (const row of record.decisions) {
    if (row.document.decision === "cycles") count = row.document.count;
  }
  return count;
}

/**
 * Whether the round's newest plan is the planner's blocked form. The lane reads the same
 * heading when the seat answers, and keeps that reader to itself, so the persisted text
 * is read here with this copy of the form.
 */
const BLOCKED_HEADING = /^##\s+BLOCKED\s*$/;

function blockedPlan(record: RuntimeView): boolean {
  const text = record.plans.at(-1)?.text;
  return text !== undefined && text.split("\n").some((line) => BLOCKED_HEADING.test(line));
}

/** How the last round of a chain ended, as its own record and the chain's count say. */
function endingOf(entry: Walked, budget: number | null): DocumentResult<ChainEnding | null> {
  if (entry.run.lifecycle.status !== "completed") return { ok: true, value: null };
  const detected = detectedOf(entry.record);
  if (!detected.ok) return detected;
  if (detected.value === null) return { ok: true, value: null };
  if (detected.value.length === 0) return { ok: true, value: { kind: "nothing" } };
  if (budget !== null && entry.run.round >= budget) {
    return { ok: true, value: { kind: "spent", candidates: detected.value } };
  }
  if (blockedPlan(entry.record)) {
    return { ok: true, value: { kind: "refused", candidates: detected.value } };
  }
  return inconsistent(
    budget === null
      ? `round ${entry.run.round} found ${detected.value.join(", ")}, no round followed it, and the chain holds no cycle count to say why: the record contradicts itself`
      : `round ${entry.run.round} found ${detected.value.join(", ")}, no round followed it, and the chain's count of ${budget} leaves ${budget - entry.run.round} round(s) it did not spend: the record contradicts itself`,
  );
}

/** One round as the walk reached it: the run document, the store's record and the view of that run. */
interface Walked {
  readonly run: RunDoc;
  readonly store: string;
  readonly record: RuntimeView;
  readonly view: RunView;
}

/**
 * The chain the given store belongs to: every round behind it, round 1 first, each
 * with the view the caller's reader returned for its own store. The links are the
 * run documents' and nothing else, so the walk and the reader never disagree about
 * which store a round lives in.
 */
export async function chainView(
  store: string,
  read: RoundReader,
): Promise<DocumentResult<ChainView | null>> {
  const walked: Walked[] = [];
  let current: string | null = store;
  let chainId = "";
  let expected: number | null = null;
  while (current !== null) {
    const record = await recordOf(current);
    const run = record?.run ?? null;
    if (record === null || run === null) {
      if (walked.length === 0) return { ok: true, value: null };
      return inconsistent(`the store the chain follows holds no run: ${current}`);
    }
    if (walked.length === 0) {
      chainId = run.chainId;
    } else if (run.chainId !== chainId) {
      return inconsistent(`the store ${current} belongs to chain ${run.chainId}, not to ${chainId}`);
    }
    if (run.round > 1 && run.previousStore === null) {
      return inconsistent(`the store ${current} holds round ${run.round} and follows no store`);
    }
    if (expected !== null && run.round !== expected) {
      return inconsistent(
        `the store ${current} holds round ${run.round}, not the round ${expected} the chain needs`,
      );
    }
    const view = await read(current);
    if (view === null) return inconsistent(`the reader returned no view for the store ${current}`);
    walked.push({ run, store: current, record, view });
    expected = run.round - 1;
    current = run.previousStore;
  }
  const ordered = walked.reverse();
  const first = ordered[0];
  const budget = first === undefined ? null : cyclesOf(first.record);
  const rounds: ChainRound[] = [];
  for (const entry of ordered) {
    const ending: DocumentResult<ChainEnding | null> =
      entry === ordered.at(-1)
        ? endingOf(entry, budget)
        : { ok: true, value: { kind: "followed" } };
    if (!ending.ok) return ending;
    rounds.push({
      round: entry.run.round,
      runId: entry.run.runId,
      store: entry.store,
      judgedArtifactSha256: judgedArtifactOf(entry.view),
      sealedArtifactSha256: sealedArtifactOf(entry.view),
      ending: ending.value,
      view: entry.view,
    });
  }
  return { ok: true, value: { chainId, rounds } };
}
