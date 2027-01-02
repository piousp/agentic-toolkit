"""Cases for the guarded operations of pablo-atelier."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pytest
from atelier.helpers import (
    FIXTURES,
    SCRIPTS,
    git,
    plan_declaring,
    script,
    stage_certificates,
    staged_plan,
)
from atelier import pr_body_helpers
from atelier.test_workflow import (
    committed_review_pair,
    open_repository_plan,
    refactor_closed,
    refuse_commit,
    staged_json,
    staged_repair_plan,
    staged_report,
)

pytestmark = pytest.mark.in_process

MACHINE = SCRIPTS / "atelier_machine.py"
machine = script("atelier_machine")
decision = script("atelier_decision")
kernel = script("atelier_kernel")


def operation_environment(monkeypatch):
    """The decision environment the nine cases drive the machine with."""
    for kind in ("PLAN", "COMMIT", "DELETE", "PUSH", "REBASE", "GLOBAL_INSTALL", "OPEN_PR"):
        monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_" + kind, "0.7")
    monkeypatch.setenv("ATELIER_DECISION_STATE_BYTES", "65536")
    monkeypatch.setenv("ATELIER_DECISION_STATE_BYTES_SECOND", "131072")
    for name in ("SYSTEMONE_BASE_URL", "SYSTEMONE_API_KEY", "SYSTEMONE_MODEL"):
        monkeypatch.delenv(name, raising=False)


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


def write_text(path, text):
    """Write one text file with the line endings a patch is compared under."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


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
        env={"PYTHONPATH": str(SCRIPTS)},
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


def commit(repo, message):
    """Commit everything the case wrote and return the new head."""
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def review_work(ctx, round_number=1, items="workflow-items-clean.json"):
    """The work dir one review round leaves, from the real diff and one items fixture."""
    head = git(ctx["repo"], "rev-parse", "HEAD")
    base = ctx["head"]
    slug = "repo-" + base + ".." + head
    work = os.path.join(ctx["run"], "review", slug + "-r" + str(round_number) + ".work")
    os.makedirs(work, exist_ok=True)
    patch = git_raw(
        ctx["repo"],
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-color",
        "--no-ext-diff",
        base + ".." + head,
    )
    write_text(os.path.join(work, "diff.patch"), patch)
    write_json(os.path.join(work, "items.json"), read_json(str(FIXTURES / items)))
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


