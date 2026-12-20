# Goal: a projection whose fence is never closed

The prose of this goal is here, and the fence that carries its projection opens and never closes.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": [{"id": "SC-1", "observation": "the projection is read"}]
}
