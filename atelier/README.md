# Atelier

A supervised software workflow: one approved goal carried across chained runs to an implemented, reviewed and refactored change, with objective guards, one human approval, and the run record kept outside the model context.

The package is private and unpublished. It lives inside this repository without being an artifact of it; [docs/pendings.md](docs/pendings.md) records what that costs.

## Goal

Take one goal that a human approved, and carry it across chained runs to a change that is implemented, reviewed and refactored: automated and autonomous in the work, deterministic and persistent in the state, auditable and verifiable in the record. A third party should be able to recheck a run from the evidence it left, and no step may report success on a guard that did not pass.

The walk that reaches it exists. The ticket is derived from the goal by a seat instead of written by hand, the change is reviewed by two seats, the verdict is decided by a third, and the round that closes opens the one that follows it. [docs/roadmap.md](docs/roadmap.md) keeps what is still missing.

## The walk

```mermaid
flowchart TD
    init(["init: run record, branch, base commit"]) --> ticket["phase ticket"]
    ticket -->|"approve-goal"| baseline{"the goal's check on the base commit"}
    baseline -->|"red"| refusal["refusal recorded, the phase stays"]
    baseline -->|"green"| approval[("approval bound to the goal's sha256")]
    approval -->|"advance"| planner{"planner seat: a ticket inside the goal?"}
    planner -->|"no"| refusal
    planner -->|"yes"| impl["phase implementation"]
    impl -->|"advance"| worker{"worker attempt inside the ticket's paths, objective guards"}
    worker -->|"red"| refusal
    worker -->|"green"| review["phase review"]
    review -->|"advance"| seats{"reviewer and qa seats, severity rule"}
    seats -->|"blocking finding"| fix["one fix attempt over the ticket's scope"]
    fix --> seats
    seats -->|"still blocked, attempt spent"| failed(["failed with REVIEW_BLOCKED"])
    seats -->|"nothing blocking"| verdict["phase verdict"]
    verdict -->|"advance"| recheck{"objective recheck outside the model"}
    recheck -->|"red"| refusal
    recheck -->|"green"| decision{"decision seat: verified or partial"}
    decision -->|"escalate"| appeal["appeal seat: one answer"]
    appeal -->|"verdict"| refactor["phase refactor"]
    decision -->|"verdict"| refactor
    refactor -->|"advance"| detect{"detection over the area the goal owns"}
    detect -->|"a candidate, a round left"| sibling["the next round measured and opened"]
    detect -->|"nothing, or the rounds spent"| done(["the round closes with the verdict"])
    sibling --> done
    refusal -.-> record[("run record: one receipt per transition")]
    failed -.-> record
    done -.-> record
```

Five phases, walked forward: `ticket`, `implementation`, `review`, `verdict`, `refactor`. A phase is the number of advances the run's history holds, so no phase ever regresses and a step that stays where it is adds no advance.

`ticket` holds the goal and the human gate. `init` creates the run on the branch and base commit it was given. `approve-goal` runs the check the goal's `json projection` names, from the repository root, and grants the approval only over a green baseline; the approval is bound to the sha256 of the goal bytes, so editing the goal after the fact voids it. `advance --from ticket` asks the planner seat for a ticket — unless the store already holds a derivation the goal contains — and keeps the document the `derive_ticket` tool validated. The phase is left only when the approval matches the goal under decision, the derived ticket's paths stay inside the area the goal owns and its check is the goal's own check; a ticket outside either is refused as `TICKET_OUTSIDE_GOAL` and the refusal is handed to the next derivation.

`implementation` runs one worker attempt. The worker reads and writes, and every path it reaches is bounded by the ticket: `contextPaths` are readable, `allowedPaths` are readable and writable, and anything else is refused by the tool layer rather than by the prompt. What decides the phase is measured outside the worker: the branch and commit are the recorded ones, the diff is not empty, every changed file is an allowed path, the patch is text rather than binary and carries no whitespace damage, the patch fits its size cap, and the ticket's check exits zero within its timeout. Any of those failing keeps the phase where it is, with the guard's own code on record, and the refusal — never a transcript — is what the next attempt is handed.

