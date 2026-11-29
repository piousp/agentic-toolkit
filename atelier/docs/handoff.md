# Atelier

A prototype of a supervised software workflow: a deterministic state machine that drives one vertical slice of code work, with objective guards, one human approval, and the run record kept outside the model context.

The package is private and unpublished. It lives inside this repository but is not an artifact of it; `docs/pendings.md` records that the declared repository scope does not admit a package yet.

## Layout

`src/` holds thirteen modules: the CLI, the pipeline, the state machine, the objective guards, the durable runtime, the agent adapters, the judge seat, the model catalog, the byte accounting, the closed rejection vocabulary and the schema.

`test/` holds thirteen files, one per module, run by the built-in `node --test`.

## The machine

Three phases, walked forward: `ticket`, `implementation`, `verdict`. A lifecycle closes once. A transition is refused unless the record, the branch and the evidence agree, and the refusal is recorded as a code from a closed vocabulary rather than as prose.

The run record is a SQLite database through the built-in `node:sqlite`, so the package carries no native dependency.

The worker never reaches the shell. Its tool surface is read, write and a path check, all bounded by the ticket's `allowedPaths`, and the ticket's check runs outside the worker through the guards.

## What a run needs

A ticket in JSON, approved by a human before anything runs. Its fields: `schemaVersion`, `id`, `title`, `objective`, `testIntent`, `allowedPaths`, `contextPaths`, and `check` as `argv`, `cwd` and `timeoutMs`.

Two environment variables name the model boundary:

- `ATELIER_PROVIDERS_FILE`: the file that declares the providers this machine runs through. Without it the catalog is the one the model library ships, so the shell behaves as it did before the file existed.
- `ATELIER_AUTH_DIR`: the directory of the harness's own credential store. The credential is resolved per request and is never captured, cached, logged or written; a refusal names the source that did not resolve and never a value.

No provider or model identifier appears in the source. The worker and the judge are resolved from that file, and a missing boundary blocks the command instead of falling back to a catalog the caller did not ask for.

## Commands and exit codes

`init`, `approve-ticket`, `advance`, `resume` and `show`. Each names one step and runs no other.

`0`: the step advanced the run, resumed it, or completed it with a passing verdict.
`1`: the step was refused, the run closed without a passing verdict, or the command line was unusable.
`2`: the run is blocked; nothing was written.

## How to check it

    npm install        # once, needs the network
    npm test           # node --test
    npm run typecheck  # tsc --noEmit

Verified on 2026-11-29: 191 tests pass, the type check is clean, and the six offline checks of this repository pass with the directory in place.

## What is not covered

- The package's tests are outside `tests/run_tests.sh` and outside CI: both run offline and install nothing. A nested package has no job of its own here, and the published MCP server is in the same position.
- One oracle per run: the ticket's check. A repository's whole suite, static analysis and the quality of the tests themselves are not states of the machine.
- `resume` is covered from a stored state; a process killed mid-attempt is not.
- No lock between concurrent processes: two shells pointed at the same store are not prevented.
- The record of a real run lives outside this repository, because no tracked file may carry a provider or model identifier.

## Corrections to an earlier closing note

An earlier note said the prototype held nine modules and that the directory was untracked. It holds thirteen source files, and the directory had been hidden from `git status` by a local entry in `.git/info/exclude`, which no clone inherits. That note also gave the run evidence a branch of its own, when the branch carried no commit: the change a run verified existed only in a scratch directory.
