"""Cases for the decision projection of pablo-atelier."""

import hashlib
import json
import os

from atelier.helpers import FIXTURES, script

decision = script("atelier_decision")
machine = script("atelier_machine")


def test_the_projection_is_canonical_and_carries_no_credential(monkeypatch):
    """atelier projection T21: the projection is canonical and carries no credential"""
    monkeypatch.setenv("SYSTEMONE_API_KEY", "fixture-decision-key-not-a-real-credential")
    monkeypatch.setenv("ATELIER_DECISION_THRESHOLD_PLAN", "0.80")
    monkeypatch.setenv("ATELIER_DECISION_STATE_BYTES", "65536")
    monkeypatch.setenv("ATELIER_DECISION_STATE_BYTES_SECOND", "131072")

    def spec_json(value):
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )

    def required(name):
        value = getattr(decision, name, None)
        assert value is not None, "T21: the module does not carry " + name
        return value

    ProjectionInput = required("ProjectionInput")
    project_state = required("project_state")
    decide_projected = required("decide_projected")

    criteria = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }
    question_one = decision.DecisionQuestion(
        instructions="Decide whether step 4 may land.", criteria=criteria
    )
    question_two = decision.DecisionQuestion(
        instructions="Decide whether the diff may travel whole.", criteria=criteria
    )

    # The same logical state, built twice with its maps in another order: a metadata
    # map and a questions map inserted in a different sequence.
    first = ProjectionInput(
        metadata={
            "step": 4,
            "seam": "S4 decision-projection",
            "ticket": {"id": "p4", "paths": ["a.py", "b.py"]},
        },
        questions={"q1": question_one, "q2": question_two},
        diff=(),
    )
    second = ProjectionInput(
        metadata={
            "ticket": {"paths": ["a.py", "b.py"], "id": "p4"},
            "seam": "S4 decision-projection",
            "step": 4,
        },
        questions={"q2": question_two, "q1": question_one},
        diff=(),
    )

    projected = project_state(first, 65536)
    assert isinstance(projected, decision.Pass), (
        "T21: the projection was refused: " + repr(projected)
    )
    again = project_state(second, 65536)
    assert isinstance(again, decision.Pass), (
        "T21: the second projection was refused: " + repr(again)
    )
    state = projected.value.state
    assert state == again.value.state, "T21: the reordered maps gave another state: " + repr(state)
    assert projected.value.record.sha256 == again.value.record.sha256, (
        "T21: the reordered maps gave another hash: " + repr(projected.value.record.sha256)
    )
    assert projected.value.record.sha256 == hashlib.sha256(state.encode("utf-8")).hexdigest(), (
        "T21: the recorded hash is not the hash of the state: "
        + repr(projected.value.record.sha256)
    )

    # Canonical: sorted keys, fixed separators, no padding around them.
    assert state == spec_json(json.loads(state)), (
        "T21: the state is not canonical JSON: " + repr(state)
    )
    document = json.loads(state)
    assert list(document) == ["diff", "metadata"], (
        "T21: the state carries " + repr(list(document))
    )
    assert document["diff"] == {
        "files": [],
        "omittedFiles": [],
        "truncated": False,
        "originalDiffBytes": 0,
        "includedDiffBytes": 0,
    }, "T21: an empty diff projects as " + repr(document["diff"])
    assert document["metadata"]["step"] == 4, (
        "T21: the metadata is " + repr(document["metadata"])
    )
    asked = projected.value.questions
    assert asked["q1"] == {
        "type": "choice",
        "instructions": "Decide whether step 4 may land.",
        "criteria": criteria,
    }, "T21: the question is " + repr(asked.get("q1"))
    assert sorted(asked) == ["q1", "q2"], "T21: the questions are " + repr(sorted(asked))

    record = projected.value.record
    assert record.truncated is False, "T21: the record is truncated"
    assert record.includedFiles == (), "T21: the record includes " + repr(record.includedFiles)
    assert record.omittedFiles == (), "T21: the record omits " + repr(record.omittedFiles)
    assert record.originalDiffBytes == 0 and record.includedDiffBytes == 0, (
        "T21: the record measures " + repr((record.originalDiffBytes, record.includedDiffBytes))
    )
    assert tuple(record.as_document()) == (
        "sha256",
        "truncated",
        "originalDiffBytes",
        "includedDiffBytes",
        "includedFiles",
        "omittedFiles",
    ), "T21: the record carries " + repr(tuple(record.as_document()))

    # The key sits in the environment of this very process: nothing of it may reach
    # what travels or what is kept.
    api_key = os.environ["SYSTEMONE_API_KEY"]
    assert api_key != "", "T21: the environment carries no api key to keep out"
    config = decision.config_from_environment(os.environ, use_response_file=True)
    assert isinstance(config, decision.Pass), "T21: the config was refused: " + repr(config)
    transport = decision.ResponseFileTransport(
        str(FIXTURES / "projection-response-two-questions.json")
    )
    decided = decide_projected(config.value, "plan", 1, os.environ, first, transport)
    assert isinstance(decided, decision.Pass), "T21: the decision was refused: " + repr(decided)
    outcome = decided.value
    assert outcome.request.state == state, (
        "T21: the request state is " + repr(outcome.request.state)
    )
    assert outcome.request.sha256 == hashlib.sha256(outcome.request.text.encode("utf-8")).hexdigest(), (
        "T21: the request hash is not the hash of its text"
    )
    for carrier, text in (
        ("the body", outcome.request.text),
        ("the state", outcome.projection.state),
        ("the record", spec_json(outcome.projection.record.as_document())),
        ("the evidence", spec_json(outcome.evidence.as_document())),
    ):
        assert api_key not in text, "T21: " + carrier + " carries the api key: " + repr(text)
        assert "ATELIER_DECISION" not in text, (
            "T21: " + carrier + " carries an environment name: " + repr(text)
        )
    assert {
        question_id: vote.as_document() for question_id, vote in outcome.evidence.votes.items()
    } == {
        "q1": {"label": "allow", "probability": 0.9},
        "q2": {"label": "deny", "probability": 0.9},
    }, (
        "T21: the votes are " + repr(outcome.evidence.votes)
    )


