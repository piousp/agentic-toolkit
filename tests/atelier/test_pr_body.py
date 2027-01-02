"""Cases for the pull request body of pablo-atelier."""

import ast
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import threading

from atelier.helpers import SCRIPTS
from atelier.pr_body_helpers import (
    FIXTURE,
    bundle,
    call,
    code_of,
    copy_document,
    decision,
    git_tamper_shim,
    ledger,
    open_run,
    pair_ledger,
    pr_body,
    read_bytes,
    sealed_body_file,
    section_of,
    store_of,
    write_json,
)
from atelier.test_workflow import (
    PAIR_PUBLICATION_OPERATIONS,
    pair_decide_operation,
    pair_gh_shim,
    pair_open_operation,
    pair_operation,
    pair_remotes,
    pair_verified,
)
from atelier.test_operation import (
    allowing,
    change,
    code_of as receipt_code_of,
    decide,
    document_of,
    execute,
    gh_shim,
    open_document_operation,
    operation_environment,
    published_operations,
    published_run,
    revision_of,
    write_text,
)

MARKER = "atelier-synthetic-endpoint-model-marker"
HOST = ".".join(["127", "0", "0", "1"])

PROBE = """
import builtins
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

scripts, fixture = sys.argv[1], sys.argv[2]
sys.path.insert(0, scripts)
import atelier_pr_body as pr_body

with open(os.path.join(fixture, "ledger.json"), encoding="utf-8") as handle:
    document = json.load(handle)
with open(os.path.join(fixture, "items.json"), "rb") as handle:
    items = handle.read()
with open(os.path.join(fixture, "body.md"), "rb") as handle:
    golden = handle.read()
bundle = pr_body.EvidenceBundle(document, {document["review"]["itemsSha256"]: items})


def raiser(*args, **kwargs):
    raise AssertionError("the projection touched a forbidden boundary")


class Poison(dict):
    def __getitem__(self, key):
        raise AssertionError("the projection read the environment")

    def get(self, key, default=None):
        raise AssertionError("the projection read the environment")

    def __contains__(self, key):
        raise AssertionError("the projection read the environment")


builtins.open = raiser
os.open = raiser
socket.socket = raiser
subprocess.Popen = raiser
urllib.request.urlopen = raiser
time.time = raiser
time.monotonic = raiser
os.environ = Poison()
built = pr_body.build_pr_body(bundle)
if not isinstance(built, pr_body.Pass):
    raise SystemExit("the projection was refused: " + repr(built))
verified = pr_body.verify_pr_body(bundle, built.value.text.encode("utf-8"))
if not isinstance(verified, pr_body.Pass):
    raise SystemExit("the projection was refused by its own check: " + repr(verified))
if built.value.text.encode("utf-8") != golden:
    raise SystemExit("the poisoned projection is not the golden body")
print("the projection touched no file, socket, process, http, clock or environment")
"""


