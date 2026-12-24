"""Cases for the pull request body of pablo-atelier."""

import hashlib
import http.server
import json
import os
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
    pr_body,
    read_bytes,
    sealed_body_file,
    section_of,
    store_of,
    write_json,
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


def body_of(run_dir, label):
    """Return the body one prepared run projects, refused when the projection refuses it."""
    built = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(built, pr_body.Pass), label + ": the ledger was refused: " + repr(built)
    return built.value.text


def plan_with_seams(*seams):
    """Return an approved plan whose steps declare the given seams, one per step."""
    lines = [
        str(number)
        + ". do the work of the step"
        + " \u2014 where: skills/coding/pablo-atelier/scripts/atelier_pr_body.py"
        + " \u2014 covers: R10"
        + " \u2014 depends on: "
        + ("none" if number == 1 else "1")
        + " \u2014 seam: "
        + seam
        + " \u2014 tests: T61"
        + " \u2192 verify: python3 -m pytest tests/atelier/test_pr_body.py -q"
        for number, seam in enumerate(seams, start=1)
    ]
    return "# Approved plan\n\n```atelier-steps\n" + "\n".join(lines) + "\n```\n"


def test_the_body_enumerates_every_piece_of_evidence_without_omitting_a_guard(run, tmp_path):
    """atelier pr body T61: the body enumerates every piece of evidence without omitting a guard"""
    run_dir = open_run(ledger(), str(tmp_path / "ceremony"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T61: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    written = read_bytes(os.path.join(run_dir, "pr-body.md"))
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))
    assert written == golden, "T61: the body is not the golden: " + repr(written[:600])
    text = written.decode("utf-8")
    for needle in (
        "# atelier run PR-1",
        "goal coverage: allowed",
        "sealed steps: 2",
        "## baseline",
        "baseline guard: passed (baseline)",
        "## guards",
        "receipt 6: guard attempt passed",
        "receipt 11: review-record review-gate failed",
        "receipt 15: guard attempt passed",
        "receipt 20: review-record review-gate passed",
        "## objective check",
        "argv: python3 -m pytest tests/atelier/test\\_pr\\_body.py -q",
        "timeoutMs: 420000",
        "stdout:",
        "stderr:",
        "## review rounds",
        "counts: BLOCK=0, HIGH=0, MEDIUM=0, LOW=1, NIT=2, GAP=0, QUESTION=1, FYI=0",
        "items.json sha256: ",
        "## repairs",
        "repair 1 opened: revision 12",
        "direct fix: none (0)",
        "## decisions",
        "requestSha256:",
        "responseSha256:",
        "## final verification",
        "verification guard: passed (verification)",
        "## verdict",
        "verdict: verified",
        "## binding",
        "evidenceSha256: ",
    ):
        assert needle in text, "T61: the body omits " + repr(needle)
    for hidden in (
        "O-1",
        "request-O-1",
        "/run/atelier/PR-1",
        "the approved plan of the pr body",
        "input_tokens",
        "energy_joules",
        "confidence",
        "joint",
        "atelier/workflow/review",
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
    assert sorted(payload) == ["bodyBytes", "bodyFile", "bodySha256", "evidenceSha256"], (
        "T62: the payload names " + repr(sorted(payload))
    )
    assert payload["bodySha256"] == hashlib.sha256(first).hexdigest(), (
        "T62: bodySha256 is " + repr(payload)
    )
    assert payload["bodyBytes"] == len(first), "T62: bodyBytes is " + repr(payload)
    assert payload["evidenceSha256"] == one.value.evidenceSha256, (
        "T62: evidenceSha256 is " + repr(payload)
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
        "T63: a request with two open-pr operations",
        "INVALID_TRANSITION",
    )
    assert "2 open-pr operation(s)" in output, (
        "T63: the doubled operation count reports " + repr(output)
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


def test_the_real_model_shows_in_the_external_body_and_never_in_a_versioned_golden(run, tmp_path):
    """atelier pr body T64: the real model shows in the external body and never in a versioned golden"""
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
    assert "model: " + MARKER in text, "T64: the endpoint model is not in the body"
    assert text.count("model: " + MARKER) == 1, (
        "T64: the endpoint model appears " + repr(text.count("model: " + MARKER)) + " times"
    )
    assert text.count("model: not recorded (response-file)") == 2, (
        "T64: the saved responses report " + repr(text.count("model: not recorded (response-file)"))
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
    document = ledger()
    document["receipts"][14]["guard"]["checks"][2]["detail"] = "\u00f1" * 2048
    run_dir = open_run(document, str(tmp_path / "over-stream"))
    built = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(built, pr_body.Pass), "T65: the over stream was refused: " + repr(built)
    text = built.value.text
    guards = section_of(text, "guards")
    assert pr_body.ELIDED_STREAM in guards, (
        "T65: the stream inside the guards section is not marked"
    )
    BUDGETS = {
        "header": 1024,
        "baseline": 1024,
        "guards": 8192,
        "check": 8192,
        "reviews": 6144,
        "pending": 2048,
        "repairs": 4096,
        "decisions": 12288,
        "final": 4096,
        "verdict": 1024,
    }
    assert dict(pr_body.SECTION_BUDGETS) == BUDGETS, (
        "T65: the documented budgets are " + repr(dict(pr_body.SECTION_BUDGETS))
    )
    assert sum(BUDGETS.values()) < pr_body.PR_BODY_MAX_BYTES, (
        "T65: the ten budgets sum to " + str(sum(BUDGETS.values()))
    )
    blocks = [("header", text.split("\n\n## ", 1)[0])] + [
        (name, section_of(text, title))
        for title, name in (
            ("baseline", "baseline"),
            ("guards", "guards"),
            ("objective check", "check"),
            ("review rounds", "reviews"),
            ("repairs", "repairs"),
            ("decisions", "decisions"),
            ("final verification", "final"),
            ("verdict", "verdict"),
        )
    ]
    for name, block in blocks:
        assert len(block.encode("utf-8")) <= BUDGETS[name], (
            "T65: the " + name + " section is " + str(len(block.encode("utf-8")))
        )
    assert len(text.encode("utf-8")) <= pr_body.PR_BODY_MAX_BYTES, (
        "T65: the body is " + str(len(text.encode("utf-8")))
    )
    assert "verdict: verified" in text, "T65: the cut lost the verdict"
    huge = ledger()
    huge["receipts"] = huge["receipts"] + [copy_document(huge["receipts"][22]) for _ in range(130)]
    run_dir = open_run(huge, str(tmp_path / "huge"))
    try:
        pr_body.SECTION_BUDGETS["verdict"] = 1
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


def test_a_long_list_declares_what_it_elides_and_keeps_the_full_hash(run, tmp_path):
    """atelier pr body T66: a long list declares what it elides and keeps the full hash"""
    document = ledger()
    document["receipts"] = document["receipts"] + [copy_document(document["receipts"][22]) for _ in range(40)]
    run_dir = open_run(document, str(tmp_path / "long-list"))
    built = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(built, pr_body.Pass), "T66: the long ledger was refused: " + repr(built)
    text = built.value.text
    block = section_of(text, "decisions")
    assert len(block.encode("utf-8")) <= 12288, (
        "T66: the decisions section is " + str(len(block.encode("utf-8")))
    )
    assert " item(s) elided]\u2026" in block, "T66: the elided list names no count"
    assert " 1 item(s) elided]\u2026" not in block, "T66: the elided list names a count of one"
    rows = [row for row in block.split("\n\n", 1)[1].split("\n") if row.startswith("decision ")]
    assert len(rows) >= 2, "T66: the elided list keeps " + str(len(rows)) + " row(s)"
    assert rows[0] == "decision 1 (operation-decide, revision 8):", (
        "T66: the elided list starts with " + repr(rows[0])
    )
    assert rows[-1] == "decision 43 (operation-decide, revision 23):", (
        "T66: the elided list ends with " + repr(rows[-1])
    )
    kept = len(rows)
    total = 3 + 40
    marker = "\u2026[" + str(total - kept) + " item(s) elided]\u2026"
    assert 0 < total - kept < total, (
        "T66: the section elides " + str(total - kept) + " row(s) of " + str(total)
    )
    assert marker in block, "T66: the elision marker is " + repr(marker)
    assert block.index(rows[0]) < block.index(marker) < block.index(rows[-1]), (
        "T66: the elision marker is not between the first and the last decision row"
    )
    elided = [row for row in block.split("\n") if " item(s) elided]\u2026" in row]
    assert elided == [marker], "T66: the elision marker is " + repr(elided)
    assert "items=" + str(total) in block, "T66: the section does not declare items=" + str(total)
    complete = pr_body.build_pr_body(
        bundle(run_dir), budgets={**pr_body.SECTION_BUDGETS, "decisions": 10 ** 7}
    )
    whole = section_of(complete.value.text, "decisions")
    digest = hashlib.sha256(whole.encode("utf-8")).hexdigest()
    assert "sectionSha256=" + digest in block, (
        "T66: the section hash is not the hash of the complete section"
    )
    assert built.value.evidenceSha256 == complete.value.evidenceSha256, (
        "T66: the elision moved the evidence hash"
    )
    small = pr_body.build_pr_body(bundle(open_run(ledger(), str(tmp_path / "small"))))
    assert isinstance(small, pr_body.Pass), "T66: the small fixture was refused: " + repr(small)
    assert section_of(small.value.text, "guards").count("receipt ") == 4, (
        "T66: the small fixture loses a guard"
    )

    unit = pr_body.Section("demo", "## demo", ("A" * 3000, "B" * 3000, "Z"))
    cutted = pr_body.cut_section(unit, 3500)
    lines = cutted.split("\n")
    assert len(lines) == 7, "T66: the unit cut holds " + str(len(lines)) + " line(s)"
    assert lines[0] == "## demo" and lines[1] == "", "T66: the unit cut starts " + repr(lines[:2])
    assert lines[2] == "A" * 3000, "T66: the unit cut lost its first item"
    assert lines[3] == "\u2026[1 item(s) elided]\u2026", "T66: the unit marker is " + repr(lines[3])
    assert lines[4] == "Z", "T66: the unit cut lost its final item"
    assert lines[5] == "items=3", "T66: the unit cut declares " + repr(lines[5])
    unit_digest = hashlib.sha256(pr_body.render_section(unit).encode("utf-8")).hexdigest()
    assert lines[6] == "sectionSha256=" + unit_digest, "T66: the unit hash is " + repr(lines[6])
    assert len(cutted.encode("utf-8")) == 3123, (
        "T66: the unit cut is " + str(len(cutted.encode("utf-8"))) + " bytes"
    )
    assert "\u2026[2 item(s) elided]\u2026" not in cutted, (
        "T66: the unit cut elides an item that fits"
    )


def test_secrets_and_paths_neither_escape_nor_break_markdown_even_in_the_elided_part(run, tmp_path):
    """atelier pr body T67: secrets and paths neither escape nor break Markdown, even in the elided part"""
    key = "sk-" + "k" * 24
    posix = "/" + "home" + "/" + "operator" + "/notes.txt"
    windows = "C" + ":" + chr(92) + "Users" + chr(92) + "operator"
    backticks = "``` and `` and ` in one line"
    detail = (
        "python3 -m pytest tests/atelier/test_pr_body.py -q finished with exit 0\nstdout:\nthe credential at the end: "
        + key
        + "\n"
        + posix
        + "\n"
        + windows
        + "\n"
        + backticks
        + "\nstderr:\nnone"
    )
    document = ledger()
    document["receipts"][14]["guard"]["checks"][2]["detail"] = detail
    run_dir = open_run(document, str(tmp_path / "sanitized"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T67: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    for escaped in (key, posix, windows, "operator"):
        assert escaped not in text, "T67: the body carries " + repr(escaped)
    assert "[redacted:credential]" in text, "T67: the credential is not redacted"
    assert "[redacted:absolute-path]" in text, "T67: the absolute path is not redacted"
    assert "````" in text, "T67: no fence grows past the three backticks of the content"
    assert pr_body.residue_of(text) is None, (
        "T67: the body still carries a residue: " + repr(pr_body.residue_of(text))
    )
    long_stream = "\u00f1" * 2048 + "\n" + detail
    credential_late = ledger()
    credential_late["receipts"][14]["guard"]["checks"][2]["detail"] = long_stream
    late = pr_body.build_pr_body(bundle(open_run(credential_late, str(tmp_path / "late"))))
    assert isinstance(late, pr_body.Pass), "T67: the long stream was refused: " + repr(late)
    assert key not in late.value.text, "T67: the credential of the elided stream escaped"
    assert "[redacted:credential]" in late.value.text, (
        "T67: the credential of the elided stream was cut away"
    )
    straddling = ledger()
    straddling["receipts"][14]["guard"]["checks"][2]["detail"] = (
        "a" * 1510 + " sk-" + "k" * 1600 + "\n" + "b" * 8
    )
    built = pr_body.build_pr_body(bundle(open_run(straddling, str(tmp_path / "straddling"))))
    assert isinstance(built, pr_body.Pass), "T67: the straddling credential was refused: " + repr(built)
    assert section_of(built.value.text, "guards").count("[redacted:credential]") == 1, (
        "T67: the guards section reports "
        + repr(section_of(built.value.text, "guards").count("[redacted:credential]"))
        + " redaction(s) of the straddling credential"
    )
    assert section_of(built.value.text, "objective check").count("[redacted:credential]") == 1, (
        "T67: the objective check reports "
        + repr(section_of(built.value.text, "objective check").count("[redacted:credential]"))
        + " redaction(s) of the straddling credential"
    )
    assert built.value.text.count("[redacted:credential]") == 2, (
        "T67: the straddling credential is projected "
        + repr(built.value.text.count("[redacted:credential]"))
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
    document = ledger()
    document["receipts"][14]["guard"]["checks"][2]["detail"] = detail + "\n" + short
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
    document = ledger()
    rejected = copy_document(document["receipts"][20])
    rejected["revision"] = 21
    rejected["outcome"] = "rejected"
    rejected["code"] = "OBJECTIVE_RECHECK_FAILED"
    rejected["guard"]["status"] = "failed"
    document["receipts"][20]["revision"] = 22
    document["receipts"] = document["receipts"][:20] + [rejected] + document["receipts"][20:]
    text = body_of(open_run(document, str(tmp_path / "verification")), "T68")
    final = section_of(text, "final verification")
    assert "verification receipt: 22, outcome: advanced" in final, (
        "T68: the final verification is " + repr(final)
    )
    assert "verification guard: passed (verification)" in final, (
        "T68: the final verification guard is " + repr(final)
    )
    assert "OBJECTIVE_RECHECK_FAILED" not in text, "T68: the body carries a rejected verification code"
    assert "verification receipt: 21" not in text, "T68: the body names the rejected verification"

    document = ledger()
    failed_baseline = copy_document(document["receipts"][2])
    failed_baseline["revision"] = 3
    failed_baseline["outcome"] = "rejected"
    failed_baseline["code"] = "BASELINE_FAILED"
    failed_baseline["guard"]["status"] = "failed"
    document["receipts"][2]["revision"] = 4
    document["receipts"] = document["receipts"][:2] + [failed_baseline] + document["receipts"][2:]
    text = body_of(open_run(document, str(tmp_path / "baseline")), "T68")
    baseline = section_of(text, "baseline")
    assert "baseline receipt: 4, outcome: advanced" in baseline, "T68: the baseline is " + repr(baseline)
    assert "baseline guard: passed (baseline)" in baseline, (
        "T68: the baseline guard is " + repr(baseline)
    )
    assert "BASELINE_FAILED" not in text, "T68: the body carries a failed baseline code"

    document = ledger()
    later = copy_document(document["receipts"][20])
    later["requestId"] = "R-31"
    later["revision"] = 31
    document["receipts"] = document["receipts"] + [later]
    text = body_of(open_run(document, str(tmp_path / "superseded")), "T68")
    final = section_of(text, "final verification")
    assert "verification receipt: 31, outcome: advanced" in final, (
        "T68: the superseding verification is " + repr(final)
    )
    assert "verification receipt: 21" not in text, (
        "T68: the body names the superseded verification"
    )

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
    decisions = section_of(text, "decisions")
    rows = [row for row in decisions.split("\n") if row.startswith("decision ")]
    assert len(rows) == 3, "T68: the decisions section holds " + str(len(rows)) + " rows"
    assert "decision-human" not in decisions, "T68: a human decision is projected as a seat decision"
    assert "source: human" not in decisions, "T68: a human record reaches the decisions section"
    assert approval not in decisions, "T68: the approval hash reaches the decisions section"
    assert "probabilities none" not in decisions, (
        "T68: a human label carries fabricated probabilities"
    )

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
    decisions = section_of(text, "decisions")
    rows = [row for row in decisions.split("\n") if row.startswith("decision ")]
    assert len(rows) == 3, "T68: the decisions section holds " + str(len(rows)) + " rows"
    assert "decision-analyst" not in decisions, (
        "T68: an analyst decision is projected as a seat decision"
    )
    assert "source: analyst" not in decisions, "T68: an analyst record reaches the decisions section"
    assert recommendation not in decisions, "T68: the analyst hash reaches the decisions section"

    document = ledger()
    seat = copy_document(document["receipts"][16])
    seat["requestId"] = "R-29"
    seat["revision"] = 29
    seat["requested"] = "plan-decide"
    seat["operation"] = None
    document["receipts"] = document["receipts"] + [seat]
    text = body_of(open_run(document, str(tmp_path / "seat")), "T68")
    decisions = section_of(text, "decisions")
    rows = [row for row in decisions.split("\n") if row.startswith("decision ")]
    assert len(rows) == 4, "T68: the decisions section holds " + str(len(rows)) + " rows"
    assert "decision 4 (plan-decide, revision 29):" in decisions, (
        "T68: the plan decision of the seat is " + repr(rows[-1:])
    )


def test_the_extra_analyst_round_receipt_reaches_the_guards_section_with_its_code(
    run, tmp_path
):
    """atelier pr body T257: the guards section renders the receipt of the extra analyst round with its code and the decisions section no row"""
    recommendation = "c" * 64
    document = ledger()
    analyst = copy_document(document["receipts"][5])
    analyst["requestId"] = "R-28"
    analyst["revision"] = 27
    analyst["requested"] = "decision-analyst"
    analyst["outcome"] = "rejected"
    analyst["code"] = "ANALYST_ROUND_PENDING"
    analyst["operation"] = {
        "operationId": "C-2",
        "kind": "commit",
        "status": "uncertain",
        "detail": "the extra analyst round answers the operation",
    }
    analyst["decision"] = {
        "source": "analyst",
        "labels": {"C-2": "uncertain"},
        "recommendationSha256": recommendation,
    }
    document["receipts"] = document["receipts"] + [analyst]
    text = body_of(open_run(document, str(tmp_path / "analyst-round")), "T257")
    guards = section_of(text, "guards")
    assert "receipt 27: decision-analyst" in guards, (
        "T257: the guards section omits the analyst round: " + repr(guards)
    )
    assert "code ANALYST\\_ROUND\\_PENDING" in guards, (
        "T257: the guards section omits the code of the analyst round: " + repr(guards)
    )
    decisions = section_of(text, "decisions")
    assert "decision-analyst" not in decisions, (
        "T257: an analyst round is projected as a seat decision: " + repr(decisions)
    )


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


def test_the_guards_section_leaves_the_open_pr_authorization_out(run, tmp_path):
    """atelier pr body T70: the guards section leaves the open-pr authorization out"""
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))

    def guards_of(document, base):
        built = pr_body.build_pr_body(bundle(open_run(document, base)))
        assert isinstance(built, pr_body.Pass), "T70: the ledger was refused: " + repr(built)
        return built.value.text, section_of(built.value.text, "guards")

    text, guards = guards_of(ledger(), str(tmp_path / "guarded"))
    assert text.encode("utf-8") == golden, "T70: the guarded fixture is not the golden body"
    assert guards.count("receipt ") == 4, (
        "T70: the guards section holds " + str(guards.count("receipt ")) + " receipt(s)"
    )
    assert "receipt 24" not in guards, "T70: the guards section projects receipt 24"
    assert "receipt 25" not in guards, "T70: the guards section projects receipt 25"
    assert "the approved body was read" not in guards, (
        "T70: the guards section projects the body check of the open-pr authorization"
    )

    failed = ledger()
    failed["receipts"][24]["guard"]["status"] = "failed"
    failed["receipts"][24]["guard"]["checks"][6]["status"] = "failed"
    failed["receipts"][24]["guard"]["checks"][6]["detail"] = (
        "TOOL_REFUSED: the approved body is not readable"
    )
    text, guards = guards_of(failed, str(tmp_path / "failed-open-pr"))
    assert text.encode("utf-8") == golden, "T70: a failed open-pr guard moved the body"
    assert guards.count("receipt ") == 4, "T70: a failed open-pr guard is projected"


def test_the_objective_check_and_the_repairs_select_the_advancing_receipt(run, tmp_path):
    """atelier pr body T71: the objective check and the repairs select the advancing receipt"""
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))

    def body_of_document(document, base):
        built = pr_body.build_pr_body(bundle(open_run(document, base)))
        assert isinstance(built, pr_body.Pass), "T71: the ledger was refused: " + repr(built)
        return built.value.text

    document = ledger()
    stray = copy_document(document["receipts"][14])
    stray["requestId"] = "R-27"
    stray["revision"] = 27
    stray["requested"] = "guard"
    stray["outcome"] = "rejected"
    stray["code"] = "INVALID_TRANSITION"
    stray["guard"] = None
    document["receipts"] = document["receipts"] + [stray]
    text = body_of_document(document, str(tmp_path / "stray-guard"))
    assert text.encode("utf-8") == golden, "T71: a rejected guard receipt moved the body"
    objective = section_of(text, "objective check")
    assert "outcome: passed" in objective, "T71: the objective check is " + repr(objective)
    assert "python3 -m pytest tests/atelier/test_pr_body.py -q finished with exit 0" in objective, (
        "T71: the objective check lost its recorded output: " + repr(objective)
    )

    document = ledger()
    extra = copy_document(document["receipts"][11])
    extra["requestId"] = "R-27"
    extra["revision"] = 27
    extra["outcome"] = "rejected"
    extra["code"] = "INVALID_TRANSITION"
    document["receipts"] = document["receipts"] + [extra]
    repairs = section_of(body_of_document(document, str(tmp_path / "extra-repair-open")), "repairs")
    assert "direct fix: none (0)" in repairs, "T71: the repairs section is " + repr(repairs)
    assert "repair 1 opened: revision 12" in repairs, "T71: the repairs section is " + repr(repairs)
    assert "revision 27" not in repairs, "T71: a rejected repair-open receipt is " + repr(repairs)

    document = ledger()
    rejected = copy_document(document["receipts"][12])
    rejected["requestId"] = "R-12X"
    rejected["outcome"] = "rejected"
    rejected["code"] = "INVALID_TRANSITION"
    document["receipts"] = document["receipts"][:12] + [rejected] + document["receipts"][12:]
    for entry in document["receipts"][13:]:
        entry["revision"] = entry["revision"] + 1
    repairs = section_of(body_of_document(document, str(tmp_path / "rejected-start")), "repairs")
    assert "repair 1 started: revision 14" in repairs, (
        "T71: the repairs section is " + repr(repairs)
    )
    assert "revision 13" not in repairs, "T71: a rejected repair-start receipt is " + repr(repairs)


def test_a_step_seam_that_opens_a_markdown_block_is_escaped(run, tmp_path):
    """atelier pr body T72: a step seam that opens a Markdown block is escaped"""
    for index, seam in enumerate(("- dash", "# hash", "+ plus", "> quote")):
        document = ledger()
        document["approvedPlanText"] = plan_with_seams(seam, "S2")
        text = body_of(open_run(document, str(tmp_path / ("seam-" + str(index)))), "T72")
        assert "step 1: seam " + chr(92) + seam in text, (
            "T72: the step seam " + repr(seam) + " is not escaped"
        )
        assert not any(row.startswith(seam) for row in text.split("\n")), (
            "T72: a body line begins with the raw seam " + repr(seam)
        )


def test_a_seat_decision_names_the_endpoint_model_and_invents_none(run, tmp_path):
    """atelier pr body T73: a seat decision names the endpoint model and invents none"""
    document = ledger()
    document["receipts"][16]["decision"]["source"] = "endpoint"
    document["receipts"][16]["decision"]["model"] = None
    decisions = section_of(
        body_of(open_run(document, str(tmp_path / "no-model")), "T73"), "decisions"
    )
    assert "model: not recorded (endpoint)" in decisions, (
        "T73: an endpoint decision with no model prints " + repr(decisions)
    )
    assert decisions.count("model: not recorded (response-file)") == 2, (
        "T73: the saved responses report "
        + repr(decisions.count("model: not recorded (response-file)"))
    )

    document = ledger()
    document["receipts"][16]["decision"]["source"] = "endpoint"
    document["receipts"][16]["decision"]["model"] = ""
    decisions = section_of(
        body_of(open_run(document, str(tmp_path / "empty-model")), "T73"), "decisions"
    )
    assert "model: not recorded (endpoint)" in decisions, (
        "T73: an empty endpoint model prints " + repr(decisions)
    )
    assert decisions.count("model: not recorded (response-file)") == 2, (
        "T73: the saved responses of the empty model report "
        + repr(decisions.count("model: not recorded (response-file)"))
    )


def test_a_run_title_over_the_header_budget_is_cut_inside_the_budget(run, tmp_path):
    """atelier pr body T74: a run title over the header budget is cut inside the budget"""
    document = ledger()
    document["runId"] = "R" * 1100
    text = body_of(open_run(document, str(tmp_path / "long-title")), "T74")
    header = text.split("\n\n## baseline", 1)[0]
    assert len(header.encode("utf-8")) <= 1024, (
        "T74: the header section is " + str(len(header.encode("utf-8"))) + " bytes"
    )
    assert "items=7" in header, "T74: the header does not declare items=7"
    assert "7 item(s) elided]\u2026" in header, "T74: the header does not elide its seven items"
    assert pr_body.ELIDED_STREAM in header, "T74: the header title carries no elision mark"
    assert "sectionSha256=" in header, "T74: the header carries no section hash"
    assert "## baseline" in text, "T74: the cut lost the baseline section"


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
    header = text.split("\n\n## baseline", 1)[0]
    assert "sealed steps: 0" in header, "T76: the header carries " + repr(header)
    assert "plan area scope: none" in header, "T76: the header carries " + repr(header)
    objective = section_of(text, "objective check")
    assert "timeoutMs: None" in objective, "T76: the objective check carries " + repr(objective)


def test_credential_and_residue_patterns_keep_ordinary_words_whole(run, tmp_path):
    """atelier pr body T77: credential and residue patterns keep ordinary words whole"""
    document = ledger()
    compound = "-".join(("task", "management", "workflow"))
    document["approvedPlanText"] = plan_with_seams("the task-list renders", compound)
    document["receipts"][14]["guard"]["checks"][2]["detail"] = "the check leaves the bearer token alone"
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "ordinary-words"))))
    assert isinstance(built, pr_body.Pass), "T77: an ordinary word was refused: " + repr(built)
    text = built.value.text
    header = text.split("\n\n## baseline", 1)[0]
    assert "step 1: seam the task-list renders" in header, "T77: the header carries " + repr(header)
    assert "step 2: seam " + compound in header, "T77: the header carries " + repr(header)
    assert "the check leaves the bearer token alone" in text, (
        "T77: the body carries " + repr(section_of(text, "guards"))
    )
    assert "[redacted:credential]" not in text, "T77: an ordinary word was redacted: " + repr(text)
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
    reported = json.loads(output)["bodyFile"]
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


