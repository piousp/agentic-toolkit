# Parallelism in the atelier

## What already exists

- The plan is a DAG: every line of the `atelier-steps` block declares `depends on: <M[,M]|none>`,
  `init` derives `dependsOn` from it, and `implement-start --step N` opens a step only when every
  dependency already carries a commit receipt.
- Ready steps whose `allowedPaths` are disjoint may open in the same attempt and be dispatched in
  one turn; overlap is judged inside the repository of the steps, so two steps of different
  repositories never overlap.
- `guard --scope attempt` measures the union of the paths the attempt's sealed steps declare, and
  `commit --step N [--repo NAME]` commits each step separately.

## Open next steps

- A per-repository lock as future design: the tree of a repository is only guarded and committed by
  the run that owns it, so a lock per repository would let a batch of steps of different
  repositories close at the same time. The obstacle is that guard and commit write their receipts
  into the single run document under `run.lock`, so the lock guards that document as much as the
  tree. Leaving the single lock needs a design for the state store (one document per repository or
  transactions per record) or a lock released while a check subprocess runs; `sequence.md` states
  the current behaviour, the per-repository guard and commit serialized by the run lock, and that
  statement stays until the design replaces it.
- Worktrees per step, if steps inside one repository are to run concurrently; without them the
  tree is shared and only disjoint steps of one tree may open in the same attempt.
- Consider running the approved check of each repository in parallel in `baseline` and `verify`,
  if the receipt model admits it: `baseline_check` and `verify_locked` run the approved check of
  each declared repository in a sequential loop and no script of the atelier uses threads or
  process pools.
- The measurement of a real run that observes the parallel batch and the merged fragment (D7): the
  runs `parallelism-1` and `parallelism-2` of 2026-12-27 produced the change in contract and code,
  and both blocked before a clean close, `parallelism-1` on `FRAGMENT_REMAINS` and
  `parallelism-2` on a `WORKSPACE_MISMATCH` at its first publication.

## Measured in cheaper-run-1 (2026-12-26)

- The 11-step plan declares `CHANGELOG.md` in every step's `allowedPaths`, and steps 1, 2, 8 and 10
  also share `SKILL.md`, `README.md` or `atelier_machine.py`. Every pair of ready steps overlaps, so
  `implement-start` refuses a batch with `STEP_OVERLAP` and the run dispatches 11
  `code-implementer` calls one at a time. Steps 1, 2, 8, 10 and 11 start with `depends on: none`, and
  the smallest overlap between any two of them is `CHANGELOG.md`.
- Cause: the goal required every behaviour change to update `SKILL.md`, `README.md`, `references/`
  and `CHANGELOG.md` in the same commit, so `code-planner` put the shared documents in every step.
  One shared file is enough to serialise the whole plan.
- Cost of serialising: each step pays its own cold-start `code-implementer` and its own
  `implement-start`/`implement-record`/`guard`/`commit` turns; the plan's width never helps.
- Levers, in order of value: keep the shared documents (`CHANGELOG.md`, `SKILL.md`, `README.md`) out
  of per-step `allowedPaths` and land them in one final doc step; tell `code-planner` in its
  AGENT.md to emit independent DAG branches with disjoint `allowedPaths` whenever the work allows;
  have `atelier-master` open every ready disjoint step and dispatch all of them in one turn (the
  contract already allows it); and only then consider per-step worktrees for concurrency inside one
  repository.
- A goal constraint that forces a shared file into every step should say so, because it silently
  turns the DAG back into a chain.

## Settled by the parallelism change (2026-12-27)

- Parallel dispatch: `atelier-master` opens every ready disjoint step of one attempt and dispatches
  all of them in one turn, one executor per step, in the plan, the repair cycle and the refactor
  stage; two steps whose paths overlap are refused with `STEP_OVERLAP`, so a batch of one tree
  holds only disjoint steps.
- Fragment join: each step's documentation goes to a declared `fragment:` inside its declared
  paths, a final `agent: worker` step joins the fragments and deletes them, and `verify` refuses
  with `FRAGMENT_REMAINS` while a declared fragment survives in the committed head tree.
- Deferred measurement: the real atelier run that would observe the parallel batch and the merged
  fragment is deferred to a later piece of work; this change closes in contract, code and suite.
