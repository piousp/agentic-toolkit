#!/usr/bin/env python3
"""Record the state of one refactor cycle in a session artifact directory.

The machine is one of `none`, `freeze`, `detect`, `select`, `plan`. It lives in
`<artifacts-dir>/refactor-state.json`, and a directory without that file holds a
machine that never started: its state is `none`.

Usage:
  refactor_machine.py <artifacts-dir> status
  refactor_machine.py <artifacts-dir> freeze --mode diff --diff-spec <spec> --diff-file <path> --conventions <path>

Exit codes: 0 accepted, 1 guard violated, 2 invocation or environment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

STATE_FILE = "refactor-state.json"
PREFIX = "refactor-machine: "
FACTS = ("test_framework", "test_layout_naming", "source_layout_naming", "full_suite_command")
CANDIDATE_ID = re.compile(r"RF-\d+\Z")
CANDIDATE_PRIORITIES = ("P1", "P2", "P3")
DISPOSITIONS = ("dispatched", "deferred")
FINDING_HEADING = re.compile(r"####\s+(?:\[(?P<id>[^\]]*)\]\s*)?(?P<title>.*)\Z")
EVIDENCE_BULLET = "- Evidence:"
DISPOSITION_HEADER = ("Candidate", "Category", "Priority", "Disposition")


class Guard(Exception):
    """A violated guard: the message it prints and the exit code it earns."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def read_state(artifacts: Path) -> dict[str, object]:
    """Return the recorded machine; a directory without the file holds `none`."""
    path = artifacts / STATE_FILE
    if not path.exists():
        return {"state": "none"}
    return json.loads(path.read_text(encoding="utf-8"))


def digest(data: bytes) -> str:
    """Return the sha256 of the bytes the caller sealed."""
    return hashlib.sha256(data).hexdigest()


def read_document(path: Path) -> bytes:
    """Return the bytes of the document the caller handed in."""
    try:
        return path.read_bytes()
    except OSError as error:
        raise Guard(f"cannot read {path}", 2) from error


def as_text(data: bytes, path: Path) -> str:
    """Return the document's bytes as UTF-8 text; a document that is not text fails the environment."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise Guard(f"cannot read {path}", 2) from error


def load_conventions(path: Path) -> dict[str, object]:
    """Return the four facts the caller froze, as they arrived."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise Guard(f"cannot read {path}", 2) from error
    try:
        facts = json.loads(text)
    except ValueError as error:
        raise Guard(f"invalid JSON in {path}", 2) from error
    if not isinstance(facts, dict):
        raise Guard(f"invalid JSON in {path}", 2)
    for name in FACTS:
        fact = facts.get(name)
        if not isinstance(fact, dict) or not fact.get("value") or not fact.get("evidence"):
            raise Guard(f"conventions is missing the fact: {name}", 1)
    return facts


