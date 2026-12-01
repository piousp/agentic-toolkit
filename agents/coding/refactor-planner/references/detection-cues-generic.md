# Detection Cues: Generic

Grep-able or readable starting points for the A1 to A4 rows in a code file of any language. Every
cue names the row it feeds in the last column; record it under that row's name, with that row's
threshold and evidence. A grep hit without the shape the row describes is not evidence: read the
surrounding code first.

These cues apply to a code file whose extension no row of detection.md `### Language scope` maps,
to a file whose row names a cues file the references directory does not hold, and to a `.scala`
file that uses Scala 3-only syntax. A file a language cues file covers is never read with them.

A cue names a role, not a keyword. A placeholder in angle brackets, such as `<case keyword>`,
stands for the token the file in scope writes for that role. Before the A1 pass, read the file and
note its own tokens for the roles the cues name: declarations of types, functions and fields;
visibility and mutability markers; the null value; throw and catch; switch, match, when and
else-if; the inheritance form; the self reference; member access. Build each grep from those tokens
exactly as the file writes them, escape `.` as `\.`, and join alternatives with `\|`. Never search
for a token the file does not show, and record the grep as you ran it, never the placeholder. A
role the language has no token for, such as an access modifier or a switch, is read from the code
instead of grepped.

Greps use basic regular expressions with `\|` alternation and `grep -n` on one file. Counts across
files use `grep -rn` or `grep -rnF` with `--include='*<ext>'`, where `<ext>` stands for the
extensions of the anchor file's row of the Language scope table in `detection.md` when a row maps it
(a row can map several extensions; pass one `--include` per extension), otherwise the anchor file's
own extension (`--include='*.kt'` for a Kotlin anchor), or `--include='<name>'` with the file's own
name for a file with no extension; a file with any other extension is no occurrence. Never use `-E`
or `-P`.

A form listed under a row is that row's occurrence in the file's language; a form listed as an
exclusion is that row's own `Does not count` clause. The threshold, the evidence and the governing
rule are detection.md's. A row that reads a declared type reads only the types the file declares;
in a file with no type annotations it reads how the values are used instead.

A direction names the target shape in language-neutral terms: a type parameter or shared interface,
a closed set of variants matched exhaustively, a value type, absence as a case of the return type,
an immutable snapshot. It names a construct of the language only when the file in scope already
uses it.

## A1: Missing or misplaced abstractions

| Cue | Grep or read | Feeds row |
|---|---|---|
| Duplicate pipeline or loop | `grep -n "<collection operation>\|<loop keyword>"` with the file's own names (map, filter, reduce, fold, a for or each loop) inside each file the scope opened; compare across functions: same operator order and body, only the element type, accessor or literal differs | Structural duplication (same algorithm, different type) |
| Function identical modulo its type | Two functions, methods or types identical except an element or parameter type, which one generic signature, interface or shared type covers in the language's own form; also overloads repeating one branch per signature | Structural duplication (same algorithm, different type) |
| Duplicate orchestration | The same retry, error-handling or concurrency sequence (await, future, promise, thread, channel or coroutine calls) in two functions, only the called API differs | Structural duplication (same algorithm, different type) |
| Re-implemented helper | A local function, lambda or constant whose body matches one exported or declared public by a file the scope opened only at the public-signature level (`grep -n "<export or public keyword>"` on that file) | Inline re-implementation of an existing helper |
| Duplicate predicate | The same domain condition, same field names and literals, in a conditional, guard, ternary or filter callback across files | Business-rule duplication |
| Second unrelated axis in a unit in scope | Read the import, include, use or require block: a dependency from an unrelated package; an injected collaborator from another domain; a type implementing or mixing in two contracts whose members share no field | SRP violation in a class in scope |
| Branch in an existing chain | `grep -n "<case keyword>\|<else-if form>"` inside a switch, match, when or if chain in scope; count the branches; read whether one more variant would be another branch | OCP violation (dispatch modified, not extended) |
| Feature envy | Inside one function, count accessor calls and field reads on one foreign object against the unit's own members and the function's own parameters | Misplaced logic (feature envy) |
| Inheritance for reuse | `grep -n "<inheritance token>"` (extends, a base list after a colon or in parentheses, `<`); a subtype that overrides nothing, or only forwards or no-ops. Exclusions: an error subtype the language requires for throwing, a base a framework requires, a base holding only fields and accessors, a closed variant set | Inheritance used for reuse, not variation |
| Mixed-phase function | One body that parses or validates raw input (a string, a map, a parsed payload, a request parameter) and then computes from those locals, with no named intermediate value | Mixed-phase function (no split phase) |

## A2: Weak encapsulation

