"""Cases for the reference examples of the reviewing agents."""

import json
import re

from code_review.helpers import code_review
from support.agent_docs import QA
from support.paths import ROOT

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


def test_the_tests_reviewer_example_findings_parse(run, tmp_path):
    """pablo-code-review agent-docs: the tests-reviewer example findings parse"""
    report = tmp_path / "report.md"
    report.write_text(
        "## Tests Review: example\ndiff: handed-in: example.patch\n"
        "suite: not run: no manifest declares a suite\n\n"
        + excerpt(TR_FINDINGS, "### Findings")
        + "\n### Tests\nNo tests in the diff.\n\n### Gaps\n- (no gaps)\n\n### Open Questions\n"
        "- (none)\n\n### Verdict: NEEDS WORK\n",
        encoding="utf-8",
    )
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
