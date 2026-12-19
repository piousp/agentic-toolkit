"""Cases for scripts/audit_findings.py."""

import importlib.util
import sys

from support.paths import FIX, ROOT

SCRIPT = "scripts/audit_findings.py"
FINDINGS = FIX / "findings"
REPORT = FINDINGS / "report.json"
NO_CONFIGURATION = {
    "SYSTEMONE_BASE_URL": None,
    "SYSTEMONE_MODEL": None,
    "SYSTEMONE_API_KEY": None,
}


def judged(run, response=None, *, report=REPORT, root=None, env=None):
    """Run audit_findings.py on `report`, with `response` as the saved model answer."""
    argv = [sys.executable, SCRIPT]
    if root is not None:
        argv += ["--root", str(root)]
    if response is not None:
        argv += ["--response-file", str(FINDINGS / response)]
    return run(argv + [str(report)], env=env)


def missing_lines(lines, result):
    """The lines of `lines` that the stream of `result` does not carry whole."""
    return [line for line in lines if line not in result.splitlines()]


def test_findings_the_judge_holds_valid_are_accepted(run):
    """audit_findings accepts findings the judge holds valid"""
    result = judged(run, "valid.json")
    want = [
        "audit_findings: agents/coding/code-qa/AGENT.md F1 valid valid 0.8000 invalid 0.1000 uncertain 0.1000",
        "audit_findings: agents/coding/code-qa/AGENT.md F2 valid valid 0.7000 invalid 0.2000 uncertain 0.1000",
        "audit_findings: agents/coding/code-qa/AGENT.md F3 valid valid 0.7500 invalid 0.1500 uncertain 0.1000",
        "audit_findings: 3 valid, 0 invalid, 0 uncertain",
    ]

    assert result.code == 0, str(result)
    assert missing_lines(want, result.out) == [], str(result)


def test_a_finding_to_fix_is_reported(run):
    """audit_findings reports a report with a finding to fix"""
    result = judged(run, "mixed.json")
    want = [
        "audit_findings: agents/coding/code-qa/AGENT.md F2 invalid valid 0.1000 invalid 0.8000 uncertain 0.1000",
        "audit_findings: agents/coding/code-qa/AGENT.md F3 uncertain valid 0.2000 invalid 0.2000 uncertain 0.6000",
        "audit_findings: 1 valid, 1 invalid, 1 uncertain",
        "audit_findings: 2 finding(s) to fix",
    ]

    assert result.code == 1, str(result)
    assert missing_lines(want, result.out) == [], str(result)


def test_an_exact_tie_reads_as_uncertain(run):
    """audit_findings reads an exact tie as uncertain"""
    result = judged(run, "tie.json")
    want = [
        "audit_findings: agents/coding/code-qa/AGENT.md F1 uncertain valid 0.4500 invalid 0.4500 uncertain 0.1000",
        "audit_findings: 2 valid, 0 invalid, 1 uncertain",
    ]

    assert result.code == 1, str(result)
    assert missing_lines(want, result.out) == [], str(result)


def test_a_response_without_an_answer_is_rejected(run):
    """audit_findings rejects a response without an answer"""
    result = judged(run, "missing-answer.json")

    assert result.code == 2, str(result)
    assert (
        "audit_findings: the response has no answer for finding_F2"
        in result.err.splitlines()
    ), str(result)


def test_a_probability_that_is_not_a_number_is_rejected(run):
    """audit_findings rejects a probability that is not a number"""
    result = judged(run, "bad-probability.json")

    assert result.code == 2, str(result)
    assert (
        "audit_findings: the probability for valid in finding_F1 is not a number"
        in result.err.splitlines()
    ), str(result)


def test_a_report_without_findings_is_skipped(run):
    """audit_findings skips a report without findings"""
    result = judged(
        run, report=FINDINGS / "report-empty.json", env=NO_CONFIGURATION
    )
    want = [
        "audit_findings: agents/coding/code-qa/AGENT.md: skipped, no findings",
        "audit_findings: 0 valid, 0 invalid, 0 uncertain",
    ]

    assert result.code == 0, str(result)
    assert missing_lines(want, result.out) == [], str(result)


def test_probabilities_that_do_not_sum_to_one_are_read(run):
    """audit_findings reads probabilities that do not sum to 1"""
    result = judged(run, "unsummed.json")
    want = [
        "audit_findings: agents/coding/code-qa/AGENT.md F1 uncertain valid 0.3000 invalid 0.2000 uncertain 0.1000",
        "audit_findings: 2 valid, 0 invalid, 1 uncertain",
        "audit_findings: 1 finding(s) to fix",
    ]

    assert result.code == 1, str(result)
    assert missing_lines(want, result.out) == [], str(result)


def test_the_state_carries_the_audited_artifact():
    """audit_findings puts the audited artifact in the state"""
    spec = importlib.util.spec_from_file_location(
        "audit_findings", ROOT / "scripts" / "audit_findings.py"
    )
    audit_findings = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit_findings)

    report = audit_findings.load_report(
        FINDINGS / "report-tree.json", FINDINGS / "tree"
    )
    state = audit_findings.request_body(
        "judge-model", report, report["findings"], ["finding_F1", "finding_F2"]
    )["state"]

    assert state == {
        "artifact": "agents/demo/demo/AGENT.md",
        "kind": "agent",
        "audited_with": "audit-fixture",
        "verdict": "The demo artifact holds.",
        "artifact_text": (
            "\n# Demo agent\n\nname: demo\n\n"
            "A line that keeps its trailing space. \n\n"
            "Last line without a closing newline"
        ),
    }


def test_a_report_whose_artifact_is_not_there_is_rejected(run):
    """audit_findings rejects a report whose artifact is not there"""
    result = judged(
        run,
        report=FINDINGS / "report-nosuch-artifact.json",
        root=FINDINGS / "tree",
        env=NO_CONFIGURATION,
    )

    assert result.code == 2, str(result)
    assert any(
        line.startswith(
            "audit_findings: cannot read the artifact agents/demo/nosuch/AGENT.md: "
        )
        for line in result.err.splitlines()
    ), str(result)


def test_an_artifact_it_cannot_read_is_rejected(run):
    """audit_findings rejects an artifact it cannot read"""
    result = judged(
        run,
        report=FINDINGS / "report-directory-artifact.json",
        root=FINDINGS / "tree",
        env=NO_CONFIGURATION,
    )

    assert result.code == 2, str(result)
    assert any(
        line.startswith(
            "audit_findings: cannot read the artifact agents/demo/demo: "
        )
        for line in result.err.splitlines()
    ), str(result)
