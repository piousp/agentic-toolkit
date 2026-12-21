"""Cases for the loopback server behind `serve` in skills/coding/pablo-code-review/scripts/code_review.py."""

import ast
import importlib.util
import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from code_review.helpers import AGENTS, CODE_REVIEW, FIXTURES, SCRIPTS, add_history, argv, code_review, document
from support.cli import Result, run_script
from support.paths import ROOT

PIPELINE = FIXTURES / "pipeline"
PIPE = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
CLIENT = FIXTURES / "serve-client.py"
OPEN_STUB = FIXTURES / "open" / "bin" / "open"
PAGE = "acme-widget-pr12-r1.html"
LOOPBACK = str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))
SERVE_TIMEOUT = 10
GONE_SECONDS = 5
TIMEOUT_RULE = "code-review: --timeout must be a positive number of seconds"
HARDENING = (
    "header Cache-Control: no-store",
    "header Referrer-Policy: no-referrer",
    "header X-Content-Type-Options: nosniff",
    "header X-Frame-Options: DENY",
    "header Content-Security-Policy: frame-ancestors 'none'",
)
REJECTED = {
    "status": "rejected",
    "problems": ["selection: comments[0].draft: L1 has no draft: the body must be a non-empty string"],
}
HELD = {
    "schema": "pablo-code-review/posted/v2",
    "target": "acme/widget#12",
    "round": 1,
    "head_sha": "a" * 40,
    "status": "serving",
    "review": None,
    "attempts": [],
}
ANSWER = {
    "status": "posted",
    "review": {
        "event": "COMMENT",
        "id": 5101,
        "url": "https://x.example/1",
        "comments": [{"id": "B1", "location": "src/a.ts:1-2"}, {"id": "G2", "location": "general"}],
    },
}
FIRST_ATTEMPT = {"event": "COMMENT", "comments": [{"id": "B1", "location": "src/a.ts:1-2"}], "error": "gh: first"}
SECOND_ATTEMPT = {"event": "APPROVE", "comments": [], "error": "gh: second"}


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


def script_module():
    """The code_review.py module of the skill, loaded by path: tests/code_review shadows its name."""
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("code_review_script", CODE_REVIEW)
    module = importlib.util.module_from_spec(spec)
    sys.modules["code_review_script"] = module
    spec.loader.exec_module(module)
    return module


def server_module():
    """The review_server module of the skill, on sys.path for the cases that import it."""
    sys.path.insert(0, str(SCRIPTS))
    import review_server

    return review_server


def renderer():
    """The render module of the skill, on sys.path for the cases that call its functions."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return review_render


@dataclass(frozen=True)
class Site:
    """One directory the cases serve: its work dir, the page render wrote beside it and the log the fake open writes."""

    directory: Path
    work: Path
    page: Path
    open_log: Path

    def at(self, directory):
        """A copy of this site at `directory`, holding an empty open log."""
        shutil.copytree(self.directory, directory)
        open_log = directory / "open.log"
        open_log.write_text("", encoding="utf-8")
        return Site(directory=directory, work=directory / "work", page=directory / PAGE, open_log=open_log)


@dataclass(frozen=True)
class Stubs:
    """The stub directory first on PATH: the gh that logs every call and answers as the fixture does, and the fake open."""

    bin: Path
    calls: Path


@dataclass(frozen=True)
class Server:
    """One server a case started: the run that started it, its pid, the port and token of its page and the site it serves."""

    result: Result
    pid: int | None
    port: int | None
    token: str | None
    site: Site


@pytest.fixture(scope="session")
def served_round(tmp_path_factory):
    """The judged pipeline round rendered with the draft of L1 cleared, as the cases serve it."""
    root = tmp_path_factory.mktemp("serve-round")
    run = runner_for(root)
    work = judged(run, collected(run, work_at(root / "serve-base")))
    interpretation = document(work / "interpretation.json")
    interpretation["items"]["L1"]["draft"] = None
    (work / "interpretation.json").write_text(json.dumps(interpretation, indent=2), encoding="utf-8")
    done = code_review(run, "render", work)
    assert done.code == 0, str(done)
    return Site(directory=work.parent, work=work, page=work.parent / PAGE, open_log=work.parent / "open.log")


@pytest.fixture
def fresh(served_round, tmp_path):
    """A factory of copies of the served round inside the case's tmp_path."""

    def copy(name="site"):
        return served_round.at(tmp_path / name)

    return copy


@pytest.fixture
def stubs(tmp_path, gh_bin):
    """A gh first on PATH that logs the arguments of every call and then answers as the fake gh does, and the fake open."""
    calls = tmp_path / "serve-gh-calls.log"
    calls.write_text("", encoding="utf-8")
    directory = tmp_path / "serve-bin"
    directory.mkdir()
    stub = directory / "gh"
    stub.write_text(
        '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "' + str(calls) + '"\nexec "' + str(gh_bin / "gh") + '" "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    (directory / "open").symlink_to(OPEN_STUB)
    return Stubs(bin=directory, calls=calls)


def environment(stubs, site, extra=None):
    """The environment one serve run gets: the stubs first on PATH, the open log of `site` and `extra` on top."""
    return {
        "PATH": f"{stubs.bin}{os.pathsep}{os.environ.get('PATH', '')}",
        "FAKE_OPEN_LOG": str(site.open_log),
        **(extra or {}),
    }


def port_and_token(url):
    """The port and the token the page URL `url` names."""
    port, _, _ = url.split(f"http://{LOOPBACK}:", 1)[1].partition("/")
    return int(port), url.rsplit("token=", 1)[1]


def serve(run, stubs, site, *args, env=None):
    """Run the serve command over `site` under the stubs and read the server its serving line and its page name."""
    site.open_log.write_text("", encoding="utf-8")
    result = run(argv("serve", site.work, *args), env=environment(stubs, site, env), timeout=SERVE_TIMEOUT)
    found = re.search(r"; pid ([0-9]+); ", result.out)
    lines = site.open_log.read_text(encoding="utf-8").splitlines()
    port, token = port_and_token(lines[0]) if lines else (None, None)
    return Server(result=result, pid=int(found[1]) if found else None, port=port, token=token, site=site)


def alive(pid):
    """True while the process `pid` runs; a zombie is not running."""
    done = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    state = done.stdout.strip()
    return bool(state) and not state.startswith("Z")


def command_of(pid):
    """The command line the process `pid` runs, or an empty string when it does not run."""
    done = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True)
    return done.stdout


