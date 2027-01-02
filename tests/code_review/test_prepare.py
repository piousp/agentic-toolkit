"""Cases for `prepare` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    CODE_REVIEW,
    code_review,
    digest,
    dispatch_text,
    document,
    git,
    manifest_field,
    output,
    range_repo,
    realpath,
)
from support.trees import copy_tree

pytestmark = pytest.mark.in_process

# The cases build remotes with credentials in them; the `@` is spelled apart so no
# address-shaped string is written into the repository.
AT = "@"


def dispatch_want(round_, agent):
    """The dispatch one reporting agent gets: the diff, the tree and its validate command."""
    return (
        f"diff: {round_.work / 'diff.patch'}\n"
        f"repo: {round_.repo}\n"
        f"validate: python3 {realpath(CODE_REVIEW)} parse --agent {agent}\n"
    )


def prepared_web_base(run, tmp_path, prepared_repo, name, remote):
    """Prepare one copy of the widget range with `remote` as origin and return the web_base its manifest holds."""
    repo = copy_tree(prepared_repo, tmp_path / f"wb-{name}")
    shutil.rmtree(repo / ".code-review", ignore_errors=True)
    if remote:
        git(repo, "remote", "add", "origin", remote)
    out = tmp_path / f"wb-{name}-out"
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    assert result.code == 0, str(result)
    return document(sorted(out.glob("*.work/manifest.json"))[0])["web_base"]


def test_prepare_seals_the_range_diff_it_writes(prepared_round):
    """pablo-code-review prepare: seals the range diff it writes"""
    diff = prepared_round.work / "diff.patch"
    assert prepared_round.result.code == 0, str(prepared_round.result)
    assert diff.is_file(), str(prepared_round.result)
    sealed = manifest_field(prepared_round.work, "sealed")
    want = digest(diff)

    assert sealed == want, f"sealed {sealed!r}, want {want!r}, output {output(prepared_round.result)}"


def test_the_manifest_names_the_reviewed_tree_under_repo(prepared_round):
    """pablo-code-review prepare: the manifest names the reviewed tree under repo"""
    manifest = document(prepared_round.work / "manifest.json")
    got = manifest.get("repo")
    want = realpath(prepared_round.repo)

    assert got == want, f"repo {got!r}, want {want!r}, output {output(prepared_round.result)}"


def test_a_defaulted_out_dir_is_named_before_the_round_is_built(run, repo_copy):
    """pablo-code-review prepare: a defaulted out-dir is named before the round is built"""
    repo = repo_copy()
    result = code_review(
        run,
        "prepare",
        "main..feature",
        cwd=repo,
        env={"PI_SESSION_FILE": None, "PI_SESSION_ID": None},
    )
    out_dir = repo / ".code-review"

    assert result.code == 0, str(result)
    assert result.out.strip() == f"code-review: prepared r1; work: {out_dir / 'widget-main..feature-r1.work'}", str(result)
    assert result.err.splitlines() == [f"code-review: default out-dir {out_dir}"], str(result)


def test_code_reviewer_and_code_qa_get_the_diff_the_tree_and_their_validate_command(prepared_round):
    """pablo-code-review prepare: code-reviewer and code-qa get the diff, the tree and their validate command"""
    for agent in ("code-reviewer", "code-qa"):
        got = dispatch_text(prepared_round.work, agent)

        assert got == dispatch_want(prepared_round, agent), f"got {got!r}, want {dispatch_want(prepared_round, agent)!r}"


def test_the_tests_reviewer_dispatch_carries_the_diff_the_tree_and_its_validate_command(prepared_round):
    """pablo-code-review prepare: the tests-reviewer dispatch carries the diff, the tree and its validate command"""
    got = dispatch_text(prepared_round.work, "tests-reviewer")
    want = dispatch_want(prepared_round, "tests-reviewer")

    assert got == want, f"got {got!r}, want {want!r}"


def test_the_dispatch_validate_line_names_the_parse_command_and_no_path(run, repo_copy, tmp_path):
    """pablo-code-review prepare: the dispatch validate line names the parse command and no path"""
    repo = repo_copy()
    out = tmp_path / "validate-line-out"
    out.mkdir()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    work = out / "widget-main..feature-r1.work"
    got = {
        agent: line
        for agent in AGENTS
        for line in dispatch_text(work, agent).splitlines()
        if line.startswith("validate: ")
    }
    want = {agent: f"validate: python3 {realpath(CODE_REVIEW)} parse --agent {agent}" for agent in AGENTS}

    assert result.code == 0, str(result)
    assert got == want, f"validate lines {got!r}, want {want!r}\n{result}"


def test_prepare_creates_no_scratch_directory_for_the_round(run, repo_copy, tmp_path):
    """pablo-code-review prepare: prepare creates no scratch directory for the round"""
    repo = repo_copy()
    out = tmp_path / "no-scratch-out"
    out.mkdir()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    work = out / "widget-main..feature-r1.work"
    scratch = tmp_path / "pablo-code-review" / "scratch" / work.name

    assert result.code == 0, str(result)
    assert not scratch.exists(), f"prepare created {scratch}"


def test_the_manifest_names_the_three_agents_the_round_dispatched(prepared_round):
    """pablo-code-review prepare: the manifest names the three agents the round dispatched"""
    got = manifest_field(prepared_round.work, "agents")

    assert got == list(AGENTS), f"agents {got}, want {list(AGENTS)}"


def test_the_round_writes_one_dispatch_file_per_reporting_agent_and_none_for_refactor_planner(prepared_round):
    """pablo-code-review prepare: the round writes one dispatch file per reporting agent and none for refactor-planner"""
    dispatch = prepared_round.work / "dispatch"
    got = sorted(path.name for path in dispatch.iterdir())

    assert got == ["code-qa.txt", "code-reviewer.txt", "tests-reviewer.txt"], f"dispatch holds {got}"
    assert not (dispatch / "refactor-planner.txt").exists(), f"dispatch holds {got}"


def prior_round_report(out_dir, slug, head):
    """The report of a round 1 at `head`, split into its machinery file, so prepare opens the next round."""
    report = out_dir / f"{slug}-r1.md"
    report.write_text(f"---\nhead_sha: {json.dumps(head)}\nround: 1\n---\n# Verdict: PASS\n", encoding="utf-8")
    report.with_suffix(".items.json").write_text(
        json.dumps({"schema": "pablo-code-review/round/v1", "round": 1, "items": [], "prior": []}),
        encoding="utf-8",
    )
    return report


def test_round_one_dispatches_the_three_reviewers_and_a_delta_round_dispatches_only_code_reviewer(
    run, repo_copy, tmp_path
):
    """pablo-code-review prepare: round one dispatches the three reviewers and a delta round dispatches only code-reviewer"""
    repo = repo_copy()
    out = tmp_path / "rounds-out"
    out.mkdir()
    first = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    one = out / "widget-main..feature-r1.work"
    prior_round_report(out, "widget-main..feature", git(repo, "rev-parse", "main").strip())
    second = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    two = out / "widget-main..feature-r2.work"

    assert first.code == 0, str(first)
    assert manifest_field(one, "agents") == list(AGENTS), f"round 1 agents {manifest_field(one, 'agents')}, {first}"
    got = sorted(path.name for path in (one / "dispatch").iterdir())
    assert got == ["code-qa.txt", "code-reviewer.txt", "tests-reviewer.txt"], f"round 1 dispatch holds {got}"
    assert second.code == 0, str(second)
    assert manifest_field(two, "agents") == ["code-reviewer"], (
        f"round 2 agents {manifest_field(two, 'agents')}, {second}"
    )
    got = sorted(path.name for path in (two / "dispatch").iterdir())
    assert got == ["code-reviewer.txt"], f"round 2 dispatch holds {got}"


def test_the_manifest_carries_no_references_key_and_no_detect_files_count(prepared_round):
    """pablo-code-review prepare: the manifest carries no references key and no detect_files count"""
    manifest = document(prepared_round.work / "manifest.json")
    got = sorted(key for key in manifest if key in ("references", "detect_files"))

    assert got == [], f"manifest carries {got}"


def test_a_range_whose_local_head_is_not_the_reviewed_head_names_both_heads_in_the_three_dispatch_files(
    run, repo_copy, tmp_path
):
    """pablo-code-review prepare: a range whose local head is not the reviewed head names both heads in the three dispatch files"""
    repo = repo_copy()
    git(repo, "checkout", "-q", "main")
    out = tmp_path / "stale-out"
    out.mkdir()
    reviewed = git(repo, "rev-parse", "feature").strip()
    local = git(repo, "rev-parse", "main").strip()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    work = out / "widget-main..feature-r1.work"
    heads = f"reviewed head {reviewed[:7]}, tree {local[:7]}"
    warning = f"code-review: warning: working tree is at {local[:7]}, not the reviewed head {reviewed[:7]}"

    assert result.code == 0, str(result)
    assert result.err.splitlines() == [warning], str(result)
    for agent in AGENTS:
        assert dispatch_text(work, agent).count(heads) == 1, dispatch_text(work, agent)
    got = sorted(path.name for path in (work / "dispatch").iterdir())
    assert got == ["code-qa.txt", "code-reviewer.txt", "tests-reviewer.txt"], f"dispatch holds {got}"
    worktree_head = manifest_field(work, "worktree_head")
    assert worktree_head == local, f"worktree_head {worktree_head!r}, want {local!r}, stderr {result.err!r}"
    head_sha = manifest_field(work, "head_sha")
    assert head_sha == reviewed, f"head_sha {head_sha!r}, want {reviewed!r}, stderr {result.err!r}"


def test_an_empty_range_writes_nothing(run, repo_copy, tmp_path):
    """pablo-code-review prepare: an empty range writes nothing"""
    repo = repo_copy()
    out = tmp_path / "empty"
    out.mkdir()
    result = code_review(run, "prepare", "feature..feature", "--out-dir", out, cwd=repo)

    assert result.code == 3, str(result)
    assert output(result) == "No changes to review.", str(result)
    assert list(out.iterdir()) == [], f"out-dir holds {sorted(out.iterdir())}"


def test_an_unresolvable_target_is_refused(run, repo_copy, tmp_path):
    """pablo-code-review prepare: an unresolvable target is refused"""
    repo = repo_copy()
    out = tmp_path / "refused"
    out.mkdir()
    result = code_review(run, "prepare", "nosuchref..feature", "--out-dir", out, cwd=repo)

    assert result.code == 2, str(result)
    assert output(result).startswith("code-review: not a pull request URL or a resolvable git range"), str(result)


def test_references_is_not_a_flag_of_prepare(run, repo_copy, tmp_path):
    """pablo-code-review prepare: --references is not a flag of prepare"""
    repo = repo_copy()
    out = tmp_path / "noflag-out"
    out.mkdir()
    result = code_review(
        run,
        "prepare",
        "main..feature",
        "--out-dir",
        out,
        "--references",
        tmp_path / "noflag-refs",
        cwd=repo,
    )

    assert result.code == 2, str(result)
    assert "unrecognized arguments: --references" in output(result), str(result)
    assert list(out.iterdir()) == [], f"out-dir holds {sorted(out.iterdir())}"


def test_a_non_ascii_path_reaches_the_manifest(run, tmp_path):
    """pablo-code-review prepare: a non-ASCII path reaches the manifest"""
    repo = range_repo(
        tmp_path / "cafe",
        {"src/café.ts": "export const a = 1;\n"},
        {"src/café.ts": "export const a = 2;\n"},
    )
    out = tmp_path / "cafe-out"
    out.mkdir()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    files = manifest_field(out / "cafe-main..feature-r1.work", "files")

    assert result.code == 0, str(result)
    assert files[0]["path"] == "src/café.ts", f"files[0] {files[0]}, output {output(result)}"


def test_the_range_diff_names_a_non_ascii_path_without_octal_escapes(run, tmp_path):
    """pablo-code-review prepare: the range diff names a non-ASCII path without octal escapes"""
    repo = range_repo(tmp_path / "nonascii-head", {"café.ts": "base\n"}, {"café.ts": "change\n"})
    out = tmp_path / "nonascii-head-out"
    out.mkdir()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)
    diff = (out / "nonascii-head-main..feature-r1.work" / "diff.patch").read_text(encoding="utf-8")
    head_line = next(line for line in diff.splitlines() if line.startswith("diff --git "))

    assert result.code == 0, str(result)
    assert head_line == "diff --git a/café.ts b/café.ts", f"header {head_line!r}, output {output(result)}"


def test_a_range_from_outside_a_repository_and_without_repo_is_refused(run, tmp_path):
    """pablo-code-review prepare: a range from outside a repository and without --repo is refused"""
    outside = tmp_path / "outside"
    outside.mkdir()
    out = tmp_path / "outside-out"
    out.mkdir()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=outside)

    assert result.code == 2, str(result)
    assert output(result) == (
        "code-review: no repository for a range target: pass --repo DIR or run prepare inside the repository"
    ), str(result)
    assert list(out.iterdir()) == [], f"out-dir holds {sorted(out.iterdir())}"


def test_repo_runs_the_range_in_the_repository_it_names(run, repo_copy, tmp_path):
    """pablo-code-review prepare: --repo runs the range in the repository it names"""
    outside = tmp_path / "outside"
    outside.mkdir()
    repo = repo_copy()
    out = tmp_path / "repo-out"
    out.mkdir()
    want = git(repo, "diff", "main..feature")
    head = git(repo, "rev-parse", "HEAD").strip()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, "--repo", repo, cwd=outside)
    work = out / "widget-main..feature-r1.work"

    assert result.code == 0, str(result)
    assert (work / "diff.patch").read_text(encoding="utf-8") == want, f"work dir holds {sorted(work.iterdir())}"
    worktree_head = manifest_field(work, "worktree_head")
    assert worktree_head == head, f"worktree_head {worktree_head!r}, want {head!r}, output {output(result)}"


def test_repo_on_a_directory_that_is_not_a_repository_is_refused(run, tmp_path):
    """pablo-code-review prepare: --repo on a directory that is not a repository is refused"""
    outside = tmp_path / "outside"
    outside.mkdir()
    out = tmp_path / "bad-repo-out"
    out.mkdir()
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, "--repo", outside, cwd=outside)

    assert result.code == 2, str(result)
    assert output(result) == f"code-review: the --repo directory is not a git repository: {outside}", str(result)
    assert list(out.iterdir()) == [], f"out-dir holds {sorted(out.iterdir())}"


def test_repo_is_refused_for_a_pull_request(run, repo_copy, tmp_path, gh_bin):
    """pablo-code-review prepare: --repo is refused for a pull request"""
    repo = repo_copy()
    out = tmp_path / "repo-pr-out"
    out.mkdir()
    result = code_review(
        run,
        "prepare",
        "https://git.example.test/acme/widget/pull/12",
        "--out-dir",
        out,
        "--repo",
        repo,
        cwd=repo,
    )

    assert result.code == 2, str(result)
    assert output(result) == (
        "code-review: --repo is for a range target; a pull request is reviewed from its own temporary clone"
    ), str(result)
    assert list(out.iterdir()) == [], f"out-dir holds {sorted(out.iterdir())}"


def test_an_ssh_origin_is_stored_as_the_https_web_url(run, tmp_path, prepared_repo):
    """pablo-code-review prepare: an ssh origin is stored as the https web URL"""
    remote = f"git{AT}git.example.test:acme/widget.git"
    got = prepared_web_base(run, tmp_path, prepared_repo, "ssh", remote)

    assert got == "https://git.example.test/acme/widget", f"web_base {got!r}"


def test_an_https_origin_is_stored_without_git_and_without_credentials(run, tmp_path, prepared_repo):
    """pablo-code-review prepare: an https origin is stored without .git and without credentials"""
    remote = f"https://bot:secret{AT}git.example.test/acme/widget.git"
    got = prepared_web_base(run, tmp_path, prepared_repo, "https", remote)
    out = tmp_path / "wb-https-out"
    stored = [
        path
        for path in out.rglob("*")
        if path.is_file() and "secret" in path.read_bytes().decode("utf-8", "replace")
    ]

    assert got == "https://git.example.test/acme/widget", f"web_base {got!r}"
    assert stored == [], f"credentials stored in {stored}"


def test_a_repository_with_no_origin_stores_no_web_base_and_prepare_still_succeeds(run, tmp_path, prepared_repo):
    """pablo-code-review prepare: a repository with no origin stores no web_base and prepare still succeeds"""
    got = prepared_web_base(run, tmp_path, prepared_repo, "none", None)

    assert got is None, f"web_base {got!r}"
