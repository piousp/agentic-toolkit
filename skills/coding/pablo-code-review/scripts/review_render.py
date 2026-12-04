"""Validation of interpretation.json and of the mermaid block, and the rendering of the report. Pure functions, no I/O."""

from __future__ import annotations

import json
import re

from report_parsers import NO_LOCATION, Location, Severity, parse_location
from review_model import DIFF_HEADER, unquoted

FILE = "interpretation.json"
EM_DASH = "\u2014"
MAX_WORDS = 42
SCHEMA = "pablo-code-review/interpretation/v1"
ITEM_KEYS = {"explanation", "example", "fix", "draft", "existing_comment"}
PRIOR_KEYS = {"id", "status", "reason", "current_id"}
EDGE_FIELDS = ("from", "to", "label")
MERMAID_KEYS = ("nodes", "edges")
PRIOR_STATUSES = ("open", "resolved", "outdated")
TOP_KEYS = {"schema", "objectives", "mermaid", "items", "prior"}
FLOWCHART = "flowchart TD"
LADDER = (("BLOCK", "HIGH", "GAP"), ("MEDIUM",), ("LOW", "NIT"))
TIERS = tuple(severity.name for severity in Severity if severity.name != "FYI")
FIX_SHAPE = "must be null or one fenced code block: the opening line, some lines, the closing fence"
NODE_LINE = re.compile(r'  (?P<node>n\d+)\["(?:[^"\n]|#quot;)+"\]')
EDGE_LINE = re.compile(r"  (?P<from>n\d+) -->(?:\|[A-Za-z0-9 .,:/_()+=?!'-]{1,40}\|)? (?P<to>n\d+)")
NODE_LABEL = re.compile(r"[A-Za-z0-9 .,:/_()+=?!'-]{1,60}")
EDGE_LABEL = re.compile(r"[A-Za-z0-9 .,:/_()+=?!'-]{1,40}")
EDGE_LABEL_RULE = "1-40 characters from A-Za-z0-9 .,:/_()+=?!'-"
NODE_LABEL_RULE = "1-60 characters from A-Za-z0-9 .,:/_()+=?!'-"
ANCHOR = "a fenced code block needs an item with exactly one location that carries a line"
SHAPE = "must be one line of prose, optionally followed by one fenced code block and nothing else"
INLINE_CODE = re.compile(r"`[^`\n]*`")
FENCED_BLOCK = re.compile(r"```.*?```", re.DOTALL)
COUNT_WORDS = (
    ("BLOCK", "block"),
    ("HIGH", "high"),
    ("MEDIUM", "medium"),
    ("LOW", "low"),
    ("NIT", "nit"),
    ("GAP", "gap"),
    ("QUESTION", "question"),
)
class RenderError(Exception):
    """The report cannot be written: the violations it would carry."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


DIFF_NEW = re.compile(r'^\+\+\+ (?P<quote>"?)b/(?P<path>.+?)(?P=quote)$')
DIFF_OLD = re.compile(r'^--- (?P<quote>"?)a/(?P<path>.+?)(?P=quote)$')
SURROGATE = re.compile("[\udc80-\udcff]")
DEV_NULL_OLD = "--- /dev/null"
DEV_NULL_NEW = "+++ /dev/null"
HUNK_HEAD = re.compile(r"^@@ -(?P<old>\d+)(?:,\d+)? \+(?P<new>\d+)(?:,\d+)? @@")
FENCE_INFO = re.compile(r"[A-Za-z0-9+#._-]{1,12}")
NODE_BUDGET = 80

STATUS_WORD = {"review": "review", "issue": "comment"}
HEDGE = re.compile(
    r"\b(?:maybe|perhaps|possibly|might|probably|not\s+sure|i\s+think|i\s+wonder|seems|it\s+looks\s+like)\b", re.IGNORECASE
)


def parse_interpretation(text: str) -> tuple[object, list[str]]:
    """Read interpretation.json; a repeated key or a syntax error makes the file ambiguous and is a violation."""
    repeated: list[str] = []

    def pairs(found: list[tuple[str, object]]) -> dict:
        names = [name for name, _ in found]
        repeated.extend(f'{FILE}: $: duplicate key "{name}"' for name in sorted(set(names)) if names.count(name) > 1)
        return dict(found)

    try:
        doc = json.loads(text, object_pairs_hook=pairs)
    except json.JSONDecodeError as error:
        return None, [f"{FILE}: $: not valid JSON at line {error.lineno} column {error.colno}"]
    return doc, sorted(repeated)


def validate_interpretation(
    doc: dict, items_doc: dict, nodes: list[dict], prior: list[dict], comments: dict | None
) -> list[str]:
    """Every violation of the interpretation contract, sorted, one `interpretation.json: <path>: <problem>` each."""
    if not isinstance(doc, dict):
        return [f"{FILE}: $: must be an object"]
    problems = [f'{FILE}: $: missing key "{key}"' for key in sorted(TOP_KEYS - set(doc))]
    problems += [f'{FILE}: $: unknown key "{key}"' for key in sorted(set(doc) - TOP_KEYS)]
    if problems:
        return problems
    if doc["schema"] != SCHEMA:
        problems.append(f'{FILE}: schema: must be "{SCHEMA}"')
    if not isinstance(doc["objectives"], list) or not doc["objectives"]:
        problems.append(f"{FILE}: objectives: must be a non-empty list")
    else:
        problems += [
            f"{FILE}: objectives[{index}]: must be a single non-empty line"
            for index, objective in enumerate(doc["objectives"])
            if not isinstance(objective, str) or not objective.strip() or "\n" in objective
        ]
    items = {item["id"]: item for item in items_doc["items"] if item["severity"] != "FYI"}
    expected = set(items)
    problems += mermaid_problems(doc["mermaid"], nodes)
    problems += prior_problems(doc["prior"], prior, set(items))
    if not isinstance(doc["items"], dict):
        return sorted(problems + [f"{FILE}: items: must be an object"])
    found = set(doc["items"])
    problems += [f"{FILE}: items: missing id {name}" for name in sorted(expected - found)]
    problems += [f"{FILE}: items: unknown id {name}" for name in sorted(found - expected)]
    for name in sorted(found & expected):
        problems += item_problems(name, doc["items"][name], items[name], comments)
    return sorted(problems)


def prior_problems(rows: list[dict], prior: list[dict], item_ids: set[str]) -> list[str]:
    """The violations of the status rows against the prior items of the manifest."""
    if not isinstance(rows, list):
        return [f"{FILE}: prior: must be a list"]
    problems: list[str] = []
    valid: list[tuple[int, dict]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append(f"{FILE}: prior[{index}]: must be an object")
            continue
        problems += [f'{FILE}: prior[{index}]: missing key "{key}"' for key in sorted(PRIOR_KEYS - set(row))]
        problems += [f'{FILE}: prior[{index}]: unknown key "{key}"' for key in sorted(set(row) - PRIOR_KEYS)]
        if "id" in row and not isinstance(row["id"], str):
            problems.append(f"{FILE}: prior[{index}].id: must be a string")
        elif set(row) == PRIOR_KEYS:
            valid.append((index, row))
    covered = {row["id"] for _, row in valid}
    for position, (index, row) in enumerate(valid):
        if row["id"] in {earlier["id"] for _, earlier in valid[:position]}:
            problems.append(f"{FILE}: prior: duplicate id {row['id']}")
        reason = row["reason"]
        if reason is not None and (not isinstance(reason, str) or not reason.strip() or "\n" in reason):
            problems.append(f"{FILE}: prior[{index}].reason: must be null or a single non-empty line")
        if row["status"] not in PRIOR_STATUSES:
            problems.append(f"{FILE}: prior[{index}].status: must be open, resolved or outdated")
        if row["current_id"] is not None and not isinstance(row["current_id"], str):
            problems.append(f"{FILE}: prior[{index}].current_id: must be null or a string")
        elif row["current_id"] is not None and row["status"] != "open":
            problems.append(f"{FILE}: prior[{index}].current_id: only allowed with status open")
        elif row["current_id"] is not None and row["current_id"] not in item_ids:
            problems.append(f"{FILE}: prior[{index}].current_id: must be the id of a non-FYI item")
    known = {earlier["id"] for earlier in prior}
    problems += [f"{FILE}: prior: missing id {name}" for name in sorted(known - covered)]
    problems += [f"{FILE}: prior: unknown id {name}" for name in sorted(covered - known)]
    return problems


def mermaid_problems(mermaid: dict, nodes: list[dict]) -> list[str]:
    """The violations of the node labels and edges against the nodes of the template."""
    if not isinstance(mermaid, dict):
        return [f"{FILE}: mermaid: must be an object"]
    problems: list[str] = []
    known = {node["node"] for node in nodes}
    absent = [f'{FILE}: mermaid: missing key "{key}"' for key in MERMAID_KEYS if key not in mermaid]
    if absent:
        return absent
    labels = mermaid["nodes"]
    if not isinstance(labels, dict):
        problems.append(f"{FILE}: mermaid.nodes: must be an object")
    else:
        for node, label in labels.items():
            if not isinstance(label, str) or not NODE_LABEL.fullmatch(label):
                problems.append(f"{FILE}: mermaid.nodes.{node}: label must be {NODE_LABEL_RULE}")
        problems += [f"{FILE}: mermaid.nodes: missing node {node}" for node in sorted(known - set(labels))]
        problems += [f"{FILE}: mermaid.nodes: unknown node {node}" for node in sorted(set(labels) - known)]
    edges = mermaid["edges"]
    if not isinstance(edges, list):
        problems.append(f"{FILE}: mermaid.edges: must be a list")
        edges = []
    seen: set[tuple[str, str]] = set()
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            problems.append(f"{FILE}: mermaid.edges[{index}]: must be an object")
            continue
        absent = [f'{FILE}: mermaid.edges[{index}]: missing key "{key}"' for key in EDGE_FIELDS if key not in edge]
        if absent:
            problems += absent
            continue
        wrong = [key for key in ("from", "to") if not isinstance(edge[key], str)]
        if wrong:
            problems += [f"{FILE}: mermaid.edges[{index}].{key}: must be a node id string" for key in wrong]
            continue
        pair = (edge["from"], edge["to"])
        if pair in seen:
            problems.append(f"{FILE}: mermaid.edges[{index}]: duplicate edge {pair[0]} -> {pair[1]}")
        seen.add(pair)
        if edge["label"] is not None and not (isinstance(edge["label"], str) and EDGE_LABEL.fullmatch(edge["label"])):
            problems.append(f"{FILE}: mermaid.edges[{index}].label: label must be null or {EDGE_LABEL_RULE}")
        if edge["from"] == edge["to"]:
            problems.append(f"{FILE}: mermaid.edges[{index}]: self-loop on {edge['from']}")
        problems += [
            f"{FILE}: mermaid.edges[{index}]: unknown node {end}" for end in (edge["from"], edge["to"]) if end not in known
        ]
    return problems


def item_problems(name: str, entry: dict, item: dict, comments: dict | None) -> list[str]:
    """The violations of one item's interpretation."""
    severity = item["severity"]
    if not isinstance(entry, dict):
        return [f"{FILE}: items.{name}: must be an object"]
    problems = [f'{FILE}: items.{name}: missing key "{key}"' for key in sorted(ITEM_KEYS - set(entry))]
    problems += [f'{FILE}: items.{name}: unknown key "{key}"' for key in sorted(set(entry) - ITEM_KEYS)]
    if problems:
        return problems
    explanation = entry["explanation"]
    if not isinstance(explanation, str) or not explanation.strip():
        problems.append(f"{FILE}: items.{name}.explanation: must be a non-empty string")
    else:
        if any(line.startswith("#") for line in explanation.split("\n")):
            problems.append(f'{FILE}: items.{name}.explanation: must not have a line starting with "#"')
        if "```" in explanation:
            problems.append(f"{FILE}: items.{name}.explanation: must not contain a code fence")
    example = entry["example"]
    if Severity[severity].example_required and (not isinstance(example, str) or not example.strip()):
        problems.append(f"{FILE}: items.{name}.example: must be a non-empty string for BLOCK, HIGH and MEDIUM")
    elif example is not None and not isinstance(example, str):
        problems.append(f"{FILE}: items.{name}.example: must be a string or null")
    draft = entry["draft"]
    existing = entry["existing_comment"]
    fix = entry["fix"]
    if fix is not None and (not isinstance(fix, str) or not is_one_fenced_block(fix)):
        problems.append(f"{FILE}: items.{name}.fix: {FIX_SHAPE}")
    elif severity == "GAP" and fix is None:
        problems.append(f"{FILE}: items.{name}.fix: must be a code block for GAP: the test it asks for")
    if existing is not None and (comments is None or comments["status"] != "checked"):
        problems.append(f"{FILE}: items.{name}.existing_comment: must be null when comments.json is absent or not checked")
    elif existing is not None and existing not in [c["id"] for c in comments["comments"]]:
        problems.append(f"{FILE}: items.{name}.existing_comment: comment id {existing} is not in comments.json")
    if Severity[severity].draft_required and (not isinstance(draft, str) or not draft.strip()):
        problems.append(f"{FILE}: items.{name}.draft: must be a non-empty string")
    elif not Severity[severity].draft_required and draft is not None:
        problems.append(f"{FILE}: items.{name}.draft: must be null for {severity}")
    if isinstance(draft, str):
        lines = draft.split("\n")
        if not (len(lines) == 1 and "```" not in draft) and not prose_then_block(draft):
            problems.append(f"{FILE}: items.{name}.draft: {SHAPE}")
        if len(lines) > 1 and lines[1].startswith("```") and not has_one_anchor(item["locations"]):
            problems.append(f"{FILE}: items.{name}.draft: {ANCHOR}")
        if existing is not None and not draft.startswith("+1"):
            problems.append(f'{FILE}: items.{name}.draft: must start with "+1" when existing_comment is set')
        if EM_DASH in draft:
            problems.append(f"{FILE}: items.{name}.draft: contains an em dash (U+2014)")
        prose = INLINE_CODE.sub("", FENCED_BLOCK.sub("", draft))
        words = len(prose.split())
        if words > MAX_WORDS:
            problems.append(f"{FILE}: items.{name}.draft: {words} words outside code, the limit is {MAX_WORDS}")
        found = HEDGE.findall(prose.lower())
        allowed = Severity[severity].hedges_allowed
        if len(found) > allowed:
            plural = "" if len(found) == 1 else "s"
            problems.append(
                f"{FILE}: items.{name}.draft: {len(found)} hedge{plural} found ({', '.join(found)}), {severity} allows {allowed}"
            )
    return problems


