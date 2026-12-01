# Atelier roadmap

Pending work on the package, in order of value. The current state is in [handoff.md](handoff.md), in this same directory; the decisions still open are in [pendings.md](pendings.md).

## The gap to the goal

The goal is one approved goal carried to an implemented, reviewed and refactored change, automated and autonomous in the work, deterministic and persistent in the state, auditable and verifiable in the record. The walk that reaches it exists; what it still lacks is a way into the harness, a graph on demand, a wider oracle, the engine the decision seat has not been staffed with, and the two pieces of enforcement that harden what already exists. The order below is by value: first the skill, because a cycle nobody can invoke from the harness is a cycle nobody runs; then the graph, because it is the cheapest way to explain the machine; then the two steps that widen what the verdict measures, in the order a green suite makes each of them worth; then the cheaper engine, which buys cost rather than capability; and last the two pieces of enforcement.

## What shipped

- The goal and its `json projection`: the area the goal owns and the check that proves it, with the approval bound to the hash of the goal bytes and the derived ticket measured against both.
- The ticket derived by the planner seat, which answers through `derive_ticket`; the run keeps the validated document, and a refusal earned by one derivation is what the next one is handed.
- The two review seats and the severity rule: the reviewer and the qa seat over the same diff, read-only, and a `BLOCK` or `HIGH` finding opening one fix attempt before the round can close.
- The decision seat with its appeal: `verified` or `partial`, or an escalation the appeal seat answers once, with the engine that produced each decision on record.
- The refactor lane and the chained round: detection over the sealed area, the plan seat for the rows a rule ranks, the decision seat for the rows only judgement can weigh, the cycle count decided once per chain, and the next round opened before the round that found the candidate closes.

## 1. A skill that wraps the cycle

The package is a CLI: it appears in the harness only when someone invokes it by hand. A skill would carry the five commands, the goal document and its projection, and the environment the boundary and the seats are read from, build the goal, and stop before `approve-goal`, so that the human gate stays explicit. The exit codes are the contract the skill reads: `0` advanced or verified, `1` refused or closed without a passing verdict, `2` blocked. Such a skill would live in `skills/`, and the repository's rules for a self-contained artifact would apply to it.

## 2. `show --graph`: the graph on demand, with the current step highlighted

Today `show` prints the run view as JSON. The missing piece is the state machine drawn, with the phase the run sits in and the transitions it already took marked apart from the ones that only exist in the document. Mermaid as text is a string derived from state and history, so the CLI needs no dependency for it; rendering to an image is the caller's step. It is the cheapest item here, and the one that most helps explain the system.

## 3. The union of the ticket's check with the repository's whole suite and static analysis

One run has one oracle: the goal's check. The states still missing are the repository's whole suite and static analysis with a rejection code of its own. The order matters because the second only reads as evidence once the first is green: a suite that fails for a reason the ticket never named is not a verdict on the ticket.

## 4. Mutation coverage

Mutation coverage is the step past a green suite: it asks whether the tests would notice a change, which a suite that passes every time cannot answer about itself. It is worth more than a second check and costs more than one, which is why it comes after the suite and not beside it.

## 5. The classifier engine of the decision seat

The decision seat has one engine. `chat` opens one conversation per dispatch over the closed seat surface, with no readable entry and the evidence carried in the prompt, and the reply is parsed as a decision document. `classifier` is a value of the closed engine vocabulary with nothing behind it. A classifier engine would be one call with no tools and no conversation to continue when a call is cut off: cheaper per dispatch, and with less to justify its answer. The reasonable place is after the objective guards and before the chat seat is consulted, so a case that closes early does not pay for the conversation. Whether the verdict then splits in two seats or stays in one is the open decision.

## 6. The CI job for the package

`tests/run_tests.sh` and the workflow run the six offline checks and install nothing, so the package's own tests need `npm ci` and a job with a Node toolchain, and neither exists. The published MCP server is in the same position, so the missing piece is one job shape for both, not a special case for this directory.

## 7. The lock between concurrent processes

The record admits one attempt by compare-and-set inside one commit, which does not cover two shells started by hand against the same store. A lock over the store would make one walk exclusive and turn the second process into a refusal instead of a second attempt.
