# The sequence of a run

`M` and `G` are the two command entry points [commands.md](commands.md) defines. Read [commands.md](commands.md) before invoking a command for its flags, the state every receipt carries and the exit-code contract, and read [refusals.md](refusals.md) when a refusal code arrives. Read [decision-seat.md](decision-seat.md) before a
decision command or receipt, and [operations.md](operations.md) before `operation-open`, `operation-decide` or `operation-execute`.

## Sealed staging paths

The reporting agents write their reports into the `reports/` directory of their own session's artifact directory, never into the target repository, and answer with the report path alone. The executor report and the fix manifest keep a sealed staging path under `<run-dir>/staging/`:

| Artifact | Sealed path |
|---|---|
| implementation report of step N | `<run-dir>/staging/step-<N>/report.md` |
| certificate of step N | `<run-dir>/staging/step-<N>/certificate.json` |
| report of a repair step | `<run-dir>/staging/repair/reports/` |
| certificate of a repair step | `<run-dir>/staging/repair/certificates/step-<N>.json` |
| direct-fix manifest | `<run-dir>/staging/fix/manifest.json` |
| certificate of a direct-fix step | `<run-dir>/staging/fix/certificates/step-<N>.json` |

The transition that opens a step or a direct fix seals that path, and an executor report or a fix manifest at any other path is refused with `STAGING_PATH_MISMATCH`, exit `2`, and nothing is mutated. A certificate is read from its sealed path alone, and a step whose certificate is not there is `CERTIFICATE_MISSING`. Every planner artifact (the approved plan, the repair plan and its manifest, the refactor candidate block, plan and manifest, and the analyst rows) travels as the path the agent returned, passed to the command that seals it: `init --plan`, `repair-start --plan` and `--manifest`, `refactor-decide --pass 1 --candidates`, `refactor-plan --plan` and `--manifest`, and `decision-analyst --recommendation`. Those flags are required and read the file at the path they name in place, with no copy. `M refactor-open` records the names `<run-dir>/staging/refactor/candidates.json`, `plan.md` and `manifest.json` in the stage it seals, and `M repair-open` records `<run-dir>/staging/repair/plan.md` and `manifest.json` in the review it seals; no sealing flag falls back to those recorded names.

### 0. The goal document

The run resolves `<artifacts-dir>` with the `--create` run of the `find-pi-session` script before the analyst dispatch and writes the two documents at `<artifacts-dir>/goal.md` and `<artifacts-dir>/decisions.md`.
Before `init`, `atelier-master` makes one `analyst` dispatch over the ticket text and the declared repositories and derives `goal.md` and `decisions.md` from that one report. Every row of the report is labelled `Verified`, `Inferred` or `Unverified` and carries its `path:line` evidence.
The goal document derives from the rows of that one report alone: stage 0 dispatches no second `analyst` and asks no user approval, an `Unverified` row of the report lands in the `Unverified` list of `goal.md` with the option the goal fixes, and
`G plan-dispatch --goal FILE` validates the goal document before `init`, refusing a defect with `GOAL_INVALID`.
The run writes the prose of `goal.md` in this shape: the heading `# Goal`, the line `Goal: <one sentence>`, the line `Original prompt: <the ticket text>`, and the lists `Decisions:`, `Assumptions:` and `Unverified:`, each list `- none` when empty.
One item per row: the `Decisions:` list of `goal.md` names each decision as `- D<n>: <decision>`, and `decisions.md` carries one `- D<n>: <decision>; rejected: <alternative>; reason: <reason>` row per decision, with the same `D<n>` identifiers in both.

### 1. Preconditions

Read the run's authority in [../SKILL.md](../SKILL.md), the entry ticket the user names, the goal document the run writes from it in stage 0, the plan the run's coordinator approved and the manifest it composed. The run needs a regular pi session, in which `atelier-master` conducts the run and writes the goal document from the entry ticket in stage 0, a run branch of its own, the two dependent skills and the three agents installed.
Read [configuration.md](configuration.md) before setting any decision value or account value: `init` freezes the defaults in `<run-dir>/config.json` when the environment names none, and a saved response in `--response-file` needs no account value.