def gone(pid, seconds=GONE_SECONDS):
    """Wait at most `seconds` for the process `pid` to end and return whether it did."""
    deadline = time.monotonic() + seconds
    while alive(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def stop(pid):
    """End one server this suite started, and only while the process still runs `code_review.py serve`."""
    if alive(pid) and "code_review.py serve" in command_of(pid):
        os.kill(pid, signal.SIGTERM)


@pytest.fixture
def servers(run, stubs, fresh):
    """A launcher of the servers a case starts, every one of them ended when the case is over."""
    pids = []

    def launch(*args, name="site", site=None, env=None):
        server = serve(run, stubs, fresh(name) if site is None else site, *args, env=env)
        if server.pid is not None:
            pids.append(server.pid)
        return server

    yield launch
    for pid in pids:
        stop(pid)


def request(run, port, method, target, *args):
    """One request to the server at `port` through the client of the fixture, as the shell captured it."""
    return run([sys.executable, str(CLIENT), str(port), method, target, *args], timeout=30)


def text_of(result):
    """What a client run printed, both streams together."""
    return (result.out + result.err).strip()


def first_line(result):
    """The first line of what a client run printed, both streams together."""
    written = text_of(result)
    return written.splitlines()[0] if written else ""


def post_headers(server):
    """The client arguments of a good posting to `server`: its Origin, its token and a JSON content type."""
    return [
        "--header",
        f"Origin=http://{LOOPBACK}:{server.port}",
        "--header",
        f"X-Postit-Token={server.token}",
        "--header",
        "Content-Type=application/json",
    ]


def payload(work, target, *ids):
    """The payload of the round `work` reduced to the comments `ids`, written at `target`."""
    review_render = renderer()
    manifest = document(Path(work) / "manifest.json")
    items_doc = document(Path(work) / "items.json")
    interpretation = document(Path(work) / "interpretation.json")
    doc = review_render.postit_payload(manifest, items_doc, interpretation)
    doc["comments"] = [comment for comment in doc["comments"] if comment["id"] in ids]
    Path(target).write_text(json.dumps(doc), encoding="utf-8")
    return Path(target)


def good_payload(server):
    """The payload of B1 and G2 of the round `server` serves, written in its directory."""
    return payload(server.site.work, server.site.directory / "good.json", "B1", "G2")


def settled(path, seconds=GONE_SECONDS):
    """The document at `path` once it carries the pid of a server, waiting at most `seconds`."""
    deadline = time.monotonic() + seconds
    while True:
        doc = document(path)
        if "pid" in doc or time.monotonic() > deadline:
            return doc
        time.sleep(0.05)


def keys_of(node):
    """Every key of the JSON document `node`, at any depth."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from keys_of(value)
    elif isinstance(node, list):
        for value in node:
            yield from keys_of(value)


def calls_of(stubs):
    """The lines the recording gh appended, one per call it answered."""
    return [line for line in stubs.calls.read_text(encoding="utf-8").splitlines() if line]


def guard(module):
    """The request guard of `module` over one session on port 4321 and the headers of a good posting."""

    session = module.Session("t", 4321, Path("page.html"))
    origin = f"{module.LOOPBACK}:{session.port}"
    good = {
        "Host": origin,
        "Origin": f"http://{origin}",
        "X-Postit-Token": "t",
        "Content-Type": "application/json",
        "Content-Length": "10",
    }

    def check(method, target, headers, **change):
        merged = {**headers, **change}
        return module.check_request(session, method, target, {name: value for name, value in merged.items() if value is not None})

    return check, good


# The guard of the module: which request the server refuses before it reads anything.

def test_a_page_request_needs_the_token_of_the_session_in_its_query(cr_scripts):
    """pablo-code-review serve: a page request needs the token of the session in its query: no token or another one is 403"""
    check, _ = guard(server_module())
    got = [check("GET", "/?token=t", {}), check("GET", "/?token=x", {}), check("GET", "/", {})]

    assert got == [None, 403, 403], f"got {got}"


def test_a_posting_needs_the_host_and_the_origin_of_the_server_the_token_header_and_a_json_body(cr_scripts):
    """pablo-code-review serve: a posting needs the Host and the Origin of the server, the token header and a JSON body, else 403 or 415"""
    check, good = guard(server_module())
    got = [
        check("POST", "/post", good),
        check("POST", "/post", good, Host="localhost:4321"),
        check("POST", "/post", good, Origin="http://other.example"),
        check("POST", "/post", good, Origin=None),
        check("POST", "/post", good, **{"X-Postit-Token": "x"}),
        check("POST", "/post", good, **{"Content-Type": "text/plain"}),
    ]

    assert got == [None, 403, 403, 403, 403, 415], f"got {got}"


def test_a_body_over_the_limit_is_413_another_path_404_and_another_method_405(cr_scripts):
    """pablo-code-review serve: a body over the limit is 413, another path 404 and another method 405"""
    module = server_module()
    check, good = guard(module)
    got = [
        check("POST", "/post", good, **{"Content-Length": str(module.MAX_BODY + 1)}),
        check("GET", "/x", {}),
        check("PUT", "/post", good),
    ]

    assert got == [413, 404, 405], f"got {got}"


def test_a_content_length_of_exactly_the_limit_or_none_is_served_and_a_superscript_digit_a_negative_or_a_word_is_413(cr_scripts):
    """pablo-code-review serve: a Content-Length of exactly the limit or none is served, and a superscript digit, a negative or a word is 413"""
    module = server_module()
    check, good = guard(module)
    got = [
        check("POST", "/post", good, **{"Content-Length": str(module.MAX_BODY)}),
        check("POST", "/post", good, **{"Content-Length": "\u00b2"}),
        check("POST", "/post", good, **{"Content-Length": "-1"}),
        check("POST", "/post", good, **{"Content-Length": "abc"}),
        check("POST", "/post", good, **{"Content-Length": None}),
    ]

    assert got == [None, 413, 413, 413, None], f"got {got}"


def test_a_json_content_type_is_accepted_with_a_parameter_or_in_any_case_and_an_absent_one_is_415(cr_scripts):
    """pablo-code-review serve: a JSON content type is accepted with a parameter or in any case, and an absent one is 415"""
    check, good = guard(server_module())
    got = [
        check("POST", "/post", good, **{"Content-Type": "application/json; charset=utf-8"}),
        check("POST", "/post", good, **{"Content-Type": "Application/JSON"}),
        check("POST", "/post", good, **{"Content-Type": None}),
    ]

    assert got == [None, None, 415], f"got {got}"


def test_a_posting_with_no_host_header_is_403(cr_scripts):
    """pablo-code-review serve: a posting with no Host header is 403"""
    check, good = guard(server_module())
    got = [check("POST", "/post", good, Host=None)]

    assert got == [403], f"got {got}"


# The life of the detached server through run_session with a stand-in for review_server.run: what the result file says while
# the server runs, after each failed attempt, after an answer, after a timeout and after a crash.

def test_a_session_that_is_running_has_a_result_file_at_serving_with_the_pid_of_the_server(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a session that is running has a result file at serving with the pid of the server, review null and no attempts"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    seen = {}

    def watching(server, session, submit, timeout):
        seen.update(document(path))

    monkeypatch.setattr(review_server, "run", watching)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)

    assert seen == {**HELD, "pid": os.getpid()}, f"exit {code}, seen {seen}"


def test_a_session_answered_with_a_posting_ends_with_the_result_holding_the_posted_status_the_review_and_the_pid(
    cr_scripts, tmp_path, monkeypatch
):
    """pablo-code-review serve: a session answered with a posting ends with the result holding the posted status, the review and the pid of the server"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    monkeypatch.setattr(review_server, "run", lambda server, session, submit, timeout: ANSWER)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)
    doc = document(path)

    assert code in (None, 0), f"exit {code}, doc {doc}"
    assert doc == {**HELD, "pid": os.getpid(), **ANSWER}, f"exit {code}, doc {doc}"


def test_a_502_is_appended_to_the_result_file_as_an_attempt_before_the_session_ends(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a 502 is appended to the result file as an attempt before the session ends, with the status still serving, the pid and review null"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    replies = iter([(502, {"status": "failed", "attempt": FIRST_ATTEMPT}), (502, {"status": "failed", "attempt": SECOND_ATTEMPT})])
    monkeypatch.setattr(script, "submit_selection", lambda work, body: next(replies))
    steps = {}

    def attempting(server, session, submit, timeout):
        steps["r1"] = submit(b"{}")
        steps["f1"] = document(path)

    monkeypatch.setattr(review_server, "run", attempting)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)

    assert steps.get("r1") == (502, {"status": "failed", "attempt": FIRST_ATTEMPT}), f"exit {code}, steps {steps}"
    assert steps.get("f1") == {**HELD, "pid": os.getpid(), "attempts": [FIRST_ATTEMPT]}, f"exit {code}, steps {steps}"


def test_a_second_502_appends_a_second_attempt_after_the_first_and_the_status_stays_serving(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a second 502 appends a second attempt after the first and the status stays serving"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    replies = iter([(502, {"status": "failed", "attempt": FIRST_ATTEMPT}), (502, {"status": "failed", "attempt": SECOND_ATTEMPT})])
    monkeypatch.setattr(script, "submit_selection", lambda work, body: next(replies))
    steps = {}

    def attempting(server, session, submit, timeout):
        submit(b"{}")
        submit(b"{}")
        steps["f2"] = document(path)

    monkeypatch.setattr(review_server, "run", attempting)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)

    assert steps.get("f2") == {**HELD, "pid": os.getpid(), "attempts": [FIRST_ATTEMPT, SECOND_ATTEMPT]}, f"exit {code}, steps {steps}"


def test_a_422_answer_leaves_the_attempts_of_the_result_file_as_they_were(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a 422 answer leaves the attempts of the result file as they were"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    replies = iter(
        [
            (502, {"status": "failed", "attempt": FIRST_ATTEMPT}),
            (502, {"status": "failed", "attempt": SECOND_ATTEMPT}),
            (422, {"status": "rejected", "problems": ["selection: nope"]}),
        ]
    )
    monkeypatch.setattr(script, "submit_selection", lambda work, body: next(replies))
    steps = {}

    def attempting(server, session, submit, timeout):
        submit(b"{}")
        submit(b"{}")
        steps["r3"] = submit(b"{}")
        steps["f3"] = document(path)

    monkeypatch.setattr(review_server, "run", attempting)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)

    assert steps.get("r3", (None,))[0] == 422, f"exit {code}, steps {steps}"
    assert steps.get("f3") == {**HELD, "pid": os.getpid(), "attempts": [FIRST_ATTEMPT, SECOND_ATTEMPT]}, f"exit {code}, steps {steps}"


