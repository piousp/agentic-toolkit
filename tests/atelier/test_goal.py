"""Cases for the goal stage of pablo-atelier."""

import ast
import hashlib
import json
import os
import shlex
import sys

from atelier.helpers import FIXTURES, SCRIPTS, fixture, script, staged_plan
from atelier.test_state import (
    approved_goal,
    approved_plan,
    base_repo,
    machine_run,
    manifest_for,
    write_json,
)

GOAL = SCRIPTS / "atelier_goal.py"
GOAL_ENVIRONMENT = {"PYTHONPATH": str(SCRIPTS)}
DOCUMENT = "run.json"
GOAL_CHECK = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000}
DECISION_VARIABLES = (
    "SYSTEMONE_BASE_URL",
    "SYSTEMONE_API_KEY",
    "SYSTEMONE_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_THRESHOLD_PLAN",
    "ATELIER_DECISION_THRESHOLD_COMMIT",
    "ATELIER_DECISION_THRESHOLD_DELETE",
    "ATELIER_DECISION_THRESHOLD_PUSH",
    "ATELIER_DECISION_THRESHOLD_REBASE",
    "ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL",
    "ATELIER_DECISION_THRESHOLD_OPEN_PR",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)


def clear_decision_environment(monkeypatch):
    """Remove every decision name from the environment the case runs the machine in."""
    for name in DECISION_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def coverage_goal():
    """The goal document a case of the coverage seam admits its run against."""
    block = {
        "areaScope": ["skills/coding/pablo-atelier"],
        "forbiddenPaths": ["CHANGELOG.md"],
        "check": GOAL_CHECK,
        "successCriteria": [
            {"id": "SC-1", "observation": "the coverage question lists every criterion of the goal"},
            {"id": "SC-2", "observation": "the allow of the coverage opens the execution of the run"},
            {"id": "SC-3", "observation": "the deny of the coverage closes the run before any check"},
        ],
    }
    return (
        "# Goal: the coverage decision of one run\n"
        "\n"
        "A case of the coverage seam admits its run against the goal declared below.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )


def coverage_run(run, base, plan_questions=()):
    """Init one run against the coverage goal and return its run directory and its base commit."""
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    goal_bytes = coverage_goal().encode("utf-8")
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal_bytes)
    request_path = os.path.join(base, "request.json")
    manifest = manifest_for(plan_bytes, head, GOAL_CHECK, goal_bytes)
    manifest["planQuestions"] = list(plan_questions)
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
        "the run does not open: init exited " + str(status) + " printing " + output + " and " + error
    )
    return run_dir, head


def run_document(run_dir):
    """Return the run document one run directory holds."""
    with open(os.path.join(run_dir, DOCUMENT), "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def printed_code(output):
    """Return the code a command printed: a committed receipt carries it, and so does a refusal."""
    try:
        printed = json.loads(output)
    except ValueError:
        return "no document in " + repr(output)
    code = printed.get("code")
    if isinstance(code, str):
        return code
    error = printed.get("error")
    if isinstance(error, dict):
        return error.get("code")
    return "no code in " + repr(output)


def coverage_arguments(response_name, request_id, expected_revision, pass_number=1):
    """The arguments one case drives a coverage pass with."""
    return (
        "coverage-decide",
        "--pass",
        str(pass_number),
        "--response-file",
        str(FIXTURES / response_name),
        "--request-id",
        request_id,
        "--expected-revision",
        str(expected_revision),
    )


def refused_by_the_seal(run, run_dir, label, code):
    """Assert that baseline and implement-start are both refused with `code` and open no attempt."""
    for position, (command, extra) in enumerate(
        (("baseline", ()), ("implement-start", ("--step", "1")))
    ):
        revision = run_document(run_dir)["revision"]
        status, output, error = machine_run(
            run,
            run_dir,
            command,
            *extra,
            "--request-id",
            "R-9" + str(position),
            "--expected-revision",
            str(revision),
        )
        assert status != 0, label + ": " + command + " was accepted printing " + output
        assert printed_code(output) == code, (
            label
            + ": "
            + command
            + " printed "
            + repr(printed_code(output))
            + " with "
            + output
            + " and "
            + error
        )
        assert run_document(run_dir)["attempts"]["implementation"] == 0, (
            label + ": " + command + " opened an implementation attempt"
        )


def test_the_dispatch_without_a_plan_is_a_deterministic_contract_offline(run, tmp_path):
    """atelier goal T174: the dispatch without a plan is a deterministic contract offline"""
    goal_text = fixture("goal-valid.md")
    argv = [
        sys.executable,
        str(GOAL),
        "plan-dispatch",
        "--goal",
        str(FIXTURES / "goal-valid.md"),
    ]
    first = run(argv, cwd=str(tmp_path), env=GOAL_ENVIRONMENT)
    assert first.code == 0, "T174: plan-dispatch exited " + str(first.code) + ": " + str(first)
    second = run(argv, cwd=str(tmp_path), env=GOAL_ENVIRONMENT)
    assert second.code == 0, "T174: the repeat exited " + str(second.code) + ": " + str(second)
    assert first.out == second.out, (
        "T174: the two dispatches differ: " + first.out.strip() + " and " + second.out.strip()
    )
    dispatch = json.loads(first.out)
    assert set(dispatch) == {"agent", "goalSha256", "task"}, (
        "T174: the dispatch carries the keys " + repr(sorted(dispatch))
    )
    assert dispatch["agent"] == "code-planner", "T174: the agent is " + repr(dispatch["agent"])
    assert dispatch["goalSha256"] == hashlib.sha256(goal_text.encode("utf-8")).hexdigest(), (
        "T174: the dispatch binds the goal hash " + repr(dispatch["goalSha256"])
    )
    canonical = json.dumps(dispatch, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert first.out.strip() == canonical, (
        "T174: the dispatch is not canonical JSON: " + first.out.strip()
    )
    task = dispatch["task"]
    criteria = (
        ("SC-1", "a goal document projects into the closed types of the kernel"),
        ("SC-2", "a goal document with any defect is refused with GOAL_INVALID"),
        ("SC-3", "every path of every step stays inside the goal area"),
    )
    for identifier, observation in criteria:
        assert identifier in task, "T174: the task names no " + identifier
        assert observation in task, "T174: the task drops the observation of " + identifier
    for line in (
        "areaScope: skills/coding/pablo-atelier, tests/atelier",
        "forbiddenPaths: CHANGELOG.md, skills/coding/pablo-atelier/SKILL.md",
        "check: python3 -m pytest tests/atelier -q (cwd ., timeoutMs 300000)",
    ):
        assert line in task, "T174: the task drops the line " + repr(line)
    assert sorted(os.listdir(str(tmp_path))) == [], (
        "T174: the dispatch created " + repr(sorted(os.listdir(str(tmp_path))))
    )


def plan_validate_line():
    """The validate line the planner dispatch carries for the plan validator."""
    return "validate: python3 " + str(GOAL.resolve()) + " plan-validate --plan"


def test_the_plan_dispatch_names_the_validate_command_and_no_staging_path(run, tmp_path):
    """atelier goal T3: the plan dispatch names the validate command and no staging path"""
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-valid.md"),
        ],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T3: plan-dispatch exited " + str(result.code) + ": " + str(result)
    task = json.loads(result.out)["task"]
    lines = task.split("\n")
    validate = plan_validate_line()
    assert validate in lines, (
        "T3: the task carries no validate line of the plan validator: " + repr(lines)
    )
    staging = [line for line in lines if "staging/" in line]
    assert staging == [], "T3: the task names a staging path: " + repr(staging)
    assert os.listdir(str(tmp_path)) == [], (
        "T3: the dispatch created " + repr(os.listdir(str(tmp_path)))
    )


def planner_task(run, tmp_path):
    """The task `G plan-dispatch` prints for the valid goal fixture."""
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-valid.md"),
        ],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, (
        "plan-dispatch exited " + str(result.code) + ": " + str(result)
    )
    return json.loads(result.out)["task"]


def planner_task_with_block(run, tmp_path, block):
    """The task `G plan-dispatch` prints for a goal document built from one atelier-goal block."""
    goal_path = tmp_path / "goal-task.md"
    goal_path.write_text(
        "# Goal: one built goal\n\n"
        "The dispatch of a goal built in the case prints its task.\n\n"
        "```atelier-goal\n" + json.dumps(block, indent=2) + "\n```\n",
        encoding="utf-8",
    )
    result = run(
        [sys.executable, str(GOAL), "plan-dispatch", "--goal", str(goal_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "plan-dispatch exited " + str(result.code) + ": " + str(result)
    return json.loads(result.out)["task"]


def test_the_validate_line_the_dispatch_names_accepts_the_report_path_appended_last(
    run, tmp_path
):
    """atelier goal T9: the validate line the dispatch names accepts the report path appended last"""
    task = planner_task(run, tmp_path)
    lines = [line for line in task.split("\n") if line.startswith("validate: ")]
    assert len(lines) == 1, "T9: the task carries validate lines " + repr(lines)
    plan_path = tmp_path / "plan.md"
    plan_path.write_text(contract_plan(), encoding="utf-8")
    argv = shlex.split(lines[0][len("validate: ") :]) + [str(plan_path)]
    result = run(argv, cwd=str(tmp_path), env=GOAL_ENVIRONMENT)
    assert result.code == 0, "T9: the validate command exited " + str(result.code) + ": " + str(
        result
    )
    document = json.loads(result.out)
    assert document == {"plan": str(plan_path), "steps": 1, "testIds": ["T1"]}, (
        "T9: the validate command printed " + repr(document)
    )


def test_the_planner_dispatch_names_the_validate_command_and_no_plan_path(run, tmp_path):
    """atelier goal T7: the planner dispatch names the validate command and no plan path"""
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-valid.md"),
        ],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T7: plan-dispatch exited " + str(result.code) + ": " + str(result)
    lines = json.loads(result.out)["task"].split("\n")
    expected = "validate: python3 " + str(GOAL.resolve()) + " plan-validate --plan"
    assert expected in lines, (
        "T7: the task carries no validate line of the plan validator: " + repr(lines)
    )
    plans = [line for line in lines if line.startswith("plan: ")]
    assert plans == [], "T7: the task carries a plan line: " + repr(plans)


def test_plan_dispatch_takes_no_run_dir_and_creates_no_directory(run, tmp_path):
    """atelier goal T8: plan-dispatch takes no run dir and creates no directory"""
    base = str(tmp_path)
    refused = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-valid.md"),
            "--run-dir",
            os.path.join(base, "run"),
        ],
        cwd=base,
        env=GOAL_ENVIRONMENT,
    )
    assert refused.code == 2, (
        "T8: plan-dispatch with --run-dir exited " + str(refused.code) + ": " + str(refused)
    )
    accepted = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-valid.md"),
        ],
        cwd=base,
        env=GOAL_ENVIRONMENT,
    )
    assert accepted.code == 0, (
        "T8: plan-dispatch exited " + str(accepted.code) + ": " + str(accepted)
    )
    assert sorted(os.listdir(base)) == [], (
        "T8: the dispatch created " + repr(sorted(os.listdir(base)))
    )


