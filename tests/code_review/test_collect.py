"""Cases for `collect` and `diff_files` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    QA_REPORTS,
    REPORTS,
    code_review,
    document,
    output,
    record,
)

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline" / "acme-widget-pr12-r1.work"
CR_REPORTS = REPORTS / "code-reviewer"
TR_REPORTS = REPORTS / "tests-reviewer"


def work_of(tmp_path, name, edits=None):
    """A copy of the pipeline work dir named `name`, its reports naming its own diff.

    `edits` maps an agent to the transformation of its report text, applied before the work path is substituted.
    """
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PIPELINE / "manifest.json", work / "manifest.json")
    shutil.copyfile(PIPELINE / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (PIPELINE / f"{agent}.md").read_text(encoding="utf-8")
        if edits and agent in edits:
            text = edits[agent](text)
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    return work


def record_field(work, key, name):
    """The value of one field of the record `key` holds in the round's records.json, or "missing"."""
    found = record(document(work / "records.json"), key)
    return "missing" if found is None else found[name]


def group_of(work, key):
    """The member keys of the group holding `key`, comma-joined, or "none" when no group holds it."""
    groups = document(work / "groups.json")["groups"]
    found = [
        ",".join(member["key"] for member in group["members"])
        for group in groups
        if key in [member["key"] for member in group["members"]]
    ]
    return found[0] if found else "none"


def test_a_diff_with_a_byte_outside_utf8_keeps_the_round(run, tmp_path):
    """pablo-code-review collect: a diff with a byte outside UTF-8 keeps the round"""
    work = work_of(tmp_path, "non-utf8-diff")
    patch = work / "diff.patch"
    added = b"+  return order.id;"
    patch.write_bytes(patch.read_bytes().replace(added, added + b" // caf\xe9", 1))
    result = code_review(run, "collect", work)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: collect ok; records: 16; groups: 1", str(result)
    assert (work / "records.json").exists(), str(result)


def test_records_and_groups_are_byte_identical_across_runs(run, tmp_path):
    """pablo-code-review collect: records.json and groups.json are byte-identical across runs"""
    work = work_of(tmp_path, "determinism")
    first = code_review(run, "collect", work, env={"PYTHONHASHSEED": "1"})
    assert first.code == 0, str(first)
    records = (work / "records.json").read_bytes()
    groups = (work / "groups.json").read_bytes()
    second = code_review(run, "collect", work, env={"PYTHONHASHSEED": "2"})

    assert second.code == 0, str(second)
    assert (work / "records.json").read_bytes() == records, f"records.json differs across runs\n{first}\n{second}"
    assert (work / "groups.json").read_bytes() == groups, f"groups.json differs across runs\n{first}\n{second}"


def test_a_basename_resolves_to_its_diff_path(run, tmp_path):
    """pablo-code-review collect: a basename resolves to its diff path"""
    work = work_of(tmp_path, "basename")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = record_field(work, "cr.F2", "locations")

    assert got == [{"end": 12, "path": "src/order.ts", "start": 12}], f"locations {got!r}, {result}"


def test_cross_agent_overlap_forms_a_group(run, tmp_path):
    """pablo-code-review collect: cross-agent overlap forms a group"""
    work = work_of(tmp_path, "overlap")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = group_of(work, "qa.F2")

    assert "cr.F2" in got.split(","), f"group of qa.F2 {got!r}, {result}"


def test_same_agent_overlap_never_links(run, tmp_path):
    """pablo-code-review collect: same-agent overlap never links"""
    work = work_of(tmp_path, "same-agent")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    first = group_of(work, "qa.F1")
    third = group_of(work, "qa.F3")

    assert (first, third) == ("none", "none"), (
        f"group of qa.F1 {first!r}, of qa.F3 {third!r}, {result}"
    )


def test_adjacent_ranges_do_not_group(run, tmp_path):
    """pablo-code-review collect: adjacent ranges do not group"""
    work = work_of(tmp_path, "adjacent")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = group_of(work, "cr.F3")

    assert got == "none", f"group of cr.F3 {got!r}, {result}"


