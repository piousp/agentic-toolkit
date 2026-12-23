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

The body carries ten mandatory sections in a fixed order:

1. the run: plan and goal hashes, goal coverage, area scope, the count of sealed steps and
   every derived step with its `seam` and its `depends on:` row, without ticket prose;
2. the baseline;
3. every guard with the code of its receipt and without the authorization of the `open-pr` operation;
4. the objective check with its `argv`, `cwd`, `timeoutMs`, the outcome and the recorded tail of both
   streams of the advancing guard receipt;
5. the sealed review with its verdict, its gate, the `items.json` hash and every severity count;
6. `## blocking findings` when the gate blocks, and no section at all when it is clean, holding
   `pending findings` and `repaired findings`, the count of the rows `review.findings` sealed under
   the status the run holds and `0` under the other, `none` when the review sealed none, and one row
   per finding with its round, id, severity, location, status and title in the sealed order: a row
   reads `repaired` once the direct fix of the run committed, and `pending` while it did not;
7. the single repair cycle and the direct fix or `none (0)` of their advancing receipts, with the
   manifest hash and the paths of the attempt each one sealed;
8. the decision-seat decisions: one item per `operation-decide` and `plan-decide` receipt with
   its source, model, pass, threshold, the vote each question cast in that pass (label and
   probability) and the request and response hashes; analyst rows, the resolutions `atelier-master`
   sealed with `decision-resolve` and any receipt without votes are not projected as seat decisions;
9. the final verification, with its guard entry and whether it ran the approved check or reused
   the green receipt of the committed tree;
10. the verdict.

It closes with the binding that names `evidenceSha256`, the hash of the complete projection before any cut.

## White list, cuts and budgets

The bundle is a white list. The approved plan text, ticket prose, the repository directory, the
review directories, raw diffs, raw responses, keys, headers, `usage`, `cost`, `energy`, `confidence`
and `joint` never enter. The decisions of the `open-pr` operation are left out, so the body that
authorized the pull request does not invalidate itself. A decision shows its model only when its
source is `endpoint`; a saved response prints `not recorded (response-file)`. A vote is always one
of `allow`, `deny` or `tie`, and the aggregate of a question is `allow`, `deny`, `pending` or
`escalate`; no other label or state enters the projection.

Every stream is cut at 3072 bytes of valid UTF-8 with the mark `…[elided]…` around its head and its
tail. A list keeps whole initial and final rows around `…[N item(s) elided]…`. Every elided section
keeps `items=N` and its `sectionSha256`. Each section holds its own budget: plan and step 1 KiB, baseline 1 KiB, guards 8 KiB, check 8 KiB, reviews
6 KiB, pending 2 KiB, repairs 4 KiB, decisions 12 KiB, final verification 4 KiB, verdict 1 KiB. A body
over 48 KiB is `EVIDENCE_TOO_LARGE`, never a silent cut.

## Sanitization and refusals

Sanitization runs before cutting. The absolute paths and the credential forms of the selected fields
become `[redacted:absolute-path]` and `[redacted:credential]`. Markdown is escaped and every fence is
longer than any backtick run it holds. A residue that survives stops with `TOOL_REFUSED` and writes no
body.

`STORE_INCONSISTENT` refuses a ledger whose review is not the registered head, whose sealed objective is not the range its
`rangeBase` (the approved base when the row carries none) and `head` spell, and whose linked
`items.json` is missing, unreadable or does not hash to the hash the review sealed. `pr-body`
replaces an existing body file with the
projection, and the open-pr guard refuses a body file whose bytes are not the projection with
`WORKSPACE_MISMATCH`.