def test_the_planner_dispatch_asks_for_the_declared_paths_of_every_step(run, tmp_path):
    """atelier goal T341: the planner dispatch asks that every step declare in where every path it touches"""
    task = " ".join(planner_task(run, tmp_path).split())
    sentence = (
        "Every step line declares in its where: every path the step touches, and those paths are "
        "the step's allowedPaths; a manifest that differs is refused with TICKET_INVALID."
    )
    assert sentence in task, "T341: the task drops the declared-path rule: " + repr(task)


def test_the_planner_dispatch_asks_for_disjoint_ready_steps_dispatched_in_one_turn(run, tmp_path):
    """atelier goal T342: the planner dispatch asks for disjoint ready steps dispatched in one turn"""
    task = " ".join(planner_task(run, tmp_path).split())
    sentence = (
        "Independent steps declare disjoint paths so the coordinator opens them in one attempt and "
        "dispatches them in one turn, one executor per step; a step that shares a path with another "
        "waits for it in depends on:."
    )
    missing = [
        needle
        for needle in ("disjoint", "in one turn", "one executor per step", sentence)
        if needle not in task
    ]
    assert not missing, "T342: the task drops the disjoint ready steps rule: " + repr(missing)


def test_the_planner_dispatch_asks_for_a_final_worker_step_that_joins_the_declared_fragments(run, tmp_path):
    """atelier goal T343: the planner dispatch asks for a final worker step that joins and deletes the declared fragments"""
    task = " ".join(planner_task(run, tmp_path).split())
    sentence = (
        "Step documentation goes to a fragment: each step declares inside its own paths; close the "
        "plan with an agent: worker step that declares the fragments' paths, joins them and deletes "
        "them."
    )
    missing = [
        needle
        for needle in (
            "fragment:",
            "agent: worker",
            "joins them and deletes them",
            sentence,
        )
        if needle not in task
    ]
    assert not missing, "T343: the task drops the fragment join rule: " + repr(missing)


def test_the_planner_dispatch_defers_changelog_entries_to_the_final_worker_join_step(run, tmp_path):
    """atelier goal T545: the planner dispatch keeps the changelog in fragments and the whole-change check in the final check"""
    block = {
        "areaScope": ["src", "CHANGELOG.md"],
        "forbiddenPaths": [],
        "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "finalCheck": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "successCriteria": [
            {"id": "SC-1", "observation": "the changelog rule reaches the planner dispatch"}
        ],
    }
    task = " ".join(planner_task_with_block(run, tmp_path, block).split())
    sentence = (
        "A step that changes a path keeps its CHANGELOG.md entry in its declared fragment: and "
        "leaves CHANGELOG.md to the final agent: worker join step, which declares CHANGELOG.md in "
        "its own where:, writes one entry per changed path, joins the entries and deletes the "
        "fragments, so CHANGELOG.md stays out of every other step's where: and ready disjoint steps "
        "remain disjoint and open in one attempt; the whole-change changelog check runs from the "
        "goal's finalCheck or finalChecks, never from the step check."
    )
    missing = [
        needle
        for needle in ("CHANGELOG.md", "fragment:", "finalCheck", "disjoint", sentence)
        if needle not in task
    ]
    assert not missing, "T545: the task drops the changelog deferral rule: " + repr(missing)


def test_the_planner_dispatch_names_a_goal_constraint_that_forces_one_path_into_every_step(run, tmp_path):
    """atelier goal T546: the planner dispatch names a goal constraint that forces one path into every step and chains those steps"""
    task = " ".join(planner_task(run, tmp_path).split())
    sentence = (
        "A goal constraint that forces one path into every step is named in one line of ## TECHNICAL "
        "with the path and the success criterion that forces it, and those steps share the path, so "
        "no batch of that repository opens in one attempt and each later step waits in depends on:."
    )
    missing = [
        needle
        for needle in ("goal constraint", "path", "criterion", "no batch", "depends on:", sentence)
        if needle not in task
    ]
    assert not missing, "T546: the task drops the forcing constraint rule: " + repr(missing)


def test_the_planner_dispatch_omits_the_changelog_deferral_when_the_goal_forbids_changelog(
    run, tmp_path
):
    """atelier goal T553: the planner dispatch omits the changelog deferral when the goal forbids or excludes CHANGELOG.md"""
    task = " ".join(planner_task(run, tmp_path).split())
    forbidden = (
        "keeps its CHANGELOG.md entry in its declared fragment:",
        "forces CHANGELOG.md into every path-changing step's where:",
    )
    present = [needle for needle in forbidden if needle in task]
    assert not present, "T553: the task asks for a forbidden changelog path: " + repr(present)
    assert "A goal constraint that forces one path into every step" in task, (
        "T553: the task drops the forcing constraint rule for a goal forbidding CHANGELOG.md"
    )


def test_the_planner_dispatch_serializes_the_path_changing_steps_when_the_goal_has_no_final_check(
    run, tmp_path
):
    """atelier goal T556: the planner dispatch serializes the path-changing steps when the goal has no final check"""
    block = {
        "areaScope": ["src", "CHANGELOG.md"],
        "forbiddenPaths": [],
        "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "successCriteria": [
            {"id": "SC-1", "observation": "the fallback rule reaches the planner dispatch"}
        ],
    }
    task = " ".join(planner_task_with_block(run, tmp_path, block).split())
    sentence = (
        "When the goal's step check enforces the changelog over the committed range and declares no "
        "final check, that constraint forces CHANGELOG.md into every path-changing step's where:, "
        "so each step records its own entry there, and serializes those steps in depends on: "
        "instead of the fragment deferral."
    )
    missing = [
        needle
        for needle in (
            "CHANGELOG.md",
            "depends on:",
            "so each step records its own entry there",
            sentence,
        )
        if needle not in task
    ]
    assert not missing, "T556: the task drops the fallback rule: " + repr(missing)
    forbidden = (
        "keeps its CHANGELOG.md entry in its declared fragment:",
        "never from the step check.",
    )
    present = [needle for needle in forbidden if needle in task]
    assert not present, (
        "T556: the task emits the fragment deferral without a final check: " + repr(present)
    )


def test_the_planner_dispatch_omits_the_changelog_deferral_when_the_goal_forbids_changelog_inside_its_area(
    run, tmp_path
):
    """atelier goal T557: the planner dispatch omits the changelog deferral when the goal forbids CHANGELOG.md inside its area"""
    block = {
        "areaScope": ["src", "CHANGELOG.md"],
        "forbiddenPaths": ["CHANGELOG.md"],
        "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "successCriteria": [
            {"id": "SC-1", "observation": "the forbidden changelog path reaches the planner dispatch"}
        ],
    }
    task = " ".join(planner_task_with_block(run, tmp_path, block).split())
    forbidden = (
        "keeps its CHANGELOG.md entry in its declared fragment:",
        "forces CHANGELOG.md into every path-changing step's where:",
    )
    present = [needle for needle in forbidden if needle in task]
    assert not present, "T557: the task asks for a forbidden changelog path: " + repr(present)
    assert "A goal constraint that forces one path into every step" in task, (
        "T557: the task drops the forcing constraint rule for a forbidden changelog path"
    )


def test_the_planner_dispatch_keeps_the_goal_the_criteria_and_the_check(
    run, tmp_path
):
    """atelier goal T344: the planner dispatch keeps the goal, the criteria and the check"""
    task = planner_task(run, tmp_path)
    flat_task = " ".join(task.split())
    criteria = (
        ("SC-1", "a goal document projects into the closed types of the kernel"),
        ("SC-2", "a goal document with any defect is refused with GOAL_INVALID"),
        ("SC-3", "every path of every step stays inside the goal area"),
    )
    missing = [
        identifier + " " + observation
        for identifier, observation in criteria
        if identifier not in flat_task or observation not in flat_task
    ]
    check = "check: python3 -m pytest tests/atelier -q (cwd ., timeoutMs 300000)"
    if check not in flat_task:
        missing.append(check)
    if plan_validate_line() not in task.split("\n"):
        missing.append("validate line " + repr(plan_validate_line()))
    assert not missing, "T344: the task loses the criteria, the check or the validator: " + repr(missing)


