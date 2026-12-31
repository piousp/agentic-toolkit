#!/usr/bin/env python3
"""Seal a red-then-green TDD cycle into an in-toto Statement v1 certificate.

`certify --phase red` runs the test command in `--cwd`, records the base
commit, the sorted subject rows and the assertion block rooted at the
repository with its SHA-256. `certify --phase green` keeps the red observation
and the base commit, recomputes the subject rows and fills the green counts
from the closed summary table of the four runner families. `verify` rebuilds
the base tree in a temporary directory, stages the red subject rows into it
and replays the red and the green observations and every subject digest.

The limit: the certificate is process evidence and not a quality predictor. It
computes no score, carries no timestamp and no host, and signs nothing; the
ESEM study behind the distinction is at
https://dl.acm.org/doi/10.1145/2652524.2652526.

Exit codes: 0 ok, 1 an evidence refusal or the first mismatch, 2 an input or
environment error (a repository or path the caller must fix, a certificate
that cannot be read, a command that cannot be spawned).

Usage:
  agents/coding/code-implementer/scripts/tdd_certificate.py certify --phase red|green --repo DIR --command CMD --test-file PATH --test-id NAME --certificate FILE [--cwd PATH]
  agents/coding/code-implementer/scripts/tdd_certificate.py verify --certificate FILE --repo DIR
"""

import argparse
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, NotRequired, Optional, Sequence, TypedDict

PREFIX = "tdd_certificate:"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "pablo-tdd-certificate/v1"
TEMP_PREFIX = "tdd-certificate-"
KINDS: tuple[str, ...] = (
    "an object",
    "a string",
    "an integer",
    "a path inside the repository",
)
STATEMENT_FIELDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("predicate",), "an object"),
    (("predicate", "baseCommit"), "a string"),
    (("predicate", "command"), "a string"),
    (("predicate", "cwd"), "a path inside the repository"),
    (("predicate", "testFile"), "a path inside the repository"),
    (("predicate", "testId"), "a string"),
    (("predicate", "red"), "an object"),
    (("predicate", "red", "assertion"), "a string"),
    (("predicate", "red", "assertionSha256"), "a string"),
    (("predicate", "red", "exitCode"), "an integer"),
    (("predicate", "red", "failingTest"), "a string"),
    (("predicate", "green"), "an object"),
    (("predicate", "green", "exitCode"), "an integer"),
    (("predicate", "green", "passed"), "an integer"),
    (("predicate", "green", "failed"), "an integer"),
    (("predicate", "green", "skipped"), "an integer"),
    (("predicate", "green", "total"), "an integer"),
)


class Digest(TypedDict):
    sha256: str


class SubjectRow(TypedDict):
    digest: Digest
    name: str


class RedEvidence(TypedDict):
    assertion: str
    assertionSha256: str
    exitCode: int
    failingTest: str
    subject: list[SubjectRow]


class GreenEvidence(TypedDict):
    exitCode: int
    passed: int
    failed: int
    skipped: int
    total: int


class Predicate(TypedDict):
    baseCommit: str
    command: str
    cwd: str
    green: NotRequired[GreenEvidence]
    red: RedEvidence
    testFile: str
    testId: str


class Statement(TypedDict):
    _type: str
    predicate: Predicate
    predicateType: str
    subject: list[SubjectRow]


@dataclass(frozen=True)
class Counts:
    """The green triple: the passed, failed and skipped counts a summary line yields."""

    passed: int
    failed: int
    skipped: int


@dataclass(frozen=True)
class SummaryRow:
    """One row of the closed summary table: its family, its line and its tokens."""

    family: str
    line: re.Pattern[str]
    counted: tuple[tuple[str, str], ...]
    refused: tuple[str, ...]
    ignored: tuple[str, ...]
    total: str


