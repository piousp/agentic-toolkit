# Detection Cues: Scala

Grep-able or readable starting points for the A1 to A4 rows. Every cue names the row it feeds in
the last column; record it under that row's name, with that row's threshold and evidence. A grep
hit without the shape the row describes is not evidence: read the surrounding code first.

These cues apply to `.scala` files only, and only to Scala 2 sources. A `.scala` file that uses
Scala 3-only syntax is read with `detection-cues-generic.md` per detection.md `### Language scope`, so none of
these cues is applied to it.

Grep forms: use only basic regular expressions with `\|` for alternation, `grep -n` on one file,
and `grep -rn` or `grep -rnF` with `--include='*.scala'` to count. Extended or Perl regular
expression flags are not used.

A form listed under a row is that row's occurrence in this language. A form listed as an
exclusion is that row's own `Does not count` clause. The threshold, the evidence and the governing
rule are detection.md's.

Sealed-match rule: a `match` with no wildcard over a sealed hierarchy is the closed variant set
itself, not an occurrence; a wildcard `case _ =>` that swallows real variants of a sealed type, or
a `match` over a trait that is not sealed, is the occurrence.

Directions name Scala 2 shapes: a sealed trait with case classes and case objects, `Option`,
`Either`, a value class extending `AnyVal`. A direction never names a Scala 3 construct.

## A1: Missing or misplaced abstractions

| Cue | Grep or read | Feeds row |
|---|---|---|
| Duplicate pipeline shape | `grep -n "\.map(\|\.map {\|\.filter(\|\.foldLeft(\|\.flatMap(\|\.collect {\|<-"` inside each file the scope opened; compare chains and for comprehensions across defs: same operator order and same function body, only the element type, accessor or literal differs | Structural duplication (same algorithm, different type) |
| Duplicate def modulo its type | Two defs, classes or traits identical except for the element type, where a type parameter, a shared trait or a type class covers both | Structural duplication (same algorithm, different type) |
| Overload set with a duplicated body | Overloaded defs whose bodies repeat the same branch once per signature | Structural duplication (same algorithm, different type) |
| Duplicate Future orchestration | Two defs with the same `Future` chain: `recoverWith`, a retry loop, `Future.sequence` or `Future.traverse`, only the called API differs | Structural duplication (same algorithm, different type) |
| Re-implemented helper | A local def, val or function literal whose body matches a public def or val already in an `object` the scope opened only at the signature level (`grep -n "^ *def \|^ *val "` on that file) | Inline re-implementation of an existing helper |
| Duplicate predicate | The same domain condition in an `if`, a guard `case x if ...` or a `.filter` / `.exists` function across files: same accessor names, same literals | Business-rule duplication |
| Second unrelated axis in a class in scope | Read the import block: an `import` from a package unrelated to the module's domain; a constructor collaborator from another domain; or `extends A with B` where `B`'s members share no field with `A`'s | SRP violation in a class in scope |
| Branch in an existing chain | `grep -n "case \|else if"` inside a `match` or an if chain in scope; count its cases and read whether one more variant would be another case here | OCP violation (dispatch modified, not extended) |
| Feature envy | Inside one def, count accessor reads and calls on one foreign value (`order.total`) against the class's own members and the def's own parameters | Misplaced logic (feature envy) |
| Inheritance for reuse | `grep -n " extends \| with "`; a class or trait mixed in only for helper members, overriding nothing. Exclusions: a `Throwable` subclass, a base the framework requires, a trait holding only fields and accessors, a sealed hierarchy | Inheritance used for reuse, not variation |
| Mixed-phase function | One def that parses or validates a `String`, a `Map[String, String]` or a JSON value and then computes a result from those locals, with no named intermediate value between the halves | Mixed-phase function (no split phase) |

## A2: Weak encapsulation

