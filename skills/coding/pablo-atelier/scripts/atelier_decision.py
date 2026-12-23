#!/usr/bin/env python3
"""The decision seat: the request it sends, the response boundary and the evidence it keeps.

The state the seat reads is projected by code: canonical JSON, no credential of
any kind, and a diff cut by whole files under a byte budget each pass declares
for itself.

The vote a decision produces is derived by code from the probabilities the
model returns. The choice, confidence and joint fields a response also carries
are kept as opaque evidence: this module reads them, and never decides with
them. Each question family has its own threshold, declared here as a default and
overridden by the environment; a present value that cannot be read is a
rejection, never a fallback.
"""

from __future__ import annotations

import json
import math
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple, Union

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atelier_kernel import (  # noqa: E402
    JUDGE_OUTPUT_MAX_BYTES,
    Failure,
    Pass,
    byte_size,
    enforce_evidence_ceiling,
    sha256_hex,
)

VOTES: Tuple[str, ...] = ("allow", "deny", "tie")

VOTE_LABELS: Tuple[str, ...] = ("allow", "deny")

SOURCE_ENDPOINT = "endpoint"
SOURCE_RESPONSE_FILE = "response-file"

SOURCES: Tuple[str, ...] = (SOURCE_ENDPOINT, SOURCE_RESPONSE_FILE)

ENDPOINT_PATH = "/v1/systemone"

DEFAULT_TIMEOUT_SECONDS = 120.0

DEFAULT_STATE_BYTES = 65536
DEFAULT_STATE_BYTES_SECOND = 131072

THRESHOLD_KINDS: Tuple[str, ...] = (
    "plan",
    "commit",
    "delete",
    "push",
    "rebase",
    "global-install",
    "open-pr",
    "refactor",
)

PLAN_KIND = "plan"

DEFAULT_THRESHOLDS: Mapping[str, float] = {
    "plan": 0.70,
    "commit": 0.70,
    "delete": 0.93,
    "push": 0.85,
    "rebase": 0.93,
    "global-install": 0.93,
    "open-pr": 0.85,
    "refactor": 0.70,
}

BASE_URL_VARIABLE = "SYSTEMONE_BASE_URL"
API_KEY_VARIABLE = "SYSTEMONE_API_KEY"
MODEL_VARIABLE = "SYSTEMONE_MODEL"
RETIRED_THRESHOLD_VARIABLE = "ATELIER_DECISION_THRESHOLD"
TIMEOUT_VARIABLE = "ATELIER_DECISION_TIMEOUT_SECONDS"
STATE_BYTES_VARIABLE = "ATELIER_DECISION_STATE_BYTES"
STATE_BYTES_SECOND_VARIABLE = "ATELIER_DECISION_STATE_BYTES_SECOND"


def threshold_variable(kind: str) -> str:
    """Return the variable one threshold family is set through."""
    return RETIRED_THRESHOLD_VARIABLE + "_" + kind.upper().replace("-", "_")


def _parse_number(text: Optional[str]) -> Optional[float]:
    """Return the finite number a text spells, or None when it is absent or not one."""
    if text is None:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


@dataclass(frozen=True)
class DecisionConfig:
    """The seat as the environment configures it."""

    source: str
    thresholds: Mapping[str, float]
    timeout_seconds: float
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    model: Optional[str] = None


@dataclass(frozen=True)
class Threshold:
    """One threshold with the family of questions it decides."""

    kind: str
    value: float


def _read_threshold(kind: str, value: Any) -> Union[Pass[Threshold], Failure]:
    """Return the threshold of one family, or the rejection of a family or a number it cannot place."""
    if kind not in THRESHOLD_KINDS:
        return Failure(
            "DECISION_INVALID",
            "the threshold kind must be one of "
            + ", ".join(THRESHOLD_KINDS)
            + ", got "
            + repr(kind),
        )
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return Failure("DECISION_INVALID", "the threshold must be a number between 0 and 1")
    number = float(value)
    if not math.isfinite(number) or number < 0.0 or number > 1.0:
        return Failure("DECISION_INVALID", "the threshold must be a number between 0 and 1")
    return Pass(Threshold(kind, number))


def threshold_for(config: DecisionConfig, kind: str) -> Union[Pass[Threshold], Failure]:
    """Return the threshold one family of questions is decided with, or the rejection of a bad one."""
    thresholds = config.thresholds if isinstance(config.thresholds, Mapping) else {}
    return _read_threshold(kind, thresholds.get(kind))


