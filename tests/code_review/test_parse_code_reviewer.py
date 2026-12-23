"""Cases for `parse --agent code-reviewer` of skills/coding/pablo-code-review/scripts/code_review.py."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from code_review.helpers import (
    CODE_REVIEW,
    REPORTS,
    code_review,
    edited,
    field_of,
    output,
    parsed,
    record,
)
from support.paths import ROOT

pytestmark = pytest.mark.in_process

CR_REPORTS = REPORTS / "code-reviewer"
TR_REPORTS = REPORTS / "tests-reviewer"
AGENT_DOC = ROOT / "agents" / "coding" / "code-reviewer" / "AGENT.md"

# label, the fixture the case names and the fragment of the error message it must contain.
INVALID_REPORTS = [
    (
        "invalid-verdict.md is rejected",
        "invalid-verdict.md",
        "the verdict is BLOCK with a BLOCK finding, NEEDS WORK with a HIGH finding, a HIGH entry or a [GATING] question, PASS otherwise",
    ),
    ("invalid-missing-label.md is rejected", "invalid-missing-label.md", "finding 2 lacks Trigger"),
    (
        "invalid-coverage-missing.md is rejected",
        "invalid-coverage-missing.md",
        "the Check table holds the 14 checklist sections, in order",
    ),
    ("invalid-coverage-state.md is rejected", "invalid-coverage-state.md", "a Check state is"),
    ("invalid-file-state.md is rejected", "invalid-file-state.md", "a File state is"),
    (
        "invalid-section-tier.md is rejected",
        "invalid-section-tier.md",
        "the severity NIT does not print under Config vs Code",
    ),
    (
        "invalid-section-tag.md is rejected",
        "invalid-section-tag.md",
        "the tag FP does not belong to Complexity",
    ),
    (
        "invalid-section-order.md is rejected",
        "invalid-section-order.md",
        "findings of one severity run in checklist order",
    ),
    (
        "invalid-short-fix.md is rejected",
        "invalid-short-fix.md",
        "the Fix of a MEDIUM or LOW finding names the replacement in at least three words",
    ),
    ("invalid-derived-source.md is rejected", "invalid-derived-source.md", "the header holds one"),
    ("invalid-heading-colon.md is rejected", "invalid-heading-colon.md", "expected the heading"),
]

# label, the fixture the case names and the number of records it must parse to.
VALID_REPORTS = [
    ("valid-coverage-skipped.md parses", "valid-coverage-skipped.md", 8),
    ("valid-tab-continuation.md parses", "valid-tab-continuation.md", 8),
    ("valid-empty.md parses", "valid-empty.md", 0),
]

# label, the record, the record field and the JSON value accepted.
ACCEPTED_FIELDS = [
    (
        "a location that is a path alone parses",
        "cr.F4",
        "locations",
        '[{"end": null, "path": "src/new-util.ts", "start": null}]',
        lambda text: text.replace("[NIT] src/new-util.ts:3:", "[NIT] src/new-util.ts:"),
    ),
    (
        "a [GATING] open question carries Gating yes",
        "cr.Q1",
        "fields",
        '[["Gating", "yes"]]',
        lambda text: text.replace(
            "- (none)",
            "- [GATING] (no file) - Is the currency parameter dropped on purpose? - ask the author of src/other.ts",
        ),
    ),
    (
        "an open question without [GATING] carries no field and is a QUESTION",
        "cr.Q1",
        "severity",
        '"QUESTION"',
        lambda text: text.replace(
            "- (none)", "- src/other.ts:7 - Is the currency parameter dropped on purpose? - ask the author"
        ),
    ),
    (
        "a NIT needs only Section, Rule and Evidence",
        "cr.F4",
        "fields",
        '[["Section", "Naming clarity"], ["Rule", "Naming clarity, vague name"], '
        '["Evidence", "`const tmp = Math.round(x * 100);` at src/new-util.ts:3, read in this run"]]',
        lambda text: text,
    ),
    (
        "a BLOCK in Red Flags parses and closes with the verdict BLOCK",
        "cr.F1",
        "severity",
        '"BLOCK"',
        lambda text: text.replace("1. [HIGH] src/other.ts:7:", "1. [BLOCK] src/other.ts:7:")
        .replace("   Section: Design & Functionality\n", "   Section: Red Flags\n")
        .replace("### Verdict: NEEDS WORK", "### Verdict: BLOCK"),
    ),
    (
        "a MEDIUM with a three-word Fix parses",
        "cr.F3",
        "severity",
        '"MEDIUM"',
        lambda text: text.replace("3. [LOW]", "3. [MEDIUM]"),
    ),
]

# label, the fragment the error line must name and the edit of valid.md.
REJECTED = [
    (
        "a BLOCK outside Red Flags is rejected",
        "the severity BLOCK does not print under Design & Functionality",
        lambda text: text.replace("1. [HIGH] src/other.ts:7:", "1. [BLOCK] src/other.ts:7:").replace(
            "### Verdict: NEEDS WORK", "### Verdict: BLOCK"
        ),
    ),
    (
        "a NIT outside the four NIT sections is rejected",
        "the severity NIT does not print under Complexity",
        lambda text: text.replace("   Section: Naming clarity\n", "   Section: Complexity\n"),
    ),
    (
        "a Tag the section does not carry is rejected",
        "the tag FP does not belong to Complexity",
        lambda text: text.replace("   Tag: KISS", "   Tag: FP"),
    ),
    (
        "a Tag outside the seven principle tags is rejected",
        "the tag is one of",
        lambda text: text.replace("   Tag: KISS", "   Tag: WET"),
    ),
    (
        "an unknown Section is rejected",
        "the section is one of the 14",
        lambda text: text.replace("   Section: Naming clarity", "   Section: Naming"),
    ),
    (
        "a NIT without Rule is rejected",
        "finding 4 lacks Rule",
        lambda text: text.replace("   Rule: Naming clarity, vague name\n", ""),
    ),
    (
        "a LOW without Impact is rejected",
        "finding 3 lacks Impact",
        lambda text: text.replace("   Impact: the next reader traces two branches for one decision\n", ""),
    ),
    (
        "a HIGH without Fix is rejected",
        "finding 1 lacks Fix",
        lambda text: text.replace(
            "   Fix: keep the currency parameter on total or update the caller at src/checkout.ts:41\n", ""
        ),
    ),
    (
        "a Fix of three words is the floor and two words are rejected on a MEDIUM",
        "at least three words",
        lambda text: text.replace("3. [LOW]", "3. [MEDIUM]").replace(
            "Fix: replace the two ifs with `const rate = rates[kind] ?? 0;`", "Fix: use lookup"
        ),
    ),
    (
        "the old index table is rejected",
        "a finding header is",
        lambda text: text.replace(
            "### Findings\n",
            "### Findings\n\n| ID | Tier | Tag | Section | Location | Rule | Summary |\n"
            "|---|---|---|---|---|---|---|\n",
            1,
        ),
    ),
    (
        "the old tier name Major is rejected",
        "a finding header is",
        lambda text: text.replace("1. [HIGH]", "1. [Major]"),
    ),
    (
        "the old READY verdict with counts is rejected",
        "the verdict line is",
        lambda text: text.replace(
            "### Verdict: NEEDS WORK", "### Verdict: READY (0 blockers, 0 major, 0 minor, 0 nits, 0 questions)"
        ),
    ),
    (
        "counts after a valid verdict token are rejected",
        "the verdict line is",
        lambda text: text.replace("### Verdict: NEEDS WORK", "### Verdict: NEEDS WORK (2 HIGH)"),
    ),
    (
        "the line No findings is rejected",
        "a finding header is",
        lambda text: text.replace("1. [HIGH]", "No findings.\n1. [HIGH]", 1),
    ),
    (
        "a missing Open Questions section is rejected",
        "expected the heading `### Open Questions`",
        lambda text: text.replace("### Open Questions\n- (none)\n\n", ""),
    ),
    (
        "a [GATING] question beside a verdict PASS is rejected",
        "the verdict is BLOCK with a BLOCK finding",
        lambda text: text.replace("- (none)", "- [GATING] (no file) - Is the drop intended? - ask the author")
        .replace("2. [HIGH]", "2. [MEDIUM]")
        .replace("1. [HIGH]", "1. [MEDIUM]")
        .replace("### Verdict: NEEDS WORK", "### Verdict: PASS"),
    ),
    (
        "a trailing Data line without its bullet is rejected",
        "a note under the verdict is",
        lambda text: text.replace("- Data: package", "Data: package"),
    ),
    (
        "a copied instruction line between findings is rejected",
        "a finding header is",
        lambda text: text.replace("2. [HIGH]", "One finding per root cause.\n2. [HIGH]", 1),
    ),
    (
        "findings numbered other than 1..n are rejected",
        "numbered 1..n",
        lambda text: text.replace("2. [HIGH]", "3. [HIGH]"),
    ),
    (
        "findings out of severity order are rejected",
        "findings run from the most severe to the least",
        lambda text: text.replace("1. [HIGH]", "1. [LOW]"),
    ),
    (
        "a missing diff header line is rejected",
        "header holds one",
        lambda text: text.replace("diff: handed-in: /work/diff.patch\n", ""),
    ),
    (
        "a label with no text and no continuation line is rejected",
        "the label Impact has no text",
        lambda text: text.replace(
            "   Impact: every checkout call receives a total in the wrong currency\n", "   Impact:\n"
        ),
    ),
]

G3_PATCH = "\n".join(
    [
        "diff --git a/src/a.ts b/src/a.ts",
        "--- a/src/a.ts",
        "+++ b/src/a.ts",
        "@@ -8,3 +10,3 @@",
        " context",
        "-old",
        "+new",
    ]
)

G3_REPORT = "\n".join(
    [
        "## Review: feature/x",
        "diff: handed-in: /work/diff.patch",
        "",
        "### Findings",
        "1. [HIGH] src/a.ts:5: The map key has no value equality",
        "   Section: Data Shape",
        "   Rule: Data Shape, lookup",
        "   Evidence: `m[key]` at src/a.ts:5, read in this run",
        "   Trigger: a lookup on a copied key",
        "   Impact: the lookup silently misses",
        "   Fix: give the key value equality",
        "   Gate: none",
        "",
        "### Coverage",
        "",
        "| Check | State |",
        "|---|---|",
        "| Red Flags | run |",
        "| Design & Functionality | run |",
        "| Data Shape | run |",
        "| Complexity | run |",
        "| Boundaries | run |",
        "| Scope Discipline | run |",
        "| Abstractions | run |",
        "| Config vs Code | run |",
        "| Immutability & FP | run |",
        "| Error Handling & Resources | run |",
        "| Structural Code Smells | run |",
        "| Comments & Documentation | run |",
        "| Consistency | run |",
        "| Naming clarity | run |",
        "",
        "| File | State |",
        "|---|---|",
        "| src/a.ts | run |",
        "",
        "### Open Questions",
        "- (none)",
        "",
        "### Verdict: NEEDS WORK",
    ]
)


def ids_of(cases):
    """The case ids, each the label the bash runner printed for that case."""
    return [f"pablo-code-review parse code-reviewer: {case[0]}" for case in cases]


def variant(tmp_path, fixture, edit, name="variant.md"):
    """Write the edited copy of one report fixture and return its path."""
    path = tmp_path / name
    path.write_text(edited(fixture, edit), encoding="utf-8")
    return path


def record_json(doc, key, field):
    """One record field as sorted JSON, or `missing` when no record carries the key."""
    found = record(doc, key)
    return json.dumps(found[field], sort_keys=True) if found else "missing"


def test_one_record_per_finding_and_note(run):
    """pablo-code-review parse code-reviewer: one record per finding and note"""
    result = code_review(run, "parse", "--agent", "code-reviewer", CR_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    doc = parsed(result)
    got = doc["verdict"] + " " + ",".join(item["key"] for item in doc["records"])
    assert got == "NEEDS WORK cr.F1,cr.F2,cr.F3,cr.F4,cr.N1,cr.N2,cr.N3,cr.N4", (
        f"got {got!r}, stderr {result.err.strip()!r}"
    )


def test_severities_map_one_to_one_and_a_note_is_an_fyi(run):
    """pablo-code-review parse code-reviewer: severities map one to one, a note is an FYI"""
    result = code_review(run, "parse", "--agent", "code-reviewer", CR_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    got = ",".join(item["severity"] for item in parsed(result)["records"])
    assert got == "HIGH,HIGH,LOW,NIT,FYI,FYI,FYI,FYI", f"severities {got!r}, stderr {result.err.strip()!r}"


def test_a_pipe_in_a_summary_stays_in_the_title(run):
    """pablo-code-review parse code-reviewer: a pipe in a summary stays in the title"""
    result = code_review(run, "parse", "--agent", "code-reviewer", CR_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    got = record_json(parsed(result), "cr.F3", "title")
    assert got == '"Branch a | b can be one lookup"', f"got {got!r}, stderr {result.err.strip()!r}"


def test_the_location_forms_parse_and_a_note_has_none(run):
    """pablo-code-review parse code-reviewer: the Location forms parse and a note has none"""
    result = code_review(run, "parse", "--agent", "code-reviewer", CR_REPORTS / "valid.md")

    assert result.code == 0, str(result)
    doc = parsed(result)
    got = "".join(record_json(doc, key, "locations") + " " for key in ("cr.F1", "cr.F3", "cr.N1"))
    want = (
        '[{"end": 7, "path": "src/other.ts", "start": 7}] '
        '[{"end": 18, "path": "src/order.ts", "start": 15}] [] '
    )
    assert got == want, f"got {got!r}, want {want!r}, stderr {result.err.strip()!r}"


@pytest.mark.parametrize("label,key,field,expected,edit", ACCEPTED_FIELDS, ids=ids_of(ACCEPTED_FIELDS))
def test_a_record_field_of_an_accepted_variant_holds_the_value_it_gave(run, tmp_path, label, key, field, expected, edit):
    """pablo-code-review parse code-reviewer: an accepted variant parses and its record field holds the value it gave"""
    report = variant(tmp_path, CR_REPORTS / "valid.md", edit)
    result = code_review(run, "parse", "--agent", "code-reviewer", report)

    assert result.code == 0, str(result)
    got = record_json(parsed(result), key, field)
    assert got == expected, f"{label}: got {got!r}, want {expected!r}, stderr {result.err.strip()!r}"


@pytest.mark.parametrize("label,fixture,fragment", INVALID_REPORTS, ids=ids_of(INVALID_REPORTS))
def test_an_invalid_report_is_rejected_naming_the_rule(run, label, fixture, fragment):
    """pablo-code-review parse code-reviewer: an invalid report exits 1 with the rule named"""
    report = CR_REPORTS / fixture
    result = code_review(run, "parse", "--agent", "code-reviewer", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert fragment in out, f"{label}: output {out!r}"


def test_a_high_without_trigger_is_rejected_at_its_header_line(run):
    """pablo-code-review parse code-reviewer: a HIGH without Trigger is rejected at its header line"""
    report = CR_REPORTS / "invalid-missing-label.md"
    result = code_review(run, "parse", "--agent", "code-reviewer", report)
    out = output(result)

    assert out.startswith(f"code-review: {report}:13: finding 2 lacks Trigger"), out


@pytest.mark.parametrize("label,fixture,want", VALID_REPORTS, ids=ids_of(VALID_REPORTS))
def test_a_valid_report_parses_to_its_record_count(run, label, fixture, want):
    """pablo-code-review parse code-reviewer: a valid report parses to its record count"""
    report = CR_REPORTS / fixture
    result = code_review(run, "parse", "--agent", "code-reviewer", report)

    assert result.code == 0, str(result)
    got = len(parsed(result)["records"])
    assert got == want, f"{label}: records {got}, want {want}, output {output(result)[:200]!r}"


def test_no_changes_to_review_is_a_declined_review(run):
    """pablo-code-review parse code-reviewer: No changes to review is a declined review"""
    result = code_review(run, "parse", "--agent", "code-reviewer", CR_REPORTS / "no-changes.md")

    assert result.code == 4, str(result)
    status = parsed(result)["status"]
    assert status == "no_changes", f"status {status!r}, stderr {result.err.strip()!r}"
    assert result.err.strip() == "code-review: code-reviewer did not review: No changes to review.", str(result)


def test_parser_section_names_match_the_agents_checklist(cr_scripts):
    """pablo-code-review parse code-reviewer: parser section names match the agent's checklist"""
    import report_parsers

    lines = AGENT_DOC.read_text(encoding="utf-8").split("\n")
    checklist = lines[lines.index("## Checklist") : lines.index("## Final verification pass")]
    headings = tuple(
        re.sub(r" \(.*\)$", "", line[len("### ") :]) for line in checklist if line.startswith("### ")
    )
    differ = f"differ {headings} {report_parsers.SECTIONS}"

    assert headings == report_parsers.SECTIONS, differ
    assert len(headings) == 14, differ


