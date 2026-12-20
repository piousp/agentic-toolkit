# Atelier handoff

State of `pablo-atelier` after the pr-body step and the first half of the review-contract change.
Written on 2026-12-16 for the next session. The operational detail (session ids, run artifacts,
plans) lives in the session worklog outside this repository; this file is the portable summary.

## What this branch adds over main

- `skills/coding/pablo-atelier/`: the skill and its five scripts (kernel, goal stage, decision seat,
  machine, pr-body projection). A run drives one approved plan through a closed document: init from
  the goal and the plan, the coverage of the plan by the goal, baseline, plan questions, each sealed
  step guarded and committed on its own, one review round over the committed range, up to two repair
  cycles, verify and complete, plus the closed operations commit, delete, push, rebase,
  global-install and open-pr.
- `skills/coding/pablo-code-review/`, the three review agents and the decision-seat rules the
  runs produced: the gate over a fresh `items.json`, the severity cap for purely documentary
  findings (D30), and now delta rounds with resolution confirmations (D31, below).
- `scripts/check_overlap.py`, `scripts/audit_findings.py`, `docs/conventions.md`: the probability
  floor that turns a seat answer into the conservative label.
- `skills/pi-tooling/decision-delegate/`: when and how to delegate a decision to a classifier.
- `atelier_pr_body.py` and the `pr-body` subcommand: a pure projection of a verified run's ledger
  into the pull-request body behind a white list, with per-section budgets, explicit elision and
  sanitization before any cut. `open-pr` verifies the body equals that projection and publishes
  only the verified bytes.

## Review contract in force

- Round 1 reviews the whole committed range `<baseCommit>..<head>`. Every later round reviews the
  delta `<previous sealed head>..<head>` plus a confirmation row per blocking finding of the
  previous round, carried with composite identity `r<round>:<id>`.
- The repair manifest declares `resolvedFindings`; `repair-start` refuses a manifest that does not
  name exactly the blocking findings of the round that blocked. A blocking round seals the findings
  it leaves in the review record.
- `review-record` requires one confirmation row per expected finding (`resolved` or `open`): a
  missing or unknown row is `REVIEW_BLOCKED`, an `open` row blocks the gate and is carried into the
  next repair.
- `verify` and the committed-range containment still measure `<baseCommit>..HEAD` and the approved
  check.
- The pablo-code-review skill takes the confirm list (`prepare --confirm`), merges the coordinator
  judgment file into `items.json.confirmations` (`finalize`) and reports the confirmations
  (`findings`).

## The runs and what each left

| run | end | what it left |
|---|---|---|
| AC-1 | review-recorded, stalled | T60 session case; its own plan omitted the changelog entry |
| AC-2 | review-recorded, stalled | `configured()`, `check_changelog --base`, changelog entry |
| AC-3 | failed, budget | `init` freezes the configuration always |
| AC-4 | failed, budget | runbook aligned; the MEDIUM ratchet became D30 |
| AC-5 | completed/verified | the check tail recorded in the guard detail |
| AC-6 | guarded, stalled | guard exit code and output tail; second pass that cannot grow |
| AC-7 | completed/verified, one repair | second pass that cannot be built reaches the analyst |
| AC-8 | stopped (header declared a directory with a trailing slash) | none; the lesson: a path the change needs is listed without a trailing separator |
| AC-9 | failed, budget | pr-body module and subcommand, 3 commits; round 3 left 1 HIGH + 9 MEDIUM |
| AC-10 | stopped (external commit inside its sealed range) | 1 commit closing 10 findings |
| AC-11 | failed, budget | 3 commits closing AC-10 findings; round 3 left 1 MEDIUM (store-path body file) |
| AC-12 | completed/verified | closes AC-11 findings; suite at 724 cases |
| AC-13 | failed, budget | D31 steps 1 to 3 implemented in 3 commits; round 3 left 4 MEDIUM, all test coverage |
| AC-14 | completed/verified | closes those 4 MEDIUM in place; suite at 737 cases |
| AC-15 | completed/verified, two repairs | D31 steps 4 to 6 (delta rounds, confirmations, review skill); suite at 750 cases |
| AC-16 | blocked, repair-open, rev 11 | D32 step 1 (`ddc1544`); round 1 left B1 on the pr-body decision line |
| AC-17 | completed/verified | closes B1 (`84c05cf`) in place; suite at 1314 cases |
| AC-18 | completed/verified, one repair | D32 steps 2 to 4 in one step (`1b28152`, `37aa30f`); round 1 left 2 HIGH + 6 MEDIUM and one repair cleared them |