def test_a_body_written_for_an_earlier_ledger_never_reaches_gh(run, tmp_path, monkeypatch):
    """atelier pr body T79: a body written for an earlier ledger never reaches gh"""
    operation_environment(monkeypatch)
    base = str(tmp_path / "stale")
    push, pull = published_operations()
    state = gh_shim(base, monkeypatch)
    ctx = published_run(run, base, "stale", (push, pull))
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T79: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert os.path.exists(os.path.join(ctx["run"], "pr-body.md")), "T79: pr-body wrote no body"
    stale = os.path.join(ctx["repo"], "src", "stale.txt")
    write_text(stale, "a change the ledger records\n")
    status, output, error = change(run, ctx["run"], "complete", request_id="W-9")
    assert status == 1, (
        "T79: completing a dirty tree exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    os.remove(stale)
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

    def built_of(document):
        return pr_body.build_pr_body(
            pr_body.EvidenceBundle(document, {document["review"]["itemsSha256"]: items}),
            budgets=huge,
        )

    assert pr_body.PR_BODY_MAX_BYTES == 49152, (
        "T81: the documented limit is " + repr(pr_body.PR_BODY_MAX_BYTES)
    )
    document = ledger()
    document["receipts"] = document["receipts"] + [
        copy_document(document["receipts"][14]) for _ in range(70)
    ]
    built = built_of(document)
    assert isinstance(built, pr_body.Pass), "T81: the long ledger was refused: " + repr(built)
    size = len(built.value.text.encode("utf-8"))
    while size < 46200:
        document["receipts"] = document["receipts"] + [copy_document(document["receipts"][14])]
        built = built_of(document)
        size = len(built.value.text.encode("utf-8"))
    document["runId"] = "R" * (len(document["runId"]) + pr_body.PR_BODY_MAX_BYTES - size)
    exact = built_of(document)
    assert isinstance(exact, pr_body.Pass), (
        "T81: the body of exactly 49152 bytes was refused: " + repr(exact)
    )
    assert len(exact.value.text.encode("utf-8")) == pr_body.PR_BODY_MAX_BYTES, (
        "T81: the body of exactly 49152 bytes is "
        + str(len(exact.value.text.encode("utf-8")))
    )
    document["runId"] = document["runId"] + "R"
    over = built_of(document)
    assert isinstance(over, pr_body.Failure), (
        "T81: a body of 49153 bytes was rendered: " + repr(over)
    )
    assert over.code == "EVIDENCE_TOO_LARGE", (
        "T81: a body of 49153 bytes reports " + repr(over)
    )


def test_the_elision_marks_are_pinned_as_literals(run, tmp_path):
    """atelier pr body T82: the elision marks are pinned as literals"""
    cut = pr_body.cut_stream("\u00f1" * 1536 + "a")
    assert "\u2026[elided]\u2026" in cut, "T82: the cut carries " + repr(cut)
    document = ledger()
    document["runId"] = "R" * 1100
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "elision"))))
    assert isinstance(built, pr_body.Pass), "T82: the ledger was refused: " + repr(built)
    header = built.value.text.split("\n\n## baseline", 1)[0]
    assert "\u2026[elided]\u2026" in header, "T82: the header carries " + repr(header)
    assert "\u2026[7 item(s) elided]\u2026" in header, "T82: the header carries " + repr(header)


