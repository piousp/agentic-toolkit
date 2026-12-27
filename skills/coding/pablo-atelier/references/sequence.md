# The sequence of a run

`M` stands for `python3 scripts/atelier_machine.py <run-dir>` and `G` for
`python3 scripts/atelier_goal.py`, as in SKILL.md. Every writer command also takes
`--request-id ID --expected-revision N`; `init` starts from revision `0`, and each later
command takes the revision its previous receipt printed. A repeated request id with the
same payload returns the receipt it already has and writes nothing.

The receipt every transition prints carries `state`: the projection of the run state the command
reached, the same projection `M status` prints as one row per field. A coordinator reads it there
and pays no `status` turn of its own.

The full command list and the exit-code contract live in
[commands.md](commands.md). The rejection table lives in [refusals.md](refusals.md).

## Sealed staging paths

Agent writes outside the repository go to `<run-dir>/staging/`, never into the target
repository:

| Artifact | Sealed path |
|---|---|
| approved plan | `<run-dir>/staging/plan/plan.md` |
| implementation report of step N | `<run-dir>/staging/step-<N>/report.md` |
| refactor candidates, plan and manifest | `<run-dir>/staging/refactor/candidates.json`, `plan.md`, `manifest.json` |
| repair plan and manifest | `<run-dir>/staging/repair/plan.md`, `manifest.json` |
| direct-fix manifest | `<run-dir>/staging/fix/manifest.json` |
| analyst rows for one scope | `<run-dir>/staging/analyst/<scope>.json` |

The transition that opens an artifact seals its path. The file flag of its command is
optional and defaults to that sealed path; a flag that names another path is refused with
`STAGING_PATH_MISMATCH`, exit `2`, and nothing is mutated. `init` is the exception: its
`--plan` is required and only `<run-dir>/staging/plan/plan.md`, the path the planner
dispatch names, is accepted.

### 1. Preconditions

Read the run's authority in SKILL.md, the goal, the plan the run's coordinator approved and
the manifest it composed. The run needs a regular pi session, in which `atelier-master`
conducts the run and the session produces the goal with the user, a run branch of its own,
the two dependent skills and the three agents installed. The numeric decision values (one
threshold per family, the two state budgets and the timeout) are optional: `init` freezes
the code defaults when the environment names none. The three account names carry no
default, so a run that declares plan questions or an operation still needs them before the
decision command, and a saved response in `--response-file` needs none of them. Read
[configuration.md](configuration.md) before setting any value.

`atelier-master` declares no uniform `thinking` in its frontmatter:
`agents/general/atelier-master/AGENT.md` publishes a task → thinking table with one row per task
class of a run — state reading and script runs, plan approval, dispatch, decision settlement and the
report — and each row carries one level of the closed set `off`, `minimal`, `low`, `medium`,
`high`, `xhigh` and `max`, never one level for every task. The launcher applies the level of the
task it hands the agent, per dispatch, and no dispatch overrides the thinking of the agent it
dispatches.

The closed options the planners return are consumed as given: the `O<n>` options a plan
carries arrive resolved on their recommendation, the run asks nothing about them, and it
seals the plan whole as the bytes it hashed. When `atelier-master` wants another option it
returns the goal through `plan-dispatch`, and the new bytes are another plan that the
coverage of the run decides again.

The goal is the authority of the run, and the session produces it with the user before any
run exists: `goal.md` is a UTF-8 document of at most 128 KiB carrying non-empty prose
outside exactly one fenced block whose info string is `atelier-goal`; the block is a JSON object
closed to `areaScope`, `forbiddenPaths`, `check` and `successCriteria`, the criteria are contiguous
from `SC-1` and each one carries its observation. Any missing, duplicated, unknown or
malformed element is `GOAL_INVALID` before a run exists. `G plan-dispatch --goal FILE --run-dir DIR`
prints the task `code-planner` receives, creating the sealed plan directory it names and writing no
artifact; the task carries the line
`plan: <run-dir>/staging/plan/plan.md`, the only path the plan may be written to, and an unreadable
or non-UTF-8 goal is refused with `GOAL_INVALID` in the error document. The task asks for the
declared paths of every step, for disjoint ready steps dispatched in one turn and for a final
`agent: worker` step that joins and deletes the declared fragments.

