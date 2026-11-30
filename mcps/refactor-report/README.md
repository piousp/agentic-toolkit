# refactor-report

An MCP server that measures a TypeScript, Java or Scala 2 tree and previews a
refactoring of a TypeScript one without writing to the tree.

Two verbs, both read-only. A report is what the caller reads; a change is what the
caller applies outside this server, with its own editor or patch.

## What it exposes

`measure` reports where the code stands. Per file it answers the path, the language,
the lines of code, the function count, the largest cyclomatic complexity with the
line it starts on, how many modules of the measured tree import it, test files
included, the sha256 of its bytes and whether the file parsed with errors. The scope is one of four areas, a function, a class, a module
or the whole repository, or a diff against a base commit. Every number travels with
the command that reproduces it. Answers also carry `metricset`, the version of the
metric vocabulary, so a reader that keeps an answer compares that version before it
compares the numbers. The version moves when the vocabulary gains, loses or renames
a metric, or when the answer for a metric changes for the same input. The current
value is `"v2"`.

### Languages

`measure` covers TypeScript (`.ts` `.tsx` `.mts` `.cts`), Java (`.java`) and Scala 2
(`.scala`). Every `.scala` file is measured with Scala 2 rules. Scala-3-only
constructs (`enum`, `given`, `extension`) may parse without `parse_error`, but they
are not indexed, not selectable and carry no accuracy claim. `.sc`, `.sbt`, JavaScript
and Kotlin files are not measured.

The limit of 2000 files counts the files of the scope, Java and Scala included. An
import graph, built when `importers` is selected, reads every file of its language in
the tree with no limit.

Each file entry carries two fields, and the answer has no top-level `language`:

- `language` is `typescript`, `java` or `scala`, deduced from the extension.
- `parse_error` is a boolean, always present, and `select` cannot remove it. It is
  `true` when the file parsed with errors: tree-sitter error nodes for Java and
  Scala, syntactic diagnostics for TypeScript. The file is still measured and its
  numbers may be understated, so a value from a flagged file is cited
  `[UNVERIFIED]`.
- The Scala grammar rejects some valid Scala 2 syntax. Three constructs are a typed
  lambda parameter without parentheses in a block (`{ x: T => ... }`), the unit
  pattern `()` nested in an extractor pattern, and two guards in a row in a `for`
  comprehension (`for (x <- xs if a if b)`). A file with one of them is reported with
  `parse_error: true` and its numbers are lower bounds: the lambda body, the pattern
  or the first guard sits inside the error node and its decisions are not counted.

`sha256` is the digest of the bytes on disk. `loc` counts lines like `grep -c ''`:
CRLF is normalised and there is no phantom last line.

The workspace walk skips `node_modules`, `dist`, `.git`, `target`, `.bsp`, `.metals`
and `.bloop` at any depth, in TypeScript trees too. A path under a skipped directory
is still measured in diff mode when the diff names it, and its `importers` of 0 means
that no graph reads it, not a count. An area selector naming such a directory answers
`PATH_NOT_IN_SCOPE`. A symlink to a source file inside the root is enumerated under
both paths.

### Units in Java and Scala

The rules mirror the TypeScript ones.

- A unit is a method with a body, a constructor or a compact constructor in Java,
  and a `def` with a body in Scala. A bodiless or abstract method is not a unit but
  stays selectable as `function`.
- A lambda is folded into the nearest enclosing named unit: its decisions count
  there and it is not counted in `functions`. A lambda with no enclosing named unit
  (a field initializer, a class or object body) stays its own `(anonymous)` unit.
  TypeScript arrow functions keep being units; that is a different rule. So
  `functions` for a file full of such lambdas, such as the blocks of a ScalaTest
  spec, exceeds the named functions a shell fallback counts: compare named
  functions only.
- A decision point is an `if`, a loop, a non-default `case`, a `catch`, a ternary
  and each `&&` or `||`. Scala adds for-guards. In Scala a trailing `&&` or `||` at
  the end of a line counts, including the lines that continue a brace-less `def`: the
  grammar splits such a chain into sibling statements, and the server attaches them to
  the `def` while the chain continues. The chain stops at a blank line, and a
  definition is never absorbed. A leading `&&` or `||` at the start of a continuation
  line is not counted: default Scala 2.13 reads it as a separate statement, because
  leading infix operators are Scala 3 syntax.
  A bare `case _` is the default and does not count. A `catch` counts once, plus
  each non-default inner case. A guard directly on a case adds no second point.
- Code outside any unit, such as static initializers and field or `val`
  initializers, is not measured.

Selectors: in Java, `class` is a class, interface, enum or record (not an
`@interface`) and `function` is a method or constructor. In Scala, `class` is a
class, case class, object or trait and `function` is a `def`, abstract ones
included. A repeated name, an overload or a class and its companion object, is
refused as ambiguous with every line listed.

### Importers in Java and Scala

For Java and Scala, `importers` is approximate. It is built from an index of
fully-qualified top-level types, taken from the package declaration and the type
names and never from the directory layout. The index is shared by both languages,
so a Scala import of a Java type counts. A file's importers are the union over all
its top-level types.

