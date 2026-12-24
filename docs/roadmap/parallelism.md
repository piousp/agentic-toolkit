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
