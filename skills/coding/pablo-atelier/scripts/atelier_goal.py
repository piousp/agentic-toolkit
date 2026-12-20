#!/usr/bin/env python3
"""The goal stage of the atelier: the offline dispatch the coordinator hands to code-planner.

The goal document is the authority of a run, and this stage reads it before a run
directory exists. Nothing here writes: the projection is parsed and the dispatch is
printed as canonical JSON on stdout.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atelier_decision import canonical_json  # noqa: E402
from atelier_kernel import Failure, build_planner_dispatch, parse_goal  # noqa: E402


def command_plan_dispatch(goal_path: str) -> Tuple[int, Dict[str, Any]]:
    """Return the exit code and the document of the offline dispatch of one goal."""
    text = Path(goal_path).read_bytes().decode("utf-8")
    parsed = parse_goal(text)
    if isinstance(parsed, Failure):
        return 1, {"error": {"code": parsed.code, "detail": parsed.detail}}
    dispatch = build_planner_dispatch(text, parsed.value)
    return 0, {"agent": dispatch.agent, "goalSha256": dispatch.goalSha256, "task": dispatch.task}


def build_parser() -> argparse.ArgumentParser:
    """Return the command line the goal stage drives."""
    parser = argparse.ArgumentParser(
        prog="atelier_goal.py", description="The goal stage of one atelier run."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    dispatch = commands.add_parser(
        "plan-dispatch", help="print the offline code-planner dispatch of one goal document"
    )
    dispatch.add_argument("--goal", required=True, dest="goal")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run one command and return the exit code the caller observes."""
    arguments = build_parser().parse_args(argv)
    status, document = command_plan_dispatch(arguments.goal)
    sys.stdout.write(canonical_json(document) + "\n")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
