"""Cases for the thresholds config of the pablo-coding-style checks."""

import json
import re
import sys

from support.agent_docs import section
from support.cli import script
from support.paths import ROOT
from support.trees import copy_tree, git_commit, git_head, git_repo, write_files

STYLE_SCRIPTS = ROOT / "skills" / "coding" / "pablo-coding-style" / "scripts"
STYLE_CHECK = STYLE_SCRIPTS / "style_check.py"
STYLE_ADAPTER = STYLE_SCRIPTS / "style_adapter_python.py"
CHECKS = ROOT / "skills" / "coding" / "pablo-coding-style" / "references" / "checks.md"
CONFIG = ROOT / "checks.config.json"
SKILL = ROOT / "skills" / "coding" / "pablo-coding-style" / "SKILL.md"
THRESHOLDS_HEADING = "## Thresholds and defaults"
SKILL_CHECKS_HEADING = "## Checks"
RULES_HEADING = "## Rules"
ADAPTER_HEADING = "## Adapter protocol"
RULE_ROW = re.compile(r"^\| `(style\.[a-z-]+)` \|", re.MULTILINE)
JSON_FENCE = re.compile(r"```json\n(.*?)```", re.DOTALL)
PUBLISHED_DEFAULTS = (
    ("coverage.min", 80),
    ("complexity.cyclomatic", 20),
    ("complexity.depth", 4),
    ("complexity.length", 50),
    ("duplication.max", 5),
    ("mutation.high", 80),
    ("mutation.low", 60),
    ("mutation.break", None),
    ("mutation.timeoutFactor", 1.5),
    ("mutation.timeoutMs", 5000),
    ("mutation.budgetMs", 60000),
    ("mutation.overheadMs", 0),
)
CONSTANT_NAMES = (
    ("coverage.min", "COVERAGE_MIN"),
    ("complexity.cyclomatic", "COMPLEXITY_CYCLOMATIC"),
    ("complexity.depth", "COMPLEXITY_DEPTH"),
    ("complexity.length", "COMPLEXITY_LENGTH"),
    ("duplication.max", "DUPLICATION_MAX"),
    ("mutation.high", "MUTATION_HIGH"),
    ("mutation.low", "MUTATION_LOW"),
    ("mutation.break", "MUTATION_BREAK"),
    ("mutation.timeoutFactor", "MUTATION_TIMEOUT_FACTOR"),
    ("mutation.timeoutMs", "MUTATION_TIMEOUT_MS"),
    ("mutation.budgetMs", "MUTATION_BUDGET_MS"),
    ("mutation.overheadMs", "MUTATION_OVERHEAD_MS"),
)
ADAPTER_CONSTANTS = (
    ("complexity.cyclomatic", "CYCLOMATIC_THRESHOLD"),
    ("complexity.depth", "NESTING_THRESHOLD"),
    ("complexity.length", "FUNCTION_LENGTH_THRESHOLD"),
)
SEVERITY_VALUES = ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")
SEVERITY_VALUES_SENTENCE = "the value is one of " + ", ".join(
    "`" + value + "`" for value in SEVERITY_VALUES
)
CLOSED_KEYS = (
    "The key set is closed: a key outside it is refused with exit code 2 naming the key,"
    " at any depth."
)
BOOL_REFUSED = "a boolean is refused wherever a number is required"
BREAK_TYPE = "`mutation.break` takes `null` or an integer and never a float"
FACTOR_TYPE = "`mutation.timeoutFactor` takes an integer or a float and never `null`"
BUDGET_TYPE = "`mutation.budgetMs` takes `null` or an integer"
INTEGER_KEYS = "every other key takes an integer"
SEVERITY_FAMILY = "The `severity.<rule>` family is optional and absent from the defaults"
TIMEOUT_FORMULA = (
    "The per-mutant timeout is netTimeMs * timeoutFactor + timeoutMS + overheadMs."
)
BREAK_NULL = "`mutation.break` at `null` never fails the build"
BREAK_NUMERIC = (
    "a numeric `mutation.break` fails the build when the mutation score is under it"
)
BUDGET_CAP = (
    "`mutation.budgetMs` caps a mutation run in wall-clock milliseconds, defaults to `60000`,"
    " and `null` sets no cap."
)
EFFECTIVE_THRESHOLDS = "the effective thresholds"
ADAPTER_CLAUSE = (
    "`thresholds` " + EFFECTIVE_THRESHOLDS + ": the built-in defaults of"
    " `## Thresholds and defaults` overridden by the keys of the config file"
)
STALE_ADAPTER_CLAUSE = "empty when the invocation names none"
SECTION_NEEDLES = (
    CLOSED_KEYS,
    BOOL_REFUSED,
    BREAK_TYPE,
    FACTOR_TYPE,
    BUDGET_TYPE,
    INTEGER_KEYS,
    SEVERITY_FAMILY,
    SEVERITY_VALUES_SENTENCE,
    TIMEOUT_FORMULA,
    BREAK_NULL,
    BREAK_NUMERIC,
    BUDGET_CAP,
)


