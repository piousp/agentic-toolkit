"""Cases for the documents of agents/coding/refactor-planner and agents/coding/code-planner."""

import os
import re

from support.paths import ROOT
from support.trees import copy_tree

REFACTOR_PLANNER = ROOT / "agents" / "coding" / "refactor-planner"
CODE_PLANNER = ROOT / "agents" / "coding" / "code-planner"
CODE_IMPLEMENTER = ROOT / "agents" / "coding" / "code-implementer"
GENERIC = "detection-cues-generic.md"
PROSE_RULE = "no prose paragraph and no extra line"


def refs_problems(agent):
    """One line per violation of the references contract of `agent`, nothing when it holds it."""
    refs = agent / "references"
    problems = []

    detection = (refs / "detection.md").read_text(encoding="utf-8").split("\n")
    rows = []
    if "### Language scope" in detection:
        table = []
        for line in detection[detection.index("### Language scope") + 1:]:
            if line.startswith("|"):
                table.append(line)
            elif table:
                break
        for line in table[2:]:
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            rows.append(
                (re.findall(r"`([^`]+)`", cells[0]), cells[1], cells[2].strip("`"), cells[3].strip("`"))
            )
    if not rows:
        problems.append("references/detection.md: no Language scope table")

    for _, language, cues, examples in rows:
        for name in (cues, examples):
            if not (refs / name).is_file():
                problems.append(
                    f"references/detection.md: {language} names {name}, which references/ does not hold"
                )

    if not (refs / GENERIC).is_file():
        problems.append(
            f"references/detection.md: the fallback names {GENERIC}, which references/ does not hold"
        )

    scope = []
    if "### Language scope" in detection:
        for line in detection[detection.index("### Language scope") + 1:]:
            if line.startswith(("## ", "### ")):
                break
            scope.append(line)
    if f"`{GENERIC}`" not in "\n".join(scope):
        problems.append(f"references/detection.md: the Language scope section does not name {GENERIC}")

    named = {cues for _, _, cues, _ in rows}
    for name in sorted(os.listdir(refs)):
        if re.fullmatch(r"detection-cues-.*\.md", name) and name != GENERIC and name not in named:
            problems.append(f"references/{name}: no row of the Language scope table names it")

    expected = {
        ".ts": "TypeScript",
        ".tsx": "TypeScript",
        ".mts": "TypeScript",
        ".cts": "TypeScript",
        ".java": "Java",
        ".scala": "Scala 2",
    }
    mapped = {extension: language for extensions, language, _, _ in rows for extension in extensions}
    for extension, language in expected.items():
        if mapped.get(extension) != language:
            problems.append(f"references/detection.md: {extension} is not mapped to {language}")

    prompt = (agent / "AGENT.md").read_text(encoding="utf-8")
    for name in sorted(set(re.findall(r"(?:<references>|\breferences)/([A-Za-z0-9._-]+\.md)", prompt))):
        if not (refs / name).is_file():
            problems.append(f"AGENT.md: names <references>/{name}, which references/ does not hold")

    for _, _, cues, examples in rows:
        for name in (cues, examples):
            if f"<references>/{name}" not in prompt:
                problems.append(f"AGENT.md: does not name <references>/{name}")
    if f"<references>/{GENERIC}" not in prompt:
        problems.append(f"AGENT.md: does not name <references>/{GENERIC}")

    categories = [line[len("### "):] for line in detection if re.match(r"### A[1-4]: ", line)]
    smells = {}
    current = None
    for line in detection:
        if line.startswith("#"):
            current = line[4:6] if re.match(r"### A[1-4]: ", line) else None
        elif current and line.startswith("|"):
            smells.setdefault(current, []).append(
                [cell.strip() for cell in line.strip().strip("|").split("|")][0]
            )
    for category in smells:
        smells[category] = smells[category][2:]

    for cues in sorted(named | {GENERIC}):
        path = refs / cues
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8").split("\n")
        if [line[len("## "):] for line in lines if re.match(r"## A[1-4]: ", line)] != categories:
            problems.append(
                f"references/{cues}: headings differ from the A1 to A4 categories of detection.md"
            )
        fed = set()
        current = None
        for line in lines:
            if line.startswith("#"):
                current = line[3:5] if re.match(r"## A[1-4]: ", line) else None
            elif current and line.startswith("|"):
                row = [cell.strip() for cell in line.strip().strip("|").split("|")][-1]
                if row in ("Feeds row", "---"):
                    continue
                fed.add((current, row))
                if row not in smells.get(current, []):
                    problems.append(
                        f"references/{cues}: feeds {row}, which {current} of detection.md does not hold"
                    )
        for category, names in smells.items():
            for name in names:
                if (category, name) not in fed:
                    problems.append(f"references/{cues}: no cue feeds {category} {name}")
    return sorted(problems)


