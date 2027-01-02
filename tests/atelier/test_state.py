"""Cases for the run document of pablo-atelier."""

import argparse
import ast
import hashlib
import json
import os
import sys

import pytest
from atelier.helpers import FIXTURES, SCRIPTS, git, plan_declaring, script, staged_plan
from atelier.test_guards import marker_runs
from atelier.test_operation import operation_environment
from atelier.test_run import (
    dispatched,
    guard_attempt,
    open_run,
    walked_run,
    write_outside,
    write_step,
)
from atelier.test_workflow import (
    baseline_of,
    candidate_rows,
    candidates_file,
    change,
    confirming,
    confirmation_row,
    document_of,
    implementation,
    open_repository_plan,
    open_run as open_workflow_run,
    refactor_closed,
    refactor_manifest,
    repair_manifest,
    repair_reports,
    review_work,
    staged_fix_manifest,
    staged_refactor_plan,
    staged_repair_plan,
    staged_report,
)

pytestmark = pytest.mark.in_process

MACHINE = SCRIPTS / "atelier_machine.py"
machine = script("atelier_machine")
decision = script("atelier_decision")
SCHEMA_FOUR = 4


def machine_run(run, run_dir, *args):
    """Run one atelier_machine command and return its exit code and the two streams it wrote."""
    result = run(
        [sys.executable, str(MACHINE), str(run_dir), *args],
        env={"PYTHONPATH": str(SCRIPTS)},
    )
    return result.code, result.out, result.err


def write_json(path, document):
    """Write one JSON document with the indentation the cases write a request with."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def refusal_code(output):
    """The error code one refusal printed, or the fact that no error document was printed."""
    try:
        return json.loads(output)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


def base_repo(base):
    """The repository the run measures: one branch and one base commit holding notes.txt."""
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    return repo, git(repo, "rev-parse", "HEAD")


def approved_plan(base):
    """Copy the fixture plan into the case's directory and return its path and its bytes."""
    plan_bytes = (FIXTURES / "plan.txt").read_bytes()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    return plan_path, plan_bytes


DEFAULT_CHECK = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000}


def goal_document(check=None):
    """The goal document a state case admits its run against: one area, one check, one criterion."""
    if check is None:
        check = DEFAULT_CHECK
    block = {
        "areaScope": ["skills/coding/pablo-atelier"],
        "forbiddenPaths": ["CHANGELOG.md"],
        "check": check,
        "successCriteria": [
            {"id": "SC-1", "observation": "the run document seals the goal it was admitted against"}
        ],
    }
    return (
        "# Goal: the run document of a state case\n"
        "\n"
        "A state case admits its run against the goal this document declares.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )


def approved_goal(base, check=None):
    """Write the goal document of a state case beside its plan and return its path and its bytes."""
    goal_bytes = goal_document(check).encode("utf-8")
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal_bytes)
    return goal_path, goal_bytes


def manifest_for(plan_bytes, head, check=None, goal_bytes=None):
    """The run request the cases seal: one approved plan bound to one goal, one step and one workspace."""
    if check is None:
        check = DEFAULT_CHECK
    if goal_bytes is None:
        goal_bytes = goal_document(check).encode("utf-8")
    return {
        "schemaVersion": SCHEMA_FOUR,
        "runId": "run-fixture",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "goalSha256": hashlib.sha256(goal_bytes).hexdigest(),
        },
        "steps": [
            {
                "repo": "repo",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
                "contextPaths": [],
            }
        ],
        "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
        "planQuestions": [],
        "operations": [],
    }


def test_init_seals_the_approved_plan_and_emits_the_first_full_receipt(run, tmp_path):
    """atelier state T25: init seals the approved plan and emits the first full receipt"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head, goal_bytes=goal_bytes)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)

    status, output, error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 0, (
        "T25: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )

    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    document_keys = (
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
    assert sorted(document) == sorted(document_keys), (
        "T25: the document carries " + repr(sorted(document))
    )
    assert document["schemaVersion"] == SCHEMA_FOUR, (
        "T25: schemaVersion is " + repr(document["schemaVersion"])
    )
    assert document["runId"] == "run-fixture", "T25: runId is " + repr(document["runId"])
    assert document["state"] == "initialized", "T25: state is " + repr(document["state"])
    assert document["revision"] == 1, "T25: revision is " + repr(document["revision"])
    assert document["request"] == manifest, "T25: the sealed request is " + repr(document["request"])
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert document["requestSha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest(), (
        "T25: requestSha256 is " + repr(document["requestSha256"])
    )
    assert document["approvedPlanText"] == plan_bytes.decode("utf-8"), (
        "T25: the sealed plan text differs from the approved plan"
    )
    assert document["approvedPlanSha256"] == hashlib.sha256(plan_bytes).hexdigest(), (
        "T25: approvedPlanSha256 is " + repr(document["approvedPlanSha256"])
    )
    assert document["goalText"] == goal_bytes.decode("utf-8"), (
        "T25: the sealed goal text differs from the goal"
    )
    assert document["goalSha256"] == hashlib.sha256(goal_bytes).hexdigest(), (
        "T25: goalSha256 is " + repr(document["goalSha256"])
    )
    coverage = document["coverageDecision"]
    assert coverage["questionId"] == "goal-coverage" and coverage["status"] == "pending", (
        "T25: the coverage decision is " + repr(coverage)
    )
    assert coverage["receiptRef"] is None and coverage["escalation"]["stage"] == "pass-1", (
        "T25: the coverage decision opens at " + repr(coverage)
    )
    assert document["workspaces"] == [
        {
            "repo": "repo",
            "branch": "run-branch",
            "baseCommit": head,
        }
    ], "T25: workspace is " + repr(document["workspaces"])
    assert (
        document["repos"][0]["name"] == "repo"
        and document["repos"][0]["branch"] == "run-branch"
        and document["repos"][0]["head"] == head
    ), "T25: the measured repository is " + repr(document["repos"])
    assert document["attempts"] == {
        "implementation": 0,
        "repair": 0,
        "review": 0,
        "decision": 0,
    }, "T25: attempts are " + repr(document["attempts"])
    for key in ("planDecision", "attempt", "review", "refactor", "pendingOperation", "verdict"):
        assert document[key] is None, "T25: " + key + " is " + repr(document[key])
    assert len(document["receipts"]) == 1, (
        "T25: the run starts with " + repr(len(document["receipts"])) + " receipts"
    )
    receipt = document["receipts"][0]
    receipt_keys = (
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
    assert sorted(receipt) == sorted(receipt_keys), (
        "T25: the receipt carries " + repr(sorted(receipt))
    )
    assert receipt["requestId"] == "R-1", "T25: requestId is " + repr(receipt["requestId"])
    assert receipt["revision"] == 1, "T25: the receipt revision is " + repr(receipt["revision"])
    assert receipt["from"] is None and receipt["requested"] == "init", (
        "T25: the receipt asks " + repr(receipt["requested"]) + " from " + repr(receipt["from"])
    )
    assert receipt["outcome"] == "advanced", (
        "T25: the receipt outcome is " + repr(receipt["outcome"])
    )
    assert receipt["paths"] == [], "T25: the receipt paths are " + repr(receipt["paths"])
    assert receipt["attemptRef"] is None and receipt["operation"] is None, (
        "T25: the receipt refers to "
        + repr(receipt["attemptRef"])
        + " and "
        + repr(receipt["operation"])
    )
    for key in ("code", "guard", "decision"):
        assert key in receipt and receipt[key] is None, (
            "T25: the failure field " + key + " is " + repr(receipt.get(key, "absent"))
        )
    for key in ("payloadSha256", "artifactSha256"):
        assert isinstance(receipt[key], str) and len(receipt[key]) == 64, (
            "T25: " + key + " is " + repr(receipt[key])
        )
    assert isinstance(receipt["createdAt"], str) and receipt["createdAt"].endswith("Z"), (
        "T25: createdAt is " + repr(receipt["createdAt"])
    )
    assert json.loads(output) == receipt, (
        "T25: the machine printed " + repr(output) + " beside the receipt " + repr(receipt)
    )


def test_an_identical_replay_is_idempotent_byte_for_byte(run, tmp_path):
    """atelier state T26: an identical replay is idempotent byte for byte"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head, goal_bytes=goal_bytes)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)
    init_arguments = (
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )

    first_status, first_output, first_error = machine_run(run, run_dir, *init_arguments)
    assert first_status == 0, (
        "T26: the first init exited "
        + str(first_status)
        + " printing "
        + repr(first_output)
        + " and "
        + repr(first_error)
    )
    document_path = os.path.join(run_dir, "run.json")
    with open(document_path, "rb") as handle:
        before_bytes = handle.read()
    before_stat = os.stat(document_path)
    before_document = json.loads(before_bytes.decode("utf-8"))

    second_status, second_output, second_error = machine_run(run, run_dir, *init_arguments)
    assert second_status == 0, (
        "T26: the replay exited "
        + str(second_status)
        + " printing "
        + repr(second_output)
        + " and "
        + repr(second_error)
    )
    with open(document_path, "rb") as handle:
        after_bytes = handle.read()
    after_stat = os.stat(document_path)
    assert after_bytes == before_bytes, "T26: the replay rewrote the document"
    assert (after_stat.st_ino, after_stat.st_mtime_ns) == (
        before_stat.st_ino,
        before_stat.st_mtime_ns,
    ), (
        "T26: the replay replaced the document, inode "
        + str(before_stat.st_ino)
        + " became "
        + str(after_stat.st_ino)
    )
    assert second_output == first_output, (
        "T26: the replay printed " + repr(second_output) + " beside " + repr(first_output)
    )
    after_document = json.loads(after_bytes.decode("utf-8"))
    assert after_document == before_document, "T26: the replay changed the document"
    assert after_document["revision"] == 1, (
        "T26: the replay left revision " + repr(after_document["revision"])
    )
    assert len(after_document["receipts"]) == 1, (
        "T26: the replay left " + repr(len(after_document["receipts"])) + " receipts"
    )
    assert (
        after_document["attempts"]
        == before_document["attempts"]
        == {"implementation": 0, "repair": 0, "review": 0, "decision": 0}
    ), "T26: the replay moved the attempt counters to " + repr(after_document["attempts"])
    assert json.loads(second_output) == before_document["receipts"][0], (
        "T26: the replay returned "
        + repr(second_output)
        + " instead of the original receipt"
    )


