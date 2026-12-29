---
name: pablo-refactor
description: >-
  Run the four-state refactor cycle (freeze, detect, select, plan) over one
  declared scope and return the consolidated plan in the conversation. Use for
  "what should I refactor here", "is a refactor worth it in this change", or any
  ask that names a scope and wants its refactor candidates turned into a plan.
  Drives the refactor-planner agent in its two modes and records every
  transition with a state-machine script that seals the scope and the candidate
  block, takes the partition of that block from the decision seat under the
  `refactor` threshold family, and closes the plan only when its dispositions
  cover the sealed selection exactly. Needs `skill:find-pi-session` to resolve
  the session artifact directory, so install both. [DO NOT] use to apply a
  refactor, to approve or execute plan steps, or when no scope can be declared.
summary: "Freeze, detect, select, plan: the driver of the refactor cycle."
---

# pablo-refactor

Drive one refactor cycle over one declared scope. Freeze the scope, seal the candidate block a
detection run finds in it, record the partition the decision seat decides over that block, and close
the plan the agent writes from the selected rows. `refactor-planner` is dispatched twice, once in
`mode: detect` and once in `mode: plan`; four transitions of the state machine sit around and
between those two dispatches.

The agent writes the candidate block and the plan as its own reports, in the `reports/` directory of
its session's artifact directory, and answers with each report path alone. The cycle hands the path
it returned to the machine, which reads the document there and seals it. Those reports are the
deliverable.

## Session artifact directory

Resolve the artifact directory once, at the start of the pass, with the script that
`skill:find-pi-session` owns:

```bash
python3 <find-pi-session-dir>/scripts/find_pi_session.py --create
```

Use the printed path literally wherever `<artifacts-dir>` appears below; shell variables do not
survive across tool calls. An exit `2` means the session is not known: report it and stop.

## The machine

The machine walks `freeze`, `detect`, `select`, `plan`, in that order, and a directory with no
`refactor-state.json` holds the state before the first transition, `none`.

| State | Recorded by | What it holds |
|---|---|---|
| `none` | no file | no cycle has started in this directory |
| `freeze` | `freeze` | the sealed scope, its mode and the four `conventions` facts |
| `detect` | `detect` | the sealed candidate block and its seal |
| `select` | `select` | the partition the decision seat decided: both halves, every sealed id in one of them |
| `plan` | `plan` | one disposition per selected candidate; the cycle is closed |

Read it with `status`, or with `status --json` for the whole document, which is where the
`conventions` of a plan dispatch come back from. The state lives in
`<artifacts-dir>/refactor-state.json`, and the script writes that file and nothing else.

A **state** is the machine's; a **mode** is the agent's. `refactor-planner` has `mode: detect` and
`mode: plan`; the machine has `freeze`, `detect`, `select` and `plan`. The two vocabularies never
mix: a mode names a dispatch, a state names a recorded position.

One cycle moves, in this order: `freeze`, the detection dispatch, `detect`, the selection the
decision seat decides, `select`, the planning dispatch, `plan`.

```bash
python3 scripts/refactor_machine.py <artifacts-dir> status
python3 scripts/refactor_machine.py <artifacts-dir> status --json
```

Exit `0` reports the state, `2` means the state file cannot be parsed.

## freeze

Declare exactly one selector branch, read off what the user asked, never both:

- `diff`, when the user named a change: a branch, a commit range or a patch. Write the diff text to
  `<artifacts-dir>/refactor-diff.patch`, name that file with `--diff-file`, and pass the spec the
  user named in `--diff-spec`.
- `area`, when the user named a place. `--granularity` takes `function`, `class`, `module` or
  `repository`, and `--target` repeats once per target: `<path>:<symbol>` for `function` and `class`,
  an existing path for `module` and `repository`. For `repository` the driver seals with `--target .`
  and dispatches the target to the agent as `""`, the form its echo writes.

Then produce the four `conventions` facts in `<artifacts-dir>/refactor-conventions.json`, each with
`value` and `evidence` as `path:line`: `test_framework`, `test_layout_naming`,
`source_layout_naming`, `full_suite_command`. Where a fact does not exist, its value is `none` and
its evidence is the line that shows the absence. Read only manifests and tests for this: the facts
describe how the repository is laid out and how its suite runs, and nothing else answers that.

```bash
python3 scripts/refactor_machine.py <artifacts-dir> freeze --mode diff \
  --diff-spec <path | a..b | "current branch"> \
  --diff-file <artifacts-dir>/refactor-diff.patch \
  --conventions <artifacts-dir>/refactor-conventions.json

python3 scripts/refactor_machine.py <artifacts-dir> freeze --mode area \
  --granularity <function|class|module|repository> --target <target> [--target <target>...] \
  --conventions <artifacts-dir>/refactor-conventions.json
```

Keep the `sealed` value it prints: it is the seal every later dispatch carries, and the seal the
plan echoes.

## detect

Dispatch `refactor-planner` in `mode: detect` with the scope the freeze sealed: the branch, its spec
or its granularity and targets, and its `sealed` value. The dispatch carries no `candidates`, and
nothing else in it defines the scope. It also carries `references:`, the directory holding the
agent's own reference files: resolve it once from where the agent is installed
(`~/.pi/agent/agents/refactor-planner/references/`) and never guess a different one; when it is not
there, ask the caller for the path and stop, because a detect dispatch without it comes back
BLOCKED.

The dispatch is the block the agent's own prompt declares, field for field:

