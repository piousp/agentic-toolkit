"""Cases for `parse --agent code-qa` of skills/coding/pablo-code-review/scripts/code_review.py."""

import re

import pytest

from code_review.helpers import (
    QA_REPORTS,
    code_review,
    edited,
    field_of,
    output,
    parsed,
    record,
    without_lines,
)

pytestmark = pytest.mark.in_process

# The failure scenario the valid report wraps over three lines.
JOINED_SCENARIO = (
    "an order with subtotal 20.00 and a 25.00 discount code reaches applyDiscount; "
    "the subtraction is not clamped, so total = -5.00 and checkout() refunds the customer 5.00 on a new order."
)

LEFTOVER_LINE = 26

QA_KEYS = ["qa.F1", "qa.F2", "qa.F3", "qa.Q1", "qa.Q2", "qa.N1"]

# label, the rule the stderr line names, the fixture it edits and the edit of its text.
REJECTED = [
    (
        "severity that is not non-increasing is rejected",
        "most severe",
        "valid.md",
        lambda text: text.replace("1. [BLOCK]", "1. [LOW]"),
    ),
    (
        "finding numbering other than 1..n is rejected",
        "numbered 1..n",
        "valid.md",
        lambda text: text.replace("2. [BLOCK]", "3. [BLOCK]"),
    ),
    (
        "a missing mandatory label is rejected",
        "lacks Evidence",
        "valid.md",
        lambda text: without_lines(text, "   Evidence: src/order.ts"),
    ),
    (
        "an invalid Lens value is rejected",
        "Lens is one of",
        "valid.md",
        lambda text: text.replace("Lens: data", "Lens: gravity"),
    ),
    (
        "a backwards range is rejected",
        "ends before it starts",
        "valid.md",
        lambda text: text.replace("1. [BLOCK] src/order.ts:10-14:", "1. [BLOCK] src/order.ts:14-10:"),
    ),
    (
        "a declined reply followed by a line is rejected",
        "the first line is",
        "diff-unavailable.md",
        lambda text: text + "one more line\n",
    ),
    (
        "a label with no text and no continuation line is rejected",
        "the label Failure scenario has no text",
        "valid.md",
        lambda text: text.replace(
            "   Failure scenario: two tests in one process set retries to 0 and 3; the later test reads the earlier value and asserts on the wrong number of calls.\n",
            "   Failure scenario:\n",
        ),
    ),
    (
        "a Lens value on the next line outside the vocabulary is rejected",
        "Lens is one of",
        "valid.md",
        lambda text: text.replace("Lens: data", "Lens:\n   nonsense"),
    ),
    (
        "a Lens value joined by a slash to a token outside the vocabulary is rejected",
        "Lens is one of",
        "valid.md",
        lambda text: text.replace("Lens: data", "Lens: business-rule / gravity"),
    ),
    (
        "a finding header listing several locations is rejected",
        "a finding header is",
        "valid.md",
        lambda text: text.replace("1. [BLOCK] src/order.ts:10-14:", "1. [BLOCK] src/order.ts:10,12:"),
    ),
    (
        "a HIGH finding closed with the verdict BLOCK is rejected",
        "the verdict is BLOCK with a BLOCK finding, NEEDS WORK with a HIGH finding, a HIGH entry or a [GATING] question, PASS otherwise",
        "valid.md",
        lambda text: text.replace("[BLOCK]", "[HIGH]"),
    ),
    (
        "a [GATING] question beside MEDIUM findings and the verdict PASS is rejected",
        "the verdict is BLOCK with a BLOCK finding",
        "valid.md",
        lambda text: text.replace("[BLOCK]", "[MEDIUM]").replace("### Verdict: BLOCK", "### Verdict: PASS"),
    ),
    (
        "NEEDS WORK with no HIGH finding and no [GATING] question is rejected",
        "the verdict is BLOCK with a BLOCK finding",
        "valid-empty.md",
        lambda text: text.replace("### Verdict: PASS", "### Verdict: NEEDS WORK"),
    ),
    (
        "a BLOCK finding without Fix is rejected",
        "finding 1 lacks Fix",
        "valid.md",
        lambda text: without_lines(text, "   Fix: deterministic check"),
    ),
    (
        "a finding without Evidence is rejected",
        "finding 3 lacks Evidence",
        "valid.md",
        lambda text: without_lines(text, "   Evidence: src/pay.ts:31-33"),
    ),
    (
        "a Fix outside the four branches is rejected",
        "Fix is",
        "valid.md",
        lambda text: text.replace("Fix: API change - charge", "Fix: rewrite it - charge"),
    ),
    (
        "a NIT before a LOW is out of order",
        "findings run from the most severe to the least",
        "valid.md",
        lambda text: text.replace("2. [BLOCK]", "2. [NIT]"),
    ),
    (
        "the verdict NEEDS CLARIFICATION is rejected",
        "the verdict line is",
        "valid.md",
        lambda text: text.replace("### Verdict: BLOCK", "### Verdict: NEEDS CLARIFICATION"),
    ),
    (
        "the heading Open Questions / Doubts is rejected",
        "expected the heading `### Open Questions`",
        "valid.md",
        lambda text: text.replace("### Open Questions", "### Open Questions / Doubts"),
    ),
    (
        "the label Premises is rejected",
        "finding 1 lacks Evidence",
        "valid.md",
        lambda text: text.replace("   Evidence: src/order.ts", "   Premises: src/order.ts"),
    ),
    (
        "No diff to review. is no declined line",
        "the first line is",
        "no-changes.md",
        lambda text: "No diff to review.\n",
    ),
    (
        "a note without its bullet is rejected",
        "a note under the verdict is",
        "valid.md",
        lambda text: text.replace("- Residual risk:", "Residual risk:"),
    ),
]

