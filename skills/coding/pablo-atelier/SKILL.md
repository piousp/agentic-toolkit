---
name: pablo-atelier
description: >-
  Drive one approved plan through a closed run: seal goal and run document,
  decide coverage, dispatch existing agents step by step, run the refactor stage
  once, review in two passes, repair the first block and fix directly the second
  block, and close on its own branch behind objective guards. Use when a plan is
  approved and must be implemented, resumed, reviewed or verified, or a run
  stopped at an unsettled decision. Needs `skill:pablo-code-review` and
  `skill:find-pi-session`, so install both. [DO NOT] use to plan, derive a
  ticket, choose a phase, or with no approved goal.
summary: "Executes one approved plan in pi behind guards, with a refactor stage and a two-pass review."
---

# pablo-atelier

One run is one approved plan: one goal, the N steps the plan sealed, one branch, one state document.
A run walks one chain, task → `goal.md` → `plan-dispatch` → coverage → run → draft PR. It plans
nothing and reviews nothing: the plan is the one a person approved, the review is
`skill:pablo-code-review`. It consumes the closed `O<n>` options of a plan as given and asks nothing
about them.

Five sibling scripts do the blocking work, Python 3.9+, stdlib only: `atelier_kernel.py`,
`atelier_goal.py`, `atelier_decision.py`, `atelier_machine.py`, `atelier_pr_body.py`. A run never
advances with the pi session closed.

## Harness prerequisite

A run edits existing files without confirming each one; that authority comes from the harness
exemption, a prerequisite this skill never grants. Before the first command, read
`harness/PROMPT.md` and `harness/PROMPT.es.md` and check that each mirror carries three labeled
bullets:

- `**Approved run:**` / `**Corrida aprobada:**`: an approved plan whose `allowedPaths` are recorded
  authorizes the edits its steps make inside those paths;
- `**Irreversible operations in a run:**` / `**Operaciones irreversibles en corrida:**`: push, merge,
  rebase, deleting files and global installs are authorized by the decision seat under the run's
  guards and only for the exact operation a receipt names; a global uninstall needs explicit human
  authorization;
- `**Run staging writes:**` / `**Escrituras de staging en corrida:**`: a dispatch may direct an agent
  to write one artifact to the named path inside the run's staging directory, outside the
  repository, and that write alone is authorized by the run.

When one bullet is missing from either mirror, stop before any other command: report
`HUMAN_APPROVAL_REQUIRED` and edit nothing. [NEVER] edit the two prompts: they are the harness's.
No merge: a run ends at a draft pull request; the merge waits for an independent review and a person.

## Dependencies

- `skill:find-pi-session` resolves the artifact directory once: run its script with `--create` and
  use the printed path literally; exit `2` means unknown session, so report it and stop.
- `skill:pablo-code-review` runs the review round in mode `code-review`.
- Unmodified agents: `code-planner` (plan and repair plan), `code-implementer` (each step, `mode:
  tdd` or `mode: refactor`), `analyst` (a question the passes left open).
- Nothing else: `git` goes through the script; `gh` and `npm` only by an approved operation.

## Run directory

Resolve `<artifacts-dir>` with `skill:find-pi-session`, work in `<run-dir>` =
`<artifacts-dir>/atelier/<runId>/`, beside the session, never inside the repository; create it
before `init`. `run.json` holds state, `config.json` the frozen configuration, `review/` the review
rounds, `run.lock` the lock. `staging/` holds sealed agent writes (`step-<N>/report.md`, `refactor/`,
`repair/`, `fix/manifest.json`, `analyst/<scope>.json`); another path is `STAGING_PATH_MISMATCH`,
exit `2`.

`M` = `python3 scripts/atelier_machine.py <run-dir>`; `G` = `python3 scripts/atelier_goal.py` (never
writes). Every writer takes `--request-id ID --expected-revision N` (`init` from `0`); a repeated id
with the same payload returns its receipt. Run `M status` or `M status --json` at the start of every
invocation and resume at the recorded state.

## Commands

