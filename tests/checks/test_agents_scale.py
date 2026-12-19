"""Cases for the severity scale the three reviewer agents share."""

import re

from support.agent_docs import CR, QA, QA_REFS, TR, bullet, para, read, section

REFS = "agents/coding/tests-reviewer/references/"


def test_the_naming_clarity_row_rates_low():
    """agents scale: code-reviewer names the Naming clarity table row rates LOW"""
    row = [line for line in CR.splitlines() if line.startswith("| Naming clarity |")]

    assert len(row) == 1, row
    cells = [cell.strip() for cell in row[0].strip().strip("|").split("|")]
    assert cells[1:3] == ["LOW", "LOW"], cells


def test_the_naming_clarity_heading_reads_low():
    """agents scale: code-reviewer names the Naming clarity heading reads LOW"""
    assert "\n### Naming clarity (LOW)\n" in CR


def test_the_nit_bullet_lacks_naming():
    """agents scale: code-reviewer names the NIT bullet of Severity lacks naming"""
    nit = para(section(CR, "## Severity"), "- **NIT**")

    assert "naming" not in nit.lower(), nit


def test_the_gate_line_keeps_naming_clarity_low():
    """agents scale: code-reviewer names the gate line keeps a Naming clarity LOW"""
    gate = para(CR, "NITs (").replace("\n", " ")

    assert "Naming," not in gate, gate
    assert "Naming clarity LOW" in gate, gate


def test_the_gate_line_says_a_low_carries_the_full_label_set():
    """agents scale: code-reviewer names the gate line says a LOW carries the full label set"""
    gate = para(CR, "survive the gate").replace("\n", " ")

    assert "full label set" in gate, gate
    nits, low = gate.split(";", 1)
    assert "Naming clarity LOW" in low, gate
    assert "Section, Rule and Evidence" in nits, gate
    assert "Section, Rule and Evidence" not in low, gate


def test_high_needs_every_input_on_a_real_path():
    """agents scale: code-reviewer high needs every input on a real path"""
    high = bullet(section(CR, "## Severity"), "- **HIGH**")

    assert "every input on a path real use takes" in high, high


def test_code_qa_high_needs_every_input_on_the_path():
    """agents scale: code-qa high needs every input on the path"""
    rubric = bullet(QA, "  - **HIGH**:")

    assert "every input" in rubric, rubric
    assert "non-default path now produces" not in rubric, rubric
    quoting = [
        line
        for reference in QA_REFS
        for line in reference.splitlines()
        if "wrong output for a traced consumer" in line and "HIGH requires" in line
    ]
    assert quoting, "no references line quotes the HIGH clause"
    assert all("every input" in line for line in quoting), quoting


def test_red_flags_rate_a_race_by_the_scale():
    """agents scale: code-reviewer red flags rate a race by the Scale"""
    row = [
        line
        for line in CR.splitlines()
        if line.startswith("| Red Flags |") and line.count("|") >= 6
    ]

    assert len(row) == 1, row
    cells = [cell.strip() for cell in row[0].strip().strip("|").split("|")]
    assert cells[2] == "BLOCK, HIGH, MEDIUM", cells
    flags = section(CR, "## Checklist")
    for start in ("- Non-deterministic code", "- Hidden mutable shared state"):
        item = bullet(flags, start)
        assert "rated by the Scale" in item, item


def test_the_tests_reviewer_block_is_only_a_broken_suite():
    """agents scale: tests-reviewer block is only a broken suite"""
    block = bullet(section(TR, "## Findings discipline"), "  - **BLOCK**:")

    assert "stale reference" in block, block
    assert "passes regardless of any mutation" not in block, block


def test_tests_reviewer_test_form_findings_are_low():
    """agents scale: tests-reviewer test form findings are LOW"""
    rubric = section(TR, "## Findings discipline")
    low = bullet(rubric, "  - **LOW**:")
    nit = bullet(rubric, "  - **NIT**:")

    for word in ("implementation-coupled", "named for HOW", "failure message"):
        assert word in low, low
    assert "failure message" not in nit, nit


def test_tests_reviewer_references_rate_a_vacuous_test_high_and_a_vague_failure_message_low():
    """agents scale: tests-reviewer references rate a vacuous test HIGH and a vague failure message LOW"""
    muts = [
        line
        for line in read(REFS + "mutations.md").splitlines()
        if "claims to cover" in line or "false claim of coverage" in line
    ]
    assert muts, "no mutations.md line states the vacuous test claim"
    assert all("BLOCK" not in line for line in muts), muts
    msg = [
        line
        for line in read(REFS + "doctrine.md").splitlines()
        if "does not localize the defect" in line
    ]
    assert msg, "no doctrine.md line names the failure message"
    assert all("LOW" in line and "NIT" not in line for line in msg), msg
    suite = [
        line
        for line in read(REFS + "suite.md").splitlines()
        if "that reference resolves at" in line
    ]
    assert suite, "no suite.md line states the broken suite finding"
    assert all("BLOCK" in line for line in suite), suite


def test_tests_reviewer_references_agree_with_the_rubric():
    """agents scale: tests-reviewer references agree with the rubric"""
    examples = " ".join(read(REFS + "findings-examples.md").split())
    assert not re.search(r"BLOCK[^.]*claims to cover", examples), (
        "findings-examples.md rates the vacuous test BLOCK"
    )
    dup = [
        line
        for line in read(REFS + "findings-examples.md").splitlines()
        if "the setup repeats" in line
    ]
    assert dup, "no findings-examples.md line holds the rejected duplication example"
    assert all("[MEDIUM]" not in line for line in dup), dup
    mut = " ".join(read(REFS + "mutations.md").split())
    skipped = mut[mut.index("**Skipped**"):mut.index("Two near misses")]
    assert "path real use takes" in skipped, skipped
