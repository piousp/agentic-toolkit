## Review: feature/order-totals
diff: handed-in: /work/diff.patch

### Findings
1. [HIGH] src/other.ts:7: The exported signature drops a parameter its caller still passes
   Section: Design & Functionality
   Rule: Design & Functionality, public contract
   Evidence: `export function total(items)` at src/other.ts:7, read in this run
   Trigger: src/checkout.ts:41 still calls total(items, currency)
   Impact: every checkout call receives a total in the wrong currency
   Fix: keep the currency parameter on total or update the caller at src/checkout.ts:41
   Gate: none
2. [HIGH] src/order.ts:12: The catch block returns an empty total
   Section: Error Handling & Resources
   Rule: Error Handling & Resources, swallowed error
   Evidence: `catch (e) { return 0; }` at src/order.ts:12, read in this run
   Trigger: a failing price lookup reaches the catch block
   Impact: the order is stored with a total of 0
     and the customer is not charged
   Fix: rethrow the error or return a failed result the caller checks
   Gate: none
3. [LOW] src/order.ts:15-18: Branch a | b can be one lookup
   Section: Complexity
   Tag: KISS
   Rule: Complexity, nested branches
   Evidence: `if (a) { if (b) { ... } }` at src/order.ts:15, read in this run
   Trigger: any order with a discount
   Impact: the next reader traces two branches for one decision
   Fix: replace the two ifs with `const rate = rates[kind] ?? 0;`
   Gate: G2 kept it as LOW
4. [NIT] src/new-util.ts:3: Rename tmp to roundedCents
   Section: Naming clarity
   Rule: Naming clarity, vague name
   Evidence: `const tmp = Math.round(x * 100);` at src/new-util.ts:3, read in this run

### Coverage

| Check | State |
|---|---|
| repo check | skipped (handed-in diff does not match this repository) |
| Red Flags | run |
| Design & Functionality | run |
| Data Shape | skipped (no file of that kind in the diff) |
| Complexity | run |
| Boundaries | run |
| Scope Discipline | run |
| Abstractions | run |
| Config vs Code | run |
| Immutability & FP | run |
| Error Handling & Resources | run |
| Structural Code Smells | run |
| Comments & Documentation | run |
| Consistency | run |
| Naming clarity | run |

| File | State |
|---|---|
| src/new-util.ts | run |
| src/order.ts | run |
| src/other.ts | run |

### Open Questions
- (none)

### Verdict: NEEDS WORK
- A dependency version moved in the lockfile
- src/config.ts is a new file made of configuration
- src/order.ts:20-24 holds five literals that could live in configuration
- Data: package cycle between src/order.ts and src/other.ts
