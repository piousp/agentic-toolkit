# agentic-toolkit

Skills, agents and MCP servers for coding agents, collected from daily use
rather than designed on a whiteboard.

A skill changes how a model handles one kind of task. An agent carries a task
from start to finish, with its own prompt, tools and turn limits. An MCP server
gives the agent a tool it did not have. The three stay apart because they do
different jobs; an artifact that drifts into another's job gets moved or cut.

Portability is the constraint behind every other decision. Plain Markdown,
relative paths, no account-bound model ids, no personal detail. An artifact
that needs one specific machine does not belong in the catalog.

Start with `skills/` when the model keeps getting one kind of judgment wrong.
Start with `agents/` when the work is a task to delegate whole.

## Requirements

A harness that reads `AGENTS.md` and skill directories. Pi is the reference;
any harness reading `skills/<name>/SKILL.md` or a directory-level `AGENTS.md`
works too. `python3` 3.9 or newer runs the repository checks.

## What is here

<!-- GENERATED:BEGIN -->
| Category | Agents | Skills |
|---|---|---|
| `coding` | 6 | 3 |
| `general` | 4 | 3 |
| `pi-tooling` | 0 | 1 |
| `research` | 2 | 0 |
| `writing` | 0 | 1 |
<!-- GENERATED:END -->

## Where to start

Three readings of this catalog, by the kind of work:

- The refactor cycle: the
  [refactor-planner](agents/coding/refactor-planner/README.md) agent has two
  modes, and a full cycle runs it twice. `mode: detect` turns a sealed diff or a
  declared area of code in any language, with dedicated cues for TypeScript,
  Java and Scala 2, into `RF-n` candidates, each with its evidence, its measure
  and its priority; the caller selects among them and dispatches `mode: plan`,
  which returns one disposition per candidate, the ordered steps with their test
  line and their `verify:`, and the seams it proposes. Execution is
  [code-implementer](agents/coding/code-implementer/README.md), one step per
  dispatch, and the numbers a plan cites come from the sealed candidate rows or,
  when a measurement is needed, from the server
  [refactor-report](mcps/refactor-report/README.md) or its shell recipes. A
  change whose behavior moves is planned first by
  [code-planner](agents/coding/code-planner/README.md), which returns the
  ordered steps, the seams it proposes and the test lines each step carries.
- The catalog as published: [`agents/README.md`](agents/README.md),
  [`skills/README.md`](skills/README.md) and [`mcps/README.md`](mcps/README.md)
  index every artifact with its one-line summary.
- The review of a change:
  [pablo-code-review](skills/coding/pablo-code-review/SKILL.md) takes a pull request
  URL or a commit range and runs the three read-only passes the change pipeline
  ends with: [code-reviewer](agents/coding/code-reviewer/AGENT.md),
  [code-qa](agents/coding/code-qa/AGENT.md) and
  [tests-reviewer](agents/coding/tests-reviewer/AGENT.md) read the same diff,
  none of them after another's report. The skill turns the three reports into
  one file per round: a verdict, a flowchart of the changed files, the merged
  findings with an explanation and a draft comment each, or, in
  `mode: code-review`, the mechanical findings report that `code-planner` reads.
  Scripts do every mechanical step, so two runs over the same reports write the
  same file.

## Install

Copy an artifact into the harness, or link it. [`docs/installation.md`](docs/installation.md)
holds the commands for skills, agents and the MCP servers this repository ships;
the harness prompt and its settings are in
[`harness/README.md`](harness/README.md).

## Contributing

Read [`docs/conventions.md`](docs/conventions.md) before adding an artifact, and
[`docs/roadmap.md`](docs/roadmap.md) before proposing one.

## License

MIT. See [`LICENSE`](LICENSE).
