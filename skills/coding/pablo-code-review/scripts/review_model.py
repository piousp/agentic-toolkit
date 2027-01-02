"""Pure logic of a pull request review: the diff's files, path normalization and candidate groups."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from report_parsers import NO_LOCATION, SCALE, Location, Record, Severity

SOURCE_RANK = {"code-qa": 1, "code-reviewer": 2, "tests-reviewer": 3, "det": 4}
MERGE_SCHEMA = "pablo-code-review/merge/v1"
MERGE_KEYS = {"schema", "decisions"}
DECISION_KEYS = {"group", "items", "reason"}
DECISION_SHAPE = '{"group": <string>, "items": [[<record key>, ...], ...], "reason": <string>}'
INTERPRETATION_SCHEMA = "pablo-code-review/interpretation/v2"
COMMENTS_SCHEMA = "pablo-code-review/comments/v1"
COMMENT_KINDS = ("inline", "review", "issue")
EXCERPT_LIMIT = 120
UNGROUPED = {"GAP", "FYI"}
UNDEMOTED = {"QUESTION", "GAP", "FYI"}
DIFF_HEADER = re.compile(r'diff --git "?a/(?P<old>.+?)"? (?P<newquote>"?)b/(?P<new>.+?)(?P=newquote)?')
QUOTED_ESCAPES = {"a": b"\a", "b": b"\b", "f": b"\f", "n": b"\n", "r": b"\r", "t": b"\t", "v": b"\v", "\\": b"\\", '"': b'"'}
OCTAL_ESCAPE = re.compile(r"[0-7]{1,3}")


@dataclass(frozen=True)
class DiffFile:
    path: str
    status: str


def unquoted(path: str, quoted: bool) -> str:
    """The path of a `diff --git` field, its C-style escapes decoded when git quoted it; a quoted path whose escape cannot be read comes back as it is."""
    if not quoted:
        return path
    decoded = bytearray()
    index = 0
    while index < len(path):
        char = path[index]
        index += 1
        if char != "\\":
            decoded += char.encode("utf-8", "surrogateescape")
            continue
        octal = OCTAL_ESCAPE.match(path, index)
        if octal and int(octal[0], 8) <= 0xFF:
            decoded.append(int(octal[0], 8))
            index = octal.end()
        elif path[index:index + 1] in QUOTED_ESCAPES:
            decoded += QUOTED_ESCAPES[path[index]]
            index += 1
        else:
            return path
    return decoded.decode("utf-8", "surrogateescape")


def changed_file(block: str) -> DiffFile:
    """Return the path and status one `diff --git` block reports."""
    lines = block.splitlines()
    header = DIFF_HEADER.fullmatch(lines[0])
    if not header:
        raise ValueError(f"cannot read the file name in: {lines[0]}")
    path, status = unquoted(header["new"], bool(header["newquote"])), "modified"
    for line in lines[1:]:
        if line.startswith(("@@", "Binary files", "GIT binary patch")):
            break
        if line.startswith("new file mode"):
            status = "added"
        elif line.startswith("deleted file mode"):
            status = "deleted"
        elif line.startswith("rename to "):
            target = line[len("rename to "):].strip('"')
            path, status = unquoted(target, line.endswith('"')), "renamed"
    return DiffFile(path, status)


def diff_files(text: str) -> tuple[DiffFile, ...]:
    """Return the changed files of a unified diff, sorted by path."""
    blocks = re.split(r"^(?=diff --git )", text, flags=re.MULTILINE)[1:]
    return tuple(sorted((changed_file(block) for block in blocks), key=lambda changed: changed.path))


def resolve_path(cited: str, paths: tuple[str, ...]) -> str | None:
    """The diff path a cited path names, or None when the diff holds no such path."""
    if cited in paths:
        return cited
    matches = [path for path in paths if path.endswith(f"/{cited}")]
    return matches[0] if len(matches) == 1 else None


def normalize_record(record: Record, paths: tuple[str, ...]) -> Record:
    cited = [where.path.removeprefix("./") for where in record.locations]
    resolved = [resolve_path(path, paths) for path in cited]
    locations = tuple(replace(where, path=found or path) for where, path, found in zip(record.locations, cited, resolved))
    outside = bool(resolved) and not any(resolved) and record.severity not in UNDEMOTED
    if outside:
        return replace(record, locations=locations, severity="QUESTION", demoted_from=record.severity)
    return replace(record, locations=locations)


def normalize(records: tuple[Record, ...], files: tuple[DiffFile, ...]) -> tuple[Record, ...]:
    """Resolve every cited path against the diff's files; a finding wholly outside the diff becomes a question."""
    paths = tuple(changed.path for changed in files)
    return tuple(normalize_record(record, paths) for record in records)


