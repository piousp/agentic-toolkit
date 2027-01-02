#!/usr/bin/env python3
"""Mechanical steps of a pull request review, one work directory per round.

Usage:
  code_review.py prepare <target> [--out-dir DIR] [--repo DIR]
  code_review.py parse --agent <agent> <report>
  code_review.py collect <work> [--report AGENT=PATH]
  code_review.py checks <work>
  code_review.py finalize|comments|render|findings <work>
  code_review.py severity <work> [--change-floor P] [--block-floor P] [--state-bytes N]
  code_review.py postit <work> --selection FILE
  code_review.py serve <work> [--timeout SECONDS]

Exit codes: 0 ok, 1 contract violated, 2 invocation or environment, 3 nothing to
review, 4 an agent did not review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

import report_parsers
import repo_cache
import review_model
import review_render
import review_server
import review_severity

PREFIX = "code-review: "
DEFAULT_AGENTS = ("code-reviewer", "code-qa", "tests-reviewer")
MANIFEST_KEYS = ("target", "slug", "round", "head_sha", "worktree_head", "diff", "files", "prior", "repo")
ITEMS_KEYS = ("agents", "verdict", "counts", "nodes", "items", "confirmations")
COMMENTS_KEYS = ("status", "comments")
CONFIRMS_SCHEMA = "pablo-code-review/confirms/v1"
CONFIRMS_KEYS = ("schema", "findings")
CONFIRM_FINDING_KEYS = ("round", "id", "severity", "location", "title")
CONFIRM_SEVERITIES = tuple(severity.name for severity in report_parsers.Severity)
CONFIRM_SCHEMA = "pablo-code-review/confirmations/v1"
CONFIRM_KEYS = ("schema", "rows")
CONFIRM_ROW_KEYS = ("round", "id", "status", "reason")
CONFIRM_STATUSES = ("resolved", "open")
CHECKS_SCHEMA = "pablo-code-review/checks/v1"
EVIDENCE_SCHEMA = "agentic-checks/evidence/v1"
EVIDENCE_KEYS = ("schema", "tool", "base", "files", "findings")
FILE_KEYS = ("path", "language", "adapter", "changedLines")
FINDING_KEYS = ("id", "rule", "class", "path", "line", "value", "threshold", "detail")
CHECK_CLASSES = ("A", "B", "C")
CLASS_SEVERITY = {"A": "HIGH", "B": "MEDIUM"}
FINDING_ID = re.compile(r"det\.F[1-9][0-9]*")
CHECK_IDS = ("coverage.patch", "duplication.changed", "mutation.diff")
CHECKS_CONFIG = "checks.config.json"
SEVERITY_PREFIX = "severity."
SEVERITY_RULES = ("style.cyclomatic", "style.nesting", "style.function-length", "style.cognitive")
DEFAULTS = {
    "coverage.min": 80,
    "complexity.cyclomatic": 20,
    "complexity.depth": 4,
    "complexity.length": 50,
    "duplication.max": 5,
    "mutation.high": 80,
    "mutation.low": 60,
    "mutation.break": None,
    "mutation.timeoutFactor": 1.5,
    "mutation.timeoutMs": 5000,
    "mutation.budgetMs": 60000,
    "mutation.overheadMs": 0,
}
NULLABLE_KEYS = ("mutation.break", "mutation.budgetMs")
NUMBER_KEYS = ("mutation.timeoutFactor",)
RANGE = re.compile(r"(?P<base>\S+?)(?P<dots>\.\.\.?)(?P<head>\S+)")
PULL_REQUEST = re.compile(r"https://(?P<host>[^/\s]+)/(?P<org>[^/\s]+)/(?P<repo>[^/\s]+)/pull/(?P<number>[1-9][0-9]*)")
SLUG_NOISE = re.compile(r"[^A-Za-z0-9._-]+")
THREADS_QUERY = (
    "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){"
    "reviewThreads(first:100){pageInfo{hasNextPage} nodes{isResolved isOutdated "
    "comments(first:100){nodes{databaseId}}}}}}}"
)
SELECTION_LABEL = "selection"
DEFAULT_OUT_DIR = ".code-review"
EPHEMERAL_ROOT = Path("/tmp/pi/session")
SCRIPT = Path(__file__).resolve()


DIFF_LINE = "diff: "


class Guard(Exception):
    """A violated guard: the message it prints and the exit code it earns."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def run_git(args: list[str], cwd: Path) -> str:
    """Return the stdout of one git command, byte-exact; a failure is exit 2."""
    try:
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise Guard(f"git {' '.join(args)} failed", 2) from error
    return done.stdout.decode("utf-8", "surrogateescape")


def run_gh(args: list[str], stdin: bytes | None = None) -> str:
    """Return the stdout of one gh command, `stdin` fed to it as bytes; a failure is exit 2 with the first line gh wrote to stderr."""
    try:
        done = subprocess.run(["gh", *args], input=stdin, capture_output=True)
    except OSError as error:
        raise Guard(f"gh {args[0]} failed: {error}", 2) from error
    if done.returncode != 0:
        lines = done.stderr.decode("utf-8", "replace").splitlines()
        raise Guard(lines[0] if lines else f"gh {args[0]} failed", 2)
    return done.stdout.decode("utf-8", "surrogateescape")


def resolve_repository(arg: str | None, cwd: Path) -> Path:
    """The repository a range is read from: the --repo directory, else the toplevel of the cwd."""
    directory = cwd if arg is None else Path(os.path.abspath(arg))
    refused = (
        f"the --repo directory is not a git repository: {arg}"
        if arg is not None
        else "no repository for a range target: pass --repo DIR or run prepare inside the repository"
    )
    try:
        return Path(run_git(["rev-parse", "--show-toplevel"], directory).strip())
    except Guard as error:
        raise Guard(refused, 2) from error


def range_head_sha(text: str, repo: Path) -> str:
    """Return the commit the range ends at; both of its ends must resolve."""
    refused = Guard(f"not a pull request URL or a resolvable git range: {text}", 2)
    target = RANGE.fullmatch(text)
    if not target:
        raise refused
    try:
        run_git(["rev-parse", "--verify", "--quiet", f"{target['base']}^{{commit}}"], repo)
        return run_git(["rev-parse", "--verify", "--quiet", f"{target['head']}^{{commit}}"], repo).strip()
    except Guard as error:
        raise refused from error


def write_atomic(path: Path, text: str) -> None:
    """Write UTF-8 text beside its destination, then replace it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(handle, "wb") as stream:
        stream.write(text.encode("utf-8", "surrogateescape"))
    os.replace(temp, path)


def write_json(path: Path, doc: dict[str, object]) -> None:
    write_atomic(path, json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def digest(text: str) -> str:
    """Return the sha256 of the text as it is written to disk."""
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def read_diff_files(diff: str) -> tuple[review_model.DiffFile, ...]:
    try:
        return review_model.diff_files(diff)
    except ValueError as error:
        raise Guard(str(error), 2) from error


def resolve_out_dir(arg: str | None, environ: dict[str, str], cwd: Path) -> Path:
    """The out-dir: the argument, else the pi session artifacts dir, else ./.code-review."""
    if arg:
        return Path(os.path.abspath(arg))
    if environ.get("PI_SESSION_FILE"):
        session = Path(environ["PI_SESSION_FILE"])
        return session.parent / f"{session.stem}.files"
    if environ.get("PI_SESSION_ID"):
        return EPHEMERAL_ROOT / environ["PI_SESSION_ID"]
    return cwd / DEFAULT_OUT_DIR


def recreate_work_dir(work: Path, slug: str) -> None:
    """Empty the round's work dir, unless a manifest in it belongs to another target."""
    manifest = work / "manifest.json"
    if manifest.exists():
        try:
            held = json.loads(manifest.read_text(encoding="utf-8"))
        except ValueError:
            held = None
        owner = held.get("slug") if isinstance(held, dict) else None
        if owner != slug:
            raise Guard(f"{work} holds the work of another target", 2)
    shutil.rmtree(work, ignore_errors=True)


def slugify(text: str) -> str:
    return SLUG_NOISE.sub("-", text).strip("-")


def round_path(report: Path) -> Path:
    """The machine half of a round: its item list and prior rows, beside the report it belongs to."""
    return report.with_suffix(".items.json")


