import { createHash } from "node:crypto";
import { createReadStream } from "node:fs";
import { join } from "node:path";

import { sha256Hex } from "./bytes.ts";
import type { GitResult, GitRunner, GuardError, GuardResult } from "./guards.ts";
import type { ConventionFact, Result, RunConventions } from "./schema.ts";

export type AreaGranularity = "module" | "repository";

/** The selector detection froze: one granularity, its targets and the digest of its manifest. */
export interface SealedArea {
  readonly granularity: AreaGranularity;
  readonly targets: readonly string[];
  readonly sealed: string;
}

/** What a caller hands the detect dispatch: the area the goal declared, its references and its git. */
export interface DetectionDispatchInput {
  readonly areaScope: readonly string[];
  readonly references: string;
  readonly git: GitRunner;
}

/** The `mode: detect` envelope, and the selector it carries so the two cannot diverge. */
export interface DetectionEnvelope {
  readonly prompt: string;
  readonly selector: SealedArea;
}

/**
 * Render the `mode: detect` envelope for the area the goal declared, sealing the
 * tracked files of that area by the sha256 of their bytes. The selector the caller
 * records is the one the prompt carries, so the two cannot diverge.
 */
export async function detectionDispatch(
  input: DetectionDispatchInput,
): Promise<GuardResult<DetectionEnvelope>> {
  if (input.areaScope.length === 0) {
    return {
      ok: false,
      error: [
        {
          code: "SCHEMA_UNSUPPORTED",
          detail: "areaScope is empty, and a selector with no target would widen to the whole repository",
        },
      ],
    };
  }
  const granularity = isRepositoryScope(input.areaScope) ? "repository" : "module";
  const targets = repositoryTargets(granularity, input.areaScope);
  const args = listingCommand(granularity, targets);
  const listing = await input.git.run(args);
  if (listing.status !== 0) {
    return { ok: false, error: [gitRejection(args, listing)] };
  }
  const manifest = await readManifest(input.git.root, listing.stdout);
  if (!manifest.ok) return manifest;
  const selector: SealedArea = {
    granularity,
    targets,
    sealed: sha256Hex(manifest.value),
  };
  return { ok: true, value: { prompt: detectPrompt(selector, input.references), selector } };
}

/** The repository root is the one area scope whose target is the empty string. */
function isRepositoryScope(areaScope: readonly string[]): boolean {
  return areaScope.length === 1 && areaScope[0] === "";
}

/** The targets the selector carries: the area paths as given, or the root's empty string. */
function repositoryTargets(
  granularity: AreaGranularity,
  areaScope: readonly string[],
): readonly string[] {
  return granularity === "repository" ? [""] : areaScope;
}

/**
 * The listing command: the tracked paths only, NUL-separated and relative to the top of the
 * working tree whatever the cwd. An empty pathspec is not a valid target, so the root drops it.
 */
function listingCommand(
  granularity: AreaGranularity,
  targets: readonly string[],
): readonly string[] {
  if (granularity === "repository") return ["ls-files", "--full-name", "-z"];
  return ["ls-files", "--full-name", "-z", "--", ...targets];
}

/** A git invocation that could not run: the workspace identity cannot be established. */
function gitRejection(args: readonly string[], result: GitResult): GuardError {
  return {
    code: "WORKSPACE_MISMATCH",
    detail: `git ${args.join(" ")} exited ${result.status}: ${result.stderr.trim()}`,
  };
}

/**
 * The manifest detection seals: one line per tracked file, `<sha256 of its bytes>  <path>`
 * with two spaces, sorted by path. A listed file whose bytes cannot be read leaves the
 * workspace unknown, so the seal is refused rather than approximated.
 */
async function readManifest(root: string, stdout: string): Promise<GuardResult<string>> {
  const paths = [...new Set(stdout.split("\0").filter((path) => path.length > 0))].sort();
  const lines: string[] = [];
  for (const path of paths) {
    let digest: string;
    try {
      digest = await fileDigest(join(root, path));
    } catch (error) {
      const reason = error instanceof Error ? error.message : String(error);
      return {
        ok: false,
        error: [
          {
            code: "WORKSPACE_MISMATCH",
            detail: `the listing names ${path}, and its bytes cannot be read under ${root}: ${reason}`,
            paths: [path],
          },
        ],
      };
    }
    lines.push(`${digest}  ${path}\n`);
  }
  return { ok: true, value: lines.join("") };
}

/** The sha256 of one file's bytes: the stream feeds the hash whole chunks, so no decode stands between them. */
async function fileDigest(path: string): Promise<string> {
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(path)) {
    hash.update(chunk);
  }
  return hash.digest("hex");
}