@dataclass(frozen=True)
class Group:
    group: str
    members: tuple[Record, ...]


def position_key(record: Record) -> tuple[int, str, int, int, int]:
    """The ordering of records without severity: located first, then path, start, end, source."""
    if not record.locations:
        return (1, "", 0, 0, SOURCE_RANK[record.source])
    where = record.locations[0]
    return (0, where.path, where.start or 0, where.end or 0, SOURCE_RANK[record.source])


def ordered(records: tuple[Record, ...]) -> tuple[Record, ...]:
    """Sort by position_key; the order the records came in breaks the ties."""
    return tuple(record for _, record in sorted(enumerate(records), key=lambda pair: (position_key(pair[1]), pair[0])))


def overlap(first: Location, second: Location) -> bool:
    if first.path != second.path:
        return False
    if first.start is None or second.start is None:
        return first.start is None and second.start is None
    return first.start <= second.end and second.start <= first.end


def linked(first: Record, second: Record) -> bool:
    return first.source != second.source and not {first.severity, second.severity} & UNGROUPED and any(
        overlap(one, other) for one in first.locations for other in second.locations
    )


def candidate_groups(records: tuple[Record, ...]) -> tuple[Group, ...]:
    """Connected components of two or more records of different agents whose locations overlap, numbered by their first member."""
    records = ordered(records)
    component = list(range(len(records)))

    def root(index: int) -> int:
        while component[index] != index:
            index = component[index]
        return index

    for first in range(len(records)):
        for second in range(first + 1, len(records)):
            if linked(records[first], records[second]):
                component[root(second)] = root(first)
    members: dict[int, list[Record]] = {}
    for index, record in enumerate(records):
        members.setdefault(root(index), []).append(record)
    found = [group for group in members.values() if len(group) > 1]
    return tuple(Group(f"g{number}", tuple(group)) for number, group in enumerate(found, start=1))


def record_of(doc: dict) -> Record:
    """Rebuild a Record from its records.json form."""
    return Record(
        **{**doc, "locations": tuple(Location(**where) for where in doc["locations"]), "fields": tuple(tuple(field) for field in doc["fields"])}
    )


def group_of(doc: dict) -> Group:
    return Group(doc["group"], tuple(record_of(member) for member in doc["members"]))


@dataclass(frozen=True)
class Item:
    id: str
    severity: str
    title: str
    location: str
    locations: tuple[Location, ...]
    sources: tuple[str, ...]
    members: tuple[Record, ...]
    demoted_from: str | None
    merge_reason: str | None
    raised_from: str | None = None


def display(where: Location) -> str:
    if where.start is None:
        return where.path
    if where.start == where.end:
        return f"{where.path}:{where.start}"
    return f"{where.path}:{where.start}-{where.end}"


def lead_of(members: tuple[Record, ...]) -> Record:
    """The member whose title and primary location the item takes: highest severity, then source rank."""
    return min(members, key=lambda record: (Severity[record.severity].rank, SOURCE_RANK[record.source]))


def converged(members: tuple[Record, ...]) -> tuple[str, str | None]:
    """The severity of an item and the severity it rose from: it climbs one tier per distinct agent beyond the first, from the
    lead's severity, capped at BLOCK; only the severities of the scale count, so a question, a gap or a note never lifts it."""
    lead = lead_of(members).severity
    if lead not in SCALE:
        return lead, None
    agents = {record.source for record in members if record.severity in SCALE}
    climbed = SCALE[max(0, SCALE.index(lead) - (len(agents) - 1))]
    return climbed, None if climbed == lead else lead


