"""Cases for `finalize` of skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    SCRIPTS,
    add_history,
    code_review,
    document,
    output,
    record,
)

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
WORK = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
INVALID = PIPELINE / "invalid"
MERGE_SCHEMA = "pablo-code-review/merge/v1"

TEMPLATE = {
    "schema": "pablo-code-review/interpretation/v2",
    "objectives": [],
    "mermaid": {"nodes": {"n1": "", "n2": "", "n3": ""}, "edges": []},
    "items": {
        i: {
            "explanation": "",
            "example": None,
            "fix": None,
            "draft": None,
            "existing_comment": None,
            "no_match_reason": None,
            "candidates": [],
        }
        for i in "B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4".split(",")
    },
    "prior": [],
}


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


def handwork(tmp_path, name, fixture):
    """A copy of the hand-built work dir `fixture` of the pipeline fixture, named `name`."""
    work = tmp_path / name
    work.mkdir(parents=True, exist_ok=True)
    for path in (PIPELINE / fixture).glob("*.json"):
        shutil.copyfile(path, work / path.name)
    return work


def collected(run, tmp_path, name, merge=MERGE):
    """A collected copy of the pipeline work dir, plus the merge file when it is not None."""
    work = pipeline_copy(tmp_path, name)
    result = code_review(run, "collect", work)
    assert result.code == 0, str(result)
    add_history(work)
    if merge is not None:
        shutil.copyfile(merge, work / "merge.json")
    return work


def finalized(run, tmp_path, name):
    """A collected copy of the pipeline work dir, merged and finalized."""
    work = collected(run, tmp_path, name)
    result = code_review(run, "finalize", work)
    assert result.code == 0, str(result)
    return work


def rejected(run, work, merge_file, want):
    """Run finalize over `work` with `merge_file` as its merge file and check the rejection."""
    shutil.copyfile(INVALID / merge_file, work / "merge.json")
    result = code_review(run, "finalize", work)

    assert result.code == 1, str(result)
    assert output(result) == want, f"output {output(result)!r}, want {want!r}"
    assert not (work / "items.json").exists(), str(result)
    assert not (work / "interpretation.template.json").exists(), str(result)


def converged_of(pairs):
    """converged() over one tests-reviewer record per agent and severity."""
    from report_parsers import Location, Record
    from review_model import converged

    records = tuple(
        Record(f"{source}.{severity}", source, "F1", "x", severity, "x", (Location("src/a.ts", 3, 3),), (), None)
        for source, severity in pairs
    )
    return converged(records)


def items_of(severity):
    """Two code-qa records at `severity`, merged by an empty merge file and numbered."""
    from report_parsers import Location, Record
    from review_model import apply_merge, number

    def one(key):
        return Record(key, "code-qa", key, "x", severity, key, (Location("src/a.ts", 3, 3),), (), None)

    return number(apply_merge((one("qa.F1"), one("qa.F2")), (), {"schema": MERGE_SCHEMA, "decisions": []}))


def agents_of(**verdicts):
    """The agents block of records.json for the agents and verdicts given."""
    return {name.replace("_", "-"): {"status": "reviewed", "verdict": token} for name, token in verdicts.items()}


def verdict_of(items, agents=None):
    """The verdict string of `items` under `agents`."""
    from review_model import verdict

    return verdict(items, agents)[0]


MISSING_FILES = [
    ("groups.json", "a missing groups.json is an environment error"),
    ("manifest.json", "a missing manifest.json is an environment error"),
]

REJECTED = [
    (
        "several",
        "every violation is reported in one run, sorted",
        "merge-several.json",
        None,
        "code-review: merge.json: g1: cr.F2 is in no subset\n"
        "code-review: merge.json: g1: qa.F9 is not a member of g1\n"
        "code-review: merge.json: g9: unknown group",
    ),
    (
        "missing-member",
        "a member left out is rejected",
        "merge-missing-member.json",
        None,
        "code-review: merge.json: g1: cr.F2 is in no subset",
    ),
    (
        "invented-key",
        "a key outside the group is rejected",
        "merge-invented-key.json",
        None,
        "code-review: merge.json: g1: qa.F9 is not a member of g1",
    ),
    (
        "same-source",
        "two records of one agent in a subset are rejected",
        "merge-same-source.json",
        "merge.work",
        "code-review: merge.json: g1: subset 2 holds more than one record of tests-reviewer: tr.F1, tr.F2",
    ),
    (
        "multiline",
        "a reason of more than one line is rejected",
        "merge-multiline-reason.json",
        "merge.work",
        "code-review: merge.json: g1: reason must be one non-empty line",
    ),
    (
        "two-subsets",
        "a member in two subsets is rejected",
        "merge-two-subsets.json",
        None,
        "code-review: merge.json: g1: qa.F2 is in two subsets",
    ),
    (
        "empty-subset",
        "an empty subset is rejected",
        "merge-empty-subset.json",
        None,
        "code-review: merge.json: g1: subset 2 is empty",
    ),
    (
        "groups",
        "a group decided twice or unknown is rejected, all reported sorted",
        "merge-groups.json",
        None,
        "code-review: merge.json: g1: decided twice\ncode-review: merge.json: g9: unknown group",
    ),
    (
        "bad-reason",
        "an empty reason is rejected",
        "merge-bad-reason.json",
        None,
        "code-review: merge.json: g1: reason must be one non-empty line",
    ),
    (
        "top-level",
        "a wrong schema or an unknown top-level key is rejected",
        "merge-top-level.json",
        None,
        'code-review: merge.json: schema must be "pablo-code-review/merge/v1"\n'
        "code-review: merge.json: unknown key notes",
    ),
    (
        "no-decisions",
        "a missing top-level key is rejected",
        "merge-no-decisions.json",
        None,
        "code-review: merge.json: missing key decisions",
    ),
    (
        "shape",
        "a decision of the wrong shape is rejected",
        "merge-shape.json",
        None,
        'code-review: merge.json: decisions[1]: must be {"group": <string>, "items": [[<record key>, ...], ...], "reason": <string>}\n'
        "code-review: merge.json: g1: has no decision\n"
        "code-review: merge.json: g2: unknown group",
    ),
    (
        "duplicate-keys",
        "a duplicate JSON object key is rejected",
        "merge-duplicate-keys.json",
        None,
        'code-review: merge.json: duplicate key "reason"',
    ),
    (
        "not-json",
        "a merge.json that is not JSON is rejected",
        "merge-not-json.json",
        None,
        "code-review: merge.json: not valid JSON at line 3 column 1",
    ),
    (
        "array",
        "a merge.json that is not an object is rejected",
        "merge-array.json",
        None,
        "code-review: merge.json: must be a JSON object",
    ),
    (
        "decisions-not-list",
        "decisions that are not a list are rejected",
        "merge-decisions-not-list.json",
        None,
        "code-review: merge.json: decisions must be a list",
    ),
]


def ids_of(cases):
    """The case ids, each the label the bash runner printed for that case."""
    return [f"pablo-code-review finalize: {case[1]}" for case in cases]


@pytest.mark.parametrize("name,label", MISSING_FILES, ids=ids_of(MISSING_FILES))
def test_a_missing_records_input_is_an_environment_error(run, tmp_path, name, label):
    """pablo-code-review finalize: a missing file the round reads is an environment error"""
    work = collected(run, tmp_path, f"fin-missing-{name}")
    (work / name).unlink()
    result = code_review(run, "finalize", work)

    assert result.code == 2, str(result)
    assert output(result).startswith(f"code-review: cannot read {work / name}: "), str(result)
    assert not (work / "items.json").exists(), str(result)


@pytest.mark.parametrize("name,label,merge_file,fixture,want", REJECTED, ids=ids_of(REJECTED))
def test_a_merge_file_that_breaks_the_contract_is_rejected(run, tmp_path, name, label, merge_file, fixture, want):
    """pablo-code-review finalize: a merge.json that breaks the contract is rejected with every violation on its own line"""
    work = collected(run, tmp_path, f"fin-{name}") if fixture is None else handwork(tmp_path, f"fin-{name}", fixture)
    rejected(run, work, merge_file, want)


def test_ids_follow_severity_then_location(run, tmp_path):
    """pablo-code-review finalize: ids follow severity then location"""
    work = collected(run, tmp_path, "fin-ids")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    ids = ",".join(item["id"] for item in document(work / "items.json")["items"])
    assert ids == "B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4", f"ids {ids!r}, {result}"


def test_a_round_collected_before_code_qa_lost_its_coverage_section_still_finalizes_its_gaps(run, tmp_path):
    """pablo-code-review finalize: a round collected before code-qa lost its coverage section still finalizes its gaps"""
    work = collected(run, tmp_path, "fin-history")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: finalize ok; items: 16; verdict: BLOCK", str(result)
    gaps = ",".join(
        f"{item['id']}:{item['members'][0]['key']}" for item in document(work / "items.json")["items"] if item["severity"] == "GAP"
    )
    assert gaps == "G1:tr.G1,G2:qa.C3", f"gaps {gaps!r}, {result}"


def test_a_live_round_holds_only_the_tests_reviewer_gap(run, tmp_path):
    """pablo-code-review finalize: a live round holds only the tests-reviewer gap"""
    work = pipeline_copy(tmp_path, "fin-live")
    collect = code_review(run, "collect", work)
    assert collect.code == 0, str(collect)
    shutil.copyfile(MERGE, work / "merge.json")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: finalize ok; items: 15; verdict: BLOCK", str(result)
    items = document(work / "items.json")["items"]
    ids = ",".join(item["id"] for item in items)
    assert ids == "B1,H1,H2,L1,L2,N1,G1,Q1,Q2,Q3,Q4,F1,F2,F3,F4", f"ids {ids!r}, {result}"
    sources = [item["sources"] for item in items if item["id"] == "G1"]
    assert sources == [["tests-reviewer"]], f"sources {sources!r}, {result}"


def test_the_verdict_comes_from_final_severities(run, tmp_path):
    """pablo-code-review finalize: the verdict comes from final severities"""
    work = collected(run, tmp_path, "fin-verdict")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    doc = document(work / "items.json")
    got = doc["verdict"] + " " + ",".join(f"{key}={value}" for key, value in doc["counts"].items())
    assert output(result) == "code-review: finalize ok; items: 16; verdict: BLOCK", str(result)
    assert got == "BLOCK BLOCK=1,FYI=4,GAP=2,HIGH=2,LOW=2,MEDIUM=0,NIT=1,QUESTION=4", f"got {got!r}, {result}"


def test_one_node_per_non_deleted_file_lists_the_ids_on_it(run, tmp_path):
    """pablo-code-review finalize: one node per non-deleted file lists the ids on it"""
    work = finalized(run, tmp_path, "fin-nodes")
    nodes = document(work / "items.json")["nodes"]
    got = ";".join(f"{node['node']}:{node['path']}:{','.join(node['ids'])}" for node in nodes)

    assert got == "n1:src/new-util.ts:H1,N1,Q1;n2:src/order.ts:H2,L1,G1;n3:src/pay.ts:B1,L2", f"got {got!r}"


def test_items_json_carries_the_agents_of_records_json(run, tmp_path):
    """pablo-code-review finalize: items.json carries the agents of records.json"""
    work = finalized(run, tmp_path, "fin-agents")
    items = document(work / "items.json")
    records = document(work / "records.json")

    assert items["agents"] == records["agents"], f"agents {items['agents']}, want {records['agents']}"


def test_the_template_lists_every_non_fyi_id_and_node(run, tmp_path):
    """pablo-code-review finalize: the template lists every non-FYI id and node"""
    work = finalized(run, tmp_path, "fin-template")
    got = document(work / "interpretation.template.json")

    assert got == TEMPLATE, f"template {got!r}"


def test_the_interpretation_schema_literal_is_defined_once_in_review_model_and_render_imports_it():
    """pablo-code-review finalize: the interpretation schema literal is defined once, in review_model.py, and render imports it"""
    occurrences = [
        line
        for path in sorted(SCRIPTS.glob("*.py"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if "interpretation/v2" in line
    ]
    model = (SCRIPTS / "review_model.py").read_text(encoding="utf-8").splitlines()
    render = (SCRIPTS / "review_render.py").read_text(encoding="utf-8")

    assert len(occurrences) == 1, f"literal count {len(occurrences)}: {occurrences}"
    assert 'INTERPRETATION_SCHEMA = "pablo-code-review/interpretation/v2"' in model, f"model holds {occurrences}"
    assert "INTERPRETATION_SCHEMA" in render, "review_render.py does not name INTERPRETATION_SCHEMA"


def test_the_template_lists_every_prior_item_of_the_manifest(run, tmp_path):
    """pablo-code-review finalize: the template lists every prior item of the manifest"""
    work = collected(run, tmp_path, "fin-prior")
    manifest = work / "manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["prior"] = [{"id": "r1:H1", "title": "Earlier title", "severity": "HIGH", "location": "src/a.ts:1"}]
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    got = document(work / "interpretation.template.json")["prior"]
    assert got == [{"current_id": None, "id": "r1:H1", "reason": None, "status": ""}], f"got {got!r}, {result}"


def test_a_records_json_that_is_not_json_is_an_environment_error(run, tmp_path):
    """pablo-code-review finalize: a records.json that is not JSON is an environment error"""
    work = collected(run, tmp_path, "fin-unreadable")
    (work / "records.json").write_text("{", encoding="utf-8")
    result = code_review(run, "finalize", work)

    assert result.code == 2, str(result)
    assert output(result).startswith(f"code-review: cannot read {work / 'records.json'}: "), str(result)
    assert not (work / "items.json").exists(), str(result)


def test_a_merged_subset_takes_the_highest_severity_and_the_lead_title(run, tmp_path):
    """pablo-code-review finalize: a merged subset takes the highest severity and the lead title"""
    work = finalized(run, tmp_path, "fin-merged")
    h2 = next(item for item in document(work / "items.json")["items"] if item["id"] == "H2")
    got = ";".join(
        [
            h2["severity"],
            ",".join(h2["sources"]),
            h2["location"],
            ",".join(member["key"] for member in h2["members"]),
            h2["title"],
        ]
    )
    want = record(document(work / "records.json"), "cr.F2")["title"]

    assert got == f"HIGH;code-qa,code-reviewer;src/order.ts:12;qa.F2,cr.F2;{want}", f"got {got!r}, want title {want!r}"


def test_a_merged_item_holds_the_sorted_union_of_its_locations_and_keeps_the_merge_reason(run, tmp_path):
    """pablo-code-review finalize: a merged item holds the sorted union of its locations and keeps the merge reason"""
    work = finalized(run, tmp_path, "fin-locations")
    by_id = {item["id"]: item for item in document(work / "items.json")["items"]}
    corrections = [
        {"path": "src/order.ts", "start": 10, "end": 14},
        {"path": "src/order.ts", "start": 12, "end": 12},
    ]
    reasons = [by_id[key]["merge_reason"] for key in ("B1", "H2", "L1")]

    assert by_id["H2"]["locations"] == corrections, f"locations {by_id['H2']['locations']!r}"
    assert reasons == [None, "Both agents describe the same discount clamp defect.", None], f"merge reasons {reasons!r}"


def test_the_acme_pair_converges_h2_is_high_raised_from_medium_and_the_single_source_items_are_untouched(run, tmp_path):
    """pablo-code-review finalize: the acme pair converges, H2 is HIGH raised from MEDIUM and the single-source items are untouched"""
    work = finalized(run, tmp_path, "fin-converge")
    by_id = {item["id"]: item for item in document(work / "items.json")["items"]}
    got = "|".join(
        f"{key};{item['severity']};{item['raised_from']};{','.join(item['sources'])};{item['title']};"
        f"{','.join(member['key'] for member in item['members'])}"
        for key, item in ((name, by_id[name]) for name in ("B1", "H2", "L1"))
    )
    want = (
        "B1;BLOCK;None;code-qa;a retry after a gateway timeout charges the card twice;qa.F1|"
        "H2;HIGH;MEDIUM;code-qa,code-reviewer;The catch block returns an empty total;qa.F2,cr.F2|"
        "L1;LOW;None;code-reviewer;Branch a | b can be one lookup;cr.F3"
    )

    assert got == want, f"got {got!r}"


def test_a_merged_item_keeps_the_lead_demoted_from_and_the_verdict_ignores_medium_and_fyi(cr_scripts):
    """pablo-code-review finalize: a merged item keeps the lead's demoted_from; the verdict ignores MEDIUM and FYI"""
    from report_parsers import Location, Record
    from review_model import Group, apply_merge, number

    def one(key, source, severity, demoted=None):
        return Record(key, source, key, "x", severity, key, (Location("src/a.ts", 3, 3),), (), demoted)

    def merged(first, second):
        doc = {"schema": MERGE_SCHEMA, "decisions": [{"group": "g1", "items": [[first.key, second.key]], "reason": "same"}]}
        return number(apply_merge((first, second), (Group("g1", (first, second)),), doc))[0]

    def only(*names):
        records = tuple(one(f"qa.F{index}", "code-qa", name) for index, name in enumerate(names))
        return number(apply_merge(records, (), {"schema": MERGE_SCHEMA, "decisions": []}))

    first = merged(one("cr.F1", "code-reviewer", "QUESTION", "HIGH"), one("tr.F1", "tests-reviewer", "QUESTION"))
    second = merged(one("qa.F1", "code-qa", "LOW"), one("tr.F1", "tests-reviewer", "LOW"))
    verdicts = [
        verdict_of(only("HIGH", "FYI")),
        verdict_of(only("MEDIUM", "FYI", "FYI")),
        verdict_of(only("FYI")),
        verdict_of(only("BLOCK", "HIGH")),
    ]

    assert (first.severity, first.demoted_from, first.title) == ("QUESTION", "HIGH", "cr.F1"), f"item {first}"
    assert (second.title, second.sources) == ("qa.F1", ("code-qa", "tests-reviewer")), f"item {second}"
    assert verdicts == ["NEEDS WORK", "PASS", "PASS", "BLOCK"], f"verdicts {verdicts}"


