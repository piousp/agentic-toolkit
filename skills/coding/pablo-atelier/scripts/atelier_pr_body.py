#!/usr/bin/env python3
"""The pull request body of a verified run: a bounded projection of its ledger.

The module is pure: no clock, no file system, no network and no environment. A
caller hands in the run document and the bytes of the artifacts it links, and
reads a closed result: the body it rendered, or one code of the vocabulary. The
projection is a white list: the approved plan text, the repository directory, the
review directories, the raw diffs and the raw responses never enter it.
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
        "header": 1024,
        "baseline": 1024,
        "guards": 8192,
        "check": 8192,
        "reviews": 6144,
        "pending": 2048,
        "repairs": 4096,
        "decisions": 12288,
        "final": 4096,
        "verdict": 1024,
    }
)

SEAT_DECISION_COMMANDS: Tuple[str, ...] = ("operation-decide", "plan-decide")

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

BACKTICK_RUN = re.compile(r"`+")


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


def residue_of(text: str) -> Optional[str]:
    """Return the first residue the final body still carries, or None when it carries none."""
    for token in RESIDUE_TOKENS:
        found = token.search(text)
        if found is not None:
            return found.group(0)
    return None


def escape_markdown(text: str) -> str:
    """Return a text whose Markdown specials cannot open a fence, an emphasis or a link."""
    for character in MARKDOWN_SPECIALS:
        text = text.replace(character, "\\" + character)
    if text[:1] in ("#", "-", "+", ">"):
        text = "\\" + text
    return text


def fence_of(text: str) -> str:
    """Return a code fence longer than every backtick run the content carries."""
    longest = max((len(run.group(0)) for run in BACKTICK_RUN.finditer(text)), default=0)
    return "`" * max(3, longest + 1)


def inline(value: Any) -> str:
    """Return one sanitized value on one escaped Markdown line, cut at the stream limit."""
    text = sanitize(str(value)).replace("\n", " ")
    return cut_stream(escape_markdown(text))


def fenced(text: str) -> str:
    """Return a text inside a fence its own backtick runs cannot close."""
    fence = fence_of(text)
    return fence + "\n" + text + "\n" + fence


def detail_row(label: str, detail: Any) -> str:
    """Return a labelled value, sanitized before any cut and fenced when it spans lines."""
    text = sanitize(str(detail))
    if "\n" in text:
        return label + ":\n" + fenced(cut_stream(text))
    return label + ": " + inline(text)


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
    digest: str,
) -> str:
    """Return one cut section: its title, the rows it keeps, its elision row and its binding."""
    kept = (
        list(kept_head)
        + [ELIDED_ROWS.format(count=elided)]
        + list(kept_tail)
        + ["items=" + str(total), "sectionSha256=" + digest]
    )
    return title + "\n\n" + "\n".join(kept)


def cut_section(section: Section, budget: int) -> str:
    """Return a section inside its budget, keeping whole initial items and the final item.

    An elided section keeps the count it had and the hash of the whole text it was,
    so the projection the body names is still reachable from the cut it carries, and
    its title is cut with the same mark when the title alone passes the budget.
    """
    complete = render_section(section)
    if byte_size(complete) <= budget:
        return complete
    digest = sha256_hex(complete)
    total = len(section.items)
    room = budget - byte_size(
        "\n\n"
        + "\n".join(
            (
                ELIDED_ROWS.format(count=total),
                "items=" + str(total),
                "sectionSha256=" + digest,
            )
        )
    )
    title = section.title if byte_size(section.title) <= room else cut_stream(section.title, room)
    remaining = list(section.items)
    tail: List[str] = []
    if len(remaining) > 1 and byte_size(
        _assemble_section(title, (), remaining[-1:], total, total - 1, digest)
    ) <= budget:
        tail = remaining[-1:]
        remaining = remaining[:-1]
    head: List[str] = []
    while len(remaining) > 1 and byte_size(
        _assemble_section(title, head + remaining[:1], tail, total, len(remaining) - 1, digest)
    ) <= budget:
        head = head + remaining[:1]
        remaining = remaining[1:]
    return _assemble_section(title, head, tail, total, len(remaining), digest)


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


def _guard_of(receipt: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    """Return the guard one receipt carries, or None when it carries none."""
    guard = receipt.get("guard")
    return guard if _is_record(guard) else None


def _operation_kind(receipt: Mapping[str, Any]) -> Optional[str]:
    """Return the kind of the operation one receipt records, or None when it records none."""
    operation = receipt.get("operation")
    return operation.get("kind") if _is_record(operation) else None


def _checks_of(guard: Mapping[str, Any]) -> Tuple[Mapping[str, Any], ...]:
    """Return the check entries of one guard."""
    checks = guard.get("checks")
    if not isinstance(checks, list):
        return ()
    return tuple(entry for entry in checks if _is_record(entry))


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


def _first_advancing(
    document: Mapping[str, Any], requested: str, occurrence: int = 1
) -> Optional[Mapping[str, Any]]:
    """Return one advancing receipt by its requested command and its 1-based occurrence."""
    found = _advancing_receipts(document, requested)
    if len(found) < occurrence:
        return None
    return found[occurrence - 1]


def _effective_receipt(
    document: Mapping[str, Any], requested: str
) -> Optional[Mapping[str, Any]]:
    """Return the last receipt of one command that advanced, the one the run closes on."""
    advanced = _advancing_receipts(document, requested)
    return advanced[-1] if advanced else None


def _check_entries(receipt: Mapping[str, Any], name: str) -> Tuple[Mapping[str, Any], ...]:
    """Return the check entries of one receipt's guard that carry a name."""
    guard = _guard_of(receipt)
    if guard is None:
        return ()
    return tuple(entry for entry in _checks_of(guard) if entry.get("name") == name)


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


