"""Strict parsers for the agent reports of a pull request review.

Each parser reads one report and returns a Parsed value with one Record per
item. A report that breaks its grammar raises ReportError at the first violation.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterable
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
NO_DEFECTS = "No confirmed defects."
NO_CHANGES = "No changes to review."
NO_QUESTIONS = "- (none)"
GATING = "[GATING]"
SCALE = ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")
VERDICTS = ("PASS", "NEEDS WORK", "BLOCK")
FINDINGS_HEADING = "### Findings"
QUESTIONS_HEADING = "### Open Questions"
VERDICT_HEADING = "### Verdict"
COVERAGE_HEADING = "### Integration Coverage"
QA_LABELS = ("Failure scenario", "Evidence", "Lens", "Fix")
LENSES = ("logic", "data", "business-rule", "regression", "concurrency", "oracle", "degradation", "security")
BLOCKING = ("BLOCK", "HIGH")

DIFF = re.compile(r"diff: (handed-in|derived): .+")
FINDING = re.compile(rf"(?P<number>[1-9]\d*)\. \[(?P<severity>{'|'.join(SCALE)})\] (?P<where>{PATH}(?::{LINES})?): (?P<summary>\S.*)")
QUESTION = re.compile(rf"- (?P<gating>{re.escape(GATING)} )?(?P<where>{PATH}(?::{LINES})?|{re.escape(NO_FILE)}) - (?P<text>\S.*)")
VERDICT = re.compile(rf"{VERDICT_HEADING}: (?P<verdict>{'|'.join(VERDICTS)})")
QA_TITLE = re.compile(r"## Code QA: .+")
QA_FIX = re.compile(r"(API change|deterministic check|regression test|none) - .*")
QA_DIFF_UNAVAILABLE = re.compile(r"DIFF_UNAVAILABLE: \S.*")
QA_COVERAGE = re.compile(
    rf"- (?P<where>{PATH}:{LINE_SPECS}|{PATH}|{re.escape(OTHER_PATHS)}|{re.escape(NO_SUITE)}): "
    r"(?P<status>COVERED|PARTIAL|NOT COVERED) \((?P<detail>.+)\)[.,;:!?]*"
)

CR_TITLE = re.compile(r"## Review: .+")
CR_COVERAGE_HEADING = "### Coverage"
CR_COVERAGE_ROW = "| Check | State |"
CR_FILE_ROW = "| File | State |"
CR_DELIMITER_2 = re.compile(r"\|(\s*:?-{3,}:?\s*\|){2}")
CR_REPO_CHECK = "repo check"
CR_FILE_STATES = ("run", "run (Red Flags and G2 only)")
CR_DIFF_HANDED = re.compile(r"diff: handed-in: \S.*")
CR_DIFF_DERIVED = re.compile(r"diff: derived: unstaged \+ staged \+ untracked \+ \S+\.\.\.HEAD \(base resolved: \S+\)")
CR_LABELS = ("Section", "Tag", "Rule", "Evidence", "Trigger", "Impact", "Fix", "Gate")
CR_NIT_LABELS = ("Section", "Rule", "Evidence")
CR_SHORT_FIX = ("MEDIUM", "LOW")
TR_TITLE = re.compile(r"## Tests Review: .+")
TR_SUITE = re.compile(
    r"suite: (?:run: (?P<command>.+) \(exit (?P<exit>-?\d+), (?P<duration>.+)\)"
    r"|not run: (?P<reason>\S.*)"
    r"|none found \(searched: (?P<searched>.+)\))"
)
TR_RED = re.compile(r"red: [1-9]\d* tests? failing; (?:attributed: \S.*|unattributed: no stale reference found)")
TR_TESTS_HEADING = "### Tests"
TR_GAPS_HEADING = "### Gaps"
TR_TESTS_HEADER = "| # | Test | Mutation | Assertion | Verdict |"
NO_TESTS_IN_DIFF = "No tests in the diff."
TR_NO_GAPS = "- (no gaps)"
TR_DELIMITER = re.compile(r"\|(\s*:?-{3,}:?\s*\|){5}")
TR_ROW = re.compile(rf"(?P<where>{LOC}) (?P<name>\S.*)")
TR_TESTS_VERDICTS = ("MUTABLE", "STERILE", "SKIPPED")
TR_LABELS = ("Evidence", "Mutation", "Fix")
TR_MUTATION_LOCATION = re.compile(rf"{LOC}: ")
TR_GAP = re.compile(rf"- \[(?P<severity>HIGH|MEDIUM)\] (?P<where>{LOC}): (?P<text>\S.* \((?:branch|boundary)\))")
TAGS = ("YAGNI", "KISS", "DRY", "SOLID", "FP", "Data", "Boundaries")
SECTIONS = (
    "Red Flags", "Design & Functionality", "Data Shape", "Complexity", "Boundaries", "Scope Discipline", "Abstractions",
    "Config vs Code", "Immutability & FP", "Error Handling & Resources", "Structural Code Smells",
    "Comments & Documentation", "Consistency", "Naming clarity",
)
# The severities no gate can produce outside these sections: a BLOCK exists only in Red Flags, and a merge never
# lowers a cluster to NIT, so a NIT outside the four NIT sections has no origin.
BLOCK_SECTIONS = ("Red Flags",)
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
    """The report severities, most severe first, with the policy each one carries: `draft_required` for the three that always
    carry a draft comment, `draft_allowed` for every severity that admits one, FYI alone refusing it."""

    BLOCK = (0, "B", True, True, 0, True)
    HIGH = (1, "H", True, True, 0, True)
    MEDIUM = (2, "M", True, True, 1, True)
    LOW = (3, "L", False, True, 1, False)
    NIT = (4, "N", False, True, 1, False)
    GAP = (5, "G", False, True, 1, False)
    QUESTION = (6, "Q", False, True, 1, False)
    FYI = (7, "F", False, False, 1, False)

    def __init__(
        self, rank: int, letter: str, draft_required: bool, draft_allowed: bool, hedges_allowed: int, example_required: bool
    ) -> None:
        self.rank = rank
        self.letter = letter
        self.draft_required = draft_required
        self.draft_allowed = draft_allowed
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
    if index >= len(sections) or not (sections[index][0][1] == heading or (heading == VERDICT_HEADING and sections[index][0][1].startswith(f"{heading}:"))):
        raise ReportError(sections[index][0][0] if index < len(sections) else last, f"expected the heading `{heading}`")
    return sections[index]


def record(source: str, key: str, ref: str, agent_severity: str, severity: Severity, title: str, where: tuple[Location, ...], fields: tuple[tuple[str, str], ...] = ()) -> Record:
    return Record(key, source, ref, agent_severity, severity.name, title, where, fields, None)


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


def heading_or_none(sections: list[tuple[Line, list[Line]]], index: int, heading: str, last: int, problems: Problems) -> tuple[Line, list[Line]] | None:
    """The heading and body at that index, or the violation recorded and None."""
    try:
        return expect_heading(sections, index, heading, last)
    except ReportError as error:
        problems.add_error(error)
        return None


@dataclass(frozen=True)
class Finding:
    """One numbered finding as written: its header and its labels with their text and line."""

    number: int
    line: int
    severity: str
    where: str
    summary: str
    fields: tuple[tuple[str, str, int], ...]


@dataclass(frozen=True)
class Own:
    """What a lane adds between Findings and Open Questions: its records, its coverage lines, and whether an entry is HIGH."""

    records: tuple[Record, ...]
    coverage: tuple[Coverage, ...]
    high: bool


@dataclass(frozen=True)
class Lane:
    """The lane-specific part of the shared report: its title, labels, required labels, checks, own sections and readers."""

    agent: str
    prefix: str
    title: re.Pattern[str]
    labels: tuple[str, ...]
    required: Callable[[str], tuple[str, ...]]
    check_findings: Callable[[list[Finding], Problems], None]
    sections: tuple[str, ...]
    read_own: Callable[[list[tuple[Line, list[Line]]], Problems], Own]
    read_header: Callable[[list[Line], Problems], None]


def expected_verdict(severities: Iterable[str], own_high: bool, gating: bool) -> str:
    """BLOCK with a BLOCK finding; else NEEDS WORK with a HIGH finding, a HIGH lane entry or a [GATING] question; else PASS."""
    found = set(severities)
    if "BLOCK" in found:
        return "BLOCK"
    return "NEEDS WORK" if "HIGH" in found or own_high or gating else "PASS"


def read_findings(body: list[Line], lane: Lane, problems: Problems) -> list[Finding]:
    """The numbered findings of a Findings body; a finding that breaks a rule is recorded and left out."""
    labelled = re.compile(rf"\s+(?P<label>{'|'.join(re.escape(label) for label in lane.labels)}):(?: (?P<text>.*))?")
    after_label = f"an indented line must follow one of the labels {', '.join(lane.labels)} (a finding header is one line)"
    findings: list[Finding] = []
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
                findings.append(finished(header, found, fields))
            except ReportError as error:
                problems.add_error(error)
        header, found, fields, broken = None, None, [], False

    def finished(opened: Line, match: re.Match[str], labels: list[list]) -> Finding:
        seen = {label for label, _, _ in labels}
        missing = [label for label in lane.required(match["severity"]) if label not in seen]
        if missing:
            raise ReportError(opened[0], f"finding {match['number']} lacks {', '.join(missing)}")
        for label, text, number in labels:
            if not text:
                raise ReportError(number, f"the label {label} has no text")
        return Finding(
            int(match["number"]), opened[0], match["severity"], match["where"], match["summary"],
            tuple((label, text, number) for label, text, number in labels),
        )

    for number, line in body:
        opened = FINDING.fullmatch(line)
        if opened:
            close()
            expected += 1
            if int(opened["number"]) != expected:
                problems.add(number, f"findings are numbered 1..n, this one should be {expected}")
                broken = True
            rank = SCALE.index(opened["severity"])
            if last_rank is not None and rank < last_rank:
                problems.add(number, "findings run from the most severe to the least")
                broken = True
            last_rank = rank
            header, found, fields = (number, line), opened, []
            continue
        if not line.startswith((" ", "\t")):
            problems.add(number, f"a finding header is `N. [{'|'.join(SCALE)}] <location>: <summary>`, on one line")
            close()
            broken = True
            continue
        if broken:
            continue
        label = labelled.fullmatch(line)
        if label:
            if header is None:
                problems.add(number, after_label)
                broken = True
            elif fields and lane.labels.index(label["label"]) <= lane.labels.index(fields[-1][0]):
                problems.add(number, f"the labels come once each, in the order {', '.join(lane.labels)}")
                broken = True
            else:
                fields.append([label["label"], label["text"] or "", number])
        elif fields and header is not None:
            fields[-1][1] = (fields[-1][1] + " " + line.strip()).strip()
        else:
            problems.add(number, after_label)
            broken = True
    close()
    return findings


def read_questions(heading: Line, body: list[Line], lane: Lane, problems: Problems) -> tuple[list[Record], bool]:
    """The Open Questions records and whether one of them is [GATING]."""
    if not body:
        problems.add(heading[0], f"Open Questions holds `{NO_QUESTIONS}` or one line per question")
        return [], False
    if [line for _, line in body] == [NO_QUESTIONS]:
        return [], False
    records: list[Record] = []
    gating = False
    for index, (number, line) in enumerate(body, start=1):
        found = QUESTION.fullmatch(line)
        if not found:
            problems.add(number, f"an open question is `- [GATING] <location|{NO_FILE}> - <question, impact first> - <lookup>` ([GATING] is optional), or `{NO_QUESTIONS}` alone")
            continue
        try:
            locations = locations_of(number, found["where"])
        except ReportError as error:
            problems.add_error(error)
            continue
        gating = gating or bool(found["gating"])
        fields = (("Gating", "yes"),) if found["gating"] else ()
        records.append(Record(f"{lane.prefix}.Q{index}", lane.agent, f"Q{index}", "QUESTION", "QUESTION", found["text"], locations, fields, None))
    return records, gating


def read_notes(body: list[Line], lane: Lane, problems: Problems) -> tuple[list[Record], str | None]:
    """The `- <note>` lines under the verdict, a continuation indented by two spaces joining its note."""
    notes: list[str] = []
    for number, line in body:
        if line.startswith("- "):
            notes.append(line[2:].strip())
        elif line.startswith("  ") and notes:
            notes[-1] = f"{notes[-1]} {line.strip()}"
        else:
            problems.add(number, "a note under the verdict is `- <text>`")
    records = [
        Record(f"{lane.prefix}.N{index}", lane.agent, f"N{index}", "NOTE", "FYI", text, (), (), None)
        for index, text in enumerate(notes, start=1)
    ]
    return records, "\n".join(notes) or None


def finding_record(lane: Lane, finding: Finding) -> Record:
    return Record(
        f"{lane.prefix}.F{finding.number}", lane.agent, f"F{finding.number}", finding.severity, finding.severity, finding.summary,
        locations_of(finding.line, finding.where), tuple((label, text) for label, text, _ in finding.fields), None,
    )


def declined_reply(lines: list[Line], agent: str) -> Parsed | None:
    """The Parsed of a reply that is exactly one declining line, or None."""
    if len(lines) != 1:
        return None
    line = lines[0][1]
    if line == NO_CHANGES:
        return Parsed(agent, "no_changes", None, None, NO_CHANGES, ())
    if QA_DIFF_UNAVAILABLE.fullmatch(line):
        return Parsed(agent, "diff_unavailable", None, None, line, ())
    return None


def parse_shared(text: str, lane: Lane) -> Parsed:
    """Parse one report of the shared contract, collecting every violation of the pass before raising."""
    problems = Problems()
    parsed = _parse_shared(text, lane, problems)
    problems.raise_if_any()
    assert parsed is not None
    return parsed


def _parse_shared(text: str, lane: Lane, problems: Problems) -> Parsed | None:
    lines = numbered_lines(text)
    declined = declined_reply(lines, lane.agent)
    if declined:
        return declined
    title = f"the first line is `{lane.title.pattern.removesuffix('.+')}<context>`"
    if not lines:
        problems.add(1, title)
        return None
    if not lane.title.fullmatch(lines[0][1]):
        problems.add(lines[0][0], title)
    last = lines[-1][0]
    header, sections = split_sections(lines[1:])
    sources = [(number, line[len("diff: "):]) for number, line in header if DIFF.fullmatch(line)]
    if len(sources) != 1:
        problems.add(sources[1][0] if len(sources) > 1 else lines[0][0],
                     "the header holds one `diff: handed-in: <source>` or `diff: derived: <source>` line")
    lane.read_header(header, problems)
    findings_section = heading_or_none(sections, 0, FINDINGS_HEADING, last, problems)
    if findings_section is None:
        return None
    findings_heading, body = findings_section
    if not body:
        problems.add(findings_heading[0], f"Findings holds numbered findings or `{NO_DEFECTS}`")
        return None
    if body[0][1] == NO_DEFECTS:
        if len(body) != 1:
            problems.add(body[1][0], f"`{NO_DEFECTS}` stands alone under Findings")
            return None
        findings: list[Finding] = []
    else:
        findings = read_findings(body, lane, problems)
        lane.check_findings(findings, problems)
    lane_sections = []
    for index, heading in enumerate(lane.sections, start=1):
        found = heading_or_none(sections, index, heading, last, problems)
        if found is None:
            return None
        lane_sections.append(found)
    own = lane.read_own(lane_sections, problems)
    next_index = 1 + len(lane.sections)
    questions_section = heading_or_none(sections, next_index, QUESTIONS_HEADING, last, problems)
    if questions_section is None:
        return None
    questions, gating = read_questions(questions_section[0], questions_section[1], lane, problems)
    verdict_section = heading_or_none(sections, next_index + 1, VERDICT_HEADING, last, problems)
    if verdict_section is None:
        return None
    (verdict_number, verdict_line), verdict_body = verdict_section
    verdict = VERDICT.fullmatch(verdict_line)
    if not verdict:
        problems.add(verdict_number, "the verdict line is `### Verdict: PASS`, `### Verdict: NEEDS WORK` or `### Verdict: BLOCK`")
        return None
    if len(sections) > next_index + 2:
        problems.add(sections[next_index + 2][0][0], "nothing follows the verdict but its notes")
    notes, residual = read_notes(verdict_body, lane, problems)
    if not problems.items and verdict["verdict"] != expected_verdict((one.severity for one in findings), own.high, gating):
        problems.add(verdict_number, "the verdict is BLOCK with a BLOCK finding, NEEDS WORK with a HIGH finding, a HIGH entry or a [GATING] question, PASS otherwise")
    records = [finding_record(lane, one) for one in findings] + list(own.records) + questions + notes
    return Parsed(lane.agent, "reviewed", verdict["verdict"], sources[0][1] if len(sources) == 1 else None, None, tuple(records), own.coverage, residual)


def check_qa_findings(findings: list[Finding], problems: Problems) -> None:
    for finding in findings:
        for label, text, number in finding.fields:
            if label == "Lens":
                chosen = [token.strip() for token in re.split(r"[/,]", text) if token.strip()]
                if not chosen or any(token not in LENSES for token in chosen):
                    problems.add(number, f"Lens is one of {', '.join(LENSES)}, or several of them joined by / or ,")
            if label == "Fix" and not QA_FIX.fullmatch(text):
                problems.add(number, "Fix is `API change|deterministic check|regression test|none - <remedy>`")


def read_qa_own(sections: list[tuple[Line, list[Line]]], problems: Problems) -> Own:
    """The Integration Coverage section: one GAP or FYI record per line that is not COVERED, and every line as written."""
    heading, body = sections[0]
    if not body:
        problems.add(heading[0], "Integration Coverage holds at least one line")
        return Own((), (), False)
    entries = []
    for number, line in body:
        one = QA_COVERAGE.fullmatch(line)
        if one:
            entries.append(Coverage(number, one["where"], one["status"], one["detail"]))
    return Own(tuple(coverage_records(body, problems)), tuple(entries), False)


QA_LANE = Lane(
    agent="code-qa",
    prefix="qa",
    title=QA_TITLE,
    labels=QA_LABELS,
    required=lambda severity: QA_LABELS if severity in BLOCKING else QA_LABELS[:3],
    check_findings=check_qa_findings,
    sections=(COVERAGE_HEADING,),
    read_own=read_qa_own,
    read_header=lambda header, problems: None,
)


def parse_code_qa(text: str) -> Parsed:
    return parse_shared(text, QA_LANE)


def table_cells(line: str) -> list[str]:
    """The cells of a table row: split on unescaped pipes, `\\|` read as a literal pipe."""
    return [cell.replace("\\|", "|").strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]]


SKIPPED = re.compile(r"skipped \(\S.*\)")


def severity_allowed(section: str, severity: str) -> bool:
    """The severities a section can carry: a BLOCK only in Red Flags, a NIT only where one is born."""
    if severity == "BLOCK":
        return section in BLOCK_SECTIONS
    if severity == "NIT":
        return section in NIT_SECTIONS
    return True


def tag_allowed(section: str, tag: str) -> bool:
    """The tags a section can carry: empty, or one of its default and item tags."""
    return not tag or tag in SECTION_TAGS.get(section, ())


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


def check_cr_findings(findings: list[Finding], problems: Problems) -> None:
    """Section, Tag and Fix against the checklist, and the checklist order within one severity."""
    previous: dict[str, str] = {}
    for finding in findings:
        fields = {label: (text, number) for label, text, number in finding.fields}
        section, section_line = fields["Section"]
        if section not in SECTIONS:
            problems.add(section_line, "the section is one of the 14 checklist sections")
            continue
        if not severity_allowed(section, finding.severity):
            problems.add(finding.line, f"the severity {finding.severity} does not print under {section}")
        if "Tag" in fields:
            tag, tag_line = fields["Tag"]
            if tag not in TAGS:
                problems.add(tag_line, f"the tag is one of {', '.join(TAGS)}")
            elif not tag_allowed(section, tag):
                problems.add(tag_line, f"the tag {tag} does not belong to {section}")
        if finding.severity in CR_SHORT_FIX and "Fix" in fields:
            fix, fix_line = fields["Fix"]
            if len(fix.split()) < 3:
                problems.add(fix_line, f"the Fix of a MEDIUM or LOW finding names the replacement in at least three words, not `{fix}`")
        before = previous.get(finding.severity)
        if before is not None and SECTIONS.index(section) < SECTIONS.index(before):
            problems.add(finding.line, f"findings of one severity run in checklist order: {section} comes before {before}")
        previous[finding.severity] = section


def read_cr_header(header: list[Line], problems: Problems) -> None:
    """The diff line is `diff: handed-in: <source>` or the derived form with the base it resolved."""
    for number, line in header:
        if DIFF.fullmatch(line) and not (CR_DIFF_HANDED.fullmatch(line) or CR_DIFF_DERIVED.fullmatch(line)):
            problems.add(number, "the header holds one `diff: handed-in: <source>` line, or one `diff: derived: unstaged + staged + untracked + <base>...HEAD (base resolved: <ref>)` line")


def read_cr_own(sections: list[tuple[Line, list[Line]]], problems: Problems) -> Own:
    """The Coverage section: its two tables are checked and add no record."""
    heading, body = sections[0]
    coverage_tables(body, problems, heading[0])
    return Own((), (), False)


CR_LANE = Lane(
    agent="code-reviewer",
    prefix="cr",
    title=CR_TITLE,
    labels=CR_LABELS,
    required=lambda severity: CR_NIT_LABELS if severity == "NIT" else tuple(label for label in CR_LABELS if label != "Tag"),
    check_findings=check_cr_findings,
    sections=(CR_COVERAGE_HEADING,),
    read_own=read_cr_own,
    read_header=read_cr_header,
)


def parse_code_reviewer(text: str) -> Parsed:
    return parse_shared(text, CR_LANE)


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


def check_tests_findings(findings: list[Finding], problems: Problems) -> None:
    for finding in findings:
        for label, text, number in finding.fields:
            if label == "Mutation" and not text.startswith("none exists: ") and not TR_MUTATION_LOCATION.match(text):
                problems.add(number, "a Mutation value is `none exists: <why every candidate fails>`, or starts with the `path:lines: ` it edits")


def read_tests_header(header: list[Line], problems: Problems) -> None:
    """The suite and red lines of the header: exactly one suite line, at most one red line, a red only after a failed run."""
    suite_lines = [(number, line) for number, line in header if line.startswith("suite:")]
    suites = [(number, TR_SUITE.fullmatch(line)) for number, line in suite_lines]
    reds = [(number, line) for number, line in header if line.startswith("red:")]
    valid = [found for _, found in suites if found is not None]
    if len(suite_lines) != 1 or len(valid) != 1:
        problems.add(suite_lines[1][0] if len(suite_lines) > 1 else suite_lines[0][0] if suite_lines else 1,
                     "the header holds one `suite:` line: `run: <command> (exit <code>, <duration>)`, `not run: <reason>`, or `none found (searched: <manifests and patterns>)`")
    if len(reds) > 1:
        problems.add(reds[1][0], "the header holds at most one `red:` line")
    elif reds:
        if not TR_RED.fullmatch(reds[0][1]):
            problems.add(reds[0][0], "a red line is `red: <n> test(s) failing; attributed: <path:line list>` or `red: <n> tests failing; unattributed: no stale reference found`")
        elif len(valid) == 1 and (valid[0]["exit"] is None or int(valid[0]["exit"]) == 0):
            problems.add(reds[0][0], "a `red:` line prints only after a suite run whose exit code is not 0")


def read_tests_own(sections: list[tuple[Line, list[Line]]], problems: Problems) -> Own:
    """The Tests and Gaps sections: one GAP record per gap, then one FYI record per test row; a HIGH gap is a HIGH entry."""
    (_, tests_body), (_, gaps_body) = sections
    gaps = tests_gap_records(gaps_body, problems)
    rows = tests_row_records(tests_body, problems)
    return Own(tuple(gaps + rows), (), any(one.agent_severity == "HIGH" for one in gaps))


TR_LANE = Lane(
    agent="tests-reviewer",
    prefix="tr",
    title=TR_TITLE,
    labels=TR_LABELS,
    required=lambda severity: TR_LABELS,
    check_findings=check_tests_findings,
    sections=(TR_TESTS_HEADING, TR_GAPS_HEADING),
    read_own=read_tests_own,
    read_header=read_tests_header,
)


def parse_tests_reviewer(text: str) -> Parsed:
    return parse_shared(text, TR_LANE)


PARSERS = {"code-qa": parse_code_qa, "code-reviewer": parse_code_reviewer, "tests-reviewer": parse_tests_reviewer}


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
