---
name: pablo-atelier
description: >-
  Drive one approved plan through a closed run: seal goal and run document,
  decide coverage, dispatch existing agents, run the refactor stage
  once, review in two passes, repair, fix, behind guards. The run's coordinator
  dispatches `code-planner` for the plan from the goal document and approves it before `init`. Use
  when a goal document is approved and its plan must be implemented or verified. Needs
  `skill:pablo-code-review` and `skill:find-pi-session`, so install both. [DO NOT] use to derive the
  goal with a user, to write the code of a step, or with no goal document.
summary: "Runs one approved plan in pi under guard: planner dispatch, refactor stage, two-pass review."
---

# pablo-atelier

One run is one approved plan: one goal, the N steps the plan sealed, one branch, one state document.
A run walks one chain, task → `goal.md` → `plan-dispatch` → coverage → run → draft PR. It writes no
step of its own: the plan is the one `code-planner` returned from the goal document and the run's
coordinator approved, and the review is `skill:pablo-code-review`. It consumes the closed `O<n>`
options of a plan as given and asks nothing about them. A run never advances with the pi session
closed; the scripts are stdlib only.

## Harness prerequisite

The exemption is the harness's; this skill declares it:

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
- `pablo-refactor` publishes the refactor stage the run opens once over the committed range.
- The entry contract: the session produces `goal.md` with the user and hands over that goal file,
  the repository and the branch. `G plan-dispatch --goal FILE` prints the dispatch for
  `code-planner`; the run's coordinator hands it over verbatim, approves the plan the planner
  returns, composes the schema-3 manifest and runs `init`. A plan that leaves a success criterion
  uncovered, steps outside the area, crosses a forbidden path, or carries a step without a seam or
  without tests is another dispatch to `code-planner`: the run never edits the bytes of a plan.
- Nothing else: `git` goes through the script; `gh` and `npm` only by approved operation.

## Run directory

Resolve `<artifacts-dir>` with `skill:find-pi-session`, work in `<run-dir>` =
`<artifacts-dir>/atelier/<runId>/`, beside the session, never inside the repository; create it
before `init`. `run.json` holds state, `request.json` the schema-3 manifest, `plan.md` the bytes of
the approved plan bound to `approvedPlan.sha256`, `config.json` the frozen configuration, `review/`
the rounds, `run.lock` the lock, `staging/` the sealed agent writes named in
[references/sequence.md](references/sequence.md). Another path is `STAGING_PATH_MISMATCH`, exit `2`.

`M` = `python3 scripts/atelier_machine.py <run-dir>`; `G` = `python3 scripts/atelier_goal.py`, never
writing. Writers take `--request-id ID --expected-revision N`; run `M status` or `M status --json`
first and resume at the recorded state.

## Commands

| Command | What it asks for |
|---|---|
| `G plan-dispatch --goal FILE` | `code-planner` dispatch |
| `M status [--json]` | read state |
| `M init --repo DIR --request FILE --plan FILE --goal FILE` | seal revision 1 |
| `M baseline` | clean-base check |
| `M coverage-decide --pass 1\|2 [--response-file FILE]` | coverage pass |
| `M plan-decide --pass 1\|2 [--response-file FILE]` | questions pass |
| `M implement-start --step N` | open step |
| `M implement-record --step N [--report FILE]` | seal report |
| `M guard --scope attempt` | measure attempt |
| `M commit [--step N]` | commit, no model |
| `M refactor-open` | open refactor stage |
| `M refactor-detect [--candidates FILE]` | seal candidates |
| `M refactor-decide --pass 1\|2 [--response-file FILE]` | decide selection |
| `M refactor-plan [--plan FILE] [--manifest FILE]` | seal refactor plan |
| `M review-start` | seal review |
| `M review-record --work DIR` | record gate |
| `M repair-open` | open repair cycle |
| `M repair-start [--plan FILE] [--manifest FILE]` | seal plan with `resolvedFindings` |
| `M repair-record --reports DIR` | seal reports |
| `M fix-start [--manifest FILE]` | seal direct fix |
| `M verify` | verify committed range |
| `M complete` | close from `verified` |
| `M operation-open --kind KIND \| --operation FILE` | freeze operation |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | decide operation |
| `M operation-execute` | execute once |
| `M decision-resolve --scope plan\|operation\|coverage\|refactor --label allow\|deny --reason FILE` | resolve discrepancy |
| `M decision-analyst --scope plan\|operation\|coverage\|refactor [--recommendation FILE]` | seal analyst rows |
| `M pr-body` | pull request body |

