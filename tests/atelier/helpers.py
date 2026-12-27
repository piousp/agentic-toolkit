"""Helpers for the cases that read the pablo-atelier modules and fixtures."""

import importlib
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