SUMMARY_PATTERNS: tuple[SummaryRow, ...] = (
    SummaryRow(
        family="pytest",
        line=re.compile(r"^(?:=+ )?(?:\d+ \w+(?:, )?)+ in \d+(?:\.\d+)?s(?: =+)?$"),
        counted=(("passed", "passed"), ("failed", "failed"), ("skipped", "skipped")),
        refused=("error", "errors", "xfailed", "xpassed"),
        ignored=("deselected", "warnings"),
        total="",
    ),
    SummaryRow(
        family="JUnit/Surefire",
        line=re.compile(r"^Tests run: \d+, Failures: \d+, Errors: \d+, Skipped: \d+$"),
        counted=(("Tests run", "total"), ("Failures", "failed"), ("Skipped", "skipped")),
        refused=("Errors",),
        ignored=(),
        total="Tests run",
    ),
    SummaryRow(
        family="Gradle",
        line=re.compile(r"^\d+ tests completed(?:, \d+ failed)?(?:, \d+ skipped)?$"),
        counted=(("tests completed", "total"), ("failed", "failed"), ("skipped", "skipped")),
        refused=(),
        ignored=(),
        total="tests completed",
    ),
    SummaryRow(
        family="Jest",
        line=re.compile(r"^Tests:\s+(?:\d+ \w+(?:, )?)+$"),
        counted=(
            ("passed", "passed"),
            ("failed", "failed"),
            ("skipped", "skipped"),
            ("total", "total"),
        ),
        refused=("todo",),
        ignored=(),
        total="total",
    ),
)


