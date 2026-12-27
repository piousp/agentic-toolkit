---
name: pablo-atelier
description: >-
  Runbook of the atelier run: schema-4 manifest, sealed staging paths, command
  grammar of the five scripts, coverage and plan-question passes, step guard and
  commit, refactor stage, two-pass review, repair cycle, direct fix, publication
  operations and the fail-closed refusal table. Use when a run must be opened,
  resumed, reviewed, verified or repaired, or when a refusal code must be read.
  Needs `skill:pablo-code-review` and `skill:find-pi-session`. [DO NOT] use
  without a goal document and a repository; the coordinator agent
  `atelier-master` drives it.
summary: "Runs one approved plan in pi under guard: planner dispatch, refactor stage, two-pass review."
---

# pablo-atelier

One run is one approved plan: one goal, the N steps the plan sealed, one state document, and the
repositories its request declares, each on its own registered branch.
A run walks one chain, task → `goal.md` → `plan-dispatch` → coverage → run → draft PR. It writes no
step of its own: the plan is the one `code-planner` returned and the run's coordinator approved,
and the review is `skill:pablo-code-review`. It consumes the plan's closed `O<n>` options as given
and asks nothing about them. A run never advances with the pi session closed; the scripts are
stdlib only.

## Harness prerequisite

The exemption is the harness's; this skill declares it: a person approved the goal and its
`areaScope` before the run existed, and the run's coordinator approves the plan within that scope:

- `**Approved run:**` / `**Corrida aprobada:**`: when the run's coordinator approved the plan and its
  `allowedPaths` were recorded in the run's state, the edits a plan step makes inside those paths
  are authorized by that approval and are not confirmed one by one. An edit to a file the plan does
  not name, or outside its paths, falls back to the general rule.
- `**Irreversible operations in a run:**` / `**Operaciones irreversibles en corrida:**`: push, merge,
  rebase, deleting files and installing global packages are authorized by the decision seat under
  the run's guards, and only for the exact operation their receipt names. Uninstalling global
  packages always requires explicit human authorization and stays outside the run. Outside those
  guards, every operation keeps the general rule.
- `**Run staging writes:**` / `**Escrituras de staging en corrida:**`: in a run, a dispatch may direct
  an agent to write one artifact to the path its dispatch names inside the run's staging directory,
  outside the repository the run edits. That write, and nothing else outside the repository, is
  authorized by the run; any other path outside the repository falls back to the general rule.

An operation whose post-state the probe cannot establish is `HUMAN_APPROVAL_REQUIRED`: a person
reconciles it outside the run and the effect is never repeated. No merge: a run ends at a draft pull
request.

## Dependencies

- `skill:find-pi-session` resolves the artifact directory once: run its script with `--create` and
  use the printed path literally; exit `2` means unknown session: report and stop.
- `skill:pablo-code-review` runs the review round in mode `code-review`.
- Unmodified agents: `code-planner` (the plan and the repair plan), `code-implementer` (each step,
  `mode: tdd` or `mode: refactor`), `analyst` (an open question).
- `atelier-master` carries no uniform `thinking` in its frontmatter: its task → thinking table gives
  each task class its level and the launcher applies that level per dispatch, as
  [references/sequence.md](references/sequence.md) states.
- `pablo-refactor` publishes the refactor stage the run opens once over the committed range.
- The entry contract: the session produces `goal.md` with the user and hands over that goal file,
  the repositories with their branches and base commits and the run's approved operations
  (possibly none). `G plan-dispatch --goal FILE --run-dir DIR` prints the dispatch for
  `code-planner` and names the sealed plan path `plan: <run-dir>/staging/plan/plan.md`; the run's
  coordinator hands it over verbatim, approves the plan the planner staged there, composes the
  schema-4 manifest and runs `init`, which refuses any other plan path with
  `STAGING_PATH_MISMATCH`. The manifest declares its non-empty `workspaces` list, whose shape
  [references/commands.md](references/commands.md) publishes, and each step's path document
  names its `repo` beside its `allowedPaths` and `contextPaths`. A plan that leaves a success criterion uncovered, steps outside
  the area, crosses a forbidden path, or carries a step without a seam or without tests is another
  dispatch to `code-planner`: the run never edits the bytes of a plan.