| Command | What it asks for |
|---|---|
| `G plan-dispatch --goal FILE` | offline `code-planner` dispatch |
| `M status [--json]` | read state or document |
| `M init --repo DIR --request FILE --plan FILE --goal FILE` | seal revision 1 |
| `M baseline` | check on clean base |
| `M coverage-decide --pass 1\|2 [--response-file FILE]` | coverage decision pass |
| `M plan-decide --pass 1\|2 [--response-file FILE]` | plan-questions pass |
| `M implement-start --step N` | open step, seal dispatch |
| `M implement-record --step N [--report FILE]` | seal S7 report |
| `M guard --scope attempt` | measure attempt guard |
| `M commit [--step N]` | commit guarded tree, no model |
| `M refactor-open` | open refactor stage once |
| `M refactor-detect [--candidates FILE]` | seal candidate block |
| `M refactor-decide --pass 1\|2 [--response-file FILE]` | decide candidate selection |
| `M refactor-plan [--plan FILE] [--manifest FILE]` | seal refactor plan |
| `M review-start` | seal next review |
| `M review-record --work DIR` | record review gate |
| `M repair-open` | open single repair cycle |
| `M repair-start [--plan FILE] [--manifest FILE]` | seal repair plan with `resolvedFindings` |
| `M repair-record --reports DIR` | seal repair reports |
| `M fix-start [--manifest FILE]` | seal direct fix |
| `M verify` | verify committed range, reuse receipt |
| `M complete` | close run from `verified` |
| `M operation-open --kind KIND \| --operation FILE` | freeze operation, no commit |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | decide frozen operation |
| `M operation-execute` | execute once, reconcile |
| `M decision-resolve --scope plan\|operation\|coverage\|refactor --label allow\|deny --reason FILE` | resolve discrepancy |
| `M decision-analyst --scope plan\|operation\|coverage\|refactor [--recommendation FILE]` | seal analyst rows (`Unverified` returns) |
| `M pr-body` | project pull request body |

## The sequence

Full contract, staged paths and grammar in
[references/sequence.md](references/sequence.md); one line per step:

1. Preconditions: harness bullets, session, approved plan and goal, schema-3 manifest, config.
2. `init`: derive `atelier-steps`, hash plan and `goalSha256`, seal revision 1, freeze `config.json`.
3. Coverage and baseline: decide coverage by the goal; a red baseline stops the run.
4. Plan questions: close the batch before `implement-start`.
5. Implementation: open ready steps by `dependsOn`; disjoint steps share one attempt and dispatch in one turn (`STEP_OVERLAP`); dispatch `code-implementer` with `mode: tdd` and `seam confirmed: <seam>`.
6. Guards: `guard --scope attempt` measures against the union of the paths its sealed steps declare.
7. Commit: `M commit [--step N]` commits the guarded tree per step, no model; the receipt admits dependents.
8. Review: after the refactor stage closes, review in at most two passes; round 1 dispatches three reviewers in one turn, the delta round `code-reviewer` alone.
9. Repair: a blocked first pass opens the single repair cycle; a blocked second pass goes to the direct fix.
10. Verify and close: `verify` reuses the green committed-tree receipt; `complete` closes from `verified`.
11. Publication: approved `push` and `open-pr`, then `pr-body`.

### 8. Review

The run takes the refactor stage once between the last commit and the review through `refactor-open`,
`refactor-detect`, `refactor-decide` and `refactor-plan`; an empty block or selection closes the
refactor stage at `guarded`. It reviews in at most two passes: round 1 reads `<baseCommit>..<head>`
and dispatches `code-reviewer`, `code-qa` and `tests-reviewer` in one turn; a delta round reads
`<previous head>..<head>` with `code-reviewer` alone. `review-record` seals the gate; absent, stale
or mismatched is `REVIEW_BLOCKED`.

### 9. Repair

A gate with a blocking item or a verdict other than `PASS` blocks. After a blocked first pass only,
`repair-open` opens the single repair cycle; `repair-start` seals a manifest naming in
`resolvedFindings` every blocking finding. A repair manifest that widens the approved step is refused
with `TICKET_OUTSIDE_GOAL` and the paths that left it. A blocked second pass is the direct fix:
`fix-start` seals a `mode: tdd` dispatch inside the union of plan and refactor. Order in
[references/sequence.md](references/sequence.md).

