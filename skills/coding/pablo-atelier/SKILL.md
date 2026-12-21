---
name: pablo-atelier
description: >-
  Drive one approved plan through a closed run: seal its goal and its run
  document, decide the coverage of the plan by the goal, dispatch the existing
  agents step by step, review the committed range once, repair what the review
  blocks, and close the run on its own branch behind objective guards. Use when
  a plan is approved and it has to be implemented, resumed, reviewed or
  verified, or when a run stopped at a decision nobody settled. Needs
  `skill:pablo-code-review` for the review round and `skill:find-pi-session` to
  resolve the session artifact directory, so install both. [DO NOT] use to
  plan, to derive a ticket, to choose a phase, to refactor, or with no
  approved goal.
summary: "Executes one approved plan, step by step, in pi behind objective guards."
---

# pablo-atelier

One run is one approved plan: one goal, the N steps the plan sealed, one branch, one state document.
A run walks one chain, task → `goal.md` → `plan-dispatch` → coverage → run → draft PR, and no command
of it asks a person for a per-step, per-file, per-option or per-operation confirmation. The skill
reads the state before every action, performs the pi actions a run needs, and hands every irreversible
effect to the closed operation contract its scripts enforce. It plans nothing and reviews nothing:
the plan is the one a person approved, the review is `skill:pablo-code-review`.

Five sibling scripts do the blocking work, all of them Python 3.9 or later, standard library only:

| Script | What it holds |
|---|---|
| `scripts/atelier_kernel.py` | the closed rejection vocabulary, the request, goal and ticket shapes, path and containment rules, the objective guards, the check runner, the review gate |
| `scripts/atelier_goal.py` | the goal stage before a run exists: the `atelier-goal` projection of `goal.md` and the offline dispatch of `code-planner` |
| `scripts/atelier_decision.py` | the decision request and response, the probability rule, one threshold per question family, the deterministic state projection — the metadata and the diff, with the questions recorded beside it — and its per-file diff cut |
| `scripts/atelier_machine.py` | the run document, its transitions, the guarded operations and the command line the skill drives |
| `scripts/atelier_pr_body.py` | the pull request body: a white-listed projection of a verified ledger, bounded per section, sanitized before any cut |

There is no package, no entry point of its own and no second test runner. A run never advances with
the pi session closed.

## Harness prerequisite

A run edits existing files without confirming each one. That authority comes from the harness
exemption and is a prerequisite of the run, never something this skill grants.

Before the first command, read both harness prompt mirrors at the repository root,
`harness/PROMPT.md` and `harness/PROMPT.es.md`, and check that each carries its two labeled bullets:

- the approved-run bullet, labeled `**Approved run:**` in the English mirror and
  `**Corrida aprobada:**` in the Spanish one: an approved plan whose `allowedPaths` are recorded
  authorizes the edits its steps make inside those paths;
- the irreversible-operations bullet, labeled `**Irreversible operations in a run:**` and
  `**Operaciones irreversibles en corrida:**`: push, merge, rebase, deleting files and installing
  global packages are authorized by the decision seat under the run's guards and only for the exact
  operation a receipt names, and a global uninstall always needs explicit human authorization.

When one of the two bullets is missing from one of the two mirrors, stop before any other command:
report `HUMAN_APPROVAL_REQUIRED` and edit nothing, because without the exemption a run may not change
an existing file unattended. Never edit the two prompts: they are the harness's, and a run does not
widen its own authority.

This contract carries no merge. A run ends at a pull request in draft, and the merge waits for an
independent code review and a person.

## Dependencies

- `skill:find-pi-session` resolves the artifact directory once per invocation. Run its script with
  `--create` and use the path it prints literally; an exit `2` means the session is unknown, so report
  it and stop.
- `skill:pablo-code-review` runs the review round of the run in mode `code-review`. This skill never
  reviews a diff itself and never restates that round.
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
| `<run-dir>/review/` | the directory the review rounds write into |
| `<run-dir>/run.lock` | the lock one writer holds |

