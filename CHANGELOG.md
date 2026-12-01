# Changelog

Notable changes, newest first, one block per date. There are no releases: artifacts are consumed from a commit.

## 2026-12-01

### Added

- `scripts/install.sh`, `scripts/install.ps1`: the installer for Linux and macOS (POSIX sh) and for Windows (PowerShell), one contract: installs agents, skills, the harness prompt and pi seed files into a pi or Claude Code directory, with --dry-run, --copy, --uninstall, --lang and --target, and a manifest that makes uninstall remove only what it installed.
- `tests/test_install.sh`, `tests/fixtures/install/`: the installer scenarios for both implementations over a fixture repository.
- `skills/coding/pablo-pr-review/`: the review of a pull request or commit range as a published skill, with the `SKILL.md` that runs code-reviewer, code-qa and refactor-planner on one diff and the references for its two JSON contracts and its draft comments.
- `skills/coding/pablo-pr-review/scripts/` and `tests/fixtures/pablo-pr-review/`: the script that prepares the diff and the dispatches, parses the three reports strictly, deduplicates, numbers and renders the report, and tracks rounds, with its fixtures.

### Changed

- `tests/run_tests.sh`: runs the installer scenarios, skipping the PowerShell ones when pwsh is missing outside CI and failing when it is missing in CI.
- `docs/installation.md`, `docs/roadmap.md`, `agents/AGENTS.md`, `docs/conventions.md`: document the installer and mark Phase 7 done.
- `agents/coding/code-reviewer/AGENT.md`: the report grammar is fixed for a parser: one of four Location forms per cell, `\|` for a literal pipe, `No findings.` for an empty index, the five counts on both verdict tokens, a one-line `DIFF_UNAVAILABLE: <path or ref>` and English format tokens.
- `agents/coding/code-reviewer/AGENT.md`: thinking drops from max to high and the timeout rises from 30 to 90 minutes.
- `agents/coding/code-qa/AGENT.md`: finding headers, coverage lines and Open Questions take fixed one-line shapes, a `(no integration suite)` line replaces the free sentence, `DIFF_UNAVAILABLE` prints as one line under Findings, and the instructions inside the output template move below it.
- `agents/coding/code-qa/AGENT.md`: thinking drops from max to high and the timeout rises from 30 to 90 minutes.
- `agents/coding/code-qa/AGENT.md`, `agents/coding/code-reviewer/AGENT.md`, `skills/coding/pablo-pr-review/scripts/report_parsers.py`: the code-qa and code-reviewer prompts and the pablo-pr-review parser accept a label or bullet value that starts on the line below its label, and reject a label with no value.
- `agents/coding/refactor-planner/AGENT.md`: thinking drops from max to high and the timeout rises from 30 to 90 minutes, for the dispatches of `skills/coding/pablo-refactor/` as well.
- `tests/run_tests.sh`: gains the pablo-pr-review cases, a two-run determinism case included.
- `agents/coding/code-qa/references/findings-examples.md`, `agents/coding/code-qa/references/bad-findings-examples.md` and `agents/coding/code-qa/references/prescriptions-examples.md`: wrapped example headers, coverage lines and Open Questions are joined into one line each, matching the template's one-line shapes.
- `README.md`: Where to start gains the review of a change, from one diff to one report per round.

### Removed

- `scripts/link_agents.sh`: replaced by the installer.

## 2026-11-30

### Added

