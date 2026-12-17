#!/usr/bin/env python3
"""Calibration of the severity a decision model rates, from rounds already reviewed.

Usage:
  calibrate_severity.py sheet --out DIR [--size N] [--seed S] [--state-bytes N] WORK...
  calibrate_severity.py report DIR [--change-floor P] [--block-floor P]

`sheet` writes, under DIR only, the sheet a person labels (sheet.md), the key of its rows (sheet.json) and the
request a decision model rates, in the scale order and in the reverse one (request.json, request.reversed.json).
It prints no finding text.

`report` reads the labeled sheet and the answers the decision model gave (answers.json, and answers.reversed.json
when present) and prints, as Markdown, how often the model and the agents agree with the labels, the sweep of each
floor and the floors it suggests.

Exit codes: 0 ok, 1 a file breaks its contract, 2 invocation or environment.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import code_review
import report_parsers
import review_model
import review_render
import review_severity
from code_review import Guard

PREFIX = "calibrate: "
SHEET_SCHEMA = "pablo-code-review/calibration-sheet/v1"
DEFAULT_SIZE = "40"
DEFAULT_SEED = "1"
HISTORY_LABELS = {**review_severity.STATE_LABELS, "Premises": "evidence", "Prescription": "fix", "Remedy": "fix"}
LABEL_LINE = re.compile(r"label:(.*)", re.IGNORECASE)
ROW_HEAD = re.compile(r"## (s\d+)")
CHANGE_SWEEP = tuple(round(0.40 + 0.05 * step, 2) for step in range(12))
BLOCK_SWEEP = tuple(round(0.50 + 0.05 * step, 2) for step in range(10))
BLOCK_CEILING = 0.95
INSTRUCTION = "Write one of BLOCK, HIGH, MEDIUM, LOW or NIT after `Label:`; leave it empty to skip the row."


@dataclass(frozen=True)
class Round:
    work: Path
    records: tuple[report_parsers.Record, ...]
    patch: str
    records_digest: str


@dataclass(frozen=True)
class Asked:
    question: str
    record: report_parsers.Record
    work: Path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="calibrate_severity.py", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sheet = commands.add_parser("sheet", help="write the sheet to label and the requests to rate")
    sheet.add_argument("--out", required=True)
    sheet.add_argument("--size", default=DEFAULT_SIZE)
    sheet.add_argument("--seed", default=DEFAULT_SEED)
    sheet.add_argument("--state-bytes", dest="state_bytes", default=None)
    sheet.add_argument("works", nargs="+", metavar="WORK")
    report = commands.add_parser("report", help="print the agreement of the model with the labels and the floors it suggests")
    report.add_argument("dir")
    report.add_argument("--change-floor")
    report.add_argument("--block-floor")
    return parser


def positive(text: str, name: str) -> int:
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise Guard(f"--{name} must be a positive integer", 2)
    return int(text)


def seed_of(text: str) -> int | str:
    return int(text) if text.lstrip("-").isdigit() else text


def repository_root() -> Path | None:
    """The work tree that holds this script: the nearest parent carrying a `.git`; None when the skill sits outside one."""
    for parent in Path(__file__).resolve().parents:
        if (parent / ".git").exists():
            return parent
    return None


def refuse_repository(out: Path) -> None:
    root = repository_root()
    real = Path(os.path.realpath(out))
    if root is not None and (real == root or root in real.parents):
        raise Guard(f"--out is inside the repository that holds this skill: {real}", 2)


def read_round(argument: str) -> Round:
    work = Path(os.path.abspath(argument))
    if not (work / "records.json").is_file():
        raise Guard(f"{argument}: no records.json", 2)
    if not (work / "diff.patch").is_file():
        raise Guard(f"{argument}: no diff.patch", 2)
    text = code_review.read_text(work / "records.json")
    try:
        records = tuple(review_model.record_of(doc) for doc in json.loads(text)["records"])
    except (ValueError, KeyError, TypeError) as error:
        raise Guard(f"{argument}: records.json holds no records in the Record shape", 2) from error
    return Round(work, records, code_review.read_patch(work / "diff.patch"), code_review.digest(text))


def asked_of(rounds: list[Round]) -> list[Asked]:
    """The findings the request asks about, numbered f1..fn across the rounds the way build_request numbers them."""
    found = [(round_.work, record) for round_ in rounds for record in round_.records if review_severity.rated(record)]
    return [Asked(f"f{number}", record, work) for number, (work, record) in enumerate(found, 1)]


def sample(asked: list[Asked], size: int, seed: int | str) -> list[Asked]:
    """`size` findings, one severity after another in scale order, each severity's findings shuffled by the seed."""
    rng = random.Random(seed)
    strata = []
    for name in report_parsers.SCALE:
        stratum = [one for one in asked if one.record.severity == name]
        rng.shuffle(stratum)
        strata.append(stratum)
    taken: list[Asked] = []
    while len(taken) < size and any(strata):
        for stratum in strata:
            if stratum and len(taken) < size:
                taken.append(stratum.pop(0))
    return taken


