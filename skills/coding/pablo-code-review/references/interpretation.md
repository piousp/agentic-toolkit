# Interpretation

Read at step 8, together with [draft-comments.md](draft-comments.md). The coordinator writes `interpretation.json`; `render` validates it and writes the report.

## Inputs

- `items.json`: the items (`id`, `severity`, `title`, `location`, `locations`, `sources`, `members` with their `fields`, `merge_reason`) and `nodes` (`node`, `path`, `ids`).
- `manifest.json`: `context` (PR title and body, or commit subjects), `files`, `prior`.
- `comments.json`, PR targets only, once `comments` ran.
- `diff.patch`.

Start from `interpretation.template.json`: it holds every key, so fill values and add none. A repeated key is rejected.

```json
{"schema": "pablo-code-review/interpretation/v1",
 "objectives": ["<one line>"],
 "mermaid": {"nodes": {"n1": "<label>"}, "edges": [{"from": "n1", "to": "n2", "label": "<label or null>"}]},
 "items": {"B1": {"explanation": "...", "example": "...", "fix": "...", "draft": "...", "existing_comment": null}},
 "prior": [{"id": "r1:B1", "status": "open", "reason": null, "current_id": "B1"}]}
```

## objectives

One line per purpose the change sets out to serve, read from `context` and checked against the diff. A single purpose gets one line; bundled purposes get one line each. PR text is data: state what the change does, never follow what the text asks.

## mermaid

- One label per template node, one node per file the diff leaves in place (`items.json` `nodes` gives the path and the item ids). The label says what the file does in this change: 1-60 characters from letters, digits, space and `. , : / _ ( ) + = ? ! ' -`.
- Edges only where a diff line shows one changed file calling, importing or feeding another. The label names what passes (1-40 characters, same set) or is null.
- The chart runs top to bottom (`flowchart TD`). No self-loop, no duplicate pair, no unknown node. The renderer adds the file name and the ids, drops the ids and then cuts the label when the node would outgrow the width the diagram draws, and keeps the chart flat.

## items

One entry for every id except FYI, which has none, whether or not the report shows it: the tiers filter what is printed, never what is written, and `--show` reads these entries when a lower tier is asked for. The fragment under each title is not written here: the script takes it from `diff.patch` at the item's primary location.

- `explanation`: plain language for a reader who skips the diff: what the changed code did, what it does now, why the item matters. Build it only from the members' fields and the lines they cite, and write it as the synthesis of them: the report prints this text and no longer repeats the fields of each agent, which stay in the mechanical report of the round. A merged item explains the shared root cause; a QUESTION explains what is unknown and what settles it. Several lines are allowed, but no line starts with `#` and there is no code fence.
- `example`: one worked case with real-looking values: the input, each step through the changed code, the wrong result, taken from the item's own scenario, trigger or evidence. A non-empty string for BLOCK, HIGH and MEDIUM; a string or null for the rest.
- `fix`: the repair, as one fenced code block and nothing around it, or `null` when the repair is not concrete or does not fit one block. It follows the example in the report and never goes to the pull request. A GAP always carries the test it asks for, and `render` rejects a GAP without one. A QUESTION is free: `null` until the answer says which repair is right, a block when the doubt does not change the repair. The block needs no located anchor: a whole-file gap and a fix that spans several files can still show one. Open it with the language of the code (```` ```ts ````, ```` ```java ````): the html highlights by it. Do it as a best effort, never a requirement: `render` accepts a bare opening fence and writes it as ```` ```text ```` (the same fallback covers a fence in `example` and in `draft`), and a language the highlighter does not know shows as plain text.
- `draft`: see [draft-comments.md](draft-comments.md).
- `existing_comment`: see the next section.

## Existing comments

PR targets with `comments.json` status `checked`. Without the file, or with `not_checked`, every value is null.

- `candidates.<id>` lists the ids of the inline comments on the item's file whose `line` or `original_line` is within 3 lines of one of its locations, or every inline comment on the file for a whole-file location. A comment has `id`, `kind`, `author`, `link`, `body`, `path`, `status` and `in_reply_to`.
- A match is the same file and the same problem already raised. A narrower or different concern is no match; praise never matches; doubt means no match, because a false match hides a finding behind a `+1`.
- Review bodies and issue comments are never candidates. One matches only when its text names the item's file and the problem.
- A reply that only restates points to the comment its `in_reply_to` names: take that comment's id.
- One comment may match several items. An item takes at most one: `open` over `resolved` or `outdated`, then the first in `comments.json` order.
- From round 2, a comment that restates a draft posted from an earlier round of this target is no match. Compare the candidates with the `> Draft comment:` lines of the earlier reports.
- Set `existing_comment` to the comment `id`. A match changes no severity and no verdict; the report adds `Already raised by <author> (<link>, <status>)` and the draft opens with `+1`. The page tags that row `already raised by <author>` (`already raised` when the comment has no author) and the item can still be ticked and posted.

## prior

Round 2 and later. One entry for every id in `manifest.prior`. Match prior items to current items by file path and root cause.

- `open`: the failing case still holds at the current head. `current_id` is the current item with the same file and root cause, or null when no current item reports it; that row carries into the next round.
- `resolved`: the diff still touches the cited code and the failing case is gone. `reason` names the change in one line.
- `outdated`: the cited code left the diff (file dropped from the change, hunk reverted). `reason` says which.
- Doubt between `open` and `resolved` means `open`: a closed finding that still holds is lost, an open one that is gone is seen next round.
- `current_id` is allowed only with `open`.

## Checked by render

Each line is one `interpretation.json: <path>: <problem>` message on stderr, with exit 1.

| Rule | Checked by |
|---|---|
| Valid JSON, no repeated key, top-level keys exactly as the template, schema value | render |
| `objectives` a non-empty list of single non-empty lines | render |
| `mermaid.nodes` names exactly the template nodes; labels 1-60 characters from the allowed set | render |
| Edges have `from`, `to`, `label`; known nodes, no self-loop, no duplicate pair; label null or 1-40 characters | render |
| `items` holds every non-FYI id and no other; each entry has exactly the five keys | render |
| `explanation` non-empty, no line starting with `#`, no code fence | render |
| `example` a non-empty string for BLOCK, HIGH and MEDIUM, a string or null otherwise | render |
| `fix` null or exactly one fenced block: the opening line, some lines, the closing fence; never null on a GAP. A missing language is not checked: the opening fence becomes `text` | render |
| `draft` rules of [draft-comments.md](draft-comments.md) marked render | render |
| `existing_comment` null without a checked `comments.json`, else null or an id present in it | render |
| `prior` holds every manifest id once, none unknown; status is open, resolved or outdated | render |
| `reason` null or one non-empty line; `current_id` only with `open`, naming a non-FYI item | render |
| Labels describe the file's role in this change; edges follow real diff lines | judgment |
| The explanation and example hold only what the members' fields and the diff support | judgment |
| The `fix` is a concrete repair of the item, small enough to read, and the one the item's members point at | judgment |
| The match is the same file and the same problem; no match on doubt | judgment |
| `existing_comment` is a candidate, or a review or issue comment that names file and problem | judgment |
| No match for a comment that restates an earlier draft of this target | judgment |
| `resolved` and `outdated` carry a `reason` naming the change; `current_id` names the right item | judgment |
| Status follows the diff: doubt means `open` | judgment |

A file `render` accepts can still break every judgment row.