def test_a_session_that_times_out_after_failed_attempts_ends_expired_with_the_attempts_kept(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a session that times out after failed attempts ends expired with the attempts kept, review null and no error"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    replies = iter([(502, {"status": "failed", "attempt": FIRST_ATTEMPT}), (502, {"status": "failed", "attempt": SECOND_ATTEMPT})])
    monkeypatch.setattr(script, "submit_selection", lambda work, body: next(replies))

    def attempting(server, session, submit, timeout):
        submit(b"{}")
        submit(b"{}")

    monkeypatch.setattr(review_server, "run", attempting)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)
    doc = document(path)

    assert code in (None, 0), f"exit {code}, doc {doc}"
    assert doc == {**HELD, "pid": os.getpid(), "attempts": [FIRST_ATTEMPT, SECOND_ATTEMPT], "status": "expired"}, f"doc {doc}"


def test_a_posting_after_a_failed_attempt_ends_posted_with_the_review_and_the_failed_attempt_kept(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a posting after a failed attempt ends posted with the review and the failed attempt kept"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    replies = iter([(502, {"status": "failed", "attempt": FIRST_ATTEMPT})])
    monkeypatch.setattr(script, "submit_selection", lambda work, body: next(replies))

    def retrying(server, session, submit, timeout):
        submit(b"{}")
        return ANSWER

    monkeypatch.setattr(review_server, "run", retrying)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)
    doc = document(path)

    assert doc == {**HELD, "pid": os.getpid(), "attempts": [FIRST_ATTEMPT], **ANSWER}, f"exit {code}, doc {doc}"