```
mode: detect
selector:
  diff: { mode: diff, diff: <branch, range or diff path>, sealed: <the seal freeze printed> }
  area: { mode: area, granularity: <function|class|module|repository>, targets: [<target>], sealed: <the seal freeze printed> }
references: <the directory resolved above>
repo: <the tree the agent reads>
validate: <the command that validates the candidate block, naming no path>
```

Exactly one selector branch, its `sealed` value as printed, and no other field that defines scope.

The agent writes the candidate block as its own report, in the `reports/` directory of its session's
artifact directory, and answers with the report path alone, one line. No dispatch carries a path:
the `validate:` line names the validator command only, the caller's parser for that block written
into the line verbatim, and the agent appends its report path as the command's last argument and
corrects the lines the exit `1` names until the command passes. This driver writes no validator of
its own, and a dispatch with no `validate:` line leaves no report to read: the block then travels in
the agent's message.

The block is the report at the path the agent returned, so there is no row to transcribe: the
coordinator hands that path to the machine, which reads the markdown block as it stands, and the
seal covers its bytes.

The block is not a function of the seal: two runs over the same sealed scope can return a different
set of rows, because a cue is a starting point and the judgement is the run's. Present the block as
it came back and treat it as this run's result; a caller that needs the same rows twice keeps the
sealed block instead of running detection again.

```bash
python3 scripts/refactor_machine.py <artifacts-dir> detect \
  --candidates <returned path>
```

An empty block is a result like any other: `detect` accepts it, and the cycle still runs to `plan`.

## select

The decision seat decides the selection: the decision model that answers each question of the cycle
under one frozen threshold family. Every sealed candidate row is one question, its id the `RF-n` of
the row, under the threshold family `refactor`: `allow` when the candidate is worth planning in this
run, `deny` when it stays out of the refactor plan of this run. The question carries the row as the
seal holds it: its id, its category, its priority and its evidence. The partition is read off the
labels and never off prose: `selected` holds every id labelled `allow`, `not_selected` every id
labelled `deny`.

A question the seat leaves open travels through the escalation the caller runs, and the labels it
settles into are the whole partition. Record the complete partition in
`<artifacts-dir>/refactor-selection.json`: both halves, `selected` and `not_selected`, with every
sealed id in exactly one of them.

```bash
python3 scripts/refactor_machine.py <artifacts-dir> select \
  --selection <artifacts-dir>/refactor-selection.json
```

When the selection changes, rewrite the file with the new partition and run `select` again: it runs
from `detect` or from `select`, so a revised partition needs no new cycle.

## plan

Dispatch `refactor-planner` in `mode: plan` with the scope the freeze sealed, the candidates the
selection kept, verbatim from the sealed block, and the `conventions` that `status --json` returns.
The dispatch is the block the agent's own prompt declares:

```
mode: plan
selector:
  diff: { mode: diff, diff: <the same spec>, sealed: <the same seal> }
  area: { mode: area, granularity: <the same granularity>, targets: [<the same targets>], sealed: <the same seal> }
candidates: <the selected RF-n rows, verbatim>
conventions: <the four facts status --json returns>
repo: <the tree the agent reads>
validate: <the command that validates the plan, naming no path>
```

`conventions` travels because this driver froze them; the agent plans without them when a caller
invokes it directly, marking each fact it would have named `[UNVERIFIED]`.

Here too the plan is the agent's own report: it writes the complete plan, `## PLAN` then
`## TECHNICAL` with the candidate disposition table, in the `reports/` directory of its session's
artifact directory, appends that report path to the command the `validate:` line names, corrects the
plan until the command passes, and answers with the report path alone. The coordinator hands that
path to the machine, which reads the disposition of every selected candidate off the table, so there
is no manifest to extract and no row to copy:

```bash
python3 scripts/refactor_machine.py <artifacts-dir> plan \
  --plan <returned path>
```

The report at the path the agent returned is the plan the cycle closes: the machine records the
dispositions its table spells, and the plan itself has one home, that report.

The plan's ordered steps group the selected candidates by area into few large steps with disjoint
paths: one step carries every candidate whose root cause sits in the same area, and a step declares
no path another step of the plan declares.

## In the atelier

`pablo-atelier` is a caller that opens this cycle once per run, in `<run-dir>/refactor/`. It opens
the stage between the commit of the last sealed step and `review-start`, and never after a repair.
The four states of the machine run unchanged in that directory, the selection is the decision
seat's under the `refactor` threshold family, and the stage's closure is its own committed attempt,
not the run's open one. No dispatch names a report path: the agent writes its report in the `reports/`
directory of its own session, outside the repository the run edits, and the coordinator hands the
returned path to the machine.

## Rejections

A rejection is a stop, never a warning to carry forward.

- Exit `1`: a guard was violated. Report the message the script printed, literally, correct the data
  it names, the state, the conventions, the candidates, the partition or the dispositions, and run
  the same command again. No later transition runs on a refused one.
- Exit `2`: the invocation or the environment is wrong. Correct the command, the path or the
  document it could not read, and run it again.

## Never

- Never detect, plan, measure or apply a refactor here. The detection law and the planning law live
  in the agent that owns them, and this driver registers transitions and relays artifacts.
- Never dispatch the agent before the transition that opens its run is registered: `freeze` before
  a detection dispatch, `select` before a planning dispatch.
- Never restate the detection or the planning law in this file: no category rows, no thresholds, no
  filter rows, no plan steps, no seams.
- Never treat a presented block as an accepted one.
- Never edit the state file by hand: the script is its only
  writer.
- Never open a second cycle in one artifact directory. Archive `refactor-state.json` first, and let
  `freeze` start the next cycle in a clean directory.
