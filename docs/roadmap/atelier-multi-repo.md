# Multi-repository runs: limits and findings from the run

## What a multi-repository run supports

A request is schema 4 with a non-empty `workspaces` list of `{repo, branch, baseCommit}` rows; a
run of one repository declares one entry. Every step path is attributed to a declared repository,
the goal containment applies per repository, `baseline` and `verify` run the approved check in each
repository, `guard` measures and `commit` commits per repository, the refactor stage seals one
selector per repository and the review seals one target per repository. Schema 1 to 3 are refused
with `SCHEMA_UNSUPPORTED`.

## Limits left open

- The repair cycle, the direct fix, `M pr-body` and every operation act on the repository each one
  names, so a run of several repositories repairs inside the run and publishes through the atelier.
  A real run that observes the repair and the publication of two repositories together is still
  deferred: the tests exercise it over temporary repositories only.
- A test-only step of characterization has no `DONE` path under `mode: tdd`: `code-implementer`
  stops at `STOP-3` on an accidental green and `implement-record` refuses the stop report with
  `TICKET_INVALID`. `code-planner` already sends a step that cannot run red then green to
  `Out of scope` with that reason, so the planner half is closed in prose; what remains is a
  per-step mode rule in `code-implementer` (characterization steps in `mode: refactor`, class
  judgment, with a `structure_check`).
- The `code-planner` output contract is not enforced when the plan is approved: a plan must carry
  `## PLAN`, `## TECHNICAL`, the `Contracts` block and numbered test lines
  `T<n> | <seam> | <test name> | <input> -> <expected> | <boundary> | <class>`. A plan missing them
  had to be returned and re-planned.
- Repository checks that compare the tree against a base can fail on the first step of a plan that
  defers `CHANGELOG.md` to its last step, as `tests/atelier/test_artifact.py` T299 did. The
  planner should keep the changelog entry in every step that changes a path, and the manifest
  should carry `CHANGELOG.md` in that step's `allowedPaths`.

## Publication and pull requests

- A run of several repositories publishes one pull request per repository, each from that
  repository's registered branch against the branch that carries its registered base commit: every
  operation names the repository it acts on and the push of one repository gates the pull request
  of that repository alone.
- `M pr-body` writes one body per approved `open-pr` operation into that operation's `bodyFile` and
  prints `{"bodies": [...]}`, each body naming the steps, criteria, findings and verification rows
  of its own repository, keeping the publication order `push` then `pr-body` then `open-pr` for
  each repository.

## Test hygiene

- Tests under `tests/atelier` create temporary directories with `tempfile.mkdtemp` outside the
  test's `tmp_path`, so a full run leaves directories in `TMPDIR` and can exhaust inodes on a small
  tmpfs: 15 occurrences in `tests/atelier/test_operation.py` and 1 in
  `tests/atelier/pr_body_helpers.py`. The run's goal check redirected `TMPDIR` to a fresh directory
  under the user's cache and removed it afterwards; the tests should use `tmp_path` instead.

## Notes from the runs

- A subagent whose frontmatter declares no `model:` resolved a model other than the one the launch
  acknowledgment recorded as inherited, and the provider ran out of credit mid-run. The run
  continued by passing the inherited model explicitly on the dispatch. The anomaly belongs to the
  harness; this repository keeps forbidding `model:` in committed frontmatter.
- `scripts/check_overlap.py` needs an account-configured decision model and is not one of the eight
  offline checks; CI runs it. It did not run on the multi-repository change.
