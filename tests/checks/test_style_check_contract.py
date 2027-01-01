"""Cases for the pablo-coding-style evidence contract and the style check command."""

from support.agent_docs import section
from support.paths import ROOT

CHECKS = ROOT / "skills" / "coding" / "pablo-coding-style" / "references" / "checks.md"
EVIDENCE_HEADING = "## Evidence contract"
SCHEMA = "agentic-checks/evidence/v1"
TOOL_ID = "style.rules"
TOP_LEVEL_KEYS = ("schema", "tool", "base", "files", "findings")
FINDING_KEYS = ("id", "rule", "class", "path", "line", "value", "threshold", "detail")
CLOSED_TOP_LEVEL = "closed key set of exactly five top-level keys"
CLOSED_FINDING = "closed key set of exactly eight keys"


def contract():
    """Return the text of checks.md, or an empty string when the file is absent."""
    return CHECKS.read_text(encoding="utf-8") if CHECKS.is_file() else ""


def part(heading):
    """Return the section of the contract at `heading`, or an empty string when it is absent."""
    try:
        return section(contract(), heading)
    except ValueError:
        return ""


def flat(value):
    """Return the text with its whitespace collapsed to one line."""
    return " ".join(value.split())


def contract_problems(block):
    """One line per clause the evidence contract section carries missing."""
    text = flat(block)
    needles = (
        SCHEMA,
        *("`" + key + "`" for key in TOP_LEVEL_KEYS),
        CLOSED_TOP_LEVEL,
        "`" + TOOL_ID + "`",
        *("`" + key + "`" for key in FINDING_KEYS),
        CLOSED_FINDING,
    )
    return [
        "the evidence contract section does not carry " + repr(needle)
        for needle in needles
        if needle not in text
    ]


def test_the_evidence_contract_publishes_the_schema_the_closed_key_sets_and_the_tool_id():
    """checks contract T511: the evidence contract publishes the schema, the closed key sets and the tool id"""
    block = part(EVIDENCE_HEADING)
    problems = contract_problems(block)
    assert not problems, "\n".join("T511: " + problem for problem in problems)

    mutants = (
        ("the schema string changed", block.replace(SCHEMA, "agentic-checks/evidence/v2")),
        ("the findings key dropped", block.replace("`findings`", "")),
        ("the closed key set sentence weakened", block.replace("closed key set", "key set")),
        ("the tool id changed", block.replace(TOOL_ID, "style.check")),
        ("the detail key dropped", block.replace("`detail`", "")),
    )
    for label, mutated in mutants:
        assert mutated != block, "T511: the mutant " + label + " changes nothing"
        assert contract_problems(mutated), "T511: the check stays green with " + label
