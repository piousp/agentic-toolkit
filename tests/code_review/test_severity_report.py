"""Cases for the severity line, the report and the page of skills/coding/pablo-code-review/scripts/code_review.py."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    SCRIPTS,
    add_history,
    code_review,
    document,
    output,
)
from support.cli import Result, run_script
from support.paths import FIX, ROOT

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
PIPE = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
GOLDEN = PIPELINE / "expected-report.md"
GOLDEN_ALL = PIPELINE / "expected-report-all.md"
GOLDEN_FINDINGS = PIPELINE / "expected-findings.md"
SEVERITY_FIX = FIXTURES / "severity"
ROUND = "acme-widget-pr12-r1"
SHOW_ALL = "block,high,gap,medium,low,nit,question"
BLOB = "https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567"
SEV_LINE = "- Severity: rated by a decision model; 7 findings: 2 changed, 5 confirmed, 0 abstained, 0 failed"
M1_LINE = "Rated by the decision model: tests-reviewer F2 HIGH -> MEDIUM"
M2_LINE = "Rated by the decision model: code-reviewer F3 LOW -> MEDIUM"
SEED = {"PYTHONHASHSEED": "0"}

HTML_PAYLOAD = r'''
def payload(path):
    page = open(path).read()
    found = re.findall(r"<script type=\"application/json\" id=\"report\">(.*?)</script>", page, re.S)
    return json.loads(found[0]) if len(found) == 1 else None
'''

HEADER_CHECK = r'''
def check(path, title, html=None):
    lines = open(path).read().split("\n")
    body = [l for l in lines[lines.index("---", 1) + 1 :] if l != ""]
    first = body[0]
    verdict = re.fullmatch(r"# Verdict: (BLOCK|HIGH|NEEDS WORK|PASS|[A-Z ]+) \(1 block, 2 high, 0 medium, 2 low, 1 nit, 2 gap, 4 question; FYI not counted: 4\)", first)
    bullets = [l for l in body[1:] if l.startswith("- ")]
    if html:
        if body[1] != "## [Open the interactive version (HTML)](./" + html + ")":
            return 0
        body = body[:1] + body[2:]
    ok = verdict and body[1].startswith("- Round: r1 ") and body[2] == "- " + title + ": https://git.example.test/acme/widget/pull/12" and body[3].startswith("- Agents: ")
    ok = ok and not any(l.startswith("- Verdict:") or l.startswith("# PR review") or l.startswith("# Code review findings") for l in body)
    return 1 if ok and len([l for l in body if l.startswith("# ")]) == 1 else 0
'''

FENCE_CHECK = r'''
def check(path):
    closer, bare, opened = None, 0, 0
    for line in open(path).read().split("\n"):
        line = re.sub(r"^(> ?)+", "", line)
        found = re.match(r"^(`{3,})(.*)$", line)
        if closer is None:
            if found:
                opened += 1
                closer = found.group(1)
                bare += 0 if found.group(2).strip() else 1
        elif found and not found.group(2).strip() and len(found.group(1)) >= len(closer):
            closer = None
    return opened, bare
'''

HLJS_CHECK = r'''
sys.path.insert(0, sys.argv[2]); import review_render as r
page = open(sys.argv[3]).read()
ok = re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", r.HLJS_VERSION) is not None
base = "https://cdn.jsdelivr.net/npm/@highlightjs/cdn-assets@" + r.HLJS_VERSION
ok = ok and r.HLJS_BASE == base and r.HLJS_URL == base + "/highlight.min.js"
ok = ok and "<script src=\"" + r.HLJS_URL + "\" integrity=\"" + r.HLJS_SRI + "\" crossorigin=\"anonymous\"></script>" in page
sri = re.compile(r"sha384-[A-Za-z0-9+/]{64}=?")
ok = ok and sri.fullmatch(r.HLJS_SRI) is not None
ok = ok and len(r.HLJS_LANGUAGES) >= 1 and "scala" in dict(r.HLJS_LANGUAGES)
for name, value in r.HLJS_LANGUAGES:
    ok = ok and sri.fullmatch(value) is not None and "<script src=\"" + base + "/languages/" + name + ".min.js\" integrity=\"" + value + "\" crossorigin=\"anonymous\"></script>" in page
for scheme, theme, value in r.HLJS_THEMES:
    ok = ok and sri.fullmatch(value) is not None and "<link rel=\"stylesheet\" href=\"" + base + "/styles/" + theme + ".min.css\" integrity=\"" + value + "\" crossorigin=\"anonymous\" media=\"" + r.HLJS_MEDIA[scheme] + "\">" in page
ok = ok and [s for s, t, v in r.HLJS_THEMES] == ["light", "dark"]
ok = ok and not re.search(r"@(latest|next|[0-9]+)/", page) and not re.search(r"cdn[.]jsdelivr[.]net/gh/|unpkg|cdnjs", page)
print(1 if ok else 0)
'''

SHEET_CHECK = r'''
SHEETS = [
    ("https://cdn.jsdelivr.net/npm/normalize.css@8.0.1/normalize.css", "sha384-M86HUGbBFILBBZ9ykMAbT3nVb0+2C7yZlF8X2CiKNpDOQjKroMJqIeGZ/Le8N2Qp"),
    ("https://cdn.jsdelivr.net/npm/typebase.css@0.5.1/typebase.css", "sha384-cgqQOkyyP4Uv1tdSyIPy2Q3MXyZ3QnM67YwjXuZAoDgVo7cXpaC+4+6OYp0welTx"),
    ("https://cdn.jsdelivr.net/npm/purecss@3.1.0/build/pure-min.css", "sha384-kj0X2NG2KHBie8Tq8fH1kxnyWM9XsXQpq7XdwbKmFKjwwaXGKBlB2Klu3VOltSFx"),
]
SHEET_LINK = re.compile(r"<link rel=\"stylesheet\" href=\"([^\"]+)\" integrity=\"([^\"]+)\" crossorigin=\"anonymous\"[^>]*>")
FAMILY = re.compile(r"^https://cdn[.]jsdelivr[.]net/npm/(?P<name>normalize[.]css|typebase[.]css|purecss)@(?P<version>[^/]+)/")
def sheet_links(page):
    return SHEET_LINK.findall(page)
def sheets_carried(page):
    found = sheet_links(page)
    if not all(found.count(pair) == 1 for pair in SHEETS):
        return 0
    extra = [href for href, sri in found if (href, sri) not in SHEETS and "/styles/github" not in href]
    return 0 if extra else 1
def sheets_ordered(page):
    found = sheet_links(page)
    if not all(found.count(pair) == 1 for pair in SHEETS):
        return 0
    spots = [page.index(href) for href, sri in SHEETS]
    themes = [page.find("/styles/github.min.css"), page.find("/styles/github-dark.min.css")]
    if spots != sorted(spots) or not all(theme >= 0 and max(spots) < theme for theme in themes):
        return 0
    return 1 if max(spots) < page.find("<style>") else 0
def sheets_pinned(page):
    hrefs = [href for href, sri in sheet_links(page)]
    mine = [FAMILY.match(href) for href in hrefs if FAMILY.match(href)]
    if len(mine) != 3 or len({found["name"] for found in mine}) != 3:
        return 0
    exact = all(re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", found["version"]) for found in mine)
    return 1 if exact and not re.search(r"@(latest|next|[*^~]|[0-9]+[.]x)", " ".join(hrefs)) else 0
def sheets_pure_only(page):
    hrefs = [href for href, sri in sheet_links(page)]
    pure = [href for href in hrefs if "purecss@" in href]
    wanted = "https://cdn.jsdelivr.net/npm/purecss@3.1.0/build/pure-min.css"
    return 1 if pure == [wanted] and not re.search(r"grids-responsive|tables-min[.]css", page) else 0
'''

CSS_ANALYZER = r'''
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
'''

REVERT_CHECK = CSS_ANALYZER + r'''
def reverts(style):
    rules = css_declarations(style)
    html, table, head = rules.get("html", {}), rules.get("table", {}), rules.get("th", {})
    cells = [rules.get("table th", {}), rules.get("table td", {})]
    ok = html.get("font-size") == "112.5%" and html.get("font-family") == "system-ui, sans-serif"
    ok = ok and table.get("border-collapse") == "collapse" and table.get("border-spacing") == "0" and table.get("overflow-x") == "auto"
    wanted = {"border": "1px solid var(--line)", "padding": ".3rem .6rem", "line-height": "1.45", "text-align": "left", "vertical-align": "top"}
    ok = ok and all(cell.get(prop) == value for cell in cells for prop, value in wanted.items())
    return 1 if ok and head.get("background") == "var(--code)" else 0
'''

SCALE_CHECK = CSS_ANALYZER + r'''
def size_values(style):
    """Every font-size the sheet declares, the shorthand `font` size included, from every rule."""
    found = []
    for head, body in css_rules(style):
        if head.startswith("@"):
            continue
        for part in body.split(";"):
            if ":" not in part:
                continue
            prop, value = (x.strip() for x in part.split(":", 1))
            if prop == "font-size":
                found.append((head, value))
            elif prop == "font" and value != "inherit":
                found.append((head, value.split("/")[0]))
    return found

def root_tokens(style):
    first = [body for head, body in css_rules(style) if head == ":root"][0]
    return dict((k.strip(), v.strip()) for k, v in (p.split(":", 1) for p in first.split(";") if ":" in p))

def root_scale(style):
    rules = css_declarations(style)
    return 1 if rules["html"].get("font-size") == "112.5%" and rules["body"].get("font") == "1rem/1.55 system-ui, sans-serif" else 0

def floor(style):
    allowed = {"112.5%", "var(--fs-min)", "var(--fs-ui)", "var(--fs-h1)", "var(--fs-h2)", "var(--fs-h3)", "1rem", "max(var(--fs-min), .875em)"}
    tokens = root_tokens(style)
    sizes = size_values(style)
    return 1 if sizes and all(value in allowed for _, value in sizes) and tokens.get("--fs-min") == ".85rem" and tokens.get("--fs-ui") == ".9rem" and "px" not in "".join(value for _, value in sizes) else 0

def heading_scale(style):
    rules, tokens = css_declarations(style), root_tokens(style)
    for tag in ("h1", "h2", "h3"):
        decl = rules[tag]
        if decl.get("font-size") != "var(--fs-" + tag + ")" or decl.get("line-height") != "1.2":
            return 0
        clamp = tokens.get("--fs-" + tag, "")
        low = re.match(r"clamp\(([0-9.]+)rem,", clamp)
        if not low or float(low.group(1)) < 1.05:
            return 0
    return 1 if all(rules[tag].get("text-wrap") == "balance" for tag in ("h1", "h2", "h3")) else 0

def tracking(style):
    rules, tokens = css_declarations(style), root_tokens(style)
    if tokens.get("--track-head") != "-.015em" or tokens.get("--track-caps") != ".05em":
        return 0
    if not all(rules[tag].get("letter-spacing") == "var(--track-head)" for tag in ("h1", "h2")):
        return 0
    upper = [sel for sel, decl in rules.items() if decl.get("text-transform") == "uppercase"]
    return 1 if upper and all(rules[sel].get("letter-spacing") == "var(--track-caps)" for sel in upper) else 0

def measure(style):
    rules = css_declarations(style)
    prose = rules.get("p", {})
    tables = [decl for sel, decl in rules.items() if re.search(r"\b(table|td|th|tr)\b", sel)]
    return 1 if prose.get("max-width") == "72ch" and prose.get("text-wrap") == "pretty" and not any("text-wrap" in decl for decl in tables) else 0

def weights(style):
    values = [value for head, body in css_rules(style) if not head.startswith("@") for part in body.split(";") if part.strip().startswith("font-weight") for value in [part.split(":", 1)[1].strip()]]
    return 1 if values and all(int(value) >= 400 for value in values if value.isdigit()) else 0

def tabular(style):
    rules = css_declarations(style)
    return 1 if all(rules[sel].get("font-variant-numeric") == "tabular-nums" for sel in (".id-cell", ".group-count")) else 0

def leading(style):
    rules = css_declarations(style)
    lists = [rules[sel].get("line-height") for sel in ("ul li", "ol li")]
    cells = [rules[sel].get("line-height") for sel in ("table td", "table th")]
    return 1 if lists == ["1.55", "1.55"] and cells == ["1.45", "1.45"] else 0
'''

CONTRAST_CHECK = CSS_ANALYZER + r'''
def channels(value):
    value = value.strip()
    if value.startswith("#"):
        return [int(value[i:i + 2], 16) for i in (1, 3, 5)]
    return [float(n) for n in re.findall(r"[0-9.]+", value)[:3]]

def mix(top, bottom, share):
    return [t * share + b * (1 - share) for t, b in zip(top, bottom)]

def luminance(rgb):
    lin = [((c / 255) / 12.92) if c / 255 <= 0.04045 else (((c / 255) + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

def ratio(fg, bg):
    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)

def tokens_of(style):
    roots = [body for head, body in css_rules(style) if head == ":root"]
    def parse(body):
        return dict((k.strip(), v.strip()) for k, v in (p.split(":", 1) for p in body.split(";") if ":" in p))
    light = parse(roots[0])
    dark = dict(light)
    dark.update(parse(roots[1]))
    return light, dark

def contrast(style):
    light, dark = tokens_of(style)
    rules = {}
    for head, body in css_rules(style):
        if head in (".diff-plus", ".diff-minus"):
            rules.setdefault(head, dict((k.strip(), v.strip()) for k, v in (p.split(":", 1) for p in body.split(";") if ":" in p)))
    dark_diff = dict((head, re.search(r"color: (#[0-9a-f]{6})", body).group(1)) for head, body in [(h, b) for hd, bd in css_rules(style) if hd.startswith("@media (prefers-color-scheme: dark)") for h, b in re.findall(r"(\.diff-[a-z]+) \{([^}]*)\}", bd)])
    out = []
    for scheme, tokens in (("light", light), ("dark", dark)):
        surfaces = [channels(tokens[n]) for n in ("--bg", "--surface", "--surface-2")]
        text = [min(ratio(channels(tokens[n]), s) for s in surfaces) for n in ("--fg", "--muted", "--accent")]
        sev = []
        for name in sorted(n for n in tokens if n.startswith("--s-")):
            fg = channels(tokens[name])
            sev.append(min([ratio(fg, s) for s in surfaces] + [ratio(fg, mix(fg, s, 0.14)) for s in surfaces]))
        diff = []
        for sel in (".diff-plus", ".diff-minus"):
            fg = channels(dark_diff[sel] if scheme == "dark" else rules[sel]["color"])
            tint = channels(re.search(r"rgba\(([^)]*)\)", rules[sel]["background"]).group(1))
            diff.append(ratio(fg, mix(tint, surfaces[2], 0.12)))
        focus = min(ratio(channels(tokens["--accent"]), s) for s in surfaces)
        out.append((scheme, min(text + sev + diff), focus))
    return out
'''

FLUID_CHECK = CSS_ANALYZER + r'''
def declared(body):
    return [tuple(x.strip() for x in part.split(":", 1)) for part in body.split(";") if ":" in part]

def plain(style):
    return [([s.strip() for s in head.split(",")], declared(body)) for head, body in css_rules(style) if not head.startswith("@")]

def fluid_main(style):
    main = css_declarations(style).get("main", {})
    return 1 if main.get("width") == "min(100% - 2rem, 90rem)" and main.get("margin") == "0 auto" and main.get("padding") == "1.5rem 0 4rem" and "max-width" not in main and "60rem" not in style else 0

def fixed_widths(style):
    relative = re.compile(r"%|vw|vh|vmin|vmax|\dch\b|var\(")
    for selectors, decls in plain(style):
        for prop, value in decls:
            if prop not in ("width", "min-width", "max-width", "flex-basis"):
                continue
            if relative.search(value) or value in ("auto", "none", "0", "max-content", "min-content", "fit-content"):
                continue
            found = re.fullmatch(r"([0-9.]+)(rem|em|px)", value)
            if found and float(found.group(1)) / (16 if found.group(2) == "px" else 1) <= 16:
                continue
            return 0
    return 1

def phone(style):
    media = [(head, body) for head, body in css_rules(style) if head == "@media (max-width: 40rem)"]
    if len(media) != 1:
        return 0
    inner = css_declarations(media[0][1])
    bar = inner.get(".postit-bar", {})
    wanted = inner.get(".facts", {}).get("grid-template-columns") == "1fr" and [bar.get(k) for k in ("left", "right", "bottom")] == [".5rem"] * 3 \
        and inner.get(".postit-result", {}).get("max-width") == "none" and inner.get("main", {}).get("padding-bottom") == "8rem"
    start = style.index("@media (max-width: 40rem)")
    after = all(0 <= style.find(name + " {") < start for name in (".facts", ".postit-bar", ".postit-result", "main"))
    stacked = any(re.search(r"\b(table|tr|td|th)\b", selector) for selector in inner)
    return 1 if wanted and after and not stacked else 0

def dialogs(style):
    rules = plain(style)
    card = [decls for selectors, decls in rules if {".finding-dialog", ".postit-confirm"} <= set(selectors)]
    if len(card) != 1:
        return 0
    props = dict(card[0])
    if not all(k in props for k in ("border", "background", "color", "box-shadow")) or props.get("border-radius") != "10px":
        return 0
    painters = [selectors for selectors, decls in rules if set(selectors) & {".finding-dialog", ".postit-confirm"} and any(k in ("box-shadow", "border-radius") for k, _ in decls)]
    if len(painters) != 1:
        return 0
    for name in (".finding-dialog", ".postit-confirm"):
        own = [decls for selectors, decls in rules if selectors == [name] and any(k == "width" for k, _ in decls)]
        if len(own) != 1 or not dict(own[0]).get("width", "").startswith("min(92vw,"):
            return 0
        if [v for k, v in own[0] if k == "max-height"] != ["90vh", "90dvh"]:
            return 0
    return 1

def tables(style):
    rules = css_declarations(style)
    box = rules.get("table", {})
    cells = [rules.get(sel, {}).get("white-space") for sel in (".source-cell", ".place-cell")]
    return 1 if box.get("display") == "block" and box.get("overflow-x") == "auto" and cells == ["nowrap", "nowrap"] and rules.get(".title-cell", {}).get("min-width") == "min(16rem, 60vw)" and [v for selectors, decls in plain(style) if selectors == [".postit-result"] for k, v in decls if k == "max-width"][:1] == ["min(22rem, 100%)"] else 0

def hit(style):
    roots = [body for head, body in css_rules(style) if head == ":root"]
    coarse = [body for head, body in css_rules(style) if head == "@media (pointer: coarse)"]
    if len(roots) != 2 or ("--hit", "2.25rem") not in declared(roots[0]) or "--hit" in roots[1] or len(coarse) != 1:
        return 0
    if css_declarations(coarse[0]).get("body", {}).get("--hit") != "2.5rem":
        return 0
    rules = css_declarations(style)
    controls = (".bar button", ".bar .jump", ".postit-bar button", "details > summary", ".finding-close", ".postit-confirm button")
    if not all(rules.get(sel, {}).get("min-height") == "var(--hit)" for sel in controls):
        return 0
    return 1 if "min-height" not in rules.get(".postit-box", {}) else 0

def focus(style):
    ring = css_declarations(style).get(":focus-visible", {})
    heads = " ".join(head for head, body in css_rules(style))
    return 1 if ring.get("outline") == "2px solid var(--accent)" and ring.get("outline-offset") == "2px" and not re.search(r":focus(?![-\w])", heads) and not re.search(r"outline:\s*(none|0)\b", style) else 0

def motion(style):
    calm = [body for head, body in css_rules(style) if head == "@media (prefers-reduced-motion: no-preference)"]
    rest = style
    for body in calm:
        rest = rest.replace(body, "")
    return 1 if calm and "transition" in "".join(calm) and not re.search(r"\b(transition|animation|scroll-behavior)", rest) else 0

def nesting(style):
    rules = css_declarations(style)
    return 1 if rules.get(".finding-dialog > .finding", {}).get("background") == "none" and rules.get(".finding", {}).get("border-left") == "3px solid var(--sev, var(--line))" and "border" not in "".join(rules[".finding-dialog > .finding"]) else 0
'''

PLACES = 'review_render.Places({"src/a.ts": "a.ts", "src/my file#1.ts": "my file#1.ts", "src/a|b_c.ts": "a|b_c.ts", "x/i.md": "x/i.md"}, %s, "abc123")'


@dataclass(frozen=True)
class Rounds:
    """The rounds the cases read, built once for the session."""

    root: Path
    gold: Path
    work: Path
    report: Path
    html: Path
    all_dir: Path
    report_all: Path
    base: Path
    sev: Path
    sev_work: Path
    sev_report: Path
    sev_findings: Path
    sev_html: Path
    sev_render: Result
    sev_found: Result


def runner_for(tmp):
    """A runner bound to the repository root and the temp dir `tmp`."""
    return lambda argv, *, cwd=None, env=None, timeout=120: run_script(
        argv, cwd=ROOT if cwd is None else cwd, env=env, tmp=tmp, timeout=timeout
    )


def collected(run, work):
    """A collected copy of the pipeline work dir at `work`, merged with the pipeline merge file."""
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PIPE / "manifest.json", work / "manifest.json")
    shutil.copyfile(PIPE / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (PIPE / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    done = code_review(run, "collect", work)
    assert done.code == 0, str(done)
    add_history(work)
    shutil.copyfile(MERGE, work / "merge.json")
    return work


def check(script, *args):
    """What one bash pr_py check printed, as `1` or `0`, with json, re, sys and os in scope."""
    buffer = io.StringIO()
    saved = sys.argv
    sys.argv = ["-", script, *[str(arg) for arg in args]]
    try:
        with contextlib.redirect_stdout(buffer):
            exec(compile(script, "<check>", "exec"), {"json": json, "re": re, "sys": sys, "os": os})
    finally:
        sys.argv = saved
    return buffer.getvalue().strip()


def detail_of(identifier, path):
    """The lines of the report section headed `### <identifier> `."""
    inside, kept = False, []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("### "):
            inside = line.startswith(f"### {identifier} ")
        if inside:
            kept.append(line)
    return kept


def variant(run, base, tmp_path, name, code):
    """The render result and the report of a copy of the base work dir after `code` rewrites its files."""
    directory = tmp_path / f"render-{name}"
    work = directory / "work"
    shutil.copytree(base, work)
    scope = {
        "doc": document(work / "interpretation.json"),
        "items_doc": document(work / "items.json"),
        "manifest": document(work / "manifest.json"),
        "comments": document(work / "comments.json"),
        "work": str(work),
        "json": json,
        "os": os,
        "sys": sys,
    }
    exec(code, scope)
    for name_in_file, key in (
        ("interpretation.json", "doc"),
        ("items.json", "items_doc"),
        ("manifest.json", "manifest"),
        ("comments.json", "comments"),
    ):
        path = work / name_in_file
        value = scope[key]
        if value is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(json.dumps(value, indent=2), encoding="utf-8")
    result = code_review(run, "render", work)
    return result, directory / f"{ROUND}.md"


@pytest.fixture(scope="session")
def rounds(tmp_path_factory):
    """The golden render, its widened copy, the base work dir and the severity round the cases read."""
    root = tmp_path_factory.mktemp("severity-report")
    run = runner_for(root)

    work = root / "golden" / "w"
    collected(run, work)
    finalized = code_review(run, "finalize", work)
    assert finalized.code == 0, str(finalized)
    shutil.copyfile(PIPE / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", work / "comments.json")
    rendered = code_review(run, "render", work, env=SEED)
    assert rendered.code == 0, str(rendered)

    all_dir = root / "golden-all"
    all_work = all_dir / "w"
    shutil.copytree(work, all_work)
    widened = code_review(run, "render", all_work, "--show", SHOW_ALL, env=SEED)
    assert widened.code == 0, str(widened)

    base = collected(run, root / "render-base")
    based = code_review(run, "finalize", base)
    assert based.code == 0, str(based)
    shutil.copyfile(PIPE / "interpretation.json", base / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", base / "comments.json")

    sev_work = collected(run, root / "svf-report")
    requested = code_review(run, "severity", sev_work)
    assert requested.code == 0, str(requested)
    request = document(sev_work / "severity.request.json")["id"]
    answers = (SEVERITY_FIX / "answers" / "decisive.json").read_text(encoding="utf-8")
    (sev_work / "severity.json").write_text(answers.replace("@REQUEST@", request), encoding="utf-8")
    finalled = code_review(run, "finalize", sev_work)
    assert finalled.code == 0, str(finalled)

    sev = root / "svr"
    sev_copy = sev / "w"
    shutil.copytree(sev_work, sev_copy)
    # Each entry of the pipeline interpretation moves to the id that carries the same finding.
    doc = document(PIPE / "interpretation.json")
    old = doc["items"]
    moved = {"B1": "B1", "H1": "H2", "M1": "H1", "M2": "H1", "L1": "L2", "N1": "N1"}
    ids = [item["id"] for item in document(sev_copy / "items.json")["items"]]
    doc["items"] = {new: old[was] for new, was in moved.items()}
    doc["items"].update({ident: old[ident] for ident in ids if ident in old and ident not in moved})
    (sev_copy / "interpretation.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    shutil.copyfile(PIPE / "comments.json", sev_copy / "comments.json")
    sev_render = code_review(run, "render", sev_copy, "--show", SHOW_ALL)
    sev_found = code_review(run, "findings", sev_copy)

    return Rounds(
        root=root,
        gold=work.parent,
        work=work,
        report=work.parent / f"{ROUND}.md",
        html=work.parent / f"{ROUND}.html",
        all_dir=all_dir,
        report_all=all_dir / f"{ROUND}.md",
        base=base,
        sev=sev,
        sev_work=sev_copy,
        sev_report=sev / f"{ROUND}.md",
        sev_findings=sev / f"{ROUND}-findings.md",
        sev_html=sev / f"{ROUND}.html",
        sev_render=sev_render,
        sev_found=sev_found,
    )


def test_a_member_the_model_changed_is_named_under_its_item_right_after_sources(rounds):
    """pablo-code-review severity: report: a member the model changed is named under its item right after Sources, and no other item carries the line"""
    got = []
    for path in (rounds.sev_report, rounds.sev_findings):
        got += detail_of("M1", path)[1:3]
        got += detail_of("M2", path)[1:3]
        text = path.read_text(encoding="utf-8")
        got.append(f"rated lines: {text.count(chr(10) + 'Rated by the decision model: ')}")
    want = [
        "Sources: tests-reviewer F2 (HIGH)",
        M1_LINE,
        "Sources: code-reviewer F3 (LOW)",
        M2_LINE,
        "rated lines: 2",
        "Sources: tests-reviewer F2 (HIGH)",
        M1_LINE,
        "Sources: code-reviewer F3 (LOW)",
        M2_LINE,
        "rated lines: 2",
    ]

    assert rounds.sev_render.code == 0, str(rounds.sev_render)
    assert got == want, f"got {got!r}, want {want!r}, {rounds.sev_render}"


def test_the_rated_line_joins_the_changed_members_in_order_and_sits_between_outside_the_diff_and_converged():
    """pablo-code-review severity: report: the Rated line joins the changed members in order, skips a member that is unchanged or outside the scale, and sits between Outside the diff and Converged"""
    script = r'''
sys.path.insert(0, sys.argv[2]); import review_render
item = {"id": "H1", "severity": "HIGH", "location": "src/a.ts:1", "title": "t", "locations": [{"path": "src/a.ts", "start": 1, "end": 1}], "demoted_from": "BLOCK", "raised_from": "MEDIUM", "members": [
    {"source": "code-qa", "ref": "F1", "agent_severity": "LOW", "severity": "MEDIUM"},
    {"source": "code-reviewer", "ref": "F2", "agent_severity": "HIGH", "severity": "HIGH"},
    {"source": "tests-reviewer", "ref": "F3", "agent_severity": "NIT", "severity": "GAP"},
    {"source": "tests-reviewer", "ref": "F4", "agent_severity": "HIGH", "severity": "LOW"}]}
class Plain:
    def plain(self, text): return text
    def link(self, location): return "x"
print("\n".join(review_render.item_head(item, Plain())[2:]))
'''
    got = check(script, SCRIPTS)
    want = (
        "Outside the diff: reported as BLOCK\n"
        "Rated by the decision model: code-qa F1 LOW -> MEDIUM; tests-reviewer F4 HIGH -> LOW\n"
        "Converged: raised from MEDIUM"
    )

    assert got == want, f"got {got!r}, want {want!r}"


def test_the_severity_line_counts_the_decisions_of_the_round_right_after_agents(rounds):
    """pablo-code-review severity: report: the Severity line counts the decisions of the round, right after Agents, in the report and in the findings file"""
    report = rounds.sev_report.read_text(encoding="utf-8").splitlines()
    findings = rounds.sev_findings.read_text(encoding="utf-8").splitlines()

    for lines, path in ((report, rounds.sev_report), (findings, rounds.sev_findings)):
        assert lines.count(SEV_LINE) == 1, f"{path}: {lines.count(SEV_LINE)} severity lines, heads {lines[:8]!r}"
        after = lines[lines.index(next(line for line in lines if line.startswith("- Agents"))) + 1]
        assert after == SEV_LINE, f"{path}: the line after Agents is {after!r}, want {SEV_LINE!r}"


def test_no_probability_reaches_the_report_the_findings_file_or_the_page(rounds):
    """pablo-code-review severity: report: no probability reaches the report, the findings file or the page"""
    hits = {
        str(path): re.findall(r"probab|0\.78|0\.12", path.read_text(encoding="utf-8"), re.I)
        for path in (rounds.sev_report, rounds.sev_findings, rounds.sev_html)
    }

    assert not any(hits.values()), f"a probability is printed: {hits}"
    assert rounds.sev_report.stat().st_size > 0, f"{rounds.sev_report} is empty, {rounds.sev_render}"


def test_an_unrated_round_keeps_the_report_and_the_findings_file_byte_for_byte(run, rounds, tmp_path):
    """pablo-code-review severity: report: an unrated round keeps the report and the findings file byte for byte and names neither line"""
    mechanical = tmp_path / "mechanical"
    work = mechanical / "w"
    shutil.copytree(rounds.work, work)
    found = code_review(run, "findings", work)
    assert found.code == 0, str(found)
    mechanical_report = mechanical / f"{ROUND}-findings.md"
    named = [
        str(path)
        for path in (rounds.report, rounds.report_all, mechanical_report, rounds.html)
        if re.search(r"Rated by the decision model|^- Severity:", path.read_text(encoding="utf-8"), re.M)
    ]

    assert found.code == 0, str(found)
    assert rounds.report.read_bytes() == GOLDEN.read_bytes(), (
        f"report differs: {rounds.report.read_text(encoding='utf-8')[:400]!r}"
    )
    assert mechanical_report.read_bytes() == GOLDEN_FINDINGS.read_bytes(), (
        f"findings differ: {mechanical_report.read_text(encoding='utf-8')[:400]!r}"
    )
    assert not named, f"the Severity or Rated line reached {named}, {found}"


def test_the_html_payload_carries_the_severity_line_and_the_rated_line_of_m1_and_m2_once_each(rounds):
    """pablo-code-review severity: report: the html payload carries the Severity line and the Rated line of M1 and M2 once each"""
    got = check(
        HTML_PAYLOAD
        + '\na = payload(sys.argv[2])\n'
        + 'print(1 if a is not None and a.count(sys.argv[3]) == 1 and a.count(sys.argv[4]) == 1 and a.count(sys.argv[5]) == 1 and a.count("Rated by the decision model") == 2 else 0)\n',
        rounds.sev_html,
        SEV_LINE,
        M1_LINE,
        M2_LINE,
    )

    assert got == "1", f"payload lost a line, {rounds.sev_html}"


def render_expr(expression):
    """The value the bash render expression printed, printed the same way."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return str(eval(expression, {"review_render": review_render}))