The closed options the planners return are consumed as given: the `O<n>` options a plan carries arrive resolved on their recommendation, the run asks nothing about them, and it seals the plan whole as the bytes it hashed. When `atelier-master` wants another option it returns the goal through `plan-dispatch`, and the new bytes
are another plan that the coverage of the run decides again.

`atelier-master` declares no uniform `thinking` in its frontmatter: `agents/general/atelier-master/AGENT.md` publishes a task → thinking table with one row per task class of a run (state reading and script runs, plan approval, dispatch, decision settlement and the report), and each row carries one level of the closed set `off`,
`minimal`, `low`, `medium`, `high`, `xhigh` and `max`, never one level for every task. The launcher applies the level of the task it hands the agent, per dispatch, and no dispatch overrides the thinking of the agent it dispatches.

The entry of a run is a ticket the user names — any text from any tracker or a note, not necessarily an issue, with no tracker, field or markup required — and the atelier reads no ticket and no tracker: the ticket is not an artifact of the run, and the document the atelier reads is the goal document the run writes from it in stage 0 to `<artifacts-dir>/goal.md`, the one format `parse_goal` reads. The goal is the authority of the run, and the run writes it in stage 0: `goal.md` is a UTF-8 document of at most 128 KiB carrying non-empty prose outside exactly one fenced block whose info string is `atelier-goal`; the block is a JSON object closed to `areaScope`, `forbiddenPaths`, `check`, `checks` and
`successCriteria`, and [commands.md](commands.md) publishes the shape of that block and of one check. The criteria are contiguous from `SC-1` and each one carries its observation. The rows of the block are the authority over the prose, the block is closed to those five keys in that order, and no tracker, ticket format or `docs/` guide is required or read. A ticket need not carry acceptance criteria: the run derives the `SC-<n>` rows from the ticket and completes what the ticket leaves open by the rows of the analyst report; init seals `goalSha256`, and from init on the run never edits the sealed goal. A goal declares the universal `check`, the `checks` map of one check per repository name, or both, and every check carries its `argv`, its `cwd` `.` and its `timeoutMs`; a goal that declares neither is `GOAL_INVALID`, and a `checks` key that is not a repository name or a row that is not a check is `GOAL_INVALID` naming the key. The pair of them settles one check per repository: each declared repository resolves one effective check, where its own row of `checks` wins over the universal `check`, so a declared repository the goal leaves without one is `GOAL_INVALID` naming the repository, before any artifact exists. Any missing, duplicated, unknown or malformed element is `GOAL_INVALID` before a run exists. `G plan-dispatch --goal FILE` prints the task `code-planner` receives, creating no directory and writing
no artifact; the task carries no `plan:` line and the line `validate: python3 <abs path of atelier_goal.py> plan-validate --plan` naming the validator the agent completes by appending its report path, the line `check: <argv> (cwd ., timeoutMs N)` when the goal declares a universal check, the line `checks: <repo> <argv> (cwd ., timeoutMs N)` listing every row of its map, and an unreadable or non-UTF-8 goal is refused with `GOAL_INVALID` in the error document. The task asks for the declared paths of every step, for disjoint ready steps dispatched in one turn and for a final
`agent: worker` step that joins and deletes the declared fragments.

The run manifest is exactly `schemaVersion` 4: `runId`; `approvedPlan`, with the SHA-256 of the plan and `goalSha256`; `steps`, one path document per step of the plan, each closed to `repo`, `allowedPaths` and `contextPaths`, with `number`, `action`, `dispatch`, `seam`, `covers`, `dependsOn` and `verify` derived from the plan
and never written in the manifest; `workspaces`, the non-empty list of the repositories the run was approved on, one row per declared repository in the shape [commands.md](commands.md) publishes, each naming a repository the run measures and the branch it carries; and the predeclared `planQuestions` and approved `operations`. A
step line's declared path list is its `allowedPaths`: `init` refuses with `TICKET_INVALID` a manifest whose `allowedPaths` differ from the declared paths of the step's plan line; its optional `agent` is `code-implementer` or `worker`, and its optional `fragment` is one path inside those declared paths. The run document seals
`repos: [{name, dir, branch, head}]` beside the `workspaces` list in the same order, and a run of one repository declares one workspaces entry. The manifest schema is exactly `4`; any other schema is refused with `SCHEMA_UNSUPPORTED`, and no stored document is migrated. A run request that opens a run refuses a `resolvedFindings`
field with `TICKET_INVALID`, an empty array included; the findings a repair resolves are declared in the manifest `repair-start` seals.

