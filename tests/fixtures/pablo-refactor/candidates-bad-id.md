## Refactor Candidates: refactor/2026-01-01

### Findings

#### [CAND-1] A2 weak encapsulation: P1
- Evidence: `scripts/check_links.py:41` walks the tree the way `scripts/gen_index.py:73` does

#### [RF-2] A1 missing or misplaced abstractions: P2
- Evidence: `scripts/check_overlap.py:88` parses the response in one branch