def area_manifest(targets: list[str]) -> str:
    """Return one `<digest>  <path>` line per tracked file under the targets."""
    command = ["git", "ls-files", "--full-name", "-z", "--", *targets]
    try:
        listed = subprocess.run(command, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise Guard(f"cannot list the scope: {error}", 2) from error
    paths = sorted({name for name in listed.stdout.decode("utf-8").split("\0") if name})
    lines = []
    for path in paths:
        try:
            data = Path(path).read_bytes()
        except OSError as error:
            raise Guard(f"cannot read {path}", 2) from error
        lines.append(f"{digest(data)}  {path}")
    return "".join(f"{line}\n" for line in lines)


def area_targets(granularity: str, targets: list[str]) -> list[str]:
    """Return the targets the caller named once each one is shown to exist."""
    for target in targets:
        path = target
        if granularity in ("function", "class"):
            if ":" not in target:
                raise Guard(f"a {granularity} selector is <path>:<symbol>, got: {target}", 1)
            path = target.split(":", 1)[0]
        if not Path(path).exists():
            raise Guard(f"selector target does not exist: {target}", 1)
    return targets


def freeze(artifacts: Path, state: dict[str, object], args: argparse.Namespace) -> int:
    """Seal the scope the caller named and record the machine as `freeze`."""
    if not artifacts.is_dir():
        raise Guard(f"not a directory: {artifacts}", 2)
    if state.get("state") != "none":
        existing = state.get("state")
        raise Guard(
            f"a machine already exists in this directory (state: {existing}); "
            f"archive {STATE_FILE} to start a new cycle",
            1,
        )
    diff_branch = bool(args.diff_spec or args.diff_file)
    area_branch = bool(args.granularity or args.target)
    if diff_branch and area_branch:
        raise Guard("the exclusion is violated: pass exactly one selector branch, diff or area", 1)
    if args.mode == "diff" and not (args.diff_spec and args.diff_file):
        raise Guard("the diff branch is --diff-spec <spec> --diff-file <path>", 1)
    if args.mode == "area" and not (args.granularity and args.target):
        raise Guard("the area branch is --granularity <granularity> --target <target>", 1)
    conventions = load_conventions(Path(args.conventions))
    if args.mode == "area":
        sealed = digest(area_manifest(area_targets(args.granularity, args.target)).encode("utf-8"))
        recorded = {
            "state": "freeze",
            "mode": "area",
            "granularity": args.granularity,
            "targets": args.target,
            "sealed": sealed,
            "conventions": conventions,
        }
    else:
        try:
            sealed = digest(Path(args.diff_file).read_bytes())
        except OSError as error:
            raise Guard(f"cannot read {args.diff_file}", 2) from error
        recorded = {
            "state": "freeze",
            "mode": "diff",
            "diff": args.diff_spec,
            "sealed": sealed,
            "conventions": conventions,
        }
    (artifacts / STATE_FILE).write_text(json.dumps(recorded, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{PREFIX}freeze ok; state: freeze; sealed: {sealed}")
    return 0


def candidate_rows(text: str) -> list[dict[str, str]]:
    """Return one row per finding heading of the block, with the evidence line it carries."""
    rows: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in text.splitlines():
        heading = FINDING_HEADING.match(line)
        if heading:
            current = {"id": heading["id"] or "", "title": heading["title"].strip(), "evidence": ""}
            rows.append(current)
            continue
        if line.startswith("## ") or line.startswith("### "):
            current = None
            continue
        if current is not None and line.strip().startswith(EVIDENCE_BULLET):
            current["evidence"] = line.strip()[len(EVIDENCE_BULLET):].strip()
    return rows


def validated_candidates(text: str) -> list[dict[str, str]]:
    """Return the candidate rows the block carries once every guard holds."""
    candidates = []
    seen: set[str] = set()
    for index, row in enumerate(candidate_rows(text)):
        name = row["id"]
        if not name:
            raise Guard(f"candidates[{index}] is missing id", 1)
        if not CANDIDATE_ID.match(name):
            raise Guard(f"candidates[{index}] carries id {name}, which is not RF-<n>", 1)
        category, separator, priority = row["title"].rpartition(":")
        category, priority = category.strip(), priority.strip()
        if not separator:
            raise Guard(f"candidates[{index}] is missing priority", 1)
        if priority not in CANDIDATE_PRIORITIES:
            raise Guard(
                f"candidates[{index}] carries priority {priority}, which is not P1, P2 or P3",
                1,
            )
        if not category:
            raise Guard(f"candidates[{index}] carries an empty category", 1)
        if not row["evidence"]:
            raise Guard(f"candidates[{index}] carries an empty evidence", 1)
        if name in seen:
            raise Guard(f"candidate id {name} appears twice", 1)
        seen.add(name)
        candidates.append(
            {"id": name, "category": category, "priority": priority, "evidence": row["evidence"]}
        )
    return candidates


def detect(artifacts: Path, state: dict[str, object], args: argparse.Namespace) -> int:
    """Seal the candidate block the caller named and record the machine as `detect`."""
    current = state.get("state")
    if current != "freeze":
        raise Guard(f"illegal transition: detect runs only from freeze, the machine is in {current}", 1)
    path = Path(args.candidates)
    data = read_document(path)
    candidates = validated_candidates(as_text(data, path))
    seal = digest(data)
    recorded = dict(state)
    recorded["state"] = "detect"
    recorded["candidates"] = candidates
    recorded["candidates_seal"] = seal
    (artifacts / STATE_FILE).write_text(json.dumps(recorded, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{PREFIX}detect ok; state: detect; candidates: {len(candidates)}; sealed: {seal}")
    return 0


def load_json(path: Path) -> object:
    """Return the document the caller handed in; a missing or broken one fails the environment."""
    try:
        return json.loads(read_document(path))
    except ValueError as error:
        raise Guard(f"invalid JSON in {path}", 2) from error


def select(artifacts: Path, state: dict[str, object], args: argparse.Namespace) -> int:
    """Record the partition the caller drew over the sealed candidate block."""
    current = state.get("state")
    if current not in ("detect", "select"):
        raise Guard(f"illegal transition: select runs only from detect or select, the machine is in {current}", 1)
    document = load_json(Path(args.selection))
    selected = document["selected"]
    not_selected = document["not_selected"]
    sealed = [row["id"] for row in state["candidates"]]
    for name in selected + not_selected:
        if name not in sealed:
            raise Guard(f"the selection names {name}, which is not in the sealed block", 1)
    both = [name for name in selected if name in not_selected]
    if both:
        raise Guard(f"{both[0]} appears in both halves of the partition", 1)
    for name in sealed:
        if name not in selected and name not in not_selected:
            raise Guard(f"the partition is incomplete: {name} is in neither half", 1)
    recorded = dict(state)
    recorded["state"] = "select"
    recorded["selection"] = {"selected": selected, "not_selected": not_selected}
    (artifacts / STATE_FILE).write_text(json.dumps(recorded, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{PREFIX}select ok; state: select; selected: {len(selected)}; not selected: {len(not_selected)}")
    return 0


def table_cells(line: str) -> list[str]:
    """Return the trimmed cells of one markdown table line, or an empty list."""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return []
    return [cell.strip() for cell in stripped.strip("|").split("|")]


def disposition_of(cell: str) -> str:
    """Return the disposition the cell opens with, or the cell when it opens with neither."""
    for name in DISPOSITIONS:
        if cell.startswith(name):
            return name
    return cell


def disposition_rows(text: str) -> list[dict[str, str]]:
    """Return the rows of the plan's candidate disposition table."""
    rows = []
    inside = False
    for line in text.splitlines():
        cells = table_cells(line)
        if tuple(cells) == DISPOSITION_HEADER:
            inside = True
            continue
        if not inside:
            continue
        if not cells:
            break
        if all(set(cell) <= set("-:") for cell in cells):
            continue
        named = dict(zip(DISPOSITION_HEADER, cells))
        rows.append(
            {
                "id": named.get("Candidate", ""),
                "category": named.get("Category", ""),
                "priority": named.get("Priority", ""),
                "disposition": disposition_of(named.get("Disposition", "")),
            }
        )
    return rows


def plan(artifacts: Path, state: dict[str, object], args: argparse.Namespace) -> int:
    """Record the disposition of every selected candidate and close the cycle."""
    current = state.get("state")
    if current != "select":
        requires = "; a registered selection is required before plan" if current == "detect" else ""
        raise Guard(f"illegal transition: plan runs only from select, the machine is in {current}{requires}", 1)
    path = Path(args.plan)
    rows = disposition_rows(as_text(read_document(path), path))
    given = [row["id"] for row in rows]
    for name in state["selection"]["selected"]:
        if name not in given:
            raise Guard(f"coverage mismatch: {name} has no disposition row", 1)
    for name in given:
        if name not in state["selection"]["selected"]:
            raise Guard(f"coverage mismatch: {name} is not a selected candidate", 1)
    sealed = {row["id"]: row for row in state["candidates"]}
    for row in rows:
        name = row["id"]
        if row["priority"] != sealed[name]["priority"]:
            raise Guard(f"coverage mismatch: {name} carries priority {row['priority']}, the sealed block says {sealed[name]['priority']}", 1)
        if row["category"] != sealed[name]["category"]:
            raise Guard(f"coverage mismatch: {name} carries category {row['category']}, the sealed block says {sealed[name]['category']}", 1)
        if row["disposition"] not in DISPOSITIONS:
            raise Guard(f"disposition for {name} is neither dispatched nor deferred", 1)
    recorded = dict(state)
    recorded["state"] = "plan"
    recorded["dispositions"] = rows
    (artifacts / STATE_FILE).write_text(json.dumps(recorded, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{PREFIX}plan ok; state: plan; dispositions: {len(rows)}; coverage: exact")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Record one refactor cycle's state.")
    parser.add_argument("artifacts", help="session artifact directory")
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="print the machine's state")
    status.add_argument("--json", action="store_true", help="print the whole machine as JSON")
    freeze_cmd = commands.add_parser("freeze", help="seal the scope and start the cycle")
    freeze_cmd.add_argument("--mode", required=True, choices=("diff", "area"))
    freeze_cmd.add_argument("--diff-spec")
    freeze_cmd.add_argument("--diff-file")
    freeze_cmd.add_argument("--conventions", required=True)
    freeze_cmd.add_argument("--granularity", choices=("function", "class", "module", "repository"))
    freeze_cmd.add_argument("--target", action="append", default=[])
    detect_cmd = commands.add_parser("detect", help="seal the candidate block and move on")
    detect_cmd.add_argument("--candidates", required=True)
    select_cmd = commands.add_parser("select", help="record the partition over the sealed block")
    select_cmd.add_argument("--selection", required=True)
    plan_cmd = commands.add_parser("plan", help="record the dispositions and close the cycle")
    plan_cmd.add_argument("--plan", required=True)
    args = parser.parse_args(argv)
    try:
        state = read_state(Path(args.artifacts))
    except (OSError, ValueError):
        print(
            f"{PREFIX}cannot parse the state file {Path(args.artifacts) / STATE_FILE}",
            file=sys.stderr,
        )
        return 2

    if args.command == "freeze":
        try:
            return freeze(Path(args.artifacts), state, args)
        except Guard as guard:
            print(f"{PREFIX}{guard}", file=sys.stderr)
            return guard.code

    if args.command == "detect":
        try:
            return detect(Path(args.artifacts), state, args)
        except Guard as guard:
            print(f"{PREFIX}{guard}", file=sys.stderr)
            return guard.code

    if args.command == "select":
        try:
            return select(Path(args.artifacts), state, args)
        except Guard as guard:
            print(f"{PREFIX}{guard}", file=sys.stderr)
            return guard.code

    if args.command == "plan":
        try:
            return plan(Path(args.artifacts), state, args)
        except Guard as guard:
            print(f"{PREFIX}{guard}", file=sys.stderr)
            return guard.code

    if args.json:
        print(json.dumps(state, indent=2, sort_keys=True))
    else:
        print(f"state: {state['state']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