def has_one_anchor(locations: list[dict]) -> bool:
    """True when the item has exactly one location and it carries a line or a range."""
    return len(locations) == 1 and locations[0]["start"] is not None


def is_one_fenced_block(text: str) -> bool:
    """True when the text is exactly one fenced code block: the opening line, some lines, the closing fence."""
    lines = text.split("\n")
    return (
        len(lines) >= 3
        and lines[0].startswith("```")
        and "```" not in lines[0][3:]
        and lines[-1] == "```"
        and not any("```" in line for line in lines[1:-1])
    )


def prose_then_block(text: str) -> bool:
    """True when the text is one line of prose and then exactly one fenced block, and nothing else."""
    lines = text.split("\n")
    return len(lines) > 1 and "```" not in lines[0] and is_one_fenced_block("\n".join(lines[1:]))


def fence_marker(lines: list[str]) -> str:
    """A fence longer than any backtick run in the lines, so a fragment line never closes its own block."""
    longest = max((len(run) for line in lines for run in re.findall(r"`+", line)), default=0)
    return "`" * max(3, longest + 1)


def validate_mermaid(block: str) -> list[str]:
    """Every violation of the mermaid grammar in a rendered block, one `mermaid: line N: <problem>` each."""
    lines = block.split("\n")
    problems: list[str] = []
    if lines[0] != FLOWCHART:
        problems.append(f'mermaid: line 1: must be "{FLOWCHART}"')
    declared = {declaration["node"] for declaration in map(NODE_LINE.fullmatch, lines) if declaration}
    seen: set[tuple[str, str]] = set()
    for number, line in enumerate(lines[1:], start=2):
        edge = EDGE_LINE.fullmatch(line)
        if line.strip().split(" ")[0] in ("subgraph", "end"):
            problems.append(f"mermaid: line {number}: subgraph and end are not allowed")
        elif edge:
            pair = (edge["from"], edge["to"])
            problems += [f"mermaid: line {number}: node {end} is not declared" for end in pair if end not in declared]
            if pair[0] == pair[1]:
                problems.append(f"mermaid: line {number}: self-loop on {pair[0]}")
            if pair in seen:
                problems.append(f"mermaid: line {number}: duplicate edge {pair[0]} -> {pair[1]}")
            seen.add(pair)
        elif not NODE_LINE.fullmatch(line):
            problems.append(f"mermaid: line {number}: not a node line, an edge line or the flowchart line")
    return problems


