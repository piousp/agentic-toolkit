# Goal: a projection whose criteria are an object

The prose of this goal is here, and the goal declares its success criteria as an object.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": {"SC-1": "the projection is read"}
}
```
