---
name: pablo-atelier
description: >-
  Drive one approved plan through a closed run: seal its goal and its run
  document, decide the coverage of the plan by the goal, dispatch the existing
  agents step by step, run the refactor stage once between the last committed
  step and the review, review the committed range in two passes, repair what
  the first pass blocks and fix directly what the second blocks, and close the
  run on its own branch behind objective guards. Use when a plan is approved
  and it has to be implemented, resumed, reviewed or verified, or when a run
  stopped at a decision nobody settled. Needs `skill:pablo-code-review` for the
  review round and `skill:find-pi-session` to resolve the session artifact
  directory, so install both. [DO NOT] use to plan, to derive a ticket, to
  choose a phase, or with no approved goal.
summary: "Executes one approved plan in pi behind guards, with a refactor stage and a two-pass review."
---

# pablo-atelier

One run is one approved plan: one goal, the N steps the plan sealed, one branch, one state document.
A run walks one chain, task → `goal.md` → `plan-dispatch` → coverage → run → draft PR. The skill
reads the state before every action, performs the pi actions a run needs, and hands every irreversible
effect to the closed operation contract its scripts enforce. It plans nothing and reviews nothing:
the plan is the one a person approved, the review is `skill:pablo-code-review`.

Five sibling scripts do the blocking work, all of them Python 3.9 or later, standard library only:

| Script | What it holds |
|---|---|
| `scripts/atelier_kernel.py` | the closed rejection vocabulary, the request, goal and ticket shapes, path and containment rules, the objective guards, the check runner, the review gate |
| `scripts/atelier_goal.py` | the goal stage before a run exists: the `atelier-goal` projection of `goal.md` and the offline dispatch of `code-planner` |
| `scripts/atelier_decision.py` | the decision request and response, the probability rule, one threshold per question family, the deterministic state projection (the metadata and the diff, with the questions recorded beside it) and its per-file diff cut |
| `scripts/atelier_machine.py` | the run document, its transitions, the guarded operations and the command line the skill drives |
| `scripts/atelier_pr_body.py` | the pull request body: a white-listed projection of a verified ledger, bounded per section, sanitized before any cut |

A run never advances with the pi session closed.

## Harness prerequisite

A run edits existing files without confirming each one. That authority comes from the harness
exemption and is a prerequisite of the run, never something this skill grants.

Before the first command, read both harness prompt mirrors at the repository root,
`harness/PROMPT.md` and `harness/PROMPT.es.md`, and check that each carries its three labeled
bullets:

- the approved-run bullet, labeled `**Approved run:**` in the English mirror and
  `**Corrida aprobada:**` in the Spanish one: an approved plan whose `allowedPaths` are recorded
  authorizes the edits its steps make inside those paths;
- the irreversible-operations bullet, labeled `**Irreversible operations in a run:**` and
  `**Operaciones irreversibles en corrida:**`: push, merge, rebase, deleting files and installing
  global packages are authorized by the decision seat under the run's guards and only for the exact
  operation a receipt names, and a global uninstall always needs explicit human authorization;
- the run-staging-writes bullet, labeled `**Run staging writes:**` and
  `**Escrituras de staging en corrida:**`: a dispatch may direct an agent to write one artifact to
  the path it names inside the run's staging directory, outside the repository the run edits, and
  that write alone is authorized by the run.

When one of the three bullets is missing from one of the two mirrors, stop before any other
command: report `HUMAN_APPROVAL_REQUIRED` and edit nothing, because without the exemption a run may
not change an existing file unattended. [NEVER] edit the two prompts: they are the harness's, and a
run does not widen its own authority.

This contract carries no merge. A run ends at a pull request in draft, and the merge waits for an
independent code review and a person.

## Dependencies

- `skill:find-pi-session` resolves the artifact directory once per invocation. Run its script with
  `--create` and use the path it prints literally; an exit `2` means the session is unknown, so report
  it and stop.
