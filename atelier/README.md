# Atelier

A supervised software workflow: one vertical slice of code work driven by a deterministic state machine, with objective guards, one human approval, and the run record kept outside the model context.

The package is private and unpublished. It lives inside this repository without being an artifact of it; [docs/pendings.md](docs/pendings.md) records what that costs.

## Goal

Take an initial prompt and a goal, and carry them to an implemented, reviewed change: automated and autonomous in the work, deterministic and persistent in the state, auditable and verifiable in the record. A third party should be able to recheck a run from the evidence it left, and no step may report success on a guard that did not pass.

That is the target. What exists today is the machine that walks one slice once a human has written the slice down as a ticket. The entry from a prompt and a goal is still manual, and [docs/roadmap.md](docs/roadmap.md) keeps the distance.

## The walk

```mermaid
flowchart TD
    init(["init<br/>run record, branch, base commit"]) --> ticket["phase ticket"]
    ticket -->|"approve-ticket"| baseline{"the ticket's check<br/>on the base commit"}
    baseline -->|"red"| refusal["refusal recorded<br/>the phase stays"]
    baseline -->|"green"| approval[("approval bound<br/>to the ticket's sha256")]
    approval -->|"advance"| gate{"ticket parses<br/>and approval matches?"}
    gate -->|"no"| refusal
    gate -->|"yes"| impl["phase implementation"]
    impl -->|"advance"| worker["worker attempt<br/>reads and writes inside<br/>the ticket's paths"]
    worker --> guards{"objective guards"}
    guards -->|"red"| refusal
    guards -->|"green"| verdict["phase verdict"]
    verdict -->|"advance"| recheck{"objective recheck<br/>outside the model"}
    recheck -->|"red"| refusal
    recheck -->|"green"| judge["judge seat<br/>ticket, diff, receipts"]
    judge --> done(["lifecycle completed<br/>verified, partial or failed"])
    guards -.-> codes["EMPTY_DIFF, DIFF_OUTSIDE_PATHS,<br/>DIFF_INVALID, CHECK_FAILED,<br/>CHECK_TIMEOUT, EVIDENCE_TOO_LARGE"]
    refusal -.-> record[("run record<br/>one receipt per transition")]
    done -.-> record
```

Three phases, walked forward: `ticket`, `implementation`, `verdict`. A lifecycle closes once.

`ticket` holds the slice and the human gate. `approve-ticket` runs the ticket's own check on the base commit, and an approval is only granted over a green baseline; the approval is bound to the sha256 of the ticket, so editing the ticket after the fact voids it. `advance` leaves the phase only when the ticket parses, the approval matches the artifact under decision and the baseline is green.

`implementation` hands the ticket to a worker. The worker reads and writes, and every path it reaches is bounded by the ticket: `contextPaths` are readable, `allowedPaths` are readable and writable, and anything else is refused by the tool layer rather than by the prompt. The ticket's check runs outside the worker, through the guards, and the transition is decided by what the workspace holds afterwards: an empty diff, a diff outside the declared paths, an invalid diff, a red check, a timeout or evidence over the cap all keep the phase where it is.

`verdict` measures the slice again, without the model involved. A red recheck stays at `verdict` and never reaches the judge, so the model cannot overrule a guard. A green recheck seats the judge over the ticket, the diff and the receipts, and its answer closes the lifecycle as `verified`, `partial` or `failed`.

`resume` walks the phase the run is in from the attempt the record already admitted, and is held to the same guards as the attempt it continues.

## What a run needs

A ticket in JSON, written and approved by a human before anything runs: `schemaVersion`, `id`, `title`, `objective`, `testIntent`, `allowedPaths`, `contextPaths`, `check` as `argv`, `cwd` and `timeoutMs`.

Two environment variables name the model boundary:

- `ATELIER_PROVIDERS_FILE`: the file that declares the providers this machine runs through. Without it the catalog is the one the model library ships.
- `ATELIER_AUTH_DIR`: the directory of the harness's own credential store. The credential is resolved per request and is never captured, cached, logged or written; a refusal names the source that did not resolve, never a value.

No provider or model identifier appears in the source. A missing boundary blocks the command instead of falling back to a catalog the caller did not ask for.

## Commands and exit codes

`init`, `approve-ticket`, `advance`, `resume` and `show`. Each names one step and runs no other.

| Exit | Meaning |
|---|---|
| `0` | the step advanced the run, resumed it, or completed it with a passing verdict |
| `1` | the step was refused, the run closed without a passing verdict, or the command line was unusable |
| `2` | the run is blocked; nothing was written |

## What the record holds

The run record is a SQLite database through the built-in `node:sqlite`, so the package carries no native dependency. Every request lands as a receipt with a revision, the phase it came from, the phase it asked for, an outcome, the code that decided it, the reason in prose, the paths the rejection blamed and the identity of the artifact under decision.

Two families of code, both closed: a domain rejection is recorded and leaves the state where it was; a protocol error is refused before any rule runs and mutates nothing. A code cannot exist in one family and not in the other, because the list in `src/codes.ts` is the single declaration.

## How to check it

    npm install        # once, needs the network
    npm test           # node --test
    npm run typecheck  # tsc --noEmit

Whatever a change to this directory does, the six offline checks of the repository still have to pass.

## What is not covered

- One oracle per run: the ticket's check. A repository's whole suite, static analysis and the quality of the tests themselves are not states of the machine.
- The package's tests are outside `tests/run_tests.sh` and outside CI: both run offline and install nothing.
- `resume` is covered from a stored state; a process killed mid-attempt is not.
- No lock between concurrent processes: the record admits one attempt by compare-and-set, which does not cover two shells started by hand.
- The record of a real run lives outside this repository, because no tracked file may carry a provider or model identifier.

[docs/handoff.md](docs/handoff.md) describes the state of the prototype and how it was verified; [docs/pendings.md](docs/pendings.md) lists the gaps a reader would otherwise find by stumbling into them.