- `agents/coding/code-qa/`: the behavior-bug hunter for one diff, with the lenses, the reporting discipline and the read-only integration-coverage assessment absorbed from the qa-adversary skill, plus a prescription half where every BLOCK or HIGH finding closes with the API change, deterministic check or regression test that prevents it.
- `skills/coding/pablo-refactor/`: the four-state refactor cycle as a published skill, with the `SKILL.md` driver that registers each transition and the `README.md` that documents the machine, the input documents each state needs and the transitions the script refuses.
- `skills/coding/pablo-refactor/scripts/refactor_machine.py`, `tests/fixtures/pablo-refactor/`: the state-machine script that seals the scope and the candidate block and closes the plan only when its dispositions cover the selected rows, with its fixtures.
- `atelier/README.md`: a reader-facing guide to the prototype, with a Mermaid diagram of the walk from `init` to the completed lifecycle and the refusals the guards record.
- `atelier/docs/roadmap.md`: the gap between the goal and what runs today, and which of the pending items closes each part of it.
- `agents/coding/chain-decider/`: the decision seat of a supervised chain, with its four closed answer shapes, a verdict, a candidate selection, a cycle count and an escalation.
- `atelier/src/seats.ts`, `atelier/test/seats.test.ts`: the seat adapter, where a seat's instructions are the body of an `AGENT.md` and its model comes from the two variables named after the seat.
- `atelier/src/seats.ts`, `atelier/test/seats.test.ts`: the closed seat surface installed as the `atelier-seat` extension, plus the `grep`, `find` and `ls` tools the machine builds because the durable package publishes none, each bounded to the seat's readable entries and to a file, line and byte cap.
- `atelier/src/seatDriver.ts`, `atelier/test/seatDriver.test.ts`: the seat driver, which opens one conversation per call over the run's store with the pair named after the seat, the closed seat surface and the restart limit on record.
- `atelier/src/goal.ts`, `atelier/test/goal.test.ts`, `atelier/src/bytes.ts`, `atelier/src/codes.ts`: the goal document and its `json projection` block, with the goal size cap and the `GOAL_INVALID` rejection.
- `atelier/src/review.ts`, `atelier/test/review.test.ts`: the review document of one read-only seat, with its closed seat and severity vocabularies and the deterministic rule that turns a `BLOCK` or `HIGH` finding into the seam of a fix attempt.
- `atelier/src/decider.ts`, `atelier/test/decider.test.ts`: the decision document of the chain's decision seat as one union keyed by `decision`, with the single validator for its four shapes and the `DeciderEngine` interface the chat engine and the classifier will both answer.
- `atelier/src/goal.ts`, `atelier/test/goal.test.ts`: `containTicket` measures a derived ticket's paths against the goal's area on a segment boundary and its check against the approved one, and returns its own verdict rather than a rejection code.
- `atelier/src/schema.ts`, `atelier/test/schema.test.ts`, `atelier/src/goal.ts`: `parseDerivedTicket` reads the ticket fields plus the four run conventions with their `path:line` evidence over the closed schema, and the field readers `goal.ts` had copied out of `schema.ts` are exported there and imported back.
- `atelier/src/schema.ts`, `atelier/src/runtime.ts`, `atelier/test/runtime.test.ts`: the run document carries its chain and its round, the run and the store that come before it, the baseline the round measured before its first attempt and the closed `disagreement` between the seat's check and the guard's measurement.
- `atelier/src/runtime.ts`, `atelier/test/runtime.test.ts`: the six tables the seat artifacts live in, one row per version, the five writers `derive`, `recordReview`, `recordDecision`, `recordPlan` and `recordCandidates`, and the read-only projection that reads them beside the run.
- `atelier/src/refactorLane.ts`, `atelier/test/refactorLane.test.ts`: the refactor lane's two dispatch envelopes, the parser of the sealed candidate block with its unresolved rows kept apart, the priority partition that sends every P1 and P2 to the plan mode and every P3 to the decision seat, and the cycle count held inside the band of one and four, clamped only when the decision seat asks for more.
- `atelier/src/seats.ts`, `atelier/src/seatDriver.ts`, `atelier/test/seats.test.ts`, `atelier/test/seatDriver.test.ts`: the seat surface admits exactly one answer tool from its own closed list beside the six it always requires, and `createSeatTools` builds those six.
- `atelier/src/planner.ts`, `atelier/test/planner.test.ts`: the planner seat, whose one answer is the `derive_ticket` tool over the derived ticket's closed document, with the last refusal handed to it on the next attempt.
- `atelier/src/agents.ts`, `atelier/src/runtime.ts`, `atelier/test/agents.test.ts`, `atelier/test/runtime.test.ts`: the `run_check` tool, which runs the ticket's approved check and nothing else, and the writer that records its receipt beside the attempt in `atelier_seat_check`.
- `atelier/src/chain.ts`, `atelier/test/chain.test.ts`: the chain's round layout, where each round's store is a sibling directory of the one before it, and the chain view, which walks `previousStore` back to round 1 and returns every round in order with the view its own store holds, refusing a chain that cannot close.
- `atelier/src/review.ts`, `atelier/test/review.test.ts`: the review seat, whose one answer is the `report_review` tool over the closed review document, with the prompt that carries the ticket and the patch, the pair each of the two seats is named by in `ATELIER_REVIEWER` and `ATELIER_QA`, and `SCHEMA_UNSUPPORTED` for a pass that recorded no document.
- `atelier/src/seats.ts`, `atelier/test/seats.test.ts`: `report_review` joins `derive_ticket` in the closed answer list, so a review seat can be offered the tool it answers through.
- `atelier/src/machine.ts`, `atelier/test/machine.test.ts`: `decideReview`, which decides the review phase over the severity rule's gate, exports `REVIEW_FIX_ATTEMPTS` as the round's own ceiling and opens a fix attempt instead of closing the lifecycle while that budget lasts.
- `atelier/src/pipeline.ts`, `atelier/test/pipeline.test.ts`: `advanceReview`, which measures the diff of the change, consults both review seats in parallel, records the document each seat returned and runs the one fix attempt a blocked round opens over the ticket's own guards.
- `atelier/src/cli.ts`, `atelier/test/cli.test.ts`: `advance --from review` resolves the worker's pair and both review seats' pairs before the step runs, and blocks on the missing one while it has written nothing.
- `atelier/src/review.ts`, `atelier/test/review.test.ts`: a review pass reads the ticket's allowed and context paths, and an answer tool refuses another seat's document with `SCHEMA_UNSUPPORTED` naming both seats.
- `atelier/src/codes.ts`, `atelier/test/codes.test.ts`: the closed domain vocabulary gains `REVIEW_BLOCKED`.
- `atelier/src/decider.ts`, `atelier/test/decider.test.ts`: the decision seat's chat engine, which resolves the pair its own prefix names, runs the published `chain-decider` contract as its instructions, answers one dispatch in one conversation over the closed seat surface with no answer tool, and parses the reply with the one decision validator beside the closed `Engine` vocabulary.
- `atelier/src/runtime.ts`, `atelier/test/runtime.test.ts`: `atelier_decision` stores the engine that produced each decision beside its scope and its document, one row per call with its own engine, and a stored engine outside the closed vocabulary is refused as `STORE_INCONSISTENT`.
- `atelier/src/schema.ts`, `atelier/test/schema.test.ts`: the walk gains the `refactor` phase after `verdict`, so the index of a phase stays the count of advances.
- `atelier/src/codes.ts`, `atelier/test/codes.test.ts`: the closed domain vocabulary gains `ROUND_PENDING`, the phase of a round that is about to open and has not opened.
- `atelier/src/refactorLane.ts`, `atelier/test/refactorLane.test.ts`: the detection seat, whose instructions are the body of the published refactor planner's contract and whose one answer is the candidate block verbatim beside the candidates the parser read in it, run as a read-only seat over the area the goal owns.
- `atelier/src/machine.ts`, `atelier/test/machine.test.ts`: `decideRefactor` decides the refactor phase over the detection's gate, closing the run with the verdict the decision seat returned and keeping it with `ROUND_PENDING` while a round is about to open.
- `atelier/src/pipeline.ts`, `atelier/test/pipeline.test.ts`: `advanceRefactor`, which dispatches the detection over the run's own git runner, records the block the seat answered with, closes the chain when no candidate was found and stays for the round when one was.
- `atelier/src/cli.ts`, `atelier/test/cli.test.ts`: `advance --from refactor` resolves the detection seat's pair and credential before the step runs, runs it on the published contract's body, and blocks on the missing pair while it has written nothing.
- `atelier/src/codes.ts`, `atelier/test/codes.test.ts`: the closed domain vocabulary gains `CHECK_DISAGREEMENT`, the code the run document records when the seat's own run of the check and the guard's measurement part ways.
- `atelier/src/refactorLane.ts`, `atelier/test/refactorLane.test.ts`: the refactor seat gains a plan dispatch, whose question is the lane's `mode: plan` envelope and whose one answer is the text verbatim beside the `## PLAN` or `## BLOCKED` discriminator the caller reads.
- `atelier/src/runtime.ts`, `atelier/test/runtime.test.ts`: `RunCreation.baseline` writes the baseline a round measured before its first attempt into the run document, and a creation that measured none leaves it null.
- `atelier/src/runtime.ts`, `atelier/src/pipeline.ts`, `atelier/test/pipeline.test.ts`: `atelier_receipt` gains the artifact each transition was recorded against, `CommitRequest.artifactSha256` names it, `ReceiptView.artifactSha256` reads it back beside the request id and the revision, and the artifact joins the payload fingerprint so a replay naming another one is a conflict.
- `atelier/src/chain.ts`, `atelier/src/pipeline.ts`, `atelier/src/cli.ts`, `atelier/test/chain.test.ts`, `atelier/test/pipeline.test.ts`, `atelier/test/cli.test.ts`: the chain view carries, per round, the artifact the decision seat judged and the seal the round closed with, plus the reason the record gives for the chain stopping there, and `show` prints that chain view as its whole output.
- `skills/coding/atelier/SKILL.md`, `skills/coding/atelier/README.md`: the skill that wraps the atelier command line, carrying the goal the discovery pass writes, stopping at the human approval gate, walking the five phases by their three exit codes and closing on the chain view.