def make_item(members: list[Record], reason: str | None) -> Item:
    """One item from records given in report position order."""
    ordered_members = tuple(sorted(members, key=lambda record: SOURCE_RANK[record.source]))
    lead = lead_of(ordered_members)
    where = sorted({loc for record in ordered_members for loc in record.locations}, key=lambda loc: (loc.path, loc.start or 0, loc.end or 0))
    severity, raised_from = converged(ordered_members)
    return Item(
        "",
        severity,
        lead.title,
        display(lead.locations[0]) if lead.locations else NO_LOCATION,
        tuple(where),
        tuple(dict.fromkeys(record.source for record in ordered_members)),
        ordered_members,
        lead.demoted_from,
        reason,
        raised_from,
    )


class ContractError(Exception):
    """A JSON contract broken in every place the checks found, one message per violation."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def decision_problems(group: Group, subsets: list[list[str]], reason: str) -> list[str]:
    by_key = {member.key: member for member in group.members}
    prefix = f"merge.json: {group.group}: "
    listed = [key for keys in subsets for key in keys]
    problems = []
    if not reason.strip() or len(reason.splitlines()) > 1:
        problems.append(f"{prefix}reason must be one non-empty line")
    for number, keys in enumerate(subsets, start=1):
        if not keys:
            problems.append(f"{prefix}subset {number} is empty")
        for source in sorted({by_key[key].source for key in keys if key in by_key}):
            same = [key for key in keys if key in by_key and by_key[key].source == source]
            if len(same) > 1:
                problems.append(f"{prefix}subset {number} holds more than one record of {source}: {', '.join(sorted(same))}")
    problems += [f"{prefix}{key} is not a member of {group.group}" for key in sorted(set(listed) - set(by_key))]
    problems += [f"{prefix}{key} is in no subset" for key in by_key if key not in listed]
    problems += [f"{prefix}{key} is in two subsets" for key in by_key if sum(key in keys for keys in subsets) > 1]
    return problems


def parse_merge(text: str) -> dict:
    """Read merge.json; a repeated object key makes the file ambiguous and raises ContractError."""
    repeated: list[str] = []

    def pairs(found: list[tuple[str, object]]) -> dict:
        names = [name for name, _ in found]
        repeated.extend(f'merge.json: duplicate key "{name}"' for name in sorted(set(names)) if names.count(name) > 1)
        return dict(found)

    try:
        doc = json.loads(text, object_pairs_hook=pairs)
    except json.JSONDecodeError as error:
        raise ContractError([f"merge.json: not valid JSON at line {error.lineno} column {error.colno}"]) from error
    if repeated:
        raise ContractError(sorted(repeated))
    if not isinstance(doc, dict):
        raise ContractError(["merge.json: must be a JSON object"])
    return doc


def well_formed(decision: object) -> bool:
    return (
        isinstance(decision, dict)
        and set(decision) == DECISION_KEYS
        and isinstance(decision["group"], str)
        and isinstance(decision["reason"], str)
        and isinstance(decision["items"], list)
        and all(isinstance(keys, list) and all(isinstance(key, str) for key in keys) for keys in decision["items"])
    )


def decisions_problems(groups: tuple[Group, ...], all_decisions: list) -> list[str]:
    by_name = {group.group: group for group in groups}
    problems = [f"merge.json: decisions[{number}]: must be {DECISION_SHAPE}" for number, decision in enumerate(all_decisions, start=1) if not well_formed(decision)]
    decisions = [decision for decision in all_decisions if well_formed(decision)]
    decided = [decision["group"] for decision in decisions]
    problems += [f"merge.json: {name}: unknown group" for name in sorted(set(decided) - set(by_name))]
    problems += [f"merge.json: {name}: decided twice" for name in by_name if decided.count(name) > 1]
    problems += [f"merge.json: {name}: has no decision" for name in by_name if name not in decided]
    for decision in decisions:
        if decision["group"] in by_name:
            problems += decision_problems(by_name[decision["group"]], decision["items"], decision["reason"])
    return problems


def merge_problems(groups: tuple[Group, ...], doc: dict) -> list[str]:
    problems = [f"merge.json: unknown key {key}" for key in sorted(set(doc) - MERGE_KEYS)]
    problems += [f"merge.json: missing key {key}" for key in sorted(MERGE_KEYS - set(doc))]
    if "schema" in doc and doc["schema"] != MERGE_SCHEMA:
        problems.append(f'merge.json: schema must be "{MERGE_SCHEMA}"')
    if "decisions" in doc and not isinstance(doc["decisions"], list):
        problems.append("merge.json: decisions must be a list")
    elif "decisions" in doc:
        problems += decisions_problems(groups, doc["decisions"])
    return problems


def apply_merge(records: tuple[Record, ...], groups: tuple[Group, ...], doc: dict) -> tuple[Item, ...]:
    """One item per merge subset and one per ungrouped record, in the position order of their lead."""
    problems = merge_problems(groups, doc)
    if problems:
        raise ContractError(sorted(problems))
    by_key = {record.key: record for record in records}
    grouped = {member.key for group in groups for member in group.members}
    drafts = [([by_key[key] for key in keys], decision["reason"]) for decision in doc["decisions"] for keys in decision["items"]]
    drafts += [([record], None) for record in records if record.key not in grouped]
    position = {record.key: number for number, record in enumerate(records)}
    items = [(position[lead_of(tuple(members)).key], make_item(members, reason)) for members, reason in drafts]
    return tuple(item for _, item in sorted(items, key=lambda pair: pair[0]))


def sort_key(item: Item) -> tuple[int, int, str, int, int, int]:
    lead = lead_of(item.members)
    rank = Severity[item.severity].rank
    if not lead.locations:
        return (rank, 1, "", 0, 0, SOURCE_RANK[lead.source])
    where = lead.locations[0]
    return (rank, 0, where.path, where.start or 0, where.end or 0, SOURCE_RANK[lead.source])


def number(items: tuple[Item, ...]) -> tuple[Item, ...]:
    """Sort the items and give each the id of its severity letter and its place among that letter's items."""
    seen: dict[str, int] = {}
    numbered = []
    for item in sorted(items, key=sort_key):
        letter = Severity[item.severity].letter
        seen[letter] = seen.get(letter, 0) + 1
        numbered.append(replace(item, id=f"{letter}{seen[letter]}"))
    return tuple(numbered)


