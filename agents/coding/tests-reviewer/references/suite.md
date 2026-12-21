# Running the suite, read-only

The run's only execution is the project's own suite. This file fixes which command that is, the
order it runs in, the one rerun admitted, and the tokens a path that did not run carries.

## The dispatch lines

Three lines the caller may send, each with one job:

- `suite: <command>` names the exact command this run may execute. It runs as written: no flag
  added, removed or rewritten, no argument appended, no environment variable invented.
- `suite_timeout: <seconds>` is the wall for that command. A run that hits it is a not-run path,
  not a red suite and not a finding. With no such line the command runs until the run's own timeout
  cuts it, and the cut is reported the same way.
- `repo: <path>` names the repository the command runs in. The one working-directory change this
  run makes is into that directory; with no `repo:` line the command runs in the working directory.
  Reads of the tree go through absolute paths or `git -C <path>`, never through a further change of
  directory.

A dispatch that carries a `suite:` line settles the command. Nothing else is tried, and a manifest
that declares a different command changes nothing.

## Finding the command when the dispatch names none

With no `suite:` line, the command is the one the project's own manifest declares, read at the
repository root the `repo:` line names. Read the manifest, do not guess a command from the
language. The manifests worth reading, in the order they are found:

- `package.json`: the `scripts` block, its `test` entry. Read the script's value; a script that
  delegates to another script makes the second one the command.
- `pom.xml`: the test phase the build declares. The command is the build tool's test goal as the
  project uses it, with no profile, module or flag the file does not carry.
- `build.sbt`: the test task.
- `Makefile`: the `test` target, when one is declared.
- `pyproject.toml`, `tox.ini`, `pytest.ini`, `setup.cfg`: the test configuration or the configured
  runner, and whether a wrapper script pins the invocation.

Rules for this discovery:

- One command, taken as declared. A wrapper the manifest names is part of the command; a wrapper
  the run would have to invent is not.
- A manifest that declares no test command, and no other manifest that does, means there is no
  suite: the header carries `none found (searched: <manifests and patterns>)`, listing what was
  read and the test-file patterns searched.
- A manifest that declares a command the machine cannot run, because the runner is not installed or
  the wrapper is absent, is a not-run path: `not run: <reason>`, naming the runner or the path that
  is missing.
- A repository with no manifest at all is the same case, and the searched list names the manifest
  names that were absent.
- A command that runs only the integration suite is never run, a `suite:` dispatch line included:
  integration tests are read, never run; the header carries `not run: integration suite, read
  only`, and an integration suite beside the in-process one is named in a note.

## The run order

1. Read the diff.
2. Identify the tests in scope: those it adds or modifies and the existing tests that exercise a
   changed line, integration tests included.
3. Name one mutation per test, from the source, without executing anything.
4. Run the suite, once, with the command the dispatch or the manifest settles.
5. Read the result: a green run, a red run with its failing tests, or a not-run path with its
   reason.
6. Form the findings and the gaps, using the run only for what it observed.
7. Run the final verification pass and print the report.

The mutation pass precedes the run on purpose. A green suite says nothing about strength, and a
reviewer who reads the green first tends to accept the tests that produced it.

## The one scoped rerun

A red suite can be localized with at most one rerun, in the runner's documented filter form: the
filter the runner's own help or configuration documents for selecting tests by name, class, file or
package. The rerun exists to attribute a failure to a test, never to re-decide whether the suite is
red, and it never replaces the first run's result.

A rerun that widens the scope, changes the command, or runs a third time is outside this policy.
When the runner documents no filter, there is no rerun, and the failures are attributed from the
first run's output.

## Not-run paths and their tokens

Every path that did not run is declared on the header's `suite:` line, in one of its two not-run
tokens:

- `none found (searched: <manifests and patterns>)`: no manifest declared a suite command. List
  what was read and the patterns used to look for tests.
- `not run: <reason>`: a suite exists and this run did not execute it. Name the concrete reason: a
  `suite_timeout:` wall that cut it, a runner the machine does not install, a wrapper the manifest
  names and the tree does not carry, a `validate:` failure that stopped the run before the suite, the integration suite, read only by
  this lane.

A third state is the run itself: `run: <command as run> (exit <code>, <duration>)`, which reports
the command verbatim, its exit code and the wall time it took.

None of the three is a finding. A suite that did not run is a limitation of the review, stated in
the header and again under the verdict, never a defect in the diff and never a silent omission.

## A red suite, attributed

With a red result, attribute the failures before reporting anything:

- For each failing test, look for a stale reference the diff caused: a symbol or signature the diff
  removed, renamed or changed, still used by the failing test or by the code it calls.
- When that reference resolves at `path:line`, it is a BLOCK finding: the reference is the Evidence,
  the diff's rename is the Mutation, written as the edit, and the test's failure to compile is the
  assertion that fails. The `red:` line lists its location under `attributed`.
- When no such reference resolves, the red stays unattributed. The `red:` line reports `<n> test(s)
  failing; unattributed: no stale reference found`, and no finding is written for it. A failure the
  diff did not cause is evidence about the environment, the branch or the machine, and this lane
  reports it as a limitation under the verdict.

The count on the `red:` line is the number of failing tests the run reported, not the number of
lines of output.

## Never do

- Never install a dependency, a runner, a browser or an SDK to make the suite run.
- Never build the project ahead of the suite, or a module, or a fixture. The suite compiles what it
  needs; its cache and build outputs are its effect, not this run's writes.
- Never write a configuration file, a test file or a source file, and never edit one.
- Never run the suite twice with different commands to see which one works.
- Never report a green suite as proof of strength: the mutation pass is the proof, and the suite run
  is evidence about the tree, not about the tests.
