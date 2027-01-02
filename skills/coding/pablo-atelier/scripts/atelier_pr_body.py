#!/usr/bin/env python3
"""The pull request body of a verified run: what the change does, in four sections.

The module is pure: no clock, no file system, no network and no environment. A
caller hands in the run document and the bytes of the artifacts it links, and
reads a closed result: the body it rendered, or one code of the vocabulary. The
body explains the verified change from the sealed `goalText` and
`approvedPlanText`: the chosen approach and the action of every sealed step, the
goal sentence and the covered success criteria, the decisions the plan took and
the repository's effective check with the outcome `M verify` sealed. The step
numbers, the criterion ids, the findings, the verdict and the gate stay out of
the body. The projection is a white list: the approved plan text, the repository
directory, the review directories, the raw diffs, the raw responses, a hash, a
receipt, an `argv`, a revision and a seat decision never enter it, and a
projection that would carry one is refused instead of cut.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, List, Mapping, Optional, Sequence, Tuple, Union

from atelier_kernel import (
    Failure,
    GoalProjection,
    Pass,
    byte_size,
    declared_checks,
    derive_steps,
    goal_final_check,
    one_declared_repository,
    parse_goal,
    plan_chosen_approach,
    plan_decisions,
    repositories,
    repository_named,
    review_targets,
    sha256_hex,
    workspace_of,
)

PR_BODY_MAX_BYTES = 49152

PR_STREAM_MAX_BYTES = 3072

ELIDED_STREAM = "…[elided]…"

ELIDED_ROWS = "…[{count} item(s) elided]…"

SECTION_BUDGETS: Mapping[str, int] = MappingProxyType(
    {
        "steps": 8192,
        "goal": 8192,
        "decisions": 4096,
        "checks": 1024,
    }
)

GOAL_SENTENCE_LINE = re.compile(r"^Goal:\s*(.+?)\s*$")

GOAL_HEADING_SENTENCE_LINE = re.compile(r"^#{1,6}\s*Goal:\s*(.+?)\s*$")

PR_BODY_FORBIDDEN: Tuple[re.Pattern, ...] = tuple(
    re.compile(shape)
    for shape in (
        r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])",
        r'(?i)source:\s*"?endpoint"?',
        r"(?i)\breceipts?\s+\d+",
        r"(?i)\brevisions?\s*[:=]\s*\d+",
        r"(?i)\bargv\s*[:=]",
        r"(?i)\bcwd\s*[:=]",
        r"(?i)\bdecisions?\s+\d+",
    )
)

SEVERITIES: Tuple[str, ...] = (
    "BLOCK",
    "HIGH",
    "MEDIUM",
    "LOW",
    "NIT",
    "GAP",
    "QUESTION",
    "FYI",
)

MARKDOWN_SPECIALS: Tuple[str, ...] = ("\\", "`", "*", "_", "[", "]", "<", ">")

SECRET_SHAPES: Tuple[Tuple[str, int, int], ...] = (
    (r"(?<![A-Za-z0-9_])sk-[A-Za-z0-9_-]{%d,}", 16, 4),
    (r"(?<![A-Za-z0-9_])ghp_[A-Za-z0-9]{%d,}", 20, 4),
    (r"(?<![A-Za-z0-9_])AKIA[0-9A-Z]{%d,}", 16, 4),
    (r"(?i)(?<![A-Za-z0-9_])bearer\s+[A-Za-z0-9._~+/=-]{%d,}", 8, 8),
    (
        r"(?i)(?<![A-Za-z0-9_])(?:api[_-]?key|access[_-]?token|secret|password)"
        r"\s*[:=]\s*[\"']?[A-Za-z0-9._-]{%d,}",
        6,
        6,
    ),
)

EMAIL_SHAPE = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"

SECRET_MARKERS: Tuple[str, ...] = (
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    EMAIL_SHAPE,
)

RESIDUE_MARKERS: Tuple[str, ...] = (
    r"PRIVATE KEY-----",
    EMAIL_SHAPE,
)

CREDENTIAL_TOKENS: Tuple[re.Pattern, ...] = tuple(
    re.compile(shape % credential) for shape, credential, _ in SECRET_SHAPES
) + tuple(re.compile(marker) for marker in SECRET_MARKERS)

ABSOLUTE_PATH_TOKENS: Tuple[re.Pattern, ...] = (
    re.compile(
        r"(?<![\w:/.])/(?:home|Users|root|tmp|var|usr|etc|opt|srv|mnt|media|private|run)"
        r"(?:/[\w.+-]+)*"
    ),
    re.compile(r"(?<![\w:/.])/(?:[\w.+-]+/)+[\w.+-]*"),
    re.compile(r"[A-Za-z]:[\\/][^\s\"']*"),
)

RESIDUE_TOKENS: Tuple[re.Pattern, ...] = (
    ABSOLUTE_PATH_TOKENS
    + tuple(re.compile(shape % residue) for shape, _, residue in SECRET_SHAPES)
    + tuple(re.compile(marker) for marker in RESIDUE_MARKERS)
)


@dataclass(frozen=True)
class EvidenceBundle:
    """The run document of a verified run, next to the bytes of the artifacts it links.

    The repository names the one the body projects; a bundle that names none reads the
    only repository the run declares.
    """

    document: Mapping[str, Any]

    artifactsBySha256: Mapping[str, bytes]

    repository: Optional[str] = None


@dataclass(frozen=True)
class PrBody:
    """The rendered body, the sha256 of its bytes and the hash of the projection it came from."""

    text: str

    sha256: str

    evidenceSha256: str


def sanitize(text: str) -> str:
    """Return a text with every credential form and every absolute path it carries replaced."""
    for token in CREDENTIAL_TOKENS:
        text = token.sub("[redacted:credential]", text)
    for token in ABSOLUTE_PATH_TOKENS:
        text = token.sub("[redacted:absolute-path]", text)
    return text


def first_token_match(text: str, tokens: Sequence[re.Pattern]) -> Optional[str]:
    """Return the first text one token set matches, or None when the text carries none of them."""
    for token in tokens:
        found = token.search(text)
        if found is not None:
            return found.group(0)
    return None


def residue_of(text: str) -> Optional[str]:
    """Return the first residue the final body still carries, or None when it carries none.

    The Markdown escapes are read through, so a credential the body escaped
    to keep it inert still stops the body.
    """
    return first_token_match(text.replace("\\", ""), RESIDUE_TOKENS)


def forbidden_of(text: str) -> Optional[str]:
    """Return the first token the pull request body never names, or None when it carries none."""
    return first_token_match(text, PR_BODY_FORBIDDEN)


def escape_markdown(text: str) -> str:
    """Return a text whose Markdown specials cannot open a fence, an emphasis or a link."""
    for character in MARKDOWN_SPECIALS:
        text = text.replace(character, "\\" + character)
    if text[:1] in ("#", "-", "+", ">"):
        text = "\\" + text
    return text


def inline(value: Any) -> str:
    """Return one sanitized value on one escaped Markdown line, cut at the stream limit."""
    text = sanitize(str(value)).replace("\n", " ")
    return cut_stream(escape_markdown(text))


def cut_stream(text: str, limit: int = PR_STREAM_MAX_BYTES) -> str:
    """Return a text cut at a byte limit, keeping its head and its tail and a valid UTF-8 mark."""
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text
    room = limit - byte_size(ELIDED_STREAM)
    if room < 2:
        return ELIDED_STREAM
    head = raw[: room // 2].decode("utf-8", "ignore")
    tail_room = room - byte_size(head)
    tail_raw = raw[len(raw) - tail_room :] if tail_room > 0 else b""
    index = 0
    while index < len(tail_raw) and (tail_raw[index] & 0xC0) == 0x80:
        index += 1
    tail = tail_raw[index:].decode("utf-8", "ignore")
    return head + ELIDED_STREAM + tail


@dataclass(frozen=True)
class Section:
    """One mandatory section of the body: its name, its title and its whole items."""

    name: str

    title: str

    items: Tuple[str, ...]


def render_section(section: Section) -> str:
    """Return the whole text of a section, before any cut."""
    if not section.items:
        return section.title
    return section.title + "\n\n" + "\n".join(section.items)


def _assemble_section(
    title: str,
    kept_head: Sequence[str],
    kept_tail: Sequence[str],
    total: int,
    elided: int,
) -> str:
    """Return one cut section: its title, the rows it keeps, its elision row and the count it had."""
    kept = (
        list(kept_head)
        + [ELIDED_ROWS.format(count=elided)]
        + list(kept_tail)
        + ["items=" + str(total)]
    )
    return title + "\n\n" + "\n".join(kept)


def cut_section(section: Section, budget: int) -> str:
    """Return a section inside its budget, keeping whole initial items and the final item.

    A section of one item that passes the budget is cut as a stream, an elided section
    keeps the count of rows it had, and its title is cut with the same mark when the
    title alone passes the budget.
    """
    complete = render_section(section)
    if byte_size(complete) <= budget:
        return complete
    total = len(section.items)
    if total == 1:
        separator = "\n\n"
        available = budget - 1
        title_room = available - byte_size(separator)
        title = (
            section.title
            if byte_size(section.title) <= title_room
            else cut_stream(section.title, title_room)
        )
        item_room = available - byte_size(title) - byte_size(separator)
        item = cut_stream(section.items[0], item_room) if item_room > 0 else ""
        return title + separator + item
    room = budget - byte_size(
        "\n\n" + "\n".join((ELIDED_ROWS.format(count=total), "items=" + str(total)))
    )
    title = section.title if byte_size(section.title) <= room else cut_stream(section.title, room)
    remaining = list(section.items)
    tail: List[str] = []
    if len(remaining) > 1 and byte_size(
        _assemble_section(title, (), remaining[-1:], total, total - 1)
    ) <= budget:
        tail = remaining[-1:]
        remaining = remaining[:-1]
    head: List[str] = []
    while len(remaining) > 1 and byte_size(
        _assemble_section(title, head + remaining[:1], tail, total, len(remaining) - 1)
    ) <= budget:
        head = head + remaining[:1]
        remaining = remaining[1:]
    return _assemble_section(title, head, tail, total, len(remaining))


def _is_record(value: Any) -> bool:
    """Return whether a JSON value is a document."""
    return isinstance(value, dict)


def _text(value: Any) -> str:
    """Return a JSON value as the text the body shows for it."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _receipts_of(document: Mapping[str, Any], *requested: str) -> Tuple[Mapping[str, Any], ...]:
    """Return the receipts of the run document, in the order it records them."""
    receipts = document.get("receipts")
    if not isinstance(receipts, list):
        return ()
    kept = tuple(entry for entry in receipts if _is_record(entry))
    if not requested:
        return kept
    return tuple(entry for entry in kept if entry.get("requested") in requested)


