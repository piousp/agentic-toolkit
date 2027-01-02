"""Cases for the rule classes, the class-C review questions and the second opinion."""

import ast
import re

from support.agent_docs import section
from support.cli import script
from support.paths import ROOT

SKILL = ROOT / "skills" / "coding" / "pablo-coding-style" / "SKILL.md"
CHECKS = ROOT / "skills" / "coding" / "pablo-coding-style" / "references" / "checks.md"
STYLE_CHECK = ROOT / "skills" / "coding" / "pablo-coding-style" / "scripts" / "style_check.py"
CHECK_REPO = ROOT / "scripts" / "check_repo.py"
MARKER = re.compile(r"\[(ALWAYS|NEVER|WHEN)\]")
RULE_NAMES = script(CHECK_REPO).CATEGORY_RE
RULE_CLASS = script(STYLE_CHECK).RuleClass
CLASSES = tuple(member.value for member in RULE_CLASS)
COLUMNS = ("line", "marker", "rule", "class", "check")
LIMIT_PREFIX = "; limit: "
NONE_CHECK = "none"
CLASS_A = RULE_CLASS.A.value
CLASS_B = RULE_CLASS.B.value
CLASS_C = RULE_CLASS.C.value
RULES_HEADING = "## Rules"
RULE_CLASSES_HEADING = "## Rule classes"
QUESTIONS_HEADING = "## Class C review questions"
SECOND_OPINION_HEADING = "## Second opinion"
PINNED_CLASSES = (("26", CLASS_A), ("27", CLASS_A), ("12", CLASS_B))
SUMMARY = "The rules behind the code: YAGNI, KISS, DRY, SOLID, and small surgical edits."
CLASS_CLAIM_NEEDLE = "Every marked bullet of `SKILL.md` is one of the three classes"
THRESHOLD_NEEDLE = (
    "takes a label only at the threshold `skill:decision-delegate` sets for the question,"
    " above 0.5"
)
CLASS_NEEDLES = (
    "`A`: a deterministic blocking check",
    "`B`: a deterministic proxy with a declared limit",
    "`C`: a judgment answered with an explicit review question",
    "the evidence it requires",
    "never a bare gate",
    CLASS_CLAIM_NEEDLE,
)
SECOND_OPINION_NEEDLES = (
    "skill:decision-delegate",
    "probability",
    "above 0.5",
    "abstention",
    "never overturns a measured class-A finding",
    THRESHOLD_NEEDLE,
)
FORBIDDEN_TOKENS = ("openai", "anthropic", "claude", "gemini", "mistral", "gpt-4", "qwen")


def part(text: str, heading: str) -> str:
    """Return the section of `text` at `heading`, or an empty string when it is absent."""
    try:
        return section(text, heading)
    except ValueError:
        return ""


def flat(value: str) -> str:
    """Return `value` with every run of whitespace collapsed to one space."""
    return " ".join(value.split())


def row_cells(line: str) -> list[str]:
    """Return the stripped cells of one markdown table row, or no cell for any other line."""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return []
    return [cell.strip() for cell in stripped.strip("|").split("|")]


def table_rows(section_text: str) -> list[tuple[str, ...]]:
    """Return the data rows of the first markdown table of `section_text`, header and separator excluded."""
    block: list[tuple[str, ...]] = []
    for line in section_text.splitlines():
        cells = row_cells(line)
        if cells:
            block.append(tuple(cells))
        elif block:
            break
    return block[2:]


def marked_bullets(skill: str) -> list[tuple[int, tuple[str, ...]]]:
    """Return the line number and every marker occurrence of each marked bullet, in source order."""
    return [
        (number, tuple(MARKER.findall(line)))
        for number, line in enumerate(skill.splitlines(), start=1)
        if line.startswith("- ") and MARKER.search(line)
    ]


def published_rules(checks: str) -> dict[str, str]:
    """Return each rule name published under `## Rules` to its published class."""
    published: dict[str, str] = {}
    for row in table_rows(part(checks, RULES_HEADING)):
        if len(row) >= 2:
            published[row[0].strip("`")] = row[1].strip("`")
    return published


def class_c_questions(checks: str) -> dict[str, tuple[str, str]]:
    """Return each class-C rule name to its review question and the evidence it requires."""
    questions: dict[str, tuple[str, str]] = {}
    for row in table_rows(part(checks, QUESTIONS_HEADING)):
        if len(row) == 3:
            questions[row[0].strip("`")] = (row[1], row[2])
    return questions


