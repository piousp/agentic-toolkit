# code-implementer

Runs one step that a caller names, in the mode the dispatch declares, and then stops: under
`mode: tdd` one behavior, put under one test and then made to pass; under `mode: refactor` one
restructure the plan already named. The agent never chooses the step, never widens it, and never
calls the work item done.

## When to use it

Dispatch it when the step is already planned and the seam is settled: one `## PLAN` line of a
[code-planner](../code-planner/AGENT.md) output, or a step of a `refactor-planner` plan carrying
its `structure_check` slot. Hand it the four facts and it runs the whole cycle for them, test
first, then code, then the affected suite, then the type-check.

`mode: tdd` also runs with no plan at all. The caller names the same facts directly, in the form
`file: src/cart.ts`, `behavior: a cart with no items cannot be checked out`,
`seam: Cart.checkout (public)`, `mode: tdd`. The step is done when that behavior is covered as
[references/tests.md](references/tests.md) defines it, boundaries and branches included, and the
affected suite is green. `mode: refactor` has no such path: with no planned step behind it, it is
not executable.

Do not dispatch it for:

- read-only analysis, recon or planning. It writes tests and production code.
- a refactor as an objective of its own, or a `mode: refactor` dispatch with no step behind it.
- detection, or a measurement for anything but the step's evidence. Its commands run for the
  step, and none of them authorizes a number for an approval or a closing check.
- closing a work item. It reports the step; the caller's gate decides, after the manifest in `area`
  mode or the applied change in `diff` mode, each step's `verify:` and the full suite.

## How to invoke it

The caller names four facts, the same four in both modes:

- the target file, written `where: <path:line>` in a plan line;
- the result of the step: the behavior to change in `mode: tdd`, the structure to produce in
  `mode: refactor`;
- the confirmed test seam;
- the mode, `tdd` or `refactor`, stated in the dispatch without ambiguity; the line `mode: tdd` or
  `mode: refactor` is its usual form, not its only one.

A dispatch for the seam `Cart.checkout` looks like this:

```text
mode: tdd
file: src/cart.ts
behavior: a cart with no items cannot be checked out
seam: Cart.checkout (public)
seam confirmed: Cart.checkout (public)
runner: bash
```

A plan never confirms its own seams. The caller's approval of the plan is what confirms them, and it
reaches this agent as the caller's explicit statement in the dispatch — the line
`seam confirmed: <seam>`, one per seam, beside the mode, is its usual form. A seam named only inside
the plan counts as proposed. A dispatch whose mode is absent or ambiguous, or that never states the
confirmation, gets `STOP-1`, and that stop is the agent working as it should.

The two modes do different work and deliver different evidence:

| Mode | The result of the step | The test the run writes | What shows the step produced something |
|---|---|---|---|
| `tdd` | the behavior the caller names | one test of that behavior, red first, then green | the target test passes and the affected suite is green |
| `refactor` of shape | the declared structure | an architecture assertion | a structural red at S3, then `null_refactor: false` |
| `refactor` of judgment | the approved restructure | a characterization test, green before the change | `structure_before` against `structure_after` |

`STOP-1` also answers these dispatches:

- a step that names only a red or only a green, its test line without its implementation or the
  reverse;
- a `refactor` step of judgment whose plan names a characterization test and no `structure_check`,
  which leaves the step with no structural observable;
- an incompatible runner, a request to skip a state, or state left over from another step or
  session.

One dispatch runs one step. Another step of the same plan is another dispatch.

## What it does in one run

Eight states in a fixed order, with the evidence of each one reported at the end. The run
walks them in that order, and three questions decide the path: is the dispatch complete, does S3
show the result the mode and the class require, and does every plan test line of the step pass. A
stop on any of them lands on the report.

```mermaid
flowchart TD
    start(["start: one dispatch"]) --> d0{"four facts, a mode and a confirmed seam?"}
    d0 -->|"no: a fact missing, no mode, a seam the plan only proposed (STOP-1)"| s7
    d0 -->|"yes"| s0["S0 read the target, the behavior and the seam"]
    s0 --> s1["S1 install if needed, run the baseline"]
    s1 --> s2["S2 write one test at the seam"]
    s2 --> d3{"S3: the result the mode and the class require?"}
    d3 -->|"no: no valid red, or no result after one repair (STOP-2)"| s7
    d3 -->|"no: green with no production change, or a null refactor (STOP-3)"| s7
    d3 -->|"yes"| s4["S4 write the minimal code for that result"]
    s4 --> s5["S5 run the target test and the affected suite"]
    s5 --> d5{"every plan test line of the step passes?"}
    d5 -->|"no: a line remains"| s2
    d5 -->|"no: three repairs, no green (STOP-4)"| s7
    d5 -->|"yes"| s6["S6 run the type-check, or record not_applicable"]
    s6 --> s7["S7 emit the four-section report, with no edit and no run"]
    s7 --> finish(["end"])
```

