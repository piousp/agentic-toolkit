# Prescriptions: the remedy that keeps the finding from coming back

A finding says what breaks. A prescription says what stops it from coming back. The first half is
detection; the second is prevention, and it is what separates this agent from a review that only
files complaints.

A prescription is written on the finding's `Fix` label and is never code. It names a branch, a
remedy in one sentence, where the remedy lives, and the two facts a regression test needs: the seam
it controls and where the expected value comes from. The author writes the code.

## Anatomy of a prescription

Take the [MEDIUM] concurrency finding of [findings-examples.md](findings-examples.md):

```
Fix: API change - route the credit through repository.credit(acct, amount), which
  issues the atomic increment, so a read-modify-write has no expression in the domain API.
```

Four parts:

1. **Branch** - `API change`, `deterministic check` or `regression test`, in that order of
   preference.
2. **Remedy** - one sentence, in the imperative: what changes and what it makes impossible. It
   may name a file, type, check or seam outside the diff; where the fix should live is not a
   premise of the defect.
3. **Seam** - regression test only: the boundary the test drives, which must be both observable
   and controllable from outside.
4. **Expected-value source** - regression test only: the literal, solved example or intent source
   the assertion compares against, never a re-execution of the logic under test.

## Examples by branch

### 1. API change

- Optional unwrapping removed by a lookup that owns its fallback: `quoteOrLoad(key)` instead of
  `get(key).get()` ([findings-examples.md](findings-examples.md) #3).
- A gate whose parameter is the country that defines eligibility, so no caller can pass the wrong
  one (#5).
- A nullable collection replaced by a non-null list defaulting to empty, so a partial upstream
  body yields an empty page instead of a crash (#13).
- A `Quantity` type that rejects zero at construction, so no invoice builder can receive one.

### 2. Deterministic check

- The event schema declares `orderId` required, so renaming the field fails the build instead of
  the invoice mapper ([findings-examples.md](findings-examples.md) #8).
- A lint rule banning `Optional.get` outside a presence check.
- A dependency rule forbidding a module from importing the layer it must not reach.

### 3. Regression test

- Two concurrent credits of 50 on a balance of 100 must end at 200, expected value taken from the
  ledger rule, driven through the repository seam
  ([findings-examples.md](findings-examples.md) #9).
- The winning deal must be invariant under permutation of the input set, asserted as a property
  through the public selection seam (#11).
- A retried payment with the same order id charges once, with the gateway stubbed to time out
  (#10).

### When no branch is available

State the limit in one clause and stop. A defect whose only seam is internal, whose class no type
can express, and whose contract no check can pin carries the prescription of the highest branch
that could still hold the remedy, and the clause names why each higher branch does not apply; when
no branch holds at all, the branch token is `none` and the clause carries the whole weight. The
clause, not the branch, is what makes the remedy honest. Never invent a seam to fit the taxonomy.

## Bad prescriptions

Each case shows the bad shape, why it fails, and the same remedy written properly.

### 1. Prose as a remedy

**Bad:**
```
Fix: add a comment warning that the gate is now AND, not OR.
```

**Why it fails:** a comment, a convention or a warning prevents nothing. Prose in a rule file or
an agent prompt is not a remedy: the next author reads it or does not, and the compiler is silent
either way.

**Properly:** promote it to a check or a shape: `API change - ship(order, audit: AuditRecord)
makes the audit a precondition in the signature`.

### 2. Tautological expectation

**Bad:**
```
Fix: regression test - assert the invoice total equals expectedTotal(invoice).
```

**Why it fails:** `expectedTotal` recomputes the value the same way the production code does, so
the test passes by construction and would pass with the bug present. The expected value has to
come from somewhere else: a known-good literal, a worked example, the spec.

**Properly:** `regression test - a two-line invoice with quantities 3 and 4 asserts a total of
70.00, a literal taken from the pricing example in the ticket`.

### 3. Imagined behavior

**Bad:**
```
Fix: regression test - assert the retry waits between 1 s and 30 s.
```

**Why it fails:** no intent source establishes that range. The test pins a behavior nobody asked
for, and it will fail on the first legitimate tuning change. A test asserting behavior no intent
source establishes verifies imagined behavior.

**Properly:** find the source first. If the ticket says the third retry waits eight times the
first, assert exactly that; if no source exists, the observation is a doubt, not a prescription.

### 4. Prescription on a doubt

**Bad:**
```
- services/queue/QueueConsumer.kt:22 - a redelivered message may be applied twice; can redelivery reach this consumer? - read the ack order in QueueConsumer.kt
  Fix: regression test - assert the dedup guard survives a restart.
```

**Why it fails:** the doubt is not a confirmed defect, so the remedy is speculative work on a
behavior nobody has shown to be wrong. The lookup comes first.

**Properly:** run the lookup. If it confirms the race, the item becomes a finding with its
scenario and earns a prescription through the evidenced seam; if it refutes it, the item is
dropped.
