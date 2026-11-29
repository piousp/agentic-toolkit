/**
 * The judge: the independent evaluator that closes the verdict state.
 *
 * The judge answers one question and nothing else: does this diff satisfy the
 * approved ticket? It is given the evidence and kept away from everything else,
 * because the point of a second model is that it did not take part in the work:
 *
 * - it is constructed only over an objective recheck that passed, and no model
 *   is consulted against one that did not, so a judge can never overrule a
 *   failed check;
 * - its input is the evidence: the ticket, the final diff and the receipts of
 *   the checks. It is handed no transcript, no answer text and no message from
 *   the worker, so its verdict is about the change and not about the story told
 *   about the change;
 * - its surface is reading and exactly one action. The action is `emit_verdict`,
 *   whose document accepts the three verdicts and no other value, and whose
 *   findings must point inside the files the diff touched. There is no file
 *   write, no shell and no second action: the only thing a judge can produce is
 *   a verdict;
 * - every read it makes is resolved against the evidence before the file system is
 *   touched. The files the final diff touched and the context paths the ticket
 *   declared are readable; an absolute path, a `..` escape, `.git`, `.runs` and
 *   any file nobody declared are refused with DIFF_OUTSIDE_PATHS, so a store that
 *   sits inside the workspace is still out of reach;
 * - the action writes nothing. It reads its arguments back, validates them and
 *   returns the parsed output; the host decides what that verdict closes. An
 *   output the document refuses leaves the caller exactly where it was, in the
 *   verdict state with no verdict recorded, and names JUDGE_OUTPUT_INVALID.
 *
 * The model is reached through an injected driver, so every claim above is
 * observable without a provider: the driver records the change the judge was
 * opened with and every question asked in it.
 */

import { defineExtension, defineTool } from "@earendil-works/pi-durable";
import type {
  AgentChange,
  ModelRef,
  Registry,
  ToolExecutionApi,
  ToolRegistration,
} from "@earendil-works/pi-durable";
import { createReadTool } from "@earendil-works/pi-durable/tools";

import { resolveWorkerPath } from "./agents.ts";
import type { ExecutionContext } from "./agents.ts";
import type { DomainRejectionCode } from "./codes.ts";
import type { CheckOutcome, CheckReceipt, DiffEvidence } from "./guards.ts";
import type { TransitionInput } from "./machine.ts";
import { parseJudgeOutput } from "./schema.ts";
import type {
  FinalVerdict,
  GuardStatus,
  JudgeOutput,
  Result,
  Ticket,
  ValidationError,
} from "./schema.ts";

// --- Behaviour 3: the closed surface: reading and exactly one action ---

/**
 * The closed surface of the judge: read a file, and emit the verdict. Nothing
 * else. No file write, no edit, no shell, no code execution, no MCP server, no
 * subagent: a judge that could change the workspace could pass the work it is
 * judging, and a judge that could start another model would no longer be the
 * second opinion the pipeline asked for. The read offered here is the package's
 * own read tool with the evidence's path policy in front of it.
 */
export const JUDGE_TOOL_NAMES = ["read", "emit_verdict"] as const;

/** One name of the closed surface. */
export type JudgeToolName = (typeof JUDGE_TOOL_NAMES)[number];

/** The name of the judge's one action. */
export const VERDICT_TOOL: JudgeToolName = "emit_verdict";

/** The name of the extension the judge's tools are installed as. */
export const JUDGE_EXTENSION = "atelier-judge";

/** The standing instruction of the judge: its job, and nothing about one ticket. */
export const JUDGE_INSTRUCTIONS =
  "You are judging one approved ticket against the diff that implemented it. \n" +
  "You are given the ticket, the final diff and the receipts of the checks that ran outside this conversation.\n" +
  "Read what you need, and answer with emit_verdict and nothing else: a finding must point at a file the diff touched, a verified verdict carries no finding, and a partial or failed verdict carries at least one.\n" +
  "You have no file write, no shell and no other action: your verdict is the only thing you produce, and the pipeline decides what it closes.";

/**
 * The closed vocabulary of verdicts, as the action's schema declares it. Typed
 * as the schema's own vocabulary, so a verdict the document accepts and a
 * verdict the pipeline knows cannot drift apart.
 */
const VERDICTS: readonly FinalVerdict[] = ["verified", "partial", "failed"];

