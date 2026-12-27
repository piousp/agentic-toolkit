# Changelog

Notable changes, newest first, one block per date. There are no releases: artifacts are consumed from a commit.

## 2026-12-27

### Added

- `tests/atelier/test_contract.py`: T3 pins that every code-shaped token the skill documents is a domain rejection or a protocol error of `atelier_kernel` or a live name of the decision environment and the coordinator artifacts, and T4 pins that every row of the one commands table names a subcommand `atelier_machine` or `atelier_goal` accepts, with the subcommand case moved out of `tests/atelier/test_artifact.py`.

### Changed

- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/refusals.md`, `skills/coding/pablo-atelier/references/decision-seat.md`, `skills/coding/pablo-atelier/references/operations.md`, `skills/coding/pablo-atelier/references/configuration.md`: the skill keeps one home per rule, the one table of commands in the command reference, SKILL with the role, the three English run authority labels and the pointers, the sequence with the contract of each transition and the sealed staging paths, the refusal table with the action of every code, the vote and the guards in their own references, and the guide as a pointer with its diagram.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/references/decision-seat.md`, `skills/coding/pablo-atelier/references/configuration.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`: the notes of retired vocabulary and migration leave the skill documents.
- `tests/atelier/test_artifact.py`, `tests/checks/test_atelier_parallel_contract.py`: the document contract cases read the single-home map of the skill documents, the three English run authority labels, the eight runbook documents and the pointer README, and the parallel contract cases read the sequence where the rules moved.

### Removed

- `skills/coding/pablo-atelier/references/pr-body.md`: its four rules move to the publication section of the sequence reference.

## 2026-12-26

### Added

- `docs/roadmap/atelier-durable.md`, `docs/roadmap/README.md`: the roadmap records the verification of migrating only the `atelier-master` role to `pi-durable`, with the agents and the decision seat unchanged.

### Changed

- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: `surviving_fragments` reads the committed head tree with a NUL-separated `git ls-tree -r -z --name-only` and judges each declared fragment through `contained_in`, so a declared non-ASCII fragment and a declared directory fragment the head tree still holds refuse the final verification with `FRAGMENT_REMAINS` while a tracked path under the declared directory survives, and T359 and T360 pin both.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: the sealed step `attempt_step` derives its documentation fragment through `step_fragment`, so the `fragment:` slot of a step line is read in one place, and T356 reads that structure off the AST of the machine module.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: `attempt_records` enumerates the attempt records of a run document in one helper that `green_check_receipts` and `declared_fragments` both consume, and T357 reads that structure off the AST of the machine module.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: `verify_locked` builds the guard of a refused final verification through the one `failed_verification_guard` construction its three refusing check sites call, and T358 reads that structure off the AST of the machine module.
- `agents/coding/code-planner/AGENT.md`, `agents/coding/code-planner/README.md`, `tests/checks/test_atelier_parallel_contract.py`: `code-planner` declares in the `where:` slot every path a step touches, keeps the independent steps of the DAG disjoint, writes step documentation to declared fragments closed by an `agent: worker` join step and groups a repair plan's findings by area into few large steps, with the worktree grammar published in its agent document and its README; T351 to T355 pin them.
- `agents/general/atelier-master/AGENT.md`, `agents/general/worker/AGENT.md`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/commands.md`: `atelier-master` dispatches every ready disjoint step of one attempt in one turn with one executor per step across the plan, the repair cycle and the refactor stage and copies each step's declared paths verbatim into the manifest, `worker` admits the sealed report template as a caller template, and the skill's repair and refactor dispatch sentences carry the one-turn batch and the union bound with `STEP_OVERLAP`; T346 to T350 pin them.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/atelier/test_goal.py`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/commands.md`: the `G plan-dispatch` task asks `code-planner` for the declared paths of every step, for disjoint ready steps dispatched in one turn and for a final `agent: worker` step that joins and deletes the declared fragments, and the skill documents publish the task lines.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/atelier/test_kernel.py`, `tests/atelier/test_workflow.py`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/references/refusals.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/commands.md`: `verify` refuses with `FRAGMENT_REMAINS` while a declared documentation fragment survives in the committed head tree of its repository, the surviving paths are named and the state the run held is unchanged, and the code joins the closed domain vocabulary as its 32nd.
- `docs/roadmap/parallelism.md`, `tests/checks/test_atelier_parallel_contract.py`: the parallelism roadmap records the parallel dispatch of every ready disjoint step in one turn, the `agent: worker` fragment join step and the deferred measurement of a real run, and T38 pins the three records.
- `agents/coding/refactor-planner/AGENT.md`, `agents/coding/refactor-planner/README.md`, `skills/coding/pablo-refactor/SKILL.md`, `skills/coding/pablo-refactor/README.md`, `tests/checks/test_atelier_parallel_contract.py`: `refactor-planner` and `pablo-refactor` publish that the selected candidates are grouped by area into few large steps with disjoint paths, and T36 and T37 pin the grouping rule and the disjoint paths rule.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`: `refactor-plan` seals the disjoint steps of a refactor plan as one batch attempt and refuses two refactor steps whose paths overlap with `STEP_OVERLAP` naming the step.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`: a repair step is bounded by the goal area and the union of the sealed plan and the refactor alone, the narrowing to the approved step of the same number is gone, and two repair steps of one manifest whose paths overlap are refused with `STEP_OVERLAP`.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`: a sealed step carries the `agent` and the `fragment` its plan line declares, `implement-start` prints the agent in its dispatch block, and the block of a `worker` step omits `mode:` and `seam confirmed:` while carrying the four report headings and `- Reached: DONE`.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/atelier/helpers.py`, `tests/atelier/test_kernel.py`, `tests/atelier/test_run.py`, `tests/atelier/test_state.py`, `tests/atelier/test_workflow.py`, `tests/atelier/test_escalation.py`, `tests/atelier/test_operation.py`, `tests/atelier/test_guards.py`, `tests/atelier/test_artifact.py`, `tests/fixtures/pablo-atelier/`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`, `skills/coding/pablo-atelier/README.md`, `agents/coding/code-planner/AGENT.md`: a step's ticket is derived from the paths its plan line declares, `init` refuses with `TICKET_INVALID` a manifest whose `allowedPaths` differ from them, and every test module and fixture that pairs a plan with a manifest declares the same path list.
- `docs/roadmap/parallelism.md`: the serialisation measured in cheaper-run-1 is recorded, with its cause in the goal and the levers that keep shared documents out of per-step allowed paths.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/atelier/test_kernel.py`, `tests/checks/test_atelier_parallel_contract.py`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`, `skills/coding/pablo-atelier/README.md`, `CHANGELOG.md`: a plan step line declares the path list in `where:`, an optional `fragment:` inside those paths and an optional `agent:` of the closed set `code-implementer` or `worker`, `seam: none` and `tests: none` are admitted only for a worker step, and the skill documentation states the same grammar.

## 2026-12-23

### Added