| Cue | Grep or read | Feeds row |
|---|---|---|
| Field writable after construction | A field, property or module-level binding reassigned after construction (`grep -n "<field declaration form>"`); where the language has a marker for immutability or privacy (final, readonly, val, const, a private modifier or prefix), a written field that lacks it | Public mutable field |
| Field written from outside | A field written in another file (`grep -rn "\.<field> =" --include='*<ext>'`, with the file's own member-access operator in place of `\.`) | Public mutable field |
| Accessor returning the backing collection | An accessor returning an internal list, array, map or set field directly, with no copy or read-only view in the language's own form | Mutable internals escaping |
| Invariant bypassed by a mutator | A constructor or factory that validates (a throw, an assertion, a guard clause) while a setter, a copy-with, a merge, a spread or a direct write on the same field does not | Invariant bypassed by mutator |
| Repeated guard at the call sites | The same precondition (null or empty check, range check, assertion) before calls to the same function at several sites; record each caller | Invariant enforced by callers (check-then-act) |
| Mutation through a chain | A chain into another object's internals ending in a write (assignment, add, append, push, put, remove, clear, a setter) after 2 or more accessors; record the depth | Mutation through reached-into internals |
| Query that also mutates | A function with a result that also writes a field of its own object or mutates an argument. Exclusions: a local accumulator; the language's idiomatic pop, next, poll or dequeue; a map put or remove returning the previous value; an atomic increment returning the value; a builder or fluent setter returning its object | Query and mutator mixed (CQS violation) |
| Ambient read inside a body | `grep -n "<clock>\|<random>\|<environment>\|<global or singleton accessor>"` with the file's own names (now, time, random, env, getenv, getInstance) inside a function instead of a parameter; an explicit or implicit parameter counts as a parameter. Exclusions: a logger, a metrics counter, a tracer, a module-level immutable constant | Hidden dependency on ambient state |
| Read-through chain | `grep -n "\.[a-z][A-Za-z0-9_]*\.[a-z][A-Za-z0-9_]*\.[a-z]"`, or the same with the file's member-access operator; reads with no trailing write, depth 3 or more, repeated at several sites; record the depth | Read-through delegate chain |

## A3: Poor data types

| Cue | Grep or read | Feeds row |
|---|---|---|
| Primitive carrying a domain concept | A string, number or boolean parameter or field meaning an id, code, currency, email or status across the signatures in scope, or the same format checked in 2 or more places (`grep -n "<regex or pattern-match call>"`). A plain alias of the primitive brands nothing; an opaque id only passed, stored or compared does not count | Primitive obsession |
| Literal comparison as a branch | `grep -n "<equality operator> \"\|case \""` with the file's own forms, comparing one value against string literals; or 2 or more string constants declared as the allowed values of one field | Stringly-typed state |
| Producer returning the null value on not-found | `grep -n "<null literal>"` (null, nil, None, undefined, NULL) on an expected-absence path, with callers guarding (null comparison, safe-call, coalescing or optional-chaining operator, presence check); a forced unwrap or non-null assertion counts as one non-null assertion | null as domain absence |
| Throw for an expected outcome | `grep -n "<throw or raise keyword>"` for an expected domain failure with a caller that catches and branches (`grep -n "<catch, except or rescue keyword>"`) instead of rethrowing; a failure value recovered to branch the same way | Exceptions as control flow |
| Same group in several signatures | The same 3 or more parameters in the same order in several signatures with no named type; a map, dictionary or tuple carrying a known shape. A grouping a framework imposes does not count | Data clump |
| Field computed once from sibling fields | A field assigned in a constructor or initializer from other fields, where an accessor could compute it at the point of use (`grep -n "<self reference>\.[a-z][A-Za-z0-9_]* = "`, with this or self as the file writes it) | Redundant derived field |
| Aliased value object | An object with value semantics (an amount, a range, a coordinate, a mutable date) held by two owners without a copy and then mutated through one of them. An immutable value does not count | Shared mutable reference used as a value |
| Top type at a boundary | `grep -n "<top type or escape hatch>"` (any, Any, Object, object, dynamic, interface{}) on a signature, field or type argument crossing a module or I/O boundary; an untyped map used as a record; a parsed payload read field by field instead of one parse into a domain value. In a file whose language declares no types, only the payload form counts | Untyped boundary value |

## A4: Flag/enum-modeled variants

| Cue | Grep or read | Feeds row |
|---|---|---|
| Second dispatch over one discriminator | `grep -n "<switch, match or when keyword>\|<case keyword>"` over the same field; equality-test chains on one kind field; a lookup map keyed by it; with an enum or constant set as discriminator, each dispatch over it is an occurrence | Duplicated dispatch over the same discriminator |
| Dispatch that swallows missing cases | A switch, match or when over an enum, closed type or union whose default or wildcard branch swallows missing cases. An exhaustiveness-checked dispatch with no default is the closed set itself, not an occurrence | Type-check cascade on a union |
| Type tests on a hierarchy | `grep -n "<type test>"` (instanceof, is, isinstance, typeof, a type switch, a cast) cascading over one type's variants | Type-check cascade on a union |
| Mode read at the top of several functions | `grep -n "<self reference>\.\(state\|status\|mode\)"`, or the file's own field name, in a guard at the top of 3 or more methods of one unit, often raising an illegal-state error | Mode field checked across methods |
| Optional members that belong to one variant | A type, class or record with optional, nullable or null-by-default members meaningful only for one value of a kind or status field, guarded on it or commented "only set when ..." | Nullable members as variants |
