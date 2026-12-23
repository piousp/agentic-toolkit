"""Cases for `comments` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    add_history,
    argv,
    code_review,
    document,
    output,
)
from support.cli import run_script
from support.paths import ROOT
from support.trees import copy_tree

pytestmark = pytest.mark.in_process

GH = FIXTURES / "gh"
PIPELINE = FIXTURES / "pipeline"
WORK = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
KEYS = "B1,G1,G2,H1,H2,L1,L2,N1,Q1,Q2,Q3,Q4"
SORTED = "inline:9001,inline:9002,inline:9003,inline:9004,inline:9005,inline:9006,inline:9007,review:8001,issue:7001"
STATES = "9001=resolved,9002=open,9003=open,9004=outdated,9005=open,9006=resolved,9007=open"


@pytest.fixture
def gh_data(tmp_path, gh_bin):
    """The JSON and diff the fake gh reads above its bin, written into the case's temp dir."""
    for path in GH.iterdir():
        if path.is_file():
            copy_tree(path, tmp_path / path.name)
    return gh_bin


@pytest.fixture(scope="session")
def comments_base(tmp_path_factory):
    """The finalized pipeline round the cases copy: one collect and one finalize of its reports, never mutated."""
    root = tmp_path_factory.mktemp("comments-base")
    work = root / "comments-base"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WORK / "manifest.json", work / "manifest.json")
    shutil.copyfile(WORK / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (WORK / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    shutil.copyfile(MERGE, work / "merge.json")
    result = run_script(argv("collect", work), cwd=ROOT, tmp=root)
    assert result.code == 0, str(result)
    add_history(work)
    result = run_script(argv("finalize", work), cwd=ROOT, tmp=root)
    assert result.code == 0, str(result)
    return work


@pytest.fixture
def judged(comments_base, tmp_path):
    """Return a factory of copies of the finalized round inside the case's tmp_path."""

    def copy(name="comments-run"):
        return copy_tree(comments_base, tmp_path / name)

    return copy


def commented(run, judged, name="comments-run"):
    """One copy of the finalized round after the comments of a fetch that answered, and the result of that run."""
    work = judged(name)
    return work, code_review(run, "comments", work)


def summary(work, agent):
    """The candidate ids the template lists for one item of the round."""
    return document(work / "interpretation.template.json")["items"][agent]["candidates"]


def test_comments_writes_each_items_candidates_into_the_template(run, gh_data, judged):
    """pablo-code-review comments: comments writes each item's candidates into interpretation.template.json"""
    work, result = commented(run, judged)
    got = {
        key: summary(work, key)
        for key in sorted(document(work / "interpretation.template.json")["items"])
        if key in ("H2", "B1", "G2")
    }
    want = {"B1": [7001, 8001, 9004, 9007], "G2": [7001, 8001], "H2": [7001, 8001, 9001, 9002, 9003, 9006]}

    assert result.code == 0, str(result)
    assert output(result) == "code-review: comments ok; comments: 9", str(result)
    assert got == want, f"template candidates {got}, want {want}\n{result}"


def test_a_comment_on_the_items_path_counts_at_any_distance_from_its_lines(run, gh_data, judged):
    """pablo-code-review comments: a comment on the item's path counts at any distance from its lines"""
    work, result = commented(run, judged)
    candidates = document(work / "comments.json")["candidates"]
    got = [9002 in candidates["H2"], 9003 in candidates["H2"], 9001 in candidates["L1"]]

    assert result.code == 0, str(result)
    assert got == [True, True, True], f"H2 candidates {candidates['H2']}, L1 {candidates['L1']}\n{result}"


def test_the_template_keeps_everything_but_the_candidates_it_was_written_with(run, gh_data, judged):
    """pablo-code-review comments: the template keeps everything but the candidates it was written with"""
    work, first = commented(run, judged)
    doc = document(work / "interpretation.template.json")
    h2 = doc["items"]["H2"]
    got = (
        f"{doc['schema']}|{','.join(sorted(doc['items']))}|"
        f"{h2['explanation'] == '' and h2['existing_comment'] is None and h2['no_match_reason'] is None}"
    )
    want = f"pablo-code-review/interpretation/v2|{KEYS}|True"

    assert first.code == 0, str(first)
    assert got == want, f"template {got!r}, want {want!r}\n{first}"


def test_a_failed_fetch_records_not_checked(run, gh_data, judged):
    """pablo-code-review comments: a failed fetch records not checked"""
    work = judged("comments-fail")
    result = code_review(run, "comments", work, env={"FAKE_GH_FAIL": "1"})
    doc = document(work / "comments.json")
    got = f"{doc['status']}|{doc['reason']}|{len(doc['comments'])}|{len(doc['candidates'])}"

    assert result.code == 0, str(result)
    assert output(result) == "code-review: comments not checked: fake gh: simulated failure", str(result)
    assert got == "not_checked|fake gh: simulated failure|0|0", f"comments.json {got!r}\n{result}"


def test_a_failed_fetch_empties_the_candidates_of_every_item_in_the_template(run, gh_data, judged):
    """pablo-code-review comments: a failed fetch empties the candidates of every item in the template"""
    work = judged("comments-fail")
    result = code_review(run, "comments", work, env={"FAKE_GH_FAIL": "1"})
    got = sorted({str(value["candidates"]) for value in document(work / "interpretation.template.json")["items"].values()})

    assert result.code == 0, str(result)
    assert got == ["[]"], f"template candidates {got}\n{result}"


def test_a_range_target_has_no_comments_file(run, tmp_path, gh_data, prepared_repo):
    """pablo-code-review comments: a range target has no comments file"""
    out = tmp_path / "range-out"
    prepared = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=prepared_repo)
    assert prepared.code == 0, str(prepared)
    work = out / "widget-main..feature-r1.work"
    (work / "interpretation.template.json").write_text('{"keep": "as is"}\n', encoding="utf-8")
    result = code_review(run, "comments", work)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: comments not applicable (not a pull request)", str(result)
    assert (work / "manifest.json").is_file(), f"work dir holds {sorted(path.name for path in work.iterdir())}"
    assert not (work / "comments.json").exists(), f"work dir holds {sorted(path.name for path in work.iterdir())}"


def test_a_range_target_leaves_the_template_untouched(run, tmp_path, gh_data, prepared_repo):
    """pablo-code-review comments: a range target leaves interpretation.template.json untouched"""
    out = tmp_path / "range-out"
    prepared = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=prepared_repo)
    assert prepared.code == 0, str(prepared)
    work = out / "widget-main..feature-r1.work"
    template = work / "interpretation.template.json"
    template.write_text('{"keep": "as is"}\n', encoding="utf-8")
    result = code_review(run, "comments", work)

    assert result.code == 0, str(result)
    assert template.read_text(encoding="utf-8") == '{"keep": "as is"}\n', f"template {template.read_text(encoding='utf-8')!r}"