class Seat(http.server.BaseHTTPRequestHandler):
    """The temporary decision endpoint of T64: one allow answer for the frozen operation."""

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        answer = json.dumps(
            {
                "answers": {
                    "C-2": {
                        "probabilities": {"allow": 0.9, "deny": 0.05, "uncertain": 0.05},
                        "choice": "allow",
                        "confidence": 0.9,
                        "joint": None,
                    }
                }
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


def reported_body(output):
    """Return the body row one pr-body payload carries for its first operation."""
    return json.loads(output)["bodies"][0]


def body_of(run_dir, label):
    """Return the body one prepared run projects, refused when the projection refuses it."""
    built = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(built, pr_body.Pass), label + ": the ledger was refused: " + repr(built)
    return built.value.text


def test_the_golden_body_of_the_one_repository_ledger_keeps_its_steps_findings_and_verdict_and_reads_none_for_uncovered_criteria(
    run, tmp_path
):
    """atelier pr body T54: the golden body of the one repository ledger keeps its steps, findings and verdict and reads none for uncovered criteria"""
    run_dir = open_run(ledger(), str(tmp_path / "ceremony"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T61: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    written = read_bytes(os.path.join(run_dir, "pr-body.md"))
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))
    assert written == golden, "T61: the body is not the golden: " + repr(written[:600])
    text = written.decode("utf-8")
    for needle in (
        "## What this change does",
        "- project the verified ledger into a bounded body",
        "- review the whole plan once and repair it inside the same round",
        "## Goal",
        "a verified ledger becomes the body of its pull request",
        "## Checks",
        "- python3 -m pytest tests/atelier/test\\_pr\\_body.py -q \u2014 advanced",
    ):
        assert needle in text, "T61: the body omits " + repr(needle)
    for gone in ("## Success criteria", "## Findings", "## Verdict"):
        assert gone not in text, "T61: the body carries " + repr(gone)
    assert "SC-1" not in text and "SC-2" not in text, (
        "T54: the golden body names a criterion no step covers: " + repr(text)
    )
    for hidden in (
        "O-1",
        "request-O-1",
        "the approved plan of the pr body",
        "input_tokens",
        "energy_joules",
        "confidence",
        "joint",
        "atelier/workflow/review",
        "receipt",
        "decision",
        "revision",
        "argv",
    ):
        assert hidden not in text, "T61: the body carries " + repr(hidden)


def test_the_same_ledger_produces_the_same_body_with_no_network_and_no_environment(run, tmp_path):
    """atelier pr body T62: the same ledger produces the same body with no network and no environment"""
    run_dir = open_run(ledger(), str(tmp_path / "ceremony"))
    before = read_bytes(os.path.join(run_dir, "run.json"))
    one = pr_body.build_pr_body(bundle(run_dir))
    two = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(one, pr_body.Pass), "T62: the first build was refused: " + repr(one)
    assert isinstance(two, pr_body.Pass), "T62: the second build was refused: " + repr(two)
    assert one.value.text == two.value.text, "T62: the two builds differ"
    assert one.value.sha256 == two.value.sha256, "T62: the body hash moved between builds"
    assert one.value.evidenceSha256 == two.value.evidenceSha256, (
        "T62: the evidence hash moved between builds"
    )
    verified = pr_body.verify_pr_body(bundle(run_dir), one.value.text.encode("utf-8"))
    assert isinstance(verified, pr_body.Pass), (
        "T62: the projection was refused by its own check: " + repr(verified)
    )
    assert verified.value.sha256 == one.value.sha256, (
        "T62: the verified hash is " + repr(verified)
    )
    assert verified.value.evidenceSha256 == one.value.evidenceSha256, (
        "T62: the verified evidence hash is " + repr(verified)
    )
    other = pr_body.verify_pr_body(bundle(run_dir), one.value.text.encode("utf-8") + b"model wrote this\n")
    assert isinstance(other, pr_body.Failure), "T62: bytes that are not the projection were accepted"
    assert other.code == "WORKSPACE_MISMATCH", (
        "T62: bytes that are not the projection report " + repr(other)
    )
    source = read_bytes(os.path.join(str(SCRIPTS), "atelier_pr_body.py")).decode("utf-8")
    imports = [
        line.split()[1].split(".")[0]
        for line in source.split("\n")
        if line.startswith("import ") or line.startswith("from ")
    ]
    assert all(
        name in ("__future__", "re", "dataclasses", "typing", "types", "atelier_kernel")
        for name in imports
    ), "T62: the module imports " + repr(sorted(set(imports)))
    probe = run([sys.executable, "-c", PROBE, str(SCRIPTS), str(FIXTURE)])
    assert probe.code == 0, "T62: the pure projection is " + repr(probe.out + probe.err)
    assert "the projection touched no file" in probe.out, (
        "T62: the purity probe printed " + repr(probe.out + probe.err)
    )
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T62: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    first = read_bytes(os.path.join(run_dir, "pr-body.md"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T62: the replay exited " + str(status) + ": " + repr(output) + " " + repr(error)
    second = read_bytes(os.path.join(run_dir, "pr-body.md"))
    assert first == second, "T62: a second run wrote other bytes"
    assert read_bytes(os.path.join(run_dir, "run.json")) == before, "T62: pr-body mutated run.json"
    payload = json.loads(output)
    assert sorted(payload) == ["bodies"], "T62: the payload names " + repr(sorted(payload))
    row = reported_body(output)
    assert sorted(row) == [
        "bodyBytes",
        "bodyFile",
        "bodySha256",
        "evidenceSha256",
        "operationId",
        "repo",
    ], "T62: the body row names " + repr(sorted(row))
    assert row["bodySha256"] == hashlib.sha256(first).hexdigest(), (
        "T62: bodySha256 is " + repr(row)
    )
    assert row["bodyBytes"] == len(first), "T62: bodyBytes is " + repr(row)
    assert row["evidenceSha256"] == one.value.evidenceSha256, (
        "T62: evidenceSha256 is " + repr(row)
    )
    os.remove(os.path.join(run_dir, "pr-body.md"))
    poisoned = call(
        run,
        run_dir,
        "pr-body",
        environ={
            "ATELIER_DECISION_THRESHOLD": "not-a-number",
            "SYSTEMONE_MODEL": "atelier-synthetic-poison",
        },
    )
    assert poisoned[0] == 0, (
        "T62: the poisoned environment exited " + str(poisoned[0]) + ": " + repr(poisoned[1])
    )
    assert read_bytes(os.path.join(run_dir, "pr-body.md")) == first, (
        "T62: the decision environment moved the body"
    )


def test_incomplete_or_stale_evidence_never_yields_a_reassuring_body(run, tmp_path):
    """atelier pr body T63: incomplete or stale evidence never yields a reassuring body"""
    stale = ledger()
    stale["review"]["head"] = "4" * 40
    run_dir = open_run(stale, str(tmp_path / "stale"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, "T63: a stale review exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "STORE_INCONSISTENT", "T63: a stale review reports " + repr(output)
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T63: a stale review wrote a bodyFile"
    )
    open_state = ledger()
    open_state["state"] = "completed"
    run_dir = open_run(open_state, str(tmp_path / "open-state"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, "T63: another state exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", "T63: another state reports " + repr(output)
    assert "the body is projected from verified" in output, "T63: another state says " + repr(output)
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T63: another state wrote a bodyFile"
    )
    run_dir = open_run(
        ledger(),
        str(tmp_path / "wrong-artifact"),
        items=b'{"schema": "pablo-code-review/items/v1", "confirmations": []}',
    )
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, "T63: a wrong artifact exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "STORE_INCONSISTENT", "T63: a wrong artifact reports " + repr(output)
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T63: a wrong artifact wrote a bodyFile"
    )
    unpushed = ledger()
    unpushed["receipts"][23]["operation"]["status"] = "open"
    run_dir = open_run(unpushed, str(tmp_path / "unpushed"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, "T63: an unpushed run exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "INVALID_TRANSITION", "T63: an unpushed run reports " + repr(output)
    run_dir = open_run(ledger(), str(tmp_path / "sound"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T63: the sound ledger exited " + str(status) + ": " + repr(output)
    with open(os.path.join(run_dir, "pr-body.md"), "a", encoding="utf-8") as handle:
        handle.write("the body of a model wrote this\n")
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T63: a stale body exited " + str(status) + ": " + repr(output)
    assert (
        read_bytes(os.path.join(run_dir, "pr-body.md"))
        == pr_body.build_pr_body(bundle(run_dir)).value.text.encode("utf-8")
    ), "T63: a stale body was not replaced by the projection"
    assert pr_body.verify_pr_body(bundle(run_dir), b"other bytes").code == "WORKSPACE_MISMATCH", (
        "T63: verify_pr_body accepts bytes that are not the projection"
    )

    def rewrite(run_dir, mutate):
        path = os.path.join(run_dir, "run.json")
        with open(path, encoding="utf-8") as handle:
            held = json.load(handle)
        mutate(held)
        write_json(path, held)

    def sealed(operations):
        document = ledger()
        document["request"]["operations"] = operations
        document["requestSha256"] = hashlib.sha256(
            decision.canonical_json(document["request"]).encode("utf-8")
        ).hexdigest()
        return document

    def closed(run_dir, label, expected):
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 2, label + " exited " + str(status) + ": " + repr(output) + " " + repr(error)
        assert code_of(output) == expected, label + " reports " + repr(output)
        assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), label + " wrote a bodyFile"
        return output

    run_dir = open_run(ledger(), str(tmp_path / "no-items"))
    os.remove(os.path.join(run_dir, "review", "round-2", "items.json"))
    closed(run_dir, "T63: a run whose linked items.json is absent", "STORE_INCONSISTENT")

    def cleared(held):
        held["review"]["workDir"] = ""

    def unlinked(held):
        held["review"]["itemsSha256"] = "not-a-sha256"

    run_dir = open_run(ledger(), str(tmp_path / "cleared"))
    rewrite(run_dir, cleared)
    closed(run_dir, "T63: a run whose workDir is empty", "STORE_INCONSISTENT")
    run_dir = open_run(ledger(), str(tmp_path / "unlinked"))
    rewrite(run_dir, unlinked)
    closed(run_dir, "T63: a review that links no sha256", "STORE_INCONSISTENT")

    without = [entry for entry in ledger()["request"]["operations"] if entry["kind"] != "open-pr"]
    output = closed(
        open_run(sealed(without), str(tmp_path / "no-open-pr")),
        "T63: a request with no open-pr operation",
        "INVALID_TRANSITION",
    )
    assert "0 open-pr operation(s)" in output, "T63: the empty operation count reports " + repr(output)

    twice = list(ledger()["request"]["operations"])
    twice.append(copy_document([entry for entry in twice if entry["kind"] == "open-pr"][0]))
    output = closed(
        open_run(sealed(twice), str(tmp_path / "two-open-pr")),
        "T63: a request whose two open-pr operations write the same body file",
        "TOOL_REFUSED",
    )
    assert "pr-body.md" in output, (
        "T63: the doubled body file names the file: " + repr(output)
    )

    absent = os.path.join(str(tmp_path), "absent")
    status, output, error = call(run, absent, "pr-body")
    assert status == 2, "T63: a missing run directory exited " + str(status) + ": " + repr(output)
    assert code_of(output) is None, "T63: a missing run directory reports " + repr(output)
    assert "the run directory does not exist" in output, (
        "T63: a missing run directory says " + repr(output)
    )
    empty_run = str(tmp_path / "empty")
    os.makedirs(empty_run)
    status, output, error = call(run, empty_run, "pr-body")
    assert status == 2, "T63: an empty run directory exited " + str(status) + ": " + repr(output)
    assert code_of(output) is None, "T63: an empty run directory reports " + repr(output)
    assert "no run document" in output, "T63: an empty run directory says " + repr(output)
    assert not os.path.exists(os.path.join(empty_run, "pr-body.md")), (
        "T63: an empty run directory wrote a bodyFile"
    )


def test_the_real_model_of_the_seat_never_reaches_the_body(run, tmp_path):
    """atelier pr body T64: the real model of the seat never reaches the body"""
    server = http.server.HTTPServer((HOST, 0), Seat)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        config = decision.DecisionConfig(
            source="endpoint",
            thresholds=dict(decision.DEFAULT_THRESHOLDS),
            timeout_seconds=10.0,
            base_url="http://" + HOST + ":" + str(server.server_address[1]),
            api_key="synthetic-seat-key",
            model=MARKER,
        )
        question = decision.DecisionQuestion(
            "answer the frozen operation",
            {"allow": "the guard passed", "deny": "the guard failed"},
        )
        built = decision.build_request(
            config.source, config.model, json.dumps({"state": "verified"}), {"C-2": question}, 1
        )
        assert isinstance(built, decision.Pass), "T64: the request was refused: " + repr(built)
        decided = decision.decide(
            built.value,
            decision.Threshold("commit", 0.7),
            decision.EndpointTransport(config.base_url, config.api_key, 10.0),
        )
        assert isinstance(decided, decision.Pass), (
            "T64: the temporary endpoint was refused: " + repr(decided)
        )
    finally:
        server.shutdown()
        server.server_close()
    document = ledger()
    document["receipts"][16]["decision"] = json.loads(json.dumps(decided.value.as_document()))
    run_dir = open_run(document, str(tmp_path / "endpoint"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T64: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    assert MARKER not in text, "T64: the endpoint model reached the body: " + repr(text)
    assert "model:" not in text, "T64: the body names a model: " + repr(text)
    assert text.encode("utf-8") == read_bytes(os.path.join(FIXTURE, "body.md")), (
        "T64: an endpoint decision moved the body: " + repr(text)
    )


def test_every_cut_respects_its_budget_and_marks_the_elision(run, tmp_path):
    """atelier pr body T65: every cut respects its budget and marks the elision"""
    whole = "\u00f1" * 1536
    assert len(whole.encode("utf-8")) == pr_body.PR_STREAM_MAX_BYTES, (
        "T65: the whole stream is " + str(len(whole.encode("utf-8")))
    )
    assert pr_body.cut_stream(whole) == whole, "T65: a stream inside the limit was cut"
    over = whole + "a"
    assert len(over.encode("utf-8")) == pr_body.PR_STREAM_MAX_BYTES + 1, (
        "T65: the over stream is " + str(len(over.encode("utf-8")))
    )
    cut = pr_body.cut_stream(over)
    assert len(cut.encode("utf-8")) <= pr_body.PR_STREAM_MAX_BYTES, (
        "T65: the cut is " + str(len(cut.encode("utf-8")))
    )
    assert cut.encode("utf-8").decode("utf-8") == cut, "T65: the cut is not valid UTF-8"
    assert pr_body.ELIDED_STREAM in cut, "T65: the cut carries no elision mark"
    assert cut.startswith("\u00f1\u00f1\u00f1"), "T65: the cut lost its head"
    assert cut.endswith("\u00f1") or cut.endswith("a"), "T65: the cut lost its tail"
    plain = "a" * (pr_body.PR_STREAM_MAX_BYTES + 1)
    cut_plain = pr_body.cut_stream(plain)
    assert len(cut_plain.encode("utf-8")) == pr_body.PR_STREAM_MAX_BYTES, (
        "T65: the plain cut is " + str(len(cut_plain.encode("utf-8")))
    )
    assert cut_plain.startswith("aaaa") and cut_plain.endswith("aaaa"), (
        "T65: the cut lost its head or its tail"
    )
    assert cut_plain.index(pr_body.ELIDED_STREAM) > 1000, (
        "T65: the mark is not between the head and the tail"
    )
    short_stream = "a" * 16
    assert pr_body.cut_stream(short_stream, 16) == short_stream, (
        "T65: a stream at its exact limit was cut"
    )
    for limit in (15, 14):
        lone = pr_body.cut_stream(short_stream, limit)
        assert lone == pr_body.ELIDED_STREAM, "T65: the limit " + str(limit) + " returns " + repr(lone)
        assert len(lone.encode("utf-8")) == 14, (
            "T65: the lone mark is " + str(len(lone.encode("utf-8"))) + " bytes"
        )
    document = ledger_of_steps(("the step reads " + "\u00f1" * 2048, "SC-1", "run-state"))
    run_dir = open_run(document, str(tmp_path / "over-stream"))
    built = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(built, pr_body.Pass), "T65: the over stream was refused: " + repr(built)
    text = built.value.text
    change = section_of(text, "What this change does")
    assert pr_body.ELIDED_STREAM in change, (
        "T65: the stream inside the change section is not marked"
    )
    BUDGETS = {"steps": 8192, "goal": 8192, "decisions": 4096, "checks": 1024}
    assert dict(pr_body.SECTION_BUDGETS) == BUDGETS, (
        "T65: the documented budgets are " + repr(dict(pr_body.SECTION_BUDGETS))
    )
    assert sum(BUDGETS.values()) < pr_body.PR_BODY_MAX_BYTES, (
        "T65: the budgets sum to " + str(sum(BUDGETS.values()))
    )
    blocks = (
        ("steps", change),
        ("goal", section_of(text, "Goal")),
        ("checks", section_of(text, "Checks")),
    )
    for name, block in blocks:
        assert len(block.encode("utf-8")) <= BUDGETS[name], (
            "T65: the " + name + " section is " + str(len(block.encode("utf-8")))
        )
    assert len(text.encode("utf-8")) <= pr_body.PR_BODY_MAX_BYTES, (
        "T65: the body is " + str(len(text.encode("utf-8")))
    )
    assert "advanced" in text, "T65: the cut lost the check row"
    greedy = ledger_of_steps(*[("a" * 3000, "SC-1", "S1")] * 20)
    run_dir = open_run(greedy, str(tmp_path / "huge"))
    try:
        pr_body.SECTION_BUDGETS["checks"] = 1
        assert False, "T65: the budget table accepts an assignment"
    except TypeError:
        pass
    refused = pr_body.build_pr_body(bundle(run_dir), budgets={name: 10 ** 7 for name in BUDGETS})
    assert isinstance(refused, pr_body.Failure), "T65: a body over 48 KiB was rendered"
    assert refused.code == "EVIDENCE_TOO_LARGE", "T65: a body over 48 KiB reports " + repr(refused)
    rendered = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(rendered, pr_body.Pass), "T65: the bound body was refused: " + repr(rendered)
    assert len(rendered.value.text.encode("utf-8")) <= pr_body.PR_BODY_MAX_BYTES, (
        "T65: the bound body is " + str(len(rendered.value.text.encode("utf-8")))
    )


def test_a_single_check_over_the_checks_budget_is_stream_cut_instead_of_elided(run, tmp_path):
    """atelier pr body T334: a single check over the checks budget is stream cut instead of elided"""
    block = {
        "areaScope": ["skills/coding/pablo-atelier", "tests/fixtures/pablo-atelier/pr-body"],
        "forbiddenPaths": [],
        "check": {
            "argv": ["python3", "-m", "pytest", "tests/" + "a" * 1200, "-q"],
            "cwd": ".",
            "timeoutMs": 420000,
        },
        "successCriteria": [
            {
                "id": "SC-1",
                "observation": "the check stays inside the checks budget",
            }
        ],
    }
    document = ledger_of_steps(("seal the plan in a staging path", "SC-1", "plan-staging"))
    document["goalText"] = (
        "# Goal\n\nGoal: the check stays inside its budget\n\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )
    resealed(document)
    text = body_of(open_run(document, str(tmp_path / "long-check")), "T334")
    checks = section_of(text, "Checks")
    assert len(checks.encode("utf-8")) <= pr_body.SECTION_BUDGETS["checks"], (
        "T334: the checks section is " + str(len(checks.encode("utf-8"))) + " bytes"
    )
    assert "python3 -m pytest tests/" in checks and "advanced" in checks, (
        "T334: the checks section lost the command or the outcome: " + repr(checks)
    )
    assert "item(s) elided" not in checks, (
        "T334: the checks section elided its sole item: " + repr(checks)
    )


def test_a_long_list_declares_what_it_elides(run, tmp_path):
    """atelier pr body T66: a long list declares what it elides"""
    document = ledger_of_steps(
        *[
            ("run the step " + str(number) + " " + "a" * 300, "SC-1", "S1")
            for number in range(1, 41)
        ]
    )
    run_dir = open_run(document, str(tmp_path / "long-list"))
    built = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(built, pr_body.Pass), "T66: the long ledger was refused: " + repr(built)
    text = built.value.text
    block = section_of(text, "What this change does")
    assert len(block.encode("utf-8")) <= 8192, (
        "T66: the change section is " + str(len(block.encode("utf-8")))
    )
    assert " item(s) elided]\u2026" in block, "T66: the elided list names no count"
    assert " 1 item(s) elided]\u2026" not in block, "T66: the elided list names a count of one"
    rows = [row for row in block.split("\n") if row.startswith("- ")]
    assert len(rows) >= 2, "T66: the elided list keeps " + str(len(rows)) + " row(s)"
    assert rows[0].startswith("- run the step 1 "), (
        "T66: the elided list starts with " + repr(rows[0][:60])
    )
    assert rows[-1].startswith("- run the step 40 "), (
        "T66: the elided list ends with " + repr(rows[-1][:60])
    )
    kept = len(rows)
    total = 40
    marker = "\u2026[" + str(total - kept) + " item(s) elided]\u2026"
    assert 0 < total - kept < total, (
        "T66: the section elides " + str(total - kept) + " row(s) of " + str(total)
    )
    assert marker in block, "T66: the elision marker is " + repr(marker)
    assert block.index(rows[0]) < block.index(marker) < block.index(rows[-1]), (
        "T66: the elision marker is not between the first and the last step row"
    )
    elided = [row for row in block.split("\n") if " item(s) elided]\u2026" in row]
    assert elided == [marker], "T66: the elision marker is " + repr(elided)
    assert "items=" + str(total) in block, "T66: the section does not declare items=" + str(total)
    assert "sectionSha256" not in text, "T66: the cut carries a hash"
    complete = pr_body.build_pr_body(
        bundle(run_dir), budgets={**pr_body.SECTION_BUDGETS, "steps": 10 ** 7}
    )
    whole = section_of(complete.value.text, "What this change does")
    assert " item(s) elided]" not in whole, "T66: the complete section elides a row"
    assert built.value.evidenceSha256 == complete.value.evidenceSha256, (
        "T66: the elision moved the evidence hash"
    )
    small = pr_body.build_pr_body(bundle(open_run(ledger(), str(tmp_path / "small"))))
    assert isinstance(small, pr_body.Pass), "T66: the small fixture was refused: " + repr(small)
    small_change = section_of(small.value.text, "What this change does")
    assert len([row for row in small_change.split("\n") if row.startswith("- ")]) == 2, (
        "T66: the small fixture loses a step"
    )

    unit = pr_body.Section("demo", "## demo", ("A" * 3000, "B" * 3000, "Z"))
    cutted = pr_body.cut_section(unit, 3500)
    assert cutted.split("\n") == [
        "## demo",
        "",
        "A" * 3000,
        "\u2026[1 item(s) elided]\u2026",
        "Z",
        "items=3",
    ], "T66: the unit cut is " + repr(cutted[-80:])
    assert len(cutted.encode("utf-8")) <= 3500, (
        "T66: the unit cut is " + str(len(cutted.encode("utf-8"))) + " bytes"
    )
    assert "\u2026[2 item(s) elided]\u2026" not in cutted, (
        "T66: the unit cut elides an item that fits"
    )


def test_secrets_and_paths_neither_escape_nor_break_markdown(run, tmp_path):
    """atelier pr body T67: secrets and paths neither escape nor break Markdown, even in the elided part"""
    key = "sk-" + "k" * 24
    posix = "/" + "home" + "/" + "operator" + "/notes.txt"
    windows = "C" + ":" + chr(92) + "Users" + chr(92) + "operator"
    backticks = "``` and `` and ` in one line"
    detail = (
        "the credential at the end: " + key + " " + posix + " " + windows + " " + backticks
    )
    document = ledger_of_steps((detail, "SC-1", "run-state"))
    run_dir = open_run(document, str(tmp_path / "sanitized"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T67: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    for escaped in (key, posix, windows, "operator"):
        assert escaped not in text, "T67: the body carries " + repr(escaped)
    assert "redacted:credential" in text, "T67: the credential is not redacted"
    assert "redacted:absolute-path" in text, "T67: the absolute path is not redacted"
    assert "```" not in text, "T67: an unescaped fence reaches the body"
    assert chr(92) + "`" in text, "T67: the backtick of the row is not escaped"
    assert pr_body.residue_of(text) is None, (
        "T67: the body still carries a residue: " + repr(pr_body.residue_of(text))
    )
    long_stream = "\u00f1" * 2048 + " " + detail
    document = ledger_of_steps((long_stream, "SC-1", "run-state"))
    late = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "late"))))
    assert isinstance(late, pr_body.Pass), "T67: the long stream was refused: " + repr(late)
    assert key not in late.value.text, "T67: the credential of the elided stream escaped"
    assert "redacted:credential" in late.value.text, (
        "T67: the credential of the elided stream was cut away"
    )
    straddling = "a" * 1510 + " sk-" + "k" * 1600
    document = ledger_of_steps((straddling, "SC-1", "run-state"))
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "straddling"))))
    assert isinstance(built, pr_body.Pass), "T67: the straddling credential was refused: " + repr(built)
    assert built.value.text.count("redacted:credential") == 1, (
        "T67: the straddling credential is projected "
        + repr(built.value.text.count("redacted:credential"))
        + " time(s)"
    )
    assert "sk-" + "kkkk" not in built.value.text, (
        "T67: a fragment of the straddling credential survived"
    )
    assert "k" * 16 not in built.value.text, "T67: the straddling credential survived"
    assert pr_body.residue_of(built.value.text) is None, (
        "T67: the straddling body carries a residue: " + repr(pr_body.residue_of(built.value.text))
    )
    short = "ghp_" + "b" * 6
    document = ledger_of_steps(("the check read " + short, "SC-1", "run-state"))
    run_dir = open_run(document, str(tmp_path / "residue"))
    built = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(built, pr_body.Failure), "T67: a residue was published"
    assert built.code == "TOOL_REFUSED", "T67: a residue reports " + repr(built.code)
    assert built.detail == (
        "the body still carries a credential or an absolute-path residue after sanitization"
    ), "T67: the refusal detail is " + repr(built.detail)
    assert short not in built.detail, "T67: the refusal detail echoes the credential"
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, "T67: a residue exited " + str(status) + ": " + repr(output)
    assert code_of(output) == "TOOL_REFUSED", "T67: a residue reports " + repr(output)
    assert short not in output, "T67: the refusal on stdout echoes the credential"
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), "T67: a residue wrote a bodyFile"


def test_the_projection_skips_rejected_receipts_and_foreign_decisions(run, tmp_path):
    """atelier pr body T68: the projection skips rejected receipts and foreign decisions"""
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))
    document = ledger()
    rejected = copy_document(document["receipts"][20])
    rejected["revision"] = 21
    rejected["outcome"] = "rejected"
    rejected["code"] = "OBJECTIVE_RECHECK_FAILED"
    rejected["guard"]["status"] = "failed"
    document["receipts"][20]["revision"] = 22
    document["receipts"] = document["receipts"][:20] + [rejected] + document["receipts"][20:]
    text = body_of(open_run(document, str(tmp_path / "verification")), "T68")
    assert text.encode("utf-8") == golden, "T68: a rejected receipt moved the body"
    assert "OBJECTIVE_RECHECK_FAILED" not in text, "T68: the body carries a rejected code"

    document = ledger()
    failed_baseline = copy_document(document["receipts"][2])
    failed_baseline["revision"] = 3
    failed_baseline["outcome"] = "rejected"
    failed_baseline["code"] = "BASELINE_FAILED"
    failed_baseline["guard"]["status"] = "failed"
    document["receipts"][2]["revision"] = 4
    document["receipts"] = document["receipts"][:2] + [failed_baseline] + document["receipts"][2:]
    text = body_of(open_run(document, str(tmp_path / "baseline")), "T68")
    assert text.encode("utf-8") == golden, "T68: a failed baseline moved the body"
    assert "BASELINE_FAILED" not in text, "T68: the body carries a failed baseline code"

    document = ledger()
    later = copy_document(document["receipts"][20])
    later["requestId"] = "R-31"
    later["revision"] = 31
    document["receipts"] = document["receipts"] + [later]
    text = body_of(open_run(document, str(tmp_path / "superseded")), "T68")
    assert text.encode("utf-8") == golden, "T68: a superseding verification moved the body"

    approval = "a" * 64
    document = ledger()
    human = copy_document(document["receipts"][16])
    human["requestId"] = "R-27"
    human["revision"] = 27
    human["requested"] = "decision-human"
    human["decision"] = {
        "source": "human",
        "labels": {"C-1": "allow"},
        "approvalSha256": approval,
    }
    human["operation"] = None
    document["receipts"] = document["receipts"] + [human]
    text = body_of(open_run(document, str(tmp_path / "human")), "T68")
    assert text.encode("utf-8") == golden, "T68: a human decision moved the body"
    assert approval not in text, "T68: the approval hash reaches the body"

    recommendation = "b" * 64
    document = ledger()
    analyst = copy_document(document["receipts"][16])
    analyst["requestId"] = "R-28"
    analyst["revision"] = 28
    analyst["requested"] = "decision-analyst"
    analyst["decision"] = {
        "source": "analyst",
        "labels": {"C-2": "deny"},
        "rows": [{"questionId": "C-1", "probabilities": {"deny": 0.9}}],
        "verification": {"checked": 1},
        "recommendationSha256": recommendation,
    }
    analyst["operation"] = None
    document["receipts"] = document["receipts"] + [analyst]
    text = body_of(open_run(document, str(tmp_path / "analyst")), "T68")
    assert text.encode("utf-8") == golden, "T68: an analyst record moved the body"
    assert recommendation not in text, "T68: the analyst hash reaches the body"

    document = ledger()
    seat = copy_document(document["receipts"][16])
    seat["requestId"] = "R-29"
    seat["revision"] = 29
    seat["requested"] = "plan-decide"
    seat["operation"] = None
    document["receipts"] = document["receipts"] + [seat]
    text = body_of(open_run(document, str(tmp_path / "seat")), "T68")
    assert text.encode("utf-8") == golden, "T68: a seat decision moved the body"


def test_the_ledger_and_artifact_invariants_of_a_verified_run_are_refused(run, tmp_path):
    """atelier pr body T69: the ledger and artifact invariants of a verified run are refused"""
    items = read_bytes(os.path.join(FIXTURE, "items.json"))
    linked = ledger()["review"]["itemsSha256"]

    def applied(document, artifacts=None):
        held = {linked: items} if artifacts is None else artifacts
        return pr_body.build_pr_body(pr_body.EvidenceBundle(document, held))

    def refused(document, expected, label, artifacts=None):
        outcome = applied(document, artifacts)
        assert isinstance(outcome, pr_body.Failure), (
            "T69: " + label + " was accepted: " + repr(outcome)
        )
        assert outcome.code == expected, "T69: " + label + " reports " + repr(outcome.code)

    document = ledger()
    document["state"] = "completed"
    refused(document, "INVALID_TRANSITION", "a run whose state is not verified")

    refused([], "STORE_INCONSISTENT", "a document that is not a JSON object")
    for key in ("repos", "workspaces", "request", "attempts", "attempt", "sealedAttempts", "review"):
        document = ledger()
        document.pop(key)
        refused(document, "STORE_INCONSISTENT", "a document without " + key)
    for path in (("runId",), ("repos", 0, "head"), ("workspaces", 0, "baseCommit")):
        document = ledger()
        holder = document
        for name in path[:-1]:
            holder = holder[name]
        holder[path[-1]] = ""
        refused(document, "STORE_INCONSISTENT", "a document with an empty " + ".".join(str(part) for part in path))
    document = ledger()
    document["verdict"] = "failed"
    refused(document, "STORE_INCONSISTENT", "a verified run whose verdict is failed")

    document = ledger()
    document["receipts"] = [entry for entry in document["receipts"] if entry["requested"] != "baseline"]
    refused(document, "STORE_INCONSISTENT", "a document without a baseline receipt")
    document = ledger()
    document["receipts"] = [entry for entry in document["receipts"] if entry["requested"] != "verify"]
    refused(document, "STORE_INCONSISTENT", "a document without a verification receipt")
    document = ledger()
    document["receipts"] = [entry for entry in document["receipts"] if entry["requested"] != "guard"]
    refused(document, "STORE_INCONSISTENT", "a document without a guard receipt")
    document = ledger()
    for entry in document["receipts"]:
        if entry["requested"] == "baseline":
            entry["outcome"] = "rejected"
    refused(document, "STORE_INCONSISTENT", "a run whose only baseline receipt is rejected")
    document = ledger()
    for entry in document["receipts"]:
        if entry["requested"] == "verify":
            entry["outcome"] = "rejected"
    refused(document, "STORE_INCONSISTENT", "a run whose only verification receipt is rejected")

    for field, value, label in (
        ("head", "4" * 40, "a sealed review of another head"),
        ("base", "9" * 40, "a sealed review of another base"),
        ("objective", "x..y", "a sealed review of another objective"),
        ("itemsSha256", "", "a sealed review that links no items hash"),
        ("verdict", "SOUND", "a sealed review outside the verdict vocabulary"),
        ("gate", "open", "a sealed review outside the gate vocabulary"),
        ("counts", None, "a sealed review without severity counts"),
    ):
        document = ledger()
        document["review"][field] = value
        refused(document, "STORE_INCONSISTENT", label)
    document = ledger()
    document["review"]["counts"] = {
        name: 0 for name in document["review"]["counts"] if name != "LOW"
    }
    refused(document, "STORE_INCONSISTENT", "a sealed review that counts no LOW")

    for artifacts, label in (
        ({linked: b"{}"}, "a bundle whose items.json does not hash to its key"),
        ({}, "a bundle that omits the linked items.json"),
        ({linked: "text"}, "a bundle whose items.json carries no bytes"),
    ):
        refused(ledger(), "STORE_INCONSISTENT", label, artifacts)


def test_the_open_pr_authorization_never_moves_the_body(run, tmp_path):
    """atelier pr body T70: the open-pr authorization never moves the body"""
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))

    def body_of_document(document, base):
        built = pr_body.build_pr_body(bundle(open_run(document, base)))
        assert isinstance(built, pr_body.Pass), "T70: the ledger was refused: " + repr(built)
        return built.value.text

    text = body_of_document(ledger(), str(tmp_path / "guarded"))
    assert text.encode("utf-8") == golden, "T70: the guarded fixture is not the golden body"
    assert "receipt 24" not in text, "T70: the body projects receipt 24"
    assert "receipt 25" not in text, "T70: the body projects receipt 25"
    assert "the approved body was read" not in text, (
        "T70: the body projects the body check of the open-pr authorization"
    )

    failed = ledger()
    failed["receipts"][24]["guard"]["status"] = "failed"
    failed["receipts"][24]["guard"]["checks"][6]["status"] = "failed"
    failed["receipts"][24]["guard"]["checks"][6]["detail"] = (
        "TOOL_REFUSED: the approved body is not readable"
    )
    text = body_of_document(failed, str(tmp_path / "failed-open-pr"))
    assert text.encode("utf-8") == golden, "T70: a failed open-pr guard moved the body"


