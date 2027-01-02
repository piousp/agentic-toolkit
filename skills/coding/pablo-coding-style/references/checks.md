# Checks

The evidence contract of the deterministic style check and the protocol of its adapters.

## Evidence contract

The evidence document carries the schema string `agentic-checks/evidence/v1`. The document is a
closed key set of exactly five top-level keys: `schema`, `tool`, `base`, `files` and `findings`.

| Key | Value |
|---|---|
| `schema` | the string `agentic-checks/evidence/v1` |
| `tool` | the check id, fixed at `style.rules` for this command |
| `base` | the commit the check ran against |
| `files` | the changed-file rows |
| `findings` | the findings |

A `files` row carries exactly four fields: `path`, the POSIX path of the changed file relative to
the root of the repository; `language`, a language of the closed suffix table of the command;
`adapter`, the file name of the adapter module that covers the language or `null` when no adapter
covers it; and `changedLines`, the ascending new-side line numbers the range touches in the file.

A finding is a closed key set of exactly eight keys: `id`, `rule`, `class`, `path`, `line`,
`value`, `threshold` and `detail`. A finding carries no `severity` key: severity is the record
attribute of the review area, and the deterministic layer never assigns one.

| Class | Meaning |
|---|---|
| `A` | a deterministic blocking check: the measurement crossed its threshold and the command exits 1 |
| `B` | a deterministic proxy with a declared limit: the evidence of a reviewer decision, never a gate |
| `C` | a judgment answered with an explicit review question and the evidence it requires, never a bare gate |

The `id` of a finding is `det.F<n>` with `n` starting at 1, assigned by the writing script in the
emission order: the POSIX path of the file, then the line, then the rule, ties keeping the order the
adapters returned.

An adapter emits a class-A finding only for a measurement that crosses its threshold, so a class-A
finding is a crossed threshold and the command exits 1, while a class-B or class-C finding is a
signal of its rule and leaves the exit code at 0.

Every rule name this skill publishes is `style.<name>`, and this document is their one home: the
ticket that ships a rule publishes its name, its class and its limit here.

## Adapter protocol

An adapter is a module of the closed name `style_adapter_<language>.py`, flat in the `scripts/`
directory of this skill beside the command, discovered by its file name: the command calls
`style_adapter_<language>.py` for a language of its closed suffix table when that file exists, and
writes `adapter: null` in the row of that language when it does not.

An adapter exposes exactly one entry point, `check_files(files, thresholds)`: `files` is the rows of
its own language in path order and `thresholds` the effective thresholds: the built-in defaults of
`## Thresholds and defaults` overridden by the keys of the config file. It returns the findings of
its language, each one of the seven keys `rule`, `class`, `path`, `line`, `value`,
`threshold` and `detail`; the command assigns `id`.

An adapter imports the Python standard library only and shells out to no language toolchain: it
reads the files it is given and measures them in Python.

## Rules

The rules this skill publishes, their class and their limit. A class-A finding crosses its
threshold and blocks the check; a class-B finding is a signal with a null threshold and never
blocks.

| Rule | Class | Limit |
|---|---|---|
| `style.cyclomatic` | `A` | cyclomatic complexity over 20 |
| `style.nesting` | `A` | control structure nesting over 4 |
| `style.function-length` | `A` | more than 50 source lines from the `def` line to its last statement, blank and comment lines included |
| `style.cognitive` | `B` | none; recorded as a signal with a null threshold |

## Thresholds and defaults

`checks.config.json` at the root of the repository is the config file of the check, and the
document below is its default: the twelve keys of the closed key set, in the order the command
publishes them.

```json
{
  "coverage.min": 80,
  "complexity.cyclomatic": 20,
  "complexity.depth": 4,
  "complexity.length": 50,
  "duplication.max": 5,
  "mutation.high": 80,
  "mutation.low": 60,
  "mutation.break": null,
  "mutation.timeoutFactor": 1.5,
  "mutation.timeoutMs": 5000,
  "mutation.budgetMs": 60000,
  "mutation.overheadMs": 0
}
```