The manifest is the request the run was approved with, at `schemaVersion` exactly `4`:

- `runId`;
- `approvedPlan`, with the SHA-256 of the plan and `goalSha256`;
- `steps`, one path document per step of the plan, each closed to `repo`, `allowedPaths`
  and `contextPaths`; `number`, `action`, `dispatch`, `seam`, `covers`, `dependsOn` and
  `verify` are derived from the plan, never written in the manifest;
- `workspaces`: the non-empty list of the repositories the run was approved on, one row per
  declared repository in the shape [commands.md](commands.md) publishes, each naming a
  repository the run measures and the branch it carries;
- the predeclared `planQuestions` and the approved `operations`.

The run document seals `repos: [{name, dir, branch, head}]` beside the `workspaces` list
in the same order, and a run of one repository declares one workspaces entry. Schema `3`,
schema `2` and schema `1` are refused with `SCHEMA_UNSUPPORTED`, and no stored document
is migrated. A run request that opens a run refuses a `resolvedFindings` field with
`TICKET_INVALID`, an empty array included; the findings a repair resolves are declared in
the manifest `repair-start` seals. The plan handed to `init` must carry
exactly one fenced block whose info string is `atelier-steps`, one line per step in this
grammar:

```text
N. <action> — where: <path[:line]>[, <path[:line]>…] — covers: <C> — depends on: <M[,M]|none> — seam: <seam|none> — tests: <T1,T2|none> [— fragment: <path>] [— agent: code-implementer|worker] → verify: <check>
```

Lines are numbered `1..N` in order and `depends on:` names only earlier steps. A line's `where:`
is the step's declared path list, one repository path per entry with a `:digits` suffix stripped
and every path checked as a repository path; its optional `fragment:` is one path inside those
declared paths, and its optional `agent:` is one of the closed set `code-implementer` or `worker`,
`code-implementer` when the slot is absent. `seam: none` and `tests: none` are refused unless the
step declares `agent: worker`, because no other step can be dispatched without them. `init`
derives from that block: `number`, `action`, `dispatch`, `seam`, `covers` (the goal criterion id
the step line declares), `dependsOn` (the DAG), `verify`, and `check` equal to the goal `check` in
`argv`, `cwd` and `timeoutMs`, so the pull request body names the requirement each step covers
without re-parsing the plan text. A
missing or malformed block, an unknown path field or a step count mismatch is
`TICKET_INVALID`. The run document seals the goal text beside `goalSha256`. A step's
`allowedPaths` are the paths its plan line declares, compared as a set after the trailing
separator is dropped: a manifest that names a path its line does not declare, or that leaves
one out, is `TICKET_INVALID` naming the step and the paths that differ, before any run
artifact exists, and the ticket the step carries is the declared list. Those
`allowedPaths` must stay inside the goal `areaScope` and out of its `forbiddenPaths`; a
path under a forbidden path or containing one crosses it. The containment of a step is
measured in the path space of the step's own repository, named by its `repo` field, and a
step that leaves it is `TICKET_OUTSIDE_GOAL` with the reason, before any run artifact
exists. The plan file must hash to the SHA-256 the manifest declares, the goal file to its
`goalSha256`, and each repository's registered branch must be the one it is on.

### 2. init

```bash
python3 scripts/atelier_machine.py <run-dir> init --repo DIR [--repo DIR ...] --request FILE --plan FILE --goal FILE \
  --request-id ID --expected-revision 0
```

