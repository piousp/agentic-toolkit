# refactor-identification

A structural review pass over one frozen slice of code. It answers a narrow question, "is there
a refactor worth investing in here, and where exactly?", and returns candidates with evidence, a
measured count and a priority. It reads code and never writes it.

## When to use it

Ask for it when the question is structural and you want a number behind the answer: "what should
I refactor in this area", "is a refactor worth it in this change", "find refactor candidates". A
fast review pass touches part of this superficially, as one item of a merge gate; this lens is for
the case where that is not enough.

It covers four categories, each with its own threshold and its own governing rule: a missing or
misplaced abstraction (A1), weak encapsulation (A2), a poor data type (A3), a variant modelled by
a flag or an enum (A4). It is not a review gate. A merge verdict, a severity and a risk rating are
outside its contract, and the report says so instead of guessing.

## How to invoke

State which mode you want. A run has one mode, fixed at step 1 and never mixed: a diff hunk and a
declared area cannot both be the place a finding lands.

### Diff mode

The scope is the change your branch carries, or a diff you hand over.

- Hand it a diff file, a commit range, or the diff text, and it uses exactly that. Do not expect
  it to go looking for a different base.
- Hand it nothing, and it derives the diff with `git diff`, `git diff --cached` or
  `git diff main...HEAD`. It asks for the parent branch only when invoked standalone and the
  branch is not obvious.
- A path, range or base ref that does not resolve gets the Blocked form, with the failing
  command. It never substitutes another base.

### Area mode

The scope is a selector you declare, at exactly one granularity.

| Granularity | What you write | What the run reads |
|---|---|---|
| function | `path:symbol` | that function or method body, header and body only |
| class | `path:symbol` | the class or type declaration with all its members |
| module | a directory path or a file path | every source file under that path |
| repository | `""`, the empty string | every source file, minus generated, vendored and build output |

The selector is used as given: no widening, no second selector, no mixing with a diff. A symbol
that resolves to no declaration, or to more than one, gets the Blocked form and stops; it never
picks one silently. The run seals the scope with the `git ls-files` manifest and prints its sha256
digest in the report header.

### What to settle before asking

- One mode and one selector, decided up front. Both branches in one request is a blocked run, not
  a preference to reconcile.
- Detection stays TypeScript-only. A tracked file of another language is listed as `out of
  language scope` and originates no candidates, so a run over a Java or Scala tree returns
  nothing useful. Measurement covers Java and Scala through the server, and any file through
  the no-MCP shell recipes.
- The evidence radius is one hop. A fact that lives further away, in another repository or in
  another service's runtime, cannot be adjudicated here. That candidate is routed by N9: into
  `Unresolved` when the answer could make it P1 or P2, into one `Filtered out` line otherwise.

## What you get back

A Markdown report: one scope block, then three lists and a summary line.

The scope block names the mode and its anchor, `Diff: ... | Base: ...` or `Area: ... | Targets: ...
| Manifest: ...`. Below it, the number of files in scope, the number of context files read one hop
away, `Coverage: complete` or `partial` with the hunks it did not read, the files out of language
scope, and an `Out of contract` line when you asked for something this lens does not produce.
Then `### Findings`, `### Unresolved`, `### Filtered out`, and a summary such as `2 candidates
(1 P1, 1 P2, 0 P3), 0 unresolved, 0 filtered out`.

Each finding is an `RF-n` block with five fields:

- `Evidence:` the `file:line` sites, the measure, and the command that reproduces it
  (`grep ... -> 2 hits`) when a threshold counted something.
- `Anchored in scope:` the line inside the frozen scope that holds the finding, marked as an added
  or modified hunk, a symbol the change touched, or a line inside the selector. A finding without
  one does not exist for this lens.
- `Gate:` the closest row it survived, and the fact that rules that row out.
- `Priority basis:` one of `root-file`, `multi-file-in-selector`, `contract-in-selector`,
  `crosses-selector`. Area mode only: a diff run has no selector, so the line is absent.
- `Refactor direction:` one line naming the shape to move to. Not a recipe.

Real output, from a branch that adds a redundant field (the full worked set, one per category,
sits in [`references/examples.md`](references/examples.md)):

```markdown
#### [RF-1] A3 Redundant derived field: P1
- Evidence: `src/customers/customer.ts:12` (`fullName` duplicates `firstName` + `lastName`, both held by the same object)
- Anchored in scope: `src/customers/customer.ts:12`, `src/customers/customer.ts:17` (both added hunks)
- Gate: passes; closest row N8 doesn't apply because removing the field deletes a second source of truth rather than renaming or reformatting anything
- Refactor direction: derive `fullName` as an accessor at the point of use instead of storing it (direction only, never the how)
```

