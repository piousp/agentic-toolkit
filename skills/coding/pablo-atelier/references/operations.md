# Operations

`M` stands for `python3 scripts/atelier_machine.py <run-dir>`, as in [../SKILL.md](../SKILL.md).

## The closed vocabulary

The vocabulary is closed: `delete`, `push`, `rebase`, `global-install` and `open-pr`. Each is parsed by a table that refuses one kind it does not carry and one
field the kind does not carry. An operation handed as a file must also be an operation the manifest approved, field by field. The mandatory commit of a step is
not an operation of this contract: the run takes it after a green guard and asks no question about it.

`delete`, `push`, `rebase` and `open-pr` name the repository they act on in `repo`, and an operation without that field is refused with `TOOL_REFUSED` naming the
field. `global-install` is an operation of the level of the run: it carries no `repo`, and both of its vectors run from the run directory. The closed shape of
every kind is in [commands.md](commands.md).

Every operation passes its deterministic guard before the first question and again immediately before executing; when the evidence the seat saw is no longer the
evidence of the workspace, the authorization is void with `WORKSPACE_MISMATCH`. The question of an operation is written by code from the facts it measured: the
action line, the branch, head and base, the measured guard checks, the measured paths of a commit and the body file of an open-pr, and no hash of them. The
open-pr body is one file of the projection diff, so the budget cuts it whole and names it when it does not fit, and the second pass reads the projection under
the second budget, which carries it when it fits there.

Which label settles an operation is the decision seat's: read [decision-seat.md](decision-seat.md) before `operation-decide`, `decision-resolve --scope operation` or
`decision-analyst --scope operation`, [commands.md](commands.md) for the flags, [configuration.md](configuration.md) for the threshold of each kind,
[refusals.md](refusals.md) for the action of every code and [sequence.md](sequence.md) for the transitions that open and close an operation.

## Guards per kind

- **delete**, from `baselined` or `repair-open`: exact tracked files of the approved operation in the repository its `repo` names, each inside `allowedPaths`
  and none inside `contextPaths`, no glob and no directory expansion, clean at HEAD, same workspace identity. It runs `git rm` over those exact paths and nothing
  else.
- **push**, from `verified`: in the repository its `repo` names, current branch and head equal the registered ones, clean tree, final check green, the approved
  remote, the refspec `<runBranch>:<runBranch>` and a dry run proving the update is not forced. It pushes that one refspec, never forced.
- **open-pr**, from `verified` with the push of the repository its `repo` names registered: the remote branch equals the registered local head, clean tree, green final check, a readable non-empty
  approved body at the `bodyFile` the sealed operation names inside the run directory whose bytes are the projection of the verified ledger, no base other than
  the registered one, and no pull request yet for that branch. The `bodyFile` is composed inside the run directory: never a file of the run store, never a path
  under one and never a path under `review/`. A body check fails with the code of that verification: `WORKSPACE_MISMATCH` for bytes that are not the projection,
  `STORE_INCONSISTENT` for no sealed review or a linked `items.json` that is unlinked, unreadable or does not hash, `EVIDENCE_TOO_LARGE` over 48 KiB,
  `TOOL_REFUSED` for a body that still carries a residue after sanitization or one the guard cannot read. The guard freezes the body and both its hashes,
  `bodySha256` and `evidenceSha256`, and the opening and executed receipts carry `evidenceSha256`. It opens one draft pull request from the run branch against
  that base, publishing the bytes the guard verified, and records its number and URL.
- **rebase**, from `verified`: in the repository its `repo` names, the run branch, a clean tree, the green final check and the approved base. It rebases,
  updates base and head, invalidates the review, returns the run to `guarded` and keeps the repair count.
- **global-install**, from `initialized` and before the baseline, at the level of the run: it carries no `repo` and runs both vectors from the run directory, an
  exact argument vector with a pinned version, no shell, no version range, no lifecycle script and no removal, plus the verify vector, the package absent from
  the global tree, and every declared repository on its registered branch and head. Both vectors run under the timeout the sealed goal's step check carries, the
  universal check when it declares one and otherwise the check of the first declared repository, and a vector the runner stops at that limit is `CHECK_TIMEOUT`
  naming the vector and the limit. It runs that vector once and then the baseline.
- **a global uninstall** is not an operation of this contract. An operation whose kind or whose argument vector names a removal is refused with `TOOL_REFUSED`
  by the closed parser, before any guard and before any model. It is the one place this contract requires a person, so it is handled outside the run.

## Execution

An `allow` never executes by itself: `operation-execute` re-measures the guard, compares the frozen evidence hash, then probes the post-state before doing
anything. A post-state that is already there is recorded as reconciled and its effect is not repeated. A post-state the probe cannot establish carries the
status `unconfirmed` in the receipt: the effect does not run when the probe cannot establish it beforehand, a probe that cannot confirm it afterwards never
repeats it, and the run keeps its state with nothing waiting for a person. There is no second execution without a post-state that says the first one did not
happen. A publication that ends `unconfirmed` does not count as executed: `complete` takes an executed or reconciled receipt for every publication the manifest
declared and refuses the rest with `INVALID_TRANSITION`.
