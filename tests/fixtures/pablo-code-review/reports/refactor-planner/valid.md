## Refactor Candidates: feature/pay-totals

### Scope
- Diff: caller-supplied | Base: main
- Files in scope: 4 | Context files read (1-hop): 2
- Coverage: complete
- Out of language scope: docs/old.md

### Findings

#### [RF-1] A1 Structural duplication (same algorithm, different type): P1
- Evidence: `src/pay.ts:30`, `src/pay.ts:44` (2 occurrences, identical modulo type: `InvoiceLine` vs `RefundLine`; count: `grep -rnF "line.amount * line.quantity" --include='*.ts' src/` -> 2 hits)
- Anchored in scope: `src/pay.ts:30-32` (added hunk)
- Gate: passes; closest row N2 doesn't apply because both copies apply the same line-total rule
  over the same two fields, so a change to that rule changes both
- Refactor direction: one line-total function generic over a line type carrying `amount` and `quantity` (direction only, never the how)

#### [RF-2] A3 null as domain absence: P3
- Evidence: `src/a.ts:4`, `src/b.ts:9-12` (2 guards on the same producer's result; count: `grep -rnF ".findCustomerById(" --include='*.ts' src/` -> 2 hits)
- Anchored in scope: `src/a.ts:4`, `src/b.ts:9-12` (both added hunks)
- Gate: passes; closest row N6 doesn't apply because the absence is guarded at 2 call sites, not one
- Refactor direction: make the absence a case of the return type instead of `null` (direction only, never the how)

### Unresolved (needs out-of-scope evidence)
- [RF-U1] A2 Mutable internals escaping at `src/new-util.ts:5`, missing fact: whether another module mutates the returned array, resolves
  via: grep across repos for callers of `readItems`

### Filtered out
- A1 Business-rule duplication at `src/order.ts:2`, filtered by N9 (the other copy, if any, lives in another repository; not checkable from this scope)
- A4 Duplicated dispatch over the same discriminator at `src/order.ts:20`, below threshold (1 dispatch site; needs 2);
  copies differ: the second site handles one variant fewer

### Summary: 2 candidates (1 P1, 0 P2, 1 P3), 1 unresolved, 2 filtered out