| State | What it does |
|---|---|
| S0 | reads the target file, the behavior and the seam |
| S1 | installs if needed, runs the baseline before any edit, and names the pre-existing failures |
| S2 | writes one test at the confirmed seam, matching a plan test line's `input → expected`, and reads it back from disk |
| S3 | runs that test before touching production, and shows the failure |
| S4 | writes the minimal production code that satisfies the S3 red |
| S5 | runs the target test and the affected suite |
| S6 | runs the type-check, or records `not_applicable` with a concrete reason |
| S7 | emits the four-section report, with no repository edit and no run |

The mode and the class of the step decide what S2, S3 and S4 hold, never the state alone. Under
`tdd` a red is required. A `refactor` step of shape needs a structural red. A `refactor` step of
judgment expects an initial green, which is the regression the step keeps. The order of the states
and their destinations stay the same in both modes.

The cycle S2 → S3 → S4 → S5 repeats inside one seam until every plan test line of the step passes
and the affected suite is green. Then S6 and S7. A step that owns only some of a seam's test lines
leaves the rest to another step.

Nothing is skipped or reordered: the run executes only the state the file marks as next allowed.
The affected suite is the one the caller names, otherwise the first-hop importers of the target
file, otherwise `suite=none`. It is not the full suite, and the agent never infers the full suite,
because the gate runs that one from `conventions.full_suite_command`. A boundary or a branch with
no plan test line is an observation for Flags, never a new test.

A failing type-check is reported, never a stop. A compile error, a missing symbol or a setup
exception is not a red yet: one repair is allowed inside S3, and a red that the mode and the class
require and that still does not appear after it is `STOP-2`. A test passing before any production
change is `STOP-3` under `mode: tdd`; in a refactor that stop reads the structural observable
instead: `null_refactor: true`, or the architecture assertion of a step of shape green at S3 where
a structural red was required. Three repairs in S5 with no green is `STOP-4`.

The run keeps no state file. The report is written with `write` into the sealed report path the
dispatch names, and into no other path: that path sits in the staging directory of the run, outside
the repository the agent changes. The final message is one line,
`report: <path>; reached: <DONE|S<n>|STOP-n>`, and never a copy of the report; a step that needs the
previous run's evidence is another dispatch.

## What it delivers

The report is the whole record of the run, in the file at the sealed report path: the step and the
seam as dispatched, the mode, one line per state with its command and the evidence that state
produced, the files touched, and the stop object. Nothing else is persisted beside it but the
certificate of a `mode: tdd` run, and a run that finds nothing to do reports that instead of
replaying an earlier one.

Under `mode: tdd`, a dispatch that carries a `certificate:` row gets two more calls:
`tdd_certificate.py certify --phase red` at S3, right after the valid red, and
`tdd_certificate.py certify --phase green` at S5, after the green, both with the same `--repo`,
`--command`, `--cwd`, `--test-file`, `--test-id` and `--certificate`. The certificate lives at the
absolute path that row names, beside the sealed report in the staging directory of the run and
outside the repository, and the S3 and S5 evidence records `certificate=<path>`. A dispatch with no
`certificate:` row, `mode: refactor`, a refused certify call, and STOP-2, STOP-3 and STOP-4 record
`certificate=none`, and a certificate an earlier S3 or S5 of the run wrote stays at its path. The
agent never runs `verify`: the coordinator replays the certificate. A refused certify call goes to
Flags and changes no test, no code and no stop, and in a step with several test lines the
first-cycle certificate stays.

A report with exactly four sections, in this order, and no fifth:

- `## State and evidence`: the state reached, the stop if any, the mode, and one line per executed
  transition with its command and the evidence it produced.
- `## Changed files`: one line per path, marked created or modified, tests and snapshots included.
- `## Flags and open questions`: pre-existing failures, a boundary or a branch with no plan test
  line, assumptions, a contradiction between the plan and the code, a failing type-check.
- `## Not verified`: the reach of the step's runs, always, and then what no run confirmed.

`## Changed files` and `## Flags and open questions` write `- None` when empty. `## Not verified`
never writes it, because the reach line remains in every report.

In `mode: refactor` the evidence adds four fields, and they are what make a null refactor visible:

```text
structure_check:  a deterministic read of the structure the step declares, such as the import no
                  longer present in the target file
structure_before: the observable that read produced before the change
structure_after:  the same observable after the change
null_refactor:    true when the two are equal, false when they differ, null when no structure_check
                  exists to compare
```

`structure_check` reads one declared structural fact through a command or a read, so the same tree
gives the same output. Under `mode: tdd` the four fields are recorded `none`, and no guard reads
them.

## Replay a certificate

A certificate can be replayed by anyone who holds the file and the repository: a reviewer reading
the committed range, a CI job, or an atelier goal check. The replay is one command:

```sh
python3 agents/coding/code-implementer/scripts/tdd_certificate.py verify --certificate FILE --repo DIR
```

`verify` takes only `--certificate` and `--repo` and needs neither the atelier run directory nor the
agent. `FILE` is the certificate, wherever it was copied to. The script path is relative to the root
of this repository; the script uses only the Python standard library, so a copy of
`scripts/tdd_certificate.py` taken from the agent directory runs as well. It is tested on Python
3.12 and needs `git` on `PATH`.

