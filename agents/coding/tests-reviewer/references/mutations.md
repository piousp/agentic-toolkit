# The mutation method

Read this before judging a single test. It fixes the proof obligation the whole review rests on,
the shape of the sentence that discharges it, and the judgement a test gets when no such sentence
can be written.

## The proof obligation

Name the mutation **before** you judge the oracle. A test is worth what a change to the production
code costs it: if you cannot say which concrete edit turns it red, its assertion is decoration,
whatever it reads like.

The order matters, because an assertion that looks strict can still be unfalsifiable. Reading
`assertEquals(90.0, checkout.total(cart))` first tempts you to call the test strong; naming the
mutation first asks which edit of the production code moves `90.0`, and the answer decides.

The obligation is discharged by a sentence, never by an experiment. This run holds no write, so a
mutation is reasoned from the source it edits and from the assertion that reads the result.

## The naming format

```
<path>:<line or start-end>: <expression> <old> → <new> → <assertion that fails>
```

- The location is the production line the mutation edits, repository-relative, never the test line.
- The expression is the smallest edit that changes behavior: one condition, one operand, one
  constant, one returned value. A mutation that rewrites a function proves nothing in particular.
- `<old> → <new>` carries the edit literally, quoted or not, in the language of the file.
- The assertion is the one the mutation reddens, written as the test writes it, so the author can
  find it.

Two sentences over the same test are the common case: one mutation for the branch the test names,
one for the guard beside it, each with the assertion it reddens.

## The mutation kinds

Seven kinds cover the edits worth naming. Each is a concrete edit, not a category to mention.

- **Inverted conditional**: a condition flips, `if (x == y)` → `if (x != y)`. The test that owns
  the branch fails; the test that owns the other branch still passes, which is how a single-sided
  test shows itself.
- **Removed branch**: the whole branch goes, `if (x == y) return 1` deleted. A test reddens only
  if it asserts what that branch produces.
- **Dropped guard**: a validation disappears, `require(y != 0)` removed. Only a test that feeds the
  guarded input reddens.
- **Swapped operand**: the operands trade places, `x / y` → `y / x`. Tests with symmetric inputs
  stay green, which is why `divide(6, 6)` proves nothing.
- **Off-by-one boundary value**: the boundary moves, `require(y > 0)` → `require(y >= 0)`. A test
  on the exact boundary reddens; a test one step inside it does not.
- **Wrong constant**: a literal changes, `return 1` → `return 0`, a tolerance `0.01` → `1000.0`. It
  catches an oracle too loose to see the difference, and a test that asserts a range rather than a
  value.
- **Inverted return**: the function returns the negation or the inverse of what it computed,
  `return x / y` → `return -(x / y)`.

A candidate that changes no observable result is not a mutation: editing a log message or a local
name names nothing. A mutation whose edit the test never reaches, because its inputs never enter
that line, is a candidate that failed, not a proof that the test is sterile: name the mutations
that do reach it before judging.

## The worked example, carried through a mutation

The production code under review:

```
// src/calculator/Calculator.kt
38  fun divide(x: Int?, y: Int?): Int {
39      if (x == y) return 1                                  // equality shortcut, before the guards
40      require(x != null && y != null) { "operand missing" }
41      require(y != 0) { "denominator is zero" }
42      return x / y
43  }
```

The test the diff adds:

```
// tests/calculator/CalculatorTest.kt
48  @Test fun divideByEqualOperandsReturnsOne() {
49      assertEquals(1, divide(5, 5))
50  }
```

Judging it:

- Candidate: `src/calculator/Calculator.kt:41: require(y != 0) → require(y >= 0)`. `divide(5, 5)`
  never reaches line 41, so the test stays green. The candidate failed.
- Candidate: `src/calculator/Calculator.kt:41: require(y != 0) removed`. Same result: green.
- Candidate: `src/calculator/Calculator.kt:39: if (x == y) return 1 → if (x == y) return 0`.
  `divide(5, 5)` returns 0, and `assertEquals(1, divide(5, 5))` fails. The candidate reddens the
  test.

The verdict is `MUTABLE`, and the row reads:

```
| 1 | tests/calculator/CalculatorTest.kt:49 divideByEqualOperandsReturnsOne | src/calculator/Calculator.kt:39: if (x == y) return 1 → if (x == y) return 0 | assertEquals(1, divide(5, 5)) fails | MUTABLE |
```

The same method covers the remaining order: a test for `divide(10, 0)` is reddened by dropping
the guard at line 41 and by nothing on line 39, and a test for `divide(5, 6)` is reddened by
swapping the operands at line 42. Three tests, three distinct mutations, no test depending on
another's mutation to earn its verdict.

## The sterility judgement

A test is `STERILE` when every candidate mutation fails to redden it. Name the candidates and say
why each one leaves the test green; the block's `Mutation` field carries `none exists: <why every
candidate fails>` and the finding is a HIGH when the test claims to cover production code.

Three causes account for almost every sterile test:

- **Tautological oracle**: the assertion recomputes the expected value the way the code does. No
  edit to the production logic can disagree with a comparison the test derives from that logic.
- **Mocked-away behavior**: the collaborator that holds the mutated logic is stubbed, so the
  mutation edits code the test never runs. The tell is a mutation inside the mocked type that
  leaves every assertion untouched.
- **Skipped**: the test is marked skipped, disabled or excluded by configuration, so nothing it
  asserts is ever evaluated. This is `SKIPPED` on the verdict, and it is a MEDIUM finding unless a
  pending decision is named beside the marker, and a HIGH finding when what it covered is a path
  real use takes.

Two near misses are not sterility, and reporting them as such is a false finding:

- A test whose assertion is unreachable because its setup throws first. The defect is the setup,
  and the finding states the mutation that never runs.
- A test whose inputs never reach the mutated line, so the value it asserts cannot move. The
  candidates were chosen badly. Pick the mutation that reaches the test's inputs.

## The characterization-test exception

A characterization test pins the behavior that exists today, so that a later change to that
behavior is visible. Its job is to stay green while the code is unchanged, and nothing reddens it
by design.

It is judged a finding only when the diff claims it guards changed behavior: a test added or edited
beside a changed line, described as the coverage of that change, which no mutation of the changed
code can redden. There the claim is false, and a false claim of coverage is a HIGH like any other
sterile test.

With no such claim, the test is `MUTABLE` at best by the accident of the value it pins, or it is a
sterile test that pins a constant. Neither reading supports a finding, and the review names the
gap instead when the changed behavior has no test of its own.

## Applying the method across a diff

Work through the tests the diff adds or modifies in the order the diff lists them, and name at
least one candidate mutation for each. A test whose candidates all fail gets the sterility
judgement above. A test the diff marks skipped, disabled or excluded by the runner's configuration
is `SKIPPED`, and the verdict cell says so rather than inventing a candidate. Every other test in
scope gets its mutation, even when the production line it exercises is unchanged: the line is 1
hop from the diff and it is read.
