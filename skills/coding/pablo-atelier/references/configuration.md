# Configuration of the decision seat

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in [../SKILL.md](../SKILL.md).

## Environment

```text
SYSTEMONE_BASE_URL                        the endpoint base the request posts to; no default
SYSTEMONE_API_KEY                         the bearer token of that endpoint; no default
SYSTEMONE_MODEL                           the classifier the operator mapped; no default
ATELIER_DECISION_THRESHOLD_PLAN           a number between 0 and 1; 0.70
ATELIER_DECISION_THRESHOLD_COMMIT         a number between 0 and 1; 0.70
ATELIER_DECISION_THRESHOLD_DELETE         a number between 0 and 1; 0.93
ATELIER_DECISION_THRESHOLD_PUSH           a number between 0 and 1; 0.85
ATELIER_DECISION_THRESHOLD_REBASE         a number between 0 and 1; 0.93
ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL a number between 0 and 1; 0.93
ATELIER_DECISION_THRESHOLD_OPEN_PR        a number between 0 and 1; 0.85
ATELIER_DECISION_THRESHOLD_REFACTOR       a number between 0 and 1; 0.70
ATELIER_DECISION_STATE_BYTES              the byte budget of the first pass; 65536
ATELIER_DECISION_STATE_BYTES_SECOND       the byte budget of the second pass; 131072
ATELIER_DECISION_TIMEOUT_SECONDS          positive seconds; 120
```

The decision seat is configured by environment: the three names of the account carry no default, and a command that needs the seat with one of them absent is refused with `DECISION_INVALID` and
the detail `missing environment variable(s)` naming it. The other eleven are defaults this skill carries, so a fresh clone runs unconfigured and the environment only overrides them; the eight
thresholds are read per family and no other threshold name is. A name present with a value the seat cannot read, an empty one included, is refused with `DECISION_INVALID`.

`init` freezes the eight thresholds, both budgets and the timeout in `<run-dir>/config.json`. Every later decision reads them from there and never from the environment at the moment of the
action: the run cannot change its thresholds halfway. The base URL, the key and the model are resolved when a call is made, and a call with `--response-file` needs none of the three: the file is
the whole boundary. The commands that read this configuration are in [commands.md](commands.md), the seat that applies it in [decision-seat.md](decision-seat.md), the operations under its
thresholds in [operations.md](operations.md), the transitions that freeze it in [sequence.md](sequence.md), and the action of every code in [refusals.md](refusals.md).

## What a receipt records

The configuration is the operator's, and the receipt records the model the request named, or `null` when a saved response answered, the `probabilities` of each question, the `threshold`, the
family of that threshold (`thresholdKind`), the label code chose and the hashes of the projection. The key never leaves the process.
