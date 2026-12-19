## State and evidence
- Reached: DONE; stop=none; mode=tdd.
- S0 -> S1: cmd=none; evidence=step=fixture step; seam=S6 workflow-transitions.
- S1 -> S2: cmd=python3 -m pytest tests/atelier/test_workflow.py -q; evidence=runner=pytest; status=pass; passed=1; failed=0; skipped=0; total=1; failing_tests=none; assertion=none.
- S7 -> DONE: report=four_sections.

## Changed files
- src/example.py — created — the file the fixture step adds.

## Flags and open questions
- None

## Not verified
- consumers outside the affected suite (none): not run by this step; the full suite is the closing check.
