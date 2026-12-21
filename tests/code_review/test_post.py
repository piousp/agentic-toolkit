"""Cases for the review a selection turns into and the posting through the fake gh in skills/coding/pablo-code-review/scripts/code_review.py."""

import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from code_review.helpers import AGENTS, CODE_REVIEW, FIXTURES, SCRIPTS, add_history, code_review, document
from support.cli import run_script
from support.paths import ROOT

PIPELINE = FIXTURES / "pipeline"
PIPE = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
REVIEW_ARGS = [
    "api",
    "--hostname",
    "git.example.test",
    "--method",
    "POST",
    "repos/acme/widget/pulls/12/reviews",
    "--input",
    "-",
]
URL = "https://git.example.test/acme/widget/pull/12#pullrequestreview-5101"
PLACED_B1 = {"id": "B1", "location": "src/pay.ts:30-32"}
PLACED_G2 = {"id": "G2", "location": "general"}
PAY = "diff --git a/src/pay.ts b/src/pay.ts\n--- a/src/pay.ts\n+++ b/src/pay.ts\n"
OFF_B1 = ["selection: comments[0].start: B1 is not on a changed line of src/pay.ts"]
REFUSED_REVIEW = "gh: Can not approve your own pull request (HTTP 422)"


def runner_for(tmp):
    """A runner bound to the repository root and the temp dir `tmp`."""

    def runner(argv, *, cwd=None, env=None, timeout=120):
        return run_script(argv, cwd=ROOT if cwd is None else cwd, env=env, tmp=tmp, timeout=timeout)

    return runner