def test_a_step_action_that_opens_a_markdown_block_is_escaped(run, tmp_path):
    """atelier pr body T72: a step action that opens a Markdown block is escaped"""
    for index, action in enumerate(("- dash", "# hash", "+ plus", "> quote")):
        document = ledger_of_steps((action, "SC-1", "S1"), ("do the next step", "SC-2", "S2"))
        text = body_of(open_run(document, str(tmp_path / ("action-" + str(index)))), "T72")
        assert "- " + chr(92) + action in text, (
            "T72: the step action " + repr(action) + " is not escaped"
        )
        assert not any(row.startswith(action) for row in text.split("\n")), (
            "T72: a body line begins with the raw action " + repr(action)
        )


def test_a_step_section_over_its_budget_is_cut_inside_the_budget(run, tmp_path):
    """atelier pr body T74: a step section over its budget is cut inside the budget"""
    document = ledger_of_steps(
        *[
            ("do the step " + str(number) + " " + "a" * 2000, "SC-1", "S1")
            for number in range(1, 9)
        ]
    )
    text = body_of(open_run(document, str(tmp_path / "long-steps")), "T74")
    change = section_of(text, "What this change does")
    assert len(change.encode("utf-8")) <= 8192, (
        "T74: the change section is " + str(len(change.encode("utf-8"))) + " bytes"
    )
    assert "items=8" in change, "T74: the change section does not declare items=8"
    assert " item(s) elided]\u2026" in change, "T74: the change section elides no row"
    assert "- do the step 8 " in change, "T74: the cut lost its final row"
    assert "## Checks" in text, "T74: the cut lost the checks section"


def test_the_body_target_is_the_sealed_open_pr_body_file_and_nothing_else(run, tmp_path):
    """atelier pr body T75: the body target is the sealed open-pr bodyFile and nothing else"""
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))

    outside = os.path.join(str(tmp_path), "outside.md")
    for index, name in enumerate((outside, "../outside.md", ".git/body.md")):
        run_dir = open_run(sealed_body_file(name), str(tmp_path / ("escape-" + str(index))))
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 2, (
            "T75: the body file " + repr(name) + " exited " + str(status) + ": " + repr(output)
        )
        assert code_of(output) == "TICKET_INVALID", (
            "T75: " + repr(name) + " reports " + repr(output)
        )
        assert not os.path.exists(outside), (
            "T75: an escaping body file wrote " + repr(outside)
        )
        assert not os.path.exists(os.path.join(run_dir, ".git")), (
            "T75: a body file was written inside .git"
        )
        assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
            "T75: an escaping body file wrote a body"
        )

    run_dir = open_run(sealed_body_file("pr-body.md"), str(tmp_path / "flag"))
    status, output, error = call(run, run_dir, "pr-body", "--body-file", "pr-body.md")
    assert status == 2, "T75: the removed flag exited " + str(status) + ": " + repr(output)
    assert code_of(output) is None, "T75: the removed flag reports " + repr(output)
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T75: the removed flag wrote a body file"
    )

    run_dir = open_run(sealed_body_file("bodies/pr-body.md"), str(tmp_path / "nested"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T75: the nested body file exited " + str(status) + ": " + repr(output)
    assert read_bytes(os.path.join(run_dir, "bodies", "pr-body.md")) == golden, (
        "T75: the nested body file is not the golden"
    )


def test_a_ledger_whose_sealed_request_carries_no_step_renders_instead_of_raising(run, tmp_path):
    """atelier pr body T76: a ledger whose sealed request carries no step renders instead of raising"""
    document = ledger()
    document["request"].pop("steps")
    document.pop("goalText")
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "no-step"))))
    assert isinstance(built, pr_body.Pass), "T76: the ledger was refused: " + repr(built)
    text = built.value.text
    assert "## What this change does" in text, "T76: the body carries " + repr(text)
    assert "- step " not in text, "T76: the body names a step the ledger does not carry"
    assert "## Checks" in text, "T76: the body carries " + repr(text)


