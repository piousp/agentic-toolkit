"""Cases for scripts/check_overlap.py."""

import sys

from support.paths import FIX
from support.trees import copy_tree, git_commit, git_repo, write_files

SCRIPT = "scripts/check_overlap.py"
OVERLAP = FIX / "overlap"
TREE = OVERLAP / "tree"
CANDIDATE = "skills/demo/demo-a/SKILL.md"
NO_CONFIGURATION = {
    "SYSTEMONE_BASE_URL": None,
    "SYSTEMONE_MODEL": None,
    "SYSTEMONE_API_KEY": None,
}


def judged(run, response, *args, env=None):
    """Run check_overlap.py on the fixture tree with `response` as the saved model answer."""
    argv = [sys.executable, SCRIPT, "--root", str(TREE)]
    if response is not None:
        argv += ["--response-file", str(OVERLAP / response)]
    return run(argv + list(args), env=env)


def test_a_high_overlap_is_reported(run):
    """check_overlap reports a high overlap"""
    result = judged(run, "high.json", CANDIDATE)

    assert result.code == 1, str(result)


def test_distinct_artifacts_are_accepted(run):
    """check_overlap accepts distinct artifacts"""
    result = judged(run, "none.json", CANDIDATE)

    assert result.code == 0, str(result)


def test_the_cost_block_is_printed(run):
    """check_overlap prints the cost block"""
    result = judged(run, "with-cost.json", CANDIDATE)

    assert result.code == 0, str(result)
    assert any(
        line.startswith("check_overlap: cost ") for line in result.out.splitlines()
    ), str(result)


def test_an_exact_tie_reads_as_high(run):
    """check_overlap reads an exact tie as high"""
    result = judged(run, "tie.json", CANDIDATE)

    assert result.code == 1, str(result)


def test_a_maximum_below_the_floor_reads_as_high(run):
    """check_overlap reads a maximum below the floor as high"""
    result = judged(run, "low.json", CANDIDATE)

    assert result.code == 1, str(result)


def test_an_incomplete_response_is_rejected(run):
    """check_overlap rejects an incomplete response"""
    result = judged(run, "missing-answer.json", CANDIDATE)

    assert result.code == 2, str(result)


def test_non_numeric_probabilities_are_rejected(run):
    """check_overlap rejects non-numeric probabilities"""
    result = judged(run, "bad-probability.json", CANDIDATE)

    assert result.code == 2, str(result)


def test_missing_configuration_is_named(run):
    """check_overlap names missing configuration"""
    result = judged(run, None, CANDIDATE, env=NO_CONFIGURATION)

    assert result.code == 2, str(result)


def test_a_path_that_is_not_an_artifact_is_rejected(run):
    """check_overlap rejects a path that is not an artifact"""
    result = judged(run, "high.json", "README.md")

    assert result.code == 2, str(result)


def test_an_unresolvable_base_is_rejected(run):
    """check_overlap rejects an unresolvable base"""
    result = run([sys.executable, SCRIPT, "--added-since", "nosuchref"])

    assert result.code == 2, str(result)


def test_nothing_added_since_head_is_ok(run):
    """check_overlap reports nothing added"""
    result = run([sys.executable, SCRIPT, "--added-since", "HEAD"])

    assert result.code == 0, str(result)


def test_two_sources_of_candidates_are_rejected(run):
    """check_overlap rejects two sources of candidates"""
    result = run(
        [
            sys.executable,
            SCRIPT,
            "--all",
            "skills/general/writing-agent-skills/SKILL.md",
        ]
    )

    assert result.code == 2, str(result)


def test_a_saved_response_for_a_full_audit_is_rejected(run):
    """check_overlap rejects a saved response for a full audit"""
    result = judged(run, "none.json", "--all")

    assert result.code == 2, str(result)


def test_the_artifact_a_commit_added_is_judged(run, tmp_path):
    """check_overlap judges the artifact a commit added"""
    repo = tmp_path / "repo"
    for name in ("demo-a", "demo-b"):
        copy_tree(TREE / "skills" / "demo" / name, repo / "skills" / "demo" / name)
    copy_tree(TREE / "agents", repo / "agents")
    git_repo(repo, {})
    added = repo / "skills" / "demo" / "demo-c"
    copy_tree(repo / "skills" / "demo" / "demo-a", added)
    skill = added / "SKILL.md"
    renamed = skill.read_text(encoding="utf-8").replace("name: demo-a", "name: demo-c", 1)
    write_files(added, {"SKILL.md": renamed})
    git_commit(repo, "add demo-c")

    result = run(
        [
            sys.executable,
            SCRIPT,
            "--root",
            str(repo),
            "--response-file",
            str(OVERLAP / "added.json"),
            "--added-since",
            "HEAD~1",
        ]
    )

    assert result.code == 1, str(result)