def flat(value):
    """Return `value` with every run of whitespace collapsed to one space."""
    return " ".join(value.split())


def part(text, heading):
    """Return the section of `text` at `heading`, or an empty string when it is absent."""
    try:
        return section(text, heading)
    except ValueError:
        return ""


def ordered_pairs(raw):
    """Return the key and value pairs of `raw` in document order, or None outside a json object."""
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    return list(parsed.items()) if isinstance(parsed, dict) else None


def document_pairs(block):
    """Return the key and value pairs of the json block of `block`, or None when it carries none."""
    match = JSON_FENCE.search(block)
    return ordered_pairs(match.group(1)) if match else None


def published_rule_names(checks):
    """Return the rule names the `## Rules` table publishes, in the order it lists them."""
    return RULE_ROW.findall(part(checks, RULES_HEADING))


def module_constants(module, table):
    """Return the value of every constant of `table` the `module` declares, keyed by the constant name."""
    return {name: getattr(module, name) for _, name in table if hasattr(module, name)}


def default_problems(constants, defaults, adapter_constants, pairs):
    """Return one line per default of the module surface that disagrees with the document `pairs`."""
    document = dict(pairs)
    problems = [
        "style_check.py declares no constant " + name
        for _, name in CONSTANT_NAMES
        if name not in constants
    ]
    problems += [
        name
        + " reads "
        + repr(constants[name])
        + " where "
        + key
        + " is published as "
        + repr(document.get(key))
        for key, name in CONSTANT_NAMES
        if name in constants and constants[name] != document.get(key)
    ]
    if defaults is None:
        problems.append("style_check.py declares no DEFAULTS")
    elif [tuple(pair) for pair in defaults] != [tuple(pair) for pair in pairs]:
        problems.append("DEFAULTS reads " + repr([tuple(pair) for pair in defaults]))
    problems += [
        name
        + " reads "
        + repr(adapter_constants.get(name))
        + " where "
        + key
        + " is published as "
        + repr(document.get(key))
        for key, name in ADAPTER_CONSTANTS
        if adapter_constants.get(name) != document.get(key)
    ]
    return problems


def default_mutants(constants, defaults, adapter_constants, pairs):
    """Return one mutated argument set per default drift T546 pins."""
    drifted_constants = dict(constants)
    drifted_constants["COMPLEXITY_CYCLOMATIC"] = 21
    dropped = {name: value for name, value in constants.items() if name != "MUTATION_BREAK"}
    drifted_defaults = [
        (key, 21 if key == "complexity.cyclomatic" else value) for key, value in defaults or ()
    ]
    reordered_defaults = list(reversed(list(defaults or ())))
    drifted_adapter = dict(adapter_constants)
    drifted_adapter["NESTING_THRESHOLD"] = 5
    drifted_pairs = [
        (key, 21 if key == "complexity.cyclomatic" else value) for key, value in pairs
    ]
    return (
        ("a module constant drifted", (drifted_constants, defaults, adapter_constants, pairs)),
        ("a module constant dropped", (dropped, defaults, adapter_constants, pairs)),
        ("DEFAULTS dropped", (constants, None, adapter_constants, pairs)),
        ("DEFAULTS drifted", (constants, drifted_defaults, adapter_constants, pairs)),
        ("DEFAULTS reordered", (constants, reordered_defaults, adapter_constants, pairs)),
        ("an adapter constant drifted", (constants, defaults, drifted_adapter, pairs)),
        ("the published document drifted", (constants, defaults, adapter_constants, drifted_pairs)),
    )


