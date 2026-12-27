# Pull request body

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in SKILL.md.

## Preconditions and target

`M pr-body` requires the `verified` state, a registered `push` and exactly one approved `open-pr` in
the sealed request. Its target is the `bodyFile` that operation names, resolved inside the run
directory. The `open-pr` parser refuses with `TOOL_REFUSED` an absolute path, a `..` segment, `.git`, a
name whose last segment is empty or `.`, a run store file (`run.json`, `config.json`, `run.lock`), a
path under one of those store files and any path under the sealed `review/` directory. `pr-body` refuses the same names with `TICKET_INVALID`: an escaping `bodyFile`, the run directory itself, a file the run store owns and a path under one. The guard reads that same file and `gh pr create` publishes it, so
the body `pr-body` writes, the body the guard reads and the body of the pull request are one file.
The command adds no receipt and changes no revision. Two runs over the same ledger produce
identical bytes.

## Sections

The body describes the code change the run verified, in four sections and nothing else, in a fixed
order:

1. `## What this change does`: one row per sealed step of the plan, in the order the plan declares
   them, `- step <n>: <action> — covers <SC-n>`, carrying the `action` of the step line and the
   success criterion the step line seals as its `covers`, without ticket prose;
2. `## Success criteria`: one row per `SC-<n>` of the goal, `- SC-1: <observation> — steps 1, 3`,
   naming the steps whose `covers` is that id, and `none` for a criterion no step covers;
3. `## Findings`, only when the review left a finding, holding one row per finding with its title:
   `- resolved: <title>` for a finding the review confirmed resolved and for one the committed
   direct fix answered, and `- pending: <title>` for a finding the blocked gate still holds; a
   clean review carries no such section;
4. `## Verdict`: one prose sentence naming the verdict the sealed review closed and its gate.

## White list, refusals and cuts

The bundle is a white list: the review's findings and the goal criteria enter, and nothing else of
the run does. A hash, a receipt, a `revision` counter, an `argv` or a `cwd`, a stream tail, the
approved plan text, ticket prose, the repository directory, the review directories, raw diffs, raw
responses, keys, headers, `usage`, `cost`, `energy`, `confidence` and `joint` never enter. The
projection is refused with `TOOL_REFUSED` when the body it would render carries a sha256 digest of 64
hex digits, the `source: "endpoint"` row, a printed receipt row `receipt <n>`, a printed revision
counter `revision=<n>` or `revision: <n>`, a printed `argv:`/`argv=` or `cwd:`/`cwd=` field, or a
printed seat decision row `decision <n>`; the words of the plan, of the goal and of the findings
render as prose, and a refused projection writes no body: the exclusion is a refusal, never a cut.

Every value is sanitized before any cut. The absolute paths and the credential forms of the selected
fields become `[redacted:absolute-path]` and `[redacted:credential]`, and the Markdown specials of a
row are escaped so no fence, emphasis or link opens. A residue that survives stops with `TOOL_REFUSED`
and writes no body, and the check reads the escapes through, so a credential the body escaped still
stops it.

A stream is cut at 3072 bytes of valid UTF-8 with the mark `…[elided]…` around its head and its tail.
A list keeps whole initial and final rows around `…[N item(s) elided]…` and declares `items=N`. Each
section holds its own budget: the steps and the criteria 8 KiB each, the findings 4 KiB and the
verdict 1 KiB. A body over 48 KiB is `EVIDENCE_TOO_LARGE`, never a silent cut.

`STORE_INCONSISTENT` refuses a ledger whose review is not the registered head, whose sealed objective is not the range its
`rangeBase` (the approved base when the row carries none) and `head` spell, and whose linked
`items.json` is missing, unreadable or does not hash to the hash the review sealed. `pr-body`
replaces an existing body file with the
projection, and the open-pr guard refuses a body file whose bytes are not the projection with
`WORKSPACE_MISMATCH`.
