# Test doctrine

The rules this review judges a test against. Read it once before the mutation pass, then keep the
checklist and the anti-patterns at hand while forming findings.

## The test checklist

A test worth keeping satisfies four conditions. Each one is a finding when it fails.

- **Falsifiable**: breaking the logic it covers turns it red. This is the mutation method, and
  nothing else in this list substitutes for it.
- **Reproducible**: the same result on every run, with no uncontrolled clock, randomness, ordering
  or state shared with another test. A test that reads the wall clock, seeds from an unseeded
  generator, or depends on a record another test wrote passes and fails on a schedule of its own.
- **One logical assertion**: one behavior per test. Several assertions of that one behavior in one
  expression are one assertion; a second, unrelated behavior is a second test, because a failure
  then names one defect instead of two.
- **WHAT, not HOW**: the test names and asserts the behavior, not the internal steps that produce
  it. A test that breaks when the code is restructured and the behavior is unchanged was written
  for HOW.

Two more properties follow from the same discipline: the fewest assumptions the behavior needs,
and a failure message that names what was expected, what was found and where.

## Boundary and branch coverage

Two kinds of coverage get mixed up; keep them apart.

- **Boundaries** are the limit values of the inputs: null, empty, zero, the smallest and largest
  value the type admits, and every error path the contract declares. Across the tests of one seam,
  every parameter under test gets its boundary values, each in its own test.
- **Branches** are the decision paths inside the seam under review: every `if`, `else`, `switch` case
  and guard clause. Each one gets a test.

Effort concentrates on the critical paths and the complex logic, not on every edge of the whole
repository.

### The worked example

The contract: `divide(x, y)` returns the quotient of two present operands, returns `1` when the
operands are equal before any guard runs, rejects a missing operand, and rejects a zero
denominator with a declared error rather than an exception escaping the contract.

```
// src/calculator/Calculator.kt
38  fun divide(x: Int?, y: Int?): Int {
39      if (x == y) return 1                                  // equality shortcut, before the guards
40      require(x != null && y != null) { "operand missing" }
41      require(y != 0) { "denominator is zero" }
42      return x / y
43  }
```

The cases that cover it:

| Input | Expected | Kind |
|---|---|---|
| `(10, 2)` | `5` | branch: the ordinary path |
| `(0, 5)` | `0` | boundary: zero numerator |
| `(-6, 3)` | `-2`, the sign the specification states | boundary: negative operand |
| `(10, 0)` | the declared rejection, not a raw arithmetic failure | boundary: error path |
| `(null, 2)` | the declared rejection of an absent operand, before arithmetic | boundary: null |
| `(-2147483648, -1)` | the value or the error the contract states | boundary: extreme |
| `(5, 5)` | `1` | branch: the shortcut fires on equal operands |
| `(0, 0)` | `1` | ordering: the shortcut beats the zero check |
| `(null, null)` | the declared value for two absent operands, never an accidental match on two nulls | ordering: the shortcut before the null guard |

The last two rows are the ordering group, and they are the rows a branch count misses. A guard
placed after the shortcut returns a wrong answer for inputs the error path was supposed to own:
move the null check above line 39 and `(null, null)` stops returning `1`; move the zero check above
it and `(0, 0)` starts failing. The ordering group pins the order the contract states, not merely
the presence of each branch.

Three details of the example generalize:

- Compare with value equality where the language distinguishes it from reference equality; two
  equal boxed values compared by reference make `(5, 5)` and `(null, null)` behave differently on
  two runs.
- An extreme that overflows the result type is a contract decision, not an accident: the test pins
  the value or the error the code chooses, and the finding names the unpinned choice.
- Every declared error path gets a test that asserts the declared failure, not merely that
  something threw.

A boundary or branch of a changed seam that no existing test holds is a MEDIUM gap, and a changed
path real use takes that no test at any level exercises is a HIGH gap, each stated as concrete
input to expected outcome. A finding changes an existing test.

## The four anti-patterns

Each one turns a test into a liability, and each carries the exception that keeps a legitimate case
out of the finding list.

- **Implementation-coupled.** The test asserts an internal structure: it mocks an internal
  collaborator, calls a private step, checks call counts or call order, or names itself for HOW
  instead of WHAT. The tell is a test that breaks on a refactor while behavior is unchanged.
  - *Exception, the boundary mock*: when the behavior **is** an effect on an external system, an
    email sent or a card charged, verifying that call and its arguments on the boundary mock is the
    assertion. The mock sits on the boundary, and its verification is behavior.
  - *Exception, the architecture assertion of a refactor step*: a step whose declared purpose is to
    reach a target structure may assert that structure. It reads the shape the step declares, which
    is the deliverable of that step, and it is not this anti-pattern. Outside such a step the
    structure is not behavior, and the assertion is a finding.
- **Tautological.** The assertion recomputes the expected value the way the code does
  (`expect(add(a, b)).toBe(a + b)`), so it passes by construction and can never disagree with the
  code. Expected values come from an independent source of truth: a known-good literal, a worked
  example, the specification.
- **Horizontal slicing.** All the tests first, then all the implementation. Bulk tests written that
  way verify imagined behavior: the shape of things rather than what a caller observes, and they go
  insensitive to the change they were meant to guard. A test written beside the behavior it
  describes responds to what the last cycle taught; a batch does not.
- **Bypassing the interface.** The test verifies through a side channel, such as querying the
  database directly, instead of through the public interface a caller uses. The offense is in the
  verification, not in the setup: seeding a test database, or mocking the repository that fronts
  it, is legitimate; the assertion still goes through the public interface.

## Mocking at the four boundaries

A double stands in for something the test cannot or must not run for real. Four kinds of
dependency qualify, and nothing else does:

- an HTTP client or vendor SDK;
- a repository or DAO;
- the clock or a source of randomness;
- a filesystem wrapper, when a temporary directory is not enough.

No mock of a domain service or of any internal collaborator. A test that mocks its own collaborator
asserts a call graph, and a call graph is not behavior: the mutation inside the mocked type leaves
every assertion untouched, so the test is sterile exactly where it looks strongest.

Depend on the boundary by injection, through an interface specific to the SDK the system uses and
defined where the system uses it, instead of one generic fetcher with a conditional inside it for
every call shape.

Repository tests that run against a test database follow the repository's own convention: the
review cites the existing suite rather than prescribing a new one.

## Oracle independence

An independent oracle is what makes an assertion able to disagree with the code. The expected
value comes from:

- a literal the specification gives;
- a worked example, computed by hand outside the test;
- a rule the specification states, which the assertion encodes.

It never comes from the code under test. A test that reimplements the computation to check the
computation agrees with itself, and the finding is a tautological oracle at the tier the rubric
gives it.

## Cost and style

- **DRY, with KISS winning.** Test setup is extracted at its third copy, into a helper or a
  parameterized test. When the helper makes a test harder to read than the duplication did, the
  duplication stays: a test that cannot be read in one pass has lost its purpose, and readability
  outranks reuse here.
- **YAGNI.** A fixture builder, a factory or a base test class exists when the tests already
  justify it, never in anticipation of tests nobody wrote. A fixture with one user is cost without
  a benefit.
- **Fail loud.** The failure names what was expected, what was found and where. An assertion whose
  message does not localize the defect is a LOW finding, and an assertion that fails with the
  framework's default message on a complex value is the usual case.
- One logical assertion per test, and a name that describes WHAT it verifies.