/** The `mode: detect` envelope: one selector branch, its seal and its reference directory. */
function detectPrompt(selector: SealedArea, references: string): string {
  return [
    "mode: detect",
    "selector:",
    "  area:",
    "    mode: area",
    `    granularity: ${selector.granularity}`,
    `    targets: ${JSON.stringify(selector.targets)}`,
    `    sealed: ${selector.sealed}`,
    `references: ${references}`,
  ].join("\n") + "\n";
}

export type CandidatePriority = "P1" | "P2" | "P3";

/** One detected refactor candidate: its id, its category row, its priority and its block. */
export interface Candidate {
  readonly id: string;
  readonly category: string;
  readonly priority: CandidatePriority;
  readonly block: string;
}

/** One finding detection could not resolve: never a candidate, so it takes no disposition. */
export interface UnresolvedFinding {
  readonly id: string;
  readonly line: string;
}

export interface ParsedCandidates {
  readonly candidates: readonly Candidate[];
  readonly unresolved: readonly UnresolvedFinding[];
}

/**
 * Read the candidate block the detect seat answered with. Findings become
 * candidates, unresolved bullets stay outside them, and the filtered rows are
 * not parsed at all: they are the run's material, not the plan's.
 */
export function parseCandidates(raw: string): Result<ParsedCandidates> {
  const lines = raw.split("\n");
  const blocked = lines.find((line) => BLOCKED_HEADING.test(line));
  if (blocked !== undefined) {
    return refuseCandidates(
      `the answer is the refactor planner's blocked form, which carries no candidates: ${blocked}`,
    );
  }
  const findings = sectionLines(lines, FINDINGS_HEADING);
  if (findings === null) {
    return refuseCandidates('the answer carries no "### Findings" section');
  }
  const candidates = readCandidates(findings);
  if (!candidates.ok) return candidates;
  return {
    ok: true,
    value: {
      candidates: candidates.value,
      unresolved: readUnresolved(sectionLines(lines, UNRESOLVED_HEADING)),
    },
  };
}

/**
 * Split the candidates by the priority detection assigned them. Priority is a
 * rule, not a judgement, so nothing is chosen here: P1 and P2 travel to the plan
 * in the order they arrived, and P3 travels to the decision seat.
 */
export function partitionCandidates(
  candidates: readonly Candidate[],
): CandidatePartition {
  return {
    plan: candidates.filter((candidate) => candidate.priority !== "P3"),
    decider: candidates.filter((candidate) => candidate.priority === "P3"),
  };
}

/** A rejection of the detection answer: one error naming what arrived. */
function refuseCandidates(detail: string): Result<never> {
  return { ok: false, error: [{ code: "SCHEMA_UNSUPPORTED", detail }] };
}