def test_a_gap_is_never_grouped(run, tmp_path):
    """pablo-code-review collect: a gap is never grouped"""
    work = work_of(
        tmp_path,
        "gap",
        edits={
            "tests-reviewer": lambda text: text.replace(
                "- [MEDIUM] src/order.ts:10: ",
                "- [MEDIUM] src/order.ts:12: ",
            )
        },
    )
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    gap = group_of(work, "tr.G1")
    mate = group_of(work, "cr.F2")

    assert (gap, mate) == ("none", "qa.F2,cr.F2"), (
        f"group of tr.G1 {gap!r}, of cr.F2 {mate!r}, {result}"
    )


def test_a_note_is_never_grouped(run, tmp_path):
    """pablo-code-review collect: a note is never grouped"""
    work = work_of(tmp_path, "fyi")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    fyi = group_of(work, "cr.N1")
    mate = group_of(work, "cr.F2")

    assert (fyi, mate) == ("none", "qa.F2,cr.F2"), (
        f"group of cr.N1 {fyi!r}, of cr.F2 {mate!r}, {result}"
    )


def test_a_whole_file_location_overlaps_only_another_whole_file_location(cr_scripts):
    """pablo-code-review collect: a whole-file location overlaps only another whole-file location"""
    import report_parsers
    from review_model import candidate_groups

    def one(key, source, start, end):
        return report_parsers.Record(
            key, source, key, "x", "LOW", key, (report_parsers.Location("src/a.ts", start, end),), (), None
        )

    def grouped(*records):
        return [[member.key for member in group.members] for group in candidate_groups(records)]

    got = (
        grouped(one("qa.F1", "code-qa", None, None), one("cr.F1", "code-reviewer", 3, 9)),
        grouped(one("qa.F1", "code-qa", None, None), one("cr.F1", "code-reviewer", None, None)),
    )

    assert got == ([], [["qa.F1", "cr.F1"]]), f"got {got!r}"


def test_a_tests_reviewer_record_groups_with_a_code_qa_record_on_the_same_location_ranked_after_it(cr_scripts):
    """pablo-code-review collect: a tests-reviewer record groups with a code-qa record on the same location, ranked after it"""
    import report_parsers
    from review_model import candidate_groups

    def one(key, source):
        return report_parsers.Record(
            key, source, key, "x", "LOW", key, (report_parsers.Location("src/a.ts", 3, 9),), (), None
        )

    got = [
        [member.key for member in group.members]
        for group in candidate_groups((one("qa.F2", "code-qa"), one("tr.F1", "tests-reviewer")))
    ]

    assert got == [["qa.F2", "tr.F1"]], f"got {got!r}"


def test_a_quoted_non_ascii_header_decodes_to_the_real_path(cr_scripts):
    """pablo-code-review diff_files: a quoted non-ASCII header decodes to the real path"""
    from review_model import DiffFile, diff_files

    header = 'diff --git "a/src/caf\\303\\251.ts" "b/src/caf\\303\\251.ts"'
    got = diff_files(header + "\nindex 1111111..2222222 100644\n@@ -1 +1 @@\n-a\n+b\n")[0]

    assert got == DiffFile(path="src/café.ts", status="modified"), f"got {got!r}"


def test_a_finding_outside_the_diff_becomes_a_question(run, tmp_path):
    """pablo-code-review collect: a finding outside the diff becomes a question"""
    work = work_of(tmp_path, "demote")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = (
        record_field(work, "cr.F1", "severity"),
        record_field(work, "cr.F1", "demoted_from"),
        record_field(work, "cr.F2", "demoted_from"),
    )

    assert got == ("QUESTION", "HIGH", None), f"got {got!r}, {result}"


def test_a_finding_on_a_non_ascii_path_keeps_its_severity(run, tmp_path):
    """pablo-code-review collect: a finding on a non-ASCII path keeps its severity"""
    work = work_of(
        tmp_path,
        "non-ascii",
        edits={
            "code-qa": lambda text: text.replace(
                "2. [LOW] src/order.ts:10-14: a discount larger than the subtotal produces a negative total",
                "2. [HIGH] src/café.ts:1: a discount larger than the subtotal produces a negative total",
            ).replace(
                "   Lens: data\n",
                "   Lens: data\n   Fix: deterministic check - clamp the subtraction at zero.\n",
            )
        },
    )
    with (work / "diff.patch").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(
            'diff --git "a/src/caf\\303\\251.ts" "b/src/caf\\303\\251.ts"\n'
            "index 1111111..2222222 100644\n@@ -1 +1 @@\n-a\n+b\n"
        )
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = (record_field(work, "qa.F2", "severity"), record_field(work, "qa.F2", "demoted_from"))

    assert got == ("HIGH", None), f"severity and demoted_from {got!r}, {result}"


