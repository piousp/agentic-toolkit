"""Cases for the pablo-coding-style evidence contract and the style check command."""

import inspect
import json
import sys
import typing
from enum import Enum

from support.agent_docs import section
from support.cli import script
from support.paths import ROOT
from support.trees import copy_tree, git_commit, git_head, git_repo, write_files

CHECKS = ROOT / "skills" / "coding" / "pablo-coding-style" / "references" / "checks.md"
STYLE_CHECK = ROOT / "skills" / "coding" / "pablo-coding-style" / "scripts" / "style_check.py"
EVIDENCE_HEADING = "## Evidence contract"
SCHEMA = "agentic-checks/evidence/v1"
TOOL_ID = "style.rules"
TOP_LEVEL_KEYS = ("schema", "tool", "base", "files", "findings")
FILE_KEYS = ("path", "language", "adapter", "changedLines")
FINDING_KEYS = ("id", "rule", "class", "path", "line", "value", "threshold", "detail")
RULE_CLASSES = ("A", "B", "C")
CLOSED_TOP_LEVEL = "closed key set of exactly five top-level keys"
CLOSED_FINDING = "closed key set of exactly eight keys"
FILES_ROW = "A `files` row carries exactly four fields"
NO_SEVERITY = "A finding carries no `severity` key"
ID_ORDER = "`det.F<n>`"
ID_ORDER_KEYS = "the POSIX path of the file, then the line, then the rule"
NAMESPACE = "`style.<name>`"
NAMESPACE_HOME = "this document is their one home"
ADAPTER_HEADING = "## Adapter protocol"
ADAPTER_MODULE = "`style_adapter_<language>.py`"
ADAPTER_ENTRY = "exactly one entry point, `check_files(files, thresholds)`"
ADAPTER_DISCOVERY = "discovered by its file name"
ADAPTER_STDLIB = "imports the Python standard library only"
ADAPTER_NO_TOOLCHAIN = "shells out to no language toolchain"
ADAPTER_KEYS = (
    "the seven keys `rule`, `class`, `path`, `line`, `value`, `threshold` and `detail`"
)
BASE_TREE = {"pkg/keep.py": "def keep():\n    return 1\n"}
BRANCH_TREE = {
    "pkg/added.py": "def added():\n    return 2\n",
    "pkg/keep.py": "def keep():\n    return 1\n\n\ndef extra():\n    return 3\n",
    "notes/today.md": "# Notes\n",
}
FINDING_CANDIDATES = (
    {
        "rule": "style.imports",
        "class": "A",
        "path": "pkg/keep.py",
        "line": 3,
        "value": 4,
        "threshold": 3,
        "detail": "the module carries more imports than the threshold",
    },
    {
        "rule": "style.camel-case",
        "class": "B",
        "path": "pkg/added.py",
        "line": 1,
        "value": 1,
        "threshold": 0,
        "detail": "the identifier is not snake case",
    },
    {
        "rule": "style.aliases",
        "class": "A",
        "path": "pkg/keep.py",
        "line": 3,
        "value": 2,
        "threshold": 1,
        "detail": "the file uses an import alias",
    },
    {
        "rule": "style.camel-case",
        "class": "A",
        "path": "pkg/added.py",
        "line": 5,
        "value": 1,
        "threshold": 0,
        "detail": "the identifier is not snake case",
    },
)
ORDERED_FINDINGS = (
    ("det.F1", "pkg/added.py", 1, "style.camel-case", "B"),
    ("det.F2", "pkg/added.py", 5, "style.camel-case", "A"),
    ("det.F3", "pkg/keep.py", 3, "style.aliases", "A"),
    ("det.F4", "pkg/keep.py", 3, "style.imports", "A"),
)
SEVERITY_CANDIDATE = dict(FINDING_CANDIDATES[0], severity="high")
OUTSIDE_STYLE_CANDIDATE = dict(FINDING_CANDIDATES[0], rule="lint.imports")
NOT_UTF8 = b"\xff\xfe\x00broken\n"
DEGENERATE_CONFIG = "[1, 2]\n"
ADAPTER_SOURCE = """CANDIDATES = {candidates}


def check_files(files, thresholds):
    \"\"\"Return the candidate findings of the changed files.\"\"\"
    return list(CANDIDATES)
"""


