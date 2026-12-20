# Goal: a projection declared twice

The prose of this goal is here, and the authority it names is declared twice, so which of the
two blocks governs the run is not decided.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": [{"id": "SC-1", "observation": "the projection is read"}]
}
```

```atelier-goal
{
  "areaScope": ["tests/atelier"],
  "forbiddenPaths": ["CHANGELOG.md"],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": [{"id": "SC-1", "observation": "the projection is read twice"}]
}
```
