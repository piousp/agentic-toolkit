"""Cases for the reference examples of the reviewing agents."""

import json
import re

import pytest

from code_review.helpers import code_review, output
from support.agent_docs import QA, TR, bullet, section
from support.paths import ROOT

pytestmark = pytest.mark.in_process

QA_REFS = ROOT / "agents" / "coding" / "code-qa" / "references"
QA_FILES = tuple(
    QA_REFS / name
    for name in ("findings-examples.md", "bad-findings-examples.md", "prescriptions-examples.md")
)
TR_FINDINGS = ROOT / "agents" / "coding" / "tests-reviewer" / "references" / "findings-examples.md"

HEADER = re.compile(r"^ *[0-9]+\. \[(BLOCK|HIGH|MEDIUM|LOW|NIT)\] ")
HEADER_LABEL = re.compile(r"^\s+(Failure scenario|Evidence|Lens|Fix): ")
BLANK = re.compile(r"^\s*$")
FENCE = re.compile(r"^\s*```")
LOCATION_AND_DEFECT = re.compile(r"\] [^ |`:]+:[1-9][0-9]*(-[1-9][0-9]*)?: [^ ]")
OPEN_QUESTION = re.compile(r"^ *- (\[GATING\] )?([^ :]+:[0-9]+(-[0-9]+)?|\(no file\)) - ")
INDENTED = re.compile(r"^\s+\S")
FIX_LINE = re.compile(r"^\s+Fix: ")


def wrapped_headers(paths):
    """One line per numbered finding header that continues on the next line."""
    found = []
    for path in paths:
        pending = 0
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pending and not BLANK.match(line) and not FENCE.match(line) and not HEADER_LABEL.match(line):
                found.append(f"{path.relative_to(ROOT)}:{pending}: the header continues on the next line")
            pending = number if HEADER.match(line) else 0
    return found


def headers_without_location(path):
    """One line per finding header of a good example that carries no location and no defect."""
    found = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if HEADER.match(line) and not LOCATION_AND_DEFECT.search(line):
            found.append(f"{path.relative_to(ROOT)}:{number}:{line}")
    return found


def wrapped_questions(paths):
    """One line per Open Question example that continues on an indented line."""
    found = []
    for path in paths:
        pending = 0
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pending and INDENTED.match(line) and not FENCE.match(line) and not FIX_LINE.match(line):
                found.append(f"{path.relative_to(ROOT)}:{pending}: the Open Question continues on the next line")
            pending = number if OPEN_QUESTION.match(line) else 0
    return found