- `agents/general/atelier-master/AGENT.md`: the agent that coordinates one atelier run in place of the session, dispatching code-planner for the plan, approving it, composing the schema-3 manifest, running every command of the run, dispatching every agent and settling the discrepancies and the `Unverified` rows, with a callback to the session and one run report.
- `docs/roadmap/README.md`, `docs/roadmap/parallelism.md`, `docs/roadmap/atelier-multi-repo.md`, `docs/roadmap/atelier-backlog.md`, `docs/roadmap/pablo-retro.md`: the atelier roadmap directory records the pending parallelism work, the limits and findings of the multi-repository run, the items earlier sessions left open and the `pablo-retro` scope.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/atelier/test_contract.py`: the machine publishes `COORDINATOR_ARTIFACTS`, one table of every artifact the coordinator writes with its closed key set, `references/commands.md` publishes the same key list as one fenced JSON block per artifact, and `tests/atelier/test_contract.py` compares the two and names the artifact and the key a block gets wrong.

### Changed

- `docs/roadmap/atelier-backlog.md`, `tests/checks/test_atelier_backlog.py`, `CHANGELOG.md`: the roadmap backlog records D1, a fresh context per phase of `atelier-master` that resumes each phase from `run.json`, deferred with its reason — it risks cutting the thread of the run or forcing the launching session to read the state and dispatch every phase, and D2 to D10 should be measured first — and the decision ladder copied in four `*-decide` commands and four `analyst_*` bodies as a later behavior-preserving refactor candidate, while T30 pins the D1 row and its reason.
- `agents/general/atelier-master/AGENT.md`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/sequence.md`, `tests/atelier/test_artifact.py`, `CHANGELOG.md`: `atelier-master` drops the uniform `thinking: medium` from its frontmatter and declares a task → thinking table, one row per task class — state reading and script runs, plan approval, dispatch, decision settlement and the report — each row one level of the closed set `off`, `minimal`, `low`, `medium`, `high`, `xhigh` and `max`, never one level for every task, while the launcher applies the level of the task it hands the agent per dispatch; T28 pins the table, its coverage of the task classes and the frontmatter without a uniform level, and T29 pins that the table carries more than one level.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `skills/coding/pablo-atelier/references/pr-body.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/atelier/`, `tests/fixtures/pablo-atelier/pr-body/body.md`, `CHANGELOG.md`: the pull request body describes the code change in four sections — `## What this change does` with one row per sealed step naming its `action` and the `covers` the derived step seals, `## Success criteria` with one row per `SC-<n>` of the goal and the steps whose `covers` is that id, `## Findings` with the resolved and pending findings by title and `## Verdict` in one prose sentence — while hashes, receipts, `argv`, revisions and seat decisions leave it through a `TOOL_REFUSED` refusal that writes no body instead of a cut, the elided section keeps its count and no longer its hash, and T23, T24, T25 and T26 pin the sections, the refused tokens and the findings.
- `skills/coding/pablo-atelier/scripts/`, `tests/atelier/`, `tests/fixtures/pablo-atelier/`: the run request and the run document declare a list of workspaces instead of one workspace, the request schema moves to 4, init measures every declared repository and refuses a base commit that is not its head, and every reader of the document resolves its repository through one fail-closed helper.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/atelier/test_kernel.py`, `tests/atelier/test_state.py`: the request parser attributes every step's paths to one declared repository, refuses a step naming a repository the run does not declare, and names that repository when the goal does not contain the step.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: the baseline runs the approved check once in every declared repository and records one guard entry per repository naming it, stops the run with BASELINE_FAILED on the first red repository before any step opens, the coverage metadata of a run of several carries every repository, and implement-start refuses an invalid transition before resolving the one workspace.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: implement-start seals the base head of every declared repository in the attempt, opens each step on the registered head of its own repository, and judges STEP_OVERLAP inside the repository of the steps.
- `harness/pi-mini-extensions/systemone-models.ts`, `harness/pi-mini-extensions/README.md`: the extension declares pi's built-in `typesafe-system-one` decision API and drops its own classifier implementation, normalizing `SYSTEMONE_BASE_URL` with or without a `/v1` suffix, and requires pi 1.11.0 or later.
- `pytest.ini`, `tests/conftest.py`, `tests/support/cli.py`, `tests/test_runner.py`, `tests/atelier/test_workflow.py`, `tests/atelier/test_operation.py`, `tests/atelier/test_escalation.py`, `tests/atelier/test_run.py`, `tests/atelier/test_state.py`, `tests/atelier/test_dispatch.py`, `tests/atelier/test_configuration.py`: the test runner dispatches a script inside the test process when the module asks for it with the in_process marker, restoring the environment, the working directory and the alarm handler per call and keeping a SIGALRM deadline as the timeout backstop, so the five heaviest atelier modules drive the machine without spawning it while the remaining modules still prove the process contract.
- `tests/support/cli.py`, `tests/test_runner.py`, `tests/code_review/`: the runner resolves a script's module by the file it was imported from, exposes a script's siblings while the script imports, and gives an in-process call the temp dir and the argv of a child, so the code review cases drive code_review.py and calibrate_severity.py inside the test process while test_serve, test_docs_contract and the new test_cli_process keep the process contract.
- `skills/coding/pablo-atelier/`: the run's coordinator is the `atelier-master` agent, the skill dispatches code-planner for the plan and its coordinator approves it before `init`, the run authority is declared by the skill instead of read from the two prompt mirrors, and the description, the summary, the references and the guide name the new coordinator.
- `harness/PROMPT.md`, `harness/PROMPT.es.md`: the approved run, the irreversible operations in a run and the run staging writes bullets leave the two mirrors, which keep the general state-changing rules.
- `README.md`, `AGENTS.md`, `skills/README.md`, `agents/README.md`: the generated overview, tree and catalog tables carry the new agent and the new summary of the skill.
- `tests/atelier/test_artifact.py`: cases pin the atelier-master frontmatter, declared skills, description and callback timeout, the run authority in the skill, the coordinator name across the runbook and the generated catalog row.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_guards.py`: the guard measures each repository the attempt's sealed steps name against the union of the paths they declare there, refuses a change outside them with DIFF_OUTSIDE_PATHS naming the repository, runs the approved check once in each repository's own root, and seals one tree identity per repository.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: `commit` takes `--repo`, commits the named repository on its registered branch with its own `commitReceipts` row naming the repository, the paths and the head, holds a step uncommitted until every repository its paths name carries one so `refactor-open` names the uncommitted step and repository, and refuses a repository whose measured tree names a path the attempt did not measure.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: `verify` repeats the containment over the committed range of every declared repository against the paths its own steps declare there and runs the approved check in each repository root, reusing that repository's green receipt, so a refusal names the repository and a red check leaves the run unverified; `complete` closes the run only when every declared repository sits on its registered branch at its recorded head with a clean tree.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: the refactor stage seals the committed range of every declared repository in one `ranges` row per repository when the run declares several and keeps `diffSpec` and `baseHead` for a run of one, a refactor step whose paths leave the plan scope of its own repository is refused with TICKET_OUTSIDE_GOAL naming that repository, and the refactor manifest is read against every declared repository so a workspace it omits is refused with TICKET_INVALID naming it.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`: `review-start` seals one target per declared repository under a per-repository output directory and keeps the single objective of a run of one, and `review-record` takes one `--work` per target, validates each work dir against its own repository target and aggregates the items of every repository into one gate, one verdict and one set of counts.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/`, `tests/atelier/test_artifact.py`, `CHANGELOG.md`: the runbook, its guide and its references publish the multi-repository contract — the schema-4 `workspaces` list, each step's `repo`, the per-repository guard, commit, verify, refactor stage and review, the multi-repository command flags and the fail-closed rows — and T30 and T31 pin the contract and its command grammar.
- `agents/general/atelier-master/AGENT.md`, `tests/atelier/test_artifact.py`, `CHANGELOG.md`: the coordinator agent receives the repositories of the run with the branch each owns, composes the schema-4 manifest with its `workspaces` list and each step's `repo`, runs the baseline, the check and the verification in every declared repository, the guard and the commit per repository on its registered branch, the refactor stage and the review with one target per declared repository, refuses publication, `pr-body` and the repair and fix commands of a run of several with `STORE_INCONSISTENT`, and T32 pins the contract with its frontmatter summary.
- `tests/atelier/test_workflow.py`, `CHANGELOG.md`: T33 pins the whole chain of a run over two repositories from init to complete — the guarded ledger, one commit receipt per repository on its registered branch, the empty refactor closure, the clean per-repository review aggregate, the verification and the close that ends the run completed with the verdict verified.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_escalation.py`, `CHANGELOG.md`: `plan-decide` closes the batch of plan questions over a run of several repositories, its question and its projection evidence naming each declared repository with its branch, its head and the base commit of the run, and reads the approved area of every declared repository under its own repository name while a run of one keeps the flat evidence, the one-clause question and the bare paths.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `refactor-decide` drops its sole-repository refusal and closes the candidate selection of a run of several repositories, its projection evidence one row per declared repository through the sealed ranges of the refactor stage while a run of one keeps the flat evidence and the single range.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: the second pass of the refactor selection reads the committed range of every declared repository and names each range file with the repository it belongs to — `refactor_range_files` takes a prefix and pass 2 walks every sealed range — while a run of one keeps the bare path.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `review-start` measures each declared repository's HEAD against the base commit of the run instead of the base head of the open attempt, so a run whose repositories were committed in different attempts is admitted with one target per repository, and it still refuses a repository standing at the base commit of the run, naming that repository.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_guards.py`, `CHANGELOG.md`: `refactor-plan` prefixes its `WORKSPACE_MISMATCH` refusal with the repository whose HEAD is not the base commit the refactor manifest declares, as the guards and `implement-start` already do, while a run of one keeps the unprefixed detail.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `review-record` of a run of one repository refuses a work-dir count other than one with `REVIEW_BLOCKED`, its reason naming the work dirs it was handed, and leaves the run at review-open with no gate sealed, mirroring the refusal of the several-repository branch, and T8 pins the single-repository refusal.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: the review gate contains each work dir in the sealed output directory of its own target, reading `outDir` from the target row and falling back to the review-level `outDir` of a run of one, so a work dir placed under the output directory of another repository target is refused `REVIEW_BLOCKED` naming the sealed directory of the repository it answers, leaving the run at review-open, and T9 pins the refusal.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: the baseline payload and the coverage metadata both read `declared_repository_rows`, so a run of several carries one `repo`/`branch`/`head`/`baseCommit` row per declared repository in both projections, the sterile T315 is replaced by the behavioural T10, and a run of one keeps the flat `baseCommit`/`head` payload and `branch`/`head`/`base` evidence.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `implement-start` prefixes its `WORKSPACE_MISMATCH` refusal with the repository whose HEAD is not the one the step opens on, as the guards and `refactor-plan` already do, the attempt sealing the measured head of every declared repository, the sterile T316 is replaced by the behavioural T11, and a run of one keeps the unprefixed detail.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/`, `tests/atelier/test_artifact.py`, `CHANGELOG.md`: the runbook, its guide and its references state that every operation of a run of several repositories, `pr-body` and the repair and fix commands resolve through `sole_repository` and are refused with `STORE_INCONSISTENT`, replacing the wording that named only publication operations, and T12 pins the sentence in all five documents.
- `agents/general/atelier-master/AGENT.md`, `tests/atelier/test_artifact.py`, `CHANGELOG.md`: the coordinator agent states that every operation of a run of several repositories, `pr-body` and the repair and fix commands resolve through `sole_repository` and are refused with `STORE_INCONSISTENT`, replacing the wording that named only publication operations and keeping its frontmatter summary, and T13 pins the sentence.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: the request fingerprint of `review-record` folds every work dir of the single-repository branch as the several-repository branch already does, so a corrected retry under the same request id is refused `REQUEST_ID_CONFLICT` instead of replaying the stale work-dir count refusal, and T318 pins it.
- `skills/coding/pablo-atelier/SKILL.md`: the frontmatter description names the schema-4 manifest instead of the retired schema-3 one after the rebase onto main.
- `docs/roadmap/atelier-multi-repo.md`: the roadmap records that a run of several repositories must publish one pull request per repository with one projected body each.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `skills/coding/pablo-atelier/scripts/atelier_goal.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `agents/coding/code-planner/AGENT.md`, `agents/general/atelier-master/AGENT.md`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/`, `tests/atelier/`, `CHANGELOG.md`: the planner dispatch carries the sealed plan path `<run-dir>/staging/plan/plan.md` on a `plan:` line from `G plan-dispatch --goal FILE --run-dir DIR`, and `init --plan` accepts only that path, refusing any other with `STAGING_PATH_MISMATCH` (exit `2`) before it reads anything.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `tests/atelier/test_state.py`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`: every write receipt carries `state`, the projection `run_state_projection` builds from the document — run id, state, revision, open attempt, plan questions, open escalation, refactor stage, review round, pending operation and next command — attached in `commit_document` so every writer prints it, and `M status` prints the same rows, so the coordinator pays no `status` turn of its own.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `agents/general/atelier-master/AGENT.md`, `tests/atelier/test_workflow.py`, `tests/atelier/test_run.py`, `CHANGELOG.md`: `implement-start` and `review-start` print one compact dispatch block rendered by `dispatch_block(run_dir, header, rows)`, the first line `run-dir: <absolute run dir>` and every other row a path relative to it, so the run directory is named once; `implement-start` prints `mode: tdd`, `seam confirmed: <seam>`, `report: staging/step-<N>/report.md` and the sealed step line last, byte-identical and hashing to the sealed `dispatchSha256`, and `review-start` prints one block per target with `round`, `repo`, `objective` and `out-dir: review/<repo>` and seals the same blocks as `review.dispatch`, so a replay prints them again.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `agents/general/atelier-master/AGENT.md`, `tests/atelier/`, `CHANGELOG.md`: the folded commands leave the parser — `implement-record`, `guard`, `commit`, `repair-record` and `refactor-detect` exit `2` mutating nothing — and their work lives in `M step-close [--step N]`, which seals the reports of an implementation, repair, refactor or direct-fix attempt from their sealed staging paths (the repair reports at `<run-dir>/staging/repair/reports/`), skips the stages the attempt already sealed so a close that stopped at its commit runs again, and commits every repository the sealed steps name in one invocation; `M refactor-decide --pass 1` seals the candidate block from `<run-dir>/staging/refactor/candidates.json` before it asks and refuses, exit `2`, naming that path when the block is absent.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `agents/general/atelier-master/AGENT.md`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `M step-close [--step N]` seals the report of every step the open attempt holds from its sealed staging path, measures the guard over the attempt and commits each repository its sealed steps name in one invocation, printing one document `{"receipts": [...]}` that holds the record receipts, the guard receipt and one commit receipt per repository, each intact as its own command emitted it; it derives the request id of every stage from its own (`ID`, `ID/guard`, `ID/commit/<repo>`) so a replay returns every receipt and writes nothing, and a red guard stops it before any commit with exit `1` and the guard receipt committed.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`, `agents/general/atelier-master/AGENT.md`, `tests/atelier/test_workflow.py`, `tests/atelier/test_artifact.py`, `CHANGELOG.md`: the direct fix folds into `M repair-start [--plan FILE] [--manifest FILE]`, which reads the manifest of the open repair cycle or the staged `staging/fix/manifest.json` of a blocked second pass by the range the run holds and runs one sequence of runId, `tdd` dispatch, `resolvedFindings` match and head measurement for either blocked round, with the containment over the goal `areaScope`/`forbiddenPaths` and the sealed plan and refactor union, so a repair manifest that crosses a forbidden goal path or a sealed context path is refused `TICKET_OUTSIDE_GOAL` with the paths that left; `M fix-start` leaves the parser and exits `2` mutating nothing, and T19, T20, T21 and T22 pin the single repair surface.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`, `tests/atelier/test_artifact.py`, `CHANGELOG.md`: each script-imposed rule gets one home among the skill documents — the operation vocabulary refused over several repositories in `references/refusals.md`, the shape of a `workspaces` entry in `references/commands.md` and the rule that a step counts as committed only when every repository its paths name carries a receipt in `references/sequence.md` — the other runbook documents link that home instead of restating the rule, and T27 pins the table of rule to unique document and the links with T12 re-pointed to the one home.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: the two containment areas and the widened-step area travel as one named frozen record — `RepairArea`, with its label, allowed paths and forbidden paths — carried by `repair_start_areas` and `refused_area`, while T319 pins those signatures and the bare three-tuple annotation that left the module.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `repair-start` selects its flow once through the frozen `RepairStartVariant` record `repair_start_variant` builds — the manifest subject, request name, expected state, attempt kind and number, transition, reason, staged paths, step paths and review update of the repair cycle or the direct fix — and `repair_start_locked` reads those fields, while T2 pins the one receipt shape and each variant's own requested, attempt, state, reason and paths.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `tests/atelier/test_pr_body.py`, `CHANGELOG.md`: `residue_of` and `forbidden_of` walk their token sets through one `first_token_match` helper over compiled patterns and `PR_BODY_FORBIDDEN` becomes a tuple of compiled patterns like its sibling token tables, while T3 pins the shared scan, the absence of a loop in either scan and the two tuple shapes.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/references/commands.md`, `tests/atelier/test_state.py`, `CHANGELOG.md`: `STATE_NEXT` names only commands the parser accepts — `step-close` for `implementation-open`, `implementation-recorded`, `refactor-dispatched`, `repair-dispatched`, `repair-recorded` and `fix-dispatched`, and `refactor-decide` for `refactor-open` — so every write receipt and every `M status` row prints a command the run can be handed, T210 walks the seventeen states asserting every `next` token is `none` or a parser subcommand, T211 walks a run to each of the seven folded states and pins its receipt and its status row, and T9 is re-pointed to the folded token.
- `skills/coding/pablo-atelier/scripts/atelier_goal.py`, `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `agents/general/atelier-master/AGENT.md`, `tests/atelier/test_goal.py`, `CHANGELOG.md`: `G plan-dispatch --run-dir` creates the sealed plan directory `<run-dir>/staging/plan` the dispatch names and writes no artifact, refusing with exit `1` and an error document naming the path when the directory cannot be created, while T242 pins the directory it left empty beside the `init` that seals the plan written there, T243 pins the repeat dispatch over an existing run directory, and the five statements that the goal stage never writes are corrected to that fact.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/references/commands.md`, `tests/atelier/test_state.py`, `CHANGELOG.md`: the `state` of a stored receipt is optional — `RECEIPT_OPTIONAL_KEYS` keeps `state` in the closed key set of `_validate_receipt` and out of its required fields, so a run document written before the field is read and `M status` exits `0` over it, while a `state` that is present and not a JSON object is still `STORE_INCONSISTENT` naming its receipt; T212 pins the document whose receipts carry no `state` and T213 pins the wrong type.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/references/commands.md`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `step-close` binds the caller's `--expected-revision` once at its entry, before any stage, through the `revision_conflict` helper `resolve_request` returns as well, so a stale revision that is not a replay of a stored close is `REVISION_CONFLICT` with nothing mutated even when the record stage is skipped or absent, a replay still returns its receipts whatever revision the caller assumed, and T320 and T321 pin the stale fix close and the repair close replay
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/references/commands.md`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `refactor-decide --pass 1` prints the outcome of the candidate seal itself, so a candidate block the seal rejects is exit `1` with the rejection receipt it committed — its `TICKET_INVALID` code and the reason naming the repeated candidate id — instead of exit `2` with an error document whose detail is `None`, the conversion `_detect_refusal` is removed, and T322 pins the exit `1`, the code, the reason, the stored receipt and the still-null candidate block
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/references/commands.md`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `refactor-decide --pass 1` binds the caller's `--expected-revision` before the candidate seal, through the same `revision_conflict` helper, so a stale revision that is not a replay of a stored first pass is `REVISION_CONFLICT` with nothing sealed or decided and the revision the seal left is the one the decide stage reads; `refactor_candidates_sealed` takes that expected revision, T323 pins the stale first pass refused over an unsealed candidate block, and T324 pins the first pass that seals and decides at the current revision beside the replay of its committed receipt at the earlier revision
- `tests/atelier/test_workflow.py`, `CHANGELOG.md`: the folded-commands loop of T17 carries every retired command as a real argv tuple — `("step-close",)`, `("guard",)`, `("commit",)`, `("implement-record", "--step", "1")`, `("repair-record", "--reports", <run dir>)` and `("refactor-detect",)` — instead of the bare string that unpacked into single-character arguments, so its `step-close` case invokes the command itself and asserts the `STORE_INCONSISTENT` code it prints on a baselined run beside the byte-identical document and the unchanged revision, and each retired command is asserted to be refused by the command line under its own name, since a case that passed on an argparse error pinned nothing
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/references/pr-body.md`, `tests/atelier/test_pr_body.py`, `CHANGELOG.md`: `PR_BODY_FORBIDDEN` refuses only the shapes the run prints — a sha256 digest of 64 hex digits, the `source: "endpoint"` row, a printed `receipt <n>` row, a printed `revision=` or `revision:` counter, a printed `argv` or `cwd` field and a printed `decision <n>` row — so the words the plan, the goal and the findings carry in prose render a body instead of being refused, `forbidden_of` stays the one scan over the complete body, T314 pins the prose words of the plan, the goal and the findings rendered, T315 pins each anchored shape refused without a body, T25 is re-pointed to the sha256 hash alone, and `references/pr-body.md` publishes those exact shapes
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `step-close` counts every receipt it derived from its own request id — `ID/guard`, `ID/step/<n>` and `ID/commit/<repo>` — as a stored close through the `step_close_replayed` helper, so the identical replay of a direct-fix or a refactor close returns its receipts at the revision it left instead of exiting `2` `REVISION_CONFLICT`, and T325 and T326 pin both replays
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_workflow.py`, `CHANGELOG.md`: `refactor_candidates_sealed` compares the caller's `--expected-revision` before the early return over an already sealed candidate block and treats the derived `ID/detect` receipt as a replay marker beside `ID`, so a first pass with a fresh request id over that block is `REVISION_CONFLICT` with nothing decided while an empty candidate block replays its receipt at the earlier revision, and T327 and T328 pin both

## 2026-12-22

### Added

- `skills/coding/pablo-atelier/references/commands.md`, `skills/coding/pablo-atelier/references/sequence.md`, `skills/coding/pablo-atelier/references/refusals.md`: the command table, the eleven step contracts and the refusal table move out of the runbook into references read on demand with the schema-3, staging and dependency contract.
- `tests/fixtures/pablo-atelier/coverage-response-split.json`: the coverage response whose vote splits the two passes and leaves the question for the coordinator resolution.
- `tests/fixtures/pablo-refactor/candidates-bad-id.md`, `tests/fixtures/pablo-refactor/candidates-bad-priority.md`, `tests/fixtures/pablo-refactor/candidates-bad-row.md`, `tests/fixtures/pablo-refactor/candidates-duplicate-id.md`, `tests/fixtures/pablo-refactor/candidates-empty-category.md`, `tests/fixtures/pablo-refactor/candidates-empty-evidence.md`, `tests/fixtures/pablo-refactor/candidates-empty.md`, `tests/fixtures/pablo-refactor/candidates.md`, `tests/fixtures/pablo-refactor/plan-bad-category.md`, `tests/fixtures/pablo-refactor/plan-bad-disposition.md`, `tests/fixtures/pablo-refactor/plan-bad-priority.md`, `tests/fixtures/pablo-refactor/plan-empty.md`, `tests/fixtures/pablo-refactor/plan-missing-row.md`, `tests/fixtures/pablo-refactor/plan-no-table.md`, `tests/fixtures/pablo-refactor/plan-unselected-row.md`, `tests/fixtures/pablo-refactor/plan.md`: the markdown candidate blocks and plan documents the refactor machine reads instead of the transcribed JSON.

### Changed

- `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`: the run is autonomous and deterministic, with a decision cast as a vote and aggregated over two calls, a discrepancy resolved by the coordinator through `decision-resolve`, no `uncertain`, no human escape and no extra analyst round, pass 2 reformulating the question, `EVIDENCE_TOO_LARGE` as a caller retry, one direct `commit` per step, the approved check run once per attempt and reused by `verify`, steps opened by committed dependencies with `STEP_OVERLAP`, sealed staging paths, the manifest at schema 3 derived from the `atelier-steps` block of the sealed plan, and the pull request body projecting the derived steps and the votes.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/configuration.md`, `skills/coding/pablo-atelier/references/decision-seat.md`, `skills/coding/pablo-atelier/references/operations.md`, `skills/coding/pablo-atelier/references/pr-body.md`: the runbook falls to 12 000 bytes or less and its references publish the autonomous contract, the vote aggregation, the sealed staging and the derived projection.
- `harness/PROMPT.md`, `harness/PROMPT.es.md`: a run staging writes bullet authorizes an agent to write one artifact at the path its dispatch names inside the run's staging directory.
- `agents/coding/code-planner/AGENT.md`, `agents/coding/code-planner/README.md`, `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/README.md`, `agents/coding/refactor-planner/AGENT.md`, `agents/coding/refactor-planner/README.md`, `agents/coding/code-reviewer/AGENT.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/tests-reviewer/AGENT.md`, `agents/general/analyst/AGENT.md`: agents write their plan, report or rows to the sealed staging path with a `validate:` line and answer in one line, the planner declares the steps inside the `atelier-steps` fenced block, the reviewers pass to a validated draft on disk and trim their prose, and the analyst carries the critical escape.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `tests/code_review/test_prepare.py`, `tests/code_review/test_collect.py`: `prepare` dispatches the three reviewers in round 1 and only `code-reviewer` in a later delta round, and the validated draft on disk is the deliverable.
- `skills/coding/pablo-refactor/scripts/refactor_machine.py`, `skills/coding/pablo-refactor/SKILL.md`, `skills/coding/pablo-refactor/README.md`, `tests/refactor/helpers.py`, `tests/refactor/test_refactor_machine.py`: `detect` reads the markdown candidate block and `plan` derives the dispositions from the plan document, retiring the JSON transcription.
- `tests/code_review/test_docs_contract.py`, `tests/code_review/test_docs_planner_agents.py`: the document contract needles and the slot mutation literal follow the new prompts.
- `tests/atelier/test_artifact.py`, `tests/atelier/test_configuration.py`, `tests/atelier/test_decision.py`, `tests/atelier/test_escalation.py`, `tests/atelier/test_goal.py`, `tests/atelier/test_guards.py`, `tests/atelier/test_kernel.py`, `tests/atelier/test_operation.py`, `tests/atelier/test_pr_body.py`, `tests/atelier/test_projection.py`, `tests/atelier/test_run.py`, `tests/atelier/test_state.py`, `tests/atelier/test_workflow.py`: the atelier cases follow the schema-3 manifest, the vote aggregation, the sealed staging paths, the direct commit and the dependency batch, with the coverage split case rewritten to the coordinator resolution.
- `tests/fixtures/pablo-atelier/fix-manifest.json`, `tests/fixtures/pablo-atelier/plan.txt`, `tests/fixtures/pablo-atelier/pr-body/body.md`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`, `tests/fixtures/pablo-atelier/request-duplicate-paths.json`, `tests/fixtures/pablo-atelier/request-empty-paths.json`, `tests/fixtures/pablo-atelier/request-hash-mismatch.json`, `tests/fixtures/pablo-atelier/request-schema-1.json`, `tests/fixtures/pablo-atelier/request-schema-2.json`, `tests/fixtures/pablo-atelier/request-unknown-key.json`, `tests/fixtures/pablo-atelier/request-valid.json`, `tests/fixtures/pablo-atelier/workflow-refactor-plan.md`, `tests/fixtures/pablo-atelier/workflow-repair-plan.md`: the manifests move to schema 3 with path-only steps, the plans carry the `atelier-steps` block, and the pull request body ledger and golden are regenerated.

### Removed

- `tests/fixtures/pablo-atelier/coverage-analyst-uncertain-verified.json`, `tests/fixtures/pablo-atelier/coverage-analyst-uncertain-verified-new.json`, `tests/fixtures/pablo-atelier/escalation-analyst-allow-verified-new.json`, `tests/fixtures/pablo-atelier/escalation-analyst-plan-uncertain-verified.json`, `tests/fixtures/pablo-atelier/escalation-analyst-plan-uncertain-verified-new.json`, `tests/fixtures/pablo-atelier/escalation-analyst-uncertain-verified-new.json`, `tests/fixtures/pablo-atelier/escalation-analyst-uncertain-verified-repeat.json`, `tests/fixtures/pablo-atelier/escalation-plan-widened.md`: the fixtures of the retired analyst extra round, the human escape and the replaced-plan escape.
- `tests/fixtures/pablo-refactor/candidates.json`, `tests/fixtures/pablo-refactor/candidates-empty.json`, `tests/fixtures/pablo-refactor/candidates-bad-row.json`, `tests/fixtures/pablo-refactor/candidates-duplicate-id.json`, `tests/fixtures/pablo-refactor/candidates-bad-id.json`, `tests/fixtures/pablo-refactor/candidates-bad-priority.json`, `tests/fixtures/pablo-refactor/candidates-empty-category.json`, `tests/fixtures/pablo-refactor/candidates-empty-evidence.json`, `tests/fixtures/pablo-refactor/candidates-not-a-list.json`, `tests/fixtures/pablo-refactor/dispositions.json`, `tests/fixtures/pablo-refactor/dispositions-missing-row.json`, `tests/fixtures/pablo-refactor/dispositions-unselected-row.json`, `tests/fixtures/pablo-refactor/dispositions-bad-priority.json`, `tests/fixtures/pablo-refactor/dispositions-bad-category.json`, `tests/fixtures/pablo-refactor/dispositions-bad-disposition.json`, `tests/fixtures/pablo-refactor/dispositions-empty.json`: the transcribed candidate and disposition JSON fixtures replaced by the markdown block and the plan document.

## 2026-12-21

### Added

- `tests/fixtures/pablo-atelier/fix-manifest.json`, `tests/fixtures/pablo-atelier/refactor-analyst-allow-verified.json`, `tests/fixtures/pablo-atelier/refactor-analyst-unverified.json`, `tests/fixtures/pablo-atelier/refactor-response-both-denied.json`, `tests/fixtures/pablo-atelier/refactor-response-one-allow-one-deny.json`, `tests/fixtures/pablo-atelier/refactor-response-uncertain.json`, `tests/fixtures/pablo-atelier/workflow-refactor-plan.md`, `tests/refactor/test_doc_contract.py`: the fixtures of the refactor stage, the seat-driven selection and the direct fix, and the document contract cases that read the runbook with the published `pablo-refactor` and `refactor-planner` documents.

### Changed

- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/references/configuration.md`, `skills/coding/pablo-atelier/references/decision-seat.md`, `skills/coding/pablo-atelier/references/pr-body.md`, `skills/README.md`: a run takes one refactor stage between the commit of its last sealed step and `review-start`, its selection decided by the decision seat under a new `refactor` threshold family frozen at `init` and its plan dispatched, guarded and committed in `mode: refactor`; the review has two passes and one repair cycle, a blocked second pass hands over to a direct fix sealed by `fix-start --manifest FILE`, the body names every blocking finding `pending` or `repaired`, and the runbook, its references and the catalog publish the new contract.
- `skills/coding/pablo-refactor/SKILL.md`, `skills/coding/pablo-refactor/README.md`, `agents/coding/refactor-planner/AGENT.md`, `agents/coding/refactor-planner/README.md`: `pablo-refactor` takes the partition of the candidate block from the decision seat under the `refactor` threshold family and the `human-selection` reason of `refactor-planner` is retired, so the caller records the label the seat chose.
- `tests/atelier/test_artifact.py`, `tests/atelier/test_configuration.py`, `tests/atelier/test_escalation.py`, `tests/atelier/test_operation.py`, `tests/atelier/test_pr_body.py`, `tests/atelier/test_run.py`, `tests/atelier/test_state.py`, `tests/atelier/test_workflow.py`, `tests/fixtures/pablo-atelier/pr-body/body.md`, `tests/fixtures/pablo-atelier/pr-body/config.json`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`: the cases of the refactor stage, the seat-driven selection, the two-pass review, the direct fix and the repaired findings of the body, the golden pr-body fixtures regenerated for the renamed findings section and the added threshold family, and T298 and T299 pinning the published runbook, the catalog and the changelog against the changed paths of the range.
- `docs/atelier-handoff.md`: the handoff records the state after PR #29 to #31, the decisions D38 to D50, the AC-19 to AC-22 series, the follow-ups this branch closes and the decided refactor stage and two-pass review.
- `agents/general/planner/AGENT.md`, `agents/coding/code-planner/AGENT.md`: the planner split follows the content of the deliverable, so `code-planner` takes code, tests, build files, executable configuration and migrations, and `planner` takes Markdown, LaTeX, text and documentation even inside a repository.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/references/configuration.md`, `skills/coding/pablo-atelier/references/decision-seat.md`, `skills/coding/pablo-atelier/references/operations.md`, `skills/coding/pablo-atelier/references/pr-body.md`, `skills/coding/pablo-atelier/README.md`, `tests/atelier/test_artifact.py`: the runbook body falls under 500 lines by moving the decision configuration, the label and escalation rules, the per-kind operation guards and the pull request body contract into four references read on demand, defines `G` as `python3 scripts/atelier_goal.py`, states each repeated rule once with its directives marked, and T57 reads its needles over the body and its references.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`, `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/SKILL.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/code-qa/references/findings-examples.md`, `agents/coding/code-qa/references/bad-findings-examples.md`, `agents/coding/code-qa/references/lenses.md`, `tests/fixtures/pablo-code-review/reports/code-qa/`, `tests/fixtures/pablo-code-review/pipeline/`, `tests/code_review/`: code-qa reports only behavior defects against the intent and the domain rules, with no Integration Coverage section in its prompt, references, parser lane or the `coverage` key of `records.json`, routes a doubt that is not about intent to a note under the verdict, a test fills its Output format template and parses it, and the pipeline tests append the gaps of rounds collected before the change from `history-records.json`.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`, `agents/coding/tests-reviewer/AGENT.md`, `agents/coding/tests-reviewer/references/mutations.md`, `agents/coding/tests-reviewer/references/doctrine.md`, `agents/coding/tests-reviewer/references/findings-examples.md`, `agents/coding/tests-reviewer/references/suite.md`, `agents/README.md`, `agents/coding/README.md`, `tests/fixtures/pablo-code-review/reports/tests-reviewer/`, `tests/fixtures/pablo-code-review/pipeline/`, `tests/code_review/`: tests-reviewer owns test quality and coverage at every level, reads integration tests and never runs them, judges the existing tests that exercise a changed line, files a missing scenario only as a gap, and opens its Tests section with a `Tests judged:` total line followed by rows only for the tests that are not MUTABLE, which the parser enforces.
- `skills/coding/pablo-code-review/README.md`, `tests/code_review/test_docs_contract.py`: the skill README names code-qa as the hunter of behavior bugs against the intent and the domain rules and tests-reviewer as the judge of the tests that exercise a diff at every level.
- `agents/coding/code-qa/AGENT.md`, `tests/code_review/test_agent_docs.py`, `tests/code_review/test_parse_tests_reviewer.py`, `tests/code_review/test_docs_contract.py`: the code-qa final pass and its Open Questions template admit a `[GATING]` deploy, environment or contract assumption beside the questions about intent, the ticket or a domain rule, the tests-reviewer template test fills only the placeholders of its `Tests judged:` and row lines so a template that stops parsing once filled turns it red, and the retired-line and skill README tests carry names that state what they check.