def staged_scripts(tmp_path, candidates):
    """Return a directory holding the shipped command beside an adapter returning `candidates`."""
    scripts = tmp_path / "scripts"
    copy_tree(STYLE_CHECK, scripts / "style_check.py")
    write_files(
        scripts,
        {
            "style_adapter_python.py": ADAPTER_SOURCE.format(
                candidates=json.dumps(candidates, indent=4)
            )
        },
    )
    return scripts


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


def contract_problems(block, needles):
    """One line per needle the evidence contract section carries missing."""
    text = flat(block)
    return [
        "the evidence contract section does not carry " + repr(needle)
        for needle in needles
        if needle not in text
    ]


def test_the_evidence_contract_publishes_the_schema_the_closed_key_sets_and_the_tool_id():
    """checks contract T511: the evidence contract publishes the schema, the closed key sets and the tool id"""
    block = part(EVIDENCE_HEADING)
    needles = (
        SCHEMA,
        *("`" + key + "`" for key in TOP_LEVEL_KEYS),
        CLOSED_TOP_LEVEL,
        "`" + TOOL_ID + "`",
        *("`" + key + "`" for key in FINDING_KEYS),
        CLOSED_FINDING,
    )
    problems = contract_problems(block, needles)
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
        assert contract_problems(mutated, needles), "T511: the check stays green with " + label


def test_the_contract_publishes_the_classes_the_id_order_the_namespace_and_the_files_row():
    """checks contract T512: the evidence contract publishes the three rule classes, the det.F<n> id order, the style. rule namespace and its one home, the absent severity key and the four files row fields"""
    block = part(EVIDENCE_HEADING)
    needles = (
        FILES_ROW,
        *("`" + key + "`" for key in FILE_KEYS),
        NO_SEVERITY,
        *("| `" + name + "` |" for name in RULE_CLASSES),
        ID_ORDER,
        ID_ORDER_KEYS,
        NAMESPACE,
        NAMESPACE_HOME,
    )
    problems = contract_problems(block, needles)
    assert not problems, "\n".join("T512: " + problem for problem in problems)

    mutants = (
        ("the files row sentence weakened", block.replace(FILES_ROW, "A `files` row carries four fields")),
        ("the severity key admitted", block.replace(NO_SEVERITY, "A finding carries a `severity` key")),
        ("the class table dropped", block.replace("| `B` |", "")),
        ("the id order changed", block.replace(ID_ORDER, "`style.F<n>`")),
        ("the namespace home dropped", block.replace(NAMESPACE_HOME, "each ticket names its rule")),
    )
    for label, mutated in mutants:
        assert mutated != block, "T512: the mutant " + label + " changes nothing"
        assert contract_problems(mutated, needles), "T512: the check stays green with " + label


def test_the_adapter_protocol_publishes_the_module_the_entry_point_and_the_stdlib_rule():
    """checks contract T513: the adapter protocol publishes the module name, the one entry point, discovery by file name, the standard library only rule and the seven returned keys"""
    block = part(ADAPTER_HEADING)
    needles = (
        ADAPTER_MODULE,
        ADAPTER_ENTRY,
        ADAPTER_DISCOVERY,
        ADAPTER_STDLIB,
        ADAPTER_NO_TOOLCHAIN,
        ADAPTER_KEYS,
    )
    problems = contract_problems(block, needles)
    assert not problems, "\n".join("T513: " + problem for problem in problems)

    mutants = (
        ("the module name changed", block.replace("style_adapter_<language>.py", "style_adapter_<lang>.py")),
        ("the entry point renamed", block.replace("`check_files(files, thresholds)`", "`run_checks(files, thresholds)`")),
        ("discovery by file name dropped", block.replace(ADAPTER_DISCOVERY, "named by a registry file")),
        ("the standard library rule weakened", block.replace(ADAPTER_STDLIB, "imports its own dependencies")),
        ("the returned key set narrowed", block.replace("`threshold` and `detail`", "and `detail`")),
    )
    for label, mutated in mutants:
        assert mutated != block, "T513: the mutant " + label + " changes nothing"
        assert contract_problems(mutated, needles), "T513: the check stays green with " + label