`Unresolved` holds an `RF-U<n>` row with the one fact that is missing and the lookup that would
settle it. `Filtered out` holds one line per candidate the gate stopped, naming its `N<k>` row, or
its measure when the candidate fell below the threshold, or the row's own exclusion clause. Nothing
is dropped in silence: every raw candidate lands in exactly one of the three lists.

## Reading the result

The class measures how far the fix reaches, not how bad the smell looks.

Diff mode:

- `P1` the branch adds or worsens the smell's root-cause line, and the fix stays inside the files
  the branch already changed.
- `P2` any other anchored candidate: the root cause pre-exists and the branch only added an
  occurrence that references it, or the fix also touches an unchanged file one hop away.
- `P3` the fix exceeds the one-hop context, crosses a module boundary, or changes a public
  contract that already exists on the base ref. Follow-up material, a separate task, never inline.

Area mode reads where the fix is produced relative to the selector: `P1` fits inside the production
file of the root cause (`root-file`), `P2` stays inside the selector but needs another file or a
contract change (`multi-file-in-selector`, `contract-in-selector`), `P3` crosses the selector
boundary (`crosses-selector`).

Both cascades stop at the first match, so the class is mechanical rather than a judgement call.
Mixed evidence, a pre-existing root cause plus a copy the branch added, follows the root cause and
lands at `P2`.

### A P3 is not a rejection

In diff mode the skill calls it follow-up material for a reason: the fix reaches code the branch
did not change, so it is a different task from the one in front of you. In area mode the same
candidate is listed in the run's `followups[]` with the priority detection gave it and
`detected-P3` as the reason. Neither outcome says the smell is wrong, and neither retires it.

### What it does not do

- Apply the refactor, or explain how. The direction line names the target shape and stops there.
- Judge quality or risk. `Filtered out` describes why this lens does not surface an item, never
  that the code is wrong, risky or unsafe.
- Give a merge verdict or a severity. A broader review pass owns that gate.
- Take a wider scope mid-run, or anchor a finding outside the frozen one. A file that changes
  after the freeze is a different scope, and the run says so instead of re-reading it.
- Remeasure the tree or close the run. It counts what its thresholds need, with the command
  recorded beside each count; remeasuring the manifest and writing the run's receipt belong to the
  refactor phase described in [`docs/refactor-phase.md`](../../../docs/refactor-phase.md).

## The process

The diagram below is the skill's own step list: the fork at step 1, the four detection passes, the
counting and merging steps, the gate, and the emission at step 10. Every step box carries that
step's `Verify:`, where the skill gives one.

```mermaid
flowchart TD
    mode{"one mode, fixed at step 1"}
    mode -->|diff| d1["1a Derive the diff<br/>verify: each changed file and hunk listed"]
    mode -->|area| a1["1b Freeze the selector<br/>verify: each selector resolves to one target"]
    mode -->|"scope cannot be frozen"| blocked["BLOCKED form<br/>no derivable diff, or no single declaration"]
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
    findings --> s10["10 Class by the run's mode, then the template verbatim<br/>verify: class, anchor, measure, gate note, direction"]
    filtered --> s10
    unresolved --> s10
```

Two exits are easy to miss. `BLOCKED` is the only output when the scope cannot be frozen, and it
replaces the report instead of opening it. An empty scope is a valid result: the template comes out
with `Files in scope: 0` and `- (none)` in every list.

## Mistakes worth avoiding

- Asking for both modes at once. The run is blocked, not split down the middle.
- Reading an `RF-U<n>` as a candidate. It never receives a disposition, and no step can name one.
- Expecting a candidate below its threshold to be kept. It moves to `Filtered out` with its
  measure, or survives only by pointing to a copy outside the frozen scope, which N9 then decides.
- Expecting implementation steps. A rename, a formatting change or a trivial extract-method is N8,
  and a finding stops at one direction line.
- Handing over a diff and expecting a different one. The caller's diff is used exactly as given,
  and a file, function or directory handed over without being called a diff is not one.
- Expecting candidates from a non-TypeScript tree, or from generated, vendored or build output.
  Those files carry `out of language scope` and originate nothing.
- Reading `Filtered out` as a defect report. A cited row ID is not a claim that the code is wrong.
- Wanting a `Base:` ref on a dirty tree. The base is recorded only when the working tree is clean;
  otherwise the run prints `Base: absent`.
- Asking for a risk rating or a reachability call. That part comes back as the `Out of contract`
  line, and the rest of the report arrives intact.
