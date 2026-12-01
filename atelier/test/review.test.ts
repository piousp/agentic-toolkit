import assert from "node:assert/strict";
import { test } from "node:test";

import { JUDGE_OUTPUT_MAX_BYTES } from "../src/bytes.ts";
import type { DomainRejectionCode } from "../src/codes.ts";
import { parseReviewOutput, severityRule } from "../src/review.ts";
import type { ReviewFinding, ReviewOutput, ReviewSeat } from "../src/review.ts";
import type { Result } from "../src/schema.ts";

const diffFiles = ["src/review.ts", "test/review.test.ts"];

const reviewerFinding = {
  severity: "BLOCK",
  path: "src/review.ts",
  line: 12,
  message: "The seat vocabulary is opened to a third value.",
};

const styleFinding = {
  severity: "HIGH",
  path: "test/review.test.ts",
  line: 40,
  message: "The new test asserts the implementation instead of the behavior.",
};

const qaFindings = [
  {
    severity: "MEDIUM",
    path: "test/review.test.ts",
    line: 51,
    message: "The boundary between an empty diff and a missing path is untested.",
  },
  {
    severity: "LOW",
    path: "src/review.ts",
    line: 3,
    message: "The helper repeats a reader that already exists.",
  },
];

const reviewJson = (overrides: Record<string, unknown> = {}): string =>
  JSON.stringify({
    schemaVersion: 1,
    seat: "reviewer",
    summary: "One blocking finding.",
    findings: [reviewerFinding],
    ...overrides,
  });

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

/** A document no seat may return is rejected with the defect named in the detail. */
function expectRejectedNaming(raw: string, token: string, label: string): void {
  const result = parseReviewOutput(raw, diffFiles);
  expectRejected(result, "SCHEMA_UNSUPPORTED", label);
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.detail.includes(token)),
    `${label}: the rejection must name ${token}, got ${JSON.stringify(result.error)}`,
  );
}

// --- T29: a valid document from each seat parses, findings verbatim ---

test("a review output from either seat parses with findings inside the diff and severities of the closed vocabulary", () => {
  const reviewer = parseReviewOutput(
    reviewJson({ findings: [reviewerFinding, styleFinding] }),
    diffFiles,
  );
  assert.equal(reviewer.ok, true, `expected the reviewer output to parse, got ${JSON.stringify(reviewer)}`);
  if (!reviewer.ok) return;
  assert.deepEqual(reviewer.value, {
    schemaVersion: 1,
    seat: "reviewer",
    summary: "One blocking finding.",
    findings: [reviewerFinding, styleFinding],
  });

  const qa = parseReviewOutput(reviewJson({ seat: "qa", findings: qaFindings }), diffFiles);
  assert.equal(qa.ok, true, `expected the qa output to parse, got ${JSON.stringify(qa)}`);
  if (!qa.ok) return;
  assert.deepEqual(qa.value, {
    schemaVersion: 1,
    seat: "qa",
    summary: "One blocking finding.",
    findings: qaFindings,
  });
});

// --- T30: a finding outside the diff, a severity outside the vocabulary and
// --- the other closed defects are rejected, the defect named in the detail ---

