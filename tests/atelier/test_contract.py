"""Cases for the closed key set of every artifact the coordinator writes and the tables the skill publishes."""

import argparse
import glob
import json
import os
import re

from atelier.helpers import script
from support.paths import ROOT

SKILL = ROOT / "skills" / "coding" / "pablo-atelier"
COMMANDS = SKILL / "references" / "commands.md"
SECTION = "## The artifacts the coordinator writes"
HEADING = re.compile(r"^### `([^`]+)`$")
FENCE = "```json"
CLOSING = "```"
EXTRA_KEY = "syntheticExtraKey"
CODE_TOKEN = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
# The live names of the decision environment and the artifact table, kept apart from the refusal codes:
# the bare stem of a family is not a name the documents may spell.
ENVIRONMENT_NAMES = (
    "SYSTEMONE_BASE_URL",
    "SYSTEMONE_API_KEY",
    "SYSTEMONE_MODEL",
    "ATELIER_DECISION_THRESHOLD_PLAN",
    "ATELIER_DECISION_THRESHOLD_COMMIT",
    "ATELIER_DECISION_THRESHOLD_DELETE",
    "ATELIER_DECISION_THRESHOLD_PUSH",
    "ATELIER_DECISION_THRESHOLD_REBASE",
    "ATELIER_DECISION_THRESHOLD_GLOBAL_INSTALL",
    "ATELIER_DECISION_THRESHOLD_OPEN_PR",
    "ATELIER_DECISION_THRESHOLD_REFACTOR",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
BARE_STEMS = ("ATELIER_DECISION", "SYSTEMONE")
ARTIFACT_TABLE_NAME = "COORDINATOR_ARTIFACTS"
INVENTED_TOKEN = "NOT_A_CODE"
COMMANDS_HEADING = "## Commands"
COMMAND_ENTRY = re.compile(r"^`([MG])\s+([a-z][a-z0-9-]*)")
COMMANDS_HEADER = "| Command | Kind | What it does |"
INVENTED_COMMAND = "t4-synthetic-command"
MACHINE_ROWS = 22
GOAL_ROWS = 2
GOAL_KEY_NAMES = (
    "areaScope",
    "forbiddenPaths",
    "check",
    "checks",
    "finalCheck",
    "finalChecks",
    "successCriteria",
)
DOMAIN_REFUSAL_COUNT = 32
PROTOCOL_REFUSAL_COUNT = 5
GOAL_ARTIFACTS = ("goal", "goal.check")
REPO_ARTIFACTS = (
    "manifest.operation.delete",
    "manifest.operation.push",
    "manifest.operation.rebase",
    "manifest.operation.open-pr",
    "repair.manifest.step",
    "manifest.resolvedFindings",
)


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


def without_key_payload(text, artifact, key):
    """The payload of the block of `artifact` with one of the keys the code accepts removed."""
    parsed = parse_block(text, artifact)
    parsed.pop(key, None)
    return json.dumps(parsed, ensure_ascii=False)


def goal_artifact_problems(artifacts):
    """One line per goal artifact COORDINATOR_ARTIFACTS leaves out."""
    return [
        "COORDINATOR_ARTIFACTS carries no artifact " + artifact
        for artifact in GOAL_ARTIFACTS
        if artifact not in artifacts
    ]


def repository_artifact_problems(artifacts):
    """One line per artifact whose closed key set names no repository."""
    return [
        "the artifact " + artifact + " of COORDINATOR_ARTIFACTS carries no repo key"
        for artifact in REPO_ARTIFACTS
        if "repo" not in tuple(artifacts.get(artifact, ()))
    ]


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


def skill_documents():
    """The text of every document the skill publishes, keyed by its path inside the skill."""
    names = ["SKILL.md", "README.md"]
    names += sorted(
        os.path.relpath(path, str(SKILL)).replace(os.sep, "/")
        for path in glob.glob(os.path.join(str(SKILL), "references", "*.md"))
    )
    return {name: text_of(os.path.join(str(SKILL), name)) for name in names}


def refusal_codes():
    """Every code the kernel publishes as a domain rejection or a protocol error."""
    kernel = script("atelier_kernel")
    return set(kernel.DOMAIN_REJECTION_CODES) | set(kernel.PROTOCOL_ERROR_CODES)


def allowed_tokens():
    """Every name the documents may spell beside a refusal code: the environment and the artifact table."""
    artifacts = set(script("atelier_machine").COORDINATOR_ARTIFACTS)
    return set(ENVIRONMENT_NAMES) | {ARTIFACT_TABLE_NAME} | artifacts


def unknown_code_tokens(documents, codes, allowed):
    """The code-shaped tokens of the documents that are neither a refusal code nor a live name."""
    found = set()
    for text in documents.values():
        found.update(CODE_TOKEN.findall(text))
    return sorted(found - set(allowed) - set(codes))


def commands_lines(text):
    """The lines under the Commands heading of `text`, or none without that heading."""
    lines = text.split("\n")
    if COMMANDS_HEADING not in lines:
        return []
    body = []
    for line in lines[lines.index(COMMANDS_HEADING) + 1:]:
        if line.startswith("## "):
            break
        body.append(line)
    return body


def command_rows(text):
    """One (entry point, name) row per table row under the Commands heading, in document order."""
    rows = []
    for line in commands_lines(text):
        columns = re.split(r"(?<!\\)\|", line)
        if not line.startswith("|") or len(columns) <= 2:
            continue
        found = COMMAND_ENTRY.match(columns[1].strip())
        if found:
            rows.append((found.group(1), found.group(2)))
    return rows


def parser_commands(module):
    """The subcommands the parser of `module` registers."""
    for action in module.build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return list(action.choices)
    return []


def accepted_commands():
    """The subcommands the two parsers accept, keyed by the entry point that carries them."""
    return {"M": parser_commands(script("atelier_machine")), "G": parser_commands(script("atelier_goal"))}


def command_table_problems(text, accepted):
    """One line per way the Commands table and the two parsers disagree."""
    rows = command_rows(text)
    problems = []
    if not rows:
        problems.append("the Commands table documents no command")
    for entry in ("M", "G"):
        names = [name for point, name in rows if point == entry]
        repeated = sorted({name for name in names if names.count(name) > 1})
        if repeated:
            problems.append("the Commands table repeats the " + entry + " rows " + repr(repeated))
        for name in sorted(set(names) - set(accepted[entry])):
            problems.append(
                "the Commands table documents the "
                + entry
                + " command "
                + repr(name)
                + " the parser refuses"
            )
        for name in sorted(set(accepted[entry]) - set(names)):
            problems.append(
                "the parser accepts "
                + entry
                + " "
                + repr(name)
                + " and the Commands table does not document it"
            )
    if len(rows) != MACHINE_ROWS + GOAL_ROWS:
        problems.append(
            "the Commands table holds "
            + str(len(rows))
            + " rows instead of "
            + str(MACHINE_ROWS + GOAL_ROWS)
        )
    return problems


def closed_tables():
    """The closed tables of the atelier: the goal keys, the two parsers, the command rows and the refusal codes."""
    kernel = script("atelier_kernel")
    return {
        "GOAL_KEYS": tuple(kernel.GOAL_KEYS),
        "accepted": accepted_commands(),
        "rows": command_rows(text_of(COMMANDS)),
        "domain": tuple(kernel.DOMAIN_REJECTION_CODES),
        "protocol": tuple(kernel.PROTOCOL_ERROR_CODES),
    }


def closed_table_problems(tables):
    """One line per way the closed tables gain a command, a refusal code or a goal key."""
    problems = []
    keys = tuple(tables["GOAL_KEYS"])
    if keys != GOAL_KEY_NAMES:
        problems.append(
            "GOAL_KEYS is " + repr(keys) + " instead of " + repr(GOAL_KEY_NAMES)
        )
    for entry, expected in (("M", MACHINE_ROWS), ("G", GOAL_ROWS)):
        count = len(tables["accepted"][entry])
        if count != expected:
            problems.append(
                "the " + entry + " parser accepts " + str(count) + " commands instead of "
                + str(expected)
            )
    if len(tables["rows"]) != MACHINE_ROWS + GOAL_ROWS:
        problems.append(
            "the Commands table holds " + str(len(tables["rows"])) + " rows instead of "
            + str(MACHINE_ROWS + GOAL_ROWS)
        )
    if len(tables["domain"]) != DOMAIN_REFUSAL_COUNT:
        problems.append(
            "the kernel carries "
            + str(len(tables["domain"]))
            + " domain refusal codes instead of "
            + str(DOMAIN_REFUSAL_COUNT)
        )
    if len(tables["protocol"]) != PROTOCOL_REFUSAL_COUNT:
        problems.append(
            "the kernel carries "
            + str(len(tables["protocol"]))
            + " protocol refusal codes instead of "
            + str(PROTOCOL_REFUSAL_COUNT)
        )
    return problems


def test_the_documented_artifact_blocks_name_every_closed_key_of_the_code():
    """atelier contract T1: the documented schema blocks equal COORDINATOR_ARTIFACTS"""
    text = text_of(COMMANDS)
    artifacts = table()
    problems = contract_problems(text, artifacts)
    problems += goal_artifact_problems(artifacts)
    problems += repository_artifact_problems(artifacts)
    assert not problems, "\n".join("T1: " + problem for problem in problems)

    ordered = "manifest.approvedPlan"
    reordered = with_payload(text, ordered, reordered_payload(text, ordered))
    operation = "manifest.operation.push"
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
        (
            "the goal artifact left undocumented",
            contract_problems(without_block(text, "goal"), artifacts),
            "goal",
        ),
        (
            "the table without the goal artifact",
            goal_artifact_problems(
                {key: value for key, value in artifacts.items() if key != "goal"}
            ),
            "goal",
        ),
        (
            "an operation documented without its repository",
            contract_problems(
                with_payload(text, operation, without_key_payload(text, operation, "repo")),
                artifacts,
            ),
            "repo",
        ),
        (
            "a table whose operation names no repository",
            repository_artifact_problems(
                {
                    **artifacts,
                    operation: tuple(key for key in artifacts[operation] if key != "repo"),
                }
            ),
            "repo",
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


def test_documented_refusal_codes_exist_in_the_code_tables():
    """atelier contract T3: every code-shaped token the skill documents is a code of the kernel or a live name"""
    codes = refusal_codes()
    allowed = allowed_tokens()
    documents = skill_documents()
    assert codes, "T3: the kernel publishes no refusal code"
    for bare in BARE_STEMS:
        assert bare not in allowed, "T3: the allowed names carry the bare stem " + repr(bare)

    problems = unknown_code_tokens(documents, codes, allowed)
    assert not problems, "\n".join(
        "T3: the skill documents " + token + " and the code tables do not carry it"
        for token in problems
    )

    known = unknown_code_tokens({"a-mutant": "the refusal is `TICKET_INVALID`."}, codes, allowed)
    assert not known, "T3: the check reddens a code of the kernel tables: " + repr(known)
    mutants = (INVENTED_TOKEN, BARE_STEMS[0], "ATELIER_DECISION_THRESHOLD")
    for token in mutants:
        mutated = {"a-mutant": "the run stops with `" + token + "`."}
        found = unknown_code_tokens(mutated, codes, allowed)
        assert token in found, (
            "T3: the check stays green with the token " + repr(token) + ": " + repr(found)
        )


def test_command_rows_exist_in_the_parser():
    """atelier contract T4: every row of the Commands table names a subcommand its parser accepts"""
    text = text_of(COMMANDS)
    accepted = accepted_commands()
    assert len(accepted["M"]) == MACHINE_ROWS, (
        "T4: atelier_machine accepts " + str(len(accepted["M"])) + " subcommands"
    )
    assert len(accepted["G"]) == GOAL_ROWS, (
        "T4: atelier_goal accepts " + str(len(accepted["G"])) + " subcommands"
    )
    problems = command_table_problems(text, accepted)
    assert not problems, "\n".join("T4: " + problem for problem in problems)

    assert COMMANDS_HEADER in text, "T4: the Commands table carries no header row"
    invented = text.replace(
        COMMANDS_HEADER,
        COMMANDS_HEADER
        + "\n| `M "
        + INVENTED_COMMAND
        + "` | writer | a command the parser refuses |",
        1,
    )
    mutants = (
        ("an invented command row", invented, INVENTED_COMMAND),
        (
            "one documented command row removed",
            text.replace("| `M verify` | writer |", "| `X verify` | writer |"),
            "'verify'",
        ),
    )
    for label, mutated, needle in mutants:
        assert mutated != text, "T4: the mutant " + label + " changes nothing"
        found = command_table_problems(mutated, accepted)
        assert any(needle in problem for problem in found), (
            "T4: the check stays green with " + label + ": " + repr(found)
        )


def test_the_goal_stage_adds_no_command_no_refusal_code_and_no_goal_key():
    """atelier contract T13: the goal stage adds no command, no refusal code and no goal key"""
    tables = closed_tables()
    problems = closed_table_problems(tables)
    assert not problems, "\n".join("T13: " + problem for problem in problems)

    accepted = tables["accepted"]
    mutants = (
        (
            "an extra goal key",
            {"GOAL_KEYS": tables["GOAL_KEYS"] + ("goal",)},
        ),
        (
            "a goal key renamed",
            {
                "GOAL_KEYS": tuple(
                    "guidance" if key == "checks" else key for key in tables["GOAL_KEYS"]
                )
            },
        ),
        (
            "an extra machine command",
            {"accepted": {**accepted, "M": list(accepted["M"]) + ["derive-goal"]}},
        ),
        (
            "an extra goal command",
            {"accepted": {**accepted, "G": list(accepted["G"]) + ["derive-goal"]}},
        ),
        (
            "an extra command row",
            {"rows": tables["rows"] + [("M", "derive-goal")]},
        ),
        (
            "an extra domain refusal code",
            {"domain": tables["domain"] + ("GOAL_MISSING",)},
        ),
        (
            "an extra protocol refusal code",
            {"protocol": tables["protocol"] + ("GOAL_CONFLICT",)},
        ),
    )
    for label, changes in mutants:
        mutated = {**tables, **changes}
        assert mutated != tables, "T13: the mutant " + label + " changes nothing"
        assert closed_table_problems(mutated), (
            "T13: the check stays green with " + label
        )