def test_an_id_conflict_a_stale_revision_and_a_repair_declaration_mutate_nothing(run, tmp_path):
    """atelier state T27: an id conflict, a stale revision and a repair declaration, empty or not, mutate nothing"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, approved_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    other_bytes = (
        "# Another approved plan\n"
        "\n"
        "A second plan that was approved later.\n"
        "\n"
        "## PLAN\n"
        "\n"
        "## TECHNICAL\n"
        "\n"
        "### Chosen approach\n"
        "\n"
        "The second plan follows its approved step.\n"
        "\n"
        "### Decisions\n"
        "\n"
        "- D1: the second plan keeps its step closed.\n"
        "\n"
        "### Contracts (signatures only, no bodies)\n"
        "\n"
        "## Test plan (lines verbatim)\n"
        "\n"
        "| T1 | S5 run-document | a step names its test line | input -> expected | boundary | C |\n"
        "\n"
        "```atelier-steps\n"
        "1. Close the second approved plan \u2014 where: skills/coding/pablo-atelier/scripts/atelier_kernel.py"
        " \u2014 covers: R1 \u2014 depends on: none \u2014 seam: S5 run-document"
        " \u2014 tests: T1 \u2192 verify: python3 -V\n"
        "```\n"
    ).encode("utf-8")
    other_plan = os.path.join(base, "plan-other.txt")
    with open(other_plan, "wb") as handle:
        handle.write(other_bytes)
    approved_request = os.path.join(base, "request.json")
    other_request = os.path.join(base, "request-other.json")
    write_json(approved_request, manifest_for(approved_bytes, head, goal_bytes=goal_bytes))
    write_json(other_request, manifest_for(other_bytes, head, goal_bytes=goal_bytes))
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, approved_bytes)
    document_path = os.path.join(run_dir, "run.json")

    first_status, first_output, first_error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        approved_request,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert first_status == 0, (
        "T27: the first init exited "
        + str(first_status)
        + " printing "
        + repr(first_output)
        + " and "
        + repr(first_error)
    )
    with open(document_path, "rb") as handle:
        committed_bytes = handle.read()
    committed = json.loads(committed_bytes.decode("utf-8"))

    conflict_status, conflict_output, conflict_error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        other_request,
        "--plan",
        staged_plan(run_dir, other_bytes),
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "1",
    )
    assert conflict_status == 2, (
        "T27: the reused id exited "
        + str(conflict_status)
        + " printing "
        + repr(conflict_output)
        + " and "
        + repr(conflict_error)
    )
    assert refusal_code(conflict_output) == "REQUEST_ID_CONFLICT", (
        "T27: the reused id reported " + repr(conflict_output)
    )
    with open(document_path, "rb") as handle:
        after_conflict = handle.read()
    assert after_conflict == committed_bytes, "T27: the reused id mutated the document"

    plan_path = staged_plan(run_dir, approved_bytes)
    stale_status, stale_output, stale_error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        approved_request,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-2",
        "--expected-revision",
        "0",
    )
    assert stale_status == 2, (
        "T27: the stale revision exited "
        + str(stale_status)
        + " printing "
        + repr(stale_output)
        + " and "
        + repr(stale_error)
    )
    assert refusal_code(stale_output) == "REVISION_CONFLICT", (
        "T27: the stale revision reported " + repr(stale_output)
    )
    with open(document_path, "rb") as handle:
        after_stale = handle.read()
    assert after_stale == committed_bytes, "T27: the stale revision mutated the document"
    assert (
        json.loads(after_stale.decode("utf-8"))["requestSha256"] == committed["requestSha256"]
        and json.loads(after_stale.decode("utf-8"))["approvedPlanSha256"]
        == committed["approvedPlanSha256"]
    ), "T27: a refused request changed the sealed hashes"
    assert (
        json.loads(after_stale.decode("utf-8"))["revision"] == 1
        and len(json.loads(after_stale.decode("utf-8"))["receipts"]) == 1
    ), "T27: the refused requests moved the revision"
    declaring_request = os.path.join(base, "request-declaring.json")
    declaring = manifest_for(approved_bytes, head, goal_bytes=goal_bytes)
    declaring["resolvedFindings"] = [{"round": 1, "repo": "repo", "id": "H1"}]
    write_json(declaring_request, declaring)
    declaring_status, declaring_output, declaring_error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        declaring_request,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-3",
        "--expected-revision",
        "1",
    )
    assert declaring_status == 2, (
        "T27: the repair declaration exited "
        + str(declaring_status)
        + " printing "
        + repr(declaring_output)
        + " and "
        + repr(declaring_error)
    )
    assert refusal_code(declaring_output) == "TICKET_INVALID", (
        "T27: the repair declaration reported " + repr(declaring_output)
    )
    with open(document_path, "rb") as handle:
        after_declaring = handle.read()
    assert after_declaring == committed_bytes, "T27: the repair declaration mutated the document"
    empty_request = os.path.join(base, "request-empty.json")
    empty = manifest_for(approved_bytes, head, goal_bytes=goal_bytes)
    empty["resolvedFindings"] = []
    write_json(empty_request, empty)
    empty_run = os.path.join(base, "run-empty")
    os.makedirs(empty_run)
    plan_path = staged_plan(empty_run, approved_bytes)
    empty_status, empty_output, empty_error = machine_run(
        run,
        empty_run,
        "init",
        "--repo",
        repo,
        "--request",
        empty_request,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-4",
        "--expected-revision",
        "0",
    )
    assert empty_status == 2, (
        "T27: the empty repair declaration exited "
        + str(empty_status)
        + " printing "
        + repr(empty_output)
        + " and "
        + repr(empty_error)
    )
    assert refusal_code(empty_output) == "TICKET_INVALID", (
        "T27: the empty repair declaration reported " + repr(empty_output)
    )
    assert sorted(os.listdir(empty_run)) == ["staging"], (
        "T27: the empty repair declaration sealed " + repr(os.listdir(empty_run))
    )


def test_a_second_writer_is_refused_while_the_lock_is_taken(run, tmp_path):
    """atelier state T28: a second writer is refused while the lock is taken"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head, goal_bytes=goal_bytes)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)
    init_arguments = (
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )

    lock_path = os.path.join(run_dir, "run.lock")
    with open(lock_path, "w", encoding="utf-8") as handle:
        handle.write("another writer\n")
    busy_status, busy_output, busy_error = machine_run(run, run_dir, *init_arguments)
    assert busy_status == 2, (
        "T28: the second writer exited "
        + str(busy_status)
        + " printing "
        + repr(busy_output)
        + " and "
        + repr(busy_error)
    )
    assert refusal_code(busy_output) == "RUN_BUSY", (
        "T28: the second writer reported " + repr(busy_output)
    )
    assert not os.path.exists(os.path.join(run_dir, "run.json")), (
        "T28: the second writer committed a document while the lock was taken"
    )
    assert os.path.exists(lock_path), "T28: the second writer removed a lock it never took"
    assert sorted(os.listdir(run_dir)) == ["run.lock", "staging"], (
        "T28: the run directory holds " + repr(sorted(os.listdir(run_dir)))
    )

    os.unlink(lock_path)
    free_status, free_output, free_error = machine_run(run, run_dir, *init_arguments)
    assert free_status == 0, (
        "T28: the same mutation with the lock free exited "
        + str(free_status)
        + " printing "
        + repr(free_output)
        + " and "
        + repr(free_error)
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    assert document["revision"] == 1, (
        "T28: the released lock left revision " + repr(document["revision"])
    )
    assert sorted(os.listdir(run_dir)) == ["config.json", "run.json", "staging"], (
        "T28: the released lock left " + repr(sorted(os.listdir(run_dir)))
    )


def test_a_corrupt_state_is_refused_and_never_repaired(run, tmp_path):
    """atelier state T29: a corrupt state is refused and never repaired"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head, goal_bytes=goal_bytes)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)
    document_path = os.path.join(run_dir, "run.json")

    init_status, init_output, init_error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert init_status == 0, (
        "T29: init exited "
        + str(init_status)
        + " printing "
        + repr(init_output)
        + " and "
        + repr(init_error)
    )
    with open(document_path, "rb") as handle:
        healthy_bytes = handle.read()
    healthy = json.loads(healthy_bytes.decode("utf-8"))

    status, status_output, status_error = machine_run(run, run_dir, "status", "--json")
    assert status == 0, (
        "T29: status of the healthy document exited "
        + str(status)
        + " printing "
        + repr(status_output)
        + " and "
        + repr(status_error)
    )
    assert json.loads(status_output) == healthy, (
        "T29: status printed " + repr(status_output) + " for the healthy document"
    )
    summary_status, summary_output, summary_error = machine_run(run, run_dir, "status")
    assert summary_status == 0 and summary_output.strip() != "", (
        "T29: the plain status exited "
        + str(summary_status)
        + " printing "
        + repr(summary_output)
        + " and "
        + repr(summary_error)
    )

    first_receipt = healthy["receipts"][0]
    unmonotonic = dict(healthy)
    unmonotonic["receipts"] = [
        first_receipt,
        dict(first_receipt, revision=3, requestId="R-2"),
        dict(first_receipt, revision=2, requestId="R-3"),
    ]
    unmonotonic["revision"] = 2
    without_sealed = {
        key: entry for key, entry in healthy.items() if key != "sealedAttempts"
    }
    corruptions = (
        ("malformed JSON", b"{ this is not json\n"),
        (
            "unknown key",
            (json.dumps(dict(healthy, supervisor="nobody"), indent=2) + "\n").encode("utf-8"),
        ),
        (
            "bad request hash",
            (json.dumps(dict(healthy, requestSha256="0" * 64), indent=2) + "\n").encode("utf-8"),
        ),
        ("non-monotonic receipts", (json.dumps(unmonotonic, indent=2) + "\n").encode("utf-8")),
        (
            "missing sealed attempts",
            (json.dumps(without_sealed, indent=2) + "\n").encode("utf-8"),
        ),
        (
            "sealed attempts as an array",
            (json.dumps(dict(healthy, sealedAttempts=[]), indent=2) + "\n").encode("utf-8"),
        ),
    )
    for label, corrupt in corruptions:
        with open(document_path, "wb") as handle:
            handle.write(corrupt)
        status, output, error = machine_run(run, run_dir, "status", "--json")
        assert status == 2, (
            "T29: "
            + label
            + " exited "
            + str(status)
            + " printing "
            + repr(output)
            + " and "
            + repr(error)
        )
        assert refusal_code(output) == "STORE_INCONSISTENT", (
            "T29: " + label + " reported " + repr(output)
        )
        with open(document_path, "rb") as handle:
            after = handle.read()
        assert after == corrupt, "T29: " + label + " was rewritten instead of refused"
        assert sorted(os.listdir(run_dir)) == ["config.json", "run.json", "staging"], (
            "T29: " + label + " left " + repr(sorted(os.listdir(run_dir)))
        )


def test_a_domain_rejection_registers_a_receipt_and_keeps_the_phase(run, tmp_path):
    """atelier state T30: a domain rejection registers a receipt and keeps the phase"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    red_check = {"argv": ["python3", "-c", "raise SystemExit(1)"], "cwd": ".", "timeoutMs": 30000}
    goal_path, goal_bytes = approved_goal(base, red_check)
    manifest = manifest_for(plan_bytes, head, red_check, goal_bytes)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)
    document_path = os.path.join(run_dir, "run.json")

    init_status, init_output, init_error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert init_status == 0, (
        "T30: init exited "
        + str(init_status)
        + " printing "
        + repr(init_output)
        + " and "
        + repr(init_error)
    )

    baseline_status, baseline_output, baseline_error = machine_run(
        run,
        run_dir,
        "coverage-decide",
        "--pass",
        "1",
        "--response-file",
        str(FIXTURES / "coverage-response-allow.json"),
        "--request-id",
        "C-1",
        "--expected-revision",
        "1",
    )
    assert baseline_status == 0, (
        "T30: the coverage of the run exited "
        + str(baseline_status)
        + " printing "
        + repr(baseline_output)
        + " and "
        + repr(baseline_error)
    )
    baseline_status, baseline_output, baseline_error = machine_run(
        run, run_dir, "baseline", "--request-id", "B-1", "--expected-revision", "2"
    )
    assert baseline_status == 1, (
        "T30: the red baseline exited "
        + str(baseline_status)
        + " printing "
        + repr(baseline_output)
        + " and "
        + repr(baseline_error)
    )
    receipt = json.loads(baseline_output)
    assert receipt["code"] == "BASELINE_FAILED", (
        "T30: the rejection carries " + repr(receipt["code"])
    )
    assert receipt["outcome"] == "rejected", (
        "T30: the rejection outcome is " + repr(receipt["outcome"])
    )
    assert receipt["guard"] is not None and receipt["guard"]["status"] == "failed", (
        "T30: the rejection guard is " + repr(receipt["guard"])
    )

    with open(document_path, "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    assert document["revision"] == 3, (
        "T30: the rejection left revision " + repr(document["revision"])
    )
    assert document["state"] == "initialized", (
        "T30: the rejection left state " + repr(document["state"])
    )
    assert len(document["receipts"]) == 3, (
        "T30: the document holds " + repr(len(document["receipts"])) + " receipts"
    )
    assert document["receipts"][-1] == receipt, (
        "T30: the committed receipt is "
        + repr(document["receipts"][-1])
        + " beside "
        + repr(receipt)
    )
    assert document["receipts"][-1]["from"] == "initialized", (
        "T30: the rejection came from " + repr(document["receipts"][-1]["from"])
    )
    assert document["attempts"] == {
        "implementation": 0,
        "repair": 0,
        "review": 0,
        "decision": 1,
    }, "T30: the rejection moved the counters to " + repr(document["attempts"])
    assert document["verdict"] is None, (
        "T30: the rejection set the verdict " + repr(document["verdict"])
    )
    assert sorted(os.listdir(run_dir)) == ["config.json", "run.json", "staging"], (
        "T30: the rejection left " + repr(sorted(os.listdir(run_dir)))
    )


