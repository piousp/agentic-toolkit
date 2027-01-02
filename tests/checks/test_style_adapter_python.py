"""Cases for the Python adapter of the style check."""

import ast
import inspect
import json
import sys

from support.cli import script
from support.paths import ROOT
from support.trees import git_commit, git_head, git_repo, write_files

ADAPTER = (
    ROOT / "skills" / "coding" / "pablo-coding-style" / "scripts" / "style_adapter_python.py"
)
STYLE_CHECK = (
    ROOT / "skills" / "coding" / "pablo-coding-style" / "scripts" / "style_check.py"
)
CHECKS = ROOT / "skills" / "coding" / "pablo-coding-style" / "references" / "checks.md"
CANDIDATE_KEYS = (
    "rule",
    "class",
    "path",
    "line",
    "value",
    "threshold",
    "detail",
)


def adapter():
    """Return the imported Python adapter module."""
    return script(ADAPTER)


def measure(monkeypatch, tmp_path, source, changed_lines=None, thresholds=None):
    """Write `source` as sample.py under `tmp_path` and return the adapter findings."""
    (tmp_path / "sample.py").write_text(source, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    lines = list(range(1, len(source.splitlines()) + 1)) if changed_lines is None else changed_lines
    row = {
        "path": "sample.py",
        "language": "python",
        "adapter": ADAPTER.name,
        "changedLines": lines,
    }
    return adapter().check_files([row], {} if thresholds is None else thresholds)


def branch_source(branches):
    """Return a module holding one function with `branches` if statements."""
    lines = ["def branching(value):", "    result = 0"]
    for index in range(branches):
        lines.append(f"    if value == {index}: result += 1")
    lines.append("    return result")
    return "\n".join(lines) + "\n"


def nested_source(depth):
    """Return a module holding one function with `depth` nested if statements."""
    lines = ["def deep(value):"]
    for level in range(depth):
        lines.append("    " * (level + 1) + "if value:")
    lines.append("    " * (depth + 1) + "return 1")
    lines.append("    return 0")
    return "\n".join(lines) + "\n"


def long_source(length):
    """Return a module holding one function spanning exactly `length` source lines."""
    lines = ["def long_function(value):", "    result = value"]
    filler = length - 3
    for index in range(filler):
        lines.append("" if index % 2 == 0 else "    # filler comment")
    lines.append("    return result")
    return "\n".join(lines) + "\n"


def of_rule(findings, rule):
    """Return the findings carrying `rule`."""
    return [finding for finding in findings if finding["rule"] == rule]


def test_a_function_with_cyclomatic_complexity_equal_to_the_threshold_is_clean(monkeypatch, tmp_path):
    """checks python adapter T528: a changed function with cyclomatic complexity 20 emits no cyclomatic finding"""
    findings = measure(monkeypatch, tmp_path, branch_source(19))

    assert of_rule(findings, "style.cyclomatic") == [], findings
    assert [finding["rule"] for finding in findings] == ["style.cognitive"], findings


def test_a_function_one_over_the_cyclomatic_threshold_is_blocked(monkeypatch, tmp_path):
    """checks python adapter T529: a changed function with cyclomatic complexity 21 emits one class-A cyclomatic finding with threshold 20 and value 21"""
    findings = measure(monkeypatch, tmp_path, branch_source(20))

    cyclomatic = of_rule(findings, "style.cyclomatic")
    assert len(cyclomatic) == 1, findings
    finding = cyclomatic[0]
    assert set(finding) == set(CANDIDATE_KEYS), finding
    assert finding["rule"] == "style.cyclomatic", finding
    assert finding["class"] == "A", finding
    assert finding["path"] == "sample.py", finding
    assert finding["line"] == 1, finding
    assert finding["value"] == 21, finding
    assert finding["threshold"] == 20, finding
    assert finding["detail"], finding


def test_a_function_nested_exactly_four_deep_is_clean(monkeypatch, tmp_path):
    """checks python adapter T530: a changed function nested four control structures deep emits no nesting finding"""
    findings = measure(monkeypatch, tmp_path, nested_source(4))

    assert of_rule(findings, "style.nesting") == [], findings


def test_a_function_nested_five_deep_is_blocked(monkeypatch, tmp_path):
    """checks python adapter T531: a changed function nested five control structures deep emits one class-A nesting finding with threshold 4 and value 5"""
    findings = measure(monkeypatch, tmp_path, nested_source(5))

    nesting = of_rule(findings, "style.nesting")
    assert len(nesting) == 1, findings
    finding = nesting[0]
    assert set(finding) == set(CANDIDATE_KEYS), finding
    assert finding["rule"] == "style.nesting", finding
    assert finding["class"] == "A", finding
    assert finding["path"] == "sample.py", finding
    assert finding["line"] == 1, finding
    assert finding["value"] == 5, finding
    assert finding["threshold"] == 4, finding
    assert finding["detail"], finding


def test_a_function_of_exactly_fifty_source_lines_is_clean(monkeypatch, tmp_path):
    """checks python adapter T532: a changed function spanning exactly 50 source lines, blanks and comments counted, emits no length finding"""
    source = long_source(50)
    assert len(source.splitlines()) == 50, source
    assert "" in source.splitlines(), source
    assert "    # filler comment" in source.splitlines(), source

    findings = measure(monkeypatch, tmp_path, source)

    assert of_rule(findings, "style.function-length") == [], findings


def test_a_function_of_fifty_one_source_lines_is_blocked(monkeypatch, tmp_path):
    """checks python adapter T533: a changed function spanning 51 source lines emits one class-A length finding with threshold 50 and value 51"""
    source = long_source(51)
    assert len(source.splitlines()) == 51, source

    findings = measure(monkeypatch, tmp_path, source)

    length = of_rule(findings, "style.function-length")
    assert len(length) == 1, findings
    finding = length[0]
    assert set(finding) == set(CANDIDATE_KEYS), finding
    assert finding["rule"] == "style.function-length", finding
    assert finding["class"] == "A", finding
    assert finding["path"] == "sample.py", finding
    assert finding["line"] == 1, finding
    assert finding["value"] == 51, finding
    assert finding["threshold"] == 50, finding
    assert finding["detail"], finding


def test_every_changed_function_emits_one_cognitive_signal_with_a_null_threshold(monkeypatch, tmp_path):
    """checks python adapter T534: every changed function emits exactly one class-B cognitive finding with a null threshold and the measured score"""
    source = (
        "def plain():\n"
        "    return 1\n"
        "\n"
        "\n"
        "def branchy(value):\n"
        "    if value > 0:\n"
        "        if value > 1:\n"
        "            return 2\n"
        "        return 1\n"
        "    return 0\n"
    )

    findings = measure(monkeypatch, tmp_path, source)

    cognitive = of_rule(findings, "style.cognitive")
    assert [(finding["line"], finding["value"]) for finding in cognitive] == [(1, 0), (5, 3)], findings
    for finding in cognitive:
        assert set(finding) == set(CANDIDATE_KEYS), finding
        assert finding["rule"] == "style.cognitive", finding
        assert finding["class"] == "B", finding
        assert finding["path"] == "sample.py", finding
        assert finding["threshold"] is None, finding
        assert finding["detail"], finding


def test_a_run_whose_only_findings_are_class_b_exits_zero(run, tmp_path):
    """checks python adapter T535: a run whose only findings are class-B cognitive signals exits 0 through the check command"""
    repo = git_repo(tmp_path / "repo", {"README.md": "# Clean\n"})
    base = git_head(repo)
    write_files(repo, {"pkg/clean.py": branch_source(19)})
    git_commit(repo, "a clean function")

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"], cwd=repo)

    assert result.code == 0, str(result)
    document = json.loads(result.out)
    assert document["files"][0]["adapter"] == "style_adapter_python.py", str(result)
    findings = document["findings"]
    assert [finding["rule"] for finding in findings] == ["style.cognitive"], str(result)
    assert [finding["class"] for finding in findings] == ["B"], str(result)
    assert [finding["id"] for finding in findings] == ["det.F1"], str(result)


def test_a_run_with_a_crossed_class_a_threshold_exits_one(run, tmp_path):
    """checks python adapter T536: a run with a crossed cyclomatic threshold exits 1 through the check command"""
    repo = git_repo(tmp_path / "repo", {"README.md": "# Clean\n"})
    base = git_head(repo)
    write_files(repo, {"pkg/branching.py": branch_source(20)})
    git_commit(repo, "a branchy function")

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"], cwd=repo)

    assert result.code == 1, str(result)
    document = json.loads(result.out)
    blocking = [finding for finding in document["findings"] if finding["class"] == "A"]
    assert [finding["rule"] for finding in blocking] == ["style.cyclomatic"], str(result)
    assert blocking[0]["value"] == 21, str(result)
    assert blocking[0]["threshold"] == 20, str(result)


def test_an_untouched_over_threshold_function_emits_no_finding(run, tmp_path):
    """checks python adapter T537: an over-threshold function whose lines the diff does not touch emits no finding"""
    big = branch_source(20)
    repo = git_repo(tmp_path / "repo", {"pkg/module.py": big})
    base = git_head(repo)
    write_files(repo, {"pkg/module.py": big + "\n\ndef touched():\n    return 1\n"})
    git_commit(repo, "a clean function beside an untouched one")

    result = run([sys.executable, str(STYLE_CHECK), "check", "--base", base, "--json"], cwd=repo)

    assert result.code == 0, str(result)
    document = json.loads(result.out)
    findings = document["findings"]
    assert [finding["rule"] for finding in findings] == ["style.cognitive"], str(result)
    assert findings[0]["line"] == len(big.splitlines()) + 3, str(result)
    assert findings[0]["value"] == 0, str(result)


def test_the_dotted_complexity_keys_override_the_module_constants_and_an_absent_key_keeps_its_constant(monkeypatch, tmp_path):
    """checks python adapter T538: each dotted complexity key sets the limit it names at and over its value while an absent key keeps 20, 4 or 50"""
    empty = measure(monkeypatch, tmp_path, branch_source(20))
    assert [(finding["value"], finding["threshold"]) for finding in of_rule(empty, "style.cyclomatic")] == [(21, 20)]

    cyclomatic = {"complexity.cyclomatic": 5}
    at_cyclomatic = measure(monkeypatch, tmp_path, branch_source(4), thresholds=cyclomatic)
    assert of_rule(at_cyclomatic, "style.cyclomatic") == [], at_cyclomatic
    over_cyclomatic = measure(monkeypatch, tmp_path, branch_source(5), thresholds=cyclomatic)
    assert [
        (finding["value"], finding["threshold"])
        for finding in of_rule(over_cyclomatic, "style.cyclomatic")
    ] == [(6, 5)], over_cyclomatic

    depth = {"complexity.depth": 2}
    at_depth = measure(monkeypatch, tmp_path, nested_source(2), thresholds=depth)
    assert of_rule(at_depth, "style.nesting") == [], at_depth
    over_depth = measure(monkeypatch, tmp_path, nested_source(3), thresholds=depth)
    assert [(finding["value"], finding["threshold"]) for finding in of_rule(over_depth, "style.nesting")] == [(3, 2)]

    length = {"complexity.length": 10}
    at_length = measure(monkeypatch, tmp_path, long_source(10), thresholds=length)
    assert of_rule(at_length, "style.function-length") == [], at_length
    over_length = measure(monkeypatch, tmp_path, long_source(11), thresholds=length)
    assert [
        (finding["value"], finding["threshold"])
        for finding in of_rule(over_length, "style.function-length")
    ] == [(11, 10)], over_length

    absent_depth = measure(monkeypatch, tmp_path, nested_source(5), thresholds={"complexity.cyclomatic": 100})
    assert [(finding["value"], finding["threshold"]) for finding in of_rule(absent_depth, "style.nesting")] == [(5, 4)]
    assert of_rule(absent_depth, "style.cyclomatic") == [], absent_depth

    absent_cyclomatic = measure(monkeypatch, tmp_path, branch_source(20), thresholds={"complexity.depth": 100})
    assert [
        (finding["value"], finding["threshold"])
        for finding in of_rule(absent_cyclomatic, "style.cyclomatic")
    ] == [(21, 20)], absent_cyclomatic

    raised_length = measure(monkeypatch, tmp_path, long_source(51), thresholds={"complexity.length": 100})
    assert of_rule(raised_length, "style.function-length") == [], raised_length
    absent_length = measure(monkeypatch, tmp_path, long_source(51), thresholds={"complexity.depth": 100})
    assert [
        (finding["value"], finding["threshold"])
        for finding in of_rule(absent_length, "style.function-length")
    ] == [(51, 50)], absent_length


def test_the_adapter_imports_the_standard_library_only_and_shells_out_to_no_tool():
    """checks python adapter T539: the adapter imports the standard library only and shells out to no tool"""
    source = ADAPTER.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "T539: the adapter uses a relative import"
            if node.module:
                imported.append(node.module.split(".")[0])

    assert imported, "T539: the adapter imports nothing"
    foreign = sorted(set(imported) - set(sys.stdlib_module_names))
    assert not foreign, "T539: the adapter imports modules outside the standard library: " + repr(foreign)
    shelling = sorted(set(imported) & {"subprocess", "os", "shutil", "pty"})
    assert not shelling, "T539: the adapter imports a shell-out module: " + repr(shelling)


def test_the_checks_contract_publishes_the_four_python_rules():
    """checks python adapter T540: the checks contract publishes the four rules with their class and limit"""
    text = CHECKS.read_text(encoding="utf-8")
    rows = (
        "| `style.cyclomatic` | `A` | cyclomatic complexity over 20 |",
        "| `style.nesting` | `A` | control structure nesting over 4 |",
        "| `style.function-length` | `A` | more than 50 source lines from the `def` line to its last statement, blank and comment lines included |",
        "| `style.cognitive` | `B` | none; recorded as a signal with a null threshold |",
    )
    for row in rows:
        assert row in text, "T540: checks.md does not carry " + row


def test_the_else_clause_of_a_try_statement_counts_one_cognitive_point(monkeypatch, tmp_path):
    """checks python adapter T541: a changed function whose only else clause is the else of a try statement scores 2 for the except handler and the else"""
    source = (
        "def guarded(value):\n"
        "    try:\n"
        "        value = 1\n"
        "    except ValueError:\n"
        "        value = 2\n"
        "    else:\n"
        "        value = 3\n"
    )

    findings = measure(monkeypatch, tmp_path, source)

    cognitive = of_rule(findings, "style.cognitive")
    assert len(cognitive) == 1, findings
    finding = cognitive[0]
    assert set(finding) == set(CANDIDATE_KEYS), finding
    assert finding["rule"] == "style.cognitive", finding
    assert finding["class"] == "B", finding
    assert finding["path"] == "sample.py", finding
    assert finding["line"] == 1, finding
    assert finding["value"] == 2, finding
    assert finding["threshold"] is None, finding
    assert finding["detail"], finding


def test_a_file_saved_with_a_utf8_bom_is_measured_instead_of_skipped(monkeypatch, tmp_path):
    """checks python adapter T542: a changed file saved with a leading UTF-8 BOM emits one class-A cyclomatic finding with value 21 and threshold 20"""
    source = branch_source(20)
    (tmp_path / "sample.py").write_bytes(b"\xef\xbb\xbf" + source.encode("utf-8"))
    monkeypatch.chdir(tmp_path)
    row = {
        "path": "sample.py",
        "language": "python",
        "adapter": ADAPTER.name,
        "changedLines": list(range(1, len(source.splitlines()) + 1)),
    }

    findings = adapter().check_files([row], {})

    cyclomatic = of_rule(findings, "style.cyclomatic")
    assert len(cyclomatic) == 1, findings
    finding = cyclomatic[0]
    assert set(finding) == set(CANDIDATE_KEYS), finding
    assert finding["rule"] == "style.cyclomatic", finding
    assert finding["class"] == "A", finding
    assert finding["path"] == "sample.py", finding
    assert finding["line"] == 1, finding
    assert finding["value"] == 21, finding
    assert finding["threshold"] == 20, finding
    assert finding["detail"], finding


def test_the_node_kind_scores_come_from_a_dispatch_table_instead_of_an_isinstance_chain():
    """checks python adapter: every AST node kind the cognitive scorer handles is dispatched through the module-level _NODE_SCORERS table and _score carries no isinstance check"""
    module = adapter()
    table = getattr(module, "_NODE_SCORERS", None)
    assert table is not None, "the adapter exposes no _NODE_SCORERS dispatch table"
    kinds = [
        ast.If,
        ast.For,
        ast.AsyncFor,
        ast.While,
        ast.IfExp,
        ast.BoolOp,
        ast.ExceptHandler,
        ast.With,
        ast.AsyncWith,
        ast.Match,
        ast.comprehension,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
    ]
    kinds.append(ast.Try)
    if hasattr(ast, "TryStar"):
        kinds.append(ast.TryStar)

    missing = [kind.__name__ for kind in kinds if kind not in table]
    assert not missing, missing
    for kind in kinds:
        scorer = table[kind]
        assert callable(scorer), kind.__name__
        signature = inspect.signature(scorer)
        required = [
            parameter
            for parameter in signature.parameters.values()
            if parameter.default is inspect.Parameter.empty
            and parameter.kind
            in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        assert len(required) == 2, (kind.__name__, str(signature))

    source = inspect.getsource(module._score)
    assert "isinstance" not in source, source

    fallback = ast.parse("value = 1").body[0]
    assert type(fallback) not in table, type(fallback).__name__
    assert module._score(fallback, 0) == 0


def test_the_for_async_for_and_while_scores_share_one_loop_scorer():
    """checks python adapter: the For, AsyncFor and While scorers share one _loop_score helper that the sources of _for_score and _while_score each call"""
    module = adapter()
    shared = getattr(module, "_loop_score", None)
    assert callable(shared), "the adapter exposes no _loop_score helper"
    for name in ("_for_score", "_while_score"):
        source = inspect.getsource(getattr(module, name))
        assert "_loop_score(" in source, (name, source)


def test_the_module_folds_node_scores_through_one_body_score_helper():
    """checks python adapter: the module source holds a single sum(_score( fold and that fold lies inside _body_score, so every scorer and the child-fold fallback delegates to the helper"""
    module = adapter()
    source = ADAPTER.read_text(encoding="utf-8")
    assert source.count("sum(_score(") == 1, source.count("sum(_score(")
    helper = inspect.getsource(module._body_score)
    assert "sum(_score(" in helper, helper


def test_the_if_scorer_scores_its_else_clause_through_the_else_score_helper():
    """checks python adapter: _if_score delegates the else clause of an if statement to the _else_score helper, so an if with an else scores two and an if without one scores one"""
    module = adapter()
    source = inspect.getsource(module._if_score)
    assert "_else_score(" in source, source
    assert "1 + _body_score(" not in source, source
    with_else = ast.parse("if ready:\n    act()\nelse:\n    wait()\n").body[0]
    without_else = ast.parse("if ready:\n    act()\n").body[0]
    assert module._if_score(with_else, 0) == 2
    assert module._if_score(without_else, 0) == 1


def test_the_last_line_of_a_function_node_is_read_through_one_helper():
    """checks python adapter: _last_line is the single reader of a function node's end line, reached by _touched and _span, and falls back to the def line when end_lineno is absent"""
    module = adapter()
    helper = getattr(module, "_last_line", None)
    assert callable(helper), "the adapter exposes no _last_line helper"
    source = ADAPTER.read_text(encoding="utf-8")
    helper_source = inspect.getsource(helper)
    assert helper_source.count("end_lineno") >= 1, helper_source
    assert source.count("end_lineno") == helper_source.count("end_lineno"), (
        source.count("end_lineno"),
        helper_source.count("end_lineno"),
    )
    for name in ("_touched", "_span"):
        assert "_last_line(" in inspect.getsource(getattr(module, name)), name

    node = ast.parse("def sample():\n    value = 1\n    return value\n").body[0]
    assert node.end_lineno == 3, node.end_lineno
    assert helper(node) == 3
    node.end_lineno = None
    assert helper(node) == 1