The key set is closed: a key outside it is refused with exit code 2 naming the key, at any depth.
A value of the wrong type is refused the same way, and a boolean is refused wherever a number is required.
`mutation.break` takes `null` or an integer and never a float,
`mutation.timeoutFactor` takes an integer or a float and never `null`,
`mutation.budgetMs` takes `null` or an integer, and every other key takes an integer.

The `severity.<rule>` family is optional and absent from the defaults: `<rule>` is one of the rule
names of `## Rules` above, `style.cyclomatic`, `style.nesting`, `style.function-length` or
`style.cognitive`, and the value is one of `BLOCK`, `HIGH`, `MEDIUM`, `LOW`, `NIT`.
Any other member of the family and any other value is refused naming the key.

The per-mutant timeout is netTimeMs * timeoutFactor + timeoutMS + overheadMs.
`timeoutMS` is the value of the `mutation.timeoutMs` key, `timeoutFactor` of `mutation.timeoutFactor`, `overheadMs` of `mutation.overheadMs`, and `netTimeMs` is the net execution time of one mutant in milliseconds.

`mutation.break` at `null` never fails the build, and a numeric `mutation.break` fails the build when the mutation score is under it.

`mutation.budgetMs` caps a mutation run in wall-clock milliseconds, defaults to `60000`, and `null` sets no cap.

## Rule classes

Every marked bullet of `SKILL.md` is one of the three classes the evidence contract already names.

- `A`: a deterministic blocking check. A program measures the rule against its threshold, and a
  finding that crosses the threshold blocks the check with exit code 1.
- `B`: a deterministic proxy with a declared limit. The measurement is evidence for the reviewer,
  carries a null threshold and never blocks the check.
- `C`: a judgment answered with an explicit review question, the evidence it requires and never a
  bare gate.

The table below classifies every marked bullet of `SKILL.md`: one row per bullet line that carries
at least one of `[ALWAYS]`, `[NEVER]` or `[WHEN]`, in ascending line order. The `marker` cell lists
every marker token of its bullet in source order, repeats included. The `rule` cell is the unique
kebab-case name of the bullet. The `check` cell names the finding rules the bullet maps to, each
one a rule of `## Rules` whose published class equals the row's class, or `none` when no rule
measures it; a class-`B` row appends its declared limit after `; limit: `.