Below, `M` stands for `python3 scripts/atelier_machine.py <run-dir>`. Every command that mutates also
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
| `M guard --scope attempt` | measure the current attempt against the guards of its ticket |
| `M review-start` | seal the round, the head and the objective of the next review, `<baseCommit>..<head>` in round 1 and `<previous sealed head>..<head>` after a repair whose blocking round left findings to confirm, the whole approved range when it left none, with the findings the round must confirm |
| `M review-record --work DIR` | validate freshness and record the gate of that review |
| `M repair-open` | open one of the two repair cycles |
| `M repair-start --plan FILE --manifest FILE` | seal a contained repair plan whose manifest declares in `resolvedFindings` every blocking finding the sealed round left, refusing one that does not before any of its steps is dispatched |
| `M repair-record --reports DIR` | seal exactly one report per step the repair plan sealed |
| `M verify` | take the objective verification again and produce `verified` |
| `M complete` | close the run on its branch, from `verified` with a clean tree |
| `M operation-open --kind commit` / `--operation FILE` | validate one approved operation and freeze what the seat will see |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | record one decision pass over the frozen operation |
| `M decision-analyst --scope plan\|operation\|coverage --recommendation FILE` | record the analyst rows the passes left open |
| `M decision-human --scope plan\|operation\|coverage --approval FILE [--plan FILE]` | record the escape a person signs |
| `M operation-execute` | repeat the guard, execute once and reconcile the post-state |
| `M pr-body` | project the verified ledger into the pull request body and write it beside the run |

## The sequence

### 1. Preconditions

Check the harness prerequisite above, then: a regular pi session, the raw approved plan plus its run
manifest, a run branch of its own, and the two dependent skills and the three agents installed. The numeric
decision values — one threshold per family, the two state budgets and the timeout — are optional: `init`
freezes the code defaults when the environment names none, so only a run that wants other values than the
defaults sets them before `init`. The three account names carry no default, so a run that declares plan
questions or an operation still needs them before the decision command, and a saved response in
`--response-file` needs none of them.

The manifest is the request the run was approved with. The closed options the planners return are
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

The manifest is the request the run was approved with, at `schemaVersion` exactly `2`: the `runId`,
the `approvedPlan` with the SHA-256 of the plan and `goalSha256`, the `steps` the plan sealed — each
one with its `number`, `ticket`, `dispatch` and `seam`, numbered `1..N` in order, any other
numbering being `TICKET_INVALID` — the `workspace` repository, branch and base
commit, the predeclared `planQuestions` and the approved `operations`. Schema 1 is refused with
`SCHEMA_UNSUPPORTED` and no stored document is migrated: the run document carries no `approval` and
no `approvedAt`, it seals the goal text beside `goalSha256`, and the seat authorizes the goal through
the coverage decision. A step's `allowedPaths` must stay inside the goal `areaScope` and out of its
`forbiddenPaths`: a path that sits under a forbidden path or contains one crosses it as well, and its
`check` must equal the goal `check` in `argv`, `cwd` and `timeoutMs`; a step
that leaves that containment is `TICKET_OUTSIDE_GOAL` with the reason, before any run artifact
exists. The plan file handed to `init` must hash to the SHA-256 the manifest declares, the goal file
must hash to its `goalSha256`, and the branch must be the one the repository is on. Never derive the
plan, the step or its dispatch: transcribe what the approval recorded.

### 2. init

```bash
python3 scripts/atelier_machine.py <run-dir> init --repo DIR --request FILE --plan FILE --goal FILE \
  --request-id ID --expected-revision 0
```

`init` reads the goal and the plan first and hashes both, runs the goal containment of every sealed
step, and refuses the run before any artifact exists when either artifact or either hash is off. It
then measures the repository, seals revision 1 and freezes the decision configuration in
`<run-dir>/config.json` unconditionally: one threshold per family, the two state budgets and the timeout,
with the code defaults when the environment names none, and a `DECISION_INVALID` refusal when a value
the environment does carry is one the seat cannot read. `init` writes only the current shape of that
file: a configuration frozen before the threshold families, which carries one `threshold` instead of
`thresholds`, still reads and every family takes that one number, and a file that carries both shapes,
a `threshold` that is not a finite number or a `sealed.config` of another shape is `STORE_INCONSISTENT`.

`init` refuses a manifest that declares `resolvedFindings` with `TICKET_INVALID` before any document
is sealed, an empty array included: a run request that opens a run resolves nothing, and the
findings a repair resolves are declared in the manifest `repair-start` seals.

### 3. The coverage of the approved plan by the goal, and the baseline

Before any execution, the seat decides whether the steps of the approved plan cover every success
criterion of the goal: `M coverage-decide --pass 1`, with `--response-file FILE` reading a saved
answer. The question is written by code: its id is `goal-coverage`, its threshold family is `plan`, it
lists every `SC-<n>: <observation>`, and its two votes are `allow` and `deny`, neither of which judges
the prose of the plan or its execution. The projection carries two files, `goal.md` and
`approved-plan.md`, so pass 2 is admitted only with strictly more evidence and writes its question
over the files pass 1 left out, exactly as the batch of plan questions below.