def states_of(request: dict) -> dict[str, dict]:
    return {name: state for one in request["requests"] for name, state in one["context"]["state"]["findings"].items()}


def bullet(label: str, text: str) -> str:
    return f"- {label}: " + text.replace("\n", "\n  ")


def row_text(number: int, state: dict) -> str:
    lines = [f"## s{number}", "Label:"]
    for key in review_severity.STATE_KEYS:
        if key in state and key != "diff":
            lines.append(bullet(key.replace("_", " ").capitalize(), state[key]))
    if "diff" in state:
        diff = state["diff"].split("\n")
        marker = review_render.fence_marker(diff)
        lines += [f"{marker}diff", *diff, marker]
    return "\n".join(lines)


def sheet_text(rows: list[Asked], states: dict[str, dict]) -> str:
    body = "\n\n".join(row_text(number, states[one.question]) for number, one in enumerate(rows, 1))
    return f"# Severity labels\n\n{INSTRUCTION}\n\n{body}\n"


def sheet(args: argparse.Namespace) -> int:
    size = positive(args.size, "size")
    state_bytes = positive(args.state_bytes, "state-bytes") if args.state_bytes is not None else review_severity.STATE_BYTES
    out = Path(os.path.abspath(args.out))
    refuse_repository(out)
    if (out / "sheet.md").exists():
        raise Guard(f"{out / 'sheet.md'} exists; choose another --out", 2)
    rounds = [read_round(argument) for argument in args.works]
    asked = asked_of(rounds)
    if not asked:
        raise Guard("no finding of BLOCK to NIT in the rounds given", 2)
    floors = review_severity.Floors(review_severity.CHANGE_FLOOR, review_severity.BLOCK_FLOOR)
    source = code_review.digest("".join(f"{one.records_digest}\n" for one in rounds))
    pairs = [(one.records, one.patch) for one in rounds]

    def request_of(order: tuple[str, ...]) -> dict:
        return review_severity.build_request(pairs, floors, source, state_bytes, HISTORY_LABELS, order)

    request = request_of(report_parsers.SCALE)
    reversed_request = request_of(tuple(reversed(report_parsers.SCALE)))
    rows = sorted(sample(asked, size, seed_of(args.seed)), key=lambda one: int(one.question[1:]))
    index = {
        "schema": SHEET_SCHEMA,
        "request": request["id"],
        "rows": [
            {"row": f"s{number}", "question": one.question, "key": one.record.key, "work": str(one.work), "agent": one.record.severity}
            for number, one in enumerate(rows, 1)
        ],
    }
    code_review.write_atomic(out / "request.json", review_severity.request_text(request))
    code_review.write_atomic(out / "request.reversed.json", review_severity.request_text(reversed_request))
    code_review.write_json(out / "sheet.json", index)
    code_review.write_atomic(out / "sheet.md", sheet_text(rows, states_of(request)))
    print(
        f"{PREFIX}sheet {out / 'sheet.md'}; rows: {len(rows)} of {len(asked)}; rounds: {len(rounds)}; "
        f"request {out / 'request.json'}; answers {out / 'answers.json'}; requests: {len(request['requests'])}"
    )
    print(f"{PREFIX}reversed request {out / 'request.reversed.json'}; answers {out / 'answers.reversed.json'}")
    return 0


