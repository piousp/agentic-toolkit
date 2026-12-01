import assert from "node:assert/strict";
import { mkdir, mkdtemp, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import {
  createModels,
  fauxAssistantMessage,
  fauxProvider,
  fauxText,
  fauxToolCall,
} from "@earendil-works/pi-ai";
import type { FauxContentBlock, Message, Models } from "@earendil-works/pi-ai";
import { Harness } from "@earendil-works/pi-durable";
import type { AgentChange, ToolRegistration } from "@earendil-works/pi-durable";

import { JUDGE_OUTPUT_MAX_BYTES } from "../src/bytes.ts";
import type { DomainRejectionCode } from "../src/codes.ts";
import type { AttemptSetup, HarnessOpener } from "../src/harness.ts";
import {
  QA_SEAT,
  REVIEWER_SEAT,
  REVIEW_INSTRUCTIONS,
  REVIEW_TOOL,
  createReviewSeat,
  parseReviewOutput,
  reviewPrompt,
  severityRule,
} from "../src/review.ts";
import type {
  ReviewDiff,
  ReviewFinding,
  ReviewInput,
  ReviewOutput,
  ReviewSeat,
  SeatedReview,
} from "../src/review.ts";
import { SEAT_TOOL_NAMES } from "../src/seats.ts";
import type { Result, Ticket } from "../src/schema.ts";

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

// --- The review seat, observed without a provider and without the network ---
//
// Two seams are injected and nothing else is replaced: the model client, which
// answers from a script and records every request it was handed, and the opener
// that builds one conversation's Harness, which a recording function wraps so the
// change the seat opened can be read back. The store is a real SQLite file in a
// throwaway directory, so what the seat recorded stays readable beside what the
// model was told.

/** The ticket one review pass is consulted about. */
const TICKET: Ticket = {
  id: "T-013",
  title: "Declare the review seat",
  objective: "Offer the seat an answer it reports a review through.",
  testIntent: "A review document of one seat parses and is recorded.",
  allowedPaths: ["atelier/src/review.ts"],
  contextPaths: ["atelier/src/planner.ts"],
  check: { argv: ["npm", "test"], cwd: ".", timeoutMs: 60_000 },
};

/** The patch the seat reviews: the evidence, and the only account of the change. */
const PATCH = [
  "diff --git a/atelier/src/review.ts b/atelier/src/review.ts",
  "--- a/atelier/src/review.ts",
  "+++ b/atelier/src/review.ts",
  "@@ -1,3 +1,4 @@",
  " export const REVIEW_TOOL: SeatAnswerToolName = \"report_review\";",
  "+export const REVIEW_INSTRUCTIONS = \"You are reviewing one change\";",
].join("\n");

/** The diff one review pass is consulted about: the patch, and the paths it touched. */
const DIFF: ReviewDiff = {
  patch: PATCH,
  files: ["atelier/src/review.ts", "atelier/test/review.test.ts"],
};

/** What one review pass is handed. */
const REVIEW_INPUT: ReviewInput = { ticket: TICKET, diff: DIFF };

/** The document a reviewer reports about this diff. */
const REVIEWER_DOCUMENT = {
  schemaVersion: 1,
  seat: "reviewer",
  summary: "The seat is declared beside the rule that reads it.",
  findings: [
    {
      severity: "MEDIUM",
      path: "atelier/src/review.ts",
      line: 12,
      message: "The instructions name the patch of one call instead of the standing job.",
    },
  ],
};

/** The same review as the qa seat reports it, with its own finding. */
const QA_DOCUMENT = {
  schemaVersion: 1,
  seat: "qa",
  summary: "The boundary of an empty diff is untested.",
  findings: [
    {
      severity: "HIGH",
      path: "atelier/test/review.test.ts",
      line: 41,
      message: "The empty diff and the missing path are read as one case.",
    },
  ],
};

/** How often one conversation may be cut off: named here, never inherited from a default. */
const REVIEW_RESTART_LIMIT = 3;

interface RecordingModel {
  readonly models: Models;
  /** The pair the provider registered, which the seat's environment must name. */
  readonly provider: string;
  readonly modelId: string;
  /** Every request the Harness sent, in order, as the client received it. */
  readonly requests: (readonly Message[])[];
  answer(content: readonly FauxContentBlock[], options?: Parameters<typeof fauxAssistantMessage>[1]): void;
}

function recordingModel(): RecordingModel {
  const faux = fauxProvider();
  const models = createModels();
  models.setProvider(faux.provider);
  const provider = faux.provider.id;
  const modelId = faux.getModel().id;
  const requests: Message[][] = [];
  return {
    models,
    provider,
    modelId,
    requests,
    answer(content, options) {
      faux.appendResponses([
        (context) => {
          requests.push([...context.messages]);
          return fauxAssistantMessage([...content], options);
        },
      ]);
    },
  };
}

/** The environment that names one seat's pair, and nothing else. */
function seatEnvironment(
  model: RecordingModel,
  prefix: string,
): Readonly<Record<string, string>> {
  return {
    [`${prefix}_PROVIDER`]: model.provider,
    [`${prefix}_MODEL`]: model.modelId,
  };
}

/** The tools one request declared to the model, in the order it declared them. */
function declaredTools(messages: readonly Message[]): string[] {
  return messages
    .flatMap((message) => (message.role === "system" ? (message.toolsAdded ?? []) : []))
    .map((tool) => tool.name);
}

/** What the model was told one of its tool calls did, as the conversation recorded it. */
interface ToolResult {
  readonly name: string;
  readonly text: string;
  readonly isError: boolean;
}

/** The tool results one request carried, in the order the conversation ran them. */
function toolResults(messages: readonly Message[]): ToolResult[] {
  return messages
    .filter((message) => message.role === "toolResult")
    .map((message) => ({
      name: message.toolName,
      text: message.content
        .map((block) => (block.type === "text" ? block.text : ""))
        .join("\n"),
      isError: message.isError,
    }));
}

/** The tools the change names, when it names a list of them. */
function toolNames(change: AgentChange | undefined): string[] {
  const tools = change?.tools;
  return Array.isArray(tools) ? (tools as readonly ToolRegistration[]).map((tool) => tool.name) : [];
}

/** The text one request carried, flattened, so what the seat was told is visible. */
function textOf(messages: readonly Message[]): string {
  const texts: string[] = [];
  for (const message of messages) {
    if (typeof message.content === "string") {
      texts.push(message.content);
      continue;
    }
    for (const block of message.content) {
      if (block.type === "text") texts.push(block.text);
    }
  }
  return texts.join("\n");
}

interface Workspace {
  readonly root: string;
  readonly store: string;
}

async function workspace(context: TestContext): Promise<Workspace> {
  const created = await mkdtemp(join(tmpdir(), "atelier-review-"));
  context.after(async () => {
    await rm(created, { recursive: true, force: true });
  });
  const root = join(created, "workspace");
  await mkdir(join(root, "atelier/src"), { recursive: true });
  await mkdir(join(root, "atelier/test"), { recursive: true });
  return { root: await realpath(root), store: join(created, "store.sqlite") };
}

interface Observed {
  readonly setups: AttemptSetup[];
  readonly opened: Harness[];
}

const observing = (): Observed => ({ setups: [], opened: [] });

const recordingOpener =
  (observed: Observed): HarnessOpener =>
  async (setup, context) => {
    const harness = await Harness.open(setup.storage, setup.options, context);
    observed.setups.push(setup);
    observed.opened.push(harness);
    return harness;
  };

/** The seat one review pass is consulted through, or a failed case. */
function reviewSeatFor(
  fixture: Workspace,
  model: RecordingModel,
  seat: ReviewSeat,
  open: HarnessOpener | undefined = undefined,
): Result<SeatedReview> {
  return createReviewSeat({
    seat,
    environment: seatEnvironment(model, seat === "qa" ? QA_SEAT : REVIEWER_SEAT),
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: REVIEW_RESTART_LIMIT,
    ...(open === undefined ? {} : { open }),
  });
}

/** The seat one review pass is consulted through, or a failed case. */
function seatedReview(
  fixture: Workspace,
  model: RecordingModel,
  seat: ReviewSeat = "reviewer",
  open: HarnessOpener | undefined = undefined,
): SeatedReview {
  const built = reviewSeatFor(fixture, model, seat, open);
  assert.equal(
    built.ok,
    true,
    `a review seat configured with a pair the client holds yields a seat: ${JSON.stringify(built)}`,
  );
  if (!built.ok) throw new Error("the seat is built for a configured review seat");
  return built.value;
}

// --- T13a-1: the surface a review seat is offered, and the instructions it runs with ---

test("a review seat is offered the six seat tools and report_review after them in that order, and it runs with the review instructions", async (context) => {
  assert.equal(REVIEWER_SEAT, "ATELIER_REVIEWER", "the reviewer's pair is named after this prefix");
  assert.equal(QA_SEAT, "ATELIER_QA", "the qa's pair is named after this prefix");
  assert.equal(REVIEW_TOOL, "report_review", "a review seat answers through this one tool");

  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const seat = seatedReview(fixture, model, "reviewer", recordingOpener(observed));

  model.answer([fauxText("I would rather describe the change than report it")]);
  await seat.review(REVIEW_INPUT);

  const configured = observed.setups[0]?.agent;
  assert.equal(observed.opened.length, 1, "one conversation is opened for the one review pass");
  assert.deepEqual(
    toolNames(configured),
    [...SEAT_TOOL_NAMES, REVIEW_TOOL],
    "the seat is offered the six seat tools and report_review, the answer tool after the six",
  );
  assert.deepEqual(
    declaredTools(model.requests[0] ?? []),
    [...SEAT_TOOL_NAMES, REVIEW_TOOL],
    "the model is offered the same seven in the same order, so the answer tool is the last one it sees",
  );
  assert.equal(
    configured?.instructions,
    REVIEW_INSTRUCTIONS,
    "the change runs with the review seat's own instructions",
  );
  assert.equal(
    REVIEW_INSTRUCTIONS.includes(PATCH),
    false,
    "the instructions are the seat's standing job and not the diff of one call",
  );
  assert.equal(
    REVIEW_INSTRUCTIONS.includes(TICKET.id),
    false,
    "the instructions name no ticket, so nothing of one call is frozen into them",
  );
  assert.equal(
    configured?.cwd,
    fixture.root,
    "the seat runs in the workspace it was configured with",
  );
});

// --- T13a-2: what one review seat is asked ---

test("the prompt carries the ticket verbatim as JSON, the paths the diff touched and the patch in one fenced block, beside the workspace root", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatedReview(fixture, model, "reviewer", recordingOpener(observing()));

  model.answer([fauxText("I would rather describe the change than report it")]);
  await seat.review(REVIEW_INPUT);

  const request = textOf(model.requests[0] ?? []);
  assert.ok(
    request.includes(JSON.stringify(TICKET, null, 2)),
    "the ticket reaches the seat verbatim as JSON, and nothing rewrites it on the way",
  );
  for (const entry of DIFF.files) {
    assert.ok(request.includes(entry), `the prompt names the diff path ${entry}`);
  }
  assert.ok(
    request.includes(`\`\`\`diff\n${PATCH}\n\`\`\``),
    "the patch itself reaches the seat in one fenced block, so the evidence is the diff and not a summary of it",
  );
  assert.ok(
    request.includes(fixture.root),
    "the prompt names the workspace root the seat reads inside",
  );
  assert.ok(
    request.includes(REVIEW_TOOL),
    "the prompt names the one tool the seat answers through",
  );

  assert.ok(
    request.includes("## Seat\n\nreviewer"),
    "the prompt names the seat the review answers for",
  );

  const rendered = reviewPrompt(REVIEW_INPUT, fixture.root, "reviewer");
  assert.ok(rendered.includes(PATCH), "the prompt renders the patch where the seat is asked");
  assert.equal(
    rendered.includes("Review the change."),
    false,
    "the seat is asked the prompt, not a stand-in sentence",
  );
});

