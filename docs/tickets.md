# Tickets

How work in this repository becomes a GitHub issue: what earns a ticket, the shape every ticket has, how it is
validated before it is written, and how the batch is filed without duplicating what GitHub already holds. Read
[`AGENTS.md`](../AGENTS.md), [`docs/conventions.md`](conventions.md) and [`docs/roadmap.md`](roadmap.md) first: a
ticket describes work under those rules and never relaxes them.

## What a ticket is

A ticket is one GitHub issue recording one unit of work: the state the repository is in, the outcome asked for,
the conditions that close it, and the evidence behind every claim. It is written for the session that will plan
and implement it, so that session does not repeat the research.

A ticket is created only from validated material:

- an investigation, with its findings checked against the tree;
- an audit, with its axes or items classified and evidenced;
- a roadmap item validated against HEAD and cross-checked against GitHub (see
  [Validation before ticketing](#validation-before-ticketing)).

No evidence, no ticket. An idea, a wording preference, an open question with no decision, or a harness quirk with
no action in this repository stays out of the issue tracker.

## Issue format

### Title

`<artifact>: <action>` in English: the skill, agent, script or document that owns the change, then a lowercase
imperative naming the outcome. Examples: `pablo-atelier: ...`, `pablo-code-review: ...`, `code-qa: ...`,
`tdd_certificate.py: ...`. One issue, one outcome; a title needing "and" to join two independent results is two
issues.

### Metadata lines

Four lines after the title, in this order, one per line:

- `**Labels:**` — backticked names, comma-separated, reusing an existing label whenever one fits (`checks`,
  `atelier`, `prio:1`).
- `**Milestone:**` — the milestone title in backticks.
- `**Depends on:**` — symbolic ids while drafting (`A1`, `B1`), issue numbers `#64` once filed, or `none`.
- `**Blocks:**` — same form as `Depends on`.

### Sections

Exactly five sections, in this order:

1. `## Context` — the state of the repository today, in short paragraphs; each claim carries `path:line` or an
   external URL with a quote. It states what already exists so the implementer does not redo it.
2. `## Goal` — one sentence naming the outcome, no implementation recipe.
3. `## Acceptance criteria` — a `- [ ]` checklist, one observable condition per item; rules below.
4. `## Out of scope` — what a reader might expect and this ticket does not do, naming sibling issue ids where
   the work was split.
5. `## Reference` — bullets with `path:line`, external URL plus quote, and the tests that pin the sentences,
   tables or counts the change moves.

### Common last acceptance criterion

Every issue ends with this item, word for word:

```markdown
- [ ] `CHANGELOG.md` entry in the same commit and `scripts/pre_push.sh` green.
```

### Evidence

- A repository fact carries `path:line` (or a line range) verified against HEAD in this run.
- An absence names the scope searched: a `git grep` over HEAD, a directory listing, a command and its output.
- An external fact carries the URL and a verbatim quote; no URL is written from memory.
- Unverified and inferred facts are marked (`[Unverified]`, `[Inferred]`); the reader must tell them apart from
  the verified ones.
- The repository is English-only. No provider or model ids, no absolute machine paths, no emojis, no
  credentials: [`scripts/check_portability.sh`](../scripts/check_portability.sh) fails the file. Write
  `<skill-dir>`, "the session artifact directory" or a repository-relative path instead.

## Acceptance criteria rules

- State an observable result, not an implementation recipe. Name a path only when the location is the contract
  itself (a published reference, a sealed staging path, a script the checks glob).
- Make the item verifiable: the file, command or test a reader runs to tell true from false is named in it.
- Quantify wherever the repository gives a number: threshold, count, key set, exit code. State a boundary both
  ways where it matters (equal to the threshold is clean, one over is blocked).
- One independent condition per item; an item joining two checks with "and" is two items.
- Plain language: say what an observer sees, not what the code should look like internally.
- When the change moves a sentence, table row or count that a test pins, name the test and the line updated in
  the same commit (for example `tests/atelier/test_artifact.py:839`, `tests/atelier/test_contract.py:464`) and
  the pinned count that changes with it.
- Name the repository constraints the change must satisfy: skill scripts standard-library only, no comment
  refused by [`scripts/check_comment_policy.py`](../scripts/check_comment_policy.py), portability, link and
  index checks ([`scripts/check_links.py`](../scripts/check_links.py), `scripts/gen_index.py --check`), the
  shared report contract, and `python3 -m pytest -n auto --dist worksteal`.
- The common last item closes the checklist. No placeholder ids, no `<n>`, no "see the other issue".

## Validation before ticketing

### Classify the source items

- Enumerate every item of the source (roadmap phase, audit axis, finding) and give it an id stable through the
  validation report and the tickets.
- Verify each item against HEAD and classify it:
  - DONE — the tree or a merged commit already does it: no ticket.
  - PARTIAL — part of it exists: the ticket covers only the remainder and its Context states what is already
    done, with `path:line`.
  - OPEN — nothing exists: the normal case.
  - OBSOLETE — the claim is stale against the tree, or it is a harness note with no action in this repository:
    no ticket.
- Every verdict cites evidence: `path:line`, a command and its output, or the search that found nothing and the
  scope it covered.
- An item still listed in a roadmap document but resolved in code by a merged pull request is DONE. Documents
  go stale; HEAD and the commit history are the truth.

### Cross-check against GitHub

- Check open issues (`gh issue list --state open`) and merged pull requests (`gh pr list --state merged`). In
  this repository a merged pull request can close an item with no issue at all; do not assume a low number is
  an issue, confirm with `gh issue view`.
- Classify each item as COVERED (the declared scope of an existing issue or pull request includes it: no
  ticket), PARTIAL-RELATED (same theme, different scope: ticket the difference only and name the existing issue
  in Context) or NONE.
- Judge coverage on the scope of the issue (its Goal, confirmed by its acceptance criteria), not on whether the
  tree already implements it.
- Do not duplicate. A body read through the API may be truncated; record what was not read.
- Quote the existing issue or pull request number and a line of its text in the ticket Context when the ticket
  touches the same ground.

### Roadmap documents

- A roadmap document is deleted once its content already lives in issues; the deletion is an operation apart,
  confirmed explicitly by the user. Filing tickets never includes deleting the source.
- Tickets do not cite a roadmap file that is going to disappear. Cite the code, the test or the commit that
  proves the fact instead.

## Elaboration process

1. Validate by area — one analyst per area or audit axis returns the item list with ids, verdicts, evidence and
   the remaining work. It writes no ticket prose.
2. Plan by area of tickets — one planner per area (for example style, review, TDD certificate, atelier). Each
   planner receives the map of the other areas: which names they own, which they consume, what the edges
   between areas are.
3. Ask the coordinator — before fixing any shared name, the planner asks the coordinator through
   `subagent_callback`, naming the options and a recommended one. The answer is applied verbatim and recorded
   under "Coordinator decisions" in the planner report, with the question id.
4. Shared names are fixed before the area planners start, by the coordinator: scripts, subcommands, schema
   ids, JSON keys, config keys, refusal codes, sealed paths, environment variables. One name, one home, one
   owner, consumers listed. Every area quotes the same value verbatim.
5. The planner report holds `## PLAN` (status, coordinator decisions, `[ASSUMED]` assumptions, requirements,
   out of scope, steps with a verify clause) and `## TECHNICAL` (evidence table, chosen approach with the
   discarded alternatives, shared names table, cross-area dependency map with direction, the final issue
   texts ready to paste).
6. Consolidate — the coordinator merges the area reports into one file: label and milestone tables (create or
   reuse), dependency graph, the cross-area contract table, the issues in order, and a "Corrections applied
   during consolidation" list. Run the structural check on every issue: title, four metadata lines, five
   sections in order, common last item, no placeholder. Reconcile conflicts between areas: a default value, a
   block granularity, a wording.
7. Confirm — before creating anything in GitHub, list what will be created (labels, milestones, number of
   issues, the two filing passes) and get the user's explicit confirmation. Remote creation is not idempotent:
   an unconfirmed create that runs twice duplicates the backlog.

## Persisting in GitHub

Reuse before creating:

- Labels: `gh label list --json name`; create one with `gh label create <name> --color <hex> --description
  "<text>"` only when a new backlog family needs it. Priority labels are reused.
- Milestones: `gh api repos/{owner}/{repo}/milestones --jq '.[].title'`; create one with `gh api
  repos/{owner}/{repo}/milestones -f title="<title>"`. Titles come from the consolidated pack.

Two passes:

1. Create the issues with their symbolic ids intact: `gh issue create --title "<title>" --body-file <file>
   --milestone "<milestone>" --label <a> --label <b>`. One body file per issue, written in the session
   artifact directory, so the body is reproducible and `--body-file` avoids quoting it on the command line.
   Record the mapping symbolic id -> issue number -> title as each issue is created.
2. Replace the symbolic ids with `#n`: the `Depends on` and `Blocks` lines, and every reference to another
   issue of the batch in Context, Out of scope and Acceptance criteria. Rewrite each body file and run `gh
   issue edit <n> --body-file <file>`. A body that still names a symbolic id of the batch is unfinished.

Save in the session artifact directory, outside the repository:

- the final issue texts as filed (`issues-final.md`);
- the mapping symbolic id -> `#n` -> title (`issues-created.md`), so the next session reads the result instead
  of repeating the research.

Verify with `gh issue list --state open --limit 200` (expected count and titles), `gh issue view <n> --json
labels,milestone,body` for the metadata, and a search over the batch bodies confirming no symbolic id and no
placeholder remains.

## Checklist before declaring done

- [ ] Every ticket comes from a validated source: stable id, verdict against HEAD, evidence.
- [ ] DONE items, OBSOLETE items and harness-only notes produced no ticket; PARTIAL tickets cover the remainder
      only and say what is already done.
- [ ] Open issues and merged pull requests were cross-checked; no duplicate; related issues named.
- [ ] No ticket cites a roadmap file that is scheduled for deletion.
- [ ] Every title follows `<artifact>: <action>`.
- [ ] Every issue carries the four metadata lines and the five sections in order.
- [ ] Every issue ends with the common last acceptance criterion.
- [ ] Acceptance criteria are observable, verifiable, quantified where a number exists, one condition per item,
      and name the pinned tests and repository checks they touch.
- [ ] Shared names carry one value across the batch; conflicts fixed during consolidation are listed.
- [ ] No placeholder remains in any body.
- [ ] Labels and milestones were reused before being created.
- [ ] Symbolic ids replaced by `#n` in every body of the batch.
- [ ] Mapping id -> number -> title saved in the session artifact directory.
- [ ] `gh issue list` shows the expected count and titles.
- [ ] The user confirmed explicitly before the GitHub write.
