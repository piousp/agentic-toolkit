## Tests Review: feature/order-totals
diff: handed-in: @WORK@/diff.patch
suite: run: npm test (exit 1, 4s)
red: 1 test failing; unattributed: no stale reference found

### Findings
1. [BLOCK] tests/checkout.spec.ts:14: the assertion still reads the currency the diff dropped from the signature
   Evidence: `expect(total(items, "USD")).toBe(20)` at tests/checkout.spec.ts:14, read in this run
   Mutation: none exists: the expected literal is the total of a one-currency cart, so the assertion passes whatever total returns
   Fix: assert the total of a two-currency cart in the currency the order now carries.
2. [HIGH] src/new-util.ts:2: the rounding boundary has no test and the scale is hard-coded
   Evidence: `Math.round(value * 100) / 100` at src/new-util.ts:2, read in this run
   Mutation: src/new-util.ts:2: `Math.round` → `Math.floor` → no assertion of the suite fails
   Fix: assert that 25.005 rounds up to 25.01.

### Tests
No tests in the diff.

### Gaps
- (no gaps)

### Open Questions
- (none)

### Verdict: BLOCK
- Residual risk: src/new-util.ts changed with no test that a mutation of it reddens.
