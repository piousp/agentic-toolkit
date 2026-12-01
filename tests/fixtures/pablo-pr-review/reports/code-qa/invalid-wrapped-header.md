## Code QA: feature/order-totals
diff: handed-in: /work/diff.patch

**Intent source:** pre-change baseline only; domain context: none loaded
**Blast radius:** applyDiscount to checkout, charge; not traced: none

### Findings (most severe first)
1. [BLOCK] src/order.ts:10-14: a discount larger than the subtotal produces a negative total
   Failure scenario: an order with subtotal 20.00 and a 25.00 discount code reaches
   applyDiscount; the subtraction is not clamped, so total = -5.00 and checkout()
   refunds the customer 5.00 on a new order.
   Premises: src/order.ts:10-14 (diff); src/checkout.ts:41 calls applyDiscount for every cart (1 hop, read)
   Lens: data
   Prescription: deterministic check - clamp the total at zero inside applyDiscount (expected value: 0 for subtotal 20.00 and discount 25.00).
2. [BLOCK] src/pay.ts:30-32: a retry after a gateway timeout charges
   the card twice
   Failure scenario: charge() times out after the gateway accepted the payment; the new retry loop
   calls charge() again with a fresh request id, so the customer is billed twice.
   Premises: src/pay.ts:30-32 (diff); src/gateway.ts:12 does not deduplicate requests (1 hop, read)
   Lens: concurrency
   Prescription: API change - charge(order, requestId) takes the idempotency key from the caller.
3. [LOW] src/pay.ts:31-33: the retry count is read from a mutable module variable
   Failure scenario: two tests in one process set retries to 0 and 3; the later test reads the earlier value and asserts on the wrong number of calls.
   Premises: src/pay.ts:31-33 (diff)
   Lens: regression

### Integration Coverage
- src/order.ts:10: PARTIAL (checkout with a discount code is tested, the discount above the subtotal is not)
- src/pay.ts:30: COVERED (charge_retries_after_timeout)
- (other changed paths): NOT COVERED (src/new-util.ts has no test)

### Open Questions / Doubts
- src/new-util.ts:5 - Does roundCents run for a 25.005 input? Impact: a one cent difference in totals - read the ticket section on rounding
- (no file) - Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner

### Verdict: BLOCK
Residual risk: src/new-util.ts is NOT COVERED.
