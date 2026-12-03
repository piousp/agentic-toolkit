## Review: feature/order-totals
diff: handed-in: /work/diff.patch

### Findings

| ID | Tier | Tag | Section | Location | Rule | Summary |
|---|---|---|---|---|---|---|
| F1 | Major |  | Design & Functionality | src/other.ts:7 | Design & Functionality, public contract | The exported signature drops a parameter its caller still passes |
| F2 | Major |  | Error Handling & Resources | order.ts:12 | Error Handling & Resources, swallowed error | The catch block returns an empty total |
| F3 | Minor | KISS | Complexity | src/order.ts:15 | Complexity, nested branches | Branch a \| b can be one lookup |
| F4 | Nit |  | Naming clarity | src/new-util.ts:3 | Naming clarity, vague name | Rename tmp to roundedCents |
| F5 | FYI |  | Config vs Code | — | Config vs Code, version bump | A dependency version moved in the lockfile |
| F6 | FYI |  | Config vs Code | src/config.ts | Config vs Code, new file | The whole file is new configuration |
| F7 | FYI |  | Config vs Code | src/order.ts:20-24 | Config vs Code, constants | Five literals could live in configuration |

#### F1 — Major — Design & Functionality

- Rule: Design & Functionality, public contract
- Evidence: `export function total(items)` at src/other.ts:7, read in this run
- Trigger: src/checkout.ts:41 still calls total(items, currency)
- Impact: every checkout call receives a total in the wrong currency
- Fix: keep the currency parameter on total or update the caller at src/checkout.ts:41
- Gate: none

#### F2 — Major — Error Handling & Resources

- Rule: Error Handling & Resources, swallowed error
- Evidence: `catch (e) { return 0; }` at src/order.ts:12, read in this run
- Trigger: a failing price lookup reaches the catch block
- Impact: the order is stored with a total of 0
  and the customer is not charged
- Fix: rethrow the error or return a failed result the caller checks
- Gate: none

#### F3 — Minor — Complexity

- Rule: Complexity, nested branches
- Evidence: `if (a) { if (b) { ... } }` at src/order.ts:15, read in this run
- Trigger: any order with a discount
- Impact: the next reader traces two branches for one decision
- Fix: replace the two ifs with `const rate = rates[kind] ?? 0;`
- Gate: G2 kept it as Minor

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

### Verdict: NEEDS WORK (0 blockers, 2 major, 1 minor, 1 nits, 0 questions)

Data: package cycle between src/order.ts and src/other.ts
