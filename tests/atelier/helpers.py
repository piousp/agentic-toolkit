"""Helpers for the cases that read the pablo-atelier modules and fixtures."""

import importlib
import os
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
