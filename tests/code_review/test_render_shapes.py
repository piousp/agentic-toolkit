"""Cases for the postit layer of the rendered page, its editor, the suggestion control, the finding modal and the zoom of the diagram."""

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from code_review.helpers import AGENTS, FIXTURES, SCRIPTS, add_history, code_review, document, output
from support.cli import run_script
from support.paths import ROOT

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
PIPE = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
ROUND = "acme-widget-pr12-r1"
SHOW_ALL = "block,high,gap,medium,low,nit,question"
SEED = {"PYTHONHASHSEED": "0"}
T = "code-review: interpretation.json: "
HARNESS = Path(__file__).with_name("postit_page.js")


def runner_for(tmp):
    """A runner bound to the repository root and the temp dir `tmp`."""

    def runner(argv, *, cwd=None, env=None, timeout=120):
        return run_script(argv, cwd=ROOT if cwd is None else cwd, env=env, tmp=tmp, timeout=timeout)

    return runner


def work_at(directory):
    """A copy of the pipeline work dir at `directory/work` whose reports name its own diff."""
    work = directory / "work"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PIPE / "manifest.json", work / "manifest.json")
    shutil.copyfile(PIPE / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (PIPE / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    return work


def collected(run, work):
    """The work dir `work` collected and then carrying the pipeline merge file."""
    done = code_review(run, "collect", work)
    assert done.code == 0, str(done)
    add_history(work)
    shutil.copyfile(MERGE, work / "merge.json")
    return work


def judged(run, work):
    """The work dir `work` finalized, carrying the interpretation and the comments of the pipeline."""
    done = code_review(run, "finalize", work)
    assert done.code == 0, str(done)
    shutil.copyfile(PIPE / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", work / "comments.json")
    return work


def pipeline(run, directory, seed="0"):
    """A fresh copy of the pipeline fixture collected, finalized and rendered under PYTHONHASHSEED=<seed>; returns the render result and the work dir."""
    work = work_at(directory)
    shutil.copyfile(MERGE, work / "merge.json")
    environment = {"PYTHONHASHSEED": seed}
    done = code_review(run, "collect", work, env=environment)
    assert done.code == 0, str(done)
    add_history(work)
    done = code_review(run, "finalize", work, env=environment)
    assert done.code == 0, str(done)
    shutil.copyfile(PIPE / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", work / "comments.json")
    return code_review(run, "render", work, env=environment), work


def renderer():
    """The render module of the skill, on sys.path for the cases that call its functions."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return review_render


@dataclass(frozen=True)
class Shapes:
    """The renders the cases read: the golden report and page, the widened report, the bare page and the base work dir."""

    root: Path
    run: object
    report: Path
    page: Path
    report_all: Path
    bare: Path
    base: Path


@pytest.fixture(scope="session")
def shapes(tmp_path_factory):
    """The golden render, its widened copy, the page of the widened report with no payload and the base work dir."""
    root = tmp_path_factory.mktemp("render-shapes")
    run = runner_for(root)

    gold = root / "golden"
    rendered, work = pipeline(run, gold)
    assert rendered.code == 0, str(rendered)

    all_dir = root / "golden-all"
    shutil.copytree(work, all_dir / "work")
    widened = code_review(run, "render", all_dir / "work", "--show", SHOW_ALL, env=SEED)
    assert widened.code == 0, str(widened)

    base = judged(run, collected(run, work_at(root / "render-base")))

    report_all = all_dir / f"{ROUND}.md"
    bare = root / "postit-bare.html"
    bare.write_text(renderer().render_html(report_all.read_text(encoding="utf-8")), encoding="utf-8")

    return Shapes(
        root=root,
        run=run,
        report=gold / f"{ROUND}.md",
        page=gold / f"{ROUND}.html",
        report_all=report_all,
        bare=bare,
        base=base,
    )


def rendered_with(run, base, tmp_path, name, code):
    """The render result and the out dir of a copy of the base work dir whose interpretation.json `code` rewrites."""
    directory = tmp_path / f"render-{name}"
    work = directory / "work"
    shutil.copytree(base, work)
    path = work / "interpretation.json"
    scope = {"doc": document(path), "path": str(path), "json": json, "sys": sys}
    exec(code, scope)
    path.write_text(json.dumps(scope["doc"], indent=2), encoding="utf-8")
    return code_review(run, "render", work), directory


def rejected(run, shapes, tmp_path, name, code, want):
    """A render the validation refuses: exit 1, exactly the expected lines and no report beside the work dir."""
    result, directory = rendered_with(run, shapes.base, tmp_path, name, code)
    listing = sorted(entry.name for entry in directory.iterdir())

    assert result.code == 1, str(result)
    assert output(result) == want, f"got {output(result)!r}, want {want!r}"
    assert not (directory / f"{ROUND}.md").exists(), f"report written, out dir holds {listing}"
    assert not (directory / f"{ROUND}.html").exists(), f"page written, out dir holds {listing}"


def page_text(path):
    """The text of the page at `path`."""
    return Path(path).read_text(encoding="utf-8")


def prior_page(shapes, tmp_path):
    """The page of a render of the base work dir whose prior round holds a row of its own."""
    directory = tmp_path / "render-prior-page"
    work = directory / "work"
    shutil.copytree(shapes.base, work)
    manifest = document(work / "manifest.json")
    manifest["prior"] = [{"id": "r1:H1", "title": "Earlier title", "severity": "HIGH", "location": "src/a.ts:1"}]
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    doc = document(work / "interpretation.json")
    doc["prior"] = [{"id": "r1:H1", "status": "open", "reason": None, "current_id": "B1"}]
    (work / "interpretation.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")

    result = code_review(shapes.run, "render", work)
    assert result.code == 0, str(result)
    return directory / f"{ROUND}.html"


def node_case(page, kind):
    """The verdict the node harness printed for the case `kind` over `page` and the run that carried it."""
    completed = subprocess.run(
        ["node", str(HARNESS), str(page), kind], capture_output=True, text=True, timeout=300
    )
    lines = completed.stdout.strip().splitlines()
    return (lines[-1] if lines else ""), completed


def node_passes(page, kind):
    """The node case `kind` over `page` prints 1; the failure carries the whole run."""
    verdict, completed = node_case(page, kind)
    assert verdict == "1", (
        f"case {kind} over {page}: exit {completed.returncode}, verdict {verdict!r}, "
        f"stdout {completed.stdout!r}, stderr {completed.stderr!r}"
    )


# One analyzer of the CSS of the page, shared by the style cases: css_rules walks the sheet in source order, nested
# at-rules included, and css_declarations folds the plain rules into selector -> declarations.
def css_rules(style):
    """Every rule of a sheet in source order, nested at-rules walked, as (head, body); an at-rule carries its own body."""
    found = []

    def walk(text):
        pos = 0
        while True:
            opening = text.find("{", pos)
            if opening < 0:
                return
            head = " ".join(text[pos:opening].split())
            depth = 0
            for at in range(opening, len(text)):
                depth += {"{": 1, "}": -1}.get(text[at], 0)
                if depth == 0:
                    break
            body = text[opening + 1:at]
            found.append((head, body))
            if head.startswith("@"):
                walk(body)
            pos = at + 1

    walk(style)
    return found


def css_declarations(style):
    """The declarations of every plain rule: selector -> property -> value, a later rule over an earlier one."""
    rules = {}
    for head, body in css_rules(style):
        if head.startswith("@"):
            continue
        declared = [part.split(":", 1) for part in body.split(";") if ":" in part]
        for selector in head.split(","):
            rules.setdefault(" ".join(selector.split()), {}).update((k.strip(), v.strip()) for k, v in declared)
    return rules


def css_plain(style):
    """Every plain rule of a sheet in source order, as its selectors and its declarations."""
    return [
        (
            [selector.strip() for selector in head.split(",")],
            [tuple(x.strip() for x in part.split(":", 1)) for part in body.split(";") if ":" in part],
        )
        for head, body in css_rules(style)
        if not head.startswith("@")
    ]


def script_diff(page, bare):
    """1 when the page carries the payload, the raised items and the suggestions once each, and three script elements more than the bare page."""
    extra = 3 + page.count('id="postit-offdiff"')
    return (
        1
        if page.count('id="postit-offdiff"') <= 1
        and page.count("<script") == bare.count("<script") + extra
        and page.count("</script>") == bare.count("</script>") + extra
        and page.count('id="postit"') == 1
        and page.count('id="postit-raised"') == 1
        and page.count('id="postit-suggestions"') == 1
        and 'id="postit"' not in bare
        and 'id="postit-raised"' not in bare
        and 'id="postit-suggestions"' not in bare
        and "postit-blocked" not in page
        else 0
    )


def payload_element(page, name):
    """The document the payload element `name` of `page` decodes to, or None when the page holds no single one."""
    found = re.findall(r'<script type="application/json" id="' + name + r'">(.*?)</script>', page, re.S)
    return None if len(found) != 1 else json.loads(json.loads(found[0]))


def payload_check(bare, page):
    """1 when the payload element decodes to the document it was built from and the bare page carries no such element."""
    without, with_payload = page_text(bare), page_text(page)
    got = payload_element(with_payload, "postit")
    raised = payload_element(with_payload, "postit-raised")
    if got is None or raised is None or payload_element(without, "postit") is not None:
        return 0
    if payload_element(without, "postit-raised") is not None:
        return 0
    if list(got) != ["schema", "target", "round", "head_sha", "report", "event", "body", "comments"]:
        return 0
    if got["schema"] != "pablo-code-review/postit/v3" or got["event"] != "COMMENT" or got["body"] != "":
        return 0
    if got["report"] != f"{ROUND}.md" or got["round"] != 1:
        return 0
    if any(
        sorted(comment) != ["draft", "edited", "end", "id", "path", "severity", "start"]
        or comment["edited"] is not False
        for comment in got["comments"]
    ):
        return 0
    if ",".join(comment["id"] for comment in got["comments"]) != "B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q4":
        return 0
    if payload_element(with_payload, "postit-offdiff") != ["Q2", "Q3"]:
        return 0
    if payload_element(without, "postit-offdiff") is not None:
        return 0
    if raised != {"H2": "jdoe"}:
        return 0
    suggestions = payload_element(with_payload, "postit-suggestions")
    if payload_element(without, "postit-suggestions") is not None or suggestions is None:
        return 0
    if ",".join(suggestions) != "B1,H1,H2,L1,G1":
        return 0
    if suggestions["B1"].split("\n")[0] != "const requestId = idempotencyKey(order.id);" or "```" in suggestions["B1"]:
        return 0
    return 1 if [comment["start"] for comment in got["comments"][:2]] == [30, 2] and got["comments"][0]["end"] == 32 else 0


def suggestion_style(style):
    """1 when the note and label of the suggestion control take their size from the font tokens, in no pixels and with no !important."""
    rules = css_declarations(style)
    note = rules.get(".postit-suggest-note", {})
    label = rules.get(".postit-suggest-label", {})
    mine = [decl for selector, decl in rules.items() if "postit-suggest" in selector]
    return (
        1
        if note.get("font-size") == "var(--fs-min)"
        and label.get("font-size") == "var(--fs-ui)"
        and ".postit-suggestion" in rules
        and not any("px" in value for decl in mine for value in decl.values())
        and "!important" not in style
        else 0
    )


def confirm_dialog_style(style):
    """1 when the confirm dialog scrolls, wraps its bodies, hides an empty hint and warning and takes its sizes from the tokens."""
    rules = css_declarations(style)
    body = rules.get(".postit-confirm-body", {})
    card = rules.get(".postit-confirm", {})
    mine = [
        decl
        for selector, decl in rules.items()
        if selector.startswith(".postit-confirm")
        or "postit-warning" in selector
        or "postit-hint" in selector
        or "postit-action" in selector
    ]
    sizes = [decl["font-size"] for decl in mine if "font-size" in decl]
    return (
        1
        if body.get("white-space") == "pre-wrap"
        and body.get("overflow") == "auto"
        and body.get("max-height") == "12rem"
        and rules.get(".postit-warning:empty", {}).get("display") == "none"
        and rules.get(".postit-hint:empty", {}).get("display") == "none"
        and card.get("overflow") == "auto"
        and card.get("width") == "min(92vw, 44rem)"
        and "max-height: 90vh; max-height: 90dvh" in style
        and ".postit-confirm p" not in rules
        and ".postit-confirm-title" in rules
        and bool(sizes)
        and all(size in ("var(--fs-min)", "var(--fs-ui)") for size in sizes)
        and not any("px" in decl.get("font-size", "") for decl in mine)
        and "!important" not in style
        else 0
    )


def editor_style(style):
    """1 when the field of the editor is a full-width box over its tokens, with a minimum height, a vertical resize and a painted label."""
    rules = css_declarations(style)
    area = rules.get(".postit-editor-area", {})
    label = rules.get(".postit-editor-label", {})
    editor = rules.get(".postit-editor", {})
    if rules.get(".postit-editor") is None:
        return 0
    if "border-box" not in area.get("box-sizing", ""):
        return 0
    if "100%" not in area.get("width", "") or not area.get("min-height"):
        return 0
    if "vertical" not in area.get("resize", ""):
        return 0
    if "monospace" not in area.get("font-family", ""):
        return 0
    if "var(--fg)" not in area.get("color", "") or "var(--bg)" not in area.get("background", ""):
        return 0
    if "var(--line)" not in area.get("border", "") and "var(--line)" not in area.get("border-color", ""):
        return 0
    if "none" in area.get("display", "") or "hidden" in area.get("visibility", ""):
        return 0
    if label.get("display") not in ("block", "flex") or "var(--muted)" not in label.get("color", ""):
        return 0
    return 1 if editor.get("display") in ("block", "grid", "flex") else 0


def network_check(text):
    """1 when the only network use of the page is one fetch of the post path, an address of its own."""
    scripts = re.findall(r"<script>(.*?)</script>", text, re.S)
    js = scripts[-1] if scripts else ""
    path = re.search(r'const POST_URL = "([^"]*)";', js)
    if not path or not path.group(1).startswith("/"):
        return 0
    if len(re.findall(r"fetch\(", text)) != 1 or "fetch(POST_URL," not in js:
        return 0
    return 0 if re.search(r"XMLHttpRequest|sendBeacon|WebSocket|EventSource", js) else 1


def no_download_check(text):
    """1 when the page hands nothing to the download machinery of the browser."""
    scripts = re.findall(r"<script>(.*?)</script>", text, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    forbidden = [
        "new Blob(",
        "createObjectURL",
        "revokeObjectURL",
        ".download",
        "[download]",
        "-postit.json",
        "postitFileName",
        "DOWNLOAD_URL_LIFETIME_MS",
    ]
    return 1 if not any(token in js for token in forbidden) else 0


def escape_check(source):
    """1 when a draft closing a script element round-trips through the payload element and builds no live markup."""
    payload = {
        "schema": "pablo-code-review/postit/v1",
        "target": "https://git.example.test/acme/widget/pull/12",
        "round": 1,
        "head_sha": "0123456789abcdef0123456789abcdef01234567",
        "report": f"{ROUND}.md",
        "comments": [
            {
                "id": "B1",
                "severity": "BLOCK",
                "path": "src/pay.ts",
                "start": 30,
                "end": None,
                "draft": "Close </script><!-- and & here",
            }
        ],
    }
    bare = renderer().render_html(source)
    page = renderer().render_html(source, payload)
    found = re.findall(r'<script type="application/json" id="postit">(.*?)</script>', page, re.S)
    if len(found) != 1 or "<" in found[0] or "&" in found[0] or "<!--" in page:
        return 0
    if json.loads(json.loads(found[0])) != payload:
        return 0
    return 1 if page.count("<script") == bare.count("<script") + 3 and page.count("</script>") == bare.count("</script>") + 3 else 0


def js_block(source, name):
    """The text of the JavaScript function `name` of `source`, from its signature to its closing brace."""
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""


def modal_source_check(path):
    """1 when the bar keeps Flow and Findings, the modal runs between findingBlocks and postitColumns and it moves the nodes."""
    page = page_text(path)
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    if not re.search(r'const OPEN_SECTIONS = \["Flow", "Findings"\];', js):
        return 0
    jumps = re.search(r"const JUMP = (\[[^\n;]*\]);", js)
    if not jumps or json.loads(jumps.group(1)) != [["Flow", "flow"], ["Findings", "findings"]]:
        return 0
    body = js_block(js, "main")
    order = [body.find(call) for call in ("findingBlocks();", "findingModal();", "postitColumns();")]
    if any(at < 0 for at in order) or order != sorted(order) or len(set(order)) != 3:
        return 0
    moved = js_block(js, "findingModal")
    return 1 if "marked" not in moved and "innerHTML" not in moved and "cloneNode" not in moved else 0


def modal_style(style):
    """1 when the dialog, its backdrop, its close button, the hidden finding and the row are painted over the tokens and print hides the dialog."""
    if "!important" in style:
        return 0
    rules = css_declarations(style)
    dialog = rules.get(".finding-dialog", {})
    if "var(--bg)" not in dialog.get("background", "") or "var(--fg)" not in dialog.get("color", ""):
        return 0
    if "var(--line)" not in dialog.get("border", "") and "var(--line)" not in dialog.get("border-color", ""):
        return 0
    backdrop = rules.get(".finding-dialog::backdrop", {})
    close = rules.get(".finding-close", {})
    row = rules.get(".finding-row", {})
    hidden = rules.get("[hidden]", {})
    if not backdrop.get("background") or not close.get("border") or not close.get("background"):
        return 0
    if "pointer" not in row.get("cursor", "") or "none" not in hidden.get("display", ""):
        return 0
    dark = [body for head, body in css_rules(style) if head == "@media (prefers-color-scheme: dark)"]
    if not any(re.search(r"[.]finding-dialog::backdrop\s*\{[^{}]*background", each) for each in dark):
        return 0
    printed = [body for head, body in css_rules(style) if head == "@media print"]
    return 1 if printed and re.search(r"[.]finding-dialog[^{}]*\{[^{}]*display:\s*none", printed[0]) else 0


def zoom_style(style):
    """1 when the zoom styles paint the dialog, the pill and the view over the tokens, size the dialog in viewport units and print hides both."""
    base = style.split("@media print")[0]
    rules = css_declarations(base)
    each = css_plain(base)

    def own(name):
        return [decls for selectors, decls in each if selectors == [name]]

    if rules.get(".mermaid-zoomable", {}).get("cursor") != "zoom-in" or rules[".mermaid-zoomable"].get("position") != "relative":
        return 0
    pill = rules.get(".mermaid-zoom", {})
    if pill.get("position") != "absolute" or pill.get("min-height") != "var(--hit)":
        return 0
    if not pill.get("font-size", "").startswith("var(--fs-"):
        return 0
    card = [decls for selectors, decls in each if {".finding-dialog", ".postit-confirm", ".zoom-dialog"} <= set(selectors)]
    if len(card) != 1 or [v for k, v in card[0] if k == "border-radius"] != ["10px"]:
        return 0
    sized = own(".zoom-dialog")
    if len(sized) != 1 or ("width", "96vw") not in sized[0] or [v for k, v in sized[0] if k == "height"] != ["92vh", "92dvh"]:
        return 0
    if any(k == "display" for k, _ in sized[0]):
        return 0
    opened = rules.get(".zoom-dialog[open]", {})
    if opened.get("display") != "flex" or opened.get("flex-direction") != "column":
        return 0
    view = rules.get(".zoom-view", {})
    if view.get("overflow") != "hidden" or view.get("touch-action") != "none" or view.get("cursor") != "grab":
        return 0
    if rules.get(".zoom-view.dragging", {}).get("cursor") != "grabbing" or rules.get(".zoom-stage", {}).get("transform-origin") != "0 0":
        return 0
    svg = rules.get(".zoom-stage svg", {})
    if [svg.get(k) for k in ("width", "height", "max-width")] != ["100%", "100%", "none"]:
        return 0
    printed = [body for head, body in css_rules(style) if head == "@media print"]
    hidden = css_declarations(printed[0]) if printed else {}
    return 1 if all(hidden.get(name, {}).get("display") == "none" for name in (".zoom-dialog", ".mermaid-zoom")) else 0


# The validation of interpretation.json through render: a wrongly shaped value exits 1 with its violation and writes nothing.

def test_an_edge_without_from_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: an edge without from is rejected"""
    rejected(run, shapes, tmp_path, "shape-edge-from", 'del doc["mermaid"]["edges"][0]["from"]', f'{T}mermaid.edges[0]: missing key "from"')


def test_an_edge_without_to_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: an edge without to is rejected"""
    rejected(run, shapes, tmp_path, "shape-edge-to", 'del doc["mermaid"]["edges"][1]["to"]', f'{T}mermaid.edges[1]: missing key "to"')


def test_an_edge_without_label_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: an edge without label is rejected"""
    rejected(run, shapes, tmp_path, "shape-edge-label", 'del doc["mermaid"]["edges"][0]["label"]', f'{T}mermaid.edges[0]: missing key "label"')


def test_an_edge_end_that_is_not_a_string_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: an edge end that is not a string is rejected"""
    rejected(
        run,
        shapes,
        tmp_path,
        "shape-edge-end-type",
        'doc["mermaid"]["edges"][0]["from"] = ["n2"]',
        f"{T}mermaid.edges[0].from: must be a node id string",
    )


def test_an_edge_label_that_is_not_a_string_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: an edge label that is not a string is rejected"""
    rejected(
        run,
        shapes,
        tmp_path,
        "shape-edge-label-type",
        'doc["mermaid"]["edges"][0]["label"] = 5',
        f"{T}mermaid.edges[0].label: label must be null or 1-40 characters from A-Za-z0-9 .,:/_()+=?!'-",
    )


def test_a_mermaid_object_without_nodes_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: a mermaid object without nodes is rejected"""
    rejected(run, shapes, tmp_path, "shape-mermaid-nodes", 'del doc["mermaid"]["nodes"]', f'{T}mermaid: missing key "nodes"')


def test_a_mermaid_object_without_edges_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: a mermaid object without edges is rejected"""
    rejected(run, shapes, tmp_path, "shape-mermaid-edges", 'del doc["mermaid"]["edges"]', f'{T}mermaid: missing key "edges"')


def test_a_node_label_that_is_not_a_string_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: a node label that is not a string is rejected"""
    rejected(
        run,
        shapes,
        tmp_path,
        "shape-node-label-type",
        'doc["mermaid"]["nodes"]["n1"] = 5',
        f"{T}mermaid.nodes.n1: label must be 1-60 characters from A-Za-z0-9 .,:/_()+=?!'-",
    )


def test_items_that_are_not_an_object_are_rejected(run, shapes, tmp_path):
    """pablo-code-review render: items that is not an object is rejected"""
    rejected(run, shapes, tmp_path, "shape-items-type", 'doc["items"] = ["B1"]', f"{T}items: must be an object")


def test_an_interpretation_that_is_not_an_object_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: an interpretation that is not an object is rejected"""
    rejected(run, shapes, tmp_path, "shape-top-level", "doc = [doc]", f"{T}$: must be an object")


def test_an_existing_comment_that_is_not_an_id_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: an existing_comment that is not an id is rejected"""
    rejected(
        run,
        shapes,
        tmp_path,
        "shape-existing-comment-type",
        'doc["items"]["H2"]["existing_comment"] = [9001]',
        f"{T}items.H2.existing_comment: comment id [9001] is not in comments.json",
    )


def test_a_prior_row_whose_id_is_not_a_string_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: a prior row whose id is not a string is rejected"""
    rejected(
        run,
        shapes,
        tmp_path,
        "shape-prior-id-type",
        'doc["prior"] = [{"id": ["P1"], "status": "open", "reason": None, "current_id": None}]',
        f"{T}prior[0].id: must be a string",
    )


def test_a_prior_row_whose_current_id_is_not_a_string_is_rejected(run, shapes, tmp_path):
    """pablo-code-review render: a prior row whose current_id is not a string is rejected"""
    rejected(
        run,
        shapes,
        tmp_path,
        "shape-prior-current-id-type",
        'doc["prior"] = [{"id": "P1", "status": "open", "reason": None, "current_id": ["H1"]}]',
        f"{T}prior: unknown id P1\n{T}prior[0].current_id: must be null or a string",
    )


# The postit layer of the page: the payload of the round, its script elements, the column of boxes and the module that
# reads them. The page reads the payload and never decides eligibility: which item is posteable is settled upstream.

def test_the_page_carries_the_payload_of_the_round_and_the_logins_of_the_items_already_raised(shapes):
    """pablo-code-review render: the page carries the payload of the round and the logins of the items already raised, each once, and the page of a round with no payload holds three script elements fewer"""
    page, bare = page_text(shapes.page), page_text(shapes.bare)
    diff = script_diff(page, bare)
    assert diff == 1, (
        "the payload element or the element of the raised items is missing or doubled, they decode to something else, "
        "or the page of a round without them did not hold exactly three script elements fewer"
    )
    checked = payload_check(shapes.bare, shapes.page)
    assert checked == 1, f"the payload of {shapes.page} against the bare page {shapes.bare}"


# The tables: the column of boxes belongs to the findings tables, the ones whose head is the five names of a section.

@pytest.mark.node
def test_the_boxes_column_goes_to_the_four_findings_tables(shapes, tmp_path):
    """pablo-code-review render: the boxes column goes to the four findings tables, never to the FYI table or the prior rounds table"""
    node_passes(prior_page(shapes, tmp_path), "columns")
    assert "Post it" in page_text(shapes.page), "the head of a findings table is not the one the column reads"


@pytest.mark.node
def test_the_head_and_the_cells_of_the_column_go_to_the_four_findings_tables_alone(shapes):
    """pablo-code-review render: the head and the cells of the column go to the four findings tables alone, every row with its box and the item the payload left out disabled, and a findings head missing a column gets neither"""
    node_passes(shapes.page, "columns-dom")


@pytest.mark.node
def test_every_row_carries_an_unchecked_box(shapes):
    """pablo-code-review render: every row carries an unchecked box, enabled for the item the payload holds whatever its locations, its draft and a comment already raised"""
    node_passes(shapes.page, "cells")
    page = page_text(shapes.page)
    for token in ("box.disabled = !postable;", "const box = postitBox(id);", "cell.append(box);"):
        assert token in page, f"the page carries no {token!r}"


@pytest.mark.node
def test_the_box_of_an_off_diff_item_is_disabled_and_labelled(shapes):
    """pablo-code-review render: the box of an item the payload left out for a line outside the diff is disabled and labelled not on a changed line, and a range target keeps its own label"""
    node_passes(shapes.page, "offdiff-box")
    assert "not on a changed line" in page_text(shapes.page), "the page carries no off-diff label"


@pytest.mark.node
def test_the_page_of_a_round_with_an_off_diff_item_reads_the_off_diff_element(shapes):
    """pablo-code-review render: the page of a round with an off-diff item reads the postit-offdiff element, the item has no postable box and the review dialog never lists it"""
    node_passes(shapes.page, "post-offdiff")
    assert "postit-offdiff" in page_text(shapes.page), "the page carries no postit-offdiff element"


@pytest.mark.node
def test_the_boxes_of_an_item_with_no_draft_and_of_a_raised_one_are_enabled(shapes):
    """pablo-code-review render: the boxes of an item with no draft and of a raised one are enabled, and a box of a page with no payload is disabled and labelled as a range target"""
    node_passes(shapes.page, "labels")


@pytest.mark.node
def test_the_title_cell_of_a_raised_row_carries_the_tag(shapes):
    """pablo-code-review render: the Title cell of a raised row carries the tag already raised by the login, or already raised without one, as text and in no other row"""
    node_passes(shapes.page, "raised-tags")


@pytest.mark.node
def test_each_severity_chip_reads_its_severity_word_as_text(shapes):
    """pablo-code-review render: each severity chip reads its severity word as text, in its own class"""
    node_passes(shapes.page, "sev-text")


@pytest.mark.node
def test_the_box_of_an_item_the_payload_holds_is_enabled_though_it_cites_two_locations(shapes):
    """pablo-code-review render: the box of an item the payload holds is enabled though the item cites two locations, or none"""
    node_passes(shapes.page, "payload-locations")


@pytest.mark.node
def test_the_box_of_an_item_the_payload_left_out_stays_out_of_the_sync(shapes):
    """pablo-code-review render: the box of an item the payload left out stays out of the sync and never counts as ticked, while the button no longer depends on ticks"""
    node_passes(shapes.page, "off-boxes")


@pytest.mark.node
def test_the_finding_modal_carries_no_checkbox(shapes):
    """pablo-code-review render: the finding modal carries no checkbox: one Add to review button after each heading, the table box staying in step with it"""
    page = page_text(shapes.page)
    assert "heading.prepend(postitBox(found[1]));" not in page, "the heading still prepends a box"
    assert "if (POSTIT_IDS.has(found[1]))" not in page, "the modal still guards a box of its own"
    node_passes(shapes.page, "review-dom")
    node_passes(shapes.page, "sync")


@pytest.mark.node
def test_ticking_include_suggestion_marks_the_finding_for_posting(shapes):
    """pablo-code-review render: ticking Include suggestion on a postable finding marks it for posting, the button flips to Remove from review, the Review dialog lists it, and unticking leaves it marked"""
    node_passes(shapes.page, "review-suggest")


@pytest.mark.node
def test_include_suggestion_on_a_finding_with_no_suggestion_control_marks_nothing(shapes):
    """pablo-code-review render: Include suggestion on a finding with no suggestion control marks nothing"""
    node_passes(shapes.page, "review-nosuggest")


@pytest.mark.node
def test_the_review_button_toggles_the_post_state_of_the_table_box(shapes):
    """pablo-code-review render: the review button toggles the post state of the table box, closes the modal and reads Add to review or Remove from review each time the modal opens"""
    node_passes(shapes.page, "review-toggle")


@pytest.mark.node
def test_the_button_of_a_finding_already_raised_by_someone_stays_enabled(shapes):
    """pablo-code-review render: the button of a finding already raised by someone stays enabled and toggles it"""
    node_passes(shapes.page, "review-raised")


@pytest.mark.node
def test_the_button_of_a_finding_not_on_a_changed_line_is_disabled(shapes):
    """pablo-code-review render: the button of a finding not on a changed line is disabled, carries the reason, has no handler and the finding has no suggestion control"""
    node_passes(shapes.page, "review-off")


@pytest.mark.node
def test_a_click_on_the_padding_of_the_post_cell_toggles_its_box(shapes):
    """pablo-code-review render: a click on the padding of the post cell toggles its box without opening the modal, a click on the row still opens it"""
    node_passes(shapes.page, "cell-hit")


@pytest.mark.node
def test_the_floating_button_is_absent_when_the_payload_holds_no_comment(shapes):
    """pablo-code-review render: the floating button is absent when the payload holds no comment"""
    node_passes(shapes.page, "panel-empty")


@pytest.mark.node
def test_the_floating_button_reads_review_and_carries_a_status_line(shapes):
    """pablo-code-review render: the floating button reads Review..., is enabled on a served page with no tick and carries a status line"""
    node_passes(shapes.page, "panel-ready")


@pytest.mark.node
def test_a_page_opened_from_a_served_address_is_enabled_with_no_tick(shapes):
    """pablo-code-review render: on a page opened from a served address the Review... button is enabled with no tick, with no status, and sends nothing"""
    node_passes(shapes.page, "post-served")


@pytest.mark.node
def test_a_page_opened_from_disk_keeps_the_button_disabled(shapes):
    """pablo-code-review render: a page opened from disk keeps the button disabled with a status that says posting needs the page opened by serve"""
    node_passes(shapes.page, "post-file")


@pytest.mark.node
def test_a_page_opened_from_a_served_address_with_no_token_keeps_the_button_disabled(shapes):
    """pablo-code-review render: a page opened from a served address with no token in it keeps the button disabled with the serve sentence"""
    node_passes(shapes.page, "post-notoken")


@pytest.mark.node
def test_a_page_opened_from_disk_with_a_token_keeps_the_button_disabled(shapes):
    """pablo-code-review render: a page opened from disk with a token in its query still keeps the button disabled with the serve sentence"""
    node_passes(shapes.page, "post-filetoken")


@pytest.mark.node
def test_the_press_opens_a_dialog_naming_the_target_and_count(shapes):
    """pablo-code-review render: the press opens a dialog naming the target and count, listing every ticked comment with its id, severity, location and body, offering the three actions with Comment selected, and Cancel sends nothing"""
    node_passes(shapes.page, "post-dialog")


@pytest.mark.node
def test_the_bodies_of_the_dialog_are_text(shapes):
    """pablo-code-review render: the bodies of the dialog are text, an edited body shows as typed and a blank one reads (empty)"""
    node_passes(shapes.page, "post-bodies-text")


@pytest.mark.node
def test_the_chosen_action_names_the_send_button_and_shows_its_warning(shapes):
    """pablo-code-review render: the chosen action names the send button and shows its warning, and Comment clears the warning"""
    node_passes(shapes.page, "post-action")


@pytest.mark.node
def test_with_no_ticked_comment_the_dialog_lists_none(shapes):
    """pablo-code-review render: with no ticked comment the dialog lists none, and the send button follows the rules of the server for each action, with a hint when it is disabled"""
    node_passes(shapes.page, "post-zero")


@pytest.mark.node
def test_post_review_sends_one_request_with_the_selection(shapes):
    """pablo-code-review render: Post review sends one request with the selection, the chosen action and the typed review body, and shows that it is posting"""
    node_passes(shapes.page, "post-send")


@pytest.mark.node
def test_a_posted_review_shows_its_action_and_count(shapes):
    """pablo-code-review render: a posted review shows its action and count, one link to the review, a row per comment, and disables the button for good"""
    node_passes(shapes.page, "post-posted")


@pytest.mark.node
def test_a_failed_review_shows_the_error_of_gh_as_text(shapes):
    """pablo-code-review render: a failed review shows The review was not posted with the error of gh as text and leaves posting open"""
    node_passes(shapes.page, "post-failed")


@pytest.mark.node
def test_the_typed_review_body_survives_a_cancel(shapes):
    """pablo-code-review render: the typed review body survives a Cancel, and the action returns to Comment on every opening"""
    node_passes(shapes.page, "post-persist")


@pytest.mark.node
def test_a_rejected_selection_shows_nothing_was_posted(shapes):
    """pablo-code-review render: a rejected selection shows Nothing was posted and each problem line, and leaves the button enabled"""
    node_passes(shapes.page, "post-rejected")


@pytest.mark.node
def test_one_ticked_box_asks_for_a_review_with_one_comment_in_the_singular(shapes):
    """pablo-code-review render: one ticked box asks for a review with 1 comment, in the singular"""
    node_passes(shapes.page, "post-single")


@pytest.mark.node
def test_a_review_url_that_is_not_http_or_https_gets_a_link_with_no_href(shapes):
    """pablo-code-review render: a review url that is not http or https gets a link with no href, rel or target"""
    node_passes(shapes.page, "post-links")


@pytest.mark.node
def test_a_403_answer_says_the_server_refused_the_request(shapes):
    """pablo-code-review render: a 403 answer says the server refused the request with its status and leaves the button enabled"""
    node_passes(shapes.page, "post-403")


@pytest.mark.node
def test_a_server_that_cannot_be_reached_says_the_session_ended(shapes):
    """pablo-code-review render: a server that cannot be reached says the session ended after posting or after its timeout"""
    node_passes(shapes.page, "post-down")


def test_the_page_carries_no_clipboard_call(shapes):
    """pablo-code-review render: the page carries no clipboard call, no fallback field and no Copy checked comments text"""
    found = re.search(
        r"navigator\.clipboard|postit-fallback|postitField|postitFallback|Copy checked comments", page_text(shapes.page)
    )
    assert found is None, f"the page still carries {found.group(0)!r}"


# A posteable finding carries an editor in place of its blockquote, its value the draft the payload holds rather than the
# text the page found in the markup; the raised item has no +1 blockquote left and its editor holds the +1 draft.

@pytest.mark.node
def test_every_posteable_finding_carries_a_labelled_editor_holding_its_payload_draft(shapes):
    """pablo-code-review render: every posteable finding, the raised one included, carries a labelled editor holding its payload draft in place of the blockquote"""
    node_passes(shapes.page, "editor-only")


# An item with no draft: an empty labelled editor at the end of its section, the typed text as the draft of an edited
# comment, and a ticked item nobody typed in as a null draft that is not edited.

@pytest.mark.node
def test_an_item_with_no_draft_gets_an_empty_labelled_editor(shapes):
    """pablo-code-review render: an item with no draft gets an empty labelled editor at the end of its section, and what is typed in it reaches the selection as an edited draft"""
    node_passes(shapes.page, "editor-empty")


@pytest.mark.node
def test_a_ticked_item_with_no_draft_nobody_typed_in_goes_to_the_selection_with_a_null_draft(shapes):
    """pablo-code-review render: a ticked item with no draft nobody typed in goes to the selection with a null draft and edited false"""
    node_passes(shapes.page, "editor-empty-untouched")


# The suggestion control of a finding: the helpers that add and remove the block, the box that is enabled only with a fix
# and a line, the toggle that writes the draft the way typing does, and its place before the editor.

@pytest.mark.node
def test_the_suggestion_helpers_add_one_block_to_a_text(shapes):
    """pablo-code-review render: the suggestion helpers add one block to a text, take the first one out with its blank line, and leave every other text as it was"""
    node_passes(shapes.page, "sugg-text")


@pytest.mark.node
def test_the_suggestion_box_is_enabled_only_for_an_item_with_a_fix_and_a_line(shapes):
    """pablo-code-review render: the suggestion box is unchecked and enabled only for an item with a fix and a line, and a disabled one says why in its label and its text"""
    node_passes(shapes.page, "sugg-box")


@pytest.mark.node
def test_ticking_the_suggestion_box_appends_the_fix_block_to_the_draft(shapes):
    """pablo-code-review render: ticking the suggestion box appends the fix block to the draft as an edit, and unticking returns the draft unedited"""
    node_passes(shapes.page, "sugg-toggle")


@pytest.mark.node
def test_ticking_and_unticking_the_suggestion_box_keeps_the_text_typed_before(shapes):
    """pablo-code-review render: ticking and unticking the suggestion box keeps the text typed before, still an edit"""
    node_passes(shapes.page, "sugg-typed")


@pytest.mark.node
def test_the_suggestion_box_follows_the_text_of_the_editor(shapes):
    """pablo-code-review render: the suggestion box follows the text of the editor and a second tick leaves one block"""
    node_passes(shapes.page, "sugg-follow")


@pytest.mark.node
def test_an_item_with_no_draft_gets_the_block_alone(shapes):
    """pablo-code-review render: an item with no draft gets the block alone, and its suggestion control stands right before the editor, which stays last in the section"""
    node_passes(shapes.page, "sugg-empty")


def test_the_suggestion_control_styles_its_note_and_label_from_the_font_tokens():
    """pablo-code-review render: the suggestion control styles its note and label from the font tokens, in no pixels and with no !important"""
    got = suggestion_style(renderer().HTML_STYLE)
    assert got == 1, "the note or label font size is not a token, a size is in pixels, or the sheet carries !important"


def test_the_confirm_dialog_scrolls_and_wraps_the_bodies():
    """pablo-code-review render: the confirm dialog scrolls, is wide enough for the bodies, wraps them, hides an empty hint and warning, and takes its sizes from the tokens"""
    got = confirm_dialog_style(renderer().HTML_STYLE)
    assert got == 1, (
        "the dialog does not scroll or has the old width, the body does not wrap or scroll, an empty hint or warning shows, "
        "the old p rule survives, a size is not a token or is in pixels, or the sheet carries !important"
    )


# The blockquote a browser hands the page starts its text with a newline, the paragraph of the draft sitting on the line
# after the tag: the editor takes its place all the same, so the page of a real browser keeps the editors the tree shows.

@pytest.mark.node
def test_every_posteable_finding_carries_its_editor_though_the_blockquote_starts_with_a_newline(shapes):
    """pablo-code-review render: every posteable finding carries its editor in place of the blockquote though the text of that blockquote starts with a newline, as a browser hands it"""
    node_passes(shapes.page, "editor-newline")


# What the editor writes is what the page copies: the selection carries the live text as the draft of its comment, and the
# edited mark only where that text differs from the payload of the round, which stays as it was written.

@pytest.mark.node
def test_a_draft_rewritten_in_its_editor_reaches_the_selection(shapes):
    """pablo-code-review render: a draft rewritten in its editor reaches the selection and the body of the request as an edited comment, and a draft nobody touched stays the payload one, unedited"""
    node_passes(shapes.page, "editor-selection")


# The dialog closes and opens again over the same section, so the editor keeps what was written in it; a text put back as
# the report wrote it stops counting as edited, whatever the way it was typed.

@pytest.mark.node
def test_closing_and_reopening_the_finding_keeps_the_text_of_its_editor(shapes):
    """pablo-code-review render: closing and reopening the finding keeps the text of its editor, and a text put back as the payload holds it returns an unedited comment"""
    node_passes(shapes.page, "editor-reopen")


# Two ids marked in the reverse order, one of them rewritten: the selection keeps the order of the payload and the edited
# mark of the one a reader rewrote alone.

@pytest.mark.node
def test_a_mixed_selection_comes_out_in_the_order_of_the_payload(shapes):
    """pablo-code-review render: a mixed selection comes out in the order of the payload, the edited mark on the rewritten comment alone"""
    node_passes(shapes.page, "editor-mixed")


# The body of the request is the document of the selection, the edited draft included, and a refusal leaves the button enabled.

@pytest.mark.node
def test_the_request_carries_the_edited_selection(shapes):
    """pablo-code-review render: the request carries the edited selection and a refused one leaves the button enabled for another press"""
    node_passes(shapes.page, "editor-post")


# A round that admits no posting opens no editor and enables no box, and each box is labelled a range target.

@pytest.mark.node
def test_a_round_with_no_payload_opens_no_editor(shapes):
    """pablo-code-review render: a round with no payload opens no editor, no bar and no enabled box, and each box is labelled a range target"""
    node_passes(shapes.page, "editor-unpostable")


# A draft carrying markup closes no element and builds none: it reaches the request as the text of a JSON string, and the
# page it was typed in gains no node from it.

@pytest.mark.node
def test_an_edited_draft_closing_a_script_element_is_posted_as_text(shapes):
    """pablo-code-review render: an edited draft closing a script element and carrying tags is posted as text and builds no node in the page"""
    node_passes(shapes.page, "editor-hostile")


# A draft of white space only is posted as it was typed, since the page trims nothing: the command refuses the body the
# selection then carries, which the cases of the edited draft above already pin.

@pytest.mark.node
def test_a_draft_of_white_space_only_is_posted_as_it_was_typed(shapes):
    """pablo-code-review render: a draft of white space only is posted as it was typed and the page repairs nothing"""
    node_passes(shapes.page, "editor-blank")


# The editor of a draft is a field of the page and not a bare textarea: a full-width box over the tokens of the page, a
# minimum height it grows from by hand, in the monospaced face the code of the report is written in, under a label of its
# own that is painted and not hidden.

def test_the_editor_of_a_draft_is_a_full_width_field_of_the_page():
    """pablo-code-review render: the editor of a draft is a full-width field of the page over its tokens, a minimum height and a vertical resize, in the monospaced face, under a painted label"""
    got = editor_style(renderer().HTML_STYLE)
    assert got == 1, (
        "the field of the editor lost its own class, its box-sizing, its full width, its minimum height, its vertical "
        "resize, its monospaced face, its tokens or its box, or its label is unpainted or hidden"
    )


# The only network use of the page is the one post of the confirmed selection: one fetch with the post path, a path that is
# not an absolute address, and no other way out of the page.

def test_the_page_reaches_the_network_only_by_one_fetch_of_the_post_path(shapes):
    """pablo-code-review render: the page reaches the network only by one fetch of the post path"""
    got = network_check(page_text(shapes.page))
    assert got == 1, (
        "the page carries no fetch of the post path, more than one fetch, an absolute address for it, or another way out of the page"
    )


# The page hands nothing to the browser's download machinery: the button posts, so no blob, no object url and no link with a
# download attribute survive, and no name of a file is derived from the report of the round.

def test_the_page_keeps_no_download_path(shapes):
    """pablo-code-review render: the page keeps no download path, no blob, no object url, no link with a download attribute and no file name"""
    got = no_download_check(page_text(shapes.page))
    assert got == 1, (
        "the page still builds a blob, an object url or a link with a download attribute, or it still derives the name of a file from the report"
    )


# Two ids marked, the last one first: the document the button saves keeps the round, the target, the head and the report of
# the payload, and its comments are those two in the order of the payload, each with its own draft.

@pytest.mark.node
def test_the_selection_keeps_the_round_the_target_the_head_and_the_report_of_the_payload(shapes):
    """pablo-code-review render: the selection keeps the round, the target, the head and the report of the payload, and only the comments of the marked ids, in the order of the payload and with their draft"""
    node_passes(shapes.page, "selection")


@pytest.mark.node
def test_a_round_with_no_postable_draft_carries_no_postit_head(shapes):
    """pablo-code-review render: a round with no postable draft carries no postit head and no postit cell in its findings tables"""
    node_passes(shapes.page, "empty-columns")


# Every jump of the bar lands somewhere: for each entry of JUMP, the section of the page that carries its heading has
# that target as its id, so the anchor of the bar is never inert.

@pytest.mark.node
def test_every_entry_of_the_jump_bar_names_an_id_the_page_gives_to_a_section(shapes):
    """pablo-code-review render: every entry of the JUMP bar names an id the page gives to a section"""
    node_passes(shapes.page, "jumps")


# The payload element escapes its text: a draft that closes a script element, opens a comment or carries an ampersand
# stays a string of JSON, and the object it decodes to is the payload it was built from.

def test_a_draft_closing_a_script_element_round_trips_exactly(shapes):
    """pablo-code-review render: a draft closing a script element, opening a comment and carrying an ampersand creates no live markup and round-trips exactly"""
    got = escape_check(page_text(shapes.report_all))
    assert got == 1, "the payload element carries markup, or it decodes to something other than the payload"


# The explanation of a finding lives in one dialog outside the page: the very sections the page built, moved and never
# cloned, each one still holding its own blocks in the order the report writes them, and no Explanation section left in
# #out. The ids of the findings stay in the tree, so #B1 keeps resolving and no id is written twice.

@pytest.mark.node
def test_one_dialog_holds_the_findings_outside_out(shapes):
    """pablo-code-review render: one dialog holds the findings outside #out and the Explanation section leaves the page, the same sections with their blocks in the order of the report"""
    node_passes(shapes.page, "modal-dialog")


# A click on a row of a findings table opens the dialog on the finding of that id alone. The row is what carries the id,
# as data-finding and a class of its own, and the FYI table, which is no finding, carries neither.

@pytest.mark.node
def test_the_non_interactive_cell_of_a_findings_row_opens_the_dialog(shapes):
    """pablo-code-review render: the non-interactive cell of a findings row opens the dialog on its finding alone and marks the row, the FYI row stays unmarked"""
    node_passes(shapes.page, "modal-row")


# One hidden section per explained finding of the round, none while the dialog is closed and none for an FYI item, which
# the report never explains: the dialog holds the twelve sections of the round and nothing else.

@pytest.mark.node
def test_every_explained_finding_has_one_hidden_section(shapes):
    """pablo-code-review render: every explained finding has one hidden section and the FYI items none, so the dialog opens on the one it was asked for"""
    node_passes(shapes.page, "modal-hidden")


# The identifier of a row is a link to its own finding: the click opens the dialog and takes the jump away, so the page
# never scrolls to content the dialog holds, and the hash of the page is left alone.

@pytest.mark.node
def test_the_identifier_of_a_row_opens_the_dialog_without_jumping(shapes):
    """pablo-code-review render: the identifier of a row opens the dialog without jumping to the hidden content and writes no hash"""
    node_passes(shapes.page, "modal-id")


# A row is a surface a reader clicks, not a form: a click on a box, a label or a link keeps its own action and opens nothing.

@pytest.mark.node
def test_a_click_on_a_box_a_label_or_a_link_of_a_row_keeps_its_action(shapes):
    """pablo-code-review render: a click on a box, a label or a link of a row keeps its action and opens no dialog, and the cell around them does"""
    node_passes(shapes.page, "modal-skip")


# The hash of the page and the dialog say the same thing: a hash of an explanation opens it, any other hash closes the
# dialog and walks the details as the page always did.

@pytest.mark.node
def test_the_hash_of_an_explanation_opens_its_dialog(shapes):
    """pablo-code-review render: the hash of an explanation opens its dialog, any other hash closes the dialog and walks the details, and the hash of the page is never rewritten"""
    node_passes(shapes.page, "modal-hash")


# One finding after the other: the dialog that is already open takes the next one, without a second showModal and without
# a second dialog in the page.

@pytest.mark.node
def test_asking_for_another_finding_reuses_the_open_dialog(shapes):
    """pablo-code-review render: asking for another finding reuses the open dialog, with one showModal and one dialog in the page"""
    node_passes(shapes.page, "modal-switch")


# The three ways out, each handing the focus back to what opened the dialog, and the hash that opened it still there when
# the dialog closes: the same hash opens it again.

@pytest.mark.node
def test_the_button_esc_and_the_backdrop_close_the_dialog(shapes):
    """pablo-code-review render: the button, Esc and the backdrop close the dialog and give the focus back to what opened it, and the same hash opens it again"""
    node_passes(shapes.page, "modal-close")


# Nothing outside the finding changes the modal: a click inside its content, and the two buttons that expand and collapse
# the sections of the page, leave the dialog and the finding it shows exactly as they were.

@pytest.mark.node
def test_a_click_inside_the_content_and_the_expand_and_collapse_buttons_leave_the_dialog_untouched(shapes):
    """pablo-code-review render: a click inside the content and the expand and collapse buttons leave the dialog and its finding untouched"""
    node_passes(shapes.page, "modal-still")


# The bar of the page jumps to the two sections left: the explanation is no section of the page any more, so neither the
# bar nor the sections opened on load name it, and the modal is reached through the page and is not a second render.

def test_the_bar_keeps_flow_and_findings(shapes):
    """pablo-code-review render: the bar keeps Flow and Findings, the explanation is opened by a modal that runs after the findings are grouped and before the postit column, moving the nodes and rendering no markup"""
    got = modal_source_check(shapes.page)
    assert got == 1, (
        "the bar still jumps to the explanation, the modal runs at another point of main, or it renders the findings a second time instead of moving them"
    )


# The dialog, its backdrop, its close button, the hidden finding and the row a reader clicks: each rule over the tokens of
# the page, in the light scheme and in the dark one, and the sheet never reaches for !important.

def test_the_style_layer_paints_the_dialog_and_its_backdrop_in_both_schemes():
    """pablo-code-review render: the style layer paints the dialog, its backdrop in both schemes, its close button, the hidden finding and the row, and the printed page hides the dialog"""
    got = modal_style(renderer().HTML_STYLE)
    assert got == 1, (
        "the dialog, its backdrop, its close button, the hidden finding or the row goes unpainted, the dark scheme states "
        "no backdrop, the printed page keeps the dialog, or the sheet reaches for !important"
    )


# The zoom of the mermaid diagram, node side: a rendered svg gets the button and the one closed dialog, a failed render
# stays plain, opening shows a clone, the controls move the stage by the arithmetic of the plan and every way of closing
# empties the stage and returns the focus. The harness hides nothing of what node wrote: the failure names it.

@pytest.mark.node
def test_a_rendered_diagram_gets_the_zoom_button(shapes):
    """pablo-code-review render: a rendered diagram gets the Zoom button, the zoomable class and title and one closed dialog with its tools"""
    node_passes(shapes.page, "zoom-button")


@pytest.mark.node
def test_a_diagram_mermaid_failed_to_draw_stays_plain(shapes):
    """pablo-code-review render: a diagram mermaid failed to draw stays plain, with no button and no dialog"""
    node_passes(shapes.page, "zoom-plain")


@pytest.mark.node
def test_opening_the_zoom_shows_a_clone_of_the_svg_with_no_style(shapes):
    """pablo-code-review render: opening the zoom shows a clone of the svg with no style, keeps the original in the page and focuses the view"""
    node_passes(shapes.page, "zoom-open")


@pytest.mark.node
def test_the_zoom_button_opens_the_dialog_once(shapes):
    """pablo-code-review render: the Zoom button opens the dialog once and closing returns the focus to it"""
    node_passes(shapes.page, "zoom-button-open")


@pytest.mark.node
def test_zoom_at_clamps_the_scale_to_a_range_and_anchors_the_point(shapes):
    """pablo-code-review render: zoomAt clamps the scale to 0.25-8 and anchors the point, panBy shifts, zoomTransform spells the transform"""
    node_passes(shapes.page, "zoom-math")


@pytest.mark.node
def test_the_buttons_and_keys_zoom_about_the_view_centre(shapes):
    """pablo-code-review render: the buttons and keys zoom about the view centre, the wheel about the pointer and prevents the scroll, 0 resets and the arrows pan by 40"""
    node_passes(shapes.page, "zoom-controls")


@pytest.mark.node
def test_a_pointer_drag_pans_the_stage_by_its_delta(shapes):
    """pablo-code-review render: a pointer drag pans the stage by its delta and the dragging class lasts only while the pointer is down"""
    node_passes(shapes.page, "zoom-drag")


@pytest.mark.node
def test_close_the_close_event_and_a_backdrop_click_each_close_the_zoom(shapes):
    """pablo-code-review render: Close, the close event and a backdrop click each close the zoom, empty the stage, return the focus and reset the scale"""
    node_passes(shapes.page, "zoom-close")


@pytest.mark.node
def test_mermaid_zoom_runs_once_in_main(shapes):
    """pablo-code-review render: mermaidZoom runs once, in main, after the structure of the page and after mermaid drew the diagram"""
    node_passes(shapes.page, "zoom-wired")


def test_the_zoom_styles_paint_the_dialog_in_viewport_units():
    """pablo-code-review render: the zoom styles - zoom-in cursor, the dialog in the card rule and sized in viewport units, display only when open, the view grabs, the stage anchors at its corner, print hides both"""
    got = zoom_style(renderer().HTML_STYLE)
    assert got == 1, "a zoom rule is missing or wrong, the closed dialog has a display, or print keeps the zoom"


def test_the_zoom_adds_no_script_element_and_every_script_comes_from_jsdelivr(shapes):
    """pablo-code-review render: the zoom adds no script element and every script still comes from the pinned jsdelivr packages"""
    lines = page_text(shapes.page).splitlines()
    scripts = sum(1 for line in lines if "<script src=" in line)
    pinned = sum(1 for line in lines if '<script src="https://cdn.jsdelivr.net/npm/' in line)
    assert scripts == 6, f"the page loads {scripts} script elements, want 6"
    assert pinned == 6, f"the page loads {pinned} pinned jsdelivr scripts, want 6"
