# Goal: a projection whose criterion carries an unknown field

The prose of this goal is here, and its success criterion carries a field no criterion owns.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": [{"id": "SC-1", "observation": "the projection is read", "evidence": "tests/atelier/test_kernel.py"}]
}
```
