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


def test_verifyIsForbiddenAndCertificatePathIsWritable():
    runners = _section("Execution boundary and runners")
    limits = _section("Hard limits")
    writes = next((x for x in limits.splitlines() if x.startswith("- Writes:")), "")
    never_verify = [x for x in limits.splitlines() if "tdd_certificate.py verify" in x]
    assert "tdd_certificate.py verify" in runners
    assert "never" in runners.partition("tdd_certificate.py verify")[2].split("\n")[0].lower()
    assert "certificate path" in writes
    assert never_verify
    assert all("never" in x.lower() for x in never_verify)


def test_dispatchWithoutCertificateRowIsNotStopOne():
    stop = _line("STOP-1:")
    assert "no certificate row" in stop
    assert "no certify call" in stop
    assert "certificate=none" in stop
    assert "never STOP-1" in stop


def _paragraph(prefix):
    text = AGENT.read_text(encoding="utf-8")
    return next((p for p in text.split("\n\n") if p.startswith(prefix)), "")


@pytest.mark.parametrize("location", ("S3", "S5"))
def test_s3AndS5EvidenceRowsNameTheCertificateField(location):
    assert "`certificate`" in _contract_text(location)


def test_fixedEvidenceCarriesCertificateAtS3AndS5():
    paragraph = _paragraph("Fixed evidence, identical")
    assert "`certificate=<abs path|none>`" in paragraph
    assert "S3" in paragraph
    assert "S5" in paragraph


def test_refactorRecordsCertificateNoneAndNoGuardReadsIt():
    paragraph = _paragraph("The fixed evidence of the step carries four more fields")
    assert "In `mode: refactor` the `certificate` field is recorded `none`" in paragraph
    assert "no certify call runs" in paragraph
    assert "no guard or stop reads it" in paragraph


def test_stopThreeMakesNoCertifyCallAndRecordsCertificateNone():
    stop = _line("STOP-3:")
    assert "makes no certify call" in stop
    assert "certificate=none" in stop


@pytest.mark.parametrize("prefix", ("STOP-2 has two cases", "STOP-4:"))
def test_stopTwoAndFourRecordCertificateNoneWithNoExtraCall(prefix):
    stop = _paragraph(prefix)
    assert "certificate=none" in stop
    assert "no extra certify call" in stop


def test_outputContractKeepsCertificateOutOfChangedFilesAndRecordsCertifyFailure():
    contract = _section("Output contract")
    assert "The certificate is never listed in Changed files." in contract
    assert (
        "A certify call that exits non-zero is recorded verbatim in State and evidence "
        "and in Flags; it changes no test, no code and no stop."
    ) in contract
    assert (
        "A multi-test step keeps the certificate of its first cycle in the evidence "
        "of that cycle."
    ) in contract