// --- T13a-3: the document the answer tool records is the review ---

test("a conversation that reports a valid document returns the typed review, and each seat's document names the seat that answered", async (context) => {
  const passes = [
    { seat: "reviewer" as const, document: REVIEWER_DOCUMENT },
    { seat: "qa" as const, document: QA_DOCUMENT },
  ];

  for (const pass of passes) {
    const fixture = await workspace(context);
    const model = recordingModel();
    const seat = seatedReview(fixture, model, pass.seat, recordingOpener(observing()));

    model.answer([fauxToolCall(REVIEW_TOOL, pass.document)], { stopReason: "toolUse" });
    model.answer([fauxText("the review is reported")]);
    const reviewed = await seat.review(REVIEW_INPUT);

    if (!reviewed.ok) {
      assert.fail(`${pass.seat}: expected the review the tool validated, got ${JSON.stringify(reviewed)}`);
    }
    assert.deepEqual(
      reviewed.value,
      {
        schemaVersion: 1,
        seat: pass.seat,
        summary: pass.document.summary,
        findings: pass.document.findings,
      },
      `${pass.seat}: the seat hands back the parsed document, field for field`,
    );
    assert.equal(
      reviewed.value.seat,
      pass.seat,
      `${pass.seat}: the document names the seat that answered, and the other seat's document names the other`,
    );

    const recorded = toolResults(model.requests[1] ?? []);
    assert.equal(recorded.length, 1, `${pass.seat}: the answer tool answered the model once`);
    assert.equal(recorded[0]?.name, REVIEW_TOOL, `${pass.seat}: report_review is the tool that answered`);
    assert.equal(
      recorded[0]?.isError,
      false,
      `${pass.seat}: a document the parser accepts is no error result`,
    );
    assert.ok(
      (recorded[0]?.text ?? "").includes(pass.document.summary),
      `${pass.seat}: the model is told which review was recorded, by its summary`,
    );
  }
});