| Cue | Grep or read | Feeds row |
|---|---|---|
| `var` in a type's state | `grep -n "var "`: a `var` in a class body, a `var` constructor parameter, a case class with a `var`, a `var` in an `object`, or `@BeanProperty var` | Public mutable field |
| Public `var` written from outside | A non-private `var` and a write to that member in another file (`grep -rn "\.<field> =" --include='*.scala'`) | Public mutable field |
| Accessor handing out a mutable collection | `grep -n "mutable\.\|Array\["`: a def or public val returning a mutable collection or an `Array` field with no copy (`.toList`, `.toVector`, `.toMap`, `.toSeq` on an immutable result) | Mutable internals escaping |
| Invariant bypassed by a mutator | A validating companion `apply` or smart constructor while the public constructor or the generated `copy` builds an unvalidated value; or a `require` in the constructor that a `var` setter skips | Invariant bypassed by mutator |
| Repeated guard at the call sites | The same precondition (`if (xs.nonEmpty)`, `require(...)`, `!= null`) written immediately before calls to the same def, at several call sites; record each caller | Invariant enforced by callers (check-then-act) |
| Mutation through a chain | A chain into another value's internals ending in a write: `a.b.items += x`, `a.b.c = x`, `.append(`, `.update(`, `.clear()`, or `a.getB.setC(...)` on a Java type; record the depth | Mutation through reached-into internals |
| Query that also mutates | A def with a non-`Unit` result that also assigns a `var` of `this` or mutates an argument. Exclusions: a local accumulator, `Iterator.next()`, `mutable.Stack.pop()`, `mutable.Queue.dequeue()`, `Buffer.remove`, `mutable.Map.put`, `getOrElseUpdate`, a builder returning `this` | Query and mutator mixed (CQS violation) |
| Ambient read inside a body | `grep -n "System\.currentTimeMillis\|System\.nanoTime\|\.now()\|new Date()\|Random\.\|UUID\.randomUUID\|sys\.env\|sys\.props\|System\.getenv\|ConfigFactory\.load\|ExecutionContext\.Implicits\.global"` inside the def instead of a parameter; an explicit or implicit parameter counts as a parameter. Exclusions: a logger, a counter, an immutable val in an `object` | Hidden dependency on ambient state |
| Read-through chain | `grep -n "\.[a-z][A-Za-z0-9]*\.[a-z][A-Za-z0-9]*\.[a-z]"`: chained reads with no trailing write, depth 3 or more, repeated at several sites | Read-through delegate chain |

## A3: Poor data types

| Cue | Grep or read | Feeds row |
|---|---|---|
| Primitive carrying a domain concept | A `String`, `Int`, `Long`, `Boolean` or `BigDecimal` parameter or field meaning an id, code, currency, email or status across the signatures in scope, or the same format checked in 2 or more places (`grep -n "\.matches(\|\"\.r\|Regex("`). A `type Email = String` alias brands nothing, nor does an implicit def conversion from the primitive; an opaque id only passed does not count | Primitive obsession |
| Literal comparison as a branch | `grep -n "== \"\|case \""` comparing one value against string literals; or 2 or more string constants in an `object` declared as the allowed values of one field | Stringly-typed state |
| Producer returning `null` on not-found | `grep -n "null\|\.orNull"`: a def returning `null` (`.orNull`, `.getOrElse(null)`) on the absence path, with callers guarding through `!= null` or `Option(...)`. An `Option.get` on an expected absence is one non-null assertion | null as domain absence |
| Throw for an expected outcome | `grep -n "throw "` for an expected domain failure with a caller that catches to branch (`catch { case _: NotFound => }`); or a `Try` or `Future` recovered with `recover { case _: X => }` to branch | Exceptions as control flow |
| Same group in several signatures | The same 3 or more parameters in the same order in several defs, or a tuple of 3 or more elements in several signatures. A grouping imposed by a framework does not count | Data clump |
| Field computed once from sibling fields | A case-class parameter that another parameter determines (`copy` can desynchronize them); or a body `val` derived from constructor parameters that an accessor could compute at the point of use | Redundant derived field |
| Aliased mutable value | A `var` or mutable-collection class used as a value, an `Array`, or a `java.util.Date`, aliased to a second owner and then mutated. Case classes of immutable vals do not count | Shared mutable reference used as a value |
| `Any` at a boundary | `grep -n ": Any\|\[Any\]\|AnyRef\|asInstanceOf\["` on a signature, field or type argument crossing a module or I/O boundary; `Map[String, Any]`; a JSON value read field by field with inline guards instead of one parse into a domain value | Untyped boundary value |

## A4: Flag/enum-modeled variants

| Cue | Grep or read | Feeds row |
|---|---|---|
| Second dispatch over one discriminator | `grep -n "match {\|case \""` over the same `String`, `Int` or `Boolean` field, over an `Enumeration` (`grep -n "extends Enumeration"`), or over a sealed trait made only of case objects, at 2 or more sites; or a `Map[Kind, ...]` keyed by it. A `match` with no wildcard over a sealed hierarchy whose variants carry data is no occurrence | Duplicated dispatch over the same discriminator |
| Wildcard swallowing variants | A `case _ =>` that covers real variants of a sealed type; a `match` over a trait that is not sealed; `@unchecked` on the scrutinee | Type-check cascade on a union |
| Union separated by type tests | `grep -n "isInstanceOf\[\|asInstanceOf\[\|getClass =="`, or type patterns `case x: A =>` over a non-sealed hierarchy | Type-check cascade on a union |
| Mode read at the top of several defs | `grep -n "require(\(state\|status\|mode\)\|if (\(state\|status\|mode\) "` at the top of 3 or more defs of one class | Mode field checked across methods |
| Option members that belong to one variant | `Option[...]` fields that matter only for some values of a kind or status field, guarded on it or commented "only set when ..." | Nullable members as variants |