def test_converged_raises_a_code_reviewer_high_and_a_code_qa_medium_to_block_naming_high(cr_scripts):
    """pablo-code-review finalize: converged raises a code-reviewer HIGH and a code-qa MEDIUM to BLOCK, naming HIGH"""
    got = converged_of([("code-reviewer", "HIGH"), ("code-qa", "MEDIUM")])

    assert got == ("BLOCK", "HIGH"), f"got {got!r}"


def test_converged_climbs_two_tiers_for_three_agents_from_the_highest_member(cr_scripts):
    """pablo-code-review finalize: converged climbs two tiers for three agents, from the highest member"""
    got = converged_of([("code-reviewer", "LOW"), ("code-qa", "NIT"), ("tests-reviewer", "NIT")])

    assert got == ("HIGH", "LOW"), f"got {got!r}"


def test_converged_lifts_nit_with_nit_to_low(cr_scripts):
    """pablo-code-review finalize: converged lifts NIT with NIT to LOW"""
    got = converged_of([("code-reviewer", "NIT"), ("code-qa", "NIT")])

    assert got == ("LOW", "NIT"), f"got {got!r}"


def test_converged_caps_at_block_and_reports_no_rise(cr_scripts):
    """pablo-code-review finalize: converged caps at BLOCK and reports no rise"""
    low = converged_of([("code-reviewer", "BLOCK"), ("code-qa", "LOW")])
    full = converged_of([("code-reviewer", "BLOCK"), ("code-qa", "BLOCK"), ("tests-reviewer", "BLOCK")])

    assert low == ("BLOCK", None), f"got {low!r}"
    assert full == ("BLOCK", None), f"got {full!r}"


