# refactor-planner

Turns refactor candidates that already exist into a PLAN / TECHNICAL refactor plan. It reads the
code and never writes it, and it lands one disposition per candidate plus ordered steps that each
carry a test line and a `verify:`. The candidates are its input, not its output: detection has
already run, and this agent does not repeat that work.

## When to use it

Ask for it when the candidates are frozen and the open question is how they get applied: which one
comes first, what each step touches, and what evidence proves a step landed. Its membership
criterion is a deliverable that changes the structure of existing code while its behavior stays the
same, and whose candidates already exist.

Three kinds of request belong elsewhere. When nobody has found the candidates yet, the
[`refactor-identification`](../../../skills/coding/refactor-identification/README.md) skill runs the
four categories, their thresholds and the gate, and produces the `RF-n` rows. When the change has
to be applied, [`code-implementer`](../code-implementer/README.md) does that; this agent stops
at the plan. When the request wants a pull-request verdict, or wants new code rather than a
restructure of existing code, that part is out of scope: the planner states the part it owns and
drops the rest. It never detects, measures or applies anything. The phase that wires the three
artifacts together is [`docs/refactor-phase.md`](../../../docs/refactor-phase.md), where this agent
owns the plan state.

## How to invoke it

The dispatch carries exactly three fields, and nothing else defines scope:

```
selector:
  diff: { mode: diff, diff: <path | a..b | "current branch">, sealed: <sha256 of the diff text> }
  area: { mode: area, granularity: function|class|module|repository,
          targets: [<path:symbol | dir | "">], sealed: <manifest digest> }
candidates: [...]
conventions: ...
```

The selector arrives sealed and is consumed as given. The planner never derives a diff, never
resolves a symbol or a range to a declaration, never widens or reinterprets a target, and never goes
looking for a different scope. A selector without its `sealed` value is BLOCKED.

`candidates` carries the detection output as `RF-n` rows, each with its category row, its evidence
and its priority. An `RF-U<n>` row is not one of them: detection reports it as unresolved, with the
fact that is missing, so a dispatch carrying one is malformed and the run is `## BLOCKED` naming
that finding.

`conventions` carries the four facts the freeze state, `P0`, produced and sealed with the freeze:
`test_framework`, `test_layout_naming`, `source_layout_naming` and `full_suite_command`, each with
its `path:line` evidence. It is a fact to consume, never a choice to make. This run neither infers
it nor completes it: a missing field, or a missing one of its four facts, is BLOCKED naming that
fact, and sources that contradict each other are one `Q<n>` with the conservative recommendation
tagged `[ASSUMED]`. `candidates` and `conventions` are both required on every run, including one
whose candidate list is empty. A `goal.md` and a `decisions.md` named in the dispatch are binding: a
contradiction between the code and a recorded decision becomes a `Q<n>`, the plan is built on the
conservative answer, and no decision is reopened.

### The two modes

| Mode | Selector | Anchor |
|---|---|---|
| `diff` | a diff file, a commit range, or `"current branch"`, sealed by the sha256 of the diff text | the changed hunks |
| `area` | one granularity, function, class, module or repository, with every symbol resolved to exactly one declaration | the sha256 manifest of every file under the selector |

One run carries one of them, because a run has one anchor: a hunk and a declared area cannot both be
the place a finding lands. Both branches in the same dispatch is the exclusion violated, not a
preference to resolve, and the run is BLOCKED. The mode is not a formatting choice either; it
changes the anchor, the priority cascade, and what closing the run requires.

## What it produces

Normal mode is exactly `## PLAN` then `## TECHNICAL`, or `## BLOCKED` alone. A blocked run says what
is missing and what the coordinator has to add, and nothing else:

```markdown
## BLOCKED
Missing: <the field or fact that is missing>
Needed to proceed: <the single field or fact the coordinator has to add>
```

PLAN holds what runs, in which order, and how each step is verified:

- The entry echo: `Mode: diff | area`, the selector in its canonical form, its `sealed` value, and
  the count of candidates received. An echo, never a re-derivation.
- Open questions as `Q<n>` lines and assumptions as `[ASSUMED]` lines, then the lens, always
  `refactor`.
- The candidate disposition table, one row per received candidate, with its category, its priority
  and its disposition, closed by a `Disposition check:` line carrying the received, dispatched and
  deferred counts and showing that dispatched plus deferred equals received.
- Out of scope, and the persistence note when the caller asked for the plan in a file.
- The steps, in execution order.

Steps are ordered by dependency, never by candidate number, and a step that unblocks two candidates
comes before both. One step carries one unit of restructure and its test lands with it, so the plan
holds no "all the extractions first" pass.

Each step belongs to one of two classes, fixed when the step is written:

- Step of shape. The candidate decides the structure and the change is mechanical, so an architecture
  assertion can state it before it exists. The executor is dispatched `mode: refactor`, the assertion
  fails first, and the step is verified by it plus the affected suite.
- Step of judgment. The restructure needs a decision only a person can approve: a public contract
  changes shape, a behavior nobody wrote down has to be inferred, or two defensible structures
  remain. The step carries `approval: human` and does not run before that approval.

Every step line holds the same slots: the action, `where:` with every path the step touches,
`covers:` naming the `RF-n` it produces, `depends on:`, `seam:`, `tests:`, `approval:`, `structure_check:` and
`verify:`. `approval` is never absent, `human` on a step of judgment and `none` on a step of shape.
`seam` is never `none`. `structure_check` is never absent either: `none` on a step of shape, whose
observable is the architecture assertion, and on a step of judgment the deterministic command or
read with the structural fact it reads. A step that adds a test declares the test file in `where:`
too, because the gate reads the declared paths and nothing else.