def config_from_environment(
    environ: Mapping[str, str], use_response_file: bool
) -> Union[Pass[DecisionConfig], Failure]:
    """Return the configuration the environment carries, or the rejection of a bad one.

    Every threshold family falls back to the default this module declares, so a fresh
    clone runs without being configured. A family that is present with a value the seat
    cannot read, an empty one included, is not an absent name and is refused, and so is
    the retired single name. A saved response needs no base URL, no key and no model, so
    in that mode those three names are never read: the file is the whole boundary and
    the process environment stays untouched. The three that belong to an account keep
    no default and fail closed when absent.
    """
    details: List[str] = []
    if environ.get(RETIRED_THRESHOLD_VARIABLE) is not None:
        details.append(
            RETIRED_THRESHOLD_VARIABLE
            + " is retired: name one threshold per family with "
            + ", ".join(threshold_variable(kind) for kind in THRESHOLD_KINDS)
        )
    thresholds: Dict[str, float] = {}
    for kind in THRESHOLD_KINDS:
        name = threshold_variable(kind)
        raw = environ.get(name)
        value = DEFAULT_THRESHOLDS[kind] if raw is None else _parse_number(raw)
        if value is None or value < 0.0 or value > 1.0:
            details.append(name + " must be a number between 0 and 1, got " + repr(raw))
            continue
        thresholds[kind] = value
    timeout_text = environ.get(TIMEOUT_VARIABLE)
    timeout = DEFAULT_TIMEOUT_SECONDS if timeout_text is None else _parse_number(timeout_text)
    if timeout is None or timeout <= 0.0:
        details.append(TIMEOUT_VARIABLE + " must be a positive number of seconds")
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    model: Optional[str] = None
    if use_response_file:
        source = SOURCE_RESPONSE_FILE
    else:
        source = SOURCE_ENDPOINT
        base_url = environ.get(BASE_URL_VARIABLE)
        api_key = environ.get(API_KEY_VARIABLE)
        model = environ.get(MODEL_VARIABLE)
        missing = [
            name
            for name, value in (
                (BASE_URL_VARIABLE, base_url),
                (API_KEY_VARIABLE, api_key),
                (MODEL_VARIABLE, model),
            )
            if not value
        ]
        if missing:
            details.append("missing environment variable(s): " + ", ".join(missing))
    if details:
        return Failure("DECISION_INVALID", "; ".join(details))
    return Pass(DecisionConfig(source, thresholds, timeout, base_url, api_key, model))


@dataclass(frozen=True)
class DecisionQuestion:
    """One question the seat answers: the instructions and the criterion of each vote."""

    instructions: str
    criteria: Mapping[str, str]


def _read_question(
    question: Any, label: str, details: List[str]
) -> Optional[DecisionQuestion]:
    """Return the question a caller declared, recording every defect it found."""
    if not isinstance(question, DecisionQuestion):
        details.append(label + " is not a decision question")
        return None
    if not isinstance(question.instructions, str) or question.instructions == "":
        details.append(label + ".instructions must be a non-empty string")
        return None
    criteria: Dict[str, str] = {}
    for key in question.criteria:
        if key not in VOTE_LABELS:
            details.append(label + ".criteria carries an unknown label: " + str(key))
    for key in VOTE_LABELS:
        text = question.criteria.get(key)
        if not isinstance(text, str) or text == "":
            details.append(label + ".criteria." + key + " must be a non-empty string")
            continue
        criteria[key] = text
    if len(criteria) != len(VOTE_LABELS):
        return None
    return DecisionQuestion(question.instructions, criteria)


def _read_questions(
    questions: Mapping[str, DecisionQuestion],
) -> Union[Mapping[str, DecisionQuestion], Failure]:
    """Return the questions one request carries, or the rejection that refuses them."""
    if not isinstance(questions, Mapping) or not questions:
        return Failure("DECISION_INVALID", "questions must be a non-empty map of id to question")
    details: List[str] = []
    resolved: Dict[str, DecisionQuestion] = {}
    for question_id in sorted(questions, key=str):
        if not isinstance(question_id, str) or question_id == "":
            details.append("a question id must be a non-empty string")
            continue
        question = _read_question(questions[question_id], "questions." + question_id, details)
        if question is not None:
            resolved[question_id] = question
    if details:
        return Failure("DECISION_INVALID", "; ".join(details))
    return resolved


