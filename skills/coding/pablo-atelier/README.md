# pablo-atelier

The driver of one approved plan, from inside a regular pi session. One run is one approved plan:
it reads the goal a person approved and the plan sealed against it, decides the coverage of the plan
by the goal, seals what it is about to do, dispatches the existing agents step by step, and closes the
plan only when the objective guards and the final check agree. It is a skill plus five scripts and a
state document: no runtime, no package, no second harness.

The work is done by agents this repository already publishes: `code-planner` for the plan and for a
repair plan, `code-implementer` for each sealed step, `pablo-code-review` for the review,
`pablo-refactor` for the refactor stage of the run, `analyst` for the last decision rung. This skill
holds the run together, measures the guards itself, and refuses
to move past a transition that was not recorded. The [`SKILL.md`](./SKILL.md) is what an agent loads;
this file is the guide for a person.

## When to use it

Ask for this skill when a plan is already approved against a goal and the question is to execute the
whole plan:

- "run the approved plan in this branch, with these paths and this check";
- "execute step 3 of the approved plan";
- any ask where the goal, the plan, the branch, the allowed paths and the check can be named before
  the work starts.

A run walks one chain: task → `goal.md` → `plan-dispatch` → coverage → run → draft PR. The task is a
person's; `goal.md` carries the closed projection a person approved; `plan-dispatch` hands
`code-planner` a task written by code; the coverage decision seals the plan over the goal; the run
executes the sealed steps; the draft pull request publishes the committed range.

It does not belong where the goal or the plan does not exist yet. Deriving a ticket, choosing a
phase, opening a chain of rounds or widening the scope on its own are outside the skill; those
belong to a person and to the planning passes. The refactor stage of a run is the cycle of
[`pablo-refactor`](../pablo-refactor/README.md) over the committed range, with the decision seat
deciding its selection; a refactor with no run around it belongs to that skill alone.

## What it needs before the first command

- A regular pi session. The session is the loop; nothing here runs with the session closed.
- The harness exemption: an approved plan authorizes the edits its steps make inside the recorded
  `allowedPaths`, and leaves the irreversible operations to the run's decision seat under its
  guards. The exemption lives in `harness/PROMPT.md` and `harness/PROMPT.es.md`; when those lines are
  missing the run stops with `HUMAN_APPROVAL_REQUIRED` before editing anything.
- A fresh branch for the run, the skills and agents installed, the approved goal document, the raw
  approved plan and the manifest that binds the one to the other.
- A decision seat configured by environment, or a saved response file. No base URL, key or model
  identity is ever written to a file of this repository.

The plan a planner returns carries closed `O<n>` options, each already resolved on its
recommendation. The run consumes them as given: it asks nothing about them and seals the plan whole,
so a caller that wants another option replaces it before the plan is handed over and the new bytes
are a plan the coverage question decides again.

## The run

One run is one approved plan. The document is created once, at `init`, and every later command reads
it whole, checks it, decides, and writes it back atomically under a lock. A command that mutates
carries a `--request-id` and an `--expected-revision`; repeating an identical request returns the
original receipt without touching the document, and a different payload under the same id is a
conflict.

```mermaid
flowchart LR
    G([goal.md, approved by a person]) --> I([init])
    I --> CV{coverage of the plan}
    CV -->|deny| X
    CV -->|allow| B[baseline]
    B --> Q{plan questions?}
    Q -->|yes| P[plan-decide]
    Q -->|no| IM[implementation, step by step]
    P --> IM
    IM --> G2[guards]
    G2 -->|red| X[fail closed]
    G2 -->|green| C[commit, decided]
    C --> RF[refactor stage, once]
    RF --> R[review, at most two passes]
    R -->|clean| V[verify]
    R -->|blocking first pass| RP[repair, one cycle]
    RP --> G2
    R -->|blocking second pass| FX[direct fix]
    FX --> G3[guard and commit]
    G3 --> V
    V -->|green| D([complete])
    D -->|approved| O[push and draft PR]
```

The document moves through seventeen states: `initialized`, `baselined`, `implementation-open`,
`implementation-recorded`, `guarded`, `refactor-open`, `refactor-dispatched`, `review-open`,
`review-recorded`, `review-clean`, `repair-open`, `repair-dispatched`, `repair-recorded`,
`fix-dispatched`, `verified`, `completed` and `failed`. The exact
edges between them are the table in the run document's contract; the script refuses any edge that is
not there with `INVALID_TRANSITION` and a receipt that records the refusal. No transition invokes an
agent: the skill makes the pi call between the command that opens the step and the one that records
its result.

