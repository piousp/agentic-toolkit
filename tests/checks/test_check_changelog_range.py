"""Cases for scripts/check_changelog.py --base."""

import sys

from support.trees import git_commit, git_head, git_repo, write_files

SCRIPT = "scripts/check_changelog.py"
CHANGELOG = (
    "# Changelog\n"
    "\n"
    "Notable changes, newest first, one block per date.\n"
    "\n"
    "## 2026-12-14\n"
    "\n"
    "### Added\n"
    "\n"
    "- `docs/base.md`: the base of the range.\n"
)
BASE = {"CHANGELOG.md": CHANGELOG, "docs/base.md": "the base of the range\n"}
ENTRY = "- `notes/today.md`: the note the range adds.\n"
MALFORMED = "- the second note is recorded here without a path.\n"
DESCRIPTION_ENTRY = "- `docs/base.md`: the change mentions `notes/today.md` in its description.\n"
DIRECTORY_ENTRY = "- `tests/fixtures/yaml-bad/`: the fixture the range grows.\n"
WANT = "check_changelog: cannot read the range nosuchref...HEAD\n"


def report(run, repo, *extra):
    """Run check_changelog.py against `repo` and return the result and both streams joined."""
    result = run([sys.executable, SCRIPT, "--root", str(repo), *extra])
    return result, result.out + result.err


def test_a_changed_path_with_no_entry_in_the_range_is_reported(run, tmp_path):
    """check_changelog fails when a changed path has no entry in the range"""
    repo = git_repo(tmp_path / "repo", BASE)
    base_ref = git_head(repo)

    write_files(repo, {"notes/today.md": "the note of the range\n"})
    git_commit(repo, "a change with no entry")
    result, _ = report(run, repo)
    assert result.code == 0, str(result)
    result, output = report(run, repo, "--base", base_ref)
    assert "notes/today.md" in output, str(result)
    assert result.code == 1, str(result)

    write_files(repo, {"CHANGELOG.md": ENTRY}, append=True)
    git_commit(repo, "record the change")
    result, _ = report(run, repo, "--base", base_ref)
    assert result.code == 0, str(result)

    write_files(repo, {"notes/second.md": "the second note of the range\n"})
    write_files(repo, {"CHANGELOG.md": MALFORMED}, append=True)
    git_commit(repo, "a malformed entry beside a path no entry names")
    result, output = report(run, repo, "--base", base_ref)
    assert result.code == 1, str(result)
    assert "entry does not start with a path" in output, str(result)
    assert "notes/second.md" in output, str(result)
    assert "2 problem(s)" in output, str(result)


def test_a_path_mentioned_only_in_an_entry_description_is_rejected(run, tmp_path):
    """check_changelog rejects a changed path mentioned only in an entry description"""
    repo = git_repo(tmp_path / "repo", BASE)
    base_ref = git_head(repo)

    write_files(repo, {"notes/today.md": "the note of the range\n"})
    write_files(repo, {"CHANGELOG.md": DESCRIPTION_ENTRY}, append=True)
    git_commit(repo, "record the change in the description")
    result, _ = report(run, repo)
    assert result.code == 0, str(result)
    result, output = report(run, repo, "--base", base_ref)
    assert base_ref + "...HEAD" in output, str(result)
    assert "notes/today.md" in output, str(result)
    assert result.code == 1, str(result)


def test_a_changed_file_beneath_a_recorded_directory_is_accepted(run, tmp_path):
    """check_changelog accepts a changed file beneath a recorded directory"""
    repo = git_repo(tmp_path / "repo", BASE)
    base_ref = git_head(repo)

    write_files(repo, {"tests/fixtures/yaml-bad/range-case.txt": "the file the range adds\n"})
    write_files(repo, {"CHANGELOG.md": DIRECTORY_ENTRY}, append=True)
    git_commit(repo, "record the directory")
    result, output = report(run, repo, "--base", base_ref)
    assert "no entry of the range" not in output, str(result)
    assert result.code == 0, str(result)


def test_an_unresolvable_base_is_rejected(run, tmp_path):
    """check_changelog rejects an unresolvable base"""
    repo = git_repo(tmp_path / "repo", BASE)

    result = run([sys.executable, SCRIPT, "--root", str(repo)])
    assert result.code == 0, str(result)
    result = run([sys.executable, SCRIPT, "--root", str(repo), "--base", "nosuchref"])
    assert result.code == 2, str(result)
    assert result.out == "", str(result)
    assert result.err == WANT, str(result)