def verdict(items: tuple[Item, ...], agents: dict[str, dict[str, object]] | None = None) -> tuple[str, dict[str, int]]:
    """The report verdict and the item count of every severity; FYI never moves the verdict.

    A BLOCK item is BLOCK. A HIGH item, or an agent whose own verdict is NEEDS WORK or BLOCK, is NEEDS WORK: an agent
    verdict never lifts the result above NEEDS WORK. Anything else is PASS."""
    counts = {severity.name: sum(1 for item in items if item.severity == severity.name) for severity in Severity}
    gated = bool(agents) and any(one.get("verdict") in ("NEEDS WORK", "BLOCK") for one in agents.values())
    if counts["BLOCK"]:
        return "BLOCK", counts
    return ("NEEDS WORK" if counts["HIGH"] or gated else "PASS"), counts


def nodes(files: tuple[DiffFile, ...], items: tuple[Item, ...]) -> list[dict[str, object]]:
    """One mermaid node per file the diff leaves in place, by path, with the ids of the non-FYI items located there."""
    paths = sorted(changed.path for changed in files if changed.status != "deleted")
    return [
        {
            "node": f"n{number}",
            "path": path,
            "ids": [item.id for item in items if item.severity != "FYI" and any(where.path == path for where in item.locations)],
        }
        for number, path in enumerate(paths, start=1)
    ]


def template(items: tuple[Item, ...], node_list: list[dict[str, object]], prior: list[dict[str, str]]) -> dict[str, object]:
    """The interpretation the model fills in: every key present, every value empty."""
    return {
        "schema": INTERPRETATION_SCHEMA,
        "objectives": [],
        "mermaid": {"nodes": {node["node"]: "" for node in node_list}, "edges": []},
        "items": {
            item.id: {
                "explanation": "",
                "example": None,
                "fix": None,
                "draft": None,
                "existing_comment": None,
                "no_match_reason": None,
                "candidates": [],
            }
            for item in items
            if item.severity != "FYI"
        },
        "prior": [{"id": earlier["id"], "status": "", "reason": None, "current_id": None} for earlier in prior],
    }


