/**
 * The CLI: a thin shell over the pipeline.
 *
 * Every command names one step of the pipeline, prints what that step did and
 * exits; no command runs another. Everything the shell must decide for itself is
 * decided here and nowhere else: the flags, the two executors the guards run
 * through, and the exit code convention.
 *
 * The exit code convention, one code per outcome family:
 *
 * - 0: the step advanced the run, resumed it, or completed it with a `verified`
 *   verdict, or the command only read the record and printed it — nothing was
 *   refused and nothing was blocked.
 * - 1: the step was refused, the run completed without a passing verdict, or the
 *   command line named something this shell cannot run.
 * - 2: the run is blocked. Nothing was refused and nothing advanced: the store
 *   holds no run, the lifecycle is closed, an attempt ended at its restart limit,
 *   or a model boundary is missing.
 *
 * The model boundaries are resolved per command, before the step that consults one
 * runs: `advance --from ticket` reads the planner's pair, `advance --from
 * implementation` and `resume` (a worker attempt that was cut off) the worker's,
 * `advance --from review` the worker's and both review seats' — the reviewer's and
 * the qa's — `advance --from verdict` both decision seats' — the ordinary one and
 * the appeal the escalation is handed to — and `advance --from refactor` the
 * detection seat's, whose instructions are the published refactor planner's
 * contract, and the ordinary decision seat's, which a candidate detected hands the
 * cycle count and the P3 selection. The shell builds the model catalog a caller's process gets, and a step
 * that needs a pair blocks when it is missing or names a model the catalog does not
 * hold. A blocked command writes nothing, so a run is never started that could not
 * be walked.
 *
 * The commands that only read or write the record — `init`, `approve-goal` and
 * `show` — resolve no pair and open no provider configuration: a misconfigured
 * model boundary must never make a run unreadable, and an auditor must be able to
 * read a run in an environment that holds no credential.
 */