def test_the_planner_dispatch_writes_no_artifact_and_the_run_opens_over_a_staged_plan(
    run, tmp_path
):
    """atelier goal T242: the planner dispatch writes no artifact and the run opens over a plan the caller stages"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    goal_path, goal_bytes = approved_goal(base)
    _, plan_bytes = approved_plan(base)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest_for(plan_bytes, head, goal_bytes=goal_bytes))
    run_dir = os.path.join(base, "run")
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            goal_path,
        ],
        cwd=base,
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T242: plan-dispatch exited " + str(result.code) + ": " + str(result)
    assert not os.path.exists(run_dir), (
        "T242: the dispatch created the run directory " + run_dir
    )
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
        "T242: init at the sealed plan path exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert run_document(run_dir)["revision"] == 1, (
        "T242: init sealed revision " + repr(run_document(run_dir)["revision"])
    )


def test_the_dispatch_creates_no_directory(run, tmp_path):
    """atelier goal T243: the dispatch creates no directory"""
    run_dir = os.path.join(str(tmp_path), "run")
    os.makedirs(run_dir)
    argv = [
        sys.executable,
        str(GOAL),
        "plan-dispatch",
        "--goal",
        str(FIXTURES / "goal-valid.md"),
    ]
    first = run(argv, cwd=str(tmp_path), env=GOAL_ENVIRONMENT)
    assert first.code == 0, "T243: plan-dispatch exited " + str(first.code) + ": " + str(first)
    second = run(argv, cwd=str(tmp_path), env=GOAL_ENVIRONMENT)
    assert second.code == 0, "T243: the repeat exited " + str(second.code) + ": " + str(second)
    assert os.listdir(run_dir) == [], (
        "T243: the dispatch created " + repr(os.listdir(run_dir))
    )
    assert sorted(os.listdir(str(tmp_path))) == ["run"], (
        "T243: the dispatch created " + repr(sorted(os.listdir(str(tmp_path))))
    )
    assert first.out == second.out, (
        "T243: the two dispatches differ: " + first.out.strip() + " and " + second.out.strip()
    )


def test_the_dispatch_refuses_a_goal_that_is_not_projected(run):
    """atelier goal T175: the dispatch refuses a goal that is not projected"""
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-no-prose.md"),
        ],
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T175: the refusal exited " + str(result.code) + ": " + str(result)
    assert result.out.strip() != "", "T175: the refusal printed no error document: " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T175: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "GOAL_INVALID", (
        "T175: the refusal code is " + repr(error.get("code"))
    )
    assert "prose" in error.get("detail", ""), (
        "T175: the refusal detail is " + repr(error.get("detail"))
    )


def test_the_dispatch_of_a_missing_goal_path_prints_the_error_document(run, tmp_path):
    """atelier goal T196: the dispatch of a missing goal path prints the error document"""
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(tmp_path / "missing.md"),
        ],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T196: the missing goal exited " + str(result.code) + ": " + str(
        result
    )
    assert result.out.strip() != "", "T196: the refusal printed no error document: " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T196: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "GOAL_INVALID", (
        "T196: the refusal code is " + repr(error.get("code"))
    )
    assert error.get("detail", "").startswith("the goal cannot be read: "), (
        "T196: the refusal detail is " + repr(error.get("detail"))
    )


def test_the_dispatch_of_a_goal_that_is_not_utf8_prints_the_error_document(run, tmp_path):
    """atelier goal T197: the dispatch of a goal that is not UTF-8 prints the error document"""
    goal_path = tmp_path / "not-utf8.md"
    goal_path.write_bytes(b"the goal is \xff not utf8\n")
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(goal_path),
        ],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T197: the not UTF-8 goal exited " + str(result.code) + ": " + str(
        result
    )
    assert result.out.strip() != "", "T197: the refusal printed no error document: " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T197: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "GOAL_INVALID", (
        "T197: the refusal code is " + repr(error.get("code"))
    )
    assert error.get("detail") == "the goal is not UTF-8", (
        "T197: the refusal detail is " + repr(error.get("detail"))
    )


def test_the_coverage_question_lists_every_criterion_and_judges_no_prose(run, tmp_path, monkeypatch):
    """atelier goal T176: the coverage question lists every criterion and judges no prose"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-uncertain.json", "R-2", 1)
    )
    assert status == 1, (
        "T176: the uncertain coverage pass exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    document = run_document(run_dir)
    projections = document["coverageDecision"]["escalation"]["projections"]
    assert len(projections) == 1, (
        "T176: the coverage record holds " + str(len(projections)) + " projections"
    )
    asked = projections[0]["questions"]
    assert sorted(asked) == ["goal-coverage"], (
        "T176: the coverage pass asked " + repr(sorted(asked))
    )
    question = asked["goal-coverage"]
    criteria = (
        ("SC-1", "the coverage question lists every criterion of the goal"),
        ("SC-2", "the allow of the coverage opens the execution of the run"),
        ("SC-3", "the deny of the coverage closes the run before any check"),
    )
    for identifier, observation in criteria:
        named = identifier + ": " + observation
        assert named in question["instructions"], (
            "T176: the instructions of the coverage question drop " + repr(named)
        )
    assert sorted(question["criteria"]) == ["allow", "deny"], (
        "T176: the coverage question carries the criteria " + repr(sorted(question["criteria"]))
    )
    for label, text in question["criteria"].items():
        assert text.strip() != "", "T176: the criterion of " + label + " is empty"
        for word in ("prose", "execut"):
            assert word not in text.lower(), (
                "T176: the criterion of " + label + " judges " + repr(word) + ": " + text
            )


def test_the_coverage_allow_opens_the_execution_without_changing_the_frozen_evidence(
    run, tmp_path, monkeypatch
):
    """atelier goal T177: the coverage allow opens the execution without changing the frozen evidence"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    machine = script("atelier_machine")
    frozen = run_document(run_dir)
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-allow.json", "R-2", 1)
    )
    assert status == 0, (
        "T177: coverage-decide exited " + str(status) + " printing " + output + " and " + error
    )
    document = run_document(run_dir)
    record = document["coverageDecision"]
    assert record["status"] == "allowed", (
        "T177: the coverage record is " + repr(record["status"]) + " after the allow"
    )
    assert record["receiptRef"] == {"requestId": "R-2", "revision": 2}, (
        "T177: the coverage record references " + repr(record["receiptRef"])
    )
    assert document["state"] == "initialized", (
        "T177: the allow moved the run to " + document["state"]
    )
    for key in ("approvedPlanText", "approvedPlanSha256", "goalText", "goalSha256"):
        assert document[key] == frozen[key], "T177: the allow changed " + key
    sealed = machine.coverage_receipt(document)
    assert isinstance(sealed, machine.Pass), (
        "T177: the coverage record references no authorized receipt: " + str(sealed)
    )
    assert sealed.value["requestId"] == "R-2", (
        "T177: the receipt the seal reads is " + repr(sealed.value["requestId"])
    )
    votes = sealed.value["decision"]["votes"]
    assert votes[machine.COVERAGE_QUESTION_ID] == {"label": "allow", "probability": 0.9}, (
        "T177: the coverage receipt carries the votes " + repr(votes)
    )
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-3", "--expected-revision", "2"
    )
    assert status == 0, (
        "T177: baseline after the coverage allow exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert run_document(run_dir)["state"] == "baselined", (
        "T177: the baseline left the run in " + repr(run_document(run_dir)["state"])
    )


def test_the_coverage_decision_is_idempotent_and_a_conflicting_payload_mutates_nothing(
    run, tmp_path, monkeypatch
):
    """atelier goal T179: the coverage decision is idempotent and a conflicting payload mutates nothing"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    arguments = coverage_arguments("coverage-response-allow.json", "R-2", 1)
    status, output, error = machine_run(run, run_dir, *arguments)
    assert status == 0, (
        "T179: the first pass exited " + str(status) + " printing " + output + " and " + error
    )
    decided = run_document(run_dir)
    status, output, error = machine_run(run, run_dir, *arguments)
    assert status == 0, (
        "T179: the replay exited " + str(status) + " printing " + output + " and " + error
    )
    assert json.loads(output) == decided["receipts"][-1], (
        "T179: the replay returned the receipt " + output
    )
    assert run_document(run_dir) == decided, (
        "T179: the replay committed a second transition, the run is at revision "
        + str(run_document(run_dir)["revision"])
    )
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-deny.json", "R-2", 1)
    )
    assert status == 2, (
        "T179: the conflicting payload exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "REQUEST_ID_CONFLICT", (
        "T179: the conflicting payload refused with " + repr(printed_code(output))
    )
    assert run_document(run_dir) == decided, (
        "T179: the conflicting payload mutated the document, the run is at revision "
        + str(run_document(run_dir)["revision"])
    )


def test_the_coverage_deny_closes_the_run_before_any_check(run, tmp_path, monkeypatch):
    """atelier goal T178: the coverage deny closes the run before any check"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-deny.json", "R-2", 1)
    )
    assert status == 1, (
        "T178: the deny exited " + str(status) + " printing " + output + " and " + error
    )
    receipt = json.loads(output)
    assert receipt["code"] == "CONFIRMATION_DENIED", (
        "T178: the denial receipt carries the code " + repr(receipt["code"])
    )
    document = run_document(run_dir)
    assert document["state"] == "failed", (
        "T178: the deny left the run in " + repr(document["state"])
    )
    assert document["verdict"] == "failed", (
        "T178: the deny left the verdict " + repr(document["verdict"])
    )
    assert document["coverageDecision"]["status"] == "denied", (
        "T178: the coverage record is " + repr(document["coverageDecision"]["status"])
    )
    guarded = [entry for entry in document["receipts"] if entry["guard"] is not None]
    assert guarded == [], "T178: the deny ran the checks " + repr(guarded)
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-3", "--expected-revision", "2"
    )
    assert status == 1, (
        "T178: baseline after the deny exited " + str(status) + " printing " + output
    )
    assert printed_code(output) == "CONFIRMATION_DENIED", (
        "T178: baseline after the deny refused with " + repr(printed_code(output))
    )
    assert run_document(run_dir)["state"] == "failed", (
        "T178: the refused baseline moved the run to " + run_document(run_dir)["state"]
    )


def test_baseline_and_implement_start_each_require_the_current_coverage_seal(
    run, tmp_path, monkeypatch
):
    """atelier goal T180: baseline and implement-start each require the current coverage seal"""
    clear_decision_environment(monkeypatch)
    base = str(tmp_path)

    fresh = os.path.join(base, "fresh")
    os.makedirs(fresh)
    run_dir, _ = coverage_run(run, fresh)
    refused_by_the_seal(run, run_dir, "T180: no coverage decision yet", "DECISION_PENDING")

    pending = os.path.join(base, "pending")
    os.makedirs(pending)
    pending_dir, _ = coverage_run(run, pending)
    status, output, error = machine_run(
        run, pending_dir, *coverage_arguments("coverage-response-uncertain.json", "R-2", 1)
    )
    assert status == 1, (
        "T180: the uncertain pass exited " + str(status) + " printing " + output + " and " + error
    )
    assert printed_code(output) == "DECISION_PENDING", (
        "T180: the uncertain pass printed " + repr(printed_code(output))
    )
    assert run_document(pending_dir)["coverageDecision"]["status"] == "pending", (
        "T180: the uncertain pass closed the coverage as "
        + repr(run_document(pending_dir)["coverageDecision"]["status"])
    )
    refused_by_the_seal(run, pending_dir, "T180: a pending coverage decision", "DECISION_PENDING")

    another = os.path.join(base, "another-plan")
    os.makedirs(another)
    other_dir, _ = coverage_run(run, another)
    stale = run_document(other_dir)
    stale["coverageDecision"]["planSha256"] = hashlib.sha256(b"another approved plan").hexdigest()
    write_json(os.path.join(other_dir, DOCUMENT), stale)
    refused_by_the_seal(
        run, other_dir, "T180: a coverage record naming another plan", "STORE_INCONSISTENT"
    )


def test_the_second_coverage_pass_is_asked_over_the_same_evidence_with_the_first_vote(
    run, tmp_path, monkeypatch
):
    """atelier goal T181: the second coverage pass is asked over the same evidence with the first vote"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-uncertain.json", "R-2", 1)
    )
    assert status == 1, (
        "T181: the uncertain first pass exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "DECISION_PENDING", (
        "T181: the uncertain first pass printed " + repr(printed_code(output))
    )
    first = run_document(run_dir)
    assert first["attempts"]["decision"] == 1, (
        "T181: the first pass spent " + str(first["attempts"]["decision"]) + " decision attempts"
    )
    assert first["coverageDecision"]["escalation"]["stage"] == "pass-2", (
        "T181: the open coverage question is at "
        + repr(first["coverageDecision"]["escalation"]["stage"])
    )
    earlier = first["coverageDecision"]["escalation"]["projections"][0]
    status, output, error = machine_run(
        run,
        run_dir,
        *coverage_arguments("coverage-response-allow.json", "R-3", first["revision"], 2),
    )
    assert status == 0, (
        "T181: the second pass over the same evidence exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    second = run_document(run_dir)
    assert second["attempts"]["decision"] == 2, (
        "T181: the second pass spent "
        + str(second["attempts"]["decision"])
        + " decision attempts"
    )
    escalation = second["coverageDecision"]["escalation"]
    assert len(escalation["projections"]) == 2, (
        "T181: the two passes recorded " + str(len(escalation["projections"])) + " projections"
    )
    later = escalation["projections"][1]
    assert later["includedFiles"] == earlier["includedFiles"], (
        "T181: the second pass read other evidence: " + repr(later["includedFiles"])
    )
    instructions = later["questions"]["goal-coverage"]["instructions"]
    assert "The first pass voted: allow 0.5." in instructions, (
        "T181: the second coverage question reads " + repr(instructions)
    )
    assert second["coverageDecision"]["status"] == "allowed", (
        "T181: the coverage record is " + repr(second["coverageDecision"]["status"])
    )


def coverage_at_the_analyst(run, run_dir):
    """The first pass left the coverage uncertain and the second one was never readable."""
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-uncertain.json", "R-2", 1)
    )
    assert status == 1, (
        "the uncertain first pass exited " + str(status) + " printing " + output + " and " + error
    )
    status, output, error = machine_run(
        run,
        run_dir,
        *coverage_arguments(
            "escalation-response-invalid.json", "R-3", run_document(run_dir)["revision"], 2
        ),
    )
    assert status == 1, (
        "the unreadable second pass exited " + str(status) + " printing " + output + " and " + error
    )
    stage = run_document(run_dir)["coverageDecision"]["escalation"]["stage"]
    assert stage == "analyst", "the coverage question is at " + repr(stage)


