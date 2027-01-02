"""Cases for `checks` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    REPORTS,
    code_review,
    digest,
    document,
    edited,
    output,
    record,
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


def document_fault(change):
    """An edit of an evidence document text applying `change` to its document."""
    return lambda text: json.dumps(change(json.loads(text)), indent=2) + "\n"


def finding_fault(change):
    """An edit of an evidence document text applying `change` to its first finding."""
    return document_fault(lambda doc: {**doc, "findings": [change(doc["findings"][0])]})


def file_row_fault(change):
    """An edit of an evidence document text applying `change` to its first files row."""
    return document_fault(lambda doc: {**doc, "files": [change(doc["files"][0])]})


def without(mapping, key):
    """The mapping without `key`."""
    return {name: value for name, value in mapping.items() if name != key}


# case id, the edit that breaks the closed agentic-checks/evidence/v1 document, and what the refusal names.
EVIDENCE_FAULTS = [
    ("unknown-top-level-key", document_fault(lambda doc: {**doc, "signal": "threshold"}), "signal"),
    ("missing-top-level-key", document_fault(lambda doc: without(doc, "base")), "base"),
    ("second-schema-value", document_fault(lambda doc: {**doc, "schema": "agentic-checks/evidence/v2"}), "schema"),
    ("finding-missing-detail", finding_fault(lambda finding: without(finding, "detail")), "detail"),
    ("finding-unknown-key", finding_fault(lambda finding: {**finding, "weight": 3}), "weight"),
    ("finding-severity-key", finding_fault(lambda finding: {**finding, "severity": "HIGH"}), "severity"),
    ("boolean-line", finding_fault(lambda finding: {**finding, "line": True}), "line"),
    ("three-key-files-row", file_row_fault(lambda row: without(row, "changedLines")), "changedLines"),
    ("not-json", lambda text: "{not json\n", "agentic-checks/evidence/v1"),
]


@pytest.mark.parametrize(
    ("case", "edit", "needle"),
    EVIDENCE_FAULTS,
    ids=[case for case, _, _ in EVIDENCE_FAULTS],
)
def test_a_malformed_evidence_document_exits_1_one_line_per_violation(run, tmp_path, case, edit, needle):
    """pablo-code-review checks: an evidence document outside the closed agentic-checks/evidence/v1 shape exits 1 naming each violation"""
    work = collected(run, tmp_path, f"checks-malformed-evidence-{case}")
    path = tmp_path / "evidence.json"
    path.write_text(edited(EVIDENCE, edit), encoding="utf-8")
    result = code_review(run, "checks", work, "--evidence", path)

    assert result.code == 1, f"{case}: {result}"
    lines = result.err.strip().splitlines()
    assert len(lines) == 1, f"{case}: {result}"
    assert lines[0].startswith(f"code-review: {path}: "), f"{case}: {result}"
    assert needle in lines[0], f"{case}: {result}"
    assert not (work / "checks.json").exists(), f"{case}: {result}"


def with_finding_ids(*identifiers):
    """An edit of an evidence document text whose findings carry `identifiers`, one finding per id."""
    def rebase(doc):
        first = doc["findings"][0]
        return {**doc, "findings": [{**first, "id": identifier} for identifier in identifiers]}
    return document_fault(rebase)


# case id, the finding ids of each evidence document the flags name, the document the refusal names, and the ids it names.
FINDING_ID_FAULTS = [
    ("repeated-id", (("det.F1",), ("det.F1",)), 1, ("det.F1",)),
    ("malformed-ids", (("F1", "det.F0"),), 0, ("F1", "det.F0")),
]


@pytest.mark.parametrize(
    ("case", "documents", "refused", "needles"),
    FINDING_ID_FAULTS,
    ids=[case for case, _, _, _ in FINDING_ID_FAULTS],
)
def test_a_repeated_or_malformed_finding_id_exits_1(run, tmp_path, case, documents, refused, needles):
    """pablo-code-review checks: a repeated or malformed finding id exits 1 naming the id"""
    work = collected(run, tmp_path, f"checks-finding-id-{case}")
    paths = []
    for index, identifiers in enumerate(documents):
        path = tmp_path / f"{case}-{index}.json"
        path.write_text(edited(EVIDENCE, with_finding_ids(*identifiers)), encoding="utf-8")
        paths.append(path)
    flags = [argument for evidence in paths for argument in ("--evidence", evidence)]
    result = code_review(run, "checks", work, *flags)

    assert result.code == 1, f"{case}: {result}"
    lines = result.err.strip().splitlines()
    assert len(lines) == len(needles), f"{case}: {result}"
    for line in lines:
        assert line.startswith(f"code-review: {paths[refused]}: "), f"{case}: {result}"
    for needle in needles:
        assert any(needle in line for line in lines), f"{case}: {result}"
    assert not (work / "checks.json").exists(), f"{case}: {result}"


# one class A, one class B and one class C finding of the style.rules check.
CLASS_FINDINGS = [
    {
        "id": "det.F1",
        "rule": "style.cyclomatic",
        "class": "A",
        "path": "src/pay.ts",
        "line": 29,
        "value": 24,
        "threshold": 20,
        "detail": "charge has a cyclomatic complexity of 24",
    },
    {
        "id": "det.F2",
        "rule": "style.cognitive",
        "class": "B",
        "path": "src/pay.ts",
        "line": 44,
        "value": 9,
        "threshold": None,
        "detail": "refund nests eight branches",
    },
    {
        "id": "det.F3",
        "rule": "style.nesting",
        "class": "C",
        "path": "src/pay.ts",
        "line": 51,
        "value": 12,
        "threshold": 4,
        "detail": "settle nests twelve levels",
    },
]


def test_class_a_and_b_findings_become_det_records_and_class_c_stays_in_checks_json(run, tmp_path):
    """pablo-code-review checks: a class A or B finding becomes one det record and a class C finding stays in checks.json"""
    work = collected(run, tmp_path, "checks-det-records")
    path = tmp_path / "det-classes.json"
    path.write_text(
        edited(EVIDENCE, document_fault(lambda doc: {**doc, "findings": CLASS_FINDINGS})),
        encoding="utf-8",
    )
    result = code_review(run, "checks", work, "--evidence", path)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: checks ok; checks: 4; findings: 3; records: 2", str(result)
    records = document(work / "records.json")
    assert record(records, "det.F1") == {
        "key": "det.F1",
        "source": "det",
        "ref": "F1",
        "agent_severity": "HIGH",
        "severity": "HIGH",
        "title": "style.cyclomatic: charge has a cyclomatic complexity of 24",
        "locations": [{"path": "src/pay.ts", "start": 29, "end": 29}],
        "fields": [
            ["Rule", "style.cyclomatic"],
            ["Class", "A"],
            ["Value", "24"],
            ["Threshold", "20"],
            ["Detail", "charge has a cyclomatic complexity of 24"],
        ],
        "demoted_from": None,
    }, str(result)
    assert record(records, "det.F2") == {
        "key": "det.F2",
        "source": "det",
        "ref": "F2",
        "agent_severity": "MEDIUM",
        "severity": "MEDIUM",
        "title": "style.cognitive: refund nests eight branches",
        "locations": [{"path": "src/pay.ts", "start": 44, "end": 44}],
        "fields": [
            ["Rule", "style.cognitive"],
            ["Class", "B"],
            ["Value", "9"],
            ["Threshold", "null"],
            ["Detail", "refund nests eight branches"],
        ],
        "demoted_from": None,
    }, str(result)
    assert record(records, "det.F3") is None, str(result)
    assert document(work / "checks.json")["findings"] == [
        {"check": "style.rules", **finding} for finding in CLASS_FINDINGS
    ], str(result)


def quiet_round(run, tmp_path, name, config=None):
    """A collected one-agent round whose reviewer reports no defect, its tree holding `config` when one is given."""
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    tree = tmp_path / f"{name}-tree"
    tree.mkdir(parents=True, exist_ok=True)
    manifest = document(PIPELINE / "manifest.json")
    manifest.update({"agents": ["code-reviewer"], "repo": str(tree)})
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.copyfile(PIPELINE / "diff.patch", work / "diff.patch")
    report = (REPORTS / "code-reviewer" / "valid-empty.md").read_text(encoding="utf-8")
    (work / "code-reviewer.md").write_text(
        report.replace("/work/diff.patch", str(work / "diff.patch")), encoding="utf-8"
    )
    if config is not None:
        (tree / "checks.config.json").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    return work


def test_the_severity_of_a_det_item_and_the_verdict_follow_the_configured_rule(run, tmp_path):
    """pablo-code-review finalize: a severity.<rule> of the reviewed tree overrides the class default and the verdict follows it"""
    class_b = tmp_path / "evidence-class-b.json"
    class_b.write_text(
        edited(EVIDENCE, finding_fault(lambda finding: {**finding, "class": "B"})), encoding="utf-8"
    )
    rounds = [
        ("det-class-b", class_b, None, "MEDIUM", "PASS"),
        ("det-class-a", EVIDENCE, None, "HIGH", "NEEDS WORK"),
        ("det-class-a-block", EVIDENCE, {"severity.style.cyclomatic": "BLOCK"}, "BLOCK", "BLOCK"),
    ]
    for name, evidence, config, severity, verdict in rounds:
        work = quiet_round(run, tmp_path, name, config)
        checked = code_review(run, "checks", work, "--evidence", evidence)
        finalized = code_review(run, "finalize", work)

        assert checked.code == 0, f"{name}: {checked}"
        assert finalized.code == 0, f"{name}: {finalized}"
        items = document(work / "items.json")
        assert len(items["items"]) == 1, f"{name}: {finalized}"
        assert (items["items"][0]["severity"], items["verdict"]) == (severity, verdict), f"{name}: {finalized}"


def tool_document(path, tool, identifier, detail):
    """An evidence document at `path` whose single class A finding is `identifier` of the check `tool` with `detail`."""
    path.write_text(
        edited(
            EVIDENCE,
            document_fault(
                lambda doc: {
                    **doc,
                    "tool": tool,
                    "findings": [{**doc["findings"][0], "id": identifier, "detail": detail}],
                }
            ),
        ),
        encoding="utf-8",
    )
    return path


def test_the_declared_check_order_governs_the_checks_entries_and_the_finding_ids(run, tmp_path):
    """pablo-code-review checks: the declared check order is the one home of the checks entries and the round-global finding ids"""
    work = collected(run, tmp_path, "checks-declared-order")
    mutation = tool_document(tmp_path / "mutation.json", "mutation.diff", "det.F1", "the changed line survives")
    coverage = tool_document(tmp_path / "coverage.json", "coverage.patch", "det.F2", "charge is never called")
    result = code_review(run, "checks", work, "--evidence", mutation, "--evidence", coverage)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: checks ok; checks: 3; findings: 2; records: 2", str(result)
    sealed = document(work / "checks.json")
    assert sealed["checks"] == [
        {
            "id": "coverage.patch",
            "status": "failed",
            "metrics": {"files": 1, "findings": 1},
            "evidenceSha256": digest(coverage),
        },
        {"id": "duplication.changed", "status": "skipped", "metrics": {}, "evidenceSha256": None},
        {
            "id": "mutation.diff",
            "status": "failed",
            "metrics": {"files": 1, "findings": 1},
            "evidenceSha256": digest(mutation),
        },
    ], str(result)
    assert [(row["id"], row["check"]) for row in sealed["findings"]] == [
        ("det.F1", "coverage.patch"),
        ("det.F2", "mutation.diff"),
    ], str(result)
    records = document(work / "records.json")
    assert record(records, "det.F1")["title"] == "style.cyclomatic: charge is never called", str(result)
    assert record(records, "det.F2")["title"] == "style.cyclomatic: the changed line survives", str(result)


def group_keys(work):
    """The group name and the member keys of every candidate group of a round."""
    return [
        (group["group"], [member["key"] for member in group["members"]])
        for group in document(work / "groups.json")["groups"]
    ]


def test_checks_recomputes_the_groups_so_a_det_record_groups_with_a_reviewer_record(run, tmp_path):
    """pablo-code-review checks: a det record on a line a reviewer record cites joins that reviewer record's candidate group"""
    work = collected(run, tmp_path, "checks-groups")
    result = code_review(run, "checks", work, "--evidence", new_util_evidence(tmp_path))

    assert result.code == 0, str(result)
    assert group_keys(work) == [("g1", ["tr.F2", "det.F1"]), ("g2", ["qa.F2", "cr.F2"])], str(result)