def test_parser_tags_labels_and_block_and_nit_sections_match_the_prompt(cr_scripts):
    """pablo-code-review parse code-reviewer: parser tags, labels and the BLOCK and NIT sections match the prompt"""
    import report_parsers

    text = AGENT_DOC.read_text(encoding="utf-8")
    tags = re.search(
        r"principle\s+tag\s+in\s+its\s+`Tag`\s+label\s+when\s+its\s+section\s+or\s+item\s+has\s+one:\s+(.+?)\.",
        text,
        re.S,
    )
    tags = tuple(re.findall(r"`([A-Za-z]+)`", tags.group(1))) if tags else ()
    formatted = text[text.index("\n## Output format") : text.index("\n## Hard limits")]
    template = formatted[formatted.index("```") : formatted.index("```", formatted.index("```") + 3)]
    ordered = tuple(
        re.findall(r"^   ([A-Z][a-z]+):", template[template.index("1. [") : template.index("2. [")], re.M)
    )
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in text[
            text.index("| Section | Default") : text.index("\n\n", text.index("| Section | Default"))
        ].split("\n")[2:]
    ]
    blocks = tuple(row[0] for row in rows if "BLOCK" in tuple(word.strip() for word in row[2].split(",")))
    nits = tuple(row[0] for row in rows if "NIT" in tuple(word.strip() for word in row[2].split(",")))
    differ = (
        f"differ tags {tags} labels {ordered} blocks {blocks} nits {nits} against "
        f"{report_parsers.TAGS} {report_parsers.CR_LABELS} {report_parsers.BLOCK_SECTIONS} {report_parsers.NIT_SECTIONS}"
    )

    assert tags == report_parsers.TAGS, differ
    assert ordered == report_parsers.CR_LABELS, differ
    assert blocks == report_parsers.BLOCK_SECTIONS, differ
    assert nits == tuple(name for name in report_parsers.NIT_SECTIONS if name != "Naming clarity"), differ
    assert tuple(row[0] for row in rows) == report_parsers.SECTIONS, differ