def missing_needles(block, needles):
    """Return one line per needle the flattened `block` does not carry."""
    text = flat(block)
    return [
        "the section does not carry " + repr(needle) for needle in needles if needle not in text
    ]


def document_problems(checks, root_text):
    """Return one line per defect the thresholds section and the root config document carry."""
    block = part(checks, THRESHOLDS_HEADING)
    if not block:
        return ["references/checks.md publishes no " + THRESHOLDS_HEADING + " section"]
    problems = []
    pairs = document_pairs(block)
    if pairs is None:
        problems.append("the " + THRESHOLDS_HEADING + " section carries no json document")
    elif pairs != list(PUBLISHED_DEFAULTS):
        problems.append("the published document reads " + repr(pairs))
    thresholds_at = checks.index("\n" + THRESHOLDS_HEADING + "\n")
    rules_at = checks.index("\n" + RULES_HEADING + "\n")
    if thresholds_at < rules_at:
        problems.append("the thresholds section sits before " + RULES_HEADING)
    if not root_text:
        problems.append("the root checks.config.json is absent")
    elif ordered_pairs(root_text) != list(PUBLISHED_DEFAULTS):
        problems.append("the root checks.config.json reads " + repr(ordered_pairs(root_text)))
    problems += missing_needles(block, SECTION_NEEDLES)
    problems += missing_needles(
        block, tuple("`" + name + "`" for name in published_rule_names(checks))
    )
    adapter = part(checks, ADAPTER_HEADING)
    problems += missing_needles(adapter, (ADAPTER_CLAUSE,))
    if STALE_ADAPTER_CLAUSE in flat(adapter):
        problems.append("the adapter protocol still reads " + repr(STALE_ADAPTER_CLAUSE))
    return problems


def mutants(checks, root_text):
    """Return one mutated pair of the contract and the root document per clause T545 pins."""
    drifted_root = dict(PUBLISHED_DEFAULTS)
    drifted_root["complexity.cyclomatic"] = 21
    return (
        (
            "a default drifted in the published document",
            checks.replace('"complexity.cyclomatic": 20', '"complexity.cyclomatic": 21', 1),
            root_text,
        ),
        (
            "a default drifted in the root config",
            checks,
            json.dumps(drifted_root, indent=2) + "\n",
        ),
        (
            "a key dropped from the published document",
            checks.replace(',\n  "mutation.overheadMs": 0', "", 1),
            root_text,
        ),
        (
            "the timeout formula dropped",
            checks.replace(TIMEOUT_FORMULA, "The per-mutant timeout is fixed."),
            root_text,
        ),
        (
            "the closed key sentence dropped",
            checks.replace(CLOSED_KEYS, "The key set is the published keys."),
            root_text,
        ),
        (
            "the boolean refusal dropped",
            checks.replace(BOOL_REFUSED, "a number is a number"),
            root_text,
        ),
        ("a severity value drifted", checks.replace("`NIT`", "`INFO`"), root_text),
        (
            "the break null sentence dropped",
            checks.replace(BREAK_NULL, "`mutation.break` is unused"),
            root_text,
        ),
        (
            "the budget cap sentence dropped",
            checks.replace(BUDGET_CAP, "`mutation.budgetMs` caps a mutation run."),
            root_text,
        ),
        (
            "the adapter clause kept stale",
            checks.replace(
                EFFECTIVE_THRESHOLDS,
                "the object of the config file, " + STALE_ADAPTER_CLAUSE,
            ),
            root_text,
        ),
    )


