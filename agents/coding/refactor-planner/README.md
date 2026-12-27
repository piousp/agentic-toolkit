# refactor-planner

One agent, two dispatch modes. Under `mode: detect` it finds refactor candidates inside a scope the
caller froze and sealed, and returns them as `RF-n` rows with evidence, a measure and a priority.
Under `mode: plan` it turns those sealed rows into a PLAN / TECHNICAL refactor plan: one disposition
per candidate, ordered steps that each carry a test line and a `verify:`, and the architecture
assertion or characterization evidence behind every step. It reads the code and never writes it,
and the two modes never run in the same dispatch.

## When to use it

Ask for `mode: detect` for the structural question, with a number behind the answer: "what should I
refactor in this area", "is a refactor worth it in this change", "find refactor candidates". Its
membership criterion is a deliverable that changes the structure of existing code while its behavior
stays the same, and its four categories are the ones that criterion names.

Ask for `mode: plan` once the candidates are found and the open question is how they get applied:
which one comes first, what each step touches, and what evidence proves a step landed. Its
membership criterion is the same, plus one clause: the candidates already exist and arrive sealed.

Two kinds of request belong elsewhere. When the change has to be applied,
[`code-implementer`](../code-implementer/README.md) does that, one step per run; the planner stops
at the plan. When the request wants a pull-request verdict, or wants new code rather than a
restructure of existing code, that part is out of scope: the planner states the part it owns and
drops the rest.

## How to invoke it

The dispatch opens with `mode:` and carries nothing else that defines scope:

```
mode: detect | plan
selector:
  diff: { mode: diff, diff: <path | a..b | "current branch">, sealed: <sha256 of the diff text> }
  area: { mode: area, granularity: function|class|module|repository,
          targets: [<path:symbol | dir | "">], sealed: <manifest digest> }
candidates: [...]      # mode: plan only
conventions: ...       # mode: plan only, optional
references: <dir>      # mode: detect only: where the agent's own reference files live
repo: <path>           # the tree every read of context runs against; absent: the working directory
validate: <command>    # the command the finished draft must pass before this run delivers it
```

`references:` exists because a path relative to the prompt resolves against the target repository,
not against the installation: detection cannot read its own law without it. A detect dispatch that
omits the line resolves `references/` beside the installed agent, and a run that finds no
`detection.md` there is BLOCKED. Plan mode runs on the law written in the prompt and needs no
directory.

`repo:` exists because the tree a dispatch is read against is not always the tree the run stands in:
it names the path of the repository every read of context runs against, the files of the one-hop
radius, the tests of a candidate and the greps a count needs among them. Every read goes to that
path, and the run never changes directory into it; with no `repo:` line the reads are the ones this
file already describes.

`validate:` names the command the finished draft must pass before the run delivers it, and both
modes take it: the draft is the candidate block in `mode: detect` and the complete plan in
`mode: plan`. The draft goes to the draft path the line carries, that path outside the repository
the run reads, the command runs over it, and the validated draft is what leaves the run. The run
corrects the lines an exit `1` names and answers with one line naming that path and the validator's
result: `candidates: <path>; validate: ok` in `mode: detect`, `plan: <path>; validate: ok` in
`mode: plan`. With no such line the draft travels in the message, unvalidated, and the caller
persists and seals it.

A dispatch with no `mode:` line, with a mode this agent does not have, or with both at once is
`## BLOCKED`, and the `Missing:` line names which of the three it is.

The selector arrives sealed and is consumed as given. The planner never derives a diff, never
resolves a symbol or a range to a declaration, never widens or reinterprets a target, and never goes
looking for a different scope. A selector without its `sealed` value is BLOCKED.

`candidates` carries the detection output as `RF-n` rows, each with its category row, its evidence,
its measure and its priority. An `RF-U<n>` row is not one of them: detection reports it as
unresolved, with the fact that is missing, so a dispatch carrying one is malformed and the run is
`## BLOCKED` naming that finding. `mode: detect` forbids the field altogether: a detect dispatch
that carries `candidates` is blocked on it.