The plan handed to `init` must carry exactly one fenced block whose info string is `atelier-steps`, one line per step in this grammar:

```text
N. <action> — where: <path[:line]>[, <path[:line]>…] — covers: <C> — depends on: <M[,M]|none> — seam: <seam|none> — tests: <T1,T2|none> [— fragment: <path>] [— agent: code-implementer|worker] → verify: <check>
```

An approved plan carries the output contract every seal reads: the literal headings `## PLAN` and `## TECHNICAL` in that order, a `Contracts` block — a heading carrying the word `Contracts` or a `**Contracts**` lead-in — and one six-field test row `| T<n> | <seam> | <name> | <input> -> <expected> | boundary or branch | <test class> |` per test id, each id declared once and every id a step's `tests:` names declared, so a plan that misses either heading, the block, a well-formed row or a declared id is refused `TICKET_INVALID` naming the line or the id when `init`, `repair-start` or `refactor-plan` seals it.
Lines are numbered `1..N` in order and `depends on:` names only earlier steps. A line's `where:` is the step's declared path list, one repository path per entry with a `:digits` suffix stripped and every path checked as a repository path; its optional `fragment:` is one path inside those declared paths, and its optional `agent:`
is one of the closed set `code-implementer` or `worker`, `code-implementer` when the slot is absent. `seam: none` and `tests: none` are refused unless the step declares `agent: worker`, because no other step can be dispatched without them. A step that does not declare `agent: worker` names exactly one test line in `tests:`, because the certificate its executor stages records one red and one green cycle; a step that names more is refused `TICKET_INVALID` naming the step by `G plan-validate` and when `init`, `repair-start` or `refactor-plan` seals the plan. `init` derives from that block `number`, `action`, `dispatch`, `seam`, `covers` (the goal
criterion id the step line declares), `dependsOn` (the DAG), `verify`, and `check` equal to the effective check of the step's repository in `argv`, `cwd` and `timeoutMs`, so the pull request body names the requirement each step covers without re-parsing the plan text. A missing or malformed block, an unknown path field or a step count mismatch is
`TICKET_INVALID`. The run document seals the goal text beside `goalSha256`. A step's `allowedPaths` are the paths its plan line declares, compared as a set after the trailing separator is dropped: a manifest that names a path its line does not declare, or that leaves one out, is `TICKET_INVALID` naming the step and the paths
that differ, before any run artifact exists, and the ticket the step carries is the declared list. Those `allowedPaths` must stay inside the goal `areaScope` and out of its `forbiddenPaths`; a path under a forbidden path or containing one crosses it. The containment of a step is measured in the path space of the step's own
repository, named by its `repo` field, and a step that leaves it is `TICKET_OUTSIDE_GOAL` with the reason, before any run artifact exists. The plan file must hash to the SHA-256 the manifest declares, the goal file to its `goalSha256`, and each repository's registered branch must be the one it is on.

### 2. init

```bash
python3 scripts/atelier_machine.py <run-dir> init --repo DIR [--repo DIR ...] --request FILE --plan FILE --goal FILE --request-id ID --expected-revision 0
```

`--repo DIR` is repeated once per declared repository: `init` measures each repository and refuses the same repository measured twice with `TICKET_INVALID`. `--plan` is required and `init` reads the plan at the path it names, in place and at any location. It reads the goal and the plan first and hashes both, derives the sealed steps from the plan bytes in the path space of the step's repository, runs the goal containment of every step, and refuses the run before any artifact exists when the manifest, the plan, the goal or
either hash is off. A workspace `baseCommit` that is not the measured HEAD of its repository is `WORKSPACE_MISMATCH` before any artifact exists, naming the repository. It then seals the measured `repos` list, the `workspaces` list in the order the request declared them, revision 1, and freezes the decision configuration in
`<run-dir>/config.json` unconditionally, as [configuration.md](configuration.md) states. The run directory must exist before `init`.

### 3. The coverage of the approved plan by the goal, and the baseline