### Fixed

- `.github/workflows/ci.yml`, `docs/conventions.md`, `tests/checks/test_check_changelog_range.py`: the checks job fetches the full history and runs `scripts/check_changelog.py --base` against the base commit of a pull request, and the conventions page states where the range mode runs.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`: `sealed_ticket_paths` collects one path group per sealed step and returns the union through `_union_paths`, so the order-preserving dedup rule lives in one loop.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/atelier/test_workflow.py`: `repair-start` refuses a repair whose declared paths cross a `contextPaths` entry of the sealed plan with `TICKET_OUTSIDE_GOAL` before its guard, matching what `verify` measures, with the extended T186 covering it.
- `skills/coding/pablo-atelier/SKILL.md`: the command table row of `M guard --scope attempt` measures the attempt against the union of the paths its sealed steps declare, as section 6 states.
- `skills/coding/pablo-atelier/README.md`: the coverage paragraph states the one bounded extra analyst round before the park that records `needsHuman`.
- `tests/atelier/test_escalation.py`: T239 asserts the park names the extra analyst round that carried new evidence, so the repeated-evidence park no longer satisfies it.
- `scripts/check_comment_policy.py`, `tests/checks/test_check_comment_policy.py`: a pragma is accepted only in its own directive shape, so a prose comment that merely mentions a pragma word is refused, with T269 covering it.
- `tests/atelier/test_workflow.py`: T201, T262 and T264 share the two-step implement-and-commit helper and T262 and T264 also share the blocking round and repair seal helper instead of repeating the preamble.
- `docs/conventions.md`, `docs/installation.md`: the checks section names eight offline checks as `AGENTS.md` already did and lists the comment policy check beside them.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/atelier/test_kernel.py`: the goal containment trims a trailing separator from a declared area or forbidden path before comparing, so a goal written with one contains its paths as without it, with T268 covering it.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/references/operations.md`, `tests/atelier/test_pr_body.py`: the open-pr guard freezes the `evidenceSha256` of the body projection beside `bodySha256` and the opening and executed receipts carry it, with T267 covering it.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/atelier/test_operation.py`: the commit recovery probe matches the exact bracketed `[<operationId>]` marker its message subject ends with instead of a `--grep=` substring, so a stale commit that merely names the id is never taken for the commit, with T266 covering it.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/atelier/test_operation.py`: `complete` refuses with `INVALID_TRANSITION` while a publication operation the manifest declared has no executed or reconciled receipt, with T265 covering it.

## 2026-12-20

### Added

- `tests/fixtures/pablo-atelier/coverage-analyst-unreadable.json`, `tests/fixtures/pablo-atelier/goal-unterminated-fence.md`, `tests/fixtures/pablo-atelier/goal-not-json.md`, `tests/fixtures/pablo-atelier/goal-array-block.md`, `tests/fixtures/pablo-atelier/goal-criteria-object.md`, `tests/fixtures/pablo-atelier/goal-no-criteria.md`, `tests/fixtures/pablo-atelier/goal-criterion-not-object.md`, `tests/fixtures/pablo-atelier/goal-criterion-unknown-key.md`: the fixtures of the goal-block defect cases and of the unreadable analyst recommendation.

### Changed

- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/atelier/test_workflow.py`, `tests/atelier/test_artifact.py`: a guard measures a repair attempt against the union of the paths its sealed steps declare, so a change outside that union or touching the `contextPaths` of any sealed step is `DIFF_OUTSIDE_PATHS` while a one-step attempt is unchanged, the rule is published in the runbook and its README, and T262 and T263 cover it.
- `skills/coding/pablo-atelier/scripts/atelier_goal.py`, `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/atelier/test_goal.py`, `tests/atelier/test_kernel.py`, `tests/atelier/test_pr_body.py`, `tests/atelier/test_state.py`, `tests/atelier/test_workflow.py`: the review-round findings of the goal-driven atelier are closed, so `verify` measures the committed range against every sealed step and the goal forbidden paths, a forbidden path that is an ancestor of a step path and a change to one at guard time are refused, the sealed steps must be numbered 1..N, the coverage question is decided again at `baselined` after a plan replacement and its second pass asks over the omitted evidence, `plan-dispatch` prints `GOAL_INVALID` for an unreadable goal, and the cases T196-T212 and the extended T174, T186, T204, T205 and T209 pin those rules.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_operation.py`: the fingerprint of a check hashes its `argv`, its `cwd` and the classified verdict, its status and its rejection code, and never a byte of its two streams, so two green measurements of one tree freeze the same evidence while a red check never equals a green one, and the mandatory commit of a run whose check prints a different line on every measurement executes once, with T254 and T255 covering it.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `tests/atelier/test_pr_body.py`, `tests/atelier/test_workflow.py`: the pull request body gains the pending blocking findings section, present only when the sealed gate blocks, between the review rounds and the repairs, inside a 2048-byte budget and out of the golden body of a clean gate, so the findings a spent repair budget sealed reach the body, with T233-T236 and the extended T65 covering it.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/atelier/test_escalation.py`, `tests/atelier/test_goal.py`, `tests/fixtures/pablo-atelier/escalation-analyst-uncertain-verified.json`, `tests/fixtures/pablo-atelier/escalation-analyst-uncertain-verified-new.json`, `tests/fixtures/pablo-atelier/escalation-analyst-allow-verified-new.json`, `tests/fixtures/pablo-atelier/escalation-analyst-uncertain-verified-repeat.json`, `tests/fixtures/pablo-atelier/escalation-analyst-plan-uncertain-verified.json`, `tests/fixtures/pablo-atelier/escalation-analyst-plan-uncertain-verified-new.json`, `tests/fixtures/pablo-atelier/coverage-analyst-uncertain-verified.json`, `tests/fixtures/pablo-atelier/coverage-analyst-uncertain-verified-new.json`: one bounded extra analyst round before a person is asked, so an answer that leaves the question open over settled evidence records `ANALYST_ROUND_PENDING` at the `analyst-round` stage with no `needsHuman` block, the next call of that scope is the round, and the park with `DECISION_PENDING` follows that round or an `Unverified` row at once, with T237-T244 covering it.
- `scripts/check_comment_policy.py`, `tests/checks/test_check_comment_policy.py`, `scripts/pre_push.sh`, `.github/workflows/ci.yml`, `AGENTS.md`, `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-code-review/scripts/report_parsers.py`, `skills/coding/pablo-code-review/scripts/review_render.py`: one deterministic comment-policy check over the skill scripts refuses every comment outside the shebang, the closed pragma set and an external URL, the nine justifying comment lines it refuses are deleted rather than reworded, and the three offline entry points name the check, with T245-T253 covering it.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/atelier/test_artifact.py`: the published contract states the desenlace of a spent repair budget and the `verify` that admits it, the ten sections of the pull request body with the pending blocking findings section and its 2 KiB budget, the one bounded extra analyst round before a person is asked, and the fingerprint that hashes the verdict and never the streams, with the realigned T57 pinning the needles.

## 2026-12-19

### Added

- `skills/coding/pablo-atelier/scripts/atelier_goal.py`, `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/atelier/test_goal.py`, `tests/atelier/test_kernel.py`, `tests/fixtures/pablo-atelier/goal-valid.md`, `tests/fixtures/pablo-atelier/goal-missing-block.md`, `tests/fixtures/pablo-atelier/goal-two-blocks.md`, `tests/fixtures/pablo-atelier/goal-no-prose.md`, `tests/fixtures/pablo-atelier/goal-bad-sc.md`, `tests/fixtures/pablo-atelier/goal-unsafe-path.md`, `tests/fixtures/pablo-atelier/goal-unknown-key.md`, `tests/fixtures/pablo-atelier/goal-over-size.md`: `goal.md` becomes the authority of a run, with `parse_goal` reading its closed `atelier-goal` projection into typed criteria and `plan-dispatch --goal FILE` printing the offline dispatch `code-planner` receives, so a defect is `GOAL_INVALID` and a step that leaves the goal area, its forbidden paths or its check is `TICKET_OUTSIDE_GOAL`, with T166, T167, T168, T169, T174 and T175 covering it.

### Changed

- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `tests/atelier/test_state.py`, `tests/atelier/test_configuration.py`, `tests/atelier/test_escalation.py`, `tests/atelier/test_operation.py`, `tests/atelier/test_run.py`, `tests/atelier/test_workflow.py`, `tests/atelier/test_pr_body.py`, `tests/fixtures/pablo-atelier/request-valid.json`, `tests/fixtures/pablo-atelier/request-schema-1.json`, `tests/fixtures/pablo-atelier/request-schema-2.json`, `tests/fixtures/pablo-atelier/request-hash-mismatch.json`, `tests/fixtures/pablo-atelier/request-duplicate-paths.json`, `tests/fixtures/pablo-atelier/request-empty-paths.json`, `tests/fixtures/pablo-atelier/request-unknown-key.json`, `tests/fixtures/pablo-atelier/coverage-response-allow.json`, `tests/fixtures/pablo-atelier/coverage-response-deny.json`, `tests/fixtures/pablo-atelier/coverage-response-uncertain.json`, `tests/fixtures/pablo-atelier/coverage-analyst-allow-verified.json`, `tests/fixtures/pablo-atelier/coverage-analyst-allow-unverified.json`, `tests/fixtures/pablo-atelier/coverage-analyst-deny.json`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`, `tests/fixtures/pablo-atelier/pr-body/body.md`, `tests/fixtures/pablo-atelier/pr-body/config.json`: the request is schema 2 only, with `approvedPlan` bound by `sha256` and `goalSha256` and a `steps` list, so schema 1 is `SCHEMA_UNSUPPORTED`, the run document drops `approval` for the goal text and a `coverageDecision`, the seat decides the coverage of the plan by the goal with a terminal close and a human escape at `--scope coverage`, one run drives every sealed step with `implement-start --step N` and one review round over the committed range, a repair manifest declares the steps it seals, and the pr-body plan section names every step, with T170 to T192 covering it.
- `agents/coding/code-planner/AGENT.md`, `agents/coding/code-planner/README.md`, `agents/general/planner/AGENT.md`, `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/README.md`: the planners emit closed `O<n>` options with a recommendation that the plan advances on instead of open `Q<n>` questions, the caller may replace an option before dispatching, and the implementer consumes the option as given.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/README.md`, `agents/coding/code-planner/README.md`, `docs/atelier-handoff.md`, `tests/atelier/test_artifact.py`: the published contract states one run is one approved plan along the chain task → `goal.md` → `plan-dispatch` → coverage → run → draft PR, the command table carries `init --goal`, `coverage-decide`, `implement-start --step N` and the coverage scopes, the options of a plan are consumed as given, the planner guide says a second step is a second dispatch, and T193, T194 and T195 pin the runbook against the parser.

## 2026-12-18

### Changed

- `tests/run_tests.sh`, `tests/test_install.sh`, `pytest.ini`, `tests/conftest.py`, `tests/support/`, `tests/checks/`, `tests/refactor/`, `tests/code_review/`, `tests/atelier/`, `tests/install/`, `tests/test_runner.py`, `tests/test_find_pi_session.py`, `.github/workflows/ci.yml`, `AGENTS.md`, `docs/conventions.md`, `skills/coding/pablo-atelier/README.md`, `tests/fixtures/pablo-atelier/workflow-repair-plan.md`, `tests/fixtures/pablo-atelier/workflow-report-done.md`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`, `tests/fixtures/pablo-atelier/pr-body/body.md`, `tests/fixtures/pablo-refactor/conventions.json`, `tests/fixtures/pablo-refactor/conventions-missing-fact.json`: the bash test runners give way to pytest modules per area, runnable in parallel and by subset, with the pwsh and node cases marked and skipped when the tool is missing, and CI, docs and fixtures point at the new suite.
- `skills/pi-tooling/decision-delegate/SKILL.md`: the skill picks the model by `decisionSeat`, documents the `bool` question with its single `probability` and two-sided floor, and states when the System One provider registers, that pi needs a restart after an environment change, and the latency to budget.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/fixtures/pablo-atelier/pr-body/body.md`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`, `tests/run_tests.sh`: the pr-body decision line renders the probability labels the receipt itself carries and prints `none` when it carries none, the pr-body ledger fixture and its golden body spell two-vote receipts, T154 pins the decision line, and an answer that scores neither vote is refused with `MODEL_OUTPUT_INVALID` in the words the skill and its README state.
- `docs/atelier-handoff.md`: the open list records D32 at step 1 of 4, the AC-16 and AC-17 rows join the table, and the seat's three-option defect leaves the list.
- `docs/atelier-handoff.md`: D32 leaves the open list and the AC-18 row joins the run table.
- `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: the projected state carries the metadata and the diff only, the questions travel once in the request and are recorded beside the state, and the fixed budget is the metadata alone, with T155 and the realigned projection cases covering it.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/run_tests.sh`: every operation and plan question is written from the facts the code measured — the action line, the branch, head and base, the guard checks through one formatter, the measured paths, the pull request body as one file of the projection diff — with no hash in the instructions or the metadata and no guard clause in the second pass, with T156, T157 and T158 covering it.
- `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/fixtures/pablo-atelier/pr-body/config.json`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`, `tests/run_tests.sh`: each question family has its own threshold, frozen at `init` under `config.thresholds` and recorded with its family in every decision receipt, the retired single name is refused, a configuration frozen before the families still reads its one threshold for all seven, and T159, T160 and T161 cover it.
- `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: the frozen byte budget bounds the question of every pass as well as the fixed metadata, so a question over the budget of its pass is `EVIDENCE_TOO_LARGE` before any cut and before any call, a frozen legacy threshold that is a boolean, a non-finite number or an integer no float holds is `STORE_INCONSISTENT`, and T162, T163, T164, T165 and the realigned T125, T126, T160 and T161 cover the question budget, the threshold family of the plan batch and of a delete, the guards both operation passes carry, and the threshold boundaries.

## 2026-12-17

### Changed

- `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/fixtures/pablo-atelier/decision-response-tie.json`, `tests/fixtures/pablo-atelier/escalation-pass-uncertain.json`, `tests/fixtures/pablo-atelier/projection-response-two-questions.json`, `tests/run_tests.sh`: the decision seat is asked `allow` and `deny` only and computes the abstention from the two votes and the frozen threshold, so a third criterion is refused with `DECISION_INVALID` before any call and T152, T153 and the realigned cases cover the two-option ballot.
- `.github/workflows/ci.yml`, `AGENTS.md`, `docs/conventions.md`, `docs/installation.md`, `scripts/check_overlap.py`, `scripts/audit_findings.py`, `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/run_tests.sh`: one environment set names the decision seat everywhere, `SYSTEMONE_BASE_URL`, `SYSTEMONE_MODEL` and `SYSTEMONE_API_KEY`, replacing `TOOLKIT_JUDGE_*` and `ATELIER_DECISION_` for the endpoint, key and model, and the CI variables and secret take the same names.
- `harness/pi-mini-extensions/systemone-models.ts`, `harness/pi-mini-extensions/README.md`: the extension registers one `systemone` provider from `SYSTEMONE_BASE_URL`, `SYSTEMONE_API_KEY`, `SYSTEMONE_MODEL` and the optional `SYSTEMONE_CONTEXT_WINDOW`, drops the `elephant-local` provider and its `ELEPHANT_BASE_URL`, and publishes `decisionSeat: true` on its model entry so a script finds the seat without reading the environment.
- `skills/coding/pablo-code-review/references/severity.md`: the codemode script takes the classifier whose catalog entry carries `decisionSeat: true` instead of the first entry of the list, so a round rated by a decision model asks the declared seat.
- `docs/atelier-handoff.md`: D31 step 7 leaves the open list and the remaining items are renumbered.
- `tests/fixtures/pablo-atelier/pr-body/body.md`, `tests/fixtures/pablo-atelier/pr-body/items.json`, `tests/fixtures/pablo-atelier/pr-body/ledger.json`, `tests/run_tests.sh`: the pr-body ledger fixture carries a delta round with its confirmation row, its golden body follows the sealed objective and hashes, and T151 measures a null or empty rangeBase against the approved base.

## 2026-12-16

### Added

- `harness/pi-mini-extensions/systemone-models.ts`, `harness/pi-mini-extensions/README.md`: a pi extension that registers a local and a remote System One decision server as classifier models.
- `scripts/check_report_contract.py`, `tests/fixtures/report-contract/`: a check that the report contract block of code-reviewer, code-qa and tests-reviewer is byte for byte identical.
- `skills/coding/pablo-code-review/scripts/review_severity.py`, `tests/run_tests.sh`: the label policy of the decision model rating, with its change and block floors, the tie rule and the abstention of a failed call.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_severity.py`, `tests/run_tests.sh`: a `severity` subcommand that writes the request a decision model rates, one question per finding with a state built under a byte budget.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_severity.py`, `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/severity/`: finalize reads `severity.json`, applies the severities the decision model decided before the merge and the convergence, records them as `ratings` in `items.json` and prints a one-line summary on stderr.
- `skills/coding/pablo-code-review/scripts/calibrate_severity.py`, `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/severity/calibration/`: a `sheet` command that samples findings of past rounds into a Markdown sheet to label without the agents' severities and writes the request a decision model rates, in the scale order and reversed.
- `skills/coding/pablo-code-review/scripts/calibrate_severity.py`, `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/severity/calibration/`: a `report` command that reads the labeled sheet and the model's answers and prints the agreement with the labels, the change and block floor sweeps, the suggested floors and the order sensitivity; `sheet` writes its rows ordered by question id so the order does not reveal the agents' severities.
- `skills/coding/pablo-code-review/references/severity.md`: how the coordinator rates severities with a classifier through one codemode script, the label rule, the failure modes and the calibration procedure.

### Changed

- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/severity.md`, `tests/run_tests.sh`: the rating by a decision model runs only when the user asks for it.
- `harness/README.md`: points to `pi-mini-extensions/`, whose extensions are copied into the agent's extensions directory by hand.
- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-planner/AGENT.md`, `agents/general/analyst/AGENT.md`, `agents/general/planner/AGENT.md`: a longer `timeoutMs` for the agents that ran out of time on long reviews.
- `agents/coding/tests-reviewer/AGENT.md`, `agents/coding/tests-reviewer/references/findings-examples.md`, `agents/coding/tests-reviewer/references/mutations.md`, `agents/coding/tests-reviewer/references/doctrine.md`, `tests/run_tests.sh`: the severity rubric keeps only a broken suite at BLOCK, rates a vacuous test HIGH and the test form findings LOW, and the references follow.
- `agents/coding/code-reviewer/AGENT.md`, `tests/run_tests.sh`: the gate line says a Naming clarity LOW carries the full label set of a non-NIT finding, and only the Consistency and Comments NITs carry just Section, Rule and Evidence.
- `agents/coding/code-reviewer/AGENT.md`: the report follows the shared contract with BLOCK to NIT, Open Questions, notes and a PASS, NEEDS WORK or BLOCK verdict.
- `agents/coding/code-qa/AGENT.md`, `agents/coding/code-qa/references/findings-examples.md`, `agents/coding/code-qa/references/bad-findings-examples.md`, `agents/coding/code-qa/references/prescriptions-examples.md`: the report follows the shared contract with the Evidence and Fix labels.
- `agents/coding/tests-reviewer/AGENT.md`, `agents/coding/tests-reviewer/references/findings-examples.md`, `agents/coding/tests-reviewer/references/doctrine.md`: the report follows the shared contract and cost-and-style findings are NIT.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`: one shared reader parses the three reports and checks the verdict rule.
- `skills/coding/pablo-code-review/scripts/review_model.py`, `skills/coding/pablo-code-review/scripts/review_render.py`: an item marked by two agents rises one tier and by three agents two tiers, capped at BLOCK, and the report names the severity it rose from.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/merge.md`: the docs describe convergence, the verdict rule, notes as FYI items and the single declined line.
- `AGENTS.md`, `scripts/pre_push.sh`, `.github/workflows/ci.yml`, `docs/conventions.md`, `docs/installation.md`: the report contract check joins the checks, the hook and CI, and the docs count seven offline checks.
- `agents/coding/README.md`: a MEDIUM, LOW or NIT finding never opens a fix dispatch.
- `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/reports/`, `tests/fixtures/pablo-code-review/pipeline/`: the tests and fixtures cover the shared contract, convergence and the verdict rule.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `tests/run_tests.sh`: the report and the findings file name the members a decision model moved under their item and add a Severity line with the counts of a rated round.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/merge.md`: the docs wire the optional severity rating into step 4 and describe the rated severity, the third judgment file and the calibration.
- `agents/coding/code-reviewer/AGENT.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/tests-reviewer/AGENT.md`, `skills/coding/pablo-code-review/scripts/review_severity.py`, `tests/run_tests.sh`: the severity Scale defines each level by the wrong result and the paths real use takes, not by the merge or by intent, and the decision model's instruction text follows it; the definitions are validated by structure, not by agreement data.
- `agents/coding/code-reviewer/AGENT.md`, `tests/run_tests.sh`: a naming finding is LOW, so the NIT bullet, the gate line, the Naming clarity row and its heading follow the Scale.
- `agents/coding/code-reviewer/AGENT.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/code-qa/references/findings-examples.md`, `agents/coding/code-qa/references/bad-findings-examples.md`, `agents/coding/code-qa/references/prescriptions-examples.md`, `tests/run_tests.sh`: a HIGH needs every input on a path real use takes, and the code-qa examples whose trigger is a particular value, state or timing are MEDIUM.
- `agents/coding/code-reviewer/AGENT.md`, `tests/run_tests.sh`: the Red Flags races and hidden shared state are rated by the Scale, and the row allows BLOCK, HIGH and MEDIUM.
- `docs/atelier-handoff.md`: a handoff records the atelier's state after the pr-body and review-contract work, the decisions and plans it left, and the defects and steps still open.
- `agents/coding/code-reviewer/AGENT.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/tests-reviewer/AGENT.md`: the Documentation-only caps fold into the unified Scale, whose NIT already rates a wrong document below every behavior finding.

