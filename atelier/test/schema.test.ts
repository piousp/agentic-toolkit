import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { test } from "node:test";

import { parseDerivedTicket, parseDiff, parseJudgeOutput, parseTicket } from "../src/schema.ts";
import type { DomainRejectionCode } from "../src/codes.ts";
import type { Result } from "../src/schema.ts";

const KIB = 1024;

const sha256 = (text: string): string =>
  createHash("sha256").update(text, "utf8").digest("hex");

const validTicket = {
  schemaVersion: 1,
  id: "T-001",
  title: "Add greeting function",
  objective: "Add a greeting function to the public API.",
  testIntent: "greeting() returns the expected string",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
};

const ticketJson = (overrides: Record<string, unknown> = {}): string =>
  JSON.stringify({ ...validTicket, ...overrides });

const judgeFinding = {
  area: "scope",
  path: "src/greeting.ts",
  message: "Edit reaches outside the ticket scope.",
};

const judgeJson = (overrides: Record<string, unknown> = {}): string =>
  JSON.stringify({
    schemaVersion: 1,
    verdict: "partial",
    summary: "Partial work with one finding.",
    findings: [judgeFinding],
    ...overrides,
  });

const diffFiles = ["src/greeting.ts"];

const conventions = {
  test_framework: { value: "node --test", evidence: "atelier/package.json:8" },
  test_layout_naming: {
    value: "test/<module>.test.ts",
    evidence: "atelier/test/schema.test.ts:1",
  },
  source_layout_naming: {
    value: "src/<module>.ts",
    evidence: "atelier/src/schema.ts:1",
  },
  full_suite_command: { value: "npm test", evidence: "atelier/package.json:8" },
};

const derivedJson = (overrides: Record<string, unknown> = {}): string =>
  JSON.stringify({ ...validTicket, conventions, ...overrides });

function expectRejected(result: Result<unknown>, code: DomainRejectionCode): void {
  assert.equal(result.ok, false, `expected rejection with ${code}`);
  if (result.ok) return;
  assert.ok(
    result.error.some((error) => error.code === code),
    `expected code ${code}, got ${JSON.stringify(result.error)}`,
  );
}

// --- Behaviour 1: a valid ticket parses, sha256 bound to the raw text ---

test("a valid ticket parses into a typed Ticket", () => {
  const raw = ticketJson();
  const result = parseTicket(raw, sha256(raw));
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    id: "T-001",
    title: "Add greeting function",
    objective: "Add a greeting function to the public API.",
    testIntent: "greeting() returns the expected string",
    allowedPaths: ["src/greeting.ts"],
    contextPaths: ["src/index.ts"],
    check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
  });
});

test("a requestSha256 that does not match the raw ticket text is rejected", () => {
  const raw = ticketJson();
  expectRejected(parseTicket(raw, sha256("different text")), "TICKET_INVALID");
});

// --- Behaviour 2: allowedPaths emptiness and duplicates ---