- `skill:pablo-code-review` runs the review round of the run in mode `code-review`.
- The agents this skill dispatches, unmodified: `code-planner` for the plan of a goal and for a
  contained repair plan, `code-implementer` for each sealed step in `mode: tdd`, and `analyst` for the
  questions the two decision passes left open.
- Nothing else. `git` is read and written through the script. `gh` and `npm` are run only by an
  approved operation that names them.

## Run directory

Resolve `<artifacts-dir>` at the start of every invocation with `skill:find-pi-session`, then work in
`<run-dir>`, which is `<artifacts-dir>/atelier/<runId>/`. The run directory sits beside the session
and never inside the repository the run edits. Create it before `init`; `init` refuses a directory
that does not exist.

| Path | What it is |
|---|---|
| `<run-dir>/run.json` | the run document, the only source of the run's state |
| `<run-dir>/config.json` | the decision configuration `init` froze; a sibling of `run.json` |
| `<run-dir>/refactor/` | the directory the refactor stage writes into |
| `<run-dir>/review/` | the directory the review rounds write into |
| `<run-dir>/run.lock` | the lock one writer holds |

Below, `M` stands for `python3 scripts/atelier_machine.py <run-dir>`, and `G` for `python3 scripts/atelier_goal.py`, which takes no run directory and never writes. Every command that mutates also
carries `--request-id ID --expected-revision N`, where `N` is the `revision` the last read printed;
`init` starts from `0`. The request id is the run's idempotency key: a repeated id with the same
payload returns the receipt it already has and writes nothing.

## Reading and resuming

Run `M status` or `M status --json` at the start of every invocation and resume at the state the
document records. `status` prints one line, `runId=... state=... revision=...`; `--json` prints the
whole validated document, which is where the sealed dispatch, the sealed review and the pending
operation come back from.

Exit codes of every command:

- `0`: the transition was accepted, or the request is a replay of one already committed, whose receipt
  it returns; a read prints the snapshot.
- `1`: a domain rejection, with the receipt committed. A refused guard, a denial, an unavailable or
  malformed model answer, an exhausted budget and an open decision all land here.
- `2`: the invocation, the input, the lock or the store is wrong: invalid arguments, an unreadable
  file, a missing directory, a lock taken, a revision or request conflict, an unsupported schema or a
  corrupt document. Nothing is mutated.

A domain rejection increments the revision and keeps the state, unless its transition fails the run.
When `status` reports a corrupt store, report it and stop: the script never resets, repairs or archives
the document.

## Commands