Resolved: single imports (nested types and static members by longest prefix),
wildcards (a package wildcard resolves per type to the nearest file), Scala selector
lists with renames, `_` wildcards and `X => _` hiding, and Scala imports nested at
any depth. When several files declare the same type, as in a multi-module build, the
importer resolves to the nearest one by directory.

Not counted, so `importers: 0` never means unused: a same-package reference with no
import, a fully-qualified use with no import, Scala braced `package a.b { }` blocks
and package objects inside them, `_root_` and package-relative imports, Scala 3 `as`
renames and hiding (`{X as _}`), `given` selectors and type aliases (Scala 2 only).

Scala package objects: a `package object pp { ... }` at the root of a file indexes its
direct class, case class, object and trait members as types of package `P.pp`, so
`import P.pp.X` and `import P.pp._` reach the file. Its `val`, `def` and `type`
members are not types and are not indexed. A selector list that hides a name and
also has a wildcard (`{Target => _, _}`) does not reach the hidden name through the
wildcard.

The TypeScript graph and the JVM graph are separate. Each is built only when a file
of that language is in the result and `importers` is selected.

`preview` reports what a rule set would do. It takes a recipe and the paths it may
touch, and answers the paths and ranges that would change, a line diff, the delta
each file's metrics would carry, the digest of the change and `applied: false`. The
edited text is held in memory and rendered; the tree is never written. `preview`
stays TypeScript only: after the path is validated against the root, any other
path is answered `LANGUAGE_UNSUPPORTED`.

Both verbs publish their answer twice, and the two copies are one document: the JSON
the text block spells and the structured copy a client reads without parsing it. Each
verb advertises its `outputSchema`, so a client validates an answer against the shape
it was promised instead of inferring it from one sample. A refusal carries its typed
body in the text block and no structured copy.

## Requirements

Node 22.19 or newer. The tests run on `node --test`, which strips the TypeScript
types of the sources without a build step.

The package declares 7 runtime dependencies, and `package-lock.json` pins every
installed version; only the SDK and the three tree-sitter packages are exact in
`package.json`. Among them are `web-tree-sitter` and the
`tree-sitter-java` and `tree-sitter-scala` packages, of which only the `.wasm` files
are loaded. The native bindings of those packages are never loaded by the server. On
npm 10 and 11 their install scripts run `node-gyp-build`, which loads the prebuilt
native binding during install (prebuilds exist for darwin, linux and win32 on x64 and
arm64 only; elsewhere it falls back to compiling with python3 and a C toolchain). The
package ships a `.npmrc` with `ignore-scripts=true` and the install steps pass
`--ignore-scripts` too; npm 12 blocks the scripts by default. The grammars load once at
startup, and a failure to load exits non-zero before the server serves, which also
stops TypeScript-only use. A parser that returns no tree is an internal, untyped error.

The Java and Scala walkers are iterative, so a 7000-term chain does not overflow the
stack; parse time can still grow with depth. The TypeScript walkers are recursive.

## Install and build

```sh
npm ci --ignore-scripts
npm run build
```

`npm ci --ignore-scripts` installs exactly what `package-lock.json` pins. `npm run build` writes
`dist/`, which holds the two entries: `dist/index.js` for the stdio transport and
`dist/cli.js` for the argv form of the same two verbs.

## Configuration

The transport is stdio. The server measures the working directory of the process,
so it is launched from the root of the project it reports on, and the answer echoes
that root as `"."` instead of an absolute path.

The shape of an entry is the one [`harness/mcp.example.json`](../../harness/mcp.example.json)
shows. Every value below is a placeholder; a generated configuration belongs to the
harness that reads it.

```json
{
  "mcpServers": {
    "refactor-report": {
      "command": "node",
      "args": [
        "<path to mcps/refactor-report/dist/index.js>"
      ],
      "description": "measure a TypeScript, Java or Scala 2 tree and preview a TypeScript refactoring without writing to disk"
    }
  }
}
```

## Rulesets

The rules travel with the server as YAML in `rulesets/`, and a recipe names one as
`<file>.yaml#sha256:<12>`: the twelve characters are the prefix of the digest of the
published bytes, so a rule set edited after a recipe was written stops resolving
instead of running something else. `RULESET_DIR` points the loader at another
directory. The kinds of rule are a closed set in the code; the YAML only
parameterises them, and no threshold, verdict or priority lives in either.

## Scripts

| Script | What it does |
|---|---|
| `npm test` | Runs the unit tests on `node --test`, with no build step. |
| `npm run test:protocol` | Builds and speaks the protocol to `dist/index.js` over stdio: initialize, `tools/list`, and the `tools/call` refusals the schema and the service name. |
| `npm run test:cli` | Builds and replays each `evidence` command of a `measure` and of a `preview` answer from the tree the answer read, comparing the value it printed. |
| `npm run typecheck` | Type-checks the sources, the tests and both entries with `tsc --noEmit`. |
| `npm run build` | Emits `dist/` from `tsconfig.build.json`. |