def canonical_json(value: Any) -> str:
    """Return a value as canonical JSON: sorted keys, fixed separators, no NaN."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def _parse_positive_integer(text: Optional[str]) -> Optional[int]:
    """Return the positive integer a text spells, or None when it is absent or not one."""
    if text is None:
        return None
    try:
        value = int(text)
    except ValueError:
        return None
    if value <= 0:
        return None
    return value


def state_budget(
    environ: Mapping[str, str], passNumber: int
) -> Union[Pass[int], Failure]:
    """Return the byte budget the pass under way declares for the state it sends.

    Each pass names its own variable and falls back to this module's default for that
    pass, so the second budget is never taken from the first: the default of the second
    is strictly larger, and an explicit value that does not grow is refused later.
    """
    if passNumber not in (1, 2):
        return Failure("DECISION_INVALID", "the pass must be 1 or 2, got " + repr(passNumber))
    variable = STATE_BYTES_VARIABLE if passNumber == 1 else STATE_BYTES_SECOND_VARIABLE
    fallback = DEFAULT_STATE_BYTES if passNumber == 1 else DEFAULT_STATE_BYTES_SECOND
    budget = _parse_positive_integer(environ.get(variable))
    if budget is None:
        if environ.get(variable) is not None:
            return Failure("DECISION_INVALID", variable + " must be a positive number of bytes")
        budget = fallback
    return Pass(budget)


@dataclass(frozen=True)
class DiffFile:
    """One file of the diff, which a projection carries whole or leaves out."""

    path: str
    patch: str


@dataclass(frozen=True)
class ProjectionInput:
    """What one projection is handed: the metadata, the questions and the diff."""

    metadata: Mapping[str, Any]
    questions: Mapping[str, DecisionQuestion]
    diff: Tuple[DiffFile, ...]


@dataclass(frozen=True)
class ProjectionRecord:
    """What one projection spent, as a receipt records it."""

    sha256: str
    truncated: bool
    originalDiffBytes: int
    includedDiffBytes: int
    includedFiles: Tuple[str, ...]
    omittedFiles: Tuple[str, ...]

    def as_document(self) -> Mapping[str, Any]:
        """Return the record as the document a receipt carries."""
        return {
            "sha256": self.sha256,
            "truncated": self.truncated,
            "originalDiffBytes": self.originalDiffBytes,
            "includedDiffBytes": self.includedDiffBytes,
            "includedFiles": list(self.includedFiles),
            "omittedFiles": list(self.omittedFiles),
        }


@dataclass(frozen=True)
class Projection:
    """The state the seat reads, next to the record of what it left out and the questions asked."""

    state: str
    record: ProjectionRecord
    questions: Mapping[str, Any]


def _questions_document(questions: Mapping[str, DecisionQuestion]) -> Mapping[str, Any]:
    """Return the questions as the request and the projection both spell them."""
    return {
        question_id: {
            "type": "choice",
            "instructions": question.instructions,
            "criteria": dict(question.criteria),
        }
        for question_id, question in questions.items()
    }


def _diff_bytes(files: Tuple[DiffFile, ...]) -> int:
    """Return the size of a set of diff files in bytes."""
    return sum(byte_size(item.patch) for item in files)


def _state_text(
    metadata: Mapping[str, Any],
    ordered: Tuple[DiffFile, ...],
    included: Tuple[DiffFile, ...],
) -> str:
    """Return the canonical text of one state, carrying the files it includes whole."""
    included_paths = {item.path for item in included}
    omitted = tuple(item.path for item in ordered if item.path not in included_paths)
    return canonical_json(
        {
            "metadata": dict(metadata),
            "diff": {
                "files": [{"path": item.path, "patch": item.patch} for item in included],
                "omittedFiles": list(omitted),
                "truncated": bool(omitted),
                "originalDiffBytes": _diff_bytes(ordered),
                "includedDiffBytes": _diff_bytes(included),
            },
        }
    )


def _too_large(cause: str, budget_bytes: int) -> Failure:
    """Return the refusal of a state the budget cannot hold, with what the caller does about it."""
    return Failure(
        "EVIDENCE_TOO_LARGE",
        cause
        + ", the budget is "
        + str(budget_bytes)
        + " bytes: reduce the evidence and repeat the same pass",
    )


def project_state(
    input: ProjectionInput, budget_bytes: int
) -> Union[Pass[Projection], Failure]:
    """Return the state one pass sends, or the rejection that refuses it.

    The files arrive in path order and each one enters whole or not at all, so
    the same diff and the same budget always spend the same bytes and no file is
    ever cut inside a UTF-8 sequence. A state the budget cannot hold is a refusal
    of the caller: the evidence is reduced and the same pass is asked again.
    """
    resolved = _read_questions(input.questions)
    if isinstance(resolved, Failure):
        return resolved
    ordered = tuple(sorted(input.diff, key=lambda item: item.path))
    fixed = _state_text(input.metadata, ordered, ())
    if byte_size(fixed) > budget_bytes:
        return _too_large(
            "the fixed metadata alone is " + str(byte_size(fixed)) + " bytes", budget_bytes
        )
    questions_size = byte_size(canonical_json(_questions_document(resolved)))
    if questions_size > budget_bytes:
        return _too_large("the questions alone are " + str(questions_size) + " bytes", budget_bytes)
    included: Tuple[DiffFile, ...] = ()
    for item in ordered:
        candidate = included + (item,)
        text = _state_text(input.metadata, ordered, candidate)
        if byte_size(text) > budget_bytes:
            continue
        included = candidate
    state = _state_text(input.metadata, ordered, included)
    included_paths = tuple(item.path for item in included)
    omitted_paths = tuple(item.path for item in ordered if item not in included)
    return Pass(
        Projection(
            state,
            ProjectionRecord(
                sha256=sha256_hex(state),
                truncated=bool(omitted_paths),
                originalDiffBytes=_diff_bytes(ordered),
                includedDiffBytes=_diff_bytes(included),
                includedFiles=included_paths,
                omittedFiles=omitted_paths,
            ),
            _questions_document(resolved),
        )
    )


def _is_count(value: Any) -> bool:
    """Return whether a value is a byte count: an integer that is not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def record_of_state(state: str) -> ProjectionRecord:
    """Return the record the state text itself carries, for a decision taken over that text.

    The state a projection composes names its own hash, whether its diff was cut
    and what the cut spent, so a decision made over a state is audited against
    the same numbers a receipt records.
    """
    try:
        parsed: Any = json.loads(state)
    except ValueError:
        parsed = None
    diff = parsed.get("diff") if isinstance(parsed, Mapping) else None
    if not isinstance(diff, Mapping):
        return ProjectionRecord(sha256_hex(state), False, 0, 0, (), ())

    def spent(key: str) -> int:
        value = diff.get(key)
        return value if _is_count(value) else 0

    files = diff.get("files")
    included = tuple(
        item["path"]
        for item in (files if isinstance(files, list) else ())
        if isinstance(item, Mapping) and isinstance(item.get("path"), str)
    )
    omitted = diff.get("omittedFiles")
    return ProjectionRecord(
        sha256_hex(state),
        diff.get("truncated") is True,
        spent("originalDiffBytes"),
        spent("includedDiffBytes"),
        included,
        tuple(name for name in (omitted if isinstance(omitted, list) else ()) if isinstance(name, str)),
    )


