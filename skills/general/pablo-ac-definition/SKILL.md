---
name: pablo-ac-definition
description: >
  Use when a ticket, an issue, a ticket URL or a pasted note must become
  observable acceptance criteria before work starts. Runs the numbered-round
  interview: one question per gap, each with its Option rows and a bold
  Recommendation, closing on an empty frontier and writing the definition of
  done after the user confirms. Works on a ticket from any tracker and writes
  nothing to a tracker or a repository. Invocable as
  `/skill:pablo-ac-definition`. Needs `skill:find-pi-session` to resolve where
  the criteria document goes, so install both. [DO NOT] trigger when the ticket
  already carries observable acceptance criteria, to find the goal of a run, or
  to write to a tracker.
summary: Defines the acceptance criteria of a ticket in numbered rounds.
---

# pablo-ac-definition

Define the acceptance criteria of one ticket: the observable outcomes that
constitute its definition of done. Coordinator-only: no subagent cast beyond
fact-lookup scouts.

## Session working directory

The criteria document, `criteria.md`, lands in the current pi session's
artifact directory. Resolve it once at the start of the pass, with the script
that `skill:find-pi-session` owns:

```bash
python3 <find-pi-session-dir>/scripts/find_pi_session.py --create
```

Use the printed path literally wherever `<session-dir>` appears below; shell
variables do not survive across tool calls. Exit `2` means the session is
unknown: report it and stop. Without `skill:find-pi-session`, this skill cannot
write its artifact.

## Entry conditions

- The entry is a ticket text: an issue, a ticket from any tracker, a URL, pasted text or a note.
- Check `<session-dir>/criteria.md` before Step 0. An existing criteria document takes precedence over explicit invocation: [DO NOT] interview again; report its path and stop.
- Otherwise the user named `pablo-ac-definition` in their message, or the task matches this description. That message is the entry confirmation: the first round launches after Step 0 with no extra confirmation.
- The coordinator names the artifact in the same turn it opens the pass: `<session-dir>/criteria.md`, written after the user confirms.

## Step 0: quick scan (pre-round)

Before the first round, a fast context scan only; no spec or full
investigation. Read the ticket text and open the obvious files it names.
Identify what makes the ticket weak:

- Outcomes stated as activities instead of observable results.
- Ambiguous terms (names, paths, counts that could mean two things).
- Missing boundaries (what the change leaves out, which system it touches).

The scan feeds the first round's frontier; it does not answer anything.

## The grilling loop

The coordinator maintains a working **gap tree** in scratch context: every gap
branches into the gaps that hang off it. [NEVER] persist the tree itself; only
the confirmed criteria document is written.

**Rounds.** The **frontier** is every gap whose prerequisites are already
settled. [ALWAYS] ask the whole frontier in one round: numbered questions, a
recommended answer for each, then wait. [NEVER] ask one question at a time,
[NEVER] ask a question whose prerequisite is unsettled.

**Frontier filtering (ask vs. assume).** Only gaps that change the definition
of done (which outcomes count, what a term means, where a boundary runs) enter
the round. If the ticket states no observable outcome, [ALWAYS] ask what done
means in the first round. Low-impact gaps (naming, format, defaults, ordering)
are assumed and flagged as explicit assumptions in the synthesis.

**No progress.** If the frontier did not shrink, state that in the next header
and propose closing the remainder with recommendations flagged as assumptions.

**Recommended answers.** [ALWAYS] give a recommendation for every question:
the user should be able to answer "recommended" for the whole round. [NEVER]
ask open-ended questions without one.

## Round format

Ask the whole frontier in one round, as Markdown headings:

```markdown
### 🧭 Round 1: frontier

#### ❓ Q1: What the export counts as done

- 🔹 **Option A:** the export writes one file per run and exits 0.
- 🔹 **Option B:** A plus a receipt line per written file.
- ✅ **Recommendation:** A, because the ticket asks for the export only.
- 💡 **Fact:** the index script writes one file per run.

#### ❓ Q2: Where the criteria are written

- 🔹 **Option A:** `<session-dir>/criteria.md`.
- ✅ **Recommendation:** A, because the skill names one artifact.
- 💡 **Fact:** the session script prints the artifact directory and creates it.
```

- [ALWAYS] one `####` heading per question, numbered `Q<N>` continuously across rounds.
- [ALWAYS] keep options, recommendation and facts inside the question they belong to. A fact that answers a file or environment question goes there, marked 💡, with its source.
- [ALWAYS] write the recommendation in bold, on its own line; [NEVER] bury it at the end of an option.
- [ALWAYS] add a `💡 **Fact:**` row to the question an environment fact settles, and none where there is no such fact.
- [NEVER] use a heading level deeper than `####`: it stops reading as a heading in the terminal.
- [ALWAYS] write rounds in the language the user writes in; the example above shows structure, not language.
- Close the last round with the line `🧭 Frontier: empty`.

## Fact lookups via subagent

After Step 0, a frontier question that needs an environment fact (filesystem,
tools, docs, web) is [NEVER] asked of the user, even for a single-file read;
the user is asked only **what counts as done**. [ALWAYS] dispatch `scout` or
`web-scout` and treat the running exploration as an **unsettled prerequisite**:
only downstream questions wait; the rest proceed.

## Exit criteria

- When the frontier is empty, close the last round with `🧭 Frontier: empty`, present the synthesis, and wait for explicit user confirmation.
- On rejection, add the correction to the frontier and resume rounds. [NEVER] write the criteria document before confirmation.
- On confirmation, write `<session-dir>/criteria.md` using the contract below, then report.

## The criteria document

The criteria are plain text at `<session-dir>/criteria.md`, one observable row
per criterion, written by the coordinator after the user confirms:

```markdown
# Acceptance criteria
Ticket: <the issue reference, the URL, or the first line of the note>
- [ ] <observable outcome>; verify: <how to observe it>
```

- [ALWAYS] one line per criterion, unchecked, stated as an outcome and never as an activity, an implementation detail or a test name.
- [ALWAYS] keep the `Ticket:` line to one line, naming the entry the criteria belong to.
- [NEVER] write a document with no criterion.
- The user carries the rows back into the tracker; this skill writes nothing there.

## Out of scope

- The goal: the goal document has one writer, the goal stage of `pablo-atelier`.
- `areaScope`, `forbiddenPaths`, `check`, atelier vocabulary and the `atelier-goal` block.
- Tracker writes: the skill runs no `gh` call, makes no tracker call, and reads no ticket from a tracker.
- Implementing the ticket or editing a repository file.

## Reporting

- The pre-confirmation synthesis covers the ticket, the criteria settled, the assumptions, and the path the criteria will take. [NEVER] a bare "done, continue". Trivial ticket: collapse the synthesis to one line.
- After writing, report the path alone, without repeating the synthesis.
- The rows are the user's to carry back; this skill writes nothing to a tracker.

## Anti-patterns

- Running the quick scan as a full investigation.
- Asking the user for a fact an environment lookup settles.
- Sending a round whose question carries no recommendation.
- Writing the criteria document before the user confirms it.

## Critical

**[NEVER]** write the criteria document before the user confirms it.
**[NEVER]** run `gh`, write to a tracker or edit a repository file.
**[NEVER]** answer the definition of done by deriving the goal of a run.
