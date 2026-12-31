"""Cases for the pablo-ac-definition skill."""

import re
import sys

from support.agent_docs import section
from support.cli import script
from support.paths import ROOT

SKILL = ROOT / "skills" / "general" / "pablo-ac-definition" / "SKILL.md"
CHECK_REPO = ROOT / "scripts" / "check_repo.py"
OPTION_ROW = re.compile(r"^- 🔹 \*\*Option [A-Z]:")
QUESTION_HEADING = re.compile(r"^#### ❓ Q(\d+):", re.MULTILINE)
RECOMMENDATION_ROW = "- ✅ **Recommendation:**"
FACT_ROW = "- 💡 **Fact:**"
FRONTIER_CLOSE = "🧭 Frontier: empty"
ENTRY_FORMS = ("issue", "ticket from any tracker", "URL", "pasted text", "a note")
DESCRIPTION_NEEDLES = ("definition of done", "numbered", "interview", "ticket", "tracker")
OUT_OF_SCOPE_NAMES = ("goal", "`areaScope`", "`forbiddenPaths`", "`check`", "`atelier-goal`")


def text():
    """Return the published skill text, read inside the case that asks for it."""
    return SKILL.read_text(encoding="utf-8")


def flat(value):
    """Return the text with its whitespace collapsed to one line."""
    return " ".join(value.split())


def part(value, heading):
    """Return the section at `heading`, or an empty string when the heading is absent."""
    try:
        return section(value, heading)
    except ValueError:
        return ""


def without_line(value, needle):
    """Return the text with every line carrying `needle` removed, newline-terminated."""
    return "".join(line for line in value.splitlines(keepends=True) if needle not in line)


def swap(value, needle, replacement):
    """Return the text with `needle` replaced, any whitespace run standing between its words."""
    pattern = r"\s+".join(re.escape(word) for word in needle.split())
    return re.sub(pattern, lambda _: replacement, value)


def example_of(block):
    """Return the first Markdown fence of `block`, or an empty string when it has none."""
    match = re.search(r"```markdown\n(.*?)```", block, re.DOTALL)
    return match.group(1) if match else ""


def round_problems(value):
    """One line per way the round format loses the numbered round rows."""
    block = part(value, "## Round format")
    example = example_of(block)
    problems = []
    starts = [match.start() for match in QUESTION_HEADING.finditer(example)]
    if not starts:
        problems.append("the round example carries no numbered question")
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(example)
        lines = example[start:end].splitlines()
        label = lines[0]
        if not any(OPTION_ROW.match(line) for line in lines):
            problems.append(label + " carries no Option row")
        recommendations = sum(1 for line in lines if line.startswith(RECOMMENDATION_ROW))
        if recommendations != 1:
            problems.append(
                label + f" carries {recommendations} Recommendation rows, expected 1"
            )
    if not any(FACT_ROW in line for line in example.splitlines()):
        problems.append("the round example carries no Fact row")
    if "recommendation in bold" not in flat(block):
        problems.append("the round format does not state the recommendation in bold")
    return problems


def gate_problems(value):
    """One line per way the exit criteria lose the empty frontier or the confirmation gate."""
    closed = flat(part(value, "## Exit criteria"))
    problems = [
        "the exit criteria do not carry " + repr(needle)
        for needle in (
            "`" + FRONTIER_CLOSE + "`",
            "explicit user confirmation",
            "[NEVER] write the criteria document before confirmation",
        )
        if needle not in closed
    ]
    if FRONTIER_CLOSE not in flat(part(value, "## Round format")):
        problems.append("the round format does not close the last round on the frontier line")
    return problems


def entry_problems(value):
    """One line per entry form or precedence rule the entry conditions drop."""
    block = flat(part(value, "## Entry conditions"))
    needles = ENTRY_FORMS + (
        "takes precedence",
        "report its path and stop",
        "in the same turn",
        "criteria.md",
    )
    return [
        "the entry conditions do not carry " + repr(needle)
        for needle in needles
        if needle not in block
    ]


