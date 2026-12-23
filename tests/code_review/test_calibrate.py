"""Cases for skills/coding/pablo-code-review/scripts/calibrate_severity.py."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from code_review.helpers import FIXTURES, document, output
from support.cli import script
from support.paths import ROOT

pytestmark = pytest.mark.in_process

CALIBRATE = ROOT / "skills" / "coding" / "pablo-code-review" / "scripts" / "calibrate_severity.py"
CAL_FIX = FIXTURES / "severity" / "calibration"
A_WORK = CAL_FIX / "a.work"
B_WORK = CAL_FIX / "b.work"
CAL_LABELS = "f1=BLOCK,f2=MEDIUM,f3=LOW,f4=LOW,f5=BLOCK"
CAL_AGENTS_LABELS = "f1=HIGH,f2=MEDIUM,f3=MEDIUM,f4=LOW,f5=BLOCK,f6=NIT"
SCALE = ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")

script(CALIBRATE)


def calibrate(run, *args):
    """Run one calibrate_severity.py command through the case's runner."""
    return run([sys.executable, str(CALIBRATE), *[str(arg) for arg in args]])


def sheet(run, out, *options):
    """The sheet of a.work and b.work in `out`."""
    return calibrate(run, "sheet", "--out", out, *options, A_WORK, B_WORK)


def report(run, directory, *options):
    """Run the report on `directory`."""
    return calibrate(run, "report", directory, *options)


def picks(directory):
    """The agent and the key of each row of one sheet, comma joined, as the bash case printed them."""
    rows = document(directory / "sheet.json")["rows"]
    return ",".join(row["agent"] + ":" + row["key"] for row in rows)


def relabelled(directory, changes):
    """Write `changes` over the sheet.md of `directory`, each a pattern and its replacement on a line."""
    path = directory / "sheet.md"
    text = path.read_text(encoding="utf-8")
    for pattern, replacement in changes:
        text = re.sub(pattern, replacement, text)
    path.write_text(text, encoding="utf-8")
    return path


def prepare(run, tmp_path, name, labels):
    """The sheet of a.work and b.work in tmp_path/name with the labels written by question id, and the answers fixtures bound to its requests."""
    directory = tmp_path / name
    made = sheet(run, directory, "--size", "6", "--seed", "1")
    assert made.code == 0, str(made)
    row_of = {row["question"]: row["row"] for row in document(directory / "sheet.json")["rows"]}
    text = (directory / "sheet.md").read_text(encoding="utf-8")
    for item in filter(None, labels.split(",")):
        question, label = item.split("=")
        text = re.sub(
            r"^(## %s\nLabel:)" % row_of[question],
            lambda found: found.group(1) + " " + label,
            text,
            flags=re.M,
        )
    (directory / "sheet.md").write_text(text, encoding="utf-8")
    for answers, request in (("answers.json", "request.json"), ("answers.reversed.json", "request.reversed.json")):
        request_id = document(directory / request)["id"]
        body = (CAL_FIX / answers).read_text(encoding="utf-8").replace("@REQUEST@", request_id)
        (directory / answers).write_text(body, encoding="utf-8")
    return directory


def lowercased(run, tmp_path):
    """The rep sheet with its answers.reversed.json dropped and its labels in mixed case."""
    directory = prepare(run, tmp_path, "rep", CAL_LABELS)
    (directory / "answers.reversed.json").unlink()
    relabelled(directory, ((r"(?m)^Label: BLOCK$", "Label: block"), (r"(?m)^Label: LOW$", "LABEL: low")))
    return directory


def summary(result):
    """The exit code and both streams of one report, as the bash case printed them."""
    return f"exit {result.code}, stdout '{result.out.strip()}', stderr '{result.err.strip()}'"


def lines_where(text, starting=None, matching=None):
    """The lines of `text` that start with `starting` and match `matching`."""
    return [
        line
        for line in text.splitlines()
        if (starting is None or line.startswith(starting)) and (matching is None or re.search(matching, line))
    ]


