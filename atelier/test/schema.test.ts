import assert from "node:assert/strict";
import { test } from "node:test";

import { PHASES, parseDerivedTicket, parseDiff } from "../src/schema.ts";
import type { DomainRejectionCode } from "../src/codes.ts";
import type { Result } from "../src/schema.ts";

const KIB = 1024;

/** The ticket fields the derivation hands back: the document without its schemaVersion. */
const ticketFields = {
  id: "T-001",
  title: "Add greeting function",
  objective: "Add a greeting function to the public API.",
  testIntent: "greeting() returns the expected string",
  allowedPaths: ["src/greeting.ts"],
  contextPaths: ["src/index.ts"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
};

const validTicket = { schemaVersion: 1, ...ticketFields };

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

// --- Behaviour 1: a valid derived ticket parses ---

test("a valid derived ticket parses into a typed DerivedTicketDoc", () => {
  const result = parseDerivedTicket(derivedJson());
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.deepEqual(
    result.value,
    { ...ticketFields, conventions },
    "the document parses into its ticket fields and the four conventions it freezes",
  );
});

test("a derived ticket without the ticket field title is rejected", () => {
  const raw = JSON.stringify({ ...validTicket, conventions, title: undefined });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

// --- Behaviour 2: allowedPaths emptiness and duplicates ---

test("an empty allowedPaths list is rejected", () => {
  const raw = derivedJson({ allowedPaths: [] });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

test("duplicate allowedPaths are rejected", () => {
  const raw = derivedJson({ allowedPaths: ["src/a.ts", "src/a.ts"] });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

// --- Behaviour 3: escaping paths ---

test("a parent-directory escape in allowedPaths is rejected", () => {
  const raw = derivedJson({ allowedPaths: ["../escape.ts"] });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

test("a computed absolute escape in allowedPaths is rejected", () => {
  const raw = derivedJson({ allowedPaths: ["src/../../escape.ts"] });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

test("an absolute allowedPath is rejected", () => {
  const raw = derivedJson({ allowedPaths: ["/etc/passwd"] });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

test("a path inside .git is rejected", () => {
  const raw = derivedJson({ allowedPaths: [".git/config"] });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

// --- Behaviour 4: unknown fields and cwd ---

test("an unknown top-level field is rejected", () => {
  const raw = derivedJson({ extra: true });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

test("an unknown field inside check is rejected", () => {
  const raw = derivedJson({
    check: { ...validTicket.check, shell: "/bin/bash" },
  });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

test("a cwd other than the repository root is rejected", () => {
  const raw = derivedJson({ check: { ...validTicket.check, cwd: "src" } });
  expectRejected(parseDerivedTicket(raw), "TICKET_INVALID");
});

// --- Behaviour 8: oversize evidence fails closed ---

test("a raw derived ticket over 64 KiB is rejected", () => {
  const raw = derivedJson({ title: "x".repeat(65 * KIB) });
  expectRejected(parseDerivedTicket(raw), "EVIDENCE_TOO_LARGE");
});

test("a raw derived ticket over 64 KiB in bytes but under in characters is rejected", () => {
  const raw = derivedJson({ title: "é".repeat(40 * KIB) });
  assert.ok(raw.length < 64 * KIB, "character count must stay under the limit");
  assert.ok(
    Buffer.byteLength(raw, "utf8") > 64 * KIB,
    "byte count must exceed the limit",
  );
  expectRejected(parseDerivedTicket(raw), "EVIDENCE_TOO_LARGE");
});

test("a raw derived ticket of exactly 64 KiB parses", () => {
  const base = JSON.stringify({ ...validTicket, conventions });
  const pad = 64 * KIB - Buffer.byteLength(base, "utf8");
  const raw = JSON.stringify({
    ...validTicket,
    conventions,
    objective: validTicket.objective + "p".repeat(pad),
  });
  assert.equal(Buffer.byteLength(raw, "utf8"), 64 * KIB);
  const result = parseDerivedTicket(raw);
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.value.check.timeoutMs, 60_000);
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

test("a derived ticket with a schemaVersion other than 1 is rejected", () => {
  const raw = derivedJson({ schemaVersion: 2 });
  expectRejected(parseDerivedTicket(raw), "SCHEMA_UNSUPPORTED");
});

test("a derived ticket without a schemaVersion is rejected", () => {
  const raw = derivedJson({ schemaVersion: undefined });
  expectRejected(parseDerivedTicket(raw), "SCHEMA_UNSUPPORTED");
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

// --- The walk's phases: the declared order every reader and runner agrees on ---

test("the refactor phase follows the verdict, so a phase's index stays the count of advances and no phase regresses", () => {
  assert.deepEqual(
    [...PHASES],
    ["ticket", "implementation", "review", "verdict", "refactor"],
    "the chain walks the refactor phase after the verdict, and the order is the count of advances",
  );
});