def _step_item(step: Mapping[str, Any]) -> str:
    """Return one derived step as one item: its number and its seam, then its dependencies."""
    depends = step.get("dependsOn")
    named = ", ".join(str(each) for each in depends) if isinstance(depends, list) else ""
    return "\n".join(
        (
            "step " + _text(step.get("number")) + ": seam " + inline(step.get("seam")),
            "  depends on: " + inline(named if named else "none"),
        )
    )


def _header(document: Mapping[str, Any]) -> Section:
    """Return the section that names the run, its goal and every sealed step of its plan."""
    goal = _goal_of(document)
    coverage = document.get("coverageDecision")
    status = coverage.get("status") if _is_record(coverage) else None
    steps = _derived_steps(document, goal)
    items = [
        "plan sha256: " + inline(document.get("approvedPlanSha256")),
        "goal sha256: " + inline(document.get("goalSha256")),
        "goal coverage: " + inline(status),
        "plan area scope: "
        + inline(", ".join(goal.areaScope) if goal is not None else "none"),
        "sealed steps: " + _text(len(steps)),
    ]
    items.extend(_step_item(step) for step in steps)
    return Section(
        "header",
        "# atelier run " + inline(document["runId"]),
        tuple(items),
    )


def _check_rows(entries: Sequence[Mapping[str, Any]]) -> List[str]:
    """Return one labelled row per check entry of a guard."""
    return [
        detail_row(
            "- " + inline(entry.get("name")) + "/" + inline(entry.get("status")),
            _text(entry.get("detail")),
        )
        for entry in entries
    ]


def _baseline_section(document: Mapping[str, Any]) -> Section:
    """Return the section of the baseline check that ran on the clean base."""
    receipt = _effective_receipt(document, "baseline")
    guard = _guard_of(receipt) if receipt is not None else None
    pair = sole_workspace(document)
    base = pair.value[1]["baseCommit"] if isinstance(pair, Pass) else ""
    items = [
        "base commit: " + inline(base),
        "baseline receipt: "
        + _text(receipt.get("revision") if receipt else None)
        + ", outcome: "
        + inline(_text(receipt.get("outcome")) if receipt else "none")
        + ", code: "
        + inline(_text(receipt.get("code")) if receipt else "none"),
    ]
    if guard is not None:
        items.append(
            "baseline guard: "
            + inline(guard.get("status"))
            + " ("
            + inline(guard.get("name"))
            + ")"
        )
        items.extend(_check_rows(_checks_of(guard)))
    return Section("baseline", "## baseline", tuple(items))


def _guards_section(document: Mapping[str, Any]) -> Section:
    """Return the section of every guard the ledger records, without the open-pr authorization."""
    items: List[str] = []
    for receipt in _receipts_of(document):
        guard = _guard_of(receipt)
        requested = receipt.get("requested")
        if guard is None or requested in ("baseline", "verify"):
            continue
        if _operation_kind(receipt) == "open-pr":
            continue
        items.append(
            "receipt "
            + _text(receipt.get("revision"))
            + ": "
            + inline(requested)
            + " "
            + inline(guard.get("name"))
            + " "
            + inline(guard.get("status"))
            + ", outcome "
            + inline(_text(receipt.get("outcome")))
            + ", code "
            + inline(_text(receipt.get("code")))
        )
        items.extend(_check_rows(_checks_of(guard)))
    return Section("guards", "## guards", tuple(items))


