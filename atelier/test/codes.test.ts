import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

// The two families the design requires: domain rejections are recorded in the
// receipt; protocol errors mutate nothing. The expected values are the plan's
// vocabulary, written down independently of the modules that consume it.
const DOMAIN_REJECTIONS = [
  "ATTEMPT_IN_FLIGHT",
  "BASELINE_FAILED",
  "CHECK_DISAGREEMENT",
  "CHECK_FAILED",
  "CHECK_TIMEOUT",
  "DECISION_INVALID",
  "DECISION_PENDING",
  "DERIVATION_PENDING",
  "DIFF_INVALID",
  "DIFF_OUTSIDE_PATHS",
  "EMPTY_DIFF",
  "ESCALATION_EXHAUSTED",
  "EVIDENCE_TOO_LARGE",
  "GOAL_INVALID",
  "HUMAN_APPROVAL_REQUIRED",
  "INVALID_TRANSITION",
  "MODEL_UNAVAILABLE",
  "OBJECTIVE_RECHECK_FAILED",
  "RESTART_LIMIT_REACHED",
  "REVIEW_BLOCKED",
  "ROUND_PENDING",
  "RUN_COMPLETED",
  "SCHEMA_UNSUPPORTED",
  "TICKET_INVALID",
  "TICKET_OUTSIDE_GOAL",
  "TOOL_ENV_MISSING",
  "TOOL_REFUSED",
  "WORKSPACE_MISMATCH",
];

const PROTOCOL_ERRORS = [
  "REQUEST_ID_CONFLICT",
  "REVISION_CONFLICT",
  "RUN_BUSY",
  "STORE_INCONSISTENT",
];

/** Modules that consume the vocabulary and must not declare their own copy. */
const CONSUMERS: readonly string[] = ["schema.ts", "guards.ts", "machine.ts"];

function sourceOf(file: string): Promise<string> {
  return readFile(new URL(`../src/${file}`, import.meta.url), "utf8");
}

async function loadCodes(): Promise<Record<string, unknown>> {
  try {
    return (await import("../src/codes.ts")) as unknown as Record<string, unknown>;
  } catch (error) {
    assert.fail(`src/codes.ts must exist and export the rejection vocabulary: ${String(error)}`);
    throw error;
  }
}

function sorted(values: readonly string[]): string[] {
  return [...values].sort();
}

interface TypeDeclaration {
  name: string;
  body: string;
}

/** Every `export type X = ...;` declaration of one source file. */
function typeDeclarations(text: string): TypeDeclaration[] {
  const declarations: TypeDeclaration[] = [];
  const pattern = /export type (\w+) =([\s\S]*?);/g;
  for (let match = pattern.exec(text); match !== null; match = pattern.exec(text)) {
    declarations.push({ name: match[1] ?? "", body: match[2] ?? "" });
  }
  return declarations;
}

test("the rejection vocabulary is declared once in codes.ts, split in domain rejections and protocol errors", async () => {
  const codes = await loadCodes();

  assert.deepEqual(
    sorted((codes["DOMAIN_REJECTION_CODES"] ?? []) as string[]),
    sorted(DOMAIN_REJECTIONS),
    "codes.ts must declare exactly the domain rejections the receipt records",
  );
  assert.deepEqual(
    sorted((codes["PROTOCOL_ERROR_CODES"] ?? []) as string[]),
    sorted(PROTOCOL_ERRORS),
    "codes.ts must declare exactly the protocol errors that mutate nothing",
  );

  for (const file of CONSUMERS) {
    const text = await sourceOf(file);
    assert.match(
      text,
      /from "\.\/codes\.ts"/,
      `${file} must take the rejection vocabulary from codes.ts`,
    );
    assert.deepEqual(
      typeDeclarations(text)
        .filter((declaration) => /Code$/.test(declaration.name) && declaration.body.includes('"'))
        .map((declaration) => declaration.name),
      [],
      `${file} must not declare a second rejection vocabulary of its own`,
    );
  }

  const machine = await sourceOf("machine.ts");
  assert.doesNotMatch(
    machine,
    /from "\.\/guards\.ts"/,
    "machine.ts must not take its vocabulary from guards.ts",
  );
});