| line | marker | rule | class | check |
|---|---|---|---|---|
| 12 | [ALWAYS] | simple-over-elegant | B | `style.cognitive`; limit: none; recorded as a signal with a null threshold |
| 13 | [ALWAYS] | explicit-over-clever | C | none |
| 14 | [NEVER] | no-explaining-comments | C | none |
| 16 | [ALWAYS] | reuse-existing-code | C | none |
| 22 | [WHEN] | yagni | C | none |
| 23 | [WHEN] | kiss | C | none |
| 24 | [WHEN] | dry | C | none |
| 25 | [WHEN] | solid | C | none |
| 26 | [ALWAYS] [WHEN] | low-cyclomatic-complexity | A | `style.cyclomatic`, `style.function-length` |
| 27 | [ALWAYS] [WHEN] | avoid-nested-logic-calls | A | `style.nesting` |
| 28 | [ALWAYS] [WHEN] | gof-patterns | C | none |
| 29 | [NEVER] [WHEN] | no-speculative-abstractions | C | none |
| 30 | [ALWAYS] [WHEN] | dont-reinvent-the-wheel | C | none |
| 31 | [ALWAYS] [WHEN] | unix-philosophy | C | none |
| 32 | [WHEN] | light-fp | C | none |
| 33 | [ALWAYS] | tests-are-part-of-the-deliverable | C | none |
| 34 | [ALWAYS] [ALWAYS] [WHEN] | data-structures-first | C | none |
| 35 | [ALWAYS] [WHEN] | composition-over-inheritance | C | none |
| 36 | [NEVER] [WHEN] | scientific-code | C | none |
| 37 | [ALWAYS] [ALWAYS] [NEVER] [WHEN] | thin-entry-points | C | none |
| 81 | [ALWAYS] | state-assumptions | C | none |
| 83 | [ALWAYS] | name-a-simpler-approach | C | none |
| 84 | [ALWAYS] | stop-at-confusion | C | none |
| 85 | [ALWAYS] | conservative-interpretation | C | none |
| 86 | [ALWAYS] | closest-precedent-first | C | none |
| 88 | [ALWAYS] | assumption-in-code | C | none |
| 92 | [ALWAYS] | diagnose-before-patching | C | none |
| 94 | [ALWAYS] | verify-stated-cause | C | none |
| 104 | [NEVER] | no-why-comments | C | none |
| 107 | [NEVER] | no-rejected-alternatives-in-comments | C | none |
| 108 | [WHEN] | comment-three-questions | C | none |
| 113 | [ALWAYS] | justification-in-a-readable-place | C | none |
| 115 | [NEVER] | no-editing-unrelated-comments | C | none |
| 127 | [NEVER] | no-improving-adjacent-code | C | none |
| 128 | [NEVER] | no-refactoring-unbroken-code | C | none |
| 129 | [ALWAYS] | respect-existing-style | C | none |
| 130 | [ALWAYS] | remove-your-unused-code | C | none |
| 131 | [ALWAYS] | mention-unrelated-problems | C | none |
| 132 | [ALWAYS] | trace-every-changed-line | C | none |
| 136 | [ALWAYS] | behavior-over-design-purity | C | none |
| 137 | [NEVER] | no-regression-for-a-better-model | C | none |
| 138 | [NEVER] | no-breaking-contracts | C | none |

## Class C review questions

Every rule the classification table classifies as `C` asks the reviewer one question and names the
evidence the answer requires.

