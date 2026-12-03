# Detection Cues: JavaScript

Grep-able or readable starting points for the A1 to A4 rows in a JavaScript file (`.js`, `.jsx`,
`.mjs`, `.cjs`). Every cue names the row it feeds in the last column; record it under that row's
name, with that row's threshold and evidence. A grep hit without the shape the row describes is not
evidence: read the surrounding code first.

These cues apply to a JavaScript file only. A TypeScript file (`.ts`, `.tsx`, `.mts`, `.cts`) is read
with `detection-cues-typescript.md`, never with these, even when it holds no annotation. A file of
another language is read with its own cues file, or with `detection-cues-generic.md` when none maps
it.

Greps use basic regular expressions with `\|` alternation and `grep -n` on one file. Counts across
files use `grep -rn` or `grep -rnF` with `--include='*.js'` (one `--include` per extension in scope);
a file with any other extension is no occurrence. Never use `-E` or `-P`. A grep is a starting
point: the threshold, the evidence and the governing rule are detection.md's.

A form listed under a row is that row's occurrence in this language; a form listed as an exclusion is
that row's own `Does not count` clause. A direction names the target shape in language-neutral terms
and names a construct of JavaScript only when the file already uses it.

## A1: Missing or misplaced abstractions

| Cue | Grep or read | Feeds row |
|---|---|---|
| Duplicate pipeline | `grep -n "\.map(\|\.filter(\|\.reduce(\|\.flatMap(\|\.forEach("` in each file the scope opened; compare across functions: same operator order and callback body, only the element shape or the field name differs | Structural duplication (same algorithm, different type) |
| Function identical modulo its argument shape | Two functions whose bodies are equal except for one property name, one literal or one argument shape, which a parameter, a shared helper or a callback covers; also the same `for` loop repeated per collection | Structural duplication (same algorithm, different type) |
| Duplicate orchestration | The same retry, error-handling or `await`/`Promise.all` sequence in two functions, only the called API differs | Structural duplication (same algorithm, different type) |
| Re-implemented helper | A local function or constant that matches one already exported by a file the scope opened at the public-signature level (`grep -n "^export \|module\.exports\|^exports\."`) | Inline re-implementation of an existing helper |
| Duplicate predicate | The same domain condition, same property names and literals, in an `if`, a guard, a ternary or a filter callback across files | Business-rule duplication |
| Second unrelated axis in a unit in scope | Read the `import`/`require` block: a dependency from an unrelated package; an injected collaborator from another domain; a class or mixin implementing two contracts whose members share no field | SRP violation in a class in scope |
| Branch in an existing chain | `grep -n "switch (\|case \|else if"` inside a chain in scope; count the branches; read whether one more variant would be another branch | OCP violation (dispatch modified, not extended) |
| Feature envy | Inside one function, count property reads and method calls on one foreign object against the unit's own members and parameters | Misplaced logic (feature envy) |
| Inheritance for reuse | `grep -n " extends "`; a subclass that overrides nothing, or only forwards or no-ops. Exclusions: an `Error` subclass the runtime requires for `throw`, a base a framework requires, a base holding only fields and accessors, a closed variant set | Inheritance used for reuse, not variation |
| Mixed-phase function | One body that parses or validates raw input (`JSON.parse`, a request parameter, a `string`) and then computes from those locals, with no named intermediate value | Mixed-phase function (no split phase) |

## A2: Weak encapsulation