def test_a_diff_that_fits_travels_whole():
    """atelier projection T22: a diff that fits travels whole"""

    def spec_json(value):
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )

    def required(name):
        value = getattr(decision, name, None)
        assert value is not None, "T22: the module does not carry " + name
        return value

    DiffFile = required("DiffFile")
    ProjectionInput = required("ProjectionInput")
    project_state = required("project_state")

    saved = json.loads(
        (FIXTURES / "projection-diff-two-files.json").read_text(encoding="utf-8")
    )
    files = tuple(DiffFile(entry["path"], entry["patch"]) for entry in saved["files"])
    assert len(files) == 2, "T22: the fixture carries " + str(len(files)) + " file(s)"
    ordered = tuple(sorted(files, key=lambda item: item.path))
    assert tuple(item.path for item in files) != tuple(item.path for item in ordered), (
        "T22: the fixture is already in path order, so it proves nothing about order"
    )
    characters = sum(len(item.patch) for item in ordered)
    original_bytes = sum(len(item.patch.encode("utf-8")) for item in ordered)
    assert characters < original_bytes, (
        "T22: the fixture content is ASCII, so it proves nothing about bytes"
    )

    criteria = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }
    instructions = "Decide whether the whole diff may travel."
    metadata = {"step": 4, "seam": "S4 decision-projection"}
    questions = {"q1": decision.DecisionQuestion(instructions=instructions, criteria=criteria)}
    budget = 65536

    projected = project_state(
        ProjectionInput(metadata=metadata, questions=questions, diff=files), budget
    )
    assert isinstance(projected, decision.Pass), (
        "T22: the projection was refused: " + repr(projected)
    )
    state = projected.value.state
    record = projected.value.record
    assert len(state.encode("utf-8")) <= budget, (
        "T22: the state is " + str(len(state.encode("utf-8"))) + " bytes over its budget"
    )
    assert record.truncated is False, "T22: the record was truncated with room to spare"
    assert record.omittedFiles == (), "T22: the record omits " + repr(record.omittedFiles)
    assert record.includedFiles == tuple(item.path for item in ordered), (
        "T22: the record includes " + repr(record.includedFiles)
    )
    assert record.originalDiffBytes == original_bytes, (
        "T22: the original size is " + repr(record.originalDiffBytes)
    )
    assert record.includedDiffBytes == original_bytes, (
        "T22: the included size is " + repr(record.includedDiffBytes)
    )
    assert record.sha256 == hashlib.sha256(state.encode("utf-8")).hexdigest(), (
        "T22: the recorded hash is " + repr(record.sha256)
    )

    # The whole state, spelled out: the two files in path order, each one complete.
    expected = {
        "metadata": metadata,
        "diff": {
            "files": [{"path": item.path, "patch": item.patch} for item in ordered],
            "omittedFiles": [],
            "truncated": False,
            "originalDiffBytes": original_bytes,
            "includedDiffBytes": original_bytes,
        },
    }
    assert state == spec_json(expected), "T22: the state is " + repr(state)
    assert projected.value.questions == {
        "q1": {"type": "choice", "instructions": instructions, "criteria": criteria}
    }, "T22: the projection carries " + repr(projected.value.questions)
    assert "ñandú" in state, "T22: the non-ASCII content arrived escaped: " + repr(state)

    carried = json.loads(state)["diff"]["files"]
    assert len(carried) == 2, "T22: the state carries " + str(len(carried)) + " file(s)"
    for entry, item in zip(carried, ordered):
        assert entry["path"] == item.path, "T22: the state carries " + repr(entry["path"])
        assert entry["patch"] == item.patch, (
            "T22: " + item.path + " did not travel whole: " + repr(entry["patch"])
        )