`allow` records the coverage allowed, with the receipt it references, and the run keeps its state;
the seal is that receipt, committed with `goal-coverage` allowed, bound to the sealed `goalSha256` and
`planSha256`. `deny` fails the run with `CONFIRMATION_DENIED` before any baseline and before any
check. `uncertain` opens pass 2, and `uncertain` after pass 2 is answered by `M decision-analyst
--scope coverage --recommendation FILE`, where a row whose `verification` is `Unverified` degrades to
`uncertain`. Once the analyst leaves the coverage open, the coverage is closed terminal: the run
records `needsHuman` with `state: NEEDS_HUMAN` and the resume command
`M decision-human --scope coverage --approval FILE [--plan FILE]`, any later `coverage-decide` is
refused with `INVALID_TRANSITION`, and neither the baseline nor the first step opens. A person who
replaces the plan with new bytes returns the coverage to `pending` for the new `planSha256`: the
authorization of one plan never carries over to another. The coverage question is decided at the
state the run is in, `initialized` or `baselined`, so a replaced plan is covered again before the
first step opens; once the first step opens it is refused with `INVALID_TRANSITION`.

`baseline` and `implement-start` each require that seal. `M baseline` runs the approved check on the
sealed base. A red baseline stops the run before any implementation: report the code, correct the
environment, and run it again. Do not implement on a red base.

### 4. The batch of plan questions

When the manifest declares `planQuestions`, close the single batch before `implement-start`:
`M plan-decide --pass 1`. One call carries every question; `--response-file FILE` reads a saved answer
instead of calling the endpoint. A plan answer may only choose paths inside the goal `areaScope` that
the step does not declare as `contextPaths`, and it never widens the check.

Pass 2 runs only when pass 1 left a question open, and only with strictly more evidence: more
included diff bytes or more included files. Its question is written by code, with the complete diff of
the files the first pass left out and the criterion of each label on its own; the guard the operation
carries travels in the first pass. The script refuses pass 2 and moves the batch to the analyst, which answers
with the evidence pass 1 sent, in both causes: the projection that did not grow, refused with
`INVALID_TRANSITION`, and the projection that could not be built at all under the frozen second budget,
refused with the code that projection carries, `EVIDENCE_TOO_LARGE` when the fixed metadata alone or
the question of the pass does not fit under the budget. Either cause pays no call, and the refusal is not terminal. `implement-start` refuses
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

### 6. Guards

`M guard --scope attempt` measures the attempt: the diff, the paths it touches and the approved check.
The attempt is measured against the union of the paths its sealed steps declare: an implementation
attempt seals one step and a repair attempt seals every step of its repair plan, so the paths are the
`allowedPaths` and the `contextPaths` of every sealed step of the attempt, never one step's ticket,
and the attempt keeps its own base head. A change outside those `allowedPaths` or touching any of
those `contextPaths` entries is `DIFF_OUTSIDE_PATHS`, and so is a change to a path the goal forbids,
whatever directory the step allows. An empty attempt, a binary or damaged diff, a path outside
`allowedPaths`, a touched `contextPaths` entry, a moved workspace identity or a failed check stops
the run there. Ask no model to overturn it. Correct the tree and take the guard again.

### 7. The mandatory commit

Every review reads a committed range and every step closes before the next one opens, so the run
commits after the guard of each sealed step, through the operation contract:

```bash
python3 scripts/atelier_machine.py <run-dir> operation-open --kind commit --request-id C-1 --expected-revision N
python3 scripts/atelier_machine.py <run-dir> operation-decide --pass 1 --request-id C-2 --expected-revision N
python3 scripts/atelier_machine.py <run-dir> operation-execute --request-id C-3 --expected-revision N
```

`--kind commit` builds the message from the open step and carries the operation id, which is what
the recovery probe looks for. Its commit receipt is what admits the next step of the plan.
`operation-open` refuses a red guard before any question is asked. Each of
the three commands takes the revision the previous receipt printed, never the one it started with.

### 8. Review