def test_a_question_member_never_counts_toward_convergence(cr_scripts):
    """pablo-code-review finalize: a QUESTION member never counts toward convergence"""
    with_question = converged_of([("code-reviewer", "HIGH"), ("code-qa", "QUESTION")])
    with_notes = converged_of([("code-reviewer", "MEDIUM"), ("code-qa", "FYI"), ("tests-reviewer", "GAP")])

    assert with_question == ("HIGH", None), f"got {with_question!r}"
    assert with_notes == ("MEDIUM", None), f"got {with_notes!r}"


def test_one_record_converges_to_its_own_severity(cr_scripts):
    """pablo-code-review finalize: one record converges to its own severity"""
    got = converged_of([("code-reviewer", "MEDIUM")])

    assert got == ("MEDIUM", None), f"got {got!r}"


def test_two_records_of_one_agent_count_as_one_source(cr_scripts):
    """pablo-code-review finalize: two records of one agent count as one source"""
    got = converged_of([("code-qa", "HIGH"), ("code-qa", "MEDIUM")])

    assert got == ("HIGH", None), f"got {got!r}"


def test_converged_climbs_one_tier_for_two_agents_whatever_the_gap_between_their_severities(cr_scripts):
    """pablo-code-review finalize: converged climbs one tier for two agents whatever the gap between their severities"""
    got = converged_of([("code-reviewer", "HIGH"), ("code-qa", "LOW")])

    assert got == ("BLOCK", "HIGH"), f"got {got!r}"


