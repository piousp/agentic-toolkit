"""Cases for the postit payload, the selection it fills and the plan the command prints in skills/coding/pablo-code-review/scripts/code_review.py."""

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from code_review.helpers import AGENTS, CODE_REVIEW, FIXTURES, SCRIPTS, add_history, code_review, document, output
from support.cli import Result, run_script
from support.paths import ROOT

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
PIPE = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
GOLDEN = PIPELINE / "expected-report.md"
S = "selection.json: "
HEAD = (
    "code-review: postit plan; target: https://git.example.test/acme/widget/pull/12; round: 1; "
    "head_sha: 0123456789abcdef0123456789abcdef01234567"
)
KEYS = "draft,edited,end,id,path,severity,start"
GENERAL_SUGGESTION = f"{S}comments[7].draft: G2 is a general comment: a suggestion block needs a line"
BODY_SUGGESTION = f"{S}body: a suggestion block needs an inline comment, never the review body"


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


@dataclass(frozen=True)
class Postit:
    """The judged pipeline round the cases read and the golden report of the fixture."""

    base: Path
    golden: Path


@pytest.fixture(scope="session")
def postit(tmp_path_factory):
    """The pipeline round collected, finalized and carrying its interpretation and comments, and the golden report."""
    root = tmp_path_factory.mktemp("postit")
    run = runner_for(root)
    return Postit(base=judged(run, collected(run, work_at(root / "postit-base"))), golden=GOLDEN)


@dataclass(frozen=True)
class Recorder:
    """The fake gh behind a recorder first on PATH: the environment it needs and the file every call writes."""

    env: dict
    calls: Path


