## Code QA: feature/order-totals
diff: handed-in: /work/diff.patch
diff: handed-in: /work/diff.patch

### Findings (most severe first)
1. [BLOCK] src/order.ts:10-14: a discount larger than the subtotal produces a negative total
   Failure scenario: subtotal 20.00 with a 25.00 discount reaches applyDiscount unclamped, so total = -5.00.
   Premises: src/order.ts:10-14 (diff)
   Lens: data
   Prescription: deterministic check - clamp the total at zero inside applyDiscount (expected value: 0).
2. [BLOCK] src/pay.ts:30-32: a retry after a gateway timeout charges the card twice
   Failure scenario: charge() times out after the gateway accepted the payment and the retry bills the card again.
   Lens: concurrency
   Premises: src/pay.ts:30-32 (diff)
   Prescription: API change - charge(order, requestId) takes the idempotency key from the caller.
4. [BLOCK] src/pay.ts:31-33: the retry count is read from a mutable module variable
   Failure scenario: two tests in one process set retries to 0 and 3; the later test reads the earlier value.
   Premises: src/pay.ts:31-33 (diff)
   Lens: regression
   Prescription: API change - read the retry count from the constructor argument.

### Integration Coverage
- src/order.ts:10: PARTIAL (checkout with a discount is tested, the clamp is not)
- (other changed paths): NOT COVERED (src/pay.ts has no retry test)

### Open Questions / Doubts
- (none)

### Verdict: BLOCK
Residual risk: src/pay.ts is NOT COVERED.