Before any execution, the seat authorizes the goal through the coverage decision: `M coverage-decide --pass 1`, with `--response-file FILE` reading a saved answer. The question is written by code: its id is `goal-coverage`, its threshold family is `plan`, it lists every `SC-<n>: <observation>`, and its votes are `allow` and
`deny`. The projection carries two files, `goal.md` and `approved-plan.md`. Read [decision-seat.md](decision-seat.md) before the command or the receipt: it owns the vote computation, the aggregate, pass 2, `EVIDENCE_TOO_LARGE` and the analyst call.

A discrepancy is recorded with `DECISION_PENDING` and settled with `M decision-resolve --scope coverage --label allow|deny --reason FILE`; a question a lone readable vote leaves open after pass 2 goes to the analyst once with `M decision-analyst --scope coverage --recommendation FILE`, reading
the rows at the path the analyst returned. An `Unverified` row seals nothing and returns the question with `DECISION_PENDING` at `resolution`. `allow` records the coverage allowed, with the receipt it references, bound to `goalSha256` and `planSha256`; the run keeps its state. `deny` fails the run with
`CONFIRMATION_DENIED` before any baseline and before any check. A plan replaced by new bytes returns the coverage to `pending` for the new `planSha256`: the authorization of one plan never carries over to another. The coverage question is decided at the state the run is in, `initialized` or `baselined`; once the first step opens
it is refused with `INVALID_TRANSITION`.

`baseline` and `implement-start` each require that seal. `M baseline` runs the approved check once in every declared repository, in that repository's root, and records one guard entry per repository naming it. A red baseline in any repository stops the run with `BASELINE_FAILED` before any implementation and leaves the run
initialized: report the code, correct the environment and run it again. [DO NOT] implement on a red base.

### 4. The batch of plan questions

When the manifest declares `planQuestions`, close the single batch before `implement-start`: `M plan-decide --pass 1`. One call carries every question; `--response-file FILE` reads a saved answer instead of calling the endpoint. A plan answer may only choose paths inside the goal `areaScope` that the step does not declare as
`contextPaths`, and it never widens the check. Pass 2, `decision-resolve` and `decision-analyst` work as for the coverage question, with the same stages: `pass-2` when pass 1 leaves a question open, `resolution` for a discrepancy or an `Unverified` row, and `analyst` once for a lone vote still under the threshold.
`implement-start` refuses a run whose batch is still open with `DECISION_PENDING`.

### 5. Implementation of the sealed steps

`M implement-start --step N` seals the N-th derived step, sealing in its record the `agent` and the `fragment` its line declares, and prints one compact dispatch block: the line `run-dir: <absolute run dir>` once, then the agent, `mode: tdd`, `seam confirmed: <seam>`, `report: staging/step-<N>/report.md`, `certificate: staging/step-<N>/certificate.json` and the sealed step line
last, byte-identical to the step of the plan and hashing to the sealed `dispatchSha256`. The certificate row is not part of the step line, so `dispatchSha256` stays the hash of the step line, and the attempt seals that path as `staging.certificate`. A worker step prints no `certificate:` row and seals no certificate path, drops those two rows and carries the sealed report template.

A step opens only once every step its `dependsOn` declares already carries its commit receipt. `implement-start` seals in the attempt the base head of every declared repository as `baseHeads`, opens each step on the registered head of its own repository, and refuses a repository that left that head with `WORKSPACE_MISMATCH`. A
batch of ready steps whose `allowedPaths` are disjoint may open in the same attempt; `atelier-master` opens each one with `implement-start` and dispatches all of their dispatches in one turn. A step whose allowed paths overlap a step already sealed in the attempt in the same repository is refused with `STEP_OVERLAP`: overlap is
judged inside the repository of the steps, so two steps of different repositories never overlap. A step already opened, already committed or not admitted by its dependencies is refused with `INVALID_TRANSITION`. Steps run without worktrees; the guard and the commit stay serialized by the run lock; the block prints
`agent: code-implementer` beside `mode: tdd` and `seam confirmed:`, and a worker step prints `agent: worker`, the report path, the four report headings and `- Reached: DONE` and carries no `mode:` row.

