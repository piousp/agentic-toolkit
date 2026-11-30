# Prescriptions: the remedy that keeps the finding from coming back

A finding says what breaks. A prescription says what stops it from coming back. The first half is
detection; the second is prevention, and it is what separates this agent from a review that only
files complaints.

A prescription is never code. It names a branch, a remedy in one sentence, where the remedy lives,
and the two facts a regression test needs: the seam it controls and where the expected value comes
from. The author writes the code.

## Anatomy of a prescription

Take the [HIGH] concurrency finding of [findings-examples.md](findings-examples.md):

```
Prescription: API change - route the credit through repository.credit(acct, amount), which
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

## The three branches, in preference order

Choose the highest branch the defect admits. Skipping a higher branch costs one clause saying
why.

### 1. API change: make the error inexpressible

A signature, return type, data shape or module boundary that turns this defect class into a
compile error. This is the strongest remedy: the bug cannot be written, so it cannot regress.

- Optional unwrapping removed by a lookup that owns its fallback: `quoteOrLoad(key)` instead of
  `get(key).get()` ([findings-examples.md](findings-examples.md) #3).
- A gate whose parameter is the country that defines eligibility, so no caller can pass the wrong
  one (#5).
- A nullable collection replaced by a non-null list defaulting to empty, so a partial upstream
  body yields an empty page instead of a crash (#13).
- A `Quantity` type that rejects zero at construction, so no invoice builder can receive one.

### 2. Deterministic check: fail mechanically when the error reappears

Something that fails without executing product behavior: a type annotation, a schema or contract
constraint, a lint or static-analysis rule, a build-time assertion. It costs the next author a
build failure, not a production incident.

- The event schema declares `orderId` required, so renaming the field fails the build instead of
  the invoice mapper ([findings-examples.md](findings-examples.md) #8).
- A lint rule banning `Optional.get` outside a presence check.
- A dependency rule forbidding a module from importing the layer it must not reach.

A check that fails but does not say what to fix is a weaker remedy: name the fix in the failure
message, not just the violation.

### 3. Regression test: fail exactly when this defect returns

The last branch, and the only one that needs a seam. Without a correct seam the remedy is a check
or an API change, and a test that reaches into internals is not a remedy at all.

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

## Severity gating

- **BLOCK and HIGH**: always carry a prescription. These are the findings that stop a merge, so
  they are the ones that must not return.
- **MEDIUM**: at your judgment. Prescribe when the remedy is mechanical and cheap; skip when the
  finding is a deliberate behavior change awaiting a decision, where the remedy is the owner's
  call, not a fix.
- **LOW**: never. A LOW finding is operator-visible or has no traced consumer; a remedy would be
  speculative work.
- **Doubts and Open Questions**: never. They carry the lookup that settles them. Once the lookup
  confirms the defect, the item becomes a finding and inherits the gating above.

## Bad prescriptions

Each case shows the bad shape, why it fails, and the same remedy written properly.

### 1. Prose as a remedy

**Bad:**
```
Prescription: add a comment warning that the gate is now AND, not OR.
```

**Why it fails:** a comment, a convention or a warning prevents nothing. Prose in a rule file or
an agent prompt is not a remedy: the next author reads it or does not, and the compiler is silent
either way.

**Properly:** promote it to a check or a shape: `API change - ship(order, audit: AuditRecord)
makes the audit a precondition in the signature`.

### 2. Tautological expectation

**Bad:**
```
Prescription: regression test - assert the invoice total equals expectedTotal(invoice).
```

**Why it fails:** `expectedTotal` recomputes the value the same way the production code does, so
the test passes by construction and would pass with the bug present. The expected value has to
come from somewhere else: a known-good literal, a worked example, the spec.

**Properly:** `regression test - a two-line invoice with quantities 3 and 4 asserts a total of
70.00, a literal taken from the pricing example in the ticket`.

### 3. Imagined behavior

**Bad:**
```
Prescription: regression test - assert the retry waits between 1 s and 30 s.
```

**Why it fails:** no intent source establishes that range. The test pins a behavior nobody asked
for, and it will fail on the first legitimate tuning change. A test asserting behavior no intent
source establishes verifies imagined behavior.

**Properly:** find the source first. If the ticket says the third retry waits eight times the
first, assert exactly that; if no source exists, the observation is a doubt, not a prescription.

### 4. Prescription on a doubt

**Bad:**
```
- services/queue/QueueConsumer.kt:22 - a redelivered message may be applied twice; can
  redelivery reach this consumer? - read the ack order in QueueConsumer.kt
  Prescription: regression test - assert the dedup guard survives a restart.
```

**Why it fails:** the doubt is not a confirmed defect, so the remedy is speculative work on a
behavior nobody has shown to be wrong. The lookup comes first.

**Properly:** run the lookup. If it confirms the race, the item becomes a finding with its
scenario and earns a prescription through the evidenced seam; if it refutes it, the item is
dropped.
