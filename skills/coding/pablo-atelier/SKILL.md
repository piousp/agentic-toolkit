---
name: pablo-atelier
description: >-
  Runbook of the atelier run: schema-4 manifest, sealed staging paths, command
  grammar of the five scripts, coverage and plan-question passes, step guard and
  commit, refactor stage, two-pass review, repair cycle, direct fix, publication
  operations and the fail-closed refusal table. Use when a run must be opened,
  resumed, reviewed, verified or repaired, or when a refusal code must be read.
  Needs `skill:pablo-code-review` and `skill:find-pi-session`. [DO NOT] use
  without an entry ticket and a repository; the coordinator agent
  `atelier-master` drives it.
summary: "Runs one approved plan in pi under guard: planner dispatch, refactor stage, two-pass review."
---

# pablo-atelier

One run is one approved plan: one goal, the N steps the plan sealed, one state document, and the repositories its request declares, each on its own registered branch.
A run walks one chain, task → `goal.md` → `plan-dispatch` → coverage → run → draft PR. It writes no step of its own: the plan is the one `code-planner` returned and the run's coordinator
approved, and the review is `skill:pablo-code-review`.
It consumes the plan's closed `O<n>` options as given and asks nothing about them. A run never advances with the pi session closed; the scripts are stdlib only.

## Harness prerequisite

The exemption is the harness's; this skill declares it: the goal authority is the entry ticket the user names plus the findings of one analyst dispatch over it and the declared repositories, and the run's coordinator approves the plan within the goal's `areaScope`:

- **Approved run:** when the run's coordinator approved the plan and its `allowedPaths` were recorded in the run's state, the edits a plan step makes inside those paths are authorized by
  that approval and are not confirmed one by one. An edit to a file the plan does not name, or outside its paths, falls back to the general rule.
- **Irreversible operations in a run:** push, merge, rebase, deleting files and installing global packages are authorized by the decision seat under the run's guards, and only for the exact
  operation their receipt names. Uninstalling global packages always requires explicit human authorization and stays outside the run. Outside those guards, every operation keeps the general
  rule.
- **Run staging writes:** in a run, a dispatch may direct an agent to write its own report into the `reports/` directory of its session's artifact directory, and may direct an executor or
  the coordinator to write an artifact to the path its dispatch names inside the run's staging directory, outside the repository the run edits. In stage 0 and before `init`, the coordinator writes the goal document to `<artifacts-dir>/goal.md` and the decisions document to `<artifacts-dir>/decisions.md` inside the artifact directory of its own session. Those writes, and nothing else outside the
  repository, are authorized by the run; any other path outside the repository falls back to the general rule.

An operation whose post-state the probe cannot establish is `HUMAN_APPROVAL_REQUIRED`: a person reconciles it outside the run and the effect is never repeated. No merge: a run ends at a
draft pull request.

## Dependencies

- `skill:find-pi-session` resolves the artifact directory once: run its script with `--create` and use the printed path literally; exit `2` means unknown session: report and stop.
- `skill:pablo-code-review` runs each review round in mode `code-review`.
- Unmodified agents: `code-planner` (the plan of the run and the repair plan), `code-implementer` (each sealed step, `mode: tdd` or `mode: refactor`) and `analyst` (an open question).
- `atelier-master` is the run's coordinator: its frontmatter carries no uniform `thinking`, its task → thinking table gives each task class its level and the launcher applies that level per
  dispatch.
- `pablo-refactor` publishes the refactor stage the run opens once over the committed range.
- The entry contract: the entry of a run is a ticket the user names and `atelier-master` receives the ticket text and derives `goal.md` from the findings of one analyst over it and the declared repositories; the session hands over the ticket text, the repositories with their branches and base commits and the approved operations (possibly
  none). `G plan-dispatch --goal FILE` prints the dispatch for `code-planner`, carrying the line `validate: <command>` of `G plan-validate` over the plan path the agent appends and no
  `plan:` line; `code-planner` writes its report in its own session's `reports/` directory and answers with the path alone. The run's coordinator hands
  it over verbatim, reads the plan at the path `code-planner` returned, approves it, composes the schema-4 manifest and runs `init --plan <the returned path>`, whose flags and manifest shapes [references/commands.md](references/commands.md)
  publishes. A plan that leaves a success criterion uncovered, steps outside the area, crosses a forbidden path, carries a step without a seam or without tests, or carries a step not run by `agent: worker` that names more than one test line, is another dispatch to
  `code-planner`: the run never edits the bytes of a plan. Nothing else: `git` goes through the script; `gh` and `npm` only by approved operation.

## Run directory

- Resolve `<artifacts-dir>` with `skill:find-pi-session`; work in `<run-dir>` = `<artifacts-dir>/atelier/<runId>/`, beside the session, never inside the repository, and create it before
  `init`.
- `run.json` holds the state beside the sealed `repos: [{name, dir, branch, head}]` and the `workspaces` list in the same order, `request.json` the schema-4 manifest, `config.json` the
  frozen configuration, `review/` the rounds and `staging/` the sealed writes of an executor and of the coordinator named in [references/sequence.md](references/sequence.md). The approved
  plan's bytes live in `run.json` as `approvedPlanText`, bound by `approvedPlanSha256`.