ROUND_KEYS = ("schema", "round", "items", "prior")
ROUND_SCHEMA = "pablo-code-review/round/v1"
ROUND_ROWS = {
    "items": {"id", "location", "severity", "title"},
    "prior": {"current_id", "id", "reason", "status", "title"},
}


def read_front_matter(text: str) -> dict:
    """The one-line JSON values of a report's front matter; a malformed block is a ValueError."""
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("no front matter")
    doc: dict = {}
    for number, line in enumerate(lines[1 : lines.index("---", 1)], start=2):
        key, _, value = line.partition(": ")
        try:
            doc[key] = json.loads(value)
        except ValueError:
            raise ValueError(f"line {number}: front matter must be `key: <one-line JSON>`") from None
    if not isinstance(doc.get("head_sha"), str) or not isinstance(doc.get("round"), int):
        raise ValueError("front matter needs a string head_sha and an integer round")
    return doc


def read_round(text: str) -> dict:
    """The machine half of a round: its item list and its prior rows, kept beside the report; a bad file is a ValueError."""
    try:
        doc = json.loads(text)
    except ValueError:
        raise ValueError("not valid JSON") from None
    if not isinstance(doc, dict) or set(doc) != set(ROUND_KEYS):
        raise ValueError(f"must be an object with exactly {', '.join(ROUND_KEYS)}")
    if doc["schema"] != ROUND_SCHEMA:
        raise ValueError(f'schema must be "{ROUND_SCHEMA}"')
    if not isinstance(doc["round"], int):
        raise ValueError("round must be an integer")
    for name, keys in ROUND_ROWS.items():
        rows = doc[name]
        if not isinstance(rows, list) or any(not isinstance(row, dict) or set(row) != keys for row in rows):
            raise ValueError(f"{name} must be a list of objects with {', '.join(sorted(keys))}")
    return doc


def round_items(round_doc: dict) -> list[dict]:
    """The items of a round under the ids the next round knows them by."""
    return [{**item, "id": f"r{round_doc['round']}:{item['id']}"} for item in round_doc["items"]]


def prior_set(round_doc: dict) -> list[dict]:
    """The prior items of the next round: this round's items, then its rows still open and not found again."""
    carried = [
        {"id": row["id"], "title": row["title"], "severity": None, "location": None}
        for row in round_doc["prior"]
        if row["status"] == "open" and row["current_id"] is None
    ]
    unique: dict[str, dict] = {}
    for row in round_items(round_doc) + carried:
        unique.setdefault(row["id"], row)
    return list(unique.values())


def status_rows(round_doc: dict) -> list[dict]:
    """The rows of the no-change table: this round's items as open, then its prior rows as they stand."""
    items = [
        {"id": item["id"], "title": item["title"], "status": "open", "reason": None, "current_id": None}
        for item in round_items(round_doc)
    ]
    return items + round_doc["prior"]


def thread_states(page: dict) -> dict[int, tuple[bool, bool]]:
    """Resolved and outdated flags per inline comment id from one reviewThreads answer; more than one page is refused."""
    threads = page["data"]["repository"]["pullRequest"]["reviewThreads"]
    if threads["pageInfo"]["hasNextPage"]:
        raise ValueError("review threads span more than one page")
    return {
        comment["databaseId"]: (thread["isResolved"], thread["isOutdated"])
        for thread in threads["nodes"]
        for comment in thread["comments"]["nodes"]
    }


def inline_status(raw: dict, states: dict[int, tuple[bool, bool]] | None) -> str:
    resolved, outdated = (states or {}).get(raw["id"], (False, False))
    if resolved:
        return "resolved"
    return "outdated" if outdated or raw.get("line") is None else "open"


