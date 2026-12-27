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

## What limits it today

- `code-planner` tends to produce linear chains: the plan that implemented multi-repository support
  numbered its steps 1..12, each depending on the previous one, so no ready batch ever had more
  than one step.
- `atelier-master` dispatches one `code-implementer` per step, one after another, even when the
  contract allows a batch in one turn.
- Steps run without worktrees, and the guard and the commit stay serialized by the run lock.
- `baseline` and `verify` run the approved check in each declared repository sequentially.

## Next steps

- Encourage `code-planner` to emit independent branches in the DAG, typically one per repository,
  whenever the work allows them.
- Have `atelier-master` open every ready disjoint step with `implement-start` and dispatch all
  their dispatches in one turn.
- Decide whether the per-repository guard and commit can leave the single run lock, or stay
  serialized by design.
- If steps inside one repository are to run concurrently, add worktrees per step; without them the
  tree is shared.
- Consider running the approved check of each repository in parallel in `baseline` and `verify`,
  if the receipt model admits it.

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
