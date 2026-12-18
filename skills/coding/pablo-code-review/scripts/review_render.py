"""Validation of interpretation.json, of the mermaid block and of the postit selection, and the rendering of the report
and of its page. Pure functions, no I/O."""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import quote

from report_parsers import NO_LOCATION, SCALE, Location, Severity, parse_location
from review_model import DIFF_HEADER, INTERPRETATION_SCHEMA, candidate_ids, unquoted

FILE = "interpretation.json"
EM_DASH = "\u2014"
MAX_WORDS = 42
SCHEMA = INTERPRETATION_SCHEMA
ITEM_KEYS = {"explanation", "example", "fix", "draft", "existing_comment", "no_match_reason"}
OPTIONAL_ITEM_KEYS = {"candidates"}
PRIOR_KEYS = {"id", "status", "reason", "current_id"}
EDGE_FIELDS = ("from", "to", "label")
MERMAID_KEYS = ("nodes", "edges")
PRIOR_STATUSES = ("open", "resolved", "outdated")
TOP_KEYS = {"schema", "objectives", "mermaid", "items", "prior"}
POSTIT_SCHEMA = "pablo-code-review/postit/v3"
SELECTION_FILE = "selection.json"
SELECTION_KEYS = {"schema", "target", "round", "head_sha", "report", "event", "body", "comments"}
REVIEW_EVENTS = ("COMMENT", "APPROVE", "REQUEST_CHANGES")
SUGGESTION_FENCE = re.compile(
    r"^ {0,3}(?:`{3,}|~{3,})[ \t]*suggestion(?=[\s:]|$)[^\r\n]*\r?$", re.MULTILINE | re.IGNORECASE
)
SELECTION_COMMENT_KEYS = {"id", "severity", "path", "start", "end", "edited", "draft"}
SELECTION_HINTS = {
    "target": "the target of the manifest",
    "round": "the round of the manifest",
    "head_sha": "the head of the manifest",
    "report": "the report of the round",
}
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
MARKED_VERSION = "18.4.0"
MARKED_URL = f"https://cdn.jsdelivr.net/npm/marked@{MARKED_VERSION}/lib/marked.umd.min.js"
MARKED_SRI = "sha384-vUaRGFVkFr7ghgFFXA20LIKbnOaZrNCljqd6HicD59YWjoGgJ6OaDtqar9i3ZFao"
MERMAID_VERSION = "12.4.1"
MERMAID_URL = f"https://cdn.jsdelivr.net/npm/mermaid@{MERMAID_VERSION}/dist/mermaid.min.js"
MERMAID_SRI = "sha384-z0cuOi4jvuyyFKlaE/uufTDT1IuX+FasUgwIYWcQpTQbzihEruzZs4waB7YMxREO"
HLJS_VERSION = "11.12.0"
HLJS_BASE = f"https://cdn.jsdelivr.net/npm/@highlightjs/cdn-assets@{HLJS_VERSION}"
HLJS_URL = f"{HLJS_BASE}/highlight.min.js"
HLJS_SRI = "sha384-wjfDDhOPPdjtva8vWBhWeVprSpmxisEu5aYT3q1JyACqXpdKpo3PWZTMVq24MBix"
# Languages the common build lacks and the team writes: Scala (MDOM, MDOD), Groovy (Jenkins), .properties.
# The official build has no HCL or Terraform grammar, so those fences stay plain text.
HLJS_LANGUAGES = (
    ("scala", "sha384-VG8NRHHYMlILj7B8QIlb/1n4TKGng3TJrMaQMl9nzBwjaDyItiwrn73r4C5UKCIa"),
    ("groovy", "sha384-T3pAOCMtlhvbttiHMLES5r/LSOZUGYphLrWRjZt+2XskLDHrwjQQzJShJanN1D2Q"),
    ("properties", "sha384-xHbFPM8P0rCZ1js6aFBqwyDdUMK35/FEbVS6ZSdPtDjssqs17QJ2/M9kWJJUbm3D"),
)
HLJS_THEMES = (
    ("light", "github", "sha384-eFTL69TLRZTkNfYZOLM+G04821K1qZao/4QLJbet1pP4tcF+fdXq/9CdqAbWRl/L"),
    ("dark", "github-dark", "sha384-wH75j6z1lH97ZOpMOInqhgKzFkAInZPPSPlZpYKYTOqsaizPvhQZmAtLcPKXpLyH"),
)
HLJS_MEDIA = {"light": "not all and (prefers-color-scheme: dark)", "dark": "(prefers-color-scheme: dark)"}
BASE_STYLES = (
    ("https://cdn.jsdelivr.net/npm/normalize.css@8.0.1/normalize.css", "sha384-M86HUGbBFILBBZ9ykMAbT3nVb0+2C7yZlF8X2CiKNpDOQjKroMJqIeGZ/Le8N2Qp"),
    ("https://cdn.jsdelivr.net/npm/typebase.css@0.5.1/typebase.css", "sha384-cgqQOkyyP4Uv1tdSyIPy2Q3MXyZ3QnM67YwjXuZAoDgVo7cXpaC+4+6OYp0welTx"),
    ("https://cdn.jsdelivr.net/npm/purecss@3.1.0/build/pure-min.css", "sha384-kj0X2NG2KHBie8Tq8fH1kxnyWM9XsXQpq7XdwbKmFKjwwaXGKBlB2Klu3VOltSFx"),
)
BASE_STYLE_LINKS = "\n".join(
    f'<link rel="stylesheet" href="{url}" integrity="{sri}" crossorigin="anonymous">' for url, sri in BASE_STYLES
)
FENCE_LINE = re.compile(r"^(`{3,})(.*)$")
FALLBACK_INFO = "text"
DIVIDER = "---"
FYI_HEADING = "### FYI (not counted)"
REPORT_SECTIONS = {"code-reviewer": "Code-review", "code-qa": "Code-QA", "tests-reviewer": "Test-review"}
CONVERGENT_SECTION = "Convergent"
SECTION_ORDER = (CONVERGENT_SECTION, *REPORT_SECTIONS.values())
TABLE_HEAD = "| ID | Severity | Location | Sources | Title |"
TABLE_RULE = "|---|---|---|---|---|"
REPORT_TITLE = "PR review"
HTML_LINK_TEXT = "Open the interactive version (HTML)"
HTML_LINK_LINE = re.compile(r"## \[" + re.escape(HTML_LINK_TEXT) + r"\]\(\./[^()\s]+\.html\)")
FINDINGS_TITLE = "Code review findings"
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
HEDGE_TERMS = (
    "maybe",
    "perhaps",
    "possibly",
    "might",
    "probably",
    "potentially",
    "likely",
    "unlikely",
    "apparently",
    "seem",
    "seems",
    "it seems",
    "appear",
    "appears",
    "it appears",
    "looks like",
    "it looks like",
    "unclear",
    "not sure",
    "not certain",
    "i think",
    "i suspect",
    "i believe",
    "i wonder",
    "as far as i can tell",
    "if i understand correctly",
    "unless i am missing something",
)
HEDGE = re.compile(
    r"\b(?:"
    + "|".join(
        r"\s+".join(re.escape(word) for word in term.split())
        for term in sorted(HEDGE_TERMS, key=len, reverse=True)
    )
    + r")\b",
    re.IGNORECASE,
)


def parse_document(label: str, text: str) -> tuple[object, list[str]]:
    """Read one JSON document of a round; a repeated key or a syntax error makes the file ambiguous and is a violation."""
    repeated: list[str] = []

    def pairs(found: list[tuple[str, object]]) -> dict:
        names = [name for name, _ in found]
        repeated.extend(f'{label}: $: duplicate key "{name}"' for name in sorted(set(names)) if names.count(name) > 1)
        return dict(found)

    try:
        doc = json.loads(text, object_pairs_hook=pairs)
    except json.JSONDecodeError as error:
        return None, [f"{label}: $: not valid JSON at line {error.lineno} column {error.colno}"]
    return doc, sorted(repeated)


def parse_interpretation(text: str) -> tuple[object, list[str]]:
    """Read interpretation.json; a repeated key or a syntax error makes the file ambiguous and is a violation."""
    return parse_document(FILE, text)


def parse_selection(text: str, label: str = SELECTION_FILE) -> tuple[object, list[str]]:
    """Read a selection file; a repeated key or a syntax error makes the file ambiguous and is a violation."""
    return parse_document(label, text)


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
    problems += [f'{FILE}: items.{name}: unknown key "{key}"' for key in sorted(set(entry) - ITEM_KEYS - OPTIONAL_ITEM_KEYS)]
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
    problems += reason_problems(name, entry["no_match_reason"], existing, comments)
    trouble = draft_problem(severity, draft)
    if trouble:
        problems.append(f"{FILE}: items.{name}.draft: {trouble}")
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


def reason_problems(name: str, reason: object, existing: object, comments: dict | None) -> list[str]:
    """The violations of the decision an item takes about the comments already on the pull request."""
    path = f"{FILE}: items.{name}.no_match_reason"
    if reason is not None and not (isinstance(reason, str) and reason.strip() and "\n" not in reason):
        return [f"{path}: must be null or a single non-empty line"]
    if reason is not None and existing is not None:
        return [f"{path}: must be null when existing_comment is set"]
    if reason is None and existing is None and comments is not None and comments["status"] == "checked":
        count = len(candidate_ids(comments, name))
        if count:
            plural = "" if count == 1 else "s"
            rule = "must be a single non-empty line when existing_comment is null"
            return [f"{path}: {rule} and the item has {count} candidate comment{plural}"]
    return []


def draft_problem(severity: str, draft: object) -> str:
    """Why the draft of one item at this severity is not one the report may carry, empty when it is."""
    policy = Severity[severity]
    if policy.draft_required:
        return "" if isinstance(draft, str) and draft.strip() else "must be a non-empty string"
    if draft is None:
        return ""
    if not policy.draft_allowed:
        return f"must be null for {severity}"
    return "" if isinstance(draft, str) and draft.strip() else "must be null or a non-empty string"


def has_one_anchor(locations: list[dict]) -> bool:
    """True when the item has exactly one location and it carries a line or a range."""
    return len(locations) == 1 and locations[0]["start"] is not None


def postit_eligible(manifest: dict, item: dict, entry: dict | None) -> bool:
    """True when one item of a round can become a review comment on the pull request: a pull request target, a judged
    item and a severity other than FYI. The draft, a comment already raised and the locations of the item decide nothing."""
    return manifest["target"]["kind"] == "pr" and entry is not None and item["severity"] != "FYI"


def postit_payload(manifest: dict, items_doc: dict, interpretation: dict) -> dict:
    """The document a selection file holds: every eligible item of the round, in report order, with its draft."""
    comments = []
    for item in report_order(items_doc):
        entry = interpretation["items"].get(item["id"])
        if not postit_eligible(manifest, item, entry):
            continue
        comments.append(
            {
                "id": item["id"],
                "severity": item["severity"],
                **comment_location(item["locations"]),
                "edited": False,
                "draft": entry["draft"],
            }
        )
    return {
        "schema": POSTIT_SCHEMA,
        "target": manifest["target"]["text"],
        "round": manifest["round"],
        "head_sha": manifest["head_sha"],
        "report": f"{manifest['slug']}-r{manifest['round']}.md",
        "event": "COMMENT",
        "body": "",
        "comments": comments,
    }