### Changed

- `atelier/src/pipeline.ts`, `atelier/test/pipeline.test.ts`: `advanceRefactor` closes the round it measured and opens the one that follows as its own run in a sibling store, asking the cycle count once in round 1, planning the P1 and P2 rows, offering the P3 ids to the decision seat, and measuring a fresh baseline before the new run inherits the approval and the derivation of the round that closed.
- `atelier/src/machine.ts`, `atelier/test/machine.test.ts`: `decideRefactor` completes on the verdict the decision seat returned and decides nothing about the round, because whether a sibling round opens is the pipeline's business.
- `atelier/src/machine.ts`, `atelier/test/machine.test.ts`, `atelier/src/pipeline.ts`, `atelier/test/pipeline.test.ts`, `atelier/src/cli.ts`, `atelier/test/cli.test.ts`: the verdict phase advances to `refactor` on a verdict document instead of closing the lifecycle, records no closing judgement, and the run closes at the refactor phase with the decision row the verdict step wrote.
- `agents/README.md`, `agents/coding/README.md`: the diagram of the plan's flow moves to the coding category, redrawn with the ISO 5807 symbols and extended with the two read-only review passes, the fix dispatch and the refactor that follows the change.
- `agents/coding/code-reviewer/AGENT.md`: the [DO NOT] routes behavior-bug review to `code-qa`.
- `skills/coding/pablo-coding-style/SKILL.md`: a comment that explains or justifies the implementation or the design is prohibited, with the stop-and-rethink procedure and the permitted cases.
- `skills/coding/pablo-coding-style/references/principles/KISS.md`, `skills/coding/pablo-coding-style/references/fp/java.md`: the comment rule is the prohibition, not a tolerance for clever code or for a stream that explains itself in prose.
- `agents/coding/code-implementer/AGENT.md`: the declared skill governs everything the contract does not claim, and S4 stops on a justification comment instead of writing it.
- `agents/coding/code-reviewer/AGENT.md`: a workaround or a justification comment is the finding, not the missing comment that would explain it.
- `agents/coding/refactor-planner/`: the agent gains a `mode: detect` and `mode: plan` dispatch, the detection law moves into its `references/` with its TypeScript cues and its worked examples, and its prompt stops borrowing the phase vocabulary.
- `tests/run_tests.sh`: gains one case per guard and per rejected transition of the refactor state machine.
- `mcps/refactor-report/README.md`: the no-MCP shell recipes move in from the retired skill, and the phase section is rewritten around what the server measures and who runs each command.
- `AGENTS.md`, `docs/conventions.md`: an artifact defines its own terms, and no `AGENT.md` or `SKILL.md` resolves one in `docs/`.
- `README.md`, `agents/README.md`, `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/README.md`, `docs/roadmap.md`: the references to the deleted phase document and the vocabulary it defined are rewritten around the artifacts that remain.
- `atelier/test/codes.test.ts`: the pinned rejection vocabulary carries `GOAL_INVALID`.
- `README.md`, `AGENTS.md`, `agents/README.md`: the generated tables carry the new agent.
- `skills/general/pablo-goal-discovery/SKILL.md`: `goal.md` carries exactly one `json projection` block with the area the goal owns and the command that decides the work, asked as frontier decisions in the round that defines success and declared as an assumption when no check can be named yet.
- `atelier/src/schema.ts`, `atelier/src/runtime.ts`, `atelier/src/pipeline.ts`, `atelier/test/runtime.test.ts`, `atelier/test/pipeline.test.ts`: the human approval binds the goal hash it was granted for instead of the ticket hash, and a run creation names the chain and the place the run holds in it.
- `atelier/src/machine.ts`, `atelier/src/codes.ts`, `atelier/test/machine.test.ts`, `atelier/test/codes.test.ts`: the machine decides the `ticket` phase over the approved goal — the approval bound to the goal hash, the derivation present and its containment valid — and the closed vocabulary gains `DERIVATION_PENDING` and `TICKET_OUTSIDE_GOAL`.
- `atelier/src/pipeline.ts`, `atelier/src/schema.ts`, `atelier/src/planner.ts`, `atelier/test/pipeline.test.ts`, `atelier/test/schema.test.ts`, `atelier/test/planner.test.ts`: `approveGoal` approves the goal over the check it declares, `advance --from ticket` derives through the planner seat and consumes `containTicket`'s verdict, the pipeline reads the newest derivation instead of the request, and `parseTicket` is retired with every rule it pinned moved to `parseDerivedTicket`.
- `atelier/src/cli.ts`, `atelier/test/cli.test.ts`: `init --goal` and `approve-goal` replace `--ticket` and `approve-ticket`, and the `ticket` phase resolves the planner's pair and only that one.
- `atelier/src/schema.ts`, `atelier/src/machine.ts`, `atelier/src/pipeline.ts`: `PHASES` carries `review` between `implementation` and `verdict`, so a green implementation attempt lands in the review round and the run never regresses out of it.
- `atelier/src/machine.ts`, `atelier/src/pipeline.ts`: a completion carries the code and the reason a rule closed it with, so a review round out of fix attempts closes the run `failed` with `REVIEW_BLOCKED` in the receipt.
- `atelier/src/pipeline.ts`: attempts are counted from the run's history by the phase the run stood in, so the fix attempt a blocked review round opens is filed under `review` and not under `implementation`.
- `atelier/src/review.ts`, `atelier/test/review.test.ts`: `reviewPrompt` names the seat the review answers for, so the seat that opened the pass is the seat its document must record.
- `atelier/test/judge.test.ts`, `atelier/test/runtime.test.ts`, `atelier/test/pipeline.test.ts`, `atelier/test/cli.test.ts`: the pinned phase, attempt and vocabulary expectations are walked through the review round.
- `atelier/src/machine.ts`, `atelier/test/machine.test.ts`: `TransitionInput.decision` replaces the judge's verdict field, and `decideVerdict` completes on a verdict document, stays at `DECISION_PENDING` while the seat has not answered, refuses an escalation whose appeal escalated too with `ESCALATION_EXHAUSTED`, and refuses a document the phase did not ask for with `DECISION_INVALID`.
- `atelier/src/pipeline.ts`, `atelier/test/pipeline.test.ts`: `advanceVerdict` consults the decision seat over the guarded diff and records one row per call before the transition it produced, appeals an escalation once to the stronger seat, keeps the run at verdict with `DECISION_INVALID` when a document does not parse and hands that refusal to the next dispatch, and blocks naming the seat that is not configured.
- `atelier/src/cli.ts`, `atelier/test/cli.test.ts`: `advance --from verdict` resolves `ATELIER_DECIDER_*` and `ATELIER_DECIDER_STRONG_*` before the step runs, builds both seats with the run's `--restart-limit` and the published contract as their instructions, and blocks naming the pair or the contract it could not read.
- `atelier/src/codes.ts`, `atelier/test/codes.test.ts`: the closed domain vocabulary gains `DECISION_PENDING`, `DECISION_INVALID` and `ESCALATION_EXHAUSTED`.
- `atelier/src/runtime.ts`, `atelier/src/pipeline.ts`, `atelier/test/runtime.test.ts`, `atelier/test/pipeline.test.ts`, `atelier/test/cli.test.ts`: the judgement the store holds is written only by the transition that closes a run, so a refusal writes none and keeps the artifact it was recorded against on its own receipt, while the closing judgement keeps the artifact of the closure.
- `atelier/README.md`: describes the package as it stands, with the five phases and what decides each, the chain and its rounds, the seats and the environment pair each one reads, the closed refusal vocabulary, and what `show` prints.
- `atelier/docs/handoff.md`: replaces the prototype note with the module map, the invariants a change may not break, the store layout, the environment and the checks to run.
- `atelier/docs/roadmap.md`: records what shipped and orders what remains by value.
- `atelier/docs/pendings.md`: keeps the open decisions that still hold, names the classifier engine as unimplemented, and adds the limits of the store placement, the next round's run id and the restart limit the view reports.
- `atelier/README.md`: the `show` section states the chain view, with each round's two artifacts and the three endings read from the record, and the exit-code table names reading a record, a store holding no run and a chain that cannot be walked.
- `atelier/src/bytes.ts`, `atelier/src/harness.ts`, `atelier/src/pipeline.ts`, `atelier/src/cli.ts`: the comments that still named the retired judge seat, or that described a conversation it no longer opens, state what the build does, and the exit-code convention names the read-only command beside the steps that move a run.
- `atelier/src/chain.ts`, `atelier/test/chain.test.ts`, `atelier/test/pipeline.test.ts`: `ChainView` derives how a chain ended from the record alone, `followed` for a round a round followed, `nothing` when the last round's detection found no candidate, `spent` when the chain holds as many rounds as its `cycles` row allows and `refused` when the last round's plan is the `## BLOCKED` form, and refuses a record that holds candidates with budget left and no blocked plan with `STORE_INCONSISTENT`.
- `atelier/src/cli.ts`, `atelier/test/cli.test.ts`: the readings `show` printed as a bare run view are read back from the last round of the chain view it prints now, over the same record and through the same read-only projection.
- `atelier/src/refactorLane.ts`, `atelier/src/chain.ts`, `atelier/test/refactorLane.test.ts`, `atelier/test/chain.test.ts`: `planStatusOf` is exported by the lane and is the one rule for the status of a plan, and `ChainView` derives its `refused` ending through it instead of carrying its own copy of the `## BLOCKED` heading, so a plan that states `## PLAN` before `## BLOCKED` is a round that planned for the seat and for the view alike.

