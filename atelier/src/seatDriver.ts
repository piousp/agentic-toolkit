/**
 * The seat driver: one conversation per call, over the run's store.
 *
 * A seat is a staffed role of the pipeline — the instructions it runs with, the
 * pair it runs on, the closed surface it is offered — and the seat adapter in
 * `src/seats.ts` is where all three are decided. This module is what opens a
 * session for one of them: a registry of its own holding the closed seat surface,
 * a `Harness` over the run's store, and one conversation created for the call that
 * asked for it.
 *
 * Three things hold for every seat, and none of them belongs to the change the
 * caller hands over:
 *
 * - the pair, resolved once from `${seat}_PROVIDER` and `${seat}_MODEL` by
 *   `resolveSeatModel`, so a seat with no usable pair is refused before any
 *   session exists and the pair a change names is never trusted instead;
 * - the workspace, which every tool call's environment is built from, so a tool
 *   path cannot resolve anywhere else;
 * - the surface, installed in a registry of its own through `installSeatSurface`,
 *   which refuses any tool a seat may not be handed.
 *
 * A change is therefore what the seat is asked to do — its instructions and its
 * tool list — and never who runs it or where. The conversation is created with the
 * limit the caller configured recorded in it, and the Harness and its storage are
 * closed when the seat's one question is settled, so no session outlives the call.
 */

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import type { Context } from "@earendil-works/chord/context";
import type { Models } from "@earendil-works/pi-ai";
import { Harness, createRegistry } from "@earendil-works/pi-durable";
import type { AgentChange, Conversation } from "@earendil-works/pi-durable";
import { NodeExecutionEnv } from "@earendil-works/pi-durable/env/node";

import { WorkerRefused } from "./agents.ts";
import type { ModelLibrary } from "./agents.ts";
import type { DomainRejectionCode } from "./codes.ts";
import {
  openAttemptStore,
  recordRestartLimit,
  settledAnswer,
  surfaceOf,
} from "./harness.ts";
import type { AttemptSetup, AttemptStore, HarnessOpener } from "./harness.ts";
import { SEAT_TOOL_NAMES, installSeatSurface, resolveSeatModel } from "./seats.ts";
import type { SeatAnswerToolName } from "./seats.ts";
import type { Result, ValidationError } from "./schema.ts";

/**
 * The closed code a seat ends with when the Harness reports that its task did not
 * complete. It is the code the runtime already records for an attempt whose answer
 * never arrived, so a receipt never has to tell the two apart, and the Harness's
 * own reason travels with it instead.
 */
const SEAT_LOST: DomainRejectionCode = "RESTART_LIMIT_REACHED";

/**
 * One conversation of one seat, as a caller drives it: it was opened for this
 * call only and it answers exactly one question.
 */
export interface SeatConversation {
  /** The conversation's identity, as the store keeps it. */
  readonly id: string;
  /** Ask the question this seat is about, and return the answer text. */
  ask(input: string): Promise<string>;
}

/** The boundary a caller opens a seat's conversation through: one conversation per call. */
export interface SeatDriver {
  open(change: AgentChange): Promise<SeatConversation>;
}

/** What the caller hands the driver: the seat, its pair's environment, its root and the run's store. */
export interface SeatDriverOptions {
  /** The environment prefix this seat's pair is named after, such as `ATELIER_REVIEWER`. */
  readonly seat: string;
  /** The environment variables the seat's pair is resolved from, and nothing else. */
  readonly environment: Readonly<Record<string, string | undefined>>;
  /** The model client every conversation's generation runs through. */
  readonly models: Models;
  /** The workspace root: the directory every seat runs in and may not leave. */
  readonly workspace: string;
  /** The run's store: the file this driver keeps the seat's conversation in. */
  readonly store: string;
  /**
   * How many times one conversation may be cut off before the package ends it. It
   * is required, so no seat runs on a limit this driver picked for itself: the
   * caller's number is the one the package enforces and the one the conversation
   * records.
   */
  readonly restartLimit: number;
  /** Where the resolved pair must exist. Default: the model client itself. */
  readonly library?: ModelLibrary;
  /**
   * The one answer tool this seat replies through, when it replies through a tool.
   * A seat that answers in prose declares none. A seat that declares one offers its
   * registration among the change's tools, and it is installed after the six.
   */
  readonly answerTool?: SeatAnswerToolName;
  /** How one conversation's Harness is opened. Default: a Harness over the run's store. */
  readonly open?: HarnessOpener;
  /** The cancellation context every Harness call takes. Default: `BACKGROUND_CONTEXT`. */
  readonly context?: Context;
}