def test_a_session_nobody_answers_ends_with_the_result_expired_the_pid_of_the_server_and_no_attempts(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a session nobody answers ends with the result expired, the pid of the server, no attempts, review null and no error"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    monkeypatch.setattr(review_server, "run", lambda server, session, submit, timeout: None)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)
    doc = document(path)

    assert code in (None, 0), f"exit {code}, doc {doc}"
    assert doc == {**HELD, "pid": os.getpid(), "status": "expired"}, f"doc {doc}"


def test_a_session_that_crashes_ends_with_the_result_failed_the_attempts_kept_and_the_error_text(cr_scripts, tmp_path, monkeypatch):
    """pablo-code-review serve: a session that crashes ends with the result failed, review null, the attempts kept, the error text and a nonzero code, never left at serving"""
    script, review_server = script_module(), server_module()
    path = script.reserve_result(tmp_path, HELD)
    replies = iter([(502, {"status": "failed", "attempt": FIRST_ATTEMPT})])
    monkeypatch.setattr(script, "submit_selection", lambda work, body: next(replies))

    def crashing(server, session, submit, timeout):
        submit(b"{}")
        raise RuntimeError("boom in the loop")

    monkeypatch.setattr(review_server, "run", crashing)
    code = script.run_session(None, None, tmp_path, path, HELD, 1)
    doc = document(path)

    assert code not in (None, 0), f"exit {code}, doc {doc}"
    assert doc.get("status") == "failed", f"exit {code}, doc {doc}"
    assert doc.get("review") is None, f"exit {code}, doc {doc}"
    assert doc.get("attempts") == [FIRST_ATTEMPT], f"exit {code}, doc {doc}"
    assert doc.get("pid") == os.getpid(), f"exit {code}, doc {doc}"
    assert "RuntimeError" in doc.get("error", "") and "boom in the loop" in doc.get("error", ""), f"exit {code}, doc {doc}"
    assert set(doc) == set(HELD) | {"pid", "error"}, f"exit {code}, doc {doc}"
    assert all(doc[key] == HELD[key] for key in ("schema", "target", "round", "head_sha")), f"exit {code}, doc {doc}"


def test_code_review_merges_dicts_with_update_never_the_or_operator(cr_scripts):
    """pablo-code-review serve: code_review.py merges dicts with update, never the |= operator that Python 3.8 lacks"""
    tree = ast.parse(CODE_REVIEW.read_text(encoding="utf-8"))
    merges = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.BitOr)]

    assert merges == [], f"lines {merges}"


# One live session through the checks: the command returns, opens the page once with the token, serves it, refuses what is
# forged or invalid and still accepts a valid selection, which it posts and then ends.

def test_the_command_returns_exit_0_with_the_serving_line_and_the_pid_of_a_live_server(run, servers):
    """pablo-code-review serve: the command returns exit 0 with the serving line and the pid of a live server"""
    server = servers("--timeout", "60", name="live")
    want = f"code-review: serving r1; pid {server.pid}; result {server.site.work}/posted-1.json; timeout 60s"

    assert server.result.code == 0, str(server.result)
    assert server.result.out.strip() == want, f"want {want!r}, got {server.result.out.strip()!r}\n{server.result}"
    assert server.pid is not None, str(server.result)
    assert alive(server.pid), f"the process {server.pid} does not run\n{server.result}"


def test_while_the_session_is_serving_the_result_file_is_serving_with_the_pid_of_the_server(run, servers):
    """pablo-code-review serve: while the session is serving the result file is serving with the pid of the server, never a placeholder"""
    server = servers("--timeout", "60", name="live")
    doc = settled(server.site.work / "posted-1.json")

    assert (doc.get("pid"), doc.get("status")) == (server.pid, "serving"), f"pid and status read {doc}, server pid {server.pid}"


def test_the_result_file_of_a_serving_session_holds_exactly_the_eight_keys_with_review_null_and_no_attempts(run, servers):
    """pablo-code-review serve: the result file of a serving session holds exactly the schema, target, round, head_sha, pid, status, review and attempts, with review null, no attempts and no posted or failed list"""
    server = servers("--timeout", "60", name="live")
    doc = settled(server.site.work / "posted-1.json")

    assert set(doc) == {"schema", "target", "round", "head_sha", "pid", "status", "review", "attempts"}, f"result {doc}"
    assert doc["schema"] == "pablo-code-review/posted/v2", f"result {doc}"
    assert doc["status"] == "serving", f"result {doc}"
    assert doc["review"] is None, f"result {doc}"
    assert doc["attempts"] == [], f"result {doc}"


