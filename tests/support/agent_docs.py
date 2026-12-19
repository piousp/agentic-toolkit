"""Helpers that read the reviewer agent documents."""

import re

from support.paths import ROOT


def read(relative):
    """Return the text of `relative`, resolved from the repository root."""
    return (ROOT / relative).read_text(encoding="utf-8")


def para(text, start):
    """Return the paragraph of `text` that holds `start`."""
    i = text.index(start)
    j = text.find("\n\n", i)
    return text[i:j if j >= 0 else len(text)]


def bullet(text, start):
    """Return the list item of `text` that holds `start`, whitespace joined into one line."""
    i = text.index(start)
    m = re.search(r"\n\s*- |\n\n", text[i + 1:])
    return " ".join(text[i:i + 1 + m.start() if m else len(text)].split())


def section(text, heading):
    """Return the section of `text` that begins at `heading`."""
    i = text.index("\n" + heading + "\n")
    m = re.search(r"\n## ", text[i + 1:])
    return text[i:i + 1 + m.start()] if m else text[i:]


CR = read("agents/coding/code-reviewer/AGENT.md")
QA = read("agents/coding/code-qa/AGENT.md")
TR = read("agents/coding/tests-reviewer/AGENT.md")
QA_REFS = [
    read("agents/coding/code-qa/references/" + name)
    for name in (
        "findings-examples.md",
        "bad-findings-examples.md",
        "prescriptions-examples.md",
    )
]
