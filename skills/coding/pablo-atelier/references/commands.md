# Commands and exit codes

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in [../SKILL.md](../SKILL.md). `G` stands for `python3 scripts/atelier_goal.py`, which takes no run directory, creates no directory and writes no artifact.

Read [sequence.md](sequence.md) before the first transition for the contract of each one and the sealed staging paths, [decision-seat.md](decision-seat.md) before a decision command or receipt, [operations.md](operations.md) before `operation-open`, `operation-decide` or `operation-execute`, and [configuration.md](configuration.md) before setting a decision value or an account value.

## Writers and replay

Every writer command carries `--request-id ID --expected-revision N`, where `N` is the `revision` the last read printed; `init` starts from `0` and each later command takes the revision its previous receipt printed. The request id is the run's idempotency key: a repeated id with the same payload returns the receipt it already has and writes nothing, and the same id with another payload is `REQUEST_ID_CONFLICT`. `M status` is a reader, and `M pr-body` writes the body file beside the run without a receipt or a revision move, so neither takes the writer flags. A composite command derives the request id of every stage from the one it is given: `M step-close` seals the report of the first step under `ID` and of every further step of the attempt under `ID/step/<n>`, measures the guard under `ID/guard`, and commits each repository under `ID/commit/<repo>/step/<n>` for a multi-step implementation attempt or under `ID/commit/<repo>` for a single-step, repair, refactor or direct-fix attempt; the identical replay returns every receipt at the revision it left. The caller's `--expected-revision` is bound once at the entry of a composite command, before any stage: a stale revision that is not a replay of a stored close is `REVISION_CONFLICT` with nothing mutated, and a replay of a request id the document already holds returns its receipts whatever revision the caller assumed.

## Commands