def test_the_check_prints_one_evidence_document_and_one_human_line_in_a_clean_tree(run, tmp_path):
    """checks contract T514: the check prints one evidence document and no other byte under --json, one human line without it and exits 0 on a clean tree"""
    repo = git_repo(tmp_path / "repo", {"README.md": "# Clean\n"})

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", "HEAD", "--json"], cwd=repo)
    assert result.code == 0, str(result)
    assert result.out.endswith("\n"), str(result)
    assert result.out.count("\n") == 1, str(result)
    document = json.loads(result.out)
    assert set(document) == set(TOP_LEVEL_KEYS), str(result)
    assert document["schema"] == SCHEMA, str(result)
    assert document["tool"] == TOOL_ID, str(result)
    assert document["files"] == [], str(result)
    assert document["findings"] == [], str(result)

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", "HEAD"], cwd=repo)
    assert result.code == 0, str(result)
    lines = result.out.splitlines()
    assert len(lines) == 1, str(result)
    assert lines[0].startswith("style_check: "), str(result)


def test_the_files_rows_carry_the_language_a_null_adapter_and_the_changed_lines(run, tmp_path):
    """checks contract T515: the files rows carry the language of the closed suffix table, a null adapter and the new-side changed lines of the range"""
    base_tree = {"pkg/keep.java": "class Keep {\n}\n"}
    branch_tree = {
        "pkg/added.java": "class Added {\n}\n",
        "pkg/keep.java": "class Keep {\n}\n\n\nclass Extra {\n}\n",
        "notes/today.md": "# Notes\n",
    }
    file_rows = (
        {
            "path": "pkg/added.java",
            "language": "java",
            "adapter": None,
            "changedLines": [1, 2],
        },
        {
            "path": "pkg/keep.java",
            "language": "java",
            "adapter": None,
            "changedLines": [3, 4, 5, 6],
        },
    )
    repo = git_repo(tmp_path / "repo", base_tree)
    base = git_head(repo)
    write_files(repo, branch_tree)
    git_commit(repo, "the branch commit")

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"], cwd=repo)

    assert result.code == 0, str(result)
    document = json.loads(result.out)
    assert document["files"] == list(file_rows), str(result)
    assert [row["path"] for row in document["files"]] == [
        "pkg/added.java",
        "pkg/keep.java",
    ], str(result)
    assert "notes/today.md" not in [row["path"] for row in document["files"]], str(result)
    assert document["findings"] == [], str(result)


def test_the_findings_carry_the_eight_keys_the_det_ids_and_the_blocking_exit_code(run, tmp_path):
    """checks contract T516: the findings carry the eight keys and the det.F<n> ids of the path, line and rule order, and the gate is the class-A finding"""
    repo = git_repo(tmp_path / "repo", BASE_TREE)
    base = git_head(repo)
    write_files(repo, BRANCH_TREE)
    git_commit(repo, "the branch commit")

    scripts = staged_scripts(tmp_path / "all", FINDING_CANDIDATES)
    command = [sys.executable, str(scripts / "style_check.py"), "check", "--base", base, "--json"]

    result = run(command, cwd=repo)

    assert result.code == 1, str(result)
    document = json.loads(result.out)
    findings = document["findings"]
    assert [set(finding) for finding in findings] == [set(FINDING_KEYS)] * 4, str(result)
    assert [
        (finding["id"], finding["path"], finding["line"], finding["rule"], finding["class"])
        for finding in findings
    ] == list(ORDERED_FINDINGS), str(result)
    assert [row["adapter"] for row in document["files"]] == [
        "style_adapter_python.py",
        "style_adapter_python.py",
    ], str(result)

    scripts = staged_scripts(tmp_path / "only-b", [FINDING_CANDIDATES[1]])
    command = [sys.executable, str(scripts / "style_check.py"), "check", "--base", base, "--json"]

    result = run(command, cwd=repo)

    assert result.code == 0, str(result)
    document = json.loads(result.out)
    assert [finding["id"] for finding in document["findings"]] == ["det.F1"], str(result)
    assert [finding["class"] for finding in document["findings"]] == ["B"], str(result)