def previous_round(out_dir: Path, slug: str) -> tuple[int, dict, dict] | None:
    """The highest-numbered report of the target, with its front matter and its machine half; work dirs never count."""
    pattern = re.compile(re.escape(slug) + r"-r([0-9]+)\.md")
    reports = []
    for path in out_dir.iterdir() if out_dir.is_dir() else ():
        found = pattern.fullmatch(path.name)
        if found and path.is_file():
            reports.append((int(found[1]), path))
    if not reports:
        return None
    number, path = max(reports)
    halves = round_path(path)
    if not halves.is_file():
        raise Guard(f"{path}: the round has no {halves.name} beside it", 2)
    try:
        front_matter = review_model.read_front_matter(read_text(path))
    except ValueError as error:
        raise Guard(f"{path}: {error}", 2) from error
    try:
        return number, front_matter, review_model.read_round(read_text(halves))
    except ValueError as error:
        raise Guard(f"{halves}: {error}", 2) from error


def print_no_change(number: int, front_matter: dict, round_doc: dict) -> None:
    print(f"No changes since round r{number} (head {front_matter['head_sha'][:7]}).\n")
    print(review_render.prior_table(review_model.status_rows(round_doc)))


def continuable_work(out_dir: Path, slug: str, head_sha: str, number: int) -> Path | None:
    """The work dir of round `number` when that round reached finalize for this target at this head."""
    work = out_dir / f"{slug}-r{number}.work"
    try:
        held = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(held, dict) or held.get("slug") != slug or held.get("head_sha") != head_sha:
        return None
    return work if (work / "items.json").is_file() else None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Mechanical steps of a pull request review.")
    commands = parser.add_subparsers(dest="command", required=True)

    prepare = commands.add_parser("prepare", help="write the work dir for a target")
    prepare.add_argument("target")
    prepare.add_argument("--out-dir")
    prepare.add_argument("--repo")
    prepare.add_argument("--confirm", help="the confirms file of a delta round: the findings it must answer")

    parse = commands.add_parser("parse", help="parse one agent report")
    parse.add_argument("--agent", choices=tuple(report_parsers.PARSERS), required=True)
    parse.add_argument("report")

    collected = commands.add_parser("collect", help="merge the agent reports into records.json")
    collected.add_argument("work")
    collected.add_argument(
        "--report",
        action="append",
        metavar="AGENT=PATH",
        help="a report read from PATH instead of the work dir: repeat it, one per demanded agent",
    )
    for name in ("finalize", "comments", "findings"):
        commands.add_parser(name).add_argument("work")
    deterministic = commands.add_parser("checks", help="record the deterministic checks of the round")
    deterministic.add_argument("work")
    deterministic.add_argument(
        "--evidence",
        action="append",
        default=[],
        metavar="FILE",
        help="an agentic-checks/evidence/v1 document of one check: repeat it, one per check",
    )
    rating = commands.add_parser("severity", help="write the request the decision model rates")
    rating.add_argument("work")
    rating.add_argument("--change-floor")
    rating.add_argument("--block-floor")
    rating.add_argument("--state-bytes")
    publish = commands.add_parser("render", help="write the published report")
    publish.add_argument("work")
    publish.add_argument(
        "--show", help="comma-separated severities to show; without it the report shows the first tier the round holds"
    )
    publish.add_argument(
        "--add", help="comma-separated severities to add to the report already delivered; writes the added part apart"
    )
    post = commands.add_parser("postit", help="print the comment plan a selection file asks for")
    post.add_argument("work")
    post.add_argument("--selection", required=True)
    host = commands.add_parser("serve", help="serve the page of a pull request round and post the selection it sends")
    host.add_argument("work")
    host.add_argument("--timeout", default="3600")
    return parser


def wanted_tiers(text: str | None) -> set[str] | None:
    """The severities `--show` names, lower case accepted, or None when the flag is absent."""
    if text is None:
        return None
    names = {name.strip().upper() for name in text.split(",") if name.strip()}
    unknown = sorted(names - set(review_render.TIERS))
    if not names or unknown:
        raise Guard(f"--show takes severities from {', '.join(review_render.TIERS)}: {' '.join(unknown) or 'nothing'}", 2)
    return names


@dataclass(frozen=True)
class Source:
    """What a target names: its manifest entry, slug, head, diff and context."""

    target: dict[str, object]
    slug: str
    head_sha: str
    diff: str
    context: dict[str, object]


def web_base_of(source: Source, repo_path: Path) -> str | None:
    """The web URL of the reviewed repository: from the pull request URL, else from the `origin` remote; None when neither names one."""
    from_target = review_render.manifest_web_base({"target": source.target})
    if from_target is not None or source.target["kind"] == "pr":
        return from_target
    try:
        return review_render.web_base_from_remote(run_git(["remote", "get-url", "origin"], repo_path))
    except Guard:
        return None


def range_source(text: str, repo_path: Path) -> Source:
    head_sha = range_head_sha(text, repo_path)
    repo = Path(run_git(["rev-parse", "--show-toplevel"], repo_path).strip()).name
    return Source(
        {"kind": "range", "text": text, "repo": repo},
        slugify(f"{repo}-{text}"),
        head_sha,
        run_git(["-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", text], repo_path),
        {"commits": run_git(["log", "--reverse", "--format=%s", text], repo_path).splitlines()},
    )


def clone_url(found: re.Match[str]) -> str:
    """The remote of the reviewed repository, as the forge names it."""
    return run_gh(["api", "--hostname", found["host"], f"repos/{found['org']}/{found['repo']}", "--jq", ".clone_url"]).strip()


def pull_request_source(url: str, found: re.Match[str]) -> Source:
    target = {"kind": "pr", "text": url, **found.groupdict()}
    target["number"] = int(found["number"])
    try:
        view = json.loads(run_gh(["pr", "view", url, "--json", "headRefOid,title,body"]))
        head_sha, context = view["headRefOid"], {"title": view["title"], "body": view["body"] or ""}
    except (ValueError, KeyError, TypeError) as error:
        raise Guard(f"gh pr view returned an unreadable answer for {url}", 2) from error
    slug = slugify(f"{found['org']}-{found['repo']}-pr{found['number']}")
    return Source(target, slug, head_sha, run_gh(["pr", "diff", url, "--color", "never"]), context)


def clone_pull_request(found: re.Match[str], head_sha: str) -> tuple[Path, str]:
    """The temporary clone of the pull request, left at `head_sha`, and the head it stands on."""
    remote = clone_url(found)
    try:
        clone = repo_cache.ensure_head(
            remote,
            repo_cache.repo_dir(found["host"], found["org"], found["repo"], repo_cache.cache_root()),
            f"refs/pull/{found['number']}/head",
            head_sha,
        )
    except repo_cache.RepoError as error:
        raise Guard(str(error), 2) from error
    return clone, run_git(["rev-parse", "HEAD"], clone).strip()


def worktree_head(cwd: Path) -> str | None:
    try:
        return run_git(["rev-parse", "HEAD"], cwd).strip()
    except Guard:
        return None


def heads_line(head_sha: str, checkout: str | None) -> str:
    """The line naming the tree a dispatch reads when it does not stand at the reviewed head; empty otherwise."""
    return f"reviewed head {head_sha[:7]}, tree {checkout[:7]}\n" if checkout and checkout != head_sha else ""


def validate_line(agent: str) -> str:
    """The command that parses the report an agent wrote; the agent appends its report path."""
    return f"validate: python3 {SCRIPT} parse --agent {agent}"


def report_dispatch(agent: str, work: Path, tree: Path, heads: str) -> str:
    """The task of one reporting agent: the diff it reviews, the tree it reads and its validate line."""
    return f"{DIFF_LINE}{work / 'diff.patch'}\nrepo: {tree}\n{heads}{validate_line(agent)}\n"