`--repo DIR` is repeated once per declared repository: `init` measures each repository and
refuses the same repository measured twice with `TICKET_INVALID`. `init` accepts only the plan
staged at `<run-dir>/staging/plan/plan.md`, the path the planner dispatch named: `--plan` naming
any other path is `STAGING_PATH_MISMATCH`, exit `2`, before anything is read, and a `--plan` is
required. It reads the goal
and the plan first and hashes both, derives the sealed steps from the plan bytes in the
path space of the step's repository, runs the goal containment of every step, and refuses
the run before any artifact exists when the manifest, the plan, the goal or either hash is
off. A workspace `baseCommit` that is not the measured HEAD of its repository is
`WORKSPACE_MISMATCH` before any artifact exists, naming the repository. It then seals the
measured `repos` list, the `workspaces` list in the order the request declared them,
revision 1, and freezes the decision configuration in `<run-dir>/config.json`
unconditionally, as [configuration.md](configuration.md) states. The run directory must
exist before `init`.

### 3. The coverage of the approved plan by the goal, and the baseline

Before any execution, the seat authorizes the goal through the coverage decision:
`M coverage-decide --pass 1`, with `--response-file FILE` reading a saved answer. The
question is written by code: its id is `goal-coverage`, its threshold family is `plan`, it
lists every `SC-<n>: <observation>`, and its votes are `allow` and `deny`. The projection
carries two files, `goal.md` and `approved-plan.md`.

One call casts one vote, `allow`, `deny` or a tie, which code computes from the two
probabilities. A vote reaching or exceeding the threshold settles the question; two
`allow` votes authorize and two `deny` votes under the threshold, a split and a tie are a
discrepancy for `atelier-master`. A vote under the threshold leaves the question open and
`pass 2` opens with `escalation.stage` at `pass-2`: pass 2 reformulates the question over
the same evidence, naming the vote pass 1 cast, under the frozen second budget. A
projection that does not fit its budget is `EVIDENCE_TOO_LARGE`, exit `2`, with nothing
mutated and no call paid; `atelier-master` cuts the evidence and repeats the same pass. It
never opens pass 2.

A discrepancy left after the votes is recorded with `DECISION_PENDING`, the receipt
committed and `escalation.stage` at `resolution`; `atelier-master` settles it with
`M decision-resolve --scope coverage --label allow|deny --reason FILE`, which records
both votes and the reason. A question a lone readable vote under the threshold leaves
open after pass 2 goes to the analyst once: `M decision-analyst --scope coverage
[--recommendation FILE]` reads `<run-dir>/staging/analyst/coverage.json` when the flag is
absent. A row whose `verification` is `Unverified` seals nothing and returns the question
to `atelier-master` with `DECISION_PENDING` at `resolution`, where `decision-resolve`
takes it. An analyst row is one call; there is no extra round.

`allow` records the coverage allowed, with the receipt it references, bound to
`goalSha256` and `planSha256`; the run keeps its state. `deny` fails the run with
`CONFIRMATION_DENIED` before any baseline and before any check. A plan replaced by new
bytes returns the coverage to `pending` for the new `planSha256`: the authorization of one
plan never carries over to another. The coverage question is decided at the state the run
is in, `initialized` or `baselined`; once the first step opens it is refused with
`INVALID_TRANSITION`.

`baseline` and `implement-start` each require that seal. `M baseline` runs the approved
check once in every declared repository, in that repository's root, and records one guard
entry per repository naming it. A red baseline in any repository stops the run with
`BASELINE_FAILED` before any implementation and leaves the run initialized: report the
code, correct the environment and run it again. [DO NOT] implement on a red base.

### 4. The batch of plan questions

When the manifest declares `planQuestions`, close the single batch before
`implement-start`: `M plan-decide --pass 1`. One call carries every question;
`--response-file FILE` reads a saved answer instead of calling the endpoint. A plan answer
may only choose paths inside the goal `areaScope` that the step does not declare as
`contextPaths`, and it never widens the check. Pass 2, `decision-resolve` and
`decision-analyst` work as for the coverage question, with the same stages: `pass-2` when
pass 1 leaves a question open, `resolution` for a discrepancy or an `Unverified` row, and
`analyst` once for a lone vote still under the threshold. `implement-start` refuses a run
whose batch is still open with `DECISION_PENDING`.

### 5. Implementation of the sealed steps