def test_a_code_qa_needs_work_gates_the_merged_verdict(cr_scripts):
    """pablo-code-review finalize: a code-qa NEEDS WORK gates the merged verdict"""
    medium = items_of("MEDIUM")
    plain = verdict_of(medium)
    gated = verdict_of(medium, agents_of(code_qa="NEEDS WORK"))

    assert (plain, gated) == ("PASS", "NEEDS WORK"), f"verdicts {plain!r} {gated!r}"


def test_a_tests_reviewer_block_over_question_items_gates_to_needs_work_never_to_block(cr_scripts):
    """pablo-code-review finalize: a tests-reviewer BLOCK over question items gates to NEEDS WORK, never to BLOCK"""
    got = verdict_of(items_of("QUESTION"), agents_of(tests_reviewer="BLOCK"))

    assert got == "NEEDS WORK", f"got {got!r}"


def test_medium_and_fyi_items_under_three_pass_agent_verdicts_are_pass(cr_scripts):
    """pablo-code-review finalize: MEDIUM and FYI items under three PASS agent verdicts are PASS"""
    agents = agents_of(code_qa="PASS", code_reviewer="PASS", tests_reviewer="PASS")
    notes = verdict_of(items_of("FYI"), agents)
    medium = verdict_of(items_of("MEDIUM"), agents)

    assert (notes, medium) == ("PASS", "PASS"), f"verdicts {notes!r} {medium!r}"


