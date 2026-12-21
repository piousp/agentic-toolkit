## Tests Review: feature/pay-totals
diff: handed-in: /work/diff.patch
suite: run: npm test (exit 1, 12s)
red: 2 tests failing; unattributed: no stale reference found

### Findings
1. [BLOCK] tests/pricing/QuoteTotalTest.kt:52: the assertion only checks that a total came back
   Evidence: `assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run
   Mutation: none exists: swapping the multiplicands at src/pricing/QuoteTotal.kt:40 leaves a non-null total
   Fix: assert the total of the worked example in the specification.
2. [MEDIUM] tests/pay/RetryTest.kt:31: the test reads the module counter instead of the calls the client saw
   Evidence: `retries.get()` at tests/pay/RetryTest.kt:31, read in this run
   Mutation: src/pay/Retry.kt:31: `attempts < 3` → `attempts < 2` → assertEquals(2, attempts) still passes
   Fix: count the calls on the client double and assert that number.

### Tests
Tests judged: 2 (0 outside the diff)
| # | Test | Mutation | Assertion | Verdict |
|---|---|---|---|---|
| 1 | tests/pay/RetryTest.kt:48 retriesOnceAfterTimeout | src/pay/Retry.kt:31: `attempts < 3` → `attempts < 1` | assertEquals(2, client.calls) fails | SKIPPED |

### Gaps
- [HIGH] src/pay/Retry.kt:44: a gateway timeout on the last attempt → the failure is surfaced, not swallowed (branch)

### Open Questions
- (none)

### Verdict: BLOCK
- Residual risk: the suite is red for two failures no stale reference explains.