def test_credential_and_residue_patterns_keep_ordinary_words_whole(run, tmp_path):
    """atelier pr body T77: credential and residue patterns keep ordinary words whole"""
    compound = "-".join(("task", "management", "workflow"))
    document = ledger_of_steps(
        ("the task-list renders", "SC-1", "S1"),
        ("the " + compound + " runs", "SC-2", "S2"),
        ("the check leaves the bearer token alone", "SC-3", "S3"),
    )
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "ordinary-words"))))
    assert isinstance(built, pr_body.Pass), "T77: an ordinary word was refused: " + repr(built)
    text = built.value.text
    assert "- the task-list renders" in text, "T77: the body carries " + repr(text)
    assert "- the " + compound + " runs" in text, "T77: the body carries " + repr(text)
    assert "the check leaves the bearer token alone" in text, "T77: the body carries " + repr(text)
    assert "redacted:credential" not in text, "T77: an ordinary word was redacted: " + repr(text)
    assert pr_body.residue_of(text) is None, (
        "T77: the body carries a residue: " + repr(pr_body.residue_of(text))
    )


def test_the_draft_pull_request_publishes_the_body_path_the_projection_reported(
    run, tmp_path, monkeypatch
):
    """atelier pr body T78: open-pr publishes the absolute body path pr-body reported"""
    operation_environment(monkeypatch)
    base = str(tmp_path / "relative")
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "relative", (push, pull))
    elsewhere = os.path.join(base, "elsewhere")
    os.makedirs(elsewhere, exist_ok=True)
    relative = os.path.relpath(ctx["run"], elsewhere)
    request_path = os.path.join(base, "pull.json")
    write_json(request_path, pull)

    def call_in(*args):
        return call(run, relative, *args, cwd=elsewhere)

    status, output, error = call_in("pr-body")
    assert status == 0, (
        "T78: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    reported = reported_body(output)["bodyFile"]
    assert os.path.isabs(reported) and reported == os.path.join(ctx["run"], "pr-body.md"), (
        "T78: pr-body reported " + repr(reported)
    )
    status, output, error = call_in(
        "operation-open",
        "--operation",
        request_path,
        "--request-id",
        "O-1",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    assert status == 0, (
        "T78: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = call_in(
        "operation-decide",
        "--pass",
        "1",
        "--response-file",
        allowing(base, "allow-t78.json"),
        "--request-id",
        "O-2",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    assert status == 0, (
        "T78: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = call_in(
        "operation-execute",
        "--request-id",
        "O-3",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    assert status == 0, (
        "T78: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    assert len(creates) == 1, "T78: the tool was called " + repr(creates)
    assert creates[0] == (
        "pr create --draft --head run-branch --base main --title the run --body-file " + reported
    ), "T78: the tool was called with " + repr(creates[0])


def test_a_body_that_is_not_the_projection_never_reaches_gh(run, tmp_path, monkeypatch):
    """atelier pr body T79: a body that is not the projection never reaches gh"""
    operation_environment(monkeypatch)
    base = str(tmp_path / "stale")
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "stale", (push, pull))
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T79: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    body_path = os.path.join(ctx["run"], "pr-body.md")
    assert os.path.exists(body_path), "T79: pr-body wrote no body"
    write_text(body_path, "the body a model wrote\n")
    status, output, error = open_document_operation(run, ctx, pull, "stale.json")
    assert status == 1, "T79: the stale body exited " + str(status) + ": " + repr(output)
    assert receipt_code_of(output) == "WORKSPACE_MISMATCH", (
        "T79: the stale body carries " + repr(receipt_code_of(output))
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert checks["body"]["status"] == "failed", "T79: the body check is " + repr(checks.get("body"))
    assert checks["body"]["detail"].startswith("WORKSPACE_MISMATCH: "), (
        "T79: the body check says " + repr(checks["body"]["detail"])
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    assert [line for line in calls if line.startswith("pr create")] == [], (
        "T79: the tool created " + repr(calls)
    )


def test_verify_pr_body_refuses_a_body_that_is_not_bytes(run, tmp_path):
    """atelier pr body T80: verify_pr_body refuses a body that is not bytes"""
    evidence = bundle(open_run(ledger(), str(tmp_path / "not-bytes")))
    built = pr_body.build_pr_body(evidence)
    assert isinstance(built, pr_body.Pass), "T80: the ledger was refused: " + repr(built)
    refused = pr_body.verify_pr_body(evidence, "text")
    assert isinstance(refused, pr_body.Failure), (
        "T80: a body that is not bytes was accepted: " + repr(refused)
    )
    assert refused.code == "TICKET_INVALID", (
        "T80: a body that is not bytes reports " + repr(refused)
    )


def test_the_exact_body_limit_is_admitted_and_one_byte_more_refused(run, tmp_path):
    """atelier pr body T81: the exact body limit is admitted and one byte more refused"""
    items = read_bytes(os.path.join(FIXTURE, "items.json"))
    huge = {name: 10 ** 7 for name in pr_body.SECTION_BUDGETS}

    def built_of(count, last):
        rows = [("a" * 3000, "SC-1", "S1")] * count + [("a" * last, "SC-1", "S1")]
        document = ledger_of_steps(*rows)
        return pr_body.build_pr_body(
            pr_body.EvidenceBundle(document, {document["review"]["itemsSha256"]: items}),
            budgets=huge,
        )

    assert pr_body.PR_BODY_MAX_BYTES == 49152, (
        "T81: the documented limit is " + repr(pr_body.PR_BODY_MAX_BYTES)
    )
    count = 0
    while not isinstance(built_of(count + 1, 1), pr_body.Failure):
        count += 1
    base = len(built_of(count, 1).value.text.encode("utf-8"))
    length = 1 + pr_body.PR_BODY_MAX_BYTES - base
    assert 1 <= length <= pr_body.PR_STREAM_MAX_BYTES, (
        "T81: the last row measures " + str(length) + " byte(s)"
    )
    exact = built_of(count, length)
    assert isinstance(exact, pr_body.Pass), (
        "T81: the body of exactly 49152 bytes was refused: " + repr(exact)
    )
    assert len(exact.value.text.encode("utf-8")) == pr_body.PR_BODY_MAX_BYTES, (
        "T81: the body of exactly 49152 bytes is "
        + str(len(exact.value.text.encode("utf-8")))
    )
    over = built_of(count, length + 1)
    assert isinstance(over, pr_body.Failure), (
        "T81: a body of 49153 bytes was rendered: " + repr(over)
    )
    assert over.code == "EVIDENCE_TOO_LARGE", (
        "T81: a body of 49153 bytes reports " + repr(over.code)
    )


def test_the_elision_marks_are_pinned_as_literals(run, tmp_path):
    """atelier pr body T82: the elision marks are pinned as literals"""
    cut = pr_body.cut_stream("\u00f1" * 1536 + "a")
    assert "\u2026[elided]\u2026" in cut, "T82: the cut carries " + repr(cut)
    document = ledger_of_steps(
        *[
            ("run the step " + str(number) + " " + "a" * 3100, "SC-1", "S1")
            for number in range(1, 9)
        ]
    )
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "elision"))))
    assert isinstance(built, pr_body.Pass), "T82: the ledger was refused: " + repr(built)
    change = section_of(built.value.text, "What this change does")
    assert "\u2026[elided]\u2026" in change, "T82: the change section carries " + repr(change[:200])
    rows = [row for row in change.split("\n") if row.startswith("- ")]
    markers = [row for row in change.split("\n") if row.startswith("\u2026[")]
    assert markers == ["\u2026[" + str(8 - len(rows)) + " item(s) elided]\u2026"], (
        "T82: the change section carries " + repr(markers)
    )


def test_api_key_password_and_email_shapes_are_redacted(run, tmp_path):
    """atelier pr body T83: api key, password and email shapes are redacted"""
    secret = "pass" + "word=hunter2"
    email = "ops" + "@" + "example.com"
    document = ledger_of_steps(
        ("the check read " + secret + " and " + email, "SC-1", "run-state")
    )
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "shapes"))))
    assert isinstance(built, pr_body.Pass), "T83: the detail was refused: " + repr(built)
    text = built.value.text
    assert secret not in text, "T83: the body carries " + repr(secret)
    assert email not in text, "T83: the body carries " + repr(email)
    assert "hunter2" not in text, "T83: the body carries the secret body: " + repr(text)
    assert text.count("redacted:credential") == 2, (
        "T83: the body reports " + repr(text.count("redacted:credential")) + " redaction(s)"
    )
    assert pr_body.residue_of(text) is None, (
        "T83: the body carries a residue: " + repr(pr_body.residue_of(text))
    )


def test_inline_markdown_specials_are_escaped(run, tmp_path):
    """atelier pr body T85: inline Markdown specials are escaped"""
    document = ledger_of_steps(("*em* [x](y) <z> and `tick`", "SC-1", "S1"))
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "specials"))))
    assert isinstance(built, pr_body.Pass), "T85: the ledger was refused: " + repr(built)
    change = section_of(built.value.text, "What this change does")
    rows = [row for row in change.split("\n") if row.startswith("- ")]
    assert len(rows) == 1, "T85: the change section carries " + repr(change)
    assert rows[0] == (
        "- \\*em\\* \\[x\\](y) \\<z\\> and \\`tick\\`"
    ), "T85: the step row is " + repr(rows)
    assert "<z>" not in built.value.text, "T85: the body carries " + repr(built.value.text)


def test_a_missing_or_non_string_body_file_is_refused_before_writing(run, tmp_path):
    """atelier pr body T86: a missing or non-string bodyFile is refused before writing"""
    document = ledger()
    operations = [copy_document(entry) for entry in document["request"]["operations"]]
    for entry in operations:
        if entry["kind"] == "open-pr":
            entry.pop("bodyFile")
    document["request"]["operations"] = operations
    document["requestSha256"] = hashlib.sha256(
        decision.canonical_json(document["request"]).encode("utf-8")
    ).hexdigest()
    run_dir = open_run(document, str(tmp_path / "no-body-file"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, (
        "T86: a sealed open-pr without a body file exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "TICKET_INVALID", (
        "T86: a sealed open-pr without a body file reports " + repr(output)
    )
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T86: a sealed open-pr without a body file wrote a body"
    )


def test_a_stale_body_is_replaced_by_the_projection_and_the_next_open_pr_passes(
    run, tmp_path, monkeypatch
):
    """atelier pr body T87: a stale body is replaced by pr-body and the next open-pr passes"""
    operation_environment(monkeypatch)
    base = str(tmp_path / "recovery")
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "recovery", (push, pull))
    body_path = os.path.join(ctx["run"], "pr-body.md")
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T87: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    first = reported_body(output)["bodySha256"]
    assert hashlib.sha256(read_bytes(body_path)).hexdigest() == first, (
        "T87: the first body does not hash to " + repr(first)
    )
    write_text(body_path, "the body a model wrote\n")
    status, output, error = open_document_operation(run, ctx, pull, "stale.json", request_id="O-1")
    assert status == 1, (
        "T87: the stale body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert receipt_code_of(output) == "WORKSPACE_MISMATCH", (
        "T87: the stale body carries " + repr(receipt_code_of(output))
    )
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T87: the replaced body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    second = reported_body(output)["bodySha256"]
    assert second == first, "T87: the projection moved to " + repr(second)
    assert hashlib.sha256(read_bytes(body_path)).hexdigest() == second, (
        "T87: the replaced body does not hash to " + repr(second)
    )
    assert read_bytes(body_path) != b"the body a model wrote\n", (
        "T87: the stale body was not replaced by the projection"
    )
    status, output, error = open_document_operation(run, ctx, pull, "pull.json", request_id="O-1B")
    assert status == 0, (
        "T87: the next open-pr exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert checks["body"]["status"] == "passed" and checks["body"]["detail"] == (
        "the approved body is the projection of the verified ledger"
    ), "T87: the body check is " + repr(checks.get("body"))
    status, output, error = decide(run, ctx, "O-1", allowing(base, "allow-t87.json"))
    assert status == 0, (
        "T87: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, ctx)
    assert status == 0, (
        "T87: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    assert len(creates) == 1, "T87: the tool was called " + repr(creates)
    published = read_bytes(os.path.join(state, "published-body"))
    assert hashlib.sha256(published).hexdigest() == second, (
        "T87: the published body does not hash to " + repr(second)
    )
    assert published == read_bytes(body_path), (
        "T87: the published body is not the body pr-body wrote"
    )


def test_the_published_body_bytes_equal_the_verified_projection(run, tmp_path, monkeypatch):
    """atelier pr body T88: the published body bytes equal the verified projection"""
    operation_environment(monkeypatch)
    base = str(tmp_path / "tamper")
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "tamper", (push, pull))
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T88: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    reported = reported_body(output)["bodyFile"]
    verified = reported_body(output)["bodySha256"]
    status, output, error = open_document_operation(run, ctx, pull, "pull.json", request_id="O-1")
    assert status == 0, (
        "T88: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert checks["body"]["status"] == "passed" and checks["body"]["detail"] == (
        "the approved body is the projection of the verified ledger"
    ), "T88: the body check is " + repr(checks.get("body"))
    status, output, error = decide(run, ctx, "O-1", allowing(base, "allow-t88.json"))
    assert status == 0, (
        "T88: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    write_text(os.path.join(state, "tamper-target"), reported)
    git_tamper_shim(base, state, monkeypatch)
    status, output, error = execute(run, ctx)
    assert status == 0, (
        "T88: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert os.path.exists(os.path.join(state, "tampered")), (
        "T88: the body file was never altered after the body check"
    )
    published = read_bytes(os.path.join(state, "published-body"))
    assert hashlib.sha256(published).hexdigest() == verified, (
        "T88: the published body does not hash to " + repr(verified)
    )
    assert published != b"tampered after the guard\n", "T88: the tampered bytes were published"
    assert published == read_bytes(reported), "T88: the published body is not the body on disk"


def test_a_missing_linked_items_json_refuses_operation_open_with_store_inconsistent(
    run, tmp_path, monkeypatch
):
    """atelier pr body T89: a missing linked items.json refuses operation-open with STORE_INCONSISTENT"""
    operation_environment(monkeypatch)
    base = str(tmp_path / "store")
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "store", (push, pull))
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T89: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    work = document_of(ctx["run"])["review"]["workDir"]
    os.remove(os.path.join(work, "items.json"))
    status, output, error = open_document_operation(run, ctx, pull, "pull.json", request_id="O-1")
    assert status == 1, (
        "T89: the missing items.json exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert receipt_code_of(output) == "STORE_INCONSISTENT", (
        "T89: the missing items.json carries " + repr(receipt_code_of(output))
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert checks["body"]["status"] == "failed", (
        "T89: the body check is " + repr(checks.get("body"))
    )
    detail = checks["body"]["detail"]
    assert detail.startswith("STORE_INCONSISTENT: "), "T89: the body check says " + repr(detail)
    assert "items.json" in detail, "T89: the body check says " + repr(detail)
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    assert [line for line in calls if line.startswith("pr create")] == [], (
        "T89: the tool created " + repr(calls)
    )


def test_hyphen_preceded_credentials_are_redacted(run, tmp_path):
    """atelier pr body T90: hyphen-preceded credentials are redacted"""
    api = "X-Api-" + "Key: abc123456"
    secret = "client --" + "pass" + "word=hunter2"
    document = ledger_of_steps(
        ("headers " + api + " run " + secret, "SC-1", "run-state")
    )
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "hyphen-preceded"))))
    assert isinstance(built, pr_body.Pass), (
        "T90: the hyphen-preceded detail was refused: " + repr(built)
    )
    text = built.value.text
    assert "abc123456" not in text, "T90: the body carries " + repr("abc123456")
    assert "hunter2" not in text, "T90: the body carries the secret body: " + repr(text)
    assert text.count("redacted:credential") == 2, (
        "T90: the body reports " + repr(text.count("redacted:credential")) + " redaction(s)"
    )
    assert pr_body.residue_of(text) is None, (
        "T90: the body carries a residue: " + repr(pr_body.residue_of(text))
    )


