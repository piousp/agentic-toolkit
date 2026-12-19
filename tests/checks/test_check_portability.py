"""Cases for scripts/check_portability.sh."""

from support.paths import FIX

SCRIPT = "scripts/check_portability.sh"


def test_a_violation_is_rejected(run):
    """check_portability rejects violations"""
    result = run(["bash", SCRIPT, str(FIX / "pii" / "sample.txt")])

    assert result.code == 1, str(result)


def test_a_clean_file_is_accepted(run):
    """check_portability accepts a clean file"""
    result = run(["bash", SCRIPT, str(FIX / "clean.txt")])

    assert result.code == 0, str(result)


def test_the_repository_is_accepted(run):
    """check_portability accepts the repository"""
    result = run(["bash", SCRIPT])

    assert result.code == 0, str(result)