@pytest.fixture
def recorded(tmp_path, gh_bin):
    """A gh first on PATH that logs the arguments of every call and then answers as the fake gh does."""
    calls = tmp_path / "postit-gh-calls.log"
    calls.write_text("", encoding="utf-8")
    directory = tmp_path / "postit-bin"
    directory.mkdir()
    stub = directory / "gh"
    stub.write_text(
        '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "' + str(calls) + '"\nexec "' + str(gh_bin / "gh") + '" "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    return Recorder(env={"PATH": f"{directory}{os.pathsep}{os.environ.get('PATH', '')}"}, calls=calls)


def snippet(base, code):
    """What one check over review_render and the documents of `base` prints, as the shell captured it."""
    scope = {
        "review_render": renderer(),
        "manifest": document(base / "manifest.json"),
        "items_doc": document(base / "items.json"),
        "interpretation": document(base / "interpretation.json"),
        "json": json,
    }
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        exec(code, scope)
    return buffer.getvalue().rstrip("\n")


def selection_violations(base, code):
    """The violations validate_selection reports on the payload of `base` after the `code` statements rewrite `doc`."""
    review_render = renderer()
    manifest = document(base / "manifest.json")
    items_doc = document(base / "items.json")
    interpretation = document(base / "interpretation.json")
    scope = {"doc": review_render.postit_payload(manifest, items_doc, interpretation), "json": json}
    exec(code, scope)
    return "\n".join(review_render.validate_selection(scope["doc"], manifest, items_doc, interpretation))


def parse_violations(base, code):
    """The violations parse_selection reports on the payload text of `base` after `code` rewrites `text`."""
    review_render = renderer()
    manifest = document(base / "manifest.json")
    items_doc = document(base / "items.json")
    interpretation = document(base / "interpretation.json")
    scope = {
        "text": review_render.postit_text(review_render.postit_payload(manifest, items_doc, interpretation)),
        "json": json,
    }
    exec(code, scope)
    return "\n".join(review_render.parse_selection(scope["text"])[1])


def tree_digest(directory):
    """A digest of every file under `directory` and its contents, to see whether a command wrote there."""
    entries = sorted(
        f"{hashlib.md5(path.read_bytes()).hexdigest()}  {path.relative_to(directory)}"
        for path in Path(directory).rglob("*")
        if path.is_file()
    )
    return hashlib.md5("\n".join(entries).encode("utf-8")).hexdigest()


def write_selection(base, target, edit=None):
    """The payload of `base` written at `target`, after the `edit` statements rewrite the document."""
    review_render = renderer()
    manifest = document(base / "manifest.json")
    items_doc = document(base / "items.json")
    interpretation = document(base / "interpretation.json")
    payload = review_render.postit_payload(manifest, items_doc, interpretation)
    Path(target).write_text(review_render.postit_text(payload), encoding="utf-8")
    if edit:
        doc = document(target)
        exec(edit, {"doc": doc})
        Path(target).write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return Path(target)


def plan_holds(text, want, selection, interpretation):
    """True when the plan `text` prints one line per comment of `selection` in its order, under the headings of the case."""
    lines = [line for line in text.split("\n") if line]
    doc = document(selection)
    head = (
        "code-review: postit plan; target: https://git.example.test/acme/widget/pull/12; round: 1; "
        "head_sha: 0123456789abcdef0123456789abcdef01234567; event: "
        + doc["event"]
        + "; comments: "
        + str(len(doc["comments"]))
    )
    if len(lines) < 2 or lines[0] != head:
        return False
    general = [entry for entry in doc["comments"] if entry["start"] is None]
    parts = ([doc["body"]] if doc["body"].strip() else []) + [
        "**" + entry["id"] + " \u00b7 " + entry["severity"] + "**\n" + entry["draft"] for entry in general
    ]
    last = (
        "code-review: postit review; event: "
        + doc["event"]
        + "; inline: "
        + str(len(doc["comments"]) - len(general))
        + "; general: "
        + str(len(general))
        + "; body: "
        + json.dumps("\n\n".join(parts), ensure_ascii=False)
    )
    if lines[-1] != last:
        return False
    lines = lines[:-1]
    drafts = document(interpretation)["items"]
    bodies = {entry["id"]: entry["draft"] for entry in doc["comments"]}
    seen = []
    for line in lines[1:]:
        found = re.fullmatch(
            r"code-review: postit ([A-Z][0-9]+); severity: ([A-Z]+); location: (\S+); edited: (true|false); body: (.+)",
            line,
        )
        if not found:
            return False
        name, severity, where, edited, body = found.groups()
        if body != json.dumps(bodies[name], ensure_ascii=False):
            return False
        if edited == "false" and bodies[name] != drafts[name]["draft"]:
            return False
        seen.append("|".join([name, severity, where, edited]))
    return "\n".join(seen) == want


@pytest.fixture
def selections(postit, tmp_path):
    """The two selection files of the pipeline round: the full payload and the dry run that leaves Q2 and Q3 out."""
    full = write_selection(postit.base, tmp_path / "selection-full.json")
    dry = write_selection(
        postit.base,
        tmp_path / "selection.json",
        'doc["comments"] = [entry for entry in doc["comments"] if entry["id"] not in ("Q2", "Q3")]',
    )
    return {"full": full, "dry": dry}


@pytest.fixture
def plan_run(postit, run, selections, recorded):
    """The postit command run on the dry-run selection of the pipeline round."""
    return code_review(run, "postit", postit.base, "--selection", selections["dry"], env=recorded.env)


# The two gates left, and the one that went: the target and the draft with no comment already raised decide whether an
# item can be posted, while its severity and its locations decide nothing about it.

POSTIT_MATRIX = '''
def item(name="H1", severity="HIGH", locations=None):
    where = [{"path": "src/order.ts", "start": 4, "end": 4}] if locations is None else locations
    return {"id": name, "severity": severity, "locations": where}
def entry(draft="Ask for a bound.", existing=None):
    return {"draft": draft, "existing_comment": existing}
def target_of(kind):
    return {**manifest, "target": {**manifest["target"], "kind": kind}}
pr, rng = target_of("pr"), target_of("range")
two = [{"path": "src/a.ts", "start": 1, "end": 1}, {"path": "src/b.ts", "start": 2, "end": 2}]
line_free = [{"path": "src/a.ts", "start": None, "end": None}]
cases = [
    ("eligible", pr, item(), entry()),
    ("range target", rng, item(), entry()),
    ("null draft", pr, item(), entry(draft=None)),
    ("existing comment", pr, item(), entry(existing=9001)),
    ("no entry", pr, item(), None),
    ("no location", pr, item(locations=[]), entry()),
    ("two locations", pr, item(locations=two), entry()),
    ("location without a line", pr, item(locations=line_free), entry()),
    ("optional severity", pr, item(severity="LOW"), entry()),
    ("FYI severity", pr, item(severity="FYI"), entry()),
]
print("|".join(label + "=" + str(review_render.postit_eligible(doc, one, draft)) for label, doc, one, draft in cases))
'''


def test_the_eligibility_matrix(postit):
    """pablo-code-review postit: the eligibility matrix: every judged non-FYI item of a pull request is postable, whether it carries a draft or a comment already raised, whatever its severity and the number of locations it cites, and an FYI item is not"""
    got = snippet(postit.base, POSTIT_MATRIX)

    assert got == (
        "eligible=True|range target=False|null draft=True|existing comment=True|no entry=False|no location=True"
        "|two locations=True|location without a line=True|optional severity=True|FYI severity=False"
    ), f"got {got!r}"


# The selection is schema v2 and every comment declares whether the user wrote its body: the page gains an editable
# draft, so the payload of the round opens with `edited: false` and the seven keys of a comment.

POSTIT_PAYLOAD = '''
interpretation["items"]["L1"]["draft"] = None
payload = review_render.postit_payload(manifest, items_doc, interpretation)
print(",".join(payload))
print("; ".join(str(payload[key]) for key in ("schema", "target", "round", "head_sha", "report", "event")) + "; [" + payload["body"] + "]")
print("|".join("{}:{}:{}:{}:{}".format(c["id"], c["severity"], c["path"], c["start"], c["end"]) for c in payload["comments"]))
print(all(c["draft"] == interpretation["items"][c["id"]]["draft"] for c in payload["comments"]))
print("|".join(",".join(sorted(c)) for c in payload["comments"]))
print(all(c["edited"] is False for c in payload["comments"]))
byid = {c["id"]: c for c in payload["comments"]}
print(byid["H2"]["draft"].startswith("+1"), byid["L1"]["draft"])
'''


def test_the_payload_of_the_round(postit):
    """pablo-code-review postit: the payload: every non-FYI item, the raised one and the one with no draft included, in report order, the report of the round and the first location of each, null on all three where the item cites no location, end null where the location has no range, and the seven keys of a comment with edited false on all of them"""
    want = "\n".join(
        [
            "schema,target,round,head_sha,report,event,body,comments",
            "pablo-code-review/postit/v3; https://git.example.test/acme/widget/pull/12; 1; "
            "0123456789abcdef0123456789abcdef01234567; acme-widget-pr12-r1.md; COMMENT; []",
            "B1:BLOCK:src/pay.ts:30:32|H1:HIGH:src/new-util.ts:2:None|H2:HIGH:src/order.ts:10:14"
            "|L1:LOW:src/order.ts:15:None|L2:LOW:src/pay.ts:31:33|N1:NIT:src/new-util.ts:3:None"
            "|G1:GAP:src/order.ts:10:None|G2:GAP:None:None:None|Q1:QUESTION:src/new-util.ts:5:None"
            "|Q2:QUESTION:src/other.ts:7:None|Q3:QUESTION:tests/checkout.spec.ts:14:None|Q4:QUESTION:None:None:None",
            "True",
            "|".join([KEYS] * 12),
            "True",
            "True None",
        ]
    )
    got = snippet(postit.base, POSTIT_PAYLOAD)

    assert got == want, f"got {got!r}"


POSTIT_FIRST_LOCATION = '''
items_doc = json.loads(json.dumps(items_doc))
interpretation = json.loads(json.dumps(interpretation))
interpretation["items"]["H2"]["existing_comment"] = None
interpretation["items"]["H2"]["draft"] = "Could we rethrow after logging the ids?"
for one in items_doc["items"]:
    if one["id"] == "L1":
        one["locations"] = [{"path": "src/order.ts", "start": None, "end": None}]
payload = {comment["id"]: comment for comment in review_render.postit_payload(manifest, items_doc, interpretation)["comments"]}
print(payload["H2"]["path"], payload["H2"]["start"], payload["H2"]["end"])
print(payload["L1"]["path"], payload["L1"]["start"], payload["L1"]["end"])
'''


def test_the_payload_sends_a_comment_to_the_first_location_and_no_location_for_a_line_free_item(postit):
    """pablo-code-review postit: the payload: an item citing two locations sends its comment to the first, and an item whose only location has no line carries no location at all"""
    got = snippet(postit.base, POSTIT_FIRST_LOCATION)

    assert got == "src/order.ts 10 14\nNone None None", f"got {got!r}"


# F1 data path: the fix of an item without its fence, and the code the page offers as a suggestion for each item that can take one.


def test_fix_code_is_the_code_between_the_fences(postit):
    """pablo-code-review postit: fix_code: the code between the fences of a fix, whatever the language of the opening line, nothing else"""
    code = (
        'print(repr(review_render.fix_code("```ts\\nconst a = 1;\\n  b();\\n```")), '
        'repr(review_render.fix_code("```\\nx\\n```")))'
    )

    got = snippet(postit.base, code)

    assert got == "'const a = 1;\\n  b();' 'x'", f"got {got!r}"


POSTIT_SUGGESTIONS = '''
suggestions = review_render.postit_suggestions(manifest, items_doc, interpretation)
print(",".join(suggestions))
print(suggestions["B1"] == review_render.fix_code(interpretation["items"]["B1"]["fix"]), repr(suggestions["B1"].split("\\n")[0]), repr(suggestions["L1"]))
print(any("`" * 3 in code for code in suggestions.values()))
'''


def test_the_suggestions_of_every_payload_item_with_a_line_and_a_fix(postit):
    """pablo-code-review postit: suggestions: every payload item with a line and a fix, in report order, its code without the fence, and none for a general comment, an item with no fix or an FYI item"""
    want = (
        "B1,H1,H2,L1,G1\n"
        "True 'const requestId = idempotencyKey(order.id);' 'const rate = rates[kind] ?? 0;'\n"
        "False"
    )

    got = snippet(postit.base, POSTIT_SUGGESTIONS)

    assert got == want, f"got {got!r}"


POSTIT_SUGGESTIONS_EDGES = '''
blank = json.loads(json.dumps(interpretation))
blank["items"]["L1"]["fix"] = "```ts\\n   \\n```"
print(",".join(review_render.postit_suggestions(manifest, items_doc, blank)))
ranged = {**manifest, "target": {**manifest["target"], "kind": "range"}}
print(review_render.postit_suggestions(ranged, items_doc, interpretation))
'''


def test_a_blank_fix_and_a_range_target_offer_no_suggestion(postit):
    """pablo-code-review postit: suggestions: a fix with a blank code offers none, and a range target offers none"""
    got = snippet(postit.base, POSTIT_SUGGESTIONS_EDGES)

    assert got == "B1,H1,H2,G1\n{}", f"got {got!r}"


POSTIT_TEXT = '''
payload = {"schema": "s", "comments": [{"draft": "caf\u00e9, \u00bfqu\u00e9? \\"x\\""}]}
text = review_render.postit_text(payload)
print(text)
print(text == review_render.postit_text(payload))
print(json.loads(text) == payload)
'''


def test_the_text_of_a_payload_is_one_compact_line_with_no_escape(postit):
    """pablo-code-review postit: the text of a payload: one compact line, no space after a separator, no escape of a non-ASCII draft, and an exact round trip"""
    got = snippet(postit.base, POSTIT_TEXT)

    assert got == '{"schema":"s","comments":[{"draft":"caf\u00e9, \u00bfqu\u00e9? \\"x\\""}]}\nTrue\nTrue', f"got {got!r}"


# The selection contract: every violation validate_selection and parse_selection report, one case each.

CLEAN = ''


def test_the_payload_of_the_round_is_a_correct_selection(postit):
    """pablo-code-review postit: the payload of the round is a correct selection"""
    got = selection_violations(postit.base, CLEAN)

    assert got == "", f"got {got!r}"


def test_a_selection_that_is_not_an_object_is_rejected(postit):
    """pablo-code-review postit: a selection that is not an object is rejected"""
    got = selection_violations(postit.base, "doc = [doc]")

    assert got == f"{S}$: must be an object", f"got {got!r}"


def test_a_selection_missing_a_top_level_key_is_rejected(postit):
    """pablo-code-review postit: a selection missing a top-level key is rejected"""
    got = selection_violations(postit.base, 'del doc["report"]')

    assert got == f'{S}$: missing key "report"', f"got {got!r}"


def test_a_selection_with_an_extra_top_level_key_is_rejected(postit):
    """pablo-code-review postit: a selection with an extra top-level key is rejected"""
    got = selection_violations(postit.base, 'doc["note"] = "x"')

    assert got == f'{S}$: unknown key "note"', f"got {got!r}"


def test_a_payload_that_still_declares_the_schema_v1_is_rejected(postit):
    """pablo-code-review postit: a payload that still declares the schema v1 is rejected"""
    got = selection_violations(postit.base, 'doc["schema"] = "pablo-code-review/postit/v1"')

    assert got == f'{S}schema: must be "pablo-code-review/postit/v3"', f"got {got!r}"


def test_a_v2_selection_is_refused_for_the_missing_event_and_body(postit):
    """pablo-code-review postit: a v2 selection is refused for the missing event and body"""
    got = selection_violations(postit.base, 'del doc["event"]; del doc["body"]')

    assert got == "\n".join([f'{S}$: missing key "body"', f'{S}$: missing key "event"']), f"got {got!r}"


def test_a_v2_schema_alone_is_refused_with_the_v3_schema(postit):
    """pablo-code-review postit: a v2 schema alone is refused with the v3 schema"""
    got = selection_violations(postit.base, 'doc["schema"] = "pablo-code-review/postit/v2"')

    assert got == f'{S}schema: must be "pablo-code-review/postit/v3"', f"got {got!r}"


EVENT_LINE = f'{S}event: must be one of "COMMENT", "APPROVE", "REQUEST_CHANGES"'


def test_an_event_outside_the_enum_is_refused_case_sensitive(postit):
    """pablo-code-review postit: an event outside the enum is refused, case-sensitive"""
    got = selection_violations(postit.base, 'doc["event"] = "DISMISS"')

    assert got == EVENT_LINE, f"got {got!r}"


def test_a_lowercase_event_is_refused(postit):
    """pablo-code-review postit: a lowercase event is refused"""
    got = selection_violations(postit.base, 'doc["event"] = "approve"')

    assert got == EVENT_LINE, f"got {got!r}"


def test_a_null_event_is_refused(postit):
    """pablo-code-review postit: a null event is refused"""
    got = selection_violations(postit.base, 'doc["event"] = None')

    assert got == EVENT_LINE, f"got {got!r}"


def test_a_review_body_that_is_not_a_string_is_refused_null(postit):
    """pablo-code-review postit: a review body that is not a string is refused (null)"""
    got = selection_violations(postit.base, 'doc["body"] = None')

    assert got == f"{S}body: must be a string", f"got {got!r}"


def test_a_review_body_that_is_not_a_string_is_refused_number(postit):
    """pablo-code-review postit: a review body that is not a string is refused (number)"""
    got = selection_violations(postit.base, 'doc["body"] = 7')

    assert got == f"{S}body: must be a string", f"got {got!r}"


COMMENT_NEEDS = f"{S}comments: a COMMENT review needs a ticked comment or a review body"
CHANGES_NEEDS = f"{S}body: a REQUEST_CHANGES review needs a review body or a general comment"


def test_a_comment_review_with_no_comment_and_an_empty_body_is_refused(postit):
    """pablo-code-review postit: a COMMENT review with no comment and an empty body is refused"""
    got = selection_violations(postit.base, 'doc["comments"] = []')

    assert got == COMMENT_NEEDS, f"got {got!r}"


def test_a_comment_review_with_no_comment_and_a_blank_body_is_refused(postit):
    """pablo-code-review postit: a COMMENT review with no comment and a blank body is refused"""
    got = selection_violations(postit.base, 'doc["comments"] = []; doc["body"] = "  \\n"')

    assert got == COMMENT_NEEDS, f"got {got!r}"


def test_a_comment_review_with_no_comment_and_a_body_is_accepted(postit):
    """pablo-code-review postit: a COMMENT review with no comment and a body is accepted"""
    got = selection_violations(postit.base, 'doc["comments"] = []; doc["body"] = "LGTM"')

    assert got == "", f"got {got!r}"


def test_a_comment_review_with_one_comment_and_an_empty_body_is_accepted(postit):
    """pablo-code-review postit: a COMMENT review with one comment and an empty body is accepted"""
    got = selection_violations(postit.base, 'doc["comments"] = doc["comments"][:1]')

    assert got == "", f"got {got!r}"


def test_an_approve_review_with_no_comment_and_no_body_is_accepted(postit):
    """pablo-code-review postit: an APPROVE review with no comment and no body is accepted"""
    got = selection_violations(postit.base, 'doc["event"] = "APPROVE"; doc["comments"] = []')

    assert got == "", f"got {got!r}"


def test_a_request_changes_review_with_no_comment_and_no_body_is_refused(postit):
    """pablo-code-review postit: a REQUEST_CHANGES review with no comment and no body is refused"""
    got = selection_violations(postit.base, 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = []')

    assert got == CHANGES_NEEDS, f"got {got!r}"


def test_a_request_changes_review_with_an_inline_comment_and_no_body_is_refused(postit):
    """pablo-code-review postit: a REQUEST_CHANGES review with an inline comment and no body is refused"""
    got = selection_violations(
        postit.base, 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = doc["comments"][:1]'
    )

    assert got == CHANGES_NEEDS, f"got {got!r}"


def test_a_request_changes_review_with_a_general_comment_and_no_body_is_accepted(postit):
    """pablo-code-review postit: a REQUEST_CHANGES review with a general comment and no body is accepted"""
    got = selection_violations(
        postit.base, 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = [doc["comments"][7]]'
    )

    assert got == "", f"got {got!r}"


def test_a_request_changes_review_with_a_body_and_no_comment_is_accepted(postit):
    """pablo-code-review postit: a REQUEST_CHANGES review with a body and no comment is accepted"""
    got = selection_violations(
        postit.base, 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = []; doc["body"] = "Please split."'
    )

    assert got == "", f"got {got!r}"


def test_a_suggestion_block_in_a_general_comment_is_refused(postit):
    """pablo-code-review postit: a suggestion block in a general comment is refused"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n```suggestion\\nx\\n```"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_tilde_suggestion_block_in_a_general_comment_is_refused(postit):
    """pablo-code-review postit: a tilde suggestion block in a general comment is refused"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n~~~suggestion\\nx\\n~~~"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_suggestion_block_in_an_inline_comment_is_accepted(postit):
    """pablo-code-review postit: a suggestion block in an inline comment is accepted"""
    got = selection_violations(
        postit.base,
        'doc["comments"][0]["edited"] = True; doc["comments"][0]["draft"] = "Why?\\n\\n```suggestion\\nx\\n```"',
    )

    assert got == "", f"got {got!r}"


def test_a_suggestion_block_in_the_review_body_is_refused(postit):
    """pablo-code-review postit: a suggestion block in the review body is refused"""
    got = selection_violations(postit.base, 'doc["body"] = "Hi\\n```suggestion\\nx\\n```"')

    assert got == BODY_SUGGESTION, f"got {got!r}"


def test_a_crlf_terminated_suggestion_fence_in_a_general_comment_is_refused(postit):
    """pablo-code-review postit: a CRLF-terminated suggestion fence in a general comment is refused"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\r\\n\\r\\n```suggestion\\r\\nx\\r\\n```"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_capitalised_suggestion_fence_in_a_general_comment_is_refused(postit):
    """pablo-code-review postit: a capitalised Suggestion fence in a general comment is refused"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n```Suggestion\\nx\\n```"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_an_upper_case_suggestion_tilde_fence_in_a_general_comment_is_refused(postit):
    """pablo-code-review postit: an upper-case SUGGESTION tilde fence in a general comment is refused"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n~~~SUGGESTION\\nx\\n~~~"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_suggestion_fence_with_a_range_in_its_info_string_is_refused_in_a_general_comment(postit):
    """pablo-code-review postit: a suggestion fence with a range in its info string is refused in a general comment"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n```suggestion:-0+1\\nx\\n```"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_suggestion_fence_with_a_trailing_token_is_refused_in_a_general_comment(postit):
    """pablo-code-review postit: a suggestion fence with a trailing token is refused in a general comment"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n```suggestion extra\\nx\\n```"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_suggestion_fence_indented_three_spaces_is_refused_in_a_general_comment(postit):
    """pablo-code-review postit: a suggestion fence indented three spaces is refused in a general comment"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n   ```suggestion\\nx\\n   ```"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_tilde_suggestion_fence_indented_three_spaces_is_refused_in_a_general_comment(postit):
    """pablo-code-review postit: a tilde suggestion fence indented three spaces is refused in a general comment"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n   ~~~suggestion\\nx\\n~~~"',
    )

    assert got == GENERAL_SUGGESTION, f"got {got!r}"


def test_a_suggestion_fence_indented_four_spaces_is_a_code_block_in_a_general_comment(postit):
    """pablo-code-review postit: a suggestion fence indented four spaces is a code block and is accepted in a general comment"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n    ```suggestion\\n    x\\n    ```"',
    )

    assert got == "", f"got {got!r}"


def test_a_ts_fence_in_a_general_comment_is_accepted(postit):
    """pablo-code-review postit: a ts fence in a general comment is accepted"""
    got = selection_violations(
        postit.base, 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n```ts\\nx\\n```"'
    )

    assert got == "", f"got {got!r}"


def test_a_fence_whose_info_string_only_starts_like_suggestion_is_accepted_in_a_general_comment(postit):
    """pablo-code-review postit: a fence whose info string only starts like suggestion is accepted in a general comment"""
    got = selection_violations(
        postit.base,
        'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\\n\\n```suggestions\\nx\\n```"',
    )

    assert got == "", f"got {got!r}"


def test_a_crlf_terminated_suggestion_fence_in_the_review_body_is_refused(postit):
    """pablo-code-review postit: a CRLF-terminated suggestion fence in the review body is refused"""
    got = selection_violations(postit.base, 'doc["body"] = "Hi\\r\\n```suggestion\\r\\nx\\r\\n```"')

    assert got == BODY_SUGGESTION, f"got {got!r}"


def test_a_capitalised_suggestion_fence_in_the_review_body_is_refused(postit):
    """pablo-code-review postit: a capitalised Suggestion fence in the review body is refused"""
    got = selection_violations(postit.base, 'doc["body"] = "Hi\\n```Suggestion\\nx\\n```"')

    assert got == BODY_SUGGESTION, f"got {got!r}"


def test_a_suggestion_fence_with_a_range_in_the_review_body_is_refused(postit):
    """pablo-code-review postit: a suggestion fence with a range in the review body is refused"""
    got = selection_violations(postit.base, 'doc["body"] = "Hi\\n~~~suggestion:-0+1\\nx\\n~~~"')

    assert got == BODY_SUGGESTION, f"got {got!r}"


def test_a_ts_fence_in_the_review_body_is_accepted(postit):
    """pablo-code-review postit: a ts fence in the review body is accepted"""
    got = selection_violations(postit.base, 'doc["body"] = "Hi\\n```ts\\nx\\n```"')

    assert got == "", f"got {got!r}"


def test_a_crlf_terminated_suggestion_fence_in_an_inline_comment_is_accepted(postit):
    """pablo-code-review postit: a CRLF-terminated suggestion fence in an inline comment is accepted"""
    got = selection_violations(
        postit.base,
        'doc["comments"][0]["edited"] = True; doc["comments"][0]["draft"] = "Why?\\r\\n\\r\\n```suggestion\\r\\nx\\r\\n```"',
    )

    assert got == "", f"got {got!r}"


def test_a_review_level_rule_waits_for_the_other_problems(postit):
    """pablo-code-review postit: a review-level rule waits for the other problems (invalid severity plus empty COMMENT)"""
    got = selection_violations(
        postit.base,
        'doc["comments"][1]["severity"] = "LOW"; doc["comments"] = doc["comments"][1:2]; doc["body"] = ""',
    )

    assert got == f'{S}comments[0].severity: must be "HIGH"', f"got {got!r}"


def test_a_target_other_than_the_one_of_the_manifest_is_rejected(postit):
    """pablo-code-review postit: a target other than the one of the manifest is rejected"""
    got = selection_violations(postit.base, 'doc["target"] = "https://git.example.test/acme/widget/pull/9"')

    assert got == f"{S}target: must be the target of the manifest: https://git.example.test/acme/widget/pull/12", (
        f"got {got!r}"
    )


ROUND_LINE = f"{S}round: must be the round of the manifest: 1"


def test_a_round_other_than_the_one_of_the_manifest_is_rejected(postit):
    """pablo-code-review postit: a round other than the one of the manifest is rejected"""
    got = selection_violations(postit.base, 'doc["round"] = 2')

    assert got == ROUND_LINE, f"got {got!r}"


def test_a_round_written_as_a_boolean_is_not_the_integer_of_the_manifest(postit):
    """pablo-code-review postit: a round written as a boolean is not the integer of the manifest"""
    got = selection_violations(postit.base, 'doc["round"] = True')

    assert got == ROUND_LINE, f"got {got!r}"


def test_a_round_written_as_a_float_is_not_the_integer_of_the_manifest(postit):
    """pablo-code-review postit: a round written as a float is not the integer of the manifest"""
    got = selection_violations(postit.base, 'doc["round"] = 1.0')

    assert got == ROUND_LINE, f"got {got!r}"


def test_a_head_other_than_the_one_of_the_manifest_is_rejected(postit):
    """pablo-code-review postit: a head other than the one of the manifest is rejected"""
    got = selection_violations(postit.base, 'doc["head_sha"] = "f" * 40')

    assert got == f"{S}head_sha: must be the head of the manifest: 0123456789abcdef0123456789abcdef01234567", (
        f"got {got!r}"
    )


def test_a_report_other_than_the_one_of_the_round_is_rejected(postit):
    """pablo-code-review postit: a report other than the one of the round is rejected"""
    got = selection_violations(postit.base, 'doc["report"] = "acme-widget-pr12-r2.md"')

    assert got == f"{S}report: must be the report of the round: acme-widget-pr12-r1.md", f"got {got!r}"


def test_comments_that_are_not_a_list_are_rejected(postit):
    """pablo-code-review postit: comments that are not a list are rejected"""
    got = selection_violations(postit.base, 'doc["comments"] = {"B1": {}}')

    assert got == f"{S}comments: must be a list", f"got {got!r}"


def test_a_comment_that_is_not_an_object_is_rejected(postit):
    """pablo-code-review postit: a comment that is not an object is rejected"""
    got = selection_violations(postit.base, 'doc["comments"].append("B1")')

    assert got == f"{S}comments[12]: must be an object", f"got {got!r}"


def test_a_comment_missing_a_key_is_rejected(postit):
    """pablo-code-review postit: a comment missing a key is rejected"""
    got = selection_violations(postit.base, 'del doc["comments"][0]["end"]')

    assert got == f'{S}comments[0]: missing key "end"', f"got {got!r}"


def test_a_comment_with_an_extra_key_is_rejected(postit):
    """pablo-code-review postit: a comment with an extra key is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][0]["body"] = "x"')

    assert got == f'{S}comments[0]: unknown key "body"', f"got {got!r}"


def test_a_comment_id_that_is_not_a_string_is_rejected(postit):
    """pablo-code-review postit: a comment id that is not a string is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][0]["id"] = 5')

    assert got == f"{S}comments[0].id: must be a string", f"got {got!r}"


