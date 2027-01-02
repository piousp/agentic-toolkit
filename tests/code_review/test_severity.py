"""Cases for `severity` and the severity request and finalize of skills/coding/pablo-code-review/scripts/code_review.py."""

import hashlib
import json
import re
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    add_history,
    code_review,
    document,
    output,
)
from support.paths import ROOT

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
WORK = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
INVALID_MERGE = PIPELINE / "invalid" / "merge-not-json.json"
SEVERITY = FIXTURES / "severity"
REVIEWER_AGENT = ROOT / "agents" / "coding" / "code-reviewer" / "AGENT.md"
OK = "code-review: finalize ok; items: 16; verdict: BLOCK"
TODAY = "B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4"
SECTIONS = ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")
INVALID_ANSWERS = (
    ("not-json", "severity.json: not valid JSON at line 2 column 3"),
    ("duplicate-key", 'severity.json: duplicate key "status"'),
    ("not-object", "severity.json: must be a JSON object"),
    ("unknown-key", "severity.json: unknown key extra"),
    ("missing-key", "severity.json: missing key responses"),
    ("wrong-schema", 'severity.json: schema must be "pablo-code-review/severity/v1"'),
    ("other-request", "severity.json: answers another request; rerun the codemode script"),
    ("bad-status", 'severity.json: status must be "rated" or "no_classifier"'),
    ("bad-model", 'severity.json: model must be {"provider": <string>, "id": <string>} when status is rated'),
    ("classifier-model", "severity.json: model must be null and responses empty when status is no_classifier"),
    ("responses-not-list", "severity.json: responses must be a list"),
    (
        "bad-response",
        'severity.json: responses[2]: must be {"request": <number>, "stopReason": <string>, "errorMessage": '
        '<string or null>, "answers": <object>, "usage": <object or null>}',
    ),
    ("no-response", "severity.json: request 1 has no response"),
    ("answered-twice", "severity.json: request 1 answered twice"),
    ("unknown-request", "severity.json: request 2 is not in severity.request.json"),
)