`M implement-start --step N` seals the N-th derived step, sealing in its record the `agent` and the
`fragment` its line declares, and prints one compact dispatch
block: the line `run-dir: <absolute run dir>` once, then the agent, `mode: tdd`,
`seam confirmed: <seam>`, `report: staging/step-<N>/report.md` and the sealed step line last,
byte-identical to the step of the plan and hashing to the sealed `dispatchSha256`. An
`agent: worker` step prints `agent: worker` and the report path, drops the `mode:` and
`seam confirmed:` rows and carries the sealed report template — the four report headings and
`- Reached: DONE`.
The steps open by their dependencies: step N opens only once every step its `dependsOn`
declares already carries its commit receipt. `implement-start` seals in the attempt the
base head of every declared repository as `baseHeads`, opens each step on the registered
head of its own repository, and refuses a repository that left that head with
`WORKSPACE_MISMATCH`. A batch of ready steps whose `allowedPaths` are disjoint may open
in the same attempt; `atelier-master` opens each one with `implement-start` and dispatches
all of their dispatches in one turn. A step whose allowed paths overlap a step already
sealed in the attempt in the same repository is refused with `STEP_OVERLAP`: overlap is
judged inside the repository of the steps, so two steps of different repositories never
overlap. A step
already opened, already committed or not admitted by its dependencies is refused with
`INVALID_TRANSITION`. Steps run without worktrees; the guard and the commit stay
serialized by the run lock.

Hand each printed block to `code-implementer` verbatim: it carries the mode, the seam it
confirms and the staged report path, relative to the run directory the first line names.
Dispatch one step per block and pass no other override. Keep the report at the sealed path
and seal it with the close: `M step-close` reads the report from the sealed staging path
alone, and a report anywhere else is never read. A closed report carries the
sections `State and evidence`, `Changed files`, `Flags and open questions` and `Not
verified`, in that order, and one line stating the state it reached, `- Reached: DONE`.
The script seals the report and never runs the agent again.

The steps of a refactor plan are dispatched from the manifest that
`M refactor-plan --plan FILE --manifest FILE` sealed, never from prose: every step is a
dispatch in `mode: refactor`, handed to `code-implementer` with `mode: refactor` and one
line confirming its seam as `seam confirmed: <seam>`; the single attempt of kind
`refactor` carries every step the refactor plan sealed, and the ready steps of that batch whose
paths are disjoint are dispatched in one turn, one executor per step. Two refactor steps of
that batch whose paths overlap are refused with `STEP_OVERLAP` naming the step, so one batch
takes disjoint steps only. A refactor plan that dispatches
no step closes the stage with only its `planSha256` sealed and no attempt.

### 6. Guards

`M step-close` measures the guard of the open attempt: the diff, the paths it touches and the
approved check. It measures each repository the attempt's sealed steps name against the
union of the paths its sealed steps declare there: an implementation attempt seals one or
more steps and a repair attempt seals every step of its repair plan, so the paths of one
repository are the `allowedPaths` and the `contextPaths` of every sealed step of the
attempt that names that repository, never one step's ticket. A change outside those
`allowedPaths`, a change touching any of those `contextPaths` entries, and a change to a
path the goal forbids in the step's repository, whatever directory the step allows, is
`DIFF_OUTSIDE_PATHS` naming the repository. The guard runs the approved check once in
each repository's own root and seals one tree identity per repository. That refusal, an
empty attempt, a binary or damaged diff, a moved workspace identity and a failed check
stop the run there. Correct the tree and take the guard again.

### 7. The mandatory commit

Every review reads a committed range and every step closes before its dependents open, so
the run commits after the guard of each sealed step without asking any model:

```bash
M step-close --request-id C-1 --expected-revision N
```