def test_an_items_json_with_no_raised_from_key_renders_with_no_converged_line(run, rounds, tmp_path):
    """pablo-code-review render: an items.json with no raised_from key renders, with no Converged line"""
    result, report = variant(
        run,
        rounds.base,
        tmp_path,
        "no-raised-from",
        'for item in items_doc["items"]:\n    item.pop("raised_from", None)',
    )
    text = report.read_text(encoding="utf-8") if report.is_file() else ""

    assert result.code == 0, str(result)
    assert text, f"{report} is empty, {result}"
    assert "Converged:" not in text, f"{report} names a Converged line"
    assert "### H2 HIGH order.ts:12: The catch block returns an empty total" in text.splitlines(), (
        f"{report} lacks the H2 heading, {result}"
    )


def test_the_working_tree_line_appears_when_the_worktree_is_not_at_the_reviewed_head(run, rounds, tmp_path):
    """pablo-code-review render: the working tree line appears when the worktree is not at the reviewed head"""
    result, report = variant(
        run,
        rounds.base,
        tmp_path,
        "working-tree",
        'manifest["worktree_head"] = "fedcba9876543210fedcba9876543210fedcba98"',
    )
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []

    assert result.code == 0, str(result)
    assert lines.count("- Working tree: fedcba9, not the reviewed head 0123456") == 1, (
        f"exit {result.code}, output {output(result)}, lines {lines[:12]!r}"
    )