def prepare(args: argparse.Namespace) -> int:
    cwd = Path(os.path.abspath(os.getcwd()))
    found = PULL_REQUEST.fullmatch(args.target)
    if found and args.repo is not None:
        raise Guard("--repo is for a range target; a pull request is reviewed from its own temporary clone", 2)
    confirm = confirm_text(Path(os.path.abspath(args.confirm))) if args.confirm else None
    repo = cwd if found else resolve_repository(args.repo, cwd)
    source = pull_request_source(args.target, found) if found else range_source(args.target, repo)
    head_sha, diff, slug = source.head_sha, source.diff, source.slug
    if not diff:
        print("No changes to review.")
        return 3
    out_dir = resolve_out_dir(args.out_dir, os.environ, cwd)
    previous = previous_round(out_dir, slug)
    unchanged = previous is not None and previous[1]["head_sha"] == head_sha
    round_number = previous[0] if unchanged else (previous[0] + 1 if previous else 1)
    resumed = continuable_work(out_dir, slug, head_sha, round_number)
    if resumed is not None:
        print(f"{PREFIX}continue r{round_number}; work: {resumed}")
        return 0
    if unchanged:
        print_no_change(*previous)
        return 3
    if found:
        tree, checkout = clone_pull_request(found, head_sha)
    else:
        tree, checkout = repo, worktree_head(repo)
    work = out_dir / f"{slug}-r{round_number}.work"
    if args.out_dir is None:
        print(f"{PREFIX}default out-dir {out_dir}", file=sys.stderr)
    if out_dir == cwd / DEFAULT_OUT_DIR and not out_dir.exists():
        write_atomic(out_dir / ".gitignore", "*\n")
    if work.exists():
        recreate_work_dir(work, slug)
    write_atomic(work / "diff.patch", diff)
    if confirm is not None:
        write_atomic(work / "confirms.json", confirm[0])
    heads = heads_line(head_sha, checkout)
    agents = DEFAULT_AGENTS if round_number == 1 else ("code-reviewer",)
    for agent in agents:
        write_atomic(work / "dispatch" / f"{agent}.txt", report_dispatch(agent, work, tree, heads))
    files = read_diff_files(diff)
    if checkout and checkout != head_sha:
        print(f"{PREFIX}warning: working tree is at {checkout[:7]}, not the reviewed head {head_sha[:7]}", file=sys.stderr)
    write_json(
        work / "manifest.json",
        {
            "schema": "pablo-code-review/manifest/v1",
            "target": source.target,
            "slug": slug,
            "round": round_number,
            "agents": list(agents),
            "head_sha": head_sha,
            "web_base": web_base_of(source, repo),
            "worktree_head": checkout,
            "diff": "diff.patch",
            "sealed": digest(diff),
            "files": [asdict(changed) for changed in files],
            "context": source.context,
            "prior": review_model.prior_set(previous[2]) if previous else [],
            "repo": os.path.realpath(tree),
        },
    )
    print(f"{PREFIX}prepared r{round_number}; work: {work}")
    return 0


def parse(args: argparse.Namespace) -> int:
    if args.agent not in report_parsers.PARSERS:
        raise Guard(f"parse --agent {args.agent} is not implemented", 2)
    text = read_text(Path(args.report))
    try:
        parsed = report_parsers.parse_report(args.agent, text)
    except report_parsers.ReportError as error:
        raise Guard(f"{args.report}:{error.line}: {error.message}", 1) from error
    print(json.dumps({"schema": report_parsers.SCHEMA, **asdict(parsed)}, indent=2, sort_keys=True, ensure_ascii=False))
    if parsed.status != "reviewed":
        print(f"{PREFIX}{args.agent} did not review: {parsed.detail}", file=sys.stderr)
        return 4
    return 0


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Guard(f"cannot read {path}: {error}", 2) from error


def read_patch(path: Path) -> str:
    """Read the diff as prepare wrote it: a byte outside UTF-8 survives as a surrogate."""
    try:
        return path.read_bytes().decode("utf-8", "surrogateescape")
    except OSError as error:
        raise Guard(f"cannot read {path}: {error}", 2) from error


def read_json(path: Path) -> object:
    try:
        return json.loads(read_text(path))
    except ValueError as error:
        raise Guard(f"cannot read {path}: {error}", 2) from error


def read_object(path: Path, keys: tuple[str, ...]) -> dict[str, object]:
    """A JSON file that must be an object holding every key the commands read from it."""
    doc = read_json(path)
    if not isinstance(doc, dict):
        raise Guard(f"{path}: must be a JSON object", 2)
    absent = [key for key in keys if key not in doc]
    if absent:
        raise Guard(f'{path}: missing key "{absent[0]}"', 2)
    return doc


def read_manifest(work: Path) -> dict[str, object]:
    manifest = read_object(work / "manifest.json", MANIFEST_KEYS)
    if not isinstance(manifest["diff"], str):
        raise Guard(f"cannot read {work / 'manifest.json'}: it names no diff", 2)
    return manifest


def checked_tree(work: Path, manifest: dict[str, object]) -> Path:
    """The reviewed tree the manifest names under `repo`: an absolute path to an existing directory."""
    named = manifest["repo"]
    if not isinstance(named, str) or not os.path.isabs(named) or not os.path.isdir(named):
        raise Guard(f"{work / 'manifest.json'}: repo: must be an absolute path to a directory: {named}", 2)
    return Path(named)


def confirm_problems(doc: object, label: str) -> list[str]:
    """The violations of a confirms file: its schema and one well-formed row per finding it names."""
    if not isinstance(doc, dict):
        return [f"{label}: must be a JSON object"]
    problems = [f'{label}: missing key "{key}"' for key in sorted(set(CONFIRMS_KEYS) - set(doc))]
    problems += [f'{label}: unknown key "{key}"' for key in sorted(set(doc) - set(CONFIRMS_KEYS))]
    if problems:
        return problems
    if doc["schema"] != CONFIRMS_SCHEMA:
        problems.append(f'{label}: schema: must be "{CONFIRMS_SCHEMA}"')
    findings = doc["findings"]
    if not isinstance(findings, list):
        return problems + [f"{label}: findings: must be a list"]
    seen: set[str] = set()
    for index, row in enumerate(findings):
        where = f"{label}: findings[{index}]"
        if not isinstance(row, dict):
            problems.append(f"{where}: must be an object")
            continue
        absent = [f'{where}: missing key "{key}"' for key in sorted(set(CONFIRM_FINDING_KEYS) - set(row))]
        extra = [f'{where}: unknown key "{key}"' for key in sorted(set(row) - set(CONFIRM_FINDING_KEYS))]
        if absent or extra:
            problems += absent + extra
            continue
        round_number, identifier = row["round"], row["id"]
        if not isinstance(round_number, int) or isinstance(round_number, bool) or round_number < 1:
            problems.append(f"{where}.round: must be a positive integer")
        if not isinstance(identifier, str) or not identifier:
            problems.append(f"{where}.id: must be a non-empty string")
        if row["severity"] not in CONFIRM_SEVERITIES:
            problems.append(f"{where}.severity: must be one of {', '.join(CONFIRM_SEVERITIES)}")
        for key in ("location", "title"):
            if not isinstance(row[key], str) or not row[key].strip():
                problems.append(f"{where}.{key}: must be a non-empty string")
        identity = f"r{round_number}:{identifier}"
        if identity in seen:
            problems.append(f"{label}: findings: duplicate id {identity}")
        seen.add(identity)
    return sorted(problems)