def test_a_comment_on_an_id_the_round_does_not_hold_is_rejected(postit):
    """pablo-code-review postit: a comment on an id the round does not hold is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][0]["id"] = "B9"')

    assert got == f"{S}comments[0].id: unknown id B9", f"got {got!r}"


def test_an_id_the_selection_holds_twice_is_reported_at_the_repetition(postit):
    """pablo-code-review postit: an id the selection holds twice is reported at the repetition"""
    got = selection_violations(postit.base, 'doc["comments"][1]["id"] = "B1"')

    assert got == f"{S}comments[1].id: repeated id B1", f"got {got!r}"


def test_a_fyi_item_of_the_round_is_rejected_and_its_fields_are_not_compared(postit):
    """pablo-code-review postit: a FYI item of the round, which the payload leaves out, is rejected and its fields are not compared"""
    got = selection_violations(
        postit.base, 'doc["comments"][0]["id"] = "F1"; doc["comments"][0]["severity"] = "LOW"; doc["comments"][0]["draft"] = "x"'
    )

    assert got == f"{S}comments[0].id: F1 is not eligible for postit", f"got {got!r}"


def test_a_severity_other_than_the_one_of_the_round_is_rejected(postit):
    """pablo-code-review postit: a severity other than the one of the round is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][1]["severity"] = "LOW"')

    assert got == f'{S}comments[1].severity: must be "HIGH"', f"got {got!r}"