| Command | What it asks for |
|---|---|
| `G plan-dispatch --goal FILE` | print the offline dispatch the coordinator hands to code-planner; never writes |
| `M status [--json]` | read the state or the whole document; never writes |
| `M init --repo DIR --request FILE --plan FILE --goal FILE` | create revision 1 from the approved plan, the goal and the run manifest |
| `M baseline` | run the approved check on the clean base and record its receipt, once the coverage of the plan by the goal is sealed |
| `M coverage-decide --pass 1\|2 [--response-file FILE]` | record one decision pass over the coverage of the approved plan by the goal |
| `M plan-decide --pass 1\|2 [--response-file FILE]` | close one pass of the single batch of plan questions |
| `M implement-start --step N` | seal the N-th approved step and print its dispatch verbatim |
| `M implement-record --step N --report FILE` | seal a closed implementation report for the open step N |
| `M guard --scope attempt` | measure the current attempt against the union of the paths its sealed steps declare |
| `M refactor-open` | open the refactor stage once, between the commit of the last sealed step and the review, sealing its directory and the selector of the committed range |
| `M refactor-detect --candidates FILE` | seal the candidate block the refactor cycle detected over that selector; an empty block closes the stage and admits the review |
| `M refactor-decide --pass 1\|2 [--response-file FILE]` | record one decision pass over the selection of the sealed candidate block, one question per candidate row under the `refactor` threshold family; the partition the labels spell is written to `<run-dir>/refactor/refactor-selection.json`, and a selection that keeps nothing closes the stage |
| `M refactor-plan --plan FILE [--manifest FILE]` | seal the plan of the open refactor stage once the seat closed the selection: with a manifest, seal one attempt of kind `refactor` over the steps of that manifest, every one of them a `mode: refactor` dispatch whose paths stay inside the union of the sealed plan's `allowedPaths` and whose check is the goal one, and dispatch them to `code-implementer` one per step; without a manifest the plan dispatches no step and the stage closes with its `planSha256` sealed |
| `M review-start` | seal the round, the head and the objective of the next review, once the refactor stage of the run is closed, `<baseCommit>..<head>` in round 1 and `<previous sealed head>..<head>` after a repair whose blocking round left findings to confirm, the whole approved range when it left none, with the findings the round must confirm |
| `M review-record --work DIR` | validate freshness and record the gate of that review |
| `M repair-open` | open the single repair cycle, after the blocked first pass only |
| `M repair-start --plan FILE --manifest FILE` | seal a contained repair plan whose manifest declares in `resolvedFindings` every blocking finding the sealed round left, refusing one that does not before any of its steps is dispatched |
| `M repair-record --reports DIR` | seal exactly one report per step the repair plan sealed |
| `M fix-start --manifest FILE` | seal the direct fix of a blocked second pass, whose closed manifest names in `resolvedFindings` every blocking finding the sealed round left, declares a `mode: tdd` dispatch and keeps its paths inside the union of the sealed plan and the refactor |
| `M verify` | take the objective verification again and produce `verified` |
| `M complete` | close the run on its branch, from `verified` with a clean tree |
| `M operation-open --kind commit` / `--operation FILE` | validate one approved operation and freeze what the seat will see |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | record one decision pass over the frozen operation |
| `M decision-analyst --scope plan\|operation\|coverage\|refactor --recommendation FILE` | record the analyst rows the passes left open |
| `M decision-human --scope plan\|operation\|coverage\|refactor --approval FILE [--plan FILE]` | record the escape a person signs |
| `M operation-execute` | repeat the guard, execute once and reconcile the post-state |
| `M pr-body` | project the verified ledger into the pull request body and write it beside the run |

## The sequence

### 1. Preconditions

Check the harness prerequisite above, then: a regular pi session, the raw approved plan plus its run
manifest, a run branch of its own, and the two dependent skills and the three agents installed. The numeric
decision values (one threshold per family, the two state budgets and the timeout) are optional: `init`
freezes the code defaults when the environment names none, so only a run that wants other values than the
defaults sets them before `init`. The three account names carry no default, so a run that declares plan
questions or an operation still needs them before the decision command, and a saved response in
`--response-file` needs none of them.

The closed options the planners return are
consumed as given: the `O<n>` options a plan carries arrive resolved on their recommendation, the run
asks nothing about them, and it seals the plan whole as the bytes it hashed. A coordinator that
wants another option replaces it before the plan is handed over, and the new bytes are another plan
that the coverage of the run decides again.

The goal is the authority of the run, and a person approves it before any run exists: the goal gate is
outside the run, and the run transcribes what that approval recorded. `goal.md` is a UTF-8 document of
at most 128 KiB carrying non-empty prose outside exactly one fenced block whose info string is
`atelier-goal`; the block is a JSON object closed to `areaScope`, `forbiddenPaths`, `check` and
`successCriteria`, the criteria are contiguous from `SC-1` and each one carries its observation. Any
missing, duplicated, unknown or malformed element is `GOAL_INVALID` before a run exists. The offline
dispatch that starts from the goal is `G plan-dispatch --goal FILE`, which prints the task
`code-planner` receives and writes nothing; a goal file that cannot be read or is not UTF-8 is
refused with `GOAL_INVALID` in the error document.

The manifest is the request the run was approved with, at `schemaVersion` exactly `2`. It carries:

- `runId`;
- `approvedPlan`, with the SHA-256 of the plan and `goalSha256`;
- `steps`, the steps the plan sealed, each one with its `number`, `ticket`, `dispatch` and `seam`, numbered `1..N` in order; any other numbering is `TICKET_INVALID`;
- `workspace`: the repository, the branch and the base commit;
- the predeclared `planQuestions` and the approved `operations`.

