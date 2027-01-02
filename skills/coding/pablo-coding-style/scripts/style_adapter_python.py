#!/usr/bin/env python3
"""Measure the changed Python functions of the files the style check hands over.

The adapter exposes `check_files(files, thresholds)` and returns the findings of
its language, each one carrying the seven keys `rule`, `class`, `path`, `line`,
`value`, `threshold` and `detail`. It imports the Python standard library only
and shells out to no tool.

A function is changed when a changed line of the file lies between its `def`
line and its last line, both inclusive. Every measurement is anchored at the
`def` line of the function.

Measurements:

- Cyclomatic complexity is 1 plus one per `if`, `for`, `async for`, `while`,
  `except` handler, conditional expression, comprehension `for`, comprehension
  `if`, non-wildcard `match` case and each extra operand of a boolean operator.
  A value over the cyclomatic limit (20 by default) is a `style.cyclomatic`
  finding of class `A`.
- Nesting depth is the deepest chain of `if`, `for`, `async for`, `while`,
  `try`, `with`, `async with` and `match` statements, with an `elif` chain at
  the depth of its first `if`. A depth over the nesting limit (4 by default) is
  a `style.nesting` finding of class `A`.
- Function length is the span from the `def` line to the last statement of the
  function in source lines, blank and comment lines included. A span over the
  function-length limit (50 by default) is a `style.function-length` finding
  of class `A`.
- Cognitive complexity adds one per `if`, `else if`, `else`, loop, `except`,
  `match`, conditional expression and boolean operator, plus one per enclosing
  nesting level for the structures that nest. Every changed function emits one
  `style.cognitive` finding of class `B` with a null threshold, whatever its
  score.
- A nested `def` or `async def` is measured as its own function and its body
  adds nothing to the metrics of the function that encloses it; a `lambda` is
  an expression of the enclosing function and its body counts into the metrics
  of that function.
- The three thresholds are read from `complexity.cyclomatic`,
  `complexity.depth` and `complexity.length` of `thresholds`, each falling back
  on the module constant 20, 4 or 50 when its key is absent.
- A file that cannot be read as UTF-8 text or does not parse as Python is
  skipped.
"""

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, List, Mapping, Optional, Sequence, Set, Tuple, TypedDict, Union

CYCLOMATIC_THRESHOLD: int = 20
NESTING_THRESHOLD: int = 4
FUNCTION_LENGTH_THRESHOLD: int = 50

CYCLOMATIC_KEY: str = "complexity.cyclomatic"
DEPTH_KEY: str = "complexity.depth"
LENGTH_KEY: str = "complexity.length"

CYCLOMATIC_RULE: str = "style.cyclomatic"
NESTING_RULE: str = "style.nesting"
LENGTH_RULE: str = "style.function-length"
COGNITIVE_RULE: str = "style.cognitive"

BLOCKING_CLASS: str = "A"
SIGNAL_CLASS: str = "B"

FunctionNode = Union[ast.FunctionDef, ast.AsyncFunctionDef]
FUNCTION_NODES: Tuple[type, ...] = (ast.FunctionDef, ast.AsyncFunctionDef)
TRY_NODES: Tuple[type, ...] = (
    (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)
)
CONTROL_NODES: Tuple[type, ...] = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    *TRY_NODES,
    ast.With,
    ast.AsyncWith,
    ast.Match,
)


class FileRow(TypedDict):
    """One row of the adapter's language, as the command hands it."""

    path: str
    language: str
    adapter: Optional[str]
    changedLines: List[int]


Candidate = TypedDict(
    "Candidate",
    {
        "rule": str,
        "class": str,
        "path": str,
        "line": int,
        "value": int,
        "threshold": Optional[int],
        "detail": str,
    },
)


@dataclass(frozen=True)
class Limits:
    """The three complexity limits one invocation measures against."""

    cyclomatic: int
    depth: int
    length: int


def _limits(thresholds: Mapping[str, Any]) -> Limits:
    return Limits(
        cyclomatic=thresholds.get(CYCLOMATIC_KEY, CYCLOMATIC_THRESHOLD),
        depth=thresholds.get(DEPTH_KEY, NESTING_THRESHOLD),
        length=thresholds.get(LENGTH_KEY, FUNCTION_LENGTH_THRESHOLD),
    )


