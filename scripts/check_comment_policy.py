#!/usr/bin/env python3
"""Check that the skill scripts carry no justifying comment.

A comment in a skill script is refused unless it is the `#!` line on line 1, a
pragma of the closed set, or a comment that carries an external URL.

The limit: the check reads `skills/*/*/scripts/*.py` only, so a skill script
that is not Python escapes it, and it judges the COMMENT tokens the standard
library tokenizer produces, so a hash inside a string literal is not a comment.

Exit codes: 0 ok, 1 comment refused, 2 environment error (a root that is not a
directory, a script that cannot be read or tokenized).

Usage:
  scripts/check_comment_policy.py [--root PATH]
"""

import argparse
import io
import re
import sys
import tokenize
from pathlib import Path

PREFIX = "check_comment_policy:"
PRAGMAS = (
    re.compile(r"^#\s*noqa(\s*:.*)?$"),
    re.compile(r"^#\s*type:\s*ignore(\[[^\]]*\])?$"),
    re.compile(r"^#\s*pragma:\s*no cover$"),
)
URL = re.compile(r"https?://")
SCRIPT_GLOB = "skills/*/*/scripts/*.py"
REFUSED = "a comment must be the shebang on line 1, a pragma of the closed set or an external URL"


def skill_scripts(root):
    """Return the skill scripts under `root`, in path order."""
    return tuple(sorted(root.glob(SCRIPT_GLOB)))


def allowed(comment, line):
    """Return whether a COMMENT token may stay: the shebang, a closed pragma or an external URL."""
    if line == 1 and comment.startswith("#!"):
        return True
    if any(pragma.search(comment) for pragma in PRAGMAS):
        return True
    return URL.search(comment) is not None


def violations(root, path):
    """Return one `path:line: reason` per refused comment of `path`."""
    relative = path.relative_to(root).as_posix()
    text = path.read_text(encoding="utf-8")
    refused = []
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type != tokenize.COMMENT:
            continue
        if allowed(token.string, token.start[0]):
            continue
        refused.append(f"{relative}:{token.start[0]}: {REFUSED}")
    return tuple(refused)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="repository root (default: parent of this script)")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"{PREFIX} not a directory: {root}", file=sys.stderr)
        return 2

    scripts = skill_scripts(root)
    problems = []
    for path in scripts:
        try:
            problems.extend(violations(root, path))
        except (OSError, UnicodeDecodeError, tokenize.TokenError, SyntaxError) as error:
            relative = path.relative_to(root).as_posix()
            print(f"{PREFIX} not readable as Python: {relative}: {error}", file=sys.stderr)
            return 2

    for problem in problems:
        print(problem)
    if problems:
        print(f"{PREFIX} {len(problems)} problem(s)")
        return 1

    print(f"{PREFIX} ok ({len(scripts)} scripts)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