def _advancing_receipts(
    document: Mapping[str, Any], requested: str
) -> Tuple[Mapping[str, Any], ...]:
    """Return the receipts of one command that advanced, in the order the run records them."""
    return tuple(
        receipt
        for receipt in _receipts_of(document, requested)
        if receipt.get("outcome") == "advanced"
    )


def _effective_receipt(
    document: Mapping[str, Any], requested: str
) -> Optional[Mapping[str, Any]]:
    """Return the last receipt of one command that advanced, the one the run closes on."""
    advanced = _advancing_receipts(document, requested)
    return advanced[-1] if advanced else None


def _goal_of(document: Mapping[str, Any]) -> Optional[GoalProjection]:
    """Return the projection of the goal the run sealed, or None when it carries none."""
    raw = document.get("goalText")
    if not isinstance(raw, str):
        return None
    parsed = parse_goal(raw)
    return parsed.value if isinstance(parsed, Pass) else None


def _derived_steps(
    document: Mapping[str, Any], goal: Optional[GoalProjection], repository: str
) -> Tuple[Mapping[str, Any], ...]:
    """Return the steps the sealed plan derives of one repository, in the order it declares them."""
    plan_text = document.get("approvedPlanText")
    declared = document["request"].get("steps")
    if not isinstance(plan_text, str) or not isinstance(declared, list) or goal is None:
        return ()
    checks = declared_checks(goal, tuple(str(repo.get("name")) for repo in repositories(document)))
    if isinstance(checks, Failure):
        return ()
    derived = derive_steps(plan_text, declared, dict(checks.value))
    if isinstance(derived, Failure):
        return ()
    return tuple(step for step in derived.value if step.get("repo") == repository)