| rule | question | evidence |
|---|---|---|
| explicit-over-clever | Does the code state what it does where it is read, or does the reader reconstruct it from clever expressions? | the changed lines read without the conversation that produced them |
| no-explaining-comments | Does a comment in the change explain or justify the implementation or the design? | the comment tokens the range adds beside the line each one describes |
| reuse-existing-code | Is there existing code the change could reuse instead of a new copy? | the search of the repository for the shape the change adds and the helpers it found |
| yagni | Does the change add a feature, a branch or an abstraction that no caller needs yet? | the callers of the new names in the same change, or their absence |
| kiss | Is this the simplest expression of the behavior the request asks for? | the shape of the changed function beside a simpler shape the same behavior admits |
| dry | Is knowledge copied from another place that changes for a different reason? | the duplicated lines and the two call sites that would change together |
| solid | Does the change put unrelated reasons to change behind one name? | the reasons the new name would change, listed beside its callers |
| gof-patterns | Is a named pattern applied to a variation that exists, rather than as a ritual? | the variation the pattern manages and the call site that already shows it |
| no-speculative-abstractions | Does the abstraction serve a variation that exists today, or one imagined for later? | the second caller or second implementation the abstraction has now, or its absence |
| dont-reinvent-the-wheel | Does the new shape match a known pattern the repository already names instead of a new invention? | the pattern name and the repository reference that documents it |
| unix-philosophy | Does the component compose with its callers through a plain interface and stay out of their decisions? | the input, output and exit code of the component at its boundary |
| light-fp | Does the change choose imperative or functional style deliberately for this case? | the mutation, error value or composition the change uses and where it is confined |
| tests-are-part-of-the-deliverable | Does the change arrive with the test that pins the behavior it adds? | the changed or added test lines that fail when the change is reverted |
| data-structures-first | Does every value the data model can take name a real case of the domain? | the type or table of the new value and the case each value names |
| composition-over-inheritance | Is inheritance used here where composition would carry the variation? | the inheritance edge and the variation it manages |
| scientific-code | Does the code reach hidden state, implicit dependencies, time or randomness that a test cannot isolate? | the imports, clock or random source the changed lines call beside the arguments they take |
| thin-entry-points | Does the entry point delegate at once, or does business logic live in the glue? | the changed lines of the entry point beside the service that would own each of them |
| state-assumptions | Does the change state its assumptions and ask when uncertain? | the assumptions named in the report or the tests, and the open question left for the user |
| name-a-simpler-approach | Does the change say so when a simpler approach exists? | the simpler approach named in the change description or the report |
| stop-at-confusion | Does the change stop and name the confusion instead of guessing an interpretation? | the named confusion in the report beside the interpretation chosen |
| conservative-interpretation | When no user can answer, did the change pick the most conservative interpretation and list its alternatives? | the alternatives listed in the report and the scope kept |
| closest-precedent-first | Does the change cite the closest precedent it found, including a contradicting one it surfaced? | the precedent paths the change names and the conflict it reported |
| assumption-in-code | Does an assumption that survives into merged code live in a test or a type rather than in a comment? | the test line or type witness that fails when the assumption is violated |
| diagnose-before-patching | Does the change patch the cause the review comment names, or only its symptom? | the cause named in the reply and the line that changed for it |
| verify-stated-cause | Was the stated cause checked before acting on it? | the check that confirmed the cause, given as the command and its output |
| no-why-comments | Does a comment in the change document why the code does what it does? | the added comment lines beside the shape that would make each one unnecessary |
| no-rejected-alternatives-in-comments | Does a comment record a rejected alternative, a tradeoff or an apology beside the line it excuses? | the added comment lines and the commit message, report or test name that should carry the reason |
| comment-three-questions | Before writing such a comment, were the three questions answered and the change redesigned? | the three answers in the report and the redesign that followed |
| justification-in-a-readable-place | Did a justification that must survive reach the commit message, the test name, the change description or the report? | the commit message, test name or change description carrying it |
| no-editing-unrelated-comments | Does the change edit an existing comment outside the lines the request changes? | the diff hunk of the edited comment beside the request that names it |
| no-improving-adjacent-code | Does the change improve adjacent code, comments or formatting? | the diff hunks outside the lines the request asks for |
| no-refactoring-unbroken-code | Does the change refactor code that is not broken and that the request does not name? | the moved or renamed lines beside the request that names them |
| respect-existing-style | Does the change respect the existing style of the file, even where the author would do it differently? | the neighbouring lines beside the new ones and their shared convention |
| remove-your-unused-code | Does the change remove only the imports, variables and functions its own edit left unused? | the removed names and the changed line that made each one unused |
| mention-unrelated-problems | Does the change mention an unrelated problem it found instead of fixing it? | the unrelated problem named in the report beside the line that shows it |
| trace-every-changed-line | Does every changed line trace directly to the request? | the request item each diff hunk serves |
| behavior-over-design-purity | Does the change keep existing behavior over a design it considers purer? | the existing behavior the change preserves and the test or caller that observes it |
| no-regression-for-a-better-model | Does the change accept a regression because the new model feels better? | the behavior before and after the change at the same public interface |
| no-breaking-contracts | Does the change break an API, contract, workflow or interface the request does not name, with the cost understood? | the public signatures the change alters beside the request that asks for it |

## Second opinion

A class-`C` judgment can leave the reviewer between two readings. When it does, the reviewer may
ask for a second opinion through `skill:decision-delegate`, which answers with a probability for
each option instead of an argument. The reviewer
takes a label only at the threshold `skill:decision-delegate` sets for the question, above 0.5, and
reads an abstention otherwise. A second opinion never overturns a measured class-A finding: the
measurement is the evidence and the second opinion only informs a judgment no program measures.