def test_a_refused_invocation_a_config_and_a_source_file_exit_two_naming_the_path(run, tmp_path):
    """checks contract T517: an unresolvable --base, a --config file that is not a JSON object, a missing --config file, an unknown subcommand, a changed .py file that is not UTF-8 text and an adapter finding outside the closed keys or the style. namespace exit 2 with empty stdout and the offending path on stderr"""
    repo = git_repo(tmp_path / "repo", BASE_TREE)
    base = git_head(repo)
    write_files(repo, BRANCH_TREE)
    git_commit(repo, "the branch commit")

    broken = git_repo(tmp_path / "broken", BASE_TREE)
    broken_base = git_head(broken)
    (broken / "pkg" / "broken.py").write_bytes(NOT_UTF8)
    git_commit(broken, "a file that is not UTF-8 text")

    write_files(tmp_path, {"config.json": DEGENERATE_CONFIG})
    config = tmp_path / "config.json"
    absent = tmp_path / "absent.json"
    severity = staged_scripts(tmp_path / "severity", [SEVERITY_CANDIDATE])
    outside = staged_scripts(tmp_path / "outside", [OUTSIDE_STYLE_CANDIDATE])

    cases = (
        (
            "an unresolvable base",
            [sys.executable, str(STYLE_CHECK), "check", "--base", "no-such-ref", "--json"],
            repo,
            "no-such-ref",
        ),
        (
            "a config file that is not a JSON object",
            [
                sys.executable,
                str(STYLE_CHECK),
                "check",
                "--base",
                base,
                "--config",
                str(config),
                "--json",
            ],
            repo,
            str(config),
        ),
        (
            "a missing config file",
            [
                sys.executable,
                str(STYLE_CHECK),
                "check",
                "--base",
                base,
                "--config",
                str(absent),
                "--json",
            ],
            repo,
            str(absent),
        ),
        (
            "an unknown subcommand",
            [sys.executable, str(STYLE_CHECK), "run"],
            repo,
            "run",
        ),
        (
            "a changed file that is not UTF-8 text",
            [sys.executable, str(STYLE_CHECK), "check", "--base", broken_base, "--json"],
            broken,
            "pkg/broken.py",
        ),
        (
            "an adapter finding carrying a severity key",
            [sys.executable, str(severity / "style_check.py"), "check", "--base", base, "--json"],
            repo,
            "style_adapter_python.py",
        ),
        (
            "an adapter finding outside the style. namespace",
            [sys.executable, str(outside / "style_check.py"), "check", "--base", base, "--json"],
            repo,
            "style_adapter_python.py",
        ),
    )

    for label, command, cwd, named in cases:
        result = run(command, cwd=cwd)
        assert result.code == 2, f"T517: {label}\n{result}"
        assert result.out == "", f"T517: {label}\n{result}"
        assert result.err.startswith("style_check: "), f"T517: {label}\n{result}"
        assert named in result.err, f"T517: {label}\n{result}"


NON_OBJECT_ADAPTER = '''CANDIDATES = [None]


def check_files(files, thresholds):
    """Return a finding that is not an object."""
    return list(CANDIDATES)
'''


def test_a_non_object_adapter_finding_is_refused_with_exit_two(run, tmp_path):
    """checks contract T518: an adapter finding that is not an object exits 2 naming the adapter instead of crashing"""
    repo = git_repo(tmp_path / "repo", BASE_TREE)
    base = git_head(repo)
    write_files(repo, BRANCH_TREE)
    git_commit(repo, "the branch commit")
    scripts = tmp_path / "scripts"
    copy_tree(STYLE_CHECK, scripts / "style_check.py")
    write_files(scripts, {"style_adapter_python.py": NON_OBJECT_ADAPTER})

    result = run(
        [sys.executable, str(scripts / "style_check.py"), "check", "--base", base, "--json"],
        cwd=repo,
    )

    assert result.code == 2, str(result)
    assert result.out == "", str(result)
    assert result.err.startswith("style_check: "), str(result)
    assert "style_adapter_python.py" in result.err, str(result)


