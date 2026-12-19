"""Cases for scripts/check_links.py."""

import sys

from support.paths import FIX

SCRIPT = "scripts/check_links.py"


def test_resolvable_links_are_accepted(run):
    """check_links accepts resolvable links"""
    result = run([sys.executable, SCRIPT, "--root", str(FIX / "links" / "valid")])

    assert result.code == 0, str(result)


def test_a_dangling_link_is_rejected(run):
    """check_links rejects a dangling link"""
    result = run([sys.executable, SCRIPT, "--root", str(FIX / "links" / "invalid")])

    assert result.code == 1, str(result)


def test_the_repository_is_accepted(run):
    """check_links accepts this repository"""
    result = run([sys.executable, SCRIPT])

    assert result.code == 0, str(result)