def test_a_path_other_than_the_one_of_the_round_is_rejected(postit):
    """pablo-code-review postit: a path other than the one of the round is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][1]["path"] = "src/order.ts"')

    assert got == f'{S}comments[1].path: must be "src/new-util.ts"', f"got {got!r}"


def test_a_start_other_than_the_one_of_the_round_is_rejected(postit):
    """pablo-code-review postit: a start other than the one of the round is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][1]["start"] = 3')

    assert got == f"{S}comments[1].start: must be 2", f"got {got!r}"


def test_an_end_other_than_the_one_of_the_round_is_rejected(postit):
    """pablo-code-review postit: an end other than the one of the round is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][1]["end"] = 9')

    assert got == f"{S}comments[1].end: must be null", f"got {got!r}"


def test_an_end_dropped_where_the_location_is_a_range_is_rejected(postit):
    """pablo-code-review postit: an end dropped where the location is a range is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][0]["end"] = None')

    assert got == f"{S}comments[0].end: must be 32", f"got {got!r}"


# A general comment names no path, no line and no range: the comparison holds against three nulls, and any value where the
# round holds one is rejected.


def test_a_path_written_on_a_general_comment_is_rejected(postit):
    """pablo-code-review postit: a path written on a general comment is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][7]["path"] = "src/new-util.ts"')

    assert got == f"{S}comments[7].path: must be null", f"got {got!r}"


def test_a_start_written_on_a_general_comment_is_rejected(postit):
    """pablo-code-review postit: a start written on a general comment is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][7]["start"] = 3')

    assert got == f"{S}comments[7].start: must be null", f"got {got!r}"