### Fixed

- `atelier/src/refactorLane.ts`, `atelier/test/refactorLane.test.ts`: the area seal `detectionDispatch` carries is the sha256 manifest of the tracked files' bytes, one `<sha256>  <path>` line per file sorted by path, instead of the git blob ids of the index that `git ls-files -s` reports.
- `atelier/src/seats.ts`, `atelier/src/agents.ts`, `atelier/test/seats.test.ts`, `atelier/test/seatDriver.test.ts`: the seat surface built its three file tools without the path policy, so a seat could read, write and edit any entry of the workspace, and it now builds them through the worker's `guardedTool` over an empty write scope, with `installSeatSurface` installing only a surface `createSeatTools` bounded.
- `atelier/src/agents.ts`, `atelier/src/seats.ts`, `atelier/src/judge.ts`, `atelier/test/agents.test.ts`, `atelier/test/seats.test.ts`, `atelier/test/planner.test.ts`: a read entry was matched exactly against the file a tool named, so the planner's seat could open nothing below the area directory its goal owns, and the two accesses are now two branded scopes where reads are the subtree an entry names and writes are that entry exactly, resolved by one segment-boundary rule the searches share.
- `atelier/src/runtime.ts`, `atelier/src/pipeline.ts`, `atelier/test/pipeline.test.ts`: `CommitRequest` carries the disagreement a commit writes into the run document, and the implementation step compares the outcome the seat's check reported with the outcome the guard measured and records the difference under `CHECK_DISAGREEMENT` without blocking the round.

### Removed

- `atelier/src/codes.ts`, `atelier/test/codes.test.ts`: `ROUND_PENDING` leaves the closed vocabulary, because a run whose round opens closes with its verdict instead of standing at the phase.
- `atelier/src/machine.ts`, `atelier/test/machine.test.ts`: `DetectionGate` and `TransitionInput.detection` are retired with the branch they decided, and the doc comment that said the round belongs to the chain step goes with them.
- `skills/coding/refactor-identification/`: absorbed into the `detect` mode of `refactor-planner`, with its law, its cues and its examples now in the agent's references.
- `docs/refactor-phase.md`: deleted with its gate, its rounds and its receipt, as each artifact now carries its own terms.
- `atelier/src/judge.ts`, `atelier/src/judgeDriver.ts`, `atelier/test/judge.test.ts`, `atelier/test/judgeDriver.test.ts`: the judge and its driver, retired whole with the seat that now decides the verdict; the red objective recheck it owned is refused before any seat is consulted.
- `atelier/src/schema.ts`, `atelier/test/schema.test.ts`: `JudgeOutput` and `parseJudgeOutput` are retired with the judge's document, and `JUDGE_OUTPUT_MAX_BYTES` stays in `atelier/src/bytes.ts` as the review document's cap.
- `atelier/src/codes.ts`, `atelier/test/codes.test.ts`: `JUDGE_PENDING` and `JUDGE_OUTPUT_INVALID` leave the closed vocabulary.
- `atelier/src/runtime.ts`, `atelier/test/runtime.test.ts`: the `refused` member of `Judgement` leaves with the `atelier_verdict.code` column and the table check that used it, because a refusal has no judgement left to write and its code stays on the run document's refusal.
- `atelier/docs/pendings.md`: the gap about `judgeRequest`, the stale count of the package's tests, the note about the local exclude entry and the five assumptions the planner took, each superseded by what the package now holds.

