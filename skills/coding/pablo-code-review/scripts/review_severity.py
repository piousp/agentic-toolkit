"""Label policy of the severity a decision model rates: the questions' wording, the floors and the rule that turns probabilities into a decision."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from enum import Enum

from report_parsers import SCALE, Location, Record
from review_model import SOURCE_RANK, display
from review_render import SURROGATE, excerpt

REQUEST_SCHEMA = "pablo-code-review/severity-request/v1"
ANSWERS_SCHEMA = "pablo-code-review/severity/v1"
CHANGE_FLOOR = 0.5
BLOCK_FLOOR = 0.7
STATE_BYTES = 16384
FIELD_BYTES = 1500
DIFF_BYTES = 2000
CONTEXT_LINES = 3
STATE_LABELS = {
    "Evidence": "evidence",
    "Trigger": "trigger",
    "Impact": "impact",
    "Failure scenario": "failure_scenario",
    "Mutation": "mutation",
    "Fix": "fix",
}
CRITERIA = {
    "BLOCK": (
        "the change exposes a secret or stops the build, the tests, a deploy or the service, or every input on a path "
        "real use takes loses, corrupts or exposes data."
    ),
    "HIGH": (
        "every input on a path real use takes (the default path, or an error, retry or fallback path) gets a wrong "
        "result, with no data lost or exposed and nothing stopped."
    ),
    "MEDIUM": (
        "a wrong result only for particular values, states or timings the finding names (an edge or missing value, a "
        "race, a rare setting), or a structure the finding shows will produce one."
    ),
    "LOW": (
        "the finding names no wrong result: a name, value, message or test detail is unclear or unchecked, or the code "
        "is only harder to read or change."
    ),
    "NIT": "only comments, documentation, formatting or unused code change, even when a comment or document is wrong.",
}
INSTRUCTIONS = (
    "Severity of finding {id}. state.findings.{id} is one finding a code reviewer reported on a diff: where it is, "
    "what it claims, and whichever of these it carries: the facts it rests on, what triggers it, its consequence, "
    "the failure scenario, the mutation no test catches, the proposed fix and the diff lines it cites. Rate only what "
    "it states: a condition or consequence it does not state does not count, and whether anyone intended the change "
    "does not matter. First decide whether the finding names a particular value, state or timing as the condition for "
    "the wrong result: if it does, the finding is MEDIUM at most; if it states a wrong result with no such condition, "
    "take the wrong result to hit every input on its path (HIGH, or BLOCK when data is lost, corrupted or exposed or "
    "something stops). A path real use takes is the default path, or an error, retry or fallback path that ordinary "
    "traffic reaches. A finding about a missing or weak test takes the level of what its mutation would let go wrong "
    "unnoticed: HIGH for every input on such a path, MEDIUM for particular values, states or timings, LOW when no "
    "caller would see a difference; it is never BLOCK. A finding about structure (duplication, shared or mutable "
    "state, a hard-coded value, mixed responsibilities) is MEDIUM when it names the wrong result the structure will "
    "produce, LOW otherwise. A finding about a name is LOW. Examples: BLOCK, every save drops a field; HIGH, the "
    "usual request gets the wrong total, or every failed call skips its retry; MEDIUM, a wrong total only for an "
    "empty list; LOW, an argument nobody checks, with no wrong result named; NIT, an outdated comment. Choose the one "
    "severity whose definition fits finding {id}; when two fit, choose the lower. Judge finding {id} alone; the other "
    "findings of the state are context."
)
STATE_KEYS = ("location", "summary", "evidence", "trigger", "impact", "failure_scenario", "mutation", "fix", "diff")
ELLIPSIS = "\u2026"
FLOORS_PROBLEM = "--change-floor and --block-floor need 0 < change <= block <= 1"
ANSWERS_KEYS = ("schema", "request", "status", "model", "responses")
RESPONSE_KEYS = ("request", "stopReason", "errorMessage", "answers", "usage")
RESPONSE_SHAPE = (
    '{"request": <number>, "stopReason": <string>, "errorMessage": <string or null>, "answers": <object>, "usage": <object or null>}'
)


class Outcome(Enum):
    CONFIRMED = "confirmed"
    CHANGED = "changed"
    TIE = "tie"
    BELOW_FLOOR = "below_floor"
    FAILED = "failed"


@dataclass(frozen=True)
class Floors:
    change: float
    block: float


@dataclass(frozen=True)
class Decision:
    key: str
    question: str
    agent: str
    decided: str
    outcome: Outcome
    label: str | None
    floor: float | None
    probabilities: dict | None
    error: str | None


def floors_problems(floors: Floors) -> list[str]:
    """The problem lines of floors that break 0 < change <= block <= 1; empty when they hold."""
    numbers = (floors.change, floors.block)
    if all(is_number(value) for value in numbers) and 0 < floors.change <= floors.block <= 1:
        return []
    return [FLOORS_PROBLEM]


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def failed(key: str, question: str, agent: str, error: str) -> Decision:
    """The decision of a finding the model did not rate: the agent's severity stands and the error says why."""
    return Decision(key, question, agent, agent, Outcome.FAILED, None, None, None, error)


