# pablo-code-review

One pass over one diff, with three agents reading it at the same time and one file written per round.
The skill holds the pass together: it prepares the diff, dispatches the agents, parses their reports,
groups the findings whose locations overlap, and writes the round. It does not review the diff
itself. [`code-reviewer`](../../../agents/coding/code-reviewer/AGENT.md) judges quality and style
against its checklist, [`code-qa`](../../../agents/coding/code-qa/AGENT.md) hunts behavior bugs against
the intent and the domain rules, and [`tests-reviewer`](../../../agents/coding/tests-reviewer/AGENT.md) judges the
tests that exercise the diff, at every level.

The [`SKILL.md`](./SKILL.md) is the contract an agent loads: the fixed step order, the exit codes,
the two JSON files a person writes, the rules a dispatch obeys. This file is the guide for a person
deciding whether to run the skill at all.

## The two modes

Both modes run steps 1 to 6. The mode names what closes the round.

| Mode | File | What is in it |
|---|---|---|
| `pr-review` | `<slug>-r<k>.md` and `<slug>-r<k>.html` | verdict first, flowchart of the changed files, Findings in its five sections, FYI table, one synthesis per item with the fragment it cites, a suggested fix and a draft comment where the item has one |
| `code-review` | `<slug>-r<k>-findings.md` | verdict, ids, severities, locations, sources, the detail each agent reported, prior items |

With no mode named in the request, the result is `pr-review`. The final message of `pr-review` is the path of the `.html` and the verdict; the final message of `code-review` is the one `findings` line with its path and verdict, because another agent consumes that file. The two files are siblings in the
out-dir and neither overwrites the other, so one round can be read both ways.

The published report shows one tier at a time: BLOCK, HIGH and GAP together, then MEDIUM alone, then
LOW and NIT together, whichever the round holds first. FYI is always listed apart and QUESTION waits
to be asked for. What is left out is named at the end, with its ids and the phrase that brings it
back, and `render --show` adds the severities it names to the tier already shown, rewriting the same
file. The round document beside it and the counts line carry the whole round, so hiding a tier never
loses it from the next round. Asking for a tier of a report already delivered writes
`<slug>-r<k>-added.md` with only what that request brought, so nothing is printed twice.

Inside `## Findings`, the published report lists its items in five sections instead of one table:
`Convergent` holds the items more than one source marked, and `Code-review`, `Code-QA`,
`Deterministic` and `Test-review` hold the items only one source marked. `det` is the fourth
findings source: `checks` writes its `det.F1`..`det.Fn` records from the evidence documents the round
is handed, and its items list under `Deterministic`. An item more than one agent marked also rises:
two agents raise its severity one tier and three agents raise it two, from the highest severity among its
members and capped at BLOCK, and the item reports `Converged: raised from <severity>`. A question, a gap or a
note under a verdict never converges. The verdict is BLOCK with a BLOCK item, NEEDS WORK with a HIGH item or
when any agent's own verdict is NEEDS WORK or BLOCK, and PASS otherwise. Inside a section the order is the severity and
then the id, a section with no item is left out, and a round with nothing to report keeps
`## Findings` followed by `No findings.`; `FYI` keeps its table apart, and `--add` writes only the
sections of the tiers it brings. The findings file keeps its single table, because an LLM reads it: a
flat list of ids, severities and locations is what parses there, and grouping it would cost that
reader more than it gives a person.

