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


def open_run(document, base=None, items=None):
    """A run directory holding the ledger, its frozen configuration and the items.json it links."""
    run = base or tempfile.mkdtemp(prefix="atelier-pr-body-")
    os.makedirs(run, exist_ok=True)
    shutil.copyfile(os.path.join(FIXTURE, "config.json"), os.path.join(run, "config.json"))
    work = os.path.join(run, "review", "round-2")
    os.makedirs(work, exist_ok=True)
    source = items if items is not None else read_bytes(os.path.join(FIXTURE, "items.json"))
    with open(os.path.join(work, "items.json"), "wb") as handle:
        handle.write(source)
    document = copy_document(document)
    document["review"]["workDir"] = work
    write_json(os.path.join(run, "run.json"), document)
    return run


def bundle(run):
    """Return the evidence bundle of one prepared run: its document and the bytes it links."""
    with open(os.path.join(run, "run.json"), encoding="utf-8") as handle:
        document = json.load(handle)
    linked = document["review"]["itemsSha256"]
    work = document["review"]["workDir"]
    return pr_body.EvidenceBundle(document, {linked: read_bytes(os.path.join(work, "items.json"))})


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