- Nothing else: `git` goes through the script; `gh` and `npm` only by approved operation.

## Run directory

Resolve `<artifacts-dir>` with `skill:find-pi-session`, work in `<run-dir>` =
`<artifacts-dir>/atelier/<runId>/`, beside the session, never inside the repository; create it
before `init`. `run.json` holds state beside the sealed `repos: [{name, dir, branch, head}]` and the
`workspaces` list in the same order, `request.json` the schema-4 manifest, `config.json` the frozen
configuration, `review/` the rounds, `staging/` the sealed agent writes named in
[references/sequence.md](references/sequence.md), among them the approved plan at
`staging/plan/plan.md`, the bytes `init` binds by `approvedPlan.sha256`.

Every artifact the coordinator writes is read closed: [references/commands.md](references/commands.md)
publishes the closed key set of each one beside the table `COORDINATOR_ARTIFACTS` that owns them,
so a key outside that set is refused.

`M` = `python3 scripts/atelier_machine.py <run-dir>`; `G` = `python3 scripts/atelier_goal.py`, writing
no artifact. Writers take `--request-id ID --expected-revision N`. Every write receipt carries `state`,
the projection of the run state that `M status` prints, so the coordinator resumes from the receipt
it already has; `M status --json` returns the whole document when it needs it.

## Commands

| Command | What it asks for |
|---|---|
| `G plan-dispatch --goal FILE --run-dir DIR` | `code-planner` dispatch naming the sealed plan path and asking for the declared paths of every step, for disjoint ready steps dispatched in one turn and for the `agent: worker` step that joins the declared fragments |
| `M status [--json]` | print the state projection every receipt carries, or the whole document with `--json` |
| `M init --repo DIR [--repo DIR ...] --request FILE --plan FILE --goal FILE` | seal revision 1 from the plan staged at `staging/plan/plan.md` |
| `M baseline` | clean-base check |
| `M coverage-decide --pass 1\|2 [--response-file FILE]` | coverage pass |
| `M plan-decide --pass 1\|2 [--response-file FILE]` | questions pass |
| `M implement-start --step N` | open step |
| `M step-close [--step N]` | seal the report, measure the guard and commit every repository |
| `M refactor-open` | open refactor stage |
| `M refactor-decide --pass 1\|2 [--response-file FILE]` | seal the candidates on pass 1, then decide selection |
| `M refactor-plan [--plan FILE] [--manifest FILE]` | seal refactor plan |
| `M review-start` | seal review |
| `M review-record --work DIR [--work DIR ...]` | record gate |
| `M repair-open` | open repair cycle |
| `M repair-start [--plan FILE] [--manifest FILE]` | seal the repair plan with `resolvedFindings` or the direct fix |
| `M verify` | verify committed range, refusing `FRAGMENT_REMAINS` while a declared fragment survives |
| `M complete` | close from `verified` |
| `M operation-open --kind KIND \| --operation FILE` | freeze operation |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | decide operation |
| `M operation-execute` | execute once |
| `M decision-resolve --scope plan\|operation\|coverage\|refactor --label allow\|deny --reason FILE` | resolve |
| `M decision-analyst --scope plan\|operation\|coverage\|refactor [--recommendation FILE]` | seal analyst rows |
| `M pr-body` | pull request body: what the change does, the criteria it covers, its findings and its verdict |

## The sequence

Full contract in [references/sequence.md](references/sequence.md):

1. Preconditions: the three rules above, the session, the goal, the plan the run's coordinator
   approved, the schema-4 manifest it composed with its `workspaces` list and the configuration.
2. `init`: `--repo DIR` repeated once per declared repository measures each repository and refuses a
   `baseCommit` that is not its measured HEAD with `WORKSPACE_MISMATCH` before any artifact; derive
   `atelier-steps`, hash plan and `goalSha256`, seal `repos` and `workspaces` in order, seal revision
   1, freeze `config.json`.
