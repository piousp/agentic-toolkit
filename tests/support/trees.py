"""Helpers for the cases that work on a copy of a tree."""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Mapping

# One identity and one date for every commit, so a repository reads the same on
# any machine and at any time.
GIT_OPTIONS = ("-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false")
GIT_DATE = "2020-01-01T00:00:00+0000"


def copy_tree(src: Path, dst: Path) -> Path:
    """Copy the file or directory at `src` to `dst` and return `dst`.

    `dst` is created when it is missing, and the content of every entry is
    copied as it is: a symbolic link becomes the file it points at.
    """
    src = Path(src)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copyfile(src, dst)
    return dst


def write_files(path: Path, files: Mapping[str, str], *, append: bool = False) -> None:
    """Write every entry of `files`, relative path to text, under `path`.

    The directories a path needs are created, and `append` adds to the file
    instead of replacing it.
    """
    for name, text in files.items():
        target = Path(path) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a" if append else "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)


def git_repo(path: Path, files: Mapping[str, str], *, message: str = "base") -> Path:
    """Create a git repository at `path` holding `files` in one commit and return `path`."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    write_files(path, files)
    _git(path, "init", "-q", "-b", "main")
    disable_maintenance(path)
    git_commit(path, message)
    return path


def git_commit(path: Path, message: str) -> None:
    """Commit everything under `path` under the fixed identity and date."""
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", message)


def disable_maintenance(path: Path) -> None:
    """Stop git from spawning background maintenance that races with copies of `path`."""
    _git(path, "config", "gc.auto", "0")
    _git(path, "config", "maintenance.auto", "false")


def git_head(path: Path) -> str:
    """Return the commit id HEAD names in the repository at `path`."""
    return _git(path, "rev-parse", "HEAD")


def _git(path: Path, *args: str) -> str:
    """Run one git command in `path` and return its stripped stdout."""
    environment = dict(os.environ)
    environment["GIT_AUTHOR_DATE"] = GIT_DATE
    environment["GIT_COMMITTER_DATE"] = GIT_DATE
    completed = subprocess.run(
        ["git", "-C", str(path)] + list(GIT_OPTIONS) + list(args),
        capture_output=True,
        text=True,
        env=environment,
        check=True,
    )
    return completed.stdout.strip()