def coverage_analyst(run, run_dir, recommendation_name, request_id):
    """Record the recommendation of the analyst over the coverage question, staged for its scope."""
    staged = os.path.join(run_dir, "staging", "analyst", "coverage.json")
    os.makedirs(os.path.dirname(staged), exist_ok=True)
    with open(staged, "wb") as handle:
        handle.write((FIXTURES / recommendation_name).read_bytes())
    return machine_run(
        run,
        run_dir,
        "decision-analyst",
        "--scope",
        "coverage",
        "--recommendation",
        staged,
        "--request-id",
        request_id,
        "--expected-revision",
        str(run_document(run_dir)["revision"]),
    )


def test_the_analyst_verified_allow_seals_the_same_goal_and_plan(run, tmp_path, monkeypatch):
    """atelier goal T182: the analyst verified allow seals the same goal and plan"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    coverage_at_the_analyst(run, run_dir)
    frozen = run_document(run_dir)
    status, output, error = coverage_analyst(
        run, run_dir, "coverage-analyst-allow-verified.json", "R-4"
    )
    assert status == 0, (
        "T182: the analyst allow exited " + str(status) + " printing " + output + " and " + error
    )
    document = run_document(run_dir)
    record = document["coverageDecision"]
    assert record["status"] == "allowed", (
        "T182: the coverage record is " + repr(record["status"]) + " after the analyst allow"
    )
    assert record["receiptRef"] == {"requestId": "R-4", "revision": document["revision"]}, (
        "T182: the coverage record references " + repr(record["receiptRef"])
    )
    for key in ("goalText", "goalSha256", "approvedPlanText", "approvedPlanSha256"):
        assert document[key] == frozen[key], "T182: the analyst allow changed " + key
    machine = script("atelier_machine")
    sealed = machine.coverage_receipt(document)
    assert isinstance(sealed, machine.Pass), (
        "T182: the coverage record references no authorized receipt: " + str(sealed)
    )
    assert sealed.value["requestId"] == "R-4", (
        "T182: the receipt the seal reads is " + repr(sealed.value["requestId"])
    )
    assert sealed.value["decision"]["source"] == "analyst", (
        "T182: the receipt the seal reads came from " + repr(sealed.value["decision"]["source"])
    )
    assert sealed.value["decision"]["labels"][machine.COVERAGE_QUESTION_ID] == "allow", (
        "T182: the analyst receipt carries the labels " + repr(sealed.value["decision"]["labels"])
    )


def test_the_analyst_verified_deny_closes_the_coverage(run, tmp_path, monkeypatch):
    """atelier goal T183: the analyst verified deny closes the coverage"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    coverage_at_the_analyst(run, run_dir)
    status, output, error = coverage_analyst(run, run_dir, "coverage-analyst-deny.json", "R-4")
    assert status == 1, (
        "T183: the analyst deny exited " + str(status) + " printing " + output + " and " + error
    )
    receipt = json.loads(output)
    assert receipt["code"] == "CONFIRMATION_DENIED", (
        "T183: the denial receipt carries the code " + repr(receipt["code"])
    )
    document = run_document(run_dir)
    assert document["state"] == "failed", (
        "T183: the analyst deny left the run in " + repr(document["state"])
    )
    assert document["verdict"] == "failed", (
        "T183: the analyst deny left the verdict " + repr(document["verdict"])
    )
    assert document["coverageDecision"]["status"] == "denied", (
        "T183: the coverage record is " + repr(document["coverageDecision"]["status"])
    )


