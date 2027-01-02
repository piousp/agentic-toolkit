"""Cases for one offline run of pablo-atelier."""

import hashlib
import json
import os

import pytest
from atelier.helpers import FIXTURES, git, plan_declaring, staged_plan
from atelier.test_operation import (
    answer,
    code_of,
    commit,
    decide,
    open_run as operation_open_run,
    operation_environment,
    response_file,
    review_work,
    write_text,
)
from atelier.test_workflow import (
    baseline_of,
    call,
    change,
    coverage_of,
    derived_dispatch,
    document_of,
    goal_bytes,
    intent_step,
    plan_request,
    read_bytes,
    refactor_closed,
    staged_report,
    write_json,
)

pytestmark = pytest.mark.in_process


def open_run(run, base, check_argv=("python3", "-V"), allowed=("src",), area=("src",), run_id="run-offline"):
    """A repository on its run branch, its approved request and revision 1."""
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    write_text(os.path.join(repo, "notes.txt"), "the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = plan_declaring(read_bytes(str(FIXTURES / "plan.txt")), [tuple(allowed)])
    plan_sha256 = hashlib.sha256(plan).hexdigest()
    goal = goal_bytes(area, check_argv)
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    sealed = [intent_step(1, allowed)]
    manifest = plan_request(plan_sha256, hashlib.sha256(goal).hexdigest(), head, sealed, (), run_id)
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan)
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
    ctx = {
        "base": base,
        "repo": repo,
        "run": run_dir,
        "head": head,
        "planSha256": plan_sha256,
        "dispatch": derived_dispatch(read_bytes(plan_path)),
    }
    coverage_of(run, ctx, "CV-1")
    return ctx


def dispatched(run, ctx):
    """Open the approved step and seal its closed report, without any production change."""
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    staged_report(ctx, 1)


def write_step(ctx):
    """The file the approved step adds, inside its allowed path."""
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    write_text(os.path.join(ctx["repo"], "src", "example.py"), "def example():\n    return 1\n")


def write_outside(ctx):
    """A file the run never approved: it sits outside its allowed paths."""
    os.makedirs(os.path.join(ctx["repo"], "outside"), exist_ok=True)
    write_text(os.path.join(ctx["repo"], "outside", "data.txt"), "outside the approved paths\n")


def guard_attempt(run, ctx, request_id="G-1"):
    """Close the open attempt: seal its report, measure its guard over the paths it holds and commit it."""
    return change(run, ctx["run"], "step-close", request_id=request_id)


def review_clean(run, ctx, round_number=1):
    """Seal one review and record its fresh clean gate."""
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, "review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", review_work(ctx, round_number), request_id="V-2"
    )
    assert status == 0, "review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)


def walked_run(run, base, name="run", check_argv=("python3", "-V")):
    """A run that walked from its approved plan to the clean review of its commit."""
    ctx = open_run(run, base, check_argv=check_argv)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    dispatched(run, ctx)
    write_step(ctx)
    status, output, error = guard_attempt(run, ctx)
    assert status == 0, "the close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    review_clean(run, ctx)
    return ctx


def schema_step_line(number=1, seam="S9 run-schema", tests="T36", where="src"):
    """One line of an atelier-steps block, with the grammar's separators."""
    return (
        str(number)
        + ". Close the run request of the step \u2014 where: "
        + where
        + " \u2014 covers: R8"
        + " \u2014 depends on: none"
        + " \u2014 seam: "
        + seam
        + " \u2014 tests: "
        + tests
        + " \u2192 verify: python3 -m pytest tests/atelier/test_run.py -q"
    )


def schema_plan(line=None):
    """The bytes of a plan document that declares one step line in its atelier-steps block."""
    step = line or schema_step_line()
    tests = step.split(" \u2014 tests: ", 1)[1].split(" \u2014 ", 1)[0].split(" \u2192", 1)[0]
    rows = [
        "| " + test_id + " | S9 run-schema | a step names its test line | input -> expected | boundary | C |"
        for test_id in tests.split(",")
    ]
    parts = [
        "# Approved plan",
        "",
        "The step the run opens sits in the fenced block below.",
        "",
        "## PLAN",
        "",
        "## TECHNICAL",
        "",
        "### Chosen approach",
        "",
        "The run closes its request against the approved step.",
        "",
        "### Decisions",
        "",
        "- D1: the run schema keeps its closed keys.",
        "",
        "### Contracts (signatures only, no bodies)",
        "",
        "## Test plan (lines verbatim)",
        "",
        *rows,
        "",
        "```atelier-steps",
        step,
        "```",
        "",
    ]
    return "\n".join(parts).encode("utf-8")


