## PLAN

Mode: diff | diff: refactor/2026-01-01 | sealed: 0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0 | candidates: 2

Lens: refactor.

| Candidate | Category | Priority | Disposition |
|---|---|---|---|
| RF-1 | A2 weak encapsulation | P1 | dispatched — step 1 |
| RF-2 | A1 missing or misplaced abstractions | P2 | deferred P2 — deferred-by-plan: the fix needs production outside the frozen selector |

Disposition check: 2 received, 1 dispatched, 1 deferred, dispatched + deferred = 2.

1. Hand the caller a copy of the internal list — where: scripts/check_links.py:41 — covers: RF-1 — depends on: none — seam: CheckLinks.walk (public) — tests: T1 — structure_check: none → verify: `python3 -m pytest tests/checks -q` exits 0