// --- T13a-6: each seat resolves its own pair ---

test("each review seat resolves the pair its own variables name, so a seat with no pair of its own is refused before any conversation exists", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const observed = observing();
  const options = {
    models: model.models,
    workspace: fixture.root,
    store: fixture.store,
    restartLimit: REVIEW_RESTART_LIMIT,
  };

  const reviewer = createReviewSeat({
    ...options,
    seat: "reviewer",
    environment: seatEnvironment(model, REVIEWER_SEAT),
    open: recordingOpener(observed),
  });
  assert.equal(
    reviewer.ok,
    true,
    `a reviewer configured with the reviewer's pair yields a seat: ${JSON.stringify(reviewer)}`,
  );
  if (reviewer.ok) {
    assert.deepEqual(
      reviewer.value.model,
      { provider: model.provider, modelId: model.modelId },
      "the reviewer runs on the pair ATELIER_REVIEWER names",
    );
  }

  const qa = createReviewSeat({
    ...options,
    seat: "qa",
    environment: seatEnvironment(model, REVIEWER_SEAT),
    open: recordingOpener(observed),
  });
  assert.equal(
    qa.ok,
    false,
    "a qa seat is refused when only the reviewer's pair is named, so the reviewer's pair is never substituted",
  );
  if (!qa.ok) {
    assert.equal(qa.error[0]?.code, "MODEL_UNAVAILABLE", "an unconfigured seat is unavailable");
    assert.match(
      qa.error[0]?.detail ?? "",
      /ATELIER_QA has no model configured/,
      "the refusal names the seat that has no pair",
    );
    assert.match(
      qa.error[0]?.detail ?? "",
      /ATELIER_QA_PROVIDER and ATELIER_QA_MODEL are unset/,
      "the refusal names both variables the qa seat is configured by",
    );
  }

  const reviewerWithoutOwn = createReviewSeat({
    ...options,
    seat: "reviewer",
    environment: seatEnvironment(model, QA_SEAT),
    open: recordingOpener(observed),
  });
  assert.equal(
    reviewerWithoutOwn.ok,
    false,
    "the reviewer is refused when only the qa's pair is named",
  );

  assert.equal(
    observed.opened.length,
    0,
    "no conversation exists for a seat that was refused, and none for the one that was not asked to review",
  );
});