def test_every_eligible_finding_is_a_row_with_an_empty_label_and_no_severity(run, tmp_path):
    """pablo-code-review calibrate: sheet: every eligible finding is a row with an empty Label and no severity"""
    out = tmp_path / "all"
    result = sheet(run, out, "--size", "6", "--seed", "1")
    want = (
        f"calibrate: sheet {out / 'sheet.md'}; rows: 6 of 6; rounds: 2; request {out / 'request.json'}; "
        f"answers {out / 'answers.json'}; requests: 2\n"
        f"calibrate: reversed request {out / 'request.reversed.json'}; answers {out / 'answers.reversed.json'}"
    )
    text = (out / "sheet.md").read_text(encoding="utf-8")
    every = text.splitlines()
    rows = [line for line in every[every.index("## s1") :] if not line.startswith("Label:")]
    tokens = len(lines_where("\n".join(rows), matching=r"\b(BLOCK|HIGH|MEDIUM|LOW|NIT|Minor)\b"))
    counts = (
        len(lines_where(text, matching=r"^## s[0-9]*$")),
        len(lines_where(text, matching=r"^Label:$")),
        len(lines_where(text, matching=r"^## s[1-6]$")),
    )
    agents = ",".join(sorted((row["agent"] for row in document(out / "sheet.json")["rows"]), key=SCALE.index))

    assert result.code == 0, str(result)
    assert output(result) == want, f"output {output(result)!r}, want {want!r}"
    assert counts == (6, 6, 6), f"row heads and labels {counts}, {result}"
    assert tokens == 0, f"tokens {tokens} in {rows!r}"
    assert agents == "BLOCK,HIGH,MEDIUM,MEDIUM,LOW,NIT", f"agents {agents!r}"


def test_the_sample_takes_one_row_per_severity_in_scale_order_shuffled_by_the_seed(run, tmp_path):
    """pablo-code-review calibrate: sheet: the sample takes one row per severity in scale order, shuffled by the seed"""
    first = sheet(run, tmp_path / "pick1", "--size", "3", "--seed", "1")
    again = sheet(run, tmp_path / "pick1b", "--size", "3", "--seed", "1")
    zero = sheet(run, tmp_path / "pick0", "--size", "3", "--seed", "0")
    pick = picks(tmp_path / "pick1")
    pick0 = picks(tmp_path / "pick0")

    assert (first.code, again.code, zero.code) == (0, 0, 0), f"{first}\n{again}\n{zero}"
    assert pick == "HIGH:cr.F1,MEDIUM:tr.F1,BLOCK:cr.F1", f"seed 1 {pick!r}"
    assert pick0 == "HIGH:cr.F1,MEDIUM:qa.F1,BLOCK:cr.F1", f"seed 0 {pick0!r}"


def test_rows_are_written_by_question_id_so_the_order_does_not_leak_the_agents_severities(run, tmp_path):
    """pablo-code-review calibrate: sheet: rows are written by question id, so the order does not leak the agents' severities"""
    out = tmp_path / "all"
    result = sheet(run, out, "--size", "6", "--seed", "1")
    written = ",".join(
        f"{row['row']}={row['question']}:{row['agent']}" for row in document(out / "sheet.json")["rows"]
    )
    heads = "".join(lines_where((out / "sheet.md").read_text(encoding="utf-8"), starting="## s"))

    assert result.code == 0, str(result)
    assert written == "s1=f1:HIGH,s2=f2:MEDIUM,s3=f3:MEDIUM,s4=f4:LOW,s5=f5:BLOCK,s6=f6:NIT", f"written {written!r}"
    assert heads == "## s1## s2## s3## s4## s5## s6", f"headings {heads!r}"


