#!/usr/bin/env python3
"""Mechanical steps of a pull request review, one work directory per round.

Usage:
  code_review.py prepare <target> [--out-dir DIR] [--repo DIR]
  code_review.py parse --agent <agent> <report>
  code_review.py collect|finalize|comments|render|findings <work>

Exit codes: 0 ok, 1 contract violated, 2 invocation or environment, 3 nothing to
review, 4 an agent did not review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import report_parsers
import repo_cache
import review_model
import review_render

PREFIX = "code-review: "
DEFAULT_AGENTS = ("code-reviewer", "code-qa", "tests-reviewer")
MANIFEST_KEYS = ("target", "slug", "round", "head_sha", "worktree_head", "diff", "files", "prior")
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
RANGE = re.compile(r"(?P<base>\S+?)(?P<dots>\.\.\.?)(?P<head>\S+)")
PULL_REQUEST = re.compile(r"https://(?P<host>[^/\s]+)/(?P<org>[^/\s]+)/(?P<repo>[^/\s]+)/pull/(?P<number>[1-9][0-9]*)")
SLUG_NOISE = re.compile(r"[^A-Za-z0-9._-]+")
THREADS_QUERY = (
    "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){"
    "reviewThreads(first:100){pageInfo{hasNextPage} nodes{isResolved isOutdated "
    "comments(first:100){nodes{databaseId}}}}}}}"
)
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


def run_gh(args: list[str]) -> str:
    """Return the stdout of one gh command; a failure is exit 2 with the first line gh wrote to stderr."""
    try:
        done = subprocess.run(["gh", *args], capture_output=True)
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


def recreate_work_dir(work: Path, slug: str, scratch: Path) -> None:
    """Empty the round's work dir and its scratch, unless a manifest in it belongs to another target."""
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
    shutil.rmtree(scratch, ignore_errors=True)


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

    for name in ("collect", "finalize", "comments", "findings"):
        commands.add_parser(name).add_argument("work")
    publish = commands.add_parser("render", help="write the published report")
    publish.add_argument("work")
    publish.add_argument(
        "--show", help="comma-separated severities to show; without it the report shows the first tier the round holds"
    )
    publish.add_argument(
        "--add", help="comma-separated severities to add to the report already delivered; writes the added part apart"
    )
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


def validate_line(agent: str, scratch: Path) -> str:
    """The line that parses the draft an agent keeps in the scratch dir of the round."""
    return f"validate: python3 {SCRIPT} parse --agent {agent} {scratch / f'{agent}.md'}"


def report_dispatch(agent: str, work: Path, tree: Path, heads: str, scratch: Path) -> str:
    """The task of one reporting agent: the diff it reviews, the tree it reads and its validate line."""
    return f"{DIFF_LINE}{work / 'diff.patch'}\nrepo: {tree}\n{heads}{validate_line(agent, scratch)}\n"


