#!/usr/bin/env python3
"""The goal stage of the atelier: the offline dispatch the coordinator hands to code-planner.

The goal document is the authority of a run, and this stage reads it before a run
directory exists. The projection is parsed and the dispatch is printed as canonical JSON
on stdout; the one directory it creates is the sealed plan directory the dispatch names.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple, Union

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atelier_decision import canonical_json  # noqa: E402
from atelier_kernel import (  # noqa: E402
    Failure,
    Pass,
    build_planner_dispatch,
    parse_goal,
    validate_plan,
)
from atelier_machine import sealed_plan_path  # noqa: E402

SCRIPT = Path(__file__).resolve()


def read_goal(goal_path: str) -> Union[Pass[str], Failure]:
    """Return the text of the goal document, or the defect that kept it from being read."""
    try:
        return Pass(Path(goal_path).read_bytes().decode("utf-8"))
    except OSError as error:
        return Failure("GOAL_INVALID", "the goal cannot be read: " + str(error))
    except UnicodeDecodeError:
        return Failure("GOAL_INVALID", "the goal is not UTF-8")


def command_plan_dispatch(goal_path: str, run_dir: str) -> Tuple[int, Dict[str, Any]]:
    """Return the exit code and the document of the offline dispatch of one goal."""
    loaded = read_goal(goal_path)
    if isinstance(loaded, Failure):
        return 1, {"error": {"code": loaded.code, "detail": loaded.detail}}
    parsed = parse_goal(loaded.value)
    if isinstance(parsed, Failure):
        return 1, {"error": {"code": parsed.code, "detail": parsed.detail}}
    plan_path = sealed_plan_path(run_dir)
    directory = os.path.dirname(plan_path)
    try:
        os.makedirs(directory, exist_ok=True)
    except OSError as error:
        return 1, {
            "error": {
                "code": None,
                "detail": "cannot create the sealed plan directory "
                + directory
                + ": "
                + str(error),
            }
        }
    dispatch = build_planner_dispatch(
        loaded.value, parsed.value, plan_path, plan_validate_command(plan_path)
    )
    return 0, {"agent": dispatch.agent, "goalSha256": dispatch.goalSha256, "task": dispatch.task}


def plan_validate_command(plan_path: str) -> str:
    """Return the command that validates the plan staged at the path it names."""
    return "python3 " + str(SCRIPT) + " plan-validate --plan " + plan_path


def read_plan(plan_path: str) -> Union[Pass[str], Failure]:
    """Return the text of the plan document of one approved plan, or the defect of its reading."""
    try:
        return Pass(Path(plan_path).read_bytes().decode("utf-8"))
    except OSError as error:
        return Failure(
            "TICKET_INVALID", "the plan cannot be read: " + plan_path + ": " + str(error)
        )
    except UnicodeDecodeError:
        return Failure("TICKET_INVALID", "the plan is not UTF-8: " + plan_path)


def command_plan_validate(plan_path: str) -> Tuple[int, Dict[str, Any]]:
    """Return the exit code and the document of the validation of one approved plan."""
    loaded = read_plan(plan_path)
    if isinstance(loaded, Failure):
        return 1, {"error": {"code": loaded.code, "detail": loaded.detail}}
    validated = validate_plan(loaded.value)
    if isinstance(validated, Failure):
        return 1, {"error": {"code": validated.code, "detail": validated.detail}}
    return 0, {
        "plan": plan_path,
        "steps": len(validated.value.steps),
        "testIds": list(validated.value.testIds),
    }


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
    dispatch.add_argument("--run-dir", required=True, dest="run_dir")
    validate = commands.add_parser(
        "plan-validate", help="validate one approved plan against the plan output contract"
    )
    validate.add_argument("--plan", required=True, dest="plan")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run one command and return the exit code the caller observes."""
    arguments = build_parser().parse_args(argv)
    if arguments.command == "plan-validate":
        status, document = command_plan_validate(arguments.plan)
    else:
        status, document = command_plan_dispatch(arguments.goal, arguments.run_dir)
    sys.stdout.write(canonical_json(document) + "\n")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