def new_util_evidence(tmp_path, name="evidence-new-util.json"):
    """An evidence document whose single class A finding cites the changed line src/new-util.ts:2."""
    path = tmp_path / name
    path.write_text(
        edited(EVIDENCE, finding_fault(lambda finding: {**finding, "path": "src/new-util.ts", "line": 2})),
        encoding="utf-8",
    )
    return path


def written_bytes(work, names):
    """The bytes of the named files of a round."""
    return {name: (work / name).read_bytes() for name in names}


def test_rerunning_checks_replaces_the_records_the_groups_and_the_checks_without_duplicating_a_det_record(run, tmp_path):
    """pablo-code-review checks: a second checks run rewrites records.json, groups.json and checks.json byte for byte with one record per key"""
    work = collected(run, tmp_path, "checks-rerun")
    path = new_util_evidence(tmp_path)
    first = code_review(run, "checks", work, "--evidence", path)
    before = written_bytes(work, ("records.json", "groups.json", "checks.json"))
    second = code_review(run, "checks", work, "--evidence", path)

    assert (first.code, second.code) == (0, 0), f"{first} {second}"
    assert written_bytes(work, ("records.json", "groups.json", "checks.json")) == before, str(second)
    keys = [row["key"] for row in document(work / "records.json")["records"]]
    assert [key for key in keys if key.startswith("det.")] == ["det.F1"], str(second)
    assert len(keys) == len(set(keys)), str(second)