### Fixed

- `tests/run_tests.sh`: the case T58 no longer asserts that the dated block describing pablo-atelier is the newest of the changelog, an order `check_changelog.py` already owns, so a block dated after it stops turning the case red.

## 2026-12-15

### Added

- `skills/coding/pablo-code-review/scripts/review_render.py`: a rendered diagram opens full screen in a zoom dialog with the wheel, drag, `+`, `-`, `reset`, keys, `Esc`, backdrop and `Close`, and returns focus to the `Zoom` button.
- `skills/coding/pablo-code-review/scripts/review_model.py`, `skills/coding/pablo-code-review/scripts/code_review.py`: `comments` writes the candidate comments of each item into `interpretation.template.json`, and every item with candidates must carry `existing_comment` or `no_match_reason`.
- `skills/coding/pablo-code-review/scripts/review_server.py`, `skills/coding/pablo-code-review/scripts/code_review.py`: the `serve` command opens the page of a pull request round on a detached loopback server that posts through `gh` what the user confirms, once, and writes `posted-<n>.json`.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the finding dialog holds an `Include suggestion` checkbox, unchecked by default, that appends the item's fix as a GitHub suggestion block to the draft of an item with a fix and an inline line, and refuses a suggestion block in a general comment or in the review body.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/scripts/code_review.py`: the `Review...` button opens a confirm dialog that lists every comment with its body and offers Comment, Approve and Request changes with an optional review body, and `Post review: <action>` posts one atomic review through `gh api ... pulls/<n>/reviews`.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`: a pure module projects a verified run's ledger into the body of its pull request behind a white list, with per-section byte budgets, explicit elision and sanitization before any cut.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`: the `pr-body` subcommand validates the document and the artifacts it links, refuses a stale or incomplete ledger, and writes the projected body inside the run directory without adding a receipt.
- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`: the runbook and the guide document the `pr-body` command, its sections, its budgets and the code of each refusal.
- `tests/run_tests.sh`, `tests/fixtures/pablo-atelier/pr-body/`: cases T61 to T76 pin the golden body, its repeatability without environment, its refusals, the model policy, the cuts, the elided lists, the redaction and the guards the projection leaves out, and T77 pins the open-pr body file inside the run directory.
- `skills/pi-tooling/decision-delegate/SKILL.md`: a skill states when and how to delegate a decision to a decision model, from the state and the questions to the probability floor that turns an answer into a label.

### Changed

- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/draft-comments.md`, `tests/run_tests.sh`: every checkbox of the page is drawn by the sheet (1.6rem, thick border, drawn tick, focus ring, legible dashed disabled state), the finding dialog trades its post box for an `Add to review` or `Remove from review` button that toggles the post state and closes the dialog, and ticking `Include suggestion` marks the item for posting.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the page uses 18px type with a `.85rem` floor, AA contrast in both themes and a fluid layout up to `90rem` that falls to one column under `40rem`.
- `skills/coding/pablo-code-review/scripts/review_model.py`, `skills/coding/pablo-code-review/scripts/review_render.py`: the interpretation schema is `pablo-code-review/interpretation/v2`, and a candidate is any inline comment on the item's path or a related path at any line plus every review and issue comment.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/interpretation.md`, `skills/coding/pablo-code-review/references/draft-comments.md`: the docs describe the page zoom, type and layout, the candidates, the per-item decision, schema v2 and that no match means no `+1`.
- `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/pipeline/acme-widget-pr12-r1.work/comments.json`, `tests/fixtures/pablo-code-review/pipeline/acme-widget-pr12-r1.work/interpretation.json`, `tests/fixtures/pablo-code-review/rounds/acme-widget-pr12-r2.work/interpretation.json`: the checks and fixtures cover the candidates, schema v2, the type scale, the layout, the zoom and the doc contract.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/scripts/code_review.py`, `tests/run_tests.sh`: render, page and postit make every item of a pull request target other than FYI postable with an empty field when it has no draft, tag rows already raised and replace the Copy button with `Post checked`.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/draft-comments.md`, `skills/coding/pablo-code-review/references/interpretation.md`: the docs name `serve`, the confirm click as the only authorization and `postit` as a dry run.
- `skills/coding/pablo-code-review/scripts/review_server.py`: the session records the posting as soon as `submit` answers 200, before it writes the reply, so a client that resets the connection cannot keep the session open.
- `skills/coding/pablo-code-review/scripts/code_review.py`: the detached server writes its own pid first and a crash ends `posted-<n>.json` as `failed` with an `error` text and a nonzero exit instead of leaving it at `serving`.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `comment_request` builds the body with `update` instead of the `|=` operator, which Python 3.8 lacks.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: the posted/v1 file has no interim pid 0 and carries `error` only on a crashed session.
- `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/serve-client.py`: the serve, post and page checks cover a reset client, a crashed server, the pid while serving, the body limits, the odd gh answers and the page guards.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_server.py`: the selection is `pablo-code-review/postit/v3` with `event` and `body`, `posted-<n>.json` is `pablo-code-review/posted/v2` with `review` and `attempts`, and a review GitHub refuses (HTTP 502) leaves the session open with the attempt recorded.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/draft-comments.md`: the docs describe `Include suggestion`, `Review...`, the action choice, the review body, the zero-comment rules, the GitHub limits and `Post review: <action>` as the only authorization.
- `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/gh/bin/gh`: the checks and the gh stub cover the suggestion, the review dialog, the one-call review, schema v3 and v2 and the doc contract.
- `README.md`, `AGENTS.md`, `skills/README.md`: the generated tables list `decision-delegate` and count it in its category.

### Fixed

- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `tests/run_tests.sh`: `serve` and `postit` refuse an inline comment whose lines are not inside one hunk of its file in the diff of the round, naming its id, before any `gh` call, and the page disables the box of such an item as `Post it <id> (not on a changed line)`, because GitHub refuses the whole review for one such comment.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `tests/run_tests.sh`: a suggestion fence is recognised whatever its case, with a trailing carriage return or an info string after `suggestion`, so a general comment or a review body cannot carry one.
- `scripts/check_overlap.py`, `scripts/audit_findings.py`, `tests/run_tests.sh`, `tests/fixtures/overlap/low.json`, `docs/conventions.md`: a verdict whose maximum probability falls below 0.5 reads as the conservative label, `high` for the overlap check and `uncertain` for the findings audit, and an exact tie keeps reading the same way, with a case pinning the floor on the overlap check and the audit case over a maximum of 0.3.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `tests/run_tests.sh`: the credential and residue patterns anchor to a token boundary with a secret-shaped body and the residue list derives from the credential shapes, so an ordinary word stays whole and the key, password and email forms are still refused, with the cases T77 and T80 to T85 pinning the boundary, the non-bytes body, the exact 48 KiB limit, the elision literals, the redaction of the three shapes, the rejected receipt after the advancing one and the inline Markdown escapes.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: the open-pr body path resolves absolute the way `pr-body` reports it, the open-pr guard verifies the body bytes against the projection and fails the body check with `WORKSPACE_MISMATCH`, `effect_open_pr` publishes the bytes the guard verified instead of re-reading the path, and a sealed open-pr without a `bodyFile` is refused with `TICKET_INVALID`, with the cases T78, T79 and T86.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: the baseline and the final verification project the advancing receipt, the decisions section projects only the seat commands, the section budgets are an immutable table pinned by their literals, a section title over its budget is cut with the elision mark, the residue refusal names the class, a nested body path is written atomically, and the cases T68 and T69 pin the projection rules and the ledger invariants.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/run_tests.sh`, `tests/fixtures/pablo-atelier/pr-body`: the open-pr body file resolves inside the run directory for `pr-body`, the parser, the guard and `gh pr create`, the guards section leaves the open-pr authorization out, the objective check and the repairs project the advancing receipt, `cut_section` keeps the final item, a sealed request without `step` renders, and the cases T70 to T77 split and strengthen what they pin.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: `pr-body` replaces a stale body atomically so a ledger change after it no longer blocks `open-pr`, the open-pr guard reports the code of the body refusal and verifies the projection under a new passed detail, a hyphen is a credential boundary while the email shape is one constant, and the cases T87 to T91 pin the recovery, the rewritten publish, the store refusal, the hyphen-preceded credentials and every credential shape, with T63 and T77 realigned.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: the open-pr parser and `pr-body` refuse a body file that names a run store file, `verify_pr_body` refuses a body over the projection limit with `EVIDENCE_TOO_LARGE` so the open-pr guard reports that code, the runbook separates the replaced stale body from the guard's `WORKSPACE_MISMATCH` and lists `EVIDENCE_TOO_LARGE` among the guard codes, the pr-body write path drops the stale-body refusal T63 had pinned, and the cases T92 to T95 pin the store refusal, the parser refusal and the size limit while T88 keys its tamper to the guard's own remote read.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: the open-pr parser and `pr-body` refuse a body file under the sealed `review/` tree as well as a root store file, the projection size refusal is built once for `build_pr_body` and `verify_pr_body`, and the cases T91, T92, T93 and T94 pin the sealed tree, the credential and residue thresholds from below, the underscore boundary and the non-bytes guard ahead of the size check.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: one validator refuses an open-pr body file whose leading segment is a run store file or whose name ends in no file name, so `pr-body`, the open-pr parser, its guard and its effect refuse `run.lock/x`, `run.json/x` and `.` before any read or write, the size refusal drops its predicate name, the runbook lists `TOOL_REFUSED` among the body-check codes, and the cases T96 to T98 pin the path-under-store, run-directory and hyphen-preceded-residue refusals while the operation cases build their push and open-pr pair once.
- `tests/run_tests.sh`: the cases T99 and T100 pin the `TOOL_REFUSED` code `open_pr_body_path` returns for a body file under a run store path and the matching guard entry and effect refusal, with no production change.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: a repair manifest declares the blocking findings it resolves in `resolvedFindings`, a blocking round seals the findings it leaves in the review record, and `repair-start` refuses before dispatch a manifest that does not name exactly them, with the cases T128 to T132.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/fixtures/pablo-atelier/workflow-items-production.json`, `tests/fixtures/pablo-atelier/workflow-items-noid.json`, `tests/run_tests.sh`: a blocking finding seals the display location findings.md shows, an item without a non-empty string id is refused at `review-record` instead of sealing an empty identity, one kernel helper spells the identity `r<round>:<id>`, the runbook names `TICKET_OUTSIDE_GOAL` for a widened repair and `resolvedFindings` on both `repair-start` rows, and the cases T133 and T135 to T140 with the extended T128 and T36 pin every guard of the sealed finding contract.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/run_tests.sh`: a repair manifest that both widens the approved area and leaves a blocking finding undeclared is refused for the widening with the paths that left it, a sealed finding row whose round is not positive is skipped as unusable, the item location renders through one sibling helper with the same text, the cases T135 and T139 pin the non-object item, the empty id, the non-object row and the non-positive round, the new case T141 pins the refusal order, and the entry above names the cases T133 and T135 to T140 that exist.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/run_tests.sh`: `init` refuses a run request that declares `resolvedFindings`, an empty array included, with `TICKET_INVALID` before any document is sealed, the runbook's `init` section and the README row name that refusal, `finding_identities` states the filter it applies, and the cases T27, T128, T133, T135 and T138 pin the undeclared `round` and `id` of a declared finding, the empty declaration at `init`, the empty path of a location, the boolean round of a sealed review and the init refusal, with the module-attribute assertion dropped.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-code-review/SKILL.md`, `tests/fixtures/pablo-atelier`, `tests/run_tests.sh`: a review round after a repair seals only the delta `<previous head>..<head>` and writes the findings it must confirm at `<outDir>/confirm-r<k>.json`, `items.json` gains the closed `confirmations` rows that gate the round and carry an open finding into the next repair, `prepare --confirm`, `finalize` and `findings` carry them through the review skill, and the cases T142 to T147 with the three review-skill ones pin the delta range, the confirmations and their refusals.
- `skills/coding/pablo-atelier/scripts/atelier_pr_body.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: `pr-body` measures the sealed objective against the range its `rangeBase` and head spell so a repaired run projects its body, a round after a repair whose blocking round left no finding rows reads the whole approved range, the confirmation refusals of `review-record`, `prepare --confirm` and `finalize` and the repaired-run walk through `verify` and `pr-body` are pinned by the cases T148 to T153, and the runbook and the changelog name both contracts.
- `tests/run_tests.sh`: the case T151 pins the null and empty `rangeBase` of the sealed review, whose objective still measures against the approved base in `pr-body` and whose empty prefix is refused with `STORE_INCONSISTENT`, with no production change.

## 2026-12-14

### Added

- `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/scripts/atelier_machine.py`: `pablo-atelier` drives one approved plan step through a closed run document, from the approved baseline to a draft pull request, with objective guards, a probability-decided seat and a closed operation contract.
- `tests/fixtures/pablo-atelier/`, `tests/run_tests.sh`: the fixtures and the cases of the ten seams of `pablo-atelier` prove the closed vocabulary, the objective guards, the projection, the replay, the escalation and the published artifact without network access.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/run_tests.sh`: `init` freezes the default decision configuration when the environment sets only the account variables, with the cases that prove the account-variable and model-only forms.
- `scripts/check_changelog.py`, `tests/run_tests.sh`: `check_changelog.py --base` reads recorded paths only from entry path prefixes, lets a recorded directory cover changes beneath it, and proves the unresolvable-base refusal.
- `docs/conventions.md`, `CHANGELOG.md`: the checks table carries a row for `check_changelog.py --base REF` and the pre-push paragraph states that the range mode is manual, since no hook and no CI job passes the flag.