In `pr-review`, `render` also writes `<slug>-r<k>.html` beside the report and prints its path, and a
person opens it there, or `serve` opens it for a pull request target. The page carries every tier, BLOCK down to NIT and QUESTION, whatever the `.md` shows, and
collapses the report by section (Flow, Findings, FYI, Prior rounds), with expand all and
collapse all buttons that act on those sections only. A finding has no section of its own: a row of
the Findings tables, its id and the URL `#B1` all open it in a dialog, which closes with its `Close`
button, `Esc` or a click on the backdrop. The dialog holds the id, the severity, the location, the
sources, the fragment of the diff, the explanation, its example and its suggested fix; the page
carries no Explanation section, and the report keeps its `## Explanation`. FYI ids stay plain, they
have no explanation. `Sources:` and `Locations:` are on separate lines. Only http and https links are kept. It embeds the report text and renders it in the browser with `marked`,
`mermaid` and `highlight.js` loaded from jsdelivr at pinned versions with integrity hashes, so it needs
network access; without it, the page falls back to the raw Markdown. Code blocks are highlighted by the
language of their fence (Scala, Groovy and `.properties` come as separate language files;
the light or dark theme follows the browser): when the highlighter is not loaded, or does not know the
language, the block stays plain text. Raw HTML in the report is shown as text.

The page is sized to be read at a desk and on a phone. The root type is 112.5% (18px), no text goes
under `.85rem`, and the text and severity colours keep an AA contrast (4.5:1) in the light and the dark
theme. The layout is fluid: the content takes the width of the window up to `90rem` and falls to one
column under `40rem`, a table that outgrows its box scrolls inside it, and the dialogs size to the
viewport. A rendered diagram carries a `Zoom` button and opens full screen on a click anywhere on it,
in a dialog of its own: the wheel zooms at the pointer, a drag pans, the buttons `+`, `-` and `reset`
and the keys `+`, `-`, `0` and the arrows do the same from the keyboard, and `Esc`, a click on the
backdrop or `Close` leaves it, with the focus back on the `Zoom` button. The dialog works on a copy of
the diagram, needs no extra script, and a diagram that did not render stays plain.

The page loads `normalize.css@8.0.1`, `typebase.css@0.5.1` and `purecss@3.1.0/build/pure-min.css`
from jsdelivr, pinned and with integrity hashes, before a style layer of its own, and that layer sets
the type and the tables over them. These three sheets need the network the scripts already need;
without it the fallback to the raw Markdown holds.

The page draws the severity of a finding as a chip of its own colour, in the row of its table and in
the verdict, whose counts come as chips of the same palette. Inside `Findings` each of the four
sections carries its number beside the heading and folds on its own. An explanation is a block with
a surface of its own and a left border in the colour of its severity: the id, the severity and the
location sit on one line of metadata and the title under it, and what the item reports stays inside
the block. A code block whose non-blank lines all open with `+`, `-` or a space, at least one of
them a change, is read as a diff fragment: it is painted line by line by its marker, added and
removed lines tinted and context muted, and the syntax highlighter never sees it. Printing hides
the toolbar of expand, collapse and jump controls and the floating posting button, opens every
section, and keeps a finding, a code block and a table from splitting across pages; the
explanations are not printed at all, because they live in the dialog.

