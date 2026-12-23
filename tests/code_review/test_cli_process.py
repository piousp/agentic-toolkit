"""Cases for the process contract of skills/coding/pablo-code-review/scripts/code_review.py."""

import subprocess
from pathlib import Path

from code_review.helpers import CODE_REVIEW, code_review


def test_a_call_without_a_subcommand_is_exit_2_from_the_interpreter(run):
    """T12 an interpreter error without a subcommand is exit 2 and names the usage."""
    result = code_review(run)
    assert result.code == 2, str(result)
    assert result.err.startswith("usage: code_review.py"), str(result)


def test_an_unknown_flag_is_exit_2_from_the_interpreter(run, tmp_path):
    """T13 an unknown flag of a subcommand is exit 2 and names the flag."""
    result = code_review(run, "collect", tmp_path / "work", "--nosuchflag")
    assert result.code == 2, str(result)
    assert "unrecognized arguments: --nosuchflag" in result.err, str(result)


def test_a_missing_required_flag_is_exit_2_from_the_interpreter(run, tmp_path):
    """T14 a missing required flag of a subcommand is exit 2 and names the flag."""
    result = code_review(run, "postit", tmp_path / "work")
    assert result.code == 2, str(result)
    assert "the following arguments are required: --selection" in result.err, str(result)


def test_the_process_contract_cases_still_spawn_the_cli(run, monkeypatch):
    """T15 a call of this module spawns the CLI as one child process."""
    spawned = []
    original = subprocess.run

    def spy(argv, *args, **kwargs):
        spawned.append(list(argv))
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    result = code_review(run, "--help")

    assert result.code == 0, str(result)
    assert len(spawned) == 1, f"spawned {len(spawned)} times: {spawned}"
    names = [Path(part).name for part in spawned[0]]
    assert CODE_REVIEW.name in names, str(spawned[0])