The commit stage of the close runs from `guarded` on the tree the guard sealed and
re-measures it. It commits each repository the sealed steps name on that repository's
registered branch with its own receipt naming the repository, the paths and the head. An
implementation attempt that seals several steps takes one commit and one commit receipt per
step and repository, under `ID/commit/<repo>/step/<n>`; a repair, refactor or direct-fix
attempt carries every measured path of the attempt in one commit per repository, under
`ID/commit/<repo>`. The command
commits only paths inside the named step's `allowedPaths` and writes the message from the
step action with the request id as the bracketed marker its subject ends with. A step
counts as committed only when every repository its paths name carries a receipt, so
`refactor-open` and the dependent steps wait while one repository of the step carries
none. It is not an operation: no question, no decision pass and no `operation-open`,
`operation-decide` or `operation-execute` is run for it. A commit receipt is what admits
the next dependent step, the refactor stage and the review.

The three transitions of the end of a step run in one invocation:

```bash
M step-close [--step N] --request-id C-1 --expected-revision N
```

`M step-close [--step N]` seals the report of every step the open attempt holds from its
sealed staging path, measures the guard over the attempt and commits each repository the
sealed steps of the attempt name, printing one document `{"receipts": [...]}` that holds
the record receipts, the guard receipt and one commit receipt per repository, each intact
as its own command emitted it. It derives the request id of every stage from its own —
the report of the first step under `ID`, the report of every further step of the attempt
under `ID/step/<n>`, the guard under `ID/guard` and each commit under `ID/commit/<repo>`
— so a replay returns every receipt and writes nothing, resolution of the request id
coming before the revision in each stage. `--step N` names a step the open attempt seals
and any other number is `INVALID_TRANSITION`; without the flag the close covers every
step the attempt holds. A red guard stops the close before any commit: the record and the
rejected guard receipt are committed, no commit receipt is written, HEAD of every
repository stays where it was and the command exits `1`. `implement-record`, `guard` and
`commit` are the half-steps the close folds and are no longer commands: an invocation of any
of them exits `2` and mutates nothing. A close that stopped at its commit runs again over
the same attempt and commits it.

### 8. Review

The run refactors once before it reviews, between the commit of the last sealed step and
`review-start`: `M refactor-open` opens the stage from `guarded` after every sealed step
is committed, seals its directory `<run-dir>/refactor/`, the committed range of every
declared repository as one `ranges` row per repository, and the staged paths
`<run-dir>/staging/refactor/candidates.json`, `plan.md` and `manifest.json`. A run of one
repository keeps `diffSpec` and `baseHead` instead of the `ranges` rows. The cycle that runs in that directory is the one `pablo-refactor` owns,
and the machine seals only what it is handed: `M refactor-decide --pass 1` seals the
candidate block from `<run-dir>/staging/refactor/candidates.json` before it asks, and the
block is read from that sealed path alone; `M refactor-decide --pass 1|2
[--response-file FILE]` records one pass of the decision seat over that block, one
`allow`/`deny` question per sealed candidate row in the `refactor` threshold family, and
writes the partition the labels spell to `<run-dir>/refactor/refactor-selection.json`;
`M refactor-plan [--plan FILE] [--manifest FILE]` seals the plan of the stage once the
selection is closed; a refactor manifest is read against every declared repository, so a
manifest that omits one is `TICKET_INVALID` naming it, and a refactor step whose paths
leave the plan scope of its own repository is refused with `TICKET_OUTSIDE_GOAL` naming
that repository. An empty candidate block and a selection that keeps nothing each
close the stage with `status: "empty"` and admit the review at once. The stage opens once
per run and never after a repair: `review-start` refuses a run whose refactor stage is
still open, and `refactor-open` refuses any run that is not `guarded`, that already sealed
the stage, or that sealed a review round already.

