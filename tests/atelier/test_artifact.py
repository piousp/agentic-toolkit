"""Cases for the published artifact of pablo-atelier."""

import argparse
import glob
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys

from atelier.helpers import FIXTURES, SCRIPTS, script
from atelier.test_state import approved_plan, base_repo, machine_run, refusal_code, write_json
from support.paths import ROOT

SKILL = ROOT / "skills" / "coding" / "pablo-atelier"
# The case defines the two synthetic values T59 searches for, so it is the one file the scan leaves out.
CASE_FILE = "tests/atelier/test_artifact.py"
INDEX_ROW = "[`pablo-atelier`](./coding/pablo-atelier/SKILL.md)"
DATED = "## 2026-12-15"
ARTIFACT = "`skills/coding/pablo-atelier/"
CHANGELOG_ENTRY = re.compile(r"^- (`[^`]+`(?:, `[^`]+`| and `[^`]+`)*):\s+\S")
REPAIR = "### 9. Repair"
REVIEW_HEADING = "### 8. Review"
REPAIR_START_ROW = "| `M repair-start"
CATALOG_SKILLS = ("pablo-atelier", "pablo-refactor")
CHANGELOG_SELF = "CHANGELOG.md"
REFACTOR_NEEDLES = (
    "refactor-open",
    "refactor-detect",
    "refactor-decide",
    "refactor-plan",
    "fix-start",
    "ATELIER_DECISION_THRESHOLD_REFACTOR",
    "## blocking findings",
    "the direct fix",
)
RETIRED_PROHIBITIONS = (
    "third cycle",
    "third repair cycle",
    "refactor lane",
    "two repair cycles",
    "one of the two repair cycles",
)
GUARD_UNION_RULE = "the union of the paths its sealed steps declare"
UNDOCUMENTED = "t60-synthetic-command"
COMMAND_ROW = re.compile(r"`M\s+([a-z][a-z0-9-]*)")
MODEL_VALUE = "atelier-synthetic-primary-model-value"
SECOND_VALUE = "atelier-synthetic-second-pass-budget"
MODEL_LINE = "model: synthetic-identity"
ACCOUNT = (
    ("SYSTEMONE_BASE_URL", "https://example.test/v1/systemone"),
    ("SYSTEMONE_API_KEY", "fixture-account-key-not-a-real-credential"),
    ("SYSTEMONE_MODEL", "fixture-account-model"),
)
SINGLE_VARIABLES = (
    ("base-url", "SYSTEMONE_BASE_URL", "https://example.test/v1/systemone"),
    ("api-key", "SYSTEMONE_API_KEY", "fixture-account-key-not-a-real-credential"),
)
NUMBERS = (
    "ATELIER_DECISION_THRESHOLD_PLAN",
    "ATELIER_DECISION_THRESHOLD_COMMIT",
    "ATELIER_DECISION_THRESHOLD_DELETE",
    "ATELIER_DECISION_THRESHOLD_PUSH",
    "ATELIER_DECISION_THRESHOLD_REBASE",
    "ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL",
    "ATELIER_DECISION_THRESHOLD_OPEN_PR",
    "ATELIER_DECISION_THRESHOLD_REFACTOR",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
CLEARED = ("SYSTEMONE_BASE_URL", "SYSTEMONE_API_KEY", "SYSTEMONE_MODEL") + NUMBERS
DEFAULTS = {
    "stateBytes": 65536,
    "stateBytesSecond": 131072,
    "thresholds": {
        "plan": 0.7,
        "commit": 0.7,
        "delete": 0.93,
        "push": 0.85,
        "rebase": 0.93,
        "global-install": 0.93,
        "open-pr": 0.85,
        "refactor": 0.7,
    },
    "timeoutSeconds": 120.0,
}
OPERANDS = (
    (
        "ATELIER_DECISION_THRESHOLD_PUSH",
        "",
        "ATELIER_DECISION_THRESHOLD_PUSH must be a number between 0 and 1, got ''",
    ),
    (
        "ATELIER_DECISION_TIMEOUT_SECONDS",
        "",
        "ATELIER_DECISION_TIMEOUT_SECONDS must be a positive number of seconds",
    ),
    (
        "ATELIER_DECISION_STATE_BYTES",
        "",
        "ATELIER_DECISION_STATE_BYTES must be a positive number of bytes",
    ),
    (
        "ATELIER_DECISION_STATE_BYTES_SECOND",
        "",
        "ATELIER_DECISION_STATE_BYTES_SECOND must be a positive number of bytes",
    ),
    (
        "ATELIER_DECISION_THRESHOLD_PUSH",
        "80%",
        "ATELIER_DECISION_THRESHOLD_PUSH must be a number between 0 and 1, got '80%'",
    ),
)


def text_of(path):
    """The text of the document at `path`."""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def runbook_documents():
    """The two published documents of the skill, keyed by name, with their whitespace collapsed."""
    return {
        name: flat(text_of(os.path.join(str(SKILL), name))) for name in ("SKILL.md", "README.md")
    }


def plan_unit_problems(name, text):
    """One line per way the document at `name` fails to state that a run is one approved plan."""
    problems = []
    if "one approved step" in text:
        problems.append(name + " still states that a run is one approved step")
    if "one approved plan" not in text:
        problems.append(name + " does not state that a run is one approved plan")
    if ONE_RUN_CHAIN not in text:
        problems.append(name + " does not spell the chain " + ONE_RUN_CHAIN)
    return problems


def read_bytes(path):
    """The bytes the file at `path` holds."""
    with open(path, "rb") as handle:
        return handle.read()


def script_module(name):
    """The repository script `name`, imported with its scripts directory on sys.path."""
    directory = str(ROOT / "scripts")
    if directory not in sys.path:
        sys.path.insert(0, directory)
    return importlib.import_module(name)


def check_repo_module():
    """The repository checker, imported with its scripts directory on sys.path."""
    return script_module("check_repo")


def catalog_row(index, name):
    """The cells of the catalog row of the skill `name`, or an empty list without one."""
    for line in index.splitlines():
        if line.startswith("| [`" + name + "`]"):
            return [cell.strip() for cell in line.strip().strip("|").split("|")]
    return []


def without_row(index, name):
    """The catalog text with the row of the skill `name` removed."""
    return "\n".join(
        line for line in index.splitlines() if not line.startswith("| [`" + name + "`]")
    )


def catalog_mismatches(index):
    """One line per published skill whose catalog row does not read its frontmatter summary."""
    gen_index = script_module("gen_index")
    check_repo = check_repo_module()
    problems = []
    for name in CATALOG_SKILLS:
        path = os.path.join(str(ROOT), "skills", "coding", name, "SKILL.md")
        fields, error = check_repo.parse_frontmatter(text_of(path))
        if error is not None:
            problems.append(name + " frontmatter does not parse: " + str(error))
            continue
        wanted = gen_index.summarize(fields or {})
        cells = catalog_row(index, name)
        if not cells:
            problems.append("the catalog carries no row for " + name)
        elif len(cells) < 3 or cells[2] != wanted:
            problems.append("the catalog row of " + name + " does not read " + repr(wanted) + ": " + repr(cells))
    return problems


def newest_block(text):
    """The lines under the newest dated heading of a changelog, or an empty list without one."""
    lines = text.split("\n")
    starts = [index for index, line in enumerate(lines) if line.startswith("## ")]
    if not starts:
        return []
    block = []
    for line in lines[starts[0] + 1:]:
        if line.startswith("## "):
            break
        block.append(line)
    return block


def changelog_range_problems(changelog, changed):
    """One line per changed path that no entry of the newest changelog block names."""
    check_changelog = script_module("check_changelog")
    recorded = set()
    for line in newest_block(changelog):
        entry = check_changelog.ENTRY_RE.match(line)
        if entry:
            recorded.update(token[1:-1] for token in re.findall(r"`[^`]+`", entry.group(1)))
    return [
        "no entry of the newest changelog block names the changed path " + path
        for path in changed
        if path != CHANGELOG_SELF
        and not any(
            path == token or (token.endswith("/") and path.startswith(token))
            for token in recorded
        )
    ]


def range_base():
    """The ref this checkout is compared against, or None when the repository carries none."""
    for ref in ("main", "origin/main", "origin/HEAD"):
        found = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", ref],
            capture_output=True,
            text=True,
        )
        if found.returncode == 0:
            return ref
    return None