def comment_location(locations: list[dict]) -> dict:
    """Where the comment of one item lands: its first location, or three nulls when it cites none or the first has no line.
    A comment inline needs a line, so an item without one goes out as a general comment on the pull request."""
    first = locations[0] if locations else None
    if first is None or first["start"] is None:
        return {"path": None, "start": None, "end": None}
    return {
        "path": first["path"],
        "start": first["start"],
        "end": first["end"] if first["end"] != first["start"] else None,
    }


def raised_by(manifest: dict, items_doc: dict, interpretation: dict, comments: dict | None) -> dict[str, str | None]:
    """The login that already raised the comment of each item of a pull request round that found one, by item id; None
    when the comment carries no author. A round that admits no posting, or holds no comments, names none."""
    if manifest["target"]["kind"] != "pr" or comments is None:
        return {}
    authors = {comment["id"]: comment["author"] for comment in comments["comments"]}
    return {
        item["id"]: authors[entry["existing_comment"]]
        for item in report_order(items_doc)
        if item["severity"] != "FYI"
        for entry in [interpretation["items"][item["id"]]]
        if entry["existing_comment"] is not None
    }


def fix_code(fix: str) -> str:
    """The code of a fix without its opening and closing fence lines."""
    return "\n".join(fix.split("\n")[1:-1])


def postit_suggestions(manifest: dict, items_doc: dict, interpretation: dict) -> dict[str, str]:
    """The code a comment of the payload can offer as a suggestion, by item id in report order: the comments with a line
    and an item whose fix has code that is not blank."""
    fixes = {
        item["id"]: interpretation["items"][item["id"]]["fix"]
        for item in report_order(items_doc)
        if item["id"] in interpretation["items"]
    }
    suggestions = {}
    for comment in postit_payload(manifest, items_doc, interpretation)["comments"]:
        fix = fixes[comment["id"]]
        if comment["start"] is not None and fix is not None and fix_code(fix).strip():
            suggestions[comment["id"]] = fix_code(fix)
    return suggestions