def test_the_page_opens_once_on_the_loopback_port_with_a_token_of_43_characters_that_no_output_carries(run, servers):
    """pablo-code-review serve: the page opens once on the loopback port with a token of 43 characters that no output carries"""
    server = servers("--timeout", "60", name="live")
    opened = server.site.open_log.read_text(encoding="utf-8").splitlines()
    written = server.result.out + server.result.err

    assert len(opened) == 1, f"open log {opened}"
    assert re.fullmatch(rf"http://{re.escape(LOOPBACK)}:[0-9]+/\?token=.*", opened[0]), f"open log {opened}"
    assert len(server.token) == 43, f"token {server.token!r} has {len(server.token)} characters"
    assert server.token not in written, f"the token {server.token!r} is in the output\n{server.result}"
    assert LOOPBACK not in written, f"the address {LOOPBACK} is in the output\n{server.result}"


def test_a_page_request_with_the_token_is_200_with_the_bytes_of_the_page_and_the_five_hardening_headers(run, servers):
    """pablo-code-review serve: a page request with the token is 200 with the bytes of the page and the five hardening headers, one without it is 403"""
    server = servers("--timeout", "60", name="live")
    got_html = server.site.directory / "got.html"
    got = request(run, server.port, "GET", f"/?token={server.token}", "--out", str(got_html))
    forbidden = request(run, server.port, "GET", "/")
    lines = text_of(got).splitlines()

    assert first_line(got) == "200", text_of(got)
    assert got_html.read_bytes() == server.site.page.read_bytes(), f"the page served differs from {server.site.page}"
    assert len([line for line in lines if line.startswith("header ")]) == 5, text_of(got)
    assert "None" not in text_of(got), text_of(got)
    for header in HARDENING:
        assert header in lines, f"missing {header!r} in\n{text_of(got)}"
    assert first_line(forbidden) == "403", text_of(forbidden)


def test_a_forged_posting_with_another_origin_another_host_or_no_token_is_403(run, servers, stubs):
    """pablo-code-review serve: a forged posting, with another Origin, another Host or no token, is 403, posts nothing and leaves the server running"""
    server = servers("--timeout", "60", name="live")
    good = good_payload(server)
    forged = [
        request(
            run,
            server.port,
            "POST",
            "/post",
            "--header",
            "Origin=http://other.example",
            "--header",
            f"X-Postit-Token={server.token}",
            "--header",
            "Content-Type=application/json",
            "--body",
            str(good),
        ),
        request(
            run,
            server.port,
            "POST",
            "/post",
            "--header",
            f"Host=localhost:{server.port}",
            *post_headers(server),
            "--body",
            str(good),
        ),
        request(
            run,
            server.port,
            "POST",
            "/post",
            "--header",
            f"Origin=http://{LOOPBACK}:{server.port}",
            "--header",
            "Content-Type=application/json",
            "--body",
            str(good),
        ),
    ]
    statuses = " ".join(first_line(done) for done in forged)

    assert statuses == "403 403 403", f"statuses {statuses!r}, {[text_of(done) for done in forged]}"
    assert calls_of(stubs) == [], f"gh calls {calls_of(stubs)}"
    assert alive(server.pid), f"the server {server.pid} is not running any more"


def test_a_posting_with_no_host_header_is_403_posts_nothing_and_leaves_the_server_running(run, servers, stubs):
    """pablo-code-review serve: a posting with no Host header is 403, posts nothing and leaves the server running"""
    server = servers("--timeout", "60", name="live")
    good = good_payload(server)
    done = request(run, server.port, "POST", "/post", "--no-host", *post_headers(server), "--body", str(good))

    assert first_line(done) == "403", text_of(done)
    assert calls_of(stubs) == [], f"gh calls {calls_of(stubs)}"
    assert alive(server.pid), f"the server {server.pid} is not running any more"


def test_a_page_request_with_the_right_token_is_served_whatever_its_host_and_origin_say(run, servers):
    """pablo-code-review serve: a page request with the right token is served whatever its Host and Origin say, because the token alone guards the GET"""
    server = servers("--timeout", "60", name="live")
    done = request(
        run,
        server.port,
        "GET",
        f"/?token={server.token}",
        "--header",
        f"Host=localhost:{server.port}",
        "--header",
        "Origin=http://other.example",
    )

    assert first_line(done) == "200", text_of(done)
    assert alive(server.pid), f"the server {server.pid} is not running any more"


def test_an_invalid_selection_is_422_with_the_line_of_the_rule(run, servers, stubs):
    """pablo-code-review serve: an invalid selection is 422 with the line of the rule, posts nothing and leaves the server running"""
    server = servers("--timeout", "60", name="live")
    null = payload(server.site.work, server.site.directory / "null.json", "L1")
    done = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(null),
        "--out",
        str(server.site.directory / "422.json"),
    )
    rejected = document(server.site.directory / "422.json")

    assert first_line(done) == "422", text_of(done)
    assert rejected == REJECTED, f"body {rejected}"
    assert calls_of(stubs) == [], f"gh calls {calls_of(stubs)}"
    assert alive(server.pid), f"the server {server.pid} is not running any more"


def test_a_valid_selection_is_200_posted_with_the_ids_in_order_and_the_server_gone_within_5_seconds(run, servers, stubs):
    """pablo-code-review serve: a valid selection is 200 posted with the ids in order, one gh call to the reviews endpoint, and the server gone within 5 seconds"""
    server = servers("--timeout", "60", name="live")
    good = good_payload(server)
    done = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(good),
        "--out",
        str(server.site.directory / "200.json"),
    )
    ended = gone(server.pid)
    calls = calls_of(stubs)
    answer = document(server.site.directory / "200.json")

    assert first_line(done) == "200", text_of(done)
    assert ended, f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    assert len(calls) == 1, f"gh calls {calls}"
    assert calls[0].endswith("pulls/12/reviews --input -"), f"gh calls {calls}"
    assert answer["status"] == "posted", f"answer {answer}"
    assert [comment["id"] for comment in answer["review"]["comments"]] == ["B1", "G2"], f"answer {answer}"


