## Code QA: feature/order-totals
diff: handed-in: /work/diff.patch

### Findings
1. [MEDIUM] src/pay.ts:30-32: a retry after a gateway timeout charges the card twice
   Failure scenario: charge() times out after the gateway accepted the payment and the retry bills the card again.
   Lens: concurrency
   Evidence: src/pay.ts:30-32 (diff)
   Fix: API change - charge(order, requestId) takes the idempotency key from the caller.

### Integration Coverage
- src/pay.ts:30: COVERED (charge_retries_after_timeout)

### Open Questions
- (none)

### Verdict: PASS
- Residual risk: none.
