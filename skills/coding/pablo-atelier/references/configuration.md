# Configuration of the decision seat

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in SKILL.md.

## Environment

The decision seat is configured by environment:

```text
SYSTEMONE_BASE_URL                   the endpoint base the request posts to
SYSTEMONE_API_KEY                    the bearer token of that endpoint
SYSTEMONE_MODEL                      the classifier the operator mapped for this seat
ATELIER_DECISION_THRESHOLD_PLAN         a number between 0 and 1; 0.70 when it is absent
ATELIER_DECISION_THRESHOLD_COMMIT       a number between 0 and 1; 0.70 when it is absent
ATELIER_DECISION_THRESHOLD_DELETE       a number between 0 and 1; 0.93 when it is absent
ATELIER_DECISION_THRESHOLD_PUSH         a number between 0 and 1; 0.85 when it is absent
ATELIER_DECISION_THRESHOLD_REBASE       a number between 0 and 1; 0.93 when it is absent
ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL a number between 0 and 1; 0.93 when it is absent
ATELIER_DECISION_THRESHOLD_OPEN_PR      a number between 0 and 1; 0.85 when it is absent
ATELIER_DECISION_THRESHOLD_REFACTOR     a number between 0 and 1; 0.70 when it is absent
ATELIER_DECISION_STATE_BYTES        the byte budget of the first pass; 65536 when it is absent
ATELIER_DECISION_STATE_BYTES_SECOND the byte budget of the second pass, strictly larger; 131072 when it is absent
ATELIER_DECISION_TIMEOUT_SECONDS    positive seconds; 120 when it is absent
```

The three that belong to an account carry no default and stop the command with `TOOL_ENV_MISSING`
when one is missing. The ones that do not are defaults this skill carries, so a fresh clone runs
unconfigured and the environment only overrides them. `ATELIER_DECISION_THRESHOLD`, the single name the
earlier contract used, is retired. A run whose environment sets `ATELIER_DECISION_THRESHOLD` is refused with `DECISION_INVALID` naming the eight per-family names, never ignored. A per-family value that is present
with a value the seat cannot read is refused the same way.

## The frozen config.json

`init` freezes the eight thresholds, both budgets and the timeout in `<run-dir>/config.json`. Every later
decision reads them from there and never from the environment at the moment of the
action: the run cannot change its thresholds halfway. The base URL, the key and the model are resolved
when a call is made. A call with `--response-file` needs none of them, because the file is the
whole boundary. A run that declares a plan question or an operation cannot be read without its frozen
configuration:

```json
{"config": {"stateBytes": 65536, "stateBytesSecond": 131072, "thresholds": {"plan": 0.70, "commit": 0.70, "delete": 0.93, "push": 0.85, "rebase": 0.93, "global-install": 0.93, "open-pr": 0.85, "refactor": 0.70}, "timeoutSeconds": 120.0}}
```

`init` writes only the eight-family shape. A `config.json` that carries a single `threshold` instead of `thresholds` still reads: it is normalized in memory to the eight families at that same number, the tamper check recomputes the hash over the bytes as they are stored, and every receipt names the family it applied. A file that carries both shapes, a `threshold` that is not a finite number, or a `sealed.config` of another shape is `STORE_INCONSISTENT`.

## What a receipt records

The configuration is the operator's. No step of a run writes a provider or model identity, a key, a
user, a host or an absolute path into a versioned file. The receipt records the model the request
named, or `null` when a saved response answered, the probabilities, the threshold, the family of that
threshold (`thresholdKind`), the label code chose and the projection hashes. The key never leaves the
process.