def check_cell_problems(
    declared: str, check: str, published: dict[str, str], line: str
) -> tuple[list[str], tuple[str, ...]]:
    """Return the problems of one `check` cell and the rule names it publishes."""
    problems: list[str] = []
    head, separator, limit = check.partition(LIMIT_PREFIX)
    if declared == CLASS_B and not (separator and limit.strip()):
        problems.append("the class-B row of SKILL.md:" + line + " states no declared limit")
    if declared != CLASS_B and separator:
        problems.append("the row of SKILL.md:" + line + " carries a limit outside class B")
    names = [name.strip().strip("`") for name in head.split(",")]
    if names == [NONE_CHECK]:
        if declared != CLASS_C:
            problems.append("the row of SKILL.md:" + line + " names no rule outside class C")
        return problems, ()
    for name in names:
        if name not in published:
            problems.append(
                "the check cell of SKILL.md:" + line + " names the unpublished rule " + repr(name)
            )
        elif published[name] != declared:
            problems.append(
                "the rule "
                + name
                + " is published as class "
                + published[name]
                + ", not "
                + repr(declared)
                + " as the row of SKILL.md:"
                + line
                + " declares"
            )
    return problems, tuple(names)


def table_row_problems(
    rows: list[tuple[str, ...]],
    markers_by_line: dict[str, tuple[str, ...]],
    published: dict[str, str],
) -> tuple[list[str], dict[str, tuple[str, str, tuple[str, ...]]]]:
    """Return the problems of the classification rows and the rule, class and rules of each line."""
    problems: list[str] = []
    classified: dict[str, tuple[str, str, tuple[str, ...]]] = {}
    seen_rules: set[str] = set()
    for row in rows:
        if len(row) != len(COLUMNS):
            problems.append("the row " + repr(row) + " carries " + str(len(row)) + " cells")
            continue
        line, marker_cell, rule, declared, check = row
        if line in classified:
            problems.append("the row of SKILL.md:" + line + " repeats a classified line")
        if rule in seen_rules:
            problems.append("the rule name " + rule + " repeats another row")
        seen_rules.add(rule)
        if not RULE_NAMES.match(rule):
            problems.append("the rule name " + repr(rule) + " is not short kebab-case")
        if declared not in CLASSES:
            problems.append(
                "the row of SKILL.md:"
                + line
                + " names the class "
                + repr(declared)
                + " outside "
                + repr(CLASSES)
            )
        expected = " ".join("[" + token + "]" for token in markers_by_line.get(line, ()))
        if marker_cell != expected:
            problems.append(
                "the marker cell of SKILL.md:"
                + line
                + " reads "
                + repr(marker_cell)
                + " instead of "
                + repr(expected)
            )
        cell_problems, named = check_cell_problems(declared, check, published, line)
        problems += cell_problems
        classified[line] = (rule, declared, named)
    return problems, classified


def binding_problems(
    markers_by_line: dict[str, tuple[str, ...]],
    classified: dict[str, tuple[str, str, tuple[str, ...]]],
    published: dict[str, str],
) -> list[str]:
    """Return one problem line per unbound marked bullet, unmarked row and unused published rule."""
    problems = [
        "the marked bullet of SKILL.md:" + str(line) + " has no row"
        for line in sorted(set(markers_by_line) - set(classified))
    ]
    problems += [
        "the row names SKILL.md:" + line + ", a line carrying no marker"
        for line in sorted(set(classified) - set(markers_by_line))
    ]
    named = {name for _, _, names in classified.values() for name in names}
    problems += [
        "the published rule " + name + " appears in no check cell"
        for name in sorted(set(published) - named)
    ]
    return problems


def pinned_problems(classified: dict[str, tuple[str, str, tuple[str, ...]]]) -> list[str]:
    """Return one problem line per pinned line of SKILL.md whose row is absent or misclassified."""
    problems: list[str] = []
    for line, declared in PINNED_CLASSES:
        found = classified.get(line)
        if found is None:
            problems.append("the pinned line SKILL.md:" + line + " has no row")
        elif found[1] != declared:
            problems.append(
                "the pinned line SKILL.md:"
                + line
                + " declares class "
                + repr(found[1])
                + " instead of "
                + repr(declared)
            )
        elif declared == CLASS_A and not found[2]:
            problems.append("the pinned class-A line SKILL.md:" + line + " names no published rule")
    return problems


def definition_problems(checks: str) -> list[str]:
    """Return one problem line per class definition needle the rule classes section misses."""
    block = flat(part(checks, RULE_CLASSES_HEADING))
    return [
        "the rule classes section does not carry " + repr(needle)
        for needle in CLASS_NEEDLES
        if needle not in block
    ]


