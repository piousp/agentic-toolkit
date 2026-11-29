/**
 * The real attempt driver: pi-durable's `Harness`, one per attempt.
 *
 * `src/agents.ts` declares what an attempt is, its conversation, its tools and
 * its workspace, and asks for a driver that opens one conversation per attempt
 * and answers one question in it. This module is that driver over the durable
 * package. It decides nothing about the work: it runs the attempt the caller
 * described, and everything it needs it is handed or reads from the environment.
 *
 * Three things hold for every attempt, and none of them is a literal here:
 *
 * - the model pair, resolved once from the environment by `resolveWorkerModel`,
 *   so a run whose worker has no usable pair is refused before any attempt is
 *   admitted, and the pair the caller's change names is never trusted instead;
 * - the workspace, which every tool call's environment is built from, so a tool
 *   path cannot resolve anywhere else;
 * - the closed surface, installed in a registry of its own through
 *   `installWorkerSurface`, which refuses any tool the worker may not be handed.
 *
 * One `Harness` is opened per attempt over the run's store: the same SQLite file
 * the durable runtime keeps the run in, so the attempt's conversation, the task it
 * ran and the restarts it survived outlive the process that opened them. Its
 * conversation is created for that attempt alone, so a retry inherits the
 * artifacts it is given and never the refused attempt's transcript. The Harness
 * and its storage are closed when the attempt's question is settled, so no session
 * outlives the attempt that opened it.
 *
 * The one conversation this driver opens a second time is the one an interrupted
 * attempt was admitted in: `reopen` attaches to it instead of creating another, so
 * a resume continues the attempt where the dead process left it and the model is
 * asked only the turn it still owes.
 */

import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import type { Context } from "@earendil-works/chord/context";
import type { Models } from "@earendil-works/pi-ai";
import { Harness, createRegistry, defineDoc } from "@earendil-works/pi-durable";
import type {
  AgentChange,
  Conversation,
  ConversationId,
  EntryId,
  HarnessOptions,
  Storage,
  ToolRegistration,
  Tx,
} from "@earendil-works/pi-durable";
import { SqliteStorage } from "@earendil-works/pi-durable/storage/sqlite";
import { openNodeSqliteDatabase } from "@earendil-works/pi-durable/storage/sqlite/node";
import { NodeExecutionEnv } from "@earendil-works/pi-durable/env/node";

import {
  WORKER_TOOL_NAMES,
  WorkerRefused,
  installWorkerSurface,
  resolveWorkerModel,
} from "./agents.ts";
import type { AttemptConversation, AttemptDriver, ModelLibrary } from "./agents.ts";
import type { DomainRejectionCode } from "./codes.ts";
import type { Result, ValidationError } from "./schema.ts";

/**
 * The closed code an attempt ends with when the Harness reports that its task
 * did not complete. It is the code the runtime already records for an attempt
 * whose answer never arrived, so a receipt never has to tell two such endings
 * apart, and the Harness's own reason travels with it instead.
 */
const ATTEMPT_LOST: DomainRejectionCode = "RESTART_LIMIT_REACHED";

/**
 * What one attempt is handed to its Harness: the harness-wide options, its own
 * agent change, and the storage the run's store was opened into for it.
 */
export interface AttemptSetup {
  readonly options: HarnessOptions;
  readonly agent: AgentChange;
  readonly storage: Storage;
}

/**
 * The table prefix the package's own schema carries in the run's store. The
 * store file also holds the runtime's host tables, and the package documents one
 * adapter, its schema under a prefix, and the host's tables beside it, so the two
 * schemas share a database without sharing names.
 */
const PI_TABLE_PREFIX = "pi_";

/**
 * The document one conversation keeps its restart limit in.
 *
 * The package reads `settings.restartLimit` at each use and never stores it, so
 * the limit a run was opened with is nowhere in its records. It is recorded here,
 * in the commit that creates the conversation, so an auditor reading the store
 * finds the limit that governed it. Every creation this build makes writes it — an
 * attempt's conversation and a judgement's alike — and a conversation this build
 * did not create carries `null`, which is no limit on record.
 */
export const ATTEMPT_RESTART_LIMIT = defineDoc<{ restartLimit: number | null }>({
  kind: "atelier.attempt",
  version: 1,
  scope: "conversation",
  history: "latest",
  fork: "initial",
  initial: () => ({ restartLimit: null }),
  checkpointWhen: () => false,
});

/**
 * The commit that creates a conversation, writing the limit that governs it.
 *
 * Both seats of a run open conversations — the worker's attempt and the judge's
 * judgement — and neither may run on a limit the store cannot show, so the write
 * is one function rather than one copy per seat.
 */
export function recordRestartLimit(
  restartLimit: number | null,
): (tx: Tx, conversationId: ConversationId) => Promise<void> {
  return async (tx, conversationId) => {
    const doc = await tx.doc(ATTEMPT_RESTART_LIMIT, conversationId);
    doc.restartLimit = restartLimit;
  };
}

