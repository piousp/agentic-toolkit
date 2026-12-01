# Pendings

Open decisions and known gaps, recorded here instead of being fixed in this change. These are not work items ordered by value: they are the things a reader would otherwise find by stumbling into them.

## Scope of the repository

- The decision log in [docs/conventions.md](../../docs/conventions.md) reads "Skills, agents and MCP servers; no harness plugins, no npm packages". This directory contradicts that row: it is a private package with dependencies, committed with the row untouched, by explicit decision rather than oversight. Two ways out, and only two: amend the row so the exception and its reason are part of the record, or move the package out of the repository and leave the document true as written.

## Checks

- `tests/run_tests.sh` and the workflow run the six offline checks and install nothing. The package's own tests need `npm ci` and a job with a Node toolchain; neither exists. The published MCP server is in the same position, so the missing piece is one job shape for both, not a special case for this directory.
- The portability scan refuses provider and model identifiers in every tracked file, and the documentation language is English. The names a real run used therefore cannot be written here, and its record stays outside the repository: a run is auditable, but not from a clone.
- The overlap check judges skills, agents and MCP servers by their paths. A package is invisible to it, so this directory went through it unjudged, and so would anything else that does not look like one of the three artifact kinds.
- `scripts/check_changelog.py` validates the shape of an entry, not that a change carries one. A change committed without a changelog entry passes every check.
- The directory carries no instructions file of its own, unlike `skills/`, `agents/` and `mcps/`. Whoever edits the package reads the repository's `AGENTS.md` and [handoff.md](handoff.md) instead of a contract in the shape the other directories use.

## Known gaps in the package

- The catalog reads ten fields of each declared model and ignores the rest, including seven the model library's model type accepts: `inputLimits`, `headers`, `type`, `thinkingLevelMap`, `promptCache`, `samplingParams` and `samplingParamsByThinkingLevel`. An unknown key in a model entry is never refused, so a file that declares one gets no error and no effect.
- The `compat` block is validated against the library's compiled schema, which accepts the keys it does not know, so a misspelled flag is accepted and changes nothing.
- The decision seat has one engine. `classifier` is a value of the closed engine vocabulary with no implementation; only the chat engine exists, and it is what every verdict, cycle count and candidate selection is answered through.
- A run's store is an operator argument and may live inside the workspace. A seat is kept out of it through the path policy, not through the reserved-segment guard, which names only `.git` and `.runs`; nothing exercises a store placed there.
- The run id of the round that follows is a naming choice made where the round opens, and nothing derives it.
- `RunView.restartLimit` reports the value the command line carried, not the one the store was opened with.
- No lock between concurrent processes. The run record is a SQLite database and the admission is a compare-and-set inside one commit, which does not cover two shells started by hand.
- A resume is covered from a store a dead process left behind, with the model replaced; a real process killed while a provider call was in flight is not.