`review` measures the change with two seats over the same diff, consulted in parallel and read-only by construction, each answering through `report_review` with findings that name a path the diff touched and a line of it. The rule over their answers is deterministic: a `BLOCK` or `HIGH` finding opens one fix attempt — an implementer attempt over the ticket's own scope, handed the round's seams as its refusal — and the diff it leaves comes back to both seats. With that attempt spent and a finding still blocking, the rule closes the run `failed` with `REVIEW_BLOCKED`. A round whose gate nobody measured stays at `review` instead of reading as clean.

`verdict` measures the slice again before any seat is consulted: the ticket's check runs outside the model, and the diff is measured again. A red recheck keeps the phase at `verdict` with `OBJECTIVE_RECHECK_FAILED` and never reaches a seat, so no model can overrule a guard. A green one hands the decision seat the ticket, both guard receipts, the patch and the paths it touched, the newest document of each review seat, the last refusal and the workspace; the seat answers `verified` or `partial`, or escalates, and the appeal seat is consulted once and whatever it answers stands. A document that does not parse is `DECISION_INVALID`, and an appeal that escalates too is `ESCALATION_EXHAUSTED`. A verdict advances the run to `refactor`.

`refactor` runs the detection over the area the goal owns, sealed by the sha256 of the tracked files' bytes, with the published refactor planner's contract as its instructions; the block it answers with is recorded verbatim. A detection that found nothing closes the round with the verdict the decision seat already returned. A candidate spends the part of the chain's cycle budget this round still holds: the count is asked once, in round 1, inside a band of one to four, and every later round reads it from round 1's row; the P1 and P2 rows reach the plan seat, whose `## BLOCKED` form closes the round, and the P3 ids are offered to the decision seat. The goal's check is then measured again for the next round's baseline, and when it is green the next round's store and run are created before this run completes with the same verdict.

`resume` picks up where a dead process stopped. An attempt the store left in flight is continued in the conversation it was admitted with, held to the same guards as the attempt it continues; each interruption counts, and at the restart limit the attempt ends with `RESTART_LIMIT_REACHED` without advancing anything. An answer the store already holds is not asked for again: the resume measures what it left and commits the transition that measurement earns.

## The chain

One store holds one run, and a chain is one store per round. The store is an operator argument; when the pipeline opens the next round it writes a sibling directory named after that round, holding the same file name, so a store at `<chain>/round-1/store.sqlite` opens `<chain>/round-2/store.sqlite`. Nothing else decides where a round lives: the path is arithmetic over the store the round was given — its parent directory's parent, a directory named for the next round, and the same file name.

What links a round to the one before it is the run document. Every round carries the `chainId` of the chain and its own `round`, and every round after the first names the `previousRunId` it follows and the `previousStore` that run was recorded in. The next round inherits the goal bytes and their hash, the approval — which binds those bytes, and they did not change — the branch and base commit, and the ticket the goal already earned, so a round pays no planner call for a ticket the goal already has. Its baseline is the green check just measured, and it starts idle in `ticket` with nothing executed.

`show` prints the chain the store belongs to, with its rounds in order from round 1: each round carries its own store, its run view — the run, its phase, revision, status and verdict, its restart limit, the current conversation, one entry per attempt, the approval, the last refusal, the judgement, the history and the receipts — the artifact the decision seat judged in that round, and the artifact the round closed with. How the chain ended is stated on its last round, as one of three endings read from the record and never from a code: nothing above the threshold to refactor, the cycle budget spent with candidates left, or a plan the seat refused, while a round the chain went on from reads as followed. It reads through a read-only projection, so printing it writes nothing and needs no model.

## The seats

Every seat is staffed the same way: a pair of environment variables named after the seat, a closed surface, and instructions the seat carries itself — a standing constant for the worker, the planner and the review seats, and the body of a published contract under `agents/` for the decision and detection seats. A seat that only reviews or decides is offered six tools — `read`, `write`, `edit`, `grep`, `find` and `ls` — with its write and edit tools built over an empty write scope, so it changes nothing whatever path it names. The worker is the one attempt that writes, and it writes only inside the ticket, through `read`, `write`, `edit` and the ticket's own check.

