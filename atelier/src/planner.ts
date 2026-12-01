/**
 * The planner: the seat that derives one ticket from an approved goal.
 *
 * The seat answers through one tool and nothing else, so its prose is never
 * parsed: what the run keeps is the document `derive_ticket` validated.
 *
 * Who runs the seat, where and on which pair is the seat driver's business, and
 * this module decides none of it: it declares the instructions the planner runs
 * with, the tool it answers through, and the one conversation each derivation is
 * asked in.
 */

import type { Models } from "@earendil-works/pi-ai";
import { defineTool } from "@earendil-works/pi-durable";
import type { ModelRef, ToolRegistration } from "@earendil-works/pi-durable";

import type { DomainRejectionCode } from "./codes.ts";
import type { GoalProjection } from "./goal.ts";
import type { HarnessOpener } from "./harness.ts";
import { createSeatDriver } from "./seatDriver.ts";
import { createSeatTools, resolveSeatModel } from "./seats.ts";
import type { SeatAnswerToolName } from "./seats.ts";
import { parseDerivedTicket } from "./schema.ts";
import type { DerivedTicketDoc, Result, ValidationError } from "./schema.ts";

/** The environment prefix the planner's pair is named after. */
export const PLANNER_SEAT = "ATELIER_PLANNER";

/** The answer tool the planner replies through. */
export const DERIVATION_TOOL: SeatAnswerToolName = "derive_ticket";

/** The standing instruction of the planner: its job, and nothing about one goal. */
export const PLANNER_INSTRUCTIONS =
  "You are deriving one ticket from an approved goal. \n" +
  "You are given the goal verbatim and the projection it declares: the area it owns and the check that proves it.\n" +
  "Read what you need inside the workspace, and answer with derive_ticket and nothing else: the ticket, the paths it may touch, the check it runs and the four repository conventions.\n" +
  "A ticket you only describe in prose is not derived: nothing reads your answer, so the derivation ends with none.";

/** What the planner is asked, and nothing else: the approved goal, its projection and the last refusal. */
export interface PlannerInput {
  /** The approved goal document, verbatim. */
  readonly goal: string;
  /** The projection the goal declares: the area and the check it owns. */
  readonly projection: GoalProjection;
  /** The refusal the last derivation earned, verbatim, or null when the run holds none. */
  readonly refusal?: string | null;
}

/** The planner's seat: the model it runs on and the one way it answers. */
export interface PlannerSeat {
  readonly model: ModelRef;
  derive(input: PlannerInput): Promise<Result<DerivedTicketDoc>>;
}

/** What the shell hands the planner's seat. */
export interface PlannerSeatOptions {
  /** The environment variables the planner's pair is resolved from, and nothing else. */
  readonly environment: Readonly<Record<string, string | undefined>>;
  /** The model client every conversation's generation runs through. */
  readonly models: Models;
  /** The workspace root: the directory the planner runs in and may not leave. */
  readonly workspace: string;
  /** The run's store: the file this seat keeps the planner's conversation in. */
  readonly store: string;
  /** How many times one conversation may be cut off before the package ends it. */
  readonly restartLimit: number;
  /** How one conversation's Harness is opened. Default: over the run's store. */
  readonly open?: HarnessOpener;
}

/** The description the answer tool is offered with: what to call, and with what. */
const DERIVATION_DESCRIPTION =
  "Report the one ticket you derived from the approved goal. Call it once, with the whole ticket: its id, title, objective and test intent, the paths it writes and the context it reads, the check it runs, and the four repository conventions with path:line evidence.";

/**
 * The closed shape of one convention fact: its value, and the evidence that shows
 * it. Whether that evidence is a path:line the repository holds is the parser's
 * question, and it is asked after the schema, so the refusal the model reads
 * carries the parser's own code.
 */
const CONVENTION_FACT_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  required: ["value", "evidence"],
  properties: {
    value: { type: "string", minLength: 1 },
    evidence: { type: "string", minLength: 1 },
  },
} as const;

/** The four facts the derivation freezes, in the order the document declares them. */
const CONVENTION_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  required: [
    "test_framework",
    "test_layout_naming",
    "source_layout_naming",
    "full_suite_command",
  ],
  properties: {
    test_framework: CONVENTION_FACT_PARAMETERS,
    test_layout_naming: CONVENTION_FACT_PARAMETERS,
    source_layout_naming: CONVENTION_FACT_PARAMETERS,
    full_suite_command: CONVENTION_FACT_PARAMETERS,
  },
} as const;

/**
 * The parameters of the answer tool: the closed derived-ticket document, so a
 * field the parser does not read and a convention it does not hold are refused by
 * the tool's own schema before the document is ever validated.
 */
const DERIVATION_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  required: [
    "schemaVersion",
    "id",
    "title",
    "objective",
    "testIntent",
    "allowedPaths",
    "contextPaths",
    "check",
    "conventions",
  ],
  properties: {
    schemaVersion: { type: "integer", const: 1 },
    id: { type: "string", minLength: 1 },
    title: { type: "string", minLength: 1 },
    objective: { type: "string", minLength: 1 },
    testIntent: { type: "string", minLength: 1 },
    allowedPaths: { type: "array", items: { type: "string", minLength: 1 } },
    contextPaths: { type: "array", items: { type: "string", minLength: 1 } },
    check: {
      type: "object",
      additionalProperties: false,
      required: ["argv", "cwd", "timeoutMs"],
      properties: {
        argv: { type: "array", items: { type: "string" } },
        cwd: { type: "string", const: "." },
        timeoutMs: { type: "integer" },
      },
    },
    conventions: CONVENTION_PARAMETERS,
  },
} as const;

