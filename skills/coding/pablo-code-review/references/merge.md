# Merge decisions

Read at step 5, when `groups.json` lists at least one group. The coordinator writes `merge.json`; `finalize` validates it.

## Input

`groups.json` is `{"schema": "pablo-code-review/groups/v1", "groups": [{"group": "g1", "members": [<record>, ...]}]}`.

- A group links records of different sources on the same file whose lines intersect: a `det` record groups with a reviewer record on the same file whose lines intersect, as a source of its own. GAP and FYI records never appear in one.
- A group can chain: two records of one agent may sit in a group because a third record of another agent overlaps both.
- Each record has `key` (`qa.F1`, `cr.F2`, `tr.F1`, `det.F1`), `source`, `severity`, `title`, `locations` and `fields`. The severity is the one after any demotion and before any rating.

## Shape

```json
{"schema": "pablo-code-review/merge/v1",
 "decisions": [{"group": "g1", "items": [["qa.F1", "cr.F2"], ["tr.F1"]], "reason": "<one line>"}]}
```

One decision per group. `items` partitions the group's keys into subsets; each subset becomes one item of the report.

## Judgment

- One subset is one root cause: the one fix that removes every record in it.
- Records on the same lines that need different fixes stay apart.
- Doubt keeps them apart: a wrong merge hides a finding, a wrong split only repeats one.
- The reason names the shared root cause, or what separates the subsets.
- Judge from the records' fields and from the cited lines in `diff.patch`, never from what an agent might have meant.
- [NEVER] add, drop or rename a key, and never write a severity, a title or an order: the scripts own them.

## What the scripts decide

- The item severity follows convergence. It starts at the highest severity among the members, each counted at its rated severity when [severity.md](severity.md) rated it and at the agent's otherwise, `NIT` included,
  and climbs one tier per distinct source beyond the first: two sources raise it one tier, three raise it two,
  and a `det` record counts as one more source there, capped at `BLOCK`. Only members whose severity is `BLOCK`, `HIGH`, `MEDIUM`, `LOW` or `NIT` count: a question,
  a gap or a note never converges, and never lifts an item. An item that rose reports
  `Converged: raised from <SEV>`, with the severity it started at.
- The title and the primary location come from the lead member: highest severity, then code-qa, then code-reviewer, then tests-reviewer, then det.
- The `Tag` field of a code-reviewer record travels with the record and no rule here reads it: it never
  changes a severity, a title or an order.
- A note under an agent's verdict is an `FYI` item. It is listed apart and never converges.
- The verdict is `BLOCK` with a `BLOCK` item. It is `NEEDS WORK` with a `HIGH` item or when any agent's own
  verdict is `NEEDS WORK` or `BLOCK`; an agent verdict never lifts the result above `NEEDS WORK`. It is `PASS`
  otherwise. `MEDIUM`, `LOW`, `NIT`, `QUESTION`, `GAP` and `FYI` never move it by themselves.
- Ids (`B1`, `H2`), order and verdict follow from those.

## Checked by finalize

Each line below is one `merge.json: ...` message on stderr, with exit 1. Every other rule of this file is judgment.

| Rule | Checked by |
|---|---|
| File is valid JSON, an object, with no repeated key | finalize |
| Keys are exactly `schema` and `decisions`; the schema value is `pablo-code-review/merge/v1`; `decisions` is a list | finalize |
| Each decision has exactly `group`, `items` (list of lists of strings) and `reason` | finalize |
| Every group has one decision: none missing, none twice, none unknown | finalize |
| Every key of the group is in exactly one subset, and no key comes from outside the group | finalize |
| No subset is empty | finalize |
| No subset holds two records of one agent | finalize |
| The reason is one non-empty line | finalize |
| `groups.json` lists groups but `merge.json` does not exist | finalize |
| Merge only records that share a root cause | judgment |
| Keep apart records on the same lines that need different fixes | judgment |
| The reason names the root cause or the separation | judgment |