## B, the authority in the goal

Implemented on the branch `atelier/plan-b`, in eleven steps from the plan kept beside the session
worklog. The contract it publishes:

- `goal.md` is the authority: one `atelier-goal` fenced block closed to `areaScope`, `forbiddenPaths`,
  `check` and the contiguous `SC-<n>`, read by `parse_goal`, with `GOAL_INVALID` for any defect and the
  human goal gate outside the run.
- Schema 2 is the only request shape: `approvedPlan` is `{sha256, goalSha256}` and carries `steps`,
  schema 1 is refused with `SCHEMA_UNSUPPORTED`, and the free `approval` field is gone from the
  request and from the run document, which now seals `goalText`, `goalSha256` and `coverageDecision`.
- Every step is contained by the goal as well as by its ticket: paths inside `areaScope`, out of
  `forbiddenPaths`, and the goal check in `argv`, `cwd` and `timeoutMs`, or `TICKET_OUTSIDE_GOAL` with
  the reason before any run artifact exists. Repairs pass the same two containments.
- The coverage of the plan by the goal is one question, `goal-coverage` in the `plan` family, decided
  over `goal.md` and `approved-plan.md`: `allow` seals the execution, `deny` fails the run with
  `CONFIRMATION_DENIED`, `uncertain` escalates to pass 2, to the analyst and to a terminal close with
  `needsHuman` and the resume command `decision-human --scope coverage`, and a plan replaced by new
  bytes returns the coverage to `pending`.
- One run is one approved plan: `implement-start --step N` and `implement-record --step N` open the
  sealed steps in order, each with its own guard and commit, and one review round reads
  `<baseCommit>..<head>` with the two-repair budget applied to that round.
- `scripts/atelier_goal.py` adds the read-only `plan-dispatch --goal FILE`, the offline dispatch the
  coordinator hands to `code-planner`; the planners' `O<n>` options are consumed as given.

The cases that pin it run from T166 to T195 under `tests/atelier/`, over the goal fixtures
`goal-*.md` and the coverage fixtures `coverage-*.json`. The suite and the seven offline checks of
`scripts/pre_push.sh` are green on that branch.

## What is still open

1. **Plan 2 steps 5 to 9, `pablo-retro`**: the ledger count with the three-run repetition rule,
   the seal of analyst proposals over seven closed categories, the guardrail inspection that
   finds unwired or broken checks before new ones, the integration as a step after closing the
   atelier, and the publication (README, the T60 gate case in the runner, the cases annex, index
   regeneration and the changelog).
2. **Plan 2 step 4 residue**: the open-pr operation freezes `body` and `bodySha256`, but
   `evidenceSha256` is not recorded in the operation guard or receipt, and the T68 to T70 labels
   do not exist as such (the behavior is covered under other labels).
3. **L3**: `check_changelog.py --base` exists and no hook or CI job calls it.
4. **The review round cost** (diagnosed by the operator, for a later session): a single `MEDIUM`
   from one of the three reviewers blocks the gate, and each repair round re-reads the whole
   range until now, so a test-coverage gap costs a full round and a repair cycle (AC-9, AC-11,
   AC-13). D31's delta rounds and resolution confirmations replace the re-read; whether `MEDIUM`
   should block at all, or whether the reviewers over-report coverage gaps, is still open.

## Defects observed and not fixed

- `probe_commit` searches the history with `git log --fixed-strings --grep=<operationId>`, so an
  operation id such as `C-1` collides with an older commit message and the post-state reads
  unknown (`HUMAN_APPROVAL_REQUIRED`). The runs recovered by re-opening with a unique request id
  as the operation id.
- The kernel accepts a declared area path with a trailing separator; containment compares
  `path == area or path.startswith(area + "/")`, so nothing inside such a path ever matches and
  the guard refuses every file of that directory with `DIFF_OUTSIDE_PATHS` (AC-8).
- A `C-1`-shaped request id reused as an operation id is the same collision as above.

## Where the evidence lives

Run documents, receipts, review work directories and repair plans live beside the pi session that
drove each run, under `atelier/AC-<n>/`, outside this repository. The decisions that bind are
D1 to D21 plus D30, D31 and D32. The plans of D31 and D32 are saved beside that worklog.
