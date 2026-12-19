"""Tests for the subprocess runner the other cases drive."""

import os
import sys
from pathlib import Path

import pytest
from support.paths import ROOT


def test_result_keeps_stdout_and_stderr_apart(run):
    result = run(
        [
            sys.executable,
            "-c",
            "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)",
        ]
    )

    assert result.code == 3, str(result)
    assert result.out.strip() == "out", str(result)
    assert result.err.strip() == "err", str(result)


def test_env_none_removes_the_variable(run, monkeypatch):
    monkeypatch.setenv("CI", "1")

    result = run(
        [
            sys.executable,
            "-c",
            "import os; print('present' if 'CI' in os.environ else 'absent')",
        ],
        env={"CI": None},
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == "absent", str(result)


def test_child_tempdir_stays_under_tmp_path(run, tmp_path, monkeypatch):
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(name, str(tmp_path / "inherited"))

    result = run(
        [sys.executable, "-c", "import tempfile; print(tempfile.gettempdir())"]
    )

    assert result.code == 0, str(result)
    assert Path(result.out.strip()) == tmp_path, str(result)


def test_default_cwd_is_the_repository_root(run, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    result = run(
        [sys.executable, "-c", "import os; print(os.path.realpath(os.getcwd()))"]
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == str(ROOT), str(result)


def test_a_hang_is_reported_with_its_argv(run, tmp_path):
    pidfile = tmp_path / "child.pid"
    argv = [
        sys.executable,
        "-c",
        "import os, pathlib, time; "
        f"pathlib.Path({str(pidfile)!r}).write_text(str(os.getpid())); "
        "time.sleep(5)",
    ]

    with pytest.raises(AssertionError) as caught:
        run(argv, timeout=0.2)

    assert str(argv) in str(caught.value), str(caught.value)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


def test_no_bytecode_is_written_under_the_tree(run, monkeypatch):
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)

    result = run([sys.executable, "-c", "import sys; print(sys.dont_write_bytecode)"])

    assert result.code == 0, str(result)
    assert result.out.strip() == "True", str(result)
