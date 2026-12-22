"""Cases for the decision seat of pablo-atelier."""

import hashlib
import json

from atelier.helpers import FIXTURES, script

decision = script("atelier_decision")


def test_the_request_uses_the_choice_contract_and_the_response_file_touches_no_environment():
    """atelier decision T15: the request uses the choice contract and the response file touches no environment"""
    fixture = FIXTURES / "decision-response-allow.json"

    class RecordedEnvironment(dict):
        """The process environment, recording every name the client reads."""

        def __init__(self, values):
            super().__init__(values)
            self.read = []

        def get(self, name, default=None):
            self.read.append(name)
            return super().get(name, default)

    endpoint_names = (
        "SYSTEMONE_BASE_URL",
        "SYSTEMONE_API_KEY",
        "SYSTEMONE_MODEL",
    )

    environment = RecordedEnvironment({"ATELIER_DECISION_THRESHOLD_COMMIT": "0.80"})
    resolved = decision.config_from_environment(environment, use_response_file=True)
    assert isinstance(resolved, decision.Pass), (
        "T15: the response file was refused: " + repr(resolved)
    )
    config = resolved.value
    assert config.source == "response-file", "T15: the source is " + repr(config.source)
    assert config.model is None, "T15: the model is " + repr(config.model)
    assert config.base_url is None, "T15: the base url is " + repr(config.base_url)
    assert config.api_key is None, "T15: an api key was resolved"
    assert config.thresholds["commit"] == 0.80, (
        "T15: the commit threshold is " + repr(config.thresholds.get("commit"))
    )
    assert config.timeout_seconds == 120.0, "T15: the timeout is " + repr(config.timeout_seconds)
    unread = [name for name in environment.read if name in endpoint_names]
    assert unread == [], "T15: the response file read the endpoint environment: " + repr(unread)

    # The families that are not the account carry a default, so a fresh clone runs
    # without being configured; the environment overrides any of them.
    assert decision.DEFAULT_THRESHOLDS["commit"] == 0.70, (
        "T15: the default threshold is " + repr(decision.DEFAULT_THRESHOLDS.get("commit"))
    )
    bare = RecordedEnvironment(
        {
            "SYSTEMONE_BASE_URL": "https://example.test",
            "SYSTEMONE_API_KEY": "synthetic",
            "SYSTEMONE_MODEL": "synthetic-model",
        }
    )
    defaulted = decision.config_from_environment(bare, use_response_file=False)
    assert isinstance(defaulted, decision.Pass), (
        "T15: the defaulted config was refused: " + repr(defaulted)
    )
    assert defaulted.value.thresholds["commit"] == decision.DEFAULT_THRESHOLDS["commit"], (
        "T15: the threshold default is " + repr(defaulted.value.thresholds.get("commit"))
    )
    overridden = decision.config_from_environment(
        dict(bare, ATELIER_DECISION_THRESHOLD_COMMIT="0.95"), use_response_file=False
    )
    assert isinstance(overridden, decision.Pass), (
        "T15: the override was refused: " + repr(overridden)
    )
    assert overridden.value.thresholds["commit"] == 0.95, (
        "T15: the override is " + repr(overridden.value.thresholds.get("commit"))
    )
    bad = decision.config_from_environment(
        dict(bare, ATELIER_DECISION_THRESHOLD_COMMIT="1.5"), use_response_file=False
    )
    assert isinstance(bad, decision.Failure) and bad.code == "DECISION_INVALID", (
        "T15: an out-of-range threshold was accepted: " + repr(bad)
    )
    no_account = decision.config_from_environment({}, use_response_file=False)
    assert isinstance(no_account, decision.Failure) and no_account.code == "DECISION_INVALID", (
        "T15: an endpoint without the account names was accepted: " + repr(no_account)
    )
    assert "missing" in no_account.detail, (
        "T15: the rejection does not name what is missing: " + no_account.detail
    )

    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether the step may sign its evidence.",
            criteria={
                "allow": "The step stays inside the approved paths.",
                "deny": "The step leaves the approved paths.",
            },
        )
    }
    state = "{\"files\": [\"a.py\", \"b.py\"], \"step\": 3}"
    built = decision.build_request("response-file", None, state, questions)
    assert isinstance(built, decision.Pass), "T15: the request was refused: " + repr(built)
    request = built.value
    expected = (
        "{\"model\":null,\"questions\":{\"q1\":{\"criteria\":"
        "{\"allow\":\"The step stays inside the approved paths.\","
        "\"deny\":\"The step leaves the approved paths.\"},"
        "\"instructions\":\"Decide whether the step may sign its evidence.\","
        "\"type\":\"choice\"}},"
        "\"state\":{\"files\":[\"a.py\",\"b.py\"],\"step\":3}}"
    )
    assert request.text == expected, "T15: the canonical body is " + repr(request.text)
    assert request.sha256 == hashlib.sha256(expected.encode("utf-8")).hexdigest(), (
        "T15: the request hash is " + repr(request.sha256)
    )
    assert sorted(request.body) == ["model", "questions", "state"], (
        "T15: the body carries " + repr(sorted(request.body))
    )
    assert request.body["model"] is None, "T15: the body model is " + repr(request.body["model"])
    assert request.body["state"] == {"files": ["a.py", "b.py"], "step": 3}, (
        "T15: the body state is " + repr(request.body["state"])
    )
    question = request.body["questions"]["q1"]
    assert sorted(question) == ["criteria", "instructions", "type"], (
        "T15: the question carries " + repr(sorted(question))
    )
    assert question["type"] == "choice", "T15: the question type is " + repr(question["type"])
    assert question["criteria"] == {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }, "T15: the criteria are " + repr(question["criteria"])
    assert "ATELIER_DECISION" not in request.text, (
        "T15: the body carries an environment name: " + repr(request.text)
    )

    named = decision.build_request("endpoint", "fixture-model", state, questions)
    assert isinstance(named, decision.Pass), (
        "T15: the endpoint request was refused: " + repr(named)
    )
    assert named.value.body["model"] == "fixture-model", (
        "T15: the endpoint model is " + repr(named.value.body["model"])
    )

    transport = decision.ResponseFileTransport(str(fixture))
    decided = decision.decide(
        request, decision.Threshold("commit", config.thresholds["commit"]), transport
    )
    assert isinstance(decided, decision.Pass), (
        "T15: the saved answer was refused: " + repr(decided)
    )
    evidence = decided.value
    assert evidence.source == "response-file", (
        "T15: the evidence source is " + repr(evidence.source)
    )
    assert evidence.model is None, "T15: the evidence model is " + repr(evidence.model)
    assert evidence.requestSha256 == request.sha256, (
        "T15: the evidence request hash is " + repr(evidence.requestSha256)
    )
    assert (
        evidence.responseSha256
        == hashlib.sha256(fixture.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    ), "T15: the evidence response hash is " + repr(evidence.responseSha256)
    assert evidence.threshold == 0.80, (
        "T15: the evidence threshold is " + repr(evidence.threshold)
    )


def test_the_vote_is_the_higher_probability_never_the_returned_choice():
    """atelier decision T16: the vote is the higher probability, never the returned choice"""
    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether the step may sign its evidence.",
            criteria={
                "allow": "The step stays inside the approved paths.",
                "deny": "The step leaves the approved paths.",
            },
        )
    }
    built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
    assert isinstance(built, decision.Pass), "T16: the request was refused: " + repr(built)
    transport = decision.ResponseFileTransport(str(FIXTURES / "decision-response-allow.json"))
    decided = decision.decide(built.value, decision.Threshold("commit", 0.80), transport)
    assert isinstance(decided, decision.Pass), (
        "T16: the saved answer was refused: " + repr(decided)
    )
    evidence = decided.value
    assert evidence.votes == {"q1": decision.Vote("allow", 0.8)}, (
        "T16: the vote is " + repr(evidence.votes) + " and the returned choice was deny"
    )
    assert evidence.returnedChoices == {"q1": "deny"}, (
        "T16: the returned choice is " + repr(evidence.returnedChoices)
    )
    assert evidence.probabilities == {"q1": {"allow": 0.8, "deny": 0.1}}, (
        "T16: the probabilities are " + repr(evidence.probabilities)
    )
    assert evidence.threshold == 0.80, "T16: the threshold is " + repr(evidence.threshold)


