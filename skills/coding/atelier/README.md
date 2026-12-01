# atelier

Drive one goal that a human approved to a change that is implemented, reviewed and refactored,
without typing the machine's commands yourself. `atelier` is a command-line tool that lives in
[`atelier/`](../../../atelier/README.md) of this repository: a deterministic state machine that keeps
the state, the guards and the record of a piece of work, and consults models only inside seats with a
closed surface. This skill is its conversational front end. You say what has to be achieved; the skill
builds the goal, creates the run, stops for your approval, walks the five phases, and reports what the
record says at the end.

The [`SKILL.md`](./SKILL.md) is what an agent loads. This file is the guide for a person reading the
skill before using it.

## What it does, and why it stops where it stops

The machine is autonomous in the work and deterministic in the state: a ticket is derived from the
goal by one seat, a worker writes inside that ticket's paths, two review seats judge the diff
read-only, a decision seat and its appeal judge the run, and a detection seat looks for the refactor
in what landed. What decides each transition is measured outside the model: the branch and commit the
run was created on, whether the diff is empty, whether every changed file is an allowed path, whether
the patch is text, and whether the goal's check exits zero. A model may close a run `verified` or
`partial`; no model may overrule a guard or close a run `failed`.

Two points stay human, and the skill keeps both visible:

1. **The goal.** The skill never invents the task. It runs the discovery pass that
   [`pablo-goal-discovery`](../../general/pablo-goal-discovery/SKILL.md) owns and uses the `goal.md`
   that pass writes, with its fenced `json projection` block: the area of the repository the goal owns
   and the single command that decides whether the work passed.
2. **The approval.** The skill creates the run and then stops. The approval is granted only on an
   explicit yes, with the name the person gave, and it runs the goal's check on the base commit first:
   a red baseline approves nothing. That gate is the only reason the machine may run unattended
   afterwards, so it is never turned into a formality.

## Where the goal and the record live

- The goal is the `goal.md` the discovery pass writes and reports; the skill uses that path literally.
- The run record is one SQLite file, the store, at an absolute path under `ATELIER_STORE_DIR`, outside
  every repository: the record may not carry a provider or a model identifier, so it cannot live in the
  work being recorded. One store holds one run, and one chain is one store per round; the round that
  follows is a sibling directory named after it, written by the machine.
- The environment names the boundary: the package checkout, the store directory, the providers file,
  the credential store, and one provider and model pair per seat. The skill declares all of them and
  fails loudly when one is missing, rather than guessing a path from the repository it happens to run
  in.

## A run, step by step

```mermaid
flowchart TD
    ask(["the human's task, one sentence"]) --> goal["goal.md, written by the discovery pass"]
    goal --> init["init: run, branch, base commit"]
    init --> gate{"the human approves?"}
    gate -->|"no"| stop(["it stops here, in ticket"])
    gate -->|"yes, with a green baseline"| walk
    walk["advance --from ticket"] --> ph{"phase"}
    ph --> impl["advance --from implementation"]
    impl --> rev["advance --from review"]
    rev --> verd["advance --from verdict"]
    verd --> ref["advance --from refactor"]
    ref -->|"a round followed"| walk
    ref -->|"the round closes"| view["show: the chain, round by round"]
```

1. **The task arrives from the human**, in one sentence, and becomes a goal document through the
   discovery pass.
2. **`init`** creates the run on a clean worktree, the branch and the base commit it is given.
3. **The skill stops** and asks for the approval. `approve-goal` runs the goal's check on the base
   commit and refuses a red one.
4. **The phases are walked one command at a time**, reading the position from `show` before each step
   and reading the exit code after it: `0` advanced or completed with a verified verdict, `1` refused,
   `2` blocked with nothing written. A refusal is reported with its code and its reason, and the cause
   is corrected in the goal or in the repository before the same phase is tried again.
5. **A round that found something to refactor** opens the round that follows it, with the same goal,
   the same approval and the ticket the goal already earned; the skill points at the new store and
   starts again at `ticket`.
6. **The chain view closes the run**: per round, the artifact the decision seat judged, the seal the
   round closed with, and how the round ended (`followed`, `nothing`, `spent` or `refused`).

## What it never does

- It never invents, widens or splits the task, and it never writes the goal itself.
- It never approves. The approval is the human's, named, and bound to the bytes of the goal; a goal
  edited after the approval voids it.
- It never edits the repository under work: the change is written by the implementation phase, inside
  the ticket's paths, and measured by the guards.
- It never writes the artifact a seat was going to answer with, never opens the store to change a row,
  and never moves a store to make the chain read differently.
- It never skips a phase, runs two as one, or re-runs a phase whose advance is on record.
- It never retries a blocked step with different flags: a `2` means something the command needs is
  missing, and the flags are not where it is.
- It never reports a `partial` closure as done. Only `verified` is a passing outcome.