| Seat | Pair it is read from | What it answers through |
|---|---|---|
| worker | `ATELIER_WORKER_PROVIDER`, `ATELIER_WORKER_MODEL` | its prose, through the tools `read`, `write`, `edit` and `run_check`, the last one only when the ticket has a check |
| planner | `ATELIER_PLANNER_PROVIDER`, `ATELIER_PLANNER_MODEL` | the `derive_ticket` tool |
| reviewer | `ATELIER_REVIEWER_PROVIDER`, `ATELIER_REVIEWER_MODEL` | the `report_review` tool |
| qa | `ATELIER_QA_PROVIDER`, `ATELIER_QA_MODEL` | the `report_review` tool |
| decision | `ATELIER_DECIDER_PROVIDER`, `ATELIER_DECIDER_MODEL` | one JSON document as text |
| appeal | `ATELIER_DECIDER_STRONG_PROVIDER`, `ATELIER_DECIDER_STRONG_MODEL` | one JSON document as text |
| detection and plan | `ATELIER_REFACTOR_PROVIDER`, `ATELIER_REFACTOR_MODEL` | the headings of its contract's two forms, as text |

The decision and detection seats answer in prose, and their prose is parsed before it is believed: a decision that does not parse is `DECISION_INVALID`, a detection block that does not parse is `SCHEMA_UNSUPPORTED`, and neither leaves a row. The planner and the review seats answer through a tool, so no prose of theirs is parsed at all.

Two more variables name the model boundary the shell builds: `ATELIER_PROVIDERS_FILE` declares the providers this machine runs through, and `ATELIER_AUTH_DIR` names the directory of the harness's own credential store. Without the first, the catalog is the one the model library ships. A credential is resolved per request and is never captured, cached, logged or written; a refusal names the source that did not resolve, never a value.

No provider or model identifier appears in the source. Each command resolves the pairs its step consults, and only those — `advance --from ticket` the planner's, `--from implementation` and `resume` the worker's, `--from review` the worker's and both review seats', `--from verdict` both decision seats', and `--from refactor` the detection seat's and the decision seat's. A pair that is missing, that names a model the catalog does not hold, or whose credential does not resolve blocks the command before the step runs and before anything is written. The commands that only read or write the record — `init`, `approve-goal` and `show` — resolve no pair at all, so a misconfigured boundary never makes a run unreadable.

## Refusals

Two families of code, both closed, declared once in `src/codes.ts`. A domain rejection is recorded in the receipt and names why the request was refused: the state stays where it was, and the paths that caused it travel with the code. A protocol error is refused before any rule runs and mutates nothing. A code cannot exist in one family and not in the other, because the list is the single declaration and both the union type and the receipt validator are derived from it.

The domain codes, by what they name:

- Objective guards, measured outside the model: `BASELINE_FAILED`, `WORKSPACE_MISMATCH`, `EMPTY_DIFF`, `DIFF_OUTSIDE_PATHS`, `DIFF_INVALID`, `CHECK_FAILED`, `CHECK_TIMEOUT`, `EVIDENCE_TOO_LARGE`.
- The check the seat ran beside the check the guard ran: `CHECK_DISAGREEMENT`, which is recorded beside the transition and refuses nothing.
- Artifact validation, rejected by the parsers: `TICKET_INVALID`, `GOAL_INVALID`, `DECISION_INVALID`, `SCHEMA_UNSUPPORTED`.
- Tool boundaries, refused by the tool layer: `TOOL_REFUSED`, `TOOL_ENV_MISSING`.
- Lifecycle transitions: `INVALID_TRANSITION`, `RUN_COMPLETED`, `HUMAN_APPROVAL_REQUIRED`, `DERIVATION_PENDING`, `TICKET_OUTSIDE_GOAL`, `ATTEMPT_IN_FLIGHT`, `OBJECTIVE_RECHECK_FAILED`, `RESTART_LIMIT_REACHED`, `REVIEW_BLOCKED`, `MODEL_UNAVAILABLE`, `DECISION_PENDING`, `ESCALATION_EXHAUSTED`.