@dataclass(frozen=True)
class Row:
    row: str
    question: str
    agent: str
    label: str | None


def read_source(directory: Path, name: str) -> str:
    path = directory / name
    if not path.is_file():
        raise Guard(f"{name} is missing", 2)
    return code_review.read_text(path)


def read_document(directory: Path, name: str) -> dict:
    try:
        doc = json.loads(read_source(directory, name))
    except ValueError as error:
        raise Guard(f"{name} cannot be read as JSON", 2) from error
    if not isinstance(doc, dict):
        raise Guard(f"{name} cannot be read: it is not a JSON object", 2)
    return doc


def sheet_labels(text: str, rows: list[str]) -> tuple[dict[str, str | None], list[str]]:
    """The label of each row of sheet.md and the problems of the file: a label that is no severity, a row missing, repeated or unknown."""
    labels: dict[str, str | None] = {}
    problems: list[str] = []
    seen: list[str] = []
    current = None
    for number, line in enumerate(text.split("\n"), 1):
        head = ROW_HEAD.fullmatch(line)
        if head:
            current = head[1]
            seen.append(current)
            continue
        found = LABEL_LINE.fullmatch(line)
        if found is None or current is None or current in labels:
            continue
        value = found[1].strip().upper()
        if value and value not in report_parsers.SCALE:
            problems.append(f"sheet.md:{number}: Label is one of {', '.join(report_parsers.SCALE)}, or empty")
        labels[current] = value or None
    for row in rows:
        if row not in seen:
            problems.append(f"sheet.md: row {row} is missing")
        elif seen.count(row) > 1:
            problems.append(f"sheet.md: row {row} appears twice")
    problems += [f"sheet.md: row {row} is not in sheet.json" for row in dict.fromkeys(seen) if row not in rows]
    return labels, problems


def read_answers(directory: Path, name: str, request: dict) -> tuple[dict | None, list[str]]:
    doc, problems = review_severity.parse_answers(read_source(directory, name), name)
    if doc is None:
        return None, problems
    return doc, review_severity.answers_problems(doc, request, name)


def decided_by_question(request: dict, answers: dict, rows: list[Row], floors: review_severity.Floors) -> dict[str, review_severity.Decision]:
    """The decision of each row's question under `floors`, keyed by question: two rounds may share a record key, never a question."""
    asked = {row.question for row in rows}
    held = {**request, "floors": {"change": floors.change, "block": floors.block}}
    held["findings"] = [{**one, "key": one["question"]} for one in request["findings"] if one["question"] in asked]
    return {one.key: one for one in review_severity.decisions(held, answers, {row.question: row.agent for row in rows})}


def top_label(decision: review_severity.Decision) -> str | None:
    """The single label with the highest probability; None when the call failed or several labels share the top."""
    if decision.probabilities is None:
        return None
    read = {label: decision.probabilities.get(label, 0) for label in report_parsers.SCALE}
    leaders = [label for label in report_parsers.SCALE if read[label] == max(read.values())]
    return leaders[0] if len(leaders) == 1 else None


def table(head: list[str], body: list[list[object]]) -> list[str]:
    return [
        "| " + " | ".join(head) + " |",
        "|" + "---|" * len(head),
        *("| " + " | ".join(str(cell) for cell in line) + " |" for line in body),
    ]