- Every artifact `atelier-master` writes is read closed: [references/commands.md](references/commands.md) publishes the closed key set of each one beside the table `COORDINATOR_ARTIFACTS`
  that owns them, so a key outside that set is refused.
- `M` and `G` name the two invocations [references/commands.md](references/commands.md) defines; writers take `--request-id ID --expected-revision N` and every write receipt carries `state`,
  the projection `M status` prints, so the coordinator resumes from the receipt it already has.

## Commands

[references/commands.md](references/commands.md) holds the one table of commands with their flags, the exit codes and the blocks the coordinator delivers.

## The sequence

[references/sequence.md](references/sequence.md) holds the contract of each transition: read it before the first transition and for the one `next` names.

0. The goal document: in stage 0, `atelier-master` dispatches one `analyst` over the ticket text and the declared repositories, derives `goal.md` and `decisions.md` from that report, and `G plan-dispatch --goal FILE` validates the goal document before `init`.
1. Preconditions: the goal, the plan the run's coordinator approved, the schema-4 manifest with its `workspaces` list, the configuration, `G plan-dispatch` and the `G plan-validate` check of the plan path the planner returned.
2. `M init`: measures every declared repository, derives the steps of the plan, seals revision 1 and freezes `config.json`.
3. `M coverage-decide`, `M baseline`, `M plan-decide`: the coverage of the plan by the goal, the clean base check in every declared repository and the single batch of plan questions.
4. `M implement-start --step N`, then `M step-close [--step N]`: ready steps open by `dependsOn`, the report is sealed, the guard measures each repository and the commit lands on its
   registered branch without asking a model.
5. `M refactor-open`, `M refactor-decide`, `M refactor-plan`, then `M review-start` and `M review-record`: the refactor stage once, the review in at most two passes.
6. `M repair-open` and `M repair-start`, then `M verify`: the single repair cycle or the direct fix, then the containment and the check over the committed range of every declared repository.
7. Publication: the approved `push`, then `M pr-body`, then the approved `open-pr`; `M pr-body` projects the four sections `What this change does`, `Goal`, `Decisions taken` and `Checks` from the sealed `goalText` and `approvedPlanText`, with step numbers, criterion ids, findings, verdict and gate left out; a run that declares no publication closes with `M complete` from `verified`.

Hand-off: deliver each block a transition prints to the agent it names verbatim, one step per block, with no other override.

## Configuration

`init` freezes `<run-dir>/config.json`. Read [references/configuration.md](references/configuration.md) before any variable of the decision seat and on `DECISION_INVALID` or
`STORE_INCONSISTENT`.

## How a label is decided

Code computes each vote (`allow`, `deny`, `tie`) and the aggregate from the two `probabilities`. Read [references/decision-seat.md](references/decision-seat.md) before a decision command or
a decision receipt.

## Escalation

A discrepancy (two `deny` under threshold, a split or a tie) is resolved by `atelier-master` with `decision-resolve`; a lone vote under threshold after pass 2 goes to one `decision-analyst`
call; `Unverified` returns to `atelier-master`.

## Operations

Read [references/operations.md](references/operations.md) before `operation-open`, `operation-decide` or `operation-execute`: the closed vocabulary, the guard of each kind and the execution
rule live there. The mandatory commit of a step is not an operation of this contract.

## Fail closed

- Exit `2` is a wrong invocation, input, lock or store: correct it, or cut the evidence and repeat the same command.
- Exit `1` is a domain rejection with its receipt committed: read the code and act on it.
- A corrupt store is reported and the run stops: the script never resets, repairs or archives it.

[references/refusals.md](references/refusals.md) is the one home of the code → action table, and it states how an operation, `M pr-body`, the review and the repair commands act on the repository each one names.

## Never

- [NEVER] derive the plan, step, dispatch or ticket, choose a phase, open a round or rewrite a verdict.
- [NEVER] approve the goal, or edit the bytes of a plan: dispatch `code-planner` again instead.
- [NEVER] edit the goal document once init sealed its `goalSha256`: the run writes it in stage 0 and never edits the sealed goal.
- [NEVER] write the code of a step here.
- [NEVER] ask a person for a per-step, per-file, per-option or per-operation confirmation.
- [NEVER] dispatch before its opening transition, or override model, tools, timeout, thinking, skills or turns.
- [NEVER] loop subagents in a script.
- [NEVER] edit a script-written file: run document, configuration, dispatch, draft, report, manifest or receipt.
- [NEVER] add instructions to a review dispatch, restate a round, or review the diff here.
- [NEVER] accept a step whose seam is not confirmed as TDD.
- [NEVER] let a model, file or agent overturn a failed guard.
- [NEVER] run git or a destructive operation outside the contract or guarded `commit`, push another branch, ref or force.
- [NEVER] merge, or carry the run onto another branch.
- [NEVER] write a run artifact inside the repository; an agent's own report goes only to the `reports/` directory of its session's artifact directory, an executor or the coordinator writes only to a sealed staging path, and in stage 0 and before `init` the coordinator writes `<artifacts-dir>/goal.md` and `<artifacts-dir>/decisions.md` only to the artifact directory of its own session.
- [NEVER] persist a provider identity, key, credential, user, host or absolute path in a file.
- [NEVER] repeat a closed dispatch, review, decision, commit or step: resume from recorded state.