def test_the_result_file_holds_the_v2_schema_the_review_the_attempts_the_pid_and_no_body_and_no_draft(run, servers):
    """pablo-code-review serve: the result file holds the v2 schema, the review, the attempts and the pid of the server, with no body and no draft anywhere"""
    server = servers("--timeout", "60", name="live")
    good = good_payload(server)
    done = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(good),
        "--out",
        str(server.site.directory / "200.json"),
    )
    assert first_line(done) == "200", text_of(done)
    assert gone(server.pid), f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    result_path = server.site.work / "posted-1.json"
    answer = document(server.site.directory / "200.json")
    result = document(result_path)
    manifest = document(server.site.work / "manifest.json")
    sent = document(good)
    draft = next(comment["draft"] for comment in sent["comments"] if comment["id"] == "B1")

    assert set(result) == {"schema", "target", "round", "head_sha", "pid", "status", "review", "attempts"}, f"result {result}"
    assert result["schema"] == "pablo-code-review/posted/v2", f"result {result}"
    assert result["status"] == "posted", f"result {result}"
    assert result["review"] == answer["review"], f"result {result}, answer {answer}"
    assert result["attempts"] == [], f"result {result}"
    assert result["target"] == manifest["target"]["text"], f"result {result}"
    assert result["round"] == 1, f"result {result}"
    assert result["head_sha"] == manifest["head_sha"], f"result {result}"
    assert result["pid"] == server.pid, f"result {result}, server pid {server.pid}"
    assert not ({"body", "draft"} & set(keys_of(result))), f"result {result}"
    assert draft not in result_path.read_text(encoding="utf-8"), f"the draft is in {result_path}"


def test_the_server_ends_within_5_seconds_of_the_posting(run, servers):
    """pablo-code-review serve: the server ends within 5 seconds of the posting"""
    server = servers("--timeout", "60", name="live")
    good = good_payload(server)
    done = request(run, server.port, "POST", "/post", *post_headers(server), "--body", str(good))

    assert first_line(done) == "200", text_of(done)
    assert gone(server.pid), f"the process {server.pid} still ran after {GONE_SECONDS} seconds"


def test_the_connection_after_the_posting_is_refused(run, servers):
    """pablo-code-review serve: the connection after the posting is refused"""
    server = servers("--timeout", "60", name="live")
    good = good_payload(server)
    done = request(run, server.port, "POST", "/post", *post_headers(server), "--body", str(good))
    assert first_line(done) == "200", text_of(done)
    assert gone(server.pid), f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    after = request(run, server.port, "GET", f"/?token={server.token}")

    assert first_line(after) == "error ConnectionRefusedError", f"next connect {text_of(after)!r}"


# A client that leaves with a reset before it reads the answer: the posting happened, so the session still ends and says so.

def test_a_client_that_resets_before_reading_the_answer_does_not_keep_the_session_open(run, servers, stubs):
    """pablo-code-review serve: a client that resets before reading the answer does not keep the session open: the server ends within 5 seconds and refuses the next connection"""
    server = servers("--timeout", "60", name="reset")
    good = good_payload(server)
    done = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(good),
        "--reset-after",
        str(stubs.calls),
    )
    ended = gone(server.pid)
    after = request(run, server.port, "GET", f"/?token={server.token}")

    assert first_line(done) == "reset", text_of(done)
    assert ended, f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    assert first_line(after) == "error ConnectionRefusedError", f"next connect {text_of(after)!r}, gh calls {calls_of(stubs)}"


def test_the_result_of_a_session_whose_client_reset_is_posted_with_the_pid_and_the_ids_of_the_review(run, servers, stubs):
    """pablo-code-review serve: the result of a session whose client reset is posted, with the pid of the server and the ids of the review"""
    server = servers("--timeout", "60", name="reset")
    good = good_payload(server)
    done = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(good),
        "--reset-after",
        str(stubs.calls),
    )
    assert first_line(done) == "reset", text_of(done)
    assert gone(server.pid), f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    doc = document(server.site.work / "posted-1.json")

    assert doc.get("status") == "posted", f"result {doc}"
    assert doc.get("pid") == server.pid, f"result {doc}, server pid {server.pid}"
    assert [comment["id"] for comment in (doc.get("review") or {}).get("comments", [])] == ["B1", "G2"], f"result {doc}"
    assert doc.get("attempts") == [], f"result {doc}"


# A gh that fails every call: the answer is 502, the session stays open with the attempt recorded, and gh ran once.

def test_a_gh_that_fails_every_call_is_answered_502_with_the_attempt_and_the_session_stays_open(run, servers, stubs):
    """pablo-code-review serve: a gh that fails every call is answered 502 with the attempt, the session stays open with one gh call, and the result file stays serving with one attempt"""
    server = servers("--timeout", "60", name="ghfail", env={"FAKE_GH_FAIL": "1"})
    good = good_payload(server)
    done = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(good),
        "--out",
        str(server.site.directory / "502.json"),
    )
    answer = document(server.site.directory / "502.json")
    result = document(server.site.work / "posted-1.json")
    attempt = answer.get("attempt", {})

    assert first_line(done) == "502", text_of(done)
    assert alive(server.pid), f"the server {server.pid} is not running any more"
    assert len(calls_of(stubs)) == 1, f"gh calls {calls_of(stubs)}"
    assert answer.get("status") == "failed", f"answer {answer}"
    assert attempt.get("error") == "fake gh: simulated failure", f"answer {answer}"
    assert attempt.get("event") == "COMMENT", f"answer {answer}"
    assert [comment["id"] for comment in attempt.get("comments", [])] == ["B1", "G2"], f"answer {answer}"
    assert result.get("status") == "serving", f"result {result}"
    assert result.get("attempts") == [attempt], f"result {result}, answer {answer}"
    assert result.get("review") is None, f"result {result}"
    assert result.get("pid") == server.pid, f"result {result}, server pid {server.pid}"


# A failed review keeps the session and a retry posts: the flag file makes the review POST fail while it exists.

