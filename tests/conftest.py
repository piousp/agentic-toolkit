"""Fixtures shared by the test suite."""

import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support.cli import run_script
from support.paths import FIX, ROOT


@pytest.fixture(autouse=True)
def tempdirs(tmp_path, monkeypatch):
    """Point the temp-dir variables at tmp_path for in-process imports."""
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(name, str(tmp_path))


@pytest.fixture
def run(request, tmp_path):
    """Return a runner bound to the repository root and the case's tmp_path."""
    marker = request.node.get_closest_marker("in_process")

    def runner(argv, *, cwd=None, env=None, tmp=None, timeout=120):
        return run_script(
            argv,
            cwd=ROOT if cwd is None else cwd,
            env=env,
            tmp=tmp_path if tmp is None else tmp,
            timeout=timeout,
            in_process=bool(marker),
        )

    return runner


def pytest_collection_modifyitems(config, items):
    """Skip the cases whose external tool is not installed."""
    missing = {
        "node": shutil.which("node") is None,
        "pwsh": shutil.which("pwsh") is None and "CI" not in os.environ,
    }
    for marker, absent in missing.items():
        if not absent:
            continue
        skip = pytest.mark.skip(reason=f"{marker} is not on PATH")
        for item in items:
            if marker in item.keywords:
                item.add_marker(skip)