def check_files(
    files: Sequence[FileRow],
    thresholds: Mapping[str, Any],
) -> List[Candidate]:
    """Return the findings of the changed functions of every file row."""
    limits = _limits(thresholds)
    findings: List[Candidate] = []
    for row in files:
        findings.extend(_file_findings(row, limits))
    return findings


def _file_findings(row: FileRow, limits: Limits) -> List[Candidate]:
    path = str(row["path"])
    changed = {int(line) for line in row.get("changedLines") or ()}
    if not changed:
        return []
    source = _read(path)
    if source is None:
        return []
    tree = _parse(source, path)
    if tree is None:
        return []
    functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, FUNCTION_NODES) and _touched(node, changed)
    ]
    findings: List[Candidate] = []
    for node in sorted(functions, key=lambda item: (item.lineno, item.col_offset)):
        findings.extend(_function_findings(path, node, limits))
    return findings


def _read(path: str) -> Optional[str]:
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def _parse(source: str, path: str) -> Optional[ast.AST]:
    try:
        return ast.parse(source, filename=path)
    except SyntaxError:
        return None


def _last_line(node: FunctionNode) -> int:
    return node.end_lineno if node.end_lineno is not None else node.lineno


def _touched(node: FunctionNode, changed: Set[int]) -> bool:
    return any(node.lineno <= line <= _last_line(node) for line in changed)


def _threshold_finding(
    rule: str,
    threshold: int,
    path: str,
    node: FunctionNode,
    value: int,
    detail: str,
) -> Optional[Candidate]:
    if value <= threshold:
        return None
    return _candidate(
        rule, BLOCKING_CLASS, path, node.lineno, value, threshold, detail
    )


def _function_findings(path: str, node: FunctionNode, limits: Limits) -> List[Candidate]:
    complexity = _cyclomatic(node)
    depth = _nesting(node)
    span = _span(node)
    blocking = [
        _threshold_finding(
            CYCLOMATIC_RULE,
            limits.cyclomatic,
            path,
            node,
            complexity,
            f"cyclomatic complexity {complexity} exceeds the threshold {limits.cyclomatic}",
        ),
        _threshold_finding(
            NESTING_RULE,
            limits.depth,
            path,
            node,
            depth,
            f"nesting depth {depth} exceeds the threshold {limits.depth}",
        ),
        _threshold_finding(
            LENGTH_RULE,
            limits.length,
            path,
            node,
            span,
            f"the function spans {span} source lines, over the threshold {limits.length}",
        ),
    ]
    findings = [finding for finding in blocking if finding is not None]
    score = _cognitive(node)
    findings.append(
        _candidate(
            COGNITIVE_RULE,
            SIGNAL_CLASS,
            path,
            node.lineno,
            score,
            None,
            f"cognitive complexity {score} is recorded as a signal",
        )
    )
    return findings


def _candidate(
    rule: str,
    rule_class: str,
    path: str,
    line: int,
    value: int,
    threshold: Optional[int],
    detail: str,
) -> Candidate:
    return {
        "rule": rule,
        "class": rule_class,
        "path": path,
        "line": line,
        "value": value,
        "threshold": threshold,
        "detail": detail,
    }


def _span(node: FunctionNode) -> int:
    return _last_line(node) - node.lineno + 1


def _cyclomatic(node: FunctionNode) -> int:
    total = 1
    for child in _body_nodes(node):
        if isinstance(
            child,
            (
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ExceptHandler,
                ast.IfExp,
            ),
        ):
            total += 1
        elif isinstance(child, ast.BoolOp):
            total += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            total += 1 + len(child.ifs)
        elif isinstance(child, ast.match_case):
            total += 0 if _wildcard(child.pattern) else 1
    return total


def _body_nodes(function: FunctionNode) -> Iterator[ast.AST]:
    stack: List[ast.AST] = list(function.body)
    while stack:
        node = stack.pop()
        if isinstance(node, FUNCTION_NODES):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _wildcard(pattern: ast.AST) -> bool:
    return (
        isinstance(pattern, ast.MatchAs)
        and pattern.pattern is None
        and pattern.name is None
    )