`M review-start` seals the round, the committed head and the objective of the next review, and
registers the sealed output directory `<run-dir>/review/`. It is admitted from `guarded` only when
every sealed step of the plan was opened and committed, so one plan takes one review round over the
whole committed range. Round 1 reads the whole approved range,
`<baseCommit>..<head>`, and confirms nothing: `review.rangeBase` is the approved base, `review.base`
keeps meaning the approved base, `review.confirms` is `[]` and no confirm input is written. A round
after a repair whose blocking round left findings to confirm reads only the delta: its objective is
`<previous sealed head>..<head>`, `review.rangeBase` is that previous head, and `review.confirms` holds
the findings the round that blocked left, as `{round, id, severity, location, title}` rows. A round
after a repair whose blocking round left no finding to confirm reads the whole approved range
`<baseCommit>..<head>`: `review.rangeBase` is the approved base and `review.confirms` is `[]`. A round
with findings to confirm writes them at
`<run-dir>/review/confirm-r<k>.json`, the input the review skill reads. Read the round back with
`M status --json` from `review.outDir`, `review.objective`, `review.round` and `review.confirms`, then
run `skill:pablo-code-review` in mode `code-review` exactly: its `prepare` with
`--out-dir <review.outDir>` and the sealed objective as the target, `--confirm` with the confirm input of
the round when `review.confirms` is not empty, the three dispatch files it writes in one turn, the
validated drafts, `collect`, the merge it needs and `finalize`, the judgment file `confirm.json` of that
skill answering every finding the round was asked to confirm, then `findings`. Add no instruction to a
dispatch the round wrote.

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

A gate carrying a `BLOCK`, `HIGH` or `MEDIUM` item, or a verdict other than `PASS`, blocks. Then, in
this order:

1. `M repair-open` opens one cycle and counts it. At most two cycles exist; a third is refused with
   `ATTEMPT_BUDGET_EXHAUSTED`.
2. Dispatch `code-planner` with the mechanical findings report of the round and the frozen scope, and
   let it write one repair plan.
3. `M repair-start --plan FILE --manifest FILE` seals that raw plan and its manifest before any step
   of it runs. The manifest has the run's own shape, names the same `runId`, declares a `tdd`
   dispatch, declares in `resolvedFindings` the blocking findings of the round that blocked as
   `{round, id}` rows and keeps every path inside the approved area. Those findings are the rows
   `review.findings` holds, a confirmation the round answered `open` included, each with the round that
   left it. A manifest that does not name exactly those findings is refused there with
   `TICKET_INVALID`, and one that widens the approved area is refused with `TICKET_OUTSIDE_GOAL` and the
   paths that left it.
4. Dispatch `code-implementer` once per sealed step, confirming only that step's seam.
5. `M repair-record --reports DIR` seals exactly one closed report per sealed step.
6. Take the guards, the confirmed commit and a fresh review again: a round after a repair whose
   blocking round left findings reads only the delta `<previous head>..<head>` and must answer those
   findings; a round whose blocking round left none reads the whole approved range and confirms nothing.

After two repair cycles a gate that still blocks records the round at `review-recorded` with a rejected
receipt and the code `ATTEMPT_BUDGET_EXHAUSTED`, the run keeps the rows it sealed at
`review.findings`, and `M verify` admits that run, so the blocked gate closes the run and its findings
reach the body. Do not open a third cycle, a second plan or a refactor lane.

### 10. Verify and close

`M verify` repeats the containment of the complete committed range and the objective check, and
produces the `verified` verdict. The committed range is measured against the union of the
`allowedPaths` and `contextPaths` of every sealed step, never against one step's ticket, and a
committed path the goal forbids is `DIFF_OUTSIDE_PATHS`. `M complete` then closes the run on its branch, from `verified` with
a clean tree, with `code: null`. A run that publishes nothing ends here.

### 11. Publication

The approved operations that publish are `push` and `open-pr`, each opened, decided and executed
through the operation contract, the push before the pull request that needs it. Push publishes the run
branch and nothing else; the draft pull request opens from that branch against the single local branch
that carries the registered base commit. The run closes `completed` with the `verified` verdict when
the pull request is recorded. A run whose manifest approved neither operation closes with `complete`.

