# Refusals and fail-closed rules

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in SKILL.md. The run
fails closed: a guard is measured by code, a rejection commits its receipt when it is a
domain rejection, and no model or agent can overturn a failed measurement.

## Fail closed

| Condition | What the run does |
|---|---|
| a guard is red | refuses the transition with the code of the guard (`DIFF_OUTSIDE_PATHS`, `EMPTY_DIFF`, `DIFF_INVALID`, `WORKSPACE_MISMATCH`, `STORE_INCONSISTENT`, `TOOL_REFUSED`) and commits the receipt; no model is asked and no effect runs |
| a change leaves the attempt or goal paths | `DIFF_OUTSIDE_PATHS` with the paths that left it: a change outside the `allowedPaths` of the attempt's sealed steps, a change touching any `contextPaths` entry, or a change to a goal forbidden path, whatever directory the step allows; the guard measures each repository against the union of the paths its sealed steps declare there and names the repository it refuses |
| the fixed metadata or the question of a pass exceeds its byte budget | `EVIDENCE_TOO_LARGE` before a request is built, so no call is paid; the refusal is protocol-level (exit `2`), nothing is mutated, no pass opens, and `atelier-master` cuts the evidence and repeats the same pass. An `open-pr` body over 48 KiB fails its operation guard with the same code, without a call and without opening the pull request |
| a file flag names a path other than the sealed staging path | `STAGING_PATH_MISMATCH` (exit `2`) before anything is read or sealed; the flag is optional and defaults to the sealed path, so `atelier-master` drops the flag or names the sealed path and repeats the command. `init --plan` is required and accepts only `<run-dir>/staging/plan/plan.md`, the path `G plan-dispatch --run-dir` named |
| the manifest is not schema 4 or a stored document is not supported | `SCHEMA_UNSUPPORTED` before any run artifact exists; schema 3, schema 2 and schema 1 are refused and no stored document is migrated |
| the `workspaces` list of the request is empty, repeats a repository or names one no measured repository carries | `TICKET_INVALID` before any run artifact exists, naming the repository; a `baseCommit` that is not the measured HEAD of its repository is `WORKSPACE_MISMATCH` before any artifact, naming the repository |
| the plan does not derive its steps or a request is malformed | `TICKET_INVALID`: no `atelier-steps` block, more than one, a line outside the grammar, numbering other than `1..N`, a forward `depends on:`, an `agent` outside the closed set, a `fragment` outside its declared paths, `seam: none` or `tests: none` on a step that is not a `worker`, a path-field mismatch, an `allowedPaths` list that differs from the paths the step's plan line declares, or a `resolvedFindings` in the run request that opens a run |
| a step's paths or check leave the goal | `TICKET_OUTSIDE_GOAL` with the reason and the paths that left it, before any run artifact exists; the containment is measured in the path space of the step's repository, named by its `repo` field; a path under a forbidden path or containing one crosses it; a check that differs from the goal check in `argv`, `cwd` or `timeoutMs` is the same refusal |
| the goal is missing or not projected | `GOAL_INVALID` before any run artifact exists, and on `G plan-dispatch` for an unreadable or non-UTF-8 goal file |
| a step opens before its dependencies or out of order | `INVALID_TRANSITION`: step N opens only when every step it `dependsOn` carries its commit receipt; an already opened or committed step is refused the same way |
| two steps of one repository overlap | `STEP_OVERLAP`; the step is not admitted to the attempt, the receipt is committed, and `atelier-master` holds the overlapping step for another attempt. Overlap is judged inside the repository of the steps, so two steps of different repositories never overlap |
| a step counts as committed while a repository its paths name carries no receipt | `INVALID_TRANSITION` on `refactor-open` and on the dependent step, naming the uncommitted step and repository; `M commit` commits one repository per invocation on its registered branch with its own receipt |
| the approved check is red, absent or disagrees | `BASELINE_FAILED` at the baseline, `CHECK_FAILED` or `CHECK_DISAGREEMENT` later, `CHECK_TIMEOUT` on its timeout, `OBJECTIVE_RECHECK_FAILED` at the final recheck; the baseline and verify run the approved check in every declared repository, and a red baseline in any repository stops the run with `BASELINE_FAILED` leaving the run initialized |
| the seat denies a question or operation | `CONFIRMATION_DENIED`, the run `failed`, no baseline, check or effect runs |
| the seat cannot be reached or its answer does not parse | `MODEL_UNAVAILABLE` or `MODEL_OUTPUT_INVALID` with the receipt committed; the escalation moves on instead of guessing, and pass 2 opens when a question is left open |
| the decision configuration is unreadable | `DECISION_INVALID` before any call, naming the offending value; `TOOL_ENV_MISSING` when an account variable the call needs is absent, and a saved `--response-file` needs none of the three account variables |
| a question is unresolved | `DECISION_PENDING` while the escalation is open, with `escalation.stage` naming `pass-2`, `analyst` or `resolution`; the receipt is committed and the run keeps its state. A discrepancy (two `deny` under the threshold, a split, or a tie) is settled by `atelier-master` with `M decision-resolve`, which records both votes and the reason; a lone readable vote under the threshold after pass 2 goes to one `decision-analyst` call; an `Unverified` analyst row seals nothing and returns the question to `atelier-master` at `resolution` |
| the analyst rows are malformed | `MODEL_OUTPUT_INVALID` for a `recommendation` other than `allow` or `deny`, a missing row, a row for a question that was not asked, a second row for one question, an unknown field or an unreadable file |
| a budget is spent | `ATTEMPT_BUDGET_EXHAUSTED` for a second repair cycle once the single cycle is spent; a second pass that still blocks leaves the run at `review-recorded` with its sealed findings, and no third review pass opens |
| the coverage of the plan by the goal is not sealed | `DECISION_PENDING` while the question is open, `CONFIRMATION_DENIED` after a denial or for another goal or plan, and no baseline and no step opens |
| the refactor stage is open, or the run already left it | `INVALID_TRANSITION` on `review-start` while the stage is open, and on a `refactor-open` that is not the first one of a `guarded` run before any review round or before every step is committed; the stage seals `ranges` per declared repository, and a refactor step outside the plan scope of its own repository is `TICKET_OUTSIDE_GOAL` naming that repository |
| the gate of a review is absent or stale | `REVIEW_BLOCKED`, never clean: a missing work directory, a manifest naming another head, objective or repository target, a diff other than the sealed range as the repository holds it, or unreadable `items.json`. `review-start` seals `targets` per declared repository, one `--work` per target is validated against its own repository target, and `review-record` aggregates the items of every declared repository into one gate, one verdict and one set of counts |
| a round does not answer a finding it was asked to confirm | `REVIEW_BLOCKED` and the run stays `review-open`; a confirmation the round answered `open` blocks the gate, with the guard entry `confirmation-r<round>-<id>` failed, and its finding carries into the next repair or direct fix |
| a repair or direct-fix manifest leaves its area | `TICKET_OUTSIDE_GOAL` with the paths that left it, over the goal `areaScope`/`forbiddenPaths` and the sealed plan and refactor union for either blocked round; a manifest that does not name exactly the blocking findings is `TICKET_INVALID` |
| the run already closed | `RUN_COMPLETED` on every later mutation, with the state and the verdict unchanged |
| an operation's post-state cannot be established | `HUMAN_APPROVAL_REQUIRED`, a person reconciles it outside the run and the effect is never repeated |
| the invocation, lock or store is wrong | exit `2` with nothing mutated: an invalid argument, unreadable input, missing directory, `RUN_BUSY` for a held lock, `REQUEST_ID_CONFLICT` for a reused id with another payload, `REVISION_CONFLICT` for a stale revision, `STORE_INCONSISTENT` for a corrupt document or unlinked artifact, `STAGING_PATH_MISMATCH` for a wrong path and `EVIDENCE_TOO_LARGE` for an over-budget projection |

Every operation of a run of several repositories, `M pr-body` and the repair commands resolve
through `sole_repository` and are refused with `STORE_INCONSISTENT`. A run of one repository
resolves that repository and keeps its shape, and no other document of the skill states this
rule: it links here.

Protocol codes (`RUN_BUSY`, `REQUEST_ID_CONFLICT`, `REVISION_CONFLICT`,
`STAGING_PATH_MISMATCH`, `STORE_INCONSISTENT`) and the over-budget projection exit `2`
without mutation. The other codes above are domain rejections with a committed receipt.
