# Migrating the atelier-master role to pi-durable

## What was verified

- `pi-durable` 1.5.2 (pinned by the discarded prototype in `atelier/node_modules`) can host the
  coordinator role itself: a durable conversation with a per-conversation agent (model, thinking,
  extensions, tools, `cwd`, `maxTurns`), the built-in `bash`/`read`/`write`/`edit` tools, system
  prompt sections and `beforeTool` hooks, `reset(handoff)`, `compact()`, `resume()` across
  restarts, idempotent submissions by `requestId`, own documents, tasks and child tasks.
- Everything below the coordinator stays untouched: the five Python scripts (stdlib only), the
  two-pass decision seat with its `SYSTEMONE_*` HTTP call and thresholds, `pr-body`, the
  publication operations and the sealed staging tree.
- The eight agents (`code-planner`, `code-implementer`, `code-reviewer`, `code-qa`,
  `tests-reviewer`, `refactor-planner`, `analyst`, `scout`) stay as pi-simple-agents agent files,
  dispatched the way they are today.

## What the migration needs

- A dispatch bridge: the coordinator would no longer be a pi session, so `subagent` has to become
  a durable tool that launches one headless pi session per dispatch (`pi -p` / `--mode json`;
  pi-simple-agents works in every host mode) and returns the result. pi-durable's own subagent
  pattern runs children inside the harness and would change the agents, so it is ruled out.
- The launcher callback (`subagent_callback`, ten-minute timeout, four cases) has no cross-process
  equivalent; either a launcher conversation inside the same harness replaces it, or the role's
  existing fallback (apply the declared rule and report the question unanswered) becomes the only
  path.
- The run authority moves carrier: today the launcher delivers the authority bullets in the
  dispatch text; under pi-durable they must live in `beforeTool` hooks or in the coordinator's
  system prompt sections, not both.
- `<artifacts-dir>` is resolved beside the pi session today (`find-pi-session`); a fixed atelier
  artifacts root replaces it, keeping the `<run-dir>` layout and staging unchanged.

## Risks

- pi-durable is experimental; the pinned 1.5.2 already differs from the online "latest"
  documentation, and the API can change without notice.
- The dispatch bridge is the single point of failure: replay across processes, cancellation of a
  running headless pi session and the callback are all outside pi-durable's documented contract.
- Two runtimes mean two persistence schemes and two usage reports; the launcher's subagent spend
  aggregation does not see the durable coordinator.
- The repository gains its first TypeScript/Node surface (node >= 22.19); the prototype left only
  an orphaned `node_modules` and lockfile behind.

## Minimal path if pursued

Pin the version, prototype the dispatch bridge against one offline check-only run in a scratch
repository, redefine the artifacts root, then take the operations path. Nothing is implemented in
this item.