| Command | Kind | What it does |
|---|---|---|
| `G plan-dispatch --goal FILE` | dispatch | print the offline dispatch `atelier-master` hands to `code-planner` from `goal.md`, carrying the line `validate: <command>` of `G plan-validate` over the plan path the agent appends and no `plan:` line, creating no directory and writing no artifact; its task asks for the declared paths of every step, for exactly one test line in every step not run by `agent: worker`, for disjoint ready steps dispatched in one turn and for a final `agent: worker` step that joins and deletes the declared fragments, names the changelog deferral to the final `agent: worker` join step when the goal admits `CHANGELOG.md` and declares a `finalCheck` or `finalChecks`, names the forced-shared-path rule with its serialization fallback when the step `check` enforces the changelog with no final check, and names the rule that names a goal constraint forcing one path into every step |
| `G plan-validate --plan FILE` | reader | validate the plan at the path its flag names against the plan output contract and print `{"plan": <path>, "steps": <n>, "testIds": [...]}` with exit `0`; a plan that misses the contract or cannot be read is exit `1` with an error document whose code is `TICKET_INVALID` naming the offending line, the undeclared id or the path; never writes |
| `M status [--json]` | reader | print the state projection every write receipt carries as `state`, one row per field; `--json` returns the whole validated document with the sealed dispatch, review and pending operation; never writes |
| `M init --repo DIR [--repo DIR ...] --request FILE --plan FILE --goal FILE` | writer | create revision 1 from the plan read at the path `--plan` names, required and read in place at any location, the `goal.md` file and the schema-4 manifest with its `goalSha256`; `--repo DIR` is repeated once per declared repository, measuring each repository and refusing a `baseCommit` that is not its measured HEAD with `WORKSPACE_MISMATCH` before any artifact; derive steps from the plan block and freeze `config.json` |
| `M baseline` | writer | run the effective final check once in every declared repository on the clean base and record one guard entry per repository, once coverage of the plan by the goal is sealed |
| `M coverage-decide --pass 1\|2 [--response-file FILE]` | writer | record one decision pass over the coverage of the approved plan by the goal |
| `M plan-decide --pass 1\|2 [--response-file FILE]` | writer | close one pass of the single batch of plan questions |
| `M implement-start --step N` | writer | seal step N when its dependencies carry commit receipts and its paths are disjoint from the open batch of its own repository, seal the base head of every declared repository in `baseHeads`, and print its compact dispatch block: `run-dir:` once, then the agent, `mode: tdd`, `seam confirmed: <seam>`, `report: staging/step-<N>/report.md`, `certificate: staging/step-<N>/certificate.json` and the sealed step line last, while a step of `agent: worker` prints `agent: worker`, the report path, the four report headings and `- Reached: DONE` with no `mode:`, no `seam confirmed:` and no `certificate:` row |
| `M step-close [--step N]` | writer | seal the report of every step the open attempt holds from its sealed staging path, measure the guard over the attempt and commit each repository its sealed steps name, printing `{"receipts": [...]}` with the record receipts, the guard receipt and one commit receipt per repository, each intact as its own command emitted it; `--step N` names a step the open attempt seals; a red guard stops it before any commit with exit `1`, and so does `CERTIFICATE_MISSING`, `CERTIFICATE_INVALID` or `CERTIFICATE_MISMATCH` with exit `1` for a code-implementer step whose certificate is absent, malformed or not bound to the tree; a stale revision that is not a replay of a stored close is `REVISION_CONFLICT` with nothing mutated |
| `M refactor-open` | writer | open the refactor stage once, after the last step commit and before any review, sealing `<run-dir>/refactor/`, one `ranges` row per declared repository and its staged paths |
| `M refactor-decide --pass 1\|2 [--response-file FILE] [--candidates FILE]` | writer | seal the candidate block on pass 1 from the path `--candidates` names, required for that seal and read in place, then record one decision pass over the sealed candidate selection, one question per candidate row in the `refactor` family; pass 1 prints the outcome of that seal itself, so a candidate block the seal rejects is exit `1` with its own committed rejection receipt and its reason, never an error document; pass 1 binds the caller's `--expected-revision` before that seal, so a stale revision that is not a replay of a stored pass is `REVISION_CONFLICT` with nothing sealed or decided, and the decide stage reads the revision the seal left |
| `M refactor-plan --plan FILE [--manifest FILE]` | writer | seal the refactor plan from the path `--plan` names, required and read in place, and, when `--manifest` names one, its manifest; with a manifest dispatch one attempt of kind `refactor`, without one close the stage |
| `M review-start` | writer | seal the round, head, objective and output directory of the next review per declared repository as `targets`, after all steps are committed and the refactor stage is closed, and print one compact dispatch block per target with `round`, `repo`, `objective` and `out-dir: review/<repo>` |
| `M review-record --work DIR [--work DIR ...]` | writer | bind each work directory to the target whose sealed `outDir` holds it, validate freshness against that target and seal its gate, its verdict and its counts beside the aggregate of the run; one `--work` per target |
| `M repair-open` | writer | open the single repair cycle after a blocked first pass, recording the repair staging directory `<run-dir>/staging/repair/` |
| `M repair-start [--plan FILE] [--manifest FILE]` | writer | seal a contained repair plan read at the path `--plan` names beside the manifest read at the path `--manifest` names, both required for the repair cycle, whose manifest names in `resolvedFindings` every blocking finding the sealed round left as `{round, repo, id}` rows, or the direct fix of a blocked second pass whose manifest names them and is staged at `<run-dir>/staging/fix/manifest.json`, refused at any other path with `STAGING_PATH_MISMATCH`, with one step per repository its `resolvedFindings` name: a repository with a finding and no step, or a step for a repository that resolves no finding, is refused with `TICKET_INVALID` naming it; each step names its repository in `repo`, every repair step is bounded by the goal area and the union of the sealed plan and the refactor alone, two repair steps whose paths overlap in one repository are refused with `STEP_OVERLAP`, and the attempt seals in `baseHeads` the head of every declared repository and seals one certificate path per step; either round refuses a manifest that leaves the goal area, crosses a goal forbidden path or a sealed context path |
| `M verify` | writer | repeat containment of the committed range of every declared repository against the paths its own steps declare there and objective verification with the effective final check, reusing each repository's green receipt of its committed tree only when it recorded that same final check; produce `verified`; refuse `FRAGMENT_REMAINS` naming the surviving paths while a declared documentation fragment survives in the committed head tree of its repository |
| `M complete` | writer | close the run from `verified` with every declared repository on its registered branch at its recorded head, a clean tree and no pending publication |
| `M operation-open --kind KIND \| --operation FILE` | writer | validate one approved operation and freeze what the seat will see; `KIND` is one of `delete`, `push`, `rebase`, `global-install`, `open-pr` |
| `M operation-decide --pass 1\|2 [--response-file FILE]` | writer | record one decision pass over the frozen operation |
| `M operation-execute` | writer | repeat the guard, execute once and reconcile the post-state |
| `M decision-resolve --scope plan\|operation\|coverage\|refactor --label allow\|deny --reason FILE` | writer | settle a discrepancy with `atelier-master`'s label and reason, recording both votes |
| `M decision-analyst --scope plan\|operation\|coverage\|refactor --recommendation FILE` | writer | one analyst call sealing the rows read at the path `--recommendation` names, required and read in place; `Unverified` returns the question to `atelier-master` |
| `M pr-body` | body | write one body per approved `open-pr` operation to the `bodyFile` that operation names inside the run directory, projected from the sealed `goalText` and `approvedPlanText` of its `repo` alone: the four sections `What this change does`, `Goal`, `Decisions taken` and `Checks`, from the chosen approach, the step actions, the goal sentence, the covered criteria, the plan decisions and the effective check with the outcome `M verify` sealed, with step numbers, criterion ids, findings, verdict, gate, hash, receipt, `argv`, revision and seat decision left out; prints `{"bodies": [...]}` with one row per operation |