def schema_init(run, base, version, steps, line=None, area=("src",)):
    """One init of a one-step plan and its run request, at the schema and the steps the case hands it."""
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    write_text(os.path.join(repo, "notes.txt"), "the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = schema_plan(line)
    goal = goal_bytes(area, ("python3", "-V"))
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    write_json(
        os.path.join(base, "request.json"),
        {
            "schemaVersion": version,
            "runId": "run-schema",
            "approvedPlan": {
                "sha256": hashlib.sha256(plan).hexdigest(),
                "goalSha256": hashlib.sha256(goal).hexdigest(),
            },
            "steps": steps,
            "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
            "planQuestions": [],
            "operations": [],
        },
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan)
    status, output, error = call(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        os.path.join(base, "request.json"),
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    return status, output, error, run_dir


def refusal_of(output):
    """The error document one refused init printed."""
    try:
        return json.loads(output)["error"]
    except (ValueError, KeyError, TypeError):
        return {"code": None, "detail": "no error document in " + repr(output)}


def completed_run(run, base, name="run"):
    """A run that walked to its verdict and closed on its branch."""
    ctx = walked_run(run, base, name)
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, "verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "complete", request_id="W-2")
    assert status == 0, "complete exited " + str(status) + ": " + repr(output) + " " + repr(error)
    return ctx


def test_a_full_offline_run_emits_every_receipt_and_a_deterministic_verified_verdict(run, tmp_path, monkeypatch):
    """atelier run T53: a full offline run emits every receipt and a deterministic verified verdict"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = walked_run(run, base, "first")
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", "T53: the walked run is " + repr(document["state"])
    assert "verdict" in document, "T53: the document dropped the verdict key"
    assert document["verdict"] is None, "T53: the open run carries the verdict " + repr(document["verdict"])
    requested = [receipt["requested"] for receipt in document["receipts"]]
    assert requested == [
        "init",
        "coverage-decide",
        "baseline",
        "implement-start",
        "implement-record",
        "guard",
        "commit",
        "refactor-open",
        "refactor-detect",
        "review-start",
        "review-record",
    ], "T53: the receipts are " + repr(requested)
    revisions = [receipt["revision"] for receipt in document["receipts"]]
    assert revisions == list(range(1, len(revisions) + 1)), "T53: the revisions are " + repr(revisions)
    approved = document["receipts"][0]
    assert (
        approved["requested"] == "init" and approved["code"] is None and approved["outcome"] == "advanced"
    ), "T53: the approved plan receipt is " + repr(approved)
    assert document["approvedPlanSha256"] == ctx["planSha256"], (
        "T53: the run bound the plan " + repr(document["approvedPlanSha256"])
    )
    executed = document["receipts"][6]
    assert executed["requested"] == "commit" and executed["code"] is None, (
        "T53: the commit receipt is " + repr(executed)
    )
    assert executed["decision"] is None and executed["operation"] is None, (
        "T53: the commit receipt carries " + repr(executed)
    )
    assert executed["guard"]["name"] == "commit" and executed["guard"]["status"] == "passed", (
        "T53: the commit guard is " + repr(executed["guard"])
    )
    assert executed["paths"] == ["src/example.py"], "T53: the committed paths are " + repr(executed["paths"])
    assert "/commit/repo" in git(ctx["repo"], "log", "-1", "--format=%s"), (
        "T53: the commit message is " + repr(git(ctx["repo"], "log", "-1", "--format=%s"))
    )
    gate = document["receipts"][10]["guard"]
    assert gate["name"] == "review-gate" and gate["status"] == "passed", (
        "T53: the review gate is " + repr(gate)
    )
    head = git(ctx["repo"], "rev-parse", "HEAD")

    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, "T53: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    verified = json.loads(output)
    assert verified["requested"] == "verify", "T53: the verification receipt is " + repr(verified["requested"])
    assert verified["outcome"] == "advanced" and verified["code"] is None, (
        "T53: the verification is " + repr(verified)
    )
    assert verified["decision"] is None, "T53: the final verification read a decision " + repr(
        verified["decision"]
    )
    assert verified["guard"]["status"] == "passed", "T53: the verification guard is " + repr(verified["guard"])
    entries = {entry["name"]: entry for entry in verified["guard"]["checks"]}
    assert "ticket-check" in entries, "T53: the verification guard names " + repr(entries)
    assert entries["ticket-check"]["status"] == "passed", (
        "T53: the fresh check is " + repr(entries["ticket-check"])
    )
    assert "python3 -V" in entries["ticket-check"]["detail"], (
        "T53: the fresh check reads " + repr(entries["ticket-check"]["detail"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "verified", "T53: the verification left " + repr(document["state"])
    assert document["verdict"] == "verified", "T53: the verification left the verdict " + repr(
        document["verdict"]
    )

    # The verdict is deterministic: a second run over the same fixture measures the same thing.
    twin = walked_run(run, os.path.join(base, "second"), "second")
    status, output, error = change(run, twin["run"], "verify", request_id="W-1")
    assert status == 0, "T53: the twin verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    repeated = json.loads(output)
    fields = ("outcome", "code", "guard", "reason")
    assert {key: repeated[key] for key in fields} == {key: verified[key] for key in fields}, (
        "T53: the twin verification is " + repr({key: repeated[key] for key in fields})
    )

    status, output, error = change(run, ctx["run"], "complete", request_id="W-2")
    assert status == 0, "T53: complete exited " + str(status) + ": " + repr(output) + " " + repr(error)
    closing = json.loads(output)
    assert closing["requested"] == "complete", "T53: the closing receipt is " + repr(closing["requested"])
    assert closing["outcome"] == "completed", "T53: the closing outcome is " + repr(closing["outcome"])
    assert closing["code"] is None, "T53: the closing carries " + repr(closing["code"])
    assert closing["revision"] == verified["revision"] + 1, "T53: the closing revision is " + repr(
        closing["revision"]
    )
    document = document_of(ctx["run"])
    assert document["state"] == "completed", "T53: the closed run is " + repr(document["state"])
    assert document["verdict"] == "verified", "T53: the closed run carries the verdict " + repr(
        document["verdict"]
    )
    assert git(ctx["repo"], "rev-parse", "--abbrev-ref", "HEAD") == "run-branch", (
        "T53: the run branch is " + repr(git(ctx["repo"], "rev-parse", "--abbrev-ref", "HEAD"))
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == head, "T53: the closed run moved HEAD"
    assert document["repos"][0]["head"] == head, "T53: the registered head is " + repr(document["repos"][0]["head"])
    assert git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", (
        "T53: the run branch holds " + repr(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all"))
    )


def test_a_resumed_run_never_repeats_a_closed_implementation_or_a_closed_commit(run, tmp_path, monkeypatch):
    """atelier run T54: a resumed run never repeats a closed implementation or a closed commit"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = open_run(run, base)

    def sealed():
        """The observable a resume must leave untouched."""
        document = document_of(ctx["run"])
        return {
            "state": document["state"],
            "revision": document["revision"],
            "attempts": document["attempts"],
            "receipts": len(document["receipts"]),
            "reports": document["attempt"]["reportSha256s"] if document["attempt"] else None,
            "head": git(ctx["repo"], "rev-parse", "HEAD"),
            "bytes": read_bytes(os.path.join(ctx["run"], "run.json")),
        }

    def resumed(before, label):
        """Hold one resume to the observable the interruption left."""
        after = sealed()
        assert after["state"] == before["state"], label + ": the state moved to " + repr(after["state"])
        assert after["revision"] == before["revision"], label + ": the revision moved to " + repr(
            after["revision"]
        )
        assert after["attempts"] == before["attempts"], label + ": the counters moved to " + repr(
            after["attempts"]
        )
        assert after["receipts"] == before["receipts"], label + ": the receipts are now " + repr(
            after["receipts"]
        )
        assert after["reports"] == before["reports"], label + ": the sealed reports are now " + repr(
            after["reports"]
        )
        assert after["head"] == before["head"], label + ": HEAD moved to " + repr(after["head"])
        assert after["bytes"] == before["bytes"], label + ": the run document was written again"

    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T54: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    dispatched(run, ctx)

    # The first interruption: the step is opened and nothing after it was run.
    opened = sealed()
    assert opened["state"] == "implementation-open", "T54: the opened run is " + repr(
        opened["state"]
    )
    status, output, error = call(run, ctx["run"], "status")
    assert status == 0, "T54: status exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert "state=implementation-open" in output, "T54: status printed " + repr(output)
    status, output, error = call(run, ctx["run"], "status", "--json")
    assert status == 0, "T54: status --json exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert json.loads(output) == document_of(ctx["run"]), "T54: status --json printed another document"
    resumed(opened, "T54: the status read")
    status, output, error = call(
        run,
        ctx["run"],
        "implement-start",
        "--step",
        "1",
        "--request-id",
        "I-1",
        "--expected-revision",
        str(opened["revision"]),
    )
    assert status == 0, "T54: the opening replay exited " + str(status) + ": " + repr(output) + " " + repr(
        error
    )
    assert output.splitlines()[-1] == ctx["dispatch"], (
        "T54: the opening replay printed " + repr(output)
    )
    resumed(opened, "T54: the opening replay")

    # The run continues from where it stopped, and the second interruption follows the close.
    write_step(ctx)
    status, output, error = guard_attempt(run, ctx)
    assert status == 0, "T54: the close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    committed = sealed()
    assert committed["state"] == "guarded", "T54: the committed run is " + repr(committed["state"])
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T54: the run made " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits"
    )
    status, output, error = call(run, ctx["run"], "status", "--json")
    assert status == 0, "T54: the second status exited " + str(status) + ": " + repr(output) + " " + repr(
        error
    )
    assert json.loads(output)["state"] == "guarded", "T54: the second status is " + repr(
        json.loads(output)["state"]
    )
    resumed(committed, "T54: the second status read")
    status, output, error = call(
        run,
        ctx["run"],
        "step-close",
        "--request-id",
        "G-1",
        "--expected-revision",
        str(committed["revision"]),
    )
    assert status == 0, "T54: the replay of the close exited " + str(status) + ": " + repr(
        output
    ) + " " + repr(error)
    assert [row["requestId"] for row in json.loads(output)["receipts"]] == [
        "G-1",
        "G-1/guard",
        "G-1/commit/repo",
    ], "T54: the replay of the close printed " + repr(output)
    resumed(committed, "T54: the replay of the close")
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T54: the replays left " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits"
    )
    document = document_of(ctx["run"])
    assert [receipt["requested"] for receipt in document["receipts"]].count("implement-start") == 1, (
        "T54: the run sealed " + repr([receipt["requested"] for receipt in document["receipts"]])
    )
    assert document["attempts"]["implementation"] == 1, "T54: the implementation counter is " + repr(
        document["attempts"]["implementation"]
    )
    assert document["attempts"]["review"] == 0, "T54: the review counter is " + repr(
        document["attempts"]["review"]
    )

    # A third interruption: the run is closed, and the resume of the closure repeats nothing.
    review_clean(run, ctx)
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, "T54: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(run, ctx["run"], "complete", request_id="W-2")
    assert status == 0, "T54: complete exited " + str(status) + ": " + repr(output) + " " + repr(error)
    closed = sealed()
    assert closed["state"] == "completed", "T54: the closed run is " + repr(closed["state"])
    status, output, error = call(run, ctx["run"], "status", "--json")
    assert status == 0, "T54: the closing status exited " + str(status) + ": " + repr(output) + " " + repr(
        error
    )
    assert json.loads(output)["verdict"] == "verified", "T54: the closing status carries " + repr(
        json.loads(output)["verdict"]
    )
    resumed(closed, "T54: the closing status read")
    stored_closing = document_of(ctx["run"])["receipts"][-1]
    for command, request_id in (("complete", "W-2"), ("verify", "W-1")):
        status, output, error = call(
            run, ctx["run"], command, "--request-id", request_id, "--expected-revision", str(closed["revision"])
        )
        assert status == 0, "T54: the replay of " + command + " exited " + str(status) + ": " + repr(
            output
        ) + " " + repr(error)
        assert json.loads(output)["requestId"] == request_id, (
            "T54: the replay of " + command + " printed " + repr(output)
        )
        resumed(closed, "T54: the replay of " + command)
    assert (
        json.loads(
            call(
                run,
                ctx["run"],
                "complete",
                "--request-id",
                "W-2",
                "--expected-revision",
                str(closed["revision"]),
            )[1]
        )
        == stored_closing
    ), "T54: the replay of the closure printed another receipt"
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T54: the closure left " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits"
    )


