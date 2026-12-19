"""Cases for scripts/check_repo.py."""

import sys

from support.paths import FIX

SCRIPT = "scripts/check_repo.py"


def check_repo(run, fixture):
    """Run check_repo.py against one fixture tree."""
    return run([sys.executable, SCRIPT, "--root", str(FIX / fixture)])


def test_valid_fixtures_are_accepted(run):
    """check_repo accepts valid fixtures"""
    result = check_repo(run, "valid")

    assert result.code == 0, str(result)


def test_broken_fixtures_are_rejected(run):
    """check_repo rejects broken fixtures"""
    result = check_repo(run, "invalid")

    assert result.code == 1, str(result)


def test_a_summary_too_long_for_the_index_is_rejected(run):
    """check_repo rejects a summary too long for the index"""
    result = check_repo(run, "summary-bad")

    assert result.code == 1, str(result)


def test_frontmatter_that_is_not_valid_yaml_is_rejected(run):
    """check_repo rejects frontmatter that is not valid YAML"""
    result = check_repo(run, "yaml-bad")

    assert result.code == 1, str(result)


def test_a_dangling_skill_reference_is_rejected(run):
    """check_repo rejects a dangling skill reference"""
    result = check_repo(run, "refs-bad")

    assert result.code == 1, str(result)
