# Decision seat: labels, two calls and the run's coordinator

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in SKILL.md.

## How a label is decided

The question scores two options only, `allow` and `deny`, each with its own criterion. A criteria map
that carries a third label is refused with `DECISION_INVALID` before any call, so the abstention is
never asked of the model. One call casts one vote: `allow` or `deny`, whichever probability is the
higher, beside that probability, and `tie` when the two are equal. The label of every question is
computed by code from the two `probabilities`, never from the `choice`, the `confidence` or the `joint`
the seat returns. A vote whose probability equals the threshold of the question's family decides. A
probability under any other key is ignored and the receipt keeps the two votes. An answer that scores
neither vote is refused with `MODEL_OUTPUT_INVALID`. `usage`, `cost`, `energy`, `confidence` and `joint` are recorded as opaque
evidence. The family of a question is `plan` for the batch of plan questions and for the coverage
question of the plan by the goal, `refactor` for the selection of the refactor stage, and the `kind`
of the operation otherwise. A family the frozen configuration does not carry is `DECISION_INVALID`
before any call. `uncertain` is not a label and not a state: it is out of the vocabulary.

## Two calls, one label

One question is asked twice at most, and the script drives neither call: the skill's coordinator,
`atelier-master`, makes each one.

1. **Pass 1** asks the classifier with the projection the operation or the plan batch was frozen with,
   and for an operation with the guard it carries. A vote that reaches or exceeds the threshold of the
   family settles the question alone. A vote under the threshold, a `tie`, a transport the seat could
   not be reached over and an answer that cannot be read all leave the question open.
2. **Pass 2** opens only when pass 1 left the question open, with `escalation.stage` at `pass-2`. It
   reformulates the question over the same evidence, naming the votes pass 1 cast, and it does not
   require a larger projection: the frozen second budget is the cap the reformulated question has to
   fit under, and the evidence stays the evidence the first pass read.
3. The votes of the question are aggregated together, and the order they arrive in decides nothing:
   - an `allow` that reaches or exceeds the threshold authorizes;
   - two `allow` votes authorize, even when both stay under the threshold;
   - a `deny` that reaches the threshold denies;
   - two `deny` votes under the threshold, an `allow` and a `deny` (a split) and a tie are a
     discrepancy, and they belong to `atelier-master`;
   - a lone readable vote under the threshold, once the second pass is spent, leaves the question open
     for the analyst.

A projection that does not fit its budget is `EVIDENCE_TOO_LARGE`, the way a request answers `413`:
the invocation is refused with exit `2` and nothing is mutated, and `atelier-master` cuts the evidence
down and repeats the same pass. That refusal never opens pass 2 and it costs no call.

## Resolution of the run's coordinator

A discrepancy the second pass left leaves the question with `DECISION_PENDING`: the receipt is
committed, the run keeps its state and `escalation.stage` is `resolution`. `atelier-master` settles it
with the votes in hand:

```bash
python3 scripts/atelier_machine.py <run-dir> decision-resolve --scope plan|operation|coverage|refactor \
  --label allow|deny --reason FILE --request-id ID --expected-revision N
```

The command makes no call to the seat and counts no attempt of it. A scope that holds no recorded
discrepancy is refused with `INVALID_TRANSITION`, and a `--label` that is neither `allow` nor `deny`
with exit `2`. The receipt it seals carries `source: "coordinator"`, the value the script writes for
the run's coordinator, the label it resolved, the label of every question it settled, the votes the
question recorded, and the reason with its `reasonSha256`. For an operation, a resolved `allow`
records the execution intent and `operation-execute` runs it under a re-measured guard; a resolved
`deny` ends the run in `failed` with `CONFIRMATION_DENIED`, and the effect never runs.

## The analyst, the exceptional escape

When `atelier-master` cannot close a question with the evidence at hand, the escape is one dispatch of
`analyst`, read-only, with the instruction to be critical of what the seat and the evidence say. The
task carries:

- the run id and the open `questionId`s, each with the criterion of its two votes;
- the repository and the paths the question concerns;
- the evidence each pass saw, its guard and check evidence, and what the projection had to cut;
- both answers of each pass, with their probabilities and the threshold that applied.

The analyst answers one row per open question with the six fields `questionId`, `recommendation`,
`verification`, `evidence`, `rationale` and `notCovered`, and writes them to the sealed path
`<run-dir>/staging/analyst/<scope>.json` as `{"rows": [...]}`. It authorizes or denies and writes
nothing else: the repository and every file a script owns stay as they were. `M decision-analyst
--scope <scope> [--recommendation FILE]` records the rows in one call, reading the sealed path when
`--recommendation` is absent. It is admitted only while the escalation holds a question open for the
analyst, and any other stage is refused with `INVALID_TRANSITION`.

`recommendation` is `allow` or `deny`; any other value refuses the whole file with
`MODEL_OUTPUT_INVALID`, and so do a missing row, a row for a question that was not asked, a second row
for one question and an unknown field. `verification` is `Verified`, `Inferred` or `Unverified`:
`Verified` and `Inferred` seal the recommendation of the row, and `Unverified` seals nothing, whatever
that recommendation says. A question an `Unverified` row leaves open returns to `atelier-master` with
`DECISION_PENDING` and `escalation.stage` at `resolution`, which is where `decision-resolve` takes it.

## What a label does per family

For an operation, `allow` from any stage records the execution intent and `operation-execute` runs it
under a re-measured guard. `deny` ends the run in `failed` with `CONFIRMATION_DENIED`, and the effect
never runs. A question that is still open records `DECISION_PENDING` in its receipt and the run keeps
its state, and `escalation.stage` names what answers it: `pass-2`, `analyst` or `resolution`.

For a plan question, `deny` closes the batch without widening the step, and that is a finished answer,
not a failure.

For the coverage question, `allow` seals the coverage that the baseline and the first step require,
bound to the sealed `goalSha256` and `planSha256`, and the run keeps its state; `deny` fails the run
with `CONFIRMATION_DENIED` before any baseline and before any check.

For the selection of the refactor stage, `M refactor-decide --pass 1|2` asks one question per sealed
candidate row, in the `refactor` family and with the id of the row as its question id: `allow` selects
that row and `deny` leaves it out, and the run writes both halves the labels spell to
`<run-dir>/refactor/refactor-selection.json`. A discrepancy of the selection is resolved like any
other, with `--scope refactor`, and the resolution takes no `--plan`: a selection has no approved plan
to widen, and it settles the labels in dispute only.

## Where a person remains

The uninstall of a global package is not an operation of this contract, and it is the one place this
contract requires a person: it is handled outside the run. Nothing else in this contract asks for one,
and a run never parks waiting for a person: `decision-human`, `needsHuman`, `NEEDS_HUMAN` and
`ANALYST_ROUND_PENDING` do not exist.