def test_api_key_password_and_email_shapes_are_redacted(run, tmp_path):
    """atelier pr body T83: api key, password and email shapes are redacted"""
    secret = "pass" + "word=hunter2"
    email = "ops" + "@" + "example.com"
    document = ledger()
    document["receipts"][14]["guard"]["checks"][2]["detail"] = (
        "the check read\n" + secret + " and " + email
    )
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "shapes"))))
    assert isinstance(built, pr_body.Pass), "T83: the detail was refused: " + repr(built)
    text = built.value.text
    guards = section_of(text, "guards")
    assert secret not in text, "T83: the body carries " + repr(secret)
    assert email not in text, "T83: the body carries " + repr(email)
    assert "hunter2" not in text, "T83: the body carries the secret body: " + repr(guards)
    assert guards.count("[redacted:credential]") == 2, (
        "T83: the guards section reports "
        + repr(guards.count("[redacted:credential]"))
        + " redaction(s)"
    )
    assert pr_body.residue_of(text) is None, (
        "T83: the body carries a residue: " + repr(pr_body.residue_of(text))
    )


def test_a_rejected_receipt_after_the_advancing_one_never_wins(run, tmp_path):
    """atelier pr body T84: a rejected receipt after the advancing one never wins"""
    document = ledger()
    rejected_verify = copy_document(document["receipts"][20])
    rejected_verify["requestId"] = "R-27"
    rejected_verify["revision"] = 27
    rejected_verify["outcome"] = "rejected"
    rejected_verify["code"] = "OBJECTIVE_RECHECK_FAILED"
    rejected_verify["guard"]["status"] = "failed"
    rejected_baseline = copy_document(document["receipts"][2])
    rejected_baseline["requestId"] = "R-28"
    rejected_baseline["revision"] = 28
    rejected_baseline["outcome"] = "rejected"
    rejected_baseline["code"] = "BASELINE_FAILED"
    rejected_baseline["guard"]["status"] = "failed"
    document["receipts"] = document["receipts"] + [rejected_verify, rejected_baseline]
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "rejected"))))
    assert isinstance(built, pr_body.Pass), "T84: the ledger was refused: " + repr(built)
    text = built.value.text
    final = section_of(text, "final verification")
    assert "verification receipt: 21, outcome: advanced" in final, (
        "T84: the final verification is " + repr(final)
    )
    assert "verification guard: passed (verification)" in final, (
        "T84: the final verification guard is " + repr(final)
    )
    baseline = section_of(text, "baseline")
    assert "baseline receipt: 3, outcome: advanced" in baseline, (
        "T84: the baseline is " + repr(baseline)
    )
    assert "baseline guard: passed (baseline)" in baseline, (
        "T84: the baseline guard is " + repr(baseline)
    )
    assert "receipt 27" not in text, "T84: the body projects receipt 27"
    assert "receipt 28" not in text, "T84: the body projects receipt 28"
    assert "OBJECTIVE_RECHECK_FAILED" not in text, (
        "T84: the body carries a rejected verification code"
    )
    assert "BASELINE_FAILED" not in text, "T84: the body carries a failed baseline code"


