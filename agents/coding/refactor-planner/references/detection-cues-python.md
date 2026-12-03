# Detection Cues: Python

Grep-able or readable starting points for the A1 to A4 rows in a Python file (`.py`). Every cue
names the row it feeds in the last column; record it under that row's name, with that row's
threshold and evidence. A grep hit without the shape the row describes is not evidence: read the
surrounding code first.

These cues apply to a Python file only. A file of another language is read with its own cues file,
or with `detection-cues-generic.md` when none maps it.

Greps use basic regular expressions with `\|` alternation and `grep -n` on one file. Counts across
files use `grep -rn` or `grep -rnF` with `--include='*.py'`; a file with any other extension is no
occurrence. Never use `-E` or `-P`. A grep is a starting point: the threshold, the evidence and the
governing rule are detection.md's.

A form listed under a row is that row's occurrence in this language; a form listed as an exclusion is
that row's own `Does not count` clause. A direction names the target shape in language-neutral terms
and names a construct of Python only when the file already uses it.

## A1: Missing or misplaced abstractions

| Cue | Grep or read | Feeds row |
|---|---|---|
| Duplicate comprehension or loop | `grep -n "for .* in \|while \|\[.* for .* in "` in each file the scope opened; compare across functions: same operation order and body, only the element shape or the attribute name differs | Structural duplication (same algorithm, different type) |
| Function identical modulo its type | Two functions whose bodies are equal except for one annotation, one attribute name or one literal, which a parameter, a generic helper or a callback covers; also the same loop repeated per collection | Structural duplication (same algorithm, different type) |
| Duplicate orchestration | The same retry, error-handling or `with`/`asyncio.gather` sequence in two functions, only the called API differs | Structural duplication (same algorithm, different type) |
| Re-implemented helper | A local function or module constant that matches one already public in a file the scope opened at the public-signature level (`grep -n "^def \|^class \|^[A-Z_]* = "`) | Inline re-implementation of an existing helper |
| Duplicate predicate | The same domain condition, same attribute names and literals, in an `if`, a guard, a conditional expression or a comprehension filter across files | Business-rule duplication |
| Second unrelated axis in a unit in scope | Read the `import` block: a dependency from an unrelated package; an injected collaborator from another domain; a class inheriting two contracts whose members share no attribute | SRP violation in a class in scope |
| Branch in an existing chain | `grep -n "if \|elif \|match \|case "` inside a chain in scope; count the branches; read whether one more variant would be another branch | OCP violation (dispatch modified, not extended) |
| Feature envy | Inside one method, count attribute reads and method calls on one foreign object against the class's own members and the method's own parameters | Misplaced logic (feature envy) |
| Inheritance for reuse | `grep -n "^\s*class .*("`; a subclass that overrides nothing, or only forwards or no-ops. Exclusions: an `Exception` subclass the language or a library requires, a base a framework requires, a base holding only fields and properties, a closed variant set, a `dataclass` or ABC used for its fields | Inheritance used for reuse, not variation |
| Mixed-phase function | One body that parses or validates raw input (`json.loads`, `request.args`, a `str`) and then computes from those locals, with no named intermediate value | Mixed-phase function (no split phase) |

## A2: Weak encapsulation