def test_a_basename_matching_zero_or_two_diff_paths_stays_unresolved(run, tmp_path):
    """pablo-code-review collect: a basename matching zero or two diff paths stays unresolved"""
    work = work_of(tmp_path, "ambiguous")
    with (work / "diff.patch").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(
            "diff --git a/lib/order.ts b/lib/order.ts\n"
            "index 1111111..2222222 100644\n"
            "--- a/lib/order.ts\n"
            "+++ b/lib/order.ts\n"
            "@@ -1 +1 @@\n-a\n+b\n"
        )
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = (
        record_field(work, "cr.F2", "locations"),
        record_field(work, "cr.F1", "locations"),
    )

    assert got == (
        [{"end": 12, "path": "order.ts", "start": 12}],
        [{"end": 7, "path": "src/other.ts", "start": 7}],
    ), f"got {got!r}, {result}"


def test_a_derived_diff_report_is_rejected(run, tmp_path):
    """pablo-code-review collect: a derived-diff report is rejected"""
    work = work_of(
        tmp_path,
        "derived",
        edits={
            "code-qa": lambda text: text.replace(
                "diff: handed-in: @WORK@/diff.patch", "diff: derived: git diff main...HEAD"
            )
        },
    )
    result = code_review(run, "collect", work)
    want = (
        f"code-review: {work}/code-qa.md:2: the report must review the handed-in diff: "
        f"expected `diff: handed-in: {work}/diff.patch`"
    )

    assert result.code == 1, str(result)
    assert output(result) == want, str(result)
    assert not (work / "records.json").exists(), str(result)


def test_one_line_per_malformed_report_in_agent_order(run, tmp_path):
    """pablo-code-review collect: one line per malformed report, in agent order"""
    work = work_of(
        tmp_path,
        "malformed",
        edits={"tests-reviewer": lambda text: text.replace("### Verdict: BLOCK", "### Verdict: SOUND")},
    )
    shutil.copyfile(CR_REPORTS / "invalid-verdict.md", work / "code-reviewer.md")
    shutil.copyfile(QA_REPORTS / "invalid-verdict.md", work / "code-qa.md")
    result = code_review(run, "collect", work)
    lines = output(result).splitlines()
    got = ",".join(":".join(line.split(":")[:2]).replace(f"{work}/", "") for line in lines)

    assert result.code == 1, str(result)
    assert len(lines) == 3, str(result)
    assert got == "code-review: code-reviewer.md,code-review: code-qa.md,code-review: tests-reviewer.md", (
        f"got {got!r}, {result}"
    )
    assert not (work / "records.json").exists(), str(result)


def test_a_declined_review_is_exit_4(run, tmp_path):
    """pablo-code-review collect: a declined review is exit 4"""
    work = work_of(tmp_path, "declined")
    shutil.copyfile(CR_REPORTS / "no-changes.md", work / "code-reviewer.md")
    shutil.copyfile(TR_REPORTS / "no-changes.md", work / "tests-reviewer.md")
    result = code_review(run, "collect", work)
    want = (
        "code-review: code-reviewer did not review: No changes to review.\n"
        "code-review: tests-reviewer did not review: No changes to review."
    )

    assert result.code == 4, str(result)
    assert output(result) == want, str(result)
    assert not (work / "records.json").exists(), str(result)


def test_the_diff_is_the_file_the_manifest_names(run, tmp_path):
    """pablo-code-review collect: the diff is the file the manifest names"""
    work = work_of(tmp_path, "renamed")
    (work / "diff.patch").rename(work / "changes.patch")
    for name in ("manifest.json", "code-reviewer.md", "code-qa.md", "tests-reviewer.md"):
        path = work / name
        path.write_text(
            path.read_text(encoding="utf-8").replace("diff.patch", "changes.patch"), encoding="utf-8"
        )
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = record_field(work, "cr.F2", "locations")

    assert got == [{"end": 12, "path": "src/order.ts", "start": 12}], f"locations {got!r}, {result}"


def test_a_missing_report_is_an_environment_error(run, tmp_path):
    """pablo-code-review collect: a missing report is an environment error"""
    work = work_of(tmp_path, "unreadable")
    (work / "code-qa.md").unlink()
    result = code_review(run, "collect", work)

    assert result.code == 2, str(result)
    assert output(result).startswith(f"code-review: cannot read {work}/code-qa.md: "), str(result)
    assert not (work / "records.json").exists(), str(result)


