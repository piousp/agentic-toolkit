## Refactor Candidates: refactor/2026-01-01

### Scope
- Diff: git diff | Base: absent
- Files in scope: 3 | Context files read (1-hop): 1
- Coverage: complete
- Out of language scope: (none)

### Findings

#### [RF-1] A2 weak encapsulation: P1
- Evidence: `scripts/check_links.py:41` hands out the list it holds without a copy (1 occurrence)
- Anchored in scope: `scripts/check_links.py:41` (line in a changed hunk)
- Gate: passes; closest row N4 doesn't apply because the evidence line is inside the diff
- Refactor direction: hand the caller a copy of the internal list

#### [RF-2] A1 missing or misplaced abstractions: P2
- Evidence: `scripts/check_links.py:41` walks the tree the way `scripts/gen_index.py:73` does (2 occurrences)
- Anchored in scope: `scripts/check_links.py:41` (line in a changed hunk)
- Gate: passes; closest row N2 doesn't apply because both walks accept the same paths
- Refactor direction: reuse the existing walk helper

#### [RF-3] A3 poor data types: P3
- Evidence: `scripts/check_changelog.py:52` carries the parsed document as `dict` (1 occurrence)
- Anchored in scope: `scripts/check_changelog.py:52` (line in a changed hunk)
- Gate: passes; closest row N7 doesn't apply because the value crosses a signature
- Refactor direction: name the parsed document's shape

### Unresolved (needs out-of-scope evidence)
- (none)

### Filtered out
- (none)

### Summary: 3 candidates (1 P1, 1 P2, 1 P3), 0 unresolved, 0 filtered out