// --- T13a-4: a conversation that never reports a review ---

test("a conversation that answers without calling the tool is refused with SCHEMA_UNSUPPORTED and records no document", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatedReview(fixture, model, "reviewer", recordingOpener(observing()));

  model.answer([fauxText("The change looks fine to me: there is nothing to report.")]);
  const reviewed = await seat.review(REVIEW_INPUT);

  assert.equal(reviewed.ok, false, "a prose answer records no review, so nothing is handed back");
  if (reviewed.ok) return;
  assert.equal(
    reviewed.error.length,
    1,
    "one refusal is reported, and it is the one the pass ended with",
  );
  assert.equal(
    reviewed.error[0]?.code,
    "SCHEMA_UNSUPPORTED",
    "the closed schema code is the seat's own refusal, and no code is invented for a missing document",
  );
  assert.match(
    reviewed.error[0]?.detail ?? "",
    /without a review document/,
    "the detail says the seat answered without a review document",
  );
  assert.equal(model.requests.length, 1, "the conversation settled on the prose answer");
  assert.deepEqual(
    toolResults(model.requests[0] ?? []),
    [],
    "no tool ran, so no document was recorded and none is invented from the prose",
  );
});

// --- T13a-5: a document the parser refuses ---

/** The same review with one finding on a path the diff never touched. */
const OUTSIDE_THE_DIFF = {
  ...REVIEWER_DOCUMENT,
  findings: [
    {
      severity: "LOW",
      path: "atelier/src/elsewhere.ts",
      line: 3,
      message: "This file is not part of the change and no line of it is reviewed.",
    },
  ],
};