def test_the_default_tag_of_each_section_is_one_the_parser_allows_for_it(cr_scripts):
    """pablo-code-review parse code-reviewer: the default tag of each section is one the parser allows for it"""
    import report_parsers

    text = AGENT_DOC.read_text(encoding="utf-8")
    tags_by_section = {}
    for line in text[text.index("## Checklist") : text.index("## Final verification pass")].split("\n"):
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 5 and cells[0] in report_parsers.SECTIONS:
            tags_by_section[cells[0]] = cells[3]
    default_tag = {name: (tag if tag != "none" else None) for name, tag in tags_by_section.items()}
    wrong = [name for name, tag in default_tag.items() if tag and tag not in report_parsers.SECTION_TAGS[name]]

    assert not wrong, f"differ {wrong} {len(default_tag)}"
    assert len(default_tag) == 14, f"differ {wrong} {len(default_tag)}"


def test_a_citation_outside_every_hunk_is_warned_about_g3(cr_scripts):
    """pablo-code-review collect: a citation outside every hunk is warned about (G3)"""
    import report_parsers

    spec = importlib.util.spec_from_file_location("code_review_script", CODE_REVIEW)
    script = importlib.util.module_from_spec(spec)
    sys.modules["code_review_script"] = script
    spec.loader.exec_module(script)
    document = report_parsers.parse_report("code-reviewer", G3_REPORT)
    ranges = script.changed_lines(G3_PATCH)
    warnings = [warning.split("/w/")[1] for warning in script.outside_the_diff(Path("/w"), G3_PATCH, document)]
    got = f"{ranges} {warnings}"

    assert "'src/a.ts': [(10, 12)]" in got, f"got {got!r}"
    assert "cr.F1 cites src/a.ts:5, outside every hunk of the diff (G3)" in got, f"got {got!r}"