def class_evidence(tmp_path, name, finding):
    """An evidence document at `tmp_path/name` whose single finding is `finding` under the round's first id."""
    path = tmp_path / name
    path.write_text(
        edited(EVIDENCE, finding_fault(lambda original: {**finding, "id": "det.F1"})), encoding="utf-8"
    )
    return path


def test_a_class_c_finding_alone_leaves_no_det_record_and_the_round_passes(run, tmp_path):
    """pablo-code-review finalize: a class C finding stays in checks.json and leaves an otherwise quiet round passing"""
    work = quiet_round(run, tmp_path, "det-class-c")
    path = class_evidence(tmp_path, "evidence-class-c.json", CLASS_FINDINGS[2])
    checked = code_review(run, "checks", work, "--evidence", path)
    finalized = code_review(run, "finalize", work)

    assert (checked.code, finalized.code) == (0, 0), f"{checked} {finalized}"
    records = document(work / "records.json")
    assert [row["key"] for row in records["records"] if row["key"].startswith("det.")] == [], str(checked)
    sealed = document(work / "checks.json")
    assert sealed["findings"] == [{"check": "style.rules", **CLASS_FINDINGS[2], "id": "det.F1"}], str(checked)
    assert [entry for entry in sealed["checks"] if entry["id"] == "style.rules"] == [
        {"id": "style.rules", "status": "ok", "metrics": {"files": 1, "findings": 1}, "evidenceSha256": digest(path)}
    ], str(checked)
    items = document(work / "items.json")
    assert (items["items"], items["verdict"]) == ([], "PASS"), str(finalized)


def test_a_class_b_finding_alone_passes_until_the_configured_rule_raises_it(run, tmp_path):
    """pablo-code-review finalize: a class B det item passes at MEDIUM and needs work when severity.<rule> raises it to HIGH"""
    class_b = class_evidence(tmp_path, "evidence-class-b.json", CLASS_FINDINGS[1])
    rounds = [
        ("det-class-b", None, "MEDIUM", "PASS"),
        ("det-class-b-raised", {"severity.style.cognitive": "HIGH"}, "HIGH", "NEEDS WORK"),
    ]
    for name, config, severity, verdict in rounds:
        work = quiet_round(run, tmp_path, name, config)
        checked = code_review(run, "checks", work, "--evidence", class_b)
        finalized = code_review(run, "finalize", work)

        assert (checked.code, finalized.code) == (0, 0), f"{name}: {checked} {finalized}"
        assert record(document(work / "records.json"), "det.F1")["severity"] == severity, f"{name}: {checked}"
        items = document(work / "items.json")
        assert len(items["items"]) == 1, f"{name}: {finalized}"
        assert (items["items"][0]["severity"], items["verdict"]) == (severity, verdict), f"{name}: {finalized}"