### Changed

- `AGENTS.md`, `README.md`, `skills/README.md`: the generated tables list `pablo-atelier` and count it in its category.
- `harness/PROMPT.md`, `harness/PROMPT.es.md`: an approved run's plan may be approved by the run's decision seat as well as by the user, so the exemption stops requiring a human signature it could not verify.
- `skills/coding/pablo-atelier/scripts/atelier_decision.py`, `skills/coding/pablo-atelier/SKILL.md`, `skills/coding/pablo-atelier/README.md`, `tests/run_tests.sh`: the decision seat carries a default for the threshold and the two state budgets, so a fresh clone runs unconfigured; the base URL, the key and the model keep no default.
- `agents/coding/code-reviewer/AGENT.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/tests-reviewer/AGENT.md`: a finding whose only subject is the prose of a document or a comment, or how a test pins that prose, is capped at the low tiers, so a gate that blocks on the middle tier measures behaviour and not documentation.

### Fixed

- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/run_tests.sh`: the review gate names the sealed objective instead of the sealed round, so the round 1 work directory of a repaired range is recorded against the sealed review.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/run_tests.sh`: `init` always freezes the four decision values, so a run that declares a question or an operation is never born without its configuration, and the cases pin the empty environment, each account operand alone, the split baseline and the two families of `check_changelog` problems in one invocation.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/run_tests.sh`: `init` stops with `DECISION_INVALID` when the threshold is present with a value it cannot read, empty or unparsable, instead of freezing the `0.70` default silently, and an empty timeout or byte budget keeps the refusal of the validator that owns it, with one case over the four numeric names and an unparsable threshold.
- `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: the runbook states that `init` freezes the four numeric decision values with the code defaults when the environment names none and keeps the three account names required before a decision command, with a case per numeric name for a non-finite value and a case that pins the one variable an unreadable value is refused by.
- `tests/run_tests.sh`: `atelier artifact T57` compares its required needles against the runbook with runs of whitespace collapsed on both sides, so a needle pins a phrase and a re-wrap of a sentence no longer reddens the case.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/run_tests.sh`: the ticket-check entry of a guard receipt records the exit code of the approved check and a bounded tail of the output it printed, so the run document says what the check printed and not only that it finished.
- `skills/coding/pablo-atelier/scripts/atelier_kernel.py`, `tests/run_tests.sh`: the ticket-check entry keeps one labelled tail per stream, so a verdict a check prints on stdout after its progress lines on stderr is no longer dropped, with the cases that drive the two tail bounds, the blank-line filter and the empty tail.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: a second pass whose projection cannot grow moves the escalation to the analyst instead of leaving it wedged at `pass-2`, with no call paid, and the runbook states it, with the cases that drive the refused advance to a verified allow, a denial and an unverified row.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `skills/coding/pablo-atelier/SKILL.md`, `tests/run_tests.sh`: a second pass whose projection cannot be built under the frozen budget moves the escalation to the analyst with the code that projection carries, with no call paid, and the runbook names both causes of that refusal, with the cases that drive an operation and a plan batch to the analyst.
- `skills/coding/pablo-atelier/scripts/atelier_machine.py`, `tests/run_tests.sh`: the first pass of the plan batch that the frozen budget cannot hold is refused with the code the projection carries and pays no call, with the case that drives it and the docstring that names both causes of a refused second pass.

## 2026-12-13

### Changed

- `harness/PROMPT.md`, `harness/PROMPT.es.md`: an approved plan authorizes the edits its steps make inside the recorded `allowedPaths`, and leaves the irreversible operations to the run's decision seat under its guards, with global package uninstallation kept for explicit human authorization.

## 2026-12-12

### Changed

- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/scripts/code_review.py`, `tests/run_tests.sh`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `skills/coding/pablo-code-review/references/draft-comments.md`: the explanation of a finding opens in a modal dialog whose draft is editable, and the selection declares `edited` for every comment on the schema `pablo-code-review/postit/v2`.

## 2026-12-11

### Added

- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: the `postit` command holds a `--selection` file to the round, the head and the target, prints the posting plan and posts nothing.

### Changed

- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/pipeline/expected-report.md`, `tests/fixtures/pablo-code-review/pipeline/expected-report-all.md`: the published report lists its items in the Convergent, Code-review, Code-QA and Test-review sections while the mechanical report keeps its single table.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: the html loads normalize.css, typebase.css and purecss@3.1.0/build/pure-min.css from jsdelivr under a style layer of its own, gives every row of the findings tables its `Post it` box, disabled when the item is not postable, and adds a floating `Copy checked comments` button that copies the ticked items to the clipboard and shows the same JSON in a read-only field when the copy fails.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/README.md`: the html paints the severity as a chip in its own color, gives each group of findings its count beside the heading, wraps each explanation in a block whose left border carries the color of its severity, colors the diff fragment by its marker, shows the verdict and its counts as chips, and adds print styles that drop the bar and keep a finding whole.
- `skills/coding/pablo-code-review/scripts/review_render.py`, `skills/coding/pablo-code-review/references/draft-comments.md`: `render` counts the widened hedge vocabulary the reference lists, `could`, `would` and `should` stay out of it, and a repeated opening is a defect of the draft.
- `skills/coding/pablo-code-review/references/draft-comments.md`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: `LOW`, `NIT`, `GAP` and `QUESTION` admit a draft, and every finding with a draft and no comment already raised is postable, on its first location or as a general comment on the pull request.

## 2026-12-08

### Changed

- `README.md`, `agents/README.md`, `agents/coding/README.md`, `skills/README.md`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: the round dispatches three agents, `code-reviewer`, `code-qa` and `tests-reviewer`, the flow draws three read-only passes and the flowchart numbers every box in the flow order.
- `agents/coding/code-reviewer/AGENT.md`: six structural criteria join the checklist at Minor, duplication inside the change, feature envy, invariants enforced by callers, exposed mutable state, a query and a mutator mixed, and null as domain absence.
- `skills/coding/pablo-code-review/references/merge.md`, `skills/coding/pablo-code-review/SKILL.md`: the verdict rule names the `UNSOUND` gate beside `NEEDS CLARIFICATION`, and the record examples name `tr.F1`, a key the round still produces.

### Removed

- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/report_parsers.py`, `skills/coding/pablo-code-review/scripts/review_model.py`, `skills/coding/pablo-code-review/scripts/review_render.py`, `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/pipeline-four/`, `tests/fixtures/pablo-code-review/diffs/`, `tests/fixtures/pablo-code-review/reports/refactor-planner/`, `README.md`, `agents/README.md`, `agents/coding/README.md`, `skills/README.md`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: `refactor-planner` leaves the review round, with its detect dispatch, its `--references` argument, its parser for `RF-n` candidates, its severity slot and its line of the report, while the fixtures of the round fold into the three-agent set.

## 2026-12-07

### Added

- `agents/coding/tests-reviewer/AGENT.md`, `agents/coding/tests-reviewer/references/mutations.md`, `agents/coding/tests-reviewer/references/doctrine.md`, `agents/coding/tests-reviewer/references/suite.md`, `agents/coding/tests-reviewer/references/findings-examples.md`: a read-only review of the tests a diff adds or modifies, which names the mutation that turns each test red and runs the project's suite without writing anything.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/report_parsers.py`, `skills/coding/pablo-code-review/scripts/review_model.py`, `skills/coding/pablo-code-review/scripts/review_render.py`, `tests/fixtures/pablo-code-review/`, `tests/run_tests.sh`: `tests-reviewer` joins the round as a reporting agent, with its dispatch, its parser, its validated draft and the rows it contributes to the findings and the published report.

### Changed

- `skills/general/writing-agents/SKILL.md`: `inheritSkills` is described as an inheritance whose `false` is a narrowing that also drops a per-call `skills` filter, and `maxTurns` stops being read as a budget.
- `agents/general/builder/AGENT.md`, `agents/general/worker/AGENT.md`: the `mcp__*` wildcard returns to the tool list and both bodies state how the MCP servers are reached.
- `agents/general/planner/AGENT.md`: skills are inherited again, a skill name is admitted as a lens, and the body says what the inheritance covers.
- `agents/coding/code-planner/AGENT.md`, `agents/general/planner/AGENT.md`: the discarded-run line names the timeout instead of a turn limit the frontmatter no longer sets.
- `AGENTS.md`: the portability rule forbids the absolute path that depends on a machine or an account, and admits the fixed POSIX constant a published contract has to name.
- `agents/general/planner/AGENT.md`, `agents/coding/code-planner/AGENT.md`, `agents/research/web-scout/AGENT.md`, `docs/conventions.md`: the fail-closed case a lens causes has one name, `LENS_CONFLICT`, apart from the `LENS_MISSING` of an absent lens.
- `agents/coding/code-reviewer/AGENT.md`: the "Test suite broken" Red Flag leaves with its checklist row, and G1 keeps dropping every test-code candidate but secrets and names `tests-reviewer` for the strength of the tests themselves.
- `agents/coding/code-qa/AGENT.md`, `agents/coding/code-qa/references/lenses.md`, `agents/coding/code-qa/references/findings-examples.md`: the refusal to judge a test suite names `tests-reviewer` as the lane that judges the tests a diff adds or modifies.
- `agents/coding/README.md`, `agents/README.md`, `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: the round dispatches four agents, the loop draws three read-only passes and the flowchart numbers every box in the flow order.

### Fixed

- `tests/run_tests.sh`: the details pattern drops the stray backslash that made `grep` warn twice on every run.

### Removed

- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-planner/AGENT.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/code-reviewer/AGENT.md`, `agents/coding/refactor-planner/AGENT.md`, `agents/general/analyst/AGENT.md`, `agents/general/builder/AGENT.md`, `agents/general/planner/AGENT.md`, `agents/general/worker/AGENT.md`, `agents/research/scout/AGENT.md`, `agents/research/web-scout/AGENT.md`: `maxTurns` leaves every frontmatter, because an exhausted turn limit fails the run instead of truncating it and `timeoutMs` is the wall a long job needs.

## 2026-12-05

### Added

- `scripts/audit_findings.py`: every finding of an audit report is judged against the artifact it audits and its verdict is the highest probability among valid, invalid and uncertain.
- `tests/fixtures/findings/`, `tests/run_tests.sh`: the accepted verdict, the exact tie, the missing answer, the state that carries the audited artifact and the report with no findings each have their case.

### Fixed

- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/README.md`: the README stops promising a `- None` line the contract forbids.
- `agents/coding/code-planner/AGENT.md`: the composition rule cites `pablo-coding-style` with its Algebraic Data Types exception instead of restating it, and `inheritSkills` says what it inherits.
- `agents/coding/code-qa/AGENT.md`: skills are no longer inherited, and the bash whitelist admits the single redirect that writes the validated draft.
- `agents/coding/code-reviewer/AGENT.md`: `codemode` leaves the tool list, the `-C <path>` form is admitted, and the code-2 path prints the `DIFF_UNAVAILABLE` token instead of leaving the caller to infer a status.
- `agents/coding/refactor-planner/AGENT.md`, `agents/coding/refactor-planner/README.md`, `agents/coding/refactor-planner/references/detection.md`: the fallback for the reference directory names no machine path, the README lists the JavaScript and Python cues files, and the contents index matches its headings.
- `agents/general/analyst/AGENT.md`: a lens that contradicts the whitelist ends the run with the `LENS_CONFLICT` line.
- `agents/general/builder/AGENT.md`: the read-only rule covers the MCP servers, and the report prints a verified line, a timed-out result and its headings verbatim.
- `agents/general/planner/AGENT.md`: the delivered plan prints a `COMPLETED` or `PARTIAL` status, and the timeout is named as the hard cut.
- `agents/general/worker/AGENT.md`: the body states how a deferred MCP server stays reachable, `inheritSkills` is documented, and the fail-closed adds the `LENS_CONFLICT` line.
- `agents/research/scout/AGENT.md`: `thinking` is quoted so YAML does not read it as a boolean, a forbidden demand ends with the `ERROR` status, and the timeout is set.
- `agents/research/web-scout/AGENT.md`: the output prints a status for a complete pass and for a partial one, the description names what the agent refuses, the fail-closed names a lens that asks for a tool outside the whitelist, and the timeout is set.
- `skills/coding/pablo-code-review/SKILL.md`: the report and step 9 bullets are split by subject and the rule for a dispatch with no validated draft is stated once.
- `skills/coding/pablo-coding-style/SKILL.md`, `skills/coding/pablo-coding-style/references/gof/mechanics.md`, `skills/coding/pablo-coding-style/references/gof/scala.md`: "principal" replaces "principle", the duplicated comment rule becomes a pointer, and the padding adverbs are gone.
- `skills/coding/pablo-refactor/SKILL.md`: the parenthetical replaces the em dashes and the rule that keeps the plan out of a file is stated once.
- `skills/general/pablo-goal-discovery/SKILL.md`: the provenance note and the meta remarks leave the body and the closing rule keeps its marker without the aside.
- `skills/general/writing-agent-skills/SKILL.md`: the quoted-value rule names the block-scalar exception, the relative-path rule is stated once, and the source section with its external link is gone.
- `skills/general/writing-agents/SKILL.md`: the rule forbids a `model` value tied to one account instead of forbidding the field outright.
- `skills/pi-tooling/find-pi-session/SKILL.md`: the artifacts directory is described as the script builds it, with the extension replaced by `.files`.
- `skills/writing/pablo-humanize-text/SKILL.md`, `skills/writing/pablo-humanize-text/SKILL.es.md`: the negative case uses the `[DO NOT]` form and the meta sentence leaves the English copy and its mirror.

## 2026-12-04

### Added

- `skills/coding/pablo-code-review/scripts/review_render.py`: the report writes the diff fragment under each item title and the suggested fix under its example.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `render --show` widens the report to the severities it names.
- `tests/fixtures/pablo-code-review/pipeline/expected-report-all.md`: the widened report of the pipeline round is pinned.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `render --add` brings a tier into a report already delivered and writes the added part in `<slug>-r<k>-added.md`.
- `tests/run_tests.sh`: the node name, the node budget and the added part each have their case.
- `skills/general/writing-agent-skills/SKILL.md`: three rules cover the quoted value, the folded description and the YAML parse before delivery.
- `tests/fixtures/yaml-bad/`: a skill whose plain `summary` carries `": "` proves the frontmatter gate fails when it should.
- `skills/coding/pablo-code-review/scripts/review_render.py`: `render` writes the HTML companion `<slug>-r<k>.html` with every tier, rendered in the browser by `marked` and `mermaid` pinned on jsdelivr with integrity hashes, collapsible by section, with the finding ids linked to their explanation.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the HTML companion highlights its code blocks with `highlight.js` pinned on jsdelivr with integrity hashes, with the Scala, Groovy and properties grammars and a light and a dark theme, and leaves a block plain when the highlighter or the language is missing.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the FYI items are listed apart in a table and a divider separates the findings of the Explanation.
- `skills/coding/pablo-code-review/scripts/review_render.py`: a location shows the short file name and links to the file at the reviewed head.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `prepare` stores the `web_base` of a range target, read from the `origin` remote, in the manifest.
- `tests/run_tests.sh`: the divider, the FYI table, the HTML companion, the highlighting, the fence languages, the linked locations and `web_base` each have their case.

### Changed

- `skills/coding/pablo-code-review/scripts/review_render.py`: the item list leaves the report header and travels in `<slug>-r<k>.items.json`, the round document the next round reads.
- `skills/coding/pablo-code-review/scripts/review_render.py`: a node shows the file name, keeping the directory only on a collision, and no node outgrows the width the diagram draws.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the explanation is the synthesis the judgment writes, and the fields of each agent stay in the mechanical report.
- `skills/coding/pablo-code-review/scripts/review_model.py`: the front matter keeps the round head and the prior rows; the item list moved to the round document.
- `skills/coding/pablo-code-review/SKILL.md`: step 9 names `--add` and the round document, and the file lists carry the two new siblings.
- `skills/coding/pablo-code-review/references/interpretation.md`: the explanation is written as a synthesis and the node text follows the diagram width.
- `skills/coding/pablo-code-review/README.md`: the report table and the tier paragraph name the round document and the added part.
- `tests/run_tests.sh`: the hand-written rounds write their round document, and the goldens carry no item list in the header.
- `skills/coding/pablo-code-review/SKILL.md`: posting the drafts needs the user's express authorization for that round, instead of being forbidden outright.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the flowchart runs top to bottom.
- `skills/coding/pablo-code-review/scripts/review_render.py`: one tier is shown by default, BLOCK with HIGH and GAP first, and the tiers left out are named at the end.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the front matter and the counts line carry the whole round whatever tier is shown.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`: a GAP item carries the draft that asks for its test.
- `skills/coding/pablo-code-review/scripts/review_model.py`: the interpretation template carries a `fix` for every item.
- `skills/coding/pablo-code-review/SKILL.md`: step 9 and the judgment table cover the tiers, the fragment, the fix and the closing list.
- `skills/coding/pablo-code-review/references/interpretation.md`: the `fix` rule, the derived fragment and the top-to-bottom chart are written down.
- `skills/coding/pablo-code-review/references/draft-comments.md`: GAP leaves the null rule and joins the question tone.
- `skills/coding/pablo-code-review/README.md`: the published report names its tiers and what one round carries.
- `tests/run_tests.sh`: the tier ladder, the fragment, the fix, the GAP draft and `--show` each have their case.
- `tests/fixtures/pablo-code-review/`: the pipeline and rounds fixtures carry the `fix` key and the GAP drafts.
- `skills/general/writing-agents/SKILL.md`: the frontmatter section and the checklist carry the quoting rule.
- `scripts/check_repo.py`: the frontmatter block goes through a real YAML parser before any field is extracted, and pyyaml is required by the check.
- `.github/workflows/ci.yml`: both jobs install pyyaml before the checks run.
- `tests/run_tests.sh`: one case pins the frontmatter gate on a file a regex reader accepts.
- `scripts/install.sh`: the executable bit is committed, so the script runs directly as well as through `sh`.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the report opens with the `# Verdict:` heading and a subtitle that links the HTML companion, and the review target moves into the list under them.
- `skills/coding/pablo-code-review/scripts/review_render.py`: every code fence of the report declares a language: a fragment uses the suffix of its file and `text` when it has none, and a bare opening fence of a `fix`, an `example` or a `draft` is written as `text` instead of rejected.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `render` writes the HTML companion from the report with every tier and prints its path.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: the HTML companion, the verdict-first header, the linked locations, the highlighting with its offline fallback and the declared fence language are described.
- `skills/coding/pablo-code-review/references/interpretation.md`: the `fix` block opens with its language as a best effort and a missing one becomes `text`.
- `tests/fixtures/pablo-code-review/pipeline/`, `tests/fixtures/pablo-code-review/rounds/r1-template.md`: the goldens carry the verdict-first header, the linked short locations, the FYI table and the dividers.

### Fixed

- `skills/coding/pablo-code-review/scripts/review_render.py`: a quoted `diff --git` header is read through the same decoder the manifest uses, so its items get their fragment.
- `skills/coding/pablo-code-review/scripts/review_render.py`: a byte outside UTF-8 in a fragment reaches the report as U+FFFD, so the next round can read the previous report.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the fragment is fenced with a marker longer than any backtick run it holds, so a fence inside the fragment no longer closes its own block.
- `skills/coding/pablo-code-review/scripts/review_render.py`: a file header the diff grammar does not read resets the paths, so the lines after it stay out of the file before it.
- `skills/coding/pablo-code-review/scripts/review_render.py`: the draft shape and the fix shape share one fence predicate.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `wanted_tiers` names the flag parser, one letter away from the tier set it feeds.
- `skills/coding/pablo-code-review/README.md`: the tier paragraph wraps at the file's width.
- `skills/general/writing-agents/SKILL.md`: the `summary` value is quoted, so the frontmatter parses and the skill loads.
- `tests/run_tests.sh`: the runner resolves the physical temporary directory and trims the padding of `wc -l`, so the cases that compare paths and counts pass on macOS.

## 2026-12-03

### Added

- `tests/fixtures/pablo-code-review/reports/code-reviewer/`: nine invalid reports pin one broken rule each and two valid ones pin the `repo check` row and a tab-continued bullet.
- `tests/run_tests.sh`: four cases cover the code-planner contract, its reference links and the slots of the step line the executor reads.

### Changed

- `agents/coding/refactor-planner/references/detection-examples.md`: a worked example in a language read with the generic cues shows the role tokens a reader instantiates before grepping.
- `agents/coding/refactor-planner/references/detection.md`, `skills/coding/pablo-refactor/SKILL.md`: the detection block is this run's result and not a function of the seal, so a caller that needs the same rows keeps the sealed block instead of re-running detection.
- `agents/coding/refactor-planner/AGENT.md`: a step may introduce a symbol or a module that carries logic already present, and never a public surface a consumer outside the module can reach for the first time.
- `agents/coding/code-qa/AGENT.md`: the description claims a change's integration coverage and sends a question about a suite's own strength to code-reviewer.
- `agents/coding/code-qa/AGENT.md`: the worked examples are read before the lenses form a finding, not after.
- `agents/coding/code-qa/AGENT.md`: a finding header that would wrap is shortened rather than continued, because the parser reads physical lines.
- `agents/coding/code-qa/AGENT.md`: the location and coverage grammars state the path characters, the line floor, the single `(other changed paths)` line and the one closing mark the parser accepts.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `tests/run_tests.sh`: `prepare` names on stderr the out-dir it fell back to before it builds the round, so a round is never written into a directory the caller cannot see.
- `agents/coding/code-qa/AGENT.md`: the bibliography moves to `references/lenses.md` and a single pointer line stays.
- `agents/coding/code-qa/references/lenses.md`: the reference carries the sources at its end and its provenance sentence points to that file.
- `agents/coding/code-qa/AGENT.md`: the hard limits rule `codemode` to batching the calls the prompt admits, never a command the bash whitelist excludes.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`: the dispatch forbids a per-call override because the frontmatter is what the round measures, the saved draft is the file the `validate:` line names and never a wrapped final message, and the guide names the one file per round a later reader opens.
- `skills/coding/pablo-code-review/scripts/review_model.py`, `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/references/merge.md`: a code-qa report that closed with `NEEDS CLARIFICATION` gates the merged verdict to `NEEDS WORK`, and the merge guide states that gate, the missing `MEDIUM` producer and the unread `Tag` field.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `collect` reads each agent's validated draft from the round's scratch directory and writes every coverage line and each agent's residual risk into `records.json`.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`: a code-qa report keeps its coverage and residual risk on `Parsed`, and the handed-in diff rule is one function that takes the expected source.
- `skills/coding/pablo-code-review/SKILL.md`: the collect step names the scratch draft as the text it decides with and the coverage and residual risk it keeps.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`, `skills/coding/pablo-code-review/scripts/code_review.py`, `tests/run_tests.sh`, `tests/fixtures/pablo-code-review/reports/code-reviewer/`: the code-reviewer parser checks the two Coverage tables, the tier and the tag a section carries, the order within a tier, a Minor's fix, the declared `derived:` source and the exact headings, and collect warns on a finding that cites a line outside every hunk.
- `agents/coding/code-reviewer/AGENT.md`, `tests/run_tests.sh`: the prompt drops the `## Review communication` section, whose rules already live in Process and Hard limits, and the parity test cuts the checklist at `## Final verification pass`.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`: one code-qa parse pass collects every violation it meets and raises them together, with the first kept on `line` and `message`.
- `tests/fixtures/pablo-code-review/reports/code-qa/`, `tests/run_tests.sh`: three fixtures pin the label order, the consecutive numbering and the single `diff:` line, and one draft with three violations must report all three.
- `agents/coding/code-qa/AGENT.md`: the description sends a bare review request with no behavior angle to code-reviewer.
- `agents/coding/code-qa/AGENT.md`: the build-metadata rule carries no snapshot exception, so a snapshot mismatch is never a finding here.
- `agents/coding/code-qa/references/prescriptions-examples.md`: the reference keeps one example per prescription branch and drops the gating and the branch definitions the prompt states.
- `agents/coding/code-qa/AGENT.md`: the findings section keeps the pointer to the worked examples and drops the sentence that file already carries.
- `agents/coding/code-reviewer/AGENT.md`: the prompt scopes the example reading to the languages the diff has, states the draft write inside the bash whitelist, restates the snapshot rule as the only statement of it, re-scopes the functionality item, and drops the duplicated, meta and third-person rules.
- `agents/coding/code-reviewer/AGENT.md`: the frontmatter drops `disallowedTools` and sets `inheritSkills: false`, since no rule comes from an inherited skill.
- `agents/coding/code-qa/AGENT.md`: the report contract states the label order, the consecutive numbering and the single `diff:` line the parser enforces, and exit 2 names an unreadable draft.
- `agents/coding/code-qa/AGENT.md`: the prompt drops the meta-rules and the em-dashes that changed no decision, merges the two style bullets, and names `systemPromptMode: replace`.
- `agents/coding/code-planner/AGENT.md`: the description names the two lanes the agent refuses, a restructure that keeps behavior and a step that is already planned.
- `agents/coding/code-planner/AGENT.md`: the body cites the coding-style skill instead of restating its pipeline, compresses the test rules to the ones a run cannot defer, enumerates the five blocks once, and drops the meta-rules that changed no decision.
- `agents/coding/code-planner/AGENT.md`: the contract names the `conventions` block, the `depends on:` semantics, the `mode: tdd` line the coordinator adds, numbered acceptance criteria, the reader of each block and a `DISCARDED` status, and the test seam says architecture assertion.
- `agents/coding/code-planner/references/design-signals.md`: the reference keeps the A1-A4 calibration and drops the seam and deep-module sections the prompt already states.
- `agents/coding/code-planner/references/test-planning.md`: the reference drops the paragraphs the prompt states and the reporting rule that belongs to execution, and keeps the boundary calibration and the anti-patterns.
- `agents/coding/code-planner/README.md`: the guide puts the acceptance scenarios and the test lines in `TECHNICAL`, carries the `|none` sentinels, states the precedence over a structural plan and names the mechanical edit it does not plan.
- `agents/coding/README.md`: the category stops attributing a `STOP-1` to the executor for a plan that overlaps another, points the precedence at the two guides, and routes a mechanical edit to neither planner.
- `README.md`: the start guide routes a behavior change through `code-planner` before the refactor cycle it feeds.
- `agents/coding/code-implementer/AGENT.md`: the prompt reads `conventions` from either planner, numbers `D<n>` per plan, calls the suite run the closing check, and counts the three differences of a refactor-plan step.
- `agents/coding/refactor-planner/AGENT.md`: the prompt drops the `approval` slot, the budget paragraph and the plan-mode validation promise, so a judgment step carries its characterization test and its structure check instead of a human gate.
- `agents/coding/refactor-planner/AGENT.md`: `conventions` arrives optional and a missing fact is marked `[UNVERIFIED]`, `references/` resolves beside the installed agent when the dispatch omits it, detect admits `git ls-files` for the scope table, and the reference-reading law is stated once.
- `agents/coding/refactor-planner/README.md`: the guide drops the `approval` slot from the step line and from the flow, confirms a seam when the caller writes the `seam confirmed:` line, and describes `conventions` as optional and `validate:` as a candidate-block contract.
- `agents/coding/refactor-planner/references/detection.md`: the detection law gains a contents list with line hints, and its four category intros, its step-by-step process and its gate preamble stop restating the rules their own tables hold.
- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-planner/AGENT.md`: the two plans name the same test seam, `depends on:` is caller metadata the executor does not read, both step classes are labelled with one name, and STOP-1 asks for a test framework in `conventions` or in the repository's own tests.
- `agents/coding/refactor-planner/references/detection-cues-javascript.md`, `agents/coding/refactor-planner/references/detection-cues-python.md`: the two language cues files, each feeding the A1 to A4 rows with its own greps and its own `Does not count` clauses.
- `agents/coding/refactor-planner/references/detection.md`, `agents/coding/refactor-planner/AGENT.md`, `skills/coding/pablo-code-review/scripts/review_model.py`: JavaScript and Python get a row of the language table, `.sql` joins the excluded extensions in both the law and the review model, a structural threshold carries its enumerated list on the Evidence line, and `conventions` is frozen by the caller instead of sealed with the selector.
- `agents/coding/refactor-planner/references/detection-cues-typescript.md`: the duplicate-dispatch cue also names an `as const` object or array as a discriminator.
- `skills/coding/pablo-refactor/SKILL.md`: the detect and plan steps carry the dispatch block the agent declares field for field, and a caller who stated the partition rule in advance no longer waits for a person at `select`.
- `agents/coding/README.md`, `agents/coding/code-planner/README.md`: the category states which planner lands first when both plan the same file, and the code planner gains the guide the other agents already had.
- `agents/general/analyst/AGENT.md`: the agent replaces the system prompt instead of appending to it.
- `agents/general/planner/AGENT.md`: the agent carries `thinking: high`.
- `agents/coding/code-planner/AGENT.md`: the shell states that the message opens with the literal `## PLAN` line, that `## TECHNICAL` sits level with it, and that both headings stay in English when the prose does not.
- `agents/coding/code-planner/AGENT.md`: the plan carries one `Coverage:` line pairing each requirement with the steps that cover it, in place of the rule that only asked for the pairing.
- `agents/coding/code-planner/README.md`: the guide names the `Coverage:` line the plan returns, beside the steps and the conventions.
- `agents/coding/code-planner/README.md`: the guide states what the caller keeps, the plan file, one `seam confirmed:` line per seam taken from the plan's identifier, and the answer to each `Q<n>`.