def agreement_lines(labeled: list[Row], decided: dict[str, review_severity.Decision]) -> list[str]:
    Outcome = review_severity.Outcome
    body = []
    for name in (*report_parsers.SCALE, None):
        rows = [row for row in labeled if name is None or row.label == name]
        body.append(
            [
                name or "All",
                len(rows),
                sum(row.agent == row.label for row in rows),
                sum(decided[row.question].decided == row.label for row in rows),
                sum(top_label(decided[row.question]) == row.label for row in rows),
                sum(decided[row.question].outcome in (Outcome.TIE, Outcome.BELOW_FLOOR) for row in rows),
                sum(decided[row.question].outcome is Outcome.FAILED for row in rows),
            ]
        )
    return table(["Label", "Labeled", "Agents agree", "Model agrees", "Model top agrees", "Abstained", "Failed"], body)


def confusion_lines(title: str, labeled: list[Row], given: dict[str, str]) -> list[str]:
    body = [
        [name, *(sum(row.label == name and given[row.question] == column for row in labeled) for column in report_parsers.SCALE)]
        for name in report_parsers.SCALE
    ]
    return table([f"Label \\ {title}", *report_parsers.SCALE], body)


def change_sweep(labeled: list[Row], request: dict, answers: dict, floors: review_severity.Floors) -> list[tuple[float, list[int]]]:
    """Per swept change floor, with the block floor at least as high: agreements, changes, fixed, broke, net."""
    swept = []
    for floor in CHANGE_SWEEP:
        decided = decided_by_question(request, answers, labeled, review_severity.Floors(floor, max(floors.block, floor)))
        changed = [row for row in labeled if decided[row.question].decided != row.agent]
        fixed = sum(decided[row.question].decided == row.label and row.agent != row.label for row in labeled)
        broke = sum(decided[row.question].decided != row.label and row.agent == row.label for row in labeled)
        agrees = sum(decided[row.question].decided == row.label for row in labeled)
        swept.append((floor, [agrees, len(changed), fixed, broke, fixed - broke]))
    return swept


def raises_at(labeled: list[Row], request: dict, answers: dict, floors: review_severity.Floors) -> list[int]:
    """Findings raised to BLOCK against the agents under `floors`, and how many of them the labels back (right) or not (wrong)."""
    decided = decided_by_question(request, answers, labeled, floors)
    raised = [row for row in labeled if decided[row.question].decided == "BLOCK" and row.agent != "BLOCK"]
    right = sum(row.label == "BLOCK" for row in raised)
    return [len(raised), right, len(raised) - right]


def suggested_line(swept: list[tuple[float, list[int]]], raises: dict[float, list[int]], floors: review_severity.Floors, labeled: list[Row], current: list[int]) -> str:
    best = max(counts[4] for _, counts in swept)
    if best <= 0:
        return f"{PREFIX}suggested floors: none; the model does not beat the agents on {len(labeled)} labels"
    change = max(floor for floor, counts in swept if counts[4] == best)
    block = floors.block
    if current[2] > 0:
        block = min((floor for floor in BLOCK_SWEEP if floor > floors.block and raises[floor][2] == 0), default=BLOCK_CEILING)
    return f"{PREFIX}suggested floors: change {change:.2f}, block {max(block, change):.2f}; net {best} against the agents on {len(labeled)} labels"


def floors_of(args: argparse.Namespace, request: dict) -> review_severity.Floors:
    recorded = request.get("floors")
    if not isinstance(recorded, dict) or set(recorded) != {"change", "block"}:
        raise Guard("request.json cannot be read: floors are not a change and block pair", 2)
    floors = review_severity.Floors(
        code_review.floor_of(args.change_floor, recorded["change"]), code_review.floor_of(args.block_floor, recorded["block"])
    )
    problems = review_severity.floors_problems(floors)
    if problems:
        raise Guard(problems[0], 2)
    return floors


def order_lines(request: dict, answers: dict, reversed_request: dict, reversed_answers: dict, rows: list[Row], floors: review_severity.Floors) -> tuple[list[str], str]:
    Outcome = review_severity.Outcome
    normal = decided_by_question(request, answers, rows, floors)
    flipped = decided_by_question(reversed_request, reversed_answers, rows, floors)
    both = [
        row.question
        for row in rows
        if row.question in normal and row.question in flipped
        and Outcome.FAILED not in (normal[row.question].outcome, flipped[row.question].outcome)
    ]
    changed = sum(normal[name].decided != flipped[name].decided for name in both)
    section = ["## Order sensitivity", *table(["Rows with answers in both", "Rows that change severity"], [[len(both), changed]])]
    return section, f"{PREFIX}order sensitivity: {changed} of {len(both)} rows change severity when the options are reversed"