def _check_section(document: Mapping[str, Any]) -> Section:
    """Return the section of the objective check: its command, its limit, its outcome and streams."""
    goal = _goal_of(document)
    check = goal.check if goal is not None else None
    items = [
        "argv: " + inline(" ".join(check.argv) if check is not None else ""),
        "cwd: " + inline(check.cwd if check is not None else None),
        "timeoutMs: " + inline(check.timeoutMs if check is not None else None),
    ]
    guard = _effective_receipt(document, "guard")
    entries = _check_entries(guard, "ticket-check") if guard is not None else ()
    if entries:
        entry = entries[-1]
        items.append("outcome: " + inline(entry.get("status")))
        items.append(detail_row("recorded output", _text(entry.get("detail"))))
    return Section("check", "## objective check", tuple(items))


def _reviews_section(document: Mapping[str, Any], items_bytes: int) -> Section:
    """Return the section of the sealed review, its gate, its hash and every severity count."""
    review = document["review"]
    counts = review["counts"]
    items = [
        "rounds sealed: " + inline(document["attempts"].get("review")),
        "sealed review: round " + inline(review.get("round")),
        "verdict: " + inline(review.get("verdict")),
        "gate: " + inline(review.get("gate")),
        "head: " + inline(review.get("head")),
        "objective: " + inline(review.get("objective")),
        "items.json sha256: " + inline(review.get("itemsSha256")),
        "items.json bytes: " + inline(items_bytes),
        "counts: "
        + ", ".join(name + "=" + _text(counts.get(name)) for name in SEVERITIES),
    ]
    return Section("reviews", "## review rounds", tuple(items))


def _pending_section(document: Mapping[str, Any]) -> Optional[Section]:
    """Return the section of the findings a blocked gate holds, each marked pending or repaired."""
    review = document["review"]
    if review.get("gate") != "blocked":
        return None
    raw = review.get("findings")
    findings = tuple(row for row in raw if _is_record(row)) if isinstance(raw, list) else ()
    fix = _sealed_attempt(document, "fix")
    repaired = fix is not None and bool(fix.get("commitReceipt"))
    status = "repaired" if repaired else "pending"
    items = [
        "pending findings: " + _text(0 if repaired else len(findings)),
        "repaired findings: " + _text(len(findings) if repaired else 0),
    ]
    if not findings:
        items.append("none")
    for finding in findings:
        items.append(
            detail_row(
                "- round "
                + inline(finding.get("round"))
                + " "
                + inline(finding.get("id"))
                + " "
                + inline(finding.get("severity"))
                + " "
                + inline(finding.get("location"))
                + " ["
                + status
                + "]",
                finding.get("title"),
            )
        )
    return Section("pending", "## blocking findings", tuple(items))


def _repairs_section(document: Mapping[str, Any]) -> Section:
    """Return the section of the single repair cycle and of the direct fix, each one or `none (0)`."""
    repair = _sealed_attempt(document, "repair")
    fix = _sealed_attempt(document, "fix")
    items: List[str] = []
    if _first_advancing(document, "repair-open", 1) is None:
        items.append("repair 1: none (0)")
    else:
        for requested, label in (
            ("repair-open", "opened"),
            ("repair-start", "started"),
            ("repair-record", "recorded"),
        ):
            found = _first_advancing(document, requested, 1)
            items.append(
                "repair 1 "
                + label
                + ": "
                + (
                    "revision " + _text(found.get("revision"))
                    if found is not None
                    else "not recorded"
                )
            )
        if repair is not None:
            reports = repair.get("reportSha256s")
            paths = repair.get("paths")
            items.append("repair 1 plan sha256: " + inline(repair.get("planSha256")))
            items.append("repair 1 manifest sha256: " + inline(repair.get("manifestSha256")))
            items.append(
                "repair 1 reports: "
                + inline(", ".join(reports) if isinstance(reports, list) and reports else "none")
            )
            items.append(
                "repair 1 paths: "
                + inline(", ".join(paths) if isinstance(paths, list) and paths else "none")
            )
        else:
            items.append("repair 1 evidence: not recorded")
    started = _first_advancing(document, "fix-start")
    if started is None:
        items.append("direct fix: none (0)")
    else:
        items.append("direct fix started: revision " + _text(started.get("revision")))
        if fix is not None:
            paths = fix.get("paths")
            items.append("direct fix manifest sha256: " + inline(fix.get("manifestSha256")))
            items.append(
                "direct fix paths: "
                + inline(", ".join(paths) if isinstance(paths, list) and paths else "none")
            )
        else:
            items.append("direct fix evidence: not recorded")
    return Section("repairs", "## repairs", tuple(items))