## 2026-11-29

### Added

- `agents/general/worker/AGENT.md`: the general executor for every task no other agent covers, with its code, planning, analysis, recon and build boundaries in the description.
- `agents/general/builder/AGENT.md`: runs one build, compile, test or tooling command and reports its exit code, with thinking off.
- `agents/coding/code-reviewer/`: the reviewer of one code diff, with the checklist, severity tiers, gates, review communication and per-language examples absorbed from the code-review-checklist skill.
- `atelier/`: a prototype of a supervised software workflow, a deterministic state machine over one vertical slice of code work with objective guards, one human approval and the run record kept outside the model context.

### Changed

- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-planner/AGENT.md`, `agents/coding/refactor-planner/AGENT.md`, `agents/general/analyst/AGENT.md`, `agents/general/planner/AGENT.md`: `inheritSkills: true` is declared instead of left to the harness default.
- `scripts/check_changelog.py`, `tests/fixtures/changelog/invalid/entry-before-section/CHANGELOG.md`: a date block may no longer open with an entry before its first section heading, and a fixture covers the rule.

### Fixed

- `agents/coding/refactor-planner/AGENT.md`, `agents/coding/refactor-planner/README.md`, `skills/coding/pablo-refactor/SKILL.md`: the dispatch names the directory the agent's own reference files live in, because a path relative to the prompt resolves against the target repository and detection could not read its law.
- `agents/general/builder/AGENT.md`: the no-write claim describes the tools instead of an unenforceable guarantee, the description names its whole tool set, and the build report is one unbroken template.
- `agents/general/worker/AGENT.md`: the deferred-server note matches how codemode reaches those tools, the lens failure emits `LENS_MISSING`, and the build, document and agent-name boundaries follow the catalog conventions.
- `agents/general/builder/AGENT.md`: the build report admits the success exit code the tool does not expose and ties `Result` to the command's outcome.

- `agents/coding/code-planner/AGENT.md`, `agents/coding/refactor-planner/AGENT.md`, `agents/coding/code-implementer/AGENT.md`, `agents/coding/refactor-planner/README.md`, `agents/coding/code-implementer/references/tests.md`: a plan step carries `tests:` with the `T<n>` ids of the test lines it owns, and the test plan numbers each line.
- `agents/coding/code-planner/AGENT.md`: one step carries the test lines it is sliced from, not one, and every step of that plan is dispatched `mode: tdd`.

## 2026-11-28

### Added

- `mcps/refactor-report/src/grammars.ts`, `mcps/refactor-report/src/jvm-units.ts`: Java and Scala 2 files report units, complexity, functions and lines of code.
- `mcps/refactor-report/package.json`: three exact-pinned dependencies (web-tree-sitter, tree-sitter-java, tree-sitter-scala) load the Java and Scala grammars as WASM.
- `mcps/refactor-report/.npmrc`: the package blocks the install scripts of its dependencies.
- `mcps/refactor-report/src/index.ts`, `mcps/refactor-report/src/cli.ts`: the grammars load once at startup and a failure exits non-zero before serving.
- `mcps/refactor-report/test/wasm-integrity.test.ts`: the sha256 of both grammar files is pinned.
- `mcps/refactor-report/src/jvm-imports.ts`: importers of a Java or Scala file come from an approximate index of packages and top-level types.
- `mcps/refactor-report/src/contracts.ts`: each measured file carries `language` and `parse_error`.
- `mcps/refactor-report/README.md`: the languages, unit rules, importer limits and runtime dependencies of the Java and Scala scope.
- `skills/coding/refactor-identification/SKILL.md`, `docs/refactor-phase.md`: a no-MCP measurement mode with shell recipes for `sha256`, `loc` and a grep function count, each `measures[]` entry naming its `source`.
- `docs/refactor-phase.md`: `measures[]` entries carry the `state` that produced them, `tests_added[]` entries carry the test's `name`, and the receipt carries `overlap_check`.
- `skills/coding/refactor-identification/SKILL.md`: `contract-in-selector` joins the `Priority basis` vocabulary as a second P2 basis.
- `skills/coding/refactor-identification/README.md`: a reader-facing guide to the skill, with a Mermaid diagram of its process, its gate and its two entry modes.
- `agents/coding/code-implementer/README.md`, `agents/coding/refactor-planner/README.md`: reader-facing guides to dispatching each agent, what it produces and what it refuses.
- `docs/installation.md`: a section for MCP servers, from the build in the clone to the entry the harness launches and the two verbs it should list.
- `README.md`: a short section that routes a reader to the refactor phase, its skill, its two agents and its server, and to the indexes of the catalog.
- `docs/refactor-phase.md`, `agents/coding/refactor-planner/AGENT.md`, `agents/coding/code-implementer/AGENT.md`: `checks.acceptance[]` gives the receipt one entry per acceptance criterion of the approved plan, naming the step or gate condition that exercises it or `none` with what was observed and the source, the planner numbers its criteria and the executor names the evidence that touched each, a gate row demands the complete partition, and every artifact is stamped at emission and read for monotonicity at `P7`.

### Changed

- `mcps/refactor-report/src/contracts.ts`: the measure answer drops the top-level `language` and `metricset` is v2.
- `mcps/refactor-report/src/workspace.ts`: the enumeration skips `target`, `.bsp`, `.metals` and `.bloop` directories.
- `mcps/refactor-report/src/measure.ts`: a sha256 of a non-UTF-8 file now equals the bytes on disk.
- `mcps/refactor-report/src/measure.ts`: each import graph is built only when its language is measured with importers.
- `mcps/refactor-report/test/readonly-source.test.ts`: the read-only guard allows seven runtime dependencies and asserts the exact grammar versions.
- `mcps/refactor-report/src/preview.ts`: `preview` refuses non-TypeScript paths with LANGUAGE_UNSUPPORTED after the root check.
- `mcps/refactor-report/src/contracts.ts`, `mcps/refactor-report/README.md`: the `metricset` version rule is written next to the constant it versions and published in the answer it governs.
- `mcps/refactor-report/README.md`, `mcps/refactor-report/src/contracts.ts`: `importers` counts every module of the measured tree that imports the path, test files included, so the number reads as the radius a change reaches.
- `mcps/refactor-report/README.md`: the server's place in the refactor phase, naming what it measures at `P1` and what the gate remeasures at `P6`.
- `docs/refactor-phase.md`, `agents/coding/refactor-planner/AGENT.md`: `followups[].reason` gains `deferred-by-plan`, for a candidate detection rated `P1` or `P2` that the plan cannot place inside the frozen selector.
- `agents/coding/refactor-planner/README.md`: the guide names the third deferral reason and stops implying the writing set exists at plan time.
- `agents/coding/code-implementer/README.md`: the guide draws the eight states a run walks and the three questions that decide the path.
- `mcps/refactor-report/src/server.ts`, `mcps/refactor-report/src/contracts.ts`: both verbs advertise an `outputSchema` and answer a successful call with `structuredContent`, the same document their text block spells.
- `mcps/refactor-report/README.md`: the wire contract states that an answer travels twice and that a refusal carries no structured copy.
- `docs/refactor-phase.md`: `overlap_check` carries `pass` and `fail` for a check that judged an artifact, mapped to the check's exit 0 and exit 1.
- `docs/refactor-phase.md`: detection is declared not to be a census between runs over one seal, so no run promises a stable candidate count.

### Fixed

- `skills/coding/refactor-identification/SKILL.md`: the A2 ambient-dependency exclusion is stated on the effect a caller does not read back, so it no longer excludes what the row's cue admits.
- `skills/coding/refactor-identification/SKILL.md`: a public contract change contained in the selector classifies as P2, where it previously fell outside both P1 and P2.
- `docs/refactor-phase.md`: the selector is recorded in one canonical string form, and the planner echoes that form instead of an undefined `verbatim`.
- `docs/refactor-phase.md`, `agents/coding/refactor-planner/AGENT.md`: the planner reads cited numbers from the `P1` entries and the gate compares the `P6` entries, so path and metric alone no longer name an entry.
- `docs/refactor-phase.md`: a missing overlap-check verdict is `P7`'s to record, wired to a state, a receipt field and the session's decision log.
- `docs/refactor-phase.md`: `overlap_check` carries only the two readings a phase run can produce, `not-applicable` and `not-run: <why>`, because the check judges a published artifact.
- `skills/coding/refactor-identification/SKILL.md`: a contract is public by its consumers, so a shape an existing test reads puts the candidate at P2 with `contract-in-selector`.
- `skills/coding/refactor-identification/SKILL.md`: the anchor manifest is sorted by path, so one scope always seals to one digest.
- `skills/coding/refactor-identification/SKILL.md`: a threshold that counts a shape is measured by enumerating its units, and a grep hit count does not measure it.
- `docs/refactor-phase.md`: the server measures the language in scope, so its area report cross-checks the frozen manifest instead of replacing it.
- `docs/refactor-phase.md`: `affected_suite` records the runner's own granularity instead of a split per touched file.
- `agents/coding/code-implementer/AGENT.md`: an edit to an existing test that the new shape forces travels with the production change in S4 and adds no `tests_added[]` entry.
- `docs/refactor-phase.md`: the anchor manifest is sorted by path where it is sealed and remeasured, so one scope seals to one digest at both ends.
- `docs/refactor-phase.md`: detection names each measure so that one path holds no two entries under the same name with different numbers.
- `docs/refactor-phase.md`: the overlap check is described as judging the artifact a run adds, which is the entry its `not-run` reading names.
- `docs/refactor-phase.md`: the area cascade names the contract change that reaches P2 as a public one.
- `docs/refactor-phase.md`: `checks.full_suite.status` spells its value `not-applicable`, the same spelling `overlap_check` uses.
- `skills/coding/refactor-identification/SKILL.md`: a fix that both spans files and changes a contract takes `multi-file-in-selector`, the condition the P2 row names first.
- `docs/refactor-phase.md`: a `P6` entry names its own measurement, `sha256` with the digest as its value and the command that printed it, and exists in `area` mode only.
- `docs/refactor-phase.md`, `agents/coding/refactor-planner/AGENT.md`: the gate compares a manifest in `area` and the applied change against the writing set in `diff`, so `frozen_digest` is never compared with `(path, sha256)` pairs.
- `agents/README.md`: the diagram's gate step names what each mode proves.
- `mcps/README.md`: a clone supplies the source of a server, which is built before it runs, instead of being enough to start it.
- `README.md`: the install paragraph names the MCP servers, which have their own section in the installation page.

## 2026-11-27

### Added

- `mcps/refactor-report/`: the measurement server, which measures a frozen scope and previews a refactor without writing.

- `docs/installation.md`: how to install skills and agents, with the pre-push hook and the overlap check.
- `tests/fixtures/summary-bad/`: fixture for the summary length check.
- `skills/*/*/SKILL.md`, `agents/*/*/AGENT.md`: a `summary:` line, the one a human reads in the index tables.
- `skills/coding/refactor-identification/SKILL.md`: the refactor lens, rewritten for this repository with two exclusive entry modes and TypeScript only.
- `agents/coding/refactor-planner/AGENT.md`: the refactor planner, a sibling of the code planner, which turns sealed candidates into a disposed plan with two classes of step.
- `docs/refactor-phase.md`: the refactor phase as a state machine, with its receipt and its closure conditions.

### Changed

- `README.md`: what the toolkit is and who it is for, without install commands or the check list.
- `agents/README.md`, `skills/README.md`, `mcps/README.md`, `harness/README.md`, `agents/*/README.md`, `skills/*/README.md`: written for a human reader, with the how-to details moved to `docs/installation.md`.
- `scripts/gen_index.py`: the index tables show each artifact's `summary:`, falling back to the first sentence of `description`.
- `scripts/check_repo.py`, `tests/run_tests.sh`: fail on a `summary` longer than an index row.
- `AGENTS.md`, `docs/conventions.md`: `summary` documented as the human-facing line beside the routing description.
- `skills/coding/refactor-identification/SKILL.md`, `skills/coding/refactor-identification/references/typescript.md`, `skills/coding/refactor-identification/references/examples.md`: cells neutral to the entry mode, a grouping imposed from outside excluded from the clump row, and an area-mode example.
- `agents/coding/code-implementer/AGENT.md`: a declared `mode` of `tdd` or `refactor`, with the refactor reading of S2, S3 and STOP-3.
- `agents/README.md`: the plan diagram shows the refactor lane, the two decisions of the caller and the phase gate.
- `skills/coding/refactor-identification/SKILL.md`, `agents/coding/refactor-planner/AGENT.md`: the function selector names a symbol, not a line range, matching what the measurement server can resolve.
- `docs/roadmap.md`: the refactor phase named as the first supervised procedure of phase 8.
- `agents/coding/refactor-planner/AGENT.md`: a step declares every path it touches, the test file included, because the gate reads the declared paths and nothing else.
- `docs/refactor-phase.md`: the diff closure admits the paths the steps declared, so a step that adds a test can close.
- `skills/coding/refactor-identification/SKILL.md`: the area class comes from where the fix is produced, not from the files the run already opened, and every finding records its basis.
- `skills/coding/refactor-identification/references/examples.md`: the area example argues its classes from the production locality of each fix.
- `docs/refactor-phase.md`: `conventions` is produced at `P0`, consumed sealed at `P3`, recorded in the receipt and read at the gate for the full suite it names.
- `agents/coding/refactor-planner/AGENT.md`: the four facts `conventions` carries, and one rule for a `conventions` that is missing a fact.
- `agents/coding/code-implementer/AGENT.md`: the test framework and the test class come from the plan, and the full suite is never inferred.
- `docs/refactor-phase.md`: `preview_match` replaces the identity condition of closing, and the preview digest becomes optional evidence.
- `docs/refactor-phase.md`: `P2` records a partition, and a follow-up keeps the priority detection gave it with its reason.
- `docs/refactor-phase.md`: the anchor, the one-hop radius and the writing set are separate, and closing compares against the writing set.
- `docs/refactor-phase.md`: a step's dispatch carries the literal `seam confirmed` line, and `checks` keeps the step suites and the full suite apart.
- `agents/coding/refactor-planner/AGENT.md`: a disposition names the detected priority, a gate row is never re-adjudicated and a candidate is never discarded here.
- `agents/coding/refactor-planner/AGENT.md`: the writing set governs a write, the whitelist drops its counting forms and `Surgical Changes` returns to the order.
- `agents/coding/code-implementer/AGENT.md`: the refactor mode reads each state through the row of its class, a null refactor is read from the structural evidence, and the TDD rules are scoped to `tdd`.
- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/references/tests.md`: the structure-reading anti-pattern is scoped to `tdd`, and a step of either planner names its result by mode.
- `agents/coding/refactor-planner/AGENT.md`: a step declares its `structure_check` and covers its candidate as `RF-n`.
- `docs/refactor-phase.md`: the receipt records the structural observable of a refactor step, and the execution state names it.
- `docs/refactor-phase.md`: the measurement receipt is the `measures[]` block `P1` produces, the receipt records the unresolved findings and one frozen digest with two readings, and the preview digests are named against the server's field.
- `agents/coding/refactor-planner/AGENT.md`: a cited number names its `measures[]` entry, and an unresolved finding is blocked instead of disposed.