def range_changed_paths(base):
    """The paths the working tree changes against the merge base of `base` and HEAD, or None."""
    merged = subprocess.run(
        ["git", "-C", str(ROOT), "merge-base", base, "HEAD"], capture_output=True, text=True
    )
    if merged.returncode != 0:
        return None
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--name-only", merged.stdout.strip()],
        capture_output=True,
        text=True,
    )
    if listed.returncode != 0:
        return None
    return [name for name in listed.stdout.split("\n") if name]


def dated_block(text):
    """The lines under the dated heading of a changelog, or None when it holds no such heading."""
    lines = text.split("\n")
    if DATED not in lines:
        return None
    start = lines.index(DATED)
    block = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        block.append(line)
    return block


def without_block(text, heading):
    """The text with the block of `heading` removed."""
    lines = text.split("\n")
    if heading not in lines:
        return text
    start = lines.index(heading)
    end = start + 1
    while end < len(lines) and not lines[end].startswith("## "):
        end += 1
    return "\n".join(lines[:start] + lines[end:])


def catalog_problems(index, changelog):
    """One line per way the catalog or the changelog fails to describe the artifact."""
    problems = []
    if INDEX_ROW not in index:
        problems.append("T58: the generated index does not list pablo-atelier with its path")
    block = dated_block(changelog)
    if block is None:
        problems.append("T58: the changelog carries no " + DATED + " block")
        return problems
    entries = [line for line in block if CHANGELOG_ENTRY.match(line)]
    if not entries:
        problems.append("T58: the " + DATED + " block holds no entry whose first element is a path")
    if not any(ARTIFACT in line for line in entries):
        problems.append("T58: no entry of the block names " + ARTIFACT)
    return problems


def flat(text):
    """The text with its runs of whitespace collapsed into one space."""
    return " ".join(text.split())


def section(text, heading):
    """The section of `text` from `heading` to the next level-3 heading, whitespace collapsed."""
    at = text.index(heading)
    after = text.find("### ", at + len(heading))
    return flat(text[at:after if after != -1 else len(text)])


def repair_section(text):
    """The repair section of the runbook, whitespace collapsed."""
    return section(text, REPAIR)


