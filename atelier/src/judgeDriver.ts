/**
 * The judge's model boundary: the pair it runs with, read from the environment,
 * and the driver that consults it.
 *
 * `src/judge.ts` declares what a judgement is, the evidence it is handed and the
 * closed surface it may reach, and asks for a driver that opens one conversation
 * per judgement and answers one question in it. This module is that driver: the
 * two variables the judge's pair is read from, the refusal a pair the catalog does
 * not hold earns, and one `Harness` per judgement over the run's store.
 *
 * Three things hold here, and none of them is a literal in the shell:
 *
 * - The pair is read from the environment and from nothing else. Both halves are
 *   required, so a judge never runs on whichever account this repository happened
 *   to be written on, and a pair the model client does not hold is refused before
 *   a conversation exists: the run is blocked at its model boundary instead of
 *   reaching a consultation that cannot answer.
 * - The refusal is the code the model boundary already uses, MODEL_UNAVAILABLE,
 *   so a caller cannot tell a worker whose pair is missing from a judge whose pair
 *   is: both are the same missing boundary, and both are blocked, never refused.
 * - The surface is installed in a registry of its own through
 *   `installJudgeSurface`, which refuses any tool the judge may not be handed, and
 *   the conversation is created in the same SQLite file the run is kept in, so an
 *   auditor reopens the store and finds what the judge read and answered.
 */

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import type { Context } from "@earendil-works/chord/context";
import type { Models } from "@earendil-works/pi-ai";
import { Harness, createRegistry } from "@earendil-works/pi-durable";
import type {
  AgentChange,
  Conversation,
  ModelRef,
  ToolRegistration,
} from "@earendil-works/pi-durable";
import { NodeExecutionEnv } from "@earendil-works/pi-durable/env/node";

import type { ModelLibrary } from "./agents.ts";
import {
  openAttemptStore,
  recordRestartLimit,
  settledAnswer,
  surfaceOf,
} from "./harness.ts";
import type { AttemptStore } from "./harness.ts";
import { JudgeRefused, installJudgeSurface } from "./judge.ts";
import type { JudgeConversation, JudgeDriver } from "./judge.ts";
import type { JudgeSeat } from "./pipeline.ts";
import type { Result, ValidationError } from "./schema.ts";

/** The variable the judge's provider is read from. */
export const JUDGE_PROVIDER_VARIABLE = "ATELIER_JUDGE_PROVIDER";

/** The variable the judge's model is read from. */
export const JUDGE_MODEL_VARIABLE = "ATELIER_JUDGE_MODEL";

/**
 * Resolve the pair the judge runs with, from the environment and from nothing
 * else.
 *
 * Both halves are required, and a pair the model client does not hold is refused
 * the same way: a judgement that would run without a model produces no verdict,
 * and the run would be blocked later for a reason the caller could no longer fix
 * from the environment it started with.
 */
