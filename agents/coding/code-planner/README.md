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
- a rename, a reformat or another mechanical edit with no decision in it. That is an edit, not a plan.
- an apply-or-not verdict, a risk assessment or a merge gate. The review lane owns those.
- a non-code deliverable, a task list or a document. `planner` owns those.

## How to invoke it

Hand it the objective, the repository the reads run against, and what the change is for. It derives
the rest: the files to read, the reuse to check and the test seams to propose. It plans against the
tree it is given and never changes directory into it. A dispatch may add a `validate:` line with the
command that parses the plan; the line names no path, and the agent appends the report path as the
last argument of that command.

## What it produces

`## PLAN` holds the requirements, the single `Coverage:` line that pairs each one with the steps
covering it, the conventions the dispatch froze, what stays out of scope, and the steps in execution
order. The steps are one fenced block, whose info string is `atelier-steps`, one step per line and
never wrapped:

```atelier-steps
N. <action> — where: <path[:line]>[, <path[:line]>…] — covers: <C> — depends on: <M[,M]|none> — seam: <seam|none> — tests: <T1,T2|none> → verify: <check>
```

That block is the declaration a run reads: the steps are numbered `1..N` densely in execution order,
the number is the position of the line, no slot value carries `—` or `→`, `action` names the behavior
in `mode: tdd` and the structure in `mode: refactor`, `covers:` is one token `Rk`, and `depends on:`
names the earlier steps whose writes the step assumes, comma separated, or `none`. A step's `where:`
is its declared path list, one repository path per entry, and that list is the step's `allowedPaths`.
Independent steps of the DAG declare disjoint paths, so the coordinator opens them in one attempt and
dispatches them in one turn, one executor per step; a step that shares a path with another waits for
it in `depends on:`. `fragment:` and `agent:` are the two optional slots the parser reads between
`tests:` and `verify:`: the first names the documentation fragment the step writes inside its
declared paths, the second picks the executor out of `code-implementer` and `worker`. Step
documentation goes to a declared `fragment:` instead of a shared document, and the plan closes with
an `agent: worker` step that declares the fragments' paths, joins them and deletes them. `seam: none`
and `tests: none` are admitted only for an `agent: worker` step. A plan carrying no `atelier-steps`
block, more than one, or a line outside that grammar is rejected where it is read. When the goal
admits `CHANGELOG.md` inside its area and outside its forbidden paths and declares a `finalCheck`
or `finalChecks`, a step that changes a path keeps its `CHANGELOG.md` entry in its declared
`fragment:` and leaves `CHANGELOG.md` to the final `agent: worker` join step, which declares
`CHANGELOG.md` in its own `where:`, writes one entry per changed path, joins the entries and
deletes the fragments, so `CHANGELOG.md` stays out of every other step's `where:` and ready
disjoint steps remain disjoint and open in one attempt; the whole-change changelog check runs
from the goal's `finalCheck` or `finalChecks`, never from the step `check`. A goal constraint that
forces one path into every step is named in one line of `## TECHNICAL` with the path and the
success criterion that forces it, and those steps share the path, so no batch of that repository
opens in one attempt and each later step waits in `depends on:`; when the goal admits
`CHANGELOG.md` and its step `check` enforces the changelog over the committed range and declares
no final check, that constraint forces `CHANGELOG.md` into every path-changing step's `where:`, so
each step records its own entry there, and serializes those steps in `depends on:` instead of the
fragment deferral.

A repair plan's findings are grouped by area into few large steps: one step carries every finding
whose fix sits in the same area, and every repair step is bounded by the goal area and the union of
the sealed plan and the refactor alone, whatever number it carries.

`## TECHNICAL` holds the evidence, the rejected alternative, the `D<n>` lines, the contracts as
signatures and data shapes, the test lines grouped by seam, the acceptance scenarios and the risks
with their mitigation.

When another plan covers the same paths, the behavior change lands first and this plan reads the
result; a plan never widens the writing set of the other one.

A step without a test line or without `verify:` does not ship, and every seam leaves the run as a
proposal.

## What the caller keeps

- The plan. The agent writes the complete plan with the `write` tool to
  `<artifacts-dir>/reports/code-planner-<n>.md` in its own session, the directory resolved from
  `PI_SESSION_FILE`, or from `PI_SESSION_ID` with no session file, and its last message is the report
  path alone, one line. A dispatch's `validate:` line names no path: the agent runs that command over
  the report, corrects the lines an exit `1` names and answers with the same single line. The report
  on disk is the deliverable, and the caller seals it. A run that ends `BLOCKED` writes no report and
  returns that text verdict as its message.
- The seams. The plan proposes them and never confirms them. The caller writes one literal line per
  seam, `seam confirmed: <seam>`, copying the identifier the step's `seam:` slot holds, and puts it
  in the dispatch of the step that observes it. `seam: none` and `tests: none` are admitted only for
  an `agent: worker` step, which needs no `seam confirmed:` line.
- The options. An `O<n>` is the caller's to replace; the plan is built on its recommended option,
  tagged `[ASSUMED]`, and the caller may pick another one before dispatching the implementation.

## What it never does

- Write, edit or apply anything in the tree it plans, and write a file outside the report path of its
  own session: a request to persist the plan is answered with the report path already delivered, and
  the caller seals that file.
- Confirm its own seams, drop the recommendation of an `O<n>` or reopen a decision the caller
  recorded.
- Plan outside the objective it was handed, or name a path the change does not need.
- Claim red or green without a real run: the plan is a plan for future runs.

## Mistakes worth avoiding

- Reading a proposed seam as confirmed. The executor returns `STOP-1` until the caller states it.
- Reading the plan out of the final message. That message is the report path alone, one line, and the
  plan is the report file at that path.
- Dispatching two steps at once. One dispatch carries one step; a second step is a second dispatch.
- Sending the plan and the code in the same request. The planner is read-only by contract.
- Treating an `O<n>` as settled for every caller because the plan completed on its recommendation.
