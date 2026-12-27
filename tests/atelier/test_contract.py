"""Cases for the closed key set of every artifact the coordinator writes."""

import json
import re

from atelier.helpers import script
from support.paths import ROOT

COMMANDS = ROOT / "skills" / "coding" / "pablo-atelier" / "references" / "commands.md"
SECTION = "## The artifacts the coordinator writes"
HEADING = re.compile(r"^### `([^`]+)`$")
FENCE = "```json"
CLOSING = "```"
EXTRA_KEY = "syntheticExtraKey"


def text_of(path):
    """The text of the document at `path`."""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def table():
    """The closed key table the machine owns, or nothing when the machine publishes none."""
    return dict(getattr(script("atelier_machine"), "COORDINATOR_ARTIFACTS", None) or {})


def section_lines(text):
    """The lines of the contract section of the document, or none without that section."""
    lines = text.split("\n")
    if SECTION not in lines:
        return []
    body = []
    for line in lines[lines.index(SECTION) + 1:]:
        if line.startswith("## "):
            break
        body.append(line)
    return body


def block_keys(payload):
    """The closed key list one documented block names, or None when it names none."""
    try:
        parsed = json.loads(payload)
    except ValueError:
        return None
    if isinstance(parsed, dict):
        return tuple(parsed.keys())
    if isinstance(parsed, list):
        return ()
    return None


def blocks(text):
    """One (artifact, keys) row per fenced JSON block of the contract section, in document order."""
    rows = []
    artifact = None
    inside = False
    collected = []
    for line in section_lines(text):
        heading = HEADING.match(line.strip())
        if not inside and heading:
            artifact = heading.group(1)
            continue
        if not inside and line.strip() == FENCE:
            inside = True
            collected = []
            continue
        if inside and line.strip() == CLOSING:
            inside = False
            rows.append((artifact, block_keys("\n".join(collected))))
            continue
        if inside:
            collected.append(line)
    return rows


def contract_problems(text, artifacts):
    """One line per way the contract section and the artifact table disagree."""
    rows = blocks(text)
    problems = []
    if not artifacts:
        problems.append("the machine publishes no COORDINATOR_ARTIFACTS table")
    if not rows:
        problems.append("the contract section " + repr(SECTION) + " documents no artifact")
    documented = {}
    for artifact, keys in rows:
        if artifact in documented:
            problems.append("the artifact " + str(artifact) + " is documented twice")
            continue
        documented[artifact] = keys
    for artifact in sorted(set(artifacts) - set(documented)):
        problems.append("the artifact " + artifact + " of COORDINATOR_ARTIFACTS is not documented")
    for artifact in sorted(set(documented) - set(artifacts)):
        problems.append(
            "the artifact "
            + str(artifact)
            + " is documented and COORDINATOR_ARTIFACTS does not carry it"
        )
    for artifact in sorted(set(documented) & set(artifacts)):
        problems += key_problems(artifact, documented[artifact], artifacts[artifact])
    return problems


def key_problems(artifact, documented, expected):
    """One line per key the doc and the code disagree on, naming the artifact and the key."""
    if documented is None:
        return ["the artifact " + artifact + " documents a block that names no key list"]
    expected = tuple(expected)
    problems = []
    for key in documented:
        if key not in expected:
            problems.append(
                "the artifact " + artifact + " documents the key " + key + " the code refuses"
            )
    for key in expected:
        if key not in documented:
            problems.append("the artifact " + artifact + " does not document the key " + key)
    if not problems and tuple(documented) != expected:
        problems.append("the artifact " + artifact + " names its keys in another order")
    return problems


def block_span(lines, artifact):
    """The opening and closing fence line numbers of the block of `artifact`."""
    heading = lines.index("### `" + artifact + "`")
    open_at = next(
        index for index in range(heading + 1, len(lines)) if lines[index].strip() == FENCE
    )
    close_at = next(
        index for index in range(open_at + 1, len(lines)) if lines[index].strip() == CLOSING
    )
    return open_at, close_at


def with_payload(text, artifact, payload):
    """The text with the JSON block of `artifact` replaced by `payload`."""
    lines = text.split("\n")
    open_at, close_at = block_span(lines, artifact)
    return "\n".join(lines[:open_at + 1] + payload.split("\n") + lines[close_at:])


def parse_block(text, artifact):
    """The block of `artifact`, parsed."""
    lines = text.split("\n")
    open_at, close_at = block_span(lines, artifact)
    return json.loads("\n".join(lines[open_at + 1:close_at]))


def reordered_payload(text, artifact):
    """The payload of the block of `artifact` with its first two keys in the other order."""
    parsed = parse_block(text, artifact)
    keys = list(parsed.keys())
    swapped = [keys[1], keys[0]] + keys[2:]
    return json.dumps({key: parsed[key] for key in swapped}, ensure_ascii=False)


def extra_key_payload(text, artifact, key):
    """The payload of the block of `artifact` with one more key than the code accepts."""
    parsed = parse_block(text, artifact)
    parsed[key] = 1
    return json.dumps(parsed, ensure_ascii=False)


def duplicated(text, artifact):
    """The text with the heading and block of `artifact` documented a second time."""
    lines = text.split("\n")
    start = lines.index("### `" + artifact + "`")
    end = start + 1
    while end < len(lines) and not lines[end].startswith("### ") and not lines[end].startswith("## "):
        end += 1
    return text.rstrip("\n") + "\n\n" + "\n".join(lines[start:end]).strip("\n") + "\n"


def without_block(text, artifact):
    """The text with the heading and block of `artifact` removed."""
    lines = text.split("\n")
    start = lines.index("### `" + artifact + "`")
    end = start + 1
    while end < len(lines) and not lines[end].startswith("### ") and not lines[end].startswith("## "):
        end += 1
    return "\n".join(lines[:start] + lines[end:])


def test_the_documented_artifact_blocks_name_every_closed_key_of_the_code():
    """atelier contract T1: the documented schema blocks equal COORDINATOR_ARTIFACTS"""
    text = text_of(COMMANDS)
    artifacts = table()
    problems = contract_problems(text, artifacts)
    assert not problems, "\n".join("T1: " + problem for problem in problems)

    ordered = "manifest.approvedPlan"
    reordered = with_payload(text, ordered, reordered_payload(text, ordered))
    mutants = (
        (
            "an artifact documented twice",
            contract_problems(duplicated(text, "manifest"), artifacts),
            "documented twice",
        ),
        (
            "an artifact missing",
            contract_problems(without_block(text, "refactor.candidate"), artifacts),
            "not documented",
        ),
        (
            "two documented keys in another order",
            contract_problems(reordered, artifacts),
            ordered,
        ),
    )
    for label, found, needle in mutants:
        assert found, "T1: the check stays green with " + label
        assert any(needle in problem for problem in found), (
            "T1: the check stays green with " + label + ": " + repr(found)
        )


def test_a_documented_key_the_code_refuses_fails_the_contract_test():
    """atelier contract T2: a documented artifact that the code refuses fails the contract test"""
    text = text_of(COMMANDS)
    artifact = "manifest.approvedPlan"
    mutated = with_payload(text, artifact, extra_key_payload(text, artifact, EXTRA_KEY))
    assert mutated != text, "T2: the mutant changes nothing"
    problems = contract_problems(mutated, table())
    named = [
        problem
        for problem in problems
        if artifact in problem and EXTRA_KEY in problem
    ]
    assert named, "T2: the check does not name the artifact and the key: " + repr(problems)