def question_problems(
    checks: str, classified: dict[str, tuple[str, str, tuple[str, ...]]]
) -> list[str]:
    """Return one problem line per defect of the class-C review question rows."""
    class_c = {rule for rule, declared, _ in classified.values() if declared == CLASS_C}
    questions = class_c_questions(checks)
    problems = [
        "the class-C rule " + rule + " has no review question row"
        for rule in sorted(class_c - set(questions))
    ]
    problems += [
        "the review question row of " + rule + " names no class-C rule"
        for rule in sorted(set(questions) - class_c)
    ]
    counts: dict[str, int] = {}
    for row in table_rows(part(checks, QUESTIONS_HEADING)):
        if row:
            counts[row[0].strip("`")] = counts.get(row[0].strip("`"), 0) + 1
    for rule in sorted(counts):
        if counts[rule] != 1:
            problems.append("the review question rows of " + rule + " number " + str(counts[rule]))
    for rule in sorted(questions):
        question, evidence = questions[rule]
        if not question.endswith("?"):
            problems.append("the review question of " + rule + " does not ask a question")
        if not evidence:
            problems.append("the review question row of " + rule + " requires no evidence")
    return problems


def second_opinion_problems(checks: str) -> list[str]:
    """Return one problem line per needle the second opinion section misses."""
    block = flat(part(checks, SECOND_OPINION_HEADING))
    return [
        "the second opinion section does not carry " + repr(needle)
        for needle in SECOND_OPINION_NEEDLES
        if needle not in block
    ]


def forbidden_token_problems(checks: str) -> list[str]:
    """Return one problem line per provider or model token the document names."""
    folded = checks.lower()
    return [
        "the document names the provider or model token " + repr(token)
        for token in FORBIDDEN_TOKENS
        if token.lower() in folded
    ]


def frontmatter_problems(skill: str) -> list[str]:
    """Return one problem line per defect of the SKILL.md description and summary."""
    fields, error = script(CHECK_REPO).parse_frontmatter(skill)
    if error:
        return ["the SKILL.md frontmatter does not parse: " + error]
    problems = []
    if "skill:decision-delegate" not in fields.get("description", ""):
        problems.append("the SKILL.md description states no skill:decision-delegate dependency")
    if fields.get("summary") != SUMMARY:
        problems.append("the SKILL.md summary reads " + repr(fields.get("summary")))
    return problems


def rule_class_problems(skill: str, checks: str) -> list[str]:
    """Return one problem line per defect of the rule classes contract of the two documents."""
    markers_by_line = {str(number): tokens for number, tokens in marked_bullets(skill)}
    published = published_rules(checks)
    problems, classified = table_row_problems(
        table_rows(part(checks, RULE_CLASSES_HEADING)), markers_by_line, published
    )
    problems += binding_problems(markers_by_line, classified, published)
    problems += pinned_problems(classified)
    problems += definition_problems(checks)
    problems += question_problems(checks, classified)
    problems += second_opinion_problems(checks)
    problems += forbidden_token_problems(checks)
    problems += frontmatter_problems(skill)
    return problems


def row_with(text: str, first_cell: str) -> str:
    """Return the markdown row of `text` whose first cell is `first_cell`, or an empty string."""
    return next(
        (line.strip() for line in text.splitlines() if row_cells(line)[:1] == [first_cell]),
        "",
    )


def with_cell(text: str, first_cell: str, index: int, value: str) -> str:
    """Return `text` with the cell at `index` of the row at `first_cell` set to `value`."""
    row = row_with(text, first_cell)
    cells = row_cells(row)
    if not cells:
        return text
    cells[index] = value
    return text.replace(row, "| " + " | ".join(cells) + " |", 1)


def without_row(text: str, first_cell: str) -> str:
    """Return `text` without the line of the row whose first cell is `first_cell`."""
    row = row_with(text, first_cell)
    return text.replace(row + "\n", "", 1) if row else text