def test_a_failed_review_is_502_with_the_error_of_gh_and_a_retry_posts_the_same_selection(run, servers, fresh, stubs):
    """pablo-code-review serve: a failed review is 502 with the error of gh and keeps the session serving with one attempt; after the flag is gone the same posting is 200 and the session ends posted with that attempt kept"""
    site = fresh("retry")
    flag = site.directory / "fail-flag"
    flag.write_text("gh: Can not approve your own pull request (HTTP 422)\nsecond line\n", encoding="utf-8")
    server = servers("--timeout", "60", site=site, env={"FAKE_GH_FAIL_REVIEW": str(flag)})
    good = good_payload(server)
    failed = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(good),
        "--out",
        str(site.directory / "502.json"),
    )
    alive_after_failure = alive(server.pid)
    middle = site.directory / "after-failure.json"
    shutil.copyfile(site.work / "posted-1.json", middle)
    flag.unlink()
    retried = request(
        run,
        server.port,
        "POST",
        "/post",
        *post_headers(server),
        "--body",
        str(good),
        "--out",
        str(site.directory / "200.json"),
    )
    ended = gone(server.pid)
    answer = document(site.directory / "200.json")
    attempt = document(site.directory / "502.json").get("attempt", {})
    mid = document(middle)
    final = document(site.work / "posted-1.json")
    calls = calls_of(stubs)

    assert first_line(failed) == "502", text_of(failed)
    assert alive_after_failure, f"the server {server.pid} is not running any more"
    assert first_line(retried) == "200", text_of(retried)
    assert ended, f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    assert len(calls) == 2, f"gh calls {calls}"
    assert attempt.get("error") == "gh: Can not approve your own pull request (HTTP 422)", f"answer {attempt}"
    assert mid.get("status") == "serving", f"middle {mid}"
    assert mid.get("attempts") == [attempt], f"middle {mid}, attempt {attempt}"
    assert mid.get("review") is None, f"middle {mid}"
    assert mid.get("pid") == server.pid, f"middle {mid}, server pid {server.pid}"
    assert answer.get("status") == "posted", f"answer {answer}"
    assert final.get("status") == "posted", f"result {final}"
    assert final.get("review") == answer.get("review"), f"result {final}, answer {answer}"
    assert final.get("attempts") == [attempt], f"result {final}, attempt {attempt}"
    assert [comment["id"] for comment in final["review"]["comments"]] == ["B1", "G2"], f"result {final}"


# A timeout after a failed attempt: the failure does not extend the session, which ends expired with the attempt kept.

def test_a_session_whose_only_posting_failed_is_not_extended(run, servers, fresh):
    """pablo-code-review serve: a session whose only posting failed is not extended: it ends within the timeout with the result expired, one attempt and review null"""
    site = fresh("lapse")
    flag = site.directory / "fail-flag"
    flag.write_text("gh: lapse failure\n", encoding="utf-8")
    server = servers("--timeout", "3", site=site, env={"FAKE_GH_FAIL_REVIEW": str(flag)})
    good = good_payload(server)
    done = request(run, server.port, "POST", "/post", *post_headers(server), "--body", str(good))
    ended = gone(server.pid)
    doc = document(site.work / "posted-1.json")

    assert first_line(done) == "502", text_of(done)
    assert ended, f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    assert doc.get("status") == "expired", f"result {doc}"
    assert len(doc.get("attempts", [])) == 1, f"result {doc}"
    assert doc["attempts"][0].get("error") == "gh: lapse failure", f"result {doc}"
    assert doc.get("review") is None, f"result {doc}"
    assert "error" not in doc, f"result {doc}"


def test_a_session_nobody_answers_ends_within_the_timeout_and_never_calls_gh(run, servers, stubs):
    """pablo-code-review serve: a session nobody answers ends within the timeout, writes the result as expired with review null and no attempts, and never calls gh"""
    server = servers("--timeout", "1", name="expire")
    ended = gone(server.pid)
    doc = document(server.site.work / "posted-1.json")

    assert server.result.code == 0, str(server.result)
    assert ended, f"the process {server.pid} still ran after {GONE_SECONDS} seconds"
    assert calls_of(stubs) == [], f"gh calls {calls_of(stubs)}"
    assert doc.get("status") == "expired", f"result {doc}"
    assert doc.get("review") is None, f"result {doc}"
    assert doc.get("attempts") == [], f"result {doc}"
    assert "error" not in doc, f"result {doc}"