def confirmation_rows(asked: list[dict], doc: object, label: str) -> list[dict]:
    """The confirmation rows of a round: one per finding the confirms file asked about, in its order."""
    if not isinstance(doc, dict):
        raise refuse([f"{label}: must be a JSON object"], 1)
    problems = [f'{label}: missing key "{key}"' for key in sorted(set(CONFIRM_KEYS) - set(doc))]
    problems += [f'{label}: unknown key "{key}"' for key in sorted(set(doc) - set(CONFIRM_KEYS))]
    if problems:
        raise refuse(problems, 1)
    if doc["schema"] != CONFIRM_SCHEMA:
        problems.append(f'{label}: schema: must be "{CONFIRM_SCHEMA}"')
    rows = doc["rows"]
    if not isinstance(rows, list):
        raise refuse(problems + [f"{label}: rows: must be a list"], 1)
    answers: dict[str, dict] = {}
    for index, row in enumerate(rows):
        where = f"{label}: rows[{index}]"
        if not isinstance(row, dict):
            problems.append(f"{where}: must be an object")
            continue
        absent = [f'{where}: missing key "{key}"' for key in sorted(set(CONFIRM_ROW_KEYS) - set(row))]
        extra = [f'{where}: unknown key "{key}"' for key in sorted(set(row) - set(CONFIRM_ROW_KEYS))]
        if absent or extra:
            problems += absent + extra
            continue
        round_number, identifier = row["round"], row["id"]
        if not isinstance(round_number, int) or isinstance(round_number, bool) or round_number < 1:
            problems.append(f"{where}.round: must be a positive integer")
            continue
        if not isinstance(identifier, str) or not identifier:
            problems.append(f"{where}.id: must be a non-empty string")
            continue
        identity = f"r{round_number}:{identifier}"
        if identity in answers:
            problems.append(f"{label}: rows: duplicate id {identity}")
            continue
        if row["status"] not in CONFIRM_STATUSES:
            problems.append(f"{where}.status: must be resolved or open")
        reason = row["reason"]
        if reason is not None and (not isinstance(reason, str) or not reason.strip() or "\n" in reason):
            problems.append(f"{where}.reason: must be null or a single non-empty line")
        answers[identity] = row
    asked_ids = [f"r{row['round']}:{row['id']}" for row in asked]
    problems += [f"{label}: rows: missing id {identity}" for identity in asked_ids if identity not in answers]
    problems += [f"{label}: rows: unknown id {identity}" for identity in answers if identity not in asked_ids]
    if problems:
        raise refuse(sorted(problems), 1)
    return [
        {
            "round": row["round"],
            "id": row["id"],
            "severity": row["severity"],
            "location": row["location"],
            "title": row["title"],
            "status": answers[f"r{row['round']}:{row['id']}"]["status"],
            "reason": answers[f"r{row['round']}:{row['id']}"]["reason"],
        }
        for row in asked
    ]


def confirmations(work: Path) -> list[dict]:
    """The confirmation rows of a round: the findings its confirms file asked about, answered by confirm.json."""
    confirms = work / "confirms.json"
    if not confirms.exists():
        return []
    asked = confirm_text(confirms)[1]
    answer = work / "confirm.json"
    if not answer.exists():
        raise refuse([f"{answer}: confirm.json is required for the findings the round was asked to confirm"], 1)
    try:
        doc = json.loads(read_text(answer))
    except ValueError as error:
        raise Guard(f"cannot read {answer}: {error}", 2) from error
    return confirmation_rows(asked, doc, str(answer))


def confirm_text(path: Path) -> tuple[str, list[dict]]:
    """The validated text of a confirms file and the findings the round must answer."""
    text = read_text(path)
    try:
        doc = json.loads(text)
    except ValueError as error:
        raise Guard(f"cannot read {path}: {error}", 2) from error
    problems = confirm_problems(doc, str(path))
    if problems:
        raise refuse(problems, 2)
    return text, doc["findings"]


def manifest_diff(work: Path, manifest: dict[str, object]) -> Path:
    """The diff the manifest names; it must be a relative path that stays inside the work dir."""
    named = Path(str(manifest["diff"]))
    if named.is_absolute() or ".." in named.parts:
        raise Guard(f"{work / 'manifest.json'}: diff must be a path inside the work dir: {named}", 1)
    return work / named


def refuse(messages: list[str], code: int) -> Guard:
    """One guard whose message prints as several `pr-review:` lines."""
    return Guard(f"\n{PREFIX}".join(messages), code)


G3_FILE = re.compile(r"^\+\+\+ b/(?P<path>.+)$")
G3_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")


def changed_lines(patch: str) -> dict[str, list[tuple[int, int]]]:
    """The added-line ranges of every file in a patch: what G3 accepts as a changed line."""
    ranges: dict[str, list[tuple[int, int]]] = {}
    path = None
    for line in patch.splitlines():
        named = G3_FILE.fullmatch(line)
        if named:
            path = named["path"].strip()
            ranges.setdefault(path, [])
            continue
        hunk = G3_HUNK.match(line)
        if hunk and path is not None:
            start = int(hunk["start"])
            count = int(hunk["count"]) if hunk["count"] is not None else 1
            if count:
                ranges[path].append((start, start + count - 1))
    return ranges


def on_changed_lines(ranges: dict[str, list[tuple[int, int]]], path: str, start: int, end: int | None) -> bool:
    """True when start..end (end defaults to start) sits entirely inside one right-side range of the file."""
    last = start if end is None else end
    return any(first <= start and last <= final for first, final in ranges.get(path, []))


def off_diff_ids(payload: dict, patch: str) -> list[str]:
    """The ids of the inline comments of a payload whose lines are not on a changed line of the diff, in payload order."""
    ranges = changed_lines(patch)
    return [
        comment["id"]
        for comment in payload["comments"]
        if comment["start"] is not None
        and not on_changed_lines(ranges, comment["path"], comment["start"], comment["end"])
    ]


def off_diff_problems(label: str, doc: dict, patch: str) -> list[str]:
    """One line per inline comment of a valid selection that GitHub would refuse the whole review for."""
    ranges = changed_lines(patch)
    return [
        f"{label}: comments[{index}].start: {comment['id']} is not on a changed line of {comment['path']}"
        for index, comment in enumerate(doc["comments"])
        if comment["start"] is not None
        and not on_changed_lines(ranges, comment["path"], comment["start"], comment["end"])
    ]


def outside_the_diff(work: Path, patch: str, review: report_parsers.Parsed, report: Path | None = None) -> list[str]:
    """One warning per code-reviewer finding whose cited line sits outside every hunk of its file."""
    label = work / "code-reviewer.md" if report is None else report
    ranges = changed_lines(patch)
    warnings = []
    for record in review.records:
        for location in record.locations:
            if location.path not in ranges or location.start is None:
                continue
            if not any(start <= location.start <= end for start, end in ranges[location.path]):
                warnings.append(
                    f"{PREFIX}{label}: {record.key} cites {location.path}:{location.start}, "
                    "outside every hunk of the diff (G3)"
                )
    return warnings


def demanded_agents(manifest: dict[str, object]) -> tuple[str, ...]:
    """The agents a round dispatched, in the order it names them; a manifest naming none dispatched the three reviewers."""
    named = manifest.get("agents")
    return tuple(named) if isinstance(named, list) and named else DEFAULT_AGENTS


ReportChoice = tuple[str, Path]


def report_source(work: Path, choices: Mapping[str, Path], agent: str) -> Path:
    """The report of one agent: the path its --report flag names, else the one inside the work dir."""
    return choices.get(agent, work / f"{agent}.md")


def report_choices(values: list[str], demanded: tuple[str, ...]) -> tuple[tuple[ReportChoice, ...], list[str]]:
    """The `--report AGENT=PATH` pairs a round accepts and one violation per value it refuses."""
    accepted: list[ReportChoice] = []
    problems: list[str] = []
    given: set[str] = set()
    for value in values:
        agent, equals, path = value.partition("=")
        if not equals:
            problems.append(f"--report {value}: must be AGENT=PATH")
        elif agent not in report_parsers.PARSERS:
            problems.append(f"--report {value}: no agent {agent}")
        elif agent not in demanded:
            problems.append(f"--report {value}: the round demands {', '.join(demanded)}, not {agent}")
        elif agent in given:
            problems.append(f"--report {value}: {agent} is given twice")
        else:
            given.add(agent)
            accepted.append((agent, Path(path)))
    return tuple(accepted), problems


