# Detection Cues: Java

Grep-able or readable starting points for the A1 to A4 rows in `.java` files. Every cue names the
row it feeds in the last column; record it under that row's name, with that row's threshold and
evidence. A grep hit without the shape the row describes is not evidence: read the surrounding code
first.

These cues apply to `.java` files only; a copy of the same code in another language is neither
evidence nor an occurrence. Greps use basic regex with `\|` alternation and `grep -n` on one file;
counts across files use `grep -rn` or `grep -rnF` with `--include='*.java'`. Never use `-E` or `-P`.

A form listed under a row is that row's occurrence in this language; a form listed as an exclusion
is that row's own `Does not count` clause. The threshold, the evidence and the governing rule are
`detection.md`'s.

A direction names the target shape, never a feature tied to a language level: records and sealed
types need Java 17 and pattern switch needs Java 21, so a direction names one only when the file in
scope already uses it.

## A1: Missing or misplaced abstractions

| Cue | Grep or read | Feeds row |
|---|---|---|
| Duplicate pipeline shape | `grep -n "\.stream()\|\.map(\|\.filter(\|\.reduce(\|\.flatMap(\|\.collect("` inside each file the scope opened; compare the same stream pipeline or enhanced-for loop across methods: same operator order and same body, only the element type, getter or literal differs | Structural duplication (same algorithm, different type) |
| Method identical modulo its type | Two methods identical except for the type: `List<InvoiceLine>` against `List<RefundLine>`, or `int` against `long` overloads; one generic signature or shared interface covers both | Structural duplication (same algorithm, different type) |
| Overload set with a duplicated body | Overloads whose bodies repeat the same branch once per signature | Structural duplication (same algorithm, different type) |
| Duplicate orchestration | Two methods with the same try/retry, `CompletableFuture` or `ExecutorService` sequence, only the called API differs | Structural duplication (same algorithm, different type) |
| Re-implemented helper | A private method, lambda or constant whose body matches a `public static` member of a file the scope opened only at the public-signature level (`grep -n "public static"` on that file) | Inline re-implementation of an existing helper |
| Duplicate predicate | The same domain condition in an `if`, a ternary, a `.filter` lambda or a `Predicate<T>` across files: same getters, same literals | Business-rule duplication |
| Second unrelated axis in a class in scope | Read the `import` block: an import from a package unrelated to the class's domain; an injected collaborator (`@Autowired`, `@Inject` or a constructor parameter) from another domain; or `implements A, B` where `B`'s members share no field with `A`'s | SRP violation in a class in scope |
| Branch in an existing chain | `grep -n "case \|else if\|default"` inside a `switch` or an if chain in scope; count its branches and read whether one more variant would be another case here | OCP violation (dispatch modified, not extended) |
| Feature envy | Inside one method, count getter calls and field reads on one foreign object (`order.getTotal()`) against `this.` members | Misplaced logic (feature envy) |
| Inheritance for reuse | `grep -n " extends "`; a subclass that overrides nothing or only calls `super`. Exclusions: a `Throwable` subclass, a base class a framework requires, an abstract base holding only fields and getters, a sealed hierarchy | Inheritance used for reuse, not variation |
| Mixed-phase method | One body that parses a `String`, a `Map<String, ?>`, a `JsonNode` or `request.getParameter(...)` and then computes a result from those locals, with no named intermediate value between the halves | Mixed-phase function (no split phase) |

## A2: Weak encapsulation

| Cue | Grep or read | Feeds row |
|---|---|---|
| Public non-final field | `grep -n "^ *public [^(]*;"` for a field without `final`; a `public static` field that is not `final` | Public mutable field |
| Setter or generated setter | `grep -n "void set[A-Z]"`; `grep -n "@Setter\|@Data"` on a class whose fields change after construction | Public mutable field |
| Field written from outside | A non-private field with a write to it in another file (`grep -rn "\.<field> =" --include='*.java'`) | Public mutable field |
| Getter returning the backing collection | A getter whose body returns a `List`, `Set`, `Map` or array field directly, with no `List.copyOf`, `Collections.unmodifiable...`, `new ArrayList<>(...)`, `.clone()` or `Arrays.copyOf`; `@Getter` on such a field; a record component of a mutable collection type not copied in the canonical constructor | Mutable internals escaping |
| Invariant bypassed by a mutator | A constructor or factory that validates (`throw new IllegalArgumentException`, `Objects.requireNonNull`, `Preconditions.checkArgument`) while a setter, a `@Setter` or a direct write to the same field does not | Invariant bypassed by mutator |
| Repeated guard at the call sites | The same precondition (`if (x != null)`, `!list.isEmpty()`, `Objects.requireNonNull`) written before calls to one method at several call sites; record each caller | Invariant enforced by callers (check-then-act) |
| Mutation through a chain | A chain into another object's internals ending in a write: `a.getB().getItems().add(...)`, `.getMap().put(`, `.clear()`, `a.getB().setC(...)`, `a.b.c = x`; record the depth | Mutation through reached-into internals |
| Query that also mutates | A non-void method that writes a field of `this` or mutates a parameter. Exclusions: a local accumulator, `Iterator.next()`, `Queue.poll()`, `Deque.pop()`, `Map.put` and `remove`, `AtomicInteger.incrementAndGet()`, a builder returning `this` | Query and mutator mixed (CQS violation) |
| Ambient read inside a body | `grep -n "System\.currentTimeMillis\|System\.nanoTime\|\.now()\|new Date()\|Math\.random\|new Random(\|UUID\.randomUUID\|System\.getenv\|System\.getProperty\|getInstance()"` inside the method instead of a `Clock`, a `Supplier` or a parameter. Exclusions: a `LoggerFactory` logger, a metrics counter, a `static final` immutable constant | Hidden dependency on ambient state |
| Read-through chain | `grep -n "\.get[A-Z][A-Za-z0-9]*()\.get[A-Z][A-Za-z0-9]*()\.get[A-Z]"`: chained reads with no trailing write, depth 3 or more, repeated at several sites; record the depth | Read-through delegate chain |