def refactor_contract_problems(skill_text, reference_texts):
    """One line per way the runbook and its references fail to publish the refactor stage and the two passes."""
    problems = []
    body = flat(" ".join([skill_text] + list(reference_texts)))
    for needle in REFACTOR_NEEDLES:
        if flat(needle) not in body:
            problems.append("the runbook does not publish " + repr(needle))
    for retired in RETIRED_PROHIBITIONS:
        if retired in body:
            problems.append("the runbook still states " + repr(retired))
    review = section(skill_text, REVIEW_HEADING)
    if "refactor stage" not in review:
        problems.append("the review section does not name the refactor stage it waits for")
    if "two passes" not in review:
        problems.append("the review section does not name the two passes of the review")
    return problems


def command_rows(text):
    """The repair-start command rows of a document, whitespace collapsed."""
    return [flat(line) for line in text.split("\n") if flat(line).startswith(REPAIR_START_ROW)]


def value_hits(paths):
    """One line per file of `paths` that carries a synthetic identity value."""
    hits = []
    for path in paths:
        try:
            data = read_bytes(path)
        except OSError:
            continue
        for value in (MODEL_VALUE, SECOND_VALUE):
            if value.encode("utf-8") in data:
                hits.append(path + " carries " + value)
    return hits


def frontmatter_model(path):
    """Whether the frontmatter of the document at `path` declares a model."""
    try:
        text = read_bytes(path).decode("utf-8", "replace")
    except OSError:
        return False
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            return False
        if line.startswith("model:"):
            return True
    return False


def commands_section(text):
    """The lines under the Commands heading of the skill, or an empty list without that heading."""
    lines = text.split("\n")
    if "## Commands" not in lines:
        return []
    start = lines.index("## Commands")
    section = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        section.append(line)
    return section


def documented_commands(text):
    """The subcommands the Commands table of the skill documents."""
    commands = []
    for line in commands_section(text):
        columns = line.split("|")
        if line.startswith("|") and len(columns) > 2:
            found = COMMAND_ROW.search(columns[1])
            if found:
                commands.append(found.group(1))
    return commands


def parser_commands(module):
    """The subcommands the parser of `module` registers."""
    for action in module.build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return list(action.choices)
    return []


def repeated(names):
    """The names that appear more than once, sorted."""
    return sorted({name for name in names if names.count(name) > 1})


def compare(documented, accepted):
    """One line per difference between the documented and the accepted subcommands."""
    problems = []
    if not documented:
        problems.append("the Commands table documents no subcommand")
    if not accepted:
        problems.append("the parser registers no subcommand")
    if repeated(documented):
        problems.append("the Commands table repeats " + repr(repeated(documented)))
    if repeated(accepted):
        problems.append("the parser registers " + repr(repeated(accepted)) + " twice")
    for name in sorted(set(documented) - set(accepted)):
        problems.append("the Commands table documents and the parser refuses " + repr(name))
    for name in sorted(set(accepted) - set(documented)):
        problems.append("the parser accepts and the Commands table does not document " + repr(name))
    return problems


ONE_RUN_CHAIN = "task → `goal.md` → `plan-dispatch` → coverage → run → draft PR"

CONFIGURATION_CHECK = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000}

GOAL_NAME = "goal.md"


def configuration_goal():
    """The goal document a configuration case admits its run against."""
    block = {
        "areaScope": ["skills/coding/pablo-atelier"],
        "forbiddenPaths": [],
        "check": CONFIGURATION_CHECK,
        "successCriteria": [
            {"id": "SC-1", "observation": "the run freezes one configuration at init"}
        ],
    }
    return (
        "# Goal: the configuration a run freezes\n"
        "\n"
        "A configuration case admits its run against the goal this document declares.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )


def configuration_manifest(
    plan_bytes, head, *, run_id, ticket_id, title, objective, intent, seam, operations=()
):
    """The run request a configuration case seals: one approved plan bound to one goal, one step and one workspace."""
    goal_bytes = configuration_goal().encode("utf-8")
    return {
        "schemaVersion": 2,
        "runId": run_id,
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "goalSha256": hashlib.sha256(goal_bytes).hexdigest(),
        },
        "steps": [
            {
                "number": 1,
                "ticket": {
                    "id": ticket_id,
                    "title": title,
                    "objective": objective,
                    "testIntent": intent,
                    "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                    "contextPaths": [],
                    "check": CONFIGURATION_CHECK,
                },
                "dispatch": "mode: tdd",
                "seam": seam,
            }
        ],
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": list(operations),
    }


def machine_init(run, run_dir, repo, request_path, plan_path):
    """Run one init of a configuration case and return its exit code and the two streams it wrote."""
    return machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--goal",
        os.path.join(os.path.dirname(request_path), GOAL_NAME),
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )


def refusal_detail(output):
    """The error detail one refusal printed, or the fact that no error document was printed."""
    try:
        return json.loads(output)["error"]["detail"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


def sealed_config(run_dir):
    """The configuration one init froze in the run directory."""
    with open(os.path.join(run_dir, "config.json"), "rb") as handle:
        return json.loads(handle.read().decode("utf-8")).get("config")


def configuration_run(base, plan_bytes, head, **fields):
    """Write the request and the goal of a configuration case, make its run directory and return both paths."""
    request_path = os.path.join(base, "request.json")
    write_json(request_path, configuration_manifest(plan_bytes, head, **fields))
    with open(os.path.join(base, GOAL_NAME), "w", encoding="utf-8") as handle:
        handle.write(configuration_goal())
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    return request_path, run_dir


def test_the_skill_declares_its_dependencies_and_its_contracts_without_another_runtime():
    """atelier artifact T57: the skill declares its dependencies and its contracts without another runtime"""
    check_repo = check_repo_module()
    skill = str(SKILL)

    skill_text = text_of(os.path.join(skill, "SKILL.md"))
    fields, error = check_repo.parse_frontmatter(skill_text)
    assert error is None, "T57: the frontmatter does not parse: " + str(error)
    fields = fields if isinstance(fields, dict) else {}
    assert fields.get("name") == "pablo-atelier", "T57: the name is " + repr(fields.get("name"))
    summary = fields.get("summary", "")
    assert 0 < len(summary) <= 100, (
        "T57: the summary is " + repr(summary) + " with " + str(len(summary)) + " characters"
    )
    assert fields.get("model") is None, (
        "T57: the frontmatter carries the harness field model: " + repr(fields.get("model"))
    )
    description = fields.get("description", "")
    assert len(description) >= 20, "T57: the description is shorter than a routing line"

    published = {}
    for path in glob.glob(os.path.join(str(ROOT), "skills", "*", "*", "SKILL.md")):
        parsed, broken = check_repo.parse_frontmatter(text_of(path))
        if broken is None and isinstance(parsed, dict):
            published[parsed.get("name")] = path
    dependencies = set(check_repo.SKILL_REF_RE.findall(skill_text))
    assert dependencies == {"pablo-code-review", "find-pi-session"}, (
        "T57: the declared dependencies are " + repr(sorted(dependencies))
    )
    for dependency in sorted(dependencies):
        assert dependency in published, "T57: the dependency skill:" + dependency + " is not published"
        assert "skill:" + dependency in description, (
            "T57: the description does not name skill:" + dependency
        )

    required = (
        "## Harness prerequisite",
        "## Dependencies",
        "## The sequence",
        "## Configuration",
        "## How a label is decided",
        "## Escalation",
        "## Operations",
        "## Fail closed",
        "## Never",
        "HUMAN_APPROVAL_REQUIRED",
        "**Approved run:**",
        "**Corrida aprobada:**",
        "**Irreversible operations in a run:**",
        "**Operaciones irreversibles en corrida:**",
        "code-implementer",
        "mode: tdd",
        "seam confirmed:",
        "code-planner",
        "analyst",
        "code-review",
        "status --json",
        "init",
        "baseline",
        "plan-decide",
        "implement-start",
        "implement-record",
        "guard --scope attempt",
        "refactor-open",
        "refactor-detect",
        "refactor-decide",
        "refactor-plan",
        "review-start",
        "review-record",
        "repair-open",
        "repair-start",
        "repair-record",
        "fix-start",
        "verify",
        "complete",
        "operation-open",
        "operation-decide",
        "operation-execute",
        "decision-analyst",
        "decision-human",
        "SYSTEMONE_BASE_URL",
        "SYSTEMONE_API_KEY",
        "SYSTEMONE_MODEL",
        "ATELIER_DECISION_THRESHOLD",
        "ATELIER_DECISION_THRESHOLD_REFACTOR",
        "ATELIER_DECISION_STATE_BYTES",
        "ATELIER_DECISION_STATE_BYTES_SECOND",
        "ATELIER_DECISION_TIMEOUT_SECONDS",
        "so a run that declares plan questions or an operation still needs them before the",
        "final verification 4 KiB, verdict 1 KiB",
        "pending 2 KiB",
        "## blocking findings",
        "ANALYST_ROUND_PENDING",
        "analyst-round",
        "and never a byte of its two streams",
        "config.json",
        "DECISION_PENDING",
        "CONFIRMATION_DENIED",
        "MODEL_UNAVAILABLE",
        "MODEL_OUTPUT_INVALID",
        "ATTEMPT_BUDGET_EXHAUSTED",
        "RUN_COMPLETED",
        "REVIEW_BLOCKED",
        "INVALID_TRANSITION",
        "needsHuman",
    )
    # A needle is a phrase of the runbook, not a byte sequence of one of its lines: both sides are read
    # with their runs of whitespace collapsed, so a re-wrap of a sentence keeps the case green while a
    # reworded one still reddens it.
    reference_texts = [
        text_of(path) for path in sorted(glob.glob(os.path.join(str(skill), "references", "*.md")))
    ]
    flat_skill_text = " ".join(" ".join([skill_text] + reference_texts).split())
    for needle in required:
        assert " ".join(needle.split()) in flat_skill_text, (
            "T57: the skill does not carry " + repr(needle)
        )

    found = set()
    for directory, subdirectories, names in os.walk(skill):
        subdirectories[:] = [name for name in subdirectories if name != "__pycache__"]
        for name in names:
            if name.endswith(".pyc"):
                continue
            found.add(os.path.relpath(os.path.join(directory, name), skill))
    expected = {
        "README.md",
        "SKILL.md",
        "references/configuration.md",
        "references/decision-seat.md",
        "references/operations.md",
        "references/pr-body.md",
        "scripts/atelier_decision.py",
        "scripts/atelier_goal.py",
        "scripts/atelier_kernel.py",
        "scripts/atelier_machine.py",
        "scripts/atelier_pr_body.py",
    }
    assert found == expected, "T57: the artifact holds " + repr(sorted(found))
    for name in ("atelier_decision.py", "atelier_kernel.py", "atelier_machine.py", "atelier_pr_body.py"):
        assert os.path.isfile(os.path.join(str(SCRIPTS), name)), (
            "T57: the skill runs no script named " + name
        )
    for name in ("pyproject.toml", "setup.py", "setup.cfg", "package.json", "__init__.py", "__main__.py"):
        assert not glob.glob(os.path.join(skill, "**", name), recursive=True), (
            "T57: the artifact carries a runtime entry point: " + name
        )

    fixture_names = sorted(os.path.basename(path) for path in glob.glob(os.path.join(str(FIXTURES), "*")))
    cases = [
        text_of(path)
        for path in glob.glob(os.path.join(str(ROOT), "tests", "**", "test_*.py"), recursive=True)
    ]
    orphans = [name for name in fixture_names if not any(name in text for text in cases)]
    assert not orphans, "T57: no case of the runner names the fixtures " + repr(orphans)


def test_the_generated_catalog_and_the_dated_changelog_describe_the_artifact():
    """atelier artifact T58: the generated catalog and the dated changelog describe the artifact"""
    index_text = text_of(os.path.join(str(ROOT), "skills", "README.md"))
    changelog_text = text_of(os.path.join(str(ROOT), "CHANGELOG.md"))

    problems = catalog_problems(index_text, changelog_text)
    if not catalog_problems(index_text.replace(INDEX_ROW, ""), changelog_text):
        problems.append("T58: the case stays green without the index row")
    if not catalog_problems(index_text, without_block(changelog_text, DATED)):
        problems.append("T58: the case stays green without the dated block")
    assert not problems, "\n".join(problems)


def test_the_runbook_states_one_run_is_one_approved_plan_and_the_goal_gate():
    """atelier artifact T193: the runbook states one run is one approved plan and the goal gate"""
    problems = []
    for name, text in runbook_documents().items():
        problems += plan_unit_problems(name, text)
    assert not problems, "\n".join("T193: " + problem for problem in problems)

    mutants = (
        ("the replaced unit kept", "A run executes one approved step. " + ONE_RUN_CHAIN),
        ("the unit missing", "A run executes the plan. " + ONE_RUN_CHAIN),
        ("the chain missing", "A run is one approved plan, from the task to the draft PR."),
    )
    for label, mutant in mutants:
        assert plan_unit_problems("a-mutant", mutant), "T193: the check stays green with " + label


def test_the_runbook_consumes_the_planner_options_as_given():
    """atelier artifact T194: the runbook consumes the planner options as given"""
    problems = []
    for name, text in runbook_documents().items():
        if "O<n>" not in text:
            problems.append(name + " does not name the O<n> options a plan carries")
        if "asks nothing about" not in text:
            problems.append(name + " does not state that the run asks nothing about them")
    planner = flat(
        text_of(os.path.join(str(ROOT), "agents", "coding", "code-planner", "README.md"))
    )
    if "a second step is a second dispatch" not in planner:
        problems.append("the code-planner guide does not say a second step is a second dispatch")
    if "a second step is a second run" in planner:
        problems.append("the code-planner guide still says a second step is a second run")
    assert not problems, "\n".join("T194: " + problem for problem in problems)


def command_cells(text):
    """The command column of every table row of a document, whitespace collapsed."""
    cells = []
    for line in text.split("\n"):
        columns = re.split(r"(?<!\\)\|", line)
        if line.startswith("|") and len(columns) > 2:
            cells.append(flat(columns[1]))
    return cells


def contract_problems(name, text):
    """One line per way the document at `name` fails to describe the sealed contract."""
    problems = []
    cells = command_cells(text)
    documented = (
        ("an init that reads the goal file", any("init" in c and "--goal FILE" in c for c in cells)),
        ("the coverage decision", any("coverage-decide" in c for c in cells)),
        (
            "the coverage scope of the analyst",
            any("decision-analyst" in c and "coverage" in c for c in cells),
        ),
        ("the coverage scope a person signs", any("decision-human" in c and "coverage" in c for c in cells)),
        ("the goal file", "goal.md" in flat(text)),
        ("the sealed goal hash", "goalSha256" in flat(text).replace("`", "")),
    )
    for what, present in documented:
        if not present:
            problems.append(name + " does not document " + what)
    replaced = ("approval mark", "approval field", "schemaVersion` exactly `1")
    for gone in replaced:
        if gone in flat(text):
            problems.append(name + " still describes " + repr(gone))
    return problems


def test_the_published_artifacts_describe_only_the_new_contract():
    """atelier artifact T195: the published artifacts describe only the new contract"""
    problems = []
    for name in ("SKILL.md", "README.md"):
        problems += contract_problems(name, text_of(os.path.join(str(SKILL), name)))
    assert not problems, "\n".join("T195: " + problem for problem in problems)

    mutant = (
        "One run is one approved plan. It reads `goal.md`, and the manifest carries "
        "`schemaVersion` exactly `1` with an approval mark beside the plan hash."
    )
    assert contract_problems("a-mutant", mutant), "T195: the check stays green on the replaced contract"


def test_the_runbook_publishes_the_refactor_stage_and_the_two_pass_review():
    """atelier artifact T298: the runbook publishes the refactor stage and the two-pass review"""
    skill_text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    reference_texts = [
        text_of(path) for path in sorted(glob.glob(os.path.join(str(SKILL), "references", "*.md")))
    ]
    problems = refactor_contract_problems(skill_text, reference_texts)
    assert not problems, "\n".join("T298: " + problem for problem in problems)

    mutants = (
        (
            "the refactor-selection command removed",
            skill_text.replace("refactor-decide", "decide"),
            [text.replace("refactor-decide", "decide") for text in reference_texts],
        ),
        (
            "the retired prohibition restored",
            skill_text + "\n[DO NOT] open a refactor lane.\n",
            reference_texts,
        ),
        (
            "the review section without the refactor stage",
            skill_text.replace("refactor stage", "stage"),
            reference_texts,
        ),
    )
    for label, mutated_skill, mutated_references in mutants:
        assert refactor_contract_problems(mutated_skill, mutated_references), (
            "T298: the check stays green with " + label
        )


def test_the_catalog_and_the_changelog_name_every_changed_path_of_the_new_contract():
    """atelier artifact T299: the catalog and the changelog describe the new contract and name every changed path"""
    index = text_of(os.path.join(str(ROOT), "skills", "README.md"))
    changelog = text_of(os.path.join(str(ROOT), CHANGELOG_SELF))

    problems = catalog_mismatches(index)
    base = range_base()
    assert base is not None, "T299: the repository carries no ref to read the changed range from"
    changed = range_changed_paths(base)
    assert changed is not None, "T299: the range of " + base + " cannot be read"
    problems += changelog_range_problems(changelog, changed)
    assert not problems, "\n".join("T299: " + problem for problem in problems)

    mutants = (
        (
            "the catalog row of a published skill removed",
            catalog_mismatches(without_row(index, "pablo-atelier")),
        ),
        (
            "a changed path no entry names",
            changelog_range_problems(changelog, changed + ["notes/unrecorded.md"]),
        ),
        (
            "a changed path named only in the description of an entry",
            changelog_range_problems(
                "## 2099-01-01\n\n- `notes/other.md`: mentions `notes/unrecorded.md` in its description.\n",
                ["notes/unrecorded.md"],
            ),
        ),
    )
    for label, found in mutants:
        assert found, "T299: the check stays green with " + label


def test_the_runbook_states_the_guard_measures_the_attempt_against_the_union_of_its_sealed_steps():
    """atelier artifact T263: the runbook states the guard measures the attempt against the union of its sealed steps"""
    problems = []
    for name, text in runbook_documents().items():
        if GUARD_UNION_RULE not in text:
            problems.append(name + " does not state the rule the guard measures an attempt by")
    assert not problems, "\n".join("T263: " + problem for problem in problems)


def test_the_runbook_pairs_the_widening_refusal_with_ticket_outside_goal_and_both_rows_name_resolved_findings():
    """atelier artifact T140: the runbook pairs the widening refusal with TICKET_OUTSIDE_GOAL and both repair-start rows name resolvedFindings"""
    skill_text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    readme_text = text_of(os.path.join(str(SKILL), "README.md"))

    assert REPAIR in skill_text, "T140: the runbook carries no " + REPAIR + " section"
    section = repair_section(skill_text)
    assert "widen" in section, "T140: the repair step states no widening refusal"
    at = section.index("widen")
    clause = section[at:section.index(".", at)]
    assert "TICKET_OUTSIDE_GOAL" in clause, (
        "T140: the widening clause names no TICKET_OUTSIDE_GOAL: " + clause
    )
    assert "TICKET_INVALID" not in clause, "T140: the widening clause names TICKET_INVALID: " + clause
    for name, text in (("SKILL.md", skill_text), ("README.md", readme_text)):
        rows = command_rows(text)
        assert len(rows) == 1, (
            "T140: " + name + " carries " + str(len(rows)) + " repair-start command rows"
        )
        assert "resolvedFindings" in rows[0], (
            "T140: the repair-start row of " + name + " names no resolvedFindings: " + rows[0]
        )


def test_no_configured_provider_or_model_identity_enters_a_versioned_file(tmp_path):
    """atelier artifact T59: no configured provider or model identity enters a versioned file"""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
    )
    assert listed.returncode == 0, (
        "T59: git ls-files exited " + str(listed.returncode) + ": " + listed.stderr.strip()
    )
    scanned = [os.path.join(str(ROOT), rel) for rel in listed.stdout.split("\n") if rel]
    scanned = [path for path in scanned if os.path.relpath(path, str(ROOT)) != CASE_FILE]
    problems = value_hits(scanned)
    for path in scanned:
        if os.path.basename(path) == "SKILL.md" and frontmatter_model(path):
            problems.append(os.path.relpath(path, str(ROOT)) + " carries model: in its frontmatter")
    assert not problems, "\n".join(problems)

    # Control positive: a temporary copy of the published skill, with either value in it,
    # is reported by the same two readers, so the scan above can go red.
    source = os.path.join(str(SKILL), "SKILL.md")
    first = str(tmp_path / "first.md")
    shutil.copyfile(source, first)
    with open(first, "a", encoding="utf-8") as handle:
        handle.write("\n" + MODEL_VALUE + "\n")
    assert value_hits([first]), "T59: the value scan does not report a copy that carries " + MODEL_VALUE
    second = str(tmp_path / "second.md")
    with open(second, "w", encoding="utf-8") as handle:
        handle.write("budget: " + SECOND_VALUE + "\n")
    assert value_hits([second]), "T59: the value scan does not report a copy that carries " + SECOND_VALUE
    overridden = str(tmp_path / "overridden" / "SKILL.md")
    os.makedirs(os.path.dirname(overridden))
    lines = text_of(source).split("\n")
    with open(overridden, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines[:1] + [MODEL_LINE] + lines[1:]))
    assert frontmatter_model(overridden), (
        "T59: the frontmatter reader does not report model: in a temporary copy"
    )
    assert not value_hits([overridden]), (
        "T59: the frontmatter control carries a configured value and confuses the two readers"
    )

    golden = os.path.join(str(FIXTURES), "pr-body")
    fixture_document = json.loads(read_bytes(os.path.join(golden, "ledger.json")).decode("utf-8"))
    for index, receipt in enumerate(fixture_document["receipts"]):
        record = receipt.get("decision")
        if record is None:
            continue
        assert record.get("source") == "response-file" and record.get("model") is None, (
            "T59: the fixture decision "
            + str(index + 1)
            + " carries the source "
            + repr(record.get("source"))
            + " and the model "
            + repr(record.get("model"))
        )
    model_lines = [
        line
        for line in read_bytes(os.path.join(golden, "body.md")).decode("utf-8").split("\n")
        if line.strip().startswith("model:")
    ]
    assert model_lines == ["  model: not recorded (response-file)"] * 3, (
        "T59: the versioned golden carries the model lines " + repr(model_lines)
    )