## Coverage and the goal

`goal.md` is the authority of the run: one `atelier-goal` fenced block closed to `areaScope`,
`forbiddenPaths`, `check` and the contiguous `SC-<n>` success criteria, with non-empty prose outside
it. A person approves it, and the run transcribes what that approval recorded. The manifest binds the
plan to it by two hashes, `approvedPlan.sha256` and `goalSha256`, and the run document seals the goal
text beside `goalSha256`. The sealed steps are numbered `1..N` in order, any other numbering being
`TICKET_INVALID`, and a path that sits under a goal forbidden path or contains one is refused like
the forbidden path itself. `plan-dispatch` prints `GOAL_INVALID` when the goal file cannot be read or
is not UTF-8.

Before any execution, the seat decides whether the steps of the plan cover every success criterion of
the goal: `coverage-decide`, whose one question is `goal-coverage` in the `plan` family, over the two
files `goal.md` and `approved-plan.md`, so pass 2 asks its question over the files pass 1 left out.
`allow` seals the execution and is bound to the two hashes,
`deny` fails the run with `CONFIRMATION_DENIED` before any baseline, and `uncertain` escalates like
every other question: an analyst row that leaves the coverage open over settled evidence opens one
bounded extra analyst round first, and the terminal close then records `needsHuman` holding the
resume command `decision-human --scope coverage --approval FILE [--plan FILE]`; any later
`coverage-decide` is refused with `INVALID_TRANSITION`, and `baseline` and `implement-start` refuse
the run. A plan replaced by new bytes returns the coverage to `pending` for the new `planSha256`, and
the question is decided at the state the run is in, `initialized` or `baselined`, before the first
step opens.

Every sealed step of the plan is then opened, guarded and committed on its own, in the sealed order;
the review waits for the last step to be committed. A
guard measures the attempt against the union of the paths its sealed steps declare, and its mandatory
commit measures the same union: one sealed step for an implementation attempt, every step of the
repair plan for a repair attempt. A change outside that union, a change touching any of those
`contextPaths` entries and a change to a goal forbidden path are `DIFF_OUTSIDE_PATHS` whatever
directory the step allows, and the final verification measures the committed range against the union
of every sealed step's `allowedPaths` and `contextPaths`, never against one step's ticket.

Between that last commit and the review the run takes its refactor stage once: `refactor-open` seals
the directory and the selector `<baseCommit>..<head>`, the cycle of `pablo-refactor` runs in that
directory, the decision seat decides its selection under the `refactor` threshold family, and
`refactor-plan` seals the plan it produced. An empty candidate block and a selection that keeps
nothing each close the stage at `guarded`. The review then reads the committed range in at most two
passes: round 1 over the whole range, one repair cycle after a blocked first pass, and one direct fix
sealed by `fix-start --manifest FILE` when the second pass blocks. The stage opens once and before
any review round: a second `refactor-open`, and one after the review opened, are refused with
`INVALID_TRANSITION`.

## The run directory

`<artifacts-dir>/atelier/<runId>/` holds:

| File | What it is |
|---|---|
| `run.json` | The run document: twenty-one top-level keys, validated whole on every read, written atomically under `run.lock`. Receipts are monotonic, one per transition. It carries the goal text with `goalSha256` and the `coverageDecision` instead of a prose approval. |
| `config.json` | The frozen decision configuration, sibling of `run.json`: one threshold per question family, the two state budgets and the timeout, captured by `init`. Decisions read it from here, never from the environment at the moment of the action. Its values are sealed by the payload hash of the first receipt. A file frozen before the families carries one `threshold` and still reads, as that one number for the eight families. |
| `refactor/` | The directory the refactor stage writes into, sealed by `refactor-open` beside the candidate block, the selection and the state of the cycle. |
| `review/` | The output directory the review writes into, sealed before the review starts. |

Nothing of this lives inside the target repository. A corrupt document is refused with
`STORE_INCONSISTENT` and never reset, repaired or archived by the script; the lock has no stale-lock
reclamation, by design.

## Commands

Let `M` be `python3 scripts/atelier_machine.py <run-dir>`.

