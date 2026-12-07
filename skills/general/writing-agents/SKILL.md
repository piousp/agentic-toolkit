---
name: writing-agents
description: >
  Use when authoring, reviewing or refurbishing a subagent: what an AGENT.md
  must contain, its frontmatter fields (tools, thinking, maxTurns, timeoutMs,
  prompt mode, inherited context and skills), the prompt body, the output
  contract the caller parses, and when a job needs an agent instead of a skill.
  [DO NOT] trigger for writing a skill (load skill:writing-agent-skills), for
  editing an existing agent's reference files, or for prose that is not an
  agent.
summary: "How to write an AGENT.md: tool whitelist, contract, prompt body, budget."
---

# Writing Agents

An agent is made of a frontmatter, a prompt and a contract. How the sentences
are built is not this skill's job: `skill:writing-agent-skills` holds the rules
on prose, length, keyword weight and retirement, and they apply here unchanged.
This skill covers what an `AGENT.md` must contain that a `SKILL.md` does not.

Three rules override the rest:

- [ALWAYS] design the contract first, then the prompt that produces it.
- [NEVER] give an agent a tool it does not need, or a scope it cannot name.
- [ALWAYS] write the failure case down: the status the caller sees when the job cannot be done.

## 1. Agent or skill

An agent runs as its own process: own prompt, own tool whitelist, own turn
limit, own budget, own context. A skill is text loaded into the context the
caller already has. The cost is paid either way, and the two are not
interchangeable.

Create an agent when at least one holds:

- the job needs fewer tools than the caller has, and the restriction is what keeps it honest;
- the job must not inherit the caller's project instructions or skills;
- the job is long, or its intermediate output would flood the caller's context;
- the job inspects what the caller produced, and independence is the point.

Create a skill when the caller already has the tools and the context, and only
the instructions are missing. [NEVER] wrap a skill in an agent to make it
stronger: two artifacts, one rule, and the rule drifts apart.

## 2. Deriving from a skill

A skill promoted into an agent keeps its rules and gains a process, a
whitelist and a contract. Promotion is not a copy:

- [MUST] keep the skill installable: an agent never replaces it, and the skill stays the artifact the caller loads.
- [NEVER] duplicate the rules in both places. The agent cites the skill by name when the harness loads skills, and carries the rules it needs when it does not. Pick one, and say which in the body.
- An agent that depends on a skill states it in its `description`, because the caller is the one who has to install both.

## 3. Structure

```text
agents/<category>/<name>/
  AGENT.md
  references/     optional: material the agent reads
  scripts/        optional: commands the agent runs
  tests/          optional: fixtures proving the agent behaves
```

- `name` in the frontmatter equals the directory name; the category lives in the path and nothing routes on it.
- The category is navigation for a reader. A harness discovers agents one level deep, so the directory is flattened at install time, and nothing in the prompt may depend on its path.
- Every path inside the agent is relative to its own directory.

## 4. Frontmatter

Required: `name`, `description`. Everything else is the harness's, and follows
the harness the agent is written for.

