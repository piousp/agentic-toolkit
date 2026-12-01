---
name: atelier
description: >-
  Carry one goal a human approved to an implemented, reviewed and refactored
  change with the atelier state machine that lives in this repository. Use when
  someone wants a change driven from an approved goal across chained runs, with
  objective guards, one human approval gate and a run record kept outside the
  model context: build the goal, create the run, stop before approving, then
  walk the five phases one command at a time and read the exit codes instead of
  guessing. Needs `skill:pablo-goal-discovery` for the goal document, so install
  both. [DO NOT] use for a refactor cycle over a change that already exists:
  `skill:pablo-refactor` conducts four states over a diff or an area that is
  there now, while this skill conducts a goal until the change exists. Do not
  use it to review, plan or implement a change on its own, and do not start it
  when the environment the machine reads is not configured.
summary: "Carry an approved goal to a reviewed change through the atelier machine."
---

# atelier

Drive one approved goal to a change that is implemented, reviewed and refactored. The machine is a
command-line tool that lives in `atelier/` of this repository; this skill is its only caller, and the
reason it exists is that a person should never have to type those commands or read that record. The
machine decides every transition from measurements taken outside the model, so your job is narrow:
take the goal from the human, create the run, stop at the gate, walk the phases, and report what the
record says. Never substitute your judgement for a guard's receipt.

The `README.md` beside this file is the guide for a person reading the skill before using it.

## The machine, in its own terms

These are the only terms this skill uses. No term here needs a document outside this file.

- **goal**: one document, written by a human, holding prose and exactly one fenced block labelled
  `json projection`. That block is the only part a machine parses, and it holds two things: the area
  the goal owns, as repo-relative paths, and the one command that decides whether the work passed,
  as an argument list, a working directory fixed to the repository root, and a timeout. The bytes of
  the document are what a run is bound to.
- **approval**: the human's yes, granted once per run and bound to the sha256 of the goal's bytes. A
  goal edited after the approval voids it, whatever the record holds.
- **run**: one attempt at taking a goal to a change: one branch, one base commit, one goal, one
  approval, one history.
- **store**: one file holding one run, as a SQLite database. It is the whole record: the attempts,
  the artifacts, the receipts of every transition that was committed, the refusals, the judgement.
- **phase**: the position of a run, one of `ticket`, `implementation`, `review`, `verdict`,
  `refactor`. A phase is not stored: it is derived from how many advances the run's history holds,
  so it never regresses and a step that stays where it is adds none.
- **advance**: the one command that executes the phase it names. One advance, one phase, and no
  other.
- **ticket**: the bounded work order the machine derives from the goal: the paths a worker may read,
  the paths it may write, and the goal's own check. A ticket that leaves the area the goal owns, or
  that answers with a check other than the goal's, is refused instead of used.
- **seat**: a model staffed with a closed surface and one way to answer: a planner that derives the
  ticket, a worker that writes, two review seats that judge a diff read-only, a decision seat and an
  appeal seat that judge the run, and a detection seat that looks for the refactor in what landed. A
  seat never moves the run; measurements and rules do.
- **refusal**: a rejection with a code, recorded in the receipt of the step that earned it, with the
  state left where it was and the paths or the detail that caused it travelling beside the code. Two
  families exist: the domain refusals, which name why the request was refused, and the protocol
  errors, which are refused before any rule runs and write nothing.
- **round**: one store in a chain, numbered from one. **Chain**: the rounds one goal is walked
  through, one store per round. The store of the round that follows is a sibling directory named
  after that round, holding the same file name; the machine writes it, never the caller.
- **ending**: how a round of the chain stopped, and there are exactly four: `followed`, the chain
  went on from that round; `nothing`, the detection found nothing above the threshold; `spent`, the
  chain's cycle budget was spent with candidates left; `refused`, the plan seat refused them.

## The pass

### 1. The entry is the human's

The task is the human's, in one sentence. [NEVER] invent it, widen it or split it here. Turn it into a
goal document by running the discovery step that `skill:pablo-goal-discovery` owns: read that skill,
conduct its interview, and let it write its `goal.md`. [NEVER] reimplement that step, write a goal
document by hand, or accept a task you cannot state in a sentence. Take the path the discovery pass
reports, and use it literally.

Read the `json projection` block before going further: the area the goal owns and the check that
decides the work. A goal with no block, with two, or with an empty area is not a goal, and the run
refuses it with `GOAL_INVALID` rather than repair it. Correcting the goal is the discovery pass's
job, not yours, and it can only be corrected before the approval.