def test_a_whole_file_location_lists_the_files_comments_and_the_pr_level_ones(run, gh_data, judged):
    """pablo-code-review comments: a whole-file location lists the file's comments and the PR-level ones"""
    work = judged("comments-whole-file")
    path = work / "items.json"
    doc = document(path)
    next(item for item in doc["items"] if item["id"] == "B1")["locations"] = [
        {"path": "src/pay.ts", "start": None, "end": None}
    ]
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    result = code_review(run, "comments", work)
    got = document(work / "comments.json")["candidates"]["B1"]

    assert result.code == 0, str(result)
    assert got == [7001, 8001, 9004, 9007], f"B1 candidates {got}\n{result}"


def test_an_unlocated_item_gets_only_the_pr_level_comments(run, gh_data, judged):
    """pablo-code-review comments: an unlocated item gets only the PR-level comments"""
    work, result = commented(run, judged)
    got = document(work / "comments.json")["candidates"].get("G2")

    assert result.code == 0, str(result)
    assert got == [7001, 8001], f"G2 candidates {got}\n{result}"


def test_a_comment_on_another_path_never_matches(run, gh_data, judged):
    """pablo-code-review comments: a comment on another path never matches"""
    work, result = commented(run, judged)
    doc = document(work / "comments.json")
    got = any(comment["id"] == 9005 for comment in doc["comments"]) and not any(
        9005 in ids for ids in doc["candidates"].values()
    )

    assert result.code == 0, str(result)
    assert got is True, f"candidates {doc['candidates']}\n{result}"


def test_only_the_items_other_than_fyi_have_candidates(run, gh_data, judged):
    """pablo-code-review comments: only the items other than FYI have candidates"""
    work, result = commented(run, judged)
    got = ",".join(sorted(document(work / "comments.json")["candidates"]))

    assert result.code == 0, str(result)
    assert got == KEYS, f"keys {got!r}, want {KEYS!r}\n{result}"


def test_comments_are_sorted_by_kind_then_id(run, gh_data, judged):
    """pablo-code-review comments: comments are sorted by kind then id"""
    work, result = commented(run, judged)
    got = ",".join(
        f"{comment['kind']}:{comment['id']}" for comment in document(work / "comments.json")["comments"]
    )

    assert result.code == 0, str(result)
    assert got == SORTED, f"got {got!r}, want {SORTED!r}\n{result}"