def test_a_change_outside_the_approved_paths_never_reaches_a_successful_final_state(run, tmp_path, monkeypatch):
    """atelier run T55: a change outside the approved paths never reaches a successful final state"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = open_run(run, base)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T55: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    dispatched(run, ctx)
    write_step(ctx)
    write_outside(ctx)
    outside = os.path.join(ctx["repo"], "outside", "data.txt")

    # The attempt carries a path the run never approved: the guard names it and nothing is committed.
    status, output, error = guard_attempt(run, ctx)
    assert status == 1, "T55: the guard over the offender exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DIFF_OUTSIDE_PATHS", "T55: the offender carries " + repr(code_of(output))
    rejected = json.loads(output)["receipts"][-1]
    assert rejected["paths"] == ["outside/data.txt"], "T55: the offender paths are " + repr(rejected["paths"])
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", "T55: the refused guard left " + repr(
        document["state"]
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T55: the refused guard committed anyway"
    assert document["attempts"]["review"] == 0, "T55: the refused guard reviewed " + repr(
        document["attempts"]["review"]
    )

    # The offender goes and the attempt passes its guards, so the close commits it once.
    os.remove(outside)
    status, output, error = guard_attempt(run, ctx, "G-2")
    assert status == 0, "T55: the clean close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    committed = git(ctx["repo"], "rev-parse", "HEAD")
    assert committed != ctx["head"], "T55: the close left HEAD at " + committed
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T55: the run left " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits"
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T55: the committed attempt left " + repr(document["state"])
    assert document["attempt"]["commitReceipt"] == "G-2/commit/repo", (
        "T55: the commit registered " + repr(document["attempt"]["commitReceipt"])
    )

    # The offender comes back: the close never takes a tree the guard did not seal.
    write_outside(ctx)
    status, output, error = change(run, ctx["run"], "step-close", request_id="C-1")
    assert status == 1, "T55: the close over the offender exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", "T55: the close over the offender carries " + repr(
        code_of(output)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T55: the refused commit left " + repr(document["state"])
    assert document["attempt"]["commitReceipt"] == "G-2/commit/repo", (
        "T55: the refused commit registered " + repr(document["attempt"]["commitReceipt"])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == committed, (
        "T55: the refused commit ran anyway"
    )
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T55: the refused commit left "
        + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD"))
        + " commits"
    )
    os.remove(outside)
    review_clean(run, ctx)

    # A path the run never approved reaches the committed range: the verification refuses it.
    write_outside(ctx)
    commit(ctx["repo"], "a path the run never measured")
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 1, "T55: the verification over the stray commit exited " + str(status) + ": " + repr(
        output
    )
    assert code_of(output) == "DIFF_OUTSIDE_PATHS", "T55: the stray commit carries " + repr(code_of(output))
    assert json.loads(output)["paths"] == ["outside/data.txt"], "T55: the verification names " + repr(
        json.loads(output)["paths"]
    )
    document = document_of(ctx["run"])
    assert document["state"] == "review-clean", "T55: the refused verification left " + repr(document["state"])
    assert document["verdict"] is None, "T55: the refused verification left the verdict " + repr(
        document["verdict"]
    )
    status, output, error = change(run, ctx["run"], "complete", request_id="W-2")
    assert status == 1, "T55: the close of an unverified run exited " + str(status) + ": " + repr(output)
    assert document_of(ctx["run"])["state"] == "review-clean", "T55: the refused close left " + repr(
        document_of(ctx["run"])["state"]
    )

    # The offender leaves and the valid run closes: no path outside the scope survives.
    git(ctx["repo"], "reset", "--hard", committed)
    assert git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", (
        "T55: the repository holds " + repr(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all"))
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-3")
    assert status == 0, "T55: the valid verification exited " + str(status) + ": " + repr(output) + " " + repr(
        error
    )
    verified = json.loads(output)
    assert verified["paths"] == ["src/example.py"], "T55: the verified paths are " + repr(verified["paths"])
    status, output, error = change(run, ctx["run"], "complete", request_id="W-4")
    assert status == 0, "T55: the valid close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(ctx["run"])
    assert document["state"] == "completed", "T55: the valid run closed in " + repr(document["state"])
    assert document["verdict"] == "verified", "T55: the valid run carries the verdict " + repr(
        document["verdict"]
    )
    assert git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", (
        "T55: the closed run holds " + repr(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all"))
    )
    changed = git(ctx["repo"], "diff", "--name-only", ctx["head"] + "..HEAD").split("\n")
    assert changed == ["src/example.py"], "T55: the closed range names " + repr(changed)
    assert not any(path.startswith("outside/") for path in changed), "T55: the closed range holds " + repr(
        changed
    )


def test_a_terminal_run_refuses_every_later_mutation_with_run_completed(run, tmp_path, monkeypatch):
    """atelier run T56: a terminal run refuses every later mutation with RUN_COMPLETED"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    ctx = completed_run(run, base, "closed")
    document = document_of(ctx["run"])
    assert document["state"] == "completed", "T56: the closed run is " + repr(document["state"])
    assert document["verdict"] == "verified", "T56: the closed run carries the verdict " + repr(
        document["verdict"]
    )
    head = git(ctx["repo"], "rev-parse", "HEAD")

    # Every mutation after the successful closure is refused, and it still leaves its receipt.
    for command, arguments, request_id, receipt_id in (
        ("step-close", (), "T-1", "T-1/guard"),
        ("verify", (), "T-2", "T-2"),
        ("complete", (), "T-3", "T-3"),
        ("implement-start", ("--step", "1"), "T-4", "T-4"),
    ):
        before = document_of(ctx["run"])
        status, output, error = change(run, ctx["run"], command, *arguments, request_id=request_id)
        assert status == 1, "T56: " + command + " after the closure exited " + str(status) + ": " + repr(
            output
        )
        printed = json.loads(output)
        receipt = printed["receipts"][-1] if isinstance(printed.get("receipts"), list) else printed
        assert receipt["code"] == "RUN_COMPLETED", "T56: " + command + " after the closure carries " + repr(
            receipt["code"]
        )
        assert receipt["outcome"] == "rejected", "T56: " + command + " after the closure is " + repr(
            receipt["outcome"]
        )
        assert receipt["requestId"] == receipt_id, "T56: the receipt names " + repr(receipt["requestId"])
        after = document_of(ctx["run"])
        assert after["state"] == "completed", "T56: " + command + " left the run in " + repr(after["state"])
        assert after["verdict"] == "verified", "T56: " + command + " left the verdict " + repr(
            after["verdict"]
        )
        assert after["revision"] == before["revision"] + 1, "T56: " + command + " left revision " + repr(
            after["revision"]
        )
        assert receipt["revision"] == before["revision"] + 1, "T56: the receipt of " + command + " is " + repr(
            receipt["revision"]
        )
        assert len(after["receipts"]) == len(before["receipts"]) + 1, "T56: " + command + " left " + repr(
            len(after["receipts"])
        ) + " receipts"
        assert git(ctx["repo"], "rev-parse", "HEAD") == head, "T56: " + command + " moved HEAD"
        assert git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", (
            "T56: " + command + " left " + repr(git(ctx["repo"], "status", "--untracked-files=all"))
        )

    # A run that closed in failure refuses the same mutations, with its own verdict untouched.
    removal = {"kind": "delete", "operationId": "O-1", "repo": "repo", "paths": ["notes.txt"]}
    failed = operation_open_run(
        run,
        os.path.join(base, "failed"),
        allowed=("src", "notes.txt"),
        operations=(removal,),
    )
    status, output, error = baseline_of(run, failed)
    assert status == 0, "T56: the failed fixture baseline exited " + str(status) + ": " + repr(output)
    path = os.path.join(failed["base"], "delete.json")
    write_json(path, removal)
    status, output, error = change(
        run, failed["run"], "operation-open", "--operation", path, request_id="O-1"
    )
    assert status == 0, "T56: the failed fixture open exited " + str(status) + ": " + repr(output) + " " + repr(
        error
    )
    denial = response_file(
        failed["base"],
        "deny.json",
        {"O-1": answer(("allow", 0.05), ("deny", 0.9), ("uncertain", 0.05))},
    )
    status, output, error = decide(run, failed, "O-1", denial, request_id="O-2")
    assert status == 1, "T56: the denial exited " + str(status) + ": " + repr(output) + " " + repr(error)
    document = document_of(failed["run"])
    assert document["state"] == "failed", "T56: the denial left " + repr(document["state"])
    assert document["verdict"] == "failed", "T56: the denial left the verdict " + repr(document["verdict"])
    for command, request_id in (("verify", "T-5"), ("complete", "T-6")):
        before = document_of(failed["run"])
        status, output, error = change(run, failed["run"], command, request_id=request_id)
        assert status == 1, "T56: " + command + " after the failure exited " + str(status) + ": " + repr(
            output
        )
        receipt = json.loads(output)
        assert receipt["code"] == "RUN_COMPLETED", "T56: " + command + " after the failure carries " + repr(
            receipt["code"]
        )
        after = document_of(failed["run"])
        assert after["state"] == "failed", "T56: " + command + " left the failed run in " + repr(after["state"])
        assert after["verdict"] == "failed", "T56: " + command + " left the failed verdict " + repr(
            after["verdict"]
        )
        assert after["revision"] == before["revision"] + 1, "T56: " + command + " left revision " + repr(
            after["revision"]
        )
        assert len(after["receipts"]) == len(before["receipts"]) + 1, "T56: " + command + " left " + repr(
            len(after["receipts"])
        ) + " receipts"
    assert git(failed["repo"], "rev-parse", "HEAD") == failed["head"], (
        "T56: the failed run committed after its denial"
    )