## Exit codes

Every machine command returns one of three codes:

- `0`: the transition was accepted, or the request is a replay of one already committed, whose receipt it returns; a reader prints the snapshot, and `pr-body` wrote the body.
- `1`: a domain rejection, with the receipt committed. A refused guard, a denial, an unavailable or malformed model answer, an exhausted budget, a `STEP_OVERLAP`, an invalid transition and an open decision all land here. A domain rejection increments the revision and keeps the state, unless its transition fails the run.
- `2`: the invocation, the input, the lock, the store or the protocol is wrong: invalid arguments, an unreadable file, a missing directory, a lock taken (`RUN_BUSY`), a revision or request conflict, an unsupported schema, a corrupt document, or a refused protocol condition such as `STAGING_PATH_MISMATCH` or `EVIDENCE_TOO_LARGE`, or a missing required `--plan`, `--candidates`, `--recommendation` or `--manifest`. Nothing is mutated, no call is paid and no pass opens; `atelier-master` corrects the invocation or cuts the evidence and repeats the same pass.

When `status` reports a corrupt store, report it and stop: the script never resets, repairs or archives the document. Read [refusals.md](refusals.md) when a refusal code arrives for its action.

## Multi-repository commands

The run spans every repository its schema-4 request declares in the non-empty `workspaces` list of `{repo, branch, baseCommit}` rows, and each step's path document names its `repo` beside `allowedPaths` and `contextPaths`; the run document seals `repos: [{name, dir, branch, head}]` beside the `workspaces` list. The commands name the repository they act on: the guard measures each repository against the union of the paths its sealed steps declare there, the commit commits one repository per invocation on its registered branch with its own receipt, verify runs the effective final check in every declared repository, the refactor stage seals `ranges` per declared repository and the review seals `targets` per declared repository; a run of one repository keeps its one range, one commit per step and one receipt per commit. Every operation, `M pr-body`, `review-record` and the repair commands act on the repository each one names, as [refusals.md](refusals.md) states.

## The state every write receipt carries

The field `state` of every receipt is `run_state_projection(document)` of `scripts/atelier_machine.py`, the one producer of the state: `commit_document` attaches it to every write receipt, and `M status` prints the same projection, so the state of a run arrives with the transition that reached it. The projection carries ten fields and never a hash of the plan, the goal or a receipt body:

| Field | What it holds |
|---|---|
| `runId` | the run the document names |
| `state` | the state the transition reached |
| `revision` | the revision the receipt committed |
| `attempt` | `null`, or the `kind`, the step numbers and the committed repositories (`repos`) of the open attempt |
| `planQuestions` | `open` while the batch of plan questions still owes a decision, `closed` otherwise |
| `escalation` | `null`, or the `scope` and `stage` of the escalation that is still open |
| `refactor` | `null`, or the `status` of the stage and the `stage` of its decision |
| `review` | `null`, or the `round`, `gate` and `verdict` of the sealed review |
| `pendingOperation` | `null`, or the `kind` of the frozen operation and the `stage` of its decision |
| `next` | the command the state admits: the decision that is open, or the command the state names, which is `step-close` for the attempt states and `refactor-decide` for `refactor-open` |

`M status` spells the same fields as one `field=value` row each, in that order, a nested record dotted by its keys (`escalation.stage=pass-1`), a null as `none` and a list as its comma-joined entries. The `state` of a stored receipt is optional: a receipt that carries none is read as a receipt of a document written before the field, and a receipt whose `state` is present and not a JSON object is `STORE_INCONSISTENT`, exit `2`.

## The dispatch block