def goal_bytes(area, check_argv, forbidden=(), final_check=None):
    """The bytes of the goal document an operation case admits its run against, with `final_check` as its declared final check."""
    block = {
        "areaScope": list(area),
        "forbiddenPaths": list(forbidden),
        "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
        "successCriteria": [
            {"id": "SC-1", "observation": "a guarded operation runs only after its guard and its vote"}
        ],
    }
    if final_check is not None:
        block["finalCheck"] = dict(final_check)
    return (
        "# Goal: the guarded operations of one plan\n"
        "\n"
        "An operation case admits its run against the goal this document declares.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    ).encode("utf-8")


def request_document(
    plan_sha256,
    head,
    check_argv,
    allowed,
    area,
    dispatch,
    seam,
    run_id,
    operations=(),
    context=(),
    goal=None,
    repository="repo",
):
    """The run request the operation cases seal: one approved plan bound to one goal, one step and one workspace."""
    if goal is None:
        goal = goal_bytes(area, check_argv)
    return {
        "schemaVersion": 4,
        "runId": run_id,
        "approvedPlan": {
            "sha256": plan_sha256,
            "goalSha256": hashlib.sha256(goal).hexdigest(),
        },
        "steps": [
            {
                "repo": repository,
                "allowedPaths": list(allowed),
                "contextPaths": list(context),
            }
        ],
        "workspaces": [{"repo": repository, "branch": "run-branch", "baseCommit": head}],
        "planQuestions": [],
        "operations": [dict(operation) for operation in operations],
    }


def open_run(
    run,
    base,
    check_argv=("python3", "-V"),
    allowed=("src",),
    area=("src",),
    operations=(),
    context=(),
    files=None,
    repository="repo",
    final_check=None,
):
    """A repository on its run branch, its approved request and revision 1."""
    repo = os.path.join(base, repository)
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    for name, content in (files or {}).items():
        target = os.path.join(repo, name)
        if os.path.dirname(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = plan_declaring(read_bytes(str(FIXTURES / "plan.txt")), [tuple(allowed)])
    goal = goal_bytes(
        tuple(dict.fromkeys(tuple(area) + tuple(allowed))), check_argv, final_check=final_check
    )
    goal_path = os.path.join(base, "goal.md")
    with open(goal_path, "wb") as handle:
        handle.write(goal)
    manifest = request_document(
        hashlib.sha256(plan).hexdigest(),
        head,
        check_argv,
        allowed,
        area,
        "mode: tdd",
        "S7 guarded-operations",
        "run-operation",
        operations,
        context,
        goal,
        repository,
    )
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
    ctx = {"base": base, "repo": repo, "run": run_dir, "head": head, "request": manifest, "plan": plan_path}
    coverage_of(run, ctx)
    return ctx


def coverage_of(run, ctx):
    """Answer the coverage question of the run with the allow the seat signed, so execution may open."""
    status, output, error = change(
        run,
        ctx["run"],
        "coverage-decide",
        "--pass",
        "1",
        "--response-file",
        str(FIXTURES / "coverage-response-allow.json"),
        request_id="C-0",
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


def response_file(base, name, probabilities):
    """Write one saved decision response under the temporary directory of a case."""
    path = os.path.join(base, name)
    write_json(path, {"answers": probabilities})
    return path


def answer(*labels):
    """The probabilities of one answer, written here so the seat is not needed."""
    return {"probabilities": dict(labels), "choice": "uncertain", "confidence": 0.5, "joint": 0.5}


def allowing(base, name="allow.json", operation_id="O-1"):
    """The response of a run whose seat allows one operation."""
    return response_file(
        base, name, {operation_id: answer(("allow", 0.95), ("deny", 0.03), ("uncertain", 0.02))}
    )


def guarded_run(
    run,
    base,
    check_argv=("python3", "-V"),
    allowed=("src",),
    operations=(),
    context=(),
    repository="repo",
    final_check=None,
):
    """A run whose attempt passed its guards, ready for the mandatory commit."""
    ctx = open_run(
        run,
        base,
        check_argv=check_argv,
        allowed=allowed,
        operations=operations,
        context=context,
        repository=repository,
        final_check=final_check,
    )
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, (
        "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    return ctx


def open_commit(run, ctx, request_id="O-1"):
    """Open the mandatory commit of a guarded run."""
    return change(run, ctx["run"], "operation-open", "--kind", "commit", request_id=request_id)


def commit_now(run, ctx, request_id="C-1"):
    """Close the open attempt: seal its report, measure its guard and commit it, without asking any model."""
    return change(run, ctx["run"], "step-close", request_id=request_id)


def decide(run, ctx, operation_id, path, pass_number="1", request_id="O-2"):
    """Decide one pending operation from a saved response."""
    return change(
        run,
        ctx["run"],
        "operation-decide",
        "--pass",
        pass_number,
        "--response-file",
        path,
        request_id=request_id,
    )


def execute(run, ctx, request_id="O-3"):
    """Execute the operation the seat allowed."""
    return change(run, ctx["run"], "operation-execute", request_id=request_id)


def bare_remote(base, name="remote.git"):
    """A bare repository the run pushes to, under the temporary directory of the case."""
    path = os.path.join(base, name)
    subprocess.run(
        ("git", "init", "--bare", "-q", path), check=True, capture_output=True, text=True
    )
    return path


def verified_run(
    run,
    base,
    name,
    operations,
    remote=None,
    check_argv=("python3", "-V"),
    repository="repo",
    final_check=None,
):
    """A run the machine walked to a sealed clean review and closed verified, ready to publish."""
    ctx = guarded_run(
        run,
        os.path.join(base, name),
        operations=operations,
        check_argv=check_argv,
        repository=repository,
        final_check=final_check,
    )
    if remote is not None:
        git(ctx["repo"], "remote", "add", "origin", remote)
    status, output, error = commit_now(run, ctx, request_id="C-1")
    assert status == 0, (
        "the verified fixture could not commit: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "the verified fixture could not open its review: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", review_work(ctx), request_id="V-2"
    )
    assert status == 0, (
        "the verified fixture could not record its review: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, (
        "the verified fixture could not verify: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "verified", "the verified fixture is " + repr(document["state"])
    ctx["verifiedHead"] = document["repos"][0]["head"]
    return ctx


def open_document_operation(run, ctx, document, name, request_id="O-1"):
    """Open the operation one case writes as a document of its own."""
    path = os.path.join(ctx["base"], name)
    write_json(path, document)
    return change(run, ctx["run"], "operation-open", "--operation", path, request_id=request_id)


def gh_shim(base, monkeypatch):
    """A gh stand-in under the temporary directory: it records its argv and never reaches the net."""
    directory = os.path.join(base, "gh-bin")
    state = os.path.join(base, "gh-state")
    os.makedirs(directory, exist_ok=True)
    os.makedirs(state, exist_ok=True)
    body = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            "printf \"%s\\n\" \"$*\" >> \"$state/calls.log\"",
            "if [ \"$1 $2\" = \"pr list\" ]; then",
            "  shift 2",
            "  head=\"\"",
            "  while [ \"$#\" -gt 0 ]; do case \"$1\" in --head) head=\"$2\"; shift 2;; *) shift;; esac; done",
            "  if [ -e \"$state/pr-$head.json\" ]; then cat \"$state/pr-$head.json\"; else printf \"[]\\n\"; fi",
            "  exit 0",
            "fi",
            "if [ \"$1 $2\" = \"pr create\" ]; then",
            "  shift 2",
            "  head=\"\"",
            "  body=\"\"",
            "  while [ \"$#\" -gt 0 ]; do case \"$1\" in --head) head=\"$2\"; shift 2;; --body-file) body=\"$2\"; shift 2;; --base|--title) shift 2;; --draft) shift;; *) shift;; esac; done",
            "  if [ \"$body\" != \"\" ] && [ -e \"$body\" ]; then cp \"$body\" \"$state/published-body\"; fi",
            "  cat > \"$state/pr-$head.json\" <<JSON",
            "[{\"number\": 7, \"url\": \"https://example.invalid/repo/pull/7\", \"baseRefName\": \"main\"}]",
            "JSON",
            "  printf \"https://example.invalid/repo/pull/7\\n\"",
            "  exit 0",
            "fi",
            "printf \"the gh stand-in does not support: %s\\n\" \"$*\" >&2",
            "exit 2",
            "",
        ]
    )
    shim = os.path.join(directory, "gh")
    write_text(shim, body)
    os.chmod(shim, 0o755)
    monkeypatch.setenv("PATH", directory + os.pathsep + os.environ.get("PATH", ""))
    return state


def npm_shim(base, monkeypatch):
    """An npm stand-in under the temporary directory: it installs a marker and never reaches the net."""
    directory = os.path.join(base, "npm-bin")
    state = os.path.join(base, "npm-state")
    os.makedirs(directory, exist_ok=True)
    os.makedirs(state, exist_ok=True)
    body = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            "printf \"%s\\n\" \"$*\" >> \"$state/calls.log\"",
            "if [ \"$1\" = \"install\" ]; then",
            "  : > \"$state/installed\"",
            "  exit 0",
            "fi",
            "if [ \"$1\" = \"ls\" ]; then",
            "  if [ -e \"$state/installed\" ]; then exit 0; else exit 1; fi",
            "fi",
            "printf \"the npm stand-in does not support: %s\\n\" \"$*\" >&2",
            "exit 2",
            "",
        ]
    )
    shim = os.path.join(directory, "npm")
    write_text(shim, body)
    os.chmod(shim, 0o755)
    monkeypatch.setenv("PATH", directory + os.pathsep + os.environ.get("PATH", ""))
    return state


def published_run(run, base, name, operations, check_argv=("python3", "-V"), final_check=None):
    """A verified run whose approved push already published the run branch."""
    remote = bare_remote(base, name + ".git")
    ctx = verified_run(
        run, base, name, operations, remote=remote, check_argv=check_argv, final_check=final_check
    )
    git(ctx["repo"], "branch", "main", ctx["head"])
    status, output, error = open_document_operation(
        run, ctx, operations[0], name + "-push.json", request_id="O-P"
    )
    assert status == 0, (
        "the published fixture could not open its push: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = decide(
        run,
        ctx,
        "O-P",
        allowing(base, "allow-" + name + "-push.json", operation_id="O-P"),
        request_id="O-Q",
    )
    assert status == 0, (
        "the published fixture could not decide its push: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = execute(run, ctx, request_id="O-R2")
    assert status == 0, (
        "the published fixture could not push: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    return ctx


def published_operations(body_file="pr-body.md"):
    """The push and the open-pr operation of a published run, in the order the run executes them."""
    push = {"kind": "push", "operationId": "O-P", "repo": "repo", "remote": "origin"}
    pull = {
        "kind": "open-pr",
        "operationId": "O-1",
        "repo": "repo",
        "title": "the run",
        "bodyFile": body_file,
    }
    return push, pull


def code_of(output):
    """The failure code one machine receipt carries, or None for a receipt that has none."""
    try:
        printed = json.loads(output)
    except ValueError:
        return None
    if isinstance(printed, dict) and isinstance(printed.get("receipts"), list):
        printed = printed["receipts"][-1]
    return printed.get("code")


def reason_of(output):
    """The reason one machine receipt carries, or None for a receipt that has none."""
    try:
        printed = json.loads(output)
    except ValueError:
        return None
    if isinstance(printed, dict) and isinstance(printed.get("receipts"), list):
        printed = printed["receipts"][-1]
    return printed.get("reason")


def test_an_allowed_commit_moves_the_registered_head_exactly_once(run, tmp_path, monkeypatch):
    """atelier operation T38: the deterministic commit moves the registered head exactly once"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t38-")
    ctx = guarded_run(run, base)
    status, output, error = commit_now(run, ctx, request_id="C-1")
    assert status == 0, (
        "T38: commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["outcome"] == "advanced", "T38: the commit carries " + repr(receipt["outcome"])
    assert receipt["operation"] is None, "T38: the commit carries " + repr(receipt["operation"])
    assert receipt["paths"] == ["src/example.py"], "T38: the commit names " + repr(receipt["paths"])
    head = git(ctx["repo"], "rev-parse", "HEAD")
    assert head != ctx["head"], "T38: the commit left HEAD at " + head
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T38: the commit made more than one commit"
    )
    assert git(ctx["repo"], "rev-parse", "HEAD^") == ctx["head"], (
        "T38: the commit is not the child of the sealed base"
    )
    assert git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", (
        "T38: the tree is not clean"
    )
    assert "C-1" in git(ctx["repo"], "log", "-1", "--format=%B"), (
        "T38: the commit message does not carry the request id"
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T38: the commit left the run in " + repr(document["state"])
    assert document["repos"][0]["head"] == head, (
        "T38: the registered head is " + repr(document["repos"][0]["head"])
    )
    assert document["attempt"]["commitReceipt"] == "C-1/commit/repo", (
        "T38: the attempt registered " + repr(document["attempt"]["commitReceipt"])
    )
    assert document["attempt"]["commitHead"] == head, (
        "T38: the attempt sealed the head " + repr(document["attempt"]["commitHead"])
    )
    tree = document["attempt"]["tree"]
    assert tree["base"] == ctx["head"] and tree["head"] == head, (
        "T38: the sealed tree names " + repr(tree)
    )
    assert tree["paths"] == ["src/example.py"] and tree["clean"] is True, (
        "T38: the sealed tree names " + repr(tree)
    )
    assert document["pendingOperation"] is None, (
        "T38: the commit registered the operation " + repr(document["pendingOperation"])
    )
    sealed_bytes = read_bytes(os.path.join(ctx["run"], "run.json"))
    sealed_revision = str(document["revision"])

    status, output, error = call(
        run, ctx["run"], "step-close", "--request-id", "C-1", "--expected-revision", sealed_revision
    )
    assert status == 0, "T38: the replay exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert json.loads(output)["receipts"][-1] == receipt, "T38: the replay printed " + repr(output)
    assert read_bytes(os.path.join(ctx["run"], "run.json")) == sealed_bytes, (
        "T38: the replay changed the document"
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == head, "T38: the replay moved HEAD"
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T38: the replay made a second commit"
    )


def test_the_commit_never_runs_against_evidence_the_guard_did_not_seal(
    run, tmp_path, monkeypatch
):
    """atelier operation T39: the commit never runs against evidence the guard did not seal"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t39-")
    # The head moved outside the machine: nothing is committed on top of it.
    moved = guarded_run(run, os.path.join(base, "moved"))
    outside = commit(moved["repo"], "someone else moved the head")
    status, output, error = commit_now(run, moved, request_id="C-1")
    assert status == 1, (
        "T39: the commit over a moved head exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "WORKSPACE_MISMATCH", (
        "T39: the moved head carries " + repr(code_of(output))
    )
    assert git(moved["repo"], "rev-parse", "HEAD") == outside, (
        "T39: the machine committed over the moved head"
    )
    assert git(moved["repo"], "rev-list", "--count", moved["head"] + "..HEAD") == "1", (
        "T39: the machine made a commit of its own"
    )
    assert git(moved["repo"], "log", "-1", "--format=%s") == "someone else moved the head", (
        "T39: the head is not the outside commit"
    )
    document = document_of(moved["run"])
    assert document["state"] == "implementation-recorded", (
        "T39: the refused close left " + repr(document["state"])
    )
    assert document["attempt"]["commitReceipt"] is None, (
        "T39: the refused commit recorded " + repr(document["attempt"]["commitReceipt"])
    )

    # A file the guard never measured turns the approved check red: the commit never runs.
    red = guarded_run(
        run,
        os.path.join(base, "red"),
        check_argv=(
            "python3",
            "-c",
            'import os, sys; sys.exit(1 if os.path.exists("src/red.txt") else 0)',
        ),
    )
    with open(os.path.join(red["repo"], "src", "red.txt"), "w", encoding="utf-8") as handle:
        handle.write("the check now fails\n")
    status, output, error = commit_now(run, red, request_id="C-1")
    assert status == 1, (
        "T39: the commit over the unsealed file exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "CHECK_FAILED", (
        "T39: the unsealed file carries " + repr(code_of(output))
    )
    assert git(red["repo"], "rev-parse", "HEAD") == red["head"], (
        "T39: the machine committed an unsealed file"
    )
    assert document_of(red["run"])["attempt"]["commitReceipt"] is None, (
        "T39: the unsealed file was recorded as committed"
    )

    # The measured diff changed after the guard: the sealed evidence is not the evidence now.
    changed = guarded_run(
        run,
        os.path.join(base, "changed"),
        check_argv=(
            "python3",
            "-c",
            "import os\n"
            "if os.path.isdir('src'):\n"
            "    open('src/extra.py', 'a').write('# a line the guard never saw\\n')\n",
        ),
    )
    status, output, error = commit_now(run, changed, request_id="C-1")
    assert status == 1, (
        "T39: the commit over changed evidence exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "WORKSPACE_MISMATCH", (
        "T39: the changed evidence carries " + repr(code_of(output))
    )
    assert git(changed["repo"], "rev-parse", "HEAD") == changed["head"], (
        "T39: the machine committed changed evidence"
    )
    sealed_paths = list(
        next(
            row["paths"]
            for row in json.loads(output)["receipts"]
            if row["requested"] == "guard"
        )
    )
    document = document_of(changed["run"])
    assert document["attempt"]["tree"]["paths"] == sealed_paths, "T39: the sealed tree moved"
    assert document["attempt"]["commitReceipt"] is None, (
        "T39: the changed evidence recorded " + repr(document["attempt"]["commitReceipt"])
    )
    assert document["state"] == "guarded", (
        "T39: the changed evidence left " + repr(document["state"])
    )


def test_a_decisive_denial_stops_the_mandatory_operation_and_closes_in_failure(
    run, tmp_path, monkeypatch
):
    """atelier operation T40: a decisive denial stops the mandatory operation and closes in failure"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t40-")
    operation = {"kind": "delete", "operationId": "O-1", "repo": "repo", "paths": ["notes.txt"]}
    ctx = open_run(
        run,
        base,
        allowed=("src", "notes.txt"),
        operations=(operation,),
        files={"src/keep.py": "def keep():\n    return 1\n"},
    )
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T40: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    path = os.path.join(base, "delete.json")
    write_json(path, operation)
    status, output, error = change(
        run, ctx["run"], "operation-open", "--operation", path, request_id="O-1"
    )
    assert status == 0, (
        "T40: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    denial = response_file(
        base, "deny.json", {"O-1": answer(("allow", 0.05), ("deny", 0.9), ("uncertain", 0.05))}
    )
    status, output, error = decide(run, ctx, "O-1", denial)
    assert status == 1, "T40: the denial exited " + str(status) + ": " + repr(output)
    receipt = json.loads(output)
    assert receipt["code"] == "CONFIRMATION_DENIED", "T40: the denial carries " + repr(receipt["code"])
    assert receipt["outcome"] == "rejected", "T40: the denial outcome is " + repr(receipt["outcome"])
    assert receipt["decision"]["votes"]["O-1"]["label"] == "deny", (
        "T40: the denial vote is " + repr(receipt["decision"]["votes"])
    )
    assert receipt["operation"]["status"] == "denied", (
        "T40: the denial operation is " + repr(receipt["operation"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "failed", "T40: the denial left " + repr(document["state"])
    assert document["verdict"] == "failed", "T40: the denial left the verdict " + repr(document["verdict"])
    assert os.path.exists(os.path.join(ctx["repo"], "notes.txt")), (
        "T40: the denial removed the file anyway"
    )
    pending = document["pendingOperation"]
    assert len(pending["decisions"]) == 1, "T40: the denial recorded " + repr(pending["decisions"])
    assert pending["intent"] is None, "T40: the denial recorded an intent: " + repr(pending["intent"])
    assert pending["result"] is None, "T40: the denial recorded " + repr(pending["result"])
    sealed_revision = str(document["revision"])

    status, output, error = execute(run, ctx, request_id="O-4")
    assert status == 1, (
        "T40: the execute after the denial exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "RUN_COMPLETED", (
        "T40: the execute after the denial carries " + repr(code_of(output))
    )
    assert os.path.exists(os.path.join(ctx["repo"], "notes.txt")), (
        "T40: the execute after the denial removed the file"
    )
    document = document_of(ctx["run"])
    assert document["state"] == "failed" and document["verdict"] == "failed", (
        "T40: the terminal state moved"
    )
    assert document["revision"] == int(sealed_revision) + 1, (
        "T40: the refused execute left revision " + repr(document["revision"])
    )
    assert document["pendingOperation"]["result"] is None, (
        "T40: the refused execute recorded a result"
    )


def test_the_delete_guard_runs_before_the_model_and_removes_exactly_those_files(
    run, tmp_path, monkeypatch
):
    """atelier operation T41: the delete guard runs before the model and removes exactly those files"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t41-")

    def delete_fixture(name, paths, context=("ctx.txt",)):
        """A baselined run whose request approved one delete of exactly those paths."""
        operation = {"kind": "delete", "operationId": "O-1", "repo": "repo", "paths": list(paths)}
        ctx = open_run(
            run,
            os.path.join(base, name),
            allowed=("src", "notes.txt"),
            operations=(operation,),
            context=context,
            files={
                "outside/data.txt": "outside the scope\n",
                "ctx.txt": "the context of the step\n",
                "src/keep.py": "def keep():\n    return 1\n",
            },
        )
        status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
        assert status == 0, (
            "T41: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        return ctx, operation

    def open_delete(ctx, operation, name):
        path = os.path.join(ctx["base"], name)
        write_json(path, operation)
        return change(run, ctx["run"], "operation-open", "--operation", path, request_id="O-1")

    # A path outside the approved scope is refused before any answer is read.
    outside, outside_operation = delete_fixture("outside", ("outside/data.txt",))
    status, output, error = open_delete(outside, outside_operation, "outside.json")
    assert status == 1, "T41: the outside path exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DIFF_OUTSIDE_PATHS", (
        "T41: the outside path carries " + repr(code_of(output))
    )
    assert document_of(outside["run"])["pendingOperation"] is None, (
        "T41: the outside path opened an operation"
    )
    assert os.path.exists(os.path.join(outside["repo"], "outside", "data.txt")), (
        "T41: the outside path was removed by the refusal"
    )

    # A path the step declares as context is never a path the operation may remove.
    inside_context, context_operation = delete_fixture("context", ("ctx.txt",))
    status, output, error = open_delete(inside_context, context_operation, "context.json")
    assert status == 1, "T41: the context path exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DIFF_OUTSIDE_PATHS", (
        "T41: the context path carries " + repr(code_of(output))
    )
    assert document_of(inside_context["run"])["pendingOperation"] is None, (
        "T41: the context path opened an operation"
    )
    assert os.path.exists(os.path.join(inside_context["repo"], "ctx.txt")), (
        "T41: the context path was removed by the refusal"
    )

    # A file that is not clean in HEAD is refused, and the model is never asked.
    dirty, dirty_operation = delete_fixture("dirty", ("notes.txt",))
    with open(os.path.join(dirty["repo"], "notes.txt"), "a", encoding="utf-8") as handle:
        handle.write("a change the run did not register\n")
    status, output, error = open_delete(dirty, dirty_operation, "dirty.json")
    assert status == 1, "T41: the dirty file exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "WORKSPACE_MISMATCH", "T41: the dirty file carries " + repr(code_of(output))
    assert document_of(dirty["run"])["pendingOperation"] is None, (
        "T41: the dirty file opened an operation"
    )
    assert os.path.exists(os.path.join(dirty["repo"], "notes.txt")), (
        "T41: the dirty file was removed by the refusal"
    )

    # A clean allowed delete with an allow removes exactly the named files.
    valid, valid_operation = delete_fixture("valid", ("notes.txt",))
    status, output, error = open_delete(valid, valid_operation, "valid.json")
    assert status == 0, (
        "T41: the valid delete could not open: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    assert json.loads(output)["operation"]["kind"] == "delete", (
        "T41: the valid opening is " + repr(output)
    )
    status, output, error = decide(run, valid, "O-1", allowing(base, "allow-delete.json"))
    assert status == 0, (
        "T41: the valid delete could not decide: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, valid)
    assert status == 0, (
        "T41: the valid delete exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert not os.path.exists(os.path.join(valid["repo"], "notes.txt")), (
        "T41: the named file is still on disk"
    )
    assert os.path.exists(os.path.join(valid["repo"], "src", "keep.py")), (
        "T41: the delete removed a file nobody named"
    )
    assert os.path.exists(os.path.join(valid["repo"], "outside", "data.txt")), (
        "T41: the delete removed an outside file"
    )
    status_lines = git(valid["repo"], "status", "--porcelain", "--untracked-files=all").splitlines()
    assert "D  notes.txt" in status_lines, "T41: the index holds " + repr(status_lines)
    assert len(status_lines) == 1, "T41: the delete left " + repr(status_lines)
    document = document_of(valid["run"])
    assert document["state"] == "baselined", "T41: the delete left the run in " + repr(document["state"])
    assert document["pendingOperation"]["result"]["status"] == "executed", (
        "T41: the delete recorded " + repr(document["pendingOperation"]["result"])
    )
    assert document["pendingOperation"]["result"]["command"] == ["git", "rm", "--", "notes.txt"], (
        "T41: the delete ran " + repr(document["pendingOperation"]["result"]["command"])
    )


def test_the_push_accepts_only_the_registered_run_branch_and_an_unforced_refspec(
    run, tmp_path, monkeypatch
):
    """atelier operation T42: the push accepts only the registered run branch and an unforced refspec"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t42-")
    push = {"kind": "push", "operationId": "O-1", "repo": "repo", "remote": "origin"}

    # Another branch is not the branch the run registered.
    other = verified_run(run, base, "branch", (push,), remote=bare_remote(base, "branch.git"))
    git(other["repo"], "checkout", "-q", "-b", "another-branch")
    status, output, error = open_document_operation(run, other, push, "branch.json")
    assert status == 1, "T42: another branch exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "WORKSPACE_MISMATCH", (
        "T42: another branch carries " + repr(code_of(output))
    )

    # A forced push is not a form the contract holds.
    forced = verified_run(run, base, "force", (push,), remote=bare_remote(base, "force.git"))
    status, output, error = open_document_operation(
        run,
        forced,
        {"kind": "push", "operationId": "O-1", "repo": "repo", "remote": "origin", "force": True},
        "force.json",
    )
    assert status == 1, "T42: the forced push exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T42: the forced push carries " + repr(code_of(output))

    # A refspec of the caller is not a form the contract holds either.
    refspec = verified_run(run, base, "refspec", (push,), remote=bare_remote(base, "refspec.git"))
    status, output, error = open_document_operation(
        run,
        refspec,
        {"kind": "push", "operationId": "O-1", "repo": "repo", "remote": "origin", "refspec": "main:main"},
        "refspec.json",
    )
    assert status == 1, "T42: the refspec exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T42: the refspec carries " + repr(code_of(output))

    # Another remote is not the remote the run approved.
    elsewhere = {"kind": "push", "operationId": "O-1", "repo": "repo", "remote": "backup"}
    backup = verified_run(run, base, "remote", (elsewhere,), remote=bare_remote(base, "remote.git"))
    git(backup["repo"], "remote", "add", "backup", os.path.join(base, "remote.git"))
    status, output, error = open_document_operation(run, backup, elsewhere, "remote.json")
    assert status == 1, "T42: another remote exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T42: another remote carries " + repr(code_of(output))

    # The approved push publishes the run branch with exactly one refspec, and nothing else.
    valid = verified_run(run, base, "valid", (push,), remote=bare_remote(base, "valid.git"))
    status, output, error = open_document_operation(run, valid, push, "valid.json")
    assert status == 0, (
        "T42: the valid push could not open: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = decide(run, valid, "O-1", allowing(base, "allow-push.json"))
    assert status == 0, (
        "T42: the valid push could not decide: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, valid)
    assert status == 0, (
        "T42: the valid push exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    remote_head = git(os.path.join(base, "valid.git"), "rev-parse", "refs/heads/run-branch")
    assert remote_head == valid["verifiedHead"], "T42: the remote branch is at " + remote_head
    document = document_of(valid["run"])
    result = document["pendingOperation"]["result"]
    assert result["status"] == "executed", "T42: the push recorded " + repr(result)
    assert result["command"] == ["git", "push", "origin", "run-branch:run-branch"], (
        "T42: the push ran " + repr(result["command"])
    )
    assert result["probe"] == "present", "T42: the push post-state is " + repr(result)
    assert document["state"] == "verified", "T42: the push left the run in " + repr(document["state"])


def test_the_rebase_invalidates_the_review_without_resetting_its_repair_budget(
    run, tmp_path, monkeypatch
):
    """atelier operation T43: the rebase invalidates the review without resetting its repair budget"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t43-")

    def advance_base(ctx):
        """A base branch at the sealed base commit, advanced by one commit of its own."""
        git(ctx["repo"], "branch", "main", ctx["head"])
        git(ctx["repo"], "checkout", "-q", "main")
        with open(os.path.join(ctx["repo"], "main.txt"), "w", encoding="utf-8") as handle:
            handle.write("the base moved\n")
        git(ctx["repo"], "add", "-A")
        git(
            ctx["repo"],
            "-c",
            "user.name=atelier",
            "-c",
            "user.email=atelier",
            "commit",
            "-q",
            "-m",
            "advance the base",
        )
        tip = git(ctx["repo"], "rev-parse", "main")
        git(ctx["repo"], "checkout", "-q", "run-branch")
        return tip

    rebase = {"kind": "rebase", "operationId": "O-1", "repo": "repo", "baseRef": "main"}

    # Another base is not one the run approved.
    elsewhere = verified_run(run, base, "base", (rebase,))
    advance_base(elsewhere)
    status, output, error = open_document_operation(
        run, elsewhere, {"kind": "rebase", "operationId": "O-1", "repo": "repo", "baseRef": "side"}, "base.json"
    )
    assert status == 1, "T43: another base exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T43: another base carries " + repr(code_of(output))

    # An approved base the run branch does not come from is refused by the guard.
    unrelated = verified_run(
        run, base, "unrelated", ({"kind": "rebase", "operationId": "O-1", "repo": "repo", "baseRef": "side"},)
    )
    git(unrelated["repo"], "checkout", "-q", "--orphan", "side")
    with open(os.path.join(unrelated["repo"], "side.txt"), "w", encoding="utf-8") as handle:
        handle.write("a history of its own\n")
    git(unrelated["repo"], "add", "side.txt")
    git(
        unrelated["repo"],
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "side",
    )
    git(unrelated["repo"], "checkout", "-q", "run-branch")
    status, output, error = open_document_operation(
        run, unrelated, {"kind": "rebase", "operationId": "O-1", "repo": "repo", "baseRef": "side"}, "unrelated.json"
    )
    assert status == 1, "T43: the unrelated base exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "WORKSPACE_MISMATCH", (
        "T43: the unrelated base carries " + repr(code_of(output))
    )

    # Another branch is not the branch the run registered.
    other = verified_run(run, base, "branch", (rebase,))
    advance_base(other)
    git(other["repo"], "checkout", "-q", "-b", "another-branch")
    status, output, error = open_document_operation(run, other, rebase, "branch.json")
    assert status == 1, "T43: another branch exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "WORKSPACE_MISMATCH", (
        "T43: another branch carries " + repr(code_of(output))
    )

    # The approved rebase turns the verified run back to guarded and keeps its repair budget.
    valid = verified_run(run, base, "valid", (rebase,))
    tip = advance_base(valid)
    document = document_of(valid["run"])
    before = dict(document["attempts"])
    revision_before = document["revision"]
    status, output, error = open_document_operation(run, valid, rebase, "valid.json")
    assert status == 0, (
        "T43: the valid rebase could not open: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = decide(run, valid, "O-1", allowing(base, "allow-rebase.json"))
    assert status == 0, (
        "T43: the valid rebase could not decide: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, valid)
    assert status == 0, (
        "T43: the valid rebase exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    head = git(valid["repo"], "rev-parse", "HEAD")
    assert head != valid["verifiedHead"], "T43: the rebase did not move HEAD"
    assert git(valid["repo"], "rev-parse", "HEAD^") == tip, (
        "T43: the rebased head is not the child of the new base"
    )
    document = document_of(valid["run"])
    assert document["state"] == "guarded", "T43: the rebase left the run in " + repr(document["state"])
    assert document["review"] is None, "T43: the rebase kept the review " + repr(document["review"])
    assert document["verdict"] is None, "T43: the rebase kept the verdict " + repr(document["verdict"])
    assert document["attempts"]["repair"] == before["repair"], (
        "T43: the rebase reset the repair count to " + repr(document["attempts"])
    )
    assert {key: document["attempts"][key] for key in ("implementation", "repair", "review")} == {
        key: before[key] for key in ("implementation", "repair", "review")
    }, "T43: the rebase moved the counters to " + repr(document["attempts"])
    assert document["repos"][0]["head"] == head, (
        "T43: the registered head is " + repr(document["repos"][0]["head"])
    )
    assert document["revision"] == revision_before + 3, (
        "T43: the rebase left revision " + repr(document["revision"])
    )
    assert document["pendingOperation"]["result"]["command"] == ["git", "rebase", "main"], (
        "T43: the rebase ran " + repr(document["pendingOperation"]["result"]["command"])
    )


def test_the_pull_request_is_a_draft_of_the_registered_branch_against_the_registered_base(
    run, tmp_path, monkeypatch
):
    """atelier operation T44: the pull request is a draft of the registered branch against the registered base"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t44-")
    push, pull = published_operations()

    def place_body(ctx):
        status, output, error = call(run, ctx["run"], "pr-body")
        assert status == 0, (
            "T44: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )

    state = gh_shim(base, monkeypatch)

    # Not a single merge variant exists in the closed contract.
    assert "merge" not in machine.OPERATION_KINDS, (
        "T44: the contract carries " + repr(machine.OPERATION_KINDS)
    )
    assert sorted(machine.OPERATION_KINDS) == [
        "delete",
        "global-install",
        "open-pr",
        "push",
        "rebase",
    ], "T44: the kinds are " + repr(machine.OPERATION_KINDS)
    assert "commit" not in machine.OPERATION_KINDS, (
        "T44: the contract still carries the commit: " + repr(machine.OPERATION_KINDS)
    )
    refused_merge = machine.parse_operation({"kind": "merge", "operationId": "O-1", "ref": "main"})
    assert isinstance(refused_merge, machine.Failure), "T44: the contract parsed a merge"
    assert refused_merge.code == "TOOL_REFUSED", "T44: the merge carries " + repr(refused_merge.code)

    # A pull request that already exists for the branch is not opened twice.
    existing = published_run(run, base, "existing", (push, pull))
    place_body(existing)
    with open(os.path.join(state, "pr-run-branch.json"), "w", encoding="utf-8") as handle:
        handle.write(
            '[{"number": 3, "url": "https://example.invalid/repo/pull/3", "baseRefName": "main"}]\n'
        )
    status, output, error = open_document_operation(run, existing, pull, "existing.json")
    assert status == 1, (
        "T44: the existing pull request exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T44: the existing pull request carries " + repr(code_of(output)) + " " + repr(output)
    )
    os.remove(os.path.join(state, "pr-run-branch.json"))

    # A base of its own is not a form the contract holds.
    another_base = published_run(run, base, "another", (push, pull))
    status, output, error = open_document_operation(
        run,
        another_base,
        {
            "kind": "open-pr",
            "operationId": "O-1",
            "repo": "repo",
            "title": "the run",
            "bodyFile": "pr-body.md",
            "base": "develop",
        },
        "another.json",
    )
    assert status == 1, "T44: another base exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T44: another base carries " + repr(code_of(output))

    # A dirty tree, a red check and a run that is not verified are refused before the tool.
    dirty = published_run(run, base, "dirty", (push, pull))
    place_body(dirty)
    with open(os.path.join(dirty["repo"], "src", "dirty.txt"), "w", encoding="utf-8") as handle:
        handle.write("not committed\n")
    status, output, error = open_document_operation(run, dirty, pull, "dirty.json")
    assert status == 1, "T44: the dirty tree exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "WORKSPACE_MISMATCH", (
        "T44: the dirty tree carries " + repr(code_of(output))
    )
    os.remove(os.path.join(dirty["repo"], "src", "dirty.txt"))

    red = published_run(
        run,
        base,
        "red",
        (push, pull),
        check_argv=(
            "python3",
            "-c",
            'import subprocess, sys; sys.exit(subprocess.run(["git", "config", "--get", "atelier.red"]).returncode == 0)',
        ),
    )
    git(red["repo"], "config", "atelier.red", "1")
    place_body(red)
    status, output, error = open_document_operation(run, red, pull, "red.json")
    assert status == 1, "T44: the red check exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "CHECK_FAILED", (
        "T44: the red check carries " + repr(code_of(output)) + " " + repr(error)
    )

    guarded = guarded_run(run, os.path.join(base, "guarded"), operations=(pull,))
    status, output, error = open_document_operation(run, guarded, pull, "guarded.json")
    assert status == 1, "T44: the unverified run exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", (
        "T44: the unverified run carries " + repr(code_of(output))
    )

    # The verified run with its push registered opens one draft against the registered base.
    valid = published_run(run, base, "valid", (push, pull))
    place_body(valid)
    status, output, error = open_document_operation(run, valid, pull, "valid.json")
    assert status == 0, (
        "T44: the valid pull request could not open: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = decide(run, valid, "O-1", allowing(base, "allow-pr.json"))
    assert status == 0, (
        "T44: the valid pull request could not decide: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = execute(run, valid)
    assert status == 0, (
        "T44: the valid pull request exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    assert len(creates) == 1, "T44: the tool was called " + repr(creates)
    assert creates[0] == (
        "pr create --draft --head run-branch --base main --title the run --body-file "
        + os.path.join(valid["run"], "pr-body.md")
    ), "T44: the tool was called with " + repr(creates[0])
    document = document_of(valid["run"])
    result = document["pendingOperation"]["result"]
    assert result["status"] == "executed", "T44: the pull request recorded " + repr(result)
    assert result["pr"]["number"] == 7, "T44: the pull request recorded " + repr(result)
    assert result["pr"]["url"] == "https://example.invalid/repo/pull/7", (
        "T44: the pull request recorded " + repr(result)
    )
    assert result["pr"]["base"] == "main", "T44: the pull request recorded " + repr(result)
    assert document["state"] == "completed", (
        "T44: the pull request left the run in " + repr(document["state"])
    )
    assert document["verdict"] == "verified", (
        "T44: the pull request left the verdict " + repr(document["verdict"])
    )


def test_the_global_install_is_pinned_and_the_uninstall_never_reaches_the_model(
    run, tmp_path, monkeypatch
):
    """atelier operation T45: the global install is pinned and the uninstall never reaches the model"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t45-")

    def install_operation(argv, verify=None):
        return {
            "kind": "global-install",
            "operationId": "O-1",
            "argv": list(argv),
            "verifyArgv": list(verify or ("npm", "ls", "--global", "example-tool@1.2.3", "--depth=0")),
        }

    pinned = install_operation(("npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"))

    def initialized(name, operation):
        ctx = open_run(run, os.path.join(base, name), operations=(operation,))
        assert document_of(ctx["run"])["state"] == "initialized", "T45: the fixture is not initialized"
        return ctx

    def open_install(ctx, operation, name, request_id="O-1"):
        path = os.path.join(ctx["base"], name)
        write_json(path, operation)
        return change(run, ctx["run"], "operation-open", "--operation", path, request_id=request_id)

    state = npm_shim(base, monkeypatch)

    # An argument vector the run did not approve never reaches the tool or the model.
    denying = initialized("argv", pinned)
    status, output, error = open_install(
        denying,
        install_operation(("npm", "install", "--global", "other-tool@1.2.3", "--ignore-scripts")),
        "argv.json",
    )
    assert status == 1, "T45: the unapproved argv exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", (
        "T45: the unapproved argv carries " + repr(code_of(output)) + " " + repr(error)
    )

    # A range instead of an exact version is not a pinned install.
    floating = initialized(
        "floating", install_operation(("npm", "install", "--global", "example-tool@latest", "--ignore-scripts"))
    )
    status, output, error = open_install(
        floating,
        install_operation(("npm", "install", "--global", "example-tool@latest", "--ignore-scripts")),
        "floating.json",
    )
    assert status == 1, "T45: the floating version exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", (
        "T45: the floating version carries " + repr(code_of(output))
    )

    # Lifecycle scripts are not approved by this contract.
    scripts = initialized("scripts", install_operation(("npm", "install", "--global", "example-tool@1.2.3")))
    status, output, error = open_install(
        scripts, install_operation(("npm", "install", "--global", "example-tool@1.2.3")), "scripts.json"
    )
    assert status == 1, "T45: the lifecycle scripts exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", (
        "T45: the lifecycle scripts carry " + repr(code_of(output))
    )

    # A global uninstall is handled by a person and is refused before any model.
    removal = install_operation(("npm", "uninstall", "--global", "example-tool@1.2.3"))
    uninstall = initialized("uninstall", removal)
    status, output, error = open_install(uninstall, removal, "uninstall.json")
    assert status == 1, "T45: the uninstall exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T45: the uninstall carries " + repr(code_of(output))
    status, output, error = open_install(
        uninstall,
        {
            "kind": "global-uninstall",
            "operationId": "O-1",
            "argv": ["npm", "uninstall", "--global", "example-tool@1.2.3"],
        },
        "kind.json",
        request_id="O-2",
    )
    assert status == 1, "T45: the uninstall kind exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T45: the uninstall kind carries " + repr(code_of(output))
    for fixture in (denying, floating, scripts, uninstall):
        assert document_of(fixture["run"])["pendingOperation"] is None, "T45: a refusal opened an operation"
        assert document_of(fixture["run"])["state"] == "initialized", "T45: a refusal moved the run"
    calls = (
        read_bytes(os.path.join(state, "calls.log")).decode("utf-8")
        if os.path.exists(os.path.join(state, "calls.log"))
        else ""
    )
    assert calls == "", "T45: the tool ran for a refused install: " + repr(calls)

    # The approved pinned install runs once and its own probe turns green.
    valid = initialized("valid", pinned)
    status, output, error = open_install(valid, pinned, "valid.json")
    assert status == 0, (
        "T45: the pinned install could not open: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = decide(run, valid, "O-1", allowing(base, "allow-install.json"))
    assert status == 0, (
        "T45: the pinned install could not decide: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    status, output, error = execute(run, valid)
    assert status == 0, (
        "T45: the pinned install exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    installs = [line for line in calls if line.startswith("install")]
    assert len(installs) == 1, "T45: the tool installed " + repr(installs)
    assert installs[0] == "install --global example-tool@1.2.3 --ignore-scripts", (
        "T45: the tool ran " + repr(installs[0])
    )
    checks = [line for line in calls if line.startswith("ls")]
    assert len(checks) == 4, "T45: the verify probe ran " + repr(checks)
    assert all(line == "ls --global example-tool@1.2.3 --depth=0" for line in checks), (
        "T45: the verify probe ran " + repr(checks)
    )
    document = document_of(valid["run"])
    result = document["pendingOperation"]["result"]
    assert result["status"] == "executed", "T45: the install recorded " + repr(result)
    assert result["probe"] == "present", "T45: the install post-state is " + repr(result)
    assert result["command"] == ["npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"], (
        "T45: the install ran " + repr(result["command"])
    )
    assert document["state"] == "initialized", "T45: the install left the run in " + repr(document["state"])


def test_an_execution_intent_is_reconciled_without_repeating_its_effect(run, tmp_path, monkeypatch):
    """atelier operation T46: an execution intent is reconciled without repeating its effect"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t46-")
    # The push happened while the document still carried only the intent.
    push = {"kind": "push", "operationId": "O-1", "repo": "repo", "remote": "origin"}
    crashed_push = verified_run(
        run, os.path.join(base, "push"), "push", (push,), remote=bare_remote(base, "push.git")
    )
    status, output, error = open_document_operation(run, crashed_push, push, "push.json")
    assert status == 0, "T46: the push fixture could not open: " + repr(output) + " " + repr(error)
    status, output, error = decide(run, crashed_push, "O-1", allowing(base, "allow-push.json"))
    assert status == 0, "T46: the push fixture could not decide: " + repr(output) + " " + repr(error)
    git(crashed_push["repo"], "push", "origin", "run-branch:run-branch")
    status, output, error = execute(run, crashed_push, request_id="O-9")
    assert status == 0, (
        "T46: the push reconciliation exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(crashed_push["run"])
    result = document["pendingOperation"]["result"]
    assert result["status"] == "reconciled", "T46: the push result is " + repr(result)
    assert result["command"] == [], "T46: the reconciliation pushed again: " + repr(result["command"])
    assert result["probe"] == "present", "T46: the push post-state is " + repr(result)
    assert (
        git(os.path.join(base, "push.git"), "rev-parse", "refs/heads/run-branch")
        == crashed_push["verifiedHead"]
    ), "T46: the remote branch moved"

    # The delete happened while the document still carried only the intent.
    removal = {"kind": "delete", "operationId": "O-1", "repo": "repo", "paths": ["notes.txt"]}
    crashed_delete = open_run(
        run, os.path.join(base, "delete"), allowed=("src", "notes.txt"), operations=(removal,)
    )
    status, output, error = change(run, crashed_delete["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T46: the delete fixture could not baseline: " + repr(output) + " " + repr(error)
    )
    status, output, error = open_document_operation(run, crashed_delete, removal, "delete.json")
    assert status == 0, "T46: the delete fixture could not open: " + repr(output) + " " + repr(error)
    status, output, error = decide(run, crashed_delete, "O-1", allowing(base, "allow-delete.json"))
    assert status == 0, (
        "T46: the delete fixture could not decide: " + repr(output) + " " + repr(error)
    )
    git(crashed_delete["repo"], "rm", "--", "notes.txt")
    status, output, error = execute(run, crashed_delete, request_id="O-9")
    assert status == 0, (
        "T46: the delete reconciliation exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(crashed_delete["run"])
    result = document["pendingOperation"]["result"]
    assert result["status"] == "reconciled", "T46: the delete result is " + repr(result)
    assert result["command"] == [], "T46: the reconciliation removed again: " + repr(result["command"])
    assert not os.path.exists(os.path.join(crashed_delete["repo"], "notes.txt")), (
        "T46: the deleted file came back"
    )

    # A rebase whose post-state cannot be established stops for a person instead of repeating.
    rebase = {"kind": "rebase", "operationId": "O-1", "repo": "repo", "baseRef": "main"}
    crashed_rebase = verified_run(run, os.path.join(base, "rebase"), "rebase", (rebase,))
    git(crashed_rebase["repo"], "branch", "main", crashed_rebase["head"])
    git(crashed_rebase["repo"], "checkout", "-q", "main")
    with open(os.path.join(crashed_rebase["repo"], "main.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base moved\n")
    git(crashed_rebase["repo"], "add", "-A")
    git(
        crashed_rebase["repo"],
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "advance the base",
    )
    git(crashed_rebase["repo"], "checkout", "-q", "run-branch")
    status, output, error = open_document_operation(run, crashed_rebase, rebase, "rebase.json")
    assert status == 0, "T46: the rebase fixture could not open: " + repr(output) + " " + repr(error)
    status, output, error = decide(run, crashed_rebase, "O-1", allowing(base, "allow-rebase.json"))
    assert status == 0, (
        "T46: the rebase fixture could not decide: " + repr(output) + " " + repr(error)
    )
    git(crashed_rebase["repo"], "rebase", "main")
    rebased_head = git(crashed_rebase["repo"], "rev-parse", "HEAD")
    git(crashed_rebase["repo"], "checkout", "-q", "main")
    with open(os.path.join(crashed_rebase["repo"], "main-again.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base moved twice\n")
    git(crashed_rebase["repo"], "add", "-A")
    git(
        crashed_rebase["repo"],
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "advance the base again",
    )
    git(crashed_rebase["repo"], "checkout", "-q", "run-branch")
    status, output, error = execute(run, crashed_rebase, request_id="O-9")
    assert status == 1, "T46: the unknown rebase exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "HUMAN_APPROVAL_REQUIRED", (
        "T46: the unknown rebase carries " + repr(code_of(output))
    )
    assert git(crashed_rebase["repo"], "rev-parse", "HEAD") == rebased_head, (
        "T46: the unknown rebase ran again"
    )
    document = document_of(crashed_rebase["run"])
    assert document["pendingOperation"]["result"] is None, (
        "T46: the unknown rebase recorded " + repr(document["pendingOperation"]["result"])
    )
    assert document["state"] == "verified", (
        "T46: the unknown rebase left " + repr(document["state"])
    )


def test_the_open_pr_contract_refuses_a_body_file_that_names_a_run_store_file(
    run, tmp_path, monkeypatch
):
    """atelier operation T93: the open-pr contract refuses a body file that names a run store file"""
    operation_environment(monkeypatch)
    for name in (
        "run.json",
        "config.json",
        "./run.json",
        "run.lock",
        "RUN.JSON",
        "review/items.json",
        "review/round-2/items.json",
        "./review/items.json",
        "REVIEW/items.json",
        "review",
    ):
        refused = machine.parse_operation(
            {"kind": "open-pr", "operationId": "O-1", "repo": "repo", "title": "the run", "bodyFile": name}
        )
        assert isinstance(refused, machine.Failure), "T93: the contract parsed " + repr(name)
        assert refused.code == "TOOL_REFUSED", (
            "T93: " + repr(name) + " carries " + repr(refused.code)
        )
        assert name in refused.detail, (
            "T93: " + repr(name) + " detail is " + repr(refused.detail)
        )
    for name in (
        "pr-body.md",
        "run.json.md",
        "bodies/run.json",
        "reviews/body.md",
        "review.md",
        "body/review/items.json",
    ):
        accepted = machine.parse_operation(
            {"kind": "open-pr", "operationId": "O-1", "repo": "repo", "title": "the run", "bodyFile": name}
        )
        assert isinstance(accepted, machine.Pass), (
            "T93: the contract refused " + repr(name) + ": " + repr(accepted)
        )
        assert accepted.value.bodyFile == name, (
            "T93: the contract names " + repr(accepted.value.bodyFile)
        )

    base = str(tmp_path)
    push, pull = published_operations()
    gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "store-name", (push, pull))
    stored = dict(pull)
    stored["bodyFile"] = "run.json"
    status, output, error = open_document_operation(
        run, ctx, stored, "store.json", request_id="O-1"
    )
    assert status == 1, (
        "T93: the store body file exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "TOOL_REFUSED", (
        "T93: the store body file carries " + repr(code_of(output)) + " " + repr(output)
    )
    assert "run.json" in output, "T93: the refusal does not name the file: " + repr(output)
    stored = dict(pull)
    stored["bodyFile"] = "review/items.json"
    status, output, error = open_document_operation(
        run, ctx, stored, "review-store.json", request_id="O-2"
    )
    assert status == 1, (
        "T93: the review body file exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "TOOL_REFUSED", (
        "T93: the review body file carries " + repr(code_of(output)) + " " + repr(output)
    )
    assert "review/items.json" in output, (
        "T93: the refusal does not name the review file: " + repr(output)
    )


def test_the_open_pr_guard_reports_evidence_too_large_for_a_body_over_the_projection_limit(
    run, tmp_path, monkeypatch
):
    """atelier operation T95: the open-pr guard reports EVIDENCE_TOO_LARGE for a body over the projection limit"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "oversized", (push, pull))
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T95: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    write_text(os.path.join(ctx["run"], "pr-body.md"), "x" * 49153)
    status, output, error = open_document_operation(run, ctx, pull, "pull.json", request_id="O-1")
    assert status == 1, (
        "T95: the oversized body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "EVIDENCE_TOO_LARGE", (
        "T95: the oversized body carries " + repr(code_of(output)) + " " + repr(output)
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert checks["body"]["status"] == "failed", (
        "T95: the body check is " + repr(checks.get("body"))
    )
    detail = checks["body"]["detail"]
    assert detail.startswith("EVIDENCE_TOO_LARGE: "), (
        "T95: the body check says " + repr(detail)
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    assert [line for line in calls if line.startswith("pr create")] == [], (
        "T95: the tool created " + repr(calls)
    )


def test_the_open_pr_contract_refuses_a_body_file_under_a_run_store_path_and_the_run_directory_itself(
    run, tmp_path, monkeypatch
):
    """atelier operation T97: the open-pr contract refuses a body file under a run store path and the run directory itself"""
    operation_environment(monkeypatch)
    for name in (
        "run.lock/x",
        "run.json/x",
        "config.json/x",
        "RUN.LOCK/x",
        ".",
        "bodies/",
        "bodies/.",
    ):
        refused = machine.parse_operation(
            {"kind": "open-pr", "operationId": "O-1", "repo": "repo", "title": "the run", "bodyFile": name}
        )
        assert isinstance(refused, machine.Failure), (
            "T97: the contract parsed " + repr(name)
        )
        assert refused.code == "TOOL_REFUSED", (
            "T97: " + repr(name) + " carries " + repr(refused.code)
        )
        assert name in refused.detail, "T97: " + repr(name) + " detail is " + repr(refused.detail)
    for name in ("run.lock.md", "bodies/run.lock", "x/run.json"):
        accepted = machine.parse_operation(
            {"kind": "open-pr", "operationId": "O-1", "repo": "repo", "title": "the run", "bodyFile": name}
        )
        assert isinstance(accepted, machine.Pass), (
            "T97: the contract refused " + repr(name) + ": " + repr(accepted)
        )
        assert accepted.value.bodyFile == name, (
            "T97: the contract names " + repr(accepted.value.bodyFile)
        )
    run_root = os.path.join(tempfile.gettempdir(), "atelier-open-pr-body")
    located = machine.open_pr_body_path(run_root, "bodies/pr-body.md")
    assert isinstance(located, machine.Pass), (
        "T97: the validator refused a body path: " + repr(located)
    )
    assert located.value == os.path.abspath(os.path.join(run_root, "bodies", "pr-body.md")), (
        "T97: the validator names " + repr(located.value)
    )

    base = str(tmp_path)
    push, pull = published_operations()
    gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "store-path", (push, pull))
    for name, ticket, request in (
        ("run.lock/x", "lock-path.json", "O-1"),
        ("run.json/x", "document-path.json", "O-2"),
        (".", "run-directory.json", "O-3"),
    ):
        stored = dict(pull)
        stored["bodyFile"] = name
        status, output, error = open_document_operation(
            run, ctx, stored, ticket, request_id=request
        )
        assert status == 1, (
            "T97: the store path body file "
            + repr(name)
            + " exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
        assert code_of(output) == "TOOL_REFUSED", (
            "T97: " + repr(name) + " carries " + repr(code_of(output)) + " " + repr(output)
        )
        assert name in output, (
            "T97: the refusal of " + repr(name) + " does not name it: " + repr(output)
        )
    assert not os.path.exists(os.path.join(ctx["run"], "run.lock")), (
        "T97: operation-open left a path at the run lock"
    )
    assert os.path.isfile(os.path.join(ctx["run"], "run.json")), (
        "T97: operation-open left no run document"
    )


def test_open_pr_body_path_refuses_a_run_store_name_and_an_escaping_name_with_tool_refused(
    monkeypatch,
):
    """atelier operation T99: open_pr_body_path refuses a run store name and an escaping name with TOOL_REFUSED"""
    operation_environment(monkeypatch)
    run_root = os.path.join(tempfile.gettempdir(), "atelier-open-pr-body-t99")
    refused = machine.open_pr_body_path(run_root, "run.lock/x")
    assert isinstance(refused, machine.Failure), (
        "T99: the validator admitted a run store name: " + repr(refused)
    )
    assert refused.code == "TOOL_REFUSED", "T99: the refusal carries " + repr(refused.code)
    assert "run.lock/x" in refused.detail, "T99: the refusal detail is " + repr(refused.detail)
    escaping = machine.open_pr_body_path(run_root, "../outside.md")
    assert isinstance(escaping, machine.Failure), (
        "T99: the validator admitted an escaping name: " + repr(escaping)
    )
    assert escaping.code == "TOOL_REFUSED", (
        "T99: the escaping refusal carries " + repr(escaping.code)
    )
    assert escaping.detail.startswith("stays inside the run directory:"), (
        "T99: the escaping refusal detail is " + repr(escaping.detail)
    )


def test_the_open_pr_guard_and_effect_refuse_a_body_file_under_a_run_store_path_with_tool_refused(
    tmp_path, monkeypatch
):
    """atelier operation T100: the open-pr guard and effect refuse a body file under a run store path with TOOL_REFUSED"""
    operation_environment(monkeypatch)

    class StubGit:
        """A git runner that answers the five reads the open-pr guard makes from one table."""

        def __init__(self, root, answers):
            self.root = root
            self.answers = answers
            self.calls = []

        def run(self, args):
            self.calls.append(tuple(args))
            return kernel.GitResult(status=0, stdout=self.answers.get(tuple(args), ""), stderr="")

    class RecordingRunner:
        """A command runner that records every request and lists no pull request."""

        def __init__(self, root):
            self.root = root
            self.requests = []

        def run(self, request):
            self.requests.append(request)
            if tuple(request.argv[:2]) == ("gh", "pr"):
                return kernel.CommandResult(kernel.Exit(0), "[]", "")
            return kernel.CommandResult(kernel.Exit(0), "", "")

    head = "1" * 40
    base = "2" * 40
    run_dir = os.path.join(str(tmp_path), "run")
    os.makedirs(run_dir)
    goal = goal_bytes(("src",), ("python3", "-V"))
    document = {
        "state": "verified",
        "repos": [{"name": "repo", "dir": run_dir, "branch": "run-branch", "head": head}],
        "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": base}],
        "approvedPlanText": plan_declaring(read_bytes(str(FIXTURES / "plan.txt")), [("src",)]).decode(
            "utf-8"
        ),
        "goalText": goal.decode("utf-8"),
        "receipts": [{"operation": {"operationId": "O-P", "kind": "push", "status": "executed"}}],
        "request": request_document(
            hashlib.sha256(
                plan_declaring(read_bytes(str(FIXTURES / "plan.txt")), [("src",)])
            ).hexdigest(),
            base,
            ("python3", "-V"),
            ("src",),
            ("src",),
            "mode: tdd",
            "S12 pr-body-contract",
            "run-operation",
            operations=(
                {"kind": "push", "operationId": "O-P", "repo": "repo", "remote": "origin"},
            ),
            goal=goal,
        ),
    }
    answers = {
        ("rev-parse", "--abbrev-ref", "HEAD"): "run-branch",
        ("rev-parse", "HEAD"): head,
        ("for-each-ref", "--format=%(refname:short)", "--points-at", base, "refs/heads"): "main",
        ("status", "--porcelain", "--untracked-files=all"): "",
        ("ls-remote", "origin", "refs/heads/run-branch"): head + "\trefs/heads/run-branch",
    }
    quote = chr(39)
    expected_detail = "TOOL_REFUSED: names a run store file: " + quote + "run.lock/x" + quote
    guard = machine.guard_open_pr(
        run_dir,
        document,
        machine.OpenPr("O-1", "repo", "the run", "run.lock/x"),
        StubGit(run_dir, answers),
        RecordingRunner(run_dir),
    )
    assert not guard.ok, "T100: the guard passed a body file under a run store path: " + repr(guard)
    assert [entry.name for entry in guard.checks] == ["body"], (
        "T100: the guard entries are " + repr([entry.name for entry in guard.checks])
    )
    assert guard.checks[0].status == "failed", "T100: the body entry is " + repr(guard.checks[0])
    assert guard.checks[0].detail == expected_detail, (
        "T100: the body entry detail is " + repr(guard.checks[0].detail)
    )
    assert guard.code == "TOOL_REFUSED", "T100: the guard carries " + repr(guard.code)
    assert guard.frozen == {}, "T100: the guard froze " + repr(guard.frozen)
    effect_runner = RecordingRunner(run_dir)
    refused = machine.effect_open_pr(
        run_dir,
        document,
        machine.OpenPr("O-1", "repo", "the run", "run.lock/x"),
        {"body": "the verified body\n", "baseRef": "main"},
        effect_runner,
    )
    assert isinstance(refused, machine.Failure), (
        "T100: the effect admitted a body file under a run store path: " + repr(refused)
    )
    assert refused.code == "TOOL_REFUSED", (
        "T100: the effect refusal carries " + repr(refused.code)
    )
    assert "run.lock/x" in refused.detail, (
        "T100: the effect refusal detail is " + repr(refused.detail)
    )
    assert effect_runner.requests == [], "T100: the effect asked for " + repr(effect_runner.requests)
    assert os.listdir(run_dir) == [], "T100: the effect left " + repr(os.listdir(run_dir))


def test_a_repaired_run_verifies_and_writes_the_body_of_its_delta_review(run, tmp_path, monkeypatch):
    """atelier operation T148: a repaired run verifies and writes the body of its delta review"""
    operation_environment(monkeypatch)
    base = str(tmp_path)

    def delta_work(ctx, round_number, items, base_head):
        """The work dir of a delta round: the diff of the sealed range and its items."""
        head = git(ctx["repo"], "rev-parse", "HEAD")
        slug = "repo-" + base_head + ".." + head
        work = os.path.join(ctx["run"], "review", slug + "-r" + str(round_number) + ".work")
        os.makedirs(work, exist_ok=True)
        patch = git_raw(
            ctx["repo"],
            "-c",
            "core.quotePath=false",
            "diff",
            "--no-color",
            "--no-ext-diff",
            base_head + ".." + head,
        )
        write_text(os.path.join(work, "diff.patch"), patch)
        write_json(os.path.join(work, "items.json"), items)
        write_json(
            os.path.join(work, "manifest.json"),
            {
                "schema": "pablo-code-review/manifest/v1",
                "target": {"kind": "range", "text": base_head + ".." + head, "repo": "repo"},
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

    def repair_document(ctx, resolved):
        """The repair manifest of the walk, on the run request of the operations prelude."""
        plan = read_bytes(str(FIXTURES / "workflow-repair-plan.md"))
        document = request_document(
            hashlib.sha256(plan).hexdigest(),
            git(ctx["repo"], "rev-parse", "HEAD"),
            ("python3", "-V"),
            ("src",),
            ("src",),
            "mode: tdd",
            "S7 guarded-operations",
            "run-operation",
        )
        document["resolvedFindings"] = resolved
        return document

    def repair_reports(ctx):
        """Seal one copy of the S7 report of the repair where the close reads it."""
        directory = os.path.join(ctx["run"], "staging", "repair", "reports")
        os.makedirs(directory, exist_ok=True)
        shutil.copyfile(
            str(FIXTURES / "workflow-report-done.md"), os.path.join(directory, "report-0.md")
        )
        return directory

    push, pull = published_operations()
    ctx = guarded_run(run, os.path.join(base, "repaired"), operations=(push, pull))
    status, output, error = commit_now(run, ctx, request_id="C-1")
    assert status == 0, (
        "T148: the commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    first = git(ctx["repo"], "rev-parse", "HEAD")
    refactor_closed(run, ctx)
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-1")
    assert status == 0, (
        "T148: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = change(
        run,
        ctx["run"],
        "review-record",
        "--work",
        review_work(ctx, 1, "workflow-items-medium.json"),
        request_id="V-2",
    )
    assert status == 0, (
        "T148: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "review-recorded", (
        "T148: the blocking review left " + repr(document_of(ctx["run"])["state"])
    )
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, (
        "T148: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    manifest = staged_json(
        ctx, repair_document(ctx, [{"round": 1, "repo": "repo", "id": "M1"}]), "repair", "manifest.json"
    )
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
        "T148: repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    repair_reports(ctx)
    write_text(os.path.join(ctx["repo"], "src", "example.py"), "def example():\n    return 11\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="H-1"
    )
    assert status == 0, (
        "T148: the repair close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed_repair = json.loads(output)["receipts"]
    assert [row["requested"] for row in sealed_repair] == [
        "repair-record",
        "guard",
        "commit",
    ], "T148: the repair close emitted " + repr([row.get("requested") for row in sealed_repair])
    repaired = git(ctx["repo"], "rev-parse", "HEAD")
    assert document_of(ctx["run"])["repos"][0]["head"] == repaired, (
        "T148: the repair registered "
        + repr(document_of(ctx["run"])["repos"][0]["head"])
        + ", the head is "
        + repaired
    )
    status, output, error = change(run, ctx["run"], "review-start", request_id="V-3")
    assert status == 0, (
        "T148: the delta review could not open: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    sealed = document_of(ctx["run"])["review"]
    assert sealed["rangeBase"] == first, (
        "T148: the delta round ranges from " + repr(sealed["rangeBase"])
    )
    assert sealed["objective"] == first + ".." + repaired, (
        "T148: the delta round names " + repr(sealed["objective"])
    )
    assert [row["id"] for row in sealed["confirms"]] == ["M1"], (
        "T148: the delta round confirms " + repr(sealed["confirms"])
    )
    asked = sealed["confirms"][0]
    items = read_json(str(FIXTURES / "workflow-items-clean.json"))
    items["confirmations"] = [
        {
            "round": asked["round"],
            "id": asked["id"],
            "severity": asked["severity"],
            "location": asked["location"],
            "title": asked["title"],
            "status": "resolved",
            "reason": "the repair changed it",
        }
    ]
    work = delta_work(ctx, 1, items, first)
    status, output, error = change(
        run, ctx["run"], "review-record", "--work", work, request_id="V-4"
    )
    assert status == 0, (
        "T148: the delta review exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "review-clean", (
        "T148: the delta review left " + repr(document_of(ctx["run"])["state"])
    )
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, (
        "T148: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "verified", (
        "T148: verify left " + repr(document_of(ctx["run"])["state"])
    )
    remote = bare_remote(base, "repaired.git")
    git(ctx["repo"], "remote", "add", "origin", remote)
    git(ctx["repo"], "branch", "main", repaired)
    status, output, error = open_document_operation(
        run, ctx, push, "push.json", request_id="O-P"
    )
    assert status == 0, (
        "T148: the push could not open: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = decide(
        run, ctx, "O-P", allowing(base, "allow-push.json", operation_id="O-P"), request_id="O-Q"
    )
    assert status == 0, (
        "T148: the push could not decide: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, ctx, request_id="O-R")
    assert status == 0, (
        "T148: the push exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T148: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    body = os.path.join(ctx["run"], "pr-body.md")
    assert os.path.isfile(body), "T148: pr-body wrote no body at " + body
    text = read_bytes(body).decode("utf-8")
    assert text.startswith("## What this change does"), (
        "T148: the body of the delta review opens with " + repr(text[:80])
    )
    assert repaired not in text, "T148: the body carries the head of the delta review: " + text
    other = os.path.join(base, "other")
    shutil.copytree(ctx["run"], other)
    os.remove(os.path.join(other, "pr-body.md"))
    held = document_of(other)
    held["review"]["objective"] = ctx["head"] + ".." + repaired
    write_json(os.path.join(other, "run.json"), held)
    status, output, error = call(run, other, "pr-body")
    assert status == 2, (
        "T148: the contradicting objective exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert json.loads(output)["error"]["code"] == "STORE_INCONSISTENT", (
        "T148: the contradicting objective carries " + repr(output)
    )
    assert not os.path.exists(os.path.join(other, "pr-body.md")), (
        "T148: the contradicting objective wrote a body"
    )


def test_every_operation_question_carries_its_measured_facts_the_measured_guards_and_no_hash():
    """atelier operation T156: every operation question carries its measured facts, the measured guards and no hash"""

    def required(name):
        value = getattr(machine, name, None)
        assert value is not None, "T156: the module does not carry " + name
        return value

    HEX64 = re.compile(r"[0-9a-f]{64}")
    BRANCH = "run-branch"
    HEAD = "1" * 40
    BASE = "2" * 40

    criteria = required("OPERATION_CRITERIA")
    for label, text in criteria.items():
        assert "guard" not in text, (
            "T156: the " + label + " criterion still asks about the guard: " + repr(text)
        )

    guard = {
        "name": "operation",
        "status": "passed",
        "checks": [
            {"name": "state", "status": "passed", "detail": "the run is verified"},
            {"name": "evidence", "status": "passed", "detail": "the attempt is the registered one"},
        ],
    }
    bare_guard = {"name": "operation", "status": "passed", "checks": []}
    evidence_text = required("guard_evidence_text")
    assert evidence_text(guard) == "state passed, evidence passed", (
        "T156: the guard reads " + repr(evidence_text(guard))
    )
    assert evidence_text(bare_guard) == "none", (
        "T156: a guard with no check reads " + repr(evidence_text(bare_guard))
    )

    delete = machine.Delete("O-2", "repo", ("src/a.py",))
    push = machine.Push("O-3", "repo", "origin")
    rebase = machine.Rebase("O-4", "repo", "main")
    install = machine.GlobalInstall(
        "O-5", ("npm", "install", "-g", "tool@1.2.3"), ("tool", "--version")
    )
    open_pr = machine.OpenPr("O-6", "repo", "the run", "pr-body.md")

    base_frozen = {
        "state": "guarded",
        "branch": BRANCH,
        "head": HEAD,
        "base": BASE,
        "clean": False,
        "diffSha256": "a" * 64,
        "checkSha256": "b" * 64,
    }
    open_pr_frozen = dict(base_frozen, body="one body", bodySha256="c" * 64)

    facts = required("operation_facts")
    assert facts(open_pr, open_pr_frozen) == (
        "the pull request body is the file pr-body.md",
        "and is one entry of the state diff",
    ), "T156: the open-pr facts are " + repr(facts(open_pr, open_pr_frozen))
    for other in (delete, push, rebase, install):
        assert facts(other, base_frozen) == (), (
            "T156: the " + other.kind + " facts are " + repr(facts(other, base_frozen))
        )

    operation_question = required("operation_question")
    for operation, frozen in (
        (delete, base_frozen),
        (push, base_frozen),
        (rebase, base_frozen),
        (install, base_frozen),
        (open_pr, open_pr_frozen),
    ):
        question = operation_question(operation, frozen, guard)
        text = question.instructions
        opened = operation.operationId + ": " + machine.operation_action(operation) + "."
        assert text.startswith(opened), (
            "T156: the " + operation.kind + " question opens " + repr(text)
        )
        assert "branch " + BRANCH + ", head " + HEAD + ", base " + BASE + "." in text, (
            "T156: the " + operation.kind + " question reads " + repr(text)
        )
        assert "guards: state passed, evidence passed." in text, (
            "T156: the " + operation.kind + " question reads " + repr(text)
        )
        assert HEX64.search(text) is None, (
            "T156: the " + operation.kind + " question carries a 64-hex value: " + repr(text)
        )
        assert dict(question.criteria) == dict(criteria), (
            "T156: the " + operation.kind + " criteria are " + repr(question.criteria)
        )

    open_pr_text = operation_question(open_pr, open_pr_frozen, guard).instructions
    assert (
        "the pull request body is the file pr-body.md; and is one entry of the state diff."
        in open_pr_text
    ), "T156: the open-pr question reads " + repr(open_pr_text)
    for other in (delete, push, rebase, install):
        text = operation_question(other, base_frozen, guard).instructions
        assert text.endswith("guards: state passed, evidence passed."), (
            "T156: the " + other.kind + " question carries facts: " + repr(text)
        )
    empty_guard = operation_question(delete, base_frozen, bare_guard).instructions
    assert empty_guard.endswith("guards: none."), (
        "T156: an empty guard reads " + repr(empty_guard)
    )

    metadata = machine.operation_metadata(
        {"runId": "run-t156", "state": "guarded"}, delete, base_frozen, 1
    )
    assert metadata["evidence"] == {"branch": BRANCH, "head": HEAD, "base": BASE}, (
        "T156: the metadata evidence is " + repr(metadata["evidence"])
    )
    assert "checkSha256" not in metadata["evidence"], (
        "T156: the metadata carries " + repr(metadata["evidence"])
    )
    assert HEX64.search(json.dumps(metadata, sort_keys=True)) is None, (
        "T156: the metadata carries a 64-hex value: " + repr(metadata)
    )


def test_the_pull_request_body_is_one_file_of_the_projection_diff_and_the_budget_cuts_it():
    """atelier operation T157: the pull request body is one file of the projection diff and the budget cuts it"""

    class StubGit:
        """The one diff of one tracked path, answered without a repository."""

        def __init__(self):
            self.calls = []

        def run(self, args):
            self.calls.append(tuple(args))
            return StubResult(0, "src/a.py\n" if args[0] == "ls-files" else "+one\n")

    class StubResult:
        def __init__(self, status, stdout):
            self.status = status
            self.stdout = stdout

    body = "".join("line " + str(index) + " of the pull request body\n" for index in range(1, 70))
    assert len(body.encode("utf-8")) >= 2048, "T157: the body is " + str(len(body)) + " bytes"

    open_pr = machine.OpenPr("O-6", "repo", "the run", "pr-body.md")
    document = {"runId": "run-t157", "state": "guarded"}
    frozen = {
        "state": "guarded",
        "branch": "run-branch",
        "head": "1" * 40,
        "base": "2" * 40,
        "paths": ["src/a.py"],
        "body": body,
        "bodySha256": "c" * 64,
    }

    files = machine.operation_diff(document, open_pr, frozen, StubGit())
    assert files == (machine.DiffFile("pr-body.md", body),), (
        "T157: the open-pr diff is " + repr(files)
    )
    assert machine.operation_diff(document, open_pr, dict(frozen, body=""), StubGit()) == (), (
        "T157: an empty body travelled anyway"
    )
    missing = {key: value for key, value in frozen.items() if key != "body"}
    assert machine.operation_diff(document, open_pr, missing, StubGit()) == (), (
        "T157: a missing body travelled anyway"
    )

    question = decision.DecisionQuestion(
        instructions="Decide the pull request.",
        criteria={"allow": "the body is the verified one", "deny": "the body is not the verified one"},
    )
    input_value = decision.ProjectionInput(
        metadata=machine.operation_metadata(document, open_pr, frozen, 1),
        questions={"O-6": question},
        diff=files,
    )
    fitting = decision.project_state(input_value, 65536)
    assert isinstance(fitting, decision.Pass), (
        "T157: the fitting budget was refused: " + repr(fitting)
    )
    assert fitting.value.record.includedFiles == ("pr-body.md",), (
        "T157: the fitting budget included " + repr(fitting.value.record.includedFiles)
    )
    assert fitting.value.record.omittedFiles == (), (
        "T157: the fitting budget omitted " + repr(fitting.value.record.omittedFiles)
    )
    assert fitting.value.record.truncated is False, "T157: the fitting budget truncated the state"

    cut = decision.project_state(input_value, len(body.encode("utf-8")))
    assert isinstance(cut, decision.Pass), "T157: the cutting budget was refused: " + repr(cut)
    assert cut.value.record.omittedFiles == ("pr-body.md",), (
        "T157: the cut omitted " + repr(cut.value.record.omittedFiles)
    )
    assert cut.value.record.includedFiles == (), (
        "T157: the cut included " + repr(cut.value.record.includedFiles)
    )
    assert cut.value.record.truncated is True, "T157: the cut was not truncated"
    assert "pr-body.md" in cut.value.state, "T157: the cut does not name the omitted body"
    assert body not in cut.value.state, "T157: the cut carried the body anyway"


def test_every_decision_receipt_records_the_family_and_the_number_it_applied_and_an_unknown_family_is_refused_before_any_call(
    run, tmp_path, monkeypatch
):
    """atelier operation T160: every decision receipt records the family and the number it applied and an unknown family is refused before any call"""
    operation_environment(monkeypatch)

    class CountedTransport:
        """A transport that records whether the seat was reached at all."""

        source = "response-file"

        def __init__(self):
            self.calls = 0

        def fetch(self, request):
            self.calls += 1
            return decision.Failure("MODEL_UNAVAILABLE", "the transport was called")

    base = str(tmp_path)
    removal = {"kind": "delete", "operationId": "O-1", "repo": "repo", "paths": ["notes.txt"]}
    ctx = open_run(run, base, allowed=("src", "notes.txt"), operations=(removal,))
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, "T160: the baseline exited " + str(status) + ": " + repr(output)
    path = os.path.join(base, "delete.json")
    write_json(path, removal)
    status, output, error = change(
        run, ctx["run"], "operation-open", "--operation", path, request_id="O-1"
    )
    assert status == 0, (
        "T160: operation-open exited " + str(status) + ": " + repr(output)
    )
    status, output, error = decide(run, ctx, "O-1", allowing(base))
    assert status == 0, (
        "T160: operation-decide exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    evidence = json.loads(output)["decision"]
    assert evidence["threshold"] == 0.7, (
        "T160: the receipt threshold is " + repr(evidence["threshold"])
    )
    assert evidence.get("thresholdKind") == "delete", (
        "T160: the receipt family is " + repr(evidence.get("thresholdKind"))
    )
    keys = list(evidence)
    assert "thresholdKind" in keys, "T160: the receipt lists " + repr(keys)

    config = decision.config_from_environment({}, use_response_file=True)
    assert isinstance(config, decision.Pass), "T160: the config was refused: " + repr(config)
    unknown = decision.threshold_for(config.value, "merge")
    assert isinstance(unknown, decision.Failure), (
        "T160: an unknown family resolved: " + repr(unknown)
    )
    assert unknown.code == "DECISION_INVALID", (
        "T160: an unknown family carries " + repr(unknown.code)
    )

    question = decision.DecisionQuestion(
        instructions="Decide the push.",
        criteria={"allow": "the push stays on the run branch", "deny": "the push reaches another ref"},
    )
    input_value = decision.ProjectionInput(
        metadata={"step": 1}, questions={"q1": question}, diff=()
    )
    counted = CountedTransport()
    unpaid = decision.decide_projected(config.value, "merge", 1, {}, input_value, counted)
    assert isinstance(unpaid, decision.Failure), (
        "T160: an unknown family decided " + repr(unpaid)
    )
    assert unpaid.code == "DECISION_INVALID", (
        "T160: an unknown family carries " + repr(unpaid.code)
    )
    assert counted.calls == 0, "T160: the transport was called " + str(counted.calls) + " time(s)"

    built = decision.build_request("response-file", None, "{\"step\": 1}", {"q1": question})
    assert isinstance(built, decision.Pass), "T160: the request was refused: " + repr(built)
    out_of_range = CountedTransport()
    refused = decision.decide(built.value, decision.Threshold("plan", 1.5), out_of_range)
    assert isinstance(refused, decision.Failure), (
        "T160: an out-of-range threshold decided " + repr(refused)
    )
    assert refused.code == "DECISION_INVALID", (
        "T160: an out-of-range threshold carries " + repr(refused.code)
    )
    assert out_of_range.calls == 0, "T160: the transport was called " + str(out_of_range.calls)

    for boundary, value in (
        ("boolean", True),
        ("nan", float("nan")),
        ("inf", float("inf")),
    ):
        counted_boundary = CountedTransport()
        boundary_refused = decision.decide(
            built.value, decision.Threshold("plan", value), counted_boundary
        )
        assert isinstance(boundary_refused, decision.Failure), (
            "T160: the " + boundary + " threshold decided " + repr(boundary_refused)
        )
        assert boundary_refused.code == "DECISION_INVALID", (
            "T160: the " + boundary + " threshold carries " + repr(boundary_refused.code)
        )
        assert counted_boundary.calls == 0, (
            "T160: the "
            + boundary
            + " threshold called the transport "
            + str(counted_boundary.calls)
            + " time(s)"
        )

    pushed = decision.threshold_for(config.value, "push")
    assert isinstance(pushed, decision.Pass), "T160: the push family was refused: " + repr(pushed)
    assert pushed.value.value == 0.85, "T160: the push threshold is " + repr(pushed.value.value)
    answered = decision.ResponseFileTransport(
        response_file(base, "push.json", {"q1": answer(("allow", 0.9), ("deny", 0.05))})
    )
    decided = decision.decide(built.value, pushed.value, answered)
    assert isinstance(decided, decision.Pass), (
        "T160: the push decision was refused: " + repr(decided)
    )
    assert decided.value.threshold == 0.85 and decided.value.thresholdKind == "push", (
        "T160: the push evidence is "
        + repr((decided.value.threshold, decided.value.thresholdKind))
    )
    document = decided.value.as_document()
    assert document["threshold"] == 0.85 and document["thresholdKind"] == "push", (
        "T160: the push document is " + repr(document)
    )
    listed = list(document)
    assert (
        listed.index("thresholdKind") == listed.index("threshold") + 1
        and listed.index("thresholdKind") < listed.index("votes")
    ), "T160: the evidence document lists " + repr(listed)


def test_a_non_commit_operation_decides_at_its_own_family_threshold(run, tmp_path, monkeypatch):
    """atelier operation T164: a non-commit operation decides at its own family's threshold"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    # The run freezes its thresholds at init, so both families are set before it opens.
    monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_DELETE", "0.93")
    monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_COMMIT", "0.70")
    operation = {"kind": "delete", "operationId": "O-1", "repo": "repo", "paths": ["notes.txt"]}
    ctx = open_run(
        run,
        base,
        allowed=("src", "notes.txt"),
        operations=(operation,),
        files={"src/keep.py": "def keep():\n    return 1\n"},
    )
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "T164: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    operation_path = os.path.join(base, "delete.json")
    write_json(operation_path, operation)
    status, output, error = change(
        run, ctx["run"], "operation-open", "--operation", operation_path, request_id="O-1"
    )
    assert status == 0, (
        "T164: the delete could not open: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    answer_path = response_file(
        base, "delete-answer.json", {"O-1": answer(("allow", 0.80), ("deny", 0.05))}
    )
    status, output, error = decide(run, ctx, "O-1", answer_path)
    assert status == 1, "T164: the delete decide exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "DECISION_PENDING", (
        "T164: the delete decide carries " + repr(code_of(output))
    )
    pending = document_of(ctx["run"])["pendingOperation"]
    recorded = pending["decisions"][0]
    assert recorded["threshold"] == 0.93, (
        "T164: the receipt threshold is " + repr(recorded["threshold"])
    )
    assert recorded["thresholdKind"] == "delete", (
        "T164: the receipt family is " + repr(recorded["thresholdKind"])
    )
    assert recorded["votes"] == {"O-1": {"label": "allow", "probability": 0.8}}, (
        "T164: the receipt votes are " + repr(recorded["votes"])
    )
    assert pending["intent"] is None, "T164: the uncertain delete recorded an intent"
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], (
        "T164: the uncertain delete moved HEAD"
    )


def test_two_green_receipts_of_one_command_hash_alike_and_a_red_one_differs():
    """atelier operation T254: two green receipts of the same command with different output hash to the same fingerprint, and a failed verdict hashes differently"""
    green = kernel.CheckReceipt(
        argv=("python3", "-m", "pytest"),
        cwd=".",
        outcome=kernel.Exit(0),
        stdout="82 passed in 59.74s\n",
        stderr="",
    )
    other_green = kernel.CheckReceipt(
        argv=("python3", "-m", "pytest"),
        cwd=".",
        outcome=kernel.Exit(0),
        stdout="82 passed in 60.42s\n",
        stderr="a warning the first run never printed\n",
    )
    assert machine.check_fingerprint(green) == machine.check_fingerprint(other_green), (
        "T254: the two green measurements are "
        + repr((machine.check_fingerprint(green), machine.check_fingerprint(other_green)))
    )
    red = kernel.CheckReceipt(
        argv=("python3", "-m", "pytest"),
        cwd=".",
        outcome=kernel.Exit(1),
        stdout="82 passed in 59.74s\n",
        stderr="",
    )
    assert machine.check_fingerprint(red) != machine.check_fingerprint(green), (
        "T254: the red measurement is "
        + repr(machine.check_fingerprint(red))
        + " and the green one "
        + repr(machine.check_fingerprint(green))
    )


def test_a_red_check_and_a_timed_out_check_of_the_same_command_hash_to_different_fingerprints():
    """atelier operation T256: a red check and a timed-out check of the same command hash to different fingerprints"""
    red = kernel.CheckReceipt(
        argv=("python3", "-m", "pytest"),
        cwd=".",
        outcome=kernel.Exit(1),
        stdout="82 passed in 59.74s\n",
        stderr="",
    )
    timed_out = kernel.CheckReceipt(
        argv=("python3", "-m", "pytest"),
        cwd=".",
        outcome=kernel.Timeout(),
        stdout="82 passed in 59.74s\n",
        stderr="",
    )
    assert machine.check_fingerprint(red) != machine.check_fingerprint(timed_out), (
        "T256: the red measurement is "
        + repr(machine.check_fingerprint(red))
        + " and the timed-out one "
        + repr(machine.check_fingerprint(timed_out))
    )


def test_the_commit_of_a_run_whose_check_prints_a_new_line_executes_once(run, tmp_path, monkeypatch):
    """atelier operation T255: the commit of a run whose check prints a different line on every run executes once"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t255-")
    ctx = guarded_run(
        run,
        base,
        check_argv=(
            "python3",
            "-c",
            "import os, time; print('pid', os.getpid(), 'at', time.time())",
        ),
    )
    # The repository refuses the commit of the guarded attempt, so the sealed tree stays readable.
    refuse_commit(ctx["repo"])
    status, output, error = commit_now(run, ctx, request_id="C-1")
    assert status == 1, (
        "T255: the refused commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    sealed = dict(document_of(ctx["run"])["attempt"]["tree"])
    refuse_commit(ctx["repo"], False)
    status, output, error = commit_now(run, ctx, request_id="C-2")
    assert status == 0, (
        "T255: commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    head = git(ctx["repo"], "rev-parse", "HEAD")
    assert head != ctx["head"], "T255: the commit left HEAD at " + head
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", (
        "T255: the commit made more than one commit"
    )
    tree = document_of(ctx["run"])["attempt"]["tree"]
    assert tree["checkSha256"] == sealed["checkSha256"], (
        "T255: the printed output moved the fingerprint from "
        + repr(sealed["checkSha256"])
        + " to "
        + repr(tree["checkSha256"])
    )
    assert tree["diffSha256"] == sealed["diffSha256"] and tree["paths"] == sealed["paths"], (
        "T255: the tree identity moved to " + repr(tree)
    )


def test_complete_refuses_while_a_declared_publication_operation_is_pending(run, tmp_path, monkeypatch):
    """atelier operation T265: complete refuses while a declared publication operation has no executed receipt"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t265-")
    push, pull = published_operations()

    pushing = verified_run(run, base, "push-only", (push,), remote=bare_remote(base, "push-only.git"))
    git(pushing["repo"], "branch", "main", pushing["head"])
    status, output, error = change(run, pushing["run"], "complete", request_id="W-2")
    assert status == 1, "T265: complete exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", "T265: complete carries " + repr(code_of(output))
    document = document_of(pushing["run"])
    assert document["state"] == "verified", "T265: the refused close left " + repr(document["state"])
    guard = document["receipts"][-1]["guard"]
    failed = [entry for entry in guard["checks"] if entry["status"] == "failed"]
    assert failed and failed[0]["name"] == "publication", "T265: the guard is " + repr(guard)
    assert "O-P" in failed[0]["detail"], "T265: the pending id is " + repr(failed[0]["detail"])
    status, output, error = open_document_operation(
        run, pushing, push, "push-only-push.json", request_id="O-P"
    )
    assert status == 0, "T265: operation-open exited " + str(status) + ": " + repr(output)
    status, output, error = decide(
        run,
        pushing,
        "O-P",
        allowing(base, "allow-push-only-push.json", operation_id="O-P"),
        request_id="O-Q",
    )
    assert status == 0, "T265: operation-decide exited " + str(status) + ": " + repr(output)
    status, output, error = execute(run, pushing, request_id="O-R2")
    assert status == 0, "T265: operation-execute exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, pushing["run"], "complete", request_id="W-3")
    assert status == 0, "T265: complete exited " + str(status) + ": " + repr(output)
    assert document_of(pushing["run"])["state"] == "completed", (
        "T265: the closed run is " + repr(document_of(pushing["run"])["state"])
    )

    both = verified_run(
        run, base, "push-and-pr", (push, pull), remote=bare_remote(base, "push-and-pr.git")
    )
    git(both["repo"], "branch", "main", both["head"])
    status, output, error = open_document_operation(
        run, both, push, "push-and-pr-push.json", request_id="O-P"
    )
    assert status == 0, "T265: operation-open exited " + str(status) + ": " + repr(output)
    status, output, error = decide(
        run,
        both,
        "O-P",
        allowing(base, "allow-push-and-pr-push.json", operation_id="O-P"),
        request_id="O-Q",
    )
    assert status == 0, "T265: operation-decide exited " + str(status) + ": " + repr(output)
    status, output, error = execute(run, both, request_id="O-R2")
    assert status == 0, "T265: operation-execute exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, both["run"], "complete", request_id="W-3")
    assert status == 1, "T265: complete exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", "T265: complete carries " + repr(code_of(output))
    detail = document_of(both["run"])["receipts"][-1]["guard"]["checks"][-1]["detail"]
    assert "O-1" in detail and "O-P" not in detail, "T265: the pending id is " + repr(detail)
    assert document_of(both["run"])["state"] == "verified", (
        "T265: the refused close left " + repr(document_of(both["run"])["state"])
    )


def test_an_open_pr_body_file_may_not_sit_under_the_refactor_directory(run, tmp_path, monkeypatch):
    """atelier operation T277: an open-pr body file may not sit under the refactor directory"""
    operation_environment(monkeypatch)
    for name in (
        "refactor/body.md",
        "refactor/refactor-state.json",
        "./refactor/body.md",
        "REFACTOR/body.md",
        "refactor",
    ):
        refused = machine.parse_operation(
            {"kind": "open-pr", "operationId": "O-1", "repo": "repo", "title": "the run", "bodyFile": name}
        )
        assert isinstance(refused, machine.Failure), "T277: the contract parsed " + repr(name)
        assert refused.code == "TOOL_REFUSED", (
            "T277: " + repr(name) + " carries " + repr(refused.code)
        )
        assert name in refused.detail, "T277: " + repr(name) + " detail is " + repr(refused.detail)

    base = str(tmp_path)
    push, pull = published_operations()
    gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "refactor-store", (push, pull))
    stored = dict(pull)
    stored["bodyFile"] = "refactor/body.md"
    status, output, error = open_document_operation(
        run, ctx, stored, "refactor-store.json", request_id="O-1"
    )
    assert status == 1, (
        "T277: the refactor body file exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "TOOL_REFUSED", (
        "T277: the refactor body file carries " + repr(code_of(output)) + " " + repr(output)
    )
    assert "refactor/body.md" in output, (
        "T277: the refusal does not name the file: " + repr(output)
    )

    run_dir = pr_body_helpers.open_run(
        pr_body_helpers.sealed_body_file("refactor/body.md"), os.path.join(base, "pr-body")
    )
    before = pr_body_helpers.store_of(run_dir)
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, (
        "T277: pr-body over the refactor body file exited " + str(status) + ": " + repr(output)
    )
    refusal = json.loads(output)["error"]
    assert refusal["code"] == "TICKET_INVALID", "T277: pr-body reports " + repr(refusal)
    assert "refactor/body.md" in refusal["detail"], (
        "T277: the pr-body refusal does not name the file: " + repr(refusal["detail"])
    )
    assert pr_body_helpers.store_of(run_dir) == before, (
        "T277: the refused pr-body changed the run store"
    )


def unproven_shim(base, monkeypatch):
    """An npm stand-in whose install succeeds and whose verify probe never finds the package."""
    directory = os.path.join(base, "npm-bin")
    state = os.path.join(base, "npm-state")
    os.makedirs(directory, exist_ok=True)
    os.makedirs(state, exist_ok=True)
    body = "\n".join(
        [
            "#!/usr/bin/env bash",
            "printf \"%s\\n\" \"$*\" >> \"" + state + "/calls.log\"",
            "if [ \"$1\" = \"install\" ]; then exit 0; fi",
            "exit 1",
            "",
        ]
    )
    shim = os.path.join(directory, "npm")
    write_text(shim, body)
    os.chmod(shim, 0o755)
    monkeypatch.setenv("PATH", directory + os.pathsep + os.environ.get("PATH", ""))
    return state


def test_an_unproven_post_state_is_recorded_unconfirmed_never_uncertain(run, tmp_path, monkeypatch):
    """atelier operation T165: an operation whose post-state is not proven is recorded unconfirmed"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t165-")
    operation = {
        "kind": "global-install",
        "operationId": "O-1",
        "argv": ["npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"],
        "verifyArgv": ["npm", "ls", "--global", "example-tool@1.2.3", "--depth=0"],
    }
    ctx = open_run(run, base, operations=(operation,))
    state = unproven_shim(base, monkeypatch)
    path = os.path.join(base, "install.json")
    write_json(path, operation)
    status, output, error = change(
        run, ctx["run"], "operation-open", "--operation", path, request_id="O-1"
    )
    assert status == 0, (
        "T165: the install could not open: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = decide(run, ctx, "O-1", allowing(base, "allow-install.json"))
    assert status == 0, (
        "T165: the install could not decide: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, ctx)
    assert status == 0, (
        "T165: the executed install exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)
    assert receipt["operation"]["status"] == "unconfirmed", (
        "T165: the unproven post-state is recorded " + repr(receipt["operation"])
    )
    document = document_of(ctx["run"])
    result = document["pendingOperation"]["result"]
    assert result["status"] == "unconfirmed", "T165: the result reads " + repr(result)
    assert result["probe"] == "absent", "T165: the post-state probe reads " + repr(result)
    statuses = [
        receipt["operation"]["status"]
        for receipt in document["receipts"]
        if isinstance(receipt.get("operation"), dict)
    ]
    assert "uncertain" not in statuses, "T165: the receipt statuses read " + repr(statuses)
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    assert [line for line in calls if line.startswith("install")] == [
        "install --global example-tool@1.2.3 --ignore-scripts"
    ], "T165: the tool ran " + repr(calls)


def test_the_commit_asks_no_model_and_ends_with_its_marker(run, tmp_path, monkeypatch):
    """atelier operation T19: the commit asks no model and ends with its marker"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t19-")
    ctx = guarded_run(run, base)
    for name in ("SYSTEMONE_BASE_URL", "SYSTEMONE_API_KEY", "SYSTEMONE_MODEL"):
        monkeypatch.delenv(name, raising=False)
    spent = document_of(ctx["run"])["attempts"]["decision"]
    status, output, error = commit_now(run, ctx, request_id="C-1")
    assert status == 0, "T19: commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["decision"] is None, "T19: the commit carries the decision " + repr(
        receipt["decision"]
    )
    subject = git(ctx["repo"], "log", "-1", "--format=%s")
    assert subject == "atelier: step 1 Close the kernel vocabulary and the shapes the run parses [C-1/commit/repo]", (
        "T19: the subject is " + repr(subject)
    )
    assert subject.endswith(" [C-1/commit/repo]"), "T19: the subject is " + repr(subject)
    assert document_of(ctx["run"])["attempts"]["decision"] == spent, (
        "T19: the commit spent a decision: the run holds "
        + repr(document_of(ctx["run"])["attempts"]["decision"])
        + " and it held "
        + repr(spent)
    )


def test_a_commit_after_the_tree_moved_is_refused(run, tmp_path, monkeypatch):
    """atelier operation T20: a commit after the tree moved is refused"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t20-")
    ctx = guarded_run(
        run,
        base,
        check_argv=(
            "python3",
            "-c",
            "import os\n"
            "if os.path.isdir('src'):\n"
            "    open('src/late.py', 'w').write('def late():\\n    return 2\\n')\n",
        ),
    )
    status, output, error = commit_now(run, ctx, request_id="C-1")
    assert status == 1, "T20: commit exited " + str(status) + ": " + repr(output) + " " + repr(error)
    assert code_of(output) == "WORKSPACE_MISMATCH", "T20: the moved tree carries " + repr(
        code_of(output)
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T20: the commit moved HEAD anyway"
    assert git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "0", (
        "T20: the refused commit left commits behind"
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T20: the refused commit left " + repr(document["state"])
    assert document["attempt"]["commitReceipt"] is None, (
        "T20: the refused commit registered " + repr(document["attempt"]["commitReceipt"])
    )


def test_the_operation_contract_no_longer_commits(run, tmp_path, monkeypatch):
    """atelier operation T21: the operation contract no longer commits"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t21-")
    ctx = guarded_run(run, base)
    revision = revision_of(ctx["run"])
    status, output, error = open_commit(run, ctx)
    assert status == 2, "T21: operation-open --kind commit exited " + str(status) + ": " + repr(
        output
    ) + " " + repr(error)
    assert document_of(ctx["run"])["revision"] == revision, (
        "T21: the refused opening left revision " + repr(document_of(ctx["run"])["revision"])
    )
    assert document_of(ctx["run"])["pendingOperation"] is None, (
        "T21: the refused opening registered " + repr(document_of(ctx["run"])["pendingOperation"])
    )
    path = os.path.join(base, "commit.json")
    write_json(path, {"kind": "commit", "operationId": "O-1", "message": "the approved step"})
    status, output, error = change(
        run, ctx["run"], "operation-open", "--operation", path, request_id="O-2"
    )
    assert status == 1, "T21: the commit operation exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T21: the commit operation carries " + repr(
        code_of(output)
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T21: the refused commit moved HEAD"


def test_the_green_check_of_an_operation_runs_the_check_of_the_repository_it_names(run, tmp_path):
    """atelier operation T16: the green check of an operation runs the check of the repository it names"""
    base = str(tmp_path)
    argv_a = ("python3", "-V")
    argv_b = ("python3", "-c", "import sys; sys.exit(0)")
    ctx = open_repository_plan(
        run,
        os.path.join(base, "two"),
        None,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": argv_a, "repo-b": argv_b},
    )
    document = read_json(os.path.join(ctx["run"], "run.json"))
    for name, argv in (("repo-b", argv_b), ("repo-a", argv_a)):
        checked = machine.green_check(
            document, name, machine.SubprocessCommandRunner(ctx["repos"][name])
        )
        assert isinstance(checked, machine.Pass), (
            "T16: the green check of " + name + " returned " + repr(checked)
        )
        fingerprint, receipt = checked.value
        assert list(receipt.argv) == list(argv), (
            "T16: the green check of " + name + " ran " + repr(receipt.argv)
        )
        assert isinstance(fingerprint, str) and fingerprint != "", (
            "T16: the green check of " + name + " fingerprinted " + repr(fingerprint)
        )

    # The row of a repository wins over the universal check, which governs the repositories it leaves out.
    universal = ("python3", "-c", "import sys; sys.exit(0)")
    pair = open_repository_plan(
        run,
        os.path.join(base, "row"),
        universal,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": argv_a},
    )
    sealed = read_json(os.path.join(pair["run"], "run.json"))
    for name, argv in (("repo-a", argv_a), ("repo-b", universal)):
        checked = machine.green_check(
            sealed, name, machine.SubprocessCommandRunner(pair["repos"][name])
        )
        assert isinstance(checked, machine.Pass), (
            "T16: the green check of " + name + " over the universal check returned " + repr(checked)
        )
        assert list(checked.value[1].argv) == list(argv), (
            "T16: the green check of " + name + " over the universal check ran "
            + repr(checked.value[1].argv)
        )


def test_the_four_repository_kinds_refuse_a_document_without_repo_with_tool_refused_naming_the_field():
    """atelier operation T17: the four repository kinds refuse a document without repo naming the field"""
    documents = (
        ("delete", {"kind": "delete", "operationId": "O-1", "paths": ["notes.txt"]}),
        ("push", {"kind": "push", "operationId": "O-1", "remote": "origin"}),
        ("rebase", {"kind": "rebase", "operationId": "O-1", "baseRef": "main"}),
        (
            "open-pr",
            {
                "kind": "open-pr",
                "operationId": "O-1",
                "title": "the run",
                "bodyFile": "pr-body.md",
            },
        ),
    )
    for kind, document in documents:
        refused = machine.parse_operation(document)
        assert isinstance(refused, machine.Failure), (
            "T17: the contract parsed " + kind + " without repo: " + repr(refused)
        )
        assert refused.code == "TOOL_REFUSED", (
            "T17: " + kind + " without repo carries " + repr(refused.code)
        )
        assert refused.detail == (
            "the " + kind + " operation is missing the field: repo"
        ), "T17: " + kind + " refuses with " + repr(refused.detail)


def test_a_global_install_that_carries_repo_is_refused_naming_the_unknown_field():
    """atelier operation T18: a global install that carries repo is refused naming the unknown field"""
    refused = machine.parse_operation(
        {
            "kind": "global-install",
            "operationId": "O-1",
            "repo": "repo",
            "argv": ["npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"],
            "verifyArgv": ["npm", "ls", "--global", "example-tool@1.2.3", "--depth=0"],
        }
    )
    assert isinstance(refused, machine.Failure), (
        "T18: the contract parsed a global install that carries repo: " + repr(refused)
    )
    assert refused.code == "TOOL_REFUSED", (
        "T18: the global install carries " + repr(refused.code)
    )
    assert refused.detail == "the global-install operation carries the unknown field: repo", (
        "T18: the global install refuses with " + repr(refused.detail)
    )


def test_an_operation_the_sealed_request_approved_carries_repo_and_one_without_it_is_not_approved(
    run, tmp_path
):
    """atelier operation T19: the sealed request approved the operation with its repo and approves none without it"""
    base = str(tmp_path)
    push = {"kind": "push", "operationId": "O-1", "repo": "repo", "remote": "origin"}
    ctx = open_run(run, base, operations=(push,))
    document = document_of(ctx["run"])

    approved = machine.approved_operation(document, push)
    assert isinstance(approved, machine.Pass), (
        "T19: the operation the sealed request approved returned " + repr(approved)
    )
    assert approved.value.repo == "repo", (
        "T19: the approved operation names the repository " + repr(approved.value.repo)
    )

    missing = machine.approved_operation(
        document, {"kind": "push", "operationId": "O-1", "remote": "origin"}
    )
    assert isinstance(missing, machine.Failure), (
        "T19: the operation without repo returned " + repr(missing)
    )
    assert missing.code == "TOOL_REFUSED", (
        "T19: the operation without repo carries " + repr(missing.code)
    )
    assert missing.detail == "the push operation is missing the field: repo", (
        "T19: the operation without repo refuses with " + repr(missing.detail)
    )

    legacy_push = {"kind": "push", "operationId": "O-1", "remote": "origin"}
    legacy = open_run(run, os.path.join(base, "legacy"), operations=(legacy_push,))
    sealed = document_of(legacy["run"])
    unapproved = machine.approved_operation(sealed, push)
    assert isinstance(unapproved, machine.Failure), (
        "T19: a request that sealed the operation without repo approved " + repr(unapproved)
    )
    assert unapproved.code == "TOOL_REFUSED", (
        "T19: the unapproved operation carries " + repr(unapproved.code)
    )
    assert unapproved.detail == (
        "the operation O-1 is not one the sealed request approved"
    ), "T19: the unapproved operation refuses with " + repr(unapproved.detail)


def test_the_frozen_evidence_of_an_operation_names_its_repository(run, tmp_path, monkeypatch):
    """atelier operation T20: the frozen evidence of an operation names its repository"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    push = {"kind": "push", "operationId": "O-P", "repo": "repo-b", "remote": "origin"}
    ctx = verified_run(
        run, base, "push", (push,), remote=bare_remote(base, "push.git"), repository="repo-b"
    )
    status, output, error = open_document_operation(run, ctx, push, "push.json", request_id="O-P")
    assert status == 0, (
        "T20: the push could not open: " + str(status) + " " + repr(output) + " " + repr(error)
    )
    frozen = document_of(ctx["run"])["pendingOperation"]["frozen"]
    assert frozen["repo"] == "repo-b", "T20: the push guard froze " + repr(frozen.get("repo"))

    npm_shim(base, monkeypatch)
    install = {
        "kind": "global-install",
        "operationId": "O-I",
        "argv": ["npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"],
        "verifyArgv": ["npm", "ls", "--global", "example-tool@1.2.3", "--depth=0"],
    }
    install_ctx = open_run(
        run, os.path.join(base, "install"), operations=(install,), repository="repo-b"
    )
    status, output, error = open_document_operation(
        run, install_ctx, install, "install.json", request_id="O-I"
    )
    assert status == 0, (
        "T20: the global install could not open: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    frozen = document_of(install_ctx["run"])["pendingOperation"]["frozen"]
    assert frozen["repo"] is None, (
        "T20: the global install guard froze " + repr(frozen.get("repo"))
    )


def test_a_stored_operation_written_before_the_field_fails_explicitly_and_is_never_migrated(
    run, tmp_path, monkeypatch
):
    """atelier operation T21: a stored operation written before the field fails explicitly and is never migrated"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    legacy = {"kind": "push", "operationId": "O-1", "remote": "origin"}
    ctx = verified_run(run, base, "legacy", (legacy,), remote=bare_remote(base, "legacy.git"))
    status, output, error = open_document_operation(run, ctx, legacy, "legacy.json")
    assert status == 1, (
        "T21: the stored operation without repo exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "TOOL_REFUSED", (
        "T21: the stored operation without repo carries " + repr(code_of(output))
    )
    assert reason_of(output) == "the push operation is missing the field: repo", (
        "T21: the stored operation without repo refuses with " + repr(reason_of(output))
    )
    document = document_of(ctx["run"])
    assert document["request"]["operations"] == [legacy], (
        "T21: the stored request was migrated: " + repr(document["request"]["operations"])
    )
    assert document["pendingOperation"] is None, (
        "T21: the refused operation opened " + repr(document["pendingOperation"])
    )


def test_the_closed_key_set_of_each_kind_is_the_one_the_machine_publishes():
    """atelier operation T22: the closed key set of each kind is the one the machine publishes"""
    expected = {
        "delete": ("kind", "operationId", "repo", "paths"),
        "push": ("kind", "operationId", "repo", "remote"),
        "rebase": ("kind", "operationId", "repo", "baseRef"),
        "global-install": ("kind", "operationId", "argv", "verifyArgv"),
        "open-pr": ("kind", "operationId", "repo", "title", "bodyFile"),
    }
    assert dict(machine.OPERATION_KEYS) == expected, (
        "T22: the closed key set is " + repr(dict(machine.OPERATION_KEYS))
    )
    for kind, keys in expected.items():
        assert keys.index("operationId") == 1, "T22: the key order of " + kind + " is " + repr(keys)
        if kind == "global-install":
            assert "repo" not in keys, "T22: " + kind + " carries repo: " + repr(keys)
        else:
            assert keys.index("repo") == keys.index("operationId") + 1, (
                "T22: the key order of " + kind + " is " + repr(keys)
            )
    for kind, keys in expected.items():
        document = operation_document_of(kind)
        assert tuple(document.keys()) == keys, (
            "T22: " + kind + " emits its keys in the order " + repr(tuple(document.keys()))
        )


def operation_document_of(kind):
    """The document form one operation of `kind` is emitted as."""
    values = {
        "delete": machine.Delete("O-1", "repo", ("notes.txt",)),
        "push": machine.Push("O-1", "repo", "origin"),
        "rebase": machine.Rebase("O-1", "repo", "main"),
        "global-install": machine.GlobalInstall(
            "O-1", ("npm", "install", "-g", "tool@1.2.3"), ("tool", "--version")
        ),
        "open-pr": machine.OpenPr("O-1", "repo", "the run", "pr-body.md"),
    }
    return machine.operation_document(values[kind])


def two_repository_baselined_run(run, base, operations=(), check_argv=("python3", "-V")):
    """A baselined run of two repositories whose sealed request approved the operations of one case."""
    ctx = open_repository_plan(
        run,
        base,
        check_argv,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        operations=operations,
    )
    status, output, error = change(run, ctx["run"], "baseline", request_id="B-1")
    assert status == 0, (
        "the two repository baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    return ctx


def two_repository_verified_run(run, base, operations=(), check_argv=("python3", "-V")):
    """A verified run of two repositories, each on its own branch at the head the run registered."""
    ctx = committed_review_pair(run, base, check_argv, operations=operations)
    for name, repo in ctx["repos"].items():
        git(repo, "branch", "main", ctx["heads"][name])
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, (
        "the two repository verification exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert document_of(ctx["run"])["state"] == "verified", (
        "the two repository fixture is " + repr(document_of(ctx["run"])["state"])
    )
    return ctx


class GuardGit:
    """A git runner that answers every read a guard makes from one table and records the calls."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def run(self, args):
        self.calls.append(tuple(args))
        return kernel.GitResult(status=0, stdout=self.answers.get(tuple(args), ""), stderr="")


class ListingRunner:
    """A command runner that reports no pull request and a green check, and records its requests."""

    root = "."

    def __init__(self):
        self.requests = []

    def run(self, request):
        self.requests.append(request)
        if tuple(request.argv[:2]) == ("gh", "pr"):
            return kernel.CommandResult(kernel.Exit(0), "[]", "")
        return kernel.CommandResult(kernel.Exit(0), "", "")


def npm_cwd_shim(base, monkeypatch):
    """An npm stand-in under the temporary directory that records the directory every vector runs from."""
    directory = os.path.join(base, "npm-cwd-bin")
    state = os.path.join(base, "npm-cwd-state")
    os.makedirs(directory, exist_ok=True)
    os.makedirs(state, exist_ok=True)
    body = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            "printf \"%s|%s\\n\" \"$(pwd -P)\" \"$*\" >> \"$state/calls.log\"",
            "if [ \"$1\" = \"install\" ]; then",
            "  : > \"$state/installed\"",
            "  exit 0",
            "fi",
            "if [ \"$1\" = \"ls\" ]; then",
            "  if [ -e \"$state/installed\" ]; then exit 0; else exit 1; fi",
            "fi",
            "printf \"the npm stand-in does not support: %s\\n\" \"$*\" >&2",
            "exit 2",
            "",
        ]
    )
    shim = os.path.join(directory, "npm")
    write_text(shim, body)
    os.chmod(shim, 0o755)
    monkeypatch.setenv("PATH", directory + os.pathsep + os.environ.get("PATH", ""))
    return state


def test_the_guard_the_probe_and_the_effect_of_an_operation_run_in_the_repository_it_names(
    run, tmp_path, monkeypatch
):
    """atelier operation T23: the guard, the probe and the effect of an operation run in the repository it names"""
    operation_environment(monkeypatch)
    base = str(tmp_path)

    # The delete of one tracked file of repo-b runs its guard, its probe and its effect there.
    delete = {"kind": "delete", "operationId": "O-D", "repo": "repo-b", "paths": ["lib/old.txt"]}
    ctx = two_repository_baselined_run(run, os.path.join(base, "delete"), operations=(delete,))
    repo_a, repo_b = ctx["repos"]["repo-a"], ctx["repos"]["repo-b"]
    os.makedirs(os.path.join(repo_b, "lib"), exist_ok=True)
    write_text(os.path.join(repo_b, "lib", "old.txt"), "the file the operation removes\n")
    git(repo_b, "add", "lib/old.txt")
    git(
        repo_b,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "the file the delete removes",
    )
    status, output, error = open_document_operation(run, ctx, delete, "delete.json", request_id="O-D")
    assert status == 0, (
        "T23: the delete of repo-b could not open: "
        + str(status)
        + " "
        + repr(output)
        + " "
        + repr(error)
    )
    frozen = document_of(ctx["run"])["pendingOperation"]["frozen"]
    assert frozen["repo"] == "repo-b", "T23: the delete guard froze " + repr(frozen.get("repo"))
    assert frozen["branch"] == "run-b", "T23: the delete guard froze " + repr(frozen.get("branch"))
    status, output, error = decide(
        run, ctx, "O-D", allowing(base, "allow-delete.json", operation_id="O-D"), request_id="O-Q"
    )
    assert status == 0, "T23: the delete could not decide: " + str(status) + " " + repr(output)
    status, output, error = execute(run, ctx, request_id="O-R")
    assert status == 0, "T23: the delete could not execute: " + str(status) + " " + repr(output)
    result = document_of(ctx["run"])["pendingOperation"]["result"]
    assert result["status"] == "executed", "T23: the delete recorded " + repr(result)
    assert result["command"] == ["git", "rm", "--", "lib/old.txt"], (
        "T23: the delete ran " + repr(result["command"])
    )
    assert not os.path.exists(os.path.join(repo_b, "lib", "old.txt")), (
        "T23: the delete left the file of repo-b in place"
    )
    assert git(repo_a, "status", "--porcelain", "--untracked-files=all") == "", (
        "T23: the delete touched the tree of repo-a: "
        + repr(git(repo_a, "status", "--porcelain", "--untracked-files=all"))
    )
    assert git(repo_a, "rev-parse", "HEAD") == ctx["heads"]["repo-a"], (
        "T23: the delete moved the head of repo-a to " + repr(git(repo_a, "rev-parse", "HEAD"))
    )

    # The push and the rebase of repo-b run their guard, their probe and their effect there too.
    push = {"kind": "push", "operationId": "O-P", "repo": "repo-b", "remote": "origin"}
    rebase = {"kind": "rebase", "operationId": "O-R", "repo": "repo-b", "baseRef": "main"}
    published = two_repository_verified_run(
        run, os.path.join(base, "publish"), operations=(push, rebase)
    )
    repo_a, repo_b = published["repos"]["repo-a"], published["repos"]["repo-b"]
    sealed = document_of(published["run"])
    head_a = sealed["repos"][0]["head"]
    head_b = sealed["repos"][1]["head"]
    git(repo_b, "remote", "add", "origin", bare_remote(base, "repo-b.git"))
    status, output, error = open_document_operation(
        run, published, push, "push.json", request_id="O-P"
    )
    assert status == 0, (
        "T23: the push of repo-b could not open: " + str(status) + " " + repr(output)
    )
    frozen = document_of(published["run"])["pendingOperation"]["frozen"]
    assert frozen["repo"] == "repo-b" and frozen["head"] == head_b, (
        "T23: the push guard froze " + repr(frozen)
    )
    status, output, error = decide(
        run, published, "O-P", allowing(base, "allow-push.json", operation_id="O-P"), request_id="O-Q"
    )
    assert status == 0, "T23: the push could not decide: " + str(status) + " " + repr(output)
    status, output, error = execute(run, published, request_id="O-R2")
    assert status == 0, "T23: the push could not execute: " + str(status) + " " + repr(output)
    result = document_of(published["run"])["pendingOperation"]["result"]
    assert result["command"] == ["git", "push", "origin", "run-b:run-b"], (
        "T23: the push ran " + repr(result["command"])
    )

    # repo-b moves its base, so the rebase of repo-b rewrites its own head and leaves repo-a alone.
    git(repo_b, "checkout", "-q", "main")
    write_text(os.path.join(repo_b, "notes.txt"), "the base moved\n")
    git(repo_b, "add", "notes.txt")
    git(
        repo_b,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "the base moved",
    )
    git(repo_b, "checkout", "-q", "run-b")
    status, output, error = open_document_operation(
        run, published, rebase, "rebase.json", request_id="O-R"
    )
    assert status == 0, (
        "T23: the rebase of repo-b could not open: " + str(status) + " " + repr(output)
    )
    status, output, error = decide(
        run,
        published,
        "O-R",
        allowing(base, "allow-rebase.json", operation_id="O-R"),
        request_id="O-S",
    )
    assert status == 0, "T23: the rebase could not decide: " + str(status) + " " + repr(output)
    status, output, error = execute(run, published, request_id="O-T")
    assert status == 0, "T23: the rebase could not execute: " + str(status) + " " + repr(output)
    after = document_of(published["run"])
    assert after["pendingOperation"]["result"]["status"] == "executed", (
        "T23: the rebase recorded " + repr(after["pendingOperation"]["result"])
    )
    assert git(repo_b, "rev-parse", "HEAD") != head_b, (
        "T23: the rebase left repo-b at " + repr(git(repo_b, "rev-parse", "HEAD"))
    )
    assert git(repo_a, "rev-parse", "HEAD") == head_a, (
        "T23: the rebase moved the head of repo-a to " + repr(git(repo_a, "rev-parse", "HEAD"))
    )
    assert git(repo_a, "status", "--porcelain", "--untracked-files=all") == "", (
        "T23: the rebase touched the tree of repo-a"
    )

    # The pull request of repo-b asks its tool from the directory of repo-b.
    operation = machine.OpenPr("O-1", "repo-b", "the run", "pr-body-b.md")
    runner = ListingRunner()
    listed = machine.pull_request(after, operation, runner)
    assert isinstance(listed, machine.Pass), "T23: the pull request read returned " + repr(listed)
    assert runner.requests[0].cwd == repo_b, (
        "T23: the pull request tool ran in " + repr(runner.requests[0].cwd)
    )
    assert "--head" in runner.requests[0].argv, (
        "T23: the pull request tool ran " + repr(runner.requests[0].argv)
    )
    assert list(runner.requests[0].argv[runner.requests[0].argv.index("--head") + 1 :][:1]) == [
        "run-b"
    ], "T23: the pull request tool ran " + repr(runner.requests[0].argv)


def test_an_operation_naming_a_repository_the_run_does_not_declare_is_store_inconsistent(
    run, tmp_path, monkeypatch
):
    """atelier operation T24: an operation naming a repository the run does not declare is STORE_INCONSISTENT"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    push = {"kind": "push", "operationId": "O-P", "repo": "repo-c", "remote": "origin"}
    ctx = two_repository_baselined_run(run, os.path.join(base, "undeclared"), operations=(push,))
    status, output, error = open_document_operation(run, ctx, push, "push.json", request_id="O-P")
    assert status == 2, (
        "T24: the push of an undeclared repository exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    refused = json.loads(output)["error"]
    assert refused["code"] == "STORE_INCONSISTENT", (
        "T24: the push of an undeclared repository carries " + repr(refused["code"])
    )
    assert "repo-c" in refused["detail"], (
        "T24: the push of an undeclared repository reasons " + repr(refused["detail"])
    )
    document = document_of(ctx["run"])
    assert document["pendingOperation"] is None, (
        "T24: the refused operation opened " + repr(document["pendingOperation"])
    )
    assert document["state"] == "baselined", (
        "T24: the refused operation left " + repr(document["state"])
    )


def test_a_global_install_runs_both_vectors_from_the_run_directory(run, tmp_path, monkeypatch):
    """atelier operation T25: a global install runs both of its vectors from the run directory"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    install = {
        "kind": "global-install",
        "operationId": "O-I",
        "argv": ["npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"],
        "verifyArgv": ["npm", "ls", "--global", "example-tool@1.2.3", "--depth=0"],
    }
    ctx = open_repository_plan(
        run,
        os.path.join(base, "install"),
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        operations=(install,),
    )
    assert document_of(ctx["run"])["state"] == "initialized", (
        "T25: the fixture is " + repr(document_of(ctx["run"])["state"])
    )
    state = npm_cwd_shim(base, monkeypatch)
    status, output, error = open_document_operation(
        run, ctx, install, "install.json", request_id="O-I"
    )
    assert status == 0, (
        "T25: the global install could not open: " + str(status) + " " + repr(output)
    )
    frozen = document_of(ctx["run"])["pendingOperation"]["frozen"]
    assert frozen["repo"] is None, "T25: the global install guard froze " + repr(frozen)
    status, output, error = decide(
        run, ctx, "O-I", allowing(base, "allow-install.json", operation_id="O-I"), request_id="O-Q"
    )
    assert status == 0, "T25: the install could not decide: " + str(status) + " " + repr(output)
    status, output, error = execute(run, ctx, request_id="O-R")
    assert status == 0, "T25: the install could not execute: " + str(status) + " " + repr(output)
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    directories = [line.split("|", 1)[0] for line in calls]
    assert sorted(set(directories)) == [os.path.realpath(ctx["run"])], (
        "T25: the install vectors ran in " + repr(directories)
    )
    assert [line.split("|", 1)[1] for line in calls].count(
        "install --global example-tool@1.2.3 --ignore-scripts"
    ) == 1, "T25: the install vectors were " + repr(calls)


class VectorRunner:
    """A command runner that answers one outcome for every vector and records what each one asked for."""

    root = "."

    def __init__(self, outcome):
        self.outcome = outcome
        self.requests = []

    def run(self, request):
        self.requests.append(request)
        return kernel.CommandResult(self.outcome, "", "")


def install_operation(arguments):
    """The global install one case opens: its pinned argv and the probe of the same package."""
    return machine.GlobalInstall(
        "O-I",
        tuple(arguments["argv"]),
        tuple(arguments["verifyArgv"]),
    )


INSTALL_ARGUMENTS = {
    "kind": "global-install",
    "operationId": "O-I",
    "argv": ["npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"],
    "verifyArgv": ["npm", "ls", "--global", "example-tool@1.2.3", "--depth=0"],
}


def initialized_install_run(run, base, timeout):
    """An initialized run of two repositories whose goal seals a check with the given timeout."""
    ctx = open_repository_plan(
        run,
        base,
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        operations=(INSTALL_ARGUMENTS,),
        check_timeout=timeout,
    )
    assert document_of(ctx["run"])["state"] == "initialized", (
        "the install fixture is " + repr(document_of(ctx["run"])["state"])
    )
    return ctx


def test_the_global_install_vectors_run_under_the_check_timeout_the_sealed_goal_declares(
    run, tmp_path, monkeypatch
):
    """atelier operation T371: the global install vectors run under the timeout sealed in the goal check, never a hardcoded 30 s"""
    operation_environment(monkeypatch)
    base = os.path.join(str(tmp_path), "install")
    ctx = initialized_install_run(run, base, 420000)
    document = document_of(ctx["run"])
    operation = install_operation(INSTALL_ARGUMENTS)
    guarded = VectorRunner(kernel.Exit(1))
    guard = machine.guard_global_install(ctx["run"], document, operation, guarded)
    assert guard.ok, "T371: the guard of the install refused with " + repr(guard.detail)
    assert [request.timeoutMs for request in guarded.requests] == [420000], (
        "T371: the guard probe ran under " + repr([request.timeoutMs for request in guarded.requests])
    )
    probed = VectorRunner(kernel.Exit(0))
    probe = machine.probe_global_install(ctx["run"], document, operation, guard.frozen, probed)
    assert isinstance(probe, machine.Pass), "T371: the probe returned " + repr(probe)
    executed = VectorRunner(kernel.Exit(0))
    effect = machine.effect_global_install(ctx["run"], document, operation, guard.frozen, executed)
    assert isinstance(effect, machine.Pass), "T371: the effect returned " + repr(effect)
    assert [request.timeoutMs for request in probed.requests] == [420000], (
        "T371: the probe vector ran under "
        + repr([request.timeoutMs for request in probed.requests])
    )
    assert [request.timeoutMs for request in executed.requests] == [420000], (
        "T371: the install vector ran under "
        + repr([request.timeoutMs for request in executed.requests])
    )


def test_a_vector_the_runner_times_out_is_refused_with_check_timeout_not_tool_env_missing(
    run, tmp_path, monkeypatch
):
    """atelier operation T372: a global install vector the runner times out is CHECK_TIMEOUT naming the vector and the timeout"""
    operation_environment(monkeypatch)
    base = os.path.join(str(tmp_path), "timeout")
    ctx = initialized_install_run(run, base, 420000)
    document = document_of(ctx["run"])
    operation = install_operation(INSTALL_ARGUMENTS)
    guard = machine.guard_global_install(ctx["run"], document, operation, VectorRunner(kernel.Timeout()))
    assert not guard.ok and guard.code == "CHECK_TIMEOUT", (
        "T372: the timed out probe of the install carries "
        + repr(guard.code)
        + " with "
        + repr(guard.detail)
    )
    assert "npm ls" in guard.detail and "420000" in guard.detail, (
        "T372: the timed out probe reasons " + repr(guard.detail)
    )
    effect = machine.effect_global_install(
        ctx["run"], document, operation, guard.frozen, VectorRunner(kernel.Timeout())
    )
    assert isinstance(effect, machine.Failure) and effect.code == "CHECK_TIMEOUT", (
        "T372: the timed out install returned " + repr(effect)
    )
    assert "npm install" in effect.detail and "420000" in effect.detail, (
        "T372: the timed out install reasons " + repr(effect.detail)
    )


def test_the_publication_of_one_repository_needs_its_own_push_receipt(run, tmp_path, monkeypatch):
    """atelier operation T26: the publication of one repository needs its own push receipt"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    push = {"kind": "push", "operationId": "O-P", "repo": "repo-b", "remote": "origin"}
    pull_b = {
        "kind": "open-pr",
        "operationId": "O-B",
        "repo": "repo-b",
        "title": "the run of repo-b",
        "bodyFile": "pr-body-b.md",
    }
    pull_a = {
        "kind": "open-pr",
        "operationId": "O-A",
        "repo": "repo-a",
        "title": "the run of repo-a",
        "bodyFile": "pr-body-a.md",
    }
    ctx = two_repository_verified_run(
        run, os.path.join(base, "publication"), operations=(push, pull_b, pull_a)
    )
    repo_b = ctx["repos"]["repo-b"]
    git(repo_b, "remote", "add", "origin", bare_remote(base, "repo-b.git"))
    status, output, error = open_document_operation(run, ctx, push, "push.json", request_id="O-P")
    assert status == 0, "T26: the push of repo-b could not open: " + str(status) + " " + repr(output)
    status, output, error = decide(
        run, ctx, "O-P", allowing(base, "allow-push.json", operation_id="O-P"), request_id="O-Q"
    )
    assert status == 0, "T26: the push could not decide: " + str(status) + " " + repr(output)
    status, output, error = execute(run, ctx, request_id="O-R")
    assert status == 0, "T26: the push could not execute: " + str(status) + " " + repr(output)

    document = document_of(ctx["run"])
    assert machine.push_registered(document, "repo-b") is True, (
        "T26: the executed push of repo-b is not registered"
    )
    assert machine.push_registered(document, "repo-a") is False, (
        "T26: the push of repo-a reads as registered without a receipt"
    )

    head_b = document["repos"][1]["head"]
    git_b = GuardGit(
        {
            ("rev-parse", "--abbrev-ref", "HEAD"): "run-b",
            ("rev-parse", "HEAD"): head_b,
            (
                "for-each-ref",
                "--format=%(refname:short)",
                "--points-at",
                document["workspaces"][1]["baseCommit"],
                "refs/heads",
            ): "main",
            ("status", "--porcelain", "--untracked-files=all"): "",
            ("ls-remote", "origin", "refs/heads/run-b"): head_b + "\trefs/heads/run-b",
        }
    )
    published = machine.guard_open_pr(
        ctx["run"],
        document,
        machine.OpenPr("O-B", "repo-b", "the run of repo-b", "pr-body-b.md"),
        git_b,
        ListingRunner(),
    )
    refused = machine.guard_open_pr(
        ctx["run"],
        document,
        machine.OpenPr("O-A", "repo-a", "the run of repo-a", "pr-body-a.md"),
        git_b,
        ListingRunner(),
    )
    assert refused.code == "INVALID_TRANSITION", (
        "T26: the open-pr of repo-a carries " + repr(refused.code)
    )
    assert [entry.name for entry in refused.checks] == ["push"], (
        "T26: the open-pr of repo-a stopped at " + repr([entry.name for entry in refused.checks])
    )
    assert [
        entry for entry in published.checks if entry.name == "push" and entry.status != "passed"
    ] == [], "T26: the open-pr of repo-b refused its own push gate: " + repr(published.checks)
    assert published.code != "INVALID_TRANSITION", (
        "T26: the open-pr of repo-b carries " + repr(published.code)
    )


def test_a_rebase_of_one_repository_updates_only_that_repository_head(run, tmp_path):
    """atelier operation T27: a rebase of one repository updates the head of that repository alone"""
    base = str(tmp_path)
    ctx = open_repository_plan(
        run,
        base,
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
    )
    document = document_of(ctx["run"])
    moved = "f" * 40
    rebase = machine.Rebase("O-R", "repo-b", "main")
    state, updates = machine.operation_updates(document, rebase, {"head": moved}, "O-R")
    assert state == "guarded", "T27: the rebase leaves the run " + repr(state)
    sealed = {row["name"]: row for row in document["repos"]}
    rows = {row["name"]: row for row in updates["repos"]}
    assert sorted(rows) == ["repo-a", "repo-b"], "T27: the rebase rewrote " + repr(sorted(rows))
    assert rows["repo-b"]["head"] == moved, (
        "T27: the rebase left repo-b at " + repr(rows["repo-b"]["head"])
    )
    assert rows["repo-b"]["branch"] == "run-b", (
        "T27: the rebase rewrote the branch of repo-b to " + repr(rows["repo-b"]["branch"])
    )
    assert rows["repo-a"] == sealed["repo-a"], (
        "T27: the rebase rewrote the row of repo-a to " + repr(rows["repo-a"])
    )
    assert updates["review"] is None and updates["verdict"] is None, (
        "T27: the rebase left " + repr((updates.get("review"), updates.get("verdict")))
    )


def test_the_question_of_an_operation_names_the_repository_branch_head_and_base_it_measured(
    run, tmp_path, monkeypatch
):
    """atelier operation T28: the question of an operation names the repository, branch, head and base it measured"""
    operation_environment(monkeypatch)
    base = str(tmp_path)
    push = {"kind": "push", "operationId": "O-P", "repo": "repo-b", "remote": "origin"}
    ctx = two_repository_verified_run(run, os.path.join(base, "question"), operations=(push,))
    git(ctx["repos"]["repo-b"], "remote", "add", "origin", bare_remote(base, "question.git"))
    status, output, error = open_document_operation(run, ctx, push, "push.json", request_id="O-P")
    assert status == 0, (
        "T28: the push of repo-b could not open: " + str(status) + " " + repr(output)
    )
    document = document_of(ctx["run"])
    frozen = document["pendingOperation"]["frozen"]
    asked = document["pendingOperation"]["projection"]["questions"]["O-P"]["instructions"]
    assert frozen["repo"] == "repo-b", "T28: the guard froze " + repr(frozen.get("repo"))
    assert frozen["branch"] == "run-b", "T28: the guard froze " + repr(frozen.get("branch"))
    assert frozen["head"] == document["repos"][1]["head"], (
        "T28: the guard froze " + repr(frozen.get("head"))
    )
    assert "repo-b" in asked, "T28: the question does not name its repository: " + repr(asked)
    assert "repo-a" not in asked, "T28: the question names another repository: " + repr(asked)
    measured = (
        "branch " + frozen["branch"] + ", head " + frozen["head"] + ", base " + frozen["base"]
    )
    assert measured in asked, "T28: the question reads " + repr(asked)


def marker_check(marker):
    """The final check of a case: green while one file outside the repository is absent, red once it exists."""
    return {
        "argv": [
            "python3",
            "-c",
            "import os, sys; sys.exit(1 if os.path.exists(sys.argv[1]) else 0)",
            marker,
        ],
        "cwd": ".",
        "timeoutMs": 30000,
    }


def test_the_push_guard_reports_the_red_final_check_of_a_verified_run(run, tmp_path, monkeypatch):
    """atelier operation T524: the push guard reports the red final check of a verified run"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t524-")
    marker = os.path.join(base, "red.marker")
    push = {"kind": "push", "operationId": "O-1", "repo": "repo", "remote": "origin"}
    ctx = verified_run(
        run,
        base,
        "final",
        (push,),
        remote=bare_remote(base, "final.git"),
        final_check=marker_check(marker),
    )
    write_text(marker, "the final check is red now\n")
    status, output, error = open_document_operation(run, ctx, push, "final.json")
    assert status == 1, "T524: the push open exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "CHECK_FAILED", (
        "T524: the push guard carries " + repr(code_of(output))
    )
    guard = json.loads(output)["guard"]["checks"]
    failed = [entry for entry in guard if entry["status"] == "failed"]
    assert [entry["name"] for entry in failed] == ["check"], (
        "T524: the push guard failed on " + repr(guard)
    )
    assert failed[0]["detail"].startswith("CHECK_FAILED: "), (
        "T524: the push guard records " + repr(failed[0])
    )
    assert document_of(ctx["run"])["state"] == "verified", (
        "T524: the refused push left the run in " + repr(document_of(ctx["run"])["state"])
    )


def test_the_rebase_and_the_open_pr_guards_refuse_the_red_final_check_naming_its_argv(
    run, tmp_path, monkeypatch
):
    """atelier operation T525: the rebase and the open-pr guards refuse a red final check naming its argv"""
    operation_environment(monkeypatch)
    base = tempfile.mkdtemp(prefix="atelier-operation-t525-")
    marker = os.path.join(base, "red.marker")
    push, pull = published_operations()
    rebase = {"kind": "rebase", "operationId": "O-2", "repo": "repo", "baseRef": "main"}
    final = marker_check(marker)
    ctx = published_run(run, base, "final", (push, pull, rebase), final_check=final)
    write_text(marker, "the final check is red now\n")
    for name, operation in (("rebase", rebase), ("open-pr", pull)):
        status, output, error = open_document_operation(
            run, ctx, operation, name + "-red.json", request_id="O-" + name
        )
        assert status == 1, (
            "T525: the " + name + " open exited " + str(status) + ": " + repr(output)
        )
        assert code_of(output) == "CHECK_FAILED", (
            "T525: the " + name + " guard carries " + repr(code_of(output))
        )
        assert " ".join(final["argv"]) in reason_of(output), (
            "T525: the " + name + " guard reasons " + repr(reason_of(output))
        )