def test_thread_states_map_to_resolved_outdated_and_open(run, gh_data, judged):
    """pablo-code-review comments: thread states map to resolved, outdated and open"""
    work, result = commented(run, judged)
    doc = document(work / "comments.json")
    got = f"{doc['resolved_state']} " + ",".join(
        f"{comment['id']}={comment['status']}" for comment in doc["comments"] if comment["kind"] == "inline"
    )
    want = f"True {STATES}"

    assert result.code == 0, str(result)
    assert got == want, f"got {got!r}, want {want!r}\n{result}"


def test_without_thread_states_no_comment_is_resolved(run, gh_data, judged):
    """pablo-code-review comments: without thread states no comment is resolved"""
    work = judged("comments-no-threads")
    result = code_review(run, "comments", work, env={"FAKE_GH_FAIL_THREADS": "1"})
    doc = document(work / "comments.json")
    got = (
        f"{doc['status']} {doc['resolved_state']} "
        + ",".join(f"{comment['id']}={comment['status']}" for comment in doc["comments"] if comment["id"] in (9001, 9004))
    )
    want = "checked False 9001=open,9004=outdated"

    assert result.code == 0, str(result)
    assert got == want, f"got {got!r}, want {want!r}\n{result}"


def test_a_review_with_an_empty_body_is_skipped(run, gh_data, judged):
    """pablo-code-review comments: a review with an empty body is skipped"""
    work, result = commented(run, judged)
    got = [comment["id"] for comment in document(work / "comments.json")["comments"] if comment["kind"] == "review"]

    assert result.code == 0, str(result)
    assert got == [8001], f"got {got!r}, want [8001]\n{result}"


def test_render_accepts_the_comments_file_it_produced(run, gh_data, judged):
    """pablo-code-review comments: render accepts the comments file it produced"""
    work, first = commented(run, judged)
    assert first.code == 0, str(first)
    shutil.copyfile(WORK / "interpretation.json", work / "interpretation.json")
    result = code_review(run, "render", work)
    lines = (work.parent / "acme-widget-pr12-r1.md").read_text(encoding="utf-8").splitlines() if result.code == 0 else []
    want = "Already raised by jdoe (https://git.example.test/acme/widget/pull/12#discussion_r9001, resolved)"

    assert result.code == 0, f"{result}\n{first}"
    assert want in lines, f"the report holds no such line\n{result}"


def test_comments_json_is_byte_identical_across_hash_seeds(run, gh_data, judged):
    """pablo-code-review comments: comments.json is byte-identical across hash seeds"""
    first = judged("comments-seed1")
    second = judged("comments-seed2")
    one = code_review(run, "comments", first, env={"PYTHONHASHSEED": "1"})
    two = code_review(run, "comments", second, env={"PYTHONHASHSEED": "2"})
    got = first / "comments.json"
    want = second / "comments.json"

    assert one.code == 0, str(one)
    assert two.code == 0, str(two)
    assert got.is_file() and got.stat().st_size > 0, f"comments.json is missing or empty\n{one}"
    assert got.read_bytes() == want.read_bytes(), f"files differ\n{one}\n{two}"


def test_interpretation_template_json_is_byte_identical_across_hash_seeds(run, gh_data, judged):
    """pablo-code-review comments: interpretation.template.json is byte-identical across hash seeds"""
    first = judged("comments-seed1")
    second = judged("comments-seed2")
    one = code_review(run, "comments", first, env={"PYTHONHASHSEED": "1"})
    two = code_review(run, "comments", second, env={"PYTHONHASHSEED": "2"})
    got = first / "interpretation.template.json"
    want = second / "interpretation.template.json"

    assert one.code == 0, str(one)
    assert two.code == 0, str(two)
    assert got.is_file() and got.stat().st_size > 0, f"interpretation.template.json is missing or empty\n{one}"
    assert got.read_bytes() == want.read_bytes(), f"files differ\n{one}\n{two}"


def test_the_fixture_comments_json_holds_the_candidates_comments_computes(run, gh_data, judged):
    """pablo-code-review comments: the fixture comments.json holds the candidates comments computes"""
    work, result = commented(run, judged)
    got = document(work / "comments.json")["candidates"]
    want = document(WORK / "comments.json")["candidates"]

    assert result.code == 0, str(result)
    assert got == want, f"computed {got}, fixture {want}\n{result}"