Hand each printed block to `code-implementer` verbatim: it carries the mode, the seam it confirms, the staged report path and the staged certificate path, relative to the run directory the first line names. Dispatch one step per block and pass no other override. Keep the report at the sealed path and seal it with the close: `M step-close` reads the report
from the sealed staging path alone, and a report anywhere else is never read. A closed report carries the sections `State and evidence`, `Changed files`, `Flags and open questions` and `Not verified`, in that order, and one line stating the state it reached, `- Reached: DONE`. The script seals the report and never runs the agent
again.

The steps of a refactor plan are dispatched from the manifest that `M refactor-plan --plan FILE [--manifest FILE]` sealed, never from prose: every step is a dispatch in `mode: refactor`, handed to `code-implementer` with `mode: refactor` and one line confirming its seam as `seam confirmed: <seam>`; the single attempt of kind
`refactor` carries every step the refactor plan sealed, and the ready steps of that batch whose paths are disjoint are dispatched in one turn, one executor per step. Two refactor steps of that batch whose paths overlap are refused with `STEP_OVERLAP` naming the step, so one batch takes disjoint steps only. A refactor plan that
dispatches no step closes the stage with only its `planSha256` sealed and no attempt.

### 6. Guards

`M step-close` measures the guard of the open attempt: the diff, the paths it touches and the approved check. It measures each repository the attempt's sealed steps name against the union of the paths its sealed steps declare there: an implementation attempt seals one or more steps and a repair attempt seals every step of its
repair plan, so the paths of one repository are the `allowedPaths` and the `contextPaths` of every sealed step of the attempt that names that repository, never one step's ticket. A change outside those `allowedPaths`, a change touching any of those `contextPaths` entries, and a change to a path the goal forbids in the step's
repository, whatever directory the step allows, is `DIFF_OUTSIDE_PATHS` naming the repository. The guard runs the approved check once in each repository's own root and seals one tree identity per repository. After the check of a repository, the guard reads the certificate of every sealed code-implementer step there from its sealed path and runs no certificate command: a certificate that is absent is `CERTIFICATE_MISSING`; a sealed path holding something that cannot be read, bytes that are not UTF-8, not JSON or not a JSON object, a key outside the closed table or a table key missing, a `_type` or `predicateType` other than the two literals the kernel accepts, a `predicate.baseCommit` that is not a string, a predicate, subject row or digest that is not an object, no subject row, a subject name outside the repository or a `digest.sha256` that is not a sha256 is `CERTIFICATE_INVALID` naming the defect, the read error for the unreadable path; a `predicate.baseCommit` that is not the base head the attempt sealed for that repository, no subject row inside the step's own `allowedPaths`, or a subject row inside them whose digest the working tree does not hold is `CERTIFICATE_MISMATCH`. Subject rows outside the step's own `allowedPaths` are never compared with the working tree, so the files of a sibling step of the same batch never enter one step's binding. The atelier checks the presence, the schema and the two bindings of a certificate, and reads neither the exit code nor the failed counts of the runs it records: replaying the cycle and judging its red and green runs is the job of the replay command `tdd_certificate.py verify`. Each refusal exits `1` before any commit, and the first step whose certificate fails stops that repository. A worker step and a step record sealed before this change need no certificate, and `M verify` recomputes no digest. A binary path the steps declare is measured instead of refused:
the guard accepts a binary file of at most 1 MiB and binary files summing to at most 4 MiB across the diff, and a file over its per-file ceiling or a sum over the aggregate ceiling is `EVIDENCE_TOO_LARGE` naming the file or every binary path of the diff. That refusal, an empty attempt, a damaged diff, a moved workspace identity and a failed check stop the run
there. Correct the tree and take the guard again.

### 7. The mandatory commit

Every review reads a committed range and every step closes before its dependents open, so the run commits after the guard of each sealed step without asking any model:

```bash
M step-close --request-id C-1 --expected-revision N
```