- `tools`: a closed whitelist. Absent, the agent inherits everything the caller has, which is rarely what was meant. Name the tools the job needs and leave the rest out; a prompt never grants a tool the frontmatter excludes, and no lens or caller template may add one.
- `disallowedTools`: for a harness where subtraction is the only form available.
- `systemPromptMode`: `replace` when the agent must not carry the caller's instructions, `append` when it extends them. [ALWAYS] state the choice when it is not obvious, because it decides what the rest of the prompt may assume.
- `inheritProjectContext`, `inheritSkills`: inherited from the caller unless declared, which is the `true` of the reference harness. `inheritProjectContext: false` under `systemPromptMode: replace` is what leaves the prompt resolving no term outside itself, so no rule may live in repository documentation. Declaring `inheritSkills: false` is a narrowing and not the default, and in the reference harness it also drops a per-call `skills` filter: declare it only when the agent takes no lens and reads no skill.
- `thinking`, `timeoutMs`: budget, not hope. Set them from the worst legitimate job, and raise them rather than teach the agent to work around a cut. A run truncated by a timeout returns a partial report that reads complete.
- `maxTurns`: left out unless the job itself can loop, and never read as a budget. In the reference harness an exhausted turn limit settles the run as an error and discards its output, so a number taken from the worst legitimate job is a number that job is then not allowed to reach; `timeoutMs` is the wall a long job needs.
- `skills`: only skills published alongside the agent, each one visible in the `description`.
- [NEVER] commit a `model:` value that ties the agent to one account or provider. A model id belongs to an account and a budget, not to an artifact; document the reasoning level the agent expects in the body instead.
- [MUST] quote or fold any value that carries `": "`. `summary: How to write an AGENT.md: tools` parses as a nested mapping and the file never loads, silently: the agent is absent from the session and the only trace is a load warning. `skill:writing-agent-skills` holds the rest of the YAML rules.

The `description` does two jobs: it routes the dispatch and it is the only
qualification the caller sees. Say what the agent takes in, what it returns,
what it refuses, and name the lane it does not cover.

## 5. The prompt body

- Second person, imperative. The agent is addressed, not described.
- [MUST] state what the agent must not do, not only what it does. A prompt that lists only duties leaves the adjacent ones available.
- Name the lane boundary over what the agent hands off, not only over what it owns.
- Put the process in the body when order matters, and behind a script when the order is fragile enough to need one.
- When the agent accepts a caller lens or template, define the fail-closed path: no lens, an unreadable lens, or a lens that contradicts the whitelist ends the run with a named status. A lens may narrow scope; it never widens it, and it never grants a tool.
- No machine names, absolute paths, account ids or project-specific detail. An agent that only works on the machine it was written on is not an artifact.

Give the level of freedom the job needs. Constraints beat procedures:

- {BAD} "Step 1: open the config. Step 2: find the port. Step 3: write it back."
- {GOOD} "Report every port the config declares, with its file and line."

## 6. The contract

The report shape is the agent's interface. A caller parses it, so it is
literal, and it answers four questions:

1. What came in, in one line.
2. What the agent did, as steps or findings.
3. Which claims are verified and which are inferred.
4. Which terminal status applies.

Name the statuses and give them disjoint meanings. A three-status set covers
most jobs:

- `COMPLETED`: the job was done, and the output is what the contract promised.
- `PARTIAL`: what was done and what was not, both stated.
- `BLOCKED`: why, and what the caller must supply or change.

Two rules keep the contract honest:

- [NEVER] let a status be inferred by the caller. The agent prints it.
- [ALWAYS] use the same headings every run when a parser reads them, verbatim, and say so in the prompt. A heading that varies is a heading a parser misses.

A template that a caller can rely on beats a description of the output:

```markdown
## <Report name>

**Input:** <one line>

**What I did:**
1. <step>

**Verified:** <evidence> | **Not verified:** <what was inferred>

**Status:** COMPLETED | PARTIAL | BLOCKED
```

## 7. Keeping or retiring an agent

Retire an agent when another lane already covers its work, when the capability
is better served as a skill the caller loads, or when its description no longer
routes. Retirement removes the directory and cleans the references other
artifacts make to it. [NEVER] leave a stub directory with a note in it.

## 8. Checklist before delivering

- `name` equals the directory name, and the description routes and states the dependency if there is one.
- `tools` is a closed list, no `model:` value ties the agent to one account, and the budget fields are set from the job.
- What the agent must not do is written down, and the lane boundary with the neighbouring agent is named.
- The contract names its statuses, and its headings are literal where a parser reads them.
- Every term the prompt uses is defined inside the agent, since the context it inherits is not there.
- If the repository has its own checks, run them; if it keeps an index or a changelog, update them in the same commit as the agent.
- The frontmatter parses with a real YAML parser. A repository check that reads the block with a regex will pass over `": "` inside a plain scalar, and the agent still does not load.