export function resolveJudgeModel(
  environment: Readonly<Record<string, string | undefined>>,
  library: ModelLibrary,
): Result<ModelRef> {
  const provider = readVariable(environment, JUDGE_PROVIDER_VARIABLE);
  const modelId = readVariable(environment, JUDGE_MODEL_VARIABLE);
  const missing = [
    provider === undefined ? JUDGE_PROVIDER_VARIABLE : null,
    modelId === undefined ? JUDGE_MODEL_VARIABLE : null,
  ].filter((name): name is string => name !== null);
  if (provider === undefined || modelId === undefined) {
    return unavailable(
      `the judge's model is not configured: ${missing.join(" and ")} ${missing.length === 1 ? "is" : "are"} unset, and no default is chosen`,
    );
  }
  if (library.getModel(provider, modelId) === undefined) {
    return unavailable(
      `the model client holds no ${provider}/${modelId} for the judge, and no other pair is substituted`,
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

/** The refusal a judge without a usable model ends with. */
function unavailable(detail: string): Result<never> {
  return { ok: false, error: [{ code: "MODEL_UNAVAILABLE", detail }] };
}

/** What the shell hands the judge's boundary: the environment, the client, and the run it is kept in. */
export interface JudgeSeatOptions {
  /** The environment variables the judge's pair is read from, and nothing else. */
  readonly environment: Readonly<Record<string, string | undefined>>;
  /** The model client every consultation's generation runs through. */
  readonly models: Models;
  /** The workspace the judge reads, which it may not change. */
  readonly workspace: string;
  /** The run's store: the file this driver keeps the judgement's conversation in. */
  readonly store: string;
  /** Where the resolved pair must exist. Default: the model client itself. */
  readonly library?: ModelLibrary;
  /**
   * How many times one judgement may be cut off before the package ends it. The
   * run hands its own count here through the seat it builds for the run, and the
   * conversation records it, so a judgement never runs on a limit this build
   * picked for itself. A seat built without one — a caller consulting a boundary
   * outside a run — records no limit, which is what the record reads as null.
   */
  readonly restartLimit?: number;
  /** The cancellation context every Harness call takes. Default: `BACKGROUND_CONTEXT`. */
  readonly context?: Context;
}

/**
 * The seat one run's judgements are consulted through: the pair the judge
 * declares, and the driver that opens one conversation per judgement.
 *
 * The pair is resolved here, once: a judge whose half is unset, or whose pair the
 * client does not hold, yields no seat, so a run whose judgements could not be
 * consulted is blocked at its model boundary before a conversation exists.
 */
export function createJudgeSeat(options: JudgeSeatOptions): Result<JudgeSeat> {
  const resolved = resolveJudgeModel(options.environment, options.library ?? options.models);
  if (!resolved.ok) return resolved;
  const model = resolved.value;
  const workspace = options.workspace;
  const context = options.context ?? BACKGROUND_CONTEXT;
  const restartLimit = options.restartLimit;
  return {
    ok: true,
    value: {
      model,
      /**
       * The same seat, built for the restarts a run counts: the limit the run hands
       * over is the one this seat's Harness opens with and the one its conversations
       * record, so the judge and the worker cannot run on two limits.
       */
      forRun: (runRestartLimit: number) =>
        createJudgeSeat({
          environment: options.environment,
          models: options.models,
          workspace,
          store: options.store,
          restartLimit: runRestartLimit,
          ...(options.library === undefined ? {} : { library: options.library }),
          ...(options.context === undefined ? {} : { context: options.context }),
        }),
      driver: {
        /**
         * Open one judgement: a registry holding the judge's closed surface, a
         * Harness over the run's store, and a conversation created for this
         * judgement only.
         */
        async open(change: AgentChange): Promise<JudgeConversation> {
          const registry = createRegistry();
          const surface = installJudgeSurface(registry, surfaceOf(change));
          if (!surface.ok) throw refusedSurface(surface.error);
          const agent: AgentChange = { ...change, model, cwd: workspace };
          const store = await openAttemptStore(options.store);
          let harness: Harness;
          try {
            harness = await Harness.open(
              store.storage,
              {
                models: options.models,
                registry,
                env: () => new NodeExecutionEnv({ cwd: workspace }),
                ...(restartLimit === undefined ? {} : { settings: { restartLimit } }),
              },
              context,
            );
          } catch (error) {
            await store.close();
            throw error;
          }
          try {
            const conversation = await harness.createConversation(
              {
                ownership: { kind: "ownerless" },
                agent,
                // The limit the judgement runs under is recorded in the commit
                // that creates its conversation, so the store shows what governed
                // it, exactly as an attempt's conversation does.
                init: recordRestartLimit(restartLimit ?? null),
              },
              context,
            );
            return new Consultation(conversation, harness, store, context);
          } catch (error) {
            await harness.close(context);
            await store.close();
            throw error;
          }
        },
      },
    },
  };
}

/** The refusal a surface the closed set does not allow earns, named by its first error. */
function refusedSurface(errors: readonly ValidationError[]): JudgeRefused {
  const first = errors[0];
  return new JudgeRefused(
    first?.code ?? "TOOL_REFUSED",
    first?.detail ?? "the judge's surface is not the judge's",
  );
}

/**
 * The interruption a consultation that never received an answer ends with: the
 * phase stays at verdict with JUDGE_PENDING, because no verdict was produced and
 * none is invented in its place.
 */
function unanswered(reason: string): JudgeRefused {
  return new JudgeRefused(
    "JUDGE_PENDING",
    `the harness ended the judgement without an answer (${reason}), so no verdict is recorded`,
  );
}

/**
 * One judgement's conversation: created with the judge's agent, asked exactly one
 * question, and closed with the Harness it ran in and the store it was kept in.
 *
 * Its `id` is the durable identifier of that conversation, as the store keeps it,
 * so the reference the caller reads names the conversation that produced the
 * verdict instead of one this driver made up, and an auditor reopens the store to
 * find it there.
 */
class Consultation implements JudgeConversation {
  readonly #harness: Harness;
  readonly #conversation: Conversation;
  readonly #store: AttemptStore;
  readonly #context: Context;

  constructor(
    conversation: Conversation,
    harness: Harness,
    store: AttemptStore,
    context: Context,
  ) {
    this.#conversation = conversation;
    this.#harness = harness;
    this.#store = store;
    this.#context = context;
  }

  /** The durable identifier of this judgement's conversation, read from the conversation itself. */
  get id(): string {
    return String(this.#conversation.id);
  }

  /**
   * Ask the judgement's question in its conversation: the answer when the Harness
   * settled the input, the interruption when it did not.
   */
  async ask(input: string): Promise<string> {
    try {
      return await settledAnswer(this.#conversation, input, this.#context, unanswered);
    } finally {
      try {
        await this.#harness.close(this.#context);
      } finally {
        await this.#store.close();
      }
    }
  }
}