test("a finding outside the diff, a severity outside the vocabulary and the other closed defects are rejected", () => {
  expectRejectedNaming(
    reviewJson({ findings: [{ ...reviewerFinding, severity: "CRITICAL" }] }),
    "CRITICAL",
    "the severity CRITICAL",
  );
  for (const severity of ["critical", "blocker", ""]) {
    expectRejectedNaming(
      reviewJson({ findings: [{ ...reviewerFinding, severity }] }),
      "severity",
      `the severity ${JSON.stringify(severity)}`,
    );
  }

  expectRejectedNaming(
    reviewJson({ findings: [{ ...reviewerFinding, path: "src/elsewhere.ts" }] }),
    "src/elsewhere.ts",
    "a path the diff did not touch",
  );

  for (const seat of ["author", "Reviewer", ""]) {
    expectRejectedNaming(reviewJson({ seat }), "seat", `the seat ${JSON.stringify(seat)}`);
  }

  for (const line of [0, -3, 1.5, "12"]) {
    expectRejectedNaming(
      reviewJson({ findings: [{ ...reviewerFinding, line }] }),
      "line",
      `the line ${JSON.stringify(line)}`,
    );
  }

  for (const summary of ["", 7]) {
    expectRejectedNaming(reviewJson({ summary }), "summary", `the summary ${JSON.stringify(summary)}`);
  }
  expectRejectedNaming(
    reviewJson({ findings: [{ ...reviewerFinding, message: "" }] }),
    "message",
    "an empty finding message",
  );

  expectRejectedNaming(reviewJson({ trailing: true }), "trailing", "an unknown field");
  expectRejectedNaming(
    reviewJson({ findings: [{ ...reviewerFinding, note: "extra" }] }),
    "note",
    "an unknown field in a finding",
  );

  expectRejectedNaming(reviewJson({ schemaVersion: 2 }), "schemaVersion", "schemaVersion 2");
  expectRejectedNaming("not a document", "JSON", "text that is not JSON");
  expectRejectedNaming("[]", "JSON object", "an array instead of a document");

  const oversize = reviewJson() + " ".repeat(JUDGE_OUTPUT_MAX_BYTES + 1);
  assert.ok(
    Buffer.byteLength(oversize, "utf8") > JUDGE_OUTPUT_MAX_BYTES,
    "the document must exceed the review limit",
  );
  expectRejected(parseReviewOutput(oversize, diffFiles), "EVIDENCE_TOO_LARGE", "oversize review output");
});

// --- T31: BLOCK or HIGH from either seat opens a fix attempt, MEDIUM and LOW do not ---

const reviewOutput = (seat: ReviewSeat, findings: ReviewFinding[]): ReviewOutput => ({
  schemaVersion: 1,
  seat,
  summary: "One review of the change.",
  findings,
});

const mediumFinding: ReviewFinding = {
  severity: "MEDIUM",
  path: "test/review.test.ts",
  line: 12,
  message: "The boundary is exercised once instead of from both sides.",
};

const lowFinding: ReviewFinding = {
  severity: "LOW",
  path: "src/review.ts",
  line: 3,
  message: "The helper repeats a reader that already exists.",
};

test("a BLOCK or HIGH finding from either seat opens a fix attempt and travels as its seam, MEDIUM and LOW do not", () => {
  const high: ReviewFinding = {
    severity: "HIGH",
    path: "src/review.ts",
    line: 40,
    message: "The parser accepts a finding outside the diff.",
  };
  assert.deepEqual(severityRule([reviewOutput("reviewer", [high])]), {
    opensFixAttempt: true,
    seams: [{ seat: "reviewer", finding: high }],
  });

  assert.deepEqual(
    severityRule([reviewOutput("reviewer", [mediumFinding]), reviewOutput("qa", [lowFinding])]),
    { opensFixAttempt: false },
  );
  assert.deepEqual(severityRule([]), { opensFixAttempt: false });

  const qaHigh: ReviewFinding = {
    severity: "HIGH",
    path: "test/review.test.ts",
    line: 51,
    message: "The suite fails on the second cycle and the report claims green.",
  };
  assert.deepEqual(
    severityRule([reviewOutput("reviewer", [mediumFinding]), reviewOutput("qa", [qaHigh])]),
    { opensFixAttempt: true, seams: [{ seat: "qa", finding: qaHigh }] },
  );

  const block: ReviewFinding = {
    severity: "BLOCK",
    path: "src/review.ts",
    line: 12,
    message: "The seat vocabulary is opened to a third value.",
  };
  assert.deepEqual(
    severityRule([
      reviewOutput("reviewer", [mediumFinding, block]),
      reviewOutput("qa", [lowFinding, qaHigh]),
    ]),
    {
      opensFixAttempt: true,
      seams: [
        { seat: "reviewer", finding: block },
        { seat: "qa", finding: qaHigh },
      ],
    },
  );
});
