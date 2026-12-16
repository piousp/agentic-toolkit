# Installation

Artifacts install by copying or linking a directory into a harness. A skill or
an agent needs no package manager, no build step and no dependency beyond the
harness itself; an MCP server is the exception, and its own section says what it
needs.

This page covers skills, agents and MCP servers.
Start with the Installer section: it installs every agent, every skill, the
harness prompt and, for pi, the seed files. The hand steps for the prompt and
its settings in [`../harness/README.md`](../harness/README.md), and the `ln -s`
commands in the Skills section, are the manual alternative.

## Installer

`scripts/install.sh` (POSIX sh, Linux and macOS) and `scripts/install.ps1`
(PowerShell, Windows) install every agent, every skill, the harness prompt and,
for pi, the seed files, into a harness directory.
Both follow one contract, with two differences:

- `install.ps1` always copies, and it refuses a manifest that holds `link`
  records: install and `--uninstall` both exit 2. Run
  `sh scripts/install.sh --uninstall` on that target first; a target installed
  with `install.sh --copy` holds no `link` records.
- Interruption handling exists only in `install.sh`: an interrupted run stops
  cleanly with exit 2 and a manifest that lists everything it created. An
  interrupted `install.ps1` run may leave created objects out of the manifest.

```sh
sh scripts/install.sh --dry-run                    # pi, default target
sh scripts/install.sh --harness claude --dry-run   # Claude Code
sh scripts/install.sh --harness claude             # install
sh scripts/install.sh --harness claude --uninstall # remove what it installed
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 --harness claude --dry-run
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 --harness claude
```

Run with `--dry-run` first: it prints every action, writes nothing, and its
report is the one the real run produces.

| Flag | Default | Meaning |
|---|---|---|
| `--harness pi\|claude` | `pi` | Harness to install into |
| `--target DIR` | per harness | Harness directory; a relative path resolves against the working directory |
| `--lang en\|es` | `en` | Language of the harness prompt |
| `--copy` | off | Copy instead of symlink; `install.ps1` accepts it and ignores it |
| `--dry-run` | off | Print the actions, write nothing |
| `--uninstall` | off | Remove what a previous run installed |

The default target is `PI_CODING_AGENT_DIR` or `~/.pi/agent` for `pi`, and
`CLAUDE_CONFIG_DIR` or `~/.claude` for `claude`. `--target` wins over both.
With no `--target`, no harness variable and no `HOME`, both installers exit 2
with `HOME is not set; pass --target DIR`. A missing target is created.

### Layout

| In the target | From the repository | Harness |
|---|---|---|
| `agents/<name>/` | `agents/<category>/<name>/`, flattened one level | both |
| `skills/<name>/` | `skills/<category>/<name>/`, flattened one level | both |
| `AGENTS.md` | `harness/PROMPT.md` or `harness/PROMPT.es.md` | pi |
| `CLAUDE.md` | `harness/PROMPT.md` or `harness/PROMPT.es.md` | claude |
| `settings.json`, `mcp.json` | `harness/settings.example.json`, `harness/mcp.example.json` | pi, only when absent |

Flattening keeps `references/`, `scripts/` and `tests/` with each agent and
skill. The category directories are never discovery targets.

### Link and copy

On Linux and macOS the default links: each agent, each skill and the prompt
become symlinks into the clone, so a `git pull` updates the installation.
`--copy` copies instead. On Windows the installer always copies, and
`--copy` changes nothing. Seed files are always copied, so editing them never
touches the clone.

A target installed in one mode is not switched to the other: the affected
entries report `skip` until `--uninstall` removes them.

### Report and exit codes

Each entry prints one line, `<verb>: <path>`:

| Verb | Meaning |
|---|---|
| `create` | Did not exist; created |
| `update` | Installed earlier and the source changed; replaced |
| `unchanged` | Already as the installer would leave it |
| `present` | Exists and is left alone; `present (not managed)` marks a matching link or file the installer did not make |
| `skip` | Conflicts with what is there; left alone, with the reason in parentheses |