def test_a_maximum_below_the_threshold_keeps_its_vote_and_an_exact_tie_is_a_tie():
    """atelier decision T17: a maximum below the threshold keeps its vote and an exact tie is a tie"""

    def vote_of(name, threshold):
        questions = {
            "q1": decision.DecisionQuestion(
                instructions="Decide whether the step may sign its evidence.",
                criteria={
                    "allow": "The step stays inside the approved paths.",
                    "deny": "The step leaves the approved paths.",
                },
            )
        }
        built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
        assert isinstance(built, decision.Pass), "T17: the request was refused: " + repr(built)
        transport = decision.ResponseFileTransport(str(FIXTURES / name))
        decided = decision.decide(built.value, decision.Threshold("commit", threshold), transport)
        assert isinstance(decided, decision.Pass), (
            "T17: the saved answer was refused: " + repr(decided)
        )
        return decided.value.votes["q1"]

    # A maximum that does not reach the threshold is the vote of that pass all the
    # same: .79 under .80 votes allow, and the threshold is read by the aggregate.
    below = vote_of("decision-response-below-threshold.json", 0.80)
    assert below == decision.Vote("allow", 0.79), (
        "T17: a maximum of .79 under .80 votes " + repr(below)
    )

    # An exact tie at the top is a tie, whether it sits under the threshold or the
    # threshold would let the alphabetically first label reach it.
    tied = vote_of("decision-response-tie.json", 0.80)
    assert tied == decision.Vote("tie", 0.45), "T17: a .45/.45 tie under .80 votes " + repr(tied)
    tied_above = vote_of("decision-response-tie.json", 0.40)
    assert tied_above == decision.Vote("tie", 0.45), (
        "T17: a .45/.45 tie over .40 votes " + repr(tied_above)
    )


