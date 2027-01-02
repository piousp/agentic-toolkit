"""Cases for the published artifact of pablo-atelier."""

import glob
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys

from atelier.helpers import FIXTURES, SCRIPTS, staged_plan
from atelier.test_contract import GOAL_ROWS, accepted_commands, command_table_problems
from atelier.test_state import approved_plan, base_repo, machine_run, refusal_code, write_json
from support.agent_docs import bullet, para
from support.paths import ROOT

SKILL = ROOT / "skills" / "coding" / "pablo-atelier"
# The case defines the two synthetic values T59 searches for, so it is the one file the scan leaves out.
CASE_FILE = "tests/atelier/test_artifact.py"
INDEX_ROW = "[`pablo-atelier`](./coding/pablo-atelier/SKILL.md)"
DATED = "## 2026-12-15"
ARTIFACT = "`skills/coding/pablo-atelier/"
CHANGELOG_ENTRY = re.compile(r"^- (`[^`]+`(?:, `[^`]+`| and `[^`]+`)*):\s+\S")
REPAIR = "### 10. Repair and the direct fix"
REVIEW_HEADING = "### 9. Review"
REPAIR_START_ROW = "| `M repair-start"
CATALOG_SKILLS = ("pablo-atelier", "pablo-refactor")
CHANGELOG_SELF = "CHANGELOG.md"
REFACTOR_NEEDLES = (
    "refactor-open",
    "candidates.json",
    "refactor-decide",
    "refactor-plan",
    "staging/fix/manifest.json",
    "ATELIER_DECISION_THRESHOLD_REFACTOR",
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
MULTI_REPO_DOCUMENTS = (
    "SKILL.md",
    "README.md",
    "references/sequence.md",
    "references/commands.md",
    "references/refusals.md",
)
# The one home of every multi-repository rule of the runbook, and the documents that link it.
MULTI_REPO_HOMES = (
    ("the workspaces list", ("`workspaces`", "baseCommit"), "references/commands.md"),
    ("the step's repository", ("`repo`", "allowedPaths"), "references/commands.md"),
    ("the per-repository guard", ("guard", "each repository"), "references/sequence.md"),
    ("the per-repository commit", ("commit", "registered branch"), "references/sequence.md"),
    (
        "the per-repository verify",
        ("verify", "every declared repository"),
        "references/sequence.md",
    ),
    ("the per-repository refactor", ("refactor", "ranges"), "references/sequence.md"),
    ("the per-repository review", ("review", "targets"), "references/sequence.md"),
)
MULTI_REPO_HOME_LINKS = (
    (
        "references/commands.md",
        ("SKILL.md", "README.md", "references/refusals.md", "references/sequence.md"),
    ),
    ("references/sequence.md", ("SKILL.md", "README.md", "references/refusals.md")),
)
MULTI_REPO_RULES = (
    ("the workspaces list", ("`workspaces`", "baseCommit")),
    ("the step's repository", ("`repo`", "allowedPaths")),
    ("the per-repository guard", ("guard", "each repository")),
    ("the per-repository commit", ("commit", "registered branch")),
    ("the per-repository verify", ("verify", "every declared repository")),
    ("the per-repository refactor", ("refactor", "ranges")),
    ("the per-repository review", ("review", "targets")),
)
MULTI_REPO_RETIRED = (
    "one branch",
    "schema-3",
    "`workspace`:",
    "`schemaVersion` exactly `3`",
    "manifest is exactly `schemaVersion` 3",
    "the branch must be the one the repository is on",
)
MULTI_REPO_FLAGS = (
    ("init", ("--repo DIR", "[--repo DIR ...]")),
    ("step-close", ("--step N",)),
    ("review-record", ("--work DIR", "[--work DIR ...]")),
)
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


def range_entry_lines(base):
    """The changelog lines the range merge-base(base, HEAD)..working tree adds, or None."""
    merged = subprocess.run(
        ["git", "-C", str(ROOT), "merge-base", base, "HEAD"], capture_output=True, text=True
    )
    if merged.returncode != 0:
        return None
    added = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "-U0", merged.stdout.strip(), "--", CHANGELOG_SELF],
        capture_output=True,
        text=True,
    )
    if added.returncode != 0:
        return None
    return [line[1:] for line in added.stdout.split("\n") if line.startswith("+")]


def changelog_range_problems(entries, changed):
    """One line per changed path that no changelog entry added in the range names."""
    check_changelog = script_module("check_changelog")
    recorded = set()
    for line in entries:
        entry = check_changelog.ENTRY_RE.match(line)
        if entry:
            recorded.update(token[1:-1] for token in re.findall(r"`[^`]+`", entry.group(1)))
    return [
        "no entry added in the range names the changed path " + path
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


def guard_union_problems(sequence_text, runbook_text, guide_text):
    """One line per way the guard union rule loses its home in the sequence or a link to it."""
    problems = []
    if GUARD_UNION_RULE not in flat(sequence_text):
        problems.append(
            "references/sequence.md does not state the rule the guard measures an attempt by"
        )
    for name, text in (("SKILL.md", runbook_text), ("README.md", guide_text)):
        if rule_home_link(name, "references/sequence.md") not in flat(text):
            problems.append(name + " links no references/sequence.md for the guard rule")
    return problems


def repair_refusal_problems(sequence_text, commands_text):
    """One line per way the repair section or the repair-start row breaks the widening refusal."""
    problems = []
    if REPAIR not in sequence_text:
        return ["references/sequence.md carries no " + REPAIR + " section"]
    body = repair_section(sequence_text)
    if "widen" not in body:
        problems.append("the repair section states no widening refusal")
    else:
        at = body.index("widen")
        clause = body[at:body.index(".", at)]
        if "TICKET_OUTSIDE_GOAL" not in clause:
            problems.append("the widening clause names no TICKET_OUTSIDE_GOAL: " + clause)
        if "TICKET_INVALID" in clause:
            problems.append("the widening clause names TICKET_INVALID: " + clause)
    rows = command_rows(commands_text)
    if len(rows) != 1:
        problems.append(
            "references/commands.md carries " + str(len(rows)) + " repair-start command rows"
        )
    elif "resolvedFindings" not in rows[0]:
        problems.append("the repair-start row names no resolvedFindings: " + rows[0])
    return problems


def refactor_contract_problems(skill_text, sequence_text, reference_texts):
    """One line per way the runbook and its references fail to publish the refactor stage and the two passes."""
    problems = []
    body = flat(" ".join([skill_text, sequence_text] + list(reference_texts)))
    for needle in REFACTOR_NEEDLES:
        if flat(needle) not in body:
            problems.append("the runbook does not publish " + repr(needle))
    for retired in RETIRED_PROHIBITIONS:
        if retired in body:
            problems.append("the runbook still states " + repr(retired))
    review = section(sequence_text, REVIEW_HEADING)
    if "refactor stage" not in review:
        problems.append("the review section does not name the refactor stage it waits for")
    if "two passes" not in review:
        problems.append("the review section does not name the two passes of the review")
    return problems


def command_rows(text):
    """The repair-start command rows of a document, whitespace collapsed."""
    return [flat(line) for line in text.split("\n") if flat(line).startswith(REPAIR_START_ROW)]


def multi_repository_problems(documents):
    """One line per way a runbook document fails to state the multi-repository contract."""
    problems = []
    for name, text in sorted(documents.items()):
        body = flat(text)
        for rule, needles in MULTI_REPO_RULES:
            missing = [needle for needle in needles if needle not in body]
            if missing:
                problems.append(name + " does not state " + rule + ": missing " + repr(missing))
        for retired in MULTI_REPO_RETIRED:
            if retired in body:
                problems.append(name + " still states " + repr(retired))
    return problems


def sentences(text):
    """The sentences of a markdown document, whitespace collapsed."""
    return [part for part in re.split(r"(?<=[.;])\s+", flat(text)) if part]


SINGLE_RULE_HOMES = (
    (
        "the per-repository rule of an operation, the body and the review",
        "keeps one guard, one gate and one publication per repository",
        "references/refusals.md",
        (
            "SKILL.md",
            "README.md",
            "references/commands.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/sequence.md",
        ),
    ),
    (
        "the shape of a workspaces entry",
        "`{repo, branch, baseCommit}`",
        "references/commands.md",
        (
            "SKILL.md",
            "README.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/refusals.md",
            "references/sequence.md",
        ),
    ),
    (
        "a committed step of several repositories",
        "counts as committed only when every repository its paths name carries",
        "references/sequence.md",
        (
            "SKILL.md",
            "README.md",
            "references/commands.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/refusals.md",
        ),
    ),
    (
        "the three run authority labels",
        "**Approved run:**",
        "SKILL.md",
        (
            "README.md",
            "references/commands.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/refusals.md",
            "references/sequence.md",
        ),
    ),
    (
        "the one table of commands",
        "| Command | Kind | What it does |",
        "references/commands.md",
        (
            "SKILL.md",
            "README.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/refusals.md",
            "references/sequence.md",
        ),
    ),
    (
        "the table of sealed staging paths",
        "| Artifact | Sealed path |",
        "references/sequence.md",
        (
            "SKILL.md",
            "README.md",
            "references/commands.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/refusals.md",
        ),
    ),
    (
        "the table of actions by refusal code",
        "| Code | Action |",
        "references/refusals.md",
        (
            "SKILL.md",
            "README.md",
            "references/commands.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/sequence.md",
        ),
    ),
    (
        "the vote aggregation of the decision seat",
        "two `allow` votes authorize even when both stay under it",
        "references/decision-seat.md",
        (
            "SKILL.md",
            "README.md",
            "references/commands.md",
            "references/configuration.md",
            "references/operations.md",
            "references/refusals.md",
            "references/sequence.md",
        ),
    ),
    (
        "the guard of each operation kind",
        "## Guards per kind",
        "references/operations.md",
        (
            "SKILL.md",
            "README.md",
            "references/commands.md",
            "references/configuration.md",
            "references/decision-seat.md",
            "references/refusals.md",
            "references/sequence.md",
        ),
    ),
    (
        "the names of the decision environment",
        "ATELIER_DECISION_THRESHOLD_PLAN",
        "references/configuration.md",
        (
            "SKILL.md",
            "README.md",
            "references/commands.md",
            "references/decision-seat.md",
            "references/operations.md",
            "references/refusals.md",
            "references/sequence.md",
        ),
    ),
)


def multi_repository_home_problems(documents):
    """One line per way a multi-repository rule leaves its home, a link to it is lost or a retired phrase returns."""
    problems = []
    for rule, needles, home in MULTI_REPO_HOMES:
        missing = [needle for needle in needles if needle not in flat(documents[home])]
        if missing:
            problems.append(home + " does not state " + rule + ": missing " + repr(missing))
    for home, linked in MULTI_REPO_HOME_LINKS:
        for name in linked:
            if rule_home_link(name, home) not in flat(documents[name]):
                problems.append(name + " links no " + home)
    for name, text in sorted(documents.items()):
        body = flat(text)
        for retired in MULTI_REPO_RETIRED:
            if retired in body:
                problems.append(name + " still states " + repr(retired))
    return problems


def skill_documents():
    """The text of every published document of the skill, keyed by its path inside the skill directory."""
    names = ["SKILL.md", "README.md"]
    names += sorted(
        os.path.relpath(path, str(SKILL)).replace(os.sep, "/")
        for path in glob.glob(os.path.join(str(SKILL), "references", "*.md"))
    )
    return {name: text_of(os.path.join(str(SKILL), name)) for name in names}


def rule_home_link(name, home):
    """The markdown link target a document at `name` writes to reach the rule document `home`."""
    return "](" + os.path.relpath(home, os.path.dirname(name) or ".") + ")"


def rule_home_link_forms(name, home):
    """The markdown link targets a document at `name` writes to reach the rule document `home`."""
    forms = [rule_home_link(name, home)]
    if os.path.dirname(name) == os.path.dirname(home):
        forms.append("](" + os.path.join(".", home).replace(os.sep, "/") + ")")
    return tuple(forms)


def single_rule_home_problems(documents):
    """One line per way a script-imposed rule loses its one home among the skill documents."""
    problems = []
    for rule, needle, home, linked in SINGLE_RULE_HOMES:
        houses = sorted(name for name, text in documents.items() if needle in flat(text))
        if houses != [home]:
            problems.append(
                rule + " is stated in " + repr(houses) + " instead of only " + repr(home)
            )
        unlinked = sorted(name for name in documents if name != home and name not in linked)
        if unlinked:
            problems.append(rule + " requires no link from " + repr(unlinked))
        for name in linked:
            forms = rule_home_link_forms(name, home)
            if not any(form in flat(documents[name]) for form in forms):
                problems.append(name + " links no " + home + " for " + rule)
    return problems


def command_cell(text, name):
    """The command cell of the table row of the subcommand `name`, or None without one."""
    for line in text.split("\n"):
        columns = re.split(r"(?<!\\)\|", line)
        if not line.startswith("|") or len(columns) <= 2:
            continue
        found = COMMAND_ROW.search(columns[1])
        if found and found.group(1) == name:
            return flat(columns[1])
    return None


def multi_repository_flag_problems(name, text):
    """One line per multi-repository flag the command rows of `text` fail to carry."""
    problems = []
    for command, needles in MULTI_REPO_FLAGS:
        cell = command_cell(text, command)
        if cell is None:
            problems.append(name + " documents no command row for " + command)
            continue
        missing = [needle for needle in needles if needle not in cell]
        if missing:
            problems.append(name + " row of " + command + " misses " + repr(missing) + ": " + cell)
    return problems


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


def configuration_manifest(plan_bytes, head, *, run_id, operations=()):
    """The run request a configuration case seals: one approved plan bound to one goal, one step and one workspace."""
    goal_bytes = configuration_goal().encode("utf-8")
    return {
        "schemaVersion": 4,
        "runId": run_id,
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "goalSha256": hashlib.sha256(goal_bytes).hexdigest(),
        },
        "steps": [
            {
                "repo": "repo",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
                "contextPaths": [],
            }
        ],
        "workspaces": [{"repo": "repo", "branch": "run-branch", "baseCommit": head}],
        "planQuestions": ["Q-1"],
        "operations": list(operations),
    }