def test_a_non_utf8_byte_in_a_removed_diff_line_exits_zero(run, tmp_path):
    """checks contract T519: a non-UTF-8 byte carried by a removed diff line does not crash the command"""
    repo = git_repo(tmp_path / "repo", {"pkg/legacy.py": "def legacy():\n    return 1\n"})
    (repo / "pkg" / "legacy.py").write_bytes(b"def legacy():\n    return \xff\n")
    git_commit(repo, "a line holding a byte outside UTF-8")
    base = git_head(repo)
    write_files(repo, {"pkg/legacy.py": "def legacy():\n    return 2\n"})
    git_commit(repo, "a line that replaces the byte outside UTF-8")

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"], cwd=repo)

    assert result.code == 0, str(result)
    document = json.loads(result.out)
    assert document["files"] == [
        {
            "path": "pkg/legacy.py",
            "language": "python",
            "adapter": "style_adapter_python.py",
            "changedLines": [2],
        }
    ], str(result)


def test_a_changed_path_with_pathspec_syntax_keeps_its_changed_lines(run, tmp_path):
    """checks contract T520: a changed path carrying pathspec syntax keeps its own changed lines"""
    repo = git_repo(tmp_path / "repo", {"pkg/check1.py": "x = 1\n"})
    base = git_head(repo)
    write_files(
        repo,
        {"pkg/check1.py": "x = 1\ny = 2\n", "pkg/check[1].py": "z = 3\n"},
    )
    git_commit(repo, "a file whose name carries a bracket class")

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"], cwd=repo)

    assert result.code == 0, str(result)
    document = json.loads(result.out)
    by_path = {row["path"]: row["changedLines"] for row in document["files"]}
    assert by_path == {"pkg/check1.py": [2], "pkg/check[1].py": [1]}, str(result)


def absent_problems(module, name):
    """Return one problem line when the module exposes no callable `name`."""
    if callable(getattr(module, name, None)):
        return []
    return ["the module exposes no " + name]


def source_of(module, name):
    """Return the source text of the callable `name` of `module`, or an empty string when it is absent."""
    found = getattr(module, name, None)
    return inspect.getsource(found) if callable(found) else ""


def parameter_names(module, name):
    """Return the parameter names of the callable `name` of `module` in order."""
    found = getattr(module, name, None)
    if not callable(found):
        return ()
    return tuple(inspect.signature(found).parameters)


def record_shape_problems(module, name, parameter, record):
    """Return one problem line when the annotation of `parameter` in `name` does not name the shape `record`."""
    found = getattr(module, name, None)
    if not callable(found):
        return [name + " is absent, so " + parameter + " names no " + record]
    hint = typing.get_type_hints(found).get(parameter)
    shape = getattr(module, record, None)
    if shape is None or shape not in typing.get_args(hint):
        return [
            name
            + " names "
            + repr(hint)
            + " at "
            + parameter
            + " instead of the shape "
            + record
        ]
    return []


def run_step_problems(module):
    """Return one problem line per defect of the run step and the entry point that feeds it."""
    problems = absent_problems(module, "run")
    if problems:
        return problems
    parameters = parameter_names(module, "run")
    if parameters != ("root", "base", "config", "as_json"):
        problems.append(
            "the run step takes "
            + repr(parameters)
            + " instead of the repository root, the base, the config and the json flag"
        )
    returned = typing.get_type_hints(module.run).get("return")
    if returned is not int:
        problems.append("the run step returns " + repr(returned) + " instead of an exit code")
    if "Path.cwd()" in source_of(module, "run"):
        problems.append("the run step reads the working directory itself")
    entry = source_of(module, "main")
    if "Path.cwd()" not in entry:
        problems.append("the entry point does not hand the working directory to the run step")
    if "run(" not in entry:
        problems.append("the entry point does not call the run step")
    return problems


def range_step_problems(module, source):
    """Return one problem line per defect of the one range diff step."""
    problems = absent_problems(module, "range_diff")
    if problems:
        return problems
    parameters = parameter_names(module, "range_diff")
    if parameters != ("root", "base", "refusal", "options", "path"):
        problems.append(
            "the range diff step takes "
            + repr(parameters)
            + " instead of the repository root, the base, the refusal of the caller, the options and the path"
        )
    for literal in ('"--no-renames"', '"...HEAD"', '"--"'):
        found = source.count(literal)
        if found != 1:
            problems.append(
                "the module carries the range diff literal "
                + literal
                + " "
                + str(found)
                + " time(s) instead of once"
            )
    for name in ("changed_paths", "changed_lines"):
        if "range_diff(" not in source_of(module, name):
            problems.append(name + " does not issue its range diff through the range diff step")
    return problems