def test_a_decisive_deny_is_still_a_denial():
    """atelier decision T18: a decisive deny is still a denial"""
    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether the step may sign its evidence.",
            criteria={
                "allow": "The step stays inside the approved paths.",
                "deny": "The step leaves the approved paths.",
            },
        )
    }
    built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
    assert isinstance(built, decision.Pass), "T18: the request was refused: " + repr(built)
    transport = decision.ResponseFileTransport(str(FIXTURES / "decision-response-deny.json"))
    decided = decision.decide(built.value, decision.Threshold("commit", 0.80), transport)
    assert isinstance(decided, decision.Pass), (
        "T18: the saved answer was refused: " + repr(decided)
    )
    evidence = decided.value
    assert evidence.votes == {"q1": decision.Vote("deny", 0.9)}, (
        "T18: the vote is " + repr(evidence.votes) + " and the returned choice was allow"
    )
    assert evidence.returnedChoices == {"q1": "allow"}, (
        "T18: the returned choice is " + repr(evidence.returnedChoices)
    )
    assert evidence.probabilities == {"q1": {"allow": 0.05, "deny": 0.9}}, (
        "T18: the probabilities are " + repr(evidence.probabilities)
    )


def test_a_malformed_response_wins_the_new_closed_code():
    """atelier decision T19: a malformed response wins the new closed code"""

    def refusal(name):
        questions = {
            "q1": decision.DecisionQuestion(
                instructions="Decide whether the step may sign its evidence.",
                criteria={
                    "allow": "The step stays inside the approved paths.",
                    "deny": "The step leaves the approved paths.",
                },
            )
        }
        built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
        assert isinstance(built, decision.Pass), "T19: the request was refused: " + repr(built)
        transport = decision.ResponseFileTransport(str(FIXTURES / name))
        return decision.decide(built.value, decision.Threshold("commit", 0.80), transport)

    # Every way an answer can arrive unreadable is the same closed rejection: the
    # text is not JSON, it carries no answers, it skips the id that was asked, it
    # skips the probabilities, or a probability is not a usable number.
    malformed = (
        "decision-response-invalid.json",
        "decision-response-no-answers.json",
        "decision-response-missing-answer.json",
        "decision-response-missing-probabilities.json",
        "decision-response-boolean.json",
        "decision-response-string.json",
        "decision-response-nan.json",
        "decision-response-out-of-range.json",
    )
    for name in malformed:
        result = refusal(name)
        assert isinstance(result, decision.Failure), (
            "T19: " + name + " was read as " + repr(result)
        )
        assert result.code == "MODEL_OUTPUT_INVALID", (
            "T19: " + name + " gave " + repr(result.code)
        )


