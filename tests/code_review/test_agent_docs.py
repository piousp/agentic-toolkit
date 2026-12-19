"""Cases for the reference examples of the reviewing agents."""

import re

from code_review.helpers import code_review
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
COVERAGE_LINE = re.compile(r": (COVERED|PARTIAL|NOT COVERED) \(")
COVERAGE_GRAMMAR = re.compile(
    r"^[^:]+:[0-9]+:- ([^ |`:()]+(:[1-9][0-9]*(-[1-9][0-9]*)?)?"
    r"|\(other changed paths\)|\(no integration suite\)): (COVERED|PARTIAL|NOT COVERED) \(.+\)$"
)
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


def bad_coverage(paths):
    """One line per coverage example that does not match the coverage grammar."""
    found = []
    for path in paths:
        relative = path.relative_to(ROOT)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if COVERAGE_LINE.search(line) and not COVERAGE_GRAMMAR.match(f"{relative}:{number}:{line}"):
                found.append(f"{relative}:{number}:{line}")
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


def test_every_code_qa_coverage_example_matches_the_grammar():
    """pablo-code-review agent-docs: every code-qa coverage example matches the grammar"""
    found = bad_coverage(QA_FILES)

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
        + "\n### Integration Coverage\n"
        + matching(findings, r"^- services/notifications/Backoff\.kt:74: NOT COVERED \(")
        + "\n### Open Questions\n"
        + matching(findings, r"^- services/sync/SyncJob\.kt:41 - ")
        + "\n### Verdict: BLOCK\n",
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