/** The document one derivation has recorded so far: the ticket the tool validated. */
interface RecordedDerivation {
  doc: DerivedTicketDoc | null;
}

/**
 * Build the planner's seat, or refuse it.
 *
 * The pair, the workspace and the closed surface are the seat driver's: this
 * module declares what the planner answers with, and the one tool it may answer
 * through.
 */
export function createPlannerSeat(options: PlannerSeatOptions): Result<PlannerSeat> {
  const resolved = resolveSeatModel(options.environment, options.models, PLANNER_SEAT);
  if (!resolved.ok) return resolved;
  const built = createSeatDriver({
    seat: PLANNER_SEAT,
    environment: options.environment,
    models: options.models,
    workspace: options.workspace,
    store: options.store,
    restartLimit: options.restartLimit,
    answerTool: DERIVATION_TOOL,
    ...(options.open === undefined ? {} : { open: options.open }),
  });
  if (!built.ok) return built;
  const conversations = built.value;
  const model = resolved.value;
  const workspace = options.workspace;
  return {
    ok: true,
    value: {
      model,
      async derive(input: PlannerInput): Promise<Result<DerivedTicketDoc>> {
        const recorded: RecordedDerivation = { doc: null };
        const tools = [
          ...createSeatTools({ workspace, readablePaths: input.projection.areaScope }),
          derivationTool(recorded),
        ];
        const conversation = await conversations.open({
          model,
          tools,
          instructions: PLANNER_INSTRUCTIONS,
          cwd: workspace,
        });
        await conversation.ask(plannerPrompt(input, workspace));
        const doc = recorded.doc;
        if (doc === null) return pending();
        return { ok: true, value: doc };
      },
    },
  };
}

/**
 * The text one derivation receives: the goal the run approved, the projection it
 * declares, the refusal the last derivation earned when the run holds one, the
 * workspace the planner reads inside, and the one way to answer.
 *
 * The goal is written verbatim, so the planner reads the document the human
 * approved instead of a summary of it, and the refusal is written verbatim for the
 * same reason: it is the prose the run recorded, not a summary of it.
 */
export function plannerPrompt(input: PlannerInput, workspace: string): string {
  const refusal = input.refusal ?? null;
  return [
    "# Planner",
    "",
    "## Approved goal",
    "",
    input.goal,
    "",
    "## Projection",
    "",
    "```json",
    JSON.stringify(input.projection, null, 2),
    "```",
    "",
    ...(refusal === null ? [] : ["## Last refusal", "", refusal, ""]),
    "## Workspace",
    "",
    workspace,
    "",
    "Answer with derive_ticket and nothing else. The ticket stays inside the area the projection owns and runs the check it declares.",
    "Freeze the four repository conventions as facts, each with path:line evidence: test_framework, test_layout_naming, source_layout_naming and full_suite_command.",
    "",
  ].join("\n");
}

/**
 * The one way the planner answers: the document, validated and recorded.
 *
 * The arguments are read back as the text the parser takes, so a model that
 * answered with the document as an object and one that answered with it as text
 * are read the same way. The parsed document is what the derivation keeps, and
 * the model is told which ticket it recorded so a call it can no longer change
 * reads back. A document the parser refuses is thrown as a domain rejection,
 * which the tool layer turns into the error result the model reads: the
 * conversation goes on and nothing is recorded until a document parses.
 */
function derivationTool(recorded: RecordedDerivation): ToolRegistration {
  return defineTool({
    name: DERIVATION_TOOL,
    description: DERIVATION_DESCRIPTION,
    parameters: DERIVATION_PARAMETERS,
    execute: async (args: unknown) => {
      const parsed = parseDerivedTicket(argumentText(args));
      if (!parsed.ok) throw refusedDocument(parsed.error);
      recorded.doc = parsed.value;
      return {
        output: [{ type: "text", text: `derived ${parsed.value.id}: ${parsed.value.title}` }],
      };
    },
  });
}

/** The refusal an invalid document earns: the closed code, with its first defect. */
function refusedDocument(errors: readonly ValidationError[]): PlannerRefused {
  const first = errors[0];
  return new PlannerRefused(
    first?.code ?? "TICKET_INVALID",
    first?.detail ?? "the derived ticket does not match its closed document",
  );
}

/** The answer tool's arguments, read back as the document text the parser takes. */
function argumentText(args: unknown): string {
  if (typeof args === "string") return args;
  return JSON.stringify(args ?? null) ?? "null";
}

/**
 * The refusal a derivation that recorded no document ends with: the run stays at
 * the derivation, because no ticket was derived and none is invented from the
 * prose the model wrote instead.
 */
function pending(): Result<never> {
  return {
    ok: false,
    error: [
      {
        code: "DERIVATION_PENDING",
        detail: "the planner answered without a derived ticket",
      },
    ],
  };
}

/** A refusal the planner raises: a closed code and the prose that goes with it. */
export class PlannerRefused extends Error {
  readonly code: DomainRejectionCode;

  constructor(code: DomainRejectionCode, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "PlannerRefused";
    this.code = code;
  }
}