Before the pull request is opened, `M pr-body` writes the body that operation will publish: a
projection of the verified ledger, never prose written by a model. It requires the `verified` state,
a registered `push` and exactly one approved `open-pr` in the sealed request, and its target is the
`bodyFile` that operation names, resolved inside the run directory: the `open-pr` parser refuses an
absolute path, a `..` segment, `.git`, a name whose last segment is empty or `.`, a run store file
(`run.json`, `config.json`, `run.lock`), a path under one of those store files and any path under
the sealed `review/` directory with `TOOL_REFUSED`, and `pr-body` refuses the same names — an
escaping `bodyFile`, the run directory itself, a file the run store owns and a path under one —
with `TICKET_INVALID`. The guard reads that same file and `gh pr create` publishes it, so
the body `pr-body` writes, the body the guard reads and the body of the pull request are one file.
The command adds no receipt and changes no revision, and two runs over the same ledger produce
identical bytes. The body carries ten mandatory sections in a fixed order — the plan
and the step, the baseline, every guard with the code of its receipt and without the authorization
of the `open-pr` operation, the objective check with its
`argv`, `cwd`, `timeoutMs`, the outcome and the recorded tail of both streams of the advancing guard
receipt, the sealed review with its
verdict, its gate, the `items.json` hash and every severity count, `## pending blocking findings` when
the gate blocks and no section at all when it is clean, holding `pending findings` with the count of
the rows `review.findings` sealed, `none` when the review sealed none, and one row per finding with
its round, id, severity, location and title in the sealed order, the two repair cycles or `none (0)`
of their advancing receipts, the decision-seat decisions with their source, model, pass,
the probabilities the receipt carries, threshold, computed label
and the request and response hashes, the final verification and the verdict — and it closes with the
binding that names `evidenceSha256`, the hash of the complete projection before any cut. The bundle is
a white list: the approved plan text, the repository directory, the review directories, raw diffs, raw
responses, keys, headers, `usage`, `cost`, `energy`, `confidence` and `joint` never enter, and the
decisions of the `open-pr` operation are left out, so the body that authorized the pull request does
not invalidate itself. A decision shows its model only when its source is `endpoint`; a saved response
prints `not recorded (response-file)`. Every stream is cut at 3072 bytes of valid UTF-8 with the mark
`…[elided]…` around its head and its tail, a list keeps whole initial and final rows around
`…[N item(s) elided]…` and every elided section keeps `items=N` and its `sectionSha256`, and each
section holds its own budget: plan and step 1 KiB, baseline 1 KiB, guards 8 KiB, check 8 KiB, reviews
6 KiB, pending 2 KiB, repairs 4 KiB, decisions 12 KiB, final verification 4 KiB, verdict 1 KiB. A body
over 48 KiB is `EVIDENCE_TOO_LARGE`, never a silent cut. Sanitization runs before cutting: the
absolute paths and the credential forms of the selected fields become `[redacted:absolute-path]` and
`[redacted:credential]`, Markdown is escaped and every fence is longer than any backtick run it holds;
a residue that survives stops with `TOOL_REFUSED` and writes no body. `STORE_INCONSISTENT` refuses a
ledger whose review is not the registered head, whose sealed objective is not the range its
`rangeBase` (the approved base when the row carries none) and `head` spell, and whose linked
`items.json` is missing, unreadable or does not hash to the hash the review sealed. `pr-body`
replaces an existing body file with the
projection, and the open-pr guard refuses a body file whose bytes are not the projection with
`WORKSPACE_MISMATCH`.

## Configuration

The decision seat is configured by environment, and the whole configuration is documented here so a
run needs no other document:

```text
SYSTEMONE_BASE_URL                   the endpoint base the request posts to
SYSTEMONE_API_KEY                    the bearer token of that endpoint
SYSTEMONE_MODEL                      the classifier the operator mapped for this seat
ATELIER_DECISION_THRESHOLD_PLAN         a number between 0 and 1; 0.70 when it is absent
ATELIER_DECISION_THRESHOLD_COMMIT       a number between 0 and 1; 0.70 when it is absent
ATELIER_DECISION_THRESHOLD_DELETE       a number between 0 and 1; 0.93 when it is absent
ATELIER_DECISION_THRESHOLD_PUSH         a number between 0 and 1; 0.85 when it is absent
ATELIER_DECISION_THRESHOLD_REBASE       a number between 0 and 1; 0.93 when it is absent
ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL a number between 0 and 1; 0.93 when it is absent
ATELIER_DECISION_THRESHOLD_OPEN_PR      a number between 0 and 1; 0.85 when it is absent
ATELIER_DECISION_STATE_BYTES        the byte budget of the first pass; 65536 when it is absent
ATELIER_DECISION_STATE_BYTES_SECOND the byte budget of the second pass, strictly larger; 131072 when it is absent
ATELIER_DECISION_TIMEOUT_SECONDS    positive seconds; 120 when it is absent
```

The three that belong to an account carry no default and stop the command with `TOOL_ENV_MISSING`
when one is missing; the ones that do not are defaults this skill carries, so a fresh clone runs
unconfigured and the environment only overrides them. `ATELIER_DECISION_THRESHOLD`, the single name the
earlier contract used, is retired: a run whose environment still sets it is refused with
`DECISION_INVALID` naming the seven per-family names, never ignored. A per-family value that is present
with a value the seat cannot read is refused the same way.

`init` freezes the seven thresholds, both budgets and the timeout in `<run-dir>/config.json`, and every later
decision reads them from there and never from the environment at the moment of the
action: the run cannot change its thresholds halfway. The base URL, the key and the model are resolved
when a call is made, and a call with `--response-file` needs none of them, because the file is the
whole boundary. A run that declares a plan question or an operation cannot be read without its frozen
configuration:

```json
{"config": {"stateBytes": 65536, "stateBytesSecond": 131072, "thresholds": {"plan": 0.70, "commit": 0.70, "delete": 0.93, "push": 0.85, "rebase": 0.93, "global-install": 0.93, "open-pr": 0.85}, "timeoutSeconds": 120.0}}
```

A `config.json` frozen before the threshold families carries a single `threshold` instead of `thresholds`.
It still reads: the file is normalized in memory to the seven families at that same number, the
tamper check recomputes the hash over the bytes as they are stored, and every receipt names the family it
applied. `init` writes only the seven-family shape.

The configuration is the operator's. No step of a run writes a provider or model identity, a key, a
user, a host or an absolute path into a versioned file: the receipt records the model the request
named, or `null` when a saved response answered, the probabilities, the threshold, the family of that
threshold (`thresholdKind`), the label code chose and the projection hashes, and the key never leaves the
process.

## How a label is decided

The question scores two options only, `allow` and `deny`, each with its own criterion; a criteria map
that carries a third label is refused with `DECISION_INVALID` before any call, so the abstention is
never asked of the model. The label of every question is computed by code from the two `probabilities`,
never from the `choice`, the `confidence` or the `joint` the seat returns. An exact tie between the two
votes is `uncertain`, a maximum below the threshold of the question's family is `uncertain`, and a vote
whose probability equals that threshold decides. A probability under any other key, `uncertain`
included, is ignored and the receipt keeps the two votes. An answer that scores neither vote is refused
with `MODEL_OUTPUT_INVALID`. `usage`, `cost`, `energy`, `confidence` and `joint` are recorded as opaque
evidence. The family of a question is `plan` for the batch of plan questions and for the coverage
question of the plan by the goal, and the `kind` of the operation otherwise, and a family the frozen
configuration does not carry is `DECISION_INVALID` before any call.

## Escalation

One question travels through three stages, and the script drives none of them: the skill makes each
call.

1. **Pass 1** asks the classifier with the projection the operation or the plan batch was frozen with.
   `allow` and `deny` close the case.
2. **Pass 2** of the same seat opens when pass 1 returned `uncertain`, the transport was unavailable or
   the answer could not be read. It is admitted only with a projection strictly larger than the first
   one; otherwise it is refused with `INVALID_TRANSITION`, no call is paid, and the escalation moves to
   the analyst, which answers with the evidence pass 1 sent. A second `allow` authorizes exactly like a
   first one, bound to the hash of its own payload and recorded as `pass: 2`; a second `uncertain` opens
   the analyst, never a third pass.
3. **The analyst** is one read-only dispatch with a self-contained task: the run id and the exact
   questions the recorded projection carries beside its state, the repository and the relevant paths, the projections and the receipts the question
   collected, the guard and check evidence, where the truncated diffs are, and the statement that it
   authorizes or denies but writes nothing. It answers one row per question with the six fields
   `questionId`, `recommendation`, `verification`, `evidence`, `rationale` and `notCovered`. Transcribe
   those fields only, into `{"rows": [...]}`, and record them with `M decision-analyst`. The code
   degrades every row whose `verification` is `Unverified` to `uncertain`, whatever its recommendation
   says.

A recommendation that leaves the case open over settled evidence opens one bounded extra analyst round
before a person is asked. While `escalation.stage` is `analyst` and no row carries an `Unverified`
verification, `M decision-analyst` records the analyst document at `escalation.analyst`, moves
`escalation.stage` to `analyst-round`, leaves `needsHuman` null and rejects the call with
`ANALYST_ROUND_PENDING`, so the next call of the same scope answers over the evidence the round
gathers. A row whose verification is `Unverified` opens no round and parks at once. The call made at
`analyst-round` is the round itself: it settles the question like any other call when it answers
`allow`, and when it leaves the question open it parks the run with `DECISION_PENDING` and the
`needsHuman` block, whether it carried new evidence or repeated the evidence the round before sent.
`escalation.stage` is `human` from then on, and no third analyst call is admitted
(`INVALID_TRANSITION`); `M decision-human` resumes the park.

For an operation, `allow` from any stage records the execution intent and `operation-execute` runs it
under a re-measured guard. `deny` ends the run in `failed` with `CONFIRMATION_DENIED`, and the effect
never runs. `uncertain` neither runs nor asks: the receipt carries `ANALYST_ROUND_PENDING` while the
extra round is open and `DECISION_PENDING` after it, the run keeps its state, and
`pendingOperation.escalation.needsHuman` holds `state: NEEDS_HUMAN`, the scope, the open
question ids, the request id, the payload hash, the evidence and the command that resumes it. That
block is what a person signs.