def test_the_same_seed_gives_the_same_sample(run, tmp_path):
    """pablo-code-review calibrate: sheet: the same seed gives the same sample"""
    one = tmp_path / "pick1"
    two = tmp_path / "pick1b"
    first = sheet(run, one, "--size", "3", "--seed", "1")
    second = sheet(run, two, "--size", "3", "--seed", "1")
    kept = (one / "sheet.json").read_text(encoding="utf-8")
    other = (two / "sheet.json").read_text(encoding="utf-8").replace("pick1b", "pick1")

    assert (first.code, second.code) == (0, 0), f"{first}\n{second}"
    assert other == kept, f"sheet.json differs between two runs with seed 1\n{kept}\n{other}"
    assert '"rows"' in kept, kept


def test_old_labels_feed_the_same_state_keys_and_the_severity_is_the_normalized_one(run, tmp_path):
    """pablo-code-review calibrate: sheet: old labels feed the same state keys and the severity is the normalized one"""
    out = tmp_path / "all"
    result = sheet(run, out, "--size", "6", "--seed", "1")
    request = document(out / "request.json")
    keys = ",".join(f"{one['question']}={one['key']}" for one in request["findings"])
    states = request["requests"][0]["context"]["state"]["findings"]
    state = "|".join(
        [
            states["f2"]["evidence"],
            states["f2"]["fix"],
            states["f2"]["failure_scenario"],
            states["f3"]["fix"],
            str("remedy" in states["f3"]),
            str("premises" in states["f2"]),
            str(list(states["f4"])),
        ]
    )
    old = sum(
        len(lines_where((out / name).read_text(encoding="utf-8"), matching="Minor"))
        for name in ("sheet.json", "request.json", "sheet.md")
    )
    row4 = [row["agent"] for row in document(out / "sheet.json")["rows"] if row["key"] == "cr.F2"][0]

    assert result.code == 0, str(result)
    assert keys == "f1=cr.F1,f2=qa.F1,f3=tr.F1,f4=cr.F2,f5=cr.F1,f6=tr.F1", f"keys {keys!r}"
    assert state == (
        "the loop at src/cart.ts:3-5 runs zero times|"
        "return zero before the loop when the list is empty|"
        "a cart with no items reaches discount(0) and the total is read as a number below zero|"
        "assert the total of a cart with a discount|False|False|"
        "['location', 'summary', 'evidence', 'fix', 'diff']"
    ), f"state {state!r}"
    assert row4 == "LOW", f"agent of cr.F2 {row4!r}"
    assert old == 0, f"old tokens {old}"


def test_one_request_per_round_in_the_live_schema_question_ids_running_across_the_rounds(run, tmp_path):
    """pablo-code-review calibrate: sheet: one request per round in the live schema, question ids running across the rounds"""
    out = tmp_path / "all"
    result = sheet(run, out, "--size", "6", "--seed", "1")
    doc = document(out / "request.json")
    shape = "|".join(
        [
            doc["schema"],
            str(len(doc["id"])),
            ",".join(doc["floors"]),
            ",".join(doc["order"]),
            str(len(doc["requests"])),
            ",".join(doc["requests"][0]["context"]["state"]["findings"]),
            ",".join(doc["requests"][1]["context"]["state"]["findings"]),
            ",".join(doc["requests"][0]["context"]["questions"]["f1"]["criteria"]),
            str(doc["requests"][1]["context"]["questions"]["f5"]["instructions"].count("finding f5")),
            ",".join(str(item["request"]) for item in doc["findings"]),
        ]
    )

    assert result.code == 0, str(result)
    assert shape == (
        "pablo-code-review/severity-request/v1|64|change,block|BLOCK,HIGH,MEDIUM,LOW,NIT|2|"
        "f1,f2,f3,f4|f5,f6|BLOCK,HIGH,MEDIUM,LOW,NIT|3|1,1,1,1,2,2"
    ), f"got {shape!r}"


