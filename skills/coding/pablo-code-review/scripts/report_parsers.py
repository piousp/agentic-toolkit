"""Strict parsers for the agent reports of a pull request review.

Each parser reads one report and returns a Parsed value with one Record per
item. A report that breaks its grammar raises ReportError at the first violation.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import Enum

SCHEMA = "pablo-code-review/parsed/v1"

PATH = r"[^\s|`:]+"
LINES = r"[1-9]\d*(?:-[1-9]\d*)?"
LINE_SPECS = f"{LINES}(?:,{LINES})*"
LOC = f"{PATH}:{LINES}"
LOCATION = re.compile(rf"(?P<path>{PATH})(?::(?P<start>[1-9]\d*)(?:-(?P<end>[1-9]\d*))?)?")

NO_SUITE = "(no integration suite)"
OTHER_PATHS = "(other changed paths)"
NO_FILE = "(no file)"
NO_LOCATION = "—"
NO_DIFF = "No diff to review."
NO_DEFECTS = "No confirmed defects."
FINDINGS_HEADING = "### Findings (most severe first)"
COVERAGE_HEADING = "### Integration Coverage"
QUESTIONS_HEADING = "### Open Questions / Doubts"
LABELS = ("Failure scenario", "Premises", "Lens", "Prescription")
LENSES = ("logic", "data", "business-rule", "regression", "concurrency", "oracle", "degradation", "security")
BLOCKING = ("BLOCK", "HIGH")

QA_TITLE = re.compile(r"## Code QA: .+")
QA_DIFF = re.compile(r"diff: (handed-in|derived): .+")
QA_FINDING = re.compile(rf"(?P<number>[1-9]\d*)\. \[(?P<severity>BLOCK|HIGH|MEDIUM|LOW)\] (?P<where>{LOC}): (?P<title>\S.*)")
QA_LABEL = re.compile(r"\s+(?P<label>Failure scenario|Premises|Lens|Prescription):(?: (?P<text>.*))?")
QA_PRESCRIPTION = re.compile(r"(API change|deterministic check|regression test|none) - .*")
QA_DIFF_UNAVAILABLE = re.compile(r"DIFF_UNAVAILABLE: \S.*")
QA_COVERAGE = re.compile(
    rf"- (?P<where>{PATH}:{LINE_SPECS}|{PATH}|{re.escape(OTHER_PATHS)}|{re.escape(NO_SUITE)}): "
    r"(?P<status>COVERED|PARTIAL|NOT COVERED) \((?P<detail>.+)\)[.,;:!?]*"
)
QA_QUESTION = re.compile(rf"- (?P<where>{LOC}|{re.escape(NO_FILE)}) - (?P<text>\S.*)")
QA_VERDICT = re.compile(r"### Verdict: (?P<verdict>PASS|BLOCK|NEEDS CLARIFICATION)")

CR_TITLE = re.compile(r"## Review: .+")
CR_DATA = re.compile(r"Data: \S.*")
CR_FINDINGS_HEADING = "### Findings"
CR_COVERAGE_HEADING = "### Coverage"
CR_HEADER_ROW = "| ID | Tier | Tag | Section | Location | Rule | Summary |"
CR_DELIMITER = re.compile(r"\|(\s*:?-{3,}:?\s*\|){7}")
CR_COVERAGE_ROW = "| Check | State |"
CR_FILE_ROW = "| File | State |"
CR_DELIMITER_2 = re.compile(r"\|(\s*:?-{3,}:?\s*\|){2}")
CR_REPO_CHECK = "repo check"
CR_FILE_STATES = ("run", "run (Red Flags and G2 only)")
CR_DIFF_HANDED = re.compile(r"diff: handed-in: \S.*")
CR_DIFF_DERIVED = re.compile(r"diff: derived: unstaged \+ staged \+ untracked \+ \S+\.\.\.HEAD \(base resolved: \S+\)")
CR_BLOCK = re.compile(r"#### (?P<id>F[1-9]\d*) — (?P<tier>Blocker|Major|Minor|Nit|Question|FYI) — (?P<section>.+)")
CR_BULLET = re.compile(r"- (?P<label>Rule|Evidence|Trigger|Impact|Fix|Gate):(?: (?P<text>.*))?")
CR_VERDICT = re.compile(
    r"### Verdict: (?P<verdict>READY|NEEDS WORK) "
    r"\((?P<blockers>\d+) blockers, (?P<major>\d+) major, (?P<minor>\d+) minor, (?P<nits>\d+) nits, (?P<questions>\d+) questions\)"
)
RF_BLOCKED = "## BLOCKED"
RF_TITLE = re.compile(r"## Refactor Candidates: .+")
RF_SCOPE = (
    re.compile(r"- Diff: (?P<diff>caller-supplied|git diff|git diff --cached|git diff main\.\.\.HEAD) \| Base: \S+"),
    re.compile(r"- Files in scope: \d+(?: \([^)]*\))? \| Context files read \(1-hop\): \d+(?: \([^)]*\))?"),
    re.compile(r"- Coverage: (complete|partial \(.+\))"),
    re.compile(r"- Out of language scope: .+"),
    re.compile(r"- Out of contract: .+"),
)
RF_REQUIRED_SCOPE = 4
RF_HEADINGS = ("### Scope", "### Findings", "### Unresolved (needs out-of-scope evidence)", "### Filtered out", "### Summary")
RF_CANDIDATE = re.compile(r"#### \[RF-(?P<number>\d+)\] A(?P<category>[1-4]) (?P<smell>.+): P(?P<priority>[123])")
RF_BULLET = re.compile(r"- (?P<label>Evidence|Anchored in scope|Gate|Priority basis|Refactor direction): (?P<text>\S.*)")
RF_BULLETS = ("Evidence", "Anchored in scope", "Gate", "Refactor direction")
RF_UNRESOLVED = re.compile(
    rf"- \[RF-U(?P<number>\d+)\] A[1-4] (?P<smell>.+?) at `(?P<where>{LOC})`, missing fact: (?P<fact>.+), resolves via: (?P<via>.+)"
)
RF_SUMMARY = re.compile(
    r"### Summary: (?P<candidates>\d+) candidates \((?P<p1>\d+) P1, (?P<p2>\d+) P2, (?P<p3>\d+) P3\), "
    r"(?P<unresolved>\d+) unresolved, (?P<filtered>\d+) filtered out"
)
RF_NONE = "- (none)"
TR_TITLE = re.compile(r"## Tests Review: .+")
TR_DIFF = (
    re.compile(r"diff: handed-in: \S.*"),
    re.compile(r"diff: derived: unstaged \+ staged \+ untracked \+ \S+\.\.\.HEAD \(base resolved: \S+\)"),
)
TR_SUITE = re.compile(
    r"suite: (?:run: (?P<command>.+) \(exit (?P<exit>-?\d+), (?P<duration>.+)\)"
    r"|not run: (?P<reason>\S.*)"
    r"|none found \(searched: (?P<searched>.+)\))"
)
TR_RED = re.compile(r"red: [1-9]\d* tests? failing; (?:attributed: \S.*|unattributed: no stale reference found)")
TR_TESTS_HEADING = "### Tests"
TR_FINDINGS_HEADING = "### Findings (most severe first)"
TR_GAPS_HEADING = "### Gaps"
TR_TESTS_HEADER = "| # | Test | Mutation | Assertion | Verdict |"
NO_TESTS_IN_DIFF = "No tests in the diff."
TR_NO_GAPS = "- (no gaps)"
NO_TESTS = "No tests to review."
TR_DELIMITER = re.compile(r"\|(\s*:?-{3,}:?\s*\|){5}")
TR_ROW = re.compile(rf"(?P<where>{LOC}) (?P<name>\S.*)")
TR_TESTS_VERDICTS = ("MUTABLE", "STERILE", "SKIPPED")
TR_FINDING = re.compile(rf"(?P<number>[1-9]\d*)\. \[(?P<severity>BLOCK|HIGH|MEDIUM|LOW)\] (?P<where>{LOC}): (?P<title>\S.*)")
TR_LABELS = ("Evidence", "Mutation", "Remedy")
TR_LABEL = re.compile(r"\s+(?P<label>Evidence|Mutation|Remedy):(?: (?P<text>.*))?")
TR_MUTATION_LOCATION = re.compile(rf"{LOC}: ")
TR_GAP = re.compile(rf"- \[(?P<severity>HIGH|MEDIUM)\] (?P<where>{LOC}): (?P<text>\S.* \((?:branch|boundary)\))")
TR_VERDICT = re.compile(r"### Verdict: (?P<verdict>SOUND|UNSOUND)")
BACKTICKED = re.compile(r"`([^`]+)`")
LOC_ONLY = re.compile(LOC)
NO_FINDINGS = "No findings."
NO_CHANGES = "No changes to review."
BULLETS = ("Rule", "Evidence", "Trigger", "Impact", "Fix", "Gate")
BLOCK_TIERS = ("Blocker", "Major", "Minor", "Question")
TAGS = ("YAGNI", "KISS", "DRY", "SOLID", "FP", "Data", "Boundaries")
SECTIONS = (
    "Red Flags", "Design & Functionality", "Data Shape", "Complexity", "Boundaries", "Scope Discipline", "Abstractions",
    "Config vs Code", "Immutability & FP", "Error Handling & Resources", "Structural Code Smells",
    "Comments & Documentation", "Consistency", "Naming clarity",
)
# The tiers no gate can produce outside these sections: a Blocker exists only in Red Flags, and a merge never
# lowers a cluster to Nit, so a Nit outside the four Nit sections has no origin.
BLOCKER_SECTIONS = ("Red Flags",)
NIT_SECTIONS = ("Scope Discipline", "Comments & Documentation", "Consistency", "Naming clarity")
# The tags a section may carry: its own default plus the items that override it inline.
SECTION_TAGS = {
    "Red Flags": (),
    "Design & Functionality": ("DRY", "SOLID", "YAGNI"),
    "Data Shape": ("Data", "SOLID"),
    "Complexity": ("KISS",),
    "Boundaries": ("Boundaries", "FP", "KISS", "SOLID"),
    "Scope Discipline": (),
    "Abstractions": ("YAGNI", "KISS"),
    "Config vs Code": (),
    "Immutability & FP": ("FP",),
    "Error Handling & Resources": (),
    "Structural Code Smells": ("SOLID", "KISS"),
    "Comments & Documentation": (),
    "Consistency": (),
    "Naming clarity": (),
}
TIER_SEVERITY = {"Blocker": "BLOCK", "Major": "HIGH", "Minor": "LOW", "Nit": "NIT", "Question": "QUESTION", "FYI": "FYI"}
COUNTED_TIERS = {"blockers": "Blocker", "major": "Major", "minor": "Minor", "nits": "Nit", "questions": "Question"}


class ReportError(Exception):
    """One line of a report that breaks its grammar, with the rule it breaks.

    `all` carries every violation one parse pass found, in the order it met them;
    `line` and `message` keep the first one, so a caller that reads only those
    keeps its old behaviour.
    """

    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"{line}: {message}")
        self.line = line
        self.message = message
        self.all: tuple[tuple[int, str], ...] = ((line, message),)


class Problems:
    """The violations of one parse pass, collected instead of raised on the first."""

    def __init__(self) -> None:
        self.items: list[tuple[int, str]] = []

    def add(self, line: int, message: str) -> None:
        self.items.append((line, message))

    def add_error(self, error: ReportError) -> None:
        self.add(error.line, error.message)

    def raise_if_any(self) -> None:
        """Raise one ReportError carrying every violation, or return quietly."""
        if not self.items:
            return
        first_line, first_message = self.items[0]
        rest = "".join(f"\n{line}: {message}" for line, message in self.items[1:])
        raised = ReportError(first_line, first_message + rest)
        raised.all = tuple(self.items)
        raise raised


class Severity(Enum):
    """The report severities, most severe first, with the policy each one carries."""

    BLOCK = (0, "B", True, 0, True)
    HIGH = (1, "H", True, 0, True)
    MEDIUM = (2, "M", True, 1, True)
    LOW = (3, "L", True, 1, False)
    NIT = (4, "N", True, 1, False)
    GAP = (5, "G", True, 1, False)
    QUESTION = (6, "Q", True, 1, False)
    FYI = (7, "F", False, 1, False)

    def __init__(self, rank: int, letter: str, draft_required: bool, hedges_allowed: int, example_required: bool) -> None:
        self.rank = rank
        self.letter = letter
        self.draft_required = draft_required
        self.hedges_allowed = hedges_allowed
        self.example_required = example_required


@dataclass(frozen=True)
class Location:
    path: str
    start: int | None
    end: int | None


@dataclass(frozen=True)
class Record:
    key: str
    source: str
    ref: str
    agent_severity: str
    severity: str
    title: str
    locations: tuple[Location, ...]
    fields: tuple[tuple[str, str], ...]
    demoted_from: str | None


@dataclass(frozen=True)
class Parsed:
    agent: str
    status: str
    verdict: str | None
    diff_source: str | None
    detail: str | None
    records: tuple[Record, ...]
    coverage: tuple["Coverage", ...] = ()
    residual_risk: str | None = None


@dataclass(frozen=True)
class Coverage:
    """One Integration Coverage line as written: the status and detail the records may drop."""

    line: int
    where: str
    status: str
    detail: str


Line = tuple[int, str]


def parse_location(text: str) -> Location:
    """Read `path`, `path:N` or `path:N-M`; anything else raises ValueError."""
    found = LOCATION.fullmatch(text)
    if not found:
        raise ValueError(f"not a location: {text}")
    start = int(found["start"]) if found["start"] else None
    end = int(found["end"]) if found["end"] else start
    if start and end and end < start:
        raise ValueError(f"the range ends before it starts: {text}")
    return Location(found["path"], start, end)


def locations_of(number: int, where: str) -> tuple[Location, ...]:
    if where.startswith("(") or where == NO_LOCATION:
        return ()
    try:
        return (parse_location(where),)
    except ValueError as error:
        raise ReportError(number, str(error)) from error


def coverage_locations(number: int, where: str) -> tuple[Location, ...]:
    """The locations of one coverage line: a path, or a path and the comma-separated line specs after it, one location each."""
    path, colon, specs = where.partition(":")
    if not colon:
        return locations_of(number, where)
    try:
        return tuple(parse_location(f"{path}:{spec}") for spec in specs.split(","))
    except ValueError as error:
        raise ReportError(number, str(error)) from error


def numbered_lines(text: str) -> list[Line]:
    """Right-stripped lines with their 1-based numbers, without the blank lines at either end."""
    lines = [(number, raw.rstrip()) for number, raw in enumerate(text.replace("\r\n", "\n").split("\n"), start=1)]
    while lines and not lines[-1][1]:
        lines.pop()
    while lines and not lines[0][1]:
        lines.pop(0)
    return lines


def split_sections(lines: list[Line]) -> tuple[list[Line], list[tuple[Line, list[Line]]]]:
    """The lines before the first `### ` heading, then each heading with its non-blank body.

    The body of the verdict heading is the residual risk, so nothing after it is skipped."""
    header: list[Line] = []
    sections: list[tuple[Line, list[Line]]] = []
    for number, line in lines:
        if line.startswith("### "):
            sections.append(((number, line), []))
        elif sections:
            if line:
                sections[-1][1].append((number, line))
        else:
            header.append((number, line))
    return header, sections


def expect_heading(sections: list[tuple[Line, list[Line]]], index: int, heading: str, last: int) -> tuple[Line, list[Line]]:
    if index >= len(sections) or not (sections[index][0][1] == heading or sections[index][0][1].startswith(f"{heading}:")):
        raise ReportError(sections[index][0][0] if index < len(sections) else last, f"expected the heading `{heading}`")
    return sections[index]


def record(source: str, key: str, ref: str, agent_severity: str, severity: Severity, title: str, where: tuple[Location, ...], fields: tuple[tuple[str, str], ...] = ()) -> Record:
    return Record(key, source, ref, agent_severity, severity.name, title, where, fields, None)


def finished_finding(header: Line, found: re.Match[str], fields: list[list]) -> Record:
    seen = {label for label, _, _ in fields}
    required = [label for label in LABELS if label != "Prescription" or found["severity"] in BLOCKING]
    missing = [label for label in required if label not in seen]
    if missing:
        raise ReportError(header[0], f"finding {found['number']} lacks {', '.join(missing)}")
    for label, text, number in fields:
        check_text(number, label, text)
    return record(
        "code-qa",
        f"qa.F{found['number']}",
        f"#{found['number']}",
        found["severity"],
        Severity[found["severity"]],
        found["title"],
        locations_of(header[0], found["where"]),
        tuple((label, text) for label, text, _ in fields),
    )


def check_text(number: int, label: str, text: str) -> None:
    if not text:
        raise ReportError(number, f"the label {label} has no text")
    if label == "Lens":
        chosen = [token.strip() for token in re.split(r"[/,]", text) if token.strip()]
        if not chosen or any(token not in LENSES for token in chosen):
            raise ReportError(number, f"Lens is one of {', '.join(LENSES)}, or several of them joined by / or ,")
    if label == "Prescription" and not QA_PRESCRIPTION.fullmatch(text):
        raise ReportError(number, "Prescription is `API change|deterministic check|regression test|none - <remedy>`")


def add_label(number: int, labelled: re.Match[str], fields: list[list]) -> None:
    label, text = labelled["label"], labelled["text"] or ""
    if fields and LABELS.index(label) <= LABELS.index(fields[-1][0]):
        raise ReportError(number, f"the labels come once each, in the order {', '.join(LABELS)}")
    fields.append([label, text, number])


def numbered_findings(body: list[Line], problems: Problems) -> list[Record]:
    findings: list[Record] = []
    header: Line | None = None
    found: re.Match[str] | None = None
    fields: list[list] = []
    broken = False
    expected = 0
    last_rank: int | None = None

    def close() -> None:
        nonlocal header, found, fields, broken
        if header and found and not broken:
            try:
                findings.append(finished_finding(header, found, fields))
            except ReportError as error:
                problems.add_error(error)
        header, found, fields, broken = None, None, [], False

    for number, line in body:
        opened = QA_FINDING.fullmatch(line)
        if opened:
            close()
            expected += 1
            if int(opened["number"]) != expected:
                problems.add(number, f"findings are numbered 1..n, this one should be {expected}")
                broken = True
            if last_rank is not None and Severity[opened["severity"]].rank < last_rank:
                problems.add(number, "findings run from the most severe to the least")
                broken = True
            last_rank = Severity[opened["severity"]].rank
            header, found, fields = (number, line), opened, []
            continue
        if not line.startswith((" ", "\t")):
            problems.add(number, "a finding header is `N. [BLOCK|HIGH|MEDIUM|LOW] path:lines: defect`, on one line")
            close()
            broken = True
            continue
        if broken:
            continue
        labelled = QA_LABEL.fullmatch(line)
        if labelled:
            if header is None:
                problems.add(number, "an indented line must follow a Failure scenario, Premises, Lens or Prescription label (a finding header is one line)")
                broken = True
                continue
            try:
                add_label(number, labelled, fields)
            except ReportError as error:
                problems.add_error(error)
                broken = True
        elif fields and header is not None:
            fields[-1][1] = (fields[-1][1] + " " + line.strip()).strip()
        else:
            problems.add(number, "an indented line must follow a Failure scenario, Premises, Lens or Prescription label (a finding header is one line)")
            broken = True
    close()
    return findings


def coverage_records(body: list[Line], problems: Problems) -> list[Record]:
    records: list[Record] = []
    for index, (number, line) in enumerate(body, start=1):
        found = QA_COVERAGE.fullmatch(line)
        if not found:
            problems.add(number, f"a coverage line is `- <path[:lines]|{OTHER_PATHS}|{NO_SUITE}>: COVERED|PARTIAL|NOT COVERED (<detail>)`")
            continue
        where, status, detail = found["where"], found["status"], found["detail"]
        key, ref = f"qa.C{index}", f"coverage line {index}"
        if where == NO_SUITE:
            if status != "NOT COVERED":
                problems.add(number, f"`{NO_SUITE}` takes only NOT COVERED")
                continue
            records.append(record("code-qa", key, ref, status, Severity.FYI, f"No integration suite ({detail})", ()))
        elif status != "COVERED":
            try:
                locations = coverage_locations(number, where)
            except ReportError as error:
                problems.add_error(error)
                continue
            records.append(record("code-qa", key, ref, status, Severity.GAP, detail, locations, (("Status", status),)))
    return records


def question_records(heading: Line, body: list[Line], problems: Problems) -> list[Record]:
    if not body:
        problems.add(heading[0], "Open Questions holds `- (none)` or one line per question")
        return []
    if [line for _, line in body] == ["- (none)"]:
        return []
    records: list[Record] = []
    for index, (number, line) in enumerate(body, start=1):
        found = QA_QUESTION.fullmatch(line)
        if not found:
            problems.add(number, f"an open question is `- <path:lines|{NO_FILE}> - <question and lookup>`, or `- (none)` alone")
            continue
        try:
            locations = locations_of(number, found["where"])
        except ReportError as error:
            problems.add_error(error)
            continue
        records.append(record("code-qa", f"qa.Q{index}", f"open question {index}", "QUESTION", Severity.QUESTION, found["text"], locations))
    return records


def heading_or_none(sections: list[tuple[Line, list[Line]]], index: int, heading: str, last: int, problems: Problems) -> tuple[Line, list[Line]] | None:
    """The heading and body at that index, or the violation recorded and None."""
    try:
        return expect_heading(sections, index, heading, last)
    except ReportError as error:
        problems.add_error(error)
        return None


def parse_code_qa(text: str) -> Parsed:
    """Parse one code-qa report, collecting every violation of the pass before raising."""
    problems = Problems()
    parsed = _parse_code_qa(text, problems)
    problems.raise_if_any()
    assert parsed is not None
    return parsed


def _parse_code_qa(text: str, problems: Problems) -> Parsed | None:
    lines = numbered_lines(text)
    if not lines:
        problems.add(1, "the first line is `## Code QA: <context>`")
        return None
    if not QA_TITLE.fullmatch(lines[0][1]):
        problems.add(lines[0][0], "the first line is `## Code QA: <context>`")
    last = lines[-1][0]
    header, sections = split_sections(lines[1:])
    sources = [(number, line[len("diff: "):]) for number, line in header if QA_DIFF.fullmatch(line)]
    if len(sources) != 1:
        problems.add(sources[1][0] if len(sources) > 1 else lines[0][0],
                     "the header holds one `diff: handed-in: <source>` or `diff: derived: <source>` line")
    findings = heading_or_none(sections, 0, FINDINGS_HEADING, last, problems)
    if findings is None:
        return None
    findings_heading, body = findings
    if not body:
        problems.add(findings_heading[0], "Findings holds numbered findings or a single declared line")
        return None
    opening = body[0][1]
    declined = NO_DIFF if opening == NO_DIFF else opening if QA_DIFF_UNAVAILABLE.fullmatch(opening) else None
    if (declined or opening == NO_DEFECTS) and len(body) != 1:
        problems.add(body[1][0], f"`{opening}` stands alone under Findings")
        return None
    records = [] if declined or opening == NO_DEFECTS else numbered_findings(body, problems)
    coverage_entries: tuple[Coverage, ...] = ()
    if not declined:
        coverage = heading_or_none(sections, 1, COVERAGE_HEADING, last, problems)
        if coverage is None:
            return None
        coverage_heading, coverage_body = coverage
        if not coverage_body:
            problems.add(coverage_heading[0], "Integration Coverage holds at least one line")
            return None
        records += coverage_records(coverage_body, problems)
        found_coverage = []
        for number, line in coverage_body:
            one = QA_COVERAGE.fullmatch(line)
            if one:
                found_coverage.append(Coverage(number, one["where"], one["status"], one["detail"]))
        coverage_entries = tuple(found_coverage)
        questions = heading_or_none(sections, 2, QUESTIONS_HEADING, last, problems)
        if questions is None:
            return None
        questions_heading, questions_body = questions
        records += question_records(questions_heading, questions_body, problems)
    verdict_section = heading_or_none(sections, 1 if declined else 3, "### Verdict", last, problems)
    if verdict_section is None:
        return None
    (verdict_number, verdict_line), verdict_body = verdict_section
    verdict = QA_VERDICT.fullmatch(verdict_line)
    if not verdict:
        problems.add(verdict_number, "the verdict line is `### Verdict: PASS`, `### Verdict: BLOCK` or `### Verdict: NEEDS CLARIFICATION`")
        return None
    if declined and verdict["verdict"] != "NEEDS CLARIFICATION":
        problems.add(verdict_number, "a review that did not run closes with `### Verdict: NEEDS CLARIFICATION`")
        return None
    if not declined and (verdict["verdict"] == "BLOCK") != any(r.severity in BLOCKING for r in records if r.key.startswith("qa.F")):
        problems.add(verdict_number, "the verdict is BLOCK exactly when a BLOCK or HIGH finding exists")
    status = "reviewed" if not declined else "no_changes" if declined == NO_DIFF else "diff_unavailable"
    source = sources[0][1] if len(sources) == 1 else None
    residual = "\n".join(text for _, text in verdict_body).strip() or None
    return Parsed("code-qa", status, verdict["verdict"], source, declined, tuple(records), coverage_entries, residual)


def table_cells(line: str) -> list[str]:
    """The cells of a table row: split on unescaped pipes, `\\|` read as a literal pipe."""
    return [cell.replace("\\|", "|").strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]]


@dataclass(frozen=True)
class Row:
    number: int
    id: str
    tier: str
    tag: str
    section: str
    where: str
    rule: str
    summary: str


SKIPPED = re.compile(r"skipped \(\S.*\)")


def tier_allowed(section: str, tier: str) -> bool:
    """The tiers a section can carry: a Blocker only in Red Flags, a Nit only where one is born."""
    if tier == "Blocker":
        return section in BLOCKER_SECTIONS
    if tier == "Nit":
        return section in NIT_SECTIONS
    return True


def tag_allowed(section: str, tag: str) -> bool:
    """The tags a section can carry: empty, or one of its default and item tags."""
    return not tag or tag in SECTION_TAGS.get(section, ())


def index_rows(body: list[Line], problems: Problems) -> tuple[list[Row], list[Line]]:
    """The index table at the top of the Findings body, and the lines after it.

    A row that breaks a rule is recorded and skipped, so one pass names every broken row."""
    if not body or body[0][1] != CR_HEADER_ROW:
        problems.add(body[0][0] if body else 1, f"the index starts with the row `{CR_HEADER_ROW}`, or the single line `{NO_FINDINGS}`")
        return [], []
    if len(body) < 2 or not CR_DELIMITER.fullmatch(body[1][1]):
        problems.add(body[1][0] if len(body) > 1 else body[0][0], "the index header is followed by its delimiter row")
        return [], []
    rows: list[Row] = []
    seen = 0
    rest = body[2:]
    while rest and rest[0][1].startswith("|"):
        (number, line), rest = rest[0], rest[1:]
        seen += 1
        cells = table_cells(line)
        if len(cells) != 7:
            problems.add(number, f"an index row has 7 cells, this one has {len(cells)} (a literal pipe is written `\\|`)")
            continue
        row = Row(number, *cells)
        broken = False
        if row.id != f"F{seen}":
            problems.add(number, f"findings are numbered F1..Fn in row order, this one should be F{seen}")
            broken = True
        if row.tier not in TIER_SEVERITY:
            problems.add(number, f"the tier is one of {', '.join(TIER_SEVERITY)}")
            broken = True
        elif row.section in SECTIONS and not tier_allowed(row.section, row.tier):
            problems.add(number, f"the tier {row.tier} does not print under {row.section}")
            broken = True
        if row.tag and row.tag not in TAGS:
            problems.add(number, f"the tag is empty or one of {', '.join(TAGS)}")
            broken = True
        elif row.section in SECTIONS and not tag_allowed(row.section, row.tag):
            problems.add(number, f"the tag {row.tag} does not belong to {row.section}")
            broken = True
        if row.section not in SECTIONS:
            problems.add(number, "the section is one of the 14 checklist sections")
            broken = True
        elif rows and rows[-1].section in SECTIONS:
            if row.tier in TIER_SEVERITY and rows[-1].tier in TIER_SEVERITY:
                if list(TIER_SEVERITY).index(row.tier) < list(TIER_SEVERITY).index(rows[-1].tier):
                    problems.add(number, f"rows run in tier order: {', '.join(TIER_SEVERITY)}")
                    broken = True
                elif row.tier == rows[-1].tier and SECTIONS.index(row.section) < SECTIONS.index(rows[-1].section):
                    problems.add(number, f"rows of one tier run in checklist order: {row.section} comes before {rows[-1].section}")
                    broken = True
        if not (row.where == NO_LOCATION or LOCATION.fullmatch(row.where)):
            problems.add(number, f"the location is `path:line`, `path:start-end`, `path` or `{NO_LOCATION}`")
            broken = True
        if not row.rule or not row.summary:
            problems.add(number, "the Rule and Summary cells are not empty")
            broken = True
        rows.append(row)
    if not rows and not problems.items:
        problems.add(rest[0][0] if rest else body[-1][0], "the index holds at least one row")
    return rows, rest


def coverage_tables(body: list[Line], problems: Problems, heading_line: int) -> None:
    """The two Coverage tables: the 14 checklist sections in order, then one state per file."""
    if not body or body[0][1] != CR_COVERAGE_ROW:
        problems.add(body[0][0] if body else heading_line, f"Coverage opens with `{CR_COVERAGE_ROW}`")
        return
    if len(body) < 2 or not CR_DELIMITER_2.fullmatch(body[1][1]):
        problems.add(body[1][0] if len(body) > 1 else heading_line, "the Check header is followed by its delimiter row")
        return
    index = 2
    checks: list[tuple[int, str, str]] = []
    while index < len(body) and body[index][1].startswith("|") and body[index][1] != CR_FILE_ROW:
        number, line = body[index]
        cells = table_cells(line)
        if len(cells) != 2:
            problems.add(number, "a Coverage row has 2 cells")
        else:
            checks.append((number, cells[0], cells[1]))
        index += 1
    if checks and checks[0][1] == CR_REPO_CHECK:
        number, _, state = checks.pop(0)
        if not SKIPPED.fullmatch(state):
            problems.add(number, f"`{CR_REPO_CHECK}` reads `skipped (<reason>)`")
    if [name for _, name, _ in checks] != list(SECTIONS):
        problems.add(checks[0][0] if checks else heading_line, "the Check table holds the 14 checklist sections, in order")
    for number, _, state in checks:
        if state != "run" and not SKIPPED.fullmatch(state):
            problems.add(number, "a Check state is `run` or `skipped (<reason>)`")
    if index >= len(body) or body[index][1] != CR_FILE_ROW:
        problems.add(body[index][0] if index < len(body) else heading_line, f"the File table opens with `{CR_FILE_ROW}`")
        return
    if index + 1 >= len(body) or not CR_DELIMITER_2.fullmatch(body[index + 1][1]):
        problems.add(body[index + 1][0] if index + 1 < len(body) else heading_line, "the File header is followed by its delimiter row")
        return
    index += 2
    files = 0
    while index < len(body):
        number, line = body[index]
        index += 1
        cells = table_cells(line)
        if len(cells) != 2 or not cells[0]:
            problems.add(number, "a File row has 2 cells: the path and its state")
            continue
        files += 1
        if cells[1] not in CR_FILE_STATES and not SKIPPED.fullmatch(cells[1]):
            problems.add(number, "a File state is `run`, `run (Red Flags and G2 only)` or `skipped (<reason>)`")
    if not files:
        problems.add(heading_line, "the File table holds one row per file of the diff")


def finding_blocks(rows: list[Row], body: list[Line], end: int) -> dict[str, list[tuple[str, str]]]:
    """One block per Blocker, Major, Minor and Question row, in index order; each holds six bullets."""
    expected = [row for row in rows if row.tier in BLOCK_TIERS]
    blocks: dict[str, list[list[str]]] = {}

    def check(number: int) -> None:
        if blocks and [label for label, _ in list(blocks.values())[-1]] != list(BULLETS):
            raise ReportError(number, f"block {list(blocks)[-1]} holds the bullets {', '.join(BULLETS)}, in that order")
        if blocks:
            empty = [label for label, text in list(blocks.values())[-1] if not text]
            if empty:
                raise ReportError(number, f"block {list(blocks)[-1]}: the label {empty[0]} has no text")
            row = expected[len(blocks) - 1]
            fix = dict((label, text) for label, text in list(blocks.values())[-1]).get("Fix", "")
            if row.tier == "Minor" and len(fix.split()) < 3:
                raise ReportError(number, f"a Minor's Fix names the replacement in at least three words, not `{fix}`")

    for number, line in body:
        opened = CR_BLOCK.fullmatch(line)
        if opened:
            check(number)
            if len(blocks) == len(expected):
                raise ReportError(number, f"{opened['id']} has a block but its row is a Nit or an FYI, or does not exist")
            row = expected[len(blocks)]
            if (opened["id"], opened["tier"], opened["section"]) != (row.id, row.tier, row.section):
                raise ReportError(number, f"{row.id} has no block here: the next block is `#### {row.id} — {row.tier} — {row.section}`")
            blocks[row.id] = []
            continue
        if not blocks:
            raise ReportError(number, "a block opens with `#### F<n> — <Tier> — <Section>`")
        bullet = CR_BULLET.fullmatch(line)
        if bullet:
            list(blocks.values())[-1].append([bullet["label"], bullet["text"] or ""])
        elif line.startswith(("  ", "\t")) and list(blocks.values())[-1]:
            list(blocks.values())[-1][-1][1] = (list(blocks.values())[-1][-1][1] + " " + line.strip()).strip()
        else:
            raise ReportError(number, f"a block holds only the bullets {', '.join(BULLETS)}")
    check(end)
    if len(blocks) < len(expected):
        raise ReportError(end, f"{expected[len(blocks)].id} has no block")
    return {key: [(label, text) for label, text in bullets] for key, bullets in blocks.items()}


def reviewer_record(row: Row, block: list[tuple[str, str]] | None) -> Record:
    fields = [("Section", row.section)] + ([("Tag", row.tag)] if row.tag else []) + (block or [("Rule", row.rule)])
    return Record(
        f"cr.{row.id}", "code-reviewer", row.id, row.tier, TIER_SEVERITY[row.tier], row.summary,
        locations_of(row.number, row.where), tuple(fields), None,
    )


def parse_code_reviewer(text: str) -> Parsed:
    """Parse one code-reviewer report, collecting every violation of the pass before raising."""
    problems = Problems()
    parsed = _parse_code_reviewer(text, problems)
    problems.raise_if_any()
    return parsed


def _parse_code_reviewer(text: str, problems: Problems) -> Parsed:
    lines = numbered_lines(text)
    if len(lines) == 1 and lines[0][1] == NO_CHANGES:
        return Parsed("code-reviewer", "no_changes", None, None, NO_CHANGES, ())
    if len(lines) == 1 and QA_DIFF_UNAVAILABLE.fullmatch(lines[0][1]):
        return Parsed("code-reviewer", "diff_unavailable", None, None, lines[0][1], ())
    empty = Parsed("code-reviewer", "reviewed", None, None, None, ())
    if not lines or not CR_TITLE.fullmatch(lines[0][1]):
        problems.add(lines[0][0] if lines else 1, "the first line is `## Review: <context>`")
        return empty
    last = lines[-1][0]
    header, sections = split_sections(lines[1:])
    sources = [line[len("diff: "):] for _, line in header if CR_DIFF_HANDED.fullmatch(line) or CR_DIFF_DERIVED.fullmatch(line)]
    if len(sources) != 1:
        problems.add(lines[0][0], "the header holds one `diff: handed-in: <source>` line, or one `diff: derived: unstaged + staged + untracked + <base>...HEAD (base resolved: <ref>)` line")
        return empty
    if len(sections) != 3:
        problems.add(sections[3][0][0] if len(sections) > 3 else last, "a report holds `### Findings`, `### Coverage` and `### Verdict:`, in that order and nothing else")
        return empty
    findings_heading, body = sections[0]
    if findings_heading[1] != CR_FINDINGS_HEADING:
        problems.add(findings_heading[0], f"expected the heading `{CR_FINDINGS_HEADING}`")
        return empty
    rows: list[Row] = []
    blocks: dict[str, list[tuple[str, str]]] = {}
    if [line for _, line in body] == [NO_FINDINGS]:
        rows, blocks = [], {}
    else:
        rows, rest = index_rows(body, problems)
        if rows:
            try:
                blocks = finding_blocks(rows, rest, sections[1][0][0])
            except ReportError as error:
                problems.add_error(error)
    coverage_heading, coverage_body = sections[1]
    if coverage_heading[1] != CR_COVERAGE_HEADING:
        problems.add(coverage_heading[0], f"expected the heading `{CR_COVERAGE_HEADING}`")
    else:
        coverage_tables(coverage_body, problems, coverage_heading[0])
    (number, line), _ = sections[2]
    verdict = CR_VERDICT.fullmatch(line)
    if not verdict:
        problems.add(number, "the verdict line is `### Verdict: READY|NEEDS WORK (<n> blockers, <n> major, <n> minor, <n> nits, <n> questions)`")
    else:
        tiers = [row.tier for row in rows]
        if any(int(verdict[word]) != tiers.count(tier) for word, tier in COUNTED_TIERS.items()):
            problems.add(number, "the verdict counts differ from the index rows (FYI is not counted)")
        if (verdict["verdict"] == "NEEDS WORK") != bool(tiers.count("Blocker") + tiers.count("Major")):
            problems.add(number, "the verdict is NEEDS WORK exactly when a Blocker or a Major exists")
    trailer = [(n, text) for n, text in lines if n > number and text]
    for n, text in trailer:
        if not CR_DATA.fullmatch(text):
            problems.add(n, "only one `Data: <text>` line may follow the verdict")
    if len(trailer) > 1:
        problems.add(trailer[1][0], "only one `Data: <text>` line may follow the verdict")
    if problems.items:
        return empty
    records = [reviewer_record(row, blocks.get(row.id)) for row in rows]
    records += [Record("cr.D1", "code-reviewer", "Data", "FYI", "FYI", text, (), (), None) for _, text in trailer]
    return Parsed("code-reviewer", "reviewed", verdict["verdict"], sources[0], None, tuple(records))


def span_locations(number: int, text: str, anchored: bool) -> tuple[Location, ...]:
    """The `path:lines` spans of a bullet. An anchor holds nothing else; Evidence skips the spans that are not locations."""
    found: list[Location] = []
    for token in BACKTICKED.findall(text):
        if not LOC_ONLY.fullmatch(token):
            if anchored:
                raise ReportError(number, f"every backticked token of Anchored in scope is `path:lines`, `{token}` is not")
            continue
        try:
            found.append(parse_location(token))
        except ValueError as error:
            raise ReportError(number, str(error)) from error
    if anchored and not found:
        raise ReportError(number, "Anchored in scope names at least one `path:lines`")
    return tuple(found)


def refactor_record(header: Line, found: re.Match[str], bullets: list[list]) -> Record:
    if len(bullets) != len(RF_BULLETS):
        raise ReportError(header[0], f"RF-{found['number']} holds the bullets {', '.join(RF_BULLETS)}, in that order")
    by_label = {label: (number, text) for label, text, number in bullets}
    anchored = span_locations(*by_label["Anchored in scope"], anchored=True)
    cited = span_locations(*by_label["Evidence"], anchored=False)
    fields = (("Category", f"A{found['category']} {found['smell']}"), ("Priority", f"P{found['priority']}"))
    fields += tuple((label, by_label[label][1]) for label in RF_BULLETS if label != "Anchored in scope")
    return Record(
        f"rf.RF-{found['number']}", "refactor-planner", f"RF-{found['number']}", f"P{found['priority']}", "LOW",
        found["smell"], tuple(dict.fromkeys(anchored + cited)), fields, None,
    )


def refactor_candidates(body: list[Line]) -> list[Record]:
    if [line for _, line in body] == [RF_NONE]:
        return []
    records: list[Record] = []
    header: Line | None = None
    found: re.Match[str] | None = None
    bullets: list[list] = []
    for number, line in body:
        opened = RF_CANDIDATE.fullmatch(line)
        if opened:
            if header and found:
                records.append(refactor_record(header, found, bullets))
            if int(opened["number"]) != len(records) + 1:
                raise ReportError(number, f"candidates are numbered RF-1..RF-n, this one should be RF-{len(records) + 1}")
            header, found, bullets = (number, line), opened, []
            continue
        if not found:
            raise ReportError(number, "Findings holds `- (none)` or blocks that open with `#### [RF-n] A<k> <smell>: P<1|2|3>`")
        bullet = RF_BULLET.fullmatch(line)
        if bullet and bullet["label"] == "Priority basis":
            raise ReportError(number, "a diff-mode report has no Priority basis line")
        if bullet:
            if len(bullets) >= len(RF_BULLETS) or bullet["label"] != RF_BULLETS[len(bullets)]:
                raise ReportError(number, f"a block holds the bullets {', '.join(RF_BULLETS)}, in that order")
            bullets.append([bullet["label"], bullet["text"], number])
        elif line.startswith("  ") and bullets:
            bullets[-1][1] += " " + line.strip()
        else:
            raise ReportError(number, f"a block holds only the bullets {', '.join(RF_BULLETS)}")
    if header and found:
        records.append(refactor_record(header, found, bullets))
    return records


def list_entries(heading: Line, body: list[Line]) -> list[Line]:
    """The entries of a list section: each opens with `- ` and wraps on indented lines; `- (none)` stands alone."""
    if [line for _, line in body] == [RF_NONE]:
        return []
    entries: list[Line] = []
    for number, line in body:
        if line.startswith("- "):
            entries.append((number, line))
        elif line.startswith("  ") and entries:
            entries[-1] = (entries[-1][0], f"{entries[-1][1]} {line.strip()}")
        else:
            raise ReportError(number, f"`{heading[1]}` holds `{RF_NONE}` alone or entries that open with `- ` and wrap on indented lines")
        if entries[-1][1] == RF_NONE:
            raise ReportError(number, f"`{RF_NONE}` stands alone")
    if not entries:
        raise ReportError(heading[0], f"`{heading[1]}` holds `{RF_NONE}` or one entry per finding")
    return entries


def unresolved_records(entries: list[Line]) -> list[Record]:
    records: list[Record] = []
    for number, text in entries:
        found = RF_UNRESOLVED.fullmatch(text)
        if not found:
            raise ReportError(number, "an unresolved entry is `- [RF-U<n>] A<k> <smell> at `path:lines`, missing fact: <fact>, resolves via: <lookup>`")
        if int(found["number"]) != len(records) + 1:
            raise ReportError(number, f"unresolved entries are numbered RF-U1..RF-Un, this one should be RF-U{len(records) + 1}")
        key = f"RF-U{found['number']}"
        try:
            locations = (parse_location(found["where"]),)
        except ValueError as error:
            raise ReportError(number, str(error)) from error
        records.append(Record(
            f"rf.{key}", "refactor-planner", key, "RF-U", "QUESTION", f"{found['smell']}: missing fact: {found['fact']}",
            locations, (("Resolves via", found["via"]),), None,
        ))
    return records


def scope_diff(heading: Line, body: list[Line]) -> str:
    for number, line in body:
        if line.startswith("- Area:"):
            raise ReportError(number, "the Area line belongs to area mode; a diff-mode Scope opens with `- Diff:`")
    for index, (number, line) in enumerate(body):
        if index >= len(RF_SCOPE) or not RF_SCOPE[index].fullmatch(line):
            raise ReportError(number, "Scope holds, in order: Diff, Files in scope, Coverage, Out of language scope, and optionally Out of contract")
    if len(body) < RF_REQUIRED_SCOPE:
        raise ReportError(heading[0], "Scope holds, in order: Diff, Files in scope, Coverage, Out of language scope, and optionally Out of contract")
    return RF_SCOPE[0].fullmatch(body[0][1])["diff"]


def parse_refactor_planner(text: str) -> Parsed:
    lines = numbered_lines(text)
    for index, (number, line) in enumerate(lines):
        if line == RF_BLOCKED:
            detail = next((later for _, later in lines[index + 1:] if later), None)
            if detail is None:
                raise ReportError(number, f"`{RF_BLOCKED}` is followed by its detail line")
            return Parsed("refactor-planner", "blocked", None, None, detail, ())
    if not lines or not RF_TITLE.fullmatch(lines[0][1]):
        raise ReportError(lines[0][0] if lines else 1, "the first line is `## Refactor Candidates: <context>`")
    last = lines[-1][0]
    _, sections = split_sections(lines[1:])
    bodies = [expect_heading(sections, index, heading, last) for index, heading in enumerate(RF_HEADINGS)]
    diff = scope_diff(*bodies[0])
    records = refactor_candidates(bodies[1][1])
    unresolved = unresolved_records(list_entries(*bodies[2]))
    filtered = list_entries(*bodies[3])
    (number, line), trailing = bodies[4]
    if trailing or len(sections) > len(RF_HEADINGS):
        raise ReportError(trailing[0][0] if trailing else sections[len(RF_HEADINGS)][0][0], "nothing follows the Summary line")
    summary = RF_SUMMARY.fullmatch(line)
    if not summary:
        raise ReportError(number, "the last line is `### Summary: <N> candidates (<x> P1, <y> P2, <z> P3), <u> unresolved, <k> filtered out`")
    priorities = [record.agent_severity for record in records]
    counted = {"candidates": len(records), "p1": priorities.count("P1"), "p2": priorities.count("P2"), "p3": priorities.count("P3"),
               "unresolved": len(unresolved), "filtered": len(filtered)}
    wrong = [f"{name} {summary[name]} against {value}" for name, value in counted.items() if int(summary[name]) != value]
    if wrong:
        raise ReportError(number, f"the Summary counts differ from the report: {', '.join(wrong)}")
    return Parsed("refactor-planner", "reviewed", None, diff, None, tuple(records + unresolved))


def tests_row_records(body: list[Line], problems: Problems) -> list[Record]:
    """One FYI record per row of the Tests table: the test, its mutation, its assertion and its verdict."""
    if body and body[0][1] == NO_TESTS_IN_DIFF:
        if len(body) > 1:
            problems.add(body[1][0], f"`{NO_TESTS_IN_DIFF}` stands alone under `{TR_TESTS_HEADING}`")
        return []
    if not body or body[0][1] != TR_TESTS_HEADER:
        problems.add(body[0][0] if body else 1, f"the Tests table opens with the row `{TR_TESTS_HEADER}`, or holds the single line `{NO_TESTS_IN_DIFF}`")
        return []
    if len(body) < 2 or not TR_DELIMITER.fullmatch(body[1][1]):
        problems.add(body[1][0] if len(body) > 1 else body[0][0], "the Tests header is followed by its delimiter row")
        return []
    records: list[Record] = []
    seen = 0
    for number, line in body[2:]:
        cells = table_cells(line)
        if len(cells) != 5:
            problems.add(number, f"a Tests row has 5 cells, this one has {len(cells)} (a literal pipe is written `\\|`)")
            continue
        marked, test, mutation, assertion, verdict = cells
        seen += 1
        named = TR_ROW.fullmatch(test)
        broken = False
        if marked != str(seen):
            problems.add(number, f"test rows are numbered 1..n, this one should be {seen}")
            broken = True
        if not named:
            problems.add(number, "the Test cell is `<path>:<line> <test name>`")
            broken = True
        if verdict not in TR_TESTS_VERDICTS:
            problems.add(number, f"the Verdict cell is exactly one of {', '.join(TR_TESTS_VERDICTS)}")
            broken = True
        if not mutation or not assertion:
            problems.add(number, "the Mutation and Assertion cells are not empty")
            broken = True
        if broken:
            continue
        try:
            locations = locations_of(number, named["where"])
        except ReportError as error:
            problems.add_error(error)
            continue
        ref = f"test row {len(records) + 1}"
        records.append(record("tests-reviewer", f"tr.T{len(records) + 1}", ref, verdict, Severity.FYI, f"{named['name']} ({verdict})", locations, (("Mutation", mutation), ("Assertion", assertion))))
    return records


def tests_finding_record(header: Line, found: re.Match[str], fields: list[list]) -> Record:
    """One finding: its tier, the defect after the location, and the three labels in order."""
    if [label for label, _, _ in fields] != list(TR_LABELS):
        raise ReportError(header[0], f"finding {found['number']} holds the labels {', '.join(TR_LABELS)}, once each in that order")
    for label, text, number in fields:
        if not text:
            raise ReportError(number, f"the label {label} has no text")
    _, mutation, mutation_number = next(one for one in fields if one[0] == "Mutation")
    if not mutation.startswith("none exists: ") and not TR_MUTATION_LOCATION.match(mutation):
        raise ReportError(mutation_number, "a Mutation value is `none exists: <why every candidate fails>`, or starts with the `path:lines: ` it edits")
    return record(
        "tests-reviewer", f"tr.F{found['number']}", f"#{found['number']}", found["severity"], Severity[found["severity"]],
        found["title"], locations_of(header[0], found["where"]), tuple((label, text) for label, text, _ in fields),
    )


def tests_finding_records(body: list[Line], problems: Problems) -> list[Record]:
    """One record per numbered finding block, most severe first; a broken block is recorded and skipped."""
    if body and body[0][1] == NO_DEFECTS:
        if len(body) > 1:
            problems.add(body[1][0], f"`{NO_DEFECTS}` stands alone under `{TR_FINDINGS_HEADING}`")
        return []
    records: list[Record] = []
    header: Line | None = None
    found: re.Match[str] | None = None
    fields: list[list] = []
    broken = False
    expected = 0
    last_rank: int | None = None

    def close() -> None:
        nonlocal header, found, fields, broken
        if header and found and not broken:
            try:
                records.append(tests_finding_record(header, found, fields))
            except ReportError as error:
                problems.add_error(error)
        header, found, fields, broken = None, None, [], False

    for number, line in body:
        opened = TR_FINDING.fullmatch(line)
        if opened:
            close()
            expected += 1
            if int(opened["number"]) != expected:
                problems.add(number, f"findings are numbered 1..n, this one should be {expected}")
                broken = True
            if last_rank is not None and Severity[opened["severity"]].rank < last_rank:
                problems.add(number, "findings run from the most severe to the least")
                broken = True
            last_rank = Severity[opened["severity"]].rank
            header, found, fields = (number, line), opened, []
            continue
        if not line.startswith((" ", "\t")):
            problems.add(number, "a finding header is `N. [BLOCK|HIGH|MEDIUM|LOW] path:lines: defect`, on one line")
            close()
            broken = True
            continue
        if broken:
            continue
        labelled = TR_LABEL.fullmatch(line)
        if labelled:
            if header is None:
                problems.add(number, "an indented line must follow an Evidence, Mutation or Remedy label")
                broken = True
                continue
            label, text = labelled["label"], labelled["text"] or ""
            if fields and TR_LABELS.index(label) <= TR_LABELS.index(fields[-1][0]):
                problems.add(number, f"the labels come once each, in the order {', '.join(TR_LABELS)}")
                broken = True
                continue
            fields.append([label, text, number])
        elif fields and header is not None:
            fields[-1][1] = (fields[-1][1] + " " + line.strip()).strip()
        else:
            problems.add(number, "an indented line must follow an Evidence, Mutation or Remedy label")
            broken = True
    close()
    return records


def tests_gap_records(body: list[Line], problems: Problems) -> list[Record]:
    """One GAP record per missing scenario of changed behavior."""
    if body and body[0][1] == TR_NO_GAPS:
        if len(body) > 1:
            problems.add(body[1][0], f"`{TR_NO_GAPS}` stands alone under `{TR_GAPS_HEADING}`")
        return []
    records: list[Record] = []
    for number, line in body:
        found = TR_GAP.fullmatch(line)
        if not found:
            problems.add(number, f"a gap is `- [HIGH|MEDIUM] <path>:<lines>: <input> → <outcome> (<branch|boundary>)`, or `{TR_NO_GAPS}` alone")
            continue
        try:
            locations = locations_of(number, found["where"])
        except ReportError as error:
            problems.add_error(error)
            continue
        ref = f"gap {len(records) + 1}"
        records.append(record("tests-reviewer", f"tr.G{len(records) + 1}", ref, found["severity"], Severity.GAP, found["text"], locations, (("Tier", found["severity"]),)))
    return records


def parse_tests_reviewer(text: str) -> Parsed:
    """Parse one tests-reviewer report, collecting every violation of the pass before raising."""
    problems = Problems()
    parsed = _parse_tests_reviewer(text, problems)
    problems.raise_if_any()
    return parsed


def _parse_tests_reviewer(text: str, problems: Problems) -> Parsed:
    lines = numbered_lines(text)
    empty = Parsed("tests-reviewer", "reviewed", None, None, None, ())
    if len(lines) == 1 and lines[0][1] == NO_TESTS:
        return Parsed("tests-reviewer", "no_changes", None, None, NO_TESTS, ())
    if len(lines) == 1 and QA_DIFF_UNAVAILABLE.fullmatch(lines[0][1]):
        return Parsed("tests-reviewer", "diff_unavailable", None, None, lines[0][1], ())
    if not lines or not TR_TITLE.fullmatch(lines[0][1]):
        problems.add(lines[0][0] if lines else 1, "the first line is `## Tests Review: <context>`")
        return empty
    last = lines[-1][0]
    header, sections = split_sections(lines[1:])
    if len(sections) != 4:
        problems.add(sections[4][0][0] if len(sections) > 4 else last,
                     "a report holds `### Tests`, `### Findings (most severe first)`, `### Gaps` and `### Verdict:`, in that order and nothing else")
        return empty
    sources: list[Line] = []
    suites: list[re.Match[str]] = []
    suite_lines: list[Line] = []
    reds: list[Line] = []
    for number, line in header:
        if any(pattern.fullmatch(line) for pattern in TR_DIFF):
            sources.append((number, line[len("diff: "):]))
        elif line.startswith("suite:"):
            suite_lines.append((number, line))
            if (suite := TR_SUITE.fullmatch(line)) is not None:
                suites.append(suite)
        elif line.startswith("red:"):
            reds.append((number, line))
    if len(sources) != 1:
        problems.add(sources[1][0] if len(sources) > 1 else lines[0][0], "the header holds one `diff: handed-in: <source>` line, or one `diff: derived: unstaged + staged + untracked + <base>...HEAD (base resolved: <ref>)` line")
        return empty
    if len(suites) != 1:
        problems.add(suite_lines[1][0] if len(suite_lines) > 1 else suite_lines[0][0] if suite_lines else lines[0][0],
                     "the header holds one `suite:` line: `run: <command> (exit <code>, <duration>)`, `not run: <reason>`, or `none found (searched: <manifests and patterns>)`")
        return empty
    if len(reds) > 1:
        problems.add(reds[1][0], "the header holds at most one `red:` line")
        return empty
    if reds:
        if not TR_RED.fullmatch(reds[0][1]):
            problems.add(reds[0][0], "a red line is `red: <n> test(s) failing; attributed: <path:line list>` or `red: <n> tests failing; unattributed: no stale reference found`")
            return empty
        if suites[0]["exit"] is None or int(suites[0]["exit"]) == 0:
            problems.add(reds[0][0], "a `red:` line prints only after a suite run whose exit code is not 0")
            return empty
    (tests_heading, tests_body), (findings_heading, findings_body), (gaps_heading, gaps_body), (verdict_heading, verdict_body) = sections
    for heading, expected_heading in ((tests_heading, TR_TESTS_HEADING), (findings_heading, TR_FINDINGS_HEADING), (gaps_heading, TR_GAPS_HEADING)):
        if heading[1] != expected_heading:
            problems.add(heading[0], f"expected the heading `{expected_heading}`")
            return empty
    verdict = TR_VERDICT.fullmatch(verdict_heading[1])
    if not verdict:
        problems.add(verdict_heading[0], "the verdict line is `### Verdict: SOUND` or `### Verdict: UNSOUND`; `NEEDS CLARIFICATION` is the token of the declined reply, never of a report that reviewed")
        return empty
    findings = tests_finding_records(findings_body, problems)
    gaps = tests_gap_records(gaps_body, problems)
    rows = tests_row_records(tests_body, problems)
    blocking = [one for one in findings if one.severity in BLOCKING] + [one for one in gaps if one.agent_severity == "HIGH"]
    if not problems.items and (verdict["verdict"] == "UNSOUND") != bool(blocking):
        problems.add(verdict_heading[0], "UNSOUND exactly when the report holds a BLOCK or HIGH finding, or a HIGH gap")
    if problems.items:
        return empty
    residual = "\n".join(text for _, text in verdict_body).strip() or None
    return Parsed("tests-reviewer", "reviewed", verdict["verdict"], sources[0][1], None, tuple(findings + gaps + rows), (), residual)


PARSERS = {"code-qa": parse_code_qa, "code-reviewer": parse_code_reviewer, "refactor-planner": parse_refactor_planner, "tests-reviewer": parse_tests_reviewer}


def parse_report(agent: str, text: str, expected: tuple[str, str] | None = None) -> Parsed:
    """Parse one report, optionally holding its `diff:` line to the source the caller handed in."""
    parsed = PARSERS[agent](text)
    if expected is not None:
        prefix, source = expected
        if parsed.diff_source != source:
            line = next((number for number, raw in enumerate(text.splitlines(), start=1) if raw.startswith(prefix)), 1)
            raise ReportError(line, f"the report must review the handed-in diff: expected `{prefix}{source}`")
    return parsed


if __name__ == "__main__":
    print("report_parsers is a module: run `code_review.py parse --agent <agent> <report>`", file=sys.stderr)
    raise SystemExit(2)