def pipeline_copy(tmp_path, name):
    """A copy of the pipeline work dir named `name`, its reports naming its own diff."""
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WORK / "manifest.json", work / "manifest.json")
    shutil.copyfile(WORK / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (WORK / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    return work


def collected(run, tmp_path, name, merge=None):
    """A collected copy of the pipeline work dir, plus the merge file when given."""
    work = pipeline_copy(tmp_path, name)
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    add_history(work)
    if merge is not None:
        shutil.copyfile(merge, work / "merge.json")
    return work


def request_of(work):
    """The severity request file of `work`, as a document and as its text."""
    text = (work / "severity.request.json").read_text(encoding="utf-8")
    return json.loads(text), text


def state_of(doc, key):
    """The state the request holds for the finding `key`."""
    question = next(finding["question"] for finding in doc["findings"] if finding["key"] == key)
    return doc["requests"][0]["context"]["state"]["findings"][question]


def show(decision):
    """The outcome, label, floor and decided of one decision, as the bash case printed them."""
    return "|".join(str(value) for value in (decision.outcome.value, decision.label, decision.floor, decision.decided))


def row(decision):
    """Every field of one decision, pipe-joined, as the bash case printed one row."""
    return "|".join(
        str(value)
        for value in (
            decision.outcome.value,
            decision.decided,
            decision.label,
            decision.floor,
            decision.probabilities,
            decision.error,
        )
    )


def rating(decision):
    """The outcome, label, floor and decided of one rating of items.json, as the bash case printed them."""
    return "|".join(str(decision[name]) for name in ("outcome", "label", "floor", "decided"))


def decide_of(agent, probabilities):
    """One decision on finding cr.F1 under the floors 0.5 and 0.7 the bash case used."""
    from review_severity import Floors, decide

    return decide("cr.F1", "f1", agent, probabilities, Floors(0.5, 0.7))


def finalized(run, tmp_path, name, answers):
    """A collected round with merge.json, severity run, the answers fixture filled with the request id and finalize run."""
    work = collected(run, tmp_path, f"svf-{name}", MERGE)
    severity = code_review(run, "severity", work)
    assert severity.code == 0, str(severity)
    if answers is not None:
        request_id = document(work / "severity.request.json")["id"]
        text = (SEVERITY / answers).read_text(encoding="utf-8").replace("@REQUEST@", request_id)
        (work / "severity.json").write_text(text, encoding="utf-8")
    result = code_review(run, "finalize", work)
    return work, result


def unrated(run, tmp_path, name):
    """The unrated baseline: a finalized round with no severity file of any kind, its request dropped before the last finalize."""
    work, _ = finalized(run, tmp_path, name, None)
    (work / "severity.request.json").unlink()
    result = code_review(run, "finalize", work)
    return work, result


def trimmed(work):
    """Drop the records from BLOCK to NIT and the groups of `work`, as the empty round of the case needs."""
    records = document(work / "records.json")
    records["records"] = [
        record for record in records["records"] if record["severity"] not in SECTIONS
    ]
    (work / "records.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    (work / "groups.json").write_text(
        '{"schema": "pablo-code-review/groups/v1", "groups": []}', encoding="utf-8"
    )
    return work


def scale_of_contract():
    """The Scale section of the report contract of the code-reviewer agent, as text."""
    text = REVIEWER_AGENT.read_text(encoding="utf-8")
    block = text.split("<!-- REPORT-CONTRACT:BEGIN -->")[1].split("<!-- REPORT-CONTRACT:END -->")[0]
    return block.split("### Scale")[1].split("\n### ")[0]


def test_the_top_label_above_the_change_floor_replaces_the_agents_severity(cr_scripts):
    """pablo-code-review severity: decide: the top label above the change floor replaces the agent's severity"""
    got = show(decide_of("HIGH", {"MEDIUM": 0.78, "HIGH": 0.12, "LOW": 0.05, "BLOCK": 0.03, "NIT": 0.02}))

    assert got == "changed|MEDIUM|0.5|MEDIUM", f"got {got!r}"


def test_the_top_label_equal_to_the_agents_severity_is_confirmed(cr_scripts):
    """pablo-code-review severity: decide: the top label equal to the agent's severity is confirmed"""
    got = show(decide_of("MEDIUM", {"MEDIUM": 0.8, "HIGH": 0.1, "LOW": 0.05, "BLOCK": 0.03, "NIT": 0.02}))

    assert got == "confirmed|MEDIUM|0.5|MEDIUM", f"got {got!r}"


def test_labels_sharing_the_top_probability_are_a_tie_and_the_agents_severity_stands(cr_scripts):
    """pablo-code-review severity: decide: labels sharing the top probability are a tie and the agent's severity stands"""
    decision = decide_of("LOW", {"HIGH": 0.4, "MEDIUM": 0.4, "LOW": 0.1, "BLOCK": 0.05, "NIT": 0.05})
    got = f"{show(decision)} {decision.error}"

    assert got == "tie|None|None|LOW None", f"got {got!r}"


def test_a_top_label_below_the_change_floor_keeps_the_agents_severity(cr_scripts):
    """pablo-code-review severity: decide: a top label below the change floor keeps the agent's severity"""
    got = show(decide_of("LOW", {"MEDIUM": 0.45, "LOW": 0.35, "HIGH": 0.1, "BLOCK": 0.05, "NIT": 0.05}))

    assert got == "below_floor|None|0.5|LOW", f"got {got!r}"


def test_a_top_label_exactly_at_the_change_floor_counts(cr_scripts):
    """pablo-code-review severity: decide: a top label exactly at the change floor counts"""
    got = show(decide_of("HIGH", {"MEDIUM": 0.5, "HIGH": 0.3, "LOW": 0.2}))

    assert got == "changed|MEDIUM|0.5|MEDIUM", f"got {got!r}"


def test_raising_to_block_needs_the_block_floor_reached_exactly_at_0_7(cr_scripts):
    """pablo-code-review severity: decide: raising to BLOCK needs the block floor, reached exactly at 0.7"""
    below = decide_of("HIGH", {"BLOCK": 0.69, "HIGH": 0.2, "MEDIUM": 0.11})
    reached = decide_of("HIGH", {"BLOCK": 0.7, "HIGH": 0.2, "MEDIUM": 0.1})
    got = f"{show(below)} {show(reached)}"

    assert got == "below_floor|None|0.7|HIGH changed|BLOCK|0.7|BLOCK", f"got {got!r}"


def test_lowering_from_block_and_confirming_block_use_the_change_floor(cr_scripts):
    """pablo-code-review severity: decide: lowering from BLOCK and confirming BLOCK use the change floor"""
    lowered = decide_of("BLOCK", {"HIGH": 0.55, "BLOCK": 0.3, "MEDIUM": 0.1, "LOW": 0.03, "NIT": 0.02})
    confirmed = decide_of("BLOCK", {"BLOCK": 0.55, "HIGH": 0.3, "MEDIUM": 0.15})
    got = f"{show(lowered)} {show(confirmed)}"

    assert got == "changed|HIGH|0.5|HIGH confirmed|BLOCK|0.5|BLOCK", f"got {got!r}"


def test_a_label_missing_from_the_probabilities_reads_zero(cr_scripts):
    """pablo-code-review severity: decide: a label missing from the probabilities reads zero"""
    raised = decide_of("HIGH", {"MEDIUM": 0.9})
    confirmed = decide_of("MEDIUM", {"MEDIUM": 0.9})
    got = f"{show(raised)} {show(confirmed)}"

    assert got == "changed|MEDIUM|0.5|MEDIUM confirmed|MEDIUM|0.5|MEDIUM", f"got {got!r}"


def test_unreadable_probabilities_fail_the_finding_name_the_problem_and_keep_the_agents_severity(cr_scripts):
    """pablo-code-review severity: decide: unreadable probabilities fail the finding, name the problem and keep the agent's severity"""
    from review_severity import failed

    bad = [{"CRITICAL": 0.9}, {"HIGH": "0.9"}, {"HIGH": True}, {"HIGH": 1.2}, {"HIGH": -0.1}, None]
    decisions = [decide_of("HIGH", one) for one in bad]
    decisions += [failed("cr.F1", "f1", "HIGH", "no answer for f1")]
    got = ";".join(row(decision) for decision in decisions)
    want = (
        "failed|HIGH|None|None|None|unknown label CRITICAL;"
        "failed|HIGH|None|None|None|HIGH is not a number;"
        "failed|HIGH|None|None|None|HIGH is not a number;"
        "failed|HIGH|None|None|None|HIGH is outside 0 to 1;"
        "failed|HIGH|None|None|None|HIGH is outside 0 to 1;"
        "failed|HIGH|None|None|None|probabilities is not an object;"
        "failed|HIGH|None|None|None|no answer for f1"
    )

    assert got == want, f"got {got!r}, want {want!r}"


def test_the_shipped_floors_and_budgets_are_fixed_and_floors_outside_the_range_are_a_problem(cr_scripts):
    """pablo-code-review severity: decide: the shipped floors are 0.5 and 0.7, the budgets are fixed and floors outside 0 < change <= block <= 1 are a problem"""
    from review_severity import (
        BLOCK_FLOOR,
        CHANGE_FLOOR,
        CONTEXT_LINES,
        DIFF_BYTES,
        FIELD_BYTES,
        INSTRUCTIONS,
        STATE_BYTES,
        Floors,
        floors_problems,
    )

    got = " ".join(
        str(value)
        for value in (
            CHANGE_FLOOR,
            BLOCK_FLOOR,
            STATE_BYTES,
            FIELD_BYTES,
            DIFF_BYTES,
            CONTEXT_LINES,
            floors_problems(Floors(CHANGE_FLOOR, BLOCK_FLOOR)),
            floors_problems(Floors(0.7, 0.5)),
            floors_problems(Floors(0, 0.5)),
            floors_problems(Floors(0.5, 1.2)),
            floors_problems(Floors(0.5, 0.5)),
            INSTRUCTIONS.count("finding {id}"),
            INSTRUCTIONS.count("{id}"),
        )
    )
    problem = "['--change-floor and --block-floor need 0 < change <= block <= 1']"
    want = f"0.5 0.7 16384 1500 2000 3 [] {problem} {problem} {problem} [] 3 4"

    assert got == want, f"got {got!r}, want {want!r}"


def test_the_criteria_are_the_scale_of_the_report_contract_word_for_word_in_scale_order(cr_scripts):
    """pablo-code-review severity: decide: the criteria are the Scale of the report contract word for word, in scale order"""
    from review_severity import CRITERIA

    scale = scale_of_contract().split("\n\n")
    bullets = [part for part in scale if part.startswith("- ")][0].split("\n- ")
    found = {}
    for bullet in bullets:
        name, definition = bullet.removeprefix("- ").split(": ", 1)
        found[name] = " ".join(line.strip() for line in definition.splitlines())

    assert list(found) == list(SECTIONS), f"found {list(found)}"
    assert found == CRITERIA, f"found {found!r}, criteria {CRITERIA!r}"
    assert list(CRITERIA) == list(found), f"criteria order {list(CRITERIA)}, found {list(found)}"


def test_no_criterion_defines_a_severity_by_the_merge_or_by_intent(cr_scripts):
    """pablo-code-review severity: decide: no criterion defines a severity by the merge or by intent"""
    from review_severity import CRITERIA

    offending = [text for text in CRITERIA.values() if "merg" in text or "intent" in text]

    assert not offending, f"criteria {offending!r}"


def test_the_contract_scale_says_what_a_block_and_a_high_require_and_caps_a_test_finding_at_high():
    """pablo-code-review severity: decide: the contract Scale says what a BLOCK and a HIGH require and caps a test finding at HIGH"""
    scale = " ".join(line.strip() for line in scale_of_contract().splitlines() if line.strip())
    needles = (
        "A BLOCK stops the merge until fixed or refuted with evidence; a HIGH is fixed before merge.",
        "at most HIGH",
    )
    missing = [needle for needle in needles if needle not in scale]

    assert not missing, f"scale {scale!r} misses {missing!r}"


def test_the_instructions_cap_a_test_finding_rate_a_name_low_pick_the_lower_of_two_and_name_no_finding_id(cr_scripts):
    """pablo-code-review severity: decide: the instructions cap a test finding, rate a name LOW, pick the lower of two and name no finding id"""
    from review_severity import INSTRUCTIONS

    needles = ("it is never BLOCK", "A finding about a name is LOW", "when two fit, choose the lower", "does not count")
    missing = [needle for needle in needles if needle not in INSTRUCTIONS]
    numbered = re.findall(r"\bf\d+\b", INSTRUCTIONS)

    assert not missing, f"instructions miss {missing!r}"
    assert not numbered, f"instructions name {numbered!r}"


def test_only_findings_from_block_to_nit_are_asked_in_records_order_in_one_request(run, tmp_path):
    """pablo-code-review severity: request: only findings from BLOCK to NIT are asked, in records order, in one request"""
    work = collected(run, tmp_path, "sv-asked")
    result = code_review(run, "severity", work)
    doc, _ = request_of(work)
    got = ",".join("=".join([finding["question"], finding["key"]]) for finding in doc["findings"]) + f" {len(doc['requests'])}"

    assert result.code == 0, str(result)
    assert got == "f1=tr.F2,f2=cr.F4,f3=qa.F2,f4=cr.F2,f5=cr.F3,f6=qa.F1,f7=qa.F3 1", f"got {got!r}, {result}"
    assert output(result) == (
        f"code-review: severity request {work / 'severity.request.json'}; answers {work / 'severity.json'}; "
        "findings: 7; requests: 1"
    ), str(result)


DET_RECORD = {
    "key": "det.F1",
    "source": "det",
    "ref": "F1",
    "agent_severity": "HIGH",
    "severity": "HIGH",
    "title": "style.cyclomatic: charge has a cyclomatic complexity of 24",
    "locations": [{"path": "src/new-util.ts", "start": 2, "end": 2}],
    "fields": [
        ["Rule", "style.cyclomatic"],
        ["Class", "A"],
        ["Value", "24"],
        ["Threshold", "20"],
        ["Detail", "charge has a cyclomatic complexity of 24"],
    ],
    "demoted_from": None,
}


def with_det_record(work):
    """`work` with one det record of a HIGH class A finding in its records, as a checks run leaves it."""
    path = work / "records.json"
    doc = document(path)
    doc["records"].append(DET_RECORD)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return work


def test_a_det_record_is_never_asked_in_the_severity_request(run, tmp_path):
    """pablo-code-review severity: request: a det record is never asked, the request lists the seven reviewer findings"""
    work = with_det_record(collected(run, tmp_path, "sv-det"))
    result = code_review(run, "severity", work)
    doc, _ = request_of(work)
    keys = [finding["key"] for finding in doc["findings"]]

    assert result.code == 0, str(result)
    assert keys == ["tr.F2", "cr.F4", "qa.F2", "cr.F2", "cr.F3", "qa.F1", "qa.F3"], f"got {keys!r}, {result}"
    assert [key for key in keys if key.startswith("det.")] == [], str(result)


def test_rated_reads_the_severity_and_the_source_of_a_record(cr_scripts):
    """pablo-code-review severity: request: rated reads the severity and the source of a record"""
    from report_parsers import Location, Record
    from review_severity import rated

    def make(source, severity, fields=(("Evidence", "e"),)):
        return Record("x.F1", source, "F1", severity, severity, "t", (Location("a.ts", 1, 1),), fields, None)

    severities = [
        rated(make("code-qa", name)) for name in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "QUESTION", "GAP", "FYI")
    ]
    got = (
        f"{severities} {rated(make('code-reviewer', 'LOW'))} {rated(make('tests-reviewer', 'LOW'))} "
        f"{rated(make('det', 'LOW'))} {rated(make('refactor-planner', 'LOW'))}"
    )

    assert got == "[True, True, True, True, True, False, False, False] True True False False", f"got {got!r}"


def test_the_state_holds_only_the_allowlisted_keys_and_never_a_severity(run, tmp_path):
    """pablo-code-review severity: request: the state holds only the allowlisted keys and never a severity"""
    work = collected(run, tmp_path, "sv-state")
    result = code_review(run, "severity", work)
    doc, text = request_of(work)
    allowed = {"location", "summary", "evidence", "trigger", "impact", "failure_scenario", "mutation", "fix", "diff"}
    states = doc["requests"][0]["context"]["state"]["findings"].values()
    got = (
        f"{all(set(one) <= allowed for one in states)} {'agent_severity' in text} "
        f"{any('Section' in one or 'Rule' in one or 'Gate' in one or 'Lens' in one for one in states)}"
    )

    assert result.code == 0, str(result)
    assert got == "True False False", f"got {got!r}, {result}"


def test_each_lanes_labels_map_to_state_keys_and_a_label_outside_the_map_adds_none(run, tmp_path, cr_scripts):
    """pablo-code-review severity: request: each lane's labels map to state keys and a label outside the map adds none"""
    work = collected(run, tmp_path, "sv-lanes")
    result = code_review(run, "severity", work)
    doc, _ = request_of(work)
    lines = [f"{key} {','.join(state_of(doc, key))}" for key in ("cr.F2", "qa.F1", "tr.F2", "cr.F4")]
    lines += [
        f"{state_of(doc, 'cr.F2')['location']} {state_of(doc, 'qa.F1')['location']} {state_of(doc, 'cr.F2')['summary']}",
        f"{state_of(doc, 'cr.F2')['evidence']} | {state_of(doc, 'cr.F2')['fix']}",
    ]
    got = "\n".join(lines)
    want = (
        "cr.F2 location,summary,evidence,trigger,impact,fix,diff\n"
        "qa.F1 location,summary,evidence,failure_scenario,fix,diff\n"
        "tr.F2 location,summary,evidence,mutation,fix,diff\n"
        "cr.F4 location,summary,evidence,diff\n"
        "src/order.ts:12 src/pay.ts:30-32 The catch block returns an empty total\n"
        "`catch (e) { return 0; }` at src/order.ts:12, read in this run | rethrow the error or return a failed result the caller checks"
    )

    from report_parsers import Location, Record
    from review_severity import STATE_LABELS, projection

    fields = (("Premises", "p"), ("Prescription", "r"), ("Evidence", "e"), ("Fix", "f"))
    one = Record("x.F1", "code-qa", "F1", "LOW", "LOW", "t", (Location("a.ts", 1, 1),), fields, None)
    plain, cut = projection(one, "")
    aliased, _ = projection(one, "", {**STATE_LABELS, "Premises": "evidence", "Prescription": "fix"})
    gotp = (
        f"{list(plain)} {plain['evidence']} {plain['fix']} {cut} {list(aliased)} "
        f"{aliased['evidence']!r} {aliased['fix']!r}"
    )

    assert result.code == 0, str(result)
    assert got == want, f"got {got!r}, want {want!r}"
    assert gotp == (
        "['location', 'summary', 'evidence', 'fix'] e f () ['location', 'summary', 'evidence', 'fix'] 'e\\np' 'f\\nr'"
    ), f"gotp {gotp!r}"


def test_the_file_keeps_its_keys_unsorted_and_the_criteria_in_scale_order(run, tmp_path):
    """pablo-code-review severity: request: the file keeps its keys unsorted and the criteria in scale order"""
    work = collected(run, tmp_path, "sv-keys")
    result = code_review(run, "severity", work)
    doc, text = request_of(work)
    first = doc["requests"][0]["context"]["questions"]["f1"]
    at = [text.index(f'"{name}": "') for name in SECTIONS]
    got = f"{list(doc)} {list(first)} {list(first['criteria'])} {at == sorted(at)} {first['type']}"

    assert result.code == 0, str(result)
    assert got == (
        "['schema', 'id', 'source', 'floors', 'budget', 'order', 'findings', 'requests'] "
        "['type', 'instructions', 'criteria'] ['BLOCK', 'HIGH', 'MEDIUM', 'LOW', 'NIT'] True choice"
    ), f"got {got!r}, {result}"


def test_each_question_names_its_own_finding(run, tmp_path):
    """pablo-code-review severity: request: each question names its own finding"""
    work = collected(run, tmp_path, "sv-question")
    result = code_review(run, "severity", work)
    doc, _ = request_of(work)
    asked = doc["requests"][0]["context"]["questions"]["f3"]["instructions"]
    numbered = re.findall(r"\bf\d+\b", asked)
    got = (
        f"{asked.count('finding f3')} {sorted(set(numbered))} {len(numbered)} "
        f"{list(doc['requests'][0]['context']['questions'])}"
    )

    assert result.code == 0, str(result)
    assert got == "3 ['f3'] 4 ['f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7']", f"got {got!r}, {result}"


def test_the_diff_holds_the_cited_lines_widened_by_three_and_a_byte_outside_utf8_becomes_u_fffd(run, tmp_path):
    """pablo-code-review severity: request: the diff holds the cited lines widened by three and a byte outside UTF-8 becomes U+FFFD"""
    cited = collected(run, tmp_path, "sv-cited")
    assert code_review(run, "severity", cited).code == 0
    doc, _ = request_of(cited)
    want = (
        "-  return subtotal;\n"
        "+  try {\n"
        "+    return subtotal - discountFor(code);\n"
        "+  } catch (e) {\n"
        "+    return 0;\n"
        "+  }\n"
        " }"
    )

    work = pipeline_copy(tmp_path, "sv-latin1")
    patch = work / "diff.patch"
    added = b"+  return order.id;"
    patch.write_bytes(patch.read_bytes().replace(added, added + b" // caf\xe9", 1))
    collected_run = code_review(run, "collect", work)
    assert collected_run.code == 0, str(collected_run)
    result = code_review(run, "severity", work)
    latin_doc, latin_text = request_of(work)
    latin = state_of(latin_doc, "cr.F3")["diff"]

    assert result.code == 0, str(result)
    assert state_of(doc, "cr.F2")["diff"] == want, f"diff {state_of(doc, 'cr.F2')['diff']!r}"
    assert ("caf\ufffd" in latin, "\udce9" in latin_text, "\\udce9" in latin_text) == (True, False, False), (
        f"latin {latin!r}"
    )


def test_an_oversize_field_is_cut_at_1500_bytes_and_a_diff_at_2000_ending_with_an_ellipsis(run, tmp_path, cr_scripts):
    """pablo-code-review severity: request: an oversize field is cut at 1500 bytes and a diff at 2000 on a character boundary ending with an ellipsis"""
    work = collected(run, tmp_path, "sv-oversize")
    records = document(work / "records.json")
    for record in records["records"]:
        if record["key"] == "tr.F2":
            record["fields"][0][1] = "\u00e9" * 2500
    (work / "records.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    result = code_review(run, "severity", work)
    doc, _ = request_of(work)
    value = state_of(doc, "tr.F2")["evidence"]
    cut = next(finding["cut"] for finding in doc["findings"] if finding["key"] == "tr.F2")
    others = [finding["cut"] for finding in doc["findings"] if finding["key"] != "tr.F2"]
    got = f"{len(value.encode('utf-8'))} {value[-1]} {value[:-1] == chr(0xE9) * 748} {cut} {others}"

    from report_parsers import Location, Record
    from review_severity import projection

    one = Record("x.F1", "code-qa", "F1", "LOW", "LOW", "t", (Location("a.ts", 1, 1),), (), None)
    state, cut_of = projection(one, "diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,1 +1,1 @@\n+" + "a" * 3000)
    gotd = f"{len(state['diff'].encode('utf-8'))} {state['diff'][-1]} {cut_of}"

    assert result.code == 0, str(result)
    assert got == "1499 \u2026 True ['evidence'] [[], [], [], [], [], []]", f"got {got!r}, {result}"
    assert gotd == "2000 \u2026 ('diff',)", f"gotd {gotd!r}"


def test_the_state_budget_splits_the_findings_greedily_and_a_finding_over_it_alone_gets_its_own_request(run, tmp_path):
    """pablo-code-review severity: request: the state budget splits the findings greedily and a finding over it alone gets its own request"""
    split = collected(run, tmp_path, "sv-split")
    assert code_review(run, "severity", split, "--state-bytes", "2000").code == 0
    doc, _ = request_of(split)
    sizes = [
        len(json.dumps(one["context"]["state"], separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        for one in doc["requests"]
    ]
    members = [
        [finding["question"] for finding in doc["findings"] if finding["request"] == one["request"]]
        for one in doc["requests"]
    ]
    inside = [sorted(one["context"]["state"]["findings"]) for one in doc["requests"]]
    flat = [question for one in members for question in one]
    got = (
        f"{len(doc['requests']) >= 2} "
        f"{all(size <= 2000 or len(one) == 1 for size, one in zip(sizes, members))} "
        f"{members == inside} {flat == [f'f{number}' for number in range(1, 8)]} {doc['budget']['state_bytes']}"
    )

    alone = collected(run, tmp_path, "sv-alone")
    assert code_review(run, "severity", alone, "--state-bytes", "1").code == 0
    doc_alone, _ = request_of(alone)
    gota = (
        f"{len(doc_alone['requests'])} {[finding['request'] for finding in doc_alone['findings']]} "
        f"{[one['request'] for one in doc_alone['requests']]} "
        f"{[len(one['context']['state']['findings']) for one in doc_alone['requests']]}"
    )

    assert got == "True True True True 2000", f"got {got!r}"
    assert gota == "7 [1, 2, 3, 4, 5, 6, 7] [1, 2, 3, 4, 5, 6, 7] [1, 1, 1, 1, 1, 1, 1]", f"gota {gota!r}"


def test_the_request_is_bound_to_records_json_by_its_source_and_its_id_and_stable_under_hash_seeds(run, tmp_path):
    """pablo-code-review severity: request: the request is bound to records.json by its source and its id, and stable under hash seeds"""
    work = collected(run, tmp_path, "sv-bound")
    first = code_review(run, "severity", work, env={"PYTHONHASHSEED": "1"})
    assert first.code == 0, str(first)
    one = (work / "severity.request.json").read_bytes()
    doc = json.loads(one.decode("utf-8"))
    records = (work / "records.json").read_bytes()
    rest = {key: value for key, value in doc.items() if key != "id"}
    canonical = json.dumps(rest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    got = (
        f"{doc['source'] == hashlib.sha256(records).hexdigest()} "
        f"{doc['id'] == hashlib.sha256(canonical).hexdigest()} {len(doc['id'])}"
    )
    second = code_review(run, "severity", work, env={"PYTHONHASHSEED": "2"})

    assert got == "True True 64", f"got {got!r}, {first}"
    assert second.code == 0, str(second)
    assert (work / "severity.request.json").read_bytes() == one, f"severity.request.json differs\n{first}\n{second}"


def test_nothing_to_rate_writes_an_empty_request(run, tmp_path):
    """pablo-code-review severity: request: nothing to rate writes an empty request"""
    work = collected(run, tmp_path, "sv-nothing")
    records = document(work / "records.json")
    records["records"] = [record for record in records["records"] if record["severity"] not in SECTIONS]
    (work / "records.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    result = code_review(run, "severity", work)
    doc, _ = request_of(work)

    assert result.code == 0, str(result)
    assert f"{doc['findings']} {doc['requests']}" == "[] []", f"got {doc['findings']} {doc['requests']}, {result}"
    assert output(result) == (
        f"code-review: severity request {work / 'severity.request.json'}; answers {work / 'severity.json'}; "
        "findings: 0; requests: 0"
    ), str(result)


def test_bad_floors_a_bad_state_budget_or_an_unreadable_file_exit_2_and_write_nothing(run, tmp_path):
    """pablo-code-review severity: request: bad floors, a bad state budget or an unreadable file exit 2 and write nothing"""
    work = collected(run, tmp_path, "sv-bad")
    floors = "code-review: --change-floor and --block-floor need 0 < change <= block <= 1"
    got = ""
    for extra in (
        ("--change-floor", "0"),
        ("--block-floor", "0.4"),
        ("--change-floor", "1.2"),
        ("--change-floor", "abc"),
        ("--state-bytes", "0"),
        ("--state-bytes", "many"),
    ):
        result = code_review(run, "severity", work, *extra)
        got += f"{result.code} {output(result)};"
        if (work / "severity.request.json").exists():
            got += "written;"
    bare = pipeline_copy(tmp_path, "sv-norecords")
    missing = code_review(run, "severity", bare)
    got += f"{missing.code} {output(missing)}"
    records = bare / "records.json"
    want = (
        f"2 {floors};2 {floors};2 {floors};2 {floors};"
        "2 code-review: --state-bytes needs a positive integer;"
        "2 code-review: --state-bytes needs a positive integer;"
        f"2 code-review: cannot read {records}: [Errno 2] No such file or directory: '{records}'"
    )

    assert got == want, f"got {got!r}, want {want!r}"
    assert not (bare / "severity.request.json").exists(), str(missing)


def test_the_floors_and_the_budgets_of_the_run_are_recorded_in_the_request(run, tmp_path):
    """pablo-code-review severity: request: the floors and the budgets of the run are recorded in the request"""
    chosen = collected(run, tmp_path, "sv-floors")
    assert code_review(run, "severity", chosen, "--change-floor", "0.6", "--block-floor", "0.8", "--state-bytes", "5000").code == 0
    doc, _ = request_of(chosen)
    default = collected(run, tmp_path, "sv-defaults")
    assert code_review(run, "severity", default).code == 0
    default_doc, _ = request_of(default)
    got = f"{doc['floors']} {doc['budget']}"
    gotd = f"{default_doc['floors']} {default_doc['budget']}"

    assert got == (
        "{'change': 0.6, 'block': 0.8} {'state_bytes': 5000, 'field_bytes': 1500, 'diff_bytes': 2000, 'context_lines': 3}"
    ), f"got {got!r}"
    assert gotd == (
        "{'change': 0.5, 'block': 0.7} {'state_bytes': 16384, 'field_bytes': 1500, 'diff_bytes': 2000, 'context_lines': 3}"
    ), f"gotd {gotd!r}"


def test_question_takes_the_order_of_the_options_and_keeps_the_wording(cr_scripts):
    """pablo-code-review severity: request: question takes the order of the options and keeps the wording"""
    from report_parsers import SCALE
    from review_severity import question

    normal = question("f2")
    back = question("f2", tuple(reversed(SCALE)))
    got = (
        f"{list(normal['criteria'])} {list(back['criteria'])} {normal['instructions'] == back['instructions']} "
        f"{normal['type'] == back['type']} {normal['criteria'] == dict(back['criteria'])}"
    )

    assert got == (
        "['BLOCK', 'HIGH', 'MEDIUM', 'LOW', 'NIT'] ['NIT', 'LOW', 'MEDIUM', 'HIGH', 'BLOCK'] True True True"
    ), f"got {got!r}"


def test_build_request_takes_the_order_of_the_options_and_changes_nothing_else(run, tmp_path, cr_scripts):
    """pablo-code-review severity: request: build_request takes the order of the options and changes nothing else"""
    import review_model
    from report_parsers import SCALE
    from review_severity import Floors, build_request, request_text

    work = collected(run, tmp_path, "sv-order")
    records = tuple(review_model.record_of(one) for one in document(work / "records.json")["records"])
    diff = (work / "diff.patch").read_bytes().decode("utf-8", "surrogateescape")
    floors = Floors(0.5, 0.7)
    normal = build_request([(records, diff)], floors, "s")
    default = build_request([(records, diff)], floors, "s", order=SCALE)
    back = build_request([(records, diff)], floors, "s", order=tuple(reversed(SCALE)))
    criteria = [list(one["criteria"]) for one in normal["requests"] for one in one["context"]["questions"].values()]
    criteria_back = [list(one["criteria"]) for one in back["requests"] for one in one["context"]["questions"].values()]
    got = (
        f"{normal == default} {request_text(normal) == request_text(default)} "
        f"{[one['context']['state'] for one in normal['requests']] == [one['context']['state'] for one in back['requests']]} "
        f"{[list(one['context']['questions']) for one in normal['requests']] == [list(one['context']['questions']) for one in back['requests']]} "
        f"{normal['findings'] == back['findings']} {set(map(tuple, criteria))} {set(map(tuple, criteria_back))}"
    )

    assert got == (
        "True True True True True {('BLOCK', 'HIGH', 'MEDIUM', 'LOW', 'NIT')} "
        "{('NIT', 'LOW', 'MEDIUM', 'HIGH', 'BLOCK')}"
    ), f"got {got!r}"


def test_the_order_of_the_options_is_recorded_after_the_budget_and_moves_the_id(run, tmp_path, cr_scripts):
    """pablo-code-review severity: request: the order of the options is recorded after the budget and moves the id"""
    import review_model
    from report_parsers import SCALE
    from review_severity import Floors, build_request

    work = collected(run, tmp_path, "sv-order-id")
    records = tuple(review_model.record_of(one) for one in document(work / "records.json")["records"])
    diff = (work / "diff.patch").read_bytes().decode("utf-8", "surrogateescape")
    floors = Floors(0.5, 0.7)
    normal = build_request([(records, diff)], floors, "s")
    again = build_request([(records, diff)], floors, "s")
    back = build_request([(records, diff)], floors, "s", order=tuple(reversed(SCALE)))
    got = (
        f"{normal['order'] == list(SCALE)} {back['order'] == list(reversed(SCALE))} {list(normal)[:6]} "
        f"{normal['id'] == again['id']} {normal['id'] != back['id']}"
    )

    assert got == "True True ['schema', 'id', 'source', 'floors', 'budget', 'order'] True True", f"got {got!r}"


def test_decided_severities_replace_the_agents_before_the_merge_and_the_convergence(run, tmp_path):
    """pablo-code-review severity: finalize: decided severities replace the agents' before the merge and the convergence"""
    work, result = finalized(run, tmp_path, "decisive", "answers/decisive.json")
    doc = document(work / "items.json")
    heads = {item["id"]: "+".join(sorted(member["key"] for member in item["members"])) for item in doc["items"][:6]}
    tr = [member for item in doc["items"] for member in item["members"] if member["key"] == "tr.F2"][0]
    got = "\n".join(
        [
            ",".join(item["id"] for item in doc["items"]),
            ";".join(f"{key}={value}" for key, value in heads.items()),
            f"{doc['items'][1]['raised_from']} {doc['verdict']}",
            f"{tr['severity']} {tr['agent_severity']}",
        ]
    )
    want = (
        "B1,H1,M1,M2,L1,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4\n"
        "B1=qa.F1;H1=cr.F2+qa.F2;M1=tr.F2;M2=cr.F3;L1=qa.F3;N1=cr.F4\n"
        "MEDIUM BLOCK\n"
        "MEDIUM HIGH"
    )

    assert result.code == 0, str(result)
    assert got == want, f"got {got!r}, want {want!r}, {result}"


def test_items_json_records_one_decision_per_finding_with_the_model_the_floors_and_the_stderr_summary(run, tmp_path):
    """pablo-code-review severity: finalize: items.json records one decision per finding with the model, the floors and the stderr summary, and stdout is unchanged"""
    work, result = finalized(run, tmp_path, "ratings", "answers/decisive.json")
    doc = document(work / "items.json")
    ratings = doc["ratings"]
    by_key = {decision["key"]: decision for decision in ratings["decisions"]}
    got = "\n".join(
        [
            json.dumps(by_key["tr.F2"], sort_keys=True),
            f"{len(ratings['decisions'])} {[one['question'] for one in ratings['decisions']]} "
            f"{all(len(one) == 9 for one in ratings['decisions'])}",
            f"{json.dumps(ratings['model'], sort_keys=True)} {json.dumps(ratings['floors'], sort_keys=True)} "
            f"{doc['schema']} {sorted(ratings)}",
        ]
    )
    want = (
        '{"agent": "HIGH", "decided": "MEDIUM", "error": null, "floor": 0.5, "key": "tr.F2", "label": "MEDIUM", '
        '"outcome": "changed", "probabilities": {"BLOCK": 0.03, "HIGH": 0.12, "LOW": 0.05, "MEDIUM": 0.78, '
        '"NIT": 0.02}, "question": "f1"}\n'
        "7 ['f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7'] True\n"
        '{"id": "classifier-a", "provider": "example"} {"block": 0.7, "change": 0.5} pablo-code-review/items/v1 '
        "['decisions', 'floors', 'model']"
    )

    assert result.code == 0, str(result)
    assert got == want, f"got {got!r}, want {want!r}"
    assert result.out.strip() == OK, str(result)
    assert result.err.strip() == (
        "code-review: severity rated 7 findings with example/classifier-a; changed 2, confirmed 5, abstained 0, failed 0"
    ), str(result)


def test_a_tie_is_an_abstention_and_the_agents_severity_stands(run, tmp_path):
    """pablo-code-review severity: finalize: a tie is an abstention and the agent's severity stands"""
    work, result = finalized(run, tmp_path, "tie", "answers/tie.json")
    doc = document(work / "items.json")
    by_key = {decision["key"]: decision for decision in doc["ratings"]["decisions"]}
    got = f"{rating(by_key['tr.F2'])} {rating(by_key['cr.F3'])}"
    ids = ",".join(item["id"] for item in doc["items"])

    assert result.code == 0, str(result)
    assert got == "tie|None|None|HIGH confirmed|LOW|0.5|LOW", f"got {got!r}, {result}"
    assert ids == TODAY, f"ids {ids!r}, {result}"
    assert result.err.strip() == (
        "code-review: severity rated 7 findings with example/classifier-a; changed 0, confirmed 6, abstained 1, failed 0"
    ), str(result)


def test_a_top_label_below_the_change_floor_keeps_the_agents_severity_in_finalize(run, tmp_path):
    """pablo-code-review severity: finalize: a top label below the change floor keeps the agent's severity"""
    work, result = finalized(run, tmp_path, "below", "answers/below-floor.json")
    doc = document(work / "items.json")
    by_key = {decision["key"]: decision for decision in doc["ratings"]["decisions"]}
    got = f"{rating(by_key['tr.F2'])} {rating(by_key['cr.F3'])}"
    ids = ",".join(item["id"] for item in doc["items"])

    assert result.code == 0, str(result)
    assert got == "below_floor|None|0.5|HIGH below_floor|None|0.5|LOW", f"got {got!r}, {result}"
    assert ids == TODAY, f"ids {ids!r}, {result}"
    assert result.err.strip() == (
        "code-review: severity rated 7 findings with example/classifier-a; changed 0, confirmed 5, abstained 2, failed 0"
    ), str(result)


def test_raising_to_block_needs_the_block_floor_from_the_request(run, tmp_path):
    """pablo-code-review severity: finalize: raising to BLOCK needs the block floor from the request"""
    work, result = finalized(run, tmp_path, "block", "answers/block-floor.json")
    doc = document(work / "items.json")
    by_key = {decision["key"]: decision for decision in doc["ratings"]["decisions"]}
    got = f"{rating(by_key['tr.F2'])} {rating(by_key['cr.F3'])}"
    ids = ",".join(item["id"] for item in doc["items"])
    lead = f"{doc['items'][0]['members'][0]['key']} {doc['items'][1]['members'][0]['key']}"

    assert result.code == 0, str(result)
    assert got == "below_floor|None|0.7|HIGH changed|BLOCK|0.7|BLOCK", f"got {got!r}, {result}"
    assert ids == "B1,B2,H1,H2,L1,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4", f"ids {ids!r}, {result}"
    assert lead == "cr.F3 qa.F1", f"lead {lead!r}, {result}"
    assert result.err.strip() == (
        "code-review: severity rated 7 findings with example/classifier-a; changed 1, confirmed 5, abstained 1, failed 0"
    ), str(result)


def test_a_failed_call_keeps_every_severity_and_records_its_error(run, tmp_path):
    """pablo-code-review severity: finalize: a failed call keeps every severity and records its error"""
    work, result = finalized(run, tmp_path, "failed", "answers/failed.json")
    doc = document(work / "items.json")
    decisions = doc["ratings"]["decisions"]
    got = (
        f"{sorted({one['outcome'] for one in decisions})} "
        f"{sorted({str(one['probabilities']) for one in decisions})} "
        f"{sorted({one['error'] for one in decisions})} "
        f"{all(one['decided'] == one['agent'] and one['floor'] is None and one['label'] is None for one in decisions)}"
    )
    ids = ",".join(item["id"] for item in doc["items"])

    assert result.code == 0, str(result)
    assert got == "['failed'] ['None'] ['stopReason error: provider unavailable'] True", f"got {got!r}, {result}"
    assert ids == TODAY, f"ids {ids!r}, {result}"
    assert result.err.strip() == (
        "code-review: severity rated 7 findings with example/classifier-a; changed 0, confirmed 0, abstained 0, failed 7"
    ), str(result)


def test_a_missing_answer_fails_only_its_finding(run, tmp_path):
    """pablo-code-review severity: finalize: a missing answer fails only its finding"""
    work, result = finalized(run, tmp_path, "missing", "answers/missing-answer.json")
    doc = document(work / "items.json")
    by_key = {decision["key"]: decision for decision in doc["ratings"]["decisions"]}
    failed = sorted(one["key"] for one in doc["ratings"]["decisions"] if one["outcome"] == "failed")
    got = f"{rating(by_key['qa.F2'])} {by_key['qa.F2']['error']} {failed}"

    assert result.code == 0, str(result)
    assert got == "failed|None|None|LOW no answer for f3 ['qa.F2']", f"got {got!r}, {result}"
    assert result.err.strip() == (
        "code-review: severity rated 7 findings with example/classifier-a; changed 2, confirmed 4, abstained 0, failed 1"
    ), str(result)


def test_no_request_keeps_todays_behavior_byte_for_byte(run, tmp_path):
    """pablo-code-review severity: finalize: no request keeps today's behavior byte for byte"""
    work, result = unrated(run, tmp_path, "plain")
    doc = document(work / "items.json")

    assert result.code == 0, str(result)
    assert result.out.strip() == OK, str(result)
    assert result.err == "", str(result)
    assert "ratings" not in doc, f"ratings {doc.get('ratings')!r}"


def test_no_classifier_prints_one_notice_and_leaves_the_round_unrated(run, tmp_path):
    """pablo-code-review severity: finalize: no classifier prints one notice and leaves the round unrated"""
    baseline, _ = unrated(run, tmp_path, "plain-noclassifier")
    work, result = finalized(run, tmp_path, "noclassifier", "answers/no-classifier.json")

    assert result.code == 0, str(result)
    assert result.out.strip() == OK, str(result)
    assert result.err.strip() == "code-review: severity kept as the agents proposed: no classifier", str(result)
    assert (work / "items.json").read_bytes() == (baseline / "items.json").read_bytes(), f"items.json differs, {result}"
    assert (work / "interpretation.template.json").read_bytes() == (
        baseline / "interpretation.template.json"
    ).read_bytes(), f"interpretation.template.json differs, {result}"


def test_a_request_without_severity_json_prints_one_notice_and_leaves_the_round_unrated(run, tmp_path):
    """pablo-code-review severity: finalize: a request without severity.json prints one notice and leaves the round unrated"""
    baseline, _ = unrated(run, tmp_path, "plain-nofile")
    work, result = finalized(run, tmp_path, "nofile", None)

    assert result.code == 0, str(result)
    assert result.out.strip() == OK, str(result)
    assert result.err.strip() == "code-review: severity kept as the agents proposed: no severity.json", str(result)
    assert (work / "items.json").read_bytes() == (baseline / "items.json").read_bytes(), f"items.json differs, {result}"


def test_a_request_with_no_finding_is_ignored_whatever_severity_json_holds(run, tmp_path):
    """pablo-code-review severity: finalize: a request with no finding is ignored, whatever severity.json holds"""
    first = trimmed(collected(run, tmp_path, "svf-empty"))
    severity = code_review(run, "severity", first)
    assert severity.code == 0, str(severity)
    (first / "severity.json").write_text('{"schema": "pablo-code-review/severity/v1"}', encoding="utf-8")
    result = code_review(run, "finalize", first)
    second = trimmed(collected(run, tmp_path, "svf-empty2"))
    plain = code_review(run, "finalize", second)

    assert plain.code == 0, str(plain)
    assert result.code == 0, str(result)
    assert result.err == "", str(result)
    assert (first / "items.json").read_bytes() == (second / "items.json").read_bytes(), f"items.json differs, {result}"
    assert (first / "items.json").stat().st_size > 0, f"items.json empty, {result}"
    assert "ratings" not in document(first / "items.json"), f"ratings {document(first / 'items.json').get('ratings')!r}"


def test_answers_to_another_request_exit_1_and_write_nothing(run, tmp_path):
    """pablo-code-review severity: finalize: answers to another request exit 1 and write nothing"""
    work, _ = finalized(run, tmp_path, "other", "answers/decisive.json")
    text = (work / "severity.json").read_text(encoding="utf-8")
    (work / "severity.json").write_text(
        re.sub(r'"request": "[0-9a-f]*"', '"request": "0000"', text), encoding="utf-8"
    )
    (work / "items.json").unlink()
    result = code_review(run, "finalize", work)

    assert result.code == 1, str(result)
    assert result.err.strip() == (
        "code-review: severity.json: answers another request; rerun the codemode script"
    ), str(result)
    assert result.out == "", str(result)
    assert not (work / "items.json").exists(), str(result)


def test_a_request_built_from_another_records_json_exits_1(run, tmp_path):
    """pablo-code-review severity: finalize: a request built from another records.json exits 1"""
    work, _ = finalized(run, tmp_path, "stale", "answers/decisive.json")
    with (work / "records.json").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    (work / "items.json").unlink()
    result = code_review(run, "finalize", work)

    assert result.code == 1, str(result)
    assert result.err.strip() == (
        "code-review: severity.request.json: built from another records.json; rerun severity and the codemode script"
    ), str(result)
    assert not (work / "items.json").exists(), str(result)


def test_every_severity_json_violation_is_one_exact_line_and_one_pass_lists_severity_json_before_merge_json(run, tmp_path):
    """pablo-code-review severity: finalize: every severity.json violation is one exact line and one pass lists severity.json before merge.json"""
    bad = ""
    for name, line in INVALID_ANSWERS:
        work, result = finalized(run, tmp_path, f"bad-{name}", f"invalid/{name}.json")
        stderr = result.err.strip()
        if not (result.code == 1 and stderr == f"code-review: {line}" and not (work / "items.json").exists()):
            bad += f" [{name}: exit {result.code}, stderr '{stderr}']"
    work, _ = finalized(run, tmp_path, "both", "invalid/other-request.json")
    shutil.copyfile(INVALID_MERGE, work / "merge.json")
    result = code_review(run, "finalize", work)
    got = result.err.strip()
    want = (
        "code-review: severity.json: answers another request; rerun the codemode script\n"
        "code-review: merge.json: not valid JSON at line 3 column 1"
    )

    assert bad == "", f"bad:{bad}"
    assert result.code == 1, str(result)
    assert got == want, f"both: exit {result.code} {got!r}"


def test_items_json_is_stable_under_hash_seeds(run, tmp_path):
    """pablo-code-review severity: finalize: items.json is stable under hash seeds"""
    work, initial = finalized(run, tmp_path, "seed1", "answers/decisive.json")
    assert initial.code == 0, str(initial)
    one = code_review(run, "finalize", work, env={"PYTHONHASHSEED": "1"})
    assert one.code == 0, str(one)
    (work / "one.json").write_bytes((work / "items.json").read_bytes())
    two = code_review(run, "finalize", work, env={"PYTHONHASHSEED": "2"})

    assert two.code == 0, str(two)
    assert (work / "one.json").read_bytes() == (work / "items.json").read_bytes(), f"items.json differs\n{one}\n{two}"
    assert (work / "one.json").stat().st_size > 0, str(one)