class Refusal(Exception):
    """One refusal of the certificate: the exit code it returns and the fact it names."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Observation:
    """One run of a command or of git: its exit code and its combined output."""

    exit_code: int
    output: str


def git(root: Path, *args: str) -> Observation:
    """Run one git read in root and return its exit code and its output."""
    completed = subprocess.run(
        ["git", "-C", str(root)] + list(args),
        capture_output=True,
        text=True,
    )
    return Observation(completed.returncode, completed.stdout + completed.stderr)


def run_command(command: str, cwd: Path, environment: Mapping[str, str]) -> Observation:
    """Run command in cwd with environment without a shell and return its exit code and its output."""
    child_environment = dict(environment)
    child_environment["NO_COLOR"] = "1"
    child_environment["COLUMNS"] = "80"
    child_environment["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        completed = subprocess.run(
            shlex.split(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            env=child_environment,
        )
    except OSError:
        raise Refusal(2, f"the command cannot be run: {command}") from None
    return Observation(completed.returncode, completed.stdout + completed.stderr)


def repository_root(path: str) -> Path:
    """Return the resolved repository at path, refusing a path that is not the root of one."""
    repo = Path(path)
    if not repo.is_dir():
        raise Refusal(2, f"not a directory: {path}")
    toplevel = git(repo, "rev-parse", "--show-toplevel")
    if toplevel.exit_code != 0:
        raise Refusal(2, f"not a git repository: {path}")
    resolved = repo.resolve()
    root = Path(toplevel.output.strip()).resolve()
    if resolved != root:
        raise Refusal(2, f"not the repository root: {path}: the root is {root}")
    return resolved


def relative_path(repo: Path, text: str) -> str:
    """Return text as its resolved POSIX path relative to repo, refusing a path outside it."""
    try:
        return (repo / text).resolve().relative_to(repo).as_posix()
    except ValueError:
        raise Refusal(2, f"outside the repository: {text}") from None


def require_test_file(repo: Path, test_file: str) -> None:
    """Refuse a test file that is not a file of the tree at repo."""
    if not (repo / test_file).is_file():
        raise Refusal(2, f"no such file: {test_file}")


def rooted(text: str, root: Path) -> str:
    """Replace the tree root, resolved and as spelled, with a dot, longest first."""
    for value in sorted({str(root.resolve()), str(root)}, key=len, reverse=True):
        text = text.replace(value, ".")
    return text


def assertion_of(observation: Observation, test_id: str, root: Path) -> Optional[str]:
    """Return the assertion block of the observation for test_id, rooted at a dot, or none."""
    lines = observation.output.splitlines()
    for index, line in enumerate(lines):
        if test_id not in line:
            continue
        block = [line]
        for following in lines[index + 1 :]:
            if not following.strip():
                break
            block.append(following)
        return rooted("\n".join(block), root)
    return None


def changed_paths(repo: Path, test_file: str) -> tuple[str, ...]:
    """Return the tracked paths that differ from HEAD in repo, the test file excluded."""
    names = git(repo, "diff", "--name-only", "HEAD").output.splitlines()
    return tuple(name for name in names if name and name != test_file)


def subject_rows(repo: Path, test_file: str, certificate: Path) -> tuple[SubjectRow, ...]:
    """Return the sorted subject rows of the tree at repo, the test file included."""
    names: set[str] = set()
    records = git(repo, "status", "--porcelain", "-z", "--untracked-files=all").output.split("\0")
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if len(record) < 4:
            continue
        code = record[:2]
        path = record[3:]
        if code[0] in ("R", "C"):
            index += 1
        if "D" in code or not (repo / path).exists():
            continue
        names.add(path)
    names.add(test_file)
    repository = repo.resolve()
    certificate_path = certificate.resolve()
    if repository in certificate_path.parents:
        names.discard(certificate_path.relative_to(repository).as_posix())
    return tuple(
        {
            "digest": {"sha256": hashlib.sha256((repo / name).read_bytes()).hexdigest()},
            "name": name,
        }
        for name in sorted(names)
    )


def number_beside(text: str, token: str) -> Optional[int]:
    """Return the number text carries beside token, or none when the token is absent."""
    after = re.search(rf"(?<![A-Za-z]){re.escape(token)}\s*:\s*(\d+)", text, re.IGNORECASE)
    if after:
        return int(after.group(1))
    before = re.search(
        rf"(?<![A-Za-z0-9])(\d+)\s+{re.escape(token)}(?![A-Za-z])", text, re.IGNORECASE
    )
    if before:
        return int(before.group(1))
    return None


def _row_refusal(row: SummaryRow, token: str) -> str:
    """Return the exit-1 message naming the token the row of family could not read."""
    return (
        f"no green: the {row.family} summary carries {token}, "
        "which the four counts cannot represent"
    )


def _row_counts(row: SummaryRow, text: str) -> tuple[Optional[Counts], Optional[str]]:
    """Return the four counts one matched line carries, or the refusal of the row."""
    for token in row.refused:
        if number_beside(text, token):
            return None, _row_refusal(row, token)
    values = {role: number_beside(text, token) for token, role in row.counted}
    if row.family in ("pytest", "Jest") and not any(
        values.get(role) is not None for role in ("passed", "failed", "skipped")
    ):
        return None, _row_refusal(row, "passed, failed or skipped")
    failed = values.get("failed") or 0
    skipped = values.get("skipped") or 0
    total = values.get("total")
    if total is None:
        passed = values.get("passed") or 0
        total = passed + failed + skipped
    else:
        passed = values.get("passed")
        if passed is None:
            passed = total - failed - skipped
    if passed < 0:
        return None, _row_refusal(row, "passed")
    if row.total and total != passed + failed + skipped:
        return None, _row_refusal(row, row.total)
    return Counts(passed, failed, skipped), None


def counts_of(output: str) -> Optional[Counts]:
    """Return the four counts of the first summary row of the table that yields them."""
    refusal: Optional[str] = None
    for row in SUMMARY_PATTERNS:
        for text in output.splitlines():
            if not row.line.search(text):
                continue
            counts, message = _row_counts(row, text)
            if counts is not None:
                return counts
            if refusal is None:
                refusal = message
    if refusal is not None:
        raise Refusal(1, refusal)
    return None


def green_counts(output: str) -> Counts:
    """Return the four counts of the summary line in output, refusing a summary none matches."""
    counts = counts_of(output)
    if counts is None:
        raise Refusal(
            1, "no green: the output matches no summary pattern (pytest, JUnit, Gradle, Jest)"
        )
    return counts


def write_certificate(path: Path, document: Statement) -> None:
    """Write document to path as sorted-key JSON with one trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def build_parser() -> argparse.ArgumentParser:
    """Return the one parser of the certificate CLI, registering certify and verify."""
    parser = argparse.ArgumentParser(
        prog="tdd_certificate.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subcommands = parser.add_subparsers(dest="subcommand", required=True)
    certify = subcommands.add_parser(
        "certify", help="seal the red or the green observation into the certificate"
    )
    certify.add_argument("--phase", choices=("red", "green"), required=True)
    certify.add_argument("--repo", required=True)
    certify.add_argument("--command", required=True)
    certify.add_argument("--test-file", required=True)
    certify.add_argument("--test-id", required=True)
    certify.add_argument("--certificate", required=True)
    certify.add_argument("--cwd", default=".")
    verify = subcommands.add_parser(
        "verify", help="replay the certificate and compare every recorded value"
    )
    verify.add_argument("--certificate", required=True)
    verify.add_argument("--repo", required=True)
    return parser


def certify_red(args: argparse.Namespace) -> int:
    """Seal the red observation of the command and the subject rows into the certificate."""
    repo = repository_root(args.repo)
    test_file = relative_path(repo, args.test_file)
    require_test_file(repo, test_file)
    relative_cwd = relative_path(repo, args.cwd)
    observation = run_command(args.command, repo / relative_cwd, os.environ)
    if observation.exit_code == 0:
        raise Refusal(1, f"no red: the command exited 0: {args.command}")
    assertion = assertion_of(observation, args.test_id, repo)
    if assertion is None:
        raise Refusal(1, f"no red: the output names no {args.test_id}")
    other = changed_paths(repo, test_file)
    if other:
        raise Refusal(
            1, f"no red: paths other than the test file differ from HEAD: {', '.join(other)}"
        )
    certificate = Path(args.certificate)
    subjects = list(subject_rows(repo, test_file, certificate))
    document = {
        "_type": STATEMENT_TYPE,
        "predicate": {
            "baseCommit": git(repo, "rev-parse", "HEAD").output.strip(),
            "command": args.command,
            "cwd": relative_cwd,
            "red": {
                "assertion": assertion,
                "assertionSha256": hashlib.sha256(assertion.encode("utf-8")).hexdigest(),
                "exitCode": observation.exit_code,
                "failingTest": args.test_id,
                "subject": subjects,
            },
            "testFile": test_file,
            "testId": args.test_id,
        },
        "predicateType": PREDICATE_TYPE,
        "subject": subjects,
    }
    write_certificate(certificate, document)
    print(f"{PREFIX} certified red {certificate}")
    return 0


def _text_of(path: Path) -> str:
    """Return the text at path, refusing a path that cannot be read."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        raise Refusal(2, f"no such file: {path}") from None


def _json_object(path: Path, code: int, label: str) -> Statement:
    """Return the JSON object at path, refusing bytes that are not one with code and label."""
    try:
        document = json.loads(_text_of(path))
    except ValueError:
        raise Refusal(code, f"not a {label}: {path}: not JSON") from None
    if not isinstance(document, dict):
        raise Refusal(code, f"not a {label}: {path}: not an object")
    return document


def read_certificate(path: Path) -> Statement:
    """Read the certificate at path and return its document, refusing what cannot be read."""
    return _json_object(path, 2, "certificate")


def _repo_relative(text: str) -> bool:
    """Return whether text is a non-empty relative path that climbs nowhere."""
    if not text or Path(text).is_absolute():
        return False
    return ".." not in Path(text).parts


def _has_kind(value: object, kind: str) -> bool:
    """Return whether value carries the JSON kind one of the four KINDS names."""
    object_kind, string_kind, integer_kind, path_kind = KINDS
    if kind == object_kind:
        return isinstance(value, dict)
    if kind == string_kind:
        return isinstance(value, str)
    if kind == integer_kind:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == path_kind:
        return isinstance(value, str) and _repo_relative(value)
    return False


def _subjects_problem(rows: object, label: str) -> Optional[str]:
    """Return the reason rows is not a list of subject rows, or none when every row holds."""
    if not isinstance(rows, list):
        return f"{label} is not a list"
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("name"), str)
            or not isinstance(row.get("digest"), dict)
            or not isinstance(row["digest"].get("sha256"), str)
        ):
            return f"a {label} row carries no name and sha256 digest"
        if not _repo_relative(row["name"]):
            return f"{label} row {row['name']} is not a path inside the repository"
    return None


def statement_problem(document: Mapping[str, object]) -> Optional[str]:
    """Return the reason document is not a statement, or none when its shape holds."""
    if document.get("_type") != STATEMENT_TYPE:
        return f"_type is not {STATEMENT_TYPE}"
    if document.get("predicateType") != PREDICATE_TYPE:
        return f"predicateType is not {PREDICATE_TYPE}"
    for keys, kind in STATEMENT_FIELDS:
        holder = document
        for key in keys[:-1]:
            holder = holder[key]
        leaf = keys[-1]
        if leaf not in holder:
            return f"{'.'.join(keys)} is missing"
        if not _has_kind(holder[leaf], kind):
            return f"{'.'.join(keys)} is not {kind}"
    problem = _subjects_problem(document.get("subject"), "subject")
    if problem is not None:
        return problem
    red = document["predicate"]["red"]
    if "subject" not in red:
        return "predicate.red.subject is missing"
    return _subjects_problem(red["subject"], "predicate.red.subject")


def read_statement(path: Path) -> Statement:
    """Read the certificate at path as a statement, refusing bytes that are not one."""
    document = _json_object(path, 1, "statement")
    problem = statement_problem(document)
    if problem is not None:
        raise Refusal(1, f"not a statement: {path}: {problem}")
    return document


def certify_green(args: argparse.Namespace) -> int:
    """Keep the red observation and the base commit and fill the green counts into the certificate."""
    repo = repository_root(args.repo)
    certificate = Path(args.certificate)
    document = read_certificate(certificate)
    predicate = document.get("predicate")
    if not isinstance(predicate, dict) or not isinstance(predicate.get("red"), dict):
        raise Refusal(2, f"not a certificate: {certificate}: predicate.red is missing")
    relative_cwd = relative_path(repo, args.cwd)
    test_file = relative_path(repo, args.test_file)
    cwd = repo / relative_cwd
    for flag, value, recorded in (
        ("--command", args.command, predicate.get("command")),
        ("--cwd", relative_cwd, predicate.get("cwd")),
        ("--test-file", test_file, predicate.get("testFile")),
        ("--test-id", args.test_id, predicate.get("testId")),
    ):
        if value != recorded:
            raise Refusal(
                2, f"{flag} disagrees with the certificate: {value} against {recorded}"
            )
    require_test_file(repo, test_file)
    observation = run_command(args.command, cwd, os.environ)
    counts = green_counts(observation.output)
    predicate["green"] = {
        "exitCode": observation.exit_code,
        "passed": counts.passed,
        "failed": counts.failed,
        "skipped": counts.skipped,
        "total": counts.passed + counts.failed + counts.skipped,
    }
    document["subject"] = list(subject_rows(repo, test_file, certificate))
    write_certificate(certificate, document)
    print(f"{PREFIX} certified green {certificate}")
    return 0


PHASE_HANDLERS = {"red": certify_red, "green": certify_green}


def certify(args: argparse.Namespace) -> int:
    """Dispatch certify to the handler of its phase."""
    return PHASE_HANDLERS[args.phase](args)


def mismatch(field: str, recorded: object, observed: object) -> Refusal:
    """Return the exit-1 refusal naming the first recorded value that differs."""
    return Refusal(1, f"mismatch: {field}: recorded {recorded}, observed {observed}")


def _tree_snapshot(repo: Path) -> tuple[str, str]:
    """Return the HEAD commit and the porcelain status of the tree at repo."""
    return (
        git(repo, "rev-parse", "HEAD").output.strip(),
        git(repo, "status", "--porcelain").output,
    )


def _changed_names(before: tuple[str, str], after: tuple[str, str]) -> tuple[str, ...]:
    """Return the paths, and HEAD when it moved, that differ between two snapshots."""
    names = {
        line[3:]
        for line in set(after[1].splitlines()) ^ set(before[1].splitlines())
        if len(line) > 3
    }
    if before[0] != after[0]:
        names.add("HEAD")
    return tuple(sorted(names))


def _stage_red_tree(repo: Path, temp: Path, rows: Sequence[SubjectRow]) -> None:
    """Copy every red subject row of repo into temp, refusing a row whose bytes changed."""
    for row in rows:
        name = row["name"]
        path = repo / name
        observed = (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "no such file"
        )
        if observed != row["digest"]["sha256"]:
            raise mismatch(f"red subject {name}", row["digest"]["sha256"], observed)
        target = temp / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def verify(args: argparse.Namespace) -> int:
    """Replay the certificate against repo and return the status of the first mismatch."""
    repo = repository_root(args.repo)
    certificate = Path(args.certificate)
    document = read_statement(certificate)
    predicate = document["predicate"]
    red = predicate["red"]
    green = predicate["green"]
    if red["failingTest"] != predicate["testId"]:
        raise mismatch("failingTest", red["failingTest"], predicate["testId"])
    sealed = hashlib.sha256(red["assertion"].encode("utf-8")).hexdigest()
    if red["assertionSha256"] != sealed:
        raise mismatch("assertionSha256", red["assertionSha256"], sealed)
    base_commit = predicate["baseCommit"]
    if git(repo, "cat-file", "-e", f"{base_commit}^{{commit}}").exit_code != 0:
        raise mismatch("baseCommit", base_commit, "not a commit of the repository")
    for row in document["subject"]:
        path = repo / row["name"]
        observed = (
            hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file()
            else "no such file"
        )
        if observed != row["digest"]["sha256"]:
            raise mismatch(f"subject {row['name']}", row["digest"]["sha256"], observed)
    snapshot = _tree_snapshot(repo)
    temp = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
    keep = False
    try:
        archive = subprocess.run(
            ["git", "-C", str(repo), "archive", "--format=tar", base_commit],
            capture_output=True,
        )
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(temp, filter="data")
        _stage_red_tree(repo, temp, red["subject"])
        replayed_red = run_command(predicate["command"], temp / predicate["cwd"], os.environ)
        if replayed_red.exit_code != red["exitCode"]:
            raise mismatch("red.exitCode", red["exitCode"], replayed_red.exit_code)
        replayed_assertion = assertion_of(replayed_red, predicate["testId"], temp)
        replayed_digest = (
            hashlib.sha256(replayed_assertion.encode("utf-8")).hexdigest()
            if replayed_assertion is not None
            else "no assertion"
        )
        if replayed_digest != red["assertionSha256"]:
            raise mismatch("assertionSha256", red["assertionSha256"], replayed_digest)
        replayed_green = run_command(predicate["command"], repo / predicate["cwd"], os.environ)
        if replayed_green.exit_code != green["exitCode"]:
            raise mismatch("green.exitCode", green["exitCode"], replayed_green.exit_code)
        replayed_counts = green_counts(replayed_green.output)
        replayed_total = (
            replayed_counts.passed + replayed_counts.failed + replayed_counts.skipped
        )
        for field, recorded, observed in (
            ("passed", green["passed"], replayed_counts.passed),
            ("failed", green["failed"], replayed_counts.failed),
            ("skipped", green["skipped"], replayed_counts.skipped),
            ("total", green["total"], replayed_total),
        ):
            if recorded != observed:
                raise mismatch(f"green.{field}", recorded, observed)
        after = _tree_snapshot(repo)
        if after != snapshot:
            raise mismatch(
                "working tree " + ", ".join(_changed_names(snapshot, after)),
                snapshot[1].strip() or "clean",
                after[1].strip() or "clean",
            )
        print(f"{PREFIX} verified {certificate}")
        return 0
    except Refusal as refusal:
        if refusal.code == 2:
            keep = True
            print(f"{PREFIX} the temporary tree is kept: {temp}", file=sys.stderr)
        raise
    finally:
        if not keep:
            shutil.rmtree(temp)


COMMANDS = {"certify": certify, "verify": verify}


def main(argv: list[str]) -> int:
    """Parse the command line and return the status of the subcommand it names."""
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.subcommand](args)
    except Refusal as refusal:
        print(f"{PREFIX} {refusal}", file=sys.stderr)
        return refusal.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
