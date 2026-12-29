# Repair plan

## PLAN

The step of the repair sits in the fenced block below.

## TECHNICAL

### Contracts (signatures only, no bodies)

The repair publishes no new signature.

## Test plan (lines verbatim)

| T34 | S6 workflow-transitions | the repair raises the finding the review reported | the reported finding -> the raised finding | accepted | WorkflowTest |

## Steps

```atelier-steps
1. Raise the finding the review reported, mode: tdd — where: src — covers: M1 — depends on: none — seam: S6 workflow-transitions — tests: T34 → verify: python3 -m pytest tests/atelier/test_workflow.py -q
```
