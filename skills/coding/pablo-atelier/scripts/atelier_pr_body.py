#!/usr/bin/env python3
"""The pull request body of a verified run: what the change does, in four sections.

The module is pure: no clock, no file system, no network and no environment. A
caller hands in the run document and the bytes of the artifacts it links, and
reads a closed result: the body it rendered, or one code of the vocabulary. The
body names the change the run verified — the action and the covered criterion of
every sealed step, every success criterion of the goal with the steps that cover
it, the findings the review left and the verdict — and nothing else of the run.
The projection is a white list: the approved plan text, the repository directory,
the review directories, the raw diffs, the raw responses, a hash, a receipt, an
`argv`, a revision and a seat decision never enter it, and a projection that
would carry one is refused instead of cut.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, List, Mapping, Optional, Sequence, Tuple, Union

from atelier_kernel import (
    Failure,
    GoalProjection,
    GoalSuccessCriterion,
    Pass,
    byte_size,
    derive_steps,
    parse_goal,
    sha256_hex,
    sole_workspace,
)

PR_BODY_MAX_BYTES = 49152

PR_STREAM_MAX_BYTES = 3072

ELIDED_STREAM = "…[elided]…"

ELIDED_ROWS = "…[{count} item(s) elided]…"

SECTION_BUDGETS: Mapping[str, int] = MappingProxyType(
    {
        "steps": 8192,
        "criteria": 8192,
        "findings": 4096,
        "verdict": 1024,
    }
)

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
    """The run document of a verified run, next to the bytes of the artifacts it links."""

    document: Mapping[str, Any]

    artifactsBySha256: Mapping[str, bytes]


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

    An elided section keeps the count of rows it had, so the cut says how many the
    projection carried, and its title is cut with the same mark when the title
    alone passes the budget.
    """
    complete = render_section(section)
    if byte_size(complete) <= budget:
        return complete
    total = len(section.items)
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
    document: Mapping[str, Any], goal: Optional[GoalProjection]
) -> Tuple[Mapping[str, Any], ...]:
    """Return the steps the sealed plan derives from its own bytes, in the order it declares them."""
    plan_text = document.get("approvedPlanText")
    declared = document["request"].get("steps")
    if not isinstance(plan_text, str) or not isinstance(declared, list) or goal is None:
        return ()
    derived = derive_steps(plan_text, declared, goal.check)
    return () if isinstance(derived, Failure) else tuple(derived.value)


def _sealed_attempt(document: Mapping[str, Any], kind: str) -> Optional[Mapping[str, Any]]:
    """Return the attempt record the run sealed under one kind, or None."""
    records = document.get("sealedAttempts")
    if not _is_record(records):
        return None
    record = records.get(kind)
    return record if _is_record(record) else None


def _step_row(step: Mapping[str, Any]) -> str:
    """Return one derived step as one row: its number, the action it takes and the criterion it covers."""
    return (
        "- step "
        + _text(step.get("number"))
        + ": "
        + inline(step.get("action"))
        + " \u2014 covers "
        + inline(step.get("covers"))
    )


def _change_section(steps: Sequence[Mapping[str, Any]]) -> Section:
    """Return the section of what the change does: one row per sealed step of the plan."""
    return Section("steps", "## What this change does", tuple(_step_row(step) for step in steps))


def _criterion_row(
    criterion: GoalSuccessCriterion, steps: Sequence[Mapping[str, Any]]
) -> str:
    """Return one success criterion as one row: its id, its observation and the steps that cover it."""
    covering = [
        _text(step.get("number")) for step in steps if step.get("covers") == criterion.id
    ]
    return (
        "- "
        + inline(criterion.id)
        + ": "
        + inline(criterion.observation)
        + " \u2014 steps: "
        + (", ".join(covering) if covering else "none")
    )


def _criteria_section(
    goal: Optional[GoalProjection], steps: Sequence[Mapping[str, Any]]
) -> Section:
    """Return the section of the success criteria of the goal, each with the steps that cover it."""
    criteria = goal.successCriteria if goal is not None else ()
    return Section(
        "criteria",
        "## Success criteria",
        tuple(_criterion_row(criterion, steps) for criterion in criteria),
    )


def _findings_of(review: Mapping[str, Any], key: str) -> Tuple[Mapping[str, Any], ...]:
    """Return the finding rows one list of the sealed review carries."""
    raw = review.get(key)
    return tuple(row for row in raw if _is_record(row)) if isinstance(raw, list) else ()


