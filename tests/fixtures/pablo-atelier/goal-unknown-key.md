# Goal: a projection that carries a field nobody reads

The prose of this goal is here, and the object it declares carries a field the closed
projection does not know, so the authority would be read with a part of it dropped.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "reviewers": ["code-reviewer"],
  "successCriteria": [{"id": "SC-1", "observation": "the projection is read"}]
}
```
