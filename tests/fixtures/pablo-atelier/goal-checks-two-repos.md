# Goal: one check per repository

The atelier reads this document before any run exists. It declares the area a plan may touch,
the paths no step may enter, and one check for each of the two repositories the run declares.
A repository runs the check of its own row on its own checkout, and the universal check, when
the goal declares one, governs every repository the map leaves out.

```atelier-goal
{
  "areaScope": ["src", "tests"],
  "forbiddenPaths": ["CHANGELOG.md"],
  "checks": {
    "repo-a": {"argv": ["python3", "-m", "pytest", "tests/a", "-q"], "cwd": ".", "timeoutMs": 30000},
    "repo-b": {"argv": ["python3", "-m", "pytest", "tests/b", "-q"], "cwd": ".", "timeoutMs": 60000}
  },
  "successCriteria": [
    {"id": "SC-1", "observation": "each repository runs the check of its own row"},
    {"id": "SC-2", "observation": "a repository the map leaves out runs the universal check"}
  ]
}
```