The protocol errors are `RUN_BUSY`, `REQUEST_ID_CONFLICT`, `REVISION_CONFLICT` and `STORE_INCONSISTENT`.

## Commands and exit codes

`init --goal <file>`, `approve-goal`, `advance --from <phase>`, `resume` and `show`. Each names one step and runs no other. Every command takes `--store <file>` and `--workspace <dir>`, and every command accepts `--restart-limit <n>`, which defaults to five.

| Exit | Meaning |
|---|---|
| `0` | the step advanced or resumed the run, completed it with a `verified` verdict, or read a record and printed it |
| `1` | the step was refused, the run closed without a passing verdict, or the command line was unusable |
| `2` | the run is blocked and nothing was written, the store holds no run, or the chain cannot be walked and nothing was printed |

## What a run needs

A goal document, written and approved by a human before the walk starts: prose, and exactly one fenced block labelled `json projection` carrying `areaScope`, the paths the goal owns, and `check` as `argv`, `cwd` fixed to the repository root and `timeoutMs`. The document is capped at 128 KiB, and its bytes are what the run is bound to.

A clean worktree on the branch and base commit the run names. `init` refuses a dirty worktree, another branch or another commit without writing anything, and every attempt is measured against that recorded identity.

A store: one file, one run. The store is an operator argument, and the run document it holds carries the chain, the round, the links back, the baseline, the approval, the last refusal and the disagreement the seat and the guard may have had.

The environment that names the model boundary, as described above.

## What the record holds

The run record is a SQLite database through the built-in `node:sqlite`, so the package carries no native dependency. It is one file per run, opened with the durability it verifies on open: a connection whose `synchronous` pragma does not read back as `full` is refused rather than used.

The runtime's own tables hold the closed documents of the round beside the durable package's schema: the run document, one attempt policy per admitted attempt, the conversation reference, one answer with its evidence per attempt, the interruption count per attempt, the judgement the run closed on, the derived tickets, the review documents, the decisions with the engine that produced each one and the scope it answered, the plan and candidate blocks verbatim, and the receipt of the checks a seat ran. Every artifact is validated on the way in and on the way out, so the store never holds a shape the code does not know.

A receipt is written for every transition that passed the commit path, with the revision that request produced. The history and the receipts are not the same list: creating the run, admitting an attempt and ending one at its restart limit each record a transition without passing the commit path, so the receipts are the commits that passed it.

## How to check it

    npm install        # once, needs the network
    npm test           # node --test
    npm run typecheck  # tsc --noEmit

Whatever a change to this directory does, the six offline checks of the repository still have to pass.

## What is not covered

- One oracle per run: the goal's check. The repository's whole suite, static analysis and the quality of the tests themselves are not states of the machine.
- The decision seat has one engine. `classifier` is a value of the closed vocabulary with nothing behind it; only the chat engine exists, and it reads no file, so its evidence is the prompt.
- A store may live inside the workspace, where a seat is kept out of it by the path policy and not by the reserved-segment guard, which names only `.git` and `.runs`. Nothing exercises a store placed there.
- The run id of the round that follows is a naming choice made where the round opens, and nothing derives it.
- `show` reports the restart limit the command line carried, not the one the store was opened with.
- The package's tests are outside `tests/run_tests.sh` and outside CI: both run offline and install nothing.
- No lock between concurrent processes: the record admits one attempt by compare-and-set, which does not cover two shells started by hand.
- The record of a real run lives outside this repository, because no tracked file may carry a provider or model identifier.

[docs/handoff.md](docs/handoff.md) states what a change to the package must preserve; [docs/roadmap.md](docs/roadmap.md) orders what remains, and [docs/pendings.md](docs/pendings.md) records the decisions still open.
