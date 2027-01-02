"""Cases for `checks` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    code_review,
    digest,
    document,
    output,
)

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline" / "acme-widget-pr12-r1.work"
EVIDENCE = FIXTURES / "checks" / "evidence-style-rules.json"
CHECKS_SCHEMA = "pablo-code-review/checks/v1"
CHECK_IDS = ("coverage.patch", "duplication.changed", "mutation.diff")
CONFIG_DEFAULTS = {
    "coverage.min": 80,
    "complexity.cyclomatic": 20,
    "complexity.depth": 4,
    "complexity.length": 50,
    "duplication.max": 5,
    "mutation.high": 80,
    "mutation.low": 60,
    "mutation.break": None,
    "mutation.timeoutFactor": 1.5,
    "mutation.timeoutMs": 5000,
    "mutation.budgetMs": 60000,
    "mutation.overheadMs": 0,
}


def collected(run, tmp_path, name):
    """A collected copy of the pipeline work dir in `tmp_path/name`, its reports naming its own diff and its manifest an empty reviewed tree."""
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PIPELINE / "manifest.json", work / "manifest.json")
    tree = tmp_path / f"{name}-tree"
    tree.mkdir(parents=True, exist_ok=True)
    manifest = document(work / "manifest.json")
    manifest["repo"] = str(tree)
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.copyfile(PIPELINE / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (PIPELINE / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    return work


def with_config(run, tmp_path, name, config):
    """A collected round whose tree holds a `checks.config.json` of `config`, and the tree."""
    work = collected(run, tmp_path, name)
    tree = tmp_path / f"{name}-tree"
    tree.mkdir(parents=True, exist_ok=True)
    manifest = document(work / "manifest.json")
    manifest["repo"] = str(tree)
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (tree / "checks.config.json").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return work, tree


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


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("coverage.minimum", 80),
        ("coverage.min", True),
        ("mutation.break", 0.5),
        ("mutation.timeoutFactor", None),
        ("severity.style.unknown", "HIGH"),
        ("severity.style.cyclomatic", "CRITICAL"),
    ],
)
def test_a_malformed_config_exits_2_naming_the_key(run, tmp_path, key, value):
    """pablo-code-review checks: a checks.config.json outside the published contract stops the command naming the key"""
    work, tree = with_config(run, tmp_path, "checks-config", {**CONFIG_DEFAULTS, key: value})
    result = code_review(run, "checks", work)

    assert result.code == 2, str(result)
    lines = result.err.strip().splitlines()
    assert len(lines) == 1, str(result)
    assert lines[0].startswith(f"code-review: {tree / 'checks.config.json'}: "), str(result)
    assert key in lines[0], str(result)


def test_a_manifest_naming_no_readable_tree_exits_2(run, tmp_path):
    """pablo-code-review checks: a manifest naming no readable tree stops the command naming the repo key"""
    work = collected(run, tmp_path, "checks-missing-tree")
    manifest = document(work / "manifest.json")
    manifest["repo"] = str(tmp_path / "checks-missing-tree-absent")
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    result = code_review(run, "checks", work)

    assert result.code == 2, str(result)
    lines = result.err.strip().splitlines()
    assert len(lines) == 1, str(result)
    assert lines[0].startswith(f"code-review: {work / 'manifest.json'}: "), str(result)
    assert "repo" in lines[0], str(result)


def test_the_evidence_tool_sha256_and_metrics_land_in_checks_json(run, tmp_path):
    """pablo-code-review checks: one evidence document records its tool, its sha256 and its metrics in checks.json"""
    work = collected(run, tmp_path, "checks-evidence")
    result = code_review(run, "checks", work, "--evidence", EVIDENCE)

    assert result.code == 0, str(result)
    entry = {
        "id": "style.rules",
        "status": "failed",
        "metrics": {"files": 1, "findings": 1},
        "evidenceSha256": digest(EVIDENCE),
    }
    assert entry in document(work / "checks.json")["checks"], str(result)
