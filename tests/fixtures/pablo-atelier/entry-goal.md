# Goal: the runbook names the entry of a run

The runbook of the atelier states that the entry of a run is a ticket a person names, from any
tracker or from a note, and that the document a run reads is the goal document the session writes
from that ticket.

```atelier-goal
{
  "areaScope": ["skills/coding/pablo-atelier"],
  "forbiddenPaths": [],
  "check": {"argv": ["python3", "-m", "pytest", "tests/atelier", "-q"], "cwd": ".", "timeoutMs": 300000},
  "successCriteria": [
    {"id": "SC-1", "observation": "the runbook states that the entry of a run is a ticket any person names"},
    {"id": "SC-2", "observation": "the runbook states that the session writes the goal document a run reads from that ticket"}
  ]
}
```