def test_the_checks_contract_publishes_the_threshold_defaults_the_severity_family_the_timeout_formula_and_the_mutation_rules():
    """checks style config T545: the checks contract publishes the threshold defaults, the severity family, the timeout formula and the mutation rules"""
    checks = CHECKS.read_text(encoding="utf-8")
    root_text = CONFIG.read_text(encoding="utf-8") if CONFIG.is_file() else ""
    problems = document_problems(checks, root_text)
    assert not problems, "\n".join("T545: " + problem for problem in problems)
    for label, mutant_checks, mutant_root in mutants(checks, root_text):
        assert (mutant_checks, mutant_root) != (checks, root_text), (
            "T545: the mutant changes nothing: " + label
        )
        assert document_problems(mutant_checks, mutant_root), (
            "T545: the check stays green with " + label
        )


def test_the_published_defaults_agree_with_the_module_constants_defaults_and_the_adapter_constants():
    """checks style config T546: the published defaults agree with the module constants, DEFAULTS and the adapter constants"""
    checks = CHECKS.read_text(encoding="utf-8")
    pairs = document_pairs(part(checks, THRESHOLDS_HEADING)) or []
    assert pairs, "T546: references/checks.md publishes no threshold document"
    style_check = script(STYLE_CHECK)
    adapter = script(STYLE_ADAPTER)
    constants = module_constants(style_check, CONSTANT_NAMES)
    defaults = list(style_check.DEFAULTS.items()) if hasattr(style_check, "DEFAULTS") else None
    adapter_constants = module_constants(adapter, ADAPTER_CONSTANTS)
    problems = default_problems(constants, defaults, adapter_constants, pairs)
    assert not problems, "\n".join("T546: " + problem for problem in problems)
    for label, mutant in default_mutants(constants, defaults, adapter_constants, pairs):
        assert mutant != (constants, defaults, adapter_constants, pairs), (
            "T546: the mutant changes nothing: " + label
        )
        assert default_problems(*mutant), "T546: the check stays green with " + label


INVALID_CONFIGS = (
    ("an unknown top-level key", {"coverage.min": 80, "unknown.key": 1}, "unknown.key"),
    ("a nested object under an unknown key", {"complexity": {"cyclomatic": 10}}, "complexity"),
    (
        "a nested object under a known key",
        {"complexity.cyclomatic": {"depth": 4}},
        "complexity.cyclomatic",
    ),
    ("a string where an int is required", {"complexity.cyclomatic": "10"}, "complexity.cyclomatic"),
    ("a bool where an int is required", {"coverage.min": True}, "coverage.min"),
    ("a bool where a number is required", {"mutation.timeoutFactor": True}, "mutation.timeoutFactor"),
    ("a bool for mutation.break", {"mutation.break": True}, "mutation.break"),
    ("a bool for mutation.budgetMs", {"mutation.budgetMs": True}, "mutation.budgetMs"),
    ("a null for mutation.timeoutFactor", {"mutation.timeoutFactor": None}, "mutation.timeoutFactor"),
    ("a float for mutation.break", {"mutation.break": 1.5}, "mutation.break"),
    ("a null for an integer key", {"complexity.depth": None}, "complexity.depth"),
    ("a severity rule outside the published rules", {"severity.style.unknown": "HIGH"}, "severity.style.unknown"),
    ("a severity value outside the five", {"severity.style.cyclomatic": "INFO"}, "severity.style.cyclomatic"),
)
NON_STANDARD_JSON = (
    ("a NaN constant", '{"mutation.timeoutFactor": NaN}\n'),
    ("an Infinity constant", '{"mutation.timeoutFactor": Infinity}\n'),
    ("a minus Infinity constant", '{"mutation.timeoutFactor": -Infinity}\n'),
)
NON_FINITE_CONFIGS = (
    (
        "a number key overflowing to infinity",
        '{"mutation.timeoutFactor": 1e400}\n',
        "mutation.timeoutFactor",
    ),
    ("an integer key overflowing to infinity", '{"coverage.min": 1e400}\n', "coverage.min"),
)
FINITE_NUMBERS_CONFIG = {"coverage.min": 90, "mutation.timeoutFactor": 2.5, "mutation.high": 95}
VALID_BOUNDARY_CONFIG = {"mutation.break": 85, "mutation.budgetMs": 1000, "mutation.timeoutFactor": 2.5}
VALID_UNCONSUMED_CONFIG = {
    "coverage.min": 90,
    "mutation.high": 80,
    "mutation.low": 60,
    "mutation.break": None,
    "mutation.timeoutFactor": 2,
    "mutation.timeoutMs": 5000,
    "mutation.overheadMs": 0,
    "mutation.budgetMs": None,
    "severity.style.cyclomatic": "HIGH",
    "severity.style.cognitive": "NIT",
}
DUP_ADAPTER = '''def check_files(files, thresholds):
    """Return one duplication finding per file row."""
    threshold = thresholds.get("duplication.max")
    return [
        {
            "rule": "style.duplication",
            "class": "A",
            "path": row["path"],
            "line": 1,
            "value": 4,
            "threshold": threshold,
            "detail": "duplication 4% exceeds the threshold " + str(threshold),
        }
        for row in files
    ]
'''
SKILL_COMMAND = "python3 <skill-dir>/scripts/style_check.py check --base REF [--json]"
SKILL_NEEDLES = (
    SKILL_COMMAND,
    "Exit codes: `0` no blocking finding, `1` at least one class-`A` finding, `2` a refusal.",
    "Class `A` blocks. Class `B` is evidence for the reviewer and never a bare gate. "
    "Class `C` is a review question.",
    "Severity is applied by the review area and never appears in the evidence document.",
)
MARKER = re.compile(r"\[(?:ALWAYS|NEVER|WHEN)\]")