Schema 1 is refused with `SCHEMA_UNSUPPORTED`, and no stored document is migrated. The run document seals the goal text beside `goalSha256`. A step's `allowedPaths` must stay inside the goal `areaScope` and out of its `forbiddenPaths`; a path that sits under a forbidden path or contains one crosses it as well. Its `check` must equal the goal `check` in `argv`, `cwd` and `timeoutMs`. A step that leaves that containment is `TICKET_OUTSIDE_GOAL` with the reason, before any run artifact exists. The plan file handed to `init` must hash to the SHA-256 the manifest declares, the goal file must hash to its `goalSha256`, and the branch must be the one the repository is on.

### 2. init

```bash
python3 scripts/atelier_machine.py <run-dir> init --repo DIR --request FILE --plan FILE --goal FILE \
  --request-id ID --expected-revision 0
```

`init` reads the goal and the plan first and hashes both, runs the goal containment of every sealed
step, and refuses the run before any artifact exists when either artifact or either hash is off. It
then measures the repository, seals revision 1 and freezes the decision configuration in
`<run-dir>/config.json` unconditionally, as [references/configuration.md](references/configuration.md) states.

`init` refuses a manifest that declares `resolvedFindings` with `TICKET_INVALID` before any document
is sealed, an empty array included: a run request that opens a run resolves nothing, and the
findings a repair resolves are declared in the manifest `repair-start` seals.

### 3. The coverage of the approved plan by the goal, and the baseline

Before any execution, the seat authorizes the goal through the coverage decision: it decides whether the steps of the approved plan cover every success
criterion of the goal: `M coverage-decide --pass 1`, with `--response-file FILE` reading a saved
answer. The question is written by code: its id is `goal-coverage`, its threshold family is `plan`, it
lists every `SC-<n>: <observation>`, and its two votes are `allow` and `deny`, neither of which judges
the prose of the plan or its execution. The projection carries two files, `goal.md` and
`approved-plan.md`; pass 2 follows [references/decision-seat.md](references/decision-seat.md), as for the batch of plan questions.

`allow` records the coverage allowed, with the receipt it references, and the run keeps its state;
the seal is that receipt, committed with `goal-coverage` allowed, bound to the sealed `goalSha256` and
`planSha256`. `deny` fails the run with `CONFIRMATION_DENIED` before any baseline and before any
check. `uncertain` opens pass 2, and `uncertain` after pass 2 is answered by `M decision-analyst
--scope coverage --recommendation FILE`, where a row whose `verification` is `Unverified` degrades to
`uncertain`. Once the analyst leaves the coverage open, its one extra analyst round spent, the coverage is closed terminal: the run
records `needsHuman` with `state: NEEDS_HUMAN` and the resume command
`M decision-human --scope coverage --approval FILE [--plan FILE]`, any later `coverage-decide` is
refused with `INVALID_TRANSITION`, and neither the baseline nor the first step opens. A person who
replaces the plan with new bytes returns the coverage to `pending` for the new `planSha256`: the
authorization of one plan never carries over to another. The coverage question is decided at the
state the run is in, `initialized` or `baselined`, so a replaced plan is covered again before the
first step opens; once the first step opens it is refused with `INVALID_TRANSITION`.

`baseline` and `implement-start` each require that seal. `M baseline` runs the approved check on the
sealed base. A red baseline stops the run before any implementation: report the code, correct the
environment, and run it again. [DO NOT] implement on a red base.

### 4. The batch of plan questions

When the manifest declares `planQuestions`, close the single batch before `implement-start`:
`M plan-decide --pass 1`. One call carries every question; `--response-file FILE` reads a saved answer
instead of calling the endpoint. A plan answer may only choose paths inside the goal `areaScope` that
the step does not declare as `contextPaths`, and it never widens the check.

Pass 2 runs only when pass 1 left a question open; read [references/decision-seat.md](references/decision-seat.md) before `--pass 2`. `implement-start` refuses
a run whose batch is still open with `DECISION_PENDING`.