| Command | What it does |
|---|---|
| `M status [--json]` | Reads and validates the document. It never writes. |
| `M init --repo DIR --request FILE --plan FILE --goal FILE` | Validates the approved plan, the goal, the manifest at schema 2 (refusing a schema-1 request with `SCHEMA_UNSUPPORTED` and one that declares `resolvedFindings` with `TICKET_INVALID`), both hashes, the goal containment of every sealed step and the measured repository identity, freezes the decision configuration, and writes revision 1. |
| `M coverage-decide --pass 1\|2 [--response-file FILE]` | Records one decision pass over the coverage of the approved plan by the goal. |
| `M baseline` | Runs the approved check on the clean base, once the coverage seal holds. A red baseline stops the run before any implementation. |
| `M plan-decide --pass 1\|2 [--response-file FILE]` | Closes the single batch of plan questions, in the pass it is asked for. |
| `M implement-start --step N` | Seals the N-th approved dispatch and prints its bytes. It refuses a step out of order, a step already opened, or an opening transition that was not recorded. |
| `M implement-record --step N --report FILE` | Seals a closed S7 report for the open step N without running the agent again. |
| `M guard --scope attempt` | Measures the attempt against the union of the paths its sealed steps declare and against its own base head: diff, paths and check. A red guard stops the run, and no stored authorization overrides it. |
| `M refactor-open` | Seals the refactor stage once, from `guarded` with every sealed step committed and before any review round: its directory `<run-dir>/refactor/`, the selector `<baseCommit>..<head>` and the head it measured. |
| `M refactor-detect --candidates FILE` | Seals the candidate block the refactor cycle detected over that selector, and closes the stage on an empty block so the review may open. |
| `M refactor-decide --pass 1\|2 [--response-file FILE]` | Records one decision pass over the selection of the sealed candidate block, one `allow`/`deny` question per row in the `refactor` threshold family. The partition the labels spell is written to `<run-dir>/refactor/refactor-selection.json`, and a selection that keeps nothing closes the stage. |
| `M refactor-plan --plan FILE [--manifest FILE]` | Seals the plan of the open refactor stage once the seat closed the selection: with a manifest, one attempt of kind `refactor` over its `mode: refactor` steps, held inside the union of the sealed plan's `allowedPaths`; without a manifest the stage closes and dispatches no step. |
| `M review-start` | Seals the objective, the head, the round and the review output directory, once every sealed step of the plan was opened and committed and the refactor stage is closed. |
| `M review-record --work DIR` | Validates freshness and computes the gate over a fresh `items.json`: any BLOCK, HIGH or MEDIUM blocks, and so does a verdict other than PASS. A missing or stale gate is never clean. |
| `M repair-open` | Opens the single repair cycle, after the blocked first pass only. |
| `M repair-start --plan FILE --manifest FILE` | Seals a contained TDD repair plan whose manifest names in `resolvedFindings` every blocking finding the sealed review left, and refuses one that does not before any step of it is dispatched. |
| `M repair-record --reports DIR` | Requires exactly one closed report per sealed step. |
| `M fix-start --manifest FILE` | Seals the direct fix of a blocked second pass, whose closed manifest names in `resolvedFindings` every blocking finding the sealed round left, declares a `mode: tdd` dispatch and keeps its paths inside the union of the sealed plan and the refactor. |
| `M verify` | Repeats the containment of the full diff and the objective check with fresh output. |
| `M complete` | Closes the run on its own branch, only from `verified` and with a clean tree. |
| `M operation-open (--kind commit \| --operation FILE)` | Validates the operation and its guard, and freezes what the decision seat will see. |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | Records one decision pass over the frozen operation. |
| `M decision-analyst --scope plan\|operation\|coverage\|refactor --recommendation FILE` | Records the analyst rows. A row whose verification is `Unverified` becomes `uncertain` in code. A recommendation that leaves the case open over settled evidence opens one bounded extra round: the receipt carries `ANALYST_ROUND_PENDING` and the escalation moves to `analyst-round` with no `needsHuman` block, so the next call of that scope answers it, and the park follows that round. |
| `M decision-human --scope plan\|operation\|coverage\|refactor --approval FILE [--plan FILE]` | Records the human escape, naming the same request id and the same payload hash, and returns the coverage to `pending` when it replaces the plan. The `refactor` scope takes no `--plan` and refuses one with `INVALID_TRANSITION`. |
| `M operation-execute` | Repeats the guard, executes once, reconciles the post-state and records the result. |
| `M pr-body` | Projects the verified ledger into the body of the pull request at the `bodyFile` the sealed `open-pr` operation names inside the run directory, without a receipt and without moving the revision. A blocked gate adds the blocking findings section, with its rows marked `pending` or `repaired`, between the review rounds and the repairs. |