@dataclass(frozen=True)
class DecisionRequest:
    """One request: the body, its canonical text and the hash of that text."""

    source: str
    model: Optional[str]
    passNumber: int
    state: str
    questions: Mapping[str, DecisionQuestion]
    body: Mapping[str, Any]
    text: str
    sha256: str


def build_request(
    source: str,
    model: Optional[str],
    state: str,
    questions: Mapping[str, DecisionQuestion],
    passNumber: int = 1,
) -> Union[Pass[DecisionRequest], Failure]:
    """Return the request the seat receives, or the rejection of a malformed one.

    The state arrives as the canonical JSON text a projection produced, and the
    value it spells is what travels: the request carries it, without inventing a
    shape for it. The body is serialized once and canonically, so its hash is
    stable across runs and machines.
    """
    details: List[str] = []
    if source not in SOURCES:
        details.append("source must be one of " + ", ".join(SOURCES) + ", got " + repr(source))
    if source == SOURCE_RESPONSE_FILE and model is not None:
        details.append("a saved response declares no model, got " + repr(model))
    if source == SOURCE_ENDPOINT and not model:
        details.append("the endpoint needs a model")
    if passNumber not in (1, 2):
        details.append("passNumber must be 1 or 2, got " + repr(passNumber))
    parsed_state: Any = None
    try:
        parsed_state = json.loads(state)
    except ValueError:
        details.append("the state is not valid JSON")
    resolved = _read_questions(questions)
    if isinstance(resolved, Failure):
        details.append(resolved.detail)
    if details:
        return Failure("DECISION_INVALID", "; ".join(details))
    body = {
        "model": model,
        "state": parsed_state,
        "questions": _questions_document(resolved),
    }
    text = canonical_json(body)
    return Pass(DecisionRequest(source, model, passNumber, state, resolved, body, text, sha256_hex(text)))