For a plan question, `deny` closes the batch without widening the step, and that is a finished answer,
not a failure.

For the coverage of the plan by the goal, `deny` fails the run with `CONFIRMATION_DENIED` before any
check, and `uncertain` is terminal once the extra analyst round is spent: the coverage record holds
`needsHuman` with
`state: NEEDS_HUMAN` and the resume command `M decision-human --scope coverage --approval FILE
[--plan FILE]`, and no later `coverage-decide` is accepted.

`M decision-human --scope operation --approval FILE` is the escape, and it exists only after the
analyst left the case open: the approval file is a JSON object with `requestId` and `payloadSha256`,
both matching the recorded block, and the run then re-measures every guard before the effect runs. For
a wider plan, the same command with `--plan FILE` takes a newly approved raw plan whose hash replaces
the previous approval, and the coverage of the run returns to `pending` for that new plan hash; the
run does not widen itself. The same three scopes are the same three escapes: `--scope plan`,
`--scope operation` and `--scope coverage`.

## Operations

The vocabulary is closed: `commit`, `delete`, `push`, `rebase`, `global-install` and `open-pr`, each
parsed by a table that refuses one kind it does not carry and one field the kind does not carry. An
operation handed as a file must also be an operation the manifest approved, field by field; the
mandatory commit comes from `--kind commit` instead. Every operation passes its deterministic guard
before the first question and again immediately before executing, and when the evidence the seat saw
is no longer the evidence of the workspace, the authorization is invalidated with
`WORKSPACE_MISMATCH`. That evidence is frozen by the verdict of the objective check and nothing else:
the fingerprint hashes the `argv` of the check, its `cwd` and the status the check returned with the
rejection code it carried, and never a byte of its two streams, so two green measurements of one tree
freeze the same evidence while a red check never equals a green one; the streams stay evidence of the
receipt that recorded the check. The question of an operation is written by code from the facts it
measured: the action line, the branch, head and base, the measured guard checks, the measured paths
of a commit and the body file of an open-pr, and no hash of them. The open-pr body is one file of the
projection diff, so the budget cuts it whole and names it when it does not fit, and pass 2 carries it.

- **commit**, from `guarded`: the run branch and head equal the attempt base, the index holds no path
  the attempt did not measure, the attempt diff is non-empty, textual, inside its limits and inside
  `allowedPaths`, `contextPaths` untouched, the approved check green. It stages exactly the measured
  paths, verifies the names staged are those, and commits once on the run branch with the operation id
  in the message.
- **delete**, from `baselined` or `repair-open`: exact tracked files of the approved operation, each
  inside `allowedPaths` and none inside `contextPaths`, no glob and no directory expansion, clean at
  HEAD, same workspace identity. It runs `git rm` over those exact paths and nothing else.
- **push**, from `verified`: current branch and head equal the registered ones, clean tree, final check
  green, the approved remote, the refspec `<runBranch>:<runBranch>` and a dry run proving the update is
  not forced. It pushes that one refspec, never forced.
- **open-pr**, from `verified` with the push registered: the remote branch equals the registered local
  head, clean tree, green check, a readable non-empty approved body at the `bodyFile` the sealed
  operation names inside the run directory whose bytes are the projection of the verified ledger, a
  body check that fails with the code of that verification (`WORKSPACE_MISMATCH` for bytes that are
  not the projection, `STORE_INCONSISTENT` for no sealed review or a linked `items.json` that is
  unlinked, unreadable or does not hash, `EVIDENCE_TOO_LARGE` over 48 KiB, `TOOL_REFUSED` for a body
  that still carries a residue after sanitization or one the guard cannot read), no base other than the registered
  one, and no pull request yet for that branch. It opens one draft pull request from the run branch
  against that base, publishing the bytes the guard verified, and records its number and URL.
- **rebase**, from `verified`: the run branch, a clean tree, the green final check and the approved
  base. It rebases, updates base and head, invalidates the review, returns the run to `guarded` and
  keeps the repair count.
- **global-install**, from `initialized` and before the baseline: an exact argument vector with a
  pinned version, no shell, no version range, no lifecycle script and no removal, plus the verify
  vector, and the package absent from the global tree. It runs that vector once and then the baseline.
- **a global uninstall** is not an operation of this contract. An operation whose kind or whose
  argument vector names a removal is refused with `TOOL_REFUSED` by the closed parser, before any guard
  and before any model. A person handles it outside the run.