# label, the fixture it edits, the record, the label of the record and the value accepted.
ACCEPTED_LABELS = [
    (
        "a label with its text on the next lines joins them",
        "valid.md",
        "qa.F1",
        "Failure scenario",
        JOINED_SCENARIO,
        lambda text: text.replace("Failure scenario: an order", "Failure scenario:\n   an order"),
    ),
    (
        "a Lens value on the next line is accepted",
        "valid.md",
        "qa.F1",
        "Lens",
        "logic",
        lambda text: text.replace("Lens: data", "Lens:\n   logic"),
    ),
    (
        "two Lens values joined by a slash are accepted",
        "valid.md",
        "qa.F1",
        "Lens",
        "business-rule / regression",
        lambda text: text.replace("Lens: data", "Lens: business-rule / regression"),
    ),
    (
        "two Lens values joined by a comma are accepted",
        "valid.md",
        "qa.F1",
        "Lens",
        "data, oracle",
        lambda text: text.replace("Lens: data", "Lens: data, oracle"),
    ),
]

# label, the fixture it edits, the record, the field of the record and the value accepted.
ACCEPTED_FIELDS = [
    (
        "a HIGH finding closed with NEEDS WORK is accepted",
        "valid.md",
        "qa.F1",
        "severity",
        "HIGH",
        lambda text: text.replace("[BLOCK]", "[HIGH]")
        .replace("- [GATING] (no file)", "- (no file)")
        .replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK"),
    ),
    (
        "a [GATING] question closed with NEEDS WORK is accepted and marked",
        "valid-empty.md",
        "qa.Q1",
        "fields",
        [["Gating", "yes"]],
        lambda text: text.replace("- (none)", "- [GATING] (no file) - Is the rule in the ticket? - ask the owner").replace(
            "### Verdict: PASS", "### Verdict: NEEDS WORK"
        ),
    ),
    (
        "a note under the verdict becomes one FYI record",
        "valid.md",
        "qa.N1",
        "title",
        "Residual risk: the deployed configuration that may override the retry count of src/pay.ts was not read.",
        lambda text: text,
    ),
    (
        "a note continues on an indented line",
        "valid.md",
        "qa.N1",
        "title",
        "Residual risk: the deployed configuration that may override the retry count of src/pay.ts was not read. Nothing else.",
        lambda text: text.replace("was not read.\n", "was not read.\n  Nothing else.\n"),
    ),
]


def ids_of(cases):
    """The case ids, each the label the bash runner printed for that case."""
    return [f"pablo-code-review parse code-qa: {case[0]}" for case in cases]


def variant(tmp_path, fixture, edit):
    """Write the edited copy of one report fixture and return its path."""
    file = tmp_path / "variant.md"
    file.write_text(edited(QA_REPORTS / fixture, edit), encoding="utf-8")
    return file


def test_one_record_per_finding_question_and_note(run):
    """pablo-code-review parse code-qa: one record per finding, question and note"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    keys = [item["key"] for item in parsed(result)["records"]]
    assert keys == QA_KEYS, f"keys {keys}, stderr {result.err.strip()!r}"


def test_wrapped_label_lines_join(run):
    """pablo-code-review parse code-qa: wrapped label lines join"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    got = field_of(parsed(result), "qa.F1", "Failure scenario")
    assert got == JOINED_SCENARIO, f"got {got!r}, want {JOINED_SCENARIO!r}"


