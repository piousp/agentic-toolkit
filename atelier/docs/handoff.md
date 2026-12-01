# Atelier handoff

What a reader needs before changing the package: the modules and what each owns, the invariants a change may not break, the layout of the store, the environment the seats are read from, and the checks that have to pass before the change is done. The walk itself is in [README.md](../README.md); the open decisions are in [pendings.md](pendings.md) and the order of what remains is in [roadmap.md](roadmap.md).

## Layout

`src/` holds nineteen modules, one concern each:

- `agents.ts`: the worker attempt — the pair it runs on, the closed surface it is offered, the path policy its tools apply, and the conversation a resume continues.
- `bytes.ts`: the size caps of the evidence, the byte length of a text and its sha256, all pure.
- `catalog.ts`: the catalog a caller's providers are declared into, and the two sources a credential is resolved from at request time and never captured.
- `chain.ts`: the layout of a chain's rounds, the path of the store that follows one, and the read-only walk over the links.
- `cli.ts`: the shell — the flags, the executors the guards run through, the exit codes, and which pairs each command resolves.
- `codes.ts`: the two closed families of refusal, declared once.
- `decider.ts`: the decision document and its validator, the closed engine vocabulary, and the chat engine that answers one dispatch.
- `goal.ts`: the goal document, its `json projection` block, and the containment a derived ticket is measured by.
- `guards.ts`: the objective guards — baseline, workspace identity, path policy, diff evidence and the ticket check — over injected executors.
- `harness.ts`: the attempt driver over the durable package's `Harness`, one conversation per attempt, reopened only for a resume.
- `machine.ts`: the transition rules of every phase, pure, with no I/O and no model.
- `pipeline.ts`: the steps of the walk, the state each one executes from, and the closure or the opening of a round.
- `planner.ts`: the planner seat, whose one answer is the `derive_ticket` tool.
- `refactorLane.ts`: the detection and plan envelopes, the sealed selector, the candidate parser and the cycle band.
- `review.ts`: the review document, the two review seats, and the severity rule that turns a finding into a fix attempt.
- `runtime.ts`: the store — its closed documents, its commits and receipts, the resume, and the read-only projection.
- `schema.ts`: the phase vocabulary and the closed documents a run is made of.
- `seatDriver.ts`: one conversation per seat call, over the run's store and the closed seat surface.
- `seats.ts`: the seat adapter — the instructions a seat runs with, the pair named after the seat, the closed surface and the closed answer tools.

`test/` holds nineteen files, one per module, run by the built-in `node --test`. The package has no entry point of its own: the CLI is `main` in `src/cli.ts`, and nothing outside `test/` imports it.

## Invariants

A change may move any of this only by changing the invariant deliberately, in the same commit as the code that depends on it.

- The phase is derived, never stored twice. `phaseOf` in `src/pipeline.ts` reads the run document's history and takes the number of `advanced` entries as the index of the phase in `PHASES`. A step that stays where it is records `rejected` and adds no advance, so a review round that keeps a blocking finding does not move the phase, and no second record of the phase exists for the two to disagree.
- A guard is never overruled by a model. The machine decides every transition from the guard results it is handed, and a guard that measured nothing is handed to it as `failed` rather than green. The verdict phase runs the objective recheck before any seat is consulted and stays at `verdict` when it is red; a review round with no measured gate stays at `review`; the fix attempt a round opens is measured by the same objective guards as the attempt the ticket earned.
- A failed run is produced by a rule, never by a model. The decision document's verdict vocabulary is `verified` and `partial` only, and `failed` is reached through `decideReview` with `REVIEW_BLOCKED` once the fix attempts are spent. A model may close a run `verified` or `partial`, and may never close it `failed`.
- A seat's surface is closed and its write is refused by construction. `SEAT_TOOL_NAMES` is the whole of what a seat is offered, `installSeatSurface` refuses any tool outside it and any registration the adapter did not build, and the write and edit tools are built over an empty write scope, so a seat changes nothing whatever path it names. The worker is the one attempt that writes, and only inside the ticket's allowed paths.
- The record is readable without a model. `show` opens the store read-only, resolves no pair and writes nothing; the approval, the last refusal, the judgement and the receipts are all in the one store, so an auditor with no credential can read a run and recheck what it left.

## The store

One store is one SQLite file, opened through `node:sqlite`, and it holds one run. The open reads the `synchronous` pragma back and refuses a connection that did not take `full`, so the durability is observed rather than assumed.

The runtime keeps its own tables beside the durable package's schema, which lives in the same file and holds the conversations the attempts and seats ran in. The runtime's tables are `atelier_run` (the run document, one row), `atelier_attempt` (one attempt policy per admitted attempt), `atelier_conversation` (the reference of the conversation the run works in), `atelier_answer` (the answer and the evidence it left, per attempt), `atelier_attempt_state` (the interruptions an attempt survived and the code it ended with), `atelier_verdict` (the judgement the run closed on), `atelier_receipt` (the request id, its fingerprint, the revision it produced and the artifact it named), `atelier_seat_check` (the receipt of the check an attempt ran through its seat), and the versioned artifacts `atelier_ticket`, `atelier_review`, `atelier_decision`, `atelier_plan` and `atelier_candidates`.

Every artifact that is a document is read and written through its one parser, so the store never gains a shape this build does not know; the plan and the candidate blocks are kept verbatim, as the seat wrote them. One commit moves the run one revision: the caller hands the revision it decided on, the store refuses a stale one, and a replayed request id is answered with the receipt it already holds instead of applied twice.

## Environment

The seats read their pair from two variables named after the seat: `<SEAT>_PROVIDER` and `<SEAT>_MODEL`, where the seat is `ATELIER_WORKER`, `ATELIER_PLANNER`, `ATELIER_REVIEWER`, `ATELIER_QA`, `ATELIER_DECIDER`, `ATELIER_DECIDER_STRONG` or `ATELIER_REFACTOR`. Both halves are required, no default is chosen, and a pair the catalog does not hold is refused instead of substituted.

`ATELIER_PROVIDERS_FILE` names the JSON file that declares this machine's providers, in the shape the model library already accepts; without it the catalog is the one the library ships. `ATELIER_AUTH_DIR` names the directory of the harness's own credential store. A credential is resolved when a request asks for it and is never captured, cached, logged or written.

No provider or model identifier belongs in the source or in the tests. Every pair arrives from the environment, which is what lets an identical build run on another account without an edit, and why the record of a real run cannot be committed here.

## Checks

    npm install        # once, needs the network
    npm test           # node --test, one file per module
    npm run typecheck  # tsc --noEmit

The package's tests are outside `tests/run_tests.sh` and outside CI, both of which install nothing, so they are run by hand. The six offline checks of the repository apply to this directory as they do to every other, and `scripts/pre_push.sh` runs them in one command:

    scripts/check_portability.sh
    python3 scripts/check_repo.py
    python3 scripts/gen_index.py --check
    python3 scripts/check_changelog.py
    python3 scripts/check_links.py
    python3 scripts/check_mirror.py

A change that lands here carries its changelog entry in the same commit, as the repository's rules require.
