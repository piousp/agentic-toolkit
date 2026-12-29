"""Cases for the published contract of the refactor cycle and the refactor planner."""

import re

from support.paths import ROOT

CYCLE = ROOT / "skills" / "coding" / "pablo-refactor"
PLANNER = ROOT / "agents" / "coding" / "refactor-planner"
RETIRED_DELIVERY = (
    "its last argument the draft path",
    "candidates: <path>; validate: ok",
    "plan: <path>; validate: ok",
    "<artifacts-dir>/refactor-candidates.md",
    "<artifacts-dir>/refactor-plan.md",
)
RETURNED_PATH = (
    "the report path alone",
    "--candidates <returned path>",
    "--plan <returned path>",
)
RETIRED_HUMAN = (
    "human-selection",
    "human partition",
    "the human point",
    "the human selection",
    "a person draws",
    "a person drew",
    "for the person to choose",
    "the person remains",
    "a person wants planned",
)


def text_of(path):
    """The text of `path`."""
    return path.read_text(encoding="utf-8")


def section(text, heading):
    """One level-2 section of `text`, from its heading to the next one, or an empty string."""
    start = text.find("\n" + heading + "\n")
    if start < 0:
        return ""
    rest = text[start + 1 + len(heading) + 1:]
    end = re.search(r"\n## ", rest)
    return rest[: end.start()] if end else rest


def table_row(text, name):
    """The row of a markdown table whose first cell names `name` in backticks, or an empty string."""
    for line in text.splitlines():
        if line.startswith("| `" + name + "` |"):
            return line
    return ""


def select_problems():
    """One line per claim about the selection the cycle's documents break, nothing when they hold."""
    found = []
    skill = text_of(CYCLE / "SKILL.md")
    body = section(skill, "## select")
    if not body:
        found.append("SKILL.md: no ## select section")
    else:
        for needle in ("decision seat", "`refactor`", "`allow`", "`deny`"):
            if needle not in body:
                found.append(f"SKILL.md: ## select does not name {needle}")
    row = table_row(skill, "select")
    if not row:
        found.append("SKILL.md: the state table carries no select row")
    else:
        if "decision seat" not in row:
            found.append("SKILL.md: the select row of the state table does not name the decision seat")
        if re.search(r"\bperson\b|\bhuman\b", row):
            found.append("SKILL.md: the select row still says a person drew the partition")
    for path in (CYCLE / "SKILL.md", CYCLE / "README.md"):
        text = text_of(path)
        for retired in RETIRED_HUMAN:
            if retired in text:
                found.append(f"{path.parent.name}/{path.name}: still names {retired!r}")
    return found


def validate_line_problems():
    """One line per claim about the validate line the cycle's documents break, nothing when they hold."""
    found = []
    for path in (CYCLE / "SKILL.md", CYCLE / "README.md"):
        text = text_of(path)
        name = f"{path.parent.name}/{path.name}"
        for retired in RETIRED_DELIVERY:
            if retired in text:
                found.append(f"{name}: still names {retired!r}")
        for needle in RETURNED_PATH:
            if needle not in text:
                found.append(f"{name}: does not name {needle}")
    return found


def atelier_problems():
    """One line per claim about the atelier stage the cycle's documents break, nothing when they hold."""
    found = []
    skill = text_of(CYCLE / "SKILL.md")
    body = section(skill, "## In the atelier")
    if not body:
        found.append("SKILL.md: no ## In the atelier section")
    else:
        for needle in (
            "once per run",
            "the commit of the last sealed step",
            "`review-start`",
            "never after a repair",
        ):
            if needle not in body:
                found.append(f"SKILL.md: ## In the atelier does not name {needle}")
    atelier = skill.find("\n## In the atelier\n")
    rejections = skill.find("\n## Rejections\n")
    if atelier > rejections:
        found.append("SKILL.md: ## In the atelier does not sit before ## Rejections")
    return found


def planner_problems():
    """One line per claim about the reason a candidate stayed out the planner documents break."""
    found = []
    for path in (PLANNER / "AGENT.md", PLANNER / "README.md"):
        text = text_of(path)
        name = f"refactor-planner/{path.name}"
        if "human-selection" in text:
            found.append(f"{name}: still carries human-selection")
        if "decision seat" not in text:
            found.append(f"{name}: does not name the decision seat that decided the selection")
        if "`deny`" not in text:
            found.append(f"{name}: does not name the `deny` label the caller records")
    return found


def test_pablo_refactor_selects_by_the_seat_and_names_no_human_step_in_its_cycle():
    """pablo-refactor selects by the seat and names no human step in its cycle"""
    found = select_problems()

    assert not found, " | ".join(found)


def test_pablo_refactor_publishes_the_validate_line_without_the_draft_path():
    """pablo-refactor publishes the validate line without the draft path"""
    found = validate_line_problems()

    assert not found, " | ".join(found)


def test_refactor_planner_retires_the_human_selection_reason():
    """refactor-planner retires the human-selection reason"""
    found = planner_problems()

    assert not found, " | ".join(found)


def test_pablo_refactor_publishes_the_one_atelier_stage_that_runs_before_the_review_and_never_after_a_repair():
    """pablo-refactor publishes the one atelier stage that runs before the review and never after a repair"""
    found = atelier_problems()

    assert not found, " | ".join(found)