### 5. Implementation of the sealed steps

`M implement-start --step N` seals the N-th approved step and prints its dispatch bytes. The N steps
of the plan open in their sealed order, one at a time: step 1 opens from `baselined`, and each later
step opens from `guarded` once the previous attempt carries its commit receipt. A step the run opened
already, or one that is not next, is refused with `INVALID_TRANSITION`. Hand that dispatch to
`code-implementer` verbatim, with `mode: tdd` and one line confirming the seam as `seam confirmed:
<seam>`; the seam comes from the manifest, and a step without a confirmed seam is not dispatched.
Dispatch one step per dispatch and pass no other override. Keep the report verbatim and seal it with
`M implement-record --step N --report FILE`. A closed report carries the sections `State and evidence`,
`Changed files`, `Flags and open questions` and `Not verified`, in that order, and one line stating
the state it reached, `- Reached: DONE`. The script seals the report and never runs the agent again.

The steps of the refactor plan are dispatched from the manifest that
`M refactor-plan --plan FILE --manifest FILE` sealed, never from prose: every step of it is a dispatch
in the refactor mode, handed to `code-implementer` with `mode: refactor` and one line confirming its
seam as `seam confirmed: <seam>`, and the single attempt of kind `refactor` carries every step the
refactor plan sealed. A refactor plan that dispatches no step closes the stage with only its
`planSha256` sealed and no attempt.

### 6. Guards

`M guard --scope attempt` measures the attempt: the diff, the paths it touches and the approved check.
The attempt is measured against the union of the paths its sealed steps declare: an implementation
attempt seals one step and a repair attempt seals every step of its repair plan, so the paths are the
`allowedPaths` and the `contextPaths` of every sealed step of the attempt, never one step's ticket,
A change outside those `allowedPaths`, a change touching any of those `contextPaths` entries, and a change to a path the goal forbids, whatever directory the step allows, is `DIFF_OUTSIDE_PATHS`. That refusal, an empty attempt, a binary or damaged diff, a moved workspace identity or a failed check stops the run there. Correct the tree and take the guard again.

### 7. The mandatory commit

Every review reads a committed range and every step closes before the next one opens, so the run
commits after the guard of each sealed step, through the operation contract:

```bash
python3 scripts/atelier_machine.py <run-dir> operation-open --kind commit --request-id C-1 --expected-revision N
python3 scripts/atelier_machine.py <run-dir> operation-decide --pass 1 --request-id C-2 --expected-revision N
python3 scripts/atelier_machine.py <run-dir> operation-execute --request-id C-3 --expected-revision N
```

`--kind commit` builds the message from the open step and carries the operation id as the bracketed
marker `[<operationId>]` its subject ends with, which is what the recovery probe matches exactly. Its
commit receipt is what admits the next step of the plan.
`operation-open` refuses a red guard before any question is asked. Each of
the three commands takes the revision the previous receipt printed, never the one it started with.

### 8. Review

The run refactors once before it reviews, between the commit of the last sealed step and
`review-start`: `M refactor-open` opens the stage from `guarded` and seals its directory
`<run-dir>/refactor/`, the selector `<baseCommit>..<head>` and the head it measured. The cycle that
runs in that directory is the one `pablo-refactor` owns, and the machine seals only what it is handed:
`M refactor-detect --candidates FILE` seals the candidate block the detection of the cycle returned,
`M refactor-decide --pass 1|2 [--response-file FILE]` records one pass of the decision seat over that
block, one `allow`/`deny` question per sealed candidate row in the `refactor` threshold family, and
writes the partition the labels spell to `<run-dir>/refactor/refactor-selection.json`, and `M
refactor-plan --plan FILE [--manifest FILE]` seals the plan of the stage once the selection is
closed. An empty candidate block and a selection that keeps nothing each close the stage with
`status: "empty"` and admit the review at once. The stage opens once per run and never after a
repair: `review-start` refuses a run whose refactor stage is still open, and `refactor-open` refuses
any run that is not `guarded`, that already sealed the stage, or that sealed a review round already.