def test_the_existing_comments_line_appears_when_the_comments_were_not_checked(run, rounds, tmp_path):
    """pablo-code-review render: the existing comments line appears when the comments were not checked"""
    code = (
        'comments = {"schema": "pablo-code-review/comments/v1", "status": "not_checked", "reason": "gh api failed", '
        '"resolved_state": False, "comments": [], "candidates": {}}\n'
        'doc["items"]["H2"]["existing_comment"] = None'
    )
    result, report = variant(run, rounds.base, tmp_path, "comments-not-checked", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []

    assert result.code == 0, str(result)
    assert lines.count("- Existing comments: not checked (gh api failed)") == 1, (
        f"exit {result.code}, output {output(result)}, lines {lines[:12]!r}"
    )


ONLY_FYI = r'''items_doc["items"] = [i for i in items_doc["items"] if i["severity"] == "FYI"]
items_doc["counts"] = {k: (v if k == "FYI" else 0) for k, v in items_doc["counts"].items()}
items_doc["verdict"] = "PASS"
for node in items_doc["nodes"]:
    node["ids"] = []
doc["items"] = {}'''


def test_a_report_with_only_fyi_items_says_no_findings_and_still_lists_them(run, rounds, tmp_path):
    """pablo-code-review render: a report with only FYI items says no findings and still lists them"""
    result, report = variant(run, rounds.base, tmp_path, "only-fyi", ONLY_FYI)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    want = [
        "No findings.",
        "### FYI (not counted)",
        "| ID | Location | Sources | Title |",
        "| F1 | — | code-qa | Residual risk: the deployed configuration that may override the retry count of src/pay.ts was not read. |",
        "| F2 | — | code-reviewer | A dependency version moved in the lockfile |",
        "| F3 | — | code-reviewer | Data: package cycle between src/order.ts and src/other.ts |",
        "| F4 | — | tests-reviewer | Residual risk: src/new-util.ts changed with no test that a mutation of it reddens. |",
        "# Verdict: PASS (0 block, 0 high, 0 medium, 0 low, 0 nit, 0 gap, 0 question; FYI not counted: 4)",
    ]

    assert result.code == 0, str(result)
    for line in want:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_an_fyi_title_with_a_pipe_is_escaped_in_its_table_row_and_the_old_bullet_form_is_gone(run, rounds, tmp_path):
    """pablo-code-review render: an FYI title with a pipe is escaped in its table row and the old bullet form is gone"""
    result, report = variant(
        run,
        rounds.base,
        tmp_path,
        "fyi-escape",
        'next(i for i in items_doc["items"] if i["severity"] == "FYI")["title"] = "Lock | file moved"',
    )
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    want = ["| ID | Location | Sources | Title |", r"| F1 | — | code-qa | Lock \| file moved |"]

    assert result.code == 0, str(result)
    for line in want:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_the_fyi_section_holds_a_table_with_one_row_per_fyi_item_and_no_bullet(rounds):
    """pablo-code-review render: the FYI section holds a table with one row per FYI item and no bullet"""
    script = r'''
text = open(sys.argv[2]).read().split("\n"); n = text.index("### FYI (not counted)"); rows = []; k = n + 1
while k < len(text) and text[k].startswith("|"):
    rows.append(text[k]); k += 1
print(1 if rows[0] == "| ID | Location | Sources | Title |" and rows[1] == "|---|---|---|---|" and len(rows) == 6 and not any(l.startswith("- F") for l in text) else 0)
'''
    got = check(script, rounds.report)

    assert got == "1", f"FYI table wrong in {rounds.report}"


SCRIPT_IN_FINDING = r'''doc["items"]["H1"]["explanation"] = "Quote </script><script>alert(1)</script> and <!-- here <img src=x onerror=alert(2)>"
next(i for i in items_doc["items"] if i["id"] == "H1")["title"] = "T </script><script>alert(3)</script>"'''


def test_a_finding_with_script_markup_does_not_become_live_markup_in_the_html(run, rounds, tmp_path):
    """pablo-code-review render: a finding with </script> and <script> does not become live markup in the html"""
    result, report = variant(run, rounds.base, tmp_path, "script-in-finding", SCRIPT_IN_FINDING)
    page = report.with_suffix(".html")
    text = page.read_text(encoding="utf-8") if page.is_file() else ""

    assert result.code == 0, str(result)
    assert text, f"exit {result.code}, output {output(result)}, {page} missing"
    for live in ("<script>alert", "<!--", "<img src=x"):
        assert live not in text, f"{live!r} reached {page}"
    assert text.count("</script>") == 12, f"{text.count('</script>')} closing script elements"
    assert text.count("<script") == 12, f"{text.count('<script')} script elements"
    assert "&lt;script&gt;alert(1)" in text, f"{page} lost the escaped text"


def test_the_escaped_payload_still_round_trips_to_the_widened_report_text(run, rounds, tmp_path):
    """pablo-code-review render: the escaped payload still round-trips to the widened report text, script markup included"""
    result, report = variant(run, rounds.base, tmp_path, "script-payload", SCRIPT_IN_FINDING)
    generated = report.with_suffix(".html")
    got = check(
        HTML_PAYLOAD
        + '\na = payload(sys.argv[2])\n'
        + "print(1 if a is not None and '</script><script>alert(1)</script>' in a and '<!-- here' in a else 0)\n",
        generated,
    )

    assert result.code == 0, str(result)
    assert got == "1", f"payload lost the text, exit {result.code}, output {output(result)}"


def test_the_html_renderer_neutralizes_raw_html_tokens_and_javascript_links(run, rounds, tmp_path):
    """pablo-code-review render: the html renderer neutralizes raw html tokens and javascript links"""
    result, report = variant(run, rounds.base, tmp_path, "sanitizer", SCRIPT_IN_FINDING)
    page = report.with_suffix(".html")
    text = page.read_text(encoding="utf-8") if page.is_file() else ""

    assert result.code == 0, str(result)
    for needle in (
        "html: (token) => escapeHtml(token.text)",
        "SAFE_URL = /^https?:",
        '!SAFE_URL.test(token.href)) token.href = ""',
    ):
        assert needle in text, f"sanitizer missing {needle!r} in {page}"
    assert "javascript:" not in text, f"{page} names a javascript link"


def test_no_html_is_written_when_the_render_fails_validation(run, rounds, tmp_path):
    """pablo-code-review render: no html is written when the render fails validation"""
    result, report = variant(run, rounds.base, tmp_path, "bad-interpretation", 'del doc["mermaid"]["edges"][0]["from"]')

    assert result.code == 1, str(result)
    assert not report.exists(), f"{report} written, {result}"
    assert not report.with_suffix(".html").exists(), f"{report.with_suffix('.html')} written, {result}"


def test_the_first_line_of_the_report_body_is_the_verdict_heading(rounds):
    """pablo-code-review render: the first line of the report body is the verdict heading and the PR review bullet follows the round"""
    got = check(HEADER_CHECK + '\nprint(check(sys.argv[2], "PR review", "acme-widget-pr12-r1.html"))', rounds.report)

    assert got == "1", f"header wrong in {rounds.report}"


def test_the_widened_report_carries_the_same_header(rounds):
    """pablo-code-review render: the widened report carries the same header"""
    got = check(HEADER_CHECK + '\nprint(check(sys.argv[2], "PR review", "acme-widget-pr12-r1.html"))', rounds.report_all)

    assert got == "1", f"header wrong in {rounds.report_all}"


def test_the_mechanical_report_carries_the_same_header_with_its_own_bullet(run, rounds, tmp_path):
    """pablo-code-review findings: the mechanical report carries the same header with its own bullet"""
    mechanical = tmp_path / "mechanical"
    shutil.copytree(rounds.work, mechanical / "w")
    found = code_review(run, "findings", mechanical / "w")
    assert found.code == 0, str(found)
    got = check(
        HEADER_CHECK + '\nprint(check(sys.argv[2], "Code review findings"))',
        mechanical / f"{ROUND}-findings.md",
    )

    assert got == "1", f"header wrong, {found}"


def test_the_subtitle_under_the_verdict_links_by_relative_path_to_the_html_beside_the_report(rounds):
    """pablo-code-review render: the subtitle under the verdict links by relative path to the html written beside the report"""
    report = rounds.report.read_text(encoding="utf-8").splitlines()
    widened = rounds.report_all.read_text(encoding="utf-8").splitlines()
    prefix = "## [Open the interactive version (HTML)](./"

    assert sum(line.startswith(prefix) for line in report) == 1, f"{rounds.report} subtitle count"
    assert sum(line.startswith(prefix) for line in widened) == 1, f"{rounds.report_all} subtitle count"
    subtitle = next(line for line in report if line.startswith(prefix))
    assert subtitle == f"{prefix}{rounds.html.name})", f"subtitle {subtitle!r}"
    assert rounds.html.parent == rounds.report.parent, f"html in {rounds.html.parent}, report in {rounds.report.parent}"
    assert rounds.html.stat().st_size > 0, f"{rounds.html} is empty"
    assert len([line for line in report[9:12] if line]) == 2, f"lines 10 to 12 of the report: {report[9:12]!r}"


def test_the_html_payload_does_not_carry_the_subtitle_and_the_html_is_not_linked_to_itself(rounds):
    """pablo-code-review render: the html payload does not carry the subtitle, and the html is not linked to itself"""
    got = check(
        HTML_PAYLOAD
        + '\na = payload(sys.argv[2])\n'
        + "print(1 if a is not None and 'Open the interactive version' not in a and a.startswith('# Verdict: ') "
        + "and a.split(chr(10))[2].startswith('- Round: ') else 0)\n",
        rounds.html,
    )

    assert got == "1", f"payload carries the subtitle, {rounds.html}"


def test_the_files_with_no_html_beside_them_carry_no_subtitle(run, rounds, tmp_path):
    """pablo-code-review findings and added part: the files with no html beside them carry no subtitle"""
    found = GOLDEN_FINDINGS.read_text(encoding="utf-8")

    assert "interactive version" not in found, f"{GOLDEN_FINDINGS} carries a subtitle"
    add_dir = tmp_path / "add"
    work = add_dir / "work"
    shutil.copytree(rounds.base, work)
    first = code_review(run, "render", work, env=SEED)
    assert first.code == 0, str(first)
    added = code_review(run, "render", work, "--add", "question", env=SEED)
    assert added.code == 0, str(added)
    added_report = add_dir / f"{ROUND}-added.md"
    assert added_report.is_file(), f"{added_report} is missing after --add, {added}"
    assert "interactive version" not in added_report.read_text(encoding="utf-8"), (
        f"{added_report} carries a subtitle"
    )


def test_the_html_title_is_the_pull_request_line_not_the_verdict(rounds):
    """pablo-code-review render: the html title is the PR review line, not the verdict"""
    want = "<title>PR review: https://git.example.test/acme/widget/pull/12</title>"
    lines = rounds.html.read_text(encoding="utf-8").splitlines()

    assert lines.count(want) == 1, f"title wrong in {rounds.html}: {[line for line in lines if '<title>' in line]!r}"


def test_a_location_of_a_pull_request_links_to_the_blob_at_the_head_with_its_line_range():
    """pablo-code-review render: a location of a pull request links to the blob at the head with its line range"""
    places = PLACES % '"https://github.com/org/repo"'
    got = render_expr(places + '.link(review_render.Location("src/a.ts", 30, 32))')

    assert got == "[a.ts:30-32](https://github.com/org/repo/blob/abc123/src/a.ts#L30-L32)", f"got {got!r}"


def test_a_single_line_links_with_its_line_and_a_location_with_no_line_links_with_no_fragment():
    """pablo-code-review render: a single line links with #L<n> and a location with no line links with no fragment"""
    places = PLACES % '"https://github.com/org/repo"'
    got = render_expr(
        places + '.link(review_render.Location("src/a.ts", 7, 7)) + " " + '
        + places + '.link(review_render.Location("src/a.ts", None, None))'
    )
    want = (
        "[a.ts:7](https://github.com/org/repo/blob/abc123/src/a.ts#L7) "
        "[a.ts](https://github.com/org/repo/blob/abc123/src/a.ts)"
    )

    assert got == want, f"got {got!r}, want {want!r}"


def test_a_path_with_a_space_and_a_hash_is_url_encoded_in_the_link_and_kept_readable_in_its_text():
    """pablo-code-review render: a path with a space and a # is URL-encoded in the link and kept readable in its text"""
    places = PLACES % '"https://git.example.test/org/repo"'
    got = render_expr(places + '.link(review_render.Location("src/my file#1.ts", 3, 5))')

    assert got == "[my file#1.ts:3-5](https://git.example.test/org/repo/blob/abc123/src/my%20file%231.ts#L3-L5)", (
        f"got {got!r}"
    )


def test_a_repository_with_no_web_url_shows_the_short_name_as_plain_text():
    """pablo-code-review render: a repository with no web URL shows the short name as plain text"""
    got = render_expr((PLACES % "None") + '.link(review_render.Location("src/a.ts", 30, 32))')

    assert got == "a.ts:30-32", f"got {got!r}"


def test_a_table_cell_links_the_short_name_escapes_markdown_and_encodes_the_path():
    """pablo-code-review render: a table cell links the short name, escapes Markdown characters of its text and encodes the path in the url"""
    got = render_expr(
        "review_render.location_cell({'location': 'src/a_b*c.ts:9', 'locations': [{}, {}]}, "
        "review_render.Places({'src/a_b*c.ts': 'a_b*c.ts'}, 'https://h/o/r', 'abc123'))"
    )

    assert got == r"[a\_b\*c.ts:9](https://h/o/r/blob/abc123/src/a_b%2Ac.ts#L9) (+1)", f"got {got!r}"


def test_a_pipe_in_the_link_text_is_escaped_by_the_table_cell_and_encoded_in_the_url():
    """pablo-code-review render: a pipe in the link text is escaped by the table cell and encoded in the url"""
    places = PLACES % '"https://h/o/r"'
    got = render_expr(
        "review_render.cell(" + places + '.link(review_render.Location("src/a|b_c.ts", 9, 9)))'
    )

    assert got == r"[a\|b\_c.ts:9](https://h/o/r/blob/abc123/src/a%7Cb_c.ts#L9)", f"got {got!r}"


def test_a_location_with_no_path_stays_plain():
    """pablo-code-review render: a location with no path stays plain"""
    places = PLACES % '"https://h/o/r"'
    got = render_expr(
        places + ".primary('—') + review_render.location_cell({'location': '—', 'locations': []}, " + places + ")"
    )

    assert got == "——", f"got {got!r}"


def test_the_web_url_of_a_pull_request_target_comes_from_its_url_parts():
    """pablo-code-review render: the web URL of a pull request target comes from its URL parts, with no stored key needed"""
    got = render_expr(
        'review_render.manifest_web_base({"target": {"kind": "pr", "host": "github.twdcgrid.net", '
        '"org": "O", "repo": "r", "text": "x"}})'
    )

    assert got == "https://github.twdcgrid.net/O/r", f"got {got!r}"


def test_the_web_url_of_a_range_target_is_the_stored_web_base_and_none_when_absent():
    """pablo-code-review render: the web URL of a range target is the stored web_base, and none when the key is absent"""
    got = render_expr(
        'review_render.manifest_web_base({"target": {"kind": "range"}, "web_base": "https://h/o/r"}), '
        'review_render.manifest_web_base({"target": {"kind": "range"}})'
    )

    assert got == "('https://h/o/r', None)", f"got {got!r}"


def test_an_https_remote_gives_its_web_url_without_git_and_without_credentials():
    """pablo-code-review render: an https remote gives its web URL without .git and without credentials"""
    got = render_expr(
        'review_render.web_base_from_remote("https://user:tok" + chr(64) + "git.example.test/acme/widget.git\\n"), '
        'review_render.web_base_from_remote("https://git.example.test/acme/widget/")'
    )
    want = "('https://git.example.test/acme/widget', 'https://git.example.test/acme/widget')"

    assert got == want, f"got {got!r}, want {want!r}"


def test_an_ssh_remote_gives_its_https_web_url_in_scp_form_and_in_ssh_form():
    """pablo-code-review render: an ssh remote gives its https web URL, in scp form and in ssh:// form"""
    got = render_expr(
        'review_render.web_base_from_remote("git" + chr(64) + "git.example.test:acme/widget.git"), '
        'review_render.web_base_from_remote("ssh://git" + chr(64) + "git.example.test:2222/acme/widget.git"), '
        'review_render.web_base_from_remote("git.example.test:acme/widget")'
    )
    want = "('https://git.example.test/acme/widget', 'https://git.example.test/acme/widget', 'https://git.example.test/acme/widget')"

    assert got == want, f"got {got!r}, want {want!r}"


def test_a_remote_that_names_no_host_and_repository_gives_no_web_url():
    """pablo-code-review render: a remote that names no host and repository gives no web URL"""
    got = render_expr(
        'review_render.web_base_from_remote("/srv/git/widget.git"), review_render.web_base_from_remote("ftp://host/o/r"), '
        'review_render.web_base_from_remote(""), review_render.web_base_from_remote("https://host/onlyone")'
    )

    assert got == "(None, None, None, None)", f"got {got!r}"


def test_two_paths_that_share_a_file_name_show_their_parent_directory_and_deeper_when_they_match():
    """pablo-code-review render: two paths that share a file name show their parent directory, and deeper when the parents also match"""
    got = render_expr('review_render.short_paths(["a/x/i.md", "b/x/i.md", "c/j.md", "i.md"])')
    want = "{'a/x/i.md': 'a/x/i.md', 'b/x/i.md': 'b/x/i.md', 'c/j.md': 'j.md', 'i.md': 'i.md'}"

    assert got == want, f"got {got!r}, want {want!r}"


def test_a_pull_request_round_links_each_location_to_the_head(run, rounds, tmp_path):
    """pablo-code-review render: a pull request round links each location to the head in every table and Locations line"""
    result, report = variant(run, rounds.base, tmp_path, "link-pr", "pass")
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    want = [
        f"| B1 | BLOCK | [pay.ts:30-32]({BLOB}/src/pay.ts#L30-L32) | code-qa | a retry after a gateway timeout charges the card twice |",
        f"Locations: [order.ts:10-14]({BLOB}/src/order.ts#L10-L14), [order.ts:12]({BLOB}/src/order.ts#L12)",
        "| G2 | GAP | — | code-qa | src/new-util.ts has no test |",
        "| F2 | — | code-reviewer | A dependency version moved in the lockfile |",
        "### G2 GAP —: src/new-util.ts has no test",
    ]

    assert result.code == 0, str(result)
    for line in want:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_a_pull_request_manifest_with_no_web_base_key_still_gets_links(run, rounds, tmp_path):
    """pablo-code-review render: a pull request manifest with no web_base key still gets links"""
    result, report = variant(run, rounds.base, tmp_path, "link-old-manifest", 'manifest.pop("web_base", None)')
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    line = f"| G1 | GAP | [order.ts:10]({BLOB}/src/order.ts#L10) | tests-reviewer | checkout with a 25.00 discount on a 20.00 subtotal → total 0.00 (boundary) |"

    assert result.code == 0, str(result)
    assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


RANGE_TARGET = 'manifest["target"] = {"kind": "range", "text": "main..feature", "repo": "widget"}; '


def test_a_range_round_links_with_the_web_base_prepare_stored(run, rounds, tmp_path):
    """pablo-code-review render: a range round links with the web_base prepare stored"""
    code = RANGE_TARGET + 'manifest["web_base"] = "https://git.example.test/acme/widget"'
    result, report = variant(run, rounds.base, tmp_path, "link-range-stored", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    line = f"| G1 | GAP | [order.ts:10]({BLOB}/src/order.ts#L10) | tests-reviewer | checkout with a 25.00 discount on a 20.00 subtotal → total 0.00 (boundary) |"

    assert result.code == 0, str(result)
    assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_a_range_round_with_no_web_base_shows_short_names_as_plain_text_without_an_error(run, rounds, tmp_path):
    """pablo-code-review render: a range round with no web_base shows short names as plain text, without an error"""
    code = RANGE_TARGET + 'manifest.pop("web_base", None)'
    result, report = variant(run, rounds.base, tmp_path, "link-range-none", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    want = [
        "| B1 | BLOCK | pay.ts:30-32 | code-qa | a retry after a gateway timeout charges the card twice |",
        "Locations: order.ts:10-14, order.ts:12",
    ]

    assert result.code == 0, str(result)
    for line in want:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"
    assert not any("](http" in line for line in lines), f"a link was written, {report}"


def test_two_paths_of_the_report_with_the_same_file_name_show_their_directory(run, rounds, tmp_path):
    """pablo-code-review render: two paths of the report with the same file name show their directory in the tables, the heading, the Locations line and the diagram"""
    code = (
        'item = next(i for i in items_doc["items"] if i["id"] == "H2"); item["location"] = "lib/order.ts:12"; '
        'item["locations"] = [{"path": "lib/order.ts", "start": 10, "end": 14}, {"path": "lib/order.ts", "start": 12, "end": 12}]'
    )
    result, report = variant(run, rounds.base, tmp_path, "short-collision", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    want = [
        f"| H2 | HIGH | [lib/order.ts:12]({BLOB}/lib/order.ts#L12) (+1) | code-qa, code-reviewer | The catch block returns an empty total |",
        f"| G1 | GAP | [src/order.ts:10]({BLOB}/src/order.ts#L10) | tests-reviewer | checkout with a 25.00 discount on a 20.00 subtotal → total 0.00 (boundary) |",
        "### H2 HIGH lib/order.ts:12: The catch block returns an empty total",
        "### G1 GAP src/order.ts:10: checkout with a 25.00 discount on a 20.00 subtotal → total 0.00 (boundary)",
        f"Locations: [lib/order.ts:10-14]({BLOB}/lib/order.ts#L10-L14), [lib/order.ts:12]({BLOB}/lib/order.ts#L12)",
        '  n2["src/order.ts: order total calculation (H2, L1, G1)"]',
    ]

    assert result.code == 0, str(result)
    for line in want:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_a_path_with_brackets_and_parentheses_cannot_close_the_link_text_or_the_url(run, rounds, tmp_path):
    """pablo-code-review render: a path with brackets and parentheses cannot close the link text or the url"""
    code = (
        'item = next(i for i in items_doc["items"] if i["id"] == "G1"); '
        'item["location"] = "src/x](evil)y.ts:10"; '
        'item["locations"] = [{"path": "src/x](evil)y.ts", "start": 10, "end": 10}]'
    )
    result, report = variant(run, rounds.base, tmp_path, "link-hostile-path", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    line = (
        f"| G1 | GAP | [x\\](evil)y.ts:10]({BLOB}/src/x%5D%28evil%29y.ts#L10) | tests-reviewer | "
        "checkout with a 25.00 discount on a 20.00 subtotal → total 0.00 (boundary) |"
    )

    assert result.code == 0, str(result)
    assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_the_html_does_not_wrap_findings_in_details_and_its_details_are_the_sections(rounds):
    """pablo-code-review render: the html does not wrap findings in details and its details are the sections"""
    page = rounds.html.read_text(encoding="utf-8")
    wanted = [
        'if (title === "Explanation") return [details(heading, nodes, true)];',
        'OPEN_SECTIONS = ["Flow", "Findings"]',
    ]

    assert "function findings(" not in page, "findings are wrapped"
    assert page.count('createElement("details")') == 1, f"{page.count('createElement(\"details\")')} details calls"
    for needle in wanted:
        assert needle in page, f"sections are not: missing {needle!r}"


def test_the_expand_and_collapse_buttons_act_on_the_top_level_sections_only(rounds):
    """pablo-code-review render: the expand and collapse buttons act on the top-level sections only"""
    page = rounds.html.read_text(encoding="utf-8")

    assert 'document.querySelectorAll("#out > details")' in page, "buttons do not reach the top-level sections"
    assert 'querySelectorAll("#out details")' not in page, "buttons reach nested blocks"


def test_the_html_gives_finding_headings_their_id_and_turns_listed_ids_into_anchors(rounds):
    """pablo-code-review render: the html gives finding headings their id and turns listed ids into anchors"""
    page = rounds.html.read_text(encoding="utf-8")
    wanted = [
        "FINDING_HEAD = /^([A-Z]+[0-9]+) (BLOCK|HIGH|MEDIUM|LOW|NIT|GAP|QUESTION) /",
        "heading.id = found[1]",
        'link.href = "#" + id',
        "ids.has(id)",
        "h3[id] { scroll-margin-top: 4rem; }",
    ]

    for needle in wanted:
        assert needle in page, f"anchor logic missing {needle!r}"


def test_the_html_opens_the_sections_that_hold_the_target_on_load_and_on_hash_navigation(rounds):
    """pablo-code-review render: the html opens the sections that hold the target on load and on hash navigation"""
    page = rounds.html.read_text(encoding="utf-8")

    for needle in ('addEventListener("hashchange", reveal)', 'closest("details")', "box.open = true", "scrollIntoView()"):
        assert needle in page, f"hash handling missing {needle!r}"


def test_the_html_puts_sources_and_locations_on_separate_lines_through_the_renderer(rounds):
    """pablo-code-review render: the html puts Sources and Locations on separate lines through the renderer, with the .md untouched"""
    page = rounds.html.read_text(encoding="utf-8")
    lines = rounds.report.read_text(encoding="utf-8").splitlines()

    assert "breaks: true" in page, "line break handling missing from the page"
    assert "Sources: code-qa F2 (LOW); code-reviewer F2 (MEDIUM)" in lines, f"sources line changed"
    assert any(line.startswith("Locations: [order.ts:10-14]") for line in lines), "locations line changed"


def test_the_html_links_open_outside_the_page_and_only_http_and_https_urls_survive(rounds):
    """pablo-code-review render: the html links open outside the page and only http and https urls survive the renderer"""
    page = rounds.html.read_text(encoding="utf-8")

    assert 'link.rel = "noopener noreferrer"' in page, "link hardening missing"
    assert "SAFE_URL = /^https?:" in page, "url filter missing"


def test_the_markdown_links_of_the_report_reach_the_html_payload(rounds):
    """pablo-code-review render: the markdown links of the report reach the html payload"""
    got = check(
        HTML_PAYLOAD
        + '\na = payload(sys.argv[2])\n'
        + "print(1 if a is not None and '[pay.ts:30-32](' + sys.argv[3] + '/src/pay.ts#L30-L32)' in a else 0)\n",
        rounds.html,
        BLOB,
    )

    assert got == "1", f"link missing in the payload, {rounds.html}"


def test_the_script_of_the_html_is_valid_javascript(rounds, tmp_path):
    """pablo-code-review render: the script of the html is valid JavaScript"""
    node = shutil.which("node")
    if node is None:
        return
    page = rounds.html.read_text(encoding="utf-8")
    script = re.findall(r"<script>(.*?)</script>", page, re.S)[-1]
    path = tmp_path / "page.js"
    path.write_text(script, encoding="utf-8")
    completed = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)

    assert completed.returncode == 0, f"script does not parse: {completed.stderr}"


def test_every_code_fence_of_the_golden_reports_declares_a_language(rounds):
    """pablo-code-review render: every code fence of the golden reports declares a language"""
    got = check(
        FENCE_CHECK + "\nprint(1 if all(check(f)[1] == 0 and check(f)[0] > 0 for f in sys.argv[2:]) else 0)",
        rounds.report,
        rounds.report_all,
        GOLDEN_ALL,
        GOLDEN,
    )

    assert got == "1", "a bare fence in a golden or a report"


FIX_BARE_FENCE = r'''doc["items"]["B1"]["fix"] = "```\nconst requestId = idempotencyKey(order.id);\n```"
doc["items"]["H1"]["example"] = "Input:\n```\nx\n```"'''


def test_a_fix_and_an_example_with_a_bare_opening_fence_are_rendered_with_text(run, rounds, tmp_path):
    """pablo-code-review render: a fix and an example with a bare opening fence are rendered with text, never rejected"""
    result, report = variant(run, rounds.base, tmp_path, "fix-bare-fence", FIX_BARE_FENCE)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []

    assert result.code == 0, str(result)
    assert report.is_file(), f"exit {result.code}, output {output(result)}"
    assert lines.count("```text") == 2, f"{lines.count('```text')} text fences, {result}"
    assert "Example: Input:" in lines, f"the example line is missing, exit {result.code}, output {output(result)}"


def test_a_draft_with_a_bare_opening_fence_is_quoted_with_text_the_closing_fence_stays():
    """pablo-code-review render: a draft with a bare opening fence is quoted with text, the closing fence stays"""
    got = render_expr(r'repr(review_render.draft_block("Why not?\n```\nx\n```"))')
    want = r"'> Draft comment: Why not?\n> ```text\n> x\n> ```'"

    assert got == want, f"got {got!r}, want {want!r}"


def test_after_the_bare_fence_fallback_no_fence_of_the_report_or_the_html_payload_is_bare(run, rounds, tmp_path):
    """pablo-code-review render: after the bare fence fallback no fence of the report or the html payload is bare"""
    result, report = variant(run, rounds.base, tmp_path, "fix-bare-fence", FIX_BARE_FENCE)
    generated = report.with_suffix(".html")
    payload_file = tmp_path / "fix-bare-payload.txt"
    got = check(
        FENCE_CHECK
        + HTML_PAYLOAD
        + "\na = payload(sys.argv[2]); open(sys.argv[4], 'w').write(a); "
        + "print(1 if check(sys.argv[3])[1] == 0 and check(sys.argv[4])[1] == 0 and '```text' in a else 0)\n",
        generated,
        report,
        payload_file,
    )

    assert result.code == 0, str(result)
    assert got == "1", f"a bare fence remains, exit {result.code}, output {output(result)}"


def test_a_fix_that_declares_a_language_keeps_it_and_gets_no_text_fence(run, rounds, tmp_path):
    """pablo-code-review render: a fix that declares a language keeps it and gets no text fence"""
    code = 'doc["items"]["B1"]["fix"] = "```kotlin\\nval rate = rates[kind] ?: 0\\n```"'
    result, report = variant(run, rounds.base, tmp_path, "fix-with-language", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []

    assert result.code == 0, str(result)
    assert "```kotlin" in lines, f"the declared language is gone, exit {result.code}, output {output(result)}"
    assert "```text" not in lines, f"a text fence was added, exit {result.code}, output {output(result)}"


def validate(base, code):
    """The violations validate_interpretation reports on the base work dir after `code` runs."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    doc = document(base / "interpretation.json")
    items_doc = document(base / "items.json")
    comments = document(base / "comments.json")
    prior = document(base / "manifest.json")["prior"]
    nodes = items_doc["nodes"]
    exec(code, {"doc": doc, "items_doc": items_doc, "comments": comments, "prior": prior, "nodes": nodes, "json": json})
    return "\n".join(review_render.validate_interpretation(doc, items_doc, nodes, prior, comments))


def test_the_fix_shape_rule_is_unchanged(rounds):
    """pablo-code-review render: the fix shape rule is unchanged, a bare fix fence is accepted by validation and a prose fix is still rejected"""
    accepted = validate(rounds.base, 'doc["items"]["L1"]["fix"] = "```\\nx\\n```"')
    rejected = validate(rounds.base, 'doc["items"]["L1"]["fix"] = "rename it"')

    assert "items.L1.fix" not in accepted, f"a bare fix fence is rejected: {accepted!r}"
    assert "items.L1.fix: must be null or one fenced code block" in rejected, f"a prose fix is accepted: {rejected!r}"


def test_the_mermaid_fence_stays_mermaid(rounds):
    """pablo-code-review render: the mermaid fence stays mermaid"""
    lines = rounds.report.read_text(encoding="utf-8").splitlines()

    assert lines.count("```mermaid") == 1, f"{lines.count('```mermaid')} mermaid fences"


def test_the_html_pins_highlight_js_with_the_versions_and_integrity_hashes_the_renderer_records(rounds):
    """pablo-code-review render: the html pins highlight.js, its language files and its two themes with the versions and integrity hashes the renderer records"""
    got = check(HLJS_CHECK, SCRIPTS, rounds.html)

    assert got == "1", f"highlight.js assets missing or unpinned in {rounds.html}"


def test_the_highlight_call_covers_the_pre_code_blocks_and_skips_mermaid(rounds):
    """pablo-code-review render: the highlight call covers the pre > code blocks, skips mermaid, maps aliases and leaves a block plain when hljs, the language or the call is missing"""
    page = rounds.html.read_text(encoding="utf-8")
    wanted = [
        'out.querySelectorAll("pre > code")',
        'classList.contains("mermaid")',
        "hljs.highlightElement(block)",
        'typeof hljs === "undefined"',
        "!hljs.getLanguage(lang)",
        "FENCE_ALIASES = {",
        'sbt: "scala"',
        "catch (error) { console.error(error); }",
    ]

    for needle in wanted:
        assert needle in page, f"highlight guard missing {needle!r}"
    assert page.count("hljs.highlightElement") == 1, f"{page.count('hljs.highlightElement')} highlight calls"
    assert re.search(r"FENCE_LANG = /\^\[a-z0-9\+#._-\]\{1,20\}\$/", page), "the language pattern of a fence changed"


def test_the_highlight_call_runs_after_marked_renders_and_mermaid_blocks_keep_their_path(rounds):
    """pablo-code-review render: the highlight call runs after marked renders and mermaid blocks keep their own path"""
    page = rounds.html.read_text(encoding="utf-8")
    script = re.findall(r"<script>(.*?)</script>", page, re.S)[-1]

    assert script.index("marked.parse(markdown)") < script.index("highlightCode();") < script.index("mermaid.run("), (
        "the highlight call is out of order"
    )
    assert '<pre class="mermaid">' in script, "mermaid blocks lost their path"


def test_the_html_links_the_three_base_stylesheets_each_with_its_integrity_and_crossorigin(rounds):
    """pablo-code-review render: the html links the three base stylesheets, each with its integrity and crossorigin"""
    got = check(SHEET_CHECK + "\nprint(sheets_carried(open(sys.argv[2]).read()))", rounds.html)

    assert got == "1", f"base stylesheet missing, duplicated or unexpected in {rounds.html}"


def test_the_three_base_stylesheets_come_in_order_before_the_themes_and_the_page_style(rounds):
    """pablo-code-review render: the three base stylesheets come in order, before the highlight themes and before the page style"""
    got = check(SHEET_CHECK + "\nprint(sheets_ordered(open(sys.argv[2]).read()))", rounds.html)

    assert got == "1", f"base stylesheet order or position wrong in {rounds.html}"


def test_the_three_base_stylesheets_pin_exact_versions(rounds):
    """pablo-code-review render: the three base stylesheets pin exact versions, never @latest, @next or a range"""
    got = check(SHEET_CHECK + "\nprint(sheets_pinned(open(sys.argv[2]).read()))", rounds.html)

    assert got == "1", f"base stylesheet unpinned in {rounds.html}"


def test_the_pure_sheet_is_pure_min_alone_with_no_responsive_grid_and_no_table_module(rounds):
    """pablo-code-review render: the pure sheet is pure-min alone, with no responsive grid and no separate table module"""
    got = check(SHEET_CHECK + "\nprint(sheets_pure_only(open(sys.argv[2]).read()))", rounds.html)

    assert got == "1", f"pure sheet layer wrong in {rounds.html}"


PREFIX = "sys.path.insert(0, sys.argv[2]); import review_render\n"


def test_the_page_style_reverts_what_the_base_sheets_fix_on_html_table_and_cells(rounds):
    """pablo-code-review render: the page style reverts what the base sheets fix on html, table and th, td and keeps the borders"""
    got = check(PREFIX + REVERT_CHECK + "\nprint(reverts(review_render.HTML_STYLE))\n", SCRIPTS)

    assert got == "1", "page style does not revert the base sheets"


def scale(fact):
    """The verdict of one type-scale check over the page style."""
    return check(PREFIX + SCALE_CHECK + f"\nprint({fact}(review_render.HTML_STYLE))\n", SCRIPTS)


def test_the_root_is_112_5_percent_and_the_body_reads_one_rem_over_1_55():
    """pablo-code-review render: the root is 112.5% and the body reads 1rem over 1.55"""
    assert scale("root_scale") == "1", "root or body size wrong"


def test_every_font_size_of_the_page_reaches_the_floor_through_the_scale_tokens_with_no_px_size():
    """pablo-code-review render: every font size of the page reaches .85rem, through the scale tokens, with no px size"""
    assert scale("floor") == "1", "a font size sits below the floor or off the scale"


def test_headings_use_one_clamp_scale_of_rem_a_line_height_of_1_2_and_balanced_wrapping():
    """pablo-code-review render: h1, h2, h3 use one clamp scale of rem, a line-height of 1.2 and balanced wrapping"""
    assert scale("heading_scale") == "1", "heading scale wrong"


def test_headings_track_tight_and_every_uppercase_label_tracks_five_hundredths_of_an_em():
    """pablo-code-review render: headings track tight and every uppercase label tracks .05em"""
    assert scale("tracking") == "1", "tracking wrong"


def test_paragraphs_hold_a_72ch_measure_with_pretty_wrapping_and_tables_never_wrap_balance():
    """pablo-code-review render: paragraphs hold a 72ch measure with pretty wrapping and tables never wrap-balance"""
    assert scale("measure") == "1", "prose measure wrong"


def test_every_numeric_font_weight_is_400_or_more():
    """pablo-code-review render: every numeric font weight is 400 or more"""
    assert scale("weights") == "1", "a font weight is below 400"


def test_the_id_column_and_the_group_count_use_tabular_numbers():
    """pablo-code-review render: the id column and the group count use tabular numbers"""
    assert scale("tabular") == "1", "tabular numbers missing"


def test_list_items_read_at_1_55_while_table_cells_keep_1_45():
    """pablo-code-review render: list items read at 1.55 while table cells keep 1.45"""
    assert scale("leading") == "1", "list or cell leading wrong"


def contrast_out():
    """The contrast ratios of both schemes of the page, as the bash case printed them."""
    return check(
        PREFIX + CONTRAST_CHECK + 'print(" ".join("%s %.2f %.2f" % row for row in contrast(review_render.HTML_STYLE)))\n',
        SCRIPTS,
    )


def test_every_text_severity_and_diff_colour_reaches_4_5_to_1_in_both_schemes():
    """pablo-code-review render: every text, severity and diff colour reaches 4.5:1 in both schemes (WCAG luminance)"""
    printed = contrast_out()
    fields = printed.split()

    assert len(fields) == 6 and float(fields[1]) >= 4.5 and float(fields[4]) >= 4.5, (
        f"a text colour falls below 4.5:1: {printed}"
    )


def test_the_accent_keeps_3_to_1_against_bg_surface_and_surface_2_in_both_schemes():
    """pablo-code-review render: the accent keeps 3:1 against bg, surface and surface-2 in both schemes, for the focus ring"""
    printed = contrast_out()
    fields = printed.split()

    assert len(fields) == 6 and float(fields[2]) >= 3 and float(fields[5]) >= 3, (
        f"the focus ring colour falls below 3:1: {printed}"
    )


def fluid(fact):
    """The verdict of one layout check over the page style."""
    return check(PREFIX + FLUID_CHECK + f"\nprint({fact}(review_render.HTML_STYLE))\n", SCRIPTS)


def test_main_is_fluid_with_no_max_width_and_no_60rem():
    """pablo-code-review render: main is fluid, min(100% - 2rem, 90rem), with no max-width and no 60rem"""
    assert fluid("fluid_main") == "1", "main is not fluid"


def test_every_fixed_width_is_relative_or_at_most_16rem():
    """pablo-code-review render: every fixed width, min-width, max-width and flex-basis is relative or at most 16rem, so none outgrows 390px"""
    assert fluid("fixed_widths") == "1", "a fixed width exceeds 16rem without a relative term"


def test_the_phone_block_under_40rem_stacks_the_facts_and_comes_after_the_base_rules():
    """pablo-code-review render: the phone block under 40rem stacks the facts, stretches the postit bar and result, pads the bottom, and comes after the base rules without stacking tables"""
    assert fluid("phone") == "1", "phone block wrong"


def test_both_dialogs_size_by_min_92vw_with_90vh_then_90dvh_and_share_one_card_rule():
    """pablo-code-review render: both dialogs size by min(92vw, ...) with 90vh then 90dvh and share one grouped card rule"""
    assert fluid("dialogs") == "1", "dialog sizing or the grouped card rule wrong"


def test_tables_scroll_in_their_own_box_and_source_and_place_cells_stay_nowrap():
    """pablo-code-review render: tables scroll in their own box, source and place cells stay nowrap, the Title cell has a fluid min-width and the result is capped at min(22rem, 100%)"""
    assert fluid("tables") == "1", "table scroll, nowrap or fluid widths wrong"


def test_the_hit_token_is_2_25rem_in_the_light_root_and_2_5rem_on_a_coarse_pointer():
    """pablo-code-review render: --hit is 2.25rem in the light root, 2.5rem on body for a coarse pointer, the controls reach it and the postit checkbox stays native"""
    assert fluid("hit") == "1", "hit areas wrong"


def test_focus_is_a_2px_accent_ring_and_no_bare_focus_or_outline_removal_exists():
    """pablo-code-review render: focus is a 2px accent :focus-visible ring and no bare :focus or outline removal exists"""
    assert fluid("focus") == "1", "focus ring wrong"


def test_every_transition_animation_and_smooth_scroll_sits_under_prefers_reduced_motion():
    """pablo-code-review render: every transition, animation and smooth scroll sits under prefers-reduced-motion: no-preference"""
    assert fluid("motion") == "1", "motion outside no-preference"


def test_a_finding_inside_the_dialog_drops_its_own_background_and_keeps_the_severity_border():
    """pablo-code-review render: a finding inside the dialog drops its own background and keeps the severity border"""
    assert fluid("nesting") == "1", "nested box kept"


def test_the_viewport_meta_is_exactly_the_default_and_nothing_blocks_zoom(rounds):
    """pablo-code-review render: the viewport meta is exactly width=device-width, initial-scale=1 and nothing blocks zoom"""
    page = rounds.html.read_text(encoding="utf-8")

    assert page.count('<meta name="viewport" content="width=device-width, initial-scale=1">') == 1, "viewport meta wrong"
    assert page.count('name="viewport"') == 1, f"{page.count('name=\"viewport\"')} viewport metas"
    assert not re.search(r"maximum-scale|user-scalable|minimum-scale", page), "zoom blocked"


def test_the_status_role_marks_the_postit_status_element_once_and_nowhere_else(rounds):
    """pablo-code-review render: role=status marks the postit status element once and nowhere else"""
    page = rounds.html.read_text(encoding="utf-8")
    found = re.search(
        r"postitStatus = document.createElement[^\n]*\n[^\n]*\n[^\n]*setAttribute\(\"role\", \"status\"\)", page
    )

    assert page.count('"role", "status"') == 1, f"{page.count('\"role\", \"status\"')} status roles"
    assert 'role="status"' not in page, "the status role is written as markup"
    assert found is not None, "the status role is off the postit status element"


HOSTILE_CODE = r'''doc["items"]["B1"]["fix"] = "```ts\nconst s = \"</script><img src=x onerror=alert(7)>\";\n```"
doc["items"]["H1"]["example"] = "```text\n<!-- </script><script>alert(8)</script> -->\n```"'''


def test_hostile_text_inside_code_blocks_stays_inert_in_the_html_and_round_trips_in_the_payload(run, rounds, tmp_path):
    """pablo-code-review render: hostile text inside code blocks stays inert in the html and still round-trips in the payload"""
    result, report = variant(run, rounds.base, tmp_path, "hostile-code", HOSTILE_CODE)
    generated = report.with_suffix(".html")
    bare = tmp_path / "hostile-bare.html"
    script = report.read_text(encoding="utf-8")
    policy = (
        "import sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import review_render\n"
        "open(sys.argv[3], 'w').write(review_render.render_html(open(sys.argv[2]).read()))\n"
    )
    rendered = subprocess.run(
        [sys.executable, "-c", policy, str(SCRIPTS), str(report), str(bare)], capture_output=True, text=True
    )
    page = generated.read_text(encoding="utf-8") if generated.is_file() else ""
    payload_check = check(
        HTML_PAYLOAD
        + '\na = payload(sys.argv[2])\n'
        + "print(1 if a is not None and '<img src=x onerror=alert(7)>' in a and '<script>alert(8)</script>' in a else 0)\n",
        generated,
    )

    assert rendered.returncode == 0, f"render_html failed: {rendered.stderr}"
    assert result.code == 0, str(result)
    assert page, f"exit {result.code}, output {output(result)}, {generated} missing"
    for live in ("<img src=x", "<script>alert", "<!-- "):
        assert live not in page, f"{live!r} reached {generated}"
    bare_text = bare.read_text(encoding="utf-8") if bare.is_file() else ""
    offdiff = page.count('id="postit-offdiff"')
    extra = 3 + offdiff
    assert offdiff <= 1, f"{generated} repeats the postit-offdiff element"
    assert page.count("<script") == bare_text.count("<script") + extra, (
        f"{page.count('<script')} script elements against {bare_text.count('<script')} on the bare page"
    )
    assert page.count("</script") == bare_text.count("</script") + extra, (
        f"{page.count('</script')} closing elements on {generated}"
    )
    for element in ('id="postit"', 'id="postit-raised"', 'id="postit-suggestions"'):
        assert page.count(element) == 1, f"{element} appears {page.count(element)} times in {generated}"
        assert element not in bare_text, f"the bare page carries {element}"
    assert "postit-blocked" not in page, f"{generated} carries postit-blocked"
    assert "</script>" in page, f"{generated} carries no script element"
    assert payload_check == "1", "the payload lost the hostile text"
    assert "code: (token) =>" in page, "the code renderer is missing"
    assert 'escapeHtml(token.text) + "</code></pre>' in page, "the code renderer lost its escape"


def test_hostile_links_in_a_finding_stay_text_in_the_payload_and_never_become_markup(run, rounds, tmp_path):
    """pablo-code-review render: hostile links in a finding stay text in the payload and never become markup in the page"""
    code = (
        'doc["items"]["H1"]["explanation"] = "See [click](javascript:alert(1)) and ![p](data:text/html,x) '
        'and [v](vbscript:x) and <a href=\\"javascript:alert(2)\\">z</a>"'
    )
    result, report = variant(run, rounds.base, tmp_path, "link-injection", code)
    page = report.with_suffix(".html")
    text = page.read_text(encoding="utf-8") if page.is_file() else ""

    assert result.code == 0, str(result)
    assert '<a href="javascript' not in text, f"exit {result.code}, output {output(result)}, a javascript link is markup"
    assert '[click](javascript:alert(1))' in text, "the link text is gone from the page"
    assert "SAFE_URL = /^https?:" in text, "the url filter is missing"
    assert "html: (token) => escapeHtml(token.text)" in text, "the html renderer lost its escape"


PRIOR_TABLE = r'''manifest["prior"] = [{"id": "r1:H1", "title": "The catch block returns an empty total", "severity": "HIGH", "location": "src/order.ts:12"}, {"id": "r1:B1", "title": "Retry | duplicates", "severity": "BLOCK", "location": "src/pay.ts:30"}]
doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": "rethrown in the catch block", "current_id": None}, {"id": "r1:B1", "status": "open", "reason": None, "current_id": "B1"}]'''

PRIOR_LINES = [
    "## Prior rounds",
    "| Prior item | Title | Status |",
    "| r1:H1 | The catch block returns an empty total | resolved: rethrown in the catch block |",
    r"| r1:B1 | Retry \| duplicates | open (now B1) |",
    'prior: [{"current_id": null, "id": "r1:H1", "reason": "rethrown in the catch block", "status": "resolved", '
    '"title": "The catch block returns an empty total"}, {"current_id": "B1", "id": "r1:B1", "reason": null, '
    '"status": "open", "title": "Retry | duplicates"}]',
]


def test_the_prior_rounds_table_and_front_matter_carry_the_status_of_each_prior_item(run, rounds, tmp_path):
    """pablo-code-review render: the prior rounds table and front matter carry the status of each prior item"""
    result, report = variant(run, rounds.base, tmp_path, "prior-table", PRIOR_TABLE)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []

    assert result.code == 0, str(result)
    for line in PRIOR_LINES:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_edges_are_written_sorted_by_node_index_whatever_their_order_in_the_interpretation(run, rounds, tmp_path):
    """pablo-code-review render: edges are written sorted by node index whatever their order in the interpretation"""
    result, report = variant(run, rounds.base, tmp_path, "edges-reversed", 'doc["mermaid"]["edges"].reverse()')

    assert result.code == 0, str(result)
    assert report.read_bytes() == GOLDEN.read_bytes(), f"exit {result.code}, the report differs from the golden"


def test_items_are_written_sorted_by_severity_and_id_whatever_their_order_in_items_json(run, rounds, tmp_path):
    """pablo-code-review render: items are written sorted by severity and id whatever their order in items.json"""
    result, report = variant(run, rounds.base, tmp_path, "items-reversed", 'items_doc["items"].reverse()')

    assert result.code == 0, str(result)
    assert report.read_bytes() == GOLDEN.read_bytes(), f"exit {result.code}, the report differs from the golden"


def test_a_double_quote_in_a_path_is_written_as_a_quot_entity_in_the_flowchart(run, rounds, tmp_path):
    """pablo-code-review render: a double quote in a path is written as #quot; in the flowchart"""
    result, report = variant(
        run, rounds.base, tmp_path, "quote-path", 'items_doc["nodes"][0]["path"] = "src/a\\"b.ts"'
    )
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []

    assert result.code == 0, str(result)
    assert lines.count('  n1["a#quot;b.ts: new rounding helper (H1, N1, Q1)"]') == 1, (
        f"exit {result.code}, output {output(result)}, flowchart wrong"
    )


def test_a_round_with_no_block_high_or_gap_falls_to_the_medium_tier(run, rounds, tmp_path):
    """pablo-code-review render: a round with no BLOCK, HIGH or GAP falls to the MEDIUM tier"""
    code = (
        'for i in [j for j in items_doc["items"] if j["severity"] != "FYI"]:\n'
        '    i["severity"] = {"BLOCK": "MEDIUM", "HIGH": "MEDIUM", "GAP": "LOW"}.get(i["severity"], i["severity"])'
    )
    result, report = variant(run, rounds.base, tmp_path, "medium-tier", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    want = [
        f"| B1 | MEDIUM | [pay.ts:30-32]({BLOB}/src/pay.ts#L30-L32) | code-qa | a retry after a gateway timeout charges the card twice |",
        '- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"',
    ]

    assert result.code == 0, str(result)
    for line in want:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


def test_a_round_with_nothing_above_low_shows_low_and_nit_together(run, rounds, tmp_path):
    """pablo-code-review render: a round with nothing above LOW shows LOW and NIT together"""
    code = (
        'for i in [j for j in items_doc["items"] if j["severity"] != "FYI"]:\n'
        '    i["severity"] = {"BLOCK": "LOW", "HIGH": "LOW", "GAP": "LOW", "MEDIUM": "LOW"}.get(i["severity"], i["severity"])'
    )
    result, report = variant(run, rounds.base, tmp_path, "low-tier", code)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []
    want = [
        f"| L1 | LOW | [order.ts:15]({BLOB}/src/order.ts#L15) | code-reviewer | Branch a \\| b can be one lookup |",
        f"| N1 | NIT | [new-util.ts:3]({BLOB}/src/new-util.ts#L3) | code-reviewer | Rename tmp to roundedCents |",
        '- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"',
    ]

    assert result.code == 0, str(result)
    for line in want:
        assert lines.count(line) == 1, f"exit {result.code}, output {output(result)}, missing {line!r}"


QUESTION_ONLY = r'''for i in [j for j in items_doc["items"] if j["severity"] != "FYI"]:
    i["severity"] = "QUESTION"
for entry in doc["items"].values():
    entry["draft"] = "Is this intended?"
    entry["example"] = None
    entry["existing_comment"] = None
    entry["no_match_reason"] = "No earlier comment raises this question."'''


def test_a_round_of_questions_alone_shows_no_finding_and_names_every_question(run, rounds, tmp_path):
    """pablo-code-review render: a round of questions alone shows no finding and names every question"""
    result, report = variant(run, rounds.base, tmp_path, "question-only", QUESTION_ONLY)
    lines = report.read_text(encoding="utf-8").splitlines() if report.is_file() else []

    assert result.code == 0, str(result)
    assert "No findings." in lines, f"exit {result.code}, output {output(result)}, the report names a finding"
    assert any(line.startswith("- QUESTION: 12 items ") for line in lines), (
        f"exit {result.code}, output {output(result)}, the questions are not named"
    )


def excerpt_of(location, diff):
    """The lines review_render.excerpt reads for `location` in `diff`, joined by `~`."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render
    from report_parsers import parse_location

    return "~".join(review_render.excerpt(diff, parse_location(location)))


DELETED_THEN_ADDED = (
    "diff --git a/docs/old.md b/docs/old.md\n--- a/docs/old.md\n+++ /dev/null\n@@ -1,2 +0,0 @@\n"
    "-# Old notes\n-Superseded by the order guide.\n"
    "diff --git a/src/a.ts b/src/a.ts\nnew file mode 100644\n--- /dev/null\n+++ b/src/a.ts\n@@ -0,0 +1,2 @@\n"
    "+export const a = 1;\n+export const b = 2;"
)


def test_a_fragment_of_a_deleted_file_never_takes_lines_from_the_file_after_it():
    """pablo-code-review render: a fragment of a deleted file never takes lines from the file after it"""
    got = excerpt_of("docs/old.md:1-2", DELETED_THEN_ADDED)

    assert got == "-# Old notes~-Superseded by the order guide.", f"got {got!r}"


def test_a_fragment_of_an_added_file_starts_at_its_own_hunks():
    """pablo-code-review render: a fragment of an added file starts at its own hunks"""
    got = excerpt_of("src/a.ts:1-2", DELETED_THEN_ADDED)

    assert got == "+export const a = 1;~+export const b = 2;", f"got {got!r}"


def test_a_fragment_of_a_renamed_file_is_read_from_the_diff_git_line():
    """pablo-code-review render: a fragment of a renamed file is read from the diff --git line"""
    diff = (
        "diff --git a/old.ts b/new.ts\nsimilarity index 90%\nrename from old.ts\nrename to new.ts\n"
        "@@ -1,2 +1,2 @@\n-const a = 1;\n+const a = 2;\n const b = 3;"
    )
    got = excerpt_of("new.ts:1-2", diff)

    assert got == "-const a = 1;~+const a = 2;~ const b = 3;", f"got {got!r}"


def test_a_removed_line_that_looks_like_a_header_is_not_read_as_one():
    """pablo-code-review render: a removed line that looks like a header is not read as one"""
    diff = "diff --git a/src/a.ts b/src/a.ts\n--- a/src/a.ts\n+++ b/src/a.ts\n@@ -1,3 +1,3 @@\n const a = 1;\n--- a/fake\n+const c = 3;"
    got = excerpt_of("src/a.ts:2", diff)

    assert got == "--- a/fake~+const c = 3;", f"got {got!r}"


def test_a_removed_line_keeps_its_old_number_across_two_change_groups_in_one_hunk():
    """pablo-code-review render: a removed line keeps its old number across two change groups in one hunk"""
    diff = "diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,4 +1,4 @@\n a\n-b\n+B\n c\n-d\n+D"
    got = excerpt_of("a.ts:1-4", diff)

    assert got == " a~-b~+B~ c~-d~+D", f"got {got!r}"


def test_a_diff_line_that_looks_like_a_file_header_inside_a_skipped_hunk_is_not_read_as_one():
    """pablo-code-review render: a diff line that looks like a file header inside a skipped hunk is not read as one"""
    diff = (
        "diff --git a/other.ts b/other.ts\n--- a/other.ts\n+++ b/other.ts\n@@ -1,1 +1,2 @@\n x\n+++ b/a.ts\n"
        "@@ -1,0 +2,1 @@\n+leak\ndiff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,1 +1,1 @@\n+y = 2"
    )
    got = excerpt_of("a.ts:1-2", diff)

    assert got == "+y = 2", f"got {got!r}"


def test_a_quoted_diff_header_resets_the_paths_so_its_lines_stay_out_of_the_file_before_it():
    """pablo-code-review render: a quoted diff header resets the paths, so its lines stay out of the file before it"""
    diff = (
        "diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,1 +1,1 @@\n+x = 1\n"
        'diff --git "a/\\303\\274.ts" "b/\\303\\274.ts"\n--- "a/\\303\\274.ts"\n+++ "b/\\303\\274.ts"\n@@ -1,1 +1,1 @@\n+y = 2'
    )
    got = excerpt_of("a.ts:1", diff)

    assert got == "+x = 1", f"got {got!r}"


def test_a_fragment_of_a_file_whose_header_git_quoted_is_read_through_the_quoted_path():
    """pablo-code-review render: a fragment of a file whose header git quoted is read through the quoted path"""
    diff = (
        'diff --git "a/docs/caf\\303\\251.md" "b/docs/caf\\303\\251.md"\n'
        '--- "a/docs/caf\\303\\251.md"\n+++ "b/docs/caf\\303\\251.md"\n@@ -1,1 +1,1 @@\n+x = 1'
    )
    got = excerpt_of("docs/café.md:1", diff)

    assert got == "+x = 1", f"got {got!r}"


def fence_marker_of(text):
    """The fence marker review_render.fence_marker picks for the lines of `text`."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return review_render.fence_marker(text.split("\n"))


def test_a_fragment_holding_a_bare_fence_gets_a_longer_marker():
    """pablo-code-review render: a fragment holding a bare fence gets a longer marker"""
    got = fence_marker_of("a\n```\nb")

    assert got == "````", f"got {got!r}"


def test_a_fragment_holding_four_backticks_gets_five():
    """pablo-code-review render: a fragment holding four backticks gets five"""
    got = fence_marker_of("a\n````\nb")

    assert got == "`````", f"got {got!r}"


def test_a_fragment_with_no_fence_keeps_three_backticks():
    """pablo-code-review render: a fragment with no fence keeps three backticks"""
    got = fence_marker_of("a\nb")

    assert got == "```", f"got {got!r}"


NON_UTF8 = r'''patch = open(work + "/diff.patch", "rb").read()
open(work + "/diff.patch", "wb").write(patch.replace(b"return receipt;", b"return receipt\xe9;"))'''


def test_a_byte_outside_utf8_in_a_fragment_leaves_a_report_the_next_round_can_read(run, rounds, tmp_path):
    """pablo-code-review render: a byte outside UTF-8 in a fragment leaves a report the next round can read"""
    result, report = variant(run, rounds.base, tmp_path, "non-utf8-fragment", NON_UTF8)
    text = report.read_text(encoding="utf-8") if report.is_file() else None

    assert result.code == 0, str(result)
    assert text is not None, f"{report} is not readable as UTF-8, {result}"
    assert "return receipt" in text, f"exit {result.code}, output {output(result)}, the fragment is gone"


def test_a_rendered_flowchart_that_fails_validation_exits_1_and_writes_no_file(run, rounds, tmp_path):
    """pablo-code-review render: a rendered flowchart that fails validation exits 1 and writes no file"""
    result, report = variant(run, rounds.base, tmp_path, "bad-block", 'items_doc["nodes"][0]["path"] = "src/a\\nb.ts"')

    assert result.code == 1, str(result)
    assert output(result).splitlines()[0].startswith("code-review: mermaid: line "), f"output {output(result)!r}"
    assert not report.exists(), f"{report} written, {result}"


def test_an_unreadable_items_json_is_an_environment_error_and_writes_no_file(run, rounds, tmp_path):
    """pablo-code-review render: an unreadable items.json is an environment error and writes no file"""
    result, report = variant(run, rounds.base, tmp_path, "no-items", "items_doc = None")

    assert result.code == 2, str(result)
    assert "code-review: cannot read " in output(result), f"output {output(result)!r}"
    assert not report.exists(), f"{report} written, {result}"


def test_rendering_the_same_round_again_overwrites_the_report(run, rounds, tmp_path):
    """pablo-code-review render: rendering the same round again overwrites the report"""
    again = tmp_path / "again"
    work = again / "w"
    shutil.copytree(rounds.work, work)
    result = code_review(run, "render", work, env=SEED)
    report = again / f"{ROUND}.md"
    written = sorted(path.name for path in again.iterdir() if path.suffix == ".md")

    assert result.code == 0, str(result)
    assert report.read_bytes() == GOLDEN.read_bytes(), f"the report differs from the golden, {written}"
    assert written == [f"{ROUND}.md"], f"the out dir holds {written}"


def test_a_fragment_of_a_file_with_no_usable_suffix_declares_text_and_one_with_a_plain_suffix_declares_it():
    """pablo-code-review render: a fragment of a file with no usable suffix declares text, one with a plain suffix declares it"""
    got = render_expr(
        '",".join(review_render.fence_info(path) for path in '
        '("Makefile", "src/a.", "src/a.waytoolongsuffix", "dir.d/LICENSE", "src/a.ts"))'
    )

    assert got == "text,text,text,text,ts", f"got {got!r}"


def test_a_bare_opening_fence_declares_text_and_its_closing_fence_stays():
    """pablo-code-review render: a bare opening fence declares text and its closing fence stays"""
    got = render_expr(r'repr(review_render.declare_fences("```\nx\n```"))')
    want = r"'```text\nx\n```'"

    assert got == want, f"got {got!r}, want {want!r}"


def test_an_opening_fence_that_has_a_language_is_kept():
    """pablo-code-review render: an opening fence that has a language is kept"""
    got = render_expr(r'repr(review_render.declare_fences("```kotlin\nx\n```"))')
    want = r"'```kotlin\nx\n```'"

    assert got == want, f"got {got!r}, want {want!r}"


def test_a_longer_fence_is_closed_only_by_a_fence_at_least_as_long():
    """pablo-code-review render: a longer fence is closed only by a fence at least as long, and a fence line inside it is content"""
    got = render_expr(r'repr(review_render.declare_fences("````\n```\nx\n````"))')
    want = r"'````text\n```\nx\n````'"

    assert got == want, f"got {got!r}, want {want!r}"


def test_a_round_with_no_web_url_has_no_link_in_the_report(run, rounds, tmp_path):
    """pablo-code-review render: a round with no web URL has no link in the report"""
    code = RANGE_TARGET + 'manifest.pop("web_base", None)'
    result, report = variant(run, rounds.base, tmp_path, "link-range-none-report", code)
    text = report.read_text(encoding="utf-8") if report.is_file() else ""

    assert result.code == 0, str(result)
    assert "](http" not in text, f"a link was written in {report}, exit {result.code}, output {output(result)}"