def test_the_cut_is_per_file_ordered_and_utf8_safe():
    """atelier projection T23: the cut is per file, ordered and UTF-8 safe"""

    def spec_json(value):
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )

    def required(name):
        value = getattr(decision, name, None)
        assert value is not None, "T23: the module does not carry " + name
        return value

    DiffFile = required("DiffFile")
    ProjectionInput = required("ProjectionInput")
    project_state = required("project_state")

    saved = json.loads(
        (FIXTURES / "projection-diff-two-files.json").read_text(encoding="utf-8")
    )
    files = tuple(DiffFile(entry["path"], entry["patch"]) for entry in saved["files"])
    ordered = tuple(sorted(files, key=lambda item: item.path))
    assert len(ordered) == 2, "T23: the fixture carries " + str(len(ordered)) + " file(s)"
    first, second = ordered
    assert first.path < second.path, (
        "T23: the fixture order is " + repr([item.path for item in ordered])
    )

    criteria = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }
    instructions = "Decide whether the whole diff may travel."
    metadata = {"step": 4, "seam": "S4 decision-projection"}
    questions = {"q1": decision.DecisionQuestion(instructions=instructions, criteria=criteria)}
    input_value = ProjectionInput(metadata=metadata, questions=questions, diff=files)
    original_bytes = sum(len(item.patch.encode("utf-8")) for item in ordered)

    def expected_state(included, omitted):
        return {
            "metadata": metadata,
            "diff": {
                "files": [{"path": item.path, "patch": item.patch} for item in included],
                "omittedFiles": [item.path for item in omitted],
                "truncated": bool(omitted),
                "originalDiffBytes": original_bytes,
                "includedDiffBytes": sum(len(item.patch.encode("utf-8")) for item in included),
            },
        }

    exact_budget = len(spec_json(expected_state(ordered, ())).encode("utf-8"))

    # The exact budget holds both files: not one byte is wasted and nothing is left out.
    fits = project_state(input_value, exact_budget)
    assert isinstance(fits, decision.Pass), "T23: the exact budget was refused: " + repr(fits)
    assert len(fits.value.state.encode("utf-8")) == exact_budget, (
        "T23: the exact budget produced "
        + str(len(fits.value.state.encode("utf-8")))
        + " bytes"
    )
    assert fits.value.state == spec_json(expected_state(ordered, ())), (
        "T23: the exact budget state is " + repr(fits.value.state)
    )
    assert fits.value.record.truncated is False, "T23: the exact budget truncated the state"
    assert fits.value.record.omittedFiles == (), (
        "T23: the exact budget omitted " + repr(fits.value.record.omittedFiles)
    )

    # One byte less: the second file cannot enter, and what remains is whole.
    short = project_state(input_value, exact_budget - 1)
    assert isinstance(short, decision.Pass), "T23: the short budget was refused: " + repr(short)
    state = short.value.state
    record = short.value.record
    assert record.truncated is True, "T23: a state over its budget was not cut"
    assert record.includedFiles == (first.path,), (
        "T23: the cut includes " + repr(record.includedFiles)
    )
    assert record.omittedFiles == (second.path,), (
        "T23: the cut omits " + repr(record.omittedFiles)
    )
    assert record.originalDiffBytes == original_bytes, (
        "T23: the original size is " + repr(record.originalDiffBytes)
    )
    assert record.includedDiffBytes == len(first.patch.encode("utf-8")), (
        "T23: the included size is " + repr(record.includedDiffBytes)
    )
    assert record.includedDiffBytes != len(first.patch), (
        "T23: the sizes count characters, not UTF-8 bytes"
    )
    assert len(state.encode("utf-8")) <= exact_budget - 1, (
        "T23: the cut state is "
        + str(len(state.encode("utf-8")))
        + " bytes against a budget of "
        + str(exact_budget - 1)
    )
    assert state == spec_json(expected_state((first,), (second,))), (
        "T23: the cut state is " + repr(state)
    )
    assert record.sha256 == hashlib.sha256(state.encode("utf-8")).hexdigest(), (
        "T23: the recorded hash is " + repr(record.sha256)
    )

    # No sequence is parted: the file that travelled is the whole file, and the file
    # left out appears by name only.
    carried = json.loads(state)["diff"]["files"]
    assert len(carried) == 1, "T23: the cut state carries " + str(len(carried)) + " file(s)"
    assert carried[0]["patch"] == first.patch, (
        "T23: the file was cut: " + repr(carried[0]["patch"])
    )
    assert second.patch not in state, "T23: the omitted file travelled anyway"
    assert second.path in state, "T23: the omitted file is not named"
    assert "señal" in state, "T23: the non-ASCII content arrived escaped: " + repr(state)
    assert "\ufffd" not in state, "T23: the state carries a replacement character"

    # The same input under the same budget spends the same bytes.
    again = project_state(input_value, exact_budget - 1)
    assert isinstance(again, decision.Pass), "T23: the repeated cut was refused: " + repr(again)
    assert again.value.state == state, "T23: the repeated cut gave another state"