def test_an_unverified_analyst_row_closes_the_coverage_and_refuses_any_later_decision(
    run, tmp_path, monkeypatch
):
    """atelier goal T184: an unverified analyst row closes the coverage and refuses any later decision"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    coverage_at_the_analyst(run, run_dir)
    status, output, error = coverage_analyst(
        run, run_dir, "coverage-analyst-allow-unverified.json", "R-4"
    )
    assert status == 1, (
        "T184: the unverified analyst row exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "DECISION_PENDING", (
        "T184: the unverified analyst row printed " + repr(printed_code(output))
    )
    document = run_document(run_dir)
    record = document["coverageDecision"]
    assert record["status"] == "pending", (
        "T184: the closed coverage record is " + repr(record["status"])
    )
    escalation = record["escalation"]
    assert escalation["stage"] == "resolution", (
        "T184: the closed coverage sits at " + repr(escalation["stage"])
    )
    assert escalation["analyst"]["labels"] == {}, (
        "T184: the terminal coverage sealed " + repr(escalation["analyst"]["labels"])
    )
    status, output, error = machine_run(
        run,
        run_dir,
        *coverage_arguments("coverage-response-allow.json", "R-5", document["revision"]),
    )
    assert status == 1, (
        "T184: the coverage decision after the terminal close exited "
        + str(status)
        + " printing "
        + output
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T184: a later coverage decision printed " + repr(printed_code(output))
    )
    refused_by_the_seal(
        run, run_dir, "T184: a coverage the analyst left open", "DECISION_PENDING"
    )


def test_the_split_of_the_two_coverage_passes_leaves_the_question_for_the_coordinator(
    run, tmp_path, monkeypatch
):
    """atelier goal T203: two coverage passes that disagree leave the question for the coordinator"""
    clear_decision_environment(monkeypatch)
    monkeypatch.setenv("ATELIER_DECISION_STATE_BYTES", "600")
    base = str(tmp_path)
    run_dir, _ = coverage_run(run, base)
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-uncertain.json", "R-2", 1)
    )
    assert status == 1, (
        "T203: the uncertain first pass exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "DECISION_PENDING", (
        "T203: the uncertain first pass printed " + repr(printed_code(output))
    )
    first = run_document(run_dir)
    record = first["coverageDecision"]["escalation"]["projections"][0]
    assert record["omittedFiles"] == ["approved-plan.md", "goal.md"], (
        "T203: the first pass omitted " + repr(record["omittedFiles"])
    )
    assert record["includedFiles"] == [], (
        "T203: the first pass included " + repr(record["includedFiles"])
    )
    assert first["coverageDecision"]["escalation"]["stage"] == "pass-2", (
        "T203: the vote of the first pass under the threshold left the escalation at "
        + repr(first["coverageDecision"]["escalation"]["stage"])
    )
    status, output, error = machine_run(
        run,
        run_dir,
        *coverage_arguments("coverage-response-split.json", "R-3", first["revision"], 2),
    )
    assert status == 1, (
        "T203: the second pass exited " + str(status) + " printing " + output + " and " + error
    )
    assert printed_code(output) == "DECISION_PENDING", (
        "T203: the denied second pass printed " + repr(printed_code(output))
    )
    second = run_document(run_dir)
    escalation = second["coverageDecision"]["escalation"]
    assert escalation["stage"] == "resolution", (
        "T203: the split of the two passes left the escalation at " + repr(escalation["stage"])
    )
    assert second["coverageDecision"]["status"] == "pending", (
        "T203: the split closed the coverage record as "
        + repr(second["coverageDecision"]["status"])
    )
    projections = escalation["projections"]
    assert len(projections) == 2, (
        "T203: the coverage record holds " + str(len(projections)) + " projections"
    )
    later = projections[1]
    assert later["includedFiles"] == ["approved-plan.md", "goal.md"], (
        "T203: the second pass read " + repr(later["includedFiles"])
    )
    assert later["omittedFiles"] == [], (
        "T203: the second pass omitted " + repr(later["omittedFiles"])
    )
    instructions = later["questions"]["goal-coverage"]["instructions"]
    assert "Second pass of the same question, over the same evidence." in instructions, (
        "T203: the instructions of the second pass are " + repr(instructions)
    )
    assert "The first pass voted: allow 0.5." in instructions, (
        "T203: the second question cites no vote of the first pass: " + repr(instructions)
    )
    reason_path = os.path.join(base, "reason.txt")
    with open(reason_path, "w", encoding="utf-8") as handle:
        handle.write("the two coverage passes disagree, and the coordinator settles the question\n")
    status, output, error = machine_run(
        run,
        run_dir,
        "decision-resolve",
        "--scope",
        "coverage",
        "--label",
        "allow",
        "--reason",
        reason_path,
        "--request-id",
        "H-1",
        "--expected-revision",
        str(second["revision"]),
    )
    assert status == 0, (
        "T203: the coordinator who resolves the split coverage exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    resolved = run_document(run_dir)
    assert resolved["coverageDecision"]["status"] == "allowed", (
        "T203: the resolution left the coverage record as "
        + repr(resolved["coverageDecision"]["status"])
    )
    assert resolved["coverageDecision"]["escalation"]["stage"] == "authorized", (
        "T203: the resolution left the escalation at "
        + repr(resolved["coverageDecision"]["escalation"]["stage"])
    )
    sealed = resolved["receipts"][-1]["decision"]
    assert sealed["label"] == "allow", (
        "T203: the resolution sealed " + repr(sealed["label"])
    )
    assert sealed["labels"] == {"goal-coverage": "allow"}, (
        "T203: the resolution sealed " + repr(sealed["labels"])
    )
    assert sealed["votes"]["goal-coverage"] == [
        {"label": "allow", "probability": 0.5},
        {"label": "deny", "probability": 0.6},
    ], (
        "T203: the resolution records the votes " + repr(sealed["votes"])
    )


def test_the_coverage_decision_refuses_a_pass_out_of_range_and_a_decision_after_the_baseline(
    run, tmp_path, monkeypatch
):
    """atelier goal T204: the coverage decision refuses a pass out of range and a decision after the baseline"""
    clear_decision_environment(monkeypatch)
    run_dir, _ = coverage_run(run, str(tmp_path))
    before = run_document(run_dir)
    status, output, error = machine_run(
        run,
        run_dir,
        *coverage_arguments(
            "coverage-response-allow.json", "R-2", before["revision"], 3
        ),
    )
    assert status == 2, (
        "T204: --pass 3 exited " + str(status) + " printing " + output + " and " + error
    )
    assert "--pass takes 1 or 2" in output, (
        "T204: --pass 3 printed " + repr(output)
    )
    assert run_document(run_dir) == before, (
        "T204: --pass 3 changed the run document"
    )
    status, output, error = machine_run(
        run, run_dir, *coverage_arguments("coverage-response-allow.json", "R-3", before["revision"])
    )
    assert status == 0, (
        "T204: the coverage allow exited " + str(status) + " printing " + output + " and " + error
    )
    status, output, error = machine_run(
        run,
        run_dir,
        "baseline",
        "--request-id",
        "R-4",
        "--expected-revision",
        str(run_document(run_dir)["revision"]),
    )
    assert status == 0, (
        "T204: the baseline exited " + str(status) + " printing " + output + " and " + error
    )
    status, output, error = machine_run(
        run,
        run_dir,
        *coverage_arguments(
            "coverage-response-allow.json",
            "R-5",
            run_document(run_dir)["revision"],
        ),
    )
    assert status == 1, (
        "T204: a coverage decision after the baseline exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T204: a coverage decision after the baseline printed " + repr(printed_code(output))
    )


def test_the_analyst_refuses_the_coverage_outside_its_stage_and_an_unreadable_recommendation(
    run, tmp_path, monkeypatch
):
    """atelier goal T205: the analyst refuses the coverage outside its stage and an unreadable recommendation"""
    clear_decision_environment(monkeypatch)
    outside = tmp_path / "outside"
    outside.mkdir()
    run_dir, _ = coverage_run(run, str(outside))
    status, output, error = coverage_analyst(
        run, run_dir, "coverage-analyst-allow-verified.json", "A-1"
    )
    assert status == 1, (
        "T205: an analyst coverage at pass-1 exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T205: an analyst coverage at pass-1 printed " + repr(printed_code(output))
    )
    unreadable = tmp_path / "unreadable"
    unreadable.mkdir()
    other_dir, _ = coverage_run(run, str(unreadable))
    coverage_at_the_analyst(run, other_dir)
    before = run_document(other_dir)
    status, output, error = coverage_analyst(
        run, other_dir, "coverage-analyst-unreadable.json", "A-2"
    )
    assert status == 1, (
        "T205: an unreadable recommendation exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "MODEL_OUTPUT_INVALID", (
        "T205: an unreadable recommendation printed " + repr(printed_code(output))
    )
    after = run_document(other_dir)
    assert after["attempts"]["decision"] == before["attempts"]["decision"] + 1, (
        "T205: the unreadable recommendation counted "
        + str(after["attempts"]["decision"])
        + " decision attempts over "
        + str(before["attempts"]["decision"])
    )
    assert after["coverageDecision"]["status"] == "pending", (
        "T205: the coverage record is "
        + repr(after["coverageDecision"]["status"])
        + " after an unreadable recommendation"
    )
    assert after["coverageDecision"]["escalation"]["stage"] == "analyst", (
        "T205: the coverage escalation is at "
        + repr(after["coverageDecision"]["escalation"]["stage"])
    )


def test_the_coverage_the_analyst_left_open_is_resolved_by_the_coordinator(
    run, tmp_path, monkeypatch
):
    """atelier goal T241: the coverage the analyst left open is resolved by the coordinator"""
    clear_decision_environment(monkeypatch)
    base = str(tmp_path)
    run_dir, _ = coverage_run(run, base)
    coverage_at_the_analyst(run, run_dir)
    status, output, error = coverage_analyst(
        run, run_dir, "coverage-analyst-allow-unverified.json", "R-4"
    )
    assert status == 1, (
        "T241: the open analyst coverage exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert printed_code(output) == "DECISION_PENDING", (
        "T241: the open analyst coverage printed " + repr(printed_code(output))
    )
    document = run_document(run_dir)
    escalation = document["coverageDecision"]["escalation"]
    assert escalation["stage"] == "resolution", (
        "T241: the open analyst coverage sits at " + repr(escalation["stage"])
    )
    assert escalation["analyst"]["labels"] == {}, (
        "T241: the open analyst coverage sealed " + repr(escalation["analyst"]["labels"])
    )
    assert document["coverageDecision"]["status"] == "pending", (
        "T241: the open analyst coverage closed the record to "
        + repr(document["coverageDecision"]["status"])
    )
    reason_path = os.path.join(base, "reason.txt")
    with open(reason_path, "w", encoding="utf-8") as handle:
        handle.write("the evidence of the coverage settles the question on its own terms\n")
    status, output, error = machine_run(
        run,
        run_dir,
        "decision-resolve",
        "--scope",
        "coverage",
        "--label",
        "allow",
        "--reason",
        reason_path,
        "--request-id",
        "H-1",
        "--expected-revision",
        str(document["revision"]),
    )
    assert status == 0, (
        "T241: the coordinator who resolves the coverage exited "
        + str(status)
        + " printing "
        + output
        + " and "
        + error
    )
    assert run_document(run_dir)["coverageDecision"]["status"] == "allowed", (
        "T241: the coordinator who resolves the coverage left it "
        + repr(run_document(run_dir)["coverageDecision"]["status"])
    )


def test_the_planner_dispatch_names_the_universal_check_and_one_line_per_repository_check(
    run, tmp_path
):
    """atelier goal T367: the planner dispatch names the universal check and one line per repository check"""
    base = str(tmp_path)
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "checks": {
            "repo-a": {
                "argv": ["python3", "-m", "pytest", "tests/a", "-q"],
                "cwd": ".",
                "timeoutMs": 2000,
            }
        },
        "successCriteria": [{"id": "SC-1", "observation": "one check per repository"}],
    }
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "w", encoding="utf-8") as handle:
        handle.write(
            "# Goal: one check per repository\n"
            "\n"
            "The dispatch of a goal names the check of every repository the goal declares.\n"
            "\n"
            "```atelier-goal\n" + json.dumps(block, indent=2) + "\n```\n"
        )
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            goal_path,
        ],
        cwd=base,
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T367: plan-dispatch exited " + str(result.code) + ": " + str(result)
    lines = json.loads(result.out)["task"].split("\n")
    assert "check: python3 -V (cwd ., timeoutMs 1000)" in lines, (
        "T367: the task drops the universal check: " + repr(lines)
    )
    assert "checks: repo-a python3 -m pytest tests/a -q (cwd ., timeoutMs 2000)" in lines, (
        "T367: the task drops the check of repo-a: " + repr(lines)
    )
    single = planner_task(run, tmp_path).split("\n")
    assert "check: python3 -m pytest tests/atelier -q (cwd ., timeoutMs 300000)" in single, (
        "T367: the task of one repository drops its check: " + repr(single)
    )
    assert [line for line in single if line.startswith("checks:")] == [], (
        "T367: the task of one repository names repository checks: " + repr(single)
    )


CONTRACT_STEP_LINE = (
    "1. Add the plan validate command \u2014 where:"
    " skills/coding/pablo-atelier/scripts/atelier_goal.py \u2014 covers: R3 \u2014 depends on:"
    " none \u2014 seam: S3 goal-cli \u2014 tests: T1 \u2192 verify: python3 -m pytest"
    " tests/atelier/test_goal.py -q"
)
CONTRACT_TEST_ROW = "| T1 | S3 goal-cli | a step names its test line | input -> expected | boundary | C |"


def contract_plan(contracts=True, steps=1):
    """The text of a plan that carries the output contract and the steps that name their test ids."""
    numbers = [str(number) for number in range(1, steps + 1)]
    step_lines = [
        CONTRACT_STEP_LINE.replace("1. ", number + ". ", 1).replace(
            "tests: T1", "tests: T" + number
        )
        for number in numbers
    ]
    test_rows = [
        CONTRACT_TEST_ROW.replace("| T1 |", "| T" + number + " |") for number in numbers
    ]
    parts = [
        "# Approved plan",
        "",
        "```atelier-steps",
        *step_lines,
        "```",
        "",
        "## PLAN",
        "",
        "## TECHNICAL",
        "",
        "### Chosen approach",
        "",
        "The plan validates one step at a time.",
        "",
        "### Decisions",
        "",
        "- D1: the plan keeps its step and test lines closed.",
        "",
    ]
    if contracts:
        parts.extend(("## Contracts (signatures only, no bodies)", ""))
    parts.extend(("## Test plan (lines verbatim)", "", *test_rows, ""))
    return "\n".join(parts)


def test_plan_validate_exits_zero_over_a_plan_that_carries_the_contract(run, tmp_path):
    """atelier goal T382: `G plan-validate` exits 0 over a plan that carries the contract and prints the steps and the test ids"""
    plan_path = tmp_path / "plan.md"
    plan_path.write_text(contract_plan(), encoding="utf-8")
    result = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(plan_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T382: plan-validate exited " + str(result.code) + ": " + str(result)
    document = json.loads(result.out)
    assert document == {"plan": str(plan_path), "steps": 1, "testIds": ["T1"]}, (
        "T382: plan-validate printed " + repr(document)
    )


def test_plan_validate_exits_zero_over_a_step_that_declares_changelog_beside_its_source_path(
    run, tmp_path
):
    """atelier goal T547: `G plan-validate` exits 0 over a step declaring CHANGELOG.md beside its source path"""
    step_line = CONTRACT_STEP_LINE.replace(
        "where: skills/coding/pablo-atelier/scripts/atelier_goal.py",
        "where: src/a.py, CHANGELOG.md",
    )
    plan_path = tmp_path / "plan.md"
    plan_path.write_text(contract_plan().replace(CONTRACT_STEP_LINE, step_line), encoding="utf-8")
    result = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(plan_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T547: plan-validate exited " + str(result.code) + ": " + str(result)
    document = json.loads(result.out)
    assert document == {"plan": str(plan_path), "steps": 1, "testIds": ["T1"]}, (
        "T547: plan-validate printed " + repr(document)
    )


def test_plan_validate_exits_one_naming_the_defect_over_a_plan_that_misses_the_contract(
    run, tmp_path
):
    """atelier goal T383: `G plan-validate` exits 1 naming the defect over a plan that misses the contract"""
    plan_path = tmp_path / "plan.md"
    plan_path.write_text(contract_plan(contracts=False), encoding="utf-8")
    result = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(plan_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T383: plan-validate exited " + str(result.code) + ": " + str(result)
    assert result.out.strip() != "", "T383: the refusal printed no error document: " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T383: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "TICKET_INVALID", (
        "T383: the refusal code is " + repr(error.get("code"))
    )
    assert "Contracts" in error.get("detail", ""), (
        "T383: the refusal detail is " + repr(error.get("detail"))
    )


def test_plan_validate_refuses_a_plan_that_lacks_the_chosen_approach_or_decisions_heading(
    run, tmp_path
):
    """atelier goal T535: `G plan-validate` exits 1 with TICKET_INVALID naming the missing Chosen approach or Decisions heading"""
    cases = (
        (
            "missing-chosen-approach",
            contract_plan().replace("### Chosen approach\n", ""),
            ("Chosen approach",),
        ),
        (
            "missing-decisions",
            contract_plan().replace("### Decisions\n", ""),
            ("Decisions",),
        ),
        (
            "missing-both",
            contract_plan()
            .replace("### Chosen approach\n", "")
            .replace("### Decisions\n", ""),
            ("Chosen approach", "Decisions"),
        ),
    )
    for label, text, headings in cases:
        plan_path = tmp_path / (label + ".md")
        plan_path.write_text(text, encoding="utf-8")
        result = run(
            [sys.executable, str(GOAL), "plan-validate", "--plan", str(plan_path)],
            cwd=str(tmp_path),
            env=GOAL_ENVIRONMENT,
        )
        assert result.code == 1, (
            "T535: the " + label + " plan exited " + str(result.code) + ": " + str(result)
        )
        document = json.loads(result.out)
        assert set(document) == {"error"}, (
            "T535: the refusal of " + label + " carries the keys " + repr(sorted(document))
        )
        error = document["error"]
        assert error.get("code") == "TICKET_INVALID", (
            "T535: the refusal code of " + label + " is " + repr(error.get("code"))
        )
        detail = error.get("detail", "")
        for heading in headings:
            assert heading in detail, (
                "T535: the refusal of " + label + " does not name " + heading + ": " + repr(detail)
            )
        for other in set(("Chosen approach", "Decisions")) - set(headings):
            assert other not in detail, (
                "T535: the refusal of " + label + " names " + other + ": " + repr(detail)
            )


def two_test_line_plan(agent_slot):
    """The text of a one-step plan whose step names the test lines T1 and T2, with the agent slot given."""
    step_line = CONTRACT_STEP_LINE.replace("tests: T1", "tests: T1,T2" + agent_slot)
    text = contract_plan().replace(CONTRACT_STEP_LINE, step_line)
    return text.replace(
        CONTRACT_TEST_ROW,
        CONTRACT_TEST_ROW + "\n" + CONTRACT_TEST_ROW.replace("| T1 |", "| T2 |"),
    )


def test_plan_validate_refuses_a_step_not_run_by_a_worker_that_names_two_test_lines(run, tmp_path):
    """atelier goal T505: `G plan-validate` refuses a step not run by agent worker that names two test lines, naming the step"""
    refused_path = tmp_path / "refused.md"
    refused_path.write_text(two_test_line_plan(""), encoding="utf-8")
    accepted_path = tmp_path / "accepted.md"
    accepted_path.write_text(two_test_line_plan(" \u2014 agent: worker"), encoding="utf-8")
    refused = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(refused_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert refused.code == 1, "T505: plan-validate exited " + str(refused.code) + ": " + str(refused)
    error = json.loads(refused.out)["error"]
    assert error.get("code") == "TICKET_INVALID", (
        "T505: the refusal code is " + repr(error.get("code"))
    )
    detail = error.get("detail", "")
    assert "step 1" in detail and "exactly one" in detail, (
        "T505: the refusal detail is " + repr(detail)
    )
    accepted = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(accepted_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert accepted.code == 0, (
        "T505: plan-validate of the worker step exited " + str(accepted.code) + ": " + str(accepted)
    )


def test_the_planner_dispatch_asks_every_step_not_run_by_a_worker_for_exactly_one_test_line(
    run, tmp_path
):
    """atelier goal T506: the planner dispatch asks every step not run by agent worker to name exactly one test line"""
    task = " ".join(planner_task(run, tmp_path).split())
    sentence = (
        "A step that is not agent: worker names exactly one test line in tests:, because the "
        "certificate its executor stages records one red and one green; a plan whose step names "
        "more is refused with TICKET_INVALID."
    )
    assert sentence in task, "T506: the task drops the one-test-line rule: " + repr(task)


def test_plan_validate_of_a_missing_plan_prints_the_error_document(run, tmp_path):
    """atelier goal T384: `G plan-validate` of a missing plan path prints the error document"""
    missing = tmp_path / "absent.md"
    result = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(missing)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T384: the missing plan exited " + str(result.code) + ": " + str(result)
    assert result.out.strip() != "", "T384: the refusal printed no error document: " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T384: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "TICKET_INVALID", (
        "T384: the refusal code is " + repr(error.get("code"))
    )
    assert str(missing) in error.get("detail", ""), (
        "T384: the refusal detail names no path: " + repr(error.get("detail"))
    )


def test_the_planner_dispatch_carries_the_validate_line_of_the_plan_validator(run, tmp_path):
    """atelier goal T385: the planner dispatch carries the validate line of the plan validator"""
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-valid.md"),
        ],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T385: plan-dispatch exited " + str(result.code) + ": " + str(result)
    lines = json.loads(result.out)["task"].split("\n")
    validate = plan_validate_line()
    assert validate in lines, "T385: the task carries no validate line: " + repr(lines)
    staging = [line for line in lines if "staging/" in line]
    assert staging == [], ("T385: the task names a staging path: " + repr(staging))


def test_plan_validate_of_a_plan_that_is_not_utf8_is_refused_naming_the_plan_path(run, tmp_path):
    """atelier goal T406: `G plan-validate` refuses a plan that is not UTF-8 naming the plan path"""
    plan_path = tmp_path / "not-utf8.md"
    plan_path.write_bytes(b"the plan is \xff not utf8\n")
    result = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(plan_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T406: the not UTF-8 plan exited " + str(result.code) + ": " + str(
        result
    )
    assert result.out.strip() != "", "T406: the refusal printed no error document: " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T406: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "TICKET_INVALID", (
        "T406: the refusal code is " + repr(error.get("code"))
    )
    assert str(plan_path) in error.get("detail", ""), (
        "T406: the refusal detail names no plan path: " + repr(error.get("detail"))
    )


def test_plan_validate_of_two_steps_answers_the_step_count_and_the_test_ids(run, tmp_path):
    """atelier goal T407: `G plan-validate` over a plan of two steps prints the step count and the test ids"""
    plan_path = tmp_path / "plan.md"
    plan_path.write_text(contract_plan(steps=2), encoding="utf-8")
    result = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(plan_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T407: plan-validate exited " + str(result.code) + ": " + str(result)
    document = json.loads(result.out)
    assert document == {"plan": str(plan_path), "steps": 2, "testIds": ["T1", "T2"]}, (
        "T407: plan-validate printed " + repr(document)
    )


def test_the_goal_stage_reads_documents_builds_errors_and_names_its_answers_in_one_place():
    """atelier goal T396: the goal stage reads documents in one place, builds the error document in one place and names the documents its commands answer with"""
    source = (SCRIPTS / "atelier_goal.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    readers = sorted(
        name
        for name, node in functions.items()
        if any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr == "read_bytes"
            for child in ast.walk(node)
        )
    )
    assert readers == ["read_document"], "T396: the readers of a document are " + repr(readers)
    builders = sorted(
        name
        for name, node in functions.items()
        if any(
            isinstance(child, ast.Dict)
            and any(
                isinstance(key, ast.Constant) and key.value == "error" for key in child.keys
            )
            for child in ast.walk(node)
        )
    )
    assert builders == ["error_answer"], (
        "T396: the builders of an error document are " + repr(builders)
    )
    for name in ("read_goal", "read_plan"):
        assert name not in functions, "T396: the module still declares " + name
    answers = (
        ("command_plan_dispatch", ("DispatchAnswer", "ErrorAnswer")),
        ("command_plan_validate", ("ValidationAnswer", "ErrorAnswer")),
    )
    for command, named in answers:
        node = functions.get(command)
        assert node is not None, "T396: the module declares no " + command
        annotation = node.returns
        assert annotation is not None, "T396: " + command + " carries no return annotation"
        declared = {child.id for child in ast.walk(annotation) if isinstance(child, ast.Name)}
        assert declared == {"Tuple", "int", "Union"} | set(named), (
            "T396: " + command + " answer names " + repr(sorted(declared))
        )
        for document in named:
            shape = classes.get(document)
            assert shape is not None, "T396: the module declares no " + document
            bases = [base.id for base in shape.bases if isinstance(base, ast.Name)]
            assert bases == ["TypedDict"], (
                "T396: the document " + document + " is declared over " + repr(bases)
            )


def test_the_entry_goal_document_block_closes_to_the_five_goal_keys_in_order():
    """atelier goal T455: the entry goal document block closes to the five goal keys in their order"""
    kernel = script("atelier_kernel")
    path = FIXTURES / "entry-goal.md"
    assert path.is_file(), "T455: the entry goal fixture is missing at " + str(path)
    _, rest = fixture("entry-goal.md").split("```atelier-goal\n", 1)
    block = json.loads(rest.split("```", 1)[0])
    assert list(block) == [key for key in kernel.GOAL_KEYS if key in block], (
        "T455: the atelier-goal block carries the keys " + repr(list(block))
    )


def test_the_entry_ticket_is_refused_with_goal_invalid_for_its_missing_goal_block():
    """atelier goal T452: the entry ticket is refused with GOAL_INVALID for its missing goal block"""
    kernel = script("atelier_kernel")
    path = FIXTURES / "entry-ticket.md"
    assert path.is_file(), "T452: the entry ticket fixture is missing at " + str(path)
    refused = kernel.parse_goal(fixture("entry-ticket.md"))
    assert isinstance(refused, kernel.Failure), "T452: the entry ticket gave " + repr(refused)
    assert refused.code == "GOAL_INVALID", "T452: the refusal code is " + repr(refused.code)
    assert "atelier-goal" in refused.detail, (
        "T452: the refusal detail names no atelier-goal block: " + repr(refused.detail)
    )


def test_the_goal_document_derived_from_the_ticket_projects_without_a_defect():
    """atelier goal T453: the goal document derived from the ticket projects without a defect"""
    kernel = script("atelier_kernel")
    accepted = kernel.parse_goal(fixture("entry-goal.md"))
    assert isinstance(accepted, kernel.Pass), "T453: the derived goal gave " + repr(accepted)
    goal = accepted.value
    assert goal.areaScope == ("skills/coding/pablo-atelier",), (
        "T453: areaScope is " + repr(goal.areaScope)
    )
    assert goal.successCriteria == (
        kernel.GoalSuccessCriterion(
            "SC-1", "the runbook states that the entry of a run is a ticket any person names"
        ),
        kernel.GoalSuccessCriterion(
            "SC-2",
            "the runbook states that the session writes the goal document a run reads from that ticket",
        ),
    ), "T453: successCriteria is " + repr(goal.successCriteria)


def test_the_planner_dispatch_over_the_derived_goal_document_exits_zero(run, tmp_path):
    """atelier goal T454: the planner dispatch over the derived goal document exits zero"""
    goal_text = fixture("entry-goal.md")
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "entry-goal.md"),
        ],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T454: plan-dispatch exited " + str(result.code) + ": " + str(result)
    dispatch = json.loads(result.out)
    assert set(dispatch) == {"agent", "goalSha256", "task"}, (
        "T454: the dispatch carries the keys " + repr(sorted(dispatch))
    )
    assert dispatch["goalSha256"] == hashlib.sha256(goal_text.encode("utf-8")).hexdigest(), (
        "T454: the dispatch binds the goal hash " + repr(dispatch["goalSha256"])
    )
    task = dispatch["task"]
    for identifier, observation in (
        ("SC-1", "the runbook states that the entry of a run is a ticket any person names"),
        (
            "SC-2",
            "the runbook states that the session writes the goal document a run reads from that ticket",
        ),
    ):
        line = "- " + identifier + ": " + observation
        assert line in task, "T454: the task drops the criterion line " + repr(line)


GUIDE_OPENING_NEEDLES = (
    "the entry ticket a person names",
    "the goal document the run writes from it in stage 0",
)
GUIDE_FLOW_NODE_NEEDLES = (
    "goal.md",
    "written by the run in stage 0 from the entry ticket",
)
GUIDE_RETIRED_GOAL_SENTENCES = (
    "the goal document the session writes from it",
    "written by the session from the entry ticket",
)


def guide_opening_problems(opening, flow_node):
    """One line per way the guide's opening paragraph or flow node misses the run-written goal document."""
    problems = []
    for needle in GUIDE_OPENING_NEEDLES:
        if needle not in opening:
            problems.append("the guide opening misses " + repr(needle))
    for needle in GUIDE_FLOW_NODE_NEEDLES:
        if needle not in flow_node:
            problems.append("the guide flow node misses " + repr(needle))
    for retired in GUIDE_RETIRED_GOAL_SENTENCES:
        if retired in opening or retired in flow_node:
            problems.append("the guide still states " + repr(retired))
    if "a person wrote" in opening:
        problems.append("the guide opening still states 'a person wrote'")
    return problems