def work_at(directory):
    """A copy of the pipeline work dir at `directory/work` whose reports name its own diff."""
    work = directory / "work"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PIPE / "manifest.json", work / "manifest.json")
    shutil.copyfile(PIPE / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (PIPE / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    return work


def collected(run, work):
    """The work dir `work` collected and then carrying the pipeline merge file."""
    done = code_review(run, "collect", work)
    assert done.code == 0, str(done)
    add_history(work)
    shutil.copyfile(MERGE, work / "merge.json")
    return work


def judged(run, work):
    """The work dir `work` finalized, carrying the interpretation and the comments of the pipeline."""
    done = code_review(run, "finalize", work)
    assert done.code == 0, str(done)
    shutil.copyfile(PIPE / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", work / "comments.json")
    return work


def renderer():
    """The render module of the skill, on sys.path for the cases that call its functions."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return review_render


def script_module():
    """The code_review.py module of the skill, loaded by path: tests/code_review shadows its name."""
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("code_review_script", CODE_REVIEW)
    module = importlib.util.module_from_spec(spec)
    sys.modules["code_review_script"] = module
    spec.loader.exec_module(module)
    return module


def comment(**fields):
    """One selection comment of the cases, with every field the contract asks for."""
    return {
        "id": "X",
        "severity": "LOW",
        "draft": "Why?",
        "edited": False,
        "path": None,
        "start": None,
        "end": None,
        **fields,
    }


def hunk(start, count):
    """One hunk header of src/pay.ts changing `count` lines from `start` on."""
    return f"@@ -1,2 +{start},{count} @@\n"


@pytest.fixture(scope="session")
def round_dir(tmp_path_factory):
    """The pipeline round collected, finalized and carrying its interpretation and comments."""
    root = tmp_path_factory.mktemp("post")
    run = runner_for(root)
    return judged(run, collected(run, work_at(root / "post-base")))


class Poster:
    """The round the cases post from, a recorder gh first on PATH and the two logs it fills."""

    def __init__(self, work, spool, calls_log, input_log, flag, real_gh, monkeypatch):
        self.work = work
        self.spool = spool
        self.calls_log = calls_log
        self.input_log = input_log
        self.flag = flag
        self.real_gh = real_gh
        self.monkeypatch = monkeypatch
        self.recorder = spool / "gh"
        self.script = script_module()
        self.render = renderer()
        self.manifest = document(work / "manifest.json")
        self.items_doc = document(work / "items.json")
        self.interpretation = document(work / "interpretation.json")
        self.target = self.manifest["target"]
        self.head = self.manifest["head_sha"]
        self.payload = self.render.postit_payload(self.manifest, self.items_doc, self.interpretation)
        self.by_id = {entry["id"]: entry for entry in self.payload["comments"]}
        monkeypatch.setenv("PATH", f"{spool}{os.pathsep}{os.environ.get('PATH', '')}")
        monkeypatch.setenv("FAKE_GH_INPUT_LOG", str(input_log))
        self.passthrough()

    def install(self, script):
        """A gh first on PATH that logs the arguments of every call and then runs `script`."""
        self.recorder.write_text(
            '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "' + str(self.calls_log) + '"\n' + script,
            encoding="utf-8",
        )
        self.recorder.chmod(0o755)

    def passthrough(self):
        """A gh that only records the call and then answers as the fake gh does."""
        self.install('exec "' + str(self.real_gh) + '" "$@"\n')

    def reset(self):
        """An empty call log, an empty input log, no failure switch and the passthrough gh in place."""
        for name in (self.input_log, self.calls_log):
            Path(name).write_text("", encoding="utf-8")
        for key in ("FAKE_GH_FAIL", "FAKE_GH_FAIL_REVIEW"):
            self.monkeypatch.delenv(key, raising=False)
        if os.path.exists(self.flag):
            os.unlink(self.flag)
        self.passthrough()

    def calls(self):
        """The arguments of every gh call, one line each."""
        text = self.calls_log.read_text(encoding="utf-8")
        return [line for line in text.splitlines() if line]

    def sent(self):
        """The JSON bodies gh received on stdin, in order."""
        text = self.input_log.read_text(encoding="utf-8")
        return [json.loads(chunk) for chunk in text.split("\n---\n") if chunk.strip()]

    def body(self, ids, edit=None, **top):
        """The bytes a page would post for the comments of `ids`, each draft replaced by `typed` when it is null."""
        doc = {**self.payload, "comments": [json.loads(json.dumps(self.by_id[name])) for name in ids], **top}
        for entry in doc["comments"]:
            entry["draft"] = entry["draft"] or "typed"
            if edit:
                edit(entry)
        return json.dumps(doc).encode()

    def alt_work(self, name, hunks):
        """A copy of the round whose diff keeps every file but src/pay.ts, which `hunks` replaces."""
        dest = self.spool / name
        shutil.copytree(self.work, dest)
        diff = dest / self.manifest["diff"]
        diff.write_text(
            diff.read_text(encoding="utf-8").split("diff --git a/src/pay.ts")[0] + hunks, encoding="utf-8"
        )
        return dest

    def refused(self, path, ids, lines):
        """A selection the preflight refuses: 422 with exactly `lines`, and the detail of the case."""
        self.reset()
        status, answer = self.script.submit_selection(path, self.body(ids))
        detail = f"{status} {answer} {self.calls()}"
        return status == 422 and answer == {"status": "rejected", "problems": lines} and self.calls() == [], detail


@pytest.fixture
def poster(round_dir, tmp_path, monkeypatch, gh_bin):
    """A recorder gh first on PATH, its two logs and the flag the failing review reads."""
    spool = tmp_path / "spool"
    spool.mkdir()
    return Poster(
        work=round_dir,
        spool=spool,
        calls_log=tmp_path / "post-gh.log",
        input_log=tmp_path / "post-gh-input.log",
        flag=tmp_path / "post-gh-flag",
        real_gh=gh_bin / "gh",
        monkeypatch=monkeypatch,
    )


# The review of a selection: one inline comment per comment with a line, the others in the body under their heading.


def test_a_one_line_comment_is_an_inline_review_comment_with_path_line_side_right_and_its_body(poster):
    """pablo-code-review post: a one-line comment is an inline review comment with path, line, side RIGHT and its body, and no commit_id of its own"""
    one = poster.script.review_comment(comment(path="src/new-util.ts", start=2))

    assert one == {"path": "src/new-util.ts", "line": 2, "side": "RIGHT", "body": "Why?"}, f"{one}"
    assert "commit_id" not in one, f"{one}"


def test_a_range_comment_adds_start_line_and_start_side_and_ends_at_line(poster):
    """pablo-code-review post: a range comment adds start_line and start_side and ends at line"""
    rng = poster.script.review_comment(comment(path="src/pay.ts", start=30, end=32))

    assert rng == {
        "path": "src/pay.ts",
        "start_line": 30,
        "start_side": "RIGHT",
        "line": 32,
        "side": "RIGHT",
        "body": "Why?",
    }, f"{rng}"


def test_the_review_body_is_the_text_of_the_user_then_each_general_comment_under_its_heading(poster):
    """pablo-code-review post: the review body is the text of the user then each general comment under its id and severity heading, parts joined by a blank line, and blank text adds nothing"""
    general_text, question_text = poster.by_id["G2"]["draft"], poster.by_id["Q4"]["draft"]
    body = poster.script.review_body
    general = comment(id="G2", severity="GAP", draft=general_text)
    question = comment(id="Q4", severity="QUESTION", draft=question_text)

    assert body("", [general]) == "**G2 \u00b7 GAP**\n" + general_text, f"{body('', [general])!r}"
    assert body("Thanks.", [general, question]) == (
        "Thanks.\n\n**G2 \u00b7 GAP**\n" + general_text + "\n\n**Q4 \u00b7 QUESTION**\n" + question_text
    ), f"{body('Thanks.', [general, question])!r}"
    assert body("  ", []) == "", f"{body('  ', [])!r}"
    assert body("Thanks.", []) == "Thanks.", f"{body('Thanks.', [])!r}"


def test_the_placements_name_each_comment_by_id_and_location(poster):
    """pablo-code-review post: the placements name each comment by id and location, general for one with no line"""
    got = poster.script.placements([poster.by_id["B1"], poster.by_id["G2"]])

    assert got == [PLACED_B1, PLACED_G2], f"{got}"


def test_comment_request_is_gone(poster):
    """pablo-code-review post: comment_request is gone: a review is the only request"""
    assert not hasattr(poster.script, "comment_request"), "comment_request is still there"


def test_post_selection_is_gone(poster):
    """pablo-code-review post: post_selection is gone: a review is the only request"""
    assert not hasattr(poster.script, "post_selection"), "post_selection is still there"


def test_a_review_request_is_one_gh_api_post_with_the_json_on_stdin(poster):
    """pablo-code-review post: a review request is one gh api POST to pulls/<n>/reviews with the json on stdin: commit_id, event, the body with the general comment, and only the inline comments"""
    doc = json.loads(poster.body(["B1", "G2"]))
    args, request = poster.script.review_request(poster.target, poster.head, doc)
    want = {
        "commit_id": poster.head,
        "event": "COMMENT",
        "body": "**G2 \u00b7 GAP**\n" + poster.by_id["G2"]["draft"],
        "comments": [
            {
                "path": "src/pay.ts",
                "line": 32,
                "side": "RIGHT",
                "start_line": 30,
                "start_side": "RIGHT",
                "body": poster.by_id["B1"]["draft"],
            }
        ],
    }

    assert args == REVIEW_ARGS, f"{args} {request}"
    assert request == want, f"{args} {request}"


# The posting: one gh call, the answer it gives, and every way it can go wrong.


def test_an_accepted_selection_posts_one_review_in_one_call(poster):
    """pablo-code-review post: an accepted selection posts one review in one call and answers the event, id, url and the placement of each comment"""
    want = {
        "status": "posted",
        "review": {
            "event": "COMMENT",
            "id": 5101,
            "url": URL,
            "comments": [PLACED_B1, PLACED_G2],
        },
    }
    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, poster.body(["B1", "G2"]))
    sent = poster.sent()

    assert status == 200 and answer == want, f"{status} {answer} {poster.calls()} {sent}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"
    assert poster.calls()[0].endswith("pulls/12/reviews --input -"), f"{poster.calls()}"
    assert sent == [
        {
            "commit_id": poster.head,
            "event": "COMMENT",
            "body": "**G2 \u00b7 GAP**\n" + poster.by_id["G2"]["draft"],
            "comments": [
                {
                    "path": "src/pay.ts",
                    "line": 32,
                    "side": "RIGHT",
                    "start_line": 30,
                    "start_side": "RIGHT",
                    "body": poster.by_id["B1"]["draft"],
                }
            ],
        }
    ], f"{sent}"


def test_an_approve_with_no_comment_posts_one_review_with_an_empty_body_and_no_comments(poster):
    """pablo-code-review post: an APPROVE with no comment posts one review with an empty body and no comments"""
    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, poster.body([], event="APPROVE", body=""))
    sent = poster.sent()

    assert status == 200, f"{status} {answer} {sent}"
    assert answer == {
        "status": "posted",
        "review": {"event": "APPROVE", "id": 5101, "url": URL, "comments": []},
    }, f"{status} {answer} {sent}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"
    assert sent == [{"commit_id": poster.head, "event": "APPROVE", "body": "", "comments": []}], f"{sent}"


def test_a_selection_with_problems_is_a_422_with_every_sorted_line(poster):
    """pablo-code-review post: a selection with problems is a 422 with every sorted line, and gh is never called"""
    line = "selection: body: a REQUEST_CHANGES review needs a review body or a general comment"
    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, poster.body([], event="REQUEST_CHANGES", body=""))
    broken = json.loads(poster.body(["B1"]))
    broken["head_sha"] = "0" * 40
    broken["comments"][0]["edited"] = True
    broken["comments"][0]["draft"] = ""
    status2, answer2 = poster.script.submit_selection(poster.work, json.dumps(broken).encode())
    lines = answer2.get("problems", [])

    assert status == 422, f"{status} {answer}"
    assert answer == {"status": "rejected", "problems": [line]}, f"{status} {answer}"
    assert status2 == 422 and answer2["status"] == "rejected", f"{status2} {answer2}"
    assert len(lines) == 2 and lines == sorted(lines), f"{lines}"
    assert poster.calls() == [], f"{poster.calls()}"


def test_a_gh_that_refuses_the_review_is_a_502_with_the_first_stderr_line(poster):
    """pablo-code-review post: a gh that refuses the review is a 502 with the first stderr line, the event and the placements, and one call"""
    want = {
        "status": "failed",
        "attempt": {"event": "APPROVE", "comments": [PLACED_B1], "error": REFUSED_REVIEW},
    }
    poster.reset()
    poster.flag.write_text(f"{REFUSED_REVIEW}\nsecond line\n", encoding="utf-8")
    poster.monkeypatch.setenv("FAKE_GH_FAIL_REVIEW", str(poster.flag))
    status, answer = poster.script.submit_selection(poster.work, poster.body(["B1"], event="APPROVE"))

    assert status == 502 and answer == want, f"{status} {answer} {poster.calls()}"
    assert len(poster.calls()) == 1 and len(poster.sent()) == 1, f"{status} {answer} {poster.calls()}"


def test_a_recorder_gh_that_fails_with_two_stderr_lines_is_a_502_with_the_first_line_only(poster):
    """pablo-code-review post: a recorder gh that fails with two stderr lines is a 502 with the first line only, and one call"""
    want = {
        "status": "failed",
        "attempt": {"event": "APPROVE", "comments": [PLACED_B1], "error": REFUSED_REVIEW},
    }
    poster.reset()
    poster.install(
        "cat > /dev/null\n"
        'printf "gh: Can not approve your own pull request (HTTP 422)\\nsecond line\\n" >&2\n'
        "exit 1\n"
    )
    status, answer = poster.script.submit_selection(poster.work, poster.body(["B1"], event="APPROVE"))

    assert status == 502 and answer == want, f"{status} {answer} {poster.calls()}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"


def test_a_gh_that_fails_every_call_is_a_502_with_its_message(poster):
    """pablo-code-review post: a gh that fails every call is a 502 with its message, and one call"""
    want = {
        "status": "failed",
        "attempt": {
            "event": "COMMENT",
            "comments": [PLACED_B1, PLACED_G2],
            "error": "fake gh: simulated failure",
        },
    }
    poster.reset()
    poster.monkeypatch.setenv("FAKE_GH_FAIL", "1")
    status, answer = poster.script.submit_selection(poster.work, poster.body(["B1", "G2"]))

    assert status == 502 and answer == want, f"{status} {answer}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"


def odd_answer(poster, said):
    """The status and the answer of a posting whose gh prints `said` and exits 0."""
    poster.reset()
    poster.install('cat > /dev/null\necho "' + said + '"\n')
    return poster.script.submit_selection(poster.work, poster.body(["B1", "G2"]))


ODD_ANSWER = {
    "status": "posted",
    "review": {"event": "COMMENT", "id": None, "url": None, "comments": [PLACED_B1, PLACED_G2]},
}


def test_an_answer_of_an_empty_object_is_posted_with_id_and_url_null_and_never_retried(poster):
    """pablo-code-review post: an answer of {} from a gh that exits 0 is posted with id and url null, and never retried"""
    status, answer = odd_answer(poster, "{}")

    assert status == 200 and answer == ODD_ANSWER, f"{status} {answer} {poster.calls()}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"


def test_an_answer_that_is_not_json_is_posted_with_id_and_url_null_and_never_retried(poster):
    """pablo-code-review post: an answer that is not JSON from a gh that exits 0 is posted with id and url null, and never retried"""
    status, answer = odd_answer(poster, "not json at all")

    assert status == 200 and answer == ODD_ANSWER, f"{status} {answer} {poster.calls()}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"


def test_a_body_that_looks_like_gh_arguments_reaches_gh_on_stdin_and_in_no_argument(poster):
    """pablo-code-review post: a body that looks like gh arguments reaches gh on stdin byte for byte and in no argument"""
    hostile = "@notes.txt {owner} --method DELETE"

    def hostile_edit(entry):
        if entry["id"] == "G2":
            entry["edited"], entry["draft"] = True, hostile

    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, poster.body(["G2"], hostile_edit))
    sent = poster.sent()

    assert status == 200, f"{status} {answer} {sent} {poster.calls()}"
    assert sent == [
        {
            "commit_id": poster.head,
            "event": "COMMENT",
            "body": "**G2 \u00b7 GAP**\n" + hostile,
            "comments": [],
        }
    ], f"{answer} {sent} {poster.calls()}"
    assert not any("@notes.txt" in line for line in poster.calls()), f"{answer} {sent} {poster.calls()}"


def test_a_selection_with_a_repeated_key_is_a_422_with_the_parse_line(poster):
    """pablo-code-review post: a selection with a repeated key is a 422 with the parse line and gh is never called"""
    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, b'{"schema":1,"schema":2}')
    _, expected = poster.render.parse_selection('{"schema":1,"schema":2}', "selection")

    assert status == 422 and expected, f"{status} {answer}"
    assert answer["problems"] == sorted(expected), f"{status} {answer}"
    assert poster.calls() == [], f"{status} {answer} {poster.calls()}"


def test_a_selection_that_is_not_utf8_is_a_422_with_one_not_utf8_line(poster):
    """pablo-code-review post: a selection that is not UTF-8 is a 422 with one not-UTF-8 line and gh is never called"""
    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, b"\xff")
    problems = answer.get("problems", [])

    assert status == 422 and answer.get("status") == "rejected", f"{status} {answer}"
    assert len(problems) == 1 and "not UTF-8" in problems[0], f"{status} {answer}"
    assert poster.calls() == [], f"{status} {answer} {poster.calls()}"


def test_an_old_schema_selection_with_no_event_or_body_is_a_422(poster):
    """pablo-code-review post: a v2 selection with no event or body is a 422 and gh is never called"""
    poster.reset()
    old = json.loads(poster.body(["B1"]))
    del old["event"], old["body"]
    old["schema"] = "pablo-code-review/postit/v2"
    status, answer = poster.script.submit_selection(poster.work, json.dumps(old).encode())

    assert status == 422 and answer.get("status") == "rejected", f"{status} {answer}"
    assert len(answer.get("problems", [])) >= 1, f"{status} {answer}"
    assert poster.calls() == [], f"{status} {answer} {poster.calls()}"


# The preflight: an inline comment whose lines sit in no hunk of the diff is refused before any gh call.


def test_a_selection_of_every_fixture_item_whose_lines_sit_in_a_hunk_is_posted_in_one_call(poster):
    """pablo-code-review post: a selection of every fixture item whose lines sit in a hunk is posted in one call with its eight inline comments"""
    real_ids = [entry["id"] for entry in poster.payload["comments"]]
    inside = [name for name in real_ids if name not in ("Q2", "Q3")]
    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, poster.body(inside))
    sent = poster.sent()

    assert status == 200, f"{status} {answer} {poster.calls()}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"
    assert len(sent[0]["comments"]) == 8, f"{status} {answer} {sent}"


def test_a_selection_with_the_two_items_citing_files_the_diff_does_not_touch_is_a_422(poster):
    """pablo-code-review post: a selection with the two fixture items citing files the diff does not touch is a 422 naming each id and path, sorted, and gh is never called"""
    real_ids = [entry["id"] for entry in poster.payload["comments"]]
    ok, detail = poster.refused(
        poster.work,
        real_ids,
        sorted(
            [
                "selection: comments[9].start: Q2 is not on a changed line of src/other.ts",
                "selection: comments[10].start: Q3 is not on a changed line of tests/checkout.spec.ts",
            ]
        ),
    )

    assert ok, detail


def test_an_inline_comment_outside_every_hunk_of_its_file_is_a_422(poster):
    """pablo-code-review post: an inline comment outside every hunk of its file is a 422 naming the comment, with no gh call"""
    ok, detail = poster.refused(poster.alt_work("far", PAY + hunk(50, 9)), ["B1"], OFF_B1)

    assert ok, detail


def test_a_range_that_ends_one_line_past_the_hunk_or_starts_one_line_after_it_is_refused(poster):
    """pablo-code-review post: a range that ends one line past the hunk or starts one line after it is refused"""
    ok, detail = poster.refused(poster.alt_work("end-short", PAY + hunk(27, 5)), ["B1"], OFF_B1)
    ok2, detail2 = poster.refused(poster.alt_work("start-late", PAY + hunk(31, 9)), ["B1"], OFF_B1)

    assert ok, detail
    assert ok2, detail2


def test_a_range_that_fits_the_hunk_exactly_at_either_edge_is_accepted(poster):
    """pablo-code-review post: a range that fits the hunk exactly at either edge is accepted"""
    poster.reset()
    status, answer = poster.script.submit_selection(
        poster.alt_work("end-exact", PAY + hunk(27, 6)), poster.body(["B1"])
    )
    status2, answer2 = poster.script.submit_selection(
        poster.alt_work("start-exact", PAY + hunk(30, 3)), poster.body(["B1"])
    )

    assert status == 200 and status2 == 200, f"{status} {answer} {status2} {answer2}"
    assert len(poster.calls()) == 2, f"{status} {answer} {status2} {answer2} {poster.calls()}"


def test_a_range_that_straddles_two_hunks_is_refused(poster):
    """pablo-code-review post: a range that straddles two hunks is refused: both ends must sit in one range"""
    ok, detail = poster.refused(poster.alt_work("straddle", PAY + hunk(27, 4) + hunk(31, 5)), ["B1"], OFF_B1)

    assert ok, detail


def test_a_hunk_of_another_file_never_covers_the_comment(poster):
    """pablo-code-review post: a hunk of another file never covers the comment, whatever its lines"""
    other = "diff --git a/src/other-file.ts b/src/other-file.ts\n--- a/src/other-file.ts\n+++ b/src/other-file.ts\n"
    ok, detail = poster.refused(poster.alt_work("wrong-file", other + hunk(1, 90)), ["B1"], OFF_B1)

    assert ok, detail


def test_a_file_the_diff_deletes_has_no_right_side_and_the_comment_on_it_is_refused(poster):
    """pablo-code-review post: a file the diff deletes has no right side and the comment on it is refused"""
    deleted = (
        "diff --git a/src/pay.ts b/src/pay.ts\ndeleted file mode 100644\n--- a/src/pay.ts\n+++ /dev/null\n"
        "@@ -27,9 +0,0 @@\n"
    )
    ok, detail = poster.refused(poster.alt_work("deleted", deleted), ["B1"], OFF_B1)

    assert ok, detail


def test_every_refused_comment_gets_its_own_sorted_line_and_an_accepted_one_gets_none(poster):
    """pablo-code-review post: every refused comment gets its own sorted line, and an accepted one gets none"""
    ok, detail = poster.refused(
        poster.alt_work("two", PAY + hunk(50, 9)),
        ["B1", "H1", "L2"],
        sorted(
            [
                "selection: comments[0].start: B1 is not on a changed line of src/pay.ts",
                "selection: comments[2].start: L2 is not on a changed line of src/pay.ts",
            ]
        ),
    )

    assert ok, detail


def test_a_general_comment_has_no_line_to_check_and_is_posted_whatever_the_diff_holds(poster):
    """pablo-code-review post: a general comment has no line to check and is posted whatever the diff holds"""
    poster.reset()
    status, answer = poster.script.submit_selection(
        poster.alt_work("general", PAY + hunk(50, 9)), poster.body(["G2", "Q4"], event="APPROVE")
    )

    assert status == 200, f"{status} {answer}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"


def test_the_preflight_changes_nothing_about_a_comment_with_comments_and_an_empty_body(poster):
    """pablo-code-review post: the preflight changes nothing about a COMMENT with comments and an empty body"""
    poster.reset()
    status, answer = poster.script.submit_selection(poster.work, poster.body(["G2"], event="COMMENT"))

    assert status == 200, f"{status} {answer}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"


def test_a_review_with_no_inline_comment_never_reads_a_line(poster):
    """pablo-code-review post: a review with no inline comment never reads a line"""
    poster.reset()
    status, answer = poster.script.submit_selection(
        poster.alt_work("empty", PAY + hunk(50, 9)), poster.body([], event="APPROVE", body="")
    )

    assert status == 200, f"{status} {answer}"
    assert len(poster.calls()) == 1, f"{status} {answer} {poster.calls()}"


# The payload of the fixture round and the ids the preflight leaves out of it.


def test_the_payload_of_the_fixture_round_holds_the_twelve_items(poster):
    """pablo-code-review post: the payload of the fixture round holds the twelve items the validator still accepts as eligible"""
    ids = [entry["id"] for entry in poster.payload["comments"]]

    assert ids == [
        "B1",
        "H1",
        "H2",
        "L1",
        "L2",
        "N1",
        "G1",
        "G2",
        "Q1",
        "Q2",
        "Q3",
        "Q4",
    ], f"{ids}"
    assert len(ids) == 12, f"{ids}"


def test_the_off_diff_ids_of_the_fixture_payload_are_q2_and_q3(poster):
    """pablo-code-review post: the off-diff ids of the fixture payload are Q2 and Q3, in report order"""
    patch = poster.script.read_patch(poster.script.manifest_diff(poster.work, poster.manifest))
    got = poster.script.off_diff_ids(poster.payload, patch)

    assert got == ["Q2", "Q3"], f"{got}"