def test_the_documented_subcommands_are_exactly_the_parser_subcommands():
    """atelier artifact T60: the documented subcommands are exactly the parser subcommands"""
    documented = documented_commands(text_of(os.path.join(str(SKILL), "SKILL.md")))
    accepted = parser_commands(script("atelier_machine"))
    problems = compare(documented, accepted)
    assert not problems, "\n".join("T60: " + problem for problem in problems)

    mutants = (
        ("one documented command removed", documented[1:], accepted),
        ("one undocumented subcommand added", documented, accepted + [UNDOCUMENTED]),
    )
    for label, left, right in mutants:
        assert compare(left, right), "T60: the comparison stays green with " + label


def test_init_freezes_the_default_configuration_when_only_the_account_variables_are_set(
    run, tmp_path, monkeypatch
):
    """atelier state T106: init freezes the default configuration when only the account variables are set"""
    for name in NUMBERS:
        monkeypatch.delenv(name, raising=False)
    for name, value in ACCOUNT:
        monkeypatch.setenv(name, value)
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    request_path, run_dir = configuration_run(
        base,
        plan_bytes,
        head,
        run_id="run-default-config",
        ticket_id="T-106",
        title="default configuration",
        objective="freeze the four defaults at init",
        intent="only the account variables are set",
        seam="S5 configuration",
    )

    status, output, error = machine_init(run, run_dir, repo, request_path, plan_path)
    assert status == 0, (
        "T106: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    config_path = os.path.join(run_dir, "config.json")
    assert os.path.isfile(config_path), (
        "T106: init wrote no config.json and printed " + repr(output) + " and " + repr(error)
    )
    frozen = sealed_config(run_dir)
    assert frozen == DEFAULTS, "T106: the frozen configuration is " + repr(frozen)


def test_init_freezes_the_defaults_when_only_the_model_variable_is_set(run, tmp_path, monkeypatch):
    """atelier state T107: init freezes defaults when only SYSTEMONE_MODEL is set"""
    for name in CLEARED:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SYSTEMONE_MODEL", "fixture-account-model")
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    request_path, run_dir = configuration_run(
        base,
        plan_bytes,
        head,
        run_id="run-model-only-config",
        ticket_id="T-107",
        title="model-only configuration",
        objective="freeze the four defaults at init",
        intent="only the model is set",
        seam="S5 configuration",
    )

    status, output, error = machine_init(run, run_dir, repo, request_path, plan_path)
    assert status == 0, (
        "T107: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    config_path = os.path.join(run_dir, "config.json")
    assert os.path.isfile(config_path), (
        "T107: init wrote no config.json and printed " + repr(output) + " and " + repr(error)
    )
    frozen = sealed_config(run_dir)
    assert frozen == DEFAULTS, "T107: the frozen configuration is " + repr(frozen)


def test_init_always_freezes_the_configuration_including_with_an_empty_decision_environment(
    run, tmp_path, monkeypatch
):
    """atelier state T110: init always freezes the configuration, including with an empty decision environment"""
    for name in CLEARED:
        monkeypatch.delenv(name, raising=False)
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    request_path, run_dir = configuration_run(
        base,
        plan_bytes,
        head,
        run_id="run-empty-decision-environment",
        ticket_id="T-110",
        title="empty decision environment",
        objective="freeze the four code defaults at init",
        intent="the environment names no decision variable",
        seam="S5 configuration",
        operations=[{"kind": "commit", "operationId": "O-1", "message": "record the change"}],
    )

    status, output, error = machine_init(run, run_dir, repo, request_path, plan_path)
    assert status == 0, (
        "T110: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    config_path = os.path.join(run_dir, "config.json")
    assert os.path.isfile(config_path), (
        "T110: init wrote no config.json and printed " + repr(output) + " and " + repr(error)
    )
    frozen = sealed_config(run_dir)
    assert frozen == DEFAULTS, "T110: the frozen configuration is " + repr(frozen)


def test_the_base_url_and_the_key_each_turn_the_frozen_configuration_on(run, tmp_path, monkeypatch):
    """atelier state T111: the base URL and the key each turn the frozen configuration on"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    request_path, _ = configuration_run(
        base,
        plan_bytes,
        head,
        run_id="run-one-operand-config",
        ticket_id="T-111",
        title="one operand",
        objective="freeze the four values from one account variable",
        intent="the base URL alone and the key alone",
        seam="S5 configuration",
    )

    for label, name, value in SINGLE_VARIABLES:
        for cleared in CLEARED:
            monkeypatch.delenv(cleared, raising=False)
        monkeypatch.setenv(name, value)
        run_dir = os.path.join(base, "run-" + label)
        os.makedirs(run_dir)
        status, output, error = machine_init(run, run_dir, repo, request_path, plan_path)
        assert status == 0, (
            "T111: with the "
            + label
            + " init exited "
            + str(status)
            + " printing "
            + repr(output)
            + " and "
            + repr(error)
        )
        config_path = os.path.join(run_dir, "config.json")
        assert os.path.isfile(config_path), (
            "T111: with the "
            + label
            + " init wrote no config.json and printed "
            + repr(output)
            + " and "
            + repr(error)
        )
        frozen = sealed_config(run_dir)
        assert frozen == DEFAULTS, (
            "T111: with the " + label + " the frozen configuration is " + repr(frozen)
        )


def test_a_run_whose_configuration_was_frozen_at_init_reaches_its_baseline(run, tmp_path, monkeypatch):
    """atelier state T112: a run whose configuration was frozen at init reaches its baseline"""
    for name in NUMBERS:
        monkeypatch.delenv(name, raising=False)
    for name, value in ACCOUNT:
        monkeypatch.setenv(name, value)
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    request_path, run_dir = configuration_run(
        base,
        plan_bytes,
        head,
        run_id="run-frozen-configuration-baseline",
        ticket_id="T-112",
        title="baseline of a frozen run",
        objective="reach the baseline of a run whose configuration was frozen at init",
        intent="the frozen configuration is read and the baseline advances",
        seam="S5 baseline",
    )

    status, output, error = machine_init(run, run_dir, repo, request_path, plan_path)
    assert status == 0, (
        "T112: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    status, output, error = machine_run(
        run,
        run_dir,
        "coverage-decide",
        "--pass",
        "1",
        "--response-file",
        str(FIXTURES / "coverage-response-allow.json"),
        "--request-id",
        "C-1",
        "--expected-revision",
        "1",
    )
    assert status == 0, (
        "T112: the coverage of the run exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    status, output, error = machine_run(
        run, run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "2"
    )
    assert status == 0, (
        "T112: the baseline exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    assert document["state"] == "baselined", "T112: the baseline left " + repr(document["state"])


def test_an_empty_or_unparsable_numeric_decision_value_refuses_init_with_decision_invalid(
    run, tmp_path, monkeypatch
):
    """atelier state T113: an empty or unparsable numeric decision value refuses init with DECISION_INVALID"""
    base = str(tmp_path)
    repo, head = base_repo(base)
    plan_path, plan_bytes = approved_plan(base)
    request_path, _ = configuration_run(
        base,
        plan_bytes,
        head,
        run_id="run-unreadable-decision-value",
        ticket_id="T-113",
        title="unreadable decision value",
        objective="refuse a numeric decision value that init cannot read",
        intent="an empty numeric value and an unparsable threshold",
        seam="S5 configuration",
    )

    for position, (name, value, expected) in enumerate(OPERANDS):
        for cleared in CLEARED:
            monkeypatch.delenv(cleared, raising=False)
        monkeypatch.setenv(name, value)
        run_dir = os.path.join(base, "run-" + str(position) + "-" + name)
        os.makedirs(run_dir)
        status, output, error = machine_init(run, run_dir, repo, request_path, plan_path)
        label = "T113: with " + name + " = " + repr(value)
        assert status == 2, (
            label + " init exited " + str(status) + " printing " + repr(output) + " and " + repr(error)
        )
        assert refusal_code(output) == "DECISION_INVALID", (
            label + " init refused with " + repr(refusal_code(output))
        )
        assert refusal_detail(output) == expected, (
            label + " the refusal detail is " + repr(refusal_detail(output))
        )
        for written in ("config.json", "run.json"):
            assert not os.path.exists(os.path.join(run_dir, written)), label + " init wrote " + written

    for cleared in CLEARED:
        monkeypatch.delenv(cleared, raising=False)
    monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_PUSH", "0.80")
    run_dir = os.path.join(base, "run-accepted")
    os.makedirs(run_dir)
    status, output, error = machine_init(run, run_dir, repo, request_path, plan_path)
    assert status == 0, (
        "T113: with ATELIER_DECISION_THRESHOLD = "
        + repr("0.80")
        + " init exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error)
    )
    config_path = os.path.join(run_dir, "config.json")
    assert os.path.isfile(config_path), (
        "T113: with ATELIER_DECISION_THRESHOLD = "
        + repr("0.80")
        + " init wrote no config.json and printed "
        + repr(output)
        + " and "
        + repr(error)
    )
    with open(config_path, "rb") as handle:
        sealed = json.loads(handle.read().decode("utf-8"))
    assert sealed["config"]["thresholds"]["push"] == 0.8, (
        "T113: the frozen threshold is " + repr(sealed["config"].get("thresholds"))
    )
    assert os.path.isfile(os.path.join(run_dir, "run.json")), (
        "T113: with ATELIER_DECISION_THRESHOLD = " + repr("0.80") + " init wrote no run.json"
    )
