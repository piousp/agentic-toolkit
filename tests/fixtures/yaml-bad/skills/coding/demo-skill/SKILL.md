---
name: demo-skill
description: Fixture whose summary carries an unquoted colon and space, so the check must reject it.
summary: How to write an AGENT.md: tools
---

# Broken YAML fixture

A fixture, not a skill. Its `summary` is a plain scalar carrying `": "`, which
YAML reads as a nested key, so the frontmatter never parses and the check must
reject the artifact.
