# Atelier backlog from earlier sessions

Items earlier atelier sessions recorded as open and still pending, taken from
[../atelier-handoff.md](../atelier-handoff.md):

- Deferred under D38: generalizing the document-versus-code check (R-3), and adding the `SKILL.md`
  size budget as an automated check (R-4).
- Open review-cost question: a single `MEDIUM` finding blocks the gate; whether `MEDIUM` should
  block at all, or whether the reviewers over-report coverage gaps, is still undecided after the
  two-pass review and direct-fix contract.
- Spanish skill mirror parity: `docs/conventions.md` records that extending `check_mirror.py` to
  skills was deferred rather than half done; a skill that ships `SKILL.es.md` keeps the pair by
  hand.
- The AC run series: AC-22 was the first completed run after the recoverable-stops work; the next
  runs start from the fixed machine. Every completed run feeds the ledger that
  [pablo-retro.md](pablo-retro.md) needs.
- Deferred under D1: a fresh context per phase of `atelier-master`, resuming each phase from
  `run.json` instead of dragging the history of the previous phase along. Rejected for the
  cheaper-run plan: it risks cutting the thread of the run or forcing the launching session to read
  the state and dispatch every phase, and it is better to measure D2 to D10 first.
- Later refactor candidate: the decision ladder is copied in the four `*-decide` commands and the
  four `analyst_*` bodies although the aggregation core under it is already shared, so collapsing it
  is a behavior-preserving restructure of around a thousand lines and belongs to a
  `refactor-planner` run of its own; the cheaper-run plan only collapses the twin `repair`/`fix`
  surface.

Items from `docs/atelier-handoff.md` that are already closed are not repeated here: the refactor
stage and the two-pass review with the direct fix were implemented, `probe_commit` matches the
exact marker, a trailing separator in an area path is normalized, `open-pr` records
`evidenceSha256`, and `scripts/check_changelog.py --base` runs in CI.
