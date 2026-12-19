"""Helpers for the cases that drive the refactor machine from its command line."""

import hashlib
import json
import sys
from pathlib import Path

from support.cli import run_script
from support.paths import FIX, ROOT

MACHINE = ROOT / "skills" / "coding" / "pablo-refactor" / "scripts" / "refactor_machine.py"
FIXTURES = FIX / "pablo-refactor"
STATE_FILE = "refactor-state.json"
CONVENTIONS = FIXTURES / "conventions.json"
DIFF_FILE = FIXTURES / "diff.patch"
CANDIDATES = FIXTURES / "candidates.json"
SELECTION = FIXTURES / "selection.json"
DISPOSITIONS = FIXTURES / "dispositions.json"


def machine(run, artifacts, *args, cwd=None):
    """Run one machine command against an artifacts directory."""
    argv = [sys.executable, str(MACHINE), str(artifacts), *[str(arg) for arg in args]]
    return run(argv, cwd=cwd)


def freeze_diff(
    run, artifacts, *, spec="refactor/2026-01-01", diff=DIFF_FILE, conventions=CONVENTIONS
):
    """Start a diff cycle: seal one diff file under one spec."""
    return machine(
        run,
        artifacts,
        "freeze",
        "--mode",
        "diff",
        "--diff-spec",
        spec,
        "--diff-file",
        diff,
        "--conventions",
        conventions,
    )


def freeze_area(
    run, artifacts, *, granularity="module", target="src", conventions=CONVENTIONS, cwd=None
):
    """Start an area cycle: seal the tracked files under one target."""
    return machine(
        run,
        artifacts,
        "freeze",
        "--mode",
        "area",
        "--granularity",
        granularity,
        "--target",
        target,
        "--conventions",
        conventions,
        cwd=cwd,
    )


def detect(run, artifacts, candidates):
    """Run detect over one candidate block."""
    return machine(run, artifacts, "detect", "--candidates", candidates)


def select(run, artifacts, selection):
    """Run select over one partition."""
    return machine(run, artifacts, "select", "--selection", selection)


def plan(run, artifacts, dispositions):
    """Run plan over one dispositions document."""
    return machine(run, artifacts, "plan", "--dispositions", dispositions)


def seeded(run, artifacts, candidates=CANDIDATES):
    """Freeze a diff cycle and seal one candidate block in it."""
    freeze_diff(run, artifacts)
    detect(run, artifacts, candidates)


def cycle_step(run, artifacts, repo, *args):
    """Run one machine command from `repo` and return the run."""
    return machine(run, artifacts, *args, cwd=repo)


def output(result):
    """Return what one run wrote, both streams together, as `$( ... 2>&1)` captures it."""
    return (result.out + result.err).strip()


def digest(path):
    """Return the hex sha256 of one file's bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def manifest_digest(repo):
    """Return the digest the area branch seals for the tracked files of `repo`.

    The manifest is one `<digest>  <path>` line per tracked file, in byte order,
    and the sealed value is the digest of that text.
    """
    listed = run_script(["git", "-C", str(repo), "ls-files", "--full-name"])
    assert listed.code == 0, str(listed)
    manifest = "".join(
        f"{digest(Path(repo) / name)}  {name}\n"
        for name in sorted(name for name in listed.out.splitlines() if name)
    )
    return hashlib.sha256(manifest.encode("utf-8")).hexdigest()


def document(path):
    """Return the JSON document at `path`."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def halves(path):
    """Return the two halves of a partition, from a selection or a state file.

    The state file keeps the partition the machine recorded under `selection`.
    """
    found = document(path)
    partition = found.get("selection", found)
    return tuple(partition["selected"]), tuple(partition["not_selected"])


def _recorded(path):
    """Return the recorded machine, or None when the file is missing or not JSON."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def state(path):
    """Return the state the file records, or None."""
    return (_recorded(path) or {}).get("state")


def sealed(path):
    """Return the digest of the sealed scope the file records, or None."""
    return (_recorded(path) or {}).get("sealed")


def candidates_seal(path):
    """Return the digest of the sealed candidate block the file records, or None."""
    return (_recorded(path) or {}).get("candidates_seal")


def rows(path):
    """Return the disposition rows the file records, or None."""
    return (_recorded(path) or {}).get("dispositions")