test("a finding that names a path the diff did not touch is handed back to the model as an error result, and the review records nothing", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatedReview(fixture, model, "reviewer", recordingOpener(observing()));

  model.answer([fauxToolCall(REVIEW_TOOL, OUTSIDE_THE_DIFF)], { stopReason: "toolUse" });
  model.answer([fauxText("I could not report the review")]);
  const reviewed = await seat.review(REVIEW_INPUT);

  const handedBack = toolResults(model.requests[1] ?? []);
  assert.equal(handedBack.length, 1, "the tool answered the one call it was handed");
  assert.equal(handedBack[0]?.name, REVIEW_TOOL, "report_review is the tool that answered");
  assert.equal(
    handedBack[0]?.isError,
    true,
    "the refusal reaches the model as an error result, so the conversation goes on",
  );
  assert.ok(
    (handedBack[0]?.text ?? "").includes("SCHEMA_UNSUPPORTED"),
    "the error result names the parser's own code, not a code the tool chose",
  );
  assert.ok(
    (handedBack[0]?.text ?? "").includes("atelier/src/elsewhere.ts"),
    "the error result names the path that is not part of the diff, so the model reads the defect and can correct it",
  );

  assert.equal(
    reviewed.ok,
    false,
    "a refused document records nothing, so no review is handed back",
  );
  if (reviewed.ok) return;
  assert.equal(
    reviewed.error[0]?.code,
    "SCHEMA_UNSUPPORTED",
    "the pass stays where it was: it is the tool that refused the document, not the caller",
  );
  assert.match(
    reviewed.error[0]?.detail ?? "",
    /without a review document/,
    "the refusal the pass ends with is the missing document, never the defect the tool already reported",
  );
});