The last line counts them: `install: N create, N update, N unchanged, N present,
N skip; harness ..., mode ..., lang ..., target ...`. A dry run starts the last
line with `dry run install:` and ends it with `nothing written`.

| Exit | Meaning |
|---|---|
| 0 | Done, nothing skipped |
| 1 | Finished, but at least one entry was skipped (or, on uninstall, kept as modified) |
| 2 | Invalid arguments; an unusable target (not a directory, a dangling link) or manifest (malformed, a UTF-8 BOM, a path that escapes the target, or, for `install.ps1`, `link` records); an unreadable source file or directory; a tab or newline in a path; an unset `HOME` without `--target`; a missing SHA-256 tool (`install.sh`); an interrupted `install.sh` run; or a failed write |

The installer is idempotent and never overwrites what it did not install: a file
in the way, a link pointing elsewhere or a foreign agent or skill directory is
reported `skip (not installed by this installer)` and kept. The containers
`agents/` and `skills/` are the exception: one that exists and is not in the
manifest, even as a symlink to another directory, is `present`, and entries
install through it. An entry the installer recorded and that changed since is
`skip (modified since install)`: an edited file, a redirected link, or a
directory replaced by a file or a link.
Everything below a skipped directory is left alone and prints no line.

### Uninstall

`--uninstall` is driven by the manifest, `.agentic-toolkit.manifest`, which
the installer writes at the root of the target. It lists each path it created:
the kind (`dir`, `link` or `file`), the path relative to the target, and a
value (`-` for a directory, the link destination, or the SHA-256 of a file).
The first line must be exactly `# agentic-toolkit manifest v1`; a UTF-8 BOM
before it makes both installers reject the manifest as malformed (exit 2).
Fields are tab-separated.

Uninstall removes an entry only when it still matches its record. It prints
`remove`, `absent` or `keep` per entry. `keep (modified since install)`, exit 1,
covers a modified file, a changed link, a recorded directory replaced by a file
or a link, and every record below a replaced directory. A directory that still
holds other files is kept (`keep (not empty)`). It never removes the target
directory, and never touches a path the manifest does not list. A target with no
manifest reports `nothing to uninstall`.

A real uninstall deletes the manifest at the end even when entries were kept, so
kept entries become unmanaged: a later `--uninstall` no longer lists them, and a
later install does not treat them as its own. A dry run keeps the manifest.

### Migrating from the retired agent linker

- An agent link made by the retired linker script reports
  `present (not managed)`, and `--uninstall` does not remove it. This holds
  only in the default link mode and only when its target string equals the one
  the installer would write. The installer resolves the clone path physically,
  so a clone reached through a symlinked path produces
  `skip (not installed by this installer)` instead. When you see that skip,
  remove those old links first.
- A hand-made link to a whole skill category duplicates every skill the
  installer adds under `skills/<name>/`. Remove the category link first.

### Claude Code notes

- The `tools:` field in an agent's frontmatter holds pi tool names. It is
  installed unchanged and is not translated to Claude Code tool names.
- User-scope MCP configuration, `~/.claude.json`, is never touched. Register
  servers with the Claude Code tooling.
- Claude Code discovers symlinked agent and skill directories, and copied agent
  directories holding `AGENT.md`. This was checked by hand with Claude Code
  2.1.x (2.1.332 at the start of the check; the exact version of each run was
  not recorded): the test fixture under `tests/fixtures/install/` was installed
  into a project-level `.claude/` directory with `--harness claude`, and
  `claude -p` listed the installed agents and the skill.
- Whether an agent reads its `references/` at run time is not verified.

## Skills

The installer is the primary path; the `ln -s` commands below are the manual
alternative, and the category link duplicates every skill the installer adds, so
use one or the other.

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
one level deep. The installer flattens `agents/<category>/<name>/` to
`<agents-dir>/<name>/`, so `references/`, `scripts/` and `tests/` travel with
the agent.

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

`scripts/pre_push.sh` runs the seven offline checks in one command and can be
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