## Configuration

`init` freezes `<run-dir>/config.json`. Read
[references/configuration.md](references/configuration.md) before any `SYSTEMONE_*` or
`ATELIER_DECISION_*` value, before the first decision, and on `DECISION_INVALID`,
`TOOL_ENV_MISSING` or `STORE_INCONSISTENT`.

## How a label is decided

Code computes each vote (`allow`, `deny`, `tie`) and the aggregate (`allow`, `deny`, `pending`,
`escalate`) from the two `probabilities`; read
[references/decision-seat.md](references/decision-seat.md) before a receipt.

## Escalation

Pass 2 reformulates the question over the same evidence. A discrepancy (two `deny` under threshold,
a split or a tie) goes to the coordinator with `decision-resolve`; a lone vote under threshold after
pass 2 goes to one `decision-analyst` call; `Unverified` returns to the coordinator. Read
[references/decision-seat.md](references/decision-seat.md).

| Retired term | Status |
|---|---|
| `decision-human --scope coverage` | absent; `needsHuman`, `uncertain` and the extra analyst round are out of vocabulary |

## Operations

Read [references/operations.md](references/operations.md) before `operation-open`, `operation-decide`
or `operation-execute`. The mandatory commit is not an operation: `--kind commit` no longer exists.

## Fail closed

| Condition | What the run does |
|---|---|
| a guard is red | guard code (`DIFF_OUTSIDE_PATHS`, `EMPTY_DIFF`, `DIFF_INVALID`, `WORKSPACE_MISMATCH`, `TOOL_REFUSED`); receipt committed, no model, no effect |
| over budget or wrong staged path | `EVIDENCE_TOO_LARGE` or `STAGING_PATH_MISMATCH` exits `2`, mutates nothing; cut evidence or use the sealed path and repeat |
| check red or absent | `BASELINE_FAILED`, `CHECK_FAILED`, `CHECK_DISAGREEMENT`, `CHECK_TIMEOUT`, `OBJECTIVE_RECHECK_FAILED` |
| seat denies or fails | `CONFIRMATION_DENIED` fails the run; `MODEL_UNAVAILABLE`, `MODEL_OUTPUT_INVALID`, `DECISION_INVALID` commit and escalate or stop |
| unresolved question or spent budget | `DECISION_PENDING`; coordinator resolves, `Unverified` returns to it; `STEP_OVERLAP`; `ATTEMPT_BUDGET_EXHAUSTED` |
| containment, gate, closure or exemption | `TICKET_OUTSIDE_GOAL`, `GOAL_INVALID`, `SCHEMA_UNSUPPORTED`, `REVIEW_BLOCKED`, `RUN_COMPLETED`, `HUMAN_APPROVAL_REQUIRED` |

Full table in [references/refusals.md](references/refusals.md); exit codes in
[references/commands.md](references/commands.md).

## Never

- [NEVER] derive the plan, step, dispatch or ticket, choose a phase, open a round or rewrite a verdict.
- [NEVER] ask a person for a per-step, per-file, per-option or per-operation confirmation.
- [NEVER] dispatch before its opening transition, or override model, tools, timeout, thinking, skills
  or turns; [NEVER] loop subagents in a script.
- [NEVER] edit a script-written file: run document, configuration, dispatch, draft, report,
  `items.json`, manifest or receipt.
- [NEVER] add instructions to a review dispatch, restate a round, or review the diff here.
- [NEVER] accept a step whose seam is not confirmed as TDD.
- [NEVER] let a model, file or agent overturn a failed guard.
- [NEVER] run git or a destructive operation outside the contract or guarded `commit`, or push
  another branch, ref, force or merge.
- [NEVER] write a run artifact inside the repository; agent writes go only to sealed staging paths.
- [NEVER] persist a provider identity, key, credential, user, host or absolute path in a versioned
  file.
- [NEVER] repeat a closed dispatch, review, decision, commit or step: resume from recorded state.