test("an empty allowedPaths list is rejected", () => {
  const raw = ticketJson({ allowedPaths: [] });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

test("duplicate allowedPaths are rejected", () => {
  const raw = ticketJson({ allowedPaths: ["src/a.ts", "src/a.ts"] });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

// --- Behaviour 3: escaping paths ---

test("a parent-directory escape in allowedPaths is rejected", () => {
  const raw = ticketJson({ allowedPaths: ["../escape.ts"] });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

test("a computed absolute escape in allowedPaths is rejected", () => {
  const raw = ticketJson({ allowedPaths: ["src/../../escape.ts"] });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

test("an absolute allowedPath is rejected", () => {
  const raw = ticketJson({ allowedPaths: ["/etc/passwd"] });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

test("a path inside .git is rejected", () => {
  const raw = ticketJson({ allowedPaths: [".git/config"] });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

// --- Behaviour 4: unknown fields and cwd ---

test("an unknown top-level field is rejected", () => {
  const raw = ticketJson({ extra: true });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

test("an unknown field inside check is rejected", () => {
  const raw = ticketJson({
    check: { ...validTicket.check, shell: "/bin/bash" },
  });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

test("a cwd other than the repository root is rejected", () => {
  const raw = ticketJson({ check: { ...validTicket.check, cwd: "src" } });
  expectRejected(parseTicket(raw, sha256(raw)), "TICKET_INVALID");
});

// --- Behaviour 5: each verdict parses with coherent findings ---

test("a verified verdict parses with no findings", () => {
  const result = parseJudgeOutput(
    judgeJson({ verdict: "verified", findings: [] }),
    diffFiles,
  );
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    verdict: "verified",
    summary: "Partial work with one finding.",
    findings: [],
  });
});

test("a partial verdict parses with findings", () => {
  const result = parseJudgeOutput(judgeJson(), diffFiles);
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.value.verdict, "partial");
  assert.deepEqual(result.value.findings, [
    {
      area: "scope",
      path: "src/greeting.ts",
      message: "Edit reaches outside the ticket scope.",
    },
  ]);
});

test("a failed verdict parses with findings", () => {
  const result = parseJudgeOutput(judgeJson({ verdict: "failed" }), diffFiles);
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.value.verdict, "failed");
  assert.equal(result.value.findings.length, 1);
});

// --- Behaviour 6: unknown verdict ---

test("an unknown verdict is rejected", () => {
  const raw = judgeJson({ verdict: "passed" });
  expectRejected(parseJudgeOutput(raw, diffFiles), "JUDGE_OUTPUT_INVALID");
});

// --- Behaviour 7: inconsistent findings ---

test("a verified verdict with a finding is rejected", () => {
  const raw = judgeJson({ verdict: "verified" });
  expectRejected(parseJudgeOutput(raw, diffFiles), "JUDGE_OUTPUT_INVALID");
});

test("a failed verdict without findings is rejected", () => {
  const raw = judgeJson({ verdict: "failed", findings: [] });
  expectRejected(parseJudgeOutput(raw, diffFiles), "JUDGE_OUTPUT_INVALID");
});

test("a finding path outside the diff is rejected", () => {
  const raw = judgeJson();
  expectRejected(parseJudgeOutput(raw, ["src/other.ts"]), "JUDGE_OUTPUT_INVALID");
});

// --- Behaviour 8: oversize evidence fails closed ---

test("a raw ticket over 64 KiB is rejected", () => {
  const raw = JSON.stringify({ ...validTicket, title: "x".repeat(65 * KIB) });
  expectRejected(parseTicket(raw, sha256(raw)), "EVIDENCE_TOO_LARGE");
});

test("a raw ticket over 64 KiB in bytes but under in characters is rejected", () => {
  const raw = JSON.stringify({
    ...validTicket,
    title: "é".repeat(40 * KIB),
  });
  assert.ok(raw.length < 64 * KIB, "character count must stay under the limit");
  assert.ok(
    Buffer.byteLength(raw, "utf8") > 64 * KIB,
    "byte count must exceed the limit",
  );
  expectRejected(parseTicket(raw, sha256(raw)), "EVIDENCE_TOO_LARGE");
});

test("a raw ticket of exactly 64 KiB parses", () => {
  const base = JSON.stringify(validTicket);
  const pad = 64 * KIB - Buffer.byteLength(base, "utf8");
  const raw = JSON.stringify({
    ...validTicket,
    objective: validTicket.objective + "p".repeat(pad),
  });
  assert.equal(Buffer.byteLength(raw, "utf8"), 64 * KIB);
  const result = parseTicket(raw, sha256(raw));
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.value.check.timeoutMs, 60_000);
});

test("a judge output over 64 KiB is rejected", () => {
  const raw = judgeJson({ summary: "y".repeat(65 * KIB) });
  expectRejected(parseJudgeOutput(raw, diffFiles), "EVIDENCE_TOO_LARGE");
});

test("a diff over 256 KiB is rejected", () => {
  const diff = "+ line\n".repeat(40 * KIB);
  expectRejected(parseDiff(diff), "EVIDENCE_TOO_LARGE");
});

test("a diff of exactly 256 KiB parses", () => {
  const diff = "a".repeat(256 * KIB);
  const result = parseDiff(diff);
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.value, diff);
});

// --- Behaviour 9: schemaVersion fails closed ---

test("a ticket with a schemaVersion other than 1 is rejected", () => {
  const raw = ticketJson({ schemaVersion: 2 });
  expectRejected(parseTicket(raw, sha256(raw)), "SCHEMA_UNSUPPORTED");
});

test("a ticket without a schemaVersion is rejected", () => {
  const raw = ticketJson({ schemaVersion: undefined });
  expectRejected(parseTicket(raw, sha256(raw)), "SCHEMA_UNSUPPORTED");
});

test("a judge output with a schemaVersion other than 1 is rejected", () => {
  const raw = judgeJson({ schemaVersion: 0 });
  expectRejected(parseJudgeOutput(raw, diffFiles), "SCHEMA_UNSUPPORTED");
});

// --- Behaviour 10: the derived ticket carries the four run conventions ---

test("a derived ticket freezes the four run conventions beside the ticket fields", () => {
  const result = parseDerivedTicket(derivedJson());
  assert.equal(result.ok, true, `expected a derived ticket, got ${JSON.stringify(result)}`);
  if (!result.ok) return;
  assert.deepEqual(result.value, {
    id: "T-001",
    title: "Add greeting function",
    objective: "Add a greeting function to the public API.",
    testIntent: "greeting() returns the expected string",
    allowedPaths: ["src/greeting.ts"],
    contextPaths: ["src/index.ts"],
    check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
    conventions: {
      test_framework: { value: "node --test", evidence: "atelier/package.json:8" },
      test_layout_naming: {
        value: "test/<module>.test.ts",
        evidence: "atelier/test/schema.test.ts:1",
      },
      source_layout_naming: {
        value: "src/<module>.ts",
        evidence: "atelier/src/schema.ts:1",
      },
      full_suite_command: { value: "npm test", evidence: "atelier/package.json:8" },
    },
  });

  const absent = parseDerivedTicket(
    derivedJson({
      conventions: {
        ...conventions,
        full_suite_command: { value: "none", evidence: "atelier/package.json:8" },
      },
    }),
  );
  assert.equal(
    absent.ok,
    true,
    `expected the value none to parse, got ${JSON.stringify(absent)}`,
  );
  if (!absent.ok) return;
  assert.deepEqual(absent.value.conventions.full_suite_command, {
    value: "none",
    evidence: "atelier/package.json:8",
  });
});

// --- Behaviour 11: the derived ticket keeps the closed convention schema ---

test("a derived ticket without a fact, with evidence that is not path:line or with a field outside the closed schema is rejected", () => {
  const missingFact = { ...conventions, full_suite_command: undefined };
  expectRejected(parseDerivedTicket(derivedJson({ conventions: missingFact })), "TICKET_INVALID");

  const notPathLine = [
    "atelier/package.json",
    "atelier/package.json:0",
    "atelier/package.json:x",
    "atelier/package.json:01",
    ":12",
  ];
  for (const evidence of notPathLine) {
    expectRejected(
      parseDerivedTicket(
        derivedJson({
          conventions: {
            ...conventions,
            test_framework: { value: "node --test", evidence },
          },
        }),
      ),
      "TICKET_INVALID",
    );
  }

  expectRejected(parseDerivedTicket(derivedJson({ extra: true })), "TICKET_INVALID");

  const fifthFact = {
    ...conventions,
    helpers: { value: "src/helpers.ts", evidence: "atelier/src/helpers.ts:1" },
  };
  expectRejected(
    parseDerivedTicket(derivedJson({ conventions: fifthFact })),
    "TICKET_INVALID",
  );

  const extraField = {
    ...conventions,
    test_framework: {
      value: "node --test",
      evidence: "atelier/package.json:8",
      note: "the whole suite",
    },
  };
  expectRejected(
    parseDerivedTicket(derivedJson({ conventions: extraField })),
    "TICKET_INVALID",
  );
});
