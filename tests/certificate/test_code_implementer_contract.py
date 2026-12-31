"""Cases for the certify calls the code-implementer contract names."""

import re

import pytest

from support.cli import script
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


def test_fixedEvidenceRecordsCertificateNoneForARefusedCall():
    assert (
        "or `none` when no call ran or the call exited non-zero, "
        "and no guard or stop reads it."
    ) in _paragraph("Fixed evidence, identical")


def test_fixedEvidenceKeepsAnEarlierCertificateWhenAStopRecordsNone():
    assert (
        "The `certificate=none` a stop records names no call of that state; "
        "a certificate an earlier S3 or S5 of the run wrote stays at its path, "
        "and the evidence line of that state keeps recording it."
    ) in _paragraph("Fixed evidence, identical")


ROW = "the dispatch carries a `certificate:` row"
NO_ROW = (
    "with no `certificate:` row no certify call runs, "
    "`certificate=none` is recorded and the dispatch is never STOP-1"
)


RULE_REF = "the `certificate:` row rule of Execution boundary and runners"


@pytest.mark.parametrize("location", ("S3", "S5", "STOP-1"))
def test_s3S5AndStopOneReferToTheCertificateRowRule(location):
    text = _line("STOP-1:") if location == "STOP-1" else _contract_text(location)
    assert (RULE_REF in text, "no certify call" in text) == (True, False)


RULE = (
    "The `certificate:` row rule: the certify calls run only when "
    + ROW
    + "; "
    + NO_ROW
    + "."
)


def test_certificateRowRuleIsStatedOnceInTheExecutionBoundary():
    runners = _section("Execution boundary and runners")
    text = AGENT.read_text(encoding="utf-8")
    assert (text.count(NO_ROW), runners.count(RULE)) == (1, 1)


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


FAILURE_SENTENCES = (
    "A certify call that exits non-zero is recorded verbatim in State and evidence "
    "and in Flags; it changes no test, no code and no stop.",
    "In a step with several test lines, certify may refuse a later cycle, "
    "and the certificate of the first cycle stays.",
)


@pytest.mark.parametrize("sentence", FAILURE_SENTENCES)
def test_certifyFailureSentencesLiveOnlyInTheOutputContract(sentence):
    text = AGENT.read_text(encoding="utf-8")
    assert (text.count(sentence), _section("Output contract").count(sentence)) == (1, 1)


SCRIPT = ROOT / "agents/coding/code-implementer/scripts/tdd_certificate.py"

CERTIFICATE_SENTENCES = (
    "Under `mode: tdd`, a dispatch that carries a `certificate:` row gets two more "
    "calls: `tdd_certificate.py certify --phase red` at S3, right after the valid "
    "red, and `tdd_certificate.py certify --phase green` at S5, after the green, "
    "both with the same `--repo`, `--command`, `--cwd`, `--test-file`, `--test-id` "
    "and `--certificate`.",
    "The certificate lives at the absolute path that row names, beside the sealed "
    "report in the staging directory of the run and outside the repository, and the "
    "S3 and S5 evidence records `certificate=<path>`.",
    "A dispatch with no `certificate:` row, `mode: refactor`, a refused certify call, "
    "and STOP-2, STOP-3 and STOP-4 record `certificate=none`, and a certificate an "
    "earlier S3 or S5 of the run wrote stays at its path.",
    "The agent never runs `verify`: the coordinator replays the certificate.",
    "A refused certify call goes to Flags and changes no test, no code and no stop, "
    "and in a step with several test lines the first-cycle certificate stays.",
)
PERSISTED = (
    "Nothing else is persisted beside it but the certificate of a `mode: tdd` run, "
    "and a run that finds nothing to do reports that instead of replaying an earlier one."
)
WRITES = (
    "The sealed report path and the certificate path the dispatch names are the other "
    "writes a run owns, and both sit outside the repository."
)


def _readme_flat():
    return " ".join(README.read_text(encoding="utf-8").split())


def _certificate_paragraphs():
    flat = (" ".join(p.split()) for p in README.read_text(encoding="utf-8").split("\n\n"))
    return [
        p for p in flat if "certify --phase red" in p and "certify --phase green" in p
    ]


def _first_certificate_paragraph():
    return next(iter(_certificate_paragraphs()), "")


def test_readmePublishesExactlyOneCertificateParagraph():
    assert len(_certificate_paragraphs()) == 1


@pytest.mark.parametrize("sentence", CERTIFICATE_SENTENCES)
def test_readmeCertificateParagraphStatesEachRule(sentence):
    assert sentence in _first_certificate_paragraph()


def test_readmeCertificateParagraphNamesNoExitCode():
    paragraph = _first_certificate_paragraph()
    assert paragraph
    assert not re.search(r"\bexit", paragraph, re.IGNORECASE)


def test_readmeReportParagraphPersistsOnlyTheCertificateBesideTheReport():
    flat = _readme_flat()
    assert ("Nothing is persisted beside it," in flat, PERSISTED in flat) == (False, True)


def test_readmeNeverListCountsTheCertificatePathAmongTheRunsWrites():
    flat = _readme_flat()
    assert (
        "The sealed report path is the other write a run owns" in flat,
        WRITES in flat,
    ) == (False, True)


def _documented_call(phase):
    start = f"python3 <agent-dir>/scripts/tdd_certificate.py certify --phase {phase} "
    runners = _section("Execution boundary and runners")
    if start not in runners:
        return []
    call = start + runners.partition(start)[2].partition("`")[0]
    hyphenated = re.sub(r"<([^>]*)>", lambda m: m.group(1).replace(" ", "-"), call)
    return hyphenated.split()[2:]


@pytest.mark.parametrize("phase", ("red", "green"))
def test_documentedCertifyCallParsesWithTheScriptParser(phase):
    parsed = script(SCRIPT).build_parser().parse_args(_documented_call(phase))
    assert vars(parsed) == {
        "subcommand": "certify",
        "phase": phase,
        "repo": "repo",
        "command": "test-command",
        "cwd": "command-directory",
        "test_file": "test-path",
        "test_id": "test-id",
        "certificate": "certificate-path",
    }