The page is also where a comment gets picked and posted. Every row of the Findings tables carries a
`Post it` box. The finding dialog holds no box: a large button under the heading reads `Add to review`
while the item is not ticked and `Remove from review` once it is, toggles the same state as the box of
the row and closes the dialog. The box and the button are unticked and operable for every item of a
pull request target other than FYI, and disabled on a range target, where the box label reads
`Post it <id> (range target)` and the button `Add to review (range target)`, and for an item whose
location is not on a changed line of the diff, where they read `Post it <id> (not on a changed line)`
and `Add to review (not on a changed line)`. Every checkbox of the page is drawn by the page itself,
big, with a thick border, a drawn tick and a visible focus ring, and a disabled one is dashed and
dimmed but legible. The finding dialog opens the draft of a postable item in a field the
reader can edit; an item with no draft opens an empty field, and typing there is what gives it a
comment. An item whose comment is already on the pull request keeps its box and carries the tag
`already raised by <login>` in its row (`already raised` when that comment has no author); its `+1`
goes out as a new comment. Where the comment lands is the item's business, never a condition: on the
first location the item cites, and as a general comment on the pull request when it cites none or its
first location carries a path and no line. A floating `Review...` button, enabled on a page `serve` opened with no box ticked, opens a
confirm dialog with the target, the number of comments and, for each ticked comment, its id,
severity, location and its body as read-only text. The dialog offers the action `Comment` (selected
on every opening), `Approve` or `Request changes`, and an optional review body; `Approve` and
`Request changes` are stronger actions and show a warning. A comment with no line goes into the
review body, after your text. The send button names the action, `Post review: <action>`, and stays
disabled while the action cannot go out: `Comment` needs a ticked comment or a review body, and
`Request changes` needs a review body or a ticked general comment; `Approve` goes out with none.
`Cancel` sends nothing; `Post review: <action>` sends the selection to the server `serve` started,
and the page then reads `Review posted: <action>, <n> comment(s).` with a link to the review and a
row per comment. When GitHub refuses the review (HTTP 502) the page reads `The review was not
posted:` with the first line of gh's error, nothing is posted and the button works again. A rejected
selection (HTTP 422) posts nothing, lists its problems and leaves the button working. Any other
refusal reads `The server refused the request (<status>).`, which covers 403, 413 and 415, and a
server that is gone reads `The server is not running: the session ended after posting or after its
timeout.` A page opened from disk cannot post: its button stays disabled and the status says
`Posting needs this page opened by code_review.py serve.` A commit range has no button.
The finding dialog of an item with a fix and an inline line holds an `Include suggestion`
checkbox, unchecked by default, that appends the fix as a GitHub suggestion block to the draft and
ticks the item for posting (unticking it leaves the item ticked); the
fix is illustrative, and committing it replaces the commented lines. The checkbox is disabled, with
the reason in its label, for a general comment and for an item with no fix, and a suggestion block in
a general comment or in the review body is refused, whatever the case of `suggestion`, a trailing
carriage return or an info string after it.
The selection the page builds carries `schema` (`pablo-code-review/postit/v3`), the target, the
round, the head sha, the report name, the `event`, the review `body` and one entry per ticked item
with its id, severity, path, start, end, `edited` and draft, and `path`, `start` and `end` are null
when the comment is general. `edited` is a boolean on every comment: `false` with the draft the
report writes (`null` when the item has none), `true` with the text left in the page. An
`edited: false` body must be the draft `interpretation.json` holds; an `edited: true` one is free of
it and only has to be non-empty, and a body that is empty is refused naming its id. An edit changes
neither what can be ticked nor where a comment lands.

`serve <work>` runs for pull request targets only. It answers at once and leaves a server on the loopback
interface, with a random port and a token in the page URL; it opens that URL in the browser itself
and prints neither. The server answers the page, takes selections, posts each as one review through `gh api ... pulls/<n>/reviews` and
ends after the first review GitHub accepts, or after 60 minutes (`--timeout SECONDS`); a selection
the server rejects (422) or a review GitHub refuses (502) leaves the session open, and a failure does
not extend the timeout. You cannot approve or request changes on your own pull request, and one
inline comment on a line outside the diff makes GitHub refuse the whole review, so the server
refuses such a comment first, naming its id, with no `gh` call, and so does `postit`; nothing is posted then. A network failure after GitHub created the review can duplicate it on a retry: after a 502
from a dropped connection, check the pull request before posting again. A request that lacks the token, or carries another `Host` or
`Origin`, is refused. Those checks prove that a request came from the page the server served, not
that a person clicked `Post review: <action>`; the integrity hashes of the page's scripts are what protect that page.

Every code fence of the published report declares a language. A fragment uses the suffix of its file
and `text` when the path has none; a `fix` should open with the language of its code, and a bare
opening fence is written as `text` by `render`, never rejected. `code-review` writes no
html.

