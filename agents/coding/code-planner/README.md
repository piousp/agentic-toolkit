# code-planner

Read-only planner for an objective whose deliverable is a change to files in a code repository. It
returns a complete `PLAN` / `TECHNICAL` pair with the reuse it found, the decisions it took, the
contracts the change leaves behind, the seams it proposes and the tests each step carries. It never
writes code, never applies a change and never marks a step done.

## When to use it

Dispatch it when the behavior has to change and the shape of the change is not settled: a feature,
a fix whose boundaries are unclear, a module that needs both a new contract and a new caller.

Do not dispatch it for:

- a restructure whose behavior stays the same. That is [refactor-planner](../refactor-planner/AGENT.md),
  which measures candidates instead of planning new behavior.
- a step that is already planned. That is [code-implementer](../code-implementer/AGENT.md).
- an apply-or-not verdict, a risk assessment or a merge gate. The review lane owns those.
- a non-code deliverable, a task list or a document. `planner` owns those.

## How to invoke it

Hand it the objective, the repository the reads run against, and what the change is for. It derives
the rest: the files to read, the reuse to check and the test seams to propose. It plans against the
tree it is given and never changes directory into it.

## What it produces

`## PLAN` holds the decisions in order: the steps, each in the line
`N. <action> — where: <path:line> — covers: Rk — depends on: <M|none> — seam: <seam> — tests: <T1,T2> → verify: <check>`,
the acceptance scenarios and the test lines grouped by seam.
`## TECHNICAL` holds the evidence, the rejected alternative, the `D<n>` lines, the contracts as
signatures and data shapes, and the risks with their mitigation.

A step without a test line or without `verify:` does not ship, and every seam leaves the run as a
proposal: the caller confirms it, and the confirmed seam is the literal line
`seam confirmed: <seam>` in the executor's dispatch.

## What it never does

- Write, edit or apply anything. The plan is returned in the conversation, never saved by the agent.
- Confirm its own seams, answer its own `Q<n>` lines or reopen a decision the caller recorded.
- Plan outside the objective it was handed, or name a path the change does not need.
- Claim red or green without a real run: the plan is a plan for future runs.

## Mistakes worth avoiding

- Reading a proposed seam as confirmed. The executor returns `STOP-1` until the caller states it.
- Dispatching two steps at once. One dispatch carries one step; a second step is a second run.
- Sending the plan and the code in the same request. The planner is read-only by contract.
- Treating a `Q<n>` as answered because the plan completed on its conservative answer.
