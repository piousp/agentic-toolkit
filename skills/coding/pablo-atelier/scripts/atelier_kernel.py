#!/usr/bin/env python3
"""The closed kernel of the atelier: vocabulary, artifact shapes and parsers.

The kernel logic is pure: no clock, no file system, no network. A caller hands in
text and reads a closed result: the value it accepted, or one code of the
vocabulary plus the prose of the defect. Git and the ticket check are boundaries,
so they arrive as injected runners; only the production runners at the end of
this module touch a process.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import (
    Any,
    Callable,
    Dict,
    Generic,
    List,
    Mapping,
    Optional,
    Protocol,
    Sequence,
    Tuple,
    TypeVar,
    Union,
)

T = TypeVar("T")

DOMAIN_REJECTION_CODES: Tuple[str, ...] = (
    "ATTEMPT_BUDGET_EXHAUSTED",
    "BASELINE_FAILED",
    "CERTIFICATE_INVALID",
    "CERTIFICATE_MISMATCH",
    "CERTIFICATE_MISSING",
    "CHECK_DISAGREEMENT",
    "CHECK_FAILED",
    "CHECK_TIMEOUT",
    "CONFIRMATION_DENIED",
    "DECISION_INVALID",
    "DECISION_PENDING",
    "DIFF_INVALID",
    "DIFF_OUTSIDE_PATHS",
    "EMPTY_DIFF",
    "EVIDENCE_INVALID",
    "EVIDENCE_TOO_LARGE",
    "FRAGMENT_REMAINS",
    "GOAL_INVALID",
    "HUMAN_APPROVAL_REQUIRED",
    "INVALID_TRANSITION",
    "MODEL_OUTPUT_INVALID",
    "MODEL_UNAVAILABLE",
    "OBJECTIVE_RECHECK_FAILED",
    "REVIEW_BLOCKED",
    "RUN_COMPLETED",
    "SCHEMA_UNSUPPORTED",
    "STEP_OVERLAP",
    "TICKET_INVALID",
    "TICKET_OUTSIDE_GOAL",
    "TOOL_ENV_MISSING",
    "TOOL_REFUSED",
    "WORKSPACE_MISMATCH",
)

PROTOCOL_ERROR_CODES: Tuple[str, ...] = (
    "RUN_BUSY",
    "REQUEST_ID_CONFLICT",
    "REVISION_CONFLICT",
    "STAGING_PATH_MISMATCH",
    "STORE_INCONSISTENT",
)

TICKET_MAX_BYTES: int = 64 * 1024

GOAL_MAX_BYTES: int = 128 * 1024

GOAL_BLOCK_INFO: str = "atelier-goal"

GOAL_SC_ID = re.compile(r"^SC-([1-9][0-9]*)$")

DIFF_MAX_BYTES: int = 256 * 1024

BINARY_FILE_MAX_BYTES: int = 1024 * 1024

BINARY_TOTAL_MAX_BYTES: int = 4 * 1024 * 1024

BINARY_MARKERS: Tuple[str, ...] = ("Binary files ", "GIT binary patch")

BINARY_BYTE: str = "\x00"

BIN_STAT_ROW = re.compile(r"\|\s+Bin\s+[0-9]+ -> (?P<size>[0-9]+) bytes")

CHECK_STREAM_MAX_BYTES: int = 1024 * 1024

JUDGE_OUTPUT_MAX_BYTES: int = 64 * 1024

CHECK_KEYS: Tuple[str, ...] = ("argv", "cwd", "timeoutMs")

RUN_REQUEST_KEYS: Tuple[str, ...] = (
    "schemaVersion",
    "runId",
    "approvedPlan",
    "steps",
    "workspaces",
    "planQuestions",
    "operations",
    "resolvedFindings",
)
RESOLUTION_KEYS: Tuple[str, ...] = ("round", "repo", "id")
REVIEW_TARGET_KEYS: Tuple[str, ...] = (
    "repo",
    "base",
    "rangeBase",
    "head",
    "objective",
    "outDir",
    "workDir",
    "itemsSha256",
    "verdict",
    "counts",
    "gate",
)
APPROVED_PLAN_KEYS: Tuple[str, ...] = ("sha256", "goalSha256")
STEP_KEYS: Tuple[str, ...] = ("repo", "allowedPaths", "contextPaths")
TICKET_KEYS: Tuple[str, ...] = ("allowedPaths", "contextPaths", "check")
WORKSPACE_KEYS: Tuple[str, ...] = ("repo", "branch", "baseCommit")
GOAL_KEYS: Tuple[str, ...] = (
    "areaScope",
    "forbiddenPaths",
    "check",
    "checks",
    "finalCheck",
    "finalChecks",
    "successCriteria",
)
GOAL_CRITERION_KEYS: Tuple[str, ...] = ("id", "observation")
CERTIFICATE_STATEMENT_TYPE: str = "https://in-toto.io/Statement/v1"
CERTIFICATE_PREDICATE_TYPE: str = "pablo-tdd-certificate/v1"
CERTIFICATE_KEYS: Tuple[str, ...] = ("_type", "predicate", "predicateType", "subject")
CERTIFICATE_SUBJECT_KEYS: Tuple[str, ...] = ("digest", "name")
CERTIFICATE_DIGEST_KEYS: Tuple[str, ...] = ("sha256",)
CERTIFICATE_PREDICATE_KEYS: Tuple[str, ...] = (
    "baseCommit",
    "command",
    "cwd",
    "green",
    "red",
    "testFile",
    "testId",
)

SCHEMA_VERSION: int = 4


def is_safe_repository_path(path: str) -> bool:
    """Return whether a path stays inside the repository and out of the git internals."""
    if path == "" or path.startswith("/") or "\\" in path:
        return False
    if len(path) > 1 and path[1] == ":":
        return False
    segments = path.split("/")
    return ".." not in segments and ".git" not in segments


@dataclass(frozen=True)
class Pass(Generic[T]):
    """The value a parser accepted."""

    value: T


@dataclass(frozen=True)
class Failure:
    """A refused artifact: one code of the vocabulary and the prose of the defect."""

    code: str
    detail: str


@dataclass(frozen=True)
class TicketCheck:
    """The check a ticket names: its argv, the repository root it runs from and its limit."""

    argv: Tuple[str, ...]
    cwd: str
    timeoutMs: int


def _unknown_fields(record: Mapping[str, Any], allowed: Tuple[str, ...]) -> Tuple[str, ...]:
    """Return the keys of a document the closed schema does not know."""
    return tuple(key for key in record if key not in allowed)


def _is_record(value: Any) -> bool:
    """Return whether a JSON value is a document."""
    return isinstance(value, dict)


def _text_tuple(value: Any) -> Optional[Tuple[str, ...]]:
    """Return an array of strings as a tuple, or None when it is not one."""
    if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
        return None
    return tuple(value)


def _read_check(document: Any, label: str, details: List[str]) -> Optional[TicketCheck]:
    """Return the check a document declares, recording every defect it found."""
    if not _is_record(document):
        details.append(label + " must be a JSON object")
        return None
    for key in _unknown_fields(document, CHECK_KEYS):
        details.append(label + " carries the unknown field: " + key)
    argv = _text_tuple(document.get("argv"))
    if argv == ():
        argv = None
    if argv is None:
        details.append(label + ".argv must be a non-empty array of strings")
    if document.get("cwd") != ".":
        details.append(label + ".cwd must be \".\", got " + repr(document.get("cwd")))
    timeout = document.get("timeoutMs")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        timeout = None
        details.append(label + ".timeoutMs must be a positive integer")
    if argv is None or timeout is None:
        return None
    return TicketCheck(argv, ".", timeout)


def parse_ticket_check(raw: str) -> Pass[TicketCheck] | Failure:
    """Return the check a document declares, or the rejection that refuses it."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return Failure("TICKET_INVALID", "the check is not valid JSON")
    if not _is_record(parsed):
        return Failure("TICKET_INVALID", "the check is not a JSON object")
    details: List[str] = []
    check = _read_check(parsed, "check", details)
    if check is None or details:
        return Failure("TICKET_INVALID", "; ".join(details))
    return Pass(check)


@dataclass(frozen=True)
class Ticket:
    """The step ticket: what it may touch and the check that proves it."""

    allowedPaths: Tuple[str, ...]
    contextPaths: Tuple[str, ...]
    check: TicketCheck


@dataclass(frozen=True)
class ApprovedPlan:
    """The plan a run is approved on, bound to the goal it was written for."""

    sha256: str
    goalSha256: str


@dataclass(frozen=True)
class ApprovedStep:
    """One step the approved plan derives, with the dispatch and the seam it was approved with."""

    number: int
    repo: str
    action: str
    dispatch: str
    seam: str
    covers: str
    dependsOn: Tuple[int, ...]
    verify: str
    ticket: Ticket

    def document(self) -> Mapping[str, Any]:
        """Return the step as the document the step line of the approved plan derives."""
        return derived_step_document(
            number=self.number,
            repo=self.repo,
            action=self.action,
            dispatch=self.dispatch,
            seam=self.seam,
            dependsOn=self.dependsOn,
            verify=self.verify,
            covers=self.covers,
            ticket=self.ticket,
        )


@dataclass(frozen=True)
class Workspace:
    """The repository, branch and commit the run was approved on."""

    repo: str
    branch: str
    baseCommit: str


@dataclass(frozen=True)
class RepoIdentity:
    """The repository and branch the caller measured, against which a request is read."""

    repo: str
    branch: str


@dataclass(frozen=True)
class FindingIdentity:
    """The finding one repair resolves: the round, the repository and the id it carried there."""

    round: int
    repo: str
    id: str


def finding_identity(round_number: int, repository: str, identifier: str) -> str:
    """Return the identity one finding carries across the kernel and the machine: r<round>:<repo>:<id>."""
    return "r" + str(round_number) + ":" + repository + ":" + identifier


def _review_target_row(row: Any) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return one sealed row of review targets, or the rejection that refuses its shape."""
    if not isinstance(row, Mapping):
        return Failure("STORE_INCONSISTENT", "the sealed review target is not a JSON object")
    unknown = _unknown_fields(row, REVIEW_TARGET_KEYS)
    if unknown:
        return Failure(
            "STORE_INCONSISTENT", "the sealed review target carries the unknown field: " + unknown[0]
        )
    for key in REVIEW_TARGET_KEYS:
        if key not in row:
            return Failure(
                "STORE_INCONSISTENT", "the sealed review target is missing the field: " + key
            )
    name = row.get("repo")
    if not isinstance(name, str) or name == "":
        return Failure("STORE_INCONSISTENT", "the sealed review target names no repo")
    return Pass(row)


def review_targets(
    document: Mapping[str, Any]
) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return the sealed review of a run as one row per repository: its targets, or its own fields."""
    review = document.get("review")
    if not isinstance(review, Mapping):
        return Failure("STORE_INCONSISTENT", "the run carries no sealed review")
    rows = review.get("targets")
    if isinstance(rows, list):
        if rows == []:
            return Failure("STORE_INCONSISTENT", "the sealed review names no target")
        read: List[Mapping[str, Any]] = []
        for row in rows:
            parsed = _review_target_row(row)
            if isinstance(parsed, Failure):
                return parsed
            read.append(parsed.value)
        return Pass(tuple(read))
    found = repositories(document)
    if len(found) != 1:
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review of "
            + str(len(found))
            + " repositories is missing the field: targets",
        )
    single: Dict[str, Any] = {"repo": str(found[0].get("name"))}
    for key in REVIEW_TARGET_KEYS[1:]:
        if key not in review:
            return Failure("STORE_INCONSISTENT", "the sealed review is missing the field: " + key)
        single[key] = review[key]
    return Pass((single,))