def test_an_end_written_on_a_general_comment_is_rejected(postit):
    """pablo-code-review postit: an end written on a general comment is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][7]["end"] = 3')

    assert got == f"{S}comments[7].end: must be null", f"got {got!r}"


# An inline comment stripped of its path and its line is not a general comment: the selection must carry what the payload
# of its id holds, and the payload of an inline item holds the file and the line.


def test_an_inline_comment_stripped_of_its_location_is_rejected(postit):
    """pablo-code-review postit: an inline comment stripped of its location is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][1]["path"] = None; doc["comments"][1]["start"] = None')

    assert got == "\n".join(
        [f'{S}comments[1].path: must be "src/new-util.ts"', f"{S}comments[1].start: must be 2"]
    ), f"got {got!r}"


def test_a_draft_altered_by_one_character_is_rejected(postit):
    """pablo-code-review postit: a draft altered by one character is rejected"""
    got = selection_violations(postit.base, 'doc["comments"][1]["draft"] = doc["comments"][1]["draft"] + "."')

    assert got == f"{S}comments[1].draft: must be the draft interpretation.json holds", f"got {got!r}"


def test_several_violations_are_reported_all_sorted(postit):
    """pablo-code-review postit: several violations are reported, all, sorted"""
    got = selection_violations(postit.base, 'doc["comments"][1]["severity"] = "LOW"; doc["comments"][1]["draft"] = "x"')

    assert got == "\n".join(
        [
            f"{S}comments[1].draft: must be the draft interpretation.json holds",
            f'{S}comments[1].severity: must be "HIGH"',
        ]
    ), f"got {got!r}"