def test_the_guide_opens_on_the_entry_ticket_and_the_goal_document_the_run_writes_in_stage_0():
    """atelier goal T458: the guide opens on the entry ticket a person names and the goal document the run writes in stage 0"""
    guide = (SCRIPTS.parent / "README.md").read_text(encoding="utf-8")
    paragraph = next(
        (part for part in guide.split("\n\n") if part.strip().startswith("The runbook")), ""
    )
    opening = " ".join(paragraph.split())
    flow_node = next((line for line in guide.split("\n") if "G([" in line), "")
    problems = guide_opening_problems(opening, flow_node)
    assert not problems, "\n".join("T458: " + problem for problem in problems)

    mutants = (
        (
            "the session restored as the writer of the goal document",
            opening.replace(
                "the goal document the run writes from it in stage 0",
                "the goal document the session writes from it",
            ),
            flow_node,
        ),
        (
            "the run dropped from the flow node",
            opening,
            flow_node.replace(
                "written by the run in stage 0 from the entry ticket", "the entry ticket"
            ),
        ),
        (
            "a person as the author of the goal document",
            opening.replace(
                "the goal document the run writes from it in stage 0",
                "the goal document a person wrote",
            ),
            flow_node,
        ),
    )
    for label, mutated_opening, mutated_flow in mutants:
        assert (mutated_opening, mutated_flow) != (opening, flow_node), (
            "T458: the mutant " + label + " changes nothing"
        )
        assert guide_opening_problems(mutated_opening, mutated_flow), (
            "T458: the check stays green with " + label
        )