def repositories(document: Mapping[str, Any]) -> Tuple[Mapping[str, Any], ...]:
    """Return the repositories the run document seals, in the order it declared them."""
    repos = document.get("repos")
    if not isinstance(repos, list):
        return ()
    return tuple(repo for repo in repos if isinstance(repo, Mapping))


def repository_named(
    document: Mapping[str, Any], name: str
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the sealed repository one name selects, or the rejection of a run that carries none."""
    for repo in repositories(document):
        if repo.get("name") == name:
            return Pass(repo)
    return Failure("STORE_INCONSISTENT", "the run declares no repository named " + name)


def workspace_of(
    document: Mapping[str, Any], name: str
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the sealed workspace of one repository name, or the rejection of a run that carries none."""
    workspaces = document.get("workspaces")
    if isinstance(workspaces, list):
        for workspace in workspaces:
            if isinstance(workspace, Mapping) and workspace.get("repo") == name:
                return Pass(workspace)
    return Failure("STORE_INCONSISTENT", "the run declares no workspace for repository " + name)


def one_declared_repository(
    document: Mapping[str, Any]
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the sealed repository of a run of one, and refuse a run of none or several."""
    found = repositories(document)
    if len(found) != 1:
        return Failure(
            "STORE_INCONSISTENT",
            "the run declares " + str(len(found)) + " repositories and this command reads one",
        )
    return Pass(found[0])


@dataclass(frozen=True)
class RunRequest:
    """The artifact that opens one run."""

    schemaVersion: int
    runId: str
    approvedPlan: ApprovedPlan
    steps: Tuple[ApprovedStep, ...]
    workspaces: Tuple[Workspace, ...]
    planQuestions: Tuple[str, ...]
    operations: Tuple[Mapping[str, Any], ...]
    resolvedFindings: Tuple[FindingIdentity, ...]


def _read_non_empty_string(
    document: Mapping[str, Any], key: str, label: str, details: List[str]
) -> Optional[str]:
    """Return the non-empty string a document carries under a key."""
    value = document.get(key)
    if not isinstance(value, str) or value == "":
        details.append(label + "." + key + " must be a non-empty string")
        return None
    return value


def _read_paths(
    document: Mapping[str, Any],
    key: str,
    label: str,
    details: List[str],
    allow_empty: bool,
) -> Optional[Tuple[str, ...]]:
    """Return the repository paths a document carries under a key."""
    paths = _text_tuple(document.get(key))
    if paths is None:
        details.append(label + "." + key + " must be an array of strings")
        return None
    if paths == () and not allow_empty:
        details.append(label + "." + key + " must not be empty")
    if len(set(paths)) != len(paths):
        details.append(label + "." + key + " must not repeat a path")
    for path in paths:
        if not is_safe_repository_path(path):
            details.append(label + "." + key + " escapes the repository: " + path)
    return paths


@dataclass(frozen=True)
class GoalSuccessCriterion:
    """One success criterion of the goal: the id a plan covers and the observation it takes."""

    id: str
    observation: str


@dataclass(frozen=True)
class GoalChecks:
    """The checks a goal declares: the universal one and the row of every repository it names."""

    universal: Optional[TicketCheck]
    rows: Tuple[Tuple[str, TicketCheck], ...]

    def of(self, repository: str) -> Optional[TicketCheck]:
        """Return the check that governs one repository: its own row wins over the universal one."""
        for name, check in self.rows:
            if name == repository:
                return check
        return self.universal


@dataclass(frozen=True)
class GoalProjection:
    """The goal document as closed types: the area it grants, what it forbids and its criteria."""

    areaScope: Tuple[str, ...]
    forbiddenPaths: Tuple[str, ...]
    checks: GoalChecks
    successCriteria: Tuple[GoalSuccessCriterion, ...]
    finalChecks: GoalChecks


def _goal_fences(raw: str) -> Optional[Tuple[Tuple[Tuple[str, str], ...], str]]:
    """Return the fenced blocks of a goal document and the prose outside them.

    None is the document whose last fence is never closed.
    """
    blocks: List[Tuple[str, str]] = []
    prose: List[str] = []
    info: Optional[str] = None
    body: List[str] = []
    for line in raw.splitlines():
        if line.strip().startswith("```"):
            if info is None:
                info = line.strip()[3:].strip()
            else:
                blocks.append((info, "\n".join(body)))
                info = None
            body = []
            continue
        if info is None:
            prose.append(line)
        else:
            body.append(line)
    if info is not None:
        return None
    return tuple(blocks), "\n".join(prose)


def _goal_block(raw: str) -> Union[Mapping[str, Any], Failure]:
    """Return the object one goal document declares in its atelier-goal block."""
    ceiling = enforce_evidence_ceiling(raw, GOAL_MAX_BYTES)
    if isinstance(ceiling, Failure):
        return Failure("GOAL_INVALID", "the goal is over GOAL_MAX_BYTES: " + ceiling.detail)
    fences = _goal_fences(raw)
    if fences is None:
        return Failure("GOAL_INVALID", "the goal carries an unterminated fenced block")
    blocks, prose = fences
    goal_blocks = tuple(body for info, body in blocks if info == GOAL_BLOCK_INFO)
    if goal_blocks == ():
        return Failure("GOAL_INVALID", "the goal carries no atelier-goal fenced block")
    if len(goal_blocks) > 1:
        return Failure("GOAL_INVALID", "the goal carries more than one atelier-goal fenced block")
    if prose.strip() == "":
        return Failure("GOAL_INVALID", "the goal carries no prose outside the atelier-goal block")
    try:
        parsed = json.loads(goal_blocks[0])
    except json.JSONDecodeError:
        return Failure("GOAL_INVALID", "the atelier-goal block is not valid JSON")
    if not _is_record(parsed):
        return Failure("GOAL_INVALID", "the atelier-goal block must be a JSON object")
    return parsed


def _read_goal_criteria(value: Any, details: List[str]) -> Tuple[GoalSuccessCriterion, ...]:
    """Return the success criteria a goal declares, recording every defect it found."""
    if not isinstance(value, list):
        details.append("the goal.successCriteria must be an array of JSON objects")
        return ()
    if value == []:
        details.append("the goal.successCriteria must not be empty")
        return ()
    criteria: List[GoalSuccessCriterion] = []
    for index, row in enumerate(value, start=1):
        label = "the goal.successCriteria[" + str(index) + "]"
        if not _is_record(row):
            details.append(label + " must be a JSON object")
            continue
        for key in _unknown_fields(row, GOAL_CRITERION_KEYS):
            details.append(label + " carries the unknown field: " + key)
        identifier = _read_non_empty_string(row, "id", label, details)
        observation = _read_non_empty_string(row, "observation", label, details)
        if identifier is None or observation is None:
            continue
        match = GOAL_SC_ID.match(identifier)
        if match is None or int(match.group(1)) != index:
            details.append(label + ".id must be SC-" + str(index) + ", got " + identifier)
            continue
        criteria.append(GoalSuccessCriterion(identifier, observation))
    return tuple(criteria)


def _read_goal_checks(
    block: Mapping[str, Any],
    details: List[str],
    universal_key: str = "check",
    rows_key: str = "checks",
) -> GoalChecks:
    """Return the checks a goal declares under one key pair: the universal one and one row per repository."""
    universal = None
    if universal_key in block:
        universal = _read_check(block.get(universal_key), "the goal." + universal_key, details)
    rows: List[Tuple[str, TicketCheck]] = []
    if rows_key in block:
        declared = block.get(rows_key)
        if not _is_record(declared):
            details.append("the goal." + rows_key + " must be a JSON object")
        else:
            for name, row in declared.items():
                if not is_safe_repository_path(name) or "/" in name:
                    details.append(
                        "the goal." + rows_key + " key must be a repository name, got " + name
                    )
                    continue
                check = _read_check(row, "the goal." + rows_key + "[" + name + "]", details)
                if check is not None:
                    rows.append((name, check))
    return GoalChecks(universal, tuple(rows))


def parse_goal(raw: str) -> Pass[GoalProjection] | Failure:
    """Return the projection a goal document declares, or the rejection that refuses it."""
    block = _goal_block(raw)
    if isinstance(block, Failure):
        return block
    details: List[str] = []
    for key in _unknown_fields(block, GOAL_KEYS):
        details.append("the atelier-goal block carries the unknown field: " + key)
    area_scope = _read_paths(block, "areaScope", "the goal", details, allow_empty=False)
    forbidden_paths = _read_paths(block, "forbiddenPaths", "the goal", details, allow_empty=True)
    check_defects = len(details)
    checks = _read_goal_checks(block, details)
    if checks.universal is None and not checks.rows and len(details) == check_defects:
        details.append("the goal declares neither check nor checks")
    final_checks = _read_goal_checks(block, details, "finalCheck", "finalChecks")
    criteria = _read_goal_criteria(block.get("successCriteria"), details)
    if details:
        return Failure("GOAL_INVALID", "; ".join(details))
    return Pass(GoalProjection(area_scope, forbidden_paths, checks, criteria, final_checks))


def goal_check(goal: GoalProjection, repository: str) -> Union[Pass[TicketCheck], Failure]:
    """Return the check that governs one repository, or the rejection of a goal that names none."""
    check = goal.checks.of(repository)
    if check is None:
        return Failure("GOAL_INVALID", "the goal names no check for repository " + repository)
    return Pass(check)


def goal_final_check(
    goal: GoalProjection, repository: str
) -> Union[Pass[TicketCheck], Failure]:
    """Return the final check of one repository, which falls back to its effective step check."""
    check = goal.finalChecks.of(repository)
    if check is not None:
        return Pass(check)
    return goal_check(goal, repository)


def _declared_check_rows(
    goal: GoalProjection,
    declared: Sequence[str],
    resolve: Callable[[GoalProjection, str], Union[Pass[TicketCheck], Failure]],
) -> Union[Pass[Tuple[Tuple[str, TicketCheck], ...]], Failure]:
    """Return the check every declared repository resolves to, or the rejection of the one without one."""
    rows: List[Tuple[str, TicketCheck]] = []
    for repository in declared:
        resolved = resolve(goal, repository)
        if isinstance(resolved, Failure):
            return resolved
        rows.append((repository, resolved.value))
    return Pass(tuple(rows))


def declared_checks(
    goal: GoalProjection, declared: Sequence[str]
) -> Union[Pass[Tuple[Tuple[str, TicketCheck], ...]], Failure]:
    """Return the effective check of every declared repository, or the rejection of the one without one."""
    return _declared_check_rows(goal, declared, goal_check)


def declared_final_checks(
    goal: GoalProjection, declared: Sequence[str]
) -> Union[Pass[Tuple[Tuple[str, TicketCheck], ...]], Failure]:
    """Return the final check of every declared repository, falling back to its effective step check."""
    return _declared_check_rows(goal, declared, goal_final_check)


PLAN_STEPS_BLOCK_INFO: str = "atelier-steps"

AGENT_ROLES: Tuple[str, ...] = ("code-implementer", "worker")

STEP_AGENT_DEFAULT: str = "code-implementer"

PLAN_STEP_LINE = re.compile(
    r"^(?P<number>[1-9][0-9]*)\. (?P<action>.+?)"
    r" \u2014 where: (?P<where>.+?)"
    r" \u2014 covers: (?P<covers>\S+)"
    r" \u2014 depends on: (?P<depends>none|[0-9]+(?:,[0-9]+)*)"
    r" \u2014 seam: (?P<seam>.+?)"
    r" \u2014 tests: (?P<tests>none|[A-Za-z0-9_-]+(?:,[A-Za-z0-9_-]+)*)"
    r"(?: \u2014 fragment: (?P<fragment>\S+))?"
    r"(?: \u2014 agent: (?P<agent>\S+))?"
    r" \u2192 verify: (?P<verify>.+)$"
)


@dataclass(frozen=True)
class PlanStep:
    """One step line of the approved plan, with the line as written and the fields it declares."""

    number: int
    dispatch: str
    action: str
    where: str
    paths: Tuple[str, ...]
    covers: str
    dependsOn: Tuple[int, ...]
    seam: Optional[str]
    tests: Tuple[str, ...]
    fragment: Optional[str]
    agent: str
    verify: str


_STEP_PATH_LINE = re.compile(r":[0-9]+$")


def step_declared_paths(where: str) -> Tuple[str, ...]:
    """Return the repository paths a step line declares in its where slot."""
    return tuple(_STEP_PATH_LINE.sub("", entry) for entry in where.split(", "))


def _plan_step_lines(plan_text: str) -> Union[Tuple[str, ...], Failure]:
    """Return the step lines the atelier-steps block of a plan declares."""
    fences = _goal_fences(plan_text)
    if fences is None:
        return Failure("TICKET_INVALID", "the plan carries an unterminated fenced block")
    blocks, _ = fences
    step_blocks = tuple(body for info, body in blocks if info == PLAN_STEPS_BLOCK_INFO)
    if step_blocks == ():
        return Failure("TICKET_INVALID", "the plan carries no atelier-steps fenced block")
    if len(step_blocks) > 1:
        return Failure("TICKET_INVALID", "the plan carries more than one atelier-steps fenced block")
    return tuple(line for line in step_blocks[0].splitlines() if line.strip() != "")


def _step_depends_on(raw: str) -> Tuple[int, ...]:
    """Return the steps a depends-on field names."""
    return () if raw == "none" else tuple(int(part) for part in raw.split(","))


def _parse_plan_step(line: str, position: int, count: int) -> Union[PlanStep, Failure]:
    """Return the step one line of an atelier-steps block declares."""
    matched = PLAN_STEP_LINE.match(line)
    if matched is None:
        return Failure(
            "TICKET_INVALID", "the atelier-steps line does not follow the step grammar: " + line
        )
    number = int(matched.group("number"))
    if number != position:
        return Failure(
            "TICKET_INVALID",
            "the plan steps are numbered 1.."
            + str(count)
            + " in order, and step "
            + str(position)
            + " carries number "
            + str(number),
        )
    seam = matched.group("seam")
    tests = matched.group("tests")
    agent = matched.group("agent") or STEP_AGENT_DEFAULT
    if agent not in AGENT_ROLES:
        return Failure(
            "TICKET_INVALID",
            "step "
            + str(number)
            + " names the agent "
            + agent
            + ", and the closed set is "
            + ", ".join(AGENT_ROLES),
        )
    depends_on = _step_depends_on(matched.group("depends"))
    later = tuple(each for each in depends_on if each >= number)
    if later:
        return Failure(
            "TICKET_INVALID",
            "step "
            + str(number)
            + " depends on step "
            + ", ".join(str(each) for each in later)
            + ", which does not come before it",
        )
    if seam == "none" and agent != "worker":
        return Failure(
            "TICKET_INVALID",
            "step " + str(number) + " declares seam: none and cannot be dispatched",
        )
    if tests == "none" and agent != "worker":
        return Failure(
            "TICKET_INVALID",
            "step " + str(number) + " declares tests: none and cannot be dispatched",
        )
    paths = step_declared_paths(matched.group("where"))
    unsafe = tuple(path for path in paths if not is_safe_repository_path(path))
    if unsafe:
        return Failure(
            "TICKET_INVALID",
            "step "
            + str(number)
            + " declares the path "
            + ", ".join(unsafe)
            + ", which is not a repository path",
        )
    fragment = matched.group("fragment")
    if fragment is not None and not is_safe_repository_path(fragment):
        return Failure(
            "TICKET_INVALID",
            "step "
            + str(number)
            + " declares the fragment "
            + fragment
            + ", which is not a repository path",
        )
    if fragment is not None and not _is_contained(fragment, paths):
        return Failure(
            "TICKET_INVALID",
            "step "
            + str(number)
            + " declares the fragment "
            + fragment
            + " outside its declared paths",
        )
    return PlanStep(
        number=number,
        dispatch=line,
        action=matched.group("action"),
        where=matched.group("where"),
        paths=paths,
        covers=matched.group("covers"),
        dependsOn=depends_on,
        seam=None if seam == "none" else seam,
        tests=() if tests == "none" else tuple(tests.split(",")),
        fragment=fragment,
        agent=agent,
        verify=matched.group("verify"),
    )


def parse_plan_steps(plan_text: str) -> Union[Pass[Tuple[PlanStep, ...]], Failure]:
    """Return the steps an approved plan declares in its atelier-steps block."""
    lines = _plan_step_lines(plan_text)
    if isinstance(lines, Failure):
        return lines
    steps: List[PlanStep] = []
    for position, line in enumerate(lines, start=1):
        step = _parse_plan_step(line, position, len(lines))
        if isinstance(step, Failure):
            return step
        steps.append(step)
    return Pass(tuple(steps))


def _plan_named_heading(name: str) -> re.Pattern:
    """Return the pattern of a named heading of the plan's technical block."""
    escaped = re.escape(name)
    return re.compile(
        r"^(?:\s{0,3}#{1,6}\s+.*\b"
        + escaped
        + r"\b|\s*(?:[-*]\s+)?\*\*\s*"
        + escaped
        + r"\b[^*]*\*\*)"
    )


PLAN_TECHNICAL_HEADING: str = "## TECHNICAL"

PLAN_REQUIRED_HEADINGS: Tuple[str, ...] = ("## PLAN", PLAN_TECHNICAL_HEADING)

PLAN_CHOSEN_APPROACH_NAME: str = "Chosen approach"

PLAN_DECISIONS_NAME: str = "Decisions"

PLAN_MARKDOWN_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+\S")

PLAN_BLOCK_HEADING = re.compile(r"^\s{0,3}#{1,2}\s+\S")

PLAN_BOLD_HEADING = re.compile(r"^\s*(?:[-*]\s+)?\*\*(?!D[0-9])[^*]+\*\*")

PLAN_DECISION_LINE = re.compile(
    r"^\s*(?:[-*]\s+)?(?:[0-9]+[.)]\s+)?(?:\*\*)?D(?P<number>[0-9]+)(?:\*\*)?"
    r"\s*[:.\u2014]\s*(?:\*\*(?P<bold>.+?)\*\*|(?P<decision>.+?))\s*$"
)

PLAN_TEST_ID = re.compile(r"^T[1-9][0-9]*$")

PLAN_TEST_FIELDS: int = 6

PLAN_CONTRACTS_LINE = _plan_named_heading("Contracts")


@dataclass(frozen=True)
class PlanDocument:
    """The steps an approved plan declares and the test lines it names."""

    steps: Tuple[PlanStep, ...]
    testIds: Tuple[str, ...]


def _plan_test_row(line: str) -> Optional[Tuple[str, ...]]:
    """Return the fields of a line that declares a test id, or None."""
    stripped = line.strip().strip("|").strip()
    fields = tuple(field.strip() for field in stripped.split("|"))
    if not PLAN_TEST_ID.match(fields[0].strip("`")):
        return None
    return fields


def _read_plan_test_lines(plan_text: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Return the test ids the plan declares and the defects its test lines carry."""
    declared: List[str] = []
    defects: List[str] = []
    for line in plan_text.splitlines():
        fields = _plan_test_row(line)
        if fields is None:
            continue
        if len(fields) != PLAN_TEST_FIELDS:
            defects.append(
                "the numbered test line does not follow the test-line format: " + line
            )
            continue
        test_id = fields[0].strip("`")
        if test_id in declared:
            defects.append("the plan declares the test line " + test_id + " twice")
            continue
        declared.append(test_id)
    return tuple(declared), tuple(defects)


def _check_plan_headings(plan_text: str, details: List[str]) -> None:
    """Record every defect the required headings of a plan carry."""
    found: Dict[str, int] = {}
    for index, line in enumerate(plan_text.splitlines()):
        heading = line.rstrip()
        if heading in PLAN_REQUIRED_HEADINGS and heading not in found:
            found[heading] = index
    for heading in PLAN_REQUIRED_HEADINGS:
        if heading not in found:
            details.append("the plan carries no " + heading + " heading")
    first, second = PLAN_REQUIRED_HEADINGS
    if first in found and second in found and found[second] < found[first]:
        details.append("the plan declares " + second + " before " + first)


def _check_plan_contracts(plan_text: str, details: List[str]) -> None:
    """Record the absence of the Contracts block of a plan."""
    if not any(PLAN_CONTRACTS_LINE.match(line) for line in plan_text.splitlines()):
        details.append("the plan carries no Contracts block")


PLAN_CHOSEN_APPROACH_HEADING = _plan_named_heading(PLAN_CHOSEN_APPROACH_NAME)

PLAN_DECISIONS_HEADING = _plan_named_heading(PLAN_DECISIONS_NAME)


def _plan_technical_lines(plan_text: str) -> Tuple[str, ...]:
    """Return the lines of the plan's `## TECHNICAL` block, empty when it carries none."""
    lines = plan_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.rstrip() == PLAN_TECHNICAL_HEADING:
            start = index + 1
            break
    if start is None:
        return ()
    block: List[str] = []
    for line in lines[start:]:
        if PLAN_BLOCK_HEADING.match(line):
            break
        block.append(line)
    return tuple(block)


def _plan_heading_match(line: str, pattern: re.Pattern) -> Optional[re.Match]:
    """Return the match of one named plan heading line, or None."""
    return pattern.match(line)


def _plan_section_lines(lines: Sequence[str], pattern: re.Pattern) -> Tuple[str, ...]:
    """Return the lines under the first named heading of a plan block."""
    start = None
    opening: List[str] = []
    for index, line in enumerate(lines):
        matched = _plan_heading_match(line, pattern)
        if matched is None:
            continue
        start = index + 1
        tail = line[matched.end() :].strip()
        opening = [tail.lstrip(":").strip()] if tail.lstrip(":").strip() else []
        break
    if start is None:
        return ()
    section = list(opening)
    for line in lines[start:]:
        if PLAN_MARKDOWN_HEADING.match(line) or PLAN_BOLD_HEADING.match(line):
            break
        section.append(line)
    return tuple(section)


def plan_chosen_approach(plan_text: str) -> Optional[str]:
    """Return the prose under the `Chosen approach` heading of a plan, or None when it carries none."""
    block = _plan_technical_lines(plan_text)
    lines = _plan_section_lines(block, PLAN_CHOSEN_APPROACH_HEADING)
    prose = " ".join(line.strip() for line in lines if line.strip() != "")
    return prose if prose != "" else None


def plan_decisions(plan_text: str) -> Tuple[str, ...]:
    """Return every decision sentence of the `Decisions` block of a plan, in the order it declares them."""
    block = _plan_technical_lines(plan_text)
    lines = _plan_section_lines(block, PLAN_DECISIONS_HEADING)
    decisions: List[str] = []
    for line in lines:
        matched = PLAN_DECISION_LINE.match(line)
        if matched is not None:
            decisions.append(matched.group("bold") or matched.group("decision"))
    return tuple(decisions)


def plan_projection_heading_defects(plan_text: str) -> Optional[Failure]:
    """Return the refusal of the plan's technical block the pull request body projection needs, or None."""
    block = _plan_technical_lines(plan_text)
    details: List[str] = []
    for name, pattern in (
        (PLAN_CHOSEN_APPROACH_NAME, PLAN_CHOSEN_APPROACH_HEADING),
        (PLAN_DECISIONS_NAME, PLAN_DECISIONS_HEADING),
    ):
        if not any(_plan_heading_match(line, pattern) for line in block):
            details.append("the plan carries no " + name + " heading")
    if details:
        return Failure("TICKET_INVALID", "; ".join(details))
    return None


def validate_plan(plan_text: str) -> Union[Pass[PlanDocument], Failure]:
    """Return the steps and test ids an approved plan declares, or the rejection that refuses it."""
    details: List[str] = []
    _check_plan_headings(plan_text, details)
    _check_plan_contracts(plan_text, details)
    steps = parse_plan_steps(plan_text)
    if isinstance(steps, Failure):
        return Failure("TICKET_INVALID", "; ".join(details + [steps.detail]))
    test_ids, defects = _read_plan_test_lines(plan_text)
    details.extend(defects)
    for step in steps.value:
        if step.agent != "worker" and len(step.tests) > 1:
            details.append(
                "step "
                + str(step.number)
                + " names "
                + str(len(step.tests))
                + " test lines, and a step not run by agent: worker names exactly one"
            )
        for test_id in step.tests:
            if test_id not in test_ids:
                details.append(
                    "step "
                    + str(step.number)
                    + " names the test line "
                    + test_id
                    + ", which the plan does not declare"
                )
    if details:
        return Failure("TICKET_INVALID", "; ".join(details))
    return Pass(PlanDocument(steps=steps.value, testIds=test_ids))


def _derived_check(check: TicketCheck) -> Mapping[str, Any]:
    """Return the check document one derived step carries."""
    return {"argv": list(check.argv), "cwd": check.cwd, "timeoutMs": check.timeoutMs}


def ticket_document(ticket: Ticket) -> Mapping[str, Any]:
    """Return the sealed form of a ticket: its two path lists and the check that proves the step."""
    return {
        "allowedPaths": list(ticket.allowedPaths),
        "contextPaths": list(ticket.contextPaths),
        "check": _derived_check(ticket.check),
    }


def derived_step_document(
    number: int,
    repo: str,
    action: str,
    dispatch: str,
    seam: str,
    dependsOn: Sequence[int],
    verify: str,
    covers: str,
    ticket: Ticket,
) -> Mapping[str, Any]:
    """Return one derived step: the fields its plan line declares and the ticket it is approved with."""
    return {
        "number": number,
        "repo": repo,
        "action": action,
        "dispatch": dispatch,
        "seam": seam,
        "covers": covers,
        "dependsOn": list(dependsOn),
        "verify": verify,
        "ticket": ticket_document(ticket),
    }


def _derived_ticket(
    number: int,
    declared: Any,
    declared_paths: Tuple[str, ...],
    checks: Mapping[str, TicketCheck],
    workspaces: Optional[Sequence[str]],
) -> Union[Tuple[str, Ticket], Failure]:
    """Return the repository and the ticket of one derived step: its declared paths and the check of its repository."""
    label = "step " + str(number)
    if not isinstance(declared, Mapping):
        return Failure("TICKET_INVALID", label + " carries no declared paths document")
    details: List[str] = []
    for key in _unknown_fields(declared, STEP_KEYS):
        details.append(label + " carries the unknown field: " + key)
    repo = _read_non_empty_string(declared, "repo", label, details)
    if repo is not None and (not is_safe_repository_path(repo) or "/" in repo):
        details.append(label + ".repo must be a repository name, got " + repo)
    elif repo is not None and workspaces is not None and repo not in workspaces:
        details.append(
            label + " names the repository " + repo + ", which the run does not declare"
        )
    allowed = _read_paths(declared, "allowedPaths", label, details, allow_empty=False)
    context = _read_paths(declared, "contextPaths", label, details, allow_empty=True)
    if details:
        return Failure("TICKET_INVALID", "; ".join(details))
    undeclared = _undeclared_paths(allowed, declared_paths)
    if undeclared:
        return Failure(
            "TICKET_INVALID",
            label
            + " declares the allowedPaths "
            + ", ".join(undeclared)
            + ", which its plan line does not declare",
        )
    missing = _undeclared_paths(declared_paths, allowed)
    if missing:
        return Failure(
            "TICKET_INVALID",
            label
            + " declares no allowedPaths for "
            + ", ".join(missing)
            + ", which its plan line declares",
        )
    resolved = checks.get(str(repo))
    if resolved is None:
        return Failure(
            "GOAL_INVALID",
            label
            + " names the repository "
            + str(repo)
            + ", which the goal declares no check for",
        )
    return (str(repo), Ticket(declared_paths, context, resolved))


def _undeclared_paths(
    paths: Tuple[str, ...], declared: Tuple[str, ...]
) -> Tuple[str, ...]:
    """Return the paths of one list the other list does not carry."""
    declared_trimmed = tuple(_without_trailing_separator(path) for path in declared)
    return tuple(
        path for path in paths if _without_trailing_separator(path) not in declared_trimmed
    )


def derive_steps(
    plan_text: str,
    declared: Sequence[Mapping[str, Any]],
    checks: Mapping[str, TicketCheck],
    workspaces: Optional[Sequence[str]] = None,
) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return one step document per step an approved plan declares, each with the check of its repository."""
    parsed = parse_plan_steps(plan_text)
    if isinstance(parsed, Failure):
        return parsed
    steps = parsed.value
    if len(declared) != len(steps):
        return Failure(
            "TICKET_INVALID",
            "the plan declares "
            + str(len(steps))
            + " steps and "
            + str(len(declared))
            + " path documents are handed over",
        )
    documents: List[Mapping[str, Any]] = []
    for step, entry in zip(steps, declared):
        derived = _derived_ticket(step.number, entry, step.paths, checks, workspaces)
        if isinstance(derived, Failure):
            return derived
        repo, ticket = derived
        documents.append(
            derived_step_document(
                number=step.number,
                repo=repo,
                action=step.action,
                dispatch=step.dispatch,
                seam=step.seam,
                dependsOn=step.dependsOn,
                verify=step.verify,
                covers=step.covers,
                ticket=ticket,
            )
        )
    return Pass(tuple(documents))


def _read_approved_plan(
    value: Any, approved_plan_bytes: bytes, goal_bytes: bytes
) -> Union[ApprovedPlan, Failure]:
    """Return the approved plan a request names, bound to the two artifacts handed over."""
    if not _is_record(value):
        return Failure("GOAL_INVALID", "approvedPlan must be a JSON object")
    details: List[str] = []
    for key in _unknown_fields(value, APPROVED_PLAN_KEYS):
        details.append("approvedPlan carries the unknown field: " + key)
    declared = _read_non_empty_string(value, "sha256", "approvedPlan", details)
    declared_goal = _read_non_empty_string(value, "goalSha256", "approvedPlan", details)
    approved = hashlib.sha256(approved_plan_bytes).hexdigest()
    if declared is not None and approved != declared:
        details.append("approvedPlan.sha256 does not match the sha256 of the approved plan")
    goal = hashlib.sha256(goal_bytes).hexdigest()
    if declared_goal is not None and goal != declared_goal:
        details.append("approvedPlan.goalSha256 does not match the sha256 of the goal")
    if details:
        return Failure("GOAL_INVALID", "; ".join(details))
    return ApprovedPlan(declared, declared_goal)


def _read_declared_steps(value: Any) -> Union[Tuple[Mapping[str, Any], ...], Failure]:
    """Return the path documents a request hands over, one per step of the approved plan."""
    if not isinstance(value, list):
        return Failure("TICKET_INVALID", "steps must be an array of JSON objects")
    if value == []:
        return Failure("TICKET_INVALID", "steps must not be empty")
    for position, row in enumerate(value, start=1):
        if not _is_record(row):
            return Failure(
                "TICKET_INVALID", "step " + str(position) + " must be a JSON object"
            )
    return tuple(value)


def _approved_step(document: Mapping[str, Any]) -> ApprovedStep:
    """Return one derived step document as the step the request seals."""
    ticket = document["ticket"]
    check = ticket["check"]
    return ApprovedStep(
        number=document["number"],
        repo=document["repo"],
        action=document["action"],
        dispatch=document["dispatch"],
        seam=document["seam"],
        covers=document["covers"],
        dependsOn=tuple(document["dependsOn"]),
        verify=document["verify"],
        ticket=Ticket(
            tuple(ticket["allowedPaths"]),
            tuple(ticket["contextPaths"]),
            TicketCheck(tuple(check["argv"]), check["cwd"], check["timeoutMs"]),
        ),
    )


def _derived_steps(
    approved_plan_bytes: bytes,
    declared: Sequence[Mapping[str, Any]],
    checks: Mapping[str, TicketCheck],
    workspaces: Optional[Sequence[str]],
) -> Union[Pass[Tuple[ApprovedStep, ...]], Failure]:
    """Return the steps the approved plan derives from its own bytes and the declared paths."""
    try:
        plan_text = approved_plan_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return Failure("TICKET_INVALID", "the approved plan is not UTF-8")
    validated = validate_plan(plan_text)
    if isinstance(validated, Failure):
        return validated
    derived = derive_steps(plan_text, declared, checks, workspaces)
    if isinstance(derived, Failure):
        return derived
    return Pass(tuple(_approved_step(document) for document in derived.value))


def _read_workspaces(
    value: Any, identities: Sequence[RepoIdentity]
) -> Union[Tuple[Workspace, ...], Failure]:
    """Return the workspaces a request names, read against the measured repository identities."""
    if not isinstance(value, list):
        return Failure("TICKET_INVALID", "workspaces must be an array of JSON objects")
    if value == []:
        return Failure("TICKET_INVALID", "workspaces must not be empty")
    measured = {identity.repo: identity for identity in identities}
    details: List[str] = []
    workspaces: List[Workspace] = []
    declared: List[str] = []
    for position, row in enumerate(value, start=1):
        label = "workspaces[" + str(position) + "]"
        if not _is_record(row):
            return Failure("TICKET_INVALID", label + " must be a JSON object")
        for key in _unknown_fields(row, WORKSPACE_KEYS):
            details.append(label + " carries the unknown field: " + key)
        repo = _read_non_empty_string(row, "repo", label, details)
        branch = _read_non_empty_string(row, "branch", label, details)
        base_commit = _read_non_empty_string(row, "baseCommit", label, details)
        if repo is not None:
            if repo in declared:
                details.append(label + " repeats the repository " + repo)
                continue
            declared.append(repo)
        identity = measured.get(repo) if repo is not None else None
        if repo is not None and (not is_safe_repository_path(repo) or "/" in repo):
            details.append(label + ".repo must be a repository name, got " + repo)
        elif repo is not None and identity is None:
            details.append(
                label + " names " + repo + ", which no measured repository carries"
            )
        elif identity is not None and branch is not None and branch != identity.branch:
            details.append(
                label
                + " names "
                + repo
                + " on "
                + branch
                + ", the measured identity is "
                + identity.repo
                + " on "
                + identity.branch
            )
        if repo is not None and branch is not None and base_commit is not None:
            workspaces.append(Workspace(repo, branch, base_commit))
    for identity in identities:
        if identity.repo not in declared:
            details.append(
                "the measured repository " + identity.repo + " is declared by no workspace"
            )
    if details:
        return Failure("TICKET_INVALID", "; ".join(details))
    return tuple(workspaces)


def _read_plan_questions(value: Any) -> Union[Tuple[str, ...], Failure]:
    """Return the plan questions a request declares, before any implementation runs."""
    questions = _text_tuple(value)
    if questions is None or any(question == "" for question in questions):
        return Failure("TICKET_INVALID", "planQuestions must be an array of question ids")
    if len(set(questions)) != len(questions):
        return Failure("TICKET_INVALID", "planQuestions must not repeat an id")
    return questions


def _read_resolved_findings(value: Any) -> Union[Tuple[FindingIdentity, ...], Failure]:
    """Return the findings a repair resolves, or the rejection that refuses the declaration."""
    if not isinstance(value, list) or not all(_is_record(row) for row in value):
        return Failure("TICKET_INVALID", "resolvedFindings must be an array of JSON objects")
    identities: List[FindingIdentity] = []
    for row in value:
        unknown = _unknown_fields(row, RESOLUTION_KEYS)
        if unknown:
            return Failure(
                "TICKET_INVALID", "resolvedFindings carries the unknown field: " + unknown[0]
            )
        round_number = row.get("round")
        if isinstance(round_number, bool) or not isinstance(round_number, int) or round_number < 1:
            return Failure("TICKET_INVALID", "resolvedFindings.round must be a positive integer")
        identifier = row.get("id")
        if not isinstance(identifier, str) or identifier == "":
            return Failure("TICKET_INVALID", "resolvedFindings.id must be a non-empty string")
        repository = row.get("repo")
        if not isinstance(repository, str) or repository == "":
            return Failure("TICKET_INVALID", "resolvedFindings.repo must be a non-empty string")
        identity = FindingIdentity(round_number, repository, identifier)
        if identity in identities:
            return Failure(
                "TICKET_INVALID",
                "resolvedFindings repeats the finding "
                + finding_identity(round_number, repository, identifier),
            )
        identities.append(identity)
    return tuple(identities)


def _read_operations(value: Any) -> Union[Tuple[Mapping[str, Any], ...], Failure]:
    """Return the approved operations a request carries, as the documents they arrived as."""
    if not isinstance(value, list) or not all(_is_record(entry) for entry in value):
        return Failure("TICKET_INVALID", "operations must be an array of JSON objects")
    return tuple(value)


def _goal_of(goal_bytes: bytes) -> Union[GoalProjection, Failure]:
    """Return the goal a run request is sealed against, or the rejection that refuses it."""
    try:
        raw = goal_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return Failure("GOAL_INVALID", "the goal is not UTF-8")
    parsed = parse_goal(raw)
    return parsed.value if isinstance(parsed, Pass) else parsed


def _contain_sealed_steps(
    steps: Tuple[ApprovedStep, ...], goal: GoalProjection
) -> Optional[Failure]:
    """Return the rejection of the first step the goal does not contain, or None."""
    for step in steps:
        resolved = goal_check(goal, step.repo)
        if isinstance(resolved, Failure):
            return resolved
        contained = contain_step(
            goal.areaScope,
            goal.forbiddenPaths,
            step.ticket.allowedPaths,
            step.ticket.check,
            resolved.value,
        )
        if contained.ok:
            continue
        blamed = "" if contained.paths == () else ": " + ", ".join(contained.paths)
        return Failure(
            contained.code or "TICKET_OUTSIDE_GOAL",
            "step "
            + str(step.number)
            + " of repository "
            + step.repo
            + " is not contained by the goal: "
            + str(contained.reason)
            + blamed,
        )
    return None


def parse_run_request(
    raw: str,
    approved_plan_bytes: bytes,
    goal_bytes: bytes,
    identities: Tuple[RepoIdentity, ...],
) -> Pass[RunRequest] | Failure:
    """Return the run request an artifact declares, or the rejection that refuses it."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return Failure("TICKET_INVALID", "the run request is not valid JSON")
    if not _is_record(parsed):
        return Failure("TICKET_INVALID", "the run request is not a JSON object")
    if parsed.get("schemaVersion") != SCHEMA_VERSION:
        return Failure(
            "SCHEMA_UNSUPPORTED",
            "schemaVersion must be exactly "
            + str(SCHEMA_VERSION)
            + ", got "
            + repr(parsed.get("schemaVersion")),
        )
    details: List[str] = []
    for key in _unknown_fields(parsed, RUN_REQUEST_KEYS):
        details.append("the run request carries the unknown field: " + key)
    run_id = _read_non_empty_string(parsed, "runId", "the run request", details)
    if run_id is None or details:
        return Failure("TICKET_INVALID", "; ".join(details))
    plan = _read_approved_plan(parsed.get("approvedPlan"), approved_plan_bytes, goal_bytes)
    if isinstance(plan, Failure):
        return plan
    declared = _read_declared_steps(parsed.get("steps"))
    if isinstance(declared, Failure):
        return declared
    workspaces = _read_workspaces(parsed.get("workspaces"), identities)
    if isinstance(workspaces, Failure):
        return workspaces
    questions = _read_plan_questions(parsed.get("planQuestions"))
    if isinstance(questions, Failure):
        return questions
    operations = _read_operations(parsed.get("operations"))
    if isinstance(operations, Failure):
        return operations
    if "resolvedFindings" in parsed:
        resolved = _read_resolved_findings(parsed.get("resolvedFindings"))
        if isinstance(resolved, Failure):
            return resolved
    else:
        resolved = ()
    goal = _goal_of(goal_bytes)
    if isinstance(goal, Failure):
        return goal
    declared_repositories = tuple(workspace.repo for workspace in workspaces)
    checks = declared_checks(goal, declared_repositories)
    if isinstance(checks, Failure):
        return checks
    steps = _derived_steps(
        approved_plan_bytes,
        declared,
        dict(checks.value),
        declared_repositories,
    )
    if isinstance(steps, Failure):
        return steps
    outside = _contain_sealed_steps(steps.value, goal)
    if outside is not None:
        return outside
    return Pass(
        RunRequest(
            SCHEMA_VERSION, run_id, plan, steps.value, workspaces, questions, operations, resolved
        )
    )


@dataclass(frozen=True)
class ContainmentResult:
    """Whether a step stays inside the approved area, and what left it when it did not."""

    ok: bool
    code: Optional[str]
    reason: Optional[str]
    paths: Tuple[str, ...]


def _without_trailing_separator(path: str) -> str:
    """Return the path the containment compares, with no trailing separator."""
    trimmed = path.rstrip("/")
    return trimmed if trimmed != "" else path


def _is_contained(path: str, area_scope: Tuple[str, ...]) -> bool:
    """Return whether a path is one area itself or sits under it."""
    trimmed = _without_trailing_separator(path)
    return any(
        trimmed == _without_trailing_separator(area)
        or trimmed.startswith(_without_trailing_separator(area) + "/")
        for area in area_scope
    )


def _crosses_forbidden(path: str, forbidden_paths: Tuple[str, ...]) -> bool:
    """Return whether a path is a forbidden path, sits under one, or contains one."""
    trimmed = _without_trailing_separator(path)
    return _is_contained(path, forbidden_paths) or any(
        _without_trailing_separator(forbidden).startswith(trimmed + "/")
        for forbidden in forbidden_paths
    )


GOAL_PATH_REFUSAL_REASONS: Tuple[str, ...] = ("pathOutsideGoal", "pathForbidden")


def _goal_path_refusal(
    path: str, area_scope: Tuple[str, ...], forbidden_paths: Tuple[str, ...]
) -> Optional[str]:
    """Return the reason the goal refuses a path, or None when the goal admits it."""
    if not _is_contained(path, area_scope):
        return GOAL_PATH_REFUSAL_REASONS[0]
    if _crosses_forbidden(path, forbidden_paths):
        return GOAL_PATH_REFUSAL_REASONS[1]
    return None


def _same_check(left: TicketCheck, right: TicketCheck) -> bool:
    """Return whether two checks run the same command from the same root with the same limit."""
    return left.argv == right.argv and left.cwd == right.cwd and left.timeoutMs == right.timeoutMs


def contain_step(
    area_scope: Tuple[str, ...],
    forbidden_paths: Tuple[str, ...],
    step_paths: Tuple[str, ...],
    step_check: TicketCheck,
    goal_check: TicketCheck,
) -> ContainmentResult:
    """Return whether a step's paths stay in the goal area and its check is the goal one."""
    for reason in GOAL_PATH_REFUSAL_REASONS:
        refused = tuple(
            path
            for path in step_paths
            if _goal_path_refusal(path, area_scope, forbidden_paths) == reason
        )
        if refused:
            return ContainmentResult(False, "TICKET_OUTSIDE_GOAL", reason, refused)
    if not _same_check(step_check, goal_check):
        return ContainmentResult(False, "TICKET_OUTSIDE_GOAL", "checkMismatch", ())
    return ContainmentResult(True, None, None, ())


def sha256_hex(text: str) -> str:
    """Return the sha256 of the UTF-8 bytes of a text, in lowercase hex."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def byte_size(text: str) -> int:
    """Return the size of a text in bytes, the way the evidence limits count it."""
    return len(text.encode("utf-8"))


def enforce_evidence_ceiling(text: str, limit: int) -> Union[Pass[int], Failure]:
    """Return the size of a text in bytes, or the rejection when it passes its limit."""
    size = byte_size(text)
    if size > limit:
        return Failure(
            "EVIDENCE_TOO_LARGE",
            "the evidence is " + str(size) + " bytes, the limit is " + str(limit),
        )
    return Pass(size)


@dataclass(frozen=True)
class PlannerDispatch:
    """The offline dispatch a coordinator hands to code-planner, before any run exists."""

    agent: str
    goalSha256: str
    task: str


def _dispatch_check_line(check: TicketCheck) -> str:
    """Return one check as the dispatch spells it: its argv, its root and its limit."""
    return (
        " ".join(check.argv)
        + " (cwd "
        + check.cwd
        + ", timeoutMs "
        + str(check.timeoutMs)
        + ")"
    )


def _dispatch_check_lines(
    checks: GoalChecks, universal_key: str, rows_key: str
) -> Tuple[str, ...]:
    """Return the dispatch lines of one check pair: its universal check and its rows."""
    lines: List[str] = []
    if checks.universal is not None:
        lines.append(universal_key + ": " + _dispatch_check_line(checks.universal))
    if checks.rows:
        lines.append(
            rows_key
            + ": "
            + "; ".join(
                name + " " + _dispatch_check_line(check) for name, check in checks.rows
            )
        )
    return tuple(lines)


def build_planner_dispatch(
    goal_text: str, goal: GoalProjection, validate_command: str
) -> PlannerDispatch:
    """Return the offline dispatch that asks code-planner to plan one projected goal."""
    goal_sha256 = sha256_hex(goal_text)
    criteria = "\n".join(
        "- " + criterion.id + ": " + criterion.observation
        for criterion in goal.successCriteria
    )
    lines = [
        "Plan the goal this dispatch declares, and answer with a code-planner plan.",
        "",
        "goalSha256: " + goal_sha256,
        "validate: " + validate_command,
        "areaScope: " + ", ".join(goal.areaScope),
        "forbiddenPaths: " + (", ".join(goal.forbiddenPaths) or "(none)"),
    ]
    lines.extend(_dispatch_check_lines(goal.checks, "check", "checks"))
    lines.extend(_dispatch_check_lines(goal.finalChecks, "finalCheck", "finalChecks"))
    instructions = [
        "",
        "Success criteria:",
        criteria,
        "",
        "Cover every criterion with at least one step, keep every step's paths inside the"
        " goal area and out of its forbidden paths, and give every step the exact goal check.",
        "",
        "Every step line declares in its where: every path the step touches, and those paths are",
        "the step's allowedPaths; a manifest that differs is refused with TICKET_INVALID.",
        "Independent steps declare disjoint paths so the coordinator opens them in one attempt and",
        "dispatches them in one turn, one executor per step; a step that shares a path with another",
        "waits for it in depends on:.",
        "A step that is not agent: worker names exactly one test line in tests:, because the",
        "certificate its executor stages records one red and one green; a plan whose step names",
        "more is refused with TICKET_INVALID.",
        "Step documentation goes to a fragment: each step declares inside its own paths; close the",
        "plan with an agent: worker step that declares the fragments' paths, joins them and deletes",
        "them.",
    ]
    changelog_admitted = (
        _goal_path_refusal("CHANGELOG.md", goal.areaScope, goal.forbiddenPaths) is None
    )
    has_final_check = goal.finalChecks.universal is not None or bool(goal.finalChecks.rows)
    changelog_deferred = changelog_admitted and has_final_check
    rules: List[str] = [""]
    if changelog_deferred:
        rules.extend(
            [
                "A step that changes a path keeps its CHANGELOG.md entry in its declared fragment: and leaves",
                "CHANGELOG.md to the final agent: worker join step, which declares CHANGELOG.md in its own",
                "where:, writes one entry per changed path, joins the entries and deletes the fragments, so",
                "CHANGELOG.md stays out of every other step's where: and ready disjoint steps remain disjoint and",
                "open in one attempt; the whole-change changelog check runs from the goal's finalCheck or",
                "finalChecks, never from the step check.",
            ]
        )
    rules.extend(
        [
            "A goal constraint that forces one path into every step is named in one line of ## TECHNICAL with",
            "the path and the success criterion that forces it, and those steps share the path, so no batch of",
            "that repository opens in one attempt and each later step waits in depends on:.",
        ]
    )
    if changelog_admitted and not has_final_check:
        rules.extend(
            [
                "When the goal's step check enforces the changelog over the committed range and declares no",
                "final check, that constraint forces CHANGELOG.md into every path-changing step's where:, so",
                "each step records its own entry there, and serializes those steps in depends on: instead of",
                "the fragment deferral.",
            ]
        )
    task = "\n".join(
        lines
        + instructions
        + rules
        + [
            "",
            "The goal document:",
            goal_text,
        ]
    )
    return PlannerDispatch("code-planner", goal_sha256, task)


@dataclass(frozen=True)
class Exit:
    """A command that ran to completion, with the code it exited."""

    code: int


@dataclass(frozen=True)
class Timeout:
    """A command the runner stopped because it passed its limit."""


@dataclass(frozen=True)
class SpawnError:
    """A command that never started, and the reason the runner gives."""

    message: str


CheckOutcome = Union[Exit, Timeout, SpawnError]


@dataclass(frozen=True)
class GuardError:
    """A guard rejection: a code of the vocabulary, the prose and the paths it blames."""

    code: str
    detail: str
    paths: Tuple[str, ...] = ()


@dataclass(frozen=True)
class GuardResult(Generic[T]):
    """What a guard accepted, or the rejections it produced."""

    ok: bool
    value: Optional[T] = None
    error: Tuple[GuardError, ...] = ()


@dataclass(frozen=True)
class CheckReceipt:
    """One ticket check, exactly as it ran."""

    argv: Tuple[str, ...]
    cwd: str
    outcome: CheckOutcome
    stdout: str
    stderr: str


@dataclass(frozen=True)
class GuardCheckEntry:
    """One guard that ran, and how it ended."""

    name: str
    status: str
    detail: str


@dataclass(frozen=True)
class CheckClassification:
    """The entry a check leaves in the guard receipt, and the rejection it implies."""

    entry: GuardCheckEntry
    error: Optional[GuardError]


@dataclass(frozen=True)
class WorkspaceRecord:
    """The branch and HEAD the workspace was recorded at."""

    branch: str
    head: str


@dataclass(frozen=True)
class BaselineEvidence:
    """The baseline check that ran before the work started."""

    argv: Tuple[str, ...]
    outcome: CheckOutcome


@dataclass(frozen=True)
class WorkspaceInput:
    """What evaluating the workspace is handed besides the git runner."""

    recorded: WorkspaceRecord
    baseRef: str
    baseline: BaselineEvidence


CHECK_TAIL_LINES: int = 3

CHECK_TAIL_MAX_CHARS: int = 400


def _check_tail(receipt: CheckReceipt) -> str:
    """Return the labelled tail of each stream a check printed, bounded per stream."""
    blocks = []
    for label, text in (("stdout", receipt.stdout), ("stderr", receipt.stderr)):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        content = "\n".join(lines[-CHECK_TAIL_LINES:])[-CHECK_TAIL_MAX_CHARS:]
        if content != "":
            blocks.append(label + ":\n" + content)
    return "\n".join(blocks)


def _detail_with_tail(detail: str, tail: str) -> str:
    """Return a detail followed by the last lines the check printed."""
    return detail if tail == "" else detail + "\n" + tail


def _check_failed(command: str, entry_detail: str, rejection_detail: str, code: str = "CHECK_FAILED") -> CheckClassification:
    """Return the failed entry of a check and the rejection it implies."""
    entry = GuardCheckEntry("ticket-check", "failed", command + " " + entry_detail)
    return CheckClassification(entry, GuardError(code, rejection_detail))


def _describe_outcome(outcome: Any) -> str:
    """Render a check outcome without dropping any of its content."""
    if isinstance(outcome, Exit):
        return "exit " + str(outcome.code)
    if isinstance(outcome, Timeout):
        return "timeout"
    if isinstance(outcome, SpawnError):
        return "spawn error: " + outcome.message
    return repr(outcome)


def classify_check(receipt: CheckReceipt) -> CheckClassification:
    """Return the guard entry a check leaves, and the rejection it implies.

    A check that did not run to completion never counts as success, and an
    outcome kind this build cannot classify fails closed instead of passing.
    """
    command = " ".join(receipt.argv)
    outcome = receipt.outcome
    if isinstance(outcome, Exit):
        tail = _check_tail(receipt)
        if outcome.code == 0:
            return CheckClassification(
                GuardCheckEntry(
                    "ticket-check",
                    "passed",
                    _detail_with_tail(command + " finished with exit 0", tail),
                ),
                None,
            )
        return _check_failed(
            command,
            _detail_with_tail("exited " + str(outcome.code), tail),
            "check " + command + " exited " + str(outcome.code),
        )
    if isinstance(outcome, Timeout):
        return _check_failed(
            command,
            "timed out",
            "check " + command + " did not finish before its timeout",
            "CHECK_TIMEOUT",
        )
    if isinstance(outcome, SpawnError):
        return _check_failed(
            command,
            "did not start: " + outcome.message,
            "check " + command + " did not start: " + outcome.message,
        )
    return _check_failed(
        command,
        "reported an outcome this build does not recognise: " + repr(outcome),
        "check " + command + " reported an outcome this build does not recognise: " + repr(outcome),
    )


@dataclass(frozen=True)
class CommandRequest:
    """One command a check runner is asked to run."""

    argv: Tuple[str, ...]
    cwd: str
    timeoutMs: int


@dataclass(frozen=True)
class CommandResult:
    """One command, as the injected check runner observed it."""

    outcome: CheckOutcome
    stdout: str
    stderr: str


class CommandRunner(Protocol):
    """The injected check executor, bound to one repository root."""

    root: str

    def run(self, request: CommandRequest) -> CommandResult:
        """Run one command from the root and return what it produced."""


def run_check(check: TicketCheck, runner: CommandRunner) -> GuardResult[CheckReceipt]:
    """Return the receipt of one ticket check, or the rejection that refuses it.

    Each stream is measured against its own limit: an oversize stream rejects the
    check instead of being cut down, because a truncated receipt is not the
    evidence that ran.
    """
    result = runner.run(
        CommandRequest(argv=check.argv, cwd=runner.root, timeoutMs=check.timeoutMs)
    )
    receipt = CheckReceipt(
        argv=check.argv,
        cwd=runner.root,
        outcome=result.outcome,
        stdout=result.stdout,
        stderr=result.stderr,
    )
    for stream in ("stdout", "stderr"):
        measured = enforce_evidence_ceiling(getattr(receipt, stream), CHECK_STREAM_MAX_BYTES)
        if isinstance(measured, Failure):
            return GuardResult(
                False, None, (GuardError(measured.code, "check " + stream + ": " + measured.detail),)
            )
    return GuardResult(True, receipt)


def _baseline_rejection(baseline: BaselineEvidence) -> Optional[GuardError]:
    """Return the rejection of a baseline that did not pass, or None when it did."""
    outcome = baseline.outcome
    if isinstance(outcome, Exit) and outcome.code == 0:
        return None
    return GuardError(
        "BASELINE_FAILED",
        "baseline check "
        + " ".join(baseline.argv)
        + " did not pass: "
        + _describe_outcome(outcome),
    )


@dataclass(frozen=True)
class DiffCheckOutcome:
    """What the whitespace check found over the tracked changes and the new files."""

    exitCode: int
    output: str


@dataclass(frozen=True)
class WorkspaceEvidence:
    """What the workspace looks like now, next to the sealed identity."""

    branch: str
    head: str
    baseRef: str
    patch: str
    changedFiles: Tuple[str, ...]
    untrackedFiles: Tuple[str, ...]
    diffCheck: DiffCheckOutcome


DEV_NULL = "/dev/null"

GIT_FATAL_STATUS = 128


def _git_failure(args: Sequence[str], result: GitResult) -> GuardError:
    """Return the rejection of a git invocation the workspace cannot be read from."""
    return GuardError(
        "WORKSPACE_MISMATCH",
        "git "
        + " ".join(args)
        + " exited "
        + str(result.status)
        + ": "
        + result.stderr.strip(),
    )


def _read_git_raw(
    git: GitRunner, args: Sequence[str], tolerated: Tuple[int, ...] = (0,)
) -> GuardResult[str]:
    """Return the stdout of one git invocation verbatim, or the rejection that stops the read."""
    result = git.run(args)
    if result.status in tolerated:
        return GuardResult(True, result.stdout)
    return GuardResult(False, None, (_git_failure(args, result),))


def _read_git(git: GitRunner, args: Sequence[str]) -> GuardResult[str]:
    """Return the trimmed stdout of one git invocation, or the rejection that stops the read."""
    raw = _read_git_raw(git, args)
    if not raw.ok:
        return raw
    return GuardResult(True, raw.value.strip())


def _split_lines(text: str) -> Tuple[str, ...]:
    """Return the non-empty lines of a command output."""
    return tuple(line for line in text.split("\n") if line != "")


def _workspace_mismatches(
    recorded: WorkspaceRecord, branch: str, head: str
) -> Tuple[GuardError, ...]:
    """Return the rejection of every way the workspace left the sealed identity."""
    mismatches: List[GuardError] = []
    if branch != recorded.branch:
        mismatches.append(
            GuardError(
                "WORKSPACE_MISMATCH",
                "branch is " + branch + ", recorded " + recorded.branch,
            )
        )
    if head != recorded.head:
        mismatches.append(
            GuardError(
                "WORKSPACE_MISMATCH",
                "HEAD is " + head + ", recorded " + recorded.head,
            )
        )
    return tuple(mismatches)


def _empty_diff_rejection(
    changed_files: Tuple[str, ...], untracked_files: Tuple[str, ...], base_ref: str
) -> Optional[GuardError]:
    """Return the rejection of an attempt that changed and created nothing."""
    if changed_files or untracked_files:
        return None
    return GuardError(
        "EMPTY_DIFF",
        "no changed and no untracked file against base " + base_ref,
    )


def _render_patch(
    git: GitRunner, untracked_files: Tuple[str, ...], base_ref: str
) -> GuardResult[str]:
    """Return the diff against the base, including the new files git does not track."""
    tracked = _read_git_raw(git, ("diff", "--no-color", "--no-ext-diff", base_ref))
    if not tracked.ok:
        return tracked
    patch = tracked.value
    for path in untracked_files:
        added = _read_git_raw(
            git,
            ("diff", "--no-color", "--no-ext-diff", "--no-index", "--", DEV_NULL, path),
            (0, 1),
        )
        if not added.ok:
            return added
        patch += added.value
    return GuardResult(True, patch)


def _diff_header_path(line: str) -> Optional[str]:
    """Return the new-side path of a `diff --git` header, or None when it is not one."""
    if not line.startswith("diff --git "):
        return None
    _, _, path = line.partition(" b/")
    return path or None


def is_binary_text(text: str) -> bool:
    """Return whether a text carries the mark of a binary file."""
    if BINARY_BYTE in text:
        return True
    return any(
        line.startswith(marker) for line in text.split("\n") for marker in BINARY_MARKERS
    )


def binary_paths(patch: str) -> Tuple[str, ...]:
    """Return the paths a patch reports as binary, in the order they appear."""
    paths: List[str] = []
    path: Optional[str] = None
    for line in patch.split("\n"):
        header = _diff_header_path(line)
        if header is not None:
            path = header
            continue
        if path is not None and is_binary_text(line) and path not in paths:
            paths.append(path)
    return tuple(paths)


def _binary_size(git: GitRunner, base_ref: str, path: str, untracked: bool) -> GuardResult[int]:
    """Return the size git reports for one binary path, or the rejection that stops the read."""
    if untracked:
        args: Tuple[str, ...] = (
            "diff",
            "--stat",
            "--no-color",
            "--no-ext-diff",
            "--no-index",
            "--",
            DEV_NULL,
            path,
        )
        tolerated: Tuple[int, ...] = (0, 1)
    else:
        args = ("diff", "--stat", "--no-color", "--no-ext-diff", base_ref, "--", path)
        tolerated = (0,)
    reported = _read_git_raw(git, args, tolerated)
    if not reported.ok:
        return GuardResult(False, None, reported.error)
    row = BIN_STAT_ROW.search(reported.value)
    if row is None:
        return GuardResult(True, 0)
    return GuardResult(True, int(row.group("size")))


def _binary_file_refusal(path: str, size: int) -> Optional[GuardError]:
    """Return the refusal of one binary path over its ceiling, or None when it fits."""
    if size <= BINARY_FILE_MAX_BYTES:
        return None
    return GuardError(
        "EVIDENCE_TOO_LARGE",
        "the binary file "
        + path
        + " is "
        + str(size)
        + " bytes, the limit is "
        + str(BINARY_FILE_MAX_BYTES),
        (path,),
    )


def _binary_ceiling(
    git: GitRunner, base_ref: str, patch: str, untracked: Sequence[str]
) -> GuardResult[Tuple[str, ...]]:
    """Return the binary paths of a patch under both ceilings, or the refusal naming them."""
    paths = binary_paths(patch)
    sizes: List[Tuple[str, int]] = []
    for path in paths:
        measured = _binary_size(git, base_ref, path, path in untracked)
        if not measured.ok:
            return GuardResult(False, None, measured.error)
        sizes.append((path, measured.value))
    for path, size in sizes:
        refusal = _binary_file_refusal(path, size)
        if refusal is not None:
            return GuardResult(False, None, (refusal,))
    total = sum(size for _, size in sizes)
    if total > BINARY_TOTAL_MAX_BYTES:
        return GuardResult(
            False,
            None,
            (
                GuardError(
                    "EVIDENCE_TOO_LARGE",
                    "the binary files of the diff are "
                    + str(total)
                    + " bytes, the limit is "
                    + str(BINARY_TOTAL_MAX_BYTES),
                    paths,
                ),
            ),
        )
    return GuardResult(True, paths)


WHITESPACE_REPORT = re.compile(r"^(?P<path>.+?):(?P<line>\d+): ")


def _whitespace_rejection(outcome: DiffCheckOutcome) -> Optional[GuardError]:
    """Return the rejection of a patch with whitespace damage, blaming every file."""
    if outcome.output.strip() == "":
        return None
    blamed: List[str] = []
    for line in outcome.output.split("\n"):
        report = WHITESPACE_REPORT.match(line)
        if report is None:
            continue
        path = report.group("path")
        if path not in blamed:
            blamed.append(path)
    return GuardError(
        "DIFF_INVALID",
        "diff carries whitespace damage or a conflict marker and cannot be reviewed: "
        + outcome.output.strip(),
        tuple(blamed),
    )


def _check_whitespace(
    git: GitRunner, untracked_files: Tuple[str, ...], base_ref: str
) -> GuardResult[DiffCheckOutcome]:
    """Return what `git diff --check` reports over the tracked changes and the new files.

    The new files are checked one at a time, so a file git does not track cannot
    hide whitespace damage. Every report is kept verbatim; a run that could not
    start leaves the workspace unknown.
    """
    commands: List[Tuple[str, ...]] = [("diff", "--check", base_ref)]
    for path in untracked_files:
        commands.append(("diff", "--check", "--no-index", "--", DEV_NULL, path))
    reports: List[str] = []
    exit_code = 0
    for args in commands:
        result = git.run(args)
        if result.status >= GIT_FATAL_STATUS:
            return GuardResult(False, None, (_git_failure(args, result),))
        report = result.stdout + result.stderr
        if report.strip() == "":
            continue
        reports.append(report)
        if exit_code == 0:
            exit_code = result.status
    return GuardResult(True, DiffCheckOutcome(exit_code, "".join(reports)))


def evaluate_workspace(
    input: WorkspaceInput, git: GitRunner
) -> GuardResult[WorkspaceEvidence]:
    """Return the workspace evidence, or the rejections that stop the run.

    The identity the ticket was approved on comes first, then the evidence the
    diff provides: the patch includes the new files git does not track.
    """
    baseline = _baseline_rejection(input.baseline)
    if baseline is not None:
        return GuardResult(False, None, (baseline,))
    branch = _read_git(git, ("rev-parse", "--abbrev-ref", "HEAD"))
    if not branch.ok:
        return branch
    head = _read_git(git, ("rev-parse", "HEAD"))
    if not head.ok:
        return head
    mismatches = _workspace_mismatches(input.recorded, branch.value, head.value)
    if mismatches:
        return GuardResult(False, None, mismatches)
    changed = _read_git(git, ("diff", "--name-only", "--no-color", input.baseRef))
    if not changed.ok:
        return changed
    untracked = _read_git(git, ("ls-files", "--others", "--exclude-standard"))
    if not untracked.ok:
        return untracked
    changed_files = _split_lines(changed.value)
    untracked_files = _split_lines(untracked.value)
    empty = _empty_diff_rejection(changed_files, untracked_files, input.baseRef)
    if empty is not None:
        return GuardResult(False, None, (empty,))
    rendered = _render_patch(git, untracked_files, input.baseRef)
    if not rendered.ok:
        return rendered
    ceiling = enforce_evidence_ceiling(rendered.value, DIFF_MAX_BYTES)
    if isinstance(ceiling, Failure):
        return GuardResult(False, None, (GuardError(ceiling.code, "diff: " + ceiling.detail),))
    binaries = _binary_ceiling(git, input.baseRef, rendered.value, untracked_files)
    if not binaries.ok:
        return binaries
    diff_check = _check_whitespace(git, untracked_files, input.baseRef)
    if not diff_check.ok:
        return diff_check
    damage = _whitespace_rejection(diff_check.value)
    if damage is not None:
        return GuardResult(False, None, (damage,))
    return GuardResult(
        True,
        WorkspaceEvidence(
            branch=branch.value,
            head=head.value,
            baseRef=input.baseRef,
            patch=rendered.value,
            changedFiles=changed_files,
            untrackedFiles=untracked_files,
            diffCheck=diff_check.value,
        ),
    )


@dataclass(frozen=True)
class GitResult:
    """One git invocation, as the injected runner observed it."""

    status: int
    stdout: str
    stderr: str


class GitRunner(Protocol):
    """The injected git executor, bound to one repository root."""

    root: str

    def run(self, args: Sequence[str]) -> GitResult:
        """Run one git invocation from the root and return what it produced."""


def _boundary_environment() -> Mapping[str, str]:
    """Return the reduced environment a boundary command runs with."""
    environment = {"LC_ALL": "C", "LANG": "C"}
    for name in ("PATH", "HOME"):
        value = os.environ.get(name)
        if value is not None:
            environment[name] = value
    return environment


class SubprocessGitRunner:
    """The production git runner: one argument vector, never through a shell."""

    def __init__(self, root: str) -> None:
        self.root = root

    def run(self, args: Sequence[str]) -> GitResult:
        """Run one git invocation from the root and return what it produced."""
        completed = subprocess.run(
            ("git",) + tuple(args),
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_boundary_environment(),
            check=False,
        )
        return GitResult(completed.returncode, completed.stdout, completed.stderr)


@dataclass(frozen=True)
class PathPolicyInput:
    """What the path policy is handed: the scope, the context and what the attempt touched."""

    allowedPaths: Tuple[str, ...]
    contextPaths: Tuple[str, ...]
    changedFiles: Tuple[str, ...]
    forbiddenPaths: Tuple[str, ...] = ()


def evaluate_path_policy(input: PathPolicyInput) -> GuardResult[Tuple[str, ...]]:
    """Return the paths a change touched, or the rejection of every path outside the scope.

    A path is inside a declared path when it is that path or sits under it as a
    directory: two names that only share a prefix are different paths. A path the
    goal forbids is never a path the attempt may change, and a path the ticket names
    as context is never one either, so the forbidden list wins over the context and
    the context over the allowed list.
    """
    errors: List[GuardError] = []
    for path in input.changedFiles:
        if _crosses_forbidden(path, input.forbiddenPaths):
            errors.append(
                GuardError(
                    "DIFF_OUTSIDE_PATHS",
                    "change is on a path the goal forbids: " + path,
                    (path,),
                )
            )
        elif _is_contained(path, input.contextPaths):
            errors.append(
                GuardError(
                    "DIFF_OUTSIDE_PATHS",
                    "change touches a contextPaths file: " + path,
                    (path,),
                )
            )
        elif not _is_contained(path, input.allowedPaths):
            errors.append(
                GuardError(
                    "DIFF_OUTSIDE_PATHS",
                    "change is outside allowedPaths: " + path,
                    (path,),
                )
            )
    if errors:
        return GuardResult(False, None, tuple(errors))
    return GuardResult(True, ())


class SubprocessCommandRunner:
    """The production check runner: one argument vector, never through a shell.

    A command that passes its limit is killed and reaped, so a caller never reads
    the evidence of a child that is still running.
    """

    def __init__(self, root: str) -> None:
        self.root = root

    def run(self, request: CommandRequest) -> CommandResult:
        """Run one command from the root and return what it produced."""
        try:
            child = subprocess.Popen(
                tuple(request.argv),
                cwd=request.cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=_boundary_environment(),
            )
        except OSError as error:
            return CommandResult(SpawnError(str(error)), "", "")
        try:
            stdout, stderr = child.communicate(timeout=request.timeoutMs / 1000.0)
        except subprocess.TimeoutExpired:
            child.kill()
            stdout, stderr = child.communicate()
            return CommandResult(Timeout(), stdout or "", stderr or "")
        return CommandResult(Exit(child.returncode), stdout or "", stderr or "")


@dataclass(frozen=True)
class DiffEvidence:
    """The diff as evidence: the patch, its hash and the files it touches."""

    patch: str
    sha256: str
    files: Tuple[str, ...]


@dataclass(frozen=True)
class GuardReceipt:
    """The objective verdict of the guard set, one entry per guard that ran."""

    status: str
    checks: Tuple[GuardCheckEntry, ...]


@dataclass(frozen=True)
class ImplementationEvidence:
    """Everything the guards observed for one implementation attempt."""

    diff: Optional[DiffEvidence]
    diffCheck: Optional[DiffCheckOutcome]
    ticketCheck: Optional[CheckReceipt]
    guard: GuardReceipt


@dataclass(frozen=True)
class ImplementationInput:
    """The ticket, the two runners and the identity one attempt is measured against."""

    ticket: Ticket
    git: GitRunner
    runner: CommandRunner
    recorded: WorkspaceRecord
    baseRef: str
    baseline: BaselineEvidence
    forbiddenPaths: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ImplementationOutcome:
    """What one attempt left: its evidence, complete or as far as it was gathered."""

    ok: bool
    evidence: ImplementationEvidence
    error: Tuple[GuardError, ...] = ()


def _failed_guard(name: str, errors: Tuple[GuardError, ...]) -> GuardReceipt:
    """Return the receipt of a guard set that did not pass, one entry per rejection."""
    checks = tuple(
        GuardCheckEntry(name, "failed", error.code + ": " + error.detail) for error in errors
    )
    return GuardReceipt("failed", checks)


def _unique_sorted(values: Tuple[str, ...]) -> Tuple[str, ...]:
    """Return the paths of a diff, sorted and without repetitions."""
    return tuple(sorted(set(values)))


def evaluate_implementation(input: ImplementationInput) -> ImplementationOutcome:
    """Return the evidence of one implementation attempt, or the rejections that stop it.

    The workspace comes first, then the path policy over every touched file, then
    the ticket check. A rejection keeps the evidence gathered so far, so a caller
    records what was measured even when the attempt stopped.
    """
    workspace = evaluate_workspace(
        WorkspaceInput(
            recorded=input.recorded, baseRef=input.baseRef, baseline=input.baseline
        ),
        input.git,
    )
    if not workspace.ok:
        return ImplementationOutcome(
            False,
            ImplementationEvidence(None, None, None, _failed_guard("workspace", workspace.error)),
            workspace.error,
        )
    files = _unique_sorted(workspace.value.changedFiles + workspace.value.untrackedFiles)
    diff = DiffEvidence(
        patch=workspace.value.patch,
        sha256=sha256_hex(workspace.value.patch),
        files=files,
    )
    policy = evaluate_path_policy(
        PathPolicyInput(
            allowedPaths=input.ticket.allowedPaths,
            contextPaths=input.ticket.contextPaths,
            changedFiles=files,
            forbiddenPaths=input.forbiddenPaths,
        )
    )
    if not policy.ok:
        return ImplementationOutcome(
            False,
            ImplementationEvidence(
                diff,
                workspace.value.diffCheck,
                None,
                _failed_guard("path-policy", policy.error),
            ),
            policy.error,
        )
    checked = run_check(input.ticket.check, input.runner)
    if not checked.ok:
        return ImplementationOutcome(
            False,
            ImplementationEvidence(
                diff,
                workspace.value.diffCheck,
                None,
                _failed_guard("ticket-check", checked.error),
            ),
            checked.error,
        )
    receipt = checked.value
    classified = classify_check(receipt)
    checks = (
        GuardCheckEntry(
            "workspace",
            "passed",
            "branch "
            + workspace.value.branch
            + " at "
            + workspace.value.head
            + ", "
            + str(len(files))
            + " file(s) against "
            + input.baseRef,
        ),
        GuardCheckEntry(
            "path-policy", "passed", str(len(files)) + " file(s) inside the ticket scope"
        ),
        classified.entry,
    )
    evidence = ImplementationEvidence(
        diff, workspace.value.diffCheck, receipt, GuardReceipt(classified.entry.status, checks)
    )
    if classified.error is not None:
        return ImplementationOutcome(False, evidence, (classified.error,))
    return ImplementationOutcome(True, evidence)


@dataclass(frozen=True)
class ObjectiveRecheck:
    """The closed status of one recheck, next to the receipt that justifies it."""

    status: str
    check: CheckReceipt


def recheck_objective(check: TicketCheck, runner: CommandRunner) -> GuardResult[ObjectiveRecheck]:
    """Return the status of a fresh run of one check, with its receipt.

    The check runs again over the workspace as it is now: the status a caller
    would otherwise have to invent comes with the command and the output that
    produced it, and the previous receipt is never reused.
    """
    checked = run_check(check, runner)
    if not checked.ok:
        return GuardResult(False, None, checked.error)
    classified = classify_check(checked.value)
    return GuardResult(True, ObjectiveRecheck(classified.entry.status, checked.value))


@dataclass(frozen=True)
class TreeIdentity:
    """The tree one check receipt was measured on: its commits, its diff, its paths and its check."""

    base: str
    head: str
    diffSha256: Optional[str]
    paths: Tuple[str, ...]
    checkSha256: Optional[str]
    clean: bool


TREE_IDENTITY_FIELDS: Tuple[str, ...] = (
    "base",
    "head",
    "diffSha256",
    "paths",
    "checkSha256",
    "clean",
)


@dataclass(frozen=True)
class CertificateSubject:
    """One subject row of a certificate: a repository-relative path and its sha256."""

    name: str
    sha256: str


@dataclass(frozen=True)
class Certificate:
    """The base commit and the subject rows a TDD certificate binds."""

    baseCommit: str
    subject: Tuple[CertificateSubject, ...]


def _certificate_invalid(detail: str) -> Failure:
    """Return the CERTIFICATE_INVALID rejection that names one defect of a certificate."""
    return Failure("CERTIFICATE_INVALID", detail)


def _certificate_field_defect(document: Mapping[str, Any], rows: Sequence[Any]) -> Optional[str]:
    """Return the first non-object value, unknown field or missing field, in that order, or None."""
    for index, row in enumerate(rows):
        if not _is_record(row):
            return f"subject row {index} is not an object"
    digested = [(index, row) for index, row in enumerate(rows) if "digest" in row]
    for index, row in digested:
        if not _is_record(row["digest"]):
            return f"subject row {index} digest is not an object"
    if "predicate" in document and not _is_record(document["predicate"]):
        return "predicate is not an object"
    records: List[Tuple[str, Tuple[str, ...], Mapping[str, Any]]] = [("", CERTIFICATE_KEYS, document)]
    records.extend(("subject.", CERTIFICATE_SUBJECT_KEYS, row) for row in rows)
    records.extend(("subject.digest.", CERTIFICATE_DIGEST_KEYS, row["digest"]) for _, row in digested)
    if "predicate" in document:
        records.append(("predicate.", CERTIFICATE_PREDICATE_KEYS, document["predicate"]))
    for prefix, allowed, record in records:
        for key in _unknown_fields(record, allowed):
            return f"carries the unknown field: {prefix}{key}"
    for prefix, allowed, record in records:
        for key in allowed:
            if key not in record:
                return f"is missing the field: {prefix}{key}"
    return None


def parse_certificate(raw: bytes) -> Union[Pass[Certificate], Failure]:
    """Return the certificate the bytes declare, or the rejection that refuses it."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return _certificate_invalid("is not UTF-8")
    try:
        document = json.loads(text)
    except ValueError:
        return _certificate_invalid("is not JSON")
    if not _is_record(document):
        return _certificate_invalid("is not a JSON object")
    rows = document.get("subject", [])
    if not isinstance(rows, list):
        return _certificate_invalid("subject is not an array")
    defect = _certificate_field_defect(document, rows)
    if defect is not None:
        return _certificate_invalid(defect)
    if document["_type"] != CERTIFICATE_STATEMENT_TYPE:
        return _certificate_invalid(f"_type is not {CERTIFICATE_STATEMENT_TYPE}")
    if document["predicateType"] != CERTIFICATE_PREDICATE_TYPE:
        return _certificate_invalid(f"predicateType is not {CERTIFICATE_PREDICATE_TYPE}")
    base_commit = document["predicate"]["baseCommit"]
    if not isinstance(base_commit, str):
        return _certificate_invalid("predicate.baseCommit is not a string")
    if not rows:
        return _certificate_invalid("carries no subject row")
    subject: List[CertificateSubject] = []
    for index, row in enumerate(rows):
        name = row["name"]
        if not isinstance(name, str) or not is_safe_repository_path(name):
            label = f"subject name {name}" if isinstance(name, str) else f"subject row {index} name"
            return _certificate_invalid(f"{label} is not a path inside the repository")
        digest = row["digest"]["sha256"]
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            return _certificate_invalid(f"subject {name} digest.sha256 is not a sha256")
        subject.append(CertificateSubject(name, digest))
    return Pass(Certificate(base_commit, tuple(subject)))


def certificate_mismatches(
    certificate: Certificate,
    repository: str,
    base_head: str,
    allowed_paths: Tuple[str, ...],
    digests: Mapping[str, Optional[str]],
) -> Tuple[GuardError, ...]:
    """Return the mismatches that keep a certificate from binding to the base head and the tree."""
    errors: List[GuardError] = []
    if certificate.baseCommit != base_head:
        errors.append(
            GuardError(
                "CERTIFICATE_MISMATCH",
                f"predicate.baseCommit is {certificate.baseCommit}, "
                f"the attempt opened {repository} on {base_head}",
            )
        )
    bound = [row for row in certificate.subject if _is_contained(row.name, allowed_paths)]
    if not bound:
        errors.append(
            GuardError(
                "CERTIFICATE_MISMATCH",
                "no subject row lies inside the allowedPaths of the step: "
                + ", ".join(allowed_paths),
            )
        )
    for row in bound:
        held = digests.get(row.name)
        if held != row.sha256:
            errors.append(
                GuardError(
                    "CERTIFICATE_MISMATCH",
                    f"subject {row.name} records {row.sha256}, "
                    f"the tree holds {held if held is not None else 'no such file'}",
                    (row.name,),
                )
            )
    return tuple(errors)


def check_receipt_applies(identity: TreeIdentity, sealed: Mapping[str, Any]) -> bool:
    """Return whether the receipt a call sealed was measured on the tree this identity names."""
    if any(field not in sealed for field in TREE_IDENTITY_FIELDS):
        return False
    paths = sealed["paths"]
    if not isinstance(paths, (list, tuple)):
        return False
    return (
        sealed["base"] == identity.base
        and sealed["head"] == identity.head
        and sealed["diffSha256"] == identity.diffSha256
        and tuple(paths) == tuple(identity.paths)
        and sealed["checkSha256"] == identity.checkSha256
        and sealed["clean"] == identity.clean
    )