`M review-start` seals the round, the committed head and the objective of the next
review per declared repository as one `targets` row per repository under
`<run-dir>/review/<repo>/`, registers the sealed output directory
`<run-dir>/review/`, and prints one compact dispatch block per target with `run-dir` on its
first line, then `round`, `repo`, `objective` and `out-dir: review/<repo>`; it seals the same
blocks as `review.dispatch`. Hand each block to `skill:pablo-code-review` verbatim. A run of
one repository keeps the single objective, `rangeBase`,
`head` and `outDir`. It is admitted from `guarded` only when every sealed step of the plan
was opened and committed, the trees are clean, and the refactor stage of the run is
closed. The run reviews the committed range of every declared repository in at most two
passes. Round 1 reads the whole approved range, `<baseCommit>..<head>` of its target, and
confirms nothing: `review.rangeBase` is the approved base, `review.confirms` is `[]` and no
confirm input is written. A round after a repair whose blocking round left findings reads
only the delta `<previous sealed head>..<head>` and `review.confirms` holds the findings
the round that blocked left, as `{round, id, severity, location, title}` rows, written at
`<run-dir>/review/confirm-r<k>.json`. A round after a repair whose blocking round left no
finding to confirm reads the whole approved range `<baseCommit>..<head>` and confirms
nothing.

Run `skill:pablo-code-review` in mode `code-review` exactly, in this order:

1. read back `review.outDir`, `review.objective`, `review.round` and `review.confirms`
   with `M status --json`;
2. `prepare` with `--out-dir <review.outDir>` and the sealed objective as the target, plus
   `--confirm` with the confirm input of the round when `review.confirms` is not empty;
3. round 1 dispatches the three reviewers in one turn, `code-reviewer`, `code-qa` and
   `tests-reviewer`, from the three dispatch files; a later delta round dispatches only
   `code-reviewer` from its single dispatch file, in one turn;
4. the validated drafts the round asks to save;
5. `collect`;
6. the merge it needs;
7. `finalize`, with the judgment file `confirm.json` of that skill answering every finding
   the round was asked to confirm;
8. `findings`.

`M review-record --work DIR [--work DIR ...]` takes one work directory per declared
repository and seals the gate over a fresh round: each work directory is validated
against its own repository target, sits inside the sealed output directory, and its
manifest must name the sealed objective and head of that target, its diff must be the diff
of that sealed range as the repository holds it now, its `items.json` must be readable,
and `items.json.confirmations` must carry exactly one row per finding the sealed round
was asked to confirm. The command aggregates the items of every declared repository into
one gate, one verdict and one set of counts; a run of one takes one `--work` and keeps
one work directory. A missing, stale or mismatched gate is
`REVIEW_BLOCKED`, never clean, and so is a round whose `confirmations` leaves a finding
unanswered, answers a finding it was not asked about or carries a malformed row. A clean
gate moves the run to `review-clean`. The record seals in `review.findings` the blocking
findings the round leaves, as `{round, id, severity, location, title}` rows, and a clean
round leaves `[]`. A confirmation the round answered `open` blocks the gate like any
blocking item, with the guard entry `confirmation-r<round>-<id>` failed, and that finding
is carried into `review.findings` with the round that left it.

### 9. Repair

A gate carrying a `BLOCK`, `HIGH` or `MEDIUM` item, or a verdict other than `PASS`, blocks.
The run reviews in at most two passes and opens one repair cycle, after the blocked first
pass only. Then, in this order:

1. `M repair-open` opens the single cycle and seals the staged paths
   `<run-dir>/staging/repair/plan.md` and `manifest.json`. A second cycle is refused with
   `ATTEMPT_BUDGET_EXHAUSTED`, and a cycle for any round other than the first pass with
   `INVALID_TRANSITION`.
2. Dispatch `code-planner` with the mechanical findings report of the round and the frozen
   scope, and let it write one repair plan and its manifest to the sealed staging paths.
3. `M repair-start [--plan FILE] [--manifest FILE]` seals that plan and its manifest
   before any step of it runs; the flags default to the sealed paths. The manifest has the
   run's schema-4 request shape, names the same `runId`, declares a `tdd` dispatch, names
   in `resolvedFindings` the blocking findings of the round that blocked as `{round, id}`
   rows and keeps every path inside the goal area and the union of the sealed plan and the
   refactor, and off the `contextPaths` of both. A repair step is bounded by that area and
   union alone, whatever number it carries, and two repair steps whose paths overlap are
   refused with `STEP_OVERLAP` naming the step. `repair-start` and the manifest it seals
   refuse a run of several repositories as [refusals.md](refusals.md) states. Those findings
   are the rows `review.findings` holds, a confirmation the round answered `open` included,
   each with the round that left it. A manifest that does not name exactly those findings
   is refused with `TICKET_INVALID`, and one that widens past that bound is refused with
   `TICKET_OUTSIDE_GOAL` and the paths that left it.
