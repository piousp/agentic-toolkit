"""Cases for the decision escalation of pablo-atelier."""

import hashlib
import json
import os
import re
import sys

from atelier.helpers import FIXTURES, SCRIPTS, git, script
from atelier.test_operation import (
    allowing,
    call,
    change,
    code_of,
    decide as decide_operation,
    document_of,
    execute,
    gh_shim,
    operation_environment,
    published_operations,
    published_run,
    read_bytes,
    revision_of,
    write_json,
)

MACHINE = SCRIPTS / "atelier_machine.py"
machine = script("atelier_machine")
decision = script("atelier_decision")


def fixture(name):
    """Return the path of one fixture document of the skill."""
    return str(FIXTURES / name)


def reason_of(output):
    """Return the reason one machine receipt carries, or None for a receipt that has none."""
    try:
        return json.loads(output).get("reason")
    except ValueError:
        return None


def escalation_environment(monkeypatch):
    """The decision environment the escalation cases drive the machine with."""
    for kind in ("PLAN", "COMMIT", "DELETE", "PUSH", "REBASE", "GLOBAL_INSTALL", "OPEN_PR"):
        monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_" + kind, "0.7")
    monkeypatch.setenv("ATELIER_DECISION_TIMEOUT_SECONDS", "30")
    for name in ("SYSTEMONE_BASE_URL", "SYSTEMONE_API_KEY", "SYSTEMONE_MODEL"):
        monkeypatch.delenv(name, raising=False)


def body(marker):
    """A text long enough that one whole section of it spends more than a small budget."""
    lines = ["def " + marker + "():"] + [
        "    return " + str(index) + "  # " + marker for index in range(1, 120)
    ]
    return "\n".join(lines) + "\n"


