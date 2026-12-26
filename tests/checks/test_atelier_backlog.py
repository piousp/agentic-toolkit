"""Cases for the items docs/roadmap/atelier-backlog.md keeps."""

import re

from support.paths import ROOT

BACKLOG = ROOT / "docs" / "roadmap" / "atelier-backlog.md"


def rows(text):
    """Every bullet of the document, each with its continuation lines joined."""
    bullets = []
    for line in text.splitlines():
        if line.startswith("- "):
            bullets.append(line[2:].strip())
        elif line.startswith("  ") and bullets:
            bullets[-1] = bullets[-1] + " " + line.strip()
    return bullets


def test_the_backlog_records_d1_with_its_reason():
    """T30 the backlog records D1 with its reason: the row names D1, the per-phase context and why it is deferred."""
    named = [row for row in rows(BACKLOG.read_text(encoding="utf-8")) if re.search(r"\bD1\b", row)]

    assert len(named) == 1, named
    row = named[0]
    assert "context per phase" in row, row
    assert "atelier-master" in row, row
    assert "deferred" in row.lower(), row
    assert "risk" in row.lower(), row
    assert "measure" in row.lower(), row