def _model_line(decision: Mapping[str, Any]) -> str:
    """Return the model a decision shows: the real one only for the endpoint source."""
    source = decision.get("source")
    if source == "endpoint":
        model = decision.get("model")
        if isinstance(model, str) and model != "":
            return "model: " + inline(model)
        return "model: not recorded (endpoint)"
    return "model: not recorded (response-file)"


def _decision_item(index: int, receipt: Mapping[str, Any]) -> str:
    """Return one decision as one item of the section, the fields the white list keeps."""
    decision = receipt["decision"]
    lines = [
        "decision "
        + str(index)
        + " ("
        + inline(receipt.get("requested"))
        + ", revision "
        + _text(receipt.get("revision"))
        + "):",
        "  source: " + inline(decision.get("source")),
        "  " + _model_line(decision),
        "  pass: " + inline(decision.get("pass")),
        "  threshold: " + inline(decision.get("threshold")),
    ]
    votes = decision.get("votes") if _is_record(decision.get("votes")) else {}
    for question in sorted(votes):
        vote = votes[question] if _is_record(votes[question]) else {}
        lines.append(
            "  question "
            + inline(question)
            + ": label "
            + inline(vote.get("label"))
            + ", probability "
            + inline(vote.get("probability"))
        )
    lines.append("  requestSha256: " + inline(decision.get("requestSha256")))
    lines.append("  responseSha256: " + inline(decision.get("responseSha256")))
    if not votes:
        lines.append("  question ids: none")
    return "\n".join(lines)


def _decisions_section(document: Mapping[str, Any]) -> Section:
    """Return the section of the decision seat, without the decisions of the open-pr operation."""
    items: List[str] = []
    index = 0
    for receipt in _receipts_of(document, *SEAT_DECISION_COMMANDS):
        decision = receipt.get("decision")
        if not _is_record(decision):
            continue
        if _operation_kind(receipt) == "open-pr":
            continue
        index += 1
        items.append(_decision_item(index, receipt))
    return Section("decisions", "## decisions", tuple(items))


def _final_section(document: Mapping[str, Any]) -> Section:
    """Return the section of the final verification receipt and its guard."""
    receipt = _effective_receipt(document, "verify")
    guard = _guard_of(receipt) if receipt is not None else None
    items = [
        "verification receipt: "
        + _text(receipt.get("revision") if receipt else None)
        + ", outcome: "
        + inline(_text(receipt.get("outcome")) if receipt else "none")
        + ", code: "
        + inline(_text(receipt.get("code")) if receipt else "none")
    ]
    if guard is not None:
        items.append(
            "verification guard: "
            + inline(guard.get("status"))
            + " ("
            + inline(guard.get("name"))
            + ")"
        )
        items.extend(_check_rows(_checks_of(guard)))
    return Section("final", "## final verification", tuple(items))


def _verdict_section(document: Mapping[str, Any]) -> Section:
    """Return the section that states the verdict the run closed with."""
    items = [
        "verdict: " + inline(document.get("verdict")),
        "state: " + inline(document.get("state")),
    ]
    return Section("verdict", "## verdict", tuple(items))


def _sections(document: Mapping[str, Any], items_bytes: int) -> Tuple[Section, ...]:
    """Return the sections of the body, in their fixed order, the blocking findings one when it blocks."""
    sections = (
        _header(document),
        _baseline_section(document),
        _guards_section(document),
        _check_section(document),
        _reviews_section(document, items_bytes),
        _pending_section(document),
        _repairs_section(document),
        _decisions_section(document),
        _final_section(document),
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
    items_bytes = len(evidence.artifactsBySha256[document["review"]["itemsSha256"]])
    sections = _sections(document, items_bytes)
    complete = "\n\n".join(render_section(section) for section in sections)
    evidence_sha256 = sha256_hex(complete)
    rendered = [
        cut_section(section, budgets.get(section.name, PR_BODY_MAX_BYTES))
        for section in sections
    ]
    binding = "## binding\n\nevidenceSha256: " + evidence_sha256
    body = "\n\n".join(rendered) + "\n\n" + binding + "\n"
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