### Fixed

- `skills/coding/pablo-coding-style/SKILL.md`: quote the summary so the YAML frontmatter parses.
- `mcps/refactor-report/src/scope.ts`: a changed file outside the measured languages is named in `skipped` instead of aborting the whole run in diff mode.
- `scripts/check_links.py`: skip installed dependencies, whose own READMEs link files they do not ship, so the check survives an installed tree.
- `agents/coding/code-planner/AGENT.md`, `agents/general/planner/AGENT.md`: quote the `summary:` value so the frontmatter parses without lenient recovery.
- `mcps/refactor-report/src/server.ts`: refuse an argument the schema rejects with the typed `PARAM_INVALID` body, which the transport's own prose was hiding.
- `mcps/refactor-report/src/contracts.ts`: leave the scope mode optional, so a request carrying none reaches the resolver and answers `SCOPE_MISSING`.
- `mcps/refactor-report/src/contracts.ts`: write an evidence command against the root it is measured from instead of the package's own `dist/`.
- `mcps/refactor-report/src/git.ts`: list the diff relative to the workspace, so a workspace below the repository root can be measured.
- `mcps/refactor-report/src/measure.ts`, `mcps/refactor-report/src/preview.ts`: emit every evidence command of both verbs against the measured root.
- `mcps/refactor-report/src/measure.ts`: refuse a selector path or a diff path that climbs out of the root with `PATH_OUTSIDE_ROOT`.
- `mcps/refactor-report/test-protocol/stdio.ts`, `mcps/refactor-report/test-cli/roundtrip.ts`: cover the typed refusals, the diff below the repository root and the evidence round trip of both verbs.
- `mcps/README.md`: drop the line that said nothing is published, now that a server is.
- `docs/refactor-phase.md`, `skills/coding/refactor-identification/SKILL.md`: a receipt entry names the metric it measures, a run with no preview says so, the gate reads a declared path that is not tracked yet, and the skill fixes the repository selector form and the anchor of its manifest.