/** The run's store as one attempt sees it: the durable storage, and the way to close it. */
export interface AttemptStore {
  /** The storage the attempt's Harness commits through. */
  readonly storage: Storage;
  /** Close the storage and the database it owns, once. */
  close(): Promise<void>;
}

/**
 * Open the run's store: one adapter over its file, the package's schema under a
 * table prefix, and the runtime's host tables beside it. Closing is not
 * cancellable, so it runs on the background context whatever context the attempt
 * ran with.
 */
export async function openAttemptStore(path: string): Promise<AttemptStore> {
  const database = await openNodeSqliteDatabase(path);
  let storage: SqliteStorage;
  try {
    storage = await SqliteStorage.open(database, { prefix: PI_TABLE_PREFIX });
  } catch (error) {
    await database.close();
    throw error;
  }
  let closing: Promise<void> | undefined;
  return {
    storage,
    close: () => (closing ??= storage.close(BACKGROUND_CONTEXT)),
  };
}

/**
 * The seam one attempt's Harness is opened through. The default opens one over the
 * storage the run's store was opened into; a caller substitutes it to observe the
 * Harness the driver built, or to replace it with a double.
 */
export type HarnessOpener = (setup: AttemptSetup, context: Context) => Promise<Harness>;

/** What the driver needs to run one run's attempts. */
export interface HarnessDriverOptions {
  /** The environment variables the worker's pair is resolved from, and nothing else. */
  readonly environment: Readonly<Record<string, string | undefined>>;
  /** The model client every attempt's generation runs through. */
  readonly models: Models;
  /** The workspace root: the directory every attempt runs in and may not leave. */
  readonly workspace: string;
  /** The run's store: the file this driver keeps the attempt's conversation in. */
  readonly store: string;
  /**
   * How many times one attempt may be cut off before the package ends it. It is
   * required, so no attempt runs on a limit this driver picked for itself: the
   * caller's number is the one the package enforces and the one the run records.
   */
  readonly restartLimit: number;
  /** Where the resolved pair must exist. Default: the model client itself. */
  readonly library?: ModelLibrary;
  /** How one attempt's Harness is opened. Default: a Harness over the run's store. */
  readonly open?: HarnessOpener;
  /** The cancellation context every Harness call takes. Default: `BACKGROUND_CONTEXT`. */
  readonly context?: Context;
}

/**
 * Build the driver one run's attempts are opened through.
 *
 * The pair is resolved here, once: a worker whose half is unset, or whose pair
 * the client does not hold, is refused with the code the model boundary already
 * uses, so the run fails before an attempt exists rather than during one.
 */
export function createHarnessDriver(options: HarnessDriverOptions): Result<AttemptDriver> {
  const resolved = resolveWorkerModel(options.environment, options.library ?? options.models);
  if (!resolved.ok) return resolved;
  const model = resolved.value;
  const workspace = options.workspace;
  const context = options.context ?? BACKGROUND_CONTEXT;
  const open = options.open ?? overRunStore;
  const restartLimit = options.restartLimit;

  /**
   * One attempt's session over the run's store: the closed surface installed in a
   * registry of its own, a Harness over the storage the run's file was opened into,
   * and the agent the attempt runs with. Closing is one scope: the Harness first,
   * then the store it was keeping.
   */
  async function sessionOf(change: AgentChange): Promise<AttemptSession> {
    const registry = createRegistry();
    const surface = installWorkerSurface(registry, surfaceOf(change));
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
    try {
      return { harness: await open(setup, context), store, agent };
    } catch (error) {
      await store.close();
      throw error;
    }
  }

  /** Close one attempt's session: the Harness it ran in, then the store it was kept in. */
  async function closeSession(session: AttemptSession): Promise<void> {
    try {
      await session.harness.close(context);
    } finally {
      await session.store.close();
    }
  }

  return {
    ok: true,
    value: {
      /**
       * Open one attempt: a registry holding the closed surface, a Harness over the
       * run's store, and a conversation created for this attempt only.
       */
      async open(change: AgentChange): Promise<AttemptConversation> {
        const session = await sessionOf(change);
        try {
          const conversation = await session.harness.createConversation(
            {
              ownership: { kind: "ownerless" },
              agent: session.agent,
              // The limit the attempt runs under is recorded in the commit that
              // creates its conversation, so the store shows what governed it.
              init: recordRestartLimit(restartLimit),
            },
            context,
          );
          return new Attempt(conversation, session.harness, session.store, context);
        } catch (error) {
          await closeSession(session);
          throw error;
        }
      },

      /**
       * Attach to the conversation an admitted attempt was opened in, and answer in
       * it: no conversation is created, so the transcript the interrupted process
       * left is the one the follow-up is asked from.
       */
      async reopen(conversation: string, change: AgentChange): Promise<AttemptConversation> {
        const session = await sessionOf(change);
        try {
          const existing = await session.harness.conversation(
            conversationIdOf(conversation),
            context,
          );
          if (existing === undefined) throw missingConversation(conversation);
          return new Attempt(existing, session.harness, session.store, context);
        } catch (error) {
          await closeSession(session);
          throw error;
        }
      },
    },
  };
}

