---
skill: "pablo-code-review"
target: "https://git.example.test/acme/widget/pull/12"
round: 1
head_sha: "0123456789abcdef0123456789abcdef01234567"
verdict: "BLOCK"
---

# Verdict: BLOCK (1 block, 2 high, 0 medium, 2 low, 1 nit, 2 gap, 5 question; FYI not counted: 2)

- Round: r1 (head 0123456)
- Code review findings: https://git.example.test/acme/widget/pull/12
- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, tests-reviewer UNSOUND, refactor-planner 1 candidates, 1 unresolved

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

## Detail
### B1 BLOCK pay.ts:30-32: a retry after a gateway timeout charges the card twice
Sources: code-qa #1 (BLOCK); refactor-planner RF-1 (P1)
Locations: [pay.ts:30](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L30), [pay.ts:30-32](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L30-L32), [pay.ts:44](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/pay.ts#L44)
Merge reason: The retry smell is the cause of the double charge; the logging gap is separate.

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

### H1 HIGH new-util.ts:2: the rounding boundary has no test and the scale is hard-coded
Sources: tests-reviewer #2 (HIGH)

**tests-reviewer #2**
- Evidence: `Math.round(value * 100) / 100` at src/new-util.ts:2, read in this run
- Mutation: src/new-util.ts:2: `Math.round` → `Math.floor` → no assertion of the suite fails
- Remedy: assert that 25.005 rounds up to 25.01.

### H2 HIGH order.ts:12: The catch block returns an empty total
Sources: code-qa #2 (MEDIUM); code-reviewer F2 (Major)
Locations: [order.ts:10-14](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/order.ts#L10-L14), [order.ts:12](https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567/src/order.ts#L12)
Merge reason: Both agents describe the same discount clamp defect.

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

### L1 LOW order.ts:15: Branch a | b can be one lookup
Sources: code-reviewer F3 (Minor)

**code-reviewer F3**
- Section: Complexity
- Tag: KISS
- Rule: Complexity, nested branches
- Evidence: `if (a) { if (b) { ... } }` at src/order.ts:15, read in this run
- Trigger: any order with a discount
- Impact: the next reader traces two branches for one decision
- Fix: replace the two ifs with `const rate = rates[kind] ?? 0;`
- Gate: G2 kept it as Minor

### L2 LOW pay.ts:31-33: the retry count is read from a mutable module variable
Sources: code-qa #3 (LOW)
Merge reason: The retry smell is the cause of the double charge; the logging gap is separate.

**code-qa #3**
- Failure scenario: two tests in one process set retries to 0 and 3; the later test reads the earlier value and asserts on the wrong number of calls.
- Premises: src/pay.ts:31-33 (diff)
- Lens: regression

### N1 NIT new-util.ts:3: Rename tmp to roundedCents
Sources: code-reviewer F4 (Nit)

**code-reviewer F4**
- Section: Naming clarity
- Rule: Naming clarity, vague name

### G1 GAP order.ts:10: checkout with a discount code is tested, the discount above the subtotal is not
Sources: code-qa coverage line 1 (PARTIAL)

**code-qa coverage line 1**
- Status: PARTIAL

### G2 GAP —: src/new-util.ts has no test
Sources: code-qa coverage line 3 (NOT COVERED)

**code-qa coverage line 3**
- Status: NOT COVERED

### Q1 QUESTION new-util.ts:5: Does roundCents run for a 25.005 input? Impact: a one cent difference in totals - read the ticket section on rounding
Sources: code-qa open question 1 (QUESTION)
Merge reason: Two questions about the same line that ask different things.

### Q2 QUESTION new-util.ts:5: Mutable internals escaping: missing fact: whether another module mutates the returned array
Sources: refactor-planner RF-U1 (RF-U)
Merge reason: Two questions about the same line that ask different things.

**refactor-planner RF-U1**
- Resolves via: grep across repos for callers of `readItems`

### Q3 QUESTION other.ts:7: The exported signature drops a parameter its caller still passes
Sources: code-reviewer F1 (Major)
Outside the diff: reported as HIGH

**code-reviewer F1**
- Section: Design & Functionality
- Rule: Design & Functionality, public contract
- Evidence: `export function total(items)` at src/other.ts:7, read in this run
- Trigger: src/checkout.ts:41 still calls total(items, currency)
- Impact: every checkout call receives a total in the wrong currency
- Fix: keep the currency parameter on total or update the caller at src/checkout.ts:41
- Gate: none

### Q4 QUESTION checkout.spec.ts:14: the assertion still reads the currency the diff dropped from the signature
Sources: tests-reviewer #1 (BLOCK)
Outside the diff: reported as BLOCK

**tests-reviewer #1**
- Evidence: `expect(total(items, "USD")).toBe(20)` at tests/checkout.spec.ts:14, read in this run
- Mutation: none exists: the expected literal is the total of a one-currency cart, so the assertion passes whatever total returns
- Remedy: assert the total of a two-currency cart in the currency the order now carries.

### Q5 QUESTION —: Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner
Sources: code-qa open question 2 (QUESTION)