def _nesting(function: FunctionNode) -> int:
    deepest = 0
    stack: List[Tuple[ast.AST, int]] = [(child, 0) for child in function.body]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, FUNCTION_NODES):
            continue
        if isinstance(node, ast.If):
            depth += 1
            deepest = max(deepest, depth)
            stack.extend((child, depth) for child in node.body)
            if _else_if(node.orelse):
                stack.append((node.orelse[0], depth - 1))
            else:
                stack.extend((child, depth) for child in node.orelse)
            continue
        if isinstance(node, CONTROL_NODES):
            depth += 1
            deepest = max(deepest, depth)
            stack.extend((child, depth) for child in ast.iter_child_nodes(node))
            continue
        stack.extend((child, depth) for child in ast.iter_child_nodes(node))
    return deepest


def _else_if(orelse: Sequence[ast.stmt]) -> bool:
    return len(orelse) == 1 and isinstance(orelse[0], ast.If)


def _cognitive(function: FunctionNode) -> int:
    return _body_score(function.body, 0)


def _score(node: ast.AST, nesting: int) -> int:
    return _NODE_SCORERS.get(type(node), _child_score)(node, nesting)


def _if_score(node: ast.If, nesting: int, is_else_if: bool = False) -> int:
    score = 1 if is_else_if else 1 + nesting
    score += _score(node.test, nesting)
    score += _body_score(node.body, nesting + 1)
    orelse = node.orelse
    if _else_if(orelse):
        score += _if_score(orelse[0], nesting, True)
    else:
        score += _else_score(orelse, nesting)
    return score


def _loop_score(
    node: Union[ast.For, ast.AsyncFor, ast.While], nesting: int, header: ast.AST
) -> int:
    return (
        1
        + nesting
        + _score(header, nesting)
        + _body_score(node.body, nesting + 1)
        + _else_score(node.orelse, nesting)
    )


def _for_score(node: Union[ast.For, ast.AsyncFor], nesting: int) -> int:
    return _loop_score(node, nesting, node.iter)


def _while_score(node: ast.While, nesting: int) -> int:
    return _loop_score(node, nesting, node.test)


def _if_exp_score(node: ast.IfExp, nesting: int) -> int:
    return (
        1
        + nesting
        + _score(node.test, nesting)
        + _score(node.body, nesting)
        + _score(node.orelse, nesting)
    )


def _bool_op_score(node: ast.BoolOp, nesting: int) -> int:
    return 1 + _body_score(node.values, nesting)


def _try_score(node: ast.Try, nesting: int) -> int:
    return (
        _body_score(node.body, nesting)
        + _body_score(node.handlers, nesting)
        + _else_score(node.orelse, nesting)
        + _body_score(node.finalbody, nesting)
    )


def _except_handler_score(node: ast.ExceptHandler, nesting: int) -> int:
    return 1 + nesting + _body_score(node.body, nesting + 1)


def _with_score(node: Union[ast.With, ast.AsyncWith], nesting: int) -> int:
    return _body_score(node.items, nesting) + _body_score(node.body, nesting)


def _match_score(node: ast.Match, nesting: int) -> int:
    score = 1 + nesting + _score(node.subject, nesting)
    for case in node.cases:
        if case.guard is not None:
            score += _score(case.guard, nesting)
        score += _body_score(case.body, nesting + 1)
    return score


def _comprehension_score(node: ast.comprehension, nesting: int) -> int:
    score = 1 + _score(node.iter, nesting)
    score += _body_score(node.ifs, nesting)
    return score


def _skip_score(node: ast.AST, nesting: int) -> int:
    return 0


def _child_score(node: ast.AST, nesting: int) -> int:
    return _body_score(ast.iter_child_nodes(node), nesting)


_NODE_SCORERS: Mapping[type, Callable[[ast.AST, int], int]] = {
    ast.FunctionDef: _skip_score,
    ast.AsyncFunctionDef: _skip_score,
    ast.If: _if_score,
    ast.For: _for_score,
    ast.AsyncFor: _for_score,
    ast.While: _while_score,
    ast.IfExp: _if_exp_score,
    ast.BoolOp: _bool_op_score,
    **{node: _try_score for node in TRY_NODES},
    ast.ExceptHandler: _except_handler_score,
    ast.With: _with_score,
    ast.AsyncWith: _with_score,
    ast.Match: _match_score,
    ast.comprehension: _comprehension_score,
}


def _body_score(nodes: Iterable[ast.AST], nesting: int) -> int:
    return sum(_score(child, nesting) for child in nodes)


def _else_score(nodes: Sequence[ast.AST], nesting: int) -> int:
    if not nodes:
        return 0
    return 1 + _body_score(nodes, nesting + 1)