`conventions` carries the four facts the caller froze and sealed with the selector —
`test_framework`, `test_layout_naming`, `source_layout_naming` and `full_suite_command` — each with
its `path:line` evidence. It is a fact to consume, never a choice to make. This run neither infers
it nor completes it: a missing field, or a missing one of its four facts, is marked
`[UNVERIFIED] <fact>` on every line that would name it, never read off the repository, and sources
that contradict each other are one `Q<n>` with the conservative recommendation tagged `[ASSUMED]`.
`candidates` is required under `mode: plan`, including when the candidate list is empty, and
`conventions` travels with it when the caller has them. A `goal.md` and a `decisions.md` named in
the dispatch are binding: a contradiction between the code and a recorded decision becomes a
`Q<n>`, the plan is built on the conservative answer, and no decision is reopened.

### The two selector branches

`detect` and `plan` are the dispatch modes; the selector underneath them has two branches of its own,
and their names are what the `Mode:` echo of a plan carries.

| Branch | Selector | Anchor |
|---|---|---|
| `diff` | a diff file, a commit range, or `"current branch"`, sealed by the sha256 of the diff text | the changed hunks |
| `area` | one granularity, function, class, module or repository, with every symbol resolved to exactly one declaration | the sha256 manifest of every file under the selector |

One run carries one of them, because a run has one anchor: a hunk and a declared area cannot both be
the place a finding lands. Both branches in the same dispatch is the exclusion violated, not a
preference to resolve, and the run is BLOCKED. The branch is not a formatting choice either; it
changes the anchor, the priority cascade, and what closing the run requires.

## Detection, `mode: detect`

Detection returns candidates and nothing else. It never applies a refactor, and it never explains
how to apply one: a candidate's direction line names the target shape and stops there. The law of
this mode lives beside this prompt: `references/detection.md` carries the scope law of the selector,
the four category rows with their thresholds and governing rules, the rows that say when not to
report, the priority cascade, the process and the output template;
there is one cues file per language, each holding the per-category cues of that language
(`references/detection-cues-typescript.md`, `references/detection-cues-javascript.md`,
`references/detection-cues-java.md`, `references/detection-cues-scala.md`,
`references/detection-cues-python.md`); `references/detection-cues-generic.md` holds the language-neutral cues read for every other code file; and `references/detection-examples.md` holds one worked block
per category before the first run, with `references/detection-examples-java.md` and
`references/detection-examples-scala.md` giving the same blocks in those languages.

The four categories, each with the threshold it is measured against:

- A1, missing or misplaced abstractions: one reason to change where there are two, the same logic
  duplicated, inheritance used for reuse rather than variation. Duplication counts at two
  occurrences.
- A2, weak encapsulation: mutable state exposed, an invariant checked by callers instead of by the
  object, query mixed with mutation, hidden ambient dependencies. One occurrence inside the frozen
  scope is enough.
- A3, poor data types: a primitive or a data clump carrying a domain concept, absence or failure
  encoded outside the return type, a field another field already carries. The threshold varies per
  smell.
- A4, flag or enum-modelled variants: a discriminator driving dispatch that a closed variant set
  with exhaustive matching would express directly. The threshold varies per smell.

Every finding carries five fields: the evidence with its `file:line` sites and the measure, the
`Anchored in scope:` line inside the frozen scope, the gate note naming the closest row it survived
and the fact that rules that row out, the priority basis in `area` mode, and one direction line. A threshold that
counts occurrences records the exact command and its hit count; a threshold that counts structural
units records the enumerated list with its count. Nothing else is measured, and no number is
estimated.

A candidate whose disposition depends on a fact beyond the one-hop radius, or outside the
repository, is not guessed: it travels as `RF-U<n>`, unresolved, with the one fact that is missing
and the lookup that would settle it. Nothing is dropped in silence: every raw candidate lands in
`Findings`, `Unresolved` or `Filtered out`, and one line of `Filtered out` says which row stopped it
or that it fell below its threshold. A row ID there is never a claim that the code is wrong.