def test_inline_markdown_specials_are_escaped(run, tmp_path):
    """atelier pr body T85: inline Markdown specials are escaped"""
    document = ledger()
    document["approvedPlanText"] = plan_with_seams("*em* [x](y) <z> and `tick`", "S2")
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "specials"))))
    assert isinstance(built, pr_body.Pass), "T85: the ledger was refused: " + repr(built)
    header = built.value.text.split("\n\n## baseline", 1)[0]
    rows = [row for row in header.split("\n") if row.startswith("step 1: seam ")]
    assert len(rows) == 1, "T85: the header carries " + repr(header)
    assert rows[0] == "step 1: seam \\*em\\* \\[x\\](y) \\<z\\> and \\`tick\\`", (
        "T85: the seam row is " + repr(rows)
    )
    assert "<z>" not in header, "T85: the header carries " + repr(header)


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
    first = json.loads(output)["bodySha256"]
    assert hashlib.sha256(read_bytes(body_path)).hexdigest() == first, (
        "T87: the first body does not hash to " + repr(first)
    )
    dirty = os.path.join(ctx["repo"], "src", "dirty.txt")
    write_text(dirty, "a change the ledger records\n")
    status, output, error = open_document_operation(run, ctx, pull, "dirty.json", request_id="O-1")
    assert status == 1, (
        "T87: the dirty tree exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert receipt_code_of(output) == "WORKSPACE_MISMATCH", (
        "T87: the dirty tree carries " + repr(receipt_code_of(output))
    )
    os.remove(dirty)
    status, output, error = call(run, ctx["run"], "pr-body")
    assert status == 0, (
        "T87: the stale body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    second = json.loads(output)["bodySha256"]
    assert second != first, "T87: the stale body reports the same " + repr(second)
    assert hashlib.sha256(read_bytes(body_path)).hexdigest() == second, (
        "T87: the replaced body does not hash to " + repr(second)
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
    reported = json.loads(output)["bodyFile"]
    verified = json.loads(output)["bodySha256"]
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
    document = ledger()
    document["receipts"][14]["guard"]["checks"][2]["detail"] = (
        "headers: " + api + "\nrun: " + secret
    )
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "hyphen-preceded"))))
    assert isinstance(built, pr_body.Pass), (
        "T90: the hyphen-preceded detail was refused: " + repr(built)
    )
    text = built.value.text
    guards = section_of(text, "guards")
    assert "abc123456" not in text, "T90: the body carries " + repr("abc123456")
    assert "hunter2" not in text, "T90: the body carries the secret body: " + repr(guards)
    assert guards.count("[redacted:credential]") == 2, (
        "T90: the guards section reports "
        + repr(guards.count("[redacted:credential]"))
        + " redaction(s)"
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
        document = ledger()
        document["receipts"][14]["guard"]["checks"][2]["detail"] = "the check read\n" + short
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
            assert "[redacted:credential]" in section_of(built.value.text, "guards"), (
                "T91: the " + repr(prefix) + " form was not redacted in the guards section"
            )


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
    document = ledger()
    document["receipts"][14]["guard"]["checks"][2]["detail"] = "the check read\n" + fragment
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "fragment"))))
    assert isinstance(built, pr_body.Failure), "T98: the body was written: " + repr(built)
    assert built.code == "TOOL_REFUSED", "T98: the body carries " + repr(built.code)