def where(location: dict) -> str:
    """The display form of one location: `p:s`, `p:s-e` or `p`."""
    start, end = location["start"], location["end"]
    if start is None:
        return location["path"]
    return f"{location['path']}:{start}" if start == end else f"{location['path']}:{start}-{end}"


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def one_line(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def escape_quote(path: str) -> str:
    return path.replace('"', "#quot;")


def node_index(name: str) -> int:
    return int(name[1:])


def fence_info(path: str) -> str:
    """The info string of a fragment: the file suffix when it is a plain word, nothing otherwise."""
    suffix = path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else ""
    return suffix if FENCE_INFO.fullmatch(suffix) else ""


def diff_git_paths(line: str) -> tuple[str | None, str | None]:
    """The paths a `diff --git` line names, both None when the line does not follow the grammar."""
    header = DIFF_HEADER.fullmatch(line)
    if not header:
        return None, None
    quoted = bool(header["newquote"])
    return unquoted(header["old"], quoted), unquoted(header["new"], quoted)


def diff_paths(line: str, old_path: str | None, new_path: str | None) -> tuple[str | None, str | None] | None:
    """The paths a `---` or `+++` header leaves behind, or None when the line is not one of them."""
    if line == DEV_NULL_OLD:
        return None, new_path
    if line == DEV_NULL_NEW:
        return old_path, None
    named = DIFF_OLD.fullmatch(line) or DIFF_NEW.fullmatch(line)
    if not named:
        return None
    path = unquoted(named["path"], bool(named["quote"]))
    return (path, new_path) if line.startswith("---") else (old_path, path)


def strip_blank_ends(lines: list[str]) -> list[str]:
    """The lines without the blank ones at either end: a fragment of blank context says nothing."""
    while lines and not lines[0][1:].strip():
        lines.pop(0)
    while lines and not lines[-1][1:].strip():
        lines.pop()
    return lines


def excerpt(diff: str, location: Location) -> list[str]:
    """The diff lines of one location, markers kept: a removed line by its old number, every other by its new one."""
    start, end = location.start, location.end if location.end is not None else location.start
    if start is None:
        return []
    found: list[str] = []
    old_path = new_path = None
    old_no = new_no = 0
    counting = in_hunk = False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            old_path, new_path = diff_git_paths(line)
            counting, in_hunk = False, False
            continue
        head = HUNK_HEAD.match(line)
        if head:
            counting, in_hunk = location.path in (old_path, new_path), True
            old_no, new_no = int(head["old"]), int(head["new"])
            continue
        if not counting:
            if in_hunk:
                continue
            moved = diff_paths(line, old_path, new_path)
            if moved is not None:
                old_path, new_path = moved
            continue
        if line.startswith("-"):
            if start <= old_no <= end:
                found.append(line)
            old_no += 1
        elif line.startswith("+"):
            if start <= new_no <= end:
                found.append(line)
            new_no += 1
        elif line.startswith(" "):
            if start <= new_no <= end:
                found.append(line)
            old_no, new_no = old_no + 1, new_no + 1
    return strip_blank_ends(found)


def excerpt_block(diff: str, item: dict) -> str | None:
    """The fragment of the diff at the item's primary location, or None when the diff does not carry it."""
    try:
        location = parse_location(item["location"])
    except ValueError:
        return None
    lines = excerpt(diff, location)
    if not lines:
        return None
    marker = fence_marker(lines)
    clean = [SURROGATE.sub("\ufffd", line) for line in lines]
    return "\n".join([f"{marker}{fence_info(location.path)}"] + clean + [marker])


def shown_severities(items: list[dict], wanted: set[str] | None) -> set[str]:
    """The severities the report shows: the first ladder tier the round holds, plus what `--show` adds."""
    present = {item["severity"] for item in items if item["severity"] != "FYI"}
    shown: set[str] = set()
    for tier in LADDER:
        if present & set(tier):
            shown = present & set(tier)
            break
    return shown if wanted is None else shown | (present & wanted)


def not_shown_block(hidden: list[dict]) -> str | None:
    """The closing reminder: each severity the report left out, its ids and what to ask for it."""
    if not hidden:
        return None
    lines = ["## Not shown", "Items outside the tiers this report shows by default. Ask for any of them:"]
    for severity in sorted({item["severity"] for item in hidden}, key=lambda name: Severity[name].rank):
        ids = [item["id"] for item in hidden if item["severity"] == severity]
        plural = "s" if len(ids) > 1 else ""
        lines.append(f'- {severity}: {len(ids)} item{plural} ({", ".join(ids)}); ask "show the {severity} items"')
    return "\n".join(lines)


def short_paths(paths: list[str]) -> dict[str, str]:
    """Each path's display name: the file name, with the directory only where two files share that name."""
    bases: dict[str, int] = {}
    for path in paths:
        bases[path.rsplit("/", 1)[-1]] = bases.get(path.rsplit("/", 1)[-1], 0) + 1
    names: dict[str, str] = {}
    for path in paths:
        base = path.rsplit("/", 1)[-1]
        if bases[base] == 1:
            names[path] = base
            continue
        parent = path.rsplit("/", 1)[0] if "/" in path else ""
        names[path] = f"{parent.rsplit('/', 1)[-1]}/{base}" if parent else base
    return names


def node_text(name: str, label: str, ids: list[str]) -> str:
    """One node's text, kept inside the budget the diagram can draw: the ids go first, then the label is cut."""
    text = f"{escape_quote(name)}: {label}"
    marked = f" ({', '.join(ids)})" if ids else ""
    if len(text) + len(marked) <= NODE_BUDGET:
        return text + marked
    if len(text) <= NODE_BUDGET:
        return text
    return text[: NODE_BUDGET - 3].rstrip(" ,:") + "..."


def mermaid_block(nodes: list[dict], mermaid: dict) -> str:
    """The flowchart lines: one node per file, then the edges by node index."""
    lines = [FLOWCHART]
    names = short_paths([node["path"] for node in nodes])
    for node in nodes:
        text = node_text(names[node["path"]], mermaid["nodes"][node["node"]], node["ids"])
        lines.append(f'  {node["node"]}["{text}"]')
    for edge in sorted(mermaid["edges"], key=lambda edge: (node_index(edge["from"]), node_index(edge["to"]))):
        arrow = "-->" if edge["label"] is None else f"-->|{edge['label']}|"
        lines.append(f"  {edge['from']} {arrow} {edge['to']}")
    return "\n".join(lines)


def summary_lines(manifest: dict, items_doc: dict) -> list[str]:
    """The lines a round carries on its own: its number, its verdict with the counts and the three agents."""
    head = manifest["head_sha"]
    counts = items_doc["counts"]
    tally = ", ".join(f"{counts[name]} {word}" for name, word in COUNT_WORDS)
    agents = items_doc["agents"]
    lines = [
        f"- Round: r{manifest['round']} (head {head[:7]})",
        f"- Verdict: {items_doc['verdict']} ({tally}; FYI not counted: {counts['FYI']})",
        f"- Agents: code-reviewer {agents['code-reviewer']['verdict']}, code-qa {agents['code-qa']['verdict']}, "
        f"refactor-planner {agents['refactor-planner']['summary']}",
    ]
    if manifest["worktree_head"] is not None and manifest["worktree_head"] != head:
        lines.append(f"- Working tree: {manifest['worktree_head'][:7]}, not the reviewed head {head[:7]}")
    return lines


def header_block(manifest: dict, items_doc: dict, interpretation: dict, comments: dict | None) -> str:
    """The header of the published report: the lines of the round, then what the judgment added."""
    lines = summary_lines(manifest, items_doc)
    if comments is not None and comments["status"] == "not_checked":
        lines.append(f"- Existing comments: not checked ({comments['reason']})")
    lines.append("- Objectives:")
    lines += [f"  {number}. {objective}" for number, objective in enumerate(interpretation["objectives"], start=1)]
    return "\n".join(lines)


def report_order(items_doc: dict) -> list[dict]:
    """The items in report order: by severity, then by id."""
    return sorted(items_doc["items"], key=lambda item: (Severity[item["severity"]].rank, int(item["id"][1:])))


def fyi_block(items: list[dict]) -> str | None:
    """The FYI list of a round, or None when the round holds none."""
    fyi = [item for item in items if item["severity"] == "FYI"]
    if not fyi:
        return None
    lines = ["### FYI (not counted)"]
    lines += [f"- {item['id']} {item['location']}: {item['title']} ({', '.join(item['sources'])})" for item in fyi]
    return "\n".join(lines)


def prior_findings_table(prior: list[dict]) -> str:
    """The prior items of the manifest without their status: this mode reads no interpretation."""
    lines = ["| Prior item | Title | Severity | Location |", "|---|---|---|---|"]
    for row in prior:
        severity = cell(row["severity"] or NO_LOCATION)
        lines.append(f"| {cell(row['id'])} | {cell(row['title'])} | {severity} | {cell(row['location'] or NO_LOCATION)} |")
    return "\n".join(lines)


def prior_rows(manifest: dict, interpretation: dict) -> list[dict]:
    """One row per prior item of the manifest, in manifest order, with the status the interpretation gave it."""
    status = {row["id"]: row for row in interpretation["prior"]}
    return [
        {
            "current_id": status[earlier["id"]]["current_id"],
            "id": earlier["id"],
            "reason": status[earlier["id"]]["reason"],
            "status": status[earlier["id"]]["status"],
            "title": earlier["title"],
        }
        for earlier in manifest["prior"]
    ]


def prior_table(rows: list[dict]) -> str:
    """The status table: one row per prior item with its status, reason and the id it has now."""
    lines = ["| Prior item | Title | Status |", "|---|---|---|"]
    for row in rows:
        state = row["status"] + (f": {row['reason']}" if row["reason"] else "")
        state += f" (now {row['current_id']})" if row["current_id"] else ""
        lines.append(f"| {cell(row['id'])} | {cell(row['title'])} | {cell(state)} |")
    return "\n".join(lines)


def prior_block(rows: list[dict]) -> str:
    return f"## Prior rounds\n{prior_table(rows)}"


def findings_block(listed: list[dict]) -> str:
    if not listed:
        return "## Findings\nNo findings."
    lines = ["## Findings", "| ID | Severity | Location | Sources | Title |", "|---|---|---|---|---|"]
    for item in listed:
        extra = len(item["locations"]) - 1
        location = item["location"] + (f" (+{extra})" if extra > 0 else "")
        lines.append(
            f"| {item['id']} | {item['severity']} | {cell(location)} | {cell(', '.join(item['sources']))} | {cell(item['title'])} |"
        )
    return "\n".join(lines)


def already_raised(comment: dict) -> str:
    status = comment["status"] or STATUS_WORD.get(comment["kind"], "comment")
    return f"Already raised by {comment['author']} ({comment['link']}, {status})"


def draft_block(draft: str) -> str:
    first, *rest = draft.split("\n")
    return "\n".join([f"> Draft comment: {first}"] + [("> " + line).rstrip() for line in rest])


def item_head(item: dict) -> list[str]:
    """The heading of one item and the lines under it: its sources, its locations and its demotion."""
    sources = "; ".join(f"{member['source']} {member['ref']} ({member['agent_severity']})" for member in item["members"])
    lines = [f"### {item['id']} {item['severity']} {item['location']}: {item['title']}", f"Sources: {sources}"]
    if len(item["locations"]) > 1:
        lines.append("Locations: " + ", ".join(where(location) for location in item["locations"]))
    if item["demoted_from"]:
        lines.append(f"Outside the diff: reported as {item['demoted_from']}")
    return lines


def member_blocks(item: dict) -> list[str]:
    """One block per member that carries fields: the member, then each field as its label and its text."""
    return [
        "\n".join([f"**{member['source']} {member['ref']}**"] + [f"- {label}: {text}" for label, text in member["fields"]])
        for member in item["members"]
        if member["fields"]
    ]


def explanation_blocks(item: dict, entry: dict, comments: dict | None, diff: str) -> list[str]:
    """The blocks of one item's explanation, in report order: the synthesis, never the members' fields again."""
    blocks = ["\n".join(item_head(item))]
    fragment = excerpt_block(diff, item)
    if fragment:
        blocks.append(fragment)
    blocks.append(entry["explanation"])
    if entry["example"] is not None:
        blocks.append(f"Example: {entry['example']}")
    if entry["fix"] is not None:
        blocks.append("Suggested fix:\n" + entry["fix"])
    if entry["existing_comment"] is not None:
        blocks.append(already_raised(next(c for c in comments["comments"] if c["id"] == entry["existing_comment"])))
    if entry["draft"] is not None:
        blocks.append(draft_block(entry["draft"]))
    return blocks


def render_added(
    manifest: dict, items_doc: dict, interpretation: dict, comments: dict | None, diff: str, added: set[str]
) -> str:
    """The part of a report a later request brings in: the rows, the explanations and the Not shown list that follows."""
    items = report_order(items_doc)
    listed = [item for item in items if item["severity"] in added]
    shown = shown_severities(items, added)
    hidden = [item for item in items if item["severity"] != "FYI" and item["severity"] not in shown]
    blocks = [f"## Added: {', '.join(sorted(added, key=lambda name: Severity[name].rank))}"]
    blocks.append(findings_block(listed).replace("## Findings", "", 1).lstrip("\n") if listed else "No items in the tiers added.")
    explained = [explanation_blocks(item, interpretation["items"][item["id"]], comments, diff) for item in listed]
    blocks += [block for group in explained for block in group]
    tail = not_shown_block(hidden)
    if tail:
        blocks.append(tail)
    return "\n\n".join(blocks) + "\n"


def round_document(manifest: dict, items_doc: dict, interpretation: dict) -> dict:
    """The machine half of a round: every non-FYI item, never only the tiers shown, and the prior status rows."""
    return {
        "schema": "pablo-code-review/round/v1",
        "round": manifest["round"],
        "items": [
            {"id": item["id"], "location": item["location"], "severity": item["severity"], "title": item["title"]}
            for item in report_order(items_doc)
            if item["severity"] != "FYI"
        ],
        "prior": prior_rows(manifest, interpretation),
    }


def front_matter(rows: list[tuple[str, object]]) -> str:
    """The front matter block: one `key: <one-line JSON>` line per row."""
    return "\n".join(["---"] + [f"{key}: {one_line(value)}" for key, value in rows] + ["---"])


def render_findings(manifest: dict, items_doc: dict) -> str:
    """The mechanical report of one round, from the manifest and the items alone."""
    items = report_order(items_doc)
    listed = [item for item in items if item["severity"] != "FYI"]
    front = [
        ("skill", "pablo-code-review"),
        ("target", manifest["target"]["text"]),
        ("round", manifest["round"]),
        ("head_sha", manifest["head_sha"]),
        ("verdict", items_doc["verdict"]),
    ]
    blocks = [front_matter(front), f"# Code review findings: {manifest['target']['text']}"]
    blocks.append("\n".join(summary_lines(manifest, items_doc)))
    blocks.append(findings_block(listed))
    fyi = fyi_block(items)
    if fyi:
        blocks.append(fyi)
    detail = []
    for item in listed:
        lines = item_head(item)
        if item["merge_reason"]:
            lines.append(f"Merge reason: {item['merge_reason']}")
        detail += ["\n".join(lines)] + member_blocks(item)
    if detail:
        detail[0] = "## Detail\n" + detail[0]
        blocks += detail
    if manifest["prior"]:
        blocks.append("## Prior rounds\n" + prior_findings_table(manifest["prior"]))
    return "\n\n".join(blocks) + "\n"


def render_report(
    manifest: dict, items_doc: dict, interpretation: dict, comments: dict | None, diff: str = "", show: set[str] | None = None
) -> str:
    """The report text for one round; the interpretation is already validated, and `show` widens the tiers shown."""
    items = report_order(items_doc)
    shown = shown_severities(items, show)
    listed = [item for item in items if item["severity"] in shown]
    hidden = [item for item in items if item["severity"] != "FYI" and item["severity"] not in shown]
    rows = prior_rows(manifest, interpretation)
    front = [
        ("skill", "pablo-code-review"),
        ("target", manifest["target"]["text"]),
        ("round", manifest["round"]),
        ("head_sha", manifest["head_sha"]),
        ("verdict", items_doc["verdict"]),
        ("prior", rows),
    ]
    blocks = [front_matter(front)]
    blocks.append(f"# PR review: {manifest['target']['text']}")
    blocks.append(header_block(manifest, items_doc, interpretation, comments))
    if rows:
        blocks.append(prior_block(rows))
    flow = mermaid_block(items_doc["nodes"], interpretation["mermaid"])
    problems = validate_mermaid(flow)
    if problems:
        raise RenderError(problems)
    blocks.append("\n".join(["## Flow", "```mermaid", flow, "```"]))
    blocks.append(findings_block(listed))
    fyi = fyi_block(items)
    if fyi:
        blocks.append(fyi)
    explained = [explanation_blocks(item, interpretation["items"][item["id"]], comments, diff) for item in listed]
    if explained:
        explained[0][0] = "## Explanation\n" + explained[0][0]
    blocks += [block for group in explained for block in group]
    tail = not_shown_block(hidden)
    if tail:
        blocks.append(tail)
    return "\n\n".join(blocks) + "\n"
