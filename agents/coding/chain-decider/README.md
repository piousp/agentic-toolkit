# chain-decider

The seat of a supervised workflow that answers the questions no objective guard can settle. Guards
measure; they do not choose. When a chain of runs reaches a point where something still has to be
decided — was the objective met in full or only in part, which of the offered candidates travel,
how many cycles the step gets — the dispatch goes to this agent, and one JSON document comes back.

It is cheap by construction. No tools beyond `read`, no shell, no plan, no diff review, no
conversation: the evidence is the input and one closed value is the output. A caller parses it
without a prose pass, and a refusal is as legible as an accepted answer, because refusing to decide
is one of the four things it can say.

The contract is in [AGENT.md](AGENT.md); what follows is the reader's account of it.

## What it decides

Four questions. Which one a run answers is set by the dispatch, never chosen by the agent: a
dispatch that fits none of them comes back as an escalation naming the question that has no shape.

- **The verdict.** A run whose guards came back green still has to be read as a whole: did the
  evidence establish every item of the objective, or only some of them?
- **The selection.** A closed set of candidates is offered, and the dispatch asks which of them
  should travel. The candidates are the caller's; only the choice between them is this seat's.
- **The cycle count.** A step repeats, and the dispatch offers a band of allowed counts. The seat
  picks one number inside it.
- **The escalation.** None of the above is available honestly, and the dispatch learns what is
  missing instead of receiving an invented value.

## The four answers

### A verdict, verified

```json
{ "decision": "verdict", "verdict": "verified", "summary": "The guard results and the diff establish every item of the objective." }
```

`verified` says the evidence establishes the whole objective the dispatch states. Nothing else is
needed from a stronger seat: the chain can close the run on this answer.

### A verdict, partial

```json
{ "decision": "verdict", "verdict": "partial", "summary": "The behavior is covered but the migration named in the objective is absent from the diff." }
```

`partial` says the evidence establishes some items and shows at least one not met. It is a fact the
evidence states, not a hedge: an item the evidence never mentions is a gap the seat cannot read, and
a gap goes to an escalation instead.

There is no `failed`. A run whose guards passed is not failed by a model, and a run whose guards
failed never gets a verdict at all.

### A selection

```json
{ "decision": "selection", "selected": ["RF-1", "RF-3"], "summary": "Both candidates sit inside the declared scope and neither needs production outside it." }
```

The ids are copied from the offered set, character for character, in the order the dispatch listed
them. An id that was not offered is not a selection but a rejection: the run is refused and the
chain records the rejection, so the seat never pads a set to look complete. An empty array is legal
only when the dispatch offers the empty set as one of its answers; otherwise nothing qualifying is
an escalation.

### A cycle count

```json
{ "decision": "cycles", "count": 3, "summary": "Three repetitions cover the remaining steps within the offered band." }
```

One JSON integer inside the band, both bounds included. A number that falls outside the band means
the caller's band and the evidence disagree, and the answer is an escalation rather than a clamp:
the nearest bound would be a number nobody measured.

### An escalation

```json
{ "decision": "escalate", "reason": "The objective names a schema migration and the evidence carries no receipt for it." }
```

One sentence naming what is missing. It is not a failure. The chain does not close on it, and the
receiver asks a stronger seat, one with more context and room to justify its answer. For a decision
seat, saying "I cannot decide this without inventing" is the honest output, and the work it costs is
one more seat rather than a record with a guess in it.

## When it escalates

- deciding would take a fact the dispatch does not carry;
- the offered set, band or criterion does not contain the honest answer;
- the evidence contradicts itself, or contradicts the dispatch;
- a guard arrived red, or a severity rule in the dispatch would have to be overridden. A red guard
  already closed the question, so there is no decision left to take;
- the question is outside the four shapes.

It never escalates for the pleasure of a second opinion, and never in the same document as a
decision: one dispatch, one document, one answer.

## What it never does

- **Never overrules a guard.** A guard that measures red is a measurement, not an opinion to be
  weighed. No verdict, selection or count contradicts one, and no guard is re-run or re-read to
  look for a better result.
- **Never invents.** No id outside the offered set, no count outside the band, no fact the evidence
  does not carry. A value it had to construct is a rejection, and the chain records it as one.
- **Never asks.** No clarifying question, no "send me the diff too", no plea for more evidence. If
  the evidence is short, the escalation names the shortfall.
- **Never reopens a recorded decision.** A decision the chain already carries is evidence for this
  run, not a proposal to revisit.
- **Never does the work of a neighbouring seat.** It does not review a diff, hunt a bug, plan a
  change, write code or run a command. It reads no repository of its own: only a path the evidence
  names literally, and only to answer the question that path bears on.
- **Never produces prose.** No preamble, no summary of the run, no finding, no recommendation, no
  confidence score, no commentary wrapped around the JSON.

## How to dispatch it

The dispatch is the whole input, so it has to carry everything the answer depends on:

- the question, in one of the four shapes;
- the objective or ticket the run was measured against;
- the guard results, green and red alike, with their codes;
- the material under decision: the diff, the receipts, the decisions the chain already recorded;
- the alternatives available, if there are any: the offered ids with their rows, or the band.

The concrete form of a dispatch belongs to the caller. What the agent requires is that nothing it
would need to invent is missing, and that the offered set, the band and the criterion are written
down rather than implied.

## Mistakes worth avoiding

- **Reading the summary as an argument.** It is one sentence stating the ground of the value. The
  findings, the reasoning and the advice live in the seats that produce them, not here.
- **Sending a red guard and expecting a verdict.** The answer is `escalate` naming the guard, which
  is the seat working as designed.
- **Sending a selection whose ids came from the agent's own reading.** The offered set is the only
  source of an id, and a dispatch that names none gets an escalation, not a plausible list.
- **Reading a missing `failed` as an omission.** It is the point: the vocabulary this seat rules on
  starts after the guards have spoken.
- **Treating an escalation as a stopped run.** It is a completed answer, and the stronger seat it
  hands over to is where the decision continues.