def test_a_selection_file_that_is_not_json_is_rejected(postit):
    """pablo-code-review postit: a selection file that is not JSON is rejected"""
    got = parse_violations(postit.base, 'text = "{"')

    assert got == f"{S}$: not valid JSON at line 1 column 2", f"got {got!r}"


def test_a_repeated_key_in_the_selection_file_is_rejected(postit):
    """pablo-code-review postit: a repeated key in the selection file is rejected"""
    got = parse_violations(postit.base, 'text = text.replace(\'"target":\', \'"target":"a","target":\', 1)')

    assert got == f'{S}$: duplicate key "target"', f"got {got!r}"


# The command: the round of the pipeline fixture, finalized, with the selection file its payload fills.


def test_a_valid_selection_prints_the_plan_line_one_line_per_comment_in_the_order_of_the_file(
    postit, plan_run, selections
):
    """pablo-code-review postit: a valid selection prints the plan line, one line per comment in the order of the file, the range of a line, location: general for an item that cites none, the edited mark of each and the body of the report, and no stderr"""
    want = "\n".join(
        [
            "B1|BLOCK|src/pay.ts:30-32|false",
            "H1|HIGH|src/new-util.ts:2|false",
            "H2|HIGH|src/order.ts:10-14|false",
            "L1|LOW|src/order.ts:15|false",
            "L2|LOW|src/pay.ts:31-33|false",
            "N1|NIT|src/new-util.ts:3|false",
            "G1|GAP|src/order.ts:10|false",
            "G2|GAP|general|false",
            "Q1|QUESTION|src/new-util.ts:5|false",
            "Q4|QUESTION|general|false",
        ]
    )

    assert plan_run.code == 0, str(plan_run)
    assert plan_holds(plan_run.out, want, selections["dry"], postit.base / "interpretation.json"), (
        f"exit {plan_run.code}, output {plan_run.out!r}, stderr {plan_run.err!r}"
    )
    assert plan_run.err == "", f"exit {plan_run.code}, output {plan_run.out!r}, stderr {plan_run.err!r}"


def test_a_comment_on_a_file_the_diff_does_not_touch_is_refused_before_any_plan(postit, run, selections, recorded):
    """pablo-code-review postit: a comment on a file the diff does not touch is exit 1 with one sorted line per comment naming its id and path, no plan, and gh never called"""
    result = code_review(run, "postit", postit.base, "--selection", selections["full"], env=recorded.env)
    want = "\n".join(
        [
            f"code-review: {selections['full']}: comments[10].start: Q3 is not on a changed line of "
            "tests/checkout.spec.ts",
            f"code-review: {selections['full']}: comments[9].start: Q2 is not on a changed line of src/other.ts",
        ]
    )

    assert result.code == 1, str(result)
    assert result.out == "", str(result)
    assert result.err.rstrip("\n") == want, str(result)
    assert recorded.calls.read_text(encoding="utf-8") == "", f"gh calls {recorded.calls.read_text(encoding='utf-8')!r}"


def test_a_range_outside_every_hunk_of_the_diff_of_the_round_is_refused(postit, run, tmp_path, recorded):
    """pablo-code-review postit: a range that sits outside every hunk of the diff of the round is exit 1 with the line naming B1 and src/pay.ts, no plan, and gh never called"""
    offhunk = shutil.copytree(postit.base, tmp_path / "postit-offhunk")
    patch = offhunk / "diff.patch"
    text = patch.read_text(encoding="utf-8")
    assert "+27,9 @@" in text, f"diff.patch {text[:200]!r}"
    patch.write_text(text.replace("+27,9 @@", "+50,9 @@"), encoding="utf-8")
    selection = write_selection(offhunk, tmp_path / "postit-offhunk-sel.json", 'doc["comments"] = doc["comments"][:1]')
    result = code_review(run, "postit", offhunk, "--selection", selection, env=recorded.env)

    assert result.code == 1, str(result)
    assert result.out == "", str(result)
    assert result.err.rstrip("\n") == (
        f"code-review: {selection}: comments[0].start: B1 is not on a changed line of src/pay.ts"
    ), str(result)
    assert recorded.calls.read_text(encoding="utf-8") == "", f"gh calls {recorded.calls.read_text(encoding='utf-8')!r}"


def test_an_edited_comment_prints_edited_true_and_an_unedited_one_the_draft_of_the_report(
    postit, run, tmp_path, recorded
):
    """pablo-code-review postit: an edited comment prints edited: true and the body the user wrote, an unedited one prints edited: false and the draft of the report, and the plan follows the order of the file"""
    selection = write_selection(
        postit.base,
        tmp_path / "postit-edited.json",
        'kept = {entry["id"]: entry for entry in doc["comments"]}\n'
        'kept["H1"]["edited"] = True\n'
        'kept["H1"]["draft"] = "Could we assert the rounding on a value with three decimals?"\n'
        'doc["comments"] = [kept["H1"], kept["B1"]]',
    )
    result = code_review(run, "postit", postit.base, "--selection", selection, env=recorded.env)
    want = "H1|HIGH|src/new-util.ts:2|true\nB1|BLOCK|src/pay.ts:30-32|false"

    assert result.code == 0, str(result)
    assert plan_holds(result.out, want, selection, postit.base / "interpretation.json"), (
        f"exit {result.code}, output {result.out!r}, stderr {result.err!r}"
    )
    assert result.err == "", f"exit {result.code}, output {result.out!r}, stderr {result.err!r}"


