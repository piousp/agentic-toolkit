# Goal: an area scope that leaves the repository

The prose of this goal is here, and the area it grants carries a path the repository does not
own, so the grant cannot be measured against a checkout.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier", "/etc/passwd"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": [{"id": "SC-1", "observation": "the projection is read"}]
}
```