@pytest.mark.parametrize("label,fragment,edit", REJECTED, ids=ids_of(REJECTED))
def test_a_report_that_breaks_a_rule_is_rejected_with_the_rule_named(run, tmp_path, label, fragment, edit):
    """pablo-code-review parse code-reviewer: a report that breaks a rule exits 1 with the rule named"""
    report = variant(tmp_path, CR_REPORTS / "valid.md", edit)
    result = code_review(run, "parse", "--agent", "code-reviewer", report)
    out = output(result)

    assert result.code == 1, str(result)
    assert re.fullmatch(
        rf"code-review: {re.escape(str(report))}:[0-9].*: .*{re.escape(fragment)}.*", out, re.DOTALL
    ), f"{label}: output {out!r}"


def test_diff_unavailable_is_a_declined_review(run, tmp_path):
    """pablo-code-review parse code-reviewer: DIFF_UNAVAILABLE is a declined review"""
    report = tmp_path / "unavailable.md"
    report.write_text("DIFF_UNAVAILABLE: git diff exited 128\n", encoding="utf-8")
    result = code_review(run, "parse", "--agent", "code-reviewer", report)

    assert result.code == 4, str(result)
    status = parsed(result)["status"]
    assert status == "diff_unavailable", f"status {status!r}, stderr {result.err.strip()!r}"
    assert result.err.strip() == (
        "code-review: code-reviewer did not review: DIFF_UNAVAILABLE: git diff exited 128"
    ), str(result)


def test_a_label_with_its_text_on_the_next_lines_joins_them(run, tmp_path):
    """pablo-code-review parse code-reviewer: a label with its text on the next lines joins them"""
    report = variant(
        tmp_path,
        CR_REPORTS / "valid.md",
        lambda text: text.replace(
            "   Evidence: `export function total(items)` at src/other.ts:7,",
            "   Evidence:\n     `export function total(items)`\n     at src/other.ts:7,",
        ),
    )
    result = code_review(run, "parse", "--agent", "code-reviewer", report)
    want = "`export function total(items)` at src/other.ts:7, read in this run"

    assert result.code == 0, str(result)
    got = field_of(parsed(result), "cr.F1", "Evidence")
    assert got == want, f"got {got!r}, want {want!r}, stderr {result.err.strip()!r}"


def test_the_removed_refactor_planner_agent_is_not_a_choice_of_agent(run):
    """pablo-code-review parse refactor-planner: the agent is not a choice of --agent"""
    result = code_review(run, "parse", "--agent", "refactor-planner", TR_REPORTS / "valid.md")
    out = output(result)

    assert result.code == 2, str(result)
    assert "argument --agent: invalid choice: 'refactor-planner'" in out, out
