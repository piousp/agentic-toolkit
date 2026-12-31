# pablo-atelier

The runbook and the five scripts of one atelier run, from the entry ticket a person names, through the goal
document the run writes from it in stage 0, to the draft pull request that closes it. The coordinator agent
`atelier-master` drives a run: it reads the state, runs the scripts, dispatches the agents of each stage
and settles the questions its decision seat leaves open. An agent loads [`SKILL.md`](./SKILL.md); this
file is the guide for a person.

## Documents

- [`SKILL.md`](./SKILL.md): the role of a run, the harness authority, the dependencies and the never list.
- [`references/sequence.md`](references/sequence.md): the contract of each transition and the sealed staging paths.
- [`references/commands.md`](references/commands.md): the one table of commands with their flags, the exit codes and the artifacts the coordinator writes.
- [`references/decision-seat.md`](references/decision-seat.md): the vote, the two passes and the resolution of the coordinator.
- [`references/operations.md`](references/operations.md): the closed operation vocabulary, the guard of each kind and the execution rule.
- [`references/configuration.md`](references/configuration.md): the decision environment, the frozen configuration and what a receipt records.
- [`references/refusals.md`](references/refusals.md): the action each refusal code takes.

## The run

```mermaid
flowchart LR
    G([goal.md, written by the run in stage 0 from the entry ticket]) --> I([init])
    I --> CV{coverage-decide}
    CV -->|deny| X[fail closed]
    CV -->|allow| B[baseline]
    B --> Q{planQuestions open?}
    Q -->|yes| P[plan-decide]
    Q -->|no| IM[implement-start]
    P --> IM
    IM --> SC[step-close, no model]
    SC -->|red guard| X
    SC -->|green| RF[refactor-open, refactor-decide, refactor-plan]
    RF --> R[review-start, at most two passes]
    R -->|clean| V[verify]
    R -->|blocking first pass| RP[repair-open, repair-start]
    RP --> SC
    R -->|blocking second pass| FX[repair-start, direct fix]
    FX --> SC
    V -->|green| D([complete])
    D -->|approved| O[push, pr-body, open-pr]
```

## Layout

```text
skills/coding/pablo-atelier/
  SKILL.md, README.md
  references/  commands.md, configuration.md, decision-seat.md, operations.md, refusals.md, sequence.md
  scripts/     atelier_goal.py, atelier_kernel.py, atelier_decision.py, atelier_machine.py, atelier_pr_body.py
```

The scripts are siblings with no package and no third dependency, and the tests live under `tests/atelier/` with their fixtures under `tests/fixtures/pablo-atelier/`.
