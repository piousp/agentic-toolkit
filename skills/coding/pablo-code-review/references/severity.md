# Severity by a decision model

Read at step 4 only when the user asks for severity by a decision model, after `collect` and the `severity <work>` command, when that command prints `findings:` with a number above 0. The coordinator runs the codemode script below once; `finalize` validates what it writes and applies it.

## What the step is

The three agents each propose a severity for their findings. The rating step asks a decision model to rate the same findings again, one choice question per finding, with the five definitions of the scale as the options. The scripts own everything that has judgment in it: `severity <work>` builds the state and the questions from the finding fields and the lines of the diff they cite, and `finalize` turns the answers into a decision. The script below only carries data: it reads the request, asks the classifier and writes the answers. It names no provider and no model.

A finding is asked when its severity is BLOCK, HIGH, MEDIUM, LOW or NIT and one of the three reviewers wrote it. A finding demoted to QUESTION, a gap, a question, a note and a test row are never asked. The state holds the location, the title and whichever of the facts, trigger, impact, failure scenario, mutation, fix and cited diff lines the finding carries; it never holds the agent's severity.

The step is opt-in: it runs only when the user asks for it, and a round nobody asked to rate writes no request and prints no notice. Without the `codemode` tool, or without a classifier, `finalize` keeps the agents' severities and says so in one line; the report is valid either way.

## Precondition

A decision model declared to the session: the classifier whose catalog entry carries the published field `decisionSeat: true`, which the single-file extension under [harness/pi-mini-extensions/](../../../../harness/pi-mini-extensions/README.md) sets on the model it registers. The script takes that entry of `models.getAvailableOfType("classifier")`, not the first of the list, and records its provider and id, as runtime values, in `severity.json`. A session where the extension is not registered has no such entry and the round is rated `no_classifier`.

Before the first use in a session, confirm in that session, once, that the tools the script calls have the shape it assumes: the codemode `write` tool takes `path` and `content`, and the `bash` tool takes `command` and returns `output`, `exit_code` and `truncated`. Read them with `describeTool("write")` and `describeTool("bash")`. If a name differs, correct the script's calls to match, and change nothing else.

## The command and the script

```text
python3 <skill-dir>/scripts/code_review.py severity <work> [--change-floor P] [--block-floor P] [--state-bytes N]
```

Exit 0 prints `code-review: severity request <work>/severity.request.json; answers <work>/severity.json; findings: <n>; requests: <m>`. With `findings: 0` there is nothing to rate: skip the script. Exit 2 names a floor pair that breaks `0 < change <= block <= 1`, a `--state-bytes` that is not a positive integer, or a file it cannot read, and writes nothing.

The two paths of that line are the only two things the coordinator replaces in the script: `<request path>` with the first, `<answers path>` with the second. The same script serves the live round and the calibration pairs below, the reversed one included.

```js
// @options: {"timeout_ms": 300000, "max_output_tokens": 2000}
const REQUEST = "<request path>";
const ANSWERS = "<answers path>";
const quoted = "'" + REQUEST.split("'").join("'\\''") + "'";
const read = await tools.bash({ command: "cat " + quoted });
if (read.exit_code !== 0 || read.truncated) return "code-review: severity request unreadable: " + REQUEST;
const request = JSON.parse(read.output);
const model = (await models.getAvailableOfType("classifier")).find((m) => m.decisionSeat === true);
const ask = async (one) => {
  try {
    const result = await models.classify(model, one.context);
    return { request: one.request, stopReason: result.stopReason, errorMessage: result.errorMessage ?? null,
             answers: result.answers ?? {}, usage: result.usage ?? null };
  } catch (error) {
    return { request: one.request, stopReason: "error", errorMessage: String(error), answers: {}, usage: null };
  }
};
const answers = {
  schema: "pablo-code-review/severity/v1",
  request: request.id,
  status: model ? "rated" : "no_classifier",
  model: model ? { provider: model.provider, id: model.id } : null,
  responses: model ? await Promise.all(request.requests.map(ask)) : [],
};
await tools.write({ path: ANSWERS, content: JSON.stringify(answers, null, 2) + "\n" });
return "code-review: severity answers " + ANSWERS + "; status: " + answers.status + "; requests: " + answers.responses.length;
```

- Run it in this conversation, with the `codemode` tool. [NEVER] run it through a subagent, and [NEVER] name a provider or a model in it: the seat is the classifier that carries `decisionSeat: true`, so the script selects a published field and never reads the environment.
- At most four classify calls run at once; the script asks every request of the file in one `Promise.all`, and the request budget (16384 bytes of state per request by default) keeps their number small.

## The label rule

`finalize` reads only `probabilities` of each answer. The `choice` and the `confidence` the classifier also returns, and the usage, are kept as evidence and decide nothing. Floors default to `0.5` to change a severity and `0.7` to raise one to BLOCK; every comparison is `>=`.

