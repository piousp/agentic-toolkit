"""Helpers for the cases that run the repository's scripts as subprocesses."""

import io
import os
import signal
import subprocess
import sys
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path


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


def run_script(argv, *, cwd=None, env=None, tmp=None, timeout=120, in_process=False):
    """Run <argv> and return its exit code and captured streams.

    `env` extends the inherited environment and a value of None removes the key.
    `tmp` is the directory TMPDIR, TEMP and TMP point at.
    `in_process` dispatches argv[1], already imported, inside this process.
    """
    environment = _environment(env, tmp)
    if in_process:
        return _run_in_process(argv, environment, cwd, timeout)
    return _run_subprocess(argv, environment, cwd, timeout)


def _environment(env, tmp):
    """Return the environment both branches run with."""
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
    return environment


def _run_subprocess(argv, environment, cwd, timeout):
    """Run <argv> as a child process and return its result."""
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


def _run_in_process(argv, environment, cwd, timeout):
    """Run the imported script argv[1] inside this process."""
    module = _module_of(argv, cwd)
    out, err = io.StringIO(), io.StringIO()
    with (
        _environ(environment),
        _directory(cwd),
        _deadline(timeout, argv),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        try:
            status = module.main(argv[2:])
        except SystemExit as exited:
            status = exited.code
        code = _status(status, err)
    return Result(code, out.getvalue(), err.getvalue())


@contextmanager
def _environ(environment):
    """Apply one environment to os.environ and restore it afterwards."""
    previous = dict(os.environ)
    os.environ.clear()
    os.environ.update(environment)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(previous)


@contextmanager
def _directory(cwd):
    """Change to cwd for the call and restore the previous directory."""
    if cwd is None:
        yield
        return
    previous = Path.cwd()
    os.chdir(cwd)
    try:
        yield
    finally:
        os.chdir(previous)


@contextmanager
def _deadline(timeout, argv):
    """Fail the call with the timeout message when it outlives timeout."""
    alarm = getattr(signal, "SIGALRM", None)
    assert alarm is not None and hasattr(signal, "setitimer"), (
        f"cannot guard the timeout of {list(argv)}: SIGALRM is unavailable"
    )

    def expire(signum, frame):
        raise AssertionError(f"timed out after {timeout}s: {list(argv)}")

    previous = signal.signal(alarm, expire)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(alarm, previous)


def _status(value, err):
    """Return the exit code of one in-process status value."""
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    err.write(f"{value}\n")
    return 1


def _module_of(argv, cwd):
    """Return the imported module whose file is argv[1]."""
    script = Path(argv[1])
    if not script.is_absolute():
        script = Path(cwd or ".") / script
    module = sys.modules.get(script.stem)
    assert module is not None and getattr(module, "__file__", None), (
        f"{argv[1]} is not an imported module: {list(argv)}"
    )
    assert Path(module.__file__).resolve() == script.resolve(), (
        f"{argv[1]} is not the script of module {script.stem}: {list(argv)}"
    )
    return module