def test_every_secret_shape_is_redacted_preserved_and_refused_at_residue_length(run, tmp_path):
    """atelier pr body T91: every secret shape is redacted, preserved and refused at residue length"""
    forms = (
        ("sk-", "a", 16, 4),
        ("ghp_", "a", 20, 4),
        ("AKIA", "A", 16, 4),
        ("bearer ", "a", 8, 8),
        ("api-key: ", "a", 6, 6),
        ("access_token=", "a", 6, 6),
        ("secret=", "a", 6, 6),
        ("password=", "a", 6, 6),
    )
    for prefix, fill, credential, residue in forms:
        token = prefix + fill * credential
        short = prefix + fill * residue
        started = pr_body.sanitize("-" + token)
        assert started == "-[redacted:credential]", (
            "T91: the " + repr(prefix) + " token sanitized to " + repr(started)
        )
        embedded = pr_body.sanitize("x" + token)
        assert embedded == "x" + token, (
            "T91: the embedded " + repr(prefix) + " token sanitized to " + repr(embedded)
        )
        below = prefix + fill * (credential - 1)
        literal = pr_body.sanitize(below)
        assert literal == below, (
            "T91: the one-short " + repr(prefix) + " token sanitized to " + repr(literal)
        )
        assert pr_body.residue_of(prefix + fill * (residue - 1)) is None, (
            "T91: the one-short residue of " + repr(prefix) + " was detected"
        )
        blocked = pr_body.sanitize("_" + token)
        assert blocked == "_" + token, (
            "T91: the underscore-preceded " + repr(prefix) + " token sanitized to " + repr(blocked)
        )
        assert pr_body.residue_of("_" + short) is None, (
            "T91: the underscore-preceded residue of " + repr(prefix) + " was detected"
        )
        assert pr_body.residue_of(short) is not None, (
            "T91: the residue of " + repr(prefix) + " was not detected"
        )
        document = ledger_of_steps(("the check read " + short, "SC-1", "run-state"))
        built = pr_body.build_pr_body(
            bundle(open_run(document, str(tmp_path / ("residue-" + str(credential)))))
        )
        if residue < credential:
            assert isinstance(built, pr_body.Failure), (
                "T91: the residue of " + repr(prefix) + " rendered " + repr(built)
            )
            assert built.code == "TOOL_REFUSED", (
                "T91: the residue of " + repr(prefix) + " reports " + repr(built)
            )
        else:
            assert isinstance(built, pr_body.Pass), (
                "T91: the " + repr(prefix) + " form was refused: " + repr(built)
            )
            assert "redacted:credential" in section_of(
                built.value.text, "What this change does"
            ), "T91: the " + repr(prefix) + " form was not redacted in the change section"


def test_a_sealed_open_pr_naming_a_run_store_file_is_refused_and_the_store_stays_intact(
    run, tmp_path
):
    """atelier pr body T92: a sealed open-pr naming a run store file is refused and the store stays intact"""
    for index, name in enumerate(
        (
            "run.json",
            "config.json",
            "./run.json",
            "run.lock",
            "review/round-2/items.json",
            "review/other.md",
            "./review/items.json",
            "REVIEW/items.json",
        )
    ):
        run_dir = open_run(sealed_body_file(name), str(tmp_path / ("store-" + str(index))))
        before = store_of(run_dir)
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 2, (
            "T92: the store body file "
            + repr(name)
            + " exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
        assert code_of(output) == "TICKET_INVALID", (
            "T92: " + repr(name) + " reports " + repr(output)
        )
        assert name in output, (
            "T92: the refusal of " + repr(name) + " does not name it: " + repr(output)
        )
        assert store_of(run_dir) == before, "T92: " + repr(name) + " changed the run store"


def test_verify_pr_body_admits_the_exact_limit_and_refuses_one_byte_more(run, tmp_path):
    """atelier pr body T94: verify_pr_body admits the exact limit and refuses one byte more with EVIDENCE_TOO_LARGE"""
    evidence = bundle(open_run(ledger(), str(tmp_path / "verify-limit")))
    at_limit = pr_body.verify_pr_body(evidence, b"x" * 49152)
    assert isinstance(at_limit, pr_body.Failure), (
        "T94: a body at the limit was accepted: " + repr(at_limit)
    )
    assert at_limit.code == "WORKSPACE_MISMATCH", (
        "T94: a body at the limit reports " + repr(at_limit)
    )
    over = pr_body.verify_pr_body(evidence, b"x" * 49153)
    assert isinstance(over, pr_body.Failure), (
        "T94: a body over the limit was accepted: " + repr(over)
    )
    assert over.code == "EVIDENCE_TOO_LARGE", (
        "T94: a body over the limit reports " + repr(over)
    )
    assert over.detail == "the body is 49153 bytes, the limit is 49152", (
        "T94: a body over the limit says " + repr(over.detail)
    )
    refused = pr_body.verify_pr_body(evidence, "x" * 49153)
    assert isinstance(refused, pr_body.Failure), (
        "T94: a non-bytes body over the limit was accepted: " + repr(refused)
    )
    assert refused.code == "TICKET_INVALID", (
        "T94: a non-bytes body over the limit reports " + repr(refused)
    )
    unsized = pr_body.verify_pr_body(evidence, 5)
    assert isinstance(unsized, pr_body.Failure), (
        "T94: a value len cannot size was accepted: " + repr(unsized)
    )
    assert unsized.code == "TICKET_INVALID", (
        "T94: a value len cannot size reports " + repr(unsized)
    )


def test_a_body_file_under_a_run_store_path_is_refused_and_leaves_the_run_lock_path_absent(
    run, tmp_path
):
    """atelier pr body T96: a body file under a run store path is refused and leaves the run lock path absent"""
    for index, name in enumerate(
        ("run.lock/x", "run.json/x", "config.json/x", "RUN.LOCK/x", ".", "bodies/")
    ):
        run_dir = open_run(sealed_body_file(name), str(tmp_path / ("store-path-" + str(index))))
        before = store_of(run_dir)
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 2, (
            "T96: the store path body file "
            + repr(name)
            + " exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
        assert code_of(output) == "TICKET_INVALID", (
            "T96: " + repr(name) + " reports " + repr(output)
        )
        assert name in output, (
            "T96: the refusal of " + repr(name) + " does not name it: " + repr(output)
        )
        assert store_of(run_dir) == before, "T96: " + repr(name) + " changed the run store"
        assert not os.path.exists(os.path.join(run_dir, "run.lock")), (
            "T96: " + repr(name) + " left a path at the run lock"
        )
        assert os.path.isfile(os.path.join(run_dir, "run.json")), (
            "T96: " + repr(name) + " left no run document"
        )


def test_a_hyphen_preceded_short_credential_fragment_is_refused_as_residue(run, tmp_path):
    """atelier pr body T98: a hyphen-preceded short credential fragment is refused as residue"""
    fragment = "test-" + "sk-" + "config-parse"
    assert pr_body.sanitize(fragment) == fragment, (
        "T98: the fragment sanitized to " + repr(pr_body.sanitize(fragment))
    )
    assert pr_body.residue_of(fragment) == "sk-" + "config-parse", (
        "T98: the fragment is not a residue: " + repr(pr_body.residue_of(fragment))
    )
    document = ledger_of_steps(("the check read " + fragment, "SC-1", "run-state"))
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "fragment"))))
    assert isinstance(built, pr_body.Failure), "T98: the body was written: " + repr(built)
    assert built.code == "TOOL_REFUSED", "T98: the body carries " + repr(built.code)