def test_a_range_keeps_both_ends(run):
    """pablo-code-review parse code-qa: a range keeps both ends"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    got = record(parsed(result), "qa.F1")["locations"]
    assert got == [{"end": 14, "path": "src/order.ts", "start": 10}], f"got {got!r}"


def test_a_wrapped_header_is_rejected(run):
    """pablo-code-review parse code-qa: a wrapped header is rejected"""
    report = QA_REPORTS / "invalid-wrapped-header.md"
    result = code_review(run, "parse", "--agent", "code-qa", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out.startswith(f"code-review: {report}:16: "), out


def test_a_verdict_contradicting_the_findings_is_rejected(run):
    """pablo-code-review parse code-qa: a verdict contradicting the findings is rejected"""
    report = QA_REPORTS / "invalid-verdict.md"
    result = code_review(run, "parse", "--agent", "code-qa", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out.startswith(f"code-review: {report}:30: "), out


def test_diff_unavailable_is_a_declined_review(run):
    """pablo-code-review parse code-qa: DIFF_UNAVAILABLE is a declined review"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "diff-unavailable.md")

    assert result.code == 4, str(result)
    status = parsed(result)["status"]
    assert status == "diff_unavailable", f"status {status!r}, stderr {result.err.strip()!r}"
    assert result.err.strip() == "code-review: code-qa did not review: DIFF_UNAVAILABLE: /work/missing.patch", str(result)


def test_an_empty_review_gives_no_record(run):
    """pablo-code-review parse code-qa: an empty review gives no record"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid-empty.md")

    assert result.code == 0, str(result)
    doc = parsed(result)
    assert doc["verdict"] == "PASS", f"verdict {doc['verdict']!r}"
    assert doc["records"] == [], f"records {doc['records']}"


def test_a_report_that_still_carries_an_integration_coverage_section_is_rejected(run, tmp_path):
    """pablo-code-review parse code-qa: a report that still carries an Integration Coverage section is rejected"""
    report = variant(
        tmp_path,
        "valid.md",
        lambda text: text.replace(
            "### Open Questions",
            "### Integration Coverage\n- src/pay.ts:30: COVERED (charge_retries_after_timeout)\n\n### Open Questions",
        ),
    )
    result = code_review(run, "parse", "--agent", "code-qa", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out.startswith(f"code-review: {report}:{LEFTOVER_LINE}: expected the heading `### Open Questions`"), out


def test_the_parsed_report_carries_no_coverage_key(run):
    """pablo-code-review parse code-qa: the parsed report carries no coverage key"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    keys = sorted(parsed(result))
    want = ["agent", "detail", "diff_source", "records", "residual_risk", "schema", "status", "verdict"]
    assert keys == want, f"keys {keys}"


def test_crlf_input_is_accepted(run, tmp_path, cr_scripts):
    """pablo-code-review parse code-qa: CRLF input is accepted"""
    import report_parsers

    source = QA_REPORTS / "valid.md"
    report = tmp_path / "crlf.md"
    report.write_bytes(source.read_bytes().replace(b"\n", b"\r\n"))
    result = code_review(run, "parse", "--agent", "code-qa", report)
    lf = source.read_bytes().decode()
    crlf = report.read_bytes().decode()

    assert result.code == 0, str(result)
    assert crlf != lf, "the CRLF copy holds the same text as the fixture"
    assert report_parsers.parse_report("code-qa", crlf) == report_parsers.parse_report("code-qa", lf), (
        f"the module reads CRLF and LF apart, output {output(result)[:200]!r}"
    )


