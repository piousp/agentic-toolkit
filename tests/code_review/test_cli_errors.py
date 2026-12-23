"""Cases for the one-line input errors of collect, finalize, comments and render of code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import AGENTS, FIXTURES, add_history, code_review, document, output

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
WORK = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"


def work_of(tmp_path, name):
    """A copy of the pipeline work dir named `name`, its reports naming its own diff."""
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WORK / "manifest.json", work / "manifest.json")
    shutil.copyfile(WORK / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (WORK / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    return work


def collected(run, tmp_path, name):
    """A copy of the pipeline work dir named `name`, collected."""
    work = work_of(tmp_path, name)
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    add_history(work)
    return work


def judged(run, tmp_path, name):
    """A collected copy of the pipeline work dir named `name`, finalized and carrying the fixture interpretation."""
    work = collected(run, tmp_path, name)
    shutil.copyfile(MERGE, work / "merge.json")
    result = code_review(run, "finalize", work)
    assert result.code == 0, str(result)
    shutil.copyfile(WORK / "interpretation.json", work / "interpretation.json")
    return work


def with_named_diff(run, tmp_path, name, named, outside):
    """A work dir whose manifest names `named` as its diff, the diff copied to `outside` and handed in by the reports."""
    work = work_of(tmp_path, name)
    shutil.copyfile(work / "diff.patch", outside)
    for agent in ("code-reviewer", "code-qa"):
        path = work / f"{agent}.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(f"handed-in: {work / 'diff.patch'}", f"handed-in: {outside}"), encoding="utf-8")
    doc = document(work / "manifest.json")
    doc["diff"] = named
    (work / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")
    return work


def test_collect_a_manifest_that_is_not_an_object_is_an_input_error(run, tmp_path, gh_bin):
    """pablo-code-review collect: a manifest that is not an object is an input error"""
    work = work_of(tmp_path, "cli-manifest-list")
    path = work / "manifest.json"
    path.write_text("[]\n", encoding="utf-8")
    result = code_review(run, "collect", work)

    assert result.code == 2, str(result)
    assert output(result) == f"code-review: {path}: must be a JSON object", str(result)


def test_collect_a_manifest_without_a_required_key_is_an_input_error(run, tmp_path, gh_bin):
    """pablo-code-review collect: a manifest without a required key is an input error"""
    work = work_of(tmp_path, "cli-manifest-key")
    path = work / "manifest.json"
    path.write_text('{"diff": "diff.patch"}\n', encoding="utf-8")
    result = code_review(run, "collect", work)

    assert result.code == 2, str(result)
    assert output(result) == f'code-review: {path}: missing key "target"', str(result)


def test_collect_a_manifest_diff_with_dotdot_is_rejected(run, tmp_path, gh_bin):
    """pablo-code-review collect: a manifest diff with .. is rejected"""
    named = "../outside.patch"
    work = with_named_diff(run, tmp_path, "cli-diff-outside-dotdot", named, tmp_path / "outside.patch")
    result = code_review(run, "collect", work)

    assert result.code == 1, str(result)
    assert output(result) == (
        f"code-review: {work / 'manifest.json'}: diff must be a path inside the work dir: {named}"
    ), str(result)


def test_collect_a_manifest_diff_with_an_absolute_path_is_rejected(run, tmp_path, gh_bin):
    """pablo-code-review collect: a manifest diff with an absolute path is rejected"""
    outside = tmp_path / "absolute-outside.patch"
    work = with_named_diff(run, tmp_path, "cli-diff-outside-absolute", str(outside), outside)
    result = code_review(run, "collect", work)

    assert result.code == 1, str(result)
    assert output(result) == (
        f"code-review: {work / 'manifest.json'}: diff must be a path inside the work dir: {outside}"
    ), str(result)


def test_finalize_a_groups_json_that_is_not_an_object_is_an_input_error(run, tmp_path, gh_bin):
    """pablo-code-review finalize: a groups.json that is not an object is an input error"""
    work = collected(run, tmp_path, "cli-groups-list")
    path = work / "groups.json"
    path.write_text("[]\n", encoding="utf-8")
    result = code_review(run, "finalize", work)

    assert result.code == 2, str(result)
    assert output(result) == f"code-review: {path}: must be a JSON object", str(result)


def test_finalize_a_records_json_without_records_is_an_input_error(run, tmp_path, gh_bin):
    """pablo-code-review finalize: a records.json without records is an input error"""
    work = collected(run, tmp_path, "cli-records-key")
    path = work / "records.json"
    path.write_text('{"agents": {}}\n', encoding="utf-8")
    result = code_review(run, "finalize", work)

    assert result.code == 2, str(result)
    assert output(result) == f'code-review: {path}: missing key "records"', str(result)


def test_finalize_a_record_of_the_wrong_shape_is_one_input_error_line(run, tmp_path, gh_bin):
    """pablo-code-review finalize: a record of the wrong shape is one input-error line"""
    work = collected(run, tmp_path, "cli-records-shape")
    path = work / "records.json"
    doc = document(path)
    doc["records"] = [1]
    path.write_text(json.dumps(doc), encoding="utf-8")
    result = code_review(run, "finalize", work)
    got = output(result)

    assert result.code == 2, str(result)
    assert len(got.splitlines()) == 1, f"got {len(got.splitlines())} lines in {got!r}"
    assert got.startswith("code-review: finalize: an input file has an unexpected shape ("), str(result)


def test_comments_an_items_json_that_is_not_an_object_is_an_input_error(run, tmp_path, gh_bin):
    """pablo-code-review comments: an items.json that is not an object is an input error"""
    work = judged(run, tmp_path, "cli-items-list")
    path = work / "items.json"
    path.write_text("[]\n", encoding="utf-8")
    result = code_review(run, "comments", work)

    assert result.code == 2, str(result)
    assert output(result) == f"code-review: {path}: must be a JSON object", str(result)


def test_render_an_items_json_that_is_not_an_object_is_an_input_error(run, tmp_path, gh_bin):
    """pablo-code-review render: an items.json that is not an object is an input error"""
    work = judged(run, tmp_path, "cli-render-items")
    path = work / "items.json"
    path.write_text("[]\n", encoding="utf-8")
    result = code_review(run, "render", work)

    assert result.code == 2, str(result)
    assert output(result) == f"code-review: {path}: must be a JSON object", str(result)


def test_render_a_comments_json_that_is_not_an_object_is_an_input_error(run, tmp_path, gh_bin):
    """pablo-code-review render: a comments.json that is not an object is an input error"""
    work = judged(run, tmp_path, "cli-render-comments")
    path = work / "comments.json"
    path.write_text("[]\n", encoding="utf-8")
    result = code_review(run, "render", work)

    assert result.code == 2, str(result)
    assert output(result) == f"code-review: {path}: must be a JSON object", str(result)
