---
skill: "pablo-code-review"
target: "https://git.example.test/acme/widget/pull/12"
round: 1
head_sha: "0123456789abcdef0123456789abcdef01234567"
verdict: "BLOCK"
prior: []
---

# Verdict: BLOCK (1 block, 2 high, 0 medium, 2 low, 1 nit, 2 gap, 5 question; FYI not counted: 2)

## [Open the interactive version (HTML)](./acme-widget-pr12-r1.html)

- Round: r1 (head 0123456)
- PR review: https://git.example.test/acme/widget/pull/12
- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, tests-reviewer UNSOUND, refactor-planner 1 candidates, 1 unresolved
- Objectives:
  1. Clamp discounts so an order total never goes below zero.
  2. Retry failed payments without charging the card twice.

## Flow
```mermaid
flowchart TD
  n1["new-util.ts: new rounding helper (H1, N1, Q1, Q2)"]
  n2["order.ts: order total calculation (H2, L1, G1)"]
  n3["pay.ts: payment retry (B1, L2)"]
  n2 -->|uses| n1
  n3 --> n2
```

## Findings
| ID | Severity | Location | Sources | Title |
|---|---|---|---|---|
| B1 | BLOCK | [pay.ts:30-32](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L30-L32) (+2) | code-qa, refactor-planner | a retry after a gateway timeout charges the card twice |
| H1 | HIGH | [new-util.ts:2](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/new-util.ts#L2) | tests-reviewer | the rounding boundary has no test and the scale is hard-coded |
| H2 | HIGH | [order.ts:12](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/order.ts#L12) (+1) | code-qa, code-reviewer | The catch block returns an empty total |
| L1 | LOW | [order.ts:15](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/order.ts#L15) | code-reviewer | Branch a \| b can be one lookup |
| L2 | LOW | [pay.ts:31-33](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L31-L33) | code-qa | the retry count is read from a mutable module variable |
| N1 | NIT | [new-util.ts:3](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/new-util.ts#L3) | code-reviewer | Rename tmp to roundedCents |
| G1 | GAP | [order.ts:10](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/order.ts#L10) | code-qa | checkout with a discount code is tested, the discount above the subtotal is not |
| G2 | GAP | — | code-qa | src/new-util.ts has no test |
| Q1 | QUESTION | [new-util.ts:5](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/new-util.ts#L5) | code-qa | Does roundCents run for a 25.005 input? Impact: a one cent difference in totals - read the ticket section on rounding |
| Q2 | QUESTION | [new-util.ts:5](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/new-util.ts#L5) | refactor-planner | Mutable internals escaping: missing fact: whether another module mutates the returned array |
| Q3 | QUESTION | [other.ts:7](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/other.ts#L7) | code-reviewer | The exported signature drops a parameter its caller still passes |
| Q4 | QUESTION | [checkout.spec.ts:14](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/tests/checkout.spec.ts#L14) | tests-reviewer | the assertion still reads the currency the diff dropped from the signature |
| Q5 | QUESTION | — | code-qa | Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner |

### FYI (not counted)
| ID | Location | Sources | Title |
|---|---|---|---|
| F1 | — | code-reviewer | A dependency version moved in the lockfile |
| F2 | — | code-reviewer | Data: package cycle between src/order.ts and src/other.ts |

## Explanation
### B1 BLOCK pay.ts:30-32: a retry after a gateway timeout charges the card twice
Sources: code-qa #1 (BLOCK); refactor-planner RF-1 (P1)
Locations: [pay.ts:30](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L30), [pay.ts:30-32](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L30-L32), [pay.ts:44](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L44)

```ts
+    if (receipt.ok) return receipt;
+  }
   return failed(order);
```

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

---

### H1 HIGH new-util.ts:2: the rounding boundary has no test and the scale is hard-coded
Sources: tests-reviewer #2 (HIGH)

```ts
+  return Math.round(value * 100) / 100;
```

The new rounding helper carries the only arithmetic rule the diff adds and no test pins its boundary.

Example: roundCents returns 25.00 for a 25.005 input and no test of the suite notices, so an invoice total lands one cent below the ticket rule.

Suggested fix:
```ts
test("roundCents rounds a half cent up", () => {
  expect(roundCents(25.005)).toBe(25.01);
});
```

> Draft comment: `Math.round(value * 100) / 100` never gets an assertion: flipping it to `Math.floor` leaves the suite green. Could we assert that 25.005 rounds up to 25.01?

---

### H2 HIGH order.ts:12: The catch block returns an empty total
Sources: code-qa #2 (MEDIUM); code-reviewer F2 (Major)
Locations: [order.ts:10-14](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/order.ts#L10-L14), [order.ts:12](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/order.ts#L12)

```ts
+    return 0;
```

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

> Draft comment: The catch block turns a failed price lookup into a total of zero, so the customer is not charged and the order page looks free. Could we rethrow after logging so the failure reaches the caller?

---

### L1 LOW order.ts:15: Branch a | b can be one lookup
Sources: code-reviewer F3 (Minor)

Two branches pick a value that one table lookup would give.

Suggested fix:
```ts
const rate = rates[kind] ?? 0;
```

> Draft comment: Maybe this branch can become one lookup in a small table keyed by tier?

---

### L2 LOW pay.ts:31-33: the retry count is read from a mutable module variable
Sources: code-qa #3 (LOW)

```ts
+  }
   return failed(order);
 }
```

The retry count is a mutable module variable, so two callers can change each other's behavior.

> Draft comment: Maybe pass the retry count in as a parameter instead of reading the module variable?
> ```ts
> function retry(count: number): number {
>   return count;
> }
> ```

---

### N1 NIT new-util.ts:3: Rename tmp to roundedCents
Sources: code-reviewer F4 (Nit)

```ts
+}
```

The name tmp says nothing about the value it holds.

> Draft comment: Small one, maybe name `tmp` roundedCents?

---

### G1 GAP order.ts:10: checkout with a discount code is tested, the discount above the subtotal is not
Sources: code-qa coverage line 1 (PARTIAL)

```ts
+    return subtotal - discountFor(code);
```

No test covers a discount larger than the subtotal, which is the case the clamp was added for.

Suggested fix:
```ts
test("a discount above the subtotal leaves a total of zero", () => {
  expect(applyDiscount(order({ subtotal: 2000 }), code(2500))).toBe(0);
});
```

> Draft comment: Could we add a test where the discount is larger than the subtotal, since that is the case the clamp was added for?

---

### G2 GAP —: src/new-util.ts has no test
Sources: code-qa coverage line 3 (NOT COVERED)

The new rounding helper has no test at all.

Suggested fix:
```ts
test("roundCents keeps two decimals", () => {
  expect(roundCents(25.005)).toBe(25.01);
});
```

> Draft comment: Could the rounding helper get a test for a value with more than two decimals?

---

### Q1 QUESTION new-util.ts:5: Does roundCents run for a 25.005 input? Impact: a one cent difference in totals - read the ticket section on rounding
Sources: code-qa open question 1 (QUESTION)

```ts
+export function readItems(cart: Cart): Item[] {
```

Floating point rounding can differ by one cent from the ticket's rule.

> Draft comment: Not sure, but does `roundCents` return 25.01 for a 25.005 input?

---

### Q2 QUESTION new-util.ts:5: Mutable internals escaping: missing fact: whether another module mutates the returned array
Sources: refactor-planner RF-U1 (RF-U)

```ts
+export function readItems(cart: Cart): Item[] {
```

The refactor planner could not see whether callers mutate the returned array.

> Draft comment: Does any other module mutate the array this returns?

---

### Q3 QUESTION other.ts:7: The exported signature drops a parameter its caller still passes
Sources: code-reviewer F1 (Major)
Outside the diff: reported as HIGH

The file is outside the diff, so the finding is reported as a question.

> Draft comment: Does the caller of this signature still pass the parameter it drops?

---

### Q4 QUESTION checkout.spec.ts:14: the assertion still reads the currency the diff dropped from the signature
Sources: tests-reviewer #1 (BLOCK)
Outside the diff: reported as BLOCK

The expected literal is the total of a one-currency cart, so the assertion holds whatever total returns.

> Draft comment: The assertion at `tests/checkout.spec.ts:14` still passes the currency the diff dropped; maybe it pins the old signature?

---

### Q5 QUESTION —: Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner
Sources: code-qa open question 2 (QUESTION)

The answer decides whether the empty-total finding changes tier.

> Draft comment: Is a negative total an accepted refund flow here?