def lookup_problems(value):
    """One line per fact lookup rule the subagent section drops."""
    block = flat(part(value, "## Fact lookups via subagent"))
    return [
        "the fact lookup section does not carry " + repr(needle)
        for needle in ("`scout`", "`web-scout`", "asked of the user")
        if needle not in block
    ]


def criteria_problems(value):
    """One line per rule the criteria document section or the tracker refusal drops."""
    block = part(value, "## The criteria document")
    problems = []
    if "`<session-dir>/criteria.md`" not in flat(block):
        problems.append("the criteria document section does not name `<session-dir>/criteria.md`")
    if not any(line.startswith("- [ ] ") for line in example_of(block).splitlines()):
        problems.append("the criteria document template carries no unchecked criterion row")
    scope = flat(part(value, "## Out of scope"))
    problems += [
        "the out of scope section does not carry " + repr(needle)
        for needle in ("runs no `gh` call", "makes no tracker call")
        if needle not in scope
    ]
    return problems


def scope_problems(value):
    """One line per out of scope name the section drops."""
    scope = flat(part(value, "## Out of scope"))
    return [
        "the out of scope section does not carry " + repr(name)
        for name in OUT_OF_SCOPE_NAMES
        if name not in scope
    ]


def frontmatter_problems(value):
    """One line per frontmatter field or routing needle the skill loses."""
    fields, error = script(CHECK_REPO).parse_frontmatter(value)
    if error:
        return ["the frontmatter does not parse: " + error]
    problems = []
    if fields.get("name") != SKILL.parent.name:
        problems.append(
            f"the name is {fields.get('name')!r}, expected {SKILL.parent.name!r}"
        )
    description = fields.get("description", "")
    problems += [
        "the description does not carry " + repr(needle)
        for needle in DESCRIPTION_NEEDLES + ("`skill:find-pi-session`",)
        if needle not in description
    ]
    summary = fields.get("summary", "")
    if not summary:
        problems.append("the frontmatter carries no summary")
    elif len(summary) > 100:
        problems.append(f"the summary overflows the index row ({len(summary)} chars)")
    return problems


def test_the_round_format_carries_the_option_recommendation_and_fact_rows():
    """pablo-ac-definition T461: the round format carries the numbered question, its Option rows, the bold Recommendation row and the Fact row"""
    value = text()
    problems = round_problems(value)
    assert not problems, "\n".join("T461: " + problem for problem in problems)

    mutants = (
        ("the Recommendation row dropped", without_line(value, RECOMMENDATION_ROW)),
        ("the Fact row dropped", without_line(value, FACT_ROW)),
        ("the Option rows dropped", without_line(value, "- 🔹 **Option")),
        ("the bold recommendation rule reworded", swap(value, "recommendation in bold", "recommendation first")),
    )
    for label, mutated in mutants:
        assert mutated != value, "T461: the mutant " + label + " changes nothing"
        assert round_problems(mutated), "T461: the check stays green with " + label


