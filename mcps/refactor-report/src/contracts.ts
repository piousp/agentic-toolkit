import path from "node:path";

import { z } from "zod";

import type { LineRange } from "./linediff.ts";
import type { ComplexityUnit, MaxComplexity } from "./metrics.ts";
import type { SkippedFile } from "./scope.ts";

// D1: snake_case from the wire to the JSON, one spelling everywhere, so the schema,
// the TypeScript type and the printed answer are the same strings.
export const MEASURE_VERB = "measure";
export const PREVIEW_LANGUAGE = "typescript";
export const MEASURE_LANGUAGES = ["typescript", "java", "scala"] as const;
export type MeasureLanguage = (typeof MEASURE_LANGUAGES)[number];

// The metric vocabulary both verbs report. The plan fixes the field and leaves the
// literal to the package, so this names the version of that vocabulary. The literal
// moves when MEASURE_METRICS gains, loses or renames a metric, or when the answer for
// one metric changes for the same input: a reader that keeps an answer compares this
// version before comparing the numbers.
export const MEASURE_METRICSET = "v2";
export const MEASURE_METRICS = [
  "loc",
  "functions",
  "max_complexity",
  "importers",
  "sha256",
] as const;

export type MeasureMetric = (typeof MEASURE_METRICS)[number];

// R1/D3: the scope is a discriminated union, one mode and no overlapping field.
export type SymbolSelector = {
  readonly kind: "function" | "class";
  readonly path: string;
  readonly symbol: string;
};

export type ModuleSelector = { readonly kind: "module"; readonly path: string };
export type RepositorySelector = { readonly kind: "repository" };

export type AreaSelector = SymbolSelector | ModuleSelector | RepositorySelector;

export type DiffScopeRequest = {
  readonly mode: "diff";
  readonly base: string;
  readonly paths?: readonly string[];
};

export type AreaScopeRequest = { readonly mode: "area"; readonly area: AreaSelector };

export type MeasureRequest = {
  readonly scope: DiffScopeRequest | AreaScopeRequest;
  readonly select?: readonly MeasureMetric[];
};

// R4: every reported number travels with the argv that reproduces it.
export type MeasureEvidenceEntry = { readonly command: string };

