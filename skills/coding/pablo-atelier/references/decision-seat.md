# Decision seat: labels and escalation

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in SKILL.md.

## How a label is decided

The question scores two options only, `allow` and `deny`, each with its own criterion. A criteria map
that carries a third label is refused with `DECISION_INVALID` before any call, so the abstention is
never asked of the model. The label of every question is computed by code from the two `probabilities`,
never from the `choice`, the `confidence` or the `joint` the seat returns. An exact tie between the two
votes is `uncertain`. A maximum below the threshold of the question's family is `uncertain`. A vote
whose probability equals that threshold decides. A probability under any other key, `uncertain`
included, is ignored and the receipt keeps the two votes. An answer that scores neither vote is refused
with `MODEL_OUTPUT_INVALID`. `usage`, `cost`, `energy`, `confidence` and `joint` are recorded as opaque
evidence. The family of a question is `plan` for the batch of plan questions and for the coverage
question of the plan by the goal, `refactor` for the selection of the refactor stage, and the `kind`
of the operation otherwise. A family the frozen
configuration does not carry is `DECISION_INVALID` before any call.

## Escalation

One question travels through three stages, and the script drives none of them: the skill makes each
call.

1. **Pass 1** asks the classifier with the projection the operation or the plan batch was frozen with.
   `allow` and `deny` close the case.
2. **Pass 2** of the same seat opens when pass 1 left a question open:
   - It opens when pass 1 returned `uncertain`, the transport was unavailable or the answer could not
     be read.
   - It is admitted only with a projection strictly larger than the first one, and only with strictly
     more evidence: more included diff bytes or more included files.
   - Its question is written by code, with the complete diff of the files the first pass left out and
     the criterion of each label on its own.
   - The guard the operation carries travels in the first pass.
   - The script refuses pass 2 and moves the batch to the analyst, which answers with the evidence pass
     1 sent, in both causes: the projection that did not grow, refused with `INVALID_TRANSITION`, and
     the projection that could not be built at all under the frozen second budget, refused with the
     code that projection carries, `EVIDENCE_TOO_LARGE` when the fixed metadata alone or the question
     of the pass does not fit under the budget.
   - Either cause pays no call, and the refusal is not terminal.
   - A second `allow` authorizes exactly like a first one, bound to the hash of its own payload and
     recorded as `pass: 2`.
   - A second `uncertain` opens the analyst, never a third pass.
3. **The analyst** is one read-only dispatch with a self-contained task. The task carries:
   - the run id and the exact questions the recorded projection carries beside its state;
   - the repository and the relevant paths;
   - the projections and the receipts the question collected;
   - the guard and check evidence, and where the truncated diffs are;
   - the statement that it authorizes or denies but writes nothing.

   It answers one row per question with the six fields `questionId`, `recommendation`, `verification`,
   `evidence`, `rationale` and `notCovered`. Transcribe those fields only, into `{"rows": [...]}`, and
   record them with `M decision-analyst`. The code degrades every row whose `verification` is
   `Unverified` to `uncertain`, whatever its recommendation says.

A recommendation that leaves the case open over settled evidence opens one bounded extra analyst round
before a person is asked. While `escalation.stage` is `analyst` and no row carries an `Unverified`
verification, `M decision-analyst` records the analyst document at `escalation.analyst`, moves
`escalation.stage` to `analyst-round`, leaves `needsHuman` null and rejects the call with
`ANALYST_ROUND_PENDING`, so the next call of the same scope answers over the evidence the round
gathers. A row whose verification is `Unverified` opens no round and parks at once. The call made at
`analyst-round` is the round itself: it settles the question like any other call when it answers
`allow`. When it leaves the question open it parks the run with `DECISION_PENDING` and the
`needsHuman` block, whether it carried new evidence or repeated the evidence the round before sent.
`escalation.stage` is `human` from then on, and no third analyst call is admitted
(`INVALID_TRANSITION`); `M decision-human` resumes the park.

For an operation, `allow` from any stage records the execution intent and `operation-execute` runs it
under a re-measured guard. `deny` ends the run in `failed` with `CONFIRMATION_DENIED`, and the effect
never runs. `uncertain` neither runs nor asks: the receipt carries `ANALYST_ROUND_PENDING` while the
extra round is open and `DECISION_PENDING` after it, the run keeps its state, and
`pendingOperation.escalation.needsHuman` holds `state: NEEDS_HUMAN`, the scope, the open
question ids, the request id, the payload hash, the evidence and the command that resumes it. That
block is what a person signs.

For a plan question, `deny` closes the batch without widening the step, and that is a finished answer,
not a failure.

For the selection of the refactor stage, `M refactor-decide --pass 1|2` asks one question per sealed
candidate row, in the `refactor` family and with the id of the row as its question id: `allow`
selects that row and `deny` leaves it out, and the run writes both halves the labels spell to
`<run-dir>/refactor/refactor-selection.json`. An open question escalates like any other, and its
escape is `M decision-human --scope refactor --approval FILE`, which takes no `--plan`: a selection
has no approved plan to widen, and a run that hands one over is refused with `INVALID_TRANSITION`.

`M decision-human --scope operation --approval FILE` is the escape, and it exists only after the
analyst left the case open. The approval file is a JSON object with `requestId` and `payloadSha256`,
both matching the recorded block, and the run then re-measures every guard before the effect runs. For
a wider plan, the same command with `--plan FILE` takes a newly approved raw plan whose hash replaces
the previous approval, and the coverage of the run returns to `pending` for that new plan hash; the
run does not widen itself. The same scopes are the same escapes: `--scope plan`, `--scope
operation`, `--scope coverage` and `--scope refactor`.
