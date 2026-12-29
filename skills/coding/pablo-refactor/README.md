# pablo-refactor

The driver of one refactor cycle. It declares a scope, seals it, has the refactor candidates in that
scope detected, records which of them the decision seat selected for planning, and closes the plan.
The script writes a single state file, and the artifact directory also holds the documents each state
needs: the diff and the conventions the caller writes, the partition the decision seat decided, and
the report paths the agent returned for the candidate block and for the plan, which live in the
`reports/` directory of the agent's own session.

The work of finding candidates and the work of planning from them belong to
[`refactor-planner`](../../../agents/coding/refactor-planner/README.md), which runs in two modes.
This skill is the caller: it holds the cycle together, seals each artifact so a later dispatch cannot
quietly mean something else, and refuses to move on before the previous transition is recorded. The
[`SKILL.md`](./SKILL.md) is what an agent loads; this file is the guide for a person reading the
skill before using it.

## When to use it

Ask for this skill when a scope can be named and the question is what to restructure inside it:

- "what should I refactor here", with a directory, a module or a symbol in the same breath;
- "is a refactor worth it in this change", with a branch, a range or a patch in the same breath;
- any ask that wants candidates turned into an ordered plan with tests and a `verify:` per step.

A cycle needs a scope it can seal. When the ask names no place and no change, there is nothing to
freeze, and the honest answer is a question back, not a run.

Two kinds of request belong elsewhere. When the refactor has to be applied, that is
[`code-implementer`](../../../agents/coding/code-implementer/README.md), one approved step per
dispatch; this cycle stops at the plan and approves nothing. When the request wants a pull-request
verdict, or wants new code rather than a restructure of existing code, it belongs to another pass
altogether: `code-reviewer` judges a diff, and the planner states the part it owns and drops the
rest.

## The machine

Four transitions over one scope, in a fixed order, with the state recorded in
`<artifacts-dir>/refactor-state.json`:

```mermaid
flowchart LR
    n([none]) -->|freeze| F["freeze: scope sealed"]
    F -->|detect| D["detect: candidate block sealed"]
    D -->|select| S["select: seat partition"]
    S -->|plan| P["plan: coverage exact, terminal"]
    D -.->|illegal: no registered selection| P
    F -.->|illegal: no sealed block| S
    S -.->|illegal: re-freeze needs a new cycle| D
```

`select` is the decision seat's: one `allow`/`deny` question per sealed candidate row under the
threshold family `refactor`, and the partition the labels spell is what the machine records. No run
of this cycle picks a candidate on its own. The dotted edges are the transitions the script refuses;
each one prints its message and exits `1`, and no state changes.

| Attempted transition | Message the script prints | Exit |
|---|---|---|
| `freeze` in a directory that already holds a cycle, in any state | `refactor-machine: a machine already exists in this directory (state: <state>); archive refactor-state.json to start a new cycle` | 1 |
| `select` from `freeze`, with no sealed block to partition | `refactor-machine: illegal transition: select runs only from detect or select, the machine is in freeze` | 1 |
| `select` with a partition that leaves a sealed id in neither half | `refactor-machine: the partition is incomplete: <id> is in neither half` | 1 |
| `select` naming an id that is not in the sealed block | `refactor-machine: the selection names <id>, which is not in the sealed block` | 1 |
| `select` with an id in both halves of the partition | `refactor-machine: <id> appears in both halves of the partition` | 1 |
| `plan` from `detect`, with no registered selection | `refactor-machine: illegal transition: plan runs only from select, the machine is in detect; a registered selection is required before plan` | 1 |
| `detect` from `select` or from `plan`, which asks for a new block instead of a new cycle | `refactor-machine: illegal transition: detect runs only from freeze, the machine is in <state>` | 1 |
| `plan` from `plan`, after the cycle closed | `refactor-machine: illegal transition: plan runs only from select, the machine is in plan` | 1 |
| `freeze` with both selector branches at once | `refactor-machine: the exclusion is violated: pass exactly one selector branch, diff or area` | 1 |
| `freeze` without one of the four `conventions` facts | `refactor-machine: conventions is missing the fact: <fact>` | 1 |
| `plan` whose disposition rows do not match the registered selection or the sealed block | `refactor-machine: coverage mismatch: <the row and the way it disagrees>`, `refactor-machine: disposition for <id> is neither dispatched nor deferred` | 1 |
| `detect` over a candidate row that carries no id, no category or no evidence, an id that is not `RF-<n>`, a priority other than `P1`, `P2` or `P3`, or an id the block already gave | `refactor-machine: candidates[<n>] ...`, `refactor-machine: candidate id <id> appears twice` | 1 |
| any transition whose input cannot be read or parsed | `refactor-machine: cannot read <path>`, `refactor-machine: invalid JSON in <path>`, `refactor-machine: cannot parse the state file <path>` | 2 |

Exit `0` is the accepted transition. `1` is a violated guard and `2` an invocation or an environment
problem; after either, the correct next move is to correct the input and run the same command again,
never to continue with the next transition.

## A cycle, step by step

The artifact directory is the session directory, resolved once with
[`find-pi-session`](../../pi-tooling/find-pi-session/SKILL.md) and used literally wherever
`<artifacts-dir>` appears. Every input document the caller writes lands in it, the
[script](./scripts/refactor_machine.py) writes only `refactor-state.json` there, and the candidate
block and the plan come back as the report paths the agent returns from its own session.