def test_a_range_target_is_exit_2_with_the_line_of_the_rule(run, fresh, stubs):
    """pablo-code-review serve: a range target is exit 2 with the line of the rule, opens nothing and reserves no result file"""
    site = fresh("range")
    manifest = document(site.work / "manifest.json")
    manifest["target"]["kind"] = "range"
    (site.work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    server = serve(run, stubs, site)

    assert server.result.code == 2, str(server.result)
    assert server.result.err.strip() == "code-review: serve requires a pull request target", str(server.result)
    assert site.open_log.read_text(encoding="utf-8") == "", f"open log {site.open_log.read_text(encoding='utf-8')!r}"
    assert list(site.work.glob("posted-*.json")) == [], f"reserved {list(site.work.glob('posted-*.json'))}"


def test_a_round_with_no_page_is_exit_2_naming_the_page_and_render(run, fresh, stubs):
    """pablo-code-review serve: a round with no page is exit 2 naming the page and render, and opens nothing"""
    site = fresh("nopage")
    site.page.unlink()
    server = serve(run, stubs, site)

    assert server.result.code == 2, str(server.result)
    assert server.result.err.strip() == f"code-review: no page for this round: run render first ({site.page})", str(server.result)
    assert site.open_log.read_text(encoding="utf-8") == "", f"open log {site.open_log.read_text(encoding='utf-8')!r}"


def running(work, seconds=GONE_SECONDS):
    """The command lines that still serve `work`, waiting at most `seconds` for them to end."""
    deadline = time.monotonic() + seconds
    while True:
        done = subprocess.run(["pgrep", "-fl", f"code_review.py serve {work}"], capture_output=True, text=True)
        if not done.stdout.strip() or time.monotonic() > deadline:
            return done.stdout.strip()
        time.sleep(0.1)


def test_a_page_that_cannot_open_is_exit_2_without_the_token_and_leaves_no_result_file(run, fresh, stubs):
    """pablo-code-review serve: a page that cannot open is exit 2 without the token, the server is gone and no result file remains"""
    site = fresh("openfail")
    server = serve(run, stubs, site, "--timeout", "60", env={"FAKE_OPEN_FAIL": "1"})
    left = running(site.work)

    assert server.result.code == 2, str(server.result)
    assert server.result.err.startswith("code-review: could not open the page: "), str(server.result)
    assert "token" not in server.result.err, str(server.result)
    assert left == "", f"processes {left!r}"
    assert list(site.work.glob("posted-*.json")) == [], f"reserved {list(site.work.glob('posted-*.json'))}"


def test_a_result_file_that_exists_is_never_overwritten(run, servers, fresh):
    """pablo-code-review serve: a result file that exists is never overwritten: the next one is numbered after it"""
    site = fresh("numbered")
    kept = site.work / "posted-1.json"
    kept.write_text("keep\n", encoding="utf-8")
    server = servers("--timeout", "60", site=site)

    assert server.result.code == 0, str(server.result)
    assert f"result {site.work}/posted-2.json; " in server.result.out, str(server.result)
    assert kept.read_text(encoding="utf-8") == "keep\n", f"posted-1.json holds {kept.read_text(encoding='utf-8')!r}"


def test_with_posted_1_and_posted_3_in_place_the_next_result_is_posted_4(run, servers, fresh):
    """pablo-code-review serve: with posted-1.json and posted-3.json in place the next result is posted-4.json and both old files stay as they were"""
    site = fresh("renumbered")
    first = site.work / "posted-1.json"
    third = site.work / "posted-3.json"
    first.write_text("keep one\n", encoding="utf-8")
    third.write_text("keep three\n", encoding="utf-8")
    server = servers("--timeout", "60", site=site)
    posted = sorted(path.name for path in site.work.glob("posted-*.json"))

    assert server.result.code == 0, str(server.result)
    assert f"result {site.work}/posted-4.json; " in server.result.out, str(server.result)
    assert first.read_text(encoding="utf-8") == "keep one\n", f"posted-1.json holds {first.read_text(encoding='utf-8')!r}"
    assert third.read_text(encoding="utf-8") == "keep three\n", f"posted-3.json holds {third.read_text(encoding='utf-8')!r}"
    assert not (site.work / "posted-2.json").exists(), f"files {posted}"


def test_an_interpretation_item_without_its_draft_is_exit_1_with_the_missing_key(run, fresh, stubs):
    """pablo-code-review serve: an interpretation.json item without its draft is exit 1 with the missing key, and nothing opens"""
    site = fresh("broken")
    interpretation = document(site.work / "interpretation.json")
    del interpretation["items"]["H2"]["draft"]
    (site.work / "interpretation.json").write_text(json.dumps(interpretation, indent=2), encoding="utf-8")
    server = serve(run, stubs, site)

    assert server.result.code == 1, str(server.result)
    assert server.result.err.strip() == 'code-review: interpretation.json: items.H2: missing key "draft"', str(server.result)
    assert site.open_log.read_text(encoding="utf-8") == "", f"open log {site.open_log.read_text(encoding='utf-8')!r}"


def test_an_item_with_candidates_and_no_decision_is_exit_1_with_the_decision_line(run, fresh, stubs):
    """pablo-code-review serve: an item with candidates and no decision is exit 1 with the decision line, and nothing opens"""
    site = fresh("undecided")
    interpretation = document(site.work / "interpretation.json")
    interpretation["items"]["G1"]["no_match_reason"] = None
    (site.work / "interpretation.json").write_text(json.dumps(interpretation, indent=2), encoding="utf-8")
    server = serve(run, stubs, site)

    assert server.result.code == 1, str(server.result)
    assert server.result.err.strip() == (
        "code-review: interpretation.json: items.G1.no_match_reason: must be a single non-empty line when"
        " existing_comment is null and the item has 6 candidate comments"
    ), str(server.result)
    assert site.open_log.read_text(encoding="utf-8") == "", f"open log {site.open_log.read_text(encoding='utf-8')!r}"


def test_a_timeout_that_is_not_a_positive_number_of_seconds_is_exit_2_with_the_line_of_the_rule(run, fresh, stubs):
    """pablo-code-review serve: a timeout that is not a positive number of seconds is exit 2 with the line of the rule"""
    site = fresh("timeout")
    zero = serve(run, stubs, site, "--timeout", "0")
    word = serve(run, stubs, site, "--timeout", "soon")

    assert zero.result.code == 2 and zero.result.err.strip() == TIMEOUT_RULE, str(zero.result)
    assert word.result.code == 2 and word.result.err.strip() == TIMEOUT_RULE, str(word.result)
    assert site.open_log.read_text(encoding="utf-8") == "", f"open log {site.open_log.read_text(encoding='utf-8')!r}"


def test_an_infinite_or_a_negative_timeout_is_exit_2_with_the_line_of_the_rule(run, fresh, stubs):
    """pablo-code-review serve: an infinite or a negative timeout is exit 2 with the line of the rule and opens nothing"""
    site = fresh("timeout")
    infinite = serve(run, stubs, site, "--timeout", "inf")
    negative = serve(run, stubs, site, "--timeout", "-5")

    assert infinite.result.code == 2 and infinite.result.err.strip() == TIMEOUT_RULE, str(infinite.result)
    assert negative.result.code == 2 and negative.result.err.strip() == TIMEOUT_RULE, str(negative.result)
    assert site.open_log.read_text(encoding="utf-8") == "", f"open log {site.open_log.read_text(encoding='utf-8')!r}"