def mutants(skill: str, checks: str) -> list[tuple[str, str, str]]:
    """Return one mutated pair of documents per clause the rule classes contract pins."""
    rule = row_cells(row_with(checks, "13"))[2]
    class_b = row_cells(row_with(checks, "12"))[4].split(LIMIT_PREFIX)[0]
    markers = row_cells(row_with(checks, "37"))[1].split()
    collapsed = " ".join(
        token for index, token in enumerate(markers) if index == 0 or token != markers[index - 1]
    )
    bullet = next(line for line in skill.splitlines() if line.startswith("- ") and MARKER.search(line))
    unmarked = skill.replace(bullet, MARKER.sub("", bullet, count=1), 1)
    return [
        ("the row of a marked bullet dropped", skill, without_row(checks, "13")),
        ("a row class set to D", skill, with_cell(checks, "13", 3, "D")),
        ("a row pointed at a line carrying no marker", skill, with_cell(checks, "13", 0, "82")),
        ("a marker token dropped from a bullet line", unmarked, checks),
        ("the repeated marker of a cell collapsed", skill, with_cell(checks, "37", 1, collapsed)),
        ("a check cell naming an unpublished rule", skill, with_cell(checks, "13", 4, "style.unknown")),
        ("a published rule replaced by none", skill, with_cell(checks, "26", 4, NONE_CHECK)),
        ("a class-A row disagreeing with its rule", skill, with_cell(checks, "26", 3, CLASS_C)),
        ("the class-B limit stripped", skill, with_cell(checks, "12", 4, class_b)),
        ("a class-C question row dropped", skill, without_row(checks, rule)),
        ("an evidence cell emptied", skill, with_cell(checks, rule, 2, "")),
        ("a question replaced by a statement", skill, with_cell(checks, rule, 1, "state the evidence")),
        (
            "a class definition needle weakened",
            skill,
            checks.replace("a deterministic blocking check", "a blocking check"),
        ),
        (
            "the rule classes claim widened to every published rule",
            skill,
            checks.replace(
                CLASS_CLAIM_NEEDLE, "Every rule this skill publishes is one of the three classes"
            ),
        ),
        (
            "the second opinion losing the delegation",
            skill,
            checks.replace("skill:decision-delegate", ""),
        ),
        ("the floor of the second opinion lowered", skill, checks.replace("above 0.5", "at 0.5")),
        (
            "the second opinion floor fixed instead of delegated",
            skill,
            checks.replace(
                THRESHOLD_NEEDLE, "takes a label only when its probability is above 0.5"
            ),
        ),
        (
            "the class-A overturn clause dropped",
            skill,
            checks.replace(
                "never overturns a measured class-A finding", "never overturns a class-B finding"
            ),
        ),
        ("a provider token inserted", skill, checks + "\n" + FORBIDDEN_TOKENS[0] + "\n"),
        (
            "the description losing the delegation",
            skill.replace("skill:decision-delegate", ""),
            checks,
        ),
        ("the summary literal changed", skill.replace(SUMMARY, SUMMARY + " Edited."), checks),
    ]


def test_the_rule_table_classifies_every_marked_bullet_and_the_class_c_questions_are_published() -> None:
    """checks rule classes T543: the rule table classifies every marked SKILL.md bullet and checks.md publishes the class definitions, the class-C questions, the second opinion and the description dependency"""
    skill = SKILL.read_text(encoding="utf-8")
    checks = CHECKS.read_text(encoding="utf-8")
    problems = rule_class_problems(skill, checks)
    assert not problems, "\n".join("T543: " + problem for problem in problems)
    for label, mutant_skill, mutant_checks in mutants(skill, checks):
        assert (mutant_skill, mutant_checks) != (skill, checks), (
            "T543: the mutant changes nothing: " + label
        )
        assert rule_class_problems(mutant_skill, mutant_checks), (
            "T543: the check stays green with " + label
        )


def test_the_rule_classes_case_binds_its_constants_to_the_published_sources() -> None:
    """checks rule classes structure T544: the rule classes case takes its kebab-case predicate and its class values from the published sources"""
    tree = ast.parse(
        (ROOT / "tests" / "checks" / "test_rule_classes.py").read_text(encoding="utf-8")
    )
    bindings = {
        target.id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    category = script(CHECK_REPO).CATEGORY_RE
    rule_class = script(STYLE_CHECK).RuleClass
    compiled = [
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "compile"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "re"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == category.pattern
    ]
    assert not compiled, (
        "T544: the case compiles the published kebab-case pattern " + repr(category.pattern)
    )
    literals = sorted(
        name
        for name, value in bindings.items()
        if isinstance(value, ast.Constant) and value.value in {member.value for member in rule_class}
    )
    assert not literals, (
        "T544: the case redeclares the rule class values in " + repr(literals)
    )
    assert RULE_NAMES is category, (
        "T544: RULE_NAMES is not the published CATEGORY_RE of scripts/check_repo.py"
    )
    expected = (rule_class.A.value, rule_class.B.value, rule_class.C.value)
    assert (CLASS_A, CLASS_B, CLASS_C) == expected, (
        "T544: the class constants read " + repr((CLASS_A, CLASS_B, CLASS_C)) + " instead of " + repr(expected)
    )