def goal_bytes(area, check_argv=("python3", "-V"), forbidden=()):
    """The bytes of the goal document an escalation case admits its run against."""
    block = {
        "areaScope": list(area),
        "forbiddenPaths": list(forbidden),
        "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
        "successCriteria": [
            {"id": "SC-1", "observation": "the escalation of one question closes without executing"}
        ],
    }
    return (
        "# Goal: the decision escalation of one run\n"
        "\n"
        "An escalation case admits its run against the goal this document declares.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    ).encode("utf-8")


def request_document(plan_sha256, head, allowed, area, context, questions, run_id, goal):
    """The run request the escalation cases seal: one approved plan bound to one goal, one step and one workspace."""
    return {
        "schemaVersion": 2,
        "runId": run_id,
        "approvedPlan": {
            "sha256": plan_sha256,
            "goalSha256": hashlib.sha256(goal).hexdigest(),
        },
        "steps": [
            {
                "number": 1,
                "ticket": {
                    "id": "T-1",
                    "title": "decision escalation",
                    "objective": "close the escalation of one question",
                    "testIntent": "an unverified row never authorizes",
                    "allowedPaths": list(allowed),
                    "contextPaths": list(context),
                    "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
                },
                "dispatch": "mode: tdd",
                "seam": "S8 decision-escalation",
            }
        ],
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": list(questions),
        "operations": [],
    }


def open_run(
    run,
    monkeypatch,
    base,
    name,
    first_bytes=4096,
    second_bytes=200000,
    files=None,
    allowed=("src",),
    area=("src",),
    context=(),
    questions=(),
    coverage=True,
):
    """A repository on its run branch, its approved request and revision 1, with its budgets frozen."""
    monkeypatch.setenv("ATELIER_DECISION_STATE_BYTES", str(first_bytes))
    monkeypatch.setenv("ATELIER_DECISION_STATE_BYTES_SECOND", str(second_bytes))
    directory = os.path.join(base, name)
    os.makedirs(directory)
    repo = os.path.join(directory, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    for path, content in (files or {}).items():
        target = os.path.join(repo, path)
        if os.path.dirname(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = read_bytes(fixture("plan.txt"))
    plan_path = os.path.join(directory, "approved-plan.md")
    with open(plan_path, "wb") as handle:
        handle.write(plan)
    goal = goal_bytes(area)
    goal_path = os.path.join(directory, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    request_path = os.path.join(directory, "request.json")
    write_json(
        request_path,
        request_document(
            hashlib.sha256(plan).hexdigest(), head, allowed, area, context, questions, "run-escalation", goal
        ),
    )
    run_dir = os.path.join(directory, "run")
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
        plan_path,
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
    ctx = {"base": directory, "repo": repo, "run": run_dir, "head": head, "plan": plan_path}
    if coverage:
        coverage_of(run, ctx)
    return ctx


def coverage_of(run, ctx, request_id="C-0"):
    """Answer the coverage question of the run with the allow the seat signed, so execution may open."""
    status, output, error = change(
        run,
        ctx["run"],
        "coverage-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("coverage-response-allow.json"),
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


def escalated_run(
    run, monkeypatch, base, name, edits=None, first_bytes=2000, second_bytes=200000, example=None
):
    """A run whose attempt passed its guards, with two files the passes can cut apart."""
    files = {"src/alpha.py": body("alpha"), "src/beta.py": body("beta")}
    files.update(edits or {})
    ctx = open_run(run, monkeypatch, base, name, first_bytes, second_bytes, files=files)
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, (
        "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "implement-record",
        "--step",
        "1",
        "--report",
        fixture("workflow-report-done.md"),
        request_id="I-2",
    )
    assert status == 0, (
        "implement-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write(body("example") if example is None else example)
    status, output, error = change(run, ctx["run"], "guard", "--scope", "attempt", request_id="G-1")
    assert status == 0, "guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert document_of(ctx["run"])["state"] == "guarded", (
        "the guarded run holds " + repr(document_of(ctx["run"])["state"])
    )
    return ctx


def open_commit(run, ctx, request_id="O-1"):
    """Open the mandatory commit of a guarded run."""
    status, output, error = change(
        run, ctx["run"], "operation-open", "--kind", "commit", request_id=request_id
    )
    assert status == 0, (
        "operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return ctx


def decide(run, ctx, name, pass_number, request_id):
    """Decide one pending operation from the response of the seat a case saved."""
    return change(
        run,
        ctx["run"],
        "operation-decide",
        "--pass",
        pass_number,
        "--response-file",
        name if os.path.isabs(name) else fixture(name),
        request_id=request_id,
    )


def recommendation(run, ctx, scope, name, request_id):
    """Record the recommendation of the analyst over one scope."""
    return change(
        run,
        ctx["run"],
        "decision-analyst",
        "--scope",
        scope,
        "--recommendation",
        fixture(name),
        request_id=request_id,
    )


def approval_file(ctx, name):
    """The approval a person writes, naming the request and the payload the run waits on."""
    needs = document_of(ctx["run"])["pendingOperation"]["escalation"]["needsHuman"]
    path = os.path.join(ctx["base"], name)
    write_json(path, {"requestId": needs["requestId"], "payloadSha256": needs["payloadSha256"]})
    return path


def human(run, ctx, scope, approval, plan=None, request_id="H-1"):
    """Resolve the terminal condition of a run with the approval a person wrote."""
    args = ["--scope", scope, "--approval", approval]
    if plan is not None:
        args += ["--plan", plan]
    return change(run, ctx["run"], "decision-human", *args, request_id=request_id)


def escalate_to_analyst(run, ctx):
    """A first pass under the threshold and a second answer the seat never gave leave the analyst the question."""
    status, output, error = decide(run, ctx, "escalation-pass-uncertain.json", "1", "D-1")
    assert status == 1, "the open first pass exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DECISION_PENDING", (
        "the open first pass carries " + repr(code_of(output))
    )
    status, output, error = decide(run, ctx, "escalation-response-invalid.json", "2", "D-2")
    assert status == 1, "the unreadable second pass exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "MODEL_OUTPUT_INVALID", (
        "the unreadable second pass carries " + repr(code_of(output))
    )
    pending = document_of(ctx["run"])["pendingOperation"]
    assert pending["escalation"]["stage"] == "analyst", (
        "the escalation is at " + repr(pending["escalation"]["stage"])
    )
    return pending


def escalation_of(document):
    """Return the escalation block of one run document."""
    return document["pendingOperation"]["escalation"]


def questions_of(projection):
    """Return the questions one projection carries."""
    return projection["questions"]


def patches_of(projection):
    """Return the patch of every file the projected state carries."""
    return {item["path"]: item["patch"] for item in json.loads(projection["state"])["diff"]["files"]}


def call_in(run, directory, run_dir, *args):
    """Run one atelier_machine command from one directory and return its exit code and streams."""
    result = run(
        [sys.executable, str(MACHINE), str(run_dir), *args],
        cwd=directory,
        env={"PYTHONPATH": str(SCRIPTS)},
    )
    return result.code, result.out, result.err


def test_the_open_pr_body_file_is_the_one_inside_the_run_directory(run, tmp_path, monkeypatch):
    """atelier operation T77: the open-pr body file is the one inside the run directory"""
    operation_environment(monkeypatch)
    for name in ("/" + "tmp" + "/" + "outside.md", "../outside.md", ".git/body.md"):
        refused = machine.parse_operation(
            {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": name}
        )
        assert isinstance(refused, machine.Failure), "T77: the contract parsed " + repr(name)
        assert refused.code == "TOOL_REFUSED", (
            "T77: " + repr(name) + " carries " + repr(refused.code)
        )
    accepted = machine.parse_operation(
        {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": "pr-body.md"}
    )
    assert isinstance(accepted, machine.Pass), (
        "T77: the relative body file was refused: " + repr(accepted)
    )
    assert accepted.value.bodyFile == "pr-body.md", (
        "T77: the contract names " + repr(accepted.value.bodyFile)
    )

    base = str(tmp_path)
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    decoy = os.path.join(base, "decoy")
    os.makedirs(decoy, exist_ok=True)
    with open(os.path.join(decoy, "pr-body.md"), "w", encoding="utf-8") as handle:
        handle.write("the body of another directory\n")
    ctx = published_run(run, base, "inside", (push, pull))
    body_path = os.path.join(ctx["run"], "pr-body.md")
    request_path = os.path.join(base, "inside-pull.json")
    write_json(request_path, pull)

    status, output, error = call_in(
        run,
        decoy,
        ctx["run"],
        "operation-open",
        "--operation",
        request_path,
        "--request-id",
        "O-1",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    assert status == 1, (
        "T77: the unreadable body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "TOOL_REFUSED", (
        "T77: the unreadable body carries " + repr(code_of(output)) + " " + repr(output)
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert checks["body"]["detail"] == "TOOL_REFUSED: the approved body is not readable: " + body_path, (
        "T77: the body check is " + repr(checks.get("body"))
    )

    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T77: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = call_in(
        run,
        decoy,
        ctx["run"],
        "operation-open",
        "--operation",
        request_path,
        "--request-id",
        "O-1B",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    assert status == 0, (
        "T77: the readable body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert checks["body"]["status"] == "passed" and checks["body"]["detail"] == (
        "the approved body is the projection of the verified ledger"
    ), "T77: the body check is " + repr(checks.get("body"))
    status, output, error = decide_operation(run, ctx, "O-1", allowing(base, "allow-pr.json"))
    assert status == 0, (
        "T77: the pull request could not decide: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = execute(run, ctx)
    assert status == 0, (
        "T77: the pull request exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    assert len(creates) == 1, "T77: the tool was called " + repr(creates)
    assert creates[0] == (
        "pr create --draft --head run-branch --base main --title the run --body-file " + body_path
    ), "T77: the tool was called with " + repr(creates[0])


def test_only_an_unresolved_first_pass_opens_the_second_and_the_second_carries_more_evidence(
    run, tmp_path, monkeypatch
):
    """atelier escalation T47: only an unresolved first pass opens the second, and the second carries more evidence"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    # A decisive answer closes the case in one pass: a second one is never asked.
    allowed = escalated_run(run, monkeypatch, base, "allowed")
    open_commit(run, allowed)
    status, output, error = decide(run, allowed, "escalation-pass-allowed.json", "1", "D-1")
    assert status == 0, (
        "T47: the allowed first pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["decision"]["pass"] == 1, (
        "T47: the allowed pass is " + repr(receipt["decision"]["pass"])
    )
    assert receipt["decision"]["votes"] == {
        "O-1": {"label": "allow", "probability": 0.9}
    }, (
        "T47: the allowed vote is " + repr(receipt["decision"]["votes"])
    )
    document = document_of(allowed["run"])
    assert document["attempts"]["decision"] == 2, (
        "T47: the allowed first pass spent " + repr(document["attempts"]["decision"])
    )
    assert escalation_of(document)["stage"] == "authorized", (
        "T47: the allowed escalation is " + repr(escalation_of(document)["stage"])
    )
    assert len(escalation_of(document)["projections"]) == 1, (
        "T47: the allowed escalation collected " + repr(escalation_of(document)["projections"])
    )
    status, output, error = decide(
        run, allowed, os.path.join(base, "no-such-answer.json"), "2", "D-2"
    )
    assert status == 1, (
        "T47: the second pass after an allow exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T47: the second pass after an allow carries " + repr(code_of(output))
    )
    assert document_of(allowed["run"])["attempts"]["decision"] == 2, (
        "T47: the refused second pass spent a call"
    )

    # A decisive denial closes it with one call as well.
    denied = escalated_run(run, monkeypatch, base, "denied")
    open_commit(run, denied)
    status, output, error = decide(run, denied, "escalation-pass-denied.json", "1", "D-1")
    assert status == 1, "T47: the denied first pass exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "CONFIRMATION_DENIED", (
        "T47: the denied first pass carries " + repr(code_of(output))
    )
    assert document_of(denied["run"])["attempts"]["decision"] == 2, (
        "T47: the denial spent a second call"
    )

    # Only a first pass that left the question open opens the second one.
    uncertain = escalated_run(run, monkeypatch, base, "uncertain")
    open_commit(run, uncertain)
    status, output, error = decide(run, uncertain, "escalation-pass-uncertain.json", "1", "D-1")
    assert status == 1, "T47: the uncertain first pass exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DECISION_PENDING", (
        "T47: the uncertain first pass carries " + repr(code_of(output))
    )
    document = document_of(uncertain["run"])
    assert escalation_of(document)["stage"] == "pass-2", (
        "T47: the uncertain escalation is " + repr(escalation_of(document)["stage"])
    )
    first = escalation_of(document)["projections"][0]
    assert first["omittedFiles"] != [], "T47: the first pass left nothing out: " + repr(first)
    status, output, error = decide(run, uncertain, "escalation-pass-allowed.json", "2", "D-2")
    assert status == 0, (
        "T47: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["decision"]["pass"] == 2, (
        "T47: the second pass is " + repr(json.loads(output)["decision"]["pass"])
    )
    document = document_of(uncertain["run"])
    escalation = escalation_of(document)
    assert len(escalation["projections"]) == 2, (
        "T47: the escalation collected " + repr(escalation["projections"])
    )
    second = escalation["projections"][1]
    assert (
        second["includedDiffBytes"] > first["includedDiffBytes"]
        or len(second["includedFiles"]) > len(first["includedFiles"])
    ), "T47: the second projection did not grow: " + repr(
        (first["includedDiffBytes"], second["includedDiffBytes"])
    )
    assert second["originalDiffBytes"] == first["originalDiffBytes"], (
        "T47: the two passes measured different evidence: "
        + repr((first["originalDiffBytes"], second["originalDiffBytes"]))
    )
    questions = questions_of(second)
    assert sorted(questions) == ["O-1"], "T47: the second pass asked " + repr(sorted(questions))
    criteria = questions["O-1"]["criteria"]
    assert sorted(criteria) == ["allow", "deny"], (
        "T47: the second pass carries " + repr(sorted(criteria))
    )
    assert sorted(questions_of(first)["O-1"]["criteria"]) == sorted(criteria), (
        "T47: the second pass changed the closed vocabulary"
    )
    instructions = questions["O-1"]["instructions"]
    patches = patches_of(second)
    for path in first["omittedFiles"]:
        assert path in instructions, "T47: the second question does not name " + path
        assert patches[path] in instructions, (
            "T47: the second question does not carry " + path + " complete"
        )
    for label in ("allow", "deny"):
        assert label + ": " in instructions, (
            "T47: the second question does not state the " + label + " criterion on its own"
        )
    assert len(patches) > len(first["includedFiles"]), (
        "T47: the second state carries " + repr(sorted(patches))
    )
    assert document["attempts"]["decision"] == 3, (
        "T47: the two passes spent " + repr(document["attempts"]["decision"])
    )
    assert escalation["stage"] == "authorized", (
        "T47: the escalation of an allowed second pass is " + repr(escalation["stage"])
    )
    assert document["pendingOperation"]["intent"] is not None, (
        "T47: the allowed second pass recorded no intent"
    )


def test_a_denial_of_the_analyst_closes_without_executing(run, tmp_path, monkeypatch):
    """atelier escalation T48: a denial of the analyst closes without executing"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = escalated_run(run, monkeypatch, base, "denied")
    open_commit(run, ctx)
    pending = escalate_to_analyst(run, ctx)
    assert len(pending["decisions"]) == 1, "T48: the run decided " + repr(pending["decisions"])
    assert pending["result"] is None, "T48: the escalation executed " + repr(pending["result"])
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T48: the escalation moved HEAD"
    status, output, error = recommendation(run, ctx, "operation", "escalation-analyst-deny.json", "A-1")
    assert status == 1, (
        "T48: the denial exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "CONFIRMATION_DENIED", (
        "T48: the denial carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert document["state"] == "failed", "T48: the denial left the run in " + repr(document["state"])
    assert document["verdict"] == "failed", (
        "T48: the denial left the verdict " + repr(document["verdict"])
    )
    assert document["pendingOperation"]["result"] is None, (
        "T48: the denial executed " + repr(document["pendingOperation"]["result"])
    )
    assert document["pendingOperation"]["intent"] is None, "T48: the denial recorded an intent"
    assert escalation_of(document)["analyst"]["labels"] == {"O-1": "deny"}, (
        "T48: the row reads " + repr(escalation_of(document)["analyst"])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T48: the denial moved HEAD"
    assert git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") != "", (
        "T48: the denial left the workspace clean"
    )
    status, output, error = change(run, ctx["run"], "operation-execute", request_id="X-1")
    assert status == 1, (
        "T48: the execute after a denial exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "RUN_COMPLETED", (
        "T48: the execute after a denial carries " + repr(code_of(output))
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], (
        "T48: the execute after a denial moved HEAD"
    )


def test_an_allow_of_the_analyst_executes_only_with_non_empty_evidence_and_never_beats_a_guard(
    run, tmp_path, monkeypatch
):
    """atelier escalation T49: an allow of the analyst executes only with non-empty evidence and never beats a guard"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    # Verified evidence authorizes, and the operation runs under every guard again.
    verified = escalated_run(run, monkeypatch, base, "verified")
    open_commit(run, verified)
    escalate_to_analyst(run, verified)
    status, output, error = recommendation(
        run, verified, "operation", "escalation-analyst-allow-verified.json", "A-1"
    )
    assert status == 0, (
        "T49: the verified allow exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(verified["run"])
    assert document["pendingOperation"]["intent"] is not None, (
        "T49: the verified allow recorded no intent"
    )
    assert escalation_of(document)["analyst"]["labels"] == {"O-1": "allow"}, (
        "T49: the verified row is " + repr(escalation_of(document)["analyst"])
    )
    status, output, error = change(run, verified["run"], "operation-execute", request_id="X-1")
    assert status == 0, (
        "T49: the verified execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert git(verified["repo"], "rev-list", "--count", verified["head"] + "..HEAD") == "1", (
        "T49: the verified allow made other commits"
    )

    # Inferred evidence authorizes too.
    inferred = escalated_run(run, monkeypatch, base, "inferred")
    open_commit(run, inferred)
    escalate_to_analyst(run, inferred)
    status, output, error = recommendation(
        run, inferred, "operation", "escalation-analyst-allow-inferred.json", "A-1"
    )
    assert status == 0, (
        "T49: the inferred allow exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(run, inferred["run"], "operation-execute", request_id="X-1")
    assert status == 0, (
        "T49: the inferred execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert git(inferred["repo"], "rev-list", "--count", inferred["head"] + "..HEAD") == "1", (
        "T49: the inferred allow made other commits"
    )

    # An unverified row is degraded by code, and the run stops for a person.
    unverified = escalated_run(run, monkeypatch, base, "unverified")
    open_commit(run, unverified)
    escalate_to_analyst(run, unverified)
    status, output, error = recommendation(
        run, unverified, "operation", "escalation-analyst-allow-unverified.json", "A-1"
    )
    assert status == 1, (
        "T49: the unverified allow exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T49: the unverified allow carries " + repr(code_of(output))
    )
    document = document_of(unverified["run"])
    needs = escalation_of(document)["needsHuman"]
    assert needs is not None, "T49: the unverified allow recorded no human condition"
    assert needs["state"] == "NEEDS_HUMAN", (
        "T49: the human condition is " + repr(needs["state"])
    )
    assert escalation_of(document)["analyst"]["labels"] == {"O-1": "uncertain"}, (
        "T49: the unverified row was not degraded: " + repr(escalation_of(document)["analyst"])
    )
    assert "decision-human" in needs["resumeCommand"], (
        "T49: the human condition names no resume command: " + repr(needs)
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T49: the degraded allow recorded an intent"
    )
    status, output, error = change(run, unverified["run"], "operation-execute", request_id="X-1")
    assert status == 1, (
        "T49: the execute after a degraded allow exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "CONFIRMATION_DENIED", (
        "T49: the execute after a degraded allow carries " + repr(code_of(output))
    )
    assert git(unverified["repo"], "rev-parse", "HEAD") == unverified["head"], (
        "T49: the degraded allow moved HEAD"
    )

    # A person may approve it, and the guard still decides: a changed workspace never runs.
    approval = approval_file(unverified, "approval.json")
    status, output, error = human(run, unverified, "operation", approval, request_id="H-1")
    assert status == 0, (
        "T49: the human approval exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(unverified["run"])["pendingOperation"]["intent"] is not None, (
        "T49: the approval recorded no intent"
    )
    with open(os.path.join(unverified["repo"], "src", "example.py"), "a", encoding="utf-8") as handle:
        handle.write("# a line the seat never saw\n")
    status, output, error = change(run, unverified["run"], "operation-execute", request_id="X-2")
    assert status == 1, (
        "T49: the changed guard exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) in ("WORKSPACE_MISMATCH", "DIFF_INVALID", "CHECK_FAILED"), (
        "T49: the changed guard carries " + repr(code_of(output))
    )
    assert git(unverified["repo"], "rev-parse", "HEAD") == unverified["head"], (
        "T49: the approval beat the changed guard"
    )
    assert document_of(unverified["run"])["pendingOperation"]["result"] is None, (
        "T49: the changed guard recorded a result"
    )


def test_a_malformed_output_is_auditable_through_the_escalation(run, tmp_path, monkeypatch):
    """atelier escalation T50: a malformed output is auditable through the escalation"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    # A malformed first pass opens the second one and leaves its own receipt.
    ctx = escalated_run(run, monkeypatch, base, "recovered")
    open_commit(run, ctx)
    status, output, error = decide(run, ctx, "escalation-response-invalid.json", "1", "D-1")
    assert status == 1, (
        "T50: the malformed first pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "MODEL_OUTPUT_INVALID", (
        "T50: the malformed first pass carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "pass-2", (
        "T50: the malformed escalation is " + repr(escalation_of(document)["stage"])
    )
    assert document["receipts"][-1]["code"] == "MODEL_OUTPUT_INVALID", (
        "T50: the receipt reads " + repr(document["receipts"][-1]["code"])
    )
    status, output, error = decide(run, ctx, "escalation-pass-allowed.json", "2", "D-2")
    assert status == 0, (
        "T50: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    codes = [receipt["code"] for receipt in document["receipts"]]
    assert "MODEL_OUTPUT_INVALID" in codes, (
        "T50: the run forgot the malformed pass: " + repr(codes)
    )
    last = document["receipts"][-1]
    assert last["decision"]["pass"] == 2, (
        "T50: the recovered receipt carries " + repr(last["decision"]["pass"])
    )
    assert last["decision"]["votes"] == {"O-1": {"label": "allow", "probability": 0.9}}, (
        "T50: the recovered vote is " + repr(last["decision"]["votes"])
    )
    assert last["decision"]["projection"]["sha256"] == escalation_of(document)["projections"][1][
        "sha256"
    ], "T50: the recovered receipt carries another projection"
    assert escalation_of(document)["stage"] == "authorized", (
        "T50: the recovered escalation is " + repr(escalation_of(document)["stage"])
    )
    assert document["pendingOperation"]["intent"] is not None, (
        "T50: the recovered allow recorded no intent"
    )

    # Two malformed passes leave the question to the analyst.
    lost = escalated_run(run, monkeypatch, base, "lost")
    open_commit(run, lost)
    status, output, error = decide(run, lost, "escalation-response-invalid.json", "1", "D-1")
    assert status == 1, (
        "T50: the first malformed pass exited " + str(status) + ": " + repr(output)
    )
    status, output, error = decide(run, lost, "escalation-response-invalid.json", "2", "D-2")
    assert status == 1, (
        "T50: the second malformed pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "MODEL_OUTPUT_INVALID", (
        "T50: the second malformed pass carries " + repr(code_of(output))
    )
    document = document_of(lost["run"])
    assert escalation_of(document)["stage"] == "analyst", (
        "T50: the two malformed passes leave " + repr(escalation_of(document)["stage"])
    )
    assert len(escalation_of(document)["projections"]) == 2, (
        "T50: the two malformed passes collected " + repr(escalation_of(document)["projections"])
    )
    assert document["attempts"]["decision"] == 3, (
        "T50: the two malformed passes spent " + repr(document["attempts"]["decision"])
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T50: the malformed passes recorded an intent"
    )
    assert document["state"] == "guarded", (
        "T50: the malformed passes left " + repr(document["state"])
    )


def test_the_plan_questions_form_one_batch_before_implementing_and_a_wider_plan_is_declared_first(
    run, tmp_path, monkeypatch
):
    """atelier escalation T51: the plan questions form one batch before implementing and a wider plan is declared first"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    plan_files = {"src/alpha.py": body("alpha"), "src/beta.py": body("beta")}
    ctx = open_run(run, monkeypatch, base, "batch", 4096, 200000, files=plan_files, questions=("Q-1", "Q-2"))
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T51: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-0"
    )
    assert status == 1, (
        "T51: implement-start before the batch exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T51: implement-start before the batch carries " + repr(code_of(output))
    )

    # Several questions travel in one single first request.
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-first.json"),
        request_id="P-1",
    )
    assert status == 1, (
        "T51: the first batch pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T51: the first batch pass carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert document["attempts"]["decision"] == 2, (
        "T51: the first batch spent " + repr(document["attempts"]["decision"])
    )
    decision = document["planDecision"]
    assert decision["closed"] is False, "T51: the open batch reads " + repr(decision["closed"])
    assert decision["labels"] == {"Q-1": "allow"}, (
        "T51: the open batch settled " + repr(decision["labels"])
    )
    assert len(decision["escalation"]["projections"]) == 1, (
        "T51: the first pass collected " + repr(decision["escalation"]["projections"])
    )
    first = decision["escalation"]["projections"][0]
    assert sorted(questions_of(first)) == ["Q-1", "Q-2"], (
        "T51: the first request asked " + repr(sorted(questions_of(first)))
    )
    assert first["omittedFiles"] != [], "T51: the first pass left nothing out: " + repr(first)

    # The subset the first pass left open travels in one single second request.
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        fixture("escalation-plan-second.json"),
        request_id="P-2",
    )
    assert status == 0, (
        "T51: the second batch pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["attempts"]["decision"] == 3, (
        "T51: the second batch spent " + repr(document["attempts"]["decision"])
    )
    decision = document["planDecision"]
    assert decision["closed"] is True, "T51: the closed batch reads " + repr(decision["closed"])
    assert decision["labels"] == {"Q-1": "allow", "Q-2": "allow"}, (
        "T51: the closed batch settled " + repr(decision["labels"])
    )
    second = decision["escalation"]["projections"][1]
    assert sorted(questions_of(second)) == ["Q-2"], (
        "T51: the second request asked " + repr(sorted(questions_of(second)))
    )
    assert (
        second["includedDiffBytes"] > first["includedDiffBytes"]
        or len(second["includedFiles"]) > len(first["includedFiles"])
    ), "T51: the second plan projection did not grow"

    # A second batch is refused, and a batch after implementing is refused too.
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-first.json"),
        request_id="P-3",
    )
    assert status == 1, "T51: the second batch exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", (
        "T51: the second batch carries " + repr(code_of(output))
    )
    assert document_of(ctx["run"])["attempts"]["decision"] == 3, (
        "T51: the second batch spent a call"
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, (
        "T51: implement-start after the batch exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-first.json"),
        request_id="P-4",
    )
    assert status == 1, "T51: the later batch exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", (
        "T51: the later batch carries " + repr(code_of(output))
    )
    assert document_of(ctx["run"])["attempts"]["decision"] == 3, (
        "T51: the later batch spent a call"
    )

    # A wider plan may never choose a context path.
    outside = open_run(
        run,
        monkeypatch,
        base,
        "outside",
        4096,
        200000,
        files={"src/secret/locked.py": body("locked")},
        allowed=("src/secret",),
        area=("src",),
        context=("src/secret",),
        questions=("Q-1",),
    )
    status, output, error = change(run, outside["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T51: the outside baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        outside["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-first.json"),
        request_id="P-1",
    )
    assert status == 1, (
        "T51: the context path batch exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "TICKET_OUTSIDE_GOAL", (
        "T51: the context path batch carries " + repr(code_of(output))
    )
    assert document_of(outside["run"])["attempts"]["decision"] == 1, (
        "T51: the context path batch spent a call"
    )

    # The analyst covers the questions the two passes left open, and a person closes them
    # with a raw approved plan whose hash replaces the approval the run had.
    widened = open_run(run, monkeypatch, base, "widened", 4096, 200000, files=plan_files, questions=("Q-1", "Q-2"))
    status, output, error = change(run, widened["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T51: the widened baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        widened["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-unresolved.json"),
        request_id="P-1",
    )
    assert status == 1, (
        "T51: the unresolved batch exited " + str(status) + ": " + repr(output)
    )
    status, output, error = change(
        run,
        widened["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        fixture("escalation-response-invalid.json"),
        request_id="P-2",
    )
    assert status == 1, (
        "T51: the unreadable second batch exited " + str(status) + ": " + repr(output)
    )
    status, output, error = recommendation(
        run, widened, "plan", "escalation-analyst-plan-unverified.json", "A-1"
    )
    assert status == 1, (
        "T51: the unverified plan row exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T51: the unverified plan row carries " + repr(code_of(output))
    )
    document = document_of(widened["run"])
    needs = document["planDecision"]["escalation"]["needsHuman"]
    assert needs is not None, "T51: the plan batch recorded no human condition"
    assert needs["state"] == "NEEDS_HUMAN", (
        "T51: the plan human condition is " + repr(needs["state"])
    )
    assert document["planDecision"]["closed"] is False, "T51: the degraded row closed the batch"
    approval = os.path.join(base, "plan-approval.json")
    write_json(approval, {"requestId": needs["requestId"], "payloadSha256": needs["payloadSha256"]})
    status, output, error = human(
        run,
        widened,
        "plan",
        approval,
        plan=fixture("escalation-plan-widened.md"),
        request_id="H-1",
    )
    assert status == 0, (
        "T51: the human plan exit " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(widened["run"])
    assert document["planDecision"]["closed"] is True, (
        "T51: the human plan did not close the batch"
    )
    widened_plan = read_bytes(fixture("escalation-plan-widened.md"))
    assert document["approvedPlanSha256"] == hashlib.sha256(widened_plan).hexdigest(), (
        "T51: the approval did not replace the plan"
    )
    assert document["approvedPlanText"] == widened_plan.decode("utf-8"), (
        "T51: the approved plan text is " + repr(document["approvedPlanText"][:40])
    )
    assert document["coverageDecision"]["status"] == "pending", (
        "T51: the new plan bytes left the coverage " + repr(document["coverageDecision"]["status"])
    )
    status, output, error = change(
        run, widened["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 1, (
        "T51: implement-start after the human plan exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T51: implement-start after the human plan carries " + repr(code_of(output))
    )
    assert document_of(widened["run"])["attempts"]["implementation"] == 0, (
        "T51: implement-start after the human plan opened an attempt"
    )


def test_a_second_pass_that_adds_no_evidence_is_refused_without_spending_the_call(
    run, tmp_path, monkeypatch
):
    """atelier escalation T52: a second pass that adds no evidence is refused without spending the call"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = escalated_run(
        run,
        monkeypatch,
        base,
        "identical",
        edits={"src/alpha.py": "def alpha():\n    return 1\n", "src/beta.py": "def beta():\n    return 2\n"},
        example="def example():\n    return 3\n",
    )
    open_commit(run, ctx)
    status, output, error = decide(run, ctx, "escalation-pass-uncertain.json", "1", "D-1")
    assert status == 1, "T52: the uncertain first pass exited " + str(status) + ": " + repr(output)
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "pass-2", (
        "T52: the escalation is " + repr(escalation_of(document)["stage"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T52: the first pass spent " + repr(document["attempts"]["decision"])
    )
    revision = document["revision"]
    first = escalation_of(document)["projections"][0]
    assert first["truncated"] is False, "T52: the first pass cut " + repr(first["truncated"])
    # The answer file does not exist: a call would have said so, so the code never made one.
    status, output, error = decide(
        run, ctx, os.path.join(base, "no-such-answer.json"), "2", "D-2"
    )
    assert status == 1, (
        "T52: the second pass without growth exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T52: the second pass without growth carries " + repr(code_of(output))
    )
    assert "adds no evidence" in reason_of(output), (
        "T52: the rejection reads " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    assert document["revision"] == revision + 1, (
        "T52: the rejection left revision " + repr(document["revision"])
    )
    assert document["state"] == "guarded", (
        "T52: the rejection left the run in " + repr(document["state"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T52: the refused second pass spent " + repr(document["attempts"]["decision"])
    )
    assert len(document["pendingOperation"]["decisions"]) == 1, (
        "T52: the refused second pass decided " + repr(document["pendingOperation"]["decisions"])
    )
    assert len(escalation_of(document)["projections"]) == 1, (
        "T52: the refused second pass projected " + repr(escalation_of(document)["projections"])
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T52: the refused second pass recorded an intent"
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], (
        "T52: the refused second pass moved HEAD"
    )


def test_a_second_pass_that_cannot_grow_hands_the_operation_to_the_analyst_without_paying_the_call(
    run, tmp_path, monkeypatch
):
    """atelier escalation T122: a second pass that cannot grow hands the operation to the analyst without paying the call"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    capped = {
        "src/alpha.py": "def alpha():\n    return 1\n",
        "src/beta.py": "def beta():\n    return 2\n",
    }
    ctx = escalated_run(
        run, monkeypatch, base, "capped", edits=capped, example="def example():\n    return 3\n"
    )
    open_commit(run, ctx)
    status, output, error = decide(run, ctx, "escalation-pass-uncertain.json", "1", "D-1")
    assert status == 1, "T122: the uncertain first pass exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DECISION_PENDING", (
        "T122: the uncertain first pass carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "pass-2", (
        "T122: the escalation is " + repr(escalation_of(document)["stage"])
    )
    assert escalation_of(document)["projections"][0]["truncated"] is False, (
        "T122: the first pass cut its projection"
    )
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = decide(run, ctx, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    assert status == 1, (
        "T122: the second pass without growth exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T122: the second pass without growth carries " + repr(code_of(output))
    )
    assert "adds no evidence" in reason_of(output), (
        "T122: the refusal reads " + repr(reason_of(output))
    )
    assert "analyst" in reason_of(output), (
        "T122: the refusal names no consequence: " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "analyst", (
        "T122: the refused second pass leaves the escalation at "
        + repr(escalation_of(document)["stage"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T122: the refused second pass spent " + repr(document["attempts"]["decision"])
    )
    assert len(escalation_of(document)["projections"]) == 1, (
        "T122: the refused second pass projected "
        + repr(len(escalation_of(document)["projections"]))
    )
    assert len(document["pendingOperation"]["decisions"]) == 1, (
        "T122: the refused second pass recorded a decision"
    )
    assert document["state"] == "guarded", (
        "T122: the refusal left the run in " + repr(document["state"])
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T122: the refusal recorded an intent"
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T122: the refusal moved HEAD"
    # The analyst answers with the evidence the first pass paid for, and the operation runs once.
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-allow-verified.json", "A-1"
    )
    assert status == 0, (
        "T122: the verified allow exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["analyst"]["labels"] == {"O-1": "allow"}, (
        "T122: the analyst row is " + repr(escalation_of(document)["analyst"])
    )
    assert document["pendingOperation"]["intent"] is not None, (
        "T122: the verified allow recorded no intent"
    )
    status, output, error = change(run, ctx["run"], "operation-execute", request_id="X-1")
    assert status == 0, (
        "T122: the execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["pendingOperation"]["result"] is not None, (
        "T122: the execute recorded no result"
    )
    commits = git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")
    assert commits == "1", "T122: the execution made " + repr(commits) + " commits"


def test_a_plan_question_no_second_pass_can_enlarge_is_answered_by_the_analyst(
    run, tmp_path, monkeypatch
):
    """atelier escalation T123: a plan question no second pass can enlarge is answered by the analyst"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    capped = {
        "src/alpha.py": "def alpha():\n    return 1\n",
        "src/beta.py": "def beta():\n    return 2\n",
    }
    ctx = open_run(
        run, monkeypatch, base, "capped-plan", 4096, 200000, files=capped, questions=("Q-1", "Q-2")
    )
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T123: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-unresolved.json"),
        request_id="P-1",
    )
    assert status == 1, (
        "T123: the first batch pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T123: the first batch pass carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    assert decision["escalation"]["stage"] == "pass-2", (
        "T123: the batch is at " + repr(decision["escalation"]["stage"])
    )
    assert decision["labels"] == {"Q-2": "allow"}, (
        "T123: the first batch pass settled " + repr(decision["labels"])
    )
    assert decision["escalation"]["projections"][0]["truncated"] is False, (
        "T123: the first batch pass cut its projection"
    )
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        os.path.join(base, "no-such-answer.json"),
        request_id="P-2",
    )
    assert status == 1, (
        "T123: the second batch pass without growth exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T123: the second batch pass without growth carries " + repr(code_of(output))
    )
    assert "adds no evidence" in reason_of(output), (
        "T123: the refusal reads " + repr(reason_of(output))
    )
    assert "analyst" in reason_of(output), (
        "T123: the refusal names no consequence: " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    assert document["revision"] == revision + 1, (
        "T123: the refusal left revision " + repr(document["revision"])
    )
    assert decision["escalation"]["stage"] == "analyst", (
        "T123: the refused batch leaves the escalation at " + repr(decision["escalation"]["stage"])
    )
    assert decision["closed"] is False, "T123: the refusal closed the batch"
    assert decision["labels"] == {"Q-2": "allow"}, (
        "T123: the refusal changed the settled labels to " + repr(decision["labels"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T123: the refused batch spent " + repr(document["attempts"]["decision"])
    )
    assert len(decision["escalation"]["projections"]) == 1, (
        "T123: the refused batch projected " + repr(len(decision["escalation"]["projections"]))
    )
    assert document["state"] == "baselined", (
        "T123: the refusal left the run in " + repr(document["state"])
    )
    # The analyst is accepted: an Unverified row reaches the block a person signs.
    status, output, error = recommendation(
        run, ctx, "plan", "escalation-analyst-plan-unverified.json", "A-1"
    )
    assert status == 1, (
        "T123: the unverified plan row exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T123: the unverified plan row carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    escalation = decision["escalation"]
    needs = escalation["needsHuman"]
    assert needs is not None, "T123: the analyst recorded no human condition"
    assert needs["state"] == "NEEDS_HUMAN", "T123: the human condition is " + repr(needs["state"])
    assert needs["scope"] == "plan", "T123: the human condition covers " + repr(needs["scope"])
    assert needs["questions"] == ["Q-1"], (
        "T123: the human condition covers " + repr(needs["questions"])
    )
    assert "decision-human" in needs["resumeCommand"], (
        "T123: the human condition names no resume command: " + repr(needs)
    )
    assert escalation["analyst"]["labels"] == {"Q-1": "uncertain"}, (
        "T123: the unverified row was not degraded: " + repr(escalation["analyst"])
    )
    assert decision["closed"] is False, "T123: the degraded row closed the batch"
    assert decision["labels"] == {"Q-2": "allow"}, (
        "T123: the analyst changed the settled labels to " + repr(decision["labels"])
    )
    assert document["state"] == "baselined", (
        "T123: the analyst left the run in " + repr(document["state"])
    )


def test_the_analyst_decides_with_the_evidence_it_has_after_a_second_pass_it_never_paid(
    run, tmp_path, monkeypatch
):
    """atelier escalation T124: the analyst decides with the evidence it has after a second pass it never paid"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    capped = {
        "src/alpha.py": "def alpha():\n    return 1\n",
        "src/beta.py": "def beta():\n    return 2\n",
    }
    example = "def example():\n    return 3\n"

    # A verified denial closes the run after the refusal, and the effect never runs.
    denied = escalated_run(run, monkeypatch, base, "refused-denied", edits=capped, example=example)
    open_commit(run, denied)
    status, output, error = decide(run, denied, "escalation-pass-uncertain.json", "1", "D-1")
    assert status == 1, "T124: the uncertain first pass exited " + str(status) + ": " + repr(output)
    status, output, error = decide(
        run, denied, os.path.join(base, "no-such-answer.json"), "2", "D-2"
    )
    assert status == 1, (
        "T124: the refused second pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T124: the refused second pass carries " + repr(code_of(output))
    )
    assert escalation_of(document_of(denied["run"]))["stage"] == "analyst", (
        "T124: the refusal leaves the escalation at "
        + repr(escalation_of(document_of(denied["run"]))["stage"])
    )
    status, output, error = recommendation(
        run, denied, "operation", "escalation-analyst-deny.json", "A-1"
    )
    assert status == 1, (
        "T124: the denial exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "CONFIRMATION_DENIED", (
        "T124: the denial carries " + repr(code_of(output))
    )
    document = document_of(denied["run"])
    assert document["state"] == "failed", (
        "T124: the denial left the run in " + repr(document["state"])
    )
    assert document["verdict"] == "failed", (
        "T124: the denial left the verdict " + repr(document["verdict"])
    )
    assert document["pendingOperation"]["result"] is None, (
        "T124: the denial executed the operation"
    )
    assert document["pendingOperation"]["intent"] is None, "T124: the denial recorded an intent"
    assert git(denied["repo"], "rev-parse", "HEAD") == denied["head"], (
        "T124: the denial moved HEAD"
    )
    status, output, error = change(run, denied["run"], "operation-execute", request_id="X-1")
    assert status == 1, (
        "T124: the execute after a denial exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "RUN_COMPLETED", (
        "T124: the execute after a denial carries " + repr(code_of(output))
    )
    assert git(denied["repo"], "rev-parse", "HEAD") == denied["head"], (
        "T124: the execute after a denial moved HEAD"
    )

    # An Unverified allow is degraded by code after the refusal, and the run stops for a person.
    unverified = escalated_run(
        run, monkeypatch, base, "refused-unverified", edits=capped, example=example
    )
    open_commit(run, unverified)
    status, output, error = decide(run, unverified, "escalation-pass-uncertain.json", "1", "D-1")
    assert status == 1, "T124: the uncertain first pass exited " + str(status) + ": " + repr(output)
    status, output, error = decide(
        run, unverified, os.path.join(base, "no-such-answer.json"), "2", "D-2"
    )
    assert status == 1, (
        "T124: the refused second pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T124: the refused second pass carries " + repr(code_of(output))
    )
    status, output, error = recommendation(
        run, unverified, "operation", "escalation-analyst-allow-unverified.json", "A-1"
    )
    assert status == 1, (
        "T124: the unverified allow exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T124: the unverified allow carries " + repr(code_of(output))
    )
    document = document_of(unverified["run"])
    needs = escalation_of(document)["needsHuman"]
    assert needs is not None, "T124: the unverified allow recorded no human condition"
    assert needs["state"] == "NEEDS_HUMAN", (
        "T124: the human condition is " + repr(needs["state"])
    )
    assert needs["scope"] == "operation", (
        "T124: the human condition covers " + repr(needs["scope"])
    )
    assert "decision-human" in needs["resumeCommand"], (
        "T124: the human condition names no resume command: " + repr(needs)
    )
    assert escalation_of(document)["analyst"]["labels"] == {"O-1": "uncertain"}, (
        "T124: the unverified row was not degraded: " + repr(escalation_of(document)["analyst"])
    )
    assert document["state"] == "guarded", (
        "T124: the degraded allow left the run in " + repr(document["state"])
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T124: the degraded allow recorded an intent"
    )
    assert document["pendingOperation"]["result"] is None, (
        "T124: the degraded allow executed the operation"
    )
    status, output, error = change(run, unverified["run"], "operation-execute", request_id="X-1")
    assert status == 1, (
        "T124: the execute after a degraded allow exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "CONFIRMATION_DENIED", (
        "T124: the execute after a degraded allow carries " + repr(code_of(output))
    )
    assert git(unverified["repo"], "rev-parse", "HEAD") == unverified["head"], (
        "T124: the degraded allow moved HEAD"
    )


def test_a_second_pass_whose_projection_exceeds_the_frozen_budget_hands_the_operation_to_the_analyst(
    run, tmp_path, monkeypatch
):
    """atelier escalation T125: a second pass whose projection exceeds the frozen budget hands the operation to the analyst"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    # The second budget is frozen above the first one and below the omitted diff, so the second
    # projection can carry no more than the first: the question must not stay wedged at pass-2.
    ctx = escalated_run(run, monkeypatch, base, "second-budget", first_bytes=2000, second_bytes=2500)
    open_commit(run, ctx)
    status, output, error = decide(run, ctx, "escalation-pass-uncertain.json", "1", "D-1")
    assert status == 1, "T125: the uncertain first pass exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DECISION_PENDING", (
        "T125: the uncertain first pass carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "pass-2", (
        "T125: the escalation is " + repr(escalation_of(document)["stage"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T125: the first pass spent " + repr(document["attempts"]["decision"])
    )
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = decide(run, ctx, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    assert status == 1, (
        "T125: the second pass that cannot be projected exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "EVIDENCE_TOO_LARGE", (
        "T125: the second pass that cannot be projected carries " + repr(code_of(output))
    )
    assert "analyst" in reason_of(output), (
        "T125: the refusal names no consequence: " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "analyst", (
        "T125: the refused second pass leaves the escalation at "
        + repr(escalation_of(document)["stage"])
    )
    assert document["revision"] == revision + 1, (
        "T125: the refusal left revision " + repr(document["revision"])
    )
    assert document["state"] == "guarded", (
        "T125: the refusal left the run in " + repr(document["state"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T125: the refused second pass spent " + repr(document["attempts"]["decision"])
    )
    assert len(escalation_of(document)["projections"]) == 1, (
        "T125: the refused second pass projected "
        + repr(len(escalation_of(document)["projections"]))
    )
    assert len(document["pendingOperation"]["decisions"]) == 1, (
        "T125: the refused second pass recorded a decision"
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T125: the refusal recorded an intent"
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T125: the refusal moved HEAD"
    # The analyst answers with the evidence the first pass paid for, and the operation runs once.
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-allow-verified.json", "A-1"
    )
    assert status == 0, (
        "T125: the verified allow exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["analyst"]["labels"] == {"O-1": "allow"}, (
        "T125: the analyst row is " + repr(escalation_of(document)["analyst"])
    )
    assert document["pendingOperation"]["intent"] is not None, (
        "T125: the verified allow recorded no intent"
    )
    status, output, error = change(run, ctx["run"], "operation-execute", request_id="X-1")
    assert status == 0, (
        "T125: the execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["pendingOperation"]["result"] is not None, (
        "T125: the execute recorded no result"
    )
    commits = git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")
    assert commits == "1", "T125: the execution made " + repr(commits) + " commits"


def test_a_plan_question_whose_second_pass_cannot_be_projected_is_answered_by_the_analyst(
    run, tmp_path, monkeypatch
):
    """atelier escalation T126: a plan question whose second pass cannot be projected is answered by the analyst"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    # The second budget is frozen above the first one and below the omitted diff, so the second
    # pass of the batch can carry no more than the first one.
    ctx = open_run(
        run,
        monkeypatch,
        base,
        "second-budget",
        2000,
        2500,
        files={"src/alpha.py": body("alpha"), "src/beta.py": body("beta")},
        questions=("Q-1", "Q-2"),
    )
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T126: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-unresolved.json"),
        request_id="P-1",
    )
    assert status == 1, (
        "T126: the first batch pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T126: the first batch pass carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    assert decision["escalation"]["stage"] == "pass-2", (
        "T126: the batch is at " + repr(decision["escalation"]["stage"])
    )
    assert decision["labels"] == {"Q-2": "allow"}, (
        "T126: the first batch pass settled " + repr(decision["labels"])
    )
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        os.path.join(base, "no-such-answer.json"),
        request_id="P-2",
    )
    assert status == 1, (
        "T126: the second batch pass that cannot be projected exited "
        + str(status)
        + ": "
        + repr(output)
    )
    assert code_of(output) == "EVIDENCE_TOO_LARGE", (
        "T126: the second batch pass that cannot be projected carries " + repr(code_of(output))
    )
    assert "analyst" in reason_of(output), (
        "T126: the refusal names no consequence: " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    assert document["revision"] == revision + 1, (
        "T126: the refusal left revision " + repr(document["revision"])
    )
    assert decision["escalation"]["stage"] == "analyst", (
        "T126: the refused batch leaves the escalation at " + repr(decision["escalation"]["stage"])
    )
    assert decision["closed"] is False, "T126: the refusal closed the batch"
    assert decision["labels"] == {"Q-2": "allow"}, (
        "T126: the refusal changed the settled labels to " + repr(decision["labels"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T126: the refused batch spent " + repr(document["attempts"]["decision"])
    )
    assert len(decision["escalation"]["projections"]) == 1, (
        "T126: the refused batch projected " + repr(len(decision["escalation"]["projections"]))
    )
    assert document["state"] == "baselined", (
        "T126: the refusal left the run in " + repr(document["state"])
    )
    # The analyst is accepted: its Unverified row reaches the block a person signs.
    status, output, error = recommendation(
        run, ctx, "plan", "escalation-analyst-plan-unverified.json", "A-1"
    )
    assert status == 1, (
        "T126: the unverified plan row exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T126: the unverified plan row carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    escalation = decision["escalation"]
    assert escalation["analyst"]["labels"] == {"Q-1": "uncertain"}, (
        "T126: the unverified row was not degraded: " + repr(escalation["analyst"])
    )
    needs = escalation["needsHuman"]
    assert needs is not None, "T126: the analyst recorded no human condition"
    assert needs["scope"] == "plan", "T126: the human condition covers " + repr(needs["scope"])
    assert needs["questions"] == ["Q-1"], (
        "T126: the human condition covers " + repr(needs["questions"])
    )
    assert document["state"] == "baselined", (
        "T126: the analyst left the run in " + repr(document["state"])
    )


def test_a_first_plan_pass_the_frozen_budget_cannot_hold_is_refused_with_the_code_the_projection_carries_and_pays_no_call(
    run, tmp_path, monkeypatch
):
    """atelier escalation T127: a first plan pass the frozen budget cannot hold is refused with the code the projection carries and pays no call"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    # The first budget holds the metadata and the single coverage question, and stays below
    # what the metadata and the two plan questions weigh together, so the plan batch pass 1
    # can never be projected and no byte of evidence enters it.
    ctx = open_run(run, monkeypatch, base, "first-budget", first_bytes=600, questions=("Q-1", "Q-2"))
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T127: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "baselined", (
        "T127: the baseline left the run in " + repr(document["state"])
    )
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        os.path.join(base, "no-such-answer.json"),
        request_id="P-1",
    )
    assert status == 1, (
        "T127: the first batch pass that cannot be projected exited "
        + str(status)
        + ": "
        + repr(output)
    )
    assert code_of(output) == "EVIDENCE_TOO_LARGE", (
        "T127: the first batch pass that cannot be projected carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert document["revision"] == revision + 1, (
        "T127: the refusal left revision " + repr(document["revision"])
    )
    assert document["state"] == "baselined", (
        "T127: the refusal left the run in " + repr(document["state"])
    )
    assert document["planDecision"] is None, (
        "T127: the refusal recorded a batch decision: " + repr(document["planDecision"])
    )
    assert document["attempts"]["decision"] == 1, (
        "T127: the refused first pass spent " + repr(document["attempts"]["decision"])
    )


def test_the_plan_question_carries_the_area_the_branch_the_base_and_the_step_and_no_plan_hash_and_pass_2_carries_no_guard_clause():
    """atelier escalation T158: the plan question carries the area, the branch, the base and the step and no plan hash, and pass 2 carries no guard clause"""
    HEX64 = re.compile(r"[0-9a-f]{64}")
    BASE = "2" * 40
    document = {
        "runId": "run-t158",
        "state": "baselined",
        "approvedPlanSha256": "d" * 64,
        "request": {"steps": [{"number": 3, "ticket": {}, "dispatch": "mode: tdd", "seam": "S8"}]},
        "repo": {"branch": "run-branch", "head": "1" * 40},
        "workspace": {"baseCommit": BASE},
    }

    asked = machine.plan_question("Q-1", document, ("src",))
    assert asked.instructions == (
        "Q-1: resolve the plan question the run declared before implementation. paths an "
        "answer may choose: src. branch run-branch, base " + BASE + ", step 3."
    ), "T158: the plan question reads " + repr(asked.instructions)
    assert "src" in asked.instructions, (
        "T158: the area is missing from " + repr(asked.instructions)
    )
    assert "run-branch" in asked.instructions, (
        "T158: the branch is missing from " + repr(asked.instructions)
    )
    assert BASE in asked.instructions, (
        "T158: the base is missing from " + repr(asked.instructions)
    )
    assert "step 3" in asked.instructions, (
        "T158: the step is missing from " + repr(asked.instructions)
    )
    assert HEX64.search(asked.instructions) is None, (
        "T158: the plan question carries a 64-hex value: " + repr(asked.instructions)
    )
    assert sorted(asked.criteria) == ["allow", "deny"], (
        "T158: the plan criteria are " + repr(sorted(asked.criteria))
    )
    empty = machine.plan_question("Q-2", document, ())
    assert "paths an answer may choose: none. branch " in empty.instructions, (
        "T158: an empty area reads " + repr(empty.instructions)
    )

    metadata = machine.plan_metadata(document, ("src",), 1)
    assert metadata["plan"] == {"step": 3, "paths": ["src"]}, (
        "T158: the plan metadata is " + repr(metadata["plan"])
    )
    assert "sha256" not in metadata["plan"], (
        "T158: the plan metadata carries " + repr(metadata["plan"])
    )
    assert HEX64.search(json.dumps(metadata, sort_keys=True)) is None, (
        "T158: the plan metadata carries a 64-hex value: " + repr(metadata)
    )

    first = decision.DecisionQuestion(
        instructions="Q-1: resolve the plan question.",
        criteria={"allow": "the area is enough", "deny": "the area is not enough"},
    )
    second = machine.second_pass_question(first, ("a.py",), {"a.py": "+x"})
    text = second.instructions
    assert "Files the first pass left out, complete: a.py: +x." in text, (
        "T158: the second pass question reads " + repr(text)
    )
    assert (
        "Criterion of each label, on its own: allow: the area is enough; "
        "deny: the area is not enough." in text
    ), "T158: the second pass criteria read " + repr(text)
    assert "Guard evidence" not in text, (
        "T158: the second pass question carries a guard clause: " + repr(text)
    )
    assert text.startswith(
        first.instructions + " Second pass of the same question, over more evidence."
    ), "T158: the second pass question opens " + repr(text)
    unpatched = machine.second_pass_question(first, ("a.py",), {})
    assert "Files the first pass left out, complete: none." in unpatched.instructions, (
        "T158: an omitted file without a patch reads " + repr(unpatched.instructions)
    )


def test_the_plan_batch_decides_at_the_plan_family_threshold(run, tmp_path, monkeypatch):
    """atelier escalation T163: the plan batch decides at the plan family's threshold"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    # The run freezes its thresholds at init, so both families are set before it opens.
    monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_PLAN", "0.80")
    monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_COMMIT", "0.70")
    ctx = open_run(run, monkeypatch, base, "plan-family", questions=("Q-1",))
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T163: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    answer_path = os.path.join(base, "plan-answer.json")
    write_json(
        answer_path,
        {
            "answers": {
                "Q-1": {
                    "probabilities": {"allow": 0.75, "deny": 0.20},
                    "choice": "uncertain",
                    "confidence": 0.5,
                    "joint": 0.5,
                }
            }
        },
    )
    status, output, error = change(
        run, ctx["run"], "plan-decide", "--pass", "1", "--response-file", answer_path, request_id="P-1"
    )
    assert status == 1, (
        "T163: the batch pass exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T163: the batch pass carries " + repr(code_of(output))
    )
    evidence = json.loads(output)["decision"]
    assert evidence["threshold"] == 0.80, (
        "T163: the receipt threshold is " + repr(evidence["threshold"])
    )
    assert evidence["thresholdKind"] == "plan", (
        "T163: the receipt family is " + repr(evidence["thresholdKind"])
    )
    document = document_of(ctx["run"])
    batch = document["planDecision"]
    assert batch["labels"] == {}, "T163: the uncertain batch settled " + repr(batch["labels"])
    assert batch["escalation"]["stage"] == "pass-2", (
        "T163: the uncertain batch is at " + repr(batch["escalation"]["stage"])
    )
    assert document["attempts"]["decision"] == 2, (
        "T163: the batch pass spent " + repr(document["attempts"]["decision"])
    )


def test_the_machines_operation_question_carries_the_measured_guards_on_both_passes(
    run, tmp_path, monkeypatch
):
    """atelier escalation T165: the machine's operation question carries the measured guards on both passes"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = escalated_run(run, monkeypatch, base, "guarded-question")
    open_commit(run, ctx)
    pending = document_of(ctx["run"])["pendingOperation"]
    expected = ", ".join(
        entry["name"] + " " + entry["status"] for entry in pending["guard"]["checks"]
    )
    assert expected != "", "T165: the recorded guard carries no check: " + repr(pending["guard"])
    first = pending["projection"]["questions"]["O-1"]["instructions"]
    assert "guards: " + expected + "." in first, "T165: the first question reads " + repr(first)
    assert "guards: none." not in first, (
        "T165: the first question carries no measured guard: " + repr(first)
    )
    escalated = escalate_to_analyst(run, ctx)
    second = escalated["escalation"]["projections"][1]["questions"]["O-1"]["instructions"]
    assert "guards: " + expected + "." in second, (
        "T165: the second question reads " + repr(second)
    )
    assert "guards: none." not in second, (
        "T165: the second question carries no measured guard: " + repr(second)
    )


def analyst_row(question_id, evidence, recommendation="uncertain", verification="Verified"):
    """One analyst row as a case writes it."""
    return {
        "questionId": question_id,
        "recommendation": recommendation,
        "verification": verification,
        "evidence": evidence,
        "rationale": "the measured diff stays inside the approved paths and the approved check",
        "notCovered": "nothing the operation needs is left out",
    }


def test_a_round_carries_new_evidence_only_when_an_unresolved_row_changes_its_evidence_text():
    """atelier escalation T244: a round carries new evidence only when an unresolved row changes its evidence text"""
    previous = {"rows": [analyst_row("O-1", "src/example.py:1")]}
    assert (
        machine.analyst_round_adds_evidence(
            previous, [analyst_row("O-1", "src/example.py:1")], ("O-1",)
        )
        is False
    ), "T244: the same evidence text counted as new evidence"
    assert (
        machine.analyst_round_adds_evidence(
            previous, [analyst_row("O-1", "src/example.py:1-2")], ("O-1",)
        )
        is True
    ), "T244: a changed evidence text counted as the evidence the round before sent"
    assert (
        machine.analyst_round_adds_evidence(
            None, [analyst_row("O-1", "src/example.py:1")], ("O-1",)
        )
        is True
    ), "T244: the first round of a question carried no evidence"


def test_the_evidence_a_resolved_question_changes_is_no_new_evidence_for_an_open_one():
    """atelier escalation T259: the evidence a resolved question changes is no new evidence for an open one"""
    previous = {
        "rows": [
            analyst_row("O-1", "src/example.py:1"),
            analyst_row("O-2", "src/beta.py:2"),
        ]
    }
    rows = [
        analyst_row("O-1", "src/example.py:1"),
        analyst_row("O-2", "src/beta.py:2-3"),
    ]
    assert (
        machine.analyst_round_adds_evidence(previous, rows, ("O-1",)) is False
    ), "T259: the evidence text a resolved question changed counted as new evidence for the open one"


def test_analyst_unsettled_names_the_round_for_a_settled_open_row_and_the_human_after_the_round_or_on_an_unverified_row():
    """atelier escalation T243: analyst_unsettled names the round for a settled open row and the human after the round or on an Unverified row"""
    row = analyst_row("O-1", "src/example.py:1")
    doc = {"rows": [row]}

    def stop(escalation, rows):
        return machine.analyst_unsettled(
            "operation", escalation, rows, ("O-1",), "A-1", "f" * 64, doc, "2026-12-21T00:00:00Z"
        )

    opened = machine.escalation_record()
    opened["stage"] = "analyst"
    answer = stop(opened, [row])
    assert answer.stage == "analyst-round", (
        "T243: the settled open row leaves the escalation at " + repr(answer.stage)
    )
    assert answer.code == "ANALYST_ROUND_PENDING", (
        "T243: the settled open row carries " + repr(answer.code)
    )
    assert answer.needs_human is None, (
        "T243: the settled open row parks a person with " + repr(answer.needs_human)
    )
    assert answer.detail != "", "T243: the round states no reason"
    spent = dict(opened)
    spent["stage"] = machine.ANALYST_ROUND_STAGE
    spent["analyst"] = doc
    parked = stop(spent, [row])
    assert parked.stage == "human", (
        "T243: the round already spent leaves the escalation at " + repr(parked.stage)
    )
    assert parked.code == "DECISION_PENDING", (
        "T243: the round already spent carries " + repr(parked.code)
    )
    assert parked.needs_human["state"] == "NEEDS_HUMAN", (
        "T243: the round already spent records " + repr(parked.needs_human)
    )
    assert parked.needs_human["scope"] == "operation", (
        "T243: the round already spent covers " + repr(parked.needs_human["scope"])
    )
    assert parked.needs_human["questions"] == ["O-1"], (
        "T243: the round already spent names " + repr(parked.needs_human["questions"])
    )
    assert parked.needs_human["payloadSha256"] == "f" * 64, (
        "T243: the round already spent freezes " + repr(parked.needs_human["payloadSha256"])
    )
    assert "decision-human --scope operation" in parked.needs_human["resumeCommand"], (
        "T243: the round already spent names no resume command: " + repr(parked.needs_human)
    )
    degraded = stop(
        opened, [analyst_row("O-1", "src/example.py:1", "allow", "Unverified")]
    )
    assert degraded.stage == "human", (
        "T243: the unverified row leaves the escalation at " + repr(degraded.stage)
    )
    assert degraded.needs_human["state"] == "NEEDS_HUMAN", (
        "T243: the unverified row records " + repr(degraded.needs_human)
    )


def test_an_analyst_row_that_leaves_the_operation_open_opens_one_bounded_extra_round(
    run, tmp_path, monkeypatch
):
    """atelier escalation T237: an analyst row that leaves the operation open opens one bounded extra round"""
    escalation_environment(monkeypatch)
    ctx = escalated_run(run, monkeypatch, str(tmp_path), "analyst-round")
    open_commit(run, ctx)
    escalate_to_analyst(run, ctx)
    state = document_of(ctx["run"])["state"]
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-uncertain-verified.json", "A-1"
    )
    assert status == 1, (
        "T237: the open analyst row exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "ANALYST_ROUND_PENDING", (
        "T237: the open analyst row carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    escalation = escalation_of(document)
    assert escalation["stage"] == "analyst-round", (
        "T237: the open analyst row leaves the escalation at " + repr(escalation["stage"])
    )
    assert escalation["needsHuman"] is None, (
        "T237: the open analyst row parked a person with " + repr(escalation["needsHuman"])
    )
    assert escalation["analyst"]["labels"] == {"O-1": "uncertain"}, (
        "T237: the open analyst row records " + repr(escalation["analyst"])
    )
    assert document["state"] == state, (
        "T237: the extra round left the run in " + repr(document["state"])
    )
    assert document["verdict"] is None, (
        "T237: the extra round left the verdict " + repr(document["verdict"])
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T237: the extra round recorded an intent"
    )
    assert document["pendingOperation"]["result"] is None, (
        "T237: the extra round executed " + repr(document["pendingOperation"]["result"])
    )
    assert document["attempts"]["decision"] == 4, (
        "T237: the coverage, the two passes and the extra round spent "
        + repr(document["attempts"]["decision"])
        + " decision attempts"
    )
    assert document["receipts"][-1]["code"] == "ANALYST_ROUND_PENDING", (
        "T237: the receipt reads " + repr(document["receipts"][-1]["code"])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T237: the extra round moved HEAD"


def test_the_open_extra_round_records_the_operation_as_uncertain_and_the_park_as_needing_a_person(
    run, tmp_path, monkeypatch
):
    """atelier escalation T258: the receipt of the open extra round records the operation as uncertain and the park as needing a person"""
    escalation_environment(monkeypatch)
    ctx = escalated_run(run, monkeypatch, str(tmp_path), "round-operation")
    open_commit(run, ctx)
    escalate_to_analyst(run, ctx)
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-uncertain-verified.json", "A-1"
    )
    assert status == 1, (
        "T258: the open extra round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    opened = json.loads(output)["operation"]
    assert opened["status"] == "uncertain", (
        "T258: the receipt of the open extra round records the operation as " + repr(opened)
    )
    assert opened["detail"] == "the extra analyst round answers the operation", (
        "T258: the receipt of the open extra round states " + repr(opened["detail"])
    )
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-uncertain-verified-repeat.json", "A-2"
    )
    assert status == 1, (
        "T258: the park of the repeated round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    parked = json.loads(output)["operation"]
    assert parked["status"] == "needs-human", (
        "T258: the receipt of the park records the operation as " + repr(parked)
    )
    assert parked["detail"] == "the operation needs a person", (
        "T258: the receipt of the park states " + repr(parked["detail"])
    )


def test_the_extra_round_that_settles_the_question_authorizes_and_never_parks_a_person(
    run, tmp_path, monkeypatch
):
    """atelier escalation T238: the extra round that settles the question authorizes and never parks a person"""
    escalation_environment(monkeypatch)
    ctx = escalated_run(run, monkeypatch, str(tmp_path), "round-settled")
    open_commit(run, ctx)
    escalate_to_analyst(run, ctx)
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-uncertain-verified.json", "A-1"
    )
    assert code_of(output) == "ANALYST_ROUND_PENDING", (
        "T238: the open analyst row carries " + repr(code_of(output))
    )
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-allow-verified-new.json", "A-2"
    )
    assert status == 0, (
        "T238: the settled extra round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    escalation = escalation_of(document)
    assert escalation["stage"] == "authorized", (
        "T238: the settled extra round leaves the escalation at " + repr(escalation["stage"])
    )
    assert escalation["needsHuman"] is None, (
        "T238: the settled extra round parked a person with " + repr(escalation["needsHuman"])
    )
    assert escalation["analyst"]["labels"] == {"O-1": "allow"}, (
        "T238: the settled extra round records " + repr(escalation["analyst"])
    )
    assert document["pendingOperation"]["intent"] is not None, (
        "T238: the settled extra round recorded no intent"
    )
    status, output, error = change(run, ctx["run"], "operation-execute", request_id="X-1")
    assert status == 0, (
        "T238: the execute after the extra round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T238: the settled extra round made other commits"
    )


def test_the_extra_round_that_leaves_the_question_open_parks_it_for_a_person(
    run, tmp_path, monkeypatch
):
    """atelier escalation T239: the extra round that leaves the question open parks it for a person"""
    escalation_environment(monkeypatch)
    ctx = escalated_run(run, monkeypatch, str(tmp_path), "round-open")
    open_commit(run, ctx)
    escalate_to_analyst(run, ctx)
    recommendation(run, ctx, "operation", "escalation-analyst-uncertain-verified.json", "A-1")
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-uncertain-verified-new.json", "A-2"
    )
    assert status == 1, (
        "T239: the open extra round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T239: the open extra round carries " + repr(code_of(output))
    )
    assert "after the extra analyst round carried new evidence" in reason_of(output), (
        "T239: the park names no spent round with new evidence: " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    escalation = escalation_of(document)
    assert escalation["stage"] == "human", (
        "T239: the open extra round leaves the escalation at " + repr(escalation["stage"])
    )
    needs = escalation["needsHuman"]
    assert needs is not None, "T239: the open extra round recorded no human condition"
    assert needs["state"] == "NEEDS_HUMAN", (
        "T239: the human condition is " + repr(needs["state"])
    )
    assert needs["scope"] == "operation", (
        "T239: the human condition covers " + repr(needs["scope"])
    )
    assert needs["questions"] == ["O-1"], (
        "T239: the human condition names " + repr(needs["questions"])
    )
    assert "decision-human --scope operation" in needs["resumeCommand"], (
        "T239: the human condition names no resume command: " + repr(needs)
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T239: the open extra round recorded an intent"
    )
    approval = approval_file(ctx, "approval.json")
    status, output, error = human(run, ctx, "operation", approval, request_id="H-1")
    assert status == 0, (
        "T239: the person who resumes the park exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert document_of(ctx["run"])["pendingOperation"]["intent"] is not None, (
        "T239: the person who resumes the park recorded no intent"
    )


def test_an_extra_round_that_repeats_the_evidence_parks_the_run_and_admits_no_third_round(
    run, tmp_path, monkeypatch
):
    """atelier escalation T240: an extra round that repeats the evidence parks the run and admits no third round"""
    escalation_environment(monkeypatch)
    ctx = escalated_run(run, monkeypatch, str(tmp_path), "round-repeated")
    open_commit(run, ctx)
    escalate_to_analyst(run, ctx)
    recommendation(run, ctx, "operation", "escalation-analyst-uncertain-verified.json", "A-1")
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-uncertain-verified-repeat.json", "A-2"
    )
    assert status == 1, (
        "T240: the repeated extra round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T240: the repeated extra round carries " + repr(code_of(output))
    )
    assert "repeated the evidence" in reason_of(output), (
        "T240: the park states no repeated evidence: " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    escalation = escalation_of(document)
    assert escalation["stage"] == "human", (
        "T240: the repeated extra round leaves the escalation at " + repr(escalation["stage"])
    )
    assert escalation["needsHuman"]["state"] == "NEEDS_HUMAN", (
        "T240: the repeated extra round records " + repr(escalation["needsHuman"])
    )
    status, output, error = recommendation(
        run, ctx, "operation", "escalation-analyst-uncertain-verified-new.json", "A-3"
    )
    assert status == 1, (
        "T240: the third round exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T240: the third round carries " + repr(code_of(output))
    )
    assert escalation_of(document_of(ctx["run"]))["stage"] == "human", (
        "T240: the third round moved the escalation"
    )


def test_a_plan_batch_the_analyst_left_open_opens_the_round_and_the_second_round_parks_it(
    run, tmp_path, monkeypatch
):
    """atelier escalation T242: a plan batch the analyst left open opens the round and the second round parks it"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    capped = {
        "src/alpha.py": "def alpha():\n    return 1\n",
        "src/beta.py": "def beta():\n    return 2\n",
    }
    ctx = open_run(
        run, monkeypatch, base, "capped-round", 4096, 200000, files=capped, questions=("Q-1", "Q-2")
    )
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T242: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-unresolved.json"),
        request_id="P-1",
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T242: the first batch pass carries " + repr(code_of(output))
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        os.path.join(base, "no-such-answer.json"),
        request_id="P-2",
    )
    assert document_of(ctx["run"])["planDecision"]["escalation"]["stage"] == "analyst", (
        "T242: the refused batch leaves the escalation at "
        + repr(document_of(ctx["run"])["planDecision"]["escalation"]["stage"])
    )
    status, output, error = recommendation(
        run, ctx, "plan", "escalation-analyst-plan-uncertain-verified.json", "A-1"
    )
    assert status == 1, (
        "T242: the open plan row exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "ANALYST_ROUND_PENDING", (
        "T242: the open plan row carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    escalation = decision["escalation"]
    assert escalation["stage"] == "analyst-round", (
        "T242: the open plan row leaves the escalation at " + repr(escalation["stage"])
    )
    assert escalation["needsHuman"] is None, (
        "T242: the open plan row parked a person with " + repr(escalation["needsHuman"])
    )
    assert decision["closed"] is False, "T242: the open plan row closed the batch"
    assert decision["labels"] == {"Q-2": "allow"}, (
        "T242: the open plan row settled " + repr(decision["labels"])
    )
    status, output, error = recommendation(
        run, ctx, "plan", "escalation-analyst-plan-uncertain-verified-new.json", "A-2"
    )
    assert status == 1, (
        "T242: the second plan round exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T242: the second plan round carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    escalation = decision["escalation"]
    assert escalation["stage"] == "human", (
        "T242: the second plan round leaves the escalation at " + repr(escalation["stage"])
    )
    needs = escalation["needsHuman"]
    assert needs is not None, "T242: the second plan round recorded no human condition"
    assert needs["state"] == "NEEDS_HUMAN", "T242: the plan condition is " + repr(needs["state"])
    assert needs["scope"] == "plan", "T242: the plan condition covers " + repr(needs["scope"])
    assert needs["questions"] == ["Q-1"], (
        "T242: the plan condition covers " + repr(needs["questions"])
    )
    assert "decision-human --scope plan" in needs["resumeCommand"], (
        "T242: the plan condition names no resume command: " + repr(needs)
    )
    assert decision["closed"] is False, "T242: the second plan round closed the batch"
    assert decision["labels"] == {"Q-2": "allow"}, (
        "T242: the second plan round changed the settled labels to " + repr(decision["labels"])
    )
    assert document["state"] == "baselined", (
        "T242: the second plan round left the run in " + repr(document["state"])
    )


def refactor_rows():
    """The two candidate rows the refactor stage of an escalation case seals."""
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


def committed_attempt(run, ctx, base, operation_id="C-1"):
    """Commit the guarded attempt of an escalation run through the operation contract."""
    open_commit(run, ctx, request_id=operation_id)
    status, output, error = decide(
        run,
        ctx,
        allowing(base, operation_id + "-allow.json", operation_id=operation_id),
        "1",
        operation_id + "-D",
    )
    assert status == 0, (
        "operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, ctx, request_id=operation_id + "-X")
    assert status == 0, (
        "operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return ctx


def refactor_stage(run, ctx, rows, request_id="F"):
    """Open the refactor stage of a committed run and seal the candidate block a case declares."""
    status, output, error = change(
        run, ctx["run"], "refactor-open", request_id=request_id + "-open"
    )
    assert status == 0, (
        "refactor-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    path = os.path.join(ctx["base"], request_id + "-candidates.json")
    write_json(path, rows)
    status, output, error = change(
        run, ctx["run"], "refactor-detect", "--candidates", path, request_id=request_id + "-detect"
    )
    assert status == 0, (
        "refactor-detect exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return path


def refactor_decide(run, ctx, name, pass_number, request_id):
    """Decide one pass over the selection of the sealed refactor candidates."""
    return change(
        run,
        ctx["run"],
        "refactor-decide",
        "--pass",
        pass_number,
        "--response-file",
        name if os.path.isabs(name) else fixture(name),
        request_id=request_id,
    )


def test_a_second_pass_of_the_selection_opens_over_the_files_the_range_changed(
    run, tmp_path, monkeypatch
):
    """atelier escalation T280: a second pass of the selection opens over the files the range changed"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    grows = committed_attempt(run, escalated_run(run, monkeypatch, base, "grows"), base)
    refactor_stage(run, grows, refactor_rows())
    status, output, error = refactor_decide(run, grows, "refactor-response-uncertain.json", "1", "F-3")
    assert status == 1, (
        "T280: the uncertain first pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T280: the uncertain first pass carries " + repr(code_of(output))
    )
    document = document_of(grows["run"])
    stage = document["refactor"]
    assert stage["decision"]["closed"] is False and stage["decision"]["labels"] == {}, (
        "T280: the open selection reads " + repr(stage["decision"])
    )
    assert stage["decision"]["escalation"]["stage"] == "pass-2", (
        "T280: the escalation is at " + repr(stage["decision"]["escalation"]["stage"])
    )
    first = stage["decision"]["escalation"]["projections"][0]
    assert first["includedFiles"] == ["refactor-candidates.json"], (
        "T280: the first pass read " + repr(first["includedFiles"])
    )
    status, output, error = refactor_decide(
        run, grows, "escalation-response-invalid.json", "2", "F-4"
    )
    assert status == 1, (
        "T280: the unreadable second pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "MODEL_OUTPUT_INVALID", (
        "T280: the unreadable second pass carries " + repr(code_of(output))
    )
    document = document_of(grows["run"])
    escalation = document["refactor"]["decision"]["escalation"]
    assert escalation["stage"] == "analyst", (
        "T280: the two passes left the escalation at " + repr(escalation["stage"])
    )
    second = escalation["projections"][1]
    assert sorted(second["includedFiles"]) == ["refactor-candidates.json", "src/example.py"], (
        "T280: the second pass read " + repr(second["includedFiles"])
    )
    assert (
        second["includedDiffBytes"] > first["includedDiffBytes"]
        or len(second["includedFiles"]) > len(first["includedFiles"])
    ), "T280: the second selection projection did not grow"

    long_example = "\n".join(["def example():"] + ["    return " + str(index) for index in range(1, 400)]) + "\n"
    capped = committed_attempt(
        run,
        escalated_run(
            run,
            monkeypatch,
            base,
            "capped",
            first_bytes=4096,
            second_bytes=5000,
            example=long_example,
        ),
        base,
        operation_id="C-2",
    )
    refactor_stage(run, capped, refactor_rows(), request_id="F-5")
    status, output, error = refactor_decide(run, capped, "refactor-response-uncertain.json", "1", "F-6")
    assert code_of(output) == "DECISION_PENDING", (
        "T280: the capped first pass carries " + repr(code_of(output))
    )
    spent = document_of(capped["run"])["attempts"]["decision"]
    # The response file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = refactor_decide(
        run, capped, os.path.join(base, "no-such-selection-answer.json"), "2", "F-7"
    )
    assert status == 1, (
        "T280: the second pass without growth exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T280: the second pass without growth carries " + repr(code_of(output))
    )
    assert "adds no evidence" in reason_of(output), (
        "T280: the refusal reads " + repr(reason_of(output))
    )
    document = document_of(capped["run"])
    assert document["attempts"]["decision"] == spent, (
        "T280: the refused second pass spent " + repr(document["attempts"])
    )
    assert len(document["refactor"]["decision"]["escalation"]["projections"]) == 1, (
        "T280: the refused second pass projected "
        + repr(document["refactor"]["decision"]["escalation"]["projections"])
    )
    assert document["state"] == "refactor-open", (
        "T280: the refusal left the run in " + repr(document["state"])
    )


def analyst_refactor(run, ctx, name, request_id):
    """Record the analyst rows over the refactor candidates the two selection passes left open."""
    return recommendation(run, ctx, "refactor", name, request_id)


def test_an_analyst_row_settles_the_selection_and_an_unverified_one_parks_the_run(
    run, tmp_path, monkeypatch
):
    """atelier escalation T281: an analyst row settles the selection and an unverified one parks the run"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    settled = committed_attempt(run, escalated_run(run, monkeypatch, base, "settled"), base)
    refactor_stage(run, settled, refactor_rows())
    status, output, error = refactor_decide(
        run, settled, "refactor-response-uncertain.json", "1", "F-3"
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T281: the open first pass carries " + repr(code_of(output))
    )
    status, output, error = refactor_decide(
        run, settled, "escalation-response-invalid.json", "2", "F-4"
    )
    assert code_of(output) == "MODEL_OUTPUT_INVALID", (
        "T281: the unreadable second pass carries " + repr(code_of(output))
    )
    document = document_of(settled["run"])
    assert document["refactor"]["decision"]["escalation"]["stage"] == "analyst", (
        "T281: the two passes left the escalation at "
        + repr(document["refactor"]["decision"]["escalation"]["stage"])
    )
    status, output, error = analyst_refactor(
        run, settled, "refactor-analyst-allow-verified.json", "A-1"
    )
    assert status == 0, (
        "T281: the verified analyst rows exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(settled["run"])
    stage = document["refactor"]
    assert stage["decision"]["closed"] is True, (
        "T281: the verified rows left the selection open: " + repr(stage["decision"])
    )
    assert stage["decision"]["labels"] == {"RF-1": "allow", "RF-2": "allow"}, (
        "T281: the verified rows settled " + repr(stage["decision"]["labels"])
    )
    assert stage["selection"] == {"selected": ["RF-1", "RF-2"], "not_selected": []}, (
        "T281: the analyst settled the partition " + repr(stage["selection"])
    )
    assert document["state"] == "refactor-open", (
        "T281: the settled selection left the run in " + repr(document["state"])
    )
    partition = os.path.join(settled["run"], "refactor", "refactor-selection.json")
    assert json.load(open(partition, encoding="utf-8")) == stage["selection"], (
        "T281: the refactor directory holds " + open(partition, encoding="utf-8").read()
    )

    parked = committed_attempt(
        run, escalated_run(run, monkeypatch, base, "parked"), base, operation_id="C-3"
    )
    refactor_stage(run, parked, refactor_rows(), request_id="F-5")
    status, output, error = refactor_decide(
        run, parked, "refactor-response-uncertain.json", "1", "F-6"
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T281: the parked first pass carries " + repr(code_of(output))
    )
    status, output, error = refactor_decide(
        run, parked, "escalation-response-invalid.json", "2", "F-7"
    )
    assert code_of(output) == "MODEL_OUTPUT_INVALID", (
        "T281: the parked unreadable second pass carries " + repr(code_of(output))
    )
    status, output, error = analyst_refactor(
        run, parked, "refactor-analyst-unverified.json", "A-2"
    )
    assert status == 1, (
        "T281: the unverified analyst rows exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T281: the unverified analyst rows carry " + repr(code_of(output))
    )
    document = document_of(parked["run"])
    escalation = document["refactor"]["decision"]["escalation"]
    assert document["refactor"]["decision"]["closed"] is False, (
        "T281: the unverified row closed the selection: " + repr(document["refactor"]["decision"])
    )
    assert escalation["stage"] == "human", (
        "T281: the unverified row left the escalation at " + repr(escalation["stage"])
    )
    needs = escalation["needsHuman"]
    assert needs is not None, "T281: the parked selection recorded no human condition"
    assert needs["state"] == "NEEDS_HUMAN", (
        "T281: the human condition is " + repr(needs["state"])
    )
    assert needs["scope"] == "refactor", "T281: the human condition names " + repr(needs["scope"])
    assert needs["resumeCommand"] == "decision-human --scope refactor --approval FILE", (
        "T281: the resume command reads " + repr(needs["resumeCommand"])
    )
    assert needs["questions"] == ["RF-1"], (
        "T281: the parked selection names " + repr(needs["questions"])
    )
    approval = os.path.join(base, "refactor-approval.json")
    write_json(approval, {"requestId": needs["requestId"], "payloadSha256": needs["payloadSha256"]})
    status, output, error = human(run, parked, "refactor", approval, request_id="H-1")
    assert status == 0, (
        "T281: the human exit " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(parked["run"])
    assert document["refactor"]["decision"]["closed"] is True, (
        "T281: the human approval left the selection open: " + repr(document["refactor"]["decision"])
    )
    assert document["refactor"]["selection"] == {
        "selected": ["RF-1", "RF-2"],
        "not_selected": [],
    }, "T281: the human approval settled " + repr(document["refactor"]["selection"])


def test_the_second_selection_pass_is_refused_when_the_range_cannot_be_read(
    run, tmp_path, monkeypatch
):
    """atelier escalation T305: the second selection pass is refused when the range cannot be read"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    grows = committed_attempt(run, escalated_run(run, monkeypatch, base, "grows"), base)
    refactor_stage(run, grows, refactor_rows())
    status, output, error = refactor_decide(
        run, grows, "refactor-response-uncertain.json", "1", "F-3"
    )
    assert status == 1, (
        "T305: the uncertain first pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T305: the uncertain first pass carries " + repr(code_of(output))
    )
    before = document_of(grows["run"])
    spent = before["attempts"]["decision"]
    assert before["refactor"]["decision"]["escalation"]["stage"] == "pass-2", (
        "T305: the uncertain first pass left the escalation at "
        + repr(before["refactor"]["decision"]["escalation"]["stage"])
    )
    os.rename(os.path.join(grows["repo"], ".git"), os.path.join(grows["repo"], ".git-moved"))
    status, output, error = refactor_decide(
        run, grows, "refactor-response-uncertain.json", "2", "F-4"
    )
    assert status == 1, (
        "T305: the unreadable second pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "WORKSPACE_MISMATCH", (
        "T305: the unreadable second pass carries " + repr(code_of(output))
    )
    assert "git diff --name-only" in (reason_of(output) or ""), (
        "T305: the refusal reason reads " + repr(reason_of(output))
    )
    document = document_of(grows["run"])
    assert document["state"] == "refactor-open", (
        "T305: the refusal left the run in " + repr(document["state"])
    )
    assert document["refactor"]["decision"]["escalation"]["stage"] == "pass-2", (
        "T305: the refusal left the escalation at "
        + repr(document["refactor"]["decision"]["escalation"]["stage"])
    )
    assert document["attempts"]["decision"] == spent, (
        "T305: the refused second pass spent " + repr(document["attempts"])
    )


def answers_file(base, name, probabilities):
    """The response of the seat that scores the two votes of every question a pass asked."""
    path = os.path.join(base, name)
    write_json(
        path,
        {
            "answers": {
                question_id: {
                    "probabilities": {"allow": allow, "deny": deny},
                    "choice": "allow",
                    "confidence": 0.5,
                    "joint": 0.5,
                }
                for question_id, (allow, deny) in probabilities.items()
            }
        },
    )
    return path


def answer_file(base, name, question_id, allow, deny):
    """The response of the seat that scores the two votes of one question."""
    return answers_file(base, name, {question_id: (allow, deny)})


def test_a_discrepancy_leaves_the_batch_for_the_coordinator(run, tmp_path, monkeypatch):
    """atelier escalation T330: a split of the two passes leaves the question for the coordinator"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = escalated_run(run, monkeypatch, base, "discrepancy")
    open_commit(run, ctx)
    status, output, error = decide(
        run, ctx, answer_file(base, "first.json", "O-1", 0.60, 0.10), "1", "D-1"
    )
    assert status == 1, (
        "T330: the first pass under the threshold exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T330: the first pass under the threshold carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "pass-2", (
        "T330: the first pass left the escalation at " + repr(escalation_of(document)["stage"])
    )
    status, output, error = decide(
        run, ctx, answer_file(base, "second.json", "O-1", 0.30, 0.65), "2", "D-2"
    )
    assert status == 1, (
        "T330: the split second pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T330: the split second pass carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert escalation_of(document)["stage"] == "resolution", (
        "T330: the split left the escalation at " + repr(escalation_of(document)["stage"])
    )
    assert document["pendingOperation"]["intent"] is None, (
        "T330: the split recorded an execution intent"
    )
    assert document["state"] == "guarded", "T330: the split left the run in " + repr(document["state"])


def test_two_allows_below_the_threshold_close_the_batch_in_pass_two(run, tmp_path, monkeypatch):
    """atelier escalation T331: two allows under the threshold close the batch in the second pass"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    files = {"src/alpha.py": body("alpha"), "src/beta.py": body("beta")}
    ctx = open_run(run, monkeypatch, base, "two-allows", 4096, 200000, files=files, questions=("Q-1",))
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T331: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        answer_file(base, "first-allow.json", "Q-1", 0.60, 0.10),
        request_id="P-1",
    )
    assert status == 1, (
        "T331: the first allow under the threshold exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T331: the first allow under the threshold carries " + repr(code_of(output))
    )
    document = document_of(ctx["run"])
    assert document["planDecision"]["closed"] is False, (
        "T331: the first allow closed the batch: " + repr(document["planDecision"])
    )
    assert document["planDecision"]["labels"] == {}, (
        "T331: the first allow settled " + repr(document["planDecision"]["labels"])
    )
    assert document["planDecision"]["escalation"]["stage"] == "pass-2", (
        "T331: the first allow left the escalation at "
        + repr(document["planDecision"]["escalation"]["stage"])
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        answer_file(base, "second-allow.json", "Q-1", 0.58, 0.20),
        request_id="P-2",
    )
    assert status == 0, (
        "T331: the second allow under the threshold exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["planDecision"]["closed"] is True, (
        "T331: the two allows left the batch open: " + repr(document["planDecision"])
    )
    assert document["planDecision"]["labels"] == {"Q-1": "allow"}, (
        "T331: the two allows settled " + repr(document["planDecision"]["labels"])
    )


def test_every_scope_aggregates_its_passes_the_same_way(run, tmp_path, monkeypatch):
    """atelier escalation T332: every scope aggregates the votes of its two passes the same way"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)

    # The coverage question closes over two allows, both of them under the threshold.
    question = open_run(run, monkeypatch, base, "coverage-two-allows", 600, 200000, coverage=False)
    status, output, error = change(
        run,
        question["run"],
        "coverage-decide",
        "--pass",
        "1",
        "--response-file",
        answer_file(base, "coverage-first.json", "goal-coverage", 0.60, 0.10),
        request_id="C-1",
    )
    assert status == 1, (
        "T332: the coverage first allow exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T332: the coverage first allow carries " + repr(code_of(output))
    )
    coverage = document_of(question["run"])["coverageDecision"]
    assert coverage["status"] == "pending", (
        "T332: the coverage first allow closed it as " + repr(coverage["status"])
    )
    assert coverage["escalation"]["stage"] == "pass-2", (
        "T332: the coverage first allow left the escalation at "
        + repr(coverage["escalation"]["stage"])
    )
    status, output, error = change(
        run,
        question["run"],
        "coverage-decide",
        "--pass",
        "2",
        "--response-file",
        answer_file(base, "coverage-second.json", "goal-coverage", 0.58, 0.10),
        request_id="C-2",
    )
    assert status == 0, (
        "T332: the coverage second allow exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    coverage = document_of(question["run"])["coverageDecision"]
    assert coverage["status"] == "allowed", (
        "T332: the two coverage allows closed it as " + repr(coverage["status"])
    )

    # The operation question is owed to the coordinator when its two votes disagree.
    operation = escalated_run(run, monkeypatch, base, "operation-split")
    open_commit(run, operation)
    status, output, error = decide(
        run, operation, answer_file(base, "operation-first.json", "O-1", 0.60, 0.10), "1", "D-1"
    )
    assert status == 1, "T332: the operation first pass exited " + str(status) + ": " + repr(output)
    status, output, error = decide(
        run, operation, answer_file(base, "operation-second.json", "O-1", 0.10, 0.65), "2", "D-2"
    )
    assert status == 1, (
        "T332: the operation split pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T332: the operation split pass carries " + repr(code_of(output))
    )
    assert escalation_of(document_of(operation["run"]))["stage"] == "resolution", (
        "T332: the operation split left the escalation at "
        + repr(escalation_of(document_of(operation["run"]))["stage"])
    )

    # The selection of the refactor block is left pending by a split of its two votes.
    selection = committed_attempt(run, escalated_run(run, monkeypatch, base, "selection-split"), base)
    refactor_stage(run, selection, refactor_rows())
    split = {"RF-1": (0.60, 0.10), "RF-2": (0.10, 0.30)}
    status, output, error = refactor_decide(
        run, selection, answers_file(base, "selection-first.json", split), "1", "F-1"
    )
    assert status == 1, (
        "T332: the selection first pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T332: the selection first pass carries " + repr(code_of(output))
    )
    status, output, error = refactor_decide(
        run, selection, answers_file(base, "selection-second.json", split), "2", "F-2"
    )
    assert status == 1, (
        "T332: the selection split pass exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "DECISION_PENDING", (
        "T332: the selection split pass carries " + repr(code_of(output))
    )
    decision = document_of(selection["run"])["refactor"]["decision"]
    assert decision["closed"] is False, (
        "T332: the selection split closed the block: " + repr(decision)
    )
    assert decision["escalation"]["stage"] == "resolution", (
        "T332: the selection split left the escalation at " + repr(decision["escalation"]["stage"])
    )


def test_decision_resolve_settles_a_recorded_discrepancy(run, tmp_path, monkeypatch):
    """atelier escalation T333: the coordinator settles a recorded discrepancy and never calls the seat"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    files = {"src/alpha.py": body("alpha"), "src/beta.py": body("beta")}
    ctx = open_run(run, monkeypatch, base, "resolution", 4096, 200000, files=files, questions=("Q-1",))
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T333: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        fixture("escalation-plan-still-uncertain.json"),
        request_id="P-1",
    )
    assert status == 1, "T333: the first pass exited " + str(status) + ": " + repr(output)
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        answer_file(base, "second.json", "Q-1", 0.30, 0.65),
        request_id="P-2",
    )
    assert status == 1, "T333: the split pass exited " + str(status) + ": " + repr(output)
    document = document_of(ctx["run"])
    assert document["planDecision"]["escalation"]["stage"] == "resolution", (
        "T333: the split left the escalation at "
        + repr(document["planDecision"]["escalation"]["stage"])
    )
    spent = document["attempts"]["decision"]
    reason_path = os.path.join(base, "reason.txt")
    with open(reason_path, "w", encoding="utf-8") as handle:
        handle.write("the evidence of the pass settles the plan question on its own terms")

    # A scope that holds no discrepancy is refused before anything is sealed.
    status, output, error = change(
        run,
        ctx["run"],
        "decision-resolve",
        "--scope",
        "coverage",
        "--label",
        "allow",
        "--reason",
        reason_path,
        request_id="X-1",
    )
    assert status == 1, (
        "T333: the resolution without a discrepancy exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T333: the resolution without a discrepancy carries " + repr(code_of(output))
    )

    status, output, error = change(
        run,
        ctx["run"],
        "decision-resolve",
        "--scope",
        "plan",
        "--label",
        "allow",
        "--reason",
        reason_path,
        request_id="X-2",
    )
    assert status == 0, (
        "T333: the resolution exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    receipt = json.loads(output)
    decision = receipt["decision"]
    assert decision["label"] == "allow", "T333: the resolution sealed " + repr(decision)
    assert decision["reason"] == "the evidence of the pass settles the plan question on its own terms", (
        "T333: the resolution sealed " + repr(decision)
    )
    assert decision["votes"] == {
        "Q-1": [
            {"label": "allow", "probability": 0.3},
            {"label": "deny", "probability": 0.65},
        ]
    }, "T333: the resolution sealed " + repr(decision)
    document = document_of(ctx["run"])
    assert document["planDecision"]["closed"] is True, (
        "T333: the resolution left the batch open: " + repr(document["planDecision"])
    )
    assert document["planDecision"]["labels"] == {"Q-1": "allow"}, (
        "T333: the resolution settled " + repr(document["planDecision"]["labels"])
    )
    assert document["attempts"]["decision"] == spent, (
        "T333: the resolution called the seat, the run counted "
        + repr(document["attempts"]["decision"])
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        answer_file(base, "second.json", "Q-1", 0.30, 0.65),
        request_id="P-3",
    )
    assert status == 1, (
        "T333: the pass after the resolution exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T333: the pass after the resolution carries " + repr(code_of(output))
    )


def test_a_vote_over_the_threshold_closes_the_batch_in_pass_one(run, tmp_path, monkeypatch):
    """atelier escalation T334: a vote that reaches the threshold closes the batch in the first pass"""
    escalation_environment(monkeypatch)
    base = str(tmp_path)
    files = {"src/alpha.py": body("alpha"), "src/beta.py": body("beta")}
    ctx = open_run(run, monkeypatch, base, "closing-vote", 4096, 200000, files=files, questions=("Q-1",))
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T334: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "1",
        "--response-file",
        answer_file(base, "closing.json", "Q-1", 0.95, 0.03),
        request_id="P-1",
    )
    assert status == 0, (
        "T334: the closing first pass exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["planDecision"]["closed"] is True, (
        "T334: the closing vote left the batch open: " + repr(document["planDecision"])
    )
    assert document["planDecision"]["labels"] == {"Q-1": "allow"}, (
        "T334: the closing vote settled " + repr(document["planDecision"]["labels"])
    )
    spent = document["attempts"]["decision"]
    status, output, error = change(
        run,
        ctx["run"],
        "plan-decide",
        "--pass",
        "2",
        "--response-file",
        answer_file(base, "closing.json", "Q-1", 0.95, 0.03),
        request_id="P-2",
    )
    assert status == 1, (
        "T334: the second pass after the closing vote exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T334: the second pass after the closing vote carries " + repr(code_of(output))
    )
    assert document_of(ctx["run"])["attempts"]["decision"] == spent, (
        "T334: the refused second pass called the seat"
    )
