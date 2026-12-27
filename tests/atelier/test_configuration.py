"""Cases for the S5 configuration and the recorded check tail of pablo-atelier."""

import hashlib
import json
import os
import re
import subprocess
import sys

from atelier.helpers import FIXTURES, SCRIPTS, staged_plan
from atelier.test_state import (
    MACHINE,
    approved_plan,
    base_repo,
    goal_document,
    machine_run,
    manifest_for,
    refusal_code,
    write_json,
)

CLEARED = (
    "SYSTEMONE_BASE_URL",
    "SYSTEMONE_API_KEY",
    "SYSTEMONE_MODEL",
    "ATELIER_DECISION_THRESHOLD_PLAN",
    "ATELIER_DECISION_THRESHOLD_COMMIT",
    "ATELIER_DECISION_THRESHOLD_DELETE",
    "ATELIER_DECISION_THRESHOLD_PUSH",
    "ATELIER_DECISION_THRESHOLD_REBASE",
    "ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL",
    "ATELIER_DECISION_THRESHOLD_OPEN_PR",
    "ATELIER_DECISION_THRESHOLD_REFACTOR",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
NUMERIC = (
    "ATELIER_DECISION_THRESHOLD_PUSH",
    "ATELIER_DECISION_THRESHOLD_REFACTOR",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
)
FROZEN_THRESHOLDS = {
    "plan": 0.7,
    "commit": 0.7,
    "delete": 0.93,
    "push": 0.85,
    "rebase": 0.93,
    "global-install": 0.93,
    "open-pr": 0.85,
    "refactor": 0.7,
}


def configured_run(run, run_dir, name, value, *args):
    """Run one atelier_machine command with `name` set and every other decision name cleared."""
    env = {cleared: None for cleared in CLEARED}
    env[name] = value
    env["PYTHONPATH"] = str(SCRIPTS)
    result = run([sys.executable, str(MACHINE), str(run_dir), *args], env=env)
    return result.code, result.out, result.err


def prepared_request(base, check=None):
    """Create the base repository, the approved plan, the goal and the request of one case."""
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "w", encoding="utf-8") as handle:
        handle.write(goal_document(check))
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest_for(plan_bytes, head, check))
    return repo, plan_path, request_path, goal_path


def init_arguments(repo, request_path, plan_path, goal_path, run_dir):
    """The arguments one case initials its run with, its approved plan staged in the run directory."""
    with open(plan_path, "rb") as handle:
        plan = handle.read()
    return (
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        staged_plan(run_dir, plan),
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )


def coverage_of(run, run_dir, expected_revision):
    """Answer the coverage question of an initialized run with the allow the seat signed."""
    status, output, error = machine_run(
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
        str(expected_revision),
    )
    assert status == 0, (
        "the coverage of the run exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )


def refusal(output):
    """Return the error code and detail one refusal printed."""
    try:
        document = json.loads(output)
        return document["error"]["code"], document["error"]["detail"]
    except (ValueError, KeyError, TypeError):
        return "no error document", "no error document in " + repr(output)


def document_of(run_dir):
    """Return the run document one run directory holds."""
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def ticket_check_entries(document):
    """Return the guard entries of the last receipt, which the tail cases read."""
    return document["receipts"][-1]["guard"]["checks"]


def test_a_non_finite_decision_value_refuses_init_with_decision_invalid(run, tmp_path):
    """atelier state T114: a non-finite decision value refuses init with DECISION_INVALID"""
    base = str(tmp_path)
    repo, plan_path, request_path, goal_path = prepared_request(base)

    for position, (name, value) in enumerate(
        (name, value) for name in NUMERIC for value in ("nan", "inf")
    ):
        run_dir = os.path.join(base, "run-" + str(position) + "-" + name)
        os.makedirs(run_dir)
        arguments = init_arguments(repo, request_path, plan_path, goal_path, run_dir)
        status, output, error = configured_run(run, run_dir, name, value, *arguments)
        label = "T114: with " + name + " = " + repr(value)
        assert status == 2, (
            label + " init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
        )
        assert refusal_code(output) == "DECISION_INVALID", (
            label + " init refused with " + repr(refusal_code(output))
        )
        for written in ("config.json", "run.json"):
            assert not os.path.exists(os.path.join(run_dir, written)), (
                label + " init wrote " + written
            )


def carried(detail):
    """Return every decision name the detail carries as a whole token.

    An underscore is a word character, so a name that appears only inside a
    longer name, as STATE_BYTES does inside STATE_BYTES_SECOND, is not carried.
    """
    return tuple(
        name
        for name in NUMERIC
        if re.search("(?<![A-Z_])" + name + "(?![A-Z_])", detail) is not None
    )


def test_the_refusal_of_an_unreadable_decision_value_names_exactly_that_name(run, tmp_path):
    """atelier state T115: the refusal of an unreadable decision value names exactly that name"""
    base = str(tmp_path)
    repo, plan_path, request_path, goal_path = prepared_request(base)

    for position, (name, value) in enumerate(
        (name, value) for name in NUMERIC for value in ("abc", "")
    ):
        run_dir = os.path.join(base, "run-" + str(position) + "-" + name)
        os.makedirs(run_dir)
        arguments = init_arguments(repo, request_path, plan_path, goal_path, run_dir)
        status, output, error = configured_run(run, run_dir, name, value, *arguments)
        label = "T115: with " + name + " = " + repr(value)
        assert status == 2, (
            label + " init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
        )
        code, detail = refusal(output)
        assert code == "DECISION_INVALID", label + " init refused with " + repr(code)
        opening = detail.split()[0] if detail.split() else ""
        assert opening == name, (
            label + " the detail opens with " + repr(opening) + " in " + repr(detail)
        )
        assert carried(detail) == (name,), (
            label + " the detail names " + repr(carried(detail)) + " in " + repr(detail)
        )


def test_a_passing_check_records_its_exit_code_and_the_tail_of_its_output(run, tmp_path):
    """atelier state T116: a passing check records its exit code and the tail of its output"""
    base = str(tmp_path)
    tail_line = "atelier check tail T116"
    printed = ("atelier early line", "second line", "third line", "fourth line", tail_line)
    check = ["python3", "-c", "; ".join("print(" + repr(line) + ")" for line in printed)]
    repo, plan_path, request_path, goal_path = prepared_request(
        base, {"argv": check, "cwd": ".", "timeoutMs": 30000}
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run, run_dir, *init_arguments(repo, request_path, plan_path, goal_path, run_dir)
    )
    assert status == 0, (
        "T116: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    coverage_of(run, run_dir, 1)
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "2"
    )
    assert status == 0, (
        "T116: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    document = document_of(run_dir)
    assert document["state"] == "baselined", "T116: the baseline left " + repr(document["state"])
    entries = ticket_check_entries(document)
    assert len(entries) == 1 and entries[0]["name"] == "ticket-check", (
        "T116: the guard records " + repr(entries)
    )
    detail = entries[0]["detail"]
    assert "finished with exit 0" in detail, "T116: the detail records " + repr(detail)
    tail = detail.splitlines()[-3:]
    assert tail == ["third line", "fourth line", tail_line], (
        "T116: the detail ends with the lines " + repr(tail) + " in " + repr(detail)
    )


def test_a_failing_check_records_its_exit_code_and_the_failing_output(run, tmp_path):
    """atelier state T117: a failing check records its exit code and the failing output"""
    base = str(tmp_path)
    tail_line = "atelier check tail T117"
    printed = ("atelier early line", "second line", "third line", "fourth line", "fifth line")
    check = [
        "python3",
        "-c",
        "; ".join("print(" + repr(line) + ")" for line in printed)
        + "; import sys; print("
        + repr(tail_line)
        + ", file=sys.stderr); sys.exit(3)",
    ]
    repo, plan_path, request_path, goal_path = prepared_request(
        base, {"argv": check, "cwd": ".", "timeoutMs": 30000}
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run, run_dir, *init_arguments(repo, request_path, plan_path, goal_path, run_dir)
    )
    assert status == 0, (
        "T117: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    coverage_of(run, run_dir, 1)
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "2"
    )
    assert status == 1, (
        "T117: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    document = document_of(run_dir)
    receipt = document["receipts"][-1]
    assert receipt["code"] == "BASELINE_FAILED", (
        "T117: the baseline refused with " + repr(receipt["code"])
    )
    entries = ticket_check_entries(document)
    assert len(entries) == 1 and entries[0]["name"] == "ticket-check", (
        "T117: the guard records " + repr(entries)
    )
    detail = entries[0]["detail"]
    assert "exited 3" in detail, "T117: the detail records " + repr(detail)
    tail = detail.splitlines()[1:]
    assert tail == ["stdout:", "third line", "fourth line", "fifth line", "stderr:", tail_line], (
        "T117: the detail holds the labelled tails " + repr(tail) + " in " + repr(detail)
    )


def test_the_recorded_tail_keeps_the_last_three_lines_of_each_stream_and_the_last_400_characters_of_a_long_line(
    run, tmp_path
):
    """atelier state T118: the recorded tail keeps the last three lines of each stream and the last 400 characters of a long line"""
    base = str(tmp_path)
    early = ("one", "two", "three", "four", "five", "six")
    progress = ("alpha", "beta", "gamma", "delta", "epsilon", "zeta")
    long_line = "atelier long line " + "x" * 900 + " end of the long line"
    check = [
        "python3",
        "-c",
        "; ".join(
            ["import sys"]
            + ["print(" + repr(line) + ")" for line in early]
            + ["print(" + repr(line) + ", file=sys.stderr)" for line in progress]
            + ["print(" + repr(long_line) + ", file=sys.stderr)"]
        ),
    ]
    repo, plan_path, request_path, goal_path = prepared_request(
        base, {"argv": check, "cwd": ".", "timeoutMs": 30000}
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run, run_dir, *init_arguments(repo, request_path, plan_path, goal_path, run_dir)
    )
    assert status == 0, (
        "T118: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    coverage_of(run, run_dir, 1)
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "2"
    )
    assert status == 0, (
        "T118: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    document = document_of(run_dir)
    assert document["state"] == "baselined", "T118: the baseline left " + repr(document["state"])
    entries = ticket_check_entries(document)
    assert len(entries) == 1 and entries[0]["name"] == "ticket-check", (
        "T118: the guard records " + repr(entries)
    )
    detail = entries[0]["detail"]
    lines = detail.splitlines()
    assert lines[0] == " ".join(check) + " finished with exit 0", (
        "T118: the detail starts with " + repr(lines[0])
    )
    assert lines[1:] == ["stdout:", "four", "five", "six", "stderr:", long_line[-400:]], (
        "T118: the detail records the tails " + repr(lines[1:]) + " in " + repr(detail)
    )


def test_a_verdict_printed_on_stdout_after_the_progress_lines_on_stderr_survives_in_the_guard_detail(
    run, tmp_path
):
    """atelier state T119: a verdict printed on stdout after the progress lines on stderr survives in the guard detail"""
    base = str(tmp_path)
    progress = ("progress one", "progress two", "progress three", "progress four")
    verdict = "FAILED test_parse"
    check = [
        "python3",
        "-c",
        "; ".join(
            ["import sys"]
            + ["print(" + repr(line) + ", file=sys.stderr)" for line in progress]
            + ["print(" + repr(verdict) + ")", "raise SystemExit(3)"]
        ),
    ]
    repo, plan_path, request_path, goal_path = prepared_request(
        base, {"argv": check, "cwd": ".", "timeoutMs": 30000}
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run, run_dir, *init_arguments(repo, request_path, plan_path, goal_path, run_dir)
    )
    assert status == 0, (
        "T119: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    coverage_of(run, run_dir, 1)
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "2"
    )
    assert status == 1, (
        "T119: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    document = document_of(run_dir)
    receipt = document["receipts"][-1]
    assert receipt["code"] == "BASELINE_FAILED", (
        "T119: the baseline refused with " + repr(receipt["code"])
    )
    entries = ticket_check_entries(document)
    assert len(entries) == 1 and entries[0]["name"] == "ticket-check", (
        "T119: the guard records " + repr(entries)
    )
    detail = entries[0]["detail"]
    lines = detail.splitlines()
    assert verdict in lines, "T119: the detail records " + repr(lines) + " in " + repr(detail)
    assert lines[1:] == [
        "stdout:",
        verdict,
        "stderr:",
        "progress two",
        "progress three",
        "progress four",
    ], "T119: the detail records the tails " + repr(lines[1:]) + " in " + repr(detail)


def test_a_blank_line_a_check_prints_leaves_no_empty_line_in_the_guard_detail(run, tmp_path):
    """atelier state T120: a blank line a check prints leaves no empty line in the guard detail"""
    base = str(tmp_path)
    printed = ("alpha", "", "beta")
    check = ["python3", "-c", "; ".join("print(" + repr(line) + ")" for line in printed)]
    repo, plan_path, request_path, goal_path = prepared_request(
        base, {"argv": check, "cwd": ".", "timeoutMs": 30000}
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run, run_dir, *init_arguments(repo, request_path, plan_path, goal_path, run_dir)
    )
    assert status == 0, (
        "T120: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    coverage_of(run, run_dir, 1)
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "2"
    )
    assert status == 0, (
        "T120: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    document = document_of(run_dir)
    assert document["state"] == "baselined", "T120: the baseline left " + repr(document["state"])
    entries = ticket_check_entries(document)
    assert len(entries) == 1 and entries[0]["name"] == "ticket-check", (
        "T120: the guard records " + repr(entries)
    )
    detail = entries[0]["detail"]
    lines = detail.splitlines()
    assert lines[1:] == ["stdout:", "alpha", "beta"], (
        "T120: the detail records " + repr(lines[1:]) + " in " + repr(detail)
    )


def test_a_check_that_prints_nothing_leaves_the_bare_finished_detail_with_no_trailing_newline(
    run, tmp_path
):
    """atelier state T121: a check that prints nothing leaves the bare finished detail with no trailing newline"""
    base = str(tmp_path)
    check = ["python3", "-c", "raise SystemExit(0)"]
    repo, plan_path, request_path, goal_path = prepared_request(
        base, {"argv": check, "cwd": ".", "timeoutMs": 30000}
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run, run_dir, *init_arguments(repo, request_path, plan_path, goal_path, run_dir)
    )
    assert status == 0, (
        "T121: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    coverage_of(run, run_dir, 1)
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "2"
    )
    assert status == 0, (
        "T121: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    document = document_of(run_dir)
    assert document["state"] == "baselined", "T121: the baseline left " + repr(document["state"])
    entries = ticket_check_entries(document)
    assert len(entries) == 1 and entries[0]["name"] == "ticket-check", (
        "T121: the guard records " + repr(entries)
    )
    detail = entries[0]["detail"]
    assert detail == " ".join(check) + " finished with exit 0", (
        "T121: the detail records " + repr(detail)
    )


def test_init_freezes_the_refactor_threshold_family_beside_the_seven(run, tmp_path):
    """atelier state T269: init freezes the refactor threshold family beside the seven"""
    base = str(tmp_path)
    repo, plan_path, request_path, goal_path = prepared_request(base)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    env = {cleared: None for cleared in CLEARED}
    env["PYTHONPATH"] = str(SCRIPTS)
    result = run(
        [
            sys.executable,
            str(MACHINE),
            run_dir,
            *init_arguments(repo, request_path, plan_path, goal_path, run_dir),
        ],
        env=env,
    )
    assert result.code == 0, (
        "T269: init exited "
        + str(result.code)
        + " printing "
        + repr(result.out)
        + " and "
        + repr(result.err)
    )
    with open(os.path.join(run_dir, "config.json"), "rb") as handle:
        thresholds = json.loads(handle.read().decode("utf-8"))["config"]["thresholds"]
    assert thresholds == FROZEN_THRESHOLDS, (
        "T269: the frozen thresholds are " + repr(thresholds)
    )


def test_the_refactor_threshold_variable_sets_the_frozen_family(run, tmp_path):
    """atelier state T270: the refactor threshold variable sets the frozen family"""
    base = str(tmp_path)
    repo, plan_path, request_path, goal_path = prepared_request(base)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    status, output, error = configured_run(
        run,
        run_dir,
        "ATELIER_DECISION_THRESHOLD_REFACTOR",
        "0.85",
        *init_arguments(repo, request_path, plan_path, goal_path, run_dir),
    )
    assert status == 0, (
        "T270: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    with open(os.path.join(run_dir, "config.json"), "rb") as handle:
        thresholds = json.loads(handle.read().decode("utf-8"))["config"]["thresholds"]
    assert thresholds == dict(FROZEN_THRESHOLDS, refactor=0.85), (
        "T270: the frozen thresholds are " + repr(thresholds)
    )


def canonical_text(value):
    """Return one value as the canonical JSON the machine reads and hashes."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def test_a_frozen_configuration_of_seven_families_is_refused_by_the_family_check(run, tmp_path):
    """atelier state T271: a frozen configuration of seven families is refused by the family check"""
    base = str(tmp_path)
    repo, plan_path, request_path, goal_path = prepared_request(base)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    status, output, error = machine_run(
        run, run_dir, *init_arguments(repo, request_path, plan_path, goal_path, run_dir)
    )
    assert status == 0, (
        "T271: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    path = os.path.join(run_dir, "config.json")
    with open(path, "rb") as handle:
        frozen = json.loads(handle.read().decode("utf-8"))
    for block in (frozen["config"], frozen["sealed"]["config"]):
        del block["thresholds"]["refactor"]
    with open(path, "wb") as handle:
        handle.write((canonical_text(frozen) + "\n").encode("utf-8"))
    document = document_of(run_dir)
    document["receipts"][0]["payloadSha256"] = hashlib.sha256(
        canonical_text(frozen["sealed"]).encode("utf-8")
    ).hexdigest()
    write_json(os.path.join(run_dir, "run.json"), document)
    status, output, error = machine_run(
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
    assert status == 2, (
        "T271: coverage-decide exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    code, detail = refusal(output)
    assert code == "STORE_INCONSISTENT", (
        "T271: the next decision refused with " + repr(code)
    )
    assert "ATELIER_DECISION_THRESHOLD_REFACTOR" in detail, (
        "T271: the refusal detail reads " + repr(detail)
    )


def test_a_budget_that_cannot_hold_the_evidence_mutates_nothing(run, tmp_path):
    """atelier state T16: a budget that cannot hold the evidence mutates nothing"""
    base = str(tmp_path)
    repo, plan_path, request_path, goal_path = prepared_request(base)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    status, output, error = configured_run(
        run,
        run_dir,
        "ATELIER_DECISION_STATE_BYTES",
        "64",
        *init_arguments(repo, request_path, plan_path, goal_path, run_dir),
    )
    assert status == 0, (
        "T16: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    before = document_of(run_dir)
    status, output, error = configured_run(
        run,
        run_dir,
        "ATELIER_DECISION_STATE_BYTES",
        "64",
        "coverage-decide",
        "--pass",
        "1",
        "--response-file",
        str(FIXTURES / "coverage-response-allow.json"),
        "--request-id",
        "C-1",
        "--expected-revision",
        str(before["revision"]),
    )
    assert status == 2, (
        "T16: the decision under a budget of 64 bytes exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    code, detail = refusal(output)
    assert code == "EVIDENCE_TOO_LARGE", "T16: the refusal carries " + repr(code)
    assert "64" in detail, "T16: the refusal names no budget: " + repr(detail)
    assert "reduce the evidence and repeat the same pass" in detail, (
        "T16: the refusal names no caller exit: " + repr(detail)
    )
    after = document_of(run_dir)
    assert after["revision"] == before["revision"], (
        "T16: the refusal left revision " + repr(after["revision"])
    )
    assert len(after["receipts"]) == len(before["receipts"]), (
        "T16: the refusal appended a receipt: " + repr(after["receipts"][len(before["receipts"]):])
    )
    assert after["attempts"]["decision"] == before["attempts"]["decision"], (
        "T16: the refusal spent the decision attempt: " + repr(after["attempts"])
    )
    assert after == before, "T16: the refusal mutated the run document"


def test_the_configuration_cases_still_spawn_the_machine(run, tmp_path, monkeypatch):
    """atelier state T13: the configuration cases still spawn the machine as a child process"""
    base = str(tmp_path)
    repo, plan_path, request_path, goal_path = prepared_request(base)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    spawned = []
    original = subprocess.run

    def recording(argv, *arguments, **keywords):
        spawned.append(list(argv))
        return original(argv, *arguments, **keywords)

    monkeypatch.setattr(subprocess, "run", recording)
    status, output, error = configured_run(
        run,
        run_dir,
        "ATELIER_DECISION_THRESHOLD_REFACTOR",
        "0.85",
        *init_arguments(repo, request_path, plan_path, goal_path, run_dir),
    )
    assert status == 0, (
        "T13: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    named = [
        argv
        for argv in spawned
        if any("atelier_machine.py" in str(part) for part in argv)
    ]
    assert len(named) == 1, (
        "T13: the case spawned the machine " + str(len(named)) + " times: " + repr(spawned)
    )
