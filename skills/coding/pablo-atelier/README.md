# pablo-atelier

The driver of one approved plan, from inside a regular pi session. One run is one approved plan: it
reads the goal the session produced with the user and the plan sealed against it, decides the
coverage of the plan by the goal, seals what it is about to do, dispatches the existing agents step
by step, runs the refactor stage once, reviews the committed range in two passes, repairs the first
block and fixes the second directly, and closes the plan only when the objective guards and the final
verification agree. It is a skill plus five scripts and a state document: no runtime, no package, no
second harness. A run may span several repositories: its request carries a non-empty `workspaces`
list, in the shape [references/commands.md](references/commands.md) publishes, each step's path
document names its `repo` beside `allowedPaths` and `contextPaths`, and the run document seals
`repos: [{name, dir, branch, head}]` beside the `workspaces` list in the same order; a run of one
repository declares one workspaces entry.

The work is done by agents this repository already publishes: `code-planner` for the plan and for a
repair plan, `code-implementer` for each sealed step, `pablo-code-review` for the review,
`pablo-refactor` for the refactor stage, and `analyst` for the exceptional decision escape. This
skill holds the run together, measures the guards itself, and refuses to move past a transition that
was not recorded. The [`SKILL.md`](./SKILL.md) is what an agent loads; this file is the guide for a
person.

## When to use it

Ask for this skill when a plan is already approved against a goal and the question is to execute the
whole plan:

- "run the approved plan in this branch, with these paths and this check";
- "execute step 3 of the approved plan";
- any ask where the goal, the plan, each repository and its branch, the allowed paths and the check
  can be named before the work starts.

A run walks one chain: task → `goal.md` → `plan-dispatch` → coverage → run → draft PR. The task is a
person's; `goal.md` carries the closed projection the session produced with the user; `plan-dispatch`
hands `code-planner` a task written by code; the coverage decision seals the plan over the goal; the
run executes the sealed steps; the draft pull request publishes the committed range.

It does not belong where the goal or the plan does not exist yet. The goal belongs to the session
and the user; deriving a ticket, choosing a phase, opening a chain of rounds or widening the scope on
its own belong to the planning passes and are outside the skill. The refactor stage is the cycle of
[`pablo-refactor`](../pablo-refactor/README.md) over the committed range, with the decision seat
deciding its selection; a refactor with no run around it belongs to that skill alone.

## What it needs before the first command

- A regular pi session. The session is the loop; nothing here runs with the session closed.
- The run's authority. The skill declares the three rules a run executes under:
  **Approved run:** when the run's coordinator approved the plan and its `allowedPaths` were
  recorded in the run's state, the edits a plan step makes inside those paths are authorized by that
  approval and are not confirmed one by one. An edit to a file the plan does not name, or outside its
  paths, falls back to the general rule.
  **Irreversible operations in a run:** push, merge, rebase, deleting files and installing global
  packages are authorized by the decision seat under the run's guards, and only for the exact
  operation their receipt names. Uninstalling global packages always requires explicit human
  authorization and stays outside the run. Outside those guards, every operation keeps the general
  rule.
  **Run staging writes:** in a run, a dispatch may direct an agent to write one artifact to the path
  its dispatch names inside the run's staging directory, outside the repository the run edits. That
  write, and nothing else outside the repository, is authorized by the run; any other path outside
  the repository falls back to the general rule.
- A fresh branch in each declared repository, the skills and agents installed, the goal document,
  the plan the run's coordinator approved and the schema-4 manifest it composed with its `workspaces`
  list.
- A decision seat configured by environment, or a saved response file. No base URL, key or model
  identity is ever written to a file of this repository.

The plan a planner returns carries closed `O<n>` options, each already resolved on its
recommendation. The run consumes them as given: it asks nothing about them and seals the plan whole,
so a caller that wants another option replaces it before the plan is handed over and the new bytes
are a plan the coverage question decides again.