/** One attempt's session over the run's store, as `open` and `reopen` build it. */
interface AttemptSession {
  readonly harness: Harness;
  readonly store: AttemptStore;
  /** The change the conversation is created with: the attempt's, with the resolved pair and workspace. */
  readonly agent: AgentChange;
}

/**
 * The durable identifier a conversation reference names. A reference the store
 * cannot address is an inconsistency between the run's record and its store, so it
 * ends the resume instead of being counted as an interruption.
 */
function conversationIdOf(conversation: string): ConversationId {
  const id = Number(conversation);
  if (!Number.isSafeInteger(id) || id < 0) {
    throw new Error(
      `${conversation} does not name a conversation the store can address, so the attempt cannot be continued in it`,
    );
  }
  return id as ConversationId;
}

/** The interruption of a resume whose conversation the store does not hold. */
function missingConversation(conversation: string): Error {
  return new Error(
    `the store holds no conversation ${conversation}, so the attempt it was admitted in cannot be continued`,
  );
}

/** One attempt's Harness, over the storage the run's store was opened into. */
const overRunStore: HarnessOpener = (setup, context) =>
  Harness.open(setup.storage, setup.options, context);

/** The tools a change asks for, as the closed surface it has to be: anything but a list is none. */
export function surfaceOf(change: AgentChange): readonly ToolRegistration[] {
  const tools = change.tools;
  return Array.isArray(tools) ? (tools as readonly ToolRegistration[]) : [];
}

/** The refusal a surface the closed set does not allow earns, named by its first error. */
function refusedSurface(errors: readonly ValidationError[]): WorkerRefused {
  const first = errors[0];
  return new WorkerRefused(
    first?.code ?? "TOOL_REFUSED",
    first?.detail ?? `the worker's surface is not ${WORKER_TOOL_NAMES.join(", ")}`,
  );
}

/**
 * The interruption an attempt that never received an answer ends with. No answer
 * is reported in its place, and the Harness's own reason is kept verbatim in the
 * detail, so nothing it reported is lost and nothing is invented.
 */
function interrupted(reason: string): WorkerRefused {
  return new WorkerRefused(
    ATTEMPT_LOST,
    `the harness ended the attempt without an answer (${reason}), so none is reported in its place`,
  );
}

/**
 * One attempt's conversation: created with the attempt's agent, asked exactly one
 * question, and closed with the Harness it ran in and the store it was kept in.
 *
 * Its `id` is the durable identifier of that conversation, as the store keeps it,
 * so the reference a caller records names the conversation that produced the
 * answer instead of one this driver made up.
 */
class Attempt implements AttemptConversation {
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

  /** The durable identifier of this attempt's conversation, read from the conversation itself. */
  get id(): string {
    return String(this.#conversation.id);
  }

  /**
   * Ask the attempt's question in its conversation: the answer when the Harness
   * settled the input, the interruption when it did not.
   */
  async ask(input: string): Promise<string> {
    try {
      return await settledAnswer(this.#conversation, input, this.#context, interrupted);
    } finally {
      try {
        await this.#harness.close(this.#context);
      } finally {
        await this.#store.close();
      }
    }
  }
}

/**
 * Ask one question in one conversation and report the answer text it settled on.
 *
 * Both boundaries ask their one question through this, so neither can report an
 * answer the other would not: a task the Harness did not settle, or one that
 * settled without an answer entry, ends the call with the refusal the caller's
 * own boundary raises, and no answer is invented in its place.
 */
export async function settledAnswer(
  conversation: Conversation,
  input: string,
  context: Context,
  interrupted: (reason: string) => Error,
): Promise<string> {
  const submission = await conversation.submit({ type: "input", content: input }, context);
  const settled = await submission.wait(context);
  if (settled.status !== "done") throw interrupted(settled.reason);
  const answer = settled.answer;
  if (answer === undefined) throw interrupted("done without an answer entry");
  return await answerText(conversation, answer, context);
}

/**
 * The answer the settled entry holds, verbatim: the text blocks of the assistant
 * message it committed, and nothing else. This module never interprets an answer,
 * so it neither trims it nor completes it, and the judge's boundary reads its
 * answer through the same reader.
 */
export async function answerText(
  conversation: Conversation,
  answer: EntryId,
  context: Context,
): Promise<string> {
  const page = await conversation.entries(
    { minEntryId: answer, maxEntryId: answer, order: "ascending" },
    1,
    undefined,
    context,
  );
  const messages = page.items[0]?.model ?? [];
  const texts: string[] = [];
  for (const message of messages) {
    if (message.role !== "assistant") continue;
    for (const block of message.content) {
      if (block.type === "text") texts.push(block.text);
    }
  }
  return texts.join("");
}