A report opens with the verdict as its first heading, `# Verdict: BLOCK (1 block, ...)`, then a subtitle
`## [Open the interactive version (HTML)](./<slug>-r<k>.html)`: a relative link to the page `render` writes
beside the report. A relative link opens the local file in editors that follow links, such as VS Code, and
does not work on GitHub or anywhere the `.html` is not next to the `.md`. The page, being that version, omits
the subtitle, and the added part and the findings file, which have no page, do not carry it. The list under
the verdict names the round, what was reviewed (`PR review: <url>`), the agents and the objectives. Locations are
short and linked: a table row or a `Locations:` line shows the file name (with its parent directory only
where two paths of the report share a name, as the flowchart does) and the line spec, and links to the
file at the reviewed head, `<web_base>/blob/<head sha>/<path>#L30-L32`. `web_base` is the repository web URL: for a
pull request it comes from the target URL, so reports of rounds prepared before the key existed link too;
for a range target `prepare` reads `git remote get-url origin` (https, ssh `git@host:org/repo` and
`ssh://` forms, `.git` and credentials dropped) and stores it in the manifest as `web_base`. When no web
URL can be derived, or an item has no path, the location is plain text and nothing fails. The headings of
the explanations carry the short name as plain text.

The findings file carries no flowchart, no explanation and no draft comment. It does carry the
verdict and its counts, which the scripts settle from the severities. That is what makes it a clean
entry for `code-planner`: the ids, severities and verdict are settled by the scripts, every record
keeps the fields its agent reported, and the prior items come along, so a planner reads a list
instead of mining one out of prose. The published report is for the person who has to decide on the PR, and it
explains each item once, with the example that shows the failure and the comment to post.

## When to ask for it

- "review this PR", with the URL in the same breath. The URL is the target.
- "review `4f2c1a..HEAD`", "review `main...feature`". A commit range is the other target.
- A re-review of the same target after the branch moved. In `pr-review`, round 2 opens with a Prior
  rounds table.
- Name the mode when the file has to be mechanical: "code-review this range, findings only",
  "give me the findings report for `a..b`". Without a name, you get the published report as its html.

The target is never inferred. With no URL and no range in the request, the skill asks for one,
because a review of a branch nobody named is a review of a guess.

A round begun before this skill dispatched three agents does not resume: its work directory holds
three reports and no `tests-reviewer.md`, so `collect` stops with an exit 2 naming the file it
cannot read, and a round of that shape that already reached `finalize` has no `tests-reviewer`
verdict in its `items.json`, which `render` refuses the same way. Start such a round again with
`prepare` instead of resuming it.

## When not to

One lens alone belongs to the agent, not to this skill: `code-reviewer` for quality and style,
`code-qa` for behavior bugs, `tests-reviewer` for the tests that exercise a diff. Each of the three refuses a
whole-PR review, and the skill never asks for one: the script writes every dispatch, and it carries
the diff, the `repo:` tree the agent reads, the reviewed-head line when that tree stands elsewhere
and the `validate:` command of the round. So a question with one lens in it costs one agent, and
this pass with its three dispatches would be waste.

It drafts the comment; posting it needs your click on `Post review: <action>` in the confirm dialog of the page
`serve` opens, which names the target, how many comments, which ids and the action. Nothing posts without that
click, and the skill never posts, approves, requests changes, resolves or edits a comment from the conversation. Nor does it fix
what it finds; `code-implementer` applies a change, one approved step per dispatch.

## The pass

