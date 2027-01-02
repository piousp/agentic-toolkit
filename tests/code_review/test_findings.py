"""Cases for `findings` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    add_history,
    code_review,
    document,
    output,
)

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
WORK = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
GOLDEN = PIPELINE / "expected-findings.md"
GOLDEN_REPORT = PIPELINE / "expected-report.md"
GOLDEN_DET = PIPELINE / "expected-findings-det.md"
EVIDENCE = FIXTURES / "checks" / "evidence-style-rules.json"
ROUND = "acme-widget-pr12-r1"


def finalized(run, tmp_path, name, evidence=None):
    """A collected copy of the pipeline work dir in `tmp_path/name/work`, merged and finalized; returns the out dir and the work dir."""
    case = tmp_path / name
    work = case / "work"
    work.mkdir(parents=True)
    shutil.copyfile(WORK / "manifest.json", work / "manifest.json")
    shutil.copyfile(WORK / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (WORK / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    collected = code_review(run, "collect", work)
    assert collected.code == 0, str(collected)
    add_history(work)
    if evidence is not None:
        tree = tmp_path / f"{name}-tree"
        tree.mkdir(parents=True)
        manifest = document(work / "manifest.json")
        manifest["repo"] = str(tree)
        (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        checked = code_review(run, "checks", work, "--evidence", evidence)
        assert checked.code == 0, str(checked)
    shutil.copyfile(MERGE, work / "merge.json")
    result = code_review(run, "finalize", work)
    assert result.code == 0, str(result)
    return case, work


def detail_section(lines, item_id):
    """The lines of the report detail section headed `### <item_id> `."""
    section = []
    inside = False
    for line in lines:
        if line.startswith("### "):
            inside = line.startswith(f"### {item_id} ")
        if inside:
            section.append(line)
    return section


def test_a_work_with_no_interpretation_json_and_no_comments_json_is_rendered(run, tmp_path):
    """pablo-code-review findings: a work with no interpretation.json and no comments.json is rendered"""
    case, work = finalized(run, tmp_path, "find-no-interpretation")
    found = case / f"{ROUND}-findings.md"
    result = code_review(run, "findings", work)

    assert result.code == 0, str(result)
    assert not (work / "interpretation.json").exists(), str(result)
    assert not (work / "comments.json").exists(), str(result)
    assert not (case / f"{ROUND}.md").exists(), f"out dir holds {sorted(path.name for path in case.iterdir())}"
    assert not (case / f"{ROUND}.html").exists(), f"out dir holds {sorted(path.name for path in case.iterdir())}"
    assert found.is_file() and found.stat().st_size > 0, f"findings {found} empty, output {output(result)!r}"


def test_the_findings_report_equals_the_golden(run, tmp_path):
    """pablo-code-review findings: the findings report equals the golden"""
    case, work = finalized(run, tmp_path, "find-golden")
    found = case / f"{ROUND}-findings.md"
    result = code_review(run, "findings", work)

    assert result.code == 0, str(result)
    assert found.read_bytes() == GOLDEN.read_bytes(), (
        f"findings differ, output {output(result)!r}, findings {found.read_text(encoding='utf-8')[:400]!r}"
    )


def test_the_findings_report_of_a_det_round_equals_the_golden(run, tmp_path):
    """pablo-code-review findings: the findings report of a round that ran checks --evidence between collect and finalize equals the det golden"""
    case, work = finalized(run, tmp_path, "find-det-golden", evidence=EVIDENCE)
    found = case / f"{ROUND}-findings.md"
    result = code_review(run, "findings", work)

    assert result.code == 0, str(result)
    assert found.read_bytes() == GOLDEN_DET.read_bytes(), (
        f"findings differ, output {output(result)!r}, findings {found.read_text(encoding='utf-8')[:400]!r}"
    )


def test_the_det_item_carries_the_det_source_and_its_five_fields(run, tmp_path):
    """pablo-code-review findings: the det item names det in its Sources column and prints the five fields of its record"""
    case, work = finalized(run, tmp_path, "find-det-item", evidence=EVIDENCE)
    result = code_review(run, "findings", work)

    assert result.code == 0, str(result)
    lines = (case / f"{ROUND}-findings.md").read_text(encoding="utf-8").splitlines()
    rows = [line for line in lines if line.startswith("| H3 |")]
    section = detail_section(lines, "H3")

    assert len(rows) == 1, f"H3 rows {rows}"
    assert [cell.strip() for cell in rows[0].strip("|").split("|")][3] == "det", f"H3 row {rows[0]!r}"
    assert section and section[0].startswith("### H3 HIGH pay.ts:29: style.cyclomatic: "), f"H3 section {section[:4]}"
    assert [line for line in section if line.startswith("- ")] == [
        "- Rule: style.cyclomatic",
        "- Class: A",
        "- Value: 24",
        "- Threshold: 20",
        "- Detail: charge has a cyclomatic complexity of 24",
    ], f"H3 section {section}"


def test_the_h2_detail_of_the_findings_report_says_it_was_raised_from_medium(run, tmp_path):
    """pablo-code-review findings: the H2 detail of the findings report says it was raised from MEDIUM"""
    case, work = finalized(run, tmp_path, "find-h2")
    result = code_review(run, "findings", work)

    assert result.code == 0, str(result)
    lines = (case / f"{ROUND}-findings.md").read_text(encoding="utf-8").splitlines()
    section = detail_section(lines, "H2")
    converged = [line for line in lines if line.startswith("Converged:")]

    assert section.count("Converged: raised from MEDIUM") == 1, f"H2 section {section[:8]}"
    assert len(converged) == 1, f"converged lines {converged}"


def test_the_success_line_names_the_file_and_the_verdict(run, tmp_path):
    """pablo-code-review findings: the success line names the file and the verdict"""
    case, work = finalized(run, tmp_path, "find-line")
    found = case / f"{ROUND}-findings.md"
    result = code_review(run, "findings", work)

    assert result.code == 0, str(result)
    assert output(result) == f"code-review: findings {found}; verdict: BLOCK", str(result)


def test_both_reports_of_a_round_coexist_and_re_running_one_leaves_the_other(run, tmp_path):
    """pablo-code-review findings: both reports of a round coexist and re-running one leaves the other"""
    case, work = finalized(run, tmp_path, "find-both")
    shutil.copyfile(WORK / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(WORK / "comments.json", work / "comments.json")
    report = case / f"{ROUND}.md"
    found = case / f"{ROUND}-findings.md"
    first_render = code_review(run, "render", work)
    first_findings = code_review(run, "findings", work)
    report_bytes = report.read_bytes()
    findings_bytes = found.read_bytes()
    second_render = code_review(run, "render", work)
    findings_kept = found.read_bytes() == findings_bytes
    second_findings = code_review(run, "findings", work)
    report_kept = report.read_bytes() == report_bytes
    listing = sorted(path.name for path in case.iterdir())

    assert (first_render.code, first_findings.code, second_render.code, second_findings.code) == (0, 0, 0, 0), (
        f"{first_render}\n{first_findings}\n{second_render}\n{second_findings}"
    )
    assert report.read_bytes() == GOLDEN_REPORT.read_bytes(), f"report differs, out dir holds {listing}"
    assert found.read_bytes() == GOLDEN.read_bytes(), f"findings differ, out dir holds {listing}"
    assert findings_kept, f"findings changed by a second render, out dir holds {listing}"
    assert report_kept, f"report changed by a second findings run, out dir holds {listing}"


def test_two_runs_under_different_hash_seeds_are_byte_identical(run, tmp_path):
    """pablo-code-review findings: two runs under different hash seeds are byte-identical"""
    founds = []
    for seed in (1, 2):
        case, work = finalized(run, tmp_path, f"find-seed{seed}")
        result = code_review(run, "findings", work, env={"PYTHONHASHSEED": str(seed)})
        assert result.code == 0, str(result)
        founds.append(case / f"{ROUND}-findings.md")
    first, second = (path.read_bytes() for path in founds)

    assert first == second, f"findings differ under seeds 1 and 2: {first[:400]!r} / {second[:400]!r}"


def test_the_findings_report_carries_no_flowchart_no_objectives_and_no_draft(run, tmp_path):
    """pablo-code-review findings: the findings report carries no flowchart, no objectives and no draft"""
    case, work = finalized(run, tmp_path, "find-plain")
    result = code_review(run, "findings", work)

    assert result.code == 0, str(result)
    found = case / f"{ROUND}-findings.md"
    text = found.read_text(encoding="utf-8")
    lines = text.splitlines()

    assert "mermaid" not in text.lower(), f"{found} holds a flowchart"
    assert "Objectives:" not in text, f"{found} holds objectives"
    assert "Draft comment" not in text, f"{found} holds a draft comment"
    assert not any(line.startswith("## Explanation") for line in lines), f"{found} holds an explanation section"