def test_a_block_item_is_block_and_a_high_item_is_needs_work_whatever_the_agents_say(cr_scripts):
    """pablo-code-review finalize: a BLOCK item is BLOCK and a HIGH item is NEEDS WORK whatever the agents say"""
    block = verdict_of(items_of("BLOCK"), agents_of(code_qa="BLOCK"))
    high = verdict_of(items_of("HIGH"), agents_of(code_qa="PASS"))

    assert (block, high) == ("BLOCK", "NEEDS WORK"), f"verdicts {block!r} {high!r}"


def test_a_round_with_no_tests_reviewer_report_keeps_its_pass(cr_scripts):
    """pablo-code-review finalize: a round with no tests-reviewer report keeps its PASS"""
    agents = agents_of(code_reviewer="PASS", code_qa="PASS")
    got = verdict_of(items_of("LOW"), agents)

    assert got == "PASS", f"got {got!r}"


def test_fyi_ids_are_in_items_json_and_not_in_the_template(run, tmp_path):
    """pablo-code-review finalize: FYI ids are in items.json and not in the template"""
    work = finalized(run, tmp_path, "fin-fyi")
    items = [item["id"] for item in document(work / "items.json")["items"] if item["severity"] == "FYI"]
    template = document(work / "interpretation.template.json")["items"]
    got = f"{','.join(items)} {[item for item in items if item in template]}"

    assert got == "F1,F2,F3,F4 []", f"got {got!r}"


