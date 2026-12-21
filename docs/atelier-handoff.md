# Atelier handoff

State of `pablo-atelier` after the recovery work (PR #29), the planner split (PR #30) and the lens
scoping (PR #31), plus the follow-ups this branch closes. Written on 2026-12-21 for the next session.
The operational detail (session ids, run artifacts, plans) lives in the session worklog outside this
repository; this file is the portable summary.

## What is in force

- `skills/coding/pablo-atelier/`: the skill, its five scripts (kernel, goal stage, decision seat,
  machine, pr-body projection) and four references read on demand. One run is one approved plan along
  the chain task → `goal.md` → `plan-dispatch` → coverage → run → draft PR.
- `goal.md` is the authority: one closed `atelier-goal` fenced block (`areaScope`, `forbiddenPaths`,
  `check`, contiguous `SC-<n>`), read by `parse_goal`, `GOAL_INVALID` for any defect, human goal gate
  outside the run.
- Schema 2 is the only request shape: `approvedPlan` is `{sha256, goalSha256}` and carries `steps`,
  numbered `1..N`; schema 1 is `SCHEMA_UNSUPPORTED`. Steps and repairs are contained by the goal
  (`TICKET_OUTSIDE_GOAL`) before any artifact exists.
- The coverage of the plan by the goal is one seat question (`goal-coverage`, family `plan`): `allow`
  seals the execution, `deny` fails with `CONFIRMATION_DENIED`, `uncertain` escalates through pass 2,
  the analyst round and `decision-human --scope coverage`.
- One run drives every sealed step (`implement-start --step N`), each with its guard and its commit
  through the closed operation contract (`commit`, `delete`, `push`, `rebase`, `global-install`,
  `open-pr`).
- Recoverable stops (D40–D42): a spent repair budget no longer kills the run, `verify` admits a gate
  that still blocks after two repair cycles and its findings reach the PR body; one bounded extra
  analyst round runs before `NEEDS_HUMAN`; the check fingerprint hashes the verdict, never the streams.
- Review contract: round 1 reads the whole committed range, later rounds read the delta plus one
  confirmation row per blocking finding (`r<round>:<id>`), `verify` measures `<baseCommit>..HEAD`.
- Runbook and references: `SKILL.md` under 500 lines; the decision configuration, label and escalation
  rules, per-kind operation guards and pull request body contract live in `references/`.

Decisions that bind: D1 to D21 plus D30, D31, D32 and D38 to D50 (the session worklog holds the
mirror).

## The AC series with the goal-driven machine

| run | end | what it left |
|---|---|---|
| AC-19 | stalled at the step 1 commit | `WORKSPACE_MISMATCH` because the fingerprint hashed pytest's stdout (D46); step 1 committed by hand |
| AC-20 | stalled at the step 1 commit | same block because the plan put the fix in step 7 (D47); plan reordered, step 1 committed by hand |
| AC-21 | stalled at `repair-recorded` | seven steps committed, repair of round 1 landed; the attempt guard measured one step's ticket instead of the union (D48); repair committed by hand |
| AC-22 | completed, verdict `verified` | first successful run of the series: two steps plus a one-step repair, round 2 clean (M1 confirmed `resolved`); it closed before its declared `push` and `open-pr` (D50) |

## Closed on this branch

- `complete` refuses while a publication operation the manifest declared is still pending (D50).
- `probe_commit` matches the exact `[<operationId>]` marker instead of a `--grep=` substring (D49).
- `open-pr` records `evidenceSha256` in its guard and in its receipt.
- A declared area path with a trailing separator is normalized before containment (AC-8).
- `docs/conventions.md` and `docs/installation.md` say eight offline checks, as `AGENTS.md` already did.
- The non-blocking residue of AC-21 and AC-22: duplicated path-union helper, `M guard` row in the
  command table, guard-versus-verify symmetry for repair `contextPaths`, the weak T239 assertion and
  the triplicated preamble of T262 and T264, the two stale runbook line references.
- `scripts/check_changelog.py --base` runs in CI on a pull request, against the base of the range.

## What is still open

1. **`pablo-retro`** (D39): not implemented; its plan is rebased against the pytest tree and waits in
   the session worklog. It needs the ledger of AC runs as corpus.
2. **The AC series**: AC-22 is the first completed run; the next runs start from the fixed machine.
3. **Decided on 2026-12-21, not implemented**: a refactor stage between the last sealed step and the
   first review, always active and run once, whose selector is the committed range and whose
   selection the decision seat draws (a new question family, with `skill:pablo-refactor` adjusted so
   it no longer asks a person); and a two-pass review without cycles: pass 1 over the whole
   committed range, one repair plan from `code-planner` when it blocks, pass 2 over the delta, and a
   direct fix bound to a sealed manifest and dispatched to `code-implementer` when pass 2 blocks,
   after which the run verifies and closes. The work runs as one atelier run over itself in a
   worktree.
4. **Deferred** (D38): generalizing the document-versus-code check, and the `SKILL.md` size budget as
   an automated check.

## Traps that are known

- The goal check must be deterministic in its verdict; the receipt still records the tail of both
  streams.
- `operation-open --kind commit` uses the `--request-id` as the operation id: use unique ids per run
  (`AC22C2` and the like).
- A repair plan numbers its steps `1..N`, and each step may only touch the `allowedPaths` of the
  sealed step with the same number; a repair covering several sealed steps needs contained filler
  steps.
- `M decision-human` is the escape; an analyst row with `Verified` after an uncertain pass closes the
  question.
- `docs/` is outside the `areaScope` of the goals used so far: no run edits it.

## Where the evidence lives

Run documents, receipts, review work directories and repair plans live beside the pi session that
drove each run, outside this repository. The last session worklog holds D38 to D50, its handoff, the
rebased plan of `pablo-retro` and the AC-19 to AC-22 artifacts.
