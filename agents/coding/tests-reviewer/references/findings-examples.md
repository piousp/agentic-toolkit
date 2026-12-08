# Worked findings

Three findings in the exact block shape the report uses, then three that are rejected. Read this
before writing the report, then close it: the finding you print is constructed from the diff in
front of you, not matched against an example.

## Three findings

```
### Findings (most severe first)
1. [BLOCK] tests/pricing/QuoteTotalTest.kt:52: the assertion only checks that a total came back
   Evidence: `assertNotNull(quoteTotal.forOrder(order))` at tests/pricing/QuoteTotalTest.kt:52, read in this run
   Mutation: none exists: swapping the multiplicands at src/pricing/QuoteTotal.kt:40, changing the discount constant at src/pricing/QuoteTotal.kt:44 from `0.10` to `0.20`, and inverting the branch at src/pricing/QuoteTotal.kt:38 all leave a non-null total, so no edit of the pricing logic reaches the assertion
   Remedy: assert the total against the worked example in the specification, two lines at 30.00 with a ten percent discount → 54.00.
2. [HIGH] tests/accounts/WithdrawalTest.kt:31: the tolerance was widened so the debit assertion accepts any balance within a thousand
   Evidence: `assertEquals(50.0, balance, 1000.0)` at tests/accounts/WithdrawalTest.kt:31, read in this run; the diff changed the delta from `0.01` to `1000.0` on the assertion that guarded src/accounts/Withdrawal.kt:28
   Mutation: src/accounts/Withdrawal.kt:28: `balance - amount` → `balance` → `assertEquals(50.0, 150.0, 1000.0)` still passes, where the removed `0.01` delta failed it
   Remedy: restore the `0.01` delta, so a dropped debit fails the assertion again.
3. [HIGH] tests/checkout/CheckoutTest.kt:44: the discount service is mocked, so the changed default path never runs
   Evidence: `every { discounts.apply(any()) } returns 0.0` at tests/checkout/CheckoutTest.kt:44, read in this run, stubbing a domain service the change modified at src/checkout/Discounts.kt:26
   Mutation: src/checkout/Discounts.kt:26: `if (code.isBlank()) 0.0` → `if (code.isBlank()) 1.0` → `assertEquals(90.0, checkout.total(cart))` still passes, because the stub replaced the branch the change made
   Remedy: drop the mock of the discount service and inject the real one, or mock only the HTTP client the discount lookup calls.
```

What each one shows:

- The first is a sterile test: the assertion cannot disagree with the code, so the candidate list
  is a list of failures and the `Mutation` field says so. It is a BLOCK because the test claims to
  cover production code the diff changed.
- The second is a loosened oracle. The mutation is real, and it is the one the assertion used to
  catch: the finding is that the tightened delta that caught it was widened away.
- The third is a mocked internal collaborator. The mutation edits the type the stub replaced, so
  the assertion never sees it; the `Remedy` keeps a boundary mock only where a boundary exists.

## Three findings that are rejected

- `[MEDIUM] tests/pricing/QuoteTotalTest.kt:12: the setup repeats four lines`: a style opinion
  with no mutation behind it, below the third copy the rubric names, and no test's strength
  changes.
- `[HIGH] src/checkout/Discounts.kt:26: a blank code is now discounted`: a product behavior bug,
  so it belongs to the behavior lane; it names no assertion, and this review cannot state it.
- `[MEDIUM] tests/checkout/: the changed discount path needs more tests`: a gap with no concrete
  input to expected outcome, which tells its author nothing they can write.
