"""Cases for `parse --agent tests-reviewer` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json

import pytest

from code_review.helpers import (
    REPORTS,
    code_review,
    edited,
    field_of,
    output,
    parsed,
    record,
)

pytestmark = pytest.mark.in_process

TR_REPORTS = REPORTS / "tests-reviewer"

SUITE_RULE = (
    "the header holds one `suite:` line: `run: <command> (exit <code>, <duration>)`, "
    "`not run: <reason>`, or `none found (searched: <manifests and patterns>)`"
)
DIFF_RULE = "the header holds one `diff: handed-in: <source>` or `diff: derived: <source>` line"
MUTATION_RULE = (
    "a Mutation value is `none exists: <why every candidate fails>`, or starts with the `path:lines: ` it edits"
)
VERDICT_RULE = (
    "the verdict is BLOCK with a BLOCK finding, NEEDS WORK with a HIGH finding, a HIGH entry or a [GATING] question, PASS otherwise"
)
VERDICT_LINE = "the verdict line is `### Verdict: PASS`, `### Verdict: NEEDS WORK` or `### Verdict: BLOCK`"
RED_RULE = "a `red:` line prints only after a suite run whose exit code is not 0"

F1_FIELDS_WANT = (
    '[["Evidence", "`assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run"], '
    '["Mutation", "none exists: swapping the multiplicands at src/pricing/QuoteTotal.kt:40 leaves a non-null total"], '
    '["Fix", "assert the total of the worked example in the specification."]]'
)


def _swap_evidence_and_fix(text):
    lines = text.split("\n")
    lines[7], lines[8], lines[9] = lines[9], lines[7], lines[8]
    return "\n".join(lines)


def _findings_after_tests(text):
    lines = text.split("\n")
    lines[5:21] = lines[15:21] + lines[5:15]
    return "\n".join(lines)


def _drop_open_questions(text):
    lines = text.split("\n")
    del lines[24:27]
    return "\n".join(lines)


def _drop_tests_judged(text):
    lines = text.split("\n")
    del lines[16]
    return "\n".join(lines)


def _empty_tests_section(text):
    lines = text.split("\n")
    del lines[16:20]
    return "\n".join(lines)


def _only_the_total_line(text):
    lines = text.split("\n")
    del lines[17:20]
    return "\n".join(lines)


def _no_defects_not_alone(text):
    lines = text.split("\n")
    lines[6:14] = ["No confirmed defects.", "one more line"]
    return "\n".join(lines)


def _no_gaps_not_alone(text):
    lines = text.split("\n")
    lines[22:23] = ["- (no gaps)", "one more gap"]
    return "\n".join(lines)


def _three_sections_broken(text):
    lines = text.split("\n")
    lines[7], lines[8], lines[9] = lines[9], lines[7], lines[8]
    lines[19] = lines[19].replace("| SKIPPED |", "| IGNORED |")
    lines[22] = lines[22].replace(" (branch)", "")
    return "\n".join(lines)


# label, the line the error names, the fragment of the rule and the edit of valid.md.
REJECTED = [
    (
        "labels out of order, Evidence after Fix, are rejected at the Evidence line",
        9,
        "in the order Evidence, Mutation, Fix",
        _swap_evidence_and_fix,
    ),
    (
        "findings numbered 1. and 3. are rejected naming the numbering rule",
        11,
        "findings are numbered 1..n, this one should be 2",
        lambda text: text.replace("2. [MEDIUM]", "3. [MEDIUM]"),
    ),
    (
        "findings out of severity order, MEDIUM before BLOCK, are rejected",
        11,
        "findings run from the most severe to the least",
        lambda text: text.replace("1. [BLOCK]", "1. [MEDIUM]").replace("2. [MEDIUM]", "2. [BLOCK]"),
    ),
    (
        "a Mutation value that is neither none exists nor a location is reported at that Mutation line",
        13,
        "a Mutation value is `none exists: <why every candidate fails>`",
        lambda text: text.replace("Mutation: src/pay/Retry.kt:31:", "Mutation:"),
    ),
    (
        "PASS beside a BLOCK finding is rejected naming the verdict rule",
        28,
        VERDICT_RULE,
        lambda text: text.replace("### Verdict: BLOCK", "### Verdict: PASS"),
    ),
    (
        "BLOCK with no BLOCK finding is rejected naming the verdict rule",
        28,
        VERDICT_RULE,
        lambda text: text.replace("1. [BLOCK]", "1. [MEDIUM]"),
    ),
    (
        "a HIGH gap beside MEDIUM findings and the verdict PASS is rejected",
        28,
        VERDICT_RULE,
        lambda text: text.replace("1. [BLOCK]", "1. [MEDIUM]").replace("### Verdict: BLOCK", "### Verdict: PASS"),
    ),
    (
        "NEEDS WORK with no HIGH finding, no HIGH gap and no [GATING] question is rejected",
        28,
        VERDICT_RULE,
        lambda text: text.replace("1. [BLOCK]", "1. [MEDIUM]")
        .replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44")
        .replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK"),
    ),
    (
        "a NEEDS CLARIFICATION verdict token is rejected",
        28,
        VERDICT_LINE,
        lambda text: text.replace("### Verdict: BLOCK", "### Verdict: NEEDS CLARIFICATION"),
    ),
    (
        "an UNSOUND verdict token is rejected",
        28,
        VERDICT_LINE,
        lambda text: text.replace("### Verdict: BLOCK", "### Verdict: UNSOUND"),
    ),
    (
        "a SOUND verdict token is rejected",
        28,
        VERDICT_LINE,
        lambda text: text.replace("### Verdict: BLOCK", "### Verdict: SOUND"),
    ),
    (
        "Tests before Findings is rejected",
        6,
        "expected the heading `### Findings`",
        _findings_after_tests,
    ),
    (
        "the label Remedy is rejected",
        7,
        "finding 1 lacks Fix",
        lambda text: text.replace("   Fix: assert the total", "   Remedy: assert the total"),
    ),
    (
        "a finding without Mutation is rejected",
        11,
        "finding 2 lacks Mutation",
        lambda text: "".join(
            line
            for line in text.splitlines(True)
            if not line.startswith("   Mutation: src/pay/Retry.kt:31")
        ),
    ),
    (
        "a finding without Fix is rejected even below HIGH",
        11,
        "finding 2 lacks Fix",
        lambda text: "".join(
            line for line in text.splitlines(True) if not line.startswith("   Fix: count the calls")
        ),
    ),
    (
        "Open Questions is required",
        25,
        "expected the heading `### Open Questions`",
        _drop_open_questions,
    ),
    (
        "the heading Findings (most severe first) is rejected",
        6,
        "expected the heading `### Findings`",
        lambda text: text.replace("### Findings", "### Findings (most severe first)"),
    ),
    (
        "a red line beside a suite that exited 0 is rejected",
        4,
        RED_RULE,
        lambda text: text.replace("suite: run: npm test (exit 1, 12s)", "suite: run: npm test (exit 0, 12s)"),
    ),
    (
        "a red line with no run suite is rejected",
        4,
        RED_RULE,
        lambda text: text.replace(
            "suite: run: npm test (exit 1, 12s)", "suite: none found (searched: package.json)"
        ),
    ),
    (
        "a second red line is reported at that line",
        5,
        "the header holds at most one `red:` line",
        lambda text: text.replace(
            "red: 2 tests failing",
            "red: 1 test failing; unattributed: no stale reference found\nred: 2 tests failing",
        ),
    ),
    (
        "a Tests row whose Verdict cell is IGNORED is rejected naming the two tokens",
        20,
        "the Verdict cell is exactly one of STERILE, SKIPPED",
        lambda text: text.replace("| SKIPPED |", "| IGNORED |"),
    ),
    (
        "a MUTABLE row is rejected",
        20,
        "a MUTABLE test is counted on the `Tests judged:` line and gets no row",
        lambda text: text.replace("| SKIPPED |", "| MUTABLE |"),
    ),
    (
        "a Tests section without its Tests judged line is rejected",
        17,
        "the Tests section opens with `Tests judged: <n> (<e> outside the diff)`",
        _drop_tests_judged,
    ),
    (
        "an empty Tests section is rejected at its heading",
        16,
        "the Tests section opens with `Tests judged: <n> (<e> outside the diff)`",
        _empty_tests_section,
    ),
    (
        "more rows than tests judged are rejected",
        20,
        "the Tests table lists at most the 0 tests judged",
        lambda text: text.replace("Tests judged: 2 (0 outside the diff)", "Tests judged: 0 (0 outside the diff)"),
    ),
    (
        "more tests outside the diff than tests judged are rejected",
        17,
        "the tests judged outside the diff are at most the tests judged",
        lambda text: text.replace("Tests judged: 2 (0 outside the diff)", "Tests judged: 2 (3 outside the diff)"),
    ),
    (
        "a title that is not the Tests Review heading is rejected",
        1,
        "the first line is `## Tests Review: <context>`",
        lambda text: text.replace("## Tests Review: feature/pay-totals", "# Tests Review: feature/pay-totals"),
    ),
    (
        "a section heading other than the Gaps heading is rejected",
        22,
        "expected the heading `### Gaps`",
        lambda text: text.replace("### Gaps", "### Missing Tests"),
    ),
    (
        "No confirmed defects. that does not stand alone is rejected",
        8,
        "`No confirmed defects.` stands alone under Findings",
        _no_defects_not_alone,
    ),
    (
        "- (no gaps) that does not stand alone is rejected",
        24,
        "`- (no gaps)` stands alone under `### Gaps`",
        _no_gaps_not_alone,
    ),
    (
        "an empty Mutation cell is rejected naming the cell rule",
        20,
        "the Mutation and Assertion cells are not empty",
        lambda text: text.replace("src/pay/Retry.kt:31: `attempts < 3` → `attempts < 1`", ""),
    ),
    (
        "an empty Assertion cell is rejected naming the cell rule",
        20,
        "the Mutation and Assertion cells are not empty",
        lambda text: text.replace("assertEquals(2, client.calls) fails", ""),
    ),
    (
        "a Test cell whose location carries no test name is rejected naming the cell rule",
        20,
        "the Test cell is `<path>:<line> <test name>`",
        lambda text: text.replace(" retriesOnceAfterTimeout", ""),
    ),
]

# label, the record, the record field, the JSON value accepted and the edit of valid.md.
ACCEPTED = [
    (
        "as many rows as tests judged are accepted",
        "tr.T1",
        "title",
        '"retriesOnceAfterTimeout (SKIPPED)"',
        lambda text: text.replace("Tests judged: 2 (0 outside the diff)", "Tests judged: 1 (0 outside the diff)"),
    ),
    (
        "every test judged outside the diff is accepted",
        "tr.T1",
        "title",
        '"retriesOnceAfterTimeout (SKIPPED)"',
        lambda text: text.replace("Tests judged: 2 (0 outside the diff)", "Tests judged: 2 (2 outside the diff)"),
    ),
    (
        "a HIGH gap beside MEDIUM findings and the verdict NEEDS WORK is accepted",
        "tr.F1",
        "severity",
        '"MEDIUM"',
        lambda text: text.replace("1. [BLOCK]", "1. [MEDIUM]").replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK"),
    ),
    (
        "a [GATING] question beside MEDIUM entries and the verdict NEEDS WORK is accepted",
        "tr.Q1",
        "fields",
        '[["Gating", "yes"]]',
        lambda text: text.replace("1. [BLOCK]", "1. [MEDIUM]")
        .replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44")
        .replace("- (none)", "- [GATING] (no file) - Is the retry cap in the ticket? - ask the owner")
        .replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK"),
    ),
    (
        "a NIT finding parses",
        "tr.F2",
        "severity",
        '"NIT"',
        lambda text: text.replace("2. [MEDIUM]", "2. [NIT]"),
    ),
]


def ids_of(cases):
    """The case ids, each the label the bash runner printed for that case."""
    return [f"pablo-code-review parse tests-reviewer: {case[0]}" for case in cases]


def variant(tmp_path, edit, name="variant.md"):
    """Write the edited copy of tests-reviewer valid.md and return its path."""
    path = tmp_path / name
    path.write_text(edited(TR_REPORTS / "valid.md", edit), encoding="utf-8")
    return path


def record_json(doc, key, field):
    """One record field as sorted JSON, or `missing` when no record carries the key."""
    found = record(doc, key)
    return json.dumps(found[field], sort_keys=True) if found else "missing"


def test_one_record_per_finding_gap_test_row_and_note(run):
    """pablo-code-review parse tests-reviewer: one record per finding, gap, test row and note"""
    result = code_review(run, "parse", "--agent", "tests-reviewer", TR_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    doc = parsed(result)
    keys = ",".join(item["key"] for item in doc["records"])
    verdict = doc["verdict"]
    f1_tier = record_json(doc, "tr.F1", "agent_severity")
    f1_fields = record_json(doc, "tr.F1", "fields")
    g1_severity = record_json(doc, "tr.G1", "severity")
    g1_tier = record_json(doc, "tr.G1", "fields")
    t1_title = record_json(doc, "tr.T1", "title")
    detail = (
        f"keys {keys!r}, verdict {verdict!r}, tr.F1 {f1_tier!r} {f1_fields!r}, "
        f"tr.G1 {g1_severity!r} {g1_tier!r}, tr.T1 {t1_title!r}, stderr {result.err.strip()!r}"
    )

    assert keys == "tr.F1,tr.F2,tr.G1,tr.T1,tr.N1", detail
    assert verdict == "BLOCK", detail
    assert f1_tier == '"BLOCK"', detail
    assert f1_fields == F1_FIELDS_WANT, detail
    assert g1_severity == '"GAP"', detail
    assert g1_tier == '[["Tier", "HIGH"]]', detail
    assert t1_title == '"retriesOnceAfterTimeout (SKIPPED)"', detail


def test_a_gaps_only_report_holds_only_the_gap_and_its_note(run):
    """pablo-code-review parse tests-reviewer: a gaps-only report holds no finding and no test row, only the gap and its note"""
    result = code_review(run, "parse", "--agent", "tests-reviewer", TR_REPORTS / "valid-gaps-only.md")

    assert result.code == 0, str(result)
    doc = parsed(result)
    got = f"{doc['status']} {doc['verdict']} {','.join(item['key'] for item in doc['records'])}"
    assert got == "reviewed NEEDS WORK tr.G1,tr.N1", f"got {got!r}, stderr {result.err.strip()!r}"


def test_the_retired_no_tests_in_the_diff_line_is_rejected(run, tmp_path):
    """pablo-code-review parse tests-reviewer: the retired `No tests in the diff.` line is rejected"""
    report = tmp_path / "retired.md"
    report.write_text(
        edited(
            TR_REPORTS / "valid-gaps-only.md",
            lambda text: text.replace("Tests judged: 0 (0 outside the diff)", "No tests in the diff."),
        ),
        encoding="utf-8",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out.startswith(
        f"code-review: {report}:9: the Tests section opens with `Tests judged: <n> (<e> outside the diff)`"
    ), f"output {out!r}"


def test_a_tests_judged_line_alone_accepts_a_report_whose_tests_are_all_mutable(run, tmp_path):
    """pablo-code-review parse tests-reviewer: a Tests judged line alone accepts a report whose tests are all MUTABLE"""
    report = variant(tmp_path, _only_the_total_line, name="variant-total-only.md")
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 0, str(result)
    keys = ",".join(item["key"] for item in parsed(result)["records"])
    assert keys == "tr.F1,tr.F2,tr.G1,tr.N1", f"keys {keys!r}, stderr {result.err.strip()!r}"


def test_medium_findings_and_a_medium_gap_are_pass(run, tmp_path):
    """pablo-code-review parse tests-reviewer: MEDIUM findings and a MEDIUM gap are PASS"""
    report = variant(
        tmp_path,
        lambda text: text.replace("1. [BLOCK]", "1. [MEDIUM]")
        .replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44")
        .replace("### Verdict: BLOCK", "### Verdict: PASS"),
        name="medium.md",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 0, str(result)
    doc = parsed(result)
    verdict = doc["verdict"]
    keys = ",".join(item["key"] for item in doc["records"])
    detail = f"verdict {verdict!r}, keys {keys!r}, stderr {result.err.strip()!r}"
    assert verdict == "PASS", detail
    assert keys == "tr.F1,tr.F2,tr.G1,tr.T1,tr.N1", detail


def test_no_changes_to_review_is_a_declined_review(run):
    """pablo-code-review parse tests-reviewer: No changes to review. is a declined review"""
    result = code_review(run, "parse", "--agent", "tests-reviewer", TR_REPORTS / "no-changes.md")

    assert result.code == 4, str(result)
    status = parsed(result)["status"]
    assert status == "no_changes", f"status {status!r}, stderr {result.err.strip()!r}"
    assert result.err.strip() == "code-review: tests-reviewer did not review: No changes to review.", str(result)


def test_diff_unavailable_is_a_declined_review(run):
    """pablo-code-review parse tests-reviewer: DIFF_UNAVAILABLE is a declined review"""
    result = code_review(run, "parse", "--agent", "tests-reviewer", TR_REPORTS / "diff-unavailable.md")

    assert result.code == 4, str(result)
    status = parsed(result)["status"]
    assert status == "diff_unavailable", f"status {status!r}, stderr {result.err.strip()!r}"
    assert result.err.strip() == (
        "code-review: tests-reviewer did not review: DIFF_UNAVAILABLE: /work/missing.patch"
    ), str(result)


def test_an_escaped_pipe_stays_in_its_cell(run, tmp_path):
    """pablo-code-review parse tests-reviewer: an escaped pipe stays in its cell"""
    report = variant(
        tmp_path,
        lambda text: text.replace(
            "assertEquals(2, client.calls) fails", "assertEquals(2, client.calls \\| 1) fails"
        ),
        name="piped.md",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 0, str(result)
    got = field_of(parsed(result), "tr.T1", "Assertion")
    assert got == "assertEquals(2, client.calls | 1) fails", f"got {got!r}, stderr {result.err.strip()!r}"


def test_a_label_whose_value_starts_on_the_next_line_joins_it(run, tmp_path):
    """pablo-code-review parse tests-reviewer: a label whose value starts on the next line joins it"""
    report = variant(
        tmp_path,
        lambda text: text.replace(
            "   Evidence: `assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run",
            "   Evidence:\n     `assertNotNull(total)`\n     at tests/pricing/QuoteTotalTest.kt:52, read in this run",
        ),
        name="joined.md",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)
    want = "`assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run"

    assert result.code == 0, str(result)
    got = field_of(parsed(result), "tr.F1", "Evidence")
    assert got == want, f"got {got!r}, want {want!r}, stderr {result.err.strip()!r}"


def test_a_malformed_suite_line_is_reported_at_the_suite_line(run, tmp_path):
    """pablo-code-review parse tests-reviewer: a malformed suite line is reported at the suite line"""
    report = variant(
        tmp_path,
        lambda text: text.replace("suite: run: npm test", "suite: ran: npm test"),
        name="variant-bad-suite.md",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out == f"code-review: {report}:3: {SUITE_RULE}", f"output {out!r}"


def test_a_second_header_line_is_reported_at_that_line(run, tmp_path):
    """pablo-code-review parse tests-reviewer: a second header line is reported at that line"""
    diff_report = variant(
        tmp_path,
        lambda text: text.replace(
            "red: 2 tests failing", "diff: handed-in: /work/second.patch\nred: 2 tests failing"
        ),
        name="variant-second-diff.md",
    )
    diff_result = code_review(run, "parse", "--agent", "tests-reviewer", diff_report)
    suite_report = variant(
        tmp_path,
        lambda text: text.replace(
            "red: 2 tests failing", "suite: run: make test (exit 1, 3s)\nred: 2 tests failing"
        ),
        name="variant-second-suite.md",
    )
    suite_result = code_review(run, "parse", "--agent", "tests-reviewer", suite_report)

    assert diff_result.code == 1, str(diff_result)
    assert output(diff_result) == f"code-review: {diff_report}:4: {DIFF_RULE}", (
        f"diff output {output(diff_result)!r}"
    )
    assert suite_result.code == 1, str(suite_result)
    assert output(suite_result) == f"code-review: {suite_report}:4: {SUITE_RULE}", (
        f"suite output {output(suite_result)!r}"
    )


def test_a_malformed_mutation_value_is_reported_at_the_mutation_line(run, tmp_path):
    """pablo-code-review parse tests-reviewer: a malformed Mutation value is reported at the Mutation line"""
    report = variant(
        tmp_path,
        lambda text: text.replace("Mutation: none exists: swapping", "Mutation: maybe swapping"),
        name="variant-bad-mutation.md",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out == f"code-review: {report}:9: {MUTATION_RULE}", f"output {out!r}"


def test_a_tests_row_breaking_two_rules_reports_both_at_its_line(run, tmp_path):
    """pablo-code-review parse tests-reviewer: a Tests row breaking two rules reports both at its line"""
    report = variant(
        tmp_path,
        lambda text: text.replace("| 1 | tests/pay/RetryTest.kt:48", "| 2 | tests/pay/RetryTest.kt:48").replace(
            "| SKIPPED |", "| MAGNIFICENT |"
        ),
        name="variant-row-two-rules.md",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)
    out = output(result)
    want = (
        f"code-review: {report}:20: test rows are numbered 1..n, this one should be 1\n"
        "20: the Verdict cell is exactly one of STERILE, SKIPPED"
    )

    assert result.code == 1, str(result)
    assert out == want, f"output {out!r}"


@pytest.mark.parametrize("label,line,fragment,edit", REJECTED, ids=ids_of(REJECTED))
def test_a_report_that_breaks_a_rule_is_rejected_at_its_line_with_the_rule_named(
    run, tmp_path, label, line, fragment, edit
):
    """pablo-code-review parse tests-reviewer: a report that breaks a rule exits 1 at that line with the rule named"""
    report = variant(tmp_path, edit, name="reject.md")
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert out.startswith(f"code-review: {report}:{line}: "), f"{label}: output {out!r}"
    assert fragment in out, f"{label}: output {out!r}"


@pytest.mark.parametrize("label,key,field,expected,edit", ACCEPTED, ids=ids_of(ACCEPTED))
def test_a_record_field_of_an_accepted_variant_holds_the_value_it_gave(
    run, tmp_path, label, key, field, expected, edit
):
    """pablo-code-review parse tests-reviewer: an accepted variant parses and its record field holds the value it gave"""
    report = variant(tmp_path, edit, name="variant-is.md")
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 0, str(result)
    got = record_json(parsed(result), key, field)
    assert got == expected, f"{label}: got {got!r}, want {expected!r}, stderr {result.err.strip()!r}"


def test_the_suite_form_none_found_parses(run, tmp_path):
    """pablo-code-review parse tests-reviewer: the suite form none found (searched: ...) parses"""
    report = variant(
        tmp_path,
        lambda text: text.replace(
            "suite: run: npm test (exit 1, 12s)\nred: 2 tests failing; unattributed: no stale reference found",
            "suite: none found (searched: package.json, pom.xml)",
        ),
        name="variant-suite-none.md",
    )
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 0, str(result)
    doc = parsed(result)
    got = f"{doc['status']} {doc['verdict']} {','.join(item['key'] for item in doc['records'])}"
    assert got == "reviewed BLOCK tr.F1,tr.F2,tr.G1,tr.T1,tr.N1", f"got {got!r}, stderr {result.err.strip()!r}"


def test_rules_broken_in_three_sections_yield_one_stderr_line_per_violation(run, tmp_path):
    """pablo-code-review parse tests-reviewer: rules broken in three sections yield one stderr line per violation"""
    report = variant(tmp_path, _three_sections_broken, name="variant-rules-three-sections.md")
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)
    out = output(result)
    want = (
        f"code-review: {report}:9: the labels come once each, in the order Evidence, Mutation, Fix\n"
        "23: a gap is `- [HIGH|MEDIUM] <path>:<lines>: <input> → <outcome> (<branch|boundary>)`, "
        "or `- (no gaps)` alone\n"
        "20: the Verdict cell is exactly one of STERILE, SKIPPED"
    )

    assert result.code == 1, str(result)
    assert out == want, f"output {out!r}"
