"""Cases for the confirmations of prepare, finalize and findings of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import re
import shutil
from pathlib import Path

import pytest

from code_review.helpers import AGENTS, FIXTURES, add_history, code_review, document, output

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
WORK = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
CONFIRMS = "pablo-code-review/confirms/v1"
CONFIRMATIONS = "pablo-code-review/confirmations/v1"
DELTA = {"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}
OPEN = {"round": 1, "id": "L1", "severity": "LOW", "location": "src/b.ts:3", "title": "the open finding"}
WANT_ROWS = [
    {**DELTA, "status": "resolved", "reason": "the repair landed"},
    {**OPEN, "status": "open", "reason": None},
]
ANSWERS = [
    {"round": 1, "id": "M1", "status": "resolved", "reason": "the repair landed"},
    {"round": 1, "id": "L1", "status": "open", "reason": None},
]
WANT_BLOCK = (
    "## Confirmations\n"
    "| Finding | Severity | Location | Title | Status |\n"
    "|---|---|---|---|---|\n"
    "| r1:M1 | MEDIUM | src/a.ts:1-2 | the delta finding | resolved: the repair landed |\n"
    "| r1:L1 | LOW | src/b.ts:3 | the open finding | open |"
)


def collected(run, tmp_path, name):
    """A copy of the pipeline work dir named `name`, collected with the merge file beside its records."""
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WORK / "manifest.json", work / "manifest.json")
    shutil.copyfile(WORK / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (WORK / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    shutil.copyfile(MERGE, work / "merge.json")
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    add_history(work)
    return work


def asked(work, findings):
    """Write the confirms file that asks about `findings` into the round."""
    (work / "confirms.json").write_text(json.dumps({"schema": CONFIRMS, "findings": findings}) + "\n", encoding="utf-8")


def answering(work, rows=None, text=None):
    """Write the confirm.json of the round from `rows`, or its raw `text` when it is unreadable."""
    path = work / "confirm.json"
    if text is None:
        path.write_text(json.dumps({"schema": CONFIRMATIONS, "rows": rows}) + "\n", encoding="utf-8")
    else:
        path.write_text(text, encoding="utf-8")
    return path


def block_of(text):
    """The Confirmations block of a report, up to the blank line that ends it, or None when it has none."""
    start = text.find("## Confirmations")
    if start < 0:
        return None
    end = text.find("\n\n", start)
    return text[start:] if end < 0 else text[start:end]


def test_a_manifest_that_is_not_an_object_does_not_hide_the_work_dir_of_another_target(run, tmp_path, repo_copy):
    """pablo-code-review prepare: a manifest that is not an object does not hide the work dir of another target"""
    repo = repo_copy("cli-widget")
    out = tmp_path / "cli-out"
    work = out / "cli-widget-main..feature-r1.work"
    work.mkdir(parents=True)
    (work / "manifest.json").write_text("[]\n", encoding="utf-8")
    result = code_review(run, "prepare", "main..feature", "--out-dir", out, cwd=repo)

    assert result.code == 2, str(result)
    assert output(result) == f"code-review: {work} holds the work of another target", str(result)


def test_a_confirm_file_lists_the_findings_a_delta_round_confirms(run, tmp_path, repo_copy):
    """pablo-code-review prepare: a confirm file lists the findings a delta round confirms"""
    repo = repo_copy("confirm-repo")
    out = tmp_path / "confirm-out"
    work = out / "confirm-repo-main..feature-r1.work"
    valid = tmp_path / "confirm-r2.json"
    valid.write_text(json.dumps({"schema": CONFIRMS, "findings": [DELTA]}) + "\n", encoding="utf-8")
    accepted = code_review(
        run, "prepare", "main..feature", "--out-dir", out, "--confirm", valid, cwd=repo
    )

    assert accepted.code == 0, str(accepted)
    assert (work / "confirms.json").read_bytes() == valid.read_bytes(), f"confirms {accepted}"

    variants = {
        "malformed": ({"schema": CONFIRMS, "findings": [{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2"}]}, 'findings[0]: missing key "title"'),
        "repeated": ({"schema": CONFIRMS, "findings": [DELTA, DELTA]}, "findings: duplicate id r1:M1"),
        "severity": (
            {"schema": CONFIRMS, "findings": [{**DELTA, "severity": "CRITICAL"}]},
            "findings[0].severity: must be one of BLOCK, HIGH, MEDIUM, LOW, NIT, GAP, QUESTION, FYI",
        ),
        "list": ([], "must be a JSON object"),
        "schema": ({"schema": "pablo-code-review/confirms/v2", "findings": [DELTA]}, f'schema: must be "{CONFIRMS}"'),
        "absent": ({"schema": CONFIRMS}, 'missing key "findings"'),
        "extra": ({"schema": CONFIRMS, "findings": [DELTA], "extra": 1}, 'unknown key "extra"'),
        "not-list": ({"schema": CONFIRMS, "findings": {}}, "findings: must be a list"),
        "row-string": ({"schema": CONFIRMS, "findings": ["M1"]}, "findings[0]: must be an object"),
        "round-true": ({"schema": CONFIRMS, "findings": [{**DELTA, "round": True}]}, "findings[0].round: must be a positive integer"),
        "round-zero": ({"schema": CONFIRMS, "findings": [{**DELTA, "round": 0}]}, "findings[0].round: must be a positive integer"),
        "empty-id": ({"schema": CONFIRMS, "findings": [{**DELTA, "id": ""}]}, "findings[0].id: must be a non-empty string"),
        "empty-location": (
            {"schema": CONFIRMS, "findings": [{**DELTA, "location": "   "}]},
            "findings[0].location: must be a non-empty string",
        ),
        "empty-title": ({"schema": CONFIRMS, "findings": [{**DELTA, "title": "  "}]}, "findings[0].title: must be a non-empty string"),
        "row-extra": ({"schema": CONFIRMS, "findings": [{**DELTA, "extra": 1}]}, 'findings[0]: unknown key "extra"'),
    }
    for name, (doc, want_line) in variants.items():
        path = tmp_path / f"confirm-{name}.json"
        path.write_text(json.dumps(doc) + "\n", encoding="utf-8")
        refused = code_review(
            run, "prepare", "main..feature", "--out-dir", tmp_path / f"confirm-out-{name}", "--confirm", path, cwd=repo
        )

        assert refused.code == 2, f"{name}: {refused}"
        assert output(refused) == f"code-review: {path}: {want_line}", f"{name}: {refused}"
        assert not (tmp_path / f"confirm-out-{name}").exists(), f"{name}: {refused}"

    unreadable = tmp_path / "confirm-unreadable.json"
    unreadable.write_text("{not json\n", encoding="utf-8")
    refused = code_review(
        run, "prepare", "main..feature", "--out-dir", tmp_path / "confirm-out-unreadable", "--confirm", unreadable, cwd=repo
    )

    assert refused.code == 2, str(refused)
    assert output(refused).startswith(f"code-review: cannot read {unreadable}: "), str(refused)
    assert not (tmp_path / "confirm-out-unreadable").exists(), str(refused)


def test_confirm_json_must_answer_every_finding_it_was_asked_about(run, tmp_path):
    """pablo-code-review finalize: confirm.json must answer every finding it was asked about"""
    work = collected(run, tmp_path, "fin-confirm-ok")
    asked(work, [DELTA, OPEN])
    answering(work, rows=ANSWERS)
    covering = code_review(run, "finalize", work)

    assert covering.code == 0, str(covering)
    assert document(work / "items.json")["confirmations"] == WANT_ROWS, str(covering)

    unanswerable = {
        "missing-row": (
            [{"round": 1, "id": "M1", "status": "resolved", "reason": None}],
            "rows: missing id r1:L1",
        ),
        "unknown-id": (
            [
                {"round": 1, "id": "M1", "status": "resolved", "reason": None},
                {"round": 1, "id": "L1", "status": "resolved", "reason": None},
                {"round": 1, "id": "H9", "status": "resolved", "reason": None},
            ],
            "rows: unknown id r1:H9",
        ),
        "bad-status": (
            [
                {"round": 1, "id": "M1", "status": "pending", "reason": None},
                {"round": 1, "id": "L1", "status": "resolved", "reason": None},
            ],
            "rows[0].status: must be resolved or open",
        ),
    }
    for name, (rows, want_line) in unanswerable.items():
        other = collected(run, tmp_path, f"fin-confirm-{name}")
        asked(other, [DELTA, OPEN])
        path = answering(other, rows=rows)
        refused = code_review(run, "finalize", other)

        assert refused.code == 1, f"{name}: {refused}"
        assert output(refused) == f"code-review: {path}: {want_line}", f"{name}: {refused}"
        assert not (other / "items.json").exists(), f"{name}: {refused}"

    solved = {"round": 1, "id": "M1", "status": "resolved", "reason": None}
    broken = {
        "not-object": ("[]", "must be a JSON object"),
        "wrong-schema": (
            json.dumps({"schema": "pablo-code-review/confirmations/v2", "rows": [solved]}),
            f'schema: must be "{CONFIRMATIONS}"',
        ),
        "rows-not-list": (json.dumps({"schema": CONFIRMATIONS, "rows": {}}), "rows: must be a list"),
        "row-not-object": (
            json.dumps({"schema": CONFIRMATIONS, "rows": ["M1"]}),
            "rows: missing id r1:M1\nrows[0]: must be an object",
        ),
        "row-extra": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [{**solved, "extra": 1}]}),
            'rows: missing id r1:M1\nrows[0]: unknown key "extra"',
        ),
        "row-missing": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [{"round": 1, "id": "M1", "status": "resolved"}]}),
            'rows: missing id r1:M1\nrows[0]: missing key "reason"',
        ),
        "duplicate": (
            json.dumps(
                {"schema": CONFIRMATIONS, "rows": [solved, {**solved, "status": "open"}]}
            ),
            "rows: duplicate id r1:M1",
        ),
        "round-true": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [{**solved, "round": True}]}),
            "rows: missing id r1:M1\nrows[0].round: must be a positive integer",
        ),
        "round-zero": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [{**solved, "round": 0}]}),
            "rows: missing id r1:M1\nrows[0].round: must be a positive integer",
        ),
        "empty-id": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [{**solved, "id": ""}]}),
            "rows: missing id r1:M1\nrows[0].id: must be a non-empty string",
        ),
        "reason-blank": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [{**solved, "reason": "   "}]}),
            "rows[0].reason: must be null or a single non-empty line",
        ),
        "reason-multiline": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [{**solved, "reason": "a\nb"}]}),
            "rows[0].reason: must be null or a single non-empty line",
        ),
        "doc-missing": (json.dumps({"schema": CONFIRMATIONS}), 'missing key "rows"'),
        "doc-extra": (
            json.dumps({"schema": CONFIRMATIONS, "rows": [solved], "extra": 1}),
            'unknown key "extra"',
        ),
    }
    for name, (text, suffix) in broken.items():
        other = collected(run, tmp_path, f"fin-confirm-{name}")
        asked(other, [DELTA])
        path = answering(other, text=text + "\n")
        refused = code_review(run, "finalize", other)
        want = "\n".join(f"code-review: {path}: {line}" for line in suffix.splitlines())

        assert refused.code == 1, f"{name}: {refused}"
        assert output(refused) == want, f"{name}: {refused}"
        assert not (other / "items.json").exists(), f"{name}: {refused}"

    absent = collected(run, tmp_path, "fin-confirm-absent")
    asked(absent, [DELTA])
    refused = code_review(run, "finalize", absent)

    assert refused.code == 1, str(refused)
    assert output(refused) == (
        f"code-review: {absent / 'confirm.json'}: "
        "confirm.json is required for the findings the round was asked to confirm"
    ), str(refused)
    assert not (absent / "items.json").exists(), str(refused)

    path = answering(absent, text="{not json\n")
    refused = code_review(run, "finalize", absent)

    assert refused.code == 2, str(refused)
    assert output(refused).startswith(f"code-review: cannot read {path}: "), str(refused)
    assert not (absent / "items.json").exists(), str(refused)


def test_the_round_reports_the_confirmations_it_was_asked_about(run, tmp_path):
    """pablo-code-review findings: the round reports the confirmations it was asked about"""
    work = collected(run, tmp_path, "fin-find-confirms")
    asked(work, [DELTA, OPEN])
    answering(work, rows=ANSWERS)
    finalized = code_review(run, "finalize", work)
    assert finalized.code == 0, str(finalized)
    result = code_review(run, "findings", work)
    found = re.search(r"^code-review: findings (.*); verdict: .*$", output(result), re.MULTILINE)
    report = found[1] if found else ""
    got = block_of(Path(report).read_text(encoding="utf-8")) if report else None

    assert result.code == 0, str(result)
    assert report and report.endswith("-findings.md"), str(result)
    assert got == WANT_BLOCK, f"block {got!r}, want {WANT_BLOCK!r}\n{result}"

    quiet = collected(run, tmp_path, "fin-find-quiet")
    assert code_review(run, "finalize", quiet).code == 0
    silent = code_review(run, "findings", quiet)
    done = re.search(r"^code-review: findings (.*); verdict: .*$", output(silent), re.MULTILINE)
    other = done[1] if done else ""
    text = Path(other).read_text(encoding="utf-8") if other else ""

    assert silent.code == 0, str(silent)
    assert other and other.endswith("-findings.md"), str(silent)
    assert "## Confirmations" not in text, f"the silent round reports confirmations\n{silent}"
