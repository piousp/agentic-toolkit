# Installation

Artifacts install by copying or linking a directory into a harness. A skill or
an agent needs no package manager, no build step and no dependency beyond the
harness itself; an MCP server is the exception, and its own section says what it
needs.

This page covers skills, agents and MCP servers. The harness prompt and its
settings live in [`../harness/README.md`](../harness/README.md).

## Skills

A skill is a directory holding a `SKILL.md`. The reference harness discovers
them recursively, so one symlink installs a whole category:

```sh
ln -s "$PWD/skills/<category>" "$HOME/.pi/agent/skills/<category>"
```

Link a single skill the same way when the rest of the category is noise:

```sh
ln -s "$PWD/skills/<category>/<name>" "$HOME/.pi/agent/skills/<name>"
```

## Agents

The repository keeps agents under a category directory, while the harness looks
one level deep. `scripts/link_agents.sh` closes the gap:

```sh
scripts/link_agents.sh --dry-run   # print what would be linked
scripts/link_agents.sh             # link every agent into the harness directory
```

The script links `agents/<category>/<name>/` to
`$PI_CODING_AGENT_DIR/agents/<name>/`, so `references/`, `scripts/` and
`tests/` travel with the agent. It is a development helper, not an installer,
and it never deletes anything.

## MCP servers

A server is a directory under `mcps/` with its own `package.json`. It is built
once in the clone and registered in the harness configuration, and the harness
launches the built entry from the root of the project it should measure.

`refactor-report` is the one this repository ships. Node 22.19 or newer is
required.

1. Build it in the clone:

   ```sh
   cd mcps/refactor-report
   npm ci --ignore-scripts
   npm run build
   ```

   `npm ci --ignore-scripts` installs exactly what `package-lock.json` pins and `npm run build`
   writes `dist/`, which holds `dist/index.js` for the stdio transport and
   `dist/cli.js` for the argv form of the same two verbs.

2. Register the entry in the harness configuration,
   `${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}/mcp.json`, copying the shape
   [`../harness/mcp.example.json`](../harness/mcp.example.json) shows. Replace
   the two placeholders: the server name, and the path to `dist/index.js` in the
   clone.

3. Start or restart the harness from the root of the project the server will
   measure. The server reports on the working directory of the process, so it
   must not be launched from the clone unless the clone is the project being
   measured.

4. Check that the harness lists the server with its two verbs, `measure` and
   `preview`. `npm run test:protocol` inside the package answers `initialize`
   and `tools/list` over stdio without a harness, and is the fastest way to
   prove the build speaks the protocol before blaming the configuration.

The answer of each verb travels twice: the JSON the text block spells and the
structured copy the harness validates against the `outputSchema` the verb
advertises. The server is read-only: it measures and previews, and it never
writes to the tree.

## Optional: checks before a push

`scripts/pre_push.sh` runs the six offline checks in one command and can be
installed as the pre-push hook:

```sh
ln -s ../../scripts/pre_push.sh .git/hooks/pre-push
```

CI remains the authority: the hook checks the tree as it is, not the index, and
a push can skip it with `--no-verify`.

The overlap check needs a decision model, so it runs in CI only. To run it by
hand, set `TOOLKIT_JUDGE_BASE_URL`, `TOOLKIT_JUDGE_MODEL` and
`TOOLKIT_JUDGE_API_KEY` first:

```sh
scripts/check_overlap.py skills/<category>/<name>/SKILL.md
```
