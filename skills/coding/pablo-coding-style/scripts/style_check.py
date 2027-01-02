#!/usr/bin/env python3
"""Check the changed range of a repository against the style rules and print the evidence.

The command reads the repository under check from the current working directory
and takes `check --base REF [--config FILE] [--json]`: with `--json` it writes
one `agentic-checks/evidence/v1` document on stdout and no other byte, and
without it one human line opening `style_check: ` with the same exit code. The
config file is `<root>/checks.config.json` unless `--config FILE` names one, its
flat keys override the built-in defaults and its value must satisfy the closed
schema of `references/checks.md`, or the command refuses with exit 2.

Exit codes: 0 no blocking finding, 1 at least one class-A finding, 2 refusal.
"""

import argparse
import importlib.util
import json
import math
import re
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import ModuleType
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    NoReturn,
    Optional,
    Sequence,
    Tuple,
    TypedDict,
    Union,
)

SCHEMA: str = "agentic-checks/evidence/v1"
TOOL_ID: str = "style.rules"
TOP_LEVEL_KEYS: Tuple[str, ...] = ("schema", "tool", "base", "files", "findings")
FILE_KEYS: Tuple[str, ...] = ("path", "language", "adapter", "changedLines")
CANDIDATE_KEYS: Tuple[str, ...] = (
    "rule",
    "class",
    "path",
    "line",
    "value",
    "threshold",
    "detail",
)
FINDING_KEYS: Tuple[str, ...] = ("id",) + CANDIDATE_KEYS
SUFFIX_LANGUAGES: Mapping[str, str] = {
    ".py": "python",
    ".java": "java",
    ".scala": "scala",
    ".js": "javascript",
    ".ts": "typescript",
}
ADAPTER_MODULE: str = "style_adapter_{language}.py"
ADAPTER_ENTRY: str = "check_files"
ID_PREFIX: str = "det.F"
RULE_PREFIX: str = "style."
PREFIX: str = "style_check:"
COMMAND_LINE: str = "command line"
REFUSAL_CODE: int = 2
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

COVERAGE_MIN: int = 80
COMPLEXITY_CYCLOMATIC: int = 20
COMPLEXITY_DEPTH: int = 4
COMPLEXITY_LENGTH: int = 50
DUPLICATION_MAX: int = 5
MUTATION_HIGH: int = 80
MUTATION_LOW: int = 60
MUTATION_BREAK: Optional[int] = None
MUTATION_TIMEOUT_FACTOR: float = 1.5
MUTATION_TIMEOUT_MS: int = 5000
MUTATION_BUDGET_MS: Optional[int] = 60000
MUTATION_OVERHEAD_MS: int = 0

CONFIG_NAME: str = "checks.config.json"
SEVERITY_PREFIX: str = "severity."
SEVERITY_VALUES: Tuple[str, ...] = ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")
SEVERITY_RULES: Tuple[str, ...] = (
    "style.cyclomatic",
    "style.nesting",
    "style.function-length",
    "style.cognitive",
)


class RuleClass(str, Enum):
    """The closed set of rule classes a finding carries, and the class that blocks the check."""

    A = "A"
    B = "B"
    C = "C"

    @classmethod
    def blocks(cls, value: str) -> bool:
        """Return whether a finding of the class `value` blocks the check."""
        return cls.A.value == value


class Kind(str, Enum):
    """The closed set of value shapes a threshold key admits."""

    INTEGER = "an integer"
    NULLABLE_INTEGER = "an integer or null"
    NUMBER = "a number"


@dataclass(frozen=True)
class Threshold:
    """One threshold key: the default value it takes and the shape its value admits."""

    default: Any
    kind: Kind


def _is_integer(value: Any) -> bool:
    """Return whether `value` is an integer and not a boolean."""
    return isinstance(value, int) and _is_number(value)


def _is_nullable_integer(value: Any) -> bool:
    """Return whether `value` is null or an integer and not a boolean."""
    return value is None or _is_integer(value)


def _is_finite(value: Any) -> bool:
    """Return whether `value` is an integer or a float of finite magnitude."""
    return not isinstance(value, float) or math.isfinite(value)


