"""Cases for the pull request target of `prepare` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from code_review.helpers import (
    AGENTS,
    CODE_REVIEW,
    FIXTURES,
    REPORTS,
    code_review,
    document,
    git,
    output,
    realpath,
    scratch_dir,
)
from support.trees import copy_tree

pytestmark = pytest.mark.in_process

GH = FIXTURES / "gh"
ROUNDS = FIXTURES / "rounds"
CACHE = "pablo-code-review"
WORK_NAME = "acme-widget-pr12-r1.work"
URL = "https://git.example.test/acme/widget/pull/12"
BROKEN = {
    "code-qa": ("Lens: data", "Lens: guess"),
    "code-reviewer": ("### Verdict: NEEDS WORK", "### Verdict: MAYBE"),
    "tests-reviewer": ("### Verdict: BLOCK", "### Verdict: SOUND"),
}


@dataclass(frozen=True)
class Pull:
    """The pull request the fake gh serves: its URL, the bare remote that holds its ref, and its head and base commits."""

    url: str
    origin: Path
    head: str
    base: str


@pytest.fixture
def gh_data(tmp_path, gh_bin):
    """The JSON and diff the fake gh reads above its bin, written into the case's temp dir."""
    for path in GH.iterdir():
        if path.is_file():
            copy_tree(path, tmp_path / path.name)
    return gh_bin


@pytest.fixture
def pull(tmp_path, prepared_repo, gh_data, monkeypatch):
    """The pull request the fake gh serves, its bare remote carrying refs/pull/12/head at the feature commit."""
    origin = tmp_path / "widget.git"
    git(tmp_path, "clone", "-q", "--bare", str(prepared_repo), str(origin))
    head = git(prepared_repo, "rev-parse", "HEAD").strip()
    git(origin, "update-ref", "refs/pull/12/head", head)
    monkeypatch.setenv("FAKE_GH_ORIGIN", f"file://{origin}")
    monkeypatch.setenv("FAKE_GH_HEAD_OID", head)
    return Pull(URL, origin, head, git(prepared_repo, "rev-parse", "main").strip())


def clone_of(tmp_path):
    """The clone the skill keeps of the pull request's repository under the case's temp dir."""
    return tmp_path / CACHE / "repos" / "git.example.test" / "acme" / "widget"


def plain_dir(tmp_path):
    """A directory that is not a git repository, for the cases that run from outside one."""
    plain = tmp_path / "plain"
    plain.mkdir(exist_ok=True)
    return plain


def attached(clone):
    """Whether the clone stands on a branch instead of a bare commit."""
    try:
        git(clone, "symbolic-ref", "-q", "HEAD")
    except subprocess.CalledProcessError:
        return False
    return True


def dispatch_want(work, clone, scratch, agent):
    """The dispatch one reporting agent gets of a pull request round."""
    return (
        f"diff: {work / 'diff.patch'}\n"
        f"repo: {clone}\n"
        f"validate: python3 {realpath(CODE_REVIEW)} parse --agent {agent} {scratch / f'{agent}.md'}\n"
    )


def validate_line(work, agent):
    """The validate line of one dispatch, without its `validate: ` prefix, or None when it carries none."""
    found = [
        line[len("validate: ") :]
        for line in (work / "dispatch" / f"{agent}.txt").read_text(encoding="utf-8").splitlines()
        if line.startswith("validate: ")
    ]
    return found[0] if found else None


def validated(run, work, scratch, cwd, agent, report):
    """Write `report` as the round's `agent`.md and run that agent's validate line verbatim."""
    shutil.copyfile(report, scratch / f"{agent}.md")
    line = validate_line(work, agent)
    assert line is not None, f"the dispatch of {agent} carries no validate line\n{work}"
    return run(shlex.split(line), cwd=cwd)


def sed(text, old, new):
    """The text with the first occurrence of `old` on every line replaced by `new`, as `sed s///` does."""
    return "\n".join(line.replace(old, new, 1) for line in text.split("\n"))


