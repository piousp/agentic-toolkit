---
skill: "pablo-code-review"
target: "https://git.example.test/acme/widget/pull/12"
round: 1
head_sha: "0123456789abcdef0123456789abcdef01234567"
verdict: "BLOCK"
items: [{"id": "B1", "location": "src/pay.ts:30-32", "severity": "BLOCK", "title": "a retry after a gateway timeout charges the card twice"}, {"id": "H1", "location": "src/order.ts:12", "severity": "HIGH", "title": "The catch block returns an empty total"}, {"id": "L1", "location": "src/order.ts:15", "severity": "LOW", "title": "Branch a | b can be one lookup"}, {"id": "L2", "location": "src/pay.ts:31-33", "severity": "LOW", "title": "the retry count is read from a mutable module variable"}, {"id": "N1", "location": "src/new-util.ts:3", "severity": "NIT", "title": "Rename tmp to roundedCents"}, {"id": "G1", "location": "src/order.ts:10", "severity": "GAP", "title": "checkout with a discount code is tested, the discount above the subtotal is not"}, {"id": "G2", "location": "—", "severity": "GAP", "title": "src/new-util.ts has no test"}, {"id": "Q1", "location": "src/new-util.ts:5", "severity": "QUESTION", "title": "Does roundCents run for a 25.005 input? Impact: a one cent difference in totals - read the ticket section on rounding"}, {"id": "Q2", "location": "src/new-util.ts:5", "severity": "QUESTION", "title": "Mutable internals escaping: missing fact: whether another module mutates the returned array"}, {"id": "Q3", "location": "src/other.ts:7", "severity": "QUESTION", "title": "The exported signature drops a parameter its caller still passes"}, {"id": "Q4", "location": "—", "severity": "QUESTION", "title": "Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner"}]
prior: []
---

# PR review: https://git.example.test/acme/widget/pull/12

- Round: r1 (head 0123456)
- Verdict: BLOCK (1 block, 1 high, 0 medium, 2 low, 1 nit, 2 gap, 4 question; FYI not counted: 2)
- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, refactor-planner 1 candidates, 1 unresolved
- Objectives:
  1. Clamp discounts so an order total never goes below zero.
  2. Retry failed payments without charging the card twice.

## Flow
```mermaid
flowchart TD
  n1["src/new-util.ts: new rounding helper (N1, Q1, Q2)"]
  n2["src/order.ts: order total calculation (H1, L1, G1)"]
  n3["src/pay.ts: payment retry (B1, L2)"]
  n2 -->|uses| n1
  n3 --> n2
```

## Findings
| ID | Severity | Location | Sources | Title |
|---|---|---|---|---|
| B1 | BLOCK | src/pay.ts:30-32 (+2) | code-qa, refactor-planner | a retry after a gateway timeout charges the card twice |
| H1 | HIGH | src/order.ts:12 (+1) | code-qa, code-reviewer | The catch block returns an empty total |
| G1 | GAP | src/order.ts:10 | code-qa | checkout with a discount code is tested, the discount above the subtotal is not |
| G2 | GAP | — | code-qa | src/new-util.ts has no test |

### FYI (not counted)
- F1 —: A dependency version moved in the lockfile (code-reviewer)
- F2 —: Data: package cycle between src/order.ts and src/other.ts (code-reviewer)

## Explanation
### B1 BLOCK src/pay.ts:30-32: a retry after a gateway timeout charges the card twice
Sources: code-qa #1 (BLOCK); refactor-planner RF-1 (P1)
Locations: src/pay.ts:30, src/pay.ts:30-32, src/pay.ts:44

```ts
+    if (receipt.ok) return receipt;
+  }
   return failed(order);
```

**code-qa #1**
- Failure scenario: charge() times out after the gateway accepted the payment; the new retry loop calls charge() again with a fresh request id, so the customer is billed twice.
- Premises: src/pay.ts:30-32 (diff); src/gateway.ts:12 does not deduplicate requests (1 hop, read)
- Lens: concurrency
- Prescription: API change - charge(order, requestId) takes the idempotency key from the caller.

