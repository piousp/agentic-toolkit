# Checks

The evidence contract of the deterministic style check and the protocol of its adapters.

## Evidence contract

The evidence document carries the schema string `agentic-checks/evidence/v1`. The document is a
closed key set of exactly five top-level keys: `schema`, `tool`, `base`, `files` and `findings`.

| Key | Value |
|---|---|
| `schema` | the string `agentic-checks/evidence/v1` |
| `tool` | the check id, fixed at `style.rules` for this command |
| `base` | the commit the check ran against |
| `files` | the changed-file rows |
| `findings` | the findings |

A finding is a closed key set of exactly eight keys: `id`, `rule`, `class`, `path`, `line`,
`value`, `threshold` and `detail`.
