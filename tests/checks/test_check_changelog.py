"""Cases for scripts/check_changelog.py."""

import sys

import pytest

from support.paths import FIX

SCRIPT = "scripts/check_changelog.py"
INVALID = sorted(
    path.name for path in (FIX / "changelog" / "invalid").iterdir() if path.is_dir()
)


def test_a_valid_changelog_is_accepted(run):
    """check_changelog accepts a valid changelog"""
    result = run([sys.executable, SCRIPT, "--root", str(FIX / "changelog" / "valid")])

    assert result.code == 0, str(result)


@pytest.mark.parametrize(
    "case",
    INVALID,
    ids=[f"check_changelog rejects {name}" for name in INVALID],
)
def test_a_changelog_that_breaks_the_rules_is_rejected(run, case):
    """check_changelog rejects a changelog that breaks the rules"""
    root = FIX / "changelog" / "invalid" / case
    result = run([sys.executable, SCRIPT, "--root", str(root)])

    assert result.code == 1, str(result)


def test_a_changelog_without_the_preamble_is_rejected(run):
    """check_changelog rejects a changelog whose preamble misses both lines"""
    root = FIX / "changelog" / "invalid" / "no-preamble"
    result = run([sys.executable, SCRIPT, "--root", str(root)])

    assert result.code == 1, str(result)
    assert "preamble line missing" in result.out, str(result)
    assert result.out.count("preamble line missing") == 2, str(result)


def test_the_repository_is_accepted(run):
    """check_changelog accepts this repository"""
    result = run([sys.executable, SCRIPT])

    assert result.code == 0, str(result)