def test_the_reversed_request_keeps_the_states_and_questions_and_reverses_the_criteria(run, tmp_path):
    """pablo-code-review calibrate: sheet: the reversed request keeps the states and questions and reverses the criteria"""
    out = tmp_path / "all"
    result = sheet(run, out, "--size", "6", "--seed", "1")
    normal = document(out / "request.json")
    back = document(out / "request.reversed.json")
    got = " ".join(
        str(value)
        for value in (
            [one["context"]["state"] for one in normal["requests"]]
            == [one["context"]["state"] for one in back["requests"]],
            [list(one["context"]["questions"]) for one in normal["requests"]]
            == [list(one["context"]["questions"]) for one in back["requests"]],
            all(
                list(one["context"]["questions"][question]["criteria"])
                == ["NIT", "LOW", "MEDIUM", "HIGH", "BLOCK"]
                for one in back["requests"]
                for question in one["context"]["questions"]
            ),
            all(
                normal["requests"][index]["context"]["questions"][question]["criteria"]
                == back["requests"][index]["context"]["questions"][question]["criteria"]
                for index in range(2)
                for question in normal["requests"][index]["context"]["questions"]
            ),
            normal["id"] != back["id"],
            back["order"],
            normal["source"] == back["source"],
            normal["findings"] == back["findings"],
        )
    )

    assert result.code == 0, str(result)
    assert got == "True True True True True ['NIT', 'LOW', 'MEDIUM', 'HIGH', 'BLOCK'] True True", f"got {got!r}"


def test_an_out_inside_the_repository_exits_2_and_writes_nothing(run, tmp_path):
    """pablo-code-review calibrate: sheet: an --out inside the repository exits 2 and writes nothing"""
    refused = ROOT / "tests" / "calibrate-out-refused"
    result = calibrate(run, "sheet", "--out", refused, A_WORK)
    want = f"calibrate: --out is inside the repository that holds this skill: {refused}"

    assert result.code == 2, str(result)
    assert output(result) == want, f"output {output(result)!r}, want {want!r}"
    assert not refused.exists(), str(result)


def test_a_sheet_already_there_is_never_overwritten(run, tmp_path):
    """pablo-code-review calibrate: sheet: a sheet already there is never overwritten"""
    out = tmp_path / "all"
    assert sheet(run, out, "--size", "6", "--seed", "1").code == 0
    relabelled(out, ((r"(?m)^Label:$", "Label: LOW"),))
    labelled = (out / "sheet.md").read_text(encoding="utf-8")
    result = sheet(run, out, "--size", "6", "--seed", "1")

    assert result.code == 2, str(result)
    assert output(result) == f"calibrate: {out / 'sheet.md'} exists; choose another --out", f"output {output(result)!r}"
    assert (out / "sheet.md").read_text(encoding="utf-8") == labelled, str(result)


def test_bad_input_exits_2_with_one_line_and_writes_nothing(run, tmp_path):
    """pablo-code-review calibrate: sheet: bad input exits 2 with one line and writes nothing"""
    bad = tmp_path / "bad"
    (bad / "no-diff").mkdir(parents=True)
    (bad / "none").mkdir(parents=True)
    shutil.copyfile(A_WORK / "records.json", bad / "no-diff" / "records.json")
    records = document(A_WORK / "records.json")
    records["records"] = [
        one for one in records["records"] if one["source"] == "refactor-planner" or one["severity"] in ("GAP", "QUESTION")
    ]
    (bad / "none" / "records.json").write_text(json.dumps(records), encoding="utf-8")
    shutil.copyfile(A_WORK / "diff.patch", bad / "none" / "diff.patch")
    out = bad / "out"
    lines = []
    for args in (
        ("--size", "0", A_WORK),
        ("--size", "x", A_WORK),
        (bad / "missing",),
        (bad / "no-diff",),
        (bad / "none",),
    ):
        result = calibrate(run, "sheet", "--out", out, *args)
        lines.append(f"{output(result)}\nexit {result.code}")
    got = "\n".join(lines)
    want = (
        "calibrate: --size must be a positive integer\n"
        "exit 2\n"
        "calibrate: --size must be a positive integer\n"
        "exit 2\n"
        f"calibrate: {bad / 'missing'}: no records.json\n"
        "exit 2\n"
        f"calibrate: {bad / 'no-diff'}: no diff.patch\n"
        "exit 2\n"
        "calibrate: no finding of BLOCK to NIT in the rounds given\n"
        "exit 2"
    )

    assert got == want, f"got {got!r}, want {want!r}"
    assert not out.exists(), f"out written: {got!r}"