### 2. Create the run, then stop at the gate

Create the run on the repository the goal is carried out in, on the branch the work happens on and
at the base commit it starts from:

```bash
node "$ATELIER_HOME/src/cli.ts" init --store <store> --workspace <repo> --run <id> \
  --goal <goal.md> --branch <branch> --base <commit>
```

`init` refuses a dirty worktree, another branch or another commit, and writes nothing when it does.
The run id is the caller's to choose; the branch and the commit are facts of the workspace, so read
them there instead of assuming them. Exit `0` means the run exists and sits in `ticket`.

Then [MUST] stop. Present the goal, its area and its check to the human and ask for the approval. The
approval is theirs and no one else's: only after their explicit confirmation run

```bash
node "$ATELIER_HOME/src/cli.ts" approve-goal --store <store> --workspace <repo> \
  --approver <the name the human gave>
```

Approving runs the goal's check on the base commit from the repository root and grants the approval
only over a green baseline, bound to the goal's sha256. [NEVER] read silence as a confirmation or a
goal you wrote as an approval; a red baseline is a `1`: report the code and the reason, leave the run
in `ticket`, and let the human decide what the goal should say. This gate is the only reason the
machine can run unattended after it, so it never becomes a formality.

### 3. Walk the chain by its exit codes

One command per phase, in the order the machine walks them, and each phase is one bounded step:

- `ticket`: the goal and the human gate. The planner seat derives a ticket inside the area the goal
  owns, carrying the paths a worker may touch and the goal's own check.
- `implementation`: one worker attempt inside the ticket's paths. What decides it is measured outside
  the worker: the branch and commit on record, a diff that is not empty and stays inside the allowed
  paths, a patch that is text and free of whitespace damage, and the ticket's check exiting zero
  inside its timeout.
- `review`: two read-only seats over the same diff. A blocking finding opens one fix attempt inside
  the ticket's scope, and a finding still blocking when that attempt is spent closes the run failed.
- `verdict`: the check and the diff measured again outside the model, then the decision seat, whose
  `verified` or `partial` moves the run on, and the appeal seat when the decision escalates.
- `refactor`: the detection over the area the goal owns. The round closes with the verdict it holds,
  or the next round opens with the ticket the goal already earned.

Before each command, read the position:

```bash
node "$ATELIER_HOME/src/cli.ts" show --store <store> --workspace <repo>
node "$ATELIER_HOME/src/cli.ts" advance --store <store> --workspace <repo> --from <phase>
```

The phase to pass to `--from` is the one the record holds, read from `show`, and never the one you
expected: a phase that already advanced is not re-run. `show` resolves no seat and writes nothing, so
reading it is always safe, and it prints the chain, which is what step 5 reports.

[MUST] read the exit code. It is the contract, and there are three:

| Exit | What it means | What you do |
|---|---|---|
| `0` | the step advanced the run, resumed it, completed it with a `verified` verdict, or read the record and printed it | read `show` again and take the next phase |
| `1` | the step was refused, or the run completed without a passing verdict, or the command line was unusable | read the code and the reason, report them, correct the cause |
| `2` | the run is blocked and nothing was written, the store holds no run, or the chain cannot be walked and nothing was printed | report the detail, correct what it names, run the same command again |

A refusal is a domain rejection: the state stays where it was, and the receipt carries the code, the
reason and the paths that caused it. Read `show`, quote the code and the reason to the human, and
correct the goal or the repository before trying the same phase again: the refusal is what the next
attempt of that phase is handed, so a second attempt at the same phase is legitimate. What is not
legitimate is improvising around it: no other phase, no other store, no hand-written artifact in its
place. When the refusal is a closed run, such as a review round that ended blocked with its fix
attempt spent, the round is over: report it as the outcome it is.

A `2` is a different failure, and the fix is never in the flags. Something the command needs is
missing or unreachable (the store, the workspace, the checkout of the package, a seat's environment,
the chain the round follows), and nothing was written. Correct that cause and run the same command
again. Retrying a `2` with different parameters only hides it.

A completed run exits `0` only on a `verified` verdict. A run that closed `partial` exits `1`,
because only `verified` is a passing outcome: [MUST] report it as a partial result, never as done.

A step whose process died mid-attempt leaves the attempt on record. `resume`, over the same store and
the same workspace, continues it: held to the same guards, counting the interruption, and ending the
attempt at the restart limit instead of starting a fresh one. Do not begin again from `init`.

