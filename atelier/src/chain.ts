import { stat } from "node:fs/promises";
import { basename, dirname, join } from "node:path";

import type { RunView } from "./pipeline.ts";
import { openProjection } from "./runtime.ts";
import type { DocumentResult, RunDoc } from "./schema.ts";

/** The reader a chain round's view comes from: the caller's own, over the store it is handed. */
export type RoundReader = (store: string) => Promise<RunView | null>;

/** One round of the chain: the place it holds, the run it carries and the view of that run. */
export interface ChainRound {
  readonly round: number;
  readonly runId: string;
  readonly store: string;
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
  if (!(await holdsStore(store))) return null;
  const projection = await openProjection(store);
  try {
    return (await projection.show()).run;
  } finally {
    await projection.close();
  }
}

/** A chain that cannot close: the code names the invariant and the detail the store that broke it. */
function inconsistent(detail: string): DocumentResult<ChainView | null> {
  return { ok: false, error: [{ code: "STORE_INCONSISTENT", detail }] };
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
  const rounds: ChainRound[] = [];
  let current: string | null = store;
  let chainId = "";
  let expected: number | null = null;
  while (current !== null) {
    const run = await runDocOf(current);
    if (run === null) {
      if (rounds.length === 0) return { ok: true, value: null };
      return inconsistent(`the store the chain follows holds no run: ${current}`);
    }
    if (rounds.length === 0) {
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
    rounds.push({ round: run.round, runId: run.runId, store: current, view });
    expected = run.round - 1;
    current = run.previousStore;
  }
  return { ok: true, value: { chainId, rounds: rounds.reverse() } };
}