An `allow` never executes by itself: `operation-execute` re-measures the guard, compares the frozen
evidence hash, then probes the post-state before doing anything. A post-state that is already there is
recorded as reconciled and its effect is not repeated. A post-state that cannot be established
objectively stops with `HUMAN_APPROVAL_REQUIRED` for a person to reconcile. There is no second
execution without a post-state that says the first one did not happen.

## Fail closed

| Condition | What the run does |
|---|---|
| a guard is red | refuses the transition with the code of the guard (`DIFF_OUTSIDE_PATHS`, `EMPTY_DIFF`, `DIFF_INVALID`, `WORKSPACE_MISMATCH`, `STORE_INCONSISTENT`, `EVIDENCE_TOO_LARGE`, `TOOL_REFUSED`) and commits the receipt; no model is asked and no effect runs |
| the fixed metadata alone exceeds the byte budget | `EVIDENCE_TOO_LARGE` before a request is built, so no call is paid |
| the question of a pass exceeds the byte budget | `EVIDENCE_TOO_LARGE` before a request is built, so no call is paid |
| the approved check is red, absent or disagrees | `BASELINE_FAILED` at the baseline, `CHECK_FAILED` or `CHECK_DISAGREEMENT` later, `CHECK_TIMEOUT` on its timeout, `OBJECTIVE_RECHECK_FAILED` at the final recheck |
| the seat denies an operation | `CONFIRMATION_DENIED`, the run `failed`, no effect |
| the seat cannot be reached or its answer does not parse | `MODEL_UNAVAILABLE` or `MODEL_OUTPUT_INVALID` with the receipt committed, and the escalation moves on instead of guessing; an unreadable decision configuration is `DECISION_INVALID` |
| a budget is spent | `ATTEMPT_BUDGET_EXHAUSTED` for a third repair cycle; a gate still blocking after two repair cycles leaves the run at `review-recorded` with its sealed findings, and `verify` admits it |
| a question is unresolved | `ANALYST_ROUND_PENDING` while the one extra analyst round is open, `DECISION_PENDING` with the `needsHuman` block after that round or on an `Unverified` row; the run never blocks waiting for a person, and never authorizes itself |
| the plan leaves the goal, or the goal is not projected | `TICKET_OUTSIDE_GOAL` with the reason and the paths that left it, or `GOAL_INVALID`, before any run artifact exists; a schema-1 request is `SCHEMA_UNSUPPORTED` |
| the coverage of the plan by the goal is not sealed | `DECISION_PENDING` while the question is open, `CONFIRMATION_DENIED` after a denial or for another goal or plan, and no baseline and no step opens |
| the gate of a review is absent or stale | `REVIEW_BLOCKED`, never clean |
| a round does not answer a finding it was asked to confirm | `REVIEW_BLOCKED` and the run stays `review-open`; a confirmation the round answered `open` blocks the gate, with the guard entry `confirmation-r<round>-<id>` failed, and its finding carries into the next repair |
| the run already closed | `RUN_COMPLETED` on every later mutation, with the state and the verdict unchanged |
| the harness exemption is missing | stop before any command with `HUMAN_APPROVAL_REQUIRED` and edit nothing |

## Never

- Never derive the plan, the step, its dispatch or its ticket, and never choose a phase, open a round
  or rewrite a verdict. The run executes what a person approved.
- Never ask a person for a per-step, per-file, per-option or per-operation confirmation: the approved
  plan authorizes its edits and the seat authorizes the irreversible effects. The `O<n>` options the
  planners return are consumed as given, and the run asks nothing about them.
- Never dispatch an agent before the transition that opens its run is registered, and never dispatch
  with an override of model, tools, timeout, thinking, skills or turns. Never run a loop of subagents
  inside a script.
- Never edit a file a script wrote: the run document, the frozen configuration, a sealed dispatch, a
  validated draft, a report, `items.json`, a manifest or a receipt. The scripts are their only writers.
- Never add instructions to a review dispatch the review round wrote, and never review the diff here.
- Never accept a step whose seam is not confirmed as TDD.
- Never let a model, a file or an agent overturn a failed guard: a guard is measured by code, and a
  green answer over a red guard is not an answer.
- Never run git or a destructive operation outside the operation contract, and never push another
  branch, another ref, a force or a merge.
- Never write a run artifact inside the repository a run edits: the run directory lives beside the
  session.
- Never persist a provider or model identity, a key, a credential, a user, a host or an absolute path
  in a versioned file.
- Never repeat a closed dispatch, review, decision, commit or step: resume from the recorded state.
