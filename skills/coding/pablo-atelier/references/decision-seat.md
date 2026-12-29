# Decision seat: labels, two passes and the coordinator

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in [../SKILL.md](../SKILL.md).

## How a label is decided

The question scores two options only, `allow` and `deny`, each with its own criterion; a criteria map that carries a third label is refused with
`DECISION_INVALID` before any call, so the abstention is never asked of the model. One call casts one vote: `allow` or `deny`, whichever probability is higher,
beside that probability, and `tie` when the two are equal. Code computes the label of every question from the two `probabilities`, never from the `choice`, the
`confidence` or the `joint` the seat returns; a probability under any other key is ignored and the receipt keeps the two votes, and an answer that scores
neither vote is `MODEL_OUTPUT_INVALID`. `usage`, `cost`, `energy`, `confidence` and `joint` are opaque evidence. The family of a question is `plan` for the
batch of plan questions and for the coverage question of the plan by the goal, `refactor` for the selection of the refactor stage, and the kind of the operation
otherwise; a family the frozen configuration does not carry is `DECISION_INVALID` before any call, as [configuration.md](configuration.md) states.

## Two passes, one label

One question is asked twice at most, and the script drives neither call: the run's coordinator, `atelier-master`, conducts each one.

1. **Pass 1** asks the classifier with the projection the operation or the plan batch was frozen with, and for an operation with the guard it carries. A vote
   that reaches or exceeds the threshold of the family settles the question alone; a vote under the threshold, a `tie`, a transport the seat could not be
   reached over and an answer that cannot be read all leave the question open.
2. **Pass 2** opens only when pass 1 left the question open, with `escalation.stage` at `pass-2`. It reformulates the question over the same evidence, naming
   the votes pass 1 cast, and it requires no larger projection: the frozen second budget is the cap the reformulated question fits under, and the evidence stays
   the evidence the first pass read.
3. The votes aggregate together, and the order they arrive in decides nothing:
   - an `allow` that reaches or exceeds the threshold authorizes, and two `allow` votes authorize even when both stay under it;
   - a `deny` that reaches the threshold denies;
   - two `deny` votes under the threshold, an `allow` and a `deny` (a split) and a tie are a discrepancy, and they belong to `atelier-master`;
   - a lone readable vote under the threshold, once the second pass is spent, leaves the question open for the analyst.

A projection that does not fit its budget is `EVIDENCE_TOO_LARGE`, the way a request answers `413`: the invocation is refused with exit `2` and nothing is
mutated, and `atelier-master` cuts the evidence down and repeats the same pass. That refusal never opens pass 2 and costs no call; [refusals.md](refusals.md)
pairs the code with its action.

## Resolution of the coordinator

A discrepancy the second pass left leaves the question with `DECISION_PENDING`: the receipt is committed, the run keeps its state and `escalation.stage` is
`resolution`. `atelier-master` settles it with `M decision-resolve --scope plan|operation|coverage|refactor --label allow|deny --reason FILE`, which makes no
call to the seat and counts no attempt of it; its flags are in [commands.md](commands.md). A scope that holds no recorded discrepancy is refused with
`INVALID_TRANSITION`, and a `--label` that is neither `allow` nor `deny` with exit `2`. The receipt it seals carries `source: "coordinator"`, the value the
script writes for the run's coordinator, the label it resolved, the label of every question it settled, the votes the question recorded, and the reason with its
`reasonSha256`. For an operation, a resolved `allow` records the execution intent and `operation-execute` runs it under a re-measured guard; a resolved `deny`
ends the run in `failed` with `CONFIRMATION_DENIED`, and the effect never runs, as [operations.md](operations.md) states.

## The analyst, the exceptional escape

When `atelier-master` cannot close a question with the evidence at hand, the escape is one dispatch of `analyst`, read-only, with the instruction to be critical
of what the seat and the evidence say. The task carries:

- the run id, the open `questionId`s with the criterion of their two votes, the repository and the paths the question concerns;
- the evidence each pass saw, its guard and check evidence, what the projection had to cut, and both answers of each pass with their probabilities and the
  threshold that applied.

The analyst answers one row per open question with the six fields `questionId`, `recommendation`, `verification`, `evidence`, `rationale` and `notCovered`, and
writes them to `reports/analyst-<n>.json` as `{"rows": [...]}` in its own session's artifact directory, the sibling `.files` directory of the session file or the
ephemeral `/tmp/pi/session/<id>` directory, resolved the way `skill:find-pi-session` resolves it. It answers with that path alone, one line. It authorizes or
denies and writes nothing else: the repository and every file a script owns stay as they were. `M decision-analyst --scope <scope> --recommendation FILE` records
the rows in one call from the path the flag names, required and read in place; it is admitted only while the escalation holds a question open for the analyst, and
any other stage is refused with `INVALID_TRANSITION`.

`recommendation` is `allow` or `deny`; any other value refuses the whole file with `MODEL_OUTPUT_INVALID`, and so do a missing row, a row for a question that
was not asked, a second row for one question and an unknown field. `verification` is `Verified`, `Inferred` or `Unverified`: `Verified` and `Inferred` seal the
recommendation of the row, and `Unverified` seals nothing whatever that recommendation says. A question an `Unverified` row leaves open returns to
`atelier-master` with `DECISION_PENDING` and `escalation.stage` at `resolution`, which is where `decision-resolve` takes it.

## What a label does per family

For an operation, `allow` from any stage records the execution intent and `operation-execute` runs it under a re-measured guard; `deny` ends the run in `failed`
with `CONFIRMATION_DENIED`, and the effect never runs. A question that is still open records `DECISION_PENDING` in its receipt and the run keeps its state, with
`escalation.stage` naming what answers it: `pass-2`, `analyst` or `resolution`.

For a plan question, `deny` closes the batch without widening the step, which is a finished answer and not a failure. For the coverage question, `allow` seals
the coverage the baseline and the first step require, bound to the sealed `goalSha256` and `planSha256`, and the run keeps its state; `deny` fails the run with
`CONFIRMATION_DENIED` before any baseline and before any check.

For the selection of the refactor stage, `M refactor-decide --pass 1|2` asks one question per sealed candidate row, in the `refactor` family and with the id of
the row as its question id: `allow` selects that row and `deny` leaves it out, and the run writes both halves the labels spell to
`<run-dir>/refactor/refactor-selection.json`, as [sequence.md](sequence.md) states. A discrepancy of the selection is resolved like any other, with
`--scope refactor`, and that resolution takes no `--plan`: a selection has no approved plan to widen, and it settles the labels in dispute only.