// --- The two corrections: the scope a seat reads, and the seat it reports ---

/** The line the context path holds, which no diff touched and the seat may still read. */
const CONTEXT_MARKER = 'export const PLANNER_MARKER = "the planner reads the goal";';

test("a review seat reads the ticket's scope, so it opens a context path the diff never touched", async (context) => {
  const fixture = await workspace(context);
  await writeFile(join(fixture.root, "atelier/src/planner.ts"), `${CONTEXT_MARKER}\n`, "utf8");
  const model = recordingModel();
  const seat = seatedReview(fixture, model, "reviewer", recordingOpener(observing()));

  model.answer(
    [fauxToolCall("grep", { path: "atelier/src/planner.ts", pattern: "PLANNER_MARKER" })],
    { stopReason: "toolUse" },
  );
  model.answer([fauxToolCall(REVIEW_TOOL, REVIEWER_DOCUMENT)], { stopReason: "toolUse" });
  model.answer([fauxText("the review is reported")]);
  const reviewed = await seat.review(REVIEW_INPUT);

  const searched = toolResults(model.requests[1] ?? []);
  assert.equal(searched.length, 1, "the search answered the one call it was handed");
  assert.equal(searched[0]?.name, "grep");
  assert.equal(
    searched[0]?.isError,
    false,
    "the ticket's context path is inside the scope the review pass reads, though the diff never touched it",
  );
  assert.ok(
    (searched[0]?.text ?? "").includes("PLANNER_MARKER"),
    "the search reports a line of the context file, so the seat read it",
  );
  assert.equal(reviewed.ok, true, "the pass goes on and reports its review");
});

test("a qa seat that reports the reviewer's review is refused, records nothing, and the prompt names the seat it answers for", async (context) => {
  const fixture = await workspace(context);
  const model = recordingModel();
  const seat = seatedReview(fixture, model, "qa", recordingOpener(observing()));

  model.answer([fauxToolCall(REVIEW_TOOL, REVIEWER_DOCUMENT)], { stopReason: "toolUse" });
  model.answer([fauxText("I could not report the review")]);
  const reviewed = await seat.review(REVIEW_INPUT);

  const handedBack = toolResults(model.requests[1] ?? []);
  assert.equal(handedBack.length, 1, "the tool answered the one call it was handed");
  assert.equal(handedBack[0]?.name, REVIEW_TOOL, "report_review is the tool that answered");
  assert.equal(
    handedBack[0]?.isError,
    true,
    "a document of the other seat is handed back as an error result, so the conversation goes on",
  );
  assert.ok(
    (handedBack[0]?.text ?? "").includes("SCHEMA_UNSUPPORTED"),
    "the refusal names the code the seat's own document earns",
  );
  assert.ok(
    (handedBack[0]?.text ?? "").includes("reviewer") && (handedBack[0]?.text ?? "").includes("qa"),
    "the refusal names both the seat the document answers for and the seat that opened it",
  );

  assert.equal(reviewed.ok, false, "a document of another seat records nothing");
  if (reviewed.ok) return;
  assert.equal(reviewed.error[0]?.code, "SCHEMA_UNSUPPORTED");
  assert.match(
    reviewed.error[0]?.detail ?? "",
    /without a review document/,
    "the pass ends with no review, and no document is invented from the prose",
  );

  const asked = textOf(model.requests[0] ?? []);
  assert.ok(asked.includes("## Seat\n\nqa"), "the prompt names the seat the review answers for");
  assert.ok(
    asked.includes("report the seat you answer for: qa"),
    "the seat the answer must name is the seat the prompt declares",
  );
});
