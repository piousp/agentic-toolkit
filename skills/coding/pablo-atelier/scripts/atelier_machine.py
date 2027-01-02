#!/usr/bin/env python3
"""The run document of the atelier: init, closed parsing, atomic persistence and CAS.

One run owns one document, `<run-dir>/run.json`. Every mutation carries a request
id whose payload is fingerprinted, so a repeated request returns the receipt it
already has instead of running again. The document is replaced atomically and is
never repaired, archived or reset: one this module cannot read is refused and
left exactly as it was found.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import (
    Any,
    Callable,
    Dict,
    Iterator,
    List,
    Mapping,
    Optional,
    Sequence,
    Tuple,
    Union,
)

from atelier_decision import (
    PLAN_KIND,
    STATE_BYTES_SECOND_VARIABLE,
    STATE_BYTES_VARIABLE,
    THRESHOLD_KINDS,
    TIMEOUT_VARIABLE,
    VOTE_LABELS,
    DiffFile,
    DecisionConfig,
    DecisionQuestion,
    EndpointTransport,
    ProjectionInput,
    ResponseFileTransport,
    Threshold,
    Vote,
    aggregate,
    build_request,
    canonical_json,
    config_from_environment,
    decide,
    project_state,
    state_budget,
    threshold_for,
    threshold_variable,
)
from atelier_kernel import (
    DOMAIN_REJECTION_CODES,
    PROTOCOL_ERROR_CODES,
    APPROVED_PLAN_KEYS,
    BINARY_BYTE,
    CHECK_KEYS,
    DEV_NULL,
    GOAL_KEYS,
    PLAN_STEP_LINE,
    STEP_AGENT_DEFAULT,
    RESOLUTION_KEYS,
    RUN_REQUEST_KEYS,
    SCHEMA_VERSION,
    STEP_KEYS,
    BaselineEvidence,
    CheckClassification,
    CheckReceipt,
    CommandRequest,
    CommandRunner,
    Exit,
    Failure,
    FindingIdentity,
    GitRunner,
    GitResult,
    GoalProjection,
    GuardCheckEntry,
    GuardError,
    GuardReceipt,
    ImplementationInput,
    Pass,
    PathPolicyInput,
    evaluate_path_policy,
    RepoIdentity,
    RunRequest,
    TICKET_KEYS,
    TREE_IDENTITY_FIELDS,
    SubprocessCommandRunner,
    SubprocessGitRunner,
    Ticket,
    TicketCheck,
    Timeout,
    TreeIdentity,
    WorkspaceInput,
    WorkspaceRecord,
    certificate_mismatches,
    check_receipt_applies,
    classify_check,
    declared_checks,
    declared_final_checks,
    derive_steps,
    evaluate_implementation,
    evaluate_workspace,
    contain_step,
    finding_identity,
    goal_check,
    goal_final_check,
    is_binary_text,
    is_safe_repository_path,
    one_declared_repository,
    parse_certificate,
    parse_goal,
    parse_run_request,
    plan_projection_heading_defects,
    recheck_objective,
    parse_ticket_check,
    repositories,
    repository_named,
    review_targets,
    run_check,
    sha256_hex,
    ticket_document,
    validate_plan,
    workspace_of,
)
from atelier_pr_body import (
    EvidenceBundle,
    build_pr_body,
    verify_pr_body,
)

DOCUMENT_FILE = "run.json"

STAGING_DIR = "staging"

STAGED_REPORT_FILE = "report.md"
STAGED_CERTIFICATE_FILE = "certificate.json"
STAGED_CERTIFICATES_DIR = "certificates"

STAGED_PLAN_FILE = "plan.md"

STAGED_MANIFEST_FILE = "manifest.json"

STAGED_CANDIDATES_FILE = "candidates.json"

CONFIG_FILE = "config.json"

CONFIG_KEYS: Tuple[str, ...] = ("config", "sealed")

FROZEN_KEYS: Tuple[str, ...] = ("stateBytes", "stateBytesSecond", "thresholds", "timeoutSeconds")

INIT_PAYLOAD_KEYS: Tuple[str, ...] = (
    "approvedPlanSha256",
    "command",
    "config",
    "repos",
    "requestSha256",
)

INIT_REPO_KEYS: Tuple[str, ...] = ("name", "branch", "head")

LOCK_FILE = "run.lock"

STORE_FILES: Tuple[str, ...] = (DOCUMENT_FILE, CONFIG_FILE, LOCK_FILE)

RUN_DOCUMENT_KEYS: Tuple[str, ...] = (
    "schemaVersion",
    "runId",
    "repos",
    "request",
    "requestSha256",
    "approvedPlanText",
    "approvedPlanSha256",
    "goalText",
    "goalSha256",
    "coverageDecision",
    "workspaces",
    "state",
    "revision",
    "receipts",
    "attempts",
    "planDecision",
    "attempt",
    "sealedAttempts",
    "review",
    "refactor",
    "pendingOperation",
    "verdict",
)

RECEIPT_KEYS: Tuple[str, ...] = (
    "requestId",
    "payloadSha256",
    "revision",
    "from",
    "requested",
    "outcome",
    "code",
    "guard",
    "reason",
    "paths",
    "attemptRef",
    "artifactSha256",
    "createdAt",
    "decision",
    "operation",
    "state",
)

RECEIPT_OPTIONAL_KEYS: Tuple[str, ...] = ("state",)

STATE_NEXT: Mapping[str, str] = {
    "initialized": "baseline",
    "baselined": "implement-start",
    "implementation-open": "step-close",
    "implementation-recorded": "step-close",
    "guarded": "review-start",
    "refactor-open": "refactor-decide",
    "refactor-dispatched": "step-close",
    "review-open": "review-record",
    "review-recorded": "repair-open",
    "review-clean": "verify",
    "repair-open": "repair-start",
    "repair-dispatched": "step-close",
    "repair-recorded": "step-close",
    "fix-dispatched": "step-close",
    "verified": "complete",
    "completed": "none",
    "failed": "none",
}

DECISION_COMMANDS: Mapping[str, str] = {
    "coverage": "coverage-decide",
    "plan": "plan-decide",
    "operation": "operation-decide",
    "refactor": "refactor-decide",
}

REPO_KEYS: Tuple[str, ...] = ("name", "dir", "branch", "head")

WORKSPACE_KEYS: Tuple[str, ...] = ("repo", "branch", "baseCommit")

COVERAGE_QUESTION_ID = "goal-coverage"

COVERAGE_DECISION_KEYS: Tuple[str, ...] = (
    "questionId",
    "status",
    "goalSha256",
    "planSha256",
    "receiptRef",
    "escalation",
)

COVERAGE_DECISION_STATUSES: Tuple[str, ...] = ("pending", "allowed", "denied")

COVERAGE_RECEIPT_REF_KEYS: Tuple[str, ...] = ("requestId", "revision")

COVERAGE_ESCALATION_KEYS: Tuple[str, ...] = (
    "stage",
    "projections",
    "analyst",
)

GUARD_KEYS: Tuple[str, ...] = ("name", "status", "checks")

GUARD_CHECK_KEYS: Tuple[str, ...] = ("name", "status", "detail")

ATTEMPT_COUNTER_KEYS: Tuple[str, ...] = ("implementation", "repair", "review", "decision")

ANALYST_RECOMMENDATIONS: Tuple[str, ...] = ("allow", "deny")

ANALYST_VERIFICATIONS: Tuple[str, ...] = ("Verified", "Inferred", "Unverified")

ANALYST_ROW_KEYS: Tuple[str, ...] = (
    "questionId",
    "recommendation",
    "verification",
    "evidence",
    "rationale",
    "notCovered",
)

PLAN_CRITERIA: Mapping[str, str] = {
    "allow": "allow when the answer the plan needs stays inside the approved area and uses its approved check",
    "deny": "deny when the answer needs a path, a check or a scope the run did not approve",
}

COVERAGE_CRITERIA: Mapping[str, str] = {
    "allow": "allow when the steps of the approved plan cover every success criterion of the goal",
    "deny": "deny when a success criterion of the goal has no step of the approved plan covering it",
}

REFACTOR_CRITERIA: Mapping[str, str] = {
    "allow": "allow when this candidate is worth planning in this run",
    "deny": "deny when this candidate stays out of the refactor plan of this run",
}

RUN_STATES: Tuple[str, ...] = (
    "initialized",
    "baselined",
    "implementation-open",
    "implementation-recorded",
    "guarded",
    "refactor-open",
    "refactor-dispatched",
    "review-open",
    "review-recorded",
    "review-clean",
    "repair-open",
    "repair-dispatched",
    "repair-recorded",
    "fix-dispatched",
    "verified",
    "completed",
    "failed",
)

RECEIPT_OUTCOMES: Tuple[str, ...] = ("advanced", "rejected", "completed")

VERDICTS: Tuple[str, ...] = ("verified", "failed")

TERMINAL_STATES: Tuple[str, ...] = ("completed", "failed")

REVIEW_PASSES: int = 2

PUBLISHING_KINDS: Tuple[str, ...] = ("push", "open-pr")

PUBLISHED_STATUSES: Tuple[str, ...] = ("executed", "reconciled")

REVIEW_DIR = "review"

REFACTOR_DIR = "refactor"

IMPLEMENTATION_KIND: str = "implementation"

REPAIR_KIND: str = "repair"

REFACTOR_KIND: str = "refactor"

REFACTOR_CANDIDATES_FILE = "refactor-candidates.json"

REFACTOR_SELECTION_FILE = "refactor-selection.json"

REFACTOR_KEYS: Tuple[str, ...] = (
    "dir",
    "diffSpec",
    "baseHead",
    "ranges",
    "staging",
    "candidates",
    "decision",
    "selection",
    "planSha256",
    "status",
)

REFACTOR_STAGING_KEYS: Tuple[str, ...] = ("candidates", "plan", "manifest")

REFACTOR_RANGE_KEYS: Tuple[str, ...] = ("repo", "diffSpec", "baseHead")

REFACTOR_STATUSES: Tuple[str, ...] = ("open", "empty", "planned")

REFACTOR_CANDIDATE_KEYS: Tuple[str, ...] = ("id", "category", "priority", "evidence")

REFACTOR_PRIORITIES: Tuple[str, ...] = ("P1", "P2", "P3")

REFACTOR_CANDIDATE_ID = re.compile(r"RF-\d+\Z")

CANDIDATE_HEADING = re.compile(r"####\s+(?:\[(?P<id>[^\]]*)\]\s*)?(?P<title>.*)\Z")

CANDIDATE_EVIDENCE = "- Evidence:"

COMMIT_DESCRIPTOR_MAX_BYTES: int = 60


FIX_KIND: str = "fix"

FIX_MANIFEST_KEYS: Tuple[str, ...] = ("runId", "resolvedFindings", "steps")

FIX_STEP_KEYS: Tuple[str, ...] = ("repo", "dispatch", "seam", "allowedPaths", "contextPaths")

FINDING_IDENTITY_KEYS: Tuple[str, ...] = ("round", "repo", "id")

REPORT_SECTIONS: Tuple[str, ...] = (
    "State and evidence",
    "Changed files",
    "Flags and open questions",
    "Not verified",
)

REACHED_LINE = re.compile(r"^-\s+Reached:\s+(DONE|S7)([\s;]|$)")

WORKER_AGENT: str = "worker"


@dataclass(frozen=True)
class Outcome:
    """What one command leaves for the caller: the exit code and the document it prints."""

    status: int
    document: Any


@dataclass(frozen=True)
class Refusal:
    """A command that stops before it can commit, with a code of the vocabulary or none."""

    code: Optional[str]
    detail: str


@dataclass(frozen=True)
class MeasuredRepository:
    """The repository identity init measures and seals beside the approved one."""

    name: str
    directory: str
    branch: str
    head: str

    def identity(self) -> RepoIdentity:
        """Return the identity a run request is read against."""
        return RepoIdentity(self.name, self.branch)


def utc_now() -> str:
    """Return the current instant as a UTC timestamp, the clock boundary of this module."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def refuse(code: Optional[str], detail: str) -> Outcome:
    """Return the outcome of a command that stops without committing anything."""
    return Outcome(2, {"error": {"code": code, "detail": detail}})


def read_bytes(path: str) -> Union[Pass[bytes], Refusal]:
    """Return the bytes of a file, or the refusal that names why they cannot be read."""
    try:
        with open(path, "rb") as handle:
            return Pass(handle.read())
    except OSError as error:
        return Refusal(None, "cannot read " + path + ": " + str(error))


def read_text(path: str, label: str) -> Union[Pass[str], Refusal]:
    """Return the text of a file, or the refusal that names what it is not."""
    raw = read_bytes(path)
    if isinstance(raw, Refusal):
        return raw
    try:
        return Pass(raw.value.decode("utf-8"))
    except UnicodeDecodeError as error:
        return Refusal(None, label + " is not valid UTF-8: " + str(error))


def measure_repository(
    directory: str, git: GitRunner
) -> Union[Pass[MeasuredRepository], Refusal]:
    """Return the name, branch and HEAD of the repository the run is pointed at."""
    answers: List[str] = []
    for args in (
        ("rev-parse", "--show-toplevel"),
        ("rev-parse", "--abbrev-ref", "HEAD"),
        ("rev-parse", "HEAD"),
    ):
        result = git.run(args)
        if result.status != 0:
            return Refusal(
                None,
                "git "
                + " ".join(args)
                + " exited "
                + str(result.status)
                + ": "
                + result.stderr.strip(),
            )
        answers.append(result.stdout.strip())
    toplevel, branch, head = answers
    name = os.path.basename(toplevel.rstrip("/")) or toplevel
    return Pass(MeasuredRepository(name, os.path.realpath(directory), branch, head))


def request_sha256(manifest: Mapping[str, Any]) -> str:
    """Return the fingerprint of a run request: the sha256 of its canonical JSON."""
    return sha256_hex(canonical_json(manifest))


def document_core_sha256(document: Mapping[str, Any]) -> str:
    """Return the fingerprint of the state a receipt reached, without its receipts."""
    core = {
        key: document[key]
        for key in (
            "runId",
            "requestSha256",
            "approvedPlanSha256",
            "workspaces",
            "state",
            "revision",
        )
    }
    return sha256_hex(canonical_json(core))


def build_receipt(
    request_id: str,
    payload_sha256: str,
    revision: int,
    previous_state: Optional[str],
    requested: str,
    outcome: str,
    code: Optional[str],
    guard: Optional[Mapping[str, Any]],
    reason: str,
    paths: Tuple[str, ...],
    created_at: str,
) -> Dict[str, Any]:
    """Return the receipt one transition commits."""
    return {
        "requestId": request_id,
        "payloadSha256": payload_sha256,
        "revision": revision,
        "from": previous_state,
        "requested": requested,
        "outcome": outcome,
        "code": code,
        "guard": guard,
        "reason": reason,
        "paths": list(paths),
        "attemptRef": None,
        "artifactSha256": "",
        "createdAt": created_at,
        "decision": None,
        "operation": None,
    }


def initial_document(
    request: RunRequest,
    manifest: Mapping[str, Any],
    plan_text: str,
    goal_text: str,
    measured: Sequence[MeasuredRepository],
) -> Dict[str, Any]:
    """Return revision 1 of the run document, sealed from the approved artifacts."""
    plan_sha256 = sha256_hex(plan_text)
    goal_sha256 = sha256_hex(goal_text)
    return {
        "schemaVersion": SCHEMA_VERSION,
        "runId": request.runId,
        "repos": [
            {
                "name": entry.name,
                "dir": entry.directory,
                "branch": entry.branch,
                "head": entry.head,
            }
            for entry in measured
        ],
        "request": manifest,
        "requestSha256": request_sha256(manifest),
        "approvedPlanText": plan_text,
        "approvedPlanSha256": plan_sha256,
        "goalText": goal_text,
        "goalSha256": goal_sha256,
        "coverageDecision": initial_coverage_decision(goal_sha256, plan_sha256),
        "workspaces": [
            {
                "repo": workspace.repo,
                "branch": workspace.branch,
                "baseCommit": workspace.baseCommit,
            }
            for workspace in request.workspaces
        ],
        "state": "initialized",
        "revision": 1,
        "receipts": [],
        "attempts": {name: 0 for name in ATTEMPT_COUNTER_KEYS},
        "planDecision": None,
        "attempt": None,
        "sealedAttempts": {},
        "review": None,
        "refactor": None,
        "pendingOperation": None,
        "verdict": None,
    }


def write_text_atomic(run_dir: str, name: str, text: str) -> None:
    """Replace one file of the run directory atomically: a temporary file beside it, then a rename."""
    target = os.path.join(run_dir, name)
    descriptor, temporary = tempfile.mkstemp(
        prefix="." + os.path.basename(name) + ".", suffix=".tmp", dir=os.path.dirname(target)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def write_document(run_dir: str, document: Mapping[str, Any]) -> None:
    """Replace the run document atomically: a temporary file beside it, then a rename."""
    write_text_atomic(
        run_dir,
        DOCUMENT_FILE,
        json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
    )


def write_config(run_dir: str, sealed: Mapping[str, Any]) -> None:
    """Replace the frozen configuration atomically, in the canonical JSON it is read as."""
    write_text_atomic(run_dir, CONFIG_FILE, canonical_json(sealed) + "\n")


def commit_document(
    run_dir: str, document: Dict[str, Any], receipt: Dict[str, Any], state: str
) -> Dict[str, Any]:
    """Append the receipt, fingerprint the state it reached and replace the document."""
    updated = dict(document)
    updated["state"] = state
    updated["revision"] = receipt["revision"]
    updated["receipts"] = list(document["receipts"]) + [receipt]
    receipt["artifactSha256"] = document_core_sha256(updated)
    receipt["state"] = run_state_projection(updated)
    write_document(run_dir, updated)
    return receipt


def escalation_stage_name(escalation: Any) -> Optional[str]:
    """Return the stage one escalation record carries, or None when it carries none."""
    stage = escalation.get("stage") if _is_record(escalation) else None
    return stage if isinstance(stage, str) and stage != "" else None


def question_records(
    document: Mapping[str, Any]
) -> Tuple[Tuple[str, Any, bool], ...]:
    """Return the scope, the escalation record and the open flag of every question a run can owe."""
    coverage = document.get("coverageDecision")
    plan = document.get("planDecision")
    pending = document.get("pendingOperation")
    refactor = document.get("refactor")
    decision = refactor.get("decision") if _is_record(refactor) else None
    return (
        (
            "coverage",
            coverage.get("escalation") if _is_record(coverage) else None,
            _is_record(coverage) and coverage.get("status") == "pending",
        ),
        (
            "plan",
            plan.get("escalation") if _is_record(plan) else None,
            plan_questions_pending(document),
        ),
        (
            "operation",
            pending.get("escalation") if _is_record(pending) else None,
            _is_record(pending) and pending.get("result") is None,
        ),
        (
            "refactor",
            decision.get("escalation") if _is_record(decision) else None,
            _is_record(decision) and decision.get("closed") is not True,
        ),
    )


def open_escalation(document: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Return the scope and stage of the escalation still open, or None when every question is settled."""
    for scope, escalation, owed in question_records(document):
        if not owed:
            continue
        stage = escalation_stage_name(escalation) or str(escalation_record()["stage"])
        if stage != "authorized":
            return {"scope": scope, "stage": stage}
    return None


def attempt_projection(document: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Return the kind, the step numbers and the committed repositories of the open attempt."""
    attempt = document.get("attempt")
    if not _is_record(attempt):
        return None
    steps = attempt.get("steps")
    receipts = attempt.get("commitReceipts")
    numbers = sorted(
        row["number"]
        for row in (steps if isinstance(steps, list) else ())
        if _is_record(row) and _is_integer(row.get("number"))
    )
    repos = sorted(
        {
            row["repo"]
            for row in (receipts if isinstance(receipts, list) else ())
            if _is_record(row) and isinstance(row.get("repo"), str)
        }
    )
    return {"kind": attempt.get("kind"), "steps": numbers, "repos": repos}


def review_projection(document: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Return the round, the gate and the verdict of the sealed review, or None."""
    review = document.get("review")
    if not _is_record(review):
        return None
    return {
        "round": review.get("round"),
        "gate": review.get("gate"),
        "verdict": review.get("verdict"),
    }


def refactor_projection(document: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Return the status and the decision stage of the refactor stage, or None."""
    stage = document.get("refactor")
    if not _is_record(stage):
        return None
    decision = stage.get("decision")
    return {
        "status": stage.get("status"),
        "stage": escalation_stage_name(
            decision.get("escalation") if _is_record(decision) else None
        ),
    }


def pending_operation_projection(document: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Return the kind and the decision stage of the pending operation, or None."""
    pending = document.get("pendingOperation")
    if not _is_record(pending):
        return None
    request = pending.get("request")
    return {
        "kind": request.get("kind") if _is_record(request) else None,
        "stage": escalation_stage_name(pending.get("escalation")),
    }


def next_command(document: Mapping[str, Any], escalation: Optional[Mapping[str, Any]]) -> str:
    """Return the command the run admits: the decision that is open, or the command its state names."""
    if escalation is not None:
        return DECISION_COMMANDS[str(escalation["scope"])]
    state = str(document.get("state"))
    if state == "guarded":
        attempt = document.get("attempt")
        if (
            _is_record(attempt)
            and attempt.get("kind") == FIX_KIND
            and bool(attempt.get("commitReceipt"))
        ):
            return "verify"
        if len(committed_step_numbers(document)) < sealed_plan_length(document):
            return "implement-start"
        refactor = document.get("refactor")
        if not _is_record(refactor) or refactor.get("status") == "open":
            return "refactor-open"
    if state == "review-recorded":
        review = document.get("review")
        if _is_record(review) and review.get("round") == REVIEW_PASSES:
            return "repair-start"
    return STATE_NEXT.get(state, "none")


def run_state_projection(document: Mapping[str, Any]) -> Dict[str, Any]:
    """Return the projection of the run state that every write receipt and `status` print."""
    escalation = open_escalation(document)
    return {
        "runId": document.get("runId"),
        "state": document.get("state"),
        "revision": document.get("revision"),
        "attempt": attempt_projection(document),
        "planQuestions": "open" if plan_questions_pending(document) else "closed",
        "escalation": escalation,
        "refactor": refactor_projection(document),
        "review": review_projection(document),
        "pendingOperation": pending_operation_projection(document),
        "next": next_command(document, escalation),
    }


def init_payload(
    document: Mapping[str, Any],
    measured: Sequence[MeasuredRepository],
    frozen: Mapping[str, Any],
) -> Mapping[str, Any]:
    """Return what an init request means: the plan, the request, the measured repositories and the frozen values."""
    return {
        "command": "init",
        "approvedPlanSha256": document["approvedPlanSha256"],
        "config": dict(frozen),
        "requestSha256": document["requestSha256"],
        "repos": [
            {"name": entry.name, "branch": entry.branch, "head": entry.head}
            for entry in measured
        ],
    }


def sealed_config(
    document: Mapping[str, Any],
    measured: Sequence[MeasuredRepository],
    frozen: Mapping[str, Any],
) -> Dict[str, Any]:
    """Return the configuration a run freezes: the four values, and the payload whose hash seals them."""
    return {"config": dict(frozen), "sealed": dict(init_payload(document, measured, frozen))}


def decisions_required(document: Mapping[str, Any]) -> bool:
    """Return whether the run the request seals asks the decision seat a question of its own."""
    request = document.get("request")
    if not _is_record(request):
        return False
    return bool(request.get("planQuestions")) or bool(request.get("operations"))


def frozen_configuration(
    environ: Mapping[str, str]
) -> Union[Pass[Dict[str, Any]], Failure]:
    """Return the values a run freezes, or the rejection of a set that cannot be frozen.

    One threshold per family is frozen beside the two budgets and the timeout, and
    each pass declares its own budget: the second budget is strictly larger than the
    first, because a second pass over the same bytes would pay for noise.
    """
    config = config_from_environment(environ, use_response_file=True)
    if isinstance(config, Failure):
        return config
    first = state_budget(environ, 1)
    if isinstance(first, Failure):
        return first
    second = state_budget(environ, 2)
    if isinstance(second, Failure):
        return second
    if second.value <= first.value:
        return Failure(
            "DECISION_INVALID",
            STATE_BYTES_SECOND_VARIABLE
            + " must be greater than "
            + STATE_BYTES_VARIABLE
            + ", got "
            + str(second.value)
            + " and "
            + str(first.value),
        )
    return Pass(
        {
            "stateBytes": first.value,
            "stateBytesSecond": second.value,
            "thresholds": dict(config.value.thresholds),
            "timeoutSeconds": config.value.timeout_seconds,
        }
    )


def _frozen_shape(frozen: Any) -> str:
    """Return whether one frozen configuration carries the single legacy threshold or the families."""
    if not _is_record(frozen):
        return "none"
    legacy = "threshold" in frozen
    families = "thresholds" in frozen
    if legacy and families:
        return "both"
    if legacy:
        return "legacy"
    if families:
        return "families"
    return "none"


def normalized_frozen(frozen: Mapping[str, Any]) -> Union[Pass[Dict[str, Any]], Failure]:
    """Return one frozen configuration with the seven families, reading a legacy single threshold.

    A configuration frozen before the families existed carries one `threshold` for every
    family: it reads as that number for the seven. A number that is not finite and a
    document that carries both shapes at once cannot be read.
    """
    if _frozen_shape(frozen) == "both":
        return Failure("STORE_INCONSISTENT", "config carries both threshold and thresholds")
    if _frozen_shape(frozen) != "legacy":
        return Pass(dict(frozen))
    value = frozen.get("threshold")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return Failure(
            "STORE_INCONSISTENT", "config.threshold must be a finite number, got " + repr(value)
        )
    try:
        number = float(value)
    except OverflowError:
        return Failure(
            "STORE_INCONSISTENT", "config.threshold must be a finite number, got " + repr(value)
        )
    if not math.isfinite(number):
        return Failure(
            "STORE_INCONSISTENT", "config.threshold must be a finite number, got " + repr(value)
        )
    normalized = {key: item for key, item in frozen.items() if key != "threshold"}
    normalized["thresholds"] = {kind: number for kind in THRESHOLD_KINDS}
    return Pass(normalized)


def frozen_environment(frozen: Mapping[str, Any]) -> Dict[str, str]:
    """Return the frozen values under the names one decision reads them by.

    A configuration that carries no mapping under the families writes no number for
    them, so the recompute refuses it instead of quieting a corrupt file.
    """
    thresholds = frozen.get("thresholds")
    environ = {
        threshold_variable(kind): repr(
            thresholds.get(kind) if isinstance(thresholds, Mapping) else None
        )
        for kind in THRESHOLD_KINDS
    }
    environ[STATE_BYTES_VARIABLE] = str(frozen.get("stateBytes"))
    environ[STATE_BYTES_SECOND_VARIABLE] = str(frozen.get("stateBytesSecond"))
    environ[TIMEOUT_VARIABLE] = str(frozen.get("timeoutSeconds"))
    return environ


def validate_config(value: Any, document: Mapping[str, Any]) -> List[str]:
    """Return every defect the frozen configuration carries, empty when it is closed.

    The file is read against the document it belongs to: the four values are
    recomputed, the payload they seal is recomputed and hashed, and its hash must
    be the one revision 1 committed.
    """
    if not _is_record(value):
        return ["the frozen configuration is not a JSON object"]
    details: List[str] = []
    for key in _unknown_fields(value, CONFIG_KEYS):
        details.append("the frozen configuration carries the unknown field: " + key)
    for key in CONFIG_KEYS:
        if key not in value:
            details.append("the frozen configuration is missing the field: " + key)
    frozen = value.get("config")
    payload = value.get("sealed")
    resolved: Optional[Dict[str, Any]] = None
    if not _is_record(frozen):
        details.append("config must be a JSON object")
    else:
        normalized = normalized_frozen(frozen)
        if isinstance(normalized, Failure):
            details.append(normalized.detail)
        else:
            resolved = normalized.value
            for key in _unknown_fields(resolved, FROZEN_KEYS):
                details.append("config carries the unknown field: " + key)
            for key in FROZEN_KEYS:
                if key not in resolved:
                    details.append("config is missing the field: " + key)
            again = frozen_configuration(frozen_environment(resolved))
            if isinstance(again, Failure):
                details.append(again.detail)
            elif canonical_json(again.value) != canonical_json(resolved):
                details.append("config does not hold the four frozen values")
    if not _is_record(payload):
        details.append("sealed must be a JSON object")
        return details
    for key in _unknown_fields(payload, INIT_PAYLOAD_KEYS):
        details.append("sealed carries the unknown field: " + key)
    for key in INIT_PAYLOAD_KEYS:
        if key not in payload:
            details.append("sealed is missing the field: " + key)
    if payload.get("command") != "init":
        details.append("sealed is not an init payload")
    sealed_config = payload.get("config")
    if resolved is None or _frozen_shape(sealed_config) != _frozen_shape(frozen):
        details.append("sealed does not carry the frozen values")
    else:
        sealed_normalized = normalized_frozen(sealed_config)
        if isinstance(sealed_normalized, Failure) or canonical_json(
            sealed_normalized.value
        ) != canonical_json(resolved):
            details.append("sealed does not carry the frozen values")
    repos = document.get("repos")
    sealed_repos = payload.get("repos")
    if not isinstance(repos, list) or not repos:
        details.append("the run document carries no repository")
    elif not isinstance(sealed_repos, list) or not sealed_repos:
        details.append("sealed.repos must be a non-empty array of JSON objects")
    else:
        for index, entry in enumerate(sealed_repos):
            label = "sealed.repos[" + str(index) + "]"
            if not _is_record(entry):
                details.append(label + " must be a JSON object")
                continue
            for key in _unknown_fields(entry, INIT_REPO_KEYS):
                details.append(label + " carries the unknown field: " + key)
            for key in INIT_REPO_KEYS:
                if key not in entry:
                    details.append(label + " is missing the field: " + key)
        if len(sealed_repos) != len(repos):
            details.append("sealed does not carry the repositories of the run")
        else:
            for entry, repo in zip(sealed_repos, repos):
                if not _is_record(entry) or not _is_record(repo):
                    continue
                if entry.get("name") != repo.get("name") or entry.get("branch") != repo.get("branch"):
                    details.append("sealed does not carry the repository of the run")
    receipts = document.get("receipts")
    first = receipts[0] if isinstance(receipts, list) and receipts else None
    if not _is_record(first):
        details.append("the run document carries no first receipt to seal the configuration")
    elif sha256_hex(canonical_json(payload)) != first.get("payloadSha256"):
        details.append("the sealed payload is not the one revision 1 committed")
    return details


def read_config(
    run_dir: str, document: Mapping[str, Any]
) -> Union[Pass[Dict[str, Any]], Failure]:
    """Return the values the run froze, or the refusal that reads nothing."""
    path = os.path.join(run_dir, CONFIG_FILE)
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as error:
        return Failure("STORE_INCONSISTENT", "cannot read " + path + ": " + str(error))
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return Failure(
            "STORE_INCONSISTENT", "the frozen configuration is not valid JSON: " + str(error)
        )
    defects = validate_config(parsed, document)
    if defects:
        return Failure(
            "STORE_INCONSISTENT",
            "the frozen configuration is corrupt: " + "; ".join(defects),
        )
    if (canonical_json(parsed) + "\n").encode("utf-8") != raw:
        return Failure(
            "STORE_INCONSISTENT", "the frozen configuration is not canonical JSON"
        )
    normalized = normalized_frozen(parsed["config"])
    if isinstance(normalized, Failure):
        return normalized
    return Pass(normalized.value)


def decision_environment(
    run_dir: str, document: Mapping[str, Any]
) -> Union[Pass[Dict[str, str]], Failure]:
    """Return the environment one decision reads: the frozen values, and the endpoint it resolves now."""
    environ = dict(os.environ)
    if not os.path.exists(os.path.join(run_dir, CONFIG_FILE)):
        return Pass(environ)
    frozen = read_config(run_dir, document)
    if isinstance(frozen, Failure):
        return frozen
    environ.update(frozen_environment(frozen.value))
    return Pass(environ)


@dataclass(frozen=True)
class DecisionPass:
    """What one pass of a question is admitted with: its config, its budget and its threshold."""

    config: DecisionConfig
    budget: int
    threshold: Threshold


def decision_pass(
    run_dir: str,
    document: Mapping[str, Any],
    pass_number: int,
    response_file: Optional[str],
    kind: str = PLAN_KIND,
) -> Union[Pass[DecisionPass], Failure]:
    """Return the admission of one pass: the environment, the budget, the config and the threshold."""
    environment = decision_environment(run_dir, document)
    if isinstance(environment, Failure):
        return environment
    budget = state_budget(environment.value, pass_number)
    if isinstance(budget, Failure):
        return budget
    config = config_from_environment(environment.value, response_file is not None)
    if isinstance(config, Failure):
        return config
    threshold = threshold_for(config.value, kind)
    if isinstance(threshold, Failure):
        return threshold
    return Pass(DecisionPass(config.value, budget.value, threshold.value))


class LockHeld(Exception):
    """The run lock is taken by another writer."""


@contextmanager
def run_lock(run_dir: str) -> Iterator[None]:
    """Hold the run lock for the mutation under way, or report the writer that holds it."""
    path = os.path.join(run_dir, LOCK_FILE)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        raise LockHeld(path)
    try:
        os.write(descriptor, (str(os.getpid()) + "\n").encode("utf-8"))
        yield
    finally:
        os.close(descriptor)
        try:
            os.unlink(path)
        except OSError:
            pass


def _is_record(value: Any) -> bool:
    """Return whether a JSON value is a document."""
    return isinstance(value, dict)


def _is_integer(value: Any) -> bool:
    """Return whether a JSON value is an integer and not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_sha256(value: Any) -> bool:
    """Return whether a JSON value is a sha256, in lowercase hex."""
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _unknown_fields(record: Mapping[str, Any], allowed: Tuple[str, ...]) -> Tuple[str, ...]:
    """Return the keys of a document the closed schema does not know."""
    return tuple(key for key in record if key not in allowed)


def _validate_record(
    value: Any, label: str, keys: Tuple[str, ...], details: List[str]
) -> None:
    """Record every defect of a record whose exact keys carry non-empty strings."""
    if not _is_record(value):
        details.append(label + " must be a JSON object")
        return
    for key in _unknown_fields(value, keys):
        details.append(label + " carries the unknown field: " + key)
    for key in keys:
        entry = value.get(key)
        if not isinstance(entry, str) or entry == "":
            details.append(label + "." + key + " must be a non-empty string")


def _validate_guard(value: Any, label: str, details: List[str]) -> None:
    """Record every defect of the guard a receipt carries."""
    if value is None:
        return
    if not _is_record(value):
        details.append(label + " must be a JSON object or null")
        return
    for key in _unknown_fields(value, GUARD_KEYS):
        details.append(label + " carries the unknown field: " + key)
    for key in GUARD_KEYS:
        if key not in value:
            details.append(label + " is missing the field: " + key)
    if not isinstance(value.get("name"), str) or value.get("name") == "":
        details.append(label + ".name must be a non-empty string")
    if value.get("status") not in ("passed", "failed"):
        details.append(label + ".status must be passed or failed")
    checks = value.get("checks")
    if not isinstance(checks, list):
        details.append(label + ".checks must be an array")
        return
    for index, entry in enumerate(checks):
        _validate_record(entry, label + ".checks[" + str(index) + "]", GUARD_CHECK_KEYS, details)


def _validate_receipt(value: Any, label: str, details: List[str]) -> None:
    """Record every defect of one receipt of the document."""
    if not _is_record(value):
        details.append(label + " must be a JSON object")
        return
    for key in _unknown_fields(value, RECEIPT_KEYS):
        details.append(label + " carries the unknown field: " + key)
    for key in (name for name in RECEIPT_KEYS if name not in RECEIPT_OPTIONAL_KEYS):
        if key not in value:
            details.append(label + " is missing the field: " + key)
    if not isinstance(value.get("requestId"), str) or value.get("requestId") == "":
        details.append(label + ".requestId must be a non-empty string")
    if not _is_sha256(value.get("payloadSha256")):
        details.append(label + ".payloadSha256 must be a sha256 in lowercase hex")
    if not _is_integer(value.get("revision")) or value.get("revision") < 1:
        details.append(label + ".revision must be a positive integer")
    if value.get("from") is not None and not isinstance(value.get("from"), str):
        details.append(label + ".from must be a state name or null")
    if not isinstance(value.get("requested"), str) or value.get("requested") == "":
        details.append(label + ".requested must be a non-empty string")
    if value.get("outcome") not in RECEIPT_OUTCOMES:
        details.append(label + ".outcome must be one of " + ", ".join(RECEIPT_OUTCOMES))
    code = value.get("code")
    if code is not None and code not in DOMAIN_REJECTION_CODES + PROTOCOL_ERROR_CODES:
        details.append(label + ".code is not a code of the vocabulary: " + repr(code))
    _validate_guard(value.get("guard"), label + ".guard", details)
    if not isinstance(value.get("reason"), str):
        details.append(label + ".reason must be a string")
    paths = value.get("paths")
    if not isinstance(paths, list) or not all(
        isinstance(path, str) and is_safe_repository_path(path) for path in paths
    ):
        details.append(label + ".paths must be an array of repository paths")
    if value.get("attemptRef") is not None and not _is_record(value.get("attemptRef")):
        details.append(label + ".attemptRef must be a JSON object or null")
    if not _is_sha256(value.get("artifactSha256")):
        details.append(label + ".artifactSha256 must be a sha256 in lowercase hex")
    if not isinstance(value.get("createdAt"), str) or value.get("createdAt") == "":
        details.append(label + ".createdAt must be a non-empty string")
    if value.get("decision") is not None and not _is_record(value.get("decision")):
        details.append(label + ".decision must be a JSON object or null")
    if value.get("operation") is not None and not _is_record(value.get("operation")):
        details.append(label + ".operation must be a JSON object or null")
    if "state" in value and not _is_record(value.get("state")):
        details.append(label + ".state must be a JSON object")


def _validate_escalation(value: Any, label: str, details: List[str]) -> None:
    """Record every defect of the escalation record one question carries."""
    if not _is_record(value):
        details.append(label + " must be a JSON object")
        return
    for key in _unknown_fields(value, COVERAGE_ESCALATION_KEYS):
        details.append(label + " carries the unknown field: " + key)
    for key in COVERAGE_ESCALATION_KEYS:
        if key not in value:
            details.append(label + " is missing the field: " + key)
    if not isinstance(value.get("stage"), str) or value.get("stage") == "":
        details.append(label + ".stage must be a non-empty string")
    if not isinstance(value.get("projections"), list):
        details.append(label + ".projections must be an array")
    if value.get("analyst") is not None and not _is_record(value.get("analyst")):
        details.append(label + ".analyst must be a JSON object or null")


def _validate_receipt_ref(value: Any, label: str, details: List[str]) -> None:
    """Record every defect of the reference to the coverage receipt, when there is one."""
    if value is None:
        return
    if not _is_record(value):
        details.append(label + " must be a JSON object or null")
        return
    for key in _unknown_fields(value, COVERAGE_RECEIPT_REF_KEYS):
        details.append(label + " carries the unknown field: " + key)
    if not isinstance(value.get("requestId"), str) or value.get("requestId") == "":
        details.append(label + ".requestId must be a non-empty string")
    if not _is_integer(value.get("revision")) or value.get("revision") < 1:
        details.append(label + ".revision must be a positive integer")


def _validate_coverage_decision(
    value: Any, goal_sha256: Any, plan_sha256: Any, details: List[str]
) -> None:
    """Record every defect of the coverage record that opens or closes the run."""
    label = "coverageDecision"
    if not _is_record(value):
        details.append(label + " must be a JSON object")
        return
    for key in _unknown_fields(value, COVERAGE_DECISION_KEYS):
        details.append(label + " carries the unknown field: " + key)
    for key in COVERAGE_DECISION_KEYS:
        if key not in value:
            details.append(label + " is missing the field: " + key)
    if value.get("questionId") != COVERAGE_QUESTION_ID:
        details.append(label + ".questionId must be " + COVERAGE_QUESTION_ID)
    if value.get("status") not in COVERAGE_DECISION_STATUSES:
        details.append(
            label + ".status must be one of " + ", ".join(COVERAGE_DECISION_STATUSES)
        )
    if not _is_sha256(value.get("goalSha256")):
        details.append(label + ".goalSha256 must be a sha256 in lowercase hex")
    elif value.get("goalSha256") != goal_sha256:
        details.append(label + ".goalSha256 does not match the sha256 of the sealed goal")
    if not _is_sha256(value.get("planSha256")):
        details.append(label + ".planSha256 must be a sha256 in lowercase hex")
    elif value.get("planSha256") != plan_sha256:
        details.append(label + ".planSha256 does not match the sha256 of the approved plan")
    _validate_receipt_ref(value.get("receiptRef"), label + ".receiptRef", details)
    _validate_escalation(value.get("escalation"), label + ".escalation", details)


def _validate_refactor_ranges(ranges: Any, details: List[str]) -> None:
    """Record every defect of the per-repository ranges a refactor stage seals."""
    if not isinstance(ranges, list) or ranges == []:
        details.append("refactor.ranges must be a non-empty array of JSON objects")
        return
    for index, row in enumerate(ranges):
        label = "refactor.ranges[" + str(index) + "]"
        if not _is_record(row):
            details.append(label + " must be a JSON object")
            continue
        for key in _unknown_fields(row, REFACTOR_RANGE_KEYS):
            details.append(label + " carries the unknown field: " + key)
        for key in REFACTOR_RANGE_KEYS:
            entry = row.get(key)
            if not isinstance(entry, str) or entry == "":
                details.append(label + "." + key + " must be a non-empty string")


def _validate_refactor(value: Any, details: List[str]) -> None:
    """Record every defect of the record the refactor stage of a run seals."""
    if value is None:
        return
    if not _is_record(value):
        details.append("refactor must be a JSON object or null")
        return
    for key in _unknown_fields(value, REFACTOR_KEYS):
        details.append("refactor carries the unknown field: " + key)
    for key in REFACTOR_KEYS:
        if key == "ranges":
            continue
        if key not in value:
            details.append("refactor is missing the field: " + key)
    directory = value.get("dir")
    if not isinstance(directory, str) or directory == "":
        details.append("refactor.dir must be a non-empty string")
    ranges = value.get("ranges")
    for key in ("diffSpec", "baseHead"):
        entry = value.get(key)
        if ranges is None:
            if not isinstance(entry, str) or entry == "":
                details.append("refactor." + key + " must be a non-empty string")
        elif entry is not None and (not isinstance(entry, str) or entry == ""):
            details.append("refactor." + key + " must be null or a non-empty string")
    if ranges is not None:
        _validate_refactor_ranges(ranges, details)
    staging = value.get("staging")
    if not _is_record(staging):
        details.append("refactor.staging must be a JSON object")
    else:
        for key in REFACTOR_STAGING_KEYS:
            entry = staging.get(key)
            if not isinstance(entry, str) or entry == "":
                details.append("refactor.staging." + key + " must be a non-empty string")
    if value.get("status") not in REFACTOR_STATUSES:
        details.append(
            "refactor.status must be one of " + ", ".join(REFACTOR_STATUSES)
        )
    candidates = value.get("candidates")
    if candidates is not None and not isinstance(candidates, list):
        details.append("refactor.candidates must be an array or null")
    elif isinstance(candidates, list):
        for index, row in enumerate(candidates):
            _validate_record(
                row,
                "refactor.candidates[" + str(index) + "]",
                REFACTOR_CANDIDATE_KEYS,
                details,
            )
    for key in ("decision", "selection"):
        if value.get(key) is not None and not _is_record(value.get(key)):
            details.append("refactor." + key + " must be a JSON object or null")
    plan_sha256 = value.get("planSha256")
    if plan_sha256 is not None and not _is_sha256(plan_sha256):
        details.append("refactor.planSha256 must be null or a sha256 in lowercase hex")


def _validate_workspace_lists(value: Mapping[str, Any], details: List[str]) -> None:
    """Record every defect of the repositories and workspaces the run document seals."""
    repos = value.get("repos")
    workspaces = value.get("workspaces")
    if not isinstance(repos, list) or not repos:
        details.append("repos must be a non-empty array of JSON objects")
        repos = []
    else:
        for index, repo in enumerate(repos):
            _validate_record(repo, "repos[" + str(index) + "]", REPO_KEYS, details)
    if not isinstance(workspaces, list) or not workspaces:
        details.append("workspaces must be a non-empty array of JSON objects")
        workspaces = []
    else:
        for index, workspace in enumerate(workspaces):
            _validate_record(workspace, "workspaces[" + str(index) + "]", WORKSPACE_KEYS, details)
    names = [repo.get("name") for repo in repos if _is_record(repo)]
    if len(set(names)) != len(names):
        details.append("repos repeat a repository name")
    declared = [workspace.get("repo") for workspace in workspaces if _is_record(workspace)]
    if len(set(declared)) != len(declared):
        details.append("workspaces repeat a repository name")
    if repos and workspaces and len(repos) != len(workspaces):
        details.append("repos and workspaces do not carry the same repositories")
    for index, (repo, workspace) in enumerate(zip(repos, workspaces)):
        if not _is_record(repo) or not _is_record(workspace):
            continue
        if repo.get("name") != workspace.get("repo"):
            details.append(
                "repos[" + str(index) + "].name does not match workspaces[" + str(index) + "].repo"
            )
        if repo.get("branch") != workspace.get("branch"):
            details.append(
                "repos[" + str(index) + "].branch does not match workspaces[" + str(index) + "].branch"
            )


def validate_document(value: Any) -> List[str]:
    """Return every defect the run document carries, empty when the document is closed.

    The whole document is read on every access: an unknown key, a missing key, a
    bad type, a hash that does not match what it seals or a receipt that leaves
    the monotonic order is a defect of the store, never a value to repair.
    """
    if not _is_record(value):
        return ["the run document is not a JSON object"]
    details: List[str] = []
    for key in _unknown_fields(value, RUN_DOCUMENT_KEYS):
        details.append("the run document carries the unknown field: " + key)
    for key in RUN_DOCUMENT_KEYS:
        if key not in value:
            details.append("the run document is missing the field: " + key)
    if value.get("schemaVersion") != SCHEMA_VERSION:
        details.append(
            "schemaVersion must be exactly "
            + str(SCHEMA_VERSION)
            + ", got "
            + repr(value.get("schemaVersion"))
        )
    if not isinstance(value.get("runId"), str) or value.get("runId") == "":
        details.append("runId must be a non-empty string")
    _validate_workspace_lists(value, details)
    request = value.get("request")
    if not _is_record(request):
        details.append("request must be a JSON object")
    elif value.get("requestSha256") != request_sha256(request):
        details.append("requestSha256 does not match the sha256 of the sealed request")
    plan_text = value.get("approvedPlanText")
    if not isinstance(plan_text, str):
        details.append("approvedPlanText must be a string")
    elif value.get("approvedPlanSha256") != sha256_hex(plan_text):
        details.append("approvedPlanSha256 does not match the sha256 of the approved plan")
    goal_text = value.get("goalText")
    if not isinstance(goal_text, str):
        details.append("goalText must be a string")
    elif value.get("goalSha256") != sha256_hex(goal_text):
        details.append("goalSha256 does not match the sha256 of the sealed goal")
    _validate_coverage_decision(
        value.get("coverageDecision"),
        value.get("goalSha256"),
        value.get("approvedPlanSha256"),
        details,
    )
    if value.get("state") not in RUN_STATES:
        details.append("state is not a state of the workflow: " + repr(value.get("state")))
    revision = value.get("revision")
    if not _is_integer(revision) or revision < 1:
        details.append("revision must be a positive integer")
    receipts = value.get("receipts")
    if not isinstance(receipts, list):
        details.append("receipts must be an array")
        receipts = []
    if not receipts:
        details.append("the run document carries no receipt")
    for index, receipt in enumerate(receipts):
        _validate_receipt(receipt, "receipts[" + str(index) + "]", details)
    revisions = [
        receipt.get("revision")
        for receipt in receipts
        if _is_record(receipt) and _is_integer(receipt.get("revision"))
    ]
    request_ids = [
        receipt.get("requestId") for receipt in receipts if _is_record(receipt)
    ]
    if len(set(request_ids)) != len(request_ids):
        details.append("receipts repeat a request id")
    if revisions != sorted(set(revisions)):
        details.append("receipt revisions are not strictly increasing: " + repr(revisions))
    if revisions and _is_integer(revision) and revision != revisions[-1]:
        details.append(
            "revision is "
            + str(revision)
            + " and the last receipt is at revision "
            + str(revisions[-1])
        )
    attempts = value.get("attempts")
    if not _is_record(attempts):
        details.append("attempts must be a JSON object")
    else:
        for key in _unknown_fields(attempts, ATTEMPT_COUNTER_KEYS):
            details.append("attempts carries the unknown field: " + key)
        for key in ATTEMPT_COUNTER_KEYS:
            if not _is_integer(attempts.get(key)) or attempts.get(key) < 0:
                details.append("attempts." + key + " must be a non-negative integer")
    for key in ("planDecision", "attempt", "review", "pendingOperation"):
        if value.get(key) is not None and not _is_record(value.get(key)):
            details.append(key + " must be a JSON object or null")
    sealed_attempts = value.get("sealedAttempts")
    if not _is_record(sealed_attempts):
        details.append("sealedAttempts must be a JSON object")
    else:
        for kind, record in sealed_attempts.items():
            if not _is_record(record):
                details.append("sealedAttempts." + str(kind) + " must be a JSON object")
    _validate_refactor(value.get("refactor"), details)
    verdict = value.get("verdict")
    if verdict is not None and verdict not in VERDICTS:
        details.append("verdict must be null, verified or failed, got " + repr(verdict))
    return details


def read_document(run_dir: str) -> Union[Pass[Optional[Dict[str, Any]]], Failure]:
    """Return the document a run directory holds, or the refusal that reads nothing."""
    path = os.path.join(run_dir, DOCUMENT_FILE)
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except FileNotFoundError:
        return Pass(None)
    except OSError as error:
        return Failure(None, "cannot read " + path + ": " + str(error))
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return Failure("STORE_INCONSISTENT", "the run document is not valid JSON: " + str(error))
    defects = validate_document(document)
    if defects:
        return Failure(
            "STORE_INCONSISTENT", "the run document is corrupt: " + "; ".join(defects)
        )
    if os.path.exists(os.path.join(run_dir, CONFIG_FILE)) or decisions_required(document):
        frozen = read_config(run_dir, document)
        if isinstance(frozen, Failure):
            return frozen
    return Pass(document)


def stored_receipt(
    document: Mapping[str, Any], request_id: str
) -> Optional[Mapping[str, Any]]:
    """Return the receipt the document already holds for a request id, when it holds one."""
    for receipt in document.get("receipts", []):
        if receipt.get("requestId") == request_id:
            return receipt
    return None


def revision_conflict(
    expected_revision: int, current_revision: int
) -> Optional[Failure]:
    """Return the refusal of a caller that assumed another revision, or None when the two agree."""
    if expected_revision == current_revision:
        return None
    return Failure(
        "REVISION_CONFLICT",
        "expected revision "
        + str(expected_revision)
        + ", the run document is at revision "
        + str(current_revision),
    )


def resolve_request(
    document: Optional[Dict[str, Any]],
    request_id: str,
    payload_sha256: str,
    expected_revision: int,
) -> Union[Pass[Optional[Mapping[str, Any]]], Failure]:
    """Return the receipt a replay returns, or None when the caller may commit.

    The request id is resolved before the expected revision, so a replay of a
    committed request never depends on the revision the caller assumed.
    """
    if document is not None:
        previous = stored_receipt(document, request_id)
        if previous is not None:
            if previous.get("payloadSha256") != payload_sha256:
                return Failure(
                    "REQUEST_ID_CONFLICT",
                    "request id " + request_id + " was already committed with another payload",
                )
            return Pass(previous)
    current_revision = 0 if document is None else document["revision"]
    conflict = revision_conflict(expected_revision, current_revision)
    if conflict is not None:
        return conflict
    return Pass(None)


def command_init(
    run_dir: str,
    repos: Sequence[str],
    request_path: str,
    plan_path: str,
    goal_path: str,
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Create revision 1 of a run document, or refuse the invocation that asked for it."""
    if not os.path.isdir(run_dir):
        return refuse(None, "the run directory does not exist: " + run_dir)
    for directory in repos:
        if not os.path.isdir(directory):
            return refuse(None, "the repository directory does not exist: " + directory)
    plan = read_bytes(plan_path)
    if isinstance(plan, Refusal):
        return refuse(plan.code, plan.detail)
    plan_text = read_text(plan_path, "the approved plan")
    if isinstance(plan_text, Refusal):
        return refuse(plan_text.code, plan_text.detail)
    goal = read_bytes(goal_path)
    if isinstance(goal, Refusal):
        return refuse(goal.code, goal.detail)
    goal_text = read_text(goal_path, "the goal")
    if isinstance(goal_text, Refusal):
        return refuse(goal_text.code, goal_text.detail)
    request_text = read_text(request_path, "the run request")
    if isinstance(request_text, Refusal):
        return refuse(request_text.code, request_text.detail)
    measured: List[MeasuredRepository] = []
    for directory in repos:
        entry = measure_repository(directory, SubprocessGitRunner(directory))
        if isinstance(entry, Refusal):
            return refuse(entry.code, entry.detail)
        measured.append(entry.value)
    names = [entry.name for entry in measured]
    if len(set(names)) != len(names):
        return refuse(
            "TICKET_INVALID", "the same repository is measured more than once: " + ", ".join(names)
        )
    parsed = parse_run_request(
        request_text.value,
        plan.value,
        goal.value,
        tuple(entry.identity() for entry in measured),
    )
    if isinstance(parsed, Failure):
        return refuse(parsed.code, parsed.detail)
    refused = plan_projection_heading_defects(plan_text.value)
    if refused is not None:
        return refuse(refused.code, refused.detail)
    manifest = json.loads(request_text.value)
    if "resolvedFindings" in manifest:
        return refuse(
            "TICKET_INVALID", "the run request that opens a run declares no resolvedFindings"
        )
    by_name = {entry.name: entry for entry in measured}
    for workspace in parsed.value.workspaces:
        head = by_name[workspace.repo].head
        if workspace.baseCommit != head:
            return refuse(
                "WORKSPACE_MISMATCH",
                "repository "
                + workspace.repo
                + " carries HEAD "
                + head
                + ", the request declares baseCommit "
                + workspace.baseCommit,
            )
    ordered = tuple(by_name[workspace.repo] for workspace in parsed.value.workspaces)
    document = initial_document(
        parsed.value, manifest, plan_text.value, goal_text.value, ordered
    )
    resolved_config = frozen_configuration(os.environ)
    if isinstance(resolved_config, Failure):
        return refuse(resolved_config.code, resolved_config.detail)
    frozen = resolved_config.value
    try:
        with run_lock(run_dir):
            return initialize(
                run_dir,
                document,
                ordered,
                frozen,
                request_id,
                expected_revision,
                created_at,
            )
    except LockHeld:
        return refuse(
            "RUN_BUSY", "another writer holds " + os.path.join(run_dir, LOCK_FILE)
        )


def initialize(
    run_dir: str,
    document: Dict[str, Any],
    measured: Sequence[MeasuredRepository],
    frozen: Mapping[str, Any],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Commit revision 1 under the lock, or return the receipt the request already has."""
    payload_sha256 = sha256_hex(canonical_json(init_payload(document, measured, frozen)))
    current = read_document(run_dir)
    if isinstance(current, Failure):
        return refuse(current.code, current.detail)
    resolved = resolve_request(current.value, request_id, payload_sha256, expected_revision)
    if isinstance(resolved, Failure):
        return refuse(resolved.code, resolved.detail)
    if resolved.value is not None:
        return Outcome(0, resolved.value)
    if current.value is not None:
        return refuse(
            "REVISION_CONFLICT",
            "revision 1 of this run is already committed in "
            + os.path.join(run_dir, DOCUMENT_FILE),
        )
    write_config(run_dir, sealed_config(document, measured, frozen))
    receipt = build_receipt(
        request_id,
        payload_sha256,
        1,
        None,
        "init",
        "advanced",
        None,
        None,
        "the run document was created from the approved plan and the run request",
        (),
        created_at,
    )
    commit_document(run_dir, document, receipt, "initialized")
    return Outcome(0, receipt)


def projection_text(value: Any) -> str:
    """Return one value of a state projection as the one token a status row spells for it."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ",".join(projection_text(entry) for entry in value) if value else "none"
    return str(value)


def projection_rows(projection: Mapping[str, Any]) -> Tuple[str, ...]:
    """Return the text rows of one state projection, each nested field under the key that holds it."""
    rows: List[str] = []
    for key, value in projection.items():
        if _is_record(value):
            for inner, entry in value.items():
                rows.append(key + "." + inner + "=" + projection_text(entry))
        else:
            rows.append(key + "=" + projection_text(value))
    return tuple(rows)


def command_status(run_dir: str, as_json: bool) -> Outcome:
    """Read the run document without writing it, or refuse the store that cannot be read."""
    if not os.path.isdir(run_dir):
        return refuse(None, "the run directory does not exist: " + run_dir)
    current = read_document(run_dir)
    if isinstance(current, Failure):
        return refuse(current.code, current.detail)
    if current.value is None:
        return refuse(None, "there is no run document in " + run_dir)
    document = current.value
    if as_json:
        return Outcome(0, document)
    return Outcome(
        0,
        "\n".join(projection_rows(run_state_projection(document))) + "\n",
    )


def _declared_workspaces(
    document: Mapping[str, Any]
) -> Union[Pass[Tuple[Tuple[Mapping[str, Any], Mapping[str, Any]], ...]], Failure]:
    """Return every declared repository with its workspace, or the first workspace the run misses."""
    pairs: List[Tuple[Mapping[str, Any], Mapping[str, Any]]] = []
    for repo in repositories(document):
        workspace = workspace_of(document, str(repo.get("name")))
        if isinstance(workspace, Failure):
            return workspace
        pairs.append((repo, workspace.value))
    return Pass(tuple(pairs))


def declared_repository_rows(
    document: Mapping[str, Any]
) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return one row per declared repository: its branch, its head and the base commit of the run."""
    walked = _declared_workspaces(document)
    if isinstance(walked, Failure):
        return walked
    if not walked.value:
        return Failure("STORE_INCONSISTENT", "the run declares no repository to project")
    return Pass(
        tuple(
            {
                "repo": str(repo.get("name")),
                "branch": str(repo["branch"]),
                "head": str(repo["head"]),
                "baseCommit": str(workspace["baseCommit"]),
            }
            for repo, workspace in walked.value
        )
    )


def check_row(check: TicketCheck) -> Dict[str, Any]:
    """Return the closed row a request names one check by."""
    return {"argv": list(check.argv), "cwd": check.cwd, "timeoutMs": check.timeoutMs}


def baseline_payload(
    document: Mapping[str, Any], checks: Mapping[str, TicketCheck]
) -> Union[Mapping[str, Any], Failure]:
    """Return what a baseline request means: the check of every sealed repository on its own base."""
    rows = declared_repository_rows(document)
    if isinstance(rows, Failure):
        return rows
    if len(rows.value) == 1:
        row = rows.value[0]
        return {
            "command": "baseline",
            "check": check_row(checks[str(row["repo"])]),
            "baseCommit": row["baseCommit"],
            "head": row["head"],
        }
    return {
        "command": "baseline",
        "repositories": [
            dict(row, check=check_row(checks[str(row["repo"])])) for row in rows.value
        ],
    }


def heads_payload(
    command: str, document: Mapping[str, Any]
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the fingerprint payload of a request over the head every declared repository carries."""
    declared = repositories(document)
    if not declared:
        return Failure("STORE_INCONSISTENT", "the run declares no repository to " + command)
    if len(declared) == 1:
        return Pass({"command": command, "head": declared[0]["head"]})
    return Pass(
        {
            "command": command,
            "repositories": [
                {"repo": str(repo.get("name")), "head": repo["head"]} for repo in declared
            ],
        }
    )


def goal_projection(document: Mapping[str, Any]) -> Union[Pass[GoalProjection], Failure]:
    """Return the goal the run sealed, read from the one goal text the document carries."""
    goal_text = document.get("goalText")
    if not isinstance(goal_text, str):
        return Failure("STORE_INCONSISTENT", "the run document carries no goal text")
    parsed = parse_goal(goal_text)
    if isinstance(parsed, Failure):
        return Failure("STORE_INCONSISTENT", "the sealed goal does not parse: " + parsed.detail)
    return parsed


def _approved_check_map(
    document: Mapping[str, Any],
    resolve: Callable[
        [GoalProjection, Sequence[str]],
        Union[Pass[Tuple[Tuple[str, TicketCheck], ...]], Failure],
    ],
) -> Union[Pass[Mapping[str, TicketCheck]], Failure]:
    """Return the check every declared repository of the run resolves to, by repository name."""
    projection = goal_projection(document)
    if isinstance(projection, Failure):
        return projection
    declared = tuple(str(repo.get("name")) for repo in repositories(document))
    resolved = resolve(projection.value, declared)
    if isinstance(resolved, Failure):
        return resolved
    return Pass({name: check for name, check in resolved.value})


def approved_checks(document: Mapping[str, Any]) -> Union[Pass[Mapping[str, TicketCheck]], Failure]:
    """Return the effective step check every declared repository of the run resolves to, by repository name."""
    return _approved_check_map(document, declared_checks)


def approved_final_checks(
    document: Mapping[str, Any]
) -> Union[Pass[Mapping[str, TicketCheck]], Failure]:
    """Return the final check every declared repository of the run resolves to, by repository name."""
    return _approved_check_map(document, declared_final_checks)


def repository_final_check(
    document: Mapping[str, Any], repository: str
) -> Union[Pass[TicketCheck], Failure]:
    """Return the final check the goal of the run resolves for one repository."""
    goal = goal_projection(document)
    if isinstance(goal, Failure):
        return goal
    return goal_final_check(goal.value, repository)


def check_guard(entries: Sequence[GuardCheckEntry]) -> Mapping[str, Any]:
    """Return the guard the classified checks of the declared repositories leave behind."""
    status = "passed" if all(entry.status == "passed" for entry in entries) else "failed"
    return {
        "name": "baseline",
        "status": status,
        "checks": [
            {"name": entry.name, "status": entry.status, "detail": entry.detail}
            for entry in entries
        ],
    }


def _repository_prefix(document: Mapping[str, Any], name: str) -> str:
    """Return the prefix a guard detail of one declared repository carries, or the empty string."""
    return name + ": " if len(repositories(document)) > 1 else ""


def refusal_guard(
    code: str, detail: str, prefix: str = ""
) -> Mapping[str, Any]:
    """Return the guard a check that never ran to completion leaves behind."""
    recorded = prefix + code + ": " + detail
    return {
        "name": "baseline",
        "status": "failed",
        "checks": [
            {
                "name": "baseline",
                "status": "failed",
                "detail": recorded,
            }
        ],
    }


def command_baseline(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Run the approved check on the clean base and commit the receipt it produces."""
    if not os.path.isdir(run_dir):
        return refuse(None, "the run directory does not exist: " + run_dir)
    try:
        with run_lock(run_dir):
            return baseline_locked(run_dir, request_id, expected_revision, created_at)
    except LockHeld:
        return refuse(
            "RUN_BUSY", "another writer holds " + os.path.join(run_dir, LOCK_FILE)
        )


def baseline_locked(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Commit the baseline of the run under the lock, or return the receipt it has."""
    current = read_document(run_dir)
    if isinstance(current, Failure):
        return refuse(current.code, current.detail)
    if current.value is None:
        return refuse(None, "there is no run document in " + run_dir)
    document = current.value
    checks = approved_final_checks(document)
    if isinstance(checks, Failure):
        return refuse(checks.code, checks.detail)
    payload = baseline_payload(document, checks.value)
    if isinstance(payload, Failure):
        return refuse(payload.code, payload.detail)
    payload_sha256 = sha256_hex(canonical_json(payload))
    resolved = resolve_request(document, request_id, payload_sha256, expected_revision)
    if isinstance(resolved, Failure):
        return refuse(resolved.code, resolved.detail)
    if resolved.value is not None:
        return Outcome(0, resolved.value)
    blocked = coverage_seal_refusal(document)
    if blocked is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "baseline",
            blocked.code,
            blocked.detail,
            created_at,
        )
    if document["state"] != "initialized":
        receipt = build_receipt(
            request_id,
            payload_sha256,
            document["revision"] + 1,
            document["state"],
            "baseline",
            "rejected",
            "INVALID_TRANSITION",
            None,
            "the baseline runs from the initialized state, the run is "
            + document["state"],
            (),
            created_at,
        )
        commit_document(run_dir, document, receipt, document["state"])
        return Outcome(1, receipt)
    return baseline_check(document, checks.value, run_dir, request_id, payload_sha256, created_at)


def baseline_check(
    document: Dict[str, Any],
    checks: Mapping[str, TicketCheck],
    run_dir: str,
    request_id: str,
    payload_sha256: str,
    created_at: str,
) -> Outcome:
    """Run the check of every declared repository in its own root and commit either its evidence or the rejection it produced."""
    revision = document["revision"] + 1
    declared = repositories(document)
    entries: List[GuardCheckEntry] = []
    for repo in declared:
        repository = str(repo.get("name"))
        executed = run_check(checks[repository], SubprocessCommandRunner(str(repo["dir"])))
        if not executed.ok:
            error = executed.error[0]
            receipt = build_receipt(
                request_id,
                payload_sha256,
                revision,
                document["state"],
                "baseline",
                "rejected",
                error.code,
                refusal_guard(
                    error.code, error.detail, _repository_prefix(document, repository)
                ),
                "the approved check could not be read on the clean base: " + error.detail,
                (),
                created_at,
            )
            commit_document(run_dir, document, receipt, document["state"])
            return Outcome(1, receipt)
        classified = classify_check(executed.value)
        detail = _repository_prefix(document, repository) + classified.entry.detail
        entries.append(GuardCheckEntry(classified.entry.name, classified.entry.status, detail))
        if classified.error is not None:
            receipt = build_receipt(
                request_id,
                payload_sha256,
                revision,
                document["state"],
                "baseline",
                "rejected",
                "BASELINE_FAILED",
                check_guard(tuple(entries)),
                "the approved check did not pass on the clean base: " + detail,
                (),
                created_at,
            )
            commit_document(run_dir, document, receipt, document["state"])
            return Outcome(1, receipt)
    receipt = build_receipt(
        request_id,
        payload_sha256,
        revision,
        document["state"],
        "baseline",
        "advanced",
        None,
        check_guard(tuple(entries)),
        "the approved check passed on the clean base",
        (),
        created_at,
    )
    commit_document(run_dir, document, receipt, "baselined")
    return Outcome(0, receipt)


def repository_paths(value: Any) -> Tuple[str, ...]:
    """Return the repository paths of a sealed list, dropping what is not one."""
    if not isinstance(value, list):
        return ()
    return tuple(path for path in value if isinstance(path, str) and is_safe_repository_path(path))


def declared_paths(value: Any, label: str) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the repository paths a declared path list holds, or the rejection that refuses it."""
    if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
        return Failure("TICKET_INVALID", label + " must be an array of strings")
    paths = tuple(value)
    if len(set(paths)) != len(paths):
        return Failure("TICKET_INVALID", label + " must not repeat a path")
    for path in paths:
        if not is_safe_repository_path(path):
            return Failure("TICKET_INVALID", label + " escapes the repository: " + path)
    return Pass(paths)


def sealed_plan_length(document: Mapping[str, Any]) -> int:
    """Return how many steps the sealed plan declares."""
    request = document.get("request")
    steps = request.get("steps") if _is_record(request) else None
    return len(steps) if isinstance(steps, list) else 0


def current_step_number(document: Mapping[str, Any]) -> Optional[int]:
    """Return the number of the step the run is on: the one the open attempt sealed."""
    attempt = document.get("attempt")
    steps = attempt.get("steps") if _is_record(attempt) else None
    if not isinstance(steps, list) or not steps or not _is_record(steps[0]):
        return None
    number = steps[0].get("number")
    if isinstance(number, bool) or not isinstance(number, int):
        return None
    return number


def sealed_step_numbers(document: Mapping[str, Any]) -> Tuple[int, ...]:
    """Return the number of every step the open attempt seals, in the order it sealed them."""
    attempt = document.get("attempt")
    steps = attempt.get("steps") if _is_record(attempt) else None
    if not isinstance(steps, list):
        return ()
    return tuple(
        row["number"] for row in steps if _is_record(row) and _is_integer(row.get("number"))
    )


def committed_step_numbers(document: Mapping[str, Any]) -> Tuple[int, ...]:
    """Return the number of every step of the plan that carries a receipt for every repository its paths name."""
    numbers: List[int] = []
    for attempt in (sealed_attempt(document, IMPLEMENTATION_KIND), document.get("attempt")):
        if not _is_record(attempt) or attempt.get("kind") != IMPLEMENTATION_KIND:
            continue
        steps = attempt.get("steps")
        if not isinstance(steps, list):
            continue
        for row in steps:
            if not _is_record(row) or not step_committed(row):
                continue
            number = row.get("number")
            if _is_integer(number) and number not in numbers:
                numbers.append(number)
    return tuple(sorted(numbers))


def step_committed(step: Mapping[str, Any]) -> bool:
    """Return whether one sealed step carries a commit receipt for every repository its paths name."""
    named = step_repository(step)
    if isinstance(named, Failure):
        return bool(step_commit_receipts(step))
    return step_receipt_for(step, named.value) is not None


def uncommitted_step_detail(document: Mapping[str, Any]) -> str:
    """Return the step and repository of every sealed step of the open attempt that carries no commit receipt."""
    attempt = document.get("attempt")
    steps = attempt.get("steps") if _is_record(attempt) else None
    if not isinstance(steps, list):
        return "the open attempt carries no step to name"
    missing: List[str] = []
    for row in steps:
        if not _is_record(row) or step_committed(row):
            continue
        named = row.get("repo")
        missing.append(
            "step "
            + str(row.get("number"))
            + (" of repository " + named if isinstance(named, str) else "")
            + " carries no commit receipt"
        )
    if not missing:
        return "the plan owes steps the open attempt never sealed"
    return "; ".join(missing)


def step_allowed_paths(step: Mapping[str, Any]) -> Tuple[str, ...]:
    """Return the allowed paths one sealed step of the plan or of an attempt declares."""
    ticket = step.get("ticket")
    return repository_paths(ticket.get("allowedPaths") if _is_record(ticket) else None)


def step_dependencies(step: Mapping[str, Any]) -> Tuple[int, ...]:
    """Return the steps one sealed step of the plan declares it depends on."""
    depends = step.get("dependsOn")
    if not isinstance(depends, (list, tuple)):
        return ()
    return tuple(number for number in depends if _is_integer(number))


def sealed_steps(
    document: Mapping[str, Any]
) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return every step the sealed plan derives from its own bytes, in the order it declares them."""
    request = document.get("request")
    declared = request.get("steps") if _is_record(request) else None
    if not isinstance(declared, list) or not declared:
        return Failure("STORE_INCONSISTENT", "the sealed request carries no step")
    plan_text = document.get("approvedPlanText")
    if not isinstance(plan_text, str):
        return Failure("STORE_INCONSISTENT", "the run document carries no approved plan text")
    check = approved_checks(document)
    if isinstance(check, Failure):
        return check
    derived = derive_steps(plan_text, declared, check.value)
    if isinstance(derived, Failure):
        return Failure(
            "STORE_INCONSISTENT", "the sealed plan does not derive its steps: " + derived.detail
        )
    return Pass(tuple(derived.value))


@dataclass(frozen=True)
class PlanScope:
    """What the whole sealed plan may change: the paths every one of its steps declares."""

    allowedPaths: Tuple[str, ...]
    contextPaths: Tuple[str, ...]


def plan_scope(
    document: Mapping[str, Any], repository: Optional[str] = None
) -> Union[Pass[PlanScope], Failure]:
    """Return the union of the paths every sealed step of the plan declares in one repository."""
    allowed = sealed_ticket_paths(document, "allowedPaths", repository)
    if isinstance(allowed, Failure):
        return allowed
    context = sealed_ticket_paths(document, "contextPaths", repository)
    if isinstance(context, Failure):
        return context
    return Pass(PlanScope(allowed.value, context.value))


def step_repository(step: Mapping[str, Any]) -> Union[Pass[str], Failure]:
    """Return the repository one sealed step belongs to, or the rejection of a step that names none."""
    repo = step.get("repo")
    if not isinstance(repo, str) or repo == "":
        return Failure("STORE_INCONSISTENT", "the sealed step names no repository")
    return Pass(repo)


def sealed_step(
    document: Mapping[str, Any], number: Optional[int] = None
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return one sealed step of the plan by its number, or the step the run is on."""
    steps = sealed_steps(document)
    if isinstance(steps, Failure):
        return steps
    wanted = current_step_number(document) if number is None else number
    for row in steps.value:
        if wanted is not None and row.get("number") != wanted:
            continue
        return Pass(row)
    if wanted is None:
        return Failure("STORE_INCONSISTENT", "the sealed request carries no step")
    return Failure("STORE_INCONSISTENT", "the sealed request carries no step " + str(wanted))


def plan_questions_pending(document: Mapping[str, Any]) -> bool:
    """Return whether the run still owes the single batch of plan questions."""
    request = document.get("request")
    questions = request.get("planQuestions") if _is_record(request) else None
    if not questions:
        return False
    decision = document.get("planDecision")
    return not (_is_record(decision) and decision.get("closed") is True)


def report_defects(text: str) -> Tuple[str, ...]:
    """Return every defect that keeps a text out of a closed S7 report."""
    lines = text.split("\n")
    headings = tuple(line[3:].strip() for line in lines if line.startswith("## "))
    defects: List[str] = []
    if headings != REPORT_SECTIONS:
        defects.append(
            "the report carries the sections " + repr(headings) + ", expected " + repr(REPORT_SECTIONS)
        )
    reached = tuple(line for line in lines if REACHED_LINE.match(line.strip()))
    if len(reached) != 1:
        defects.append(
            "the report carries " + str(len(reached)) + " state lines that reach the end, expected one"
        )
    return tuple(defects)


def request_payload(command: str, extra: Mapping[str, Any]) -> str:
    """Return the fingerprint of one mutating request: its command and what it asks for."""
    payload: Dict[str, Any] = {"command": command}
    payload.update(extra)
    return sha256_hex(canonical_json(payload))


def open_document(run_dir: str) -> Union[Pass[Dict[str, Any]], Outcome]:
    """Return the run document, or the refusal that stops before a command reads it."""
    current = read_document(run_dir)
    if isinstance(current, Failure):
        return refuse(current.code, current.detail)
    if current.value is None:
        return refuse(None, "there is no run document in " + run_dir)
    return Pass(current.value)


def promoted_attempt(previous: Any, sealed: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return the record the run seals, keeping the steps the record of its kind already committed."""
    if not _is_record(previous):
        return sealed
    kept = previous.get("steps")
    fresh = sealed.get("steps")
    if not isinstance(kept, list) or not isinstance(fresh, list):
        return sealed
    numbers = set(row.get("number") for row in fresh if _is_record(row))
    earlier = [row for row in kept if _is_record(row) and row.get("number") not in numbers]
    return dict(sealed, steps=earlier + list(fresh))


def commit_transition(
    run_dir: str,
    document: Mapping[str, Any],
    request_id: str,
    payload_sha256: str,
    requested: str,
    state: str,
    outcome: str,
    code: Optional[str],
    guard: Optional[Mapping[str, Any]],
    reason: str,
    paths: Tuple[str, ...],
    created_at: str,
    updates: Optional[Mapping[str, Any]] = None,
    attempt_ref: Optional[Mapping[str, Any]] = None,
    status: int = 0,
    operation: Optional[Mapping[str, Any]] = None,
    decision: Optional[Mapping[str, Any]] = None,
) -> Outcome:
    """Commit one transition: the fields it changes, the state it reaches and its receipt."""
    updated: Dict[str, Any] = dict(document)
    if updates is not None:
        updated.update(updates)
        sealed = updates.get("attempt")
        if (
            _is_record(sealed)
            and isinstance(sealed.get("kind"), str)
            and bool(sealed.get("commitReceipt"))
        ):
            records = dict(document.get("sealedAttempts") or {})
            records[sealed["kind"]] = promoted_attempt(records.get(sealed["kind"]), sealed)
            updated["sealedAttempts"] = records
    receipt = build_receipt(
        request_id,
        payload_sha256,
        document["revision"] + 1,
        document["state"],
        requested,
        outcome,
        code,
        guard,
        reason,
        paths,
        created_at,
    )
    receipt["attemptRef"] = attempt_ref
    receipt["operation"] = operation
    receipt["decision"] = decision
    commit_document(run_dir, updated, receipt, state)
    return Outcome(status, receipt)


def reject_transition(
    run_dir: str,
    document: Mapping[str, Any],
    request_id: str,
    payload_sha256: str,
    requested: str,
    code: str,
    reason: str,
    created_at: str,
    guard: Optional[Mapping[str, Any]] = None,
    paths: Tuple[str, ...] = (),
    attempt_ref: Optional[Mapping[str, Any]] = None,
) -> Outcome:
    """Commit a rejection receipt that leaves the run in the state it found."""
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        requested,
        document["state"],
        "rejected",
        code,
        guard,
        reason,
        paths,
        created_at,
        attempt_ref=attempt_ref,
        status=1,
    )


def plan_mutation(
    run_dir: str,
    document: Mapping[str, Any],
    request_id: str,
    payload_sha256: str,
    expected_revision: int,
    requested: str,
    created_at: str,
) -> Union[Pass[Optional[Mapping[str, Any]]], Outcome]:
    """Return the receipt a replay returns, or None when the request may commit its transition."""
    resolved = resolve_request(dict(document), request_id, payload_sha256, expected_revision)
    if isinstance(resolved, Failure):
        return refuse(resolved.code, resolved.detail)
    if resolved.value is not None:
        return Pass(resolved.value)
    if document["state"] in TERMINAL_STATES:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            "RUN_COMPLETED",
            "the run is closed in " + document["state"],
            created_at,
        )
    return Pass(None)


def with_lock(run_dir: str, body: Callable[[str], Outcome]) -> Outcome:
    """Run one mutating body under the run lock, or report the writer that holds it."""
    if not os.path.isdir(run_dir):
        return refuse(None, "the run directory does not exist: " + run_dir)
    try:
        with run_lock(run_dir):
            return body(run_dir)
    except LockHeld:
        return refuse("RUN_BUSY", "another writer holds " + os.path.join(run_dir, LOCK_FILE))


def attempt_document(
    kind: str,
    number: int,
    base_head: str,
    dispatch: str,
    seam: str,
    steps: List[Dict[str, Any]],
    created_at: str,
    base_heads: Mapping[str, str],
    plan_sha256: Optional[str] = None,
    manifest_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    """Return the attempt one opening transition seals."""
    return {
        "kind": kind,
        "number": number,
        "baseHead": base_head,
        "baseHeads": dict(base_heads),
        "dispatchSha256": sha256_hex(dispatch),
        "seam": seam,
        "reportSha256s": [],
        "commitReceipt": None,
        "commitHead": None,
        "diffSha256": None,
        "paths": [],
        "steps": steps,
        "planSha256": plan_sha256,
        "manifestSha256": manifest_sha256,
        "openedAt": created_at,
    }


def staged_step_report(run_dir: str, step_number: int) -> str:
    """Return the absolute path the named step stages its implementation report at."""
    return staging_path(run_dir, "step-" + str(step_number), STAGED_REPORT_FILE)


def staged_step_certificate(run_dir: str, step_number: int) -> str:
    """Return the absolute path the named step stages its TDD certificate at."""
    return staging_path(run_dir, "step-" + str(step_number), STAGED_CERTIFICATE_FILE)


def staged_attempt_certificate(run_dir: str, attempt_kind: str, step_number: int) -> str:
    """Return the absolute path a step of a repair or direct-fix attempt stages its TDD certificate at."""
    return staging_path(
        run_dir, attempt_kind, STAGED_CERTIFICATES_DIR, "step-" + str(step_number) + ".json"
    )


def certified_staging(
    step: Mapping[str, Any], staged: Mapping[str, str], certificate: str
) -> Dict[str, str]:
    """Return the staging a sealed step reserves: the certificate path joins it unless a worker runs the step."""
    sealed = dict(staged)
    if step_agent(step) != WORKER_AGENT:
        sealed["certificate"] = certificate
    return sealed


def dispatch_block(run_dir: str, header: Sequence[str], rows: Sequence[str]) -> str:
    """Return one compact dispatch block: the run directory once and every later row relative to it."""
    lines = ["run-dir: " + os.path.abspath(run_dir)]
    lines.extend(header)
    lines.extend(rows)
    return "\n".join(lines) + "\n"


def step_line_slot(step: Mapping[str, Any], slot: str) -> Optional[str]:
    """Return one slot of the sealed step line, or None when the line declares none."""
    dispatch = step.get("dispatch")
    matched = PLAN_STEP_LINE.match(dispatch) if isinstance(dispatch, str) else None
    return matched.group(slot) if matched is not None else None


def step_agent(step: Mapping[str, Any]) -> str:
    """Return the agent a sealed step is dispatched to, the default when its line names none."""
    return step_line_slot(step, "agent") or STEP_AGENT_DEFAULT


def step_dispatch_header(run_dir: str, step: Mapping[str, Any]) -> Tuple[str, ...]:
    """Return the header rows the dispatch block of one sealed step carries, by the agent that runs it."""
    report = os.path.relpath(staged_step_report(run_dir, step["number"]), run_dir)
    agent = step_agent(step)
    if agent == WORKER_AGENT:
        return (
            ("agent: " + agent, "report: " + report)
            + tuple("## " + name for name in REPORT_SECTIONS)
            + ("- Reached: DONE",)
        )
    return (
        "agent: " + agent,
        "mode: tdd",
        "seam confirmed: " + str(step["seam"]),
        "report: " + report,
        "certificate: "
        + os.path.relpath(staged_step_certificate(run_dir, step["number"]), run_dir),
    )


def implement_dispatch_block(run_dir: str, step: Mapping[str, Any]) -> str:
    """Return the dispatch block of one sealed step: its header rows and its step line."""
    return dispatch_block(run_dir, step_dispatch_header(run_dir, step), (str(step["dispatch"]),))


def attempt_step(step: Mapping[str, Any]) -> Dict[str, Any]:
    """Return one sealed step of an attempt: the fields the plan derives and its ticket."""
    dispatch = step.get("dispatch") if isinstance(step.get("dispatch"), str) else ""
    depends = step.get("dependsOn")
    return {
        "number": step.get("number"),
        "repo": step.get("repo"),
        "dispatch": dispatch,
        "dispatchSha256": sha256_hex(dispatch),
        "seam": step.get("seam"),
        "covers": step.get("covers"),
        "agent": step_agent(step),
        "fragment": step_fragment(step),
        "dependsOn": list(depends) if isinstance(depends, (list, tuple)) else [],
        "verify": step.get("verify"),
        "ticket": step.get("ticket"),
    }


def staging_path(run_dir: str, *parts: str) -> str:
    """Return the absolute path the staging directory of one run reserves for an artifact."""
    return os.path.abspath(os.path.join(run_dir, STAGING_DIR, *parts))


def sealed_staged_path(record: Any, *keys: str) -> Optional[str]:
    """Return the path a sealed record reserves under the keys, or None when it reserves none."""
    current = record
    for key in keys:
        if not _is_record(current):
            return None
        current = current.get(key)
    if isinstance(current, str) and current != "":
        return current
    return None


def staged_read_path(
    requested: Optional[str], staged: str, label: str
) -> Union[Pass[str], Failure]:
    """Return the path one staged artifact is read from, refusing a request that names another."""
    if requested is None:
        return Pass(staged)
    if os.path.abspath(requested) != os.path.abspath(staged):
        return Failure(
            "STAGING_PATH_MISMATCH",
            "the " + label + " is staged at " + staged + " and the request names " + requested,
        )
    return Pass(requested)


def command_implement_start(
    run_dir: str, step_number: int, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Open one sealed step, seal its dispatch and print the bytes the skill dispatches."""
    return with_lock(
        run_dir,
        lambda directory: implement_start_locked(
            directory, step_number, request_id, expected_revision, created_at
        ),
    )


def _measured_heads(
    declared: Sequence[Mapping[str, Any]]
) -> Union[Pass[Dict[str, str]], Refusal]:
    """Return the head of every declared repository, or the first measurement that refused."""
    heads: Dict[str, str] = {}
    for entry in declared:
        directory = str(entry["dir"])
        measured = measure_repository(directory, SubprocessGitRunner(directory))
        if isinstance(measured, Refusal):
            return measured
        heads[str(entry.get("name"))] = measured.value.head
    return Pass(heads)


def implement_start_locked(
    run_dir: str, step_number: int, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Seal the dispatch of the named step under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    blocked = coverage_seal_refusal(document)
    if blocked is not None:
        payload_sha256 = request_payload(
            "implement-start", {"step": step_number, "coverage": blocked.code}
        )
        planned = plan_mutation(
            run_dir,
            document,
            request_id,
            payload_sha256,
            expected_revision,
            "implement-start",
            created_at,
        )
        if isinstance(planned, Outcome):
            return planned
        if planned.value is not None:
            return Outcome(0, planned.value)
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "implement-start",
            blocked.code,
            blocked.detail,
            created_at,
        )
    payload_sha256 = request_payload("implement-start", {"step": step_number})
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "implement-start", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    replay = planned.value is not None
    if not replay:
        stopped = step_opening_refusal(document, step_number)
        if stopped is not None:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "implement-start",
                stopped.code,
                stopped.detail,
                created_at,
            )
        if plan_questions_pending(document):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "implement-start",
                "DECISION_PENDING",
                "the single batch of plan questions is still open",
                created_at,
            )
    sealed = sealed_step(document, step_number)
    if isinstance(sealed, Failure):
        return refuse(sealed.code, sealed.detail)
    step = sealed.value
    dispatch = step["dispatch"]
    if replay:
        return Outcome(0, implement_dispatch_block(run_dir, step))
    named = step_repository(step)
    if isinstance(named, Failure):
        return refuse(named.code, named.detail)
    repo = repository_named(document, named.value)
    if isinstance(repo, Failure):
        return refuse(repo.code, repo.detail)
    measured_heads = _measured_heads(repositories(document))
    if isinstance(measured_heads, Refusal):
        return refuse(measured_heads.code, measured_heads.detail)
    base_heads = measured_heads.value
    expected_head = str(repo.value["head"])
    opening_head = base_heads.get(named.value)
    if opening_head != expected_head:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "implement-start",
            "WORKSPACE_MISMATCH",
            _repository_prefix(document, named.value)
            + "HEAD is "
            + str(opening_head)
            + ", step "
            + str(step_number)
            + " opens on "
            + expected_head,
            created_at,
        )
    ticket = step["ticket"] if _is_record(step["ticket"]) else {}
    report_path = staged_step_report(run_dir, step["number"])
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    record = dict(
        attempt_step(step),
        staging=certified_staging(
            step,
            {"report": report_path},
            staged_step_certificate(run_dir, step["number"]),
        ),
    )
    held = document.get("attempt")
    if document["state"] in ("implementation-open", "implementation-recorded") and _is_record(held):
        attempts = dict(document["attempts"])
        number = held.get("number")
        attempt = dict(held)
        attempt["steps"] = list(held.get("steps") or []) + [record]
        detail = "step " + str(step["number"]) + " was sealed in the attempt the run holds"
    else:
        attempts = dict(document["attempts"])
        attempts["implementation"] += 1
        number = attempts["implementation"]
        attempt = attempt_document(
            IMPLEMENTATION_KIND,
            number,
            str(opening_head),
            dispatch,
            step["seam"],
            [record],
            created_at,
            base_heads,
        )
        detail = "step " + str(step["number"]) + " was opened and its dispatch sealed"
    commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "implement-start",
        "implementation-open",
        "advanced",
        None,
        None,
        detail,
        repository_paths(ticket.get("allowedPaths")),
        created_at,
        updates={"attempts": attempts, "attempt": attempt},
        attempt_ref={"kind": IMPLEMENTATION_KIND, "attempt": number},
    )
    return Outcome(0, implement_dispatch_block(run_dir, step))


def step_opening_refusal(document: Mapping[str, Any], step_number: int) -> Optional[Failure]:
    """Return why the named step may not open now, or None when the plan admits it."""
    if document["state"] not in (
        "baselined",
        "guarded",
        "implementation-open",
        "implementation-recorded",
    ):
        return Failure(
            "INVALID_TRANSITION",
            "the implementation opens from baselined, guarded, implementation-open or "
            "implementation-recorded, the run is "
            + document["state"],
        )
    if step_number < 1 or step_number > sealed_plan_length(document):
        return Failure(
            "INVALID_TRANSITION",
            "the sealed plan holds "
            + str(sealed_plan_length(document))
            + " steps and the request names step "
            + str(step_number),
        )
    sealed = sealed_step(document, step_number)
    if isinstance(sealed, Failure):
        return Failure(sealed.code, sealed.detail)
    step = sealed.value
    if step_number in sealed_step_numbers(document):
        return Failure(
            "INVALID_TRANSITION",
            "step "
            + str(step_number)
            + " is already sealed in the attempt the run holds",
        )
    committed = committed_step_numbers(document)
    if step_number in committed:
        return Failure(
            "INVALID_TRANSITION",
            "step " + str(step_number) + " already carries its commit receipt",
        )
    missing = tuple(number for number in step_dependencies(step) if number not in committed)
    if missing:
        return Failure(
            "INVALID_TRANSITION",
            "step "
            + str(step_number)
            + " opens after the commit receipt of "
            + ", ".join("step " + str(number) for number in missing)
            + ", and the run carries none",
        )
    attempt = document.get("attempt")
    if document["state"] in ("implementation-open", "implementation-recorded"):
        attempted = attempt.get("steps") if _is_record(attempt) else None
        overlap = steps_overlap(attempted if isinstance(attempted, list) else (), step)
        if overlap is not None:
            return Failure(
                "STEP_OVERLAP",
                "step "
                + str(step_number)
                + " declares the paths step "
                + str(overlap.get("number"))
                + " already sealed in the attempt, and the batch takes disjoint steps only",
            )
    elif _is_record(attempt) and not attempt.get("commitReceipt"):
        return Failure(
            "INVALID_TRANSITION",
            "the attempt the run holds is guarded and carries no commit receipt yet, so no "
            "step joins it",
        )
    return None


def steps_overlap(
    steps: Sequence[Mapping[str, Any]], candidate: Mapping[str, Any]
) -> Optional[Mapping[str, Any]]:
    """Return the step of the same repository whose sealed paths overlap the given step, or None."""
    repo = candidate.get("repo")
    declared = step_allowed_paths(candidate)
    for row in steps:
        if not _is_record(row) or row.get("repo") != repo:
            continue
        other = step_allowed_paths(row)
        if any(contained_in(path, other) for path in declared) or any(
            contained_in(path, declared) for path in other
        ):
            return row
    return None


def sealed_report_path(
    document: Mapping[str, Any], step_number: int
) -> Union[Pass[str], Failure]:
    """Return the report path the open attempt sealed for the named step."""
    attempt = document.get("attempt")
    steps = attempt.get("steps") if _is_record(attempt) else None
    if not isinstance(steps, list):
        return Failure("STORE_INCONSISTENT", "the run carries no open attempt to stage a report for")
    for row in steps:
        if not _is_record(row) or row.get("number") != step_number:
            continue
        staging = row.get("staging")
        report = staging.get("report") if _is_record(staging) else None
        if isinstance(report, str) and report != "":
            return Pass(report)
    return Failure(
        "STORE_INCONSISTENT",
        "the open attempt sealed no report path for step " + str(step_number),
    )


def implement_record_locked(
    run_dir: str,
    step_number: int,
    report_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Seal the report of the open attempt under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    staged = sealed_report_path(document, step_number)
    if report_path is None:
        if isinstance(staged, Failure):
            return refuse(staged.code, staged.detail)
        report_path = staged.value
    elif isinstance(staged, Pass) and os.path.abspath(report_path) != staged.value:
        return refuse(
            "STAGING_PATH_MISMATCH",
            "the report of step "
            + str(step_number)
            + " is staged at "
            + staged.value
            + " and the request names "
            + report_path,
        )
    report = read_text(report_path, "the implementation report")
    if isinstance(report, Refusal):
        return refuse(report.code, report.detail)
    report_sha256 = sha256_hex(report.value)
    payload_sha256 = request_payload(
        "implement-record", {"step": step_number, "reportSha256": report_sha256}
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "implement-record", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] not in ("implementation-open", "implementation-recorded"):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "implement-record",
            "INVALID_TRANSITION",
            "the report is recorded from implementation-open or implementation-recorded, the run is "
            + document["state"],
            created_at,
        )
    attempt = document["attempt"]
    if not _is_record(attempt):
        return refuse("STORE_INCONSISTENT", "the open run carries no attempt")
    if step_number not in sealed_step_numbers(document):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "implement-record",
            "INVALID_TRANSITION",
            "the open attempt seals "
            + ", ".join("step " + str(number) for number in sealed_step_numbers(document))
            + " and the report names step "
            + str(step_number),
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    defects = report_defects(report.value)
    if defects:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "implement-record",
            "TICKET_INVALID",
            "the report is not a closed S7 report: " + "; ".join(defects),
            created_at,
        )
    sealed = dict(attempt)
    sealed["reportSha256s"] = list(attempt.get("reportSha256s", [])) + [report_sha256]
    sealed["steps"] = [
        dict(row, reportSha256=report_sha256)
        if _is_record(row) and row.get("number") == step_number
        else row
        for row in attempt.get("steps") or []
    ]
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "implement-record",
        "implementation-recorded" if attempt_reported(sealed) else "implementation-open",
        "advanced",
        None,
        None,
        "the closed S7 report of step " + str(step_number) + " was sealed with its hash",
        (),
        created_at,
        updates={"attempt": sealed},
        attempt_ref={"kind": attempt.get("kind"), "attempt": attempt.get("number")},
    )


def attempt_reported(attempt: Mapping[str, Any]) -> bool:
    """Return whether the attempt carries the sealed report of every step it holds."""
    steps = attempt.get("steps")
    if not isinstance(steps, list) or not steps:
        return False
    return all(_is_record(row) and isinstance(row.get("reportSha256"), str) for row in steps)


STEP_CLOSE_GUARD: str = "/guard"

STEP_CLOSE_COMMIT: str = "/commit/"

STEP_CLOSE_STEP: str = "/step/"

STEP_CLOSE_REPORTS: Tuple[str, ...] = ("repair", "reports")

REFACTOR_DETECT_SUFFIX: str = "/detect"


def command_step_close(
    run_dir: str,
    step_number: Optional[int],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Seal the reports of the open attempt, measure its guard and commit every repository in one invocation."""
    return with_lock(
        run_dir,
        lambda directory: step_close_locked(
            directory, step_number, request_id, expected_revision, created_at
        ),
    )


def stage_receipt(document: Any) -> bool:
    """Return whether the document one stage printed is the receipt that stage committed."""
    return _is_record(document) and isinstance(document.get("requested"), str)


def stage_stop(stage: Outcome, receipts: Sequence[Any]) -> Optional[Outcome]:
    """Return the outcome a close stops on when a stage refused, or None when that stage advanced."""
    if stage.status == 0:
        return None
    return Outcome(stage.status, {"receipts": list(receipts)})


def opened_revision(run_dir: str, fallback: int) -> int:
    """Return the revision the run document is at, or the revision the caller gave when none reads."""
    current = read_document(run_dir)
    if isinstance(current, Failure) or current.value is None:
        return fallback
    return int(current.value["revision"])


def step_close_ids(request_id: str, numbers: Sequence[int]) -> Tuple[str, ...]:
    """Return the request id of the record stage of every step a close seals."""
    return tuple(
        request_id if index == 0 else request_id + STEP_CLOSE_STEP + str(number)
        for index, number in enumerate(numbers)
    )


def step_close_commits(
    document: Mapping[str, Any], attempt: Mapping[str, Any]
) -> Union[Pass[Tuple[Tuple[str, Optional[int]], ...]], Failure]:
    """Return the repository and the step of every commit a close takes, one per repository the attempt names."""
    named = attempt_repositories(attempt)
    if isinstance(named, Failure):
        sole = one_declared_repository(document)
        if isinstance(sole, Failure):
            return named
        return Pass(((str(sole.value["name"]), None),))
    steps = [row for row in attempt.get("steps") or [] if _is_record(row)]
    targets: List[Tuple[str, Optional[int]]] = []
    for repository in named.value:
        numbers = [row.get("number") for row in steps if row.get("repo") == repository]
        targets.append((repository, numbers[0] if len(numbers) == 1 else None))
    return Pass(tuple(targets))


def step_close_commit_ids(
    request_id: str, targets: Sequence[Tuple[str, Optional[int]]]
) -> Tuple[str, ...]:
    """Return the request id of the commit of every target, derived from the close's own."""
    counts: Dict[str, int] = {}
    for repository, _ in targets:
        counts[repository] = counts.get(repository, 0) + 1
    return tuple(
        request_id
        + STEP_CLOSE_COMMIT
        + repository
        + ""
        for repository, number in targets
    )


def step_close_report_skipped(
    document: Mapping[str, Any], attempt: Mapping[str, Any], number: int, record_id: str
) -> bool:
    """Return whether a step of the attempt already sealed its report under another close."""
    steps = [row for row in attempt.get("steps") or [] if _is_record(row) and row.get("number") == number]
    if not any(row.get("reportSha256") for row in steps):
        return False
    return stored_receipt(document, record_id) is None


def step_close_records(
    run_dir: str,
    document: Mapping[str, Any],
    attempt: Mapping[str, Any],
    numbers: Sequence[int],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Iterator[Outcome]:
    """Yield the outcome of every report stage the close runs, in the order the attempt kind seals them."""
    kind = attempt.get("kind")
    if kind == IMPLEMENTATION_KIND:
        for index, (number, record_id) in enumerate(
            zip(numbers, step_close_ids(request_id, numbers))
        ):
            if step_close_report_skipped(document, attempt, number, record_id):
                continue
            yield implement_record_locked(
                run_dir,
                number,
                None,
                record_id,
                expected_revision if index == 0 else opened_revision(run_dir, expected_revision),
                created_at,
            )
        return
    if kind == REPAIR_KIND:
        if attempt.get("reportSha256s") and stored_receipt(document, request_id) is None:
            return
        yield repair_record_locked(
            run_dir,
            staging_path(run_dir, *STEP_CLOSE_REPORTS),
            request_id,
            expected_revision,
            created_at,
        )


def step_close_guard_requested(
    document: Mapping[str, Any], request_id: str
) -> bool:
    """Return whether the close measures the guard of the attempt, or replays the one it already sealed."""
    if document["state"] != "guarded":
        return True
    return stored_receipt(document, request_id + STEP_CLOSE_GUARD) is not None


def step_close_replayed(document: Mapping[str, Any], request_id: str) -> bool:
    """Return whether the document already holds a receipt the close derived from its own request id."""
    if stored_receipt(document, request_id) is not None:
        return True
    derived = (
        request_id + STEP_CLOSE_GUARD,
        request_id + STEP_CLOSE_STEP,
        request_id + STEP_CLOSE_COMMIT,
    )
    return any(
        str(receipt.get("requestId", "")).startswith(derived)
        for receipt in document.get("receipts", [])
    )


def step_close_locked(
    run_dir: str,
    step_number: Optional[int],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Close the open attempt under the lock: its reports, its guard and its commits, or what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    if not step_close_replayed(document, request_id):
        conflict = revision_conflict(expected_revision, int(document["revision"]))
        if conflict is not None:
            return refuse(conflict.code, conflict.detail)
    numbers = sealed_step_numbers(document)
    if not numbers:
        return refuse("STORE_INCONSISTENT", "the run carries no sealed attempt to close")
    if step_number is not None and step_number not in numbers:
        return reject_transition(
            run_dir,
            document,
            request_id,
            request_payload("step-close", {"step": step_number}),
            "step-close",
            "INVALID_TRANSITION",
            "the open attempt seals "
            + ", ".join("step " + str(number) for number in numbers)
            + " and step-close names step "
            + str(step_number),
            created_at,
        )
    receipts: List[Any] = []
    attempt = document["attempt"]
    if not _is_record(attempt):
        return refuse("STORE_INCONSISTENT", "the run carries no attempt to close")
    for record in step_close_records(
        run_dir, document, attempt, numbers, request_id, expected_revision, created_at
    ):
        if not stage_receipt(record.document):
            return record
        receipts.append(record.document)
        stopped = stage_stop(record, receipts)
        if stopped is not None:
            return stopped
    if step_close_guard_requested(document, request_id):
        guarded = guard_locked(
            run_dir,
            "attempt",
            request_id + STEP_CLOSE_GUARD,
            opened_revision(run_dir, expected_revision),
            created_at,
        )
        if not stage_receipt(guarded.document):
            return guarded
        receipts.append(guarded.document)
        stopped = stage_stop(guarded, receipts)
        if stopped is not None:
            return stopped
    targets = step_close_commits(document, attempt)
    if isinstance(targets, Failure):
        return refuse(targets.code, targets.detail)
    for (repository, number), commit_id in zip(
        targets.value, step_close_commit_ids(request_id, targets.value)
    ):
        committed = commit_locked(
            run_dir,
            number,
            repository,
            commit_id,
            opened_revision(run_dir, expected_revision),
            created_at,
        )
        if not stage_receipt(committed.document):
            return committed
        receipts.append(committed.document)
        stopped = stage_stop(committed, receipts)
        if stopped is not None:
            return stopped
    return Outcome(0, {"receipts": receipts})


def step_ticket(document: Mapping[str, Any], repository: str) -> Union[Pass[Ticket], Failure]:
    """Return the ticket of one repository: the paths of its sealed steps and the check that proves it."""
    steps = sealed_steps(document)
    if isinstance(steps, Failure):
        return steps
    tickets: List[Ticket] = []
    for step in steps.value:
        if step.get("repo") != repository:
            continue
        ticket = read_ticket_document(step.get("ticket"))
        if isinstance(ticket, Failure):
            return ticket
        tickets.append(ticket.value)
    if not tickets:
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed plan derives no step for repository " + repository,
        )
    return Pass(union_ticket(tickets))


def union_ticket(tickets: Sequence[Ticket]) -> Ticket:
    """Return the ticket that covers every ticket of one repository, in first-seen order."""
    first = tickets[0]
    return Ticket(
        _union_paths([ticket.allowedPaths for ticket in tickets]),
        _union_paths([ticket.contextPaths for ticket in tickets]),
        first.check,
    )


def read_ticket_document(value: Any) -> Union[Pass[Ticket], Failure]:
    """Return one ticket document as a ticket, or the rejection that refuses it."""
    if not _is_record(value):
        return Failure("STORE_INCONSISTENT", "the sealed step carries no ticket")
    ticket = value
    unknown = _unknown_fields(ticket, TICKET_KEYS)
    if unknown:
        return Failure(
            "STORE_INCONSISTENT", "the sealed ticket carries the unknown field: " + unknown[0]
        )
    check = parse_ticket_check(canonical_json(ticket.get("check")))
    if isinstance(check, Failure):
        return Failure("STORE_INCONSISTENT", "the sealed check does not parse: " + check.detail)
    allowed = repository_paths(ticket.get("allowedPaths"))
    if not allowed:
        return Failure("STORE_INCONSISTENT", "the sealed ticket names no allowed path")
    return Pass(
        Ticket(
            allowed,
            repository_paths(ticket.get("contextPaths")),
            check.value,
        )
    )


def _union_paths(groups: Sequence[Tuple[str, ...]]) -> Tuple[str, ...]:
    """Return every path of every group in first-seen order, without repetition."""
    paths: List[str] = []
    for group in groups:
        for path in group:
            if path not in paths:
                paths.append(path)
    return tuple(paths)


def attempt_repositories(attempt: Mapping[str, Any]) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the repositories the attempt's sealed steps name, in the order it sealed them."""
    steps = attempt.get("steps")
    if not isinstance(steps, list) or not steps or not _is_record(steps[0]):
        return Failure("STORE_INCONSISTENT", "the sealed attempt names no step")
    repositories_named: List[str] = []
    for step in steps:
        if not _is_record(step):
            return Failure(
                "STORE_INCONSISTENT", "the sealed attempt carries a step that is not a record"
            )
        named = step_repository(step)
        if isinstance(named, Failure):
            return named
        if named.value not in repositories_named:
            repositories_named.append(named.value)
    return Pass(tuple(repositories_named))


def guard_measurements(
    document: Mapping[str, Any], attempt: Mapping[str, Any]
) -> Union[Pass[Tuple[Tuple[str, Optional[str]], ...]], Failure]:
    """Return the repository and the ticket selector the guard measures for the open attempt.

    An attempt whose sealed steps name their repositories is measured one repository at a
    time against the paths declared there; an attempt whose steps name none is measured
    whole in the sole repository of the run.
    """
    named = attempt_repositories(attempt)
    if not isinstance(named, Failure):
        return Pass(tuple((name, name) for name in named.value))
    sole = one_declared_repository(document)
    if isinstance(sole, Failure):
        return named
    return Pass(((str(sole.value["name"]), None),))


def attempt_step_tickets(
    attempt: Mapping[str, Any], repository: Optional[str] = None
) -> Union[Pass[Tuple[Ticket, ...]], Failure]:
    """Return the ticket of every sealed step of an attempt in one repository, none when it names none."""
    steps = attempt.get("steps")
    if not isinstance(steps, list) or not steps or not _is_record(steps[0]):
        return Failure("STORE_INCONSISTENT", "the sealed attempt names no step")
    tickets: List[Ticket] = []
    for step in steps:
        if not _is_record(step):
            return Failure(
                "STORE_INCONSISTENT", "the sealed attempt carries a step that is not a record"
            )
        if repository is not None and step.get("repo") != repository:
            continue
        ticket = read_ticket_document(step.get("ticket"))
        if isinstance(ticket, Failure):
            return ticket
        tickets.append(ticket.value)
    return Pass(tuple(tickets))


def attempt_ticket(
    attempt: Mapping[str, Any], repository: Optional[str] = None
) -> Union[Pass[Ticket], Failure]:
    """Return the ticket the attempt is measured against in one repository.

    The identity and the check are the first sealed step's of that repository, and the paths
    are the union of the paths every sealed step there declares. A repository named None takes
    every sealed step of the attempt.
    """
    tickets = attempt_step_tickets(attempt, repository)
    if isinstance(tickets, Failure):
        return tickets
    if not tickets.value:
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed attempt names no step in repository " + str(repository),
        )
    return Pass(union_ticket(tickets.value))


def guard_evidence(name: str, receipt: GuardReceipt) -> Mapping[str, Any]:
    """Return the guard one set of objective checks leaves behind."""
    return {
        "name": name,
        "status": receipt.status,
        "checks": [
            {"name": entry.name, "status": entry.status, "detail": entry.detail}
            for entry in receipt.checks
        ],
    }


def sealed_attempt(document: Mapping[str, Any], kind: str) -> Optional[Mapping[str, Any]]:
    """Return the attempt record the run sealed under one kind, or None."""
    records = document.get("sealedAttempts")
    if not _is_record(records):
        return None
    record = records.get(kind)
    return record if _is_record(record) else None


def attempt_ref(attempt: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return the reference a receipt makes to the attempt it names."""
    return {"kind": attempt.get("kind"), "attempt": attempt.get("number")}


@dataclass(frozen=True)
class SealedCertificate:
    """The sealed certificate path of one step with the paths that step may change."""

    number: Any
    path: str
    allowedPaths: Tuple[str, ...]


def sealed_certificates(
    attempt: Mapping[str, Any], selector: Optional[str]
) -> Tuple[SealedCertificate, ...]:
    """Return the sealed certificate of every step of one repository that seals one."""
    sealed: List[SealedCertificate] = []
    for step in attempt["steps"]:
        if selector is not None and step.get("repo") != selector:
            continue
        path = sealed_staged_path(step, "staging", "certificate")
        if path is not None:
            sealed.append(SealedCertificate(step.get("number"), path, step_allowed_paths(step)))
    return tuple(sealed)


def subject_digests(directory: str, names: Sequence[str]) -> Dict[str, Optional[str]]:
    """Return the sha256 of each named regular file whose real path stays inside the directory."""
    root = os.path.realpath(directory)
    digests: Dict[str, Optional[str]] = {}
    for name in names:
        path = os.path.realpath(os.path.join(root, name))
        digest: Optional[str] = None
        if path.startswith(root + os.sep) and os.path.isfile(path):
            held = read_bytes(path)
            if isinstance(held, Pass):
                digest = hashlib.sha256(held.value).hexdigest()
        digests[name] = digest
    return digests


def certificate_errors(
    sealed: SealedCertificate, repository: str, directory: str, base_head: str
) -> Tuple[GuardError, ...]:
    """Return the refusals one sealed certificate earns, none when it binds to the tree."""
    prefix = "step " + str(sealed.number) + ": "
    if not os.path.exists(sealed.path):
        return (GuardError("CERTIFICATE_MISSING", prefix + "no certificate at " + sealed.path),)
    held = read_bytes(sealed.path)
    if isinstance(held, Refusal):
        return (GuardError("CERTIFICATE_INVALID", prefix + held.detail),)
    parsed = parse_certificate(held.value)
    if isinstance(parsed, Failure):
        return (GuardError("CERTIFICATE_INVALID", prefix + parsed.detail),)
    digests = subject_digests(directory, [row.name for row in parsed.value.subject])
    return tuple(
        GuardError(error.code, prefix + error.detail, error.paths)
        for error in certificate_mismatches(
            parsed.value, repository, base_head, sealed.allowedPaths, digests
        )
    )


def certificate_guard(
    certificates: Sequence[SealedCertificate], repository: str, directory: str, base_head: str
) -> Tuple[GuardCheckEntry, Tuple[GuardError, ...]]:
    """Return the guard entry of the certificates one repository seals and the refusals of the first that fails."""
    for sealed in certificates:
        errors = certificate_errors(sealed, repository, directory, base_head)
        if errors:
            return GuardCheckEntry("certificate", "failed", errors[0].detail), errors
    return (
        GuardCheckEntry(
            "certificate",
            "passed",
            str(len(certificates)) + " certificate(s) bound to " + base_head,
        ),
        (),
    )


def guard_locked(
    run_dir: str, scope: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Run the guards of the open attempt under the lock, or return what stopped them."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    attempt = document["attempt"]
    extra = {
        "scope": scope,
        "attempt": attempt.get("number") if _is_record(attempt) else None,
        "baseHead": attempt.get("baseHead") if _is_record(attempt) else None,
    }
    payload_sha256 = request_payload("guard", extra)
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "guard", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] not in (
        "implementation-recorded",
        "repair-recorded",
        "refactor-dispatched",
        "fix-dispatched",
    ):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "guard",
            "INVALID_TRANSITION",
            "the attempt is measured from implementation-recorded, repair-recorded, refactor-dispatched or fix-dispatched, the run is "
            + document["state"],
            created_at,
        )
    if not _is_record(attempt):
        return refuse("STORE_INCONSISTENT", "the run carries no attempt to measure")
    goal = goal_projection(document)
    if isinstance(goal, Failure):
        return refuse(goal.code, goal.detail)
    named = guard_measurements(document, attempt)
    if isinstance(named, Failure):
        return refuse(named.code, named.detail)
    base_heads = attempt.get("baseHeads") if _is_record(attempt.get("baseHeads")) else {}
    entries: List[GuardCheckEntry] = []
    trees: Dict[str, Dict[str, Any]] = {}
    failures: Tuple[GuardError, ...] = ()
    failed_repository: Optional[str] = None
    for name, selector in named.value:
        ticket = attempt_ticket(attempt, selector)
        if isinstance(ticket, Failure):
            return refuse(ticket.code, ticket.detail)
        repository = repository_named(document, name)
        if isinstance(repository, Failure):
            return refuse(repository.code, repository.detail)
        base_head = base_heads.get(name, attempt["baseHead"])
        directory = str(repository.value["dir"])
        git_runner = SubprocessGitRunner(directory)
        outcome = evaluate_implementation(
            ImplementationInput(
                ticket=ticket.value,
                git=git_runner,
                runner=SubprocessCommandRunner(directory),
                recorded=WorkspaceRecord(str(repository.value["branch"]), base_head),
                baseRef=base_head,
                baseline=BaselineEvidence(ticket.value.check.argv, Exit(0)),
                forbiddenPaths=goal.value.forbiddenPaths,
            )
        )
        entries.extend(
            GuardCheckEntry(
                entry.name,
                entry.status,
                _repository_prefix(document, name) + entry.detail,
            )
            for entry in outcome.evidence.guard.checks
        )
        if not outcome.ok:
            failures = outcome.error
            failed_repository = name
            break
        certificates = sealed_certificates(attempt, selector)
        if certificates:
            certified, refusals = certificate_guard(certificates, name, directory, base_head)
            entries.append(
                GuardCheckEntry(
                    certified.name,
                    certified.status,
                    _repository_prefix(document, name) + certified.detail,
                )
            )
            if refusals:
                failures = refusals
                failed_repository = name
                break
        diff = outcome.evidence.diff
        files = diff.files if diff is not None else ()
        status = repository_status(git_runner)
        trees[name] = {
            "base": base_head,
            "head": base_head,
            "diffSha256": diff.sha256 if diff is not None else None,
            "paths": list(files),
            "checkSha256": check_fingerprint(outcome.evidence.ticketCheck),
            "clean": isinstance(status, Pass) and status.value == "",
        }
    guard = guard_evidence(
        "attempt", GuardReceipt("failed" if failures else "passed", tuple(entries))
    )
    if failures:
        error = failures[0]
        blamed = tuple(path for entry in failures for path in entry.paths)
        detail = _repository_prefix(document, str(failed_repository)) + error.detail
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "guard",
            error.code,
            detail,
            created_at,
            guard=guard,
            paths=blamed,
            attempt_ref=attempt_ref(attempt),
        )
    paths = _union_paths([tuple(tree["paths"]) for tree in trees.values()])
    sealed = dict(attempt)
    sealed["trees"] = trees
    sealed["diffSha256"] = (
        next(iter(trees.values()))["diffSha256"] if len(trees) == 1 else None
    )
    sealed["paths"] = list(paths)
    if len(trees) == 1:
        sealed["tree"] = dict(next(iter(trees.values())))
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "guard",
        "guarded",
        "advanced",
        None,
        guard,
        "the objective guards of the attempt passed",
        paths,
        created_at,
        updates={"attempt": sealed},
        attempt_ref=attempt_ref(attempt),
    )


def candidate_json_rows(text: str) -> Union[Pass[List[Any]], Failure]:
    """Return the rows of a candidate block written as JSON, or why it is not one."""
    try:
        rows = json.loads(text)
    except ValueError as error:
        return Failure(None, "the candidate block is not valid JSON: " + str(error))
    if not isinstance(rows, list):
        return Failure("TICKET_INVALID", "the candidate block is not a list")
    return Pass(rows)


def candidate_block_rows(text: str) -> List[Dict[str, Any]]:
    """Return one row per finding heading of the candidate block the refactor agent writes."""
    rows: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for line in text.splitlines():
        heading = CANDIDATE_HEADING.match(line)
        if heading:
            current = {
                "id": heading["id"] or "",
                "category": "",
                "priority": "",
                "evidence": "",
                "title": heading["title"].strip(),
            }
            rows.append(current)
            continue
        if line.startswith("## ") or line.startswith("### "):
            current = None
            continue
        if current is not None and line.strip().startswith(CANDIDATE_EVIDENCE):
            current["evidence"] = line.strip()[len(CANDIDATE_EVIDENCE) :].strip()
    sealed: List[Dict[str, Any]] = []
    for row in rows:
        title = row["title"]
        category, separator, priority = title.rpartition(":")
        sealed.append(
            {
                "id": row["id"],
                "category": category.strip() if separator else title,
                "priority": priority.strip() if separator else "",
                "evidence": row["evidence"],
            }
        )
    return sealed


def candidate_rows(text: str) -> Union[Pass[List[Dict[str, Any]]], Failure]:
    """Return the candidate block the refactor cycle detected, or why it is not one."""
    if text.lstrip().startswith("["):
        detected = candidate_json_rows(text)
    else:
        detected = Pass(candidate_block_rows(text))
    if isinstance(detected, Failure):
        return detected
    rows = detected.value
    seen: List[str] = []
    sealed: List[Dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not _is_record(row):
            return Failure(
                "TICKET_INVALID", "the candidate " + str(index) + " is not a JSON object"
            )
        for key in REFACTOR_CANDIDATE_KEYS:
            if key not in row:
                return Failure(
                    "TICKET_INVALID", "the candidate " + str(index) + " is missing " + key
                )
        if not REFACTOR_CANDIDATE_ID.match(str(row["id"])):
            return Failure(
                "TICKET_INVALID",
                "the candidate "
                + str(index)
                + " carries the id "
                + repr(row["id"])
                + ", which is not RF-<n>",
            )
        if row["priority"] not in REFACTOR_PRIORITIES:
            return Failure(
                "TICKET_INVALID",
                "the candidate "
                + str(index)
                + " carries the priority "
                + repr(row["priority"])
                + ", which is not P1, P2 or P3",
            )
        for key in ("category", "evidence"):
            if not isinstance(row[key], str) or row[key] == "":
                return Failure(
                    "TICKET_INVALID",
                    "the candidate " + str(index) + " carries an empty " + key,
                )
        if row["id"] in seen:
            return Failure(
                "TICKET_INVALID", "the candidate id " + str(row["id"]) + " appears twice"
            )
        seen.append(row["id"])
        sealed.append({key: row[key] for key in REFACTOR_CANDIDATE_KEYS})
    return Pass(sealed)


def refactor_detect_locked(
    run_dir: str,
    candidates_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Seal the candidate block under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    if candidates_path is None:
        return refuse(None, "--candidates is required to seal the candidate block of the first pass")
    block = read_text(candidates_path, "the candidate block")
    if isinstance(block, Refusal):
        return refuse(block.code, block.detail)
    payload_sha256 = request_payload(
        "refactor-detect", {"candidatesSha256": sha256_hex(block.value)}
    )
    planned = plan_mutation(
        run_dir,
        document,
        request_id,
        payload_sha256,
        expected_revision,
        "refactor-detect",
        created_at,
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] != "refactor-open":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-detect",
            "INVALID_TRANSITION",
            "the candidate block is sealed from refactor-open, the run is " + document["state"],
            created_at,
        )
    stage = document["refactor"]
    if not _is_record(stage):
        return refuse("STORE_INCONSISTENT", "the open refactor stage carries no record")
    if stage.get("candidates") is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-detect",
            "INVALID_TRANSITION",
            "the refactor stage already sealed its candidate block",
            created_at,
        )
    rows = candidate_rows(block.value)
    if isinstance(rows, Failure):
        if rows.code is None:
            return refuse(None, rows.detail)
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-detect",
            rows.code,
            rows.detail,
            created_at,
        )
    sealed = dict(stage)
    sealed["candidates"] = rows.value
    if rows.value:
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-detect",
            "refactor-open",
            "advanced",
            None,
            None,
            "the refactor stage sealed "
            + str(len(rows.value))
            + " candidate(s) over "
            + refactor_ranges_text(stage),
            (),
            created_at,
            updates={"refactor": sealed},
        )
    sealed["status"] = "empty"
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "refactor-detect",
        "guarded",
        "advanced",
        None,
        None,
        "the refactor stage closed on an empty candidate block",
        (),
        created_at,
        updates={"refactor": sealed},
    )


def review_out_dir(run_dir: str) -> str:
    """Return the directory the reviews of one run write to, inside the run directory."""
    return os.path.join(os.path.realpath(run_dir), REVIEW_DIR)


def sealed_target_head(sealed: Optional[Mapping[str, Any]], name: str) -> Optional[str]:
    """Return the head the previous round reviewed one repository at, or None when it names none."""
    if sealed is None:
        return None
    targets = sealed.get("targets")
    if isinstance(targets, list):
        for target in targets:
            if _is_record(target) and target.get("repo") == name:
                head = target.get("head")
                return head if isinstance(head, str) else None
        return None
    head = sealed.get("head")
    return head if isinstance(head, str) else None


def review_targets_text(targets: Sequence[Mapping[str, Any]]) -> str:
    """Return the objectives a sealed review covers, as one text for its receipts."""
    return ", ".join(str(target.get("objective")) for target in targets)


def refactor_closed(document: Mapping[str, Any]) -> bool:
    """Return whether the refactor stage of a run is closed and its review may open."""
    stage = document.get("refactor")
    if not _is_record(stage):
        return False
    if stage.get("status") == "empty":
        return True
    attempt = sealed_attempt(document, "refactor")
    return attempt is not None and bool(attempt.get("commitReceipt"))


def refactor_dir(run_dir: str) -> str:
    """Return the directory the refactor stage of one run writes to, inside the run directory."""
    return os.path.join(os.path.realpath(run_dir), REFACTOR_DIR)


def refactor_ranges_text(stage: Mapping[str, Any]) -> str:
    """Return the committed ranges the refactor stage sealed, as one text for its receipts."""
    ranges = stage.get("ranges")
    if isinstance(ranges, list):
        return ", ".join(str(row.get("diffSpec")) for row in ranges if _is_record(row))
    return str(stage.get("diffSpec"))


def command_refactor_open(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Seal the refactor stage of the run once, between the last commit and the review."""
    return with_lock(
        run_dir,
        lambda directory: refactor_open_locked(directory, request_id, expected_revision, created_at),
    )


def refactor_open_locked(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Seal the refactor stage under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    attempt = document["attempt"]
    extra = {
        "attempt": attempt.get("number") if _is_record(attempt) else None,
        "baseHead": attempt.get("baseHead") if _is_record(attempt) else None,
    }
    payload_sha256 = request_payload("refactor-open", extra)
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "refactor-open", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] != "guarded":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-open",
            "INVALID_TRANSITION",
            "the refactor stage opens from guarded, the run is " + document["state"],
            created_at,
            attempt_ref=attempt_ref(attempt) if _is_record(attempt) else None,
        )
    if not _is_record(attempt):
        return refuse("STORE_INCONSISTENT", "the guarded run carries no attempt")
    if document["refactor"] is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-open",
            "INVALID_TRANSITION",
            "the refactor stage of this run was already sealed",
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    if document["attempts"]["review"] != 0:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-open",
            "INVALID_TRANSITION",
            "the refactor stage opens once, before any review round: "
            + str(document["attempts"]["review"])
            + " round(s) were already sealed",
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    sealed_steps = sealed_plan_length(document)
    committed_steps = len(committed_step_numbers(document))
    if committed_steps < sealed_steps:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-open",
            "INVALID_TRANSITION",
            "the refactor stage opens after every sealed step was committed: "
            + str(committed_steps)
            + " of "
            + str(sealed_steps)
            + " steps were committed; "
            + uncommitted_step_detail(document),
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    if not attempt.get("commitReceipt"):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-open",
            "INVALID_TRANSITION",
            "the refactor stage opens after the last step was committed and the open attempt carries no commit receipt",
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    declared = repositories(document)
    if not declared:
        return refuse("STORE_INCONSISTENT", "the run declares no repository")
    ranges: List[Dict[str, Any]] = []
    for repo in declared:
        name = str(repo.get("name"))
        workspace = workspace_of(document, name)
        if isinstance(workspace, Failure):
            return refuse(workspace.code, workspace.detail)
        directory = str(repo["dir"])
        measured = measure_repository(directory, SubprocessGitRunner(directory))
        if isinstance(measured, Refusal):
            return refuse("WORKSPACE_MISMATCH", measured.detail)
        ranges.append(
            {
                "repo": name,
                "diffSpec": str(workspace.value["baseCommit"]) + ".." + measured.value.head,
                "baseHead": measured.value.head,
            }
        )
    stage_dir = refactor_dir(run_dir)
    os.makedirs(stage_dir, exist_ok=True)
    staged = {
        "candidates": staging_path(run_dir, "refactor", STAGED_CANDIDATES_FILE),
        "plan": staging_path(run_dir, "refactor", STAGED_PLAN_FILE),
        "manifest": staging_path(run_dir, "refactor", STAGED_MANIFEST_FILE),
    }
    os.makedirs(os.path.dirname(staged["candidates"]), exist_ok=True)
    stage = {
        "dir": stage_dir,
        "diffSpec": ranges[0]["diffSpec"] if len(ranges) == 1 else None,
        "baseHead": ranges[0]["baseHead"] if len(ranges) == 1 else None,
        "staging": staged,
        "candidates": None,
        "decision": None,
        "selection": None,
        "planSha256": None,
        "status": "open",
    }
    if len(ranges) > 1:
        stage["ranges"] = ranges
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "refactor-open",
        "refactor-open",
        "advanced",
        None,
        None,
        "the refactor stage was opened over " + refactor_ranges_text(stage),
        (),
        created_at,
        updates={"refactor": stage},
        attempt_ref=attempt_ref(attempt),
    )


def command_refactor_plan(
    run_dir: str,
    plan_path: str,
    manifest_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Seal the plan of the open refactor stage, or close it when it dispatches no step."""
    return with_lock(
        run_dir,
        lambda directory: refactor_plan_locked(
            directory, plan_path, manifest_path, request_id, expected_revision, created_at
        ),
    )


def refactor_plan_locked(
    run_dir: str,
    plan_path: str,
    manifest_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Seal the refactor plan under the lock, or return the rejection that refuses it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    declared = repositories(document)
    if not declared:
        return refuse("STORE_INCONSISTENT", "the run declares no repository")
    plan = read_text(plan_path, "the refactor plan")
    if isinstance(plan, Refusal):
        return refuse(plan.code, plan.detail)
    manifest_text: Optional[str] = None
    if manifest_path is not None:
        manifest = read_text(manifest_path, "the refactor manifest")
        if isinstance(manifest, Refusal):
            return refuse(manifest.code, manifest.detail)
        manifest_text = manifest.value
    payload_sha256 = request_payload(
        "refactor-plan",
        {
            "planSha256": sha256_hex(plan.value),
            "manifestSha256": None if manifest_text is None else sha256_hex(manifest_text),
        },
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "refactor-plan", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] != "refactor-open":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-plan",
            "INVALID_TRANSITION",
            "the refactor plan is sealed from refactor-open, the run is " + document["state"],
            created_at,
        )
    stage = document["refactor"]
    if not _is_record(stage):
        return refuse("STORE_INCONSISTENT", "the open refactor stage carries no record")
    decision = stage.get("decision")
    selection = stage.get("selection")
    if not (
        _is_record(decision)
        and decision.get("closed") is True
        and _is_record(selection)
        and selection.get("selected")
    ):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-plan",
            "INVALID_TRANSITION",
            "the refactor plan is sealed once the seat closed the selection of the sealed candidate block",
            created_at,
        )
    validated = validate_plan(plan.value)
    if isinstance(validated, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-plan",
            validated.code,
            "the refactor plan misses the plan output contract: " + validated.detail,
            created_at,
        )
    held = dict(stage)
    held["planSha256"] = sha256_hex(plan.value)
    if manifest_text is None:
        held["status"] = "empty"
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-plan",
            "guarded",
            "advanced",
            None,
            None,
            "the refactor plan dispatches no step, so the stage closed and the review admits the run",
            (),
            created_at,
            updates={"refactor": held},
        )
    goal = goal_projection(document)
    if isinstance(goal, Failure):
        return refuse(goal.code, goal.detail)
    parsed = parse_run_request(
        manifest_text,
        plan.value.encode("utf-8"),
        document["goalText"].encode("utf-8"),
        tuple(
            RepoIdentity(str(entry["name"]), str(entry["branch"])) for entry in declared
        ),
    )
    if isinstance(parsed, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-plan",
            parsed.code,
            "the refactor manifest does not parse: " + parsed.detail,
            created_at,
        )
    refactor = parsed.value
    if refactor.runId != document["runId"]:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-plan",
            "TICKET_INVALID",
            "the refactor manifest belongs to the run " + refactor.runId,
            created_at,
        )
    seen: List[Mapping[str, Any]] = []
    for step in refactor.steps:
        if dispatch_mode(step.dispatch) != REFACTOR_KIND:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "refactor-plan",
                "TICKET_INVALID",
                "the refactor dispatch is not a refactor dispatch: " + step.dispatch,
                created_at,
            )
        overlap = steps_overlap(seen, step.document())
        if overlap is not None:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "refactor-plan",
                "STEP_OVERLAP",
                "the refactor step "
                + str(step.number)
                + " declares the paths the refactor step "
                + str(overlap.get("number"))
                + " already seals, and one batch takes disjoint steps only",
                created_at,
            )
        seen.append(step.document())
        named = step_repository(step.document())
        if isinstance(named, Failure):
            return refuse(named.code, named.detail)
        scope = plan_scope(document, named.value)
        if isinstance(scope, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "refactor-plan",
                scope.code,
                scope.detail,
                created_at,
            )
        resolved = goal_check(goal.value, named.value)
        if isinstance(resolved, Failure):
            return refuse(resolved.code, resolved.detail)
        contained = contain_step(
            scope.value.allowedPaths,
            scope.value.contextPaths,
            step.ticket.allowedPaths,
            step.ticket.check,
            resolved.value,
        )
        if not contained.ok:
            blamed = "" if contained.paths == () else ": " + ", ".join(contained.paths)
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "refactor-plan",
                contained.code or "TICKET_OUTSIDE_GOAL",
                "the refactor plan widens the sealed plan of "
                + named.value
                + ": "
                + str(contained.reason)
                + blamed,
                created_at,
                paths=contained.paths,
            )
    measured_heads = _measured_heads(declared)
    if isinstance(measured_heads, Refusal):
        return refuse("WORKSPACE_MISMATCH", measured_heads.detail)
    heads = measured_heads.value
    for sealed in refactor.workspaces:
        head = heads.get(sealed.repo, "")
        if sealed.baseCommit != head:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "refactor-plan",
                "WORKSPACE_MISMATCH",
                _repository_prefix(document, sealed.repo)
                + "the refactor plan starts from "
                + sealed.baseCommit
                + " in "
                + sealed.repo
                + ", HEAD is "
                + head,
                created_at,
            )
    attempt = attempt_document(
        REFACTOR_KIND,
        1,
        heads[str(refactor.steps[0].repo)],
        refactor.steps[0].dispatch,
        refactor.steps[0].seam,
        [attempt_step(step.document()) for step in refactor.steps],
        created_at,
        heads,
        plan_sha256=sha256_hex(plan.value),
        manifest_sha256=sha256_hex(manifest_text),
    )
    held["status"] = "planned"
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "refactor-plan",
        "refactor-dispatched",
        "advanced",
        None,
        None,
        "the refactor plan was sealed before any step of it is dispatched",
        tuple(path for step in refactor.steps for path in step.ticket.allowedPaths),
        created_at,
        updates={"attempt": attempt, "refactor": held},
        attempt_ref={"kind": REFACTOR_KIND, "attempt": 1},
    )


def review_dispatch_blocks(
    run_dir: str, round_number: int, targets: Sequence[Mapping[str, Any]]
) -> List[str]:
    """Return the dispatch block of every review target: its round, its repo, its objective and its out dir."""
    root = os.path.realpath(run_dir)
    blocks: List[str] = []
    for target in targets:
        header = (
            "round: " + str(round_number),
            "repo: " + str(target["repo"]),
            "objective: " + str(target["objective"]),
        )
        rows = ("out-dir: " + os.path.relpath(str(target["outDir"]), root),)
        blocks.append(dispatch_block(run_dir, header, rows))
    return blocks


def sealed_review_blocks(document: Mapping[str, Any]) -> List[str]:
    """Return the dispatch blocks the sealed review carries, or none when it carries none."""
    review = document.get("review")
    blocks = review.get("dispatch") if _is_record(review) else None
    if not isinstance(blocks, list):
        return []
    return [str(block) for block in blocks]


def command_review_start(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Seal the committed range, the head and the output directory of the next review."""
    return with_lock(
        run_dir,
        lambda directory: review_start_locked(directory, request_id, expected_revision, created_at),
    )


def review_start_locked(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Seal one review under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    declared = repositories(document)
    if not declared:
        return refuse("STORE_INCONSISTENT", "the run declares no repository")
    several = len(declared) > 1
    attempt = document["attempt"]
    extra = {
        "attempt": attempt.get("number") if _is_record(attempt) else None,
        "baseHead": attempt.get("baseHead") if _is_record(attempt) else None,
    }
    payload_sha256 = request_payload("review-start", extra)
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "review-start", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, "".join(sealed_review_blocks(document)))
    if document["state"] != "guarded":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "review-start",
            "INVALID_TRANSITION",
            "the review opens from guarded, the run is " + document["state"],
            created_at,
            attempt_ref=attempt_ref(attempt) if _is_record(attempt) else None,
        )
    if document["attempts"]["review"] >= REVIEW_PASSES:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "review-start",
            "INVALID_TRANSITION",
            "the run reviews in at most "
            + str(REVIEW_PASSES)
            + " passes, and "
            + str(document["attempts"]["review"])
            + " were sealed",
            created_at,
            attempt_ref=attempt_ref(attempt) if _is_record(attempt) else None,
        )
    if not _is_record(attempt):
        return refuse("STORE_INCONSISTENT", "the guarded run carries no attempt")
    sealed_steps = sealed_plan_length(document)
    committed_steps = len(committed_step_numbers(document))
    if committed_steps < sealed_steps:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "review-start",
            "INVALID_TRANSITION",
            "the review opens after every sealed step was committed: "
            + str(committed_steps)
            + " of "
            + str(sealed_steps)
            + " steps were committed",
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    if not attempt.get("commitReceipt"):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "review-start",
            "INVALID_TRANSITION",
            "the review opens after the last step was committed and the open attempt carries no commit receipt",
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    if not refactor_closed(document):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "review-start",
            "INVALID_TRANSITION",
            "the review opens once the refactor stage of the run is closed",
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    attempts = dict(document["attempts"])
    attempts["review"] += 1
    round_number = attempts["review"]
    previous = document.get("review")
    sealed_before = previous if _is_record(previous) else None
    confirms = finding_rows(sealed_before.get("findings")) if sealed_before is not None else ()
    targets: List[Dict[str, Any]] = []
    for repo in declared:
        name = str(repo.get("name"))
        workspace = workspace_of(document, name)
        if isinstance(workspace, Failure):
            return refuse(workspace.code, workspace.detail)
        directory = str(repo["dir"])
        git = SubprocessGitRunner(directory)
        prefix = _repository_prefix(document, name)
        status = git.run(("status", "--porcelain", "--untracked-files=all"))
        if status.status != 0:
            return refuse(
                "WORKSPACE_MISMATCH",
                prefix + "git status exited " + str(status.status) + ": " + status.stderr.strip(),
            )
        if status.stdout.strip() != "":
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "review-start",
                "WORKSPACE_MISMATCH",
                prefix
                + "the review reads a committed range and the attempt still has changes: "
                + status.stdout.strip(),
                created_at,
                paths=repository_paths(status.stdout.strip().split("\n")),
                attempt_ref=attempt_ref(attempt),
            )
        head_result = git.run(("rev-parse", "HEAD"))
        if head_result.status != 0:
            return refuse(
                "WORKSPACE_MISMATCH",
                prefix
                + "git rev-parse HEAD exited "
                + str(head_result.status)
                + ": "
                + head_result.stderr.strip(),
            )
        head = head_result.stdout.strip()
        base = workspace.value["baseCommit"]
        if head == base:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "review-start",
                "WORKSPACE_MISMATCH",
                prefix
                + "HEAD is still the base commit of the run at "
                + head
                + ", so no commit is there to review",
                created_at,
                attempt_ref=attempt_ref(attempt),
            )
        range_base = (sealed_target_head(sealed_before, name) or base) if confirms else base
        target_out_dir = (
            os.path.join(review_out_dir(run_dir), name) if several else review_out_dir(run_dir)
        )
        targets.append(
            {
                "repo": name,
                "base": base,
                "rangeBase": range_base,
                "head": head,
                "objective": range_base + ".." + head,
                "outDir": target_out_dir,
                "workDir": None,
                "itemsSha256": None,
                "verdict": None,
                "counts": None,
                "gate": None,
            }
        )
    review: Dict[str, Any] = {
        "round": round_number,
        "confirms": [answer_finding_row(finding) for finding in confirms],
        "findings": [],
        "outDir": review_out_dir(run_dir),
        "workDir": None,
        "verdict": None,
        "counts": None,
        "gate": None,
        "itemsSha256": None,
    }
    if several:
        review["targets"] = targets
        review["objective"] = None
        review["base"] = None
        review["rangeBase"] = None
        review["head"] = None
        sealed_at = "over " + review_targets_text(targets)
    else:
        single = targets[0]
        review["objective"] = single["objective"]
        review["base"] = single["base"]
        review["rangeBase"] = single["rangeBase"]
        review["head"] = single["head"]
        sealed_at = "at " + str(single["head"]) + " over " + str(single["objective"])
    for target in targets:
        asked = tuple(finding for finding in confirms if finding.repo == str(target["repo"]))
        if not asked:
            continue
        out_dir = str(target["outDir"])
        os.makedirs(out_dir, exist_ok=True)
        write_text_atomic(
            out_dir,
            "confirm-r" + str(round_number) + ".json",
            json.dumps(confirm_document(asked), ensure_ascii=False, indent=2) + "\n",
        )
    blocks = review_dispatch_blocks(run_dir, round_number, targets)
    review["dispatch"] = blocks
    commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "review-start",
        "review-open",
        "advanced",
        None,
        None,
        "the review of round " + str(round_number) + " was sealed " + sealed_at,
        (),
        created_at,
        updates={"attempts": attempts, "review": review},
        attempt_ref=attempt_ref(attempt),
    )
    return Outcome(0, "".join(blocks))

ITEMS_DOCUMENT_KEYS: Tuple[str, ...] = (
    "schema",
    "agents",
    "verdict",
    "counts",
    "nodes",
    "items",
    "confirmations",
)

ITEMS_SCHEMA = "pablo-code-review/items/v1"

CONFIRMS_SCHEMA = "pablo-code-review/confirms/v1"

REVIEW_MANIFEST_KEYS: Tuple[str, ...] = (
    "target",
    "slug",
    "round",
    "head_sha",
    "worktree_head",
    "diff",
    "files",
    "prior",
)

SEVERITIES: Tuple[str, ...] = ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "GAP", "QUESTION", "FYI")

BLOCKING_SEVERITIES: Tuple[str, ...] = ("BLOCK", "HIGH", "MEDIUM")

CONFIRMATION_KEYS: Tuple[str, ...] = (
    "round",
    "id",
    "severity",
    "location",
    "title",
    "status",
    "reason",
)

CONFIRMATION_STATUSES: Tuple[str, ...] = ("resolved", "open")

GATING_AGENT_VERDICTS: Tuple[str, ...] = ("NEEDS CLARIFICATION", "UNSOUND")

REVIEW_VERDICTS: Tuple[str, ...] = ("PASS", "NEEDS WORK", "BLOCK")


@dataclass(frozen=True)
class Finding:
    """One blocking finding of a sealed review, with the round and the repository that left it."""

    round: int
    repo: str
    id: str
    severity: str
    location: str
    title: str


@dataclass(frozen=True)
class ReviewEvidence:
    """The gate of one fresh review: what the item list counts and what the gate decided."""

    verdict: str
    counts: Mapping[str, int]
    blocked: bool
    guard: Mapping[str, Any]
    itemsSha256: str
    paths: Tuple[str, ...]
    blocking: Tuple[Finding, ...]
    confirmations: Tuple[str, ...]


def review_gate_guard(evidence: Optional[ReviewEvidence], entries: Tuple[GuardCheckEntry, ...]) -> Mapping[str, Any]:
    """Return the guard the review gate leaves in a receipt."""
    status = "failed" if evidence is None or evidence.blocked else "passed"
    checks = (
        tuple(evidence.guard["checks"])
        if evidence is not None
        else tuple(
            {"name": entry.name, "status": entry.status, "detail": entry.detail} for entry in entries
        )
    )
    return {"name": "review-gate", "status": status, "checks": list(checks)}


def gate_checks(
    verdict: str, counts: Mapping[str, int], gating_agents: Tuple[str, ...]
) -> Tuple[GuardCheckEntry, ...]:
    """Return one guard entry per rule of the atelier gate."""
    entries = [
        GuardCheckEntry(
            name.lower() + "-count",
            "failed" if counts.get(name, 0) else "passed",
            str(counts.get(name, 0)) + " " + name + " item(s)",
        )
        for name in BLOCKING_SEVERITIES
    ]
    entries.append(
        GuardCheckEntry(
            "verdict", "failed" if verdict != "PASS" else "passed", "the review closed " + verdict
        )
    )
    entries.append(
        GuardCheckEntry(
            "agent-verdicts",
            "failed" if gating_agents else "passed",
            "gating agents: " + (", ".join(gating_agents) if gating_agents else "none"),
        )
    )
    return tuple(entries)


def read_review_file(path: str, code: str, label: str) -> Union[Pass[Any], Failure]:
    """Return the JSON document of a review artifact, or the rejection that refuses it."""
    raw = read_text(path, label)
    if isinstance(raw, Refusal):
        return Failure(code, raw.detail)
    try:
        return Pass(json.loads(raw.value))
    except json.JSONDecodeError as error:
        return Failure(code, label + " is not valid JSON: " + str(error))


def item_paths(items: Sequence[Any]) -> Tuple[str, ...]:
    """Return the repository paths the items of a review name, sorted and without repetition."""
    named: List[str] = []
    for item in items:
        if not _is_record(item):
            continue
        locations = item.get("locations")
        collected = locations if isinstance(locations, list) else [item.get("location")]
        for where in collected:
            path = where.get("path") if _is_record(where) else None
            if isinstance(path, str) and is_safe_repository_path(path) and path not in named:
                named.append(path)
    return tuple(sorted(named))


def _anchor_text(anchor: Any) -> str:
    """Return one anchor as path:start-end, path:start, path, or ""."""
    if not _is_record(anchor):
        return ""
    path = anchor.get("path")
    if not isinstance(path, str) or path == "":
        return ""
    start = anchor.get("start")
    if not _is_integer(start):
        return path
    end = anchor.get("end")
    if _is_integer(end) and end != start:
        return path + ":" + str(start) + "-" + str(end)
    return path + ":" + str(start)


def item_location(item: Mapping[str, Any]) -> str:
    """Return the location the item shows, or its first anchor as path:start-end, path:start or path."""
    location = item.get("location")
    if isinstance(location, str) and location != "":
        return location
    if not _is_record(location):
        locations = item.get("locations")
        first = locations[0] if isinstance(locations, list) and locations else None
        location = first if _is_record(first) else None
    return _anchor_text(location)


def blocking_findings(
    round_number: int, items: Sequence[Any], repository: str
) -> Tuple[Finding, ...]:
    """Return the blocking findings of one round, in the order the item list carries them."""
    findings: List[Finding] = []
    for item in items:
        if not _is_record(item) or item.get("severity") not in BLOCKING_SEVERITIES:
            continue
        title = item.get("title")
        findings.append(
            Finding(
                round=round_number,
                repo=repository,
                id=str(item["id"]),
                severity=str(item.get("severity")),
                location=item_location(item),
                title=title if isinstance(title, str) else "",
            )
        )
    return tuple(findings)


def answer_finding_row(finding: Finding) -> Dict[str, Any]:
    """Return the sealed row of one blocking finding."""
    return {
        "round": finding.round,
        "repo": finding.repo,
        "id": finding.id,
        "severity": finding.severity,
        "location": finding.location,
        "title": finding.title,
    }


def finding_repository(row: Mapping[str, Any], repository: str) -> str:
    """Return the repository a finding row names, or the one the row is read under."""
    name = row.get("repo")
    if isinstance(name, str) and name != "":
        return name
    return repository


def finding_rows(rows: Any, repository: str = "") -> Tuple[Finding, ...]:
    """Return the sealed finding rows that carry a positive round and a non-empty id, in order."""
    findings: List[Finding] = []
    for row in rows if isinstance(rows, (list, tuple)) else ():
        if not _is_record(row):
            continue
        round_number = row.get("round")
        identifier = row.get("id")
        if (
            not _is_integer(round_number)
            or round_number < 1
            or not isinstance(identifier, str)
            or identifier == ""
        ):
            continue
        name = finding_repository(row, repository)
        if name == "":
            continue
        severity = row.get("severity")
        location = row.get("location")
        title = row.get("title")
        findings.append(
            Finding(
                round=round_number,
                repo=name,
                id=identifier,
                severity=severity if isinstance(severity, str) else "",
                location=location if isinstance(location, str) else "",
                title=title if isinstance(title, str) else "",
            )
        )
    return tuple(findings)


def confirm_row(finding: Finding) -> Dict[str, Any]:
    """Return the row of one finding a delta round is asked to confirm."""
    return {
        "round": finding.round,
        "id": finding.id,
        "severity": finding.severity,
        "location": finding.location,
        "title": finding.title,
    }


def confirm_document(findings: Sequence[Finding]) -> Dict[str, Any]:
    """Return the confirm input of a delta round: the findings the review is asked to answer."""
    return {
        "schema": CONFIRMS_SCHEMA,
        "findings": [confirm_row(finding) for finding in findings],
    }


def finding_identities(findings: Sequence[Any], repository: str = "") -> Tuple[str, ...]:
    """Return the identity r<round>:<repo>:<id> of each object row with a positive integer round and a non-empty string id, in order."""
    identities: List[str] = []
    for row in findings:
        if not _is_record(row):
            continue
        round_number = row.get("round")
        identifier = row.get("id")
        if (
            not _is_integer(round_number)
            or round_number < 1
            or not isinstance(identifier, str)
            or identifier == ""
        ):
            continue
        name = finding_repository(row, repository)
        if name == "":
            continue
        identities.append(finding_identity(round_number, name, identifier))
    return tuple(identities)


def declared_identities(resolved: Sequence[FindingIdentity]) -> Tuple[str, ...]:
    """Return the identity r<round>:<repo>:<id> of each finding a repair manifest resolves."""
    return tuple(finding_identity(item.round, item.repo, item.id) for item in resolved)


def unresolved_finding(
    findings: Sequence[Any], resolved: Sequence[FindingIdentity], declarer: str
) -> Optional[str]:
    """Return the prose of the first identity a declaration misses or names without a sealed finding."""
    sealed = finding_identities(findings)
    declared = declared_identities(resolved)
    for identity in sealed:
        if identity not in declared:
            return (
                declarer
                + " leaves the blocking finding "
                + identity
                + " of the sealed review undeclared"
            )
    for identity in declared:
        if identity not in sealed:
            return (
                declarer + " names " + identity + ", which no sealed review left blocking"
            )
    return None


def confirmation_rows(raw: Any) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return the confirmation rows of an item list, or the rejection that refuses a malformed row."""
    if not isinstance(raw, list):
        return Failure("REVIEW_BLOCKED", "items.json.confirmations is not an array")
    rows: List[Mapping[str, Any]] = []
    for index, row in enumerate(raw):
        label = "items.json.confirmations[" + str(index) + "]"
        if not _is_record(row):
            return Failure("REVIEW_BLOCKED", label + " is not an object")
        unknown = _unknown_fields(row, CONFIRMATION_KEYS)
        if unknown:
            return Failure("REVIEW_BLOCKED", label + " carries the unknown field: " + unknown[0])
        for key in CONFIRMATION_KEYS:
            if key not in row:
                return Failure("REVIEW_BLOCKED", label + " is missing the field: " + key)
        if not _is_integer(row["round"]) or row["round"] < 1:
            return Failure("REVIEW_BLOCKED", label + " carries the round " + repr(row["round"]))
        if not isinstance(row["id"], str) or row["id"] == "":
            return Failure("REVIEW_BLOCKED", label + " carries no id")
        if row["severity"] not in SEVERITIES:
            return Failure("REVIEW_BLOCKED", label + " carries the severity " + repr(row["severity"]))
        for key in ("location", "title"):
            if not isinstance(row[key], str):
                return Failure("REVIEW_BLOCKED", label + "." + key + " must be a string")
        if row["status"] not in CONFIRMATION_STATUSES:
            return Failure("REVIEW_BLOCKED", label + ".status: must be resolved or open")
        reason = row["reason"]
        if reason is not None and (not isinstance(reason, str) or not reason.strip() or "\n" in reason):
            return Failure("REVIEW_BLOCKED", label + ".reason: must be null or a single non-empty line")
        rows.append(row)
    return Pass(tuple(rows))


def confirmation_gate(
    expected: Sequence[Any], rows: Sequence[Mapping[str, Any]], repository: str
) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return the rows of a round that answers every finding it was asked to confirm, or the rejection."""
    answered = finding_identities(rows, repository)
    asked = finding_identities(expected, repository)
    for identity in asked:
        if identity not in answered:
            return Failure("REVIEW_BLOCKED", "items.json carries no confirmation row for " + identity)
    for identity in answered:
        if identity not in asked:
            return Failure(
                "REVIEW_BLOCKED", "items.json confirms " + identity + ", which no sealed review left blocking"
            )
    return Pass(tuple(rows))


def confirmation_checks(
    expected: Sequence[Any], open_rows: Sequence[Mapping[str, Any]], repository: str
) -> Tuple[GuardCheckEntry, ...]:
    """Return one guard entry per finding the round was asked to confirm, in the order it was asked."""
    open_identities = finding_identities(open_rows, repository)
    entries: List[GuardCheckEntry] = []
    for identity in finding_identities(expected, repository):
        status = "open" if identity in open_identities else "resolved"
        entries.append(
            GuardCheckEntry(
                ("confirmation-" + identity.replace(":", "-")).lower(),
                "failed" if status == "open" else "passed",
                identity + " " + status,
            )
        )
    return tuple(entries)


def items_gate(
    raw: Any, round_number: int, expected: Sequence[Any], repository: str
) -> Union[Pass[ReviewEvidence], Failure]:
    """Return the gate the atelier computes over a fresh item list, never the verdict alone."""
    if not _is_record(raw):
        return Failure("REVIEW_BLOCKED", "items.json is not a JSON object")
    unknown = _unknown_fields(raw, ITEMS_DOCUMENT_KEYS)
    if unknown:
        return Failure("REVIEW_BLOCKED", "items.json carries the unknown field: " + unknown[0])
    for key in ITEMS_DOCUMENT_KEYS:
        if key not in raw:
            return Failure("REVIEW_BLOCKED", "items.json is missing the field: " + key)
    if raw["schema"] != ITEMS_SCHEMA:
        return Failure("REVIEW_BLOCKED", "items.json declares the schema " + repr(raw["schema"]))
    verdict = raw["verdict"]
    if verdict not in REVIEW_VERDICTS:
        return Failure("REVIEW_BLOCKED", "items.json declares the verdict " + repr(verdict))
    agents = raw["agents"]
    if not _is_record(agents):
        return Failure("REVIEW_BLOCKED", "items.json.agents is not a JSON object")
    gating: List[str] = []
    for name, one in agents.items():
        if not _is_record(one):
            return Failure("REVIEW_BLOCKED", "items.json.agents." + name + " is not a JSON object")
        if one.get("verdict") is not None and not isinstance(one.get("verdict"), str):
            return Failure("REVIEW_BLOCKED", "items.json.agents." + name + " carries no verdict")
        if one.get("verdict") in GATING_AGENT_VERDICTS:
            gating.append(name)
    declared = raw["counts"]
    if not _is_record(declared):
        return Failure("REVIEW_BLOCKED", "items.json.counts is not a JSON object")
    for name in SEVERITIES:
        if not _is_integer(declared.get(name)) or declared.get(name) < 0:
            return Failure("REVIEW_BLOCKED", "items.json.counts." + name + " is not a count")
    items = raw["items"]
    if not isinstance(items, list):
        return Failure("REVIEW_BLOCKED", "items.json.items is not an array")
    counts: Dict[str, int] = {name: 0 for name in SEVERITIES}
    for index, item in enumerate(items):
        if not _is_record(item):
            return Failure("REVIEW_BLOCKED", "items.json.items[" + str(index) + "] is not an object")
        severity = item.get("severity")
        if severity not in SEVERITIES:
            return Failure(
                "REVIEW_BLOCKED",
                "items.json.items[" + str(index) + "] carries the severity " + repr(severity),
            )
        identifier = item.get("id")
        if not isinstance(identifier, str) or identifier == "":
            return Failure("REVIEW_BLOCKED", "items.json.items[" + str(index) + "] carries no id")
        counts[severity] += 1
    if not isinstance(raw["nodes"], list):
        return Failure("REVIEW_BLOCKED", "items.json.nodes is not an array")
    rows = confirmation_rows(raw["confirmations"])
    if isinstance(rows, Failure):
        return rows
    answered = confirmation_gate(expected, rows.value, repository)
    if isinstance(answered, Failure):
        return answered
    open_rows = tuple(row for row in answered.value if row["status"] == "open")
    blocked = verdict != "PASS" or bool(gating) or any(counts[name] for name in BLOCKING_SEVERITIES) or bool(open_rows)
    checks = gate_checks(verdict, counts, tuple(sorted(gating))) + confirmation_checks(
        expected, open_rows, repository
    )
    evidence = ReviewEvidence(
        verdict=verdict,
        counts=counts,
        blocked=blocked,
        guard={"name": "review-gate", "status": "failed" if blocked else "passed", "checks": [
            {"name": entry.name, "status": entry.status, "detail": entry.detail} for entry in checks
        ]},
        itemsSha256="",
        paths=item_paths(items),
        blocking=blocking_findings(round_number, items, repository) + finding_rows(open_rows, repository),
        confirmations=finding_identities(open_rows, repository),
    )
    return Pass(evidence)


def target_review_evidence(
    sealed: Mapping[str, Any],
    target: Mapping[str, Any],
    work: str,
    git: GitRunner,
    repository: str,
) -> Union[Pass[ReviewEvidence], Failure]:
    """Return the gate one work dir leaves for its own target, or why it does not count.

    Freshness is objective: the work dir sits inside the sealed output directory, the
    manifest names the objective and the head of its own target, and the diff it carries
    is the diff of that sealed range as its repository holds it now.
    """
    round_number = sealed.get("round")
    if not _is_integer(round_number) or round_number < 1:
        return Failure("STORE_INCONSISTENT", "the sealed review carries no round")
    resolved = os.path.realpath(work)
    out_dir = os.path.realpath(str(target.get("outDir") or sealed.get("outDir", "")))
    if not resolved.startswith(out_dir + os.sep):
        return Failure(
            "REVIEW_BLOCKED",
            "the review work dir " + resolved + " is outside the sealed directory " + out_dir,
        )
    if not os.path.isdir(resolved):
        return Failure("REVIEW_BLOCKED", "the review work dir does not exist: " + resolved)
    manifest = read_review_file(
        os.path.join(resolved, "manifest.json"), "REVIEW_BLOCKED", "the review manifest"
    )
    if isinstance(manifest, Failure):
        return manifest
    record = manifest.value
    if not _is_record(record):
        return Failure("REVIEW_BLOCKED", "the review manifest is not a JSON object")
    for key in REVIEW_MANIFEST_KEYS:
        if key not in record:
            return Failure("REVIEW_BLOCKED", "the review manifest is missing the field: " + key)
    objective = str(target.get("objective", ""))
    if record["head_sha"] != target.get("head"):
        return Failure(
            "REVIEW_BLOCKED",
            "the review manifest reviewed the head "
            + repr(record["head_sha"])
            + ", the sealed head is "
            + repr(target.get("head")),
        )
    named = record["target"]
    if not _is_record(named):
        return Failure("REVIEW_BLOCKED", "the review manifest target is not a JSON object")
    text = named.get("text")
    if not isinstance(text, str) or text != objective:
        return Failure(
            "REVIEW_BLOCKED",
            "the review manifest reviews the target "
            + repr(text)
            + ", the sealed objective is "
            + repr(objective),
        )
    if not isinstance(record["diff"], str) or record["diff"] == "":
        return Failure("REVIEW_BLOCKED", "the review manifest names no diff")
    patch = read_text(os.path.join(resolved, record["diff"]), "the review diff")
    if isinstance(patch, Refusal):
        return Failure("REVIEW_BLOCKED", patch.detail)
    fresh = git.run(("-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", objective))
    if fresh.status != 0:
        return Failure(
            "REVIEW_BLOCKED",
            "git diff "
            + objective
            + " exited "
            + str(fresh.status)
            + ": "
            + fresh.stderr.strip(),
        )
    if sha256_hex(patch.value) != sha256_hex(fresh.stdout):
        return Failure(
            "REVIEW_BLOCKED",
            "the diff of the review is not the diff of " + objective + " as the repository holds it",
        )
    raw_items = read_text(os.path.join(resolved, "items.json"), "items.json")
    if isinstance(raw_items, Refusal):
        return Failure("REVIEW_BLOCKED", raw_items.detail)
    try:
        items_document = json.loads(raw_items.value)
    except json.JSONDecodeError as error:
        return Failure("REVIEW_BLOCKED", "items.json is not valid JSON: " + str(error))
    confirmed = sealed.get("confirms") if isinstance(sealed.get("confirms"), list) else []
    gate = items_gate(
        items_document,
        round_number,
        [row for row in confirmed if _is_record(row) and row.get("repo") == repository],
        repository,
    )
    if isinstance(gate, Failure):
        return gate
    return Pass(
        ReviewEvidence(
            verdict=gate.value.verdict,
            counts=gate.value.counts,
            blocked=gate.value.blocked,
            guard=gate.value.guard,
            itemsSha256=sha256_hex(raw_items.value),
            paths=gate.value.paths,
            blocking=gate.value.blocking,
            confirmations=gate.value.confirmations,
        )
    )


def command_review_record(
    run_dir: str, works: Sequence[str], request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Record a fresh review and decide the gate the atelier computes over its items."""
    return with_lock(
        run_dir,
        lambda directory: review_record_locked(
            directory, works, request_id, expected_revision, created_at
        ),
    )


def review_blocked_transition(
    run_dir: str,
    document: Mapping[str, Any],
    request_id: str,
    payload_sha256: str,
    detail: str,
    created_at: str,
) -> Outcome:
    """Return the rejection of a review whose work dirs leave no gate to count."""
    return reject_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "review-record",
        "REVIEW_BLOCKED",
        detail,
        created_at,
        guard=review_gate_guard(None, (GuardCheckEntry("freshness", "failed", detail),)),
    )


def bind_review_works(
    targets: Sequence[Mapping[str, Any]], works: Sequence[str]
) -> Union[Pass[Dict[str, str]], Failure]:
    """Return every work dir of a review bound to the target whose sealed output directory holds it."""
    held = [
        (str(target["repo"]), os.path.realpath(str(target.get("outDir") or "")))
        for target in targets
    ]
    bound: Dict[str, str] = {}
    for work in works:
        resolved = os.path.realpath(work)
        inside = [row for row in held if row[1] != "" and resolved.startswith(row[1] + os.sep)]
        if not inside:
            return Failure(
                "REVIEW_BLOCKED",
                "the review work dir "
                + resolved
                + " is outside the sealed directory of every target: "
                + ", ".join(out_dir for _, out_dir in held),
            )
        name = max(inside, key=lambda row: len(row[1]))[0]
        if name in bound:
            return Failure(
                "REVIEW_BLOCKED",
                "the review of " + name + " received two work dirs: " + bound[name] + " and " + resolved,
            )
        bound[name] = resolved
    for name, _ in held:
        if name not in bound:
            return Failure("REVIEW_BLOCKED", "the review of " + name + " received no work dir")
    return Pass(bound)


def target_review_row(
    target: Mapping[str, Any], evidence: ReviewEvidence, work: str
) -> Dict[str, Any]:
    """Return one sealed target row with its work dir, its items hash, its verdict, its counts and its gate."""
    return dict(
        target,
        workDir=work,
        itemsSha256=evidence.itemsSha256,
        verdict=evidence.verdict,
        counts=dict(evidence.counts),
        gate="blocked" if evidence.blocked else "clean",
    )


def review_record_locked(
    run_dir: str, works: Sequence[str], request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Commit the gate of one review under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    declared = [str(repo.get("name")) for repo in repositories(document)]
    if not declared:
        return refuse("STORE_INCONSISTENT", "the run declares no repository")
    several = len(declared) > 1
    payload_sha256 = request_payload(
        "review-record", {"works": [os.path.realpath(work) for work in works]}
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "review-record", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] != "review-open":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "review-record",
            "INVALID_TRANSITION",
            "the review is recorded from review-open, the run is " + document["state"],
            created_at,
        )
    review = document["review"]
    if not _is_record(review):
        return refuse("STORE_INCONSISTENT", "the open review is not a sealed review")
    read = review_targets(document)
    if isinstance(read, Failure):
        return refuse(read.code, read.detail)
    targets = read.value
    covered = sorted(str(target["repo"]) for target in targets)
    if covered != sorted(declared):
        return refuse(
            "STORE_INCONSISTENT",
            "the sealed review names the targets "
            + ", ".join(covered)
            + " and the run declares "
            + ", ".join(declared),
        )
    bound = bind_review_works(targets, works)
    if isinstance(bound, Failure):
        return review_blocked_transition(
            run_dir, document, request_id, payload_sha256, bound.detail, created_at
        )
    rows: Dict[str, ReviewEvidence] = {}
    for target in targets:
        name = str(target["repo"])
        repo = repository_named(document, name)
        if isinstance(repo, Failure):
            return refuse(repo.code, repo.detail)
        evaluated = target_review_evidence(
            review, target, bound.value[name], SubprocessGitRunner(str(repo.value["dir"])), name
        )
        if isinstance(evaluated, Failure):
            return review_blocked_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                _repository_prefix(document, name) + evaluated.detail,
                created_at,
            )
        rows[name] = evaluated.value
    ordered = [(str(target["repo"]), rows[str(target["repo"])]) for target in targets]
    evidence = aggregate_gate(ordered, several) if len(ordered) > 1 else ordered[0][1]
    sealed_rows = [
        target_review_row(target, rows[str(target["repo"])], bound.value[str(target["repo"])])
        for target in targets
    ]
    sealed = dict(review)
    if several:
        sealed["targets"] = sealed_rows
        sealed["itemsSha256"] = None
    else:
        for key in ("workDir", "itemsSha256", "verdict", "counts", "gate"):
            sealed[key] = sealed_rows[0][key]
    sealed["verdict"] = evidence.verdict
    sealed["counts"] = dict(evidence.counts)
    sealed["gate"] = "blocked" if evidence.blocked else "clean"
    sealed["findings"] = [answer_finding_row(finding) for finding in evidence.blocking]
    updates: Dict[str, Any] = {"review": sealed}
    where = "over " + str(len(targets)) + " repositories" if several else "at " + str(review["head"])
    if not evidence.blocked:
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "review-record",
            "review-clean",
            "advanced",
            None,
            evidence.guard,
            "the fresh review of round "
            + str(review["round"])
            + " "
            + where
            + " carries no blocking finding",
            evidence.paths,
            created_at,
            updates=updates,
        )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "review-record",
        "review-recorded",
        "advanced",
        None,
        evidence.guard,
        "the review of round "
        + str(review["round"])
        + " "
        + where
        + " blocks"
        + (
            " and its single repair cycle is required"
            if review["round"] == 1
            else " after the single repair cycle, so the direct fix of its blocking findings is required"
        ),
        evidence.paths,
        created_at,
        updates=updates,
    )


def combined_verdict(verdicts: Sequence[str]) -> str:
    """Return the verdict of a gate over several item lists: the strongest any of them closed."""
    for candidate in ("BLOCK", "NEEDS WORK"):
        if candidate in verdicts:
            return candidate
    return "PASS"


def aggregate_gate(
    rows: Sequence[Tuple[str, ReviewEvidence]], qualified: bool
) -> ReviewEvidence:
    """Return one gate over the gate of every repository, counting the items of all of them."""
    counts = {name: sum(row.counts.get(name, 0) for _, row in rows) for name in SEVERITIES}
    verdict = combined_verdict([row.verdict for _, row in rows])
    blocked = any(row.blocked for _, row in rows)
    checks = [
        GuardCheckEntry(
            (name + "-" if qualified else "") + entry["name"],
            entry["status"],
            (name + ": " if qualified else "") + entry["detail"],
        )
        for name, row in rows
        for entry in row.guard.get("checks", [])
    ]
    return ReviewEvidence(
        verdict=verdict,
        counts=counts,
        blocked=blocked,
        guard={
            "name": "review-gate",
            "status": "failed" if blocked else "passed",
            "checks": [
                {"name": entry.name, "status": entry.status, "detail": entry.detail}
                for entry in checks
            ],
        },
        itemsSha256="",
        paths=tuple(sorted({path for _, row in rows for path in row.paths})),
        blocking=tuple(finding for _, row in rows for finding in row.blocking),
        confirmations=tuple(identity for _, row in rows for identity in row.confirmations),
    )


def dispatch_mode(dispatch: str) -> Optional[str]:
    """Return the mode a sealed dispatch declares, or None when it declares none."""
    for mode in ("tdd", "refactor"):
        if re.search(r"mode:\s*" + mode + r"\b", dispatch):
            return mode
    return None


def command_repair_open(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Open the single repair cycle of the run."""
    return with_lock(
        run_dir,
        lambda directory: repair_open_locked(directory, request_id, expected_revision, created_at),
    )


def repair_open_locked(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Open a repair cycle under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    review = document["review"]
    payload_sha256 = request_payload(
        "repair-open", {"reviewRound": review.get("round") if _is_record(review) else None}
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "repair-open", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    round_number = review.get("round") if _is_record(review) else None
    if round_number != 1:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "repair-open",
            "INVALID_TRANSITION",
            "a repair cycle follows the blocked first pass, the sealed review is round "
            + str(round_number),
            created_at,
        )
    if document["attempts"]["repair"] >= 1:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "repair-open",
            "ATTEMPT_BUDGET_EXHAUSTED",
            "the run already spent its single repair cycle",
            created_at,
        )
    if document["state"] != "review-recorded":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "repair-open",
            "INVALID_TRANSITION",
            "a repair opens from review-recorded, the run is " + document["state"],
            created_at,
        )
    attempts = dict(document["attempts"])
    attempts["repair"] += 1
    staged = {
        "plan": staging_path(run_dir, "repair", STAGED_PLAN_FILE),
        "manifest": staging_path(run_dir, "repair", STAGED_MANIFEST_FILE),
    }
    os.makedirs(os.path.dirname(staged["plan"]), exist_ok=True)
    sealed_review = dict(review)
    kept = sealed_review.get("staging")
    sealed_review["staging"] = dict(kept if _is_record(kept) else {}, repair=staged)
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "repair-open",
        "repair-open",
        "advanced",
        None,
        None,
        "the repair cycle " + str(attempts["repair"]) + " was opened",
        (),
        created_at,
        updates={"attempts": attempts, "review": sealed_review},
    )


@dataclass(frozen=True)
class RepairStartStep:
    """One step a repair-start manifest declares: the step it repairs, how it seals and the ticket it runs with."""

    number: Optional[int]
    repo: str
    dispatch: str
    seam: str
    ticket: Ticket
    document: Mapping[str, Any]


@dataclass(frozen=True)
class RepairStartManifest:
    """The manifest one repair-start seals, read by the reader of the blocked round it answers."""

    runId: str
    resolved: Tuple[FindingIdentity, ...]
    steps: Tuple[RepairStartStep, ...]
    baseCommits: Mapping[str, str]


@dataclass(frozen=True)
class AreaRefusal:
    """The area a repair manifest leaves: the phrase of the refusal and the paths that left it."""

    label: str
    code: str
    reason: str
    paths: Tuple[str, ...]


def repair_start_direct_fix(document: Mapping[str, Any]) -> bool:
    """Return whether the run admits the direct fix of a blocked second pass."""
    review = document["review"]
    if document["state"] != "review-recorded" or not _is_record(review):
        return False
    return review.get("round") == REVIEW_PASSES and review.get("gate") == "blocked"


def fix_manifest_finding_repositories(manifest: RepairStartManifest) -> Optional[str]:
    """Return the refusal of a direct fix whose steps and findings name different repositories."""
    resolved = {identity.repo for identity in manifest.resolved}
    declared = {step.repo for step in manifest.steps}
    missing = sorted(resolved - declared)
    if missing:
        return (
            "the fix manifest names no step for the repository "
            + missing[0]
            + ", whose findings its resolvedFindings name"
        )
    unrelated = sorted(declared - resolved)
    if unrelated:
        return (
            "the fix manifest names a step for the repository "
            + unrelated[0]
            + ", which resolves no finding of its resolvedFindings"
        )
    return None


def fix_manifest_subject(
    text: str, checks: Mapping[str, TicketCheck]
) -> Union[Pass[RepairStartManifest], Failure]:
    """Return the direct fix manifest a blocked second pass stages, or the rejection that refuses it."""
    parsed = parse_fix_manifest(text)
    if isinstance(parsed, Failure):
        return parsed
    fix = parsed.value
    steps: List[RepairStartStep] = []
    for number, row in enumerate(fix["steps"], start=1):
        check = checks.get(row["repo"])
        if check is None:
            return Failure(
                "TICKET_INVALID",
                "the fix manifest step names the repository "
                + row["repo"]
                + ", which the run does not declare",
            )
        ticket = Ticket(row["allowedPaths"], row["contextPaths"], check)
        steps.append(
            RepairStartStep(
                None,
                row["repo"],
                row["dispatch"],
                row["seam"],
                ticket,
                {
                    "number": number,
                    "repo": row["repo"],
                    "dispatch": row["dispatch"],
                    "seam": row["seam"],
                    "ticket": ticket_document(ticket),
                },
            )
        )
    return Pass(RepairStartManifest(fix["runId"], fix["resolved"], tuple(steps), {}))


def repair_manifest_subject(
    text: str,
    plan_bytes: bytes,
    goal_bytes: bytes,
    identities: Tuple[RepoIdentity, ...],
) -> Union[Pass[RepairStartManifest], Failure]:
    """Return the repair cycle manifest read as a schema-4 request, or the rejection that refuses it."""
    parsed = parse_run_request(text, plan_bytes, goal_bytes, identities)
    if isinstance(parsed, Failure):
        return parsed
    repair = parsed.value
    return Pass(
        RepairStartManifest(
            repair.runId,
            repair.resolvedFindings,
            tuple(
                RepairStartStep(
                    step.number,
                    step.repo,
                    step.dispatch,
                    step.seam,
                    step.ticket,
                    step.document(),
                )
                for step in repair.steps
            ),
            {workspace.repo: workspace.baseCommit for workspace in repair.workspaces},
        )
    )


@dataclass(frozen=True)
class RepairArea:
    """The paths one area of a repair manifest must stay inside, named as the refusal phrase."""

    label: str
    allowedPaths: Tuple[str, ...]
    forbiddenPaths: Tuple[str, ...]


def repair_start_areas(goal: GoalProjection, scope: PlanScope) -> Tuple[RepairArea, ...]:
    """Return the two areas a repair manifest must stay inside, each named as the refusal phrases it."""
    return (
        RepairArea("the repair manifest leaves the goal", goal.areaScope, goal.forbiddenPaths),
        RepairArea(
            "the repair manifest leaves the sealed plan and refactor",
            scope.allowedPaths,
            scope.contextPaths,
        ),
    )


def refused_area(
    areas: Sequence[RepairArea],
    ticket: Ticket,
    goal_check: TicketCheck,
) -> Optional[AreaRefusal]:
    """Return the first area the paths or the check of a repair manifest leave, or None when it holds them."""
    for area in areas:
        contained = contain_step(
            area.allowedPaths, area.forbiddenPaths, ticket.allowedPaths, ticket.check, goal_check
        )
        if contained.ok:
            continue
        return AreaRefusal(
            area.label,
            contained.code or "TICKET_OUTSIDE_GOAL",
            str(contained.reason),
            contained.paths,
        )
    return None


@dataclass(frozen=True)
class RepairStartVariant:
    """One repair-start flow: the repair cycle of an open round or the direct fix of a blocked pass."""

    sealsPlan: bool
    request: str
    expectedState: Optional[str]
    attemptKind: str
    attemptNumber: int
    transition: str
    reason: str
    manifestPath: Callable[
        [str, Mapping[str, Any], Optional[str]], Union[Pass[str], Failure]
    ]
    manifestSubject: Callable[..., Union[Pass[RepairStartManifest], Failure]]
    paths: Callable[[RepairStartManifest], Tuple[str, ...]]
    reviewUpdate: Optional[Callable[[Mapping[str, Any], str], Mapping[str, Any]]]


def direct_fix_manifest_path(
    run_dir: str, review: Mapping[str, Any], manifest_path: Optional[str]
) -> Union[Pass[str], Failure]:
    """Return the fix manifest of a blocked second pass, refused unless the request names the sealed one."""
    staged = sealed_staged_path(review, "staging", "fixManifest") or staging_path(
        run_dir, "fix", STAGED_MANIFEST_FILE
    )
    return staged_read_path(manifest_path, staged, "repair manifest")


def repair_cycle_manifest_path(
    run_dir: str, review: Mapping[str, Any], manifest_path: Optional[str]
) -> Union[Pass[str], Failure]:
    """Return the manifest the request names for the open repair cycle."""
    if manifest_path is None:
        return Failure(None, "--manifest is required to seal the repair manifest")
    return Pass(manifest_path)


def direct_fix_subject(
    text: str,
    checks: Mapping[str, TicketCheck],
    plan_text: Optional[str],
    document: Mapping[str, Any],
) -> Union[Pass[RepairStartManifest], Failure]:
    """Return the direct fix manifest a blocked second pass stages, or the rejection that refuses it."""
    return fix_manifest_subject(text, checks)


def repair_cycle_subject(
    text: str,
    checks: Mapping[str, TicketCheck],
    plan_text: Optional[str],
    document: Mapping[str, Any],
) -> Union[Pass[RepairStartManifest], Failure]:
    """Return the repair cycle manifest read as a schema-4 request, or the rejection that refuses it."""
    declared = repositories(document)
    if not declared:
        return Failure("STORE_INCONSISTENT", "the run declares no repository to repair")
    return repair_manifest_subject(
        text,
        (plan_text or "").encode("utf-8"),
        document["goalText"].encode("utf-8"),
        tuple(
            RepoIdentity(str(repo.get("name")), str(repo.get("branch"))) for repo in declared
        ),
    )


def manifest_step_paths(manifest: RepairStartManifest) -> Tuple[str, ...]:
    """Return the paths every sealed step of a repair manifest names."""
    return tuple(path for step in manifest.steps for path in step.ticket.allowedPaths)


def direct_fix_review_update(
    review: Mapping[str, Any], staged_manifest: str
) -> Mapping[str, Any]:
    """Return the sealed review the direct fix reads its staged manifest from."""
    sealed_review = dict(review)
    kept = sealed_review.get("staging")
    sealed_review["staging"] = dict(kept if _is_record(kept) else {}, fixManifest=staged_manifest)
    return sealed_review


def repair_attempt_step(step: RepairStartStep, certificate: str) -> Dict[str, Any]:
    """Return one sealed step of a repair or fix attempt, with the certificate path its agent stages."""
    record = attempt_step(step.document)
    staging = certified_staging(step.document, {}, certificate)
    if staging:
        record["staging"] = staging
    return record


def repair_start_variant(document: Mapping[str, Any]) -> RepairStartVariant:
    """Return the flow the run selects: the direct fix of a blocked second pass or the repair cycle."""
    if repair_start_direct_fix(document):
        return RepairStartVariant(
            sealsPlan=False,
            request="fix-start",
            expectedState=None,
            attemptKind=FIX_KIND,
            attemptNumber=1,
            transition="fix-dispatched",
            reason="the direct fix of the blocked second pass was sealed before its step is dispatched",
            manifestPath=direct_fix_manifest_path,
            manifestSubject=direct_fix_subject,
            paths=manifest_step_paths,
            reviewUpdate=direct_fix_review_update,
        )
    return RepairStartVariant(
        sealsPlan=True,
        request="repair-start",
        expectedState="repair-open",
        attemptKind=REPAIR_KIND,
        attemptNumber=document["attempts"]["repair"],
        transition="repair-dispatched",
        reason="the contained repair plan was sealed before its step is dispatched",
        manifestPath=repair_cycle_manifest_path,
        manifestSubject=repair_cycle_subject,
        paths=manifest_step_paths,
        reviewUpdate=None,
    )


def command_repair_start(
    run_dir: str,
    plan_path: Optional[str],
    manifest_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Seal the repair plan of the open cycle or the direct fix of a blocked second pass."""
    return with_lock(
        run_dir,
        lambda directory: repair_start_locked(
            directory, plan_path, manifest_path, request_id, expected_revision, created_at
        ),
    )


def repair_start_locked(
    run_dir: str,
    plan_path: Optional[str],
    manifest_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Seal the plan of the open repair cycle or the direct fix of a blocked second pass, under the lock."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    review = document["review"]
    variant = repair_start_variant(document)
    if not variant.sealsPlan and plan_path is not None:
        return refuse(
            None, "the direct fix of a blocked second pass seals no plan: " + plan_path
        )
    if variant.sealsPlan and plan_path is None:
        return refuse(None, "--plan is required to seal the repair plan")
    staged = variant.manifestPath(run_dir, review, manifest_path)
    if isinstance(staged, Failure):
        return refuse(staged.code, staged.detail)
    staged_manifest = staged.value
    plan_text: Optional[str] = None
    if variant.sealsPlan and plan_path is not None:
        plan = read_text(plan_path, "the repair plan")
        if isinstance(plan, Refusal):
            return refuse(plan.code, plan.detail)
        plan_text = plan.value
    manifest = read_text(staged_manifest, "the repair manifest")
    if isinstance(manifest, Refusal):
        return refuse(manifest.code, manifest.detail)
    payload_sha256 = request_payload(
        "repair-start",
        {
            "planSha256": "" if plan_text is None else sha256_hex(plan_text),
            "manifestSha256": sha256_hex(manifest.value),
        },
    )
    requested = variant.request
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, requested, created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if variant.expectedState is not None and document["state"] != variant.expectedState:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            "INVALID_TRANSITION",
            "the repair plan is sealed from "
            + variant.expectedState
            + ", the run is "
            + document["state"],
            created_at,
        )
    goal = goal_projection(document)
    if isinstance(goal, Failure):
        return refuse(goal.code, goal.detail)
    declared = tuple(str(repo.get("name")) for repo in repositories(document))
    effective = declared_checks(goal.value, declared)
    if isinstance(effective, Failure):
        return refuse(effective.code, effective.detail)
    checks = dict(effective.value)
    subject = variant.manifestSubject(manifest.value, checks, plan_text, document)
    if isinstance(subject, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            subject.code,
            "the repair manifest does not parse: " + subject.detail,
            created_at,
        )
    sealed_manifest = subject.value
    if sealed_manifest.runId != document["runId"]:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            "TICKET_INVALID",
            "the repair manifest belongs to the run " + sealed_manifest.runId,
            created_at,
        )
    seen: List[Mapping[str, Any]] = []
    for repaired in sealed_manifest.steps:
        if dispatch_mode(repaired.dispatch) != "tdd":
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                requested,
                "TICKET_INVALID",
                "the repair dispatch is not a tdd dispatch: " + repaired.dispatch,
                created_at,
            )
        overlap = steps_overlap(seen, repaired.document)
        if overlap is not None:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                requested,
                "STEP_OVERLAP",
                "the repair step "
                + str(repaired.number)
                + " declares the paths the repair step "
                + str(overlap.get("number"))
                + " already seals, and the manifest takes disjoint steps only",
                created_at,
            )
        seen.append(repaired.document)
        scope = fix_scope(document, repaired.repo)
        if isinstance(scope, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                requested,
                scope.code,
                scope.detail,
                created_at,
            )
        refused = refused_area(
            repair_start_areas(goal.value, scope.value),
            repaired.ticket,
            checks[repaired.repo],
        )
        if refused is None:
            continue
        blamed = "" if refused.paths == () else ": " + ", ".join(refused.paths)
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            refused.code,
            _repository_prefix(document, repaired.repo)
            + refused.label
            + ": "
            + refused.reason
            + blamed,
            created_at,
            paths=refused.paths,
        )
    left = review.get("findings") if _is_record(review) else None
    unresolved = unresolved_finding(
        left if isinstance(left, list) else [],
        sealed_manifest.resolved,
        "the repair manifest",
    )
    if unresolved is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            "TICKET_INVALID",
            unresolved,
            created_at,
        )
    if variant.attemptKind == FIX_KIND:
        unrelated = fix_manifest_finding_repositories(sealed_manifest)
        if unrelated is not None:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                requested,
                "TICKET_INVALID",
                unrelated,
                created_at,
            )
    measured = _measured_heads(repositories(document))
    if isinstance(measured, Refusal):
        return refuse("WORKSPACE_MISMATCH", measured.detail)
    heads = measured.value
    for name, base in sealed_manifest.baseCommits.items():
        head = heads.get(name, "")
        if base == head:
            continue
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            "WORKSPACE_MISMATCH",
            _repository_prefix(document, name)
            + "the repair starts from "
            + base
            + ", HEAD is "
            + head,
            created_at,
        )
    kind = variant.attemptKind
    attempt = attempt_document(
        kind,
        variant.attemptNumber,
        heads[sealed_manifest.steps[0].repo],
        sealed_manifest.steps[0].dispatch,
        sealed_manifest.steps[0].seam,
        [
            repair_attempt_step(
                step, staged_attempt_certificate(run_dir, kind, step.document["number"])
            )
            for step in sealed_manifest.steps
        ],
        created_at,
        heads,
        plan_sha256=None if plan_text is None else sha256_hex(plan_text),
        manifest_sha256=sha256_hex(manifest.value),
    )
    updates: Dict[str, Any] = {"attempt": attempt}
    if variant.reviewUpdate is not None:
        updates["review"] = variant.reviewUpdate(review, staged_manifest)
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        requested,
        variant.transition,
        "advanced",
        None,
        None,
        variant.reason,
        variant.paths(sealed_manifest),
        created_at,
        updates=updates,
        attempt_ref={"kind": kind, "attempt": attempt["number"]},
    )


def fix_resolved_findings(value: Any) -> Union[Pass[Tuple[FindingIdentity, ...]], Failure]:
    """Return the findings a fix manifest resolves, or the rejection that refuses its shape."""
    if not isinstance(value, list):
        return Failure(
            "TICKET_INVALID", "the fix manifest resolvedFindings must be an array of JSON objects"
        )
    identities: List[FindingIdentity] = []
    for row in value:
        if not _is_record(row):
            return Failure(
                "TICKET_INVALID", "the fix manifest resolvedFindings row is not a JSON object"
            )
        unknown = _unknown_fields(row, FINDING_IDENTITY_KEYS)
        if unknown:
            return Failure(
                "TICKET_INVALID", "resolvedFindings carries the unknown field: " + unknown[0]
            )
        round_number = row.get("round")
        if isinstance(round_number, bool) or not isinstance(round_number, int) or round_number < 1:
            return Failure(
                "TICKET_INVALID", "resolvedFindings.round must be a positive integer"
            )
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
    return Pass(tuple(identities))


def fix_paths(value: Any) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the paths one fix step declares, or the rejection that refuses its shape."""
    allowed = declared_paths(value.get("allowedPaths"), "the fix manifest step.allowedPaths")
    if isinstance(allowed, Failure):
        return allowed
    if not allowed.value:
        return Failure("TICKET_INVALID", "the fix manifest step names no allowed path")
    return allowed


def fix_step(value: Any) -> Union[Pass[Dict[str, Any]], Failure]:
    """Return one closed step of a fix manifest, or the rejection that refuses its shape."""
    if not _is_record(value):
        return Failure("TICKET_INVALID", "the fix manifest step is not a JSON object")
    unknown = _unknown_fields(value, FIX_STEP_KEYS)
    if unknown:
        return Failure(
            "TICKET_INVALID", "the fix manifest step carries the unknown field: " + unknown[0]
        )
    for key in FIX_STEP_KEYS:
        if key not in value:
            return Failure("TICKET_INVALID", "the fix manifest step is missing the field: " + key)
    dispatch = value["dispatch"]
    if not isinstance(dispatch, str) or dispatch == "":
        return Failure(
            "TICKET_INVALID", "the fix manifest step.dispatch must be a non-empty string"
        )
    seam = value["seam"]
    if not isinstance(seam, str) or seam == "":
        return Failure("TICKET_INVALID", "the fix manifest step.seam must be a non-empty string")
    repository = value["repo"]
    if not isinstance(repository, str) or repository == "":
        return Failure(
            "TICKET_INVALID", "the fix manifest step.repo must be a non-empty string"
        )
    allowed = fix_paths(value)
    if isinstance(allowed, Failure):
        return allowed
    context = declared_paths(value.get("contextPaths"), "the fix manifest step.contextPaths")
    if isinstance(context, Failure):
        return context
    return Pass(
        {
            "repo": repository,
            "dispatch": dispatch,
            "seam": seam,
            "allowedPaths": allowed.value,
            "contextPaths": context.value,
        }
    )


def fix_manifest_steps(value: Any) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return the closed steps of a fix manifest, one per repository it repairs."""
    if not isinstance(value, list) or not value:
        return Failure(
            "TICKET_INVALID", "the fix manifest steps must be a non-empty array of JSON objects"
        )
    steps: List[Mapping[str, Any]] = []
    for row in value:
        parsed = fix_step(row)
        if isinstance(parsed, Failure):
            return parsed
        repeated = [str(step["repo"]) for step in steps if step["repo"] == parsed.value["repo"]]
        if repeated:
            return Failure(
                "TICKET_INVALID",
                "the fix manifest declares two steps for the repository " + repeated[0],
            )
        steps.append(parsed.value)
    return Pass(tuple(steps))


def parse_fix_manifest(text: str) -> Union[Pass[Dict[str, Any]], Failure]:
    """Return the closed fix manifest a direct fix is sealed with, or the rejection that refuses it."""
    try:
        raw = json.loads(text)
    except ValueError as error:
        return Failure("TICKET_INVALID", "the fix manifest is not valid JSON: " + str(error))
    if not _is_record(raw):
        return Failure("TICKET_INVALID", "the fix manifest is not a JSON object")
    unknown = _unknown_fields(raw, FIX_MANIFEST_KEYS)
    if unknown:
        return Failure(
            "TICKET_INVALID", "the fix manifest carries the unknown field: " + unknown[0]
        )
    for key in FIX_MANIFEST_KEYS:
        if key not in raw:
            return Failure("TICKET_INVALID", "the fix manifest is missing the field: " + key)
    run_id = raw["runId"]
    if not isinstance(run_id, str) or run_id == "":
        return Failure("TICKET_INVALID", "the fix manifest runId must be a non-empty string")
    resolved = fix_resolved_findings(raw["resolvedFindings"])
    if isinstance(resolved, Failure):
        return resolved
    steps = fix_manifest_steps(raw["steps"])
    if isinstance(steps, Failure):
        return steps
    return Pass({"runId": run_id, "resolved": resolved.value, "steps": steps.value})


def fix_scope(
    document: Mapping[str, Any], repository: str
) -> Union[Pass[PlanScope], Failure]:
    """Return the paths a repair may change in one repository: the union of its plan's and its refactor's sealed steps."""
    scope = plan_scope(document, repository)
    if isinstance(scope, Failure):
        return scope
    allowed: List[Tuple[str, ...]] = [scope.value.allowedPaths]
    context: List[Tuple[str, ...]] = [scope.value.contextPaths]
    attempt = sealed_attempt(document, REFACTOR_KIND)
    if attempt is not None:
        tickets = attempt_step_tickets(attempt, repository)
        if isinstance(tickets, Failure):
            return tickets
        allowed.extend(ticket.allowedPaths for ticket in tickets.value)
        context.extend(ticket.contextPaths for ticket in tickets.value)
    return Pass(PlanScope(_union_paths(allowed), _union_paths(context)))


def repair_report_names(directory: str) -> Tuple[str, ...]:
    """Return the report files a reports dir holds, sorted by name."""
    return tuple(
        sorted(
            name
            for name in os.listdir(directory)
            if name.endswith(".md") and os.path.isfile(os.path.join(directory, name))
        )
    )


def repair_record_locked(
    run_dir: str, reports: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Seal the reports of the repair under the lock, or return the rejection that refuses them."""
    resolved = os.path.realpath(reports)
    if not os.path.isdir(resolved):
        return refuse(None, "the reports directory does not exist: " + resolved)
    names = repair_report_names(resolved)
    texts: List[str] = []
    for name in names:
        report = read_text(os.path.join(resolved, name), "the repair report " + name)
        if isinstance(report, Refusal):
            return refuse(report.code, report.detail)
        texts.append(report.value)
    payload_sha256 = request_payload(
        "repair-record", {"reportSha256s": [sha256_hex(text) for text in texts]}
    )
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "repair-record", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] != "repair-dispatched":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "repair-record",
            "INVALID_TRANSITION",
            "the repair reports are recorded from repair-dispatched, the run is " + document["state"],
            created_at,
        )
    attempt = document["attempt"]
    if not _is_record(attempt) or not isinstance(attempt.get("steps"), list):
        return refuse("STORE_INCONSISTENT", "the dispatked repair carries no sealed step")
    steps = attempt["steps"]
    if len(texts) != len(steps):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "repair-record",
            "TICKET_INVALID",
            "the repair sealed "
            + str(len(steps))
            + " step(s) and the reports dir holds "
            + str(len(texts))
            + " report(s)",
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    defects: List[str] = []
    for name, text in zip(names, texts):
        defects.extend(name + ": " + defect for defect in report_defects(text))
    if defects:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "repair-record",
            "TICKET_INVALID",
            "a repair report is not closed: " + "; ".join(defects),
            created_at,
            attempt_ref=attempt_ref(attempt),
        )
    sealed = dict(attempt)
    sealed["reportSha256s"] = [sha256_hex(text) for text in texts]
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "repair-record",
        "repair-recorded",
        "advanced",
        None,
        None,
        "every sealed step of the repair carries one closed S7 report",
        (),
        created_at,
        updates={"attempt": sealed},
        attempt_ref=attempt_ref(attempt),
    )


OPERATION_KINDS: Tuple[str, ...] = (
    "delete",
    "push",
    "rebase",
    "global-install",
    "open-pr",
)

OPERATION_KEYS: Mapping[str, Tuple[str, ...]] = {
    "delete": ("kind", "operationId", "repo", "paths"),
    "push": ("kind", "operationId", "repo", "remote"),
    "rebase": ("kind", "operationId", "repo", "baseRef"),
    "global-install": ("kind", "operationId", "argv", "verifyArgv"),
    "open-pr": ("kind", "operationId", "repo", "title", "bodyFile"),
}

OPERATION_CRITERIA: Mapping[str, str] = {
    "allow": "allow when the operation is the one the approved step needs and touches nothing the goal forbids",
    "deny": "deny when the operation reaches a path, a ref, a remote or a global tool the approved plan and goal did not authorize",
}

COORDINATOR_ARTIFACTS: Mapping[str, Tuple[str, ...]] = {
    "goal": GOAL_KEYS,
    "goal.check": CHECK_KEYS,
    "manifest": RUN_REQUEST_KEYS,
    "manifest.approvedPlan": APPROVED_PLAN_KEYS,
    "manifest.step": STEP_KEYS,
    "manifest.workspace": WORKSPACE_KEYS,
    "manifest.planQuestions": (),
    "manifest.operation.delete": OPERATION_KEYS["delete"],
    "manifest.operation.push": OPERATION_KEYS["push"],
    "manifest.operation.rebase": OPERATION_KEYS["rebase"],
    "manifest.operation.global-install": OPERATION_KEYS["global-install"],
    "manifest.operation.open-pr": OPERATION_KEYS["open-pr"],
    "refactor.candidate": REFACTOR_CANDIDATE_KEYS,
    "repair.manifest": FIX_MANIFEST_KEYS,
    "repair.manifest.step": FIX_STEP_KEYS,
    "manifest.resolvedFindings": RESOLUTION_KEYS,
    "analyst.rows": ANALYST_ROW_KEYS,
}

GLOB_MARKERS: Tuple[str, ...] = ("*", "?", "[")


@dataclass(frozen=True)
class Delete:
    """The removal of exact tracked files the run approved."""

    operationId: str
    repo: str
    paths: Tuple[str, ...]
    kind = "delete"


@dataclass(frozen=True)
class Push:
    """The publication of the run branch, and of that branch alone."""

    operationId: str
    repo: str
    remote: str
    kind = "push"


@dataclass(frozen=True)
class Rebase:
    """The rebase of the run branch onto an approved base."""

    operationId: str
    repo: str
    baseRef: str
    kind = "rebase"


@dataclass(frozen=True)
class GlobalInstall:
    """One global install, with the exact version and without lifecycle scripts."""

    operationId: str
    argv: Tuple[str, ...]
    verifyArgv: Tuple[str, ...]
    kind = "global-install"


@dataclass(frozen=True)
class OpenPr:
    """A draft pull request of the run branch against the registered base, from a body file inside the run."""

    operationId: str
    repo: str
    title: str
    bodyFile: str
    kind = "open-pr"


Operation = Union[Delete, Push, Rebase, GlobalInstall, OpenPr]


def operation_document(operation: Operation) -> Dict[str, Any]:
    """Return the document form of one operation, the shape the request and the receipt carry."""
    if isinstance(operation, Delete):
        return {
            "kind": "delete",
            "operationId": operation.operationId,
            "repo": operation.repo,
            "paths": list(operation.paths),
        }
    if isinstance(operation, Push):
        return {
            "kind": "push",
            "operationId": operation.operationId,
            "repo": operation.repo,
            "remote": operation.remote,
        }
    if isinstance(operation, Rebase):
        return {
            "kind": "rebase",
            "operationId": operation.operationId,
            "repo": operation.repo,
            "baseRef": operation.baseRef,
        }
    if isinstance(operation, GlobalInstall):
        return {
            "kind": "global-install",
            "operationId": operation.operationId,
            "argv": list(operation.argv),
            "verifyArgv": list(operation.verifyArgv),
        }
    return {
        "kind": "open-pr",
        "operationId": operation.operationId,
        "repo": operation.repo,
        "title": operation.title,
        "bodyFile": operation.bodyFile,
    }


def _operation_refusal(detail: str) -> Failure:
    """Return the refusal of an operation the closed contract does not hold."""
    return Failure("TOOL_REFUSED", detail)


def _read_operation_text(record: Mapping[str, Any], key: str) -> Union[Pass[str], Failure]:
    """Return one non-empty text field of an operation document."""
    value = record.get(key)
    if not isinstance(value, str) or value == "":
        return _operation_refusal("the operation field " + key + " must be a non-empty string")
    return Pass(value)


def _read_operation_argv(record: Mapping[str, Any], key: str) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return one argument vector of an operation document, without a shell or a pattern."""
    value = record.get(key)
    if not isinstance(value, list) or not value:
        return _operation_refusal("the operation field " + key + " must be a non-empty array")
    if not all(isinstance(entry, str) and entry != "" for entry in value):
        return _operation_refusal("the operation field " + key + " must hold non-empty strings")
    return Pass(tuple(value))


def parse_operation(raw: Any) -> Union[Pass[Operation], Failure]:
    """Return the operation a document names, or the refusal of a form outside the contract.

    The vocabulary is closed: a kind the contract does not carry and a field the
    kind does not carry are refused here, so a merge, a forced push, a refspec or
    an unapproved base never reaches a guard or a model.
    """
    if not _is_record(raw):
        return _operation_refusal("the operation is not a JSON object")
    kind = raw.get("kind")
    if kind not in OPERATION_KINDS:
        return _operation_refusal("no operation of kind " + repr(kind) + " exists in this contract")
    keys = OPERATION_KEYS[kind]
    unknown = _unknown_fields(raw, keys)
    if unknown:
        return _operation_refusal("the " + kind + " operation carries the unknown field: " + unknown[0])
    for key in keys:
        if key not in raw:
            return _operation_refusal("the " + kind + " operation is missing the field: " + key)
    identifier = _read_operation_text(raw, "operationId")
    if isinstance(identifier, Failure):
        return identifier
    if kind == "delete":
        repo = _read_operation_text(raw, "repo")
        if isinstance(repo, Failure):
            return repo
        paths = raw.get("paths")
        if not isinstance(paths, list) or not paths:
            return _operation_refusal("the delete operation must name at least one path")
        for path in paths:
            if not isinstance(path, str) or not is_safe_repository_path(path):
                return _operation_refusal("the delete operation names a path it cannot remove: " + repr(path))
            if any(marker in path for marker in GLOB_MARKERS):
                return _operation_refusal("the delete operation names a pattern, not a file: " + path)
        if len(set(paths)) != len(paths):
            return _operation_refusal("the delete operation repeats a path")
        return Pass(Delete(identifier.value, repo.value, tuple(paths)))
    if kind == "push":
        repo = _read_operation_text(raw, "repo")
        if isinstance(repo, Failure):
            return repo
        remote = _read_operation_text(raw, "remote")
        if isinstance(remote, Failure):
            return remote
        return Pass(Push(identifier.value, repo.value, remote.value))
    if kind == "rebase":
        repo = _read_operation_text(raw, "repo")
        if isinstance(repo, Failure):
            return repo
        base = _read_operation_text(raw, "baseRef")
        if isinstance(base, Failure):
            return base
        return Pass(Rebase(identifier.value, repo.value, base.value))
    if kind == "global-install":
        argv = _read_operation_argv(raw, "argv")
        if isinstance(argv, Failure):
            return argv
        verify = _read_operation_argv(raw, "verifyArgv")
        if isinstance(verify, Failure):
            return verify
        return Pass(GlobalInstall(identifier.value, argv.value, verify.value))
    repo = _read_operation_text(raw, "repo")
    if isinstance(repo, Failure):
        return repo
    title = _read_operation_text(raw, "title")
    if isinstance(title, Failure):
        return title
    body = _read_operation_text(raw, "bodyFile")
    if isinstance(body, Failure):
        return body
    defect = body_file_defect(body.value)
    if defect is not None:
        return _operation_refusal("the pull request body " + defect)
    return Pass(OpenPr(identifier.value, repo.value, title.value, body.value))


def approved_operation(document: Mapping[str, Any], raw: Any) -> Union[Pass[Operation], Failure]:
    """Return the operation when the sealed request approved exactly it, or the refusal."""
    parsed = parse_operation(raw)
    if isinstance(parsed, Failure):
        return parsed
    if not isinstance(parsed.value, GlobalInstall):
        declared = repository_named(document, parsed.value.repo)
        if isinstance(declared, Failure):
            return declared
    wanted = canonical_json(operation_document(parsed.value))
    for entry in document["request"].get("operations") or ():
        if canonical_json(entry) == wanted:
            return parsed
    return _operation_refusal(
        "the operation " + parsed.value.operationId + " is not one the sealed request approved"
    )


def operation_repository_name(operation: Operation) -> Optional[str]:
    """Return the repository one operation names, or None for the operation a run owns whole."""
    return None if isinstance(operation, GlobalInstall) else operation.repo


def operation_repository(
    document: Mapping[str, Any], operation: Operation
) -> Union[Pass[Optional[Mapping[str, Any]]], Failure]:
    """Return the sealed repository one operation names, or None when it names none."""
    name = operation_repository_name(operation)
    if name is None:
        return Pass(None)
    return repository_named(document, name)


@dataclass(frozen=True)
class OperationGuard:
    """The verdict of one operation guard beside the evidence it froze for the seat."""

    ok: bool
    code: Optional[str]
    detail: str
    checks: Tuple[GuardCheckEntry, ...]
    frozen: Mapping[str, Any]


def operation_guard(
    entries: Tuple[GuardCheckEntry, ...], frozen: Mapping[str, Any]
) -> OperationGuard:
    """Return the guard one set of entries leaves, with the code of the first rejection."""
    failed = next((entry for entry in entries if entry.status != "passed"), None)
    if failed is None:
        return OperationGuard(True, None, "the guards of the operation passed", entries, frozen)
    code, _, detail = failed.detail.partition(": ")
    return OperationGuard(False, code or "WORKSPACE_MISMATCH", detail or failed.detail, entries, frozen)


def guard_document(guard: OperationGuard, name: str = "operation") -> Mapping[str, Any]:
    """Return the guard a receipt carries for one guarded transition."""
    return guard_evidence(
        name, GuardReceipt("passed" if guard.ok else "failed", guard.checks)
    )


def git_text(git: GitRunner, args: Tuple[str, ...]) -> Union[Pass[str], Failure]:
    """Return the trimmed output of one git read, or the rejection that names the failure."""
    result = git.run(args)
    if result.status != 0:
        return Failure(
            "WORKSPACE_MISMATCH",
            "git "
            + " ".join(args)
            + " exited "
            + str(result.status)
            + ": "
            + result.stderr.strip(),
        )
    return Pass(result.stdout.strip())


def repository_status(git: GitRunner) -> Union[Pass[str], Failure]:
    """Return the porcelain status of the repository, untracked files included."""
    return git_text(git, ("status", "--porcelain", "--untracked-files=all"))


def repository_branch(git: GitRunner) -> Union[Pass[str], Failure]:
    """Return the branch the repository is on."""
    return git_text(git, ("rev-parse", "--abbrev-ref", "HEAD"))


def repository_head(git: GitRunner) -> Union[Pass[str], Failure]:
    """Return the commit the repository is on."""
    return git_text(git, ("rev-parse", "HEAD"))


def staged_paths(git: GitRunner) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the paths the index of the repository holds."""
    read = git_text(git, ("diff", "--cached", "--name-only"))
    if isinstance(read, Failure):
        return read
    return Pass(tuple(path for path in read.value.split("\n") if path))


def check_fingerprint_parts(argv: Tuple[str, ...], cwd: str, status: str, code: Optional[str]) -> str:
    """Return the fingerprint of one classified check, from the fields it is classified by."""
    return sha256_hex(
        canonical_json(
            {
                "argv": list(argv),
                "cwd": cwd,
                "status": status,
                "code": code,
            }
        )
    )


def check_fingerprint(receipt: Optional[CheckReceipt]) -> str:
    """Return the fingerprint of one check receipt, or an empty text when none ran."""
    if receipt is None:
        return ""
    classified = classify_check(receipt)
    return check_fingerprint_parts(
        receipt.argv,
        receipt.cwd,
        classified.entry.status,
        classified.error.code if classified.error else None,
    )


def sealed_check_fingerprint(check: TicketCheck, repo_dir: str) -> str:
    """Return the fingerprint of a check the guard sealed green, without running it again."""
    return check_fingerprint_parts(check.argv, repo_dir, "passed", None)


def frozen_evidence(
    document: Mapping[str, Any],
    repo: Optional[str],
    branch: str,
    head: str,
    base: str,
    paths: Tuple[str, ...],
    diff_sha256: Optional[str],
    check: str,
    clean: bool,
) -> Dict[str, Any]:
    """Return the evidence the seat sees, the record an execution is compared against."""
    return {
        "repo": repo,
        "state": document["state"],
        "branch": branch,
        "head": head,
        "base": base,
        "paths": list(paths),
        "diffSha256": diff_sha256,
        "checkSha256": check,
        "clean": clean,
    }


def operation_repository_row(
    document: Mapping[str, Any], operation: Operation
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the sealed repository one repository operation names, or the rejection of the one it names not."""
    resolved = operation_repository(document, operation)
    if isinstance(resolved, Failure):
        return resolved
    if resolved.value is None:
        return Failure("TOOL_REFUSED", "the " + operation.kind + " operation names no repository")
    return Pass(resolved.value)


def operation_repository_of_guard(
    document: Mapping[str, Any], operation: Operation
) -> Union[Mapping[str, Any], OperationGuard]:
    """Return the sealed repository one operation names, or the guard that refuses the one it names not."""
    resolved = operation_repository_row(document, operation)
    if isinstance(resolved, Failure):
        return operation_guard(
            (GuardCheckEntry("identity", "failed", resolved.code + ": " + resolved.detail),), {}
        )
    return resolved.value


def guard_delete(
    document: Mapping[str, Any], operation: Delete, git: GitRunner, runner: CommandRunner
) -> OperationGuard:
    """Return the guard of a delete: exact tracked files, inside the scope, clean in HEAD."""
    repo = operation_repository_of_guard(document, operation)
    if isinstance(repo, OperationGuard):
        return repo
    if document["state"] not in ("baselined", "repair-open"):
        return operation_guard(
            (
                GuardCheckEntry(
                    "state",
                    "failed",
                    "INVALID_TRANSITION: a delete runs from baselined or repair-open, the run is "
                    + document["state"],
                ),
            ),
            {},
        )
    ticket = step_ticket(document, operation.repo)
    if isinstance(ticket, Failure):
        return operation_guard(
            (GuardCheckEntry("ticket", "failed", ticket.code + ": " + ticket.detail),), {}
        )
    entries: List[GuardCheckEntry] = []
    for path in operation.paths:
        listed = git_text(git, ("ls-files", "--", path))
        if isinstance(listed, Failure):
            return operation_guard(
                (GuardCheckEntry("tracked", "failed", listed.code + ": " + listed.detail),), {}
            )
        names = tuple(line for line in listed.value.split("\n") if line)
        if names != (path,):
            entries.append(
                GuardCheckEntry(
                    "tracked",
                    "failed",
                    "WORKSPACE_MISMATCH: the operation names "
                    + path
                    + ", which is not exactly one tracked file",
                )
            )
    policy = evaluate_path_policy(
        PathPolicyInput(ticket.value.allowedPaths, ticket.value.contextPaths, operation.paths)
    )
    if not policy.ok:
        for error in policy.error:
            entries.append(
                GuardCheckEntry("path-policy", "failed", error.code + ": " + error.detail)
            )
    for path in operation.paths:
        status = git_text(git, ("status", "--porcelain", "--untracked-files=all", "--", path))
        if isinstance(status, Failure):
            return operation_guard(
                (GuardCheckEntry("clean", "failed", status.code + ": " + status.detail),), {}
            )
        if status.value != "":
            entries.append(
                GuardCheckEntry(
                    "clean",
                    "failed",
                    "WORKSPACE_MISMATCH: the file is not clean in HEAD: " + path,
                )
            )
    branch = repository_branch(git)
    head = repository_head(git)
    if isinstance(branch, Failure) or isinstance(head, Failure):
        failure = branch if isinstance(branch, Failure) else head
        return operation_guard(
            (GuardCheckEntry("identity", "failed", failure.code + ": " + failure.detail),), {}
        )
    if branch.value != repo["branch"]:
        entries.append(
            GuardCheckEntry(
                "identity",
                "failed",
                "WORKSPACE_MISMATCH: the repository is on "
                + branch.value
                + ", the run branch is "
                + repo["branch"],
            )
        )
    if entries:
        return operation_guard(tuple(entries), {})
    frozen = frozen_evidence(
        document, operation.repo, branch.value, head.value, head.value, operation.paths, None, "", True
    )
    return operation_guard(
        (
            GuardCheckEntry("state", "passed", "the run is " + document["state"]),
            GuardCheckEntry("tracked", "passed", str(len(operation.paths)) + " tracked file(s)"),
            GuardCheckEntry("path-policy", "passed", "every path is inside the approved scope"),
            GuardCheckEntry("clean", "passed", "every file is clean in HEAD"),
            GuardCheckEntry("identity", "passed", "the repository is on " + branch.value),
        ),
        frozen,
    )


def probe_delete(
    document: Mapping[str, Any], operation: Delete, frozen: Mapping[str, Any], git: GitRunner
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return what the post-state of a delete says: absent files, present files, or nothing readable."""
    resolved = operation_repository_row(document, operation)
    if isinstance(resolved, Failure):
        return resolved
    repo = resolved.value
    gone: List[str] = []
    present: List[str] = []
    for path in operation.paths:
        listed = git_text(git, ("ls-files", "--", path))
        if isinstance(listed, Failure):
            return listed
        if listed.value == "" and not os.path.exists(os.path.join(str(repo["dir"]), path)):
            gone.append(path)
        else:
            present.append(path)
    if not present:
        return Pass({"status": "present", "paths": list(frozen.get("paths", ()))})
    if len(gone) == 0:
        return Pass({"status": "absent", "paths": present})
    return Pass({"status": "unknown", "paths": present})


def effect_delete(
    document: Mapping[str, Any], operation: Delete, frozen: Mapping[str, Any], git: GitRunner
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Remove exactly the named paths and nothing else."""
    removed = git.run(("rm", "--") + operation.paths)
    if removed.status != 0:
        return Failure("WORKSPACE_MISMATCH", "git rm exited " + str(removed.status) + ": " + removed.stderr.strip())
    return Pass({"command": ["git", "rm", "--"] + list(operation.paths)})


APPROVED_REMOTE = "origin"


def guard_push(
    document: Mapping[str, Any], operation: Push, git: GitRunner, runner: CommandRunner
) -> OperationGuard:
    """Return the guard of a push: the registered branch and head, clean, green, unforced."""
    repo = operation_repository_of_guard(document, operation)
    if isinstance(repo, OperationGuard):
        return repo
    if document["state"] != "verified":
        return operation_guard(
            (
                GuardCheckEntry(
                    "state",
                    "failed",
                    "INVALID_TRANSITION: a push runs from verified, the run is " + document["state"],
                ),
            ),
            {},
        )
    if operation.remote != APPROVED_REMOTE:
        return operation_guard(
            (
                GuardCheckEntry(
                    "remote",
                    "failed",
                    "TOOL_REFUSED: the run approved "
                    + APPROVED_REMOTE
                    + ", the operation names "
                    + operation.remote,
                ),
            ),
            {},
        )
    entries: List[GuardCheckEntry] = []
    branch = repository_branch(git)
    head = repository_head(git)
    if isinstance(branch, Failure) or isinstance(head, Failure):
        failure = branch if isinstance(branch, Failure) else head
        return operation_guard(
            (GuardCheckEntry("identity", "failed", failure.code + ": " + failure.detail),), {}
        )
    if branch.value != repo["branch"] or head.value != repo["head"]:
        entries.append(
            GuardCheckEntry(
                "identity",
                "failed",
                "WORKSPACE_MISMATCH: the repository is on "
                + branch.value
                + " at "
                + head.value
                + ", the run registered "
                + repo["branch"]
                + " at "
                + repo["head"],
            )
        )
    status = repository_status(git)
    if isinstance(status, Failure):
        return operation_guard(
            (GuardCheckEntry("clean", "failed", status.code + ": " + status.detail),), {}
        )
    if status.value != "":
        entries.append(
            GuardCheckEntry("clean", "failed", "WORKSPACE_MISMATCH: the tree is not clean: " + status.value)
        )
    resolved_check = repository_final_check(document, operation.repo)
    if isinstance(resolved_check, Failure):
        return operation_guard(
            (GuardCheckEntry("check", "failed", resolved_check.code + ": " + resolved_check.detail),),
            {},
        )
    checked = recheck_objective(resolved_check.value, runner)
    if isinstance(checked, Failure):
        entries.append(
            GuardCheckEntry("check", "failed", checked.code + ": " + checked.detail)
        )
    elif checked.value.status != "passed":
        entries.append(
            GuardCheckEntry("check", "failed", "CHECK_FAILED: " + checked.value.status)
        )
    if entries:
        return operation_guard(tuple(entries), {})
    refspec = repo["branch"] + ":" + repo["branch"]
    dry = git.run(("push", "--dry-run", APPROVED_REMOTE, refspec))
    if dry.status != 0:
        return operation_guard(
            (
                GuardCheckEntry(
                    "dry-run",
                    "failed",
                    "WORKSPACE_MISMATCH: git push --dry-run exited "
                    + str(dry.status)
                    + ": "
                    + (dry.stderr.strip() or dry.stdout.strip()),
                ),
            ),
            {},
        )
    frozen = frozen_evidence(
        document,
        operation.repo,
        branch.value,
        head.value,
        head.value,
        (),
        None,
        check_fingerprint(
            checked.value.check if not isinstance(checked, Failure) and checked.value else None
        ),
        True,
    )
    frozen["refspec"] = refspec
    frozen["remote"] = operation.remote
    return operation_guard(
        (
            GuardCheckEntry("state", "passed", "the run is verified"),
            GuardCheckEntry("identity", "passed", branch.value + " at " + head.value),
            GuardCheckEntry("clean", "passed", "the tree is clean"),
            GuardCheckEntry("check", "passed", "the approved check is green"),
            GuardCheckEntry("dry-run", "passed", "the refspec updates without force"),
        ),
        frozen,
    )


def probe_push(
    document: Mapping[str, Any], operation: Push, frozen: Mapping[str, Any], git: GitRunner
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return what the post-state of a push says: the remote value, its absence, or nothing readable."""
    resolved = operation_repository_row(document, operation)
    if isinstance(resolved, Failure):
        return resolved
    branch = str(resolved.value["branch"])
    listed = git_text(git, ("ls-remote", operation.remote, "refs/heads/" + branch))
    if isinstance(listed, Failure):
        return listed
    if listed.value == "":
        return Pass({"status": "absent"})
    value = listed.value.split()[0]
    if value == frozen.get("head"):
        return Pass({"status": "present", "remoteHead": value})
    return Pass({"status": "unknown", "remoteHead": value})


def effect_push(
    document: Mapping[str, Any], operation: Push, frozen: Mapping[str, Any], git: GitRunner
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Push the run branch to the approved remote with one refspec and never a force."""
    resolved = operation_repository_row(document, operation)
    if isinstance(resolved, Failure):
        return resolved
    branch = str(resolved.value["branch"])
    refspec = branch + ":" + branch
    pushed = git.run(("push", operation.remote, refspec))
    if pushed.status != 0:
        return Failure(
            "WORKSPACE_MISMATCH",
            "git push exited " + str(pushed.status) + ": " + (pushed.stderr.strip() or pushed.stdout.strip()),
        )
    return Pass({"command": ["git", "push", operation.remote, refspec], "remoteHead": frozen.get("head")})


def verified_identity(
    document: Mapping[str, Any], git: GitRunner, repository: Optional[str] = None
) -> Union[Pass[Tuple[str, str, Tuple[GuardCheckEntry, ...]]], Failure]:
    """Return the branch and head of a verified run in one repository, or the entries that reject them."""
    declared = (
        one_declared_repository(document) if repository is None else repository_named(document, repository)
    )
    if isinstance(declared, Failure):
        return declared
    branch = repository_branch(git)
    head = repository_head(git)
    if isinstance(branch, Failure) or isinstance(head, Failure):
        failure = branch if isinstance(branch, Failure) else head
        return failure
    entries: Tuple[GuardCheckEntry, ...] = ()
    if branch.value != declared.value["branch"] or head.value != declared.value["head"]:
        entries = (
            GuardCheckEntry(
                "identity",
                "failed",
                "WORKSPACE_MISMATCH: the repository is on "
                + branch.value
                + " at "
                + head.value
                + ", the run registered "
                + declared.value["branch"]
                + " at "
                + declared.value["head"],
            ),
        )
    return Pass((branch.value, head.value, entries))


def _fresh_final_check(
    document: Mapping[str, Any],
    repository: str,
    runner: CommandRunner,
    refuse_unrun: Callable[[GuardError], Failure],
) -> Union[Pass[Tuple[CheckReceipt, CheckClassification]], Failure]:
    """Return the receipt and the classification of a fresh final check, or the refusal it carries."""
    resolved = repository_final_check(document, repository)
    if isinstance(resolved, Failure):
        return resolved
    checked = run_check(resolved.value, runner)
    if not checked.ok:
        return refuse_unrun(checked.error[0])
    classified = classify_check(checked.value)
    if classified.error is not None:
        return Failure(classified.error.code, classified.error.detail)
    return Pass((checked.value, classified))


def green_check(
    document: Mapping[str, Any], repository: str, runner: CommandRunner
) -> Union[Pass[Tuple[str, Optional[CheckReceipt]]], Failure]:
    """Return the fingerprint of a fresh green run of the final check of one repository, or the rejection."""
    checked = _fresh_final_check(
        document, repository, runner, lambda error: Failure(error.code, error.detail)
    )
    if isinstance(checked, Failure):
        return checked
    receipt, _ = checked.value
    return Pass((check_fingerprint(receipt), receipt))


def clean_tree(git: GitRunner) -> Union[Pass[None], Failure]:
    """Return nothing when the tree is clean, or the rejection that names what it holds."""
    status = repository_status(git)
    if isinstance(status, Failure):
        return status
    if status.value != "":
        return Failure("WORKSPACE_MISMATCH", "the tree is not clean: " + status.value)
    return Pass(None)


def guard_rebase(
    document: Mapping[str, Any], operation: Rebase, git: GitRunner, runner: CommandRunner
) -> OperationGuard:
    """Return the guard of a rebase: the run branch, clean, green, onto an approved base it comes from."""
    refused = operation_repository_of_guard(document, operation)
    if isinstance(refused, OperationGuard):
        return refused
    sealed = workspace_of(document, operation.repo)
    if isinstance(sealed, Failure):
        return operation_guard(
            (GuardCheckEntry("identity", "failed", sealed.code + ": " + sealed.detail),), {}
        )
    workspace = sealed.value
    if document["state"] != "verified":
        return operation_guard(
            (
                GuardCheckEntry(
                    "state",
                    "failed",
                    "INVALID_TRANSITION: a rebase runs from verified, the run is " + document["state"],
                ),
            ),
            {},
        )
    identity = verified_identity(document, git, operation.repo)
    if isinstance(identity, Failure):
        return operation_guard(
            (GuardCheckEntry("identity", "failed", identity.code + ": " + identity.detail),), {}
        )
    branch, head, entries = identity.value
    entries = list(entries)
    clean = clean_tree(git)
    if isinstance(clean, Failure):
        entries.append(GuardCheckEntry("clean", "failed", clean.code + ": " + clean.detail))
    green = green_check(document, operation.repo, runner)
    if isinstance(green, Failure):
        entries.append(GuardCheckEntry("check", "failed", green.code + ": " + green.detail))
    base = git_text(git, ("rev-parse", "--verify", operation.baseRef + "^{commit}"))
    if isinstance(base, Failure):
        entries.append(
            GuardCheckEntry(
                "base",
                "failed",
                "WORKSPACE_MISMATCH: the base " + operation.baseRef + " is not a commit of this repository",
            )
        )
    else:
        common = git_text(git, ("merge-base", operation.baseRef, head))
        registered = workspace["baseCommit"]
        if isinstance(common, Failure) or common.value != registered:
            entries.append(
                GuardCheckEntry(
                    "base",
                    "failed",
                    "WORKSPACE_MISMATCH: the run branch and "
                    + operation.baseRef
                    + " do not share the registered base commit "
                    + registered,
                )
            )
    if entries:
        return operation_guard(tuple(entries), {})
    counts = git_text(git, ("rev-list", "--count", base.value + ".." + head))
    if isinstance(counts, Failure):
        return operation_guard(
            (GuardCheckEntry("base", "failed", counts.code + ": " + counts.detail),), {}
        )
    frozen = frozen_evidence(document, operation.repo, branch, head, head, (), None, green.value[0], True)
    frozen["baseRef"] = operation.baseRef
    frozen["baseTip"] = base.value
    frozen["commits"] = counts.value
    return operation_guard(
        (
            GuardCheckEntry("state", "passed", "the run is verified"),
            GuardCheckEntry("identity", "passed", branch + " at " + head),
            GuardCheckEntry("clean", "passed", "the tree is clean"),
            GuardCheckEntry("check", "passed", "the approved check is green"),
            GuardCheckEntry("base", "passed", operation.baseRef + " is the base of the run branch"),
        ),
        frozen,
    )


def probe_rebase(
    document: Mapping[str, Any], operation: Rebase, frozen: Mapping[str, Any], git: GitRunner
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return what the post-state of a rebase says: the new head, its absence, or nothing readable."""
    head = repository_head(git)
    if isinstance(head, Failure):
        return head
    if head.value == frozen.get("head"):
        return Pass({"status": "absent"})
    base = git_text(git, ("rev-parse", "--verify", operation.baseRef + "^{commit}"))
    if isinstance(base, Failure):
        return Pass({"status": "unknown", "head": head.value})
    ancestor = git.run(("merge-base", "--is-ancestor", base.value, head.value))
    counts = git_text(git, ("rev-list", "--count", base.value + ".." + head.value))
    if isinstance(counts, Failure):
        return counts
    if ancestor.status == 0 and counts.value == str(frozen.get("commits")):
        return Pass({"status": "present", "head": head.value, "base": base.value})
    return Pass({"status": "unknown", "head": head.value})


def effect_rebase(
    document: Mapping[str, Any], operation: Rebase, frozen: Mapping[str, Any], git: GitRunner
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Rebase the run branch onto the approved base, once."""
    rebased = git.run(("rebase", operation.baseRef))
    if rebased.status != 0:
        return Failure(
            "WORKSPACE_MISMATCH",
            "git rebase exited " + str(rebased.status) + ": " + (rebased.stderr.strip() or rebased.stdout.strip()),
        )
    head = repository_head(git)
    if isinstance(head, Failure):
        return head
    return Pass({"command": ["git", "rebase", operation.baseRef], "head": head.value})


def registered_base(
    document: Mapping[str, Any], repository: str, git: GitRunner
) -> Union[Pass[str], Failure]:
    """Return the one branch of one repository that carries the registered base commit."""
    repo = repository_named(document, repository)
    if isinstance(repo, Failure):
        return repo
    declared = workspace_of(document, repository)
    if isinstance(declared, Failure):
        return declared
    workspace = declared.value
    listed = git_text(
        git,
        (
            "for-each-ref",
            "--format=%(refname:short)",
            "--points-at",
            workspace["baseCommit"],
            "refs/heads",
        ),
    )
    if isinstance(listed, Failure):
        return listed
    branches = [
        name
        for name in listed.value.split("\n")
        if name and name != repo.value["branch"]
    ]
    if len(branches) != 1:
        return Failure(
            "WORKSPACE_MISMATCH",
            "the registered base branch of the run cannot be established from " + repr(branches),
        )
    return Pass(branches[0])


def push_registered(document: Mapping[str, Any], repository: str) -> bool:
    """Return whether the run already executed the push the sealed request approved for one repository."""
    approved = {
        str(entry.get("operationId"))
        for entry in document["request"].get("operations") or ()
        if _is_record(entry) and entry.get("kind") == "push" and entry.get("repo") == repository
    }
    for receipt in reversed(document["receipts"]):
        operation = receipt.get("operation")
        if not _is_record(operation):
            continue
        if (
            operation.get("kind") == "push"
            and str(operation.get("operationId")) in approved
            and operation.get("status") in ("executed", "reconciled")
        ):
            return True
    return False


def pending_publications(document: Mapping[str, Any]) -> Tuple[str, ...]:
    """Return the publication operations the manifest declared and no receipt executed yet."""
    executed = set()
    for receipt in document["receipts"]:
        operation = receipt.get("operation")
        if not _is_record(operation):
            continue
        if operation.get("kind") in PUBLISHING_KINDS and operation.get("status") in (
            "executed",
            "reconciled",
        ):
            executed.add(str(operation.get("operationId")))
    pending: List[str] = []
    for entry in document["request"].get("operations") or ():
        parsed = parse_operation(entry)
        if isinstance(parsed, Failure):
            continue
        if parsed.value.kind in PUBLISHING_KINDS and parsed.value.operationId not in executed:
            pending.append(parsed.value.operationId)
    return tuple(pending)


def pull_request(
    document: Mapping[str, Any], operation: OpenPr, runner: CommandRunner
) -> Union[Pass[Any], Failure]:
    """Return what the approved tool says about the pull request of one repository's run branch."""
    resolved = operation_repository_row(document, operation)
    if isinstance(resolved, Failure):
        return resolved
    repo = resolved.value
    ticket = step_ticket(document, operation.repo)
    timeout = ticket.value.check.timeoutMs if isinstance(ticket, Pass) else 30000
    result = runner.run(
        CommandRequest(
            (
                "gh",
                "pr",
                "list",
                "--head",
                str(repo["branch"]),
                "--json",
                "number,url,baseRefName",
            ),
            str(repo["dir"]),
            timeout,
        )
    )
    if not isinstance(result.outcome, Exit):
        return Failure("TOOL_ENV_MISSING", "the approved tool could not be run")
    if result.outcome.code != 0:
        return Failure("TOOL_REFUSED", "the approved tool exited " + str(result.outcome.code))
    try:
        listed = json.loads(result.stdout)
    except ValueError:
        return Pass(None)
    if not isinstance(listed, list):
        return Pass(None)
    return Pass(listed)


def open_pr_body_path(run_dir: str, body_file: Any) -> Union[Pass[str], Failure]:
    """Return the body path an open-pr operation names inside the run directory, or its refusal."""
    defect = body_file_defect(body_file)
    if defect is not None:
        return Failure("TOOL_REFUSED", defect)
    return Pass(os.path.abspath(os.path.join(run_dir, body_file)))


def names_run_store(body_file: str) -> bool:
    """Return whether an open-pr body file names a run store path: a store file, review/ or refactor/."""
    leading = os.path.normpath(body_file).lower().split(os.sep)[0]
    return leading in STORE_FILES or leading in (REVIEW_DIR, REFACTOR_DIR)


def body_file_defect(body_file: Any) -> Optional[str]:
    """Return why an open-pr body file is not a file inside the run directory, or None when it is."""
    if (
        not isinstance(body_file, str)
        or not is_safe_repository_path(body_file)
        or body_file.split("/")[-1] in ("", ".", "..")
    ):
        return "stays inside the run directory: " + repr(body_file)
    if names_run_store(body_file):
        return "names a run store file: " + repr(body_file)
    return None


def guard_open_pr(
    run_dir: str,
    document: Mapping[str, Any],
    operation: OpenPr,
    git: GitRunner,
    runner: CommandRunner,
) -> OperationGuard:
    """Return the guard of a pull request: the pushed branch, the registered base, no merge."""
    repo = operation_repository_of_guard(document, operation)
    if isinstance(repo, OperationGuard):
        return repo
    if document["state"] != "verified":
        return operation_guard(
            (
                GuardCheckEntry(
                    "state",
                    "failed",
                    "INVALID_TRANSITION: a pull request runs from verified, the run is " + document["state"],
                ),
            ),
            {},
        )
    if not push_registered(document, operation.repo):
        return operation_guard(
            (
                GuardCheckEntry(
                    "push",
                    "failed",
                    "INVALID_TRANSITION: the run branch was not pushed, so no pull request of it exists",
                ),
            ),
            {},
        )
    identity = verified_identity(document, git, operation.repo)
    if isinstance(identity, Failure):
        return operation_guard(
            (GuardCheckEntry("identity", "failed", identity.code + ": " + identity.detail),), {}
        )
    branch, head, entries = identity.value
    entries = list(entries)
    base = registered_base(document, operation.repo, git)
    if isinstance(base, Failure):
        entries.append(GuardCheckEntry("base", "failed", base.code + ": " + base.detail))
    clean = clean_tree(git)
    if isinstance(clean, Failure):
        entries.append(GuardCheckEntry("clean", "failed", clean.code + ": " + clean.detail))
    green = green_check(document, operation.repo, runner)
    if isinstance(green, Failure):
        entries.append(GuardCheckEntry("check", "failed", green.code + ": " + green.detail))
    located = open_pr_body_path(run_dir, operation.bodyFile)
    body = read_bytes(located.value) if isinstance(located, Pass) else located
    verified_body: Optional[str] = None
    verified_evidence: Optional[str] = None
    if isinstance(body, Failure):
        entries.append(GuardCheckEntry("body", "failed", body.code + ": " + body.detail))
    elif isinstance(body, Refusal):
        entries.append(
            GuardCheckEntry(
                "body",
                "failed",
                "TOOL_REFUSED: the approved body is not readable: " + located.value,
            )
        )
    elif body.value.strip() == b"":
        entries.append(
            GuardCheckEntry("body", "failed", "TOOL_REFUSED: the approved body is empty")
        )
    else:
        checked = verified_pr_body(document, operation.repo, body.value)
        if isinstance(checked, Failure):
            entries.append(
                GuardCheckEntry("body", "failed", checked.code + ": " + checked.detail)
            )
        else:
            verified_body = checked.value.text
            verified_evidence = checked.value.evidenceSha256
    remote = git_text(git, ("ls-remote", APPROVED_REMOTE, "refs/heads/" + str(repo["branch"])))
    if isinstance(remote, Failure):
        entries.append(GuardCheckEntry("push", "failed", remote.code + ": " + remote.detail))
    elif remote.value == "" or remote.value.split()[0] != head:
        entries.append(
            GuardCheckEntry(
                "push",
                "failed",
                "WORKSPACE_MISMATCH: the remote branch is not the local head " + head,
            )
        )
    listed = pull_request(document, operation, runner)
    if isinstance(listed, Failure):
        entries.append(GuardCheckEntry("pull-request", "failed", listed.code + ": " + listed.detail))
    elif listed.value is None:
        entries.append(
            GuardCheckEntry(
                "pull-request", "failed", "TOOL_REFUSED: the approved tool did not report a readable list"
            )
        )
    elif listed.value:
        entries.append(
            GuardCheckEntry(
                "pull-request",
                "failed",
                "INVALID_TRANSITION: the branch already carries a pull request",
            )
        )
    if entries:
        return operation_guard(tuple(entries), {})
    frozen = frozen_evidence(
        document, operation.repo, branch, head, base.value, (), None, green.value[0], True
    )
    frozen["baseRef"] = base.value
    frozen["remote"] = APPROVED_REMOTE
    frozen["body"] = verified_body
    frozen["bodySha256"] = sha256_hex(verified_body)
    frozen["evidenceSha256"] = verified_evidence
    return operation_guard(
        (
            GuardCheckEntry("state", "passed", "the run is verified"),
            GuardCheckEntry("push", "passed", "the run branch is published at " + head),
            GuardCheckEntry("identity", "passed", branch + " at " + head),
            GuardCheckEntry("base", "passed", "the registered base is " + base.value),
            GuardCheckEntry("clean", "passed", "the tree is clean"),
            GuardCheckEntry("check", "passed", "the approved check is green"),
            GuardCheckEntry("body", "passed", "the approved body is the projection of the verified ledger"),
            GuardCheckEntry("pull-request", "passed", "the branch carries no pull request"),
        ),
        frozen,
    )


def probe_open_pr(
    document: Mapping[str, Any], operation: OpenPr, frozen: Mapping[str, Any], runner: CommandRunner
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return what the post-state of a pull request says: the open one, its absence, or nothing."""
    listed = pull_request(document, operation, runner)
    if isinstance(listed, Failure):
        return listed
    if listed.value is None:
        return Pass({"status": "unknown"})
    if not listed.value:
        return Pass({"status": "absent"})
    entry = listed.value[0]
    if not _is_record(entry):
        return Pass({"status": "unknown"})
    base = entry.get("baseRefName")
    if base != frozen.get("baseRef"):
        return Pass({"status": "unknown", "base": base})
    return Pass(
        {
            "status": "present",
            "pr": {
                "number": entry.get("number"),
                "url": entry.get("url"),
                "base": base,
            },
        }
    )


def effect_open_pr(
    run_dir: str,
    document: Mapping[str, Any],
    operation: OpenPr,
    frozen: Mapping[str, Any],
    runner: CommandRunner,
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Open the draft pull request of the run branch against the registered base, once."""
    resolved = operation_repository_row(document, operation)
    if isinstance(resolved, Failure):
        return resolved
    repo = resolved.value
    ticket = step_ticket(document, operation.repo)
    timeout = ticket.value.check.timeoutMs if isinstance(ticket, Pass) else 30000
    body = frozen.get("body")
    if not isinstance(body, str):
        return Failure("WORKSPACE_MISMATCH", "the operation carries no verified pull request body")
    located = open_pr_body_path(run_dir, operation.bodyFile)
    if isinstance(located, Failure):
        return located
    write_text_atomic(run_dir, operation.bodyFile, body)
    argv = (
        "gh",
        "pr",
        "create",
        "--draft",
        "--head",
        str(repo["branch"]),
        "--base",
        str(frozen.get("baseRef", "")),
        "--title",
        operation.title,
        "--body-file",
        located.value,
    )
    created = runner.run(CommandRequest(argv, str(repo["dir"]), timeout))
    if not isinstance(created.outcome, Exit) or created.outcome.code != 0:
        return Failure(
            "TOOL_REFUSED",
            "the approved tool did not open the pull request: "
            + (created.stderr.strip() or created.stdout.strip() or repr(created.outcome)),
        )
    return Pass({"command": list(argv), "url": created.stdout.strip()})


PINNED_PACKAGE = re.compile(r"^(@[a-z0-9._-]+/)?[a-z0-9._-]+@[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")

INSTALL_FORBIDDEN: Tuple[str, ...] = ("uninstall", "remove", "rm", "un", "link", "publish")

INSTALL_VECTOR_TIMEOUT_MS: int = 30000


def install_defect(argv: Tuple[str, ...]) -> Optional[str]:
    """Return why an argument vector is not a pinned global install, or None when it is one."""
    if not argv or argv[0] != "npm":
        return "the argv does not run npm"
    if len(argv) < 2 or argv[1] != "install":
        return "the argv does not install"
    for entry in argv:
        if entry in INSTALL_FORBIDDEN:
            return "the argv removes, links or publishes a package"
    if "--global" not in argv:
        return "the argv is not a global install"
    if argv[-1] != "--ignore-scripts":
        return "the argv would run lifecycle scripts"
    packages = [entry for entry in argv[2:] if not entry.startswith("-")]
    if len(packages) != 1:
        return "the argv installs " + str(len(packages)) + " packages"
    if not PINNED_PACKAGE.match(packages[0]):
        return "the package " + packages[0] + " carries no exact version"
    return None


def install_verified(argv: Tuple[str, ...], verify: Tuple[str, ...]) -> Optional[str]:
    """Return why the probe of an install does not probe the same pinned package."""
    if len(verify) < 2 or verify[0] != "npm" or verify[1] != "ls":
        return "the probe is not npm ls"
    if "--global" not in verify:
        return "the probe does not read the global tree"
    packages = [entry for entry in argv[2:] if not entry.startswith("-")]
    if not packages or packages[0] not in verify:
        return "the probe does not read " + (packages[0] if packages else "the package")
    return None


def install_vector_timeout(document: Mapping[str, Any]) -> int:
    """Return the timeout a global install vector runs under.

    It is the timeout the universal check of the sealed goal declares, the effective check
    of the first declared repository when the goal names no universal check, and the default
    of this module when no check of the run resolves.
    """
    goal = goal_projection(document)
    if isinstance(goal, Failure):
        return INSTALL_VECTOR_TIMEOUT_MS
    universal = goal.value.checks.universal
    if universal is not None:
        return universal.timeoutMs
    declared = tuple(str(repo.get("name")) for repo in repositories(document))
    effective = declared_checks(goal.value, declared)
    if isinstance(effective, Failure) or not effective.value:
        return INSTALL_VECTOR_TIMEOUT_MS
    return effective.value[0][1].timeoutMs


def run_argv(
    run_dir: str, argv: Tuple[str, ...], runner: CommandRunner, timeout_ms: int
) -> Union[Pass[CommandResult], Failure]:
    """Run one approved argument vector from the run directory, under the timeout its check allows."""
    result = runner.run(CommandRequest(argv, run_dir, timeout_ms))
    if isinstance(result.outcome, Timeout):
        return Failure(
            "CHECK_TIMEOUT",
            "the approved vector "
            + " ".join(argv)
            + " ran past the "
            + str(timeout_ms)
            + " ms its check allows",
        )
    if not isinstance(result.outcome, Exit):
        return Failure("TOOL_ENV_MISSING", "the approved tool could not be run: " + " ".join(argv))
    return Pass(result)


def guard_global_install(
    run_dir: str,
    document: Mapping[str, Any],
    operation: GlobalInstall,
    runner: CommandRunner,
) -> OperationGuard:
    """Return the guard of a global install: pinned argv, no lifecycle scripts, package absent, every repository registered."""
    if document["state"] != "initialized":
        return operation_guard(
            (
                GuardCheckEntry(
                    "state",
                    "failed",
                    "INVALID_TRANSITION: a global install runs from initialized, the run is "
                    + document["state"],
                ),
            ),
            {},
        )
    defect = install_defect(operation.argv)
    if defect is not None:
        return operation_guard(
            (GuardCheckEntry("argv", "failed", "TOOL_REFUSED: " + defect),), {}
        )
    probed = install_verified(operation.argv, operation.verifyArgv)
    if probed is not None:
        return operation_guard(
            (GuardCheckEntry("verify", "failed", "TOOL_REFUSED: " + probed),), {}
        )
    absent = run_argv(
        run_dir, operation.verifyArgv, runner, install_vector_timeout(document)
    )
    if isinstance(absent, Failure):
        return operation_guard(
            (GuardCheckEntry("verify", "failed", absent.code + ": " + absent.detail),), {}
        )
    if isinstance(absent.value.outcome, Exit) and absent.value.outcome.code == 0:
        return operation_guard(
            (
                GuardCheckEntry(
                    "verify",
                    "failed",
                    "TOOL_REFUSED: the package is already installed in the global tree",
                ),
            ),
            {},
        )
    entries: List[GuardCheckEntry] = []
    measured: List[Tuple[str, str]] = []
    for declared in repositories(document):
        git = SubprocessGitRunner(str(declared["dir"]))
        branch = repository_branch(git)
        head = repository_head(git)
        if isinstance(branch, Failure) or isinstance(head, Failure):
            failure = branch if isinstance(branch, Failure) else head
            return operation_guard(
                (GuardCheckEntry("identity", "failed", failure.code + ": " + failure.detail),), {}
            )
        if branch.value != declared["branch"] or head.value != declared["head"]:
            entries.append(
                GuardCheckEntry(
                    "identity",
                    "failed",
                    "WORKSPACE_MISMATCH: repository "
                    + str(declared["name"])
                    + " is on "
                    + branch.value
                    + " at "
                    + head.value
                    + ", the run registered "
                    + str(declared["branch"])
                    + " at "
                    + str(declared["head"]),
                )
            )
        measured.append((branch.value, head.value))
    if entries:
        return operation_guard(tuple(entries), {})
    branch_value, head_value = measured[0] if len(measured) == 1 else ("", "")
    identity = (
        branch_value + " at " + head_value
        if len(measured) == 1
        else ", ".join(
            str(declared["name"]) + " " + branch + " at " + head
            for declared, (branch, head) in zip(repositories(document), measured)
        )
    )
    frozen = frozen_evidence(
        document, None, branch_value, head_value, head_value, (), None, "", True
    )
    frozen["argv"] = list(operation.argv)
    frozen["verifyArgv"] = list(operation.verifyArgv)
    return operation_guard(
        (
            GuardCheckEntry("state", "passed", "the run is initialized"),
            GuardCheckEntry("argv", "passed", "the argv is one pinned global install"),
            GuardCheckEntry("verify", "passed", "the package is absent from the global tree"),
            GuardCheckEntry("identity", "passed", identity),
        ),
        frozen,
    )


def probe_global_install(
    run_dir: str,
    document: Mapping[str, Any],
    operation: GlobalInstall,
    frozen: Mapping[str, Any],
    runner: CommandRunner,
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return what the post-state of an install says: its own probe, or nothing readable."""
    probed = run_argv(
        run_dir, operation.verifyArgv, runner, install_vector_timeout(document)
    )
    if isinstance(probed, Failure):
        return probed
    if isinstance(probed.value.outcome, Exit) and probed.value.outcome.code == 0:
        return Pass({"status": "present", "verify": "passed"})
    return Pass({"status": "absent", "verify": "failed"})


def effect_global_install(
    run_dir: str,
    document: Mapping[str, Any],
    operation: GlobalInstall,
    frozen: Mapping[str, Any],
    runner: CommandRunner,
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Run the approved argument vector once, and nothing else."""
    executed = run_argv(
        run_dir, operation.argv, runner, install_vector_timeout(document)
    )
    if isinstance(executed, Failure):
        return executed
    if not isinstance(executed.value.outcome, Exit) or executed.value.outcome.code != 0:
        return Failure("TOOL_REFUSED", "the approved install did not finish")
    return Pass({"command": list(operation.argv)})


def guard_operation(
    run_dir: str,
    document: Mapping[str, Any],
    operation: Operation,
    git: GitRunner,
    runner: CommandRunner,
) -> OperationGuard:
    """Return the guard of one operation, before any decision and again before executing it."""
    if isinstance(operation, Delete):
        return guard_delete(document, operation, git, runner)
    if isinstance(operation, Push):
        return guard_push(document, operation, git, runner)
    if isinstance(operation, Rebase):
        return guard_rebase(document, operation, git, runner)
    if isinstance(operation, OpenPr):
        return guard_open_pr(run_dir, document, operation, git, runner)
    if isinstance(operation, GlobalInstall):
        return guard_global_install(run_dir, document, operation, runner)
    return operation_guard(
        (GuardCheckEntry("kind", "failed", "TOOL_REFUSED: the " + operation.kind + " operation is not guarded yet"),),
        {},
    )


def operation_action(operation: Operation) -> str:
    """Return the exact action of one operation, in the words the seat reads."""
    if isinstance(operation, Delete):
        return "remove exactly the tracked files " + ", ".join(operation.paths)
    if isinstance(operation, Push):
        return "push the run branch to " + operation.remote + " as runBranch:runBranch, never forced"
    if isinstance(operation, Rebase):
        return "rebase the run branch onto " + operation.baseRef
    if isinstance(operation, GlobalInstall):
        return "run " + " ".join(operation.argv) + " once, then " + " ".join(operation.verifyArgv)
    return "open the draft pull request " + operation.title + " of the run branch against the registered base"


def operation_question(
    operation: Operation, frozen: Mapping[str, Any], guard: Mapping[str, Any]
) -> DecisionQuestion:
    """Return the one question of an operation, written by code and never by a model."""
    repository = frozen.get("repo")
    named = (
        ""
        if not isinstance(repository, str) or repository == ""
        else "the operation of repository " + repository + ". "
    )
    measured = ""
    if frozen.get("branch") != "" or frozen.get("head") != "":
        measured = (
            "branch "
            + str(frozen.get("branch", ""))
            + ", head "
            + str(frozen.get("head", ""))
            + ", base "
            + str(frozen.get("base", ""))
            + ". "
        )
    instructions = (
        operation.operationId
        + ": "
        + operation_action(operation)
        + ". "
        + named
        + measured
        + "guards: "
        + guard_evidence_text(guard)
        + "."
    )
    facts = operation_facts(operation, frozen)
    if facts:
        instructions = instructions + " " + "; ".join(facts) + "."
    return DecisionQuestion(instructions, dict(OPERATION_CRITERIA))


def operation_facts(operation: Operation, frozen: Mapping[str, Any]) -> Tuple[str, ...]:
    """Return what the question of one operation says beyond the action and the guard."""
    if isinstance(operation, OpenPr):
        return (
            "the pull request body is the file " + operation.bodyFile,
            "and is one entry of the state diff",
        )
    return ()


def operation_diff(
    document: Mapping[str, Any], operation: Operation, frozen: Mapping[str, Any], git: GitRunner
) -> Tuple[DiffFile, ...]:
    """Return the diff files the seat sees, one whole file at a time."""
    if isinstance(operation, OpenPr):
        body = frozen.get("body")
        if isinstance(body, str) and body != "":
            return (DiffFile(operation.bodyFile, body),)
        return ()
    return ()


def operation_metadata(
    document: Mapping[str, Any], operation: Operation, frozen: Mapping[str, Any], pass_number: int
) -> Mapping[str, Any]:
    """Return the metadata of one operation projection, written by code before any byte of diff."""
    return {
        "runId": document["runId"],
        "state": document["state"],
        "pass": pass_number,
        "operation": operation_document(operation),
        "guard": {
            "name": "operation",
            "checks": [
                {"name": name, "status": status, "detail": detail}
                for name, status, detail in frozen.get("checks", ())
            ],
        },
        "evidence": {
            key: str(frozen.get(key, "")) for key in ("branch", "head", "base")
        },
    }


def operation_state(
    document: Mapping[str, Any],
    operation: Operation,
    frozen: Mapping[str, Any],
    git: GitRunner,
    budget: int,
    questions: Mapping[str, DecisionQuestion],
    pass_number: int,
) -> Union[Pass[Any], Failure]:
    """Return the state one pass of an operation sends, under the budget the run froze."""
    return project_state(
        ProjectionInput(
            operation_metadata(document, operation, frozen, pass_number),
            questions,
            operation_diff(document, operation, frozen, git),
        ),
        budget,
    )


def operation_open_projection(
    run_dir: str,
    document: Mapping[str, Any],
    operation: Operation,
    guard: OperationGuard,
    git: GitRunner,
) -> Union[Pass[Any], Failure]:
    """Return the state the seat reads first, under the budget the run froze in init."""
    environment = decision_environment(run_dir, document)
    if isinstance(environment, Failure):
        return environment
    budget = state_budget(environment.value, 1)
    if isinstance(budget, Failure):
        return budget
    return operation_state(
        document,
        operation,
        guard.frozen,
        git,
        budget.value,
        {
            operation.operationId: operation_question(
                operation, guard.frozen, guard_document(guard)
            )
        },
        1,
    )


def projection_document(projection: Any) -> Dict[str, Any]:
    """Return one projection as the document the run records, its state and its questions included."""
    document = dict(projection.record.as_document())
    document["state"] = projection.state
    document["questions"] = dict(projection.questions)
    return document


def escalation_record() -> Dict[str, Any]:
    """Return the escalation of one question before its first pass."""
    return {
        "stage": "pass-1",
        "projections": [],
        "analyst": None,
    }


def initial_coverage_decision(goal_sha256: str, plan_sha256: str) -> Dict[str, Any]:
    """Return the coverage record a run starts with: pending for the two sealed hashes."""
    return {
        "questionId": COVERAGE_QUESTION_ID,
        "status": "pending",
        "goalSha256": goal_sha256,
        "planSha256": plan_sha256,
        "receiptRef": None,
        "escalation": escalation_record(),
    }


def decision_votes(decision: Any, question_id: str) -> Tuple[Vote, ...]:
    """Return the votes one decision recorded for a question, empty when it cast none."""
    if not _is_record(decision):
        return ()
    votes = decision.get("votes")
    entry = votes.get(question_id) if _is_record(votes) else None
    if not _is_record(entry) or not isinstance(entry.get("label"), str):
        return ()
    probability = entry.get("probability")
    if isinstance(probability, bool) or not isinstance(probability, (int, float)):
        return ()
    return (Vote(entry["label"], float(probability)),)


def recorded_outcome(
    decisions: Sequence[Any], question_id: str, pass_number: int = 2
) -> Optional[str]:
    """Return what the decisions of one scope settle for one question at one pass.

    The votes every pass recorded for the question are aggregated together, and the
    last decision another seat signed settles the question with the label it names.
    The first pass settles a question alone only when the vote it cast reaches the
    threshold: a vote under it, a tie or no readable answer leaves the question for
    the second pass.
    """
    votes: List[Vote] = []
    threshold: Optional[float] = None
    named: Optional[str] = None
    for decision in decisions:
        if not _is_record(decision):
            continue
        labels = decision.get("labels")
        if _is_record(labels):
            settled = labels.get(question_id)
            if isinstance(settled, str):
                named = settled
            continue
        votes.extend(decision_votes(decision, question_id))
        number = decision.get("threshold")
        if isinstance(number, (int, float)) and not isinstance(number, bool):
            threshold = float(number)
    if named is not None:
        return named
    if not votes or threshold is None:
        return None
    if pass_number == 1:
        cast = votes[-1]
        reaching = cast.label in VOTE_LABELS and cast.probability >= threshold
        return cast.label if reaching else "pending"
    return aggregate(votes, threshold)


def scope_outcomes(
    document: Mapping[str, Any],
    question_ids: Sequence[str],
    pass_number: int,
    evidence_doc: Mapping[str, Any],
) -> Dict[str, str]:
    """Return what each question of one pass settles, the votes of every pass taken together."""
    decisions = [
        receipt.get("decision") for receipt in document["receipts"] if _is_record(receipt)
    ]
    decisions.append(evidence_doc)
    return {
        question_id: recorded_outcome(decisions, question_id, pass_number) or "pending"
        for question_id in question_ids
    }


def second_pass_question(first: DecisionQuestion, votes: Sequence[Vote]) -> DecisionQuestion:
    """Return the second question of the same seat, reformulated over the votes of the first pass.

    The same evidence is asked again with a question that cites the votes the first pass
    cast and the criterion of each label on its own. The votes stay the two the first
    question asked.
    """
    criteria = {label: label + ": " + first.criteria[label] for label in VOTE_LABELS}
    cited = "; ".join(vote.label + " " + str(vote.probability) for vote in votes)
    instructions = (
        first.instructions
        + " Second pass of the same question, over the same evidence."
        + " The first pass voted: "
        + (cited if cited else "no readable vote") + "."
        + " Criterion of each label, on its own: "
        + "; ".join(criteria[label] for label in VOTE_LABELS)
        + "."
    )
    return DecisionQuestion(instructions, criteria)


def pass_questions(
    first: Mapping[str, DecisionQuestion],
    document: Mapping[str, Any],
    pass_number: int,
) -> Dict[str, DecisionQuestion]:
    """Return the questions of one pass: the first pass as asked, the second reformulated with its votes."""
    if pass_number == 1:
        return dict(first)
    return {
        question_id: second_pass_question(question, recorded_votes(document, question_id))
        for question_id, question in first.items()
    }


def coverage_question(goal: GoalProjection) -> DecisionQuestion:
    """Return the coverage question: every criterion of the goal, and the two votes of the seat."""
    listed = "; ".join(
        criterion.id + ": " + criterion.observation for criterion in goal.successCriteria
    )
    return DecisionQuestion(
        COVERAGE_QUESTION_ID
        + ": decide whether the steps of the approved plan cover every success criterion of the goal. criteria: "
        + listed
        + ".",
        dict(COVERAGE_CRITERIA),
    )


def coverage_files(document: Mapping[str, Any]) -> Union[Pass[Tuple[DiffFile, ...]], Failure]:
    """Return the two files the coverage question reads: the goal and the approved plan."""
    goal_text = document.get("goalText")
    plan_text = document.get("approvedPlanText")
    if not isinstance(goal_text, str) or not isinstance(plan_text, str):
        return Failure(
            "STORE_INCONSISTENT", "the run document carries no goal text or no approved plan text"
        )
    return Pass((DiffFile("goal.md", goal_text), DiffFile("approved-plan.md", plan_text)))


def coverage_metadata(
    document: Mapping[str, Any], pass_number: int
) -> Union[Mapping[str, Any], Failure]:
    """Return the metadata of one coverage projection, written by code before any byte of evidence."""
    rows = declared_repository_rows(document)
    if isinstance(rows, Failure):
        return rows
    if len(rows.value) == 1:
        evidence: Mapping[str, Any] = {
            "branch": rows.value[0]["branch"],
            "head": rows.value[0]["head"],
            "base": rows.value[0]["baseCommit"],
        }
    else:
        evidence = {"repositories": [dict(row) for row in rows.value]}
    return {
        "runId": document["runId"],
        "state": document["state"],
        "pass": pass_number,
        "scope": "coverage",
        "goal": {"sha256": document["goalSha256"]},
        "plan": {"sha256": document["approvedPlanSha256"]},
        "evidence": evidence,
    }


def coverage_state(
    document: Mapping[str, Any],
    files: Tuple[DiffFile, ...],
    questions: Mapping[str, DecisionQuestion],
    pass_number: int,
    budget: int,
) -> Union[Pass[Any], Failure]:
    """Return the state one pass of the coverage question sends, under the budget the run froze."""
    metadata = coverage_metadata(document, pass_number)
    if isinstance(metadata, Failure):
        return metadata
    return project_state(ProjectionInput(metadata, questions, files), budget)


def refactor_question(row: Mapping[str, Any]) -> DecisionQuestion:
    """Return the selection question of one sealed candidate row, written by code over the row."""
    return DecisionQuestion(
        str(row["id"])
        + ": decide whether this candidate of the refactor block is worth planning in this run. category "
        + str(row["category"])
        + ", priority "
        + str(row["priority"])
        + ", evidence: "
        + str(row["evidence"])
        + ".",
        dict(REFACTOR_CRITERIA),
    )


def refactor_candidates_text(rows: Sequence[Mapping[str, Any]]) -> str:
    """Return the sealed candidate block as the canonical text of its sealed file."""
    return canonical_json([dict(row) for row in rows]) + "\n"


def refactor_candidates_file(rows: Sequence[Mapping[str, Any]]) -> DiffFile:
    """Return the sealed candidate block as the one file the selection questions read."""
    return DiffFile(REFACTOR_CANDIDATES_FILE, refactor_candidates_text(rows))


def refactor_stage_ranges(
    document: Mapping[str, Any], stage: Mapping[str, Any]
) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return the committed ranges the refactor stage sealed, one per declared repository."""
    sealed = stage.get("ranges")
    if isinstance(sealed, list):
        rows = tuple(dict(row) for row in sealed if _is_record(row))
        if rows:
            return Pass(rows)
        return Failure("STORE_INCONSISTENT", "the refactor stage sealed no committed range")
    declared = repositories(document)
    if len(declared) != 1:
        return Failure(
            "STORE_INCONSISTENT",
            "the refactor stage of a run of "
            + str(len(declared))
            + " repositories sealed no range per repository",
        )
    if not isinstance(stage.get("diffSpec"), str) or not isinstance(stage.get("baseHead"), str):
        return Failure("STORE_INCONSISTENT", "the refactor stage sealed no committed range")
    return Pass(
        (
            {
                "repo": str(declared[0].get("name")),
                "diffSpec": str(stage["diffSpec"]),
                "baseHead": str(stage["baseHead"]),
            },
        )
    )


def is_text_diff_entry(shown: GitResult, blob: bool = False) -> bool:
    """Return whether a git output is a text diff entry."""
    return bool(
        shown.status == 0
        and shown.stdout
        and (BINARY_BYTE not in shown.stdout if blob else not is_binary_text(shown.stdout))
    )


def refactor_range_files(
    diff_spec: str, git: GitRunner, prefix: str = ""
) -> Union[Pass[Tuple[DiffFile, ...]], Failure]:
    """Return one diff file per file the committed range changed, or the rejection that names the git failure."""
    listed = git_text(git, ("diff", "--name-only", "--no-ext-diff", diff_spec))
    if isinstance(listed, Failure):
        return listed
    files: List[DiffFile] = []
    for path in sorted(name for name in listed.value.split("\n") if name):
        shown = git.run(
            (
                "-c",
                "core.quotePath=false",
                "diff",
                "--no-color",
                "--no-ext-diff",
                diff_spec,
                "--",
                path,
            )
        )
        if is_text_diff_entry(shown):
            files.append(DiffFile(prefix + path, shown.stdout))
    return Pass(tuple(files))


def refactor_questions(
    ids: Sequence[str], rows: Sequence[Mapping[str, Any]]
) -> Dict[str, DecisionQuestion]:
    """Return the questions of one pass, one per open candidate of the sealed block."""
    sealed = {str(row["id"]): row for row in rows}
    return {question_id: refactor_question(sealed[question_id]) for question_id in ids}


def refactor_metadata(
    document: Mapping[str, Any], ranges: Sequence[Mapping[str, Any]], pass_number: int
) -> Union[Mapping[str, Any], Failure]:
    """Return the metadata of one selection projection, written by code before any byte of evidence."""
    rows = declared_repository_rows(document)
    if isinstance(rows, Failure):
        return rows
    metadata: Dict[str, Any] = {
        "runId": document["runId"],
        "state": document["state"],
        "pass": pass_number,
        "scope": REFACTOR_KIND,
        "diff": refactor_ranges_text({"ranges": [dict(row) for row in ranges]}),
    }
    if len(rows.value) == 1:
        row = rows.value[0]
        metadata["evidence"] = {
            "branch": row["branch"],
            "head": row["head"],
            "base": row["baseCommit"],
        }
    else:
        metadata["evidence"] = {"repositories": [dict(row) for row in rows.value]}
    return metadata


def refactor_state(
    document: Mapping[str, Any],
    ranges: Sequence[Mapping[str, Any]],
    files: Tuple[DiffFile, ...],
    budget: int,
    questions: Mapping[str, DecisionQuestion],
    pass_number: int,
) -> Union[Pass[Any], Failure]:
    """Return the state one pass of the selection sends, under the budget the run froze."""
    metadata = refactor_metadata(document, ranges, pass_number)
    if isinstance(metadata, Failure):
        return metadata
    return project_state(ProjectionInput(metadata, questions, files), budget)


def refactor_selection(ids: Sequence[str], labels: Mapping[str, str]) -> Dict[str, List[str]]:
    """Return the partition the labels spell: the allowed rows and the denied ones, in sealed order."""
    return {
        "selected": [question_id for question_id in ids if labels.get(question_id) == "allow"],
        "not_selected": [question_id for question_id in ids if labels.get(question_id) == "deny"],
    }


def write_refactor_selection(stage: Mapping[str, Any], selection: Mapping[str, Any]) -> None:
    """Write the partition into the refactor directory, the file the cycle's select reads."""
    write_text_atomic(
        str(stage["dir"]),
        REFACTOR_SELECTION_FILE,
        json.dumps(dict(selection), ensure_ascii=False, indent=2) + "\n",
    )


def commit_refactor_selection(
    run_dir: str,
    document: Mapping[str, Any],
    request_id: str,
    payload_sha256: str,
    requested: str,
    held: Dict[str, Any],
    selection: Mapping[str, Any],
    created_at: str,
    attempts: Optional[Mapping[str, Any]] = None,
    decision: Optional[Mapping[str, Any]] = None,
) -> Outcome:
    """Seal a closed selection: nothing kept closes the stage and admits the review, anything kept leaves it open."""
    held["selection"] = dict(selection)
    write_refactor_selection(held, selection)
    updates: Dict[str, Any] = {"refactor": held}
    if attempts is not None:
        updates["attempts"] = dict(attempts)
    if not selection["selected"]:
        held["status"] = "empty"
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            requested,
            "guarded",
            "advanced",
            None,
            None,
            "the selection kept no candidate of the refactor block, so the stage closed and the review admits the run",
            (),
            created_at,
            updates=updates,
            decision=decision,
        )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        requested,
        document["state"],
        "advanced",
        None,
        None,
        "the selection of the refactor block kept "
        + str(len(selection["selected"]))
        + " of "
        + str(len(held.get("candidates") or ()))
        + " candidate(s)",
        (),
        created_at,
        updates=updates,
        decision=decision,
    )


def refactor_stage_decision(
    document: Mapping[str, Any],
) -> Tuple[Optional[Mapping[str, Any]], Optional[Mapping[str, Any]], Tuple[str, ...], List[Dict[str, Any]]]:
    """Return the refactor stage, its decision, the ids of its sealed block and its rows."""
    stage = document.get("refactor") if _is_record(document.get("refactor")) else None
    decision = (
        stage.get("decision")
        if stage is not None and _is_record(stage.get("decision"))
        else None
    )
    rows = (
        [row for row in stage["candidates"] if _is_record(row)]
        if stage is not None and isinstance(stage.get("candidates"), list)
        else []
    )
    return stage, decision, tuple(str(row["id"]) for row in rows), rows


def refactor_decision_refusal(
    document: Mapping[str, Any],
    stage: Optional[Mapping[str, Any]],
    escalation: Mapping[str, Any],
    pass_number: int,
) -> Optional[Refusal]:
    """Return what stops one pass of the selection before any call, or None when it may run."""
    if document["state"] != "refactor-open":
        return Refusal(
            "INVALID_TRANSITION",
            "the selection of the refactor block is decided while the stage is open, and the run is "
            + document["state"],
        )
    if stage is None or not stage.get("candidates"):
        return Refusal(
            "INVALID_TRANSITION",
            "the selection needs the sealed candidate block of the refactor stage",
        )
    expected = "pass-1" if pass_number == 1 else "pass-2"
    if escalation.get("stage") != expected:
        return Refusal(
            "INVALID_TRANSITION",
            "pass "
            + str(pass_number)
            + " of the selection is not open: it is at "
            + str(escalation.get("stage")),
        )
    return None


def coverage_decision_pending(document: Mapping[str, Any]) -> bool:
    """Return whether the run still owes the seat the coverage of its plan over its goal."""
    record = document.get("coverageDecision")
    if not _is_record(record):
        return True
    return record.get("status") == "pending"


def coverage_receipt(document: Mapping[str, Any]) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the receipt the coverage record references, when it allowed the sealed goal and plan."""
    record = document.get("coverageDecision")
    if not _is_record(record):
        return Failure("STORE_INCONSISTENT", "the run document carries no coverage decision")
    reference = record.get("receiptRef")
    if not _is_record(reference):
        return Failure(
            "DECISION_PENDING", "the coverage record references no receipt of the decision seat"
        )
    for receipt in document.get("receipts") or ():
        if not _is_record(receipt):
            continue
        same_revision = receipt.get("revision") == reference.get("revision")
        if not same_revision or receipt.get("requestId") != reference.get("requestId"):
            continue
        decided = [
            entry.get("decision")
            for entry in document["receipts"]
            if _is_record(entry)
            and int(entry.get("revision", 0) or 0) <= int(reference.get("revision", 0) or 0)
            and _is_record(entry.get("decision"))
        ]
        if recorded_outcome(decided, COVERAGE_QUESTION_ID) != "allow":
            return Failure(
                "CONFIRMATION_DENIED",
                "the coverage receipt "
                + str(reference.get("requestId"))
                + " did not allow "
                + COVERAGE_QUESTION_ID,
            )
        return Pass(receipt)
    return Failure(
        "STORE_INCONSISTENT",
        "the coverage record references no receipt at request "
        + str(reference.get("requestId"))
        + " revision "
        + str(reference.get("revision")),
    )


def coverage_seal_refusal(document: Mapping[str, Any]) -> Optional[Refusal]:
    """Return what stops an execution command when the coverage seal does not hold, or None."""
    if coverage_decision_pending(document):
        return Refusal(
            "DECISION_PENDING",
            "the coverage question of the run is still open, so no execution starts",
        )
    record = document.get("coverageDecision")
    if not _is_record(record) or record.get("status") != "allowed":
        return Refusal(
            "CONFIRMATION_DENIED",
            "the coverage of the approved plan by the goal was denied, so the run executes nothing",
        )
    same_goal = record.get("goalSha256") == document.get("goalSha256")
    same_plan = record.get("planSha256") == document.get("approvedPlanSha256")
    if not (same_goal and same_plan):
        return Refusal(
            "CONFIRMATION_DENIED",
            "the coverage decision authorized another goal or another approved plan",
        )
    receipt = coverage_receipt(document)
    if isinstance(receipt, Failure):
        return Refusal(receipt.code, receipt.detail)
    return None


def operation_intent(
    operation: Operation, pending: Mapping[str, Any], request_sha256: str, created_at: str
) -> Dict[str, Any]:
    """Return the execution intent recorded before the effect, the record a crash is read against."""
    return {
        "operationId": operation.operationId,
        "kind": operation.kind,
        "frozenSha256": pending["frozenSha256"],
        "projectionSha256": pending["projection"]["sha256"],
        "decisionRequestSha256": request_sha256,
        "state": pending["state"],
        "recordedAt": created_at,
    }


def operation_evidence(
    operation: Operation,
    status: str,
    request_sha256: str,
    pre_state_sha256: str,
    post_state_sha256: str,
    detail: str,
    evidence_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    """Return the operation block of a receipt."""
    block: Dict[str, Any] = {
        "operationId": operation.operationId,
        "kind": operation.kind,
        "status": status,
        "requestSha256": request_sha256,
        "preStateSha256": pre_state_sha256,
        "postStateSha256": post_state_sha256,
        "detail": detail,
    }
    if evidence_sha256 is not None:
        block["evidenceSha256"] = evidence_sha256
    return block


def command_operation_open(
    run_dir: str,
    kind: Optional[str],
    operation_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Open one guarded operation, freeze what the seat will see and register it."""
    if (kind is None) == (operation_path is None):
        return refuse(None, "operation-open takes exactly one of --kind and --operation")
    if kind is not None:
        return refuse(
            None,
            "--kind opens no operation: the commit runs as its own command and the rest are opened by --operation, got "
            + repr(kind),
        )
    return with_lock(
        run_dir,
        lambda directory: operation_open_locked(
            directory, operation_path, request_id, expected_revision, created_at
        ),
    )


def operation_open_locked(
    run_dir: str,
    operation_path: str,
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Freeze and register one operation under the lock, or return what refused it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    text = read_text(operation_path, "the operation")
    if isinstance(text, Refusal):
        return refuse(text.code, text.detail)
    try:
        supplied: Any = json.loads(text.value)
    except ValueError:
        return refuse(None, "the operation is not valid JSON")
    extra: Mapping[str, Any] = {"operationSha256": sha256_hex(text.value)}
    payload_sha256 = request_payload("operation-open", extra)
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "operation-open", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    parsed = parse_operation(supplied)
    if isinstance(parsed, Failure):
        return reject_transition(
            run_dir, document, request_id, payload_sha256, "operation-open",
            parsed.code, parsed.detail, created_at,
        )
    declared = operation_repository(document, parsed.value)
    if isinstance(declared, Failure):
        return refuse(declared.code, declared.detail)
    approved = approved_operation(document, supplied)
    if isinstance(approved, Failure):
        return reject_transition(
            run_dir, document, request_id, payload_sha256, "operation-open",
            approved.code, approved.detail, created_at,
        )
    operation = approved.value
    repo_dir = run_dir if declared.value is None else str(declared.value["dir"])
    git = SubprocessGitRunner(repo_dir)
    runner = SubprocessCommandRunner(repo_dir)
    guard = guard_operation(run_dir, document, operation, git, runner)
    guard_doc = guard_document(guard)
    if not guard.ok:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-open",
            guard.code or "WORKSPACE_MISMATCH",
            guard.detail,
            created_at,
            guard=guard_doc,
            paths=repository_paths(list(guard.frozen.get("paths", ()))),
        )
    projected = operation_open_projection(run_dir, document, operation, guard, git)
    if isinstance(projected, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-open",
            projected.code,
            projected.detail,
            created_at,
            guard=guard_doc,
        )
    projection = projection_document(projected.value)
    pending = {
        "request": operation_document(operation),
        "guard": guard_doc,
        "projection": projection,
        "state": document["state"],
        "decisions": [],
        "intent": None,
        "result": None,
        "frozen": dict(guard.frozen),
        "frozenSha256": sha256_hex(canonical_json(guard.frozen)),
        "escalation": escalation_record(),
    }
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "operation-open",
        document["state"],
        "advanced",
        None,
        guard_doc,
        "the operation and its guard were frozen before any question was asked",
        tuple(guard.frozen.get("paths", ())),
        created_at,
        updates={"pendingOperation": pending},
        attempt_ref=attempt_ref(document["attempt"]) if _is_record(document["attempt"]) else None,
        operation=operation_evidence(
            operation,
            "open",
            payload_sha256,
            pending["frozenSha256"],
            "",
            guard.detail,
            evidence_sha256=guard.frozen.get("evidenceSha256"),
        ),
    )


def pending_operation(document: Mapping[str, Any]) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the pending operation of the run, or the rejection of a run that holds none."""
    pending = document.get("pendingOperation")
    if not _is_record(pending):
        return Failure("INVALID_TRANSITION", "the run carries no open operation")
    return Pass(pending)


def pending_operation_of(document: Mapping[str, Any]) -> Union[Pass[Tuple[Operation, Mapping[str, Any]]], Failure]:
    """Return the pending operation as a value and as the record the run sealed."""
    pending = pending_operation(document)
    if isinstance(pending, Failure):
        return pending
    parsed = parse_operation(pending.value.get("request"))
    if isinstance(parsed, Failure):
        return Failure("STORE_INCONSISTENT", parsed.detail)
    return Pass((parsed.value, pending.value))


def decision_transport(
    response_file: Optional[str], config: Any
) -> Any:
    """Return the boundary one decision travels over: a saved file, or the endpoint."""
    if response_file is not None:
        return ResponseFileTransport(response_file)
    return EndpointTransport(config.base_url, config.api_key, config.timeout_seconds)


def escalation_stage(
    escalation: Mapping[str, Any], stage: str, projections: Sequence[Any]
) -> Dict[str, Any]:
    """Return the escalation moved to one stage, carrying the projections it collected."""
    record = dict(escalation)
    record["stage"] = stage
    record["projections"] = list(projections)
    return record


def pass_two_stage(pass_number: int) -> str:
    """Return what answers a question a pass left open: the second pass, or the analyst."""
    return "pass-2" if pass_number == 1 else "analyst"


def guard_evidence_text(guard: Mapping[str, Any]) -> str:
    """Return the guard of a frozen operation as the one line a question carries."""
    checks = guard.get("checks")
    entries = tuple(
        entry for entry in (checks if isinstance(checks, list) else ()) if _is_record(entry)
    )
    named = ", ".join(
        str(entry.get("name", "")) + " " + str(entry.get("status", "")) for entry in entries
    )
    return named if named else "none"


def operation_decision_refusal(
    document: Mapping[str, Any],
    pending: Mapping[str, Any],
    escalation: Mapping[str, Any],
    pass_number: int,
) -> Optional[Refusal]:
    """Return what stops one pass of an operation before any call, or None when it may run."""
    if pending.get("result") is not None:
        return Refusal("INVALID_TRANSITION", "the operation was already executed")
    if document["state"] != pending.get("state"):
        return Refusal(
            "INVALID_TRANSITION",
            "the operation was opened in "
            + str(pending.get("state"))
            + " and the run is "
            + document["state"],
        )
    expected = "pass-1" if pass_number == 1 else "pass-2"
    if escalation.get("stage") != expected:
        return Refusal(
            "INVALID_TRANSITION",
            "pass "
            + str(pass_number)
            + " is not open: the escalation of the operation is at "
            + str(escalation.get("stage")),
        )
    return None


def operation_pass(
    run_dir: str,
    document: Mapping[str, Any],
    operation: Operation,
    pending: Mapping[str, Any],
    pass_number: int,
    budget: int,
) -> Union[Pass[Tuple[Dict[str, Any], DecisionQuestion]], Failure]:
    """Return the state and the question one pass of an operation sends.

    The first pass sends the projection the operation was opened with and the
    question of the operation. The second pass sends the same evidence under the
    second budget, with the question reformulated over the votes of the first pass
    and the guard of the operation.
    """
    declared = operation_repository(document, operation)
    if isinstance(declared, Failure):
        return declared
    repo_dir = run_dir if declared.value is None else str(declared.value["dir"])
    frozen = pending.get("frozen") or {}
    first = operation_question(operation, frozen, pending.get("guard") or {})
    if pass_number == 1:
        return Pass((dict(pending["projection"]), first))
    question = second_pass_question(
        first, recorded_votes(document, operation.operationId)
    )
    git = SubprocessGitRunner(repo_dir)
    projected = operation_state(
        document, operation, frozen, git, budget, {operation.operationId: question}, 2
    )
    if isinstance(projected, Failure):
        return projected
    return Pass((projection_document(projected.value), question))


def read_recommendation(
    text: str, question_ids: Sequence[str]
) -> Union[Pass[Tuple[Dict[str, str], ...]], Failure]:
    """Return the rows of one analyst recommendation, or the rejection of what is not one.

    One row per pending question, with the six fields the analyst writes, is read
    closed: a missing row, a row for an id that was not asked, a second row for
    the same id or an unknown field refuses the whole file.
    """
    try:
        data = json.loads(text)
    except ValueError:
        return Failure("MODEL_OUTPUT_INVALID", "the recommendation is not valid JSON")
    if not _is_record(data):
        return Failure("MODEL_OUTPUT_INVALID", "the recommendation is not a JSON object")
    unknown = _unknown_fields(data, ("rows",))
    if unknown:
        return Failure(
            "MODEL_OUTPUT_INVALID",
            "the recommendation carries the unknown field: " + unknown[0],
        )
    rows = data.get("rows")
    if not isinstance(rows, list):
        return Failure("MODEL_OUTPUT_INVALID", "the recommendation carries no rows array")
    details: List[str] = []
    resolved: Dict[str, Dict[str, str]] = {}
    for index, row in enumerate(rows):
        label = "rows[" + str(index) + "]"
        if not _is_record(row):
            details.append(label + " is not a JSON object")
            continue
        for key in _unknown_fields(row, ANALYST_ROW_KEYS):
            details.append(label + " carries the unknown field: " + key)
        for key in ANALYST_ROW_KEYS:
            if not isinstance(row.get(key), str) or row.get(key) == "":
                details.append(label + "." + key + " must be a non-empty string")
        if row.get("recommendation") not in ANALYST_RECOMMENDATIONS:
            details.append(
                label + ".recommendation is not one of " + ", ".join(ANALYST_RECOMMENDATIONS)
            )
        if row.get("verification") not in ANALYST_VERIFICATIONS:
            details.append(
                label + ".verification is not one of " + ", ".join(ANALYST_VERIFICATIONS)
            )
        question_id = row.get("questionId")
        if not isinstance(question_id, str) or question_id == "":
            continue
        if question_id in resolved:
            details.append("the recommendation carries two rows for " + question_id)
            continue
        resolved[question_id] = {key: str(row.get(key, "")) for key in ANALYST_ROW_KEYS}
    if sorted(resolved) != sorted(question_ids):
        details.append(
            "the recommendation answers "
            + repr(sorted(resolved))
            + ", the pending questions are "
            + repr(sorted(question_ids))
        )
    if details:
        return Failure("MODEL_OUTPUT_INVALID", "; ".join(details))
    return Pass(tuple(resolved[question_id] for question_id in question_ids))


def analyst_labels(rows: Sequence[Mapping[str, str]]) -> Dict[str, str]:
    """Return the label of every row whose verification settled it, and none for the rows it did not."""
    return {
        row["questionId"]: row["recommendation"]
        for row in rows
        if row["verification"] != "Unverified"
    }


def settled_label(labels: Mapping[str, str]) -> Optional[str]:
    """Return the label a batch of rows settles to: deny first, then allow, and none when no row settled."""
    if not labels:
        return None
    return "deny" if "deny" in labels.values() else "allow"


def analyst_document(
    rows: Sequence[Mapping[str, str]], labels: Mapping[str, str], recommendation_sha256: str, created_at: str
) -> Dict[str, Any]:
    """Return the analyst rows as the document the run records, with the labels code read from them."""
    return {
        "source": "analyst",
        "labels": dict(labels),
        "rows": [dict(row) for row in rows],
        "verification": {row["questionId"]: row["verification"] for row in rows},
        "recommendationSha256": recommendation_sha256,
        "recordedAt": created_at,
    }


ANALYST_SCOPE_SUBJECTS: Mapping[str, str] = {
    "operation": "the operation",
    "coverage": "the coverage of the approved plan by the goal",
    "plan": "every plan question",
    "refactor": "the selection of the refactor candidates",
}


@dataclass(frozen=True)
class AnalystStop:
    """What a recommendation that left a question open leaves: the resolution of the coordinator."""

    stage: str
    code: str
    detail: str


def analyst_unsettled(scope: str, unresolved: Sequence[str]) -> AnalystStop:
    """Return what one open analyst answer leaves: the questions its verification did not settle."""
    subject = ANALYST_SCOPE_SUBJECTS.get(scope, scope)
    return AnalystStop(
        "resolution",
        "DECISION_PENDING",
        "the analyst left "
        + subject
        + " open over evidence it did not verify, so the coordinator resolves "
        + ", ".join(unresolved),
    )


def command_operation_decide(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record one decision pass over the frozen operation."""
    if pass_number not in (1, 2):
        return refuse(None, "--pass takes 1 or 2, got " + repr(pass_number))
    return with_lock(
        run_dir,
        lambda directory: operation_decide_locked(
            directory, pass_number, response_file, request_id, expected_revision, created_at
        ),
    )


def operation_decide_locked(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Decide one pass under the lock, or return the rejection that keeps the effect from running."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    resolved = pending_operation_of(document)
    if isinstance(resolved, Failure):
        return reject_transition(
            run_dir, document, request_id, request_payload("operation-decide", {"pass": pass_number}),
            "operation-decide", resolved.code, resolved.detail, created_at,
        )
    operation, pending = resolved.value
    response_sha256 = ""
    if response_file is not None:
        raw = read_bytes(response_file)
        if isinstance(raw, Refusal):
            response_sha256 = ""
        else:
            response_sha256 = sha256_hex(raw.value.decode("utf-8", "replace"))
    payload_sha256 = request_payload(
        "operation-decide",
        {
            "pass": pass_number,
            "operationId": operation.operationId,
            "frozenSha256": pending.get("frozenSha256"),
            "responseSha256": response_sha256,
        },
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "operation-decide", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    guard_doc = pending.get("guard")
    escalation = (
        pending.get("escalation") if _is_record(pending.get("escalation")) else escalation_record()
    )
    refusal = operation_decision_refusal(document, pending, escalation, pass_number)
    if refusal is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-decide",
            refusal.code,
            refusal.detail,
            created_at,
            guard=guard_doc,
        )
    environment = decision_environment(run_dir, document)
    if isinstance(environment, Failure):
        return refuse(environment.code, environment.detail)
    budget = state_budget(environment.value, pass_number)
    if isinstance(budget, Failure):
        return refuse(budget.code, budget.detail)
    config = config_from_environment(environment.value, response_file is not None)
    if isinstance(config, Failure):
        return refuse(config.code, config.detail)
    threshold = threshold_for(config.value, operation.kind)
    if isinstance(threshold, Failure):
        return refuse(threshold.code, threshold.detail)
    prepared = operation_pass(run_dir, document, operation, pending, pass_number, budget.value)
    if isinstance(prepared, Failure):
        return refuse(prepared.code, prepared.detail)
    projection, question = prepared.value
    built = build_request(
        config.value.source,
        config.value.model,
        str(projection["state"]),
        {operation.operationId: question},
        pass_number,
    )
    if isinstance(built, Failure):
        return refuse(built.code, built.detail)
    decided = decide(built.value, threshold.value, decision_transport(response_file, config.value))
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    projections = list(escalation["projections"]) + [projection]
    if isinstance(decided, Failure):
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-decide",
            document["state"],
            "rejected",
            decided.code,
            guard_doc,
            "the output of pass " + str(pass_number) + " was not readable: " + decided.detail,
            (),
            created_at,
            updates={
                "attempts": attempts,
                "pendingOperation": {
                    **dict(pending),
                    "escalation": escalation_stage(
                        escalation, pass_two_stage(pass_number), projections
                    ),
                },
            },
            status=1,
            operation=operation_evidence(
                operation,
                "unreadable",
                payload_sha256,
                pending["frozenSha256"],
                "",
                "the output of pass " + str(pass_number) + " was not readable",
            ),
        )
    evidence = decided.value
    evidence_doc = evidence.as_document()
    outcome = scope_outcomes(
        document, (operation.operationId,), pass_number, evidence_doc
    )[operation.operationId]
    intent = operation_intent(operation, pending, evidence.requestSha256, created_at)
    decisions = list(pending.get("decisions") or [])
    decisions.append(evidence_doc)
    if outcome == "allow":
        updated = dict(pending)
        updated["decisions"] = decisions
        updated["intent"] = intent
        updated["escalation"] = escalation_stage(escalation, "authorized", projections)
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-decide",
            document["state"],
            "advanced",
            None,
            guard_doc,
            "the seat allowed the operation and its execution intent was recorded",
            (),
            created_at,
            updates={"attempts": attempts, "pendingOperation": updated},
            operation=operation_evidence(
                operation,
                "allowed",
                payload_sha256,
                pending["frozenSha256"],
                "",
                "allowed by pass " + str(pass_number),
            ),
            decision=evidence_doc,
        )
    updated = dict(pending)
    updated["decisions"] = decisions
    stage = "resolution" if outcome == "escalate" else pass_two_stage(pass_number)
    updated["escalation"] = escalation_stage(escalation, stage, projections)
    if outcome == "deny":
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-decide",
            "failed",
            "rejected",
            "CONFIRMATION_DENIED",
            guard_doc,
            "the seat denied the operation, so its mandatory effect never runs",
            (),
            created_at,
            updates={"attempts": attempts, "pendingOperation": updated, "verdict": "failed"},
            status=1,
            operation=operation_evidence(
                operation,
                "denied",
                payload_sha256,
                pending["frozenSha256"],
                "",
                "denied by pass " + str(pass_number),
            ),
            decision=evidence_doc,
        )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "operation-decide",
        document["state"],
        "rejected",
        "DECISION_PENDING",
        guard_doc,
        "pass "
        + str(pass_number)
        + " left the operation open and "
        + stage
        + " answers it",
        (),
        created_at,
        updates={"attempts": attempts, "pendingOperation": updated},
        status=1,
        operation=operation_evidence(
            operation,
            "pending",
            payload_sha256,
            pending["frozenSha256"],
            "",
            "open in pass " + str(pass_number),
        ),
        decision=evidence_doc,
    )


def contained_in(path: str, roots: Sequence[str]) -> bool:
    """Return whether a repository path is one of the roots or sits under one."""
    return any(
        path == root.rstrip("/") or path.startswith(root.rstrip("/") + "/") for root in roots
    )


def sealed_ticket_paths(
    document: Mapping[str, Any], key: str, repository: Optional[str] = None
) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return one ticket path list of every sealed step, in the order the steps declare them."""
    steps = sealed_steps(document)
    if isinstance(steps, Failure):
        return steps
    groups = tuple(
        repository_paths(row.get("ticket").get(key) if _is_record(row.get("ticket")) else None)
        for row in steps.value
        if repository is None or row.get("repo") == repository
    )
    return Pass(_union_paths(groups))


def plan_extension_paths(document: Mapping[str, Any]) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the paths a plan answer may choose: the goal area, never a sealed context path."""
    projection = goal_projection(document)
    if isinstance(projection, Failure):
        return projection
    context = sealed_ticket_paths(document, "contextPaths")
    if isinstance(context, Failure):
        return context
    area = repository_paths(list(projection.value.areaScope))
    return Pass(tuple(path for path in area if not contained_in(path, context.value)))


def plan_batch_paths(document: Mapping[str, Any]) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the paths the single batch of plan questions may approve."""
    extension = plan_extension_paths(document)
    if isinstance(extension, Failure):
        return extension
    declared = sealed_ticket_paths(document, "allowedPaths")
    if isinstance(declared, Failure):
        return declared
    context = sealed_ticket_paths(document, "contextPaths")
    if isinstance(context, Failure):
        return context
    outside = tuple(
        path
        for path in declared.value
        if not contained_in(path, extension.value) or contained_in(path, context.value)
    )
    if outside:
        return Failure(
            "TICKET_OUTSIDE_GOAL",
            "the approved plan declares " + ", ".join(outside) + ", which a plan answer can never choose",
        )
    return extension


def plan_number(document: Mapping[str, Any]) -> Any:
    """Return the number of the approved step the run sealed."""
    sealed = sealed_step(document)
    return sealed.value["number"] if isinstance(sealed, Pass) else None


def plan_question(
    question_id: str, document: Mapping[str, Any], extension: Sequence[str]
) -> Union[DecisionQuestion, Failure]:
    """Return one plan question, written by code from the sealed request and the approved area."""
    rows = declared_repository_rows(document)
    if isinstance(rows, Failure):
        return rows
    if len(rows.value) == 1:
        row = rows.value[0]
        clause = (
            "branch "
            + row["branch"]
            + ", base "
            + row["baseCommit"]
            + ", step "
            + str(plan_number(document))
            + "."
        )
    else:
        clause = (
            "; ".join(
                row["repo"] + " on " + row["branch"] + ", base " + row["baseCommit"]
                for row in rows.value
            )
            + "."
        )
    return DecisionQuestion(
        question_id
        + ": resolve the plan question the run declared before implementation. paths an answer may choose: "
        + (", ".join(extension) if extension else "none")
        + ". "
        + clause,
        dict(PLAN_CRITERIA),
    )


def plan_questions(
    ids: Sequence[str], document: Mapping[str, Any], extension: Sequence[str]
) -> Union[Dict[str, DecisionQuestion], Failure]:
    """Return the questions of one pass of the plan batch."""
    questions: Dict[str, DecisionQuestion] = {}
    for question_id in ids:
        question = plan_question(question_id, document, extension)
        if isinstance(question, Failure):
            return question
        questions[question_id] = question
    return questions


def plan_metadata(
    document: Mapping[str, Any], extension: Sequence[str], pass_number: int
) -> Union[Mapping[str, Any], Failure]:
    """Return the metadata of one plan projection, written by code before any byte of evidence."""
    rows = declared_repository_rows(document)
    if isinstance(rows, Failure):
        return rows
    metadata: Dict[str, Any] = {
        "runId": document["runId"],
        "state": document["state"],
        "pass": pass_number,
        "scope": "plan",
        "plan": {
            "step": plan_number(document),
            "paths": list(extension),
        },
    }
    if len(rows.value) == 1:
        row = rows.value[0]
        metadata["evidence"] = {
            "branch": row["branch"],
            "head": row["head"],
            "base": row["baseCommit"],
        }
    else:
        metadata["evidence"] = {"repositories": [dict(row) for row in rows.value]}
    return metadata


def plan_diff(
    document: Mapping[str, Any], extension: Sequence[str]
) -> Union[Tuple[DiffFile, ...], Failure]:
    """Return the files the approved area already holds, one whole section each."""
    walked = _declared_workspaces(document)
    if isinstance(walked, Failure):
        return walked
    several = len(walked.value) > 1
    files: List[DiffFile] = []
    for repo, workspace in walked.value:
        base = str(workspace["baseCommit"])
        git = SubprocessGitRunner(str(repo["dir"]))
        listed = git.run(("ls-tree", "-r", "--name-only", base, "--") + tuple(extension))
        if listed.status != 0:
            continue
        for path in sorted(name for name in listed.stdout.split("\n") if name):
            shown = git.run(("show", base + ":" + path))
            if is_text_diff_entry(shown, blob=True):
                files.append(
                    DiffFile(str(repo.get("name")) + "/" + path if several else path, shown.stdout)
                )
    return tuple(files)


def plan_state(
    document: Mapping[str, Any],
    extension: Sequence[str],
    files: Tuple[DiffFile, ...],
    budget: int,
    questions: Mapping[str, DecisionQuestion],
    pass_number: int,
) -> Union[Pass[Any], Failure]:
    """Return the state one pass of the plan batch sends, under the budget the run froze."""
    metadata = plan_metadata(document, extension, pass_number)
    if isinstance(metadata, Failure):
        return metadata
    return project_state(ProjectionInput(metadata, questions, files), budget)


def plan_decision_refusal(
    document: Mapping[str, Any],
    decision: Optional[Mapping[str, Any]],
    escalation: Mapping[str, Any],
    pass_number: int,
) -> Optional[Refusal]:
    """Return what stops one pass of the plan batch before any call, or None when it may run."""
    if document["state"] != "baselined":
        return Refusal(
            "INVALID_TRANSITION",
            "the batch of plan questions closes before implement-start, and the run is "
            + document["state"],
        )
    expected = "pass-1" if pass_number == 1 else "pass-2"
    if escalation.get("stage") != expected:
        return Refusal(
            "INVALID_TRANSITION",
            "pass "
            + str(pass_number)
            + " is not open: the batch of plan questions is at "
            + str(escalation.get("stage")),
        )
    if pass_number == 2 and not _is_record(decision):
        return Refusal("INVALID_TRANSITION", "the second pass needs a first one")
    return None


def plan_decision_document(
    ids: Sequence[str],
    settled: Mapping[str, str],
    closed: bool,
    escalation: Mapping[str, Any],
) -> Dict[str, Any]:
    """Return the batch of plan questions as the run records it after one pass."""
    return {"closed": closed, "ids": list(ids), "labels": dict(settled), "escalation": dict(escalation)}


def command_coverage_decide(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record one decision pass over the coverage of the approved plan by the sealed goal."""
    if pass_number not in (1, 2):
        return refuse(None, "--pass takes 1 or 2, got " + repr(pass_number))
    return with_lock(
        run_dir,
        lambda directory: coverage_decide_locked(
            directory, pass_number, response_file, request_id, expected_revision, created_at
        ),
    )


def coverage_decision_refusal(
    document: Mapping[str, Any], escalation: Mapping[str, Any], pass_number: int
) -> Optional[Refusal]:
    """Return what stops one pass of the coverage question before any call, or None when it may run."""
    if document["state"] not in ("initialized", "baselined"):
        return Refusal(
            "INVALID_TRANSITION",
            "the coverage question is answered before the first step opens, and the run is "
            + document["state"],
        )
    expected = "pass-1" if pass_number == 1 else "pass-2"
    if escalation.get("stage") != expected:
        return Refusal(
            "INVALID_TRANSITION",
            "pass "
            + str(pass_number)
            + " of the coverage question is not open: it is at "
            + str(escalation.get("stage")),
        )
    return None


def coverage_decide_locked(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Decide one pass of the coverage question under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    response_sha256 = ""
    if response_file is not None:
        raw = read_bytes(response_file)
        if not isinstance(raw, Refusal):
            response_sha256 = sha256_hex(raw.value.decode("utf-8", "replace"))
    payload_sha256 = request_payload(
        "coverage-decide", {"pass": pass_number, "responseSha256": response_sha256}
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "coverage-decide", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    record = document["coverageDecision"]
    escalation = (
        record["escalation"] if _is_record(record.get("escalation")) else escalation_record()
    )
    refusal = coverage_decision_refusal(document, escalation, pass_number)
    if refusal is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "coverage-decide",
            refusal.code,
            refusal.detail,
            created_at,
        )
    admitted = decision_pass(run_dir, document, pass_number, response_file)
    if isinstance(admitted, Failure):
        return refuse(admitted.code, admitted.detail)
    goal = goal_projection(document)
    if isinstance(goal, Failure):
        return refuse(goal.code, goal.detail)
    files = coverage_files(document)
    if isinstance(files, Failure):
        return refuse(files.code, files.detail)
    previous: Mapping[str, Any] = {}
    if pass_number == 2:
        previous = escalation["projections"][0] if escalation.get("projections") else {}
        if not _is_record(previous):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "coverage-decide",
                "INVALID_TRANSITION",
                "the second pass needs the state of the first one",
                created_at,
            )
    questions = pass_questions(
        {COVERAGE_QUESTION_ID: coverage_question(goal.value)}, document, pass_number
    )
    projected = coverage_state(document, files.value, questions, pass_number, admitted.value.budget)
    if isinstance(projected, Failure):
        return refuse(projected.code, projected.detail)
    projection = projection_document(projected.value)
    built = build_request(
        admitted.value.config.source,
        admitted.value.config.model,
        str(projection["state"]),
        questions,
        pass_number,
    )
    if isinstance(built, Failure):
        return refuse(built.code, built.detail)
    decided = decide(
        built.value, admitted.value.threshold, decision_transport(response_file, admitted.value.config)
    )
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    projections = list(escalation["projections"]) + [projection]
    stage = pass_two_stage(pass_number)
    updated = dict(record)
    updated["escalation"] = escalation_stage(escalation, stage, projections)
    if isinstance(decided, Failure):
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "coverage-decide",
            document["state"],
            "rejected",
            decided.code,
            None,
            "the output of pass "
            + str(pass_number)
            + " of the coverage question was not readable: "
            + decided.detail,
            (),
            created_at,
            updates={"attempts": attempts, "coverageDecision": updated},
            status=1,
        )
    evidence_doc = decided.value.as_document()
    outcome = scope_outcomes(
        document, (COVERAGE_QUESTION_ID,), pass_number, evidence_doc
    )[COVERAGE_QUESTION_ID]
    if outcome == "allow":
        allowed = dict(updated)
        allowed["status"] = "allowed"
        allowed["receiptRef"] = {"requestId": request_id, "revision": document["revision"] + 1}
        allowed["escalation"] = escalation_stage(escalation, "authorized", projections)
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "coverage-decide",
            document["state"],
            "advanced",
            None,
            None,
            "the seat allowed the coverage of the approved plan by the goal, so the run executes",
            (),
            created_at,
            updates={"attempts": attempts, "coverageDecision": allowed},
            decision=evidence_doc,
        )
    if outcome == "deny":
        denied = dict(updated)
        denied["status"] = "denied"
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "coverage-decide",
            "failed",
            "rejected",
            "CONFIRMATION_DENIED",
            None,
            "the seat denied the coverage of the approved plan by the goal, so the run closes before any check",
            (),
            created_at,
            updates={"attempts": attempts, "coverageDecision": denied, "verdict": "failed"},
            status=1,
            decision=evidence_doc,
        )
    stage = "resolution" if outcome == "escalate" else pass_two_stage(pass_number)
    updated["escalation"] = escalation_stage(escalation, stage, projections)
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "coverage-decide",
        document["state"],
        "rejected",
        "DECISION_PENDING",
        None,
        "pass "
        + str(pass_number)
        + " of the coverage question left the seat's answer to "
        + stage
        + ", and the run executes nothing yet",
        (),
        created_at,
        updates={"attempts": attempts, "coverageDecision": updated},
        status=1,
        decision=evidence_doc,
    )


def command_refactor_decide(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    candidates_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record one decision pass over the selection of the sealed refactor candidates."""
    if pass_number not in (1, 2):
        return refuse(None, "--pass takes 1 or 2, got " + repr(pass_number))
    return with_lock(
        run_dir,
        lambda directory: refactor_decide_locked(
            directory,
            pass_number,
            response_file,
            candidates_path,
            request_id,
            expected_revision,
            created_at,
        ),
    )


def refactor_candidates_sealed(
    run_dir: str,
    candidates_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Union[Pass[Optional[Dict[str, Any]]], Outcome]:
    """Return the document after sealing the candidate block of the first pass, or None when it is sealed."""
    current = read_document(run_dir)
    if isinstance(current, Failure):
        return refuse(current.code, current.detail)
    held = current.value
    if not _is_record(held):
        return refuse("STORE_INCONSISTENT", "the run directory holds no run document")
    stage = held.get("refactor")
    detect_id = request_id + REFACTOR_DETECT_SUFFIX
    if stored_receipt(held, request_id) is None and stored_receipt(held, detect_id) is None:
        conflict = revision_conflict(expected_revision, int(held["revision"]))
        if conflict is not None:
            return refuse(conflict.code, conflict.detail)
    if _is_record(stage) and stage.get("candidates") is not None:
        if stored_receipt(held, detect_id) is None:
            return Pass(held)
    sealed = refactor_detect_locked(
        run_dir, candidates_path, detect_id, expected_revision, created_at
    )
    if sealed.status != 0:
        return sealed
    reopened = read_document(run_dir)
    if isinstance(reopened, Failure):
        return refuse(reopened.code, reopened.detail)
    return Pass(reopened.value)


def refactor_decide_locked(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    candidates_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Decide one pass of the refactor selection under the lock, or return what stopped it."""
    revision = expected_revision
    detected: Optional[Outcome] = None
    if pass_number == 1:
        sealed = refactor_candidates_sealed(
            run_dir, candidates_path, request_id, expected_revision, created_at
        )
        if isinstance(sealed, Outcome):
            return sealed
        if sealed.value is not None:
            revision = int(sealed.value["revision"])
            detect_id = request_id + REFACTOR_DETECT_SUFFIX
            if stored_receipt(sealed.value, detect_id) is not None:
                detected = Outcome(0, stored_receipt(sealed.value, detect_id))
            stage_now = sealed.value.get("refactor")
            if not _is_record(stage_now) or stage_now.get("status") == "empty":
                return detected if detected is not None else refuse(
                    "INVALID_TRANSITION", "the refactor stage closed on an empty candidate block"
                )
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    stage, decision, ids, rows = refactor_stage_decision(document)
    response_sha256 = ""
    if response_file is not None:
        raw = read_bytes(response_file)
        if not isinstance(raw, Refusal):
            response_sha256 = sha256_hex(raw.value.decode("utf-8", "replace"))
    payload_sha256 = request_payload(
        "refactor-decide",
        {"pass": pass_number, "candidates": list(ids), "responseSha256": response_sha256},
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, revision, "refactor-decide", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    escalation = (
        decision["escalation"]
        if decision is not None and _is_record(decision.get("escalation"))
        else escalation_record()
    )
    settled = dict(decision.get("labels") or {}) if decision is not None else {}
    refusal = refactor_decision_refusal(document, stage, escalation, pass_number)
    if refusal is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-decide",
            refusal.code,
            refusal.detail,
            created_at,
        )
    open_ids = tuple(question_id for question_id in ids if question_id not in settled)
    admitted = decision_pass(run_dir, document, pass_number, response_file, REFACTOR_KIND)
    if isinstance(admitted, Failure):
        return refuse(admitted.code, admitted.detail)
    previous: Mapping[str, Any] = {}
    if pass_number == 2:
        previous = escalation["projections"][0] if escalation.get("projections") else {}
        if not _is_record(previous):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "refactor-decide",
                "INVALID_TRANSITION",
                "the second pass needs the state of the first one",
                created_at,
            )
    files = (refactor_candidates_file(rows),)
    sealed = refactor_stage_ranges(document, stage)
    if isinstance(sealed, Failure):
        return refuse(sealed.code, sealed.detail)
    ranges = sealed.value
    if pass_number == 2:
        several = len(repositories(document)) > 1
        for row in ranges:
            repository = repository_named(document, str(row["repo"]))
            if isinstance(repository, Failure):
                return refuse(repository.code, repository.detail)
            ranged = refactor_range_files(
                str(row["diffSpec"]),
                SubprocessGitRunner(str(repository.value["dir"])),
                str(row["repo"]) + "/" if several else "",
            )
            if isinstance(ranged, Failure):
                return reject_transition(
                    run_dir,
                    document,
                    request_id,
                    payload_sha256,
                    "refactor-decide",
                    ranged.code,
                    ranged.detail,
                    created_at,
                )
            files = files + ranged.value
    questions = pass_questions(refactor_questions(open_ids, rows), document, pass_number)
    projected = refactor_state(
        document, ranges, files, admitted.value.budget, questions, pass_number
    )
    if isinstance(projected, Failure):
        return refuse(projected.code, projected.detail)
    projection = projection_document(projected.value)
    built = build_request(
        admitted.value.config.source,
        admitted.value.config.model,
        str(projection["state"]),
        questions,
        pass_number,
    )
    if isinstance(built, Failure):
        return refuse(built.code, built.detail)
    decided = decide(
        built.value, admitted.value.threshold, decision_transport(response_file, admitted.value.config)
    )
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    projections = list(escalation["projections"]) + [projection]
    asked = tuple(questions)
    held = dict(stage)
    if isinstance(decided, Failure):
        held["decision"] = plan_decision_document(
            ids, settled, False, escalation_stage(escalation, pass_two_stage(pass_number), projections)
        )
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-decide",
            document["state"],
            "rejected",
            decided.code,
            None,
            "the output of pass "
            + str(pass_number)
            + " of the selection was not readable: "
            + decided.detail,
            (),
            created_at,
            updates={"attempts": attempts, "refactor": held},
            status=1,
        )
    evidence_doc = decided.value.as_document()
    outcomes = scope_outcomes(document, asked, pass_number, evidence_doc)
    settled.update(
        {question_id: outcome for question_id, outcome in outcomes.items() if outcome != "pending"}
    )
    unresolved = tuple(question_id for question_id in asked if question_id not in settled)
    escalated = tuple(question_id for question_id in ids if settled.get(question_id) == "escalate")
    closed = not unresolved and not escalated
    stage_name = "resolution" if escalated else pass_two_stage(pass_number)
    record = escalation_stage(
        escalation, "authorized" if closed else stage_name, projections
    )
    held["decision"] = plan_decision_document(ids, settled, closed, record)
    if closed:
        return commit_refactor_selection(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "refactor-decide",
            held,
            refactor_selection(ids, settled),
            created_at,
            attempts=attempts,
            decision=evidence_doc,
        )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "refactor-decide",
        document["state"],
        "rejected",
        "DECISION_PENDING",
        None,
        "pass "
        + str(pass_number)
        + " left "
        + str(len(unresolved))
        + " candidate(s) open and "
        + record["stage"]
        + " answers them",
        (),
        created_at,
        updates={"attempts": attempts, "refactor": held},
        status=1,
        decision=evidence_doc,
    )


def command_plan_decide(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Close one pass of the single batch of plan questions."""
    if pass_number not in (1, 2):
        return refuse(None, "--pass takes 1 or 2, got " + repr(pass_number))
    return with_lock(
        run_dir,
        lambda directory: plan_decide_locked(
            directory, pass_number, response_file, request_id, expected_revision, created_at
        ),
    )


def plan_decide_locked(
    run_dir: str,
    pass_number: int,
    response_file: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Close one pass of the plan batch under the lock, or return what stopped it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    ids = tuple(document["request"].get("planQuestions") or ())
    response_sha256 = ""
    if response_file is not None:
        raw = read_bytes(response_file)
        if not isinstance(raw, Refusal):
            response_sha256 = sha256_hex(raw.value.decode("utf-8", "replace"))
    payload_sha256 = request_payload(
        "plan-decide",
        {"pass": pass_number, "planQuestions": list(ids), "responseSha256": response_sha256},
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "plan-decide", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    decision = document.get("planDecision")
    decision = decision if _is_record(decision) else None
    escalation = (
        decision["escalation"]
        if decision is not None and _is_record(decision.get("escalation"))
        else escalation_record()
    )
    settled = dict(decision.get("labels") or {}) if decision is not None else {}
    if not ids:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "plan-decide",
            "INVALID_TRANSITION",
            "the run declares no plan question",
            created_at,
        )
    refusal = plan_decision_refusal(document, decision, escalation, pass_number)
    if refusal is not None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "plan-decide",
            refusal.code,
            refusal.detail,
            created_at,
        )
    paths = plan_batch_paths(document)
    if isinstance(paths, Failure):
        return reject_transition(
            run_dir, document, request_id, payload_sha256, "plan-decide", paths.code, paths.detail, created_at
        )
    open_ids = tuple(question_id for question_id in ids if question_id not in settled)
    admitted = decision_pass(run_dir, document, pass_number, response_file)
    if isinstance(admitted, Failure):
        return refuse(admitted.code, admitted.detail)
    previous: Mapping[str, Any] = {}
    if pass_number == 2:
        previous = escalation["projections"][0] if escalation.get("projections") else {}
        if not _is_record(previous):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "plan-decide",
                "INVALID_TRANSITION",
                "the second pass needs the state of the first one",
                created_at,
            )
    files = plan_diff(document, paths.value)
    if isinstance(files, Failure):
        return refuse(files.code, files.detail)
    asked = plan_questions(open_ids, document, paths.value)
    if isinstance(asked, Failure):
        return refuse(asked.code, asked.detail)
    questions = pass_questions(asked, document, pass_number)
    projected = plan_state(
        document, paths.value, files, admitted.value.budget, questions, pass_number
    )
    if isinstance(projected, Failure):
        return refuse(projected.code, projected.detail)
    projection = projection_document(projected.value)
    built = build_request(
        admitted.value.config.source,
        admitted.value.config.model,
        str(projection["state"]),
        questions,
        pass_number,
    )
    if isinstance(built, Failure):
        return refuse(built.code, built.detail)
    decided = decide(
        built.value, admitted.value.threshold, decision_transport(response_file, admitted.value.config)
    )
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    projections = list(escalation["projections"]) + [projection]
    asked = tuple(questions)
    if isinstance(decided, Failure):
        record = escalation_stage(escalation, pass_two_stage(pass_number), projections)
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "plan-decide",
            document["state"],
            "rejected",
            decided.code,
            None,
            "the output of pass " + str(pass_number) + " of the plan batch was not readable: " + decided.detail,
            (),
            created_at,
            updates={
                "attempts": attempts,
                "planDecision": plan_decision_document(ids, settled, False, record),
            },
            status=1,
        )
    evidence = decided.value
    evidence_doc = evidence.as_document()
    outcomes = scope_outcomes(document, asked, pass_number, evidence_doc)
    settled.update(
        {question_id: outcome for question_id, outcome in outcomes.items() if outcome != "pending"}
    )
    unresolved = tuple(question_id for question_id in asked if question_id not in settled)
    escalated = tuple(question_id for question_id in ids if settled.get(question_id) == "escalate")
    closed = not unresolved and not escalated
    stage = "resolution" if escalated else pass_two_stage(pass_number)
    record = escalation_stage(escalation, "authorized" if closed else stage, projections)
    if closed:
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "plan-decide",
            document["state"],
            "advanced",
            None,
            None,
            "the batch of plan questions is closed by pass " + str(pass_number),
            (),
            created_at,
            updates={
                "attempts": attempts,
                "planDecision": plan_decision_document(ids, settled, True, record),
            },
            decision=evidence_doc,
        )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "plan-decide",
        document["state"],
        "rejected",
        "DECISION_PENDING",
        None,
        "pass "
        + str(pass_number)
        + " left "
        + str(len(unresolved))
        + " plan question(s) open and "
        + record["stage"]
        + " answers them",
        (),
        created_at,
        updates={
            "attempts": attempts,
            "planDecision": plan_decision_document(ids, settled, False, record),
        },
        status=1,
        decision=evidence_doc,
    )


def recorded_votes(document: Mapping[str, Any], question_id: str) -> Tuple[Vote, ...]:
    """Return every vote the receipts of one run recorded for one question, in revision order."""
    votes: List[Vote] = []
    for receipt in document["receipts"]:
        if not _is_record(receipt):
            continue
        votes.extend(decision_votes(receipt.get("decision"), question_id))
    return tuple(votes)


@dataclass(frozen=True)
class Discrepancy:
    """What one scope owes to the coordinator: the escalation it waits on and the questions in dispute."""

    escalation: Mapping[str, Any]
    ids: Tuple[str, ...]
    ids_all: Tuple[str, ...]
    settled: Mapping[str, str]


def disputed_questions(
    ids: Sequence[str], settled: Mapping[str, str], escalation: Mapping[str, Any]
) -> Tuple[str, ...]:
    """Return the questions a batch owes the coordinator: the ones a pass split, and the ones the analyst left open."""
    resolution = escalation.get("stage") == "resolution"
    return tuple(
        question_id
        for question_id in ids
        if settled.get(question_id) == "escalate" or (resolution and question_id not in settled)
    )


def discrepancy_of(document: Mapping[str, Any], scope: str) -> Union[Pass[Discrepancy], Failure]:
    """Return the discrepancy one scope recorded, or the refusal of a scope that holds none."""
    if scope == "operation":
        resolved = pending_operation_of(document)
        if isinstance(resolved, Failure):
            return resolved
        operation, pending = resolved.value
        escalation = (
            pending.get("escalation") if _is_record(pending.get("escalation")) else escalation_record()
        )
        ids = (operation.operationId,) if escalation.get("stage") == "resolution" else ()
        return Pass(Discrepancy(escalation, ids, (operation.operationId,), {}))
    if scope == "coverage":
        record = document.get("coverageDecision")
        if not _is_record(record):
            return Failure("STORE_INCONSISTENT", "the run document carries no coverage decision")
        escalation = (
            record.get("escalation") if _is_record(record.get("escalation")) else escalation_record()
        )
        ids = (COVERAGE_QUESTION_ID,) if escalation.get("stage") == "resolution" else ()
        return Pass(Discrepancy(escalation, ids, (COVERAGE_QUESTION_ID,), {}))
    if scope == "plan":
        decision = document.get("planDecision")
        ids = tuple(document["request"].get("planQuestions") or ())
        settled = dict(decision.get("labels") or {}) if _is_record(decision) else {}
        escalation = (
            decision["escalation"]
            if _is_record(decision) and _is_record(decision.get("escalation"))
            else escalation_record()
        )
        disputed = disputed_questions(ids, settled, escalation)
        return Pass(Discrepancy(escalation, disputed, ids, settled))
    stage, decision, ids, rows = refactor_stage_decision(document)
    settled = dict(decision.get("labels") or {}) if decision is not None else {}
    escalation = (
        decision["escalation"]
        if decision is not None and _is_record(decision.get("escalation"))
        else escalation_record()
    )
    disputed = disputed_questions(ids, settled, escalation)
    return Pass(Discrepancy(escalation, disputed, ids, settled))


def resolution_document(
    document: Mapping[str, Any],
    disputed: Sequence[str],
    label: str,
    reason: str,
    reason_sha256: str,
    created_at: str,
) -> Dict[str, Any]:
    """Return the resolution of the coordinator as the receipt seals it: both votes, the label and the reason."""
    return {
        "source": "coordinator",
        "label": label,
        "labels": {question_id: label for question_id in disputed},
        "votes": {
            question_id: [
                vote.as_document() for vote in recorded_votes(document, question_id)
            ]
            for question_id in disputed
        },
        "reason": reason,
        "reasonSha256": reason_sha256,
        "recordedAt": created_at,
    }


def command_decision_resolve(
    run_dir: str,
    scope: str,
    label: str,
    reason_path: str,
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record the decision of the coordinator over the questions one scope holds in dispute."""
    if scope not in ("plan", "operation", "coverage", "refactor"):
        return refuse(None, "--scope takes plan, operation, coverage or refactor, got " + repr(scope))
    if label not in VOTE_LABELS:
        return refuse(None, "--label takes allow or deny, got " + repr(label))
    return with_lock(
        run_dir,
        lambda directory: decision_resolve_locked(
            directory, scope, label, reason_path, request_id, expected_revision, created_at
        ),
    )


def decision_resolve_locked(
    run_dir: str,
    scope: str,
    label: str,
    reason_path: str,
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Settle one discrepancy under the lock, or return the rejection that refuses the resolution."""
    reason = read_text(reason_path, "the reason of the resolution")
    if isinstance(reason, Refusal):
        return refuse(reason.code, reason.detail)
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    reason_sha256 = sha256_hex(reason.value)
    payload_sha256 = request_payload(
        "decision-resolve",
        {"scope": scope, "label": label, "reasonSha256": reason_sha256},
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "decision-resolve", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    found = discrepancy_of(document, scope)
    if isinstance(found, Failure):
        return reject_transition(
            run_dir, document, request_id, payload_sha256, "decision-resolve",
            found.code, found.detail, created_at,
        )
    discrepancy = found.value
    if not discrepancy.ids:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-resolve",
            "INVALID_TRANSITION",
            "the " + scope + " holds no discrepancy to resolve: its escalation is at "
            + str(discrepancy.escalation.get("stage")),
            created_at,
        )
    resolution = resolution_document(
        document, discrepancy.ids, label, reason.value, reason_sha256, created_at
    )
    projections = discrepancy.escalation.get("projections") or []
    if scope == "operation":
        operation, pending = pending_operation_of(document).value
        guard_doc = pending.get("guard")
        updated = dict(pending)
        updated["decisions"] = list(pending.get("decisions") or []) + [resolution]
        updated["escalation"] = escalation_stage(discrepancy.escalation, "authorized", projections)
        if label == "allow":
            updated["intent"] = operation_intent(operation, pending, payload_sha256, created_at)
            return commit_transition(
                run_dir, document, request_id, payload_sha256, "decision-resolve",
                document["state"], "advanced", None, guard_doc,
                "the coordinator allowed the operation and its execution intent was recorded",
                (), created_at,
                updates={"pendingOperation": updated},
                operation=operation_evidence(
                    operation, "allowed", payload_sha256, pending["frozenSha256"], "",
                    "allowed by the coordinator",
                ),
                decision=resolution,
            )
        return commit_transition(
            run_dir, document, request_id, payload_sha256, "decision-resolve",
            "failed", "rejected", "CONFIRMATION_DENIED", guard_doc,
            "the coordinator denied the operation, so its mandatory effect never runs",
            (), created_at,
            updates={"pendingOperation": updated, "verdict": "failed"},
            status=1,
            operation=operation_evidence(
                operation, "denied", payload_sha256, pending["frozenSha256"], "",
                "denied by the coordinator",
            ),
            decision=resolution,
        )
    if scope == "coverage":
        held = dict(document["coverageDecision"])
        held["escalation"] = escalation_stage(discrepancy.escalation, "authorized", projections)
        if label == "allow":
            held["status"] = "allowed"
            held["receiptRef"] = {"requestId": request_id, "revision": document["revision"] + 1}
            return commit_transition(
                run_dir, document, request_id, payload_sha256, "decision-resolve",
                document["state"], "advanced", None, None,
                "the coordinator allowed the coverage of the approved plan by the goal, so the run executes",
                (), created_at,
                updates={"coverageDecision": held},
                decision=resolution,
            )
        held["status"] = "denied"
        return commit_transition(
            run_dir, document, request_id, payload_sha256, "decision-resolve",
            "failed", "rejected", "CONFIRMATION_DENIED", None,
            "the coordinator denied the coverage of the approved plan by the goal, so the run closes before any check",
            (), created_at,
            updates={"coverageDecision": held, "verdict": "failed"},
            status=1,
            decision=resolution,
        )
    settled = dict(discrepancy.settled)
    settled.update({question_id: label for question_id in discrepancy.ids})
    closed = all(
        question_id in settled and settled[question_id] != "escalate"
        for question_id in discrepancy.ids_all
    )
    record = escalation_stage(
        discrepancy.escalation,
        "authorized" if closed else pass_two_stage(2),
        projections,
    )
    batch = plan_decision_document(discrepancy.ids_all, settled, closed, record)
    if scope == "plan":
        if closed:
            return commit_transition(
                run_dir, document, request_id, payload_sha256, "decision-resolve",
                document["state"], "advanced", None, None,
                "the coordinator resolved the discrepancy of the plan batch and closed it",
                (), created_at,
                updates={"planDecision": batch},
                decision=resolution,
            )
        return commit_transition(
            run_dir, document, request_id, payload_sha256, "decision-resolve",
            document["state"], "rejected", "DECISION_PENDING", None,
            "the coordinator resolved the discrepancy of the plan batch, which still waits on "
            + record["stage"],
            (), created_at,
            updates={"planDecision": batch},
            status=1,
            decision=resolution,
        )
    held_stage = dict(document["refactor"])
    held_stage["decision"] = batch
    if closed:
        return commit_refactor_selection(
            run_dir, document, request_id, payload_sha256, "decision-resolve",
            held_stage, refactor_selection(discrepancy.ids_all, settled), created_at,
            decision=resolution,
        )
    return commit_transition(
        run_dir, document, request_id, payload_sha256, "decision-resolve",
        document["state"], "rejected", "DECISION_PENDING", None,
        "the coordinator resolved the discrepancy of the selection, which still waits on "
        + record["stage"],
        (), created_at,
        updates={"refactor": held_stage},
        status=1,
        decision=resolution,
    )


def command_decision_analyst(
    run_dir: str,
    scope: str,
    recommendation_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record the recommendation of the analyst over the questions a scope holds open."""
    if scope not in ("plan", "operation", "coverage", "refactor"):
        return refuse(None, "--scope takes plan, operation, coverage or refactor, got " + repr(scope))
    return with_lock(
        run_dir,
        lambda directory: analyst_locked(
            directory, scope, recommendation_path, request_id, expected_revision, created_at
        ),
    )


def analyst_locked(
    run_dir: str,
    scope: str,
    recommendation_path: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record one analyst recommendation under the lock, or return what stopped it."""
    if recommendation_path is None:
        return refuse(
            None, "--recommendation is required to record the analyst recommendation"
        )
    recommendation = read_text(recommendation_path, "the analyst recommendation")
    if isinstance(recommendation, Refusal):
        return refuse(recommendation.code, recommendation.detail)
    recommendation_sha256 = sha256_hex(recommendation.value)
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    if scope == "operation":
        return analyst_operation(document, run_dir, recommendation, request_id, expected_revision, created_at)
    if scope == "coverage":
        return analyst_coverage(document, run_dir, recommendation, request_id, expected_revision, created_at)
    if scope == "refactor":
        return analyst_refactor(document, run_dir, recommendation, request_id, expected_revision, created_at)
    return analyst_plan(document, run_dir, recommendation, request_id, expected_revision, created_at)


def analyst_operation(
    document: Mapping[str, Any],
    run_dir: str,
    recommendation: Pass[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record the analyst rows of the operation the first two passes left open."""
    resolved = pending_operation_of(document)
    if isinstance(resolved, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            request_payload("decision-analyst", {"scope": "operation"}),
            "decision-analyst",
            resolved.code,
            resolved.detail,
            created_at,
        )
    operation, pending = resolved.value
    recommendation_sha256 = sha256_hex(recommendation.value)
    payload_sha256 = request_payload(
        "decision-analyst",
        {
            "scope": "operation",
            "operationId": operation.operationId,
            "frozenSha256": pending.get("frozenSha256"),
            "recommendationSha256": recommendation_sha256,
        },
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "decision-analyst", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    guard_doc = pending.get("guard")
    escalation = (
        pending.get("escalation") if _is_record(pending.get("escalation")) else escalation_record()
    )
    if pending.get("result") is not None or escalation.get("stage") != "analyst":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            "INVALID_TRANSITION",
            "no question of the operation is open for an analyst: the escalation is at "
            + str(escalation.get("stage")),
            created_at,
            guard=guard_doc,
        )
    if document["state"] != pending.get("state"):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            "INVALID_TRANSITION",
            "the operation was opened in " + str(pending.get("state")) + " and the run is " + document["state"],
            created_at,
            guard=guard_doc,
        )
    rows = read_recommendation(recommendation.value, (operation.operationId,))
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    if isinstance(rows, Failure):
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            document["state"],
            "rejected",
            rows.code,
            guard_doc,
            "the analyst recommendation is not readable: " + rows.detail,
            (),
            created_at,
            updates={"attempts": attempts},
            status=1,
        )
    labels = analyst_labels(rows.value)
    analyst_doc = analyst_document(rows.value, labels, recommendation_sha256, created_at)
    label = settled_label(labels)
    updated = dict(pending)
    updated["decisions"] = list(pending.get("decisions") or []) + [analyst_doc]
    record = escalation_stage(escalation, "authorized", escalation["projections"])
    record["analyst"] = analyst_doc
    if label == "allow":
        updated["escalation"] = record
        updated["intent"] = operation_intent(operation, pending, recommendation_sha256, created_at)
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            document["state"],
            "advanced",
            None,
            guard_doc,
            "the analyst allowed the operation with verified evidence and its execution intent was recorded",
            (),
            created_at,
            updates={"attempts": attempts, "pendingOperation": updated},
            operation=operation_evidence(
                operation, "allowed", payload_sha256, pending["frozenSha256"], "", "allowed by the analyst"
            ),
            decision=analyst_doc,
        )
    if label == "deny":
        updated["escalation"] = record
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            "failed",
            "rejected",
            "CONFIRMATION_DENIED",
            guard_doc,
            "the analyst denied the operation, so its mandatory effect never runs",
            (),
            created_at,
            updates={"attempts": attempts, "pendingOperation": updated, "verdict": "failed"},
            status=1,
            operation=operation_evidence(
                operation, "denied", payload_sha256, pending["frozenSha256"], "", "denied by the analyst"
            ),
            decision=analyst_doc,
        )
    stop = analyst_unsettled("operation", (operation.operationId,))
    record = escalation_stage(escalation, stop.stage, escalation["projections"])
    record["analyst"] = analyst_doc
    updated["escalation"] = record
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "decision-analyst",
        document["state"],
        "rejected",
        stop.code,
        guard_doc,
        stop.detail,
        (),
        created_at,
        updates={"attempts": attempts, "pendingOperation": updated},
        status=1,
        operation=operation_evidence(
            operation,
            "pending",
            payload_sha256,
            pending["frozenSha256"],
            "",
            "the coordinator resolves the operation",
        ),
        decision=analyst_doc,
    )


def analyst_coverage(
    document: Mapping[str, Any],
    run_dir: str,
    recommendation: Pass[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record the analyst rows of the coverage question the first two passes left open."""
    record = document.get("coverageDecision") if _is_record(document.get("coverageDecision")) else None
    escalation = (
        record["escalation"]
        if record is not None and _is_record(record.get("escalation"))
        else escalation_record()
    )
    recommendation_sha256 = sha256_hex(recommendation.value)
    payload_sha256 = request_payload(
        "decision-analyst",
        {
            "scope": "coverage",
            "goalSha256": document["goalSha256"],
            "planSha256": document["approvedPlanSha256"],
            "recommendationSha256": recommendation_sha256,
        },
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "decision-analyst", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if record is None or escalation.get("stage") != "analyst":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            "INVALID_TRANSITION",
            "the coverage question is not open for an analyst: it is at "
            + str(escalation.get("stage")),
            created_at,
        )
    rows = read_recommendation(recommendation.value, (COVERAGE_QUESTION_ID,))
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    if isinstance(rows, Failure):
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            document["state"],
            "rejected",
            rows.code,
            None,
            "the analyst recommendation is not readable: " + rows.detail,
            (),
            created_at,
            updates={"attempts": attempts},
            status=1,
        )
    labels = analyst_labels(rows.value)
    analyst_doc = analyst_document(rows.value, labels, recommendation_sha256, created_at)
    answered = dict(escalation)
    answered["analyst"] = analyst_doc
    held = dict(record)
    label = settled_label(labels)
    if label == "allow":
        held["status"] = "allowed"
        held["receiptRef"] = {"requestId": request_id, "revision": document["revision"] + 1}
        held["escalation"] = escalation_stage(
            answered, "authorized", escalation["projections"]
        )
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            document["state"],
            "advanced",
            None,
            None,
            "the analyst allowed the coverage of the approved plan by the goal with verified evidence, so the run executes",
            (),
            created_at,
            updates={"attempts": attempts, "coverageDecision": held},
            decision=analyst_doc,
        )
    held["escalation"] = answered
    if label == "deny":
        held["status"] = "denied"
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            "failed",
            "rejected",
            "CONFIRMATION_DENIED",
            None,
            "the analyst denied the coverage of the approved plan by the goal, so the run closes before any check",
            (),
            created_at,
            updates={"attempts": attempts, "coverageDecision": held, "verdict": "failed"},
            status=1,
            decision=analyst_doc,
        )
    stop = analyst_unsettled("coverage", (COVERAGE_QUESTION_ID,))
    held["escalation"] = escalation_stage(answered, stop.stage, escalation["projections"])
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "decision-analyst",
        document["state"],
        "rejected",
        stop.code,
        None,
        stop.detail,
        (),
        created_at,
        updates={"attempts": attempts, "coverageDecision": held},
        status=1,
        decision=analyst_doc,
    )


def analyst_refactor(
    document: Mapping[str, Any],
    run_dir: str,
    recommendation: Pass[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record the analyst rows of the refactor selection the two passes left open."""
    stage, decision, ids, _ = refactor_stage_decision(document)
    escalation = (
        decision["escalation"]
        if decision is not None and _is_record(decision.get("escalation"))
        else escalation_record()
    )
    settled = dict(decision.get("labels") or {}) if decision is not None else {}
    pending_ids = tuple(question_id for question_id in ids if question_id not in settled)
    recommendation_sha256 = sha256_hex(recommendation.value)
    payload_sha256 = request_payload(
        "decision-analyst",
        {
            "scope": REFACTOR_KIND,
            "candidates": list(ids),
            "recommendationSha256": recommendation_sha256,
        },
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "decision-analyst", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if stage is None or escalation.get("stage") != "analyst" or not pending_ids:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            "INVALID_TRANSITION",
            "no refactor candidate is open for an analyst: the selection is at "
            + str(escalation.get("stage")),
            created_at,
        )
    rows = read_recommendation(recommendation.value, pending_ids)
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    if isinstance(rows, Failure):
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            document["state"],
            "rejected",
            rows.code,
            None,
            "the analyst recommendation is not readable: " + rows.detail,
            (),
            created_at,
            updates={"attempts": attempts},
            status=1,
        )
    labels = analyst_labels(rows.value)
    analyst_doc = analyst_document(rows.value, labels, recommendation_sha256, created_at)
    settled.update(labels)
    unresolved = tuple(question_id for question_id in pending_ids if question_id not in labels)
    closed = not unresolved
    stop = None if closed else analyst_unsettled(REFACTOR_KIND, unresolved)
    record = escalation_stage(
        escalation, "authorized" if stop is None else stop.stage, escalation["projections"]
    )
    record["analyst"] = analyst_doc
    held = dict(stage)
    held["decision"] = plan_decision_document(ids, settled, closed, record)
    if closed:
        return commit_refactor_selection(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            held,
            refactor_selection(ids, settled),
            created_at,
            attempts=attempts,
            decision=analyst_doc,
        )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "decision-analyst",
        document["state"],
        "advanced" if closed else "rejected",
        None if stop is None else stop.code,
        None,
        "the analyst answered the refactor candidates the two passes left open"
        if stop is None
        else stop.detail,
        (),
        created_at,
        updates={"attempts": attempts, "refactor": held},
        status=0 if closed else 1,
        decision=analyst_doc,
    )


def analyst_plan(
    document: Mapping[str, Any],
    run_dir: str,
    recommendation: Pass[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Record the analyst rows of the plan questions the first two passes left open."""
    ids = tuple(document["request"].get("planQuestions") or ())
    decision = document.get("planDecision") if _is_record(document.get("planDecision")) else None
    escalation = (
        decision["escalation"]
        if decision is not None and _is_record(decision.get("escalation"))
        else escalation_record()
    )
    settled = dict(decision.get("labels") or {}) if decision is not None else {}
    pending_ids = tuple(question_id for question_id in ids if question_id not in settled)
    recommendation_sha256 = sha256_hex(recommendation.value)
    payload_sha256 = request_payload(
        "decision-analyst",
        {"scope": "plan", "planQuestions": list(ids), "recommendationSha256": recommendation_sha256},
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "decision-analyst", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if escalation.get("stage") != "analyst" or not pending_ids:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            "INVALID_TRANSITION",
            "no plan question is open for an analyst: the batch is at " + str(escalation.get("stage")),
            created_at,
        )
    rows = read_recommendation(recommendation.value, pending_ids)
    attempts = dict(document["attempts"])
    attempts["decision"] += 1
    if isinstance(rows, Failure):
        return commit_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "decision-analyst",
            document["state"],
            "rejected",
            rows.code,
            None,
            "the analyst recommendation is not readable: " + rows.detail,
            (),
            created_at,
            updates={"attempts": attempts},
            status=1,
        )
    labels = analyst_labels(rows.value)
    analyst_doc = analyst_document(rows.value, labels, recommendation_sha256, created_at)
    settled.update(labels)
    unresolved = tuple(question_id for question_id in pending_ids if question_id not in labels)
    closed = not unresolved
    stop = None if closed else analyst_unsettled("plan", unresolved)
    record = escalation_stage(
        escalation, "authorized" if stop is None else stop.stage, escalation["projections"]
    )
    record["analyst"] = analyst_doc
    record_document = plan_decision_document(ids, settled, closed, record)
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "decision-analyst",
        document["state"],
        "advanced" if closed else "rejected",
        None if stop is None else stop.code,
        None,
        "the analyst answered the plan questions the two passes left open"
        if stop is None
        else stop.detail,
        (),
        created_at,
        updates={"attempts": attempts, "planDecision": record_document},
        status=0 if closed else 1,
        decision=analyst_doc,
    )


def commit_descriptor(title: str) -> str:
    """Return the descriptor of a commit subject, cut to sixty bytes at a word boundary."""
    encoded = title.encode("utf-8")
    if len(encoded) <= COMMIT_DESCRIPTOR_MAX_BYTES:
        return title
    cut = encoded[:COMMIT_DESCRIPTOR_MAX_BYTES].decode("utf-8", errors="ignore")
    space = cut.rfind(" ")
    return (cut[:space] if space > 0 else cut).strip()


def commit_message(
    document: Mapping[str, Any], request_id: str, number: Optional[int] = None
) -> str:
    """Return the subject of the direct commit: its step, its descriptor and the request marker."""
    wanted = current_step_number(document) if number is None else number
    sealed = sealed_step(document, wanted)
    action = ""
    if isinstance(sealed, Pass):
        entry = sealed.value.get("action")
        action = entry if isinstance(entry, str) else ""
    return (
        "atelier: step "
        + str(wanted)
        + " "
        + (commit_descriptor(action) or "the approved step")
        + " ["
        + request_id
        + "]"
    )


def commit_paths(
    git: GitRunner, paths: Tuple[str, ...], message: str
) -> Union[Pass[str], Failure]:
    """Prepare exactly the measured paths and commit them once on the run branch."""
    staged = staged_paths(git)
    if isinstance(staged, Failure):
        return staged
    foreign = tuple(path for path in staged.value if path not in paths)
    if foreign:
        return Failure(
            "WORKSPACE_MISMATCH",
            "the index holds paths the attempt did not measure: " + ", ".join(foreign),
        )
    added = git.run(("add", "--") + paths)
    if added.status != 0:
        return Failure(
            "WORKSPACE_MISMATCH", "git add exited " + str(added.status) + ": " + added.stderr.strip()
        )
    prepared = staged_paths(git)
    if isinstance(prepared, Failure):
        return prepared
    if tuple(sorted(prepared.value)) != tuple(sorted(paths)):
        return Failure(
            "WORKSPACE_MISMATCH",
            "the prepared paths are "
            + ", ".join(prepared.value)
            + " and the measured ones are "
            + ", ".join(paths),
        )
    committed = git.run(("commit", "-q", "-m", message, "--") + paths)
    if committed.status != 0:
        return Failure(
            "WORKSPACE_MISMATCH",
            "git commit exited " + str(committed.status) + ": " + committed.stderr.strip(),
        )
    return repository_head(git)


def commit_repository(
    document: Mapping[str, Any], name: Optional[str]
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the repository one commit is taken on: the named one, or the only declared one."""
    if name is not None:
        return repository_named(document, name)
    repository = one_declared_repository(document)
    if isinstance(repository, Failure):
        return Failure(
            "STORE_INCONSISTENT",
            "the run declares "
            + str(len(repositories(document)))
            + " repositories and the commit names none: --repo names the one it commits",
        )
    return repository


def attempt_tree(attempt: Any, repository: str) -> Optional[Mapping[str, Any]]:
    """Return the tree identity one attempt sealed for one repository, or None."""
    if not _is_record(attempt):
        return None
    trees = attempt.get("trees")
    if _is_record(trees):
        tree = trees.get(repository)
        return tree if _is_record(tree) else None
    tree = attempt.get("tree")
    return tree if _is_record(tree) else None


def attempt_base_head(attempt: Mapping[str, Any], repository: str) -> str:
    """Return the base head one attempt sealed for one repository."""
    base_heads = attempt.get("baseHeads")
    if _is_record(base_heads) and isinstance(base_heads.get(repository), str):
        return str(base_heads[repository])
    base = attempt.get("baseHead")
    return base if isinstance(base, str) else ""


def remeasured_tree(
    document: Mapping[str, Any], git: GitRunner, repository: str
) -> Union[Pass[Dict[str, Any]], Failure]:
    """Return the identity of one repository's tree of the open attempt, measured again without its check."""
    named = repository_named(document, repository)
    if isinstance(named, Failure):
        return named
    attempt = document["attempt"]
    if not _is_record(attempt):
        return Failure("STORE_INCONSISTENT", "the run carries no attempt to measure")
    ticket = attempt_ticket(
        attempt, None if isinstance(attempt_repositories(attempt), Failure) else repository
    )
    if isinstance(ticket, Failure):
        return Failure(ticket.code, ticket.detail)
    sealed = attempt_tree(attempt, repository)
    base = attempt_base_head(attempt, repository)
    head = sealed.get("head") if _is_record(sealed) else None
    measured = evaluate_workspace(
        WorkspaceInput(
            WorkspaceRecord(
                str(named.value["branch"]),
                head if isinstance(head, str) else base,
            ),
            base,
            BaselineEvidence(ticket.value.check.argv, Exit(0)),
        ),
        git,
    )
    if not measured.ok:
        error = measured.error[0]
        return Failure(error.code, error.detail)
    status = repository_status(git)
    if isinstance(status, Failure):
        return status
    evidence = measured.value
    return Pass(
        {
            "base": base,
            "head": evidence.head,
            "diffSha256": sha256_hex(evidence.patch),
            "paths": list(sorted(set(evidence.changedFiles) | set(evidence.untrackedFiles))),
            "checkSha256": sealed_check_fingerprint(ticket.value.check, str(named.value["dir"])),
            "clean": status.value == "",
        }
    )


def moved_tree_detail(
    sealed: Mapping[str, Any], measured: Mapping[str, Any]
) -> Optional[str]:
    """Return the field the measured tree no longer matches, or None when it is the sealed one."""
    for field in TREE_IDENTITY_FIELDS:
        left = sealed.get(field)
        right = measured.get(field)
        if field == "paths":
            left = list(left) if isinstance(left, (list, tuple)) else left
            right = list(right) if isinstance(right, (list, tuple)) else right
        if left != right:
            return (
                "the tree is not the one the guard sealed: "
                + field
                + " is "
                + repr(right)
                + " and the attempt sealed "
                + repr(left)
            )
    return None


def unmeasured_paths_detail(
    sealed: Mapping[str, Any], measured: Mapping[str, Any]
) -> Optional[str]:
    """Return the paths the measured tree names and the sealed tree never measured, or None."""
    sealed_paths = tuple(path for path in sealed.get("paths") or [] if isinstance(path, str))
    fresh = tuple(
        path
        for path in measured.get("paths") or []
        if isinstance(path, str) and path not in sealed_paths
    )
    if not fresh:
        return None
    return "the measured tree names paths the attempt did not measure: " + ", ".join(fresh)


def step_commit_receipts(step: Mapping[str, Any]) -> Tuple[Mapping[str, Any], ...]:
    """Return the commit receipts one sealed step of the attempt carries."""
    receipts = step.get("commitReceipts")
    if not isinstance(receipts, list):
        return ()
    return tuple(row for row in receipts if _is_record(row))


def step_receipt_for(step: Mapping[str, Any], repository: str) -> Optional[Mapping[str, Any]]:
    """Return the commit receipt one sealed step carries for one repository, or None."""
    for row in step_commit_receipts(step):
        if row.get("repo") == repository and row.get("requestId"):
            return row
    return None


def step_receipts_with(
    step: Mapping[str, Any], receipt: Mapping[str, Any]
) -> List[Dict[str, Any]]:
    """Return the commit receipts of one sealed step with the receipt of a repository appended once."""
    rows = [
        dict(row)
        for row in step_commit_receipts(step)
        if row.get("repo") != receipt.get("repo")
    ]
    rows.append(dict(receipt))
    return rows


def commit_step(
    attempt: Mapping[str, Any], step_number: Optional[int], repository: str
) -> Union[Pass[Optional[Mapping[str, Any]]], Failure]:
    """Return the step of the attempt one commit takes, or the rejection that refuses it."""
    steps = [row for row in attempt.get("steps") or [] if _is_record(row)]
    if not steps:
        return Failure("INVALID_TRANSITION", "the attempt sealed no step to commit")
    if step_number is None:
        if attempt.get("kind") != IMPLEMENTATION_KIND or len(steps) > 1:
            return Pass(None)
        return Pass(steps[0])
    for row in steps:
        if row.get("number") != step_number:
            continue
        if step_receipt_for(row, repository) is not None:
            return Failure(
                "INVALID_TRANSITION",
                "step "
                + str(step_number)
                + " already carries its commit receipt in repository "
                + repository,
            )
        return Pass(row)
    return Failure(
        "INVALID_TRANSITION",
        "the attempt seals "
        + ", ".join("step " + str(row.get("number")) for row in steps)
        + " and the commit names step "
        + str(step_number),
    )


def step_commit_paths(tree: Mapping[str, Any], step: Optional[Mapping[str, Any]]) -> Tuple[str, ...]:
    """Return the measured paths one step of the attempt is committed on."""
    paths = tuple(path for path in tree.get("paths") or [] if isinstance(path, str))
    if step is None:
        return paths
    declared = step_allowed_paths(step)
    return tuple(path for path in paths if contained_in(path, declared))


def commit_guard(
    document: Mapping[str, Any], git: GitRunner, step_number: Optional[int], repository: str
) -> OperationGuard:
    """Return the guard of the direct commit: the guarded state, the sealed tree and the step."""
    if document["state"] != "guarded":
        return operation_guard(
            (
                GuardCheckEntry(
                    "state",
                    "failed",
                    "INVALID_TRANSITION: the commit runs from guarded, the run is "
                    + document["state"],
                ),
            ),
            {},
        )
    attempt = document["attempt"]
    tree = attempt_tree(attempt, repository)
    if not _is_record(tree) or not sealed_step_numbers(document):
        return operation_guard(
            (
                GuardCheckEntry(
                    "tree",
                    "failed",
                    "INVALID_TRANSITION: the attempt sealed no tree to commit in repository "
                    + repository,
                ),
            ),
            {},
        )
    step = commit_step(attempt, step_number, repository)
    if isinstance(step, Failure):
        return operation_guard(
            (GuardCheckEntry("step", "failed", step.code + ": " + step.detail),), {}
        )
    if step.value is not None:
        named = step_repository(step.value)
        if isinstance(named, Failure):
            return operation_guard(
                (GuardCheckEntry("step", "failed", named.code + ": " + named.detail),), {}
            )
        if named.value != repository:
            return operation_guard(
                (
                    GuardCheckEntry(
                        "step",
                        "failed",
                        "INVALID_TRANSITION: step "
                        + str(step.value.get("number"))
                        + " belongs to repository "
                        + named.value
                        + ", not "
                        + repository,
                    ),
                ),
                {},
            )
    measured = remeasured_tree(document, git, repository)
    if isinstance(measured, Failure):
        return operation_guard(
            (GuardCheckEntry("tree", "failed", measured.code + ": " + measured.detail),), {}
        )
    moved = unmeasured_paths_detail(tree, measured.value) or moved_tree_detail(
        tree, measured.value
    )
    if moved is not None:
        return operation_guard(
            (GuardCheckEntry("tree", "failed", "WORKSPACE_MISMATCH: " + moved),), {}
        )
    paths = step_commit_paths(measured.value, step.value)
    if not paths:
        return operation_guard(
            (
                GuardCheckEntry(
                    "tree", "failed", "EMPTY_DIFF: the attempt measured no path to commit"
                ),
            ),
            {},
        )
    return operation_guard(
        (
            GuardCheckEntry("state", "passed", "the run is guarded"),
            GuardCheckEntry(
                "tree",
                "passed",
                str(len(paths))
                + " measured path(s) are the ones the guard sealed",
            ),
        ),
        {
            "paths": list(paths),
            "tree": dict(measured.value),
            "step": step.value.get("number") if step.value is not None else None,
        },
    )


def commit_locked(
    run_dir: str,
    step_number: Optional[int],
    repo_name: Optional[str],
    request_id: str,
    expected_revision: int,
    created_at: str,
) -> Outcome:
    """Commit one guarded attempt under the lock, or return the rejection that stops it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    chosen = commit_repository(document, repo_name)
    if isinstance(chosen, Failure):
        return refuse(chosen.code, chosen.detail)
    repository = chosen.value
    name = str(repository["name"])
    payload_sha256 = request_payload("commit", {"step": step_number, "repo": repo_name})
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "commit", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    repo_dir = repository["dir"]
    git = SubprocessGitRunner(repo_dir)
    guard = commit_guard(document, git, step_number, name)
    guard_doc = guard_document(guard, "commit")
    attempt = document["attempt"] if _is_record(document["attempt"]) else {}
    reference = attempt_ref(attempt) if attempt else None
    paths = tuple(guard.frozen.get("paths", ()))
    if not guard.ok:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "commit",
            guard.code or "WORKSPACE_MISMATCH",
            guard.detail,
            created_at,
            guard=guard_doc,
            paths=paths,
            attempt_ref=reference,
        )
    committed = commit_paths(
        git, paths, commit_message(document, request_id, guard.frozen.get("step"))
    )
    if isinstance(committed, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "commit",
            committed.code,
            committed.detail,
            created_at,
            guard=guard_doc,
            paths=paths,
            attempt_ref=reference,
        )
    head = committed.value
    status = repository_status(git)
    tree = dict(guard.frozen.get("tree") or {})
    tree["head"] = head
    tree["clean"] = isinstance(status, Pass) and status.value == ""
    step = guard.frozen.get("step")
    receipt = {"repo": name, "requestId": request_id, "paths": list(paths), "head": head}
    sealed = dict(attempt)
    stored = attempt.get("trees")
    trees = dict(stored) if _is_record(stored) else {}
    if trees:
        trees[name] = tree
        sealed["trees"] = trees
    if len(trees) <= 1:
        sealed["tree"] = tree
    sealed["steps"] = [
        dict(
            row,
            commitReceipts=step_receipts_with(row, receipt),
            commitReceipt=request_id,
            commitHead=head,
        )
        if _is_record(row) and (step is None or row.get("number") == step)
        else row
        for row in attempt.get("steps") or []
    ]
    receipts = [dict(row) for row in attempt.get("commitReceipts") or [] if _is_record(row)]
    receipts.append(dict(receipt))
    sealed["commitReceipts"] = receipts
    if all(_is_record(row) and step_committed(row) for row in sealed["steps"]):
        sealed["commitReceipt"] = request_id
        sealed["commitHead"] = head
    repos_update = [
        dict(declared, head=head) if declared.get("name") == name else dict(declared)
        for declared in repositories(document)
    ]
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "commit",
        "guarded",
        "advanced",
        None,
        guard_doc,
        "the measured paths of the attempt are committed in repository "
        + name
        + " on its registered branch",
        paths,
        created_at,
        updates={"repos": repos_update, "attempt": sealed},
        attempt_ref=reference,
    )


def probe_operation(
    run_dir: str,
    document: Mapping[str, Any],
    operation: Operation,
    frozen: Mapping[str, Any],
    git: GitRunner,
    runner: CommandRunner,
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the post-state of one operation, never a guess: present, absent or unknown."""
    if isinstance(operation, Delete):
        return probe_delete(document, operation, frozen, git)
    if isinstance(operation, Push):
        return probe_push(document, operation, frozen, git)
    if isinstance(operation, Rebase):
        return probe_rebase(document, operation, frozen, git)
    if isinstance(operation, OpenPr):
        return probe_open_pr(document, operation, frozen, runner)
    if isinstance(operation, GlobalInstall):
        return probe_global_install(run_dir, document, operation, frozen, runner)
    return Failure(
        "HUMAN_APPROVAL_REQUIRED",
        "the post-state of the " + operation.kind + " operation cannot be established yet",
    )


def effect_operation(
    run_dir: str,
    document: Mapping[str, Any],
    operation: Operation,
    frozen: Mapping[str, Any],
    git: GitRunner,
    runner: CommandRunner,
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Run the effect of one operation exactly once."""
    if isinstance(operation, Delete):
        return effect_delete(document, operation, frozen, git)
    if isinstance(operation, Push):
        return effect_push(document, operation, frozen, git)
    if isinstance(operation, Rebase):
        return effect_rebase(document, operation, frozen, git)
    if isinstance(operation, OpenPr):
        return effect_open_pr(run_dir, document, operation, frozen, runner)
    if isinstance(operation, GlobalInstall):
        return effect_global_install(run_dir, document, operation, frozen, runner)
    return Failure(
        "TOOL_REFUSED", "the " + operation.kind + " operation has no effect yet"
    )


def operation_updates(
    document: Mapping[str, Any], operation: Operation, post: Mapping[str, Any], request_id: str
) -> Union[Tuple[str, Dict[str, Any]], Failure]:
    """Return the state and the fields one executed operation leaves in the document."""
    updates: Dict[str, Any] = {}
    state = document["state"]
    if isinstance(operation, Rebase):
        declared = operation_repository_row(document, operation)
        if isinstance(declared, Failure):
            return declared
        repo = str(declared.value["name"])
        rows: List[Dict[str, Any]] = []
        for row in repositories(document):
            sealed = dict(row)
            if sealed.get("name") == repo and post.get("head"):
                sealed["head"] = post["head"]
            rows.append(sealed)
        updates["repos"] = rows
        updates["review"] = None
        updates["verdict"] = None
        state = "guarded"
    elif isinstance(operation, OpenPr) and not publications_left(document, operation.operationId):
        state = "completed"
    return state, updates


def publications_left(document: Mapping[str, Any], operation_id: str) -> Tuple[str, ...]:
    """Return the approved open-pr operations of the run the one operation leaves unpublished."""
    executed = {
        str(receipt["operation"].get("operationId"))
        for receipt in document["receipts"]
        if _is_record(receipt.get("operation"))
        and receipt["operation"].get("kind") == "open-pr"
        and receipt["operation"].get("status") in PUBLISHED_STATUSES
    } | {operation_id}
    return tuple(
        str(entry.get("operationId"))
        for entry in document["request"].get("operations") or ()
        if _is_record(entry)
        and entry.get("kind") == "open-pr"
        and str(entry.get("operationId")) not in executed
    )


def command_operation_execute(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Repeat the guard, execute one allowed operation once and record its post-state."""
    return with_lock(
        run_dir,
        lambda directory: operation_execute_locked(directory, request_id, expected_revision, created_at),
    )


def operation_execute_locked(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Execute one operation under the lock, or return the rejection that stops it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    resolved = pending_operation_of(document)
    if isinstance(resolved, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            request_payload("operation-execute", {}),
            "operation-execute",
            resolved.code,
            resolved.detail,
            created_at,
        )
    operation, pending = resolved.value
    declared = operation_repository(document, operation)
    if isinstance(declared, Failure):
        return refuse(declared.code, declared.detail)
    payload_sha256 = request_payload(
        "operation-execute",
        {"operationId": operation.operationId, "frozenSha256": pending.get("frozenSha256")},
    )
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "operation-execute", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    guard_doc = pending.get("guard")
    if pending.get("result") is not None:
        for receipt in reversed(document["receipts"]):
            if _is_record(receipt.get("operation")) and receipt["operation"].get("operationId") == operation.operationId:
                return Outcome(0, receipt)
        return refuse("STORE_INCONSISTENT", "the executed operation left no receipt")
    decisions = [decision for decision in pending.get("decisions") or [] if _is_record(decision)]
    outcome = recorded_outcome(decisions, operation.operationId)
    if outcome is None:
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-execute",
            "DECISION_PENDING",
            "the operation carries no decision to execute",
            created_at,
            guard=guard_doc,
        )
    if outcome != "allow":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-execute",
            "CONFIRMATION_DENIED",
            "the operation was not allowed",
            created_at,
            guard=guard_doc,
        )
    if not _is_record(pending.get("intent")):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-execute",
            "INVALID_TRANSITION",
            "the operation carries no execution intent",
            created_at,
            guard=guard_doc,
        )
    if document["state"] != pending.get("state"):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-execute",
            "WORKSPACE_MISMATCH",
            "the operation was opened in " + str(pending.get("state")) + " and the run is " + document["state"],
            created_at,
            guard=guard_doc,
        )
    repo_dir = run_dir if declared.value is None else str(declared.value["dir"])
    git = SubprocessGitRunner(repo_dir)
    runner = SubprocessCommandRunner(repo_dir)
    frozen = pending.get("frozen") or {}
    replayed_guard = pending.get("guard")
    probe = probe_operation(run_dir, document, operation, frozen, git, runner)
    if isinstance(probe, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-execute",
            probe.code,
            probe.detail,
            created_at,
            guard=replayed_guard,
        )
    observed = probe.value
    if observed["status"] == "unknown":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "operation-execute",
            "HUMAN_APPROVAL_REQUIRED",
            "the post-state of the operation cannot be established objectively, so a person reconciles it",
            created_at,
            guard=replayed_guard,
        )
    if observed["status"] == "present":
        status = "reconciled"
        post = dict(observed)
        detail = "the post-state of the operation was already there and its effect was not repeated"
    else:
        guard = guard_operation(run_dir, document, operation, git, runner)
        replayed_guard = guard_document(guard)
        if not guard.ok:
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "operation-execute",
                guard.code or "WORKSPACE_MISMATCH",
                guard.detail,
                created_at,
                guard=replayed_guard,
                paths=repository_paths(list(guard.frozen.get("paths", ()))),
            )
        if sha256_hex(canonical_json(guard.frozen)) != pending.get("frozenSha256"):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "operation-execute",
                "WORKSPACE_MISMATCH",
                "the evidence the seat decided on is not the evidence of the workspace now",
                created_at,
                guard=replayed_guard,
            )
        effected = effect_operation(run_dir, document, operation, frozen, git, runner)
        if isinstance(effected, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "operation-execute",
                effected.code,
                effected.detail,
                created_at,
                guard=replayed_guard,
            )
        status = "executed"
        post = dict(effected.value)
        post["probe"] = "present"
        detail = "the operation ran once and its post-state was recorded"
    after = probe_operation(run_dir, document, operation, frozen, git, runner)
    if isinstance(after, Pass):
        if after.value.get("status") == "present":
            for key, value in after.value.items():
                if key != "status":
                    post.setdefault(key, value)
            post["probe"] = "present"
        else:
            post["probe"] = str(after.value.get("status", "unknown"))
            status = "unconfirmed"
    post_state_sha256 = sha256_hex(canonical_json({key: str(post.get(key, "")) for key in sorted(post)}))
    result = {
        "status": status,
        "probe": post.get("probe", "present"),
        "postState": {key: str(post.get(key, "")) for key in sorted(post)},
        "postStateSha256": post_state_sha256,
        "command": list(post.get("command", [])),
        "pr": post.get("pr"),
        "detail": detail,
    }
    updated = dict(pending)
    updated["result"] = result
    prepared = operation_updates(document, operation, post, request_id)
    if isinstance(prepared, Failure):
        return refuse(prepared.code, prepared.detail)
    state, updates = prepared
    updates["pendingOperation"] = updated
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "operation-execute",
        state,
        "advanced",
        None,
        replayed_guard,
        detail,
        tuple(frozen.get("paths", ())),
        created_at,
        updates=updates,
        operation=operation_evidence(
            operation,
            status,
            payload_sha256,
            pending["frozenSha256"],
            post_state_sha256,
            detail,
            evidence_sha256=frozen.get("evidenceSha256"),
        ),
    )


def attempt_label(attempt: Mapping[str, Any], prefix: str) -> str:
    """Return the name the receipt of one attempt is called by."""
    return prefix + str(attempt.get("kind")) + " attempt " + str(attempt.get("number"))


def attempt_records(
    document: Mapping[str, Any],
) -> Tuple[Tuple[str, Mapping[str, Any]], ...]:
    """Return every attempt record of one run document, the oldest first, with the prefix its label is named by."""
    records = document.get("sealedAttempts")
    found: List[Tuple[str, Mapping[str, Any]]] = []
    if _is_record(records):
        for kind in sorted(records):
            sealed = records[kind]
            if _is_record(sealed):
                found.append(("the ", sealed))
    attempt = document.get("attempt")
    if _is_record(attempt):
        found.append(("the open ", attempt))
    return tuple(found)


def green_check_receipts(
    document: Mapping[str, Any],
) -> Tuple[Tuple[str, Mapping[str, Any]], ...]:
    """Return the attempt record each sealed tree belongs to, the oldest first, with the label it is named by."""
    return tuple((attempt_label(record, prefix), record) for prefix, record in attempt_records(document))


def attempt_commit_head(attempt: Mapping[str, Any], repository: str) -> str:
    """Return the head one attempt committed in one repository, or the empty text when it committed none."""
    rows = attempt.get("commitReceipts")
    if not isinstance(rows, list):
        return ""
    head = ""
    for row in rows:
        if _is_record(row) and row.get("repo") == repository and isinstance(row.get("head"), str):
            head = str(row["head"])
    return head


def committed_tree_identity(
    document: Mapping[str, Any], repository: Optional[str] = None
) -> Optional[TreeIdentity]:
    """Return the identity of the committed tree of one repository, without measuring the tree again."""
    attempt = document.get("attempt")
    if not _is_record(attempt):
        return None
    if repository is None or len(repositories(document)) == 1:
        tree = attempt.get("tree")
        base = attempt.get("baseHead")
        head = attempt.get("commitHead")
    else:
        tree = attempt_tree(attempt, repository)
        base = attempt_base_head(attempt, repository)
        head = attempt_commit_head(attempt, repository)
    if not _is_record(tree):
        return None
    if not isinstance(base, str) or not isinstance(head, str) or base == "" or head == "":
        return None
    paths = tree.get("paths")
    if not isinstance(paths, (list, tuple)):
        return None
    return TreeIdentity(
        base, head, tree.get("diffSha256"), tuple(paths), tree.get("checkSha256"), True
    )


def reused_check_entry(
    document: Mapping[str, Any],
    repository: str,
    check: TicketCheck,
    directory: str,
) -> Optional[GuardCheckEntry]:
    """Return the entry of the last green receipt that covers the committed tree for the final check, or None."""
    identity = committed_tree_identity(document, repository)
    if identity is None:
        return None
    step_checks = approved_checks(document)
    if isinstance(step_checks, Failure):
        return None
    if step_checks.value.get(repository) != check:
        return None
    expected = sealed_check_fingerprint(check, directory)
    if identity.checkSha256 != expected:
        return None
    several = len(repositories(document)) > 1
    for label, record in reversed(green_check_receipts(document)):
        sealed = attempt_tree(record, repository) if several else record.get("tree")
        if _is_record(sealed) and check_receipt_applies(identity, sealed):
            return GuardCheckEntry(
                "ticket-check",
                "passed",
                "the green receipt of "
                + label
                + " covers the committed tree, so "
                + " ".join(check.argv)
                + " did not run again",
            )
    return None


def fresh_objective_check(
    document: Mapping[str, Any], repository: str, runner: CommandRunner
) -> Union[Pass[GuardCheckEntry], Failure]:
    """Return the entry of a fresh run of the final check of one repository, or the code that refuses it."""
    checked = _fresh_final_check(
        document,
        repository,
        runner,
        lambda error: Failure("OBJECTIVE_RECHECK_FAILED", error.detail),
    )
    if isinstance(checked, Failure):
        return checked
    _, classification = checked.value
    return Pass(classification.entry)


def committed_range_paths(
    document: Mapping[str, Any], git: GitRunner, repository: str
) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the paths the committed range of one repository touches, or the rejection of the read."""
    workspace = workspace_of(document, repository)
    if isinstance(workspace, Failure):
        return workspace
    base = workspace.value["baseCommit"]
    head = repository_head(git)
    if isinstance(head, Failure):
        return head
    read = git_text(git, ("diff", "--name-only", "--no-ext-diff", base, head.value))
    if isinstance(read, Failure):
        return read
    return Pass(tuple(sorted(path for path in read.value.split("\n") if path)))


def step_fragment(step: Mapping[str, Any]) -> Optional[str]:
    """Return the documentation fragment one sealed step declares, or None when it declares none."""
    sealed = step.get("fragment")
    if isinstance(sealed, str) and is_safe_repository_path(sealed):
        return sealed
    return step_line_slot(step, "fragment")


def sealed_record_steps(record: Any) -> List[Mapping[str, Any]]:
    """Return the sealed steps an attempt record carries, or the empty list when it carries none."""
    if not _is_record(record):
        return []
    steps = record.get("steps")
    if not isinstance(steps, list):
        return []
    return [step for step in steps if _is_record(step)]


def declared_fragments(
    document: Mapping[str, Any], repository: Optional[str] = None
) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the sorted documentation fragments the sealed steps of a run declare in one repository."""
    sealed = sealed_steps(document)
    if isinstance(sealed, Failure):
        return sealed
    steps: List[Mapping[str, Any]] = [step for step in sealed.value if _is_record(step)]
    for _, record in attempt_records(document):
        steps.extend(sealed_record_steps(record))
    found: List[str] = []
    for step in steps:
        if repository is not None and step.get("repo") != repository:
            continue
        fragment = step_fragment(step)
        if fragment is not None and fragment not in found:
            found.append(fragment)
    return Pass(tuple(sorted(found)))


def surviving_fragments(
    directory: str, fragments: Sequence[str]
) -> Union[Pass[Tuple[str, ...]], Failure]:
    """Return the declared fragments the committed head tree of one repository still holds."""
    if not fragments:
        return Pass(())
    git = SubprocessGitRunner(directory)
    head = repository_head(git)
    if isinstance(head, Failure):
        return head
    read = git_text(git, ("ls-tree", "-r", "-z", "--name-only", head.value, "--") + tuple(fragments))
    if isinstance(read, Failure):
        return read
    held = tuple(name for name in read.value.split("\0") if name)
    return Pass(
        tuple(
            fragment
            for fragment in fragments
            if any(contained_in(path, (fragment,)) for path in held)
        )
    )


def command_verify(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Repeat the objective verification of the run and close it as verified."""
    return with_lock(
        run_dir,
        lambda directory: verify_locked(directory, request_id, expected_revision, created_at),
    )


def verify_admitted(document: Mapping[str, Any]) -> bool:
    """Return whether the run admits the final verification from the state it holds."""
    if document["state"] == "review-clean":
        return True
    attempt = document.get("attempt")
    review = document.get("review")
    return (
        document["state"] == "guarded"
        and _is_record(attempt)
        and attempt.get("kind") == FIX_KIND
        and bool(attempt.get("commitReceipt"))
        and _is_record(review)
        and review.get("gate") == "blocked"
        and review.get("round") == 2
    )


def failed_verification_guard(name: str, detail: str) -> Mapping[str, Any]:
    """Return the guard a refused final verification leaves behind."""
    return guard_evidence(
        "verification", GuardReceipt("failed", (GuardCheckEntry(name, "failed", detail),))
    )


def verify_locked(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Repeat the final verification under the lock, or return the rejection that stops it."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    payload = heads_payload("verify", document)
    if isinstance(payload, Failure):
        return refuse(payload.code, payload.detail)
    payload_sha256 = sha256_hex(canonical_json(payload.value))
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "verify", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if not verify_admitted(document):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "verify",
            "INVALID_TRANSITION",
            "the final verification follows a clean review or a committed direct fix, the run is "
            + document["state"],
            created_at,
        )
    goal = goal_projection(document)
    if isinstance(goal, Failure):
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "verify",
            goal.code,
            goal.detail,
            created_at,
        )
    declared = repositories(document)
    entries: List[GuardCheckEntry] = []
    changed_groups: List[Tuple[str, ...]] = []
    fresh = False
    for repo in declared:
        name = str(repo.get("name"))
        directory = str(repo["dir"])
        prefix = _repository_prefix(document, name)
        changed = committed_range_paths(document, SubprocessGitRunner(directory), name)
        if isinstance(changed, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "verify",
                changed.code,
                prefix + changed.detail,
                created_at,
            )
        scope = plan_scope(document, name)
        if isinstance(scope, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "verify",
                scope.code,
                prefix + scope.detail,
                created_at,
            )
        policy = evaluate_path_policy(
            PathPolicyInput(
                scope.value.allowedPaths,
                scope.value.contextPaths,
                changed.value,
                forbiddenPaths=goal.value.forbiddenPaths,
            )
        )
        if not policy.ok:
            error = policy.error[0]
            blamed = tuple(path for entry in policy.error for path in entry.paths)
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "verify",
                error.code,
                prefix + error.detail,
                created_at,
                guard=failed_verification_guard(
                    "path-policy", prefix + error.code + ": " + error.detail
                ),
                paths=blamed,
            )
        entries.append(
            GuardCheckEntry(
                "path-policy",
                "passed",
                prefix + str(len(changed.value)) + " committed file(s) inside the approved paths",
            )
        )
        changed_groups.append(changed.value)
        fragments = declared_fragments(document, name)
        if isinstance(fragments, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "verify",
                fragments.code,
                prefix + fragments.detail,
                created_at,
            )
        surviving = surviving_fragments(directory, fragments.value)
        if isinstance(surviving, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "verify",
                surviving.code,
                prefix + surviving.detail,
                created_at,
            )
        if surviving.value:
            detail = (
                "the declared documentation fragment "
                + ", ".join(surviving.value)
                + (" survives" if len(surviving.value) == 1 else " survive")
                + " in the committed head tree"
            )
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "verify",
                "FRAGMENT_REMAINS",
                prefix + detail,
                created_at,
                guard=failed_verification_guard("fragment-residue", prefix + detail),
                paths=surviving.value,
            )
        entries.append(
            GuardCheckEntry(
                "fragment-residue",
                "passed",
                prefix + "no declared documentation fragment survives",
            )
        )
        final_check = repository_final_check(document, name)
        if isinstance(final_check, Failure):
            return reject_transition(
                run_dir,
                document,
                request_id,
                payload_sha256,
                "verify",
                final_check.code,
                prefix + final_check.detail,
                created_at,
            )
        entry = reused_check_entry(document, name, final_check.value, directory)
        if entry is None:
            checked = fresh_objective_check(document, name, SubprocessCommandRunner(directory))
            if isinstance(checked, Failure):
                return reject_transition(
                    run_dir,
                    document,
                    request_id,
                    payload_sha256,
                    "verify",
                    checked.code,
                    prefix + checked.detail,
                    created_at,
                    guard=failed_verification_guard(
                        "ticket-check", prefix + checked.code + ": " + checked.detail
                    ),
                )
            entry = checked.value
            fresh = True
        entries.append(GuardCheckEntry(entry.name, entry.status, prefix + entry.detail))
    detail = (
        "the final verification repeated the containment and the approved check from a fresh run"
        if fresh
        else "the final verification repeated the containment and reused the green receipt of the "
        "committed tree"
    )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "verify",
        "verified",
        "advanced",
        None,
        guard_evidence("verification", GuardReceipt("passed", tuple(entries))),
        detail,
        _union_paths(changed_groups),
        created_at,
        updates={"verdict": "verified"},
    )


def command_complete(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Close the run on its own branch, after the verified state and with a clean workspace."""
    return with_lock(
        run_dir,
        lambda directory: complete_locked(directory, request_id, expected_revision, created_at),
    )


def complete_locked(
    run_dir: str, request_id: str, expected_revision: int, created_at: str
) -> Outcome:
    """Close the run under the lock, or return the rejection that keeps it open."""
    opened = open_document(run_dir)
    if isinstance(opened, Outcome):
        return opened
    document = opened.value
    payload = heads_payload("complete", document)
    if isinstance(payload, Failure):
        return refuse(payload.code, payload.detail)
    payload_sha256 = sha256_hex(canonical_json(payload.value))
    planned = plan_mutation(
        run_dir, document, request_id, payload_sha256, expected_revision, "complete", created_at
    )
    if isinstance(planned, Outcome):
        return planned
    if planned.value is not None:
        return Outcome(0, planned.value)
    if document["state"] != "verified":
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "complete",
            "INVALID_TRANSITION",
            "the run closes from verified, the run is " + document["state"],
            created_at,
        )
    declared = repositories(document)
    entries: List[GuardCheckEntry] = []
    failures: List[Tuple[str, str]] = []
    for repo in declared:
        name = str(repo.get("name"))
        prefix = _repository_prefix(document, name)
        git = SubprocessGitRunner(str(repo["dir"]))
        identity = verified_identity(document, git, name)
        if isinstance(identity, Failure):
            failures.append((identity.code, prefix + identity.detail))
            entries.append(
                GuardCheckEntry(
                    "identity", "failed", prefix + identity.code + ": " + identity.detail
                )
            )
        else:
            branch, head, mismatches = identity.value
            if mismatches:
                for mismatch in mismatches:
                    code, _, detail = mismatch.detail.partition(": ")
                    failures.append(
                        (code or "WORKSPACE_MISMATCH", prefix + (detail or mismatch.detail))
                    )
                    entries.append(
                        GuardCheckEntry(mismatch.name, "failed", prefix + mismatch.detail)
                    )
            else:
                entries.append(
                    GuardCheckEntry(
                        "identity", "passed", prefix + "the run branch " + branch + " at " + head
                    )
                )
        clean = clean_tree(git)
        if isinstance(clean, Failure):
            failures.append((clean.code, prefix + clean.detail))
            entries.append(
                GuardCheckEntry("clean", "failed", prefix + clean.code + ": " + clean.detail)
            )
        else:
            entries.append(
                GuardCheckEntry("clean", "passed", prefix + "the workspace holds no change")
            )
    pending = pending_publications(document)
    if pending:
        entries.append(
            GuardCheckEntry(
                "publication",
                "failed",
                "INVALID_TRANSITION: the run declares publication operations still pending: "
                + ", ".join(pending),
            )
        )
        failures.append(
            (
                "INVALID_TRANSITION",
                "the run declares publication operations still pending: " + ", ".join(pending),
            )
        )
    else:
        entries.append(
            GuardCheckEntry(
                "publication", "passed", "the run declares no pending publication operation"
            )
        )
    guard = guard_evidence(
        "completion", GuardReceipt("failed" if failures else "passed", tuple(entries))
    )
    if failures:
        code, reason = failures[0]
        return reject_transition(
            run_dir,
            document,
            request_id,
            payload_sha256,
            "complete",
            code or "WORKSPACE_MISMATCH",
            reason,
            created_at,
            guard=guard,
        )
    return commit_transition(
        run_dir,
        document,
        request_id,
        payload_sha256,
        "complete",
        "completed",
        "completed",
        None,
        guard,
        "the run closed on its own branch with a verified verdict and a clean workspace",
        (),
        created_at,
        updates={"verdict": "verified"},
    )


def linked_artifacts(document: Mapping[str, Any]) -> Union[Pass[Dict[str, bytes]], Failure]:
    """Return the bytes of every artifact the run document links, by the hash it declares."""
    read = review_targets(document)
    if isinstance(read, Failure):
        return read
    linked: Dict[str, bytes] = {}
    for target in read.value:
        declared = target.get("itemsSha256")
        work = target.get("workDir")
        if not _is_sha256(declared) or not isinstance(work, str) or work == "":
            return Failure("STORE_INCONSISTENT", "the sealed review links no items.json to read")
        text = read_text(os.path.join(work, "items.json"), "the linked items.json")
        if isinstance(text, Refusal):
            return Failure("STORE_INCONSISTENT", "the linked items.json: " + text.detail)
        if sha256_hex(text.value) != declared:
            return Failure(
                "STORE_INCONSISTENT",
                "the linked items.json does not hash to the sha256 the review sealed",
            )
        linked[declared] = text.value.encode("utf-8")
    return Pass(linked)


def verified_pr_body(
    document: Mapping[str, Any], repository: str, body: bytes
) -> Union[Pass[Any], Failure]:
    """Return the projection of one repository the approved body bytes prove they are, or the refusal."""
    artifacts = linked_artifacts(document)
    if isinstance(artifacts, Failure):
        return artifacts
    return verify_pr_body(EvidenceBundle(document, artifacts.value, repository), body)


def duplicate_body_file(operations: Sequence[Mapping[str, Any]]) -> Optional[str]:
    """Return the body file two open-pr operations of one request write, or None when they differ."""
    seen: Dict[str, int] = {}
    for operation in operations:
        name = os.path.normpath(str(operation.get("bodyFile")))
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            return str(operation.get("bodyFile"))
    return None


def command_pr_body(run_dir: str) -> Outcome:
    """Project the verified ledger into the body of every approved pull request, one per repository."""
    if not os.path.isdir(run_dir):
        return refuse(None, "the run directory does not exist: " + run_dir)
    current = read_document(run_dir)
    if isinstance(current, Failure):
        return refuse(current.code, current.detail)
    if current.value is None:
        return refuse(None, "there is no run document in " + run_dir)
    document = current.value
    open_pr_operations = [
        entry
        for entry in (document["request"].get("operations") or ())
        if _is_record(entry) and entry.get("kind") == "open-pr"
    ]
    if not open_pr_operations:
        return refuse(
            "INVALID_TRANSITION",
            "the sealed request approved "
            + str(len(open_pr_operations))
            + " open-pr operation(s), and the body of one is required",
        )
    repeated = duplicate_body_file(open_pr_operations)
    if repeated is not None:
        return refuse(
            "TOOL_REFUSED",
            "two open-pr operations write the same body file: " + repeated,
        )
    artifacts = linked_artifacts(document)
    if isinstance(artifacts, Failure):
        return refuse(artifacts.code, artifacts.detail)
    bodies: List[Dict[str, Any]] = []
    for operation in open_pr_operations:
        named = repository_named(document, str(operation.get("repo")))
        if isinstance(named, Failure):
            return refuse(named.code, named.detail)
        repository = str(named.value["name"])
        if not push_registered(document, repository):
            return refuse(
                "INVALID_TRANSITION",
                "the run has not executed the push of " + repository,
            )
        body_name = operation.get("bodyFile")
        located = open_pr_body_path(run_dir, body_name)
        if isinstance(located, Failure):
            return refuse("TICKET_INVALID", "the body file " + located.detail)
        bundle = EvidenceBundle(document, artifacts.value, repository)
        built = build_pr_body(bundle)
        if isinstance(built, Failure):
            return refuse(built.code, built.detail)
        os.makedirs(os.path.dirname(located.value), exist_ok=True)
        write_text_atomic(run_dir, body_name, built.value.text)
        bodies.append(
            {
                "repo": repository,
                "operationId": str(operation.get("operationId")),
                "bodyFile": os.path.abspath(located.value),
                "bodySha256": built.value.sha256,
                "evidenceSha256": built.value.evidenceSha256,
                "bodyBytes": len(built.value.text.encode("utf-8")),
            }
        )
    return Outcome(0, {"bodies": bodies})


def build_parser() -> argparse.ArgumentParser:
    """Return the command line the skill drives."""
    parser = argparse.ArgumentParser(
        prog="atelier_machine.py", description="The run document of one atelier run."
    )
    parser.add_argument("run_dir", help="the directory that holds run.json")
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="read the document without writing it")
    status.add_argument("--json", action="store_true", dest="as_json")
    init = commands.add_parser("init", help="create revision 1 from the approved plan")
    init.add_argument("--repo", required=True, dest="repo", action="append")
    init.add_argument("--request", required=True, dest="request")
    init.add_argument("--plan", required=True, dest="plan")
    init.add_argument("--goal", required=True, dest="goal")
    baseline = commands.add_parser("baseline", help="run the approved check on the clean base")
    implement_start = commands.add_parser(
        "implement-start", help="open the approved step and seal its dispatch"
    )
    implement_start.add_argument("--step", required=True, type=int, dest="step_number")
    step_close = commands.add_parser(
        "step-close", help="seal the report, measure the guard and commit the repositories of the step"
    )
    step_close.add_argument("--step", required=False, type=int, dest="step_number")
    refactor_open = commands.add_parser(
        "refactor-open", help="open the refactor stage of the run once"
    )
    refactor_decide = commands.add_parser(
        "refactor-decide", help="decide one pass of the refactor candidate selection"
    )
    refactor_decide.add_argument("--pass", required=True, type=int, dest="pass_number")
    refactor_decide.add_argument("--response-file", required=False, dest="response_file")
    refactor_decide.add_argument("--candidates", required=False, dest="candidates")
    refactor_plan = commands.add_parser(
        "refactor-plan", help="seal the plan of the open refactor stage before its steps are dispatched"
    )
    refactor_plan.add_argument("--plan", required=True, dest="plan")
    refactor_plan.add_argument("--manifest", required=False, dest="manifest")
    review_start = commands.add_parser("review-start", help="seal the next review of the run")
    review_record = commands.add_parser("review-record", help="record a fresh review and its gate")
    review_record.add_argument("--work", required=True, dest="work", action="append")
    repair_open = commands.add_parser("repair-open", help="open the single repair cycle of the run")
    repair_start = commands.add_parser(
        "repair-start", help="seal the repair plan of the open cycle or the direct fix"
    )
    repair_start.add_argument("--plan", required=False, dest="plan")
    repair_start.add_argument("--manifest", required=False, dest="manifest")
    verify = commands.add_parser("verify", help="take the objective verification again and close verified")
    complete = commands.add_parser("complete", help="close the run on its branch with a verified verdict")
    operation_open = commands.add_parser(
        "operation-open", help="open one guarded operation and freeze what the seat sees"
    )
    operation_open.add_argument("--kind", required=False, dest="kind")
    operation_open.add_argument("--operation", required=False, dest="operation")
    operation_decide = commands.add_parser(
        "operation-decide", help="record one decision pass over the frozen operation"
    )
    operation_decide.add_argument("--pass", required=True, type=int, dest="pass_number")
    operation_decide.add_argument("--response-file", required=False, dest="response_file")
    plan_decide = commands.add_parser(
        "plan-decide", help="close one pass of the single batch of plan questions"
    )
    plan_decide.add_argument("--pass", required=True, type=int, dest="pass_number")
    plan_decide.add_argument("--response-file", required=False, dest="response_file")
    coverage_decide = commands.add_parser(
        "coverage-decide", help="record one decision pass over the coverage of the approved plan"
    )
    coverage_decide.add_argument("--pass", required=True, type=int, dest="pass_number")
    coverage_decide.add_argument("--response-file", required=False, dest="response_file")
    decision_resolve = commands.add_parser(
        "decision-resolve", help="settle the discrepancy the coordinator is owed"
    )
    decision_resolve.add_argument("--scope", required=True, dest="scope")
    decision_resolve.add_argument("--label", required=True, dest="label")
    decision_resolve.add_argument("--reason", required=True, dest="reason")
    decision_analyst = commands.add_parser(
        "decision-analyst", help="record the recommendation of the analyst"
    )
    decision_analyst.add_argument("--scope", required=True, dest="scope")
    decision_analyst.add_argument("--recommendation", required=False, dest="recommendation")
    commands.add_parser(
        "pr-body", help="project the verified ledger into the body of its pull request"
    )
    operation_execute = commands.add_parser(
        "operation-execute", help="execute one allowed operation once and record its post-state"
    )
    for writer in (
        init,
        baseline,
        implement_start,
        step_close,
        refactor_open,
        refactor_decide,
        refactor_plan,
        review_start,
        review_record,
        repair_open,
        repair_start,
        verify,
        complete,
        operation_open,
        operation_decide,
        operation_execute,
        plan_decide,
        coverage_decide,
        decision_resolve,
        decision_analyst,
    ):
        writer.add_argument("--request-id", required=True, dest="request_id")
        writer.add_argument(
            "--expected-revision", required=True, type=int, dest="expected_revision"
        )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run one command and return the exit code the caller observes."""
    arguments = build_parser().parse_args(argv)
    created_at = utc_now()
    try:
        if arguments.command == "status":
            outcome = command_status(arguments.run_dir, arguments.as_json)
        elif arguments.command == "init":
            outcome = command_init(
                arguments.run_dir,
                arguments.repo,
                arguments.request,
                arguments.plan,
                arguments.goal,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "baseline":
            outcome = command_baseline(
                arguments.run_dir,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "implement-start":
            outcome = command_implement_start(
                arguments.run_dir,
                arguments.step_number,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "step-close":
            outcome = command_step_close(
                arguments.run_dir,
                arguments.step_number,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "refactor-open":
            outcome = command_refactor_open(
                arguments.run_dir,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "refactor-decide":
            outcome = command_refactor_decide(
                arguments.run_dir,
                arguments.pass_number,
                arguments.response_file,
                arguments.candidates,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "refactor-plan":
            outcome = command_refactor_plan(
                arguments.run_dir,
                arguments.plan,
                arguments.manifest,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "review-start":
            outcome = command_review_start(
                arguments.run_dir,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "review-record":
            outcome = command_review_record(
                arguments.run_dir,
                arguments.work,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "repair-open":
            outcome = command_repair_open(
                arguments.run_dir,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "repair-start":
            outcome = command_repair_start(
                arguments.run_dir,
                arguments.plan,
                arguments.manifest,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "verify":
            outcome = command_verify(
                arguments.run_dir,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "complete":
            outcome = command_complete(
                arguments.run_dir,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "pr-body":
            outcome = command_pr_body(arguments.run_dir)
        elif arguments.command == "operation-open":
            outcome = command_operation_open(
                arguments.run_dir,
                arguments.kind,
                arguments.operation,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "operation-decide":
            outcome = command_operation_decide(
                arguments.run_dir,
                arguments.pass_number,
                arguments.response_file,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "operation-execute":
            outcome = command_operation_execute(
                arguments.run_dir,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "plan-decide":
            outcome = command_plan_decide(
                arguments.run_dir,
                arguments.pass_number,
                arguments.response_file,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "coverage-decide":
            outcome = command_coverage_decide(
                arguments.run_dir,
                arguments.pass_number,
                arguments.response_file,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "decision-resolve":
            outcome = command_decision_resolve(
                arguments.run_dir,
                arguments.scope,
                arguments.label,
                arguments.reason,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        elif arguments.command == "decision-analyst":
            outcome = command_decision_analyst(
                arguments.run_dir,
                arguments.scope,
                arguments.recommendation,
                arguments.request_id,
                arguments.expected_revision,
                created_at,
            )
        else:
            outcome = refuse(None, arguments.command + " is not implemented")
    except OSError as error:
        outcome = refuse(None, str(error))
    if isinstance(outcome.document, str):
        sys.stdout.write(outcome.document)
    else:
        sys.stdout.write(canonical_json(outcome.document) + "\n")
    return outcome.status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