def test_agreement_against_the_labels_unlabeled_rows_left_out_labels_read_in_any_case(run, tmp_path):
    """pablo-code-review calibrate: report: agreement against the labels, unlabeled rows left out, labels read in any case"""
    directory = lowercased(run, tmp_path)
    result = report(run, directory)
    orders = len(lines_where(result.out, matching="(?i)order sensitivity"))
    expected = (CAL_FIX / "expected-report.md").read_text(encoding="utf-8")

    assert result.code == 0, str(result)
    assert result.err.strip() == "", f"stderr '{result.err}', {result}"
    assert result.out == expected, f"report differs from expected-report.md\n{result}"
    assert orders == 0, f"order lines {orders}, {result}"


def test_the_floor_sweeps_peak_where_the_net_does_and_the_last_line_names_the_suggested_floors(run, tmp_path):
    """pablo-code-review calibrate: report: the floor sweeps peak where the net does and the last line names the suggested floors"""
    directory = lowercased(run, tmp_path)
    result = report(run, directory)
    sweep = "".join(
        f"{line} "
        for line in lines_where(
            result.out, matching=r"^\| 0\.(40|50|55|75|80) \| [0-9]+ \| [0-9]+ \| [0-9]+ \| [0-9]+ \| -?[0-9]+ \|$"
        )
    )
    last = result.out.splitlines()[-1]

    assert result.code == 0, str(result)
    assert sweep == (
        "| 0.40 | 3 | 3 | 1 | 1 | 0 | | 0.50 | 3 | 3 | 1 | 1 | 0 | | 0.55 | 4 | 2 | 1 | 0 | 1 | "
        "| 0.75 | 4 | 1 | 1 | 0 | 1 | | 0.80 | 3 | 0 | 0 | 0 | 0 | "
    ), f"sweep {sweep!r}, {result}"
    assert last == "calibrate: suggested floors: change 0.75, block 0.75; net 1 against the agents on 5 labels", (
        f"last {last!r}, {result}"
    )


def test_floors_given_on_the_command_line_replace_the_recorded_ones_and_no_net_above_zero_suggests_none(run, tmp_path):
    """pablo-code-review calibrate: report: floors given on the command line replace the recorded ones and no net above zero suggests none"""
    directory = lowercased(run, tmp_path)
    result = report(run, directory, "--change-floor", "0.6", "--block-floor", "0.8")
    head = "|".join(result.out.splitlines()[1:3]) + "|"
    agreement = lines_where(result.out, starting="| All |")
    sweeps = "".join(f"{line}|" for line in lines_where(result.out, starting="## ", matching="sweep"))
    last = result.out.splitlines()[-1]

    assert result.code == 0, str(result)
    assert head == "- Labeled: 5 of 6 rows (unlabeled: 1)|- Floors: change 0.60, block 0.80|", f"head {head!r}"
    assert agreement == ["| All | 5 | 3 | 3 | 3 | 4 | 0 |"], f"all {agreement!r}, {result}"
    assert sweeps == (
        "## Change floor sweep (block floor 0.80, or the change floor when higher)|"
        "## Block floor sweep (change floor 0.60)|"
    ), f"sweeps {sweeps!r}, {result}"
    assert last == "calibrate: suggested floors: none; the model does not beat the agents on 5 labels", (
        f"last {last!r}, {result}"
    )


def test_floors_that_break_0_change_le_block_le_1_exit_2(run, tmp_path):
    """pablo-code-review calibrate: report: floors that break 0 < change <= block <= 1 exit 2"""
    directory = lowercased(run, tmp_path)
    result = report(run, directory, "--change-floor", "0.9", "--block-floor", "0.5")

    assert summary(result) == (
        "exit 2, stdout '', stderr 'calibrate: --change-floor and --block-floor need 0 < change <= block <= 1'"
    ), summary(result)