def split_round(report):
    """Move the item list of a hand-written report into the machinery file beside it, as render writes it."""
    lines = report.read_text(encoding="utf-8").split("\n")
    end = lines.index("---", 1)
    items, prior, kept = None, None, []
    for line in lines[1:end]:
        key, _, value = line.partition(": ")
        if key == "items":
            items = json.loads(value)
        else:
            if key == "prior":
                prior = json.loads(value)
            kept.append(line)
    number = next(json.loads(line.partition(": ")[2]) for line in kept if line.startswith("round: "))
    doc = {"schema": "pablo-code-review/round/v1", "round": number, "items": items, "prior": prior}
    report.write_text("\n".join(["---"] + kept + lines[end:]), encoding="utf-8")
    report.with_suffix(".items.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def round_report(out_dir, head, number):
    """The round-1 template as the report of that round of the pull request at that head, split into its machinery file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / f"acme-widget-pr12-r{number}.md"
    text = (ROUNDS / "r1-template.md").read_text(encoding="utf-8").replace("@HEAD@", head)
    text = re.sub(r"^round: 1$", f"round: {number}", text, flags=re.MULTILINE)
    report.write_text(text, encoding="utf-8")
    split_round(report)
    return report


def test_a_pr_url_is_fetched_through_gh(run, tmp_path, pull, prepared_repo):
    """pablo-code-review prepare: a PR URL is fetched through gh"""
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=prepared_repo)
    work = out_dir / WORK_NAME
    manifest = document(work / "manifest.json")
    got = " ".join(
        [
            manifest["target"]["kind"],
            manifest["target"]["org"],
            manifest["target"]["repo"],
            str(manifest["target"]["number"]),
            manifest["head_sha"],
            f"{manifest['context']['title']}|{manifest['context']['body']}",
        ]
    )
    want = f"pr acme widget 12 {pull.head} Order totals and payment retries|Clamp discounts and retry payments."

    assert result.code == 0, str(result)
    assert result.out.strip() == f"code-review: prepared r1; work: {work}", str(result)
    assert (work / "diff.patch").read_bytes() == (GH / "pr.diff").read_bytes(), str(result)
    assert got == want, f"manifest {got!r}, want {want!r}\n{result}"


def test_a_pr_is_reviewed_from_a_temporary_clone_when_the_cwd_is_not_a_repository(run, tmp_path, pull):
    """pablo-code-review prepare: a PR is reviewed from a temporary clone when the cwd is not a repository"""
    out_dir = tmp_path / "one-out"
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain_dir(tmp_path))
    work = out_dir / WORK_NAME
    clone = clone_of(tmp_path)

    assert result.code == 0, str(result)
    assert result.out.strip() == f"code-review: prepared r1; work: {work}", str(result)
    assert (work / "diff.patch").read_bytes() == (GH / "pr.diff").read_bytes(), str(result)
    assert clone.is_dir(), f"no clone at {clone}\n{result}"
    got = f"{git(clone, 'rev-parse', 'HEAD').strip()} {'attached' if attached(clone) else 'detached'}"
    assert got == f"{pull.head} detached", f"clone head {got!r}, want {pull.head!r} detached\n{result}"


def test_a_pr_dispatch_names_the_clone_and_the_validate_command_and_the_scratch_starts_empty(run, tmp_path, pull):
    """pablo-code-review prepare: a PR dispatch names the clone and the validate command, and the round's scratch starts empty"""
    plain = plain_dir(tmp_path)
    out_dir = tmp_path / "dispatch-out"
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain)
    work = out_dir / WORK_NAME
    clone = clone_of(tmp_path)
    scratch = scratch_dir(WORK_NAME, tmp_path)
    dispatch = work / "dispatch"
    got = {path.name: path.read_text(encoding="utf-8") for path in sorted(dispatch.iterdir())}
    want = {f"{agent}.txt": dispatch_want(work, clone, scratch, agent) for agent in AGENTS}
    heads = [line for text in got.values() for line in text.splitlines() if line.startswith("reviewed head ")]

    assert result.code == 0, str(result)
    assert got == want, f"dispatch {got!r}, want {want!r}\n{result}"
    assert sorted(got) == ["code-qa.txt", "code-reviewer.txt", "tests-reviewer.txt"], f"dispatch holds {sorted(got)}"
    assert result.err == "", str(result)
    assert heads == [], f"dispatch names a reviewed head: {heads}"
    assert scratch.is_dir(), f"no scratch dir at {scratch}\n{result}"
    assert list(scratch.iterdir()) == [], f"scratch holds {sorted(scratch.iterdir())}"


def test_a_draft_in_the_scratch_survives_another_round_and_not_a_re_prepare_of_the_same_one(run, tmp_path, pull):
    """pablo-code-review prepare: a draft in the round's scratch survives another round and not a re-prepare of the same one"""
    plain = plain_dir(tmp_path)
    out_dir = tmp_path / "dispatch-out"
    first = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain)
    assert first.code == 0, str(first)
    scratch = scratch_dir(WORK_NAME, tmp_path)
    draft = scratch / "code-reviewer.md"
    draft.write_text("draft\n", encoding="utf-8")
    other = code_review(run, "prepare", pull.url, "--out-dir", tmp_path / "dispatch-other", cwd=plain)
    kept = draft.is_file()
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain)

    assert kept, f"after the other round the draft was gone\n{other}"
    assert result.code == 0, str(result)
    assert not draft.exists(), f"the re-prepare kept {draft}\n{result}"
    assert scratch.is_dir(), f"no scratch dir at {scratch}\n{result}"
    assert list(scratch.iterdir()) == [], f"scratch holds {sorted(scratch.iterdir())}"