def _is_number(value: Any) -> bool:
    """Return whether `value` is a finite integer or float and not a boolean."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and _is_finite(value)
    )


THRESHOLDS: Mapping[str, Threshold] = {
    "coverage.min": Threshold(COVERAGE_MIN, Kind.INTEGER),
    "complexity.cyclomatic": Threshold(COMPLEXITY_CYCLOMATIC, Kind.INTEGER),
    "complexity.depth": Threshold(COMPLEXITY_DEPTH, Kind.INTEGER),
    "complexity.length": Threshold(COMPLEXITY_LENGTH, Kind.INTEGER),
    "duplication.max": Threshold(DUPLICATION_MAX, Kind.INTEGER),
    "mutation.high": Threshold(MUTATION_HIGH, Kind.INTEGER),
    "mutation.low": Threshold(MUTATION_LOW, Kind.INTEGER),
    "mutation.break": Threshold(MUTATION_BREAK, Kind.NULLABLE_INTEGER),
    "mutation.timeoutFactor": Threshold(MUTATION_TIMEOUT_FACTOR, Kind.NUMBER),
    "mutation.timeoutMs": Threshold(MUTATION_TIMEOUT_MS, Kind.INTEGER),
    "mutation.budgetMs": Threshold(MUTATION_BUDGET_MS, Kind.NULLABLE_INTEGER),
    "mutation.overheadMs": Threshold(MUTATION_OVERHEAD_MS, Kind.INTEGER),
}

DEFAULTS: Mapping[str, Any] = {
    key: threshold.default for key, threshold in THRESHOLDS.items()
}

KIND_PREDICATES: Mapping[Kind, Callable[[Any], bool]] = {
    Kind.INTEGER: _is_integer,
    Kind.NULLABLE_INTEGER: _is_nullable_integer,
    Kind.NUMBER: _is_number,
}


class FileRecord(TypedDict):
    """One row of the `files` key of the evidence document."""

    path: str
    language: str
    adapter: Optional[str]
    changedLines: List[int]


CandidateRecord = TypedDict(
    "CandidateRecord",
    {
        "rule": str,
        "class": str,
        "path": str,
        "line": int,
        "value": Any,
        "threshold": Any,
        "detail": str,
    },
)
FindingRecord = TypedDict(
    "FindingRecord",
    {
        "id": str,
        "rule": str,
        "class": str,
        "path": str,
        "line": int,
        "value": Any,
        "threshold": Any,
        "detail": str,
    },
)


class EvidenceDocument(TypedDict):
    """The evidence document of the check."""

    schema: str
    tool: str
    base: str
    files: List[FileRecord]
    findings: List[FindingRecord]


@dataclass(frozen=True)
class Refusal:
    """One refusal: the offending path and the reason the command stopped."""

    path: str
    detail: str


class ClosedParser(argparse.ArgumentParser):
    """The parser of the closed invocation, refusing every other one with exit 2."""

    def error(self, message: str) -> NoReturn:
        """Write the refusal line of an invocation outside the closed shape and exit 2."""
        raise SystemExit(refuse(Refusal(COMMAND_LINE, message)))


def build_parser() -> argparse.ArgumentParser:
    """Return the parser of the `check` subcommand and its options."""
    parser = ClosedParser(prog="style_check", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="emit the evidence of the range base...HEAD")
    check.add_argument("--base", required=True, help="the commit the range starts at")
    check.add_argument(
        "--config",
        default=None,
        help="JSON object overriding the built-in thresholds for this run",
    )
    check.add_argument(
        "--json",
        action="store_true",
        help="print the evidence document instead of the human line",
    )
    return parser


def git_output(root: Path, *arguments: str) -> Tuple[int, str]:
    """Return the exit code and the stdout of one git command run in the repository at `root`."""
    completed = subprocess.run(
        ["git", "--literal-pathspecs", "-C", str(root), *arguments],
        capture_output=True,
    )
    return completed.returncode, completed.stdout.decode("utf-8", "surrogateescape")


def resolve_base(root: Path, ref: str) -> Union[str, Refusal]:
    """Return the commit id that `ref` names in the repository at `root`, or the refusal."""
    code, output = git_output(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    commit = output.strip()
    if code != 0 or not commit:
        return Refusal(ref, "no commit named by the base")
    return commit


def range_diff(
    root: Path,
    base: str,
    refusal: Refusal,
    options: Sequence[str],
    path: Optional[str] = None,
) -> Union[str, Refusal]:
    """Return the stdout of the range diff of `root` under `options`, or the refusal of the caller."""
    arguments = ["diff", "--no-renames", *options, base + "...HEAD", "--"]
    if path is not None:
        arguments.append(path)
    code, output = git_output(root, *arguments)
    if code != 0:
        return refusal
    return output


def changed_paths(root: Path, base: str) -> Union[List[str], Refusal]:
    """Return the paths the range `base...HEAD` changes in `root`, or the refusal."""
    output = range_diff(
        root,
        base,
        Refusal(base, "the range base...HEAD cannot be read"),
        ("--name-only", "-z", "--diff-filter=d"),
    )
    if isinstance(output, Refusal):
        return output
    return [path for path in output.split("\0") if path]


def changed_lines(root: Path, base: str, path: str) -> Union[List[int], Refusal]:
    """Return the ascending new-side line numbers the range touches in `path`, or the refusal."""
    output = range_diff(
        root,
        base,
        Refusal(path, "the range base...HEAD cannot be read for this path"),
        ("-U0",),
        path,
    )
    if isinstance(output, Refusal):
        return output
    touched = set()
    for line in output.splitlines():
        hunk = HUNK_RE.match(line)
        if hunk is None:
            continue
        start = int(hunk.group(1))
        count = int(hunk.group(2)) if hunk.group(2) is not None else 1
        touched.update(range(start, start + count))
    return sorted(touched)


def adapter_path(scripts: Path, language: str) -> Path:
    """Return the path the adapter of `language` takes inside `scripts`."""
    return scripts / ADAPTER_MODULE.format(language=language)


def load_adapter(scripts: Path, language: str) -> Union[Optional[ModuleType], Refusal]:
    """Return the adapter of `language`, None when it is absent, or the refusal."""
    path = adapter_path(scripts, language)
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        return Refusal(path.name, "the module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as error:
        return Refusal(path.name, describe(error))
    return module


def describe(error: Exception) -> str:
    """Return the one-line detail of a failure."""
    return f"{type(error).__name__}: {error}"


def findings_refusal(
    returned: object,
    rows: Sequence[FileRecord],
    adapter: str,
) -> Optional[Refusal]:
    """Return the refusal of the first adapter finding outside the closed shape, or None."""
    paths = [row["path"] for row in rows]
    if not isinstance(returned, (list, tuple)):
        return Refusal(adapter, "returned " + type(returned).__name__ + " instead of findings")
    for finding in returned:
        if not isinstance(finding, Mapping):
            return Refusal(
                adapter,
                "returned a finding that is not an object: " + type(finding).__name__,
            )
        if set(finding) != set(CANDIDATE_KEYS):
            keys = ", ".join(sorted(str(key) for key in finding))
            return Refusal(adapter, "returned a finding outside the closed key set: " + keys)
        if not str(finding["rule"]).startswith(RULE_PREFIX):
            rule = str(finding["rule"])
            return Refusal(adapter, "returned the rule " + rule + " outside the namespace " + RULE_PREFIX)
        if finding["path"] not in paths:
            return Refusal(adapter, "returned a finding for the path " + str(finding["path"]))
    return None


def collect_findings(
    rows: Sequence[FileRecord],
    thresholds: Mapping[str, Any],
    scripts: Path,
) -> Union[List[CandidateRecord], Refusal]:
    """Return the candidate findings of every language whose adapter exists, or the refusal."""
    by_language: Dict[str, List[FileRecord]] = {}
    for row in rows:
        by_language.setdefault(row["language"], []).append(row)
    candidates: List[CandidateRecord] = []
    for language, language_rows in by_language.items():
        adapter = load_adapter(scripts, language)
        if isinstance(adapter, Refusal):
            return adapter
        if adapter is None:
            continue
        name = adapter_path(scripts, language).name
        try:
            returned = getattr(adapter, ADAPTER_ENTRY)(list(language_rows), dict(thresholds))
        except Exception as error:
            return Refusal(name, describe(error))
        refused = findings_refusal(returned, language_rows, name)
        if refused is not None:
            return refused
        candidates.extend(returned)
    return candidates


def assign_ids(candidates: Sequence[CandidateRecord]) -> List[FindingRecord]:
    """Return the findings with their `det.F<n>` ids in path, line and rule order."""
    ordered = sorted(candidates, key=lambda item: (item["path"], item["line"], item["rule"]))
    return [
        {**candidate, "id": ID_PREFIX + str(index)}
        for index, candidate in enumerate(ordered, start=1)
    ]


def readable(root: Path, path: str) -> Optional[Refusal]:
    """Return the refusal of a changed file that cannot be read as UTF-8 text, or None."""
    try:
        (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return Refusal(path, "not readable as UTF-8 text: " + describe(error))
    return None


def file_rows(root: Path, base: str, scripts: Path) -> Union[List[FileRecord], Refusal]:
    """Return one row per changed path of a language of the suffix table, or the refusal."""
    paths = changed_paths(root, base)
    if isinstance(paths, Refusal):
        return paths
    rows: List[FileRecord] = []
    for path in sorted(paths):
        language = SUFFIX_LANGUAGES.get(Path(path).suffix)
        if language is None:
            continue
        refused = readable(root, path)
        if refused is not None:
            return refused
        touched = changed_lines(root, base, path)
        if isinstance(touched, Refusal):
            return touched
        adapter = adapter_path(scripts, language)
        rows.append(
            {
                "path": path,
                "language": language,
                "adapter": adapter.name if adapter.is_file() else None,
                "changedLines": touched,
            }
        )
    return rows


def severity_refusal(key: str, value: Any) -> Optional[Refusal]:
    """Return the refusal of a `severity.<rule>` entry outside the published family, or None."""
    rule = key[len(SEVERITY_PREFIX):]
    if rule not in SEVERITY_RULES:
        return Refusal(key, "is not a finding rule name")
    if value not in SEVERITY_VALUES:
        return Refusal(key, "is not one of " + ", ".join(SEVERITY_VALUES))
    return None


def threshold_refusal(config: Mapping[str, Any]) -> Optional[Refusal]:
    """Return the refusal of the first config entry outside the closed schema, or None."""
    for key, value in config.items():
        if key.startswith(SEVERITY_PREFIX):
            refused = severity_refusal(key, value)
            if refused is not None:
                return refused
            continue
        threshold = THRESHOLDS.get(key)
        if threshold is None:
            return Refusal(key, "is not a threshold key")
        if not KIND_PREDICATES[threshold.kind](value):
            return Refusal(key, "is not " + threshold.kind.value)
    return None


def config_file(root: Path, config: Optional[str]) -> Optional[str]:
    """Return the config path of a run: the flag, else the root file when present, else None."""
    if config is not None:
        return config
    candidate = root / CONFIG_NAME
    if candidate.is_file():
        return str(candidate)
    return None


def _reject_constant(name: str) -> NoReturn:
    """Raise when a JSON body carries the non-standard constant `name`."""
    raise ValueError(name + " is not a JSON number")


def read_config(path: Optional[str]) -> Union[Mapping[str, Any], Refusal]:
    """Return the effective thresholds of the config file at `path`, or the refusal."""
    if path is None:
        return dict(DEFAULTS)
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return Refusal(path, "cannot be read as UTF-8 text: " + describe(error))
    try:
        config = json.loads(text, parse_constant=_reject_constant)
    except ValueError as error:
        return Refusal(path, "is not valid JSON: " + describe(error))
    if not isinstance(config, dict):
        return Refusal(path, "is not a JSON object")
    refused = threshold_refusal(config)
    if refused is not None:
        return refused
    return {**DEFAULTS, **config}


def refuse(refusal: Refusal) -> int:
    """Write the refusal line on stderr and return the refusal exit code."""
    print(f"{PREFIX} {refusal.path}: {refusal.detail}", file=sys.stderr)
    return REFUSAL_CODE


def evidence(
    base: str,
    rows: Sequence[FileRecord],
    findings: Sequence[FindingRecord],
) -> EvidenceDocument:
    """Return the evidence document of the range."""
    return {
        "schema": SCHEMA,
        "tool": TOOL_ID,
        "base": base,
        "files": list(rows),
        "findings": list(findings),
    }


def exit_code(findings: Sequence[FindingRecord]) -> int:
    """Return 1 when a blocking finding is present and 0 otherwise."""
    if any(RuleClass.blocks(finding["class"]) for finding in findings):
        return 1
    return 0


def human_line(
    rows: Sequence[FileRecord],
    findings: Sequence[FindingRecord],
) -> str:
    """Return the one human line of the check."""
    return f"{PREFIX} {len(rows)} file(s) checked, {len(findings)} finding(s)"


def run(root: Path, base: str, config: Optional[str], as_json: bool) -> int:
    """Run the check on the repository at `root` and return the exit code of the command."""
    commit = resolve_base(root, base)
    if isinstance(commit, Refusal):
        return refuse(commit)
    thresholds = read_config(config_file(root, config))
    if isinstance(thresholds, Refusal):
        return refuse(thresholds)
    scripts = Path(__file__).resolve().parent
    rows = file_rows(root, commit, scripts)
    if isinstance(rows, Refusal):
        return refuse(rows)
    candidates = collect_findings(rows, thresholds, scripts)
    if isinstance(candidates, Refusal):
        return refuse(candidates)
    findings = assign_ids(candidates)
    if as_json:
        print(json.dumps(evidence(commit, rows, findings)))
    else:
        print(human_line(rows, findings))
    return exit_code(findings)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command on the repository at the current directory and return its exit code."""
    args = build_parser().parse_args(argv)
    return run(Path.cwd(), args.base, args.config, args.json)


if __name__ == "__main__":
    sys.exit(main())