def excerpt(path, first_line):
    """The lines of `path` from the line equal to `first_line` to the fence that closes them."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    kept = []
    for line in lines[lines.index(first_line + "\n"):]:
        if line.startswith("```"):
            break
        kept.append(line)
    return "".join(kept)


def matching(path, pattern):
    """The lines of `path` that match `pattern`."""
    return "".join(line for line in path.read_text(encoding="utf-8").splitlines(keepends=True) if re.match(pattern, line))


def test_every_code_qa_example_header_is_one_line():
    """pablo-code-review agent-docs: every code-qa example header is one line"""
    found = wrapped_headers(QA_FILES) + headers_without_location(QA_REFS / "findings-examples.md")

    assert not found, " | ".join(found)


def test_every_code_qa_open_question_example_is_one_line():
    """pablo-code-review agent-docs: every code-qa Open Question example is one line"""
    found = wrapped_questions(QA_FILES)

    assert not found, " | ".join(found)


def test_the_example_report_parses(run, tmp_path):
    """pablo-code-review agent-docs: the example reports parse"""
    findings = QA_REFS / "findings-examples.md"
    report = tmp_path / "report.md"
    report.write_text(
        "## Code QA: example\ndiff: handed-in: example.patch\n\n### Findings\n"
        + excerpt(findings, "1. [BLOCK] services/orders/ShipmentService.kt:88: audit gate narrowed from OR to AND")
        + "\n### Open Questions\n"
        + matching(findings, r"^- \[GATING\] services/queue/QueueConsumer\.kt:22 - ")
        + "\n### Verdict: BLOCK\n"
        + matching(findings, r"^- services/sync/SyncJob\.kt:41 - "),
        encoding="utf-8",
    )
    result = code_review(run, "parse", "--agent", "code-qa", report)

    assert result.code == 0, str(result)


def tr_example_report(tmp_path):
    """Write the tests-reviewer example findings inside an otherwise empty report and return its path."""
    report = tmp_path / "report.md"
    report.write_text(
        "## Tests Review: example\ndiff: handed-in: example.patch\n"
        "suite: not run: no manifest declares a suite\n\n"
        + excerpt(TR_FINDINGS, "### Findings")
        + "\n### Tests\nTests judged: 0 (0 outside the diff)\n\n### Gaps\n- (no gaps)\n\n### Open Questions\n"
        "- (none)\n\n### Verdict: NEEDS WORK\n",
        encoding="utf-8",
    )
    return report


def test_the_tests_reviewer_example_findings_parse(run, tmp_path):
    """pablo-code-review agent-docs: the tests-reviewer example findings parse"""
    report = tr_example_report(tmp_path)
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 0, str(result)
    assert "Remedy" not in TR_FINDINGS.read_text(encoding="utf-8"), "the findings examples still name Remedy"


def flat(text):
    """The text with every run of whitespace folded into one space."""
    return " ".join(text.split())


def template_of(text):
    """The lines of the first fence after the `## Output format` heading of a prompt, or no line when it has none."""
    lines = text.splitlines()
    if "## Output format" not in lines:
        return []
    kept, opened = [], False
    for line in lines[lines.index("## Output format") + 1 :]:
        if line.startswith("```"):
            if opened:
                return kept
            opened = True
        elif opened:
            kept.append(line)
    return []


def filled_qa_template(text):
    """The Output format template of the code-qa prompt filled with one finding, one question and its notes."""
    lines = template_of(text)
    if not lines:
        return ""
    filled, skip_fence = [], False
    for line in lines:
        if skip_fence and line.startswith("`"):
            skip_fence = False
            continue
        skip_fence = False
        if line.startswith("diff: "):
            filled.append("diff: handed-in: example.patch")
            skip_fence = True
        elif re.match(r"^1\. \[", line):
            filled.append("1. [HIGH] src/pay.ts:30: a timeout is no longer retried")
        elif re.match(r"^[0-9]+\. \.\.\.$", line):
            continue
        elif re.match(r"^(\s+)Lens: ", line):
            filled.append(re.match(r"^(\s+)", line).group(1) + "Lens: regression")
        elif re.match(r"^(\s+)Fix: ", line):
            filled.append(
                re.match(r"^(\s+)", line).group(1)
                + "Fix: regression test - assert that a timed-out charge is retried once"
                " (seam: charge(); expected value: the ticket's retry rule)"
            )
        elif line.startswith("- [GATING] "):
            filled.append(
                "- [GATING] src/pay.ts:30 - a retried charge is billed twice if the gateway does not deduplicate it;"
                " does it? - read the gateway client configuration"
            )
        elif line.startswith("### Verdict: "):
            filled.append("### Verdict: NEEDS WORK")
        else:
            filled.append(line)
    return "\n".join(filled) + "\n"


def test_the_code_qa_output_format_template_filled_with_one_finding_parses(run, tmp_path):
    """pablo-code-review agent-docs: the code-qa Output format template filled with one finding parses"""
    report = tmp_path / "report.md"
    report.write_text(filled_qa_template(QA), encoding="utf-8")
    result = code_review(run, "parse", "--agent", "code-qa", report)

    assert result.code == 0, str(result)
    keys = [item["key"] for item in json.loads(result.out)["records"]]
    assert keys == ["qa.F1", "qa.Q1", "qa.Q2", "qa.N1", "qa.N2"], f"keys {keys}"


def test_code_qa_asks_open_questions_only_about_intent_the_ticket_or_a_domain_rule():
    """pablo-code-review agent-docs: code-qa asks Open Questions only about intent, the ticket or a domain rule"""
    assert "An Open Question asks about intent, the ticket or a domain rule." in flat(QA)


def test_code_qa_sends_deploy_environment_and_contract_assumptions_to_notes_or_gating():
    """pablo-code-review agent-docs: code-qa sends deploy, environment and contract assumptions to notes or GATING"""
    want = (
        "A deploy, environment or contract assumption is a note under the verdict, "
        "or a `[GATING]` question when its answer decides the merge."
    )
    assert want in flat(QA)


def test_the_code_qa_final_pass_routes_a_gating_deploy_environment_or_contract_assumption_to_open_questions():
    """pablo-code-review agent-docs: the code-qa final pass routes a GATING deploy, environment or contract assumption to Open Questions"""
    want = (
        "the routing of every Open Question: intent, the ticket or a domain rule, "
        "or a `[GATING]` deploy, environment or contract assumption."
    )
    assert want in flat(QA)


def test_the_code_qa_template_gating_question_admits_a_deploy_environment_or_contract_assumption():
    """pablo-code-review agent-docs: the code-qa template GATING question admits a deploy, environment or contract assumption"""
    want = [
        "- [GATING] <path>:<line or start-end> - <question about intent, the ticket or a domain rule, "
        "or a deploy, environment or contract assumption, impact first> - <lookup>"
    ]
    assert [line for line in template_of(QA) if line.startswith("- [GATING] ")] == want


def test_code_qa_leaves_test_coverage_to_tests_reviewer():
    """pablo-code-review agent-docs: code-qa leaves test coverage to tests-reviewer"""
    assert "Test coverage at any level belongs to tests-reviewer." in flat(QA)
    for token in (r"(?i)integration coverage", r"NOT COVERED", r"COVERED \("):
        assert not re.search(token, QA), f"the code-qa prompt still names {token}"


def test_code_qa_never_reads_the_diff_as_its_own_intent_source():
    """pablo-code-review agent-docs: code-qa never reads the diff as its own intent source"""
    want = "The diff is never its own intent source: what the change does is not evidence that it is intended."
    assert want in flat(QA)


def test_the_code_qa_description_sends_coverage_to_tests_reviewer():
    """pablo-code-review agent-docs: the code-qa description sends coverage to tests-reviewer"""
    frontmatter = flat(QA.split("\n---\n", 1)[0])

    assert "test coverage at any level" in frontmatter
    assert "(use tests-reviewer)" in frontmatter
    assert "missing integration" not in frontmatter
    assert "covered by a test" not in frontmatter


def test_no_code_qa_reference_names_an_integration_coverage_line():
    """pablo-code-review agent-docs: no code-qa reference names an Integration Coverage line"""
    found = []
    for path in sorted(QA_REFS.glob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if re.search(r"Integration Coverage|NOT COVERED|COVERED \(", line):
                found.append(f"{path.relative_to(ROOT)}:{number}")

    assert not found, " | ".join(found)


TR_JUDGED_FILL = (("<n>", "1"), ("<e>", "0"))
TR_ROW_FILL = (
    ("<path>:<line> <test name>", "tests/pay/RetryTest.kt:48 retriesOnceAfterTimeout"),
    (
        "<path>:<line or start-end>: <expression> <old> \u2192 <new>",
        "src/pay/Retry.kt:31: `attempts < 3` \u2192 `attempts < 1`",
    ),
    ("<the assertion that fails>", "assertEquals(2, client.calls) fails"),
    ("<STERILE or SKIPPED>", "SKIPPED"),
)


def substituted(line, pairs):
    """The line with each placeholder of `pairs` replaced in order and every other byte kept."""
    for placeholder, value in pairs:
        line = line.replace(placeholder, value)
    return line


def filled_tr_template(text):
    """The Output format template of the tests-reviewer prompt filled with one finding, one test row, one gap and its notes."""
    lines = template_of(text)
    if not lines:
        return ""
    filled, skip_fence = [], False
    for line in lines:
        if skip_fence and line.startswith("`"):
            skip_fence = False
            continue
        skip_fence = False
        if line.startswith("diff: "):
            filled.append("diff: handed-in: example.patch")
            skip_fence = True
        elif line.startswith("suite: "):
            filled.append("suite: run: npm test (exit 1, 3s)")
        elif line.startswith("red: "):
            filled.append("red: 1 test failing; unattributed: no stale reference found")
        elif re.match(r"^1\. \[", line):
            filled.append(
                "1. [HIGH] tests/pay/RetryTest.kt:31: the test reads the module counter instead of the calls the client saw"
            )
        elif re.match(r"^(\s+)Mutation: ", line):
            filled.append(
                re.match(r"^(\s+)", line).group(1)
                + "Mutation: src/pay/Retry.kt:31: `attempts < 3` \u2192 `attempts < 2`"
                " \u2192 assertEquals(2, attempts) still passes"
            )
        elif line.startswith("Tests judged: "):
            filled.append(substituted(line, TR_JUDGED_FILL))
        elif re.match(r"^\| 1 \| ", line):
            filled.append(substituted(line, TR_ROW_FILL))
        elif re.match(r"^- \[HIGH\|MEDIUM\] ", line):
            filled.append(
                "- [MEDIUM] src/pay/Retry.kt:44: a gateway timeout on the last attempt"
                " \u2192 the failure is surfaced, not swallowed (branch)"
            )
        elif line.startswith("### Verdict: "):
            filled.append("### Verdict: NEEDS WORK")
        else:
            filled.append(line)
    return "\n".join(filled) + "\n"


def test_the_tests_reviewer_output_format_template_filled_with_one_finding_parses(run, tmp_path):
    """pablo-code-review agent-docs: the tests-reviewer Output format template filled with one finding parses"""
    report = tmp_path / "report.md"
    report.write_text(filled_tr_template(TR), encoding="utf-8")
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 0, str(result)
    doc = json.loads(result.out)
    keys = [item["key"] for item in doc["records"]]
    assert keys == ["tr.F1", "tr.G1", "tr.T1", "tr.N1"], f"keys {keys}"
    assert doc["verdict"] == "NEEDS WORK", f"verdict {doc['verdict']!r}"


TR_TEMPLATE_BREAKS = (
    pytest.param(
        "\nTests judged: <n> (<e> outside the diff)\n",
        "\nTests judged: <n>\n",
        "the Tests section opens with `Tests judged: <n> (<e> outside the diff)`",
        id="judged-line-without-outside-count",
    ),
    pytest.param(
        "| <STERILE or SKIPPED> |",
        "| MUTABLE |",
        "a MUTABLE test is counted on the `Tests judged:` line and gets no row",
        id="mutable-verdict",
    ),
)


@pytest.mark.parametrize(("old", "new", "rule"), TR_TEMPLATE_BREAKS)
def test_a_tests_reviewer_template_that_stops_parsing_once_filled_fails_to_parse(run, tmp_path, old, new, rule):
    """pablo-code-review agent-docs: a tests-reviewer template that stops parsing once filled fails to parse"""
    assert old in TR, f"the template no longer holds {old!r}"
    report = tmp_path / "report.md"
    report.write_text(filled_tr_template(TR.replace(old, new, 1)), encoding="utf-8")
    result = code_review(run, "parse", "--agent", "tests-reviewer", report)

    assert result.code == 1, str(result)
    assert rule in output(result), output(result)


TR_SUMMARY = "Judges the tests that exercise a diff, at every level; names the mutation that turns each red."


def test_tests_reviewer_reads_integration_tests_and_never_runs_them():
    """pablo-code-review agent-docs: tests-reviewer reads integration tests and never runs them"""
    assert "Integration tests are read, never run." in flat(TR)
    assert "whether an integration or end-to-end suite covers the change" not in flat(TR)


def test_tests_reviewer_files_a_missing_scenario_only_as_a_gap():
    """pablo-code-review agent-docs: tests-reviewer files a missing scenario only as a gap"""
    rubric = section(TR, "## Findings discipline")

    assert "A missing scenario is a gap, never a finding." in flat(TR)
    assert "missing boundary value" not in bullet(rubric, "  - **MEDIUM**:")
    assert "default-path behavior with no test" not in bullet(rubric, "  - **HIGH**:")


def test_tests_reviewer_anchors_a_finding_on_an_untouched_test_at_the_changed_line():
    """pablo-code-review agent-docs: tests-reviewer anchors a finding on an untouched test at the changed line"""
    want = (
        "A finding on a test the diff does not touch sits at the changed line that exposes it "
        "and cites the test on its Evidence line."
    )
    assert want in flat(TR)


def test_tests_reviewer_gives_a_mutable_test_no_row():
    """pablo-code-review agent-docs: tests-reviewer gives a MUTABLE test no row"""
    assert "A MUTABLE test is counted on the `Tests judged:` line and gets no row." in flat(TR)
    assert "No tests in the diff." not in TR


def test_tests_reviewer_rates_a_gap_by_what_its_mutation_lets_go_wrong():
    """pablo-code-review agent-docs: tests-reviewer rates a gap by what its mutation lets go wrong"""
    assert "that no test at any level exercises is a HIGH gap" in flat(TR)
    assert "A gap is never BLOCK" in flat(TR)


def test_the_tests_reviewer_description_and_summary_own_coverage_at_every_level():
    """pablo-code-review agent-docs: the tests-reviewer description and summary own coverage at every level"""
    frontmatter = TR.split("\n---\n", 1)[0]
    description = flat(frontmatter.split("description:", 1)[1].split("summary:", 1)[0])
    summary = re.search(r'^summary: "(.*)"$', frontmatter, re.M).group(1)

    assert summary == TR_SUMMARY
    assert "integration tests" in description
    assert "never runs" in description
    assert "integration or end-to-end coverage" not in description


def test_the_untouched_test_example_sits_at_a_production_line_and_cites_its_test(run, tmp_path):
    """pablo-code-review agent-docs: the untouched-test example sits at a production line and cites its test"""
    result = code_review(run, "parse", "--agent", "tests-reviewer", tr_example_report(tmp_path))

    assert result.code == 0, str(result)
    found = [item for item in json.loads(result.out)["records"] if item["key"] == "tr.F4"]
    assert found, f"keys {[item['key'] for item in json.loads(result.out)['records']]}"
    assert [place["path"] for place in found[0]["locations"]] == ["src/checkout/Discounts.kt"]
    evidence = dict(found[0]["fields"])["Evidence"]
    assert "tests/checkout/CartTotalTest.kt:18" in evidence, f"evidence {evidence!r}"


def test_no_tests_reviewer_reference_shows_a_mutable_row():
    """pablo-code-review agent-docs: no tests-reviewer reference shows a MUTABLE row"""
    found = []
    for path in sorted((ROOT / "agents" / "coding" / "tests-reviewer" / "references").glob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if re.search(r"\| MUTABLE \|$", line):
                found.append(f"{path.relative_to(ROOT)}:{number}")

    assert not found, " | ".join(found)
