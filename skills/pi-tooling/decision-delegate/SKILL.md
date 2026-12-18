---
name: decision-delegate
description: >
  Use when a decision a program has to act on can be handed to a decision
  model: a classifier that does not chat and answers typed questions about a
  JSON state with one probability per option. Covers when to delegate and when
  not, how to call it in pi through codemode, how to shape the state and the
  questions, and how to turn probabilities into a label with a threshold.
  [DO NOT] trigger for open-ended text, for a decision code can measure
  deterministically, for options that are not known before the call, or for
  judging the quality of prose.
summary: When and how to delegate a decision to a decision model.
---

# decision-delegate

A decision model is a transformer that runs one forward pass and returns one
probability per option. It writes nothing, it cannot leave the option list, and
it costs a fraction of a chat call. It guarantees the shape of an answer, never
its truth: the top option can still be wrong.

## When to delegate

- The decision is a closed choice over options that can be listed in advance.
- The input is content to judge that fits in a JSON state.
- The caller needs a label and a probability to act on, not an explanation.
- The judgment is fuzzy (do two artifacts cover the same work? does this
  finding hold?) and a threshold policy can carry the risk.

## When not to

- [NEVER] ask a model to confirm what code already measured. A guard that
  returned pass or fail is not a question for a model; asking it to re-approve
  a measured guard makes the model a rubber stamp and hides which check refused.
- [NEVER] delegate a decision whose options are not known before the call. The
  model cannot answer outside its list, so an open list has no answer.
- [NEVER] delegate when the answer has to justify itself. The response is a
  distribution, not an argument.
- Outside the kinds of task the model was trained on, calibration degrades.
  Raise the threshold, or hand the decision to a chat model or a person.

## Calling it in pi

Decision models are listed under the `classifier` model type and do not appear
in `/model`. A session reaches them in two ways: the `codemode` tool
(`"defaultTools": ["+codemode"]` in settings), or an extension calling
`ctx.modelRegistry.classify()`.

```js
const available = await models.getAvailableOfType("classifier");
if (available.length === 0) return { error: "no decision model configured" };
const model = available.find((m) => m.decisionSeat === true) ?? available[0];

const result = await models.classify(model, {
  state: {
    candidate: { name: "reports", description: "Writes weekly reports from git logs." },
    existing: { name: "changelogs", description: "Generates changelog entries from commits." },
  },
  questions: {
    overlap: {
      type: "choice",
      instructions:
        "Does the candidate cover the same work as the existing artifact? " +
        "Answer high when a user would pick one of them and never the other.",
      criteria: {
        none: "Different work: a user could need both.",
        partial: "Adjacent work: overlapping subject, distinct job.",
        high: "Same work: one replaces the other.",
      },
    },
  },
});
if (result.stopReason !== "stop") return { error: result.errorMessage };

const answer = result.answers.overlap;
const ranked = Object.entries(answer.probabilities).sort((a, b) => b[1] - a[1]);
const [top, second] = ranked;
const label = top[1] < 0.5 || top[1] === second[1] ? "undecided" : top[0];
```

- [ALWAYS] resolve the model at runtime with `getAvailableOfType("classifier")`.
  Provider and model ids differ per account and per provider; a hardcoded id
  breaks on the next machine.
- A provider that declares a decision seat marks its model entry with
  `decisionSeat: true`, which the catalog keeps. Prefer that entry, as above;
  the first entry of the list is an arbitrary pick once two classifiers exist.
- [ALWAYS] check `stopReason` and `errorMessage`: `classify()` does not throw on
  a provider error.
- A script runs at most four `classify()` calls at once; the rest wait, so
  `Promise.all()` over many items is fine. That usage counts toward the session
  cost.
- pi question types: `choice` (criteria maps each label to what it means),
  `bool` (criteria `true` and `false`), `score` (criteria is an ordered list,
  lowest first; the answer is the expected level index).
- The answer shape depends on the type. `choice` returns `probabilities` (one
  per label); `bool` returns a single `probability` for `true` and no
  `probabilities` map; `score` returns the expected level index. Code that
  reads `answer.probabilities` breaks on a `bool` question.
- A client that posts to a System One endpoint itself sends `noul` for a yes/no
  question: the wire protocol names the three types `noul`, `choice` and
  `score` and rejects anything else. pi translates `bool` to `noul`.

### A `bool` question

`criteria` with both `true` and `false` is required: pi rejects the request
before any call when it is missing.

```js
const model = (await models.getAvailableOfType("classifier")).find((m) => m.decisionSeat === true);
if (!model) return { label: "unavailable", error: "no decision seat" };

const result = await models.classify(model, {
  state: { finding: { claim: "The loop skips the last item.", code: "for (i = 0; i < n - 1; i++)" } },
  questions: {
    holds: {
      type: "bool",
      instructions: "Does the claim about the loop in the finding hold for the code shown?",
      criteria: { true: "The code shows the claimed behavior.", false: "The code does not show it." },
    },
  },
});
if (result.stopReason !== "stop") return { label: "unavailable", error: result.errorMessage };

const p = result.answers.holds.probability;            // P(true)
const label = p >= threshold ? "true" : 1 - p >= threshold ? "false" : "abstain";
```