## The sequence

Full contract in [references/sequence.md](references/sequence.md); one line per step:

1. Preconditions: the three rules above, the session, the goal, the plan the run's coordinator
   approved, the schema-3 manifest it composed and the configuration.
2. `init`: derive `atelier-steps`, hash plan and `goalSha256`, seal revision 1, freeze `config.json`.
3. Coverage, baseline and the single batch of plan questions; a red baseline stops the run.
4. Implementation: ready steps open by `dependsOn`; disjoint steps share one attempt
   (`STEP_OVERLAP`); dispatch `code-implementer` with `mode: tdd` and `seam confirmed: <seam>`.
5. Guards and commit: `guard --scope attempt` measures against the union of the paths its sealed steps
   declare; `M commit [--step N]` commits the guarded tree per step, no model.
6. Review and repair: the refactor stage, at most two passes, one repair cycle or the direct fix.
7. Verify, close and publish: `verify` reuses the green receipt; `complete` closes from `verified`;
   approved `push` and `open-pr`, then `pr-body`.

### 8. Review

The refactor stage runs once between the last commit and the review, through `refactor-open`,
`refactor-detect`, `refactor-decide` and `refactor-plan`; an empty block closes it at `guarded`. The
review takes at most two passes: round 1 dispatches `code-reviewer`, `code-qa` and `tests-reviewer`
over `<baseCommit>..<head>`, a delta round `code-reviewer` alone over `<previous head>..<head>`;
`review-record` seals the gate; absent, stale or mismatched is `REVIEW_BLOCKED`.

### 9. Repair

A blocking item or a verdict other than `PASS` blocks. After a blocked first pass only, `repair-open`
opens the single repair cycle; `repair-start` seals a manifest naming in `resolvedFindings` every
blocking finding, and a manifest that widens the approved step is refused with `TICKET_OUTSIDE_GOAL`.
A blocked second pass is the direct fix: `fix-start` seals a `mode: tdd` dispatch inside the union of
plan and refactor.

## Configuration

`init` freezes `<run-dir>/config.json`. Read
[references/configuration.md](references/configuration.md) before any `SYSTEMONE_*` or
`ATELIER_DECISION_*` value and on `DECISION_INVALID`, `TOOL_ENV_MISSING` or `STORE_INCONSISTENT`.

## How a label is decided

Code computes each vote (`allow`, `deny`, `tie`) and the aggregate from the two `probabilities`; read
[references/decision-seat.md](references/decision-seat.md) before a receipt.

## Escalation

Pass 2 reformulates the question over the same evidence. A discrepancy (two `deny` under threshold,
a split or a tie) is resolved by `atelier-master` with `decision-resolve`; a lone vote under
threshold after pass 2 goes to one `decision-analyst` call; `Unverified` returns to `atelier-master`.

| Retired term | Status |
|---|---|
| `decision-human --scope coverage` | absent; `needsHuman`, `uncertain` and the extra analyst round are out of vocabulary |

## Operations

Read [references/operations.md](references/operations.md) before `operation-open`, `operation-decide`
or `operation-execute`; `--kind commit` no longer exists.

## Fail closed

| Condition | What the run does |
|---|---|
| a guard is red | guard code (`DIFF_OUTSIDE_PATHS`, `EMPTY_DIFF`, `DIFF_INVALID`, `WORKSPACE_MISMATCH`, `TOOL_REFUSED`); receipt committed, no model |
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
