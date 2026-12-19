"""Helpers for the cases that run the repository's scripts as subprocesses."""

import os
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Result:
    """One run's exit code and the two streams it wrote."""

    code: int
    out: str
    err: str

    def __str__(self):
        return (
            f"exit {self.code}\n"
            f"-- stdout --\n{self.out}\n"
            f"-- stderr --\n{self.err}"
        )


def run_script(argv, *, cwd=None, env=None, tmp=None, timeout=120):
    """Run <argv> and return its exit code and captured streams.

    `env` extends the inherited environment and a value of None removes the key.
    `tmp` is the directory TMPDIR, TEMP and TMP point at.
    """
    environment = dict(os.environ)
    for key, value in (env or {}).items():
        if value is None:
            environment.pop(key, None)
        else:
            environment[key] = value
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    if tmp is not None:
        for key in ("TMPDIR", "TEMP", "TMP"):
            environment[key] = str(tmp)
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            env=environment,
            cwd=cwd,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as expired:
        raise AssertionError(
            f"timed out after {timeout}s: {list(argv)}"
        ) from expired
    except OSError as error:
        raise AssertionError(f"cannot run {list(argv)}: {error}") from error
    return Result(completed.returncode, completed.stdout, completed.stderr)