def distribution_problem(probabilities: object) -> str | None:
    """The first reason the probabilities cannot be read, or None."""
    if not isinstance(probabilities, dict):
        return "probabilities is not an object"
    for label, value in probabilities.items():
        if label not in SCALE:
            return f"unknown label {label}"
        if not is_number(value):
            return f"{label} is not a number"
        if not 0 <= value <= 1:
            return f"{label} is outside 0 to 1"
    return None


def decide(key: str, question: str, agent: str, probabilities: object, floors: Floors) -> Decision:
    """Turn one distribution into a decision: the top label, held to its floor, else the agent's severity stands."""
    problem = distribution_problem(probabilities)
    if problem:
        return failed(key, question, agent, problem)
    read = {label: probabilities.get(label, 0) for label in SCALE}
    top = max(read.values())
    leaders = [label for label in SCALE if read[label] == top]
    if len(leaders) > 1:
        return Decision(key, question, agent, agent, Outcome.TIE, None, None, dict(probabilities), None)
    label = leaders[0]
    floor = floors.block if label == "BLOCK" != agent else floors.change
    if top < floor:
        return Decision(key, question, agent, agent, Outcome.BELOW_FLOOR, None, floor, dict(probabilities), None)
    outcome = Outcome.CONFIRMED if label == agent else Outcome.CHANGED
    return Decision(key, question, agent, label, outcome, label, floor, dict(probabilities), None)


def rated(record: Record) -> bool:
    """True when the decision model is asked about the record: a severity from BLOCK to NIT, from one of the three reviewers."""
    return record.severity in SCALE and record.source in SOURCE_RANK


def clipped(text: str, cap: int) -> tuple[str, bool]:
    """The text within `cap` UTF-8 bytes: cut at a character boundary, the closing ellipsis counted inside the cap."""
    if len(text.encode("utf-8")) <= cap:
        return text, False
    room = cap - len(ELLIPSIS.encode("utf-8"))
    return text.encode("utf-8")[:room].decode("utf-8", "ignore") + ELLIPSIS, True


def cited_diff(record: Record, diff: str) -> str:
    """The diff lines of the record's first location, widened by CONTEXT_LINES each side; empty when it cites none."""
    where = record.locations[0] if record.locations else None
    if where is None or where.start is None:
        return ""
    last = where.end if where.end is not None else where.start
    wide = Location(where.path, max(1, where.start - CONTEXT_LINES), last + CONTEXT_LINES)
    return "\n".join(excerpt(diff, wide))


def projection(record: Record, diff: str, labels: dict[str, str] = STATE_LABELS) -> tuple[dict[str, str], tuple[str, ...]]:
    """The state of one finding the model sees, keys in STATE_KEYS order, and the keys whose value was cut to its cap."""
    values: dict[str, str] = {}
    if record.locations:
        values["location"] = display(record.locations[0])
    values["summary"] = record.title
    for label, key in labels.items():
        found = [text for name, text in record.fields if name == label and text.strip()]
        if found:
            values[key] = "\n".join(([values[key]] if key in values else []) + found)
    values["diff"] = cited_diff(record, diff)
    state: dict[str, str] = {}
    cut: list[str] = []
    for key in STATE_KEYS:
        if not values.get(key, "").strip():
            continue
        text, was_cut = clipped(SURROGATE.sub("\ufffd", values[key]), DIFF_BYTES if key == "diff" else FIELD_BYTES)
        state[key] = text
        if was_cut:
            cut.append(key)
    return state, tuple(cut)