def scope_prose_missing(path):
    """The repository-relative path of `path` when it lacks the Scope prose prohibition."""
    return [] if PROSE_RULE in path.read_text(encoding="utf-8") else [str(path.relative_to(ROOT))]


def planner_problems(agent, executor):
    """One line per violation of the code-planner contract between `agent` and `executor`."""
    prompt = (agent / "AGENT.md").read_text(encoding="utf-8")
    executor_prompt = (executor / "AGENT.md").read_text(encoding="utf-8")
    refs = agent / "references"
    problems = []

    linked = sorted(set(re.findall(r"\]\(references/([A-Za-z0-9._-]+\.md)\)", prompt)))
    for name in linked:
        if not (refs / name).is_file():
            problems.append(f"AGENT.md: links references/{name}, which references/ does not hold")

    for name in sorted(os.listdir(refs)):
        if name.endswith(".md") and name not in linked:
            problems.append(f"references/{name}: no link from AGENT.md reaches it")

    def slots(text):
        """The slot names of the step line of `text`, or None when it carries no step line."""
        match = re.search(r"N\. <action>(.*?)→ verify: <check>", text)
        if not match:
            return None
        return [part.split(":")[0].strip() for part in match.group(1).split("—") if ":" in part]

    planned, read = slots(prompt), slots(executor_prompt)
    if planned is None:
        problems.append("AGENT.md: no step line in the form the executor reads")
    elif read is None:
        problems.append("executor AGENT.md: no step line in the form the plan emits")
    elif planned != read:
        problems.append(f"step line: AGENT.md names {planned}, the executor names {read}")
    return sorted(problems)


def ending(old, new):
    """A line transform that swaps the `old` tail of a line for `new`."""
    return lambda line: re.sub(re.escape(old) + "$", new, line)


def edit_lines(path, transform):
    """The file at `path` rewritten line by line through `transform`, which returns None to drop a line."""
    lines = path.read_text(encoding="utf-8").split("\n")
    kept = []
    for line in lines:
        changed = transform(line)
        if changed is not None:
            kept.append(changed)
    path.write_text("\n".join(kept), encoding="utf-8")


def copy_agent(tmp_path, name, destination="agent"):
    """A fresh copy of the agent directory `name` inside `tmp_path`."""
    return copy_tree(ROOT / "agents" / "coding" / name, tmp_path / destination)


def copy_case(tmp_path, name, mutation):
    """A fresh copy of the agent directory `name`, mutated by `mutation`, and the problems it reports."""
    agent = copy_agent(tmp_path, name)
    mutation(agent)
    return refs_problems(agent)


def test_the_real_refactor_planner_tree_has_no_problem():
    """refactor-planner references: the real tree has no problem"""
    found = refs_problems(REFACTOR_PLANNER)

    assert not found, " | ".join(found)


def test_a_missing_language_scope_table_is_reported(tmp_path):
    """refactor-planner references: a missing Language scope table is reported"""
    found = copy_case(
        tmp_path,
        "refactor-planner",
        lambda agent: edit_lines(
            agent / "references" / "detection.md",
            lambda line: "### Language scoped" if line == "### Language scope" else line,
        ),
    )

    assert "references/detection.md: no Language scope table" in found, " | ".join(found)


