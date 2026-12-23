"""Cases for the rounds of `prepare` and `render` of skills/coding/pablo-code-review/scripts/code_review.py."""

import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys

import pytest

from code_review.helpers import (
    AGENTS,
    CODE_REVIEW,
    FIXTURES,
    add_history,
    code_review,
    commit,
    document,
    git,
    output,
)

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
WORK = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
ROUNDS = FIXTURES / "rounds"
TEMPLATE = ROUNDS / "r1-template.md"
ROUND2 = ROUNDS / "acme-widget-pr12-r2.work"
SLUG = "widget-main..feature"
R1_IDS = "r1:B1,r1:H1,r1:H2,r1:L1,r1:L2,r1:N1,r1:G1,r1:G2,r1:Q1,r1:Q2,r1:Q3,r1:Q4"


def split_round(path):
    """Move the item list of a hand-written report into the machinery file beside it, as render writes it."""
    lines = path.read_text(encoding="utf-8").split("\n")
    end = lines.index("---", 1)
    items, prior, kept = None, None, []
    for line in lines[1:end]:
        key, _, value = line.partition(": ")
        if key == "items":
            items = json.loads(value)
        else:
            if key == "prior":
                prior = json.loads(value)
            kept.append(line)
    round_number = next(json.loads(line.partition(": ")[2]) for line in kept if line.startswith("round: "))
    doc = {"schema": "pablo-code-review/round/v1", "round": round_number, "items": items, "prior": prior}
    path.write_text("\n".join(["---"] + kept + lines[end:]), encoding="utf-8")
    path.with_suffix(".items.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def rr_report(out_dir, head, round=1, target="main..feature"):
    """The round-1 template as the report of that round and target, with that head, split into its machinery file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / f"widget-{target}-r{round}.md"
    text = TEMPLATE.read_text(encoding="utf-8").replace("@HEAD@", head)
    text = re.sub(r"^round: 1$", f"round: {round}", text, flags=re.MULTILINE)
    report.write_text(text, encoding="utf-8")
    split_round(report)
    return report


def front_matter(report):
    """The front matter of a report, each value decoded."""
    lines = report.read_text(encoding="utf-8").split("\n")
    doc = {}
    for line in lines[1 : lines.index("---", 1)]:
        key, _, value = line.partition(": ")
        doc[key] = json.loads(value)
    return doc


def prepare(run, repo, out_dir, target="main..feature"):
    """Run prepare of `target` in `repo` under `out_dir` and return its result."""
    return code_review(run, "prepare", target, "--out-dir", out_dir, cwd=repo)


def tree_listing(root):
    """Every path under `root` relative to it, sorted."""
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def tree_stamps(root):
    """Every path under `root` with its size and its modification time in nanoseconds, sorted."""
    rows = []
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(base, name)
            stat = os.stat(path)
            rows.append(f"{os.path.relpath(path, root)}|{stat.st_size}|{stat.st_mtime_ns}")
    return "\n".join(sorted(rows))


def round_sums(work):
    """The digests of the files a continuation must leave as they are."""
    names = ("items.json", "code-reviewer.md", "code-qa.md", "tests-reviewer.md")
    return {name: hashlib.sha256((work / name).read_bytes()).hexdigest() for name in names}


def pipeline_copy(run, tmp_path, name):
    """A collected and finalized copy of the pipeline work dir under `tmp_path/name/w`."""
    work = tmp_path / name / "w"
    work.mkdir(parents=True)
    shutil.copyfile(WORK / "manifest.json", work / "manifest.json")
    shutil.copyfile(WORK / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (WORK / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    shutil.copyfile(MERGE, work / "merge.json")
    collected = code_review(run, "collect", work)
    assert collected.code == 0, str(collected)
    add_history(work)
    result = code_review(run, "finalize", work)
    assert result.code == 0, str(result)
    return work


def finalized_base(run, tmp_path, name="base"):
    """The finalized pipeline work dir with the interpretation and comments fixtures beside its items."""
    work = pipeline_copy(run, tmp_path, name)
    shutil.copyfile(WORK / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(WORK / "comments.json", work / "comments.json")
    return work


def rendered_golden(run, tmp_path):
    """The rendered pipeline fixture: its work dir's parent holds the report and its machinery file."""
    work = finalized_base(run, tmp_path, "golden")
    result = code_review(run, "render", work)
    assert result.code == 0, str(result)
    return work.parent


def r2_render(run, tmp_path, name, edit):
    """Render round 2 from a copy of the finalized pipeline work dir with the round-2 fixtures, after `edit` rewrites the interpretation."""
    case = tmp_path / f"render-{name}"
    work = case / "acme-widget-pr12-r2.work"
    shutil.copytree(finalized_base(run, tmp_path, f"r2-base-{name}"), work)
    shutil.copyfile(ROUND2 / "manifest.json", work / "manifest.json")
    path = work / "interpretation.json"
    doc = document(ROUND2 / "interpretation.json")
    edit(doc)
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    result = code_review(run, "render", work)
    return result, case / "acme-widget-pr12-r2.md"


def chain(run, repo, tmp_path, name):
    """Round 2 opened and rendered over a round-1 report whose head is behind the feature head."""
    out = tmp_path / name
    base = git(repo, "rev-parse", "main").strip()
    rr_report(out, base)
    opened = prepare(run, repo, out)
    work = out / f"{SLUG}-r2.work"
    base_work = finalized_base(run, tmp_path, f"{name}-base")
    shutil.copyfile(base_work / "items.json", work / "items.json")
    shutil.copyfile(base_work / "comments.json", work / "comments.json")
    shutil.copyfile(ROUND2 / "interpretation.json", work / "interpretation.json")
    rendered = code_review(run, "render", work)
    return out, work, opened, rendered


def advanced_repo(repo_copy):
    """A copy of the session repository with one more commit on its feature branch."""
    repo = repo_copy()
    (repo / "src" / "a.ts").write_text("export const a = 3;\n", encoding="utf-8")
    commit(repo, "again")
    return repo


def continued_work(run, repo, tmp_path, name):
    """A round-1 work dir of the feature head that reached finalize, with the three reports beside its items."""
    out = tmp_path / name
    opened = prepare(run, repo, out)
    assert opened.code == 0, str(opened)
    work = out / f"{SLUG}-r1.work"
    base_work = finalized_base(run, tmp_path, f"{name}-base")
    shutil.copyfile(base_work / "items.json", work / "items.json")
    for agent in AGENTS:
        shutil.copyfile(WORK / f"{agent}.md", work / f"{agent}.md")
    return out, work


REFUSED = [
    ("no-front", "a previous report with no front matter is refused"),
    ("bad-value", "a previous report with a malformed front matter value is refused"),
]


def ids_of(cases):
    """The case ids, each the label the bash runner printed for that case."""
    return [f"pablo-code-review rounds: {case[1]}" for case in cases]


@pytest.mark.parametrize("name,label", REFUSED, ids=ids_of(REFUSED))
def test_a_previous_report_that_cannot_be_read_is_refused_and_writes_nothing(run, tmp_path, repo_copy, name, label):
    """pablo-code-review rounds: a previous report that cannot be read is refused and writes nothing"""
    repo = repo_copy()
    head = git(repo, "rev-parse", "feature").strip()
    out = tmp_path / name
    out.mkdir()
    report = out / f"{SLUG}-r1.md"
    if name == "no-front":
        report.write_text("not a report\n", encoding="utf-8")
    else:
        rr_report(out, head)
        text = report.read_text(encoding="utf-8")
        report.write_text(re.sub(r"^head_sha: .*$", "head_sha: not json", text, flags=re.MULTILINE), encoding="utf-8")
    before = tree_listing(out)
    result = prepare(run, repo, out)

    assert result.code == 2, str(result)
    assert result.out == "", str(result)
    assert f"code-review: {report}: " in result.err, str(result)
    assert tree_listing(out) == before, f"out dir holds {tree_listing(out)}, wrote before {before}"


def test_the_round_template_reads_in_the_new_header_form_and_the_next_round_still_finds_its_prior_round(
    run, tmp_path, cr_scripts
):
    """pablo-code-review rounds: the round template reads in the new header form and the next round still finds its prior round"""
    spec = importlib.util.spec_from_file_location("code_review_script", CODE_REVIEW)
    script = importlib.util.module_from_spec(spec)
    sys.modules["code_review_script"] = script
    spec.loader.exec_module(script)
    golden = rendered_golden(run, tmp_path)
    found = script.previous_round(golden, "acme-widget-pr12")
    report = golden / "acme-widget-pr12-r1.md"
    template_body = TEMPLATE.read_text(encoding="utf-8").split("\n---\n", 1)[1].lstrip()

    assert found is not None, f"prior round unreadable in {sorted(path.name for path in golden.iterdir())}"
    number, front, round_doc = found
    assert number == 1, f"round {number}"
    assert front["head_sha"].startswith("0123456"), f"head_sha {front['head_sha']!r}"
    assert len(round_doc["items"]) == 12, f"items {len(round_doc['items'])}"
    body = report.read_text(encoding="utf-8").split("\n---\n", 1)[1].lstrip()
    assert body.startswith("# Verdict: "), f"report body starts {body[:80]!r}"
    assert template_body.startswith("# Verdict: "), f"template body starts {template_body[:80]!r}"


def test_an_unchanged_head_prints_the_no_change_line_and_writes_nothing(run, tmp_path, repo_copy):
    """pablo-code-review rounds: an unchanged head prints the no-change line and writes nothing"""
    repo = repo_copy()
    head = git(repo, "rev-parse", "feature").strip()
    out = tmp_path / "same"
    rr_report(out, head)
    before = tree_listing(out)
    result = prepare(run, repo, out)
    after = tree_listing(out)
    lines = result.out.splitlines()

    assert result.code == 3, str(result)
    assert lines[0] == f"No changes since round r1 (head {head[:7]}).", str(result)
    assert lines[1] == "", str(result)
    assert after == before, f"out dir holds {after}, held {before}"


def test_the_no_change_table_lists_the_rounds_items_as_open(run, tmp_path, repo_copy):
    """pablo-code-review rounds: the no-change table lists the round's items as open"""
    repo = repo_copy()
    head = git(repo, "rev-parse", "feature").strip()
    out = tmp_path / "same"
    rr_report(out, head)
    result = prepare(run, repo, out)
    lines = result.out.splitlines()
    opened = [line for line in lines if line.endswith("| open |")]

    assert result.code == 3, str(result)
    assert lines[2:4] == ["| Prior item | Title | Status |", "|---|---|---|"], f"header {lines[2:4]}, {result}"
    assert "| r1:H2 | The catch block returns an empty total | open |" in lines, str(result)
    assert "| r1:L1 | Branch a \\| b can be one lookup | open |" in lines, str(result)
    assert len(opened) == 12, f"open rows {len(opened)}, {result}"


def test_a_moved_head_opens_round_2_with_the_prior_items_of_round_1(run, tmp_path, repo_copy):
    """pablo-code-review rounds: a moved head opens round 2 with the prior items of round 1"""
    repo = repo_copy()
    base = git(repo, "rev-parse", "main").strip()
    out = tmp_path / "moved"
    rr_report(out, base)
    result = prepare(run, repo, out)

    assert result.code == 0, str(result)
    work = out / f"{SLUG}-r2.work"
    doc = document(work / "manifest.json")
    ids = ",".join(row["id"] for row in doc["prior"])
    assert doc["round"] == 2, f"round {doc['round']}, stderr {result.err!r}"
    assert ids == R1_IDS, f"prior ids {ids!r}"
    assert doc["prior"][0] == {
        "id": "r1:B1",
        "location": "src/pay.ts:30-32",
        "severity": "BLOCK",
        "title": "a retry after a gateway timeout charges the card twice",
    }, f"prior[0] {doc['prior'][0]!r}"
    assert output(result) == f"code-review: prepared r2; work: {work}", str(result)
    assert (out / f"{SLUG}-r1.md").is_file(), f"out dir holds {sorted(path.name for path in out.iterdir())}"


def test_a_rebased_or_unrelated_head_reviews_the_full_diff_and_carries_the_prior_items(run, tmp_path, repo_copy):
    """pablo-code-review rounds: a rebased or unrelated head reviews the full diff and carries the prior items"""
    repo = repo_copy()
    head = git(repo, "rev-parse", "feature").strip()
    amended = git(repo, "commit-tree", "feature^{tree}", "-p", "main", "-m", "amended").strip()
    git(repo, "branch", "amended", amended)

    rebased = tmp_path / "amended"
    rr_report(rebased, head, 1, "main..amended")
    rebased_result = prepare(run, repo, rebased, "main..amended")
    rebased_work = rebased / "widget-main..amended-r2.work"
    rebased_doc = document(rebased_work / "manifest.json")
    rebased_ids = ",".join(row["id"] for row in rebased_doc["prior"])

    unrelated = tmp_path / "unrelated"
    rr_report(unrelated, "1" * 40)
    unrelated_result = prepare(run, repo, unrelated)
    unrelated_work = unrelated / f"{SLUG}-r2.work"
    unrelated_doc = document(unrelated_work / "manifest.json")
    unrelated_ids = ",".join(row["id"] for row in unrelated_doc["prior"])

    assert rebased_result.code == 0, str(rebased_result)
    assert rebased_doc["head_sha"] == amended, f"head_sha {rebased_doc['head_sha']!r}, want {amended!r}"
    assert rebased_ids == R1_IDS, f"rebased prior ids {rebased_ids!r}"
    assert (rebased_work / "diff.patch").stat().st_size > 0, f"rebased diff empty, {rebased_result}"
    assert unrelated_result.code == 0, str(unrelated_result)
    assert unrelated_ids == R1_IDS, f"unrelated prior ids {unrelated_ids!r}"
    assert (unrelated_work / "diff.patch").stat().st_size > 0, f"unrelated diff empty, {unrelated_result}"


def test_the_latest_round_is_the_highest_numbered_report_and_never_a_work_dir(run, tmp_path, repo_copy):
    """pablo-code-review rounds: the latest round is the highest-numbered report and never a work dir"""
    repo = repo_copy()
    head = git(repo, "rev-parse", "feature").strip()
    base = git(repo, "rev-parse", "main").strip()
    out = tmp_path / "latest"
    rr_report(out, head, 2)
    rr_report(out, base, 10)
    (out / f"{SLUG}-r12.work").mkdir()
    result = prepare(run, repo, out)

    assert result.code == 0, str(result)
    work = out / f"{SLUG}-r11.work"
    assert output(result) == f"code-review: prepared r11; work: {work}", str(result)
    ids = ",".join(row["id"] for row in document(work / "manifest.json")["prior"])
    assert ids == R1_IDS.replace("r1:", "r10:"), f"prior ids {ids!r}"


def test_a_prior_item_without_a_status_is_rejected(run, tmp_path):
    """pablo-code-review rounds: a prior item without a status is rejected"""

    def edit(doc):
        doc["prior"] = [row for row in doc["prior"] if row["id"] != "r1:H1"]

    result, report = r2_render(run, tmp_path, "missing", edit)

    assert result.code == 1, str(result)
    assert result.err.strip() == "code-review: interpretation.json: prior: missing id r1:H1", str(result)
    assert not report.exists(), f"report written at {report}, {result}"


def test_the_round_2_report_carries_the_status_table_and_the_front_matter_head_sha(run, tmp_path):
    """pablo-code-review rounds: the round-2 report carries the status table and the front matter head_sha"""
    result, report = r2_render(run, tmp_path, "statuses", lambda doc: None)

    assert result.code == 0, str(result)
    head = document(ROUND2 / "manifest.json")["head_sha"]
    lines = report.read_text(encoding="utf-8").splitlines()
    front = front_matter(report)
    resolved = "| r1:H2 | The catch block returns an empty total | resolved: the catch block rethrows now |"
    open_now = "| r1:B1 | a retry after a gateway timeout charges the card twice | open (now B1) |"
    outdated = (
        "| r1:L2 | the retry count is read from a mutable module variable "
        "| outdated: the retry code moved to another file |"
    )
    assert resolved in lines, f"status rows {[line for line in lines if line.startswith('| r1:')]}"
    assert open_now in lines, f"status rows {[line for line in lines if line.startswith('| r1:')]}"
    assert outdated in lines, f"status rows {[line for line in lines if line.startswith('| r1:')]}"
    assert front["head_sha"] == head, f"head_sha {front['head_sha']!r}, want {head!r}"
    assert front["prior"][2] == {
        "current_id": None,
        "id": "r1:H2",
        "reason": "the catch block rethrows now",
        "status": "resolved",
        "title": "The catch block returns an empty total",
    }, f"prior[2] {front['prior'][2]!r}"
    assert len(front["prior"]) == 12, f"prior rows {len(front['prior'])}"


def test_after_round_2_the_same_head_continues_in_the_round_2_work_dir_writing_nothing(run, tmp_path, repo_copy):
    """pablo-code-review rounds: after round 2 the same head continues in the round-2 work dir, writing nothing"""
    repo = repo_copy()
    out, work, opened, rendered = chain(run, repo, tmp_path, "chain")
    before = tree_stamps(out)
    result = prepare(run, repo, out)
    after = tree_stamps(out)

    assert opened.code == 0, str(opened)
    assert rendered.code == 0, str(rendered)
    assert result.code == 0, str(result)
    assert output(result) == f"code-review: continue r2; work: {work}", str(result)
    assert result.err == "", str(result)
    assert after == before, f"tree before {before!r} after {after!r}"


def test_the_no_change_table_lists_its_items_then_its_prior_rows_with_their_status(run, tmp_path, repo_copy):
    """pablo-code-review rounds: the no-change table lists its items then its prior rows with their status"""
    repo = repo_copy()
    out, work, opened, rendered = chain(run, repo, tmp_path, "chain")
    later = tmp_path / "chain-nocont"
    shutil.copytree(out, later)
    shutil.rmtree(later / f"{SLUG}-r2.work")
    result = prepare(run, repo, later)

    assert result.code == 3, str(result)
    lines = result.out.splitlines()
    head = git(repo, "rev-parse", "feature").strip()
    rows = [line for line in lines if line.startswith("| r1:") or line.startswith("| r2:")]
    assert lines[0] == f"No changes since round r2 (head {head[:7]}).", str(result)
    assert lines[4] == "| r2:B1 | a retry after a gateway timeout charges the card twice | open |", f"row 5 {lines[4:5]}"
    assert lines[15] == (
        "| r2:Q4 | Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner | open |"
    ), f"row 16 {lines[15:16]}"
    assert lines[16] == "| r1:B1 | a retry after a gateway timeout charges the card twice | open (now B1) |", (
        f"row 17 {lines[16:17]}"
    )
    assert lines[17] == (
        "| r1:H1 | the rounding boundary has no test and the scale is hard-coded "
        "| resolved: a test now pins the rounding boundary |"
    ), f"row 18 {lines[17:18]}"
    assert lines[18] == "| r1:H2 | The catch block returns an empty total | resolved: the catch block rethrows now |", (
        f"row 19 {lines[18:19]}"
    )
    assert len(rows) == 24, f"rows {len(rows)}: {rows}"


def test_round_3_holds_the_items_of_round_2_and_the_rows_of_round_1_still_open(run, tmp_path, repo_copy):
    """pablo-code-review rounds: round 3 holds the items of round 2 and the rows of round 1 still open"""
    repo = repo_copy()
    out, work, opened, rendered = chain(run, repo, tmp_path, "chain")
    (repo / "src" / "a.ts").write_text("export const a = 3;\n", encoding="utf-8")
    commit(repo, "again")
    result = prepare(run, repo, out)

    assert opened.code == 0, str(opened)
    assert rendered.code == 0, str(rendered)
    assert result.code == 0, str(result)
    doc = document(out / f"{SLUG}-r3.work" / "manifest.json")
    ids = ",".join(row["id"] for row in doc["prior"])
    want = R1_IDS.replace("r1:", "r2:") + ",r1:L1"
    assert doc["round"] == 3, f"round {doc['round']}, stderr {result.err!r}"
    assert ids == want, f"prior ids {ids!r}, want {want!r}"
    assert doc["prior"][-1]["title"] == "Branch a | b can be one lookup", f"last prior {doc['prior'][-1]!r}"


def test_an_unchanged_head_with_a_finalized_round_continues_in_that_work_dir_writing_nothing(run, tmp_path, repo_copy):
    """pablo-code-review rounds: an unchanged head with a finalized round continues in that work dir, writing nothing"""
    repo = advanced_repo(repo_copy)
    later = git(repo, "rev-parse", "feature").strip()
    out, work = continued_work(run, repo, tmp_path, "continue-report")
    rr_report(out, later)
    before = tree_stamps(out)
    sums = round_sums(work)
    result = prepare(run, repo, out)

    assert result.code == 0, str(result)
    assert output(result) == f"code-review: continue r1; work: {work}", str(result)
    assert result.err == "", str(result)
    assert tree_stamps(out) == before, f"tree before {before!r} after {tree_stamps(out)!r}"
    assert round_sums(work) == sums, f"sums before {sums} after {round_sums(work)}"


def test_an_interrupted_round_continues_in_its_work_dir_instead_of_being_recreated(run, tmp_path, repo_copy):
    """pablo-code-review rounds: an interrupted round continues in its work dir instead of being recreated"""
    repo = advanced_repo(repo_copy)
    _, cont_work = continued_work(run, repo, tmp_path, "cont")
    out = tmp_path / "continue-interrupted"
    out.mkdir()
    work = out / cont_work.name
    shutil.copytree(cont_work, work)
    sums = round_sums(work)
    result = prepare(run, repo, out)

    assert result.code == 0, str(result)
    assert output(result) == f"code-review: continue r1; work: {work}", str(result)
    assert result.err == "", str(result)
    assert round_sums(work) == sums, f"sums before {sums} after {round_sums(work)}"
    assert sorted(path.name for path in out.iterdir()) == [work.name], (
        f"out dir holds {sorted(path.name for path in out.iterdir())}"
    )


def test_continuing_twice_produces_the_same_report(run, tmp_path, repo_copy):
    """pablo-code-review rounds: continuing twice produces the same report"""
    repo = advanced_repo(repo_copy)
    _, cont_work = continued_work(run, repo, tmp_path, "cont")
    out = tmp_path / "continue-twice"
    out.mkdir()
    work = out / cont_work.name
    shutil.copytree(cont_work, work)
    shutil.copyfile(WORK / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(WORK / "comments.json", work / "comments.json")
    report = out / f"{SLUG}-r1.md"
    first = prepare(run, repo, out)
    first_render = code_review(run, "render", work)
    first_bytes = report.read_bytes() if report.exists() else b""
    second = prepare(run, repo, out)
    second_render = code_review(run, "render", work)

    assert first.code == 0, str(first)
    assert second.code == 0, str(second)
    assert output(first) == f"code-review: continue r1; work: {work}", str(first)
    assert output(second) == f"code-review: continue r1; work: {work}", str(second)
    assert first_render.code == 0, str(first_render)
    assert second_render.code == 0, str(second_render)
    assert first_bytes and report.read_bytes() == first_bytes, (
        f"report differs, first render {first_render}\nsecond render {second_render}"
    )