def test_over_budget_metadata_stops_before_transport_and_each_pass_has_its_own_budget():
    """atelier projection T24: over-budget metadata stops before transport and each pass has its own budget"""

    def spec_json(value):
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )

    def required(name):
        value = getattr(decision, name, None)
        assert value is not None, "T24: the module does not carry " + name
        return value

    DiffFile = required("DiffFile")
    ProjectionInput = required("ProjectionInput")
    decide_projected = required("decide_projected")
    state_budget = required("state_budget")
    assert decision.STATE_BYTES_VARIABLE == "ATELIER_DECISION_STATE_BYTES", (
        "T24: the first budget variable is " + repr(decision.STATE_BYTES_VARIABLE)
    )
    assert decision.STATE_BYTES_SECOND_VARIABLE == "ATELIER_DECISION_STATE_BYTES_SECOND", (
        "T24: the second budget variable is " + repr(decision.STATE_BYTES_SECOND_VARIABLE)
    )

    saved = json.loads(
        (FIXTURES / "projection-diff-two-files.json").read_text(encoding="utf-8")
    )
    files = tuple(DiffFile(entry["path"], entry["patch"]) for entry in saved["files"])
    ordered = tuple(sorted(files, key=lambda item: item.path))
    assert len(ordered) == 2, "T24: the fixture carries " + str(len(ordered)) + " file(s)"
    first, second = ordered
    original_bytes = sum(len(item.patch.encode("utf-8")) for item in ordered)

    criteria = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }
    instructions = "Decide whether the whole diff may travel."
    metadata = {"step": 4, "seam": "S4 decision-projection"}
    questions = {"q1": decision.DecisionQuestion(instructions=instructions, criteria=criteria)}
    input_value = ProjectionInput(metadata=metadata, questions=questions, diff=files)

    def expected_state(included, omitted):
        return {
            "metadata": metadata,
            "diff": {
                "files": [{"path": item.path, "patch": item.patch} for item in included],
                "omittedFiles": [item.path for item in omitted],
                "truncated": bool(omitted),
                "originalDiffBytes": original_bytes,
                "includedDiffBytes": sum(len(item.patch.encode("utf-8")) for item in included),
            },
        }

    one_file_budget = len(spec_json(expected_state((first,), (second,))).encode("utf-8"))
    two_file_budget = len(spec_json(expected_state(ordered, ())).encode("utf-8"))
    assert one_file_budget < two_file_budget, (
        "T24: the two budgets are " + repr((one_file_budget, two_file_budget))
    )

    # Each pass reads its own variable and never the variable of the other one. A pass
    # with no variable of its own takes the default this module declares for that pass,
    # and the second default is strictly larger than the first so the second pass can
    # see more evidence than the first.
    first_only = {"ATELIER_DECISION_STATE_BYTES": str(one_file_budget)}
    budget = state_budget(first_only, 1)
    assert isinstance(budget, decision.Pass), "T24: the first budget was refused: " + repr(budget)
    assert budget.value == one_file_budget, "T24: the first budget is " + repr(budget.value)
    stolen = state_budget(first_only, 2)
    assert (
        isinstance(stolen, decision.Pass)
        and stolen.value == decision.DEFAULT_STATE_BYTES_SECOND
        and stolen.value != one_file_budget
    ), "T24: the second pass did not fall back to its own default: " + repr(stolen)
    second_only = {"ATELIER_DECISION_STATE_BYTES_SECOND": str(two_file_budget)}
    budget = state_budget(second_only, 2)
    assert isinstance(budget, decision.Pass), "T24: the second budget was refused: " + repr(budget)
    assert budget.value == two_file_budget, "T24: the second budget is " + repr(budget.value)
    stolen = state_budget(second_only, 1)
    assert (
        isinstance(stolen, decision.Pass)
        and stolen.value == decision.DEFAULT_STATE_BYTES
        and stolen.value != two_file_budget
    ), "T24: the first pass did not fall back to its own default: " + repr(stolen)
    missing = state_budget({}, 1)
    assert isinstance(missing, decision.Pass) and missing.value == decision.DEFAULT_STATE_BYTES, (
        "T24: a pass without a budget did not take its default: " + repr(missing)
    )
    missing_second = state_budget({}, 2)
    assert (
        isinstance(missing_second, decision.Pass)
        and missing_second.value == decision.DEFAULT_STATE_BYTES_SECOND
    ), "T24: the second pass without a budget did not take its default: " + repr(missing_second)
    assert decision.DEFAULT_STATE_BYTES < decision.DEFAULT_STATE_BYTES_SECOND, (
        "T24: the second default is not larger than the first"
    )
    refused = state_budget({"ATELIER_DECISION_STATE_BYTES": "0"}, 1)
    assert isinstance(refused, decision.Failure) and refused.code == "DECISION_INVALID", (
        "T24: an explicit budget of zero was accepted: " + repr(refused)
    )

    class CountedTransport:
        source = "response-file"

        def __init__(self, path):
            self.path = path
            self.calls = 0

        def fetch(self, request):
            self.calls += 1
            return decision.ResponseFileTransport(self.path).fetch(request)

    config = decision.config_from_environment(
        {"ATELIER_DECISION_THRESHOLD_PLAN": "0.80"}, use_response_file=True
    )
    assert isinstance(config, decision.Pass), "T24: the config was refused: " + repr(config)
    response = str(FIXTURES / "projection-response-two-questions.json")

    # A minimal first budget: the fixed metadata and the questions alone cannot fit,
    # so no byte of diff enters and no call is paid.
    minimal = {
        "ATELIER_DECISION_STATE_BYTES": "1",
        "ATELIER_DECISION_STATE_BYTES_SECOND": str(two_file_budget),
    }
    unpaid = CountedTransport(response)
    stopped = decide_projected(config.value, "plan", 1, minimal, input_value, unpaid)
    assert isinstance(stopped, decision.Failure), (
        "T24: over-budget metadata was projected anyway: " + repr(stopped)
    )
    assert stopped.code == "EVIDENCE_TOO_LARGE", "T24: the rejection is " + repr(stopped.code)
    assert unpaid.calls == 0, (
        "T24: the transport was called " + str(unpaid.calls) + " time(s) before the budget "
        "stopped the pass"
    )

    # The second pass declares a bigger budget, and its projection is bigger: more
    # files and more diff bytes, out of the same state.
    growing = {
        "ATELIER_DECISION_STATE_BYTES": str(one_file_budget),
        "ATELIER_DECISION_STATE_BYTES_SECOND": str(two_file_budget),
    }
    paid = CountedTransport(response)
    early = decide_projected(config.value, "plan", 1, growing, input_value, paid)
    assert isinstance(early, decision.Pass), "T24: the first pass was refused: " + repr(early)
    later = decide_projected(config.value, "plan", 2, growing, input_value, paid)
    assert isinstance(later, decision.Pass), "T24: the second pass was refused: " + repr(later)
    assert paid.calls == 2, "T24: the transport was called " + str(paid.calls) + " time(s)"

    first_projection = early.value.projection
    second_projection = later.value.projection
    assert first_projection.record.includedFiles == (first.path,), (
        "T24: the first pass included " + repr(first_projection.record.includedFiles)
    )
    assert second_projection.record.includedFiles == tuple(item.path for item in ordered), (
        "T24: the second pass included " + repr(second_projection.record.includedFiles)
    )
    assert len(second_projection.record.includedFiles) > len(
        first_projection.record.includedFiles
    ), "T24: the second pass included no more files than the first"
    assert (
        second_projection.record.includedDiffBytes > first_projection.record.includedDiffBytes
    ), "T24: the second pass carried no more diff than the first"
    assert len(second_projection.state.encode("utf-8")) > len(
        first_projection.state.encode("utf-8")
    ), "T24: the second projection is no bigger than the first"
    assert first_projection.record.truncated is True, "T24: the first pass was not truncated"
    assert second_projection.record.truncated is False, "T24: the second pass was truncated"
    assert early.value.evidence.passNumber == 1 and later.value.evidence.passNumber == 2, (
        "T24: the passes are "
        + repr((early.value.evidence.passNumber, later.value.evidence.passNumber))
    )
    earlier_document = early.value.evidence.as_document()
    assert earlier_document["pass"] == 1 and later.value.evidence.as_document()["pass"] == 2, (
        "T24: the evidence passes are "
        + repr((earlier_document["pass"], later.value.evidence.as_document()["pass"]))
    )


