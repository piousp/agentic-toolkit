# Refusals

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in [../SKILL.md](../SKILL.md).

The run fails closed: a guard is measured by code, a domain rejection commits its receipt, and no
model or agent overturns a failed measurement. Every code names the one action that follows it.

## Actions by code

| Code | Action |
|---|---|
| `INVALID_TRANSITION` | run the command `next` names |
| `STEP_OVERLAP` | hold the step for another attempt |
| `DIFF_OUTSIDE_PATHS`, `EMPTY_DIFF`, `DIFF_INVALID` | correct the tree and retake the guard |
| `WORKSPACE_MISMATCH` | restore the registered head and tree; in an operation the authorization is void and the operation reopens |
| `BASELINE_FAILED` | report it, correct the environment and repeat the baseline |
| `CERTIFICATE_MISSING`, `CERTIFICATE_INVALID`, `CERTIFICATE_MISMATCH` | repeat the sealed `mode: tdd` step with its certificate at the sealed staging path, and never edit a certificate by hand |
| `CHECK_FAILED`, `CHECK_DISAGREEMENT`, `CHECK_TIMEOUT`, `OBJECTIVE_RECHECK_FAILED` | correct the tree or the check and repeat it |
| `FRAGMENT_REMAINS` | remove the declared fragment of the step and repeat `verify` |
| `CONFIRMATION_DENIED` | the run failed: stop |
| `DECISION_PENDING` | follow `escalation.stage`: `pass-2`, `analyst` or `resolution`, as [decision-seat.md](decision-seat.md) states |
| `MODEL_UNAVAILABLE`, `MODEL_OUTPUT_INVALID` | the escalation moves on; pass 2 opens when a question is left open |
| `DECISION_INVALID`, `TOOL_ENV_MISSING` | read [configuration.md](configuration.md) and correct the environment; a saved `--response-file` needs no account variable |
| `ATTEMPT_BUDGET_EXHAUSTED` | the single repair cycle is spent: no second cycle and no third review pass |
| `REVIEW_BLOCKED` | never clean: repeat the round, or record the round the blocked gate holds |
| `RUN_COMPLETED` | no later mutation; the state and the verdict stay |
| `HUMAN_APPROVAL_REQUIRED` | a person reconciles the effect outside the run, and the effect is not repeated |
| `TICKET_INVALID`, `TICKET_OUTSIDE_GOAL`, `GOAL_INVALID`, `SCHEMA_UNSUPPORTED` | correct the goal, the plan or the manifest and repeat the command before any run artifact exists |
| `STAGING_PATH_MISMATCH` | the executor report or the fix manifest names another path: name the sealed path and repeat the command |
| `EVIDENCE_INVALID` | correct the check that declared `evidence` and repeat it |
| `EVIDENCE_TOO_LARGE` | cut the evidence and repeat the same pass, never pass 2; an `open-pr` body over 48 KiB fails its guard |
| `RUN_BUSY` | repeat the command once the lock is released |
| `REQUEST_ID_CONFLICT` | use a new request id |
| `REVISION_CONFLICT` | reread the revision of the last receipt and repeat the command |
| `STORE_INCONSISTENT` | report it and stop: the script never resets, repairs or archives a document |
| `TOOL_REFUSED` | never retry: a global uninstall and a body that keeps its residue stay refused, as [operations.md](operations.md) states |

A missing required file flag (`init --plan`, `refactor-decide --pass 1 --candidates`, `refactor-plan --plan`, `--manifest` of the repair cycle beside its
`--plan`, `decision-analyst --recommendation`) is exit `2`, naming the flag, and nothing is mutated.

An operation, `M pr-body`, `review-record` and the repair commands act on the repository each one names,
so a run of several repositories keeps one guard, one gate and one publication per repository. The run
refuses no operation for the number of repositories it declares, and a run of one repository keeps its
shape. The guards each kind applies live in [operations.md](operations.md), and the per-repository guard,
commit and verify rules live in [sequence.md](sequence.md).

Exit `2` covers the protocol codes and the over-budget projection, with nothing mutated;
[commands.md](commands.md) holds the exit-code contract.