def test_no_groups_and_an_empty_merge_json_is_accepted(run, tmp_path):
    """pablo-code-review finalize: no groups and an empty merge.json is accepted"""
    work = handwork(tmp_path, "fin-nogroups-empty", "no-groups.work")
    (work / "merge.json").write_text(f'{{"schema": "{MERGE_SCHEMA}", "decisions": []}}\n', encoding="utf-8")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: finalize ok; items: 2; verdict: NEEDS WORK", str(result)


def test_items_json_and_the_template_are_byte_identical_across_hash_seeds(run, tmp_path):
    """pablo-code-review finalize: items.json and the template are byte-identical across hash seeds"""
    first = collected(run, tmp_path, "fin-det1")
    second = collected(run, tmp_path, "fin-det2")
    one = code_review(run, "finalize", first, env={"PYTHONHASHSEED": "1"})
    two = code_review(run, "finalize", second, env={"PYTHONHASHSEED": "2"})

    assert (one.code, two.code) == (0, 0), f"{one}\n{two}"
    assert (first / "items.json").read_bytes() == (second / "items.json").read_bytes(), f"items.json differs\n{one}\n{two}"
    assert (first / "interpretation.template.json").read_bytes() == (second / "interpretation.template.json").read_bytes(), (
        f"interpretation.template.json differs\n{one}\n{two}"
    )