def test_the_block_floor_is_never_lowered_from_the_data(run, tmp_path):
    """pablo-code-review calibrate: report: the block floor is never lowered from the data"""
    directory = prepare(run, tmp_path, "high", CAL_LABELS)
    doc = document(directory / "answers.json")
    answers = {name: one for response in doc["responses"] for name, one in response["answers"].items()}
    answers["f1"]["probabilities"] = {"BLOCK": 0.95, "HIGH": 0.02, "MEDIUM": 0.01, "LOW": 0.01, "NIT": 0.01}
    answers["f3"]["probabilities"] = {"BLOCK": 0.05, "HIGH": 0.08, "MEDIUM": 0.25, "LOW": 0.60, "NIT": 0.02}
    (directory / "answers.json").write_text(json.dumps(doc), encoding="utf-8")
    result = report(run, directory, "--block-floor", "0.9")
    suggested = lines_where(result.out, starting="calibrate: suggested")

    assert result.code == 0, str(result)
    assert suggested == [
        "calibrate: suggested floors: change 0.60, block 0.90; net 2 against the agents on 5 labels"
    ], f"suggested {suggested!r}, {result}"


def test_labels_equal_to_the_agents_severities_leave_no_gain_and_suggest_none(run, tmp_path):
    """pablo-code-review calibrate: report: labels equal to the agents' severities leave no gain and suggest none"""
    directory = prepare(run, tmp_path, "same", CAL_AGENTS_LABELS)
    result = report(run, directory)
    head = result.out.splitlines()[1]
    suggested = lines_where(result.out, starting="calibrate: suggested")

    assert result.code == 0, str(result)
    assert head == "- Labeled: 6 of 6 rows (unlabeled: 0)", f"head {head!r}, {result}"
    assert suggested == ["calibrate: suggested floors: none; the model does not beat the agents on 6 labels"], (
        f"suggested {suggested!r}, {result}"
    )


def test_a_label_that_is_not_a_severity_exits_1_with_its_line(run, tmp_path):
    """pablo-code-review calibrate: report: a label that is not a severity exits 1 with its line"""
    directory = prepare(run, tmp_path, "huge", f"{CAL_LABELS},f6=NIT")
    relabelled(directory, ((r"(?m)^Label: NIT$", "Label: HUGE"),))
    found = [
        str(number)
        for number, line in enumerate((directory / "sheet.md").read_text(encoding="utf-8").splitlines(), 1)
        if line == "Label: HUGE"
    ]
    line = "\n".join(found)
    result = report(run, directory)

    assert line != "", "sheet.md holds no Label: HUGE line"
    assert result.code == 1, str(result)
    assert result.out.strip() == "", f"stdout '{result.out}', {result}"
    assert result.err.strip() == (
        f"calibrate: sheet.md:{line}: Label is one of BLOCK, HIGH, MEDIUM, LOW, NIT, or empty"
    ), f"stderr '{result.err}', line '{line}', {result}"


def test_answers_without_a_classifier_or_no_answers_file_exit_2(run, tmp_path):
    """pablo-code-review calibrate: report: answers without a classifier, or no answers file, exit 2"""
    directory = prepare(run, tmp_path, "none", CAL_LABELS)
    doc = document(directory / "answers.json")
    doc["status"], doc["model"], doc["responses"] = "no_classifier", None, []
    (directory / "answers.json").write_text(json.dumps(doc), encoding="utf-8")
    unrated = report(run, directory)
    (directory / "answers.json").unlink()
    gone = report(run, directory)

    assert summary(unrated) == "exit 2, stdout '', stderr 'calibrate: answers.json holds no ratings (no classifier)'", (
        summary(unrated)
    )
    assert summary(gone) == "exit 2, stdout '', stderr 'calibrate: answers.json is missing'", summary(gone)