`M review-start` seals the round, the committed head and the objective of the next review, and
registers the sealed output directory `<run-dir>/review/`. It is admitted from `guarded` only when
every sealed step of the plan was opened and committed and the refactor stage of the run is closed,
so the run reviews its committed range in at most two passes, the whole approved range in round 1 and
only the delta the single repair cycle left in round 2. Round 1 reads the whole approved range,
`<baseCommit>..<head>`, and confirms nothing: `review.rangeBase` is the approved base, `review.base`
keeps meaning the approved base, `review.confirms` is `[]` and no confirm input is written. A round
after a repair whose blocking round left findings to confirm reads only the delta: its objective is
`<previous sealed head>..<head>`, `review.rangeBase` is that previous head, and `review.confirms` holds
the findings the round that blocked left, as `{round, id, severity, location, title}` rows. A round
after a repair whose blocking round left no finding to confirm reads the whole approved range
`<baseCommit>..<head>`: `review.rangeBase` is the approved base and `review.confirms` is `[]`. A round
with findings to confirm writes them at
`<run-dir>/review/confirm-r<k>.json`, the input the review skill reads. Run `skill:pablo-code-review` in mode `code-review` exactly, in this order:

1. read back `review.outDir`, `review.objective`, `review.round` and `review.confirms` with `M status --json`;
2. `prepare` with `--out-dir <review.outDir>` and the sealed objective as the target, plus `--confirm` with the confirm input of the round when `review.confirms` is not empty;
3. the three dispatch files it writes in one turn;
4. the validated drafts;
5. `collect`;
6. the merge it needs;
7. `finalize`, with the judgment file `confirm.json` of that skill answering every finding the round was asked to confirm;
8. `findings`.

`M review-record --work <work>` seals the gate over a fresh round: the work directory must sit inside
the sealed output directory, its manifest must name the sealed objective and head, its diff must be the
diff of the sealed range as the repository holds it now, its `items.json` must be readable, and
`items.json.confirmations` must carry exactly one row per finding the sealed round was asked to confirm.
A missing, stale or mismatched gate is `REVIEW_BLOCKED`, never clean, and so is a round whose
`confirmations` leaves a finding unanswered, answers a finding it was not asked about or carries a
malformed row. A clean gate moves the run to `review-clean`. The record seals in `review.findings` the
blocking findings the round leaves, as `{round, id, severity, location, title}` rows, and a clean round
leaves `[]`. A confirmation the round answered `open` blocks the gate like any blocking item, with the
guard entry `confirmation-r<round>-<id>` failed, and that finding is carried into `review.findings` with
the round that left it.

### 9. Repair

A gate carrying a `BLOCK`, `HIGH` or `MEDIUM` item, or a verdict other than `PASS`, blocks. The run
reviews in at most two passes and opens one repair cycle, after the blocked first pass only. Then, in
this order:

1. `M repair-open` opens the single cycle and counts it. A second cycle is refused with
   `ATTEMPT_BUDGET_EXHAUSTED`, and so is a cycle for any round that is not the first pass, with
   `INVALID_TRANSITION`.
2. Dispatch `code-planner` with the mechanical findings report of the round and the frozen scope, and
   let it write one repair plan.
3. `M repair-start --plan FILE --manifest FILE` seals that raw plan and its manifest before any step
   of it runs. The manifest has the run's own shape, names the same `runId`, declares a `tdd`
   dispatch, declares in `resolvedFindings` the blocking findings of the round that blocked as
   `{round, id}` rows and keeps every path inside the approved area and off the `contextPaths` of the
   sealed plan. Those findings are the rows
   `review.findings` holds, a confirmation the round answered `open` included, each with the round that
   left it. A manifest that does not name exactly those findings is refused there with
   `TICKET_INVALID`, and one that widens the approved area is refused with `TICKET_OUTSIDE_GOAL` and the
   paths that left it.