/**
 * The parameters of the one action. The object is closed and every field is
 * required, so an argument naming a field the document does not declare, or a
 * verdict outside the closed vocabulary, is refused instead of ignored.
 */
const VERDICT_PARAMETERS = {
  type: "object",
  additionalProperties: false,
  required: ["schemaVersion", "verdict", "summary", "findings"],
  properties: {
    schemaVersion: { type: "integer", const: 1 },
    verdict: { type: "string", enum: VERDICTS },
    summary: { type: "string", minLength: 1 },
    findings: {
      type: "array",
      items: {
        type: "object",
        additionalProperties: false,
        required: ["area", "path", "message"],
        properties: {
          area: { type: "string", enum: ["scope", "risk"] },
          path: { type: "string", minLength: 1 },
          message: { type: "string", minLength: 1 },
        },
      },
    },
  },
} as const;

/** The one action's handler: read the arguments back, validate them, return the parsed output. */
export type JudgeAction = (args: unknown) => Result<JudgeOutput>;

/**
 * What the judge may read, and where: the workspace root, and the entries the
 * evidence names. There is no writable entry, because the judge writes nothing.
 */
export interface JudgeReadScope {
  /** The workspace the judge reads, which it may not change. */
  readonly workspace: string;
  /** The entries the judge may read, workspace-relative. */
  readonly readablePaths: readonly string[];
}

/** The tools of the judge surface, in the order the model is offered them. */
export function createJudgeTools(
  action: JudgeAction,
  scope: JudgeReadScope,
): readonly ToolRegistration[] {
  return [guardedReadTool(scope), verdictTool(action)];
}

/**
 * The judge's read tool: the durable read tool itself, with the evidence's path
 * policy in front of it and nothing else changed. Its name, description and
 * argument schema stay the durable tool's, so the model is offered a file tool
 * it already knows how to call, and every call reaches the file system through
 * the policy.
 */
function guardedReadTool(scope: JudgeReadScope): ToolRegistration {
  const base = createReadTool();
  return defineTool({
    name: base.name,
    description: base.description,
    parameters: base.parameters,
    execute: async (args: Parameters<typeof base.execute>[0], api, context) => {
      const { path } = args as { path: string };
      const approved = await judgeReadPath(scope, api, context, path);
      return base.execute(Object.assign({}, args, { path: approved }), api, context);
    },
  });
}

/**
 * The path a judge's read may act on, or the refusal it gets instead.
 *
 * The policy is the one the worker's tools apply, read side only: the path must
 * be workspace-relative, must stay inside the workspace once symbolic links are
 * resolved, must avoid the reserved segments, and must resolve to an entry the
 * evidence named — a file the final diff touched or a context path the ticket
 * declared. Anything else is refused with DIFF_OUTSIDE_PATHS before the read
 * tool touches a single byte.
 */
async function judgeReadPath(
  scope: JudgeReadScope,
  api: ToolExecutionApi,
  context: ExecutionContext,
  path: string,
): Promise<string> {
  const env = api.env;
  if (env === undefined) {
    throw new JudgeRefused(
      "TOOL_ENV_MISSING",
      "the judge's tools have no environment, so there is no workspace to read inside",
    );
  }
  const resolved = await resolveWorkerPath({
    scope: {
      workspace: scope.workspace,
      readablePaths: scope.readablePaths,
      writablePaths: [],
    },
    access: "read",
    path,
    env,
    context,
  });
  if (resolved.ok) return resolved.value;
  const first = resolved.error[0];
  throw new JudgeRefused(
    first?.code ?? "DIFF_OUTSIDE_PATHS",
    first?.detail ?? `${path} is outside the approved set the evidence names`,
  );
}

/**
 * The judge's one action, as the model calls it. The arguments are read back as
 * the document they claim to be and validated against the evidence; a refused
 * document is thrown as a domain rejection, which the tool layer turns into the
 * error result the model reads, so the attempt stays where it was and nothing is
 * recorded.
 */
function verdictTool(action: JudgeAction): ToolRegistration {
  return defineTool({
    name: VERDICT_TOOL,
    description:
      "Report the verdict for the diff under judgement. Call it once: a verified verdict carries no finding, a partial or failed verdict carries at least one finding whose path the diff touched.",
    parameters: VERDICT_PARAMETERS,
    execute: async (args: unknown) => {
      const parsed = action(args);
      if (!parsed.ok) throw refusedOutput(parsed.error);
      return { output: [{ type: "text", text: verdictText(parsed.value) }] };
    },
  });
}