Exit codes are part of the contract: `0` for an accepted transition, a read or an exact replay; `1`
for a domain rejection, which commits a receipt; `2` for an invalid invocation, an unreadable input,
a lock, CAS or protocol conflict, an unsupported schema or a corrupt document, with no mutation.

## The decision seat

Eight thresholds, one per question family, configure the risk policy, beside the two state budgets and
the timeout. This module carries a default for each one, so a fresh clone runs without being
configured, and the run freezes them at `init`: they land in the run's own `config.json`, the applied
threshold and the family it belongs to travel in every decision receipt, and the environment only
overrides them. The retired single name `ATELIER_DECISION_THRESHOLD` is refused with
`DECISION_INVALID`, naming the eight replacements, and so is a per-family value the seat cannot read.

| Variable | Default | What it is |
|---|---|---|
| `ATELIER_DECISION_THRESHOLD_PLAN` | `0.70` | the probability a plan answer needs to be decisive |
| `ATELIER_DECISION_THRESHOLD_COMMIT` | `0.70` | the probability a commit needs to be decisive |
| `ATELIER_DECISION_THRESHOLD_DELETE` | `0.93` | the probability a delete needs to be decisive |
| `ATELIER_DECISION_THRESHOLD_PUSH` | `0.85` | the probability a push needs to be decisive |
| `ATELIER_DECISION_THRESHOLD_REBASE` | `0.93` | the probability a rebase needs to be decisive |
| `ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL` | `0.93` | the probability a global install needs to be decisive |
| `ATELIER_DECISION_THRESHOLD_OPEN_PR` | `0.85` | the probability opening a pull request needs to be decisive |
| `ATELIER_DECISION_THRESHOLD_REFACTOR` | `0.70` | the probability a candidate of the refactor block needs to be decisive |
| `ATELIER_DECISION_STATE_BYTES` | `65536` | the evidence the first pass may carry |
| `ATELIER_DECISION_STATE_BYTES_SECOND` | `131072` | the evidence the second pass may carry, always larger |
| `ATELIER_DECISION_TIMEOUT_SECONDS` | `120` | how long a call may take |

Three more belong to an account and keep no default: `SYSTEMONE_BASE_URL`,
`SYSTEMONE_API_KEY` and `SYSTEMONE_MODEL`. A run that needs an endpoint and does not
find them stops with `TOOL_ENV_MISSING` before writing anything. A saved response file needs none of
the three, and then the file is the whole boundary.

A confirmation is one question in the `choice` contract of the decision endpoint: the seat scores
`allow` and `deny`, each with its own criterion, and the abstention is computed here. A criteria map
carrying a third label is refused before the call. The label is derived in code from the two returned
probabilities and the threshold of the question's family, never from the returned choice or its
confidence; an exact
tie between the two, or a unique maximum below that threshold, is `uncertain`, and a probability under
any other key is ignored. An answer that scores neither vote is refused with
`MODEL_OUTPUT_INVALID`. The family of a question is `plan` for the batch of plan questions and the
coverage of the plan by the goal, `refactor` for the selection of the refactor stage, and the `kind`
of the operation otherwise, and a family the frozen configuration does not carry is
`DECISION_INVALID` before any call.

The escalation has three rungs and no more:

1. The first pass answers over the normal projection. `allow` and `deny` close the case.
2. `uncertain`, unavailable transport or a malformed answer opens a second pass of the same seat,
   and only when its projection is strictly larger than the first one: more diff bytes or more
   files. Asking the same seat the same question with the same evidence is refused with
   `INVALID_TRANSITION` before spending the call. The second question is written by code: the full
   diff of the files the first pass saw truncated and each label's criterion on its own; the guard of
   the operation travels in the first pass, with the measured facts the code read.
3. A second `uncertain` opens the `analyst`, read-only, one row per question. `allow` executes when
   its verification is not empty, `deny` closes with `CONFIRMATION_DENIED`, and `uncertain` over
   settled evidence opens one bounded extra analyst round instead of parking: the receipt carries
   `ANALYST_ROUND_PENDING`, the escalation moves to `analyst-round` and no `needsHuman` block exists
   yet. The call that answers at `analyst-round` is the round itself. It settles the question like
   any other call, and an answer that leaves the case open parks the run there with
   `DECISION_PENDING`, the pending operation, its evidence and the resume command, whether it
   carried new evidence or repeated the evidence the round before sent; no third analyst call is
   admitted, and a person decides whether to continue. A row whose verification is `Unverified` opens
   no round and parks at once. The atelier never blocks the session on that
   person. The same three rungs answer the batch of plan questions and the coverage of the plan by the
   goal; the coverage closes terminal, and its resume command is
   `decision-human --scope coverage --approval FILE [--plan FILE]`.

