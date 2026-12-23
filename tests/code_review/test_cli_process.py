"""Cases for the process contract of skills/coding/pablo-code-review/scripts/code_review.py."""

from pathlib import Path

from code_review.helpers import CODE_REVIEW, code_review, spy_spawn


def named_cli(spawned):
    """The spawns of `spawned` that name the CLI."""
    return [
        one for one in spawned if any(Path(part).name == CODE_REVIEW.name for part in one)
    ]


def test_a_call_without_a_subcommand_is_exit_2_from_the_interpreter(run, monkeypatch):
    """T12 an interpreter error without a subcommand is exit 2 and names the usage."""
    spawned = spy_spawn(monkeypatch)
    result = code_review(run)
    assert result.code == 2, str(result)
    assert result.err.startswith("usage: code_review.py"), str(result)
    assert len(named_cli(spawned)) == 1, f"spawned {len(spawned)} times: {spawned}"


def test_an_unknown_flag_is_exit_2_from_the_interpreter(run, tmp_path, monkeypatch):
    """T13 an unknown flag of a subcommand is exit 2 and names the flag."""
    spawned = spy_spawn(monkeypatch)
    result = code_review(run, "collect", tmp_path / "work", "--nosuchflag")
    assert result.code == 2, str(result)
    assert "unrecognized arguments: --nosuchflag" in result.err, str(result)
    assert len(named_cli(spawned)) == 1, f"spawned {len(spawned)} times: {spawned}"


def test_a_missing_required_flag_is_exit_2_from_the_interpreter(run, tmp_path, monkeypatch):
    """T14 a missing required flag of a subcommand is exit 2 and names the flag."""
    spawned = spy_spawn(monkeypatch)
    result = code_review(run, "postit", tmp_path / "work")
    assert result.code == 2, str(result)
    assert "the following arguments are required: --selection" in result.err, str(result)
    assert len(named_cli(spawned)) == 1, f"spawned {len(spawned)} times: {spawned}"


def test_the_process_contract_cases_still_spawn_the_cli(run, monkeypatch):
    """T15 a call of this module spawns the CLI as one child process."""
    spawned = spy_spawn(monkeypatch)
    result = code_review(run, "--help")

    assert result.code == 0, str(result)
    assert len(spawned) == 1, f"spawned {len(spawned)} times: {spawned}"
    names = [Path(part).name for part in spawned[0]]
    assert CODE_REVIEW.name in names, str(spawned[0])