SEQUENCE = SCRIPTS.parent / "references" / "sequence.md"
STAGE_ZERO = "### 0. The goal document"
STAGE_ZERO_PRECONDITIONS = "### 1. Preconditions"
STAGE_ZERO_NEEDLES = (
    (
        "the one analyst dispatch over the ticket text and the declared repositories",
        "one `analyst` dispatch over the ticket text and the declared repositories",
    ),
    ("the Verified row label", "`Verified`"),
    ("the Inferred row label", "`Inferred`"),
    ("the Unverified row label", "`Unverified`"),
    ("the path:line evidence of a row", "its `path:line` evidence"),
    (
        "the two documents derived from that one report",
        "derives `goal.md` and `decisions.md` from that one report",
    ),
)


def flat_document(text):
    """The text with its runs of whitespace collapsed into one space."""
    return " ".join(text.split())


def stage_zero(text):
    """The stage 0 section of the sequence, whitespace collapsed, or nothing when it has no such section."""
    at = text.find(STAGE_ZERO)
    if at < 0:
        return ""
    after = text.find(STAGE_ZERO_PRECONDITIONS, at)
    return flat_document(text[at:after if after >= 0 else len(text)])


def stage_zero_problems(text):
    """One line per way stage 0 of the sequence misses the analyst dispatch, its labelled rows and the derived documents."""
    if STAGE_ZERO not in text:
        return ["the sequence carries no " + repr(STAGE_ZERO) + " section"]
    problems = []
    if text.index(STAGE_ZERO) > text.index(STAGE_ZERO_PRECONDITIONS):
        problems.append("the stage 0 section stands after " + repr(STAGE_ZERO_PRECONDITIONS))
    body = stage_zero(text)
    problems += [
        "stage 0 misses " + what + ": " + repr(needle)
        for what, needle in STAGE_ZERO_NEEDLES
        if needle not in body
    ]
    return problems