**refactor-planner RF-1**
- Category: A1 Structural duplication (same algorithm, different type)
- Priority: P1
- Evidence: `src/pay.ts:30`, `src/pay.ts:44` (2 occurrences, identical modulo type: `InvoiceLine` vs `RefundLine`; count: `grep -rnF "line.amount * line.quantity" --include='*.ts' src/` -> 2 hits)
- Gate: passes; closest row N2 doesn't apply because both copies apply the same line-total rule over the same two fields, so a change to that rule changes both
- Refactor direction: one line-total function generic over a line type carrying `amount` and `quantity` (direction only, never the how)

The retry path builds a new idempotency key on every attempt. A timeout after a successful charge therefore looks like a failure and the charge is repeated.

Example: The first charge succeeds at the gateway but the response times out, the retry sends a new key, and the card is charged a second time.

Suggested fix:
```ts
const requestId = idempotencyKey(order.id);
for (let attempt = 0; attempt < retries; attempt++) {
  const receipt = await gateway.charge(order.total, requestId);
  if (receipt.ok) return receipt;
}
```

> Draft comment: If the gateway times out after a charge succeeds, the retry sends a new idempotency key and the customer pays twice. Could we create the key once per order and reuse it on every retry attempt, timeouts included, so the gateway deduplicates?

### H1 HIGH src/order.ts:12: The catch block returns an empty total
Sources: code-qa #2 (MEDIUM); code-reviewer F2 (Major)
Locations: src/order.ts:10-14, src/order.ts:12

```ts
+    return 0;
```

**code-qa #2**
- Failure scenario: an order with subtotal 20.00 and a 25.00 discount code reaches applyDiscount; the subtraction is not clamped, so total = -5.00 and checkout() refunds the customer 5.00 on a new order.
- Premises: src/order.ts:10-14 (diff); src/checkout.ts:41 calls applyDiscount for every cart (1 hop, read)
- Lens: data

**code-reviewer F2**
- Section: Error Handling & Resources
- Rule: Error Handling & Resources, swallowed error
- Evidence: `catch (e) { return 0; }` at src/order.ts:12, read in this run
- Trigger: a failing price lookup reaches the catch block
- Impact: the order is stored with a total of 0 and the customer is not charged
- Fix: rethrow the error or return a failed result the caller checks
- Gate: none

The catch block swallows the error and returns an empty total, so a failing order looks like a free one.

Example: A malformed line item throws inside the try block and the order page shows a total of zero.

Suggested fix:
```ts
try {
  return subtotal - discountFor(code);
} catch (e) {
  throw new PricingError(order.id, e);
}
```

Already raised by jdoe (https://git.example.test/acme/widget/pull/12#discussion_r9001, open)

> Draft comment: +1, same concern as jdoe above. Could we rethrow after logging so the order page shows the failure?

### G1 GAP src/order.ts:10: checkout with a discount code is tested, the discount above the subtotal is not
Sources: code-qa coverage line 1 (PARTIAL)

```ts
+    return subtotal - discountFor(code);
```

**code-qa coverage line 1**
- Status: PARTIAL

No test covers a discount larger than the subtotal, which is the case the clamp was added for.

Suggested fix:
```ts
test("a discount above the subtotal leaves a total of zero", () => {
  expect(applyDiscount(order({ subtotal: 2000 }), code(2500))).toBe(0);
});
```

> Draft comment: Could we add a test where the discount is larger than the subtotal, since that is the case the clamp was added for?

### G2 GAP —: src/new-util.ts has no test
Sources: code-qa coverage line 3 (NOT COVERED)

**code-qa coverage line 3**
- Status: NOT COVERED

The new rounding helper has no test at all.

Suggested fix:
```ts
test("roundCents keeps two decimals", () => {
  expect(roundCents(25.005)).toBe(25.01);
});
```

> Draft comment: Could the rounding helper get a test for a value with more than two decimals?

## Not shown
Items outside the tiers this report shows by default. Ask for any of them:
- LOW: 2 items (L1, L2); ask "show the LOW items"
- NIT: 1 item (N1); ask "show the NIT items"
- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"
