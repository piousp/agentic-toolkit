# Atelier roadmap

Pending work on the prototype, in order of value. The current state is in `handoff.md`, in this same directory.

## The gap to the goal

The goal is an initial prompt and a goal carried to an implemented, reviewed change: automated and autonomous in the work, deterministic and persistent in the state, auditable and verifiable in the record. What runs today starts where a person left off: a ticket written and approved by hand, a general agent for a worker, and one oracle per run. Item 1 makes the walk legible; the rest close the distance in the order that decides it — the skill that carries the cycle into the harness, the planner that emits the ticket instead of a person pasting JSON, the quality steps that widen the verdict beyond one check, and the seats a decision model can take.

## 1. `show --graph`: the graph on demand, with the current step highlighted

Today `show` prints the run view as JSON. The missing piece is the state machine drawn, with the phase the run sits in and the transitions it already took marked apart from the ones that only exist in the document. Mermaid as text is a string derived from state and history, so the CLI needs no dependency for it; rendering to an image is the caller's step. Cheapest entry, and the one that most helps explain the system.

## 2. A skill that wraps the cycle

The prototype is a CLI: it appears in the harness only when someone invokes it by hand. A skill would carry the six commands, the ticket format and the two environment variables, build the ticket, and stop before the approval, so that the human gate stays explicit. The exit codes are the contract the skill reads: `0` advanced or verified, `1` refused or closed without a passive verdict, `2` blocked. Such a skill would live in `skills/`, and the repository's rules for a self-contained artifact would apply to it.

## 3. The planner and the implementer as pieces of the machine

Today a person pastes the decomposition as JSON, and the worker is a general agent with three tools. The planner should emit the ticket in the shape the machine consumes — `schemaVersion`, `allowedPaths`, `contextPaths`, `check` — so that the human approves a validated document instead of prose. The implementation phase should run an agent of the implementer family as its worker, and the difference to preserve is where the procedure lives: in that family the steps are in the prompt and the model walks them, while here the steps are outside the model, which cannot skip one or declare it met. The worker's surface stays closed: no shell, and the check runs through the guard.

## 4. The quality and testing steps that are missing

One run has one oracle: the ticket's check. In order of value, the states still missing are the repository's whole suite, static analysis with its own rejection code, a review of the tests in two independent axes — one against the repository's conventions, one against the ticket the change came from — and mutation coverage, which found surviving mutants under a green suite in this prototype's own audit. Beyond them, each stream is capped at 1 MiB and the diff at 256 KiB: what a legitimate step does when it exceeds the cap is undecided.

## 5. Seats managed by a decision model

A model may judge where no objective guard exists, and may never approve against a failed guard. The seat that exists today is conversational: it receives the evidence, reads files and answers through a tool call, which needs a model with tool-calling and enough context for the diff. A decision model is a narrower case: one call, no tools, evidence in the prompt and a closed vocabulary out. It is far cheaper and far poorer, since it reads no file and justifies no finding. The reasonable order is the cheap classification after the objective guards and before the conversational judge, so a case that closes early does not pay for the judge. Whether the verdict splits in two seats or stays in one is the open decision.