4. Dispatch `code-implementer` once per sealed step, confirming only that step's seam.
5. `M repair-record --reports DIR` seals exactly one closed report per sealed step.
6. Take the guards, the confirmed commit and a fresh review again: a round after a repair whose
   blocking round left findings reads only the delta `<previous head>..<head>` and must answer those
   findings; a round whose blocking round left none reads the whole approved range and confirms nothing.

After the single repair cycle a gate that still blocks records the round at `review-recorded`, the run
keeps the rows it sealed at `review.findings`, and the repair cycle is spent: [DO NOT] open a second
cycle, a second plan or a third review pass. A blocked second pass hands over to the direct fix: `M
fix-start --manifest FILE` seals the closed manifest of `runId`, `resolvedFindings` and one `step` as
the attempt of kind `fix` number `1`, from `review-recorded` with the blocked second pass only. Its
`resolvedFindings` names exactly the blocking findings that round left, as `{round, id}` rows, its
dispatch is a `mode: tdd` dispatch, and its `allowedPaths` stay inside the union of the sealed plan
and the refactor, inside the goal `areaScope`, off the `forbiddenPaths` and off every sealed
`contextPaths`, with the goal `check`: a manifest that breaks either is refused with `TICKET_INVALID`
or `TICKET_OUTSIDE_GOAL` before any step of it is dispatched. Hand the sealed dispatch to
`code-implementer` once, take `M guard --scope attempt` from `fix-dispatched`, commit through the
operation contract, and `M verify` then admits the `guarded` run whose direct fix carries its commit
receipt beside the blocked second pass; `M complete` closes it from `verified`.

### 10. Verify and close

`M verify` repeats the containment of the complete committed range and the objective check, and
produces the `verified` verdict. The committed range is measured against the union of the
`allowedPaths` and `contextPaths` of every sealed step, never against one step's ticket, and a
committed path the goal forbids is `DIFF_OUTSIDE_PATHS`. `M complete` then closes the run on its branch, from `verified` with
a clean tree, with `code: null`. A run that publishes nothing ends here. A run whose manifest
declared a publication operation closes only after every declared `push` and `open-pr` carries an
executed or reconciled receipt; `complete` refuses with `INVALID_TRANSITION` while one is pending.

### 11. Publication

The approved operations that publish are `push` and `open-pr`, each opened, decided and executed
through the operation contract, the push before the pull request that needs it. Push publishes the run
branch and nothing else; the draft pull request opens from that branch against the single local branch
that carries the registered base commit. The run closes `completed` with the `verified` verdict when
the pull request is recorded. A run whose manifest approved neither operation closes with `complete`.

Before the pull request is opened, `M pr-body` writes the body that operation will publish: a
projection of the verified ledger, never prose written by a model. Read [references/pr-body.md](references/pr-body.md) for its preconditions, sections, budgets and refusals.

## Configuration

The decision seat reads its configuration from the environment, and `init` freezes it in `<run-dir>/config.json`. Read [references/configuration.md](references/configuration.md) before setting a `SYSTEMONE_*` or `ATELIER_DECISION_*` value, before the first decision command, and on a `DECISION_INVALID`, `TOOL_ENV_MISSING` or a `STORE_INCONSISTENT` about the configuration.

## How a label is decided

Code computes the label of every question from the two `probabilities`. Read [references/decision-seat.md](references/decision-seat.md) before reading a decision receipt.

## Escalation

Read [references/decision-seat.md](references/decision-seat.md) when pass 1 of `coverage-decide`, `plan-decide` or `operation-decide` leaves its question open, and before `decision-analyst` or `decision-human`.

## Operations

Read [references/operations.md](references/operations.md) before `operation-open`, `operation-decide` or `operation-execute`.

## Fail closed

