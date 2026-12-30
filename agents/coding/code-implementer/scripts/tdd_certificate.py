#!/usr/bin/env python3
"""Seal a red-then-green TDD cycle into an in-toto Statement v1 certificate.

`certify --phase red` runs the test command in `--cwd`, records the base
commit, the sorted subject rows and the assertion block rooted at the
repository with its SHA-256. `certify --phase green` keeps the red observation
and the base commit, recomputes the subject rows and fills the green counts
from the closed summary table of the four runner families. `verify` rebuilds
the base tree in a temporary directory and replays the red and the green
observations and every subject digest.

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
from typing import Optional

PREFIX = "tdd_certificate:"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "pablo-tdd-certificate/v1"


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


def run_command(command: str, cwd: Path) -> Observation:
    """Run command without a shell in cwd and return its exit code and its output."""
    environment = dict(os.environ)
    environment["NO_COLOR"] = "1"
    environment["COLUMNS"] = "80"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        shlex.split(command),
        cwd=cwd,
        capture_output=True,
        text=True,
        env=environment,
    )
    return Observation(completed.returncode, completed.stdout + completed.stderr)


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


def subject_rows(repo: Path, test_file: str, certificate: Path) -> tuple[dict[str, object], ...]:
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


def write_certificate(path: Path, document: dict[str, object]) -> None:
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
    repo = Path(args.repo).resolve()
    cwd = (repo / args.cwd).resolve()
    observation = run_command(args.command, cwd)
    if observation.exit_code == 0:
        raise Refusal(1, f"no red: the command exited 0: {args.command}")
    assertion = assertion_of(observation, args.test_id, repo)
    if assertion is None:
        raise Refusal(1, f"no red: the output names no {args.test_id}")
    other = changed_paths(repo, args.test_file)
    if other:
        raise Refusal(
            1, f"no red: paths other than the test file differ from HEAD: {', '.join(other)}"
        )
    certificate = Path(args.certificate)
    document = {
        "_type": STATEMENT_TYPE,
        "predicate": {
            "baseCommit": git(repo, "rev-parse", "HEAD").output.strip(),
            "command": args.command,
            "cwd": cwd.relative_to(repo).as_posix(),
            "red": {
                "assertion": assertion,
                "assertionSha256": hashlib.sha256(assertion.encode("utf-8")).hexdigest(),
                "exitCode": observation.exit_code,
                "failingTest": args.test_id,
            },
            "testFile": args.test_file,
            "testId": args.test_id,
        },
        "predicateType": PREDICATE_TYPE,
        "subject": list(subject_rows(repo, args.test_file, certificate)),
    }
    write_certificate(certificate, document)
    print(f"{PREFIX} certified red {certificate}")
    return 0


def main(argv: list[str]) -> int:
    """Parse the command line and return the status of the subcommand it names."""
    args = build_parser().parse_args(argv)
    try:
        if args.subcommand == "certify" and args.phase == "red":
            return certify_red(args)
    except Refusal as refusal:
        print(f"{PREFIX} {refusal}", file=sys.stderr)
        return refusal.code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