`atelier-master` carries no uniform `thinking` in its frontmatter: its `AGENT.md` publishes a
task → thinking table with one level per task class, and the launcher applies the level of the task
it hands the agent, per dispatch; [references/sequence.md](references/sequence.md) publishes the
closed set of levels.

## The run

The document is created once, at `init`, and every later command reads it whole, checks it, decides,
and writes it back atomically under a lock. A writer carries a `--request-id` and an
`--expected-revision`; repeating an identical request returns the original receipt without touching
the document, and a different payload under the same id is a conflict.

```mermaid
flowchart LR
    G([goal.md, produced by the session with the user]) --> I([init])
    I --> CV{coverage of the plan}
    CV -->|deny| X
    CV -->|allow| B[baseline]
    B --> Q{plan questions?}
    Q -->|yes| P[plan-decide]
    Q -->|no| IM[implementation by dependencies]
    P --> IM
    IM --> G2[guard, union of sealed steps]
    G2 -->|red| X[fail closed]
    G2 -->|green| C[commit --step N, no model]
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
`fix-dispatched`, `verified`, `completed` and `failed`. The script refuses any edge that is not there
with `INVALID_TRANSITION` and a receipt that records the refusal. No transition invokes an agent: the
skill makes the pi call between the command that opens the step and the one that records its result.

The receipt of every write carries `state`: the projection `run_state_projection` builds from the
document — `runId`, `state`, `revision`, the open `attempt`, whether the batch of `planQuestions` is
open or closed, the open `escalation`, the `refactor` stage, the `review` round, the
`pendingOperation` and the `next` command the state admits — and `M status` prints the same rows, so
the coordinator reads the state from the receipt it already has instead of spending a turn on
`status`.

## Coverage and the goal

`goal.md` is the authority of the run: one `atelier-goal` fenced block closed to `areaScope`,
`forbiddenPaths`, `check` and the contiguous `SC-<n>` success criteria, with non-empty prose outside
it. The session produces it with the user, and the run transcribes what that approval recorded. The
manifest binds the plan to it by two hashes, `approvedPlan.sha256` and `goalSha256`, and the run
document seals the goal text beside `goalSha256`. `plan-dispatch --goal FILE --run-dir DIR` prints
`GOAL_INVALID` when the goal file cannot be read or is not UTF-8, and its task names the sealed plan
path `plan: <run-dir>/staging/plan/plan.md` and asks for the declared paths of every step, for
disjoint ready steps dispatched in one turn and for a final `agent: worker` step that joins and
deletes the declared fragments.

Before any execution, the seat decides whether the steps of the plan cover every success criterion of
the goal: `coverage-decide`, whose one question is `goal-coverage` in the `plan` family, over the two
files `goal.md` and `approved-plan.md`. One call casts one vote, `allow`, `deny` or a `tie`, which
code computes from the two returned probabilities; one vote reaching the threshold settles the
question, two `allow` votes authorize, one `deny` reaching the threshold denies, and two `deny` votes
under the threshold, a split or a tie are a discrepancy for `atelier-master`. A vote under the
threshold opens pass 2, which reformulates the question over the same evidence under the second
budget. A projection that does not fit its budget is `EVIDENCE_TOO_LARGE`, exit `2`, with nothing
mutated and no call paid; `atelier-master` cuts the evidence and repeats the same pass, and the
refusal never opens pass 2.

`decision-resolve --scope coverage --label allow|deny --reason FILE` settles a discrepancy with the
recorded votes. A question a lone readable vote leaves open after pass 2 goes to one `analyst` call,
read-only, writing `<run-dir>/staging/analyst/coverage.json`; `decision-analyst --scope coverage`
seals the rows and defaults to that path. An `Unverified` row seals nothing and returns the question
to `atelier-master` at `resolution`. `allow` seals the coverage bound to the two hashes, `deny` fails
the run with `CONFIRMATION_DENIED` before any baseline, and a plan replaced by new bytes returns the
coverage to `pending` for the new `planSha256`. The question is decided at `initialized` or
`baselined`; once the first step opens it is refused with `INVALID_TRANSITION`.

## Schema 4, workspaces, dependencies and the commit

The run manifest is exactly `schemaVersion` 4. Its `steps` array carries one path document per plan
step, closed to `repo`, `allowedPaths` and `contextPaths`, and its `workspaces` array names the
repositories the run was approved on, one row per declared repository in the shape
[references/commands.md](references/commands.md) publishes; `number`, `action`, `dispatch`, `seam`,
`covers`, `dependsOn` and `verify` are derived by
`init` from the plan's single fenced `atelier-steps` block, and `check` is the goal check. A step
line's `where:` is its declared path list, and the paths it declares are the step's `allowedPaths`:
`init` refuses with `TICKET_INVALID` a manifest whose `allowedPaths` differ from the declared paths of
the step's plan line, so the coordinator's verbatim copy is a check and not a hope;
its optional `agent` is one of the closed set `code-implementer` or `worker`, `code-implementer`
when the slot is absent, and its optional `fragment` is one path inside those declared paths, while
`seam: none` and `tests: none` are admitted only for a `worker` step. The run document
seals `repos: [{name, dir, branch, head}]` beside the `workspaces` list in the same order. `init`
measures each repository it is handed with `--repo DIR` repeated once per declared repository and
refuses a `baseCommit` that is not its measured HEAD with `WORKSPACE_MISMATCH` before any artifact
is written. Schema 3, schema 2 and schema 1 are refused with `SCHEMA_UNSUPPORTED` and no stored
document is migrated. The goal containment of a step is measured in the path space of the step's
repository: a step whose `allowedPaths` leave the goal area or cross a forbidden path, or whose
check differs from the goal check, is `TICKET_OUTSIDE_GOAL` before any artifact exists, and a step
naming a repository the run does not declare is `TICKET_INVALID`. A missing or malformed step block
is `TICKET_INVALID`.

A step opens only once every step its `depends on:` names carries its commit receipt. Ready steps
whose allowed paths are disjoint may open in one attempt and be dispatched in one turn; an
overlapping step is refused with `STEP_OVERLAP`. `implement-start` seals the base head of every
declared repository in `baseHeads`, opens each step on the registered head of its own repository,
and judges overlap inside the repository of the steps, so two steps of different repositories never
overlap; a repository that left its registered head is refused with `WORKSPACE_MISMATCH`.
`implement-start --step N` seals the dispatch and the report path
`<run-dir>/staging/step-<N>/report.md` and prints one compact dispatch block: `run-dir:` on its
first line, the agent that runs the step, and the sealed step line last, every other path relative
to the run directory: the block prints `agent: code-implementer` beside `mode: tdd` and
`seam confirmed:`, and a worker step prints `agent: worker`, the report path, the four report
headings and `- Reached: DONE` and carries no `mode:` row. `atelier-master` hands that
block to the agent it names verbatim and seals the report with `step-close` (the
`--report` flag is optional and another path is `STAGING_PATH_MISMATCH`, exit `2`).

`guard --scope attempt` measures each repository the attempt's sealed steps name against the union
of the paths its sealed steps declare there: one implementation step, or every step of the repair
plan. A change outside those `allowedPaths`, a change touching any `contextPaths` entry and a change
to a goal forbidden path are `DIFF_OUTSIDE_PATHS` naming the repository, whatever directory the
step allows, and the approved check runs once in each repository's own root with one tree identity
sealed per repository. `commit [--step N]` then commits one repository per invocation on its
registered branch with its own receipt, without asking any model, from `guarded`: it re-measures
the sealed tree, commits only paths inside the named step's allowed paths, writes the step action
and request marker into its message, and records one commit receipt per repository of the step; the
rule that holds the step uncommitted while a repository its paths name carries none lives in
[references/sequence.md](references/sequence.md). The mandatory
commit is not an operation: `operation-open --kind commit` no longer exists. Its receipt admits the
dependent step, the refactor stage and the review.

`M step-close [--step N]` runs the three transitions of the end of a step in one invocation: it
seals the report of every step the open attempt holds from its sealed staging path, measures the
guard over the attempt, and commits each repository the sealed steps of the attempt name. It prints
one document `{"receipts": [...]}` that holds the record receipts, the guard receipt and one commit
receipt per repository, each intact as its own command emitted it, and it derives the request id of
every stage from its own (`ID`, `ID/guard`, `ID/commit/<repo>`), so a replay returns every receipt
and writes nothing. A red guard stops it before any commit, with the guard receipt committed and
exit `1`.

## Refactor, review, repair and the direct fix

Between the last commit and the review the run takes its refactor stage once. `refactor-open` seals
`<run-dir>/refactor/`, one `ranges` row per declared repository over each repository's committed
range, and the staged paths under `<run-dir>/staging/refactor/`: `candidates.json`, `plan.md` and
`manifest.json`. A run of one repository keeps `diffSpec` and `baseHead` instead of the rows.
`refactor-decide --pass 1`, which seals the candidate block from
`<run-dir>/staging/refactor/candidates.json`, and `refactor-plan` read those
sealed paths by default, decide the candidate selection under the `refactor` threshold family and
seal the plan; a refactor manifest is read against every declared repository, a refactor step
whose paths leave the plan scope of its own repository is refused with `TICKET_OUTSIDE_GOAL`
naming that repository, and the steps of a refactor plan are sealed as one batch and overlapping
steps are refused with `STEP_OVERLAP` naming the step, while the ready steps of that batch whose
paths are disjoint are dispatched in one turn, one executor per step. An empty candidate block and
a selection that keeps nothing each close the
stage at `guarded`. The stage opens once and before any review round.

The review reads the committed range of each declared repository in at most two passes.
`review-start` is admitted only when every sealed step was committed, the trees are clean and the
refactor stage is closed. It seals `targets`, one row per declared repository under its own output
directory in `<run-dir>/review/`, and prints one compact dispatch block per target — the run
directory once, then `round`, `repo`, `objective` and `out-dir: review/<repo>` — that
`atelier-master` hands to `pablo-code-review` verbatim; a run of one repository keeps the single
objective, `rangeBase`, `head` and `outDir`. Round 1 reads `<baseCommit>..<head>` of its target
and dispatches
`code-reviewer`, `code-qa` and `tests-reviewer` in one turn; a round after a repair whose blocking
round left findings reads only the delta `<previous sealed head>..<head>` and dispatches only
`code-reviewer`, with `review.confirms` holding the findings it must answer. `M review-record --work
DIR [--work DIR ...]` takes one work dir per declared repository, validates each work dir against
its own repository target, and aggregates the items of every repository into one gate, one verdict
and one set of counts; a missing, stale or mismatched gate is `REVIEW_BLOCKED`, never clean.

A gate with a `BLOCK`, `HIGH` or `MEDIUM` item or a verdict other than `PASS` blocks. After the
blocked first pass only, `repair-open` opens the single repair cycle and stages
`<run-dir>/staging/repair/plan.md` and `manifest.json`; `repair-start` seals the repair plan whose
manifest names in `resolvedFindings` exactly the blocking findings the round left. Every repair step
is bounded by the goal area and the union of the sealed plan and the refactor alone, and two repair
steps of one manifest whose paths overlap are refused with `STEP_OVERLAP`; a manifest that widens
past that bound is refused with `TICKET_OUTSIDE_GOAL`. A blocked second pass hands over
to the direct fix: `repair-start` seals `<run-dir>/staging/fix/manifest.json` as the attempt of kind
`fix`, with a `mode: tdd` dispatch whose paths stay inside the union of the sealed plan and the
refactor. Either blocked round refuses with `TICKET_OUTSIDE_GOAL` a manifest that leaves the goal
`areaScope`, crosses a goal `forbiddenPaths` entry or a sealed `contextPaths` entry. `repair-start`
and the manifests it seals refuse a run of several repositories as
[references/refusals.md](references/refusals.md) states. The direct fix is guarded,
committed with `commit` and admitted to `verify`.

`verify` repeats the containment of the committed range of every declared repository against the
paths its own steps declare there, runs the approved check in each repository root reusing that
repository's green check receipt when one covers its committed tree, and produces `verified`; verify
refuses with `FRAGMENT_REMAINS` while a declared documentation fragment survives in the committed
head tree of its repository, naming the paths that survive and leaving the state the run held.
`complete` closes the run from `verified` once every declared repository sits on its registered
branch at its recorded head with a clean tree and every declared `push` and `open-pr` carries an
executed or reconciled receipt.

## The decision seat

Eight thresholds, one per question family, configure the risk policy, beside the two state budgets
and the timeout. `init` freezes them in `<run-dir>/config.json`, so the environment only overrides
them before `init`. The retired single name `ATELIER_DECISION_THRESHOLD` is refused with
`DECISION_INVALID`, naming the eight replacements; the three account variables (`SYSTEMONE_BASE_URL`,
`SYSTEMONE_API_KEY`, `SYSTEMONE_MODEL`) carry no default, and a saved response file needs none of
them. Read [references/configuration.md](references/configuration.md) for every variable and value.

A vote is `allow`, `deny` or `tie`, computed in code from the two probabilities, never from the
choice or confidence the seat returns; a third label in the criteria map is refused before any call.
One question is asked at most twice. Pass 1 sends the frozen projection; a vote under the threshold,
a tie, an unavailable transport or a malformed answer leaves it open for pass 2, which reformulates
the question over the same evidence. The votes aggregate together: one `allow` reaching the
threshold or two `allow` votes authorize; one `deny` reaching the threshold denies; two `deny` under
the threshold, a split and a tie are a discrepancy; a lone readable vote under the threshold after
pass 2 leaves the question for the analyst. `decision-resolve --scope <s> --label allow|deny --reason
FILE` records `atelier-master`'s label with both votes and the reason. `decision-analyst --scope <s>
[--recommendation FILE]` reads the sealed path `<run-dir>/staging/analyst/<scope>.json` in one call;
a row whose `verification` is `Unverified` seals nothing and returns the question to `atelier-master`.
There is no extra analyst round and no human escape. The uninstall of a global package stays outside
the run and is the one place this contract requires a person.

| Retired term | Status |
|---|---|
| `decision-human --scope coverage` | absent; `needsHuman`, `uncertain` and the extra analyst round are out of vocabulary |

## The run directory and staging

`<artifacts-dir>/atelier/<runId>/` holds:

| File | What it is |
|---|---|
| `run.json` | The run document, validated whole on every read, written atomically under `run.lock`. Receipts are monotonic, one per transition. It carries the goal text with `goalSha256`, the `coverageDecision`, the sealed `repos` and `workspaces` lists. |
| `staging/plan/plan.md` | The approved plan bytes the run derives its steps from, bound by `approvedPlan.sha256`; `init --plan` refuses any other path. |
| `request.json` | The run request, the schema-4 manifest the run was approved with. |
| `config.json` | The frozen decision configuration: eight thresholds, the two state budgets and the timeout, captured by `init`. |
| `review/` | The output directory of the review rounds, sealed before each review starts. |
| `staging/` | The sealed agent writes outside the repository: `plan/plan.md`, `step-<N>/report.md`, `refactor/{candidates.json,plan.md,manifest.json}`, `repair/{plan.md,manifest.json}`, `fix/manifest.json`, `analyst/<scope>.json`. |

The transition that opens an artifact seals its path; a file flag defaults to that path and another
path is `STAGING_PATH_MISMATCH`, exit `2`. `init` requires the plan at `staging/plan/plan.md` and
refuses any other `--plan` path with the same code before it reads anything. Nothing of the run
lives inside the target repository. A corrupt document is refused with `STORE_INCONSISTENT` and
never reset, repaired or archived by the script.

Every artifact the coordinator writes is read closed: [references/commands.md](references/commands.md)
publishes the closed key set of each one beside the table `COORDINATOR_ARTIFACTS` of
`atelier_machine.py` that owns them, so a key outside that set is refused.

## Commands

Let `M` be `python3 scripts/atelier_machine.py <run-dir>` and `G` be `python3 scripts/atelier_goal.py`.
The full flag list and the exit-code contract live in [references/commands.md](references/commands.md).

| Command | What it does |
|---|---|
| `G plan-dispatch --goal FILE --run-dir DIR` | Prints the offline dispatch for `code-planner`, naming the sealed plan path and creating its directory; writes no artifact. |
| `M status [--json]` | Reads and validates the document and prints the state projection every write receipt carries as `state`; `--json` returns the whole document. It never writes. |
| `M init --repo DIR [--repo DIR ...] --request FILE --plan FILE --goal FILE` | Validates the plan staged at `staging/plan/plan.md` (any other `--plan` path is `STAGING_PATH_MISMATCH`), the goal, the schema-4 manifest with its `workspaces` list and both hashes, measures every declared repository, derives the steps, checks goal containment in the step's repository, freezes the configuration and writes revision 1. |
| `M coverage-decide --pass 1\|2 [--response-file FILE]` | Records one decision pass over coverage of the approved plan by the goal. |
| `M baseline` | Runs the approved check in every declared repository on the clean base once the coverage seal holds. |
| `M plan-decide --pass 1\|2 [--response-file FILE]` | Closes one pass of the single batch of plan questions. |
| `M implement-start --step N` | Seals step N when its dependencies are committed and its paths are disjoint in its own repository from the open batch, seals `baseHeads`, and prints its dispatch. |
| `M step-close [--step N]` | Seals the report of every step the open attempt holds, measures the guard over the attempt and commits each repository its sealed steps name in one invocation, printing `{"receipts": [...]}` with one receipt per stage and one commit receipt per repository; a red guard stops it before any commit with exit `1` and a replay returns the same receipts writing nothing. |
| `M refactor-open` | Seals the refactor stage once, from `guarded` before any review round, with one `ranges` row per declared repository. |
| `M refactor-decide --pass 1\|2 [--response-file FILE]` | Records one decision pass over the sealed candidate selection. |
| `M refactor-plan [--plan FILE] [--manifest FILE]` | Seals the refactor plan and optional manifest; without a manifest the stage closes and dispatches no step. |
| `M review-start` | Seals `targets`, one objective, head, round and output directory per declared repository, and prints one compact dispatch block per target. |
| `M review-record --work DIR [--work DIR ...]` | Validates freshness against each work directory's own repository target and records one aggregate gate, verdict and counts block; one `--work` per declared repository and a missing or stale gate is never clean. |
| `M repair-open` | Opens the single repair cycle after a blocked first pass and seals its staged paths. |
| `M repair-start [--plan FILE] [--manifest FILE]` | Seals a contained repair plan whose manifest names in `resolvedFindings` every blocking finding the sealed round left, or the direct fix of a blocked second pass from `<run-dir>/staging/fix/manifest.json`. |
| `M verify` | Repeats containment of the committed range of every declared repository and objective verification, reusing each repository's green receipt when it covers its committed tree. |
| `M complete` | Closes the run from `verified` with every declared repository on its registered branch at its recorded head and a clean tree. |
| `M operation-open --kind KIND \| --operation FILE` | Freezes one approved operation and its guard; `KIND` is `delete`, `push`, `rebase`, `global-install` or `open-pr`, never `commit`. |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | Records one decision pass over the frozen operation. |
| `M operation-execute` | Repeats the guard, executes once, reconciles the post-state and records the result. |
| `M decision-resolve --scope plan\|operation\|coverage\|refactor --label allow\|deny --reason FILE` | Records `atelier-master`'s resolution of a discrepancy with both votes and the reason. |
| `M decision-analyst --scope plan\|operation\|coverage\|refactor [--recommendation FILE]` | Seals the analyst rows in one call; defaults to `<run-dir>/staging/analyst/<scope>.json`; `Unverified` returns the question to `atelier-master`. |
| `M pr-body` | Projects the verified ledger into the body of the pull request at the sealed `bodyFile` beside the run: what the change does, the success criteria it covers, its findings and its verdict, and no hash, receipt, `argv`, revision or seat decision. |

Exit codes are part of the contract: `0` for an accepted transition, a read, a body written or an
exact replay; `1` for a domain rejection, which commits a receipt and keeps the state unless the
transition fails the run; `2` for an invalid invocation, an unreadable input, a lock, a revision or
request conflict, an unsupported schema, a corrupt document or a protocol refusal such as
`STAGING_PATH_MISMATCH` or `EVIDENCE_TOO_LARGE`, with no mutation.

## Operations and their guards

Each operation passes its deterministic guard before the first decision pass and again immediately
before executing; if the workspace evidence changed, the authorization is void with
`WORKSPACE_MISMATCH`. The closed vocabulary is `delete`, `push`, `rebase`, `global-install` and
`open-pr`; a commit is not one of them. The exact guards, probes and execution rules are in
[references/operations.md](references/operations.md).

A global uninstall is refused with `TOOL_REFUSED` before any model is consulted, always. A merge to
the trunk is not an operation of this contract: the run ends at a draft pull request. The refusal
of an operation of a run of several repositories lives in
[references/refusals.md](references/refusals.md). After a crash,
the effect is reconciled against an objective probe of the post-state, never repeated blindly, and an
unconfirmed publication does not count as executed.

## What it never does

It does not derive the plan or the first ticket, choose a phase, open a chain of rounds, rewrite a
verdict, or create a worker or a reviewer. It does not approve a goal, edit the bytes of the plan or
write the code of a step. It does not ask a person for a per-step, per-file,
per-option or per-operation confirmation: the approved plan authorizes its edits, the seat
authorizes the irreversible effects, and the `O<n>` options a planner returns are consumed as given.
It does not dispatch before registering the transition that opens the step, does not invoke a
subagent with overrides of model, tools, timeout, thinking, skills or turns, does not run a loop of
subagents inside the script, and does not edit the artifacts it wrote, the validated drafts or the
saved reports. It does not add instructions to a review dispatch written by the script, does not
accept a step without a confirmed TDD seam, does not run git or a destructive operation outside the
operations contract or the guarded `commit`, does not let an endpoint or an agent override a red
guard, does not write run artifacts inside the target repository, and does not write provider or
model identities, credentials, users, hosts or absolute paths into a versioned file.

## Layout

```text
skills/coding/pablo-atelier/
  SKILL.md                 the instructions an agent loads
  README.md                this guide
  references/
    commands.md            every command, its flags and the exit-code contract
    configuration.md       the decision environment, the frozen config.json and what a receipt records
    decision-seat.md       how a vote and its aggregate are decided, atelier-master and the analyst
    operations.md          the closed operation vocabulary, the guard of each kind and the execution rule
    pr-body.md             the contract of the pull request body
    refusals.md            the complete fail-closed table
    sequence.md            the eleven step contracts of a run and its staged paths
  scripts/
    atelier_kernel.py      codes, shapes, parsers of the goal, the request and the step block, guards
    atelier_goal.py        the goal stage before a run exists: the projection of goal.md and the offline dispatch of code-planner
    atelier_decision.py    decision contract, projection and truncation, vote by probability
    atelier_machine.py     run document, transitions, operations, escalation, closure
    atelier_pr_body.py     white-listed projection of the verified ledger, budgets, elision, sanitization
```

The five scripts are siblings and import each other as siblings: the skill is portable as one
directory, with no package and no third dependency. The tests live under `tests/atelier/` and run
with the repository's pytest suite, selected by path or `-k`; their fixtures are under
`tests/fixtures/pablo-atelier/`. Nothing in them reaches the network: the endpoint is covered with
saved responses.
