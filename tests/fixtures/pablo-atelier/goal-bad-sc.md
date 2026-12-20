# Goal: success criteria whose numbers skip one

The prose of this goal is here, and the criteria it declares run SC-1 and SC-3, so no reading
of the document says what covers the second criterion.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
  "successCriteria": [
    {"id": "SC-1", "observation": "the projection is read"},
    {"id": "SC-3", "observation": "a criterion whose number skips SC-2"}
  ]
}
```