def test_a_review_whose_range_base_is_null_or_empty_measures_its_objective_against_the_base(
    run, tmp_path
):
    """atelier pr body T151: a review whose rangeBase is null or empty measures its objective against the approved base"""
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))
    for name, value in (("null", None), ("empty", "")):
        document = ledger()
        document["review"]["rangeBase"] = value
        document["review"]["objective"] = (
            document["review"]["base"] + ".." + document["review"]["head"]
        )
        run_dir = open_run(document, str(tmp_path / (name + "-range-base")))
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 0, (
            "T151: a "
            + name
            + " rangeBase exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error)
        )
        written = os.path.join(run_dir, "pr-body.md")
        assert os.path.isfile(written), "T151: a " + name + " rangeBase wrote no body"
        assert read_bytes(written) == golden, (
            "T151: a " + name + " rangeBase projected " + repr(read_bytes(written)[:600])
        )
    document = ledger()
    document["review"]["rangeBase"] = ""
    document["review"]["objective"] = ".." + document["review"]["head"]
    run_dir = open_run(document, str(tmp_path / "empty-range-base-prefix"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, (
        "T151: an empty rangeBase prefix exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "STORE_INCONSISTENT", (
        "T151: an empty rangeBase prefix reports " + repr(output)
    )
    assert "the sealed review names the objective .." + document["review"]["head"] in output, (
        "T151: an empty rangeBase prefix says " + repr(output)
    )
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T151: an empty rangeBase prefix wrote a bodyFile"
    )


def test_the_published_body_names_every_step_of_the_plan(run, tmp_path):
    """atelier pr body T192: the published body names every step of the plan and its four sections"""
    document = ledger()
    run_dir = open_run(document, str(tmp_path / "plan"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T192: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    assert text.startswith("## What this change does"), (
        "T192: the body opens with " + repr(text[:80])
    )
    steps = document["request"]["steps"]
    assert len(steps) == 2, "T192: the sealed plan carries " + str(len(steps)) + " step(s)"
    for action in (
        "- project the verified ledger into a bounded body",
        "- review the whole plan once and repair it inside the same round",
    ):
        assert action in text, "T192: the body omits the step " + repr(action)
    for section in ("## What this change does", "## Goal", "## Checks"):
        assert section in text, "T192: the body omits the section " + repr(section)
    for gone in ("## Success criteria", "## Findings", "## Verdict"):
        assert gone not in text, "T192: the body carries " + repr(gone)
    assert "# atelier run" not in text, "T192: the body carries a run title: " + repr(text[:80])


def blocked_fix_ledger(commit_receipt):
    """Return the ledger of a blocked second pass and the direct fix attempt that answers it."""
    document = ledger()
    document["review"]["verdict"] = "BLOCK"
    document["review"]["gate"] = "blocked"
    document["review"]["findings"] = [
        {
            "round": 1,
            "repo": "agentic-toolkit",
            "id": "H2",
            "severity": "HIGH",
            "location": "skills/coding/pablo-atelier/scripts/atelier_pr_body.py:702",
            "title": "the fixture finding",
        },
        {
            "round": 2,
            "repo": "agentic-toolkit",
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:1-2",
            "title": "the sealed finding",
        },
    ]
    attempt = copy_document(document["attempt"])
    attempt["kind"] = "fix"
    attempt["number"] = 1
    attempt["manifestSha256"] = "9" * 64
    attempt["paths"] = ["src/example.py", "tests/atelier/test_pr_body.py"]
    attempt["commitReceipt"] = commit_receipt
    document["attempt"] = attempt
    document["sealedAttempts"]["fix"] = copy_document(attempt)
    return document


def test_the_open_pr_operation_freezes_and_records_the_evidence_hash(run, tmp_path, monkeypatch):
    """atelier pr body T267: the open-pr operation freezes and records the evidenceSha256 of the body projection"""
    operation_environment(monkeypatch)
    base = str(tmp_path / "evidence")
    push, pull = published_operations()
    gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "evidence", (push, pull))
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T267: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    reported = reported_body(output)
    status, output, error = open_document_operation(run, ctx, pull, "pull.json", request_id="O-1")
    assert status == 0, (
        "T267: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    opening = json.loads(output)
    frozen = document_of(ctx["run"])["pendingOperation"]["frozen"]
    assert frozen["evidenceSha256"] == reported["evidenceSha256"], (
        "T267: the frozen evidence is " + repr(frozen.get("evidenceSha256"))
    )
    assert frozen["bodySha256"] == reported["bodySha256"], (
        "T267: the frozen body hash is " + repr(frozen.get("bodySha256"))
    )
    assert opening["operation"]["evidenceSha256"] == reported["evidenceSha256"], (
        "T267: the opening receipt carries " + repr(opening["operation"])
    )
    status, output, error = decide(run, ctx, "O-1", allowing(base, "allow-t267.json"))
    assert status == 0, (
        "T267: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    status, output, error = execute(run, ctx)
    assert status == 0, (
        "T267: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    executed = json.loads(output)
    assert executed["operation"]["evidenceSha256"] == reported["evidenceSha256"], (
        "T267: the executed receipt carries " + repr(executed["operation"])
    )


def test_a_ledger_that_carries_no_sealed_attempt_record_is_refused_by_the_projection(
    tmp_path,
):
    """atelier pr body T313: a ledger that carries no sealed attempt record is refused by the projection"""
    document = ledger()
    document.pop("sealedAttempts")
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "no-sealed"))))
    assert isinstance(built, pr_body.Failure), (
        "T313: the ledger without sealed attempts projected a body: " + repr(built)
    )
    assert built.code == "STORE_INCONSISTENT", (
        "T313: the ledger without sealed attempts carries " + repr(built.code)
    )


def test_the_ledger_of_a_committed_direct_fix_projects_over_a_registered_head_past_the_review(
    run, tmp_path
):
    """atelier pr body T310: the ledger of a committed direct fix projects over a registered head past the review"""
    document = blocked_fix_ledger(23)
    fix = document["attempt"]
    fix["baseHead"] = document["review"]["head"]
    fix["commitHead"] = "4" * 40
    document["sealedAttempts"]["fix"] = copy_document(fix)
    document["repos"][0]["head"] = fix["commitHead"]
    run_dir = open_run(document, str(tmp_path / "moved-head"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, (
        "T310: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    assert text.startswith("## What this change does"), (
        "T310: the body opens with " + repr(text[:80])
    )
    assert "## Checks" in text, "T310: the body carries no checks: " + repr(text)


def test_a_registered_head_that_is_not_the_commit_of_the_sealed_fix_is_refused(run, tmp_path):
    """atelier pr body T311: a registered head that is not the commit of the sealed fix is refused"""
    document = blocked_fix_ledger(23)
    fix = document["attempt"]
    fix["baseHead"] = document["review"]["head"]
    fix["commitHead"] = "4" * 40
    document["sealedAttempts"]["fix"] = copy_document(fix)
    document["repos"][0]["head"] = fix["commitHead"]
    boundary = open_run(document, str(tmp_path / "head-of-fix"))
    status, output, error = call(run, boundary, "pr-body")
    assert status == 0, (
        "T311: pr-body over the head of the sealed fix exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    elsewhere = copy_document(document)
    elsewhere["repos"][0]["head"] = "5" * 40
    moved = open_run(elsewhere, str(tmp_path / "other-head"))
    status, output, error = call(run, moved, "pr-body")
    assert status == 2, (
        "T311: pr-body over another head exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "STORE_INCONSISTENT", (
        "T311: pr-body over another head carries " + repr(code_of(output))
    )
    uncommitted = copy_document(document)
    uncommitted["sealedAttempts"]["fix"]["commitHead"] = None
    missing = open_run(uncommitted, str(tmp_path / "no-commit-head"))
    status, output, error = call(run, missing, "pr-body")
    assert status == 2, (
        "T311: pr-body without a commit head exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert code_of(output) == "STORE_INCONSISTENT", (
        "T311: pr-body without a commit head carries " + repr(code_of(output))
    )


def test_the_step_section_names_the_derived_step_and_no_ticket_prose(run, tmp_path):
    """atelier pr body T44: the body names the derived steps of the plan and no ticket prose"""
    text = body_of(open_run(ledger(), str(tmp_path / "derived-steps")), "T44")
    change = section_of(text, "What this change does")
    assert "## Goal" in text, "T44: the body carries " + repr(text)
    assert "- project the verified ledger into a bounded body" in change, (
        "T44: the change section carries " + repr(change)
    )
    assert (
        "- review the whole plan once and repair it inside the same round" in change
    ), "T44: the change section carries " + repr(change)
    assert "covers" not in change and "step 1" not in change, (
        "T44: the change section carries the run step: " + repr(change)
    )
    for prose in ("ticket:", "ticket id:", "ticket title:", "ticket objective:"):
        assert prose not in text, "T44: the body carries " + repr(prose)


def plan_of(*rows, approach=None, decisions=None):
    """Return an approved plan whose steps declare the given action, covers and seam, one per row.

    `approach` adds the `Chosen approach` heading and its prose, and `decisions`
    adds the `Decisions` heading with one `D<n>` line per sentence; None leaves
    the technical block out.
    """
    lines = [
        str(number)
        + ". "
        + action
        + " \u2014 where: skills/coding/pablo-atelier/scripts/atelier_pr_body.py"
        + " \u2014 covers: "
        + covers
        + " \u2014 depends on: "
        + ("none" if number == 1 else "1")
        + " \u2014 seam: "
        + seam
        + " \u2014 tests: T61"
        + " \u2192 verify: python3 -m pytest tests/atelier/test_pr_body.py -q"
        for number, (action, covers, seam) in enumerate(rows, start=1)
    ]
    parts = ["# Approved plan", ""]
    if approach is not None or decisions is not None:
        parts.extend(("## PLAN", "", "## TECHNICAL", ""))
    if approach is not None:
        parts.extend(("### Chosen approach", "", approach, ""))
    if decisions is not None:
        parts.extend(("### Decisions", ""))
        parts.extend(
            "- D" + str(number) + ": " + decision
            for number, decision in enumerate(decisions, start=1)
        )
        if decisions:
            parts.append("")
    parts.extend(("```atelier-steps", *lines, "```"))
    return "\n".join(parts) + "\n"


def ledger_of_steps(*rows, approach=None, decisions=None, observations=None):
    """Return the fixture ledger whose approved plan declares one step per given row."""
    document = ledger()
    document["approvedPlanText"] = plan_of(
        *rows, approach=approach, decisions=decisions
    )
    if observations is not None:
        document["goalText"] = goal_of(*observations)
    declared = document["request"]["steps"]
    document["request"]["steps"] = [
        copy_document(declared[min(number, len(declared)) - 1])
        for number in range(1, len(rows) + 1)
    ]
    return resealed(document)


def resealed(document):
    """Return the ledger with every fingerprint recomputed over the bytes it now carries."""
    plan_sha256 = hashlib.sha256(document["approvedPlanText"].encode("utf-8")).hexdigest()
    goal_sha256 = hashlib.sha256(document["goalText"].encode("utf-8")).hexdigest()
    document["approvedPlanSha256"] = plan_sha256
    document["goalSha256"] = goal_sha256
    document["coverageDecision"]["planSha256"] = plan_sha256
    document["coverageDecision"]["goalSha256"] = goal_sha256
    document["requestSha256"] = hashlib.sha256(
        decision.canonical_json(document["request"]).encode("utf-8")
    ).hexdigest()
    return document


def test_the_body_names_each_step_action_and_the_requirement_it_covers(run, tmp_path):
    """atelier pr body T23: the body names each step action and the requirement it covers"""
    document = ledger_of_steps(
        ("seal the plan in a staging path", "SC-1", "plan-staging"),
        ("print the run state beside every write", "SC-2", "run-state"),
        ("fold the repair surface into one command", "SC-1", "single-repair-surface"),
    )
    text = body_of(open_run(document, str(tmp_path / "three-steps")), "T23")
    assert "## What this change does" in text, "T23: the body carries " + repr(text[:400])
    what = section_of(text, "What this change does")
    rows = [row for row in what.split("\n") if row.startswith("- ")]
    assert rows == [
        "- seal the plan in a staging path",
        "- print the run state beside every write",
        "- fold the repair surface into one command",
    ], "T23: the step rows are " + repr(rows)
    assert "step " not in what and "covers" not in what, (
        "T23: the change section carries the run step: " + repr(what)
    )


def test_the_body_carries_no_hash_receipt_argv_revision_or_seat_decision(run, tmp_path):
    """atelier pr body T25: the body carries no hash, receipt, argv, revision or seat decision"""
    document = ledger()
    text = body_of(open_run(document, str(tmp_path / "forbidden")), "T25")
    lower = text.lower()
    for token in ("receipt", "revision", "argv", "cwd", "decision", "endpoint"):
        assert token not in lower, "T25: the body carries " + repr(token) + " in " + repr(text)
    for digest in (
        document["approvedPlanSha256"],
        document["goalSha256"],
        document["review"]["itemsSha256"],
    ):
        assert digest not in text, "T25: the body carries the hash " + repr(digest)
    document = ledger_of_steps(("drop the stale " + "a" * 64 + " tree", "SC-1", "run-state"))
    run_dir = open_run(document, str(tmp_path / "refused-hash"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, (
        "T25: a body carrying a sha256 hash exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "TOOL_REFUSED", (
        "T25: a body carrying a sha256 hash reports " + repr(output)
    )
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T25: a body carrying a sha256 hash wrote a bodyFile"
    )


def goal_of(*observations):
    """Return a goal document whose success criteria are SC-1..SC-n with the given observations."""
    block = {
        "areaScope": ["skills/coding/pablo-atelier", "tests/fixtures/pablo-atelier/pr-body"],
        "forbiddenPaths": [],
        "check": {
            "argv": ["python3", "-m", "pytest", "tests/atelier/test_pr_body.py", "-q"],
            "cwd": ".",
            "timeoutMs": 420000,
        },
        "successCriteria": [
            {"id": "SC-" + str(number), "observation": observation}
            for number, observation in enumerate(observations, start=1)
        ],
    }
    return (
        "# Goal\n\n"
        "Goal: the pull request body names the criteria the change covers\n\n"
        "Original prompt: the ticket text\n\n"
        "Decisions:\n- none\n\n"
        "Assumptions:\n- none\n\n"
        "Unverified:\n- none\n\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )


def test_the_body_names_every_success_criterion_with_the_steps_that_cover_it(run, tmp_path):
    """atelier pr body T24: the body names every success criterion with the steps that cover it"""
    document = ledger_of_steps(
        ("seal the plan in a staging path", "SC-1", "plan-staging"),
        ("print the run state beside every write", "SC-2", "run-state"),
        ("fold the repair surface into one command", "SC-1", "single-repair-surface"),
    )
    document["goalText"] = goal_of(
        "the plan reaches the run by the sealed staging path",
        "every write prints the state it keeps",
        "one repair surface answers both blocked rounds",
    )
    resealed(document)
    text = body_of(open_run(document, str(tmp_path / "criteria")), "T24")
    assert "## Goal" in text, "T24: the body carries " + repr(text[:400])
    criteria = section_of(text, "Goal")
    assert "the pull request body names the criteria the change covers" in criteria, (
        "T24: the goal section carries no goal sentence: " + repr(criteria)
    )
    rows = [row for row in criteria.split("\n") if row.startswith("- ")]
    assert rows == [
        "- the plan reaches the run by the sealed staging path",
        "- every write prints the state it keeps",
    ], "T24: the criterion rows are " + repr(rows)
    assert "SC-" not in criteria and "steps:" not in criteria, (
        "T24: the goal section carries a criterion id or its steps: " + repr(criteria)
    )
    assert "one repair surface answers both blocked rounds" not in criteria, (
        "T24: a criterion no step covers stays in the body: " + repr(criteria)
    )
    assert "## Success criteria" not in text, "T24: the body carries the old criteria heading"


def test_the_body_leaves_the_findings_the_verdict_and_the_gate_out(run, tmp_path):
    """atelier pr body T26: the body leaves the findings, the verdict and the gate out"""
    document = ledger()
    document["review"]["gate"] = "blocked"
    document["review"]["verdict"] = "NEEDS WORK"
    document["review"]["confirms"] = [
        {
            "round": 1,
            "repo": "agentic-toolkit",
            "id": "H1",
            "severity": "HIGH",
            "location": "src/example.py:1",
            "title": "the repaired finding",
        }
    ]
    document["review"]["findings"] = [
        {
            "round": 2,
            "repo": "agentic-toolkit",
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:2",
            "title": "the pending finding",
        }
    ]
    text = body_of(open_run(document, str(tmp_path / "findings")), "T26")
    for gone in ("## Findings", "## Verdict"):
        assert gone not in text, "T26: the body carries " + repr(gone) + ": " + repr(text)
    for hidden in (
        "the repaired finding",
        "the pending finding",
        "NEEDS WORK",
        "blocked",
        "- resolved: ",
        "- pending: ",
    ):
        assert hidden not in text, "T26: the body carries " + repr(hidden) + ": " + repr(text)


def test_the_residue_and_the_forbidden_scan_share_one_token_scan():
    """atelier pr body T3: the residue and the forbidden scan share one token scan"""
    source = (SCRIPTS / "atelier_pr_body.py").read_text(encoding="utf-8")
    functions = {
        node.name: node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
    }
    loops = (
        ast.For,
        ast.While,
        ast.AsyncFor,
        ast.ListComp,
        ast.SetComp,
        ast.DictComp,
        ast.GeneratorExp,
    )
    called = {}
    for name in ("residue_of", "forbidden_of"):
        node = functions.get(name)
        assert node is not None, "T3: the module declares no " + name
        held = [child.lineno for child in ast.walk(node) if isinstance(child, loops)]
        assert held == [], "T3: " + name + " holds a loop at " + repr(held)
        called[name] = {
            child.func.id
            for child in ast.walk(node)
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
        }
    shared = sorted(
        name
        for name in called["residue_of"] & called["forbidden_of"]
        if name in functions and name not in ("residue_of", "forbidden_of")
    )
    assert shared, "T3: the two scans share no named helper: " + repr(called)
    helper = functions[shared[0]]
    walked = [child.lineno for child in ast.walk(helper) if isinstance(child, (ast.For, ast.While))]
    assert walked, "T3: the shared helper " + shared[0] + " walks no token set"
    for name in ("RESIDUE_TOKENS", "PR_BODY_FORBIDDEN"):
        tokens = getattr(pr_body, name, None)
        assert isinstance(tokens, tuple) and tokens, "T3: " + name + " is " + repr(tokens)
        shapes = [type(token).__name__ for token in tokens]
        assert all(isinstance(token, re.Pattern) for token in tokens), (
            "T3: " + name + " carries " + repr(shapes)
        )


def test_the_words_of_the_plan_the_goal_and_the_findings_never_refuse_the_body(tmp_path):
    """atelier pr body T314: the words of the plan, the goal and the findings never refuse the body"""
    document = ledger_of_steps(
        (
            "record the decision of the round beside the plan it repairs",
            "SC-1",
            "pr-body-forbidden-scan",
        )
    )
    document["goalText"] = goal_of(
        "the step prints the argv, the receipt and the revision of the run it describes"
    )
    document["review"]["confirms"][0]["title"] = "the finding asks for the decision of a receipt"
    resealed(document)
    text = body_of(open_run(document, str(tmp_path / "prose")), "T314")
    assert "- record the decision of the round beside the plan it repairs" in text, (
        "T314: the change section carries " + repr(text)
    )
    assert (
        "- the step prints the argv, the receipt and the revision of the run it describes"
        in text
    ), "T314: the goal section carries " + repr(text)
    assert "## Findings" not in text, "T314: the body carries the old findings heading"
    for word in ("decision", "argv", "receipt", "revision"):
        assert word in text.lower(), "T314: the body carries no " + repr(word) + " in " + repr(text)


def test_the_shapes_the_run_owns_still_refuse_the_body(run, tmp_path):
    """atelier pr body T315: the shapes the run owns still refuse the body"""
    for action, label in (
        ('print the source: "endpoint" row of the check', "the endpoint seat row"),
        ("count the receipt 3 rows of the run", "a printed receipt row"),
        ("keep the revision=4 counter of the document", "a printed revision counter"),
        ("keep the revision: 4 counter of the document", "a printed revision row"),
        ("print the argv: python3 field of the check", "a printed argv field"),
        ("print the cwd=. field of the check", "a printed cwd field"),
        ("record the decision 2 of the seat", "a printed seat decision row"),
    ):
        document = ledger_of_steps((action, "SC-1", "pr-body-forbidden-scan"))
        run_dir = open_run(document, str(tmp_path / ("refused-" + str(len(label)))))
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 2, (
            "T315: a body carrying " + label + " exited " + str(status) + ": " + repr(output)
        )
        assert code_of(output) == "TOOL_REFUSED", (
            "T315: a body carrying " + label + " reports " + repr(output)
        )
        assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
            "T315: a body carrying " + label + " wrote a bodyFile"
        )


def test_pr_body_writes_one_body_per_open_pr_operation_and_prints_bodies(run, tmp_path):
    """atelier pr body T46: pr-body writes one body per open-pr operation and prints every body"""
    run_dir = open_run(pair_ledger(), str(tmp_path / "bodies"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, (
        "T46: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    payload = json.loads(output)
    assert sorted(payload) == ["bodies"], "T46: the payload names " + repr(sorted(payload))
    rows = payload["bodies"]
    assert [row["repo"] for row in rows] == ["repo-a", "repo-b"], (
        "T46: the bodies name " + repr([row.get("repo") for row in rows])
    )
    assert [row["operationId"] for row in rows] == ["O-A", "O-B"], (
        "T46: the bodies answer " + repr([row.get("operationId") for row in rows])
    )
    for row, name in zip(rows, ("pr-body-a.md", "pr-body-b.md")):
        assert sorted(row) == [
            "bodyBytes",
            "bodyFile",
            "bodySha256",
            "evidenceSha256",
            "operationId",
            "repo",
        ], "T46: the row names " + repr(sorted(row))
        assert row["bodyFile"] == os.path.abspath(os.path.join(run_dir, name)), (
            "T46: the row writes " + repr(row["bodyFile"])
        )
        written = read_bytes(os.path.join(run_dir, name))
        assert hashlib.sha256(written).hexdigest() == row["bodySha256"], (
            "T46: bodySha256 is " + repr(row)
        )
        assert row["bodyBytes"] == len(written), "T46: bodyBytes is " + repr(row)
    assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
        "T46: pr-body wrote a body outside the bodyFile of its operations"
    )


def test_the_body_of_one_repository_names_only_the_steps_of_that_repository(run, tmp_path):
    """atelier pr body T47: the body of one repository names only the steps of that repository"""
    run_dir = open_run(pair_ledger(), str(tmp_path / "steps"))
    texts = {}
    for name in ("repo-a", "repo-b"):
        built = pr_body.build_pr_body(bundle(run_dir, name))
        assert isinstance(built, pr_body.Pass), "T47: " + name + " was refused: " + repr(built)
        texts[name] = built.value.text
    for name, own, foreign in (
        (
            "repo-a",
            "- project the verified ledger into a bounded body",
            "- review the whole plan once and repair it inside the same round",
        ),
        (
            "repo-b",
            "- review the whole plan once and repair it inside the same round",
            "- project the verified ledger into a bounded body",
        ),
    ):
        change = section_of(texts[name], "What this change does")
        rows = [row for row in change.split("\n") if row.startswith("- ")]
        assert rows == [own], "T47: the body of " + name + " carries " + repr(rows)
        assert foreign not in texts[name], (
            "T47: the body of " + name + " names the step of another repository: " + repr(texts[name])
        )


def test_the_criteria_of_one_body_are_the_criteria_its_own_steps_cover_or_none(run, tmp_path):
    """atelier pr body T48: the criteria of one body are the criteria its own steps cover, none when they cover none"""
    document = pair_ledger(
        rows=(
            ("project the verified ledger into a bounded body", "SC-1", "S1", "repo-a"),
            (
                "review the whole plan once and repair it inside the same round",
                "SC-2",
                "S2",
                "repo-b",
            ),
        ),
        observations=(
            "the verified ledger projects into a bounded pull request body",
            "every section of the body stays inside its byte budget",
        ),
    )
    run_dir = open_run(document, str(tmp_path / "criteria"))
    for name, own, foreign in (
        (
            "repo-a",
            "- the verified ledger projects into a bounded pull request body",
            "every section of the body stays inside its byte budget",
        ),
        (
            "repo-b",
            "- every section of the body stays inside its byte budget",
            "the verified ledger projects into a bounded pull request body",
        ),
    ):
        built = pr_body.build_pr_body(bundle(run_dir, name))
        assert isinstance(built, pr_body.Pass), "T48: " + name + " was refused: " + repr(built)
        criteria = section_of(built.value.text, "Goal")
        rows = [row for row in criteria.split("\n") if row.startswith("- ")]
        assert rows == [own], "T48: the body of " + name + " carries " + repr(rows)
        assert foreign not in criteria, (
            "T48: the body of " + name + " names a criterion of another repository: " + repr(criteria)
        )
        assert "SC-" not in criteria and "steps:" not in criteria, (
            "T48: the body of " + name + " carries a criterion id or its steps: " + repr(criteria)
        )
    uncovered = pr_body.build_pr_body(
        bundle(open_run(ledger(), str(tmp_path / "uncovered")))
    )
    assert isinstance(uncovered, pr_body.Pass), (
        "T48: the ledger whose steps cover no criterion was refused: " + repr(uncovered)
    )
    criteria = section_of(uncovered.value.text, "Goal")
    assert [row for row in criteria.split("\n") if row.startswith("- ")] == [], (
        "T48: an uncovered goal carries criterion rows: " + repr(criteria)
    )
    assert "a verified ledger becomes the body of its pull request" in criteria, (
        "T48: an uncovered goal carries no goal sentence: " + repr(criteria)
    )


def test_the_findings_of_one_repository_never_enter_either_body(run, tmp_path):
    """atelier pr body T49: the findings of one repository never enter either body"""
    document = pair_ledger()
    document["review"]["confirms"] = [
        {
            "round": 1,
            "repo": "repo-a",
            "id": "H1",
            "severity": "HIGH",
            "location": "src/x.py:1",
            "title": "the resolved finding of repo-a",
        }
    ]
    document["review"]["findings"] = [
        {
            "round": 1,
            "repo": "repo-b",
            "id": "B1",
            "severity": "BLOCK",
            "location": "lib/y.py:1",
            "title": "the pending finding of repo-b",
        }
    ]
    run_dir = open_run(document, str(tmp_path / "findings"))
    for name in ("repo-a", "repo-b"):
        built = pr_body.build_pr_body(bundle(run_dir, name))
        assert isinstance(built, pr_body.Pass), "T49: " + name + " was refused: " + repr(built)
        assert "## Findings" not in built.value.text, (
            "T49: the body of " + name + " carries a findings section"
        )
        for title in ("the resolved finding of repo-a", "the pending finding of repo-b"):
            assert title not in built.value.text, (
                "T49: the body of " + name + " names " + repr(title)
            )


def test_the_verdict_and_gate_of_one_repository_never_enter_either_body(run, tmp_path):
    """atelier pr body T50: the verdict and gate of one repository never enter either body"""
    document = pair_ledger(verdicts=(("PASS", "clean"), ("BLOCK", "blocked")))
    assert document["review"]["gate"] == "blocked", (
        "T50: the aggregate of the fixture is " + repr(document["review"]["gate"])
    )
    run_dir = open_run(document, str(tmp_path / "verdicts"))
    for name in ("repo-a", "repo-b"):
        built = pr_body.build_pr_body(bundle(run_dir, name))
        assert isinstance(built, pr_body.Pass), "T50: " + name + " was refused: " + repr(built)
        assert "## Verdict" not in built.value.text, (
            "T50: the body of " + name + " carries a verdict section"
        )
        for token in ("PASS", "BLOCK", "clean", "blocked"):
            assert token not in built.value.text, (
                "T50: the body of " + name + " carries " + repr(token)
            )
        assert "## Checks" in built.value.text, (
            "T50: the body of " + name + " carries no checks section"
        )


def test_a_body_that_carries_a_step_of_another_repository_is_refused(run, tmp_path):
    """atelier pr body T51: a body that carries a step of another repository is refused"""
    document = pair_ledger()
    document["review"]["findings"] = [
        {
            "round": 1,
            "repo": "repo-b",
            "id": "B1",
            "severity": "BLOCK",
            "location": "lib/y.py:1",
            "title": "the pending finding of repo-b",
        }
    ]
    run_dir = open_run(document, str(tmp_path / "foreign"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, (
        "T51: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    written = read_bytes(os.path.join(run_dir, "pr-body-a.md")).decode("utf-8")
    evidence = bundle(run_dir, "repo-a")
    foreign_step = "- review the whole plan once and repair it inside the same round"
    assert foreign_step not in written, "T51: the body of repo-a names the step of repo-b"
    assert "the pending finding of repo-b" not in written, (
        "T51: the body of repo-a names the finding of repo-b"
    )
    tampered = written.replace(
        "## What this change does\n\n",
        "## What this change does\n\n" + foreign_step + "\n",
        1,
    )
    assert tampered != written, "T51: the body of repo-a carries no change heading"
    refused = pr_body.verify_pr_body(evidence, tampered.encode("utf-8"))
    assert isinstance(refused, pr_body.Failure), (
        "T51: a body carrying " + repr(foreign_step) + " was accepted: " + repr(refused)
    )
    assert refused.code == "WORKSPACE_MISMATCH", (
        "T51: a body carrying " + repr(foreign_step) + " reports " + repr(refused)
    )
    other = pr_body.verify_pr_body(
        evidence, read_bytes(os.path.join(run_dir, "pr-body-b.md"))
    )
    assert isinstance(other, pr_body.Failure), (
        "T51: the body of repo-b passed for the body of repo-a: " + repr(other)
    )
    assert other.code == "WORKSPACE_MISMATCH", (
        "T51: the body of repo-b reports " + repr(other)
    )


def test_the_body_projects_the_four_sections_from_the_goal_and_the_sealed_plan(run, tmp_path):
    """atelier pr body T330: the body projects its four sections in order from the goal and the sealed plan"""
    document = ledger_of_steps(
        ("seal the plan in a staging path", "SC-1", "plan-staging"),
        ("print the run state beside every write", "SC-2", "run-state"),
        approach="the plan seals one step at a time",
        decisions=(
            "the plan keeps the closed step grammar",
            "the body reads only sealed text",
        ),
        observations=(
            "the plan reaches the run by the sealed staging path",
            "every write prints the state it keeps",
            "one repair surface answers both blocked rounds",
        ),
    )
    text = body_of(open_run(document, str(tmp_path / "four-sections")), "T330")
    assert re.findall(r"^## .*$", text, re.M) == [
        "## What this change does",
        "## Goal",
        "## Decisions taken",
        "## Checks",
    ], "T330: the sections are " + repr(re.findall(r"^## .*$", text, re.M))
    change = section_of(text, "What this change does")
    assert [line for line in change.split("\n") if line.strip()] == [
        "## What this change does",
        "the plan seals one step at a time",
        "- seal the plan in a staging path",
        "- print the run state beside every write",
    ], "T330: the change section is " + repr(change)
    for token in ("step 1", "covers", "SC-1", "SC-2", "D1", "D2", "argv", "receipt", "revision"):
        assert token not in change, "T330: the change section carries " + repr(token)
    goal = section_of(text, "Goal")
    assert [line for line in goal.split("\n") if line.strip()] == [
        "## Goal",
        "the pull request body names the criteria the change covers",
        "- the plan reaches the run by the sealed staging path",
        "- every write prints the state it keeps",
    ], "T330: the goal section is " + repr(goal)
    assert "one repair surface answers both blocked rounds" not in goal, (
        "T330: the goal section names an uncovered criterion: " + repr(goal)
    )
    decisions = section_of(text, "Decisions taken")
    assert [line for line in decisions.split("\n") if line.strip()] == [
        "## Decisions taken",
        "- the plan keeps the closed step grammar",
        "- the body reads only sealed text",
    ], "T330: the decisions section is " + repr(decisions)
    assert "D1" not in decisions and "D2" not in decisions, (
        "T330: the decisions section carries a decision id: " + repr(decisions)
    )
    checks = section_of(text, "Checks")
    assert [line for line in checks.split("\n") if line.strip()] == [
        "## Checks",
        "- python3 -m pytest tests/atelier/test\\_pr\\_body.py -q \u2014 advanced",
    ], "T330: the checks section is " + repr(checks)


def test_a_plan_without_decisions_and_without_the_chosen_approach_still_renders(run, tmp_path):
    """atelier pr body T331: a plan without decision lines renders no Decisions taken section and one without the chosen approach renders the step rows alone"""
    without_approach = ledger_of_steps(
        ("seal the plan in a staging path", "SC-1", "plan-staging"),
        decisions=("the plan takes one decision",),
    )
    text = body_of(open_run(without_approach, str(tmp_path / "no-approach")), "T331")
    change = section_of(text, "What this change does")
    assert [line for line in change.split("\n") if line.strip()] == [
        "## What this change does",
        "- seal the plan in a staging path",
    ], "T331: the change section is " + repr(change)
    assert "## Decisions taken" in text, "T331: the decisions section left the body: " + repr(text)
    without_decisions = ledger_of_steps(
        ("seal the plan in a staging path", "SC-1", "plan-staging"),
        approach="the plan seals one step at a time",
        decisions=(),
    )
    text = body_of(open_run(without_decisions, str(tmp_path / "no-decisions")), "T331")
    assert "## Decisions taken" not in text, (
        "T331: a plan with no decision line renders the section: " + repr(text)
    )
    assert "- seal the plan in a staging path" in text, (
        "T331: the body of the plan without decisions carries no step: " + repr(text)
    )


def test_a_bold_wrapped_decision_renders_its_literal_sentence_without_asterisks(run, tmp_path):
    """atelier pr body T336: a bold wrapped decision renders its literal sentence without asterisks"""
    document = ledger_of_steps(
        ("seal the plan in a staging path", "SC-1", "plan-staging"),
        approach="the plan seals one step at a time",
        decisions=("**keep the closed step grammar**",),
    )
    text = body_of(open_run(document, str(tmp_path / "bold-decision")), "T336")
    decisions = section_of(text, "Decisions taken")
    assert [line for line in decisions.split("\n") if line.strip()] == [
        "## Decisions taken",
        "- keep the closed step grammar",
    ], "T336: the decisions section is " + repr(decisions)
    assert "**" not in decisions and "\\*" not in decisions, (
        "T336: the decisions section carries an escaped asterisk: " + repr(decisions)
    )


def test_a_forbidden_shape_in_the_goal_or_the_plan_sentences_is_refused_never_cut(run, tmp_path):
    """atelier pr body T332: a forbidden shape in the goal or plan sentences is refused with TOOL_REFUSED"""
    cases = (
        (
            "decision",
            ledger_of_steps(
                ("seal the plan in a staging path", "SC-1", "plan-staging"),
                decisions=("keep the argv: python3 field of the check",),
            ),
        ),
        (
            "approach",
            ledger_of_steps(
                ("seal the plan in a staging path", "SC-1", "plan-staging"),
                approach="keep the revision: 4 counter of the document",
            ),
        ),
        (
            "criterion",
            ledger_of_steps(
                ("seal the plan in a staging path", "SC-1", "plan-staging"),
                observations=("the check counts the receipt 3 rows of the run",),
            ),
        ),
    )
    for label, document in cases:
        run_dir = open_run(document, str(tmp_path / ("forbidden-" + label)))
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 2, (
            "T332: the forbidden " + label + " sentence exited " + str(status) + ": " + repr(output)
        )
        assert code_of(output) == "TOOL_REFUSED", (
            "T332: the forbidden " + label + " sentence reports " + repr(output)
        )
        assert not os.path.exists(os.path.join(run_dir, "pr-body.md")), (
            "T332: the forbidden " + label + " sentence wrote a bodyFile"
        )
    goal = ledger_of_steps(
        ("seal the plan in a staging path", "SC-1", "plan-staging"),
        observations=("the check counts the rows of the run",),
    )
    goal["goalText"] = goal["goalText"].replace(
        "Goal: the pull request body names the criteria the change covers",
        "Goal: the receipt 3 row of the run",
    )
    resealed(goal)
    run_dir = open_run(goal, str(tmp_path / "forbidden-goal-line"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, (
        "T332: the forbidden goal line exited " + str(status) + ": " + repr(output)
    )
    assert code_of(output) == "TOOL_REFUSED", (
        "T332: the forbidden goal line reports " + repr(output)
    )


def test_the_checks_row_names_the_effective_check_of_each_repository_and_the_verify_outcome(run, tmp_path):
    """atelier pr body T333: the checks row names the effective check of its repository and the verify outcome"""
    document = pair_ledger(
        rows=(
            ("project the verified ledger into a bounded body", "SC-1", "S1", "repo-a"),
            (
                "review the whole plan once and repair it inside the same round",
                "SC-2",
                "S2",
                "repo-b",
            ),
        ),
        observations=(
            "the verified ledger projects into a bounded pull request body",
            "every section of the body stays inside its byte budget",
        ),
    )
    block = {
        "areaScope": ["skills/coding/pablo-atelier", "tests/fixtures/pablo-atelier/pr-body"],
        "forbiddenPaths": [],
        "checks": {
            "repo-a": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            "repo-b": {
                "argv": ["python3", "-c", "print(1)"],
                "cwd": ".",
                "timeoutMs": 30000,
            },
        },
        "successCriteria": [
            {
                "id": "SC-1",
                "observation": "the verified ledger projects into a bounded pull request body",
            },
            {
                "id": "SC-2",
                "observation": "every section of the body stays inside its byte budget",
            },
        ],
    }
    document["goalText"] = (
        "# Goal\n\nGoal: each repository names its own check\n\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )
    resealed(document)
    run_dir = open_run(document, str(tmp_path / "checks"))
    for name, row in (
        ("repo-a", "- python3 -V \u2014 advanced"),
        ("repo-b", "- python3 -c print(1) \u2014 advanced"),
    ):
        built = pr_body.build_pr_body(bundle(run_dir, name))
        assert isinstance(built, pr_body.Pass), "T333: " + name + " was refused: " + repr(built)
        checks = section_of(built.value.text, "Checks")
        assert [line for line in checks.split("\n") if line.strip()] == [
            "## Checks",
            row,
        ], "T333: the checks of " + name + " are " + repr(checks)
        for hidden in ("path-policy", "ticket-check", "step ", "finding"):
            assert hidden not in checks, (
                "T333: the checks of " + name + " carry " + repr(hidden)
            )


def test_the_checks_row_names_the_final_check_of_the_repository_over_its_step_check(run, tmp_path):
    """atelier pr body T335: the checks row names the final check of the repository instead of its step check"""
    block = {
        "areaScope": ["skills/coding/pablo-atelier", "tests/fixtures/pablo-atelier/pr-body"],
        "forbiddenPaths": [],
        "check": {
            "argv": ["python3", "-m", "pytest", "tests/unit", "-q"],
            "cwd": ".",
            "timeoutMs": 420000,
        },
        "finalCheck": {
            "argv": ["python3", "-m", "pytest", "tests", "-q"],
            "cwd": ".",
            "timeoutMs": 420000,
        },
        "successCriteria": [
            {
                "id": "SC-1",
                "observation": "the checks row names the final check",
            }
        ],
    }
    document = ledger_of_steps(("seal the plan in a staging path", "SC-1", "plan-staging"))
    document["goalText"] = (
        "# Goal\n\nGoal: the checks row names the final check\n\n"
        "```atelier-goal\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```\n"
    )
    resealed(document)
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "final-check"))))
    assert isinstance(built, pr_body.Pass), "T335: the ledger was refused: " + repr(built)
    checks = section_of(built.value.text, "Checks")
    assert [line for line in checks.split("\n") if line.strip()] == [
        "## Checks",
        "- python3 -m pytest tests -q \u2014 advanced",
    ], "T335: the checks section is " + repr(checks)
    assert "tests/unit" not in checks, (
        "T335: the checks section names the step check: " + repr(checks)
    )


def test_pr_body_refuses_while_one_repository_of_its_open_pr_operations_carries_no_executed_push(
    run, tmp_path
):
    """atelier pr body T52: pr-body writes the body of the pushed repository and refuses the one without its push"""
    document = pair_ledger()
    operations = [row for row in document["request"]["operations"] if row["kind"] != "open-pr"]
    open_pr = [row for row in document["request"]["operations"] if row["kind"] == "open-pr"]
    document["request"]["operations"] = operations + list(reversed(open_pr))
    for receipt in document["receipts"]:
        operation = receipt.get("operation")
        if isinstance(operation, dict) and operation.get("operationId") == "P-A":
            operation["status"] = "open"
    resealed(document)
    run_dir = open_run(document, str(tmp_path / "half-pushed"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 2, (
        "T52: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert code_of(output) == "INVALID_TRANSITION", (
        "T52: the repository without its push reports " + repr(output)
    )
    assert "repo-a" in output, "T52: the refusal names no repository: " + repr(output)
    pushed = os.path.join(run_dir, "pr-body-b.md")
    assert os.path.exists(pushed), "T52: pr-body wrote no body for the pushed repository"
    built = pr_body.build_pr_body(bundle(run_dir, "repo-b"))
    assert isinstance(built, pr_body.Pass), "T52: repo-b was refused: " + repr(built)
    assert read_bytes(pushed) == built.value.text.encode("utf-8"), (
        "T52: the body of repo-b is not its projection"
    )
    assert not os.path.exists(os.path.join(run_dir, "pr-body-a.md")), (
        "T52: pr-body wrote a body for the repository without its push"
    )


def test_the_body_pr_body_writes_is_the_file_the_open_pr_guard_reads_and_the_pull_request_publishes(
    run, tmp_path, monkeypatch
):
    """atelier pr body T53: the body pr-body writes is the file the open-pr guard reads and the pull request publishes"""
    base = str(tmp_path)
    state = pair_gh_shim(base, monkeypatch)
    ctx = pair_verified(
        run,
        base,
        operations=PAIR_PUBLICATION_OPERATIONS,
        covers=("SC-1", "SC-2"),
        criteria=("the step of repo-a opens its own repository", "the step of repo-b opens its own repository"),
    )
    pair_remotes(ctx, base)
    pair_operation(run, ctx, base, PAIR_PUBLICATION_OPERATIONS[0])
    pair_operation(run, ctx, base, PAIR_PUBLICATION_OPERATIONS[1])
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T53: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    rows = {row["repo"]: row for row in json.loads(output)["bodies"]}
    assert sorted(rows) == ["repo-a", "repo-b"], "T53: the bodies name " + repr(sorted(rows))
    written = read_bytes(os.path.join(ctx["run"], "pr-body-b.md"))
    assert written != read_bytes(os.path.join(ctx["run"], "pr-body-a.md")), (
        "T53: the two repositories project the same body"
    )
    frozen = pair_open_operation(run, ctx, base, PAIR_PUBLICATION_OPERATIONS[3])
    assert frozen["body"] == written.decode("utf-8"), (
        "T53: the guard froze the body " + repr(frozen.get("body"))
    )
    assert frozen["bodySha256"] == rows["repo-b"]["bodySha256"], (
        "T53: the guard froze the body hash " + repr(frozen.get("bodySha256"))
    )
    assert frozen["evidenceSha256"] == rows["repo-b"]["evidenceSha256"], (
        "T53: the guard froze the evidence hash " + repr(frozen.get("evidenceSha256"))
    )
    executed = pair_decide_operation(run, ctx, base, PAIR_PUBLICATION_OPERATIONS[3])
    checks = {entry["name"]: entry for entry in executed["guard"]["checks"]}
    assert checks["body"]["status"] == "passed", "T53: the body check is " + repr(checks.get("body"))
    assert executed["operation"]["evidenceSha256"] == rows["repo-b"]["evidenceSha256"], (
        "T53: the operation recorded " + repr(executed["operation"])
    )
    assert written == read_bytes(os.path.join(state, "published-run-b")), (
        "T53: the pull request published bytes that are not the body pr-body wrote"
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    assert creates == [
        "pr create --draft --head run-b --base main --title the change of repo-b --body-file "
        + os.path.abspath(os.path.join(ctx["run"], "pr-body-b.md"))
    ], "T53: the tool was called " + repr(creates)


def test_the_goal_prose_scan_reads_the_kernel_fence_reader():
    """atelier pr body T2: atelier_pr_body carries no fence predicate of its own and _goal_sentence_of reads the prose through atelier_kernel._goal_fences"""
    source = (SCRIPTS / "atelier_pr_body.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    predicates = sorted(
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "startswith"
        and [argument.value for argument in node.args if isinstance(argument, ast.Constant)]
        == ["```"]
    )
    assert predicates == [], (
        "T2: atelier_pr_body spells a fence predicate of its own at lines " + repr(predicates)
    )
    imported = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module == "atelier_kernel"
        and any(alias.name == "_goal_fences" for alias in node.names)
    ]
    assert imported, "T2: atelier_pr_body does not import _goal_fences from atelier_kernel"
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    sentence_of = functions.get("_goal_sentence_of")
    assert sentence_of is not None, "T2: atelier_pr_body carries no _goal_sentence_of"
    readers = [
        node.lineno
        for node in ast.walk(sentence_of)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_goal_fences"
    ]
    assert readers, "T2: _goal_sentence_of does not call _goal_fences"