`npm test` carries the read-only guarantee of this package, twice. The static check
reads the sources and refuses a filesystem write, a program other than `git` with the
three subcommands `rev-parse`, `diff` and `ls-files`, and a runtime dependency
outside the seven the manifest declares. The dynamic check measures and previews a tree
and compares its sha256 manifest before and after; it skips unless
`REFACTOR_REPORT_TARGET` names the tree to measure, for example:

```sh
REFACTOR_REPORT_TARGET=src npm test
```

## What it measures, and who runs each measurement

This server is the measurer for the artifacts that consume it: a detection run and the plan built on
its candidates. It answers `loc`, `functions`, `max_complexity`, `importers`, `sha256` and
`parse_error` per file, for one of the four areas or for a diff against a base commit, and every
value travels with the command that reproduces it. It does not judge: no threshold, verdict or
priority lives here.

Who runs a measurement depends on the metric:

| Metric | Who runs it |
|---|---|
| `loc`, `functions`, `max_complexity`, `importers`, `sha256`, `parse_error` | this server, when a harness has it configured; otherwise the caller, with the shell recipes below |
| the occurrence count behind a detection threshold | the detection run, with a `grep` it records together with its hit count |
| the manifest digest that identifies a scope | the caller, from the scope it declared, digesting each file with this server or with the recipe below |

Neither the planner in its `plan` mode nor the executor measures: their command lists are closed,
and no form on either list authorizes it.

Two readings of a report follow from that:

- On a mixed tree, `measure --area` reports fewer files than the declared scope holds. The server
  measures TypeScript, Java and Scala files only, so its report cross-checks the per-file digests and
  never replaces the caller's manifest.
- A report is not a baseline. Nothing here is persisted across runs, and no answer is compared
  against a previous one.

### Recipes for what this server does not cover

When the server is not configured, or for a language it does not measure, the caller runs one
command per value, from the repository root, and records the command it actually ran beside the
value.

- `sha256` = `sha256sum -- <path>` (first field). Where `sha256sum` is missing (macOS before 15 does
  not ship it), `shasum -a 256 -- <path>` prints the same first field; `shasum` mimics GNU
  `sha256sum` and needs Perl, and on a minimal Alpine image it comes from the separate `perl-utils`
  package.
- `loc` = `grep -c '' -- <path>`. It counts a last line without a newline, like the server; `wc -l`
  misses it by one.
- `functions` = a per-language declaration grep. It counts approximate NAMED functions, lambdas
  excluded, so it is not the server's `functions`: there a lambda counts as a unit only when no named
  function encloses it, and on lambda-heavy files expect the shell count 30-50% below the server's
  value. It is approximate, and any citation of it must say so. Known remaining misses: a Scala `def`
  whose signature spans lines and whose first line ends in an identifier without `=` is dropped; a
  multi-line abstract declaration ending in `,` is counted; generic-heavy declarations split over
  lines can be off by one.
  - Java (three stages in a pipeline): `grep -E '^[[:space:]]*(@[[:alnum:]_.]+(\([^)]*\))?[[:space:]]+)*[][[:alnum:]_<>?,.][][[:alnum:]_<>?,.[:space:]]*[[:space:]][[:alnum:]_]+[[:space:]]*\(|^[[:space:]]*[A-Z][[:alnum:]_]*[[:space:]]*\(.*\)[[:space:]]*(throws [[:alnum:]_., ]+)?\{[[:space:]]*$' -- <path> | grep -vE ';[[:space:]]*$' | grep -cvE '(^|[[:space:]])(record|class|interface|enum|return|new|throw|else|assert|case|yield|import|package)[[:space:](]|^[[:space:]]*(if|for|while|switch|synchronized|catch|try)[[:space:]]*\('`
  - Scala: `grep -E '^[[:space:]]*(@[[:alnum:]_.]+(\([^)]*\))?[[:space:]]+)*(((private|protected)(\[[[:alnum:]_]+\])?|override|final|implicit|lazy|abstract)[[:space:]]+)*def[[:space:]]' -- <path> | grep -cvE '^[^=]*[])[:alnum:]_][[:space:]]*$'`
  - TypeScript (not validated; validate against the server before use): `grep -cE '(^|[^[:alnum:]_$])function([^[:alnum:]_$]|$)|=>' -- <path>`
  - Any other language: `functions` is unavailable.
- `max_complexity` and `importers` have no shell recipe: they are this server's, and a citation of
  either without the server is unverified.
- Stamp: run `date -u +%Y-%m-%dT%H:%M:%SZ` before the recipes, and stamp the measures with its output
  at emission, never typed in or filled in afterwards.

## What it does not do

It does not write, it does not apply a change, and it does not judge. There is no
quality threshold, no verdict and no priority in this server: those belong to the
agent that reads its reports. It measures TypeScript, Java and Scala 2 only, and
never claims to have measured JavaScript, Kotlin, `.sc` or `.sbt` files, and makes no
accuracy claim about Scala 3 syntax. It has no `preview` for Java or Scala. For languages and cases outside this
scope, the recipes above are the fallback.
