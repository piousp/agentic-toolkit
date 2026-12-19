"""Cases for scripts/gen_index.py."""

import sys

import pytest

from support.paths import ROOT
from support.trees import copy_tree

SCRIPT = "scripts/gen_index.py"
PROSE = "\nA file may mention <!-- GENERATED:BEGIN --> in prose.\n"
INDEX_ENTRIES = ("AGENTS.md", "README.md", "scripts", "skills", "agents", "mcps")


@pytest.fixture
def prose_tree(tmp_path):
    """Return a copy of the repository whose AGENTS.md talks about the markers in prose."""
    tree = tmp_path / "tree"
    for entry in INDEX_ENTRIES:
        copy_tree(ROOT / entry, tree / entry)
    with (tree / "AGENTS.md").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(PROSE)
    return tree


def test_the_index_matches_the_tree(run):
    """gen_index agrees with the tree"""
    result = run([sys.executable, SCRIPT, "--check"])

    assert result.code == 0, str(result)


def test_markers_in_prose_are_ignored(run, prose_tree):
    """gen_index ignores markers in prose"""
    result = run([sys.executable, SCRIPT, "--root", str(prose_tree)])

    assert result.code == 0, str(result)


def test_the_generated_region_survives_prose(run, prose_tree):
    """gen_index kept the real region"""
    result = run([sys.executable, SCRIPT, "--root", str(prose_tree)])

    assert result.code == 0, str(result)
    lines = (prose_tree / "AGENTS.md").read_text(encoding="utf-8").splitlines()
    assert "- `agents/research/scout/AGENT.md`" in lines, str(result)