1. **Freeze the scope.** Pick exactly one selector branch from the ask. On the `diff` branch, write
   the diff text to `<artifacts-dir>/refactor-diff.patch`. On either branch, write the four
   `conventions` facts to `<artifacts-dir>/refactor-conventions.json`, each with its `path:line`
   evidence, and `none` with the evidence of its absence when a fact does not exist.

   ```bash
   python3 scripts/refactor_machine.py <artifacts-dir> freeze --mode area \
     --granularity module --target scripts \
     --conventions <artifacts-dir>/refactor-conventions.json
   ```

   Leaves `refactor-state.json` in state `freeze`, holding the selector, its `sealed` digest and the
   `conventions`, and prints that digest.

2. **Detect.** Dispatch `refactor-planner` in `mode: detect` with the sealed scope, and a
   `validate:` line that names the validator command only, with no path. The agent writes the
   complete candidate block as its own report, in the `reports/` directory of its session's artifact
   directory, appends that report path to the validator command, corrects the lines the exit `1`
   names until it passes, and answers with the report path alone. There is no row to transcribe: the
   coordinator hands the returned path to the machine, which reads the block as it stands.

   ```bash
   python3 scripts/refactor_machine.py <artifacts-dir> detect \
     --candidates <returned path>
   ```

   The machine reads the `RF-n` rows, their category, their priority and their evidence off the
   block, validates them and seals its bytes; the digest it prints is the `candidates_seal`. Leaves
   the state in `detect`, holding the candidate block and its seal. An empty block is accepted and
   closes nothing: the cycle still walks on.

3. **Select.** Ask the decision seat, one `allow`/`deny` question per sealed candidate row under the
   threshold family `refactor`, and write both halves of the partition its labels spell into
   `<artifacts-dir>/refactor-selection.json`, with every sealed id in exactly one of them.

   ```bash
   python3 scripts/refactor_machine.py <artifacts-dir> select \
     --selection <artifacts-dir>/refactor-selection.json
   ```

   Leaves the state in `select`, holding `selected` and `not_selected`. A revised partition is a
   second run of the same command with the same file rewritten; it needs no new cycle, because
   `select` runs from `detect` and from `select`.

4. **Plan.** Dispatch `refactor-planner` in `mode: plan` with the sealed scope, the selected
   candidates and the `conventions` that `status --json` returns, and a `validate:` line that names
   the validator command only, with no path. The agent writes the complete plan as its own report,
   `## PLAN` then `## TECHNICAL` with the candidate disposition table, appends that report path to
   the validator command, corrects it until the command passes, and answers with the report path
   alone. There is no manifest to extract: the coordinator hands the returned path to the machine,
   which reads the disposition of every selected candidate off that table.

   ```bash
   python3 scripts/refactor_machine.py <artifacts-dir> plan \
     --plan <returned path>
   ```

   Leaves the state in `plan`, holding the dispositions, with coverage exact: every selected
   candidate has one row, and no unselected candidate has any. The report at the path the agent
   returned is the plan the cycle closes.

`status` reads the position at any point, and `status --json` prints the whole document, which is
also how a plan dispatch receives the `conventions` sealed at the freeze.

## What it produces

- One consolidated `refactor-planner` plan, the report the agent returned at the path its answer
  names: the disposition per candidate and the ordered steps, which group the selected candidates by
  area into few large steps with disjoint paths, each carrying its `where:`, its seam, its test line
  and its `verify:`, with the open questions and assumptions the plan carries. This is the
  deliverable, and the machine closes the cycle on it.
- One `refactor-state.json` per cycle, the record of four accepted transitions over one scope.
- The input documents the cycle needed, so a later reader can see what was sealed and what was
  partitioned: the diff, the conventions and the partition in the artifact directory, and the
  candidate block and the plan at the report paths the agent returned.

## What it never does

- It never detects, plans, measures or applies a refactor. Those are the agent's runs and the
  executor's runs; the driver seals the reports a validator accepted and records transitions.
- It never dispatches the agent before the transition that opens its run is registered.
- It never picks a candidate itself, and never reads a presented block as an accepted one.
- It never restates the detection law or the planning law: no category rows, no thresholds, no
  filter rows, no plan steps, no seams are written here, because a second copy of a law goes stale
  the first time the law changes.
- It never writes the candidate block or the plan: the agent writes its own report, the dispatch
  names no path, and the driver seals the bytes of the report at the path the agent returned once
  the command accepted it. The state file is the script's, and no hand edit reaches it.
- It never walks back. `plan` is terminal, `detect` runs only from `freeze`, and a scope that turned
  out wrong is a new cycle in a clean directory, not a transition out of the one recorded.

## Mistakes worth avoiding

- Freezing with both selector branches so the cycle can pick one. Both is a refusal, and the refusal
  is the design: one anchor, or no cycle.
- Rebuilding the diff at `detect` time instead of writing it once and sealing that text. A diff that
  changes after the freeze is a different scope, and the digest is what makes that visible.
- Reusing one artifact directory for a second cycle and clearing the state file by hand. The file is
  the record; archiving it is what lets `freeze` start again.
- Editing the candidate block or the plan after its dispatch validated it. The seal covers the
  bytes the file holds, and a row that disagrees with it is refused at `detect` or at `plan`.
- Sending the whole candidate block to the planning dispatch instead of the selected half. The
  disposition rows are checked against the registered selection, not against what the plan happened
  to answer.
- Asking this cycle to apply what it planned. The plan has one home, the report the agent returned,
  and the applying pass is a different artifact.