def refusal_problems(result, named):
    """Return one line per defect of a refused invocation naming `named`."""
    problems = []
    if result.code != 2:
        problems.append("exit code " + str(result.code) + " instead of 2")
    if result.out != "":
        problems.append("stdout is not empty: " + repr(result.out))
    if not result.err.startswith("style_check: "):
        problems.append("stderr does not open with the prefix: " + repr(result.err))
    if named not in result.err:
        problems.append("stderr does not name " + repr(named) + ": " + repr(result.err))
    if result.err.count("\n") != 1:
        problems.append("stderr is not one line: " + repr(result.err))
    return problems


def branching_source(branches):
    """Return a module with one function of cyclomatic complexity `branches + 1`."""
    lines = ["def branching(value):", "    result = 0"]
    for index in range(branches):
        lines.append("    if value == " + str(index) + ": result += 1")
    lines.append("    return result")
    return "\n".join(lines) + "\n"


def skill_section_problems(skill_text):
    """Return one line per defect of the `## Checks` section of SKILL.md."""
    block = part(skill_text, SKILL_CHECKS_HEADING)
    if not block:
        return ["SKILL.md publishes no " + SKILL_CHECKS_HEADING + " section"]
    problems = [
        "the Checks section does not carry " + repr(needle)
        for needle in SKILL_NEEDLES
        if needle not in flat(block)
    ]
    if MARKER.search(block):
        problems.append("the Checks section carries a marker token")
    start = skill_text.index("\n" + SKILL_CHECKS_HEADING + "\n")
    if skill_text[start:].count("\n## ") != 1:
        problems.append("the Checks section is not the last section of SKILL.md")
    return problems