4. Dispatch `code-implementer` once per sealed step, confirming only that step's seam: every
   ready repair step whose paths are disjoint is dispatched in one turn, one executor per step.
5. Stage exactly one closed report per sealed step at `<run-dir>/staging/repair/reports/`,
   where the close reads it.
6. Take `M step-close` and a fresh review again: a round after a
   repair whose blocking round left findings reads only the delta
   `<previous head>..<head>` and must answer those findings; a round whose blocking round
   left none reads the whole approved range and confirms nothing.

After the single repair cycle a gate that still blocks records the round at
`review-recorded`, the run keeps the rows it sealed at `review.findings`, and the repair
cycle is spent: [DO NOT] open a second cycle, a second plan or a third review pass. A
blocked second pass hands over to the direct fix: `M repair-start [--manifest FILE]` seals
the closed manifest staged at `<run-dir>/staging/fix/manifest.json` as the attempt of kind
`fix` number `1`, from `review-recorded` with the blocked second pass only. Its
`resolvedFindings` names exactly the blocking findings that round left, as `{round, id}`
rows, its dispatch is a `mode: tdd` dispatch, and its `allowedPaths` stay inside the union
of the sealed plan and the refactor, inside the goal `areaScope`, off the `forbiddenPaths`
and off every sealed `contextPaths`, with the goal `check`: a manifest that breaks either
is refused with `TICKET_INVALID` or `TICKET_OUTSIDE_GOAL` before any step of it is
dispatched. Hand the sealed dispatch to `code-implementer` once, take `M step-close`
from `fix-dispatched`, and `M verify` then admits the `guarded` run
whose direct fix carries its commit receipt beside the blocked second pass; `M complete`
closes it from `verified`.

### 10. Verify and close

`M verify` repeats the containment of the complete committed range of every declared
repository and the objective verification, and produces the `verified` verdict. Each
repository's committed range is measured against the union of the `allowedPaths` and
`contextPaths` of every sealed step that names it, never against one step's ticket, and a
committed path the goal forbids is `DIFF_OUTSIDE_PATHS` naming the repository. `verify`
runs the approved check once in every declared repository, in that repository's root, and
reuses that repository's green check receipt when one covers its committed tree;
otherwise it runs the check fresh. A declared documentation fragment that survives in the
committed head tree of its repository refuses the verification with `FRAGMENT_REMAINS`,
naming the surviving paths and leaving the state the run held, and the fragments the check
holds are those the sealed steps of the approved plan, of every sealed attempt and of the
open attempt declare. `M complete` then closes the run from `verified` with
every declared repository on its registered branch at its recorded head and a clean tree,
with `code: null`. A run that publishes nothing ends here. A run whose manifest declared a publication operation closes
only after every declared `push` and `open-pr` carries an executed or reconciled receipt;
`complete` refuses with `INVALID_TRANSITION` while one is pending.

### 11. Publication

The approved operations that publish are `push` and `open-pr`, each opened, decided and
executed through the operation contract, the push before the pull request that needs it.
The refusal of an operation of a run of several repositories lives in [refusals.md](refusals.md).
Push publishes the registered branch and nothing else; the draft pull request opens from
that branch against the single local branch that carries the registered base commit. A
discrepancy of the operation is resolved with `M decision-resolve --scope operation`, and
a question a lone vote leaves open goes to `analyst` once; an `Unverified` row returns it
to `atelier-master`. The run closes `completed` with the `verified` verdict when the pull
request is recorded. A run whose manifest approved neither operation closes with
`complete`.

Before the pull request is opened, `M pr-body` writes the body that operation will
publish: a projection of the verified ledger, never prose written by a model. Read
[pr-body.md](pr-body.md) for its preconditions, sections, budgets and refusals.