/** A heading that opens or closes a section, at the level the template uses. */
const SECTION_HEADING = /^(##|###)\s/;

/** The `### Findings` heading, and the header the unresolved list carries its parenthetical in. */
const FINDINGS_HEADING = /^### Findings\s*$/;
const UNRESOLVED_HEADING = /^### Unresolved\b/;

/** A findings row, and the prefix that marks one even when it is malformed. */
const CANDIDATE_HEADING = /^####\s+\[RF-/;
const FINDING_HEADING = /^####\s+\[(RF-[0-9]+)\]\s+(A[1-4])\s+(.+):\s*(P[1-3])\s*$/;

/** An unresolved finding: a finding detection could not settle, so it is no candidate. */
const UNRESOLVED_BULLET = /^-\s+\[(RF-U[0-9]+)\]/;

/** The shell a run of either mode emits when it cannot proceed at all. */
const BLOCKED_HEADING = /^##\s+BLOCKED\s*$/;

/** The bullet that carries what a candidate was measured on, which a row cannot omit. */
const EVIDENCE_BULLET = /^-\s+Evidence:/;

/** The lines under one `###` heading, up to the next `##` or `###` heading. */
function sectionLines(lines: readonly string[], heading: RegExp): string[] | null {
  const start = lines.findIndex((line) => heading.test(line));
  if (start === -1) return null;
  const rest = lines.slice(start + 1);
  const end = rest.findIndex((line) => SECTION_HEADING.test(line));
  return end === -1 ? rest : rest.slice(0, end);
}

/** The priority vocabulary, read from a heading rather than coerced into it. */
function isPriority(value: string | undefined): value is CandidatePriority {
  return value === "P1" || value === "P2" || value === "P3";
}

/**
 * One candidate per findings row: the id, the category row, the priority and the
 * row verbatim, heading and bullets, so the plan carries what detection measured.
 */
function readCandidates(lines: readonly string[]): Result<readonly Candidate[]> {
  const candidates: Candidate[] = [];
  let index = 0;
  while (index < lines.length) {
    const heading = lines[index] ?? "";
    if (!CANDIDATE_HEADING.test(heading)) {
      index += 1;
      continue;
    }
    const found = FINDING_HEADING.exec(heading);
    const id = found?.[1];
    const category = found?.[3];
    const priority = found?.[4];
    if (id === undefined || category === undefined || !isPriority(priority)) {
      return refuseCandidates(`a findings row is not "[RF-n] A<n> <category>: P<n>": ${heading}`);
    }
    index += 1;
    const bullets: string[] = [];
    while (index < lines.length && (lines[index] ?? "").startsWith("- ")) {
      bullets.push(lines[index] ?? "");
      index += 1;
    }
    const evidence = bullets.find((bullet) => EVIDENCE_BULLET.test(bullet));
    if (evidence === undefined) {
      return refuseCandidates(`candidate ${id} carries no "- Evidence:" bullet: ${heading}`);
    }
    if (evidence.replace(EVIDENCE_BULLET, "").trim().length === 0) {
      return refuseCandidates(`candidate ${id} carries an empty "- Evidence:" bullet: ${heading}`);
    }
    candidates.push({ id, category, priority, block: [heading, ...bullets].join("\n") });
  }
  return { ok: true, value: candidates };
}

/** The `[RF-U<n>]` bullets, verbatim, as the findings detection could not resolve. */
function readUnresolved(lines: readonly string[] | null): readonly UnresolvedFinding[] {
  if (lines === null) return [];
  const unresolved: UnresolvedFinding[] = [];
  for (const line of lines) {
    const id = UNRESOLVED_BULLET.exec(line)?.[1];
    if (id === undefined) continue;
    unresolved.push({ id, line });
  }
  return unresolved;
}

export interface CandidatePartition {
  readonly plan: readonly Candidate[];
  readonly decider: readonly Candidate[];
}

export interface CycleCount {
  readonly count: number;
  readonly clamped: boolean;
}

/** The band a cycle count may fall in, both bounds included. */
const CYCLE_FLOOR = 1;
const CYCLE_CEILING = 4;

/**
 * The cycle count the caller may run, read inside the band the run still has.
 * The clamp is the machine defending itself, not the normal path:
 * `agents/coding/chain-decider/AGENT.md` promises a count inside the band it was
 * offered, and that seat's own document is validated against the band, so a
 * `clamped: true` means the two disagreed and the caller records it as such. A
 * spent band yields zero, and the caller closes the chain instead of running
 * another round.
 */
export function cycleBand(requested: number, remaining: number): CycleCount {
  const ceiling = Math.min(CYCLE_CEILING, Math.trunc(remaining));
  if (ceiling < CYCLE_FLOOR) return { count: 0, clamped: requested !== 0 };
  const asked = Number.isFinite(requested) ? Math.trunc(requested) : CYCLE_FLOOR;
  const count = Math.min(Math.max(asked, CYCLE_FLOOR), ceiling);
  return { count, clamped: count !== requested };
}

/** What a caller hands the plan dispatch: the frozen selector, the selected candidates and the conventions. */
export interface PlanDispatchInput {
  readonly selector: SealedArea;
  readonly candidates: readonly Candidate[];
  readonly conventions: RunConventions;
}

/**
 * Render the `mode: plan` envelope: the selector detection froze, the candidates
 * the caller selected with their blocks byte for byte, and the conventions the
 * derived ticket froze. The type system is the validation of the conventions, so
 * no runtime check stands here.
 */
export function planDispatch(input: PlanDispatchInput): string {
  const blocks = input.candidates.map((candidate) => candidate.block);
  return [
    "mode: plan",
    "selector:",
    "  area:",
    "    mode: area",
    `    granularity: ${input.selector.granularity}`,
    `    targets: ${JSON.stringify(input.selector.targets)}`,
    `    sealed: ${input.selector.sealed}`,
    "candidates:",
    ...(blocks.length === 0 ? [] : [blocks.join("\n\n")]),
    "conventions:",
    conventionLine("test_framework", input.conventions.test_framework),
    conventionLine("test_layout_naming", input.conventions.test_layout_naming),
    conventionLine("source_layout_naming", input.conventions.source_layout_naming),
    conventionLine("full_suite_command", input.conventions.full_suite_command),
  ].join("\n") + "\n";
}

/** One convention fact as the plan side reads it: the value in quotes and its evidence. */
function conventionLine(name: string, fact: ConventionFact): string {
  return `  ${name}: "${fact.value}" (evidence: ${fact.evidence})`;
}
