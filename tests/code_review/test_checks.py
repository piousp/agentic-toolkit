"""Cases for `checks` of skills/coding/pablo-code-review/scripts/code_review.py."""

import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    code_review,
    document,
    output,
)

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline" / "acme-widget-pr12-r1.work"
CHECKS_SCHEMA = "pablo-code-review/checks/v1"
CHECK_IDS = ("coverage.patch", "duplication.changed", "mutation.diff")


def collected(run, tmp_path, name):
    """A collected copy of the pipeline work dir in `tmp_path/name`, its reports naming its own diff."""
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PIPELINE / "manifest.json", work / "manifest.json")
    shutil.copyfile(PIPELINE / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (PIPELINE / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    return work


def test_checks_writes_checks_json_with_the_published_schema(run, tmp_path):
    """pablo-code-review checks: a collected round with no evidence writes the sealed checks document"""
    work = collected(run, tmp_path, "checks-empty")
    result = code_review(run, "checks", work)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: checks ok; checks: 3; findings: 0; records: 0", str(result)
    assert document(work / "checks.json") == {
        "schema": CHECKS_SCHEMA,
        "checks": [
            {"id": identifier, "status": "skipped", "metrics": {}, "evidenceSha256": None}
            for identifier in CHECK_IDS
        ],
        "findings": [],
    }, str(result)