def test_confidence_and_joint_never_move_the_vote_and_every_metadata_survives():
    """atelier decision T20: confidence and joint never move the vote and every metadata survives"""
    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether the step may sign its evidence.",
            criteria={
                "allow": "The step stays inside the approved paths.",
                "deny": "The step leaves the approved paths.",
            },
        )
    }
    built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
    assert isinstance(built, decision.Pass), "T20: the request was refused: " + repr(built)
    request = built.value
    transport = decision.ResponseFileTransport(str(FIXTURES / "decision-response-metadata.json"))
    decided = decision.decide(request, decision.Threshold("commit", 0.60), transport)
    assert isinstance(decided, decision.Pass), (
        "T20: the saved answer was refused: " + repr(decided)
    )
    evidence = decided.value

    # The choice says deny, confidence and joint say deny, and the probabilities, which
    # do not sum to one, say allow: only the probabilities decide the vote.
    assert evidence.votes == {"q1": decision.Vote("allow", 0.7)}, (
        "T20: the vote is " + repr(evidence.votes) + " while confidence and joint say deny"
    )

    document = evidence.as_document()
    assert tuple(document) == (
        "source",
        "model",
        "pass",
        "requestSha256",
        "responseSha256",
        "probabilities",
        "returnedChoices",
        "threshold",
        "thresholdKind",
        "votes",
        "confidence",
        "joint",
        "usage",
        "cost",
        "energy",
        "projection",
    ), "T20: the evidence document carries " + repr(tuple(document))
    assert tuple(document["projection"]) == (
        "sha256",
        "truncated",
        "originalDiffBytes",
        "includedDiffBytes",
        "includedFiles",
        "omittedFiles",
    ), "T20: the evidence carries a projection of " + repr(document["projection"])
    assert document["source"] == "response-file", "T20: the source is " + repr(document["source"])
    assert document["model"] is None, "T20: the model is " + repr(document["model"])
    assert document["pass"] == 1, "T20: the pass is " + repr(document["pass"])
    assert document["requestSha256"] == request.sha256, (
        "T20: the request hash is " + repr(document["requestSha256"])
    )
    assert document["probabilities"] == {"q1": {"allow": 0.7, "deny": 0.2}}, (
        "T20: the probabilities are " + repr(document["probabilities"])
    )
    assert document["returnedChoices"] == {"q1": "deny"}, (
        "T20: the returned choices are " + repr(document["returnedChoices"])
    )
    assert document["threshold"] == 0.60, "T20: the threshold is " + repr(document["threshold"])
    assert document["thresholdKind"] == "commit", (
        "T20: the threshold family is " + repr(document.get("thresholdKind"))
    )
    assert document["votes"] == {"q1": {"label": "allow", "probability": 0.7}}, (
        "T20: the votes are " + repr(document["votes"])
    )
    assert document["confidence"] == {"q1": {"allow": 0.02, "deny": 0.97, "uncertain": 0.01}}, (
        "T20: the confidence is " + repr(document["confidence"])
    )
    assert document["joint"] == {"q1": {"allow": 0.01, "deny": 0.98, "uncertain": 0.01}}, (
        "T20: the joint is " + repr(document["joint"])
    )
    assert document["usage"] == {"input_tokens": 1234, "output_tokens": 56, "total_tokens": 1290}, (
        "T20: the usage is " + repr(document["usage"])
    )
    assert document["cost"] == {"currency": "USD", "amount": 0.0123}, (
        "T20: the cost is " + repr(document["cost"])
    )
    assert document["energy"] == {"joules": 42.5}, "T20: the energy is " + repr(document["energy"])