| Case | Outcome | Severity used |
|---|---|---|
| The top label is the agent's severity and its probability reaches the change floor | `confirmed` | that label |
| The top label differs from the agent's and reaches the change floor | `changed` | the top label |
| The top label is BLOCK, the agent's is not, and it reaches the BLOCK floor | `changed` | BLOCK |
| The top probability is under its floor (the BLOCK floor when the label is BLOCK and the agent's is not) | `below_floor` | the agent's |
| Two or more labels share the top probability | `tie`, an abstention | the agent's |
| A call that did not answer, or a distribution that cannot be read | `failed` | the agent's |

A label missing from `probabilities` reads 0. A label outside the scale, a value that is not a number, a boolean, a value outside 0 to 1 and a `probabilities` that is not an object make that finding `failed`. A call whose `stopReason` is not `stop`, a missing response and a missing answer fail only the findings they cover. A failed call never moves a severity: the agent's stays.

The decided severities replace the agents' before the merge, so convergence between agents runs over the rated severities. The agent's severity stays beside the decision in `items.json`.

## What it adds to the round

- `<work>/severity.request.json`, written by `severity <work>`: the schema `pablo-code-review/severity-request/v1`, an `id` and the `source` digest of `records.json` that bind it to the round, the floors, the budgets, the option `order`, the findings asked (`f1` to `fn`, in the records' order) and the requests that carry them. A script-written file: [NEVER] edit it.
- `<work>/severity.json`, written by the codemode script and the one file here the coordinator writes: the schema `pablo-code-review/severity/v1`, the id of the request it answers, `status` (`rated` or `no_classifier`), the `model` as `{"provider", "id"}`, and one response per request with its `stopReason`, `errorMessage`, `answers` and `usage`.
- `<work>/items.json` gains a `ratings` block only for a rated round: the model, the floors and one decision per finding with the agent's severity, the decided one, the outcome, the label, the floor, the probabilities and the error. The report names each member the model moved in a `Rated by the decision model:` line and adds a `- Severity: rated by a decision model; <n> findings: <c> changed, <k> confirmed, <a> abstained, <f> failed` line under the verdict list. A round without ratings writes none of this.

`finalize` prints one line on stderr, and its stdout does not change:

- `code-review: severity rated <n> findings with <provider>/<id>; changed <c>, confirmed <k>, abstained <a>, failed <f>`
- `code-review: severity kept as the agents proposed: no classifier`, when `severity.json` says `no_classifier`
- `code-review: severity kept as the agents proposed: no severity.json`, when a request exists and the script did not run, or did not write

A request with no finding, or no request, prints none of them.

## Failure modes

- A `severity.json` that breaks its contract, or that answers another request, exits 1 at `finalize`, with one `severity.json: ...` line per violation before the `merge.json` ones. Rerun the script, never edit the file.
- A `severity.request.json` built from another `records.json` exits 1 with `severity.request.json: built from another records.json; rerun severity and the codemode script`. A request file that cannot be read exits 2.
- The script cannot read the request: it returns `code-review: severity request unreadable: <path>` and writes nothing.
- A classifier that errors, or whose context is smaller than the state: every finding it covers is `failed` and the summary counts them; lower `--state-bytes` and rerun both commands.
- A session with no classifier writes `status: no_classifier`, and the round is as unrated.
- After any rerun of `severity`, run the script again: a new request makes the old `severity.json` stale. After the round has reached `finalize`, [NEVER] rerun `severity` or the script.

## Calibration

Before the floors are trusted, a person measures them on rounds already reviewed. The tool is `calibrate_severity.py`, which writes only under `--out` and refuses an `--out` inside the repository that holds the skill, because the sheet holds reviewed code.

1. Write the sheet and the requests from past work directories:

   ```text
   python3 <skill-dir>/scripts/calibrate_severity.py sheet --out DIR [--size N] [--seed S] [--state-bytes N] <work>...
   ```

   It samples `--size` findings (40 by default), stratified by the agents' severities and shuffled by `--seed`, and writes `DIR/sheet.md`, `DIR/sheet.json`, `DIR/request.json` and `DIR/request.reversed.json`, the same questions with the options in the reverse order. It refuses to overwrite an existing `DIR/sheet.md`.
2. Run the codemode script above twice, with the same text and only the two paths changed: `DIR/request.json` with `DIR/answers.json`, then `DIR/request.reversed.json` with `DIR/answers.reversed.json`.
3. The person reads `DIR/sheet.md` and writes BLOCK, HIGH, MEDIUM, LOW or NIT after each `Label:` line; an empty label skips the row. The sheet shows the finding without the agent's severity.
4. Print the report:

   ```text
   python3 <skill-dir>/scripts/calibrate_severity.py report DIR [--change-floor P] [--block-floor P]
   ```

   Exit 1 names a label that is not one of the five, a row missing or repeated, or an answers file that breaks its contract; exit 2 is an answers file with no ratings (no classifier) or a missing file.

### Reading the report

- Agreement by label: for each label the person wrote, how often the agents and the model land on it, how often the model's top label does, and how often the model abstained or failed.
- Agents against the labels and Model against the labels: the two confusion tables.
- Change floor sweep: from 0.40 to 0.95, how many severities the model changes, how many of those it fixed (the model is right, the agent was wrong), how many it broke (the agent was right, the model is wrong), and the net.
- Block floor sweep: how many findings it raises to BLOCK at each floor, and how many of those the labels support.
- Order sensitivity, when the reversed answers exist: how many rows change severity when the options are reversed. A high count says the model follows the position of the options, not their text.
- The last lines suggest floors: the highest change floor with the best positive net, or `none` when the model does not beat the agents on the labels given. The block floor is never lowered from data; it rises only when the current one raises findings the labels do not support.

### Choosing the floors

The suggestion is evidence, not a decision: a sample of a few dozen labels from rounds reviewed under an older rubric is small. The person reads the tables and the order sensitivity and picks the floors. `CHANGE_FLOOR` and `BLOCK_FLOOR` in `scripts/review_severity.py` are the only place accepted floors are frozen, and a change there is a change of policy with its own test. Until then a round runs on the defaults, and `--change-floor` and `--block-floor` of `severity` change one round only; the request records the floors it used.