/** The refusal an invalid document earns: the closed code, with its first defect. */
function refusedOutput(errors: readonly ValidationError[]): JudgeRefused {
  const first = errors[0];
  return new JudgeRefused(
    first?.code ?? "JUDGE_OUTPUT_INVALID",
    first?.detail ?? "the judge output does not match its closed document",
  );
}

/** What the model is told its own action did, so a call it can no longer change reads back. */
function verdictText(output: JudgeOutput): string {
  const findings = output.findings.map(
    (finding) => `- ${finding.area} ${finding.path}: ${finding.message}`,
  );
  return [`${output.verdict}: ${output.summary}`, ...findings].join("\n");
}

/**
 * Install the judge's tools, and nothing but them.
 *
 * The surface is checked against the closed set before anything is installed, so
 * a candidate that reaches for a file write, for the shell or for a second
 * action is refused with TOOL_REFUSED: this build has no capability to declare
 * for such a tool, so it cannot be part of a judgement. A partial surface is
 * refused the same way, because a judge with no way to answer would be asked for
 * a verdict it cannot give, and so is a surface that names one tool twice. A
 * refusal installs nothing.
 */
export function installJudgeSurface(
  registry: Registry,
  candidates: readonly ToolRegistration[],
): Result<readonly ToolRegistration[]> {
  const closed: ReadonlySet<string> = new Set(JUDGE_TOOL_NAMES);
  const names = candidates.map((candidate) => candidate.name);
  const error: ValidationError[] = [];
  for (const name of names) {
    if (!closed.has(name)) {
      error.push({
        code: "TOOL_REFUSED",
        detail: `${name} is not part of the judge's surface, which is ${JUDGE_TOOL_NAMES.join(", ")}`,
      });
    }
  }
  for (const required of JUDGE_TOOL_NAMES) {
    if (!names.includes(required)) {
      error.push({
        code: "TOOL_REFUSED",
        detail: `the judge's surface is missing ${required}`,
      });
    }
  }
  if (new Set(names).size !== names.length) {
    error.push({
      code: "TOOL_REFUSED",
      detail: `the judge's surface names a tool twice: ${names.join(", ")}`,
    });
  }
  if (error.length > 0) return { ok: false, error };
  registry.install(defineExtension({ name: JUDGE_EXTENSION, tools: candidates }));
  return { ok: true, value: candidates };
}

/**
 * A refusal the judge raises: a domain rejection from the closed vocabulary, so
 * the receipt records why the verdict was refused instead of reporting a bare
 * failure. The tool layer throws it, which is how a refused action ends as an
 * error result the model reads, and how the caller stays at verdict.
 */
export class JudgeRefused extends Error {
  readonly code: DomainRejectionCode;

  constructor(code: DomainRejectionCode, detail: string) {
    super(`${code}: ${detail}`);
    this.name = "JudgeRefused";
    this.code = code;
  }
}

// --- Behaviour 2: the evidence the judge is handed, and nothing else ---

/**
 * What the judge is given: the ticket the work was approved for, the final diff
 * as the guards measured it, and the receipts of the checks that ran outside the
 * model.
 *
 * There is deliberately no field for a conversation and none for an answer: a
 * judge that read the worker's transcript would be judging the account of the
 * work instead of the work, and the account is the one thing an independent
 * evaluator must not depend on.
 */
export interface JudgeEvidence {
  readonly ticket: Ticket;
  readonly diff: DiffEvidence;
  readonly receipts: readonly CheckReceipt[];
}

/** One conversation of one judgement, as the judge drives it. */
export interface JudgeConversation {
  /** The conversation's identity, as the driver minted it. */
  readonly id: string;
  /** Ask the question this judgement is about, and return the answer text. */
  ask(input: string): Promise<string>;
}

/** The boundary the judge is consulted through: one conversation per judgement. */
export interface JudgeDriver {
  open(agent: AgentChange): Promise<JudgeConversation>;
}

/**
 * The entries the judge may read: the files the final diff touched, and the
 * context paths the ticket declared. Nothing else is reachable, so the set is
 * exactly the evidence the judge was handed: the store, the transcript and the
 * rest of the workspace stay out of reach even when they sit in the same place.
 */
function readableFor(evidence: JudgeEvidence): string[] {
  return [...new Set([...evidence.diff.files, ...evidence.ticket.contextPaths])];
}