def test_a_manifest_naming_no_agent_falls_back_to_the_three_reviewers_and_records_no_summary(run, tmp_path):
    """pablo-code-review collect: a manifest naming no agent falls back to the three reviewers and records no summary"""
    work = work_of(tmp_path, "agents")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    agents = document(work / "records.json")["agents"]
    got = (
        ",".join(sorted(agents)),
        agents["tests-reviewer"]["verdict"],
        ",".join(sorted(agents["code-qa"])),
    )

    assert got == ("code-qa,code-reviewer,tests-reviewer", "BLOCK", "status,verdict"), (
        f"got {got!r}, {result}"
    )


def test_the_pipeline_fixture_matches_expected_txt(run, tmp_path):
    """pablo-code-review collect: the pipeline fixture matches EXPECTED.txt"""
    work = work_of(tmp_path, "full")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    assert output(result) == "code-review: collect ok; records: 16; groups: 1", str(result)
    order = ",".join(item["key"] for item in document(work / "records.json")["records"])
    numbered = ";".join(
        group["group"] + "=" + ",".join(member["key"] for member in group["members"])
        for group in document(work / "groups.json")["groups"]
    )

    assert order == (
        "tr.F2,cr.F4,qa.Q1,tr.G1,qa.F2,cr.F2,cr.F3,cr.F1,qa.F1,qa.F3,tr.F1,qa.Q2,qa.N1,cr.N1,cr.N2,tr.N1"
    ), f"records {order!r}, {result}"
    assert numbered == "g1=qa.F2,cr.F2", f"groups {numbered!r}, {result}"


def test_records_json_holds_no_coverage_key(run, tmp_path):
    """pablo-code-review collect: records.json holds no coverage key"""
    work = work_of(tmp_path, "no-coverage")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    keys = sorted(document(work / "records.json"))

    assert keys == ["agents", "records", "residual_risk", "schema"], f"keys {keys!r}, {result}"


def test_the_migrated_code_qa_report_is_read_its_verdict_and_its_note(run, tmp_path):
    """pablo-code-review collect: the migrated code-qa report is read, its verdict and its note"""
    work = work_of(tmp_path, "qa-note")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    doc = document(work / "records.json")
    note = record(doc, "qa.N1")
    got = (
        doc["agents"]["code-qa"]["verdict"],
        note["severity"],
        note["agent_severity"],
        note["ref"],
        doc["residual_risk"]["code-qa"],
    )

    assert got == (
        "BLOCK",
        "FYI",
        "NOTE",
        "N1",
        "Residual risk: the deployed configuration that may override the retry count of src/pay.ts was not read.",
    ), f"got {got!r}, {result}"


def test_a_demanded_agent_with_no_report_of_it_is_an_environment_error(run, tmp_path):
    """pablo-code-review collect: a demanded agent with no report of it is an environment error"""
    work = work_of(tmp_path, "missing-report")
    (work / "tests-reviewer.md").unlink()
    result = code_review(run, "collect", work)

    assert result.code == 2, str(result)
    assert output(result).startswith(f"code-review: cannot read {work}/tests-reviewer.md: "), str(result)
    assert not (work / "records.json").exists(), str(result)


def test_a_tests_reviewer_finding_outside_the_diff_becomes_a_question(run, tmp_path):
    """pablo-code-review collect: a tests-reviewer finding outside the diff becomes a question"""
    work = work_of(tmp_path, "demote-tests")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = (
        record_field(work, "tr.F1", "severity"),
        record_field(work, "tr.F1", "demoted_from"),
        record_field(work, "tr.F2", "severity"),
        record_field(work, "tr.F2", "demoted_from"),
    )

    assert got == ("QUESTION", "BLOCK", "HIGH", None), f"got {got!r}, {result}"


def test_a_one_agent_round_collects_and_finalizes(run, tmp_path):
    """pablo-code-review collect: a one-agent round collects and finalizes"""
    work = work_of(tmp_path, "one-agent")
    manifest = document(work / "manifest.json")
    manifest.update({"agents": ["code-reviewer"], "round": 2})
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for agent in ("code-qa", "tests-reviewer"):
        (work / f"{agent}.md").unlink()
    collected = code_review(run, "collect", work)
    finalized = code_review(run, "finalize", work)

    assert collected.code == 0, str(collected)
    assert finalized.code == 0, str(finalized)
    agents = sorted(document(work / "records.json")["agents"])
    assert agents == ["code-reviewer"], f"agents {agents!r}, {collected}"