Every decision leaves in its receipt the source, the model when there is a real one, the pass, the
hash of the request and the response, every probability, the threshold, the family of that threshold
(`thresholdKind`), the label the code chose,
the confidence, the joint, the usage, the cost, the energy and the projection it saw. A saved
response file records `source: response-file` and no model: it does not claim a seat that was not
called.

## Operations and their guards

Each operation passes its deterministic guard before the first decision query and again immediately
before executing; if the evidence of the workspace changed, the authorization is void.

| Operation | Allowed from | The guard | The exact result |
|---|---|---|---|
| `Commit` | `guarded` | Run branch and head, index without foreign paths, a non-empty textual diff inside the limits and inside `allowedPaths`, `contextPaths` untouched, approved check green. Only the measured paths are staged, and the staged names must be exactly those. | One commit on the run branch carrying the request id in its message. |
| `Delete` | `baselined`, `repair-open` | Exact tracked files, each one inside `allowedPaths` and none in `contextPaths`, no globs, clean in head. | `git rm` of exactly those paths. |
| `Push` | `verified` | Registered branch and head, clean tree, green final check, approved remote, refspec exactly `runBranch:runBranch`, no force. | That single refspec. |
| `OpenPr` | `verified`, after `Push` | Remote branch equal to the local head, clean tree, green check, title and body from an approved file, the registered base, no pull request yet for that branch. | `gh pr create --draft` against the registered base, with its number and URL recorded. |
| `Rebase` | `verified` | Run branch, clean tree, green check, approved base. | New base and head, back to `guarded`, the old review invalid, the repair count kept. |
| `GlobalInstall` | `initialized` | Exact approved argv, an exact version, no lifecycle scripts, no shell, package absent per its verify argv. | That argv once, then the verify argv green. |

A global uninstall is refused with `TOOL_REFUSED` before any model is consulted, always. A merge to
the trunk is not an operation of this contract: the run ends at a draft pull request.

After a crash, the effect is reconciled against an objective probe of the post-state, never repeated
blindly: the commit is found by the request id in its message, the push by the remote value of the
branch, the delete by the prepared removals, the pull request by its branch, the rebase by its
recorded probe. When the post-state cannot be established objectively, the run asks for a person
instead of executing a second time.

## What it never does

It does not derive the plan or the first ticket, choose a phase, open a chain of rounds, rewrite a
verdict, or create a worker or a reviewer. It does not ask a person for a per-step, per-file,
per-option or per-operation confirmation: the approved plan authorizes its edits and the seat
authorizes the irreversible effects, and the `O<n>` options a planner returns are consumed as given. It
does not dispatch before registering the transition
that opens the step, does not invoke a subagent with overrides of model, tools, timeout, thinking,
skills or turns, does not run a loop of subagents inside the script, and does not edit the
artifacts it wrote, the validated drafts or the saved reports. It does not add instructions to a
review dispatch written by the script, does not accept a step without a confirmed TDD seam, does not
run git or a destructive operation outside the operations contract, does not let an endpoint or an
agent override a red guard, does not write run artifacts inside the target repository, and does not
write provider or model identities, credentials, users, hosts or absolute paths into a versioned
file.

## Layout

```text
skills/coding/pablo-atelier/
  SKILL.md                 the instructions an agent loads
  README.md                this guide
  references/
    configuration.md       the decision environment, the frozen config.json and what a receipt records
    decision-seat.md       how a label is decided and the escalation of a question
    operations.md          the closed operation vocabulary, the guard of each kind and the execution rule
    pr-body.md             the contract of the pull request body
  scripts/
    atelier_kernel.py      codes, shapes, parsers of the goal, the request and the ticket, hashes, limits, objective guards
    atelier_goal.py        the goal stage before a run exists: the projection of goal.md and the offline dispatch of code-planner
    atelier_decision.py    decision contract, projection and truncation, label by probability
    atelier_machine.py     run document, transitions, operations, escalation, closure
    atelier_pr_body.py     white-listed projection of the verified ledger, budgets, elision, sanitization
```

The five scripts are siblings and import each other as siblings: the skill is portable as one
directory, with no package and no third dependency. The tests live under `tests/atelier/` and run
with the repository's pytest suite, selected by path or `-k`; their fixtures are under
`tests/fixtures/pablo-atelier/`. Nothing in them reaches the network: the endpoint is
covered with saved responses.