/** What every judgement of one run shares: the configured model and what it reads. */
export interface JudgeSetup {
  readonly model: ModelRef;
  /** The workspace the judge reads, which it may not change. */
  readonly workspace: string;
}

/** What one consultation leaves behind, for the store to keep. */
export interface JudgeReport {
  /** The conversation this consultation ran in. */
  readonly consultation: string;
  /** The answer, verbatim: this module never interprets it. */
  readonly answer: string;
}

/**
 * The text one consultation receives: the evidence, rendered here and nowhere
 * else.
 *
 * The rendering is the whole input, so what the judge can know is exactly what
 * this function writes: the ticket, the files the diff touched, the diff itself
 * and the receipts. A worker message has no way in, because nothing here renders
 * one.
 */
export function judgePrompt(evidence: JudgeEvidence): string {
  const ticket = evidence.ticket;
  const lines = [
    "# Judge",
    "",
    `## Ticket ${ticket.id}: ${ticket.title}`,
    "",
    ticket.objective,
    "",
    "## Test intent",
    "",
    ticket.testIntent,
    "",
    "## Approved paths",
    "",
    ...ticket.allowedPaths.map((path) => `- ${path}`),
    "",
    "## Context paths (read only)",
    "",
    ...ticket.contextPaths.map((path) => `- ${path}`),
    "",
    "## Files the diff touched",
    "",
    ...diffPaths(evidence.diff),
    "",
    "## Final diff",
    "",
    "```diff",
    evidence.diff.patch,
    "```",
    "",
    "## Receipts",
    "",
    ...evidence.receipts.flatMap((receipt, index) => receiptLines(receipt, index)),
    "Report the verdict through emit_verdict. The evidence above is all there is.",
    "",
  ];
  return lines.join("\n");
}

/** The files the diff touched, as a list a finding can be pointed at. */
function diffPaths(diff: DiffEvidence): string[] {
  if (diff.files.length === 0) return ["None: the diff touches no file."];
  return diff.files.map((path) => `- ${path}`);
}

/** One check receipt, verbatim, as the model reads it. */
function receiptLines(receipt: CheckReceipt, index: number): string[] {
  return [
    `### Receipt ${index + 1}: \`${receipt.argv.join(" ")}\` from \`${receipt.cwd}\``,
    "",
    `- outcome: ${describeOutcome(receipt.outcome)}`,
    `- started at: ${receipt.startedAt}`,
    `- duration: ${receipt.durationMs} ms`,
    "",
    "stdout:",
    "",
    "```",
    receipt.stdout,
    "```",
    "",
    "stderr:",
    "",
    "```",
    receipt.stderr,
    "```",
    "",
  ];
}

/** How one check ended, in the words the receipt recorded. */
function describeOutcome(outcome: CheckOutcome): string {
  switch (outcome.kind) {
    case "exit":
      return `exit code ${outcome.code}`;
    case "timeout":
      return "timed out";
    case "spawn_error":
      return `never started: ${outcome.message}`;
    default:
      return assertNever(outcome);
  }
}

// --- Behaviour 1: the judge never runs against a failed objective check ---

/** What constructing one judge needs. */
export interface JudgeInput {
  /**
   * The objective recheck's closed status. The judge is constructed over a
   * passed one and refused over any other, so a failed check is never handed to
   * a model that could overrule it.
   */
  readonly recheck: GuardStatus;
  readonly evidence: JudgeEvidence;
  readonly setup: JudgeSetup;
  readonly driver: JudgeDriver;
}

/** The judge one judgement runs with, and the verdict the host decides on. */
export interface Judge {
  /** The closed surface: reading, and the one action. */
  readonly tools: readonly ToolRegistration[];
  /**
   * The verdict the action validated, for the host to decide on. Null until the
   * action returned a valid document, because consulting the model records
   * nothing and the action is the only way in.
   */
  verdict(): FinalVerdict | null;
  /** The one action: read the arguments back, validate them, return the parsed output. */
  emit(args: unknown): Result<JudgeOutput>;
  /** Consult the judge once, with the evidence and with nothing else. */
  consult(): Promise<JudgeReport>;
}

/**
 * Construct the judge of one judgement, or refuse it.
 *
 * A recheck that did not pass refuses the construction with
 * OBJECTIVE_RECHECK_FAILED and consults no model: the judge is a second opinion
 * about a change the objective checks already accepted, never a way around them.
 */