def collect(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
    diff = manifest_diff(work, manifest)
    demanded = demanded_agents(manifest)
    choices, problems = report_choices(args.report or [], demanded)
    if problems:
        raise refuse(problems, 2)
    chosen = dict(choices)
    sources = {agent: report_source(work, chosen, agent) for agent in demanded}
    reports = {agent: read_text(sources[agent]) for agent in demanded}
    expected = {agent: (DIFF_LINE, f"handed-in: {diff}") for agent in demanded}
    parsed, problems = {}, []
    for agent, text in reports.items():
        try:
            parsed[agent] = report_parsers.parse_report(agent, text)
        except report_parsers.ReportError as error:
            problems.append(f"{sources[agent]}:{error.line}: {error.message}")
    if problems:
        raise refuse(problems, 1)
    declined = [f"{agent} did not review: {parsed[agent].detail}" for agent in demanded if parsed[agent].status != "reviewed"]
    if declined:
        raise refuse(declined, 4)
    problems = []
    for agent, text in reports.items():
        try:
            report_parsers.parse_report(agent, text, expected[agent])
        except report_parsers.ReportError as error:
            problems.append(f"{sources[agent]}:{error.line}: {error.message}")
    if problems:
        raise refuse(problems, 1)
    patch = read_patch(diff)
    files = read_diff_files(patch)
    for warning in outside_the_diff(work, patch, parsed["code-reviewer"], sources["code-reviewer"]):
        print(warning, file=sys.stderr)
    agents = {agent: {"status": one.status, "verdict": one.verdict} for agent, one in parsed.items()}
    normalized = review_model.ordered(
        review_model.normalize(tuple(r for agent in demanded for r in parsed[agent].records), files)
    )
    records = [asdict(record) for record in normalized]
    groups = review_model.candidate_groups(normalized)
    residual = {agent: parsed[agent].residual_risk for agent in demanded if parsed[agent].residual_risk}
    write_json(
        work / "records.json",
        {"schema": "pablo-code-review/records/v1", "agents": agents, "records": records, "residual_risk": residual},
    )
    write_json(work / "groups.json", {"schema": "pablo-code-review/groups/v1", "groups": [asdict(group) for group in groups]})
    print(f"{PREFIX}collect ok; records: {len(records)}; groups: {len(groups)}")
    return 0


def is_number(value: object) -> bool:
    """Whether `value` is a JSON number: an integer or a float, never a boolean."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_whole(value: object) -> bool:
    """Whether `value` is a JSON integer: an integer, never a boolean."""
    return isinstance(value, int) and not isinstance(value, bool)


def config_value_problem(key: str, value: object) -> str | None:
    """The fault of one threshold value, or None when the published type admits it."""
    number = is_number(value)
    whole = is_whole(value)
    if key in NULLABLE_KEYS:
        return None if value is None or whole else "must be an integer or null"
    if key in NUMBER_KEYS:
        return None if number else "must be a number"
    return None if whole else "must be an integer"


def severity_problems(key: str, value: object, label: str) -> list[str]:
    """The violations of one `severity.<rule>` entry of a config, or none."""
    if key[len(SEVERITY_PREFIX):] not in SEVERITY_RULES:
        return [f"{label}: {key}: is not a finding rule name"]
    if value not in report_parsers.SCALE:
        return [f"{label}: {key}: must be one of {', '.join(report_parsers.SCALE)}"]
    return []


def config_problems(doc: object, label: str) -> list[str]:
    """The violations of a checks.config.json: its closed key set, its value types and its severity family."""
    if not isinstance(doc, dict):
        return [f"{label}: must be a JSON object"]
    problems = []
    for key, value in doc.items():
        if key.startswith(SEVERITY_PREFIX):
            problems += severity_problems(key, value, label)
        elif key in DEFAULTS:
            fault = config_value_problem(key, value)
            if fault is not None:
                problems.append(f"{label}: {key}: {fault}")
        else:
            problems.append(f'{label}: unknown key "{key}"')
    return sorted(problems)


def read_config(tree: Path) -> dict[str, object]:
    """The thresholds of a reviewed tree: its checks.config.json over DEFAULTS, or DEFAULTS when it holds none."""
    path = tree / CHECKS_CONFIG
    if not path.is_file():
        return dict(DEFAULTS)
    doc = read_json(path)
    problems = config_problems(doc, str(path))
    if problems:
        raise refuse(problems, 2)
    return {**DEFAULTS, **doc}


def skipped_check(identifier: str) -> dict[str, object]:
    """The entry of a declared check no evidence document carried."""
    return {"id": identifier, "status": "skipped", "metrics": {}, "evidenceSha256": None}


@dataclass(frozen=True)
class Evidence:
    """One evidence document of the round: the file it was read from, its document and its bytes digest."""

    label: str
    doc: dict
    sha256: str


def read_evidence(paths: list[str]) -> tuple[tuple[Evidence, ...], list[str]]:
    """The `agentic-checks/evidence/v1` documents the flags name and one violation per document it refuses."""
    documents: list[Evidence] = []
    problems: list[str] = []
    taken: set[str] = set()
    for path in paths:
        file = Path(path)
        try:
            raw = file.read_bytes()
        except OSError as error:
            raise Guard(f"cannot read {file}: {error}", 2) from error
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            problems.append(f"{file}: not an agentic-checks/evidence/v1 document: {error}")
            continue
        found = evidence_problems(doc, str(file), taken)
        if found:
            problems += found
            continue
        taken.update(finding["id"] for finding in doc["findings"])
        documents.append(Evidence(str(file), doc, hashlib.sha256(raw).hexdigest()))
    return tuple(documents), problems


def closed_key_problems(row: Mapping[str, object], keys: tuple[str, ...], label: str) -> list[str]:
    """One line per key the closed set `keys` refuses in `row`: the ones it lacks and the ones outside it."""
    problems = [f'{label}: missing key "{key}"' for key in keys if key not in row]
    problems += [f'{label}: unknown key "{key}"' for key in row if key not in keys]
    return problems


def file_row_problems(row: object, label: str) -> list[str]:
    """The violations of one `files` row of an evidence document: its closed four keys."""
    if not isinstance(row, dict):
        return [f"{label}: must be a JSON object"]
    return closed_key_problems(row, FILE_KEYS, label)


def finding_problems(finding: object, label: str, seen: set[str]) -> list[str]:
    """The violations of one finding of an evidence document: its closed eight keys, its scalar types and its id."""
    if not isinstance(finding, dict):
        return [f"{label}: must be a JSON object"]
    problems = closed_key_problems(finding, FINDING_KEYS, label)
    for key in ("id", "rule", "path", "detail"):
        if key in finding and not isinstance(finding[key], str):
            problems.append(f"{label}: {key}: must be a string")
    identifier = finding.get("id")
    if isinstance(identifier, str):
        if not FINDING_ID.fullmatch(identifier):
            problems.append(f'{label}: id "{identifier}" must be det.F<n>')
        elif identifier in seen:
            problems.append(f"{label}: duplicate id {identifier}")
        else:
            seen.add(identifier)
    if "class" in finding and finding["class"] not in CHECK_CLASSES:
        problems.append(f"{label}: class: must be one of {', '.join(CHECK_CLASSES)}")
    if "line" in finding and not is_whole(finding["line"]):
        problems.append(f"{label}: line: must be an integer")
    for key in ("value", "threshold"):
        if key in finding and finding[key] is not None and not is_number(finding[key]):
            problems.append(f"{label}: {key}: must be a number or null")
    return problems


def evidence_problems(doc: object, label: str, taken: set[str]) -> list[str]:
    """The violations of an agentic-checks/evidence/v1 document: its closed keys, its schema, its rows and findings."""
    if not isinstance(doc, dict):
        return [f"{label}: must be a JSON object"]
    problems = closed_key_problems(doc, EVIDENCE_KEYS, label)
    if "schema" in doc and doc["schema"] != EVIDENCE_SCHEMA:
        problems.append(f"{label}: schema: must be {EVIDENCE_SCHEMA}")
    for key in ("tool", "base"):
        if key in doc and not isinstance(doc[key], str):
            problems.append(f"{label}: {key}: must be a string")
    seen = set(taken)
    for name in ("files", "findings"):
        if name not in doc:
            continue
        if not isinstance(doc[name], list):
            problems.append(f"{label}: {name}: must be a list")
            continue
        for index, row in enumerate(doc[name]):
            where = f"{label}: {name}[{index}]"
            problems += file_row_problems(row, where) if name == "files" else finding_problems(row, where, seen)
    return sorted(problems)


def evidence_entry(document: Evidence) -> dict[str, object]:
    """The check entry one evidence document records: its tool, its status, its metrics and its bytes digest."""
    findings = document.doc["findings"]
    return {
        "id": document.doc["tool"],
        "status": "failed" if any(finding["class"] == "A" for finding in findings) else "ok",
        "metrics": {"files": len(document.doc["files"]), "findings": len(findings)},
        "evidenceSha256": document.sha256,
    }


def with_check(entries: list[dict[str, object]], entry: dict[str, object]) -> list[dict[str, object]]:
    """The check entries with `entry` in the slot of its id, appended when the id is undeclared."""
    if not any(existing["id"] == entry["id"] for existing in entries):
        return [*entries, entry]
    return [entry if existing["id"] == entry["id"] else existing for existing in entries]


def document_order(tools: tuple[str, ...]) -> tuple[int, ...]:
    """The evidence documents in check order: the declared ids in CHECK_IDS order, each in flag order, then the undeclared ones in flag order."""
    declared = [index for identifier in CHECK_IDS for index, tool in enumerate(tools) if tool == identifier]
    return tuple(declared + [index for index, tool in enumerate(tools) if tool not in CHECK_IDS])


def numbered_documents(documents: tuple[Evidence, ...]) -> tuple[Evidence, ...]:
    """The evidence documents in check order, their findings numbered round-globally as det.F1..det.Fn in document then finding order."""
    order = document_order(tuple(document.doc["tool"] for document in documents))
    numbered: list[Evidence] = []
    taken = 0
    for index in order:
        document = documents[index]
        findings = []
        for finding in document.doc["findings"]:
            taken += 1
            findings.append({**finding, "id": f"det.F{taken}"})
        numbered.append(Evidence(document.label, {**document.doc, "findings": findings}, document.sha256))
    return tuple(numbered)


def finding_rows(documents: tuple[Evidence, ...]) -> list[dict[str, object]]:
    """One checks.json finding row per finding of every evidence document, in document then finding order."""
    return [
        {"check": document.doc["tool"], **finding}
        for document in documents
        for finding in document.doc["findings"]
    ]


def det_record(finding: dict[str, object], config: dict[str, object]) -> report_parsers.Record | None:
    """The det record one evidence finding builds: none for a class C finding, `severity.<rule>` else the class default."""
    default = CLASS_SEVERITY.get(finding["class"])
    if default is None:
        return None
    severity = config.get(f"{SEVERITY_PREFIX}{finding['rule']}", default)
    return report_parsers.Record(
        key=finding["id"],
        source="det",
        ref=finding["id"].removeprefix("det."),
        agent_severity=severity,
        severity=severity,
        title=f'{finding["rule"]}: {finding["detail"]}',
        locations=(report_parsers.Location(finding["path"], finding["line"], finding["line"]),),
        fields=(
            ("Rule", finding["rule"]),
            ("Class", finding["class"]),
            ("Value", json.dumps(finding["value"])),
            ("Threshold", json.dumps(finding["threshold"])),
            ("Detail", finding["detail"]),
        ),
        demoted_from=None,
    )


def det_records(document: dict[str, object], config: dict[str, object]) -> tuple[report_parsers.Record, ...]:
    """The det records one evidence document produces: every class A or B finding, its severity the configured rule or the class default."""
    built = (det_record(finding, config) for finding in document["findings"])
    return tuple(record for record in built if record is not None)


def checks_document(documents: tuple[Evidence, ...]) -> dict[str, object]:
    """The checks.json document of the round: the declared check ids, the evidence entries and every finding row."""
    entries = [skipped_check(identifier) for identifier in CHECK_IDS]
    for document in documents:
        entries = with_check(entries, evidence_entry(document))
    return {"schema": CHECKS_SCHEMA, "checks": entries, "findings": finding_rows(documents)}


def checks(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
    config = read_config(checked_tree(work, manifest))
    documents, problems = read_evidence(args.evidence)
    if problems:
        raise refuse(problems, 1)
    documents = numbered_documents(documents)
    sealed = checks_document(documents)
    collected = read_object(work / "records.json", ("records",))
    fresh = tuple(record for document in documents for record in det_records(document.doc, config))
    kept = (review_model.record_of(row) for row in collected["records"] if not row["key"].startswith("det."))
    merged = review_model.ordered(tuple(kept) + fresh)
    groups = review_model.candidate_groups(merged)
    collected["records"] = [asdict(row) for row in merged]
    write_json(work / "checks.json", sealed)
    write_json(work / "records.json", collected)
    write_json(work / "groups.json", {"schema": "pablo-code-review/groups/v1", "groups": [asdict(group) for group in groups]})
    print(
        f"{PREFIX}checks ok; checks: {len(sealed['checks'])}; "
        f"findings: {len(sealed['findings'])}; records: {len(fresh)}"
    )
    return 0


def floor_of(text: str | None, default: float) -> float:
    """A floor given on the command line; text that is no number reads as NaN, which the floors check refuses."""
    if text is None:
        return default
    try:
        return float(text)
    except ValueError:
        return math.nan


def state_bytes_of(text: str | None) -> int:
    if text is None:
        return review_severity.STATE_BYTES
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise Guard("--state-bytes needs a positive integer", 2)
    return int(text)


def severity(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    floors = review_severity.Floors(
        floor_of(args.change_floor, review_severity.CHANGE_FLOOR), floor_of(args.block_floor, review_severity.BLOCK_FLOOR)
    )
    problems = review_severity.floors_problems(floors)
    if problems:
        raise Guard(problems[0], 2)
    state_bytes = state_bytes_of(args.state_bytes)
    records_doc = read_object(work / "records.json", ("records",))
    manifest = read_manifest(work)
    patch = read_patch(manifest_diff(work, manifest))
    records = tuple(review_model.record_of(doc) for doc in records_doc["records"])
    request = review_severity.build_request(
        [(records, patch)], floors, digest(read_text(work / "records.json")), state_bytes
    )
    path = work / "severity.request.json"
    write_atomic(path, review_severity.request_text(request))
    print(
        f"{PREFIX}severity request {path}; answers {work / 'severity.json'}; "
        f"findings: {len(request['findings'])}; requests: {len(request['requests'])}"
    )
    return 0


def read_merge(work: Path, groups: tuple[review_model.Group, ...]) -> dict:
    path = work / "merge.json"
    if not path.exists() and not groups:
        return {"schema": review_model.MERGE_SCHEMA, "decisions": []}
    if not path.exists():
        raise Guard(f"groups.json holds {len(groups)} candidate groups: merge.json is required", 1)
    return review_model.parse_merge(read_text(path))


def read_request(path: Path) -> dict:
    """The request severity wrote; a file that is no request is unreadable input, not a violation."""
    request = read_object(path, ("id", "source", "floors", "findings", "requests"))
    floors = request["floors"]
    if not isinstance(floors, dict) or set(floors) != {"change", "block"} or review_severity.floors_problems(
        review_severity.Floors(floors["change"], floors["block"])
    ):
        raise Guard(f"cannot read {path}: floors are not a valid change and block pair", 2)
    return request


def read_ratings(
    work: Path, records_text: str, records: tuple[report_parsers.Record, ...]
) -> tuple[tuple[report_parsers.Record, ...], dict | None, str | None]:
    """The records finalize merges, the `ratings` block for items.json and the stderr line, from the severity files of the work dir.

    No request, or a request with no finding, changes nothing. A severity.json that breaks its contract raises ContractError."""
    path = work / "severity.request.json"
    if not path.exists():
        return records, None, None
    request = read_request(path)
    if not request["findings"]:
        return records, None, None
    if request["source"] != digest(records_text):
        raise Guard("severity.request.json: built from another records.json; rerun severity and the codemode script", 1)
    answers_path = work / "severity.json"
    if not answers_path.exists():
        return records, None, f"{PREFIX}severity kept as the agents proposed: no severity.json"
    answers, problems = review_severity.parse_answers(read_text(answers_path), "severity.json")
    if answers is not None:
        problems = review_severity.answers_problems(answers, request, "severity.json")
    if problems:
        raise review_model.ContractError(sorted(problems))
    if answers["status"] == "no_classifier":
        return records, None, f"{PREFIX}severity kept as the agents proposed: no classifier"
    agents = {record.key: record.severity for record in records if review_severity.rated(record)}
    decided = review_severity.decisions(request, answers, agents)
    ratings = review_severity.ratings_doc(answers, request, decided)
    return review_severity.apply(records, decided), ratings, PREFIX + review_severity.summary(decided, answers["model"])


def finalize(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    records_doc = read_object(work / "records.json", ("agents", "records"))
    records = tuple(review_model.record_of(doc) for doc in records_doc["records"])
    groups = tuple(review_model.group_of(doc) for doc in read_object(work / "groups.json", ("groups",))["groups"])
    problems: list[str] = []
    ratings, notice = None, None
    try:
        merged, ratings, notice = read_ratings(work, read_text(work / "records.json"), records)
    except review_model.ContractError as error:
        merged, problems = records, error.problems
    try:
        merge = read_merge(work, groups)
        items = review_model.number(review_model.apply_merge(merged, groups, merge))
    except review_model.ContractError as error:
        problems += error.problems
    if problems:
        raise refuse(problems, 1)
    outcome, counts = review_model.verdict(items, records_doc["agents"])
    rows = confirmations(work)
    manifest = read_manifest(work)
    files = tuple(review_model.DiffFile(**changed) for changed in manifest["files"])
    node_list = review_model.nodes(files, items)
    doc = {
        "schema": "pablo-code-review/items/v1",
        "agents": records_doc["agents"],
        "verdict": outcome,
        "counts": counts,
        "nodes": node_list,
        "items": [asdict(item) for item in items],
        "confirmations": rows,
    }
    if ratings is not None:
        doc["ratings"] = ratings
    write_json(work / "items.json", doc)
    write_json(work / "interpretation.template.json", review_model.template(items, node_list, manifest["prior"]))
    if notice is not None:
        print(notice, file=sys.stderr)
    print(f"{PREFIX}finalize ok; items: {len(items)}; verdict: {outcome}")
    return 0


def gh_pages(host: str, endpoint: str) -> list[dict]:
    """Every object of a paginated gh api listing, pages joined."""
    try:
        return [raw for page in json.loads(run_gh(["api", "--hostname", host, "--paginate", "--slurp", endpoint])) for raw in page]
    except (ValueError, TypeError) as error:
        raise Guard(f"gh api {endpoint} returned unreadable JSON", 2) from error


def fetch_thread_states(target: dict) -> dict[int, tuple[bool, bool]] | None:
    """Thread flags per comment id, or None when the query fails or does not fit one page."""
    try:
        page = json.loads(
            run_gh(
                ["api", "--hostname", target["host"], "graphql", "-f", f"query={THREADS_QUERY}"]
                + ["-F", f"o={target['org']}", "-F", f"r={target['repo']}", "-F", f"n={target['number']}"]
            )
        )
        return review_model.thread_states(page)
    except (Guard, ValueError, KeyError, TypeError):
        return None


def fetch_comments(target: dict, items: list[dict]) -> dict:
    base = f"repos/{target['org']}/{target['repo']}"
    number = target["number"]
    inline = gh_pages(target["host"], f"{base}/pulls/{number}/comments")
    reviews = gh_pages(target["host"], f"{base}/pulls/{number}/reviews")
    issues = gh_pages(target["host"], f"{base}/issues/{number}/comments")
    return review_model.comments_doc(inline, reviews, issues, fetch_thread_states(target), items)


def refresh_template(work: Path, comments_doc: dict) -> None:
    """Rewrite interpretation.template.json with the candidates of the comments just written."""
    path = work / "interpretation.template.json"
    write_json(path, review_model.with_candidates(json.loads(read_text(path)), comments_doc))


def comments(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    target = read_manifest(work)["target"]
    if target["kind"] != "pr":
        print(f"{PREFIX}comments not applicable (not a pull request)")
        return 0
    items = read_object(work / "items.json", ITEMS_KEYS)["items"]
    try:
        doc = fetch_comments(target, items)
    except Guard as failure:
        unchecked = review_model.unchecked_comments_doc(str(failure))
        write_json(work / "comments.json", unchecked)
        refresh_template(work, unchecked)
        print(f"{PREFIX}comments not checked: {failure}")
        return 0
    write_json(work / "comments.json", doc)
    refresh_template(work, doc)
    print(f"{PREFIX}comments ok; comments: {len(doc['comments'])}")
    return 0


def read_judged_round(work: Path, manifest: dict) -> tuple[dict, dict, dict | None]:
    """The items, the validated interpretation and the comments of a round; a broken interpretation is exit 1."""
    items_doc = read_object(work / "items.json", ITEMS_KEYS)
    interpretation, problems = review_render.parse_interpretation(read_text(work / "interpretation.json"))
    if problems:
        raise refuse(problems, 1)
    comments = read_object(work / "comments.json", COMMENTS_KEYS) if (work / "comments.json").exists() else None
    problems = review_render.validate_interpretation(
        interpretation, items_doc, items_doc["nodes"], manifest["prior"], comments
    )
    if problems:
        raise refuse(problems, 1)
    return items_doc, interpretation, comments


def render(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
    items_doc, interpretation, comments = read_judged_round(work, manifest)
    asked = wanted_tiers(args.show)
    added = wanted_tiers(args.add)
    if asked is not None and added is not None:
        raise Guard("--show and --add are one call each: --show rewrites the report, --add brings a tier into it", 2)
    shown = added if added is not None else asked
    diff = read_patch(manifest_diff(work, manifest))
    everyone = review_render.postit_payload(manifest, items_doc, interpretation)
    offdiff = off_diff_ids(everyone, diff)
    postit = {**everyone, "comments": [comment for comment in everyone["comments"] if comment["id"] not in offdiff]}
    raised = review_render.raised_by(manifest, items_doc, interpretation, comments)
    suggestions = review_render.postit_suggestions(manifest, items_doc, interpretation)
    try:
        report = review_render.render_report(manifest, items_doc, interpretation, comments, diff, shown)
        everything = review_render.render_report(
            manifest, items_doc, interpretation, comments, diff, set(review_render.TIERS)
        )
        part = (
            review_render.render_added(manifest, items_doc, interpretation, comments, diff, added)
            if added is not None
            else None
        )
    except review_render.RenderError as error:
        raise refuse(error.problems, 1) from error
    path = work.parent / f"{manifest['slug']}-r{manifest['round']}.md"
    write_atomic(path, report)
    write_json(round_path(path), review_render.round_document(manifest, items_doc, interpretation))
    page = path.with_suffix(".html")
    write_atomic(page, review_render.render_html(everything, postit, raised, suggestions, offdiff))
    if part is None:
        print(f"{PREFIX}report {path}; verdict: {items_doc['verdict']}")
        print(f"{PREFIX}html {page}")
        return 0
    added_path = work.parent / f"{manifest['slug']}-r{manifest['round']}-added.md"
    write_atomic(added_path, part)
    print(f"{PREFIX}report {path}; added {added_path}; verdict: {items_doc['verdict']}")
    print(f"{PREFIX}html {page}")
    return 0


def postit(args: argparse.Namespace) -> int:
    """Print the plan a validated selection file asks for; nothing is written and no subprocess runs."""
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
    if manifest["target"]["kind"] != "pr":
        raise Guard("postit requires a pull request target", 2)
    items_doc, interpretation, comments = read_judged_round(work, manifest)
    selection = Path(args.selection)
    doc, problems = review_render.parse_selection(read_text(selection), args.selection)
    if not problems:
        problems = review_render.validate_selection(doc, manifest, items_doc, interpretation, label=args.selection)
    if not problems:
        problems = sorted(off_diff_problems(args.selection, doc, read_patch(manifest_diff(work, manifest))))
    if problems:
        raise refuse(problems, 1)
    print(
        f"{PREFIX}postit plan; target: {doc['target']}; round: {doc['round']}; "
        f"head_sha: {doc['head_sha']}; event: {doc['event']}; comments: {len(doc['comments'])}"
    )
    for comment in doc["comments"]:
        body = json.dumps(comment["draft"], ensure_ascii=False)
        edited = "true" if comment["edited"] else "false"
        print(
            f"{PREFIX}postit {comment['id']}; severity: {comment['severity']}; location: {postit_location(comment)}; "
            f"edited: {edited}; body: {body}"
        )
    general = [comment for comment in doc["comments"] if comment["start"] is None]
    review = json.dumps(review_body(doc["body"], general), ensure_ascii=False)
    print(
        f"{PREFIX}postit review; event: {doc['event']}; inline: {len(doc['comments']) - len(general)}; "
        f"general: {len(general)}; body: {review}"
    )
    return 0


def postit_location(comment: dict) -> str:
    """The location of one comment in the plan: `<path>:<start>[-<end>]`, or `general` for the comment of an item that cites
    no line, which goes out on the pull request itself."""
    if comment["start"] is None:
        return "general"
    if comment["end"] is None:
        return f"{comment['path']}:{comment['start']}"
    return f"{comment['path']}:{comment['start']}-{comment['end']}"


def review_comment(comment: dict) -> dict:
    """One inline comment of the review: its path and lines on the right side of the diff, and its body."""
    entry: dict = {"path": comment["path"], "side": "RIGHT", "body": comment["draft"]}
    if comment["end"] is None:
        entry["line"] = comment["start"]
    else:
        entry.update({"start_line": comment["start"], "start_side": "RIGHT", "line": comment["end"]})
    return entry


def review_body(body: str, general: list[dict]) -> str:
    """The body of the review: the text of the user when it is not blank, then each comment with no line under its heading."""
    parts = [body] if body.strip() else []
    parts.extend(f"**{comment['id']} \u00b7 {comment['severity']}**\n{comment['draft']}" for comment in general)
    return "\n\n".join(parts)


def placements(comments: list[dict]) -> list[dict]:
    """The id and the location of each comment, in order."""
    return [{"id": comment["id"], "location": postit_location(comment)} for comment in comments]


def review_request(target: dict, head_sha: str, doc: dict) -> tuple[list[str], dict]:
    """The gh arguments and the JSON body that post one review: the inline comments in `comments`, the others in the body."""
    endpoint = f"repos/{target['org']}/{target['repo']}/pulls/{target['number']}/reviews"
    args = ["api", "--hostname", target["host"], "--method", "POST", endpoint, "--input", "-"]
    inline = [comment for comment in doc["comments"] if comment["start"] is not None]
    general = [comment for comment in doc["comments"] if comment["start"] is None]
    body = {
        "commit_id": head_sha,
        "event": doc["event"],
        "body": review_body(doc["body"], general),
        "comments": [review_comment(comment) for comment in inline],
    }
    return args, body


def post_review(target: dict, head_sha: str, doc: dict) -> dict:
    """Post the review in one gh call. An exit 0 is posted and never retried, whatever gh printed; a Guard is a failed attempt."""
    args, request = review_request(target, head_sha, doc)
    placed = placements(doc["comments"])
    try:
        printed = run_gh(args, json.dumps(request, ensure_ascii=False).encode("utf-8"))
    except Guard as error:
        lines = str(error).splitlines()
        return {"status": "failed", "attempt": {"event": doc["event"], "comments": placed, "error": lines[0] if lines else "gh failed"}}
    try:
        answer = json.loads(printed)
    except ValueError:
        answer = None
    found = answer if isinstance(answer, dict) else {}
    review_id, url = found.get("id"), found.get("html_url")
    review = {
        "event": doc["event"],
        "id": review_id if isinstance(review_id, int) and not isinstance(review_id, bool) else None,
        "url": url if isinstance(url, str) else None,
        "comments": placed,
    }
    return {"status": "posted", "review": review}


def submit_selection(work: Path, body_bytes: bytes) -> tuple[int, dict]:
    """Validate a selection sent as bytes and post it as one review: 200 posted, 422 with nothing posted, 502 when gh refuses."""
    label = SELECTION_LABEL
    try:
        manifest = read_manifest(work)
        items_doc, interpretation, _ = read_judged_round(work, manifest)
        doc, problems = review_render.parse_selection(body_bytes.decode("utf-8"), label)
        if not problems:
            problems = review_render.validate_selection(doc, manifest, items_doc, interpretation, label=label)
        if not problems:
            problems = sorted(off_diff_problems(label, doc, read_patch(manifest_diff(work, manifest))))
    except UnicodeDecodeError as error:
        problems = [f"{label}: $: not UTF-8: {error}"]
    except Guard as error:
        problems = str(error).split(f"\n{PREFIX}")
    if problems:
        return 422, {"status": "rejected", "problems": sorted(problems)}
    outcome = post_review(manifest["target"], manifest["head_sha"], doc)
    return (200 if outcome["status"] == "posted" else 502), outcome


POSTED_SCHEMA = "pablo-code-review/posted/v2"


def reserve_result(work: Path, doc: dict) -> Path:
    """Create the next posted-<n>.json, never touching an existing one."""
    named = (re.fullmatch(r"posted-([0-9]+)\.json", path.name) for path in work.glob("posted-*.json"))
    number = max((int(found[1]) for found in named if found), default=0) + 1
    while True:
        path = work / f"posted-{number}.json"
        try:
            with open(path, "x", encoding="utf-8") as stream:
                json.dump(doc, stream, indent=2, sort_keys=True)
                stream.write("\n")
            return path
        except FileExistsError:
            number += 1


def run_session(server, session, work: Path, result: Path, held: dict, seconds: float) -> int:
    """The life of a detached server: the result carries its pid while it serves and each failed attempt as it happens, then
    the review that was posted, the timeout or a crash. Returns the exit status of the process."""
    started = {**held, "pid": os.getpid()}
    attempts: list[dict] = []

    def submit(body: bytes) -> tuple[int, dict]:
        status, answer = submit_selection(work, body)
        if status == 502:
            attempts.append(answer["attempt"])
            write_json(result, {**started, "attempts": list(attempts)})
        return status, answer

    try:
        write_json(result, started)
        answer = review_server.run(server, session, submit, seconds)
        write_json(result, {**started, "attempts": attempts, **(answer or {"status": "expired", "review": None})})
        return 0
    except Exception as error:
        detail = " ".join(f"{type(error).__name__}: {error}".split())
        write_json(result, {**started, "attempts": attempts, "status": "failed", "review": None, "error": detail})
        return 1


def serve(args: argparse.Namespace) -> int:
    """Open the page of a pull request round on a loopback server that outlives this call and posts what the page confirms."""
    try:
        seconds = float(args.timeout)
    except ValueError:
        seconds = math.nan
    if not (math.isfinite(seconds) and seconds > 0):
        raise Guard("--timeout must be a positive number of seconds", 2)
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
    if manifest["target"]["kind"] != "pr":
        raise Guard("serve requires a pull request target", 2)
    read_judged_round(work, manifest)
    page = work.parent / f"{manifest['slug']}-r{manifest['round']}.html"
    if not page.is_file():
        raise Guard(f"no page for this round: run render first ({page})", 2)
    try:
        server = review_server.bind()
    except OSError as error:
        raise Guard(f"could not listen on the loopback interface: {error}", 2) from error
    session = review_server.Session(secrets.token_urlsafe(32), server.server_address[1], page)
    held = {
        "schema": POSTED_SCHEMA,
        "target": manifest["target"]["text"],
        "round": manifest["round"],
        "head_sha": manifest["head_sha"],
        "status": "serving",
        "review": None,
        "attempts": [],
    }
    result = reserve_result(work, held)
    pid = review_server.detach()
    if pid == 0:
        code = 1
        try:
            code = run_session(server, session, work, result, held, seconds)
        finally:
            os._exit(code)
    server.server_close()
    try:
        review_server.open_page(f"http://{review_server.LOOPBACK}:{session.port}/?token={session.token}")
    except (OSError, subprocess.CalledProcessError) as error:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        result.unlink()
        reason = f"open exited with status {error.returncode}" if isinstance(error, subprocess.CalledProcessError) else error
        raise Guard(f"could not open the page: {reason}", 2) from None
    print(f"{PREFIX}serving r{manifest['round']}; pid {pid}; result {result}; timeout {args.timeout}s")
    return 0


def findings(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
    items_doc = read_object(work / "items.json", ITEMS_KEYS)
    path = work.parent / f"{manifest['slug']}-r{manifest['round']}-findings.md"
    write_atomic(path, review_render.render_findings(manifest, items_doc))
    print(f"{PREFIX}findings {path}; verdict: {items_doc['verdict']}")
    return 0


COMMANDS = {
    "prepare": prepare,
    "parse": parse,
    "collect": collect,
    "checks": checks,
    "severity": severity,
    "finalize": finalize,
    "comments": comments,
    "render": render,
    "postit": postit,
    "serve": serve,
    "findings": findings,
}


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    if args.command not in COMMANDS:
        print(f"{PREFIX}{args.command} is not implemented", file=sys.stderr)
        return 2
    try:
        return COMMANDS[args.command](args)
    except Guard as guard:
        print(f"{PREFIX}{guard}", file=sys.stderr)
        return guard.code
    except (KeyError, TypeError, AttributeError, ValueError, IndexError) as error:
        detail = " ".join(f"{type(error).__name__}: {error}".split())
        print(f"{PREFIX}{args.command}: an input file has an unexpected shape ({detail})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