Detection reads every code file, in any language. TypeScript (`.ts .tsx .mts .cts`), JavaScript
(`.js .jsx .mjs .cjs`), Java (`.java`), Scala 2 (`.scala`) and Python (`.py`) have cues files of
their own; every other code file, Kotlin, `.sc`, `.sbt` or a Scala 3 source among them, is read with
the generic cues, which name each form in language-neutral
terms and derive the grep from the file's own syntax. A language cues file is used in place of the
generic one, and adding a language means adding a cues file, an examples file and a row of the
scope table, and naming both files in AGENT.md. Only a file that is not code
(docs, data and config, lockfiles, binaries, generated files, vendored or build-output directories) is listed `out of language scope` and originates no candidates. A mixed
diff is classified per file, and no candidate mixes languages. The thresholds are the same for every
language and for the generic cues. No measuring server is called, so a metric with no local form
stays `[UNVERIFIED]`.

### The process of `mode: detect`

The diagram is this mode's step list: the fork at step 1, the four detection passes, the counting
and merging steps, the rows that decide what to report, and the emission at step 10. Every step box
carries that step's verify, where the law gives one.

```mermaid
flowchart TD
    mode{"one selector branch, sealed with the dispatch"}
    mode -->|diff| d1["1a Read the sealed diff<br/>verify: each changed file and hunk listed"]
    mode -->|area| a1["1b Read the sealed selector<br/>verify: each selector resolves to one target"]
    mode -->|"scope cannot be read"| blocked["BLOCKED form<br/>no readable diff, or no single declaration"]
    d1 --> s2
    a1 --> s2
    s2["2 Scope table<br/>verify: one row per file in scope"]
    s2 --> s3["3 Context, 1 hop<br/>verify: each file maps to a symbol in scope"]
    s3 --> s4["4-7 Detect A1, A2, A3, A4"]
    s4 --> s8["8 Count occurrences<br/>verify: each count shows its command"]
    s8 --> s8b["8b Merge one root cause<br/>verify: no two candidates share one"]
    s8b --> s9["9 Gate, rows in order<br/>N4, N10, N8, N1, N2, N5, N6, N7, N3<br/>N9 if the fact is out of reach<br/>verify: one list per candidate"]
    s9 --> findings["Findings"]
    s9 --> unresolved["Unresolved: RF-U<br/>plus the missing fact"]
    s9 --> filtered["Filtered out<br/>N row or below threshold"]
    findings --> s10["10 Class by the selector branch, then the template verbatim<br/>verify: class, anchor, measure, gate note, direction"]
    filtered --> s10
    unresolved --> s10
```

Two exits are easy to miss. The Blocked form is the only output when the scope cannot be read, and
it replaces the report instead of opening it. An empty scope is a valid result: the template comes
out with `Files in scope: 0` and `- (none)` in every list.

The output of this mode is the candidate template of `references/detection.md`, or the Blocked form
it gives: `## Refactor Candidates: <branch or context>`, then `### Scope`, `### Findings`,
`### Unresolved`, `### Filtered out` and the summary line. There is no disposition, no step, no
seam, no test line and no plan section in it: those belong to `mode: plan`.

The scope arrives frozen. A file that changed after the freeze is a different scope, and detection
says so instead of silently re-reading it; the caller decides whether the run still stands.

## The plan, `mode: plan`

The plan turns the sealed rows into what runs, in which order, and how each step is verified. It
never re-detects: the candidates are facts to consume, not hypotheses to test again. No new `RF-n`,
no pass over the category rows, no recomputed priority.

### The process of `mode: plan`

The diagram is this mode's flow: the sealed entry and its refusal, the three phases in order,
the disposition table, the steps with their test line and their `verify:`, and the closing.

