"""Cases for the workflow transitions of pablo-atelier."""

import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import typing

import pytest
from atelier.helpers import (
    FIXTURES,
    SCRIPTS,
    declared_paths,
    git,
    script,
    stage_certificates,
    staged_plan,
)

pytestmark = pytest.mark.in_process

MACHINE = SCRIPTS / "atelier_machine.py"
machine = script("atelier_machine")
pr_body = script("atelier_pr_body")

DECISION_NAMES = (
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
    "ATELIER_DECISION_THRESHOLD_REFACTOR",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)


def git_raw(directory, *args):
    """Run one git command in `directory` and return its stdout as written."""
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout


def write_json(path, document):
    """Write one JSON document with the indentation the cases write a request with."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_json(path):
    """Read one JSON document of a case."""
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def read_bytes(path):
    """Return the bytes one file holds."""
    with open(path, "rb") as handle:
        return handle.read()


def document_of(run_dir):
    """Return the run document of one run directory."""
    return read_json(os.path.join(run_dir, "run.json"))


def revision_of(run_dir):
    """Return the revision the run document of one run directory is at."""
    return document_of(run_dir)["revision"]


def call(run, run_dir, *args, certify=True):
    """Run one atelier_machine command and return its exit code and the two streams it wrote."""
    if certify and args[:1] == ("step-close",):
        stage_certificates(run_dir)
    result = run(
        [sys.executable, str(MACHINE), str(run_dir), *args],
        env=dict({name: None for name in DECISION_NAMES}, PYTHONPATH=str(SCRIPTS)),
    )
    return result.code, result.out, result.err


def change(run, run_dir, command, *args, request_id, certify=True):
    """Run one mutation of a run at the revision its document holds."""
    return call(
        run,
        run_dir,
        command,
        *args,
        "--request-id",
        request_id,
        "--expected-revision",
        str(revision_of(run_dir)),
        certify=certify,
    )


def goal_bytes(
    area,
    check_argv,
    forbidden=(),
    checks=None,
    criteria=None,
    timeout=30000,
    final_check_argv=None,
    final_check_timeout=None,
    final_checks=None,
):
    """The bytes of the goal document a workflow case admits its run against.

    A check vector of None declares no universal check, so the goal names one row per
    repository in `checks`; `criteria` are the observations of the success criteria and
    `timeout` the limit every check row of the goal carries. `final_check_argv` and
    `final_checks` declare the final check pair the same way, and `final_check_timeout`
    is the limit the universal final check carries instead of `timeout`.
    """
    block = {
        "areaScope": list(area),
        "forbiddenPaths": list(forbidden),
    }
    if check_argv is not None:
        block["check"] = {"argv": list(check_argv), "cwd": ".", "timeoutMs": timeout}
    if checks is not None:
        block["checks"] = {
            name: {"argv": list(argv), "cwd": ".", "timeoutMs": timeout}
            for name, argv in checks.items()
        }
    if final_check_argv is not None:
        block["finalCheck"] = {
            "argv": list(final_check_argv),
            "cwd": ".",
            "timeoutMs": timeout if final_check_timeout is None else final_check_timeout,
        }
    if final_checks is not None:
        block["finalChecks"] = {
            name: {"argv": list(argv), "cwd": ".", "timeoutMs": timeout}
            for name, argv in final_checks.items()
        }
    block["successCriteria"] = [
        {"id": "SC-" + str(number), "observation": observation}
        for number, observation in enumerate(
            criteria or ("the step loop opens every sealed step of the plan in order",), start=1
        )
    ]
    return (
        "# Goal: the workflow transitions of one plan\n"
        "\n"
        "A workflow case admits its run against the goal this document declares.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    ).encode("utf-8")


def intent_step(number, allowed, context=(), repo="repo"):
    """One step of a run request: the repository and the two path lists its plan line is approved with."""
    return {"repo": repo, "allowedPaths": list(allowed), "contextPaths": list(context)}


def plan_step_line(
    number,
    seam="S6 workflow-transitions",
    action="close the workflow transitions",
    dispatch=None,
    where="src/example.py",
    covers="M1",
    depends="none",
    tests="T31",
    verify="python3 -m pytest tests/atelier/test_workflow.py -q",
    fragment=None,
    agent=None,
):
    """Return one line of an atelier-steps block, with the grammar's separators."""
    return (
        str(number)
        + ". "
        + action
        + ("" if dispatch is None else " (" + dispatch + ")")
        + " \u2014 where: "
        + where
        + " \u2014 covers: "
        + covers
        + " \u2014 depends on: "
        + depends
        + " \u2014 seam: "
        + seam
        + " \u2014 tests: "
        + tests
        + ("" if fragment is None else " \u2014 fragment: " + fragment)
        + ("" if agent is None else " \u2014 agent: " + agent)
        + " \u2192 verify: "
        + verify
    )


def plan_test_rows(*lines):
    """The test rows of the test ids the given step lines name."""
    ids = []
    for line in lines:
        if " \u2014 tests: " not in line or " \u2192" not in line:
            continue
        tests = line.split(" \u2014 tests: ", 1)[1].split(" \u2014 ", 1)[0].split(" \u2192", 1)[0]
        if tests == "none":
            continue
        for test_id in tests.split(","):
            if test_id not in ids:
                ids.append(test_id)
    return tuple(
        "| " + test_id + " | S6 workflow-transitions | a step names its test line | input -> expected | boundary | C |"
        for test_id in ids
    )


def approved_plan(*lines):
    """The bytes of a plan document that declares the given step lines in its atelier-steps block."""
    parts = [
        "# Approved plan",
        "",
        "The steps the approved plan declares sit in the fenced block below.",
        "",
        "## PLAN",
        "",
        "## TECHNICAL",
        "",
        "### Chosen approach",
        "",
        "The change follows the steps the plan sealed.",
        "",
        "### Decisions",
        "",
        "- D1: the plan keeps its steps closed.",
        "",
        "### Contracts (signatures only, no bodies)",
        "",
        "## Test plan (lines verbatim)",
        "",
        *plan_test_rows(*lines),
        "",
        "```atelier-steps",
        *lines,
        "```",
        "",
    ]
    return "\n".join(parts).encode("utf-8")


def plan_request(plan_sha256, goal_sha256, head, steps, questions, run_id):
    """The run request the workflow cases seal: one approved plan bound to one goal, its steps and one workspace."""
    return {
        "schemaVersion": 4,
        "runId": run_id,
        "approvedPlan": {"sha256": plan_sha256, "goalSha256": goal_sha256},
        "steps": [dict(step) for step in steps],
        "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
        "planQuestions": list(questions),
        "operations": [],
    }


def step_dependence(number, depends):
    """The `depends on` field one step of a fixture plan declares: the chain before it, or the given one."""
    if depends is None:
        return "none" if number == 1 else str(number - 1)
    return depends[number - 1]


def step_dispatches(plan_bytes):
    """The dispatch of every step one approved plan declares, in the order it declares them."""
    inside = plan_bytes.decode("utf-8").split("```atelier-steps\n", 1)[1]
    return [line for line in inside.split("```", 1)[0].split("\n") if line != ""]


def open_plan(
    run,
    base,
    check_argv,
    area,
    questions,
    steps,
    depends=None,
    forbidden=(),
    seam="S6 workflow-transitions",
    tests="T31",
    fragment=None,
    agent=None,
    seeded=(),
    final_check_argv=None,
    final_check_timeout=None,
    final_checks=None,
):
    """A repository on its run branch, its approved plan of N steps, one allowed-path tuple each, the dependency of every step, its goal and the coverage that opens it."""
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    for path in seeded:
        os.makedirs(os.path.join(repo, os.path.dirname(path)), exist_ok=True)
        with open(os.path.join(repo, path), "w", encoding="utf-8") as handle:
            handle.write("the fragment of the base commit\n")
    git(repo, "add", "notes.txt", *seeded)
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = approved_plan(
        *[
            plan_step_line(
                number,
                depends=step_dependence(number, depends),
                where=", ".join(allowed),
                seam=seam,
                tests=tests,
                fragment=fragment,
                agent=agent,
            )
            for number, allowed in enumerate(steps, start=1)
        ]
    )
    goal = goal_bytes(
        area,
        check_argv,
        forbidden,
        final_check_argv=final_check_argv,
        final_check_timeout=final_check_timeout,
        final_checks=final_checks,
    )
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    sealed = [
        intent_step(number, allowed) for number, allowed in enumerate(steps, start=1)
    ]
    manifest = plan_request(
        hashlib.sha256(plan).hexdigest(),
        hashlib.sha256(goal).hexdigest(),
        head,
        sealed,
        questions,
        "run-workflow",
    )
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    status, output, error = call(
        run,
        run_dir,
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
    assert status == 0, (
        "the fixture run could not be opened: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    ctx = {
        "base": base,
        "repo": repo,
        "run": run_dir,
        "head": head,
        "request": manifest,
        "plan": staged_plan(run_dir, plan),
        "steps": sealed,
        "goalSha256": hashlib.sha256(goal).hexdigest(),
        "dispatch": derived_dispatch(plan),
        "dispatches": step_dispatches(plan),
    }
    coverage_of(run, ctx)
    return ctx


def derived_dispatch(plan_bytes):
    """The dispatch one approved plan declares: its first step line, as the plan writes it."""
    inside = plan_bytes.decode("utf-8").split("```atelier-steps\n", 1)[1]
    return inside.split("\n", 1)[0]


def coverage_of(run, ctx, request_id="C-1"):
    """Answer the coverage question of a run with the allow the seat signed, so execution may open."""
    status, output, error = change(
        run,
        ctx["run"],
        "coverage-decide",
        "--pass",
        "1",
        "--response-file",
        str(FIXTURES / "coverage-response-allow.json"),
        request_id=request_id,
    )
    assert status == 0, (
        "the coverage of the run does not open: coverage-decide exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    return json.loads(output)


def open_run(run, base, check_argv=("python3", "-V"), allowed=("src",), area=("src",), questions=()):
    """A repository on its run branch, its approved one-step plan, its goal and the coverage that opens it."""
    return open_plan(run, base, check_argv, area, questions, [tuple(allowed)])


def repository_at(base, name, branch):
    """One repository the run declares: its directory on its own branch and the base head it carries."""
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


def open_pair(run, base, check_argv, area=("src",), allowed=("src",)):
    """Two repositories on their run branches, an approved one-step plan and the coverage that opens the run."""
    repo_a, head_a = repository_at(base, "repo-a", "run-a")
    repo_b, head_b = repository_at(base, "repo-b", "run-b")
    plan = approved_plan(
        plan_step_line(
            1,
            action="run the baseline in every declared repository",
            covers="R4",
            where=", ".join(allowed),
            tests="T10",
        )
    )
    goal = goal_bytes(area, check_argv)
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    manifest = plan_request(
        hashlib.sha256(plan).hexdigest(),
        hashlib.sha256(goal).hexdigest(),
        head_a,
        [intent_step(1, allowed, repo="repo-a")],
        (),
        "run-workflow",
    )
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": head_a},
        {"repo": "repo-b", "branch": "run-b", "baseCommit": head_b},
    ]
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    status, output, error = call(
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
        staged_plan(run_dir, plan),
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 0, (
        "the pair run could not be opened: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    ctx = {
        "base": base,
        "run": run_dir,
        "repos": {"repo-a": repo_a, "repo-b": repo_b},
        "heads": {"repo-a": head_a, "repo-b": head_b},
    }
    coverage_of(run, ctx)
    return ctx


def open_repository_plan(
    run,
    base,
    check_argv,
    steps,
    area=("src",),
    depends=None,
    checks=None,
    operations=(),
    covers=None,
    criteria=None,
    check_timeout=30000,
    final_checks=None,
):
    """Two repositories on their run branches, an approved step per declared repository and paths, the dependency of every step, the check of every repository, its final checks, the operations the request approves and the coverage that opens the run."""
    repos = {}
    heads = {}
    for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b")):
        repos[name], heads[name] = repository_at(base, name, branch)
    plan = approved_plan(
        *[
            plan_step_line(
                number,
                action="open a step of its own repository",
                where=", ".join(paths),
                covers="R3" if covers is None else covers[number - 1],
                depends="none" if depends is None else depends[number - 1],
                tests="T12",
            )
            for number, (_, paths) in enumerate(steps, start=1)
        ]
    )
    goal = goal_bytes(
        area,
        check_argv,
        checks=checks,
        criteria=criteria,
        timeout=check_timeout,
        final_checks=final_checks,
    )
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    manifest = plan_request(
        hashlib.sha256(plan).hexdigest(),
        hashlib.sha256(goal).hexdigest(),
        heads["repo-a"],
        [
            intent_step(number, paths, repo=name)
            for number, (name, paths) in enumerate(steps, start=1)
        ],
        (),
        "run-workflow",
    )
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": heads["repo-a"]},
        {"repo": "repo-b", "branch": "run-b", "baseCommit": heads["repo-b"]},
    ]
    manifest["operations"] = [dict(operation) for operation in operations]
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    status, output, error = call(
        run,
        run_dir,
        "init",
        "--repo",
        repos["repo-a"],
        "--repo",
        repos["repo-b"],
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
    assert status == 0, (
        "the repository plan could not be opened: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    ctx = {"base": base, "run": run_dir, "repos": repos, "heads": heads}
    coverage_of(run, ctx)
    return ctx


def baseline_of(run, ctx, request_id="B-1"):
    """Measure the approved check of an initialized run."""
    return change(run, ctx["run"], "baseline", request_id=request_id)


def commit_attempt(run, ctx, operation_id):
    """Close the open attempt: seal its reports, measure its guard and commit it."""
    status, output, error = change(run, ctx["run"], "step-close", request_id=operation_id)
    assert status == 0, "step-close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    return git(ctx["repo"], "rev-parse", "HEAD")


def refuse_commit(repo, blocked=True):
    """Make every commit of one repository fail, or give the repository its commits back."""
    hook = os.path.join(repo, ".git", "hooks", "pre-commit")
    if not blocked:
        os.remove(hook)
        return hook
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook, 0o755)
    return hook


def staged_report(ctx, step=1, name="workflow-report-done.md"):
    """Write one report fixture at the path the opening transition staged, and return it."""
    path = staging_path(ctx, "step-" + str(step), "report.md")
    with open(path, "wb") as handle:
        handle.write(read_bytes(str(FIXTURES / name)))
    return path


def staging_path(ctx, *parts):
    """The path the staging directory of one run reserves for an artifact."""
    return os.path.join(ctx["run"], "staging", *parts)


def staged_copy(ctx, source, *parts):
    """Copy one document where the staging directory of a run reserves it, and return the path."""
    path = staging_path(ctx, *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copyfile(source, path)
    return path


def staged_json(ctx, document, *parts):
    """Write one JSON document where the staging directory of a run reserves it, and return the path."""
    path = staging_path(ctx, *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, document)
    return path


def repair_plan_bytes(steps=1, dispatch="mode: tdd", paths=None):
    """The repair plan of a case: the fixture for one tdd step on the fixture's paths, a generated block for the rest."""
    declared = list(paths or [("src",)] * steps)
    if steps == 1 and dispatch == "mode: tdd" and declared == [("src",)]:
        return read_bytes(str(FIXTURES / "workflow-repair-plan.md"))
    return approved_plan(
        *[
            plan_step_line(
                number,
                action="raise the finding the review reported",
                dispatch=dispatch,
                covers="M" + str(number),
                where=", ".join(allowed),
            )
            for number, allowed in enumerate(declared, start=1)
        ]
    )


def staged_repair_plan(ctx, steps=1, dispatch="mode: tdd", paths=None):
    """Write the repair plan of a case where the repair cycle stages it, and return the path."""
    path = staging_path(ctx, "repair", "plan.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(repair_plan_bytes(steps, dispatch, paths))
    return path


def refactor_plan_bytes(dispatch="mode: refactor", paths=None):
    """The refactor plan of a case: the fixture for the refactor mode on the fixture's paths, a generated block otherwise."""
    declared = tuple(paths or (("src",),))
    if dispatch == "mode: refactor" and declared == (("src",),):
        return read_bytes(str(FIXTURES / "workflow-refactor-plan.md"))
    return approved_plan(
        *[
            plan_step_line(
                number,
                action="name the repeated base of the run once",
                dispatch=dispatch,
                covers="RF-" + str(number),
                tests="T286",
                where=", ".join(allowed),
            )
            for number, allowed in enumerate(declared, start=1)
        ]
    )


def staged_refactor_plan(ctx, dispatch="mode: refactor", paths=None):
    """Write the refactor plan of a case where the refactor stage stages it, and return the path."""
    path = staging_path(ctx, "refactor", "plan.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(refactor_plan_bytes(dispatch, paths))
    return path


def staged_fix_manifest(ctx, name="fix-manifest.json"):
    """Copy one fix manifest fixture where the direct fix stages it, and return the path."""
    return staged_copy(ctx, str(FIXTURES / name), "fix", "manifest.json")


def implementation(run, ctx, report="workflow-report-done.md", step=1):
    """Open and seal one step of the plan, pass the guards and commit it."""
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", str(step), request_id="I-1-" + str(step)
    )
    assert status == 0, "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    staged_report(ctx, step, report)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return " + str(step) + "\n")
    return commit_attempt(run, ctx, "WF-COMMIT-S" + str(step))


def review_work(ctx, round_number, items, head=None, base=None):
    """The work dir one code-review round leaves, from the real diff and one items fixture."""
    head = head or git(ctx["repo"], "rev-parse", "HEAD")
    base = base or ctx["head"]
    slug = "repo-" + base + ".." + head
    work = os.path.join(ctx["run"], "review", slug + "-r" + str(round_number) + ".work")
    os.makedirs(work, exist_ok=True)
    patch = git_raw(
        ctx["repo"], "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", base + ".." + head
    )
    with open(os.path.join(work, "diff.patch"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(patch)
    write_json(
        os.path.join(work, "items.json"),
        items if isinstance(items, dict) else read_json(str(FIXTURES / items)),
    )
    write_json(
        os.path.join(work, "manifest.json"),
        {
            "schema": "pablo-code-review/manifest/v1",
            "target": {"kind": "range", "text": base + ".." + head, "repo": "repo"},
            "slug": slug,
            "round": round_number,
            "head_sha": head,
            "worktree_head": head,
            "diff": "diff.patch",
            "files": [],
            "prior": [],
        },
    )
    return work


def confirming(items, rows):
    """The item list of a fixture with the confirmation rows a delta round answers with."""
    document = read_json(str(FIXTURES / items))
    document["confirmations"] = rows
    return document


def confirmation_row(finding, status="resolved", reason="the repair changed it"):
    """One confirmation row answering a finding the previous round left blocking."""
    return {
        "round": finding["round"],
        "id": finding["id"],
        "severity": finding["severity"],
        "location": finding["location"],
        "title": finding["title"],
        "status": status,
        "reason": reason,
    }


def review_ready(run, base, items="workflow-items-clean.json"):
    """A run whose first review is open at the committed implementation."""
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    ctx["commit"] = implementation(run, ctx)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, "review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    ctx["items"] = items
    return ctx


def committed_run(run, base):
    """A guarded run whose every sealed step is committed, ready for the refactor stage."""
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    ctx["commit"] = implementation(run, ctx)
    return ctx


def candidates_file(ctx, rows):
    """Write one candidate block of the refactor stage where the stage stages it and return it."""
    return staged_json(ctx, rows, "refactor", "candidates.json")


def status_document(run, ctx):
    """The document one print of `M status --json` reads back."""
    status, output, error = call(run, ctx["run"], "status", "--json")
    assert status == 0, "status exited " + str(status) + ": " + repr(output) + " " + repr(error)
    return json.loads(output)


def refactor_closed(run, ctx, request_id="F"):
    """Open the refactor stage of a guarded run and close it on an empty candidate block."""
    status, output, error = change(
        run, ctx["run"], "refactor-open", request_id=request_id + "-open"
    )
    assert status == 0, (
        "refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    block = candidates_file(ctx, [])
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        request_id=request_id + "-detect",
    )
    assert status == 0, (
        "refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )


def repair_manifest(
    run,
    ctx,
    allowed=("src",),
    dispatch="mode: tdd",
    number=1,
    resolved=None,
    numbers=None,
    declared=None,
):
    """A repair manifest of the shape the run request has, based on the head the repair starts from."""
    sealed_numbers = numbers or (number,)
    declarations = declared or [(allowed, ()) for _ in sealed_numbers]
    plan = repair_plan_bytes(
        len(sealed_numbers), dispatch, [tuple(paths) for paths, _ in declarations]
    )
    document = plan_request(
        hashlib.sha256(plan).hexdigest(),
        ctx["goalSha256"],
        git(ctx["repo"], "rev-parse", "HEAD"),
        [
            intent_step(sealed, paths, context=context)
            for sealed, (paths, context) in zip(sealed_numbers, declarations)
        ],
        (),
        "run-workflow",
    )
    if resolved is None:
        sealed = document_of(ctx["run"])["review"] or {}
        resolved = [
            {"round": finding["round"], "repo": finding["repo"], "id": finding["id"]}
            for finding in sealed.get("findings") or []
        ]
    document["resolvedFindings"] = resolved
    return staged_json(ctx, document, "repair", "manifest.json")


def repair_reports(ctx, count=1, name="workflow-report-done.md"):
    """A sealed reports dir holding exactly `count` copies of one S7 report."""
    directory = staging_path(ctx, "repair", "reports")
    os.makedirs(directory, exist_ok=True)
    for index in range(count):
        shutil.copyfile(
            str(FIXTURES / name), os.path.join(directory, "report-" + str(index) + ".md")
        )
    return directory


def repair_commit(run, ctx, base, round_number, allowed=("src",)):
    """Seal the open repair cycle, record its report, pass the guards and commit it."""
    manifest = repair_manifest(run, ctx, allowed=allowed)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, paths=[tuple(allowed)]),
        "--manifest",
        manifest,
        request_id="Q-" + str(round_number),
    )
    assert status == 0, "repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    repair_reports(ctx)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return " + str(10 + round_number) + "\n")
    return commit_attempt(run, ctx, "WF-COMMIT-R" + str(round_number))


def repair_cycle(run, ctx, base, round_number, allowed=("src",)):
    """One repair cycle: open, seal the plan, record the report, pass the guards and commit."""
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-" + str(round_number))
    assert status == 0, "repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    return repair_commit(run, ctx, base, round_number, allowed)


def two_step_plan_commits(run, base, label):
    """Open a two-step plan, pass its baseline and commit each step on its own path."""
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src/one.py",), ("src/two.py",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        label + ": the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    for step, name in ((1, "one.py"), (2, "two.py")):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(step), request_id="I-1-" + str(step)
        )
        assert status == 0, (
            label + ": step " + str(step) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, step)
        with open(os.path.join(ctx["repo"], "src", name), "w", encoding="utf-8") as handle:
            handle.write("def " + name[: -len(".py")] + "():\n    return " + str(step) + "\n")
        commit_attempt(run, ctx, "WF-COMMIT-S" + str(step))
    return ctx


def two_step_repair_sealed(run, ctx, base, label, declared):
    """One blocking round over the two committed steps and a repair manifest sealing both."""
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        label + ": review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        label + ": the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, label + ": repair-open exited " + str(status) + ": " + repr(output)
    manifest = repair_manifest(run, ctx, numbers=(1, 2), declared=declared)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[tuple(paths) for paths, _ in declared]),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 0, (
        label + ": repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    repair_reports(ctx, 2)


def test_the_implementation_is_dispatched_after_its_opening_transition_and_a_closed_report_replays(run, tmp_path):
    """atelier workflow T31: the implementation is dispatched after its opening transition and a closed report replays"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T31: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(ctx["run"])
    assert document["state"] == "baselined", "T31: the green baseline left " + repr(document["state"])
    assert (
        document["receipts"][-1]["outcome"] == "advanced" and document["receipts"][-1]["code"] is None
    ), "T31: the green baseline receipt is " + repr(document["receipts"][-1])

    # An initialization alone dispatches nothing: the opening transition comes first.
    alone = open_run(run, os.path.join(base, "alone"))
    status, output, error = change(
        run, alone["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 1, "T31: the dispatch before its transition exited " + str(status) + ": " + repr(output)
    assert (
        json.loads(output)["code"] == "INVALID_TRANSITION"
    ), "T31: the early dispatch carries " + repr(json.loads(output)["code"])
    alone_document = document_of(alone["run"])
    assert (
        alone_document["state"] == "initialized" and alone_document["attempts"]["implementation"] == 0
    ), "T31: the early dispatch left " + repr(alone_document["state"]) + " and " + repr(alone_document["attempts"])
    assert alone_document["attempt"] is None, "T31: the early dispatch sealed " + repr(alone_document["attempt"])

    # The opening transition prints the approved dispatch and seals its hash.
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, "T31: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert output.splitlines()[-1] == ctx["dispatch"], (
        "T31: implement-start printed " + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-open", "T31: the opening left " + repr(document["state"])
    assert document["attempts"] == {
        "implementation": 1,
        "repair": 0,
        "review": 0,
        "decision": 1,
    }, "T31: the opening moved the counters to " + repr(document["attempts"])
    attempt = document["attempt"]
    assert attempt["kind"] == "implementation" and attempt["number"] == 1, "T31: the attempt is " + repr(attempt)
    assert attempt["baseHead"] == ctx["head"], "T31: the attempt base is " + repr(attempt["baseHead"])
    assert attempt["dispatchSha256"] == hashlib.sha256(ctx["dispatch"].encode("utf-8")).hexdigest(), (
        "T31: the sealed dispatch hash is " + repr(attempt["dispatchSha256"])
    )
    assert attempt["seam"] == "S6 workflow-transitions", "T31: the sealed seam is " + repr(attempt["seam"])
    assert attempt["reportSha256s"] == [], "T31: the opening sealed " + repr(attempt["reportSha256s"])
    assert attempt["commitReceipt"] is None, "T31: the opening registered " + repr(attempt["commitReceipt"])
    assert document["receipts"][-1]["attemptRef"] == {"kind": "implementation", "attempt": 1}, (
        "T31: the opening receipt refers to " + repr(document["receipts"][-1]["attemptRef"])
    )

    # A report without its four sections seals nothing.
    staged_report(ctx, 1, "workflow-report-partial.md")
    status, output, error = change(run, ctx["run"], "step-close", request_id="I-2")
    assert status == 1, "T31: the partial report exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "TICKET_INVALID", (
        "T31: the partial report carries " + repr(receipt["code"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-open", "T31: the partial report left " + repr(document["state"])
    assert document["attempt"]["reportSha256s"] == [], "T31: the partial report sealed " + repr(document["attempt"])

    # The close seals the closed report of the step with the hash of its bytes.
    report_path = staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    opened = revision_of(ctx["run"])
    status, output, error = change(run, ctx["run"], "step-close", request_id="I-3")
    assert status == 0, "T31: the close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    sealed_receipts = json.loads(output)["receipts"]
    assert [receipt["requested"] for receipt in sealed_receipts] == [
        "implement-record",
        "guard",
        "commit",
    ], "T31: the close emitted " + repr([row.get("requested") for row in sealed_receipts])
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T31: the close left " + repr(document["state"])
    assert document["attempt"]["reportSha256s"] == [
        hashlib.sha256(read_bytes(report_path)).hexdigest()
    ], "T31: the sealed reports are " + repr(document["attempt"]["reportSha256s"])
    assert document["receipts"][-3:] == sealed_receipts, (
        "T31: the committed receipts are "
        + repr(document["receipts"][-3:])
        + " beside "
        + repr(sealed_receipts)
    )
    sealed_document = read_bytes(os.path.join(ctx["run"], "run.json"))
    settled = document["revision"]

    # The replay returns what was sealed and leaves the document byte for byte.
    status, output, error = call(
        run,
        ctx["run"],
        "step-close",
        "--request-id",
        "I-3",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, "T31: the close replay exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert json.loads(output)["receipts"] == sealed_receipts, (
        "T31: the close replay printed " + repr(output)
    )
    assert (
        read_bytes(os.path.join(ctx["run"], "run.json")) == sealed_document
    ), "T31: the close replay changed the document"
    status, output, error = call(
        run,
        ctx["run"],
        "implement-start",
        "--step",
        "1",
        "--request-id",
        "I-1",
        "--expected-revision",
        "2",
    )
    assert status == 0, "T31: the opening replay exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert output.splitlines()[-1] == ctx["dispatch"], (
        "T31: the opening replay printed " + repr(output)
    )
    assert (
        read_bytes(os.path.join(ctx["run"], "run.json")) == sealed_document
    ), "T31: the opening replay changed the document"
    document = document_of(ctx["run"])
    assert document["attempts"]["implementation"] == 1 and document["revision"] == settled, (
        "T31: the replays left " + repr(document["attempts"]) + " at revision " + repr(document["revision"])
    )


def test_a_failed_implementation_guard_stops_the_review_and_no_stored_allow_overrides_it(run, tmp_path):
    """atelier workflow T32: a failed implementation guard stops the review and no stored allow overrides it"""
    base = str(tmp_path)
    check_argv = ("python3", "-c", "import os, sys; sys.exit(1 if os.path.exists(\"src/red.txt\") else 0)")
    ctx = open_run(run, base, check_argv=check_argv)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T32: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T32: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    staged_report(ctx, 1)

    # A decision that allowed the operation is stored before the guard measures the attempt.
    stored_allow = {
        "kind": "commit",
        "status": "allowed",
        "decision": {"source": "response-file", "pass": 1, "labels": {"commit": "allow"}},
    }
    document = document_of(ctx["run"])
    document["pendingOperation"] = stored_allow
    write_json(os.path.join(ctx["run"], "run.json"), document)

    # A path outside the approved step wins, whatever the stored allow says.
    with open(os.path.join(ctx["repo"], "docs-outside.md"), "w", encoding="utf-8") as handle:
        handle.write("outside the approved step\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 1, "T32: the out-of-scope guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", "T32: the out-of-scope guard carries " + repr(receipt["code"])
    assert (
        receipt["paths"] == ["docs-outside.md"]
    ), "T32: the out-of-scope guard blames " + repr(receipt["paths"])
    assert receipt["guard"]["status"] == "failed", (
        "T32: the out-of-scope guard is " + repr(receipt["guard"])
    )
    assert any("docs-outside.md" in entry["detail"] for entry in receipt["guard"]["checks"]), (
        "T32: the guard receipt names no file: " + repr(receipt["guard"])
    )
    assert receipt["operation"] is None, "T32: the guard receipt carries " + repr(receipt["operation"])
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", (
        "T32: the failed guard left " + repr(document["state"])
    )
    assert document["review"] is None, "T32: the failed guard sealed a review: " + repr(document["review"])
    assert document["pendingOperation"] == stored_allow, (
        "T32: the failed guard changed the stored decision to " + repr(document["pendingOperation"])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], (
        "T32: the failed guard moved HEAD to " + repr(git(ctx["repo"], "rev-parse", "HEAD"))
    )

    # The review cannot open over a failed guard.
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 1, "T32: the review over a failed guard exited " + str(status) + ": " + repr(output)
    assert (
        json.loads(output)["code"] == "INVALID_TRANSITION"
    ), "T32: the review over a failed guard carries " + repr(json.loads(output)["code"])
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded" and document["review"] is None, (
        "T32: the review over a failed guard left " + repr(document["state"]) + " and " + repr(document["review"])
    )
    assert document["attempts"] == {"implementation": 1, "repair": 0, "review": 0, "decision": 1}, (
        "T32: the review over a failed guard moved the counters to " + repr(document["attempts"])
    )

    # A red check wins the same way, with the stored allow still in place.
    os.unlink(os.path.join(ctx["repo"], "docs-outside.md"))
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "red.txt"), "w", encoding="utf-8") as handle:
        handle.write("the approved check is red over this file\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-2")
    assert status == 1, "T32: the red check guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "CHECK_FAILED", "T32: the red check guard carries " + repr(receipt["code"])
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", (
        "T32: the red check guard left " + repr(document["state"])
    )
    assert document["pendingOperation"] == stored_allow and document["review"] is None, (
        "T32: the red check guard changed " + repr(document["pendingOperation"]) + " or " + repr(document["review"])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"] and os.path.exists(
        os.path.join(ctx["repo"], "notes.txt")
    ), "T32: the red check guard ran an operation: HEAD is " + repr(git(ctx["repo"], "rev-parse", "HEAD"))


def test_a_fresh_pass_review_without_a_blocking_severity_leaves_the_review_clean(run, tmp_path):
    """atelier workflow T33: a fresh PASS review without a blocking severity leaves the review clean"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T33: the opening left " + repr(document["state"])
    review = document["review"]
    assert review["head"] == ctx["commit"], "T33: the sealed head is " + repr(review["head"])
    assert review["objective"] == ctx["head"] + ".." + ctx["commit"], (
        "T33: the sealed objective is " + repr(review["objective"])
    )
    assert review["round"] == 1, "T33: the sealed round is " + repr(review["round"])
    assert review["outDir"] == os.path.join(os.path.realpath(ctx["run"]), "review"), (
        "T33: the sealed output directory is " + repr(review["outDir"])
    )
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T33: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)
    assert receipt["outcome"] == "advanced" and receipt["code"] is None, (
        "T33: the clean review receipt is " + repr(receipt)
    )
    assert receipt["guard"]["name"] == "review-gate" and receipt["guard"]["status"] == "passed", (
        "T33: the clean review guard is " + repr(receipt["guard"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", "T33: the clean review left " + repr(document["state"])
    assert document["review"]["verdict"] == "PASS", (
        "T33: the review verdict is " + repr(document["review"]["verdict"])
    )
    assert document["review"]["gate"] == "clean", "T33: the review gate is " + repr(document["review"]["gate"])
    assert document["review"]["workDir"] == os.path.realpath(work), (
        "T33: the sealed work dir is " + repr(document["review"]["workDir"])
    )
    assert document["review"]["itemsSha256"] == hashlib.sha256(
        read_bytes(os.path.join(work, "items.json"))
    ).hexdigest(), "T33: the sealed items hash is " + repr(document["review"]["itemsSha256"])
    assert document["review"]["counts"] == {
        name: 0 for name in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "GAP", "QUESTION", "FYI")
    }, "T33: the review counts are " + repr(document["review"]["counts"])
    assert document["attempts"] == {"implementation": 1, "repair": 0, "review": 1, "decision": 1}, (
        "T33: the clean review moved the counters to " + repr(document["attempts"])
    )
    assert document["verdict"] is None, "T33: the clean review closed the run as " + repr(document["verdict"])


def test_a_medium_item_blocks_even_though_the_review_verdict_is_pass(run, tmp_path):
    """atelier workflow T34: a MEDIUM item blocks even though the review verdict is PASS"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T34: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)
    assert receipt["code"] is None, "T34: the blocking review receipt carries " + repr(receipt["code"])
    assert (
        receipt["guard"]["status"] == "failed" and receipt["guard"]["name"] == "review-gate"
    ), "T34: the gate guard is " + repr(receipt["guard"])
    assert any(
        entry["name"] == "medium-count" and entry["status"] == "failed"
        for entry in receipt["guard"]["checks"]
    ), "T34: the gate names no MEDIUM count: " + repr(receipt["guard"])
    assert any(
        entry["name"] == "verdict" and entry["status"] == "passed"
        for entry in receipt["guard"]["checks"]
    ), "T34: the gate did not read the PASS verdict: " + repr(receipt["guard"])
    assert receipt["paths"] == ["src/example.py"], "T34: the blocking review blames " + repr(receipt["paths"])
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded", "T34: the blocking review left " + repr(document["state"])
    assert document["review"]["verdict"] == "PASS", (
        "T34: the recorded verdict is " + repr(document["review"]["verdict"])
    )
    assert document["review"]["gate"] == "blocked", (
        "T34: the recorded gate is " + repr(document["review"]["gate"])
    )
    assert document["review"]["counts"]["MEDIUM"] == 1, (
        "T34: the recorded counts are " + repr(document["review"]["counts"])
    )
    assert document["attempts"]["repair"] == 0, (
        "T34: the blocking review moved the repair counter to " + repr(document["attempts"]["repair"])
    )


def test_block_high_and_a_gating_agent_verdict_block_and_a_stale_head_or_target_is_refused(run, tmp_path):
    """atelier workflow T35: BLOCK, HIGH and a gating agent verdict block, and a stale head or target is refused"""
    base = str(tmp_path)
    for name in ("workflow-items-block.json", "workflow-items-high.json", "workflow-items-agent-gated.json"):
        ctx = review_ready(run, os.path.join(base, name), items=name)
        work = review_work(ctx, 1, name)
        status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
        assert status == 0, (
            "T35: " + name + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        document = document_of(ctx["run"])
        assert document["state"] == "review-recorded", (
            "T35: " + name + " left " + repr(document["state"])
        )
        assert document["review"]["gate"] == "blocked", (
            "T35: " + name + " recorded the gate " + repr(document["review"]["gate"])
        )

    gated = document_of(os.path.join(base, "workflow-items-agent-gated.json", "run"))
    assert gated["review"]["verdict"] == "PASS" and gated["review"]["gate"] == "blocked", (
        "T35: the gating agent left " + repr(gated["review"])
    )
    assert gated["receipts"][-1]["guard"]["status"] == "failed" and any(
        entry["name"] == "agent-verdicts" and entry["status"] == "failed"
        for entry in gated["receipts"][-1]["guard"]["checks"]
    ), "T35: the gating agent receipt is " + repr(gated["receipts"][-1]["guard"])

    # A manifest of another head is never clean.
    stale = review_ready(run, os.path.join(base, "stale-head"))
    work = review_work(stale, 1, stale["items"], head=stale["head"])
    status, output, error = change(run, stale["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 1, "T35: the stale head exited " + str(status) + ": " + repr(output)
    assert (
        json.loads(output)["code"] == "REVIEW_BLOCKED"
    ), "T35: the stale head carries " + repr(json.loads(output)["code"])
    document = document_of(stale["run"])
    assert document["state"] == "review-open" and document["review"]["verdict"] is None, (
        "T35: the stale head left " + repr(document["state"]) + " and " + repr(document["review"])
    )
    assert document["review"]["gate"] is None, (
        "T35: the stale head recorded the gate " + repr(document["review"]["gate"])
    )

    # A manifest of the sealed head and the sealed diff over another target is not the
    # sealed review either.
    foreign = review_ready(run, os.path.join(base, "stale-target"))
    work = review_work(foreign, 1, foreign["items"])
    sealed = document_of(foreign["run"])["review"]
    manifest = read_json(os.path.join(work, "manifest.json"))
    assert manifest["head_sha"] == sealed["head"], (
        "T35: the stale target fixture sealed the head " + repr(manifest["head_sha"])
    )
    assert manifest["target"]["text"] == sealed["objective"], (
        "T35: the stale target fixture sealed " + repr(manifest["target"]["text"])
    )
    manifest["target"]["text"] = "another-range.." + manifest["head_sha"]
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(run, foreign["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 1, "T35: the stale target exited " + str(status) + ": " + repr(output)
    assert (
        json.loads(output)["code"] == "REVIEW_BLOCKED"
    ), "T35: the stale target carries " + repr(json.loads(output)["code"])
    document = document_of(foreign["run"])
    assert document["state"] == "review-open" and document["review"]["gate"] is None, (
        "T35: the stale target left " + repr(document["state"]) + " and " + repr(document["review"])
    )

    # A manifest whose target is not a record is refused, not read.
    malformed = review_ready(run, os.path.join(base, "malformed-target"))
    work = review_work(malformed, 1, malformed["items"])
    manifest = read_json(os.path.join(work, "manifest.json"))
    manifest["target"] = manifest["target"]["text"]
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(run, malformed["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 1, "T35: the malformed target exited " + str(status) + ": " + repr(output)
    assert (
        json.loads(output)["code"] == "REVIEW_BLOCKED"
    ), "T35: the malformed target carries " + repr(json.loads(output)["code"])
    assert "Traceback" not in error, "T35: the malformed target raised " + repr(error)
    assert document_of(malformed["run"])["state"] == "review-open", (
        "T35: the malformed target left " + repr(document_of(malformed["run"])["state"])
    )

    # A fresh round whose real diff is the diff of the sealed range, and only the head it
    # names is another one: the head comparison alone has to refuse it.
    oldhead = review_ready(run, os.path.join(base, "old-head"), items="workflow-items-clean.json")
    work = review_work(oldhead, 1, oldhead["items"])
    sealed = document_of(oldhead["run"])["review"]
    manifest = read_json(os.path.join(work, "manifest.json"))
    assert manifest["head_sha"] == sealed["head"], (
        "T35: the old head fixture sealed the head " + repr(manifest["head_sha"])
    )
    manifest["head_sha"] = oldhead["head"]
    assert manifest["head_sha"] != sealed["head"], "T35: the old head names the sealed head"
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(run, oldhead["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 1, (
        "T35: the old head alone exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert (
        json.loads(output)["code"] == "REVIEW_BLOCKED"
    ), "T35: the old head alone carries " + repr(json.loads(output)["code"])
    document = document_of(oldhead["run"])
    assert document["state"] == "review-open" and document["review"]["gate"] is None, (
        "T35: the old head alone left " + repr(document["state"]) + " and " + repr(document["review"])
    )
    assert document["review"]["verdict"] is None and document["attempts"]["review"] == 1, (
        "T35: the old head alone recorded "
        + repr(document["review"]["verdict"])
        + " and "
        + repr(document["attempts"])
    )


def test_a_run_of_one_repository_refuses_more_than_one_review_work_dir(run, tmp_path):
    """atelier workflow T8: a run of one repository refuses more than one review work dir"""
    ctx = review_ready(run, str(tmp_path))
    work = review_work(ctx, 1, ctx["items"])
    other = os.path.join(ctx["run"], "review", "second.work")
    os.makedirs(other, exist_ok=True)
    for name in ("diff.patch", "items.json", "manifest.json"):
        shutil.copyfile(os.path.join(work, name), os.path.join(other, name))
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, "--work", other, request_id="W-1"
    )
    assert status == 1, (
        "T8: the review of one repository handed two work dirs exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T8: the review of one repository handed two work dirs carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == (
        "the review of repo received two work dirs: "
        + os.path.realpath(work)
        + " and "
        + os.path.realpath(other)
    ), "T8: the refusal reasons " + repr(receipt["reason"])
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T8: the refused review left the run in " + repr(document["state"])
    )
    assert document["review"]["gate"] is None, (
        "T8: the refused review recorded the gate " + repr(document["review"]["gate"])
    )


def test_one_repair_gets_a_new_verdict_and_a_second_cycle_never_opens(run, tmp_path):
    """atelier workflow T36: one repair gets a new verdict and a second cycle never opens"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T36: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    commits = [implementation(run, ctx)]
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, "T36: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)

    for cycle in range(2):
        round_number = cycle + 1
        document = document_of(ctx["run"])
        assert document["state"] == "review-open", (
            "T36: round " + str(round_number) + " opened from " + repr(document["state"])
        )
        assert document["review"]["round"] == round_number, (
            "T36: the sealed round is " + repr(document["review"]["round"])
        )
        assert document["review"]["head"] == git(ctx["repo"], "rev-parse", "HEAD"), (
            "T36: the sealed head is " + repr(document["review"]["head"])
        )
        items_document = confirming(
            "workflow-items-block.json",
            [confirmation_row(finding) for finding in document["review"]["confirms"]],
        )
        work = review_work(ctx, round_number, items_document, base=document["review"]["rangeBase"])
        status, output, error = change(
            run, ctx["run"], "review-record", "--work", work, request_id="W-" + str(round_number)
        )
        assert status == 0, (
            "T36: round " + str(round_number) + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        document = document_of(ctx["run"])
        assert document["state"] == "review-recorded", (
            "T36: round " + str(round_number) + " left " + repr(document["state"])
        )
        assert document["review"]["gate"] == "blocked", (
            "T36: round "
            + str(round_number)
            + " recorded the gate "
            + repr(document["review"]["gate"])
        )
        if cycle == 0:
            commits.append(repair_cycle(run, ctx, base, round_number))
            document = document_of(ctx["run"])
            assert document["attempts"]["repair"] == 1, (
                "T36: the repair counter is " + repr(document["attempts"]["repair"])
            )
            assert document["attempt"]["kind"] == "repair" and document["attempt"]["number"] == 1, (
                "T36: the repair attempt is " + repr(document["attempt"])
            )
            status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
            assert status == 0, (
                "T36: the review after the repair exited "
                + str(status)
                + ": "
                + repr(output)
            )
        else:
            # The second blocked pass spends nothing more: the single repair cycle is gone.
            status, output, error = change(run, ctx["run"], "repair-open", request_id="P-2")
            assert status == 1, "T36: the second repair cycle exited " + str(status) + ": " + repr(output)
            assert (
                json.loads(output)["code"] == "INVALID_TRANSITION"
            ), "T36: the second repair cycle carries " + repr(json.loads(output)["code"])
            assert document["attempts"] == {"implementation": 1, "repair": 1, "review": 2, "decision": 1}, (
                "T36: the closed run holds the counters " + repr(document["attempts"])
            )
            assert document["verdict"] is None, (
                "T36: the blocked second pass left the verdict " + repr(document["verdict"])
            )
            assert document["review"]["round"] == 2, (
                "T36: the blocked second pass is round " + repr(document["review"]["round"])
            )
            assert document["review"].get("findings") == [
                {
                    "round": 2,
                    "repo": "repo",
                    "id": "B1",
                    "severity": "BLOCK",
                    "location": "src/example.py:1-2",
                    "title": "the fixture finding",
                }
            ], "T36: the blocked second pass sealed " + repr(document["review"].get("findings"))

            # No third round opens, and the run left at review-recorded refuses every round.
            status, output, error = change(run, ctx["run"], "review-start", request_id="V-3")
            assert status == 1, "T36: the third review exited " + str(status) + ": " + repr(output)
            assert (
                json.loads(output)["code"] == "INVALID_TRANSITION"
            ), "T36: the third review carries " + repr(json.loads(output)["code"])
            closed = document_of(ctx["run"])
            assert closed["state"] == "review-recorded", (
                "T36: the refused third review left " + repr(closed["state"])
            )
            assert closed["attempts"]["review"] == 2 and closed["review"]["round"] == 2, (
                "T36: the refused third review opened r" + repr(closed["review"]["round"])
            )
            assert (
                os.path.exists(os.path.join(ctx["run"], "review")) is False
                or not any(
                    name.endswith("-r3.work") for name in os.listdir(os.path.join(ctx["run"], "review"))
                )
            ), "T36: a third review work dir exists"

    assert len(commits) == 2, "T36: the run made " + repr(len(commits)) + " commits"
    assert git(ctx["repo"], "rev-list", "--count", "HEAD") == "3", (
        "T36: the branch holds " + repr(git(ctx["repo"], "rev-list", "--count", "HEAD")) + " commits"
    )


def test_a_repair_plan_cannot_widen_the_approved_step(run, tmp_path):
    """atelier workflow T37: a repair plan cannot widen the approved step"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T37: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T37: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    sealed_implementation = document_of(ctx["run"])["attempt"]

    # A path outside the approved step is refused before anything is dispatched.
    outside = repair_manifest(run, ctx, allowed=("src", "docs/notes.md"))
    widening = staged_repair_plan(ctx, paths=[("src", "docs/notes.md")])
    status, output, error = change(
        run, ctx["run"], "repair-start", "--plan", widening, "--manifest", outside, request_id="Q-1"
    )
    assert status == 1, "T37: the widening path exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_OUTSIDE_GOAL", "T37: the widening path carries " + repr(receipt["code"])
    assert receipt["reason"].endswith("pathOutsideGoal: docs/notes.md"), (
        "T37: the widening path reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-open", "T37: the widening path left " + repr(document["state"])
    assert document["attempt"] == sealed_implementation, (
        "T37: the widening path sealed the attempt " + repr(document["attempt"])
    )

    # A repair step that declares a check of its own is refused: the check is the goal's.
    plan = staged_repair_plan(ctx)
    changed = repair_manifest(run, ctx)
    declared_manifest = read_json(changed)
    declared_manifest["steps"][0]["check"] = {
        "argv": ["python3", "-c", "import sys; sys.exit(0)"],
        "cwd": ".",
        "timeoutMs": 30000,
    }
    write_json(changed, declared_manifest)
    status, output, error = change(
        run, ctx["run"], "repair-start", "--plan", plan, "--manifest", changed, request_id="Q-2"
    )
    assert status == 1, "T37: the changed check exited " + str(status) + ": " + repr(output)
    assert (
        json.loads(output)["code"] == "TICKET_INVALID"
    ), "T37: the changed check carries " + repr(json.loads(output)["code"])
    assert document_of(ctx["run"])["state"] == "repair-open", (
        "T37: the changed check left " + repr(document_of(ctx["run"])["state"])
    )

    # A repair is never a refactor lane.
    refactor = repair_manifest(run, ctx, dispatch="mode: refactor")
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 1, "mode: refactor"),
        "--manifest",
        refactor,
        request_id="Q-3",
    )
    assert status == 1, "T37: the refactor dispatch exited " + str(status) + ": " + repr(output)
    assert (
        json.loads(output)["code"] == "TICKET_INVALID"
    ), "T37: the refactor dispatch carries " + repr(json.loads(output)["code"])
    document = document_of(ctx["run"])
    assert document["state"] == "repair-open" and document["attempt"] == sealed_implementation, (
        "T37: the refactor dispatch left " + repr(document["state"]) + " and " + repr(document["attempt"])
    )

    # A contained TDD plan is sealed before its step is dispatched.
    contained = repair_manifest(run, ctx)
    plan = staged_repair_plan(ctx)
    status, output, error = change(
        run, ctx["run"], "repair-start", "--plan", plan, "--manifest", contained, request_id="Q-4"
    )
    assert status == 0, "T37: the contained plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", "T37: the contained plan left " + repr(document["state"])
    attempt = document["attempt"]
    assert attempt["kind"] == "repair" and attempt["number"] == 1, "T37: the repair attempt is " + repr(attempt)
    assert attempt["planSha256"] == hashlib.sha256(read_bytes(plan)).hexdigest(), (
        "T37: the sealed plan hash is " + repr(attempt["planSha256"])
    )
    assert len(attempt["steps"]) == 1, "T37: the sealed steps are " + repr(attempt["steps"])

    # Exactly one closed report per sealed step: none and two are both refused.
    os.makedirs(staging_path(ctx, "repair", "reports"), exist_ok=True)
    status, output, error = change(run, ctx["run"], "step-close", request_id="X-1")
    assert status == 1, "T37: the missing report exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "TICKET_INVALID", (
        "T37: the missing report carries " + repr(receipt["code"])
    )
    assert document_of(ctx["run"])["state"] == "repair-dispatched", (
        "T37: the missing report left " + repr(document_of(ctx["run"])["state"])
    )
    repair_reports(ctx, 2)
    status, output, error = change(run, ctx["run"], "step-close", request_id="X-2")
    assert status == 1, "T37: the extra report exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "TICKET_INVALID", (
        "T37: the extra report carries " + repr(receipt["code"])
    )
    reports = repair_reports(ctx, 1)
    os.remove(os.path.join(reports, "report-1.md"))
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 9\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="X-3")
    receipts = json.loads(output)["receipts"]
    assert receipts[-1]["requested"] == "commit" and receipts[-1]["code"] is None, (
        "T37: the exact report closed with " + repr(receipts[-1])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T37: the exact report left " + repr(document["state"])
    assert document["attempt"]["reportSha256s"] == [
        hashlib.sha256(read_bytes(os.path.join(reports, "report-0.md"))).hexdigest()
    ], "T37: the sealed repair reports are " + repr(document["attempt"]["reportSha256s"])


def test_a_repaired_review_whose_manifest_names_another_head_is_refused(run, tmp_path):
    """atelier workflow T108: a repaired review whose manifest names another head is refused"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T108: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    repaired = repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T108: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    assert sealed["round"] == 2 and sealed["head"] == repaired, (
        "T108: the sealed review is " + repr(sealed)
    )

    # The work dir the review skill leaves after the repair, over the delta the sealed round
    # reads, with the head it names moved back to the pre-repair commit.
    work = review_work(ctx, 1, "workflow-items-clean.json", base=ctx["commit"])
    manifest = read_json(os.path.join(work, "manifest.json"))
    assert manifest["head_sha"] == sealed["head"] and manifest["target"]["text"] == sealed["objective"], (
        "T108: the repaired work dir carries "
        + repr(manifest["head_sha"])
        + " and "
        + repr(manifest["target"]["text"])
    )
    manifest["head_sha"] = ctx["commit"]
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 1, (
        "T108: the stale head of the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T108: the stale head of the repair carries " + repr(receipt["code"])
    )
    assert ctx["commit"] in receipt["reason"] and sealed["head"] in receipt["reason"], (
        "T108: the stale head of the repair reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T108: the stale head of the repair left " + repr(document["state"])
    )
    assert document["review"]["verdict"] is None and document["review"]["gate"] is None and document["review"]["workDir"] is None, (
        "T108: the stale head of the repair sealed " + repr(document["review"])
    )


def test_a_repaired_review_whose_manifest_names_another_round_is_recorded(run, tmp_path):
    """atelier workflow T109: a repaired review whose manifest names another round is recorded"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T109: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    repaired = repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T109: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    assert sealed["round"] == 2 and sealed["head"] == repaired, (
        "T109: the sealed review is " + repr(sealed)
    )

    # The review skill numbers its rounds per target slug, so the fresh review of the
    # repaired range opens at round 1 over the sealed objective and the sealed head.
    work = review_work(
        ctx,
        1,
        confirming(
            "workflow-items-clean.json",
            [confirmation_row(finding) for finding in sealed["confirms"]],
        ),
        base=ctx["commit"],
    )
    manifest = read_json(os.path.join(work, "manifest.json"))
    assert manifest["round"] == 1, "T109: the repaired work dir is round " + repr(manifest["round"])
    assert manifest["head_sha"] == sealed["head"] and manifest["target"]["text"] == sealed["objective"], (
        "T109: the repaired work dir names "
        + repr(manifest["head_sha"])
        + " over "
        + repr(manifest["target"]["text"])
    )
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 0, "T109: the repaired review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)
    assert receipt["outcome"] == "advanced" and receipt["code"] is None, (
        "T109: the repaired review receipt is " + repr(receipt)
    )
    assert receipt["reason"] == "the fresh review of round 2 at " + repaired + " carries no blocking finding", (
        "T109: the repaired review reason is " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", "T109: the repaired review left " + repr(document["state"])
    assert document["review"]["verdict"] == "PASS" and document["review"]["gate"] == "clean", (
        "T109: the repaired review sealed "
        + repr(document["review"]["verdict"])
        + " and "
        + repr(document["review"]["gate"])
    )
    assert document["review"]["round"] == 2, (
        "T109: the recorded review is round " + repr(document["review"]["round"])
    )
    assert document["review"]["workDir"] == os.path.realpath(work), (
        "T109: the sealed work dir is " + repr(document["review"]["workDir"])
    )
    assert document["review"]["itemsSha256"] == hashlib.sha256(
        read_bytes(os.path.join(work, "items.json"))
    ).hexdigest(), "T109: the sealed items hash is " + repr(document["review"]["itemsSha256"])


def test_a_blocking_round_seals_the_findings_it_leaves(run, tmp_path):
    """atelier workflow T129: a blocking round seals the findings it leaves"""
    base = str(tmp_path)
    blocking = review_ready(run, os.path.join(base, "blocking"), items="workflow-items-medium.json")
    work = review_work(blocking, 1, blocking["items"])
    status, output, error = change(run, blocking["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T129: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(blocking["run"])["review"]
    assert sealed.get("findings") == [
        {
            "round": 1,
            "repo": "repo",
            "id": "M1",
            "severity": "MEDIUM",
            "location": "src/example.py:1-2",
            "title": "the fixture finding",
        }
    ], "T129: the blocking round sealed " + repr(sealed.get("findings"))
    clean = review_ready(run, os.path.join(base, "clean"), items="workflow-items-clean.json")
    work = review_work(clean, 1, clean["items"])
    status, output, error = change(run, clean["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T129: the clean review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(clean["run"])["review"].get("findings") == [], (
        "T129: the clean round sealed " + repr(document_of(clean["run"])["review"].get("findings"))
    )


def test_a_repair_manifest_that_does_not_name_a_blocking_finding_is_refused_before_dispatch(run, tmp_path):
    """atelier workflow T130: a repair manifest that does not name a blocking finding is refused before dispatch"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T130: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T130: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    sealed_attempt = document_of(ctx["run"])["attempt"]
    undeclared = repair_manifest(run, ctx, resolved=[])
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx),
        "--manifest",
        undeclared,
        request_id="Q-1",
    )
    assert status == 1, (
        "T130: the undeclared repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_INVALID", "T130: the undeclared repair carries " + repr(receipt["code"])
    assert "r1:repo:M1" in receipt["reason"], "T130: the undeclared repair reasons " + repr(receipt["reason"])
    document = document_of(ctx["run"])
    assert document["state"] == "repair-open", "T130: the undeclared repair left " + repr(document["state"])
    assert document["attempt"] == sealed_attempt, (
        "T130: the undeclared repair sealed " + repr(document["attempt"])
    )
    assert document["attempts"]["repair"] == 1, (
        "T130: the undeclared repair moved the counter to " + repr(document["attempts"]["repair"])
    )


def test_a_manifest_that_names_a_finding_no_sealed_review_left_blocking_is_refused(run, tmp_path):
    """atelier workflow T131: a manifest that names a finding no sealed review left blocking is refused"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T131: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T131: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    sealed_attempt = document_of(ctx["run"])["attempt"]
    plan = staged_repair_plan(ctx)
    refused = (
        ("the unknown id", [{"round": 1, "repo": "repo", "id": "H9"}], "r1:repo:M1"),
        ("the right id of another round", [{"round": 2, "repo": "repo", "id": "M1"}], "r1:repo:M1"),
        ("the unknown finding beside the sealed one", [{"round": 1, "repo": "repo", "id": "M1"}, {"round": 1, "repo": "repo", "id": "H9"}], "r1:repo:H9"),
    )
    for index, (name, rows, blamed) in enumerate(refused):
        manifest = repair_manifest(run, ctx, resolved=rows)
        status, output, error = change(
            run, ctx["run"], "repair-start", "--plan", plan, "--manifest", manifest, request_id="Q-" + str(index)
        )
        assert status == 1, (
            "T131: " + name + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        receipt = json.loads(output)
        assert receipt["code"] == "TICKET_INVALID", (
            "T131: " + name + " carries " + repr(receipt["code"])
        )
        assert blamed in receipt["reason"], (
            "T131: " + name + " reasons " + repr(receipt["reason"])
        )
        document = document_of(ctx["run"])
        assert document["state"] == "repair-open", "T131: " + name + " left " + repr(document["state"])
        assert document["attempt"] == sealed_attempt, (
            "T131: " + name + " sealed " + repr(document["attempt"])
        )


def test_a_manifest_naming_every_blocking_finding_is_sealed(run, tmp_path):
    """atelier workflow T132: a manifest naming every blocking finding is sealed"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T132: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T132: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    manifest = repair_manifest(run, ctx, resolved=[{"round": 1, "repo": "repo", "id": "M1"}])
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 0, (
        "T132: the declared repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] is None, "T132: the sealed repair carries " + repr(receipt["code"])
    assert receipt["outcome"] == "advanced", "T132: the sealed repair is " + repr(receipt["outcome"])
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", "T132: the sealed repair left " + repr(document["state"])
    assert document["attempt"]["kind"] == "repair" and document["attempt"]["number"] == 1, (
        "T132: the sealed attempt is " + repr(document["attempt"])
    )


def test_an_item_seals_its_display_location_and_only_a_blocking_item_becomes_a_finding():
    """atelier workflow T135: an item seals its display location and only a blocking item becomes a finding"""
    located = (
        (
            "a display location string",
            {"location": "src/a.py:9", "locations": [{"path": "src/z.py", "start": 1, "end": 2}]},
            "src/a.py:9",
        ),
        (
            "a location whose end equals its start",
            {"location": {"path": "src/a.py", "start": 3, "end": 3}},
            "src/a.py:3",
        ),
        ("a location without an end", {"location": {"path": "src/a.py", "start": 4}}, "src/a.py:4"),
        ("a location without a start", {"location": {"path": "src/a.py"}}, "src/a.py"),
        (
            "the first anchor of a location-less item",
            {"locations": [{"path": "src/a.py", "start": 5}]},
            "src/a.py:5",
        ),
        (
            "the first anchor with its end",
            {"locations": [{"path": "src/a.py", "start": 5, "end": 8}]},
            "src/a.py:5-8",
        ),
        ("an item without a location", {}, ""),
        ("an empty display location", {"location": "", "locations": []}, ""),
        ("a location without a path", {"location": {"start": 5}}, ""),
        ("a location whose path is empty", {"location": {"path": "", "start": 5}}, ""),
    )
    for name, item, expected in located:
        got = machine.item_location(item)
        assert got == expected, "T135: " + name + " gave " + repr(got) + ", expected " + repr(expected)
    blocking = machine.blocking_findings(
        1,
        [
            "not-an-item",
            {
                "id": "L1",
                "severity": "LOW",
                "title": "the non-blocking finding",
                "location": "src/b.py:1",
            },
            {"id": "H1", "severity": "HIGH", "title": None, "location": {"path": "src/a.py", "start": 2}},
        ],
        "repo-a",
    )
    assert blocking == (machine.Finding(1, "repo-a", "H1", "HIGH", "src/a.py:2", ""),), (
        "T135: the blocking findings are " + repr(blocking)
    )
    none_blocking = machine.blocking_findings(
        1, [{"id": "L1", "severity": "LOW", "title": "the non-blocking finding"}], "repo-a"
    )
    assert none_blocking == (), "T135: the non-blocking item became " + repr(none_blocking)
    non_objects = machine.blocking_findings(1, ["not-an-item"], "repo-a")
    assert non_objects == (), "T135: the non-object item became " + repr(non_objects)


def test_a_blocking_round_seals_one_row_per_blocking_item(run, tmp_path):
    """atelier workflow T136: a blocking round seals one row per blocking item in the shape the pipeline writes"""
    ctx = review_ready(run, str(tmp_path), items="workflow-items-production.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T136: the production review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded", (
        "T136: the production round left " + repr(document["state"])
    )
    sealed = document["review"]
    assert sealed.get("gate") == "blocked", "T136: the production gate is " + repr(sealed.get("gate"))
    assert sealed.get("findings") == [
        {
            "round": 1,
            "repo": "repo",
            "id": "H1",
            "severity": "HIGH",
            "location": "src/example.py:1-2",
            "title": "the display finding",
        },
        {
            "round": 1,
            "repo": "repo",
            "id": "M1",
            "severity": "MEDIUM",
            "location": "src/beta.py:7",
            "title": "the merged finding",
        },
        {
            "round": 1,
            "repo": "repo",
            "id": "M2",
            "severity": "MEDIUM",
            "location": "src/gamma.py:4",
            "title": "the anchor-only finding",
        },
        {
            "round": 1,
            "repo": "repo",
            "id": "M3",
            "severity": "MEDIUM",
            "location": "\u2014",
            "title": "the unlocated finding",
        },
    ], "T136: the production round sealed " + repr(sealed.get("findings"))


def test_an_item_without_a_non_empty_string_id_is_refused_before_any_finding_is_sealed(run, tmp_path):
    """atelier workflow T137: an item without a non-empty string id is refused before any finding is sealed"""
    ctx = review_ready(run, str(tmp_path), items="workflow-items-noid.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 1, (
        "T137: the id-less review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", "T137: the id-less review carries " + repr(receipt["code"])
    assert receipt["reason"] == "items.json.items[0] carries no id", (
        "T137: the id-less review reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T137: the id-less review left " + repr(document["state"])
    assert document["review"]["findings"] == [], (
        "T137: the id-less review sealed " + repr(document["review"]["findings"])
    )
    items_path = os.path.join(work, "items.json")
    items_document = read_json(items_path)
    items_document["items"][0]["id"] = ""
    write_json(items_path, items_document)
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 1, (
        "T137: the empty id review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", "T137: the empty id review carries " + repr(receipt["code"])
    assert receipt["reason"] == "items.json.items[0] carries no id", (
        "T137: the empty id review reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T137: the empty id review left " + repr(document["state"])


def test_a_sealed_review_without_a_positive_round_is_refused_at_review_record(run, tmp_path):
    """atelier workflow T138: a sealed review without a positive round is refused at review-record"""
    ctx = review_ready(run, str(tmp_path), items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    document = document_of(ctx["run"])
    document["review"].pop("round")
    write_json(os.path.join(ctx["run"], "run.json"), document)
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 1, (
        "T138: the round-less review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", "T138: the round-less review carries " + repr(receipt["code"])
    assert receipt["reason"] == "the sealed review carries no round", (
        "T138: the round-less review reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T138: the round-less review left " + repr(document["state"])
    assert document["review"]["findings"] == [], (
        "T138: the round-less review sealed " + repr(document["review"]["findings"])
    )
    document["review"]["round"] = 0
    write_json(os.path.join(ctx["run"], "run.json"), document)
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 1, (
        "T138: the zero round review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", "T138: the zero round review carries " + repr(receipt["code"])
    assert receipt["reason"] == "the sealed review carries no round", (
        "T138: the zero round review reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T138: the zero round review left " + repr(document["state"])
    document["review"]["round"] = True
    write_json(os.path.join(ctx["run"], "run.json"), document)
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-3")
    assert status == 1, (
        "T138: the boolean round review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T138: the boolean round review carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == "the sealed review carries no round", (
        "T138: the boolean round review reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T138: the boolean round review left " + repr(document["state"])
    )


def test_repair_start_reads_an_absent_findings_list_as_none_and_ignores_a_row_with_no_usable_round_or_id(
    run, tmp_path
):
    """atelier workflow T139: repair-start reads an absent findings list as none and ignores a row with no usable round or id"""
    base = str(tmp_path)

    # A sealed review left by the version before the findings list: no key, no finding.
    absent = review_ready(run, os.path.join(base, "absent"), items="workflow-items-medium.json")
    work = review_work(absent, 1, absent["items"])
    status, output, error = change(run, absent["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T139: the absent review exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, absent["run"], "repair-open", request_id="P-1")
    assert status == 0, "T139: the absent repair-open exited " + str(status) + ": " + repr(output)
    document = document_of(absent["run"])
    document["review"].pop("findings")
    write_json(os.path.join(absent["run"], "run.json"), document)
    named = repair_manifest(run, absent, resolved=[{"round": 1, "repo": "repo", "id": "M1"}])
    status, output, error = change(
        run, absent["run"], "repair-start", "--plan", staged_repair_plan(absent), "--manifest", named, request_id="Q-1"
    )
    assert status == 1, "T139: the undeclared absent repair exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_INVALID", "T139: the absent repair carries " + repr(receipt["code"])
    assert receipt["reason"] == "the repair manifest names r1:repo:M1, which no sealed review left blocking", (
        "T139: the absent repair reasons " + repr(receipt["reason"])
    )
    assert document_of(absent["run"])["state"] == "repair-open", (
        "T139: the absent repair left " + repr(document_of(absent["run"])["state"])
    )
    empty = repair_manifest(run, absent, resolved=[])
    status, output, error = change(
        run, absent["run"], "repair-start", "--plan", staged_repair_plan(absent), "--manifest", empty, request_id="Q-2"
    )
    assert status == 0, (
        "T139: the empty absent repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(absent["run"])["state"] == "repair-dispatched", (
        "T139: the empty absent repair left " + repr(document_of(absent["run"])["state"])
    )

    # A sealed findings list that holds one usable row beside seven malformed ones.
    malformed = review_ready(run, os.path.join(base, "malformed"), items="workflow-items-medium.json")
    work = review_work(malformed, 1, malformed["items"])
    status, output, error = change(run, malformed["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T139: the malformed review exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, malformed["run"], "repair-open", request_id="P-1")
    assert status == 0, "T139: the malformed repair-open exited " + str(status) + ": " + repr(output)
    document = document_of(malformed["run"])
    document["review"]["findings"] = [
        {"round": 1},
        {"id": "M1"},
        {"round": True, "id": "M1"},
        {"round": 1, "repo": "repo", "id": ""},
        "M1",
        {"round": 0, "id": "M1"},
        {"round": -1, "id": "M1"},
        {"round": 1, "repo": "repo", "id": "M1"},
    ]
    write_json(os.path.join(malformed["run"], "run.json"), document)
    empty = repair_manifest(run, malformed, resolved=[])
    status, output, error = change(
        run,
        malformed["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(malformed),
        "--manifest",
        empty,
        request_id="Q-1",
    )
    assert status == 1, "T139: the undeclared malformed repair exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_INVALID", "T139: the malformed repair carries " + repr(receipt["code"])
    assert (
        receipt["reason"] == "the repair manifest leaves the blocking finding r1:repo:M1 of the sealed review undeclared"
    ), "T139: the malformed repair reasons " + repr(receipt["reason"])
    named = repair_manifest(run, malformed, resolved=[{"round": 1, "repo": "repo", "id": "M1"}])
    status, output, error = change(
        run, malformed["run"], "repair-start", "--plan", staged_repair_plan(malformed), "--manifest", named, request_id="Q-2"
    )
    assert status == 0, (
        "T139: the declared malformed repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(malformed["run"])["state"] == "repair-dispatched", (
        "T139: the declared malformed repair left " + repr(document_of(malformed["run"])["state"])
    )


def test_a_repair_manifest_that_widens_the_area_and_leaves_its_finding_undeclared_is_refused_for_the_widening(
    run, tmp_path
):
    """atelier workflow T141: a repair manifest that both widens the approved area and leaves its blocking finding undeclared is refused for the widening"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T141: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T141: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    sealed_attempt = document_of(ctx["run"])["attempt"]
    plan = staged_repair_plan(ctx, paths=[("src", "docs/notes.md")])
    widened = repair_manifest(run, ctx, allowed=("src", "docs/notes.md"), resolved=[])
    status, output, error = change(
        run, ctx["run"], "repair-start", "--plan", plan, "--manifest", widened, request_id="Q-1"
    )
    assert status == 1, "T141: the widened repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_OUTSIDE_GOAL", "T141: the widened repair carries " + repr(receipt["code"])
    assert receipt["reason"].endswith("pathOutsideGoal: docs/notes.md"), (
        "T141: the widened repair reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-open", "T141: the widened repair left " + repr(document["state"])
    assert document["attempt"] == sealed_attempt, "T141: the widened repair sealed " + repr(document["attempt"])


def test_a_delta_round_that_does_not_answer_a_finding_is_review_blocked(run, tmp_path):
    """atelier workflow T146: a delta round that does not answer a finding is REVIEW_BLOCKED"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T146: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T146: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = review_work(ctx, 1, confirming("workflow-items-clean.json", []), base=previous["head"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 1, (
        "T146: the unanswered review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", "T146: the unanswered review carries " + repr(receipt["code"])
    assert "r1:repo:M1" in receipt["reason"], "T146: the unanswered review reasons " + repr(receipt["reason"])
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T146: the unanswered review left " + repr(document["state"])
    assert document["review"]["verdict"] is None and document["review"]["gate"] is None, (
        "T146: the unanswered review sealed " + repr(document["review"])
    )


def test_a_delta_round_that_answers_a_finding_it_was_not_asked_about_is_review_blocked(run, tmp_path):
    """atelier workflow T147: a delta round that answers a finding it was not asked about is REVIEW_BLOCKED"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T147: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T147: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    asked = previous["findings"][0]
    rows = [confirmation_row(asked), confirmation_row(dict(asked, id="H9"))]
    work = review_work(ctx, 1, confirming("workflow-items-clean.json", rows), base=previous["head"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 1, (
        "T147: the over-answered review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", "T147: the over-answered review carries " + repr(receipt["code"])
    assert "r1:repo:H9" in receipt["reason"], "T147: the over-answered review reasons " + repr(receipt["reason"])
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T147: the over-answered review left " + repr(document["state"])
    assert document["review"]["verdict"] is None and document["review"]["gate"] is None, (
        "T147: the over-answered review sealed " + repr(document["review"])
    )


def test_a_delta_round_that_leaves_a_finding_open_blocks_the_gate_and_carries_it(run, tmp_path):
    """atelier workflow T145: a delta round that leaves a finding open blocks the gate and carries it"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T145: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T145: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    asked = previous["findings"][0]
    rows = [confirmation_row(asked, status="open", reason="the delta leaves it")]
    work = review_work(ctx, 1, confirming("workflow-items-clean.json", rows), base=previous["head"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 0, (
        "T145: the open confirmation exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["outcome"] == "advanced" and receipt["code"] is None, (
        "T145: the open confirmation receipt is " + repr(receipt)
    )
    assert receipt["reason"].endswith("the direct fix of its blocking findings is required"), (
        "T145: the open confirmation reasons " + repr(receipt["reason"])
    )
    checks = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    assert checks.get("confirmation-r1-repo-m1", {}).get("status") == "failed", (
        "T145: the open confirmation checks " + repr(sorted(checks))
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded", (
        "T145: the open confirmation left " + repr(document["state"])
    )
    assert document["review"]["gate"] == "blocked", (
        "T145: the open confirmation recorded the gate " + repr(document["review"]["gate"])
    )
    assert document["review"]["findings"] == [asked], (
        "T145: the open confirmation carried " + repr(document["review"]["findings"])
    )


def test_a_delta_round_that_confirms_every_finding_resolved_leaves_the_gate_clean(run, tmp_path):
    """atelier workflow T144: a delta round that confirms every finding resolved leaves the gate clean"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T144: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T144: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    asked = previous["findings"][0]
    work = review_work(
        ctx,
        1,
        confirming("workflow-items-clean.json", [confirmation_row(asked)]),
        base=previous["head"],
    )
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 0, (
        "T144: the resolved confirmation exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["outcome"] == "advanced" and receipt["code"] is None, (
        "T144: the resolved confirmation receipt is " + repr(receipt)
    )
    checks = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    assert checks.get("confirmation-r1-repo-m1") == {
        "name": "confirmation-r1-repo-m1",
        "status": "passed",
        "detail": "r1:repo:M1 resolved",
    }, "T144: the resolved confirmation checks " + repr(checks.get("confirmation-r1-repo-m1"))
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", "T144: the resolved confirmation left " + repr(document["state"])
    assert document["review"]["gate"] == "clean", (
        "T144: the resolved confirmation recorded the gate " + repr(document["review"]["gate"])
    )
    assert document["review"]["findings"] == [], (
        "T144: the resolved confirmation carried " + repr(document["review"]["findings"])
    )


def test_the_round_after_a_repair_reviews_only_the_delta_and_names_what_it_must_confirm(run, tmp_path):
    """atelier workflow T142: the round after a repair reviews only the delta and names what it must confirm"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T142: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    repaired = repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T142: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    assert sealed["round"] == 2, "T142: the round after the repair is " + repr(sealed["round"])
    assert sealed["rangeBase"] == previous["head"], (
        "T142: the round after the repair ranges from " + repr(sealed["rangeBase"])
    )
    assert sealed["objective"] == previous["head"] + ".." + repaired and sealed["head"] == repaired, (
        "T142: the round after the repair names " + repr(sealed["objective"]) + " at " + repr(sealed["head"])
    )
    assert sealed["confirms"] == [
        {
            "round": 1,
            "repo": "repo",
            "id": "M1",
            "severity": "MEDIUM",
            "location": "src/example.py:1-2",
            "title": "the fixture finding",
        }
    ], "T142: the round after the repair confirms " + repr(sealed["confirms"])
    assert sealed["findings"] == [], "T142: the round after the repair sealed " + repr(sealed["findings"])
    confirm_path = os.path.join(sealed["outDir"], "confirm-r2.json")
    assert os.path.isfile(confirm_path), "T142: the round wrote no confirm input at " + confirm_path
    assert read_json(confirm_path) == {
        "schema": "pablo-code-review/confirms/v1",
        "findings": [
            {
                "round": 1,
                "id": "M1",
                "severity": "MEDIUM",
                "location": "src/example.py:1-2",
                "title": "the fixture finding",
            }
        ],
    }, "T142: the confirm input of the round is " + repr(read_json(confirm_path))


def test_round_1_keeps_the_whole_approved_range_and_confirms_nothing(run, tmp_path):
    """atelier workflow T143: round 1 keeps the whole approved range and confirms nothing"""
    ctx = review_ready(run, str(tmp_path), items="workflow-items-clean.json")
    sealed = document_of(ctx["run"])["review"]
    assert sealed["round"] == 1, "T143: the first review is round " + repr(sealed["round"])
    assert sealed["objective"] == ctx["head"] + ".." + ctx["commit"], (
        "T143: the first review names " + repr(sealed["objective"])
    )
    assert sealed["base"] == ctx["head"], "T143: the sealed base is " + repr(sealed["base"])
    assert sealed.get("rangeBase") == sealed["base"], (
        "T143: round 1 ranges from " + repr(sealed.get("rangeBase"))
    )
    assert sealed.get("confirms") == [], "T143: round 1 confirms " + repr(sealed.get("confirms"))
    assert sealed.get("findings") == [], "T143: round 1 leaves " + repr(sealed.get("findings"))
    assert os.path.exists(os.path.join(sealed["outDir"], "confirm-r1.json")) is False, (
        "T143: round 1 wrote a confirm input"
    )


def test_a_round_after_a_block_that_left_no_finding_rows_reads_the_whole_approved_range(run, tmp_path):
    """atelier workflow T149: a round after a block that left no finding rows reads the whole approved range"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-agent-gated.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T149: the gating review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded", "T149: the gating review left " + repr(document["state"])
    assert document["review"]["gate"] == "blocked", (
        "T149: the gating review recorded the gate " + repr(document["review"]["gate"])
    )
    assert document["review"]["findings"] == [], (
        "T149: the gating review left " + repr(document["review"]["findings"])
    )
    repaired = repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T149: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    assert sealed["round"] == 2, "T149: the round after the repair is " + repr(sealed["round"])
    assert sealed["head"] == repaired, "T149: the round after the repair reads " + repr(sealed["head"])
    assert sealed["rangeBase"] == ctx["head"], (
        "T149: the round after the repair ranges from " + repr(sealed["rangeBase"])
    )
    assert sealed["objective"] == ctx["head"] + ".." + repaired, (
        "T149: the round after the repair names " + repr(sealed["objective"])
    )
    assert sealed["confirms"] == [], "T149: the round after the repair confirms " + repr(sealed["confirms"])
    assert os.path.exists(os.path.join(sealed["outDir"], "confirm-r2.json")) is False, (
        "T149: the round after the repair wrote a confirm input"
    )


def test_a_malformed_confirmation_row_is_review_blocked_and_leaves_the_run_review_open(run, tmp_path):
    """atelier workflow T150: a malformed confirmation row is REVIEW_BLOCKED and leaves the run review-open"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T150: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T150: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    assert [row["id"] for row in sealed["confirms"]] == ["M1"], (
        "T150: the delta round confirms " + repr(sealed["confirms"])
    )
    asked = sealed["confirms"][0]
    good = confirmation_row(asked)
    clean = confirming("workflow-items-clean.json", [])
    work = review_work(ctx, 1, clean, base=previous["head"])
    cases = [
        ("rows-object", {"round": 1}, "items.json.confirmations is not an array"),
        ("rows-string", ["r1:repo:M1"], "items.json.confirmations[0] is not an object"),
        (
            "row-extra",
            [dict(good, extra=1)],
            "items.json.confirmations[0] carries the unknown field: extra",
        ),
        (
            "row-missing",
            [{key: value for key, value in good.items() if key != "reason"}],
            "items.json.confirmations[0] is missing the field: reason",
        ),
        ("round-true", [dict(good, round=True)], "items.json.confirmations[0] carries the round True"),
        ("round-zero", [dict(good, round=0)], "items.json.confirmations[0] carries the round 0"),
        ("empty-id", [dict(good, id="")], "items.json.confirmations[0] carries no id"),
        (
            "bad-severity",
            [dict(good, severity="X")],
            "items.json.confirmations[0] carries the severity " + repr("X"),
        ),
        (
            "location-number",
            [dict(good, location=3)],
            "items.json.confirmations[0].location must be a string",
        ),
        ("title-null", [dict(good, title=None)], "items.json.confirmations[0].title must be a string"),
        (
            "status-pending",
            [dict(good, status="pending")],
            "items.json.confirmations[0].status: must be resolved or open",
        ),
        (
            "reason-blank",
            [dict(good, reason="   ")],
            "items.json.confirmations[0].reason: must be null or a single non-empty line",
        ),
        (
            "reason-multiline",
            [dict(good, reason="a\nb")],
            "items.json.confirmations[0].reason: must be null or a single non-empty line",
        ),
    ]
    for index, (name, rows, want) in enumerate(cases):
        write_json(os.path.join(work, "items.json"), dict(clean, confirmations=rows))
        status, output, error = change(
            run, ctx["run"], "review-record", "--work", work, request_id="W-3" + str(index)
        )
        assert status == 1, (
            "T150: the " + name + " review exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        receipt = json.loads(output)
        assert receipt["code"] == "REVIEW_BLOCKED", (
            "T150: the " + name + " review carries " + repr(receipt["code"])
        )
        assert receipt["reason"] == want, (
            "T150: the " + name + " review reasons " + repr(receipt["reason"]) + ", want " + repr(want)
        )
        document = document_of(ctx["run"])
        assert document["state"] == "review-open", (
            "T150: the " + name + " review left " + repr(document["state"])
        )
        sealed = document["review"]
        assert sealed["verdict"] is None and sealed["gate"] is None and sealed["workDir"] is None, (
            "T150: the " + name + " review sealed " + repr(sealed)
        )
    write_json(os.path.join(work, "items.json"), dict(clean, confirmations=[good]))
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-9")
    assert status == 0, (
        "T150: the corrected review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "review-clean", (
        "T150: the corrected review left " + repr(document_of(ctx["run"])["state"])
    )


def printed_code(output):
    """The code the receipt one command printed carries, or the fact that it printed none."""
    try:
        document = json.loads(output)
    except ValueError:
        return "no receipt in " + repr(output)
    if isinstance(document, dict) and isinstance(document.get("receipts"), list):
        document = document["receipts"][-1]
    try:
        return document["code"]
    except (KeyError, TypeError):
        return "no receipt in " + repr(output)


def test_a_repair_is_contained_by_the_goal_as_well_as_its_step(run, tmp_path):
    """atelier workflow T186: a repair is contained by the goal as well as its step"""
    base = str(tmp_path)
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    check = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000}
    area = "skills/coding/pablo-atelier/scripts"
    step_area = area + "/handlers"
    forbidden = area + "/atelier_machine.py"
    goal_text = (
        "# Goal: the repair of a workflow case\n"
        "\n"
        "A workflow case repairs one step inside the goal this document declares.\n"
        "\n"
        "```atelier-goal\n"
        + json.dumps(
            {
                "areaScope": [area],
                "forbiddenPaths": [forbidden],
                "check": check,
                "successCriteria": [
                    {
                        "id": "SC-1",
                        "observation": "a repair stays inside the goal and off its forbidden paths",
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n```\n"
    )
    goal_bytes = goal_text.encode("utf-8")
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal_bytes)
    plan = approved_plan(plan_step_line(1, where=step_area))
    goal_sha256 = hashlib.sha256(goal_bytes).hexdigest()

    def step_document(outside):
        """One step of the sealed plan, with the paths the case hands it."""
        return {"repo": "repo", "allowedPaths": [outside], "contextPaths": []}

    run_id = "run-workflow"
    request_path = os.path.join(base, "request.json")
    write_json(
        request_path,
        {
            "schemaVersion": 4,
            "runId": run_id,
            "approvedPlan": {
                "sha256": hashlib.sha256(plan).hexdigest(),
                "goalSha256": goal_sha256,
            },
            "steps": [step_document(step_area)],
            "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
            "planQuestions": [],
            "operations": [],
        },
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    status, output, error = call(
        run,
        run_dir,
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
    assert status == 0, (
        "T186: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )

    # The review that opens a repair cycle belongs to another seam: the case seals the
    # state the cycle opens from, the round it repairs, and drives the repair itself.
    document = document_of(run_dir)
    document["state"] = "review-recorded"
    document["review"] = {"round": 1, "gate": "blocked", "findings": []}
    write_json(os.path.join(run_dir, "run.json"), document)
    status, output, error = change(run, run_dir, "repair-open", request_id="P-1")
    assert status == 0, (
        "T186: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )

    def repair_plan(outside):
        """The repair plan of one case: its line declares the paths its manifest hands over."""
        return approved_plan(
            plan_step_line(
                1,
                action="raise the finding the review reported",
                dispatch="mode: tdd",
                covers="M1",
                seam="S6 workflow-transitions",
                tests="T34",
                where=", ".join(outside),
            )
        )

    def repair_manifest(outside):
        """The repair manifest of the one sealed step, staged where the repair cycle reserves it."""
        repair = repair_plan((outside,))
        staged_repair_plan_file = staging_path({"run": run_dir}, "repair", "plan.md")
        os.makedirs(os.path.dirname(staged_repair_plan_file), exist_ok=True)
        with open(staged_repair_plan_file, "wb") as handle:
            handle.write(repair)
        return staged_json(
            {"run": run_dir},
            {
                "schemaVersion": 4,
                "runId": run_id,
                "approvedPlan": {
                    "sha256": hashlib.sha256(repair).hexdigest(),
                    "goalSha256": goal_sha256,
                },
                "steps": [step_document(outside)],
                "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
                "planQuestions": [],
                "operations": [],
                "resolvedFindings": [],
            },
            "repair",
            "manifest.json",
        )

    def staged_repair_plan(outside):
        """Stage the repair plan of one case where the repair cycle reserves it."""
        return staging_path({"run": run_dir}, "repair", "plan.md")

    # A repair inside the goal area that writes a goal forbidden path.
    forbidden_manifest = repair_manifest(forbidden)
    status, output, error = change(
        run,
        run_dir,
        "repair-start",
        "--plan",
        staged_repair_plan(forbidden),
        "--manifest",
        forbidden_manifest,
        request_id="Q-1",
    )
    assert status == 1, (
        "T186: the forbidden repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
        "T186: the forbidden repair carries " + repr(printed_code(output))
    )
    assert "pathForbidden" in json.loads(output)["reason"], (
        "T186: the forbidden repair reasons " + repr(json.loads(output)["reason"])
    )
    assert document_of(run_dir)["state"] == "repair-open", (
        "T186: the forbidden repair left " + repr(document_of(run_dir)["state"])
    )

    # A repair inside the sealed step area whose step declares a check of its own.
    changed_manifest = repair_manifest(step_area + "/atelier_kernel.py")
    declared_manifest = read_json(changed_manifest)
    declared_manifest["steps"][0]["check"] = {
        "argv": ["python3", "-W", "error", "-V"],
        "cwd": ".",
        "timeoutMs": 30000,
    }
    write_json(changed_manifest, declared_manifest)
    status, output, error = change(
        run,
        run_dir,
        "repair-start",
        "--plan",
        staged_repair_plan(step_area + "/atelier_kernel.py"),
        "--manifest",
        changed_manifest,
        request_id="Q-2",
    )
    assert status == 1, (
        "T186: the changed repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T186: the changed repair carries " + repr(printed_code(output))
    )
    assert "step 1 carries the unknown field: check" in json.loads(output)["reason"], (
        "T186: the changed repair reasons " + repr(json.loads(output)["reason"])
    )
    assert document_of(run_dir)["state"] == "repair-open", (
        "T186: the changed repair left " + repr(document_of(run_dir)["state"])
    )

    # A repair contained by the goal, but leaving the sealed plan and refactor union.
    widened_manifest = repair_manifest(area + "/other.py")
    status, output, error = change(
        run,
        run_dir,
        "repair-start",
        "--plan",
        staged_repair_plan(area + "/other.py"),
        "--manifest",
        widened_manifest,
        request_id="Q-3",
    )
    assert status == 1, (
        "T186: the widened repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
        "T186: the widened repair carries " + repr(printed_code(output))
    )
    assert "the repair manifest leaves the sealed plan and refactor" in json.loads(output)["reason"], (
        "T186: the widened repair reasons " + repr(json.loads(output)["reason"])
    )
    assert document_of(run_dir)["state"] == "repair-open", (
        "T186: the widened repair left " + repr(document_of(run_dir)["state"])
    )


def test_a_plan_of_three_steps_dispatches_three_implementers_in_order(run, tmp_path):
    """atelier workflow T187: a plan of three steps dispatches three implementers in order"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src",), ("src",), ("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T187: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)

    # The first step opens from baselined and seals its own number.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T187: the first step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert output.splitlines()[-1] == ctx["dispatch"], (
        "T187: the first step printed " + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["attempts"]["implementation"] == 1, (
        "T187: the first step moved the counter to " + repr(document["attempts"])
    )
    assert document["attempt"]["number"] == 1 and document["attempt"]["steps"][0]["number"] == 1, (
        "T187: the first attempt is " + repr(document["attempt"])
    )
    assert document["attempt"]["baseHead"] == ctx["head"], (
        "T187: the first attempt measures from " + repr(document["attempt"]["baseHead"])
    )
    staged_report(ctx, 1)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    refuse_commit(ctx["repo"])
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 1, "T187: the close that cannot commit exited " + str(status) + ": " + repr(output)

    # No second step opens while the first one carries no commit receipt.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-3")
    assert status == 1, "T187: the second step before the commit exited " + str(status) + ": " + repr(output)
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T187: the second step before the commit carries " + repr(printed_code(output))
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded" and document["attempts"]["implementation"] == 1, (
        "T187: the refused second step left "
        + repr(document["state"])
        + " and "
        + repr(document["attempts"])
    )
    assert document["attempt"]["steps"][0]["number"] == 1, (
        "T187: the refused second step sealed " + repr(document["attempt"])
    )

    # After the commit of the first step, the second one opens on an attempt of its own.
    refuse_commit(ctx["repo"], blocked=False)
    committed = commit_attempt(run, ctx, "WF-COMMIT-S1")
    document = document_of(ctx["run"])
    assert document["attempt"]["commitReceipt"] == "WF-COMMIT-S1/commit/repo", (
        "T187: the commit of the first step registered " + repr(document["attempt"]["commitReceipt"])
    )
    assert document["repos"][0]["head"] == committed, (
        "T187: the commit of the first step left the head " + repr(document["repos"][0]["head"])
    )

    # A step beyond the next one in the sealed order never opens.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "3", request_id="I-4")
    assert status == 1, "T187: the third step out of order exited " + str(status) + ": " + repr(output)
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T187: the third step out of order carries " + repr(printed_code(output))
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-5")
    assert status == 0, "T187: the second step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-open", "T187: the second step left " + repr(document["state"])
    assert document["attempts"]["implementation"] == 2, (
        "T187: the second step moved the counter to " + repr(document["attempts"])
    )
    assert document["attempt"]["number"] == 2 and document["attempt"]["steps"][0]["number"] == 2, (
        "T187: the second attempt is " + repr(document["attempt"])
    )
    assert document["attempt"]["baseHead"] == committed, (
        "T187: the second attempt measures from " + repr(document["attempt"]["baseHead"])
    )

    # The second step is recorded, guarded and committed on the same loop.
    staged_report(ctx, 2)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 2\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-S2")
    assert status == 0, "T187: the guard of the second step exited " + str(status) + ": " + repr(output)
    second = git(ctx["repo"], "rev-parse", "HEAD")
    assert second != committed, "T187: the second commit left the head at " + repr(second)

    # The third step opens, is recorded, guarded and committed, and the plan is walked whole.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "3", request_id="I-7")
    assert status == 0, "T187: the third step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(ctx["run"])
    assert document["attempts"]["implementation"] == 3, (
        "T187: the third step moved the counter to " + repr(document["attempts"])
    )
    assert document["attempt"]["number"] == 3 and document["attempt"]["baseHead"] == second, (
        "T187: the third attempt is " + repr(document["attempt"])
    )
    staged_report(ctx, 3)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 3\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-S3")
    assert status == 0, "T187: the guard of the third step exited " + str(status) + ": " + repr(output)
    third = git(ctx["repo"], "rev-parse", "HEAD")
    assert third != second, "T187: the third commit left the head at " + repr(third)
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T187: the last commit left " + repr(document["state"])
    assert document["attempts"] == {
        "implementation": 3,
        "repair": 0,
        "review": 0,
        "decision": 1,
    }, "T187: the plan of three steps left the counters at " + repr(document["attempts"])

    # A fourth step is not in the sealed plan.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "4", request_id="I-9")
    assert status == 1, "T187: the fourth step exited " + str(status) + ": " + repr(output)
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T187: the fourth step carries " + repr(printed_code(output))
    )
    assert document_of(ctx["run"])["attempts"]["implementation"] == 3, (
        "T187: the fourth step moved the counter to "
        + repr(document_of(ctx["run"])["attempts"]["implementation"])
    )


def test_each_step_is_guarded_and_committed_on_its_own_measured_paths(run, tmp_path):
    """atelier workflow T188: each step is guarded and committed on its own measured paths"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src/one.py",), ("src/two.py",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T188: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)

    # The first step writes its own path, and its commit holds exactly that path.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T188: the first step exited " + str(status) + ": " + repr(output)
    staged_report(ctx, 1)
    with open(os.path.join(ctx["repo"], "src", "one.py"), "w", encoding="utf-8") as handle:
        handle.write("def one():\n    return 1\n")
    first = commit_attempt(run, ctx, "WF-COMMIT-S1")
    committed_paths = git(ctx["repo"], "diff-tree", "--no-commit-id", "--name-only", "-r", first)
    assert committed_paths == "src/one.py", "T188: the first commit holds " + repr(committed_paths)

    # The second step measures from the commit of the first one and only against its own ticket.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-3")
    assert status == 0, "T188: the second step exited " + str(status) + ": " + repr(output)
    document = document_of(ctx["run"])
    assert document["attempt"]["baseHead"] == first, (
        "T188: the second attempt measures from " + repr(document["attempt"]["baseHead"])
    )
    assert document["attempt"]["steps"][0]["number"] == 2, (
        "T188: the second attempt sealed " + repr(document["attempt"]["steps"])
    )
    staged_report(ctx, 2)
    with open(os.path.join(ctx["repo"], "src", "two.py"), "w", encoding="utf-8") as handle:
        handle.write("def two():\n    return 2\n")
    with open(os.path.join(ctx["repo"], "src", "three.py"), "w", encoding="utf-8") as handle:
        handle.write("def three():\n    return 3\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-2")
    assert status == 1, "T188: the widened guard exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", (
        "T188: the widened guard carries " + repr(receipt["code"])
    )
    assert receipt["paths"] == ["src/three.py"], "T188: the widened guard blames " + repr(receipt["paths"])
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", (
        "T188: the widened guard left " + repr(document["state"])
    )

    # Without the path its ticket does not allow, the second commit holds only the second path.
    os.unlink(os.path.join(ctx["repo"], "src", "three.py"))
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-S2")
    assert status == 0, "T188: the guard of the second step exited " + str(status) + ": " + repr(output)
    second = git(ctx["repo"], "rev-parse", "HEAD")
    committed_paths = git(ctx["repo"], "diff-tree", "--no-commit-id", "--name-only", "-r", second)
    assert committed_paths == "src/two.py", "T188: the second commit holds " + repr(committed_paths)


def test_review_start_waits_for_every_sealed_step_to_be_committed(run, tmp_path):
    """atelier workflow T189: review-start waits for every sealed step to be committed"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src",), ("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T189: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)

    # One committed step of two leaves the review closed.
    first = implementation(run, ctx, step=1)
    document = document_of(ctx["run"])
    assert document["attempts"]["implementation"] == 1, (
        "T189: the first step moved the counter to " + repr(document["attempts"])
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 1, "T189: the early review exited " + str(status) + ": " + repr(output)
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T189: the early review carries " + repr(printed_code(output))
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded" and document["review"] is None, (
        "T189: the early review left " + repr(document["state"]) + " and " + repr(document["review"])
    )
    assert document["attempts"]["review"] == 0, (
        "T189: the early review moved the counter to " + repr(document["attempts"])
    )

    # After the last sealed step is committed, one round reads the whole plan.
    last = implementation(run, ctx, step=2)
    assert last != first, "T189: the second commit left the head at " + repr(last)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T189: the review of the whole plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", "T189: the review left " + repr(document["state"])
    review = document["review"]
    assert review["round"] == 1, "T189: the review of the whole plan is round " + repr(review["round"])
    assert review["base"] == ctx["head"], "T189: the sealed base is " + repr(review["base"])
    assert review["head"] == last, "T189: the sealed head is " + repr(review["head"])
    assert review["objective"] == ctx["head"] + ".." + last, (
        "T189: the review of the whole plan names " + repr(review["objective"])
    )
    assert review["confirms"] == [], "T189: round 1 confirms " + repr(review["confirms"])


def test_one_review_round_covers_the_whole_plan_and_the_single_repair_spends_the_budget(run, tmp_path):
    """atelier workflow T190: one review round covers the whole plan and the single repair spends the budget"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src",), ("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T190: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    commits = [implementation(run, ctx, step=1), implementation(run, ctx, step=2)]
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T190: the single review of the plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )

    # One round, over the whole plan: the range of the two committed steps.
    document = document_of(ctx["run"])
    review = document["review"]
    assert review["round"] == 1, "T190: the review of the plan is round " + repr(review["round"])
    assert review["base"] == ctx["head"], "T190: the sealed base is " + repr(review["base"])
    assert review["head"] == commits[-1], "T190: the sealed head is " + repr(review["head"])
    assert review["objective"] == ctx["head"] + ".." + commits[-1], (
        "T190: the single round names " + repr(review["objective"])
    )
    assert review["confirms"] == [], "T190: the single round confirms " + repr(review["confirms"])

    for cycle in range(2):
        round_number = cycle + 1
        document = document_of(ctx["run"])
        assert document["state"] == "review-open", (
            "T190: round " + str(round_number) + " opened from " + repr(document["state"])
        )
        items_document = confirming(
            "workflow-items-block.json",
            [confirmation_row(finding) for finding in document["review"]["confirms"]],
        )
        work = review_work(ctx, round_number, items_document, base=document["review"]["rangeBase"])
        status, output, error = change(
            run, ctx["run"], "review-record", "--work", work, request_id="W-" + str(round_number)
        )
        assert status == 0, (
            "T190: round " + str(round_number) + " exited " + str(status) + ": " + repr(output)
        )
        document = document_of(ctx["run"])
        assert document["state"] == "review-recorded", (
            "T190: round " + str(round_number) + " left " + repr(document["state"])
        )
        assert document["review"]["gate"] == "blocked", (
            "T190: round " + str(round_number) + " recorded " + repr(document["review"]["gate"])
        )
        if cycle == 0:
            commits.append(repair_cycle(run, ctx, base, round_number))
            document = document_of(ctx["run"])
            assert document["attempts"]["repair"] == 1, (
                "T190: the repair counter is " + repr(document["attempts"]["repair"])
            )
            status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
            assert status == 0, (
                "T190: the round after the repair exited "
                + str(status)
                + ": "
                + repr(output)
            )
        else:
            # The second blocked pass spends nothing more: the single repair cycle is gone.
            status, output, error = change(run, ctx["run"], "repair-open", request_id="P-2")
            assert status == 1, (
                "T190: the second repair cycle exited " + str(status) + ": " + repr(output)
            )
            assert json.loads(output)["code"] == "INVALID_TRANSITION", (
                "T190: the second repair cycle carries " + repr(json.loads(output)["code"])
            )
            assert document["attempts"] == {"implementation": 2, "repair": 1, "review": 2, "decision": 1}, (
                "T190: the blocked second pass left the counters at " + repr(document["attempts"])
            )
            assert document["verdict"] is None, (
                "T190: the blocked second pass left the verdict " + repr(document["verdict"])
            )
            assert document["state"] == "review-recorded", (
                "T190: the blocked second pass left " + repr(document["state"])
            )

    assert len(commits) == 3, "T190: the two steps and the single repair made " + repr(len(commits)) + " commits"


def test_the_repair_manifest_declares_the_steps_it_seals(run, tmp_path):
    """atelier workflow T191: the repair manifest declares the steps it seals"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src",), ("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T191: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    for step in (1, 2):
        implementation(run, ctx, step=step)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T191: the review of the whole plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T191: the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T191: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)

    # The manifest names both steps of the plan and repair-start seals both of them.
    manifest = repair_manifest(
        run,
        ctx,
        numbers=(1, 2),
        declared=[(("src/example.py",), ()), (("src/other.py",), ())],
    )
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src/example.py",), ("src/other.py",)]),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 0, "T191: repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T191: the declared repair left " + repr(document["state"])
    )
    sealed = document["attempt"]["steps"]
    assert [step["number"] for step in sealed] == [1, 2], (
        "T191: the repair sealed " + repr(sealed)
    )

    # One report for two sealed steps is refused and seals nothing.
    repair_reports(ctx, 1)
    status, output, error = change(run, ctx["run"], "step-close", request_id="X-1")
    assert status == 1, "T191: the one-report repair exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "TICKET_INVALID", (
        "T191: the one-report repair carries " + repr(receipt["code"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T191: the one-report repair left " + repr(document["state"])
    )
    assert document["attempt"]["reportSha256s"] == [], (
        "T191: the one-report repair sealed " + repr(document["attempt"]["reportSha256s"])
    )

    # One report per sealed step is accepted.
    reports = repair_reports(ctx, 2)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 7\n")
    with open(os.path.join(ctx["repo"], "src", "other.py"), "w", encoding="utf-8") as handle:
        handle.write("def other():\n    return 8\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="X-2")
    assert status == 0, (
        "T191: the two-report repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", (
        "T191: the two-report repair left " + repr(document["state"])
    )
    assert len(document["attempt"]["reportSha256s"]) == 2, (
        "T191: the two-report repair sealed " + repr(document["attempt"]["reportSha256s"])
    )


def test_the_guard_refuses_a_change_to_a_goal_forbidden_path(run, tmp_path):
    """atelier workflow T200: the guard refuses a change to a goal forbidden path"""
    base = str(tmp_path)
    ctx = open_run(run, base, allowed=("src/one.py",), area=("src",))

    # The pair the guard has to measure is a step whose directory holds a goal forbidden
    # path, and init refuses that pair, so the case writes it into the run document.
    document = document_of(ctx["run"])
    goal = goal_bytes(("src",), ("python3", "-V"), forbidden=("src/forbidden.py",))
    document["goalText"] = goal.decode("utf-8")
    document["goalSha256"] = hashlib.sha256(goal).hexdigest()
    document["coverageDecision"]["goalSha256"] = document["goalSha256"]
    widened_plan = approved_plan(plan_step_line(1, where="src"))
    document["approvedPlanText"] = widened_plan.decode("utf-8")
    document["approvedPlanSha256"] = hashlib.sha256(widened_plan).hexdigest()
    document["coverageDecision"]["planSha256"] = document["approvedPlanSha256"]
    document["request"]["steps"][0]["allowedPaths"] = ["src"]
    document["requestSha256"] = machine.request_sha256(document["request"])
    write_json(os.path.join(ctx["run"], "run.json"), document)

    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T200: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T200: the step exited " + str(status) + ": " + repr(output)
    staged_report(ctx, 1)

    # A change to the path the goal forbids is refused, whatever directory the step allows.
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "forbidden.py"), "w", encoding="utf-8") as handle:
        handle.write("def forbidden():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 1, (
        "T200: the forbidden guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", (
        "T200: the forbidden guard carries " + repr(receipt["code"])
    )
    assert "the goal forbids" in receipt["reason"], (
        "T200: the forbidden guard reasons " + repr(receipt["reason"])
    )
    assert receipt["paths"] == ["src/forbidden.py"], (
        "T200: the forbidden guard blames " + repr(receipt["paths"])
    )
    assert document_of(ctx["run"])["state"] == "implementation-recorded", (
        "T200: the forbidden guard left " + repr(document_of(ctx["run"])["state"])
    )

    # The same step accepts a change to a path of its directory the goal does not forbid.
    os.unlink(os.path.join(ctx["repo"], "src", "forbidden.py"))
    with open(os.path.join(ctx["repo"], "src", "one.py"), "w", encoding="utf-8") as handle:
        handle.write("def one():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-2")
    assert status == 0, (
        "T200: the allowed guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "guarded", (
        "T200: the allowed guard left " + repr(document_of(ctx["run"])["state"])
    )


def test_a_two_step_plan_with_its_own_paths_verifies_over_the_whole_plan_scope(run, tmp_path):
    """atelier workflow T201: a two-step plan with its own paths verifies over the whole plan scope"""
    base = str(tmp_path)
    ctx = two_step_plan_commits(run, base, "T201")

    # The one review round of the whole plan is clean.
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T201: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-clean.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T201: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "review-clean", (
        "T201: the clean review left " + repr(document_of(ctx["run"])["state"])
    )

    # The verification measures the whole committed range against the whole sealed plan.
    status, output, error = change(run, ctx["run"], "verify", request_id="W-2")
    assert status == 0, (
        "T201: the verification exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    verified = json.loads(output)
    assert verified["outcome"] == "advanced" and verified["code"] is None, (
        "T201: the verification receipt is " + repr(verified)
    )
    assert verified["paths"] == ["src/one.py", "src/two.py"], (
        "T201: the verification measured " + repr(verified["paths"])
    )
    entries = {entry["name"]: entry for entry in verified["guard"]["checks"]}
    assert entries["path-policy"]["status"] == "passed", (
        "T201: the path policy entry is " + repr(entries["path-policy"])
    )
    assert entries["path-policy"]["detail"].startswith("2 committed file(s)"), (
        "T201: the path policy entry is " + repr(entries["path-policy"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "verified", "T201: the verification left " + repr(document["state"])
    assert document["verdict"] == "verified", (
        "T201: the verification left the verdict " + repr(document["verdict"])
    )


def test_the_close_refuses_a_step_the_open_attempt_does_not_seal(run, tmp_path):
    """atelier workflow T210: the close refuses a step the open attempt does not seal"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T210: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, "T210: the step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(
        run, ctx["run"], "step-close", "--step", "2", request_id="I-2"
    )
    assert status == 1, (
        "T210: the mismatched step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "INVALID_TRANSITION", (
        "T210: the mismatched step carries " + repr(receipt["code"])
    )
    assert "step 1" in receipt["reason"] and "step 2" in receipt["reason"], (
        "T210: the mismatched step reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["attempt"]["reportSha256s"] == [], (
        "T210: the mismatched step sealed " + repr(document["attempt"]["reportSha256s"])
    )
    assert document["state"] == "implementation-open", (
        "T210: the mismatched step left " + repr(document["state"])
    )


def test_review_start_refuses_a_guarded_attempt_with_no_commit_receipt(run, tmp_path):
    """atelier workflow T211: review-start refuses a guarded attempt with no commit receipt"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T211: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, "T211: the step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    refuse_commit(ctx["repo"])
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 1, "T211: the close that cannot commit exited " + str(status) + ": " + repr(output)
    refuse_commit(ctx["repo"], blocked=False)
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", (
        "T211: the passing guard left " + repr(document["state"])
    )
    assert not document["attempt"].get("commitReceipt"), (
        "T211: the attempt already carries a commit receipt: " + repr(document["attempt"])
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 1, (
        "T211: review-start without a commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "INVALID_TRANSITION", (
        "T211: review-start without a commit carries " + repr(receipt["code"])
    )
    document = document_of(ctx["run"])
    assert document["review"] is None, "T211: review-start without a commit sealed " + repr(document["review"])
    assert document["attempts"]["review"] == 0, (
        "T211: review-start without a commit counted " + repr(document["attempts"]["review"])
    )


def test_repair_start_seals_a_manifest_naming_a_step_the_sealed_plan_does_not_carry(
    run, tmp_path
):
    """atelier workflow T212: repair-start seals a manifest naming a step the sealed plan does not carry while its paths stay in the union"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src",), ("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T212: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    for step in (1, 2):
        implementation(run, ctx, step=step)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, "T212: the review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T212: the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T212: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    manifest = repair_manifest(
        run,
        ctx,
        numbers=(1, 2, 3),
        declared=[
            (("src/example.py",), ()),
            (("src/other.py",), ()),
            (("src/third.py",), ()),
        ],
    )
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(
            ctx, 3, paths=[("src/example.py",), ("src/other.py",), ("src/third.py",)]
        ),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 0, (
        "T212: the three-step repair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T212: the three-step repair left " + repr(document["state"])
    )
    sealed = document["attempt"]["steps"]
    assert [step["number"] for step in sealed] == [1, 2, 3], (
        "T212: the three-step repair sealed " + repr(sealed)
    )
    assert sealed[2]["ticket"]["allowedPaths"] == ["src/third.py"], (
        "T212: the step the sealed plan does not carry allows "
        + repr(sealed[2]["ticket"]["allowedPaths"])
    )


def blocking_reviews(run, ctx, base, cycles, allowed=("src",)):
    """Record `cycles` blocking reviews with one repair cycle after each, then one more blocking review."""
    for number in range(1, cycles + 2):
        document = document_of(ctx["run"])
        items = confirming(
            "workflow-items-block.json",
            [confirmation_row(finding) for finding in document["review"]["confirms"]],
        )
        work = review_work(ctx, number, items, base=document["review"]["rangeBase"])
        status, output, error = change(
            run, ctx["run"], "review-record", "--work", work, request_id="W-" + str(number)
        )
        if number > cycles:
            return status, output, error
        assert status == 0, (
            "the blocking review " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        repair_cycle(run, ctx, base, number, allowed)
        status, output, error = change(
            run, ctx["run"], "review-start", request_id="V-" + str(number + 1)
        )
        assert status == 0, (
            "the review after repair "
            + str(number)
            + " exited "
            + str(status)
            + ": "
            + repr(output)
        )


def test_the_blocked_second_pass_leaves_the_run_open_at_review_recorded(run, tmp_path):
    """atelier workflow T229: the blocked second pass leaves the run open at review-recorded"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    status, output, error = blocking_reviews(run, ctx, base, cycles=1)
    assert status == 0, (
        "T229: the blocked second pass exited " + str(status) + ": " + repr(output)
    )
    receipt = json.loads(output)
    assert receipt["code"] is None, (
        "T229: the blocked second pass carries " + repr(receipt["code"])
    )
    assert receipt["outcome"] == "advanced", (
        "T229: the blocked second pass is " + repr(receipt["outcome"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded", (
        "T229: the blocked second pass left the run in " + repr(document["state"])
    )
    assert document["verdict"] is None, (
        "T229: the blocked second pass left the verdict " + repr(document["verdict"])
    )
    assert document["review"]["gate"] == "blocked", (
        "T229: the blocked second pass recorded the gate " + repr(document["review"]["gate"])
    )
    assert document["review"]["findings"] == [
        {
            "round": 2,
            "repo": "repo",
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:1-2",
            "title": "the fixture finding",
        }
    ], "T229: the blocked second pass sealed " + repr(document["review"].get("findings"))
    assert document["attempts"]["repair"] == 1, (
        "T229: the blocked second pass left the repair counter at "
        + repr(document["attempts"]["repair"])
    )


def test_a_blocked_second_pass_does_not_verify_without_its_direct_fix(run, tmp_path):
    """atelier workflow T230: a blocked second pass does not verify without its direct fix"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    status, output, error = blocking_reviews(run, ctx, base, cycles=1)
    assert status == 0, (
        "T230: the blocked second pass exited " + str(status) + ": " + repr(output)
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-5")
    assert status == 1, (
        "T230: the verification exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert json.loads(output)["code"] == "INVALID_TRANSITION", (
        "T230: the verification carries " + repr(json.loads(output)["code"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded", (
        "T230: the refused verification left " + repr(document["state"])
    )
    assert document["verdict"] is None, (
        "T230: the refused verification left the verdict " + repr(document["verdict"])
    )
    status, output, error = change(run, ctx["run"], "complete", request_id="W-6")
    assert status == 1, (
        "T230: the closing exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["code"] == "INVALID_TRANSITION", (
        "T230: the closing carries " + repr(json.loads(output)["code"])
    )
    assert document_of(ctx["run"])["state"] == "review-recorded", (
        "T230: the refused closing left " + repr(document_of(ctx["run"])["state"])
    )


def test_the_blocked_second_pass_leaves_no_body_to_project(run, tmp_path):
    """atelier workflow T236: the blocked second pass leaves no body to project"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    status, output, error = blocking_reviews(run, ctx, base, cycles=1)
    assert status == 0, (
        "T236: the blocked second pass exited " + str(status) + ": " + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded" and document["review"]["gate"] == "blocked", (
        "T236: the blocked second pass left "
        + repr(document["state"])
        + " and "
        + repr(document["review"]["gate"])
    )
    assert document["review"]["findings"] == [
        {
            "round": 2,
            "repo": "repo",
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:1-2",
            "title": "the fixture finding",
        }
    ], "T236: the blocked second pass sealed " + repr(document["review"].get("findings"))
    artifacts = machine.linked_artifacts(document)
    assert isinstance(artifacts, machine.Pass), (
        "T236: the blocked run links no readable items.json: " + repr(artifacts)
    )
    built = pr_body.build_pr_body(pr_body.EvidenceBundle(document, artifacts.value))
    assert isinstance(built, pr_body.Failure), (
        "T236: the blocked run projected a body: " + repr(built)
    )
    assert built.code == "INVALID_TRANSITION", (
        "T236: the refused body carries " + repr(built.code)
    )


def test_verify_refuses_a_blocked_first_pass_before_its_repair_cycle(run, tmp_path):
    """atelier workflow T231: verify refuses a blocked first pass before its repair cycle"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T231: the blocking first pass exited " + str(status) + ": " + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded" and document["review"]["gate"] == "blocked", (
        "T231: the blocking first pass left "
        + repr(document["state"])
        + " and "
        + repr(document["review"]["gate"])
    )
    assert document["attempts"]["repair"] == 0, (
        "T231: the blocking first pass spent " + repr(document["attempts"]["repair"])
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-5")
    assert status == 1, (
        "T231: the verification exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["code"] == "INVALID_TRANSITION", (
        "T231: the verification carries " + repr(json.loads(output)["code"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded" and after["verdict"] is None, (
        "T231: the refused verification left "
        + repr(after["state"])
        + " and "
        + repr(after["verdict"])
    )


def test_the_spent_budget_refuses_a_second_repair_cycle_and_a_third_review_round(run, tmp_path):
    """atelier workflow T232: the spent budget refuses a second repair cycle and a third review round"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    status, output, error = blocking_reviews(run, ctx, base, cycles=1)
    assert status == 0, (
        "T232: the blocked second pass exited " + str(status) + ": " + repr(output)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-9")
    assert status == 1, (
        "T232: the second repair cycle exited " + str(status) + ": " + repr(output)
    )
    assert json.loads(output)["code"] == "INVALID_TRANSITION", (
        "T232: the second repair cycle carries " + repr(json.loads(output)["code"])
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-9")
    assert status == 1, (
        "T232: the third review round exited " + str(status) + ": " + repr(output)
    )
    assert json.loads(output)["code"] == "INVALID_TRANSITION", (
        "T232: the third review round carries " + repr(json.loads(output)["code"])
    )
    document = document_of(ctx["run"])
    assert document["attempts"]["repair"] == 1, (
        "T232: the refused cycle moved the repair counter to "
        + repr(document["attempts"]["repair"])
    )
    assert document["attempts"]["review"] == 2, (
        "T232: the refused round moved the review counter to "
        + repr(document["attempts"]["review"])
    )
    assert document["state"] == "review-recorded" and document["review"]["round"] == 2, (
        "T232: the refused round left "
        + repr(document["state"])
        + " and "
        + repr(document["review"]["round"])
    )


def test_a_blocked_second_pass_refuses_a_repair_and_hands_over_to_the_direct_fix(run, tmp_path):
    """atelier workflow T289: a blocked second pass refuses a repair and hands over to the direct fix"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    status, output, error = blocking_reviews(run, ctx, base, cycles=1)
    assert status == 0, (
        "T289: the blocked second pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded" and document["review"]["gate"] == "blocked", (
        "T289: the blocked second pass left "
        + repr(document["state"])
        + " and "
        + repr(document["review"]["gate"])
    )
    assert document["review"]["round"] == 2, (
        "T289: the blocked second pass is round " + repr(document["review"]["round"])
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-2")
    assert status == 1, (
        "T289: the repair of the second pass exited " + str(status) + ": " + repr(output)
    )
    assert json.loads(output)["code"] == "INVALID_TRANSITION", (
        "T289: the repair of the second pass carries " + repr(json.loads(output)["code"])
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-5")
    assert status == 1, (
        "T289: the verification exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["code"] == "INVALID_TRANSITION", (
        "T289: the verification carries " + repr(json.loads(output)["code"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded" and after["verdict"] is None, (
        "T289: the refused repair and verification left "
        + repr(after["state"])
        + " and "
        + repr(after["verdict"])
    )
    assert after["attempts"]["repair"] == 1, (
        "T289: the refused repair left the counter at " + repr(after["attempts"]["repair"])
    )


def test_a_single_repair_cycle_follows_a_blocked_first_pass_and_the_second_pass_reads_the_delta(
    run, tmp_path
):
    """atelier workflow T288: a single repair cycle follows a blocked first pass and the second pass reads only the delta"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T288: the blocking first pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    assert previous["round"] == 1 and previous["gate"] == "blocked", (
        "T288: the first pass sealed round "
        + repr(previous["round"])
        + " and "
        + repr(previous["gate"])
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T288: the single repair cycle exited " + str(status) + ": " + repr(output)
    repaired = repair_commit(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-2")
    assert status == 1, (
        "T288: the second repair cycle exited " + str(status) + ": " + repr(output)
    )
    assert json.loads(output)["code"] == "ATTEMPT_BUDGET_EXHAUSTED", (
        "T288: the second repair cycle carries " + repr(json.loads(output)["code"])
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T288: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    assert sealed["round"] == 2, "T288: the second pass is round " + repr(sealed["round"])
    assert sealed["objective"] == previous["head"] + ".." + repaired and sealed["head"] == repaired, (
        "T288: the second pass reads " + repr(sealed["objective"]) + " at " + repr(sealed["head"])
    )
    assert sealed["confirms"] == [
        {
            "round": 1,
            "repo": "repo",
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:1-2",
            "title": "the fixture finding",
        }
    ], "T288: the second pass confirms " + repr(sealed["confirms"])


def test_a_multi_step_repair_guard_measures_the_diff_against_the_union_of_its_sealed_steps(run, tmp_path):
    """atelier workflow T262: a multi-step repair guard measures the diff against the union of its sealed steps"""
    base = str(tmp_path)
    ctx = two_step_plan_commits(run, base, "T262")
    two_step_repair_sealed(
        run,
        ctx,
        base,
        "T262",
        declared=(
            (("src/one.py",), ()),
            (("src/two.py",), ("notes.txt",)),
        ),
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T262: the sealed repair left " + repr(document["state"])
    )

    # The repair touches both paths of the union and one path no sealed step allows.
    with open(os.path.join(ctx["repo"], "src", "one.py"), "w", encoding="utf-8") as handle:
        handle.write("def one():\n    return 11\n")
    with open(os.path.join(ctx["repo"], "src", "two.py"), "w", encoding="utf-8") as handle:
        handle.write("def two():\n    return 22\n")
    with open(os.path.join(ctx["repo"], "src", "three.py"), "w", encoding="utf-8") as handle:
        handle.write("def three():\n    return 33\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="H-1")
    assert status == 1, "T262: the outside guard exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", (
        "T262: the outside guard carries " + repr(receipt["code"])
    )
    assert "outside allowedPaths" in receipt["reason"], (
        "T262: the outside guard reasons " + repr(receipt["reason"])
    )
    assert receipt["paths"] == ["src/three.py"], (
        "T262: the outside guard blames " + repr(receipt["paths"])
    )
    assert document_of(ctx["run"])["state"] == "repair-recorded", (
        "T262: the outside guard left " + repr(document_of(ctx["run"])["state"])
    )

    # A path a later sealed step declares in its contextPaths is refused too.
    os.unlink(os.path.join(ctx["repo"], "src", "three.py"))
    with open(os.path.join(ctx["repo"], "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the repair changed the notes\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="H-2")
    assert status == 1, "T262: the context guard exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", (
        "T262: the context guard carries " + repr(receipt["code"])
    )
    assert "touches a contextPaths file" in receipt["reason"], (
        "T262: the context guard reasons " + repr(receipt["reason"])
    )
    assert receipt["paths"] == ["notes.txt"], (
        "T262: the context guard blames " + repr(receipt["paths"])
    )
    assert document_of(ctx["run"])["state"] == "repair-recorded", (
        "T262: the context guard left " + repr(document_of(ctx["run"])["state"])
    )

    # The union of the two sealed steps admits both paths and the commit takes exactly them.
    with open(os.path.join(ctx["repo"], "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="H-3")
    assert status == 0, (
        "T262: the union guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["outcome"] == "advanced" and receipt["code"] is None, (
        "T262: the union guard receipt is " + repr(receipt)
    )
    assert receipt["paths"] == ["src/one.py", "src/two.py"], (
        "T262: the union guard measured " + repr(receipt["paths"])
    )
    assert document_of(ctx["run"])["state"] == "guarded", (
        "T262: the union guard left " + repr(document_of(ctx["run"])["state"])
    )
    head = git(ctx["repo"], "rev-parse", "HEAD")
    committed = git(ctx["repo"], "diff-tree", "--no-commit-id", "--name-only", "-r", head)
    assert committed == "src/one.py\nsrc/two.py", (
        "T262: the commit took " + repr(committed)
    )


def test_the_guard_refuses_a_repair_attempt_whose_later_sealed_step_names_no_allowed_path(run, tmp_path):
    """atelier workflow T264: the guard refuses a repair attempt whose later sealed step names no allowed path"""
    base = str(tmp_path)
    ctx = two_step_plan_commits(run, base, "T264")
    two_step_repair_sealed(
        run,
        ctx,
        base,
        "T264",
        declared=(
            (("src/one.py",), ()),
            (("src/two.py",), ()),
        ),
    )
    document = document_of(ctx["run"])
    assert len(document["attempt"]["steps"]) == 2, (
        "T264: the sealed repair holds " + repr(len(document["attempt"]["steps"])) + " sealed steps"
    )

    # The sealed attempt carries a ticket that names no allowed path, and the tree carries one
    # change inside the first sealed step's paths.
    document["attempt"]["steps"][1]["ticket"]["allowedPaths"] = []
    write_json(os.path.join(ctx["run"], "run.json"), document)
    with open(os.path.join(ctx["repo"], "src", "one.py"), "w", encoding="utf-8") as handle:
        handle.write("def one():\n    return 11\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="H-1")
    assert status == 2, "T264: the guard exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)
    assert receipt["error"]["code"] == "STORE_INCONSISTENT", (
        "T264: the guard carries " + repr(receipt["error"]["code"])
    )
    assert receipt["error"]["detail"] == "the sealed ticket names no allowed path", (
        "T264: the guard details " + repr(receipt["error"]["detail"])
    )
    assert document_of(ctx["run"])["state"] == "repair-recorded", (
        "T264: the guard left " + repr(document_of(ctx["run"])["state"])
    )


def test_the_refactor_stage_seals_the_selector_of_the_committed_range(run, tmp_path):
    """atelier workflow T272: the refactor stage seals the selector of the committed range"""
    base = str(tmp_path)
    ctx = two_step_plan_commits(run, base, "T272")
    head = git(ctx["repo"], "rev-parse", "HEAD")
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T272: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["requested"] == "refactor-open" and receipt["code"] is None, (
        "T272: the receipt reads " + repr(receipt)
    )
    document = status_document(run, ctx)
    assert document["state"] == "refactor-open", (
        "T272: the stage left the run in " + repr(document["state"])
    )
    stage = document["refactor"]
    assert stage["diffSpec"] == ctx["head"] + ".." + head, (
        "T272: the stage sealed the selector " + repr(stage["diffSpec"])
    )
    assert stage["dir"] == os.path.join(os.path.realpath(ctx["run"]), "refactor"), (
        "T272: the stage sealed the directory " + repr(stage["dir"])
    )
    assert os.path.isdir(stage["dir"]), (
        "T272: the stage did not create the directory " + repr(stage["dir"])
    )
    assert stage["baseHead"] == head, (
        "T272: the stage sealed the head " + repr(stage["baseHead"])
    )
    assert stage["status"] == "open", "T272: the stage sealed " + repr(stage["status"])
    assert (
        stage["candidates"] is None
        and stage["decision"] is None
        and stage["selection"] is None
        and stage["planSha256"] is None
    ), "T272: the stage sealed " + repr(stage)


def test_an_empty_candidate_block_closes_the_refactor_stage_and_admits_the_review(
    run, tmp_path
):
    """atelier workflow T273: an empty candidate block closes the refactor stage and admits the review"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T273: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    block = candidates_file(ctx, [])
    status, output, error = change(
        run, ctx["run"], "refactor-decide", "--pass", "1", "--candidates", block, request_id="F-2"
    )
    assert status == 0, (
        "T273: refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "guarded", (
        "T273: the empty block left the run in " + repr(document["state"])
    )
    assert document["refactor"]["status"] == "empty", (
        "T273: the empty block sealed " + repr(document["refactor"])
    )
    assert document["refactor"]["candidates"] == [], (
        "T273: the empty block sealed " + repr(document["refactor"]["candidates"])
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T273: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "review-open" and document["review"]["round"] == 1, (
        "T273: the review left the run in " + repr(document["state"])
    )
    assert document["review"]["objective"] == ctx["head"] + ".." + ctx["commit"], (
        "T273: the review reads " + repr(document["review"]["objective"])
    )


def test_the_refactor_stage_never_opens_after_a_repair(run, tmp_path):
    """atelier workflow T274: the refactor stage never opens after a repair"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T274: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "review-recorded", (
        "T274: the blocked first pass left " + repr(document["state"])
    )
    before = document["refactor"]
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-9")
    assert status == 1, (
        "T274: refactor-open over a recorded review exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T274: refactor-open over a recorded review carries " + repr(printed_code(output))
    )
    repair_cycle(run, ctx, base, 1)
    document = status_document(run, ctx)
    assert document["state"] == "guarded", (
        "T274: the repair left the run in " + repr(document["state"])
    )
    assert document["attempts"]["review"] == 1, (
        "T274: the repair left " + repr(document["attempts"])
    )
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-10")
    assert status == 1, (
        "T274: refactor-open after a repair exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T274: refactor-open after a repair carries " + repr(printed_code(output))
    )
    document = status_document(run, ctx)
    assert document["state"] == "guarded" and document["refactor"] == before, (
        "T274: the refused stage left the run in "
        + repr(document["state"])
        + " with "
        + repr(document["refactor"])
    )


def test_the_refactor_stage_opens_once_between_the_last_committed_step_and_the_review(
    run, tmp_path
):
    """atelier workflow T275: the refactor stage opens once between the last committed step and the review"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T275: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    stage = document["refactor"]
    assert document["state"] == "refactor-open", (
        "T275: the stage left the run in " + repr(document["state"])
    )
    assert stage["dir"] and stage["diffSpec"] and stage["baseHead"], (
        "T275: the stage sealed " + repr(stage)
    )
    block = candidates_file(ctx, [])
    status, output, error = change(
        run, ctx["run"], "refactor-decide", "--pass", "1", "--candidates", block, request_id="F-2"
    )
    assert status == 0, (
        "T275: refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    closed = status_document(run, ctx)["refactor"]
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-3")
    assert status == 1, (
        "T275: the second refactor-open exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T275: the second refactor-open carries " + repr(printed_code(output))
    )
    document = status_document(run, ctx)
    assert document["state"] == "guarded" and document["refactor"] == closed, (
        "T275: the refused stage left the run in "
        + repr(document["state"])
        + " with "
        + repr(document["refactor"])
    )


def test_the_review_refuses_to_open_before_the_refactor_stage_closed(run, tmp_path):
    """atelier workflow T276: the review refuses to open before the refactor stage closed"""
    base = str(tmp_path)
    unopened = committed_run(run, os.path.join(base, "unopened"))
    status, output, error = change(run, unopened["run"], "review-start", request_id="V-1")
    assert status == 1, (
        "T276: the review before the refactor stage exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T276: the review before the refactor stage carries " + repr(printed_code(output))
    )
    document = status_document(run, unopened)
    assert document["state"] == "guarded" and document["review"] is None, (
        "T276: the refused review left the run in "
        + repr(document["state"])
        + " with "
        + repr(document["review"])
    )
    assert document["attempts"]["review"] == 0, (
        "T276: the refused review counted " + repr(document["attempts"])
    )

    opened = committed_run(run, os.path.join(base, "open"))
    status, output, error = change(run, opened["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T276: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rows = [
        {
            "id": "RF-1",
            "category": "duplication",
            "priority": "P1",
            "evidence": "src/example.py:1 repeats the base of the run",
        }
    ]
    candidates_file(opened, rows)
    status, output, error = change(
        run,
        opened["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        staging_path(opened, "refactor", "candidates.json"),
        "--response-file",
        str(FIXTURES / "refactor-response-one-allow-one-deny.json"),
        request_id="F-2",
    )
    assert status == 0, (
        "T276: refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, opened)
    assert document["state"] == "refactor-open", (
        "T276: the sealed candidate block left the run in " + repr(document["state"])
    )
    assert document["refactor"]["status"] == "open", (
        "T276: the sealed candidate block carries " + repr(document["refactor"])
    )
    assert document["refactor"]["candidates"] == rows, (
        "T276: the stage sealed " + repr(document["refactor"]["candidates"])
    )
    status, output, error = change(run, opened["run"], "review-start", request_id="V-1")
    assert status == 1, (
        "T276: the review over an open stage exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T276: the review over an open stage carries " + repr(printed_code(output))
    )
    document = status_document(run, opened)
    assert document["state"] == "refactor-open" and document["review"] is None, (
        "T276: the review over an open stage left the run in "
        + repr(document["state"])
        + " with "
        + repr(document["review"])
    )


def candidate_rows():
    """The two candidate rows a refactor stage seals over the committed range."""
    return [
        {
            "id": "RF-1",
            "category": "duplication",
            "priority": "P1",
            "evidence": "src/example.py:1 repeats the base of the run",
        },
        {
            "id": "RF-2",
            "category": "naming",
            "priority": "P3",
            "evidence": "src/example.py:2 names nothing the plan reads",
        },
    ]


def refactor_sealed(run, ctx, rows, request_id="F", response=None):
    """Open the refactor stage of a guarded run and seal the candidate block its first pass reads."""
    status, output, error = change(
        run, ctx["run"], "refactor-open", request_id=request_id + "-open"
    )
    assert status == 0, (
        "refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    path = candidates_file(ctx, rows)
    arguments = ["--pass", "1", "--candidates", path]
    if response is not None:
        arguments = arguments + ["--response-file", str(FIXTURES / response)]
    status, output, error = change(
        run, ctx["run"], "refactor-decide", *arguments, request_id=request_id + "-detect"
    )
    assert status == 0, (
        "refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return path


def selection_file(ctx):
    """The partition the refactor directory holds, read back from disk."""
    return read_json(os.path.join(ctx["run"], "refactor", "refactor-selection.json"))


def test_the_seat_selects_the_candidate_it_allows_and_leaves_out_the_one_it_denies(run, tmp_path):
    """atelier workflow T278: the seat selects the candidate it allows and leaves out the one it denies"""
    ctx = committed_run(run, str(tmp_path))
    rows = candidate_rows()
    spent = status_document(run, ctx)["attempts"]["decision"]
    refactor_sealed(
        run, ctx, rows, response="refactor-response-one-allow-one-deny.json"
    )
    document = status_document(run, ctx)
    stage = document["refactor"]
    assert stage["selection"] == {"selected": ["RF-1"], "not_selected": ["RF-2"]}, (
        "T278: the seat drew the partition " + repr(stage["selection"])
    )
    assert stage["decision"]["closed"] is True and stage["decision"]["labels"] == {
        "RF-1": "allow",
        "RF-2": "deny",
    }, "T278: the closed decision reads " + repr(stage["decision"])
    assert stage["decision"]["ids"] == ["RF-1", "RF-2"], (
        "T278: the decision names " + repr(stage["decision"]["ids"])
    )
    assert stage["status"] == "open" and document["state"] == "refactor-open", (
        "T278: the selection left the stage in "
        + repr(stage["status"])
        + " and the run in "
        + repr(document["state"])
    )
    assert selection_file(ctx) == stage["selection"], (
        "T278: the refactor directory holds " + repr(selection_file(ctx))
    )
    assert document["attempts"]["decision"] == spent + 1, (
        "T278: the selection spent " + repr(document["attempts"])
    )


def test_the_selection_question_carries_every_sealed_candidate_row_with_its_evidence(run, tmp_path):
    """atelier workflow T279: the selection question carries every sealed candidate row with its evidence"""
    ctx = committed_run(run, str(tmp_path))
    rows = candidate_rows()
    refactor_sealed(run, ctx, rows, response="refactor-response-one-allow-one-deny.json")
    document = status_document(run, ctx)
    escalation = document["refactor"]["decision"]["escalation"]
    assert escalation["stage"] == "authorized", (
        "T279: the closed selection sits at " + repr(escalation["stage"])
    )
    projection = escalation["projections"][0]
    asked = projection["questions"]
    assert sorted(asked) == ["RF-1", "RF-2"], "T279: the seat was asked " + repr(sorted(asked))
    for row in rows:
        instructions = asked[row["id"]]["instructions"]
        for field in ("id", "category", "priority", "evidence"):
            assert row[field] in instructions, (
                "T279: the question of "
                + row["id"]
                + " does not carry "
                + field
                + ": "
                + repr(instructions)
            )
        assert asked[row["id"]]["criteria"] == {
            "allow": "allow when this candidate is worth planning in this run",
            "deny": "deny when this candidate stays out of the refactor plan of this run",
        }, "T279: the criteria of " + row["id"] + " read " + repr(asked[row["id"]]["criteria"])
    assert projection["includedFiles"] == ["refactor-candidates.json"], (
        "T279: the projection holds " + repr(projection["includedFiles"])
    )
    state = json.loads(projection["state"])
    carried = state["diff"]["files"]
    assert [item["path"] for item in carried] == ["refactor-candidates.json"], (
        "T279: the state carries " + repr(carried)
    )
    assert json.loads(carried[0]["patch"]) == rows, (
        "T279: the state carries the block " + repr(carried[0]["patch"])
    )


def test_a_selection_that_keeps_nothing_closes_the_refactor_stage_and_admits_the_review(
    run, tmp_path
):
    """atelier workflow T282: a selection that keeps nothing closes the refactor stage and admits the review"""
    ctx = committed_run(run, str(tmp_path))
    refactor_sealed(run, ctx, candidate_rows(), response="refactor-response-both-denied.json")
    document = status_document(run, ctx)
    stage = document["refactor"]
    assert stage["selection"] == {"selected": [], "not_selected": ["RF-1", "RF-2"]}, (
        "T282: the seat drew the partition " + repr(stage["selection"])
    )
    assert stage["status"] == "empty", (
        "T282: a selection that keeps nothing left the stage " + repr(stage["status"])
    )
    assert document["state"] == "guarded", (
        "T282: the empty selection left the run in " + repr(document["state"])
    )
    assert selection_file(ctx) == {"selected": [], "not_selected": ["RF-1", "RF-2"]}, (
        "T282: the refactor directory holds " + repr(selection_file(ctx))
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T282: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "review-open" and document["review"]["round"] == 1, (
        "T282: the review left the run in " + repr(document["state"])
    )
    assert document["review"]["objective"] == ctx["head"] + ".." + ctx["commit"], (
        "T282: the review reads " + repr(document["review"]["objective"])
    )


def refactor_selected(run, ctx, request_id="F"):
    """Open the refactor stage of a guarded run, seal its candidate block and select one of its rows."""
    refactor_sealed(
        run,
        ctx,
        candidate_rows(),
        request_id=request_id,
        response="refactor-response-one-allow-one-deny.json",
    )
    return ctx


def refactor_manifest(
    run,
    ctx,
    allowed=("src",),
    dispatch="mode: refactor",
    number=1,
    context=(),
    paths=None,
):
    """A refactor manifest of the shape the run request has, staged where the stage reserves it."""
    declared = [tuple(path) for path in (paths or [allowed])]
    plan = refactor_plan_bytes(dispatch, declared)
    return staged_json(
        ctx,
        plan_request(
            hashlib.sha256(plan).hexdigest(),
            ctx["goalSha256"],
            git(ctx["repo"], "rev-parse", "HEAD"),
            [
                intent_step(number + offset, paths_of_step, context=context)
                for offset, paths_of_step in enumerate(declared)
            ],
            (),
            "run-workflow",
        ),
        "refactor",
        "manifest.json",
    )


def test_a_refactor_plan_seals_its_steps_in_the_refactor_mode_only(run, tmp_path):
    """atelier workflow T283: a refactor plan seals its steps in the refactor mode only"""
    ctx = committed_run(run, str(tmp_path))
    refactor_selected(run, ctx)
    plan = staged_refactor_plan(ctx)
    tdd = refactor_manifest(run, ctx, dispatch="mode: tdd")
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, "mode: tdd"),
        "--manifest",
        tdd,
        request_id="F-4",
    )
    assert status == 1, (
        "T283: the tdd refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T283: the tdd refactor plan carries " + repr(printed_code(output))
    )
    document = status_document(run, ctx)
    assert document["state"] == "refactor-open" and document["attempt"]["kind"] == "implementation", (
        "T283: the refused refactor plan left the run in "
        + repr(document["state"])
        + " with "
        + repr(document["attempt"])
    )
    refactoring = refactor_manifest(run, ctx)
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx),
        "--manifest",
        refactoring,
        request_id="F-5",
    )
    assert status == 0, (
        "T283: the refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    attempt = document["attempt"]
    assert document["state"] == "refactor-dispatched", (
        "T283: the refactor plan left the run in " + repr(document["state"])
    )
    assert attempt["kind"] == "refactor" and attempt["number"] == 1, (
        "T283: the refactor attempt reads " + repr(attempt)
    )
    assert attempt["planSha256"] == hashlib.sha256(read_bytes(plan)).hexdigest(), (
        "T283: the refactor attempt carries " + repr(attempt["planSha256"])
    )
    assert attempt["manifestSha256"] == hashlib.sha256(read_bytes(refactoring)).hexdigest(), (
        "T283: the refactor attempt carries " + repr(attempt["manifestSha256"])
    )
    assert document["refactor"]["status"] == "planned", (
        "T283: the refactor stage reads " + repr(document["refactor"])
    )


def test_a_refactor_step_outside_the_union_of_the_sealed_plan_steps_is_refused(run, tmp_path):
    """atelier workflow T284: a refactor step outside the union of the sealed plan steps is refused"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src", "other"), (), [("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T284: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    ctx["commit"] = implementation(run, ctx)
    refactor_selected(run, ctx)
    manifest = refactor_manifest(run, ctx, allowed=("other/x.py",))
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, paths=[("other/x.py",)]),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 1, (
        "T284: the widened refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
        "T284: the widened refactor plan carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "other/x.py" in receipt["reason"], (
        "T284: the widened refactor plan reasons " + repr(receipt["reason"])
    )
    document = status_document(run, ctx)
    assert document["state"] == "refactor-open", (
        "T284: the widened refactor plan left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "implementation", (
        "T284: the widened refactor plan dispatched " + repr(document["attempt"])
    )


def test_a_refactor_step_on_a_goal_forbidden_path_is_refused_whatever_its_union_allows(
    run, tmp_path
):
    """atelier workflow T285: a refactor step on a goal forbidden path is refused whatever its union allows"""
    base = str(tmp_path)
    ctx = open_run(run, base, allowed=("src/one.py",), area=("src",))

    # The pair the refactor plan has to be refused over is a sealed step whose directory holds a
    # goal forbidden path, and init refuses that pair, so the case writes it into the run document.
    document = document_of(ctx["run"])
    goal = goal_bytes(("src",), ("python3", "-V"), forbidden=("src/sealed.py",))
    document["goalText"] = goal.decode("utf-8")
    document["goalSha256"] = hashlib.sha256(goal).hexdigest()
    document["coverageDecision"]["goalSha256"] = document["goalSha256"]
    widened_plan = approved_plan(plan_step_line(1, where="src"))
    document["approvedPlanText"] = widened_plan.decode("utf-8")
    document["approvedPlanSha256"] = hashlib.sha256(widened_plan).hexdigest()
    document["coverageDecision"]["planSha256"] = document["approvedPlanSha256"]
    document["request"]["steps"][0]["allowedPaths"] = ["src"]
    document["requestSha256"] = machine.request_sha256(document["request"])
    write_json(os.path.join(ctx["run"], "run.json"), document)
    ctx["goalSha256"] = document["goalSha256"]

    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T285: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    ctx["commit"] = implementation(run, ctx)
    refactor_selected(run, ctx)
    manifest = refactor_manifest(run, ctx, allowed=("src/sealed.py",))
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, paths=[("src/sealed.py",)]),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 1, (
        "T285: the forbidden refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
        "T285: the forbidden refactor plan carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "pathForbidden" in receipt["reason"], (
        "T285: the forbidden refactor plan reasons " + repr(receipt["reason"])
    )
    assert "src/sealed.py" in receipt["reason"], (
        "T285: the forbidden refactor plan blames " + repr(receipt["reason"])
    )
    document = status_document(run, ctx)
    assert document["state"] == "refactor-open" and document["attempt"]["kind"] == "implementation", (
        "T285: the forbidden refactor plan left the run in "
        + repr(document["state"])
        + " with "
        + repr(document["attempt"])
    )


def test_the_refactor_attempt_is_guarded_and_its_commit_admits_the_review(run, tmp_path):
    """atelier workflow T286: the refactor attempt is guarded and its commit admits the review"""
    ctx = committed_run(run, str(tmp_path))
    refactor_selected(run, ctx)
    manifest = refactor_manifest(run, ctx)
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 0, (
        "T286: the refactor plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n\n\ndef base():\n    return 0\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="WF-COMMIT-R1"
    )
    assert status == 0, (
        "T286: the refactor guard exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "guarded", (
        "T286: the refactor guard left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "refactor", (
        "T286: the guarded attempt reads " + repr(document["attempt"])
    )
    assert document["attempt"]["paths"] == ["src/example.py"], (
        "T286: the refactor guard measured " + repr(document["attempt"]["paths"])
    )
    commit = git(ctx["repo"], "rev-parse", "HEAD")
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T286: the review after the refactor exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "review-open", (
        "T286: the review after the refactor left the run in " + repr(document["state"])
    )
    assert document["review"]["objective"] == ctx["head"] + ".." + commit, (
        "T286: the review reads " + repr(document["review"]["objective"])
    )
    assert document["review"]["confirms"] == [] and document["review"]["round"] == 1, (
        "T286: the first round reads " + repr(document["review"])
    )


def test_a_refactor_plan_that_dispatches_no_step_closes_the_stage(run, tmp_path):
    """atelier workflow T287: a refactor plan that dispatches no step closes the stage"""
    ctx = committed_run(run, str(tmp_path))
    refactor_selected(run, ctx)
    plan = staged_refactor_plan(ctx)
    status, output, error = change(run, ctx["run"], "refactor-plan", "--plan", plan, request_id="F-4")
    assert status == 0, (
        "T287: the stepless refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "guarded", (
        "T287: the stepless refactor plan left the run in " + repr(document["state"])
    )
    assert document["refactor"]["status"] == "empty", (
        "T287: the stepless refactor plan left the stage " + repr(document["refactor"])
    )
    assert document["refactor"]["planSha256"] == hashlib.sha256(read_bytes(plan)).hexdigest(), (
        "T287: the stepless refactor plan sealed " + repr(document["refactor"]["planSha256"])
    )
    assert document["attempt"]["kind"] == "implementation", (
        "T287: the stepless refactor plan dispatched " + repr(document["attempt"])
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T287: the review after the stepless stage exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "review-open" and document["review"]["round"] == 1, (
        "T287: the review left the run in " + repr(document["state"])
    )


def staged_refactor_plan_text(ctx, text):
    """Write one refactor plan text where the refactor stage stages it, and return the path."""
    path = staging_path(ctx, "refactor", "plan.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def test_a_refactor_plan_off_the_plan_output_contract_is_refused_at_the_seal(run, tmp_path):
    """atelier workflow T399: a refactor plan off the plan output contract is refused at the seal"""
    ctx = committed_run(run, str(tmp_path))
    refactor_selected(run, ctx)
    plan = staged_refactor_plan_text(
        ctx,
        "# Refactor plan\n"
        "\n"
        "## TECHNICAL\n"
        "\n"
        "### Contracts (signatures only, no bodies)\n"
        "\n"
        "The refactor publishes no new signature.\n"
        "\n"
        "```atelier-steps\n"
        "```\n",
    )
    status, output, error = change(
        run, ctx["run"], "refactor-plan", "--plan", plan, request_id="F-4"
    )
    assert status == 1, (
        "T399: the refactor plan without the ## PLAN heading exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T399: the refactor plan without the ## PLAN heading carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert receipt["reason"] == (
        "the refactor plan misses the plan output contract: the plan carries no ## PLAN heading"
    ), "T399: the refactor plan without the ## PLAN heading reasons " + repr(receipt["reason"])
    document = status_document(run, ctx)
    assert document["state"] == "refactor-open", (
        "T399: the refused refactor plan left the run in " + repr(document["state"])
    )


def test_a_refactor_plan_with_technical_before_plan_is_refused_naming_the_order(run, tmp_path):
    """atelier workflow T400: a refactor plan declaring ## TECHNICAL before ## PLAN is refused naming the order"""
    ctx = committed_run(run, str(tmp_path))
    refactor_selected(run, ctx)
    plan_text = read_bytes(str(FIXTURES / "workflow-refactor-plan.md")).decode("utf-8")
    swapped = (
        plan_text.replace("## PLAN", "## TEMP")
        .replace("## TECHNICAL", "## PLAN")
        .replace("## TEMP", "## TECHNICAL")
    )
    plan = staged_refactor_plan_text(ctx, swapped)
    status, output, error = change(
        run, ctx["run"], "refactor-plan", "--plan", plan, request_id="F-4"
    )
    assert status == 1, (
        "T400: the refactor plan with ## TECHNICAL before ## PLAN exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T400: the refactor plan with ## TECHNICAL before ## PLAN carries "
        + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert receipt["reason"] == (
        "the refactor plan misses the plan output contract: "
        "the plan declares ## TECHNICAL before ## PLAN"
    ), "T400: the refactor plan with ## TECHNICAL before ## PLAN reasons " + repr(receipt["reason"])
    document = status_document(run, ctx)
    assert document["state"] == "refactor-open", (
        "T400: the refused refactor plan left the run in " + repr(document["state"])
    )


def fix_manifest(
    run,
    ctx,
    allowed=("src",),
    dispatch="mode: tdd",
    resolved=None,
    context=(),
    repo="repo",
):
    """A closed fix manifest naming the blocking findings of the second pass, staged where the fix reserves it."""
    document = document_of(ctx["run"])
    findings = (document["review"] or {}).get("findings") or []
    if resolved is None:
        resolved = [
            {"round": finding["round"], "repo": finding["repo"], "id": finding["id"]}
            for finding in findings
        ]
    return staged_json(
        ctx,
        {
            "runId": document["runId"],
            "resolvedFindings": resolved,
            "steps": [
                {
                    "repo": repo,
                    "dispatch": dispatch,
                    "seam": "S6 workflow-transitions",
                    "allowedPaths": list(allowed),
                    "contextPaths": list(context),
                }
            ],
        },
        "fix",
        "manifest.json",
    )


def fix_blocked_second_pass(run, base):
    """A run whose second pass blocked after the single repair cycle, ready for the direct fix."""
    ctx = review_ready(run, base)
    status, output, error = blocking_reviews(run, ctx, base, cycles=1)
    assert status == 0, (
        "the blocked second pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    return ctx


def test_the_repair_surface_seals_the_direct_fix_of_a_blocked_second_pass(run, tmp_path):
    """atelier workflow T19: the single repair surface seals the direct fix of a blocked second pass"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    blocked = document_of(ctx["run"])
    assert (
        blocked["state"] == "review-recorded"
        and blocked["review"]["round"] == 2
        and blocked["review"]["gate"] == "blocked"
    ), "T19: the blocked second pass left the run in " + repr(blocked["review"])
    staged_fix_manifest(ctx)
    before = blocked["revision"]
    status, output, error = change(run, ctx["run"], "repair-start", request_id="K-1")
    assert status == 0, (
        "T19: the direct fix of the blocked second pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] is None and receipt["outcome"] == "advanced", (
        "T19: the sealed direct fix carries " + repr(receipt)
    )
    document = status_document(run, ctx)
    assert document["state"] == "fix-dispatched", (
        "T19: the sealed direct fix left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "fix" and document["attempt"]["number"] == 1, (
        "T19: the sealed direct fix attempt is " + repr(document["attempt"])
    )
    assert document["attempt"]["manifestSha256"] == hashlib.sha256(
        read_bytes(staging_path(ctx, "fix", "manifest.json"))
    ).hexdigest(), "T19: the sealed direct fix carries " + repr(document["attempt"])
    assert document["revision"] == before + 1, (
        "T19: the sealed direct fix left the revision " + repr(document["revision"])
    )


def test_the_removed_fix_start_exits_two_and_mutates_nothing(run, tmp_path):
    """atelier workflow T20: the removed fix-start is no longer a command"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    before = read_bytes(os.path.join(ctx["run"], "run.json"))
    revision = revision_of(ctx["run"])
    status, output, error = change(
        run, ctx["run"], "fix-start", "--manifest", staged_fix_manifest(ctx), request_id="K-1"
    )
    assert status == 2, (
        "T20: fix-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == before, (
        "T20: fix-start wrote the run document"
    )
    assert revision_of(ctx["run"]) == revision, (
        "T20: fix-start left the run at revision " + repr(revision_of(ctx["run"]))
    )
    assert document_of(ctx["run"])["state"] == "review-recorded", (
        "T20: fix-start left the run in " + repr(document_of(ctx["run"])["state"])
    )


def test_the_repair_surface_refuses_a_fix_manifest_that_names_another_set_of_findings(run, tmp_path):
    """atelier workflow T21: the single repair surface refuses a fix manifest that names another set of findings"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    blocked = document_of(ctx["run"])
    assert (
        blocked["state"] == "review-recorded" and blocked["review"]["round"] == 2
    ), "T21: the blocked second pass left the run in " + repr(blocked["review"])
    before = blocked["revision"]
    mismatched = (
        ("the set that omits the blocking finding", [], "r2:repo:B1"),
        (
            "the set that adds a finding no round left",
            [{"round": 2, "repo": "repo", "id": "B1"}, {"round": 2, "repo": "repo", "id": "H9"}],
            "r2:repo:H9",
        ),
    )
    for index, (label, rows, blamed) in enumerate(mismatched):
        manifest = fix_manifest(run, ctx, resolved=rows)
        status, output, error = change(
            run, ctx["run"], "repair-start", "--manifest", manifest, request_id="K-" + str(index)
        )
        assert status == 1, (
            "T21: " + label + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        assert printed_code(output) == "TICKET_INVALID", (
            "T21: " + label + " carries " + repr(printed_code(output))
        )
        receipt = json.loads(output)
        assert blamed in receipt["reason"], (
            "T21: " + label + " reasons " + repr(receipt["reason"])
        )
        after = document_of(ctx["run"])
        assert after["state"] == "review-recorded" and "fix" not in after["sealedAttempts"], (
            "T21: "
            + label
            + " left the run in "
            + repr(after["state"])
            + " with "
            + repr(list(after["sealedAttempts"]))
        )
        assert after["revision"] == before + index + 1, (
            "T21: " + label + " left the run at revision " + repr(after["revision"])
        )


def test_the_repair_surface_holds_both_containment_areas_for_either_blocked_round(run, tmp_path):
    """atelier workflow T22: the single repair surface holds both containment areas for either blocked round"""
    base = str(tmp_path)
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("src", "docs"),
        (),
        [("src",)],
        forbidden=("docs/forbidden.md",),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T22: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    ctx["commit"] = implementation(run, ctx)
    refactor_selected(run, ctx)
    manifest = refactor_manifest(
        run, ctx, allowed=("src",), context=("src/protected.py",)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 0, (
        "T22: the refactor plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n\n\ndef base():\n    return 0\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-F1")
    assert status == 0, (
        "T22: the refactor close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T22: the review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T22: the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T22: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed_attempt = document_of(ctx["run"])["attempt"]
    refused = (
        ("the sealed refactor context path", ("src/protected.py",), True),
        ("the goal forbidden path", ("docs/forbidden.md",), False),
    )
    for index, (label, allowed, named_paths) in enumerate(refused):
        widened = repair_manifest(run, ctx, allowed=allowed)
        status, output, error = change(
            run,
            ctx["run"],
            "repair-start",
            "--plan",
            staged_repair_plan(ctx, paths=[allowed]),
            "--manifest",
            widened,
            request_id="Q-" + str(index),
        )
        assert status == 1, (
            "T22: " + label + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
            "T22: " + label + " carries " + repr(printed_code(output))
        )
        receipt = json.loads(output)
        assert allowed[0] in receipt["reason"], (
            "T22: " + label + " reasons " + repr(receipt["reason"])
        )
        if named_paths:
            assert receipt["paths"] == list(allowed), (
                "T22: " + label + " names the paths that left " + repr(receipt["paths"])
            )
        document = document_of(ctx["run"])
        assert document["state"] == "repair-open", (
            "T22: " + label + " left the run in " + repr(document["state"])
        )
        assert document["attempt"] == sealed_attempt, (
            "T22: " + label + " sealed the attempt " + repr(document["attempt"])
        )


def test_the_repair_start_areas_are_one_named_value():
    """atelier workflow T319: the repair start areas are one named value"""
    area_type = getattr(machine, "RepairArea", None)
    areas = getattr(machine, "repair_start_areas", None)
    refused = getattr(machine, "refused_area", None)
    assert isinstance(area_type, type), (
        "T319: atelier_machine declares no area record: " + repr(area_type)
    )
    params = getattr(area_type, "__dataclass_params__", None)
    assert params is not None and params.frozen is True, (
        "T319: the area record is not a frozen record: " + repr(params)
    )
    fields = sorted(typing.get_type_hints(area_type))
    assert fields == ["allowedPaths", "forbiddenPaths", "label"], (
        "T319: the area record carries " + repr(fields)
    )
    assert callable(areas) and callable(refused), (
        "T319: the module exposes " + repr(areas) + " and " + repr(refused)
    )
    returned = typing.get_type_hints(areas).get("return")
    assert returned == typing.Tuple[area_type, ...], (
        "T319: repair_start_areas returns " + repr(returned)
    )
    taken = typing.get_type_hints(refused).get("areas")
    assert taken == typing.Sequence[area_type], "T319: refused_area takes " + repr(taken)
    source = (SCRIPTS / "atelier_machine.py").read_text(encoding="utf-8")
    clump = "".join(source.split())
    assert "Tuple[str,Tuple[str,...],Tuple[str,...]]" not in clump, (
        "T319: the module still annotates the bare three-tuple repair area"
    )


def test_the_repair_cycle_and_the_direct_fix_seal_one_receipt_shape_with_their_own_variant(
    run, tmp_path
):
    """atelier workflow T2: the repair cycle and the direct fix seal one receipt shape with their own variant"""
    base = str(tmp_path)
    direct = fix_blocked_second_pass(run, os.path.join(base, "direct"))
    staged_fix_manifest(direct)
    cycle = review_ready(run, os.path.join(base, "cycle"), items="workflow-items-medium.json")
    work = review_work(cycle, 1, cycle["items"])
    status, output, error = change(
        run, cycle["run"], "review-record", "--work", work, request_id="W-1"
    )
    assert status == 0, (
        "T2: the blocking round of the repair cycle exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, cycle["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T2: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    variants = (
        (
            "the direct fix",
            direct,
            "review-recorded",
            ("repair-start",),
            "fix-start",
            "fix",
            "fix-dispatched",
            "the direct fix of the blocked second pass was sealed before its step is dispatched",
        ),
        (
            "the repair cycle",
            cycle,
            "repair-open",
            (
                "repair-start",
                "--plan",
                staged_repair_plan(cycle),
                "--manifest",
                repair_manifest(run, cycle, allowed=("src",)),
            ),
            "repair-start",
            "repair",
            "repair-dispatched",
            "the contained repair plan was sealed before its step is dispatched",
        ),
    )
    receipts = []
    for index, row in enumerate(variants):
        label, ctx, before_state, args, requested, kind, reached, reason = row
        before = document_of(ctx["run"])
        assert before["state"] == before_state, (
            "T2: " + label + " starts in " + repr(before["state"])
        )
        status, output, error = change(run, ctx["run"], *args, request_id="K-" + str(index))
        assert status == 0, (
            "T2: " + label + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        receipt = json.loads(output)
        assert receipt["code"] is None and receipt["outcome"] == "advanced", (
            "T2: " + label + " carries " + repr(receipt)
        )
        assert receipt["from"] == before_state, (
            "T2: " + label + " leaves " + repr(receipt["from"])
        )
        assert receipt["requested"] == requested, (
            "T2: " + label + " requests " + repr(receipt["requested"])
        )
        assert receipt["attemptRef"] == {"kind": kind, "attempt": 1}, (
            "T2: " + label + " refers to the attempt " + repr(receipt["attemptRef"])
        )
        assert receipt["reason"] == reason, (
            "T2: " + label + " reasons " + repr(receipt["reason"])
        )
        assert receipt["paths"] == ["src"], (
            "T2: " + label + " names the paths " + repr(receipt["paths"])
        )
        document = status_document(run, ctx)
        assert document["state"] == reached, (
            "T2: " + label + " left the run in " + repr(document["state"])
        )
        assert document["attempt"]["kind"] == kind and document["attempt"]["number"] == 1, (
            "T2: " + label + " sealed the attempt " + repr(document["attempt"])
        )
        assert document["revision"] == before["revision"] + 1, (
            "T2: " + label + " left the revision " + repr(document["revision"])
        )
        receipts.append(receipt)
    assert sorted(receipts[0]) == sorted(receipts[1]), (
        "T2: the two variants seal different receipt fields: "
        + repr(sorted(receipts[0]))
        + " and "
        + repr(sorted(receipts[1]))
    )


def test_the_fix_manifest_names_every_blocking_finding_of_the_second_pass(run, tmp_path):
    """atelier workflow T290: the fix manifest names every blocking finding of the second pass"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded" and document["review"]["round"] == 2, (
        "T290: the blocked second pass left the run in "
        + repr(document["state"])
        + " at round "
        + repr(document["review"]["round"])
    )
    omitted = fix_manifest(run, ctx, resolved=[])
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", omitted, request_id="K-1"
    )
    assert status == 1, (
        "T290: the fix manifest that omits the finding exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T290: the fix manifest that omits the finding carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "r2:repo:B1" in receipt["reason"], (
        "T290: the fix manifest that omits the finding reasons " + repr(receipt["reason"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded" and after["attempt"]["kind"] == "repair", (
        "T290: the refused fix left the run in "
        + repr(after["state"])
        + " with "
        + repr(after["attempt"]["kind"])
    )
    named = staged_fix_manifest(ctx)
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", named, request_id="K-2"
    )
    assert status == 0, (
        "T290: the fix manifest naming every finding exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "fix-dispatched", (
        "T290: the sealed fix left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "fix" and document["attempt"]["number"] == 1, (
        "T290: the sealed fix attempt reads " + repr(document["attempt"])
    )
    assert document["attempt"]["manifestSha256"] == hashlib.sha256(read_bytes(named)).hexdigest(), (
        "T290: the sealed fix attempt carries " + repr(document["attempt"]["manifestSha256"])
    )


def test_the_fix_manifest_may_only_name_paths_the_sealed_plan_and_the_refactor_already_hold(
    run, tmp_path
):
    """atelier workflow T291: the fix manifest may only name paths the sealed plan and the refactor already hold"""
    base = str(tmp_path)
    ctx = open_plan(
        run, base, ("python3", "-V"), ("src", "refactor", "other"), (), [("src", "refactor")]
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T291: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    ctx["commit"] = implementation(run, ctx)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T291: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = blocking_reviews(run, ctx, base, cycles=1)
    assert status == 0, (
        "T291: the blocked second pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    outside = fix_manifest(run, ctx, allowed=("other/x.py",))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", outside, request_id="K-1"
    )
    assert status == 1, (
        "T291: the widened fix manifest exited " + str(status) + ": " + repr(output)
    )
    assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
        "T291: the widened fix manifest carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "other/x.py" in receipt["reason"], (
        "T291: the widened fix manifest reasons " + repr(receipt["reason"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded" and after["attempt"]["kind"] == "repair", (
        "T291: the widened fix manifest left the run in "
        + repr(after["state"])
        + " with the attempt "
        + repr(after["attempt"]["kind"])
    )
    inside = fix_manifest(run, ctx, allowed=("refactor/y.py",))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", inside, request_id="K-2"
    )
    assert status == 0, (
        "T291: the contained fix manifest exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "fix-dispatched", (
        "T291: the contained fix manifest left the run in " + repr(document["state"])
    )


def test_the_fix_dispatch_is_a_tdd_dispatch_and_its_guard_measures_the_fix_attempt(run, tmp_path):
    """atelier workflow T292: the fix dispatch is a tdd dispatch and its guard measures the fix attempt"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    refactoring = fix_manifest(run, ctx, dispatch="mode: refactor")
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", refactoring, request_id="K-1"
    )
    assert status == 1, (
        "T292: the refactor fix dispatch exited " + str(status) + ": " + repr(output)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T292: the refactor fix dispatch carries " + repr(printed_code(output))
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded" and after["attempt"]["kind"] == "repair", (
        "T292: the refactor fix dispatch left the run in "
        + repr(after["state"])
        + " with the attempt "
        + repr(after["attempt"]["kind"])
    )
    fixing = staged_fix_manifest(ctx)
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", fixing, request_id="K-2"
    )
    assert status == 0, (
        "T292: the tdd fix dispatch exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "fix-dispatched", (
        "T292: the sealed fix left the run in " + repr(document["state"])
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 12\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="G-F1"
    )
    assert status == 0, (
        "T292: the fix guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "guarded", (
        "T292: the fix guard left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "fix", (
        "T292: the guarded attempt reads " + repr(document["attempt"])
    )
    assert document["attempt"]["paths"] == ["src/example.py"], (
        "T292: the fix guard measured " + repr(document["attempt"]["paths"])
    )


def test_a_committed_direct_fix_admits_the_verification_and_the_run_closes(run, tmp_path):
    """atelier workflow T293: a committed direct fix admits the verification and the run closes"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--manifest",
        staged_fix_manifest(ctx),
        request_id="K-1",
    )
    assert status == 0, (
        "T293: the sealed fix exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 12\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="WF-COMMIT-F1"
    )
    assert status == 0, (
        "T293: the fix guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-5")
    assert status == 0, (
        "T293: the verification exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "verified" and document["verdict"] == "verified", (
        "T293: the verification left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )
    status, output, error = change(run, ctx["run"], "complete", request_id="Z-1")
    assert status == 0, (
        "T293: complete exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["code"] is None, (
        "T293: complete carries " + repr(json.loads(output)["code"])
    )
    document = status_document(run, ctx)
    assert document["state"] == "completed" and document["verdict"] == "verified", (
        "T293: complete left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )


def test_a_direct_fix_that_did_not_commit_does_not_admit_the_verification(run, tmp_path):
    """atelier workflow T294: a direct fix that did not commit does not admit the verification"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--manifest",
        staged_fix_manifest(ctx),
        request_id="K-1",
    )
    assert status == 0, (
        "T294: the sealed fix exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="VZ-1")
    assert status == 1, (
        "T294: the verification of the dispatched fix exited "
        + str(status)
        + ": "
        + repr(output)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T294: the verification of the dispatched fix carries " + repr(printed_code(output))
    )
    dispatched = document_of(ctx["run"])
    assert dispatched["state"] == "fix-dispatched" and dispatched["verdict"] is None, (
        "T294: the refused verification left the run in "
        + repr(dispatched["state"])
        + " with the verdict "
        + repr(dispatched["verdict"])
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 12\n")
    refuse_commit(ctx["repo"])
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-F1")
    assert status == 1, (
        "T294: the close that cannot commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    refuse_commit(ctx["repo"], blocked=False)
    status, output, error = change(run, ctx["run"], "verify", request_id="VZ-2")
    assert status == 1, (
        "T294: the verification of the uncommitted fix exited "
        + str(status)
        + ": "
        + repr(output)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T294: the verification of the uncommitted fix carries " + repr(printed_code(output))
    )
    guarded = document_of(ctx["run"])
    assert guarded["state"] == "guarded" and guarded["verdict"] is None, (
        "T294: the refused verification left the run in "
        + repr(guarded["state"])
        + " with the verdict "
        + repr(guarded["verdict"])
    )
    assert (
        guarded["attempt"]["kind"] == "fix" and guarded["attempt"]["commitReceipt"] is None
    ), "T294: the uncommitted fix attempt reads " + repr(guarded["attempt"])


def test_the_run_keeps_the_sealed_attempt_of_every_kind_beside_the_open_one(run, tmp_path):
    """atelier workflow T300: the run keeps the sealed attempt of every kind beside the open one"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T300: the blocking first pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    repair_cycle(run, ctx, base, 1)
    document = status_document(run, ctx)
    sealed = document.get("sealedAttempts")
    assert isinstance(sealed, dict), (
        "T300: the run document carries no sealed attempts: " + repr(sealed)
    )
    implementation_attempt = sealed.get("implementation")
    assert isinstance(implementation_attempt, dict), (
        "T300: the run document keeps no sealed implementation attempt: " + repr(sealed)
    )
    assert (
        implementation_attempt["kind"] == "implementation"
        and implementation_attempt["commitReceipt"] == "WF-COMMIT-S1/commit/repo"
    ), "T300: the sealed implementation carries " + repr(implementation_attempt)
    repair_attempt = sealed.get("repair")
    assert isinstance(repair_attempt, dict), (
        "T300: the run document keeps no sealed repair attempt: " + repr(sealed)
    )
    assert (
        repair_attempt["kind"] == "repair"
        and repair_attempt["commitReceipt"] == "WF-COMMIT-R1/commit/repo"
    ), "T300: the sealed repair carries " + repr(repair_attempt)
    assert (
        document["attempt"]["kind"] == "repair"
        and document["attempt"]["commitReceipt"] == "WF-COMMIT-R1/commit/repo"
    ), "T300: the open attempt is " + repr(document["attempt"])


def test_the_commit_pins_the_head_it_produced_on_the_attempt_it_closed(run, tmp_path):
    """atelier workflow T302: the commit pins the head it produced on the attempt it closed"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T302: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1-1"
    )
    assert status == 0, (
        "T302: the first step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    opened = status_document(run, ctx)["attempt"]
    assert "commitHead" in opened and opened["commitHead"] is None, (
        "T302: the opened attempt carries " + repr(opened)
    )
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-S1")
    assert status == 0, "T302: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    committed = git(ctx["repo"], "rev-parse", "HEAD")
    document = status_document(run, ctx)
    head = document["repos"][0]["head"]
    assert head == committed, (
        "T302: the commit of the first step left the head " + repr(head) + " and " + repr(committed)
    )
    assert (
        document["attempt"]["kind"] == "implementation"
        and document["attempt"].get("commitHead") == committed
    ), "T302: the committed attempt carries " + repr(document["attempt"])
    sealed = document["sealedAttempts"]["implementation"]
    assert sealed.get("commitHead") == committed, (
        "T302: the sealed implementation carries " + repr(sealed)
    )


def test_the_sealed_implementation_keeps_the_committed_attempt_when_the_next_step_opens(
    run, tmp_path
):
    """atelier workflow T314: the sealed implementation keeps the record of its commit when the next step opens"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src",), ("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T314: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    committed = implementation(run, ctx, step=1)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "2", request_id="I-1-2"
    )
    assert status == 0, (
        "T314: the second step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    sealed = document.get("sealedAttempts")
    assert isinstance(sealed, dict), (
        "T314: the run document carries no sealed attempts: " + repr(sealed)
    )
    sealed_implementation = sealed.get("implementation")
    assert isinstance(sealed_implementation, dict), (
        "T314: the run document keeps no sealed implementation attempt: " + repr(sealed)
    )
    assert (
        sealed_implementation["commitReceipt"] == "WF-COMMIT-S1/commit/repo"
        and sealed_implementation["commitHead"] == committed
    ), "T314: the sealed implementation carries " + repr(sealed_implementation)
    assert (
        document["attempt"]["kind"] == "implementation"
        and document["attempt"]["number"] == 2
        and document["attempt"]["commitReceipt"] is None
    ), "T314: the open attempt is " + repr(document["attempt"])
    staged_report(ctx, 2)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 2\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="WF-COMMIT-S2"
    )
    assert status == 0, (
        "T314: the second guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    second = git(ctx["repo"], "rev-parse", "HEAD")
    document = status_document(run, ctx)
    sealed = document["sealedAttempts"]["implementation"]
    assert (
        sealed["commitReceipt"] == "WF-COMMIT-S2/commit/repo" and sealed["commitHead"] == second
    ), "T314: the sealed implementation carries " + repr(sealed)


def test_the_second_review_pass_opens_after_a_refactor_plan_that_dispatched_its_step_and_the_single_repair_cycle(
    run, tmp_path
):
    """atelier workflow T303: the second review pass opens after a refactor plan that dispatched its step and the single repair cycle"""
    base = str(tmp_path)
    ctx = committed_run(run, base)
    refactor_selected(run, ctx)
    manifest = refactor_manifest(run, ctx)
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 0, (
        "T303: the refactor plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n\n\ndef base():\n    return 0\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="WF-COMMIT-F1"
    )
    assert status == 0, (
        "T303: the refactor guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T303: the first pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T303: the blocking first pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    previous = document_of(ctx["run"])["review"]
    assert previous["round"] == 1 and previous["gate"] == "blocked", (
        "T303: the first pass sealed round "
        + repr(previous["round"])
        + " and "
        + repr(previous["gate"])
    )
    repaired = repair_cycle(run, ctx, base, 1)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T303: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    sealed = document["review"]
    assert sealed["round"] == 2, "T303: the second pass is round " + repr(sealed["round"])
    assert sealed["objective"] == previous["head"] + ".." + repaired and sealed["head"] == repaired, (
        "T303: the second pass reads " + repr(sealed["objective"]) + " at " + repr(sealed["head"])
    )
    assert sealed["confirms"] == [
        {
            "round": 1,
            "repo": "repo",
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:1-2",
            "title": "the fixture finding",
        }
    ], "T303: the second pass confirms " + repr(sealed["confirms"])
    refactor_attempt = document["sealedAttempts"]["refactor"]
    assert (
        refactor_attempt["kind"] == "refactor"
        and refactor_attempt["commitReceipt"] == "WF-COMMIT-F1/commit/repo"
    ), "T303: the sealed refactor carries " + repr(refactor_attempt)
    assert document["attempt"]["kind"] == "repair", (
        "T303: the open attempt is " + repr(document["attempt"])
    )


def test_the_direct_fix_stays_off_the_context_paths_the_refactor_sealed(run, tmp_path):
    """atelier workflow T304: the direct fix stays off the context paths the refactor sealed"""
    base = str(tmp_path)
    ctx = committed_run(run, base)
    refactor_selected(run, ctx)
    manifest = refactor_manifest(run, ctx, context=("src/protected.py",))
    repairs = ("src/example.py",)
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 0, (
        "T304: the refactor plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n\n\ndef base():\n    return 0\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="WF-COMMIT-F1"
    )
    assert status == 0, (
        "T304: the refactor guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T304: the first pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = blocking_reviews(run, ctx, base, cycles=1, allowed=repairs)
    assert status == 0, (
        "T304: the blocked second pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    blocked = document_of(ctx["run"])
    assert (
        blocked["state"] == "review-recorded"
        and blocked["review"]["round"] == 2
        and blocked["review"]["gate"] == "blocked"
    ), "T304: the blocked second pass left the run in " + repr(blocked["review"])
    protected = fix_manifest(run, ctx, allowed=("src/protected.py",))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", protected, request_id="K-1"
    )
    assert status == 1, (
        "T304: the fix of the refactor's context path exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
        "T304: the fix of the refactor's context path carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "src/protected.py" in receipt["reason"], (
        "T304: the refused fix reasons " + repr(receipt["reason"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded", (
        "T304: the refused fix left the run in " + repr(after["state"])
    )
    example = fix_manifest(run, ctx, allowed=("src/example.py",))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", example, request_id="K-2"
    )
    assert status == 0, (
        "T304: the fix outside the refactor's context exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    dispatched = document_of(ctx["run"])
    assert dispatched["state"] == "fix-dispatched", (
        "T304: the accepted fix left the run in " + repr(dispatched["state"])
    )


def test_a_fix_manifest_that_declares_a_path_the_repository_cannot_hold_is_refused_before_any_dispatch(
    run, tmp_path
):
    """atelier workflow T307: a fix manifest that declares a path the repository cannot hold is refused before any dispatch"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    blocked = document_of(ctx["run"])
    assert (
        blocked["state"] == "review-recorded"
        and blocked["review"]["round"] == 2
        and blocked["review"]["gate"] == "blocked"
    ), "T307: the blocked second pass left the run in " + repr(blocked["review"])
    escaping = fix_manifest(
        run,
        ctx,
        allowed=("src/example.py", "../escape.py"),
    )
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", escaping, request_id="K-1"
    )
    assert status == 1, (
        "T307: the escaping fix manifest exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T307: the escaping fix manifest carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "../escape.py" in receipt["reason"], (
        "T307: the escaping fix manifest reasons " + repr(receipt["reason"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded" and "fix" not in after["sealedAttempts"], (
        "T307: the refused fix left the run in "
        + repr(after["state"])
        + " with "
        + repr(list(after["sealedAttempts"]))
    )
    typed = fix_manifest(run, ctx, allowed=("src/example.py", 7))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", typed, request_id="K-2"
    )
    assert status == 1, (
        "T307: the fix manifest with a non-string path exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T307: the fix manifest with a non-string path carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "allowedPaths must be an array of strings" in receipt["reason"], (
        "T307: the fix manifest with a non-string path reasons " + repr(receipt["reason"])
    )
    again = document_of(ctx["run"])
    assert again["state"] == "review-recorded" and "fix" not in again["sealedAttempts"], (
        "T307: the typed fix left the run in "
        + repr(again["state"])
        + " with "
        + repr(list(again["sealedAttempts"]))
    )
    healthy = fix_manifest(run, ctx, allowed=("src/example.py",))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", healthy, request_id="K-3"
    )
    assert status == 0, (
        "T307: the healthy fix manifest exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    dispatched = document_of(ctx["run"])
    assert dispatched["state"] == "fix-dispatched" and dispatched["attempt"]["kind"] == "fix", (
        "T307: the accepted fix left the run in "
        + repr(dispatched["state"])
        + " with "
        + repr(dispatched["attempt"])
    )


def test_a_verified_run_closed_by_the_direct_fix_projects_the_repaired_body(run, tmp_path):
    """atelier workflow T309: a verified run closed by the direct fix projects the repaired body"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--manifest",
        staged_fix_manifest(ctx),
        request_id="K-1",
    )
    assert status == 0, (
        "T309: the sealed fix exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 12\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="WF-COMMIT-F1"
    )
    assert status == 0, (
        "T309: the fix guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-5")
    assert status == 0, (
        "T309: the verification exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["state"] == "verified" and document["verdict"] == "verified", (
        "T309: the verification left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )
    assert document["repos"][0]["head"] != document["review"]["head"], (
        "T309: the committed fix left the registered head at the head the review read: "
        + repr(document["repos"][0]["head"])
    )
    artifacts = machine.linked_artifacts(document)
    assert isinstance(artifacts, machine.Pass), (
        "T309: the verified run links no readable items.json: " + repr(artifacts)
    )
    built = pr_body.build_pr_body(pr_body.EvidenceBundle(document, artifacts.value))
    assert isinstance(built, pr_body.Pass), (
        "T309: the verified run projected no body: " + repr(built)
    )
    text = built.value.text
    assert text.startswith("## What this change does"), (
        "T309: the body of the repaired run opens with " + repr(text[:80])
    )
    assert "## Goal" in text, "T309: the body of the repaired run carries no goal: " + repr(text)
    assert "## Checks" in text, "T309: the body of the repaired run carries no checks: " + repr(text)
    for gone in ("## Findings", "## Verdict", "the fixture finding"):
        assert gone not in text, (
            "T309: the body of the repaired run carries " + repr(gone) + ": " + repr(text)
        )
    for digest in (
        hashlib.sha256(read_bytes(str(FIXTURES / "workflow-repair-plan.md"))).hexdigest(),
        hashlib.sha256(read_bytes(staging_path(ctx, "repair", "manifest.json"))).hexdigest(),
        hashlib.sha256(read_bytes(str(FIXTURES / "fix-manifest.json"))).hexdigest(),
        document["repos"][0]["head"],
        document["review"]["head"],
    ):
        assert digest not in text, "T309: the body of the repaired run carries " + repr(digest)


def plan_staging_request(base, plan):
    """The repository, goal, request and run directory of a case that drives init over the sealed plan path."""
    repo, head = repository_at(base, "repo", "run-branch")
    goal = goal_bytes(("src",), ("python3", "-V"))
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    request_path = os.path.join(base, "request.json")
    write_json(
        request_path,
        plan_request(
            hashlib.sha256(plan).hexdigest(),
            hashlib.sha256(goal).hexdigest(),
            head,
            [intent_step(number, paths) for number, paths in enumerate(declared_paths(plan), start=1)],
            (),
            "run-plan-staging",
        ),
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    return repo, goal_path, request_path, run_dir


def init_plan(run, repo, goal_path, request_path, run_dir, plan_path):
    """Run one init of the plan-staging cases over the plan path the case hands it."""
    return call(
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


def test_init_seals_the_plan_the_request_names_outside_the_run_dir(run, tmp_path):
    """atelier workflow T10: init seals the plan the request names outside the run dir"""
    base = str(tmp_path)
    plan = approved_plan(plan_step_line(1, covers="SC-1", where="src/example.py", tests="T10"))
    repo, goal_path, request_path, run_dir = plan_staging_request(base, plan)
    elsewhere = os.path.join(base, "elsewhere")
    os.makedirs(elsewhere)
    plan_path = os.path.join(elsewhere, "plan.md")
    with open(plan_path, "wb") as handle:
        handle.write(plan)
    status, output, error = init_plan(run, repo, goal_path, request_path, run_dir, plan_path)
    assert status == 0, (
        "T10: the plan outside the run directory exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(run_dir)
    assert document["approvedPlanSha256"] == hashlib.sha256(plan).hexdigest(), (
        "T10: the plan named outside the run directory sealed "
        + repr(document["approvedPlanSha256"])
    )


def test_init_refuses_a_plan_whose_technical_block_lacks_a_projection_heading_naming_it(run, tmp_path):
    """atelier workflow T10B: init refuses a plan whose technical block lacks a projection heading naming it"""
    for label, block in (
        (
            "Chosen approach",
            "### Chosen approach\n\nThe change follows the steps the plan sealed.\n\n",
        ),
        ("Decisions", "### Decisions\n\n- D1: the plan keeps its steps closed.\n\n"),
    ):
        base = os.path.join(str(tmp_path), label.replace(" ", "-"))
        os.makedirs(base)
        plan = approved_plan(
            plan_step_line(1, covers="SC-1", where="src/example.py", tests="T10")
        )
        mutated = plan.decode("utf-8").replace(block, "").encode("utf-8")
        assert mutated != plan, "T10B: the " + label + " block is absent from the plan"
        repo, goal_path, request_path, run_dir = plan_staging_request(base, mutated)
        plan_path = staged_plan(run_dir, mutated)
        status, output, error = init_plan(run, repo, goal_path, request_path, run_dir, plan_path)
        assert status == 2, (
            "T10B: the plan without "
            + label
            + " exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
        assert json.loads(output)["error"]["code"] == "TICKET_INVALID", (
            "T10B: the plan without " + label + " reports " + repr(output)
        )
        assert label in output, (
            "T10B: the refusal of the plan without " + label + " does not name it: " + repr(output)
        )
        assert not os.path.exists(os.path.join(run_dir, "run.json")), (
            "T10B: the plan without " + label + " sealed a run document"
        )


def test_the_repair_and_refactor_plans_keep_their_seal_without_the_projection_headings():
    """atelier workflow T10C: the repair and refactor plans keep their seal without the projection headings"""
    for name in ("workflow-repair-plan.md", "workflow-refactor-plan.md"):
        text = read_bytes(str(FIXTURES / name)).decode("utf-8")
        validated = machine.validate_plan(text)
        assert isinstance(validated, machine.Pass), (
            "T10C: the " + name + " seal refused the plan: " + repr(validated)
        )


def test_init_accepts_the_plan_the_planner_staged(run, tmp_path):
    """atelier workflow T5: init accepts the plan the planner staged"""
    base = str(tmp_path)
    plan = approved_plan(plan_step_line(1, covers="SC-1", where="src/example.py", tests="T5"))
    repo, goal_path, request_path, run_dir = plan_staging_request(base, plan)
    plan_path = staged_plan(run_dir, plan)
    status, output, error = init_plan(run, repo, goal_path, request_path, run_dir, plan_path)
    assert status == 0, (
        "T5: the staged plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(run_dir)
    assert document["revision"] == 1, (
        "T5: the staged plan sealed revision " + repr(document["revision"])
    )
    assert document["approvedPlanSha256"] == hashlib.sha256(plan).hexdigest(), (
        "T5: the staged plan sealed " + repr(document["approvedPlanSha256"])
    )


def test_the_opening_transition_seals_the_report_and_certificate_paths_it_creates(run, tmp_path):
    """atelier workflow T26: the opening transition seals the report and certificate paths it creates"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T26: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, (
        "T26: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged = os.path.join(ctx["run"], "staging", "step-1", "report.md")
    certificate = os.path.join(ctx["run"], "staging", "step-1", "certificate.json")
    document = status_document(run, ctx)
    assert document["attempt"]["steps"][0]["staging"] == {
        "report": staged,
        "certificate": certificate,
    }, (
        "T26: the opening sealed " + repr(document["attempt"]["steps"])
    )
    assert os.path.isdir(os.path.dirname(staged)), (
        "T26: the opening left no staging directory at " + repr(os.path.dirname(staged))
    )


def test_a_report_outside_the_sealed_path_is_refused(run, tmp_path):
    """atelier workflow T27: a report outside the sealed path is refused"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T27: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, (
        "T27: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    elsewhere = os.path.join(base, "elsewhere.md")
    with open(elsewhere, "wb") as handle:
        handle.write(read_bytes(str(FIXTURES / "workflow-report-done.md")))
    before = revision_of(ctx["run"])
    status, output, error = change(run, ctx["run"], "step-close", request_id="I-2")
    assert status == 2, (
        "T27: the report outside the sealed path exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    sealed = os.path.join(ctx["run"], "staging", "step-1", "report.md")
    assert sealed in json.loads(output)["error"]["detail"], (
        "T27: the refusal names " + repr(json.loads(output)["error"]) + " and not " + repr(sealed)
    )
    after = document_of(ctx["run"])
    assert after["revision"] == before, (
        "T27: the refused report moved the revision to " + repr(after["revision"])
    )
    assert after["state"] == "implementation-open" and after["attempt"]["reportSha256s"] == [], (
        "T27: the refused report left the run in "
        + repr(after["state"])
        + " with "
        + repr(after["attempt"]["reportSha256s"])
    )


def test_the_sealed_report_path_seals_the_report(run, tmp_path):
    """atelier workflow T28: the sealed report path seals the report"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T28: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, (
        "T28: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged = staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="I-2")
    assert status == 0, (
        "T28: the close without a report flag exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["attempt"]["reportSha256s"] == [
        hashlib.sha256(read_bytes(staged)).hexdigest()
    ], "T28: the sealed reports are " + repr(document["attempt"]["reportSha256s"])
    assert document["state"] == "guarded", (
        "T28: the sealed report left the run in " + repr(document["state"])
    )


def test_the_fix_manifest_outside_its_sealed_path_is_still_refused(run, tmp_path):
    """atelier workflow T14: the fix manifest outside its sealed path is still refused"""
    base = str(tmp_path)
    fixed = fix_blocked_second_pass(run, os.path.join(base, "fix"))
    sealed = fix_manifest(run, fixed)
    elsewhere = os.path.join(base, "elsewhere")
    os.makedirs(elsewhere)
    fixing = os.path.join(elsewhere, "fix-manifest.json")
    shutil.copyfile(sealed, fixing)
    before = document_of(fixed["run"])
    status, output, error = change(
        run, fixed["run"], "repair-start", "--manifest", fixing, request_id="K-1"
    )
    assert status == 2, (
        "T14: the fix manifest outside its sealed path exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert json.loads(output)["error"]["code"] == "STAGING_PATH_MISMATCH", (
        "T14: the fix manifest outside its sealed path carries " + repr(output)
    )
    after = document_of(fixed["run"])
    assert after["revision"] == before["revision"] and after["state"] == before["state"], (
        "T14: the refused fix manifest left the run at revision "
        + repr(after["revision"])
        + " in "
        + repr(after["state"])
    )


def test_refactor_decide_seals_the_candidate_block_the_candidates_flag_names(run, tmp_path):
    """atelier workflow T11: refactor-decide seals the candidate block at the path --candidates names"""
    base = str(tmp_path)
    ctx = committed_run(run, os.path.join(base, "detect"))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T11: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    elsewhere = os.path.join(base, "elsewhere")
    os.makedirs(elsewhere)
    block = os.path.join(elsewhere, "refactor-candidates.json")
    rows = candidate_rows()
    write_json(block, rows)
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
        request_id="F-2",
    )
    assert status == 0, (
        "T11: the candidate block outside the run directory exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    sealed = document_of(ctx["run"])["refactor"]["candidates"]
    assert sealed == rows, "T11: the candidate block sealed " + repr(sealed)


def candidate_block(findings):
    """The validated candidate block the refactor agent writes, with the findings it carries."""
    return (
        "## Refactor Candidates: run-branch\n"
        "\n"
        "### Scope\n"
        "- Diff: git diff | Base: absent\n"
        "- Files in scope: 1 | Context files read (1-hop): 0\n"
        "- Coverage: complete\n"
        "- Out of language scope: (none)\n"
        "\n"
        "### Findings\n"
        + findings
        + "\n"
        "### Unresolved (needs out-of-scope evidence)\n"
        "- (none)\n"
        "\n"
        "### Filtered out\n"
        "- (none)\n"
        "\n"
        "### Summary: 2 candidates (1 P1, 0 P2, 1 P3), 0 unresolved, 0 filtered out\n"
    )


def test_refactor_detect_reads_the_validated_markdown_candidate_block(run, tmp_path):
    """atelier workflow TR3: refactor-detect reads the validated markdown candidate block"""
    base = str(tmp_path)
    ctx = committed_run(run, os.path.join(base, "block"))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "TR3: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    findings = (
        "\n"
        "#### [RF-1] A2 weak encapsulation: P1\n"
        "- Evidence: `src/example.py:1` hands out the list it holds without a copy (1 occurrence)\n"
        "- Anchored in scope: `src/example.py:1` (line in a changed hunk)\n"
        "- Gate: passes; closest row N4 doesn't apply because the evidence line is inside the diff\n"
        "- Refactor direction: hand the caller a copy of the internal list\n"
        "\n"
        "#### [RF-2] A1 missing or misplaced abstractions: P3\n"
        "- Evidence: `src/example.py:2` walks the tree twice (2 occurrences)\n"
        "- Anchored in scope: `src/example.py:2` (line in a changed hunk)\n"
        "- Gate: passes; closest row N2 doesn't apply because both walks accept the same paths\n"
        "- Refactor direction: reuse the existing walk helper\n"
    )
    block = staging_path(ctx, "refactor", "candidates.json")
    os.makedirs(os.path.dirname(block), exist_ok=True)
    with open(block, "w", encoding="utf-8") as handle:
        handle.write(candidate_block(findings))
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
        request_id="F-2",
    )
    assert status == 0, (
        "TR3: refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    stage = status_document(run, ctx)["refactor"]
    assert stage["candidates"] == [
        {
            "id": "RF-1",
            "category": "A2 weak encapsulation",
            "priority": "P1",
            "evidence": "`src/example.py:1` hands out the list it holds without a copy (1 occurrence)",
        },
        {
            "id": "RF-2",
            "category": "A1 missing or misplaced abstractions",
            "priority": "P3",
            "evidence": "`src/example.py:2` walks the tree twice (2 occurrences)",
        },
    ], "TR3: the block sealed " + repr(stage["candidates"])
    assert stage["status"] == "open", "TR3: the block left the stage " + repr(stage["status"])

    # An empty block is a valid result and closes the stage.
    empty = committed_run(run, os.path.join(base, "empty"))
    status, output, error = change(run, empty["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "TR3: the second refactor-open exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    blank = staging_path(empty, "refactor", "candidates.json")
    os.makedirs(os.path.dirname(blank), exist_ok=True)
    with open(blank, "w", encoding="utf-8") as handle:
        handle.write(candidate_block("- (none)\n"))
    status, output, error = change(
        run,
        empty["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        blank,
        request_id="F-2",
    )
    assert status == 0, (
        "TR3: the empty block exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, empty)
    assert document["refactor"]["candidates"] == [], (
        "TR3: the empty block sealed " + repr(document["refactor"]["candidates"])
    )
    assert document["state"] == "guarded" and document["refactor"]["status"] == "empty", (
        "TR3: the empty block left the run in "
        + repr(document["state"])
        + " with the stage "
        + repr(document["refactor"]["status"])
    )


def test_the_sealed_request_derives_the_dispatch_from_the_plan_bytes(run, tmp_path):
    """atelier workflow T38: the sealed request derives the dispatch from the plan bytes"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    declared = document_of(ctx["run"])["request"]["steps"]
    assert declared == [{"repo": "repo", "allowedPaths": ["src"], "contextPaths": []}], (
        "T38: the sealed request carries " + repr(declared)
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T38: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T38: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    line = derived_dispatch(read_bytes(ctx["plan"]))
    assert output.splitlines()[-1] == line, "T38: the opening printed " + repr(output)
    sealed = document_of(ctx["run"])["attempt"]
    assert sealed["steps"][0]["dispatchSha256"] == hashlib.sha256(line.encode("utf-8")).hexdigest(), (
        "T38: the sealed step carries " + repr(sealed["steps"][0])
    )

    # The same plan bytes derive the same dispatch twice over the same inputs.
    twin = open_run(run, os.path.join(base, "second"))
    status, output, error = baseline_of(run, twin)
    assert status == 0, "T38: the twin baseline exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, twin["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T38: the twin opening exited " + str(status) + ": " + repr(output)
    repeated = document_of(twin["run"])["attempt"]
    assert repeated["steps"][0]["dispatchSha256"] == sealed["steps"][0]["dispatchSha256"], (
        "T38: the twin step carries " + repr(repeated["steps"][0])
    )
    assert output.splitlines()[-1] == line, (
        "T38: the twin opening printed " + repr(output)
    )


def test_a_step_opens_only_after_every_dependency_is_committed(run, tmp_path):
    """atelier workflow T39: a step opens only after every dependency is committed"""
    base = str(tmp_path)
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("src",),
        (),
        [("src/one.py",), ("src/two.py",)],
        depends=["none", "1"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T39: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)

    # The step that depends on step 1 never opens while that commit receipt is missing.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-1")
    assert status == 1, "T39: the dependent step exited " + str(status) + ": " + repr(output)
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T39: the dependent step carries " + repr(printed_code(output))
    )
    assert "commit receipt of step 1" in json.loads(output)["reason"], (
        "T39: the dependent step reasons " + repr(json.loads(output)["reason"])
    )
    assert document_of(ctx["run"])["attempts"]["implementation"] == 0, (
        "T39: the refused step opened an attempt: " + repr(document_of(ctx["run"])["attempts"])
    )

    # Step 1 opens, is recorded, guarded and committed.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-2")
    assert status == 0, "T39: the first step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    staged_report(ctx, 1)
    with open(os.path.join(ctx["repo"], "src", "one.py"), "w", encoding="utf-8") as handle:
        handle.write("def one():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-S1")
    assert status == 0, "T39: the guard of the first step exited " + str(status) + ": " + repr(output)
    committed = git(ctx["repo"], "rev-parse", "HEAD")

    # With the commit receipt of its dependency sealed, the dependent step opens.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-4")
    assert status == 0, "T39: the dependent step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert output.splitlines()[-1] == ctx["dispatches"][1], (
        "T39: the dependent step printed " + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["attempt"]["baseHead"] == committed, (
        "T39: the dependent step measures from " + repr(document["attempt"]["baseHead"])
    )
    assert document["attempt"]["steps"][0]["number"] == 2, (
        "T39: the dependent attempt sealed " + repr(document["attempt"]["steps"])
    )
    assert document["attempt"]["steps"][0]["dependsOn"] == [1], (
        "T39: the dependent step carries " + repr(document["attempt"]["steps"][0])
    )


def test_two_independent_steps_open_in_the_same_turn(run, tmp_path):
    """atelier workflow T40: two independent steps open in the same turn"""
    base = str(tmp_path)
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("src",),
        (),
        [("src/one.py",), ("src/two.py",)],
        depends=["none", "none"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T40: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)

    # The first step opens the attempt the run holds.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T40: the first step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert output.splitlines()[-1] == ctx["dispatches"][0], (
        "T40: the first step printed " + repr(output)
    )

    # The second one opens on the same attempt: no dependency holds it back and its own dispatch is sealed.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-2")
    assert status == 0, "T40: the second step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert output.splitlines()[-1] == ctx["dispatches"][1], (
        "T40: the second step printed " + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["attempts"]["implementation"] == 1, (
        "T40: the two steps opened " + repr(document["attempts"]["implementation"]) + " attempt(s)"
    )
    attempt = document["attempt"]
    assert [row["number"] for row in attempt["steps"]] == [1, 2], (
        "T40: the attempt seals " + repr(attempt["steps"])
    )
    assert [row["dispatchSha256"] for row in attempt["steps"]] == [
        hashlib.sha256(line.encode("utf-8")).hexdigest() for line in ctx["dispatches"]
    ], "T40: the sealed dispatches are " + repr(attempt["steps"])
    assert [row["staging"]["report"] for row in attempt["steps"]] == [
        staging_path(ctx, "step-1", "report.md"),
        staging_path(ctx, "step-2", "report.md"),
    ], "T40: the sealed report paths are " + repr(attempt["steps"])
    assert document["state"] == "implementation-open", (
        "T40: the two steps left " + repr(document["state"])
    )


def test_a_step_whose_paths_overlap_an_open_attempt_waits_for_another_batch(run, tmp_path):
    """atelier workflow T41: a step whose paths overlap an open attempt waits for another batch"""
    base = str(tmp_path)
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("src",),
        (),
        [("src",), ("src",)],
        depends=["none", "none"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T41: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)

    # The first step opens the attempt and the second one overlaps the paths it sealed.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T41: the first step exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-2")
    assert status == 1, "T41: the overlapping step exited " + str(status) + ": " + repr(output)
    assert printed_code(output) == "STEP_OVERLAP", (
        "T41: the overlapping step carries " + repr(printed_code(output))
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-open", (
        "T41: the refused step left " + repr(document["state"])
    )
    assert [row["number"] for row in document["attempt"]["steps"]] == [1], (
        "T41: the refused step sealed " + repr(document["attempt"]["steps"])
    )
    assert document["attempts"]["implementation"] == 1, (
        "T41: the refused step opened " + repr(document["attempts"]["implementation"]) + " attempt(s)"
    )

    # Its own batch takes it once the overlapping attempt is committed.
    staged_report(ctx, 1)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-S1")
    assert status == 0, "T41: the guard of the first step exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-4")
    assert status == 0, "T41: the second batch exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(ctx["run"])
    assert [row["number"] for row in document["attempt"]["steps"]] == [2], (
        "T41: the second batch sealed " + repr(document["attempt"]["steps"])
    )


def test_a_batch_attempt_commits_every_step_it_seals_in_one_close(run, tmp_path):
    """atelier workflow T42: a batch attempt of two steps is sealed and committed in one close"""
    base = str(tmp_path)
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("src",),
        (),
        [("src/one.py",), ("src/two.py",)],
        depends=["none", "none"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T42: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, "T42: step " + str(number) + " exited " + str(status) + ": " + repr(output)

    # Each step seals its own report where its opening staged it.
    reports = []
    for number in (1, 2):
        staged = staged_report(ctx, number)
        reports.append(hashlib.sha256(read_bytes(staged)).hexdigest())
    for name in ("one.py", "two.py"):
        with open(os.path.join(ctx["repo"], "src", name), "w", encoding="utf-8") as handle:
            handle.write("def " + name[: -len(".py")] + "():\n    return 1\n")

    # One close seals both reports, measures the union of the paths and commits the batch once.
    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-S1")
    assert status == 0, "T42: the close exited " + str(status) + ": " + repr(output)
    receipts = json.loads(output)["receipts"]
    assert [receipt["requested"] for receipt in receipts] == [
        "implement-record",
        "implement-record",
        "guard",
        "commit",
    ], "T42: the close emitted " + repr([receipt.get("requested") for receipt in receipts])
    assert [receipt["requestId"] for receipt in receipts] == [
        "WF-COMMIT-S1",
        "WF-COMMIT-S1/step/2",
        "WF-COMMIT-S1/guard",
        "WF-COMMIT-S1/commit/repo",
    ], "T42: the close derived " + repr([receipt.get("requestId") for receipt in receipts])
    document = document_of(ctx["run"])
    attempt = document["attempt"]
    assert [row.get("reportSha256") for row in attempt["steps"]] == reports, (
        "T42: the sealed report hashes are " + repr(attempt["steps"])
    )
    assert attempt["tree"]["paths"] == ["src/one.py", "src/two.py"], (
        "T42: the guarded batch sealed " + repr(attempt["tree"])
    )
    head = git(ctx["repo"], "rev-parse", "HEAD")
    assert git(ctx["repo"], "diff-tree", "--no-commit-id", "--name-only", "-r", head).split("\n") == [
        "src/one.py",
        "src/two.py",
    ], "T42: the commit holds " + repr(git(ctx["repo"], "diff-tree", "--no-commit-id", "--name-only", "-r", head))
    for row in attempt["steps"]:
        assert row["commitReceipt"] == "WF-COMMIT-S1/commit/repo" and row["commitHead"] == head, (
            "T42: the step carries " + repr(row)
        )
    assert attempt["commitReceipt"] == "WF-COMMIT-S1/commit/repo" and attempt["commitHead"] == head, (
        "T42: the closed batch carries " + repr(attempt)
    )
    assert document["repos"][0]["head"] == head, (
        "T42: the run head is " + repr(document["repos"][0]["head"])
    )
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T42: the batch left "
        + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD"))
        + " commits"
    )


def test_the_workflow_cases_dispatch_the_machine_in_process(run, tmp_path, monkeypatch):
    """atelier workflow T11: the workflow cases dispatch the machine in this process"""
    ctx = open_run(run, str(tmp_path))
    spawned = []
    original = subprocess.run

    def spy(argv, *args, **kwargs):
        spawned.append([str(part) for part in argv])
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    status, output, error = call(run, ctx["run"], "status")
    assert status == 0, (
        "T11: the status of the run exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    named = [argv for argv in spawned if any("atelier_machine.py" in part for part in argv)]
    assert not named, "T11: the case spawned the machine: " + repr(named)


def test_baseline_runs_the_approved_check_in_every_declared_repository(run, tmp_path):
    """atelier workflow T10: the baseline check runs once in every declared repository"""
    base = str(tmp_path)
    check_argv = (
        "python3",
        "-c",
        "import os; print(os.getcwd(), file=open('cwd.txt', 'a', encoding='utf-8'))",
    )
    ctx = open_pair(run, base, check_argv)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T10: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "baselined", "T10: the baseline left " + repr(document["state"])
    for name, directory in ctx["repos"].items():
        with open(os.path.join(directory, "cwd.txt"), encoding="utf-8") as handle:
            observed = handle.read().splitlines()
        assert observed == [os.path.realpath(directory)], (
            "T10: the check recorded " + repr(observed) + " in " + name
        )
    guard = document["receipts"][-1]["guard"]
    assert guard["status"] == "passed", "T10: the guard is " + repr(guard)
    checks = guard["checks"]
    assert len(checks) == 2, "T10: the guard records " + repr(checks)
    assert [entry["detail"].split(": ", 1)[0] for entry in checks] == ["repo-a", "repo-b"], (
        "T10: the guard entries name " + repr([entry["detail"] for entry in checks])
    )


def test_a_red_baseline_in_any_repository_stops_the_run_before_a_step_opens(run, tmp_path):
    """atelier workflow T11: a red baseline in a repository stops the run before a step opens"""
    base = str(tmp_path)
    check_argv = (
        "python3",
        "-c",
        "import os, sys; sys.exit(1 if os.path.basename(os.getcwd()) == 'repo-b' else 0)",
    )
    ctx = open_pair(run, base, check_argv)
    status, output, error = baseline_of(run, ctx)
    assert status == 1, (
        "T11: the red baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "BASELINE_FAILED", (
        "T11: the red baseline reported " + repr(receipt["code"])
    )
    entries = receipt["guard"]["checks"]
    assert len(entries) == 2, "T11: the guard records " + repr(entries)
    assert entries[-1]["status"] == "failed" and entries[-1]["detail"].startswith("repo-b: "), (
        "T11: the failing entry is " + repr(entries[-1])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "initialized", (
        "T11: the red baseline left " + repr(document["state"])
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 1, (
        "T11: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert printed_code(output) == "INVALID_TRANSITION", (
        "T11: implement-start reported " + repr(output)
    )
    assert document_of(ctx["run"])["state"] == "initialized", (
        "T11: implement-start left " + repr(document_of(ctx["run"])["state"])
    )


def test_a_step_opens_on_the_registered_head_of_its_own_repository(run, tmp_path):
    """atelier workflow T12: the base of an attempt is each repository's head"""
    base = str(tmp_path)
    ctx = open_repository_plan(
        run,
        base,
        ("python3", "-V"),
        [("repo-a", ("src/a",)), ("repo-b", ("src/b",)), ("repo-b", ("src/c",))],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T12: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )

    # repo-a commits ahead of the base the run registered for it.
    with open(os.path.join(ctx["repos"]["repo-a"], "notes.txt"), "a", encoding="utf-8") as handle:
        handle.write("ahead of the base\n")
    git(ctx["repos"]["repo-a"], "add", "notes.txt")
    git(
        ctx["repos"]["repo-a"],
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "ahead",
    )
    ahead = git(ctx["repos"]["repo-a"], "rev-parse", "HEAD")
    assert ahead != ctx["heads"]["repo-a"], "T12: repo-a left its base at " + repr(ahead)

    # The step of repo-b opens on its own registered head and the attempt seals both bases.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-1")
    assert status == 0, (
        "T12: the step of repo-b exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    attempt = document["attempt"]
    assert attempt.get("baseHeads") == {
        "repo-a": ahead,
        "repo-b": ctx["heads"]["repo-b"],
    }, "T12: the attempt sealed " + repr(attempt.get("baseHeads"))
    assert [row["number"] for row in attempt["steps"]] == [2], (
        "T12: the attempt sealed " + repr(attempt["steps"])
    )

    # Moving repo-b off its registered head stops the next step of repo-b.
    with open(os.path.join(ctx["repos"]["repo-b"], "notes.txt"), "a", encoding="utf-8") as handle:
        handle.write("off the registered head\n")
    git(ctx["repos"]["repo-b"], "add", "notes.txt")
    git(
        ctx["repos"]["repo-b"],
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "moved",
    )
    moved = git(ctx["repos"]["repo-b"], "rev-parse", "HEAD")
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "3", request_id="I-2")
    assert status == 1, (
        "T12: the moved repo-b exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "WORKSPACE_MISMATCH", (
        "T12: the moved repo-b carries " + repr(printed_code(output))
    )
    assert moved in json.loads(output)["reason"], (
        "T12: the refusal of the moved repo-b reasons " + repr(json.loads(output)["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-open", (
        "T12: the refused step left " + repr(document["state"])
    )
    assert [row["number"] for row in document["attempt"]["steps"]] == [2], (
        "T12: the refused step sealed " + repr(document["attempt"]["steps"])
    )


def test_two_steps_of_different_repositories_share_one_attempt_without_overlapping(run, tmp_path):
    """atelier workflow T13: overlap is judged inside one repository"""
    base = str(tmp_path)
    ctx = open_repository_plan(
        run,
        base,
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("src",)), ("repo-a", ("src/x",))],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T13: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )

    # The step of repo-a and the step of repo-b declare the same paths and share the attempt.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T13: the step of repo-a exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-2")
    assert status == 0, (
        "T13: the step of repo-b exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    attempt = document["attempt"]
    assert [row["number"] for row in attempt["steps"]] == [1, 2], (
        "T13: the attempt sealed " + repr(attempt["steps"])
    )
    assert [row["repo"] for row in attempt["steps"]] == ["repo-a", "repo-b"], (
        "T13: the attempt sealed " + repr(attempt["steps"])
    )
    assert document["attempts"]["implementation"] == 1, (
        "T13: the two steps opened " + repr(document["attempts"]["implementation"]) + " attempt(s)"
    )

    # A second step of repo-a overlapping the one repo-a sealed waits for another batch.
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "3", request_id="I-3")
    assert status == 1, (
        "T13: the overlapping step exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "STEP_OVERLAP", (
        "T13: the overlapping step carries " + repr(printed_code(output))
    )
    assert "step 1" in json.loads(output)["reason"], (
        "T13: the overlap reasons " + repr(json.loads(output)["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-open", (
        "T13: the refused step left " + repr(document["state"])
    )
    assert [row["number"] for row in document["attempt"]["steps"]] == [1, 2], (
        "T13: the refused step sealed " + repr(document["attempt"]["steps"])
    )


def two_repository_attempt(run, base, check_argv=("python3", "-V"), operations=()):
    """An attempt of two steps, one in each of two repositories, each with one measured path."""
    ctx = open_repository_plan(
        run,
        base,
        check_argv,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        operations=operations,
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repos"]["repo-a"], "src", "x.py"), "w", encoding="utf-8") as handle:
        handle.write("def x():\n    return 1\n")
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "lib"), exist_ok=True)
    with open(os.path.join(ctx["repos"]["repo-b"], "lib", "y.py"), "w", encoding="utf-8") as handle:
        handle.write("def y():\n    return 1\n")
    return ctx


def test_the_commit_lands_in_each_touched_repository_on_its_registered_branch_with_its_own_receipt(
    run, tmp_path
):
    """atelier workflow T17: one commit and one receipt per touched repository"""
    ctx = two_repository_attempt(run, str(tmp_path))
    repo_a, repo_b = ctx["repos"]["repo-a"], ctx["repos"]["repo-b"]

    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 0, (
        "T17: the close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )

    head_a = git(repo_a, "rev-parse", "HEAD")
    head_b = git(repo_b, "rev-parse", "HEAD")
    assert git(repo_a, "rev-parse", "--abbrev-ref", "HEAD") == "run-a", (
        "T17: repo-a is on " + repr(git(repo_a, "rev-parse", "--abbrev-ref", "HEAD"))
    )
    assert git(repo_b, "rev-parse", "--abbrev-ref", "HEAD") == "run-b", (
        "T17: repo-b is on " + repr(git(repo_b, "rev-parse", "--abbrev-ref", "HEAD"))
    )
    assert git(repo_a, "rev-list", "--count", ctx["heads"]["repo-a"] + "..HEAD") == "1", (
        "T17: repo-a carries "
        + repr(git(repo_a, "rev-list", "--count", ctx["heads"]["repo-a"] + "..HEAD"))
        + " commits"
    )
    assert git(repo_b, "rev-list", "--count", ctx["heads"]["repo-b"] + "..HEAD") == "1", (
        "T17: repo-b carries "
        + repr(git(repo_b, "rev-list", "--count", ctx["heads"]["repo-b"] + "..HEAD"))
        + " commits"
    )
    assert git(repo_a, "diff-tree", "--no-commit-id", "--name-only", "-r", head_a) == "src/x.py", (
        "T17: the commit of repo-a holds "
        + repr(git(repo_a, "diff-tree", "--no-commit-id", "--name-only", "-r", head_a))
    )
    assert git(repo_b, "diff-tree", "--no-commit-id", "--name-only", "-r", head_b) == "lib/y.py", (
        "T17: the commit of repo-b holds "
        + repr(git(repo_b, "diff-tree", "--no-commit-id", "--name-only", "-r", head_b))
    )

    document = document_of(ctx["run"])
    steps = document["attempt"]["steps"]
    assert steps[0].get("commitReceipts") == [
        {"repo": "repo-a", "requestId": "CM-1/commit/repo-a", "paths": ["src/x.py"], "head": head_a}
    ], "T17: the receipt of repo-a is " + repr(steps[0].get("commitReceipts"))
    assert steps[1].get("commitReceipts") == [
        {"repo": "repo-b", "requestId": "CM-1/commit/repo-b", "paths": ["lib/y.py"], "head": head_b}
    ], "T17: the receipt of repo-b is " + repr(steps[1].get("commitReceipts"))
    assert document["attempt"].get("commitReceipts") == (
        steps[0]["commitReceipts"] + steps[1]["commitReceipts"]
    ), "T17: the attempt carries " + repr(document["attempt"].get("commitReceipts"))
    assert [repo.get("head") for repo in document["repos"]] == [head_a, head_b], (
        "T17: the registered heads are " + repr([repo.get("head") for repo in document["repos"]])
    )



def test_a_step_stays_uncommitted_while_a_repository_its_paths_name_carries_no_receipt(
    run, tmp_path
):
    """atelier workflow T18: the step is committed per repository"""
    ctx = two_repository_attempt(run, str(tmp_path))
    repo_b = ctx["repos"]["repo-b"]

    # repo-a commits, so the commit of repo-b is the one the close cannot take.
    hook = os.path.join(repo_b, ".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook, 0o755)
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 1, (
        "T18: the close over a repository that cannot commit exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipts = json.loads(output)["receipts"]
    refused = receipts[-1]
    assert refused.get("code") == "WORKSPACE_MISMATCH", (
        "T18: the refused commit carries " + repr(refused)
    )
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="CM-F1")
    assert status == 1, (
        "T18: the refactor stage over a half committed attempt exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "INVALID_TRANSITION", (
        "T18: the refactor stage carries " + repr(receipt["code"])
    )
    assert "step 2" in receipt["reason"], (
        "T18: the refusal reasons " + repr(receipt["reason"])
    )
    assert "repo-b" in receipt["reason"], (
        "T18: the refusal reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", (
        "T18: the refused refactor stage left " + repr(document["state"])
    )
    assert document["refactor"] is None, (
        "T18: the refused refactor stage sealed " + repr(document["refactor"])
    )
    assert document["attempt"].get("commitReceipt") is None, (
        "T18: the half committed attempt carries " + repr(document["attempt"].get("commitReceipt"))
    )
    assert list(document["attempt"]["steps"][1].get("commitReceipts") or []) == [], (
        "T18: step 2 carries " + repr(document["attempt"]["steps"][1].get("commitReceipts"))
    )



def test_a_commit_refuses_a_repository_whose_index_holds_a_path_the_attempt_did_not_measure(
    run, tmp_path
):
    """atelier workflow T19: a foreign staged path stops the commit"""
    ctx = two_repository_attempt(run, str(tmp_path))
    repo_a, repo_b = ctx["repos"]["repo-a"], ctx["repos"]["repo-b"]

    # repo-b's index holds a path the attempt did not measure.
    os.makedirs(os.path.join(repo_b, "other"), exist_ok=True)
    with open(os.path.join(repo_b, "other", "z.py"), "w", encoding="utf-8") as handle:
        handle.write("def z():\n    return 1\n")
    git(repo_b, "add", "other/z.py")
    head_a = git(repo_a, "rev-parse", "HEAD")
    head_b = git(repo_b, "rev-parse", "HEAD")

    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 1, (
        "T19: the close over the foreign staged path exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", (
        "T19: the close over the foreign staged path carries " + repr(receipt["code"])
    )
    assert "other/z.py" in receipt["reason"], (
        "T19: the refusal reasons " + repr(receipt["reason"])
    )
    assert git(repo_a, "rev-parse", "HEAD") == head_a, (
        "T19: repo-a moved its head to " + repr(git(repo_a, "rev-parse", "HEAD"))
    )
    assert git(repo_b, "rev-parse", "HEAD") == head_b, (
        "T19: repo-b moved its head to " + repr(git(repo_b, "rev-parse", "HEAD"))
    )
    document = document_of(ctx["run"])
    assert document["attempt"].get("commitReceipt") is None, (
        "T19: the refused close recorded " + repr(document["attempt"].get("commitReceipt"))
    )
    assert list(document["attempt"]["steps"][1].get("commitReceipts") or []) == [], (
        "T19: step 2 carries " + repr(document["attempt"]["steps"][1].get("commitReceipts"))
    )



def committed_review_pair(run, base, check_argv=("python3", "-V"), operations=()):
    """A run of two repositories whose two sealed steps are committed, at the clean review verify follows."""
    ctx = two_repository_attempt(run, base, check_argv, operations=operations)
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 0, (
        "the close of both repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    # The review round of a run of several repositories is sealed by a later step of
    # the plan, so the case puts the run at the clean review the verification follows.
    document = document_of(ctx["run"])
    document["state"] = "review-clean"
    document["review"] = {"round": 1, "gate": "clean"}
    write_json(os.path.join(ctx["run"], "run.json"), document)
    return ctx


def test_verify_repeats_the_containment_over_the_committed_range_of_each_declared_repository(
    run, tmp_path
):
    """atelier workflow T20: the committed range is contained per repository"""
    ctx = committed_review_pair(run, str(tmp_path))
    repo_b = ctx["repos"]["repo-b"]

    # repo-b carries a commit of a path the step sealed in repo-b never declared.
    os.makedirs(os.path.join(repo_b, "other"), exist_ok=True)
    with open(os.path.join(repo_b, "other", "z.py"), "w", encoding="utf-8") as handle:
        handle.write("def z():\n    return 1\n")
    git(repo_b, "add", "other/z.py")
    git(
        repo_b,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "outside the sealed plan",
    )

    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 1, (
        "T20: the verification over a path outside the sealed plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", (
        "T20: the verification carries " + repr(receipt["code"])
    )
    assert "repo-b" in receipt["reason"] and "other/z.py" in receipt["reason"], (
        "T20: the refusal reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T20: the refused verification left " + repr(document["state"])
    )


def test_verify_runs_the_approved_check_in_every_declared_repository(run, tmp_path):
    """atelier workflow T21: the verification check is each repository's"""
    base = str(tmp_path)
    check_argv = (
        "python3",
        "-c",
        "import os, sys; sys.exit(1 if os.path.basename(os.getcwd()) == 'repo-b' "
        "and os.path.exists('verify-red.flag') else 0)",
    )
    ctx = committed_review_pair(run, base, check_argv)

    # Both records of the attempt carry the tree the guard measured before the
    # commit: its head is the base of the attempt and the tree is not clean, so no
    # receipt names the committed tree of either repository.
    document = document_of(ctx["run"])
    for record in [document["attempt"]] + list(document["sealedAttempts"].values()):
        for tree in (record.get("trees") or {}).values():
            tree["head"] = tree["base"]
            tree["clean"] = False
    write_json(os.path.join(ctx["run"], "run.json"), document)

    # The approved check of repo-b is red when the verification runs.
    flag = os.path.join(ctx["repos"]["repo-b"], "verify-red.flag")
    with open(flag, "w", encoding="utf-8") as handle:
        handle.write("red\n")

    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 1, (
        "T21: the verification over a red check in repo-b exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "CHECK_FAILED", (
        "T21: the verification carries " + repr(receipt["code"])
    )
    assert receipt["reason"].startswith("repo-b: "), (
        "T21: the refusal reasons " + repr(receipt["reason"])
    )
    entries = receipt["guard"]["checks"]
    assert entries[-1]["detail"].startswith("repo-b: CHECK_FAILED: "), (
        "T21: the failing check entry is " + repr(entries[-1])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean" and document["verdict"] is None, (
        "T21: the refused verification left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )


def test_complete_refuses_a_run_whose_second_repository_is_dirty(run, tmp_path):
    """atelier workflow T22: the close reads every repository"""
    ctx = committed_review_pair(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, (
        "T22: the verification exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "verified", (
        "T22: the verification left " + repr(document_of(ctx["run"])["state"])
    )

    # repo-b holds a file the run never committed.
    with open(os.path.join(ctx["repos"]["repo-b"], "notes.tmp"), "w", encoding="utf-8") as handle:
        handle.write("untracked\n")

    status, output, error = change(run, ctx["run"], "complete", request_id="Z-1")
    assert status == 1, (
        "T22: the close over a dirty repo-b exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "WORKSPACE_MISMATCH", (
        "T22: the close carries " + repr(receipt["code"])
    )
    assert receipt["reason"].startswith("repo-b: "), (
        "T22: the refusal reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "verified", (
        "T22: the refused close left " + repr(document["state"])
    )


def refactor_pair_committed(run, base, check_argv=("python3", "-V")):
    """A run of two repositories whose two sealed steps are committed, at the open the refactor stage reads."""
    ctx = two_repository_attempt(run, base, check_argv)
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 0, (
        "the close of both repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    return ctx


def test_refactor_open_seals_the_committed_range_of_every_declared_repository(run, tmp_path):
    """atelier workflow T23: the stage reads each repository's range"""
    ctx = refactor_pair_committed(run, str(tmp_path))
    head_a = git(ctx["repos"]["repo-a"], "rev-parse", "HEAD")
    head_b = git(ctx["repos"]["repo-b"], "rev-parse", "HEAD")
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T23: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "refactor-open", (
        "T23: the open left the run in " + repr(document["state"])
    )
    stage = document["refactor"]
    assert stage.get("ranges") == [
        {
            "repo": "repo-a",
            "diffSpec": ctx["heads"]["repo-a"] + ".." + head_a,
            "baseHead": head_a,
        },
        {
            "repo": "repo-b",
            "diffSpec": ctx["heads"]["repo-b"] + ".." + head_b,
            "baseHead": head_b,
        },
    ], "T23: the stage sealed the ranges " + repr(stage.get("ranges"))
    assert stage["status"] == "open", "T23: the stage sealed " + repr(stage["status"])


def refactor_pair_selected(run, ctx, request_id="F"):
    """Open the refactor stage of a committed pair run and put it at the selection its plan is sealed from."""
    status, output, error = change(
        run, ctx["run"], "refactor-open", request_id=request_id + "-open"
    )
    assert status == 0, (
        "refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    candidates_file(ctx, candidate_rows())
    block = staging_path(ctx, "refactor", "candidates.json")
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
        request_id=request_id + "-detect",
    )
    assert status == 0, (
        "refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    # The two-pass selection of a run of several repositories is sealed by a later step of
    # the plan, so the case puts the stage at the selection its plan is sealed from.
    document = document_of(ctx["run"])
    document["refactor"]["decision"] = {"closed": True}
    document["refactor"]["selection"] = {"selected": ["RF-1"], "not_selected": ["RF-2"]}
    write_json(os.path.join(ctx["run"], "run.json"), document)
    return ctx


def test_the_candidate_selection_closes_on_a_run_of_several_repositories(run, tmp_path):
    """atelier workflow T3: a run of several selects its sealed candidate block"""
    ctx = refactor_pair_committed(run, str(tmp_path))
    rows = candidate_rows()
    refactor_sealed(run, ctx, rows, response="refactor-response-one-allow-one-deny.json")
    document = status_document(run, ctx)
    stage = document["refactor"]
    assert stage["decision"]["closed"] is True, (
        "T3: the selection closed is " + repr(stage["decision"]["closed"])
    )
    projection = stage["decision"]["escalation"]["projections"][0]
    evidence = json.loads(projection["state"])["metadata"]["evidence"]
    assert evidence["repositories"] == [
        {
            "repo": "repo-a",
            "branch": "run-a",
            "head": git(ctx["repos"]["repo-a"], "rev-parse", "HEAD"),
            "baseCommit": ctx["heads"]["repo-a"],
        },
        {
            "repo": "repo-b",
            "branch": "run-b",
            "head": git(ctx["repos"]["repo-b"], "rev-parse", "HEAD"),
            "baseCommit": ctx["heads"]["repo-b"],
        },
    ], "T3: the selection evidence reads " + repr(evidence)


def test_the_second_selection_pass_reads_the_committed_range_of_every_declared_repository(
    run, tmp_path
):
    """atelier workflow T4: the second selection pass reads the committed range of every declared repository"""
    ctx = refactor_pair_committed(run, str(tmp_path))
    rows = candidate_rows()
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-open")
    assert status == 0, (
        "T4: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    candidates_file(ctx, rows)
    block = staging_path(ctx, "refactor", "candidates.json")
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        "--response-file",
        str(FIXTURES / "refactor-response-uncertain.json"),
        request_id="F-3",
    )
    assert status == 1, (
        "T4: the uncertain first pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "DECISION_PENDING", (
        "T4: the uncertain first pass carries " + repr(printed_code(output))
    )
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "2",
        "--response-file",
        str(FIXTURES / "refactor-response-one-allow-one-deny.json"),
        request_id="F-4",
    )
    assert status == 0, (
        "T4: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    projections = document["refactor"]["decision"]["escalation"]["projections"]
    assert projections[1]["includedFiles"] == [
        "refactor-candidates.json",
        "repo-a/src/x.py",
        "repo-b/lib/y.py",
    ], "T4: the second projection holds " + repr(projections[1]["includedFiles"])


def refactor_pair_manifest(ctx, steps, omitted=()):
    """A refactor manifest of the shape the run request has, staged where the refactor stage reserves it."""
    plan = refactor_plan_bytes(paths=[tuple(step["allowedPaths"]) for step in steps])
    workspaces = [
        {
            "repo": name,
            "branch": branch,
            "baseCommit": git(ctx["repos"][name], "rev-parse", "HEAD"),
        }
        for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b"))
        if name not in omitted
    ]
    manifest = plan_request(
        hashlib.sha256(plan).hexdigest(),
        hashlib.sha256(goal_bytes(("src", "lib"), ("python3", "-V"))).hexdigest(),
        workspaces[0]["baseCommit"],
        steps,
        (),
        "run-workflow",
    )
    manifest["workspaces"] = workspaces
    return staged_json(ctx, manifest, "refactor", "manifest.json")


def test_a_refactor_step_outside_the_plan_scope_of_its_repository_is_refused_with_ticket_outside_goal(
    run, tmp_path
):
    """atelier workflow T24: the widening check is per repository"""
    ctx = refactor_pair_committed(run, str(tmp_path))
    refactor_pair_selected(run, ctx)
    # repo-a is the step whose sealed paths hold src; the refactor step of repo-b names a
    # src path, which the union of the sealed steps holds and the scope of repo-b does not.
    manifest = refactor_pair_manifest(
        ctx, [intent_step(1, ("src/x.py",), repo="repo-b")]
    )
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, paths=[("src/x.py",)]),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 1, (
        "T24: the widened refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_OUTSIDE_GOAL", (
        "T24: the widened refactor plan carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "repo-b" in receipt["reason"] and "src/x.py" in receipt["reason"], (
        "T24: the widened refactor plan reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "refactor-open", (
        "T24: the widened refactor plan left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "implementation", (
        "T24: the widened refactor plan dispatched " + repr(document["attempt"])
    )


def test_a_refactor_manifest_names_the_workspaces_it_runs_on(run, tmp_path):
    """atelier workflow T25: the refactor manifest is a schema-4 request"""
    ctx = refactor_pair_committed(run, str(tmp_path))
    refactor_pair_selected(run, ctx)
    manifest = refactor_pair_manifest(
        ctx, [intent_step(1, ("lib",), repo="repo-b")], omitted=("repo-b",)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, paths=[("lib",)]),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 1, (
        "T25: the refactor manifest of one workspace exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T25: the refactor manifest of one workspace carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "repo-b" in receipt["reason"], (
        "T25: the refused refactor manifest reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "refactor-open", (
        "T25: the refused refactor manifest left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "implementation", (
        "T25: the refused refactor manifest dispatched " + repr(document["attempt"])
    )


def pair_review_ready(run, base, check_argv=("python3", "-V")):
    """A committed run of two repositories whose refactor stage sealed an empty candidate block."""
    ctx = refactor_pair_committed(run, base, check_argv)
    refactor_closed(run, ctx, request_id="F-9")
    return ctx


def test_review_start_seals_the_committed_range_of_every_declared_repository(run, tmp_path):
    """atelier workflow T26: the review seals one objective per declared repository"""
    ctx = pair_review_ready(run, str(tmp_path))
    head_a = git(ctx["repos"]["repo-a"], "rev-parse", "HEAD")
    head_b = git(ctx["repos"]["repo-b"], "rev-parse", "HEAD")
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T26: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T26: the review-start left the run in " + repr(document["state"])
    )
    review = document["review"]
    review_dir = os.path.join(os.path.realpath(ctx["run"]), "review")
    assert review.get("targets") == [
        {
            "repo": "repo-a",
            "base": ctx["heads"]["repo-a"],
            "rangeBase": ctx["heads"]["repo-a"],
            "head": head_a,
            "objective": ctx["heads"]["repo-a"] + ".." + head_a,
            "outDir": os.path.join(review_dir, "repo-a"),
            "workDir": None,
            "itemsSha256": None,
            "verdict": None,
            "counts": None,
            "gate": None,
        },
        {
            "repo": "repo-b",
            "base": ctx["heads"]["repo-b"],
            "rangeBase": ctx["heads"]["repo-b"],
            "head": head_b,
            "objective": ctx["heads"]["repo-b"] + ".." + head_b,
            "outDir": os.path.join(review_dir, "repo-b"),
            "workDir": None,
            "itemsSha256": None,
            "verdict": None,
            "counts": None,
            "gate": None,
        },
    ], "T26: the review sealed the targets " + repr(review.get("targets"))
    assert review["round"] == 1, "T26: the review sealed the round " + repr(review.get("round"))


def test_review_start_admits_a_run_of_several_repositories_committed_in_different_attempts(
    run, tmp_path
):
    """atelier workflow T5: each repository commit may belong to its own attempt"""
    ctx = open_repository_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        depends=["none", "1"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T5: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )

    # Each repository commits its step on an attempt of its own.
    for number, name, relative in ((1, "repo-a", "src/x.py"), (2, "repo-b", "lib/y.py")):
        status, output, error = change(
            run,
            ctx["run"],
            "implement-start",
            "--step",
            str(number),
            request_id="I-1-" + str(number),
        )
        assert status == 0, (
            "T5: the open of step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
        path = os.path.join(ctx["repos"][name], relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("def step" + str(number) + "():\n    return " + str(number) + "\n")
        status, output, error = change(
            run, ctx["run"], "step-close", request_id="CM-" + str(number)
        )
        assert status == 0, (
            "T5: the close of step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
    refactor_closed(run, ctx, request_id="F")

    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T5: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T5: the review-start left the run in " + repr(document["state"])
    )
    head_a = git(ctx["repos"]["repo-a"], "rev-parse", "HEAD")
    head_b = git(ctx["repos"]["repo-b"], "rev-parse", "HEAD")
    review_dir = os.path.join(os.path.realpath(ctx["run"]), "review")
    review = document["review"]
    assert review.get("targets") == [
        {
            "repo": "repo-a",
            "base": ctx["heads"]["repo-a"],
            "rangeBase": ctx["heads"]["repo-a"],
            "head": head_a,
            "objective": ctx["heads"]["repo-a"] + ".." + head_a,
            "outDir": os.path.join(review_dir, "repo-a"),
            "workDir": None,
            "itemsSha256": None,
            "verdict": None,
            "counts": None,
            "gate": None,
        },
        {
            "repo": "repo-b",
            "base": ctx["heads"]["repo-b"],
            "rangeBase": ctx["heads"]["repo-b"],
            "head": head_b,
            "objective": ctx["heads"]["repo-b"] + ".." + head_b,
            "outDir": os.path.join(review_dir, "repo-b"),
            "workDir": None,
            "itemsSha256": None,
            "verdict": None,
            "counts": None,
            "gate": None,
        },
    ], "T5: the review sealed the targets " + repr(review.get("targets"))


def test_review_start_refuses_a_declared_repository_standing_at_the_base_commit_of_the_run(
    run, tmp_path
):
    """atelier workflow T6: a repository with no commit is refused by name"""
    ctx = open_repository_plan(
        run, str(tmp_path), ("python3", "-V"), [("repo-a", ("src",))]
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T6: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1-1"
    )
    assert status == 0, (
        "T6: the open of step 1 exited " + str(status) + ": " + repr(output)
    )
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    with open(
        os.path.join(ctx["repos"]["repo-a"], "src", "x.py"), "w", encoding="utf-8"
    ) as handle:
        handle.write("def x():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 0, (
        "T6: the close of step 1 exited " + str(status) + ": " + repr(output)
    )
    refactor_closed(run, ctx, request_id="F")

    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 1, (
        "T6: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "WORKSPACE_MISMATCH", (
        "T6: the refused review carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == (
        "repo-b: HEAD is still the base commit of the run at "
        + ctx["heads"]["repo-b"]
        + ", so no commit is there to review"
    ), "T6: the refusal reasons " + repr(receipt["reason"])
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", (
        "T6: the refused review left the run in " + repr(document["state"])
    )


def pair_review_work(ctx, name, round_number, items, base=None):
    """The work dir one code-review round leaves for one repository of a pair run."""
    head = git(ctx["repos"][name], "rev-parse", "HEAD")
    base = base or ctx["heads"][name]
    slug = name + "-" + base + ".." + head
    work = os.path.join(ctx["run"], "review", name, slug + "-r" + str(round_number) + ".work")
    os.makedirs(work, exist_ok=True)
    patch = git_raw(
        ctx["repos"][name],
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-color",
        "--no-ext-diff",
        base + ".." + head,
    )
    with open(os.path.join(work, "diff.patch"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(patch)
    write_json(os.path.join(work, "items.json"), items)
    write_json(
        os.path.join(work, "manifest.json"),
        {
            "schema": "pablo-code-review/manifest/v1",
            "target": {"kind": "range", "text": base + ".." + head, "repo": name},
            "slug": slug,
            "round": round_number,
            "head_sha": head,
            "worktree_head": head,
            "diff": "diff.patch",
            "files": [],
            "prior": [],
        },
    )
    return work


def review_item(identifier, severity, path, title):
    """One row of an item list: the id, the severity, where the review found it and its title."""
    anchor = {"path": path, "start": 1, "end": 2}
    return {
        "id": identifier,
        "severity": severity,
        "title": title,
        "location": anchor,
        "locations": [anchor],
        "sources": ["code-reviewer"],
        "members": [],
        "merge_reason": None,
    }


def review_items(rows):
    """One item list of a review round, carrying the given items and the counts they leave."""
    document = read_json(str(FIXTURES / "workflow-items-clean.json"))
    counts = {name: 0 for name in document["counts"]}
    for row in rows:
        counts[row["severity"]] += 1
    document["counts"] = counts
    document["items"] = rows
    return document


def test_review_record_aggregates_the_items_of_every_repository_into_one_gate(run, tmp_path):
    """atelier workflow T27: the review gate aggregates the items of every repository"""
    ctx = pair_review_ready(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T27: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work_a = pair_review_work(
        ctx,
        "repo-a",
        1,
        review_items(
            [
                review_item("A1", "LOW", "src/x.py", "the low item of repo-a"),
                review_item("A2", "NIT", "src/x.py", "the nit item of repo-a"),
            ]
        ),
    )
    work_b = pair_review_work(
        ctx,
        "repo-b",
        1,
        review_items([review_item("B1", "LOW", "lib/y.py", "the low item of repo-b")]),
    )
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", work_b, request_id="W-1"
    )
    assert status == 0, (
        "T27: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T27: the clean aggregate left the run in " + repr(document["state"])
    )
    review = document["review"]
    assert review["gate"] == "clean", "T27: the aggregate sealed the gate " + repr(review["gate"])
    assert review["verdict"] == "PASS", (
        "T27: the aggregate sealed the verdict " + repr(review["verdict"])
    )
    assert review["counts"] == {
        "BLOCK": 0,
        "HIGH": 0,
        "MEDIUM": 0,
        "LOW": 2,
        "NIT": 1,
        "GAP": 0,
        "QUESTION": 0,
        "FYI": 0,
    }, "T27: the aggregate sealed the counts " + repr(review["counts"])
    assert "workDirs" not in review, (
        "T27: the aggregate sealed the work dirs " + repr(review.get("workDirs"))
    )
    assert [
        (row["repo"], row["workDir"], row["itemsSha256"], row["verdict"], row["gate"])
        for row in review["targets"]
    ] == [
        (
            name,
            os.path.realpath(work),
            hashlib.sha256(read_bytes(os.path.join(work, "items.json"))).hexdigest(),
            "PASS",
            "clean",
        )
        for name, work in (("repo-a", work_a), ("repo-b", work_b))
    ], "T27: the aggregate sealed the targets " + repr(review["targets"])
    assert review["findings"] == [], (
        "T27: the clean aggregate sealed the findings " + repr(review["findings"])
    )


def test_review_record_seals_the_gate_the_verdict_and_the_counts_of_every_target_beside_the_aggregate(
    run, tmp_path
):
    """atelier workflow T31: the review seals the gate, the verdict and the counts of every target"""
    ctx = pair_review_ready(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T31: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work_a = pair_review_work(
        ctx,
        "repo-a",
        1,
        review_items(
            [
                review_item("A1", "LOW", "src/x.py", "the low item of repo-a"),
                review_item("A2", "NIT", "src/x.py", "the nit item of repo-a"),
            ]
        ),
    )
    blocked_b = review_items(
        [review_item("B1", "MEDIUM", "lib/y.py", "the medium item of repo-b")]
    )
    blocked_b["verdict"] = "BLOCK"
    work_b = pair_review_work(ctx, "repo-b", 1, blocked_b)
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", work_b, request_id="W-1"
    )
    assert status == 0, (
        "T31: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    review = document_of(ctx["run"])["review"]
    assert "workDirs" not in review, (
        "T31: the blocked review sealed the work dirs " + repr(review.get("workDirs"))
    )
    targets = {row["repo"]: row for row in review["targets"]}
    assert targets["repo-a"]["gate"] == "clean", (
        "T31: the clean target sealed the gate " + repr(targets["repo-a"]["gate"])
    )
    assert targets["repo-a"]["verdict"] == "PASS", (
        "T31: the clean target sealed the verdict " + repr(targets["repo-a"]["verdict"])
    )
    assert targets["repo-a"]["counts"] == {
        "BLOCK": 0,
        "HIGH": 0,
        "MEDIUM": 0,
        "LOW": 1,
        "NIT": 1,
        "GAP": 0,
        "QUESTION": 0,
        "FYI": 0,
    }, "T31: the clean target sealed the counts " + repr(targets["repo-a"]["counts"])
    assert targets["repo-b"]["gate"] == "blocked", (
        "T31: the blocked target sealed the gate " + repr(targets["repo-b"]["gate"])
    )
    assert targets["repo-b"]["verdict"] == "BLOCK", (
        "T31: the blocked target sealed the verdict " + repr(targets["repo-b"]["verdict"])
    )
    assert targets["repo-b"]["counts"] == {
        "BLOCK": 0,
        "HIGH": 0,
        "MEDIUM": 1,
        "LOW": 0,
        "NIT": 0,
        "GAP": 0,
        "QUESTION": 0,
        "FYI": 0,
    }, "T31: the blocked target sealed the counts " + repr(targets["repo-b"]["counts"])
    assert [targets[name]["workDir"] for name in ("repo-a", "repo-b")] == [
        os.path.realpath(work) for work in (work_a, work_b)
    ], "T31: the targets sealed the work dirs " + repr(
        [targets[name]["workDir"] for name in ("repo-a", "repo-b")]
    )
    assert [targets[name]["itemsSha256"] for name in ("repo-a", "repo-b")] == [
        hashlib.sha256(read_bytes(os.path.join(work, "items.json"))).hexdigest()
        for work in (work_a, work_b)
    ], "T31: the targets sealed the items hashes " + repr(
        [targets[name]["itemsSha256"] for name in ("repo-a", "repo-b")]
    )
    assert review["gate"] == "blocked", (
        "T31: the aggregate sealed the gate " + repr(review["gate"])
    )
    assert review["verdict"] == "BLOCK", (
        "T31: the aggregate sealed the verdict " + repr(review["verdict"])
    )
    assert review["counts"] == {
        "BLOCK": 0,
        "HIGH": 0,
        "MEDIUM": 1,
        "LOW": 1,
        "NIT": 1,
        "GAP": 0,
        "QUESTION": 0,
        "FYI": 0,
    }, "T31: the aggregate sealed the counts " + repr(review["counts"])
    assert review["itemsSha256"] is None, (
        "T31: the aggregate sealed the items hash " + repr(review["itemsSha256"])
    )


def test_a_review_work_dir_whose_manifest_names_another_repository_target_is_blocked(run, tmp_path):
    """atelier workflow T28: each review work dir answers its own repository"""
    ctx = pair_review_ready(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T28: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work_a = pair_review_work(ctx, "repo-a", 1, review_items([]))
    work_b = pair_review_work(ctx, "repo-b", 1, review_items([]))
    head_a = git(ctx["repos"]["repo-a"], "rev-parse", "HEAD")
    manifest_path = os.path.join(work_b, "manifest.json")
    manifest = read_json(manifest_path)
    manifest["target"]["text"] = ctx["heads"]["repo-a"] + ".." + head_a
    write_json(manifest_path, manifest)

    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", work_b, request_id="W-1"
    )
    assert status == 1, (
        "T28: the review of a work dir naming another repository exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T28: the review of a work dir naming another repository carries " + repr(receipt["code"])
    )
    assert "repo-b" in receipt["reason"], (
        "T28: the refusal reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T28: the refused review left the run in " + repr(document["state"])
    )


def test_a_review_work_dir_under_another_repository_output_directory_is_refused(run, tmp_path):
    """atelier workflow T9: each work dir answers its own target"""
    ctx = pair_review_ready(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T9: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work_a = pair_review_work(ctx, "repo-a", 1, review_items([]))
    work_b = pair_review_work(ctx, "repo-b", 1, review_items([]))
    review_dir = os.path.join(os.path.realpath(ctx["run"]), "review")
    moved_b = os.path.join(review_dir, "repo-a", os.path.basename(work_b))
    os.rename(work_b, moved_b)

    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", moved_b, request_id="W-1"
    )
    assert status == 1, (
        "T9: the review of a work dir under another repository output directory exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T9: the review of a work dir of another target carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == (
        "the review of repo-a received two work dirs: "
        + os.path.realpath(work_a)
        + " and "
        + os.path.realpath(moved_b)
    ), "T9: the refusal reasons " + repr(receipt["reason"])
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T9: the refused review left the run in " + repr(document["state"])
    )


def pair_blocked_round(run, ctx, request_id="W-1"):
    """One review round of a pair run that blocks in both repositories, one blocking item each."""
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "the blocking round of the pair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work_a = pair_review_work(
        ctx,
        "repo-a",
        1,
        review_items([review_item("A1", "HIGH", "src/x.py", "the high item of repo-a")]),
    )
    work_b = pair_review_work(
        ctx,
        "repo-b",
        1,
        review_items([review_item("B1", "MEDIUM", "lib/y.py", "the medium item of repo-b")]),
    )
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", work_b, request_id=request_id
    )
    assert status == 0, (
        "the blocked record of the pair exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    return work_a, work_b


def pair_delta_round(run, ctx):
    """Open the delta round of a pair run whose first round blocked, past the single repair cycle."""
    document = document_of(ctx["run"])
    assert document["state"] == "review-recorded" and document["attempts"]["review"] == 1, (
        "the blocked pair review left the run in "
        + repr(document["state"])
        + " at round "
        + repr(document["attempts"]["review"])
    )
    document["state"] = "guarded"
    write_json(os.path.join(ctx["run"], "run.json"), document)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "the delta round of the pair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return document_of(ctx["run"])["review"]


def confirming_rows(findings):
    """One clean item list carrying the confirmation rows of the given findings."""
    return confirming(
        "workflow-items-clean.json", [confirmation_row(finding) for finding in findings]
    )


def test_the_review_of_one_repository_keeps_its_single_shape_with_no_targets_and_no_work_dirs(
    run, tmp_path
):
    """atelier workflow T34: the review of one repository keeps its single shape"""
    ctx = review_ready(run, str(tmp_path), items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T34: the review of one repository exited " + str(status) + ": " + repr(output)
    )
    review = document_of(ctx["run"])["review"]
    assert "targets" not in review, (
        "T34: the review of one repository sealed the targets " + repr(review.get("targets"))
    )
    assert "workDirs" not in review, (
        "T34: the review of one repository sealed the work dirs " + repr(review.get("workDirs"))
    )
    assert (
        review["workDir"] == os.path.realpath(work)
        and review["itemsSha256"]
        == hashlib.sha256(read_bytes(os.path.join(work, "items.json"))).hexdigest()
    ), "T34: the review of one repository sealed the work dir " + repr(
        (review.get("workDir"), review.get("itemsSha256"))
    )
    assert (review["verdict"], review["gate"]) == ("PASS", "blocked"), (
        "T34: the review of one repository sealed "
        + repr((review.get("verdict"), review.get("gate")))
    )
    assert [row["repo"] for row in review["findings"]] == ["repo"], (
        "T34: the review of one repository sealed the findings " + repr(review["findings"])
    )


def test_each_work_dir_binds_to_the_target_whose_out_dir_holds_it(run, tmp_path):
    """atelier workflow T33: each work dir binds to the target whose out dir holds it"""
    ctx = pair_review_ready(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T33: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work_a = pair_review_work(ctx, "repo-a", 1, review_items([]))
    work_b = pair_review_work(ctx, "repo-b", 1, review_items([]))

    # An outside work dir is refused.
    review_dir = os.path.join(os.path.realpath(ctx["run"]), "review")
    outside = os.path.join(review_dir, "elsewhere.work")
    shutil.copytree(work_a, outside)
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", outside, "--work", work_b, request_id="W-0"
    )
    assert status == 1, "T33: the outside work dir exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T33: the outside work dir carries " + repr(receipt["code"])
    )
    assert receipt["reason"].startswith(
        "the review work dir " + os.path.realpath(outside) + " is outside the sealed directory"
    ), "T33: the outside work dir reasons " + repr(receipt["reason"])

    # Two work dirs of one target are refused.
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", outside, request_id="W-0b"
    )
    assert status == 1, "T33: the doubled target exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T33: the doubled target carries " + repr(receipt["code"])
    )

    # A target left without a work dir is refused.
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, request_id="W-0c"
    )
    assert status == 1, "T33: the missing target exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T33: the missing target carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == "the review of repo-b received no work dir", (
        "T33: the missing target reasons " + repr(receipt["reason"])
    )
    assert document_of(ctx["run"])["state"] == "review-open", (
        "T33: the refused bindings left the run in "
        + repr(document_of(ctx["run"])["state"])
    )

    # The order of the work dirs names no target: each one binds by its sealed out dir.
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_b, "--work", work_a, request_id="W-1"
    )
    assert status == 0, (
        "T33: the reversed work dirs exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    review = document_of(ctx["run"])["review"]
    assert {row["repo"]: row["workDir"] for row in review["targets"]} == {
        "repo-a": os.path.realpath(work_a),
        "repo-b": os.path.realpath(work_b),
    }, "T33: the reversed work dirs bound " + repr(review["targets"])


def test_review_start_writes_one_confirm_file_per_target_with_only_that_repository_findings(
    run, tmp_path
):
    """atelier workflow T35: review-start writes one confirm file per target with its own findings"""
    ctx = pair_review_ready(run, os.path.join(str(tmp_path), "pair"))
    pair_blocked_round(run, ctx)
    review = pair_delta_round(run, ctx)
    review_dir = os.path.join(os.path.realpath(ctx["run"]), "review")
    asked = os.path.join(review_dir, "repo-b", "confirm-r2.json")
    assert os.path.isfile(asked), "T35: the delta round wrote no confirm input at " + asked
    assert read_json(asked) == {
        "schema": "pablo-code-review/confirms/v1",
        "findings": [
            {
                "round": 1,
                "id": "B1",
                "severity": "MEDIUM",
                "location": "lib/y.py:1-2",
                "title": "the medium item of repo-b",
            }
        ],
    }, "T35: the confirm input of repo-b is " + repr(read_json(asked))
    mine = os.path.join(review_dir, "repo-a", "confirm-r2.json")
    assert os.path.isfile(mine), "T35: the delta round wrote no confirm input at " + mine
    assert read_json(mine) == {
        "schema": "pablo-code-review/confirms/v1",
        "findings": [
            {
                "round": 1,
                "id": "A1",
                "severity": "HIGH",
                "location": "src/x.py:1-2",
                "title": "the high item of repo-a",
            }
        ],
    }, "T35: the confirm input of repo-a is " + repr(read_json(mine))
    assert [row["repo"] for row in review["confirms"]] == ["repo-a", "repo-b"], (
        "T35: the delta round confirms " + repr(review["confirms"])
    )

    # A run of one repository keeps its confirm file at the review root.
    single_base = os.path.join(str(tmp_path), "single")
    single = review_ready(run, single_base, items="workflow-items-medium.json")
    work = review_work(single, 1, single["items"])
    status, output, error = change(run, single["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T35: the single blocking review exited " + str(status) + ": " + repr(output)
    )
    repair_cycle(run, single, single_base, 1)
    status, output, error = change(run, single["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T35: the single delta round exited " + str(status) + ": " + repr(output)
    )
    single_review = document_of(single["run"])["review"]
    root = os.path.join(single_review["outDir"], "confirm-r2.json")
    assert os.path.isfile(root), "T35: the single delta round wrote no confirm input at " + root
    assert read_json(root) == {
        "schema": "pablo-code-review/confirms/v1",
        "findings": [
            {
                "round": 1,
                "id": "M1",
                "severity": "MEDIUM",
                "location": "src/example.py:1-2",
                "title": "the fixture finding",
            }
        ],
    }, "T35: the confirm input of the single run is " + repr(read_json(root))


def test_a_delta_round_confirms_only_the_findings_of_its_own_repository(run, tmp_path):
    """atelier workflow T36: a delta round confirms only the findings of its own repository"""
    ctx = pair_review_ready(run, os.path.join(str(tmp_path), "pair"))
    pair_blocked_round(run, ctx)
    review = pair_delta_round(run, ctx)
    asked = {row["repo"]: row for row in review["confirms"]}
    heads = {name: git(ctx["repos"][name], "rev-parse", "HEAD") for name in ("repo-a", "repo-b")}
    work_a = pair_review_work(ctx, "repo-a", 2, confirming_rows([asked["repo-a"]]), base=heads["repo-a"])
    work_b = pair_review_work(ctx, "repo-b", 2, confirming_rows([asked["repo-b"]]), base=heads["repo-b"])
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", work_b, request_id="W-2"
    )
    assert status == 0, (
        "T36: the round that answers its own findings exited "
        + str(status)
        + ": "
        + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T36: the answered delta round left the run in " + repr(document["state"])
    )

    # A target that skips the finding of its own repository is refused.
    other = pair_review_ready(run, os.path.join(str(tmp_path), "skipping"))
    pair_blocked_round(run, other)
    skipping = pair_delta_round(run, other)
    kept = {row["repo"]: row for row in skipping["confirms"]}
    heads = {
        name: git(other["repos"][name], "rev-parse", "HEAD") for name in ("repo-a", "repo-b")
    }
    silent_a = pair_review_work(
        other, "repo-a", 2, confirming_rows([]), base=heads["repo-a"]
    )
    answered_b = pair_review_work(
        other, "repo-b", 2, confirming_rows([kept["repo-b"]]), base=heads["repo-b"]
    )
    status, output, error = change(
        run,
        other["run"],
        "review-record",
        "--work",
        silent_a,
        "--work",
        answered_b,
        request_id="W-2",
    )
    assert status == 1, (
        "T36: the skipped own finding exited " + str(status) + ": " + repr(output)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "REVIEW_BLOCKED", (
        "T36: the skipped own finding carries " + repr(receipt["code"])
    )
    assert "r1:repo-a:A1" in receipt["reason"], (
        "T36: the skipped own finding reasons " + repr(receipt["reason"])
    )


def test_a_finding_row_names_the_repository_of_the_target_that_left_it(run, tmp_path):
    """atelier workflow T32: a finding row names the repository of the target that left it"""
    ctx = pair_review_ready(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T32: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work_a = pair_review_work(
        ctx,
        "repo-a",
        1,
        review_items([review_item("A1", "HIGH", "src/x.py", "the high item of repo-a")]),
    )
    work_b = pair_review_work(
        ctx,
        "repo-b",
        1,
        review_items([review_item("B1", "MEDIUM", "lib/y.py", "the medium item of repo-b")]),
    )
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", work_b, request_id="W-1"
    )
    assert status == 0, (
        "T32: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    review = document_of(ctx["run"])["review"]
    assert review["findings"] == [
        {
            "round": 1,
            "repo": "repo-a",
            "id": "A1",
            "severity": "HIGH",
            "location": "src/x.py:1-2",
            "title": "the high item of repo-a",
        },
        {
            "round": 1,
            "repo": "repo-b",
            "id": "B1",
            "severity": "MEDIUM",
            "location": "lib/y.py:1-2",
            "title": "the medium item of repo-b",
        },
    ], "T32: the blocked round sealed the findings " + repr(review["findings"])


def test_a_run_of_one_repository_keeps_one_range_one_commit_per_step_and_one_receipt(
    run, tmp_path
):
    """atelier workflow T29: the single-repository run is unchanged"""
    ctx = two_step_plan_commits(run, str(tmp_path), "T29")
    head = git(ctx["repo"], "rev-parse", "HEAD")
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T29: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    block = candidates_file(ctx, [])
    status, output, error = change(
        run, ctx["run"], "refactor-decide", "--pass", "1", "--candidates", block, request_id="F-2"
    )
    assert status == 0, (
        "T29: refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T29: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    review = document["review"]
    assert review["objective"] == ctx["head"] + ".." + head, (
        "T29: the review of one repository sealed the objective " + repr(review.get("objective"))
    )
    assert (
        review["base"] == ctx["head"]
        and review["rangeBase"] == ctx["head"]
        and review["head"] == head
    ), "T29: the review of one repository sealed the range " + repr(review)
    assert "targets" not in review, (
        "T29: the review of one repository sealed the targets " + repr(review.get("targets"))
    )
    assert "workDirs" not in review, (
        "T29: the review of one repository sealed the work dirs " + repr(review.get("workDirs"))
    )
    assert review["outDir"] == os.path.join(os.path.realpath(ctx["run"]), "review"), (
        "T29: the review of one repository sealed the directory " + repr(review.get("outDir"))
    )
    work = review_work(ctx, 1, "workflow-items-clean.json", head=head)
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, request_id="W-1"
    )
    assert status == 0, (
        "T29: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T29: the clean review of one repository left the run in " + repr(document["state"])
    )
    assert document["review"]["workDir"] == os.path.realpath(work), (
        "T29: the review of one repository sealed the work dir "
        + repr(document["review"]["workDir"])
    )
    assert document["review"]["gate"] == "clean", (
        "T29: the review of one repository sealed the gate " + repr(document["review"]["gate"])
    )
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "2", (
        "T29: the run committed "
        + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD"))
        + " commits for its two steps"
    )
    assert [row["requestId"] for row in document["receipts"] if row["requested"] == "commit"] == [
        "WF-COMMIT-S1/commit/repo",
        "WF-COMMIT-S2/commit/repo",
    ], "T29: the run committed with the receipts " + repr(
        [row["requestId"] for row in document["receipts"] if row["requested"] == "commit"]
    )
    assert document["attempt"]["commitReceipts"] == [
        {
            "repo": "repo",
            "requestId": "WF-COMMIT-S2/commit/repo",
            "paths": ["src/two.py"],
            "head": head,
        }
    ], "T29: the last commit of the run carries " + repr(document["attempt"]["commitReceipts"])
    status, output, error = change(run, ctx["run"], "verify", request_id="Y-1")
    assert status == 0, (
        "T29: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "verified", (
        "T29: the verification of one repository left the run in "
        + repr(document_of(ctx["run"])["state"])
    )


def test_a_run_of_two_repositories_closes_verified_with_one_commit_receipt_each(
    run, tmp_path
):
    """atelier workflow T33: the whole chain of a two-repository run"""
    ctx = two_repository_attempt(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 0, (
        "T33: the close of both repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )

    # The guarded ledger of the attempt names both repositories, their branches and their steps.
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", (
        "T33: the close left the run in " + repr(document["state"])
    )
    assert [
        (repo["name"], repo["dir"], repo["branch"], repo["head"])
        for repo in document["repos"]
    ] == [
        (
            name,
            os.path.realpath(ctx["repos"][name]),
            branch,
            git(ctx["repos"][name], "rev-parse", "HEAD"),
        )
        for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b"))
    ], "T33: the close registered the repositories " + repr(document["repos"])
    attempt = document["attempt"]
    assert [(row["number"], row["repo"]) for row in attempt["steps"]] == [
        (1, "repo-a"),
        (2, "repo-b"),
    ], "T33: the guarded attempt sealed the steps " + repr(attempt["steps"])
    assert attempt["paths"] == ["src/x.py", "lib/y.py"], (
        "T33: the guarded attempt measured " + repr(attempt.get("paths"))
    )
    assert [attempt["trees"][name]["paths"] for name in ("repo-a", "repo-b")] == [
        ["src/x.py"],
        ["lib/y.py"],
    ], "T33: the guarded attempt sealed the trees " + repr(attempt.get("trees"))

    # Each repository commits the step of its own paths, on the branch init registered for it.
    heads = {
        name: git(ctx["repos"][name], "rev-parse", "HEAD") for name in ("repo-a", "repo-b")
    }
    for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b")):
        assert git(ctx["repos"][name], "rev-parse", "--abbrev-ref", "HEAD") == branch, (
            "T33: " + name + " is on " + repr(git(ctx["repos"][name], "rev-parse", "--abbrev-ref", "HEAD"))
        )
        assert git(ctx["repos"][name], "rev-list", "--count", ctx["heads"][name] + "..HEAD") == "1", (
            "T33: "
            + name
            + " carries "
            + repr(git(ctx["repos"][name], "rev-list", "--count", ctx["heads"][name] + "..HEAD"))
            + " commits"
        )
    document = document_of(ctx["run"])
    steps = document["attempt"]["steps"]
    assert steps[0]["commitReceipts"] == [
        {
            "repo": "repo-a",
            "requestId": "CM-1/commit/repo-a",
            "paths": ["src/x.py"],
            "head": heads["repo-a"],
        }
    ], "T33: the receipt of repo-a is " + repr(steps[0].get("commitReceipts"))
    assert steps[1]["commitReceipts"] == [
        {
            "repo": "repo-b",
            "requestId": "CM-1/commit/repo-b",
            "paths": ["lib/y.py"],
            "head": heads["repo-b"],
        }
    ], "T33: the receipt of repo-b is " + repr(steps[1].get("commitReceipts"))
    assert [repo["head"] for repo in document["repos"]] == [
        heads["repo-a"],
        heads["repo-b"],
    ], "T33: the registered heads are " + repr([repo["head"] for repo in document["repos"]])

    # The refactor stage closes on an empty candidate block over the range of both repositories.
    refactor_closed(run, ctx, request_id="F-9")
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", (
        "T33: the empty refactor closure left the run in " + repr(document["state"])
    )
    stage = document["refactor"]
    assert stage["status"] == "empty" and stage["candidates"] == [], (
        "T33: the refactor stage closed on " + repr(stage)
    )
    assert [row["repo"] for row in stage["ranges"]] == ["repo-a", "repo-b"], (
        "T33: the refactor stage read the ranges " + repr(stage.get("ranges"))
    )

    # One review round over both repositories aggregates into one clean gate.
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T33: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T33: review-start left the run in " + repr(document["state"])
    )
    assert [target["repo"] for target in document["review"]["targets"]] == [
        "repo-a",
        "repo-b",
    ], "T33: the review sealed the targets " + repr(document["review"].get("targets"))
    work_a = pair_review_work(
        ctx,
        "repo-a",
        1,
        review_items(
            [
                review_item("A1", "LOW", "src/x.py", "the low item of repo-a"),
                review_item("A2", "NIT", "src/x.py", "the nit item of repo-a"),
            ]
        ),
    )
    work_b = pair_review_work(
        ctx,
        "repo-b",
        1,
        review_items([review_item("B1", "LOW", "lib/y.py", "the low item of repo-b")]),
    )
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work_a, "--work", work_b, request_id="W-1"
    )
    assert status == 0, (
        "T33: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T33: the clean review left the run in " + repr(document["state"])
    )
    review = document["review"]
    assert review["gate"] == "clean" and review["verdict"] == "PASS", (
        "T33: the aggregate sealed the gate "
        + repr(review.get("gate"))
        + " and the verdict "
        + repr(review.get("verdict"))
    )
    assert review["counts"] == {
        "BLOCK": 0,
        "HIGH": 0,
        "MEDIUM": 0,
        "LOW": 2,
        "NIT": 1,
        "GAP": 0,
        "QUESTION": 0,
        "FYI": 0,
    }, "T33: the aggregate sealed the counts " + repr(review.get("counts"))
    assert "workDirs" not in review, (
        "T33: the aggregate sealed the work dirs " + repr(review.get("workDirs"))
    )
    assert [row["workDir"] for row in review["targets"]] == [
        os.path.realpath(work) for work in (work_a, work_b)
    ], "T33: the targets sealed the work dirs " + repr(review.get("targets"))
    assert review["findings"] == [], (
        "T33: the clean aggregate sealed the findings " + repr(review.get("findings"))
    )

    # The verification and the close walk both repositories and end the run verified.
    status, output, error = change(run, ctx["run"], "verify", request_id="Y-1")
    assert status == 0, (
        "T33: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "verified" and document["verdict"] == "verified", (
        "T33: the verification left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )
    status, output, error = change(run, ctx["run"], "complete", request_id="Z-1")
    assert status == 0, (
        "T33: complete exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["code"] is None, (
        "T33: complete carries " + repr(json.loads(output)["code"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "completed" and document["verdict"] == "verified", (
        "T33: complete left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )
    assert [repo["head"] for repo in document["repos"]] == [
        heads["repo-a"],
        heads["repo-b"],
    ], "T33: the closed run holds the heads " + repr([repo["head"] for repo in document["repos"]])
    assert document["attempt"]["commitReceipts"] == steps[0]["commitReceipts"] + steps[1]["commitReceipts"], (
        "T33: the closed run holds one commit receipt per repository "
        + repr(document["attempt"].get("commitReceipts"))
    )


def test_the_baseline_payload_and_the_coverage_metadata_pair_each_repository_with_its_own_workspace(
    tmp_path,
):
    """atelier workflow T10: one row per declared repository in both projections"""
    goal_text = goal_bytes(("src",), ("python3", "-V")).decode("utf-8")
    document = {
        "schemaVersion": 4,
        "runId": "run-multi",
        "state": "baselined",
        "goalText": goal_text,
        "goalSha256": hashlib.sha256(goal_text.encode("utf-8")).hexdigest(),
        "approvedPlanSha256": "0" * 64,
        "repos": [
            {
                "name": "repo-a",
                "dir": str(tmp_path / "repo-a"),
                "branch": "run-a",
                "head": "head-a",
            },
            {
                "name": "repo-b",
                "dir": str(tmp_path / "repo-b"),
                "branch": "run-b",
                "head": "head-b",
            },
        ],
        "workspaces": [
            {"repo": "repo-a", "branch": "run-a", "baseCommit": "base-a"},
            {"repo": "repo-b", "branch": "run-b", "baseCommit": "base-b"},
        ],
    }
    expected = [
        {"repo": "repo-a", "branch": "run-a", "head": "head-a", "baseCommit": "base-a"},
        {"repo": "repo-b", "branch": "run-b", "head": "head-b", "baseCommit": "base-b"},
    ]
    checks = machine.approved_checks(document)
    assert isinstance(checks, machine.Pass), (
        "T10: the approved checks of the run do not read: " + repr(checks)
    )
    payload = machine.baseline_payload(document, checks.value)
    assert payload == {
        "command": "baseline",
        "repositories": [
            dict(row, check={"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000})
            for row in expected
        ],
    }, "T10: the baseline payload of the two repositories is " + repr(payload)
    coverage = machine.coverage_metadata(document, 1)
    assert coverage["evidence"] == {"repositories": expected}, (
        "T10: the coverage evidence of the two repositories is " + repr(coverage["evidence"])
    )


def test_implement_start_names_the_repository_whose_head_is_not_the_one_the_step_opens_on(
    run, tmp_path
):
    """atelier workflow T11: the refusal names the repository of the step"""
    ctx = open_repository_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T11: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1-1"
    )
    assert status == 0, (
        "T11: the open of step 1 exited " + str(status) + ": " + repr(output)
    )
    sealed = document_of(ctx["run"])["attempt"]["baseHeads"]
    assert sealed == {
        "repo-a": ctx["heads"]["repo-a"],
        "repo-b": ctx["heads"]["repo-b"],
    }, "T11: the attempt opened before the move sealed " + repr(sealed)
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "lib"), exist_ok=True)
    with open(
        os.path.join(ctx["repos"]["repo-b"], "lib", "y.py"), "w", encoding="utf-8"
    ) as handle:
        handle.write("def y():\n    return 1\n")
    git(ctx["repos"]["repo-b"], "add", "lib/y.py")
    git(ctx["repos"]["repo-b"], "commit", "-q", "-m", "moved")
    moved = git(ctx["repos"]["repo-b"], "rev-parse", "HEAD")

    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "2", request_id="I-1-2"
    )
    assert status == 1, (
        "T11: the open of step 2 exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "WORKSPACE_MISMATCH", (
        "T11: the refused open of step 2 carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == (
        "repo-b: HEAD is " + moved + ", step 2 opens on " + ctx["heads"]["repo-b"]
    ), "T11: the refusal reasons " + repr(receipt["reason"])


def test_the_guard_of_a_baseline_that_cannot_read_its_check_carries_its_repository_name_only_when_several_are_declared(
    run, tmp_path
):
    """atelier workflow T317: the per-repository guard detail names its repository only when the run declares several."""
    oversize = ("python3", "-c", "import sys; sys.stdout.write('x' * 2000000)")
    pair = open_pair(run, str(tmp_path / "pair"), oversize)
    status, output, error = baseline_of(run, pair)
    assert status == 1, (
        "T317: the oversize baseline of two repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    detail = json.loads(output)["guard"]["checks"][0]["detail"]
    assert detail.startswith("repo-a: EVIDENCE_TOO_LARGE: "), (
        "T317: the guard detail of a two-repository run is " + repr(detail)
    )
    single = open_run(run, str(tmp_path / "single"), check_argv=oversize)
    status, output, error = baseline_of(run, single)
    assert status == 1, (
        "T317: the oversize baseline of one repository exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    detail = json.loads(output)["guard"]["checks"][0]["detail"]
    assert detail.startswith("EVIDENCE_TOO_LARGE: "), (
        "T317: the guard detail of a one-repository run is " + repr(detail)
    )


def test_the_request_fingerprint_of_a_review_record_folds_every_work_dir(run, tmp_path):
    """atelier workflow T318: the request fingerprint of a review-record folds every work dir"""
    ctx = review_ready(run, str(tmp_path))
    work = review_work(ctx, 1, ctx["items"])
    other = os.path.join(ctx["run"], "review", "second.work")
    os.makedirs(other, exist_ok=True)
    for name in ("diff.patch", "items.json", "manifest.json"):
        shutil.copyfile(os.path.join(work, name), os.path.join(other, name))
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, "--work", other, request_id="W-1"
    )
    assert status == 1, (
        "T318: the review of one repository handed two work dirs exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "REVIEW_BLOCKED", (
        "T318: the review of one repository handed two work dirs carries "
        + repr(printed_code(output))
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T318: the refused review left the run in " + repr(document["state"])
    )
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, request_id="W-1"
    )
    assert status == 2, (
        "T318: the corrected review under the same request id exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    assert json.loads(output)["error"]["code"] == "REQUEST_ID_CONFLICT", (
        "T318: the corrected review under the same request id carries " + repr(output)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-open", (
        "T318: the conflicting retry left the run in " + repr(document["state"])
    )
    assert document["review"]["gate"] is None, (
        "T318: the conflicting retry recorded the gate " + repr(document["review"]["gate"])
    )
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, request_id="W-2"
    )
    assert status == 0, (
        "T318: the corrected review under a fresh request id exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T318: the corrected review left the run in " + repr(document["state"])
    )
    assert document["review"]["gate"] == "clean", (
        "T318: the corrected review recorded the gate " + repr(document["review"]["gate"])
    )


def test_implement_start_names_the_run_directory_once_and_every_other_path_relative(run, tmp_path):
    """atelier workflow T10: implement-start names the run directory once and every other path relative"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T10: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T10: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    run_dir = os.path.abspath(ctx["run"])
    assert output.count(run_dir) == 1, (
        "T10: the printed block names the run directory "
        + str(output.count(run_dir))
        + " times: "
        + repr(output)
    )
    assert "report: staging/step-1/report.md" in output.split("\n"), (
        "T10: the printed block carries " + repr(output)
    )


def test_the_dispatch_block_keeps_the_sealed_step_line_byte_identical(run, tmp_path):
    """atelier workflow T11: the dispatch block keeps the sealed step line byte-identical"""
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T11: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T11: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    line = derived_dispatch(read_bytes(ctx["plan"]))
    assert output.splitlines()[-1] == line, "T11: the dispatch block carries " + repr(output)
    sealed = document_of(ctx["run"])["attempt"]
    assert sealed["dispatchSha256"] == hashlib.sha256(line.encode("utf-8")).hexdigest(), (
        "T11: the sealed dispatch hash is " + repr(sealed["dispatchSha256"])
    )
    assert sealed["steps"][0]["dispatchSha256"] == sealed["dispatchSha256"], (
        "T11: the sealed step carries " + repr(sealed["steps"][0])
    )
    revision = revision_of(ctx["run"])
    status, replay, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T11: the replay exited " + str(status) + ": " + repr(replay) + " " + repr(error)
    )
    assert replay == output, "T11: the replay printed " + repr(replay)
    assert revision_of(ctx["run"]) == revision, (
        "T11: the replay left the run at revision " + repr(revision_of(ctx["run"]))
    )


def test_review_start_prints_one_block_per_target_with_the_out_dir_relative(run, tmp_path):
    """atelier workflow T12: review-start prints one block per target with the out dir relative"""
    ctx = open_repository_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        depends=["none", "1"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T12: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number, name, relative in ((1, "repo-a", "src/x.py"), (2, "repo-b", "lib/y.py")):
        status, output, error = change(
            run,
            ctx["run"],
            "implement-start",
            "--step",
            str(number),
            request_id="I-1-" + str(number),
        )
        assert status == 0, (
            "T12: the open of step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
        path = os.path.join(ctx["repos"][name], relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("def step" + str(number) + "():\n    return " + str(number) + "\n")
        status, output, error = change(
            run, ctx["run"], "step-close", request_id="CM-" + str(number)
        )
        assert status == 0, (
            "T12: the close of step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
    refactor_closed(run, ctx, request_id="F")

    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T12: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    lines = output.splitlines()
    starts = [index for index, line in enumerate(lines) if line.startswith("run-dir: ")]
    assert len(starts) == 2, (
        "T12: review-start printed " + str(len(starts)) + " dispatch blocks: " + repr(output)
    )
    run_dir = os.path.abspath(ctx["run"])
    blocks = {}
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        text = "\n".join(lines[start:end])
        fields = dict(row.split(": ", 1) for row in lines[start:end] if ": " in row)
        blocks[fields.get("repo")] = fields
        assert text.splitlines()[0] == "run-dir: " + run_dir, (
            "T12: the dispatch block opens with " + repr(text.splitlines()[0])
        )
        assert text.count(run_dir) == 1, (
            "T12: the block of "
            + str(fields.get("repo"))
            + " names the run directory "
            + str(text.count(run_dir))
            + " times: "
            + repr(text)
        )
    assert set(blocks) == {"repo-a", "repo-b"}, (
        "T12: the dispatch blocks name " + repr(sorted(str(name) for name in blocks))
    )
    for name in ("repo-a", "repo-b"):
        assert blocks[name].get("out-dir") == "review/" + name, (
            "T12: the block of " + name + " carries the out dir " + repr(blocks[name].get("out-dir"))
        )


def test_step_close_seals_the_report_measures_the_guard_and_commits_in_one_invocation(run, tmp_path):
    """atelier workflow T13: one invocation seals the report, measures the guard and commits"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T13: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T13: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")

    status, output, error = change(run, ctx["run"], "step-close", "--step", "1", request_id="SC-1")
    assert status == 0, (
        "T13: step-close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipts = json.loads(output)["receipts"]
    assert [receipt["requested"] for receipt in receipts] == [
        "implement-record",
        "guard",
        "commit",
    ], "T13: step-close committed " + repr([receipt.get("requested") for receipt in receipts])
    head = git(ctx["repo"], "rev-parse", "HEAD")
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T13: the repository carries "
        + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD"))
        + " commit(s) after the base"
    )
    assert receipts[2]["paths"] == ["src/example.py"], (
        "T13: the commit receipt carries the paths " + repr(receipts[2].get("paths"))
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T13: the close left " + repr(document["state"])
    assert document["attempt"]["steps"][0].get("commitHead") == head, (
        "T13: the step carries " + repr(document["attempt"]["steps"][0])
    )


def test_step_close_emits_one_commit_receipt_per_repository_of_the_attempt(run, tmp_path):
    """atelier workflow T14: step-close emits one commit receipt per repository"""
    ctx = open_repository_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        depends=["none", "none"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T14: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T14: the open of step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
    for number, name, relative in ((1, "repo-a", "src/x.py"), (2, "repo-b", "lib/y.py")):
        staged_report(ctx, number)
        path = os.path.join(ctx["repos"][name], relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("def f():\n    return " + str(number) + "\n")

    status, output, error = change(run, ctx["run"], "step-close", request_id="SC-1")
    assert status == 0, (
        "T14: step-close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipts = json.loads(output)["receipts"]
    commits = [receipt for receipt in receipts if receipt.get("requested") == "commit"]
    assert len(commits) == 2, (
        "T14: step-close committed "
        + repr([receipt.get("requested") for receipt in receipts])
    )
    document = document_of(ctx["run"])
    for index, (name, relative) in enumerate((("repo-a", "src/x.py"), ("repo-b", "lib/y.py"))):
        head = git(ctx["repos"][name], "rev-parse", "HEAD")
        rows = document["attempt"]["steps"][index].get("commitReceipts") or []
        assert [row.get("repo") for row in rows] == [name], (
            "T14: the receipt of " + name + " is " + repr(rows)
        )
        assert rows[0].get("head") == head, (
            "T14: the receipt of " + name + " names the head " + repr(rows[0].get("head"))
        )
        assert rows[0].get("paths") == [relative], (
            "T14: the receipt of " + name + " names the paths " + repr(rows[0].get("paths"))
        )
        assert name in commits[index].get("reason", ""), (
            "T14: the commit receipt " + str(index + 1) + " reasons " + repr(commits[index].get("reason"))
        )


def test_a_red_guard_stops_step_close_before_any_commit(run, tmp_path):
    """atelier workflow T15: a red guard stops step-close before any commit"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T15: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T15: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    with open(os.path.join(ctx["repo"], "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("a path the step does not allow\n")
    head = git(ctx["repo"], "rev-parse", "HEAD")

    status, output, error = change(run, ctx["run"], "step-close", "--step", "1", request_id="SC-1")
    assert status == 1, (
        "T15: step-close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipts = json.loads(output)["receipts"]
    assert [receipt["requested"] for receipt in receipts] == ["implement-record", "guard"], (
        "T15: step-close committed "
        + repr([receipt.get("requested") for receipt in receipts])
        + " receipts"
    )
    assert receipts[1]["code"] == "DIFF_OUTSIDE_PATHS", (
        "T15: the guard receipt carries " + repr(receipts[1].get("code"))
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == head, (
        "T15: the refused close moved HEAD to " + repr(git(ctx["repo"], "rev-parse", "HEAD"))
    )
    document = document_of(ctx["run"])
    assert document["attempt"]["steps"][0].get("commitReceipt") is None, (
        "T15: the step carries " + repr(document["attempt"]["steps"][0].get("commitReceipt"))
    )


def test_step_close_replays_the_same_receipts_and_writes_nothing(run, tmp_path):
    """atelier workflow T16: step-close replays the same receipts and writes nothing"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T16: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T16: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    opened = revision_of(ctx["run"])

    status, output, error = call(
        run,
        ctx["run"],
        "step-close",
        "--step",
        "1",
        "--request-id",
        "SC-1",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, (
        "T16: step-close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    settled = revision_of(ctx["run"])
    closed = read_bytes(os.path.join(ctx["run"], "run.json"))

    status, replay, error = call(
        run,
        ctx["run"],
        "step-close",
        "--step",
        "1",
        "--request-id",
        "SC-1",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, (
        "T16: the replay exited " + str(status) + ": " + repr(replay) + " " + repr(error)
    )
    assert replay == output, "T16: the replay printed " + repr(replay)
    assert revision_of(ctx["run"]) == settled, (
        "T16: the replay left the run at revision " + repr(revision_of(ctx["run"]))
    )
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == closed, (
        "T16: the replay rewrote the run document"
    )


def test_the_folded_intermediate_commands_exit_two_and_mutate_nothing(run, tmp_path):
    """atelier workflow T17: the folded intermediates are no longer commands"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T17: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    opened = revision_of(ctx["run"])
    before = read_bytes(os.path.join(ctx["run"], "run.json"))
    folded = (
        ("step-close",),
        ("guard",),
        ("commit",),
        ("implement-record", "--step", "1"),
        ("repair-record", "--reports", ctx["run"]),
        ("refactor-detect",),
    )
    for argv in folded:
        status, output, error = call(
            run,
            ctx["run"],
            *argv,
            "--request-id",
            "T17-1",
            "--expected-revision",
            str(opened),
        )
        assert status == 2, (
            "T17: " + argv[0] + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        assert read_bytes(os.path.join(ctx["run"], "run.json")) == before, (
            "T17: " + argv[0] + " wrote the run document"
        )
        assert revision_of(ctx["run"]) == opened, (
            "T17: " + argv[0] + " left the run at revision " + repr(revision_of(ctx["run"]))
        )
        if argv == folded[0]:
            assert error == "", (
                "T17: step-close was refused by the command line: " + repr(error)
            )
            assert json.loads(output)["error"]["code"] == "STORE_INCONSISTENT", (
                "T17: step-close reported " + repr(output)
            )
        else:
            assert "invalid choice: '" + argv[0] + "'" in error, (
                "T17: " + argv[0] + " was not refused by the command line: " + repr(error)
            )


def test_refactor_decide_seals_the_candidate_block_on_its_first_pass(run, tmp_path):
    """atelier workflow T18: refactor-decide seals the candidate block on its first pass"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T18: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rows = candidate_rows()
    block = candidates_file(ctx, rows)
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
        request_id="F-2",
    )
    assert status == 0, (
        "T18: refactor-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = status_document(run, ctx)
    assert document["refactor"]["candidates"] == rows, (
        "T18: the first pass sealed " + repr(document["refactor"]["candidates"])
    )

    absent = committed_run(run, os.path.join(str(tmp_path), "absent"))
    status, output, error = change(run, absent["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T18: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    missing = candidates_file(absent, rows)
    os.remove(missing)
    staged_absent = missing
    status, output, error = change(
        run,
        absent["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        staged_absent,
        request_id="F-2",
    )
    assert status == 2, (
        "T18: refactor-decide without candidates exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert staged_absent in output, (
        "T18: the refusal names " + repr(output) + " and not " + repr(staged_absent)
    )
    assert status_document(run, absent)["refactor"]["candidates"] is None, (
        "T18: the refusal sealed "
        + repr(status_document(run, absent)["refactor"]["candidates"])
    )


def test_the_first_selection_pass_requires_the_candidates_flag(run, tmp_path):
    """atelier workflow T408: the first selection pass requires the candidates flag"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T408: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    candidates_file(ctx, [])
    before = revision_of(ctx["run"])
    status, output, error = change(
        run, ctx["run"], "refactor-decide", "--pass", "1", request_id="F-2"
    )
    assert status == 2, (
        "T408: the first pass without --candidates exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert "--candidates" in json.loads(output)["error"]["detail"], (
        "T408: the refusal of the first pass names " + repr(output)
    )
    assert revision_of(ctx["run"]) == before, (
        "T408: the refused first pass moved the run to revision " + repr(revision_of(ctx["run"]))
    )


def test_the_repair_cycle_requires_the_plan_and_manifest_flags(run, tmp_path):
    """atelier workflow T409: the repair cycle requires the plan and manifest flags"""
    base = str(tmp_path)
    repaired = review_ready(run, os.path.join(base, "repair"), items="workflow-items-medium.json")
    status, output, error = change(
        run,
        repaired["run"],
        "review-record",
        "--work",
        review_work(repaired, 1, repaired["items"]),
        request_id="W-1",
    )
    assert status == 0, (
        "T409: the blocking repair round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, repaired["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T409: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    plan = staged_repair_plan(repaired)
    manifest = repair_manifest(run, repaired)
    before = revision_of(repaired["run"])
    status, output, error = change(
        run, repaired["run"], "repair-start", "--manifest", manifest, request_id="Q-1"
    )
    assert status == 2, (
        "T409: the repair start without --plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert "--plan" in json.loads(output)["error"]["detail"], (
        "T409: the refusal of the repair start without --plan names " + repr(output)
    )
    status, output, error = change(
        run, repaired["run"], "repair-start", "--plan", plan, request_id="Q-2"
    )
    assert status == 2, (
        "T409: the repair start without --manifest exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert "--manifest" in json.loads(output)["error"]["detail"], (
        "T409: the refusal of the repair start without --manifest names " + repr(output)
    )
    assert revision_of(repaired["run"]) == before, (
        "T409: the refused repair start moved the run to revision "
        + repr(revision_of(repaired["run"]))
    )


def test_the_refactor_plan_command_requires_the_plan_flag(run, tmp_path):
    """atelier workflow T410: the refactor plan command requires the plan flag"""
    base = str(tmp_path)
    planned = committed_run(run, os.path.join(base, "plan"))
    refactor_selected(run, planned)
    staged_refactor_plan(planned)
    manifest = refactor_manifest(run, planned)
    before = revision_of(planned["run"])
    status, output, error = change(
        run, planned["run"], "refactor-plan", "--manifest", manifest, request_id="F-4"
    )
    assert status == 2, (
        "T410: the refactor plan without --plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert "--plan" in error, (
        "T410: the refusal of the refactor plan without --plan names " + repr(error)
    )
    assert revision_of(planned["run"]) == before, (
        "T410: the refused refactor plan moved the run to revision "
        + repr(revision_of(planned["run"]))
    )


def test_the_repair_cycle_and_the_refactor_plan_seal_the_artifacts_the_flags_name(run, tmp_path):
    """atelier workflow T13: repair-start and refactor-plan seal a plan and manifest named outside the run dir"""
    base = str(tmp_path)
    reports = os.path.join(base, "reports")
    os.makedirs(reports)
    repaired = review_ready(run, os.path.join(base, "repair"), items="workflow-items-medium.json")
    status, output, error = change(
        run,
        repaired["run"],
        "review-record",
        "--work",
        review_work(repaired, 1, repaired["items"]),
        request_id="W-1",
    )
    assert status == 0, (
        "T13: the blocking repair round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, repaired["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T13: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    plan = os.path.join(reports, "repair-plan.md")
    shutil.copyfile(str(FIXTURES / "workflow-repair-plan.md"), plan)
    manifest = os.path.join(reports, "repair-manifest.json")
    shutil.copyfile(repair_manifest(run, repaired), manifest)
    status, output, error = change(
        run,
        repaired["run"],
        "repair-start",
        "--plan",
        plan,
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 0, (
        "T13: the repair start over the reports directory exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(repaired["run"])
    assert document["state"] == "repair-dispatched" and document["attempt"]["kind"] == "repair", (
        "T13: the repair start over the reports directory left the run in "
        + repr(document["state"])
        + " with the attempt "
        + repr(document["attempt"])
    )

    planned = committed_run(run, os.path.join(base, "plan"))
    refactor_selected(run, planned)
    refactoring = os.path.join(reports, "refactor-plan.md")
    shutil.copyfile(str(FIXTURES / "workflow-refactor-plan.md"), refactoring)
    refactor = os.path.join(reports, "refactor-manifest.json")
    shutil.copyfile(refactor_manifest(run, planned), refactor)
    status, output, error = change(
        run,
        planned["run"],
        "refactor-plan",
        "--plan",
        refactoring,
        "--manifest",
        refactor,
        request_id="F-4",
    )
    assert status == 0, (
        "T13: the refactor plan over the reports directory exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(planned["run"])
    assert document["state"] == "refactor-dispatched", (
        "T13: the refactor plan over the reports directory left the run in "
        + repr(document["state"])
    )


def test_a_stale_expected_revision_is_refused_at_the_entry_of_a_fix_close(run, tmp_path):
    """atelier workflow T320: a stale expected revision is refused at the entry of a fix close"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    staged_fix_manifest(ctx)
    status, output, error = change(run, ctx["run"], "repair-start", request_id="K-1")
    assert status == 0, (
        "T320: the direct fix exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    opened = document_of(ctx["run"])
    assert opened["state"] == "fix-dispatched", (
        "T320: the direct fix sealed the attempt in " + repr(opened["state"])
    )
    before = read_bytes(os.path.join(ctx["run"], "run.json"))
    head = git(ctx["repo"], "rev-parse", "HEAD")

    status, output, error = call(
        run,
        ctx["run"],
        "step-close",
        "--request-id",
        "F-1",
        "--expected-revision",
        str(opened["revision"] - 1),
    )
    assert status == 2, (
        "T320: the stale fix close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["error"]["code"] == "REVISION_CONFLICT", (
        "T320: the stale fix close reported " + repr(output)
    )
    after = document_of(ctx["run"])
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == before, (
        "T320: the stale fix close wrote the run document"
    )
    assert after["state"] == "fix-dispatched" and after["revision"] == opened["revision"], (
        "T320: the stale fix close left the run at "
        + repr(after["state"])
        + " revision "
        + repr(after["revision"])
    )
    assert len(after["receipts"]) == len(opened["receipts"]), (
        "T320: the stale fix close sealed the receipts "
        + repr(after["receipts"][len(opened["receipts"]) :])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == head, (
        "T320: the stale fix close moved HEAD to " + repr(git(ctx["repo"], "rev-parse", "HEAD"))
    )


def test_a_repair_close_replays_its_receipts_at_the_earlier_revision(run, tmp_path):
    """atelier workflow T321: a repair close replays its receipts at the earlier revision"""
    base = str(tmp_path)
    ctx = review_ready(run, base)
    document = document_of(ctx["run"])
    items = confirming(
        "workflow-items-block.json",
        [confirmation_row(finding) for finding in document["review"]["confirms"]],
    )
    work = review_work(ctx, 1, items, base=document["review"]["rangeBase"])
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, request_id="W-1"
    )
    assert status == 0, (
        "T321: the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T321: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    manifest = repair_manifest(run, ctx, allowed=("src",))
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 0, (
        "T321: repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    repair_reports(ctx)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 11\n")
    opened = revision_of(ctx["run"])

    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-R1")
    assert status == 0, (
        "T321: the repair close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    closed = json.loads(output)["receipts"]
    assert [receipt["requested"] for receipt in closed] == [
        "repair-record",
        "guard",
        "commit",
    ], "T321: the repair close emitted " + repr([row.get("requested") for row in closed])
    sealed = read_bytes(os.path.join(ctx["run"], "run.json"))
    settled = revision_of(ctx["run"])

    status, replay, error = call(
        run,
        ctx["run"],
        "step-close",
        "--request-id",
        "WF-COMMIT-R1",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, (
        "T321: the repair close replay exited "
        + str(status)
        + ": "
        + repr(replay)
        + " "
        + repr(error)
    )
    assert json.loads(replay)["receipts"] == closed, (
        "T321: the repair close replay printed " + repr(replay)
    )
    assert revision_of(ctx["run"]) == settled, (
        "T321: the repair close replay left the run at revision "
        + repr(revision_of(ctx["run"]))
    )
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == sealed, (
        "T321: the repair close replay rewrote the run document"
    )


def test_a_rejected_candidate_seal_prints_its_own_receipt(run, tmp_path):
    """atelier workflow T322: a rejected candidate seal prints its own receipt"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T322: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rows = candidate_rows()
    rows[1]["id"] = rows[0]["id"]
    block = candidates_file(ctx, rows)
    opened = revision_of(ctx["run"])
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        request_id="F-2",
    )
    assert status == 1, (
        "T322: the rejected candidate seal exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    printed = json.loads(output)
    assert printed["code"] == "TICKET_INVALID", (
        "T322: the rejected candidate seal printed the code " + repr(printed["code"])
    )
    assert rows[0]["id"] in printed["reason"], (
        "T322: the rejection reason " + repr(printed["reason"]) + " names no candidate id"
    )
    assert printed["outcome"] == "rejected", (
        "T322: the rejected candidate seal printed the outcome " + repr(printed["outcome"])
    )
    document = document_of(ctx["run"])
    assert document["receipts"][-1] == printed, (
        "T322: the rejected candidate seal printed "
        + repr(printed)
        + " and stored "
        + repr(document["receipts"][-1])
    )
    assert document["revision"] == opened + 1, (
        "T322: the rejected candidate seal left the run at revision "
        + repr(document["revision"])
    )
    assert document["refactor"]["candidates"] is None, (
        "T322: the rejected candidate seal sealed " + repr(document["refactor"]["candidates"])
    )


def test_a_stale_expected_revision_is_refused_before_the_candidate_seal(run, tmp_path):
    """atelier workflow T323: a stale expected revision is refused before the candidate seal"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T323: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rows = candidate_rows()
    block = candidates_file(ctx, rows)
    opened = document_of(ctx["run"])
    before = read_bytes(os.path.join(ctx["run"], "run.json"))

    status, output, error = call(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        "--request-id",
        "F-2",
        "--expected-revision",
        str(opened["revision"] - 1),
    )
    assert status == 2, (
        "T323: the stale first pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert json.loads(output)["error"]["code"] == "REVISION_CONFLICT", (
        "T323: the stale first pass reported " + repr(output)
    )
    after = document_of(ctx["run"])
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == before, (
        "T323: the stale first pass wrote the run document"
    )
    assert after["revision"] == opened["revision"], (
        "T323: the stale first pass left the run at revision " + repr(after["revision"])
    )
    assert after["refactor"]["candidates"] is None, (
        "T323: the stale first pass sealed " + repr(after["refactor"]["candidates"])
    )
    assert len(after["receipts"]) == len(opened["receipts"]), (
        "T323: the stale first pass sealed the receipts "
        + repr(after["receipts"][len(opened["receipts"]) :])
    )


def test_the_first_refactor_pass_replays_its_decision_receipt(run, tmp_path):
    """atelier workflow T324: the first refactor pass replays its decision receipt"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T324: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rows = candidate_rows()
    block = candidates_file(ctx, rows)
    opened = revision_of(ctx["run"])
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
        request_id="F-2",
    )
    assert status == 0, (
        "T324: the first pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    committed = json.loads(output)
    document = document_of(ctx["run"])
    assert document["refactor"]["candidates"] == rows, (
        "T324: the first pass sealed " + repr(document["refactor"]["candidates"])
    )
    assert document["receipts"][-1] == committed, (
        "T324: the first pass printed "
        + repr(committed)
        + " and stored "
        + repr(document["receipts"][-1])
    )
    sealed = read_bytes(os.path.join(ctx["run"], "run.json"))
    settled = revision_of(ctx["run"])

    status, replay, error = call(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        "--response-file",
        str(FIXTURES / "refactor-response-one-allow-one-deny.json"),
        "--request-id",
        "F-2",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, (
        "T324: the first pass replay exited "
        + str(status)
        + ": "
        + repr(replay)
        + " "
        + repr(error)
    )
    assert json.loads(replay) == committed, (
        "T324: the first pass replay printed " + repr(replay)
    )
    assert revision_of(ctx["run"]) == settled, (
        "T324: the first pass replay left the run at revision " + repr(revision_of(ctx["run"]))
    )
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == sealed, (
        "T324: the first pass replay rewrote the run document"
    )


def test_a_direct_fix_close_replays_its_receipts_at_the_earlier_revision(run, tmp_path):
    """atelier workflow T325: a direct fix close replays its receipts at the earlier revision"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    staged_fix_manifest(ctx)
    status, output, error = change(run, ctx["run"], "repair-start", request_id="K-1")
    assert status == 0, (
        "T325: the direct fix exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 12\n")
    opened = revision_of(ctx["run"])

    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-D1")
    assert status == 0, (
        "T325: the direct fix close exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    closed = json.loads(output)["receipts"]
    assert [receipt["requested"] for receipt in closed] == ["guard", "commit"], (
        "T325: the direct fix close emitted " + repr([row.get("requested") for row in closed])
    )
    sealed = read_bytes(os.path.join(ctx["run"], "run.json"))
    settled = revision_of(ctx["run"])

    status, replay, error = call(
        run,
        ctx["run"],
        "step-close",
        "--request-id",
        "WF-COMMIT-D1",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, (
        "T325: the direct fix close replay exited "
        + str(status)
        + ": "
        + repr(replay)
        + " "
        + repr(error)
    )
    assert json.loads(replay)["receipts"] == closed, (
        "T325: the direct fix close replay printed " + repr(replay)
    )
    assert revision_of(ctx["run"]) == settled, (
        "T325: the direct fix close replay left the run at revision "
        + repr(revision_of(ctx["run"]))
    )
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == sealed, (
        "T325: the direct fix close replay rewrote the run document"
    )


def test_a_refactor_close_replays_its_receipts_at_the_earlier_revision(run, tmp_path):
    """atelier workflow T326: a refactor close replays its receipts at the earlier revision"""
    ctx = committed_run(run, str(tmp_path))
    refactor_selected(run, ctx)
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx),
        "--manifest",
        refactor_manifest(run, ctx),
        request_id="F-4",
    )
    assert status == 0, (
        "T326: the refactor plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n\n\ndef base():\n    return 0\n")
    opened = revision_of(ctx["run"])

    status, output, error = change(run, ctx["run"], "step-close", request_id="WF-COMMIT-F7")
    assert status == 0, (
        "T326: the refactor close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    closed = json.loads(output)["receipts"]
    assert [receipt["requested"] for receipt in closed] == ["guard", "commit"], (
        "T326: the refactor close emitted " + repr([row.get("requested") for row in closed])
    )
    sealed = read_bytes(os.path.join(ctx["run"], "run.json"))
    settled = revision_of(ctx["run"])

    status, replay, error = call(
        run,
        ctx["run"],
        "step-close",
        "--request-id",
        "WF-COMMIT-F7",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, (
        "T326: the refactor close replay exited "
        + str(status)
        + ": "
        + repr(replay)
        + " "
        + repr(error)
    )
    assert json.loads(replay)["receipts"] == closed, (
        "T326: the refactor close replay printed " + repr(replay)
    )
    assert revision_of(ctx["run"]) == settled, (
        "T326: the refactor close replay left the run at revision "
        + repr(revision_of(ctx["run"]))
    )
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == sealed, (
        "T326: the refactor close replay rewrote the run document"
    )


def test_a_stale_expected_revision_is_refused_over_an_already_sealed_candidate_block(
    run, tmp_path
):
    """atelier workflow T327: a stale expected revision is refused over an already sealed candidate block"""
    ctx = committed_run(run, str(tmp_path))
    block = refactor_sealed(
        run, ctx, candidate_rows(), response="refactor-response-one-allow-one-deny.json"
    )
    opened = document_of(ctx["run"])
    before = read_bytes(os.path.join(ctx["run"], "run.json"))

    status, output, error = call(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        "--response-file",
        str(FIXTURES / "refactor-response-one-allow-one-deny.json"),
        "--request-id",
        "F-9",
        "--expected-revision",
        str(opened["revision"] - 1),
    )
    assert status == 2, (
        "T327: the stale first pass over a sealed candidate block exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert json.loads(output)["error"]["code"] == "REVISION_CONFLICT", (
        "T327: the stale first pass over a sealed candidate block reported " + repr(output)
    )
    after = document_of(ctx["run"])
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == before, (
        "T327: the stale first pass over a sealed candidate block wrote the run document"
    )
    assert after["revision"] == opened["revision"], (
        "T327: the stale first pass over a sealed candidate block left the run at revision "
        + repr(after["revision"])
    )
    assert after["refactor"]["decision"] == opened["refactor"]["decision"], (
        "T327: the stale first pass over a sealed candidate block decided "
        + repr(after["refactor"]["decision"])
    )


def test_the_empty_candidate_block_first_pass_replays_its_receipt(run, tmp_path):
    """atelier workflow T328: the empty candidate block first pass replays its receipt"""
    ctx = committed_run(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "refactor-open", request_id="F-1")
    assert status == 0, (
        "T328: refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    block = candidates_file(ctx, [])
    opened = revision_of(ctx["run"])
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        request_id="F-2",
    )
    assert status == 0, (
        "T328: the empty first pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    committed = json.loads(output)
    document = document_of(ctx["run"])
    assert document["refactor"]["status"] == "empty", (
        "T328: the empty first pass left the refactor stage " + repr(document["refactor"])
    )
    sealed = read_bytes(os.path.join(ctx["run"], "run.json"))
    settled = revision_of(ctx["run"])

    status, replay, error = call(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        "1",
        "--candidates",
        block,
        "--request-id",
        "F-2",
        "--expected-revision",
        str(opened),
    )
    assert status == 0, (
        "T328: the empty first pass replay exited "
        + str(status)
        + ": "
        + repr(replay)
        + " "
        + repr(error)
    )
    assert json.loads(replay) == committed, (
        "T328: the empty first pass replay printed " + repr(replay)
    )
    assert revision_of(ctx["run"]) == settled, (
        "T328: the empty first pass replay left the run at revision "
        + repr(revision_of(ctx["run"]))
    )
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == sealed, (
        "T328: the empty first pass replay rewrote the run document"
    )


def test_a_repair_plan_whose_own_line_widens_past_the_union_is_refused_as_outside_the_area(
    run, tmp_path
):
    """atelier workflow T10: a repair plan whose own line widens past the union is refused as outside the area"""
    base = str(tmp_path)
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T10: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T10: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    plan = staged_repair_plan(ctx, paths=[("src", "docs/notes.md")])
    widened = repair_manifest(run, ctx, allowed=("src", "docs/notes.md"))
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        plan,
        "--manifest",
        widened,
        request_id="Q-1",
    )
    assert status == 1, (
        "T10: the widened repair plan exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_OUTSIDE_GOAL", (
        "T10: the widened repair plan carries " + repr(receipt["code"])
    )
    assert "docs/notes.md" in receipt["reason"], (
        "T10: the widened repair plan reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-open", (
        "T10: the widened repair plan left the run in " + repr(document["state"])
    )


def test_a_worker_step_seals_the_agent_and_the_fragment_its_line_declares(run, tmp_path):
    """atelier parallel T12: the sealed step carries the agent and the fragment its line declares"""
    ctx = open_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        ("src", "docs"),
        (),
        [("src", "docs/x.md")],
        seam="none",
        tests="none",
        fragment="docs/x.md",
        agent="worker",
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T12: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T12: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = document_of(ctx["run"])["attempt"]["steps"][0]
    agent = sealed.get("agent")
    assert agent == "worker", "T12: the sealed step carries the agent " + repr(agent)
    fragment = sealed.get("fragment")
    assert fragment == "docs/x.md", "T12: the sealed step carries the fragment " + repr(fragment)


def test_the_dispatch_block_of_a_code_implementer_step_names_the_agent_beside_the_mode_and_the_seam(
    run, tmp_path
):
    """atelier parallel T13: the dispatch block of a code-implementer step names the agent beside the mode and the seam"""
    ctx = open_run(run, str(tmp_path))
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T13: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T13: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    lines = output.splitlines()
    expected = [
        "run-dir: " + os.path.abspath(ctx["run"]),
        "agent: code-implementer",
        "mode: tdd",
        "seam confirmed: S6 workflow-transitions",
        "report: staging/step-1/report.md",
        "certificate: staging/step-1/certificate.json",
        derived_dispatch(read_bytes(ctx["plan"])),
    ]
    assert lines == expected, "T13: the dispatch block carries " + repr(lines)


def test_the_dispatch_block_of_a_worker_step_omits_the_mode_and_carries_the_sealed_report_template(
    run, tmp_path
):
    """atelier parallel T14: the dispatch block of a worker step omits the mode and carries the sealed report template"""
    ctx = open_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        ("src",),
        (),
        [("src",)],
        seam="none",
        tests="none",
        agent="worker",
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T14: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T14: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    lines = output.splitlines()
    expected = [
        "run-dir: " + os.path.abspath(ctx["run"]),
        "agent: worker",
        "report: staging/step-1/report.md",
        "## State and evidence",
        "## Changed files",
        "## Flags and open questions",
        "## Not verified",
        "- Reached: DONE",
        derived_dispatch(read_bytes(ctx["plan"])),
    ]
    assert lines == expected, "T14: the dispatch block carries " + repr(lines)
    modes = [row for row in lines if row.startswith(("mode:", "seam confirmed:"))]
    assert modes == [], "T14: the dispatch block carries the rows " + repr(modes)


def test_a_worker_step_seals_no_certificate_path(run, tmp_path):
    """atelier workflow T484: a worker step seals no certificate path"""
    ctx = open_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        ("src",),
        (),
        [("src",)],
        seam="none",
        tests="none",
        agent="worker",
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T484: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T484: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged = os.path.join(ctx["run"], "staging", "step-1", "report.md")
    sealed = document_of(ctx["run"])["attempt"]["steps"][0]["staging"]
    assert sealed == {"report": staged}, "T484: the worker step sealed " + repr(sealed)


def test_the_repair_cycle_seals_one_certificate_path_per_repair_step(run, tmp_path):
    """atelier workflow T485: the repair cycle seals one certificate path per repair step"""
    base = str(tmp_path)
    ctx = two_step_plan_commits(run, base, "T485")
    two_step_repair_sealed(
        run,
        ctx,
        base,
        "T485",
        declared=((("src/one.py",), ()), (("src/two.py",), ())),
    )
    steps = document_of(ctx["run"])["attempt"]["steps"]
    sealed = [row["staging"]["certificate"] for row in steps]
    expected = [
        os.path.join(ctx["run"], "staging", "repair", "certificates", "step-" + str(number) + ".json")
        for number in (1, 2)
    ]
    assert sealed == expected, "T485: the repair sealed " + repr(sealed)


def test_the_direct_fix_seals_the_certificate_path_of_its_step(run, tmp_path):
    """atelier workflow T486: the direct fix seals the certificate path of its step"""
    ctx = fix_blocked_second_pass(run, str(tmp_path))
    staged_fix_manifest(ctx)
    status, output, error = change(run, ctx["run"], "repair-start", request_id="K-1")
    assert status == 0, (
        "T486: the direct fix exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    steps = document_of(ctx["run"])["attempt"]["steps"]
    sealed = [row["staging"]["certificate"] for row in steps]
    expected = [
        os.path.join(ctx["run"], "staging", "fix", "certificates", "step-" + str(row["number"]) + ".json")
        for row in steps
    ]
    assert sealed == expected and len(steps) == 1, "T486: the fix sealed " + repr(sealed)


def test_a_worker_step_opens_without_a_seam_and_the_close_measures_its_declared_paths(run, tmp_path):
    """atelier parallel T15: a worker step opens without a seam and the close measures its declared paths"""
    for name, relative in (("inside", "docs/step-1.md"), ("outside", "lib/y.py")):
        ctx = open_plan(
            run,
            os.path.join(str(tmp_path), name),
            ("python3", "-V"),
            ("src", "docs"),
            (),
            [("src", "docs/step-1.md")],
            seam="none",
            tests="none",
            fragment="docs/step-1.md",
            agent="worker",
        )
        status, output, error = baseline_of(run, ctx)
        assert status == 0, (
            "T15: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
        )
        assert status == 0, (
            "T15: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        staged_report(ctx, 1)
        path = os.path.join(ctx["repo"], relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("the documentation fragment the join step deletes\n")
        status, output, error = change(
            run, ctx["run"], "step-close", "--step", "1", request_id="SC-1"
        )
        if name == "inside":
            assert status == 0, (
                "T15: step-close exited " + str(status) + ": " + repr(output) + " " + repr(error)
            )
            continue
        assert status == 1, (
            "T15: the close of a change outside the declared paths exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
        refusal = json.loads(output)["receipts"][-1]
        assert refusal["code"] == "DIFF_OUTSIDE_PATHS", (
            "T15: the close of a change outside the declared paths refused with " + repr(refusal)
        )
        assert refusal["paths"] == [relative], (
            "T15: the close of a change outside the declared paths blames "
            + repr(refusal["paths"])
        )


def test_a_repair_step_is_sealed_whatever_number_it_carries_while_its_paths_stay_in_the_union(
    run, tmp_path
):
    """atelier parallel T21: a repair step is sealed whatever number it carries while its paths stay in the union"""
    base = str(tmp_path)
    ctx = two_step_plan_commits(run, base, "T21")
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T21: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "T21: the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T21: repair-open exited " + str(status) + ": " + repr(output)

    # The repair step 1 names the paths of the approved step 2.
    manifest = repair_manifest(run, ctx, allowed=("src/two.py",))
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, paths=[("src/two.py",)]),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 0, (
        "T21: the repair step naming the approved step 2 paths exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T21: the sealed repair left the run in " + repr(document["state"])
    )
    attempt = document["attempt"]
    assert attempt["kind"] == "repair", (
        "T21: the sealed attempt is of kind " + repr(attempt["kind"])
    )
    sealed = attempt["steps"]
    assert [step["number"] for step in sealed] == [1], "T21: the repair sealed " + repr(sealed)
    assert sealed[0]["ticket"]["allowedPaths"] == ["src/two.py"], (
        "T21: the sealed step allows " + repr(sealed[0]["ticket"]["allowedPaths"])
    )


def test_a_repair_step_leaving_the_sealed_union_is_still_refused_as_outside_the_area(
    run, tmp_path
):
    """atelier parallel T22: a repair step leaving the goal area or the sealed union is still refused"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src", "docs"), (), [("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T22: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    ctx["commit"] = implementation(run, ctx)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, "T22: the review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    work = review_work(ctx, 1, "workflow-items-medium.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T22: the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T22: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)

    # The path stays inside the goal area and leaves the sealed plan and refactor union.
    widened = repair_manifest(run, ctx, allowed=("docs/notes.md",))
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, paths=[("docs/notes.md",)]),
        "--manifest",
        widened,
        request_id="Q-1",
    )
    assert status == 1, (
        "T22: the repair step outside the union exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_OUTSIDE_GOAL", (
        "T22: the repair step outside the union carries " + repr(receipt["code"])
    )
    assert "the repair manifest leaves the sealed plan and refactor" in receipt["reason"], (
        "T22: the repair step outside the union reasons " + repr(receipt["reason"])
    )
    assert receipt["reason"].endswith("pathOutsideGoal: docs/notes.md"), (
        "T22: the repair step outside the union reasons " + repr(receipt["reason"])
    )
    assert receipt["paths"] == ["docs/notes.md"], (
        "T22: the repair step outside the union blames " + repr(receipt["paths"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-open", (
        "T22: the repair step outside the union left " + repr(document["state"])
    )


def test_two_repair_steps_of_one_manifest_whose_paths_overlap_are_refused(run, tmp_path):
    """atelier parallel T23: two repair steps of one manifest whose paths overlap are refused"""
    base = str(tmp_path)
    ctx = open_plan(run, base, ("python3", "-V"), ("src",), (), [("src",), ("src",)])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T23: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    for step in (1, 2):
        implementation(run, ctx, step=step)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, "T23: the review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    work = review_work(ctx, 1, "workflow-items-block.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "T23: the blocking round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "T23: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    sealed_attempt = document_of(ctx["run"])["attempt"]

    # Both repair steps of the manifest name the path `src`.
    manifest = repair_manifest(run, ctx, numbers=(1, 2))
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    assert status == 1, (
        "T23: the overlapping repair manifest exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "STEP_OVERLAP", (
        "T23: the overlapping repair manifest carries " + repr(receipt["code"])
    )
    assert "step 2" in receipt["reason"], (
        "T23: the overlapping repair manifest reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-open", (
        "T23: the overlapping repair manifest left the run in " + repr(document["state"])
    )
    assert document["attempt"] == sealed_attempt, (
        "T23: the overlapping repair manifest sealed the attempt " + repr(document["attempt"])
    )


def test_a_refactor_plan_whose_steps_overlap_is_refused(run, tmp_path):
    """atelier parallel T26: a refactor plan whose steps overlap is refused"""
    base = str(tmp_path)
    ctx = committed_run(run, base)
    refactor_selected(run, ctx)

    # Both refactor steps of the manifest name the path `src`.
    manifest = refactor_manifest(run, ctx, paths=[("src",), ("src",)])
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, paths=[("src",), ("src",)]),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 1, (
        "T26: the overlapping refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "STEP_OVERLAP", (
        "T26: the overlapping refactor plan carries " + repr(receipt["code"])
    )
    assert "step 2" in receipt["reason"], (
        "T26: the overlapping refactor plan reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "refactor-open", (
        "T26: the overlapping refactor plan left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "implementation", (
        "T26: the overlapping refactor plan dispatched " + repr(document["attempt"])
    )


def test_a_refactor_plan_of_two_disjoint_steps_seals_one_batch_attempt(run, tmp_path):
    """atelier parallel T25: a refactor plan of two disjoint steps seals one batch attempt"""
    base = str(tmp_path)
    ctx = committed_run(run, base)
    refactor_selected(run, ctx)
    disjoint = [("src/a.py",), ("src/b.py",)]
    manifest = refactor_manifest(run, ctx, paths=disjoint)
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, paths=disjoint),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 0, (
        "T25: the disjoint refactor plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = status_document(run, ctx)
    attempt = document["attempt"]
    assert document["state"] == "refactor-dispatched", (
        "T25: the disjoint refactor plan left the run in " + repr(document["state"])
    )
    assert attempt["kind"] == "refactor" and attempt["number"] == 1, (
        "T25: the disjoint refactor plan sealed " + repr(attempt)
    )
    sealed = attempt["steps"]
    assert [step["number"] for step in sealed] == [1, 2], (
        "T25: the disjoint refactor batch holds " + repr(sealed)
    )
    assert [step["ticket"]["allowedPaths"] for step in sealed] == [["src/a.py"], ["src/b.py"]], (
        "T25: the disjoint refactor batch allows " + repr(sealed)
    )


def fragment_review_clean(run, base, fragment=None, deleted=False, seeded=False, written=None):
    """A run at the clean review its verification follows, its one planned step declaring the fragment it writes and deletes."""
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("docs",),
        (),
        [("docs",)],
        fragment=fragment,
        seeded=(fragment,) if seeded else (),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "the fragment baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1-1"
    )
    assert status == 0, (
        "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged_report(ctx, 1)
    written = written or ("docs/notes.md" if seeded else (fragment or "docs/notes.md"))
    os.makedirs(os.path.join(ctx["repo"], os.path.dirname(written)), exist_ok=True)
    with open(os.path.join(ctx["repo"], written), "w", encoding="utf-8") as handle:
        handle.write("the documentation fragment of step 1\n")
    commit_attempt(run, ctx, "WF-COMMIT-S1")
    if deleted:
        git(ctx["repo"], "rm", "-q", written)
        git(ctx["repo"], "commit", "-q", "-m", "join the fragments")
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-clean.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return ctx


def test_verify_refuses_a_declared_fragment_that_survives_in_the_committed_head_tree(run, tmp_path):
    """atelier workflow T336: verify refuses a declared fragment that survives in the committed head tree"""
    ctx = fragment_review_clean(run, str(tmp_path), fragment="docs/changes/step-1.md")
    status, output, error = change(run, ctx["run"], "verify", request_id="W-2")
    assert status == 1, (
        "T336: the verification over a surviving fragment exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "FRAGMENT_REMAINS", (
        "T336: the verification carries " + repr(receipt["code"])
    )
    assert "docs/changes/step-1.md" in receipt["reason"], (
        "T336: the refusal reasons " + repr(receipt["reason"])
    )
    assert receipt["paths"] == ["docs/changes/step-1.md"], (
        "T336: the refusal names " + repr(receipt["paths"])
    )
    entries = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    assert entries.get("fragment-residue", {}).get("status") == "failed", (
        "T336: the fragment residue entry is " + repr(receipt["guard"]["checks"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean" and document["verdict"] is None, (
        "T336: the refused verification left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )


def test_verify_reaches_verified_once_the_join_step_deleted_the_declared_fragment(run, tmp_path):
    """atelier workflow T337: verify reaches verified once the join step deleted the declared fragment"""
    ctx = fragment_review_clean(
        run, str(tmp_path), fragment="docs/changes/step-1.md", deleted=True
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-2")
    assert status == 0, (
        "T337: the verification after the fragment was deleted exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    entries = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    assert entries.get("fragment-residue", {}).get("status") == "passed", (
        "T337: the fragment residue entry is " + repr(receipt["guard"]["checks"])
    )
    renewed = document_of(ctx["run"])
    assert renewed["state"] == "verified" and renewed["verdict"] == "verified", (
        "T337: the verification left the run in "
        + repr(renewed["state"])
        + " with the verdict "
        + repr(renewed["verdict"])
    )


def test_a_plan_that_declares_no_fragment_is_not_held_by_the_residue_check(run, tmp_path):
    """atelier workflow T338: a plan that declares no fragment is not held by the residue check"""
    ctx = fragment_review_clean(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "verify", request_id="W-2")
    assert status == 0, (
        "T338: the verification of a plan with no fragment exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] is None, "T338: the verification carries " + repr(receipt["code"])
    entries = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    assert entries.get("fragment-residue", {}).get("status") == "passed", (
        "T338: the fragment residue entry is " + repr(receipt["guard"]["checks"])
    )
    renewed = document_of(ctx["run"])
    assert renewed["state"] == "verified" and renewed["verdict"] == "verified", (
        "T338: the verification left the run in "
        + repr(renewed["state"])
        + " with the verdict "
        + repr(renewed["verdict"])
    )


def fragment_repair_review_clean(run, base, fragment="docs/changes/r1.md"):
    """A run at the clean review its verification follows, one sealed repair step declaring the fragment the head tree keeps."""
    ctx = open_plan(run, base, ("python3", "-V"), ("docs", "src"), (), [("docs", "src")])
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "the fragment repair baseline exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    ctx["commit"] = implementation(run, ctx)
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "the fragment repair review-start exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    work = review_work(ctx, 1, "workflow-items-medium.json")
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, (
        "the fragment repair review-record exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "the fragment repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    plan = approved_plan(
        plan_step_line(
            1,
            action="raise the finding the review reported",
            dispatch="mode: tdd",
            covers="M1",
            where="docs",
            fragment=fragment,
        )
    )
    manifest = plan_request(
        hashlib.sha256(plan).hexdigest(),
        ctx["goalSha256"],
        git(ctx["repo"], "rev-parse", "HEAD"),
        [intent_step(1, ("docs",))],
        (),
        "run-workflow",
    )
    document = document_of(ctx["run"])
    manifest["resolvedFindings"] = [
        {"round": finding["round"], "repo": finding["repo"], "id": finding["id"]}
        for finding in (document["review"] or {}).get("findings") or []
    ]
    manifest_path = staged_json(ctx, manifest, "repair", "manifest.json")
    plan_path = staging_path(ctx, "repair", "plan.md")
    os.makedirs(os.path.dirname(plan_path), exist_ok=True)
    with open(plan_path, "wb") as handle:
        handle.write(plan)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        plan_path,
        "--manifest",
        manifest_path,
        request_id="Q-1",
    )
    assert status == 0, (
        "the fragment repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    repair_reports(ctx)
    os.makedirs(os.path.join(ctx["repo"], "docs", "changes"), exist_ok=True)
    with open(os.path.join(ctx["repo"], fragment), "w", encoding="utf-8") as handle:
        handle.write("the documentation fragment of the repair step\n")
    commit_attempt(run, ctx, "WF-COMMIT-R1")
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "the review after the fragment repair exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    work = review_work(
        ctx,
        1,
        confirming(
            "workflow-items-clean.json",
            [confirmation_row(finding) for finding in sealed["confirms"]],
        ),
        base=ctx["commit"],
    )
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-2")
    assert status == 0, (
        "the clean review after the fragment repair exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    return ctx


def test_a_fragment_a_sealed_repair_step_declared_and_the_tree_still_holds_is_refused(run, tmp_path):
    """atelier workflow T339: a fragment a sealed repair step declared and the tree still holds is refused"""
    ctx = fragment_repair_review_clean(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "verify", request_id="W-3")
    assert status == 1, (
        "T339: the verification over a surviving repair fragment exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "FRAGMENT_REMAINS", (
        "T339: the verification carries " + repr(receipt["code"])
    )
    assert "docs/changes/r1.md" in receipt["reason"], (
        "T339: the refusal reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", (
        "T339: the refused verification left " + repr(document["state"])
    )


def test_verify_refuses_a_declared_non_ascii_fragment_the_committed_head_tree_holds(run, tmp_path):
    """atelier workflow T359: verify refuses a declared non-ASCII fragment the committed head tree still holds"""
    ctx = fragment_review_clean(
        run, str(tmp_path), fragment="docs/notas-caf\u00e9.md", seeded=True
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-2")
    assert status == 1, (
        "T359: the verification over a surviving non-ASCII fragment exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "FRAGMENT_REMAINS", (
        "T359: the verification carries " + repr(receipt["code"])
    )
    assert receipt["paths"] == ["docs/notas-caf\u00e9.md"], (
        "T359: the refusal names " + repr(receipt["paths"])
    )
    entries = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    assert entries.get("fragment-residue", {}).get("status") == "failed", (
        "T359: the fragment residue entry is " + repr(receipt["guard"]["checks"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean" and document["verdict"] is None, (
        "T359: the refused verification left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )


def test_verify_refuses_a_fragment_declared_as_a_directory_while_a_tracked_file_under_it_survives(
    run, tmp_path
):
    """atelier workflow T360: verify refuses a fragment declared as a directory while a tracked file under it survives"""
    ctx = fragment_review_clean(
        run, str(tmp_path), fragment="docs", written="docs/notes.md"
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-2")
    assert status == 1, (
        "T360: the verification over a surviving directory fragment exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "FRAGMENT_REMAINS", (
        "T360: the verification carries " + repr(receipt["code"])
    )
    assert receipt["paths"] == ["docs"], "T360: the refusal names " + repr(receipt["paths"])
    entries = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    assert entries.get("fragment-residue", {}).get("status") == "failed", (
        "T360: the fragment residue entry is " + repr(receipt["guard"]["checks"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean" and document["verdict"] is None, (
        "T360: the refused verification left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )


def test_only_step_fragment_derives_the_fragment_slot_of_a_step_line():
    """atelier workflow T356: only step_fragment derives the fragment slot of a step line"""
    source = MACHINE.read_text(encoding="utf-8")
    functions = [node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)]
    callers = sorted(
        node.name
        for node in functions
        if any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "step_line_slot"
            and len(child.args) == 2
            and isinstance(child.args[0], ast.Name)
            and child.args[0].id == "step"
            and isinstance(child.args[1], ast.Constant)
            and child.args[1].value == "fragment"
            for child in ast.walk(node)
        )
    )
    assert callers == ["step_fragment"], (
        "T356: the functions reading the fragment slot are " + repr(callers)
    )


def test_green_check_receipts_and_declared_fragments_share_one_attempt_enumeration():
    """atelier workflow T357: green_check_receipts and declared_fragments share one attempt enumeration"""
    source = MACHINE.read_text(encoding="utf-8")
    functions = {
        node.name: node
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef)
    }
    naming = {
        name
        for name, node in functions.items()
        if any(
            isinstance(child, ast.Constant) and child.value == "sealedAttempts"
            for child in ast.walk(node)
        )
    }
    readers = ("green_check_receipts", "declared_fragments")
    for reader in readers:
        assert reader not in naming, (
            "T357: the reader naming the sealedAttempts key itself is " + reader
        )
    shared = sorted(
        name
        for name in naming
        if all(
            any(
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Name)
                and child.func.id == name
                for child in ast.walk(functions[reader])
            )
            for reader in readers
        )
    )
    assert len(shared) == 1, (
        "T357: the sealedAttempts enumerators both readers call are " + repr(shared)
    )


def test_only_failed_verification_guard_builds_a_failed_verification_receipt():
    """atelier workflow T358: only failed_verification_guard builds a failed verification receipt"""
    source = MACHINE.read_text(encoding="utf-8")
    functions = {
        node.name: node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
    }
    builders = sorted(
        name
        for name, node in functions.items()
        if any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "guard_evidence"
            and len(child.args) == 2
            and isinstance(child.args[0], ast.Constant)
            and child.args[0].value == "verification"
            and isinstance(child.args[1], ast.Call)
            and isinstance(child.args[1].func, ast.Name)
            and child.args[1].func.id == "GuardReceipt"
            and len(child.args[1].args) == 2
            and isinstance(child.args[1].args[0], ast.Constant)
            and child.args[1].args[0].value == "failed"
            for child in ast.walk(node)
        )
    )
    assert builders == ["failed_verification_guard"], (
        "T358: the functions building a failed verification receipt are " + repr(builders)
    )
    refused = sorted(
        child.args[0].value
        for child in ast.walk(functions["verify_locked"])
        if isinstance(child, ast.Call)
        and isinstance(child.func, ast.Name)
        and child.func.id == "failed_verification_guard"
        and child.args
        and isinstance(child.args[0], ast.Constant)
        and isinstance(child.args[0].value, str)
    )
    assert refused == ["fragment-residue", "path-policy", "ticket-check"], (
        "T358: the checks verify_locked refuses through the guard are " + repr(refused)
    )


def test_baseline_runs_each_declared_repository_check_in_its_own_root(run, tmp_path):
    """atelier workflow T12: the baseline runs the check of each declared repository in its own root"""
    base = str(tmp_path)
    marker = os.path.join(base, "check-cwds.txt")

    def argument_vector(tag):
        """One check that records the root it ran from and passes."""
        return (
            "python3",
            "-c",
            "import os; open("
            + repr(marker)
            + ", 'a', encoding='utf-8').write('"
            + tag
            + " ' + os.path.realpath(os.getcwd()) + '\\n')",
        )

    argv_a = argument_vector("a")
    argv_b = argument_vector("b")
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
        "T12: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    checks = receipt["guard"]["checks"]
    assert [entry["status"] for entry in checks] == ["passed", "passed"], (
        "T12: the baseline guard is " + repr(checks)
    )
    assert checks[0]["detail"].startswith("repo-a: ") and " ".join(argv_a) in checks[0]["detail"], (
        "T12: the entry of repo-a is " + repr(checks[0])
    )
    assert checks[1]["detail"].startswith("repo-b: ") and " ".join(argv_b) in checks[1]["detail"], (
        "T12: the entry of repo-b is " + repr(checks[1])
    )
    with open(marker, encoding="utf-8") as handle:
        ran = handle.read().splitlines()
    assert ran == [
        "a " + os.path.realpath(ctx["repos"]["repo-a"]),
        "b " + os.path.realpath(ctx["repos"]["repo-b"]),
    ], "T12: the checks ran in " + repr(ran)
    assert document_of(ctx["run"])["state"] == "baselined", (
        "T12: the baseline left " + repr(document_of(ctx["run"])["state"])
    )

    # A goal that declares no row for a repository runs its universal check in every root.
    universal_base = os.path.join(base, "universal")
    universal_marker = os.path.join(base, "universal-cwds.txt")
    universal = (
        "python3",
        "-c",
        "import os; open("
        + repr(universal_marker)
        + ", 'a', encoding='utf-8').write(os.path.realpath(os.getcwd()) + '\\n')",
    )
    pair = open_pair(run, universal_base, universal)
    status, output, error = baseline_of(run, pair, request_id="B-2")
    assert status == 0, (
        "T12: the universal baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    universal_checks = json.loads(output)["guard"]["checks"]
    assert [
        " ".join(universal) in entry["detail"] for entry in universal_checks
    ] == [True, True], "T12: the universal baseline guard is " + repr(universal_checks)
    with open(universal_marker, encoding="utf-8") as handle:
        universal_ran = handle.read().splitlines()
    assert sorted(universal_ran) == sorted(
        os.path.realpath(directory) for directory in pair["repos"].values()
    ), "T12: the universal check ran in " + repr(universal_ran)


def test_a_red_baseline_of_one_repository_check_names_that_repository_and_its_argv(run, tmp_path):
    """atelier workflow T13: a red baseline of one repository check names that repository and its argv"""
    base = str(tmp_path)
    argv_a = ("python3", "-V")
    argv_b = ("python3", "-c", "import sys; sys.exit(1)")
    ctx = open_repository_plan(
        run,
        base,
        None,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": argv_a, "repo-b": argv_b},
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 1, (
        "T13: the red baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "BASELINE_FAILED", (
        "T13: the red baseline carries " + repr(receipt["code"])
    )
    assert "repo-b: " in receipt["reason"], "T13: the red baseline reasons " + repr(receipt["reason"])
    assert " ".join(argv_b) in receipt["reason"], (
        "T13: the red baseline reasons " + repr(receipt["reason"])
    )
    guard = receipt["guard"]["checks"]
    assert [entry["status"] for entry in guard] == ["passed", "failed"], (
        "T13: the red baseline guard is " + repr(guard)
    )
    assert guard[0]["detail"].startswith("repo-a: ") and " ".join(argv_a) in guard[0]["detail"], (
        "T13: the entry of repo-a is " + repr(guard[0])
    )
    assert guard[1]["detail"].startswith("repo-b: ") and " ".join(argv_b) in guard[1]["detail"], (
        "T13: the entry of repo-b is " + repr(guard[1])
    )
    assert document_of(ctx["run"])["state"] == "initialized", (
        "T13: the red baseline left " + repr(document_of(ctx["run"])["state"])
    )


def test_step_ticket_reads_the_ticket_of_the_repository_it_is_given(run, tmp_path):
    """atelier workflow T29: step_ticket reads the ticket of the repository it is given"""
    base = str(tmp_path)
    argv_a = ("python3", "-c", "import sys; sys.exit(0)")
    argv_b = ("python3", "-V")
    ctx = open_repository_plan(
        run,
        base,
        None,
        [("repo-a", ("src/a",)), ("repo-a", ("src/b",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": argv_a, "repo-b": argv_b},
    )
    document = document_of(ctx["run"])
    for name, paths, argv in (
        ("repo-a", ("src/a", "src/b"), argv_a),
        ("repo-b", ("lib",), argv_b),
    ):
        read = machine.step_ticket(document, name)
        assert isinstance(read, machine.Pass), (
            "T29: the ticket of " + name + " returned " + repr(read)
        )
        assert read.value.allowedPaths == paths, (
            "T29: the ticket of " + name + " carries " + repr(read.value.allowedPaths)
        )
        assert list(read.value.check.argv) == list(argv), (
            "T29: the ticket of " + name + " carries the check " + repr(read.value.check.argv)
        )

    declared = machine.step_ticket(document, "repo-c")
    assert isinstance(declared, machine.Failure), (
        "T29: the ticket of an undeclared repository returned " + repr(declared)
    )
    assert declared.code == "STORE_INCONSISTENT", (
        "T29: the ticket of an undeclared repository carries " + repr(declared.code)
    )
    assert "repo-c" in declared.detail, (
        "T29: the ticket of an undeclared repository reasons " + repr(declared.detail)
    )


def test_the_fix_manifest_step_carries_repo_and_one_without_it_is_ticket_invalid_naming_repo(
    run, tmp_path
):
    """atelier workflow T45: the fix manifest step names its repository and one without it is refused"""
    base = str(tmp_path)
    ctx = fix_blocked_second_pass(run, base)
    blocked = document_of(ctx["run"])
    unnamable = staged_json(
        ctx,
        {
            "runId": blocked["runId"],
            "resolvedFindings": [
                {"round": finding["round"], "repo": finding["repo"], "id": finding["id"]}
                for finding in blocked["review"]["findings"]
            ],
            "steps": [
                {
                    "dispatch": "mode: tdd",
                    "seam": "S6 workflow-transitions",
                    "allowedPaths": ["src"],
                    "contextPaths": [],
                }
            ],
        },
        "fix",
        "manifest.json",
    )
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", unnamable, request_id="K-1"
    )
    assert status == 1, (
        "T45: the fix manifest step naming no repository exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_INVALID", (
        "T45: the fix manifest step naming no repository carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == (
        "the repair manifest does not parse: the fix manifest step is missing the field: repo"
    ), "T45: the fix manifest step naming no repository reasons " + repr(receipt["reason"])
    assert document_of(ctx["run"])["state"] == "review-recorded", (
        "T45: the refused fix manifest left the run in "
        + repr(document_of(ctx["run"])["state"])
    )

    named = staged_fix_manifest(ctx)
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", named, request_id="K-2"
    )
    assert status == 0, (
        "T45: the fix manifest step naming its repository exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "fix-dispatched", (
        "T45: the fix manifest step naming its repository left the run in "
        + repr(document["state"])
    )
    assert document["attempt"]["steps"][0]["repo"] == "repo", (
        "T45: the sealed fix step names " + repr(document["attempt"]["steps"][0].get("repo"))
    )


def pair_repair_open(run, ctx, request_id="P-1"):
    """Open the single repair cycle of a blocked pair run."""
    status, output, error = change(run, ctx["run"], "repair-open", request_id=request_id)
    assert status == 0, (
        "repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return ctx


def pair_repair_manifest(
    run,
    ctx,
    declarations=(("repo-a", ("src",)), ("repo-b", ("lib",))),
    resolved=None,
    workspaces=None,
    omitted=(),
    stale=None,
):
    """A repair cycle manifest of one step per declared repository, on the head each repository carries."""
    plan = repair_plan_bytes(
        len(declarations), "mode: tdd", [tuple(paths) for _, paths in declarations]
    )
    heads = {
        name: git(ctx["repos"][name], "rev-parse", "HEAD") for name in ("repo-a", "repo-b")
    }
    document = plan_request(
        hashlib.sha256(plan).hexdigest(),
        document_of(ctx["run"])["goalSha256"],
        heads["repo-a"],
        [
            intent_step(number, paths, repo=name)
            for number, (name, paths) in enumerate(declarations, start=1)
        ],
        (),
        "run-workflow",
    )
    document["workspaces"] = workspaces or [
        {"repo": name, "branch": branch, "baseCommit": heads[name]}
        for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b"))
        if name not in omitted
    ]
    if stale is not None:
        for workspace in document["workspaces"]:
            if workspace["repo"] == stale[0]:
                workspace["baseCommit"] = stale[1]
    if resolved is None:
        resolved = [
            {"round": finding["round"], "repo": finding["repo"], "id": finding["id"]}
            for finding in document_of(ctx["run"])["review"]["findings"]
        ]
    document["resolvedFindings"] = resolved
    return staged_json(ctx, document, "repair", "manifest.json")


def test_a_repair_manifest_names_the_repository_of_each_step_and_seals_one_base_head_per_repository(
    run, tmp_path
):
    """atelier workflow T40: a repair manifest names the repository of each step and seals one base head per repository"""
    ctx = pair_review_ready(run, str(tmp_path))
    pair_blocked_round(run, ctx)
    pair_repair_open(run, ctx)
    heads = {
        name: git(ctx["repos"][name], "rev-parse", "HEAD") for name in ("repo-a", "repo-b")
    }
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src",), ("lib",)]),
        "--manifest",
        pair_repair_manifest(run, ctx),
        request_id="Q-1",
    )
    assert status == 0, (
        "T40: the repair of two repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T40: the repair of two repositories left the run in " + repr(document["state"])
    )
    attempt = document["attempt"]
    assert attempt["kind"] == "repair", "T40: the sealed repair is " + repr(attempt["kind"])
    assert attempt["baseHeads"] == heads, (
        "T40: the sealed repair carries the base heads " + repr(attempt["baseHeads"])
    )
    assert [step["repo"] for step in attempt["steps"]] == ["repo-a", "repo-b"], (
        "T40: the sealed repair steps name "
        + repr([step.get("repo") for step in attempt["steps"]])
    )


def test_a_repair_step_is_contained_by_the_goal_area_and_the_union_of_the_sealed_plan_and_refactor_of_its_repository(
    run, tmp_path
):
    """atelier workflow T41: a repair step is contained by the goal area and the union of its repository"""
    ctx = pair_review_ready(run, str(tmp_path))
    pair_blocked_round(run, ctx)
    pair_repair_open(run, ctx)
    sibling = pair_repair_manifest(
        run, ctx, declarations=(("repo-a", ("src",)), ("repo-b", ("src",)))
    )
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src",), ("src",)]),
        "--manifest",
        sibling,
        request_id="Q-1",
    )
    assert status == 1, (
        "T41: the repair step naming another repository's path exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_OUTSIDE_GOAL", (
        "T41: the repair step naming another repository's path carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == (
        "repo-b: the repair manifest leaves the sealed plan and refactor: pathOutsideGoal: src"
    ), "T41: the repair step naming another repository's path reasons " + repr(receipt["reason"])
    assert receipt["paths"] == ["src"], (
        "T41: the repair step naming another repository's path blames " + repr(receipt["paths"])
    )
    assert document_of(ctx["run"])["state"] == "repair-open", (
        "T41: the refused repair step left the run in "
        + repr(document_of(ctx["run"])["state"])
    )

    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src",), ("lib",)]),
        "--manifest",
        pair_repair_manifest(run, ctx),
        request_id="Q-2",
    )
    assert status == 0, (
        "T41: the repair step inside the union of its repository exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "repair-dispatched", (
        "T41: the admitted repair left the run in " + repr(document_of(ctx["run"])["state"])
    )


def test_two_repair_steps_of_different_repositories_never_overlap_and_two_of_one_repository_overlapping_are_refused(
    run, tmp_path
):
    """atelier workflow T42: repair steps of different repositories never overlap and two overlapping of one are refused"""
    base = str(tmp_path)
    ctx = open_repository_plan(
        run,
        base,
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("src",))],
        area=("src",),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T42: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T42: the open of step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
    for name in ("repo-a", "repo-b"):
        os.makedirs(os.path.join(ctx["repos"][name], "src"), exist_ok=True)
        with open(
            os.path.join(ctx["repos"][name], "src", "x.py"), "w", encoding="utf-8"
        ) as handle:
            handle.write("def x():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-1")
    assert status == 0, (
        "T42: the close of both repositories exited " + str(status) + ": " + repr(output)
    )
    refactor_closed(run, ctx, request_id="F")
    pair_blocked_round(run, ctx)
    pair_repair_open(run, ctx)

    # Two steps of one repository over overlapping paths are refused.
    overlapping = pair_repair_manifest(
        run, ctx, declarations=(("repo-a", ("src/x",)), ("repo-a", ("src",)))
    )
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src/x",), ("src",)]),
        "--manifest",
        overlapping,
        request_id="Q-1",
    )
    assert status == 1, (
        "T42: the overlapping repair steps exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "STEP_OVERLAP", (
        "T42: the overlapping repair steps carry " + repr(receipt["code"])
    )
    assert "step 2" in receipt["reason"], (
        "T42: the overlapping repair steps reason " + repr(receipt["reason"])
    )
    assert document_of(ctx["run"])["state"] == "repair-open", (
        "T42: the overlapping repair steps left the run in "
        + repr(document_of(ctx["run"])["state"])
    )

    # The same path in two repositories overlaps in neither of them.
    disjoint = pair_repair_manifest(
        run, ctx, declarations=(("repo-a", ("src/x",)), ("repo-b", ("src/x",)))
    )
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src/x",), ("src/x",)]),
        "--manifest",
        disjoint,
        request_id="Q-2",
    )
    assert status == 0, (
        "T42: the same path in two repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T42: the same path in two repositories left the run in " + repr(document["state"])
    )
    assert [
        (step["repo"], step["ticket"]["allowedPaths"]) for step in document["attempt"]["steps"]
    ] == [("repo-a", ["src/x"]), ("repo-b", ["src/x"])], (
        "T42: the sealed repair steps name " + repr(document["attempt"]["steps"])
    )


def test_the_repair_manifest_declares_a_workspace_per_declared_repository_at_that_repository_head(
    run, tmp_path
):
    """atelier workflow T43: the repair manifest declares a workspace per declared repository at its head"""
    ctx = pair_review_ready(run, str(tmp_path))
    pair_blocked_round(run, ctx)
    pair_repair_open(run, ctx)
    heads = {
        name: git(ctx["repos"][name], "rev-parse", "HEAD") for name in ("repo-a", "repo-b")
    }
    plan = staged_repair_plan(ctx, 2, paths=[("src",), ("lib",)])

    lone = pair_repair_manifest(run, ctx, omitted=("repo-b",))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--plan", plan, "--manifest", lone, request_id="Q-1"
    )
    assert status == 1, (
        "T43: the repair manifest of one workspace exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "TICKET_INVALID", (
        "T43: the repair manifest of one workspace carries " + repr(receipt["code"])
    )
    assert "repo-b" in receipt["reason"], (
        "T43: the repair manifest of one workspace reasons " + repr(receipt["reason"])
    )
    assert document_of(ctx["run"])["state"] == "repair-open", (
        "T43: the repair manifest of one workspace left the run in "
        + repr(document_of(ctx["run"])["state"])
    )

    other_head = "0" * 40
    stale = pair_repair_manifest(run, ctx, stale=("repo-b", other_head))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--plan", plan, "--manifest", stale, request_id="Q-2"
    )
    assert status == 1, (
        "T43: the repair manifest standing at another head exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "WORKSPACE_MISMATCH", (
        "T43: the repair manifest standing at another head carries " + repr(receipt["code"])
    )
    assert receipt["reason"] == (
        "repo-b: the repair starts from " + other_head + ", HEAD is " + heads["repo-b"]
    ), "T43: the repair manifest standing at another head reasons " + repr(receipt["reason"])
    assert document_of(ctx["run"])["state"] == "repair-open", (
        "T43: the repair manifest standing at another head left the run in "
        + repr(document_of(ctx["run"])["state"])
    )

    both = pair_repair_manifest(run, ctx)
    status, output, error = change(
        run, ctx["run"], "repair-start", "--plan", plan, "--manifest", both, request_id="Q-3"
    )
    assert status == 0, (
        "T43: the repair manifest of both workspaces exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "repair-dispatched", (
        "T43: the repair manifest of both workspaces left the run in " + repr(document["state"])
    )
    assert document["attempt"]["baseHeads"] == heads, (
        "T43: the sealed repair carries the base heads " + repr(document["attempt"]["baseHeads"])
    )


def pair_blocked_second_pass(run, ctx, blocking=("repo-a", "repo-b")):
    """Drive a pair run to a blocked second pass, naming which repository carries a blocking item."""
    pair_blocked_round(run, ctx)
    pair_repair_open(run, ctx)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src",), ("lib",)]),
        "--manifest",
        pair_repair_manifest(run, ctx),
        request_id="Q-1",
    )
    assert status == 0, (
        "the repair cycle of the pair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    repair_reports(ctx, count=2)
    for name, path in (("repo-a", "src/x.py"), ("repo-b", "lib/y.py")):
        with open(os.path.join(ctx["repos"][name], path), "w", encoding="utf-8") as handle:
            handle.write("def repaired():\n    return 7\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-2")
    assert status == 0, (
        "the repair close of the pair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    reviewed = {row["repo"]: row["head"] for row in document_of(ctx["run"])["review"]["targets"]}
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "the second pass of the pair exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    review = document_of(ctx["run"])["review"]
    asked = {row["repo"]: row for row in review["confirms"]}
    arguments = []
    for name, identifier, path in (("repo-a", "A2", "src/x.py"), ("repo-b", "B2", "lib/y.py")):
        if name in blocking:
            items = review_items(
                [review_item(identifier, "MEDIUM", path, "the second medium item of " + name)]
            )
            items["confirmations"] = [confirmation_row(asked[name])]
        else:
            items = confirming_rows([asked[name]])
        arguments.extend(["--work", pair_review_work(ctx, name, 2, items, base=reviewed[name])])
    status, output, error = change(
        run, ctx["run"], "review-record", *arguments, request_id="W-2"
    )
    assert status == 0, (
        "the blocked second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return document_of(ctx["run"])


def pair_fix_manifest(run, ctx, steps=(("repo-a", ("src",)), ("repo-b", ("lib",)))):
    """A closed fix manifest of a run of several repositories: its findings and one step per repository."""
    document = document_of(ctx["run"])
    return staged_json(
        ctx,
        {
            "runId": document["runId"],
            "resolvedFindings": [
                {"round": finding["round"], "repo": finding["repo"], "id": finding["id"]}
                for finding in document["review"]["findings"]
            ],
            "steps": [
                {
                    "repo": name,
                    "dispatch": "mode: tdd",
                    "seam": "S6 workflow-transitions",
                    "allowedPaths": list(allowed),
                    "contextPaths": [],
                }
                for name, allowed in steps
            ],
        },
        "fix",
        "manifest.json",
    )


def test_a_run_of_several_repositories_admits_the_repair_cycle_and_the_direct_fix(run, tmp_path):
    """atelier workflow T44: a run of several repositories admits the repair cycle and the direct fix"""
    ctx = pair_review_ready(run, str(tmp_path))
    pair_blocked_round(run, ctx)
    pair_repair_open(run, ctx)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src",), ("lib",)]),
        "--manifest",
        pair_repair_manifest(run, ctx),
        request_id="Q-1",
    )
    assert status == 0, (
        "T44: the repair cycle of several repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "repair-dispatched", (
        "T44: the repair cycle of several repositories left the run in "
        + repr(document_of(ctx["run"])["state"])
    )
    repair_reports(ctx, count=2)
    for name, path in (("repo-a", "src/x.py"), ("repo-b", "lib/y.py")):
        with open(os.path.join(ctx["repos"][name], path), "w", encoding="utf-8") as handle:
            handle.write("def repaired():\n    return 7\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-2")
    assert status == 0, (
        "T44: the repair close of several repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "guarded", (
        "T44: the repair close of several repositories left the run in "
        + repr(document_of(ctx["run"])["state"])
    )

    reviewed = {
        row["repo"]: row["head"] for row in document_of(ctx["run"])["review"]["targets"]
    }
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T44: the second pass of several repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    review = document_of(ctx["run"])["review"]
    asked = {row["repo"]: row for row in review["confirms"]}
    arguments = []
    for name, identifier, path in (
        ("repo-a", "A2", "src/x.py"),
        ("repo-b", "B2", "lib/y.py"),
    ):
        items = review_items(
            [review_item(identifier, "MEDIUM", path, "the second medium item of " + name)]
        )
        items["confirmations"] = [confirmation_row(asked[name])]
        arguments.extend(["--work", pair_review_work(ctx, name, 2, items, base=reviewed[name])])
    status, output, error = change(
        run, ctx["run"], "review-record", *arguments, request_id="W-2"
    )
    assert status == 0, (
        "T44: the blocked second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    blocked = document_of(ctx["run"])
    assert (
        blocked["state"] == "review-recorded"
        and blocked["review"]["round"] == 2
        and blocked["review"]["gate"] == "blocked"
    ), "T44: the second pass of several repositories left " + repr(blocked["review"])

    heads = {
        name: git(ctx["repos"][name], "rev-parse", "HEAD") for name in ("repo-a", "repo-b")
    }
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--manifest",
        pair_fix_manifest(run, ctx),
        request_id="K-1",
    )
    assert status == 0, (
        "T44: the direct fix of several repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "fix-dispatched", (
        "T44: the direct fix of several repositories left the run in " + repr(document["state"])
    )
    assert document["attempt"]["kind"] == "fix", (
        "T44: the direct fix of several repositories sealed " + repr(document["attempt"]["kind"])
    )
    assert document["attempt"]["baseHeads"] == heads, (
        "T44: the direct fix sealed the base heads " + repr(document["attempt"]["baseHeads"])
    )
    assert [
        (row["repo"], row["ticket"]["allowedPaths"]) for row in document["attempt"]["steps"]
    ] == [("repo-a", ["src"]), ("repo-b", ["lib"])], (
        "T44: the direct fix sealed the steps " + repr(document["attempt"]["steps"])
    )
    for name, path in (("repo-a", "src/x.py"), ("repo-b", "lib/y.py")):
        with open(os.path.join(ctx["repos"][name], path), "w", encoding="utf-8") as handle:
            handle.write("def directfix():\n    return 9\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-4")
    assert status == 0, (
        "T44: the close of the direct fix exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "guarded", (
        "T44: the close of the direct fix left the run in "
        + repr(document_of(ctx["run"])["state"])
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="Y-2")
    assert status == 0, (
        "T44: the verification of the direct fix exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "verified" and document["verdict"] == "verified", (
        "T44: the verification of the direct fix left the run in "
        + repr(document["state"])
        + " with the verdict "
        + repr(document["verdict"])
    )


PAIR_PUBLICATION_OPERATIONS = (
    {"kind": "push", "operationId": "P-A", "repo": "repo-a", "remote": "origin"},
    {"kind": "push", "operationId": "P-B", "repo": "repo-b", "remote": "origin"},
    {
        "kind": "open-pr",
        "operationId": "O-A",
        "repo": "repo-a",
        "title": "the change of repo-a",
        "bodyFile": "pr-body-a.md",
    },
    {
        "kind": "open-pr",
        "operationId": "O-B",
        "repo": "repo-b",
        "title": "the change of repo-b",
        "bodyFile": "pr-body-b.md",
    },
)


def pair_seat_call(run, run_dir, *args):
    """Run one atelier_machine command under the decision environment a guarded operation reads."""
    env = {name: None for name in DECISION_NAMES}
    env["PYTHONPATH"] = str(SCRIPTS)
    env["ATELIER_DECISION_STATE_BYTES"] = "65536"
    env["ATELIER_DECISION_STATE_BYTES_SECOND"] = "131072"
    for name in DECISION_NAMES:
        if name.startswith("ATELIER_DECISION_THRESHOLD_"):
            env[name] = "0.7"
    result = run([sys.executable, str(MACHINE), str(run_dir), *args], env=env)
    return result.code, result.out, result.err


def pair_change(run, run_dir, command, *args, request_id):
    """Run one mutation of a pair run at the revision its document holds."""
    return pair_seat_call(
        run,
        run_dir,
        command,
        *args,
        "--request-id",
        request_id,
        "--expected-revision",
        str(revision_of(run_dir)),
    )


def pair_gh_shim(base, monkeypatch):
    """A gh stand-in under the temporary directory: it records its argv, keeps the body of every head and answers one pull request per head."""
    directory = os.path.join(base, "gh-bin")
    state = os.path.join(base, "gh-state")
    os.makedirs(directory, exist_ok=True)
    os.makedirs(state, exist_ok=True)
    body = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            'printf "%s\\n" "$*" >> "$state/calls.log"',
            'if [ "$1 $2" = "pr list" ]; then',
            "  shift 2",
            '  head=""',
            '  while [ "$#" -gt 0 ]; do case "$1" in --head) head="$2"; shift 2;; *) shift;; esac; done',
            '  if [ -e "$state/pr-$head.json" ]; then cat "$state/pr-$head.json"; else printf "[]\\n"; fi',
            "  exit 0",
            "fi",
            'if [ "$1 $2" = "pr create" ]; then',
            "  shift 2",
            '  head=""',
            '  body=""',
            '  while [ "$#" -gt 0 ]; do case "$1" in --head) head="$2"; shift 2;; --body-file) body="$2"; shift 2;; --base|--title) shift 2;; --draft) shift;; *) shift;; esac; done',
            '  if [ "$body" != "" ] && [ -e "$body" ]; then cp "$body" "$state/published-$head"; fi',
            '  cat > "$state/pr-$head.json" <<JSON',
            '[{"number": 7, "url": "https://example.invalid/repo/pull/7", "baseRefName": "main"}]',
            "JSON",
            '  printf "https://example.invalid/repo/pull/7\\n"',
            "  exit 0",
            "fi",
            'printf "the gh stand-in does not support: %s\\n" "$*" >&2',
            "exit 2",
            "",
        ]
    )
    shim = os.path.join(directory, "gh")
    with open(shim, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(body)
    os.chmod(shim, 0o755)
    monkeypatch.setenv("PATH", directory + os.pathsep + os.environ.get("PATH", ""))
    return state


def pair_remotes(ctx, base):
    """Give every repository of a pair run its bare remote and the base branch its pull request opens against."""
    for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b")):
        remote = os.path.join(base, name + ".git")
        subprocess.run(("git", "init", "--bare", "-q", remote), check=True, capture_output=True)
        git(ctx["repos"][name], "remote", "add", "origin", remote)
        git(ctx["repos"][name], "branch", "main", ctx["heads"][name])
    return ctx


def pair_open_operation(run, ctx, base, operation):
    """Open one approved operation of a pair run and return the evidence the guard froze for the seat."""
    document = os.path.join(base, operation["operationId"] + ".json")
    write_json(document, operation)
    status, output, error = pair_change(
        run,
        ctx["run"],
        "operation-open",
        "--operation",
        document,
        request_id="O-" + operation["operationId"],
    )
    assert status == 0, (
        "the open of " + operation["operationId"] + " exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    return document_of(ctx["run"])["pendingOperation"]["frozen"]


def pair_decide_operation(run, ctx, base, operation):
    """Let the seat allow the open operation of a pair run and execute it once."""
    allowed = os.path.join(base, "allow-" + operation["operationId"] + ".json")
    write_json(
        allowed,
        {
            "answers": {
                operation["operationId"]: {
                    "probabilities": {"allow": 0.95, "deny": 0.03, "uncertain": 0.02},
                    "choice": "uncertain",
                    "confidence": 0.5,
                    "joint": 0.5,
                }
            }
        },
    )
    status, output, error = pair_change(
        run,
        ctx["run"],
        "operation-decide",
        "--pass",
        "1",
        "--response-file",
        allowed,
        request_id="Q-" + operation["operationId"],
    )
    assert status == 0, (
        "the decision of " + operation["operationId"] + " exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = pair_change(
        run, ctx["run"], "operation-execute", request_id="X-" + operation["operationId"]
    )
    assert status == 0, (
        "the execution of " + operation["operationId"] + " exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    return json.loads(output)


def pair_operation(run, ctx, base, operation):
    """Open, decide and execute one approved operation of a pair run, and return its execution receipt."""
    pair_open_operation(run, ctx, base, operation)
    return pair_decide_operation(run, ctx, base, operation)


def pair_verified(run, base, operations=(), checks=None, depends=None, covers=None, criteria=None):
    """A verified run of two repositories: one step each, the refactor stage closed and a clean review."""
    ctx = open_repository_plan(
        run,
        base,
        None if checks is not None else ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        depends=depends,
        checks=checks,
        operations=operations,
        covers=covers,
        criteria=criteria,
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number, (name, path) in enumerate(
        (("repo-a", "src/x.py"), ("repo-b", "lib/y.py")), start=1
    ):
        status, output, error = change(
            run,
            ctx["run"],
            "implement-start",
            "--step",
            str(number),
            request_id="I-1-" + str(number),
        )
        assert status == 0, (
            "step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
        written = os.path.join(ctx["repos"][name], path)
        os.makedirs(os.path.dirname(written), exist_ok=True)
        with open(written, "w", encoding="utf-8") as handle:
            handle.write("def step" + str(number) + "():\n    return " + str(number) + "\n")
        status, output, error = change(
            run, ctx["run"], "step-close", request_id="CM-" + str(number)
        )
        assert status == 0, (
            "the close of step " + str(number) + " exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
    refactor_closed(run, ctx, request_id="F-9")
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    arguments = []
    for name, identifier, path in (
        ("repo-a", "A1", "src/x.py"),
        ("repo-b", "B1", "lib/y.py"),
    ):
        items = review_items([review_item(identifier, "LOW", path, "the low item of " + name)])
        arguments.extend(["--work", pair_review_work(ctx, name, 1, items)])
    status, output, error = change(
        run, ctx["run"], "review-record", *arguments, request_id="W-1"
    )
    assert status == 0, (
        "review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="Y-1")
    assert status == 0, (
        "verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return ctx


def test_an_end_to_end_run_of_two_repositories_crosses_steps_checks_review_repair_verify_push_bodies_and_pull_requests(
    run, tmp_path, monkeypatch
):
    """atelier workflow T55: two repositories cross their steps, checks, review, repair, verification, bodies and pull requests"""
    base = str(tmp_path)
    state = pair_gh_shim(base, monkeypatch)
    ctx = open_repository_plan(
        run,
        base,
        None,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        depends=["none", "1"],
        checks={"repo-a": ("python3", "-V"), "repo-b": ("python3", "-c", "print('repo-b')")},
        operations=PAIR_PUBLICATION_OPERATIONS,
        covers=("SC-1", "SC-2"),
        criteria=(
            "the step of repo-a opens its own repository",
            "the step of repo-b opens its own repository",
        ),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T55: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number, (name, path) in enumerate(
        (("repo-a", "src/x.py"), ("repo-b", "lib/y.py")), start=1
    ):
        status, output, error = change(
            run,
            ctx["run"],
            "implement-start",
            "--step",
            str(number),
            request_id="I-1-" + str(number),
        )
        assert status == 0, (
            "T55: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
        written = os.path.join(ctx["repos"][name], path)
        os.makedirs(os.path.dirname(written), exist_ok=True)
        with open(written, "w", encoding="utf-8") as handle:
            handle.write("def step" + str(number) + "():\n    return " + str(number) + "\n")
        status, output, error = change(
            run, ctx["run"], "step-close", request_id="CM-" + str(number)
        )
        assert status == 0, (
            "T55: the close of step " + str(number) + " exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
    refactor_closed(run, ctx, request_id="F-9")

    # The first round blocks in both repositories and the single repair cycle answers each of them.
    pair_blocked_round(run, ctx)
    blocked = document_of(ctx["run"])
    assert blocked["state"] == "review-recorded" and blocked["review"]["gate"] == "blocked", (
        "T55: the first round left the run in " + repr(blocked["state"])
    )
    assert sorted(row["repo"] for row in blocked["review"]["findings"]) == ["repo-a", "repo-b"], (
        "T55: the first round left the findings " + repr(blocked["review"]["findings"])
    )
    pair_repair_open(run, ctx)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, 2, paths=[("src",), ("lib",)]),
        "--manifest",
        pair_repair_manifest(run, ctx),
        request_id="Q-1",
    )
    assert status == 0, (
        "T55: the repair of both repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    repair_reports(ctx, count=2)
    for name, path in (("repo-a", "src/x.py"), ("repo-b", "lib/y.py")):
        with open(os.path.join(ctx["repos"][name], path), "w", encoding="utf-8") as handle:
            handle.write("def repaired():\n    return 7\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CM-3")
    assert status == 0, (
        "T55: the repair close of both repositories exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )

    # The second round confirms the finding of each repository and closes clean.
    reviewed = {row["repo"]: row["head"] for row in document_of(ctx["run"])["review"]["targets"]}
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-2")
    assert status == 0, (
        "T55: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    review = document_of(ctx["run"])["review"]
    asked = {row["repo"]: row for row in review["confirms"]}
    arguments = []
    for name in ("repo-a", "repo-b"):
        items = confirming_rows([asked[name]])
        arguments.extend(["--work", pair_review_work(ctx, name, 2, items, base=reviewed[name])])
    status, output, error = change(
        run, ctx["run"], "review-record", *arguments, request_id="W-2"
    )
    assert status == 0, (
        "T55: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="Y-1")
    assert status == 0, (
        "T55: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    verified = document_of(ctx["run"])
    assert verified["state"] == "verified" and verified["verdict"] == "verified", (
        "T55: the run closed " + repr(verified["state"]) + " " + repr(verified["verdict"])
    )

    # Each repository pushes its branch, and pr-body writes the filtered body of each of them.
    pair_remotes(ctx, base)
    for operation in PAIR_PUBLICATION_OPERATIONS[:2]:
        pair_operation(run, ctx, base, operation)
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T55: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rows = {row["repo"]: row for row in json.loads(output)["bodies"]}
    assert sorted(rows) == ["repo-a", "repo-b"], "T55: the bodies name " + repr(sorted(rows))
    bodies = {
        name: read_bytes(os.path.join(ctx["run"], "pr-body-" + name[-1] + ".md")).decode("utf-8")
        for name in ("repo-a", "repo-b")
    }
    assert bodies["repo-a"] != bodies["repo-b"], "T55: the two repositories project the same body"
    assert (
        "the step of repo-a opens its own repository" in bodies["repo-a"]
        and "the step of repo-b opens its own repository" not in bodies["repo-a"]
    ), "T55: the body of repo-a carries " + repr(bodies["repo-a"])
    assert (
        "the step of repo-b opens its own repository" in bodies["repo-b"]
        and "the step of repo-a opens its own repository" not in bodies["repo-b"]
    ), "T55: the body of repo-b carries " + repr(bodies["repo-b"])
    for name in ("repo-a", "repo-b"):
        for hidden in ("SC-1", "SC-2", "## Findings", "## Verdict", "- resolved: "):
            assert hidden not in bodies[name], (
                "T55: the body of " + name + " carries " + repr(hidden) + ": " + repr(bodies[name])
            )
        for heading in ("## What this change does", "## Goal", "## Decisions taken", "## Checks"):
            assert heading in bodies[name], (
                "T55: the body of " + name + " carries no " + repr(heading)
            )

    # Each open-pr operation publishes the body its repository projects.
    for operation in PAIR_PUBLICATION_OPERATIONS[2:]:
        pair_operation(run, ctx, base, operation)
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = sorted(line for line in calls if line.startswith("pr create"))
    assert len(creates) == 2, "T55: the tool created " + repr(creates)
    for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b")):
        assert read_bytes(os.path.join(state, "published-" + branch)) == bodies[name].encode(
            "utf-8"
        ), "T55: the pull request of " + name + " published other bytes"
    assert sorted(creates) == [
        "pr create --draft --head "
        + branch
        + " --base main --title the change of "
        + name
        + " --body-file "
        + os.path.abspath(os.path.join(ctx["run"], "pr-body-" + name[-1] + ".md"))
        for name, branch in (("repo-a", "run-a"), ("repo-b", "run-b"))
    ], "T55: the tool was called " + repr(creates)


def test_an_opened_but_unexecuted_pull_request_keeps_the_run_verified(
    run, tmp_path, monkeypatch
):
    """atelier workflow T368: an open-pr operation opened but not executed keeps the run verified when the other one executes"""
    base = str(tmp_path)
    pair_gh_shim(base, monkeypatch)
    ctx = pair_verified(run, base, operations=PAIR_PUBLICATION_OPERATIONS)
    pair_remotes(ctx, base)
    for operation in PAIR_PUBLICATION_OPERATIONS[:2]:
        pair_operation(run, ctx, base, operation)
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T368: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    left = PAIR_PUBLICATION_OPERATIONS[2]
    published = PAIR_PUBLICATION_OPERATIONS[3]
    pair_open_operation(run, ctx, base, left)
    opened = document_of(ctx["run"])
    assert opened["state"] == "verified" and opened["pendingOperation"]["request"]["operationId"] == (
        left["operationId"]
    ), "T368: the open of " + left["operationId"] + " left " + repr(opened["state"])
    pair_operation(run, ctx, base, published)
    document = document_of(ctx["run"])
    statuses = {
        row["operation"]["operationId"]: row["operation"]["status"]
        for row in document["receipts"]
        if isinstance(row.get("operation"), dict)
    }
    assert statuses.get(left["operationId"]) == "open", (
        "T368: the receipt of " + left["operationId"] + " carries " + repr(statuses.get(left["operationId"]))
    )
    assert statuses.get(published["operationId"]) == "executed", (
        "T368: the receipt of " + published["operationId"] + " carries " + repr(statuses.get(published["operationId"]))
    )
    assert document["state"] == "verified", (
        "T368: the run reached " + repr(document["state"]) + " while " + left["operationId"] + " is still unpublished"
    )


def test_a_fix_manifest_with_no_step_for_a_repository_its_findings_name_is_refused(run, tmp_path):
    """atelier workflow T369: a fix manifest with no step for a repository its findings name is refused naming the repository"""
    base = str(tmp_path)
    ctx = pair_review_ready(run, base)
    blocked = pair_blocked_second_pass(run, ctx)
    assert blocked["state"] == "review-recorded" and blocked["review"]["gate"] == "blocked", (
        "T369: the blocked second pass of the pair left " + repr(blocked["review"])
    )
    assert sorted(row["repo"] for row in blocked["review"]["findings"]) == ["repo-a", "repo-b"], (
        "T369: the blocked second pass left the findings " + repr(blocked["review"]["findings"])
    )
    missing = pair_fix_manifest(run, ctx, steps=(("repo-a", ("src",)),))
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", missing, request_id="K-1"
    )
    assert status == 1, (
        "T369: the fix manifest without a step for repo-b exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T369: the fix manifest without a step for repo-b carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "repo-b" in receipt["reason"], (
        "T369: the fix manifest without a step for repo-b reasons " + repr(receipt["reason"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded", (
        "T369: the refused direct fix left the run in " + repr(after["state"])
    )


def test_a_fix_manifest_with_a_step_for_a_repository_with_no_finding_is_refused(run, tmp_path):
    """atelier workflow T370: a fix manifest with a step for a repository that resolves no finding is refused naming the repository"""
    base = str(tmp_path)
    ctx = pair_review_ready(run, base)
    blocked = pair_blocked_second_pass(run, ctx, blocking=("repo-a",))
    assert blocked["state"] == "review-recorded" and blocked["review"]["gate"] == "blocked", (
        "T370: the blocked second pass of the pair left " + repr(blocked["review"])
    )
    assert sorted(row["repo"] for row in blocked["review"]["findings"]) == ["repo-a"], (
        "T370: the blocked second pass left the findings " + repr(blocked["review"]["findings"])
    )
    extra = pair_fix_manifest(run, ctx)
    status, output, error = change(
        run, ctx["run"], "repair-start", "--manifest", extra, request_id="K-1"
    )
    assert status == 1, (
        "T370: the fix manifest with a step for repo-b exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "TICKET_INVALID", (
        "T370: the fix manifest with a step for repo-b carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert "repo-b" in receipt["reason"], (
        "T370: the fix manifest with a step for repo-b reasons " + repr(receipt["reason"])
    )
    after = document_of(ctx["run"])
    assert after["state"] == "review-recorded", (
        "T370: the refused direct fix left the run in " + repr(after["state"])
    )


def test_refactor_range_files_skips_the_binary_paths_of_the_committed_range(tmp_path):
    """atelier workflow T392: refactor_range_files skips the binary paths of the committed range"""
    repo = str(tmp_path / "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "a.py"), "w", encoding="utf-8") as handle:
        handle.write("value = 1\n")
    with open(os.path.join(repo, "blob.bin"), "wb") as handle:
        handle.write(b"\x00\x01base\x00")
    git(repo, "add", "a.py", "blob.bin")
    git(
        repo,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    base = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(repo, "a.py"), "w", encoding="utf-8") as handle:
        handle.write("value = 2\n")
    with open(os.path.join(repo, "blob.bin"), "wb") as handle:
        handle.write(b"\x00\x02changed\x00")
    git(repo, "add", "a.py", "blob.bin")
    git(
        repo,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "change",
    )
    head = git(repo, "rev-parse", "HEAD")
    ranged = machine.refactor_range_files(
        base + ".." + head, machine.SubprocessGitRunner(repo)
    )
    assert not isinstance(ranged, machine.Failure), (
        "T392: the committed range of the refactor was refused as " + repr(ranged)
    )
    paths = tuple(entry.path for entry in ranged.value)
    assert paths == ("a.py",), (
        "T392: the committed range of the refactor returned " + repr(paths)
    )


def test_plan_diff_skips_the_binary_files_of_the_approved_area(tmp_path):
    """atelier workflow T393: plan_diff skips the binary files of the approved area"""
    repo = str(tmp_path / "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.md"), "w", encoding="utf-8") as handle:
        handle.write("# notes\n")
    with open(os.path.join(repo, "blob.png"), "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    git(repo, "add", "notes.md", "blob.png")
    git(
        repo,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    base = git(repo, "rev-parse", "HEAD")
    document = {
        "repos": [{"name": "repo-a", "dir": repo}],
        "workspaces": [{"repo": "repo-a", "baseCommit": base}],
    }
    files = machine.plan_diff(document, ("notes.md", "blob.png"))
    assert not isinstance(files, machine.Failure), (
        "T393: the approved area of the plan was refused as " + repr(files)
    )
    paths = tuple(entry.path for entry in files)
    assert paths == ("notes.md",), (
        "T393: the approved area of the plan returned " + repr(paths)
    )


def test_the_machine_decides_a_text_diff_entry_through_one_predicate_both_loops_read():
    """atelier workflow T397: the machine decides a text diff entry through one predicate both loops read"""
    source = MACHINE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    conditions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.BoolOp)
        and isinstance(node.op, ast.And)
        and any(
            isinstance(child, ast.Attribute) and child.attr == "status"
            for value in node.values
            for child in ast.walk(value)
        )
        and any(
            isinstance(child, ast.Attribute) and child.attr == "stdout"
            for value in node.values
            for child in ast.walk(value)
        )
    ]
    assert len(conditions) == 1, (
        "T397: the machine decides a git output is a text diff entry at "
        + repr(sorted(node.lineno for node in conditions))
    )
    predicate = getattr(machine, "is_text_diff_entry", None)
    assert callable(predicate), (
        "T397: the machine exposes no is_text_diff_entry predicate: " + repr(predicate)
    )
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "is_text_diff_entry"
    ]
    assert len(calls) == 2, (
        "T397: the predicate is called at " + repr(sorted(node.lineno for node in calls))
    )


def test_a_text_file_carrying_a_binary_marker_line_stays_in_the_approved_area(tmp_path):
    """atelier workflow T401: a text file carrying a binary-marker line stays in the approved area"""
    repo = str(tmp_path / "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.md"), "w", encoding="utf-8") as handle:
        handle.write("# notes\n")
    os.makedirs(os.path.join(repo, "docs"))
    with open(os.path.join(repo, "docs", "diff-format.md"), "w", encoding="utf-8") as handle:
        handle.write(
            "# diff format\n"
            "\n"
            "Binary files a/logo.png and b/logo.png differ\n"
            "GIT binary patch\n"
            "literal 12\n"
        )
    git(repo, "add", "notes.md", "docs/diff-format.md")
    git(
        repo,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    base = git(repo, "rev-parse", "HEAD")
    document = {
        "repos": [{"name": "repo-a", "dir": repo}],
        "workspaces": [{"repo": "repo-a", "baseCommit": base}],
    }
    files = machine.plan_diff(document, ("notes.md", "docs/diff-format.md"))
    assert not isinstance(files, machine.Failure), (
        "T401: the approved area of the plan was refused as " + repr(files)
    )
    paths = tuple(entry.path for entry in files)
    assert paths == ("docs/diff-format.md", "notes.md"), (
        "T401: the approved area of the plan returned " + repr(paths)
    )


def review_clean_after(run, ctx):
    """Close the refactor stage and seal one clean review of the committed tree."""
    refactor_closed(run, ctx, request_id="FC")
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, "review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    work = review_work(ctx, 1, "workflow-items-clean.json")
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, request_id="W-1"
    )
    assert status == 0, (
        "review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "review-clean", (
        "the clean review left the run in " + repr(document_of(ctx["run"])["state"])
    )


def test_the_step_guard_runs_the_step_check_and_verify_runs_the_final_check(run, tmp_path):
    """atelier workflow T513: the step guard runs the step check and verify runs the final check"""
    final_argv = (
        "python3",
        "-c",
        "import os, sys; sys.exit(1 if os.path.exists('src/violation.txt') else 0)",
    )
    ctx = open_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        ("src",),
        (),
        [("src",)],
        seam="none",
        tests="none",
        agent="worker",
        final_check_argv=final_argv,
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T513: baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T513: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "violation.txt"), "w", encoding="utf-8") as handle:
        handle.write("the step leaves the final check red\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 0, (
        "T513: the step guard ran the final check and refused the step: "
        + str(status)
        + " "
        + repr(output)
    )
    guard_receipt = [row for row in json.loads(output)["receipts"] if row.get("requested") == "guard"]
    assert len(guard_receipt) == 1, "T513: the close sealed " + repr(guard_receipt)
    detail = " ".join(entry["detail"] for entry in guard_receipt[0]["guard"]["checks"])
    assert "python3 -V" in detail, "T513: the guard did not run the step check: " + repr(detail)
    assert "violation.txt" not in detail, "T513: the guard ran the final check: " + repr(detail)
    review_clean_after(run, ctx)
    status, output, error = change(run, ctx["run"], "verify", request_id="VF-1")
    assert status == 1, "T513: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)
    assert receipt["code"] == "CHECK_FAILED", "T513: verify refused with " + repr(receipt["code"])
    assert document_of(ctx["run"])["state"] == "review-clean", (
        "T513: the red final check left the run in " + repr(document_of(ctx["run"])["state"])
    )


def test_a_path_owned_by_a_later_worker_step_closes_every_step_and_verifies(run, tmp_path):
    """atelier workflow T514: a path owned by a later worker step closes every step and verifies"""
    final_argv = (
        "python3",
        "-c",
        "import os, sys; sys.exit(1 if os.path.exists('src/violation.txt') "
        "and not os.path.exists('docs/joined.txt') else 0)",
    )
    ctx = open_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        ("src", "docs"),
        (),
        [("src",), ("docs",)],
        seam="none",
        tests="none",
        agent="worker",
        final_check_argv=final_argv,
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T514: baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, "T514: implement-start 1 exited " + str(status) + ": " + repr(output)
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "violation.txt"), "w", encoding="utf-8") as handle:
        handle.write("the first step changes a path the final check names\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CL-1")
    assert status == 0, "T514: step 1 close exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "2", request_id="I-2")
    assert status == 0, "T514: implement-start 2 exited " + str(status) + ": " + repr(output)
    staged_report(ctx, 2)
    os.makedirs(os.path.join(ctx["repo"], "docs"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "docs", "joined.txt"), "w", encoding="utf-8") as handle:
        handle.write("the final worker step joins the deferred path\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="CL-2")
    assert status == 0, "T514: step 2 close exited " + str(status) + ": " + repr(output)
    review_clean_after(run, ctx)
    status, output, error = change(run, ctx["run"], "verify", request_id="VF-1")
    assert status == 0, "T514: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    verified = json.loads(output)
    entries = {entry["name"]: entry for entry in verified["guard"]["checks"]}
    assert entries["ticket-check"]["status"] == "passed", (
        "T514: the verification guard is " + repr(entries["ticket-check"])
    )
    assert "python3 -c" in entries["ticket-check"]["detail"], (
        "T514: verify did not run the final check: " + repr(entries["ticket-check"])
    )
    assert document_of(ctx["run"])["state"] == "verified", (
        "T514: the run reached " + repr(document_of(ctx["run"])["state"])
    )


def test_disjoint_ready_steps_still_open_in_one_attempt_under_a_final_check(run, tmp_path):
    """atelier workflow T515: disjoint ready steps still open in one attempt under a final check"""
    final_argv = ("python3", "-c", "import os, sys; sys.exit(0)")
    ctx = open_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        ("src", "docs"),
        (),
        [("src",), ("docs",)],
        depends=["none", "none"],
        seam="none",
        tests="none",
        agent="worker",
        final_check_argv=final_argv,
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T515: baseline exited " + str(status) + ": " + repr(output)
    for step in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(step), request_id="I-" + str(step)
        )
        assert status == 0, (
            "T515: implement-start " + str(step) + " exited " + str(status) + ": " + repr(output)
        )
    document = document_of(ctx["run"])
    numbers = [step["number"] for step in document["attempt"]["steps"]]
    assert numbers == [1, 2], "T515: the attempt sealed steps " + repr(numbers)


def test_a_final_check_with_another_limit_runs_fresh_at_verify(run, tmp_path):
    """atelier workflow T519: a final check with another limit runs fresh at verify"""
    slow = (
        "python3",
        "-c",
        "import os, time; time.sleep(2 if os.path.exists('src/example.py') else 0)",
    )
    ctx = open_plan(
        run,
        str(tmp_path),
        slow,
        ("src",),
        (),
        [("src",)],
        seam="none",
        tests="none",
        agent="worker",
        final_check_argv=slow,
        final_check_timeout=1000,
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T519: baseline exited " + str(status) + ": " + repr(output)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, "T519: implement-start exited " + str(status) + ": " + repr(output)
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 0, (
        "T519: the step guard refused the step the final check has yet to see: "
        + str(status)
        + " "
        + repr(output)
    )
    review_clean_after(run, ctx)
    status, output, error = change(run, ctx["run"], "verify", request_id="VF-1")
    assert status == 1, "T519: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)
    assert receipt["code"] == "CHECK_TIMEOUT", (
        "T519: verify reused the green receipt of the step check and refused with "
        + repr(receipt["code"])
    )
    assert " ".join(slow) in receipt["reason"], "T519: verify reasons " + repr(receipt["reason"])
    assert document_of(ctx["run"])["state"] == "review-clean", (
        "T519: the timed-out final check left the run in "
        + repr(document_of(ctx["run"])["state"])
    )


def test_a_red_final_check_baseline_names_that_repository_and_its_argv(run, tmp_path):
    """atelier workflow T523: a red final check baseline names that repository and its argv"""
    base = str(tmp_path)
    step_argv = ("python3", "-V")
    final_argv = ("python3", "-c", "import sys; sys.exit(1)")
    ctx = open_repository_plan(
        run,
        base,
        step_argv,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        final_checks={"repo-b": final_argv},
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 1, (
        "T523: the red final check baseline exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["code"] == "BASELINE_FAILED", (
        "T523: the baseline carries " + repr(receipt["code"])
    )
    assert "repo-b: " in receipt["reason"], "T523: the baseline reasons " + repr(receipt["reason"])
    assert " ".join(final_argv) in receipt["reason"], (
        "T523: the baseline reasons " + repr(receipt["reason"])
    )
    guard = receipt["guard"]["checks"]
    assert [entry["status"] for entry in guard] == ["passed", "failed"], (
        "T523: the guard of the baseline is " + repr(guard)
    )
    assert " ".join(step_argv) in guard[0]["detail"], (
        "T523: the entry of repo-a is " + repr(guard[0])
    )
    assert guard[1]["detail"].startswith("repo-b: ") and " ".join(final_argv) in guard[1]["detail"], (
        "T523: the entry of repo-b is " + repr(guard[1])
    )
    assert document_of(ctx["run"])["state"] == "initialized", (
        "T523: the red baseline left " + repr(document_of(ctx["run"])["state"])
    )