`DIR` holds the new tree, and `predicate.baseCommit` is reachable in its history (a full clone or
`fetch-depth: 0`). `DIR` is the root of the repository, not a directory inside it, and its files
carry the bytes the subject rows of the certificate record: `verify` hashes the files on disk, so a
later commit that rewrites a subject file fails the replay. It rebuilds the base tree from
`predicate.baseCommit` with `git archive`, so a shallow clone that lacks that commit fails naming
`baseCommit`. It re-runs the recorded `predicate.command` without a shell, so the machine that
replays it needs the same test runner on its `PATH`.

`verify` exits with one of three codes:

- `0`: the certificate replays: the base commit is in the history of `DIR`, every subject digest
  matches, the red exit code and assertion replay over the base commit with the red subject rows,
  and the green exit code and counts replay over `DIR`.
- `1`: an evidence refusal or the first mismatch: `FILE` is not a statement, a recorded value does
  not replay, or the replay changed `DIR`, and stderr names the first one that fails.
- `2`: an input or environment error: a flag is missing or unknown, `DIR` is not the root of a git
  repository, `FILE` cannot be read, or the recorded command cannot be spawned, in which case stderr
  also names the temporary tree it keeps.

`verify` re-runs the target test alone and judges no quality, coverage, suite or type-check. The
target test is the recorded `predicate.command`, run once over the base commit with the red subject
rows and once over `DIR`; the affected suite, the full suite and the type-check of the step are not
replayed. The certificate carries no signature, timestamp or host, so a replay shows that the
recorded cycle reproduces, not who ran it.

As an atelier goal `check`, the call runs from the repository root, so `--repo` is `.`:

```json
{
  "argv": ["python3", "<script path>", "verify", "--certificate", "<certificate path>", "--repo", "."],
  "cwd": ".",
  "timeoutMs": 300000
}
```

`<script path>` is the path of `tdd_certificate.py` from the repository root, or an absolute one,
and `<certificate path>` is the absolute path of the certificate; the atelier runs the `argv` with
no shell, so both are written out in full. A universal `check` runs in every declared repository
root, so in a run of several repositories the call belongs in the `checks` row of the repository the
certificate was sealed in. The atelier runs a check with `PATH`, `HOME` and the C locale only, so
the recorded command has to reproduce its output in that environment. The block has the shape of
`goal.check` in the [atelier commands reference](../../../skills/coding/pablo-atelier/references/commands.md).

In CI, check out the full history and run the same command as a job step:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- name: Replay the TDD certificate
  run: python3 agents/coding/code-implementer/scripts/tdd_certificate.py verify --certificate FILE --repo .
```

The certificate travels with the job as a file, because a run writes it outside the repository. How
it reaches the job is the caller's choice, and `--repo .` names the checkout, which sits in the
job's working directory. On a `pull_request` event the checkout holds the merge commit, so a subject
file the base branch also changed fails the replay with exit 1; `ref:
${{ github.event.pull_request.head.sha }}` under `with:` replays the pull request head instead.

## What it never does

- Reopen the plan. An `O<n>` or an `[ASSUMED]` line arrives as given, and a contradiction between
  the plan and the code goes to Flags instead of being resolved silently.
- Delete or loosen a test to reach green. Assertions stay, `skip`, `only`, `@Disabled` and a
  snapshot update stay out, an expected literal is never rewritten to match what the run printed,
  and the unit under test is never mocked. Both modes read that prohibition.
- Mark the step done. The report records the end of its own run; the work item stays open
  until the coordinator reads the result.
- Write outside the paths its `where:` declares. A step that writes elsewhere lands outside the
  writing set, and the gate reads it as a change outside the set. The sealed report path and the
  certificate path the dispatch names are the other writes a run owns, and both sit outside the
  repository.
- Measure beyond the step's evidence. `structure_check` runs for the step's evidence, and no command
  on its list authorizes a number for an approval or a closing check.
- Restructure under `mode: tdd`, run a formatter or a linter, or touch version control.

## Mistakes worth avoiding

- Sending a plan step with the seam the plan proposed and no statement from the caller confirming
  it. The seam stays proposed, and the dispatch comes back as `STOP-1`.
- Sending `mode: refactor` with no planned step behind it, expecting a refactor of the agent's
  own. No path exists in that mode without a planned step, so the dispatch is not executable.
- Sending a step that names the test and not the implementation, or the reverse. One dispatch runs
  the whole cycle of its test lines.
- Sending a step of judgment with no `structure_check` in the plan. Without it the step has no
  structural observable, so it is not dispatchable.
- Reading a characterization test that passes at S3 as a failure. In `refactor` of judgment an
  initial green is the expected result and the regression the step keeps.
- Expecting the full suite from this agent. The affected suite proves the step; the gate runs the
  full suite once, from `conventions.full_suite_command`.
- Reading a failing type-check as a stopped run. It arrives in Flags, and the step is still
  reported.
- Expecting it to repair a red test outside the step. It reports that test with its output, and
  unrelated problems stay observations.
- Reading the final message as the report. That message is the single line
  `report: <path>; reached: <DONE|S<n>|STOP-n>`; the four sections are the file at that path.