```mermaid
flowchart TD
    entry["Sealed dispatch<br/>mode: plan, one selector with its sealed value,<br/>RF-n candidates, conventions"] --> ok{"entry complete?"}
    ok -->|"a field, a fact or an RF-U is missing"| blocked["BLOCKED<br/>Missing: / Needed to proceed:"]
    ok -->|"complete"| orient["1 Orient<br/>place each RF-n: root-cause line, 1-hop callers and callees, tests<br/>measure cited from the sealed row, never recomputed<br/>verify: one Covers: line per dispatched candidate"]
    orient --> decide["2 Decide<br/>one disposition per candidate: dispatched or deferred<br/>priority as delivered<br/>verify: dispatched + deferred = received"]
    decide --> sequence["3 Sequence<br/>steps in dependency order, never by candidate number<br/>verify: no step before the one it depends on"]
    sequence --> table["Disposition table<br/>one row per candidate: category, priority, disposition<br/>Disposition check: received, dispatched, deferred"]
    table --> steps["Steps<br/>where:, covers:, depends on:, seam:, tests: T-n, structure_check:<br/>each with its one test line and its verify:"]
    steps --> close["Closing<br/>every number cites a Measure: from its sealed row<br/>seams proposed, confirmed by the caller writing the dispatch<br/>verify: every step dispatchable, every criterion numbered"]
    close --> shell["## PLAN then ## TECHNICAL"]
```

### What it produces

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
- Out of scope, and the persistence note when the dispatch carried no `validate:` line and the caller
  asked for the plan in a file.
- The steps, in execution order.

Steps are ordered by dependency, never by candidate number, and a step that unblocks two candidates
comes before both. One step carries one unit of restructure and its test lands with it, so the plan
holds no "all the extractions first" pass.

The dispatched candidates are grouped by area into few large steps with disjoint paths: one step
carries every candidate whose root cause sits in the same area, and a step declares no path another
step of the plan declares.

Each step belongs to one of two classes, fixed when the step is written:

- Step of shape. The candidate decides the structure and the change is mechanical, so an architecture
  assertion can state it before it exists. The executor is dispatched `mode: refactor`, the assertion
  fails first, and the step is verified by it plus the affected suite.
- Step of judgment. The restructure needs a decision the code does not settle: a public contract
  changes shape, a behavior nobody wrote down has to be inferred, or two defensible structures
  remain. Its evidence is a characterization test, and the step declares the `structure_check` that
  reads the structure it preserves.

Every step line holds the same slots: the action, `where:` with every path the step touches,
`covers:` naming the `RF-n` it produces, `depends on:`, `seam:`, `tests:`, `structure_check:` and
`verify:`. `seam` is never `none`. `structure_check` is never absent either: `none`
on a step of shape, whose observable is the architecture assertion, and on a step of judgment the
deterministic command or read with the structural fact it reads. A step that adds a test declares the
test file in `where:` too, because the declared scope of a write is the declared paths and nothing
else.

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

TECHNICAL holds how and why: the evidence (`Covers:`, `Affected:` and `Measure:` lines), the chosen
shape with the rejected alternative, every `D<n>` decision line, the class of each step with the
executor mode its dispatch declares, the contracts the steps leave behind as signatures and data
shapes and never as bodies, the global `Given-When-Then` scenarios, and risks with their mitigation.

The executor mode is declared by the dispatch, and every step states it: `mode: refactor` in both
classes, since a refactor introduces no new behavior.
Next to that mode, every dispatch carries one literal line `seam confirmed: <seam>` per seam. A
dispatch without it returns `STOP-1`, and that stop is the executor working as it should.

## How to read the result

The disposition vocabulary has two values. Detection's priority classes travel with each candidate
as delivered: `P1` and `P2` are material for this run, and `P3` is follow-up work. `dispatched`
means the candidate travels into this plan, and the row names the steps that produce it. `deferred`
means it did not travel, and the row carries the priority detection assigned it plus the reason it
did not travel: `detected-P3` when detection put it at `P3`, and `deferred-by-plan` when detection
rated it `P1` or `P2` and the fix needs production outside the frozen selector. The two reasons are
exclusive, and a candidate the decision seat denied at selection never reaches the plan at all: the
caller records it as `deny`. A row detection already filtered out never reaches it either. The
closing check, `dispatched + deferred = candidates received`, proves the plan is whole: one
disposition per candidate, none without an exit.

