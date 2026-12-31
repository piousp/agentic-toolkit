"""Cases for the certify calls the code-implementer contract names."""

import re

import pytest

from support.paths import ROOT

AGENT = ROOT / "agents/coding/code-implementer/AGENT.md"
README = ROOT / "agents/coding/code-implementer/README.md"
CALL = (
    "python3 <agent-dir>/scripts/tdd_certificate.py certify "
    "--phase {phase} --repo <repo> --command <test command> "
    "--cwd <command directory> --test-file <test path> --test-id <test id> "
    "--certificate <certificate path>"
)
AGENT_DIR = (
    "`<agent-dir>` is the directory this agent prompt is installed in, "
    "whose `scripts/` directory holds `tdd_certificate.py`."
)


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
    ("location", "phases"),
    (
        ("S3", ["red"]),
        ("S5", ["green"]),
        ("tdd", ["red", "green"]),
        ("Execution boundary and runners", ["red", "green"]),
        ("Hard limits", ["<red|green>"]),
    ),
)
def test_certifyCallsAppearInTheirFullSpelling(location, phases):
    text = _contract_text(location)
    assert text.count("tdd_certificate.py certify") == len(phases)
    for phase in phases:
        assert CALL.format(phase=phase) in text


def test_bothCertifyCallsPassTheSameCwd():
    runners = _section("Execution boundary and runners")
    assert (
        "Both certify calls pass the same `--cwd`: the directory the test command runs in."
        in runners
    )


def test_agentDirIsDefinedOnceInTheExecutionBoundary():
    runners = _section("Execution boundary and runners")
    text = AGENT.read_text(encoding="utf-8")
    assert (runners.count(AGENT_DIR), text.count(AGENT_DIR)) == (1, 1)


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
    assert "`certificate=<absolute path|none>`" in paragraph
    assert "no guard or stop reads it" in paragraph
    assert "S3" in paragraph
    assert "S5" in paragraph


ROW = "the dispatch carries a `certificate:` row"
NO_ROW = (
    "with no `certificate:` row no certify call runs, "
    "`certificate=none` is recorded and the dispatch is never STOP-1"
)


def test_certifyRunsOnlyWithACertificateRow():
    runners = _section("Execution boundary and runners")
    assert ROW in runners
    assert NO_ROW in runners


@pytest.mark.parametrize("location", ("S3", "S5"))
def test_s3AndS5RowsCertifyOnlyWithACertificateRow(location):
    row = _contract_text(location)
    assert ROW in row
    assert NO_ROW in row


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


@pytest.mark.parametrize("heading", ("Output contract", "Flags and open questions"))
def test_reportContractAndFlagsRecordACertifyFailure(heading):
    section = _section(heading)
    assert (
        "A certify call that exits non-zero is recorded verbatim in State and evidence "
        "and in Flags; it changes no test, no code and no stop."
    ) in section
    assert (
        "In a step with several test lines, certify may refuse a later cycle, "
        "and the certificate of the first cycle stays."
    ) in section


def test_readmePublishesOneCertificateParagraphAndDropsTheFalsifiedSentences():
    text = README.read_text(encoding="utf-8")
    flat = " ".join(text.split())
    paragraphs = [
        flat_p
        for flat_p in (" ".join(p.split()) for p in text.split("\n\n"))
        if "certify --phase red" in flat_p and "certify --phase green" in flat_p
    ]
    assert len(paragraphs) == 1
    paragraph = paragraphs[0]
    for needle in (
        "S3",
        "S5",
        "beside the sealed report",
        "outside the repository",
        "`certificate=none`",
    ):
        assert needle in paragraph
    assert not re.search(r"\bexit", paragraph, re.IGNORECASE)
    assert "Nothing is persisted beside it," not in flat
    assert "The sealed report path is the other write a run owns" not in flat
    assert "Nothing else is persisted beside it but the certificate" in flat
    assert "the certificate path the dispatch names are the other writes a run owns" in flat
