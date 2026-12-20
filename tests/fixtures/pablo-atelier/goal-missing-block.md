# Goal: a projection that carries no atelier-goal block

The prose of this goal is here, and its projection sits under a fence whose info string the
kernel does not read.

```goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": [{"id": "SC-1", "observation": "the projection is read"}]
}
```