def test_the_validate_line_of_each_dispatch_accepts_that_agents_own_report(run, tmp_path, pull):
    """pablo-code-review prepare: the validate line of each dispatch accepts that agent's own report"""
    plain = plain_dir(tmp_path)
    out_dir = tmp_path / "validate-out"
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain)
    assert result.code == 0, str(result)
    work = out_dir / WORK_NAME
    scratch = scratch_dir(WORK_NAME, tmp_path)
    for agent in AGENTS:
        done = validated(run, work, scratch, plain, agent, REPORTS / agent / "valid.md")

        assert done.code == 0, f"{agent}: exit {done.code}\n{done}"


def test_the_same_validate_line_refuses_a_report_that_breaks_its_grammar(run, tmp_path, pull):
    """pablo-code-review prepare: the same validate line refuses a report that breaks its grammar"""
    plain = plain_dir(tmp_path)
    out_dir = tmp_path / "validate-out"
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain)
    assert result.code == 0, str(result)
    work = out_dir / WORK_NAME
    scratch = scratch_dir(WORK_NAME, tmp_path)
    for agent in AGENTS:
        old, new = BROKEN[agent]
        broken = tmp_path / f"broken-{agent}.md"
        broken.write_text(
            sed((REPORTS / agent / "valid.md").read_text(encoding="utf-8"), old, new), encoding="utf-8"
        )
        done = validated(run, work, scratch, plain, agent, broken)

        assert done.code == 1, f"{agent}: exit {done.code}\n{done}"


def test_a_second_prepare_of_the_same_pr_reuses_the_clone(run, tmp_path, pull):
    """pablo-code-review prepare: a second prepare of the same PR reuses the clone"""
    plain = plain_dir(tmp_path)
    first = code_review(run, "prepare", pull.url, "--out-dir", tmp_path / "two-first", cwd=plain)
    assert first.code == 0, str(first)
    clone = clone_of(tmp_path)
    witness = clone / "witness"
    witness.write_text("witness\n", encoding="utf-8")
    out_dir = tmp_path / "two-second"
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain)

    assert result.code == 0, str(result)
    assert result.out.strip() == f"code-review: prepared r1; work: {out_dir / WORK_NAME}", str(result)
    assert witness.is_file(), f"clone holds {sorted(path.name for path in clone.iterdir())}\n{result}"


def test_a_pr_prepare_from_a_repository_at_another_commit_prints_no_warning_and_names_the_reviewed_head(
    run, tmp_path, pull, repo_copy
):
    """pablo-code-review prepare: a PR prepare from a repository at another commit prints no warning and names the reviewed head"""
    other = repo_copy("other")
    git(other, "checkout", "-q", "main")
    out_dir = tmp_path / "three-out"
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=other)
    work = out_dir / WORK_NAME
    got = document(work / "manifest.json")["worktree_head"]

    assert result.code == 0, str(result)
    assert result.err == "", str(result)
    assert got == pull.head, f"worktree_head {got!r}, want {pull.head!r}\n{result}"


def test_a_clone_that_lands_on_another_head_than_the_advertised_one_is_refused(run, tmp_path, pull):
    """pablo-code-review prepare: a clone that lands on another head than the advertised one is refused"""
    out_dir = tmp_path / "four-out"
    result = code_review(
        run,
        "prepare",
        pull.url,
        "--out-dir",
        out_dir,
        cwd=plain_dir(tmp_path),
        env={"FAKE_GH_HEAD_OID": pull.base},
    )

    assert result.code == 2, str(result)
    assert "the PR moved while preparing" in output(result), str(result)


def test_a_remote_without_the_pull_request_ref_is_refused_naming_the_ref(run, tmp_path, pull, prepared_repo):
    """pablo-code-review prepare: a remote without the pull request ref is refused naming the ref"""
    origin = tmp_path / "widget-noref.git"
    git(tmp_path, "clone", "-q", "--bare", str(prepared_repo), str(origin))
    out_dir = tmp_path / "five-out"
    result = code_review(
        run,
        "prepare",
        pull.url,
        "--out-dir",
        out_dir,
        cwd=plain_dir(tmp_path),
        env={"FAKE_GH_ORIGIN": f"file://{origin}"},
    )

    assert result.code == 2, str(result)
    assert "refs/pull/12/head" in output(result), str(result)