def _findings_section(document: Mapping[str, Any]) -> Optional[Section]:
    """Return the section of the findings the review left by title, or None when it left none.

    A finding the review confirmed resolved, and one the committed direct fix
    answered, read resolved; a finding the blocked gate still holds reads pending.
    """
    review = document["review"]
    confirmed = _findings_of(review, "confirms")
    held = _findings_of(review, "findings")
    fix = _sealed_attempt(document, "fix")
    repaired = fix is not None and bool(fix.get("commitReceipt"))
    rows = tuple(
        ["- resolved: " + inline(finding.get("title")) for finding in confirmed]
        + [
            "- "
            + ("resolved" if repaired else "pending")
            + ": "
            + inline(finding.get("title"))
            for finding in held
        ]
    )
    if not rows:
        return None
    return Section("findings", "## Findings", rows)


def _verdict_section(document: Mapping[str, Any]) -> Section:
    """Return the section that states the verdict of the run in one prose sentence."""
    review = document["review"]
    return Section(
        "verdict",
        "## Verdict",
        (
            "The run verified the change: the sealed review closed "
            + inline(review.get("verdict"))
            + " and its gate is "
            + inline(review.get("gate"))
            + ".",
        ),
    )


def _sections(document: Mapping[str, Any]) -> Tuple[Section, ...]:
    """Return the sections of the body, in their fixed order, the findings one when the review left any."""
    goal = _goal_of(document)
    steps = _derived_steps(document, goal)
    sections = (
        _change_section(steps),
        _criteria_section(goal, steps),
        _findings_section(document),
        _verdict_section(document),
    )
    return tuple(section for section in sections if section is not None)


def _require_ledger(document: Mapping[str, Any]) -> Optional[Failure]:
    """Return the refusal of a document that is not the ledger of a verified run."""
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
    pair = sole_workspace(document)
    if isinstance(pair, Failure):
        return Failure("STORE_INCONSISTENT", pair.detail)
    repo, workspace = pair.value
    if not isinstance(repo.get("head"), str) or repo.get("head") == "":
        return Failure("STORE_INCONSISTENT", "the run document carries no registered head")
    if not isinstance(workspace.get("baseCommit"), str) or workspace.get("baseCommit") == "":
        return Failure("STORE_INCONSISTENT", "the run document carries no base commit")
    if _effective_receipt(document, "baseline") is None:
        return Failure("STORE_INCONSISTENT", "the run document carries no baseline receipt")
    if _effective_receipt(document, "verify") is None:
        return Failure("STORE_INCONSISTENT", "the run document carries no final verification")
    if _effective_receipt(document, "guard") is None:
        return Failure("STORE_INCONSISTENT", "the run document carries no guard receipt")
    review = document["review"]
    if review.get("head") != repo.get("head"):
        fix = _sealed_attempt(document, "fix")
        committed = (
            fix is not None
            and bool(fix.get("commitReceipt"))
            and fix.get("baseHead") == review.get("head")
            and fix.get("commitHead") == repo.get("head")
        )
        if not committed:
            return Failure(
                "STORE_INCONSISTENT",
                "the sealed review read the head "
                + _text(review.get("head"))
                + " and the run registered "
                + str(repo.get("head")),
            )
    if review.get("base") != workspace.get("baseCommit"):
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review read the base "
            + _text(review.get("base"))
            + " and the run was approved on "
            + str(workspace.get("baseCommit")),
        )
    if review.get("objective") != str(review.get("rangeBase") or review.get("base")) + ".." + str(review.get("head")):
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review names the objective " + _text(review.get("objective")),
        )
    if not isinstance(review.get("itemsSha256"), str) or review.get("itemsSha256") == "":
        return Failure("STORE_INCONSISTENT", "the sealed review links no items.json hash")
    if review.get("verdict") not in ("PASS", "NEEDS WORK", "BLOCK"):
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review carries the verdict " + _text(review.get("verdict")),
        )
    if review.get("gate") not in ("clean", "blocked"):
        return Failure(
            "STORE_INCONSISTENT",
            "the sealed review carries the gate " + _text(review.get("gate")),
        )
    counts = review.get("counts")
    if not _is_record(counts):
        return Failure("STORE_INCONSISTENT", "the sealed review carries no severity counts")
    missing = [name for name in SEVERITIES if not isinstance(counts.get(name), int)]
    if missing:
        return Failure(
            "STORE_INCONSISTENT", "the sealed review counts no " + ", ".join(missing)
        )
    return None


def _require_artifacts(evidence: EvidenceBundle) -> Optional[Failure]:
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
    linked = str(evidence.document["review"].get("itemsSha256"))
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
    refused = _require_ledger(evidence.document)
    if refused is not None:
        return refused
    refused = _require_artifacts(evidence)
    if refused is not None:
        return refused
    document = evidence.document
    sections = _sections(document)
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