def test_the_sequence_publishes_stage_zero_before_the_preconditions_with_one_analyst_and_its_labelled_rows():
    """atelier goal T3: the sequence publishes stage 0 before the preconditions with one analyst over the ticket text and the declared repositories"""
    text = SEQUENCE.read_text(encoding="utf-8")
    problems = stage_zero_problems(text)
    assert not problems, "\n".join("T3: " + problem for problem in problems)

    moved = text.replace(STAGE_ZERO + "\n", "").replace(
        STAGE_ZERO_PRECONDITIONS,
        STAGE_ZERO_PRECONDITIONS + "\n" + STAGE_ZERO,
    )
    mutants = (
        ("the stage 0 section placed after the preconditions", moved),
        (
            "the declared repositories dropped from the analyst dispatch",
            text.replace(
                "one `analyst` dispatch over the ticket text and the declared repositories",
                "one `analyst` dispatch over the ticket text",
            ),
        ),
        (
            "the Inferred row label removed",
            text.replace("`Verified`, `Inferred` or `Unverified`", "`Verified` or `Unverified`"),
        ),
        (
            "the path:line evidence removed",
            text.replace("its `path:line` evidence", "its evidence"),
        ),
        (
            "the decisions document dropped from the derivation",
            text.replace(
                "derives `goal.md` and `decisions.md` from that one report",
                "derives `goal.md` from that one report",
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T3: the mutant " + label + " changes nothing"
        assert stage_zero_problems(mutated), "T3: the check stays green with " + label


STAGE_ZERO_CLOSING_NEEDLES = (
    ("no second analyst dispatch in stage 0", "stage 0 dispatches no second `analyst`"),
    ("no user approval", "asks no user approval"),
    (
        "the Unverified row with the option the goal fixes",
        "an `Unverified` row of the report lands in the `Unverified` list of `goal.md` "
        "with the option the goal fixes",
    ),
    (
        "the G plan-dispatch validator",
        "`G plan-dispatch --goal FILE` validates the goal document",
    ),
    ("the refusal of a goal defect", "refusing a defect with `GOAL_INVALID`"),
)


def stage_zero_closing_problems(text):
    """One line per closing rule stage 0 of the sequence fails to publish: one report, no approval, the fixed option and the validator."""
    if STAGE_ZERO not in text:
        return ["the sequence carries no " + repr(STAGE_ZERO) + " section"]
    body = stage_zero(text)
    return [
        "stage 0 misses " + what + ": " + repr(needle)
        for what, needle in STAGE_ZERO_CLOSING_NEEDLES
        if needle not in body
    ]


def test_stage_zero_closes_on_one_report_no_user_approval_the_fixed_unverified_option_and_the_validator():
    """atelier goal T4: stage 0 closes on no second analyst dispatch, no user approval, the fixed option of an Unverified row and the G plan-dispatch validator"""
    text = SEQUENCE.read_text(encoding="utf-8")
    problems = stage_zero_closing_problems(text)
    assert not problems, "\n".join("T4: " + problem for problem in problems)

    mutants = (
        (
            "a second analyst dispatch restored",
            text.replace("dispatches no second `analyst`", "dispatches a second `analyst`"),
        ),
        (
            "the user approval restored",
            text.replace("asks no user approval", "asks the user to approve the goal"),
        ),
        (
            "the option of the Unverified row left open",
            text.replace(
                "with the option the goal fixes", "with the option the report leaves open"
            ),
        ),
        (
            "the validator command removed",
            text.replace(
                "`G plan-dispatch --goal FILE` validates the goal document",
                "`G plan-validate` validates a plan document",
            ),
        ),
        (
            "the refusal of a defect removed",
            text.replace("refusing a defect with `GOAL_INVALID`", "and a defect stops the run"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T4: the mutant " + label + " changes nothing"
        assert stage_zero_closing_problems(mutated), "T4: the check stays green with " + label


GOAL_PROSE_SHAPE_NEEDLES = (
    ("the heading of the goal prose", "`# Goal`"),
    ("the one-sentence goal line", "`Goal: <one sentence>`"),
    ("the original prompt line", "`Original prompt: <the ticket text>`"),
    ("the Decisions list", "`Decisions:`"),
    ("the Assumptions list", "`Assumptions:`"),
    ("the Unverified list", "`Unverified:`"),
    ("the empty-list marker", "each list `- none` when empty"),
)


def goal_prose_shape_problems(text):
    """One line per way stage 0 of the sequence misses the shape of the goal.md prose."""
    if STAGE_ZERO not in text:
        return ["the sequence carries no " + repr(STAGE_ZERO) + " section"]
    body = stage_zero(text)
    return [
        "stage 0 misses " + what + ": " + repr(needle)
        for what, needle in GOAL_PROSE_SHAPE_NEEDLES
        if needle not in body
    ]


def test_the_sequence_publishes_the_shape_of_the_goal_document_prose():
    """atelier goal T5: the sequence publishes the shape of the goal.md prose"""
    text = SEQUENCE.read_text(encoding="utf-8")
    problems = goal_prose_shape_problems(text)
    assert not problems, "\n".join("T5: " + problem for problem in problems)

    mutants = (
        (
            "the heading of the goal prose removed",
            text.replace("the heading `# Goal`", "the heading `# Objective`"),
        ),
        (
            "the one-sentence goal line removed",
            text.replace("`Goal: <one sentence>`", "`Goal: <summary>`"),
        ),
        (
            "the original prompt line removed",
            text.replace("`Original prompt: <the ticket text>`", "`Prompt: <the ticket text>`"),
        ),
        (
            "the Decisions list removed",
            text.replace("`Decisions:`", "`Settled:`"),
        ),
        (
            "the Assumptions list removed",
            text.replace("`Assumptions:`", "`Notes:`"),
        ),
        (
            "the Unverified list removed",
            text.replace("`Unverified:`", "`Open:`"),
        ),
        (
            "the empty-list marker removed",
            text.replace("each list `- none` when empty", "each list may stand empty"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T5: the mutant " + label + " changes nothing"
        assert goal_prose_shape_problems(mutated), "T5: the check stays green with " + label


DECISIONS_ROW_NEEDLES = (
    (
        "the decision row of the goal.md Decisions list",
        "the `Decisions:` list of `goal.md` names each decision as `- D<n>: <decision>`",
    ),
    (
        "the one-line row of decisions.md",
        "`- D<n>: <decision>; rejected: <alternative>; reason: <reason>`",
    ),
    ("the shared D<n> identifiers", "with the same `D<n>` identifiers in both"),
)


def decisions_row_problems(text):
    """One line per way stage 0 of the sequence misses the decisions.md row and the identifiers it shares with goal.md."""
    if STAGE_ZERO not in text:
        return ["the sequence carries no " + repr(STAGE_ZERO) + " section"]
    body = stage_zero(text)
    return [
        "stage 0 misses " + what + ": " + repr(needle)
        for what, needle in DECISIONS_ROW_NEEDLES
        if needle not in body
    ]


def test_the_sequence_publishes_the_decisions_row_with_the_same_identifier():
    """atelier goal T6: the sequence publishes the decisions.md row with the same D<n> identifiers"""
    text = SEQUENCE.read_text(encoding="utf-8")
    problems = decisions_row_problems(text)
    assert not problems, "\n".join("T6: " + problem for problem in problems)

    mutants = (
        (
            "the rejected alternative dropped from the decisions.md row",
            text.replace(
                "`- D<n>: <decision>; rejected: <alternative>; reason: <reason>`",
                "`- D<n>: <decision>; reason: <reason>`",
            ),
        ),
        (
            "the reason dropped from the decisions.md row",
            text.replace(
                "`- D<n>: <decision>; rejected: <alternative>; reason: <reason>`",
                "`- D<n>: <decision>; rejected: <alternative>`",
            ),
        ),
        (
            "the D<n> identifier dropped from the goal.md decision row",
            text.replace(
                "names each decision as `- D<n>: <decision>`",
                "names each decision",
            ),
        ),
        (
            "the identifiers left unrelated between the two documents",
            text.replace(
                "with the same `D<n>` identifiers in both",
                "with their own `D<n>` identifiers in each document",
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T6: the mutant " + label + " changes nothing"
        assert decisions_row_problems(mutated), "T6: the check stays green with " + label


def test_the_planner_dispatch_names_the_final_check_pair_when_the_goal_declares_it(run, tmp_path):
    """atelier goal T518: the planner dispatch names the final check pair when the goal declares it"""
    base = str(tmp_path)
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "finalCheck": {"argv": ["python3", "-m", "pytest", "tests/final", "-q"], "cwd": ".", "timeoutMs": 2000},
        "finalChecks": {
            "repo-a": {"argv": ["python3", "-m", "pytest", "tests/a", "-q"], "cwd": ".", "timeoutMs": 3000}
        },
        "successCriteria": [{"id": "SC-1", "observation": "one final check per repository"}],
    }
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "w", encoding="utf-8") as handle:
        handle.write(
            "# Goal: one final check per repository\n"
            "\n"
            "The dispatch of a goal names the final checks the goal declares.\n"
            "\n"
            "```atelier-goal\n" + json.dumps(block, indent=2) + "\n```\n"
        )
    result = run(
        [sys.executable, str(GOAL), "plan-dispatch", "--goal", goal_path],
        cwd=base,
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 0, "T518: plan-dispatch exited " + str(result.code) + ": " + str(result)
    lines = json.loads(result.out)["task"].split("\n")
    assert "finalCheck: python3 -m pytest tests/final -q (cwd ., timeoutMs 2000)" in lines, (
        "T518: the task drops the universal final check: " + repr(lines)
    )
    assert "finalChecks: repo-a python3 -m pytest tests/a -q (cwd ., timeoutMs 3000)" in lines, (
        "T518: the task drops the final check of repo-a: " + repr(lines)
    )


def test_the_plan_heading_rules_and_projection_refusal_keep_their_messages(run, tmp_path):
    """atelier goal T1: validate_plan and `G plan-validate` keep their exact refusal messages and every accepted Contracts marker form"""
    kernel = script("atelier_kernel")
    accepted = kernel.validate_plan(contract_plan())
    assert isinstance(accepted, kernel.Pass), (
        "T1: the contract plan gave " + repr(accepted)
    )
    for marker in ("**Contracts**", "- **Contracts**"):
        advertised = kernel.validate_plan(
            contract_plan().replace("## Contracts (signatures only, no bodies)", marker)
        )
        assert isinstance(advertised, kernel.Pass), (
            "T1: the contract plan whose only Contracts marker is "
            + marker
            + " gave "
            + repr(advertised)
        )
    without_contracts = kernel.validate_plan(contract_plan(contracts=False))
    assert isinstance(without_contracts, kernel.Failure), (
        "T1: the plan without a Contracts marker gave " + repr(without_contracts)
    )
    assert without_contracts.code == "TICKET_INVALID", (
        "T1: the plan without a Contracts marker carries " + repr(without_contracts.code)
    )
    assert without_contracts.detail == "the plan carries no Contracts block", (
        "T1: the plan without a Contracts marker reasons " + repr(without_contracts.detail)
    )
    without_technical = kernel.validate_plan(contract_plan().replace("## TECHNICAL\n", ""))
    assert isinstance(without_technical, kernel.Failure), (
        "T1: the plan without ## TECHNICAL gave " + repr(without_technical)
    )
    assert without_technical.code == "TICKET_INVALID", (
        "T1: the plan without ## TECHNICAL carries " + repr(without_technical.code)
    )
    assert without_technical.detail == "the plan carries no ## TECHNICAL heading", (
        "T1: the plan without ## TECHNICAL reasons " + repr(without_technical.detail)
    )
    plan_path = tmp_path / "plan-without-projection-headings.md"
    plan_path.write_text(
        contract_plan()
        .replace("### Chosen approach\n", "")
        .replace("### Decisions\n", ""),
        encoding="utf-8",
    )
    result = run(
        [sys.executable, str(GOAL), "plan-validate", "--plan", str(plan_path)],
        cwd=str(tmp_path),
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T1: plan-validate exited " + str(result.code) + ": " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T1: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "TICKET_INVALID", (
        "T1: the refusal code is " + repr(error.get("code"))
    )
    assert error.get("detail") == (
        "the plan carries no Chosen approach heading; the plan carries no Decisions heading"
    ), "T1: the refusal detail is " + repr(error.get("detail"))