def test_a_cues_file_whose_headings_differ_from_a1_to_a4_is_reported(tmp_path):
    """refactor-planner references: a cues file whose headings differ from A1 to A4 is reported"""
    found = copy_case(
        tmp_path,
        "refactor-planner",
        lambda agent: edit_lines(
            agent / "references" / "detection-cues-java.md",
            lambda line: "## A2: Weak encapsulations" if line == "## A2: Weak encapsulation" else line,
        ),
    )

    want = "references/detection-cues-java.md: headings differ from the A1 to A4 categories of detection.md"
    assert want in found, " | ".join(found)


def test_a_smell_row_no_cue_feeds_is_reported(tmp_path):
    """refactor-planner references: a smell row no cue feeds is reported"""
    found = copy_case(
        tmp_path,
        "refactor-planner",
        lambda agent: edit_lines(
            agent / "references" / GENERIC,
            lambda line: None if re.search(r"\| Data clump \|$", line) else line,
        ),
    )

    assert f"references/{GENERIC}: no cue feeds A3 Data clump" in found, " | ".join(found)


def test_a_table_row_naming_a_missing_cues_file_is_reported(tmp_path):
    """refactor-planner references: a table row naming a missing cues file is reported"""

    def mutation(agent):
        (agent / "references" / "detection-cues-java.md").unlink()

    found = copy_case(tmp_path, "refactor-planner", mutation)

    want = "references/detection.md: Java names detection-cues-java.md, which references/ does not hold"
    assert want in found, " | ".join(found)


def test_a_cues_file_no_table_row_names_is_reported(tmp_path):
    """refactor-planner references: a cues file no table row names is reported"""

    def mutation(agent):
        (agent / "references" / "detection-cues-kotlin.md").write_text("", encoding="utf-8")

    found = copy_case(tmp_path, "refactor-planner", mutation)

    want = "references/detection-cues-kotlin.md: no row of the Language scope table names it"
    assert want in found, " | ".join(found)


def test_an_extension_dropped_from_its_language_row_is_reported(tmp_path):
    """refactor-planner references: an extension dropped from its language row is reported"""

    def mutation(agent):
        detection = agent / "references" / "detection.md"
        detection.write_text(
            detection.read_text(encoding="utf-8").replace("`.scala`", "`.sc`", 1), encoding="utf-8"
        )

    found = copy_case(tmp_path, "refactor-planner", mutation)

    assert "references/detection.md: .scala is not mapped to Scala 2" in found, " | ".join(found)


def test_an_agent_md_reference_to_a_missing_file_is_reported(tmp_path):
    """refactor-planner references: an AGENT.md reference to a missing file is reported"""

    def mutation(agent):
        with (agent / "AGENT.md").open("a", encoding="utf-8") as handle:
            handle.write("\n`<references>/detection-cues-kotlin.md`\n")

    found = copy_case(tmp_path, "refactor-planner", mutation)

    want = "AGENT.md: names <references>/detection-cues-kotlin.md, which references/ does not hold"
    assert want in found, " | ".join(found)


def test_a_table_file_agent_md_no_longer_names_is_reported(tmp_path):
    """refactor-planner references: a table file AGENT.md no longer names is reported"""

    def mutation(agent):
        prompt = agent / "AGENT.md"
        text = prompt.read_text(encoding="utf-8")
        text = text.replace("`<references>/detection-examples-scala.md`", "the examples")
        text = text.replace("<references>/detection-examples-scala.md", "the examples")
        prompt.write_text(text, encoding="utf-8")

    found = copy_case(tmp_path, "refactor-planner", mutation)

    assert "AGENT.md: does not name <references>/detection-examples-scala.md" in found, " | ".join(found)


def test_a_feeds_row_detection_md_does_not_hold_is_reported(tmp_path):
    """refactor-planner references: a Feeds row detection.md does not hold is reported"""
    found = copy_case(
        tmp_path,
        "refactor-planner",
        lambda agent: edit_lines(
            agent / "references" / "detection-cues-java.md",
            ending("| Primitive obsession |", "| Primitive obsessions |"),
        ),
    )

    want = "references/detection-cues-java.md: feeds Primitive obsessions, which A3 of detection.md does not hold"
    assert want in found, " | ".join(found)


def test_a_missing_generic_cues_file_is_reported(tmp_path):
    """refactor-planner references: a missing generic cues file is reported"""

    def mutation(agent):
        (agent / "references" / GENERIC).unlink()

    found = copy_case(tmp_path, "refactor-planner", mutation)

    want = f"references/detection.md: the fallback names {GENERIC}, which references/ does not hold"
    assert want in found, " | ".join(found)