def test_a_schema_two_request_is_refused_and_a_schema_four_request_derives_its_steps(run, tmp_path):
    """atelier run T36: a schema-two request is refused and a schema-four request derives its steps"""
    declared = [{"repo": "repo", "allowedPaths": ["src"], "contextPaths": []}]

    # A manifest of the schema the run request carried before names its own steps.
    status, output, error, _ = schema_init(run, os.path.join(str(tmp_path), "two"), 2, declared)
    assert status == 2, (
        "T36: the schema-two request exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    refusal = refusal_of(output)
    assert refusal["code"] == "SCHEMA_UNSUPPORTED", "T36: the schema-two request refused with " + repr(refusal)
    assert "schemaVersion must be exactly 4" in refusal["detail"], (
        "T36: the schema-two refusal is " + repr(refusal["detail"])
    )

    # A manifest at schema three hands over the two path lists of every step and nothing else.
    status, output, error, run_dir = schema_init(run, os.path.join(str(tmp_path), "four"), 4, declared)
    assert status == 0, (
        "T36: the schema-four request exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    document = document_of(run_dir)
    assert document["schemaVersion"] == 4, "T36: the run document is at schema " + repr(
        document["schemaVersion"]
    )
    assert document["state"] == "initialized", "T36: the opened run is " + repr(document["state"])
    assert document["request"]["steps"] == declared, (
        "T36: the sealed request carries " + repr(document["request"]["steps"])
    )

    # The steps the run derives are the plan's own: a request that hands over another number of
    # path documents than the fenced block declares is refused.
    status, output, error, _ = schema_init(
        run, os.path.join(str(tmp_path), "count"), 4, declared + declared
    )
    assert status == 2, (
        "T36: the miscounted request exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    refusal = refusal_of(output)
    assert refusal["code"] == "TICKET_INVALID", "T36: the miscounted request refused with " + repr(refusal)
    assert refusal["detail"] == "the plan declares 1 steps and 2 path documents are handed over", (
        "T36: the miscounted refusal is " + repr(refusal["detail"])
    )


def test_a_manifest_that_transcribes_a_derived_field_is_refused(run, tmp_path):
    """atelier run T37: a manifest that transcribes a derived field is refused"""
    for label, field, value in (
        ("dispatch", "dispatch", "mode: tdd"),
        ("number", "number", 1),
        ("ticket", "ticket", {"allowedPaths": ["src"], "contextPaths": []}),
    ):
        steps = [{"repo": "repo", "allowedPaths": ["src"], "contextPaths": [], field: value}]
        status, output, error, run_dir = schema_init(run, os.path.join(str(tmp_path), label), 4, steps)
        assert status == 2, (
            "T37: the step carrying " + field + " exited " + str(status) + " printing " + repr(output)
        )
        refusal = refusal_of(output)
        assert refusal["code"] == "TICKET_INVALID", (
            "T37: the step carrying " + field + " refused with " + repr(refusal)
        )
        assert refusal["detail"] == "step 1 carries the unknown field: " + field, (
            "T37: the step carrying " + field + " reported " + repr(refusal["detail"])
        )
        assert not os.path.exists(os.path.join(run_dir, "run.json")), (
            "T37: the refused request of " + field + " sealed a run document"
        )


def test_the_declared_paths_of_the_plan_line_are_the_step_allowed_paths(run, tmp_path):
    """atelier run T7: the declared paths of the plan line are the step's allowedPaths"""
    base = os.path.join(str(tmp_path), "declared")
    line = schema_step_line(where="src/a.py, tests/test_a.py")
    steps = [
        {
            "repo": "repo",
            "allowedPaths": ["tests/test_a.py", "src/a.py/"],
            "contextPaths": [],
        }
    ]
    status, output, error, run_dir = schema_init(
        run, base, 4, steps, line=line, area=("src", "tests")
    )
    assert status == 0, (
        "T7: the manifest that declares the plan line's paths exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    ctx = {"base": base, "repo": os.path.join(base, "repo"), "run": run_dir}
    coverage_of(run, ctx, "CV-1")
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T7: the baseline exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    status, output, error = change(run, ctx["run"], "implement-start", "--step", "1", request_id="I-1")
    assert status == 0, (
        "T7: implement-start exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    ticket = document_of(run_dir)["attempt"]["steps"][0]["ticket"]
    assert ticket["allowedPaths"] == ["src/a.py", "tests/test_a.py"], (
        "T7: the sealed ticket allows " + repr(ticket["allowedPaths"])
    )


def test_an_init_accepts_a_plan_line_declaring_changelog_beside_its_source_path(run, tmp_path):
    """atelier run T548: a plan line declaring CHANGELOG.md beside its source path is accepted by init"""
    base = os.path.join(str(tmp_path), "changelog")
    line = schema_step_line(where="src/a.py, CHANGELOG.md")
    steps = [
        {
            "repo": "repo",
            "allowedPaths": ["src/a.py", "CHANGELOG.md"],
            "contextPaths": [],
        }
    ]
    status, output, error, run_dir = schema_init(
        run, base, 4, steps, line=line, area=("src", "CHANGELOG.md")
    )
    assert status == 0, (
        "T548: the manifest that declares the changelog path exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    assert os.path.exists(os.path.join(run_dir, "run.json")), (
        "T548: the accepted manifest sealed no run document"
    )


def test_a_manifest_that_names_a_path_the_plan_line_does_not_declare_is_refused(run, tmp_path):
    """atelier run T8: a manifest naming a path the plan line does not declare is refused"""
    base = os.path.join(str(tmp_path), "extra")
    line = schema_step_line(where="src/a.py, tests/test_a.py")
    steps = [
        {
            "repo": "repo",
            "allowedPaths": ["src/a.py", "tests/test_a.py", "CHANGELOG.md"],
            "contextPaths": [],
        }
    ]
    status, output, error, run_dir = schema_init(
        run, base, 4, steps, line=line, area=("src", "tests")
    )
    assert status == 2, (
        "T8: the manifest that adds a path exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    refusal = refusal_of(output)
    assert refusal["code"] == "TICKET_INVALID", (
        "T8: the manifest that adds a path refused with " + repr(refusal)
    )
    assert "step 1" in refusal["detail"] and "CHANGELOG.md" in refusal["detail"], (
        "T8: the manifest that adds a path reported " + repr(refusal["detail"])
    )
    assert not os.path.exists(os.path.join(run_dir, "run.json")), (
        "T8: the refused manifest sealed a run document"
    )


def test_a_manifest_that_drops_a_declared_path_is_refused(run, tmp_path):
    """atelier run T9: a manifest dropping a path the plan line declares is refused"""
    base = os.path.join(str(tmp_path), "short")
    line = schema_step_line(where="src/a.py, tests/test_a.py")
    steps = [{"repo": "repo", "allowedPaths": ["src/a.py"], "contextPaths": []}]
    status, output, error, run_dir = schema_init(
        run, base, 4, steps, line=line, area=("src", "tests")
    )
    assert status == 2, (
        "T9: the manifest that drops a path exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    refusal = refusal_of(output)
    assert refusal["code"] == "TICKET_INVALID", (
        "T9: the manifest that drops a path refused with " + repr(refusal)
    )
    assert "tests/test_a.py" in refusal["detail"], (
        "T9: the manifest that drops a path reported " + repr(refusal["detail"])
    )
    assert not os.path.exists(os.path.join(run_dir, "run.json")), (
        "T9: the refused manifest sealed a run document"
    )


def test_a_run_whose_goal_names_no_check_for_a_declared_repository_is_goal_invalid_before_any_artifact(
    run, tmp_path
):
    """atelier run T366: a goal that names no check for a declared repository is GOAL_INVALID before any artifact"""
    base = str(tmp_path)
    heads = {}
    for name in ("repo-a", "repo-b"):
        directory = os.path.join(base, name)
        os.makedirs(directory)
        git(directory, "init", "-q")
        git(directory, "config", "user.name", "atelier")
        git(directory, "config", "user.email", "atelier")
        git(directory, "checkout", "-q", "-b", "run-branch")
        write_text(os.path.join(directory, "notes.txt"), "the base of the run\n")
        git(directory, "add", "notes.txt")
        git(directory, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
        heads[name] = git(directory, "rev-parse", "HEAD")
    plan = schema_plan()
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "checks": {"repo-a": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000}},
        "successCriteria": [
            {"id": "SC-1", "observation": "every declared repository names a check of its own"}
        ],
    }
    goal = (
        "# Goal: one check per repository\n"
        "\n"
        "A run case admits its run against the goal this document declares.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, indent=2) + "\n```\n"
    ).encode("utf-8")
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    write_json(
        os.path.join(base, "request.json"),
        {
            "schemaVersion": 4,
            "runId": "run-two-repositories",
            "approvedPlan": {
                "sha256": hashlib.sha256(plan).hexdigest(),
                "goalSha256": hashlib.sha256(goal).hexdigest(),
            },
            "steps": [{"repo": "repo-a", "allowedPaths": ["src"], "contextPaths": []}],
            "workspaces": [
                {"repo": "repo-a", "branch": "run-branch", "baseCommit": heads["repo-a"]},
                {"repo": "repo-b", "branch": "run-branch", "baseCommit": heads["repo-b"]},
            ],
            "planQuestions": [],
            "operations": [],
        },
    )
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    plan_path = staged_plan(run_dir, plan)
    status, output, error = call(
        run,
        run_dir,
        "init",
        "--repo",
        os.path.join(base, "repo-a"),
        "--repo",
        os.path.join(base, "repo-b"),
        "--request",
        os.path.join(base, "request.json"),
        "--plan",
        plan_path,
        "--goal",
        goal_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    assert status == 2, "T366: the init exited " + str(status) + ": " + repr(output) + " " + repr(error)
    refusal = refusal_of(output)
    assert refusal["code"] == "GOAL_INVALID", "T366: the init refused with " + repr(refusal)
    assert "repo-b" in refusal["detail"], "T366: the refusal names " + repr(refusal["detail"])
    assert not os.path.exists(os.path.join(run_dir, "run.json")), (
        "T366: the refused init sealed a run document"
    )
