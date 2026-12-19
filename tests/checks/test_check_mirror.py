"""Cases for scripts/check_mirror.py."""

import sys

from support.paths import FIX

SCRIPT = "scripts/check_mirror.py"


def mirrored(run, fixture):
    """Run check_mirror.py against one fixture pair."""
    return run(
        [
            sys.executable,
            SCRIPT,
            "--en",
            str(FIX / "mirror" / fixture / "PROMPT.md"),
            "--es",
            str(FIX / "mirror" / fixture / "PROMPT.es.md"),
        ]
    )


def test_two_mirrored_prompts_are_accepted(run):
    """check_mirror accepts two mirrored prompts"""
    result = mirrored(run, "valid")

    assert result.code == 0, str(result)


def test_a_drifted_pair_is_rejected(run):
    """check_mirror rejects a drifted pair"""
    result = mirrored(run, "invalid")

    assert result.code == 1, str(result)


def test_the_repository_is_accepted(run):
    """check_mirror accepts this repository"""
    result = run([sys.executable, SCRIPT])

    assert result.code == 0, str(result)