def comment_doc(raw: dict, kind: str, **fields: object) -> dict:
    return {
        "id": raw["id"],
        "kind": kind,
        "author": (raw.get("user") or {}).get("login"),
        "link": raw["html_url"],
        "body": raw.get("body") or "",
        "path": None,
        "line": None,
        "original_line": None,
        "status": None,
        "in_reply_to": None,
        **fields,
    }


def comment_docs(inline: list[dict], reviews: list[dict], issues: list[dict], states: dict[int, tuple[bool, bool]] | None) -> list[dict]:
    docs = [
        comment_doc(
            raw,
            "inline",
            path=raw["path"],
            line=raw.get("line"),
            original_line=raw.get("original_line"),
            status=inline_status(raw, states),
            in_reply_to=raw.get("in_reply_to_id"),
        )
        for raw in inline
    ]
    docs += [comment_doc(raw, "review") for raw in reviews if (raw.get("body") or "").strip()]
    docs += [comment_doc(raw, "issue") for raw in issues]
    return sorted(docs, key=lambda doc: (COMMENT_KINDS.index(doc["kind"]), doc["id"]))


def related_path(cited: str, other: str) -> bool:
    """Whether two paths name the same file or kin: the same extension and one stem ends with the other at a word boundary."""
    left, right = PurePosixPath(cited), PurePosixPath(other)
    if left.suffix.lower() != right.suffix.lower():
        return False
    short, long = sorted((left.stem, right.stem), key=len)
    if not short or not long.lower().endswith(short.lower()):
        return False
    cut = len(long) - len(short)
    return cut == 0 or long[cut - 1] in "_-." or long[cut].isupper()


def candidates(comments: list[dict], items: list[dict]) -> dict[str, list[int]]:
    """Per item other than FYI, the ids of the comments that may already say it: inline ones on its path or a related path, and every review and issue comment."""
    return {
        item["id"]: sorted(
            c["id"]
            for c in comments
            if c["kind"] != "inline" or any(related_path(c["path"], where["path"]) for where in item["locations"])
        )
        for item in items
        if item["severity"] != "FYI"
    }


def candidate_ids(comments_doc: dict, item_id: str) -> list[int]:
    """The candidate comment ids of one item; none unless the comments were checked."""
    if comments_doc["status"] != "checked":
        return []
    return comments_doc.get("candidates", {}).get(item_id, [])


def excerpt(body: str) -> str:
    """The body on one line, cut to the excerpt limit."""
    line = " ".join(body.split())
    return line if len(line) <= EXCERPT_LIMIT else line[: EXCERPT_LIMIT - 3] + "..."


def candidate_entries(comments_doc: dict, item_id: str) -> list[dict]:
    """What the model needs to compare one item with its candidate comments, by ascending id."""
    by_id = {c["id"]: c for c in comments_doc["comments"]}
    return [
        {
            "id": comment["id"],
            "author": comment["author"],
            "path": comment["path"],
            "line": comment["line"] if comment["line"] is not None else comment["original_line"],
            "excerpt": excerpt(comment["body"]),
        }
        for comment in (by_id[found] for found in sorted(candidate_ids(comments_doc, item_id)))
    ]


def with_candidates(template_doc: dict, comments_doc: dict) -> dict:
    """The template with each item's candidates set from the comments; nothing else changes."""
    return {
        **template_doc,
        "items": {
            name: {**entry, "candidates": candidate_ids(comments_doc, name)}
            for name, entry in template_doc["items"].items()
        },
    }


def comments_doc(inline: list[dict], reviews: list[dict], issues: list[dict], states: dict[int, tuple[bool, bool]] | None, items: list[dict]) -> dict:
    docs = comment_docs(inline, reviews, issues, states)
    return {
        "schema": COMMENTS_SCHEMA,
        "status": "checked",
        "reason": None,
        "resolved_state": states is not None,
        "comments": docs,
        "candidates": candidates(docs, items),
    }


def unchecked_comments_doc(reason: str) -> dict:
    return {
        "schema": COMMENTS_SCHEMA,
        "status": "not_checked",
        "reason": reason,
        "resolved_state": False,
        "comments": [],
        "candidates": {},
    }
