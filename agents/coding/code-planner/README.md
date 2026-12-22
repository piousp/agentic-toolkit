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
command that parses the plan and the draft path as its last argument; the plan then goes to that
path and not into the message.

## What it produces

`## PLAN` holds the requirements, the single `Coverage:` line that pairs each one with the steps
covering it, the conventions the dispatch froze, what stays out of scope, and the steps in execution
order. The steps are one fenced block, whose info string is `atelier-steps`, one step per line and
never wrapped:

```atelier-steps
N. <action> — where: <path:line> — covers: <C> — depends on: <M[,M]|none> — seam: <seam|none> — tests: <T1,T2|none> → verify: <check>
```

That block is the declaration a run reads: the steps are numbered `1..N` densely in execution order,
the number is the position of the line, no slot value carries `—` or `→`, `action` names the behavior
in `mode: tdd` and the structure in `mode: refactor`, `covers:` is one token `Rk`, and `depends on:`
names the earlier steps whose writes the step assumes, comma separated, or `none`. `seam: none` and
`tests: none` are not dispatchable. A plan carrying no `atelier-steps` block, more than one, or a
line outside that grammar is rejected where it is read.

`## TECHNICAL` holds the evidence, the rejected alternative, the `D<n>` lines, the contracts as
signatures and data shapes, the test lines grouped by seam, the acceptance scenarios and the risks
with their mitigation.

When another plan covers the same paths, the behavior change lands first and this plan reads the
result; a plan never widens the writing set of the other one.

A step without a test line or without `verify:` does not ship, and every seam leaves the run as a
proposal.

## What the caller keeps

- The plan. A dispatch that carries a `validate:` line names the draft path as the last argument of
  that command: the agent writes the complete plan there, one redirect into that exact path, runs the
  command, corrects the lines an exit `1` names and answers with the single line
  `plan: <path>; validate: ok`. The draft on disk is then the deliverable, and the caller seals it.
  With no `validate:` line the plan travels in the agent's last message and the caller writes it into
  the session's artifact directory before dispatching the first step, because the transcript is the
  only other copy.
- The seams. The plan proposes them and never confirms them. The caller writes one literal line per
  seam, `seam confirmed: <seam>`, copying the identifier the step's `seam:` slot holds, and puts it
  in the dispatch of the step that observes it. A step whose slot says `seam: none` is not
  dispatchable and needs no line.
- The options. An `O<n>` is the caller's to replace; the plan is built on its recommended option,
  tagged `[ASSUMED]`, and the caller may pick another one before dispatching the implementation.

## What it never does

- Write, edit or apply anything in the tree it plans, and write a file outside the draft path a
  `validate:` line names: with no such line the plan is never written to a file, and a request to
  persist it is answered with the `Persistence:` line instead.
- Confirm its own seams, drop the recommendation of an `O<n>` or reopen a decision the caller
  recorded.
- Plan outside the objective it was handed, or name a path the change does not need.
- Claim red or green without a real run: the plan is a plan for future runs.

## Mistakes worth avoiding

- Reading a proposed seam as confirmed. The executor returns `STOP-1` until the caller states it.
- Reading the plan out of the final message of a dispatch that carried `validate:`. That message is
  the single line `plan: <path>; validate: ok`, and the plan is the draft at that path.
- Dispatching two steps at once. One dispatch carries one step; a second step is a second dispatch.
- Sending the plan and the code in the same request. The planner is read-only by contract.
- Treating an `O<n>` as settled for every caller because the plan completed on its recommendation.