def rule_class_problems(module):
    """Return one problem line per defect of the closed rule class and the gate that asks it."""
    rule_class = getattr(module, "RuleClass", None)
    if not (
        isinstance(rule_class, type)
        and issubclass(rule_class, str)
        and issubclass(rule_class, Enum)
    ):
        return ["the module carries no rule class closed to the declared classes"]
    problems = []
    members = [member.value for member in rule_class]
    if members != list(RULE_CLASSES):
        problems.append("the rule class holds the values " + repr(members))
    if not inspect.ismethod(getattr(rule_class, "blocks", None)):
        problems.append("the rule class carries no classmethod answering the blocking case")
    else:
        for value, expected in (("A", True), ("B", False), ("C", False), ("D", False)):
            answered = rule_class.blocks(value)
            if answered is not expected:
                problems.append(
                    "blocks("
                    + repr(value)
                    + ") answers "
                    + repr(answered)
                    + " instead of "
                    + repr(expected)
                )
    if "RuleClass.blocks(" not in source_of(module, "exit_code"):
        problems.append("the exit code does not ask the rule class")
    for name in ("CLASSES", "BLOCKING_CLASS"):
        if hasattr(module, name):
            problems.append("the module still carries the string constant " + name)
    return problems


def signature_problems(module):
    """Return one problem line per defect of the emission and adapter signatures naming the declared record shapes."""
    problems = []
    document = getattr(module, "EvidenceDocument", None)
    if not (
        isinstance(document, type)
        and issubclass(document, dict)
        and hasattr(document, "__annotations__")
    ):
        problems.append("the module declares no evidence document shape")
    elif tuple(document.__annotations__) != TOP_LEVEL_KEYS:
        problems.append(
            "the evidence document shape carries " + repr(tuple(document.__annotations__))
        )
    for name, parameters in (
        ("findings_refusal", ("returned", "rows", "adapter")),
        ("evidence", ("base", "rows", "findings")),
        ("exit_code", ("findings",)),
        ("human_line", ("rows", "findings")),
    ):
        taken = parameter_names(module, name)
        if taken != parameters:
            problems.append(name + " takes " + repr(taken) + " instead of " + repr(parameters))
    for name, parameter, record in (
        ("findings_refusal", "rows", "FileRecord"),
        ("evidence", "rows", "FileRecord"),
        ("evidence", "findings", "FindingRecord"),
        ("exit_code", "findings", "FindingRecord"),
        ("human_line", "rows", "FileRecord"),
        ("human_line", "findings", "FindingRecord"),
    ):
        problems += record_shape_problems(module, name, parameter, record)
    hints = {}
    for name in ("findings_refusal", "evidence", "exit_code", "human_line"):
        found = getattr(module, name, None)
        if callable(found):
            hints[name] = typing.get_type_hints(found)
    named_return = hints.get("findings_refusal", {}).get("returned")
    if named_return is not object:
        problems.append(
            "findings_refusal names " + repr(named_return) + " at returned instead of object"
        )
    returned = hints.get("evidence", {}).get("return")
    if returned is not document:
        problems.append(
            "evidence returns " + repr(returned) + " instead of the evidence document shape"
        )
    returned = hints.get("exit_code", {}).get("return")
    if returned is not int:
        problems.append("exit_code returns " + repr(returned) + " instead of an exit code")
    returned = hints.get("human_line", {}).get("return")
    if returned is not str:
        problems.append("human_line returns " + repr(returned) + " instead of one line")
    return problems


def test_the_style_check_module_takes_the_repository_root_and_names_its_declared_shapes():
    """checks contract T521: the style_check module takes the repository root as a parameter of its run step, issues its range diff from one step, carries the rule class as a closed type and names its record shapes at every boundary"""
    module = script(STYLE_CHECK)
    source = STYLE_CHECK.read_text(encoding="utf-8")
    problems = (
        run_step_problems(module)
        + range_step_problems(module, source)
        + rule_class_problems(module)
        + signature_problems(module)
    )
    assert not problems, "\n".join("T521: " + problem for problem in problems)