def test_the_command_leaves_the_work_dir_as_it_found_it_and_never_calls_gh(postit, run, tmp_path, recorded):
    """pablo-code-review postit: the command leaves the work dir as it found it and never calls gh"""
    work = shutil.copytree(postit.base, tmp_path / "postit-work")
    selection = write_selection(
        work,
        tmp_path / "postit-edited.json",
        'kept = {entry["id"]: entry for entry in doc["comments"]}\n'
        'kept["H1"]["edited"] = True\n'
        'kept["H1"]["draft"] = "Could we assert the rounding on a value with three decimals?"\n'
        'doc["comments"] = [kept["H1"], kept["B1"]]',
    )
    before = tree_digest(work)
    result = code_review(run, "postit", work, "--selection", selection, env=recorded.env)
    after = tree_digest(work)

    assert result.code == 0, str(result)
    assert after == before, f"work dir changed: {after} vs {before}"
    assert recorded.calls.read_text(encoding="utf-8") == "", f"gh calls {recorded.calls.read_text(encoding='utf-8')!r}"


def test_the_plan_line_names_the_event_and_the_last_line_counts_the_comments_and_carries_the_review_body(plan_run):
    """pablo-code-review postit: the plan line names the event and 10 comments, the last line counts 8 inline and 2 general comments and carries the review body with the two general comments, and no stderr"""
    lines = plan_run.out.split("\n")
    body = (
        "**G2 \u00b7 GAP**\nCould the rounding helper get a test for a value with more than two decimals?\n\n"
        "**Q4 \u00b7 QUESTION**\nIs a negative total an accepted refund flow here?"
    )
    last = (
        "code-review: postit review; event: COMMENT; inline: 8; general: 2; body: "
        + json.dumps(body, ensure_ascii=False)
    )

    assert plan_run.code == 0, str(plan_run)
    assert len(lines) == 13, f"output {plan_run.out!r}"
    assert lines[0] == HEAD + "; event: COMMENT; comments: 10", f"output {plan_run.out!r}"
    assert lines[11] == last, f"output {plan_run.out!r}"
    assert lines[12] == "", f"output {plan_run.out!r}"
    assert plan_run.err == "", f"output {plan_run.out!r}, stderr {plan_run.err!r}"


def test_an_approve_with_no_comment_and_the_body_ship_it_prints_the_event_and_a_review_line(
    postit, run, tmp_path, recorded
):
    """pablo-code-review postit: an APPROVE with no comment and the body Ship it. prints event: APPROVE, comments: 0 and a review line with inline 0, general 0 and the body"""
    selection = write_selection(
        postit.base,
        tmp_path / "postit-approve.json",
        'doc["event"] = "APPROVE"; doc["body"] = "Ship it."; doc["comments"] = []',
    )
    result = code_review(run, "postit", postit.base, "--selection", selection, env=recorded.env)
    want = (
        HEAD + "; event: APPROVE; comments: 0\n"
        'code-review: postit review; event: APPROVE; inline: 0; general: 0; body: "Ship it."'
    )

    assert result.code == 0, str(result)
    assert result.out.rstrip("\n") == want, str(result)
    assert result.err == "", str(result)


def test_a_selection_that_breaks_the_contract_is_refused_with_one_line_per_violation(postit, run, tmp_path):
    """pablo-code-review postit: a selection that breaks the contract is exit 1 with one line per violation, naming the file the command received, and no plan"""
    selection = write_selection(
        postit.base,
        tmp_path / "postit-bad.json",
        'doc["comments"][1]["severity"] = "LOW"; doc["comments"][1]["draft"] += "."',
    )
    result = code_review(run, "postit", postit.base, "--selection", selection)
    want = "\n".join(
        [
            f"code-review: {selection}: comments[1].draft: must be the draft interpretation.json holds",
            f'code-review: {selection}: comments[1].severity: must be "HIGH"',
        ]
    )

    assert result.code == 1, str(result)
    assert result.out == "", str(result)
    assert result.err.rstrip("\n") == want, str(result)


def test_a_selection_whose_edited_body_is_white_space_produces_no_plan(postit, run, tmp_path, recorded):
    """pablo-code-review postit: a selection whose edited body is white space produces no plan, exit 1 with the line of the rule, and leaves the work dir and gh alone"""
    work = shutil.copytree(postit.base, tmp_path / "postit-work")
    selection = write_selection(
        work,
        tmp_path / "postit-blank.json",
        'doc["comments"][0]["edited"] = True; doc["comments"][0]["draft"] = " \\n\\t"',
    )
    before = tree_digest(work)
    result = code_review(run, "postit", work, "--selection", selection, env=recorded.env)
    after = tree_digest(work)

    assert result.code == 1, str(result)
    assert result.out == "", str(result)
    assert result.err.rstrip("\n") == (
        f"code-review: {selection}: comments[0].draft: must be a non-empty string when edited is true"
    ), str(result)
    assert after == before, f"work dir changed: {after} vs {before}"
    assert recorded.calls.read_text(encoding="utf-8") == "", f"gh calls {recorded.calls.read_text(encoding='utf-8')!r}"


# An interpretation.json that breaks its contract is refused with the line of the rule it breaks, never as a traceback:
# the postit step reads the judgment the same way render does.


def test_an_interpretation_item_without_its_draft_is_refused_with_the_missing_key(postit, run, tmp_path, selections):
    """pablo-code-review postit: an interpretation.json item without its draft is exit 1 with the missing key and no traceback"""
    work = shutil.copytree(postit.base, tmp_path / "postit-no-draft")
    path = work / "interpretation.json"
    doc = document(path)
    del doc["items"]["H1"]["draft"]
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    result = code_review(run, "postit", work, "--selection", selections["dry"])

    assert result.code == 1, str(result)
    assert output(result) == 'code-review: interpretation.json: items.H1: missing key "draft"', str(result)


def test_an_item_with_candidates_and_no_decision_is_refused_with_the_decision_line(
    postit, run, tmp_path, selections
):
    """pablo-code-review postit: an item with candidates and no decision is exit 1 with the decision line"""
    work = shutil.copytree(postit.base, tmp_path / "postit-undecided")
    path = work / "interpretation.json"
    doc = document(path)
    doc["items"]["G1"]["no_match_reason"] = None
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    result = code_review(run, "postit", work, "--selection", selections["dry"])

    assert result.code == 1, str(result)
    assert output(result) == (
        "code-review: interpretation.json: items.G1.no_match_reason: must be a single non-empty line when "
        "existing_comment is null and the item has 6 candidate comments"
    ), str(result)


# An item whose draft is null is postable only with a body the user typed: the shared rule refuses the comment left
# unedited, and plans the typed one as edited. The round is the postit one with the draft of L1 cleared.


