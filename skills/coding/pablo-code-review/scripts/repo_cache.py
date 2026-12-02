"""The temporary clone a pull request review reads: its cache layout, the clone at the expected head, and the cure of a failed git run."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

CACHE_DIRECTORY = "pablo-code-review"
STAGING_PREFIX = ".staging-"
SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
CATEGORIES = (
    ("disk", re.compile(r"no space left|enospc|disk quota|file system full", re.IGNORECASE)),
    (
        "auth",
        re.compile(
            r"could not read username|authentication failed|invalid username or password|permission denied|access denied|403|terminal prompts disabled|could not read from remote repository",
            re.IGNORECASE,
        ),
    ),
    (
        "not_found",
        re.compile(
            r"not found|does not exist|no such file or directory|does not appear to be a git repository|couldn't find remote ref|no such ref",
            re.IGNORECASE,
        ),
    ),
    ("network", re.compile(r"could not resolve host|connection|timed out|ssl|tls|network|unreachable|reset by peer", re.IGNORECASE)),
)
CURED = {
    "auth": "git could not authenticate against the remote",
    "disk": "git ran out of disk space in the cache",
    "not_found": "the remote or the ref does not exist",
    "network": "git could not reach the remote",
    "other": "git failed",
}
ACTION = {"auth": " (check gh auth status and gh auth setup-git)"}


class RepoError(Exception):
    """A git step that could not finish, carrying a message already safe to show."""


def cache_root() -> Path:
    """The directory the clones and the scratch dirs of the skill live under."""
    return Path(tempfile.gettempdir()) / CACHE_DIRECTORY


def as_segment(name: str) -> str:
    """The name as one path segment, or a RepoError naming it."""
    if not SEGMENT.fullmatch(name):
        raise RepoError(f"invalid path segment: {name!r}")
    return name


def repo_dir(host: str, org: str, repo: str, root: Path) -> Path:
    """Where the clone of one repository lives under the cache root."""
    return root / "repos" / as_segment(host) / as_segment(org) / as_segment(repo)


def scratch_dir(work_name: str, root: Path) -> Path:
    """Where the work dir of one review lives under the cache root."""
    return root / "scratch" / as_segment(work_name)


def classify(stderr: str) -> str:
    """The category of a failed git run read from its stderr; anything else is `other`."""
    return next((name for name, pattern in CATEGORIES if pattern.search(stderr)), "other")


def credentials(remote: str) -> tuple[list[str], dict[str, str]]:
    """The git arguments and the environment that carry the gh session of an http remote; a local remote gets neither."""
    scheme = next((name for name in ("https", "http") if remote.startswith(f"{name}://")), None)
    if scheme is None:
        return [], {}
    gh = shutil.which("gh")
    if gh is None:
        raise RepoError("git cannot authenticate without a gh session: gh is not on PATH")
    host = remote.split("://", 1)[1].split("/", 1)[0]
    return (
        ["-c", "credential.helper=", "-c", f'credential.{scheme}://{host}.helper=!"{gh}" auth git-credential'],
        {"GIT_TERMINAL_PROMPT": "0"},
    )


def run(prefix: list[str], env: dict[str, str], args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *prefix, *args], cwd=cwd, env={**os.environ, **env, "LC_ALL": "C", "LANG": "C"}, capture_output=True, text=True, errors="replace")


def failure(done: subprocess.CompletedProcess[str], remote: str, detail: str = "") -> RepoError:
    """The RepoError one failed git run earns: its cured category, the remote it ran against and `detail`, never the raw stderr."""
    category = classify(done.stderr)
    return RepoError(f"{CURED[category]}: {remote}{detail}{ACTION.get(category, '')}")


def kept(path: Path, remote: str, prefix: list[str], env: dict[str, str]) -> bool:
    """Whether `path` holds the clone of exactly `remote`."""
    if not path.is_dir():
        return False
    top = run(prefix, env, ["rev-parse", "--show-toplevel"], path)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != path.resolve():
        return False
    origin = run(prefix, env, ["config", "--get", "remote.origin.url"], path)
    return origin.returncode == 0 and origin.stdout.strip() == remote


def clone(remote: str, path: Path, prefix: list[str], env: dict[str, str]) -> None:
    """Clone the remote shallow into a staging dir beside `path` and swap it in, so a reader never sees a half clone."""
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=path.parent))
    done = run(prefix, env, ["clone", "--depth", "1", "--no-tags", remote, str(staging)])
    if done.returncode != 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise failure(done, remote)
    try:
        os.replace(staging, path)
    except OSError as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise RepoError(f"another prepare is cloning {path}; retry") from error


def ensure_head(remote: str, path: Path, ref: str, expected_sha: str) -> Path:
    """Leave the clone at `path` detached on `expected_sha`, fetched from `remote`, cloning it first when it is missing or foreign."""
    prefix, env = credentials(remote)
    if not kept(path, remote, prefix, env):
        shutil.rmtree(path, ignore_errors=True)
        clone(remote, path, prefix, env)
    fetched = run(prefix, env, ["fetch", "--depth", "1", "--no-tags", "origin", ref], path)
    if fetched.returncode != 0:
        raise failure(fetched, remote, f" (ref {ref})")
    head = run(prefix, env, ["rev-parse", "FETCH_HEAD"], path)
    if head.returncode != 0:
        raise failure(head, remote, f" (expected {expected_sha})")
    if head.stdout.strip() != expected_sha:
        raise RepoError(f"the PR moved while preparing: fetched {head.stdout.strip()}, expected {expected_sha}")
    done = run(prefix, env, ["checkout", "--detach", "--quiet", expected_sha], path)
    if done.returncode != 0:
        raise failure(done, remote)
    return path