def _sealed_attempt(document: Mapping[str, Any], kind: str) -> Optional[Mapping[str, Any]]:
    """Return the attempt record the run sealed under one kind, or None."""
    records = document.get("sealedAttempts")
    if not _is_record(records):
        return None
    record = records.get(kind)
    return record if _is_record(record) else None


def _goal_prose_lines(raw: str) -> Tuple[str, ...]:
    """Return the goal document lines outside its fenced blocks."""
    lines: List[str] = []
    fenced = False
    for line in raw.splitlines():
        if line.strip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced:
            lines.append(line)
    return tuple(lines)


def _goal_sentence_of(document: Mapping[str, Any]) -> Optional[str]:
    """Return the sentence of the `Goal:` line of the sealed goal, or None when it carries none."""
    raw = document.get("goalText")
    if not isinstance(raw, str):
        return None
    lines = _goal_prose_lines(raw)
    for pattern in (GOAL_SENTENCE_LINE, GOAL_HEADING_SENTENCE_LINE):
        for line in lines:
            matched = pattern.match(line.strip())
            if matched is not None:
                return matched.group(1)
    return None


def _step_row(step: Mapping[str, Any]) -> str:
    """Return one derived step as one row: the action it takes, with no number or criterion id."""
    return "- " + inline(step.get("action"))


