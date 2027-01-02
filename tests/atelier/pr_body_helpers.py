"""Helpers for the cases that project a verified ledger into its pull request body."""

import hashlib
import json
import os
import shutil
import sys
import tempfile

from atelier.helpers import FIXTURES, SCRIPTS, script
from atelier.test_workflow import read_bytes, write_json

MACHINE = SCRIPTS / "atelier_machine.py"
FIXTURE = FIXTURES / "pr-body"

decision = script("atelier_decision")
pr_body = script("atelier_pr_body")


def ledger():
    """Return the ledger of the verified fixture run."""
    with open(os.path.join(FIXTURE, "ledger.json"), encoding="utf-8") as handle:
        return json.load(handle)


def copy_document(document):
    """Return a copy of one document a case can mutate without touching the original."""
    return json.loads(json.dumps(document))


PAIR_REPOSITORIES = ("repo-a", "repo-b")


def write_config(run, document):
    """Write the frozen configuration one ledger seals, with the repositories its workspaces name."""
    with open(os.path.join(FIXTURE, "config.json"), encoding="utf-8") as handle:
        frozen = json.load(handle)
    payload = dict(frozen["sealed"])
    payload["repos"] = [
        {"name": row["repo"], "branch": row["branch"], "head": row["baseCommit"]}
        for row in document["workspaces"]
    ]
    frozen["sealed"] = payload
    document["receipts"][0]["payloadSha256"] = hashlib.sha256(
        decision.canonical_json(payload).encode("utf-8")
    ).hexdigest()
    with open(os.path.join(run, "config.json"), "wb") as handle:
        handle.write((decision.canonical_json(frozen) + "\n").encode("utf-8"))


def open_run(document, base=None, items=None):
    """A run directory holding the ledger, its frozen configuration and the items.json it links."""
    run = base or tempfile.mkdtemp(prefix="atelier-pr-body-")
    os.makedirs(run, exist_ok=True)
    source = items if items is not None else read_bytes(os.path.join(FIXTURE, "items.json"))
    document = copy_document(document)
    write_config(run, document)
    review = document["review"]
    targets = review.get("targets")
    holders = targets if isinstance(targets, list) else [review]
    for holder in holders:
        work = os.path.join(run, "review", "round-2")
        if holder is not review:
            work = os.path.join(run, "review", str(holder["repo"]), "round-2")
            holder["outDir"] = os.path.dirname(work)
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "items.json"), "wb") as handle:
            handle.write(source)
        holder["workDir"] = work
    write_json(os.path.join(run, "run.json"), document)
    return run


def bundle(run, repository=None):
    """Return the evidence bundle of one prepared run: its document and the bytes it links."""
    with open(os.path.join(run, "run.json"), encoding="utf-8") as handle:
        document = json.load(handle)
    review = document["review"]
    targets = review.get("targets")
    linked = {
        holder["itemsSha256"]: read_bytes(os.path.join(holder["workDir"], "items.json"))
        for holder in (targets if isinstance(targets, list) else [review])
    }
    return pr_body.EvidenceBundle(document, linked, repository)


def pair_plan(*rows):
    """Return an approved plan whose steps declare the action, the criterion and the seam of every row."""
    lines = [
        str(number)
        + ". "
        + action
        + " \u2014 where: skills/coding/pablo-atelier/scripts/atelier_pr_body.py"
        + " \u2014 covers: "
        + covers
        + " \u2014 depends on: "
        + ("none" if number == 1 else str(number - 1))
        + " \u2014 seam: "
        + seam
        + " \u2014 tests: T46"
        + " \u2192 verify: python3 -m pytest tests/atelier/test_pr_body.py -q"
        for number, (action, covers, seam, _) in enumerate(rows, start=1)
    ]
    return (
        "# Approved plan\n\n"
        "## PLAN\n\n"
        "## TECHNICAL\n\n"
        "### Chosen approach\n\n"
        "the change follows the approved plan\n\n"
        "### Decisions\n\n"
        "- D1: the plan takes one decision\n\n"
        "```atelier-steps\n" + "\n".join(lines) + "\n```\n"
    )