```mermaid
flowchart TD
    prep["prepare<br/>one round per head"]
    prep -->|"new round r&lt;k&gt;"| dispatch["round 1: three dispatches in one turn<br/>code-reviewer, code-qa,<br/>tests-reviewer<br/>a later round: code-reviewer alone"]
    prep -->|"continue: this head already reached finalize"| mode
    prep -->|"empty diff, or unchanged head with no round"| stop(["exit 3, nothing written"])
    dispatch --> collect["collect<br/>parse the reports it is handed"]
    collect -->|"report malformed: dispatch that agent again"| dispatch
    collect --> checks["checks<br/>evidence documents to det records"]
    checks -->|"records of two sources on the same lines"| merge["merge.json<br/>a person sets the groups"]
    checks --> finalize
    checks -.->|"on request: findings to rate"| severity["severity<br/>codemode and a classifier"]
    severity -.-> finalize
    merge --> finalize["finalize<br/>ids, severities, order"]
    finalize --> mode{"mode"}
    mode -->|"code-review"| findings["findings"]
    mode -->|"pr-review, or no mode named"| comments["comments<br/>PR targets only"]
    comments --> interp["interpretation.json<br/>a person explains each item"]
    interp --> render["render"]
    findings --> findingsFile(["&lt;slug&gt;-r&lt;k&gt;-findings.md"])
    render --> reportFile(["&lt;slug&gt;-r&lt;k&gt;.md"])
    reportFile -.->|"optional, PR targets only: step 10"| serve["serve<br/>the page on a loopback server"]
    serve -.->|"your click on Post review"| posted(["one review with the ticked comments,<br/>through gh; posted-&lt;n&gt;.json"])
    reportFile -.->|"a selection file"| postit["postit<br/>dry run: the plan, nothing posted"]
    classDef human fill:#fff3cd,stroke:#856404,stroke-width:2px
    class merge,interp human
```

`prepare` answers in three ways, and the answer decides the next move. A new round prints
`code-review: prepared r<k>; work: <work>` and the agents still have to run: the three reviewers in
round 1, and `code-reviewer` alone in a later round, the delta after a repair. `prepare` writes the
dispatch files of the agents `manifest.json` names in `agents`, so a round of either shape is
handed over byte for byte from `<work>/dispatch/<agent>.txt`. A head that already reached
`finalize` prints `code-review: continue r<k>; work: <work>` and writes nothing, so the pass resumes
at the file the mode writes instead of paying for the dispatches again. Exit 3, with no round to
continue, means there is nothing to review.

A reviewer writes its report with the `write` tool into its own session's artifact directory, runs
the `validate:` command of its dispatch over it, corrects the lines an exit 1 names and answers with
one line instead of the report: the report path alone. The coordinator copies that line verbatim
into the `--report` flag of `collect`, one per agent, and copies nothing into `<work>`: `collect`
reads the returned path and `<work>/<agent>.md` for an agent whose flag is absent, so the text the
parser accepted is the text the next step reads, and no report travels in a message. A declined
review returns the report path alone too, and `collect` stops the round at exit 4.

`checks` runs between `collect` and `finalize`, in both modes and on a delta round:
`python3 <skill-dir>/scripts/code_review.py checks <work> [--evidence FILE ...]` seals
`<work>/checks.json` with schema `pablo-code-review/checks/v1`, appends the `det` records of the class
A and B findings of each `agentic-checks/evidence/v1` document it is handed to `records.json` and
recomputes `groups.json`, so a `det` record on a line a reviewer record cites joins its group.

The two boxes in yellow are the only files a person writes, and neither is delegated. Everything
else in the work directory is script-written, and editing it breaks the next step. The dotted
arrows are the optional posting branch: it starts at the report, and the pass is complete without it.
Its only file is the `posted-<n>.json` of a session, and `postit` is a dry run beside it that
prints a plan and writes nothing.

## What it needs

- The three agents installed: `code-reviewer`, `code-qa` and `tests-reviewer`, which live under
  `agents/coding/` in this repository. Without one of them the round stops at exit
  4, after `collect`.
- `python3`, for the script that runs every step.
- On request only, for `severity`: the `codemode` tool and a classifier registered in pi, a local one included. Without either, the agents' severities stand. See [Severity by a decision model](#severity-by-a-decision-model).
- `gh`, authenticated, when the target is a PR URL, and nothing else: the diff, the PR text, the
  existing comments and the temporary clone all come through it. No local clone is needed, because
  `prepare` clones the repository at the PR head by itself. Posting is the one moment a command
  writes on the pull request, and no step of the pass does it: the server `serve` starts runs `gh api`
  once, on `pulls/<n>/reviews`, after your click on `Post review: <action>`: one review whose inline
  comments sit on the first location each item names, and whose body carries the items that name
  none or whose first location carries no line.
