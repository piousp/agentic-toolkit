# Goal: one goal document states the authority of a run

The atelier reads this document before any run exists. It declares the area a plan may touch,
the paths no step may enter, and the check that proves the work. Every path of every step is
measured against the area scope declared below, and the check of every step must be the one
declared here, in its argv, its working directory and its limit.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier", "tests/atelier"],
  "forbiddenPaths": ["CHANGELOG.md", "skills/coding/pablo-atelier/SKILL.md"],
  "check": {"argv": ["python3", "-m", "pytest", "tests/atelier", "-q"], "cwd": ".", "timeoutMs": 300000},
  "successCriteria": [
    {"id": "SC-1", "observation": "a goal document projects into the closed types of the kernel"},
    {"id": "SC-2", "observation": "a goal document with any defect is refused with GOAL_INVALID"},
    {"id": "SC-3", "observation": "every path of every step stays inside the goal area"}
  ]
}
```
