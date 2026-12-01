/**
 * The seat adapter, observed without a model and without a document on disk.
 *
 * The prompt is an inline AGENT.md, and the pair is read from a record the test
 * builds and looked up in a recording double, so what a seat runs with is read
 * from the decisions themselves instead of from this machine.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import type { Api, Model } from "@earendil-works/pi-ai";

import type { ModelLibrary } from "../src/agents.ts";
import { DOMAIN_REJECTION_CODES } from "../src/codes.ts";
import { loadSeatPrompt, resolveSeatModel } from "../src/seats.ts";

// --- Behaviour 1: the instructions a seat runs with are the document's body ---

const AGENT_DOCUMENT = [
  "---",
  "name: worker",
  "description: implements one approved ticket inside one workspace",
  "tools: read, write, edit",
  "---",
  "",
  "# Worker",
  "",
  "You implement one approved ticket inside one workspace.",
  "",
].join("\n");

const AGENT_BODY = "# Worker\n\nYou implement one approved ticket inside one workspace.";

test("the instructions a seat runs with are the document's body, and its declarations never reach the model", () => {
  const loaded = loadSeatPrompt(AGENT_DOCUMENT);
  assert.equal(loaded.ok, true, "a document whose frontmatter block closes is loaded");
  if (!loaded.ok) return;
  assert.equal(loaded.value, AGENT_BODY, "the prompt is the body, verbatim");
  assert.equal(
    loaded.value.includes("description:"),
    false,
    "no declaration of the frontmatter block reaches the model as an instruction",
  );
});

// --- Behaviour 2: a frontmatter that never closes is a defect, not a prompt ---

test("a frontmatter block that never closes is refused as unterminated", () => {
  const refused = loadSeatPrompt(
    "---\nname: worker\ndescription: implements one approved ticket inside one workspace\n\n# Worker\n",
  );
  assert.equal(
    refused.ok,
    false,
    "a document whose frontmatter never closes yields no instructions",
  );
  if (refused.ok) return;
  const first = refused.error[0];
  assert.ok(first !== undefined, "the refusal is reported, not swallowed");
  assert.ok(
    DOMAIN_REJECTION_CODES.includes(first.code),
    "the refusal is a domain rejection from the closed vocabulary",
  );
  assert.match(
    first.detail,
    /unterminated frontmatter/,
    "the refusal names the defect instead of reporting a bare refusal",
  );
});

// --- Behaviour 3: the pair a seat runs on is named after the seat itself ---

/** A model client that records the pair it was asked about, and holds it only when told to. */
interface RecordingLibrary extends ModelLibrary {
  readonly asked: { provider: string; modelId: string }[];
}

function recordingLibrary(holdsPair: boolean): RecordingLibrary {
  const asked: { provider: string; modelId: string }[] = [];
  return {
    asked,
    getModel(provider: string, modelId: string): Model<Api> | undefined {
      asked.push({ provider, modelId });
      return holdsPair ? ({} as Model<Api>) : undefined;
    },
  };
}

const SEAT = "ATELIER_SEAT";

test("a seat runs on the pair its own two variables name, and never on a substituted one", () => {
  const library = recordingLibrary(true);
  const resolved = resolveSeatModel(
    {
      ATELIER_SEAT_PROVIDER: "configured-provider",
      ATELIER_SEAT_MODEL: "configured-model",
    },
    library,
    SEAT,
  );
  assert.equal(resolved.ok, true, "a seat whose pair is configured is staffed");
  if (!resolved.ok) return;
  assert.deepEqual(
    resolved.value,
    { provider: "configured-provider", modelId: "configured-model" },
    "the seat runs with the configured pair, verbatim",
  );
  assert.deepEqual(
    library.asked,
    [{ provider: "configured-provider", modelId: "configured-model" }],
    "the model client is asked about exactly the pair the seat's variables name",
  );

  const halves = [
    [{ ATELIER_SEAT_PROVIDER: "configured-provider" }, "ATELIER_SEAT_MODEL"],
    [{ ATELIER_SEAT_MODEL: "configured-model" }, "ATELIER_SEAT_PROVIDER"],
  ] as const;
  for (const [configured, unset] of halves) {
    const incomplete = resolveSeatModel(configured, recordingLibrary(true), SEAT);
    assert.equal(incomplete.ok, false, "a seat missing half its pair is not staffed");
    if (incomplete.ok) continue;
    const first = incomplete.error[0];
    assert.equal(
      first?.code,
      "MODEL_UNAVAILABLE",
      "a missing half is the model boundary the run is blocked on",
    );
    assert.ok(
      (first?.detail ?? "").includes(unset),
      `the refusal names the variable that is unset, not a default: ${unset}`,
    );
  }

  const unknown = resolveSeatModel(
    {
      ATELIER_SEAT_PROVIDER: "unknown-provider",
      ATELIER_SEAT_MODEL: "unknown-model",
    },
    recordingLibrary(false),
    SEAT,
  );
  assert.equal(unknown.ok, false, "a pair the model client does not hold is refused");
  if (unknown.ok) return;
  assert.equal(
    unknown.error[0]?.code,
    "MODEL_UNAVAILABLE",
    "an unheld pair is the same model boundary, not a different failure",
  );
});
