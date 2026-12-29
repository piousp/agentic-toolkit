# Refactor plan

## PLAN

The step of the refactor sits in the fenced block below.

## TECHNICAL

### Contracts (signatures only, no bodies)

The refactor publishes no new signature.

## Test plan (lines verbatim)

| T286 | S6 workflow-transitions | the refactor names the repeated base of the run once | the refactored transitions -> the same transitions | accepted | WorkflowTest |

## Steps

```atelier-steps
1. Name the repeated base of the run once, mode: refactor — where: src — covers: RF-1 — depends on: none — seam: S6 workflow-transitions — tests: T286 → verify: python3 -m pytest tests/atelier/test_workflow.py -q
```