def postit_text(payload: dict) -> str:
    """The payload as one line of compact JSON, a non-ASCII draft kept as it is written."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def validate_selection(
    doc: object, manifest: dict, items_doc: dict, interpretation: dict, label: str = SELECTION_FILE
) -> list[str]:
    """Every violation of the selection contract, sorted, one `<label>: <path>: <problem>` each."""
    if not isinstance(doc, dict):
        return [f"{label}: $: must be an object"]
    problems = [f'{label}: $: missing key "{key}"' for key in sorted(SELECTION_KEYS - set(doc))]
    problems += [f'{label}: $: unknown key "{key}"' for key in sorted(set(doc) - SELECTION_KEYS)]
    if problems:
        return problems
    payload = postit_payload(manifest, items_doc, interpretation)
    schema = payload["schema"]
    if doc["schema"] != schema:
        problems.append(f'{label}: schema: must be "{schema}"')
    for key, hint in SELECTION_HINTS.items():
        if type(doc[key]) is not type(payload[key]) or doc[key] != payload[key]:
            problems.append(f"{label}: {key}: must be {hint}: {payload[key]}")
    if not isinstance(doc["comments"], list):
        return sorted(problems + [f"{label}: comments: must be a list"])
    eligible = {comment["id"]: comment for comment in payload["comments"]}
    known = {item["id"] for item in items_doc["items"]}
    seen: set[str] = set()
    for index, entry in enumerate(doc["comments"]):
        prefix = f"{label}: comments[{index}]"
        name = entry.get("id") if isinstance(entry, dict) else None
        if isinstance(name, str) and name in seen:
            problems.append(f"{prefix}.id: repeated id {name}")
            continue
        if isinstance(name, str):
            seen.add(name)
        problems += selection_comment_problems(prefix, entry, known, eligible)
    if not problems:
        problems = review_problems(label, doc, eligible)
    return sorted(problems)


def review_problems(label: str, doc: dict, eligible: dict[str, dict]) -> list[str]:
    """The violations of the review as a whole, on a selection whose comments are already valid: the action, the body
    and what each action needs."""
    events = ", ".join(f'"{event}"' for event in REVIEW_EVENTS)
    if doc["event"] not in REVIEW_EVENTS:
        return [f"{label}: event: must be one of {events}"]
    body = doc["body"]
    if not isinstance(body, str):
        return [f"{label}: body: must be a string"]
    if SUGGESTION_FENCE.search(body):
        return [f"{label}: body: a suggestion block needs an inline comment, never the review body"]
    general = any(eligible[entry["id"]]["start"] is None for entry in doc["comments"])
    if doc["event"] == "COMMENT" and not doc["comments"] and not body.strip():
        return [f"{label}: comments: a COMMENT review needs a ticked comment or a review body"]
    if doc["event"] == "REQUEST_CHANGES" and not body.strip() and not general:
        return [f"{label}: body: a REQUEST_CHANGES review needs a review body or a general comment"]
    return []


def selection_comment_problems(prefix: str, entry: object, known: set[str], eligible: dict[str, dict]) -> list[str]:
    """The violations of one comment of a selection, its repetition left to the caller that walks the list."""
    if not isinstance(entry, dict):
        return [f"{prefix}: must be an object"]
    problems = [f'{prefix}: missing key "{key}"' for key in sorted(SELECTION_COMMENT_KEYS - set(entry))]
    problems += [f'{prefix}: unknown key "{key}"' for key in sorted(set(entry) - SELECTION_COMMENT_KEYS)]
    if problems:
        return problems
    name = entry["id"]
    if not isinstance(name, str):
        return [f"{prefix}.id: must be a string"]
    if name not in known:
        return [f"{prefix}.id: unknown id {name}"]
    if name not in eligible:
        return [f"{prefix}.id: {name} is not eligible for postit"]
    wanted = eligible[name]
    problems = [
        f"{prefix}.{key}: must be {one_line(wanted[key])}"
        for key in ("severity", "path", "start", "end")
        if entry[key] != wanted[key]
    ]
    edited = entry["edited"]
    if not isinstance(edited, bool):
        problems.append(f"{prefix}.edited: must be a boolean")
    elif not edited and entry["draft"] is None:
        problems.append(f"{prefix}.draft: {name} has no draft: the body must be a non-empty string")
    elif not edited and entry["draft"] != wanted["draft"]:
        problems.append(f"{prefix}.draft: must be the draft interpretation.json holds")
    elif edited and not (isinstance(entry["draft"], str) and entry["draft"].strip()):
        problems.append(f"{prefix}.draft: must be a non-empty string when edited is true")
    draft = entry["draft"]
    if wanted["start"] is None and isinstance(draft, str) and SUGGESTION_FENCE.search(draft):
        problems.append(f"{prefix}.draft: {name} is a general comment: a suggestion block needs a line")
    return problems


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


def cell(text: str) -> str:
    return text.replace("|", "\\|")


REMOTE_HTTP = re.compile(r"(?P<scheme>https?)://(?:[^/@\s]*@)?(?P<host>[^/@:\s]+)(?P<port>:[0-9]+)?/(?P<path>[^?#\s]+)")
REMOTE_SSH = re.compile(r"ssh://(?:[^/@\s]+@)?(?P<host>[^/@:\s]+)(?::[0-9]+)?/(?P<path>[^?#\s]+)")
REMOTE_SCP = re.compile(r"(?:[^/@:\s]+@)?(?P<host>[^/@:\s]+):(?P<path>[^/\s][^?#\s]*)")
LINK_TEXT_SPECIAL = re.compile(r"([\\`*_\[\]<>])")


def repo_path(path: str) -> str | None:
    """`org/repo` of a remote path without its `.git` and slashes; None unless it has an owner and a name."""
    path = path.strip("/")
    path = path[:-4] if path.endswith(".git") else path
    return path if "/" in path and all(path.split("/")) else None


def web_base_from_remote(remote: str) -> str | None:
    """The web URL of the repository a remote names (https, ssh:// or scp-like), without credentials; None when not derivable."""
    remote = remote.strip()
    found = REMOTE_HTTP.fullmatch(remote)
    if found and repo_path(found["path"]):
        return f"{found['scheme']}://{found['host']}{found['port'] or ''}/{repo_path(found['path'])}"
    found = REMOTE_SSH.fullmatch(remote) or REMOTE_SCP.fullmatch(remote)
    if found and repo_path(found["path"]):
        return f"https://{found['host']}/{repo_path(found['path'])}"
    return None


def manifest_web_base(manifest: dict) -> str | None:
    """The repository web URL of a round: from the pull request target, else the `web_base` prepare stored, else None."""
    target = manifest["target"]
    if target.get("kind") == "pr" and all(target.get(key) for key in ("host", "org", "repo")):
        return f"https://{target['host']}/{target['org']}/{target['repo']}"
    stored = manifest.get("web_base")
    return stored if isinstance(stored, str) and stored else None


@dataclass(frozen=True)
class Places:
    """How the report writes a location: the short name of its file, linked to the head when the repository has a web URL."""

    names: dict[str, str]
    web_base: str | None
    head: str

    def spec(self, location: Location) -> str:
        """The display form of one location: `name:s`, `name:s-e` or `name`, the name being the short one."""
        name = self.names.get(location.path, location.path)
        if location.start is None:
            return name
        return f"{name}:{location.start}" if location.start == location.end else f"{name}:{location.start}-{location.end}"

    def url(self, location: Location) -> str | None:
        if self.web_base is None:
            return None
        fragment = ""
        if location.start is not None:
            end = location.end if location.end is not None else location.start
            fragment = f"#L{location.start}" if location.start == end else f"#L{location.start}-L{end}"
        return f"{self.web_base}/blob/{self.head}/{quote(location.path, safe='/')}{fragment}"

    def link(self, location: Location) -> str:
        """The location as a Markdown link, or as plain text when the repository has no web URL."""
        url, text = self.url(location), self.spec(location)
        return text if url is None else "[" + LINK_TEXT_SPECIAL.sub(r"\\\1", text) + f"]({url})"

    def plain(self, text: str) -> str:
        """The primary location of an item as text: shortened; text that is no location (the em dash) stays as it is."""
        try:
            return self.spec(parse_location(text)) if text != NO_LOCATION else text
        except ValueError:
            return text

    def primary(self, text: str) -> str:
        """The primary location of an item as the tables show it: a link when it can be, else plain."""
        try:
            return self.link(parse_location(text)) if text != NO_LOCATION else text
        except ValueError:
            return text


def places_of(manifest: dict, items_doc: dict) -> Places:
    """The places of one round: short names over every path the report mentions, so tables, lines and diagram agree."""
    paths = [node["path"] for node in items_doc["nodes"]]
    for item in items_doc["items"]:
        paths += [location["path"] for location in item["locations"]]
        if item["location"] != NO_LOCATION:
            try:
                paths.append(parse_location(item["location"]).path)
            except ValueError:
                pass
    return Places(short_paths(sorted(set(paths))), manifest_web_base(manifest), manifest["head_sha"])


def one_line(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def escape_quote(path: str) -> str:
    return path.replace('"', "#quot;")


def node_index(name: str) -> int:
    return int(name[1:])


def fence_info(path: str) -> str:
    """The info string of a fragment: the file suffix when it is a plain word, `text` otherwise."""
    suffix = path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else ""
    return suffix if FENCE_INFO.fullmatch(suffix) else FALLBACK_INFO


def declare_fences(text: str) -> str:
    """The text with `text` on every opening fence that has no info string; closing fences and declared ones stay."""
    lines = text.split("\n")
    closer = None
    for number, line in enumerate(lines):
        found = FENCE_LINE.match(line)
        if closer is None:
            if found:
                closer = found.group(1)
                if not found.group(2).strip():
                    lines[number] = closer + FALLBACK_INFO
        elif found and not found.group(2).strip() and len(found.group(1)) >= len(closer):
            closer = None
    return "\n".join(lines)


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
    """Each path's display name: the file name, with parent directories added, one at a time, only where two paths share the name."""
    unique = list(dict.fromkeys(paths))
    depth = dict.fromkeys(unique, 1)

    def name(path: str) -> str:
        return "/".join(path.split("/")[-depth[path] :])

    while True:
        groups: dict[str, list[str]] = {}
        for path in unique:
            groups.setdefault(name(path), []).append(path)
        grown = False
        for group in (group for group in groups.values() if len(group) > 1):
            for path in group:
                if depth[path] < len(path.split("/")):
                    depth[path] += 1
                    grown = True
        if not grown:
            return {path: name(path) for path in unique}


def node_text(name: str, label: str, ids: list[str]) -> str:
    """One node's text, kept inside the budget the diagram can draw: the ids go first, then the label is cut."""
    text = f"{escape_quote(name)}: {label}"
    marked = f" ({', '.join(ids)})" if ids else ""
    if len(text) + len(marked) <= NODE_BUDGET:
        return text + marked
    if len(text) <= NODE_BUDGET:
        return text
    return text[: NODE_BUDGET - 3].rstrip(" ,:") + "..."


def mermaid_block(nodes: list[dict], mermaid: dict, names: dict[str, str]) -> str:
    """The flowchart lines: one node per file under its short name, then the edges by node index."""
    lines = [FLOWCHART]
    for node in nodes:
        text = node_text(names[node["path"]], mermaid["nodes"][node["node"]], node["ids"])
        lines.append(f'  {node["node"]}["{text}"]')
    for edge in sorted(mermaid["edges"], key=lambda edge: (node_index(edge["from"]), node_index(edge["to"]))):
        arrow = "-->" if edge["label"] is None else f"-->|{edge['label']}|"
        lines.append(f"  {edge['from']} {arrow} {edge['to']}")
    return "\n".join(lines)


def verdict_heading(items_doc: dict) -> str:
    """The first line of a report body: the verdict and the counts it rests on."""
    counts = items_doc["counts"]
    tally = ", ".join(f"{counts[name]} {word}" for name, word in COUNT_WORDS)
    return f"# Verdict: {items_doc['verdict']} ({tally}; FYI not counted: {counts['FYI']})"


def html_link_line(manifest: dict) -> str:
    """The subtitle of a published report: a relative link to the html written beside it, which has the same base name."""
    return f"## [{HTML_LINK_TEXT}](./{manifest['slug']}-r{manifest['round']}.html)"


def summary_lines(manifest: dict, items_doc: dict, title: str) -> list[str]:
    """The lines a round carries on its own: its number, what was reviewed (`title`: target) and the agents it dispatched."""
    head = manifest["head_sha"]
    agents = items_doc["agents"]
    lines = [
        f"- Round: r{manifest['round']} (head {head[:7]})",
        f"- {title}: {manifest['target']['text']}",
        f"- Agents: code-reviewer {agents['code-reviewer']['verdict']}, code-qa {agents['code-qa']['verdict']}, "
        f"tests-reviewer {agents['tests-reviewer']['verdict']}",
    ]
    if manifest["worktree_head"] is not None and manifest["worktree_head"] != head:
        lines.append(f"- Working tree: {manifest['worktree_head'][:7]}, not the reviewed head {head[:7]}")
    if "ratings" in items_doc:
        lines.append(severity_line(items_doc["ratings"]["decisions"]))
    return lines


def severity_line(decisions: list[dict]) -> str:
    """The line of a rated round: how many findings the model rated and how each decision ended."""
    count = Counter(decision["outcome"] for decision in decisions)
    abstained = count["tie"] + count["below_floor"]
    return (
        f"- Severity: rated by a decision model; {len(decisions)} findings: "
        f"{count['changed']} changed, {count['confirmed']} confirmed, {abstained} abstained, {count['failed']} failed"
    )


def rated_line(members: list[dict]) -> str | None:
    """The members the decision model moved to another level of the scale, or None when it moved none."""
    moved = [
        f"{member['source']} {member['ref']} {member['agent_severity']} -> {member['severity']}"
        for member in members
        if member["severity"] in SCALE and member["severity"] != member["agent_severity"]
    ]
    return "Rated by the decision model: " + "; ".join(moved) if moved else None


def header_block(manifest: dict, items_doc: dict, interpretation: dict, comments: dict | None) -> str:
    """The list under the verdict of the published report: the lines of the round, then what the judgment added."""
    lines = summary_lines(manifest, items_doc, REPORT_TITLE)
    if comments is not None and comments["status"] == "not_checked":
        lines.append(f"- Existing comments: not checked ({comments['reason']})")
    lines.append("- Objectives:")
    lines += [f"  {number}. {objective}" for number, objective in enumerate(interpretation["objectives"], start=1)]
    return "\n".join(lines)


def report_order(items_doc: dict) -> list[dict]:
    """The items in report order: by severity, then by id."""
    return sorted(items_doc["items"], key=lambda item: (Severity[item["severity"]].rank, int(item["id"][1:])))


def report_section(item: dict) -> str:
    """The section a finding is listed under: convergent when more than one agent marked it, else the title of its source."""
    if len(item["sources"]) > 1:
        return CONVERGENT_SECTION
    source = item["sources"][0]
    return REPORT_SECTIONS.get(source, source)


def location_cell(item: dict, places: Places) -> str:
    """The location of an item as the tables show it: the primary one as a short link, and how many more it has."""
    extra = len(item["locations"]) - 1
    return cell(places.primary(item["location"]) + (f" (+{extra})" if extra > 0 else ""))


def fyi_block(items: list[dict], places: Places) -> str | None:
    """The FYI table of a round, or None when the round holds none."""
    fyi = [item for item in items if item["severity"] == "FYI"]
    if not fyi:
        return None
    lines = [FYI_HEADING, "| ID | Location | Sources | Title |", "|---|---|---|---|"]
    for item in fyi:
        lines.append(f"| {item['id']} | {location_cell(item, places)} | {cell(', '.join(item['sources']))} | {cell(item['title'])} |")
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


def finding_rows(listed: list[dict], places: Places) -> list[str]:
    """The table rows of a set of findings, in the order it arrives."""
    return [
        f"| {item['id']} | {item['severity']} | {location_cell(item, places)} | {cell(', '.join(item['sources']))} | {cell(item['title'])} |"
        for item in listed
    ]


def findings_body(listed: list[dict], places: Places) -> str:
    """The findings tables: one per report section."""
    if not listed:
        return "No findings."
    groups: dict[str, list[dict]] = {}
    for item in listed:
        groups.setdefault(report_section(item), []).append(item)
    order = [section for section in SECTION_ORDER if section in groups] + sorted(set(groups) - set(SECTION_ORDER))
    return "\n\n".join(
        "\n".join([f"### {section}", TABLE_HEAD, TABLE_RULE] + finding_rows(groups[section], places)) for section in order
    )


def findings_block(listed: list[dict], places: Places) -> str:
    return f"## Findings\n{findings_body(listed, places)}"


def already_raised(comment: dict) -> str:
    status = comment["status"] or STATUS_WORD.get(comment["kind"], "comment")
    return f"Already raised by {comment['author']} ({comment['link']}, {status})"


def draft_block(draft: str) -> str:
    first, *rest = declare_fences(draft).split("\n")
    return "\n".join([f"> Draft comment: {first}"] + [("> " + line).rstrip() for line in rest])


def item_head(item: dict, places: Places) -> list[str]:
    """The heading of one item (its short location, no link) and the lines under it: sources, locations and demotion."""
    sources = "; ".join(f"{member['source']} {member['ref']} ({member['agent_severity']})" for member in item["members"])
    lines = [f"### {item['id']} {item['severity']} {places.plain(item['location'])}: {item['title']}", f"Sources: {sources}"]
    if len(item["locations"]) > 1:
        lines.append("Locations: " + ", ".join(places.link(Location(**location)) for location in item["locations"]))
    if item["demoted_from"]:
        lines.append(f"Outside the diff: reported as {item['demoted_from']}")
    rated = rated_line(item["members"])
    if rated:
        lines.append(rated)
    if item.get("raised_from"):
        lines.append(f"Converged: raised from {item['raised_from']}")
    return lines


def member_blocks(item: dict) -> list[str]:
    """One block per member that carries fields: the member, then each field as its label and its text."""
    return [
        "\n".join([f"**{member['source']} {member['ref']}**"] + [f"- {label}: {text}" for label, text in member["fields"]])
        for member in item["members"]
        if member["fields"]
    ]


def explanation_blocks(item: dict, entry: dict, comments: dict | None, diff: str, places: Places) -> list[str]:
    """The blocks of one item's explanation, in report order: the synthesis, never the members' fields again."""
    blocks = ["\n".join(item_head(item, places))]
    fragment = excerpt_block(diff, item)
    if fragment:
        blocks.append(fragment)
    blocks.append(entry["explanation"])
    if entry["example"] is not None:
        blocks.append(f"Example: {declare_fences(entry['example'])}")
    if entry["fix"] is not None:
        blocks.append("Suggested fix:\n" + declare_fences(entry["fix"]))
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
    places = places_of(manifest, items_doc)
    listed = [item for item in items if item["severity"] in added]
    shown = shown_severities(items, added)
    hidden = [item for item in items if item["severity"] != "FYI" and item["severity"] not in shown]
    blocks = [f"## Added: {', '.join(sorted(added, key=lambda name: Severity[name].rank))}"]
    blocks.append(findings_body(listed, places) if listed else "No items in the tiers added.")
    explained = [explanation_blocks(item, interpretation["items"][item["id"]], comments, diff, places) for item in listed]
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


def confirmations_block(rows: list[dict]) -> str | None:
    """The confirmations the round was asked about, or None when it was asked about none."""
    if not rows:
        return None
    lines = ["## Confirmations", "| Finding | Severity | Location | Title | Status |", "|---|---|---|---|---|"]
    for row in rows:
        state = row["status"] + (f": {row['reason']}" if row["reason"] else "")
        lines.append(
            f"| r{row['round']}:{row['id']} | {row['severity']} | {cell(row['location'])} | {cell(row['title'])} | {cell(state)} |"
        )
    return "\n".join(lines)


def render_findings(manifest: dict, items_doc: dict) -> str:
    """The mechanical report of one round, from the manifest and the items alone."""
    items = report_order(items_doc)
    places = places_of(manifest, items_doc)
    listed = [item for item in items if item["severity"] != "FYI"]
    front = [
        ("skill", "pablo-code-review"),
        ("target", manifest["target"]["text"]),
        ("round", manifest["round"]),
        ("head_sha", manifest["head_sha"]),
        ("verdict", items_doc["verdict"]),
    ]
    blocks = [front_matter(front), verdict_heading(items_doc)]
    blocks.append("\n".join(summary_lines(manifest, items_doc, FINDINGS_TITLE)))
    rows = finding_rows(listed, places)
    blocks.append("## Findings\n" + ("\n".join([TABLE_HEAD, TABLE_RULE] + rows) if rows else "No findings."))
    fyi = fyi_block(items, places)
    if fyi:
        blocks.append(fyi)
    confirmed = confirmations_block(items_doc["confirmations"])
    if confirmed:
        blocks.append(confirmed)
    detail = []
    for item in listed:
        lines = item_head(item, places)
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
    places = places_of(manifest, items_doc)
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
    blocks.append(verdict_heading(items_doc))
    blocks.append(html_link_line(manifest))
    blocks.append(header_block(manifest, items_doc, interpretation, comments))
    if rows:
        blocks.append(prior_block(rows))
    flow = mermaid_block(items_doc["nodes"], interpretation["mermaid"], places.names)
    problems = validate_mermaid(flow)
    if problems:
        raise RenderError(problems)
    blocks.append("\n".join(["## Flow", "```mermaid", flow, "```"]))
    blocks.append(findings_block(listed, places))
    fyi = fyi_block(items, places)
    if fyi:
        blocks.append(fyi)
    explained = [explanation_blocks(item, interpretation["items"][item["id"]], comments, diff, places) for item in listed]
    if explained:
        explained[0][0] = "## Explanation\n" + explained[0][0]
    for number, group in enumerate(explained):
        if number:
            blocks.append(DIVIDER)
        blocks += group
    tail = not_shown_block(hidden)
    if tail:
        blocks.append(tail)
    return "\n\n".join(blocks) + "\n"


def without_front_matter(report: str) -> str:
    """The report after its front matter block and the blank line that follows it."""
    lines = report.split("\n")
    close = lines.index(DIVIDER, 1)
    return "\n".join(lines[close + 1 :]).lstrip("\n")


def without_html_link(markdown: str) -> str:
    """The Markdown without the line that links to the html and the blank line after it: the page is that version."""
    lines = markdown.split("\n")
    kept: list[str] = []
    skip_blank = found = False
    for line in lines:
        if not found and HTML_LINK_LINE.fullmatch(line):
            skip_blank = found = True
            continue
        if skip_blank and line == "":
            skip_blank = False
            continue
        skip_blank = False
        kept.append(line)
    return "\n".join(kept)


def script_json(text: str) -> str:
    """A JSON string safe inside a script element: no `</script>`, no `<!--`, no raw line separators."""
    payload = json.dumps(text, ensure_ascii=False)
    for char, escaped in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")):
        payload = payload.replace(char, escaped)
    return payload


HTML_STYLE = """
:root {
  color-scheme: light dark;
  --fg: #1f2328; --bg: #ffffff; --surface: #f6f8fa; --surface-2: #eaeef2;
  --muted: #59636e; --line: #d1d9e0; --code: #f6f8fa; --accent: #0550ae;
  --s-block: #a40e26; --s-high: #953800; --s-medium: #7d4e00; --s-low: #0550ae;
  --s-nit: #57606a; --s-gap: #6639ba; --s-question: #116329; --s-fyi: #57606a;
  --fs-min: .85rem; --fs-ui: .9rem; --fs-h3: clamp(1.05rem, 1rem + .25vw, 1.2rem);
  --fs-h2: clamp(1.2rem, 1.1rem + .4vw, 1.4rem); --fs-h1: clamp(1.35rem, 1.2rem + .6vw, 1.7rem);
  --track-caps: .05em; --track-head: -.015em; --hit: 2.25rem; --box: 1.6rem;
}
@media (prefers-color-scheme: dark) {
  :root {
    --fg: #e6edf3; --bg: #0d1117; --surface: #161b22; --surface-2: #21262d;
    --muted: #9198a1; --line: #3d444d; --code: #161b22; --accent: #4493f8;
    --s-block: #ff7b72; --s-high: #ffa657; --s-medium: #d29922; --s-low: #79c0ff;
    --s-nit: #a0a8b1; --s-gap: #d2a8ff; --s-question: #56d364; --s-fyi: #a0a8b1;
  }
}
html { font-size: 112.5%; font-family: system-ui, sans-serif; }
body { margin: 0; background: var(--bg); color: var(--fg); font: 1rem/1.55 system-ui, sans-serif; }
main { width: min(100% - 2rem, 90rem); margin: 0 auto; padding: 1.5rem 0 4rem; }
@media (pointer: coarse) { body { --hit: 2.5rem; } }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
h1 { font-size: var(--fs-h1); line-height: 1.2; margin: 0 0 .5rem; }
h2 { font-size: var(--fs-h2); line-height: 1.2; margin: 1.5rem 0 .5rem; }
h3 { font-size: var(--fs-h3); line-height: 1.2; margin: 1.25rem 0 .35rem; }
h1, h2, h3 { text-wrap: balance; }
h1, h2 { letter-spacing: var(--track-head); }
p { margin: .6rem 0; max-width: 72ch; text-wrap: pretty; }
ul, ol { margin: .6rem 0; } ul li, ol li { line-height: 1.55; }
table { border-collapse: collapse; border-spacing: 0; margin: .75rem 0; display: block; overflow-x: auto; width: 100%; }
table th, table td { border: 1px solid var(--line); padding: .3rem .6rem; line-height: 1.45; text-align: left; vertical-align: top; }
th { background: var(--code); }
thead th { position: sticky; top: 0; z-index: 1; font-size: var(--fs-min); font-weight: 600; text-transform: uppercase; letter-spacing: var(--track-caps); color: var(--muted); white-space: nowrap; }
tbody tr:nth-child(even) { background: var(--surface); }
tbody tr:hover { background: var(--surface-2); }
pre, code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: max(var(--fs-min), .875em); }
pre { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: .75rem; overflow-x: auto; }
code { background: var(--surface); border-radius: 4px; padding: .1em .3em; } pre code { background: none; padding: 0; }
pre code.hljs { background: none; padding: 0; }
pre.diff { padding: .6rem .75rem; font-size: var(--fs-ui); }
.diff-line { display: block; }
.diff-plus { color: #116329; background: rgba(26, 127, 55, .12); }
.diff-minus { color: #a40e26; background: rgba(207, 34, 46, .12); }
.diff-context { color: var(--muted); }
@media (prefers-color-scheme: dark) { .diff-plus { color: #56d364; } .diff-minus { color: #ff7b72; } }
pre.mermaid { background: none; border: none; padding: 0; text-align: center; font-size: var(--fs-ui); overflow-x: auto; }
pre.mermaid svg { max-width: 100%; height: auto; }
blockquote { margin: .9rem 0; padding: .1rem 1rem; border-left: 3px solid var(--accent); border-radius: 0 6px 6px 0; background: var(--surface); color: var(--muted); }
a { color: var(--accent); }
.bar { position: sticky; top: 0; display: flex; flex-wrap: wrap; align-items: center; gap: .4rem; background: var(--bg); padding: .5rem 0; border-bottom: 1px solid var(--line); z-index: 2; }
.bar button { min-height: var(--hit); font: inherit; font-size: var(--fs-ui); padding: .1rem .7rem; border: 1px solid var(--line); border-radius: 999px; background: none; color: var(--muted); cursor: pointer; }
.bar button:hover { color: var(--fg); border-color: var(--muted); }
.bar .jump { display: inline-flex; align-items: center; box-sizing: border-box; min-height: var(--hit); font-size: var(--fs-ui); padding: .1rem .5rem; text-decoration: none; }
.postit-bar { position: fixed; right: 1rem; bottom: 1rem; z-index: 3; display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; padding: .45rem .6rem; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; box-shadow: 0 6px 20px rgba(0, 0, 0, .16); }
.postit-bar button { min-height: var(--hit); font: inherit; font-size: var(--fs-ui); padding: .25rem .9rem; border: 1px solid var(--line); border-radius: 999px; background: var(--surface-2); color: var(--fg); cursor: pointer; }
.postit-bar button:hover:not(:disabled) { border-color: var(--muted); }
.postit-bar button:disabled { color: var(--muted); cursor: not-allowed; opacity: .6; }
.postit-status { margin: 0; color: var(--muted); font-size: var(--fs-min); }
.postit-status:empty { display: none; }
.postit-result { flex-basis: 100%; max-width: min(22rem, 100%); margin: 0; padding-left: 1.1rem; font-size: var(--fs-min); overflow-wrap: anywhere; }
.postit-result:empty { display: none; }
details { border: none; margin: 0; padding: 0; }
details > summary { cursor: pointer; box-sizing: border-box; min-height: var(--hit); display: flex; align-items: baseline; gap: .5rem; padding: .6rem 0; border-top: 1px solid var(--line); list-style: none; }
details > summary::-webkit-details-marker { display: none; }
details > summary::before { content: "▸"; color: var(--muted); font-size: var(--fs-min); }
@media (prefers-reduced-motion: no-preference) { details > summary::before { transition: transform .15s ease; } }
details[open] > summary::before { transform: rotate(90deg); }
details > summary:hover > h2, details > summary:hover > h3 { color: var(--fg); }
details > summary > h2, details > summary > h3 { display: inline; margin: 0; }
details > summary > h2 { font-size: var(--fs-min); text-transform: uppercase; letter-spacing: var(--track-caps); color: var(--muted); }
details > summary > h3 { font-size: var(--fs-min); text-transform: uppercase; letter-spacing: var(--track-caps); color: var(--muted); }
.group-count { color: var(--muted); font-size: var(--fs-min); font-weight: 400; font-variant-numeric: tabular-nums; }
h1 .counts { display: flex; flex-wrap: wrap; gap: .35rem; margin-top: .45rem; }
h1 .note { display: block; margin-top: .3rem; color: var(--muted); font-size: var(--fs-min); }
.chip, .sev { display: inline-block; border-radius: 999px; font-weight: 600; text-transform: uppercase; white-space: nowrap; }
.chip { border: 1px solid currentColor; padding: 0 .45em; font-size: var(--fs-min); letter-spacing: var(--track-caps); color: var(--sev, var(--muted)); }
.sev-block { --sev: var(--s-block); }
.sev-high { --sev: var(--s-high); }
.sev-medium { --sev: var(--s-medium); }
.sev-low { --sev: var(--s-low); }
.sev-nit { --sev: var(--s-nit); }
.sev-gap { --sev: var(--s-gap); }
.sev-question { --sev: var(--s-question); }
.sev-fyi { --sev: var(--s-fyi); }
.facts { list-style: none; margin: .6rem 0 0; padding: 0; display: grid; grid-template-columns: max-content 1fr; gap: .25rem 1rem; font-size: var(--fs-ui); }
.facts > li { display: contents; }
.facts > li.wide { display: block; grid-column: 1 / -1; }
.facts .k { color: var(--muted); font-size: var(--fs-min); text-transform: uppercase; letter-spacing: var(--track-caps); }
.facts .v { overflow-wrap: anywhere; }
.facts ol { list-style: decimal; margin: .2rem 0 .2rem 1.4rem; }
.id-cell { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: var(--fs-min); color: var(--muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
.sev { padding: .05em .6em; font-size: var(--fs-min); letter-spacing: var(--track-caps); color: var(--sev, var(--fg)); background: color-mix(in srgb, currentColor 14%, transparent); }
.place-cell, .source-cell, .f-place { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: var(--fs-ui); }
.source-cell, .place-cell { white-space: nowrap; }
.title-cell { width: 100%; min-width: min(16rem, 60vw); }
.postit-head, .postit-cell { width: 1%; padding-right: .6rem; padding-left: .6rem; text-align: center; white-space: nowrap; }
.raised-tag { margin-left: .4rem; padding: 0 .45em; border: 1px solid var(--line); border-radius: 999px; color: var(--muted); font-size: var(--fs-min); white-space: nowrap; }
input[type=checkbox] { appearance: none; -webkit-appearance: none; position: relative; flex: none; box-sizing: border-box; width: var(--box); height: var(--box); margin: 0; vertical-align: middle; border: .2rem solid var(--fg); border-radius: .3rem; background: var(--bg); cursor: pointer; }
input[type=checkbox]::after { content: ""; position: absolute; left: 50%; top: 46%; width: .45rem; height: .85rem; border: solid var(--bg); border-width: 0 .22rem .22rem 0; transform: translate(-50%, -50%) rotate(45deg); opacity: 0; }
input[type=checkbox]:checked { background: var(--accent); border-color: var(--accent); }
input[type=checkbox]:checked::after { opacity: 1; }
input[type=checkbox]:hover:not(:disabled) { border-color: var(--accent); }
input[type=checkbox]:focus-visible { outline: .2rem solid var(--accent); outline-offset: .2rem; }
input[type=checkbox]:disabled { opacity: .6; border-style: dashed; background: var(--surface-2); cursor: not-allowed; }
.finding-review { display: block; width: 100%; min-height: 3rem; margin: .4rem 0 .9rem; padding: .5rem 1rem; font: inherit; font-size: 1rem; font-weight: 600; color: var(--bg); background: var(--accent); border: .15rem solid var(--accent); border-radius: 10px; cursor: pointer; }
.finding-review.marked { color: var(--accent); background: var(--bg); }
.finding-review:hover:not(:disabled) { box-shadow: 0 0 0 .15rem color-mix(in srgb, var(--accent) 35%, transparent); }
.finding-review:disabled { color: var(--muted); background: var(--surface-2); border-style: dashed; border-color: var(--muted); cursor: not-allowed; }
.postit-editor { display: block; margin: .9rem 0; }
.postit-editor-label { display: block; margin-bottom: .25rem; color: var(--muted); font-size: var(--fs-min); letter-spacing: var(--track-caps); }
.postit-suggestion { margin: .9rem 0 .4rem; }
.postit-suggest-label { display: inline-flex; align-items: center; gap: .6rem; min-height: 2.75rem; font-size: var(--fs-ui); cursor: pointer; }
.postit-suggest-note, .postit-hint { margin: .25rem 0 0; color: var(--muted); font-size: var(--fs-min); }
.postit-editor-area { box-sizing: border-box; width: 100%; min-height: 6rem; resize: vertical; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: var(--fs-ui); line-height: 1.45; color: var(--fg); background: var(--bg); border: 1px solid var(--line); border-radius: 6px; padding: .4rem .5rem; }
.finding { border-left: 3px solid var(--sev, var(--line)); border-radius: 0 6px 6px 0; background: var(--surface); padding: .55rem .9rem .6rem 1rem; margin: 1.4rem 0; }
.finding > h3 { display: flex; flex-wrap: wrap; align-items: baseline; gap: .45rem; margin: 0 0 .35rem; }
.finding .f-id, .finding .f-place { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: var(--fs-min); color: var(--muted); }
.finding .f-title { display: block; flex-basis: 100%; font-size: 1rem; font-weight: 600; }
.finding pre { background: var(--surface-2); }
h3[id] { scroll-margin-top: 4rem; }
[hidden] { display: none; }
.finding-dialog, .postit-confirm, .zoom-dialog { border: 1px solid var(--line); border-radius: 10px; background: var(--bg); color: var(--fg); box-shadow: 0 20px 60px rgba(0, 0, 0, .35); }
.finding-dialog { width: min(92vw, 56rem); max-height: 90vh; max-height: 90dvh; margin: auto; padding: 0 0 1rem; overflow: auto; }
.finding-dialog::backdrop { background: rgba(0, 0, 0, .45); }
.finding-dialog > .finding { margin: .5rem 1rem 0; background: none; }
.finding-close { position: sticky; top: 0; display: block; min-height: var(--hit); margin: .6rem 1rem 0 auto; font: inherit; font-size: var(--fs-ui); padding: .1rem .8rem; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--muted); cursor: pointer; }
.finding-close:hover { color: var(--fg); border-color: var(--muted); }
.finding-row { cursor: pointer; }
.mermaid-zoomable { position: relative; cursor: zoom-in; }
.mermaid-zoom { position: absolute; top: .4rem; right: .4rem; min-height: var(--hit); font: inherit; font-size: var(--fs-ui); padding: .1rem .8rem; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--muted); cursor: pointer; }
.mermaid-zoom:hover { color: var(--fg); border-color: var(--muted); }
.zoom-dialog { width: 96vw; height: 92vh; height: 92dvh; max-width: none; max-height: none; margin: auto; padding: 0; overflow: hidden; }
.zoom-dialog::backdrop { background: rgba(0, 0, 0, .45); }
.zoom-dialog[open] { display: flex; flex-direction: column; }
.zoom-tools { display: flex; flex-wrap: wrap; gap: .4rem; padding: .5rem .75rem; border-bottom: 1px solid var(--line); background: var(--surface); }
.zoom-tools button { min-height: var(--hit); min-width: var(--hit); font: inherit; font-size: var(--fs-ui); padding: .1rem .8rem; border: 1px solid var(--line); border-radius: 999px; background: var(--surface-2); color: var(--fg); cursor: pointer; }
.zoom-tools .zoom-close { margin-left: auto; }
.zoom-view { flex: 1; min-height: 0; overflow: hidden; touch-action: none; cursor: grab; }
.zoom-view.dragging { cursor: grabbing; }
.zoom-stage { width: 100%; height: 100%; transform-origin: 0 0; }
.zoom-stage svg { width: 100%; height: 100%; max-width: none; }
.postit-confirm { width: min(92vw, 44rem); max-height: 90vh; max-height: 90dvh; overflow: auto; margin: auto; padding: 1rem 1.2rem; }
.postit-confirm::backdrop { background: rgba(0, 0, 0, .45); }
.postit-confirm-title { margin: 0 0 .6rem; font-weight: 600; }
.postit-confirm-head { margin: 0 0 .25rem; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: var(--fs-min); }
.postit-confirm-body { margin: 0 0 .8rem; max-height: 12rem; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; font-size: var(--fs-min); background: var(--surface-2); border: 1px solid var(--line); border-radius: 6px; padding: .4rem .5rem; }
.postit-action { display: flex; flex-wrap: wrap; gap: .3rem 1rem; margin: 0 0 .6rem; padding: 0; border: 0; }
.postit-warning { margin: 0 0 .6rem; color: var(--s-high); font-size: var(--fs-ui); }
.postit-hint:empty, .postit-warning:empty { display: none; }
.postit-confirm ul { margin: 0 0 1rem; padding-left: 1.1rem; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: var(--fs-ui); }
.postit-confirm-actions { display: flex; justify-content: flex-end; gap: .5rem; }
.postit-confirm button { min-height: var(--hit); font: inherit; font-size: var(--fs-ui); padding: .25rem .9rem; border: 1px solid var(--line); border-radius: 999px; background: var(--surface-2); color: var(--fg); cursor: pointer; }
@media (prefers-color-scheme: dark) { .finding-dialog::backdrop { background: rgba(0, 0, 0, .7); } }
@media (prefers-color-scheme: dark) { .zoom-dialog::backdrop { background: rgba(0, 0, 0, .7); } }
@media (max-width: 40rem) {
  .facts { grid-template-columns: 1fr; }
  .postit-bar { left: .5rem; right: .5rem; bottom: .5rem; }
  .postit-result { max-width: none; }
  main { padding-bottom: 8rem; }
}
hr { border: none; border-top: 1px solid var(--line); margin: 1rem 0; }
@media print {
  .bar { display: none; }
  .postit-bar { display: none; }
  .postit-confirm { display: none; }
  .finding-dialog { display: none; }
  .zoom-dialog { display: none; }
  .mermaid-zoom { display: none; }
  body { background: #ffffff; color: #000000; }
  details::details-content { content-visibility: visible; }
  details:not([open]) > *:not(summary) { display: block; }
  .finding, pre, table, tr { break-inside: avoid; }
}
"""

HTML_SCRIPT = """
const markdown = JSON.parse(document.getElementById("report").textContent);
const out = document.getElementById("out");
const postitNode = document.getElementById("postit");
const postit = postitNode ? JSON.parse(JSON.parse(postitNode.textContent)) : null;
const raisedNode = document.getElementById("postit-raised");
const RAISED = raisedNode ? JSON.parse(JSON.parse(raisedNode.textContent)) : {};
const suggestionsNode = document.getElementById("postit-suggestions");
const SUGGESTIONS = suggestionsNode ? JSON.parse(JSON.parse(suggestionsNode.textContent)) : {};
const offdiffNode = document.getElementById("postit-offdiff");
const OFFDIFF = offdiffNode ? JSON.parse(JSON.parse(offdiffNode.textContent)) : [];
const SUGGESTION_BLOCK = /(?:\\n\\n)?^```suggestion\\n[\\s\\S]*?\\n```$/m;
const ACTION_LABEL = { COMMENT: "Comment", APPROVE: "Approve", REQUEST_CHANGES: "Request changes" };
const ACTION_WARNING = { COMMENT: "", APPROVE: "Approve is a stronger action: GitHub records your approval under your name, and it can let the pull request merge.", REQUEST_CHANGES: "Request changes is a stronger action: GitHub records a review under your name that asks for changes before merging." };
const POSTIT = postit ? postit.comments : [];
const POSTIT_IDS = new Set(POSTIT.map((comment) => comment.id));
const drafts = new Map(POSTIT.map((comment) => [comment.id, comment.draft]));
const DRAFT_LABEL = "Draft comment: ";
const POSTIT_HEAD = ["ID", "Severity", "Location", "Sources", "Title"];
const SESSION_TOKEN = new URLSearchParams(location.search || "").get("token") || "";
const SERVED = location.protocol === "http:" && Boolean(SESSION_TOKEN);
const POST_URL = "/post";
const postitBoxes = new Map();
const reviewButtons = new Map();
let postitButton = null;
let postitStatus = null;
let postitResult = null;
let postitLocked = false;
let postitReviewBody = "";
let findingDialog = null;
let findingSections = [];
let modalInvoker = null;
let zoomDialog = null;
let zoomView = null;
let zoomStage = null;
let zoomInvoker = null;
let zoomDrag = null;
const escapeHtml = (text) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const OPEN_SECTIONS = ["Flow", "Findings"];
const ZOOM_LABEL = "Open the diagram full screen";
const ZOOM_STEP = 1.25;
const ZOOM_MIN = 0.25;
const ZOOM_MAX = 8;
const ZOOM_PAN = 40;
const ZOOM_START = Object.freeze({ scale: 1, x: 0, y: 0 });
let zoomState = ZOOM_START;
const FINDING_HEAD = /^([A-Z]+[0-9]+) (BLOCK|HIGH|MEDIUM|LOW|NIT|GAP|QUESTION) /;
const SAFE_URL = /^https?:\\/\\//i;
const FENCE_LANG = /^[a-z0-9+#._-]{1,20}$/;
const FENCE_ALIASES = { sbt: "scala", sc: "scala", gradle: "groovy", gvy: "groovy", jenkinsfile: "groovy", htm: "xml", pom: "xml", conf: "ini" };
const PLAIN_LANGS = ["text", "txt", "plaintext"];
const COUNT_ROW = /(\\d+) (block|high|medium|low|nit|gap|question|fyi)\\b/g;
const JUMP = [["Flow", "flow"], ["Findings", "findings"]];
const MODAL_SKIP = "a, input, button, textarea, select, label";
const DIFF_MARK = /^[-+ ]/;
const DIFF_SIGN = /^[+-]/;
function showRaw() {
  const pre = document.createElement("pre");
  pre.textContent = markdown;
  out.replaceChildren(pre);
}
function span(className, text) {
  const node = document.createElement("span");
  node.className = className;
  node.textContent = text;
  return node;
}
function sectionId(node) {
  if (!node || node.tagName !== "H2") return "";
  return node.textContent.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-");
}
function details(summary, nodes, open) {
  const box = document.createElement("details");
  box.open = open;
  const id = sectionId(summary);
  if (id) box.id = id;
  const head = document.createElement("summary");
  head.append(summary);
  box.append(head, ...nodes);
  return box;
}
function countFindings(nodes) {
  return nodes.reduce((total, node) => total + (node.tagName === "TABLE" ? Math.max(node.rows.length - 1, 0) : 0), 0);
}
function grouped(heading, nodes) {
  const id = sectionId(heading);
  if (id) heading.id = id;
  const parts = [heading];
  let group = null;
  let body = [];
  const flush = () => { if (group) parts.push(details(group, body, true)); };
  for (const node of nodes) {
    if (node.tagName === "H3") { flush(); group = node; body = []; }
    else if (group) body.push(node);
    else parts.push(node);
  }
  flush();
  return parts.map(groupCount);
}
function groupCount(box) {
  const head = box.querySelector("summary h3");
  if (!head) return box;
  const tables = Array.from(box.children).filter((node) => node.tagName === "TABLE");
  head.append(span("group-count", "· " + String(countFindings(tables))));
  return box;
}
function section(heading, nodes) {
  const title = heading.textContent.trim();
  if (title === "Findings") return grouped(heading, nodes);
  if (title === "Explanation") return [details(heading, nodes, true)];
  const cut = nodes.findIndex((node) => node.tagName === "H3");
  const rest = cut < 0 ? [] : nodes.slice(cut);
  const mine = cut < 0 ? nodes : nodes.slice(0, cut);
  const boxes = [details(heading, mine, OPEN_SECTIONS.includes(title))];
  if (rest.length) boxes.push(details(rest[0], rest.slice(1), false));
  return boxes;
}
function structure() {
  const nodes = Array.from(out.children);
  const first = nodes.findIndex((node) => node.tagName === "H2");
  if (first < 0) return;
  const parts = nodes.slice(0, first);
  let heading = null;
  let body = [];
  const flush = () => { if (heading) parts.push(...section(heading, body)); };
  for (const node of nodes.slice(first)) {
    if (node.tagName === "H2") { flush(); heading = node; body = []; }
    else body.push(node);
  }
  flush();
  const bar = document.createElement("div");
  bar.className = "bar";
  for (const [label, open] of [["Expand all", true], ["Collapse all", false]]) {
    const button = document.createElement("button");
    button.textContent = label;
    button.addEventListener("click", () => document.querySelectorAll("#out > details").forEach((box) => { box.open = open; }));
    bar.append(button);
  }
  for (const [label, target] of JUMP) {
    const jump = document.createElement("a");
    jump.className = "jump";
    jump.href = "#" + target;
    jump.textContent = label;
    bar.append(jump);
  }
  out.replaceChildren(...parts.slice(0, first), bar, ...parts.slice(first));
}
function severityChips() {
  const heading = out.querySelector("h1");
  if (!heading) return;
  const text = heading.textContent;
  const open = text.indexOf("(");
  const close = text.lastIndexOf(")");
  if (open < 0 || close < open) return;
  const [tally, ...rest] = text.slice(open + 1, close).split(";");
  const found = tally.match(COUNT_ROW) || [];
  if (!found.length) return;
  const counts = span("counts", "");
  for (const entry of found) counts.append(span("chip sev-" + entry.split(" ")[1], entry));
  const note = span("note", rest.join(";").trim());
  heading.replaceChildren(document.createTextNode(text.slice(0, open).trimEnd()), counts, note, document.createTextNode(text.slice(close + 1)));
}
function headerGrid() {
  const heading = out.querySelector("h1");
  const list = heading ? heading.nextElementSibling : null;
  if (!list || list.tagName !== "UL") return;
  list.classList.add("facts");
  for (const row of Array.from(list.children)) {
    const first = row.firstChild;
    const cut = first && first.nodeType === 3 ? first.textContent.indexOf(": ") : -1;
    if (cut < 0) { row.classList.add("wide"); continue; }
    const rest = Array.from(row.childNodes).slice(1);
    row.replaceChildren(span("k", first.textContent.slice(0, cut)), span("v", first.textContent.slice(cut + 2)), ...rest);
  }
}
function diffMark(line) {
  if (line.startsWith("+")) return "plus";
  if (line.startsWith("-")) return "minus";
  return "context";
}
function paintDiff(block) {
  const lines = block.textContent.replace(/\\n$/, "").split("\\n");
  block.replaceChildren(...lines.map((line, index) => span("diff-line diff-" + diffMark(line), index === lines.length - 1 ? line : line + "\\n")));
}
function isFragment(block) {
  const lines = block.textContent.split("\\n").filter((line) => line.trim() !== "");
  return lines.length > 0 && lines.every((line) => DIFF_MARK.test(line)) && lines.some((line) => DIFF_SIGN.test(line));
}
function diffBlocks() {
  out.querySelectorAll("pre > code").forEach((block) => {
    if (block.parentElement.classList.contains("mermaid") || !isFragment(block)) return;
    block.parentElement.classList.add("diff");
    paintDiff(block);
  });
}
function severityChip(cell) {
  const name = cell.textContent.trim();
  cell.replaceChildren(span("sev sev-" + name.toLowerCase(), name));
}
function decorateTables() {
  out.querySelectorAll("table").forEach((table) => {
    if (!table.tHead || !table.tHead.rows.length) return;
    const names = Array.from(table.tHead.rows[0].cells).map((cell) => cell.textContent.trim().toLowerCase());
    table.querySelectorAll("tbody tr").forEach((row) => {
      names.forEach((name, index) => {
        const cell = row.cells[index];
        if (!cell) return;
        if (name === "id") cell.classList.add("id-cell");
        else if (name === "severity") severityChip(cell);
        else if (name === "location") cell.classList.add("place-cell");
        else if (name === "sources") cell.classList.add("source-cell");
        else if (name === "title") cell.classList.add("title-cell");
      });
    });
  });
}
function findingBlocks() {
  out.querySelectorAll("h3[id]").forEach((heading) => {
    const found = FINDING_HEAD.exec(heading.textContent);
    if (!found) return;
    const rest = heading.textContent.slice(found[0].length);
    const cut = rest.indexOf(": ");
    const severity = found[2].toLowerCase();
    heading.replaceChildren(
      span("f-id", found[1]),
      span("f-sep", "·"),
      span("sev sev-" + severity, found[2]),
      span("f-sep", "·"),
      span("f-place", cut < 0 ? rest : rest.slice(0, cut)),
      span("f-title", cut < 0 ? "" : rest.slice(cut + 2)),
    );
    const box = document.createElement("section");
    box.className = "finding sev-" + severity;
    heading.before(box);
    box.append(heading, reviewButton(found[1]));
    for (let node = box.nextSibling; node; ) {
      const next = node.nextSibling;
      if (node.nodeType === 1 && (node.tagName === "H3" || node.tagName === "H2")) break;
      if (node.nodeType === 1 && node.tagName === "HR") node.remove();
      else box.append(node);
      node = next;
    }
  });
}
function findingFor(id) {
  const node = document.getElementById(id);
  return node ? node.closest("section.finding") : null;
}
function openFinding(box, invoker) {
  if (!findingDialog || !box) return;
  for (const node of findingSections) node.hidden = node !== box;
  refreshReview();
  if (findingDialog.open) return;
  modalInvoker = invoker;
  findingDialog.showModal();
}
function closeFinding() {
  if (findingDialog && findingDialog.open) findingDialog.close();
}
function closedFinding() {
  for (const node of findingSections) node.hidden = true;
  const invoker = modalInvoker;
  modalInvoker = null;
  if (invoker && invoker.isConnected) invoker.focus();
}
function findingRows() {
  out.querySelectorAll("table").forEach((table) => {
    if (!isFindingsTable(table)) return;
    table.querySelectorAll("tbody tr").forEach((row) => {
      const cell = row.cells[0];
      const id = cell ? cell.textContent.trim() : "";
      if (!id) return;
      row.setAttribute("data-finding", id);
      row.classList.add("finding-row");
      row.addEventListener("click", (event) => {
        if (event.target.closest(MODAL_SKIP)) return;
        openFinding(findingFor(id), row);
      });
      const link = cell.querySelector("a");
      if (link) link.addEventListener("click", (event) => { event.preventDefault(); openFinding(findingFor(id), link); });
    });
  });
}
function findingModal() {
  const sections = Array.from(out.querySelectorAll("section.finding"));
  if (!sections.length) return;
  findingSections = sections;
  const dialog = document.createElement("dialog");
  dialog.className = "finding-dialog";
  dialog.setAttribute("aria-label", "Finding");
  const close = document.createElement("button");
  close.type = "button";
  close.className = "finding-close";
  close.textContent = "Close";
  close.addEventListener("click", closeFinding);
  dialog.addEventListener("click", (event) => { if (event.target === dialog) closeFinding(); });
  dialog.addEventListener("close", closedFinding);
  dialog.append(close, ...sections);
  for (const box of sections) box.hidden = true;
  document.body.append(dialog);
  findingDialog = dialog;
  const explanation = out.querySelector("#explanation");
  if (explanation) explanation.remove();
  findingRows();
}
function highlightCode() {
  if (typeof hljs === "undefined") return;
  out.querySelectorAll("pre > code").forEach((block) => {
    try {
      if (block.parentElement.classList.contains("mermaid") || isFragment(block)) return;
      const found = /(?:^|\\s)language-(\\S+)/.exec(block.className);
      const raw = found ? found[1] : "";
      const lang = FENCE_ALIASES[raw] || raw;
      if (!lang || PLAIN_LANGS.includes(lang) || !hljs.getLanguage(lang)) return;
      block.className = "language-" + lang;
      hljs.highlightElement(block);
    } catch (error) { console.error(error); }
  });
}
function externalLinks() {
  out.querySelectorAll("a[href]").forEach((link) => { link.rel = "noopener noreferrer"; link.target = "_blank"; });
}
function anchors() {
  const ids = new Set();
  out.querySelectorAll("h3").forEach((heading) => {
    const found = FINDING_HEAD.exec(heading.textContent);
    if (found) { heading.id = found[1]; ids.add(found[1]); }
  });
  out.querySelectorAll("tr").forEach((row) => {
    const first = row.cells[0];
    const id = first && first.tagName === "TD" ? first.textContent.trim() : "";
    if (!ids.has(id)) return;
    const link = document.createElement("a");
    link.href = "#" + id;
    link.textContent = id;
    first.replaceChildren(link);
  });
}
function reveal() {
  let target = null;
  try { target = document.getElementById(decodeURIComponent(location.hash.slice(1))); } catch (error) { return; }
  const found = target ? target.closest("section.finding") : null;
  if (found) return openFinding(found, null);
  closeFinding();
  if (!target) return;
  for (let box = target.closest("details"); box; box = box.parentElement && box.parentElement.closest("details")) box.open = true;
  target.scrollIntoView();
}
function codeClass(info) {
  const lang = (info || "").trim().split(/\\s+/)[0].toLowerCase();
  return FENCE_LANG.test(lang) ? ' class="language-' + lang + '"' : "";
}
function postitBox(id) {
  const postable = POSTIT_IDS.has(id);
  const box = document.createElement("input");
  box.type = "checkbox";
  box.className = "postit-box";
  box.value = id;
  box.checked = false;
  box.disabled = !postable;
  const reason = OFFDIFF.includes(id) ? "not on a changed line" : "range target";
  box.setAttribute("aria-label", postable ? "Post it " + id : "Post it " + id + " (" + reason + ")");
  if (!postable) return box;
  box.addEventListener("change", () => setPostitBoxes(id, box.checked));
  if (!postitBoxes.has(id)) postitBoxes.set(id, []);
  postitBoxes.get(id).push(box);
  return box;
}
function reviewButton(id) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "finding-review";
  if (!POSTIT_IDS.has(id)) {
    button.disabled = true;
    button.textContent = "Add to review (" + (OFFDIFF.includes(id) ? "not on a changed line" : "range target") + ")";
    return button;
  }
  button.textContent = "Add to review";
  button.addEventListener("click", () => {
    setPostitBoxes(id, !checkedIds().includes(id));
    refreshReview();
    closeFinding();
  });
  reviewButtons.set(id, button);
  return button;
}
function refreshReview() {
  const marked = checkedIds();
  for (const [id, button] of reviewButtons) {
    const on = marked.includes(id);
    button.textContent = on ? "Remove from review" : "Add to review";
    button.className = on ? "finding-review marked" : "finding-review";
  }
}
function setPostitBoxes(id, checked) {
  for (const box of postitBoxes.get(id) || []) box.checked = checked;
  refreshPostit();
}
function checkedIds() {
  return POSTIT.filter((comment) => (postitBoxes.get(comment.id) || []).some((box) => box.checked)).map((comment) => comment.id);
}
function refreshPostit() {
  if (!postitButton) return;
  postitButton.disabled = !SERVED || postitLocked;
}
function isFindingsTable(table) {
  if (!table.tHead || !table.tHead.rows.length) return false;
  const names = Array.from(table.tHead.rows[0].cells).map((cell) => cell.textContent.trim());
  return names.length === POSTIT_HEAD.length && names.every((name, index) => name === POSTIT_HEAD[index]);
}
function postitCell(id) {
  const cell = document.createElement("td");
  cell.className = "postit-cell";
  const box = postitBox(id);
  cell.append(box);
  cell.addEventListener("click", (event) => {
    if (event.target !== cell) return;
    event.stopPropagation();
    if (!box.disabled) setPostitBoxes(id, !box.checked);
  });
  return cell;
}
function postitColumns() {
  if (!postit || !POSTIT.length) return;
  out.querySelectorAll("table").forEach((table) => {
    if (!isFindingsTable(table)) return;
    const head = document.createElement("th");
    head.className = "postit-head";
    head.textContent = "Post it";
    table.tHead.rows[0].prepend(head);
    table.querySelectorAll("tbody tr").forEach((row) => {
      row.prepend(postitCell(row.cells.length ? row.cells[0].textContent.trim() : ""));
    });
  });
}
function raisedTags() {
  out.querySelectorAll("table").forEach((table) => {
    if (!isFindingsTable(table)) return;
    table.querySelectorAll("tbody tr").forEach((row) => {
      const id = row.cells.length ? row.cells[0].textContent.trim() : "";
      const title = row.querySelector(".title-cell");
      if (!title || !Object.prototype.hasOwnProperty.call(RAISED, id)) return;
      const login = RAISED[id];
      title.append(span("raised-tag", login ? "already raised by " + login : "already raised"));
    });
  });
}
function postitPanel() {
  if (!postit || !POSTIT.length) return;
  const bar = document.createElement("div");
  bar.className = "postit-bar";
  postitButton = document.createElement("button");
  postitButton.type = "button";
  postitButton.textContent = "Review...";
  postitButton.addEventListener("click", confirmPostit);
  postitStatus = document.createElement("p");
  postitStatus.className = "postit-status";
  postitStatus.setAttribute("role", "status");
  postitStatus.textContent = SERVED ? "" : "Posting needs this page opened by code_review.py serve.";
  postitResult = document.createElement("ul");
  postitResult.className = "postit-result";
  bar.append(postitButton, postitStatus, postitResult);
  document.body.append(bar);
  refreshPostit();
}
function postitEditor(id) {
  const comment = POSTIT.find((one) => one.id === id);
  const label = document.createElement("label");
  label.className = "postit-editor";
  const name = document.createElement("span");
  name.className = "postit-editor-label";
  name.textContent = "Draft comment";
  const area = document.createElement("textarea");
  area.className = "postit-editor-area";
  area.id = "draft-" + id;
  name.id = "draft-label-" + id;
  label.htmlFor = area.id;
  area.setAttribute("aria-labelledby", name.id);
  area.value = comment && comment.draft !== null ? comment.draft : "";
  area.addEventListener("input", () => drafts.set(id, area.value));
  label.append(name, area);
  return label;
}
function suggestionBlock(code) {
  return "```suggestion\\n" + code + "\\n```";
}
function withSuggestion(text, code) {
  if (SUGGESTION_BLOCK.test(text)) return text;
  return text === "" ? suggestionBlock(code) : text + "\\n\\n" + suggestionBlock(code);
}
function withoutSuggestion(text) {
  return text.replace(SUGGESTION_BLOCK, "");
}
function suggestionReason(comment) {
  if (comment.start === null) return "a general comment has no line to change";
  if (typeof SUGGESTIONS[comment.id] !== "string") return "this finding has no suggested fix";
  return "";
}
function postitSuggestion(id, area) {
  const comment = POSTIT.find((one) => one.id === id);
  const reason = comment ? suggestionReason(comment) : "no suggested fix";
  const wrap = document.createElement("div");
  wrap.className = "postit-suggestion";
  const label = document.createElement("label");
  label.className = "postit-suggest-label";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.className = "postit-suggest";
  const text = document.createElement("span");
  text.textContent = reason ? "Include suggestion (unavailable: " + reason + ")" : "Include suggestion";
  box.setAttribute("aria-label", text.textContent);
  label.append(box, text);
  wrap.append(label);
  if (reason) {
    box.disabled = true;
    return wrap;
  }
  box.checked = SUGGESTION_BLOCK.test(area.value);
  box.addEventListener("change", () => {
    area.value = box.checked ? withSuggestion(area.value, SUGGESTIONS[id]) : withoutSuggestion(area.value);
    drafts.set(id, area.value);
    box.checked = SUGGESTION_BLOCK.test(area.value);
    if (box.checked && POSTIT_IDS.has(id)) {
      setPostitBoxes(id, true);
      refreshReview();
    }
  });
  area.addEventListener("input", () => { box.checked = SUGGESTION_BLOCK.test(area.value); });
  const note = document.createElement("p");
  note.className = "postit-suggest-note";
  note.textContent = "The fix is illustrative: committing this suggestion replaces " + postitLocation(comment) + " with the code in the block. Check it before you post.";
  wrap.append(note);
  return wrap;
}
function postitEditors() {
  if (!postit || !POSTIT.length) return;
  const sections = findingSections.length ? findingSections : Array.from(out.querySelectorAll("section.finding"));
  for (const box of sections) {
    const head = box.querySelector("h3[id]");
    const id = head ? head.id : "";
    if (!POSTIT_IDS.has(id)) continue;
    const quoted = Array.from(box.querySelectorAll("blockquote")).find((node) => node.textContent.trim().startsWith(DRAFT_LABEL));
    const editor = postitEditor(id);
    const suggestion = postitSuggestion(id, editor.querySelector("textarea"));
    if (!quoted) { box.append(suggestion, editor); continue; }
    quoted.before(suggestion);
    quoted.before(editor);
    quoted.remove();
  }
}
function postitSelection() {
  const checked = checkedIds();
  const comments = POSTIT.filter((comment) => checked.includes(comment.id)).map((comment) => {
    const draft = drafts.has(comment.id) ? drafts.get(comment.id) : comment.draft;
    return { ...comment, draft, edited: draft !== comment.draft };
  });
  return { ...postit, comments };
}
function postitLocation(comment) {
  if (comment.start === null) return "general";
  return comment.path + ":" + comment.start + (comment.end === null ? "" : "-" + comment.end);
}
function confirmRow(comment) {
  const row = document.createElement("li");
  row.className = "postit-confirm-item";
  const head = document.createElement("p");
  head.className = "postit-confirm-head";
  head.textContent = [comment.id, comment.severity, postitLocation(comment)].join(" \u00b7 ");
  const body = document.createElement("pre");
  body.className = "postit-confirm-body";
  body.textContent = comment.draft === null || comment.draft.trim() === "" ? "(empty)" : comment.draft;
  row.append(head, body);
  return row;
}
function canPost(event, selection, body) {
  const blank = body.trim() === "";
  if (event === "COMMENT") return selection.comments.length > 0 || !blank;
  if (event === "REQUEST_CHANGES") return !blank || selection.comments.some((comment) => comment.start === null);
  return true;
}
function postHint(event, selection, body) {
  if (canPost(event, selection, body)) return "";
  return event === "COMMENT" ? "A Comment review needs a ticked comment or a review body." : "Request changes needs a review body.";
}
function confirmPostit() {
  const selection = postitSelection();
  const count = selection.comments.length;
  let event = "COMMENT";
  const dialog = document.createElement("dialog");
  dialog.className = "postit-confirm";
  dialog.setAttribute("aria-label", "Post review");
  const title = document.createElement("p");
  title.className = "postit-confirm-title";
  title.textContent = "Post a review to " + selection.target + " with " + count + " comment" + (count === 1 ? "" : "s") + "?";
  dialog.append(title);
  if (count > 0) {
    const rows = document.createElement("ul");
    rows.className = "postit-confirm-list";
    rows.append(...selection.comments.map(confirmRow));
    dialog.append(rows);
  }
  if (selection.comments.some((comment) => comment.start === null)) {
    const note = document.createElement("p");
    note.className = "postit-confirm-note";
    note.textContent = "Comments with no line go into the review body, after your text.";
    dialog.append(note);
  }
  const fieldset = document.createElement("fieldset");
  fieldset.className = "postit-action";
  const legend = document.createElement("legend");
  legend.textContent = "Action";
  fieldset.append(legend);
  const radios = Object.keys(ACTION_LABEL).map((value) => {
    const choice = document.createElement("label");
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "postit-event";
    radio.value = value;
    radio.addEventListener("change", () => { if (radio.checked) { event = value; refresh(); } });
    choice.append(radio, span("", ACTION_LABEL[value]));
    fieldset.append(choice);
    return radio;
  });
  const warning = document.createElement("p");
  warning.className = "postit-warning";
  warning.setAttribute("aria-live", "polite");
  const bodyLabel = document.createElement("label");
  bodyLabel.className = "postit-review-body";
  const area = document.createElement("textarea");
  area.className = "postit-editor-area";
  area.id = "postit-review-body";
  area.value = postitReviewBody;
  area.addEventListener("input", () => { postitReviewBody = area.value; refresh(); });
  bodyLabel.append(span("postit-editor-label", "Review body (optional)"), area);
  const hint = document.createElement("p");
  hint.className = "postit-hint";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.textContent = "Cancel";
  cancel.addEventListener("click", () => dialog.close());
  const send = document.createElement("button");
  send.type = "button";
  send.className = "postit-send";
  send.addEventListener("click", () => { dialog.close(); sendPostit({ ...selection, event, body: postitReviewBody }); });
  const actions = document.createElement("div");
  actions.className = "postit-confirm-actions";
  actions.append(cancel, send);
  const refresh = () => {
    for (const radio of radios) radio.checked = radio.value === event;
    warning.textContent = ACTION_WARNING[event];
    hint.textContent = postHint(event, selection, postitReviewBody);
    send.textContent = "Post review: " + ACTION_LABEL[event];
    send.disabled = !canPost(event, selection, postitReviewBody);
  };
  refresh();
  dialog.addEventListener("close", () => dialog.remove());
  dialog.append(fieldset, warning, bodyLabel, hint, actions);
  document.body.append(dialog);
  dialog.showModal();
}
async function sendPostit(selection) {
  postitLocked = true;
  refreshPostit();
  postitResult.replaceChildren();
  postitStatus.textContent = "Posting...";
  let status = 0;
  let answer = {};
  try {
    const response = await fetch(POST_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Postit-Token": SESSION_TOKEN },
      body: JSON.stringify(selection),
    });
    status = response.status;
    answer = await response.json().catch(() => ({}));
  } catch (error) {
    postitStatus.textContent = "The server is not running: the session ended after posting or after its timeout.";
    postitLocked = false;
    return refreshPostit();
  }
  showPostitResult(status, answer, selection);
}
function postitLine(text) {
  const row = document.createElement("li");
  row.textContent = text;
  return row;
}
function showPostitResult(status, answer, selection) {
  if (status === 200) {
    const placed = answer.review.comments;
    postitStatus.textContent = "Review posted: " + ACTION_LABEL[selection.event] + ", " + placed.length + " comment" + (placed.length === 1 ? "" : "s") + ".";
    if (typeof answer.review.url === "string") {
      const link = document.createElement("a");
      link.textContent = "Open the review";
      if (SAFE_URL.test(answer.review.url)) { link.href = answer.review.url; link.rel = "noopener noreferrer"; link.target = "_blank"; }
      const row = document.createElement("li");
      row.append(link);
      postitResult.append(row);
    }
    for (const done of placed) postitResult.append(postitLine(done.id + " \u00b7 " + done.location));
    return;
  }
  postitStatus.textContent = status === 422 ? "Nothing was posted:" : status === 502 ? "The review was not posted:" : "The server refused the request (" + status + ").";
  for (const problem of answer.problems || []) postitResult.append(postitLine(problem));
  if (status === 502 && answer.attempt) postitResult.append(postitLine(answer.attempt.error));
  postitLocked = false;
  refreshPostit();
}
function zoomAt(state, factor, px, py) {
  const scale = Math.min(Math.max(state.scale * factor, ZOOM_MIN), ZOOM_MAX);
  const k = scale / state.scale;
  return { scale, x: px - (px - state.x) * k, y: py - (py - state.y) * k };
}
function panBy(state, dx, dy) {
  return { scale: state.scale, x: state.x + dx, y: state.y + dy };
}
function zoomTransform(state) {
  return "translate(" + state.x + "px, " + state.y + "px) scale(" + state.scale + ")";
}
function applyZoom(state) {
  zoomState = state;
  zoomStage.style.transform = zoomTransform(state);
}
function zoomKey(state, key, px, py) {
  if (key === "+" || key === "=") return zoomAt(state, ZOOM_STEP, px, py);
  if (key === "-" || key === "_") return zoomAt(state, 1 / ZOOM_STEP, px, py);
  if (key === "0") return ZOOM_START;
  if (key === "ArrowLeft") return panBy(state, -ZOOM_PAN, 0);
  if (key === "ArrowRight") return panBy(state, ZOOM_PAN, 0);
  if (key === "ArrowUp") return panBy(state, 0, -ZOOM_PAN);
  if (key === "ArrowDown") return panBy(state, 0, ZOOM_PAN);
  return null;
}
function zoomCentre() {
  const box = zoomView.getBoundingClientRect();
  return [box.width / 2, box.height / 2];
}
function zoomPress(key) {
  const [px, py] = zoomCentre();
  const next = zoomKey(zoomState, key, px, py);
  if (next) applyZoom(next);
  return next;
}
function openZoom(svg, invoker) {
  if (!zoomDialog || !svg || zoomDialog.open) return;
  const copy = svg.cloneNode(true);
  copy.removeAttribute("style");
  zoomStage.replaceChildren(copy);
  zoomInvoker = invoker;
  applyZoom(ZOOM_START);
  zoomDialog.showModal();
  zoomView.focus();
}
function closeZoom() {
  if (zoomDialog && zoomDialog.open) zoomDialog.close();
}
function closedZoom() {
  zoomDrag = null;
  zoomView.classList.remove("dragging");
  zoomStage.replaceChildren();
  applyZoom(ZOOM_START);
  const invoker = zoomInvoker;
  zoomInvoker = null;
  if (invoker && invoker.isConnected) invoker.focus();
}
function zoomButton(text, name, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = name;
  button.textContent = text;
  if (label) button.setAttribute("aria-label", label);
  return button;
}
function zoomModal() {
  const dialog = document.createElement("dialog");
  dialog.className = "zoom-dialog";
  dialog.setAttribute("aria-label", "Diagram");
  const tools = document.createElement("div");
  tools.className = "zoom-tools";
  const plus = zoomButton("+", "zoom-in", "Zoom in");
  const minus = zoomButton("-", "zoom-out", "Zoom out");
  const reset = zoomButton("reset", "zoom-reset", "");
  const close = zoomButton("Close", "zoom-close", "");
  plus.addEventListener("click", () => zoomPress("+"));
  minus.addEventListener("click", () => zoomPress("-"));
  reset.addEventListener("click", () => zoomPress("0"));
  close.addEventListener("click", closeZoom);
  tools.append(plus, minus, reset, close);
  const view = document.createElement("div");
  view.className = "zoom-view";
  view.setAttribute("tabindex", "-1");
  const stage = document.createElement("div");
  stage.className = "zoom-stage";
  view.append(stage);
  view.addEventListener("wheel", (event) => {
    event.preventDefault();
    const box = view.getBoundingClientRect();
    const factor = event.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
    applyZoom(zoomAt(zoomState, factor, event.clientX - box.left, event.clientY - box.top));
  }, { passive: false });
  view.addEventListener("pointerdown", (event) => {
    if (event.button > 0) return;
    zoomDrag = { x: event.clientX, y: event.clientY };
    view.setPointerCapture(event.pointerId);
    view.classList.add("dragging");
  });
  view.addEventListener("pointermove", (event) => {
    if (!zoomDrag) return;
    applyZoom(panBy(zoomState, event.clientX - zoomDrag.x, event.clientY - zoomDrag.y));
    zoomDrag = { x: event.clientX, y: event.clientY };
  });
  const release = () => { zoomDrag = null; view.classList.remove("dragging"); };
  view.addEventListener("pointerup", release);
  view.addEventListener("pointercancel", release);
  dialog.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (zoomPress(event.key)) event.preventDefault();
  });
  dialog.addEventListener("click", (event) => { if (event.target === dialog) closeZoom(); });
  dialog.addEventListener("close", closedZoom);
  dialog.append(tools, view);
  document.body.append(dialog);
  zoomDialog = dialog;
  zoomView = view;
  zoomStage = stage;
}
function mermaidZoom() {
  const drawn = Array.from(out.querySelectorAll("pre.mermaid")).filter((block) => block.querySelector("svg"));
  if (!drawn.length) return;
  zoomModal();
  for (const block of drawn) {
    block.classList.add("mermaid-zoomable");
    block.setAttribute("title", ZOOM_LABEL);
    const button = zoomButton("Zoom", "mermaid-zoom", ZOOM_LABEL);
    button.setAttribute("aria-haspopup", "dialog");
    block.append(button);
    block.addEventListener("click", () => openZoom(block.querySelector("svg"), button));
  }
}
async function main() {
  if (typeof marked === "undefined") return showRaw();
  marked.use({
    breaks: true,
    renderer: {
      html: (token) => escapeHtml(token.text),
      code: (token) => token.lang === "mermaid"
        ? '<pre class="mermaid">' + escapeHtml(token.text) + "</pre>\\n"
        : "<pre><code" + codeClass(token.lang) + ">" + escapeHtml(token.text) + "</code></pre>\\n",
    },
    walkTokens: (token) => {
      if ((token.type === "link" || token.type === "image") && !SAFE_URL.test(token.href)) token.href = "";
    },
  });
  out.innerHTML = marked.parse(markdown);
  diffBlocks();
  highlightCode();
  if (typeof mermaid !== "undefined") {
    const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default" });
    try { await mermaid.run({ querySelector: "pre.mermaid" }); } catch (error) { console.error(error); }
  }
  externalLinks();
  decorateTables();
  anchors();
  structure();
  mermaidZoom();
  severityChips();
  headerGrid();
  findingBlocks();
  findingModal();
  raisedTags();
  postitColumns();
  postitEditors();
  postitPanel();
  window.addEventListener("hashchange", reveal);
  reveal();
}
main().catch((error) => { console.error(error); showRaw(); });
"""


HLJS_STYLE_LINKS = "\n".join(
    f'<link rel="stylesheet" href="{HLJS_BASE}/styles/{theme}.min.css" integrity="{sri}" crossorigin="anonymous" media="{HLJS_MEDIA[scheme]}">'
    for scheme, theme, sri in HLJS_THEMES
)
HLJS_SCRIPTS = "\n".join(
    [f'<script src="{HLJS_URL}" integrity="{HLJS_SRI}" crossorigin="anonymous"></script>']
    + [
        f'<script src="{HLJS_BASE}/languages/{name}.min.js" integrity="{sri}" crossorigin="anonymous"></script>'
        for name, sri in HLJS_LANGUAGES
    ]
)


def render_html(
    report: str,
    postit: dict | None = None,
    raised: dict[str, str | None] | None = None,
    suggestions: dict[str, str] | None = None,
    offdiff: list[str] | None = None,
) -> str:
    """The companion page of a report: its Markdown without the front matter, rendered in the browser; `postit` is the
    payload of the round's comments, which the page posts through the server `serve` opens once the user confirms the
    checked boxes, `raised` is the login that already raised the comment of each item, which the page tags in the
    Findings row, `suggestions` is the code each item can offer as a suggestion block, by item id, and `offdiff` is the
    ids of the items left out of the payload because their lines sit outside every hunk of the diff, which the page
    labels on their disabled box."""
    markdown = without_html_link(without_front_matter(report))
    payload = ""
    if postit is not None:
        payload = (
            f'<script type="application/json" id="postit">{script_json(postit_text(postit))}</script>\n'
            f'<script type="application/json" id="postit-raised">{script_json(postit_text(raised or {}))}</script>\n'
            f'<script type="application/json" id="postit-suggestions">'
            f"{script_json(postit_text(suggestions or {}))}</script>\n"
        )
        if offdiff:
            payload += f'<script type="application/json" id="postit-offdiff">{script_json(postit_text(offdiff))}</script>\n'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(report_title(markdown))}</title>
{BASE_STYLE_LINKS}
{HLJS_STYLE_LINKS}
<style>{HTML_STYLE}</style>
</head>
<body>
<main>
<div id="out"><noscript><pre>{html.escape(markdown)}</pre></noscript></div>
</main>
<script type="application/json" id="report">{script_json(markdown)}</script>
{payload}<script src="{MARKED_URL}" integrity="{MARKED_SRI}" crossorigin="anonymous"></script>
<script src="{MERMAID_URL}" integrity="{MERMAID_SRI}" crossorigin="anonymous"></script>
{HLJS_SCRIPTS}
<script>{HTML_SCRIPT}</script>
</body>
</html>
"""


def report_title(markdown: str) -> str:
    """The page title: what was reviewed (the `PR review` line of the header), else the first heading."""
    lines = markdown.split("\n")
    reviewed = next((line[2:] for line in lines if line.startswith(f"- {REPORT_TITLE}: ")), None)
    return reviewed or next((line[2:] for line in lines if line.startswith("# ")), REPORT_TITLE)