## 2026-12-02

### Added

- `skills/general/writing-agents/SKILL.md`: the rules for writing an agent, derived from `skill:writing-agent-skills` and specialized for the AGENT.md frontmatter, its prompt body and its output contract.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_render.py`: the `findings` subcommand writes the mechanical report `<slug>-r<k>-findings.md` from `items.json` and `manifest.json`, beside the published report and never overwriting it.
- `skills/coding/pablo-code-review/SKILL.md`: the skill has two modes over the same steps 1-6, `code-review` closing at `findings` and `pr-review` adding steps 7-9, and its description names both outputs with `code-planner` as the suggested reader of the mechanical report.
- `tests/fixtures/pablo-code-review/pipeline/expected-findings.md`, `tests/run_tests.sh`: the golden of the mechanical report and its six cases.
- `tests/run_tests.sh`: three cases for the continuation of a round, with a published report and without one, and for two continuations rendering the same report.
- `skills/coding/pablo-code-review/README.md`: the guide for a person using the skill, with the two modes, the pass as a flowchart and what a round leaves on disk.
- `skills/coding/pablo-code-review/scripts/repo_cache.py`, `tests/run_tests.sh`: the module that owns the temporary clone of a reviewed repository, with its cache layout, its five stderr classes and the clone left detached on the expected head, and its three cases.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `tests/run_tests.sh`: `prepare` takes `--repo DIR` for a range target, so git runs in the repository it names, and a pull request with `--repo` is refused.

### Changed

- `agents/research/scout/AGENT.md`, `agents/research/web-scout/AGENT.md`: both carry `thinking: off`, and scout replaces the system prompt instead of appending to it.
- `skills/coding/pablo-code-review/`, `tests/fixtures/pablo-code-review/`, `tests/run_tests.sh`: the artifact is renamed from `pablo-pr-review` to `pablo-code-review`, with its `SKILL.md` name and title, its tests, its fixtures and goldens, and the references in `README.md`, `AGENTS.md` and `skills/README.md`.
- `skills/coding/pablo-code-review/scripts/code_review.py`: the executable is renamed from `pr_review.py`, and every line it prints starts with `code-review: ` instead of `pr-review: `.
- `skills/coding/pablo-code-review/scripts/code_review.py`: the default out-dir outside pi is `./.code-review/` instead of `./.pr-review/`, and earlier rounds stay reachable with `--out-dir .pr-review`.
- `skills/coding/pablo-code-review/scripts/`, `skills/coding/pablo-code-review/references/`, `tests/fixtures/pablo-code-review/`: the eight JSON schemas are `pablo-code-review/*/v1`, so a round already in flight needs its `merge.json` or `interpretation.json` re-copied from the template.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/SKILL.md`: `prepare` answers `code-review: continue r<k>; work: <work>` and writes nothing when the round of the current head reached `finalize`, so a re-review resumes at the report instead of dispatching the three agents again, and exit 3 now covers an unchanged head with no round to continue.
- `agents/coding/refactor-planner/AGENT.md`, `agents/coding/refactor-planner/references/detection.md`, `tests/run_tests.sh`: both say that under `### Scope` only the bullets of the template appear, with no prose paragraph and no extra line, since the parser reads nothing else there.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`: the coverage pattern drops the single-location alternative the line-list form already accepts, so a later change to that form no longer looks like it governs coverage lines without governing them.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `tests/fixtures/pablo-code-review/gh/bin/gh`, `tests/run_tests.sh`: `prepare` reads a pull request from a temporary clone of its repository left detached at the reviewed head, reuses that clone for the next round, refuses a head that moved or a remote it cannot reach with a cured message, and keeps the working-tree warning for range targets.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `tests/run_tests.sh`: `prepare` writes into the three dispatch files the tree the agents read and the `validate:` command that parses their own draft, with the reviewed head beside a tree that stands elsewhere, and empties the scratch of a round that is prepared again.
- `agents/coding/code-reviewer/AGENT.md`, `agents/coding/code-qa/AGENT.md`, `agents/coding/refactor-planner/AGENT.md`, `tests/run_tests.sh`: the three reporting agents read the tree the dispatch names in its `repo:` line and put their draft through the `validate:` command before delivering it, with that draft as the only file they may write, so a report the parser would reject is corrected in the agent's own run instead of failing at `collect`.
- `skills/coding/pablo-code-review/SKILL.md`, `skills/coding/pablo-code-review/README.md`, `agents/coding/refactor-planner/README.md`, `tests/run_tests.sh`: the three documents describe the flow the scripts run, a temporary clone at the PR head and a range read from `--repo` or from the working directory, with the fields the dispatch file carries, its `validate:` command and the `collect` lines a re-dispatch annexes, plus the four structural cases that hold them.
- `skills/coding/pablo-code-review/SKILL.md`, `tests/run_tests.sh`: step 3 saves as `<work>/<agent>.md` the validated draft each agent leaves at the path its dispatch names in `validate:`, reports in one line when the final message is not that text and saves the final message verbatim only for a dispatch with no `validate:` line, with the dispatch rule, the re-dispatch and the terms of the skill telling the same.
- `agents/coding/code-implementer/AGENT.md`: the prompt is deduplicated from 220 lines to 206, with the mode and class matrix stated once, the entry conditions single-sourced in the canonical `STOP-1` list and the comment discipline left to the declared skill.
- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/README.md`: the mode and the seam confirmation count wherever the dispatch states them unambiguously, so the literal `mode:` and `seam confirmed:` lines are the usual form and no longer the only one that avoids `STOP-1`.

- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/README.md`, `agents/README.md`: the agent keeps no persisted state file, so the report is the only record of a run and the resume contract is gone.
- `agents/coding/code-implementer/AGENT.md`: the frontmatter pins `thinking: medium`, the level the step runs at, so the session default no longer decides it.
- `agents/coding/code-implementer/AGENT.md`: the baseline is the repository's own test command at S1, so `preexisting_failures` no longer depends on the file the run picked and a repository without a test command records `unobserved`.
- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-implementer/README.md`: every report names in `Not verified` the consumers outside the affected suite that this step did not run.
### Fixed

- `skills/coding/pablo-code-review/scripts/report_parsers.py`: a backwards range in an unresolved entry of a refactor-planner report is rejected with its file and line instead of the unexpected-shape exit.
- `skills/coding/pablo-code-review/scripts/code_review.py`: `collect` reads `diff.patch` with the surrogateescape decoding `prepare` wrote it with, so a round survives a diff holding a byte outside UTF-8.
- `skills/coding/pablo-code-review/scripts/code_review.py`, `skills/coding/pablo-code-review/scripts/review_model.py`: a diff that touches a non-ASCII path names it unquoted when `prepare` writes it and decoded when it is read, so the manifest, a report citing the real path and the record's location agree and a finding on such a file keeps its severity instead of becoming a question.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`, `agents/coding/code-qa/AGENT.md`, `tests/run_tests.sh`: a code-qa Integration Coverage line may end with sentence punctuation, which the parser discards, while text after the closing parenthesis is still rejected.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`, `agents/coding/code-qa/AGENT.md`, `tests/run_tests.sh`: a code-qa Lens holds one lens or several of them joined by `/` or `,`, each one of the eight, while a token outside the vocabulary is still rejected with its file and line.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`, `agents/coding/refactor-planner/references/detection.md`, `tests/run_tests.sh`: either counter of a refactor-planner `Files in scope` line may carry a detail in parentheses, which the parser discards, while a nested parenthesis or text outside the detail is still rejected with the file and the Scope-order rule.
- `skills/coding/pablo-code-review/scripts/report_parsers.py`, `agents/coding/code-qa/AGENT.md`, `tests/run_tests.sh`: a code-qa Integration Coverage line may anchor several locations of one file as a comma-separated list of line specs after the path, one location of the record each, while a finding header and an Open Question still take a single location.
- `skills/coding/pablo-code-review/scripts/repo_cache.py`, `tests/run_tests.sh`: a failed clone, fetch or rev-parse names the remote it ran against, a credential failure adds the gh action that cures it, and the stderr git writes for a remote or a ref that is missing now falls in the not found category.
- `skills/coding/pablo-code-review/scripts/repo_cache.py`, `tests/run_tests.sh`: every git run of the module is pinned to the C locale, so the cured categories read the stderr git writes under any caller locale, and a credential failure keeps its gh action instead of falling in the generic phrase.
- `agents/coding/code-implementer/AGENT.md`: the test framework and the test class come from `conventions` only when the plan carries that block, so the rule binds on a `code-planner` step and not only on a `refactor-planner` one.
- `agents/coding/code-implementer/AGENT.md`: an edit a forced test needs is recorded in `files`, replacing the `tests_added[]` field that no state schema, evidence field or output section held.
- `agents/coding/code-implementer/AGENT.md`: the claim that the seam rules do not apply under `refactor` is gone, and the comment discipline no longer restates the skill that governs it.

- `agents/coding/code-implementer/AGENT.md`: the test framework and the test class come from `conventions` whenever a plan carries that block, instead of claiming a `refactor-planner` plan does.
## 2026-12-01

### Added

- `scripts/install.sh`, `scripts/install.ps1`: the installer for Linux and macOS (POSIX sh) and for Windows (PowerShell), one contract: installs agents, skills, the harness prompt and pi seed files into a pi or Claude Code directory, with --dry-run, --copy, --uninstall, --lang and --target, and a manifest that makes uninstall remove only what it installed.
- `tests/test_install.sh`, `tests/fixtures/install/`: the installer scenarios for both implementations over a fixture repository.
- `skills/coding/pablo-pr-review/`: the review of a pull request or commit range as a published skill, with the `SKILL.md` that runs code-reviewer, code-qa and refactor-planner on one diff and the references for its two JSON contracts and its draft comments.
- `skills/coding/pablo-pr-review/scripts/` and `tests/fixtures/pablo-pr-review/`: the script that prepares the diff and the dispatches, parses the three reports strictly, deduplicates, numbers and renders the report, and tracks rounds, with its fixtures.
- `agents/coding/refactor-planner/references/detection-cues-java.md`, `agents/coding/refactor-planner/references/detection-cues-scala.md`: the Java and Scala 2 cues for the A1 to A4 rows, with the grep forms and the idioms that count as an occurrence.
- `agents/coding/refactor-planner/references/detection-examples-java.md`, `agents/coding/refactor-planner/references/detection-examples-scala.md`: one worked block per category in Java and in Scala 2, a candidate excluded by its row's own clause, and a mixed-language scope.
- `tests/fixtures/pablo-pr-review/diffs/java.patch`, `tests/fixtures/pablo-pr-review/diffs/scala.patch`: a diff with only a Java file and one with only a Scala file.
- `agents/coding/refactor-planner/references/detection-cues-generic.md`: the language-neutral cues for the A1 to A4 rows, read for every code file with no cues file of its own language, with the rule that derives each grep from the file's own syntax and counts by the anchor file's extension.
- `tests/fixtures/pablo-pr-review/diffs/no-code.patch`: a diff with no code file, a docs and a config change and a deleted Kotlin file.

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
- `agents/coding/refactor-planner/references/detection.md`: every code file is in scope, a language cues file is read in place of the generic cues when one exists for the file's extension, a Scala 3 source falls to the generic cues, and only a file that is not code, by the excluded extensions or as generated, vendored or build output, is out of language scope.
- `agents/coding/refactor-planner/AGENT.md`, `agents/coding/refactor-planner/README.md`: name the cues and examples files of each language and the generic cues file, and document detection on code in any language.
- `agents/coding/refactor-planner/references/detection-cues-scala.md`, `agents/coding/refactor-planner/references/detection-examples-scala.md`: a Scala 3 source is read with the generic cues, and the mixed-language example reads `build.sbt`, `scripts/seed.sc` and the Scala 3 file with them.
- `skills/coding/pablo-pr-review/scripts/review_model.py`, `skills/coding/pablo-pr-review/scripts/pr_review.py`: refactor-planner is not applicable only when the diff holds no code file, `EXCLUDED_EXTENSIONS` replaces the `TYPESCRIPT` tuple, and the manifest counts those files as `detect_files`.
- `tests/fixtures/pablo-pr-review/pipeline/acme-widget-pr12-r1.work/manifest.json`, `tests/fixtures/pablo-pr-review/pipeline/no-groups.work/manifest.json`, `tests/fixtures/pablo-pr-review/rounds/acme-widget-pr12-r2.work/manifest.json`: `typescript_files` becomes `detect_files`.
- `tests/run_tests.sh`: Java, Scala and Kotlin diffs keep refactor-planner applicable, a diff with no code file does not, and a structural check pins the language table, the cues files including the generic one, the references AGENT.md names and the excluded extensions against `review_model.EXCLUDED_EXTENSIONS`.
- `README.md`: the refactor cycle reads code in any language, with dedicated cues for TypeScript, Java and Scala 2.

### Removed

- `scripts/link_agents.sh`: replaced by the installer.

## 2026-11-30

### Added

- `agents/coding/code-qa/`: the behavior-bug hunter for one diff, with the lenses, the reporting discipline and the read-only integration-coverage assessment absorbed from the qa-adversary skill, plus a prescription half where every BLOCK or HIGH finding closes with the API change, deterministic check or regression test that prevents it.
- `skills/coding/pablo-refactor/`: the four-state refactor cycle as a published skill, with the `SKILL.md` driver that registers each transition and the `README.md` that documents the machine, the input documents each state needs and the transitions the script refuses.
- `skills/coding/pablo-refactor/scripts/refactor_machine.py`, `tests/fixtures/pablo-refactor/`: the state-machine script that seals the scope and the candidate block and closes the plan only when its dispositions cover the selected rows, with its fixtures.

### Changed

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

### Removed

- `skills/coding/refactor-identification/`: absorbed into the `detect` mode of `refactor-planner`, with its law, its cues and its examples now in the agent's references.
- `docs/refactor-phase.md`: deleted with its gate, its rounds and its receipt, as each artifact now carries its own terms.

## 2026-11-29

### Added

- `agents/general/worker/AGENT.md`: the general executor for every task no other agent covers, with its code, planning, analysis, recon and build boundaries in the description.
- `agents/general/builder/AGENT.md`: runs one build, compile, test or tooling command and reports its exit code, with thinking off.
- `agents/coding/code-reviewer/`: the reviewer of one code diff, with the checklist, severity tiers, gates, review communication and per-language examples absorbed from the code-review-checklist skill.

### Changed

- `agents/coding/code-implementer/AGENT.md`, `agents/coding/code-planner/AGENT.md`, `agents/coding/refactor-planner/AGENT.md`, `agents/general/analyst/AGENT.md`, `agents/general/planner/AGENT.md`: `inheritSkills: true` is declared instead of left to the harness default.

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
