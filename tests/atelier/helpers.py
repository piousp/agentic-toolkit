"""Helpers for the cases that read the pablo-atelier modules and fixtures."""

import importlib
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


def git(root, *args):
    """Run one git command in `root` and return its trimmed stdout."""
    completed = subprocess.run(
        ("git",) + args, cwd=root, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()