The commit stage of the close runs from `guarded` on the tree the guard sealed and re-measures it. It commits each repository the sealed steps name on that repository's registered branch with its own receipt naming the repository, the paths and the head. An implementation attempt that seals several steps takes one commit and one
commit receipt per step and repository, under `ID/commit/<repo>/step/<n>`; a repair, refactor or direct-fix attempt carries every measured path of the attempt in one commit per repository, under `ID/commit/<repo>`. The command commits only paths inside the named step's `allowedPaths` and writes the message from the step action
with the request id as the bracketed marker its subject ends with. A step counts as committed only when every repository its paths name carries a receipt, so `refactor-open` and the dependent steps wait while one repository of the step carries none. It is not an operation: no question, no decision pass and no `operation-open`,
`operation-decide` or `operation-execute` is run for it. A commit receipt is what admits the next dependent step, the refactor stage and the review.

The three transitions of the end of a step run in one invocation:

```bash
M step-close [--step N] --request-id C-1 --expected-revision N
```

`M step-close [--step N]` seals the report of every step the open attempt holds from its sealed staging path, measures the guard over the attempt and commits each repository the sealed steps of the attempt name, printing one document `{"receipts": [...]}` that holds the record receipts, the guard receipt and one commit receipt
per repository, each intact as its own command emitted it. It derives the request id of every stage from its own (the report of the first step under `ID`, the report of every further step of the attempt under `ID/step/<n>`, the guard under `ID/guard` and each commit under `ID/commit/<repo>` or `ID/commit/<repo>/step/<n>`), so a
replay returns every receipt and writes nothing, resolution of the request id coming before the revision in each stage. `--step N` names a step the open attempt seals and any other number is `INVALID_TRANSITION`; without the flag the close covers every step the attempt holds. A red guard stops the close before any commit: the
record and the rejected guard receipt are committed, no commit receipt is written, HEAD of every repository stays where it was and the command exits `1`. A close that stopped at its commit runs again over the same attempt and commits it.

### 8. The refactor stage

Between the last commit and the review the run takes its refactor stage once: `M refactor-open` opens the stage from `guarded` after every sealed step is committed and seals its directory `<run-dir>/refactor/` and the committed range of every declared repository as one `ranges` row per repository. A run of one repository keeps `diffSpec` and `baseHead` instead of the `ranges` rows. The cycle that runs in that directory is the one `pablo-refactor` owns, and the machine seals only what it is handed: the candidate block, the plan and the manifest reach it as the paths `refactor-planner` returned, and `M refactor-decide --pass 1 --candidates FILE` seals the candidate
block from the path `--candidates` names before it asks; `M refactor-decide --pass 1|2 [--response-file FILE] [--candidates FILE]` records one pass of the decision seat over that block, one `allow`/`deny` question per sealed candidate row in the `refactor` threshold family, and
writes the partition the labels spell to `<run-dir>/refactor/refactor-selection.json`; `M refactor-plan --plan FILE [--manifest FILE]` seals the plan of the stage from the path `--plan` names, and the manifest when `--manifest` names one, once the selection is closed. A refactor manifest is read against every declared repository, so a manifest that omits one is `TICKET_INVALID` naming it, and a
refactor step whose paths leave the plan scope of its own repository is refused with `TICKET_OUTSIDE_GOAL` naming that repository. An empty candidate block and a selection that keeps nothing each close the stage with `status: "empty"` and admit the review at once. The stage opens once per run and never after a repair:
`review-start` refuses a run whose refactor stage is still open, and `refactor-open` refuses any run that is not `guarded`, that already sealed the stage, or that sealed a review round already; the steps of a refactor plan are sealed as one batch and overlapping steps are refused with `STEP_OVERLAP` naming the step.

### 9. Review

`M review-start` seals the round, the committed head and the objective of the next review per declared repository as one `targets` row per repository under `<run-dir>/review/<repo>/`, registers the sealed output directory `<run-dir>/review/`, and prints one compact dispatch block per target with `run-dir` on its first line, then
`round`, `repo`, `objective` and `out-dir: review/<repo>`; it seals the same blocks as `review.dispatch`. Hand each block to `skill:pablo-code-review` verbatim; its SKILL.md owns the review steps. A run of one repository keeps the single objective, `rangeBase`, `head` and `outDir`. The review is admitted from `guarded` only when
every sealed step of the plan was opened and committed, the trees are clean, and the refactor stage of the run is closed. The run reviews the committed range of every declared repository in at most two passes. Round 1 reads the whole approved range, `<baseCommit>..<head>` of its target, and confirms nothing: `review.rangeBase`
is the approved base, `review.confirms` is `[]` and no confirm input is written. A round after a repair whose blocking round left findings reads only the delta `<previous sealed head>..<head>` and `review.confirms` holds the findings the round that blocked left, as `{round, repo, id, severity, location, title}` rows, and each target writes the findings of its own repository alone at `<outDir>/confirm-r<k>.json` of its target as `{round, id, severity, location, title}` rows, so a run of one repository keeps one `<run-dir>/review/confirm-r<k>.json`. A round after a repair whose blocking round left no finding to confirm reads the whole approved range `<baseCommit>..<head>` and confirms nothing.