def test_init_freezes_one_threshold_per_family_and_refuses_a_value_it_cannot_read_and_the_retired_name(
    run, tmp_path, monkeypatch
):
    """atelier state T159: init freezes one threshold per family and refuses a value it cannot read and the retired name"""
    EXPECTED = (
        ("plan", "ATELIER_DECISION_THRESHOLD_PLAN", 0.70),
        ("commit", "ATELIER_DECISION_THRESHOLD_COMMIT", 0.70),
        ("delete", "ATELIER_DECISION_THRESHOLD_DELETE", 0.93),
        ("push", "ATELIER_DECISION_THRESHOLD_PUSH", 0.85),
        ("rebase", "ATELIER_DECISION_THRESHOLD_REBASE", 0.93),
        ("global-install", "ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL", 0.93),
        ("open-pr", "ATELIER_DECISION_THRESHOLD_OPEN_PR", 0.85),
        ("refactor", "ATELIER_DECISION_THRESHOLD_REFACTOR", 0.70),
    )
    RETIRED = "ATELIER_DECISION_THRESHOLD"
    LADDER = {kind: default for kind, name, default in EXPECTED}
    CLEARED = tuple(name for kind, name, default in EXPECTED) + (
        RETIRED,
        "ATELIER_DECISION_STATE_BYTES",
        "ATELIER_DECISION_STATE_BYTES_SECOND",
        "ATELIER_DECISION_TIMEOUT_SECONDS",
        "SYSTEMONE_BASE_URL",
        "SYSTEMONE_API_KEY",
        "SYSTEMONE_MODEL",
    )
    ACCOUNT = (
        ("SYSTEMONE_BASE_URL", "https://example.test/v1/systemone"),
        ("SYSTEMONE_API_KEY", "fixture-account-key-not-a-real-credential"),
        ("SYSTEMONE_MODEL", "fixture-account-model"),
    )

    def required(module, name):
        value = getattr(module, name, None)
        assert value is not None, "T159: the module does not carry " + name
        return value

    def refusal(output):
        document = json.loads(output)
        return document["error"]["code"], document["error"]["detail"]

    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = {
        "schemaVersion": SCHEMA_FOUR,
        "runId": "run-thresholds",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "goalSha256": hashlib.sha256(goal_bytes).hexdigest(),
        },
        "steps": [
            {
                "repo": "repo",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
                "contextPaths": [],
            }
        ],
        "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)

    def open_run(name, extra=None):
        for cleared in CLEARED:
            monkeypatch.delenv(cleared, raising=False)
        for name_of, value in ACCOUNT:
            monkeypatch.setenv(name_of, value)
        for name_of, value in (extra or {}).items():
            monkeypatch.setenv(name_of, value)
        run_dir = os.path.join(base, name)
        os.makedirs(run_dir)
        plan_path = staged_plan(run_dir, plan_bytes)
        status, output, error = machine_run(
            run,
            run_dir,
            "init",
            "--repo",
            repo,
            "--request",
            request_path,
            "--plan",
            plan_path,
            "--goal",
            goal_path,
            "--request-id",
            "R-1",
            "--expected-revision",
            "0",
        )
        return run_dir, status, output, error

    # A fresh init freezes one threshold per family and the single name is gone.
    run_dir, status, output, error = open_run("run-default")
    assert status == 0, (
        "T159: a fresh init exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    config_path = os.path.join(run_dir, "config.json")
    assert os.path.isfile(config_path), "T159: init wrote no config.json"
    with open(config_path, "rb") as handle:
        sealed = json.loads(handle.read().decode("utf-8"))
    assert sealed["config"].get("thresholds") == LADDER, (
        "T159: the frozen thresholds are " + repr(sealed["config"].get("thresholds"))
    )
    assert "threshold" not in sealed["config"], (
        "T159: the frozen configuration still carries " + repr(sealed["config"].get("threshold"))
    )
    assert sorted(sealed["config"]) == [
        "stateBytes",
        "stateBytesSecond",
        "thresholds",
        "timeoutSeconds",
    ], "T159: the frozen configuration carries " + repr(sorted(sealed["config"]))

    # One per-family override moves that family alone.
    run_dir, status, output, error = open_run(
        "run-push", {"ATELIER_DECISION_THRESHOLD_PUSH": "0.88"}
    )
    assert status == 0, (
        "T159: the push override exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    with open(os.path.join(run_dir, "config.json"), "rb") as handle:
        sealed = json.loads(handle.read().decode("utf-8"))
    assert sealed["config"].get("thresholds") == dict(LADDER, push=0.88), (
        "T159: the frozen thresholds are " + repr(sealed["config"].get("thresholds"))
    )

    # A present value the seat cannot read is refused, and nothing is frozen.
    for name, raw, kind in (
        ("ATELIER_DECISION_THRESHOLD_COMMIT", "1.5", "commit"),
        ("ATELIER_DECISION_THRESHOLD_PLAN", "abc", "plan"),
    ):
        run_dir, status, output, error = open_run("run-bad-" + kind, {name: raw})
        assert status == 2, (
            "T159: with "
            + name
            + " = "
            + repr(raw)
            + " init exited "
            + str(status)
            + " printing "
            + repr(output)
        )
        code, detail = refusal(output)
        assert code == "DECISION_INVALID", "T159: " + name + " refused with " + repr(code)
        expected = name + " must be a number between 0 and 1, got " + repr(raw)
        assert detail == expected, "T159: " + name + " refused with " + repr(detail)
        for written in ("config.json", "run.json"):
            assert not os.path.exists(os.path.join(run_dir, written)), (
                "T159: with " + name + " init wrote " + written
            )

    # The retired single name is refused, naming the eight replacements.
    run_dir, status, output, error = open_run("run-retired", {RETIRED: "0.8"})
    assert status == 2, (
        "T159: with the retired name init exited "
        + str(status)
        + " printing "
        + repr(output)
    )
    code, detail = refusal(output)
    assert code == "DECISION_INVALID", (
        "T159: the retired name refused with " + repr(code)
    )
    expected = RETIRED + " is retired: name one threshold per family with " + ", ".join(
        name for kind, name, default in EXPECTED
    )
    assert detail == expected, "T159: the retired name refused with " + repr(detail)
    for kind, name, default in EXPECTED:
        assert name in detail, (
            "T159: the refusal does not name " + name + ": " + repr(detail)
        )
    assert not os.path.exists(os.path.join(run_dir, "config.json")), (
        "T159: the retired name still froze a configuration"
    )

    # The ladder and the names the module publishes.
    defaults = required(decision, "DEFAULT_THRESHOLDS")
    assert dict(defaults) == LADDER, "T159: the defaults are " + repr(dict(defaults))
    kinds = required(decision, "THRESHOLD_KINDS")
    assert tuple(kinds) == tuple(kind for kind, name, default in EXPECTED), (
        "T159: the families are " + repr(tuple(kinds))
    )
    variable = required(decision, "threshold_variable")
    assert variable("global-install") == "ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL", (
        "T159: the install variable is " + repr(variable("global-install"))
    )
    for kind, name, default in EXPECTED:
        assert variable(kind) == name, (
            "T159: the variable of " + kind + " is " + repr(variable(kind))
        )
    plan_kind = required(decision, "PLAN_KIND")
    assert plan_kind == "plan", "T159: the plan family is " + repr(plan_kind)
    retired = required(decision, "RETIRED_THRESHOLD_VARIABLE")
    assert retired == RETIRED, "T159: the retired name is " + repr(retired)


def test_a_frozen_configuration_written_before_the_threshold_families_reads_its_one_threshold_for_all_eight(
    tmp_path,
):
    """atelier state T161: a frozen configuration written before the threshold families reads its one threshold for all eight"""

    def canonical(value):
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )

    THRESHOLD = 0.77
    FAMILIES = (
        "plan",
        "commit",
        "delete",
        "push",
        "rebase",
        "global-install",
        "open-pr",
        "refactor",
    )
    legacy = {
        "stateBytes": 65536,
        "stateBytesSecond": 131072,
        "threshold": THRESHOLD,
        "timeoutSeconds": 120.0,
    }
    families = {
        "stateBytes": 65536,
        "stateBytesSecond": 131072,
        "thresholds": {kind: THRESHOLD for kind in FAMILIES},
        "timeoutSeconds": 120.0,
    }
    sealed = {
        "approvedPlanSha256": "1" * 64,
        "command": "init",
        "config": legacy,
        "repos": [{"name": "repo", "branch": "run-branch", "head": "2" * 40}],
        "requestSha256": "3" * 64,
    }

    class CountedTransport:
        source = "response-file"

        def __init__(self, text):
            self.text = text
            self.calls = 0

        def fetch(self, request):
            self.calls += 1
            return decision.Pass(self.text)

    base = str(tmp_path)

    def run_dir_of(name, frozen, payload_frozen):
        directory = os.path.join(base, name)
        os.makedirs(directory)
        payload = dict(sealed, config=payload_frozen)
        document = {
            "repos": [{"name": "repo", "branch": "run-branch"}],
            "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": "2" * 40}],
            "receipts": [
                {
                    "payloadSha256": hashlib.sha256(
                        canonical(payload).encode("utf-8")
                    ).hexdigest()
                }
            ],
        }
        with open(os.path.join(directory, "config.json"), "wb") as handle:
            handle.write((canonical({"config": frozen, "sealed": payload}) + "\n").encode("utf-8"))
        return directory, document

    # The configuration this run froze before the families existed keeps reading.
    directory, document = run_dir_of("legacy", legacy, legacy)
    read = machine.read_config(directory, document)
    assert isinstance(read, machine.Pass), (
        "T161: the legacy configuration was refused: " + repr(read)
    )
    assert read.value.get("thresholds") == {kind: THRESHOLD for kind in FAMILIES}, (
        "T161: the normalized configuration is " + repr(read.value)
    )
    assert "threshold" not in read.value, (
        "T161: the normalized configuration is " + repr(read.value)
    )

    environ = machine.frozen_environment(read.value)
    config = decision.config_from_environment(environ, use_response_file=True)
    assert isinstance(config, decision.Pass), "T161: the environment was refused: " + repr(config)
    assert dict(config.value.thresholds) == {kind: THRESHOLD for kind in FAMILIES}, (
        "T161: the eight families resolved to " + repr(dict(config.value.thresholds))
    )
    for kind in FAMILIES:
        resolved = decision.threshold_for(config.value, kind)
        assert isinstance(resolved, decision.Pass), (
            "T161: " + kind + " was refused: " + repr(resolved)
        )
        assert resolved.value.value == THRESHOLD, (
            "T161: " + kind + " resolved to " + repr(resolved.value.value)
        )

    question = decision.DecisionQuestion(
        instructions="Decide the delete.",
        criteria={"allow": "the delete stays in the approved paths", "deny": "the delete leaves them"},
    )
    built = decision.build_request(
        "response-file", None, "{\"step\": 1}", {"q1": question}
    )
    assert isinstance(built, decision.Pass), "T161: the request was refused: " + repr(built)
    threshold = decision.threshold_for(config.value, "delete")
    assert isinstance(threshold, decision.Pass), (
        "T161: the delete family was refused: " + repr(threshold)
    )
    decided = decision.decide(
        built.value,
        threshold.value,
        CountedTransport(
            canonical({"answers": {"q1": {"probabilities": {"allow": 0.9, "deny": 0.05}}}})
        ),
    )
    assert isinstance(decided, decision.Pass), "T161: the decision was refused: " + repr(decided)
    assert decided.value.threshold == THRESHOLD and decided.value.thresholdKind == "delete", (
        "T161: the decision recorded "
        + repr((decided.value.threshold, decided.value.thresholdKind))
    )
    assert decided.value.as_document()["thresholdKind"] == "delete", (
        "T161: the receipt records " + repr(decided.value.as_document())
    )

    # A legacy number that is not a number, both shapes at once, two shapes in one file, a
    # sealed family whose number is another one, a boolean threshold and an integer no float
    # holds are a store that cannot be read.
    moved_families = dict(families, thresholds=dict(families["thresholds"], push=0.88))
    for name, frozen, payload_frozen in (
        ("not-a-number", dict(legacy, threshold="0.77"), dict(legacy, threshold="0.77")),
        (
            "both",
            dict(legacy, thresholds={kind: THRESHOLD for kind in FAMILIES}),
            dict(legacy, thresholds={kind: THRESHOLD for kind in FAMILIES}),
        ),
        ("mixed", legacy, families),
        ("sealed-differs", moved_families, families),
        ("boolean", dict(legacy, threshold=True), dict(legacy, threshold=True)),
        ("huge", dict(legacy, threshold=10 ** 400), dict(legacy, threshold=10 ** 400)),
    ):
        directory, document = run_dir_of(name, frozen, payload_frozen)
        refused = machine.read_config(directory, document)
        assert isinstance(refused, machine.Failure), (
            "T161: " + name + " was read as " + repr(refused)
        )
        assert refused.code == "STORE_INCONSISTENT", (
            "T161: " + name + " carries " + repr(refused.code)
        )