/**
 * Build the driver one seat's conversations are opened through.
 *
 * The pair is resolved here, once: a seat whose half is unset, or whose pair the
 * client does not hold, yields no driver, so the caller fails at its model boundary
 * before a conversation exists rather than during one.
 */
export function createSeatDriver(options: SeatDriverOptions): Result<SeatDriver> {
  const resolved = resolveSeatModel(
    options.environment,
    options.library ?? options.models,
    options.seat,
  );
  if (!resolved.ok) return resolved;
  const model = resolved.value;
  const workspace = options.workspace;
  const context = options.context ?? BACKGROUND_CONTEXT;
  const opener = options.open ?? overRunStore;
  const restartLimit = options.restartLimit;

  return {
    ok: true,
    value: {
      /**
       * Open one seat's conversation: the closed surface installed in a registry of
       * its own, a Harness over the run's store, and a conversation created for this
       * call only. Closing is one scope: the Harness first, then the store it was
       * keeping.
       */
      async open(change: AgentChange): Promise<SeatConversation> {
        const registry = createRegistry();
        const surface = installSeatSurface(registry, surfaceOf(change), options.answerTool);
        if (!surface.ok) throw refusedSurface(surface.error);
        const agent: AgentChange = { ...change, model, cwd: workspace };
        const store = await openAttemptStore(options.store);
        const setup: AttemptSetup = {
          options: {
            models: options.models,
            registry,
            settings: { restartLimit },
            env: () => new NodeExecutionEnv({ cwd: workspace }),
          },
          agent,
          storage: store.storage,
        };
        let harness: Harness;
        try {
          harness = await opener(setup, context);
        } catch (error) {
          await store.close();
          throw error;
        }
        try {
          const conversation = await harness.createConversation(
            {
              ownership: { kind: "ownerless" },
              agent,
              // The limit the seat runs under is recorded in the commit that
              // creates its conversation, so the store shows what governed it.
              init: recordRestartLimit(restartLimit),
            },
            context,
          );
          return new Seat(conversation, harness, store, context);
        } catch (error) {
          await harness.close(context);
          await store.close();
          throw error;
        }
      },
    },
  };
}

/** One conversation's Harness, over the storage the run's store was opened into. */
const overRunStore: HarnessOpener = (setup, context) =>
  Harness.open(setup.storage, setup.options, context);

/** The refusal a surface the closed seat set does not allow earns, named by its first error. */
function refusedSurface(errors: readonly ValidationError[]): WorkerRefused {
  const first = errors[0];
  return new WorkerRefused(
    first?.code ?? "TOOL_REFUSED",
    first?.detail ?? `the seat's surface is not ${SEAT_TOOL_NAMES.join(", ")}`,
  );
}

/**
 * The interruption a seat that never received an answer ends with. No answer is
 * reported in its place, and the Harness's own reason is kept verbatim in the
 * detail, so nothing it reported is lost and nothing is invented.
 */
function unanswered(reason: string): WorkerRefused {
  return new WorkerRefused(
    SEAT_LOST,
    `the harness ended the seat's task without an answer (${reason}), so none is reported in its place`,
  );
}

/**
 * One seat's conversation: created with the seat's agent, asked exactly one
 * question, and closed with the Harness it ran in and the store it was kept in.
 *
 * Its `id` is the durable identifier of that conversation, as the store keeps it,
 * so the reference a caller records names the conversation that produced the
 * answer instead of one this driver made up.
 */
class Seat implements SeatConversation {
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

  /** The durable identifier of this seat's conversation, read from the conversation itself. */
  get id(): string {
    return String(this.#conversation.id);
  }

  /**
   * Ask the seat's question in its conversation: the answer when the Harness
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