def test_the_round_carries_the_residual_risk_the_tests_reviewer_reported(run, tmp_path):
    """pablo-code-review collect: the round carries the residual risk the tests-reviewer reported"""
    work = work_of(tmp_path, "residual")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    got = document(work / "records.json")["residual_risk"].get("tests-reviewer")

    assert got == (
        "Residual risk: src/new-util.ts changed with no test that a mutation of it reddens."
    ), f"got {got!r}, {result}"


def test_collect_reads_each_report_at_the_path_its_report_flag_names(run, tmp_path):
    """pablo-code-review collect: collect reads each report at the path its --report flag names"""
    work = work_of(tmp_path, "handed-in")
    handed = tmp_path / "handed-in-reports"
    handed.mkdir()
    flags = []
    for agent in AGENTS:
        path = handed / f"{agent}-1.md"
        (work / f"{agent}.md").rename(path)
        flags += ["--report", f"{agent}={path}"]
    result = code_review(run, "collect", work, *flags)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: collect ok; records: 16; groups: 1", str(result)
    assert (work / "records.json").exists(), str(result)
    assert list(work.glob("*.md")) == [], str(result)


def test_collect_names_the_path_it_read_in_the_diagnostic_of_a_malformed_report(run, tmp_path):
    """pablo-code-review collect: collect names the path it read in the diagnostic of a malformed report"""
    work = work_of(tmp_path, "handed-malformed")
    handed = tmp_path / "handed-malformed-reports"
    handed.mkdir()
    broken = handed / "code-qa-1.md"
    broken.write_text(
        (work / "code-qa.md").read_text(encoding="utf-8").replace("### Verdict: BLOCK", "### Verdict: SOUND"),
        encoding="utf-8",
    )
    (work / "code-qa.md").unlink()
    result = code_review(run, "collect", work, "--report", f"code-qa={broken}")

    assert result.code == 1, str(result)
    assert output(result) == (
        f"code-review: {broken}:29: the verdict line is `### Verdict: PASS`, "
        "`### Verdict: NEEDS WORK` or `### Verdict: BLOCK`"
    ), str(result)
    assert not (work / "records.json").exists(), str(result)


def test_collect_refuses_a_report_value_naming_no_agent_of_the_round(run, tmp_path):
    """pablo-code-review collect: collect refuses a --report value naming no agent of the round"""
    work = work_of(tmp_path, "handed-stranger")
    manifest = document(work / "manifest.json")
    manifest.update({"agents": ["code-reviewer"], "round": 2})
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for agent in ("code-qa", "tests-reviewer"):
        (work / f"{agent}.md").unlink()
    second = tmp_path / "second-code-reviewer.md"
    shutil.copyfile(work / "code-reviewer.md", second)
    stranger = code_review(run, "collect", work, "--report", "code-qa=x")
    bare = code_review(run, "collect", work, "--report", "code-reviewer")
    twice = code_review(
        run,
        "collect",
        work,
        "--report",
        f"code-reviewer={work / 'code-reviewer.md'}",
        "--report",
        f"code-reviewer={second}",
    )

    got = (stranger.code, output(stranger), bare.code, output(bare), twice.code, output(twice))
    want = (
        2,
        "code-review: --report code-qa=x: the round demands code-reviewer, not code-qa",
        2,
        "code-review: --report code-reviewer: must be AGENT=PATH",
        2,
        f"code-review: --report code-reviewer={second}: code-reviewer is given twice",
    )

    assert got == want, f"got {got!r}"
    assert not (work / "records.json").exists(), str(twice)


def test_collect_refuses_a_report_path_it_cannot_read(run, tmp_path):
    """pablo-code-review collect: collect refuses a --report path it cannot read"""
    work = work_of(tmp_path, "handed-missing")
    missing = tmp_path / "gone" / "code-reviewer-1.md"
    (work / "code-reviewer.md").unlink()
    result = code_review(run, "collect", work, "--report", f"code-reviewer={missing}")

    assert result.code == 2, str(result)
    assert output(result).startswith(f"code-review: cannot read {missing}: "), str(result)
    assert not (work / "records.json").exists(), str(result)