- Network access for the html page, as before: it loads its stylesheets and scripts from jsdelivr,
  and without them it falls back to the raw Markdown. Nothing else in the pass needs the network.
- A clone of the repository under review when the target is a commit range, passed with `--repo DIR`
  or reached by running from it: `prepare` reads git in that repository and the agents read its tree
  for context. A range with neither exits 2 and asks for `--repo`. A commit range needs no `gh`, and
  admits no posting.

## What it leaves on disk

- The out-dir: whatever `--out-dir DIR` names. Inside pi, the session's artifact directory.
  Otherwise `./.code-review/`, which ignores itself. A re-review from another pi session finds the
  earlier rounds only with the same `--out-dir`.
- One round file per head of the target: `<slug>-r1.md`, `<slug>-r2.md` and so on, with the findings
  file beside each when that round was read in `code-review` too.
- The work directory `<slug>-r<k>.work/`, holding the diff, the dispatch of each agent, the manifest, the parsed records, the checks document `checks.json`, the groups, the items and, when a decision model rated the findings, `severity.request.json`, `severity.json` and the `ratings` block of `items.json`, and, for `pr-review`,
  the existing comments and the interpretation template, which `comments` fills with the candidate comments of each item. It is the evidence of how a round was
  built, and it is what a `continue` resumes from.
- Outside the out-dir, under the temporary directory of the system: the cache of temporary clones,
  one clone per reviewed repository that the next round of the same PR reuses. Nothing removes it
  automatically, so a stale clone is deleted by hand when the space matters. An agent writes its
  report in the reports directory of its own session's artifact directory, which belongs to that
  session and not to the round: nothing is copied into `<work>`.
- `<slug>-r<k>.work/posted-<n>.json` for each `serve` session: the target, the round, the head, the
  schema (`pablo-code-review/posted/v2`), the status (`serving`, `posted`, `expired` or `failed`), the
  `review` that was posted (its action, id, link and the id and location of each comment) and the
  `attempts` GitHub refused (action, comments and the first line of the error), plus an `error` text
  only when the server crashed, which ends the session as `failed`. It holds no body and no draft, it is reserved before the server starts, and a
  later session takes the next number and never overwrites it. The server writes its own `pid` first,
  so the file carries it while the session runs and after it ends.
- The selection a person builds in the page is sent to the server and held by no file: the drafts
  edited in the page live no longer than that tab, so a reload drops them and the report keeps the
  draft it wrote.

One file per round is what a later reader opens: `<slug>-r<k>.md` in `pr-review`, `<slug>-r<k>-findings.md`
in `code-review`. `items.json` feeds the judgment steps and `merge.json` is one of them; the manifest,
the diff, the dispatches, `records.json`, `checks.json` and `groups.json` are the evidence behind
the report. Nothing else is read once the round closes.

## What a person decides

Two files, and no script makes them for you: `merge.json` when groups of records overlap, and
`interpretation.json` in `pr-review`. One decides which records share a root cause, the other
explains each item to a reader who skipped the diff and writes the comment to post. Both are
judgment, and both are checked for shape only. `finalize` and `render` reject a missing, repeated or
invented id, and every rule they can measure; passing them says the file is well formed, not that its
reasoning is right. No script reads the diff to see whether two records share a cause, or whether a
draft comment matches the comment already on the line.

The severity a decision model rates is no file you write, and it is checked for shape only: `finalize` rejects a `severity.json` that breaks its contract and cannot tell whether the model's answer is right. The floors are policy, and they are yours to set from your own labels.