@pytest.fixture
def null_draft(postit, tmp_path):
    """A copy of the pipeline round with the draft of L1 cleared and its two selections: the unedited and the typed one."""
    work = shutil.copytree(postit.base, tmp_path / "postit-null-draft")
    review_render = renderer()
    path = work / "interpretation.json"
    interpretation = document(path)
    interpretation["items"]["L1"]["draft"] = None
    path.write_text(json.dumps(interpretation, indent=2), encoding="utf-8")
    manifest = document(work / "manifest.json")
    items_doc = document(work / "items.json")
    doc = review_render.postit_payload(manifest, items_doc, interpretation)
    doc["comments"] = [entry for entry in doc["comments"] if entry["id"] == "L1"]
    unedited = work / "selection-unedited.json"
    unedited.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    doc["comments"][0]["edited"] = True
    doc["comments"][0]["draft"] = "Could we bound it?"
    typed = work / "selection-typed.json"
    typed.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return {"work": work, "unedited": unedited, "typed": typed}


def test_an_unedited_comment_of_an_item_with_no_draft_is_refused(null_draft, run, recorded):
    """pablo-code-review postit: an unedited comment of an item with no draft is exit 1 with the line naming the id, no plan, and gh never called"""
    result = code_review(
        run, "postit", null_draft["work"], "--selection", null_draft["unedited"], env=recorded.env
    )

    assert result.code == 1, str(result)
    assert result.out == "", str(result)
    assert result.err.rstrip("\n") == (
        f"code-review: {null_draft['unedited']}: comments[0].draft: L1 has no draft: the body must be a non-empty string"
    ), str(result)
    assert recorded.calls.read_text(encoding="utf-8") == "", f"gh calls {recorded.calls.read_text(encoding='utf-8')!r}"


def test_a_typed_body_for_an_item_with_no_draft_is_planned_as_edited(null_draft, run, recorded):
    """pablo-code-review postit: a typed body for an item with no draft is planned as edited with that body"""
    result = code_review(run, "postit", null_draft["work"], "--selection", null_draft["typed"], env=recorded.env)

    assert result.code == 0, str(result)
    assert (
        'code-review: postit L1; severity: LOW; location: src/order.ts:15; edited: true; body: "Could we bound it?"'
        in result.out.splitlines()
    ), str(result)


def test_a_target_that_is_not_a_pull_request_is_exit_2_before_the_selection_is_read(postit, run, tmp_path):
    """pablo-code-review postit: a target that is not a pull request is exit 2, before the selection is read"""
    work = shutil.copytree(postit.base, tmp_path / "postit-range")
    path = work / "manifest.json"
    doc = document(path)
    doc["target"]["kind"] = "range"
    path.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
    result = code_review(run, "postit", work, "--selection", tmp_path / "absent.json")

    assert result.code == 2, str(result)
    assert output(result) == "code-review: postit requires a pull request target", str(result)


def test_a_call_without_selection_is_exit_2(postit, run):
    """pablo-code-review postit: a call without --selection is exit 2"""
    result = code_review(run, "postit", postit.base)

    assert result.code == 2, str(result)
    assert "the following arguments are required: --selection" in output(result), str(result)


def test_a_selection_file_that_is_not_there_is_exit_2(postit, run, tmp_path):
    """pablo-code-review postit: a selection file that is not there is exit 2"""
    absent = tmp_path / "absent.json"
    result = code_review(run, "postit", postit.base, "--selection", absent)

    assert result.code == 2, str(result)
    assert output(result).startswith(f"code-review: cannot read {absent}: "), str(result)


# The two subcommands of the module and the usage block that names them.


def test_the_postit_command_is_a_subcommand_of_the_module_and_the_usage_block_names_it(run):
    """pablo-code-review postit: the command is a subcommand of the module and the usage block names it"""
    result = code_review(run, "--help")
    help_lines = output(result).splitlines()

    assert any(line.startswith("    postit ") for line in help_lines), f"help {help_lines[:12]}"
    assert "code_review.py postit <work> --selection FILE" in CODE_REVIEW.read_text(encoding="utf-8"), (
        f"help {help_lines[:12]}"
    )


def test_the_serve_command_is_a_subcommand_of_the_module_and_the_usage_block_names_it(run):
    """pablo-code-review serve: the command is a subcommand of the module and the usage block names it"""
    result = code_review(run, "--help")
    help_lines = output(result).splitlines()

    assert any(line.startswith("    serve ") for line in help_lines), f"help {help_lines[:12]}"
    assert "code_review.py serve <work> [--timeout SECONDS]" in CODE_REVIEW.read_text(encoding="utf-8"), (
        f"help {help_lines[:12]}"
    )


# The wiring: the page takes the payload of the round and the reasons of the boxes it left out, and the render step
# computes both and hands them over.


def test_the_page_takes_the_payload_of_the_round_and_the_logins_of_the_items_already_raised(postit):
    """pablo-code-review postit: the page takes the payload of the round and the logins of the items already raised, and render computes both and passes them on"""
    review_render = renderer()
    text = postit.golden.read_text(encoding="utf-8")
    bare = review_render.render_html(text)
    page = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {"B1": "x"})
    empty = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {})
    off = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {}, ["Q2", "Q3"])
    none = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {}, [])
    kw = review_render.render_html(text, {"comments": []}, offdiff=["Q2"])
    anonymous = review_render.render_html(text, None, None, None, ["Q2"])
    source = CODE_REVIEW.read_text(encoding="utf-8")
    detail = f"the page took the payload: {off.count('<script')} vs {bare.count('<script')}"

    assert off.count("<script") == bare.count("<script") + 4, detail
    assert 'id="postit-offdiff">"[\\"Q2\\",\\"Q3\\"]"</script>' in off, detail
    assert off.index('id="postit-suggestions"') < off.index('id="postit-offdiff"'), detail
    assert none == empty, detail
    assert 'id="postit-offdiff"' not in page, detail
    assert 'id="postit-offdiff"' in kw, detail
    assert 'id="postit-offdiff"' not in anonymous, detail
    assert page != bare, detail
    assert page.count("<script") == bare.count("<script") + 3, detail
    assert page.count('id="postit"') == 1, detail
    assert 'id="postit"' not in bare, detail
    assert page.count('id="postit-raised"') == 1, detail
    assert 'id="postit-raised"' not in bare, detail
    assert page.count('id="postit-suggestions"') == 1, detail
    assert 'id="postit-suggestions"' not in bare, detail
    assert page.index('id="postit-raised"') < page.index('id="postit-suggestions"'), detail
    assert 'id="postit-suggestions">"{\\"B1\\":\\"x\\"}"</script>' in page, detail
    assert 'id="postit-suggestions">"{}"</script>' in empty, detail
    assert "postit-blocked" not in page, detail
    assert "review_render.postit_payload(manifest, items_doc, interpretation)" in source, detail
    assert "review_render.raised_by(manifest, items_doc, interpretation, comments)" in source, detail
    assert "postit_blocked" not in source, detail
    assert "review_render.postit_suggestions(manifest, items_doc, interpretation)" in source, detail
    assert "review_render.render_html(everything, postit, raised, suggestions, offdiff)" in source, detail
    assert "offdiff = off_diff_ids(" in source, detail