## 2026-11-26

### Added

- `agents/general/planner/AGENT.md`: the read-only general planner, with non-code lenses and explicit routing of code objectives.
- `agents/coding/code-planner/`: the code planner, its ingested planning method, design-signal reference and test-planning reference.
- `agents/coding/README.md`: the coding-agent category description.
- `agents/coding/code-implementer/`: the implementer of one planned step, with the seam contract, the S0-S7 TDD state machine and the test and mocking references absorbed from the retired test-first skill.

### Changed

- `docs/conventions.md`: self-containment applies to skills only, so an agent may name a skill it declares in `skills:`.
- `agents/general/analyst/AGENT.md`, `agents/general/planner/AGENT.md`, `agents/coding/code-planner/AGENT.md`: an unreadable or missing lens now reports the single line `LENS_MISSING`, the same line scout and web-scout already emit.
- `docs/roadmap.md`: planner leaves the migration candidate list.
- `agents/coding/code-planner/AGENT.md`: the test loop is bound to each step's `verify:` instead of reading red, green and the affected suite as separate steps.
- `agents/coding/code-planner/AGENT.md`, `agents/coding/code-implementer/AGENT.md`: the step format carries the test seam, which the planner emitted and its contract did not declare.
- `agents/coding/code-planner/`: renamed from `coding-planner`, so the name states what it plans.
- `agents/README.md`: a diagram of the planner-to-implementer handoff.
- `AGENTS.md`, `README.md`, `agents/README.md`: generated indexes include both planners and the code implementer.

## 2026-11-25

### Added