// R4/D8: an evidence command is a line a caller pastes into a shell, so a token that
// carries a blank or a quote travels quoted and every other token keeps the spelling
// it had. Both verbs spell their evidence this way, so one helper spells it.
const BARE_ARGUMENT = /^[A-Za-z0-9_@%+=:,./#-]+$/;

function quoteArgument(argument: string): string {
  if (BARE_ARGUMENT.test(argument)) {
    return argument;
  }
  return `'${argument.replaceAll("'", "'\\''")}'`;
}

export function commandLine(tokens: readonly string[]): string {
  return tokens.map(quoteArgument).join(" ");
}

// R3/D5: an evidence command is pasted in the tree it measured, so the build cannot be
// named by the bare `dist/cli.js` that exists at the package root only. The entry token
// is the path from the measured root to the built file, whose directory is resolved the
// way `rulesetDir` resolves the rulesets: beside the sources and below dist alike. The
// quoting stays with `commandLine`, so both verbs spell their evidence the same way.
export function evidenceCommand(workspaceRoot: string, args: readonly string[]): string {
  const entry = path.resolve(import.meta.dirname, "..", "dist", "cli.js");
  return commandLine(["node", path.relative(workspaceRoot, entry), ...args]);
}

// `select` narrows what the answer reports, so a metric the request did not ask
// for is absent instead of zero: a zero that was never measured is a number the
// caller would trust. The metric keys are optional for that reason, and the
// evidence carries exactly the metrics that travelled.
export type MeasureEvidence = Readonly<Partial<Record<MeasureMetric, MeasureEvidenceEntry>>>;

export type MeasureFileEntry = {
  readonly path: string;
  readonly language: MeasureLanguage;
  // Outside MEASURE_METRICS like `language`: always reported, never selected away.
  readonly parse_error: boolean;
  readonly sha256?: string;
  readonly loc?: number;
  readonly functions?: number;
  readonly max_complexity?: MaxComplexity;
  // The count covers every module of the measured tree that imports the path,
  // test files included: it is the radius a change to the file reaches, not a
  // production-coupling figure.
  readonly importers?: number;
  // R3: the per-unit breakdown travels only in the function and class
  // granularities, where the selector named the units; module and repository omit
  // the key instead of reporting an empty list.
  readonly units?: readonly ComplexityUnit[];
  readonly evidence: MeasureEvidence;
};

export type MeasureScopeSummary = {
  readonly mode: "diff" | "area";
  readonly base: string | null;
  readonly base_commit: string | null;
  readonly area: AreaSelector | null;
  readonly files: readonly string[];
  readonly skipped: readonly SkippedFile[];
};

// D2: root is always the reported "."; the type stays a string because the value is
// a constant of the answer, not a literal type of the contract.
export type MeasureResponse = {
  readonly verb: typeof MEASURE_VERB;
  readonly metricset: string;
  readonly root: string;
  readonly scope: MeasureScopeSummary;
  readonly files: readonly MeasureFileEntry[];
};

const symbolSelectorSchema = z.strictObject({
  kind: z.enum(["function", "class"]),
  path: z.string().min(1),
  symbol: z.string().min(1),
});

const moduleSelectorSchema = z.strictObject({
  kind: z.literal("module"),
  path: z.string().min(1),
});

const repositorySelectorSchema = z.strictObject({ kind: z.literal("repository") });

export const areaSelectorSchema = z.discriminatedUnion("kind", [
  symbolSelectorSchema,
  moduleSelectorSchema,
  repositorySelectorSchema,
]);

// D3: the scope schema stays permissive on the one axis the resolvers own — which
// mode the request carries — so a scope naming both modes or neither reaches the
// resolver and comes back as SCOPE_DOUBLE or SCOPE_MISSING with its own code,
// instead of a PARAM_INVALID that would swallow the distinction. Every field here
// is one whose rejection code the resolver already produces, and a key it does not
// know is still refused.
export const measureScopeSchema = z.strictObject({
  mode: z.unknown().optional(),
  base: z.unknown().optional(),
  paths: z.array(z.string()).optional(),
  area: areaSelectorSchema.optional(),
});

export const measureRequestSchema = z.strictObject({
  scope: measureScopeSchema,
  select: z.array(z.enum([...MEASURE_METRICS])).optional(),
});

// D7: the shape of the answer is declared beside the shape of the request and derived
// from the same types, so a field the producer stops reporting or starts reporting is a
// schema this file has to follow: `satisfies` turns that divergence from a wire document
// a client validates against the wrong schema into a type-check the build refuses.
const measureEvidenceEntrySchema = z.strictObject({
  command: z.string(),
}) satisfies z.ZodType<MeasureEvidenceEntry>;

// The evidence is a partial record over the vocabulary: a metric `select` did not ask
// for is absent instead of zero, so the record carries exactly the keys that travelled.
const measureEvidenceSchema = z.partialRecord(
  z.enum([...MEASURE_METRICS]),
  measureEvidenceEntrySchema,
) satisfies z.ZodType<MeasureEvidence>;

const complexityUnitSchema = z.strictObject({
  name: z.string(),
  start_line: z.number(),
  complexity: z.number(),
}) satisfies z.ZodType<ComplexityUnit>;

// A file that declares no unit reports the metric with a null unit and a null line
// instead of omitting the key, which is what the type says.
const maxComplexitySchema = z.strictObject({
  value: z.number(),
  unit: z.string().nullable(),
  start_line: z.number().nullable(),
}) satisfies z.ZodType<MaxComplexity>;

// D10: the two reasons a path the diff named is not measured: a deletion has nothing
// left to read, and a path outside the measured languages is not this server's to read.
const skippedFileSchema = z.strictObject({
  path: z.string(),
  reason: z.enum(["deleted", "out_of_language_scope"]),
}) satisfies z.ZodType<SkippedFile>;

// R3: `units` travels only in the function and class granularities, where the selector
// named the units; the module and repository answers omit the key instead of reporting an
// empty list. Every metric key is optional for the same reason the evidence is partial.
const measureFileEntrySchema = z.strictObject({
  path: z.string(),
  language: z.enum([...MEASURE_LANGUAGES]),
  parse_error: z.boolean(),
  sha256: z.string().optional(),
  loc: z.number().optional(),
  functions: z.number().optional(),
  max_complexity: maxComplexitySchema.optional(),
  importers: z.number().optional(),
  units: z.array(complexityUnitSchema).optional(),
  evidence: measureEvidenceSchema,
}) satisfies z.ZodType<MeasureFileEntry>;

// The scope summary spreads one shape over both modes: the diff keys are null in the
// area answer, which is what the resolvers report and the type declares.
const measureScopeSummarySchema = z.strictObject({
  mode: z.enum(["diff", "area"]),
  base: z.string().nullable(),
  base_commit: z.string().nullable(),
  area: areaSelectorSchema.nullable(),
  files: z.array(z.string()),
  skipped: z.array(skippedFileSchema),
}) satisfies z.ZodType<MeasureScopeSummary>;

// the metricset literal moved to v2 because a .java or .scala file goes from skipped
// to measured and the document moves `language` from the top level into each file.
export const measureResponseSchema = z.strictObject({
  verb: z.literal(MEASURE_VERB),
  metricset: z.literal(MEASURE_METRICSET),
  root: z.string(),
  scope: measureScopeSummarySchema,
  files: z.array(measureFileEntrySchema),
}) satisfies z.ZodType<MeasureResponse>;

// R5: the recipe grammar the contract fixes for `preview`. It travels here with the
// service it describes: a published rule set, named by the prefix of its content
// digest, and the rules of that set the recipe selects.
const RECIPE_REFERENCE = /^[a-z0-9][a-z0-9-]*\.yaml#sha256:[0-9a-f]{12}$/;

export const previewRequestSchema = z.strictObject({
  recipe: z.strictObject({
    ruleset: z.string().regex(RECIPE_REFERENCE),
    rules: z.array(z.string()).optional(),
  }),
  paths: z.array(z.string()),
});

export const PREVIEW_VERB = "preview";

export type PreviewRecipe = {
  readonly ruleset: string;
  readonly rules?: readonly string[];
};

export type PreviewRequest = {
  readonly recipe: PreviewRecipe;
  readonly paths: readonly string[];
};

// The delta a preview reports is the difference an applied recipe would make, so a
// negative number is a metric the change reduces and a zero is a metric it leaves.
export type PreviewDelta = {
  readonly loc: number;
  readonly functions: number;
  readonly max_complexity: number;
  readonly importers: number;
};

export type PreviewEvidence = {
  readonly diff: MeasureEvidenceEntry;
  readonly delta: MeasureEvidenceEntry;
};

// R5: an origin the recipe edits is `modified`; a module the recipe would create is
// `created`, and its ranges and delta are read against the empty text it holds now.
export type PreviewFileEntry = {
  readonly path: string;
  readonly status: "modified" | "created";
  readonly ranges: readonly LineRange[];
  readonly diff: string;
  readonly delta: PreviewDelta;
  readonly evidence: PreviewEvidence;
};

export type PreviewRulesetSummary = {
  readonly name: string;
  readonly ruleset_digest: string;
  readonly rules: readonly string[];
};

export type PreviewDocumentEvidence = {
  readonly ruleset_digest: MeasureEvidenceEntry;
  readonly change_digest: MeasureEvidenceEntry;
};

// `applied` is the literal false: the service holds no code path that writes to the
// tree, and the answer says so in the type as well as in the value.
export type PreviewResponse = {
  readonly verb: typeof PREVIEW_VERB;
  readonly applied: false;
  readonly language: typeof PREVIEW_LANGUAGE;
  readonly metricset: string;
  readonly ruleset: PreviewRulesetSummary;
  readonly change_digest: string;
  readonly paths: readonly string[];
  readonly files: readonly PreviewFileEntry[];
  readonly evidence: PreviewDocumentEvidence;
};

// R5/D7: the shape of the answer is declared beside the shape of the request, from the
// same types, so `satisfies` refuses to build when the producer and the published wire
// document drift apart. The delta is the difference an applied recipe would make, so its
// four numbers carry a sign and no minimum: a reduction is a negative number.
const lineRangeSchema = z.strictObject({
  start_line: z.number(),
  end_line: z.number(),
}) satisfies z.ZodType<LineRange>;

const previewDeltaSchema = z.strictObject({
  loc: z.number(),
  functions: z.number(),
  max_complexity: z.number(),
  importers: z.number(),
}) satisfies z.ZodType<PreviewDelta>;

// Each of the two values a file carries travels with one command, which is the same entry
// shape a measured number uses.
const previewEvidenceSchema = z.strictObject({
  diff: measureEvidenceEntrySchema,
  delta: measureEvidenceEntrySchema,
}) satisfies z.ZodType<PreviewEvidence>;

// R5: `modified` is an origin the recipe edits and `created` a module it would add, and
// those two are the whole set: a third wire spelling would be a change no type declares.
const previewFileEntrySchema = z.strictObject({
  path: z.string(),
  status: z.enum(["modified", "created"]),
  ranges: z.array(lineRangeSchema),
  diff: z.string(),
  delta: previewDeltaSchema,
  evidence: previewEvidenceSchema,
}) satisfies z.ZodType<PreviewFileEntry>;

const previewRulesetSummarySchema = z.strictObject({
  name: z.string(),
  ruleset_digest: z.string(),
  rules: z.array(z.string()),
}) satisfies z.ZodType<PreviewRulesetSummary>;

const previewDocumentEvidenceSchema = z.strictObject({
  ruleset_digest: measureEvidenceEntrySchema,
  change_digest: measureEvidenceEntrySchema,
}) satisfies z.ZodType<PreviewDocumentEvidence>;

// D8/D9: the schema validates the answer the service already produces and moves no
// vocabulary: `applied` is the literal false the type declares, so the published shape
// says the tree is untouched instead of publishing a boolean a caller would have to read
// the filter of the process to trust.
export const previewResponseSchema = z.strictObject({
  verb: z.literal(PREVIEW_VERB),
  applied: z.literal(false),
  language: z.literal(PREVIEW_LANGUAGE),
  metricset: z.literal(MEASURE_METRICSET),
  ruleset: previewRulesetSummarySchema,
  change_digest: z.string(),
  paths: z.array(z.string()),
  files: z.array(previewFileEntrySchema),
  evidence: previewDocumentEvidenceSchema,
}) satisfies z.ZodType<PreviewResponse>;
