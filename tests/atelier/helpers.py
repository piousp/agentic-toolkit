"""Helpers for the cases that read the pablo-atelier modules and fixtures."""

import hashlib
import importlib
import json
import os
import re
import subprocess
import sys

from support.paths import FIX, ROOT

SCRIPTS = ROOT / "skills" / "coding" / "pablo-atelier" / "scripts"
FIXTURES = FIX / "pablo-atelier"


def script(name):
    """Return one atelier module, imported with its scripts directory on sys.path."""
    directory = str(SCRIPTS)
    if directory not in sys.path:
        sys.path.insert(0, directory)
    return importlib.import_module(name)


def plan_declaring(plan_bytes, steps):
    """Return the plan document whose step lines declare the paths each of them hands over."""
    head, rest = plan_bytes.decode("utf-8").split("```atelier-steps\n", 1)
    block, tail = rest.split("```", 1)
    lines = [line for line in block.splitlines() if line.strip() != ""]
    filled = [
        re.sub(
            " \u2014 where: .+? \u2014 covers: ",
            " \u2014 where: " + ", ".join(paths) + " \u2014 covers: ",
            line,
        )
        for line, paths in zip(lines, steps)
    ]
    return (head + "```atelier-steps\n" + "\n".join(filled) + "\n```" + tail).encode("utf-8")


def declared_paths(plan_bytes):
    """Return the path list every step line of one plan declares in its where slot."""
    head, rest = plan_bytes.decode("utf-8").split("```atelier-steps\n", 1)
    block = rest.split("```", 1)[0]
    declared = []
    for line in block.splitlines():
        matched = re.search(" \u2014 where: (.+?) \u2014 covers: ", line)
        if matched is None:
            continue
        declared.append(
            tuple(
                re.sub(":[0-9]+$", "", entry)
                for entry in matched.group(1).split(", ")
            )
        )
    return tuple(declared)


def fixture(name):
    """Return the text of one fixture document of the skill."""
    return (FIXTURES / name).read_text(encoding="utf-8")


def staged_plan(run_dir, plan_bytes):
    """Write one plan at the sealed plan path of a run directory and return that path."""
    path = os.path.join(run_dir, "staging", "plan", "plan.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(plan_bytes)
    return path


def git(root, *args):
    """Run one git command in `root` and return its trimmed stdout."""
    completed = subprocess.run(
        ("git",) + args, cwd=root, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def certificate_document(base_commit, rows):
    """Return a certificate statement in the key layout `tdd_certificate.py certify` writes."""
    return {
        "_type": "https://in-toto.io/Statement/v1",
        "predicate": {
            "baseCommit": base_commit,
            "command": "python3 -m pytest -q",
            "cwd": ".",
            "green": {"exitCode": 0, "failed": 0, "passed": 1, "skipped": 0, "total": 1},
            "red": {"exitCode": 1},
            "testFile": rows[0][0] if rows else "",
            "testId": "case",
        },
        "predicateType": "pablo-tdd-certificate/v1",
        "subject": [
            {"digest": {"sha256": digest}, "name": name} for name, digest in rows
        ],
    }


def tree_subject_rows(root, base_head, excluded=()):
    """Return the (name, sha256) rows of every file that differs from `base_head` or is untracked."""
    changed = git(root, "diff", "--name-only", base_head).splitlines()
    untracked = git(root, "ls-files", "--others", "--exclude-standard").splitlines()
    rows = []
    for name in sorted(set(changed + untracked)):
        path = os.path.join(root, name)
        if not os.path.isfile(path) or os.path.abspath(path) in excluded:
            continue
        with open(path, "rb") as handle:
            rows.append((name, hashlib.sha256(handle.read()).hexdigest()))
    return rows


def stage_certificates(run_dir):
    """Write a valid certificate from the current tree at every sealed certificate path of the open attempt."""
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    attempt = document.get("attempt")
    if not isinstance(attempt, dict) or not isinstance(attempt.get("steps"), list):
        return ()
    directories = {repo["name"]: repo["dir"] for repo in document.get("repos", [])}
    sealed = [
        (step, step["staging"]["certificate"])
        for step in attempt["steps"]
        if isinstance(step.get("staging"), dict) and "certificate" in step["staging"]
    ]
    excluded = {path for _, path in sealed}
    written = []
    for step, path in sealed:
        name = step.get("repo") or next(iter(directories))
        base_head = (attempt.get("baseHeads") or {}).get(name, attempt.get("baseHead"))
        rows = tree_subject_rows(directories[name], base_head, excluded)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(certificate_document(base_head, rows), handle, sort_keys=True)
        written.append(path)
    return tuple(written)
