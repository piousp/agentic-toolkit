"""Cases for scripts/check_report_contract.py."""

import sys

from support.paths import FIX

SCRIPT = "scripts/check_report_contract.py"
RC = FIX / "report-contract"


def report(run, *args):
    """Run check_report_contract.py with `args` and return the result and both streams joined."""
    result = run([sys.executable, SCRIPT, *args])
    return result, result.out + result.err


def test_three_identical_blocks_are_accepted(run):
    """check_report_contract: accepts three identical blocks"""
    result, output = report(run, "--root", str(RC / "valid"))

    assert result.code == 0, str(result)
    assert "check_report_contract: ok (3 files)" in output, str(result)


def test_a_one_character_drift_is_rejected(run):
    """check_report_contract: rejects a one-character drift"""
    result, output = report(run, "--root", str(RC / "drift"))

    assert result.code == 1, str(result)
    assert "agents/coding/tests-reviewer/AGENT.md" in output, str(result)


def test_a_missing_begin_marker_is_rejected(run):
    """check_report_contract: rejects a missing BEGIN"""
    result, output = report(run, "--root", str(RC / "no-begin"))

    assert result.code == 1, str(result)
    assert "agents/coding/code-qa/AGENT.md" in output, str(result)


def test_end_before_begin_is_rejected(run):
    """check_report_contract: rejects END before BEGIN"""
    result, _ = report(run, "--root", str(RC / "reversed"))

    assert result.code == 1, str(result)


def test_a_repeated_begin_marker_is_rejected(run):
    """check_report_contract: rejects a repeated BEGIN"""
    result, _ = report(run, "--root", str(RC / "twice"))

    assert result.code == 1, str(result)


def test_the_repository_is_accepted(run):
    """check_report_contract: accepts this repository"""
    result, output = report(run)

    assert result.code == 0, str(result)
    assert "check_report_contract: ok (3 files)" in output, str(result)


def test_a_missing_agent_file_is_an_environment_error(run):
    """check_report_contract: a missing AGENT.md is an environment error"""
    result, _ = report(run, "--root", str(RC / "missing-file"))

    assert result.code == 2, str(result)


def test_a_root_that_is_not_a_directory_is_an_environment_error(run, tmp_path):
    """check_report_contract: a root that is not a directory is an environment error"""
    result, _ = report(run, "--root", str(tmp_path / "none"))

    assert result.code == 2, str(result)