def test_an_unreachable_remote_is_refused_with_a_cured_message_that_names_it(run, tmp_path, pull):
    """pablo-code-review prepare: an unreachable remote is refused with a cured message that names it"""
    missing = f"file://{tmp_path / 'no-such-remote.git'}"
    out_dir = tmp_path / "six-out"
    result = code_review(
        run,
        "prepare",
        pull.url,
        "--out-dir",
        out_dir,
        cwd=plain_dir(tmp_path),
        env={"FAKE_GH_ORIGIN": missing},
    )

    assert result.code == 2, str(result)
    assert missing in output(result), str(result)
    assert "fatal:" not in output(result), str(result)


def test_inside_pi_the_session_dir_is_the_default(run, tmp_path, pull, repo_copy):
    """pablo-code-review prepare: inside pi the session dir is the default"""
    repo = repo_copy()
    session = tmp_path / "sess"
    session.mkdir()
    result = code_review(
        run,
        "prepare",
        pull.url,
        cwd=repo,
        env={"PI_SESSION_ID": None, "PI_SESSION_FILE": str(session / "s.jsonl")},
    )

    assert result.code == 0, str(result)
    assert (session / "s.files" / WORK_NAME / "manifest.json").is_file(), str(result)
    assert not (repo / ".code-review").exists(), f"session dir holds {sorted(path.name for path in session.iterdir())}"


def test_outside_pi_dot_code_review_is_used_and_ignores_itself(run, tmp_path, pull, repo_copy):
    """pablo-code-review prepare: outside pi ./.code-review/ is used and ignores itself"""
    repo = repo_copy()
    result = code_review(
        run,
        "prepare",
        pull.url,
        cwd=repo,
        env={"PI_SESSION_ID": None, "PI_SESSION_FILE": None},
    )
    out_dir = repo / ".code-review"

    assert result.code == 0, str(result)
    assert (out_dir / WORK_NAME / "manifest.json").is_file(), str(result)
    assert (out_dir / ".gitignore").read_text(encoding="utf-8") == "*\n", str(result)
    assert git(repo, "status", "--porcelain") == "", str(result)


def test_a_gh_failure_is_an_environment_error(run, tmp_path, pull, prepared_repo):
    """pablo-code-review prepare: a gh failure is an environment error"""
    out_dir = tmp_path / "failed"
    out_dir.mkdir()
    result = code_review(
        run,
        "prepare",
        pull.url,
        "--out-dir",
        out_dir,
        cwd=prepared_repo,
        env={"FAKE_GH_FAIL": "1"},
    )

    assert result.code == 2, str(result)
    assert output(result) == "code-review: fake gh: simulated failure", str(result)
    assert list(out_dir.iterdir()) == [], f"out-dir holds {sorted(out_dir.iterdir())}"


def test_a_pr_whose_head_is_unchanged_since_the_last_round_writes_nothing(run, tmp_path, pull, prepared_repo):
    """pablo-code-review prepare: a PR whose head is unchanged since the last round writes nothing"""
    out_dir = tmp_path / "same"
    round_report(out_dir, pull.head, 1)
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=prepared_repo)
    first_line = result.out.splitlines()[0] if result.out.splitlines() else ""

    assert result.code == 3, str(result)
    assert first_line == f"No changes since round r1 (head {pull.head[:7]}).", str(result)
    assert sorted(path.name for path in out_dir.iterdir()) == [
        "acme-widget-pr12-r1.items.json",
        "acme-widget-pr12-r1.md",
    ], f"out-dir holds {sorted(path.name for path in out_dir.iterdir())}"


def test_a_pr_whose_head_moved_opens_the_next_round_with_the_prior_items(run, tmp_path, pull, prepared_repo):
    """pablo-code-review prepare: a PR whose head moved opens the next round with the prior items"""
    out_dir = tmp_path / "moved"
    round_report(out_dir, "f" * 40, 1)
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=prepared_repo)
    manifest = document(out_dir / "acme-widget-pr12-r2.work" / "manifest.json")
    got = f"{manifest['round']} {len(manifest['prior'])}"

    assert result.code == 0, str(result)
    assert got == "2 12", f"round and prior {got!r}, want '2 12'\n{result}"


def test_the_pr_prepare_cases_dispatch_the_cli_in_this_process(run, tmp_path, pull, monkeypatch):
    """T16 a call of this module dispatches code_review.py inside this process."""
    spawned = []
    original = subprocess.run

    def spy(argv, *args, **kwargs):
        spawned.append([str(part) for part in argv])
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    out_dir = tmp_path / "process-out"
    result = code_review(run, "prepare", pull.url, "--out-dir", out_dir, cwd=plain_dir(tmp_path))
    named = [one for one in spawned if any(CODE_REVIEW.name in part for part in one)]

    assert result.code == 0, str(result)
    assert not named, f"the case spawned the CLI: {named}"