def test_an_invalid_goal_or_a_step_outside_it_creates_no_run_and_spends_no_decision(
    run, tmp_path
):
    """atelier state T173: an invalid goal or a step outside it creates no run and spends no decision"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    check = {
        "argv": ["python3", "-m", "pytest", "tests/atelier", "-q"],
        "cwd": ".",
        "timeoutMs": 300000,
    }
    refused = (
        ("an invalid goal", "goal-no-prose.md", "skills/coding/pablo-atelier/scripts/atelier_kernel.py", "GOAL_INVALID"),
        ("a step outside the goal", "goal-valid.md", "scripts/check_repo.py", "TICKET_OUTSIDE_GOAL"),
    )
    for position, (label, goal_fixture, allowed, code) in enumerate(refused):
        goal_bytes = (FIXTURES / goal_fixture).read_bytes()
        goal_path = os.path.join(base, "goal-" + str(position) + ".md")
        with open(goal_path, "wb") as handle:
            handle.write(goal_bytes)
        case_plan = plan_declaring(plan_bytes, [(allowed,)])
        manifest = {
            "schemaVersion": SCHEMA_FOUR,
            "runId": "run-goal-guard",
            "approvedPlan": {
                "sha256": hashlib.sha256(case_plan).hexdigest(),
                "goalSha256": hashlib.sha256(goal_bytes).hexdigest(),
            },
            "steps": [
                {
                    "repo": "repo",
                    "allowedPaths": [allowed],
                    "contextPaths": [],
                }
            ],
            "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
            "planQuestions": [],
            "operations": [],
        }
        request_path = os.path.join(base, "request-" + str(position) + ".json")
        write_json(request_path, manifest)
        run_dir = os.path.join(base, "run-" + str(position))
        os.makedirs(run_dir)
        plan_path = staged_plan(run_dir, case_plan)

        status, output, error = machine_run(
            run,
            run_dir,
            "init",
            "--repo",
            repo,
            "--request",
            request_path,
            "--plan",
            plan_path,
            "--goal",
            goal_path,
            "--request-id",
            "R-1",
            "--expected-revision",
            "0",
        )
        assert status == 2, (
            "T173: "
            + label
            + " exited "
            + str(status)
            + " printing "
            + repr(output)
            + " and "
            + repr(error)
        )
        assert refusal_code(output) == code, (
            "T173: " + label + " reported " + repr(output)
        )
        for written in ("run.json", "config.json"):
            assert not os.path.exists(os.path.join(run_dir, written)), (
                "T173: " + label + " wrote " + written
            )
        assert sorted(os.listdir(run_dir)) == ["staging"], (
            "T173: " + label + " left " + repr(sorted(os.listdir(run_dir)))
        )


def test_init_seals_the_goal_and_its_hash_and_no_approval(run, tmp_path):
    """atelier state T172: init seals the goal and its hash and no approval"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_bytes = (FIXTURES / "goal-valid.md").read_bytes()
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal_bytes)
    manifest = json.loads((FIXTURES / "request-valid.json").read_text(encoding="utf-8"))
    manifest["steps"][0]["repo"] = "repo"
    manifest["workspaces"] = [{"repo": "repo", "branch": "run-branch", "baseCommit": head}]
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)

    status, output, error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 0, (
        "T172: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )

    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    document_keys = (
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
    assert sorted(document) == sorted(document_keys), (
        "T172: the document carries " + repr(sorted(document))
    )
    assert document["schemaVersion"] == SCHEMA_FOUR, (
        "T172: schemaVersion is " + repr(document["schemaVersion"])
    )
    assert "approval" not in document and "approvedAt" not in document, (
        "T172: the document still carries an approval"
    )
    assert document["goalText"] == goal_bytes.decode("utf-8"), (
        "T172: the sealed goal text differs from the goal"
    )
    assert document["goalSha256"] == hashlib.sha256(goal_bytes).hexdigest(), (
        "T172: goalSha256 is " + repr(document["goalSha256"])
    )
    assert document["coverageDecision"] == {
        "questionId": "goal-coverage",
        "status": "pending",
        "goalSha256": hashlib.sha256(goal_bytes).hexdigest(),
        "planSha256": hashlib.sha256(plan_bytes).hexdigest(),
        "receiptRef": None,
        "escalation": {
            "stage": "pass-1",
            "projections": [],
            "analyst": None,
        },
    }, "T172: the coverage decision is " + repr(document["coverageDecision"])
    assert machine.validate_document(document) == [], (
        "T172: validate_document raised " + repr(machine.validate_document(document))
    )


def test_a_coverage_record_that_names_another_question_status_goal_or_receipt_is_a_corrupt_store(
    run, tmp_path
):
    """atelier state T209: a coverage record that names another question, status, goal or receipt is a corrupt store"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_bytes = (FIXTURES / "goal-valid.md").read_bytes()
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal_bytes)
    manifest = json.loads((FIXTURES / "request-valid.json").read_text(encoding="utf-8"))
    manifest["steps"][0]["repo"] = "repo"
    manifest["workspaces"] = [{"repo": "repo", "branch": "run-branch", "baseCommit": head}]
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)
    status, output, error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 0, (
        "T209: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    document_path = os.path.join(run_dir, "run.json")
    with open(document_path, "rb") as handle:
        valid_text = handle.read().decode("utf-8")
    valid = json.loads(valid_text)

    def damaged(label, mutate):
        document = json.loads(valid_text)
        mutate(document["coverageDecision"])
        text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        with open(document_path, "wb") as handle:
            handle.write(text.encode("utf-8"))
        status, output, error = machine_run(run, run_dir, "status", "--json")
        assert status == 2, (
            "T209: " + label + " exited " + str(status) + " printing " + repr(output)
        )
        assert refusal_code(output) == "STORE_INCONSISTENT", (
            "T209: " + label + " reported " + repr(refusal_code(output))
        )
        with open(document_path, "rb") as handle:
            unchanged = handle.read().decode("utf-8")
        assert unchanged == text, "T209: " + label + " rewrote the damaged document"
        with open(document_path, "wb") as handle:
            handle.write(valid_text.encode("utf-8"))

    damaged("another questionId", lambda record: record.update({"questionId": "other"}))
    damaged("an unknown status", lambda record: record.update({"status": "authorized"}))
    damaged(
        "another goalSha256",
        lambda record: record.update(
            {"goalSha256": hashlib.sha256(b"another goal").hexdigest()}
        ),
    )
    damaged(
        "a receiptRef without requestId",
        lambda record: record.update({"receiptRef": {"revision": 1}}),
    )
    damaged(
        "an escalation without analyst",
        lambda record: record["escalation"].pop("analyst"),
    )
    assert valid["coverageDecision"]["status"] == "pending", (
        "T209: the valid document carries " + repr(valid["coverageDecision"]["status"])
    )


def test_verify_reuses_the_green_receipt_of_the_committed_tree(run, tmp_path, monkeypatch):
    """atelier state T22: verify reuses the green receipt of the committed tree"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    marker = os.path.join(base, "check-runs.txt")
    check_argv = (
        "python3",
        "-c",
        "open(" + repr(marker) + ", 'a', encoding='utf-8').write('run\\n')",
    )
    ctx = walked_run(run, base, "reuse", check_argv=check_argv)
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T22: the walked run is " + repr(document["state"])
    )
    committed = document["attempt"]["commitHead"]
    assert committed == git(ctx["repo"], "rev-parse", "HEAD"), (
        "T22: the committed tree is " + repr(committed)
    )
    named = str(document["attempt"]["kind"]) + " attempt " + str(document["attempt"]["number"])

    before = marker_runs(marker)
    assert before >= 1, "T22: the approved check ran " + str(before) + " time(s) before verify"
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, "T22: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    verified = json.loads(output)
    entries = {entry["name"]: entry for entry in verified["guard"]["checks"]}
    assert entries["ticket-check"]["status"] == "passed", (
        "T22: the verification guard is " + repr(entries["ticket-check"])
    )
    detail = entries["ticket-check"]["detail"]
    assert "the green receipt of " in detail and named in detail, (
        "T22: the verification guard names " + repr(detail)
    )
    after = marker_runs(marker)
    assert after == before, (
        "T22: verify ran the approved check " + str(after - before) + " more time(s)"
    )
    assert document_of(ctx["run"])["state"] == "verified", (
        "T22: the verification left " + repr(document_of(ctx["run"])["state"])
    )


def test_verify_runs_the_check_when_no_receipt_covers_the_committed_tree(
    run, tmp_path, monkeypatch
):
    """atelier state T23: verify runs the check when no receipt covers the committed tree"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    marker = os.path.join(base, "check-runs.txt")
    check_argv = (
        "python3",
        "-c",
        "open(" + repr(marker) + ", 'a', encoding='utf-8').write('run\\n')",
    )
    ctx = walked_run(run, base, "fresh", check_argv=check_argv)
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T23: the walked run is " + repr(document["state"])
    )
    # Both records of the attempt carry the tree the guard measured before the
    # commit: the head is the base of the attempt and the tree is not clean, so no
    # receipt names the committed tree.
    for sealed in (document["attempt"], document["sealedAttempts"]["implementation"]):
        sealed["tree"]["head"] = sealed["tree"]["base"]
        sealed["tree"]["clean"] = False
    write_json(os.path.join(ctx["run"], "run.json"), document)

    before = marker_runs(marker)
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, "T23: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    after = marker_runs(marker)
    assert after == before + 1, (
        "T23: verify ran the approved check " + str(after - before) + " time(s) instead of once"
    )
    verified = json.loads(output)
    entries = {entry["name"]: entry for entry in verified["guard"]["checks"]}
    assert entries["ticket-check"]["status"] == "passed", (
        "T23: the verification guard is " + repr(entries["ticket-check"])
    )
    detail = entries["ticket-check"]["detail"]
    assert "the green receipt of " not in detail and "finished with exit 0" in detail, (
        "T23: the verification guard is " + repr(detail)
    )


def run_repo(base, name, branch):
    """A repository init measures: the directory name is its measured name and the branch is its run branch."""
    directory = os.path.join(base, name)
    os.makedirs(directory)
    git(directory, "init", "-q")
    git(directory, "config", "user.name", "atelier")
    git(directory, "config", "user.email", "atelier")
    git(directory, "checkout", "-q", "-b", branch)
    with open(os.path.join(directory, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(directory, "add", "notes.txt")
    git(directory, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    return directory, git(directory, "rev-parse", "HEAD")


def test_init_seals_the_measured_identity_of_every_declared_repository(run, tmp_path):
    """atelier state T6: init measures each repository it is handed"""
    base = str(tmp_path)
    repo_a, head_a = run_repo(base, "repo-a", "run-a")
    repo_b, head_b = run_repo(base, "repo-b", "run-b")
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head_a, goal_bytes=goal_bytes)
    manifest["steps"] = [
        {
            "repo": "repo-a",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ]
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": head_a},
        {"repo": "repo-b", "branch": "run-b", "baseCommit": head_b},
    ]
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)

    status, output, error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo_b,
        "--repo",
        repo_a,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 0, (
        "T6: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    assert document["repos"] == [
        {
            "name": "repo-a",
            "dir": os.path.realpath(repo_a),
            "branch": "run-a",
            "head": head_a,
        },
        {
            "name": "repo-b",
            "dir": os.path.realpath(repo_b),
            "branch": "run-b",
            "head": head_b,
        },
    ], "T6: the measured repositories are " + repr(document["repos"])
    assert document["workspaces"] == [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": head_a},
        {"repo": "repo-b", "branch": "run-b", "baseCommit": head_b},
    ], "T6: the sealed workspaces are " + repr(document["workspaces"])


def test_init_refuses_a_base_commit_that_is_not_the_head_its_repository_carries(run, tmp_path):
    """atelier state T7: a wrong base commit stops before any artifact"""
    base = str(tmp_path)
    repo_a, head_a = run_repo(base, "repo-a", "run-a")
    repo_b, head_b = run_repo(base, "repo-b", "run-b")
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head_a, goal_bytes=goal_bytes)
    manifest["steps"] = [
        {
            "repo": "repo-a",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ]
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": head_a},
        {"repo": "repo-b", "branch": "run-b", "baseCommit": "0" * 40},
    ]
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)

    status, output, error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo_a,
        "--repo",
        repo_b,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 2, (
        "T7: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    assert refusal_code(output) == "WORKSPACE_MISMATCH", (
        "T7: the wrong base commit reported " + repr(output)
    )
    assert "repo-b" in json.loads(output)["error"]["detail"], (
        "T7: the refusal names " + repr(json.loads(output)["error"]["detail"])
    )
    assert sorted(os.listdir(run_dir)) == ["staging"], (
        "T7: the refused init sealed " + repr(sorted(os.listdir(run_dir)))
    )


STATE_PROJECTION_KEYS = (
    "runId",
    "state",
    "revision",
    "attempt",
    "planQuestions",
    "escalation",
    "refactor",
    "review",
    "pendingOperation",
    "next",
)


def test_every_write_receipt_carries_the_complete_run_state(run, tmp_path):
    """atelier state T7: every write receipt carries the complete run state"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head, goal_bytes=goal_bytes)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)

    status, output, error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 0, (
        "T7: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    receipt = json.loads(output)
    assert "state" in receipt, "T7: the receipt prints " + repr(sorted(receipt))
    printed = receipt["state"]
    assert sorted(printed) == sorted(STATE_PROJECTION_KEYS), (
        "T7: the receipt state carries " + repr(sorted(printed))
    )
    assert printed == {
        "runId": "run-fixture",
        "state": "initialized",
        "revision": 1,
        "attempt": None,
        "planQuestions": "closed",
        "escalation": {"scope": "coverage", "stage": "pass-1"},
        "refactor": None,
        "review": None,
        "pendingOperation": None,
        "next": "coverage-decide",
    }, "T7: the receipt state is " + repr(printed)
    with open(os.path.join(run_dir, "run.json"), encoding="utf-8") as handle:
        document = json.load(handle)
    assert printed == machine.run_state_projection(document), (
        "T7: the receipt state is not the projection of the run document: " + repr(printed)
    )
    assert document["receipts"][-1]["state"] == printed, (
        "T7: the stored receipt carries " + repr(document["receipts"][-1].get("state", "nothing"))
    )


def status_rows(output):
    """Return the rows `M status` prints, read as the name and the token of every one."""
    rows = {}
    for line in output.strip().split("\n"):
        name, _, value = line.partition("=")
        rows[name] = value
    return rows


def state_token(value):
    """Return one value of a state projection as the one token a status row spells."""
    if value is None:
        return "none"
    if isinstance(value, list):
        return ",".join(str(entry) for entry in value) if value else "none"
    return str(value)


def spelled_rows(projection):
    """Return the rows one state projection spells, each nested field under the key that holds it."""
    rows = {}
    for key, value in projection.items():
        if isinstance(value, dict):
            for inner, entry in value.items():
                rows[key + "." + inner] = state_token(entry)
        else:
            rows[key] = state_token(value)
    return rows


def test_status_and_a_write_receipt_print_the_same_state_projection(run, tmp_path):
    """atelier state T8: status and a write receipt print the same state projection"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path, goal_bytes = approved_goal(base)
    manifest = manifest_for(plan_bytes, head, goal_bytes=goal_bytes)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan_bytes)

    status, output, error = machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 0, (
        "T8: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    printed = json.loads(output)["state"]
    status, status_output, status_error = machine_run(run, run_dir, "status")
    assert status == 0, (
        "T8: status exited "
        + str(status)
        + " printing "
        + repr(status_output)
        + " and "
        + repr(status_error)
    )
    assert status_output.strip().split("\n") == [
        "runId=run-fixture",
        "state=initialized",
        "revision=1",
        "attempt=none",
        "planQuestions=closed",
        "escalation.scope=coverage",
        "escalation.stage=pass-1",
        "refactor=none",
        "review=none",
        "pendingOperation=none",
        "next=coverage-decide",
    ], "T8: status printed " + repr(status_output)
    assert status_rows(status_output) == spelled_rows(printed), (
        "T8: status printed "
        + repr(status_rows(status_output))
        + " beside the receipt state "
        + repr(printed)
    )


def test_a_rejected_transition_carries_the_state_it_keeps(run, tmp_path):
    """atelier state T9: a rejected transition carries the state it keeps"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T9: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    dispatched(run, ctx)
    write_outside(ctx)
    before = document_of(ctx["run"])

    status, output, error = guard_attempt(run, ctx)
    assert status == 1, (
        "T9: the guard over the offender exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rejected = json.loads(output)["receipts"][-1]
    assert rejected["outcome"] == "rejected" and rejected["code"] == "DIFF_OUTSIDE_PATHS", (
        "T9: the refused guard carries " + repr(rejected["outcome"]) + " and " + repr(rejected["code"])
    )
    assert rejected["revision"] == before["revision"] + 2, (
        "T9: the refused guard moved the revision from "
        + repr(before["revision"])
        + " to "
        + repr(rejected["revision"])
    )
    assert rejected["state"] == {
        "runId": "run-offline",
        "state": "implementation-recorded",
        "revision": before["revision"] + 2,
        "attempt": {"kind": "implementation", "steps": [1], "repos": []},
        "planQuestions": "closed",
        "escalation": None,
        "refactor": None,
        "review": None,
        "pendingOperation": None,
        "next": "step-close",
    }, "T9: the refused guard prints the state " + repr(rejected.get("state", "nothing"))
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", (
        "T9: the refused guard left " + repr(document["state"])
    )
    assert document["receipts"][-1]["state"] == rejected["state"], (
        "T9: the stored receipt carries "
        + repr(document["receipts"][-1].get("state", "nothing"))
    )
    assert rejected["state"] == machine.run_state_projection(document), (
        "T9: the refused receipt state is not the projection of the run document"
    )


def parser_subcommands():
    """The subcommands the parser of the machine accepts."""
    for action in machine.build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return list(action.choices)
    return []


def test_every_state_names_a_command_the_parser_accepts():
    """atelier state T210: every state names a command the parser accepts"""
    accepted = set(parser_subcommands()) | {"none"}
    named = {}
    for state in machine.RUN_STATES:
        printed = machine.run_state_projection({"state": state})
        named[state] = printed["next"]
        assert printed["next"] in accepted, (
            "T210: the state "
            + state
            + " names the command "
            + repr(printed["next"])
            + " the parser refuses, and the run prints "
            + repr(printed)
        )
    assert sorted(named) == sorted(machine.RUN_STATES), (
        "T210: the projection named the states " + repr(sorted(named))
    )


FOLDED_NEXT = {
    "implementation-open": "step-close",
    "implementation-recorded": "step-close",
    "refactor-open": "refactor-decide",
    "refactor-dispatched": "step-close",
    "repair-dispatched": "step-close",
    "repair-recorded": "step-close",
    "fix-dispatched": "step-close",
}


def assert_folded_next(run, run_dir, state, seen):
    """Assert the receipt that reached a state and the status rows name the same next command."""
    expected = FOLDED_NEXT[state]
    printed = document_of(run_dir)["receipts"][-1]["state"]
    assert printed["state"] == state, (
        "T211: the receipt that reached " + state + " carries " + repr(printed)
    )
    assert printed["next"] == expected, (
        "T211: the state " + state + " names the command " + repr(printed["next"])
    )
    status, output, error = machine_run(run, run_dir, "status")
    assert status == 0, (
        "T211: status over "
        + state
        + " exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    rows = status_rows(output)
    assert rows["next"] == expected, (
        "T211: status over " + state + " printed the rows " + repr(rows)
    )
    assert rows["state"] == state, (
        "T211: status over " + state + " printed the state " + repr(rows["state"])
    )
    seen[state] = expected


def test_the_folded_states_name_the_close_and_the_refactor_stage_names_its_decision(run, tmp_path):
    """atelier state T211: the folded states name the close and the refactor stage names its decision"""
    seen = {}
    base = os.path.join(str(tmp_path), "folded-close")
    ctx = open_workflow_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T211: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    dispatched(run, ctx)
    assert_folded_next(run, ctx["run"], "implementation-open", seen)
    write_outside(ctx)
    status, output, error = guard_attempt(run, ctx)
    assert status == 1, (
        "T211: the guard over the offender exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert_folded_next(run, ctx["run"], "implementation-recorded", seen)
    os.remove(os.path.join(ctx["repo"], "outside", "data.txt"))
    write_step(ctx)
    status, output, error = guard_attempt(run, ctx, "G-2")
    assert status == 0, (
        "T211: the clean close exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-open")
    assert status == 0, (
        "T211: refactor-open exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert_folded_next(run, ctx["run"], "refactor-open", seen)
    block = candidates_file(ctx, candidate_rows())
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        "--response-file",
        str(FIXTURES / "refactor-response-one-allow-one-deny.json"),
        request_id="F-detect",
    )
    assert status == 0, (
        "T211: refactor-decide exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx),
        "--manifest",
        refactor_manifest(run, ctx),
        request_id="F-5",
    )
    assert status == 0, (
        "T211: refactor-plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert_folded_next(run, ctx["run"], "refactor-dispatched", seen)

    base = os.path.join(str(tmp_path), "folded-repair")
    ctx = open_workflow_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T211: the second baseline exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    implementation(run, ctx)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T211: review-start exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "review-record",
        "--work",
        review_work(ctx, 1, "workflow-items-block.json"),
        request_id="W-1",
    )
    assert status == 0, (
        "T211: the blocking review exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T211: repair-open exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx),
        "--manifest",
        repair_manifest(run, ctx),
        request_id="Q-1",
    )
    assert status == 0, (
        "T211: repair-start exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert_folded_next(run, ctx["run"], "repair-dispatched", seen)
    repair_reports(ctx)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 11\n")
    write_outside(ctx)
    status, output, error = guard_attempt(run, ctx, request_id="G-R1")
    assert status == 1, (
        "T211: the repair guard over the offender exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert_folded_next(run, ctx["run"], "repair-recorded", seen)
    os.remove(os.path.join(ctx["repo"], "outside", "data.txt"))
    status, output, error = guard_attempt(run, ctx, request_id="G-R2")
    assert status == 0, (
        "T211: the clean repair close exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T211: the review after repair exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    confirmed = confirming(
        "workflow-items-block.json",
        [
            confirmation_row(finding)
            for finding in document_of(ctx["run"])["review"]["confirms"]
        ],
    )
    status, output, error = change(
        run,
        ctx["run"],
        "review-record",
        "--work",
        review_work(
            ctx, 2, confirmed, base=document_of(ctx["run"])["review"]["rangeBase"]
        ),
        request_id="W-2",
    )
    assert status == 0, (
        "T211: the second blocking review exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    staged_fix_manifest(ctx)
    status, output, error = change(run, ctx["run"], "repair-start", request_id="K-1")
    assert status == 0, (
        "T211: the direct fix exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert_folded_next(run, ctx["run"], "fix-dispatched", seen)
    assert seen == FOLDED_NEXT, (
        "T211: the folded states the walk reached name "
        + repr(seen)
        + " and "
        + repr(FOLDED_NEXT)
    )


def damaged_document(ctx, mutate):
    """Rewrite the run document of a walk with one mutation and return the text written."""
    document_path = os.path.join(ctx["run"], "run.json")
    with open(document_path, "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    mutate(document)
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    with open(document_path, "wb") as handle:
        handle.write(text.encode("utf-8"))
    return document_path, text, document


def test_a_stored_receipt_without_state_is_read_as_a_document_written_before_the_field(
    run, tmp_path
):
    """atelier state T212: a stored receipt without state is read as a document written before the field"""
    base = str(tmp_path)
    ctx = walked_run(run, base, "before-state")
    document_path, text, document = damaged_document(
        ctx, lambda held: [receipt.pop("state") for receipt in held["receipts"]]
    )
    assert document["receipts"], "T212: the walked run carries no receipt"
    assert not any("state" in receipt for receipt in document["receipts"]), (
        "T212: the document still carries the state of a receipt"
    )
    defects = machine.validate_document(document)
    assert defects == [], (
        "T212: the document written before the field reports " + repr(defects)
    )
    status, output, error = machine_run(run, ctx["run"], "status", "--json")
    assert status == 0, (
        "T212: status over the document written before the field exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    assert json.loads(output) == document, (
        "T212: status printed " + repr(output) + " for the document it read"
    )
    with open(document_path, "rb") as handle:
        unchanged = handle.read().decode("utf-8")
    assert unchanged == text, "T212: status rewrote the document written before the field"


def test_a_receipt_whose_state_is_present_and_not_an_object_is_still_a_corrupt_store(
    run, tmp_path
):
    """atelier state T213: a receipt whose state is present and not an object is still STORE_INCONSISTENT"""
    base = str(tmp_path)
    ctx = walked_run(run, base, "wrong-state")
    document_path, text, document = damaged_document(
        ctx, lambda held: held["receipts"][-1].update({"state": "x"})
    )
    label = "receipts[" + str(len(document["receipts"]) - 1) + "]"
    status, output, error = machine_run(run, ctx["run"], "status", "--json")
    assert status == 2, (
        "T213: status over the receipt that carries a state of another type exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    assert refusal_code(output) == "STORE_INCONSISTENT", (
        "T213: the document with a state of another type reported " + repr(output)
    )
    detail = json.loads(output)["error"]["detail"]
    assert label + ".state" in detail, (
        "T213: the refusal names " + repr(detail) + " and not the receipt " + label
    )
    with open(document_path, "rb") as handle:
        unchanged = handle.read().decode("utf-8")
    assert unchanged == text, "T213: the refusal rewrote the document it refused"


def test_verify_runs_and_reuses_the_check_of_each_repository(run, tmp_path):
    """atelier state T15: verify runs and reuses the check of each repository"""
    base = str(tmp_path)
    markers = {"repo-a": os.path.join(base, "runs-a.txt"), "repo-b": os.path.join(base, "runs-b.txt")}

    def marker_vector(name, tag):
        """One check that records that it ran and passes."""
        return (
            "python3",
            "-c",
            "open(" + repr(markers[name]) + ", 'a', encoding='utf-8').write('" + tag + "\\n')",
        )

    argv_a = marker_vector("repo-a", "a")
    argv_b = marker_vector("repo-b", "b")
    ctx = open_repository_plan(
        run,
        base,
        None,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": argv_a, "repo-b": argv_b},
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T15: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T15: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repos"]["repo-a"], "src", "x.py"), "w", encoding="utf-8") as handle:
        handle.write("def x():\n    return 1\n")
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "lib"), exist_ok=True)
    with open(os.path.join(ctx["repos"]["repo-b"], "lib", "y.py"), "w", encoding="utf-8") as handle:
        handle.write("def y():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 0, (
        "T15: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert [
        [entry["status"] for entry in receipt["guard"]["checks"]]
        for receipt in document["receipts"]
        if receipt.get("requested") == "guard"
    ] == [["passed"] * 8], "T15: the guard of the attempt is " + repr(document["receipts"][-1])

    # Every repository reuses the green receipt of its own committed tree, with its own check.
    final_checks = {}
    for name, argv in (("repo-a", argv_a), ("repo-b", argv_b)):
        resolved = machine.repository_final_check(document, name)
        assert isinstance(resolved, machine.Pass), (
            "T15: the final check of " + name + " gave " + repr(resolved)
        )
        final_checks[name] = resolved.value
        entry = machine.reused_check_entry(
            document, name, final_checks[name], ctx["repos"][name]
        )
        assert entry is not None, "T15: the committed tree of " + name + " reuses no receipt"
        assert entry.status == "passed", "T15: the reused entry of " + name + " is " + repr(entry)
        assert " ".join(argv) in entry.detail, (
            "T15: the reused entry of " + name + " names " + repr(entry.detail)
        )
    assert [marker_runs(path) for path in markers.values()] == [2, 2], (
        "T15: the checks ran "
        + repr([marker_runs(path) for path in markers.values()])
        + " time(s) before the reuse"
    )

    # The tree of one repository moves: only the check of that repository runs again.
    for record in (document["attempt"], document["sealedAttempts"]["implementation"]):
        record["trees"]["repo-b"]["head"] = record["trees"]["repo-b"]["base"]
        record["trees"]["repo-b"]["clean"] = False
    assert machine.reused_check_entry(
        document, "repo-b", final_checks["repo-b"], ctx["repos"]["repo-b"]
    ) is None, (
        "T15: the moved tree of repo-b reused a receipt"
    )
    assert machine.reused_check_entry(
        document, "repo-a", final_checks["repo-a"], ctx["repos"]["repo-a"]
    ) is not None, (
        "T15: the unmoved tree of repo-a stopped reusing its receipt"
    )
    fresh = machine.fresh_objective_check(
        document, "repo-b", machine.SubprocessCommandRunner(ctx["repos"]["repo-b"])
    )
    assert isinstance(fresh, machine.Pass), (
        "T15: the fresh check of repo-b returned " + repr(fresh)
    )
    assert " ".join(argv_b) in fresh.value.detail, (
        "T15: the fresh check of repo-b ran " + repr(fresh.value.detail)
    )
    assert marker_runs(markers["repo-b"]) == 3 and marker_runs(markers["repo-a"]) == 2, (
        "T15: the fresh check recorded "
        + repr([marker_runs(path) for path in markers.values()])
    )


def test_the_two_fresh_final_checks_keep_their_refusal_codes_and_share_one_helper(run, tmp_path):
    """atelier state T527: the two fresh final checks keep their refusal codes and share one helper"""
    base = str(tmp_path)
    passing = ("python3", "-c", "raise SystemExit(0)")
    oversize = ("python3", "-c", "import sys; sys.stdout.write('x' * 1048577)")
    red = ("python3", "-c", "raise SystemExit(1)")
    ctx = open_repository_plan(
        run,
        base,
        None,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": passing, "repo-b": passing},
        final_checks={"repo-a": oversize, "repo-b": red},
    )
    document = document_of(ctx["run"])
    runner_a = machine.SubprocessCommandRunner(ctx["repos"]["repo-a"])
    runner_b = machine.SubprocessCommandRunner(ctx["repos"]["repo-b"])

    over_green = machine.green_check(document, "repo-a", runner_a)
    over_fresh = machine.fresh_objective_check(document, "repo-a", runner_a)
    assert isinstance(over_green, machine.Failure) and over_green.code == "EVIDENCE_TOO_LARGE", (
        "T527: the green check over a stream past the ceiling returned " + repr(over_green)
    )
    assert isinstance(over_fresh, machine.Failure), (
        "T527: the fresh objective check over a stream past the ceiling returned " + repr(over_fresh)
    )
    assert over_fresh.code == "OBJECTIVE_RECHECK_FAILED", (
        "T527: the fresh objective check over a stream past the ceiling refused with "
        + repr(over_fresh.code)
    )
    assert over_fresh.detail == over_green.detail, (
        "T527: the two refusals of the same oversize check read " + repr(over_fresh.detail) + " and "
        + repr(over_green.detail)
    )
    assert "check stdout" in over_green.detail, (
        "T527: the oversize refusal names " + repr(over_green.detail)
    )

    red_green = machine.green_check(document, "repo-b", runner_b)
    red_fresh = machine.fresh_objective_check(document, "repo-b", runner_b)
    for label, refused in (("green", red_green), ("fresh", red_fresh)):
        assert isinstance(refused, machine.Failure), (
            "T527: the " + label + " check of a red final check returned " + repr(refused)
        )
        assert refused.code == "CHECK_FAILED", (
            "T527: the " + label + " check of a red final check refused with " + repr(refused.code)
        )
        assert "exited 1" in refused.detail, (
            "T527: the " + label + " refusal of a red final check names " + repr(refused.detail)
        )
    assert red_fresh.detail == red_green.detail, (
        "T527: the two refusals of the same red check read " + repr(red_fresh.detail) + " and "
        + repr(red_green.detail)
    )

    source = MACHINE.read_text(encoding="utf-8")
    functions = {
        node.name: node
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef)
    }
    called = {
        name: [
            child.func.id
            for child in ast.walk(node)
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
        ]
        for name, node in functions.items()
        if name in ("green_check", "fresh_objective_check", "_fresh_final_check")
    }
    assert sorted(called) == ["_fresh_final_check", "fresh_objective_check", "green_check"], (
        "T527: the functions of the fresh final check are " + repr(sorted(called))
    )
    shared = ("repository_final_check", "run_check", "classify_check")
    for name in ("green_check", "fresh_objective_check"):
        assert [call for call in called[name] if call in shared] == [], (
            "T527: " + name + " calls " + repr(called[name]) + " instead of the one helper"
        )
        assert called[name].count("_fresh_final_check") == 1, (
            "T527: " + name + " calls the helper " + str(called[name].count("_fresh_final_check"))
            + " time(s)"
        )
    assert [called["_fresh_final_check"].count(helper) for helper in shared] == [1, 1, 1], (
        "T527: the helper calls " + repr(shared) + " as " + repr(called["_fresh_final_check"])
    )