While the chain goes on, the round that closes names the store of the round that follows it. When a
step's own output names that sibling store, point `--store` at it and continue from `ticket`: the
next round inherits the goal, the approval, the branch and the base commit, and pays no derivation
for a ticket the goal already earned.

### 4. Correct the cause, never the record

The repository under work is the machine's to change, through the implementation phase and inside the
ticket's paths. It is not yours. [NEVER] do any of the following:

- edit that repository by hand to move a phase forward, or to finish what an attempt left half done;
- write the artifact a seat was going to answer with (the derived ticket, a review document, a
  decision, a plan, a candidate block), or edit a goal after its approval to make a refusal go away;
- open the store, change a row, delete a refusal, or move a store to another path to make the chain
  read differently;
- skip a phase, run two phases as one, or re-run a phase whose advance is already on record.

If something does not advance, the cause is in the goal or in the repository: correct it there, with
the human, when the goal is what is wrong, and try the same phase again. The record is the evidence a
third party rechecks, and an edited record is a run nobody can audit.

### 5. Close with the chain view

Read the chain from the store of the last round and report it as it comes:

```bash
node "$ATELIER_HOME/src/cli.ts" show --store <last store> --workspace <repo>
```

[MUST] report every round, in order from round one:

- the round and the run it holds, with the phase and the verdict the run closed on;
- the artifact the decision seat judged in that round;
- the seal the round closed with, which for a round that closed on a detection is the detection's
  own seal;
- how the round ended: `followed`, `nothing`, `spent` or `refused`.

Close with the last refusal when the chain did not finish, and with the verdict when it did. A person
who cannot read that view has no auditable run, so it is reported whole and never summarised into
"it worked".

## Configuration

The machine reads its boundary from the environment, and nothing here is guessed. Missing any of it
is a failure you report, never a relative path you invent, and never a value inherited from the
repository you happen to be running in.

| Variable | What it holds |
|---|---|
| `ATELIER_HOME` | the checkout of the package, the directory that holds `src/`. The commands above run from it. |
| `ATELIER_STORE_DIR` | an absolute directory outside every repository, where the stores live. The record may not carry a provider or a model identifier, so it cannot be committed inside the repository under work. |
| `ATELIER_PROVIDERS_FILE` | the JSON file declaring the providers this machine runs through. Without it the catalog is the one the model library ships. |
| `ATELIER_AUTH_DIR` | the directory of the harness's own credential store, from which a credential is resolved per request and never captured, cached, logged or written. |
| `ATELIER_PLANNER_PROVIDER`, `ATELIER_PLANNER_MODEL` | the seat that derives the ticket, consulted by `advance --from ticket`. |
| `ATELIER_WORKER_PROVIDER`, `ATELIER_WORKER_MODEL` | the one seat that writes, consulted by `advance --from implementation`, by `advance --from review` for its fix attempt, and by `resume`. |
| `ATELIER_REVIEWER_PROVIDER`, `ATELIER_REVIEWER_MODEL` | the first review seat, consulted by `advance --from review`. |
| `ATELIER_QA_PROVIDER`, `ATELIER_QA_MODEL` | the second review seat, consulted by `advance --from review`. |
| `ATELIER_DECIDER_PROVIDER`, `ATELIER_DECIDER_MODEL` | the decision seat, consulted by `advance --from verdict` and by `advance --from refactor`. |
| `ATELIER_DECIDER_STRONG_PROVIDER`, `ATELIER_DECIDER_STRONG_MODEL` | the appeal seat, consulted by `advance --from verdict` when the decision escalates. |
| `ATELIER_REFACTOR_PROVIDER`, `ATELIER_REFACTOR_MODEL` | the detection and plan seat, consulted by `advance --from refactor`. |

Every pair is two variables and needs both halves: no default is chosen and no pair is substituted.
Each command resolves the pairs of its own step and only those, before the step runs, so a phase whose
seats are not configured is blocked with nothing written, and the three commands that only create or
read the record, `init`, `approve-goal` and `show`, resolve none of them.

The store path is absolute and outside every repository, and the machine's arithmetic over it has one
consequence worth stating: the round that follows is a sibling directory named after that round with
the same file name. Lay the first round out as `<ATELIER_STORE_DIR>/<chain>/round-1/<name>` and the
rounds that open are the siblings the machine expects, without a path of yours in between.
