# coding

Agents that plan a change to code and then carry it out: public contracts,
design decisions, test seams and ordered steps. The category names the
deliverable, not the language or the framework, so a plan about a Go service
and a plan about a TypeScript one land in the same place.

General task, research and writing plans belong to `general`.

## Two planners, one file

`code-planner` and `refactor-planner` can both plan a change to the same file: one changes behavior,
the other keeps it and changes structure. `code-planner` never plans a restructure whose behavior
stays the same, and `refactor-planner` never plans new behavior. When both have a plan over the same
paths, the behavior change lands first and the structural plan reads the result; a structural step
dispatched against a file the behavior plan is still changing reaches the executor as a
contradiction between the plan and the tree, which the run names in `Flags` instead of resolving.
The caller, not either planner, decides that order; both guides state it beside the refusal that
routes the work here, and neither plan widens the other's writing set.

A rename, a reformat or another mechanical edit with no decision in it goes to neither planner: it
is an edit.

## The flow

The six agents here form two independent pipelines, and no step of one feeds
the other. The first turns an objective into a change, runs its steps and sends
the diff that comes out of it to three read-only passes; the second turns a
scope to restructure into a plan of its own, and ends at commit.

```mermaid
flowchart TD
    S(["1. start: objective, ticket or change"]) --> P1[["2. code-planner: read-only, never changes state"]]
    P1 --> A1[/"3. PLAN + TECHNICAL: steps, test plan, seams proposed"/]
    A1 --> H1{"4. caller confirms the seams?"}
    H1 -->|"still proposed"| A1
    H1 -->|"seam confirmed: seam"| P2[["5. code-implementer, mode: tdd: one step"]]
    P2 --> C1[/"6. evidence: red, green, affected suite, verify, four-section report"/]
    C1 --> H2{"7. steps left in the plan?"}
    H2 -->|"yes, next step"| P2
    H2 -->|"no"| J0((" "))
    J0 --> P3[["8. code-reviewer: findings by severity, evidence verified"]]
    J0 --> P4[["9. code-qa: behavior bugs, remedy per BLOCK or HIGH"]]
    J0 --> P5[["10. tests-reviewer: the tests of the diff, the mutation that turns each red"]]
    P3 --> J1((" "))
    P4 --> J1
    P5 --> J1
    J1 --> C2[/"11. three reports: severity index, remedy, seam, coverage manifest"/]
    C2 --> H3{"12. BLOCK or HIGH left?"}
    H3 -->|"yes: the finding is the seam"| P6[["13. code-implementer: one fix, caller-named seam"]]
    P6 -->|"the diff again"| J0
    H3 -->|"no"| E1(["14. end: commit, or the next objective"])
```

The refactor pipeline starts from a scope instead of an objective, and it ends
at commit as well:

```mermaid
flowchart TD
    R(["1. start from a scope to restructure"]) --> D1[["2. refactor-planner, mode: detect<br/>selector: sealed diff or declared area"]]
    D1 --> C3[/"3. candidate block: RF-n rows, category, evidence, priority"/]
    C3 --> H4{"4. caller selects candidates?"}
    H4 -->|"selected set"| P7[["5. refactor-planner, mode: plan<br/>one disposition per candidate"]]
    H4 -->|"none"| E0(["6. end: nothing to plan"])
    P7 --> A2[/"7. PLAN + TECHNICAL: steps, test plan, seams proposed"/]
    A2 --> H5{"8. caller confirms the seams?"}
    H5 -->|"still proposed"| A2
    H5 -->|"seam confirmed: seam"| P8[["9. code-implementer, mode: refactor: one step"]]
    P8 --> C4[/"10. evidence: the structure the step declares, or the behavior it preserves"/]
    C4 --> H6{"11. steps left in the plan?"}
    H6 -->|"yes, next step"| P8
    H6 -->|"no"| E2(["12. end: commit"])
```

The diagram follows ISO 5807, and the number in front of each label is the box
number. Every shape there stands for one of its symbols:

| ISO 5807 symbol | Shape | What it marks here |
|---|---|---|
| Terminator | `(["1. ..."])` | the start and the end of a pipeline |
| Predefined process | `[["2. ..."]]` | one dispatch to an agent whose prompt lives in its own `AGENT.md` |
| Data | `[/"4. ..."/]` | the artifact a step hands over |
| Decision | `{"5. ..."}` | a gate, including the two the caller holds |
| Junction | `((" "))` | where the review passes split from the flow and meet again |

Two of its symbols have no shape in the diagram language: parallel mode, a pair
of horizontal lines, is drawn as the junction the three reviewers share, and the
document, a wavy bottom edge, is drawn as data.

The two pipelines share the shape of their gate, not their steps. Detection
seals the candidates it finds and the caller selects the set that travels; the
plan mode turns that set into steps, and those steps run through
`code-implementer` one at a time in `mode: refactor`, each with its test line and
its `verify:`. The change pipeline holds the same gate between `code-planner` and
the implementer, whose steps run in `mode: tdd`. The planner never confirms its
own seams and the implementer never reopens the plan, so the seam is the
caller's decision in both, and each pipeline holds one decision the other does
not: which candidates to plan.

When the last step is done, the diff goes to three read-only passes at once.
`code-reviewer` reports quality and style violations against its checklist,
`code-qa` hunts behavior bugs, closing every BLOCK or HIGH finding with the
remedy that prevents it: the API change that makes the error inexpressible, the
deterministic check that catches it, or a regression test with its seam, and
`tests-reviewer` judges the tests that exercise the diff at every level, naming for each one
the mutation that turns it red and the oracle that keeps it independent of the
code it exercises. None reads another's report and none modifies the diff, so a
fix is a new dispatch to `code-implementer` with the finding as the seam it has
to observe, and the diff returns to all three passes. A MEDIUM, LOW or NIT never
opens one.

The change pipeline ends at commit. It carries no arrow into detection: a change
that leaves structural debt behind is a scope the caller brings to the refactor
pipeline. The review pass that follows a refactor is the one of the change
pipeline, run over the refactored diff, and it is not drawn here.

The list is in [`../README.md`](../README.md), generated from each `AGENT.md`.
Rules for adding one are in [`../AGENTS.md`](../AGENTS.md).