Matching the comments already on the pull request is part of the second one. `comments` writes each
item's candidates into `interpretation.template.json` as `candidates`: the inline comments on the
item's file or on a related file (the same extension, one name ending with the other at a word
boundary, such as `RequestContext.scala` and `ReaderRequestContext.scala`), at any line, plus every
review comment and issue comment of the pull request. Every item that has candidates must carry an
`existing_comment` or, when none says the same thing, a `no_match_reason`: one line, which `render`
holds the item to and no report or page prints. `candidates` is a help for the reader and is never read
by `render`, which counts the candidates from `comments.json`. The schema is
`pablo-code-review/interpretation/v2`; a file written on v1 is refused with an error that names v2.

A third decision belongs to you and is smaller: which items go out as comments, and in which words.
Ticking boxes in the page and typing in its fields builds a selection; your click on `Post review: <action>` in the
confirm dialog is what authorizes it, with the action you chose, and the page and `posted-<n>.json` are the record of what went
out. `postit <work> --selection FILE` is the dry run of the same rules: it prints one line per
comment with its id, its severity, its location, `edited: true` or `edited: false` and its body, and
`location: general` for a comment with no line to land on, then a last line with the action, the inline and general counts and the review body it would send, and it posts nothing.

## Severity by a decision model

Opt-in: it runs only when you ask for it. The agents each propose a severity; a decision model can rate the same findings again, and `finalize` applies its answer where it is clear and keeps the agent's severity where it is not. The step writes `severity.request.json` (script-written), `severity.json` (the classifier's answers, written by the coordinator through `codemode`) and, in a rated round, a `ratings` block in `items.json` with one decision per finding. The rules, the script and the failure modes are in [references/severity.md](references/severity.md).

Precondition: a classifier registered in pi, a local one included, and the `codemode` tool. As an example of how one is registered, see [the pi mini extensions](../../../harness/pi-mini-extensions/README.md). The skill holds no provider, model id or credential: the script takes the first classifier the session offers and records it in `severity.json`.

When a rating was asked for and no classifier answers, `finalize` prints one line on stderr, `code-review: severity kept as the agents proposed: no classifier` (or `...: no severity.json` when the script did not run), the report is the one an unrated round writes, and nothing else changes. A round nobody asked to rate writes no request, and `finalize` prints nothing about severity.

A severity changes only when the model's top probability reaches 0.5, and a raise to BLOCK needs 0.7. A tie, a probability under its floor or a failed call keeps the agent's severity. Those two floors are initial. To measure them on rounds already reviewed:

1. `calibrate_severity.py sheet --out DIR <work>...` writes a sheet of findings to label and the requests to rate, the second with the options in reverse order.
2. The coordinator runs the codemode script of references/severity.md once for `DIR/request.json` and once for `DIR/request.reversed.json`, which write `DIR/answers.json` and `DIR/answers.reversed.json`.
3. You write the severity you judge right after each `Label:` line of `DIR/sheet.md`; an empty label skips the row.
4. `calibrate_severity.py report DIR` prints how often the agents and the model agree with your labels, a sweep of each floor, the order sensitivity and the floors it suggests.
5. You choose the floors. `CHANGE_FLOOR` and `BLOCK_FLOOR` in `scripts/review_severity.py` are the only place accepted floors are frozen.

The sheet holds reviewed code, so it stays outside any repository: `sheet` refuses an `--out` inside the one that holds the skill.

## Two things that will cost you

The `code-review` mode does not accumulate rounds. Only the published report counts as a round of its
target, so a target reviewed twice in `code-review` never reaches `r2`: the round is `r1` again,
`<slug>-r1-findings.md` is overwritten, and what it held is a snapshot of a head the branch no longer
has. The findings file you handed to a planner yesterday is gone. Move it out of the out-dir when a
later reader needs it.

An out-dir or a `merge.json` written for the version called `pablo-pr-review` is not read. The default
out-dir is `.code-review` instead of `.pr-review`, and every schema is now
`pablo-code-review/*/v1`, so a `merge.json` carried over from an old round fails `finalize` on its
`schema` value. Pass `--out-dir .pr-review` to reach the earlier rounds, and copy `merge.json` and
`interpretation.json` again from the templates `prepare` writes in the new work directory.