def machine_init(run, run_dir, repo, request_path, plan_path):
    """Run one init of a configuration case over the plan staged in its run directory."""
    with open(plan_path, "rb") as handle:
        plan = handle.read()
    return machine_run(
        run,
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        staged_plan(run_dir, plan),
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
        "**Irreversible operations in a run:**",
        "**Run staging writes:**",
        "code-implementer",
        "mode: tdd",
        "seam confirmed:",
        "code-planner",
        "analyst",
        "code-review",
        "status [--json]",
        "init",
        "baseline",
        "plan-decide",
        "implement-start",
        "step-close",
        "refactor-open",
        "refactor-decide",
        "refactor-plan",
        "review-start",
        "review-record",
        "repair-open",
        "repair-start",
        "verify",
        "complete",
        "operation-open",
        "operation-decide",
        "operation-execute",
        "decision-analyst",
        "SYSTEMONE_BASE_URL",
        "SYSTEMONE_API_KEY",
        "SYSTEMONE_MODEL",
        "ATELIER_DECISION_THRESHOLD_REFACTOR",
        "ATELIER_DECISION_STATE_BYTES",
        "ATELIER_DECISION_STATE_BYTES_SECOND",
        "ATELIER_DECISION_TIMEOUT_SECONDS",
        "the three names of the account carry no default",
        "config.json",
        "DECISION_PENDING",
        "CONFIRMATION_DENIED",
        "MODEL_UNAVAILABLE",
        "MODEL_OUTPUT_INVALID",
        "ATTEMPT_BUDGET_EXHAUSTED",
        "RUN_COMPLETED",
        "REVIEW_BLOCKED",
        "INVALID_TRANSITION",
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

    # The run authority lives in the skill: its body names no harness prompt.
    flat_body = " ".join(skill_text.split())
    for absent in ("harness/PROMPT.md", "harness/PROMPT.es.md"):
        assert absent not in flat_body, "T57: SKILL.md still names " + repr(absent)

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
        "references/commands.md",
        "references/decision-seat.md",
        "references/operations.md",
        "references/refusals.md",
        "references/sequence.md",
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
    problems = plan_unit_problems("SKILL.md", text_of(os.path.join(str(SKILL), "SKILL.md")))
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
    name = "SKILL.md"
    text = text_of(os.path.join(str(SKILL), name))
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


def command_problems(name, text):
    """One line per way the command table of the document at `name` fails to describe the sealed contract."""
    problems = []
    cells = command_cells(text)
    documented = (
        ("an init that reads the goal file", any("init" in c and "--goal FILE" in c for c in cells)),
        ("the coverage decision", any("coverage-decide" in c for c in cells)),
        (
            "the coverage scope of the analyst",
            any("decision-analyst" in c and "coverage" in c for c in cells),
        ),
    )
    for what, present in documented:
        if not present:
            problems.append(name + " does not document " + what)
    if any("decision-human" in c for c in cells):
        problems.append(name + " still documents the retired decision-human row")
    problems += retired_contract_problems(name, text)
    return problems


REPLACED_CONTRACT = ("approval mark", "approval field", "schemaVersion` exactly `1")


def retired_contract_problems(name, text):
    """One line per replaced phrase of the old contract the document still describes."""
    body = flat(text)
    return [name + " still describes " + repr(gone) for gone in REPLACED_CONTRACT if gone in body]


def goal_contract_problems(name, text):
    """One line per goal needle the document fails to carry."""
    problems = []
    body = flat(text)
    if "goal.md" not in body:
        problems.append(name + " does not document the goal file")
    if "goalSha256" not in body.replace("`", ""):
        problems.append(name + " does not document the sealed goal hash")
    return problems


def test_the_published_artifacts_describe_only_the_new_contract():
    """atelier artifact T195: the command table and the runbook describe only the new contract"""
    commands_text = text_of(os.path.join(str(SKILL), "references", "commands.md"))
    skill_text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    problems = command_problems("references/commands.md", commands_text)
    problems += goal_contract_problems("references/commands.md", commands_text)
    problems += retired_contract_problems("references/commands.md", commands_text)
    problems += retired_contract_problems("SKILL.md", skill_text)
    if "goal.md" not in flat(skill_text):
        problems.append("SKILL.md does not document the goal file")
    assert not problems, "\n".join("T195: " + problem for problem in problems)

    mutants = (
        (
            "the init row without the goal file flag",
            command_problems(
                "references/commands.md", commands_text.replace("--goal FILE", "--goal ARG")
            ),
        ),
        (
            "the retired decision-human row restored",
            command_problems(
                "references/commands.md",
                commands_text
                + "\n| `M decision-human --scope coverage` | writer | ask a person |\n",
            ),
        ),
        (
            "the analyst row without the coverage scope",
            command_problems(
                "references/commands.md",
                commands_text.replace(
                    "decision-analyst --scope plan\\|operation\\|coverage\\|refactor",
                    "decision-analyst --scope plan",
                ),
            ),
        ),
        (
            "the replaced contract described",
            retired_contract_problems(
                "a-mutant",
                "One run is one approved plan. It reads `goal.md`, and the manifest carries "
                "`schemaVersion` exactly `1` with an approval mark beside the plan hash.",
            ),
        ),
    )
    for label, found in mutants:
        assert found, "T195: the check stays green with " + label


def test_the_runbook_publishes_the_refactor_stage_and_the_two_pass_review():
    """atelier artifact T298: the sequence publishes the refactor stage and the review in two passes"""
    skill_text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    sequence_text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    reference_texts = [
        text_of(path) for path in sorted(glob.glob(os.path.join(str(SKILL), "references", "*.md")))
    ]
    problems = refactor_contract_problems(skill_text, sequence_text, reference_texts)
    assert not problems, "\n".join("T298: " + problem for problem in problems)

    mutants = (
        (
            "the refactor-selection command removed",
            skill_text.replace("refactor-decide", "decide"),
            sequence_text.replace("refactor-decide", "decide"),
            [text.replace("refactor-decide", "decide") for text in reference_texts],
        ),
        (
            "the retired prohibition restored",
            skill_text + "\n[DO NOT] open a refactor lane.\n",
            sequence_text,
            reference_texts,
        ),
        (
            "the review section without the refactor stage",
            skill_text,
            sequence_text.replace("refactor stage", "stage"),
            reference_texts,
        ),
        (
            "the review section without the two passes",
            skill_text,
            sequence_text.replace("in at most two passes", "once"),
            reference_texts,
        ),
    )
    original = (skill_text, sequence_text, tuple(reference_texts))
    for label, mutated_skill, mutated_sequence, mutated_references in mutants:
        assert (mutated_skill, mutated_sequence, tuple(mutated_references)) != original, (
            "T298: the mutant " + label + " changes nothing"
        )
        assert refactor_contract_problems(mutated_skill, mutated_sequence, mutated_references), (
            "T298: the check stays green with " + label
        )


def test_the_catalog_and_the_changelog_name_every_changed_path_of_the_new_contract():
    """atelier artifact T299: the catalog and the changelog describe the new contract and name every changed path"""
    index = text_of(os.path.join(str(ROOT), "skills", "README.md"))

    problems = catalog_mismatches(index)
    base = range_base()
    assert base is not None, "T299: the repository carries no ref to read the changed range from"
    changed = range_changed_paths(base)
    assert changed is not None, "T299: the range of " + base + " cannot be read"
    entries = range_entry_lines(base)
    assert entries is not None, "T299: the range of " + base + " cannot be read"
    problems += changelog_range_problems(entries, changed)
    assert not problems, "\n".join("T299: " + problem for problem in problems)

    mutants = (
        (
            "the catalog row of a published skill removed",
            catalog_mismatches(without_row(index, "pablo-atelier")),
        ),
        (
            "a changed path no entry names",
            changelog_range_problems(entries, changed + ["notes/unrecorded.md"]),
        ),
        (
            "a changed path named only in the description of an entry",
            changelog_range_problems(
                ["- `notes/other.md`: mentions `notes/unrecorded.md` in its description."],
                ["notes/unrecorded.md"],
            ),
        ),
    )
    for label, found in mutants:
        assert found, "T299: the check stays green with " + label


def test_the_runbook_states_the_multi_repository_contract_of_a_run():
    """atelier artifact T30: each multi-repository rule lives in its one home and the other documents link it"""
    documents = {
        name: text_of(os.path.join(str(SKILL), name)) for name in MULTI_REPO_DOCUMENTS
    }
    problems = multi_repository_home_problems(documents)
    assert not problems, "\n".join("T30: " + problem for problem in problems)

    skill_text = documents["SKILL.md"]
    commands_text = documents["references/commands.md"]
    sequence_text = documents["references/sequence.md"]
    refusals_text = documents["references/refusals.md"]
    mutants = (
        (
            "the workspaces rule absent from its home",
            {**documents, "references/commands.md": commands_text.replace("`workspaces`", "the repositories")},
        ),
        (
            "the retired single-repository phrase restored",
            {**documents, "SKILL.md": skill_text + "\nThe run holds one branch.\n"},
        ),
        (
            "the per-repository refactor needle removed",
            {**documents, "references/sequence.md": sequence_text.replace("ranges", "rows")},
        ),
        (
            "the link to the commit rule home removed",
            {**documents, "references/refusals.md": refusals_text.replace("](sequence.md)", "")},
        ),
    )
    for label, mutated in mutants:
        assert mutated != documents, "T30: the mutant " + label + " changes nothing"
        assert multi_repository_home_problems(mutated), "T30: the check stays green with " + label


def test_each_script_imposed_rule_has_one_home_among_the_skill_documents():
    """atelier artifact T27: each script-imposed rule has one home in the skill documents"""
    documents = skill_documents()
    problems = single_rule_home_problems(documents)
    assert not problems, "\n".join("T27: " + problem for problem in problems)

    readme_text = documents["README.md"]
    commands_text = documents["references/commands.md"]
    sequence_text = documents["references/sequence.md"]
    configuration_text = documents["references/configuration.md"]
    mutants = (
        (
            "the per-repository rule repeated in a second document",
            {
                **documents,
                "README.md": readme_text
                + "\nThe run keeps one guard, one gate and one publication per repository.\n",
            },
        ),
        (
            "the workspaces shape repeated in the runbook",
            {
                **documents,
                "SKILL.md": documents["SKILL.md"]
                + "\nEach workspace is a `{repo, branch, baseCommit}` row.\n",
            },
        ),
        (
            "the commit rule deleted from its home",
            {
                **documents,
                "references/sequence.md": sequence_text.replace(
                    "counts as committed only when every repository its paths name carries",
                    "is committed once its paths are committed",
                ),
            },
        ),
        (
            "the link to the rule home removed from the guide",
            {**documents, "README.md": readme_text.replace("](references/refusals.md)", "")},
        ),
        (
            "an authority label repeated in the guide",
            {**documents, "README.md": readme_text + "\n**Approved run:** the skill declares it.\n"},
        ),
        (
            "the link to the decision seat removed from the sequence",
            {**documents, "references/sequence.md": sequence_text.replace("](decision-seat.md)", "")},
        ),
        (
            "the link to the skill home removed from the guide",
            {**documents, "README.md": readme_text.replace("](./SKILL.md)", "")},
        ),
        (
            "the link to the skill home removed from the sequence",
            {**documents, "references/sequence.md": sequence_text.replace("](../SKILL.md)", "")},
        ),
        (
            "the link to the operations removed from the command reference",
            {**documents, "references/commands.md": commands_text.replace("](operations.md)", "")},
        ),
        (
            "the link to the command reference removed from the configuration",
            {
                **documents,
                "references/configuration.md": configuration_text.replace("](commands.md)", ""),
            },
        ),
    )
    for label, mutated in mutants:
        assert mutated != documents, "T27: the mutant " + label + " changes nothing"
        assert single_rule_home_problems(mutated), "T27: the check stays green with " + label


def test_the_command_rows_name_the_multi_repository_flags():
    """atelier artifact T31: the command rows of references/commands.md name the multi-repository flags"""
    name = "references/commands.md"
    commands_text = text_of(os.path.join(str(SKILL), name))
    problems = multi_repository_flag_problems(name, commands_text)
    assert not problems, "\n".join("T31: " + problem for problem in problems)

    mutants = (
        (
            "the repeated init flag removed",
            commands_text.replace("[--repo DIR ...]", "--repo DIR"),
        ),
        (
            "the close step flag removed",
            commands_text.replace("--step N", "STEP"),
        ),
        (
            "the repeated review work flag removed",
            commands_text.replace("[--work DIR ...]", ""),
        ),
        (
            "the close step flag removed from its row",
            commands_text.replace("M step-close [--step N]", "M step-close"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != commands_text, "T31: the mutant " + label + " changes nothing"
        found = multi_repository_flag_problems(name, mutated)
        assert found, "T31: the check stays green with " + label


def test_the_runbook_states_the_guard_measures_the_attempt_against_the_union_of_its_sealed_steps():
    """atelier artifact T263: the sequence states the guard measures the attempt against the union of its sealed steps and the other documents link it"""
    sequence = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    guide = text_of(os.path.join(str(SKILL), "README.md"))
    runbook = text_of(os.path.join(str(SKILL), "SKILL.md"))
    problems = guard_union_problems(sequence, runbook, guide)
    assert not problems, "\n".join("T263: " + problem for problem in problems)

    mutants = (
        (
            "the rule absent from the sequence",
            (sequence.replace(GUARD_UNION_RULE, "the paths of the attempt"), runbook, guide),
        ),
        (
            "the link removed from the runbook",
            (sequence, runbook.replace("](references/sequence.md)", ""), guide),
        ),
        (
            "the link removed from the guide",
            (sequence, runbook, guide.replace("](references/sequence.md)", "")),
        ),
    )
    for label, mutated in mutants:
        assert mutated != (sequence, runbook, guide), "T263: the mutant " + label + " changes nothing"
        assert guard_union_problems(*mutated), "T263: the check stays green with " + label


def test_the_runbook_pairs_the_widening_refusal_with_ticket_outside_goal_and_both_rows_name_resolved_findings():
    """atelier artifact T140: the repair section of the sequence pairs the widening refusal with TICKET_OUTSIDE_GOAL and the repair-start row of the command table names resolvedFindings"""
    sequence_text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    commands_text = text_of(os.path.join(str(SKILL), "references", "commands.md"))
    problems = repair_refusal_problems(sequence_text, commands_text)
    assert not problems, "\n".join("T140: " + problem for problem in problems)

    mutants = (
        (
            "the widening clause naming TICKET_INVALID",
            (
                sequence_text.replace(
                    "refused with `TICKET_OUTSIDE_GOAL` and the paths that left it",
                    "refused with `TICKET_INVALID` and the paths that left it",
                ),
                commands_text,
            ),
        ),
        (
            "the repair-start row without resolvedFindings",
            (sequence_text, commands_text.replace("`resolvedFindings`", "the findings")),
        ),
        (
            "a second repair-start row",
            (
                sequence_text,
                commands_text
                + "\n| `M repair-start --plan FILE` | writer | a second repair-start row |\n",
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != (sequence_text, commands_text), "T140: the mutant " + label + " changes nothing"
        assert repair_refusal_problems(*mutated), "T140: the check stays green with " + label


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
    golden_body = read_bytes(os.path.join(golden, "body.md")).decode("utf-8")
    model_lines = [line for line in golden_body.split("\n") if line.strip().startswith("model:")]
    assert model_lines == [], (
        "T59: the versioned golden carries the model lines " + repr(model_lines)
    )
    assert "not recorded" not in golden_body, (
        "T59: the versioned golden names a decision of the seat: " + repr(golden_body)
    )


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
        operations=[{"kind": "delete", "operationId": "O-1", "paths": ["notes.txt"]}],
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


ATELIER_MASTER = ROOT / "agents" / "general" / "atelier-master" / "AGENT.md"
ATELIER_MASTER_SKILLS = ("pablo-atelier", "pablo-code-review", "pablo-refactor", "find-pi-session")
ATELIER_MASTER_TOOLS = (
    "read",
    "write",
    "edit",
    "bash",
    "codemode",
    "subagent",
    "subagent_job",
    "advisor",
    "mcp__*",
)
ATELIER_PUBLICATION_ORDER = ("verify", "push", "pr-body", "open-pr")
ATELIER_NO_PUBLICATION_CLOSE = "declares no publication closes with `M complete` from `verified`"
ATELIER_TASK_CLASSES = (
    "goal definition",
    "state reading and script runs",
    "plan approval",
    "dispatch",
    "decision settlement",
    "report",
)
ATELIER_THINKING_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")
ATELIER_THINKING_HEADER = "| task | thinking |"


def atelier_master_text():
    """The text of the atelier-master agent, or an assertion when the file is absent."""
    assert os.path.isfile(str(ATELIER_MASTER)), (
        "TS-A: the agent file is missing: " + str(ATELIER_MASTER)
    )
    return text_of(str(ATELIER_MASTER))


def atelier_master_fields():
    """The frontmatter fields of the atelier-master agent, or an assertion when it does not parse."""
    fields, error = check_repo_module().parse_frontmatter(atelier_master_text())
    assert error is None, "atelier-master: the frontmatter does not parse: " + str(error)
    return fields if isinstance(fields, dict) else {}


def test_the_atelier_master_declares_the_full_tool_set_and_no_capability_override():
    """atelier master T1: the atelier-master declares the full coordinator tool set and no capability override"""
    fields = atelier_master_fields()
    declared = check_repo_module().split_list(fields.get("tools", ""))
    for tool in ATELIER_MASTER_TOOLS:
        assert tool in declared, (
            "T1: the frontmatter declares no tool " + repr(tool) + " in " + repr(declared)
        )
    for absent in ("model", "timeoutMs", "maxTurns", "disallowedTools"):
        assert absent not in fields, (
            "T1: the frontmatter overrides " + absent + " with " + repr(fields.get(absent))
        )
    for name, value in (
        ("systemPromptMode", "replace"),
        ("inheritProjectContext", "false"),
        ("inheritSkills", "true"),
    ):
        assert fields.get(name) == value, (
            "T1: the frontmatter carries " + name + " = " + repr(fields.get(name))
        )


def test_the_atelier_master_declares_exactly_the_four_published_skills():
    """atelier master T2: the atelier-master declares exactly the four published skills"""
    check_repo = check_repo_module()
    declared = check_repo.split_list(atelier_master_fields().get("skills", ""))
    assert declared == list(ATELIER_MASTER_SKILLS), "T2: the declared skills are " + repr(declared)
    published = {}
    for path in glob.glob(os.path.join(str(ROOT), "skills", "*", "*", "SKILL.md")):
        parsed, broken = check_repo.parse_frontmatter(text_of(path))
        if broken is None and isinstance(parsed, dict):
            published[parsed.get("name")] = path
    for dependency in declared:
        assert dependency in published, (
            "T2: the declared skill " + dependency + " is not published by this repository"
        )


def test_the_atelier_master_names_each_declared_dependency_in_its_description():
    """atelier master T3: the atelier-master names each declared dependency in its description"""
    description = atelier_master_fields().get("description", "")
    for dependency in ATELIER_MASTER_SKILLS:
        assert dependency in description, (
            "T3: the description does not name the declared skill " + dependency
        )


def test_the_atelier_master_asks_its_launcher_by_callback():
    """atelier master T4: the atelier-master asks its launcher by callback"""
    body = flat(atelier_master_text())
    for needle in ("subagent_callback", "One question per call"):
        assert needle in body, "T4: the agent does not carry " + repr(needle)
    assert "timeoutMs: 600000" not in body, (
        "T4: the agent still overrides the callback timeout"
    )


def thinking_rows(text):
    """The cells of each row of the thinking table of the agent, or [] without one."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if line.strip() != ATELIER_THINKING_HEADER:
            continue
        rows = []
        for candidate in lines[index + 2:]:
            if not candidate.strip().startswith("|"):
                break
            rows.append([cell.strip() for cell in candidate.strip().strip("|").split("|")])
        return rows
    return []


def thinking_row_task(line):
    """The task cell of a two-cell row of the thinking table of `line`, or None without one."""
    if not line.startswith("| "):
        return None
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return cells[0] if len(cells) == 2 else None


def rewrite_thinking_row(text, task, level):
    """The text of the agent with the thinking row of `task` rewritten to `level`."""
    rows = []
    for line in text.split("\n"):
        if thinking_row_task(line) == task:
            rows.append("| " + task + " | " + level + " |" if level else "| " + task + " |")
        else:
            rows.append(line)
    return "\n".join(rows)


def without_thinking_row(text, task):
    """The text of the agent without the thinking row of `task`."""
    return "\n".join(
        line for line in text.split("\n") if thinking_row_task(line) != task
    )


def thinking_table_problems(text):
    """One line per way the thinking table of the agent fails to give each task its level."""
    problems = []
    fields, error = check_repo_module().parse_frontmatter(text)
    if error is not None or not isinstance(fields, dict):
        problems.append("the frontmatter does not parse: " + str(error))
    elif "thinking" in fields:
        problems.append(
            "the frontmatter carries the uniform thinking " + repr(fields.get("thinking"))
        )
    rows = thinking_rows(text)
    if not rows:
        problems.append("the agent carries no " + repr(ATELIER_THINKING_HEADER) + " table")
    tasks = []
    for cells in rows:
        if len(cells) != 2:
            problems.append("the table row " + repr(cells) + " is not one task and one level")
            continue
        task, level = cells
        tasks.append(task)
        if task not in ATELIER_TASK_CLASSES:
            problems.append(
                "the table declares the task " + repr(task) + " outside the task classes"
            )
        elif level not in ATELIER_THINKING_LEVELS:
            problems.append(
                "the task "
                + repr(task)
                + " declares the thinking "
                + repr(level)
                + " outside the closed set "
                + repr(list(ATELIER_THINKING_LEVELS))
            )
    for task in ATELIER_TASK_CLASSES:
        if task not in tasks:
            problems.append("the table gives no thinking level to the task " + repr(task))
    return problems


def test_the_atelier_master_declares_a_thinking_level_per_task():
    """atelier artifact T28: the atelier-master declares a thinking level per task"""
    text = atelier_master_text()
    problems = thinking_table_problems(text)
    assert not problems, "\n".join("T28: " + problem for problem in problems)

    mutants = (
        (
            "the uniform frontmatter thinking restored",
            text.replace(
                "systemPromptMode: replace", "systemPromptMode: replace\nthinking: medium", 1
            ),
        ),
        (
            "a task left without a level",
            rewrite_thinking_row(text, "report", ""),
        ),
        (
            "a level outside the closed set",
            rewrite_thinking_row(text, "dispatch", "unlimited"),
        ),
        (
            "a task class dropped from the table",
            without_thinking_row(text, "plan approval"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T28: the mutant " + label + " changes nothing"
        assert thinking_table_problems(mutated), "T28: the check stays green with " + label


def thinking_levels(text):
    """The thinking level of each row of the thinking table of the agent."""
    return [cells[1] for cells in thinking_rows(text) if len(cells) == 2]


def uniform_thinking_problems(text):
    """One line per way the thinking table of the agent gives the same level to every task."""
    levels = set(thinking_levels(text))
    if len(levels) < 2:
        return ["the thinking table declares " + repr(sorted(levels)) + " for every task"]
    return []


def test_the_task_thinking_levels_of_the_atelier_master_are_not_uniform():
    """atelier artifact T29: the per-task thinking levels are not uniform"""
    text = atelier_master_text()
    problems = uniform_thinking_problems(text)
    assert not problems, "\n".join("T29: " + problem for problem in problems)

    uniform = text
    for task in ATELIER_TASK_CLASSES:
        uniform = rewrite_thinking_row(uniform, task, "medium")
    assert uniform != text, "T29: the mutant of a uniform table changes nothing"
    assert uniform_thinking_problems(uniform), "T29: the check stays green with a uniform table"


def publication_order_problems(text):
    """One line per way `text` fails to verify, publish and close in that order."""
    body = flat(text)
    position = 0
    for token in ATELIER_PUBLICATION_ORDER:
        found = body.find(token, position)
        if found < 0:
            return ["the runbook does not carry " + repr(token) + " after the token before it"]
        position = found + len(token)
    if ATELIER_NO_PUBLICATION_CLOSE not in body:
        return ["the runbook does not bind M complete to a run with no publication"]
    return []


def test_the_run_sequence_verifies_then_publishes_before_closing():
    """atelier master T9: the run sequence verifies then publishes before closing"""
    problems = []
    for name, text in (
        ("agents/general/atelier-master/AGENT.md", atelier_master_text()),
        ("skills/coding/pablo-atelier/SKILL.md", text_of(os.path.join(str(SKILL), "SKILL.md"))),
    ):
        problems += [name + ": " + problem for problem in publication_order_problems(text)]
    assert not problems, "\n".join("T9: " + problem for problem in problems)

    ordered = (
        "Run `M verify`, then the approved `push`, then `M pr-body`, then the approved `open-pr`; "
        + ATELIER_NO_PUBLICATION_CLOSE
        + "."
    )
    assert not publication_order_problems(ordered), (
        "T9: the check reddens a sequence that verifies, publishes and closes in order"
    )
    mutants = (
        (
            "the body written before the push",
            "the approved `push`, then `M pr-body`",
            "`M pr-body`, then the approved `push`",
        ),
        (
            "the pull request opened before the body exists",
            "then `M pr-body`, then the approved `open-pr`",
            "then the approved `open-pr`, then `M pr-body`",
        ),
        (
            "the publication before the verification",
            "`M verify`, then the approved `push`",
            "the approved `push`, then `M verify`",
        ),
        (
            "the close not bound to a run with no publication",
            ATELIER_NO_PUBLICATION_CLOSE,
            "`M complete` from `verified`",
        ),
    )
    for label, old, new in mutants:
        mutated = ordered.replace(old, new)
        assert mutated != ordered, "T9: the mutant " + label + " changes nothing"
        assert publication_order_problems(mutated), "T9: the check stays green with " + label


HARNESS_PROMPTS = ("harness/PROMPT.md", "harness/PROMPT.es.md")
HARNESS_GENERAL_RULES = {
    "harness/PROMPT.md": ("**Existing files:**", "**Non-idempotent or destructive:**"),
    "harness/PROMPT.es.md": ("**Archivos existentes:**", "**No idempotente o destructivo:**"),
}
RUN_AUTHORITY_LABELS = (
    "**Approved run:**",
    "**Irreversible operations in a run:**",
    "**Run staging writes:**",
)
RUNBOOK_REFERENCES = (
    "references/commands.md",
    "references/configuration.md",
    "references/decision-seat.md",
    "references/operations.md",
    "references/refusals.md",
    "references/sequence.md",
)


def run_authority_problems(skill_text, prompts):
    """One line per way the run authority fails to live in the skill and outside the harness prompts."""
    problems = []
    flat_skill_text = flat(skill_text)
    for label in RUN_AUTHORITY_LABELS:
        if label not in flat_skill_text:
            problems.append("SKILL.md does not carry the run label " + repr(label))
    for path in HARNESS_PROMPTS:
        if path in flat_skill_text:
            problems.append("SKILL.md names the harness prompt " + repr(path))
    for path, prompt in sorted(prompts.items()):
        flat_prompt = flat(prompt)
        for label in RUN_AUTHORITY_LABELS:
            if label in flat_prompt:
                problems.append(path + " carries the run label " + repr(label))
        for rule in HARNESS_GENERAL_RULES[path]:
            if rule not in flat_prompt:
                problems.append(path + " does not keep the general rule " + repr(rule))
    return problems


def test_the_run_authority_lives_in_the_skill_and_not_in_the_harness_prompts():
    """atelier runbook T5: the run authority lives in the skill and not in the harness prompts"""
    skill_text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    prompts = {
        path: text_of(os.path.join(str(ROOT), path)) for path in HARNESS_PROMPTS
    }
    problems = run_authority_problems(skill_text, prompts)
    assert not problems, "\n".join("T5: " + problem for problem in problems)

    named = prompts.copy()
    named[HARNESS_PROMPTS[0]] = named[HARNESS_PROMPTS[0]] + "\n- " + RUN_AUTHORITY_LABELS[0] + "\n"
    without_rule = prompts.copy()
    without_rule[HARNESS_PROMPTS[1]] = without_rule[HARNESS_PROMPTS[1]].replace(
        HARNESS_GENERAL_RULES[HARNESS_PROMPTS[1]][0], ""
    )
    mutants = (
        ("the run label kept in a harness prompt", skill_text, named),
        ("the general rule missing from a harness prompt", skill_text, without_rule),
        (
            "the skill still names a harness prompt",
            skill_text + "\nRead `" + HARNESS_PROMPTS[0] + "` first.\n",
            prompts,
        ),
    )
    for label, mutated_skill, mutated_prompts in mutants:
        assert run_authority_problems(mutated_skill, mutated_prompts), (
            "T5: the check stays green with " + label
        )


def coordinator_problems(documents):
    """One line per runbook document that names the coordinator and never the atelier-master."""
    problems = []
    for name, text in sorted(documents.items()):
        flat_text = flat(text)
        if "coordinator" in flat_text and "atelier-master" not in flat_text:
            problems.append(name + " names the coordinator without naming atelier-master")
    return problems


def test_every_runbook_document_that_names_the_coordinator_names_the_atelier_master():
    """atelier runbook T6: every runbook document that names the coordinator names the atelier-master"""
    documents = runbook_documents()
    for name in RUNBOOK_REFERENCES:
        documents[name] = flat(text_of(os.path.join(str(SKILL), name)))
    assert len(documents) == 8, "T6: the runbook holds " + repr(sorted(documents))

    problems = coordinator_problems(documents)
    assert not problems, "\n".join("T6: " + problem for problem in problems)
    for name in ("SKILL.md", "README.md"):
        assert "atelier-master" in documents[name], "T6: " + name + " does not name atelier-master"

    coordinators = sorted(name for name, text in documents.items() if "coordinator" in text)
    assert coordinators, "T6: no runbook document names the coordinator at all"
    mutant = {"a-mutant": "The run's coordinator resolves the discrepancy."}
    assert coordinator_problems(mutant), "T6: the check stays green with a coordinator and no atelier-master"


GENERAL_AGENTS = 5
ATELIER_MASTER_TREE_LINE = "- `agents/general/atelier-master/AGENT.md`"


def rendered_agent_row(name):
    """The row the generator renders for the agent `name`, or an empty string without one."""
    gen_index = script_module("gen_index")
    for line in gen_index.render_agents(gen_index.collect(ROOT)).splitlines():
        if line.startswith("| [`" + name + "`]"):
            return line
    return ""


def general_agents_count(overview):
    """The agent count the category row of `general` publishes, or None without that row."""
    for line in overview.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 2 and cells[0] == "`general`":
            return cells[1]
    return None


def atelier_master_catalog_problems(agents_index, tree, overview, skills_index):
    """One line per way the generated catalogs fail to publish the atelier-master."""
    problems = []
    row = rendered_agent_row("atelier-master")
    if not row:
        problems.append("the generator renders no row for atelier-master")
    elif row not in agents_index.splitlines():
        problems.append("agents/README.md does not carry the row " + repr(row))
    wanted = script_module("gen_index").summarize(atelier_master_fields())
    cells = catalog_row(agents_index, "atelier-master")
    if len(cells) < 3 or cells[2] != wanted:
        problems.append(
            "the catalog row of atelier-master does not read " + repr(wanted) + ": " + repr(cells)
        )
    if ATELIER_MASTER_TREE_LINE not in tree.splitlines():
        problems.append("AGENTS.md does not list " + repr(ATELIER_MASTER_TREE_LINE))
    count = general_agents_count(overview)
    if count != str(GENERAL_AGENTS):
        problems.append("README.md counts " + repr(count) + " agents in the general category")
    problems += catalog_mismatches(skills_index)
    return problems


def test_the_generated_catalog_lists_the_atelier_master_with_its_summary(run):
    """atelier master T8: the generated catalog lists the atelier-master with its summary"""
    agents_index = text_of(os.path.join(str(ROOT), "agents", "README.md"))
    tree = text_of(os.path.join(str(ROOT), "AGENTS.md"))
    overview = text_of(os.path.join(str(ROOT), "README.md"))
    skills_index = text_of(os.path.join(str(ROOT), "skills", "README.md"))

    problems = atelier_master_catalog_problems(agents_index, tree, overview, skills_index)
    assert not problems, "\n".join("T8: " + problem for problem in problems)

    check = run([sys.executable, "scripts/gen_index.py", "--check"])
    assert check.code == 0, "T8: gen_index --check " + str(check)

    mutants = (
        (
            "the atelier-master row removed",
            without_row(agents_index, "atelier-master"),
            tree,
            overview,
            skills_index,
        ),
        (
            "the tree line removed",
            agents_index,
            tree.replace(ATELIER_MASTER_TREE_LINE, ""),
            overview,
            skills_index,
        ),
        (
            "the general category count short by one",
            agents_index,
            tree,
            overview.replace(
                "| `general` | " + str(GENERAL_AGENTS) + " |",
                "| `general` | " + str(GENERAL_AGENTS - 1) + " |",
            ),
            skills_index,
        ),
        (
            "the pablo-atelier row removed",
            agents_index,
            tree,
            overview,
            without_row(skills_index, "pablo-atelier"),
        ),
    )
    for label, mutated_agents, mutated_tree, mutated_overview, mutated_skills in mutants:
        assert atelier_master_catalog_problems(
            mutated_agents, mutated_tree, mutated_overview, mutated_skills
        ), "T8: the check stays green with " + label


ATELIER_MASTER_NAME = "agents/general/atelier-master/AGENT.md"
ATELIER_MASTER_SUMMARY = "Drives one atelier run from a goal document to a draft pull request."


def agent_body(text):
    """The document text of `text` after its frontmatter block, or all of it without one."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[index + 1:])
    return text


def atelier_master_multi_repo_problems(text):
    """One line per way the atelier-master agent fails to publish the multi-repository contract."""
    body = agent_body(text)
    problems = multi_repository_problems({ATELIER_MASTER_NAME: body})
    flat_body = flat(body)
    for command, needles in MULTI_REPO_FLAGS:
        missing = [needle for needle in needles if needle not in flat_body]
        if missing:
            problems.append(ATELIER_MASTER_NAME + " names " + command + " without " + repr(missing))
    fields, error = check_repo_module().parse_frontmatter(text)
    if error is not None or not isinstance(fields, dict):
        problems.append(ATELIER_MASTER_NAME + " frontmatter does not parse: " + str(error))
    elif fields.get("summary") != ATELIER_MASTER_SUMMARY:
        problems.append(
            ATELIER_MASTER_NAME + " changes its frontmatter summary to " + repr(fields.get("summary"))
        )
    return problems


MASTER_OPERATION_RULE = "names the repository it acts on in `repo`"
MASTER_INSTALL_RULE = "`global-install` runs at the level of the run from the run directory"
MASTER_BODIES_RULE = "prints `{\"bodies\": [...]}` with one row per `open-pr` operation"


def atelier_master_publication_problems(text):
    """One line per way the atelier-master agent fails to publish its per-repository operations and publication."""
    body = flat(agent_body(text))
    problems = []
    for retired in ("sole_repository", "sole_workspace"):
        if retired in body:
            problems.append(ATELIER_MASTER_NAME + " keeps the retired " + repr(retired))
    for what, needle in (
        ("the repository of every operation", MASTER_OPERATION_RULE),
        ("the global install at the level of the run", MASTER_INSTALL_RULE),
        ("one body per open-pr operation", MASTER_BODIES_RULE),
    ):
        if needle not in body:
            problems.append(ATELIER_MASTER_NAME + " misses " + what + ": " + repr(needle))
    fields, error = check_repo_module().parse_frontmatter(text)
    if error is not None or not isinstance(fields, dict):
        problems.append(ATELIER_MASTER_NAME + " frontmatter does not parse: " + str(error))
    elif fields.get("summary") != ATELIER_MASTER_SUMMARY:
        problems.append(
            ATELIER_MASTER_NAME + " changes its frontmatter summary to " + repr(fields.get("summary"))
        )
    return problems


def test_the_atelier_master_agent_coordinates_a_run_of_several_repositories():
    """atelier artifact T32: the coordinator contract is multi-repository"""
    text = atelier_master_text()
    problems = atelier_master_multi_repo_problems(text)
    assert not problems, "\n".join("T32: " + problem for problem in problems)

    mutants = (
        ("the retired single-repository run restored", text + "\nThe run holds one branch.\n"),
        ("the schema-3 manifest restored", text.replace("schema-4", "schema-3")),
        ("the workspaces list removed", text.replace("`workspaces`", "the repositories")),
        ("the per-repository close flag removed", text.replace("--step N", "STEP")),
        ("the repeated review work flag removed", text.replace("[--work DIR ...]", "")),
        ("the frontmatter summary changed", text.replace(ATELIER_MASTER_SUMMARY, "Drives a run.")),
    )
    for label, mutated in mutants:
        assert mutated != text, "T32: the mutant " + label + " changes nothing"
        assert atelier_master_multi_repo_problems(mutated), (
            "T32: the check stays green with " + label
        )


def test_the_atelier_master_agent_states_the_repository_of_every_operation_and_the_per_repository_publication():
    """atelier artifact T65: the coordinator agent names the repository of every operation and the per-repository publication"""
    text = atelier_master_text()
    problems = atelier_master_publication_problems(text)
    assert not problems, "\n".join("T65: " + problem for problem in problems)

    mutants = (
        (
            "the sole-repository refusal restored",
            text + "\nEvery operation resolves through `sole_repository`.\n",
        ),
        (
            "the global install given a repository",
            text.replace(
                "`global-install` runs at the level of the run from the run directory",
                "`global-install` carries its `repo` and runs in that repository",
            ),
        ),
        (
            "the bodies output removed",
            text.replace(
                "prints `{\"bodies\": [...]}` with one row per `open-pr` operation",
                "prints the body of the pull request",
            ),
        ),
        (
            "the repository of an operation removed",
            text.replace("names the repository it acts on in `repo`", "names the operation it opens"),
        ),
        ("the frontmatter summary changed", text.replace(ATELIER_MASTER_SUMMARY, "Drives a run.")),
    )
    for label, mutated in mutants:
        assert mutated != text, "T65: the mutant " + label + " changes nothing"
        assert atelier_master_publication_problems(mutated), (
            "T65: the check stays green with " + label
        )


GOAL_DEFINITION_STEP = "0. **The goal document.**"
SESSION_STEP = "1. **Session and run directory.**"
GOAL_RESOLVE_NEEDLE = GOAL_DEFINITION_STEP + " Resolve `<artifacts-dir>` first"
GOAL_ANALYST_NEEDLE = "Dispatch `analyst` once over the entry ticket text"
GOAL_ANALYST_SENTENCE = (
    "Dispatch `analyst` once over the entry ticket text and the declared repositories, read the "
    "rows of its report, each labelled `Verified`, `Inferred` or `Unverified` with its "
    "`path:line` evidence, and derive `<artifacts-dir>/goal.md` and "
    "`<artifacts-dir>/decisions.md` from that one report with no second analyst dispatch and no "
    "user approval. "
)
MASTER_GOAL_STAGE_NEEDLES = (
    (
        "the description of the agent",
        "carries one pablo-atelier goal from the entry ticket to the draft pull request",
    ),
    (
        "the DO NOT clause",
        "to derive the goal with a user, to write a step's code, or without an entry ticket, "
        "a repository and a branch",
    ),
    ("the intro of the agent", "from the entry ticket a person names"),
    ("the first bullet of What you receive", "**The entry ticket text**"),
    ("the text an entry ticket may be", "any text from any tracker or a note"),
    (
        "the closing bullet of What you receive",
        "A task that reaches you without the ticket text, a repository or a branch is a "
        "question to the session",
    ),
    ("the stage-0 resolution of the artifacts directory", GOAL_RESOLVE_NEEDLE),
    ("the analyst dispatch of step 0", GOAL_ANALYST_NEEDLE),
    ("the row labels of the report", "labelled `Verified`, `Inferred` or `Unverified`"),
    (
        "the documents derived at their artifacts-dir paths",
        "derive `<artifacts-dir>/goal.md` and `<artifacts-dir>/decisions.md` from that one report",
    ),
    ("the validator of the goal document", "`G plan-dispatch --goal FILE` over the derived goal"),
)
RETIRED_MASTER_GOAL_CLAUSES = (
    "**A goal document**: the path of a `goal.md`",
    "from the goal document a person wrote",
    "without a goal, a repository and a branch",
)


def atelier_master_goal_stage_problems(text):
    """One line per way the atelier-master agent fails to run from the entry ticket and derive the goal document in step 0."""
    body = flat(text)
    problems = [
        "the agent misses " + what + ": " + repr(needle)
        for what, needle in MASTER_GOAL_STAGE_NEEDLES
        if needle not in body
    ]
    problems += [
        "the agent still states " + repr(retired)
        for retired in RETIRED_MASTER_GOAL_CLAUSES
        if retired in body
    ]
    if GOAL_DEFINITION_STEP not in body or SESSION_STEP not in body:
        problems.append("the agent does not carry step 0 beside " + repr(SESSION_STEP))
    elif body.index(GOAL_DEFINITION_STEP) > body.index(SESSION_STEP):
        problems.append("step 0 does not stand before " + repr(SESSION_STEP))
    if (
        GOAL_RESOLVE_NEEDLE in body
        and GOAL_ANALYST_NEEDLE in body
        and body.index(GOAL_RESOLVE_NEEDLE) > body.index(GOAL_ANALYST_NEEDLE)
    ):
        problems.append(
            "the artifacts directory is resolved after " + repr(GOAL_ANALYST_NEEDLE)
        )
    if (
        GOAL_ANALYST_NEEDLE in body
        and SESSION_STEP in body
        and body.index(GOAL_ANALYST_NEEDLE) > body.index(SESSION_STEP)
    ):
        problems.append("the analyst dispatch stands after " + repr(SESSION_STEP))
    return problems


def test_the_atelier_master_receives_the_ticket_text_and_derives_the_goal_document_in_step_0():
    """atelier artifact T9: the atelier-master receives the ticket text and derives the goal document in step 0"""
    text = atelier_master_text()
    problems = atelier_master_goal_stage_problems(text)
    assert not problems, "\n".join("T9: " + problem for problem in problems)

    flat_text = flat(text)
    mutants = (
        (
            "the description back on the goal document",
            flat_text.replace(
                "carries one pablo-atelier goal from the entry ticket to the draft pull request",
                "carries one pablo-atelier goal from the goal document to the pull request",
            ),
        ),
        (
            "the refusal of a task without a goal restored",
            flat_text.replace(
                "without an entry ticket, a repository and a branch",
                "without a goal, a repository and a branch",
            ),
        ),
        (
            "the goal document handed in again",
            flat_text.replace("**The entry ticket text**", "**A goal document**"),
        ),
        (
            "the text an entry ticket may be removed",
            flat_text.replace("any text from any tracker or a note", "an issue"),
        ),
        (
            "the closing bullet back on a goal",
            flat_text.replace(
                "A task that reaches you without the ticket text, a repository or a branch",
                "A task that reaches you without a goal, a repository or a branch",
            ),
        ),
        (
            "step 0 moved after step 1",
            flat_text.replace(GOAL_DEFINITION_STEP + " ", "") + " " + GOAL_RESOLVE_NEEDLE,
        ),
        (
            "the single analyst dispatch removed",
            flat_text.replace(
                "Dispatch `analyst` once over the entry ticket text",
                "Dispatch `analyst` over the entry ticket text",
            ),
        ),
        (
            "the documents derived from the report removed",
            flat_text.replace(
                "derive `<artifacts-dir>/goal.md` and `<artifacts-dir>/decisions.md` from that one "
                "report",
                "write the goal document",
            ),
        ),
        (
            "the artifacts directory resolved after the analyst dispatch",
            flat_text.replace(
                GOAL_RESOLVE_NEEDLE
                + " with the `--create` run of the `find-pi-session` script and use the printed "
                "path literally; exit `2` means an unknown session: report it and stop. ",
                "",
            ).replace(
                "no second analyst dispatch and no user approval.",
                "no second analyst dispatch and no user approval. " + GOAL_RESOLVE_NEEDLE,
                1,
            ),
        ),
        (
            "the analyst dispatch moved out of step 0",
            flat_text.replace(GOAL_ANALYST_SENTENCE, "", 1).replace(
                "beside the two documents step 0 wrote.",
                "beside the two documents step 0 wrote. " + GOAL_ANALYST_SENTENCE,
                1,
            ),
        ),
        (
            "the validator of the goal document removed",
            flat_text.replace(
                "`G plan-dispatch --goal FILE` over the derived goal", "the goal validator"
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != flat_text, "T9: the mutant " + label + " changes nothing"
        assert atelier_master_goal_stage_problems(mutated), (
            "T9: the check stays green with " + label
        )


GOAL_SECTION = "### 1. Preconditions"
GOAL_BLOCK_SENTENCE = (
    "closed to `areaScope`, `forbiddenPaths`, `check`, `checks`, `finalCheck`, `finalChecks` and `successCriteria`"
)
GOAL_EFFECTIVE_CHECK_RULE = "each declared repository resolves one effective check"
GOAL_MISSING_CHECK_RULE = "is `GOAL_INVALID` naming the repository"
PLANNER_DISPATCH_CHECKS = "checks: <repo> <argv> (cwd ., timeoutMs N)"
STEP_CHECK_RULE = "`check` equal to the effective check of the step's repository"
ENTRY_TICKET_RULE = "The entry of a run is a ticket the user names"
ENTRY_ANY_TEXT_RULE = "any text from any tracker or a note"
ENTRY_NO_TRACKER_RULE = "the atelier reads no ticket and no tracker"
ENTRY_NOT_ARTIFACT_RULE = "the ticket is not an artifact of the run"
GOAL_DOCUMENT_RULE = (
    "the goal document the run writes from it in stage 0 to `<artifacts-dir>/goal.md`, "
    "the one format `parse_goal` reads"
)
GOAL_ROWS_AUTHORITY_RULE = "The rows of the block are the authority over the prose"
GOAL_KEYS_ORDER_RULE = (
    "The rows of the block are the authority over the prose, the block is closed to those "
    "seven keys in that order, and no tracker, ticket format or `docs/` guide is required "
    "or read."
)
NO_TRACKER_READ_RULE = "no tracker, ticket format or `docs/` guide is required or read"
NO_ACCEPTANCE_CRITERIA_RULE = "A ticket need not carry acceptance criteria"
DERIVED_CRITERIA_RULE = "the run derives the `SC-<n>` rows from the ticket"
SESSION_COMPLETES_RULE = (
    "completes what the ticket leaves open by the rows of the analyst report"
)
SEALED_GOAL_RULE = (
    "init seals `goalSha256`, and from init on the run never edits the sealed goal"
)


def goal_section_problems(text):
    """One line per goal rule the first section of the sequence fails to publish."""
    body = flat(section(text, GOAL_SECTION))
    needles = (
        ("the closed atelier-goal block", GOAL_BLOCK_SENTENCE),
        ("the effective check of a repository", GOAL_EFFECTIVE_CHECK_RULE),
        ("the refusal of a declared repository without a check", GOAL_MISSING_CHECK_RULE),
        ("the checks line of the planner dispatch", PLANNER_DISPATCH_CHECKS),
        ("the ticket of the check of its repository", STEP_CHECK_RULE),
        ("the ticket as the entry of a run", ENTRY_TICKET_RULE),
        ("the text from any tracker or a note", ENTRY_ANY_TEXT_RULE),
        ("the atelier reading no ticket and no tracker", ENTRY_NO_TRACKER_RULE),
        ("the ticket outside the artifacts of the run", ENTRY_NOT_ARTIFACT_RULE),
        ("the goal document the run writes in stage 0", GOAL_DOCUMENT_RULE),
        ("the authority of the rows of the block", GOAL_ROWS_AUTHORITY_RULE),
        ("the order of the goal keys", GOAL_KEYS_ORDER_RULE),
        ("no tracker or guide required or read", NO_TRACKER_READ_RULE),
        ("a ticket without acceptance criteria", NO_ACCEPTANCE_CRITERIA_RULE),
        ("the criteria the run derives from the ticket", DERIVED_CRITERIA_RULE),
        ("the analyst rows completing what the ticket leaves open", SESSION_COMPLETES_RULE),
        ("the sealed goal after init", SEALED_GOAL_RULE),
    )
    return [
        "the goal paragraph misses " + what + ": " + repr(needle)
        for what, needle in needles
        if needle not in body
    ]


def test_the_sequence_publishes_the_closed_goal_block_with_its_checks_map():
    """atelier artifact T60: the sequence publishes the closed goal block, the effective check of a repository and its refusal"""
    text = flat(text_of(os.path.join(str(SKILL), "references", "sequence.md")))
    problems = goal_section_problems(text)
    assert not problems, "\n".join("T60: " + problem for problem in problems)

    mutants = (
        (
            "the checks key leaves the closed block",
            text.replace(
                "`check`, `checks`, `finalCheck`, `finalChecks` and `successCriteria`",
                "`check` and `successCriteria`",
            ),
        ),
        (
            "the effective check rule removed",
            text.replace(GOAL_EFFECTIVE_CHECK_RULE, "each declared repository names one check"),
        ),
        (
            "the refusal of a repository without a check removed",
            text.replace(GOAL_MISSING_CHECK_RULE, "is `GOAL_INVALID`"),
        ),
        (
            "the checks line of the planner dispatch removed",
            text.replace(PLANNER_DISPATCH_CHECKS, "checks: <repo> <argv>"),
        ),
        (
            "the step ticket given the universal check",
            text.replace(STEP_CHECK_RULE, "`check` equal to the goal `check`"),
        ),
        (
            "the entry of a run no longer a ticket the user names",
            text.replace(ENTRY_TICKET_RULE, "The entry of a run is a note the user names"),
        ),
        (
            "the text from any tracker or a note removed",
            text.replace(ENTRY_ANY_TEXT_RULE, "any text from a tracker"),
        ),
        (
            "the atelier reading no ticket and no tracker removed",
            text.replace(ENTRY_NO_TRACKER_RULE, "the atelier reads no ticket"),
        ),
        (
            "the ticket made an artifact of the run",
            text.replace(ENTRY_NOT_ARTIFACT_RULE, "the ticket is an artifact of the run"),
        ),
        (
            "the goal document the run writes in stage 0 removed",
            text.replace(GOAL_DOCUMENT_RULE, "the goal document the session asks the user for"),
        ),
        (
            "the authority of the rows of the block removed",
            text.replace(GOAL_ROWS_AUTHORITY_RULE, "The rows of the block are advisory"),
        ),
        (
            "the order of the goal keys removed",
            text.replace(
                GOAL_KEYS_ORDER_RULE,
                "The rows of the block are the authority over the prose, the block is closed "
                "to those keys, and no tracker, ticket format or `docs/` guide is required "
                "or read.",
            ),
        ),
        (
            "no tracker or guide required or read removed",
            text.replace(NO_TRACKER_READ_RULE, "no tracker or guide is required or read"),
        ),
        (
            "the ticket required to carry acceptance criteria",
            text.replace(NO_ACCEPTANCE_CRITERIA_RULE, "A ticket carries acceptance criteria"),
        ),
        (
            "the run deriving the criteria from the ticket removed",
            text.replace(
                DERIVED_CRITERIA_RULE, "the session copies the `SC-<n>` rows from the ticket"
            ),
        ),
        (
            "the analyst rows completing what the ticket leaves open removed",
            text.replace(SESSION_COMPLETES_RULE, "completes what the ticket leaves open"),
        ),
        (
            "the sealed goal edited again",
            text.replace(SEALED_GOAL_RULE, "the run neither writes nor edits the goal document"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T60: the mutant " + label + " changes nothing"
        assert goal_section_problems(mutated), "T60: the check stays green with " + label


RETIRED_SESSION_GOAL_SENTENCES = (
    "the session writes the goal document from the entry ticket",
    "the goal document the session writes from it",
    "the session writes it before any run exists",
    "the run neither writes nor edits the goal document",
)


def session_goal_sentence_problems(text):
    """One line per sentence giving the goal to the session that the sequence still states."""
    body = flat(text)
    return [
        "the sequence still states " + repr(retired)
        for retired in RETIRED_SESSION_GOAL_SENTENCES
        if retired in body
    ]


def test_the_sequence_retires_the_session_written_goal_sentences():
    """atelier artifact T8: the retired sentences giving the goal to the session leave the sequence"""
    text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    problems = session_goal_sentence_problems(text)
    assert not problems, "\n".join("T8: " + problem for problem in problems)

    flat_text = flat(text)
    mutants = tuple(
        ("the sentence restored: " + retired, flat_text + " " + retired)
        for retired in RETIRED_SESSION_GOAL_SENTENCES
    )
    for label, mutated in mutants:
        assert mutated != flat_text, "T8: the mutant " + label + " changes nothing"
        assert session_goal_sentence_problems(mutated), (
            "T8: the check stays green with " + label
        )


STAGE_ZERO_HEADING = "### 0. The goal document"
INIT_HEADING = "### 2. init"
STAGE_ZERO_RULE = "Before `init`, `atelier-master` makes one `analyst` dispatch"
STAGE_ZERO_ANALYST_NEEDLES = (
    (
        "the one analyst dispatch over the ticket text and the declared repositories",
        "one `analyst` dispatch over the ticket text and the declared repositories",
    ),
    (
        "the two documents derived from that one report",
        "derives `goal.md` and `decisions.md` from that one report",
    ),
    (
        "the goal derived from the rows of that one report alone",
        "from the rows of that one report alone",
    ),
    (
        "the refusal of a second analyst dispatch in stage 0",
        "stage 0 dispatches no second `analyst`",
    ),
)


def stage_zero_analyst_problems(text):
    """One line per way stage 0 of the sequence loses its single analyst dispatch."""
    if STAGE_ZERO_HEADING not in text:
        return ["the sequence carries no " + repr(STAGE_ZERO_HEADING) + " section"]
    body = section(text, STAGE_ZERO_HEADING)
    return [
        "stage 0 misses " + what + ": " + repr(needle)
        for what, needle in STAGE_ZERO_ANALYST_NEEDLES
        if needle not in body
    ]


def test_stage_zero_dispatches_one_analyst_and_no_second():
    """atelier artifact T14: stage 0 of the sequence dispatches one analyst and no second"""
    text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    problems = stage_zero_analyst_problems(text)
    assert not problems, "\n".join("T14: " + problem for problem in problems)

    mutants = (
        (
            "a second analyst dispatch restored",
            text.replace(
                "dispatches no second `analyst`", "dispatches a second `analyst`"
            ),
        ),
        (
            "the single analyst dispatch widened to two",
            text.replace(
                "one `analyst` dispatch over the ticket text",
                "two `analyst` dispatches over the ticket text",
            ),
        ),
        (
            "the refusal of a second analyst removed",
            text.replace("dispatches no second `analyst` and ", ""),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T14: the mutant " + label + " changes nothing"
        assert stage_zero_analyst_problems(mutated), (
            "T14: the check stays green with " + label
        )


STAGE_ZERO_RESOLVE_CLAUSE = (
    "resolves `<artifacts-dir>` with the `--create` run of the `find-pi-session` script before "
    "the analyst dispatch"
)
STAGE_ZERO_DOCUMENT_PATHS = (
    ("the resolve clause of the artifacts directory", STAGE_ZERO_RESOLVE_CLAUSE),
    ("the goal document at its artifacts-dir path", "`<artifacts-dir>/goal.md`"),
    ("the decisions document at its artifacts-dir path", "`<artifacts-dir>/decisions.md`"),
)
STAGE_ZERO_DISPATCH_CLAUSE = "one `analyst` dispatch"
STAGE_ZERO_RESOLVE_SENTENCE = (
    "The run resolves `<artifacts-dir>` with the `--create` run of the `find-pi-session` script "
    "before the analyst dispatch and writes the two documents at `<artifacts-dir>/goal.md` and "
    "`<artifacts-dir>/decisions.md`."
)


def stage_zero_document_paths_problems(text):
    """One line per way stage 0 of the sequence fails to name both documents under the artifacts directory ahead of the dispatch."""
    if STAGE_ZERO_HEADING not in text:
        return ["the sequence carries no " + repr(STAGE_ZERO_HEADING) + " section"]
    body = section(text, STAGE_ZERO_HEADING)
    problems = [
        "stage 0 misses " + what + ": " + repr(needle)
        for what, needle in STAGE_ZERO_DOCUMENT_PATHS
        if needle not in body
    ]
    if (
        STAGE_ZERO_RESOLVE_CLAUSE in body
        and STAGE_ZERO_DISPATCH_CLAUSE in body
        and body.index(STAGE_ZERO_RESOLVE_CLAUSE) > body.index(STAGE_ZERO_DISPATCH_CLAUSE)
    ):
        problems.append(
            "the resolve stands after " + repr(STAGE_ZERO_DISPATCH_CLAUSE)
        )
    return problems


def test_stage_zero_names_the_artifacts_dir_paths_of_the_goal_and_decisions_documents():
    """atelier artifact T459: stage 0 names the artifacts-dir paths of the goal and decisions documents with the resolve ahead of the dispatch"""
    text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    problems = stage_zero_document_paths_problems(text)
    assert not problems, "\n".join("T459: " + problem for problem in problems)

    mutants = (
        (
            "the goal document path renamed outside the artifacts directory",
            text.replace("`<artifacts-dir>/goal.md`", "`<run-dir>/goal.md`"),
        ),
        (
            "the decisions document path dropped",
            text.replace(" and `<artifacts-dir>/decisions.md`", ""),
        ),
        (
            "the resolve clause placed after the analyst dispatch",
            text.replace(STAGE_ZERO_RESOLVE_SENTENCE + "\n", "", 1).replace(
                "from that one report. ",
                "from that one report. " + STAGE_ZERO_RESOLVE_SENTENCE + " ",
                1,
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T459: the mutant " + label + " changes nothing"
        assert stage_zero_document_paths_problems(mutated), (
            "T459: the check stays green with " + label
        )


STAGE_ZERO_WRITE_LABEL = "**Run staging writes:**"
STAGE_ZERO_WRITE_TIMING = "In stage 0 and before `init`"
STAGE_ZERO_WRITE_PATHS = (
    ("the goal document", "`<artifacts-dir>/goal.md`"),
    ("the decisions document", "`<artifacts-dir>/decisions.md`"),
)
STAGE_ZERO_NEVER_HEADING = "## Never"
STAGE_ZERO_WRITE_SKILL_SENTENCE = (
    "In stage 0 and before `init`, the coordinator writes the goal document to "
    "`<artifacts-dir>/goal.md` and the decisions document to `<artifacts-dir>/decisions.md` "
    "inside the artifact directory of its own session."
)
STAGE_ZERO_WRITE_AGENT_SENTENCE = (
    "In stage 0 and before `init`, you write the goal document to `<artifacts-dir>/goal.md` and "
    "the decisions document to `<artifacts-dir>/decisions.md` inside the artifact directory of "
    "your own session."
)
SKILL_STAGE_ZERO_NEVER_CLAUSE = (
    ", and in stage 0 and before `init` the coordinator writes `<artifacts-dir>/goal.md` and "
    "`<artifacts-dir>/decisions.md` only to the artifact directory of its own session"
)
AGENT_STAGE_ZERO_NEVER_CLAUSE = (
    "; in stage 0 and before `init` you write `<artifacts-dir>/goal.md` and "
    "`<artifacts-dir>/decisions.md` only into the artifact directory of your own session"
)


def stage_zero_write_exemption_problems(skill_text, agent_text):
    """One line per way the run staging writes exemption of the two documents fails to authorize the stage-0 documents."""
    problems = []
    for name, text in (("SKILL.md", skill_text), ("the atelier-master agent", agent_text)):
        if STAGE_ZERO_WRITE_LABEL not in text:
            problems.append(name + " carries no " + repr(STAGE_ZERO_WRITE_LABEL) + " bullet")
        else:
            item = bullet(text, STAGE_ZERO_WRITE_LABEL)
            if STAGE_ZERO_WRITE_TIMING not in item:
                problems.append(
                    name
                    + " does not authorize the stage-0 writes with "
                    + repr(STAGE_ZERO_WRITE_TIMING)
                )
            problems += [
                name + " does not name " + repr(path) + " in the exemption"
                for _, path in STAGE_ZERO_WRITE_PATHS
                if path not in item
            ]
        if STAGE_ZERO_NEVER_HEADING not in text:
            problems.append(name + " carries no " + repr(STAGE_ZERO_NEVER_HEADING) + " section")
            continue
        never = flat(text[text.index(STAGE_ZERO_NEVER_HEADING):])
        problems += [
            name + " does not admit " + repr(path) + " in its never list"
            for _, path in STAGE_ZERO_WRITE_PATHS
            if path not in never
        ]
    return problems


def test_the_run_staging_writes_exemption_authorizes_the_stage_zero_documents():
    """atelier artifact T460: the run staging writes exemption authorizes the stage-zero documents and the never rules of both documents admit them"""
    skill_text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    agent_text = atelier_master_text()
    problems = stage_zero_write_exemption_problems(skill_text, agent_text)
    assert not problems, "\n".join("T460: " + problem for problem in problems)

    mutants = (
        (
            "the stage-0 sentence dropped from the skill exemption",
            skill_text.replace(STAGE_ZERO_WRITE_SKILL_SENTENCE + " ", "", 1),
            agent_text,
        ),
        (
            "the stage-0 sentence dropped from the agent exemption",
            skill_text,
            agent_text.replace(STAGE_ZERO_WRITE_AGENT_SENTENCE + " ", "", 1),
        ),
        (
            "the decisions document path dropped from the skill exemption",
            skill_text.replace(
                STAGE_ZERO_WRITE_SKILL_SENTENCE,
                STAGE_ZERO_WRITE_SKILL_SENTENCE.replace(
                    " and the decisions document to `<artifacts-dir>/decisions.md`", ""
                ),
                1,
            ),
            agent_text,
        ),
        (
            "the never rule of the skill reverted",
            skill_text.replace(SKILL_STAGE_ZERO_NEVER_CLAUSE, "", 1),
            agent_text,
        ),
        (
            "the never rule of the agent reverted",
            skill_text,
            agent_text.replace(AGENT_STAGE_ZERO_NEVER_CLAUSE, "", 1),
        ),
    )
    for label, mutated_skill, mutated_agent in mutants:
        assert (mutated_skill, mutated_agent) != (skill_text, agent_text), (
            "T460: the mutant " + label + " changes nothing"
        )
        assert stage_zero_write_exemption_problems(mutated_skill, mutated_agent), (
            "T460: the check stays green with " + label
        )


def stage_zero_order_problems(text):
    """One line per way the stage 0 section of the sequence fails to stand before init."""
    headings = (
        ("the stage 0 section", STAGE_ZERO_HEADING),
        ("the preconditions section", GOAL_SECTION),
        ("the init section", INIT_HEADING),
    )
    missing = [
        "the sequence carries no " + what + ": " + repr(heading)
        for what, heading in headings
        if heading not in text
    ]
    if missing:
        return missing
    problems = []
    if text.index(STAGE_ZERO_HEADING) > text.index(GOAL_SECTION):
        problems.append("stage 0 stands after " + repr(GOAL_SECTION))
    if text.index(STAGE_ZERO_HEADING) > text.index(INIT_HEADING):
        problems.append("stage 0 stands after " + repr(INIT_HEADING))
    if STAGE_ZERO_RULE not in section(text, STAGE_ZERO_HEADING):
        problems.append("stage 0 does not open on " + repr(STAGE_ZERO_RULE))
    return problems


def test_stage_zero_of_the_sequence_stands_ahead_of_init():
    """atelier artifact T15: the stage 0 rule of the sequence stands before init"""
    text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    problems = stage_zero_order_problems(text)
    assert not problems, "\n".join("T15: " + problem for problem in problems)

    at = text.index(STAGE_ZERO_HEADING)
    end = text.index(GOAL_SECTION, at)
    block = text[at:end]
    without = text[:at] + text[end:]
    mutants = (
        (
            "the stage 0 section moved after the preconditions",
            without.replace(INIT_HEADING, block + INIT_HEADING),
        ),
        (
            "the stage 0 section moved to the end of the sequence",
            without + "\n" + block,
        ),
        (
            "the before-init rule of stage 0 reworded",
            text.replace(
                STAGE_ZERO_RULE,
                "After `init`, `atelier-master` makes one `analyst` dispatch",
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T15: the mutant " + label + " changes nothing"
        assert stage_zero_order_problems(mutated), (
            "T15: the check stays green with " + label
        )


RETIRED_SEALED_GOAL_CLAUSE = "the run neither writes nor edits the goal document"


def goal_preconditions_sealed_problems(text):
    """One line per way the preconditions of the sequence lose the sealed-goal rule."""
    if GOAL_SECTION not in text:
        return ["the sequence carries no " + repr(GOAL_SECTION) + " section"]
    problems = []
    if SEALED_GOAL_RULE not in section(text, GOAL_SECTION):
        problems.append(
            "the preconditions miss the sealed-goal rule: " + repr(SEALED_GOAL_RULE)
        )
    if RETIRED_SEALED_GOAL_CLAUSE in flat(text):
        problems.append("the sequence still states " + repr(RETIRED_SEALED_GOAL_CLAUSE))
    return problems


def test_the_sequence_preconditions_forbid_editing_the_sealed_goal():
    """atelier sequence T16: the sequence preconditions forbid editing the goal once init sealed it"""
    text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    problems = goal_preconditions_sealed_problems(text)
    assert not problems, "\n".join("T16: " + problem for problem in problems)

    mutants = (
        (
            "the never-edit clause reverted to the retired sentence",
            text.replace(SEALED_GOAL_RULE, RETIRED_SEALED_GOAL_CLAUSE),
        ),
        (
            "the sealed goal allowed to change after init",
            text.replace(
                SEALED_GOAL_RULE,
                "init seals `goalSha256`, and the run may edit the goal after init",
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T16: the mutant " + label + " changes nothing"
        assert goal_preconditions_sealed_problems(mutated), (
            "T16: the check stays green with " + label
        )


SKILL_GOAL_ITEM = "0. The goal document"
SKILL_PRECONDITIONS_ITEM = "1. Preconditions"
SKILL_NEVER_HEADING = "## Never"
SKILL_GOAL_ITEM_NEEDLES = (
    (
        "the one analyst dispatch over the ticket text and the declared repositories",
        "one `analyst` over the ticket text and the declared repositories",
    ),
    (
        "the two documents derived from that report",
        "derives `goal.md` and `decisions.md` from that report",
    ),
    (
        "the validator of the goal document before init",
        "`G plan-dispatch --goal FILE` validates the goal document before `init`",
    ),
)
SKILL_SEALED_GOAL_NEVER = (
    "- [NEVER] edit the goal document once init sealed its `goalSha256`: the run writes it "
    "in stage 0 and never edits the sealed goal."
)


def numbered_item(text, start):
    """The numbered list item of `text` that holds `start`."""
    at = text.index(start)
    following = re.search(r"\n[0-9]+\. ", text[at + len(start):])
    end = at + len(start) + following.start() if following else len(text)
    return text[at:end]


def skill_goal_stage_problems(text):
    """One line per way the runbook fails to list the goal document first or to forbid editing the sealed goal."""
    problems = []
    if SKILL_GOAL_ITEM not in text:
        problems.append("the sequence list misses " + repr(SKILL_GOAL_ITEM))
    else:
        item = flat(numbered_item(text, SKILL_GOAL_ITEM))
        for what, needle in SKILL_GOAL_ITEM_NEEDLES:
            if needle not in item:
                problems.append("the goal document item misses " + what + ": " + repr(needle))
        if SKILL_PRECONDITIONS_ITEM in text and text.index(SKILL_GOAL_ITEM) > text.index(
            SKILL_PRECONDITIONS_ITEM
        ):
            problems.append(
                "the goal document item stands after " + repr(SKILL_PRECONDITIONS_ITEM)
            )
    if SKILL_NEVER_HEADING not in text:
        problems.append("SKILL.md carries no " + repr(SKILL_NEVER_HEADING) + " section")
    elif flat(SKILL_SEALED_GOAL_NEVER) not in flat(text[text.index(SKILL_NEVER_HEADING):]):
        problems.append("the never list misses " + repr(SKILL_SEALED_GOAL_NEVER))
    return problems


def test_the_runbook_lists_the_goal_document_first_and_forbids_editing_the_sealed_goal():
    """atelier artifact T17: the skill names the goal document in its sequence list and forbids editing the sealed goal"""
    text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    problems = skill_goal_stage_problems(text)
    assert not problems, "\n".join("T17: " + problem for problem in problems)

    item = numbered_item(text, SKILL_GOAL_ITEM)
    without_item = text.replace(item, "", 1)
    preconditions = numbered_item(without_item, SKILL_PRECONDITIONS_ITEM)
    moved = without_item.replace(preconditions, preconditions + "\n" + item, 1)
    mutants = (
        (
            "the goal document item removed from the sequence list",
            text.replace(SKILL_GOAL_ITEM, "The goal document", 1),
        ),
        ("the goal document item moved after the preconditions", moved),
        (
            "the single analyst dispatch removed from the goal document item",
            text.replace(
                "one `analyst` over the ticket text", "`analyst` over the ticket text", 1
            ),
        ),
        (
            "the validator of the goal document removed from the item",
            text.replace(
                "`G plan-dispatch --goal FILE` validates the goal document before `init`",
                "the goal document is validated before `init`",
                1,
            ),
        ),
        (
            "the never-edit rule of the sealed goal reverted",
            text.replace(
                SKILL_SEALED_GOAL_NEVER,
                "- [NEVER] edit the goal document once init sealed its `goalSha256`.",
                1,
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T17: the mutant " + label + " changes nothing"
        assert skill_goal_stage_problems(mutated), (
            "T17: the check stays green with " + label
        )


GOAL_AUTHORITY_START = "The exemption is the harness's"
GOAL_AUTHORITY_NEEDLES = (
    "the goal authority is the entry ticket the user names",
    "the findings of one analyst dispatch over it and the declared repositories",
    "the run's coordinator approves the plan within the goal's `areaScope`",
)
RETIRED_GOAL_AUTHORITY_CLAUSES = (
    "a person approved the goal and its `areaScope` before the run existed",
    "a person approved the goal",
)


def goal_authority_problems(text):
    """One line per way the runbook fails to state the goal authority as the ticket and one analyst report."""
    problems = []
    authority = flat(para(text, GOAL_AUTHORITY_START))
    for needle in GOAL_AUTHORITY_NEEDLES:
        if needle not in authority:
            problems.append("the harness prerequisite misses " + repr(needle))
    for retired in RETIRED_GOAL_AUTHORITY_CLAUSES:
        if retired in flat(text):
            problems.append("SKILL.md still states " + repr(retired))
    return problems


def test_the_runbook_states_the_goal_authority_as_the_entry_ticket_and_one_analyst_report():
    """atelier artifact T1: the skill states the goal authority as the entry ticket the user names plus the findings of one analyst"""
    text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    problems = goal_authority_problems(text)
    assert not problems, "\n".join("T1: " + problem for problem in problems)

    flat_text = flat(text)
    mutants = (
        (
            "the person-approved clause restored",
            flat_text.replace(
                GOAL_AUTHORITY_NEEDLES[0],
                RETIRED_GOAL_AUTHORITY_CLAUSES[0] + ", and " + GOAL_AUTHORITY_NEEDLES[0],
            ),
        ),
        (
            "the analyst findings removed",
            flat_text.replace(GOAL_AUTHORITY_NEEDLES[1], "the findings of one session"),
        ),
        (
            "the areaScope of the plan approval removed",
            flat_text.replace(GOAL_AUTHORITY_NEEDLES[2], "the run's coordinator approves the plan"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != flat_text, "T1: the mutant " + label + " changes nothing"
        assert goal_authority_problems(mutated), "T1: the check stays green with " + label


ENTRY_BULLET = "- The entry contract:"
ENTRY_REFUSAL_NEEDLE = "[DO NOT] use without an entry ticket and a repository"
ENTRY_SKILL_NEEDLES = (
    "a ticket the user names",
    "`atelier-master` receives the ticket text and derives `goal.md`",
    "from the findings of one analyst over it and the declared repositories",
    "the session hands over the ticket text",
)
RETIRED_ENTRY_CLAUSES = (
    "the session writes `goal.md` from it",
    "hands over that goal file",
    "produces `goal.md` with the user",
    "produces the goal with the user",
    "produced by the session with the user",
    "without a goal document",
    "written by the session from the entry ticket",
)


def entry_document_problems(skill_text, sequence_text, guide_text):
    """One line per way the entry documents fail to refuse a run without a ticket or to name the ticket as the source of the goal document."""
    problems = []
    if ENTRY_REFUSAL_NEEDLE not in flat(skill_text):
        problems.append("the SKILL.md description misses " + repr(ENTRY_REFUSAL_NEEDLE))
    skill_bullet = bullet(skill_text, ENTRY_BULLET)
    for needle in ENTRY_SKILL_NEEDLES:
        if needle not in skill_bullet:
            problems.append("the SKILL.md entry bullet misses " + repr(needle))
    sequence = next(
        (part for part in paragraphs(sequence_text) if "Read the run's authority" in part), ""
    )
    for needle in (
        "the entry ticket the user names",
        "writes the goal document from the entry ticket",
    ):
        if needle not in sequence:
            problems.append("the sequence preconditions miss " + repr(needle))
    guide = flat(next((line for line in guide_text.split("\n") if "G([" in line), ""))
    for needle in ("goal.md", "entry ticket"):
        if needle not in guide:
            problems.append("the guide flow node misses " + repr(needle))
    for name, text in (
        ("SKILL.md", skill_text),
        ("references/sequence.md", sequence_text),
        ("README.md", guide_text),
    ):
        for retired in RETIRED_ENTRY_CLAUSES:
            if retired in flat(text):
                problems.append(name + " still states " + repr(retired))
    return problems


def test_the_entry_documents_name_the_ticket_as_the_source_of_the_goal_document():
    """atelier artifact T456: the three entry documents name the ticket as the source of the goal document"""
    skill_text = text_of(os.path.join(str(SKILL), "SKILL.md"))
    sequence_text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    guide_text = text_of(os.path.join(str(SKILL), "README.md"))
    problems = entry_document_problems(skill_text, sequence_text, guide_text)
    assert not problems, "\n".join("T456: " + problem for problem in problems)

    mutants = (
        (
            "the ticket removed from the entry bullet of the runbook",
            (
                skill_text.replace(ENTRY_SKILL_NEEDLES[0], "a note the user names"),
                sequence_text,
                guide_text,
            ),
        ),
        (
            "the entry ticket removed from the sequence preconditions",
            (
                skill_text,
                sequence_text.replace("the entry ticket the user names", "the goal"),
                guide_text,
            ),
        ),
        (
            "the entry ticket removed from the flow node of the guide",
            (
                skill_text,
                sequence_text,
                guide_text.replace("from the entry ticket])", "])"),
            ),
        ),
        (
            "the entry ticket dropped from the writer sentence of the sequence",
            (
                skill_text,
                sequence_text.replace("writes the goal document from the entry ticket", "writes the goal document"),
                guide_text,
            ),
        ),
        (
            "the refusal naming a goal document again",
            (
                skill_text.replace("without an entry ticket", "without a goal document"),
                sequence_text,
                guide_text,
            ),
        ),
        (
            "the session restored as the writer of the goal document",
            (
                skill_text.replace(ENTRY_SKILL_NEEDLES[1], "the session writes `goal.md` from it"),
                sequence_text,
                guide_text,
            ),
        ),
        (
            "the session restored as the writer of the flow node of the guide",
            (
                skill_text,
                sequence_text,
                guide_text.replace(
                    "written by the run in stage 0 from the entry ticket",
                    "written by the session from the entry ticket",
                ),
            ),
        ),
    )
    for label, mutated in mutants:
        assert mutated != (skill_text, sequence_text, guide_text), (
            "T456: the mutant " + label + " changes nothing"
        )
        assert entry_document_problems(*mutated), "T456: the check stays green with " + label


RETIRED_ACCESSORS = ("sole_repository", "sole_workspace")
OPERATION_KINDS = ("delete", "push", "rebase", "open-pr")
OPERATION_KIND_BLOCKS = (
    ("delete", '{"kind": "delete", "operationId": "", "repo": "", "paths": []}'),
    ("push", '{"kind": "push", "operationId": "", "repo": "", "remote": ""}'),
    ("rebase", '{"kind": "rebase", "operationId": "", "repo": "", "baseRef": ""}'),
    ("open-pr", '{"kind": "open-pr", "operationId": "", "repo": "", "title": "", "bodyFile": ""}'),
)
GLOBAL_INSTALL_BLOCK = '{"kind": "global-install", "operationId": "", "argv": [], "verifyArgv": []}'


def published_documents():
    """The text of every document the multi-repository change publishes, keyed by its path."""
    documents = skill_documents()
    documents[ATELIER_MASTER_NAME] = agent_body(text_of(str(ATELIER_MASTER)))
    return documents


def retired_accessor_problems(documents):
    """One line per document that keeps the retired single-repository accessor."""
    return [
        name + " keeps the retired " + repr(accessor)
        for name, text in sorted(documents.items())
        for accessor in RETIRED_ACCESSORS
        if accessor in flat(text)
    ]


def paragraphs(text):
    """The paragraphs of a markdown document, whitespace collapsed."""
    return [flat(part) for part in re.split(r"\n\s*\n", text) if part.strip()]


def several_repositories_refusal(sentence):
    """Whether a sentence refuses a run or an operation for the number of repositories it declares."""
    lowered = sentence.lower()
    return "several repositories" in lowered and "refus" in lowered


def several_repositories_refusal_problems(documents):
    """One line per document that still refuses a run or an operation of several repositories."""
    return [
        name + " refuses several repositories: " + part
        for name, text in sorted(documents.items())
        for block in paragraphs(text)
        for part in sentences(block)
        if several_repositories_refusal(part)
    ]


def operation_kind_bullet(text, kind):
    """The guard bullet of the operation `kind`, whitespace collapsed."""
    guards = text[text.index("## Guards per kind"):]
    start = guards.index("- **" + kind + "**")
    rest = guards[start:]
    ends = [index for index in (rest.find("\n- ", 1), rest.find("\n## ", 1)) if index >= 0]
    return flat(rest[:min(ends) if ends else len(rest)])


def operation_repository_problems(operations_text, commands_text):
    """One line per operation kind whose guard or documented block fails to name its repository."""
    problems = []
    for kind in OPERATION_KINDS:
        bullet = operation_kind_bullet(operations_text, kind)
        if "`repo`" not in bullet or "repository" not in bullet:
            problems.append("the guard of " + kind + " names no repository: " + bullet[:120])
    install = operation_kind_bullet(operations_text, "global-install")
    if "no `repo`" not in install:
        problems.append("the guard of global-install does not state that it carries no `repo`")
    if "run directory" not in install:
        problems.append("the guard of global-install does not run from the run directory")
    body = flat(commands_text)
    for kind, payload in OPERATION_KIND_BLOCKS:
        if payload not in body:
            problems.append("the block of " + kind + " names no repository: " + repr(payload))
    if GLOBAL_INSTALL_BLOCK not in body:
        problems.append("the block of global-install does not keep its closed keys")
    return problems


def test_no_document_keeps_the_sole_repository_refusal_sentence_and_the_operations_name_their_repository():
    """atelier artifact T61: no document keeps the sole_repository refusal and every operation names its repository"""
    documents = published_documents()
    problems = retired_accessor_problems(documents)
    problems += several_repositories_refusal_problems(documents)
    operations_text = documents["references/operations.md"]
    commands_text = documents["references/commands.md"]
    problems += operation_repository_problems(operations_text, commands_text)
    assert not problems, "\n".join("T61: " + problem for problem in problems)

    delete_block = OPERATION_KIND_BLOCKS[0][1]
    without_delete_repo = delete_block.replace('"repo": "", ', "")
    mutants = (
        (
            "the retired accessor restored in a document",
            {
                **documents,
                "references/refusals.md": documents["references/refusals.md"]
                + "\nEvery operation resolves through `sole_repository`.\n",
            },
        ),
        (
            "a refusal of several repositories restored",
            {
                **documents,
                "SKILL.md": documents["SKILL.md"]
                + "\nA run of several repositories is refused with `STORE_INCONSISTENT`.\n",
            },
        ),
        (
            "the global install given a repository",
            {
                **documents,
                "references/operations.md": operations_text.replace(
                    "carries no `repo`", "carries `repo`"
                ),
            },
        ),
        (
            "an operation block without its repository",
            {
                **documents,
                "references/commands.md": commands_text.replace(delete_block, without_delete_repo),
            },
        ),
        (
            "a guard that names no repository",
            {
                **documents,
                "references/operations.md": operations_text.replace(
                    "- **push**, from `verified`: in the repository its `repo` names,",
                    "- **push**, from `verified`: in its repository,",
                ),
            },
        ),
    )
    for label, mutated in mutants:
        assert mutated != documents, "T61: the mutant " + label + " changes nothing"
        found = retired_accessor_problems(mutated)
        found += several_repositories_refusal_problems(mutated)
        found += operation_repository_problems(
            mutated["references/operations.md"], mutated["references/commands.md"]
        )
        assert found, "T61: the check stays green with " + label


REVIEW_TARGET_GATE_RULE = "its `workDir`, its `itemsSha256`, its `verdict`, its `counts` and its `gate`"
REVIEW_AGGREGATE_RULE = "beside the aggregate of the run in `review.verdict`, `review.counts` and `review.gate`"
REVIEW_OUT_DIR_BINDING = "binds to the target whose sealed `outDir` holds it"
REVIEW_FINDING_ROW = "`{round, repo, id, severity, location, title}` rows"
REVIEW_CONFIRM_FILE = "`<outDir>/confirm-r<k>.json` of its target"
REVIEW_SINGLE_SHAPE = "neither `targets` nor `workDirs`"


def review_section_problems(body):
    """One line per per-target review rule the review section of the sequence fails to publish."""
    needles = (
        ("the gate, the verdict and the counts of a target", REVIEW_TARGET_GATE_RULE),
        ("the aggregate of the run beside the targets", REVIEW_AGGREGATE_RULE),
        ("the work dir bound to the target of its outDir", REVIEW_OUT_DIR_BINDING),
        ("the longest prefix of the binding", "the longest prefix"),
        ("the repository of a finding row", REVIEW_FINDING_ROW),
        ("the confirm file of a target", REVIEW_CONFIRM_FILE),
        ("the single shape of a run of one", REVIEW_SINGLE_SHAPE),
    )
    return [
        "the review section misses " + what + ": " + repr(needle)
        for what, needle in needles
        if needle not in body
    ]


def test_the_sequence_publishes_the_per_target_review_gate_the_finding_repo_and_the_out_dir_binding():
    """atelier artifact T62: the review section publishes the per-target gate, the repository of a finding and the outDir binding"""
    text = text_of(os.path.join(str(SKILL), "references", "sequence.md"))
    body = section(text, REVIEW_HEADING)
    problems = review_section_problems(body)
    assert not problems, "\n".join("T62: " + problem for problem in problems)

    mutants = (
        (
            "the per-target gate removed",
            body.replace(REVIEW_TARGET_GATE_RULE, "its `gate`"),
        ),
        (
            "the aggregate of the run removed",
            body.replace(REVIEW_AGGREGATE_RULE, "at the end of the round"),
        ),
        (
            "the work dir bound by hand",
            body.replace(REVIEW_OUT_DIR_BINDING, "sits inside the sealed output directory"),
        ),
        (
            "the repository of a finding row removed",
            body.replace("`{round, repo, id, severity, location, title}` rows", "`{round, id}` rows"),
        ),
        (
            "the confirm file of a target given to the run",
            body.replace(REVIEW_CONFIRM_FILE, "`<run-dir>/review/confirm-r<k>.json`"),
        ),
        (
            "the single shape of a run of one removed",
            body.replace(REVIEW_SINGLE_SHAPE, "its targets and work dirs"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != body, "T62: the mutant " + label + " changes nothing"
        assert review_section_problems(mutated), "T62: the check stays green with " + label


REPAIR_FINDING_ROW = "`{round, repo, id}` rows"
REPAIR_STEP_REPO_RULE = "every repair step names its repository in `repo`"
REPAIR_PER_REPOSITORY_RULE = "The containment, the overlap and the base are measured per repository"
REPAIR_BASE_HEADS_RULE = "seals in `baseHeads` the head of every declared repository"
REPAIR_STEP_BLOCK = '{"repo": "", "dispatch": "", "seam": "", "allowedPaths": [], "contextPaths": []}'
REPAIR_FINDING_BLOCK = '{"round": 1, "repo": "", "id": "B1"}'


def repair_repository_problems(sequence_text, commands_text):
    """One line per per-repository repair rule the sequence or the command table fails to publish."""
    body = repair_section(sequence_text)
    needles = (
        ("the repository of a resolved finding", REPAIR_FINDING_ROW),
        ("the repository of every repair step", REPAIR_STEP_REPO_RULE),
        ("the per-repository containment, overlap and base", REPAIR_PER_REPOSITORY_RULE),
        ("the base head of every declared repository", REPAIR_BASE_HEADS_RULE),
    )
    problems = [
        "the repair section misses " + what + ": " + repr(needle)
        for what, needle in needles
        if needle not in body
    ]
    problems += [
        "the repair section refuses several repositories: " + part
        for part in sentences(body)
        if several_repositories_refusal(part)
    ]
    flat_commands = flat(commands_text)
    for what, needle in (
        ("the block of a repair step", REPAIR_STEP_BLOCK),
        ("the block of a resolved finding", REPAIR_FINDING_BLOCK),
    ):
        if needle not in flat_commands:
            problems.append("the command reference misses " + what + ": " + repr(needle))
    rows = command_rows(commands_text)
    if len(rows) != 1:
        problems.append("the command reference carries " + str(len(rows)) + " repair-start rows")
    else:
        for what, needle in (
            ("the repository of the step", "`repo`"),
            ("the base head of every declared repository", "`baseHeads`"),
            ("the repository of a resolved finding", "`{round, repo, id}`"),
        ):
            if needle not in rows[0]:
                problems.append("the repair-start row misses " + what + ": " + rows[0])
    return problems


def test_the_sequence_and_the_command_table_publish_the_per_repository_repair_step_and_the_fix_manifest_repo():
    """atelier artifact T63: the sequence and the command table publish the per-repository repair step and the fix manifest repository"""
    sequence_text = flat(text_of(os.path.join(str(SKILL), "references", "sequence.md")))
    commands_text = text_of(os.path.join(str(SKILL), "references", "commands.md"))
    problems = repair_repository_problems(sequence_text, commands_text)
    assert not problems, "\n".join("T63: " + problem for problem in problems)

    mutants = (
        (
            "the repository of the repair step removed",
            (
                sequence_text.replace(
                    REPAIR_STEP_REPO_RULE, "every repair step is sealed in its own repository"
                ),
                commands_text,
            ),
        ),
        (
            "the blocks of the repair manifest without their repository",
            (
                sequence_text,
                commands_text.replace(REPAIR_STEP_BLOCK, REPAIR_STEP_BLOCK.replace('"repo": "", ', ""))
                .replace(REPAIR_FINDING_BLOCK, '{"round": 1, "id": "B1"}'),
            ),
        ),
        (
            "the base head of every repository removed",
            (sequence_text.replace(REPAIR_BASE_HEADS_RULE, "seals a base"), commands_text),
        ),
        (
            "the refusal of several repositories restored",
            (
                sequence_text.replace(
                    "Those findings are the rows",
                    "`repair-start` refuses a run of several repositories. Those findings are the rows",
                ),
                commands_text,
            ),
        ),
        (
            "the repair-start row without its repository",
            (sequence_text, commands_text.replace("each step names its repository in `repo`, ", "")),
        ),
    )
    for label, mutated in mutants:
        assert mutated != (sequence_text, commands_text), (
            "T63: the mutant " + label + " changes nothing"
        )
        assert repair_repository_problems(*mutated), "T63: the check stays green with " + label


PUBLICATION_HEADING = "### 12. Publication"
PUBLICATION_BODY_PER_OPERATION = (
    "writing one body per `open-pr` operation to the `bodyFile` that operation names"
)
PUBLICATION_FILTER_RULE = (
    "The body of one repository carries the four sections `What this change does`, `Goal`, "
    "`Decisions taken` and `Checks`, projected from the sealed `goalText` and `approvedPlanText`"
)
PUBLICATION_BODIES_OUTPUT = 'prints `{"bodies": [...]}` with one row per `open-pr` operation'
PUBLICATION_BODIES_FIELDS = "its `bodySha256`, its `evidenceSha256` and its `bodyBytes`"


def command_row_text(text, name):
    """The whole table row of the subcommand `name`, whitespace collapsed."""
    for line in text.split("\n"):
        columns = re.split(r"(?<!\\)\|", line)
        if not line.startswith("|") or len(columns) <= 2:
            continue
        found = COMMAND_ROW.search(columns[1])
        if found and found.group(1) == name:
            return flat(line)
    return None


def publication_problems(sequence_text, commands_text):
    """One line per per-repository publication rule the sequence or the command table fails to publish."""
    body = section(sequence_text, PUBLICATION_HEADING)
    needles = (
        ("one body per open-pr operation", PUBLICATION_BODY_PER_OPERATION),
        ("the per-repository filter of a body", PUBLICATION_FILTER_RULE),
        ("the bodies output of the command", PUBLICATION_BODIES_OUTPUT),
        ("the hashes and the size of the output", PUBLICATION_BODIES_FIELDS),
    )
    problems = [
        "the publication section misses " + what + ": " + repr(needle)
        for what, needle in needles
        if needle not in body
    ]
    problems += [
        "the publication section refuses several repositories: " + part
        for part in sentences(body)
        if several_repositories_refusal(part)
    ]
    cell = command_row_text(commands_text, "pr-body")
    if cell is None:
        problems.append("the command reference documents no pr-body row")
    else:
        for what, needle in (
            ("the bodies output", "bodies"),
            ("the open-pr operation of a body", "open-pr"),
            ("the repository of a body", "`repo`"),
        ):
            if needle not in cell:
                problems.append("the pr-body row misses " + what + ": " + cell)
    return problems


def test_the_sequence_and_the_command_table_publish_one_body_per_open_pr_filtered_by_repository_and_the_bodies_output():
    """atelier artifact T64: the sequence and the command table publish one body per open-pr operation, its filter and the bodies output"""
    sequence_text = flat(text_of(os.path.join(str(SKILL), "references", "sequence.md")))
    commands_text = text_of(os.path.join(str(SKILL), "references", "commands.md"))
    problems = publication_problems(sequence_text, commands_text)
    assert not problems, "\n".join("T64: " + problem for problem in problems)

    mutants = (
        (
            "the body of one operation removed",
            (
                sequence_text.replace(
                    PUBLICATION_BODY_PER_OPERATION, "writing the body of the pull request"
                ),
                commands_text,
            ),
        ),
        (
            "the per-repository filter removed",
            (sequence_text.replace(PUBLICATION_FILTER_RULE, "the criteria it covers"), commands_text),
        ),
        (
            "the bodies output removed",
            (sequence_text.replace(PUBLICATION_BODIES_OUTPUT, "prints the path"), commands_text),
        ),
        (
            "the refusal of several repositories restored",
            (
                sequence_text.replace(
                    "Before a pull request is opened,",
                    "A run of several repositories is refused with `STORE_INCONSISTENT`. Before a pull request is opened,",
                ),
                commands_text,
            ),
        ),
        (
            "the pr-body row without its bodies output",
            (sequence_text, commands_text.replace("`{\"bodies\": [...]}`", "the body")),
        ),
    )
    for label, mutated in mutants:
        assert mutated != (sequence_text, commands_text), (
            "T64: the mutant " + label + " changes nothing"
        )
        assert publication_problems(*mutated), "T64: the check stays green with " + label


PLAN_VALIDATE_ROW = "| `G plan-validate --plan FILE` |"
PLAN_VALIDATE_LINE_RULE = (
    "the line `validate: python3 <abs path of atelier_goal.py> plan-validate --plan`"
)
PLAN_CONTRACT_RULE = (
    "An approved plan carries the output contract every seal reads: the literal headings "
    "`## PLAN` and `## TECHNICAL` in that order, a `Contracts` block — a heading carrying the word "
    "`Contracts` or a `**Contracts**` lead-in — and one six-field test row "
    "`| T<n> | <seam> | <name> | <input> -> <expected> | boundary or branch | <test class> |` per "
    "test id, each id declared once and every id a step's `tests:` names declared, so a plan that "
    "misses either heading, the block, a well-formed row or a declared id is refused "
    "`TICKET_INVALID` naming the line or the id when `init`, `repair-start` or `refactor-plan` "
    "seals it."
)
BINARY_CEILING_RULE = (
    "the guard accepts a binary file of at most 1 MiB and binary files summing to at most 4 MiB "
    "across the diff, and a file over its per-file ceiling or a sum over the aggregate ceiling is "
    "`EVIDENCE_TOO_LARGE` naming the file or every binary path of the diff"
)
SKILL_VALIDATE_RULE = (
    "the line `validate: <command>` of `G plan-validate` over the plan path the agent appends"
)
SKILL_PLAN_VALIDATE_RULE = "the `G plan-validate` check of the plan path the planner returned"
PLAN_PUBLICATION_NEEDLES = (
    ("references/commands.md", PLAN_VALIDATE_ROW),
    ("SKILL.md", SKILL_VALIDATE_RULE),
    ("SKILL.md", SKILL_PLAN_VALIDATE_RULE),
    ("references/sequence.md", PLAN_VALIDATE_LINE_RULE),
    ("references/sequence.md", PLAN_CONTRACT_RULE),
    ("references/sequence.md", BINARY_CEILING_RULE),
)


def plan_publication_problems(documents):
    """One line per way the skill documents fail to publish the plan contract, the binary ceiling and the plan-validate row."""
    problems = [
        name + " does not publish " + repr(needle)
        for name, needle in PLAN_PUBLICATION_NEEDLES
        if needle not in flat(documents[name])
    ]
    problems += command_table_problems(documents["references/commands.md"], accepted_commands())
    return problems


def test_the_skill_publishes_the_plan_contract_the_binary_ceiling_and_the_plan_validate_row():
    """atelier artifact T394: the skill publishes the plan contract, the binary ceiling and the plan-validate row"""
    documents = {
        name: text_of(os.path.join(str(SKILL), name))
        for name in ("SKILL.md", "references/commands.md", "references/sequence.md")
    }
    assert GOAL_ROWS == 2, "T394: the command table expects " + str(GOAL_ROWS) + " goal rows"
    problems = plan_publication_problems(documents)
    assert not problems, "\n".join("T394: " + problem for problem in problems)

    sequence_text = documents["references/sequence.md"]
    mutants = (
        (
            "the plan-validate row removed from the command table",
            {
                **documents,
                "references/commands.md": documents["references/commands.md"].replace(
                    "G plan-validate --plan FILE", "G plan-check --plan FILE"
                ),
            },
        ),
        (
            "the validate line of the dispatch removed from the sequence",
            {
                **documents,
                "references/sequence.md": sequence_text.replace("plan-validate", "plan-check"),
            },
        ),
        (
            "the plan contract sentence removed from the sequence",
            {**documents, "references/sequence.md": sequence_text.replace("a `Contracts` block", "")},
        ),
        (
            "the binary ceiling sentence removed from the sequence",
            {
                **documents,
                "references/sequence.md": sequence_text.replace("at most 4 MiB", "no limit"),
            },
        ),
        (
            "the plan-validate line of the dispatch removed from the runbook",
            {
                **documents,
                "SKILL.md": documents["SKILL.md"].replace("validate: <command>", "mode: tdd"),
            },
        ),
    )
    for label, mutated in mutants:
        assert mutated != documents, "T394: the mutant " + label + " changes nothing"
        assert plan_publication_problems(mutated), "T394: the check stays green with " + label


PLAN_DISPATCH_RETIRED = (
    "plan: <run-dir>/staging/plan/plan.md",
    "staging/plan/plan.md",
    "the only path the plan may be written to",
    "plan-dispatch --goal FILE --run-dir DIR",
    "takes the run directory as `--run-dir`",
    "<run-dir>/staging/analyst/<scope>.json",
)
PLAN_DISPATCH_PUBLISHED = (
    ("SKILL.md", "G plan-dispatch --goal FILE"),
    (
        "SKILL.md",
        "the line `validate: <command>` of `G plan-validate` over the plan path the agent appends",
    ),
    ("SKILL.md", "`init --plan <the returned path>`"),
    ("SKILL.md", "approvedPlanText"),
    ("SKILL.md", "its own session's `reports/` directory"),
    ("references/commands.md", "G plan-dispatch --goal FILE"),
    ("references/commands.md", "--candidates FILE"),
    ("references/commands.md", "--recommendation FILE"),
    ("references/sequence.md", "the path the agent returned"),
    ("references/sequence.md", "executor report and the fix manifest"),
    ("references/sequence.md", "staging/step-<N>/report.md"),
    ("references/sequence.md", "staging/fix/manifest.json"),
    ("references/sequence.md", "staging/step-<N>/certificate.json"),
    ("references/sequence.md", "staging/repair/certificates/step-<N>.json"),
    ("references/sequence.md", "staging/fix/certificates/step-<N>.json"),
    ("references/decision-seat.md", "`reports/analyst-<n>.json`"),
    ("references/decision-seat.md", "path alone"),
    ("references/refusals.md", "`STAGING_PATH_MISMATCH`"),
)
PLAN_DISPATCH_DOCUMENTS = (
    "SKILL.md",
    "references/commands.md",
    "references/sequence.md",
    "references/decision-seat.md",
    "references/refusals.md",
)


def plan_dispatch_document_problems(documents):
    """One line per way the skill documents keep the retired plan dispatch or lose the returned-path hand-off."""
    problems = []
    for name, text in sorted(documents.items()):
        body = flat(text)
        for retired in PLAN_DISPATCH_RETIRED:
            if flat(retired) in body:
                problems.append(name + " still states " + repr(retired))
    for name, needle in PLAN_DISPATCH_PUBLISHED:
        if flat(needle) not in flat(documents[name]):
            problems.append(name + " does not publish " + repr(needle))
    return problems


def test_the_atelier_publishes_the_plan_dispatch_without_a_plan_line_and_the_run_without_a_staged_plan_file():
    """atelier artifact T16: the atelier publishes the plan dispatch without a plan line and the run without a staged plan file"""
    documents = {
        name: text_of(os.path.join(str(SKILL), name)) for name in PLAN_DISPATCH_DOCUMENTS
    }
    problems = plan_dispatch_document_problems(documents)
    assert not problems, "\n".join("T16: " + problem for problem in problems)

    mutants = (
        (
            "the plan line restored in the runbook",
            {
                **documents,
                "SKILL.md": documents["SKILL.md"]
                + "\n`plan: <run-dir>/staging/plan/plan.md`\n",
            },
        ),
        (
            "the run dir restored on the planner dispatch",
            {
                **documents,
                "references/commands.md": documents["references/commands.md"].replace(
                    "G plan-dispatch --goal FILE", "G plan-dispatch --goal FILE --run-dir DIR"
                ),
            },
        ),
        (
            "the returned path hand-off removed from the runbook",
            {
                **documents,
                "SKILL.md": documents["SKILL.md"].replace("`init --plan <the returned path>`", "`init`"),
            },
        ),
        (
            "the analyst report path removed from the decision seat",
            {
                **documents,
                "references/decision-seat.md": documents["references/decision-seat.md"].replace(
                    "`reports/analyst-<n>.json`", "`staging/analyst/<scope>.json`"
                ),
            },
        ),
        (
            "the sealed staging path of the plan restored in the sequence",
            {
                **documents,
                "references/sequence.md": documents["references/sequence.md"]
                + "\nThe plan is staged at `<run-dir>/staging/plan/plan.md`.\n",
            },
        ),
    )
    for label, mutated in mutants:
        assert mutated != documents, "T16: the mutant " + label + " changes nothing"
        assert plan_dispatch_document_problems(mutated), "T16: the check stays green with " + label


CERTIFICATE_DOCUMENTS = ("references/sequence.md", "references/commands.md")
CERTIFICATE_PUBLISHED = (
    (
        "the implementation certificate row of the staging table",
        "references/sequence.md",
        "| certificate of step N | `<run-dir>/staging/step-<N>/certificate.json` |",
    ),
    (
        "the repair certificate row of the staging table",
        "references/sequence.md",
        "| certificate of a repair step | `<run-dir>/staging/repair/certificates/step-<N>.json` |",
    ),
    (
        "the direct-fix certificate row of the staging table",
        "references/sequence.md",
        "| certificate of a direct-fix step | `<run-dir>/staging/fix/certificates/step-<N>.json` |",
    ),
    (
        "the certificate read from its sealed path alone",
        "references/sequence.md",
        "A certificate is read from its sealed path alone",
    ),
    (
        "the dispatch block row in the implementation section",
        "references/sequence.md",
        "`certificate: staging/step-<N>/certificate.json` and the sealed step line",
    ),
    (
        "the step line hash left untouched by the row",
        "references/sequence.md",
        "so `dispatchSha256` stays the hash of the step line",
    ),
    (
        "the worker step without a certificate row",
        "references/sequence.md",
        "A worker step prints no `certificate:` row",
    ),
    (
        "the guard reading the certificates without running a command",
        "references/sequence.md",
        "reads the certificate of every sealed code-implementer step there from its sealed path and runs no certificate command",
    ),
    (
        "the missing refusal",
        "references/sequence.md",
        "a certificate that is absent is `CERTIFICATE_MISSING`",
    ),
    (
        "the invalid refusal",
        "references/sequence.md",
        "is `CERTIFICATE_INVALID`",
    ),
    (
        "the mismatch refusal",
        "references/sequence.md",
        "is `CERTIFICATE_MISMATCH`",
    ),
    (
        "the steps that need no certificate",
        "references/sequence.md",
        "A worker step and a step record sealed before this change need no certificate",
    ),
    (
        "verify recomputing no digest",
        "references/sequence.md",
        "`M verify` recomputes no digest",
    ),
    (
        "the repair dispatch row",
        "references/sequence.md",
        "`certificate: staging/repair/certificates/step-<N>.json`",
    ),
    (
        "the direct-fix dispatch row",
        "references/sequence.md",
        "`certificate: staging/fix/certificates/step-<N>.json`",
    ),
    (
        "the implement-start row of the command table",
        "references/commands.md",
        "`report: staging/step-<N>/report.md`, `certificate: staging/step-<N>/certificate.json` and the sealed step line last",
    ),
    (
        "the worker step without a certificate row in the command table",
        "references/commands.md",
        "with no `mode:`, no `seam confirmed:` and no `certificate:` row",
    ),
    (
        "the three refusals of the step-close row",
        "references/commands.md",
        "`CERTIFICATE_MISSING`, `CERTIFICATE_INVALID` or `CERTIFICATE_MISMATCH` with exit `1`",
    ),
    (
        "the repair-start row sealing one certificate path per step",
        "references/commands.md",
        "seals one certificate path per step",
    ),
    (
        "the dispatch block paragraph",
        "references/commands.md",
        "`report: staging/step-<N>/report.md`, `certificate: staging/step-<N>/certificate.json` and the sealed step line last, byte-identical",
    ),
)


def certificate_publication_problems(documents):
    """One line per certificate row, path or refusal the sequence and the commands leave unpublished."""
    return [
        what + " is missing from " + name
        for what, name, needle in CERTIFICATE_PUBLISHED
        if flat(needle) not in flat(documents[name])
    ]


def test_the_references_publish_the_certificate_row_its_sealed_paths_and_the_three_refusals():
    """atelier artifact T498: the references publish the certificate row, the three sealed certificate paths and the three refusals"""
    documents = {
        name: text_of(os.path.join(str(SKILL), name)) for name in CERTIFICATE_DOCUMENTS
    }
    problems = certificate_publication_problems(documents)
    assert not problems, "\n".join("T498: " + problem for problem in problems)

    def mutated(name, old, new):
        return {**documents, name: documents[name].replace(old, new)}

    mutants = (
        (
            "the implementation row removed from the staging table",
            mutated(
                "references/sequence.md",
                "| certificate of step N | `<run-dir>/staging/step-<N>/certificate.json` |",
                "",
            ),
        ),
        (
            "the repair certificate path renamed",
            mutated(
                "references/sequence.md",
                "staging/repair/certificates/step-<N>.json` |",
                "staging/repair/certificate.json` |",
            ),
        ),
        (
            "the direct-fix certificate path renamed",
            mutated(
                "references/sequence.md",
                "staging/fix/certificates/step-<N>.json` |",
                "staging/fix/certificate.json` |",
            ),
        ),
        (
            "the mismatch refusal removed from the sequence",
            mutated("references/sequence.md", "is `CERTIFICATE_MISMATCH`", "is refused"),
        ),
        (
            "the missing refusal removed from the commands",
            mutated(
                "references/commands.md",
                "`CERTIFICATE_MISSING`, `CERTIFICATE_INVALID` or `CERTIFICATE_MISMATCH` with exit `1`",
                "a certificate refusal",
            ),
        ),
        (
            "the worker exclusion removed from the sequence",
            mutated(
                "references/sequence.md",
                "A worker step prints no `certificate:` row",
                "A worker step prints its report path",
            ),
        ),
    )
    for label, changed in mutants:
        assert changed != documents, "T498: the mutant " + label + " changes nothing"
        assert certificate_publication_problems(changed), (
            "T498: the check stays green with " + label
        )


CERTIFICATE_BINDING_PUBLISHED = (
    (
        "the certificate that binds no row inside the step's allowedPaths",
        "references/sequence.md",
        "no subject row inside the step's own `allowedPaths`",
    ),
    (
        "the subject rows outside the step's allowedPaths left uncompared",
        "references/sequence.md",
        "Subject rows outside the step's own `allowedPaths` are never compared with the working tree",
    ),
    (
        "the unreadable sealed path",
        "references/sequence.md",
        "a sealed path holding something that cannot be read",
    ),
    (
        "the predicate, subject row or digest that is not an object",
        "references/sequence.md",
        "a predicate, subject row or digest that is not an object",
    ),
    (
        "the type literals the kernel accepts",
        "references/sequence.md",
        "a `_type` or `predicateType` other than the two literals the kernel accepts",
    ),
    (
        "the base commit that is not a string",
        "references/sequence.md",
        "a `predicate.baseCommit` that is not a string",
    ),
    (
        "the digest that is not a sha256",
        "references/sequence.md",
        "a `digest.sha256` that is not a sha256",
    ),
    (
        "the replay boundary",
        "references/sequence.md",
        "replaying the cycle and judging its red and green runs is the job of the replay command `tdd_certificate.py verify`",
    ),
)


def certificate_binding_problems(documents):
    """One line per certificate binding, refusal or boundary the sequence leaves unpublished."""
    return [
        what + " is missing from " + name
        for what, name, needle in CERTIFICATE_BINDING_PUBLISHED
        if flat(needle) not in flat(documents[name])
    ]


def test_the_references_publish_the_step_scoped_binding_the_invalid_list_and_the_replay_boundary():
    """atelier artifact T507: the references publish the binding scoped to the step, the unreadable refusal, the complete invalid list and the replay boundary"""
    documents = {
        name: text_of(os.path.join(str(SKILL), name)) for name in CERTIFICATE_DOCUMENTS
    }
    problems = certificate_binding_problems(documents)
    assert not problems, "\n".join("T507: " + problem for problem in problems)
    for what, name, needle in CERTIFICATE_BINDING_PUBLISHED:
        mutant = {**documents, name: flat(documents[name]).replace(flat(needle), "")}
        assert flat(mutant[name]) != flat(documents[name]), (
            "T507: the mutant without " + what + " changes nothing"
        )
        assert certificate_binding_problems(mutant), (
            "T507: the check stays green without " + what
        )


ONE_TEST_LINE_DOCUMENTS = ("references/sequence.md", "references/commands.md", "SKILL.md")
ONE_TEST_LINE_PUBLISHED = (
    (
        "the one-test-line rule of the plan grammar",
        "references/sequence.md",
        "A step that does not declare `agent: worker` names exactly one test line in `tests:`",
    ),
    (
        "the one-test-line rule of the direct fix",
        "references/sequence.md",
        "give each fix step exactly one test line to carry",
    ),
    (
        "the multi-test plan among the plan problems",
        "SKILL.md",
        "or carries a step not run by `agent: worker` that names more than one test line, is another dispatch to",
    ),
    (
        "the one-test-line request of the plan dispatch",
        "references/commands.md",
        "for exactly one test line in every step not run by `agent: worker`",
    ),
)


def one_test_line_problems(documents):
    """One line per document that leaves the one-test-line rule unpublished."""
    return [
        what + " is missing from " + name
        for what, name, needle in ONE_TEST_LINE_PUBLISHED
        if flat(needle) not in flat(documents[name])
    ]


def test_the_references_publish_the_one_test_line_rule_of_a_step_not_run_by_a_worker():
    """atelier artifact T508: the references publish the one-test-line rule of a step not run by agent worker"""
    documents = {
        name: text_of(os.path.join(str(SKILL), name)) for name in ONE_TEST_LINE_DOCUMENTS
    }
    problems = one_test_line_problems(documents)
    assert not problems, "\n".join("T508: " + problem for problem in problems)
    for what, name, needle in ONE_TEST_LINE_PUBLISHED:
        mutant = {**documents, name: flat(documents[name]).replace(flat(needle), "")}
        assert flat(mutant[name]) != flat(documents[name]), (
            "T508: the mutant without " + what + " changes nothing"
        )
        assert one_test_line_problems(mutant), "T508: the check stays green without " + what


MASTER_HANDOFF_RETIRED = (
    "--run-dir DIR",
    "staging/plan/plan.md",
    "timeoutMs: 600000",
    "<run-dir>/staging/analyst/<scope>.json",
    "<run-dir>/staging/refactor/candidates.json",
)
MASTER_HANDOFF_PUBLISHED = (
    "G plan-dispatch --goal FILE",
    "the path it returned",
    "init --repo DIR [--repo DIR ...] --request FILE --plan <the returned path> --goal FILE",
    "refactor-decide --pass 1 --candidates <the returned path>",
    "refactor-plan --plan <the returned path>",
    "--manifest <the returned path>",
    "decision-analyst --scope <scope> --recommendation <the returned path>",
    "reports/` directory of their own session's artifact directory",
)


def atelier_master_handoff_problems(text):
    """One line per way the atelier-master prompt keeps a retired staging path or loses the returned-path hand-off."""
    body = flat(agent_body(text))
    problems = [
        ATELIER_MASTER_NAME + " still states " + repr(retired)
        for retired in MASTER_HANDOFF_RETIRED
        if flat(retired) in body
    ]
    problems += [
        ATELIER_MASTER_NAME + " does not publish " + repr(needle)
        for needle in MASTER_HANDOFF_PUBLISHED
        if flat(needle) not in body
    ]
    return problems


def test_atelier_masters_prompt_hands_the_returned_path_to_the_command_that_seals_it():
    """atelier artifact T19: atelier-master's prompt hands the returned path to the command that seals it"""
    text = atelier_master_text()
    problems = atelier_master_handoff_problems(text)
    assert not problems, "\n".join("T19: " + problem for problem in problems)

    mutants = (
        (
            "the run dir restored on the planner dispatch",
            text.replace(
                "G plan-dispatch --goal FILE", "G plan-dispatch --goal FILE --run-dir DIR"
            ),
        ),
        (
            "the staged plan path restored",
            text + "\nThe plan is staged at `<run-dir>/staging/plan/plan.md`.\n",
        ),
        (
            "the callback timeout restored",
            text.replace(
                "Ask with `subagent_callback`",
                "Ask with `subagent_callback` and `timeoutMs: 600000`",
            ),
        ),
        (
            "the returned path of the plan removed",
            text.replace("the path it returned", "the plan it returns"),
        ),
        (
            "the candidates hand-off removed",
            text.replace(
                "refactor-decide --pass 1 --candidates <the returned path>",
                "refactor-decide",
            ),
        ),
        (
            "the analyst hand-off removed",
            text.replace("--recommendation <the returned path>", "--recommendation"),
        ),
    )
    for label, mutated in mutants:
        assert mutated != text, "T19: the mutant " + label + " changes nothing"
        assert atelier_master_handoff_problems(mutated), "T19: the check stays green with " + label
