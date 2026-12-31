"""Cases for the certify calls the code-implementer contract names."""

import pytest

from support.paths import ROOT

AGENT = ROOT / "agents/coding/code-implementer/AGENT.md"
FLAGS = ("--phase", "--repo", "--command", "--test-file", "--test-id", "--certificate")


def _line(prefix):
    text = AGENT.read_text(encoding="utf-8")
    return next((line for line in text.splitlines() if line.startswith(prefix)), "")


def _section(heading):
    text = AGENT.read_text(encoding="utf-8")
    body = text.partition(f"\n## {heading}\n")[2]
    return body.partition("\n## ")[0]


def _contract_text(location):
    if location in ("S3", "S5"):
        return _line(f"| {location} |")
    if location == "tdd":
        return _line("| `tdd` |")
    return _section(location)


@pytest.mark.parametrize(
    ("location", "phase"),
    (
        ("S3", "red"),
        ("S5", "green"),
        ("tdd", None),
        ("Execution boundary and runners", None),
        ("Hard limits", None),
    ),
)
def test_certifyCallsAppearWithAllSixFlags(location, phase):
    text = _contract_text(location)
    assert "tdd_certificate.py certify" in text
    for flag in FLAGS:
        assert flag in text
    if phase:
        assert f"--phase {phase}" in text