def test_the_round_closes_on_an_empty_frontier_and_waits_for_confirmation():
    """pablo-ac-definition T462: the round closes on an empty frontier and waits for explicit user confirmation before the criteria document is written"""
    value = text()
    problems = gate_problems(value)
    assert not problems, "\n".join("T462: " + problem for problem in problems)

    mutants = (
        ("the frontier close line loses its prefix", swap(value, FRONTIER_CLOSE, "Frontier: empty")),
        (
            "the confirmation gate opens",
            value.replace(
                "[NEVER] write the criteria document before confirmation",
                "Write the criteria document once the round looks settled",
            ),
        ),
        (
            "the explicit confirmation reworded",
            swap(value, "explicit user confirmation", "the user's reply"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != value, "T462: the mutant " + label + " changes nothing"
        assert gate_problems(mutated), "T462: the check stays green with " + label


def test_the_entry_conditions_publish_the_ticket_text_and_the_precedence():
    """pablo-ac-definition T463: the entry conditions publish the ticket text, the precedence of an existing criteria document and the announcement in the same turn"""
    value = text()
    problems = entry_problems(value)
    assert not problems, "\n".join("T463: " + problem for problem in problems)

    mutants = (
        ("the tracker-agnostic ticket form dropped", without_line(value, "ticket from any tracker")),
        ("the precedence rule weakened", swap(value, "takes precedence", "yields")),
        ("the stop on an existing document dropped", swap(value, "report its path and stop", "start a new interview")),
        ("the announcement turn moved", swap(value, "in the same turn", "before the rounds")),
    )
    for label, mutated in mutants:
        assert mutated != value, "T463: the mutant " + label + " changes nothing"
        assert entry_problems(mutated), "T463: the check stays green with " + label


def test_a_fact_an_environment_lookup_settles_goes_to_a_scout_and_never_to_the_user():
    """pablo-ac-definition T464: an environment fact goes to a scout and is never asked of the user"""
    value = text()
    problems = lookup_problems(value)
    assert not problems, "\n".join("T464: " + problem for problem in problems)

    mutants = (
        ("the web scout dropped", without_line(value, "`web-scout`")),
        ("the scout dropped", without_line(value, "`scout`")),
        ("the refusal to ask the user weakened", swap(value, "asked of the user", "put to the user")),
    )
    for label, mutated in mutants:
        assert mutated != value, "T464: the mutant " + label + " changes nothing"
        assert lookup_problems(mutated), "T464: the check stays green with " + label


def test_the_criteria_are_plain_text_rows_at_the_session_criteria_document():
    """pablo-ac-definition T465: the criteria are plain text rows at the session criteria document and the skill makes no tracker call"""
    value = text()
    problems = criteria_problems(value)
    assert not problems, "\n".join("T465: " + problem for problem in problems)

    mutants = (
        ("the criteria path moved", swap(value, "<session-dir>/criteria.md", "<session-dir>/notes.md")),
        ("the unchecked criterion row dropped", without_line(value, "- [ ] ")),
        ("the gh refusal dropped", swap(value, "runs no `gh` call", "runs a `gh` call when asked")),
        ("the tracker refusal dropped", swap(value, "makes no tracker call", "makes a tracker call")),
    )
    for label, mutated in mutants:
        assert mutated != value, "T465: the mutant " + label + " changes nothing"
        assert criteria_problems(mutated), "T465: the check stays green with " + label


def test_the_out_of_scope_list_keeps_the_goal_and_the_atelier_block_out():
    """pablo-ac-definition T466: the out of scope list keeps the goal, the atelier vocabulary and the closed-check block out"""
    value = text()
    problems = scope_problems(value)
    assert not problems, "\n".join("T466: " + problem for problem in problems)

    mutants = (
        ("the forbidden paths dropped", without_line(value, "`forbiddenPaths`")),
        ("the atelier goal block dropped", without_line(value, "`atelier-goal`")),
        ("the area scope dropped", without_line(value, "`areaScope`")),
    )
    for label, mutated in mutants:
        assert mutated != value, "T466: the mutant " + label + " changes nothing"
        assert scope_problems(mutated), "T466: the check stays green with " + label


def test_the_frontmatter_routes_on_the_definition_of_done_and_declares_the_dependency():
    """pablo-ac-definition T467: the frontmatter routes on the definition of done, the numbered-round interview and the declared session dependency"""
    value = text()
    problems = frontmatter_problems(value)
    assert not problems, "\n".join("T467: " + problem for problem in problems)

    mutants = (
        ("the definition of done dropped", swap(value, "definition of done", "the work ahead")),
        (
            "the declared dependency dropped",
            swap(value, "`skill:find-pi-session`", "the session script"),
        ),
        ("the numbered-round interview dropped", swap(value, "numbered-round interview", "round-based meeting")),
        (
            "the summary overflows the index row",
            value.replace("summary: ", "summary: " + "long " * 24, 1),
        ),
    )
    for label, mutated in mutants:
        assert mutated != value, "T467: the mutant " + label + " changes nothing"
        assert frontmatter_problems(mutated), "T467: the check stays green with " + label


def test_the_repository_check_accepts_the_published_skill(run):
    """pablo-ac-definition T468: the repository check accepts the published skill"""
    result = run([sys.executable, "scripts/check_repo.py"])

    assert result.code == 0, f"T468: check_repo exited {result.code}\n{result}"
    assert "check_repo: ok (" in result.out, f"T468: check_repo reported no ok line\n{result}"