`M review-record --work DIR [--work DIR ...]` takes one work directory per target and seals the gate over a fresh round: each work directory binds to the target whose sealed `outDir` holds it, the longest prefix when two targets hold one, and a work dir outside every sealed output directory, two work dirs of one target or a target without one are `REVIEW_BLOCKED`. Each work directory is validated against that target: its manifest must name the sealed objective and head of it, its diff must
be the diff of that sealed range as the repository holds it now, its `items.json` must be readable, and `items.json.confirmations` must carry exactly one row per finding the sealed round of that repository was asked to confirm. The record seals in each target its `workDir`, its `itemsSha256`, its `verdict`, its `counts` and its `gate`, beside the aggregate of the run in `review.verdict`, `review.counts` and `review.gate`; a run of one repository keeps its single shape with those fields at the top and neither `targets` nor `workDirs`. A missing, stale or mismatched gate is `REVIEW_BLOCKED`, never clean, and so is a round whose `confirmations` leaves a finding unanswered, answers a finding it was not asked about or carries a malformed row. A clean gate moves the run to `review-clean`. The record seals in
`review.findings` the blocking findings the round leaves, as `{round, repo, id, severity, location, title}` rows, and a clean round leaves `[]`. A confirmation the round answered `open` blocks the gate like any blocking item, with the guard entry `confirmation-r<round>-<id>` failed, and that finding is carried into `review.findings`
with the round that left it.

### 10. Repair and the direct fix

A gate with a `BLOCK`, `HIGH` or `MEDIUM` item, or a verdict other than `PASS`, blocks. The run reviews in at most two passes and opens one repair cycle, after the blocked first pass only. `M repair-open` opens the single cycle; a second cycle is
refused with `ATTEMPT_BUDGET_EXHAUSTED`, and a cycle for any round other than the first pass with `INVALID_TRANSITION`. Dispatch `code-planner` with the mechanical findings report of the round and the frozen scope, and read the repair plan and its manifest at the paths it returned.
`M repair-start --plan FILE --manifest FILE` seals that plan and its manifest before any step of it runs, both flags required and read in place at the paths `code-planner` returned. The manifest has the run's schema-4 request shape, names the same `runId`, declares a `tdd` dispatch, names in `resolvedFindings` the blocking findings of the round that blocked as
`{round, repo, id}` rows and keeps every path inside the goal area and the union of the sealed plan and the refactor, and off the `contextPaths` of both. Every repair step is bounded by the goal area and the union of the sealed plan and the refactor alone, and two repair steps of one manifest whose paths overlap are refused with
`STEP_OVERLAP`; the bound holds whatever number the step carries; a manifest that widens past that bound is refused with `TICKET_OUTSIDE_GOAL` and the paths that left it. The containment, the overlap and the base are measured per repository: every repair step names its repository in `repo`, a step is contained in the path space of that repository, two steps of different repositories never overlap, and the attempt seals in `baseHeads` the head of every declared repository, refusing a workspace that stands at another head with `WORKSPACE_MISMATCH` naming it. Those findings are the rows
`review.findings` holds, a confirmation the round answered `open` included, each with the round that left it. A manifest that does not name exactly those findings is refused with `TICKET_INVALID`.

Dispatch `code-implementer` once per sealed step, confirming only that step's seam: every ready repair step whose paths are disjoint is dispatched in one turn, one executor per step, each dispatch carrying the row `certificate: staging/repair/certificates/step-<N>.json` that the coordinator adds because `M repair-start` prints none. Stage exactly one closed report per sealed step at `<run-dir>/staging/repair/reports/`, where the close reads it. Take `M step-close` and a fresh
review again: a round after a repair whose blocking round left findings reads only the delta `<previous head>..<head>` and must answer those findings; a round whose blocking round left none reads the whole approved range and confirms nothing.