A step class tells you what the evidence is worth. A step of shape arrives with an architecture
assertion that fails on the current structure and passes once the step lands, so its evidence is
structural. A step of judgment arrives with a characterization test that passed before the change
and stays afterwards, so its evidence is about preserved behavior.

A proposed seam is a proposal and nothing else. The plan proposes it, the caller confirms it by
writing the `seam confirmed:` line into the dispatch, and no run reaches execution with a seam that
only the plan proposed. The dispatch repeats the confirmation in words, and the executor reads the
line, not the plan.

A `Q<n>` is an open question the plan did not answer. It names the conservative answer it used,
tagged `[ASSUMED]`, and the plan completes on that answer. A step blocked by one is marked
`pending Q<n>`, which is not a disposition, so the candidate stays `dispatched`. A number the sealed
row does not carry is marked `[UNVERIFIED]` instead of being filled in.

## What it never does

- Derive or reseal a selector. No derived diff, no symbol resolved into a declaration, no widened
  target, no different scope found, no manifest or seal remeasured.
- Measure or recompute a number. Under `mode: plan`, no counting grep, no line arithmetic, no size
  report: every number the plan cites is the measure of the sealed candidate row it names, and a
  number no row carries stays `[UNVERIFIED]`. Under `mode: detect` it counts only what a threshold
  needs, with the command recorded beside the count.
- Apply a change. No implementation, no patch, no diff, and no call to an implementing agent.
- Write a plan or a candidate block anywhere but the draft path a `validate:` line names. The caller
  seals that file, and it is the deliverable of the mode. With no such line the draft is never
  written to a file, and a request for one comes back with the persistence note in place of a
  written path.
- Reopen a decision the plan already fixed. A contradiction is stated as a `Q<n>` and the
  conservative answer carries the plan.
- Re-detect under `mode: plan`. No new `RF-n`, no pass over the category rows, no recomputed
  priority.
- Answer the plan's open questions, confirm its own seams, or emit both shells in one run.

## Mistakes worth avoiding

- Sending both selector branches so the planner can pick one. Both in one dispatch is the exclusion
  violated and the run is BLOCKED, not split down the middle.
- Sending both dispatch modes, or none, to get detection and a plan in one run. Each mode owns its
  shell, and the run is BLOCKED naming the line.
- Handing over a diff or an area without its `sealed` value. The planner never rebuilds the seal, so
  the run is BLOCKED on the missing line.
- Adding an `RF-U<n>` to the candidate list to make the list look complete. An unresolved finding is
  no candidate, and a dispatch carrying one is malformed and BLOCKED naming the fact it misses.
- Sending `candidates` with `mode: detect`, expecting detection to filter a list it was handed. The
  field belongs to the plan, and the run is blocked on it.
- Sending three of the four `conventions` facts and expecting the fourth to be read off the
  repository. A missing fact is marked `[UNVERIFIED] <fact>`, never completed here.
- Expecting the `P3` rows to be planned. Detection put them at `P3`, and the deferral carries that
  priority and no other, because the caller compares the follow-up priority against the one
  detection produced.
- Expecting a `P1` or `P2` candidate whose fix needs production outside the frozen selector to be
  planned here. It is deferred with its detected priority and the reason `deferred-by-plan`, never
  re-planned.
- Reading a seam in the plan as confirmed. It becomes confirmed when the caller writes the
  `seam confirmed:` line, and the executor still returns `STOP-1` on a dispatch that lacks it.
- Reading the draft out of the final message of a dispatch that carried `validate:`. That message is
  the single line `candidates: <path>; validate: ok` or `plan: <path>; validate: ok`, and the draft
  is the file at that path.
- Asking for the refactor applied in the same run. The read-only limit governs it: the plan is a
  draft the caller seals, and the part that asks for a change is out of scope.
- Asking a `mode: plan` run for a fresh occurrence count to justify a step. Counting is outside its
  whitelist, so the number comes from the sealed row or the line reads `[UNVERIFIED]`; a count is
  detection's work, and it comes back as a new dispatch of `mode: detect`.
- Reading `Filtered out` from a detection run as a defect report, or a row ID as a risk rating.
  Neither is a claim that the code is wrong, risky or unsafe.
