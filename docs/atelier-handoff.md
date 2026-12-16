# Atelier handoff

State of `pablo-atelier` after the pr-body step and the first half of the review-contract change.
Written on 2026-12-16 for the next session. The operational detail (session ids, run artifacts,
plans) lives in the session worklog outside this repository; this file is the portable summary.

## What this branch adds over main

- `skills/coding/pablo-atelier/`: the skill and its four scripts (kernel, decision seat, machine,
  pr-body projection). A run drives one approved plan step through a closed document: init,
  baseline, plan questions, implementation, objective guards (area, context, check), a commit
  decided by the decision seat, a review round through `pablo-code-review`, up to two repair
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

## What is still open

1. **D31 step 7**: let `pr-body` project a ledger whose review record read a delta range
   (`rangeBase`, `confirms`, `objective == rangeBase..head`); one case; the lock is the ledger
   fixture and the invariants in `atelier_pr_body.py`.
2. **D32, the decision seat**: the plan is written but not implemented. Model answers only
   `allow`/`deny`, `uncertain` is computed by code from the threshold; the question text carries
   measured facts instead of hashes and counts; one threshold per family frozen at init
   (plan and commit 0.70, push and open-pr 0.85, delete, rebase and global-install 0.93, each
   overridable by `ATELIER_DECISION_THRESHOLD_<KIND>`, the retired single name refused); the
   state carries metadata and diff only and the questions travel once.
3. **Plan 2 steps 5 to 9, `pablo-retro`**: the ledger count with the three-run repetition rule,
   the seal of analyst proposals over seven closed categories, the guardrail inspection that
   finds unwired or broken checks before new ones, the integration as a step after closing the
   atelier, and the publication (README, the T60 gate case in the runner, the cases annex, index
   regeneration and the changelog).
4. **Plan 2 step 4 residue**: the open-pr operation freezes `body` and `bodySha256`, but
   `evidenceSha256` is not recorded in the operation guard or receipt, and the T68 to T70 labels
   do not exist as such (the behavior is covered under other labels).
5. **L3**: `check_changelog.py --base` exists and no hook or CI job calls it.
6. **B, the authority in the goal**: plan only. Plan approval is still a prose field in the run
   request. The plan adds a closed projection in `goal.md`, coverage of success criteria decided
   by the seat, per-goal containment of paths and check, and the retirement of the free
   `approval` field.
7. **The review round cost** (diagnosed by the operator, for a later session): a single `MEDIUM`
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
- The seat still splits its mass over three options while a threshold of 0.70 applies, which is
  what D32 removes.

## Where the evidence lives

Run documents, receipts, review work directories and repair plans live beside the pi session that
drove each run, under `atelier/AC-<n>/`, outside this repository. The decisions that bind are
D1 to D21 plus D30, D31 and D32. The plans of D31 and D32 are saved beside that worklog.