- `AGENTS.md`, `README.md`, `LICENSE`: repository scaffold.
- `docs/conventions.md`: naming, categories, frontmatter, portability.
- `docs/roadmap.md`: phases, installer, atelier workflow.
- `scripts/check_repo.py`, `scripts/check_portability.sh`, `scripts/gen_index.py`: the three checks.
- `scripts/check_repo.py`: reference checking, so a mention of a skill the repository does not publish fails the check.
- `.github/workflows/ci.yml`: the checks run on push and on pull request.
- `scripts/link_agents.sh`: links agents into a harness directory.
- `tests/`: fixtures and a runner proving each check can fail.
- `skills/pi-tooling/find-pi-session/`: finds the current pi session. Reads only, unless `--create` is passed.
- `skills/general/pablo-goal-discovery/`: turns a vague ask into a confirmed goal. Uses `find-pi-session`.
- `harness/PROMPT.md` and `harness/PROMPT.es.md`: the system prompt, English and Spanish.
- `harness/README.md`: install mapping, the no-layering rule, what the prompt assumes.
- `harness/settings.example.json` and `harness/mcp.example.json`: placeholders, no account values.
- `agents/research/scout/AGENT.md`: first agent.
- `skills/coding/pablo-coding-style/`: the coding style skill, migrated as a self-contained artifact that names no other skill.
- `skills/coding/README.md`: category readme for skills and agents about writing and reviewing code.
- `scripts/check_changelog.py`: fails when `CHANGELOG.md` breaks a changelog rule.
- `scripts/check_links.py`: fails when a relative link or image in a Markdown file points at nothing.
- `scripts/check_mirror.py`: fails when the two prompts disagree section by section.
- `scripts/check_overlap.py`: judges a new artifact against the existing catalog with a decision model configured by environment variables.
- `tests/fixtures/changelog/`: fixtures that make the changelog check fail, one per rule.
- `tests/fixtures/links/`: fixtures with a resolvable and a dangling relative link.
- `tests/fixtures/mirror/`: a pair of prompts that mirror each other and a pair that does not.
- `tests/fixtures/overlap/`: saved judge responses covering each verdict and each error path.
- `.github/workflows/ci.yml`: the changelog, link and mirror checks run on every push.
- `.github/workflows/ci.yml`: the overlap check runs as its own job, over the artifacts a change adds.
- `tests/fixtures/overlap/added.json`: saved response for the artifact a commit adds.
- `tests/fixtures/overlap/with-cost.json`: saved response with the usage, cost and energy blocks.
- `scripts/pre_push.sh`: the six offline checks in one command, for a local pre-push hook.
- `agents/research/web-scout/AGENT.md`: the web recon agent, with its two-query budget, failure JSON and lens mode.
- `agents/general/analyst/AGENT.md`: the analysis agent, with its evidence labels, severity scale and lens mode.
- `agents/general/README.md`: category readme for agents usable in any task.
- `skills/writing/pablo-humanize-text/`: the humanize-text skill, migrated with its English and Spanish references.
- `skills/writing/README.md`: category readme for text production and revision.
- `docs/conventions.md`: decision-log entries for the second rename and for Spanish references read as functional content.

### Changed

- `docs/conventions.md`: decision-log entries for the rename during migration and for self-contained artifacts.
- `harness/`: example configuration moved there.
- `harness/PROMPT.md`, `harness/PROMPT.es.md`: rewritten in the agents' voice, with labelled rules and `[ALWAYS]`/`[NEVER]` on the absolute ones.
- `README.md`, `AGENTS.md`: the toolkit now calls itself an opinionated collection.
- `AGENTS.md`: rules for the changelog.
- `scripts/check_repo.py`: the `SKILL.md` link rule moves to `check_links.py`.
- `scripts/gen_index.py`: generates the index inside `mcps/README.md` and `mcps/AGENTS.md`.
- `tests/run_tests.sh`: cases for the four new checks, and no inline comparison of the two prompts.
- `AGENTS.md`: the checks list names the new checks and the overlap step.
- `README.md`: the checks list names the new checks.
- `docs/conventions.md`: the checks table names the new checks, and the decision log records the overlap check.
- `.github/workflows/ci.yml`: the overlap job can be dispatched by hand, and a manual run audits the whole catalog.
- `scripts/check_overlap.py`: prints the usage, cost and energy blocks the endpoint returns, whole.
- `scripts/check_overlap.py`: `--all` judges every artifact against every other one, the audit of the state as it is.
- `tests/fixtures/valid/agents/general/demo-agent/AGENT.md`: the description names the skill it declares.
- `CHANGELOG.md`: seven entries now start with their paths, as the rule asks.
- `scripts/check_overlap.py`: each question names the artifact it asks about, because a decision model may ignore the question id.
- `scripts/check_overlap.py`: `--added-since REF` judges the artifacts a commit added.
- `tests/run_tests.sh`: cases for the artifact selection, including a throwaway git tree.
- `README.md`, `AGENTS.md`, `docs/conventions.md`: the overlap check runs in CI, and the pre-push hook is documented.
- `skills/general/pablo-goal-discovery/SKILL.md`: hyphens used as a pause become colons, semicolons and parentheses, in the prose and in the two format templates.
- `agents/research/README.md`: analysis leaves the category description, since the agent that does it lives in `general`.
- `docs/conventions.md`: an agent may name another agent once, in parentheses, as a routing hint.
- `skills/writing/pablo-humanize-text/SKILL.md`, `skills/writing/pablo-humanize-text/references/es.md`: the em-dash ban rests on the author's voice, and sentence variation becomes a craft habit rather than a detector signal.
- `skills/writing/pablo-humanize-text/SKILL.md`, `skills/writing/pablo-humanize-text/references/es.md`: the rewrite fixes constructions before words, a sound draft may ship unchanged, and the self-check catches a flattened passage.
- `skills/writing/pablo-humanize-text/SKILL.md`, `skills/writing/pablo-humanize-text/references/es.md`: the title matches the artifact name.
- `skills/writing/pablo-humanize-text/references/banned-list-en.md`, `skills/writing/pablo-humanize-text/references/banned-list-es.md`: the header states the review date and drops the detector claim.
- `skills/writing/pablo-humanize-text/references/banned-list-en.md`: future-narrative closers and narrated candor join the closers table.
- `skills/writing/pablo-humanize-text/SKILL.md`, `skills/writing/pablo-humanize-text/SKILL.es.md`: the Spanish mirror moves beside the skill, and the working-language line points at it.
- `AGENTS.md`, `skills/AGENTS.md`, `docs/conventions.md`: a skill may ship a Spanish mirror, and the rules state that the pair changes in the same edit.
- `skills/writing/pablo-humanize-text/references/banned-list-en.md`: the function-word note keeps its warning and drops a pointer to an appendix no reader can open.

### Fixed

- `skills/coding/pablo-coding-style/`: the link text of 28 references matches its relative target.
- `skills/coding/pablo-coding-style/SKILL.md`: the DRY pipeline step names the rule `DRY.md` defines.
- `scripts/link_agents.sh`, `README.md`: the linking helper and the install instructions use `PI_CODING_AGENT_DIR`, the variable the harness reads.
- `scripts/gen_index.py`: the generator no longer takes a prose mention of the markers for the generated region.
- `README.md`, `docs/conventions.md`: the checks no longer describe a category rule that does not exist.
