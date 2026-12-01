import assert from "node:assert/strict";
import { test } from "node:test";

import type { DomainRejectionCode } from "../src/codes.ts";
import { parseGoalDoc } from "../src/goal.ts";
import type { Result } from "../src/schema.ts";

const KIB = 1024;
const GOAL_LIMIT = 128 * KIB;

const projection = {
  schemaVersion: 1,
  areaScope: ["src/server"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 600_000 },
};

const projectionBlock = (value: unknown): string =>
  ["```json projection", JSON.stringify(value), "```"].join("\n");

const goalDoc = (...blocks: string[]): string =>
  [
    "# Goal",
    "",
    "Ship the server area behind one check.",
    "",
    "```ts",
    "export const server = true;",
    "```",
    "",
    ...blocks,
    "",
    "## Done",
    "",
    "The declared check passes.",
    "",
  ].join("\n");

function expectRejected(
  result: Result<unknown>,
  code: DomainRejectionCode,
  label: string,
): void {
  assert.equal(result.ok, false, `${label}: expected rejection with ${code}`);
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.code === code),
    `${label}: expected code ${code}, got ${JSON.stringify(result.error)}`,
  );
}

// --- T8: the happy path projects areaScope and check out of the one block ---

test("a goal document with one json projection block yields its areaScope and check", () => {
  const result = parseGoalDoc(goalDoc(projectionBlock(projection)));

  assert.equal(result.ok, true, `expected a projection, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    areaScope: ["src/server"],
    check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 600_000 },
  });
});

// --- T9: the block count is exactly one and the document respects its limit ---

test("a goal document with zero blocks, two blocks or over 128 KiB is rejected", () => {
  expectRejected(parseGoalDoc(goalDoc()), "GOAL_INVALID", "no projection block");

  expectRejected(
    parseGoalDoc(goalDoc(projectionBlock(projection), projectionBlock(projection))),
    "GOAL_INVALID",
    "two projection blocks",
  );

  const oversize = goalDoc(projectionBlock(projection)) + "p".repeat(GOAL_LIMIT + 1);
  assert.ok(
    Buffer.byteLength(oversize, "utf8") > GOAL_LIMIT,
    "the document must exceed the goal limit",
  );
  expectRejected(parseGoalDoc(oversize), "EVIDENCE_TOO_LARGE", "oversize goal document");
});

// --- T10: an escaping areaScope path and a malformed check are rejected ---

test("an areaScope path outside the repository and a check missing a field are rejected", () => {
  const escapingPaths = ["../escape.ts", "src/../../escape.ts", "/etc/passwd"];
  for (const path of escapingPaths) {
    expectRejected(
      parseGoalDoc(goalDoc(projectionBlock({ ...projection, areaScope: [path] }))),
      "GOAL_INVALID",
      `areaScope path ${path}`,
    );
  }

  const malformedChecks: unknown[] = [
    { cwd: ".", timeoutMs: 600_000 },
    { argv: ["npm", "test"], timeoutMs: 600_000 },
    { argv: ["npm", "test"], cwd: "." },
  ];
  for (const check of malformedChecks) {
    expectRejected(
      parseGoalDoc(goalDoc(projectionBlock({ ...projection, check }))),
      "GOAL_INVALID",
      `check ${JSON.stringify(check)}`,
    );
  }
});