| Condition | What the run does |
|---|---|
| a guard is red | refuses the transition with the code of the guard (`DIFF_OUTSIDE_PATHS`, `EMPTY_DIFF`, `DIFF_INVALID`, `WORKSPACE_MISMATCH`, `STORE_INCONSISTENT`, `EVIDENCE_TOO_LARGE`, `TOOL_REFUSED`) and commits the receipt; no model is asked and no effect runs |
| the fixed metadata alone exceeds the byte budget | `EVIDENCE_TOO_LARGE` before a request is built, so no call is paid |
| the question of a pass exceeds the byte budget | `EVIDENCE_TOO_LARGE` before a request is built, so no call is paid |
| the approved check is red, absent or disagrees | `BASELINE_FAILED` at the baseline, `CHECK_FAILED` or `CHECK_DISAGREEMENT` later, `CHECK_TIMEOUT` on its timeout, `OBJECTIVE_RECHECK_FAILED` at the final recheck |
| the seat denies an operation | `CONFIRMATION_DENIED`, the run `failed`, no effect |
| the seat cannot be reached or its answer does not parse | `MODEL_UNAVAILABLE` or `MODEL_OUTPUT_INVALID` with the receipt committed, and the escalation moves on instead of guessing; an unreadable decision configuration is `DECISION_INVALID` |
| the refactor stage is open, or the run already left it | `INVALID_TRANSITION` on `review-start` while the stage is open, and on a `refactor-open` that is not the first one of a `guarded` run before any review round |
| a budget is spent | `ATTEMPT_BUDGET_EXHAUSTED` for a second repair cycle once the single cycle is spent; a second pass that still blocks leaves the run at `review-recorded` with its sealed findings, and no third review pass opens |
| a question is unresolved | `ANALYST_ROUND_PENDING` while the one extra analyst round is open, `DECISION_PENDING` with the `needsHuman` block after that round or on an `Unverified` row; the run never blocks waiting for a person, and never authorizes itself |
| the plan leaves the goal, or the goal is not projected | `TICKET_OUTSIDE_GOAL` with the reason and the paths that left it, or `GOAL_INVALID`, before any run artifact exists; a schema-1 request is `SCHEMA_UNSUPPORTED` |
| the coverage of the plan by the goal is not sealed | `DECISION_PENDING` while the question is open, `CONFIRMATION_DENIED` after a denial or for another goal or plan, and no baseline and no step opens |
| the gate of a review is absent or stale | `REVIEW_BLOCKED`, never clean |
| a round does not answer a finding it was asked to confirm | `REVIEW_BLOCKED` and the run stays `review-open`; a confirmation the round answered `open` blocks the gate, with the guard entry `confirmation-r<round>-<id>` failed, and its finding carries into the next repair |
| the run already closed | `RUN_COMPLETED` on every later mutation, with the state and the verdict unchanged |
| the harness exemption is missing | stop before any command with `HUMAN_APPROVAL_REQUIRED` and edit nothing |

## Never

- [NEVER] derive the plan, the step, its dispatch or its ticket, and [NEVER] choose a phase, open a round
  or rewrite a verdict. The run executes what a person approved.
- [NEVER] ask a person for a per-step, per-file, per-option or per-operation confirmation: the approved
  plan authorizes its edits and the seat authorizes the irreversible effects.
- [NEVER] dispatch an agent before the transition that opens its run is registered, and [NEVER] dispatch
  with an override of model, tools, timeout, thinking, skills or turns. [NEVER] run a loop of subagents
  inside a script.
- [NEVER] edit a file a script wrote: the run document, the frozen configuration, a sealed dispatch, a
  validated draft, a report, `items.json`, a manifest or a receipt. The scripts are their only writers.
- [NEVER] add instructions to a review dispatch the review round wrote, restate that round, or review the diff here.
- [NEVER] accept a step whose seam is not confirmed as TDD.
- [NEVER] let a model, a file or an agent overturn a failed guard: a guard is measured by code, and a
  green answer over a red guard is not an answer.
- [NEVER] run git or a destructive operation outside the operation contract, and [NEVER] push another
  branch, another ref, a force or a merge.
- [NEVER] write a run artifact inside the repository a run edits: the run directory lives beside the
  session.
- [NEVER] persist a provider or model identity, a key, a credential, a user, a host or an absolute path
  in a versioned file.
- [NEVER] repeat a closed dispatch, review, decision, commit or step: resume from the recorded state.