After the single repair cycle a gate that still blocks records the round at `review-recorded`, the run keeps the rows it sealed at `review.findings`, and the repair cycle is spent: [DO NOT] open a second cycle, a second plan or a third review pass. A blocked second pass hands over to the direct fix:
`M repair-start [--manifest FILE]` seals the closed manifest staged at `<run-dir>/staging/fix/manifest.json` as the attempt of kind `fix` number `1`, from `review-recorded` with the blocked second pass only. Its `resolvedFindings` names exactly the blocking findings that round left, as `{round, repo, id}` rows, and its `steps` carries one step per repository those findings name: a repository that carries a finding and no step, and a step for a repository that resolves no finding, are refused with `TICKET_INVALID` naming the repository. Each step names its repository in `repo`, its dispatch is a
`mode: tdd` dispatch, and its `allowedPaths` stay inside the union of the sealed plan and the refactor, inside the goal `areaScope`, off the `forbiddenPaths` and off every sealed `contextPaths`, with the goal `check`: a manifest that breaks either is refused with `TICKET_INVALID` or `TICKET_OUTSIDE_GOAL` before any step of it is
dispatched. Hand the sealed dispatch to `code-implementer` once, with the row `certificate: staging/fix/certificates/step-<N>.json` that the coordinator adds, give each fix step exactly one test line to carry, since no command parses the fix dispatch and its certificate records one cycle, take `M step-close` from `fix-dispatched`, and `M verify` then admits the `guarded` run whose direct fix carries its commit receipt beside the blocked second pass; `M complete` closes it from `verified`.

### 11. Verify and complete

`M verify` repeats the containment of the complete committed range of every declared repository and the objective verification, and produces the `verified` verdict. Each repository's committed range is measured against the union of the `allowedPaths` and `contextPaths` of every sealed step that names it, never against one step's
ticket, and a committed path the goal forbids is `DIFF_OUTSIDE_PATHS` naming the repository. `verify` runs the approved check once in every declared repository, in that repository's root, and reuses that repository's green check receipt when one covers its committed tree; otherwise it runs the check fresh. verify refuses with
`FRAGMENT_REMAINS` while a declared documentation fragment survives in the committed head tree of its repository, naming the surviving paths and leaving the state the run held, and the fragments the check holds are those the sealed steps of the approved plan, of every sealed attempt and of the open attempt declare. `M complete`
then closes the run from `verified` with every declared repository on its registered branch at its recorded head and a clean tree, with `code: null`. A run that publishes nothing ends here. A run whose manifest declared a publication operation closes only after every declared `push` and `open-pr` carries an executed or
reconciled receipt; `complete` refuses with `INVALID_TRANSITION` while one is pending.

### 12. Publication

The approved operations that publish are `push` and `open-pr`, each opened, decided and executed through the operation contract, the push before the pull request that needs it. Read [operations.md](operations.md) before opening, deciding or executing one: it owns the closed vocabulary and the guard of each kind. A discrepancy of the operation is resolved with `M decision-resolve --scope operation`, and a question a lone vote leaves open goes to `analyst` once; an `Unverified` row returns it to `atelier-master`. The run closes `completed` with the
`verified` verdict when the pull request is recorded. A run whose manifest approved neither operation closes with `complete`.

Before a pull request is opened, `M pr-body` writes the body that operation will publish: a projection of the verified ledger, never prose written by a model. `M pr-body` requires the `verified` state, one approved `open-pr` operation per repository it publishes and the executed `push` of that repository, and it walks those operations in the order of the sealed request,
writing one body per `open-pr` operation to the `bodyFile` that operation names inside the run directory. The body of one repository names the steps of that repository, the criteria those steps cover or `none`, the findings of its own repository, and the verdict and gate of its own target. The command
prints `{"bodies": [...]}` with one row per `open-pr` operation carrying its `repo`, its `operationId`, its `bodyFile`, its `bodySha256`, its `evidenceSha256` and its `bodyBytes`. It adds no receipt and moves no revision, and two runs over the same ledger produce identical bytes.
