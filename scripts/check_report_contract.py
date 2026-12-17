#!/usr/bin/env python3
"""Check that the three reviewer agents carry the same report contract.

`code-reviewer`, `code-qa` and `tests-reviewer` each carry one block of lines
delimited by `<!-- REPORT-CONTRACT:BEGIN -->` and `<!-- REPORT-CONTRACT:END -->`,
markers included. The copy in `code-reviewer` is the reference; the block of
every other file has to equal it line by line.

The limit: this check compares the blocks only. What the rest of each agent
says is not compared.

Exit codes: 0 ok, 1 drift, 2 environment error (a root that is not a
directory, a missing or unreadable file).

Usage:
  scripts/check_report_contract.py [--root PATH]
"""

import argparse
import sys
from pathlib import Path

REVIEWERS = (
    "agents/coding/code-reviewer/AGENT.md",
    "agents/coding/code-qa/AGENT.md",
    "agents/coding/tests-reviewer/AGENT.md",
)
BEGIN = "<!-- REPORT-CONTRACT:BEGIN -->"
END = "<!-- REPORT-CONTRACT:END -->"
PREFIX = "check_report_contract:"


def contract_block(path):
    """Return (1-based line of BEGIN, lines from BEGIN to END inclusive)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    begins = [index for index, line in enumerate(lines) if line == BEGIN]
    ends = [index for index, line in enumerate(lines) if line == END]
    if len(begins) != 1:
        raise ValueError(f"BEGIN marker found {len(begins)} times, expected once")
    if len(ends) != 1:
        raise ValueError(f"END marker found {len(ends)} times, expected once")
    if ends[0] < begins[0]:
        raise ValueError("END marker precedes BEGIN marker")
    return begins[0] + 1, tuple(lines[begins[0]:ends[0] + 1])


def first_difference(a, b):
    """Return the index of the first differing line, or None when equal."""
    for index, (left, right) in enumerate(zip(a, b)):
        if left != right:
            return index
    if len(a) != len(b):
        return min(len(a), len(b))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="repository root (default: parent of this script)")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"{PREFIX} not a directory: {root}", file=sys.stderr)
        return 2

    for relative in REVIEWERS:
        path = root / relative
        if not path.is_file():
            print(f"{PREFIX} not a file: {relative}", file=sys.stderr)
            return 2
        try:
            path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            print(f"{PREFIX} unreadable: {relative}: {error}", file=sys.stderr)
            return 2

    problems = []
    blocks = {}
    for relative in REVIEWERS:
        try:
            blocks[relative] = contract_block(root / relative)
        except ValueError as error:
            problems.append(f"{PREFIX} {relative}: {error}")

    reference = REVIEWERS[0]
    if reference in blocks:
        ref_line, ref_block = blocks[reference]
        for relative in REVIEWERS[1:]:
            if relative not in blocks:
                continue
            line, block = blocks[relative]
            index = first_difference(ref_block, block)
            if index is not None:
                problems.append(
                    f"{PREFIX} {relative}:{line + index}: differs from {reference}:{ref_line + index}"
                )

    for problem in problems:
        print(problem)
    if problems:
        print(f"{PREFIX} {len(problems)} problem(s)")
        return 1

    print(f"{PREFIX} ok ({len(REVIEWERS)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