class DecisionTransport(Protocol):
    """The injected response boundary: an endpoint, or a saved response file."""

    source: str

    def fetch(self, request: DecisionRequest) -> Union[Pass[str], Failure]:
        """Return the raw response text, or the rejection when the seat is unavailable."""


class ResponseFileTransport:
    """A saved response: no base URL, no key, no model and no connection.

    One file represents exactly one request, however many questions it carries,
    so a run that answers from a file never reaches the network.
    """

    source = SOURCE_RESPONSE_FILE

    def __init__(self, path: str) -> None:
        self.path = path

    def fetch(self, request: DecisionRequest) -> Union[Pass[str], Failure]:
        """Return the saved response text, or the rejection when it cannot be read."""
        try:
            return Pass(Path(self.path).read_text(encoding="utf-8"))
        except OSError as error:
            return Failure("MODEL_UNAVAILABLE", "cannot read the saved response: " + str(error))


class EndpointTransport:
    """The production boundary: one POST, bearer auth, never through a shell."""

    source = SOURCE_ENDPOINT

    def __init__(self, base_url: str, api_key: str, timeout_seconds: float) -> None:
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds
        self._api_key = api_key

    def fetch(self, request: DecisionRequest) -> Union[Pass[str], Failure]:
        """Return the response text, or the rejection when the seat is unavailable.

        The key travels in the request header and nowhere else: it is never
        recorded in a receipt, and a transport failure names the status or the
        reason without it.
        """
        http_request = urllib.request.Request(
            self.base_url.rstrip("/") + ENDPOINT_PATH,
            data=request.text.encode("utf-8"),
            method="POST",
            headers={
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json; charset=utf-8",
            },
        )
        try:
            with urllib.request.urlopen(
                http_request, timeout=self.timeout_seconds
            ) as response:
                return Pass(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return Failure(
                "MODEL_UNAVAILABLE", "the decision seat answered HTTP " + str(error.code)
            )
        except (urllib.error.URLError, OSError) as error:
            return Failure("MODEL_UNAVAILABLE", "cannot reach the decision seat: " + str(error))


def _read_probabilities(
    value: Any, question_id: str, details: List[str]
) -> Optional[Mapping[str, float]]:
    """Return the two votes of one answer, or None when they are not readable.

    A vote the response leaves out reads as zero, and the two votes are not
    required to sum to one: calibration is not this module's business. A key that
    is not one of the votes is ignored, and a value that is a boolean, a text, an
    infinity or a NaN, or that sits outside [0, 1], is not read as a near enough
    number. An answer that scores neither of the two votes is refused, and the
    refusal names both.
    """
    if not isinstance(value, Mapping):
        details.append("the answer for " + question_id + " has no probabilities object")
        return None
    if not any(label in value for label in VOTE_LABELS):
        details.append("the answer for " + question_id + " scores neither allow nor deny")
        return None
    resolved: Dict[str, float] = {}
    for label in VOTE_LABELS:
        raw = value.get(label, 0)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            details.append(
                "the probability for " + label + " in " + question_id + " is not a number"
            )
            continue
        probability = float(raw)
        if not math.isfinite(probability):
            details.append(
                "the probability for "
                + label
                + " in "
                + question_id
                + " is not a finite number"
            )
            continue
        if probability < 0.0 or probability > 1.0:
            details.append(
                "the probability for "
                + label
                + " in "
                + question_id
                + " is outside [0, 1]"
            )
            continue
        resolved[label] = probability
    if len(resolved) != len(VOTE_LABELS):
        return None
    return resolved


@dataclass(frozen=True)
class DecisionAnswer:
    """One answer as it came back: the probabilities code reads, next to the choice.

    The choice, confidence and joint fields are kept as they arrived and are
    never read by the vote: they are the seat's own opinion, not its evidence.
    """

    probabilities: Mapping[str, float]
    returnedChoice: Optional[str]
    confidence: Any
    joint: Any


@dataclass(frozen=True)
class DecisionResponse:
    """A response read closed: exactly one answer per question asked."""

    answers: Mapping[str, DecisionAnswer]
    usage: Any
    cost: Any
    energy: Any


def read_response(
    response_text: str, question_ids: Tuple[str, ...]
) -> Union[Pass[DecisionResponse], Failure]:
    """Return the answers one response carries, or the rejection that refuses it.

    The response is read closed: an answers object with one answer object per
    question asked, and probabilities that are finite numbers inside [0, 1]. An
    answer for an id that was not asked is not read, and a question without an
    answer refuses the whole response instead of deciding on the rest.
    """
    try:
        data = json.loads(response_text)
    except ValueError:
        return Failure("MODEL_OUTPUT_INVALID", "the response is not valid JSON")
    if not isinstance(data, Mapping):
        return Failure("MODEL_OUTPUT_INVALID", "the response is not a JSON object")
    answers = data.get("answers")
    if not isinstance(answers, Mapping):
        return Failure("MODEL_OUTPUT_INVALID", "the response carries no answers object")
    details: List[str] = []
    resolved: Dict[str, DecisionAnswer] = {}
    for question_id in question_ids:
        answer = answers.get(question_id)
        if not isinstance(answer, Mapping):
            details.append("the response carries no answer object for " + question_id)
            continue
        probabilities = _read_probabilities(answer.get("probabilities"), question_id, details)
        if probabilities is None:
            continue
        choice = answer.get("choice")
        resolved[question_id] = DecisionAnswer(
            probabilities,
            choice if isinstance(choice, str) else None,
            answer.get("confidence"),
            answer.get("joint"),
        )
    if details:
        return Failure("MODEL_OUTPUT_INVALID", "; ".join(details))
    return Pass(
        DecisionResponse(resolved, data.get("usage"), data.get("cost"), data.get("energy"))
    )


@dataclass(frozen=True)
class Vote:
    """One pass's vote on one question: the label it cast and the probability it carries."""

    label: str
    probability: float

    def as_document(self) -> Mapping[str, Any]:
        """Return the vote as the document a receipt carries."""
        return {"label": self.label, "probability": self.probability}


def vote_for(probabilities: Mapping[str, float], threshold: float) -> Vote:
    """Return the vote one answer casts: the higher of its two probabilities, or a tie.

    An exact tie between the two is `tie`, and it carries the probability both of
    them reached. A maximum under the threshold is the vote of that pass all the
    same: the threshold is read with every vote of the question in hand, never
    here, and the order the seat returns its votes in decides nothing.
    """
    allow = probabilities["allow"]
    deny = probabilities["deny"]
    if allow == deny:
        return Vote("tie", allow)
    return Vote("allow", allow) if allow > deny else Vote("deny", deny)


def aggregate(votes: Sequence[Vote], threshold: float) -> str:
    """Return what the votes of one question settle: allow, deny, escalate or pending.

    A vote whose probability equals the threshold decides, so one pass that reaches
    it settles the question alone, and two allows settle it together even under the
    threshold. Two denies under the threshold, a split and any tie go to the
    coordinator, and a lone vote under the threshold leaves the question pending
    until the other pass has voted. The order the votes arrive in decides nothing.
    """
    labels = [vote.label for vote in votes]
    reaching = {
        vote.label
        for vote in votes
        if vote.label in VOTE_LABELS and vote.probability >= threshold
    }
    if "allow" in reaching or labels.count("allow") >= 2:
        return "allow"
    if "deny" in reaching:
        return "deny"
    if "tie" in labels or labels.count("deny") >= 2:
        return "escalate"
    if "allow" in labels and "deny" in labels:
        return "escalate"
    return "pending"


@dataclass(frozen=True)
class DecisionEvidence:
    """What one decision leaves behind.

    The votes are the only field code derived; the probabilities they were cast
    from, the choices the seat named, and the confidence, joint, usage, cost
    and energy blocks it returned are recorded exactly as they arrived, so a
    receipt can be audited later without asking the seat again. The projection
    the seat read travels with them, with the hash of what it sent and with the
    diff it cut.
    """

    source: str
    model: Optional[str]
    passNumber: int
    requestSha256: str
    responseSha256: str
    threshold: float
    thresholdKind: str
    votes: Mapping[str, Vote]
    probabilities: Mapping[str, Mapping[str, float]]
    returnedChoices: Mapping[str, Optional[str]]
    confidence: Mapping[str, Any]
    joint: Mapping[str, Any]
    usage: Any
    cost: Any
    energy: Any
    projection: ProjectionRecord

    def as_document(self) -> Mapping[str, Any]:
        """Return the evidence as the document a receipt carries.

        The receipt names the pass as `pass`, which is a keyword in this
        language, so the document is where that key exists. The order of the
        keys is the order the receipt schema lists.
        """
        return {
            "source": self.source,
            "model": self.model,
            "pass": self.passNumber,
            "requestSha256": self.requestSha256,
            "responseSha256": self.responseSha256,
            "probabilities": {
                question_id: dict(values)
                for question_id, values in self.probabilities.items()
            },
            "returnedChoices": dict(self.returnedChoices),
            "threshold": self.threshold,
            "thresholdKind": self.thresholdKind,
            "votes": {
                question_id: vote.as_document()
                for question_id, vote in self.votes.items()
            },
            "confidence": dict(self.confidence),
            "joint": dict(self.joint),
            "usage": self.usage,
            "cost": self.cost,
            "energy": self.energy,
            "projection": self.projection.as_document(),
        }


def decide(
    request: DecisionRequest, threshold: Threshold, transport: DecisionTransport
) -> Union[Pass[DecisionEvidence], Failure]:
    """Return the evidence of one decision, or the rejection that refuses it."""
    checked = _read_threshold(threshold.kind, threshold.value)
    if isinstance(checked, Failure):
        return checked
    value = checked.value.value
    fetched = transport.fetch(request)
    if isinstance(fetched, Failure):
        return fetched
    response_text = fetched.value
    ceiling = enforce_evidence_ceiling(response_text, JUDGE_OUTPUT_MAX_BYTES)
    if isinstance(ceiling, Failure):
        return Failure("MODEL_OUTPUT_INVALID", "the response: " + ceiling.detail)
    response = read_response(response_text, tuple(request.questions))
    if isinstance(response, Failure):
        return response
    answers = response.value.answers
    probabilities: Dict[str, Mapping[str, float]] = {}
    votes: Dict[str, Vote] = {}
    returned_choices: Dict[str, Optional[str]] = {}
    confidence: Dict[str, Any] = {}
    joint: Dict[str, Any] = {}
    for question_id in request.questions:
        answer = answers[question_id]
        probabilities[question_id] = answer.probabilities
        votes[question_id] = vote_for(answer.probabilities, value)
        returned_choices[question_id] = answer.returnedChoice
        confidence[question_id] = answer.confidence
        joint[question_id] = answer.joint
    return Pass(
        DecisionEvidence(
            source=request.source,
            model=request.model,
            passNumber=request.passNumber,
            requestSha256=request.sha256,
            responseSha256=sha256_hex(response_text),
            threshold=value,
            thresholdKind=checked.value.kind,
            votes=votes,
            probabilities=probabilities,
            returnedChoices=returned_choices,
            confidence=confidence,
            joint=joint,
            usage=response.value.usage,
            cost=response.value.cost,
            energy=response.value.energy,
            projection=record_of_state(request.state),
        )
    )


@dataclass(frozen=True)
class DecisionOutcome:
    """One pass decided: the request it built, the state it projected, its evidence."""

    request: DecisionRequest
    projection: Projection
    evidence: DecisionEvidence


def decide_projected(
    config: DecisionConfig,
    kind: str,
    passNumber: int,
    environ: Mapping[str, str],
    input: ProjectionInput,
    transport: DecisionTransport,
) -> Union[Pass[DecisionOutcome], Failure]:
    """Return one pass decided, or the rejection that stops it before any call.

    The family of the question and the budget come before the transport, so a family the
    run did not freeze and a state the budget cannot hold never cost a call.
    """
    threshold = threshold_for(config, kind)
    if isinstance(threshold, Failure):
        return threshold
    budget = state_budget(environ, passNumber)
    if isinstance(budget, Failure):
        return budget
    projected = project_state(input, budget.value)
    if isinstance(projected, Failure):
        return projected
    built = build_request(
        config.source,
        config.model,
        projected.value.state,
        input.questions,
        passNumber,
    )
    if isinstance(built, Failure):
        return built
    decided = decide(built.value, threshold.value, transport)
    if isinstance(decided, Failure):
        return decided
    return Pass(DecisionOutcome(built.value, projected.value, decided.value))