## A3: Poor data types

| Cue | Grep or read | Feeds row |
|---|---|---|
| Primitive carrying a domain concept | A `String`, `int`, `long`, `boolean` or `BigDecimal` parameter or field meaning an id, code, currency, email or status across the signatures in scope, or the same format checked in several places (`grep -n "Pattern\.compile\|\.matches("` in 2 or more places). An opaque id only passed around does not count | Primitive obsession |
| String or int comparison as a branch | `grep -n "\.equals(\"\|equalsIgnoreCase(\"\|case \""` comparing one field against literals; a set of `static final String` or `static final int` constants declared as the allowed values of one field | Stringly-typed state |
| Producer returning `null` on not-found | `grep -n "return null;"` on an expected-absence path, with callers using `!= null` or `== null`, `Objects.isNull`, `Objects.nonNull` or `Optional.ofNullable`. `Objects.requireNonNull(found)` or `Optional.get()` without a presence check counts as one non-null assertion | null as domain absence |
| Throw for an expected outcome | `throw new ...Exception` for an expected domain failure, with a caller that catches it and branches (`grep -n "catch ("`) instead of rethrowing | Exceptions as control flow |
| Same parameters in several signatures | The same 3 or more parameters in the same order in several signatures with no named type; a `Map<String, Object>` carrying a shape that is known. A grouping a framework imposes does not count | Data clump |
| Field computed once from sibling fields | A field assigned in a constructor from other fields the object already holds (`grep -n "this\.[a-z][A-Za-z0-9]* = "` in the constructor), or a record component that another component determines | Redundant derived field |
| Aliased value object | A `Date`, `Calendar`, array or setter-based class (`Money`, `Point`) held by two owners without a copy and then mutated through one of them. `LocalDate`, `BigDecimal` and immutable records do not count | Shared mutable reference used as a value |
| `Object` or raw type at a boundary | `grep -n "Object \|<?>\|Map<String, Object>\|(Object)\|@SuppressWarnings(\"unchecked\")"` on a signature, field or generic argument that crosses a module or I/O boundary; raw types; a `JsonNode`, `JSONObject` or `Map` read field by field at a boundary instead of one parse into a domain value | Untyped boundary value |

## A4: Flag/enum-modeled variants

| Cue | Grep or read | Feeds row |
|---|---|---|
| Second dispatch over one discriminator | `grep -n "switch (\|case [A-Z_]*:\|case [A-Z_]* ->"` over the same field; `if (x.getType() == ...)` chains; an `EnumMap` keyed by the same discriminator. When the discriminator is an enum or a constant set, each `switch` over it is an occurrence | Duplicated dispatch over the same discriminator |
| Dispatch that swallows missing cases | A `switch` statement or an if chain over an enum or a sealed type whose `default` swallows the missing cases. A switch expression or a pattern switch over a sealed type with no `default` is the closed set itself, not an occurrence | Type-check cascade on a union |
| Type tests on a hierarchy | `grep -n "instanceof \|getClass() ==\|\.class\.equals("` cascades over the variants of one type | Type-check cascade on a union |
| Mode read at the top of several methods | `grep -n "if (this\.\(state\|status\|mode\)\|if (\(state\|status\|mode\) "` at the top of several methods of one class, often throwing `IllegalStateException` | Mode field checked across methods |
| Nullable members that belong to one variant | A class with `@Nullable` fields, `Optional<T>` fields or fields null by default that exist only for one value of a type or status field | Nullable members as variants |