def test_the_label_order_the_numbering_and_the_single_diff_line_accept_a_report(run):
    """pablo-code-review parse code-qa: the label order, the numbering and the single diff line accept a report"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid-rules.md")

    assert result.code == 0, str(result)
    keys = [item["key"] for item in parsed(result)["records"]]
    assert keys == ["qa.F1", "qa.F2"], f"keys {keys}, stderr {result.err.strip()!r}"


def test_a_label_out_of_order_is_rejected(run):
    """pablo-code-review parse code-qa: a label out of order is rejected"""
    report = QA_REPORTS / "invalid-label-order.md"
    result = code_review(run, "parse", "--agent", "code-qa", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out.startswith(f"code-review: {report}:8: the labels come once each"), out


def test_one_pass_reports_every_violation_not_only_the_first(run):
    """pablo-code-review parse code-qa: one pass reports every violation, not only the first"""
    report = QA_REPORTS / "invalid-multiple.md"
    result = code_review(run, "parse", "--agent", "code-qa", report)
    out = output(result)
    lines = out.splitlines()

    assert result.code == 1, str(result)
    assert len(lines) == 3, f"lines {len(lines)}, output {out!r}"
    assert out.startswith(f"code-review: {report}:3: the header holds one"), out
    assert "14: the labels come once each" in out, out
    assert "16: findings are numbered 1..n, this one should be 3" in out, out


def test_a_finding_ref_is_its_id(run):
    """pablo-code-review parse code-qa: a finding's ref is its ID"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid.md")
    doc = parsed(result)

    assert result.code == 0, str(result)
    assert record(doc, "qa.F2")["ref"] == "F2", f"refs {record(doc, 'qa.F2')['ref']!r}"
    assert record(doc, "qa.Q1")["ref"] == "Q1", f"refs {record(doc, 'qa.Q1')['ref']!r}"


def test_the_finding_labels_are_failure_scenario_evidence_lens_and_fix(run):
    """pablo-code-review parse code-qa: the finding labels are Failure scenario, Evidence, Lens and Fix"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid.md")
    labels = [label for label, _ in record(parsed(result), "qa.F1")["fields"]]

    assert result.code == 0, str(result)
    assert labels == ["Failure scenario", "Evidence", "Lens", "Fix"], f"got {labels}"


def test_a_low_finding_without_fix_parses(run):
    """pablo-code-review parse code-qa: a LOW finding without Fix parses"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "valid.md")
    found = record(parsed(result), "qa.F3")
    labels = [label for label, _ in found["fields"]]

    assert result.code == 0, str(result)
    assert found["severity"] == "LOW", f"severity {found['severity']!r}"
    assert labels == ["Failure scenario", "Evidence", "Lens"], f"got {labels}"


def test_no_changes_to_review_is_a_declined_review(run):
    """pablo-code-review parse code-qa: No changes to review. is a declined review"""
    result = code_review(run, "parse", "--agent", "code-qa", QA_REPORTS / "no-changes.md")

    assert result.code == 4, str(result)
    status = parsed(result)["status"]
    assert status == "no_changes", f"status {status!r}, stderr {result.err.strip()!r}"
    assert result.err.strip() == "code-review: code-qa did not review: No changes to review.", str(result)


@pytest.mark.parametrize("label,fragment,fixture,edit", REJECTED, ids=ids_of(REJECTED))
def test_a_report_that_breaks_a_rule_is_rejected(run, tmp_path, label, fragment, fixture, edit):
    """pablo-code-review parse code-qa: a report that breaks a rule is rejected with the rule named"""
    report = variant(tmp_path, fixture, edit)
    result = code_review(run, "parse", "--agent", "code-qa", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert re.fullmatch(
        rf"code-review: {re.escape(str(report))}:\d.*: .*{re.escape(fragment)}.*", out, re.DOTALL
    ), f"{label}: {out!r}"


@pytest.mark.parametrize("label,fixture,key,name,expected,edit", ACCEPTED_LABELS, ids=ids_of(ACCEPTED_LABELS))
def test_a_label_of_an_accepted_variant_parses_to_its_value(run, tmp_path, label, fixture, key, name, expected, edit):
    """pablo-code-review parse code-qa: an accepted variant parses and its label holds the value it gave"""
    report = variant(tmp_path, fixture, edit)
    result = code_review(run, "parse", "--agent", "code-qa", report)

    assert result.code == 0, str(result)
    got = field_of(parsed(result), key, name)
    assert got == expected, f"{label}: got {got!r}, want {expected!r}, stderr {result.err.strip()!r}"


@pytest.mark.parametrize("label,fixture,key,field,expected,edit", ACCEPTED_FIELDS, ids=ids_of(ACCEPTED_FIELDS))
def test_a_field_of_an_accepted_variant_parses_to_its_value(run, tmp_path, label, fixture, key, field, expected, edit):
    """pablo-code-review parse code-qa: an accepted variant parses and its record field holds the value it gave"""
    report = variant(tmp_path, fixture, edit)
    result = code_review(run, "parse", "--agent", "code-qa", report)

    assert result.code == 0, str(result)
    got = record(parsed(result), key)[field]
    assert got == expected, f"{label}: got {got!r}, want {expected!r}, stderr {result.err.strip()!r}"
