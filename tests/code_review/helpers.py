"""Helpers for the cases that drive the pablo-code-review scripts."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from support.cli import Result
from support.paths import FIX, ROOT
from support.trees import write_files

SCRIPTS = ROOT / "skills" / "coding" / "pablo-code-review" / "scripts"
CODE_REVIEW = SCRIPTS / "code_review.py"
FIXTURES = FIX / "pablo-code-review"
REPORTS = FIXTURES / "reports"
QA_REPORTS = REPORTS / "code-qa"
HISTORY = FIXTURES / "pipeline" / "history-records.json"
GH_BIN = FIXTURES / "gh" / "bin"
AGENTS = ("code-reviewer", "code-qa", "tests-reviewer")
CACHE_DIRECTORY = "pablo-code-review"

# One identity and one date for every commit of these cases.
GIT_OPTIONS = ("-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false")
GIT_DATE = "2024-01-01T00:00:00Z"


def argv(*args):
    """The command that runs code_review.py with `args`."""
    return [sys.executable, str(CODE_REVIEW), *[str(arg) for arg in args]]


def code_review(run, *args, cwd=None, env=None):
    """Run one code_review command through the case's runner."""
    return run(argv(*args), cwd=cwd, env=env)


def spy_spawn(monkeypatch):
    """Record the argv of every subprocess.run call the case makes, forwarding it to the original."""
    spawned = []
    original = subprocess.run

    def spy(argv, *args, **kwargs):
        spawned.append([str(part) for part in argv])
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    return spawned


def output(result):
    """What one run wrote, both streams together, as `$( ... 2>&1)` captures it."""
    return (result.out + result.err).strip()


def document(path):
    """The JSON document at `path`."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parsed(result):
    """The parsed report one parse run wrote to stdout."""
    return json.loads(result.out)


def record(doc, key):
    """The record one parsed report holds under `key`, or None."""
    found = [item for item in doc["records"] if item["key"] == key]
    return found[0] if found else None


def field_of(doc, key, name):
    """The value one label of a record's field list carries, or None."""
    return dict(record(doc, key)["fields"]).get(name)


def add_history(work):
    """Append the gaps of a round collected before code-qa lost its Integration Coverage section to <work>/records.json, in collect's order."""
    sys.path.insert(0, str(SCRIPTS))
    import review_model

    path = Path(work) / "records.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    merged = review_model.ordered(tuple(review_model.record_of(item) for item in doc["records"] + history["records"]))
    doc["records"] = [asdict(item) for item in merged]
    path.write_text(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def manifest_field(work, key):
    """The value one key of a round's manifest holds."""
    return document(Path(work) / "manifest.json")[key]


def dispatch_text(work, agent):
    """The dispatch one reporting agent gets in a round."""
    return (Path(work) / "dispatch" / f"{agent}.txt").read_text(encoding="utf-8")


def digest(path):
    """The hex sha256 of one file's bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def realpath(path):
    """The absolute path the script resolves a file to in the dispatch it writes."""
    return os.path.realpath(path)


def scratch_dir(name, tmp=None):
    """The scratch dir of one round, under the cache root of the temp dir the case runs in."""
    return Path(tempfile.gettempdir() if tmp is None else tmp) / CACHE_DIRECTORY / "scratch" / name


def edited(source, edit):
    """The text of `source` after `edit` transforms it."""
    return edit(Path(source).read_text(encoding="utf-8"))


def without_lines(text, prefix):
    """The text with every line that starts with `prefix` removed."""
    return "".join(line for line in text.splitlines(True) if not line.startswith(prefix))


def git(path, *args):
    """Run one git command in `path` under the fixed identity and date of these cases and return its stdout."""
    environment = dict(os.environ)
    environment["GIT_AUTHOR_DATE"] = GIT_DATE
    environment["GIT_COMMITTER_DATE"] = GIT_DATE
    completed = subprocess.run(
        ["git", "-C", str(path), *GIT_OPTIONS, *args],
        capture_output=True,
        text=True,
        env=environment,
        check=True,
    )
    return completed.stdout


def disable_maintenance(path):
    """Stop git from spawning background maintenance that races with copies of `path`."""
    git(path, "config", "gc.auto", "0")
    git(path, "config", "maintenance.auto", "false")


def commit(path, message):
    """Commit everything under `path` under the fixed identity and date."""
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", message)


def range_repo(path, before, after):
    """A repository at `path` whose `main` holds `before` and whose `feature` holds `after`."""
    path = Path(path)
    write_files(path, before)
    git(path, "init", "-q")
    disable_maintenance(path)
    git(path, "symbolic-ref", "HEAD", "refs/heads/main")
    commit(path, "base")
    git(path, "checkout", "-q", "-b", "feature")
    write_files(path, after)
    commit(path, "change")
    return path


@dataclass(frozen=True)
class Round:
    """One prepared round: the result that built it, its repository, its out dir, its work dir and its scratch dir."""

    result: Result
    repo: Path
    out: Path
    work: Path
    scratch: Path