def test_every_config_outside_the_closed_threshold_schema_is_refused_naming_the_key(run, tmp_path):
    """checks style config T547: every config outside the closed threshold schema exits 2 naming its path or key, while the unconsumed keys and a valid severity family are accepted"""
    repo = git_repo(tmp_path / "repo", {"README.md": "# Clean\n"})
    base = git_head(repo)
    config = repo / "checks.config.json"
    command = [sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"]

    config.write_text("{not json", encoding="utf-8")
    problems = refusal_problems(run(command, cwd=repo), str(config))
    assert not problems, "T547 malformed JSON: " + "; ".join(problems)

    config.write_text("[1, 2]\n", encoding="utf-8")
    problems = refusal_problems(run(command, cwd=repo), str(config))
    assert not problems, "T547 JSON array: " + "; ".join(problems)

    for label, body in NON_STANDARD_JSON:
        config.write_text(body, encoding="utf-8")
        result = run(command, cwd=repo)
        problems = refusal_problems(result, str(config))
        if "is not valid JSON" not in result.err:
            problems.append("stderr does not report invalid JSON: " + repr(result.err))
        assert not problems, "T547 " + label + ": " + "; ".join(problems)

    for label, body, key in NON_FINITE_CONFIGS:
        config.write_text(body, encoding="utf-8")
        problems = refusal_problems(run(command, cwd=repo), key)
        assert not problems, "T547 " + label + ": " + "; ".join(problems)

    for label, accepted in (
        ("finite numbers", FINITE_NUMBERS_CONFIG),
        ("boundary values", VALID_BOUNDARY_CONFIG),
    ):
        config.write_text(json.dumps(accepted), encoding="utf-8")
        result = run(command, cwd=repo)
        assert result.code == 0, "T547 " + label + ": " + str(result)
        assert json.loads(result.out)["findings"] == [], "T547 " + label + ": " + str(result)

    absent = tmp_path / "absent.json"
    problems = refusal_problems(
        run(command + ["--config", str(absent)], cwd=repo), str(absent)
    )
    assert not problems, "T547 missing --config path: " + "; ".join(problems)

    for label, mapping, named in INVALID_CONFIGS:
        config.write_text(json.dumps(mapping), encoding="utf-8")
        problems = refusal_problems(run(command, cwd=repo), named)
        assert not problems, "T547 " + label + ": " + "; ".join(problems)

    config.write_text(json.dumps(VALID_UNCONSUMED_CONFIG), encoding="utf-8")
    result = run(command, cwd=repo)
    assert result.code == 0, str(result)
    document = json.loads(result.out)
    assert document["findings"] == [], str(result)

    style_check = script(STYLE_CHECK)
    checks = CHECKS.read_text(encoding="utf-8")
    assert style_check.SEVERITY_RULES == tuple(published_rule_names(checks))
    assert style_check.SEVERITY_VALUES == SEVERITY_VALUES


def test_the_config_reader_returns_the_published_defaults_with_the_validated_file_merged_over_them(tmp_path):
    """checks style config T548: read_config returns DEFAULTS alone for an absent path and DEFAULTS with the validated subset keys overridden for a file"""
    style_check = script(STYLE_CHECK)
    defaults = dict(style_check.DEFAULTS)
    assert style_check.read_config(None) == defaults

    subset = tmp_path / "subset.json"
    subset.write_text(
        json.dumps(
            {
                "complexity.cyclomatic": 10,
                "mutation.break": None,
                "severity.style.cyclomatic": "HIGH",
            }
        ),
        encoding="utf-8",
    )
    expected = dict(defaults)
    expected.update(
        {
            "complexity.cyclomatic": 10,
            "mutation.break": None,
            "severity.style.cyclomatic": "HIGH",
        }
    )
    assert style_check.read_config(str(subset)) == expected

    full = tmp_path / "full.json"
    full.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
    assert style_check.read_config(str(full)) == defaults
    refused = style_check.read_config(str(tmp_path / "absent.json"))
    assert isinstance(refused, style_check.Refusal)
    assert refused.path == str(tmp_path / "absent.json")


def test_a_config_override_binds_the_measurement_and_the_threshold_in_the_evidence(run, tmp_path):
    """checks style config T549: a root override of complexity.cyclomatic 10 blocks a complexity 11 function with threshold 10, an override of duplication.max 3 blocks a staged 4% adapter with threshold 3, --config wins over the root file, and no file equals the default document"""
    repo = git_repo(tmp_path / "repo", {"README.md": "# Clean\n"})
    base = git_head(repo)
    write_files(repo, {"pkg/branching.py": branching_source(10)})
    git_commit(repo, "a function of complexity 11")
    command = [sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"]

    config = repo / "checks.config.json"
    config.write_text(json.dumps({"complexity.cyclomatic": 10}), encoding="utf-8")
    result = run(command, cwd=repo)
    assert result.code == 1, str(result)
    document = json.loads(result.out)
    found = [finding for finding in document["findings"] if finding["rule"] == "style.cyclomatic"]
    assert [(finding["value"], finding["threshold"]) for finding in found] == [(11, 10)], str(result)

    flag = tmp_path / "flag.json"
    config.write_text(json.dumps({"complexity.cyclomatic": 50}), encoding="utf-8")
    flag.write_text(json.dumps({"complexity.cyclomatic": 10}), encoding="utf-8")
    result = run(command + ["--config", str(flag)], cwd=repo)
    assert result.code == 1, str(result)
    document = json.loads(result.out)
    found = [finding for finding in document["findings"] if finding["rule"] == "style.cyclomatic"]
    assert [(finding["value"], finding["threshold"]) for finding in found] == [(11, 10)], str(result)

    config.write_text(json.dumps({"complexity.cyclomatic": 10}), encoding="utf-8")
    flag.write_text(json.dumps({"complexity.cyclomatic": 50}), encoding="utf-8")
    result = run(command + ["--config", str(flag)], cwd=repo)
    assert result.code == 0, str(result)
    document = json.loads(result.out)
    assert [finding for finding in document["findings"] if finding["class"] == "A"] == [], str(result)

    config.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
    with_default = run(command, cwd=repo)
    config.unlink()
    without_file = run(command, cwd=repo)
    assert without_file.code == with_default.code == 0, (without_file, with_default)
    assert json.loads(without_file.out) == json.loads(with_default.out), (without_file, with_default)

    staged = tmp_path / "staged" / "scripts"
    copy_tree(STYLE_CHECK, staged / "style_check.py")
    write_files(staged, {"style_adapter_python.py": DUP_ADAPTER})
    dup_repo = git_repo(tmp_path / "dup", {"README.md": "# Clean\n"})
    dup_base = git_head(dup_repo)
    write_files(dup_repo, {"pkg/dup.py": "def dup():\n    return 1\n"})
    git_commit(dup_repo, "a duplicated change")
    write_files(dup_repo, {"checks.config.json": json.dumps({"duplication.max": 3})})
    result = run(
        [sys.executable, str(staged / "style_check.py"), "check", "--base", dup_base, "--json"],
        cwd=dup_repo,
    )
    assert result.code == 1, str(result)
    document = json.loads(result.out)
    found = [finding for finding in document["findings"] if finding["rule"] == "style.duplication"]
    assert [(finding["value"], finding["threshold"]) for finding in found] == [(4, 3)], str(result)


def test_the_skill_publishes_the_checks_gate_section_at_the_end_of_the_file():
    """checks style config T550: SKILL.md ends with the Checks section naming the command, the three exit codes, the three class gate rules and the severity rule with no marker token"""
    skill = SKILL.read_text(encoding="utf-8")
    problems = skill_section_problems(skill)
    assert not problems, "\n".join("T550: " + problem for problem in problems)
    mutants = (
        ("the command drifted", skill.replace(SKILL_COMMAND, "style_check.py check")),
        ("an exit code dropped", skill.replace("`1` at least one", "at least one")),
        ("the class B sentence weakened", skill.replace("never a bare gate", "sometimes a gate")),
        ("the severity sentence dropped", skill.replace("Severity is applied by the review area", "Severity is applied")),
        ("a marker token inserted", skill + "\n[ALWAYS] run the check.\n"),
    )
    for label, mutated in mutants:
        assert mutated != skill, "T550: the mutant changes nothing: " + label
        assert skill_section_problems(mutated), "T550: the check stays green with " + label


def test_the_style_check_module_states_each_threshold_key_once_and_the_boolean_refusal_once():
    """checks style config T551: the style_check module states each of the twelve threshold keys once and the boolean refusal once"""
    source = STYLE_CHECK.read_text(encoding="utf-8")
    problems = [
        "the module states " + repr(key) + " " + str(source.count('"' + key + '"')) + " times"
        for key, _ in PUBLISHED_DEFAULTS
        if source.count('"' + key + '"') != 1
    ]
    boolean = source.count("isinstance(value, bool)")
    if boolean != 1:
        problems.append("the module states isinstance(value, bool) " + str(boolean) + " times")
    assert not problems, "\n".join("T551: " + problem for problem in problems)
