import assert from "node:assert/strict";
import { test } from "node:test";

import type { DomainRejectionCode } from "../src/codes.ts";
import { parseDecisionDocument } from "../src/decider.ts";
import type { Result } from "../src/schema.ts";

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

// --- T32: each member of the decision union is a document ---

test("a verdict document with verified is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "verdict",
      verdict: "verified",
      summary: "every item of the objective holds.",
    }),
    {},
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "verdict",
    verdict: "verified",
    summary: "every item of the objective holds.",
  });
});

test("a verdict document with partial is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "verdict",
      verdict: "partial",
      summary: "one item of the objective holds and one does not.",
    }),
    {},
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "verdict",
    verdict: "partial",
    summary: "one item of the objective holds and one does not.",
  });
});

// --- T33: the boundaries of the verdict and the band ---

test("a failed verdict is not a verdict this seat can give", () => {
  expectRejected(
    parseDecisionDocument(
      JSON.stringify({
        decision: "verdict",
        verdict: "failed",
        summary: "the objective check did not pass.",
      }),
      {},
    ),
    "SCHEMA_UNSUPPORTED",
    "failed verdict",
  );
});

// --- T32: the selection, cycles and escalate members ---

test("a selection document naming offered ids is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "selection",
      selected: ["RF-1", "RF-3"],
      summary: "both candidates meet the published criterion.",
    }),
    { offeredIds: ["RF-1", "RF-2", "RF-3"] },
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "selection",
    selected: ["RF-1", "RF-3"],
    summary: "both candidates meet the published criterion.",
  });
});

// --- T34: a selection is drawn only from the offered set ---

test("a selected id that was not offered is refused", () => {
  expectRejected(
    parseDecisionDocument(
      JSON.stringify({
        decision: "selection",
        selected: ["RF-9"],
        summary: "the ninth candidate meets the published criterion.",
      }),
      { offeredIds: ["RF-1", "RF-2"] },
    ),
    "SCHEMA_UNSUPPORTED",
    "unoffered id",
  );
});

// --- T32 / T33: the cycle count lives inside the offered band ---

test("a cycle count inside the offered band is a decision", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "cycles",
      count: 3,
      summary: "the evidence describes three repetitions of the step.",
    }),
    { band: { floor: 1, ceiling: 5 } },
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "cycles",
    count: 3,
    summary: "the evidence describes three repetitions of the step.",
  });
});

test("a cycle count outside the offered band is refused", () => {
  expectRejected(
    parseDecisionDocument(
      JSON.stringify({
        decision: "cycles",
        count: 5,
        summary: "the evidence describes five repetitions of the step.",
      }),
      { band: { floor: 1, ceiling: 3 } },
    ),
    "SCHEMA_UNSUPPORTED",
    "count above the band",
  );
});

// --- T32: an escalation is an answer, with its reason and no summary ---

test("an escalation carries its reason and no summary", () => {
  const result = parseDecisionDocument(
    JSON.stringify({
      decision: "escalate",
      reason: "the dispatch does not name the criterion the evidence was measured against.",
    }),
    {},
  );

  assert.equal(result.ok, true, `expected a decision, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    decision: "escalate",
    reason: "the dispatch does not name the criterion the evidence was measured against.",
  });
});