def _change_section(plan_text: str, steps: Sequence[Mapping[str, Any]]) -> Section:
    """Return the section of what the change does: the chosen approach and one row per sealed step."""
    items: List[str] = []
    approach = plan_chosen_approach(plan_text)
    if approach:
        items.append(inline(approach))
    items.extend(_step_row(step) for step in steps)
    return Section("steps", "## What this change does", tuple(items))


def _goal_section(
    goal: Optional[GoalProjection], sentence: Optional[str], steps: Sequence[Mapping[str, Any]]
) -> Section:
    """Return the goal section: its sentence and one row per criterion its own steps cover."""
    items: List[str] = [inline(sentence)] if sentence else []
    criteria = goal.successCriteria if goal is not None else ()
    items.extend(
        "- " + inline(criterion.observation)
        for criterion in criteria
        if any(step.get("covers") == criterion.id for step in steps)
    )
    return Section("goal", "## Goal", tuple(items) if items else ("none",))


def _decisions_section(plan_text: str) -> Optional[Section]:
    """Return the decisions the sealed plan took, or None when it carries no decision line."""
    rows = tuple("- " + inline(decision) for decision in plan_decisions(plan_text))
    if not rows:
        return None
    return Section("decisions", "## Decisions taken", rows)


def _check_section(
    document: Mapping[str, Any], goal: Optional[GoalProjection], repository: str
) -> Section:
    """Return the checks section: the effective check of the repository and the verify outcome."""
    check = goal_final_check(goal, repository) if goal is not None else None
    verify = _effective_receipt(document, "verify")
    outcome = _text(verify.get("outcome")) if verify is not None else "none"
    if isinstance(check, Failure) or check is None:
        return Section("checks", "## Checks", ("none",))
    row = "- " + inline(" ".join(check.value.argv)) + " \u2014 " + inline(outcome)
    return Section("checks", "## Checks", (row,))


def _sections(document: Mapping[str, Any], target: Mapping[str, Any]) -> Tuple[Section, ...]:
    """Return the sections of one repository, in their fixed order, the decisions one when the plan took any."""
    repository = str(target.get("repo"))
    goal = _goal_of(document)
    plan = document.get("approvedPlanText")
    plan_text = plan if isinstance(plan, str) else ""
    steps = _derived_steps(document, goal, repository)
    sections = (
        _change_section(plan_text, steps),
        _goal_section(goal, _goal_sentence_of(document), steps),
        _decisions_section(plan_text),
        _check_section(document, goal, repository),
    )
    return tuple(section for section in sections if section is not None)


def _fix_committed(
    document: Mapping[str, Any], repository: str, target: Mapping[str, Any], repo: Mapping[str, Any]
) -> bool:
    """Return whether the sealed direct fix committed the registered head over the head the review read."""
    fix = _sealed_attempt(document, "fix")
    if fix is None or not fix.get("commitReceipt"):
        return False
    base_heads = fix.get("baseHeads")
    base = base_heads.get(repository) if _is_record(base_heads) else None
    if not isinstance(base, str) or base == "":
        base = fix.get("baseHead")
    receipts = fix.get("commitReceipts")
    head = fix.get("commitHead")
    if isinstance(receipts, list):
        for row in receipts:
            if _is_record(row) and row.get("repo") == repository:
                head = row.get("head")
    return base == target.get("head") and isinstance(head, str) and head == repo.get("head")