def test_no_groups_and_no_merge_json_is_accepted(run, tmp_path):
    """pablo-code-review finalize: no groups and no merge.json is accepted"""
    work = handwork(tmp_path, "fin-nogroups", "no-groups.work")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    assert output(result) == "code-review: finalize ok; items: 2; verdict: NEEDS WORK", str(result)


def test_groups_without_merge_json_are_rejected(run, tmp_path):
    """pablo-code-review finalize: groups without merge.json are rejected"""
    work = collected(run, tmp_path, "fin-nomerge", merge=None)
    result = code_review(run, "finalize", work)

    assert result.code == 1, str(result)
    assert output(result) == "code-review: groups.json holds 1 candidate groups: merge.json is required", str(result)
    assert not (work / "items.json").exists(), str(result)


def test_a_subset_mixing_a_tests_reviewer_record_with_another_agents_names_both_sources_and_rises_one_tier_a_lone_tests_reviewer_subset_keeps_its_tier(
    run, tmp_path
):
    """pablo-code-review finalize: a subset mixing a tests-reviewer record with another agent's names both sources and rises one tier; a lone tests-reviewer subset keeps its tier"""
    work = handwork(tmp_path, "fin-mixed-merge", "merge.work")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    items = document(work / "items.json")["items"]
    got = "|".join(
        f"{item['id']}:{item['severity']}:{','.join(item['sources'])}:{item['location']}:"
        f"{','.join(member['key'] for member in item['members'])}"
        for item in items
    )
    want = (
        "H1:HIGH:code-qa,tests-reviewer:src/order.ts:10-14:qa.F1,tr.F1|"
        "H2:HIGH:tests-reviewer:src/order.ts:13:tr.F2"
    )
    assert output(result) == "code-review: finalize ok; items: 2; verdict: NEEDS WORK", str(result)
    assert got == want, f"items {got!r}, {result}"


def test_a_tests_reviewer_block_round_with_no_block_or_high_item_is_needs_work(run, tmp_path):
    """pablo-code-review finalize: a tests-reviewer BLOCK round with no BLOCK or HIGH item is NEEDS WORK"""
    work = handwork(tmp_path, "fin-gate", "gate.work")
    result = code_review(run, "finalize", work)

    assert result.code == 0, str(result)
    counts = document(work / "items.json")["counts"]
    got = ",".join(
        f"{key}={counts[key]}" for key in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "GAP", "QUESTION", "FYI")
    )
    three = handwork(tmp_path, "fin-gate-notests", "gate.work")
    records = three / "records.json"
    doc = json.loads(records.read_text(encoding="utf-8"))
    del doc["agents"]["tests-reviewer"]
    records.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
    without = code_review(run, "finalize", three)

    assert output(result) == "code-review: finalize ok; items: 2; verdict: NEEDS WORK", str(result)
    assert got == "BLOCK=0,HIGH=0,MEDIUM=1,LOW=1,NIT=0,GAP=0,QUESTION=0,FYI=0", f"counts {got!r}, {result}"
    assert without.code == 0, str(without)
    assert output(without) == "code-review: finalize ok; items: 2; verdict: PASS", str(without)
