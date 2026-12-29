#!/usr/bin/env python3
"""The goal stage of the atelier: the offline dispatch the coordinator hands to code-planner.

The goal document is the authority of a run, and this stage reads it before a run
directory exists. The projection is parsed and the dispatch is printed as canonical JSON
on stdout; the one directory it creates is the sealed plan directory the dispatch names.
"""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Tuple, TypedDict, Union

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


class ErrorDocument(TypedDict):
    code: Optional[str]
    detail: str


class ErrorAnswer(TypedDict):
    error: ErrorDocument


class DispatchAnswer(TypedDict):
    agent: str
    goalSha256: str
    task: str


class ValidationAnswer(TypedDict):
    plan: str
    steps: int
    testIds: List[str]


def read_document(
    path: str, label: str, code: str, locator: str = ""
) -> Union[Pass[str], Failure]:
    """Return the text of one document of the goal stage, or the defect of its reading."""
    suffix = ": " + locator if locator else ""
    try:
        return Pass(Path(path).read_bytes().decode("utf-8"))
    except OSError as error:
        return Failure(code, "the " + label + " cannot be read" + suffix + ": " + str(error))
    except UnicodeDecodeError:
        return Failure(code, "the " + label + " is not UTF-8" + suffix)


def error_answer(code: Optional[str], detail: str) -> Tuple[int, ErrorAnswer]:
    """Return the exit code and the error document both commands answer with."""
    return 1, {"error": {"code": code, "detail": detail}}


def command_plan_dispatch(
    goal_path: str, run_dir: str
) -> Tuple[int, Union[DispatchAnswer, ErrorAnswer]]:
    """Return the exit code and the document of the offline dispatch of one goal."""
    loaded = read_document(goal_path, "goal", "GOAL_INVALID")
    if isinstance(loaded, Failure):
        return error_answer(loaded.code, loaded.detail)
    parsed = parse_goal(loaded.value)
    if isinstance(parsed, Failure):
        return error_answer(parsed.code, parsed.detail)
    plan_path = sealed_plan_path(run_dir)
    directory = os.path.dirname(plan_path)
    try:
        os.makedirs(directory, exist_ok=True)
    except OSError as error:
        return error_answer(
            None, "cannot create the sealed plan directory " + directory + ": " + str(error)
        )
    dispatch = build_planner_dispatch(
        loaded.value, parsed.value, plan_path, plan_validate_command(plan_path)
    )
    return 0, {"agent": dispatch.agent, "goalSha256": dispatch.goalSha256, "task": dispatch.task}


def plan_validate_command(plan_path: str) -> str:
    """Return the command that validates the plan staged at the path it names."""
    return (
        "python3 "
        + shlex.quote(str(SCRIPT))
        + " plan-validate --plan "
        + shlex.quote(plan_path)
    )


def command_plan_validate(plan_path: str) -> Tuple[int, Union[ValidationAnswer, ErrorAnswer]]:
    """Return the exit code and the document of the validation of one approved plan."""
    loaded = read_document(plan_path, "plan", "TICKET_INVALID", plan_path)
    if isinstance(loaded, Failure):
        return error_answer(loaded.code, loaded.detail)
    validated = validate_plan(loaded.value)
    if isinstance(validated, Failure):
        return error_answer(validated.code, validated.detail)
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