3. Coverage, baseline and the single batch of plan questions; the baseline runs the approved check
   in every declared repository and a red baseline in any repository stops the run with
   `BASELINE_FAILED` leaving the run initialized.
4. Implementation: ready steps open by `dependsOn`; disjoint steps share one attempt and
   `implement-start` seals the base head of every declared repository in `baseHeads`, judging
   overlap inside one repository, and prints one compact dispatch block — the run directory once,
   then the agent it names, `mode: tdd`, `seam confirmed: <seam>`,
   `report: staging/step-<N>/report.md` and the sealed step line last, while an `agent: worker`
   step prints `agent: worker`, the report path, the four report headings and `- Reached: DONE`
   and carries no `mode:` row — that is handed to that agent verbatim.
5. Guards and commit: `M step-close [--step N]` seals the report of every step the open attempt
   holds, measures the guard and commits the sealed steps in one invocation, printing
   `{"receipts": [...]}`; the guard measures each repository against the union of the paths its
   sealed steps declare there and runs the approved check per repository, each commit lands on its
   registered branch with its own receipt, and the rule that holds one of them uncommitted until
   every repository its paths name carries one lives in
   [references/sequence.md](references/sequence.md); no model; `implement-record`, `guard` and
   `commit` are the folded half-steps and are no longer commands.
6. Review and repair: the refactor stage seals `ranges` per declared repository, at most two passes,
   `review-start` seals `targets` per declared repository and prints one compact dispatch block
   per target that is handed to `pablo-code-review` verbatim, and `review-record` validates each
   work dir against its own target and aggregates one gate, one verdict and one counts block; one
   repair cycle or the direct fix.
7. Publication: the approved `push`, then `M pr-body`, then the approved `open-pr`; the body
   describes the code change — one row per sealed step with its action and its `covers`, one row
   per success criterion with the steps that cover it, the findings with their title and the
   verdict in prose — and a hash, a receipt, an `argv`, a revision or a seat decision in it is a
   refusal, not a cut; the refusal of an operation of a run of several repositories lives in
   [references/refusals.md](references/refusals.md); a run that declares no publication closes
   with `M complete` from `verified`.

### 8. Review

The refactor stage runs once between the last commit and the review, through `refactor-open`,
`refactor-decide --pass 1`, which seals the candidate block from `<run-dir>/staging/refactor/candidates.json` before it asks, and `refactor-plan`; `refactor-open` seals `ranges`, one row per
declared repository, and a run of one keeps `diffSpec` and `baseHead`; an empty block closes it at
`guarded`. The review takes at most two passes: `review-start` seals `targets`, one per declared
repository; round 1 dispatches `code-reviewer`, `code-qa` and `tests-reviewer` over
`<baseCommit>..<head>`, a delta round `code-reviewer` alone over `<previous head>..<head>`;
`review-record --work DIR` repeated validates each work dir against its own target and aggregates
the items into one gate, verdict and counts; absent, stale or mismatched is `REVIEW_BLOCKED`.

### 9. Repair

A blocking item or a verdict other than `PASS` blocks. After a blocked first pass only, `repair-open`
opens the single repair cycle; `repair-start` seals a manifest naming in `resolvedFindings` every
blocking finding, and every repair step is bounded by the goal area and the union of the sealed plan
and the refactor alone, whatever number it carries, and two repair steps whose paths overlap are
refused with `STEP_OVERLAP` naming the step; a manifest that widens past that bound is refused with
`TICKET_OUTSIDE_GOAL`.
A blocked second pass is the direct fix: `repair-start` seals the manifest staged at
`<run-dir>/staging/fix/manifest.json` as the attempt of kind `fix`, with a `mode: tdd` dispatch inside
the union of plan and refactor. Either blocked round refuses with `TICKET_OUTSIDE_GOAL` a manifest
that leaves the goal area, crosses a goal forbidden path or a sealed context path; `repair-start` and
the manifests it seals refuse a run of several repositories as
[references/refusals.md](references/refusals.md) states.