With two options the floor is read on both sides: `true` needs `p` at or above
the threshold, `false` needs `1 - p` at or above it, and anything between is an
abstention. A threshold of 0.5 or lower makes both sides pass at once, so keep
it above 0.5.

## Availability and latency

- A decision model exists in a session only when its provider registered. The
  System One extension (`harness/pi-mini-extensions/systemone-models.ts`)
  registers its provider only when `SYSTEMONE_BASE_URL`, `SYSTEMONE_API_KEY` and
  `SYSTEMONE_MODEL` are all set; `SYSTEMONE_CONTEXT_WINDOW` is optional. If one
  is missing, `getAvailableOfType("classifier")` returns an empty list.
- The environment is read when pi starts: after changing it, restart pi.
- A decision model does not appear in `/model` or in `pi --list-models`, which
  list chat models only. Check it with `getAvailableOfType("classifier")`.
- Budget seconds, not milliseconds: a single-question call measured about 15
  seconds. A gate that waits on several calls needs a timeout of its own, and a
  timeout is `unavailable`, never a label.

## The state

The state is the content to judge. The questions carry the instructions.

- Keep the state to the fields the criteria refer to. A hash, an id or a count
  says nothing to the model; give it the value the question is about.
- [NEVER] copy the questions into the state. They travel in `questions`; a
  second copy is billed twice and mixes instructions with evidence.
- The context limit applies to each question and includes the state shared by
  all of them. A request over the limit is rejected, never truncated, so a
  projection that may not fit needs a byte budget checked before the call.

## The questions

- [ALWAYS] group every question about the same state in one request. The shared
  state is billed once, the questions run in parallel and independently, and
  ten questions take about the time of one.
- Each question sees only the state and itself, so split a decision into
  independent questions. A question that needs another question's answer belongs
  in application logic.
- [ALWAYS] name the subject of the question inside `instructions`. A model may
  ignore the question id and answer a generic question otherwise.
- `criteria` defines each label. Write definitions that do not overlap: a label
  the criteria leave ambiguous becomes mass for the model to spend on another
  option.
- [ALWAYS] ask the real alternatives and express doubt with the threshold. An
  `uncertain` option is allowed only next to that floor, never instead of it:
  a third option divides the mass, and the model's own sense of doubt is not a
  calibrated probability of being wrong.
- Option order moves the probabilities, most visibly when the options are
  near-uniform: a fair die asked as six options comes back as the first listed
  face with high confidence. Keep the order fixed across runs and never let the
  order carry the decision.

## Reading the answer

`choice` and `confidence` are not the decision. Use the probabilities.

- `confidence` measures how concentrated the distribution is after discounting
  chance. It is not the probability of being right. [NEVER] threshold on it, and
  [NEVER] act on the returned `choice` without the floor.
- [ALWAYS] derive the label in code: rank the probabilities, read an exact tie
  at the top as an abstention, and read a maximum below the threshold as an
  abstention. A missing label reads as zero.
- The threshold is the risk policy, and it belongs to the code. Set it from the
  cost of a wrong label and from how far the task sits from what the model is
  calibrated for; an irreversible decision gets a higher floor than one whose
  error costs a rerun. On three options chance is 1/3, so a 0.5 floor is not
  the same evidence as on two.
- [NEVER] accept a confident answer as evidence about the evidence. A high
  probability over a question the model cannot judge is the known failure mode.
- Record the probabilities, the threshold and the label chosen; keep `usage`,
  the returned `choice` and any diagnostics block as opaque evidence.

## Example: one floor, two callers

```js
async function classifyOrAbstain(question, state, threshold) {
  const [model] = await models.getAvailableOfType("classifier");
  const result = await models.classify(model, { state, questions: { q: question } });
  if (result.stopReason !== "stop") return { label: "unavailable", error: result.errorMessage };
  const { probabilities } = result.answers.q;
  const ranked = Object.entries(probabilities).sort((a, b) => b[1] - a[1]);
  const [top, runnerUp] = ranked;
  if (top[1] === runnerUp[1] || top[1] < threshold) return { label: "abstain", probabilities };
  return { label: top[0], probabilities };
}
```

The caller passes `threshold`, frozen before the call, and decides what
`abstain` means for its gate: retry with more evidence, escalate to a chat model
or a person, or fail closed.

## Limits to keep in mind

- Calibration is learned per kind of task. Validate the threshold against
  labeled examples of the actual decision, not against a published number.
- A near-uniform distribution is not "no answer": the model picks one option,
  often the first listed, and may be confident about it.
- The model cannot answer outside the list, so a missing option has no answer
  and no fallback.