import { execFile, spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { builtinModels } from "@earendil-works/pi-ai/providers/all";
import type { Models } from "@earendil-works/pi-ai";

import { resolveWorkerModel } from "./agents.ts";
import { checkCredential, loadCatalog } from "./catalog.ts";
import type { Catalog } from "./catalog.ts";
import type { CommandRequest, CommandResult, CommandRunner, GitResult, GitRunner } from "./guards.ts";
import {
  DECIDER_SEAT,
  DECIDER_STRONG_SEAT,
  createChatDeciderEngine,
  loadDeciderInstructions,
} from "./decider.ts";
import type { DeciderEngine } from "./decider.ts";
import { PLANNER_SEAT, createPlannerSeat } from "./planner.ts";
import type { PlannerSeat } from "./planner.ts";
import {
  REFACTOR_SEAT,
  createRefactorSeat,
  loadRefactorInstructions,
} from "./refactorLane.ts";
import type { RefactorSeat } from "./refactorLane.ts";
import { createReviewSeat } from "./review.ts";
import type { ReviewSeat, SeatedReview } from "./review.ts";
import { resolveSeatModel } from "./seats.ts";
import {
  PipelineRefused,
  advance,
  approveGoal,
  initRun,
  resumeRun,
  showChain,
} from "./pipeline.ts";
import type { PipelineOptions, StepResult, WorkerFactory } from "./pipeline.ts";
import type { DomainRejectionCode } from "./codes.ts";
import type { Phase, Result } from "./schema.ts";

/**
 * The step advanced the run, resumed it, or completed it with a `verified`
 * verdict, or the command only read the record and printed it.
 */
export const EXIT_ADVANCED = 0;

/** The step was refused, completed without a passing verdict, or the command line was unusable. */
export const EXIT_REFUSED = 1;

/** The run is blocked: nothing was refused and nothing advanced. */
export const EXIT_BLOCKED = 2;

/** How often one attempt may be cut off unless the command line names another number. */
const DEFAULT_RESTART_LIMIT = 5;

/** A reduced environment, so the shell the caller runs in cannot leak into a check. */
function reducedEnvironment(): Record<string, string> {
  return {
    PATH: process.env["PATH"] ?? "",
    HOME: process.env["HOME"] ?? "",
  };
}

export interface CliIo {
  readonly out: (line: string) => void;
  readonly err: (line: string) => void;
}

/** The seams a caller may replace: the model boundaries, the executors and the clock. */
export interface CliSeams {
  readonly environment?: Readonly<Record<string, string | undefined>>;
  readonly models?: Models;
  readonly worker?: WorkerFactory;
  readonly decider?: DeciderEngine;
  readonly deciderStrong?: DeciderEngine;
  readonly planner?: PlannerSeat;
  readonly reviewer?: SeatedReview;
  readonly qa?: SeatedReview;
  readonly refactor?: RefactorSeat;
  readonly git?: (workspace: string) => GitRunner;
  readonly runner?: (workspace: string) => CommandRunner;
  readonly clock?: () => string;
  readonly readFile?: (path: string) => Promise<string>;
}

export const USAGE = [
  "usage:",
  "  init --store <file> --workspace <dir> --run <id> --goal <file> --branch <name> --base <commit>",
  "  approve-goal --store <file> --workspace <dir> --approver <name>",
  "  advance --store <file> --workspace <dir> --from <phase>",
  "  resume --store <file> --workspace <dir>",
  "  show --store <file> --workspace <dir>",
  "",
  "every command accepts --restart-limit <n>; the store is one run, and it is the whole record",
].join("\n");

const PHASES: readonly Phase[] = [
  "ticket",
  "implementation",
  "review",
  "verdict",
  "refactor",
];

/** A command line this shell cannot run: the usage is printed and nothing is opened. */
class CliUsage extends Error {
  constructor(detail: string) {
    super(detail);
    this.name = "CliUsage";
  }
}

interface CommandLine {
  readonly command: string;
  readonly flags: Readonly<Record<string, string>>;
}

function parseArguments(argv: readonly string[]): CommandLine {
  const name = argv[0];
  if (name === undefined) throw new CliUsage("no command was given");
  const flags: Record<string, string> = {};
  for (let index = 1; index < argv.length; index += 2) {
    const flag = argv[index] ?? "";
    if (!flag.startsWith("--")) {
      throw new CliUsage(`expected a --flag, and ${name} was given ${JSON.stringify(flag)}`);
    }
    const value = argv[index + 1];
    if (value === undefined) throw new CliUsage(`${name} ${flag} needs a value`);
    flags[flag.slice(2)] = value;
  }
  return { command: name, flags };
}

function required(line: CommandLine, flag: string): string {
  const value = line.flags[flag];
  if (value === undefined || value.length === 0) {
    throw new CliUsage(`${line.command} needs --${flag}`);
  }
  return value;
}

/** The phase the command line names, or undefined when it names none this shell walks. */
function namedPhase(line: CommandLine): Phase | undefined {
  const written = line.flags["from"];
  return PHASES.find((candidate) => candidate === written);
}

function phaseOf(line: CommandLine): Phase {
  const written = required(line, "from");
  const phase = namedPhase(line);
  if (phase === undefined) {
    throw new CliUsage(`--from names ${JSON.stringify(written)}, and the phases are ${PHASES.join(", ")}`);
  }
  return phase;
}

function restartLimitOf(line: CommandLine): number {
  const written = line.flags["restart-limit"];
  if (written === undefined) return DEFAULT_RESTART_LIMIT;
  const limit = Number(written);
  if (!Number.isSafeInteger(limit) || limit < 1) {
    throw new CliUsage(`--restart-limit must be a whole number of at least 1, and it is ${written}`);
  }
  return limit;
}

// --- The executors the shell builds for itself ---

/** The git seam over the real binary, bound to one repository root. */
export function gitRunnerFor(workspace: string): GitRunner {
  return {
    root: workspace,
    run: (args: readonly string[]): Promise<GitResult> =>
      new Promise((resolve) => {
        execFile(
          "git",
          [...args],
          { cwd: workspace, env: reducedEnvironment(), encoding: "utf8", maxBuffer: 32 * 1024 * 1024 },
          (error, stdout, stderr) => {
            if (error === null) {
              resolve({ status: 0, stdout, stderr });
              return;
            }
            // A git that could not start is a workspace that cannot be
            // established, which the guards treat as their own fatal status.
            resolve({
              status: typeof error.code === "number" ? error.code : 128,
              stdout: typeof stdout === "string" ? stdout : "",
              stderr: typeof stderr === "string" ? stderr : "",
            });
          },
        );
      }),
  };
}

/**
 * The check seam: an argument vector, never a shell, a reduced environment and a
 * hard timeout that kills the child, as the guards' own contract describes.
 */
export function commandRunnerFor(workspace: string): CommandRunner {
  return {
    root: workspace,
    run: (request: CommandRequest): Promise<CommandResult> => {
      const [command, ...args] = request.argv;
      if (command === undefined) {
        throw new Error("the check's argv is empty, and an argument vector names its command");
      }
      const startedAt = new Date().toISOString();
      const startedAtMs = Date.now();
      return new Promise((resolve) => {
        const child = spawn(command, args, {
          cwd: workspace,
          env: reducedEnvironment(),
          stdio: ["ignore", "pipe", "pipe"],
        });
        let stdout = "";
        let stderr = "";
        let settled = false;
        let timedOut = false;
        let timer: ReturnType<typeof setTimeout> | undefined;
        const finish = (outcome: CommandResult["outcome"]): void => {
          if (settled) return;
          settled = true;
          if (timer !== undefined) clearTimeout(timer);
          resolve({
            startedAt,
            durationMs: Date.now() - startedAtMs,
            outcome,
            stdout,
            stderr,
          });
        };
        child.stdout?.setEncoding("utf8");
        child.stderr?.setEncoding("utf8");
        child.stdout?.on("data", (chunk: string) => {
          stdout += chunk;
        });
        child.stderr?.on("data", (chunk: string) => {
          stderr += chunk;
        });
        child.on("error", (error: Error) => {
          finish({ kind: "spawn_error", message: error.message });
        });
        child.on("close", (code: number | null) => {
          if (timedOut) {
            finish({ kind: "timeout" });
            return;
          }
          finish({ kind: "exit", code: code ?? -1 });
        });
        timer = setTimeout(() => {
          timedOut = true;
          child.kill("SIGKILL");
        }, request.timeoutMs);
      });
    },
  };
}

// --- The shell ---

/**
 * The model boundary one command's step may consult: the catalog every generation
 * runs through, and the seats the judgements and the derivations are consulted
 * through.
 */
interface Boundary {
  readonly models: Models;
  readonly decider: DeciderEngine | undefined;
  readonly deciderStrong: DeciderEngine | undefined;
  readonly planner: PlannerSeat | undefined;
  readonly reviewer: SeatedReview | undefined;
  readonly qa: SeatedReview | undefined;
  readonly refactor: RefactorSeat | undefined;
}

/** A resolved boundary, or the code and detail of the boundary the environment cannot supply. */
type BoundaryResult =
  | { readonly ok: true; readonly value: Boundary }
  | { readonly ok: false; readonly code: DomainRejectionCode; readonly detail: string };

/** Which of the seats the step a command names actually consults. */
interface BoundaryNeed {
  readonly worker: boolean;
  readonly decider: boolean;
  readonly deciderStrong: boolean;
  readonly planner: boolean;
  readonly reviewer: boolean;
  readonly qa: boolean;
  readonly refactor: boolean;
}

/** No seat at all: the need of a command whose step consults none. */
const NO_SEAT: BoundaryNeed = {
  worker: false,
  decider: false,
  deciderStrong: false,
  planner: false,
  reviewer: false,
  qa: false,
  refactor: false,
};

/**
 * The seats a command's step consults, and no others: the ticket step consults the
 * planner, the implementation step runs the worker, the review step runs the fix
 * attempt the round may open and consults both review seats, the verdict step
 * consults both decision seats, the refactor step consults the detection seat and
 * the ordinary decision seat, and a resume picks up a worker attempt. Every other command resolves nothing, so its
 * step can neither block on a pair nor read one.
 */
function boundaryNeed(line: CommandLine): BoundaryNeed {
  if (line.command === "resume") return { ...NO_SEAT, worker: true };
  if (line.command !== "advance") return NO_SEAT;
  const phase = namedPhase(line);
  if (phase === "review") return { ...NO_SEAT, worker: true, reviewer: true, qa: true };
  if (phase === "refactor") return { ...NO_SEAT, refactor: true, decider: true };
  return {
    ...NO_SEAT,
    worker: phase === "implementation",
    decider: phase === "verdict",
    deciderStrong: phase === "verdict",
    planner: phase === "ticket",
  };
}

/**
 * The catalog a caller's own client makes: the one it supplied, or the library's
 * own catalog. This is the one place that decides what a caller's client means, so
 * a command that reads a run, a command that walks one and a step that consults a
 * model never disagree on which client they run over: a client the caller supplied
 * declares no provider of its own, and none is read from the environment for it.
 */
function catalogOf(seams: CliSeams): Catalog {
  return { models: seams.models ?? builtinModels(), providers: [], authDirectory: null };
}

/**
 * Resolve the seats the step consults, and only those: the worker's pair and the
 * seat its attempts run through, the planner's, the review seats' and the two
 * decision seats'.
 *
 * Each is resolved from the environment before the step runs, over a catalog the
 * shell builds for itself, so a pair the caller never configured blocks the command
 * while it still has written nothing. Neither pair is completed from a default, and
 * a pair the catalog does not hold is refused here rather than hours later, in the
 * middle of a run: a step that could not be walked is not started. A seat the step
 * never consults is not resolved and cannot refuse.
 */
function boundaryOf(line: CommandLine, seams: CliSeams): Promise<BoundaryResult> {
  const need = boundaryNeed(line);
  if (
    !need.worker &&
    !need.decider &&
    !need.deciderStrong &&
    !need.planner &&
    !need.reviewer &&
    !need.qa &&
    !need.refactor
  ) {
    // A step that consults no model resolves no pair and opens no provider
    // configuration: a misconfigured catalog must never make a run unreadable.
    return Promise.resolve({
      ok: true,
      value: {
        models: catalogOf(seams).models,
        decider: seams.decider,
        deciderStrong: seams.deciderStrong,
        planner: seams.planner,
        reviewer: seams.reviewer,
        qa: seams.qa,
        refactor: seams.refactor,
      },
    });
  }
  return boundaryOver(line, seams, need);
}

/**
 * Resolve the seats a step that consults a model needs, over the catalog the
 * caller's process gets: the one it supplied, or the one the environment declares.
 *
 * The credential of the provider a pair names is resolved before the step runs, so
 * a boundary whose key does not resolve blocks the command here, where it has still
 * written nothing, instead of failing hours later in the middle of a run. The
 * refusal names the source that did not resolve and never a credential.
 */
async function boundaryOver(
  line: CommandLine,
  seams: CliSeams,
  need: BoundaryNeed,
): Promise<BoundaryResult> {
  const environment = seams.environment ?? process.env;
  const loaded: Result<Catalog> =
    seams.models === undefined
      ? await loadCatalog(environment)
      : { ok: true, value: catalogOf(seams) };
  if (!loaded.ok) {
    return {
      ok: false,
      code: loaded.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: loaded.error[0]?.detail ?? "the model catalog cannot be built",
    };
  }
  const catalog = loaded.value;
  const models = catalog.models;
  if (need.worker) {
    const worker = resolveWorkerModel(environment, models);
    if (!worker.ok) {
      return {
        ok: false,
        code: worker.error[0]?.code ?? "MODEL_UNAVAILABLE",
        detail: worker.error[0]?.detail ?? "the worker's model is unavailable",
      };
    }
    const credential = await checkCredential(catalog, worker.value.provider);
    if (!credential.ok) {
      return {
        ok: false,
        code: credential.error[0]?.code ?? "MODEL_UNAVAILABLE",
        detail: credential.error[0]?.detail ?? "the worker's credential is unavailable",
      };
    }
  }
  let planner: PlannerSeat | undefined = seams.planner;
  if (need.planner) {
    const pair = resolveSeatModel(environment, models, PLANNER_SEAT);
    if (!pair.ok) {
      return {
        ok: false,
        code: pair.error[0]?.code ?? "MODEL_UNAVAILABLE",
        detail: pair.error[0]?.detail ?? "the planner's model is unavailable",
      };
    }
    const credential = await checkCredential(catalog, pair.value.provider);
    if (!credential.ok) {
      return {
        ok: false,
        code: credential.error[0]?.code ?? "MODEL_UNAVAILABLE",
        detail: credential.error[0]?.detail ?? "the planner's credential is unavailable",
      };
    }
    const seated = await plannerSeatOf(line, seams, catalog);
    if (!seated.ok) return { ok: false, code: seated.code, detail: seated.detail };
    planner = seated.value;
  }
  let decider: DeciderEngine | undefined = seams.decider;
  if (need.decider) {
    const seated = await deciderSeatOf(line, seams, catalog, DECIDER_SEAT);
    if (!seated.ok) return { ok: false, code: seated.code, detail: seated.detail };
    decider = seated.value;
  }
  let deciderStrong: DeciderEngine | undefined = seams.deciderStrong;
  if (need.deciderStrong) {
    const seated = await deciderSeatOf(line, seams, catalog, DECIDER_STRONG_SEAT);
    if (!seated.ok) return { ok: false, code: seated.code, detail: seated.detail };
    deciderStrong = seated.value;
  }
  let refactor: RefactorSeat | undefined = seams.refactor;
  if (need.refactor) {
    const seated = await refactorSeatOf(line, seams, catalog);
    if (!seated.ok) return { ok: false, code: seated.code, detail: seated.detail };
    refactor = seated.value;
  }
  let reviewer: SeatedReview | undefined = seams.reviewer;
  if (need.reviewer) {
    const seated = await reviewSeatOf(line, seams, catalog, "reviewer");
    if (!seated.ok) return { ok: false, code: seated.code, detail: seated.detail };
    reviewer = seated.value;
  }
  let qa: SeatedReview | undefined = seams.qa;
  if (need.qa) {
    const seated = await reviewSeatOf(line, seams, catalog, "qa");
    if (!seated.ok) return { ok: false, code: seated.code, detail: seated.detail };
    qa = seated.value;
  }
  return { ok: true, value: { models, decider, deciderStrong, planner, reviewer, qa, refactor } };
}

/**
 * One review seat the step is staffed with, or the detail of the boundary the
 * environment cannot supply: the seat a caller supplied is its own answer and is
 * never rebuilt, and a seat built here has its pair and its credential resolved
 * before the step runs, as every other seat's are.
 */
async function reviewSeatOf(
  line: CommandLine,
  seams: CliSeams,
  catalog: Catalog,
  seat: ReviewSeat,
): Promise<
  | { readonly ok: true; readonly value: SeatedReview }
  | { readonly ok: false; readonly code: DomainRejectionCode; readonly detail: string }
> {
  const supplied = seat === "reviewer" ? seams.reviewer : seams.qa;
  if (supplied !== undefined) return { ok: true, value: supplied };
  const built = createReviewSeat({
    seat,
    environment: seams.environment ?? process.env,
    models: catalog.models,
    workspace: required(line, "workspace"),
    store: required(line, "store"),
    restartLimit: restartLimitOf(line),
  });
  if (!built.ok) {
    return {
      ok: false,
      code: built.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: built.error[0]?.detail ?? `the ${seat} seat's model is unavailable`,
    };
  }
  const credential = await checkCredential(catalog, built.value.model.provider);
  if (!credential.ok) {
    return {
      ok: false,
      code: credential.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: credential.error[0]?.detail ?? `the ${seat} seat's credential is unavailable`,
    };
  }
  return { ok: true, value: built.value };
}

/**
 * The seat one run's tickets are derived through, or the detail of the boundary the
 * environment cannot supply. A seat the caller supplied is its own answer and is
 * never rebuilt here.
 */
async function plannerSeatOf(
  line: CommandLine,
  seams: CliSeams,
  catalog: Catalog,
): Promise<
  | { readonly ok: true; readonly value: PlannerSeat }
  | { readonly ok: false; readonly code: DomainRejectionCode; readonly detail: string }
> {
  if (seams.planner !== undefined) return { ok: true, value: seams.planner };
  const seat = createPlannerSeat({
    environment: seams.environment ?? process.env,
    models: catalog.models,
    workspace: required(line, "workspace"),
    store: required(line, "store"),
    restartLimit: restartLimitOf(line),
  });
  if (!seat.ok) {
    return {
      ok: false,
      code: seat.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: seat.error[0]?.detail ?? "the planner's model is unavailable",
    };
  }
  return { ok: true, value: seat.value };
}

/**
 * The detection seat the refactor step is staffed with, or the code and detail of
 * the boundary the environment cannot supply.
 *
 * A seat the caller supplied is its own answer and is never rebuilt. A seat built
 * here is built whole before the step runs: its pair is resolved, its credential is
 * checked, and the instructions it runs with are the published refactor planner's
 * contract, read from the file system — a contract that cannot be read blocks the
 * command, because a seat with no instructions would be asked a detection it was
 * never told how to run. The run's own restart limit is the one it is built with.
 */
async function refactorSeatOf(
  line: CommandLine,
  seams: CliSeams,
  catalog: Catalog,
): Promise<
  | { readonly ok: true; readonly value: RefactorSeat }
  | { readonly ok: false; readonly code: DomainRejectionCode; readonly detail: string }
> {
  if (seams.refactor !== undefined) return { ok: true, value: seams.refactor };
  const environment = seams.environment ?? process.env;
  const pair = resolveSeatModel(environment, catalog.models, REFACTOR_SEAT);
  if (!pair.ok) {
    return {
      ok: false,
      code: pair.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: pair.error[0]?.detail ?? "the detection seat's model is unavailable",
    };
  }
  const credential = await checkCredential(catalog, pair.value.provider);
  if (!credential.ok) {
    return {
      ok: false,
      code: credential.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: credential.error[0]?.detail ?? "the detection seat's credential is unavailable",
    };
  }
  const read = seams.readFile ?? ((path: string) => readFile(path, "utf8"));
  const instructions = await loadRefactorInstructions(read);
  if (!instructions.ok) {
    return {
      ok: false,
      code: instructions.error[0]?.code ?? "SCHEMA_UNSUPPORTED",
      detail: instructions.error[0]?.detail ?? "the detection seat's contract cannot be read",
    };
  }
  const built = createRefactorSeat({
    instructions: instructions.value,
    environment,
    models: catalog.models,
    workspace: required(line, "workspace"),
    store: required(line, "store"),
    restartLimit: restartLimitOf(line),
  });
  if (!built.ok) {
    return {
      ok: false,
      code: built.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: built.error[0]?.detail ?? "the detection seat's model is unavailable",
    };
  }
  return { ok: true, value: built.value };
}

/**
 * One decision seat the verdict step is staffed with, or the code and detail of the
 * boundary the environment cannot supply.
 *
 * A seat the caller supplied is its own answer and is never rebuilt. A seat built
 * here is built whole before the step runs: its pair is resolved, its credential is
 * checked, and the instructions it runs with are the published contract's, read
 * from the file system — a contract that cannot be read blocks the command, because
 * a seat with no instructions would be asked a question it was never told how to
 * answer. The run's own restart limit is the one it is built with.
 */
async function deciderSeatOf(
  line: CommandLine,
  seams: CliSeams,
  catalog: Catalog,
  seat: string,
): Promise<
  | { readonly ok: true; readonly value: DeciderEngine }
  | { readonly ok: false; readonly code: DomainRejectionCode; readonly detail: string }
> {
  const supplied = seat === DECIDER_SEAT ? seams.decider : seams.deciderStrong;
  if (supplied !== undefined) return { ok: true, value: supplied };
  const environment = seams.environment ?? process.env;
  const pair = resolveSeatModel(environment, catalog.models, seat);
  if (!pair.ok) {
    return {
      ok: false,
      code: pair.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: pair.error[0]?.detail ?? `the ${seat} seat's model is unavailable`,
    };
  }
  const credential = await checkCredential(catalog, pair.value.provider);
  if (!credential.ok) {
    return {
      ok: false,
      code: credential.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: credential.error[0]?.detail ?? `the ${seat} seat's credential is unavailable`,
    };
  }
  const read = seams.readFile ?? ((path: string) => readFile(path, "utf8"));
  const instructions = await loadDeciderInstructions(read);
  if (!instructions.ok) {
    return {
      ok: false,
      code: instructions.error[0]?.code ?? "SCHEMA_UNSUPPORTED",
      detail: instructions.error[0]?.detail ?? "the decision seat's contract cannot be read",
    };
  }
  const built = createChatDeciderEngine({
    seat,
    instructions: instructions.value,
    environment,
    models: catalog.models,
    workspace: required(line, "workspace"),
    store: required(line, "store"),
    restartLimit: restartLimitOf(line),
  });
  if (!built.ok) {
    return {
      ok: false,
      code: built.error[0]?.code ?? "MODEL_UNAVAILABLE",
      detail: built.error[0]?.detail ?? `the ${seat} seat's model is unavailable`,
    };
  }
  return { ok: true, value: built.value };
}

function pipelineOptions(
  line: CommandLine,
  seams: CliSeams,
  boundary: Boundary,
): PipelineOptions {
  const workspace = required(line, "workspace");
  const store = required(line, "store");
  const worker = seams.worker;
  const decider = boundary.decider;
  const deciderStrong = boundary.deciderStrong;
  const planner = boundary.planner;
  const reviewer = boundary.reviewer;
  const qa = boundary.qa;
  const refactor = boundary.refactor;
  const clock = seams.clock;
  return {
    workspace,
    store,
    git: seams.git?.(workspace) ?? gitRunnerFor(workspace),
    runner: seams.runner?.(workspace) ?? commandRunnerFor(workspace),
    environment: seams.environment ?? process.env,
    models: boundary.models,
    restartLimit: restartLimitOf(line),
    ...(worker === undefined ? {} : { worker }),
    ...(decider === undefined ? {} : { decider }),
    ...(deciderStrong === undefined ? {} : { deciderStrong }),
    ...(planner === undefined ? {} : { planner }),
    ...(reviewer === undefined ? {} : { reviewer }),
    ...(qa === undefined ? {} : { qa }),
    ...(refactor === undefined ? {} : { refactor }),
    ...(clock === undefined ? {} : { clock }),
  };
}

function summary(result: StepResult): string {
  const parts: string[] = [result.kind, `phase=${result.phase}`];
  if (result.verdict !== null) parts.push(`verdict=${result.verdict}`);
  if (result.code !== null) parts.push(`code=${result.code}`);
  parts.push(result.reason);
  return parts.join(" ");
}

function exitCodeOf(result: StepResult): number {
  switch (result.kind) {
    case "initialised":
    case "approved":
    case "advanced":
    case "resumed":
      return EXIT_ADVANCED;
    case "completed":
      // A completed run is a passing outcome only when the verdict says so.
      return result.verdict === "verified" ? EXIT_ADVANCED : EXIT_REFUSED;
    case "refused":
      return EXIT_REFUSED;
    case "blocked":
      return EXIT_BLOCKED;
    default:
      return EXIT_BLOCKED;
  }
}

/**
 * Read what the command line names, before any boundary is resolved: a command
 * this shell cannot run, or the flag that command needs, is a usage error and is
 * answered with the usage whatever the environment holds.
 */
function validate(line: CommandLine): void {
  switch (line.command) {
    case "init":
      required(line, "run");
      required(line, "goal");
      required(line, "branch");
      required(line, "base");
      break;
    case "approve-goal":
      required(line, "approver");
      break;
    case "advance":
      phaseOf(line);
      break;
    case "resume":
    case "show":
      break;
    default:
      throw new CliUsage(`${line.command} is not a command this shell runs`);
  }
  restartLimitOf(line);
}

/**
 * The phase a command's step runs in, for a message printed before any step
 * runs: the phase the command names, and `ticket` for a command that names none.
 */
function phaseOfCommand(line: CommandLine): Phase {
  return namedPhase(line) ?? "ticket";
}

export async function main(
  argv: readonly string[],
  io: CliIo,
  seams: CliSeams = {},
): Promise<number> {
  let line: CommandLine;
  try {
    line = parseArguments(argv);
    validate(line);
  } catch (error) {
    io.err(`${error instanceof CliUsage ? error.message : String(error)}\n${USAGE}`);
    return EXIT_REFUSED;
  }
  try {
    if (line.command === "show") {
      // The chain view is the command's whole output, and it is read through the
      // read-only projection: printing it writes nothing, and a reader needs no
      // model pair of its own to read a run.
      const chain = await showChain(
        pipelineOptions(line, seams, {
          models: catalogOf(seams).models,
          decider: seams.decider,
          deciderStrong: seams.deciderStrong,
          planner: seams.planner,
          reviewer: seams.reviewer,
          qa: seams.qa,
          refactor: seams.refactor,
        }),
      );
      if (!chain.ok) {
        const first = chain.error[0];
        io.out(
          `blocked phase=ticket code=${first?.code ?? "STORE_INCONSISTENT"} ${first?.detail ?? ""}`,
        );
        return EXIT_BLOCKED;
      }
      if (chain.value === null) {
        io.out("blocked phase=ticket the store holds no run");
        return EXIT_BLOCKED;
      }
      io.out(JSON.stringify(chain.value));
      return EXIT_ADVANCED;
    }
    // The seats the step consults are resolved before it runs, and only those: a
    // command that cannot be walked is blocked while it has written nothing.
    const boundary = await boundaryOf(line, seams);
    if (!boundary.ok) {
      io.out(`blocked phase=${phaseOfCommand(line)} code=${boundary.code} ${boundary.detail}`);
      return EXIT_BLOCKED;
    }
    const result = await step(line, seams, boundary.value);
    io.out(summary(result));
    return exitCodeOf(result);
  } catch (error) {
    if (error instanceof CliUsage) {
      io.err(`${error.message}\n${USAGE}`);
      return EXIT_REFUSED;
    }
    const detail = error instanceof Error ? error.message : String(error);
    io.err(`${line.command}: ${detail}`);
    return EXIT_BLOCKED;
  }
}

/** Run the one step the command line names, and no other. */
async function step(
  line: CommandLine,
  seams: CliSeams,
  boundary: Boundary,
): Promise<StepResult> {
  const options = pipelineOptions(line, seams, boundary);
  switch (line.command) {
    case "init": {
      const read = seams.readFile ?? ((path: string) => readFile(path, "utf8"));
      return await initRun(options, {
        runId: required(line, "run"),
        request: await read(required(line, "goal")),
        expectedBranch: required(line, "branch"),
        baseCommit: required(line, "base"),
      });
    }
    case "approve-goal":
      return await approveGoal(options, { approver: required(line, "approver") });
    case "advance":
      return await advance(options, { from: phaseOf(line) });
    case "resume":
      return await resumeRun(options);
    default:
      throw new CliUsage(`${line.command} is not a command this shell runs`);
  }
}

// --- The entry point: run the shell only when it was invoked as one ---

const invoked = process.argv[1] !== undefined && fileURLToPath(import.meta.url) === process.argv[1];
if (invoked) {
  const writer = (stream: NodeJS.WriteStream) => (printed: string): void => {
    stream.write(`${printed}\n`);
  };
  process.exitCode = await main(process.argv.slice(2), {
    out: writer(process.stdout),
    err: writer(process.stderr),
  });
}