def test_a_language_scope_section_that_drops_the_generic_cues_file_is_reported(tmp_path):
    """refactor-planner references: a Language scope section that drops the generic cues file is reported"""

    def mutation(agent):
        detection = agent / "references" / "detection.md"
        detection.write_text(
            detection.read_text(encoding="utf-8").replace(GENERIC, "detection-cues-fallback.md"),
            encoding="utf-8",
        )

    found = copy_case(tmp_path, "refactor-planner", mutation)

    want = f"references/detection.md: the Language scope section does not name {GENERIC}"
    assert want in found, " | ".join(found)


def test_an_agent_md_that_no_longer_names_the_generic_cues_file_is_reported(tmp_path):
    """refactor-planner references: an AGENT.md that no longer names the generic cues file is reported"""

    def mutation(agent):
        prompt = agent / "AGENT.md"
        text = prompt.read_text(encoding="utf-8")
        text = text.replace(f"`<references>/{GENERIC}`", "the generic cues")
        text = text.replace(f"<references>/{GENERIC}", "the generic cues")
        prompt.write_text(text, encoding="utf-8")

    found = copy_case(tmp_path, "refactor-planner", mutation)

    assert f"AGENT.md: does not name <references>/{GENERIC}" in found, " | ".join(found)


def test_a_generic_feeds_row_detection_md_does_not_hold_is_reported(tmp_path):
    """refactor-planner references: a generic Feeds row detection.md does not hold is reported"""
    found = copy_case(
        tmp_path,
        "refactor-planner",
        lambda agent: edit_lines(
            agent / "references" / GENERIC,
            ending("| Data clump |", "| Data clumps |"),
        ),
    )

    want = f"references/{GENERIC}: feeds Data clumps, which A3 of detection.md does not hold"
    assert want in found, " | ".join(found)


def test_both_refactor_planner_files_forbid_prose_under_scope():
    """refactor-planner contract: both files forbid prose under Scope"""
    found = scope_prose_missing(REFACTOR_PLANNER / "AGENT.md") + scope_prose_missing(
        REFACTOR_PLANNER / "references" / "detection.md"
    )

    assert not found, f"lacks {PROSE_RULE!r}: {' '.join(found)}"


def test_the_real_code_planner_tree_has_no_problem():
    """code-planner contract: the real tree has no problem"""
    found = planner_problems(CODE_PLANNER, CODE_IMPLEMENTER)

    assert not found, " | ".join(found)


def test_a_link_to_a_missing_reference_is_reported(tmp_path):
    """code-planner contract: a link to a missing reference is reported"""
    agent = copy_agent(tmp_path, "code-planner")
    (agent / "references" / "test-planning.md").unlink()
    executor = copy_agent(tmp_path, "code-implementer", "executor")

    found = planner_problems(agent, executor)

    want = "AGENT.md: links references/test-planning.md, which references/ does not hold"
    assert want in found, " | ".join(found)


def test_a_reference_no_link_reaches_is_reported(tmp_path):
    """code-planner contract: a reference no link reaches is reported"""
    agent = copy_agent(tmp_path, "code-planner")
    (agent / "references" / "notes.md").write_text("# Notes\n", encoding="utf-8")
    executor = copy_agent(tmp_path, "code-implementer", "executor")

    found = planner_problems(agent, executor)

    assert "references/notes.md: no link from AGENT.md reaches it" in found, " | ".join(found)


def test_a_slot_the_executor_stops_reading_is_reported(tmp_path):
    """code-planner contract: a slot the executor stops reading is reported"""
    agent = copy_agent(tmp_path, "code-planner")
    executor = copy_agent(tmp_path, "code-implementer", "executor")
    prompt = executor / "AGENT.md"
    prompt.write_text(
        prompt.read_text(encoding="utf-8").replace(" — tests: <T1,T2|none>", ""), encoding="utf-8"
    )

    found = planner_problems(agent, executor)

    assert any(line.startswith("step line: AGENT.md names") for line in found), " | ".join(found)