def test_a_review_whose_range_base_is_null_or_empty_measures_its_objective_against_the_base(
    run, tmp_path
):
    """atelier pr body T151: a review whose rangeBase is null or empty measures its objective against the approved base"""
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
        assert "objective: " + document["review"]["objective"] in read_bytes(written).decode(
            "utf-8"
        ), "T151: a " + name + " rangeBase projected " + repr(read_bytes(written)[:600])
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


def test_the_decision_line_names_only_the_votes_the_receipt_carries(run, tmp_path):
    """atelier pr body T154: the decision line names only the votes the receipt carries"""

    def decisions_of(record, name):
        """Return the decisions section of the body the given decision record projects."""
        document = ledger()
        document["receipts"][16]["decision"] = record
        run_dir = open_run(document, str(tmp_path / name))
        status, output, error = call(run, run_dir, "pr-body")
        assert status == 0, (
            "T154: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
        )
        written = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
        return section_of(written, "decisions")

    # The vote of one question is the one the receipt recorded: a receipt that scored
    # two options publishes the vote it cast and never a third one code made up.
    record = {
        "source": "response-file",
        "model": None,
        "pass": 1,
        "threshold": 0.7,
        "requestSha256": "1" * 64,
        "responseSha256": "2" * 64,
        "votes": {"C-1": {"label": "allow", "probability": 0.3}},
        "probabilities": {"C-1": {"allow": 0.3, "deny": 0.1}},
    }
    decisions = decisions_of(record, "one-vote")
    assert "  question C-1: label allow, probability 0.3" in decisions, (
        "T154: the vote of the receipt renders " + repr(decisions)
    )
    assert "deny=" not in decisions, "T154: the decision line fabricates " + repr(decisions)
    assert "probability 0.1" not in decisions, (
        "T154: the decision line fabricates the second probability: " + repr(decisions)
    )

    # A receipt that recorded two questions publishes one line per vote it carries.
    record = dict(
        record,
        votes={
            "C-1": {"label": "allow", "probability": 0.9},
            "C-2": {"label": "deny", "probability": 0.8},
        },
    )
    decisions = decisions_of(record, "two-votes")
    assert "  question C-1: label allow, probability 0.9" in decisions, (
        "T154: the first vote renders " + repr(decisions)
    )
    assert "  question C-2: label deny, probability 0.8" in decisions, (
        "T154: the second vote renders " + repr(decisions)
    )

    # A receipt that recorded no vote says none instead of inventing one.
    record = {key: value for key, value in record.items() if key != "votes"}
    decisions = decisions_of(record, "no-votes")
    assert "  question ids: none" in decisions, (
        "T154: a receipt without votes renders " + repr(decisions)
    )