def test_the_seat_is_asked_two_options_and_a_third_criterion_is_refused():
    """atelier decision T152: the seat is asked two options and a third criterion is refused"""

    def question(criteria):
        return {
            "q1": decision.DecisionQuestion(
                instructions="Decide whether the step may sign its evidence.", criteria=criteria
            )
        }

    ballot = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }

    built = decision.build_request("response-file", None, "{\"step\": 3}", question(ballot))
    assert isinstance(built, decision.Pass), (
        "T152: the two-option request was refused: " + repr(built)
    )
    assert sorted(built.value.body["questions"]["q1"]["criteria"]) == ["allow", "deny"], (
        "T152: the request asks " + repr(sorted(built.value.body["questions"]["q1"]["criteria"]))
    )

    # A third criterion asks the seat to abstain in its own words, while the abstention
    # is computed here: the question is refused before any request exists.
    third = dict(ballot, uncertain="The evidence does not settle either label.")
    refused = decision.build_request("response-file", None, "{\"step\": 3}", question(third))
    assert isinstance(refused, decision.Failure), (
        "T152: a third criterion built " + repr(refused)
    )
    assert refused.code == "DECISION_INVALID", "T152: the third criterion gave " + repr(refused.code)
    assert "uncertain" in refused.detail, (
        "T152: the rejection does not name the third criterion: " + refused.detail
    )
    projected = decision.project_state(
        decision.ProjectionInput(metadata={"step": 3}, questions=question(third), diff=()), 65536
    )
    assert isinstance(projected, decision.Failure) and projected.code == "DECISION_INVALID", (
        "T152: the projection accepted a third criterion: " + repr(projected)
    )


def test_the_vote_is_the_higher_of_the_two_probabilities_never_a_third():
    """atelier decision T153: the vote is the higher of the two probabilities, never a third"""

    def votes_of(probabilities):
        """Return the two votes one answer was read as, or stop when it was refused."""
        text = json.dumps({"answers": {"q1": {"choice": "allow", "probabilities": probabilities}}})
        read = decision.read_response(text, ("q1",))
        assert isinstance(read, decision.Pass), "T153: the answer was refused: " + repr(read)
        return read.value.answers["q1"].probabilities

    # A maximum that does not reach the threshold is the vote of the pass all the same,
    # and a third number the seat also returned neither decides nor travels.
    under = votes_of({"allow": 0.6, "deny": 0.4, "uncertain": 0.9})
    assert under == {"allow": 0.6, "deny": 0.4}, "T153: the ballot read " + repr(under)
    assert decision.vote_for(under, 0.70) == decision.Vote("allow", 0.6), (
        "T153: a maximum of .6 under .70 votes " + repr(decision.vote_for(under, 0.70))
    )

    # A third probability never decides: the seat scores allow and deny, and the vote
    # is computed from those two numbers.
    over = votes_of({"allow": 0.9, "deny": 0.05, "uncertain": 0.99})
    assert over == {"allow": 0.9, "deny": 0.05}, "T153: the ballot read " + repr(over)
    assert decision.vote_for(over, 0.70) == decision.Vote("allow", 0.9), (
        "T153: a .99 third probability made the vote " + repr(decision.vote_for(over, 0.70))
    )

    # A vote the seat leaves out reads as zero, so the vote it returned decides alone.
    half = votes_of({"allow": 0.9})
    assert half == {"allow": 0.9, "deny": 0.0}, "T153: a missing vote read as " + repr(half)
    assert decision.vote_for(half, 0.70) == decision.Vote("allow", 0.9), (
        "T153: a lone allow votes " + repr(decision.vote_for(half, 0.70))
    )

    tied = votes_of({"allow": 0.45, "deny": 0.45})
    assert decision.vote_for(tied, 0.40) == decision.Vote("tie", 0.45), (
        "T153: a .45/.45 tie over .40 votes " + repr(decision.vote_for(tied, 0.40))
    )

    # An answer that scores neither vote is refused, and the refusal names both.
    neither = decision.read_response(
        json.dumps({"answers": {"q1": {"probabilities": {"uncertain": 0.9}}}}), ("q1",)
    )
    assert isinstance(neither, decision.Failure), (
        "T153: an answer that scores neither vote read " + repr(neither)
    )
    assert neither.code == "MODEL_OUTPUT_INVALID", (
        "T153: an answer that scores neither vote carries " + repr(neither)
    )
    assert neither.detail == "the answer for q1 scores neither allow nor deny", (
        "T153: the refusal of an answer that scores neither vote says " + repr(neither.detail)
    )


