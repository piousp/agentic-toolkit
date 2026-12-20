"""Cases for the goal stage of pablo-atelier."""

import hashlib
import json
import sys

from atelier.helpers import FIXTURES, SCRIPTS, fixture

GOAL = SCRIPTS / "atelier_goal.py"
GOAL_ENVIRONMENT = {"PYTHONPATH": str(SCRIPTS)}


def test_the_dispatch_without_a_plan_is_a_deterministic_contract_offline(run, tmp_path):
    """atelier goal T174: the dispatch without a plan is a deterministic contract offline"""
    goal_text = fixture("goal-valid.md")
    argv = [sys.executable, str(GOAL), "plan-dispatch", "--goal", str(FIXTURES / "goal-valid.md")]
    first = run(argv, cwd=str(tmp_path), env=GOAL_ENVIRONMENT)
    assert first.code == 0, "T174: plan-dispatch exited " + str(first.code) + ": " + str(first)
    second = run(argv, cwd=str(tmp_path), env=GOAL_ENVIRONMENT)
    assert second.code == 0, "T174: the repeat exited " + str(second.code) + ": " + str(second)
    assert first.out == second.out, (
        "T174: the two dispatches differ: " + first.out.strip() + " and " + second.out.strip()
    )
    dispatch = json.loads(first.out)
    assert set(dispatch) == {"agent", "goalSha256", "task"}, (
        "T174: the dispatch carries the keys " + repr(sorted(dispatch))
    )
    assert dispatch["agent"] == "code-planner", "T174: the agent is " + repr(dispatch["agent"])
    assert dispatch["goalSha256"] == hashlib.sha256(goal_text.encode("utf-8")).hexdigest(), (
        "T174: the dispatch binds the goal hash " + repr(dispatch["goalSha256"])
    )
    canonical = json.dumps(dispatch, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert first.out.strip() == canonical, (
        "T174: the dispatch is not canonical JSON: " + first.out.strip()
    )
    task = dispatch["task"]
    criteria = (
        ("SC-1", "a goal document projects into the closed types of the kernel"),
        ("SC-2", "a goal document with any defect is refused with GOAL_INVALID"),
        ("SC-3", "every path of every step stays inside the goal area"),
    )
    for identifier, observation in criteria:
        assert identifier in task, "T174: the task names no " + identifier
        assert observation in task, "T174: the task drops the observation of " + identifier
    assert list(tmp_path.iterdir()) == [], (
        "T174: the dispatch created " + repr([path.name for path in tmp_path.iterdir()])
    )


def test_the_dispatch_refuses_a_goal_that_is_not_projected(run):
    """atelier goal T175: the dispatch refuses a goal that is not projected"""
    result = run(
        [
            sys.executable,
            str(GOAL),
            "plan-dispatch",
            "--goal",
            str(FIXTURES / "goal-no-prose.md"),
        ],
        env=GOAL_ENVIRONMENT,
    )
    assert result.code == 1, "T175: the refusal exited " + str(result.code) + ": " + str(result)
    assert result.out.strip() != "", "T175: the refusal printed no error document: " + str(result)
    document = json.loads(result.out)
    assert set(document) == {"error"}, (
        "T175: the refusal carries the keys " + repr(sorted(document))
    )
    error = document["error"]
    assert error.get("code") == "GOAL_INVALID", (
        "T175: the refusal code is " + repr(error.get("code"))
    )
    assert "prose" in error.get("detail", ""), (
        "T175: the refusal detail is " + repr(error.get("detail"))
    )