def _target_defect(document: Mapping[str, Any], target: Mapping[str, Any]) -> Optional[Failure]:
    """Return the refusal of one sealed target whose range, base or items do not match the run."""
    name = str(target.get("repo"))
    repo = repository_named(document, name)
    if isinstance(repo, Failure):
        return Failure("STORE_INCONSISTENT", repo.detail)
    workspace = workspace_of(document, name)
    if isinstance(workspace, Failure):
        return Failure("STORE_INCONSISTENT", workspace.detail)
    head = repo.value.get("head")
    if not isinstance(target.get("head"), str) or target.get("head") == "":
        return Failure("STORE_INCONSISTENT", "the run document carries no registered head of " + name)
    if target.get("head") != head and not _fix_committed(document, name, target, repo.value):
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review read the head "
            + _text(target.get("head"))
            + " of "
            + name
            + " and the run registered "
            + str(head),
        )
    base = workspace.value.get("baseCommit")
    if target.get("base") != base:
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review read the base "
            + _text(target.get("base"))
            + " of "
            + name
            + " and the run was approved on "
            + str(base),
        )
    objective = str(target.get("rangeBase") or target.get("base")) + ".." + str(target.get("head"))
    if target.get("objective") != objective:
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review names the objective " + _text(target.get("objective")),
        )
    if not isinstance(target.get("workDir"), str) or target.get("workDir") == "":
        return Failure("STORE_INCONSISTENT", "the sealed review of " + name + " links no work dir")
    if not isinstance(target.get("itemsSha256"), str) or target.get("itemsSha256") == "":
        return Failure(
            "STORE_INCONSISTENT", "the sealed review of " + name + " links no items.json hash"
        )
    if target.get("verdict") not in ("PASS", "NEEDS WORK", "BLOCK"):
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review of " + name + " carries the verdict " + _text(target.get("verdict")),
        )
    if target.get("gate") not in ("clean", "blocked"):
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review of " + name + " carries the gate " + _text(target.get("gate")),
        )
    counts = target.get("counts")
    if not _is_record(counts):
        return Failure(
            "STORE_INCONSISTENT", "the sealed review of " + name + " carries no severity counts"
        )
    missing = [severity for severity in SEVERITIES if not isinstance(counts.get(severity), int)]
    if missing:
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review of " + name + " counts no " + ", ".join(missing),
        )
    return None


def _wanted_repository(
    document: Mapping[str, Any], repository: Optional[str]
) -> Union[Pass[str], Failure]:
    """Return the repository a bundle projects: the one it names, or the only one the run declares."""
    if repository is None:
        sole = one_declared_repository(document)
        if isinstance(sole, Failure):
            return Failure("STORE_INCONSISTENT", sole.detail)
        return Pass(str(sole.value.get("name")))
    named = repository_named(document, repository)
    if isinstance(named, Failure):
        return Failure("STORE_INCONSISTENT", named.detail)
    return Pass(str(named.value.get("name")))


def _require_ledger(
    document: Mapping[str, Any]
) -> Union[Pass[Tuple[Mapping[str, Any], ...]], Failure]:
    """Return the sealed target of every repository of a verified ledger, or the refusal of the document."""
    if not _is_record(document):
        return Failure("STORE_INCONSISTENT", "the run document is not a JSON object")
    if document.get("state") != "verified":
        return Failure(
            "INVALID_TRANSITION",
            "the body is projected from verified, the run is " + _text(document.get("state")),
        )
    if document.get("verdict") != "verified":
        return Failure(
            "STORE_INCONSISTENT",
            "the run is verified with the verdict " + _text(document.get("verdict")),
        )
    for key in ("repos", "workspaces"):
        if not isinstance(document.get(key), list) or not document.get(key):
            return Failure("STORE_INCONSISTENT", "the run document carries no " + key)
    for key in ("request", "attempts", "attempt", "sealedAttempts", "review"):
        if not _is_record(document.get(key)):
            return Failure("STORE_INCONSISTENT", "the run document carries no " + key)
    if not isinstance(document.get("runId"), str) or document.get("runId") == "":
        return Failure("STORE_INCONSISTENT", "the run document carries no runId")
    if _effective_receipt(document, "baseline") is None:
        return Failure("STORE_INCONSISTENT", "the run document carries no baseline receipt")
    if _effective_receipt(document, "verify") is None:
        return Failure("STORE_INCONSISTENT", "the run document carries no final verification")
    if _effective_receipt(document, "guard") is None:
        return Failure("STORE_INCONSISTENT", "the run document carries no guard receipt")
    found = review_targets(document)
    if isinstance(found, Failure):
        return Failure("STORE_INCONSISTENT", found.detail)
    for target in found.value:
        refused = _target_defect(document, target)
        if refused is not None:
            return refused
    return found