def report(args: argparse.Namespace) -> int:
    directory = Path(args.dir)
    index = read_document(directory, "sheet.json")
    sheet_text_ = read_source(directory, "sheet.md")
    request = read_document(directory, "request.json")
    floors = floors_of(args, request)
    answers, problems = read_answers(directory, "answers.json", request)
    reversed_pair = None
    if (directory / "answers.reversed.json").is_file():
        reversed_request = read_document(directory, "request.reversed.json")
        reversed_answers, reversed_problems = read_answers(directory, "answers.reversed.json", reversed_request)
        reversed_pair = (reversed_request, reversed_answers)
        for name, doc, found in (("answers.json", answers, problems), ("answers.reversed.json", reversed_answers, reversed_problems)):
            if doc is not None and not found and doc["status"] == "no_classifier":
                raise Guard(f"{name} holds no ratings (no classifier)", 2)
        problems += reversed_problems
    elif answers is not None and not problems and answers["status"] == "no_classifier":
        raise Guard("answers.json holds no ratings (no classifier)", 2)
    listed = index.get("rows", [])
    labels, sheet_problems = sheet_labels(sheet_text_, [one["row"] for one in listed])
    asked = {one["question"] for one in request["findings"]}
    sheet_problems += [f"sheet.json: row {one['row']} asks {one['question']}, which request.json does not hold" for one in listed if one["question"] not in asked]
    if sheet_problems or problems:
        raise Guard(f"\n{PREFIX}".join(sheet_problems + problems), 1)
    rows = [Row(one["row"], one["question"], one["agent"], labels.get(one["row"])) for one in listed]
    labeled = [row for row in rows if row.label is not None]
    decided = decided_by_question(request, answers, labeled, floors)
    swept = change_sweep(labeled, request, answers, floors)
    raises = {
        floor: raises_at(labeled, request, answers, review_severity.Floors(floors.change, floor)) for floor in BLOCK_SWEEP
    }
    current = raises_at(labeled, request, answers, floors)
    lines = [
        "# Severity calibration",
        f"- Labeled: {len(labeled)} of {len(rows)} rows (unlabeled: {len(rows) - len(labeled)})",
        f"- Floors: change {floors.change:.2f}, block {floors.block:.2f}",
        "",
        "## Agreement by label",
        *agreement_lines(labeled, decided),
        "",
        "## Agents against the labels",
        *confusion_lines("Agents", labeled, {row.question: row.agent for row in labeled}),
        "",
        "## Model against the labels",
        *confusion_lines("Model", labeled, {row.question: decided[row.question].decided for row in labeled}),
        "",
        f"## Change floor sweep (block floor {floors.block:.2f}, or the change floor when higher)",
        *table(["Floor", "Model agrees", "Changes", "Fixed", "Broke", "Net"], [[f"{floor:.2f}", *counts] for floor, counts in swept]),
        "",
        f"## Block floor sweep (change floor {floors.change:.2f})",
        *table(["Floor", "Raises to BLOCK", "Right", "Wrong"], [[f"{floor:.2f}", *raises[floor]] for floor in BLOCK_SWEEP]),
        "",
    ]
    closing = [suggested_line(swept, raises, floors, labeled, current)]
    if reversed_pair is not None:
        section, line = order_lines(request, answers, *reversed_pair, rows, floors)
        lines += [*section, ""]
        closing.append(line)
    print("\n".join([*lines, *closing]))
    return 0


COMMANDS = {"sheet": sheet, "report": report}


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except Guard as guard:
        print(f"{PREFIX}{guard}", file=sys.stderr)
        return guard.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