def pair_goal(*observations):
    """Return a goal document whose success criteria are SC-1..SC-n with the given observations."""
    block = {
        "areaScope": ["skills/coding/pablo-atelier", "tests/fixtures/pablo-atelier/pr-body"],
        "forbiddenPaths": [],
        "check": {
            "argv": ["python3", "-m", "pytest", "tests/atelier/test_pr_body.py", "-q"],
            "cwd": ".",
            "timeoutMs": 420000,
        },
        "successCriteria": [
            {"id": "SC-" + str(number), "observation": observation}
            for number, observation in enumerate(observations, start=1)
        ],
    }
    return (
        "# Goal\n\n"
        "Goal: the pull request body names the criteria its own steps cover\n\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )


def pair_ledger(rows=None, observations=None, verdicts=None):
    """Return the ledger of a verified run of two repositories: one approved step, one push and one open-pr each.

    `rows` is the (action, covers, seam, repository) of every step of the approved plan,
    `observations` the success criteria of the goal and `verdicts` the (verdict, gate) of
    every target; the fixture's own plan, goal and clean verdict stand when they are None.
    """
    document = ledger()
    heads = {"repo-a": "3" * 40, "repo-b": "4" * 40}
    bases = {"repo-a": "1" * 40, "repo-b": "5" * 40}
    branches = {"repo-a": "atelier/workflow-a", "repo-b": "atelier/workflow-b"}
    steps = rows or (
        ("project the verified ledger into a bounded body", "R10", "S1", "repo-a"),
        ("review the whole plan once and repair it inside the same round", "R11", "S2", "repo-b"),
    )
    document["repos"] = [
        {
            "name": name,
            "dir": "/run/atelier/PR-1/" + name,
            "branch": branches[name],
            "head": heads[name],
        }
        for name in PAIR_REPOSITORIES
    ]
    document["workspaces"] = [
        {"repo": name, "branch": branches[name], "baseCommit": bases[name]}
        for name in PAIR_REPOSITORIES
    ]
    document["approvedPlanText"] = pair_plan(*steps)
    document["request"]["steps"] = [
        {
            "repo": row[3],
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_pr_body.py"],
            "contextPaths": ["tests/atelier/test_pr_body.py"],
        }
        for row in steps
    ]
    if observations is not None:
        document["goalText"] = pair_goal(*observations)
    document["request"]["operations"] = [
        {"kind": "push", "operationId": "P-A", "repo": "repo-a", "remote": "origin"},
        {"kind": "push", "operationId": "P-B", "repo": "repo-b", "remote": "origin"},
        {
            "kind": "open-pr",
            "operationId": "O-A",
            "repo": "repo-a",
            "title": "the bounded pull request body of repo-a",
            "bodyFile": "pr-body-a.md",
        },
        {
            "kind": "open-pr",
            "operationId": "O-B",
            "repo": "repo-b",
            "title": "the bounded pull request body of repo-b",
            "bodyFile": "pr-body-b.md",
        },
    ]
    review = document["review"]
    executed = [
        row
        for row in document["receipts"]
        if isinstance(row.get("operation"), dict) and row["operation"].get("kind") == "push"
    ][-1]
    pushes = []
    revision = document["revision"]
    for index, operation in enumerate(("P-A", "P-B"), start=1):
        receipt = copy_document(executed)
        receipt["requestId"] = "R-" + str(revision + index)
        receipt["revision"] = revision + index
        receipt["state"]["revision"] = revision + index
        receipt["operation"]["operationId"] = operation
        pushes.append(receipt)
    document["receipts"] = [
        row for row in document["receipts"] if row is not executed
    ] + pushes
    document["revision"] = revision + len(pushes)
    gates = verdicts or (("PASS", "clean"), ("PASS", "clean"))
    review["confirms"] = [
        dict(row, repo="repo-a") for row in review["confirms"]
    ]
    review["targets"] = [
        {
            "repo": name,
            "base": bases[name],
            "rangeBase": bases[name],
            "head": heads[name],
            "objective": bases[name] + ".." + heads[name],
            "outDir": "",
            "workDir": None,
            "itemsSha256": review["itemsSha256"],
            "verdict": gates[index][0],
            "counts": dict(review["counts"]),
            "gate": gates[index][1],
        }
        for index, name in enumerate(PAIR_REPOSITORIES)
    ]
    for key in ("workDir", "itemsSha256", "base", "rangeBase", "head", "objective"):
        review[key] = None
    review["verdict"] = next(
        (verdict for verdict in ("BLOCK", "NEEDS WORK") if verdict in [row[0] for row in gates]),
        "PASS",
    )
    review["gate"] = "blocked" if any(row[1] == "blocked" for row in gates) else "clean"
    return reseal(document)


def reseal(document):
    """Return the ledger with every fingerprint recomputed over the bytes it now carries."""
    plan_sha256 = hashlib.sha256(document["approvedPlanText"].encode("utf-8")).hexdigest()
    goal_sha256 = hashlib.sha256(document["goalText"].encode("utf-8")).hexdigest()
    document["approvedPlanSha256"] = plan_sha256
    document["goalSha256"] = goal_sha256
    document["coverageDecision"]["planSha256"] = plan_sha256
    document["coverageDecision"]["goalSha256"] = goal_sha256
    document["requestSha256"] = hashlib.sha256(
        decision.canonical_json(document["request"]).encode("utf-8")
    ).hexdigest()
    return document


def code_of(output):
    """Return the error code one refusal printed, or None when it printed no error document."""
    try:
        data = json.loads(output)
    except ValueError:
        return None
    return data.get("error", {}).get("code") if isinstance(data, dict) else None


def section_of(text, title):
    """Return one section of a rendered body, from its heading to the next one."""
    start = text.index("## " + title)
    end = text.find("\n\n## ", start)
    return text[start:] if end < 0 else text[start:end]


def call(runner, run_dir, *args, environ=None, cwd=None):
    """Run one atelier_machine command with no decision account and return exit code and streams."""
    env = {"PYTHONPATH": str(SCRIPTS)}
    for name in ("SYSTEMONE_BASE_URL", "SYSTEMONE_API_KEY", "SYSTEMONE_MODEL"):
        env[name] = None
    env.update(environ or {})
    result = runner([sys.executable, str(MACHINE), str(run_dir), *args], env=env, cwd=cwd)
    return result.code, result.out, result.err


def store_of(run_dir):
    """Return the hash of every file one run directory holds, keyed by its relative path."""
    entries = {}
    for directory, _, names in os.walk(run_dir):
        for name in names:
            path = os.path.join(directory, name)
            entries[os.path.relpath(path, run_dir)] = hashlib.sha256(read_bytes(path)).hexdigest()
    return entries


def git_tamper_shim(base, state, monkeypatch):
    """A git stand-in that alters the body when the guard reads the remote branch, then runs the real git."""
    real = shutil.which("git")
    assert real is not None, "T88: no git binary on PATH to stand in for"
    directory = os.path.join(base, "git-bin")
    os.makedirs(directory, exist_ok=True)
    body = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            "if [ \"$1\" = \"ls-remote\" ] && [ -e \"$state/tamper-target\" ]; then",
            "  printf \"tampered after the guard\\n\" > \"$(cat \"$state/tamper-target\")\"",
            "  : > \"$state/tampered\"",
            "  rm -f \"$state/tamper-target\"",
            "fi",
            "exec \"" + real + "\" \"$@\"",
            "",
        ]
    )
    shim = os.path.join(directory, "git")
    with open(shim, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(body)
    os.chmod(shim, 0o755)
    monkeypatch.setenv("PATH", directory + os.pathsep + os.environ.get("PATH", ""))


def sealed_body_file(name):
    """Return a ledger whose sealed open-pr operation writes its body at `name`."""
    document = ledger()
    operations = [copy_document(entry) for entry in document["request"]["operations"]]
    for entry in operations:
        if entry["kind"] == "open-pr":
            entry["bodyFile"] = name
    document["request"]["operations"] = operations
    document["requestSha256"] = hashlib.sha256(
        decision.canonical_json(document["request"]).encode("utf-8")
    ).hexdigest()
    return document