def rows_case(run, tmp_path, name, change):
    """The rep sheet with its text changed by `change`, reported."""
    directory = prepare(run, tmp_path, name, CAL_LABELS)
    path = directory / "sheet.md"
    path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")
    return report(run, directory)


def test_a_row_missing_twice_or_not_in_sheet_json_exits_1_with_the_row_named(run, tmp_path):
    """pablo-code-review calibrate: report: a row missing, twice or not in sheet.json exits 1 with the row named"""
    missing = rows_case(run, tmp_path, "missing", lambda text: re.sub(r"## s2\n.*?(?=## s3)", "", text, flags=re.S))
    twice = rows_case(run, tmp_path, "twice", lambda text: text + "\n## s1\nLabel: LOW\n")
    unknown = rows_case(run, tmp_path, "unknown", lambda text: text + "\n## s9\nLabel:\n")

    assert summary(missing) == "exit 1, stdout '', stderr 'calibrate: sheet.md: row s2 is missing'", summary(missing)
    assert summary(twice) == "exit 1, stdout '', stderr 'calibrate: sheet.md: row s1 appears twice'", summary(twice)
    assert summary(unknown) == "exit 1, stdout '', stderr 'calibrate: sheet.md: row s9 is not in sheet.json'", (
        summary(unknown)
    )


def test_reversed_answers_add_the_order_sensitivity_section_and_its_line_over_the_rows_answered_in_both(run, tmp_path):
    """pablo-code-review calibrate: report: reversed answers add the order sensitivity section and its line over the rows answered in both"""
    directory = prepare(run, tmp_path, "rev", CAL_LABELS)
    first = report(run, directory)
    expected = (CAL_FIX / "expected-report-reversed.md").read_text(encoding="utf-8")
    doc = document(directory / "answers.reversed.json")
    del doc["responses"][1]["answers"]["f6"]
    (directory / "answers.reversed.json").write_text(json.dumps(doc), encoding="utf-8")
    second = report(run, directory)
    five = second.out.splitlines()[-1]

    assert first.code == 0 and first.out == expected, f"report differs from expected-report-reversed.md\n{first}"
    assert five == "calibrate: order sensitivity: 2 of 5 rows change severity when the options are reversed", (
        f"five-row line {five!r}, {second}"
    )


def test_answers_of_another_request_are_refused_the_reversed_ones_against_the_reversed_request(run, tmp_path):
    """pablo-code-review calibrate: report: answers of another request are refused, the reversed ones against the reversed request"""
    directory = prepare(run, tmp_path, "other", CAL_LABELS)
    doc = document(directory / "answers.json")
    doc["request"] = "0" * 64
    (directory / "answers.json").write_text(json.dumps(doc), encoding="utf-8")
    other = report(run, directory)
    reversed_dir = prepare(run, tmp_path, "otherrev", CAL_LABELS)
    doc = document(reversed_dir / "answers.reversed.json")
    doc["request"] = document(reversed_dir / "request.json")["id"]
    (reversed_dir / "answers.reversed.json").write_text(json.dumps(doc), encoding="utf-8")
    other_reversed = report(run, reversed_dir)

    assert summary(other) == (
        "exit 1, stdout '', stderr 'calibrate: answers.json: answers another request; rerun the codemode script'"
    ), summary(other)
    assert summary(other_reversed) == (
        "exit 1, stdout '', stderr "
        "'calibrate: answers.reversed.json: answers another request; rerun the codemode script'"
    ), summary(other_reversed)


def test_the_calibrate_cases_dispatch_their_script_in_this_process(run, tmp_path, monkeypatch):
    """T17 a call of this module dispatches calibrate_severity.py inside this process."""
    spawned = []
    original = subprocess.run

    def spy(argv, *args, **kwargs):
        spawned.append(list(argv))
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    out = tmp_path / "all"
    result = sheet(run, out, "--size", "6", "--seed", "1")
    names = [Path(part).name for one in spawned for part in one]

    assert result.code == 0, str(result)
    assert CALIBRATE.name not in names, f"spawned {len(spawned)} times: {spawned}"