def test_the_state_carries_metadata_and_diff_only_and_the_questions_travel_once():
    """atelier projection T155: the state carries metadata and diff only and the questions travel once"""
    criteria = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }
    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether step 4 may land.", criteria=criteria
        ),
        "q2": decision.DecisionQuestion(
            instructions="Decide whether the diff may travel whole.", criteria=criteria
        ),
    }
    metadata = {"step": 4, "seam": "T155 projection"}
    files = (decision.DiffFile("src/a.py", "+x\n"),)
    input_value = decision.ProjectionInput(metadata=metadata, questions=questions, diff=files)

    projected = decision.project_state(input_value, 65536)
    assert isinstance(projected, decision.Pass), (
        "T155: the projection was refused: " + repr(projected)
    )
    state = projected.value.state
    document = json.loads(state)
    assert list(document) == ["diff", "metadata"], (
        "T155: the state carries " + repr(list(document))
    )
    assert "questions" not in document, "T155: the state carries the questions: " + repr(state)
    assert sorted(projected.value.questions) == ["q1", "q2"], (
        "T155: the projection holds " + repr(getattr(projected.value, "questions", None))
    )

    built = decision.build_request("response-file", None, state, questions)
    assert isinstance(built, decision.Pass), "T155: the request was refused: " + repr(built)
    assert sorted(built.value.body["questions"]) == ["q1", "q2"], (
        "T155: the request carries " + repr(sorted(built.value.body["questions"]))
    )
    assert "questions" not in built.value.body["state"], (
        "T155: the request state carries the questions as well: " + repr(built.value.body["state"])
    )

    recorded = machine.projection_document(projected.value)
    assert list(recorded) == [
        "sha256",
        "truncated",
        "originalDiffBytes",
        "includedDiffBytes",
        "includedFiles",
        "omittedFiles",
        "state",
        "questions",
    ], "T155: the recorded projection carries " + repr(list(recorded))
    assert recorded["state"] == state, "T155: the recorded state is " + repr(recorded["state"])
    assert sorted(recorded.get("questions") or {}) == ["q1", "q2"], (
        "T155: the recorded projection carries " + repr(recorded.get("questions"))
    )
    assert recorded["questions"]["q1"] == {
        "type": "choice",
        "instructions": "Decide whether step 4 may land.",
        "criteria": criteria,
    }, "T155: the recorded question is " + repr(recorded["questions"]["q1"])

    empty = decision.project_state(
        decision.ProjectionInput(metadata=metadata, questions=questions, diff=()), 65536
    )
    assert isinstance(empty, decision.Pass), (
        "T155: the empty projection was refused: " + repr(empty)
    )
    fixed_document = {
        "metadata": metadata,
        "diff": {
            "files": [],
            "omittedFiles": ["src/a.py"],
            "truncated": True,
            "originalDiffBytes": len("+x\n".encode("utf-8")),
            "includedDiffBytes": 0,
        },
    }
    fixed = len(
        json.dumps(
            fixed_document, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    )
    stopped = decision.project_state(input_value, 1)
    assert isinstance(stopped, decision.Failure), (
        "T155: the over-budget metadata was projected anyway: " + repr(stopped)
    )
    assert stopped.code == "EVIDENCE_TOO_LARGE", "T155: the rejection is " + repr(stopped.code)
    assert stopped.detail == (
        "the fixed metadata alone is "
        + str(fixed)
        + " bytes, the budget is 1 bytes: reduce the evidence and repeat the same pass"
    ), (
        "T155: the refusal detail is " + repr(stopped.detail)
    )


def test_a_question_over_the_pass_budget_is_refused_before_any_call():
    """atelier projection T162: a question over the pass budget is refused before any call"""

    class CountedTransport:
        """A transport that records whether the seat was reached at all."""

        source = "response-file"

        def __init__(self):
            self.calls = 0

        def fetch(self, request):
            self.calls += 1
            return decision.Failure("MODEL_UNAVAILABLE", "the transport was called")

    def canonical(value):
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )

    criteria = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }
    first = decision.DecisionQuestion(
        instructions="Decide whether step 2 may land.", criteria=criteria
    )
    metadata = {"step": 2, "seam": "T162 question budget"}
    patch = "+" + "x" * 4000 + "\n"
    files = (decision.DiffFile("src/a.py", patch),)
    opening = decision.ProjectionInput(metadata=metadata, questions={"q1": first}, diff=files)

    projected = decision.project_state(opening, 1024)
    assert isinstance(projected, decision.Pass), (
        "T162: the first projection was refused: " + repr(projected)
    )
    assert projected.value.record.omittedFiles == ("src/a.py",), (
        "T162: the first pass cut " + repr(projected.value.record.omittedFiles)
    )

    second = decision.DecisionQuestion(
        instructions=first.instructions + " " + "x" * 4000, criteria=criteria
    )
    document = {
        "q1": {
            "type": "choice",
            "instructions": second.instructions,
            "criteria": dict(second.criteria),
        }
    }
    size = len(canonical(document).encode("utf-8"))
    assert size > 1024, (
        "T162: the second question weighs " + str(size) + " bytes, the budget is 1024 bytes"
    )
    second_input = decision.ProjectionInput(
        metadata=metadata, questions={"q1": second}, diff=files
    )

    refused = decision.project_state(second_input, 1024)
    assert isinstance(refused, decision.Failure), (
        "T162: the over-budget question was projected anyway: " + repr(refused)
    )
    assert refused.code == "EVIDENCE_TOO_LARGE", (
        "T162: the question refusal carries " + repr(refused.code)
    )
    assert refused.detail == (
        "the questions alone are "
        + str(size)
        + " bytes, the budget is 1024 bytes: reduce the evidence and repeat the same pass"
    ), (
        "T162: the question refusal detail is " + repr(refused.detail)
    )

    at_boundary = decision.project_state(second_input, size)
    assert isinstance(at_boundary, decision.Pass), (
        "T162: the question at the budget was refused: " + repr(at_boundary)
    )
    over_boundary = decision.project_state(second_input, size - 1)
    assert isinstance(over_boundary, decision.Failure), (
        "T162: the question one byte over the budget was projected: " + repr(over_boundary)
    )
    assert over_boundary.code == "EVIDENCE_TOO_LARGE", (
        "T162: the one byte over the budget carries " + repr(over_boundary.code)
    )

    config = decision.config_from_environment({}, use_response_file=True)
    assert isinstance(config, decision.Pass), (
        "T162: the config was refused: " + repr(config)
    )
    counted = CountedTransport()
    unpaid = decision.decide_projected(
        config.value,
        "plan",
        2,
        {"ATELIER_DECISION_STATE_BYTES_SECOND": "1024"},
        second_input,
        counted,
    )
    assert isinstance(unpaid, decision.Failure), (
        "T162: the over-budget second pass decided " + repr(unpaid)
    )
    assert unpaid.code == "EVIDENCE_TOO_LARGE", (
        "T162: the over-budget second pass carries " + repr(unpaid.code)
    )
    assert unpaid.detail == refused.detail, (
        "T162: the second pass refusal detail is " + repr(unpaid.detail)
    )
    assert counted.calls == 0, "T162: the transport was called " + str(counted.calls) + " time(s)"