def _projected_target(
    document: Mapping[str, Any], targets: Sequence[Mapping[str, Any]], repository: Optional[str]
) -> Union[Pass[Mapping[str, Any]], Failure]:
    """Return the sealed target of the repository one bundle projects, or the refusal of its absence."""
    wanted = _wanted_repository(document, repository)
    if isinstance(wanted, Failure):
        return wanted
    for target in targets:
        if target.get("repo") == wanted.value:
            return Pass(target)
    return Failure("STORE_INCONSISTENT", "the sealed review names no target of " + wanted.value)


def _require_artifacts(
    evidence: EvidenceBundle, targets: Sequence[Mapping[str, Any]]
) -> Optional[Failure]:
    """Return the refusal of a bundle whose linked artifact bytes are not the hashes it names."""
    for declared, raw in evidence.artifactsBySha256.items():
        if not isinstance(raw, (bytes, bytearray)):
            return Failure(
                "STORE_INCONSISTENT", "the artifact " + str(declared) + " carries no bytes"
            )
        if sha256_hex(bytes(raw).decode("utf-8", "replace")) != declared:
            return Failure(
                "STORE_INCONSISTENT",
                "the artifact " + str(declared) + " does not hash to the hash it is linked by",
            )
    for target in targets:
        linked = str(target.get("itemsSha256"))
        if linked not in evidence.artifactsBySha256:
            return Failure(
                "STORE_INCONSISTENT",
                "the bundle does not carry the items.json the review links at " + linked,
            )
    return None


def _size_refusal(size: int) -> Failure:
    """Return the refusal of a body over the projection limit."""
    return Failure(
        "EVIDENCE_TOO_LARGE",
        "the body is " + str(size) + " bytes, the limit is " + str(PR_BODY_MAX_BYTES),
    )


def build_pr_body(
    evidence: EvidenceBundle, budgets: Mapping[str, int] = SECTION_BUDGETS
) -> Union[Pass[PrBody], Failure]:
    """Return the body of a verified ledger, or the rejection that refuses to write one."""
    targets = _require_ledger(evidence.document)
    if isinstance(targets, Failure):
        return targets
    target = _projected_target(evidence.document, targets.value, evidence.repository)
    if isinstance(target, Failure):
        return target
    refused = _require_artifacts(evidence, targets.value)
    if refused is not None:
        return refused
    document = evidence.document
    sections = _sections(document, target.value)
    complete = "\n\n".join(render_section(section) for section in sections)
    evidence_sha256 = sha256_hex(complete)
    forbidden = forbidden_of(complete)
    if forbidden is not None:
        return Failure(
            "TOOL_REFUSED",
            "the body would carry " + repr(forbidden) + ", which the pull request body never names",
        )
    rendered = [
        cut_section(section, budgets.get(section.name, PR_BODY_MAX_BYTES))
        for section in sections
    ]
    body = "\n\n".join(rendered) + "\n"
    size = byte_size(body)
    if size > PR_BODY_MAX_BYTES:
        return _size_refusal(size)
    residue = residue_of(body)
    if residue is not None:
        return Failure(
            "TOOL_REFUSED",
            "the body still carries a credential or an absolute-path residue after sanitization",
        )
    return Pass(PrBody(body, sha256_hex(body), evidence_sha256))


def verify_pr_body(evidence: EvidenceBundle, body: bytes) -> Union[Pass[PrBody], Failure]:
    """Return the projection a body proves it is, or the rejection of bytes that are not one."""
    built = build_pr_body(evidence)
    if isinstance(built, Failure):
        return built
    if not isinstance(body, (bytes, bytearray)):
        return Failure("TICKET_INVALID", "the body is not bytes")
    size = len(body)
    if size > PR_BODY_MAX_BYTES:
        return _size_refusal(size)
    if bytes(body) != built.value.text.encode("utf-8"):
        return Failure(
            "WORKSPACE_MISMATCH",
            "the body bytes are not the projection of the verified ledger",
        )
    return built
