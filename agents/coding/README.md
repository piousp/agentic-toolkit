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

The six agents here form one loop: an objective becomes a plan, the plan runs
one step at a time, the change that comes out of it survives three read-only
passes, and a change that leaves structural debt behind ends in a refactor of
what it just wrote.

```mermaid
flowchart TD
    S(["1. start: objective, ticket or change"]) --> P1[["2. code-planner: read-only, never changes state"]]
    S --> D1[["3. refactor-planner, mode: detect<br/>selector: sealed diff or declared area"]]
    D1 --> C1[/"4. candidate block: RF-n rows, category, evidence, priority"/]
    C1 --> H1{"5. caller selects candidates?"}
    H1 -->|"selected set"| P2[["6. refactor-planner, mode: plan<br/>one disposition per candidate"]]
    H1 -->|"none"| E0(["7. end: nothing to plan"])
    P2 --> A1[/"8. PLAN + TECHNICAL: steps, test plan, seams proposed"/]
    P1 --> A1
    A1 --> H2{"9. caller confirms the seams?"}
    H2 -->|"still proposed"| A1
    H2 -->|"seam confirmed: seam"| P3[["10. code-implementer: one step,<br/>mode tdd or refactor"]]
    P3 --> C2[/"11. evidence: red, green, affected suite,<br/>verify, four-section report"/]
    C2 --> H3{"12. steps left in the plan?"}
    H3 -->|"yes, next step"| P3
    H3 -->|"no"| J0((" "))
    P6 -->|"the diff again"| J0
    J0 --> P4[["13. code-reviewer: findings by severity,<br/>evidence verified"]]
    J0 --> P5[["14. code-qa: behavior bugs,<br/>remedy per BLOCK or HIGH"]]
    J0 --> P7[["15. tests-reviewer: the tests of the diff,<br/>the mutation that turns each red"]]
    P4 --> J1((" "))
    P5 --> J1
    P7 --> J1
    J1 --> C3[/"16. three reports: severity index,<br/>remedy, seam, coverage manifest"/]
    C3 --> H4{"17. BLOCK or HIGH left?"}
    H4 -->|"yes: the finding is the seam"| P6[["18. code-implementer: one fix,<br/>caller-named seam"]]
    H4 -->|"no"| H5{"19. structural debt in this change?<br/>default: yes"}
    H5 -->|"yes"| D1
    H5 -->|"no, confirmed"| E1(["20. end: commit, or the next objective"])
```

The diagram follows ISO 5807, and the number in front of each label is the box
number. Every shape there stands for one of its symbols:

| ISO 5807 symbol | Shape | What it marks here |
|---|---|---|
| Terminator | `(["1. ..."])` | the start and the two ends |
| Predefined process | `[["2. ..."]]` | one dispatch to an agent whose prompt lives in its own `AGENT.md` |
| Data | `[/"4. ..."/]` | the artifact a step hands over |
| Decision | `{"5. ..."}` | a gate, including the two the caller holds |
| Junction | `((" "))` | where the review passes split from the flow and meet again |

Two of its symbols have no shape in the diagram language: parallel mode, a pair
of horizontal lines, is drawn as the junction the three reviewers share, and the
document, a wavy bottom edge, is drawn as data.

Two lanes feed the same plan. A change to code goes straight to the planner; a
refactor passes through the detection mode first, and only the candidates the
caller selects reach the plan mode. The steps of either plan run through the
implementer one at a time, each with its test line and its `verify:`, and the
caller approves the seams before a step is dispatched. The planner never
confirms its own seams and the implementer never reopens the plan, so the two
decisions in the loop are the caller's: which candidates to plan and which
seams to confirm.

When the last step is done, the diff goes to three read-only passes at once.
`code-reviewer` reports quality and style violations against its checklist,
`code-qa` hunts behavior bugs, closing every BLOCK or HIGH finding with the
remedy that prevents it: the API change that makes the error inexpressible, the
deterministic check that catches it, or a regression test with its seam, and
`tests-reviewer` judges the tests the diff adds or modifies, naming for each one
the mutation that turns it red and the oracle that keeps it independent of the
code it exercises. None reads another's report and none modifies the diff, so a
fix is a new dispatch to `code-implementer` with the finding as the seam it has
to observe, and the diff returns to all three passes. A Minor or a Nit never
opens one.

The loop closes on the refactor. A change that leaves structural debt becomes
the selector of a second detection run, its candidates are sealed as the first
ones were, and the steps the caller selects return to the implementer in
`mode: refactor`, where the structure is declared and its test is the
architecture assertion or the characterization test that holds it. The gate
defaults to yes: the caller closes the loop only by confirming that nothing is
left to restructure.

The list is in [`../README.md`](../README.md), generated from each `AGENT.md`.
Rules for adding one are in [`../AGENTS.md`](../AGENTS.md).