| Cue | Grep or read | Feeds row |
|---|---|---|
| Attribute writable after construction | `grep -n "self\.<attribute> ="` outside `__init__`, or a public attribute assigned in place of a `@property` without a setter; a module-level binding reassigned after it is built | Public mutable field |
| Attribute written from outside | A public attribute written in another file (`grep -rn "\.<attribute> =" --include='*.py'`) with no name-mangled prefix | Public mutable field |
| Internal collection or object handed out | `grep -n "return self\._\|return self\.<attribute>"` where the accessor returns a `list`, `dict` or `set` without a copy, `tuple(...)` or `MappingProxyType` | Mutable internals escaping |
| Validation only in the constructor | `grep -n "raise \|assert "` in `__init__` and `grep -n "self\.<attribute> ="` for a later write to the same attribute that skips it | Invariant bypassed by mutator |
| Same precondition at several call sites | `grep -rnF "<the guard expression>" --include='*.py'`; two or more callers checking before the same call | Invariant enforced by callers (check-then-act) |
| Mutation through a chain | `grep -n "\.[a-z_]*(\.[a-z_]*("` or `a.b.c =` reaching a nested attribute and mutating it there | Mutation through reached-into internals |
| Query and mutator mixed | A method that returns a value and also writes `self.<attribute>`, a module-level binding or a mutable argument in the same call. Exclusions: a local accumulator that dies with the frame, `list.pop()`/`deque.popleft()` used as a queue, a fluent method returning `self` | Query and mutator mixed (CQS violation) |
| Ambient state read inside a method | `grep -n "datetime\.now()\|datetime\.utcnow()\|time\.time()\|random\.\|os\.environ\|os\.getenv"` inside a computation. Exclusions: a dependency whose only use is an effect no caller reads back (a logger, a counter), a module-level frozen constant | Hidden dependency on ambient state |
| Read-through chain | `grep -n "\.[a-z_][a-z_0-9]*\.[a-z_][a-z_0-9]*\."`; three or more accessors reached without mutation, at two or more sites | Read-through delegate chain |

## A3: Poor data types

| Cue | Grep or read | Feeds row |
|---|---|---|
| Primitive carrying a domain concept | A `str` or `int` parameter named `id`, `code`, `email`, `currency`, `status`, read from the signature and its annotation; or the same format validated in several places. Exclusions: an opaque id the code only passes, stores or compares; a `NewType` the file already declares | Primitive obsession |
| String literals compared to branch | `grep -n "== '\|== \"\|!= '\|!= \""`; two or more comparisons of the same value, or a module constant of two or more allowed literals for one field | Stringly-typed state |
| None as absence | `grep -n "is None\|is not None\|return None\|Optional\[\|None]"`; a producer returning `None` for "not found" with callers guarding it. Exclusion: when an optional value is idiomatic for an argument default, which is no return channel | null as domain absence |
| Raise for an expected outcome | `grep -n "raise "` where a caller catches it to branch (`grep -n "except "` in the caller). Exclusions: a raise the runtime or a protocol requires (`StopIteration`, `KeyError` proxied from a dict), an unrecoverable failure, a re-raise | Exceptions as control flow |
| Data clump | The same three or more parameters or attributes travelling together through several signatures, same names in the same order | Data clump |
| Derived field | `grep -n "self\.<derived> =\|\.<derived> ="` where the value is computable from another attribute of the same object and the invariant is visible in the same file, and no `@property` already computes it | Redundant derived field |
| Mutable value aliased | A `list`, `dict` or `set` with no identity meaning (an amount set, a range, a coordinate) assigned to two owners and mutated through one (`grep -n "\.append(\|\.extend(\|\.sort(\|\.update("` on the shared object, in place). Exclusion: a tuple or frozen dataclass, which is a value already | Shared mutable reference used as a value |
| Value crossing a boundary untyped | A parameter, attribute or return annotated `Any` or left unannotated at a module or I/O boundary (`json.loads`, a request object, a public function) where the shape is known | Untyped boundary value |

## A4: Flag/enum-modeled variants

| Cue | Grep or read | Feeds row |
|---|---|---|
| Duplicate dispatch over one discriminator | `grep -n "if .*\.<field> ==\|elif .*\.<field> ==\|match "`; two or more chains over the same field, where the variants carry different data or behavior; the field declaration is the root-cause line | Duplicated dispatch over the same discriminator |
| Type-check cascade | `grep -n "isinstance(\|hasattr(\|type("`; two or more branches narrowing one value | Type-check cascade on a union |
| Mode field checked across methods | `grep -n "self\.\(status\|state\|mode\|kind\|type\)"`; three or more methods checking the same field at the top | Mode field checked across methods |
| Members meaningful for one variant only | A class or `TypedDict` whose optional attributes or `Optional[...]` fields are guarded by a discriminator, with comments such as "only set when…" | Nullable members as variants |