def test_the_published_body_names_every_step_of_the_plan(run, tmp_path):
    """atelier pr body T192: the published body names every step of the plan"""
    document = ledger()
    run_dir = open_run(document, str(tmp_path / "plan"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, "T192: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    header = text.split("\n\n## baseline", 1)[0]
    assert header.startswith("# atelier run " + document["runId"]), (
        "T192: the header of the body is " + repr(header[:80])
    )
    steps = document["request"]["steps"]
    assert len(steps) == 2, "T192: the sealed plan carries " + str(len(steps)) + " step(s)"
    for number, seam in ((1, "S1"), (2, "S2")):
        named = "step " + str(number) + ": seam " + seam
        assert named in header, (
            "T192: the plan section of the body omits " + repr(named) + " in " + repr(header)
        )
    for section in (
        "## baseline",
        "## guards",
        "## objective check",
        "## review rounds",
        "## repairs",
        "## decisions",
        "## final verification",
        "## verdict",
        "## binding",
    ):
        assert section in text, "T192: the body omits the section " + repr(section)


def test_the_objective_check_section_reports_the_goal_check(run, tmp_path):
    """atelier pr body T208: the objective check section reports the goal check"""
    document = ledger()
    goal_text = document["goalText"]
    opening = "```atelier-goal\n"
    start = goal_text.index(opening) + len(opening)
    end = goal_text.index("\n```", start)
    block = json.loads(goal_text[start:end])
    block["check"] = {
        "argv": ["python3", "-m", "pytest", "tests/atelier", "-q"],
        "cwd": ".",
        "timeoutMs": 90000,
    }
    document["goalText"] = (
        goal_text[:start] + json.dumps(block, ensure_ascii=False, indent=2) + goal_text[end:]
    )
    built = pr_body.build_pr_body(bundle(open_run(document, str(tmp_path / "goal-check"))))
    assert isinstance(built, pr_body.Pass), "T208: the ledger was refused: " + repr(built)
    objective = section_of(built.value.text, "objective check")
    assert "argv: python3 -m pytest tests/atelier -q" in objective, (
        "T208: the objective check is " + repr(objective)
    )
    assert "timeoutMs: 90000" in objective, (
        "T208: the objective check is " + repr(objective)
    )
    assert "test\\_pr\\_body.py" not in objective, (
        "T208: the objective check still reads a step ticket: " + repr(objective)
    )


def test_a_verified_ledger_whose_sealed_gate_blocks_carries_the_pending_blocking_findings_section(
    run, tmp_path
):
    """atelier pr body T233: a verified ledger whose sealed gate blocks carries the blocking findings section"""
    document = ledger()
    document["review"]["verdict"] = "BLOCK"
    document["review"]["gate"] = "blocked"
    document["review"]["findings"] = [
        {
            "round": 1,
            "id": "H2",
            "severity": "HIGH",
            "location": "skills/coding/pablo-atelier/scripts/atelier_pr_body.py:702",
            "title": "the fixture finding",
        },
        {
            "round": 2,
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:1-2",
            "title": "the sealed finding",
        },
    ]
    text = body_of(open_run(document, str(tmp_path / "blocked")), "T233")
    assert "## blocking findings" in text, (
        "T233: the body carries no blocking findings section"
    )
    assert text.index("## review rounds") < text.index("## blocking findings") < (
        text.index("## repairs")
    ), "T233: the blocking findings section is not between the review rounds and the repairs"
    pending = section_of(text, "blocking findings")
    assert len(pending.encode("utf-8")) <= 2048, (
        "T233: the blocking findings section is " + str(len(pending.encode("utf-8"))) + " bytes"
    )
    assert "pending findings: 2" in pending, (
        "T233: the blocking findings section declares " + repr(pending)
    )
    rows = [row for row in pending.split("\n") if row.startswith("- round ")]
    assert rows == [
        "- round 1 H2 HIGH skills/coding/pablo-atelier/scripts/atelier\\_pr\\_body.py:702"
        " [pending]: the fixture finding",
        "- round 2 B1 BLOCK src/example.py:1-2 [pending]: the sealed finding",
    ], "T233: the blocking rows are " + repr(rows)


def test_the_same_blocked_ledger_renders_the_same_pending_section_twice_and_a_clean_ledger_carries_none(
    run, tmp_path
):
    """atelier pr body T234: the same blocked ledger renders the same blocking findings section twice and a clean ledger carries none"""
    document = ledger()
    document["review"]["gate"] = "blocked"
    document["review"]["findings"] = [
        {
            "round": 2,
            "id": "B1",
            "severity": "BLOCK",
            "location": "src/example.py:1-2",
            "title": "the sealed finding",
        }
    ]
    run_dir = open_run(document, str(tmp_path / "blocked-twice"))
    one = pr_body.build_pr_body(bundle(run_dir))
    two = pr_body.build_pr_body(bundle(run_dir))
    assert isinstance(one, pr_body.Pass), "T234: the first build was refused: " + repr(one)
    assert isinstance(two, pr_body.Pass), "T234: the second build was refused: " + repr(two)
    assert one.value.text == two.value.text, "T234: the two blocked builds differ"
    assert one.value.sha256 == two.value.sha256, "T234: the body hash moved between builds"
    assert one.value.evidenceSha256 == two.value.evidenceSha256, (
        "T234: the evidence hash moved between builds"
    )
    pending = section_of(one.value.text, "blocking findings")
    assert "pending findings: 1" in pending, "T234: the section declares " + repr(pending)
    clean = pr_body.build_pr_body(bundle(open_run(ledger(), str(tmp_path / "clean"))))
    assert isinstance(clean, pr_body.Pass), "T234: the clean ledger was refused: " + repr(clean)
    assert "## blocking findings" not in clean.value.text, (
        "T234: the clean ledger carries a blocking findings section"
    )
    golden = read_bytes(os.path.join(FIXTURE, "body.md"))
    assert clean.value.text.encode("utf-8") == golden, (
        "T234: the clean ledger is not the golden body: " + repr(clean.value.text[:400])
    )


def test_a_blocked_gate_with_no_pending_row_still_declares_the_section(run, tmp_path):
    """atelier pr body T235: a blocked gate with no pending row still declares the section"""
    document = ledger()
    document["review"]["gate"] = "blocked"
    document["review"]["findings"] = []
    text = body_of(open_run(document, str(tmp_path / "no-row")), "T235")
    assert "## blocking findings" in text, (
        "T235: the body carries no blocking findings section"
    )
    pending = section_of(text, "blocking findings")
    assert pending.split("\n") == [
        "## blocking findings",
        "",
        "pending findings: 0",
        "repaired findings: 0",
        "none",
    ], "T235: the empty blocking findings section is " + repr(pending)


def blocked_fix_ledger(commit_receipt):
    """Return the ledger of a blocked second pass and the direct fix attempt that answers it."""
    document = ledger()
    document["review"]["verdict"] = "BLOCK"
    document["review"]["gate"] = "blocked"
    document["review"]["findings"] = [
        {
            "round": 1,
            "id": "H2",
            "severity": "HIGH",
            "location": "skills/coding/pablo-atelier/scripts/atelier_pr_body.py:702",
            "title": "the fixture finding",
        },
        {
            "round": 2,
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


def test_the_body_names_the_findings_of_the_blocked_gate_as_repaired(run, tmp_path):
    """atelier pr body T295: the body names the findings of the blocked gate as repaired"""
    run_dir = open_run(blocked_fix_ledger(23), str(tmp_path / "repaired"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, (
        "T295: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    assert "## blocking findings" in text, "T295: the body carries no blocking findings section"
    assert text.index("## review rounds") < text.index("## blocking findings") < text.index(
        "## repairs"
    ), "T295: the blocking findings section is not between the review rounds and the repairs"
    blocking = section_of(text, "blocking findings")
    assert len(blocking.encode("utf-8")) <= 2048, (
        "T295: the blocking findings section is " + str(len(blocking.encode("utf-8"))) + " bytes"
    )
    assert "pending findings: 0" in blocking, "T295: the section declares " + repr(blocking)
    assert "repaired findings: 2" in blocking, "T295: the section declares " + repr(blocking)
    rows = [row for row in blocking.split("\n") if row.startswith("- round ")]
    assert rows == [
        "- round 1 H2 HIGH skills/coding/pablo-atelier/scripts/atelier\\_pr\\_body.py:702"
        " [repaired]: the fixture finding",
        "- round 2 B1 BLOCK src/example.py:1-2 [repaired]: the sealed finding",
    ], "T295: the blocking rows are " + repr(rows)


def test_the_body_names_a_finding_a_fix_did_not_declare_as_pending(run, tmp_path):
    """atelier pr body T296: the body names a finding a fix did not declare as pending"""
    run_dir = open_run(blocked_fix_ledger(None), str(tmp_path / "pending"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, (
        "T296: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    assert "## blocking findings" in text, "T296: the body carries no blocking findings section"
    blocking = section_of(text, "blocking findings")
    assert "pending findings: 2" in blocking, "T296: the section declares " + repr(blocking)
    assert "repaired findings: 0" in blocking, "T296: the section declares " + repr(blocking)
    rows = [row for row in blocking.split("\n") if row.startswith("- round ")]
    assert rows == [
        "- round 1 H2 HIGH skills/coding/pablo-atelier/scripts/atelier\\_pr\\_body.py:702"
        " [pending]: the fixture finding",
        "- round 2 B1 BLOCK src/example.py:1-2 [pending]: the sealed finding",
    ], "T296: the blocking rows are " + repr(rows)


def test_the_repairs_section_names_the_single_cycle_and_the_direct_fix(run, tmp_path):
    """atelier pr body T297: the repairs section names the single cycle and the direct fix"""
    document = blocked_fix_ledger(23)
    started = copy_document(document["receipts"][11])
    started["requestId"] = "R-27"
    started["revision"] = 27
    started["requested"] = "fix-start"
    started["reason"] = (
        "the direct fix of the blocked second pass was sealed before its step is dispatched"
    )
    document["receipts"] = document["receipts"] + [started]
    document["revision"] = 27
    run_dir = open_run(document, str(tmp_path / "single-cycle"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, (
        "T297: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    text = read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8")
    repairs = section_of(text, "repairs")
    assert "repair 1 opened: revision 12" in repairs, (
        "T297: the repairs section is " + repr(repairs)
    )
    assert "repair 1 recorded: revision 14" in repairs, (
        "T297: the repairs section is " + repr(repairs)
    )
    assert "direct fix started: revision 27" in repairs, (
        "T297: the repairs section is " + repr(repairs)
    )
    assert "direct fix manifest sha256: " + "9" * 64 in repairs, (
        "T297: the repairs section is " + repr(repairs)
    )
    assert "direct fix paths: src/example.py, tests/atelier/test\\_pr\\_body.py" in repairs, (
        "T297: the repairs section is " + repr(repairs)
    )
    assert "repair 2" not in repairs, (
        "T297: the repairs section names a second cycle: " + repr(repairs)
    )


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
    reported = json.loads(output)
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


def test_the_repairs_section_names_the_repair_evidence_after_the_direct_fix_replaced_the_attempt(
    run, tmp_path
):
    """atelier pr body T312: the repairs section names the repair evidence after the direct fix replaced the attempt"""
    run_dir = open_run(blocked_fix_ledger(23), str(tmp_path / "sealed-repair"))
    status, output, error = call(run, run_dir, "pr-body")
    assert status == 0, (
        "T312: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    repairs = section_of(
        read_bytes(os.path.join(run_dir, "pr-body.md")).decode("utf-8"), "repairs"
    )
    assert (
        "repair 1 plan sha256: b1bff62a9e54eaed884f3dd15630ae563238842fafa28197ff31f879d18cc7d8"
        in repairs
    ), "T312: the repairs section is " + repr(repairs)
    assert (
        "repair 1 manifest sha256: 8dbd3c8dcdcd78978adf013e0eeeb41f490a6de72b81ba8cabd24d0e06f27c08"
        in repairs
    ), "T312: the repairs section is " + repr(repairs)
    assert (
        "repair 1 paths: skills/coding/pablo-atelier/scripts/atelier\\_pr\\_body.py,"
        " tests/atelier/test\\_pr\\_body.py"
    ) in repairs, "T312: the repairs section is " + repr(repairs)
    assert "repair 1 evidence: not recorded" not in repairs, (
        "T312: the repairs section is " + repr(repairs)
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
    blocking = section_of(text, "blocking findings")
    assert "repaired findings: 2" in blocking, "T310: the section declares " + repr(blocking)
    assert "pending findings: 0" in blocking, "T310: the section declares " + repr(blocking)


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


def test_the_step_section_names_the_derived_seam_and_dependencies(run, tmp_path):
    """atelier pr body T44: the step section names the derived seam and the derived dependencies"""
    text = body_of(open_run(ledger(), str(tmp_path / "derived-steps")), "T44")
    header = text.split("\n\n## baseline", 1)[0]
    assert "step 1: seam S1\n  depends on: none" in header, (
        "T44: the header carries " + repr(header)
    )
    assert "step 2: seam S2\n  depends on: 1" in header, (
        "T44: the header carries " + repr(header)
    )
    assert "sealed steps: 2" in header, "T44: the header carries " + repr(header)
    for prose in ("ticket:", "ticket id:", "ticket title:", "ticket objective:"):
        assert prose not in text, "T44: the body carries " + repr(prose)


def test_a_decision_shows_the_votes_of_each_pass_and_no_uncertain(run, tmp_path):
    """atelier pr body T45: the body shows the votes of each pass and never the token uncertain"""
    document = ledger()
    document["receipts"][16]["decision"] = {
        "source": "response-file",
        "model": None,
        "pass": 2,
        "threshold": 0.7,
        "thresholdKind": "commit",
        "requestSha256": "1" * 64,
        "responseSha256": "2" * 64,
        "probabilities": {"C-2": {"allow": 0.1, "deny": 0.8}},
        "returnedChoices": {"C-2": "uncertain"},
        "votes": {"C-2": {"label": "deny", "probability": 0.8}},
    }
    text = body_of(open_run(document, str(tmp_path / "votes")), "T45")
    decisions = section_of(text, "decisions")
    assert "  pass: 1" in decisions, "T45: the decisions section is " + repr(decisions)
    assert "  pass: 2" in decisions, "T45: the decisions section is " + repr(decisions)
    assert "  question C-1: label allow, probability 0.9" in decisions, (
        "T45: the vote of pass 1 is " + repr(decisions)
    )
    assert "  question C-2: label deny, probability 0.8" in decisions, (
        "T45: the vote of pass 2 is " + repr(decisions)
    )
    assert "uncertain" not in text, "T45: the body carries the token uncertain"
