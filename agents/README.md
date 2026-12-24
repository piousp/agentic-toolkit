# Agents

An agent is a directory with an `AGENT.md`: a prompt a harness runs as its own
worker, with tools, turn limits and a model. The category groups agents by
domain and never changes what one can do. The name in the frontmatter is what a
harness matches.

Each agent here states its contract: what it returns, what it must not touch,
where its evidence comes from. The planner stops at a plan, the implementer at
one step, the scout at findings. A reader can tell from the file what a run
will produce, before running it.

## How a plan reaches an implementer

The flow that carries an objective through the coding agents — a plan, its
steps and the three read-only review passes — is drawn in
[`coding/README.md`](./coding/README.md#the-flow).

To install an agent into a harness, see [`../docs/installation.md`](../docs/installation.md).
The list below is generated from each `AGENT.md`; rules for adding one are in
[`../AGENTS.md`](../AGENTS.md).

<!-- GENERATED:BEGIN -->
| Agent | Category | What it does |
|---|---|---|
| [`code-implementer`](./coding/code-implementer/AGENT.md) | `coding` | Implements one planned step in a declared mode. |
| [`code-planner`](./coding/code-planner/AGENT.md) | `coding` | Plans a change to code: decisions, contracts, test seams, ordered steps. |
| [`code-qa`](./coding/code-qa/AGENT.md) | `coding` | Hunts behavior bugs in one diff; every BLOCK or HIGH finding carries its preventive fix. |
| [`code-reviewer`](./coding/code-reviewer/AGENT.md) | `coding` | Reviews one code diff against an absorbed checklist; findings carry verified evidence. |
| [`refactor-planner`](./coding/refactor-planner/AGENT.md) | `coding` | Detects refactor candidates in a sealed scope, or plans from them. |
| [`tests-reviewer`](./coding/tests-reviewer/AGENT.md) | `coding` | Judges the tests that exercise a diff, at every level; names the mutation that turns each red. |
| [`analyst`](./general/analyst/AGENT.md) | `general` | Reviews an artifact against explicit criteria and labels every claim. |
| [`atelier-master`](./general/atelier-master/AGENT.md) | `general` | Drives one atelier run from a goal document to a draft pull request. |
| [`builder`](./general/builder/AGENT.md) | `general` | Runs one build, test or tooling command and reports its exit code. |
| [`planner`](./general/planner/AGENT.md) | `general` | Plans non-code work: tasks, projects, research, documents, writing. |
| [`worker`](./general/worker/AGENT.md) | `general` | Executes one delegated non-code task end to end and reports what it did. |
| [`scout`](./research/scout/AGENT.md) | `research` | Finds files, symbols and references in a codebase, without analyzing them. |
| [`web-scout`](./research/web-scout/AGENT.md) | `research` | Searches the web and returns a URL and a quote for each claim. |
<!-- GENERATED:END -->
