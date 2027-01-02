## What this change does

- project the verified ledger into a bounded body
- review the whole plan once and repair it inside the same round

## Goal

a verified ledger becomes the body of its pull request

## Checks

- python3 -m pytest tests/atelier/test\_pr\_body.py -q — advanced