Each step carries exactly one test line, under the seam that covers it and numbered, in this form:

`T<n> | <seam> | <test name: the behavior or the structure> | <input> → <expected> | boundary or branch | <test class>`

A step of shape is evidenced by an architecture assertion, which reads the structure the step
declares and nothing else. A step of judgment is evidenced by a characterization test, which pins
behavior that already exists and stays afterwards as a regression. A step with no test line is not
dispatchable, and a step of judgment whose only test is a characterization test needs a
`structure_check` on its step line. Each step's `verify:` states exactly one observable check and its
expected result: a reproducible command when the repository offers one, a concrete observation when
it does not. A step without `→ verify:` is incomplete and does not ship.

Seams are labelled, never mixed. A test seam is the public boundary where callers and tests observe
the same behavior; in a step of shape it is the boundary where the architecture assertion is
evaluated, failing on the current structure and passing once the step lands. A design seam, in
Michael Feathers's sense, is the point where behavior can vary without editing the original place,
and it always names its enabling point, the place where one behavior or the other is chosen.

TECHNICAL holds how and why: the evidence (`Covers:`, `Affected:` and `Receipt:` lines), the chosen
shape with the rejected alternative, every `D<n>` decision line, the class of each step with the
executor mode its dispatch declares, the contracts the steps leave behind as signatures and data
shapes and never as bodies, the global `Given-When-Then` scenarios, and risks with their mitigation.

The executor mode is declared by the dispatch, and the step states which one it takes. A step of
shape says `mode: refactor`. A step of judgment says `approval: human`, and its dispatch is written
only after the approval, always with `mode: refactor`, since a refactor introduces no new behavior.
Next to that mode, every dispatch carries one literal line `seam confirmed: <seam>` per seam. A
dispatch without it returns `STOP-1`, and that stop is the executor working as it should.

## How to read the result

The disposition vocabulary has two values. Detection's priority classes travel with each candidate
as delivered: `P1` and `P2` are material for this run, and `P3` is follow-up work. `dispatched`
means the candidate travels into this plan, and the row names the steps that produce it. `deferred`
means it did not travel, and the row carries the priority detection assigned it plus the reason it
did not travel: `detected-P3` when detection put it at `P3`, and `deferred-by-plan` when detection
rated it `P1` or `P2` and the fix needs production outside the frozen selector. The three reasons
are exclusive, and a candidate a person left out at selection never reaches the plan at all: the
coordinator records it as `human-selection`. A row the detection gate filtered out never reaches it
either. The closing check, `dispatched + deferred = candidates received`, proves the plan is whole:
one disposition per candidate, none without an exit.

A step class tells you what the evidence is worth. A step of shape arrives with an architecture
assertion that fails on the current structure and passes once the step lands, so its evidence is
structural. A step of judgment arrives with a characterization test that passed before the change
and stays afterwards, so its evidence is about preserved behavior.

A proposed seam is a proposal and nothing else. The plan proposes it, the approval state `P4`
confirms it, and no run reaches execution with a seam that only the plan proposed. That is also why
the dispatch of an
approved step repeats the confirmation in words: the approval counts as the confirmation of every
seam, and the executor reads the line, not the approval.

A `Q<n>` is an open question the plan did not answer. It names the conservative answer it used,
tagged `[ASSUMED]`, and the plan completes on that answer. A step blocked by one is marked
`pending Q<n>`, which is not a disposition, so the candidate stays `dispatched`. A number the
receipt does not hold is marked `[UNVERIFIED]` instead of being filled in.

## What it never does

- Derive or reseal a selector. No derived diff, no symbol resolved into a declaration, no widened
  target, no different scope found.
- Measure or recompute a number. No counting grep, no line arithmetic, no size report; every number
  the plan cites is an entry of the receipt's `measures[]` block, recorded at detection (`P1`), and a
  number with no entry stays `[UNVERIFIED]`.
- Apply a change. No implementation, no patch, no diff, and no call to an implementing agent.
- Persist a plan. The coordinator saves it, and a request for a file comes back with the persistence
  note in place of a written path.
- Reopen a decision the plan already fixed. A contradiction is stated as a `Q<n>` and the
  conservative answer carries the plan.
- Re-detect. No new `RF-n`, no A1 to A4 sweep, no gate re-run, no recomputed priority.

## Mistakes worth avoiding

- Sending both selector branches so the planner can pick one. Both in one dispatch is the exclusion
  violated and the run is BLOCKED, not split down the middle.
- Handing over a diff or an area without its `sealed` value. The planner never rebuilds the seal, so
  the run is BLOCKED on the missing line.
- Adding an `RF-U<n>` to the candidate list to make the list look complete. An unresolved finding is
  no candidate, and a dispatch carrying one is malformed and BLOCKED naming the fact it misses.
- Sending three of the four `conventions` facts and expecting the fourth to be read off the
  repository. A missing fact is BLOCKED naming that fact, never completed here.
- Expecting the `P3` rows to be planned. Detection put them at `P3`, and the deferral carries that
  priority and no other, because the receipt composes the follow-up priority from it.
- Expecting a `P1` or `P2` candidate whose fix needs production outside the frozen selector to be
  planned here. It is deferred with its detected priority and the reason `deferred-by-plan`, never
  re-planned.
- Reading a seam in the plan as confirmed. It becomes confirmed at approval, and the executor still
  returns `STOP-1` on a dispatch that lacks its `seam confirmed:` line.
- Asking for the plan as a file, or for the refactor applied in the same run. The read-only limit
  governs both: the plan is never written to a file, and the part that asks for a change is out of
  scope.
- Asking for a fresh occurrence count to justify a step. Counting is outside the whitelist, so the
  number comes from the receipt or the line reads `[UNVERIFIED]`.