export function createJudge(input: JudgeInput): Result<Judge> {
  switch (input.recheck) {
    case "passed":
      break;
    case "failed":
      return {
        ok: false,
        error: [
          {
            code: "OBJECTIVE_RECHECK_FAILED",
            detail:
              "the objective recheck did not pass, so no judge is constructed and no model is consulted",
          },
        ],
      };
    default:
      return assertNever(input.recheck);
  }

  const evidence = input.evidence;
  let recorded: FinalVerdict | null = null;
  const emit: JudgeAction = (args) => {
    const parsed = judgedOutput(evidence, args);
    if (!parsed.ok) return parsed;
    recorded = parsed.value.verdict;
    return parsed;
  };
  const tools = createJudgeTools(emit, {
    workspace: input.setup.workspace,
    readablePaths: readableFor(evidence),
  });
  return {
    ok: true,
    value: {
      tools,
      verdict: () => recorded,
      emit,
      async consult(): Promise<JudgeReport> {
        const conversation = await input.driver.open({
          model: input.setup.model,
          tools,
          instructions: JUDGE_INSTRUCTIONS,
          cwd: input.setup.workspace,
        });
        const answer = await conversation.ask(judgePrompt(evidence));
        return { consultation: conversation.id, answer };
      },
    },
  };
}

// --- Behaviour 6: the judge's outcome, as the machine's verdict input ---

/** What the judge left for the verdict phase: the document the action validated, or the refusal. */
export type JudgeOutcome =
  | { readonly kind: "verdict"; readonly output: JudgeOutput }
  | { readonly kind: "refused"; readonly code: DomainRejectionCode };

/** What the verdict phase is decided on: the objective recheck and the judge's outcome. */
export interface VerdictEvidence {
  readonly recheck: GuardStatus;
  readonly outcome: JudgeOutcome;
}

/**
 * The verdict phase's input, as the machine consumes it.
 *
 * Two fields of the caller's input are replaced and nothing else moves: the
 * objective recheck becomes the one the judge was constructed over, and the
 * judge's outcome becomes the verdict the completion rules read. A document the
 * action validated hands over its verdict; a refused output hands over null, and
 * a null verdict is what keeps the phase at verdict with JUDGE_PENDING. So the
 * adapter can hand the machine a completion, and can never hand it a completion
 * without a verdict: the lifecycle closes with verified, partial or failed and
 * with nothing else.
 */
export function verdictInput(input: TransitionInput, judged: VerdictEvidence): TransitionInput {
  return {
    ...input,
    guards: { ...input.guards, objectiveRecheck: judged.recheck },
    verdict: judged.outcome.kind === "verdict" ? judged.outcome.output.verdict : null,
  };
}

// --- Behaviour 4 and 5: the action's document, and the state it leaves ---

/**
 * The document one action carries, validated against the evidence.
 *
 * The parser is the document's own schema, so the closed fields, the closed
 * verdicts and the diff a finding must point inside are read where every other
 * artifact reads them. One rule is added here, because this is where a verdict
 * meets the evidence it is about: a partial verdict carries at least one
 * finding, exactly as a failed one does. A partial verdict with nothing open is
 * a verified one, and the pipeline must not be able to record it as partial.
 */
function judgedOutput(evidence: JudgeEvidence, args: unknown): Result<JudgeOutput> {
  const parsed = parseJudgeOutput(readBack(args), [...evidence.diff.files]);
  if (!parsed.ok) return parsed;
  const output = parsed.value;
  if (output.verdict !== "verified" && output.findings.length === 0) {
    return invalid(
      `a ${output.verdict} verdict must carry at least one finding, and this one carries none`,
    );
  }
  return parsed;
}

/**
 * The action's arguments, read back as the document text the parser takes. The
 * arguments are the document; a model that answered with the document as text
 * instead of as an object is read the same way, so no call is lost to its form.
 */
function readBack(args: unknown): string {
  if (typeof args === "string") return args;
  return JSON.stringify(args ?? null) ?? "null";
}

/** A refusal of the action's own document: the code the pipeline records. */
function invalid(detail: string): Result<never> {
  return { ok: false, error: [{ code: "JUDGE_OUTPUT_INVALID", detail }] };
}

/** Every case of a closed vocabulary is handled: a new one cannot pass silently. */
function assertNever(value: never): never {
  throw new Error(`unhandled member of a closed vocabulary: ${JSON.stringify(value)}`);
}