def question(question_id: str, order: tuple[str, ...] = SCALE) -> dict:
    """The choice question of one finding: the instructions naming it and the criteria in `order`."""
    return {
        "type": "choice",
        "instructions": INSTRUCTIONS.replace("{id}", question_id),
        "criteria": {name: CRITERIA[name] for name in order},
    }


def state_size(findings: dict[str, dict]) -> int:
    return len(json.dumps({"findings": findings}, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def digest_of(body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_request(
    rounds: list[tuple[tuple[Record, ...], str]],
    floors: Floors,
    source: str,
    state_bytes: int = STATE_BYTES,
    labels: dict[str, str] = STATE_LABELS,
    order: tuple[str, ...] = SCALE,
) -> dict:
    """The request of the rounds, each a (records, diff text) pair: questions f1..fn in records order, packed per round under `state_bytes`."""
    asked: list[dict] = []
    packs: list[list[tuple[str, dict]]] = []
    count = 0
    for records, diff in rounds:
        current: list[tuple[str, dict]] = []
        for record in records:
            if not rated(record):
                continue
            count += 1
            state, cut = projection(record, diff, labels)
            one = (f"f{count}", state)
            if current and state_size(dict(current + [one])) > state_bytes:
                packs.append(current)
                current = []
            current.append(one)
            asked.append({"question": one[0], "key": record.key, "request": len(packs) + 1, "cut": list(cut)})
        if current:
            packs.append(current)
    body = {
        "schema": REQUEST_SCHEMA,
        "source": source,
        "floors": {"change": floors.change, "block": floors.block},
        "budget": {"state_bytes": state_bytes, "field_bytes": FIELD_BYTES, "diff_bytes": DIFF_BYTES, "context_lines": CONTEXT_LINES},
        "order": list(order),
        "findings": asked,
        "requests": [
            {
                "request": number,
                "context": {
                    "state": {"findings": dict(pack)},
                    "questions": {name: question(name, order) for name, _ in pack},
                },
            }
            for number, pack in enumerate(packs, 1)
        ],
    }
    return {"schema": body["schema"], "id": digest_of({key: body[key] for key in body if key != "id"}), **{k: v for k, v in body.items() if k != "schema"}}


def request_text(request: dict) -> str:
    """The request file's text: keys in the order they were built, indent 2, no ASCII escapes."""
    return json.dumps(request, indent=2, ensure_ascii=False) + "\n"

def parse_answers(text: str, label: str) -> tuple[dict | None, list[str]]:
    """Read the answers file: the document and no problems, or None and the problem lines; a repeated key makes the file ambiguous."""
    repeated: list[str] = []

    def pairs(found: list[tuple[str, object]]) -> dict:
        names = [name for name, _ in found]
        repeated.extend(f'{label}: duplicate key "{name}"' for name in sorted(set(names)) if names.count(name) > 1)
        return dict(found)

    try:
        doc = json.loads(text, object_pairs_hook=pairs)
    except json.JSONDecodeError as error:
        return None, [f"{label}: not valid JSON at line {error.lineno} column {error.colno}"]
    if repeated:
        return None, sorted(repeated)
    if not isinstance(doc, dict):
        return None, [f"{label}: must be a JSON object"]
    return doc, []


def well_formed_response(response: object) -> bool:
    return (
        isinstance(response, dict)
        and set(response) == set(RESPONSE_KEYS)
        and is_number(response["request"])
        and isinstance(response["stopReason"], str)
        and (response["errorMessage"] is None or isinstance(response["errorMessage"], str))
        and isinstance(response["answers"], dict)
        and (response["usage"] is None or isinstance(response["usage"], dict))
    )


def well_formed_model(model: object) -> bool:
    return isinstance(model, dict) and set(model) == {"provider", "id"} and all(isinstance(value, str) for value in model.values())


def answers_problems(doc: dict, request: dict, label: str) -> list[str]:
    """The problem lines of an answers document read against its request, sorted; empty when it holds."""
    problems = [f"{label}: unknown key {key}" for key in doc if key not in ANSWERS_KEYS]
    problems += [f"{label}: missing key {key}" for key in ANSWERS_KEYS if key not in doc]
    if "schema" in doc and doc["schema"] != ANSWERS_SCHEMA:
        problems.append(f'{label}: schema must be "{ANSWERS_SCHEMA}"')
    if "request" in doc and doc["request"] != request["id"]:
        problems.append(f"{label}: answers another request; rerun the codemode script")
    status = doc.get("status")
    if "status" in doc and status not in ("rated", "no_classifier"):
        problems.append(f'{label}: status must be "rated" or "no_classifier"')
    responses = doc.get("responses")
    if "responses" in doc and not isinstance(responses, list):
        problems.append(f"{label}: responses must be a list")
    if status == "rated" and "model" in doc and not well_formed_model(doc["model"]):
        problems.append(f'{label}: model must be {{"provider": <string>, "id": <string>}} when status is rated')
    if status == "no_classifier" and "model" in doc and "responses" in doc and (doc["model"] is not None or responses != []):
        problems.append(f"{label}: model must be null and responses empty when status is no_classifier")
    if status == "rated" and isinstance(responses, list):
        problems += response_problems(responses, request, label)
    return sorted(problems)


def response_problems(responses: list, request: dict, label: str) -> list[str]:
    problems = [
        f"{label}: responses[{number}]: must be {RESPONSE_SHAPE}"
        for number, response in enumerate(responses, start=1)
        if not well_formed_response(response)
    ]
    numbers = [response["request"] for response in responses if well_formed_response(response)]
    asked = [one["request"] for one in request["requests"]]
    problems += [f"{label}: request {number} is not in severity.request.json" for number in sorted(set(numbers) - set(asked))]
    problems += [f"{label}: request {number} has no response" for number in asked if number not in numbers]
    problems += [f"{label}: request {number} answered twice" for number in asked if numbers.count(number) > 1]
    return problems


def decisions(request: dict, answers: dict, agents: dict[str, str]) -> tuple[Decision, ...]:
    """One decision per asked finding, in the request's order; a call that did not answer it fails that finding alone."""
    floors = Floors(request["floors"]["change"], request["floors"]["block"])
    response_of = {response["request"]: response for response in answers["responses"]}
    decided: list[Decision] = []
    for asked in request["findings"]:
        key, name = asked["key"], asked["question"]
        agent = agents[key]
        response = response_of.get(asked["request"])
        if response is None:
            decided.append(failed(key, name, agent, f"no response for request {asked['request']}"))
        elif response["stopReason"] != "stop":
            reason = f"stopReason {response['stopReason']}"
            decided.append(failed(key, name, agent, f"{reason}: {response['errorMessage']}" if response["errorMessage"] else reason))
        elif name not in response["answers"]:
            decided.append(failed(key, name, agent, f"no answer for {name}"))
        elif not isinstance(response["answers"][name], dict):
            decided.append(failed(key, name, agent, "answer is not an object"))
        else:
            decided.append(decide(key, name, agent, response["answers"][name].get("probabilities"), floors))
    return tuple(decided)


def apply(records: tuple[Record, ...], decided: tuple[Decision, ...]) -> tuple[Record, ...]:
    """The records with the severity the model decided; only a confirmed or changed decision moves it, the agent's severity stays beside it."""
    taken = {one.key: one.decided for one in decided if one.outcome in (Outcome.CONFIRMED, Outcome.CHANGED)}
    return tuple(
        replace(record, severity=taken[record.key]) if record.key in taken and record.severity in SCALE else record
        for record in records
    )


def ratings_doc(answers: dict, request: dict, decided: tuple[Decision, ...]) -> dict:
    """The `ratings` block of items.json: the model, the floors the request recorded and one decision per finding."""
    return {
        "model": dict(answers["model"]),
        "floors": dict(request["floors"]),
        "decisions": [
            {
                "key": one.key,
                "question": one.question,
                "agent": one.agent,
                "decided": one.decided,
                "outcome": one.outcome.value,
                "label": one.label,
                "floor": one.floor,
                "probabilities": one.probabilities,
                "error": one.error,
            }
            for one in decided
        ],
    }


def summary(decided: tuple[Decision, ...], model: dict) -> str:
    """The one stderr line that says how many findings the model rated and what it did with them."""
    def count(*outcomes: Outcome) -> int:
        return sum(1 for one in decided if one.outcome in outcomes)

    return (
        f"severity rated {len(decided)} findings with {model['provider']}/{model['id']}; changed {count(Outcome.CHANGED)}, "
        f"confirmed {count(Outcome.CONFIRMED)}, abstained {count(Outcome.TIE, Outcome.BELOW_FLOOR)}, failed {count(Outcome.FAILED)}"
    )
