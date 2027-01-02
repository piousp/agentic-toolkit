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
its own language in path order and `thresholds` the object of the config file, empty when the
invocation names none. It returns the findings of its language, each one of the seven keys `rule`,
`class`, `path`, `line`, `value`, `threshold` and `detail`; the command assigns `id`.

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
