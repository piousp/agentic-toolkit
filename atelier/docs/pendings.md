# Pendings

Open decisions and known gaps, recorded here instead of being fixed in this change. These are not work items ordered by value: they are the things a reader would otherwise find by stumbling into them.

## Scope of the repository

- The decision log in `docs/conventions.md` reads "Skills, agents and MCP servers; no harness plugins, no npm packages". This directory contradicts that row: it is a private package with dependencies, committed with the row untouched, by explicit decision rather than oversight. Two ways out, and only two: amend the row so the exception and its reason are part of the record, or move the package out of the repository and leave the document true as written.
- The package was hidden from `git status` by a local entry in `.git/info/exclude`, added so that the prototype stayed unpublished while it was being written. No clone inherits that file, so the exclusion was never a rule; it was removed when this directory was committed.

## Checks

- `tests/run_tests.sh` and the workflow run the six offline checks and install nothing. The package's 191 tests need `npm ci` and a job with a Node toolchain; neither exists. The published MCP server is in the same position, so the missing piece is one job shape for both, not a special case for this directory.
- The portability scan refuses provider and model identifiers in every tracked file, and the documentation language is English. The names a real run used therefore cannot be written here, and its record stays outside the repository: a run is auditable, but not from a clone.
- The overlap check judges skills, agents and MCP servers by their paths. A package is invisible to it, so this directory went through it unjudged, and so would anything else that does not look like one of the three artifact kinds.
- `scripts/check_changelog.py` validates the shape of an entry, not that a change carries one. A change committed without a changelog entry passes every check.
- The directory carries no instructions file of its own, unlike `skills/`, `agents/` and `mcps/`. `docs/handoff.md` describes the prototype instead of stating the rules for changing it, so whoever edits the package reads prose where the rest of the repository reads a contract.

## Known gaps in the prototype

- The catalog maps each declared model through a fixed shape of ten fields and drops seven optional ones the library's model type accepts: `inputLimits`, `headers`, `type`, `thinkingLevelMap`, `promptCache`, `samplingParams` and `samplingParamsByThinkingLevel`. A file that declares one gets no error and no effect.
- The `compat` block is validated against the library's compiled schema, which ignores the keys it does not know, so a misspelled flag is accepted and changes nothing. Loading a file that declared an unknown compat key confirmed it: the catalog accepted the provider and the model.
- `judgeRequest` and its `JudgeRequest` type in `src/machine.ts` have no production caller. Only a test reaches them, and only to assert that they return nothing.
- The five assumptions the planner took — a local exception to the repository scope, a human writing and approving the ticket, the slice ending at the verdict, credentials only from the environment, and the named test seams — were recorded as taken, with no objection on the record.
- No lock between concurrent processes. The run record is a SQLite database and the admission is a compare-and-set inside one commit, which held under a real run but does not cover two shells started by hand.
- `resume` is covered from a state left in the store, not from a process killed while an attempt was in flight.