def scratch_path(work: Path) -> Path:
    """The scratch dir of one round, under the cache root; a name the cache refuses is an environment error."""
    try:
        return repo_cache.scratch_dir(work.name, repo_cache.cache_root())
    except repo_cache.RepoError as error:
        raise Guard(str(error), 2) from error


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
    scratch = scratch_path(work)
    if args.out_dir is None:
        print(f"{PREFIX}default out-dir {out_dir}", file=sys.stderr)
    if out_dir == cwd / DEFAULT_OUT_DIR and not out_dir.exists():
        write_atomic(out_dir / ".gitignore", "*\n")
    if work.exists():
        recreate_work_dir(work, slug, scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    write_atomic(work / "diff.patch", diff)
    if confirm is not None:
        write_atomic(work / "confirms.json", confirm[0])
    heads = heads_line(head_sha, checkout)
    for agent in DEFAULT_AGENTS:
        write_atomic(work / "dispatch" / f"{agent}.txt", report_dispatch(agent, work, tree, heads, scratch))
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
            "agents": list(DEFAULT_AGENTS),
            "head_sha": head_sha,
            "web_base": web_base_of(source, repo),
            "worktree_head": checkout,
            "diff": "diff.patch",
            "sealed": digest(diff),
            "files": [asdict(changed) for changed in files],
            "context": source.context,
            "prior": review_model.prior_set(previous[2]) if previous else [],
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


def outside_the_diff(work: Path, patch: str, review: report_parsers.Parsed) -> list[str]:
    """One warning per code-reviewer finding whose cited line sits outside every hunk of its file."""
    ranges = changed_lines(patch)
    warnings = []
    for record in review.records:
        for location in record.locations:
            if location.path not in ranges or location.start is None:
                continue
            if not any(start <= location.start <= end for start, end in ranges[location.path]):
                warnings.append(
                    f"{PREFIX}{work / 'code-reviewer.md'}: {record.key} cites {location.path}:{location.start}, "
                    "outside every hunk of the diff (G3)"
                )
    return warnings


def demanded_agents(manifest: dict[str, object]) -> tuple[str, ...]:
    """The agents a round dispatched, in the order it names them; a manifest naming none dispatched the three reviewers."""
    named = manifest.get("agents")
    return tuple(named) if isinstance(named, list) and named else DEFAULT_AGENTS


def collect(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
    diff = manifest_diff(work, manifest)
    scratch = scratch_path(work)
    demanded = demanded_agents(manifest)

    def report_of(agent: str) -> str:
        """The agent's validated draft from the round's scratch, or the saved copy when it is not there."""
        draft = scratch / f"{agent}.md"
        if draft.is_file() and draft.stat().st_size:
            return read_text(draft)
        return read_text(work / f"{agent}.md")

    reports = {agent: report_of(agent) for agent in demanded}
    expected = {agent: (DIFF_LINE, f"handed-in: {diff}") for agent in demanded}
    parsed, problems = {}, []
    for agent, text in reports.items():
        try:
            parsed[agent] = report_parsers.parse_report(agent, text)
        except report_parsers.ReportError as error:
            problems.append(f"{work / f'{agent}.md'}:{error.line}: {error.message}")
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
            problems.append(f"{work / f'{agent}.md'}:{error.line}: {error.message}")
    if problems:
        raise refuse(problems, 1)
    patch = read_patch(diff)
    files = read_diff_files(patch)
    for warning in outside_the_diff(work, patch, parsed["code-reviewer"]):
        print(warning, file=sys.stderr)
    agents = {agent: {"status": one.status, "verdict": one.verdict} for agent, one in parsed.items()}
    normalized = review_model.ordered(
        review_model.normalize(tuple(r for agent in demanded for r in parsed[agent].records), files)
    )
    records = [asdict(record) for record in normalized]
    groups = review_model.candidate_groups(normalized)
    coverage = {agent: [asdict(entry) for entry in parsed[agent].coverage] for agent in demanded}
    residual = {agent: parsed[agent].residual_risk for agent in demanded if parsed[agent].residual_risk}
    write_json(
        work / "records.json",
        {"schema": "pablo-code-review/records/v1", "agents": agents, "records": records, "coverage": coverage, "residual_risk": residual},
    )
    write_json(work / "groups.json", {"schema": "pablo-code-review/groups/v1", "groups": [asdict(group) for group in groups]})
    print(f"{PREFIX}collect ok; records: {len(records)}; groups: {len(groups)}")
    return 0


def read_merge(work: Path, groups: tuple[review_model.Group, ...]) -> dict:
    path = work / "merge.json"
    if not path.exists() and not groups:
        return {"schema": review_model.MERGE_SCHEMA, "decisions": []}
    if not path.exists():
        raise Guard(f"groups.json holds {len(groups)} candidate groups: merge.json is required", 1)
    return review_model.parse_merge(read_text(path))


def finalize(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    records_doc = read_object(work / "records.json", ("agents", "records"))
    records = tuple(review_model.record_of(doc) for doc in records_doc["records"])
    groups = tuple(review_model.group_of(doc) for doc in read_object(work / "groups.json", ("groups",))["groups"])
    try:
        merge = read_merge(work, groups)
        items = review_model.number(review_model.apply_merge(records, groups, merge))
    except review_model.ContractError as error:
        raise refuse(error.problems, 1) from error
    outcome, counts = review_model.verdict(items, records_doc["agents"])
    rows = confirmations(work)
    manifest = read_manifest(work)
    files = tuple(review_model.DiffFile(**changed) for changed in manifest["files"])
    node_list = review_model.nodes(files, items)
    write_json(
        work / "items.json",
        {
            "schema": "pablo-code-review/items/v1",
            "agents": records_doc["agents"],
            "verdict": outcome,
            "counts": counts,
            "nodes": node_list,
            "items": [asdict(item) for item in items],
            "confirmations": rows,
        },
    )
    write_json(work / "interpretation.template.json", review_model.template(items, node_list, manifest["prior"]))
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
        write_json(work / "comments.json", review_model.unchecked_comments_doc(str(failure)))
        print(f"{PREFIX}comments not checked: {failure}")
        return 0
    write_json(work / "comments.json", doc)
    print(f"{PREFIX}comments ok; comments: {len(doc['comments'])}")
    return 0


def render(args: argparse.Namespace) -> int:
    work = Path(os.path.abspath(args.work))
    manifest = read_manifest(work)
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
    asked = wanted_tiers(args.show)
    added = wanted_tiers(args.add)
    if asked is not None and added is not None:
        raise Guard("--show and --add are one call each: --show rewrites the report, --add brings a tier into it", 2)
    shown = added if added is not None else asked
    diff = read_patch(manifest_diff(work, manifest))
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
    write_atomic(page, review_render.render_html(everything))
    if part is None:
        print(f"{PREFIX}report {path}; verdict: {items_doc['verdict']}")
        print(f"{PREFIX}html {page}")
        return 0
    added_path = work.parent / f"{manifest['slug']}-r{manifest['round']}-added.md"
    write_atomic(added_path, part)
    print(f"{PREFIX}report {path}; added {added_path}; verdict: {items_doc['verdict']}")
    print(f"{PREFIX}html {page}")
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
    "finalize": finalize,
    "comments": comments,
    "render": render,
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