`dispatch_block(run_dir, header, rows)` of `scripts/atelier_machine.py` renders every block the coordinator hands to an executor: the first line is `run-dir: <absolute run dir>` and every later row carries a path relative to it, so the run directory is named once and no other row holds an absolute path. `M implement-start --step N` prints one block with `mode: tdd`, `seam confirmed: <seam>`, `report: staging/step-<N>/report.md`, `certificate: staging/step-<N>/certificate.json` and the sealed step line last, byte-identical to the plan step and hashing to the sealed `dispatchSha256`; a worker step prints `agent: worker`, the report path, the four report headings and `- Reached: DONE` with no `mode:` and no `certificate:` row. `M review-start` prints one block per target with `round`, `repo`, `objective` and `out-dir: review/<repo>`, and seals the same blocks as `review.dispatch`, so a replay prints them again. The coordinator delivers each block to `code-implementer` or to `pablo-code-review` verbatim.

## The artifacts the coordinator writes

Every artifact `atelier-master` writes is read closed: a key outside its closed key set is refused. The table `COORDINATOR_ARTIFACTS` of `scripts/atelier_machine.py` is the one home of these shapes, and this section publishes the same closed key list, one fenced JSON block per artifact, in the order the table declares it. A block carries an example document whose top-level keys are exactly the keys the code accepts, in that order; `manifest.planQuestions` is a list of question ids, so its item carries no key. `tests/atelier/test_contract.py` compares the blocks with the table: an artifact missing, documented twice, carrying a key the code refuses, lacking one or naming them in another order is a contract failure.

### `goal`
The `atelier-goal` block of `goal.md`, the authority of the run. Its `checks` map names one step check per repository name, and a goal declares its universal `check`, its `checks` map or both; every declared repository resolves one effective step check from that pair. Its optional `finalChecks` map names one final check per repository name, and a goal may declare its universal `finalCheck`, its `finalChecks` map or both; a repository resolves its own row first, then the universal final check, then its effective step check.
```json
{"areaScope": [], "forbiddenPaths": [], "check": {}, "checks": {}, "finalCheck": {}, "finalChecks": {}, "successCriteria": []}
```

### `goal.check`
One check a goal declares, in its universal `check` or `finalCheck` or in one row of its `checks` or `finalChecks` map.
```json
{"argv": [], "cwd": ".", "timeoutMs": 0}
```

### `manifest`
The schema-4 run request `init --request` reads, and the manifest a repair plan is sealed with.
```json
{"schemaVersion": 4, "runId": "", "approvedPlan": {}, "steps": [], "workspaces": [], "planQuestions": [], "operations": [], "resolvedFindings": []}
```

### `manifest.approvedPlan`
```json
{"sha256": "", "goalSha256": ""}
```

### `manifest.step`
```json
{"repo": "", "allowedPaths": [], "contextPaths": []}
```

### `manifest.workspace`
```json
{"repo": "", "branch": "", "baseCommit": ""}
```

### `manifest.planQuestions`
```json
["Q-1"]
```

### `manifest.operation.delete`
```json
{"kind": "delete", "operationId": "", "repo": "", "paths": []}
```

### `manifest.operation.push`
```json
{"kind": "push", "operationId": "", "repo": "", "remote": ""}
```

### `manifest.operation.rebase`
```json
{"kind": "rebase", "operationId": "", "repo": "", "baseRef": ""}
```

### `manifest.operation.global-install`
```json
{"kind": "global-install", "operationId": "", "argv": [], "verifyArgv": []}
```

### `manifest.operation.open-pr`
```json
{"kind": "open-pr", "operationId": "", "repo": "", "title": "", "bodyFile": ""}
```

### `refactor.candidate`
One candidate row of the block the first pass of `refactor-decide` seals from the path `--candidates` names.
```json
{"id": "RF-1", "category": "", "priority": "P1", "evidence": ""}
```

### `repair.manifest`
The manifest `repair-start` seals of a direct fix from `<run-dir>/staging/fix/manifest.json`: one step per repository its `resolvedFindings` name.
```json
{"runId": "", "resolvedFindings": [], "steps": []}
```

### `repair.manifest.step`
```json
{"repo": "", "dispatch": "", "seam": "", "allowedPaths": [], "contextPaths": []}
```

### `manifest.resolvedFindings`
One finding row of the `resolvedFindings` a repair manifest declares.
```json
{"round": 1, "repo": "", "id": "B1"}
```

### `analyst.rows`
One row of the `rows` array `decision-analyst` seals.
```json
{"questionId": "Q-1", "recommendation": "allow", "verification": "Verified", "evidence": "", "rationale": "", "notCovered": ""}
```