| Cue | Grep or read | Feeds row |
|---|---|---|
| Field writable after construction | `grep -n "^  this\.\|^    this\."` or a module-level `let` reassigned after it is built; a field that never changes and carries no `Object.freeze` or `const` | Public mutable field |
| Field written from outside | A property written in another file (`grep -rn "\.<property> =" --include='*.js'`) | Public mutable field |
| Internal collection or object handed out | `grep -n "return this\._\|return this\.#\|return this\.<field>"` where the accessor returns an array, `Map`, `Set` or object without a copy or `Object.freeze` | Mutable internals escaping |
| Validation only in the constructor | `grep -n "throw new \|if (!"` in the constructor and `grep -n "\.<field> =\|Object.assign(\|\.\.\."` for the later write to the same field | Invariant bypassed by mutator |
| Same precondition at several call sites | `grep -rnF "<the guard expression>" --include='*.js'`; two or more callers checking before the same call | Invariant enforced by callers (check-then-act) |
| Mutation through a chain | `grep -n "\.[a-zA-Z]*(\.[a-zA-Z]*("` or `a.b.c =` reaching a nested field and calling a mutator there | Mutation through reached-into internals |
| Query and mutator mixed | A function that returns a value and also writes `this.<field>`, a module-level binding or an argument in the same call. Exclusions: a local accumulator that dies with the frame, `Array.prototype.pop`/`shift` used as a queue, a fluent method returning `this` | Query and mutator mixed (CQS violation) |
| Ambient state read inside a function | `grep -n "Date\.now()\|new Date()\|Math\.random()\|process\.env\.\|globalThis\.\|window\."` inside a function that computes. Exclusions: a dependency whose only use is an effect no caller reads back (a logger, a counter), a module-level frozen constant | Hidden dependency on ambient state |
| Read-through chain | `grep -n "\.[a-z][A-Za-z0-9]*\.[a-z][A-Za-z0-9]*\."`; three or more accessors reached without mutation, at two or more sites | Read-through delegate chain |

## A3: Poor data types

| Cue | Grep or read | Feeds row |
|---|---|---|
| Primitive carrying a domain concept | A `string` or `number` argument named `id`, `code`, `email`, `currency`, `status` read from the signature and the JSDoc; or the same format validated in several places. Exclusions: an opaque id the code only passes, stores or compares; a branded type the file already declares | Primitive obsession |
| String literals compared to branch | `grep -n "=== '\|=== \"\|!== '\|!== \""`; two or more comparisons of the same value, or a `const` set of two or more allowed literals for one field | Stringly-typed state |
| Null or undefined as absence | `grep -n "=== null\|=== undefined\|!== null\|!== undefined\|return null\|return undefined\|?\."`; a producer returning null for "not found" with callers guarding it | null as domain absence |
| Throw for an expected outcome | `grep -n "throw new "` where a caller catches it to branch (`grep -n "catch ("` in the caller). Exclusions: a throw the language or runtime requires, an unrecoverable failure | Exceptions as control flow |
| Data clump | The same three or more properties travelling together through several signatures or destructuring patterns, same names in the same order | Data clump |
| Derived field | `grep -n "this\.<derived> =\|\.<derived> ="` where the value is computable from another field of the same object and the invariant is visible in the same file | Redundant derived field |
| Mutable value aliased | An object with no identity meaning (an amount, a range, a coordinate) assigned to two owners and mutated through one (`grep -n "\.<field> =\|\.push(\|\.sort("` on the shared reference, in place) | Shared mutable reference used as a value |
| Value crossing a boundary untyped | A parameter, property or return carrying any value at a module or I/O boundary (`req`, `res`, `JSON.parse`, a module export) where the shape is known but unstated | Untyped boundary value |

## A4: Flag/enum-modeled variants

| Cue | Grep or read | Feeds row |
|---|---|---|
| Duplicate dispatch over one discriminator | `grep -n "switch (\|case "`; two or more chains over the same field, where the variants carry different data or behavior; the field declaration is the root-cause line | Duplicated dispatch over the same discriminator |
| Type-check cascade | `grep -n "typeof \|instanceof \|Array\.isArray("`; two or more branches narrowing one value | Type-check cascade on a union |
| Mode field checked across methods | `grep -n "this\.\(status\|state\|mode\|kind\|type\)"`; three or more methods checking the same field at the top | Mode field checked across methods |
| Members meaningful for one variant only | An object or JSDoc `@typedef` whose optional properties are guarded by a discriminator, with comments such as "only set when…" | Nullable members as variants |