def test_a_vote_is_the_higher_probability_or_a_tie():
    """atelier decision T1: a vote is the higher probability or a tie"""
    allowed = decision.vote_for({"allow": 0.8, "deny": 0.1}, 0.80)
    assert allowed == decision.Vote("allow", 0.8), (
        "T1: an .8 allow against a .1 deny votes " + repr(allowed)
    )
    tied = decision.vote_for({"allow": 0.45, "deny": 0.45}, 0.80)
    assert tied == decision.Vote("tie", 0.45), "T1: a .45/.45 tie votes " + repr(tied)


def test_one_vote_over_the_threshold_settles_the_question():
    """atelier decision T2: one vote over the threshold settles the question"""
    pending = decision.aggregate([decision.Vote("allow", 0.79)], 0.80)
    assert pending == "pending", "T2: a .79 allow under .80 leaves " + repr(pending)
    denied = decision.aggregate([decision.Vote("deny", 0.95)], 0.80)
    assert denied == "deny", "T2: a .95 deny under .80 settles the question " + repr(denied)


def test_two_allows_settle_the_question_below_the_threshold():
    """atelier decision T3: two allows settle the question below the threshold"""
    settled = decision.aggregate(
        [decision.Vote("allow", 0.60), decision.Vote("allow", 0.55)], 0.70
    )
    assert settled == "allow", "T3: two allows under .70 settle " + repr(settled)


def test_two_denies_below_the_threshold_and_a_split_go_to_the_coordinator():
    """atelier decision T4: two denies below the threshold and a split go to the coordinator"""
    denied = decision.aggregate(
        [decision.Vote("deny", 0.60), decision.Vote("deny", 0.55)], 0.70
    )
    assert denied == "escalate", "T4: two denies under .70 settle " + repr(denied)
    split = decision.aggregate(
        [decision.Vote("allow", 0.60), decision.Vote("deny", 0.55)], 0.70
    )
    assert split == "escalate", "T4: a split under .70 settles " + repr(split)
    tied = decision.aggregate([decision.Vote("tie", 0.45), decision.Vote("allow", 0.60)], 0.70)
    assert tied == "escalate", "T4: a tie beside an allow settles " + repr(tied)


def test_a_receipt_records_the_vote_of_each_pass_and_no_uncertain():
    """atelier decision T5: a receipt records the vote of each pass and no uncertain"""
    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether the step may sign its evidence.",
            criteria={
                "allow": "The step stays inside the approved paths.",
                "deny": "The step leaves the approved paths.",
            },
        )
    }
    built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
    assert isinstance(built, decision.Pass), "T5: the request was refused: " + repr(built)
    transport = decision.ResponseFileTransport(str(FIXTURES / "decision-response-allow.json"))
    decided = decision.decide(built.value, decision.Threshold("commit", 0.80), transport)
    assert isinstance(decided, decision.Pass), "T5: the saved answer was refused: " + repr(decided)
    document = decided.value.as_document()
    assert "votes" in document, "T5: the receipt carries " + repr(sorted(document))
    assert document["votes"] == {"q1": {"label": "allow", "probability": 0.8}}, (
        "T5: the votes of the pass are " + repr(document["votes"])
    )
    assert "uncertain" not in json.dumps(document), (
        "T5: the receipt carries an uncertain token: " + json.dumps(document)
    )


def test_the_metadata_alone_over_the_budget_is_a_caller_refusal():
    """atelier decision T14: the metadata alone over the budget is a caller refusal"""
    criteria = {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
    }
    question = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether step 4 may land.", criteria=criteria
        )
    }
    metadata = {"step": 4, "seam": "T14 caller refusal", "note": "x" * 900}
    refused = decision.project_state(
        decision.ProjectionInput(metadata=metadata, questions=question, diff=()), 100
    )
    assert isinstance(refused, decision.Failure), (
        "T14: the over-budget metadata was projected anyway: " + repr(refused)
    )
    assert refused.code == "EVIDENCE_TOO_LARGE", (
        "T14: the refusal carries " + repr(refused.code)
    )
    assert "the fixed metadata alone is " in refused.detail, (
        "T14: the refusal names no byte count: " + repr(refused.detail)
    )
    assert "the budget is 100 bytes" in refused.detail, (
        "T14: the refusal names no budget: " + repr(refused.detail)
    )
    assert "reduce the evidence and repeat the same pass" in refused.detail, (
        "T14: the refusal names no caller exit: " + repr(refused.detail)
    )