## Configuration

`init` freezes `<run-dir>/config.json`. Read
[references/configuration.md](references/configuration.md) before any `SYSTEMONE_*` or
`ATELIER_DECISION_*` value and on `DECISION_INVALID`, `TOOL_ENV_MISSING` or `STORE_INCONSISTENT`.

## How a label is decided

Code computes each vote (`allow`, `deny`, `tie`) and the aggregate from the two `probabilities`; read
[references/decision-seat.md](references/decision-seat.md) before a receipt.

## Escalation

A discrepancy (two `deny` under threshold, a split or a tie) is resolved by `atelier-master` with
`decision-resolve`; a lone vote under threshold after pass 2 goes to one `decision-analyst` call;
`Unverified` returns to `atelier-master`.

| Retired term | Status |
|---|---|
| `decision-human --scope coverage` | absent; `needsHuman`, `uncertain` and the extra analyst round are out of vocabulary |

## Operations

Read [references/operations.md](references/operations.md) before `operation-open`, `operation-decide`
or `operation-execute`; `--kind commit` no longer exists.

## Fail closed

| Condition | What the run does |
|---|---|
| a guard is red | guard code (`DIFF_OUTSIDE_PATHS`, `EMPTY_DIFF`, `DIFF_INVALID`, `WORKSPACE_MISMATCH`, `TOOL_REFUSED`); receipt committed |
| over budget or wrong staged path | `EVIDENCE_TOO_LARGE` or `STAGING_PATH_MISMATCH` exits `2`, mutates nothing |
| check red or absent | `BASELINE_FAILED`, `CHECK_FAILED`, `CHECK_DISAGREEMENT`, `CHECK_TIMEOUT`, `OBJECTIVE_RECHECK_FAILED` |
| seat denies or fails | `CONFIRMATION_DENIED` fails the run; `MODEL_UNAVAILABLE`, `MODEL_OUTPUT_INVALID`, `DECISION_INVALID` escalate or stop |
| unresolved question or spent budget | `DECISION_PENDING`; `atelier-master` resolves, `Unverified` returns to it; `STEP_OVERLAP`; `ATTEMPT_BUDGET_EXHAUSTED` |
| containment, gate, closure or an unprovable post-state | `TICKET_OUTSIDE_GOAL`, `GOAL_INVALID`, `SCHEMA_UNSUPPORTED`, `REVIEW_BLOCKED`, `RUN_COMPLETED`, `HUMAN_APPROVAL_REQUIRED` |

Full table in [references/refusals.md](references/refusals.md); exit codes in
[references/commands.md](references/commands.md).

## Never

- [NEVER] derive the plan, step, dispatch or ticket, choose a phase, open a round or rewrite a verdict.
- [NEVER] approve the goal, or edit the bytes of a plan: dispatch `code-planner` again instead.
- [NEVER] write the code of a step here.
- [NEVER] ask a person for a per-step, per-file, per-option or per-operation confirmation.
- [NEVER] dispatch before its opening transition, or override model, tools, timeout, thinking, skills or turns.
- [NEVER] loop subagents in a script.
- [NEVER] edit a script-written file: run document, configuration, dispatch, draft, report, manifest or receipt.
- [NEVER] add instructions to a review dispatch, restate a round, or review the diff here.
- [NEVER] accept a step whose seam is not confirmed as TDD.
- [NEVER] let a model, file or agent overturn a failed guard.
- [NEVER] run git or a destructive operation outside the contract or guarded `commit`, push another branch, ref or force.
- [NEVER] merge, or carry the run onto another branch.
- [NEVER] write a run artifact inside the repository; agent writes go only to sealed staging paths.
- [NEVER] persist a provider identity, key, credential, user, host or absolute path in a file.
- [NEVER] repeat a closed dispatch, review, decision, commit or step: resume from recorded state.
