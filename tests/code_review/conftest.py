"""Fixtures shared by the cases of pablo-code-review."""

import os

import pytest

from code_review.helpers import CODE_REVIEW, GH_BIN, SCRIPTS, Round, argv, range_repo, scratch_dir
from support.cli import run_script, script
from support.trees import copy_tree

ROUND_NAME = "widget-main..feature-r1.work"

script(CODE_REVIEW)


@pytest.fixture(scope="session")
def prepared_repo(tmp_path_factory):
    """The repository the cases read: `main` holds the base and `feature` the change, and it never changes."""
    root = tmp_path_factory.mktemp("code-review-repo")
    return range_repo(
        root / "widget",
        {"src/a.ts": "export const a = 1;\n"},
        {"src/a.ts": "export const a = 2;\n"},
    )


@pytest.fixture
def repo_copy(prepared_repo, tmp_path):
    """Return a factory of copies of the session repository inside the case's tmp_path."""

    def copy(name="widget"):
        return copy_tree(prepared_repo, tmp_path / name)

    return copy


@pytest.fixture(scope="session")
def prepared_round(prepared_repo, tmp_path_factory):
    """The gold round the cases read: one `prepare main..feature` of the session repository, never mutated."""
    root = tmp_path_factory.mktemp("code-review-round")
    out = root / "out"
    result = run_script(argv("prepare", "main..feature", "--out-dir", out), cwd=prepared_repo, tmp=root)
    assert result.code == 0, str(result)
    return Round(
        result=result,
        repo=prepared_repo,
        out=out,
        work=out / ROUND_NAME,
        scratch=scratch_dir(ROUND_NAME, root),
    )


@pytest.fixture
def round_copy(prepared_round, tmp_path):
    """Return a factory of copies of the session round's work dir inside the case's tmp_path."""

    def copy(name=None):
        return copy_tree(prepared_round.work, tmp_path / (name or prepared_round.work.name))

    return copy


@pytest.fixture
def gh_bin(tmp_path, monkeypatch):
    """The directory holding the fake gh, first on PATH for the cases that drive it."""
    directory = copy_tree(GH_BIN, tmp_path / "gh-bin")
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ.get('PATH', '')}")
    return directory


@pytest.fixture
def cr_scripts(monkeypatch):
    """The scripts directory of the skill, on sys.path for the cases that import its modules."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return SCRIPTS
