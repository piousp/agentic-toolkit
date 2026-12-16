#!/usr/bin/env bash
# Prove that each check fails when it should.
#
# Usage: tests/run_tests.sh [REGEX]
#   REGEX (grep -E, case-sensitive) selects the cases whose label matches; the rest are skipped.

set -uo pipefail

TMPDIR="$(cd "${TMPDIR:-/tmp}" && pwd -P)"
export TMPDIR
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FIX="$ROOT/tests/fixtures"
cd "$ROOT" || exit 2

passed=0
failed=0
skipped=0
filter="${1:-}"
if [ "$#" -gt 1 ]; then
  echo "usage: tests/run_tests.sh [REGEX]" >&2
  exit 2
fi
printf '' | grep -Eq -- "$filter"
if [ "$?" -gt 1 ]; then
  echo "invalid filter regex: $filter" >&2
  exit 2
fi

# want <label>: true when no filter is given or the label matches it; a label that does not match is counted as skipped.
want() {
  [ -z "$filter" ] && return 0
  printf '%s\n' "$1" | grep -Eq -- "$filter" && return 0
  skipped=$((skipped + 1))
  return 1
}

pass() {
  want "$1" || return 0
  echo "ok   $1"
  passed=$((passed + 1))
}

# fail <label of the case> <text after FAIL>
fail() {
  want "$1" || return 0
  echo "FAIL $2"
  failed=$((failed + 1))
}

nf_log="$(mktemp)"
command_not_found_handle() {
  printf '%s\n' "$1" >> "$nf_log"
  echo "run_tests.sh: $1: command not found" >&2
  return 127
}

expect() {
  local label="$1" want="$2"
  shift 2
  want "$label" || return 0
  local output status
  output="$("$@" 2>&1)"
  status=$?
  if [ "$status" -eq "$want" ]; then
    echo "ok   $label"
    passed=$((passed + 1))
  else
    echo "FAIL $label: expected exit $want, got $status"
    printf '%s\n' "$output" | sed 's/^/     /'
    failed=$((failed + 1))
  fi
}

# --- end of runner core ---

expect "check_repo accepts valid fixtures" 0 python3 scripts/check_repo.py --root "$FIX/valid"
expect "check_repo rejects broken fixtures" 1 python3 scripts/check_repo.py --root "$FIX/invalid"
expect "check_repo rejects a summary too long for the index" 1 python3 scripts/check_repo.py --root "$FIX/summary-bad"
expect "check_repo rejects frontmatter that is not valid YAML" 1 python3 scripts/check_repo.py --root "$FIX/yaml-bad"
expect "check_portability rejects violations" 1 scripts/check_portability.sh "$FIX/pii/sample.txt"
expect "check_portability accepts a clean file" 0 scripts/check_portability.sh "$FIX/clean.txt"
expect "check_portability accepts the repository" 0 scripts/check_portability.sh
expect "gen_index agrees with the tree" 0 python3 scripts/gen_index.py --check

# A file may talk about the markers in prose without that mention becoming the
# generated region.
tmp="$(mktemp -d)"
for entry in AGENTS.md README.md scripts skills agents mcps; do cp -a "$ROOT/$entry" "$tmp/"; done
printf '\nA file may mention <!-- GENERATED:BEGIN --> in prose.\n' >> "$tmp/AGENTS.md"
expect "gen_index ignores markers in prose" 0 python3 scripts/gen_index.py --root "$tmp"
if grep -qx -- '- `agents/research/scout/AGENT.md`' "$tmp/AGENTS.md"; then
  pass "gen_index kept the real region"
else
  fail "gen_index kept the real region" "gen_index lost the real region"
fi
rm -rf "$tmp"

expect "check_changelog accepts a valid changelog" 0 python3 scripts/check_changelog.py --root "$FIX/changelog/valid"
for case in "$FIX"/changelog/invalid/*/; do
  expect "check_changelog rejects $(basename "$case")" 1 python3 scripts/check_changelog.py --root "$case"
done
expect "check_changelog accepts this repository" 0 python3 scripts/check_changelog.py

# --base compares the range with the entries the range itself adds: a changed path
# that no added entry names is a failure, and the failure names the path. A range
# that carries a malformed entry too reports both families in one run.
expect "check_changelog fails when a changed path has no entry in the range" 0 \
  python3 -c '
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
checker = os.path.join(root, "scripts", "check_changelog.py")
CHANGELOG = (
    "# Changelog\n"
    "\n"
    "Notable changes, newest first, one block per date.\n"
    "\n"
    "## 2026-12-14\n"
    "\n"
    "### Added\n"
    "\n"
    "- `docs/base.md`: the base of the range.\n"
)
ENTRY = "- `notes/today.md`: the note the range adds.\n"
MALFORMED = "- the second note is recorded here without a path.\n"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def write(path, text, append=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a" if append else "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def commit(directory, message):
    git(directory, "add", "-A")
    git(
        directory,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        message,
    )


def run(directory, *extra):
    completed = subprocess.run(
        (sys.executable, checker, "--root", directory) + tuple(extra),
        capture_output=True,
        text=True,
    )
    return completed.returncode, completed.stdout + completed.stderr


base = tempfile.mkdtemp(prefix="changelog-range-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    write(os.path.join(repo, "CHANGELOG.md"), CHANGELOG)
    write(os.path.join(repo, "docs", "base.md"), "the base of the range\n")
    commit(repo, "base")
    base_ref = git(repo, "rev-parse", "HEAD")

    write(os.path.join(repo, "notes", "today.md"), "the note of the range\n")
    commit(repo, "a change with no entry")
    status, output = run(repo)
    check(
        status == 0,
        "range: the check without a base exited " + str(status) + ": " + repr(output),
    )
    status, output = run(repo, "--base", base_ref)
    check(
        "notes/today.md" in output,
        "range: the failure names no changed path: " + repr(output),
    )
    check(
        status == 1,
        "range: the change with no entry exited " + str(status) + ": " + repr(output),
    )

    write(os.path.join(repo, "CHANGELOG.md"), ENTRY, append=True)
    commit(repo, "record the change")
    status, output = run(repo, "--base", base_ref)
    check(
        status == 0,
        "range: the recorded change exited " + str(status) + ": " + repr(output),
    )
    print("the range refuses the path no added entry names and accepts it once the entry is added")

    write(os.path.join(repo, "notes", "second.md"), "the second note of the range\n")
    write(os.path.join(repo, "CHANGELOG.md"), MALFORMED, append=True)
    commit(repo, "a malformed entry beside a path no entry names")
    status, output = run(repo, "--base", base_ref)
    check(
        status == 1,
        "mixed: the malformed entry and the unnamed path exited " + str(status) + ": " + repr(output),
    )
    check(
        "entry does not start with a path" in output,
        "mixed: the validation problem is not reported: " + repr(output),
    )
    check(
        "notes/second.md" in output,
        "mixed: the range problem is not reported: " + repr(output),
    )
    check(
        "2 problem(s)" in output,
        "mixed: the two families are not counted in one run: " + repr(output),
    )
    print(
        "the two families report together in one run: a malformed entry and a path no entry names"
    )
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT"

# A recorded path comes from the prefix of an added entry and from nowhere else:
# a backticked mention in the description records no path.
expect "check_changelog rejects a changed path mentioned only in an entry description" 0 \
  python3 -c '
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
checker = os.path.join(root, "scripts", "check_changelog.py")
CHANGELOG = (
    "# Changelog\n"
    "\n"
    "## 2026-12-14\n"
    "\n"
    "### Added\n"
    "\n"
    "- `docs/base.md`: the base of the range.\n"
)
ENTRY = "- `docs/base.md`: the change mentions `notes/today.md` in its description.\n"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def write(path, text, append=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a" if append else "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def commit(directory, message):
    git(directory, "add", "-A")
    git(
        directory,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        message,
    )


def run(directory, *extra):
    completed = subprocess.run(
        (sys.executable, checker, "--root", directory) + tuple(extra),
        capture_output=True,
        text=True,
    )
    return completed.returncode, completed.stdout + completed.stderr


base = tempfile.mkdtemp(prefix="changelog-prefix-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    write(os.path.join(repo, "CHANGELOG.md"), CHANGELOG)
    write(os.path.join(repo, "docs", "base.md"), "the base of the range\n")
    commit(repo, "base")
    base_ref = git(repo, "rev-parse", "HEAD")

    write(os.path.join(repo, "notes", "today.md"), "the note of the range\n")
    write(os.path.join(repo, "CHANGELOG.md"), ENTRY, append=True)
    commit(repo, "record the change in the description")
    status, output = run(repo)
    check(
        status == 0,
        "prefix: the changelog without a base exited " + str(status) + ": " + repr(output),
    )
    status, output = run(repo, "--base", base_ref)
    check(
        base_ref + "...HEAD" in output,
        "prefix: the failure names no range: " + repr(output),
    )
    check(
        "notes/today.md" in output,
        "prefix: the failure names no changed path: " + repr(output),
    )
    check(
        status == 1,
        "prefix: the description-only path exited " + str(status) + ": " + repr(output),
    )
    print("the description mention records no path, so the range still refuses notes/today.md")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT"

# A recorded directory covers the changes beneath it: the entry prefix
# `tests/fixtures/yaml-bad/` records every path under that directory.
expect "check_changelog accepts a changed file beneath a recorded directory" 0 \
  python3 -c '
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
checker = os.path.join(root, "scripts", "check_changelog.py")
CHANGELOG = (
    "# Changelog\n"
    "\n"
    "## 2026-12-14\n"
    "\n"
    "### Added\n"
    "\n"
    "- `docs/base.md`: the base of the range.\n"
)
ENTRY = "- `tests/fixtures/yaml-bad/`: the fixture the range grows.\n"
ADDED = os.path.join("tests", "fixtures", "yaml-bad", "range-case.txt")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def write(path, text, append=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a" if append else "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def commit(directory, message):
    git(directory, "add", "-A")
    git(
        directory,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        message,
    )


def run(directory, *extra):
    completed = subprocess.run(
        (sys.executable, checker, "--root", directory) + tuple(extra),
        capture_output=True,
        text=True,
    )
    return completed.returncode, completed.stdout + completed.stderr


base = tempfile.mkdtemp(prefix="changelog-directory-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    write(os.path.join(repo, "CHANGELOG.md"), CHANGELOG)
    write(os.path.join(repo, "docs", "base.md"), "the base of the range\n")
    commit(repo, "base")
    base_ref = git(repo, "rev-parse", "HEAD")

    write(os.path.join(repo, ADDED), "the file the range adds\n")
    write(os.path.join(repo, "CHANGELOG.md"), ENTRY, append=True)
    commit(repo, "record the directory")
    status, output = run(repo, "--base", base_ref)
    check(
        "no entry of the range" not in output,
        "directory: the failure names the covered file: " + repr(output),
    )
    check(
        status == 0,
        "directory: the covered file exited " + str(status) + ": " + repr(output),
    )
    print("a recorded directory covers the file the range adds beneath it")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT"

# A base git cannot resolve stops the check before any comparison: the refusal
# goes to stderr, exit 2, and stdout stays empty.
expect "check_changelog rejects an unresolvable base" 0 \
  python3 -c '
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
checker = os.path.join(root, "scripts", "check_changelog.py")
CHANGELOG = (
    "# Changelog\n"
    "\n"
    "## 2026-12-14\n"
    "\n"
    "### Added\n"
    "\n"
    "- `docs/base.md`: the base of the range.\n"
)
WANT = "check_changelog: cannot read the range nosuchref...HEAD\n"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def run(directory, *extra):
    completed = subprocess.run(
        (sys.executable, checker, "--root", directory) + tuple(extra),
        capture_output=True,
        text=True,
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="changelog-base-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    write(os.path.join(repo, "CHANGELOG.md"), CHANGELOG)
    write(os.path.join(repo, "docs", "base.md"), "the base of the range\n")
    git(repo, "add", "-A")
    git(
        repo,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    status, output, error = run(repo)
    check(
        status == 0,
        "base: the valid repository exited " + str(status) + " printing " + repr(output),
    )
    status, output, error = run(repo, "--base", "nosuchref")
    check(
        status == 2,
        "base: the unresolvable base exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    check("base: stdout carried " + repr(output), output == "")
    check("base: stderr carried " + repr(error), error == WANT)
    print("an unresolvable base is refused on stderr with exit 2 and no stdout")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT"

expect "check_links accepts resolvable links" 0 python3 scripts/check_links.py --root "$FIX/links/valid"
expect "check_links rejects a dangling link" 1 python3 scripts/check_links.py --root "$FIX/links/invalid"
expect "check_links accepts this repository" 0 python3 scripts/check_links.py

expect "check_mirror accepts two mirrored prompts" 0 python3 scripts/check_mirror.py --en "$FIX/mirror/valid/PROMPT.md" --es "$FIX/mirror/valid/PROMPT.es.md"
expect "check_mirror rejects a drifted pair" 1 python3 scripts/check_mirror.py --en "$FIX/mirror/invalid/PROMPT.md" --es "$FIX/mirror/invalid/PROMPT.es.md"
expect "check_mirror accepts this repository" 0 python3 scripts/check_mirror.py

expect "check_overlap reports a high overlap" 1 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/high.json" skills/demo/demo-a/SKILL.md
expect "check_overlap accepts distinct artifacts" 0 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/none.json" skills/demo/demo-a/SKILL.md

out="$(python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/with-cost.json" skills/demo/demo-a/SKILL.md)"
if printf '%s\n' "$out" | grep -q '^check_overlap: cost '; then
  pass "check_overlap prints the cost block"
else
  fail "check_overlap prints the cost block" "check_overlap did not print the cost block"
fi
expect "check_overlap reads an exact tie as high" 1 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/tie.json" skills/demo/demo-a/SKILL.md
expect "check_overlap reads a maximum below the floor as high" 1 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/low.json" skills/demo/demo-a/SKILL.md
expect "check_overlap rejects an incomplete response" 2 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/missing-answer.json" skills/demo/demo-a/SKILL.md
expect "check_overlap rejects non-numeric probabilities" 2 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/bad-probability.json" skills/demo/demo-a/SKILL.md
expect "check_overlap names missing configuration" 2 env -u TOOLKIT_JUDGE_BASE_URL -u TOOLKIT_JUDGE_MODEL -u TOOLKIT_JUDGE_API_KEY python3 scripts/check_overlap.py --root "$FIX/overlap/tree" skills/demo/demo-a/SKILL.md
expect "check_overlap rejects a path that is not an artifact" 2 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/high.json" README.md

expect "check_overlap rejects an unresolvable base" 2 python3 scripts/check_overlap.py --added-since nosuchref
expect "check_overlap reports nothing added" 0 python3 scripts/check_overlap.py --added-since HEAD
expect "check_overlap rejects two sources of candidates" 2 python3 scripts/check_overlap.py --all skills/general/writing-agent-skills/SKILL.md
expect "check_overlap rejects a saved response for a full audit" 2 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --all --response-file "$FIX/overlap/none.json"

# --added-since takes the candidates from git: a commit that adds an artifact
# is judged against the catalog of that tree.
tmp="$(mktemp -d)"
mkdir -p "$tmp/skills/demo"
cp -a "$FIX/overlap/tree/skills/demo/demo-a" "$FIX/overlap/tree/skills/demo/demo-b" "$tmp/skills/demo/"
cp -a "$FIX/overlap/tree/agents" "$tmp/"
git -C "$tmp" init -q
git -C "$tmp" add -A
git -C "$tmp" -c user.name=t -c user.email=t -c commit.gpgsign=false commit -qm base
cp -a "$tmp/skills/demo/demo-a" "$tmp/skills/demo/demo-c"
sed 's/^name: demo-a$/name: demo-c/' "$tmp/skills/demo/demo-c/SKILL.md" > "$tmp/skills/demo/demo-c/SKILL.new"
mv "$tmp/skills/demo/demo-c/SKILL.new" "$tmp/skills/demo/demo-c/SKILL.md"
git -C "$tmp" add -A
git -C "$tmp" -c user.name=t -c user.email=t -c commit.gpgsign=false commit -qm "add demo-c"
expect "check_overlap judges the artifact a commit added" 1 python3 scripts/check_overlap.py --root "$tmp" --response-file "$FIX/overlap/added.json" --added-since HEAD~1
rm -rf "$tmp"

# audit_findings judges the findings of one report: the saved response stands
# in for the model, so no case here opens a connection.
af="$FIX/findings"
out="$(python3 scripts/audit_findings.py --response-file "$af/valid.json" "$af/report.json" 2>&1)"
status=$?
ok=1
[ "$status" -eq 0 ] || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F1 valid valid 0.8000 invalid 0.1000 uncertain 0.1000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F2 valid valid 0.7000 invalid 0.2000 uncertain 0.1000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F3 valid valid 0.7500 invalid 0.1500 uncertain 0.1000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 3 valid, 0 invalid, 0 uncertain' || ok=0
if [ "$ok" -eq 1 ]; then
  pass "audit_findings accepts findings the judge holds valid"
else
  fail "audit_findings accepts findings the judge holds valid" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

out="$(python3 scripts/audit_findings.py --response-file "$af/mixed.json" "$af/report.json" 2>&1)"
status=$?
ok=1
[ "$status" -eq 1 ] || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F2 invalid valid 0.1000 invalid 0.8000 uncertain 0.1000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F3 uncertain valid 0.2000 invalid 0.2000 uncertain 0.6000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 1 valid, 1 invalid, 1 uncertain' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 2 finding(s) to fix' || ok=0
if [ "$ok" -eq 1 ]; then
  pass "audit_findings reports a report with a finding to fix"
else
  fail "audit_findings reports a report with a finding to fix" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

out="$(python3 scripts/audit_findings.py --response-file "$af/tie.json" "$af/report.json" 2>&1)"
status=$?
ok=1
[ "$status" -eq 1 ] || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F1 uncertain valid 0.4500 invalid 0.4500 uncertain 0.1000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 2 valid, 0 invalid, 1 uncertain' || ok=0
if [ "$ok" -eq 1 ]; then
  pass "audit_findings reads an exact tie as uncertain"
else
  fail "audit_findings reads an exact tie as uncertain" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

out="$(python3 scripts/audit_findings.py --response-file "$af/missing-answer.json" "$af/report.json" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -qxF -- 'audit_findings: the response has no answer for finding_F2'; then
  pass "audit_findings rejects a response without an answer"
else
  fail "audit_findings rejects a response without an answer" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

out="$(python3 scripts/audit_findings.py --response-file "$af/bad-probability.json" "$af/report.json" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -qxF -- 'audit_findings: the probability for valid in finding_F1 is not a number'; then
  pass "audit_findings rejects a probability that is not a number"
else
  fail "audit_findings rejects a probability that is not a number" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

out="$(env -u TOOLKIT_JUDGE_BASE_URL -u TOOLKIT_JUDGE_MODEL -u TOOLKIT_JUDGE_API_KEY python3 scripts/audit_findings.py "$af/report-empty.json" 2>&1)"
status=$?
ok=1
[ "$status" -eq 0 ] || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md: skipped, no findings' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 0 valid, 0 invalid, 0 uncertain' || ok=0
if [ "$ok" -eq 1 ]; then
  pass "audit_findings skips a report without findings"
else
  fail "audit_findings skips a report without findings" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

# The probabilities are printed as they arrive: they do not sum to 1 here, and
# the confidence block contradicts nothing because it is never read. Finding 1
# tops out at 0.3, below the floor, so it reads as uncertain.
out="$(python3 scripts/audit_findings.py --response-file "$af/unsummed.json" "$af/report.json" 2>&1)"
status=$?
ok=1
[ "$status" -eq 1 ] || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F1 uncertain valid 0.3000 invalid 0.2000 uncertain 0.1000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 2 valid, 0 invalid, 1 uncertain' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 1 finding(s) to fix' || ok=0
if [ "$ok" -eq 1 ]; then
  pass "audit_findings reads probabilities that do not sum to 1"
else
  fail "audit_findings reads probabilities that do not sum to 1" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

# The state carries the artifact the report audited, exactly as it sits under
# --root, beside the report's own metadata.
out="$(python3 -c '
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from audit_findings import load_report, request_body

report = load_report(Path(sys.argv[2]), Path(sys.argv[1]))
state = request_body("judge-model", report, report["findings"], ["finding_F1", "finding_F2"])["state"]
want = {
    "artifact": "agents/demo/demo/AGENT.md",
    "kind": "agent",
    "audited_with": "audit-fixture",
    "verdict": "The demo artifact holds.",
    "artifact_text": "\n# Demo agent\n\nname: demo\n\nA line that keeps its trailing space. \n\nLast line without a closing newline",
}
print("exact" if state == want else json.dumps(state, sort_keys=True))
' "$af/tree" "$af/report-tree.json" 2>&1)"
status=$?
if [ "$status" -eq 0 ] && [ "$out" = "exact" ]; then
  pass "audit_findings puts the audited artifact in the state"
else
  fail "audit_findings puts the audited artifact in the state" "exit $status, output: $out"
fi

# A report whose artifact is not under --root stops the check as a usage error,
# before any configuration is read.
out="$(env -u TOOLKIT_JUDGE_BASE_URL -u TOOLKIT_JUDGE_MODEL -u TOOLKIT_JUDGE_API_KEY python3 scripts/audit_findings.py --root "$af/tree" "$af/report-nosuch-artifact.json" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q '^audit_findings: cannot read the artifact agents/demo/nosuch/AGENT.md: '; then
  pass "audit_findings rejects a report whose artifact is not there"
else
  fail "audit_findings rejects a report whose artifact is not there" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

# An artifact that is there but cannot be read as text stops the check the same
# way.
out="$(env -u TOOLKIT_JUDGE_BASE_URL -u TOOLKIT_JUDGE_MODEL -u TOOLKIT_JUDGE_API_KEY python3 scripts/audit_findings.py --root "$af/tree" "$af/report-directory-artifact.json" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q '^audit_findings: cannot read the artifact agents/demo/demo: '; then
  pass "audit_findings rejects an artifact it cannot read"
else
  fail "audit_findings rejects an artifact it cannot read" "exit $status, output: $(printf '%s' "$out" | paste -sd '|' -)"
fi

expect "check_repo rejects a dangling skill reference" 1 python3 scripts/check_repo.py --root "$FIX/refs-bad"

# find-pi-session resolves paths and stays read-only.
find_session="skills/pi-tooling/find-pi-session/scripts/find_pi_session.py"
sess="$(mktemp -d)"
out="$(PI_SESSION_ID=fixture PI_SESSION_FILE="$sess/s.jsonl" python3 "$find_session")"
if [ "$out" = "$sess/s.files" ] && [ ! -e "$out" ]; then
  pass "find-pi-session resolves without creating"
else
  fail "find-pi-session resolves without creating" "find-pi-session resolve: $out"
fi

out="$(PI_SESSION_ID="fixture-$$" env -u PI_SESSION_FILE python3 "$find_session")"
if [ "$out" = "/tmp/pi/session/fixture-$$" ] && [ ! -e "$out" ]; then
  pass "find-pi-session handles ephemeral sessions"
else
  fail "find-pi-session handles ephemeral sessions" "find-pi-session ephemeral: $out"
fi

PI_SESSION_ID=fixture PI_SESSION_FILE="$sess/s.jsonl" python3 "$find_session" --create >/dev/null
if [ -d "$sess/s.files" ]; then
  pass "find-pi-session creates on request"
else
  fail "find-pi-session creates on request" "find-pi-session --create did nothing"
fi

expect "find-pi-session exits 2 outside pi" 2 env -u PI_SESSION_ID -u PI_SESSION_FILE python3 "$find_session"
rm -rf "$sess"

# The refactor machine reads and records the state of a refactor cycle in the
# session artifact directory it is pointed at.
machine="skills/coding/pablo-refactor/scripts/refactor_machine.py"
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" status 2>&1)"
status=$?
if [ "$status" -eq 0 ] && [ "$out" = "state: none" ]; then
  pass "refactor_machine status reports no machine in an empty directory"
else
  fail "refactor_machine status reports no machine in an empty directory" "refactor_machine status on an empty directory: exit $status, output $out"
fi

out="$(python3 "$machine" "$artifacts" status --json 2>&1)"
status=$?
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -q '"state": "none"'; then
  pass "refactor_machine status --json reports the state as JSON"
else
  fail "refactor_machine status --json reports the state as JSON" "refactor_machine status --json on an empty directory: exit $status, output $out"
fi

rm -rf "$artifacts"

corrupt="$(mktemp -d)"
printf 'not json\n' > "$corrupt/refactor-state.json"
out="$(python3 "$machine" "$corrupt" status 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: cannot parse the state file '; then
  pass "refactor_machine rejects a corrupt state file"
else
  fail "refactor_machine rejects a corrupt state file" "refactor_machine on a corrupt state file: exit $status, output $out"
fi
rm -rf "$corrupt"

# freeze seals the scope the caller names, and guards the cycle it starts.
conventions="$FIX/pablo-refactor/conventions.json"
diff_fixture="$FIX/pablo-refactor/diff.patch"
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" 2>&1)"
status=$?
want="$(sha256sum "$diff_fixture" | cut -d' ' -f1)"
sealed="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["sealed"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 0 ] && [ "$sealed" = "$want" ]; then
  pass "refactor_machine freeze seals the diff branch"
else
  fail "refactor_machine freeze seals the diff branch" "refactor_machine freeze on the diff branch: exit $status, sealed $sealed, want $want, output $out"
fi
rm -rf "$artifacts"

# A directory holds one cycle: the machine refuses to start a second one.
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-02 --diff-file "$diff_fixture" --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: a machine already exists in this directory (state: freeze)'; then
  pass "refactor_machine rejects a second machine in one directory"
else
  fail "refactor_machine rejects a second machine in one directory" "refactor_machine second freeze: exit $status, output $out"
fi
rm -rf "$artifacts"

# The selector is one branch: diff or area, never both.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" --granularity module --target src 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: the exclusion is violated: pass exactly one selector branch, diff or area'; then
  pass "refactor_machine rejects both selector branches in one invocation"
else
  fail "refactor_machine rejects both selector branches in one invocation" "refactor_machine exclusion: exit $status, output $out"
fi
rm -rf "$artifacts"

# conventions is consumed as it arrived: four facts, no more, no fewer.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$FIX/pablo-refactor/conventions-missing-fact.json" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: conventions is missing the fact: full_suite_command$'; then
  pass "refactor_machine names the conventions fact that is missing"
else
  fail "refactor_machine names the conventions fact that is missing" "refactor_machine conventions missing fact: exit $status, output $out"
fi
rm -rf "$artifacts"

# A conventions file that is not JSON is an environment failure, not a guard.
bad="$(mktemp -d)"
printf 'not json\n' > "$bad/conventions.json"
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$bad/conventions.json" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: invalid JSON in '; then
  pass "refactor_machine rejects an unreadable conventions document"
else
  fail "refactor_machine rejects an unreadable conventions document" "refactor_machine invalid conventions JSON: exit $status, output $out"
fi
rm -rf "$bad" "$artifacts"

# The area branch seals a manifest of the tracked files under the target.
repo="$(mktemp -d)"
mkdir -p "$repo/src/nested"
printf 'def a():\n    return 1\n' > "$repo/src/a.py"
printf 'def b():\n    return 2\n' > "$repo/src/nested/b.py"
git -C "$repo" init -q
git -C "$repo" add -A
git -C "$repo" -c user.name=t -c user.email=t -c commit.gpgsign=false commit -qm base
want="$( (cd "$repo" && git ls-files --full-name | LC_ALL=C sort | xargs sha256sum) | sha256sum | cut -d' ' -f1)"
artifacts="$(mktemp -d)"
out="$(cd "$repo" && python3 "$ROOT/$machine" "$artifacts" freeze --mode area --granularity module --target src --conventions "$conventions" 2>&1)"
status=$?
sealed="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["sealed"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 0 ] && [ "$sealed" = "$want" ]; then
  pass "refactor_machine freeze seals the area branch"
else
  fail "refactor_machine freeze seals the area branch" "refactor_machine freeze on the area branch: exit $status, sealed $sealed, want $want, output $out"
fi
rm -rf "$repo" "$artifacts"

# The area selector names something that exists on disk.
emptydir="$(mktemp -d)"
artifacts="$(mktemp -d)"
out="$(cd "$emptydir" && python3 "$ROOT/$machine" "$artifacts" freeze --mode area --granularity module --target nosuchdir --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: selector target does not exist: nosuchdir$'; then
  pass "refactor_machine rejects an area target that does not exist"
else
  fail "refactor_machine rejects an area target that does not exist" "refactor_machine missing area target: exit $status, output $out"
fi
rm -rf "$emptydir" "$artifacts"

# A function or class selector names a symbol, so it spells <path>:<symbol>.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode area --granularity function --target foo --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: a function selector is <path>:<symbol>, got: foo$'; then
  pass "refactor_machine rejects a function target without a symbol"
else
  fail "refactor_machine rejects a function target without a symbol" "refactor_machine function target shape: exit $status, output $out"
fi
rm -rf "$artifacts"

# detect seals the candidate block the caller hands it and moves the machine on.
candidates="$FIX/pablo-refactor/candidates.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$candidates" 2>&1)"
status=$?
want="$(sha256sum "$candidates" | cut -d' ' -f1)"
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
seal="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["candidates_seal"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 0 ] && [ "$state" = "detect" ] && [ "$seal" = "$want" ]; then
  pass "refactor_machine detect seals the candidate block"
else
  fail "refactor_machine detect seals the candidate block" "refactor_machine detect: exit $status, state $state, seal $seal, want $want, output $out"
fi
rm -rf "$artifacts"

# A candidate row is complete, and the guard names the row and the field it lacks.
bad_row="$FIX/pablo-refactor/candidates-bad-row.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$bad_row" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] is missing priority$'; then
  pass "refactor_machine names the candidate row and the field it lacks"
else
  fail "refactor_machine names the candidate row and the field it lacks" "refactor_machine incomplete candidate row: exit $status, output $out"
fi
rm -rf "$artifacts"

# One candidate id names one candidate.
duplicate="$FIX/pablo-refactor/candidates-duplicate-id.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$duplicate" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidate id RF-1 appears twice$'; then
  pass "refactor_machine rejects a repeated candidate id"
else
  fail "refactor_machine rejects a repeated candidate id" "refactor_machine duplicate candidate id: exit $status, output $out"
fi
rm -rf "$artifacts"

# detect is a transition out of freeze, and out of nothing else.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" detect --candidates "$candidates" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: illegal transition: detect runs only from freeze, the machine is in none$'; then
  pass "refactor_machine rejects detect without a machine to move on"
else
  fail "refactor_machine rejects detect without a machine to move on" "refactor_machine detect without a machine: exit $status, output $out"
fi
rm -rf "$artifacts"

# A detection that found nothing is still a detection.
empty="$FIX/pablo-refactor/candidates-empty.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$empty" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 0 ] && [ "$state" = "detect" ]; then
  pass "refactor_machine detect accepts an empty candidate block"
else
  fail "refactor_machine detect accepts an empty candidate block" "refactor_machine empty candidate block: exit $status, state $state, output $out"
fi
rm -rf "$artifacts"

# The candidate block is a list of rows, not a nested object.
not_a_list="$FIX/pablo-refactor/candidates-not-a-list.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$not_a_list" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: the candidate block is not a list$'; then
  pass "refactor_machine rejects a candidate block that is not a list"
else
  fail "refactor_machine rejects a candidate block that is not a list" "refactor_machine candidate block is not a list: exit $status, output $out"
fi
rm -rf "$artifacts"

# A candidate id has the shape RF-<n>.
bad_id="$FIX/pablo-refactor/candidates-bad-id.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$bad_id" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[0\] carries id CAND-1, which is not RF-<n>$'; then
  pass "refactor_machine rejects a candidate id outside RF-<n>"
else
  fail "refactor_machine rejects a candidate id outside RF-<n>" "refactor_machine candidate id shape: exit $status, output $out"
fi
rm -rf "$artifacts"

# A candidate priority is one of P1, P2 or P3.
bad_priority="$FIX/pablo-refactor/candidates-bad-priority.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$bad_priority" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] carries priority P4, which is not P1, P2 or P3$'; then
  pass "refactor_machine rejects a candidate priority outside P1, P2 and P3"
else
  fail "refactor_machine rejects a candidate priority outside P1, P2 and P3" "refactor_machine candidate priority: exit $status, output $out"
fi
rm -rf "$artifacts"

# A candidate category carries the refactor kind it names.
empty_category="$FIX/pablo-refactor/candidates-empty-category.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$empty_category" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] carries an empty category$'; then
  pass "refactor_machine rejects an empty candidate category"
else
  fail "refactor_machine rejects an empty candidate category" "refactor_machine empty candidate category: exit $status, output $out"
fi
rm -rf "$artifacts"

# A candidate evidence carries the place the refactor was seen.
empty_evidence="$FIX/pablo-refactor/candidates-empty-evidence.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$empty_evidence" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] carries an empty evidence$'; then
  pass "refactor_machine rejects empty candidate evidence"
else
  fail "refactor_machine rejects empty candidate evidence" "refactor_machine empty candidate evidence: exit $status, output $out"
fi
rm -rf "$artifacts"

# select records the partition the human drew over the sealed block, and plan
# closes the cycle on its exact coverage.
seeded() {
  python3 "$machine" "$1" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
  python3 "$machine" "$1" detect --candidates "$2" >/dev/null 2>&1
}

# Both halves of a partition, in the order they hold, from a document that is
# either the selection or the state file that recorded it.
halves() {
  python3 -c 'import json, sys; document = json.load(open(sys.argv[1])); document = document.get("selection", document); print(";".join(",".join(half) for half in (document["selected"], document["not_selected"])))' "$1"
}

selection="$FIX/pablo-refactor/selection.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" select --selection "$selection" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
recorded="$(halves "$artifacts/refactor-state.json" 2>/dev/null)"
want="$(halves "$selection")"
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: select ok; state: select; selected: 2; not selected: 1$' && [ "$state" = "select" ] && [ "$recorded" = "$want" ]; then
  pass "refactor_machine select records the partition it was handed"
else
  fail "refactor_machine select records the partition it was handed" "refactor_machine select: exit $status, state $state, recorded $recorded, want $want, output $out"
fi
rm -rf "$artifacts"

# The partition is exact: every sealed candidate sits in one of the two halves.
incomplete="$FIX/pablo-refactor/selection-incomplete.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" select --selection "$incomplete" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: the partition is incomplete: RF-2 is in neither half$' && [ "$state" = "detect" ]; then
  pass "refactor_machine rejects a partition that leaves a candidate out"
else
  fail "refactor_machine rejects a partition that leaves a candidate out" "refactor_machine incomplete partition: exit $status, state $state, output $out"
fi
rm -rf "$artifacts"

# The partition names the sealed block and nothing else.
unknown="$FIX/pablo-refactor/selection-unknown-id.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" select --selection "$unknown" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: the selection names RF-9, which is not in the sealed block$'; then
  pass "refactor_machine rejects a selection that names an unsealed id"
else
  fail "refactor_machine rejects a selection that names an unsealed id" "refactor_machine unsealed selection id: exit $status, output $out"
fi
rm -rf "$artifacts"

# The two halves do not overlap: one candidate sits in one half.
both="$FIX/pablo-refactor/selection-both-halves.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" select --selection "$both" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: RF-2 appears in both halves of the partition$'; then
  pass "refactor_machine rejects a candidate that sits in both halves"
else
  fail "refactor_machine rejects a candidate that sits in both halves" "refactor_machine overlapping halves: exit $status, output $out"
fi
rm -rf "$artifacts"

# select is a transition out of detect, and out of a revised select.
frozen="$(mktemp -d)"
python3 "$machine" "$frozen" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$frozen" select --selection "$selection" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: illegal transition: select runs only from detect or select, the machine is in freeze$'; then
  pass "refactor_machine rejects select on a frozen machine"
else
  fail "refactor_machine rejects select on a frozen machine" "refactor_machine select on a frozen machine: exit $status, output $out"
fi
rm -rf "$frozen"

# A reviewed partition replaces the recorded one over the same sealed block.
revised="$FIX/pablo-refactor/selection-revised.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" select --selection "$revised" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
recorded="$(halves "$artifacts/refactor-state.json" 2>/dev/null)"
want="$(halves "$revised")"
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: select ok; state: select; selected: 1; not selected: 2$' && [ "$state" = "select" ] && [ "$recorded" = "$want" ]; then
  pass "refactor_machine replaces a recorded partition without a new cycle"
else
  fail "refactor_machine replaces a recorded partition without a new cycle" "refactor_machine re-registered partition: exit $status, state $state, recorded $recorded, want $want, output $out"
fi
rm -rf "$artifacts"

# Selecting nothing is a partition: every candidate is deferred.
none_selected="$FIX/pablo-refactor/selection-none.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" select --selection "$none_selected" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
recorded="$(halves "$artifacts/refactor-state.json" 2>/dev/null)"
want="$(halves "$none_selected")"
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: select ok; state: select; selected: 0; not selected: 3$' && [ "$state" = "select" ] && [ "$recorded" = "$want" ]; then
  pass "refactor_machine accepts a partition that selects nothing"
else
  fail "refactor_machine accepts a partition that selects nothing" "refactor_machine empty selection: exit $status, state $state, recorded $recorded, want $want, output $out"
fi
rm -rf "$artifacts"

# plan closes the cycle once every selected candidate carries a disposition.
dispositions="$FIX/pablo-refactor/dispositions.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$dispositions" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
rows="$(python3 -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1]))["dispositions"], sort_keys=True))' "$artifacts/refactor-state.json" 2>/dev/null)"
want_rows="$(python3 -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1])), sort_keys=True))' "$dispositions")"
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: plan ok; state: plan; dispositions: 2; coverage: exact$' && [ "$state" = "plan" ] && [ "$rows" = "$want_rows" ]; then
  pass "refactor_machine plan records the dispositions of the selection"
else
  fail "refactor_machine plan records the dispositions of the selection" "refactor_machine plan: exit $status, state $state, rows $rows, want $want_rows, output $out"
fi
rm -rf "$artifacts"

# plan runs from a registered selection, not from a block that has none.
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" plan --dispositions "$dispositions" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: illegal transition: plan runs only from select, the machine is in detect; a registered selection is required before plan$' && [ "$state" = "detect" ]; then
  pass "refactor_machine rejects plan before a selection is recorded"
else
  fail "refactor_machine rejects plan before a selection is recorded" "refactor_machine plan without a selection: exit $status, state $state, output $out"
fi
rm -rf "$artifacts"

# Coverage is exact: every selected candidate carries a row.
missing_row="$FIX/pablo-refactor/dispositions-missing-row.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$missing_row" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: coverage mismatch: RF-2 has no disposition row$' && [ "$state" = "select" ]; then
  pass "refactor_machine rejects a selected candidate without a disposition row"
else
  fail "refactor_machine rejects a selected candidate without a disposition row" "refactor_machine selected candidate without a row: exit $status, state $state, output $out"
fi
rm -rf "$artifacts"

# Coverage is exact the other way too: no row for a candidate left out.
unselected_row="$FIX/pablo-refactor/dispositions-unselected-row.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$unselected_row" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: coverage mismatch: RF-3 is not a selected candidate$'; then
  pass "refactor_machine rejects a row for a candidate the selection left out"
else
  fail "refactor_machine rejects a row for a candidate the selection left out" "refactor_machine row for an unselected candidate: exit $status, output $out"
fi
rm -rf "$artifacts"

# A disposition row carries the priority the sealed block gave the candidate.
bad_priority="$FIX/pablo-refactor/dispositions-bad-priority.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$bad_priority" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: coverage mismatch: RF-1 carries priority P2, the sealed block says P1$'; then
  pass "refactor_machine rejects a disposition row that contradicts the sealed priority"
else
  fail "refactor_machine rejects a disposition row that contradicts the sealed priority" "refactor_machine contradictory priority: exit $status, output $out"
fi
rm -rf "$artifacts"

# A disposition row carries the category the sealed block gave the candidate.
bad_category="$FIX/pablo-refactor/dispositions-bad-category.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$bad_category" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: coverage mismatch: RF-1 carries category naming, the sealed block says duplication$'; then
  pass "refactor_machine rejects a disposition row that contradicts the sealed category"
else
  fail "refactor_machine rejects a disposition row that contradicts the sealed category" "refactor_machine contradictory category: exit $status, output $out"
fi
rm -rf "$artifacts"

# A disposition is one of the two words the cycle knows.
bad_disposition="$FIX/pablo-refactor/dispositions-bad-disposition.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$bad_disposition" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: disposition for RF-1 is neither dispatched nor deferred$'; then
  pass "refactor_machine rejects a disposition outside dispatched and deferred"
else
  fail "refactor_machine rejects a disposition outside dispatched and deferred" "refactor_machine unknown disposition: exit $status, output $out"
fi
rm -rf "$artifacts"

# plan is terminal: nothing follows it on the same block.
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
python3 "$machine" "$artifacts" plan --dispositions "$dispositions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$dispositions" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: illegal transition: plan runs only from select, the machine is in plan$' && [ "$state" = "plan" ]; then
  pass "refactor_machine rejects a transition after plan"
else
  fail "refactor_machine rejects a transition after plan" "refactor_machine transition after plan: exit $status, state $state, output $out"
fi
rm -rf "$artifacts"

# A whole cycle on one area: freeze, detect, select and plan all accept.
repo="$(mktemp -d)"
mkdir -p "$repo/src"
printf 'def a():\n    return 1\n' > "$repo/src/a.py"
git -C "$repo" init -q
git -C "$repo" add -A
git -C "$repo" -c user.name=t -c user.email=t -c commit.gpgsign=false commit -qm base
artifacts="$(mktemp -d)"
codes=""
cycle_step() {
  (cd "$repo" && python3 "$ROOT/$machine" "$artifacts" "$@") >/dev/null 2>&1
  codes="$codes$?"
}
cycle_step freeze --mode area --granularity module --target src --conventions "$conventions"
cycle_step detect --candidates "$candidates"
cycle_step select --selection "$selection"
cycle_step plan --dispositions "$dispositions"
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
rows="$(python3 -c 'import json, sys; print(len(json.load(open(sys.argv[1]))["dispositions"]))' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$codes" = "0000" ] && [ "$state" = "plan" ] && [ "$rows" = "2" ]; then
  pass "refactor_machine runs a whole cycle on one area"
else
  fail "refactor_machine runs a whole cycle on one area" "refactor_machine full cycle: exit codes $codes, state $state, rows $rows"
fi
rm -rf "$repo" "$artifacts"

# A detection that found nothing closes with an empty selection and manifest.
empty_selection="$FIX/pablo-refactor/selection-empty.json"
empty_dispositions="$FIX/pablo-refactor/dispositions-empty.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$empty"
select_out="$(python3 "$machine" "$artifacts" select --selection "$empty_selection" 2>&1)"
select_status=$?
plan_out="$(python3 "$machine" "$artifacts" plan --dispositions "$empty_dispositions" 2>&1)"
plan_status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$select_status" -eq 0 ] && printf '%s\n' "$select_out" | grep -q '^refactor-machine: select ok; state: select; selected: 0; not selected: 0$' && [ "$plan_status" -eq 0 ] && printf '%s\n' "$plan_out" | grep -q '^refactor-machine: plan ok; state: plan; dispositions: 0; coverage: exact$' && [ "$state" = "plan" ]; then
  pass "refactor_machine closes a cycle that found nothing"
else
  fail "refactor_machine closes a cycle that found nothing" "refactor_machine empty cycle: exit codes $select_status/$plan_status, state $state, output $select_out / $plan_out"
fi
rm -rf "$artifacts"

# A refused transition leaves the state file as it was: exit 1, the reason it
# gives, and a state file identical byte for byte.
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
before="$(sha256sum "$artifacts/refactor-state.json" | cut -d' ' -f1)"
out="$(python3 "$machine" "$artifacts" detect --candidates "$candidates" 2>&1)"
status=$?
after="$(sha256sum "$artifacts/refactor-state.json" | cut -d' ' -f1)"
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qx -F 'refactor-machine: illegal transition: detect runs only from freeze, the machine is in detect' && [ "$before" = "$after" ] && [ "$state" = "detect" ]; then
  pass "refactor_machine leaves the state untouched when detect is refused"
else
  fail "refactor_machine leaves the state untouched when detect is refused" "refactor_machine refused detect: exit $status, before $before, after $after, state $state, output $out"
fi
rm -rf "$artifacts"

# An input the machine cannot read is an environment failure, not a guard.
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
missing="$artifacts/nosuch-selection.json"
out="$(python3 "$machine" "$artifacts" select --selection "$missing" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -qx -F "refactor-machine: cannot read $missing"; then
  pass "refactor_machine rejects a selection it cannot read"
else
  fail "refactor_machine rejects a selection it cannot read" "refactor_machine unreadable selection: exit $status, output $out"
fi
rm -rf "$artifacts"

# A dispositions document that is not JSON fails the environment the same way.
garbage="$(mktemp -d)"
printf 'not json\n' > "$garbage/dispositions.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
python3 "$machine" "$artifacts" select --selection "$selection" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" plan --dispositions "$garbage/dispositions.json" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -qx -F "refactor-machine: invalid JSON in $garbage/dispositions.json"; then
  pass "refactor_machine rejects a dispositions document that is not JSON"
else
  fail "refactor_machine rejects a dispositions document that is not JSON" "refactor_machine invalid dispositions JSON: exit $status, output $out"
fi
rm -rf "$garbage" "$artifacts"

# Either selector branch names its own flags, and a branch that arrives without
# them is refused before the conventions document is read.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qx -F 'refactor-machine: the diff branch is --diff-spec <spec> --diff-file <path>'; then
  pass "refactor_machine rejects a diff branch without its flags"
else
  fail "refactor_machine rejects a diff branch without its flags" "refactor_machine diff branch without its flags: exit $status, output $out"
fi
rm -rf "$artifacts"

artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode area --granularity module --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qx -F 'refactor-machine: the area branch is --granularity <granularity> --target <target>'; then
  pass "refactor_machine rejects an area branch without its target"
else
  fail "refactor_machine rejects an area branch without its target" "refactor_machine area branch without its target: exit $status, output $out"
fi
rm -rf "$artifacts"

# pablo-code-review prepare: a git range target.
code_review="$ROOT/skills/coding/pablo-code-review/scripts/code_review.py"
pr_field() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$@" 2>/dev/null; }
# pr_path <file>: the absolute path of a file, as the script resolves its own path in the dispatch it writes.
pr_path() { python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1"; }
# pr_scratch <work name>: the scratch dir of one round, under the cache root of the temp dir the case runs in.
pr_scratch() { python3 -c 'import sys, tempfile; print(tempfile.gettempdir() + "/pablo-code-review/scratch/" + sys.argv[1])' "$1"; }
pr_report() {
  local label="$1" ok="$2" detail="$3"
  want "$label" || return 0
  if [ "$ok" -eq 1 ]; then
    echo "ok   $label"
    passed=$((passed + 1))
  else
    echo "FAIL $label: $detail"
    failed=$((failed + 1))
  fi
}
pr_commit() {
  GIT_AUTHOR_DATE="2024-01-01T00:00:00Z" GIT_COMMITTER_DATE="2024-01-01T00:00:00Z" \
    git -C "$1" -c user.name=t -c user.email=t -c commit.gpgsign=false commit -qm "$2"
}

pr_root="$(cd "$(mktemp -d)" && pwd -P)"
pr_repo="$pr_root/widget"
mkdir -p "$pr_repo/src"
git -C "$pr_repo" init -q
git -C "$pr_repo" symbolic-ref HEAD refs/heads/main
printf 'export const a = 1;\n' > "$pr_repo/src/a.ts"
git -C "$pr_repo" add -A
pr_commit "$pr_repo" base
git -C "$pr_repo" checkout -q -b feature
printf 'export const a = 2;\n' > "$pr_repo/src/a.ts"
git -C "$pr_repo" add -A
pr_commit "$pr_repo" change

pr_out="$pr_root/out"
mkdir "$pr_out"
pr_work="$pr_out/widget-main..feature-r1.work"
out="$(cd "$pr_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_out" 2>&1)"
status=$?
sealed="$(pr_field "$pr_work/manifest.json" sealed)"
want="$(sha256sum "$pr_work/diff.patch" 2>/dev/null | cut -d' ' -f1)"
pr_report "pablo-code-review prepare: seals the range diff it writes" \
  "$([ "$status" -eq 0 ] && [ -n "$want" ] && [ "$sealed" = "$want" ] && echo 1 || echo 0)" \
  "exit $status, sealed '$sealed', want '$want', output $out"

pr_tree="$(git -C "$pr_repo" rev-parse --show-toplevel)"
pr_script="$(pr_path "$code_review")"
pr_round_scratch="$(pr_scratch widget-main..feature-r1.work)"

# Without --out-dir the round lands in the default one, and the line says where.
out="$(cd "$pr_repo" && env -u PI_SESSION_FILE -u PI_SESSION_ID python3 "$code_review" prepare main..feature 2> "$pr_root/default.err")"
status=$?
pr_report "pablo-code-review prepare: a defaulted out-dir is named before the round is built" \
  "$([ "$status" -eq 0 ] && [ "$out" = "code-review: prepared r1; work: $pr_repo/.code-review/widget-main..feature-r1.work" ] && grep -qxF "code-review: default out-dir $pr_repo/.code-review" "$pr_root/default.err" && echo 1 || echo 0)" \
  "exit $status, stdout '$out', stderr '$(cat "$pr_root/default.err")'"
ok=1
for agent in code-reviewer code-qa; do
  printf 'diff: %s/diff.patch\nrepo: %s\nvalidate: python3 %s parse --agent %s %s/%s.md\n' \
    "$pr_work" "$pr_tree" "$pr_script" "$agent" "$pr_round_scratch" "$agent" > "$pr_root/want-$agent.txt"
  cmp -s "$pr_root/want-$agent.txt" "$pr_work/dispatch/$agent.txt" || ok=0
done
pr_report "pablo-code-review prepare: code-reviewer and code-qa get the diff, the tree and their validate command" "$ok" \
  "dispatch files '$(cat "$pr_work/dispatch/code-reviewer.txt" "$pr_work/dispatch/code-qa.txt" 2>&1 | tr '\n' '|')', want '$(cat "$pr_root/want-code-reviewer.txt" "$pr_root/want-code-qa.txt" 2>&1 | tr '\n' '|' )'"

# The third reporting agent gets the same lines as the other two and no suite: line, because it discovers the
# suite command from the project's own manifest.
printf 'diff: %s/diff.patch\nrepo: %s\nvalidate: python3 %s parse --agent tests-reviewer %s/tests-reviewer.md\n' \
  "$pr_work" "$pr_tree" "$pr_script" "$pr_round_scratch" > "$pr_root/want-tests-reviewer.txt"
ok=1
cmp -s "$pr_root/want-tests-reviewer.txt" "$pr_work/dispatch/tests-reviewer.txt" || ok=0
pr_report "pablo-code-review prepare: the tests-reviewer dispatch carries the diff, the tree and its validate command" "$ok" \
  "got '$(cat "$pr_work/dispatch/tests-reviewer.txt" 2>&1 | tr '\n' '|')', want '$(cat "$pr_root/want-tests-reviewer.txt" 2>&1 | tr '\n' '|')'"

# The round's manifest names the agents it dispatched, in AGENTS order, so collect demands their three reports.
got="$(python3 -c 'import json, sys; print(",".join(json.load(open(sys.argv[1]))["agents"]))' "$pr_work/manifest.json" 2>/dev/null)"
pr_report "pablo-code-review prepare: the manifest names the three agents the round dispatched" \
  "$([ "$got" = 'code-reviewer,code-qa,tests-reviewer' ] && echo 1 || echo 0)" \
  "agents '$got', want 'code-reviewer,code-qa,tests-reviewer'"

# The round dispatches the three reporting agents and no fourth: refactor-planner has no dispatch file any more.
got="$(ls "$pr_work/dispatch" 2>/dev/null | paste -sd, -)"
pr_report "pablo-code-review prepare: the round writes one dispatch file per reporting agent and none for refactor-planner" \
  "$([ "$got" = 'code-qa.txt,code-reviewer.txt,tests-reviewer.txt' ] && [ ! -e "$pr_work/dispatch/refactor-planner.txt" ] && echo 1 || echo 0)" \
  "dispatch holds '$got', want 'code-qa.txt,code-reviewer.txt,tests-reviewer.txt'"

# The manifest keeps its schema and loses the two keys the detection dispatch and its count fed.
got="$(python3 -c 'import json, sys; print(",".join(sorted(k for k in json.load(open(sys.argv[1])) if k in ("references", "detect_files"))))' "$pr_work/manifest.json" 2>/dev/null)"
pr_report "pablo-code-review prepare: the manifest carries no references key and no detect_files count" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "manifest carries '$got'"

# A range whose local HEAD is not the reviewed head: the three dispatch files name both heads, once.
git -C "$pr_repo" checkout -q main
pr_stale_out="$pr_root/stale-out"
mkdir "$pr_stale_out"
pr_reviewed="$(git -C "$pr_repo" rev-parse feature)"
pr_local="$(git -C "$pr_repo" rev-parse main)"
out="$(cd "$pr_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_stale_out" 2> "$pr_root/stale.err")"
status=$?
pr_stale_work="$pr_stale_out/widget-main..feature-r1.work"
heads="reviewed head ${pr_reviewed:0:7}, tree ${pr_local:0:7}"
warning="code-review: warning: working tree is at ${pr_local:0:7}, not the reviewed head ${pr_reviewed:0:7}"
ok=1
[ "$status" -eq 0 ] || ok=0
[ "$(cat "$pr_root/stale.err")" = "$warning" ] || ok=0
[ "$(wc -l < "$pr_root/stale.err")" -eq 1 ] || ok=0
for agent in code-reviewer code-qa tests-reviewer; do
  [ "$(grep -cF -- "$heads" "$pr_stale_work/dispatch/$agent.txt" 2>/dev/null)" = 1 ] || ok=0
done
[ "$(ls "$pr_stale_work/dispatch" 2>/dev/null | paste -sd, -)" = 'code-qa.txt,code-reviewer.txt,tests-reviewer.txt' ] || ok=0
[ "$(pr_field "$pr_stale_work/manifest.json" worktree_head)" = "$pr_local" ] || ok=0
[ "$(pr_field "$pr_stale_work/manifest.json" head_sha)" = "$pr_reviewed" ] || ok=0
pr_report "pablo-code-review prepare: a range whose local head is not the reviewed head names both heads in the three dispatch files" "$ok" \
  "exit $status, stderr '$(cat "$pr_root/stale.err" 2>/dev/null)', dispatch '$(cat "$pr_stale_work"/dispatch/*.txt 2>&1 | tr '\n' '|')', want '$heads', worktree_head '$(pr_field "$pr_stale_work/manifest.json" worktree_head)', head_sha '$(pr_field "$pr_stale_work/manifest.json" head_sha)'"
git -C "$pr_repo" checkout -q feature

pr_empty="$pr_root/empty"
mkdir "$pr_empty"
out="$(cd "$pr_repo" && python3 "$code_review" prepare feature..feature --out-dir "$pr_empty" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: an empty range writes nothing" \
  "$([ "$status" -eq 3 ] && [ "$out" = "No changes to review." ] && [ -z "$(ls -A "$pr_empty")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_empty")'"

pr_refused="$pr_root/refused"
mkdir "$pr_refused"
out="$(cd "$pr_repo" && python3 "$code_review" prepare nosuchref..feature --out-dir "$pr_refused" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: an unresolvable target is refused" \
  "$([ "$status" -eq 2 ] && [[ "$out" == "code-review: not a pull request URL or a resolvable git range"* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_noflag="$pr_root/noflag-out"
mkdir "$pr_noflag"
out="$(cd "$pr_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_noflag" --references "$pr_root/noflag-refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: --references is not a flag of prepare" \
  "$([ "$status" -eq 2 ] && [[ "$out" == *"unrecognized arguments: --references"* ]] && [ -z "$(ls -A "$pr_noflag")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_noflag")'"

pr_nonascii="$pr_root/cafe"
mkdir -p "$pr_nonascii/src" "$pr_root/cafe-out"
git -C "$pr_nonascii" init -q
git -C "$pr_nonascii" symbolic-ref HEAD refs/heads/main
printf 'export const a = 1;\n' > "$pr_nonascii/src/café.ts"
git -C "$pr_nonascii" add -A
pr_commit "$pr_nonascii" base
git -C "$pr_nonascii" checkout -q -b feature
printf 'export const a = 2;\n' > "$pr_nonascii/src/café.ts"
git -C "$pr_nonascii" add -A
pr_commit "$pr_nonascii" change
out="$(cd "$pr_nonascii" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/cafe-out" 2>&1)"
status=$?
got="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["files"][0]["path"])' \
  "$pr_root/cafe-out/cafe-main..feature-r1.work/manifest.json" 2>/dev/null)"
pr_report "pablo-code-review prepare: a non-ASCII path reaches the manifest" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'src/café.ts' ] && echo 1 || echo 0)" \
  "exit $status, files[0].path '$got', output $out"

pr_head_repo="$pr_root/nonascii-head"
pr_head_out="$pr_root/nonascii-head-out"
mkdir -p "$pr_head_repo" "$pr_head_out"
git -C "$pr_head_repo" init -q
git -C "$pr_head_repo" symbolic-ref HEAD refs/heads/main
printf 'base\n' > "$pr_head_repo/café.ts"
git -C "$pr_head_repo" add -A
pr_commit "$pr_head_repo" base
git -C "$pr_head_repo" checkout -q -b feature
printf 'change\n' > "$pr_head_repo/café.ts"
git -C "$pr_head_repo" add -A
pr_commit "$pr_head_repo" change
out="$(cd "$pr_head_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_head_out" 2>&1)"
status=$?
head_line="$(grep -m1 '^diff --git ' "$pr_head_out/nonascii-head-main..feature-r1.work/diff.patch" 2>/dev/null)"
pr_report "pablo-code-review prepare: the range diff names a non-ASCII path without octal escapes" \
  "$([ "$status" -eq 0 ] && [ "$head_line" = 'diff --git a/café.ts b/café.ts' ] && echo 1 || echo 0)" \
  "exit $status, header '$head_line', output '$out'"

# pr_outside is a directory that is not a repository: a range needs --repo from there.
pr_outside="$pr_root/outside"
mkdir -p "$pr_outside" "$pr_root/outside-out"
out="$(cd "$pr_outside" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/outside-out" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a range from outside a repository and without --repo is refused" \
  "$([ "$status" -eq 2 ] && [ "$out" = 'code-review: no repository for a range target: pass --repo DIR or run prepare inside the repository' ] && [ -z "$(ls -A "$pr_root/outside-out")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_root/outside-out")'"

git -C "$pr_repo" diff main..feature > "$pr_root/range-want.patch"
pr_repo_head="$(git -C "$pr_repo" rev-parse HEAD)"
mkdir "$pr_root/repo-out"
out="$(cd "$pr_outside" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/repo-out" --repo "$pr_repo" 2>&1)"
status=$?
pr_repo_work="$pr_root/repo-out/widget-main..feature-r1.work"
ok=1
cmp -s "$pr_repo_work/diff.patch" "$pr_root/range-want.patch" || ok=0
[ "$(pr_field "$pr_repo_work/manifest.json" worktree_head)" = "$pr_repo_head" ] || ok=0
pr_report "pablo-code-review prepare: --repo runs the range in the repository it names" \
  "$([ "$status" -eq 0 ] && [ "$ok" -eq 1 ] && echo 1 || echo 0)" \
  "exit $status, work dir holds '$(ls -A "$pr_repo_work" 2>&1)' and '$(ls -A "$pr_root/repo-out" 2>&1)', worktree_head '$(pr_field "$pr_repo_work/manifest.json" worktree_head)', want '$pr_repo_head', output '$out'"

mkdir "$pr_root/bad-repo-out"
out="$(cd "$pr_outside" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/bad-repo-out" --repo "$pr_outside" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: --repo on a directory that is not a repository is refused" \
  "$([ "$status" -eq 2 ] && [ "$out" = "code-review: the --repo directory is not a git repository: $pr_outside" ] && [ -z "$(ls -A "$pr_root/bad-repo-out")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_root/bad-repo-out")'"

mkdir "$pr_root/repo-pr-out"
out="$(cd "$pr_repo" && env PATH="$FIX/pablo-code-review/gh/bin:$PATH" python3 "$code_review" prepare 'https://git.example.test/acme/widget/pull/12' --out-dir "$pr_root/repo-pr-out" --repo "$pr_repo" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: --repo is refused for a pull request" \
  "$([ "$status" -eq 2 ] && [ "$out" = 'code-review: --repo is for a range target; a pull request is reviewed from its own temporary clone' ] && [ -z "$(ls -A "$pr_root/repo-pr-out")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_root/repo-pr-out")'"
# prepare stores the web URL of a range target from the origin remote.
pr_at=@
pr_wb_prepare() {
  local name="$1" remote="$2" dir="$pr_root/wb-$1"
  cp -R "$pr_repo" "$dir"
  rm -rf "$dir/.code-review"
  [ -n "$remote" ] && git -C "$dir" remote add origin "$remote"
  (cd "$dir" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/wb-$1-out" > /dev/null 2>&1)
  python3 -c 'import glob, json, sys; m = json.load(open(glob.glob(sys.argv[1] + "/*.work/manifest.json")[0])); print(m["web_base"])' "$pr_root/wb-$1-out" 2>/dev/null
}
pr_report "pablo-code-review prepare: an ssh origin is stored as the https web URL" \
  "$([ "$(pr_wb_prepare ssh "git$pr_at"'git.example.test:acme/widget.git')" = 'https://git.example.test/acme/widget' ] && echo 1 || echo 0)" "web_base wrong"
pr_report "pablo-code-review prepare: an https origin is stored without .git and without credentials" \
  "$([ "$(pr_wb_prepare https 'https://bot:secret'"$pr_at"'git.example.test/acme/widget.git')" = 'https://git.example.test/acme/widget' ] && ! grep -rq secret "$pr_root/wb-https-out" && echo 1 || echo 0)" "web_base wrong or credentials stored"
pr_report "pablo-code-review prepare: a repository with no origin stores no web_base and prepare still succeeds" \
  "$([ "$(pr_wb_prepare none '')" = 'None' ] && echo 1 || echo 0)" "web_base wrong"

rm -rf "$pr_root"

# pablo-code-review parse: the code-qa report.
pr_qa="$FIX/pablo-code-review/reports/code-qa"
pr_parse_root="$(cd "$(mktemp -d)" && pwd -P)"
# pr_record <parsed.json> <key> <field>: the field of one record, as sorted JSON.
pr_record() {
  python3 -c 'import json, sys
doc = json.load(open(sys.argv[1]))
found = [r for r in doc["records"] if r["key"] == sys.argv[2]]
print(json.dumps(found[0][sys.argv[3]], sort_keys=True) if found else "missing")' "$@" 2>/dev/null
}

out="$(python3 "$code_review" parse --agent code-qa "$pr_qa/valid.md" 2>"$pr_parse_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_parse_root/valid.json"
keys="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(sys.stdin)["records"]))' < "$pr_parse_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: one record per finding, gap and question" \
  "$([ "$status" -eq 0 ] && [ "$keys" = "qa.F1,qa.F2,qa.F3,qa.C1,qa.C3,qa.Q1,qa.Q2" ] && echo 1 || echo 0)" \
  "exit $status, keys '$keys', stderr $(cat "$pr_parse_root/stderr")"

want='an order with subtotal 20.00 and a 25.00 discount code reaches applyDiscount; the subtraction is not clamped, so total = -5.00 and checkout() refunds the customer 5.00 on a new order.'
got="$(python3 -c 'import json, sys
record = [r for r in json.load(open(sys.argv[1]))["records"] if r["key"] == "qa.F1"][0]
print(dict(record["fields"]).get("Failure scenario", "missing"))' "$pr_parse_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: wrapped label lines join" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(pr_record "$pr_parse_root/valid.json" qa.F1 locations)"
pr_report "pablo-code-review parse code-qa: a range keeps both ends" \
  "$([ "$got" = '[{"end": 14, "path": "src/order.ts", "start": 10}]' ] && echo 1 || echo 0)" \
  "got '$got'"

wrapped="$pr_qa/invalid-wrapped-header.md"
out="$(python3 "$code_review" parse --agent code-qa "$wrapped" 2>&1)"
status=$?
pr_report "pablo-code-review parse code-qa: a wrapped header is rejected" \
  "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $wrapped:16: "* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

contradicted="$pr_qa/invalid-verdict.md"
out="$(python3 "$code_review" parse --agent code-qa "$contradicted" 2>&1)"
status=$?
pr_report "pablo-code-review parse code-qa: a verdict contradicting the findings is rejected" \
  "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $contradicted:35: "* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

shaped="$pr_qa/invalid-coverage.md"
out="$(python3 "$code_review" parse --agent code-qa "$shaped" 2>&1)"
status=$?
pr_report "pablo-code-review parse code-qa: the old coverage shape is rejected" \
  "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $shaped:27: "* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

declined="$pr_qa/diff-unavailable.md"
out="$(python3 "$code_review" parse --agent code-qa "$declined" 2>"$pr_parse_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: DIFF_UNAVAILABLE is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = diff_unavailable ] && [ "$(cat "$pr_parse_root/stderr")" = "code-review: code-qa did not review: DIFF_UNAVAILABLE: /work/missing.patch" ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_parse_root/stderr")"

empty="$pr_qa/valid-empty.md"
out="$(python3 "$code_review" parse --agent code-qa "$empty" 2>&1)"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys
records = json.load(sys.stdin)["records"]
print(len(records), records[0]["key"], records[0]["severity"], records[0]["title"])' 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: an empty review with no suite gives one FYI" \
  "$([ "$status" -eq 0 ] && [ "$got" = '1 qa.C1 FYI No integration suite (searched: **/*.test.ts and **/*.spec.ts in this repository)' ] && echo 1 || echo 0)" \
  "exit $status, got '$got'"

# pr_field_is <agent> <fixture> <root> <label> <record key> <field> <expected> <python edit of the text t>: the edited report parses and the field equals <expected>.
pr_field_is() {
  local agent="$1" fixture="$2" root="$3" label="$4" key="$5" field="$6" expected="$7" edit="$8" file out status got
  want "pablo-code-review parse $agent: $label" || return 0
  file="$root/variant.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$fixture" "$file" "$edit"
  out="$(python3 "$code_review" parse --agent "$agent" "$file" 2>"$root/stderr")"
  status=$?
  got="$(printf '%s\n' "$out" | python3 -c 'import json, sys
record = [r for r in json.load(sys.stdin)["records"] if r["key"] == sys.argv[1]][0]
print(dict(record["fields"]).get(sys.argv[2], "missing"))' "$key" "$field" 2>/dev/null)"
  pr_report "pablo-code-review parse $agent: $label" \
    "$([ "$status" -eq 0 ] && [ "$got" = "$expected" ] && echo 1 || echo 0)" \
    "exit $status, got '$got', stderr $(cat "$root/stderr")"
}

# pr_qa_rejects <label> <fragment> <fixture> <python edit of the text t>: the edited report exits 1 with the rule named.
pr_qa_rejects() {
  local label="$1" fragment="$2" fixture="$3" edit="$4" file out status
  want "pablo-code-review parse code-qa: $label" || return 0
  file="$pr_parse_root/variant.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_qa/$fixture" "$file" "$edit"
  out="$(python3 "$code_review" parse --agent code-qa "$file" 2>&1)"
  status=$?
  pr_report "pablo-code-review parse code-qa: $label" \
    "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $file:"[0-9]*": "*"$fragment"* ]] && echo 1 || echo 0)" \
    "exit $status, output '$out'"
}

pr_qa_rejects "severity that is not non-increasing is rejected" "most severe" valid.md \
  't = t.replace("1. [BLOCK]", "1. [LOW]")'
pr_qa_rejects "finding numbering other than 1..n is rejected" "numbered 1..n" valid.md \
  't = t.replace("2. [BLOCK]", "3. [BLOCK]")'
pr_qa_rejects "a missing mandatory label is rejected" "lacks Premises" valid.md \
  't = "".join(line for line in t.splitlines(True) if not line.startswith("   Premises: src/order.ts"))'
pr_qa_rejects "an invalid Lens value is rejected" "Lens is one of" valid.md \
  't = t.replace("Lens: data", "Lens: gravity")'
pr_qa_rejects "a backwards range is rejected" "ends before it starts" valid.md \
  't = t.replace("1. [BLOCK] src/order.ts:10-14:", "1. [BLOCK] src/order.ts:14-10:")'
pr_qa_rejects "a missing Integration Coverage section is rejected" "expected the heading" valid.md \
  'a = t.index("### Integration Coverage"); t = t[:a] + t[t.index("### Open Questions"):]'
pr_qa_rejects "no integration suite with COVERED is rejected" "takes only NOT COVERED" valid.md \
  't = t.replace("- src/pay.ts:30: COVERED", "- (no integration suite): COVERED")'

qa_dotted="$pr_parse_root/punctuated.md"
python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_qa/valid.md" "$qa_dotted" \
  't = t.replace("the discount above the subtotal is not)\n", "the discount above the subtotal is not).\n")'
out="$(python3 "$code_review" parse --agent code-qa "$qa_dotted" 2>"$pr_parse_root/stderr")"
status=$?
dotted_line="$(grep '^- src/order.ts:10: ' "$qa_dotted")"
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys
records = json.load(sys.stdin)["records"]
print(",".join(r["key"] for r in records) + " | " + [r for r in records if r["key"] == "qa.C1"][0]["title"])' 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: a coverage line ending in a period is accepted" \
  "$([ "$status" -eq 0 ] && [ "$dotted_line" = '- src/order.ts:10: PARTIAL (checkout with a discount code is tested, the discount above the subtotal is not).' ] && [ "$got" = 'qa.F1,qa.F2,qa.F3,qa.C1,qa.C3,qa.Q1,qa.Q2 | checkout with a discount code is tested, the discount above the subtotal is not' ] && echo 1 || echo 0)" \
  "exit $status, coverage line '$dotted_line', got '$got', stderr $(cat "$pr_parse_root/stderr")"

qa_words="$pr_parse_root/prose.md"
python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_qa/valid.md" "$qa_words" \
  't = t.replace("the discount above the subtotal is not)\n", "the discount above the subtotal is not) more words\n")'
out="$(python3 "$code_review" parse --agent code-qa "$qa_words" 2>"$pr_parse_root/stderr")"
status=$?
qa_error="$(cat "$pr_parse_root/stderr")"
pr_report "pablo-code-review parse code-qa: words after the coverage parentheses are rejected" \
  "$([ "$status" -eq 1 ] && [[ "$qa_error" == "code-review: $qa_words:27: a coverage line is "* ]] && echo 1 || echo 0)" \
  "exit $status, stderr '$qa_error'"
pr_qa_rejects "a declined review followed by a section is rejected" "expected the heading" diff-unavailable.md \
  't = t.replace("### Verdict", "### Integration Coverage\n- (no integration suite): NOT COVERED (x)\n\n### Verdict")'
pr_qa_rejects "a declined review followed by a line is rejected" "stands alone" diff-unavailable.md \
  't = t.replace("### Verdict", "one more line\n\n### Verdict")'

python3 -c 'import sys; open(sys.argv[2], "wb").write(open(sys.argv[1], "rb").read().replace(b"\n", b"\r\n"))' "$pr_qa/valid.md" "$pr_parse_root/crlf.md"
out="$(python3 "$code_review" parse --agent code-qa "$pr_parse_root/crlf.md" 2>&1)"
status=$?
same="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_qa/valid.md" "$pr_parse_root/crlf.md" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
import report_parsers
lf = open(sys.argv[2], "rb").read().decode()
crlf = open(sys.argv[3], "rb").read().decode()
print("same" if crlf != lf and report_parsers.parse_report("code-qa", crlf) == report_parsers.parse_report("code-qa", lf) else "differ")
PY
)"
pr_report "pablo-code-review parse code-qa: CRLF input is accepted" \
  "$([ "$status" -eq 0 ] && [ "$same" = same ] && echo 1 || echo 0)" \
  "exit $status, module comparison '$same', output '$(printf '%s' "$out" | head -c 200)'"

pr_field_is code-qa "$pr_qa/valid.md" "$pr_parse_root" "a label with its text on the next lines joins them" qa.F1 "Failure scenario" "$want" \
  't = t.replace("Failure scenario: an order", "Failure scenario:\n   an order")'

pr_qa_rejects "a label with no text and no continuation line is rejected" "the label Failure scenario has no text" valid.md \
  't = t.replace("   Failure scenario: two tests in one process set retries to 0 and 3; the later test reads the earlier value and asserts on the wrong number of calls.\n", "   Failure scenario:\n")'

pr_field_is code-qa "$pr_qa/valid.md" "$pr_parse_root" "a Lens value on the next line is accepted" qa.F1 Lens logic \
  't = t.replace("Lens: data", "Lens:\n   logic")'
pr_qa_rejects "a Lens value on the next line outside the vocabulary is rejected" "Lens is one of" valid.md \
  't = t.replace("Lens: data", "Lens:\n   nonsense")'

pr_field_is code-qa "$pr_qa/valid.md" "$pr_parse_root" "two Lens values joined by a slash are accepted" qa.F1 Lens "business-rule / regression" \
  't = t.replace("Lens: data", "Lens: business-rule / regression")'
pr_qa_rejects "a Lens value joined by a slash to a token outside the vocabulary is rejected" "Lens is one of" valid.md \
  't = t.replace("Lens: data", "Lens: business-rule / gravity")'
pr_field_is code-qa "$pr_qa/valid.md" "$pr_parse_root" "two Lens values joined by a comma are accepted" qa.F1 Lens "data, oracle" \
  't = t.replace("Lens: data", "Lens: data, oracle")'

qa_listed="$pr_parse_root/listed.md"
python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_qa/valid.md" "$qa_listed" \
  't = t.replace("- src/order.ts:10: PARTIAL", "- src/order.ts:10,12-14: PARTIAL")'
out="$(python3 "$code_review" parse --agent code-qa "$qa_listed" 2>"$pr_parse_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_parse_root/listed.json"
got="$(pr_record "$pr_parse_root/listed.json" qa.C1 locations)"
pr_report "pablo-code-review parse code-qa: a coverage line listing several locations expands to one location per spec" \
  "$([ "$status" -eq 0 ] && [ "$got" = '[{"end": 10, "path": "src/order.ts", "start": 10}, {"end": 14, "path": "src/order.ts", "start": 12}]' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_parse_root/stderr")"

pr_qa_rejects "a coverage line list with an empty element is rejected" "a coverage line is" valid.md \
  't = t.replace("- src/order.ts:10: PARTIAL", "- src/order.ts:10,: PARTIAL")'
pr_qa_rejects "a finding header listing several locations is rejected" "a finding header is" valid.md \
  't = t.replace("1. [BLOCK] src/order.ts:10-14:", "1. [BLOCK] src/order.ts:10,12:")'

qa_rules="$pr_qa/valid-rules.md"
out="$(python3 "$code_review" parse --agent code-qa "$qa_rules" 2>"$pr_parse_root/stderr")"
status=$?
keys="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(sys.stdin)["records"]))' 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: the label order, the numbering and the single diff line accept a report" \
  "$([ "$status" -eq 0 ] && [ "$keys" = "qa.F1,qa.F2,qa.C1,qa.C2" ] && echo 1 || echo 0)" \
  "exit $status, keys '$keys', stderr $(cat "$pr_parse_root/stderr")"

qa_order="$pr_qa/invalid-label-order.md"
out="$(python3 "$code_review" parse --agent code-qa "$qa_order" 2>&1)"
status=$?
pr_report "pablo-code-review parse code-qa: a label out of order is rejected" \
  "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $qa_order:8: the labels come once each"* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

qa_multi="$pr_qa/invalid-multiple.md"
out="$(python3 "$code_review" parse --agent code-qa "$qa_multi" 2>&1)"
status=$?
lines="$(printf '%s\n' "$out" | wc -l)"
pr_report "pablo-code-review parse code-qa: one pass reports every violation, not only the first" \
  "$([ "$status" -eq 1 ] && [ "$lines" -eq 3 ] && [[ "$out" == "code-review: $qa_multi:3: the header holds one"* ]] && [[ "$out" == *"14: the labels come once each"* ]] && [[ "$out" == *"16: findings are numbered 1..n, this one should be 3"* ]] && echo 1 || echo 0)" \
  "exit $status, lines $lines, output '$out'"

rm -rf "$pr_parse_root"

# pablo-code-review parse: the code-reviewer report.
pr_cr="$FIX/pablo-code-review/reports/code-reviewer"
pr_cr_root="$(cd "$(mktemp -d)" && pwd -P)"

out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr/valid.md" 2>"$pr_cr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_cr_root/valid.json"
got="$(python3 -c 'import json, sys; print(",".join(r["severity"] for r in json.load(sys.stdin)["records"]))' < "$pr_cr_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse code-reviewer: tiers map to severities" \
  "$([ "$status" -eq 0 ] && [ "$got" = "HIGH,HIGH,LOW,NIT,FYI,FYI,FYI,FYI" ] && echo 1 || echo 0)" \
  "exit $status, severities '$got', stderr $(cat "$pr_cr_root/stderr")"

got="$(pr_record "$pr_cr_root/valid.json" cr.F3 title)"
pr_report "pablo-code-review parse code-reviewer: an escaped pipe stays in its cell" \
  "$([ "$got" = '"Branch a | b can be one lookup"' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(for key in cr.F1 cr.F7 cr.F6 cr.F5; do pr_record "$pr_cr_root/valid.json" "$key" locations; done | tr '\n' ' ')"
want='[{"end": 7, "path": "src/other.ts", "start": 7}] [{"end": 24, "path": "src/order.ts", "start": 20}] [{"end": null, "path": "src/config.ts", "start": null}] [] '
pr_report "pablo-code-review parse code-reviewer: the four Location forms parse" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" \
  "got '$got'"

miscounted="$pr_cr/invalid-counts.md"
out="$(python3 "$code_review" parse --agent code-reviewer "$miscounted" 2>&1)"
status=$?
pr_report "pablo-code-review parse code-reviewer: a miscounted verdict is rejected" \
  "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $miscounted:69: "* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

unblocked="$pr_cr/invalid-missing-block.md"
out="$(python3 "$code_review" parse --agent code-reviewer "$unblocked" 2>&1)"
status=$?
pr_report "pablo-code-review parse code-reviewer: a Major without its block is rejected" \
  "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $unblocked:25: F2 "* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

for entry in \
  "invalid-coverage-missing.md|the Check table holds the 14 checklist sections, in order" \
  "invalid-coverage-state.md|a Check state is" \
  "invalid-file-state.md|a File state is" \
  "invalid-section-tier.md|the tier Nit does not print under Config vs Code" \
  "invalid-section-tag.md|the tag FP does not belong to Complexity" \
  "invalid-section-order.md|rows of one tier run in checklist order" \
  "invalid-minor-fix.md|a Minor's Fix names the replacement in at least three words" \
  "invalid-derived-source.md|the header holds one" \
  "invalid-heading-colon.md|expected the heading"; do
  pr_file="${entry%%|*}"
  pr_rule="${entry#*|}"
  out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr/$pr_file" 2>&1)"
  status=$?
  pr_report "pablo-code-review parse code-reviewer: $pr_file is rejected" \
    "$([ "$status" -eq 1 ] && [[ "$out" == *"$pr_rule"* ]] && echo 1 || echo 0)" \
    "exit $status, output '$out'"
done

for entry in "valid-coverage-skipped.md|8" "valid-tab-continuation.md|8"; do
  pr_file="${entry%%|*}"
  pr_want="${entry#*|}"
  out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr/$pr_file" 2>&1)"
  status=$?
  got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(len(json.load(sys.stdin)["records"]))' 2>/dev/null)"
  pr_report "pablo-code-review parse code-reviewer: $pr_file parses" \
    "$([ "$status" -eq 0 ] && [ "$got" = "$pr_want" ] && echo 1 || echo 0)" \
    "exit $status, records '$got', output '$(printf '%s' "$out" | head -2)'"
done

out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr/valid-empty.md" 2>&1)"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(len(json.load(sys.stdin)["records"]))' 2>/dev/null)"
pr_report "pablo-code-review parse code-reviewer: No findings parses to no records" \
  "$([ "$status" -eq 0 ] && [ "$got" = 0 ] && echo 1 || echo 0)" \
  "exit $status, records '$got'"

declined="$pr_cr/no-changes.md"
out="$(python3 "$code_review" parse --agent code-reviewer "$declined" 2>"$pr_cr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse code-reviewer: No changes to review is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = no_changes ] && [ "$(cat "$pr_cr_root/stderr")" = "code-review: code-reviewer did not review: No changes to review." ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_cr_root/stderr")"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$ROOT/agents/coding/code-reviewer/AGENT.md" <<'PY' 2>&1
import re, sys
sys.path.insert(0, sys.argv[1])
import report_parsers
lines = open(sys.argv[2], encoding="utf-8").read().split("\n")
checklist = lines[lines.index("## Checklist"):lines.index("## Final verification pass")]
headings = tuple(re.sub(r" \(.*\)$", "", line[len("### "):]) for line in checklist if line.startswith("### "))
print("same" if headings == report_parsers.SECTIONS and len(headings) == 14 else f"differ {headings} {report_parsers.SECTIONS}")
PY
)"
pr_report "pablo-code-review parse code-reviewer: parser section names match the agent's checklist" \
  "$([ "$got" = same ] && echo 1 || echo 0)" \
  "$got"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$ROOT/agents/coding/code-reviewer/AGENT.md" <<'PY' 2>&1
import re, sys
sys.path.insert(0, sys.argv[1])
import report_parsers
text = open(sys.argv[2], encoding="utf-8").read()
tags = re.search(r"principle tag when its section or item has one, after its\n\s*tier: (.+?)\.", text, re.S)
tags = tuple(re.findall(r"`([A-Za-z]+)`", tags.group(1))) if tags else ()
labels = re.search(r"the field labels (Rule(?:,\s*[A-Za-z]+)*(?:\s+and\s+[A-Za-z]+)?)", text, re.S)
labels = tuple(re.findall(r"[A-Z][a-z]+", labels.group(1))) if labels else ()
blocks = re.search(r"One block per (Blocker(?:,\s*[A-Za-z]+)*(?:\s+and\s+[A-Za-z]+)?) finding", text, re.S)
blocks = tuple(re.findall(r"[A-Z][a-z]+", blocks.group(1))) if blocks else ()
same = tags == report_parsers.TAGS and labels == report_parsers.BULLETS and blocks == report_parsers.BLOCK_TIERS
print("same" if same else f"differ tags {tags} labels {labels} blocks {blocks} against {report_parsers.TAGS} {report_parsers.BULLETS} {report_parsers.BLOCK_TIERS}")
PY
)"
pr_report "pablo-code-review parse code-reviewer: parser tags, labels and blocked tiers match the prompt" \
  "$([ "$got" = same ] && echo 1 || echo 0)" \
  "$got"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import code_review, report_parsers
patch = "\n".join([
    "diff --git a/src/a.ts b/src/a.ts",
    "--- a/src/a.ts",
    "+++ b/src/a.ts",
    "@@ -8,3 +10,3 @@",
    " context",
    "-old",
    "+new",
])
report = "\n".join([
    "## Review: feature/x",
    "diff: handed-in: /work/diff.patch",
    "",
    "### Findings",
    "",
    "| ID | Tier | Tag | Section | Location | Rule | Summary |",
    "|---|---|---|---|---|---|---|",
    "| F1 | Major |  | Data Shape | src/a.ts:5 | Data Shape, lookup | The map key has no value equality |",
    "",
    "#### F1 — Major — Data Shape",
    "",
    "- Rule: Data Shape, lookup",
    "- Evidence: `m[key]` at src/a.ts:5, read in this run",
    "- Trigger: a lookup on a copied key",
    "- Impact: the lookup silently misses",
    "- Fix: give the key value equality",
    "- Gate: none",
    "",
    "### Coverage",
    "",
    "| Check | State |",
    "|---|---|",
    "| Red Flags | run |",
    "| Design & Functionality | run |",
    "| Data Shape | run |",
    "| Complexity | run |",
    "| Boundaries | run |",
    "| Scope Discipline | run |",
    "| Abstractions | run |",
    "| Config vs Code | run |",
    "| Immutability & FP | run |",
    "| Error Handling & Resources | run |",
    "| Structural Code Smells | run |",
    "| Comments & Documentation | run |",
    "| Consistency | run |",
    "| Naming clarity | run |",
    "",
    "| File | State |",
    "|---|---|",
    "| src/a.ts | run |",
    "",
    "### Verdict: NEEDS WORK (0 blockers, 1 major, 0 minor, 0 nits, 0 questions)",
])
parsed = report_parsers.parse_report("code-reviewer", report)
ranges = code_review.changed_lines(patch)
warnings = [w.split("/w/")[1] for w in code_review.outside_the_diff(Path("/w"), patch, parsed)]
print(ranges, warnings)
PY
)"
pr_report "pablo-code-review collect: a citation outside every hunk is warned about (G3)" \
  "$([[ "$got" == *"'src/a.ts': [(10, 12)]"* && "$got" == *"cr.F1 cites src/a.ts:5, outside every hunk of the diff (G3)"* ]] && echo 1 || echo 0)" \
  "got '$got'"

# pr_cr_rejects <label> <fragment> <python edit of the text t>: the edited valid.md exits 1 with the rule named.
pr_cr_rejects() {
  local label="$1" fragment="$2" edit="$3" file out status
  want "pablo-code-review parse code-reviewer: $label" || return 0
  file="$pr_cr_root/variant.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_cr/valid.md" "$file" "$edit"
  out="$(python3 "$code_review" parse --agent code-reviewer "$file" 2>&1)"
  status=$?
  pr_report "pablo-code-review parse code-reviewer: $label" \
    "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $file:"[0-9]*": "*"$fragment"* ]] && echo 1 || echo 0)" \
    "exit $status, output '$out'"
}

pr_cr_rejects "a tier out of order in the index is rejected" "tier order" \
  't = t.replace("| F4 | Nit |", "| F4 | Blocker |")'
pr_cr_rejects "finding numbering other than F1..Fn is rejected" "numbered F1..Fn" \
  't = t.replace("| F2 | Major |", "| F3 | Major |")'
pr_cr_rejects "an unknown Section is rejected" "the section is one of the 14" \
  't = t.replace("| Nit |  | Naming clarity |", "| Nit |  | Naming |")'
pr_cr_rejects "an unknown Tag is rejected" "the tag is empty or one of" \
  't = t.replace("| Minor | KISS |", "| Minor | WET |")'
pr_cr_rejects "a copied instruction line is rejected" "a block opens with" \
  't = t.replace("\n#### F1 — Major — Design & Functionality\n", "\nOne row per finding, in tier order (Blocker, Major, Minor, Nit, Question, FYI),\n\n#### F1 — Major — Design & Functionality\n")'
pr_cr_rejects "a block for a Nit row is rejected" "has a block but its row is a Nit" \
  't = t.replace("### Coverage", "#### F4 — Nit — Naming clarity\n\n- Rule: Naming clarity, vague name\n\n### Coverage", 1)'
pr_cr_rejects "more than one Data trailer is rejected" 'only one `Data:' \
  't = t.rstrip("\n") + "\nData: a second trailer\n"'
pr_cr_rejects "a missing diff header line is rejected" "header holds one" \
  't = t.replace("diff: handed-in: /work/diff.patch\n", "")'

printf 'DIFF_UNAVAILABLE: git diff exited 128\n' > "$pr_cr_root/unavailable.md"
out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr_root/unavailable.md" 2>"$pr_cr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse code-reviewer: DIFF_UNAVAILABLE is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = diff_unavailable ] && [ "$(cat "$pr_cr_root/stderr")" = "code-review: code-reviewer did not review: DIFF_UNAVAILABLE: git diff exited 128" ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_cr_root/stderr")"

pr_field_is code-reviewer "$pr_cr/valid.md" "$pr_cr_root" "a bullet with its text on the next lines joins them" cr.F1 Evidence \
  '`export function total(items)` at src/other.ts:7, read in this run' \
  't = t.replace("- Evidence: `export function total(items)` at src/other.ts:7,", "- Evidence:\n  `export function total(items)`\n  at src/other.ts:7,")'

pr_cr_rejects "a bullet with no text and no continuation line is rejected" "the label Impact has no text" \
  't = t.replace("- Impact: every checkout call receives a total in the wrong currency\n", "- Impact:\n")'

rm -rf "$pr_cr_root"

# The refactor-planner parser left with its agent, so the agent is not a choice of --agent any more.
out="$(python3 "$code_review" parse --agent refactor-planner "$FIX/pablo-code-review/reports/tests-reviewer/valid.md" 2>&1)"
status=$?
pr_report "pablo-code-review parse refactor-planner: the agent is not a choice of --agent" \
  "$([ "$status" -eq 2 ] && [[ "$out" == *"argument --agent: invalid choice: 'refactor-planner'"* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

# pablo-code-review parse: the tests-reviewer report.
pr_tr="$FIX/pablo-code-review/reports/tests-reviewer"
pr_tr_root="$(cd "$(mktemp -d)" && pwd -P)"

out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr/valid.md" 2>"$pr_tr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_tr_root/valid.json"
keys="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(sys.stdin)["records"]))' < "$pr_tr_root/valid.json" 2>/dev/null)"
verdict="$(python3 -c 'import json, sys; print(json.load(sys.stdin)["verdict"])' < "$pr_tr_root/valid.json" 2>/dev/null)"
f1_tier="$(pr_record "$pr_tr_root/valid.json" tr.F1 agent_severity)"
f1_fields="$(pr_record "$pr_tr_root/valid.json" tr.F1 fields)"
g1_severity="$(pr_record "$pr_tr_root/valid.json" tr.G1 severity)"
g1_tier="$(pr_record "$pr_tr_root/valid.json" tr.G1 fields)"
t1_title="$(pr_record "$pr_tr_root/valid.json" tr.T1 title)"
f1_want='[["Evidence", "`assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run"], ["Mutation", "none exists: swapping the multiplicands at src/pricing/QuoteTotal.kt:40 leaves a non-null total"], ["Remedy", "assert the total of the worked example in the specification."]]'
ok=1
[ "$status" -eq 0 ] || ok=0
[ "$keys" = "tr.F1,tr.F2,tr.G1,tr.T1" ] || ok=0
[ "$verdict" = UNSOUND ] || ok=0
[ "$f1_tier" = '"BLOCK"' ] || ok=0
[ "$f1_fields" = "$f1_want" ] || ok=0
[ "$g1_severity" = '"GAP"' ] || ok=0
[ "$g1_tier" = '[["Tier", "HIGH"]]' ] || ok=0
[ "$t1_title" = '"retriesOnceAfterTimeout (MUTABLE)"' ] || ok=0
pr_report "pablo-code-review parse tests-reviewer: one record per finding, gap and test row" \
  "$ok" \
  "exit $status, keys '$keys', verdict '$verdict', tr.F1 '$f1_tier' '$f1_fields', tr.G1 '$g1_severity' '$g1_tier', tr.T1 '$t1_title', stderr $(cat "$pr_tr_root/stderr")"

out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr/valid-gaps-only.md" 2>"$pr_tr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_tr_root/gaps.json"
got="$(python3 -c 'import json, sys
doc = json.load(sys.stdin)
print(doc["status"], doc["verdict"], ",".join(r["key"] for r in doc["records"]))' < "$pr_tr_root/gaps.json" 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: a gaps-only report holds no finding and no test row" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'reviewed UNSOUND tr.G1' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_tr_root/stderr")"

python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_tr/valid.md" "$pr_tr_root/medium.md" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44").replace("### Verdict: UNSOUND", "### Verdict: SOUND")'
out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr_root/medium.md" 2>"$pr_tr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_tr_root/medium.json"
got="$(pr_field "$pr_tr_root/medium.json" verdict)"
keys="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(sys.stdin)["records"]))' < "$pr_tr_root/medium.json" 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: MEDIUM findings and a MEDIUM gap are SOUND" \
  "$([ "$status" -eq 0 ] && [ "$got" = SOUND ] && [ "$keys" = "tr.F1,tr.F2,tr.G1,tr.T1" ] && echo 1 || echo 0)" \
  "exit $status, verdict '$got', keys '$keys', stderr $(cat "$pr_tr_root/stderr")"

out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr/no-tests.md" 2>"$pr_tr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: No tests to review is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = no_changes ] && [ "$(cat "$pr_tr_root/stderr")" = 'code-review: tests-reviewer did not review: No tests to review.' ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_tr_root/stderr")"

out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr/diff-unavailable.md" 2>"$pr_tr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: DIFF_UNAVAILABLE is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = diff_unavailable ] && [ "$(cat "$pr_tr_root/stderr")" = 'code-review: tests-reviewer did not review: DIFF_UNAVAILABLE: /work/missing.patch' ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_tr_root/stderr")"

python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_tr/valid.md" "$pr_tr_root/piped.md" \
  't = t.replace("assertEquals(2, client.calls) fails", "assertEquals(2, client.calls \\| 1) fails")'
out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr_root/piped.md" 2>"$pr_tr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_tr_root/piped.json"
got="$(python3 -c 'import json, sys
record = [r for r in json.load(open(sys.argv[1]))["records"] if r["key"] == "tr.T1"][0]
print(dict(record["fields"])["Assertion"])' "$pr_tr_root/piped.json" 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: an escaped pipe stays in its cell" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'assertEquals(2, client.calls | 1) fails' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_tr_root/stderr")"

python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_tr/valid.md" "$pr_tr_root/joined.md" \
  't = t.replace("   Evidence: `assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run", "   Evidence:\n     `assertNotNull(total)`\n     at tests/pricing/QuoteTotalTest.kt:52, read in this run")'
out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr_root/joined.md" 2>"$pr_tr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_tr_root/joined.json"
got="$(python3 -c 'import json, sys
record = [r for r in json.load(open(sys.argv[1]))["records"] if r["key"] == "tr.F1"][0]
print(dict(record["fields"])["Evidence"])' "$pr_tr_root/joined.json" 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: a label whose value starts on the next line joins it" \
  "$([ "$status" -eq 0 ] && [ "$got" = '`assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_tr_root/stderr")"

# pr_tr_variant <name> <python edit of the text t>: a copy of valid.md with that edit; prints its path.
pr_tr_variant() {
  local file="$pr_tr_root/variant-$1.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_tr/valid.md" "$file" "$2"
  printf '%s\n' "$file"
}

suite_line="$(pr_tr_variant bad-suite 't = t.replace("suite: run: npm test", "suite: ran: npm test")')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$suite_line" 2>&1)"
status=$?
suite_rule='the header holds one `suite:` line: `run: <command> (exit <code>, <duration>)`, `not run: <reason>`, or `none found (searched: <manifests and patterns>)`'
pr_report "pablo-code-review parse tests-reviewer: a malformed suite line is reported at the suite line" \
  "$([ "$status" -eq 1 ] && [ "$out" = "code-review: $suite_line:3: $suite_rule" ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

diff_rule='the header holds one `diff: handed-in: <source>` line, or one `diff: derived: unstaged + staged + untracked + <base>...HEAD (base resolved: <ref>)` line'
twice_diff="$(pr_tr_variant second-diff 't = t.replace("red: 2 tests failing", "diff: handed-in: /work/second.patch\nred: 2 tests failing")')"
diff_out="$(python3 "$code_review" parse --agent tests-reviewer "$twice_diff" 2>&1)"
diff_status=$?
twice_suite="$(pr_tr_variant second-suite 't = t.replace("red: 2 tests failing", "suite: run: make test (exit 1, 3s)\nred: 2 tests failing")')"
suite_out="$(python3 "$code_review" parse --agent tests-reviewer "$twice_suite" 2>&1)"
suite_status=$?
pr_report "pablo-code-review parse tests-reviewer: a second header line is reported at that line" \
  "$([ "$diff_status" -eq 1 ] && [ "$diff_out" = "code-review: $twice_diff:4: $diff_rule" ] && [ "$suite_status" -eq 1 ] && [ "$suite_out" = "code-review: $twice_suite:4: $suite_rule" ] && echo 1 || echo 0)" \
  "diff exit $diff_status, output '$diff_out'; suite exit $suite_status, output '$suite_out'"

mutation_line="$(pr_tr_variant bad-mutation 't = t.replace("Mutation: none exists: swapping", "Mutation: maybe swapping")')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$mutation_line" 2>&1)"
status=$?
mutation_rule='a Mutation value is `none exists: <why every candidate fails>`, or starts with the `path:lines: ` it edits'
pr_report "pablo-code-review parse tests-reviewer: a malformed Mutation value is reported at the Mutation line" \
  "$([ "$status" -eq 1 ] && [ "$out" = "code-review: $mutation_line:14: $mutation_rule" ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

two_rules="$(pr_tr_variant row-two-rules 't = t.replace("| 1 | tests/pay/RetryTest.kt:48", "| 2 | tests/pay/RetryTest.kt:48").replace("| MUTABLE |", "| MAGNIFICENT |")')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$two_rules" 2>&1)"
status=$?
want_two="$(printf 'code-review: %s:9: test rows are numbered 1..n, this one should be 1\n9: the Verdict cell is exactly one of MUTABLE, STERILE, SKIPPED' "$two_rules")"
pr_report "pablo-code-review parse tests-reviewer: a Tests row breaking two rules reports both at its line" \
  "$([ "$status" -eq 1 ] && [ "$out" = "$want_two" ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

# pr_tr_rejects <label> <line> <fragment> <python edit of the text t>: the edited valid.md exits 1 at that line with the rule named.
pr_tr_rejects() {
  local label="$1" line="$2" fragment="$3" edit="$4" file out status
  want "pablo-code-review parse tests-reviewer: $label" || return 0
  file="$pr_tr_root/reject.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_tr/valid.md" "$file" "$edit"
  out="$(python3 "$code_review" parse --agent tests-reviewer "$file" 2>&1)"
  status=$?
  pr_report "pablo-code-review parse tests-reviewer: $label" \
    "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $file:$line: "* ]] && [[ "$out" == *"$fragment"* ]] && echo 1 || echo 0)" \
    "exit $status, output '$out'"
}

# Line 13 is Evidence, 14 Mutation and 15 Remedy of finding 1; the permutation below puts Remedy first.
pr_tr_rejects "labels out of order, Evidence after Remedy, are rejected at the Evidence line" 14 "in the order Evidence, Mutation, Remedy" \
  'L = t.split("\n"); L[12], L[13], L[14] = L[14], L[12], L[13]; t = "\n".join(L)'
pr_tr_rejects "findings numbered 1. and 3. are rejected naming the numbering rule" 16 "findings are numbered 1..n, this one should be 2" \
  't = t.replace("2. [MEDIUM]", "3. [MEDIUM]")'
pr_tr_rejects "findings out of severity order, MEDIUM before BLOCK, are rejected" 16 "findings run from the most severe to the least" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("2. [MEDIUM]", "2. [BLOCK]")'
pr_tr_rejects "a Mutation value that is neither none exists nor a location is reported at that Mutation line" 18 'a Mutation value is `none exists: <why every candidate fails>`' \
  't = t.replace("Mutation: src/pay/Retry.kt:31:", "Mutation:")'
pr_tr_rejects "SOUND beside a BLOCK finding is rejected naming the verdict rule" 24 "UNSOUND exactly when the report holds a BLOCK or HIGH finding" \
  't = t.replace("### Verdict: UNSOUND", "### Verdict: SOUND")'
pr_tr_rejects "UNSOUND with no BLOCK or HIGH finding and no HIGH gap is rejected" 24 "UNSOUND exactly when the report holds a BLOCK or HIGH finding" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44")'
pr_tr_rejects "a NEEDS CLARIFICATION verdict token is rejected" 24 'the verdict line is `### Verdict: SOUND` or `### Verdict: UNSOUND`' \
  't = t.replace("### Verdict: UNSOUND", "### Verdict: NEEDS CLARIFICATION")'
pr_tr_rejects "a PASS verdict token is rejected" 24 'the verdict line is `### Verdict: SOUND` or `### Verdict: UNSOUND`' \
  't = t.replace("### Verdict: UNSOUND", "### Verdict: PASS")'

suite_none="$(pr_tr_variant suite-none 't = t.replace("suite: run: npm test (exit 1, 12s)\nred: 2 tests failing; unattributed: no stale reference found", "suite: none found (searched: package.json, pom.xml)")')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$suite_none" 2>"$pr_tr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; doc = json.load(sys.stdin); print(doc["status"], doc["verdict"], ",".join(r["key"] for r in doc["records"]))' 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: the suite form none found (searched: ...) parses" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'reviewed UNSOUND tr.F1,tr.F2,tr.G1,tr.T1' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_tr_root/stderr")"

red_rule='a `red:` line prints only after a suite run whose exit code is not 0'
pr_tr_rejects "a red line beside a suite that exited 0 is rejected" 4 "$red_rule" \
  't = t.replace("suite: run: npm test (exit 1, 12s)", "suite: run: npm test (exit 0, 12s)")'
pr_tr_rejects "a red line with no run suite is rejected" 4 "$red_rule" \
  't = t.replace("suite: run: npm test (exit 1, 12s)", "suite: none found (searched: package.json)")'
pr_tr_rejects "a second red line is reported at that line" 5 'the header holds at most one `red:` line' \
  't = t.replace("red: 2 tests failing", "red: 1 test failing; unattributed: no stale reference found\nred: 2 tests failing")'
pr_tr_rejects "a Tests row whose Verdict cell is IGNORED is rejected naming the three tokens" 9 "the Verdict cell is exactly one of MUTABLE, STERILE, SKIPPED" \
  't = t.replace("| MUTABLE |", "| IGNORED |")'

three_rules="$(pr_tr_variant rules-three-sections 'L = t.split("\n"); L[12], L[13], L[14] = L[14], L[12], L[13]; L[8] = L[8].replace("| MUTABLE |", "| IGNORED |"); L[21] = L[21].replace(" (branch)", ""); t = "\n".join(L)')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$three_rules" 2>&1)"
status=$?
want_three="$(printf 'code-review: %s:14: %s\n22: %s\n9: %s' "$three_rules" \
  'the labels come once each, in the order Evidence, Mutation, Remedy' \
  'a gap is `- [HIGH|MEDIUM] <path>:<lines>: <input> → <outcome> (<branch|boundary>)`, or `- (no gaps)` alone' \
  'the Verdict cell is exactly one of MUTABLE, STERILE, SKIPPED')"
pr_report "pablo-code-review parse tests-reviewer: rules broken in three sections yield one stderr line per violation" \
  "$([ "$status" -eq 1 ] && [ "$out" = "$want_three" ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_tr_rejects "a title that is not the Tests Review heading is rejected" 1 'the first line is `## Tests Review: <context>`' \
  't = t.replace("## Tests Review: feature/pay-totals", "# Tests Review: feature/pay-totals")'
pr_tr_rejects "a section heading other than the Gaps heading is rejected" 21 'expected the heading `### Gaps`' \
  't = t.replace("### Gaps", "### Missing Tests")'
pr_tr_rejects "No tests in the diff. that does not stand alone is rejected" 8 '`No tests in the diff.` stands alone under `### Tests`' \
  'L = t.split("\n"); L[6:9] = ["No tests in the diff.", "one more line"]; t = "\n".join(L)'
pr_tr_rejects "No confirmed defects. that does not stand alone is rejected" 13 '`No confirmed defects.` stands alone under `### Findings (most severe first)`' \
  'L = t.split("\n"); L[11:19] = ["No confirmed defects.", "one more line"]; t = "\n".join(L)'
pr_tr_rejects "- (no gaps) that does not stand alone is rejected" 23 '`- (no gaps)` stands alone under `### Gaps`' \
  'L = t.split("\n"); L[21:22] = ["- (no gaps)", "one more gap"]; t = "\n".join(L)'
pr_tr_rejects "an empty Mutation cell is rejected naming the cell rule" 9 "the Mutation and Assertion cells are not empty" \
  't = t.replace("src/pay/Retry.kt:31: `attempts < 3` → `attempts < 1`", "")'
pr_tr_rejects "an empty Assertion cell is rejected naming the cell rule" 9 "the Mutation and Assertion cells are not empty" \
  't = t.replace("assertEquals(2, client.calls) fails", "")'
pr_tr_rejects "a Test cell whose location carries no test name is rejected naming the cell rule" 9 'the Test cell is `<path>:<line> <test name>`' \
  't = t.replace(" retriesOnceAfterTimeout", "")'

# pablo-code-review collect.
pr_pipe="$FIX/pablo-code-review/pipeline/acme-widget-pr12-r1.work"
pr_c_root="$(cd "$(mktemp -d)" && pwd -P)"
# pr_work <name>: a copy of the pipeline work dir whose reports name its own diff; prints its path.
pr_work() {
  local dir="$pr_c_root/$1" file
  mkdir -p "$dir"
  cp "$pr_pipe"/manifest.json "$pr_pipe"/diff.patch "$dir"/
  for file in code-reviewer code-qa tests-reviewer; do
    sed "s#@WORK@#$dir#g" "$pr_pipe/$file.md" > "$dir/$file.md"
  done
  echo "$dir"
}

# A Latin-1 byte inside an added line: prepare writes the diff with surrogateescape, so collect reads it the same way.
dir="$(pr_work non-utf8-diff)"
python3 - "$dir/diff.patch" <<'PY'
import sys
path = sys.argv[1]
data = open(path, "rb").read()
added = b"+  return order.id;"
open(path, "wb").write(data.replace(added, added + b" // caf\xe9", 1))
PY
python3 "$code_review" collect "$dir" > "$pr_c_root/non-utf8-diff.out" 2>&1
status=$?
pr_report "pablo-code-review collect: a diff with a byte outside UTF-8 keeps the round" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/non-utf8-diff.out")" = 'code-review: collect ok; records: 15; groups: 1' ] && [ -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/non-utf8-diff.out")"

dir="$(pr_work determinism)"
PYTHONHASHSEED=1 python3 "$code_review" collect "$dir" > "$pr_c_root/determinism.out1" 2>&1
status1=$?
cp "$dir/records.json" "$pr_c_root/records.1" 2>/dev/null
cp "$dir/groups.json" "$pr_c_root/groups.1" 2>/dev/null
PYTHONHASHSEED=2 python3 "$code_review" collect "$dir" > "$pr_c_root/determinism.out2" 2>&1
status2=$?
pr_report "pablo-code-review collect: records.json and groups.json are byte-identical across runs" \
  "$([ "$status1" -eq 0 ] && [ "$status2" -eq 0 ] && cmp -s "$pr_c_root/records.1" "$dir/records.json" && cmp -s "$pr_c_root/groups.1" "$dir/groups.json" && echo 1 || echo 0)" \
  "exit $status1/$status2, output $(cat "$pr_c_root/determinism.out1")"

dir="$(pr_work basename)"
python3 "$code_review" collect "$dir" > "$pr_c_root/basename.out" 2>&1
status=$?
got="$(pr_record "$dir/records.json" cr.F2 locations)"
pr_report "pablo-code-review collect: a basename resolves to its diff path" \
  "$([ "$status" -eq 0 ] && [ "$got" = '[{"end": 12, "path": "src/order.ts", "start": 12}]' ] && echo 1 || echo 0)" \
  "exit $status, locations '$got', output $(cat "$pr_c_root/basename.out")"

# pr_group_of <groups.json> <key>: the member keys of the group holding the record, comma-joined, or none.
pr_group_of() {
  python3 -c 'import json, sys
doc = json.load(open(sys.argv[1]))
found = [[m["key"] for m in g["members"]] for g in doc["groups"] if sys.argv[2] in [m["key"] for m in g["members"]]]
print(",".join(found[0]) if found else "none")' "$@" 2>/dev/null
}

dir="$(pr_work overlap)"
python3 "$code_review" collect "$dir" > "$pr_c_root/overlap.out" 2>&1
status=$?
got="$(pr_group_of "$dir/groups.json" qa.F2)"
pr_report "pablo-code-review collect: cross-agent overlap forms a group" \
  "$([ "$status" -eq 0 ] && [[ ",$got," == *,cr.F2,* ]] && echo 1 || echo 0)" \
  "exit $status, group of qa.F2 '$got', output $(cat "$pr_c_root/overlap.out")"

dir="$(pr_work same-agent)"
python3 "$code_review" collect "$dir" > "$pr_c_root/same-agent.out" 2>&1
status=$?
first="$(pr_group_of "$dir/groups.json" qa.F1)"
third="$(pr_group_of "$dir/groups.json" qa.F3)"
pr_report "pablo-code-review collect: same-agent overlap never links" \
  "$([ "$status" -eq 0 ] && [ "$first" = none ] && [ "$third" = none ] && echo 1 || echo 0)" \
  "exit $status, group of qa.F1 '$first', of qa.F3 '$third', output $(cat "$pr_c_root/same-agent.out")"

dir="$(pr_work adjacent)"
python3 "$code_review" collect "$dir" > "$pr_c_root/adjacent.out" 2>&1
status=$?
got="$(pr_group_of "$dir/groups.json" cr.F3)"
pr_report "pablo-code-review collect: adjacent ranges do not group" \
  "$([ "$status" -eq 0 ] && [ "$got" = none ] && echo 1 || echo 0)" \
  "exit $status, group of cr.F3 '$got', output $(cat "$pr_c_root/adjacent.out")"

dir="$(pr_work gap)"
sed 's#^- src/order.ts:10: PARTIAL#- src/order.ts:12: PARTIAL#' "$pr_pipe/code-qa.md" | sed "s#@WORK@#$dir#g" > "$dir/code-qa.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/gap.out" 2>&1
status=$?
gap="$(pr_group_of "$dir/groups.json" qa.C1)"
mate="$(pr_group_of "$dir/groups.json" cr.F2)"
pr_report "pablo-code-review collect: a gap is never grouped" \
  "$([ "$status" -eq 0 ] && [ "$gap" = none ] && [ "$mate" = qa.F2,cr.F2 ] && echo 1 || echo 0)" \
  "exit $status, group of qa.C1 '$gap', of cr.F2 '$mate', output $(cat "$pr_c_root/gap.out")"

dir="$(pr_work fyi)"
sed 's#| Config vs Code | — |#| Config vs Code | src/pay.ts:31 |#' "$pr_pipe/code-reviewer.md" | sed "s#@WORK@#$dir#g" > "$dir/code-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/fyi.out" 2>&1
status=$?
fyi="$(pr_group_of "$dir/groups.json" cr.F5)"
mate="$(pr_group_of "$dir/groups.json" cr.F2)"
pr_report "pablo-code-review collect: an FYI is never grouped" \
  "$([ "$status" -eq 0 ] && [ "$fyi" = none ] && [ "$mate" = qa.F2,cr.F2 ] && echo 1 || echo 0)" \
  "exit $status, group of cr.F5 '$fyi', of qa.F1 '$mate', output $(cat "$pr_c_root/fyi.out")"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from report_parsers import Location, Record
from review_model import candidate_groups

def record(key, source, start, end):
    return Record(key, source, key, "x", "LOW", key, (Location("src/a.ts", start, end),), (), None)

def grouped(*records):
    return [[member.key for member in group.members] for group in candidate_groups(records)]

print(grouped(record("qa.F1", "code-qa", None, None), record("cr.F1", "code-reviewer", 3, 9)))
print(grouped(record("qa.F1", "code-qa", None, None), record("cr.F1", "code-reviewer", None, None)))
PY
)"
pr_report "pablo-code-review collect: a whole-file location overlaps only another whole-file location" \
  "$([ "$got" = "$(printf '[]\n[[%s]]' "'qa.F1', 'cr.F1'")" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from report_parsers import Location, Record
from review_model import candidate_groups

def record(key, source):
    return Record(key, source, key, "x", "LOW", key, (Location("src/a.ts", 3, 9),), (), None)

print([[member.key for member in group.members] for group in candidate_groups((record("qa.F2", "code-qa"), record("tr.F1", "tests-reviewer")))])
PY
)"
pr_report "pablo-code-review collect: a tests-reviewer record groups with a code-qa record on the same location, ranked after it" \
  "$([ "$got" = "$(printf '[[%s]]' "'qa.F2', 'tr.F1'")" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from review_model import diff_files

header = 'diff --git "a/src/caf\\303\\251.ts" "b/src/caf\\303\\251.ts"'
print(diff_files(header + '\nindex 1111111..2222222 100644\n@@ -1 +1 @@\n-a\n+b\n')[0])
PY
)"
pr_report "pablo-code-review diff_files: a quoted non-ASCII header decodes to the real path" \
  "$([ "$got" = "DiffFile(path='src/café.ts', status='modified')" ] && echo 1 || echo 0)" \
  "got '$got'"

dir="$(pr_work demote)"
python3 "$code_review" collect "$dir" > "$pr_c_root/demote.out" 2>&1
status=$?
got="$(pr_record "$dir/records.json" cr.F1 severity) $(pr_record "$dir/records.json" cr.F1 demoted_from) $(pr_record "$dir/records.json" cr.F2 demoted_from)"
pr_report "pablo-code-review collect: a finding outside the diff becomes a question" \
  "$([ "$status" -eq 0 ] && [ "$got" = '"QUESTION" "HIGH" null' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/demote.out")"

dir="$(pr_work non-ascii)"
printf 'diff --git "a/src/caf\\303\\251.ts" "b/src/caf\\303\\251.ts"\nindex 1111111..2222222 100644\n@@ -1 +1 @@\n-a\n+b\n' >> "$dir/diff.patch"
sed -e 's#^2\. \[MEDIUM\] src/order\.ts:10-14: .*#2. [HIGH] src/café.ts:1: a discount larger than the subtotal produces a negative total#' \
  -e 's#^   Lens: data$#   Lens: data\n   Prescription: deterministic check - clamp the subtraction at zero.#' \
  "$pr_pipe/code-qa.md" | sed "s#@WORK@#$dir#g" > "$dir/code-qa.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/non-ascii.out" 2>&1
status=$?
got="$(pr_record "$dir/records.json" qa.F2 severity) $(pr_record "$dir/records.json" qa.F2 demoted_from)"
pr_report "pablo-code-review collect: a finding on a non-ASCII path keeps its severity" \
  "$([ "$status" -eq 0 ] && [ "$got" = '"HIGH" null' ] && echo 1 || echo 0)" \
  "exit $status, severity and demoted_from '$got', output $(cat "$pr_c_root/non-ascii.out")"

dir="$(pr_work ambiguous)"
printf 'diff --git a/lib/order.ts b/lib/order.ts\nindex 1111111..2222222 100644\n--- a/lib/order.ts\n+++ b/lib/order.ts\n@@ -1 +1 @@\n-a\n+b\n' >> "$dir/diff.patch"
python3 "$code_review" collect "$dir" > "$pr_c_root/ambiguous.out" 2>&1
status=$?
got="$(pr_record "$dir/records.json" cr.F2 locations) $(pr_record "$dir/records.json" cr.F1 locations)"
pr_report "pablo-code-review collect: a basename matching zero or two diff paths stays unresolved" \
  "$([ "$status" -eq 0 ] && [ "$got" = '[{"end": 12, "path": "order.ts", "start": 12}] [{"end": 7, "path": "src/other.ts", "start": 7}]' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/ambiguous.out")"

dir="$(pr_work derived)"
sed "s#^diff: handed-in: @WORK@/diff.patch#diff: derived: git diff main...HEAD#" "$pr_pipe/code-qa.md" > "$dir/code-qa.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/derived.out" 2>&1
status=$?
pr_report "pablo-code-review collect: a derived-diff report is rejected" \
  "$([ "$status" -eq 1 ] && [ "$(cat "$pr_c_root/derived.out")" = "code-review: $dir/code-qa.md:2: the report must review the handed-in diff: expected \`diff: handed-in: $dir/diff.patch\`" ] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/derived.out")"

dir="$(pr_work malformed)"
cp "$pr_cr/invalid-counts.md" "$dir/code-reviewer.md"
cp "$pr_qa/invalid-verdict.md" "$dir/code-qa.md"
sed 's/### Verdict: UNSOUND/### Verdict: SOUND/' "$pr_pipe/tests-reviewer.md" | sed "s#@WORK@#$dir#g" > "$dir/tests-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/malformed.out" 2>&1
status=$?
pr_report "pablo-code-review collect: one line per malformed report, in agent order" \
  "$([ "$status" -eq 1 ] && [ "$(wc -l < "$pr_c_root/malformed.out")" -eq 3 ] && [ "$(cut -d: -f1-2 "$pr_c_root/malformed.out" | sed "s#$dir/##" | paste -sd, -)" = "code-review: code-reviewer.md,code-review: code-qa.md,code-review: tests-reviewer.md" ] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/malformed.out")"

dir="$(pr_work declined)"
cp "$pr_cr/no-changes.md" "$dir/code-reviewer.md"
cp "$pr_tr/no-tests.md" "$dir/tests-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/declined.out" 2>&1
status=$?
want="$(printf 'code-review: code-reviewer did not review: No changes to review.\ncode-review: tests-reviewer did not review: No tests to review.')"
pr_report "pablo-code-review collect: a declined review is exit 4" \
  "$([ "$status" -eq 4 ] && [ "$(cat "$pr_c_root/declined.out")" = "$want" ] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/declined.out")"

dir="$(pr_work renamed)"
mv "$dir/diff.patch" "$dir/changes.patch"
sed -i.bak 's#diff.patch#changes.patch#' "$dir/manifest.json" "$dir/code-reviewer.md" "$dir/code-qa.md" "$dir/tests-reviewer.md" && rm "$dir"/*.bak
python3 "$code_review" collect "$dir" > "$pr_c_root/renamed.out" 2>&1
status=$?
pr_report "pablo-code-review collect: the diff is the file the manifest names" \
  "$([ "$status" -eq 0 ] && [ "$(pr_record "$dir/records.json" cr.F2 locations)" = '[{"end": 12, "path": "src/order.ts", "start": 12}]' ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/renamed.out")"

dir="$(pr_work unreadable)"
rm "$dir/code-qa.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/unreadable.out" 2>&1
status=$?
pr_report "pablo-code-review collect: a missing report is an environment error" \
  "$([ "$status" -eq 2 ] && [[ "$(cat "$pr_c_root/unreadable.out")" == "code-review: cannot read $dir/code-qa.md: "* ]] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/unreadable.out")"

# A round whose manifest names no agent dispatched the three default ones, and their entries carry no summary.
dir="$(pr_work agents)"
python3 "$code_review" collect "$dir" > "$pr_c_root/agents.out" 2>&1
status=$?
got="$(python3 -c 'import json, sys
agents = json.load(open(sys.argv[1]))["agents"]
print(",".join(sorted(agents)) + "|" + agents["tests-reviewer"]["verdict"] + "|" + ",".join(sorted(agents["code-qa"])))' "$dir/records.json" 2>/dev/null)"
pr_report "pablo-code-review collect: a manifest naming no agent falls back to the three reviewers and records no summary" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'code-qa,code-reviewer,tests-reviewer|UNSOUND|status,verdict' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/agents.out")"

dir="$(pr_work full)"
python3 "$code_review" collect "$dir" > "$pr_c_root/full.out" 2>&1
status=$?
order="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(open(sys.argv[1]))["records"]))' "$dir/records.json")"
numbered="$(python3 -c 'import json, sys; print(";".join(g["group"] + "=" + ",".join(m["key"] for m in g["members"]) for g in json.load(open(sys.argv[1]))["groups"]))' "$dir/groups.json")"
pr_report "pablo-code-review collect: the pipeline fixture matches EXPECTED.txt" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/full.out")" = 'code-review: collect ok; records: 15; groups: 1' ] && [ "$order" = 'tr.F2,cr.F4,qa.Q1,qa.C1,qa.F2,cr.F2,cr.F3,cr.F1,qa.F1,qa.F3,tr.F1,qa.C3,qa.Q2,cr.F5,cr.D1' ] && [ "$numbered" = 'g1=qa.F2,cr.F2' ] && echo 1 || echo 0)" \
  "exit $status, records '$order', groups '$numbered', output $(cat "$pr_c_root/full.out")"

dir="$(pr_work missing-report)"
rm "$dir/tests-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/missing-report.out" 2>&1
status=$?
pr_report "pablo-code-review collect: a demanded agent with no report of it is an environment error" \
  "$([ "$status" -eq 2 ] && [[ "$(cat "$pr_c_root/missing-report.out")" == "code-review: cannot read $dir/tests-reviewer.md: "* ]] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/missing-report.out")"

dir="$(pr_work demote-tests)"
python3 "$code_review" collect "$dir" > "$pr_c_root/demote-tests.out" 2>&1
status=$?
got="$(pr_record "$dir/records.json" tr.F1 severity) $(pr_record "$dir/records.json" tr.F1 demoted_from) $(pr_record "$dir/records.json" tr.F2 severity) $(pr_record "$dir/records.json" tr.F2 demoted_from)"
pr_report "pablo-code-review collect: a tests-reviewer finding outside the diff becomes a question" \
  "$([ "$status" -eq 0 ] && [ "$got" = '"QUESTION" "BLOCK" "HIGH" null' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/demote-tests.out")"

dir="$(pr_work residual)"
python3 "$code_review" collect "$dir" > "$pr_c_root/residual.out" 2>&1
status=$?
got="$(python3 -c 'import json, sys; doc = json.load(open(sys.argv[1])); print(str(doc["residual_risk"].get("tests-reviewer")))' "$dir/records.json" 2>/dev/null)"
pr_report "pablo-code-review collect: the round carries the residual risk the tests-reviewer reported" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'Residual risk: src/new-util.ts changed with no test that a mutation of it reddens.' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/residual.out")"

# pablo-code-review finalize.
pr_merge="$FIX/pablo-code-review/pipeline/merge.json"
# pr_collected <name> [merge.json]: a collected copy of the pipeline work dir, plus the merge file when given; prints its path.
pr_collected() {
  local dir
  dir="$(pr_work "$1")"
  python3 "$code_review" collect "$dir" > /dev/null 2>&1
  if [ -n "${2:-}" ]; then cp "$2" "$dir/merge.json"; fi
  echo "$dir"
}
# pr_json <file> <python expression over doc>: the value of the expression, printed.
pr_json() {
  python3 -c 'import json, sys
doc = json.load(open(sys.argv[1]))
print(eval(sys.argv[2]))' "$@" 2>/dev/null
}

dir="$(pr_collected fin-ids "$pr_merge")"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-ids.out" 2>&1
status=$?
got="$(pr_json "$dir/items.json" '",".join(item["id"] for item in doc["items"])')"
pr_report "pablo-code-review finalize: ids follow severity then location" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2' ] && echo 1 || echo 0)" \
  "exit $status, ids '$got', output $(cat "$pr_c_root/fin-ids.out")"

got="$(pr_json "$dir/items.json" 'doc["verdict"] + " " + ",".join(f"{k}={v}" for k, v in doc["counts"].items())')"
pr_report "pablo-code-review finalize: the verdict comes from final severities" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-ids.out")" = 'code-review: finalize ok; items: 14; verdict: BLOCK' ] && [ "$got" = 'BLOCK BLOCK=1,FYI=2,GAP=2,HIGH=2,LOW=2,MEDIUM=0,NIT=1,QUESTION=4' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/fin-ids.out")"

pr_inv="$FIX/pablo-code-review/pipeline/invalid"
# pr_rejected <label> <invalid merge file> <expected stderr, one line per violation>: finalize exits 1 with exactly those lines and writes nothing.
pr_rejected() {
  local label="$1" file="$2" want="$3" dir
  want "pablo-code-review finalize: $4" || return 0
  dir="${5:-$(pr_collected "fin-$label")}"
  cp "$pr_inv/$file" "$dir/merge.json"
  python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-$label.out" 2>&1
  status=$?
  pr_report "pablo-code-review finalize: $4" \
    "$([ "$status" -eq 1 ] && [ "$(cat "$pr_c_root/fin-$label.out")" = "$want" ] && [ ! -e "$dir/items.json" ] && [ ! -e "$dir/interpretation.template.json" ] && echo 1 || echo 0)" \
    "exit $status, output $(cat "$pr_c_root/fin-$label.out")"
}

# pr_handwork <name> <fixture dir>: a copy of a hand-built work dir of the pipeline fixture; prints its path.
pr_handwork() {
  mkdir -p "$pr_c_root/$1"
  cp "$FIX"/pablo-code-review/pipeline/"$2"/*.json "$pr_c_root/$1/"
  echo "$pr_c_root/$1"
}

got="$(pr_json "$pr_c_root/fin-ids/items.json" '";".join(n["node"] + ":" + n["path"] + ":" + ",".join(n["ids"]) for n in doc["nodes"])')"
pr_report "pablo-code-review finalize: one node per non-deleted file lists the ids on it" \
  "$([ "$got" = 'n1:src/new-util.ts:H1,N1,Q1;n2:src/order.ts:H2,L1,G1;n3:src/pay.ts:B1,L2' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(pr_json "$pr_c_root/fin-ids/items.json" 'doc["agents"] == json.load(open(sys.argv[1].replace("/items.json", "/records.json")))["agents"]')"
pr_report "pablo-code-review finalize: items.json carries the agents of records.json" \
  "$([ "$got" = 'True' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(pr_json "$pr_c_root/fin-ids/interpretation.template.json" 'doc == {
    "schema": "pablo-code-review/interpretation/v1",
    "objectives": [],
    "mermaid": {"nodes": {"n1": "", "n2": "", "n3": ""}, "edges": []},
    "items": {i: {"explanation": "", "example": None, "fix": None, "draft": None, "existing_comment": None} for i in "B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4".split(",")},
    "prior": [],
}')"
pr_report "pablo-code-review finalize: the template lists every non-FYI id and node" \
  "$([ "$got" = 'True' ] && echo 1 || echo 0)" \
  "got '$got'"

dir="$(pr_collected fin-prior "$pr_merge")"
python3 - "$dir/manifest.json" <<'PY2'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["prior"] = [{"id": "r1:H1", "title": "Earlier title", "severity": "HIGH", "location": "src/a.ts:1"}]
json.dump(doc, open(sys.argv[1], "w"))
PY2
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-prior.out" 2>&1
status=$?
got="$(pr_json "$dir/interpretation.template.json" 'json.dumps(doc["prior"])')"
pr_report "pablo-code-review finalize: the template lists every prior item of the manifest" \
  "$([ "$status" -eq 0 ] && [ "$got" = '[{"current_id": null, "id": "r1:H1", "reason": null, "status": ""}]' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/fin-prior.out")"

dir="$(pr_collected fin-unreadable "$pr_merge")"
printf '{' > "$dir/records.json"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-unreadable.out" 2>&1
status=$?
pr_report "pablo-code-review finalize: a records.json that is not JSON is an environment error" \
  "$([ "$status" -eq 2 ] && [[ "$(cat "$pr_c_root/fin-unreadable.out")" == "code-review: cannot read $dir/records.json: "* ]] && [ ! -e "$dir/items.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/fin-unreadable.out")"

for name in groups.json manifest.json; do
  dir="$(pr_collected "fin-missing-$name" "$pr_merge")"
  rm "$dir/$name"
  python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-missing.out" 2>&1
  status=$?
  pr_report "pablo-code-review finalize: a missing $name is an environment error" \
    "$([ "$status" -eq 2 ] && [[ "$(cat "$pr_c_root/fin-missing.out")" == "code-review: cannot read $dir/$name: "* ]] && [ ! -e "$dir/items.json" ] && echo 1 || echo 0)" \
    "exit $status, output $(cat "$pr_c_root/fin-missing.out")"
done

got="$(pr_json "$pr_c_root/fin-ids/items.json" '"|".join(
    i["severity"] + ";" + ",".join(i["sources"]) + ";" + i["location"] + ";" + ",".join(m["key"] for m in i["members"]) + ";" + i["title"]
    for i in doc["items"] if i["id"] == "H2")')"
want="$(pr_record "$pr_c_root/fin-ids/records.json" cr.F2 title | tr -d '"')"
pr_report "pablo-code-review finalize: a merged subset takes the highest severity and the lead title" \
  "$([ "$got" = "HIGH;code-qa,code-reviewer;src/order.ts:12;qa.F2,cr.F2;$want" ] && echo 1 || echo 0)" \
  "got '$got', want title '$want'"

got="$(pr_json "$pr_c_root/fin-ids/items.json" '(
    [i["locations"] for i in doc["items"] if i["id"] == "H2"]
    == [[{"path": "src/order.ts", "start": 10, "end": 14}, {"path": "src/order.ts", "start": 12, "end": 12}]]
    and [i["merge_reason"] for i in doc["items"] if i["id"] in ("B1", "H2", "L1")]
    == [None, "Both agents describe the same discount clamp defect.", None]
)')"
pr_report "pablo-code-review finalize: a merged item holds the sorted union of its locations and keeps the merge reason" \
  "$([ "$got" = 'True' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from report_parsers import Location, Record
from review_model import Group, apply_merge, number, verdict

def record(key, source, severity, demoted=None):
    return Record(key, source, key, "x", severity, key, (Location("src/a.ts", 3, 3),), (), demoted)

def merged(first, second):
    doc = {"schema": "pablo-code-review/merge/v1", "decisions": [{"group": "g1", "items": [[first.key, second.key]], "reason": "same"}]}
    return number(apply_merge((first, second), (Group("g1", (first, second)),), doc))[0]

item = merged(record("cr.F1", "code-reviewer", "QUESTION", "HIGH"), record("tr.F1", "tests-reviewer", "QUESTION"))
print(item.severity, item.demoted_from, item.title)
item = merged(record("qa.F1", "code-qa", "LOW"), record("tr.F1", "tests-reviewer", "LOW"))
print(item.title, item.sources)
only = lambda *names: verdict(tuple(number(tuple(
    apply_merge(tuple(record(f"qa.F{n}", "code-qa", name) for n, name in enumerate(names)), (), {"schema": "pablo-code-review/merge/v1", "decisions": []})
))))[0]
print(only("HIGH", "FYI"), only("MEDIUM", "FYI", "FYI"), only("FYI"), only("BLOCK", "HIGH"))
PY
)"
pr_report "pablo-code-review finalize: a merged item keeps the lead's demoted_from; the verdict ignores MEDIUM and FYI" \
  "$([ "$got" = "$(printf 'QUESTION HIGH cr.F1\nqa.F1 (%s)\nNEEDS WORK PASS PASS BLOCK' "'code-qa', 'tests-reviewer'")" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from report_parsers import Location, Record
from review_model import apply_merge, number, verdict

def low(key):
    return Record(key, "code-qa", key, "x", "LOW", key, (Location("src/a.ts", 3, 3),), (), None)

items = number(apply_merge((low("qa.F1"), low("qa.F2")), (), {"schema": "pablo-code-review/merge/v1", "decisions": []}))
gated = {"code-qa": {"status": "reviewed", "verdict": "NEEDS CLARIFICATION"}}
print(verdict(items)[0], verdict(items, gated)[0])
PY
)"
pr_report "pablo-code-review finalize: a code-qa NEEDS CLARIFICATION gates the merged verdict" \
  "$([ "$got" = "PASS NEEDS WORK" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from report_parsers import Location, Record
from review_model import apply_merge, number, verdict

def low(key):
    return Record(key, "code-qa", key, "x", "LOW", key, (Location("src/a.ts", 3, 3),), (), None)

items = number(apply_merge((low("qa.F1"), low("qa.F2")), (), {"schema": "pablo-code-review/merge/v1", "decisions": []}))
agents = {
    "code-reviewer": {"status": "reviewed", "verdict": "READY"},
    "code-qa": {"status": "reviewed", "verdict": "PASS"},
    "tests-reviewer": {"status": "reviewed", "verdict": "UNSOUND"},
}
print(verdict(items, agents)[0])
PY
)"
pr_report "pablo-code-review finalize: a tests-reviewer UNSOUND gates the merged verdict the way a HIGH item does" \
  "$([ "$got" = "NEEDS WORK" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from report_parsers import Location, Record
from review_model import apply_merge, number, verdict

def low(key):
    return Record(key, "code-qa", key, "x", "LOW", key, (Location("src/a.ts", 3, 3),), (), None)

items = number(apply_merge((low("qa.F1"), low("qa.F2")), (), {"schema": "pablo-code-review/merge/v1", "decisions": []}))
agents = {
    "code-reviewer": {"status": "reviewed", "verdict": "READY"},
    "code-qa": {"status": "reviewed", "verdict": "PASS"},
}
print(verdict(items, agents)[0])
PY
)"
pr_report "pablo-code-review finalize: a round with no tests-reviewer report keeps its PASS" \
  "$([ "$got" = "PASS" ] && echo 1 || echo 0)" \
  "got '$got'"

pr_rejected several merge-several.json \
  'code-review: merge.json: g1: cr.F2 is in no subset
code-review: merge.json: g1: qa.F9 is not a member of g1
code-review: merge.json: g9: unknown group' \
  "every violation is reported in one run, sorted"

dir="$(pr_collected fin-fyi "$pr_merge")"
python3 "$code_review" finalize "$dir" > /dev/null 2>&1
got="$(python3 -c 'import json, sys
items = [i["id"] for i in json.load(open(sys.argv[1] + "/items.json"))["items"] if i["severity"] == "FYI"]
template = json.load(open(sys.argv[1] + "/interpretation.template.json"))["items"]
print(",".join(items), [i for i in items if i in template])' "$dir")"
pr_report "pablo-code-review finalize: FYI ids are in items.json and not in the template" \
  "$([ "$got" = 'F1,F2 []' ] && echo 1 || echo 0)" \
  "got '$got'"

dir="$(pr_handwork fin-nogroups-empty no-groups.work)"
printf '{"schema": "pablo-code-review/merge/v1", "decisions": []}\n' > "$dir/merge.json"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-nogroups-empty.out" 2>&1
status=$?
pr_report "pablo-code-review finalize: no groups and an empty merge.json is accepted" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-nogroups-empty.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/fin-nogroups-empty.out")"

dir_one="$(pr_collected fin-det1 "$pr_merge")"
dir_two="$(pr_collected fin-det2 "$pr_merge")"
PYTHONHASHSEED=1 python3 "$code_review" finalize "$dir_one" > /dev/null 2>&1
status1=$?
PYTHONHASHSEED=2 python3 "$code_review" finalize "$dir_two" > /dev/null 2>&1
status2=$?
pr_report "pablo-code-review finalize: items.json and the template are byte-identical across hash seeds" \
  "$([ "$status1" -eq 0 ] && [ "$status2" -eq 0 ] && cmp -s "$dir_one/items.json" "$dir_two/items.json" && cmp -s "$dir_one/interpretation.template.json" "$dir_two/interpretation.template.json" && echo 1 || echo 0)" \
  "exit $status1/$status2"

dir="$(pr_handwork fin-nogroups no-groups.work)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-nogroups.out" 2>&1
status=$?
pr_report "pablo-code-review finalize: no groups and no merge.json is accepted" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-nogroups.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/fin-nogroups.out")"

dir="$(pr_collected fin-nomerge)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-nomerge.out" 2>&1
status=$?
pr_report "pablo-code-review finalize: groups without merge.json are rejected" \
  "$([ "$status" -eq 1 ] && [ "$(cat "$pr_c_root/fin-nomerge.out")" = 'code-review: groups.json holds 1 candidate groups: merge.json is required' ] && [ ! -e "$dir/items.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/fin-nomerge.out")"

pr_rejected missing-member merge-missing-member.json \
  'code-review: merge.json: g1: cr.F2 is in no subset' \
  "a member left out is rejected"

pr_rejected invented-key merge-invented-key.json \
  'code-review: merge.json: g1: qa.F9 is not a member of g1' \
  "a key outside the group is rejected"

pr_rejected same-source merge-same-source.json \
  'code-review: merge.json: g1: subset 2 holds more than one record of tests-reviewer: tr.F1, tr.F2' \
  "two records of one agent in a subset are rejected" "$(pr_handwork fin-same-source merge.work)"
pr_rejected multiline-reason merge-multiline-reason.json \
  'code-review: merge.json: g1: reason must be one non-empty line' \
  "a reason of more than one line is rejected" "$(pr_handwork fin-multiline merge.work)"

pr_rejected two-subsets merge-two-subsets.json \
  'code-review: merge.json: g1: qa.F2 is in two subsets' \
  "a member in two subsets is rejected"

pr_rejected empty-subset merge-empty-subset.json \
  'code-review: merge.json: g1: subset 2 is empty' \
  "an empty subset is rejected"

pr_rejected groups merge-groups.json \
  'code-review: merge.json: g1: decided twice
code-review: merge.json: g9: unknown group' \
  "a group decided twice or unknown is rejected, all reported sorted"

pr_rejected bad-reason merge-bad-reason.json \
  'code-review: merge.json: g1: reason must be one non-empty line' \
  "an empty reason is rejected"

pr_rejected top-level merge-top-level.json \
  'code-review: merge.json: schema must be "pablo-code-review/merge/v1"
code-review: merge.json: unknown key notes' \
  "a wrong schema or an unknown top-level key is rejected"

pr_rejected no-decisions merge-no-decisions.json \
  'code-review: merge.json: missing key decisions' \
  "a missing top-level key is rejected"

pr_rejected shape merge-shape.json \
  'code-review: merge.json: decisions[1]: must be {"group": <string>, "items": [[<record key>, ...], ...], "reason": <string>}
code-review: merge.json: g1: has no decision
code-review: merge.json: g2: unknown group' \
  "a decision of the wrong shape is rejected"

pr_rejected duplicate-keys merge-duplicate-keys.json \
  'code-review: merge.json: duplicate key "reason"' \
  "a duplicate JSON object key is rejected"

pr_rejected not-json merge-not-json.json \
  'code-review: merge.json: not valid JSON at line 3 column 1' \
  "a merge.json that is not JSON is rejected"

pr_rejected array merge-array.json \
  'code-review: merge.json: must be a JSON object' \
  "a merge.json that is not an object is rejected"

pr_rejected decisions-not-list merge-decisions-not-list.json \
  'code-review: merge.json: decisions must be a list' \
  "decisions that are not a list are rejected"

dir="$(pr_handwork fin-mixed-merge merge.work)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-mixed-merge.out" 2>&1
status=$?
got="$(pr_json "$dir/items.json" '"|".join(i["id"] + ":" + i["severity"] + ":" + ",".join(i["sources"]) + ":" + i["location"] + ":" + ",".join(m["key"] for m in i["members"]) for i in doc["items"])')"
pr_report "pablo-code-review finalize: a subset mixing a tests-reviewer record with another agent's names both sources; a lone tests-reviewer subset keeps its tier" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-mixed-merge.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && [ "$got" = 'H1:HIGH:tests-reviewer:src/order.ts:13:tr.F2|M1:MEDIUM:code-qa,tests-reviewer:src/order.ts:10-14:qa.F1,tr.F1' ] && echo 1 || echo 0)" \
  "exit $status, items '$got', output $(cat "$pr_c_root/fin-mixed-merge.out")"

# The same records without the tests-reviewer entry: the round dispatched no tests-reviewer, so nothing gates the verdict.
dir="$(pr_handwork fin-gate gate.work)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-gate.out" 2>&1
status=$?
counts="$(pr_json "$dir/items.json" '"BLOCK=" + str(doc["counts"]["BLOCK"]) + ",HIGH=" + str(doc["counts"]["HIGH"]) + ",MEDIUM=" + str(doc["counts"]["MEDIUM"]) + ",LOW=" + str(doc["counts"]["LOW"]) + ",NIT=" + str(doc["counts"]["NIT"]) + ",GAP=" + str(doc["counts"]["GAP"]) + ",QUESTION=" + str(doc["counts"]["QUESTION"]) + ",FYI=" + str(doc["counts"]["FYI"])')"
three="$(pr_handwork fin-gate-notests gate.work)"
python3 - "$three/records.json" <<'PY'
import json, sys
path = sys.argv[1]
doc = json.load(open(path))
del doc["agents"]["tests-reviewer"]
json.dump(doc, open(path, "w"), indent=2, sort_keys=True)
PY
python3 "$code_review" finalize "$three" > "$pr_c_root/fin-gate-notests.out" 2>&1
status2=$?
pr_report "pablo-code-review finalize: an UNSOUND tests-reviewer round with no BLOCK or HIGH item is NEEDS WORK" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-gate.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && [ "$counts" = 'BLOCK=0,HIGH=0,MEDIUM=1,LOW=1,NIT=0,GAP=0,QUESTION=0,FYI=0' ] && [ "$status2" -eq 0 ] && [ "$(cat "$pr_c_root/fin-gate-notests.out")" = 'code-review: finalize ok; items: 2; verdict: PASS' ] && echo 1 || echo 0)" \
  "exit $status/$status2, counts '$counts', outputs $(cat "$pr_c_root/fin-gate.out") / $(cat "$pr_c_root/fin-gate-notests.out")"

# pablo-code-review render: the validation of interpretation.json.
pr_r_base="$(pr_collected render-base "$pr_merge")"
python3 "$code_review" finalize "$pr_r_base" > /dev/null 2>&1
cp "$pr_pipe"/interpretation.json "$pr_pipe"/comments.json "$pr_r_base"/
# pr_render <name> <python statements over doc>: runs render on a copy of the base work dir whose interpretation.json the statements rewrite; sets $status, output in $pr_render_out.
pr_render() {
  local dir="$pr_c_root/render-$1/work"
  mkdir -p "$pr_c_root/render-$1"
  cp -R "$pr_r_base" "$dir"
  python3 - "$dir/interpretation.json" "$2" <<'PY'
import json, sys
path, code = sys.argv[1:]
doc = json.load(open(path))
exec(code)
json.dump(doc, open(path, "w"), indent=2)
PY
  python3 "$code_review" render "$dir" > "$dir.out" 2>&1
  status=$?
  pr_render_out="$(cat "$dir.out")"
}
# pr_render_rejected <name> <label> <python statements> <expected output, one line per violation>: render exits 1 with exactly those lines and writes no report.
pr_render_rejected() {
  want "pablo-code-review render: $2" || return 0
  pr_render "$1" "$3"
  pr_report "pablo-code-review render: $2" \
    "$([ "$status" -eq 1 ] && [ "$pr_render_out" = "$4" ] && [ ! -e "$pr_c_root/render-$1/acme-widget-pr12-r1.md" ] && [ ! -e "$pr_c_root/render-$1/acme-widget-pr12-r1.html" ] && echo 1 || echo 0)" \
  "exit $status, output $pr_render_out"
}

# pr_render_accepted <name> <label> <python statements>: the interpretation passes validation, so render exits 0 and writes the report next to the work dir.
pr_render_accepted() {
  want "pablo-code-review render: $2" || return 0
  pr_render "$1" "$3"
  pr_report "pablo-code-review render: $2" \
    "$([ "$status" -eq 0 ] && [ -f "$pr_c_root/render-$1/acme-widget-pr12-r1.md" ] && echo 1 || echo 0)" \
    "exit $status, output $pr_render_out"
}

# pr_validate <python statements over doc, items_doc, comments, prior, nodes>: the violations validate_interpretation reports on the base work dir after the statements run, one per line.
pr_validate() {
  python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_r_base" "$1" <<'PY'
import json, sys
scripts, base, code = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
doc = json.load(open(base + "/interpretation.json"))
items_doc = json.load(open(base + "/items.json"))
comments = json.load(open(base + "/comments.json"))
prior = json.load(open(base + "/manifest.json"))["prior"]
nodes = items_doc["nodes"]
exec(code)
print("\n".join(review_render.validate_interpretation(doc, items_doc, nodes, prior, comments)))
PY
}
# pr_validate_is <name> <label> <python statements> <expected output>: the violations equal the expected lines exactly.
pr_validate_is() {
  want "pablo-code-review render: $2" || return 0
  got="$(pr_validate "$3" 2>&1)"
  pr_report "pablo-code-review render: $2" "$([ "$got" = "$4" ] && echo 1 || echo 0)" "got '$got'"
}

# pr_mermaid_is <label> <block, with \n for line breaks> <expected output>: the violations validate_mermaid reports, one per line.
pr_mermaid_is() {
  want "pablo-code-review render: $1" || return 0
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$2" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
import review_render
print("\n".join(review_render.validate_mermaid(sys.argv[2].replace("\\n", "\n"))))
PY
)"
  pr_report "pablo-code-review render: $1" "$([ "$got" = "$3" ] && echo 1 || echo 0)" "got '$got'"
}

# pr_render_raw <name> <label> <python expression over the interpretation.json text, assigned to text> <expected output>: render on a copy whose interpretation.json holds the rewritten text exits 1 with exactly the expected lines.
pr_render_raw() {
  want "pablo-code-review render: $2" || return 0
  local dir="$pr_c_root/render-$1/work"
  mkdir -p "$pr_c_root/render-$1"
  cp -R "$pr_r_base" "$dir"
  python3 - "$dir/interpretation.json" "$3" <<'PY'
import sys
path, code = sys.argv[1:]
text = open(path).read()
exec(code)
open(path, "w").write(text)
PY
  python3 "$code_review" render "$dir" > "$dir.out" 2>&1
  status=$?
  pr_report "pablo-code-review render: $2" \
    "$([ "$status" -eq 1 ] && [ "$(cat "$dir.out")" = "$4" ] && echo 1 || echo 0)" \
    "exit $status, output $(cat "$dir.out")"
}

pr_render_rejected missing-id "a missing id is rejected" \
  'del doc["items"]["H1"]' \
  'code-review: interpretation.json: items: missing id H1'

pr_render_rejected invented-id "an invented id is rejected" \
  'doc["items"]["H9"] = doc["items"]["H1"]' \
  'code-review: interpretation.json: items: unknown id H9'

pr_render_rejected em-dash "an em dash in a draft is rejected" \
  'doc["items"]["B1"]["draft"] += "\u2014"' \
  'code-review: interpretation.json: items.B1.draft: contains an em dash (U+2014)'

pr_render_rejected gap-no-draft "a GAP item without a draft is rejected" \
  'doc["items"]["G1"]["draft"] = None' \
  'code-review: interpretation.json: items.G1.draft: must be a non-empty string'

pr_render_accepted gap-draft "a GAP item carries the question it posts" \
  'doc["items"]["G1"]["draft"] = "Could we add a test where the discount is larger than the subtotal?"'

pr_render_rejected gap-no-fix "a GAP without its test is rejected" \
  'doc["items"]["G1"]["fix"] = None' \
  'code-review: interpretation.json: items.G1.fix: must be a code block for GAP: the test it asks for'

pr_render_rejected hidden-fix "a malformed fix on an item the default tier hides is still rejected" \
  'doc["items"]["N1"]["fix"] = "rename it"' \
  'code-review: interpretation.json: items.N1.fix: must be null or one fenced code block: the opening line, some lines, the closing fence'

pr_render_rejected fix-shape "a fix that is not one fenced code block is rejected" \
  'doc["items"]["B1"]["fix"] = "if (items.isEmpty()) return List.of();"' \
  'code-review: interpretation.json: items.B1.fix: must be null or one fenced code block: the opening line, some lines, the closing fence'

pr_render_rejected fix-two-blocks "a fix with two fenced blocks is rejected" \
  'doc["items"]["B1"]["fix"] = "```ts\nx\n```\n```ts\ny\n```"' \
  'code-review: interpretation.json: items.B1.fix: must be null or one fenced code block: the opening line, some lines, the closing fence'

pr_render_accepted fix-block "a fix is one fenced block with nothing around it" \
  'doc["items"]["B1"]["fix"] = "```ts\nconst requestId = idempotencyKey(order.id);\n```"'

pr_render_rejected hedge-block "a hedge in a BLOCK draft is rejected" \
  'doc["items"]["B1"]["draft"] = doc["items"]["B1"]["draft"].replace("Could we create", "Maybe create")' \
  'code-review: interpretation.json: items.B1.draft: 1 hedge found (maybe), BLOCK allows 0'

pr_render_rejected long-draft "a draft of 43 words is rejected" \
  'doc["items"]["B1"]["draft"] += " now"' \
  'code-review: interpretation.json: items.B1.draft: 43 words outside code, the limit is 42'

pr_render_accepted span-words "words inside an inline code span are not counted" \
  'doc["items"]["B1"]["draft"] += " `one two three four five`"'

pr_render_accepted block-words "words inside a fenced code block are not counted" \
  'doc["items"]["L2"]["draft"] = "Maybe pass the retry count in as a parameter?\n```ts\n" + " ".join(["const x = 1;"] * 20) + "\n```"'

pr_render_accepted span-hedge "a hedge word inside an inline code span is not counted" \
  'doc["items"]["N1"]["draft"] = "Small one, maybe name `perhaps` roundedCents?"'

pr_render_rejected nit-two-hedges "two hedges on a NIT draft are rejected" \
  'doc["items"]["N1"]["draft"] = "Small one, maybe name `tmp` roundedCents, perhaps?"' \
  'code-review: interpretation.json: items.N1.draft: 2 hedges found (maybe, perhaps), NIT allows 1'

pr_validate_is medium-two-hedges "two hedges on a MEDIUM draft are rejected" \
  'next(i for i in items_doc["items"] if i["id"] == "B1")["severity"] = "MEDIUM"
doc["items"]["B1"]["draft"] = doc["items"]["B1"]["draft"].replace("Could we", "Maybe we").replace("timeouts included", "perhaps included")' \
  'interpretation.json: items.B1.draft: 2 hedges found (maybe, perhaps), MEDIUM allows 1'

pr_validate_is medium-one-hedge "one hedge on a MEDIUM draft is accepted (written after the budget table landed)" \
  'next(i for i in items_doc["items"] if i["id"] == "B1")["severity"] = "MEDIUM"
doc["items"]["B1"]["draft"] = doc["items"]["B1"]["draft"].replace("Could we", "Maybe we")' \
  ''

pr_render_rejected two-prose-lines "a draft with a second prose line is rejected" \
  'doc["items"]["H1"]["draft"] += "\nCould we rethrow?"' \
  'code-review: interpretation.json: items.H1.draft: must be one line of prose, optionally followed by one fenced code block and nothing else'

pr_render_rejected text-after-block "text after the fenced block of a draft is rejected" \
  'doc["items"]["L2"]["draft"] += "\nAnd one more thing."' \
  'code-review: interpretation.json: items.L2.draft: must be one line of prose, optionally followed by one fenced code block and nothing else'

pr_render_rejected two-blocks "a draft with two fenced blocks is rejected" \
  'doc["items"]["L2"]["draft"] += "\n```ts\nx\n```"' \
  'code-review: interpretation.json: items.L2.draft: must be one line of prose, optionally followed by one fenced code block and nothing else'

pr_render_rejected block-several-locations "a fenced block on an item with several locations is rejected" \
  'doc["items"]["H2"]["draft"] += "\n```ts\nx\n```"' \
  'code-review: interpretation.json: items.H2.draft: a fenced code block needs an item with exactly one location that carries a line'

pr_render_rejected block-no-location "a fenced block on an item with no location is rejected" \
  'doc["items"]["Q4"]["draft"] += "\n```ts\nx\n```"' \
  'code-review: interpretation.json: items.Q4.draft: a fenced code block needs an item with exactly one location that carries a line'

pr_validate_is block-whole-file "a fenced block on an item with a whole-file location is rejected" \
  'next(i for i in items_doc["items"] if i["id"] == "L2")["locations"] = [{"path": "src/pay.ts", "start": None, "end": None}]' \
  'interpretation.json: items.L2.draft: a fenced code block needs an item with exactly one location that carries a line'

pr_render_rejected unfetched-comment "an existing_comment id that comments.json does not hold is rejected" \
  'doc["items"]["H2"]["existing_comment"] = 9999' \
  'code-review: interpretation.json: items.H2.existing_comment: comment id 9999 is not in comments.json'

pr_render_rejected comments-absent "an existing_comment is rejected when comments.json is absent" \
  'import os; os.remove(os.path.join(os.path.dirname(path), "comments.json"))' \
  'code-review: interpretation.json: items.H2.existing_comment: must be null when comments.json is absent or not checked'

pr_validate_is comments-not-checked "an existing_comment is rejected when comments.json was not checked" \
  'comments["status"] = "not_checked"; comments["comments"] = []' \
  'interpretation.json: items.H2.existing_comment: must be null when comments.json is absent or not checked'

pr_render_rejected no-plus-one "an already-raised draft must open with +1" \
  'doc["items"]["H2"]["draft"] = "Could we rethrow after logging?"' \
  'code-review: interpretation.json: items.H2.draft: must start with "+1" when existing_comment is set'

pr_render_rejected label-quote "a quote in a node label is rejected" \
  'doc["mermaid"]["nodes"]["n1"] = "new \"rounding\" helper"' \
  "code-review: interpretation.json: mermaid.nodes.n1: label must be 1-60 characters from A-Za-z0-9 .,:/_()+=?!'-"

pr_render_rejected edge-unknown-node "an edge to an unknown node is rejected" \
  'doc["mermaid"]["edges"][0]["to"] = "n9"' \
  'code-review: interpretation.json: mermaid.edges[0]: unknown node n9'

pr_render_rejected edge-self-loop "a self-loop edge is rejected" \
  'doc["mermaid"]["edges"][0]["to"] = "n2"' \
  'code-review: interpretation.json: mermaid.edges[0]: self-loop on n2'

pr_render_rejected edge-duplicate "a duplicate edge is rejected" \
  'doc["mermaid"]["edges"].append(dict(doc["mermaid"]["edges"][0], label=None))' \
  'code-review: interpretation.json: mermaid.edges[2]: duplicate edge n2 -> n1'

pr_render_rejected edge-label "a bad character in an edge label is rejected" \
  'doc["mermaid"]["edges"][0]["label"] = "uses [x]"' \
  "code-review: interpretation.json: mermaid.edges[0].label: label must be null or 1-40 characters from A-Za-z0-9 .,:/_()+=?!'-"

pr_render_rejected node-missing "a template node with no label is rejected" \
  'del doc["mermaid"]["nodes"]["n3"]; doc["mermaid"]["edges"] = doc["mermaid"]["edges"][:1]' \
  'code-review: interpretation.json: mermaid.nodes: missing node n3'

pr_render_rejected node-unknown "a label for a node outside the template is rejected" \
  'doc["mermaid"]["nodes"]["n9"] = "extra"' \
  'code-review: interpretation.json: mermaid.nodes: unknown node n9'

pr_mermaid_is "a flowchart of the three line shapes is a valid mermaid block" \
  'flowchart TD\n  n1["src/a.ts: parse step (H1)"]\n  n2["src/b.ts: render step"]\n  n1 --> n2\n  n2 -->|uses| n1' \
  ''

pr_mermaid_is "a self-loop edge in a mermaid block is rejected" \
  'flowchart TD\n  n1["src/a.ts: parse step"]\n  n1 --> n1' \
  'mermaid: line 3: self-loop on n1'

pr_mermaid_is "a duplicate edge in a mermaid block is rejected" \
  'flowchart TD\n  n1["src/a.ts: parse step"]\n  n2["src/b.ts: render step"]\n  n1 --> n2\n  n1 -->|uses| n2' \
  'mermaid: line 5: duplicate edge n1 -> n2'

pr_mermaid_is "an edge end that no node line declares is rejected" \
  'flowchart TD\n  n1["src/a.ts: parse step"]\n  n1 --> n2' \
  'mermaid: line 3: node n2 is not declared'

pr_mermaid_is "subgraph and end lines in a mermaid block are rejected" \
  'flowchart TD\n  subgraph g\n  n1["src/a.ts: parse step"]\n  end' \
  'mermaid: line 2: subgraph and end are not allowed
mermaid: line 4: subgraph and end are not allowed'

pr_mermaid_is "a node label with a raw quote in a mermaid block is rejected" \
  'flowchart TD\n  n1["src/a.ts: say "hi""]' \
  'mermaid: line 2: not a node line, an edge line or the flowchart line'

pr_mermaid_is "a mermaid block that does not open with the flowchart line is rejected" \
  'graph TD\n  n1["src/a.ts: parse step"]' \
  'mermaid: line 1: must be "flowchart TD"'

pr_render_raw duplicate-keys "a duplicate JSON key is rejected" \
  'text = text.replace("\"prior\": [],", "\"prior\": [],\n  \"prior\": [],")' \
  'code-review: interpretation.json: $: duplicate key "prior"'

pr_render_raw invalid-json "an interpretation.json that is not JSON is rejected" \
  'text = "{"' \
  'code-review: interpretation.json: $: not valid JSON at line 1 column 2'

pr_render_rejected top-unknown-key "an unknown top-level key is rejected" \
  'doc["extra"] = 1' \
  'code-review: interpretation.json: $: unknown key "extra"'

pr_render_rejected top-missing-key "a missing top-level key is rejected" \
  'del doc["objectives"]' \
  'code-review: interpretation.json: $: missing key "objectives"'

pr_render_rejected schema-value "a wrong schema value is rejected" \
  'doc["schema"] = "pablo-code-review/interpretation/v2"' \
  'code-review: interpretation.json: schema: must be "pablo-code-review/interpretation/v1"'

pr_render_rejected objectives-empty "an empty objectives list is rejected" \
  'doc["objectives"] = []' \
  'code-review: interpretation.json: objectives: must be a non-empty list'

pr_render_rejected objective-lines "an objective that is not one non-empty line is rejected" \
  'doc["objectives"] = ["first line\nsecond line", "  "]' \
  'code-review: interpretation.json: objectives[0]: must be a single non-empty line
code-review: interpretation.json: objectives[1]: must be a single non-empty line'

pr_render_rejected item-keys "an item with an unknown key or a missing key is rejected" \
  'doc["items"]["H1"]["note"] = "x"; del doc["items"]["L1"]["example"]' \
  'code-review: interpretation.json: items.H1: unknown key "note"
code-review: interpretation.json: items.L1: missing key "example"'

pr_render_rejected explanation-empty "an empty explanation is rejected" \
  'doc["items"]["L1"]["explanation"] = "  "' \
  'code-review: interpretation.json: items.L1.explanation: must be a non-empty string'

pr_render_rejected explanation-heading "an explanation line that starts with a heading mark is rejected" \
  'doc["items"]["L1"]["explanation"] = "First line.\n# A heading"' \
  'code-review: interpretation.json: items.L1.explanation: must not have a line starting with "#"'

pr_render_rejected explanation-fence "an explanation with a code fence is rejected" \
  'doc["items"]["L1"]["explanation"] = "Use this:\n```\nx\n```"' \
  'code-review: interpretation.json: items.L1.explanation: must not contain a code fence'

pr_render_rejected example-required "a BLOCK item without an example is rejected" \
  'doc["items"]["B1"]["example"] = None' \
  'code-review: interpretation.json: items.B1.example: must be a non-empty string for BLOCK, HIGH and MEDIUM'

pr_render_rejected example-type "an example that is neither a string nor null is rejected" \
  'doc["items"]["L1"]["example"] = 5' \
  'code-review: interpretation.json: items.L1.example: must be a string or null'

pr_render_rejected draft-missing "a null draft on a non-GAP item is rejected" \
  'doc["items"]["Q4"]["draft"] = None' \
  'code-review: interpretation.json: items.Q4.draft: must be a non-empty string'

pr_validate_is prior-missing "a prior item with no status row is rejected" \
  'prior = [{"id": "r1:H1"}]; doc["prior"] = []' \
  'interpretation.json: prior: missing id r1:H1'

pr_validate_is prior-unknown "a prior row for an id the manifest does not list is rejected" \
  'doc["prior"] = [{"id": "r1:H9", "status": "open", "reason": None, "current_id": None}]' \
  'interpretation.json: prior: unknown id r1:H9'

pr_validate_is prior-duplicate "a prior id given twice is rejected" \
  'prior = [{"id": "r1:H1"}]; row = {"id": "r1:H1", "status": "open", "reason": None, "current_id": None}; doc["prior"] = [row, dict(row)]' \
  'interpretation.json: prior: duplicate id r1:H1'

pr_validate_is prior-current-id "a current_id that is not a non-FYI item, or on a row that is not open, is rejected" \
  'prior = [{"id": "r1:H1"}, {"id": "r1:H2"}]
doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": None, "current_id": "B1"}, {"id": "r1:H2", "status": "open", "reason": None, "current_id": "F1"}]' \
  'interpretation.json: prior[0].current_id: only allowed with status open
interpretation.json: prior[1].current_id: must be the id of a non-FYI item'

pr_validate_is prior-status "a prior status outside open, resolved and outdated is rejected" \
  'prior = [{"id": "r1:H1"}]
doc["prior"] = [{"id": "r1:H1", "status": "fixed", "reason": None, "current_id": None}]' \
  'interpretation.json: prior[0].status: must be open, resolved or outdated'

pr_validate_is prior-covered "prior rows that cover the manifest ids exactly once are accepted (written after the rule landed)" \
  'prior = [{"id": "r1:H1"}, {"id": "r1:B1"}]
doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": "fixed in the retry path", "current_id": None}, {"id": "r1:B1", "status": "open", "reason": None, "current_id": "B1"}]' \
  ''

pr_validate_is prior-keys "a prior row with an unknown or missing key is rejected" \
  'doc["prior"] = [{"id": "r1:H9", "status": "open", "note": "x", "current_id": None}]' \
  'interpretation.json: prior[0]: missing key "reason"
interpretation.json: prior[0]: unknown key "note"'

pr_validate_is prior-reason "a prior reason that is not one non-empty line or null is rejected" \
  'prior = [{"id": "r1:H1"}]
doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": "two\nlines", "current_id": None}]' \
  'interpretation.json: prior[0].reason: must be null or a single non-empty line'

pr_render_rejected several-violations "several violations are all reported, sorted, one per line" \
  'doc["items"]["H1"]["draft"] += "\u2014"; del doc["items"]["L1"]; doc["mermaid"]["nodes"]["n1"] = "a\"b"; doc["objectives"] = []' \
  'code-review: interpretation.json: items.H1.draft: contains an em dash (U+2014)
code-review: interpretation.json: items: missing id L1
code-review: interpretation.json: mermaid.nodes.n1: label must be 1-60 characters from A-Za-z0-9 .,:/_()+=?!'"'"'-
code-review: interpretation.json: objectives: must be a non-empty list'

pr_validate_is item-not-object "an item that is not an object is rejected" \
  'doc["items"]["H1"] = "text"' \
  'interpretation.json: items.H1: must be an object'

pr_validate_is mermaid-not-object "a mermaid section that is not an object is rejected" \
  'doc["mermaid"] = []' \
  'interpretation.json: mermaid: must be an object'

pr_validate_is mermaid-nodes-not-object "mermaid nodes that are not an object are rejected" \
  'doc["mermaid"]["nodes"] = ["n1"]' \
  'interpretation.json: mermaid.nodes: must be an object'

pr_validate_is mermaid-edges-not-list "mermaid edges that are not a list are rejected" \
  'doc["mermaid"]["edges"] = {}' \
  'interpretation.json: mermaid.edges: must be a list'

pr_validate_is mermaid-edge-not-object "a mermaid edge that is not an object is rejected" \
  'doc["mermaid"]["edges"].append("n1")' \
  'interpretation.json: mermaid.edges[2]: must be an object'

pr_validate_is prior-not-list "a prior section that is not a list is rejected" \
  'doc["prior"] = {}' \
  'interpretation.json: prior: must be a list'

pr_validate_is prior-row-not-object "a prior row that is not an object is rejected" \
  'doc["prior"] = ["r1:H1"]' \
  'interpretation.json: prior[0]: must be an object'

pr_validate_is inline-fence "a one-line draft with an inline code fence is rejected by the shape rule" \
  'doc["items"]["L1"]["draft"] = "Use ```x``` here"' \
  'interpretation.json: items.L1.draft: must be one line of prose, optionally followed by one fenced code block and nothing else'

# pr_pipeline <parent> [seed]: a fresh copy of the pipeline fixture goes through collect, finalize and render under PYTHONHASHSEED=<seed>; the report lands in <parent>/acme-widget-pr12-r1.md and render's output in <parent>/render.out.
pr_pipeline() {
  local work="$1/w" file
  mkdir -p "$work"
  cp "$pr_pipe"/manifest.json "$pr_pipe"/diff.patch "$work"/
  for file in code-reviewer code-qa tests-reviewer; do
    sed "s#@WORK@#$work#g" "$pr_pipe/$file.md" > "$work/$file.md"
  done
  cp "$pr_merge" "$work/merge.json"
  env PYTHONHASHSEED="${2:-0}" python3 "$code_review" collect "$work" > /dev/null 2>&1 &&
    env PYTHONHASHSEED="${2:-0}" python3 "$code_review" finalize "$work" > /dev/null 2>&1 &&
    cp "$pr_pipe"/interpretation.json "$pr_pipe"/comments.json "$work"/ &&
    env PYTHONHASHSEED="${2:-0}" python3 "$code_review" render "$work" > "$1/render.out" 2>&1
}

pr_golden="$FIX/pablo-code-review/pipeline/expected-report.md"
pr_blob="https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567"
pr_g="$pr_c_root/golden"
pr_pipeline "$pr_g"
status=$?
pr_rep="$pr_g/acme-widget-pr12-r1.md"
pr_report "pablo-code-review render: the report equals the golden" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_rep" "$pr_golden" && echo 1 || echo 0)" \
  "exit $status, $(diff "$pr_golden" "$pr_rep" 2>&1 | head -10)"
pr_report "pablo-code-review render: the success line names the report and the verdict" \
  "$([ "$(head -n 1 "$pr_g/render.out" 2>/dev/null)" = "code-review: report $pr_rep; verdict: BLOCK" ] && echo 1 || echo 0)" \
  "output $(cat "$pr_g/render.out" 2>/dev/null)"
pr_html="$pr_g/acme-widget-pr12-r1.html"
pr_report "pablo-code-review render: the output prints the path of the html companion and nothing else" \
  "$([ "$(cat "$pr_g/render.out" 2>/dev/null)" = "code-review: report $pr_rep; verdict: BLOCK
code-review: html $pr_html" ] && [ -s "$pr_html" ] && echo 1 || echo 0)" \
  "output $(cat "$pr_g/render.out" 2>/dev/null)"

# --show widens the report to the tiers the ladder leaves out; the widened round has its own golden.
pr_all_golden="$FIX/pablo-code-review/pipeline/expected-report-all.md"
pr_g_all="$pr_c_root/golden-all"
mkdir -p "$pr_g_all"
cp -R "$pr_g/w" "$pr_g_all/w"
pr_show_all="block,high,gap,medium,low,nit,question"
env PYTHONHASHSEED=0 python3 "$code_review" render "$pr_g_all/w" --show "$pr_show_all" > "$pr_g_all/render.out" 2>&1
status=$?
pr_rep_all="$pr_g_all/acme-widget-pr12-r1.md"
pr_report "pablo-code-review render: --show brings every tier back and the widened report equals its golden" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_rep_all" "$pr_all_golden" && echo 1 || echo 0)" \
  "exit $status, $(diff "$pr_all_golden" "$pr_rep_all" 2>&1 | head -10)"

env PYTHONHASHSEED=0 python3 "$code_review" render "$pr_g_all/w" --show veredicto > "$pr_g_all/show-bad.out" 2>&1
status=$?
pr_report "pablo-code-review render: an unknown --show value is an invocation error" \
  "$([ "$status" -eq 2 ] && grep -q '^code-review: --show takes severities' "$pr_g_all/show-bad.out" && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_g_all/show-bad.out")"

# pr_py <script> <args>...: runs a Python check over files, prints 1 or 0.
pr_py() {
  python3 - "$@" <<'PY' 2>&1 || echo 0
import json, re, sys
exec(sys.argv[1])
PY
}

# The divider: one `---` between consecutive finding blocks of the Explanation, none before the first or after the last.
pr_divider_check='
def check(path):
    text = open(path).read()
    lines = text.split("\n")
    start = lines.index("## Explanation")
    body = lines[start + 1 :]
    heads = [n for n, line in enumerate(body) if re.match(r"### [A-Z]+[0-9]+ ", line)]
    bars = [n for n, line in enumerate(body) if line == "---"]
    if len(bars) != len(heads) - 1 or not heads or body[0].startswith("---"):
        return 0
    if any(not (body[n - 1] == "" and body[n + 1] == "") for n in bars):
        return 0
    if any(not (heads[k] < bars[k] < heads[k + 1]) for k in range(len(bars))):
        return 0
    if text.rstrip("\n").endswith("---") or lines.count("---") != len(bars) + 2:
        return 0
    return 1
'
pr_report "pablo-code-review render: the default report has one divider between findings, none before the first or after the last" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_divider_check" "$pr_rep")" "divider count or position wrong"
pr_report "pablo-code-review render: the widened report has one divider between findings, none before the first or after the last" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_divider_check" "$pr_rep_all")" "divider count or position wrong"
pr_report "pablo-code-review render: the front matter of a report with dividers still reads back" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_model; d = review_model.read_front_matter(open(sys.argv[3]).read()); print(1 if d["round"] == 1 and d["head_sha"].startswith("0123456") else 0)' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_rep_all")" "front matter unreadable"

# The html companion: it carries every tier, whatever the .md shows, and embeds the report text without its front matter.
pr_html_payload='
def payload(path):
    page = open(path).read()
    found = re.findall(r"<script type=\"application/json\" id=\"report\">(.*?)</script>", page, re.S)
    return json.loads(found[0]) if len(found) == 1 else None
def without_front(path):
    lines = open(path).read().split("\n")
    body = "\n".join(lines[lines.index("---", 1) + 1 :]).lstrip("\n")
    return re.sub(r"^## \[Open the interactive version \(HTML\)\]\(\./[^()\s]+\.html\)\n\n", "", body, count=1, flags=re.M)
'
pr_report "pablo-code-review render: the html payload is the widened report minus its front matter, and equals the golden of every tier" \
  "$(pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a == without_front(sys.argv[4]) and a is not None and a.startswith(\"# Verdict: BLOCK (\") else 0)" "$pr_html_payload" "$pr_html" "$FIX/pablo-code-review/pipeline/expected-report-all.md")" "payload differs"
pr_report "pablo-code-review render: the html carries tiers the default .md leaves out" \
  "$(grep -q '^### L1 LOW' "$pr_html" 2>/dev/null; [ $? -ne 0 ] && echo 0 || echo 1)" "html lacks the LOW item"
pr_report "pablo-code-review render: the default .md still hides the tiers the html carries" \
  "$(grep -q '^## Not shown' "$pr_rep" && ! grep -q '^### L1 LOW' "$pr_rep" && echo 1 || echo 0)" "md changed"
pr_report "pablo-code-review render: the html pins marked and mermaid to exact versions on jsdelivr" \
  "$(grep -q 'src="https://cdn.jsdelivr.net/npm/marked@[0-9][0-9.]*/lib/marked.umd.min.js"' "$pr_html" && grep -q 'src="https://cdn.jsdelivr.net/npm/mermaid@[0-9][0-9.]*/dist/mermaid.min.js"' "$pr_html" && [ "$(grep -c 'src="https://cdn.jsdelivr.net/npm/\(marked\|mermaid\)@' "$pr_html")" = 2 ] && ! grep -Eq '@(latest|next|[0-9]+)/' "$pr_html" && echo 1 || echo 0)" "unpinned or missing script"
pr_report "pablo-code-review render: the html pins the versions the renderer records" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render as r; page = open(sys.argv[3]).read(); print(1 if "marked@" + r.MARKED_VERSION + "/" in page and "mermaid@" + r.MERMAID_VERSION + "/" in page and re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", r.MARKED_VERSION) and re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", r.MERMAID_VERSION) else 0)' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_html")" "version mismatch"
pr_report "pablo-code-review render: the html page structure: noscript fallback, mermaid initialised without autostart, collapsible findings and expand/collapse buttons" \
  "$([ "$(grep -c '<noscript><pre>' "$pr_html")" = 1 ] && grep -q 'startOnLoad: false' "$pr_html" && grep -q 'mermaid.run(' "$pr_html" && grep -q 'document.createElement("details")' "$pr_html" && grep -q 'Expand all' "$pr_html" && grep -q 'Collapse all' "$pr_html" && grep -q 'prefers-color-scheme: dark' "$pr_html" && [ "$(grep -c 'createElement("details")' "$pr_html")" = 1 ] && ! grep -q 'OPEN_FINDING' "$pr_html" && grep -q 'querySelectorAll("#out > details")' "$pr_html" && echo 1 || echo 0)" "structure string missing"

# --show adds to the tier already shown: asking for LOW never drops the default tier.
pr_g_low="$pr_c_root/golden-show-low"
mkdir -p "$pr_g_low"
cp -R "$pr_g/w" "$pr_g_low/w"
env PYTHONHASHSEED=0 python3 "$code_review" render "$pr_g_low/w" --show low > "$pr_g_low/render.out" 2>&1
status=$?
pr_rep_low="$pr_g_low/acme-widget-pr12-r1.md"
pr_report "pablo-code-review render: --show adds the tier it names and keeps the one shown" \
  "$([ "$status" -eq 0 ] && grep -qxF -- '### B1 BLOCK pay.ts:30-32: a retry after a gateway timeout charges the card twice' "$pr_rep_low" && grep -qxF -- '### L1 LOW order.ts:15: Branch a | b can be one lookup' "$pr_rep_low" && ! grep -qxF -- '### N1 NIT new-util.ts:3: Rename tmp to roundedCents' "$pr_rep_low" && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_g_low/render.out")"

# A diff byte outside UTF-8 survives the render: it is read as surrogateescape, like prepare wrote it.
pr_g_bytes="$pr_c_root/golden-bytes"
mkdir -p "$pr_g_bytes"
cp -R "$pr_g/w" "$pr_g_bytes/w"
printf '\377\n' >> "$pr_g_bytes/w/diff.patch"
env PYTHONHASHSEED=0 python3 "$code_review" render "$pr_g_bytes/w" > "$pr_g_bytes/render.out" 2>&1
status=$?
pr_report "pablo-code-review render: a byte outside UTF-8 in the diff does not stop the report" \
  "$([ "$status" -eq 0 ] && [ -f "$pr_g_bytes/acme-widget-pr12-r1.md" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_g_bytes/render.out")"

pr_d1="$(cd "$(mktemp -d)" && pwd -P)"
pr_d2="$(cd "$(mktemp -d)" && pwd -P)"
pr_pipeline "$pr_d1" 1
status1=$?
pr_pipeline "$pr_d2" 2
status2=$?
pr_report "pablo-code-review render: two full runs are byte-identical" \
  "$([ "$status1" -eq 0 ] && [ "$status2" -eq 0 ] && cmp -s "$pr_d1/acme-widget-pr12-r1.md" "$pr_d2/acme-widget-pr12-r1.md" && echo 1 || echo 0)" \
  "exit $status1/$status2, $(diff "$pr_d1/acme-widget-pr12-r1.md" "$pr_d2/acme-widget-pr12-r1.md" 2>&1 | head -10)"
rm -rf "$pr_d1" "$pr_d2"

# Both reports name the three reviewers with their verdicts, in one fixed order.
pr_agents_line="- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, tests-reviewer UNSOUND"
pr_report "pablo-code-review render: the report names the three reviewers with their verdicts, in one fixed order" \
  "$(grep -qxF -- "$pr_agents_line" "$pr_rep" && grep -qxF -- "$pr_agents_line" "$FIX/pablo-code-review/pipeline/expected-findings.md" && echo 1 || echo 0)" \
  "report: $(grep -n '^- Agents' "$pr_rep" 2>&1 | head -3)"

# pr_test_rows <name>: the finalized round at $pr_c_root/<name>/w with one tests-reviewer test row and one tests-reviewer gap added to its items.json, in the shape the parser gives them; prints the work dir.
pr_test_rows() {
  mkdir -p "$pr_c_root/$1"
  cp -R "$pr_g/w" "$pr_c_root/$1/w"
  python3 - "$pr_c_root/$1/w/items.json" <<'PY'
import json, sys
path = sys.argv[1]
doc = json.load(open(path))


def member(key, ref, agent_severity, severity, title, location, fields):
    return {"agent_severity": agent_severity, "demoted_from": None, "fields": fields, "key": key,
            "locations": [location], "ref": ref, "severity": severity, "source": "tests-reviewer", "title": title}


gap_at = {"end": 12, "path": "src/order.ts", "start": 12}
row_at = {"end": 14, "path": "tests/checkout.spec.ts", "start": 14}
gap_title = "a discount above the subtotal → a total of zero (boundary)"
row_title = "the total of a two-currency cart (MUTABLE)"
doc["items"] += [
    {"demoted_from": None, "id": "G3", "location": "src/order.ts:12", "locations": [gap_at], "merge_reason": None,
     "members": [member("tr.G1", "gap 1", "HIGH", "GAP", gap_title, gap_at, [["Tier", "HIGH"]])],
     "severity": "GAP", "sources": ["tests-reviewer"], "title": gap_title},
    {"demoted_from": None, "id": "F3", "location": "—", "locations": [], "merge_reason": None,
     "members": [member("tr.T1", "test row 1", "MUTABLE", "FYI", row_title, row_at,
                        [["Mutation", "src/order.ts:12: `total -= discount` → `total -= 0` → no assertion of the suite fails"],
                         ["Assertion", "expect(total(items, \"USD\")).toBe(20) fails"]])],
     "severity": "FYI", "sources": ["tests-reviewer"], "title": row_title},
]
doc["counts"]["GAP"] += 1
doc["counts"]["FYI"] += 1
json.dump(doc, open(path, "w"), indent=2, sort_keys=True)
PY
  echo "$pr_c_root/$1/w"
}

dir="$(pr_test_rows test-rows)"
out="$(python3 "$code_review" findings "$dir" 2>&1)"
status=$?
found="$pr_c_root/test-rows/acme-widget-pr12-r1-findings.md"
pr_report "pablo-code-review findings: a tests-reviewer test row is an FYI item titled with its name and its verdict" \
  "$([ "$status" -eq 0 ] && grep -qxF -- '| F3 | — | tests-reviewer | the total of a two-currency cart (MUTABLE) |' "$found" && echo 1 || echo 0)" \
  "exit $status, output '$out', matches: $(grep -n 'F3' "$found" 2>&1 | head -3)"
pr_report "pablo-code-review findings: a tests-reviewer gap is a GAP item that prints its severity and its tier" \
  "$([ "$status" -eq 0 ] && grep -qxF -- '### G3 GAP order.ts:12: a discount above the subtotal → a total of zero (boundary)' "$found" && grep -qxF -- '- Tier: HIGH' "$found" && echo 1 || echo 0)" \
  "exit $status, output '$out', matches: $(grep -n 'G3\|- Tier' "$found" 2>&1 | head -5)"

# pr_render_expr <label> <python expression over review_render> <expected>: one pure function of the renderer, printed.
pr_render_expr() {
  want "pablo-code-review render: $1" || return 0
  local got
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$2" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import review_render
print(eval(sys.argv[2]))
PY
)"
  pr_report "pablo-code-review render: $1" "$([ "$got" = "$3" ] && echo 1 || echo 0)" "got '$got', want '$3'"
}

pr_has() { [ -f "$pr_rep" ] && grep -qxF -- "$1" "$pr_rep"; }
pr_has_all() { [ -f "$pr_rep_all" ] && grep -qxF -- "$1" "$pr_rep_all"; }
pr_report "pablo-code-review render: a pipe in a table cell is escaped" \
  "$(pr_has_all '| L1 | LOW | [order.ts:15]('"$pr_blob"'/src/order.ts#L15) | code-reviewer | Branch a \| b can be one lookup |' && echo 1 || echo 0)" "line missing"
pr_report "pablo-code-review render: a demoted item prints the outside-the-diff line" \
  "$(pr_has_all 'Outside the diff: reported as HIGH' && echo 1 || echo 0)" "line missing"
pr_report "pablo-code-review render: a draft with a code block renders as a quoted fenced block" \
  "$([ "$(grep -cxF -- '> ```ts' "$pr_rep_all" 2>/dev/null)" = 1 ] && pr_has_all '> function retry(count: number): number {' && pr_has_all '> ```' && pr_has_all '> Draft comment: Maybe pass the retry count in as a parameter instead of reading the module variable?' && echo 1 || echo 0)" "block missing"
pr_report "pablo-code-review render: the fragment of the diff sits under the item title" \
  "$(pr_has '```ts' && pr_has '+    if (receipt.ok) return receipt;' && pr_has '   return failed(order);' && echo 1 || echo 0)" "fragment missing"
pr_report "pablo-code-review render: the suggested fix sits under the example" \
  "$([ "$(grep -cxF -- 'Suggested fix:' "$pr_rep" 2>/dev/null)" = 5 ] && pr_has 'const requestId = idempotencyKey(order.id);' && echo 1 || echo 0)" "fix block missing"
pr_report "pablo-code-review render: an item whose location is outside the diff carries no fragment" \
  "$([ "$(awk '/^### Q3 QUESTION/,/^### Q4 QUESTION/' "$pr_rep_all" | grep -cx '```')" = 0 ] && echo 1 || echo 0)" "fragment present"
pr_report "pablo-code-review render: the default tiers leave the lower ones out and name them at the end" \
  "$([ "$(grep -cx '^### B1 BLOCK pay.ts:30-32: a retry after a gateway timeout charges the card twice' "$pr_rep")" = 1 ] && ! grep -qx '### L1 LOW order.ts:15: Branch a | b can be one lookup' "$pr_rep" && pr_has '## Not shown' && pr_has '- LOW: 2 items (L1, L2); ask "show the LOW items"' && pr_has '- NIT: 1 item (N1); ask "show the NIT items"' && pr_has '- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"' && echo 1 || echo 0)" "tier filter did not hold"
pr_report "pablo-code-review render: the machine half of the round is written beside the report" \
  "$([ -f "$pr_g/acme-widget-pr12-r1.items.json" ] && [ "$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["items"]))' "$pr_g/acme-widget-pr12-r1.items.json")" = 12 ] && ! grep -q '^items: ' "$pr_rep" && echo 1 || echo 0)" "machinery file missing or the header still carries the items"
pr_report "pablo-code-review render: the published report carries the synthesis, not the fields of each agent" \
  "$([ -f "$pr_rep" ] && ! grep -qx '\*\*code-qa #1\*\*' "$pr_rep" && ! grep -q '^- Failure scenario: ' "$pr_rep" && echo 1 || echo 0)" "member fields present"
pr_report "pablo-code-review findings: the mechanical report still carries the fields of each agent" \
  "$(grep -qxF -- '**code-qa #1**' "$FIX/pablo-code-review/pipeline/expected-findings.md" && echo 1 || echo 0)" "member fields missing"

pr_render_expr "a node shows the file name when no other file shares it" \
  'review_render.short_paths(["a/b/c.ts", "a/d.ts"])' \
  "{'a/b/c.ts': 'c.ts', 'a/d.ts': 'd.ts'}"

pr_render_expr "a node shows its directory when two files share the file name" \
  'review_render.short_paths(["x/i.md", "y/i.md"])' \
  "{'x/i.md': 'x/i.md', 'y/i.md': 'y/i.md'}"

pr_render_expr "a node text longer than the budget drops the ids" \
  'review_render.node_text("f.py", "x" * 70, ["H1"])' \
  "f.py: $(printf 'x%.0s' $(seq 70))"

pr_render_expr "a node text longer than the budget is cut with an ellipsis" \
  'review_render.node_text("f.py", "y" * 90, [])' \
  "f.py: $(printf 'y%.0s' $(seq 71))..."

pr_report "pablo-code-review render: no node line of the golden exceeds the budget" \
  "$([ "$(awk '/^```mermaid/,/^```$/' "$pr_rep" | awk 'length > 84' | wc -l | tr -d ' ')" = 0 ] && echo 1 || echo 0)" "a node line is too wide"

# --add brings one tier into a report already delivered and writes only what it brings.
pr_g_add="$pr_c_root/golden-add"
mkdir -p "$pr_g_add"
cp -R "$pr_g_all/w" "$pr_g_add/w"
env PYTHONHASHSEED=0 python3 "$code_review" render "$pr_g_add/w" --add question > "$pr_g_add/render.out" 2>&1
status=$?
pr_rep_add="$pr_g_add/acme-widget-pr12-r1-added.md"
pr_report "pablo-code-review render: --add writes only the tier it brings and the updated Not shown list" \
  "$([ "$status" -eq 0 ] && [ -f "$pr_rep_add" ] && grep -qx '## Added: QUESTION' "$pr_rep_add" && grep -qF -- '| Q1 | QUESTION | [new-util.ts:5]('"$pr_blob"'/src/new-util.ts#L5) | ' "$pr_rep_add" && ! grep -q '^| B1 |' "$pr_rep_add" && grep -qx '## Not shown' "$pr_rep_add" && grep -qx -- '- NIT: 1 item (N1); ask "show the NIT items"' "$pr_rep_add" && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_g_add/render.out")"

pr_report "pablo-code-review render: --add leaves the report itself carrying the tier it brought" \
  "$([ "$status" -eq 0 ] && grep -qxF -- '### Q1 QUESTION new-util.ts:5: Does roundCents run for a 25.005 input? Impact: a one cent difference in totals - read the ticket section on rounding' "$pr_g_add/acme-widget-pr12-r1.md" && echo 1 || echo 0)" "the widened report is missing the tier"

env PYTHONHASHSEED=0 python3 "$code_review" render "$pr_g_add/w" --show low --add question > "$pr_g_add/both.out" 2>&1
status=$?
pr_report "pablo-code-review render: --show and --add together are refused" \
  "$([ "$status" -eq 2 ] && grep -q '^code-review: --show and --add' "$pr_g_add/both.out" && echo 1 || echo 0)" "exit $status, output $(cat "$pr_g_add/both.out")"

pr_report "pablo-code-review render: a report that shows every tier carries no Not shown section" \
  "$([ -f "$pr_rep_all" ] && ! grep -qx '## Not shown' "$pr_rep_all" && echo 1 || echo 0)" "section present"
pr_report "pablo-code-review render: the already-raised line carries author, link and status" \
  "$(pr_has 'Already raised by jdoe (https://git.example.test/acme/widget/pull/12#discussion_r9001, resolved)' && echo 1 || echo 0)" "line missing"
pr_report "pablo-code-review render: no working tree line when the worktree is at the reviewed head" \
  "$([ -f "$pr_rep" ] && ! grep -q '^- Working tree' "$pr_rep" && echo 1 || echo 0)" "line present or no report"

# pr_variant <name> <python statements over doc, items_doc, manifest, comments, work>: renders a copy of the base work dir after the statements rewrite its files (comments = None removes comments.json); sets $status, $pr_render_out and $pr_vrep, the report path.
pr_variant() {
  local dir="$pr_c_root/render-$1/work"
  mkdir -p "$pr_c_root/render-$1"
  cp -R "$pr_r_base" "$dir"
  python3 - "$dir" "$2" <<'PY'
import json, os, sys
work, code = sys.argv[1:]
def load(name):
    with open(work + "/" + name) as stream:
        return json.load(stream)
doc, items_doc, manifest, comments = load("interpretation.json"), load("items.json"), load("manifest.json"), load("comments.json")
exec(code)
for name, value in (("interpretation.json", doc), ("items.json", items_doc), ("manifest.json", manifest), ("comments.json", comments)):
    if value is None:
        if os.path.exists(work + "/" + name):
            os.remove(work + "/" + name)
    else:
        with open(work + "/" + name, "w") as stream:
            json.dump(value, stream, indent=2)
PY
  python3 "$code_review" render "$dir" > "$dir.out" 2>&1
  status=$?
  pr_render_out="$(cat "$dir.out")"
  pr_vrep="$pr_c_root/render-$1/acme-widget-pr12-r1.md"
}
# pr_variant_has <name> <label> <python statements> <line>...: the report of the variant holds each line exactly once as a whole line.
pr_variant_has() {
  local name="$1" label="$2" code="$3" ok=1 line
  shift 3
  want "pablo-code-review render: $label" || return 0
  pr_variant "$name" "$code"
  [ "$status" -eq 0 ] || ok=0
  for line in "$@"; do
    [ "$(grep -cxF -- "$line" "$pr_vrep" 2>/dev/null)" = 1 ] || ok=0
  done
  pr_report "pablo-code-review render: $label" "$ok" "exit $status, output $pr_render_out"
}
# pr_variant_golden <name> <label> <python statements>: the report of the variant equals the golden.
pr_variant_golden() {
  want "pablo-code-review render: $2" || return 0
  pr_variant "$1" "$3"
  pr_report "pablo-code-review render: $2" \
    "$([ "$status" -eq 0 ] && cmp -s "$pr_vrep" "$pr_golden" && echo 1 || echo 0)" \
    "exit $status, $(diff "$pr_golden" "$pr_vrep" 2>&1 | head -10)"
}

pr_variant_has working-tree "the working tree line appears when the worktree is not at the reviewed head" \
  'manifest["worktree_head"] = "fedcba9876543210fedcba9876543210fedcba98"' \
  '- Working tree: fedcba9, not the reviewed head 0123456'

pr_variant_has comments-not-checked "the existing comments line appears when the comments were not checked" \
  'comments = {"schema": "pablo-code-review/comments/v1", "status": "not_checked", "reason": "gh api failed", "resolved_state": False, "comments": [], "candidates": {}}
doc["items"]["H2"]["existing_comment"] = None' \
  '- Existing comments: not checked (gh api failed)'

pr_variant_has only-fyi "a report with only FYI items says no findings and still lists them" \
  'items_doc["items"] = [i for i in items_doc["items"] if i["severity"] == "FYI"]
items_doc["counts"] = {k: (v if k == "FYI" else 0) for k, v in items_doc["counts"].items()}
items_doc["verdict"] = "PASS"
for node in items_doc["nodes"]:
    node["ids"] = []
doc["items"] = {}' \
  'No findings.' \
  '### FYI (not counted)' \
  '| ID | Location | Sources | Title |' \
  '| F1 | — | code-reviewer | A dependency version moved in the lockfile |' \
  '| F2 | — | code-reviewer | Data: package cycle between src/order.ts and src/other.ts |' \
  '# Verdict: PASS (0 block, 0 high, 0 medium, 0 low, 0 nit, 0 gap, 0 question; FYI not counted: 2)'

pr_variant_has fyi-escape "an FYI title with a pipe is escaped in its table row and the old bullet form is gone" \
  'next(i for i in items_doc["items"] if i["severity"] == "FYI")["title"] = "Lock | file moved"' \
  '| ID | Location | Sources | Title |' \
  '| F1 | — | code-reviewer | Lock \| file moved |'
pr_report "pablo-code-review render: the FYI section holds a table with one row per FYI item and no bullet" \
  "$(pr_py 'text = open(sys.argv[2]).read().split("\n"); n = text.index("### FYI (not counted)"); rows = []; k = n + 1
while k < len(text) and text[k].startswith("|"):
    rows.append(text[k]); k += 1
print(1 if rows[0] == "| ID | Location | Sources | Title |" and rows[1] == "|---|---|---|---|" and len(rows) == 4 and not any(l.startswith("- F") for l in text) else 0)' "$pr_rep")" "FYI table wrong"
pr_variant script-in-finding \
  'doc["items"]["H1"]["explanation"] = "Quote </script><script>alert(1)</script> and <!-- here <img src=x onerror=alert(2)>"
next(i for i in items_doc["items"] if i["id"] == "H1")["title"] = "T </script><script>alert(3)</script>"'
pr_xss_html="${pr_vrep%.md}.html"
pr_report "pablo-code-review render: a finding with </script> and <script> does not become live markup in the html" \
  "$([ "$status" -eq 0 ] && [ -s "$pr_xss_html" ] && ! grep -qF '<script>alert' "$pr_xss_html" && ! grep -qF '<!--' "$pr_xss_html" && ! grep -qF '<img src=x' "$pr_xss_html" && [ "$(grep -o '</script>' "$pr_xss_html" | wc -l | tr -d ' ')" = 8 ] && [ "$(grep -o '<script' "$pr_xss_html" | wc -l | tr -d ' ')" = 8 ] && grep -qF '&lt;script&gt;alert(1)' "$pr_xss_html" && echo 1 || echo 0)" \
  "exit $status, output $pr_render_out"
pr_report "pablo-code-review render: the escaped payload still round-trips to the widened report text, script markup included" \
  "$(pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a is not None and '</script><script>alert(1)</script>' in a and '<!-- here' in a else 0)" "$pr_html_payload" "$pr_xss_html")" "payload lost the text"
pr_report "pablo-code-review render: the html renderer neutralizes raw html tokens and javascript links" \
  "$(grep -q 'html: (token) => escapeHtml(token.text)' "$pr_xss_html" && grep -q 'SAFE_URL = /^https?:' "$pr_xss_html" && grep -q '!SAFE_URL.test(token.href)) token.href = ""' "$pr_xss_html" && ! grep -q 'javascript:' "$pr_xss_html" && echo 1 || echo 0)" "sanitizer missing"
pr_variant bad-interpretation 'del doc["mermaid"]["edges"][0]["from"]'
pr_report "pablo-code-review render: no html is written when the render fails validation" \
  "$([ "$status" -eq 1 ] && [ ! -e "$pr_vrep" ] && [ ! -e "${pr_vrep%.md}.html" ] && echo 1 || echo 0)" "exit $status"

# The header: the verdict is the first line of the body, and what was reviewed moves into the list under it.
pr_header_check='
def check(path, title, html=None):
    lines = open(path).read().split("\n")
    body = [l for l in lines[lines.index("---", 1) + 1 :] if l != ""]
    first = body[0]
    verdict = re.fullmatch(r"# Verdict: (BLOCK|HIGH|NEEDS WORK|PASS|[A-Z ]+) \(1 block, 2 high, 0 medium, 2 low, 1 nit, 2 gap, 4 question; FYI not counted: 2\)", first)
    bullets = [l for l in body[1:] if l.startswith("- ")]
    if html:
        if body[1] != "## [Open the interactive version (HTML)](./" + html + ")":
            return 0
        body = body[:1] + body[2:]
    ok = verdict and body[1].startswith("- Round: r1 ") and body[2] == "- " + title + ": https://git.example.test/acme/widget/pull/12" and body[3].startswith("- Agents: ")
    ok = ok and not any(l.startswith("- Verdict:") or l.startswith("# PR review") or l.startswith("# Code review findings") for l in body)
    return 1 if ok and len([l for l in body if l.startswith("# ")]) == 1 else 0
'
pr_report "pablo-code-review render: the first line of the report body is the verdict heading and the PR review bullet follows the round" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3], \"PR review\", \"acme-widget-pr12-r1.html\"))" "$pr_header_check" "$pr_rep")" "header wrong"
pr_report "pablo-code-review render: the widened report carries the same header" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3], \"PR review\", \"acme-widget-pr12-r1.html\"))" "$pr_header_check" "$pr_rep_all")" "header wrong"
pr_report "pablo-code-review findings: the mechanical report carries the same header with its own bullet" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3], \"Code review findings\"))" "$pr_header_check" "$FIX/pablo-code-review/pipeline/expected-findings.md")" "header wrong"
pr_report "pablo-code-review render: the subtitle under the verdict links by relative path to the html written beside the report" \
  "$([ "$(grep -c '^## \[Open the interactive version (HTML)\](\./' "$pr_rep")" = 1 ] && [ "$(grep -c '^## \[Open the interactive version (HTML)\](\./' "$pr_rep_all")" = 1 ] && [ "$(sed -n '/^## \[Open the interactive/p' "$pr_rep")" = "## [Open the interactive version (HTML)](./$(basename "$pr_html"))" ] && [ "$(dirname "$pr_html")" = "$(dirname "$pr_rep")" ] && [ -s "$pr_html" ] && [ "$(sed -n '10,12p' "$pr_rep" | grep -c .)" = 2 ] && echo 1 || echo 0)" "subtitle missing, misplaced or pointing elsewhere"
pr_report "pablo-code-review render: the html payload does not carry the subtitle, and the html is not linked to itself" \
  "$(pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a is not None and 'Open the interactive version' not in a and a.startswith('# Verdict: ') and a.split(chr(10))[2].startswith('- Round: ') else 0)" "$pr_html_payload" "$pr_html")" "payload carries the subtitle"
pr_report "pablo-code-review findings and added part: the files with no html beside them carry no subtitle" \
  "$(! grep -q 'interactive version' "$FIX/pablo-code-review/pipeline/expected-findings.md" && ! grep -q 'interactive version' "$pr_rep_add" && echo 1 || echo 0)" "subtitle present"
pr_report "pablo-code-review render: the html title is the PR review line, not the verdict" \
  "$(grep -q '^<title>PR review: https://git.example.test/acme/widget/pull/12</title>$' "$pr_html" && echo 1 || echo 0)" "title wrong"

# Locations: short names and links to the head.
pr_places='review_render.Places({"src/a.ts": "a.ts", "src/my file#1.ts": "my file#1.ts", "src/a|b_c.ts": "a|b_c.ts", "x/i.md": "x/i.md"}, %s, "abc123")'
pr_render_expr "a location of a pull request links to the blob at the head with its line range" \
  "${pr_places/\%s/\"https://github.com/org/repo\"}.link(review_render.Location(\"src/a.ts\", 30, 32))" \
  '[a.ts:30-32](https://github.com/org/repo/blob/abc123/src/a.ts#L30-L32)'
pr_render_expr "a single line links with #L<n> and a location with no line links with no fragment" \
  "${pr_places/\%s/\"https://github.com/org/repo\"}.link(review_render.Location(\"src/a.ts\", 7, 7)) + ' ' + ${pr_places/\%s/\"https://github.com/org/repo\"}.link(review_render.Location(\"src/a.ts\", None, None))" \
  '[a.ts:7](https://github.com/org/repo/blob/abc123/src/a.ts#L7) [a.ts](https://github.com/org/repo/blob/abc123/src/a.ts)'
pr_render_expr "a path with a space and a # is URL-encoded in the link and kept readable in its text" \
  "${pr_places/\%s/\"https://git.example.test/org/repo\"}.link(review_render.Location(\"src/my file#1.ts\", 3, 5))" \
  '[my file#1.ts:3-5](https://git.example.test/org/repo/blob/abc123/src/my%20file%231.ts#L3-L5)'
pr_render_expr "a repository with no web URL shows the short name as plain text" \
  "${pr_places/\%s/None}.link(review_render.Location(\"src/a.ts\", 30, 32))" \
  'a.ts:30-32'
pr_render_expr "a table cell links the short name, escapes Markdown characters of its text and encodes the path in the url" \
  "review_render.location_cell({'location': 'src/a_b*c.ts:9', 'locations': [{}, {}]}, review_render.Places({'src/a_b*c.ts': 'a_b*c.ts'}, 'https://h/o/r', 'abc123'))" \
  '[a\_b\*c.ts:9](https://h/o/r/blob/abc123/src/a_b%2Ac.ts#L9) (+1)'
pr_render_expr "a pipe in the link text is escaped by the table cell and encoded in the url" \
  "review_render.cell(${pr_places/\%s/\"https://h/o/r\"}.link(review_render.Location(\"src/a|b_c.ts\", 9, 9)))" \
  '[a\|b\_c.ts:9](https://h/o/r/blob/abc123/src/a%7Cb_c.ts#L9)'
pr_render_expr "a location with no path stays plain" \
  "${pr_places/\%s/\"https://h/o/r\"}.primary('—') + review_render.location_cell({'location': '—', 'locations': []}, ${pr_places/\%s/\"https://h/o/r\"})" \
  '——'
pr_render_expr "the web URL of a pull request target comes from its URL parts, with no stored key needed" \
  'review_render.manifest_web_base({"target": {"kind": "pr", "host": "github.twdcgrid.net", "org": "O", "repo": "r", "text": "x"}})' \
  'https://github.twdcgrid.net/O/r'
pr_render_expr "the web URL of a range target is the stored web_base, and none when the key is absent" \
  'review_render.manifest_web_base({"target": {"kind": "range"}, "web_base": "https://h/o/r"}), review_render.manifest_web_base({"target": {"kind": "range"}})' \
  "('https://h/o/r', None)"
pr_render_expr "an https remote gives its web URL without .git and without credentials" \
  'review_render.web_base_from_remote("https://user:tok" + chr(64) + "git.example.test/acme/widget.git\n"), review_render.web_base_from_remote("https://git.example.test/acme/widget/")' \
  "('https://git.example.test/acme/widget', 'https://git.example.test/acme/widget')"
pr_render_expr "an ssh remote gives its https web URL, in scp form and in ssh:// form" \
  'review_render.web_base_from_remote("git" + chr(64) + "git.example.test:acme/widget.git"), review_render.web_base_from_remote("ssh://git" + chr(64) + "git.example.test:2222/acme/widget.git"), review_render.web_base_from_remote("git.example.test:acme/widget")' \
  "('https://git.example.test/acme/widget', 'https://git.example.test/acme/widget', 'https://git.example.test/acme/widget')"
pr_render_expr "a remote that names no host and repository gives no web URL" \
  'review_render.web_base_from_remote("/srv/git/widget.git"), review_render.web_base_from_remote("ftp://host/o/r"), review_render.web_base_from_remote(""), review_render.web_base_from_remote("https://host/onlyone")' \
  "(None, None, None, None)"
pr_render_expr "two paths that share a file name show their parent directory, and deeper when the parents also match" \
  'review_render.short_paths(["a/x/i.md", "b/x/i.md", "c/j.md", "i.md"])' \
  "{'a/x/i.md': 'a/x/i.md', 'b/x/i.md': 'b/x/i.md', 'c/j.md': 'j.md', 'i.md': 'i.md'}"

# The links of a real round: the manifest target gives the base, and a range target uses what prepare stored.
pr_variant_has link-pr "a pull request round links each location to the head in every table and Locations line" \
  '' \
  "| B1 | BLOCK | [pay.ts:30-32]($pr_blob/src/pay.ts#L30-L32) | code-qa | a retry after a gateway timeout charges the card twice |" \
  "Locations: [order.ts:10-14]($pr_blob/src/order.ts#L10-L14), [order.ts:12]($pr_blob/src/order.ts#L12)" \
  "| G2 | GAP | — | code-qa | src/new-util.ts has no test |" \
  "| F1 | — | code-reviewer | A dependency version moved in the lockfile |" \
  "### G2 GAP —: src/new-util.ts has no test"
pr_variant_has link-old-manifest "a pull request manifest with no web_base key still gets links" \
  'manifest.pop("web_base", None)' \
  "| G1 | GAP | [order.ts:10]($pr_blob/src/order.ts#L10) | code-qa | checkout with a discount code is tested, the discount above the subtotal is not |"
pr_variant_has link-range-stored "a range round links with the web_base prepare stored" \
  'manifest["target"] = {"kind": "range", "text": "main..feature", "repo": "widget"}; manifest["web_base"] = "https://git.example.test/acme/widget"' \
  "| G1 | GAP | [order.ts:10]($pr_blob/src/order.ts#L10) | code-qa | checkout with a discount code is tested, the discount above the subtotal is not |"
pr_variant_has link-range-none "a range round with no web_base shows short names as plain text, without an error" \
  'manifest["target"] = {"kind": "range", "text": "main..feature", "repo": "widget"}; manifest.pop("web_base", None)' \
  "| B1 | BLOCK | pay.ts:30-32 | code-qa | a retry after a gateway timeout charges the card twice |" \
  "Locations: order.ts:10-14, order.ts:12"
pr_report "pablo-code-review render: a round with no web URL has no link in the report" \
  "$([ "$status" -eq 0 ] && ! grep -q '](http' "$pr_vrep" && echo 1 || echo 0)" "a link was written"
pr_variant_has short-collision "two paths of the report with the same file name show their directory in the tables, the heading, the Locations line and the diagram" \
  'item = next(i for i in items_doc["items"] if i["id"] == "H2"); item["location"] = "lib/order.ts:12"; item["locations"] = [{"path": "lib/order.ts", "start": 10, "end": 14}, {"path": "lib/order.ts", "start": 12, "end": 12}]' \
  "| H2 | HIGH | [lib/order.ts:12]($pr_blob/lib/order.ts#L12) (+1) | code-qa, code-reviewer | The catch block returns an empty total |" \
  "| G1 | GAP | [src/order.ts:10]($pr_blob/src/order.ts#L10) | code-qa | checkout with a discount code is tested, the discount above the subtotal is not |" \
  "### H2 HIGH lib/order.ts:12: The catch block returns an empty total" \
  "### G1 GAP src/order.ts:10: checkout with a discount code is tested, the discount above the subtotal is not" \
  "Locations: [lib/order.ts:10-14]($pr_blob/lib/order.ts#L10-L14), [lib/order.ts:12]($pr_blob/lib/order.ts#L12)" \
  '  n2["src/order.ts: order total calculation (H2, L1, G1)"]'
pr_variant_has link-hostile-path "a path with brackets and parentheses cannot close the link text or the url" \
  'item = next(i for i in items_doc["items"] if i["id"] == "G1"); item["location"] = "src/x](evil)y.ts:10"; item["locations"] = [{"path": "src/x](evil)y.ts", "start": 10, "end": 10}]' \
  "| G1 | GAP | [x\\](evil)y.ts:10]($pr_blob/src/x%5D%28evil%29y.ts#L10) | code-qa | checkout with a discount code is tested, the discount above the subtotal is not |"

# The html: findings are plain, the sections collapse, ids link to their headings.
pr_report "pablo-code-review render: the html does not wrap findings in details and its details are the sections" \
  "$(! grep -q 'function findings(' "$pr_html" && [ "$(grep -c 'createElement("details")' "$pr_html")" = 1 ] && grep -q 'if (title === "Explanation") return \[details(heading, nodes, true)\];' "$pr_html" && grep -q 'OPEN_SECTIONS = \["Flow", "Findings", "Explanation"\]' "$pr_html" && echo 1 || echo 0)" "findings are wrapped or sections are not"
pr_report "pablo-code-review render: the expand and collapse buttons act on the top-level sections only" \
  "$(grep -q 'document.querySelectorAll("#out > details")' "$pr_html" && ! grep -q 'querySelectorAll("#out details")' "$pr_html" && echo 1 || echo 0)" "buttons reach nested blocks"
pr_report "pablo-code-review render: the html gives finding headings their id and turns listed ids into anchors" \
  "$(grep -q 'FINDING_HEAD = /^(\[A-Z\]+\[0-9\]+) (BLOCK|HIGH|MEDIUM|LOW|NIT|GAP|QUESTION) /' "$pr_html" && grep -q 'heading.id = found\[1\]' "$pr_html" && grep -q 'link.href = "#" + id' "$pr_html" && grep -q 'ids.has(id)' "$pr_html" && grep -q 'h3\[id\] { scroll-margin-top: 4rem; }' "$pr_html" && echo 1 || echo 0)" "anchor logic missing"
pr_report "pablo-code-review render: the html opens the sections that hold the target on load and on hash navigation" \
  "$(grep -q 'addEventListener("hashchange", reveal)' "$pr_html" && grep -q 'closest("details")' "$pr_html" && grep -q 'box.open = true' "$pr_html" && grep -q 'scrollIntoView()' "$pr_html" && echo 1 || echo 0)" "hash handling missing"
pr_report "pablo-code-review render: the html puts Sources and Locations on separate lines through the renderer, with the .md untouched" \
  "$(grep -q 'breaks: true' "$pr_html" && grep -qx '^Sources: code-qa #2 (MEDIUM); code-reviewer F2 (Major)$' "$pr_rep" && grep -q '^Locations: \[order.ts:10-14\]' "$pr_rep" && echo 1 || echo 0)" "line break handling missing"
pr_report "pablo-code-review render: the html links open outside the page and only http and https urls survive the renderer" \
  "$(grep -q 'link.rel = "noopener noreferrer"' "$pr_html" && grep -q 'SAFE_URL = /^https?:' "$pr_html" && echo 1 || echo 0)" "link hardening missing"
pr_report "pablo-code-review render: the markdown links of the report reach the html payload" \
  "$(pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a is not None and '[pay.ts:30-32](' + sys.argv[4] + '/src/pay.ts#L30-L32)' in a else 0)" "$pr_html_payload" "$pr_html" "$pr_blob")" "link missing in the payload"
pr_report "pablo-code-review render: the script of the html is valid JavaScript" \
  "$(command -v node > /dev/null 2>&1 && { python3 -c 'import re, sys; print(re.findall(r"<script>(.*?)</script>", open(sys.argv[1]).read(), re.S)[-1])' "$pr_html" > "$pr_c_root/page.js"; node --check "$pr_c_root/page.js" > /dev/null 2>&1 && echo 1 || echo 0; } || echo 1)" "script does not parse"

# Syntax highlighting of the html and the language of every fence.
pr_render_expr "a fragment of a file with no usable suffix declares text, one with a plain suffix declares it" \
  '",".join(review_render.fence_info(path) for path in ("Makefile", "src/a.", "src/a.waytoolongsuffix", "dir.d/LICENSE", "src/a.ts"))' \
  'text,text,text,text,ts'
pr_render_expr "a bare opening fence declares text and its closing fence stays" \
  'repr(review_render.declare_fences("```\nx\n```"))' \
  "'\`\`\`text\\nx\\n\`\`\`'"
pr_render_expr "an opening fence that has a language is kept" \
  'repr(review_render.declare_fences("```kotlin\nx\n```"))' \
  "'\`\`\`kotlin\\nx\\n\`\`\`'"
pr_render_expr "a longer fence is closed only by a fence at least as long, and a fence line inside it is content" \
  'repr(review_render.declare_fences("````\n```\nx\n````"))' \
  "'\`\`\`\`text\\n\`\`\`\\nx\\n\`\`\`\`'"
pr_fence_check='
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
'
pr_report "pablo-code-review render: every code fence of the golden reports declares a language" \
  "$(pr_py "exec(sys.argv[2]); print(1 if all(check(f)[1] == 0 and check(f)[0] > 0 for f in sys.argv[3:]) else 0)" "$pr_fence_check" "$pr_rep" "$pr_rep_all" "$FIX/pablo-code-review/pipeline/expected-report-all.md" "$pr_golden")" "a bare fence in a golden or a report"
pr_variant fix-bare-fence 'doc["items"]["B1"]["fix"] = "```\nconst requestId = idempotencyKey(order.id);\n```"
doc["items"]["H1"]["example"] = "Input:\n```\nx\n```"'
pr_report "pablo-code-review render: a fix and an example with a bare opening fence are rendered with text, never rejected" \
  "$([ "$status" -eq 0 ] && [ -f "$pr_vrep" ] && [ "$(grep -cx -- '```text' "$pr_vrep")" = 2 ] && grep -qxF -- 'Example: Input:' "$pr_vrep" && echo 1 || echo 0)" "exit $status, output $pr_render_out"
pr_render_expr "a draft with a bare opening fence is quoted with text, the closing fence stays" \
  'repr(review_render.draft_block("Why not?\n```\nx\n```"))' \
  "'> Draft comment: Why not?\\n> \`\`\`text\\n> x\\n> \`\`\`'"
pr_report "pablo-code-review render: after the bare fence fallback no fence of the report or the html payload is bare" \
  "$(pr_py "exec(sys.argv[2]); exec(sys.argv[3]); a = payload(sys.argv[4]); open(sys.argv[6], 'w').write(a); print(1 if check(sys.argv[5])[1] == 0 and check(sys.argv[6])[1] == 0 and '\`\`\`text' in a else 0)" "$pr_fence_check" "$pr_html_payload" "${pr_vrep%.md}.html" "$pr_vrep" "$pr_c_root/fix-bare-payload.txt")" "a bare fence remains"
pr_variant fix-with-language 'doc["items"]["B1"]["fix"] = "```kotlin\nval rate = rates[kind] ?: 0\n```"'
pr_report "pablo-code-review render: a fix that declares a language keeps it and gets no text fence" \
  "$([ "$status" -eq 0 ] && grep -qx -- '```kotlin' "$pr_vrep" && ! grep -qx -- '```text' "$pr_vrep" && echo 1 || echo 0)" "exit $status, output $pr_render_out"
pr_report "pablo-code-review render: the fix shape rule is unchanged, a bare fix fence is accepted by validation and a prose fix is still rejected" \
  "$([ "$(pr_validate 'doc["items"]["L1"]["fix"] = "```\nx\n```"' | grep -c 'items.L1.fix')" = 0 ] && [ "$(pr_validate 'doc["items"]["L1"]["fix"] = "rename it"' | grep -c 'items.L1.fix: must be null or one fenced code block')" = 1 ] && echo 1 || echo 0)" "the fix validation changed"
pr_report "pablo-code-review render: the mermaid fence stays mermaid" \
  "$([ "$(grep -cx -- '```mermaid' "$pr_rep")" = 1 ] && echo 1 || echo 0)" "mermaid fence changed"

pr_hljs_check='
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
'
pr_report "pablo-code-review render: the html pins highlight.js, its language files and its two themes with the versions and integrity hashes the renderer records" \
  "$(pr_py 'exec(sys.argv[4])' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_html" "$pr_hljs_check")" "highlight.js assets missing or unpinned"
pr_report "pablo-code-review render: the highlight call covers the pre > code blocks, skips mermaid, maps aliases and leaves a block plain when hljs, the language or the call is missing" \
  "$(grep -q 'out.querySelectorAll("pre > code")' "$pr_html" && grep -q 'classList.contains("mermaid")' "$pr_html" && grep -q 'hljs.highlightElement(block)' "$pr_html" && [ "$(grep -c 'hljs.highlightElement' "$pr_html")" = 1 ] && grep -q 'typeof hljs === "undefined"' "$pr_html" && grep -q '!hljs.getLanguage(lang)' "$pr_html" && grep -q 'FENCE_ALIASES = {' "$pr_html" && grep -q 'sbt: "scala"' "$pr_html" && grep -q 'catch (error) { console.error(error); }' "$pr_html" && grep -q 'FENCE_LANG = /^\[a-z0-9+#._-\]{1,20}\$/' "$pr_html" && echo 1 || echo 0)" "highlight guard missing"
pr_report "pablo-code-review render: the highlight call runs after marked renders and mermaid blocks keep their own path" \
  "$(python3 -c '
import re, sys
page = open(sys.argv[1]).read()
js = re.findall(r"<script>(.*?)</script>", page, re.S)[-1]
print(1 if js.index("marked.parse(markdown)") < js.index("highlightCode();") < js.index("mermaid.run(") and "<pre class=\"mermaid\">" in js else 0)' "$pr_html")" "order wrong"
pr_variant hostile-code 'doc["items"]["B1"]["fix"] = "```ts\nconst s = \"</script><img src=x onerror=alert(7)>\";\n```"
doc["items"]["H1"]["example"] = "```text\n<!-- </script><script>alert(8)</script> -->\n```"'
pr_hostile_html="${pr_vrep%.md}.html"
pr_report "pablo-code-review render: hostile text inside code blocks stays inert in the html and still round-trips in the payload" \
  "$([ "$status" -eq 0 ] && [ -s "$pr_hostile_html" ] && ! grep -qF '<img src=x' "$pr_hostile_html" && ! grep -qF '<script>alert' "$pr_hostile_html" && ! grep -qF '<!-- ' "$pr_hostile_html" && [ "$(grep -o '</script>' "$pr_hostile_html" | wc -l | tr -d ' ')" = 8 ] && [ "$(grep -o '<script' "$pr_hostile_html" | wc -l | tr -d ' ')" = 8 ] && pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a is not None and '<img src=x onerror=alert(7)>' in a and '<script>alert(8)</script>' in a else 0)" "$pr_html_payload" "$pr_hostile_html" | grep -qx 1 && grep -q 'code: (token) =>' "$pr_hostile_html" && grep -q 'escapeHtml(token.text) + "</code></pre>' "$pr_hostile_html" && echo 1 || echo 0)" "hostile code text became live"
pr_variant link-injection \
  'doc["items"]["H1"]["explanation"] = "See [click](javascript:alert(1)) and ![p](data:text/html,x) and [v](vbscript:x) and <a href=\"javascript:alert(2)\">z</a>"'
pr_inj_html="${pr_vrep%.md}.html"
pr_report "pablo-code-review render: hostile links in a finding stay text in the payload and never become markup in the page" \
  "$([ "$status" -eq 0 ] && ! grep -q '<a href="javascript' "$pr_inj_html" && ! grep -q '<a href=\\"javascript' "$pr_inj_html" && grep -qF '[click](javascript:alert(1))' "$pr_inj_html" && grep -q 'SAFE_URL = /^https?:' "$pr_inj_html" && grep -q 'html: (token) => escapeHtml(token.text)' "$pr_inj_html" && echo 1 || echo 0)" "exit $status, output $pr_render_out"

pr_variant_has prior-table "the prior rounds table and front matter carry the status of each prior item" \
  'manifest["prior"] = [{"id": "r1:H1", "title": "The catch block returns an empty total", "severity": "HIGH", "location": "src/order.ts:12"}, {"id": "r1:B1", "title": "Retry | duplicates", "severity": "BLOCK", "location": "src/pay.ts:30"}]
doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": "rethrown in the catch block", "current_id": None}, {"id": "r1:B1", "status": "open", "reason": None, "current_id": "B1"}]' \
  '## Prior rounds' \
  '| Prior item | Title | Status |' \
  '| r1:H1 | The catch block returns an empty total | resolved: rethrown in the catch block |' \
  '| r1:B1 | Retry \| duplicates | open (now B1) |' \
  'prior: [{"current_id": null, "id": "r1:H1", "reason": "rethrown in the catch block", "status": "resolved", "title": "The catch block returns an empty total"}, {"current_id": "B1", "id": "r1:B1", "reason": null, "status": "open", "title": "Retry | duplicates"}]'

pr_variant_golden edges-reversed "edges are written sorted by node index whatever their order in the interpretation" \
  'doc["mermaid"]["edges"].reverse()'

pr_variant_golden items-reversed "items are written sorted by severity and id whatever their order in items.json" \
  'items_doc["items"].reverse()'

pr_variant_has quote-path "a double quote in a path is written as #quot; in the flowchart" \
  'items_doc["nodes"][0]["path"] = "src/a\"b.ts"' \
  '  n1["a#quot;b.ts: new rounding helper (H1, N1, Q1)"]'

pr_variant_has medium-tier "a round with no BLOCK, HIGH or GAP falls to the MEDIUM tier" \
  'for i in [j for j in items_doc["items"] if j["severity"] != "FYI"]:
    i["severity"] = {"BLOCK": "MEDIUM", "HIGH": "MEDIUM", "GAP": "LOW"}.get(i["severity"], i["severity"])' \
  '| B1 | MEDIUM | [pay.ts:30-32]('"$pr_blob"'/src/pay.ts#L30-L32) | code-qa | a retry after a gateway timeout charges the card twice |' \
  '- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"'

pr_variant_has low-tier "a round with nothing above LOW shows LOW and NIT together" \
  'for i in [j for j in items_doc["items"] if j["severity"] != "FYI"]:
    i["severity"] = {"BLOCK": "LOW", "HIGH": "LOW", "GAP": "LOW", "MEDIUM": "LOW"}.get(i["severity"], i["severity"])' \
  '| L1 | LOW | [order.ts:15]('"$pr_blob"'/src/order.ts#L15) | code-reviewer | Branch a \| b can be one lookup |' \
  '| N1 | NIT | [new-util.ts:3]('"$pr_blob"'/src/new-util.ts#L3) | code-reviewer | Rename tmp to roundedCents |' \
  '- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"'

pr_variant question-only \
  'for i in [j for j in items_doc["items"] if j["severity"] != "FYI"]:
    i["severity"] = "QUESTION"
for entry in doc["items"].values():
    entry["draft"] = "Is this intended?"
    entry["example"] = None
    entry["existing_comment"] = None'
pr_report "pablo-code-review render: a round of questions alone shows no finding and names every question" \
  "$([ "$status" -eq 0 ] && grep -qxF -- 'No findings.' "$pr_vrep" && grep -q '^- QUESTION: 12 items ' "$pr_vrep" && echo 1 || echo 0)" \
  "exit $status, output $pr_render_out"

# pr_excerpt <label> <location> <diff with \n for each newline> <expected lines joined by ~>: review_render.excerpt over a synthetic diff.
pr_excerpt() {
  want "pablo-code-review render: $1" || return 0
  local got
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$2" "$3" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import review_render
from report_parsers import parse_location
print("~".join(review_render.excerpt(sys.argv[3].replace("\\n", chr(10)), parse_location(sys.argv[2]))))
PY
)"
  pr_report "pablo-code-review render: $1" "$([ "$got" = "$4" ] && echo 1 || echo 0)" "got '$got', want '$4'"
}

pr_excerpt "a fragment of a deleted file never takes lines from the file after it" \
  'docs/old.md:1-2' \
  'diff --git a/docs/old.md b/docs/old.md\n--- a/docs/old.md\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-# Old notes\n-Superseded by the order guide.\ndiff --git a/src/a.ts b/src/a.ts\nnew file mode 100644\n--- /dev/null\n+++ b/src/a.ts\n@@ -0,0 +1,2 @@\n+export const a = 1;\n+export const b = 2;' \
  '-# Old notes~-Superseded by the order guide.'

pr_excerpt "a fragment of an added file starts at its own hunks" \
  'src/a.ts:1-2' \
  'diff --git a/docs/old.md b/docs/old.md\n--- a/docs/old.md\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-# Old notes\n-Superseded by the order guide.\ndiff --git a/src/a.ts b/src/a.ts\nnew file mode 100644\n--- /dev/null\n+++ b/src/a.ts\n@@ -0,0 +1,2 @@\n+export const a = 1;\n+export const b = 2;' \
  '+export const a = 1;~+export const b = 2;'

pr_excerpt "a fragment of a renamed file is read from the diff --git line" \
  'new.ts:1-2' \
  'diff --git a/old.ts b/new.ts\nsimilarity index 90%\nrename from old.ts\nrename to new.ts\n@@ -1,2 +1,2 @@\n-const a = 1;\n+const a = 2;\n const b = 3;' \
  '-const a = 1;~+const a = 2;~ const b = 3;'

pr_excerpt "a removed line that looks like a header is not read as one" \
  'src/a.ts:2' \
  'diff --git a/src/a.ts b/src/a.ts\n--- a/src/a.ts\n+++ b/src/a.ts\n@@ -1,3 +1,3 @@\n const a = 1;\n--- a/fake\n+const c = 3;' \
  '--- a/fake~+const c = 3;'

# pr_fence <label> <lines with \n for each newline> <expected marker>: the fence a fragment is written with.
pr_fence() {
  want "pablo-code-review render: $1" || return 0
  local got
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$2" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import review_render
print(review_render.fence_marker(sys.argv[2].split(chr(10))))
PY
)"
  pr_report "pablo-code-review render: $1" "$([ "$got" = "$3" ] && echo 1 || echo 0)" "got '$got', want '$3'"
}

pr_fence "a fragment holding a bare fence gets a longer marker" 'a\n```\nb' '````'

pr_fence "a fragment holding four backticks gets five" 'a\n````\nb' '`````'

pr_fence "a fragment with no fence keeps three backticks" 'a\nb' '```'

pr_excerpt "a removed line keeps its old number across two change groups in one hunk" \
  'a.ts:1-4' \
  'diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,4 +1,4 @@\n a\n-b\n+B\n c\n-d\n+D' \
  ' a~-b~+B~ c~-d~+D'

pr_excerpt "a diff line that looks like a file header inside a skipped hunk is not read as one" \
  'a.ts:1-2' \
  'diff --git a/other.ts b/other.ts\n--- a/other.ts\n+++ b/other.ts\n@@ -1,1 +1,2 @@\n x\n+++ b/a.ts\n@@ -1,0 +2,1 @@\n+leak\ndiff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,1 +1,1 @@\n+y = 2' \
  '+y = 2'

pr_excerpt "a quoted diff header resets the paths, so its lines stay out of the file before it" \
  'a.ts:1' \
  'diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,1 +1,1 @@\n+x = 1\ndiff --git "a/\303\274.ts" "b/\303\274.ts"\n--- "a/\303\274.ts"\n+++ "b/\303\274.ts"\n@@ -1,1 +1,1 @@\n+y = 2' \
  '+x = 1'

pr_excerpt "a fragment of a file whose header git quoted is read through the quoted path" \
  'docs/café.md:1' \
  'diff --git "a/docs/caf\303\251.md" "b/docs/caf\303\251.md"\n--- "a/docs/caf\303\251.md"\n+++ "b/docs/caf\303\251.md"\n@@ -1,1 +1,1 @@\n+x = 1' \
  '+x = 1'

# pr_is_utf8 <file>: the file decodes as UTF-8, as previous_round reads a report.
pr_is_utf8() { python3 -c 'import sys; open(sys.argv[1], encoding="utf-8").read()' "$1"; }

# A byte outside UTF-8 inside a fragment leaves a report the next round can read.
pr_variant non-utf8-fragment \
  'patch = open(work + "/diff.patch", "rb").read()
open(work + "/diff.patch", "wb").write(patch.replace(b"return receipt;", b"return receipt\xe9;"))'
pr_report "pablo-code-review render: a byte outside UTF-8 in a fragment leaves a report the next round can read" \
  "$([ "$status" -eq 0 ] && pr_is_utf8 "$pr_vrep" && grep -q 'return receipt' "$pr_vrep" && echo 1 || echo 0)" \
  "exit $status, output $pr_render_out"

pr_variant bad-block 'items_doc["nodes"][0]["path"] = "src/a\nb.ts"'
pr_report "pablo-code-review render: a rendered flowchart that fails validation exits 1 and writes no file" \
  "$([ "$status" -eq 1 ] && printf '%s\n' "$pr_render_out" | head -n 1 | grep -q '^code-review: mermaid: line ' && [ ! -e "$pr_vrep" ] && echo 1 || echo 0)" \
  "exit $status, output $pr_render_out"

pr_variant no-items 'items_doc = None'
pr_report "pablo-code-review render: an unreadable items.json is an environment error and writes no file" \
  "$([ "$status" -eq 2 ] && printf '%s\n' "$pr_render_out" | grep -q '^code-review: cannot read ' && [ ! -e "$pr_vrep" ] && echo 1 || echo 0)" \
  "exit $status, output $pr_render_out"

python3 "$code_review" render "$pr_g/w" > /dev/null 2>&1
status=$?
pr_report "pablo-code-review render: rendering the same round again overwrites the report" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_rep" "$pr_golden" && [ "$(ls "$pr_g" | grep -c '\.md$')" = 1 ] && echo 1 || echo 0)" \
  "exit $status"

# pablo-code-review render: wrongly shaped interpretation.json values are violations, never a traceback.
T='code-review: interpretation.json: '
pr_render_rejected shape-edge-from "an edge without from is rejected" 'del doc["mermaid"]["edges"][0]["from"]' \
  "${T}mermaid.edges[0]: missing key \"from\""
pr_render_rejected shape-edge-to "an edge without to is rejected" 'del doc["mermaid"]["edges"][1]["to"]' \
  "${T}mermaid.edges[1]: missing key \"to\""
pr_render_rejected shape-edge-label "an edge without label is rejected" 'del doc["mermaid"]["edges"][0]["label"]' \
  "${T}mermaid.edges[0]: missing key \"label\""
pr_render_rejected shape-edge-end-type "an edge end that is not a string is rejected" 'doc["mermaid"]["edges"][0]["from"] = ["n2"]' \
  "${T}mermaid.edges[0].from: must be a node id string"
pr_render_rejected shape-edge-label-type "an edge label that is not a string is rejected" 'doc["mermaid"]["edges"][0]["label"] = 5' \
  "${T}mermaid.edges[0].label: label must be null or 1-40 characters from A-Za-z0-9 .,:/_()+=?!'-"
pr_render_rejected shape-mermaid-nodes "a mermaid object without nodes is rejected" 'del doc["mermaid"]["nodes"]' \
  "${T}mermaid: missing key \"nodes\""
pr_render_rejected shape-mermaid-edges "a mermaid object without edges is rejected" 'del doc["mermaid"]["edges"]' \
  "${T}mermaid: missing key \"edges\""
pr_render_rejected shape-node-label-type "a node label that is not a string is rejected" 'doc["mermaid"]["nodes"]["n1"] = 5' \
  "${T}mermaid.nodes.n1: label must be 1-60 characters from A-Za-z0-9 .,:/_()+=?!'-"
pr_render_rejected shape-items-type "items that is not an object is rejected" 'doc["items"] = ["B1"]' \
  "${T}items: must be an object"
pr_render_rejected shape-top-level "an interpretation that is not an object is rejected" 'doc = [doc]' \
  "${T}\$: must be an object"
pr_render_rejected shape-existing-comment-type "an existing_comment that is not an id is rejected" 'doc["items"]["H2"]["existing_comment"] = [9001]' \
  "${T}items.H2.existing_comment: comment id [9001] is not in comments.json"
pr_render_rejected shape-prior-id-type "a prior row whose id is not a string is rejected" 'doc["prior"] = [{"id": ["P1"], "status": "open", "reason": None, "current_id": None}]' \
  "${T}prior[0].id: must be a string"
pr_render_rejected shape-prior-current-id-type "a prior row whose current_id is not a string is rejected" 'doc["prior"] = [{"id": "P1", "status": "open", "reason": None, "current_id": ["H1"]}]' \
  "$(printf '%s\n%s' "${T}prior: unknown id P1" "${T}prior[0].current_id: must be null or a string")"

# pablo-code-review findings: the mechanical report of a round, built from items.json and manifest.json only.
pr_findings_golden="$FIX/pablo-code-review/pipeline/expected-findings.md"
# pr_finalized <name>: a collected copy of the pipeline work dir at $pr_c_root/<name>/work, merged and finalized, with no interpretation.json and no comments.json; prints the work dir.
pr_finalized() {
  local dir
  dir="$(pr_collected "$1/work" "$pr_merge")"
  python3 "$code_review" finalize "$dir" > /dev/null 2>&1
  echo "$dir"
}

dir="$(pr_finalized find-no-interpretation)"
found="$pr_c_root/find-no-interpretation/acme-widget-pr12-r1-findings.md"
out="$(python3 "$code_review" findings "$dir" 2>&1)"
status=$?
pr_report "pablo-code-review findings: a work with no interpretation.json and no comments.json is rendered" \
  "$([ "$status" -eq 0 ] && [ ! -e "$dir/interpretation.json" ] && [ ! -e "$dir/comments.json" ] && [ ! -e "$pr_c_root/find-no-interpretation/acme-widget-pr12-r1.md" ] && [ ! -e "$pr_c_root/find-no-interpretation/acme-widget-pr12-r1.html" ] && [ -s "$found" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', the out-dir holds '$(ls "$pr_c_root/find-no-interpretation" 2>/dev/null)'"

dir="$(pr_finalized find-golden)"
found="$pr_c_root/find-golden/acme-widget-pr12-r1-findings.md"
out="$(python3 "$code_review" findings "$dir" 2>&1)"
status=$?
pr_report "pablo-code-review findings: the findings report equals the golden" \
  "$([ "$status" -eq 0 ] && cmp -s "$found" "$pr_findings_golden" && echo 1 || echo 0)" \
  "exit $status, output '$out', $(diff "$pr_findings_golden" "$found" 2>&1 | head -10)"

dir="$(pr_finalized find-line)"
found="$pr_c_root/find-line/acme-widget-pr12-r1-findings.md"
out="$(python3 "$code_review" findings "$dir" 2>&1)"
status=$?
pr_report "pablo-code-review findings: the success line names the file and the verdict" \
  "$([ "$status" -eq 0 ] && [ "$out" = "code-review: findings $found; verdict: BLOCK" ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

dir="$(pr_finalized find-both)"
cp "$pr_pipe"/interpretation.json "$pr_pipe"/comments.json "$dir"/
report="$pr_c_root/find-both/acme-widget-pr12-r1.md"
found="$pr_c_root/find-both/acme-widget-pr12-r1-findings.md"
python3 "$code_review" render "$dir" > /dev/null 2>&1
render_status=$?
python3 "$code_review" findings "$dir" > /dev/null 2>&1
findings_status=$?
cp "$report" "$pr_c_root/find-both-report.md"
cp "$found" "$pr_c_root/find-both-findings.md"
python3 "$code_review" render "$dir" > /dev/null 2>&1
render_again=$?
report_kept=0; cmp -s "$found" "$pr_c_root/find-both-findings.md" && report_kept=1
python3 "$code_review" findings "$dir" > /dev/null 2>&1
findings_again=$?
findings_kept=0; cmp -s "$report" "$pr_c_root/find-both-report.md" && findings_kept=1
pr_report "pablo-code-review findings: both reports of a round coexist and re-running one leaves the other" \
  "$([ "$render_status" -eq 0 ] && [ "$findings_status" -eq 0 ] && [ "$render_again" -eq 0 ] && [ "$findings_again" -eq 0 ] && cmp -s "$report" "$pr_golden" && cmp -s "$found" "$pr_findings_golden" && [ "$report_kept" -eq 1 ] && [ "$findings_kept" -eq 1 ] && echo 1 || echo 0)" \
  "render $render_status/$render_again, findings $findings_status/$findings_again, findings kept $report_kept report kept $findings_kept, $(ls "$pr_c_root/find-both" 2>&1 | tr '\n' ' ')"

seed_status=0
for seed in 1 2; do
  dir="$(pr_finalized "find-seed$seed")"
  env PYTHONHASHSEED="$seed" python3 "$code_review" findings "$dir" > /dev/null 2>&1 || seed_status=1
done
pr_report "pablo-code-review findings: two runs under different hash seeds are byte-identical" \
  "$([ "$seed_status" -eq 0 ] && cmp -s "$pr_c_root/find-seed1/acme-widget-pr12-r1-findings.md" "$pr_c_root/find-seed2/acme-widget-pr12-r1-findings.md" && echo 1 || echo 0)" \
  "exit $seed_status, $(diff "$pr_c_root/find-seed1/acme-widget-pr12-r1-findings.md" "$pr_c_root/find-seed2/acme-widget-pr12-r1-findings.md" 2>&1 | head -5)"

found="$pr_c_root/find-golden/acme-widget-pr12-r1-findings.md"
pr_report "pablo-code-review findings: the findings report carries no flowchart, no objectives and no draft" \
  "$([ -f "$found" ] && ! grep -qi 'mermaid' "$found" && ! grep -q 'Objectives:' "$found" && ! grep -q 'Draft comment' "$found" && ! grep -q '^## Explanation' "$found" && echo 1 || echo 0)" \
  "matches: $(grep -in 'mermaid\|Objectives:\|Draft comment\|## Explanation' "$found" 2>&1 | head -3)"

# pablo-code-review rounds: the latest report of a target decides the round.
pr_rr_root="$(cd "$(mktemp -d)" && pwd -P)"
pr_rr_repo="$pr_rr_root/widget"
mkdir -p "$pr_rr_repo/src"
git -C "$pr_rr_repo" init -q
git -C "$pr_rr_repo" symbolic-ref HEAD refs/heads/main
printf 'export const a = 1;\n' > "$pr_rr_repo/src/a.ts"
git -C "$pr_rr_repo" add -A
pr_commit "$pr_rr_repo" base
git -C "$pr_rr_repo" checkout -q -b feature
printf 'export const a = 2;\n' > "$pr_rr_repo/src/a.ts"
git -C "$pr_rr_repo" add -A
pr_commit "$pr_rr_repo" change
pr_rr_base="$(git -C "$pr_rr_repo" rev-parse main)"
pr_rr_head="$(git -C "$pr_rr_repo" rev-parse feature)"
pr_rr_template="$FIX/pablo-code-review/rounds/r1-template.md"
pr_report "pablo-code-review rounds: the round template reads in the new header form and the next round still finds its prior round" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import code_review; from pathlib import Path; r = code_review.previous_round(Path(sys.argv[3]), "acme-widget-pr12"); print(1 if r and r[0] == 1 and r[1]["head_sha"].startswith("0123456") and len(r[2]["items"]) == 12 and open(sys.argv[3] + "/acme-widget-pr12-r1.md").read().split("\n---\n", 1)[1].lstrip().startswith("# Verdict: ") and open(sys.argv[4]).read().split("\n---\n", 1)[1].lstrip().startswith("# Verdict: ") else 0)' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_g" "$pr_rr_template")" "prior round unreadable"
# pr_split_round <report>: move the item list of a hand-written report into the machinery file beside it, as render writes it.
pr_split_round() {
  python3 - "$1" <<'PY'
import json, sys
path = sys.argv[1]
lines = open(path, encoding="utf-8").read().split("\n")
end = lines.index("---", 1)
items, prior, kept = None, None, []
for line in lines[1:end]:
    key, _, value = line.partition(": ")
    if key == "items":
        items = json.loads(value)
    else:
        if key == "prior":
            prior = json.loads(value)
        kept.append(line)
round_number = next(json.loads(line.partition(": ")[2]) for line in kept if line.startswith("round: "))
doc = {"schema": "pablo-code-review/round/v1", "round": round_number, "items": items, "prior": prior}
open(path, "w", encoding="utf-8").write("\n".join(["---"] + kept + lines[end:]))
open(path[:-3] + ".items.json", "w", encoding="utf-8").write(json.dumps(doc, indent=2) + "\n")
PY
}

# pr_rr_report <out-dir> <head sha> [round] [target]: the round-1 template as the report of that round and target, with that head.
pr_rr_report() {
  mkdir -p "$1"
  sed -e "s#@HEAD@#$2#g" -e "s#^round: 1\$#round: ${3:-1}#" "$pr_rr_template" > "$1/widget-${4:-main..feature}-r${3:-1}.md"
  pr_split_round "$1/widget-${4:-main..feature}-r${3:-1}.md"
}
# pr_rr_prepare <out-dir> [target]: runs prepare in the temp repo; sets $pr_rr_status, $pr_rr_stdout and $pr_rr_stderr.
pr_rr_prepare() {
  pr_rr_stdout="$(cd "$pr_rr_repo" && python3 "$code_review" prepare "${2:-main..feature}" --out-dir "$1" 2> "$pr_rr_root/stderr")"
  pr_rr_status=$?
  pr_rr_stderr="$(cat "$pr_rr_root/stderr")"
}

pr_rr_report "$pr_rr_root/same" "$pr_rr_head"
pr_rr_listing_before="$(cd "$pr_rr_root/same" && ls -R)"
pr_rr_prepare "$pr_rr_root/same"
pr_rr_listing_after="$(cd "$pr_rr_root/same" && ls -R)"
pr_report "pablo-code-review rounds: an unchanged head prints the no-change line and writes nothing" \
  "$([ "$pr_rr_status" -eq 3 ] && [ "$(printf '%s\n' "$pr_rr_stdout" | sed -n 1p)" = "No changes since round r1 (head ${pr_rr_head:0:7})." ] && [ -z "$(printf '%s\n' "$pr_rr_stdout" | sed -n 2p)" ] && [ "$pr_rr_listing_before" = "$pr_rr_listing_after" ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr', listing before '$pr_rr_listing_before' after '$pr_rr_listing_after'"

pr_rr_has() { printf '%s\n' "$pr_rr_stdout" | grep -qxF -- "$1"; }
pr_report "pablo-code-review rounds: the no-change table lists the round's items as open" \
  "$(printf '%s\n' "$pr_rr_stdout" | sed -n 3,4p | paste -sd'~' - | grep -qxF -- '| Prior item | Title | Status |~|---|---|---|' && pr_rr_has '| r1:H2 | The catch block returns an empty total | open |' && pr_rr_has '| r1:L1 | Branch a \| b can be one lookup | open |' && [ "$(printf '%s\n' "$pr_rr_stdout" | grep -c '| open |$')" = 12 ] && echo 1 || echo 0)" \
  "stdout '$pr_rr_stdout'"

pr_rr_r1_ids='r1:B1,r1:H1,r1:H2,r1:L1,r1:L2,r1:N1,r1:G1,r1:G2,r1:Q1,r1:Q2,r1:Q3,r1:Q4'
pr_rr_ids='",".join(row["id"] for row in doc["prior"])'
# pr_rr_opens <name> <head of the previous report> [target]: a round-1 report with that head, then prepare; sets the same variables as pr_rr_prepare and $pr_rr_manifest.
pr_rr_opens() {
  pr_rr_report "$pr_rr_root/$1" "$2" 1 "${3:-main..feature}"
  pr_rr_prepare "$pr_rr_root/$1" "${3:-main..feature}"
  pr_rr_manifest="$pr_rr_root/$1/widget-${3:-main..feature}-r2.work/manifest.json"
}

pr_rr_opens moved "$pr_rr_base"
pr_report "pablo-code-review rounds: a moved head opens round 2 with the prior items of round 1" \
  "$([ "$pr_rr_status" -eq 0 ] && [ "$(pr_field "$pr_rr_manifest" round)" = 2 ] && [ "$(pr_json "$pr_rr_manifest" "$pr_rr_ids")" = "$pr_rr_r1_ids" ] && [ "$(pr_json "$pr_rr_manifest" 'doc["prior"][0]')" = "{'id': 'r1:B1', 'location': 'src/pay.ts:30-32', 'severity': 'BLOCK', 'title': 'a retry after a gateway timeout charges the card twice'}" ] && [ "$pr_rr_stdout" = "code-review: prepared r2; work: $pr_rr_root/moved/widget-main..feature-r2.work" ] && [ -f "$pr_rr_root/moved/widget-main..feature-r1.md" ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr', manifest $(cat "$pr_rr_manifest" 2>&1 | head -5)"

pr_rr_amended="$(GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t GIT_AUTHOR_DATE='2024-01-01T00:00:00Z' GIT_COMMITTER_DATE='2024-01-01T00:00:00Z' git -C "$pr_rr_repo" commit-tree 'feature^{tree}' -p main -m amended)"
git -C "$pr_rr_repo" branch amended "$pr_rr_amended"
pr_rr_opens amended "$pr_rr_head" main..amended
pr_rr_amended_ok="$([ "$pr_rr_status" -eq 0 ] && [ "$(pr_field "$pr_rr_manifest" head_sha)" = "$pr_rr_amended" ] && [ "$(pr_json "$pr_rr_manifest" "$pr_rr_ids")" = "$pr_rr_r1_ids" ] && [ -s "$(dirname "$pr_rr_manifest")/diff.patch" ] && echo 1 || echo 0)"
pr_rr_opens unrelated 1111111111111111111111111111111111111111
pr_report "pablo-code-review rounds: a rebased or unrelated head reviews the full diff and carries the prior items" \
  "$([ "$pr_rr_amended_ok" = 1 ] && [ "$pr_rr_status" -eq 0 ] && [ "$(pr_json "$pr_rr_manifest" "$pr_rr_ids")" = "$pr_rr_r1_ids" ] && [ -s "$(dirname "$pr_rr_manifest")/diff.patch" ] && echo 1 || echo 0)" \
  "amended ok $pr_rr_amended_ok, unrelated exit $pr_rr_status, stderr '$pr_rr_stderr'"

# pr_rr_refused <name> <label>: prepare over the out-dir <name> exits 2 naming the previous report and writes nothing.
pr_rr_refused() {
  local listing
  listing="$(cd "$pr_rr_root/$1" && ls -R)"
  pr_rr_prepare "$pr_rr_root/$1"
  pr_report "pablo-code-review rounds: $2" \
    "$([ "$pr_rr_status" -eq 2 ] && [ -z "$pr_rr_stdout" ] && printf '%s\n' "$pr_rr_stderr" | grep -qF "code-review: $pr_rr_root/$1/widget-main..feature-r1.md: " && [ "$listing" = "$(cd "$pr_rr_root/$1" && ls -R)" ] && echo 1 || echo 0)" \
    "exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr'"
}
mkdir "$pr_rr_root/no-front"
printf 'not a report\n' > "$pr_rr_root/no-front/widget-main..feature-r1.md"
pr_rr_refused no-front "a previous report with no front matter is refused"
pr_rr_report "$pr_rr_root/bad-value" "$pr_rr_head"
sed -i.bak 's#^head_sha: .*#head_sha: not json#' "$pr_rr_root/bad-value/widget-main..feature-r1.md"
rm "$pr_rr_root/bad-value/widget-main..feature-r1.md.bak"
pr_rr_refused bad-value "a previous report with a malformed front matter value is refused"

pr_rr_report "$pr_rr_root/latest" "$pr_rr_head" 2
pr_rr_report "$pr_rr_root/latest" "$pr_rr_base" 10
mkdir "$pr_rr_root/latest/widget-main..feature-r12.work"
pr_rr_prepare "$pr_rr_root/latest"
pr_report "pablo-code-review rounds: the latest round is the highest-numbered report and never a work dir" \
  "$([ "$pr_rr_status" -eq 0 ] && [ "$pr_rr_stdout" = "code-review: prepared r11; work: $pr_rr_root/latest/widget-main..feature-r11.work" ] && [ "$(pr_json "$pr_rr_root/latest/widget-main..feature-r11.work/manifest.json" '",".join(row["id"] for row in doc["prior"])')" = "$(printf '%s' "$pr_rr_r1_ids" | sed 's#r1:#r10:#g')" ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr'"

# pr_rr_render <name> <python statements over doc>: renders round 2 from a copy of the finalized pipeline work dir with the round-2 manifest and interpretation fixtures, after the statements rewrite the interpretation; sets $pr_rr_status and $pr_rr_stderr, and $pr_rr_report_file, the report path.
pr_rr_r2="$FIX/pablo-code-review/rounds/acme-widget-pr12-r2.work"
pr_rr_render() {
  local dir="$pr_rr_root/render-$1/acme-widget-pr12-r2.work"
  mkdir -p "$pr_rr_root/render-$1"
  cp -R "$pr_r_base" "$dir"
  cp "$pr_rr_r2/manifest.json" "$pr_rr_r2/interpretation.json" "$dir/"
  python3 - "$dir/interpretation.json" "$2" <<'PY'
import json, sys
path, code = sys.argv[1:]
doc = json.load(open(path))
exec(code)
json.dump(doc, open(path, "w"), indent=2)
PY
  python3 "$code_review" render "$dir" > /dev/null 2> "$pr_rr_root/stderr"
  pr_rr_status=$?
  pr_rr_stderr="$(cat "$pr_rr_root/stderr")"
  pr_rr_report_file="$pr_rr_root/render-$1/acme-widget-pr12-r2.md"
}
# pr_rr_front <report> <python expression over doc>: the value of the expression over the report's front matter, printed.
pr_rr_front() {
  python3 -c 'import json, sys
lines = open(sys.argv[1], encoding="utf-8").read().split("\n")
doc = {}
for line in lines[1 : lines.index("---", 1)]:
    key, _, value = line.partition(": ")
    doc[key] = json.loads(value)
print(eval(sys.argv[2]))' "$@" 2>/dev/null
}

pr_rr_render missing 'doc["prior"] = [row for row in doc["prior"] if row["id"] != "r1:H1"]'
pr_report "pablo-code-review rounds: a prior item without a status is rejected" \
  "$([ "$pr_rr_status" -eq 1 ] && [ "$pr_rr_stderr" = 'code-review: interpretation.json: prior: missing id r1:H1' ] && [ ! -e "$pr_rr_report_file" ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stderr '$pr_rr_stderr'"

pr_rr_render statuses 'pass'
pr_rr_round2_head="$(pr_json "$pr_rr_r2/manifest.json" 'doc["head_sha"]')"
pr_rr_has_line() { grep -qxF -- "$1" "$pr_rr_report_file"; }
pr_report "pablo-code-review rounds: the round-2 report carries the status table and the front matter head_sha" \
  "$([ "$pr_rr_status" -eq 0 ] && pr_rr_has_line '| r1:H2 | The catch block returns an empty total | resolved: the catch block rethrows now |' && pr_rr_has_line '| r1:B1 | a retry after a gateway timeout charges the card twice | open (now B1) |' && pr_rr_has_line '| r1:L2 | the retry count is read from a mutable module variable | outdated: the retry code moved to another file |' && [ "$(pr_rr_front "$pr_rr_report_file" 'doc["head_sha"]')" = "$pr_rr_round2_head" ] && [ "$(pr_rr_front "$pr_rr_report_file" 'doc["prior"][2]')" = "{'current_id': None, 'id': 'r1:H2', 'reason': 'the catch block rethrows now', 'status': 'resolved', 'title': 'The catch block returns an empty total'}" ] && [ "$(pr_rr_front "$pr_rr_report_file" 'len(doc["prior"])')" = 12 ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stderr '$pr_rr_stderr'"

# Round 1 to round 3 through the real commands: prepare opens round 2, render writes its report, the head stays or moves, prepare answers.
pr_rr_report "$pr_rr_root/chain" "$pr_rr_base"
pr_rr_prepare "$pr_rr_root/chain"
pr_rr_open_status="$pr_rr_status"
pr_rr_work2="$pr_rr_root/chain/widget-main..feature-r2.work"
cp "$pr_r_base/items.json" "$pr_r_base/comments.json" "$pr_rr_work2/"
cp "$pr_rr_r2/interpretation.json" "$pr_rr_work2/"
python3 "$code_review" render "$pr_rr_work2" > /dev/null 2> "$pr_rr_root/stderr"
pr_rr_render_status=$?
pr_rr_chain_stderr="$(cat "$pr_rr_root/stderr")"
pr_rr_row() { printf '%s\n' "$pr_rr_stdout" | sed -n "$1p"; }
# pr_rr_stamps <dir>: every path of the tree with its size and its modification time in nanoseconds, sorted.
pr_rr_stamps() {
  python3 - "$1" <<'PY'
import os, sys
root = sys.argv[1]
rows = []
for base, dirs, files in os.walk(root):
    for name in dirs + files:
        path = os.path.join(base, name)
        stat = os.stat(path)
        rows.append("%s|%d|%d" % (os.path.relpath(path, root), stat.st_size, stat.st_mtime_ns))
print("\n".join(sorted(rows)))
PY
}
pr_rr_chain_stamps="$(pr_rr_stamps "$pr_rr_root/chain")"
pr_rr_prepare "$pr_rr_root/chain"
pr_report "pablo-code-review rounds: after round 2 the same head continues in the round-2 work dir, writing nothing" \
  "$([ "$pr_rr_open_status" -eq 0 ] && [ "$pr_rr_render_status" -eq 0 ] && [ "$pr_rr_status" -eq 0 ] && [ "$pr_rr_stdout" = "code-review: continue r2; work: $pr_rr_work2" ] && [ -z "$pr_rr_stderr" ] && [ "$pr_rr_chain_stamps" = "$(pr_rr_stamps "$pr_rr_root/chain")" ] && echo 1 || echo 0)" \
  "open $pr_rr_open_status, render $pr_rr_render_status '$pr_rr_chain_stderr', exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr', tree before '$pr_rr_chain_stamps' after '$(pr_rr_stamps "$pr_rr_root/chain")'"

# The same round with no items of its own is not continuable: prepare prints the no-change table, its items first and its prior rows after.
pr_rr_nocont="$pr_rr_root/chain-nocont"
cp -R "$pr_rr_root/chain" "$pr_rr_nocont"
rm -rf "$pr_rr_nocont/widget-main..feature-r2.work"
pr_rr_prepare "$pr_rr_nocont"
pr_report "pablo-code-review rounds: the no-change table lists its items then its prior rows with their status" \
  "$([ "$pr_rr_status" -eq 3 ] && [ "$(pr_rr_row 1)" = "No changes since round r2 (head ${pr_rr_head:0:7})." ] && [ "$(pr_rr_row 5)" = '| r2:B1 | a retry after a gateway timeout charges the card twice | open |' ] && [ "$(pr_rr_row 16)" = '| r2:Q4 | Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner | open |' ] && [ "$(pr_rr_row 17)" = '| r1:B1 | a retry after a gateway timeout charges the card twice | open (now B1) |' ] && [ "$(pr_rr_row 18)" = '| r1:H1 | the rounding boundary has no test and the scale is hard-coded | resolved: a test now pins the rounding boundary |' ] && [ "$(pr_rr_row 19)" = '| r1:H2 | The catch block returns an empty total | resolved: the catch block rethrows now |' ] && [ "$(printf '%s\n' "$pr_rr_stdout" | grep -c '^| r[12]:')" = 24 ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr'"

printf 'export const a = 3;\n' > "$pr_rr_repo/src/a.ts"
git -C "$pr_rr_repo" add -A
pr_commit "$pr_rr_repo" again
pr_rr_prepare "$pr_rr_root/chain"
pr_rr_manifest="$pr_rr_root/chain/widget-main..feature-r3.work/manifest.json"
pr_report "pablo-code-review rounds: round 3 holds the items of round 2 and the rows of round 1 still open" \
  "$([ "$pr_rr_status" -eq 0 ] && [ "$(pr_field "$pr_rr_manifest" round)" = 3 ] && [ "$(pr_json "$pr_rr_manifest" "$pr_rr_ids")" = "$(printf '%s' "$pr_rr_r1_ids,r1:L1" | sed 's#r1:#r2:#g; s#,r2:L1$#,r1:L1#')" ] && [ "$(pr_json "$pr_rr_manifest" 'doc["prior"][-1]["title"]')" = 'Branch a | b can be one lookup' ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stderr '$pr_rr_stderr', ids '$(pr_json "$pr_rr_manifest" "$pr_rr_ids")'"

# A round of the current head that reached finalize continues in its own work dir, and the continuation writes nothing.
# pr_rr_round_sums <work>: the digests of the files a continuation must leave as they are.
pr_rr_round_sums() { (cd "$1" && sha256sum items.json code-reviewer.md code-qa.md tests-reviewer.md); }

pr_rr_later="$(git -C "$pr_rr_repo" rev-parse feature)"
pr_rr_cont="$pr_rr_root/continue-report"
pr_rr_prepare "$pr_rr_cont"
pr_rr_cont_work="$pr_rr_cont/widget-main..feature-r1.work"
cp "$pr_r_base"/items.json "$pr_rr_cont_work"/
cp "$pr_pipe"/code-reviewer.md "$pr_pipe"/code-qa.md "$pr_pipe"/tests-reviewer.md "$pr_rr_cont_work"/
pr_rr_report "$pr_rr_cont" "$pr_rr_later"
pr_rr_stamps_before="$(pr_rr_stamps "$pr_rr_cont")"
pr_rr_sums="$(pr_rr_round_sums "$pr_rr_cont_work")"
pr_rr_prepare "$pr_rr_cont"
pr_report "pablo-code-review rounds: an unchanged head with a finalized round continues in that work dir, writing nothing" \
  "$([ "$pr_rr_status" -eq 0 ] && [ "$pr_rr_stdout" = "code-review: continue r1; work: $pr_rr_cont_work" ] && [ -z "$pr_rr_stderr" ] && [ "$pr_rr_stamps_before" = "$(pr_rr_stamps "$pr_rr_cont")" ] && [ "$pr_rr_sums" = "$(pr_rr_round_sums "$pr_rr_cont_work")" ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr', tree before '$pr_rr_stamps_before' after '$(pr_rr_stamps "$pr_rr_cont")'"

# A round of the current head interrupted after finalize, with no report published yet: prepare continues it.
pr_rr_interrupted="$pr_rr_root/continue-interrupted"
mkdir -p "$pr_rr_interrupted"
cp -R "$pr_rr_cont_work" "$pr_rr_interrupted/"
pr_rr_interrupted_work="$pr_rr_interrupted/widget-main..feature-r1.work"
pr_rr_sums="$(pr_rr_round_sums "$pr_rr_interrupted_work")"
pr_rr_prepare "$pr_rr_interrupted"
pr_report "pablo-code-review rounds: an interrupted round continues in its work dir instead of being recreated" \
  "$([ "$pr_rr_status" -eq 0 ] && [ "$pr_rr_stdout" = "code-review: continue r1; work: $pr_rr_interrupted_work" ] && [ "$pr_rr_sums" = "$(pr_rr_round_sums "$pr_rr_interrupted_work")" ] && [ "$(ls "$pr_rr_interrupted")" = 'widget-main..feature-r1.work' ] && echo 1 || echo 0)" \
  "exit $pr_rr_status, stdout '$pr_rr_stdout', stderr '$pr_rr_stderr', out-dir holds '$(ls -R "$pr_rr_interrupted" 2>&1 | tr '\n' ' ')'"

# An interrupted round carried through two continuations and two renders: the report does not change.
pr_rr_twice="$pr_rr_root/continue-twice"
mkdir -p "$pr_rr_twice"
cp -R "$pr_rr_cont_work" "$pr_rr_twice/"
pr_rr_twice_work="$pr_rr_twice/widget-main..feature-r1.work"
cp "$pr_pipe"/interpretation.json "$pr_pipe"/comments.json "$pr_rr_twice_work"/
pr_rr_twice_report="$pr_rr_twice/widget-main..feature-r1.md"
pr_rr_prepare "$pr_rr_twice"
pr_rr_first="$pr_rr_status"; pr_rr_first_out="$pr_rr_stdout"
python3 "$code_review" render "$pr_rr_twice_work" > /dev/null 2> "$pr_rr_root/render-err"
pr_rr_render_first=$?
cp "$pr_rr_twice_report" "$pr_rr_root/continue-twice-first.md" 2>/dev/null
pr_rr_prepare "$pr_rr_twice"
pr_rr_second="$pr_rr_status"; pr_rr_second_out="$pr_rr_stdout"
python3 "$code_review" render "$pr_rr_twice_work" > /dev/null 2>> "$pr_rr_root/render-err"
pr_rr_render_second=$?
pr_report "pablo-code-review rounds: continuing twice produces the same report" \
  "$([ "$pr_rr_first" -eq 0 ] && [ "$pr_rr_second" -eq 0 ] && [ "$pr_rr_first_out" = "code-review: continue r1; work: $pr_rr_twice_work" ] && [ "$pr_rr_second_out" = "code-review: continue r1; work: $pr_rr_twice_work" ] && [ "$pr_rr_render_first" -eq 0 ] && [ "$pr_rr_render_second" -eq 0 ] && cmp -s "$pr_rr_twice_report" "$pr_rr_root/continue-twice-first.md" && echo 1 || echo 0)" \
  "prepare $pr_rr_first '$pr_rr_first_out' then $pr_rr_second '$pr_rr_second_out', render $pr_rr_render_first / $pr_rr_render_second, stderr '$(cat "$pr_rr_root/render-err" 2>/dev/null | tr '\n' ' ')'"

rm -rf "$pr_rr_root"

# pablo-code-review prepare for a pull request, through the fake gh.
pr_gh_dir="$FIX/pablo-code-review/gh"
pr_g_root="$(cd "$(mktemp -d)" && pwd -P)"
pr_g_repo="$pr_g_root/widget"
mkdir -p "$pr_g_repo/src"
git -C "$pr_g_repo" init -q
git -C "$pr_g_repo" symbolic-ref HEAD refs/heads/main
printf 'export const a = 1;\n' > "$pr_g_repo/src/a.ts"
git -C "$pr_g_repo" add -A
pr_commit "$pr_g_repo" base
git -C "$pr_g_repo" checkout -q -b feature
printf 'export const a = 2;\n' > "$pr_g_repo/src/a.ts"
git -C "$pr_g_repo" add -A
pr_commit "$pr_g_repo" change
pr_g_wt="$(git -C "$pr_g_repo" rev-parse HEAD)"
pr_g_base="$(git -C "$pr_g_repo" rev-parse main)"
pr_g_url='https://git.example.test/acme/widget/pull/12'
# pr_gh <command...>: runs the command with the fake gh first on PATH.
pr_gh() { env PATH="$pr_gh_dir/bin:$PATH" "$@"; }
# pr_g_remote <bare> [<ref>]: a bare clone of the fixture repo, with <ref> at the feature commit when it is given.
pr_g_remote() {
  git clone -q --bare "$pr_g_repo" "$1"
  if [ -n "${2:-}" ]; then git -C "$1" update-ref "$2" "$pr_g_wt"; fi
}
# pr_g_tmp <case>: the TMPDIR of one case, so no clone cache is shared between cases nor kept between runs.
pr_g_tmp() {
  mkdir -p "$pr_g_root/tmp/$1"
  printf '%s' "$pr_g_root/tmp/$1"
}
pr_g_origin="$pr_g_root/widget.git"
pr_g_remote "$pr_g_origin" refs/pull/12/head
pr_g_head="$pr_g_wt"
export FAKE_GH_ORIGIN="file://$pr_g_origin"
export FAKE_GH_HEAD_OID="$pr_g_head"

pr_g_out="$pr_g_root/out"
mkdir "$pr_g_out"
out="$(cd "$pr_g_repo" && pr_gh env TMPDIR="$(pr_g_tmp fetched)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_out" 2> "$pr_g_root/stderr")"
status=$?
pr_g_stderr="$(cat "$pr_g_root/stderr")"
pr_g_work="$pr_g_out/acme-widget-pr12-r1.work"
want="pr acme widget 12 $pr_g_head Order totals and payment retries|Clamp discounts and retry payments."
got="$(pr_json "$pr_g_work/manifest.json" 'doc["target"]["kind"] + " " + doc["target"]["org"] + " " + doc["target"]["repo"] + " " + str(doc["target"]["number"]) + " " + doc["head_sha"] + " " + doc["context"]["title"] + "|" + doc["context"]["body"]')"
pr_report "pablo-code-review prepare: a PR URL is fetched through gh" \
  "$([ "$status" -eq 0 ] && [ "$out" = "code-review: prepared r1; work: $pr_g_work" ] && cmp -s "$pr_g_work/diff.patch" "$pr_gh_dir/pr.diff" && [ "$got" = "$want" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', manifest '$got', want '$want', stderr '$pr_g_stderr'"

# A pull request is read from a temporary clone of its repository, at the head the review names.
pr_g_plain="$pr_g_root/plain"
mkdir "$pr_g_plain"
pr_g_tmp1="$(pr_g_tmp one)"
pr_g_clone1="$pr_g_tmp1/pablo-code-review/repos/git.example.test/acme/widget"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_tmp1" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/one-out" 2> "$pr_g_root/one.err")"
status=$?
pr_g_work1="$pr_g_root/one-out/acme-widget-pr12-r1.work"
got="$(git -C "$pr_g_clone1" rev-parse HEAD 2>&1) $(git -C "$pr_g_clone1" symbolic-ref -q HEAD > /dev/null 2>&1 && echo attached || echo detached)"
pr_report "pablo-code-review prepare: a PR is reviewed from a temporary clone when the cwd is not a repository" \
  "$([ "$status" -eq 0 ] && [ "$out" = "code-review: prepared r1; work: $pr_g_work1" ] && cmp -s "$pr_g_work1/diff.patch" "$pr_gh_dir/pr.diff" && [ "$got" = "$pr_g_head detached" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', clone holds '$(ls -A "$pr_g_clone1" 2>&1 | tr '\n' ' ')', head '$got', want '$pr_g_head detached', stderr '$(cat "$pr_g_root/one.err" 2>/dev/null)'"

# The three dispatch files name the clone the agents read and the command that validates their report, and the
# scratch of the round starts empty.
pr_g_disp_tmp="$(pr_g_tmp dispatch)"
mkdir "$pr_g_root/dispatch-out"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_disp_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/dispatch-out" 2> "$pr_g_root/dispatch.err")"
status=$?
pr_g_disp_work="$pr_g_root/dispatch-out/acme-widget-pr12-r1.work"
pr_g_disp_clone="$pr_g_disp_tmp/pablo-code-review/repos/git.example.test/acme/widget"
pr_g_disp_scratch="$pr_g_disp_tmp/pablo-code-review/scratch/acme-widget-pr12-r1.work"
ok=1
[ "$status" -eq 0 ] || ok=0
for agent in code-reviewer code-qa tests-reviewer; do
  printf 'diff: %s/diff.patch\nrepo: %s\nvalidate: python3 %s parse --agent %s %s/%s.md\n' \
    "$pr_g_disp_work" "$pr_g_disp_clone" "$pr_script" "$agent" "$pr_g_disp_scratch" "$agent" > "$pr_g_root/want-$agent.txt"
  cmp -s "$pr_g_root/want-$agent.txt" "$pr_g_disp_work/dispatch/$agent.txt" || ok=0
done
[ "$(ls "$pr_g_disp_work/dispatch" 2>/dev/null | paste -sd, -)" = 'code-qa.txt,code-reviewer.txt,tests-reviewer.txt' ] || ok=0
[ -z "$(cat "$pr_g_root/dispatch.err" 2>/dev/null)" ] || ok=0
[ -z "$(grep -l '^reviewed head ' "$pr_g_disp_work"/dispatch/*.txt 2>/dev/null)" ] || ok=0
[ -d "$pr_g_disp_scratch" ] && [ -z "$(ls -A "$pr_g_disp_scratch")" ] || ok=0
pr_report "pablo-code-review prepare: a PR dispatch names the clone and the validate command, and the round's scratch starts empty" "$ok" \
  "exit $status, dispatch '$(cat "$pr_g_disp_work"/dispatch/*.txt 2>&1 | tr '\n' '|' )', want '$(cat "$pr_g_root"/want-*.txt 2>&1 | tr '\n' '|' )', stderr '$(cat "$pr_g_root/dispatch.err" 2>/dev/null)', scratch holds '$(ls -A "$pr_g_disp_scratch" 2>&1)'"

# A draft the agent validated survives a prepare of another round of the target and not a re-prepare of the same round.
printf 'draft\n' > "$pr_g_disp_scratch/code-reviewer.md"
(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_disp_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/dispatch-other" > /dev/null 2>&1)
kept="gone"
[ -f "$pr_g_disp_scratch/code-reviewer.md" ] && kept="there"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_disp_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/dispatch-out" 2>&1)"
status=$?
ok=1
[ "$kept" = there ] || ok=0
[ "$status" -eq 0 ] || ok=0
[ ! -e "$pr_g_disp_scratch/code-reviewer.md" ] || ok=0
[ -d "$pr_g_disp_scratch" ] && [ -z "$(ls -A "$pr_g_disp_scratch")" ] || ok=0
pr_report "pablo-code-review prepare: a draft in the round's scratch survives another round and not a re-prepare of the same one" "$ok" \
  "exit $status, after the other round the draft was $kept, after the re-prepare the scratch holds '$(ls -A "$pr_g_disp_scratch" 2>&1)', output '$out'"

# pr_g_validate <agent> <report>: writes <report> as the round's <agent>.md, then runs that agent's validate line
# verbatim, from outside every repository; sets $val_status and $val_out.
pr_g_validate() {
  local line
  line="$(grep -m1 '^validate: ' "$pr_g_val_work/dispatch/$1.txt" | sed 's/^validate: //')"
  cp "$2" "$pr_g_val_scratch/$1.md"
  if [ -z "$line" ]; then
    val_out="the dispatch of $1 carries no validate line"
    val_status=99
    return 0
  fi
  val_out="$(cd "$pr_g_root" && eval "$line" 2>&1)"
  val_status=$?
}
pr_g_val_tmp="$(pr_g_tmp validate)"
mkdir "$pr_g_root/validate-out"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_val_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/validate-out" 2>&1)"
status=$?
pr_g_val_work="$pr_g_root/validate-out/acme-widget-pr12-r1.work"
pr_g_val_scratch="$pr_g_val_tmp/pablo-code-review/scratch/acme-widget-pr12-r1.work"
ok=1
detail=""
for agent in code-reviewer code-qa tests-reviewer; do
  pr_g_validate "$agent" "$FIX/pablo-code-review/reports/$agent/valid.md"
  [ "$val_status" -eq 0 ] || { ok=0; detail="$detail | $agent: exit $val_status, $val_out"; }
done
pr_report "pablo-code-review prepare: the validate line of each dispatch accepts that agent's own report" "$ok" \
  "exit $status$detail"

sed 's/Lens: data/Lens: guess/' "$FIX/pablo-code-review/reports/code-qa/valid.md" > "$pr_g_root/broken-code-qa.md"
sed 's/^|---|---|---|---|---|---|---|$/|---|---|---|---|---|/' "$FIX/pablo-code-review/reports/code-reviewer/valid.md" > "$pr_g_root/broken-code-reviewer.md"
sed 's/### Verdict: UNSOUND/### Verdict: SOUND/' "$FIX/pablo-code-review/reports/tests-reviewer/valid.md" > "$pr_g_root/broken-tests-reviewer.md"
ok=1
detail=""
for agent in code-reviewer code-qa tests-reviewer; do
  pr_g_validate "$agent" "$pr_g_root/broken-$agent.md"
  [ "$val_status" -eq 1 ] || { ok=0; detail="$detail | $agent: exit $val_status, $val_out"; }
done
pr_report "pablo-code-review prepare: the same validate line refuses a report that breaks its grammar" "$ok" \
  "exit $status$detail"

pr_g_tmp2="$(pr_g_tmp two)"
pr_g_clone2="$pr_g_tmp2/pablo-code-review/repos/git.example.test/acme/widget"
(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_tmp2" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/two-first" > /dev/null 2>&1)
printf 'witness\n' > "$pr_g_clone2/witness" 2> /dev/null
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_tmp2" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/two-second" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a second prepare of the same PR reuses the clone" \
  "$([ "$status" -eq 0 ] && [ "$out" = "code-review: prepared r1; work: $pr_g_root/two-second/acme-widget-pr12-r1.work" ] && [ -f "$pr_g_clone2/witness" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', clone holds '$(ls -A "$pr_g_clone2" 2>&1 | tr '\n' ' ')'"

pr_g_other="$pr_g_root/other"
git clone -q "$pr_g_repo" "$pr_g_other"
git -C "$pr_g_other" checkout -q main
out="$(cd "$pr_g_other" && pr_gh env TMPDIR="$(pr_g_tmp three)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/three-out" 2> "$pr_g_root/three.err")"
status=$?
pr_g_work3="$pr_g_root/three-out/acme-widget-pr12-r1.work"
got="$(pr_field "$pr_g_work3/manifest.json" worktree_head)"
pr_report "pablo-code-review prepare: a PR prepare from a repository at another commit prints no warning and names the reviewed head" \
  "$([ "$status" -eq 0 ] && [ -z "$(cat "$pr_g_root/three.err" 2>/dev/null)" ] && [ "$got" = "$pr_g_head" ] && echo 1 || echo 0)" \
  "exit $status, stderr '$(cat "$pr_g_root/three.err" 2>/dev/null)', worktree_head '$got', want '$pr_g_head'"

out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$(pr_g_tmp four)" FAKE_GH_HEAD_OID="$pr_g_base" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/four-out" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a clone that lands on another head than the advertised one is refused" \
  "$([ "$status" -eq 2 ] && printf '%s' "$out" | grep -q 'the PR moved while preparing' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_g_noref="$pr_g_root/widget-noref.git"
pr_g_remote "$pr_g_noref"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$(pr_g_tmp five)" FAKE_GH_ORIGIN="file://$pr_g_noref" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/five-out" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a remote without the pull request ref is refused naming the ref" \
  "$([ "$status" -eq 2 ] && printf '%s' "$out" | grep -q 'refs/pull/12/head' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_g_missing="file://$pr_g_root/no-such-remote.git"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$(pr_g_tmp six)" FAKE_GH_ORIGIN="$pr_g_missing" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/six-out" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: an unreachable remote is refused with a cured message that names it" \
  "$([ "$status" -eq 2 ] && printf '%s' "$out" | grep -qF -- "$pr_g_missing" && ! printf '%s' "$out" | grep -q 'fatal:' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_g_sess="$pr_g_root/sess"
mkdir "$pr_g_sess"
out="$(cd "$pr_g_repo" && pr_gh env -u PI_SESSION_ID TMPDIR="$(pr_g_tmp sess)" PI_SESSION_FILE="$pr_g_sess/s.jsonl" python3 "$code_review" prepare "$pr_g_url" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: inside pi the session dir is the default" \
  "$([ "$status" -eq 0 ] && [ -f "$pr_g_sess/s.files/acme-widget-pr12-r1.work/manifest.json" ] && [ ! -e "$pr_g_repo/.code-review" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', session dir holds '$(ls -A "$pr_g_sess")'"

out="$(cd "$pr_g_repo" && pr_gh env -u PI_SESSION_ID -u PI_SESSION_FILE TMPDIR="$(pr_g_tmp dotcode)" python3 "$code_review" prepare "$pr_g_url" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: outside pi ./.code-review/ is used and ignores itself" \
  "$([ "$status" -eq 0 ] && [ -f "$pr_g_repo/.code-review/acme-widget-pr12-r1.work/manifest.json" ] && [ "$(cat "$pr_g_repo/.code-review/.gitignore" 2>/dev/null)" = '*' ] && [ -z "$(git -C "$pr_g_repo" status --porcelain)" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', .code-review holds '$(ls -A "$pr_g_repo/.code-review" 2>&1)', git status '$(git -C "$pr_g_repo" status --porcelain)'"

mkdir "$pr_g_root/failed"
out="$(cd "$pr_g_repo" && pr_gh env FAKE_GH_FAIL=1 python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/failed" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a gh failure is an environment error" \
  "$([ "$status" -eq 2 ] && [ "$out" = 'code-review: fake gh: simulated failure' ] && [ -z "$(ls -A "$pr_g_root/failed")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_g_root/failed")'"

# pr_g_round <out-dir> <head sha> <round>: the round-1 template as the report of that round of the pull request.
pr_g_round() {
  mkdir -p "$1"
  sed -e "s#@HEAD@#$2#g" -e "s#^round: 1\$#round: $3#" "$FIX/pablo-code-review/rounds/r1-template.md" > "$1/acme-widget-pr12-r$3.md"
  pr_split_round "$1/acme-widget-pr12-r$3.md"
}
pr_g_round "$pr_g_root/same" "$pr_g_head" 1
out="$(cd "$pr_g_repo" && pr_gh env TMPDIR="$(pr_g_tmp same)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/same" 2>/dev/null)"
status=$?
pr_report "pablo-code-review prepare: a PR whose head is unchanged since the last round writes nothing" \
  "$([ "$status" -eq 3 ] && [ "$(printf '%s\n' "$out" | sed -n 1p)" = "No changes since round r1 (head ${pr_g_head:0:7})." ] && [ "$(ls -A "$pr_g_root/same")" = "acme-widget-pr12-r1.items.json
acme-widget-pr12-r1.md" ] && echo 1 || echo 0)" \
  "exit $status, stdout '$out', out-dir holds '$(ls -A "$pr_g_root/same")'"

pr_g_round "$pr_g_root/moved" "ffffffffffffffffffffffffffffffffffffffff" 1
out="$(cd "$pr_g_repo" && pr_gh env TMPDIR="$(pr_g_tmp moved)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/moved" 2>&1)"
status=$?
got="$(pr_json "$pr_g_root/moved/acme-widget-pr12-r2.work/manifest.json" 'str(doc["round"]) + " " + str(len(doc["prior"]))')"
pr_report "pablo-code-review prepare: a PR whose head moved opens the next round with the prior items" \
  "$([ "$status" -eq 0 ] && [ "$got" = '2 12' ] && echo 1 || echo 0)" \
  "exit $status, round and prior '$got', output '$out'"

# pablo-code-review comments, through the fake gh.
pr_m_base="$(pr_collected comments-base "$pr_merge")"
python3 "$code_review" finalize "$pr_m_base" > /dev/null 2>&1
# pr_m_copy <name>: a copy of the finalized pipeline work dir; prints its path.
pr_m_copy() { cp -R "$pr_m_base" "$pr_c_root/$1"; echo "$pr_c_root/$1"; }
# pr_comments <work> [VAR=value...]: runs comments with the fake gh; sets $status and $pr_m_out.
pr_comments() {
  local dir="$1"
  shift
  pr_m_out="$(pr_gh env "$@" python3 "$code_review" comments "$dir" 2>&1)"
  status=$?
}

pr_m_run="$(pr_m_copy comments-run)"
pr_comments "$pr_m_run"
pr_m_doc="$pr_m_run/comments.json"
pr_report "pablo-code-review comments: a comment 3 lines away is a candidate" \
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments ok; comments: 9' ] && [ "$(pr_json "$pr_m_doc" '9002 in doc["candidates"]["H2"]')" = True ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', H2 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]["H2"]')'"

pr_report "pablo-code-review comments: a comment 4 lines away is not a candidate" \
  "$([ "$status" -eq 0 ] && [ "$(pr_json "$pr_m_doc" '9003 in doc["candidates"]["H2"]')" = False ] && [ "$(pr_json "$pr_m_doc" '9003 in doc["candidates"]["L1"]')" = True ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', H2 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]["H2"]')', L1 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]["L1"]')'"

pr_m_fail="$(pr_m_copy comments-fail)"
pr_comments "$pr_m_fail" FAKE_GH_FAIL=1
got="$(pr_json "$pr_m_fail/comments.json" 'doc["status"] + "|" + doc["reason"] + "|" + str(len(doc["comments"])) + "|" + str(len(doc["candidates"]))')"
pr_report "pablo-code-review comments: a failed fetch records not checked" \
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments not checked: fake gh: simulated failure' ] && [ "$got" = 'not_checked|fake gh: simulated failure|0|0' ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', comments.json '$got'"

mkdir "$pr_g_root/range-out"
(cd "$pr_g_repo" && pr_gh python3 "$code_review" prepare main..feature --out-dir "$pr_g_root/range-out" > /dev/null 2>&1)
pr_g_range="$pr_g_root/range-out/widget-main..feature-r1.work"
pr_comments "$pr_g_range"
pr_report "pablo-code-review comments: a range target has no comments file" \
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments not applicable (not a pull request)' ] && [ -f "$pr_g_range/manifest.json" ] && [ ! -e "$pr_g_range/comments.json" ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', work dir holds '$(ls -A "$pr_g_range" 2>&1)'"

pr_m_whole="$(pr_m_copy comments-whole-file)"
python3 - "$pr_m_whole/items.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
next(item for item in doc["items"] if item["id"] == "B1")["locations"] = [{"path": "src/pay.ts", "start": None, "end": None}]
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
pr_comments "$pr_m_whole"
pr_report "pablo-code-review comments: a whole-file location matches every inline comment on the path" \
  "$([ "$status" -eq 0 ] && [ "$(pr_json "$pr_m_whole/comments.json" 'doc["candidates"]["B1"]')" = '[9004, 9007]' ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', B1 candidates '$(pr_json "$pr_m_whole/comments.json" 'doc["candidates"]["B1"]')'"

pr_report "pablo-code-review comments: an unlocated item gets no candidate" \
  "$([ "$(pr_json "$pr_m_doc" 'doc["candidates"]["G2"]')" = '[]' ] && echo 1 || echo 0)" \
  "G2 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"].get("G2")')'"

pr_report "pablo-code-review comments: a comment on another path never matches" \
  "$([ "$(pr_json "$pr_m_doc" 'any(c["id"] == 9005 for c in doc["comments"]) and not any(9005 in ids for ids in doc["candidates"].values())')" = True ] && echo 1 || echo 0)" \
  "candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]')'"

pr_report "pablo-code-review comments: only the items other than FYI have candidates" \
  "$([ "$(pr_json "$pr_m_doc" '",".join(sorted(doc["candidates"]))')" = 'B1,G1,G2,H1,H2,L1,L2,N1,Q1,Q2,Q3,Q4' ] && echo 1 || echo 0)" \
  "keys '$(pr_json "$pr_m_doc" '",".join(sorted(doc["candidates"]))')'"

want='inline:9001,inline:9002,inline:9003,inline:9004,inline:9005,inline:9006,inline:9007,review:8001,issue:7001'
got="$(pr_json "$pr_m_doc" '",".join(c["kind"] + ":" + str(c["id"]) for c in doc["comments"])')"
pr_report "pablo-code-review comments: comments are sorted by kind then id" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" "got '$got', want '$want'"

want='True 9001=resolved,9002=open,9003=open,9004=outdated,9005=open,9006=resolved,9007=open'
got="$(pr_json "$pr_m_doc" 'str(doc["resolved_state"]) + " " + ",".join(str(c["id"]) + "=" + c["status"] for c in doc["comments"] if c["kind"] == "inline")')"
pr_report "pablo-code-review comments: thread states map to resolved, outdated and open" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" "got '$got', want '$want'"

pr_m_threads="$(pr_m_copy comments-no-threads)"
pr_comments "$pr_m_threads" FAKE_GH_FAIL_THREADS=1
want='checked False 9001=open,9004=outdated'
got="$(pr_json "$pr_m_threads/comments.json" 'doc["status"] + " " + str(doc["resolved_state"]) + " " + ",".join(str(c["id"]) + "=" + c["status"] for c in doc["comments"] if c["id"] in (9001, 9004))')"
pr_report "pablo-code-review comments: without thread states no comment is resolved" \
  "$([ "$status" -eq 0 ] && [ "$got" = "$want" ] && echo 1 || echo 0)" "exit $status, output '$pr_m_out', got '$got', want '$want'"

want='[8001]'
got="$(pr_json "$pr_m_doc" '[c["id"] for c in doc["comments"] if c["kind"] == "review"]')"
pr_report "pablo-code-review comments: a review with an empty body is skipped" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" "got '$got', want '$want'"

cp "$pr_pipe/interpretation.json" "$pr_m_run/interpretation.json"
out="$(python3 "$code_review" render "$pr_m_run" 2>&1)"
status=$?
pr_report "pablo-code-review comments: render accepts the comments file it produced" \
  "$([ "$status" -eq 0 ] && grep -qxF 'Already raised by jdoe (https://git.example.test/acme/widget/pull/12#discussion_r9001, resolved)' "$pr_c_root/acme-widget-pr12-r1.md" && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_m_seed1="$(pr_m_copy comments-seed1)"
pr_m_seed2="$(pr_m_copy comments-seed2)"
pr_comments "$pr_m_seed1" PYTHONHASHSEED=1
pr_comments "$pr_m_seed2" PYTHONHASHSEED=2
pr_report "pablo-code-review comments: comments.json is byte-identical across hash seeds" \
  "$([ -s "$pr_m_seed1/comments.json" ] && cmp -s "$pr_m_seed1/comments.json" "$pr_m_seed2/comments.json" && echo 1 || echo 0)" \
  "files differ or are missing"
# pablo-code-review: an input file that is valid JSON of the wrong shape is a one-line error, never a traceback.
# pr_cli_malformed <command> <label> <work dir> <exit> <message>: the command exits with that status and prints exactly the message.
pr_cli_malformed() {
  want "pablo-code-review $1: $2" || return 0
  local cli_out cli_status
  cli_out="$(pr_gh python3 "$code_review" "$1" "$3" 2>&1)"
  cli_status=$?
  pr_report "pablo-code-review $1: $2" \
    "$([ "$cli_status" -eq "$4" ] && [ "$cli_out" = "$5" ] && echo 1 || echo 0)" \
    "exit $cli_status, output $cli_out"
}

dir="$(pr_work cli-manifest-list)"
printf '[]\n' > "$dir/manifest.json"
pr_cli_malformed collect "a manifest that is not an object is an input error" "$dir" 2 \
  "code-review: $dir/manifest.json: must be a JSON object"

dir="$(pr_work cli-manifest-key)"
printf '{"diff": "diff.patch"}\n' > "$dir/manifest.json"
pr_cli_malformed collect "a manifest without a required key is an input error" "$dir" 2 \
  "code-review: $dir/manifest.json: missing key \"target\""

# The reports name the outside diff as handed in, so only the manifest check can refuse it.
for kind in dotdot absolute; do
  dir="$(pr_work "cli-diff-outside-$kind")"
  if [ "$kind" = dotdot ]; then
    named=../outside.patch
    outside="$dir/$named"
    label="a manifest diff with .. is rejected"
  else
    named="$pr_c_root/absolute-outside.patch"
    outside="$named"
    label="a manifest diff with an absolute path is rejected"
  fi
  cp "$dir/diff.patch" "$pr_c_root/$(basename "$named")"
  sed -i.bak "s#handed-in: $dir/diff.patch#handed-in: $outside#" "$dir/code-reviewer.md" "$dir/code-qa.md"
  rm -f "$dir"/*.bak
  python3 - "$dir/manifest.json" "$named" <<'PY'
import json, sys
path, named = sys.argv[1:]
doc = json.load(open(path))
doc["diff"] = named
json.dump(doc, open(path, "w"))
PY
  pr_cli_malformed collect "$label" "$dir" 1 \
    "code-review: $dir/manifest.json: diff must be a path inside the work dir: $named"
done

dir="$(pr_collected cli-groups-list)"
printf '[]\n' > "$dir/groups.json"
pr_cli_malformed finalize "a groups.json that is not an object is an input error" "$dir" 2 \
  "code-review: $dir/groups.json: must be a JSON object"

dir="$(pr_collected cli-records-key)"
printf '{"agents": {}}\n' > "$dir/records.json"
pr_cli_malformed finalize "a records.json without records is an input error" "$dir" 2 \
  "code-review: $dir/records.json: missing key \"records\""

dir="$(pr_collected cli-records-shape)"
python3 - "$dir/records.json" <<'PY'
import json, sys
path = sys.argv[1]
doc = json.load(open(path))
doc["records"] = [1]
json.dump(doc, open(path, "w"))
PY
if want "pablo-code-review finalize: a record of the wrong shape is one input-error line"; then
  out="$(python3 "$code_review" finalize "$dir" 2>&1)"
  status=$?
  pr_report "pablo-code-review finalize: a record of the wrong shape is one input-error line" \
    "$([ "$status" -eq 2 ] && [ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -eq 1 ] && [[ "$out" == "code-review: finalize: an input file has an unexpected shape ("* ]] && echo 1 || echo 0)" \
    "exit $status, output $out"
fi

dir="$(pr_m_copy cli-items-list)"
printf '[]\n' > "$dir/items.json"
pr_cli_malformed comments "an items.json that is not an object is an input error" "$dir" 2 \
  "code-review: $dir/items.json: must be a JSON object"

dir="$(pr_m_copy cli-render-items)"
cp "$pr_pipe/interpretation.json" "$dir/"
printf '[]\n' > "$dir/items.json"
pr_cli_malformed render "an items.json that is not an object is an input error" "$dir" 2 \
  "code-review: $dir/items.json: must be a JSON object"

dir="$(pr_m_copy cli-render-comments)"
cp "$pr_pipe/interpretation.json" "$dir/"
printf '[]\n' > "$dir/comments.json"
pr_cli_malformed render "a comments.json that is not an object is an input error" "$dir" 2 \
  "code-review: $dir/comments.json: must be a JSON object"

if want "pablo-code-review prepare: a manifest that is not an object does not hide the work dir of another target"; then
  pr_cli_repo="$pr_c_root/cli-widget"
  mkdir -p "$pr_cli_repo/src" "$pr_c_root/cli-out"
  git -C "$pr_cli_repo" init -q
  git -C "$pr_cli_repo" symbolic-ref HEAD refs/heads/main
  printf 'export const a = 1;\n' > "$pr_cli_repo/src/a.ts"
  git -C "$pr_cli_repo" add -A
  pr_commit "$pr_cli_repo" base
  git -C "$pr_cli_repo" checkout -q -b feature
  printf 'export const a = 2;\n' > "$pr_cli_repo/src/a.ts"
  git -C "$pr_cli_repo" add -A
  pr_commit "$pr_cli_repo" change
  pr_cli_work="$pr_c_root/cli-out/cli-widget-main..feature-r1.work"
  mkdir -p "$pr_cli_work"
  printf '[]\n' > "$pr_cli_work/manifest.json"
  out="$(cd "$pr_cli_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_c_root/cli-out" 2>&1)"
  status=$?
  pr_report "pablo-code-review prepare: a manifest that is not an object does not hide the work dir of another target" \
    "$([ "$status" -eq 2 ] && [ "$out" = "code-review: $pr_cli_work holds the work of another target" ] && echo 1 || echo 0)" \
    "exit $status, output $out"
fi

if want "pablo-code-review prepare: a confirm file lists the findings a delta round confirms"; then
  pr_cf_repo="$pr_c_root/confirm-repo"
  mkdir -p "$pr_cf_repo/src" "$pr_c_root/confirm-out"
  git -C "$pr_cf_repo" init -q
  git -C "$pr_cf_repo" symbolic-ref HEAD refs/heads/main
  printf 'export const a = 1;\n' > "$pr_cf_repo/src/a.ts"
  git -C "$pr_cf_repo" add -A
  pr_commit "$pr_cf_repo" base
  git -C "$pr_cf_repo" checkout -q -b feature
  printf 'export const a = 2;\n' > "$pr_cf_repo/src/a.ts"
  git -C "$pr_cf_repo" add -A
  pr_commit "$pr_cf_repo" change
  pr_cf_work="$pr_c_root/confirm-out/confirm-repo-main..feature-r1.work"
  pr_cf_row='{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}'
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [%s]}\n' "$pr_cf_row" > "$pr_c_root/confirm-r2.json"
  out="$(cd "$pr_cf_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_c_root/confirm-out" --confirm "$pr_c_root/confirm-r2.json" 2>&1)"
  status=$?
  ok=1
  [ "$status" -eq 0 ] && cmp -s "$pr_c_root/confirm-r2.json" "$pr_cf_work/confirms.json" || ok=0
  detail="exit $status, confirms '$(cat "$pr_cf_work/confirms.json" 2>&1)', output $out"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2"}]}\n' > "$pr_c_root/confirm-malformed.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [%s, %s]}\n' "$pr_cf_row" "$pr_cf_row" > "$pr_c_root/confirm-repeated.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": 1, "id": "M1", "severity": "CRITICAL", "location": "src/a.ts:1-2", "title": "the delta finding"}]}\n' > "$pr_c_root/confirm-severity.json"
  printf '[]\n' > "$pr_c_root/confirm-list.json"
  printf '{"schema": "pablo-code-review/confirms/v2", "findings": [%s]}\n' "$pr_cf_row" > "$pr_c_root/confirm-schema.json"
  printf '{"schema": "pablo-code-review/confirms/v1"}\n' > "$pr_c_root/confirm-absent.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [%s], "extra": 1}\n' "$pr_cf_row" > "$pr_c_root/confirm-extra.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": {}}\n' > "$pr_c_root/confirm-not-list.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": ["M1"]}\n' > "$pr_c_root/confirm-row-string.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": true, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}]}\n' > "$pr_c_root/confirm-round-true.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": 0, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}]}\n' > "$pr_c_root/confirm-round-zero.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": 1, "id": "", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}]}\n' > "$pr_c_root/confirm-empty-id.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "   ", "title": "the delta finding"}]}\n' > "$pr_c_root/confirm-empty-location.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "  "}]}\n' > "$pr_c_root/confirm-empty-title.json"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": [{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding", "extra": 1}]}\n' > "$pr_c_root/confirm-row-extra.json"
  printf '{not json\n' > "$pr_c_root/confirm-unreadable.json"
  for name in malformed repeated severity list schema absent extra not-list row-string round-true round-zero empty-id empty-location empty-title row-extra; do
    case "$name" in
      malformed) want_line='findings[0]: missing key "title"' ;;
      repeated) want_line='findings: duplicate id r1:M1' ;;
      severity) want_line='findings[0].severity: must be one of BLOCK, HIGH, MEDIUM, LOW, NIT, GAP, QUESTION, FYI' ;;
      list) want_line='must be a JSON object' ;;
      schema) want_line='schema: must be "pablo-code-review/confirms/v1"' ;;
      absent) want_line='missing key "findings"' ;;
      extra) want_line='unknown key "extra"' ;;
      not-list) want_line='findings: must be a list' ;;
      row-string) want_line='findings[0]: must be an object' ;;
      round-true|round-zero) want_line='findings[0].round: must be a positive integer' ;;
      empty-id) want_line='findings[0].id: must be a non-empty string' ;;
      empty-location) want_line='findings[0].location: must be a non-empty string' ;;
      empty-title) want_line='findings[0].title: must be a non-empty string' ;;
      row-extra) want_line='findings[0]: unknown key "extra"' ;;
    esac
    out="$(cd "$pr_cf_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_c_root/confirm-out-$name" --confirm "$pr_c_root/confirm-$name.json" 2>&1)"
    status=$?
    detail="$detail; $name exit $status ($out)"
    [ "$status" -eq 2 ] || ok=0
    [ "$out" = "code-review: $pr_c_root/confirm-$name.json: $want_line" ] || ok=0
    [ ! -e "$pr_c_root/confirm-out-$name" ] || ok=0
  done
  out="$(cd "$pr_cf_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_c_root/confirm-out-unreadable" --confirm "$pr_c_root/confirm-unreadable.json" 2>&1)"
  status=$?
  detail="$detail; unreadable exit $status ($out)"
  [ "$status" -eq 2 ] || ok=0
  case "$out" in
    "code-review: cannot read $pr_c_root/confirm-unreadable.json: "*) ;;
    *) ok=0 ;;
  esac
  [ ! -e "$pr_c_root/confirm-out-unreadable" ] || ok=0
  pr_report "pablo-code-review prepare: a confirm file lists the findings a delta round confirms" \
    "$ok" "$detail"
fi

if want "pablo-code-review finalize: confirm.json must answer every finding it was asked about"; then
  ok=1
  detail=""
  pr_cf_findings='[{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}, {"round": 1, "id": "L1", "severity": "LOW", "location": "src/b.ts:3", "title": "the open finding"}]'
  dir="$(pr_collected fin-confirm-ok "$pr_merge")"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": %s}\n' "$pr_cf_findings" > "$dir/confirms.json"
  printf '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": "the repair landed"}, {"round": 1, "id": "L1", "status": "open", "reason": null}]}\n' > "$dir/confirm.json"
  out="$(python3 "$code_review" finalize "$dir" 2>&1)"
  status=$?
  want_rows='[{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding", "status": "resolved", "reason": "the repair landed"}, {"round": 1, "id": "L1", "severity": "LOW", "location": "src/b.ts:3", "title": "the open finding", "status": "open", "reason": null}]'
  got="$(pr_json "$dir/items.json" 'json.dumps(doc["confirmations"])')"
  [ "$status" -eq 0 ] || ok=0
  [ "$(printf '%s' "$got" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin), sort_keys=True))' 2>/dev/null)" = "$(printf '%s' "$want_rows" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin), sort_keys=True))')" ] || ok=0
  detail="$detail; covering exit $status rows '$got' output $out"

  pr_cf_answers() { # <label> <findings json> <rows json> <expected stderr line>
    local name="$1" rows="$3" want_line="$4" dir_here
    dir_here="$(pr_collected "fin-confirm-$name" "$pr_merge")"
    printf '{"schema": "pablo-code-review/confirms/v1", "findings": %s}\n' "$2" > "$dir_here/confirms.json"
    printf '{"schema": "pablo-code-review/confirmations/v1", "rows": %s}\n' "$rows" > "$dir_here/confirm.json"
    local refused
    refused="$(python3 "$code_review" finalize "$dir_here" 2>&1)"
    local code=$?
    detail="$detail; $name exit $code ($refused)"
    [ "$code" -eq 1 ] || ok=0
    [ "$refused" = "code-review: $dir_here/confirm.json: $want_line" ] || ok=0
    [ ! -e "$dir_here/items.json" ] || ok=0
  }
  pr_cf_answers "missing-row" "$pr_cf_findings" \
    '[{"round": 1, "id": "M1", "status": "resolved", "reason": null}]' \
    'rows: missing id r1:L1'
  pr_cf_answers "unknown-id" "$pr_cf_findings" \
    '[{"round": 1, "id": "M1", "status": "resolved", "reason": null}, {"round": 1, "id": "L1", "status": "resolved", "reason": null}, {"round": 1, "id": "H9", "status": "resolved", "reason": null}]' \
    'rows: unknown id r1:H9'
  pr_cf_answers "bad-status" "$pr_cf_findings" \
    '[{"round": 1, "id": "M1", "status": "pending", "reason": null}, {"round": 1, "id": "L1", "status": "resolved", "reason": null}]' \
    'rows[0].status: must be resolved or open'

  pr_cf_single='[{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}]'
# pr_cf_problems <name> <confirm.json text> <expected lines after the path, one per line>: finalize answers one finding with exactly those lines and writes no items.json.
  pr_cf_problems() {
    local name="$1" text="$2" suffix="$3" dir_here out code want
    dir_here="$(pr_collected "fin-confirm-$name" "$pr_merge")"
    printf '{"schema": "pablo-code-review/confirms/v1", "findings": %s}\n' "$pr_cf_single" > "$dir_here/confirms.json"
    printf '%s\n' "$text" > "$dir_here/confirm.json"
    out="$(python3 "$code_review" finalize "$dir_here" 2>&1)"
    code=$?
    want="$(printf '%s\n' "$suffix" | sed "s#^#code-review: $dir_here/confirm.json: #")"
    detail="$detail; $name exit $code ($out)"
    [ "$code" -eq 1 ] || ok=0
    [ "$out" = "$want" ] || ok=0
    [ ! -e "$dir_here/items.json" ] || ok=0
  }
  pr_cf_problems "not-object" '[]' \
    'must be a JSON object'
  pr_cf_problems "wrong-schema" \
    '{"schema": "pablo-code-review/confirmations/v2", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": null}]}' \
    'schema: must be "pablo-code-review/confirmations/v1"'
  pr_cf_problems "rows-not-list" '{"schema": "pablo-code-review/confirmations/v1", "rows": {}}' \
    'rows: must be a list'
  pr_cf_problems "row-not-object" '{"schema": "pablo-code-review/confirmations/v1", "rows": ["M1"]}' \
    $'rows: missing id r1:M1\nrows[0]: must be an object'
  pr_cf_problems "row-extra" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": null, "extra": 1}]}' \
    $'rows: missing id r1:M1\nrows[0]: unknown key "extra"'
  pr_cf_problems "row-missing" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved"}]}' \
    $'rows: missing id r1:M1\nrows[0]: missing key "reason"'
  pr_cf_problems "duplicate" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": null}, {"round": 1, "id": "M1", "status": "open", "reason": null}]}' \
    'rows: duplicate id r1:M1'
  pr_cf_problems "round-true" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": true, "id": "M1", "status": "resolved", "reason": null}]}' \
    $'rows: missing id r1:M1\nrows[0].round: must be a positive integer'
  pr_cf_problems "round-zero" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 0, "id": "M1", "status": "resolved", "reason": null}]}' \
    $'rows: missing id r1:M1\nrows[0].round: must be a positive integer'
  pr_cf_problems "empty-id" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "", "status": "resolved", "reason": null}]}' \
    $'rows: missing id r1:M1\nrows[0].id: must be a non-empty string'
  pr_cf_problems "reason-blank" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": "   "}]}' \
    'rows[0].reason: must be null or a single non-empty line'
  pr_cf_problems "reason-multiline" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": "a\nb"}]}' \
    'rows[0].reason: must be null or a single non-empty line'
  pr_cf_problems "doc-missing" '{"schema": "pablo-code-review/confirmations/v1"}' \
    'missing key "rows"'
  pr_cf_problems "doc-extra" \
    '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": null}], "extra": 1}' \
    'unknown key "extra"'

  pr_cf_absent="$(pr_collected fin-confirm-absent "$pr_merge")"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": %s}\n' "$pr_cf_single" > "$pr_cf_absent/confirms.json"
  out="$(python3 "$code_review" finalize "$pr_cf_absent" 2>&1)"
  status=$?
  detail="$detail; absent exit $status ($out)"
  [ "$status" -eq 1 ] || ok=0
  [ "$out" = "code-review: $pr_cf_absent/confirm.json: confirm.json is required for the findings the round was asked to confirm" ] || ok=0
  [ ! -e "$pr_cf_absent/items.json" ] || ok=0
  printf '{not json\n' > "$pr_cf_absent/confirm.json"
  out="$(python3 "$code_review" finalize "$pr_cf_absent" 2>&1)"
  status=$?
  detail="$detail; unreadable exit $status ($out)"
  [ "$status" -eq 2 ] || ok=0
  case "$out" in
    "code-review: cannot read $pr_cf_absent/confirm.json: "*) ;;
    *) ok=0 ;;
  esac
  [ ! -e "$pr_cf_absent/items.json" ] || ok=0

  pr_report "pablo-code-review finalize: confirm.json must answer every finding it was asked about" \
    "$ok" "$detail"
fi

if want "pablo-code-review findings: the round reports the confirmations it was asked about"; then
  ok=1
  detail=""
  pr_cf_findings='[{"round": 1, "id": "M1", "severity": "MEDIUM", "location": "src/a.ts:1-2", "title": "the delta finding"}, {"round": 1, "id": "L1", "severity": "LOW", "location": "src/b.ts:3", "title": "the open finding"}]'
  dir="$(pr_collected fin-find-confirms "$pr_merge")"
  printf '{"schema": "pablo-code-review/confirms/v1", "findings": %s}\n' "$pr_cf_findings" > "$dir/confirms.json"
  printf '{"schema": "pablo-code-review/confirmations/v1", "rows": [{"round": 1, "id": "M1", "status": "resolved", "reason": "the repair landed"}, {"round": 1, "id": "L1", "status": "open", "reason": null}]}\n' > "$dir/confirm.json"
  python3 "$code_review" finalize "$dir" > /dev/null 2>&1
  out="$(python3 "$code_review" findings "$dir" 2>&1)"
  status=$?
  report="$(printf '%s' "$out" | sed -n 's/^code-review: findings \(.*\); verdict: .*$/\1/p')"
  want_block="$(printf '## Confirmations\n| Finding | Severity | Location | Title | Status |\n|---|---|---|---|---|\n| r1:M1 | MEDIUM | src/a.ts:1-2 | the delta finding | resolved: the repair landed |\n| r1:L1 | LOW | src/b.ts:3 | the open finding | open |')"
  got_block="$(python3 - "$report" <<'PY'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
start = text.find("## Confirmations")
if start < 0:
    print("")
    raise SystemExit
end = text.find("\n\n", start)
print(text[start:] if end < 0 else text[start:end])
PY
)"
  detail="$detail; confirmations exit $status report '$report' block '$got_block' output $out"
  [ "$status" -eq 0 ] && [ -f "$report" ] && [ "$got_block" = "$want_block" ] || ok=0
  quiet="$(pr_collected fin-find-quiet "$pr_merge")"
  python3 "$code_review" finalize "$quiet" > /dev/null 2>&1
  out="$(python3 "$code_review" findings "$quiet" 2>&1)"
  status=$?
  report="$(printf '%s' "$out" | sed -n 's/^code-review: findings \(.*\); verdict: .*$/\1/p')"
  detail="$detail; silent exit $status report '$report'"
  [ "$status" -eq 0 ] && [ -f "$report" ] && ! grep -q '^## Confirmations' "$report" || ok=0
  pr_report "pablo-code-review findings: the round reports the confirmations it was asked about" \
    "$ok" "$detail"
fi

rm -rf "$pr_g_root"
rm -rf "$pr_c_root"

# run_tests filter: the runner core and summary run around synthetic cases, so each case stays fast.
filter_dir="$(mktemp -d)"
mkdir "$filter_dir/tests"
{
  sed -n '1,/^# --- end of runner core ---$/p' "$ROOT/tests/run_tests.sh"
  cat <<'CASES'
expect "pablo-code-review finalize: ids follow severity then location" 0 true
expect "pablo-code-review finalize: a missing groups.json is an environment error" 0 touch "$FILTER_SENTINEL"
pass "gen_index kept the real region"
expect "check_repo accepts valid fixtures" 0 true
CASES
  sed -n '/^# --- summary ---$/,$p' "$ROOT/tests/run_tests.sh"
} > "$filter_dir/tests/run_tests.sh"
# filter_mini [REGEX]: runs the assembled runner; the sentinel file shows whether the touching case ran.
filter_mini() {
  FILTER_SENTINEL="$filter_dir/ran" bash "$filter_dir/tests/run_tests.sh" "$@" 2>&1
}

filter_one='^pablo-code-review finalize: ids follow severity then location$'
if want "run_tests filter: one label runs exactly that case"; then
  out="$(filter_mini "$filter_one")"
  status=$?
  pr_report "run_tests filter: one label runs exactly that case" \
    "$([ "$status" -eq 0 ] && [ "$out" = "$(printf 'ok   pablo-code-review finalize: ids follow severity then location\ntests: 1 passed, 0 failed, 3 skipped (filter: %s)' "$filter_one")" ] && [ ! -e "$filter_dir/ran" ] && echo 1 || echo 0)" \
    "exit $status, output $out"
fi

filter_none='^no such label$'
if want "run_tests filter: a filter that matches nothing exits 1 with a message"; then
  out="$(filter_mini "$filter_none")"
  status=$?
  pr_report "run_tests filter: a filter that matches nothing exits 1 with a message" \
    "$([ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qxF "no case matched filter: $filter_none" && [ ! -e "$filter_dir/ran" ] && echo 1 || echo 0)" \
    "exit $status, output $out"
fi

if want "run_tests filter: a filtered run accounts for every case of the unfiltered run"; then
  out="$(filter_mini)"
  status=$?
  filtered="$(filter_mini "$filter_none" | sed -n 's/^tests: 0 passed, 0 failed, \([0-9][0-9]*\) skipped.*/\1/p')"
  pr_report "run_tests filter: a filtered run accounts for every case of the unfiltered run" \
    "$([ "$status" -eq 0 ] && [ "$(printf '%s\n' "$out" | tail -n 1)" = 'tests: 4 passed, 0 failed' ] && [ "$filtered" = 4 ] && [ -e "$filter_dir/ran" ] && echo 1 || echo 0)" \
    "exit $status, unfiltered '$out', filtered total '$filtered'"
fi
rm -rf "$filter_dir"

# pablo-code-review agent-docs: the code-qa reference examples follow the parser grammar.
pr_qa_refs="$ROOT/agents/coding/code-qa/references"
pr_qa_ref_files=("$pr_qa_refs/findings-examples.md" "$pr_qa_refs/bad-findings-examples.md" "$pr_qa_refs/prescriptions-examples.md")
# pr_docs_wrapped_headers <files>: one line per numbered finding header not followed by a blank line, a fence or a label.
pr_docs_wrapped_headers() {
  awk '
    FNR == 1 { pending = 0 }
    pending && $0 !~ /^[[:space:]]*$/ && $0 !~ /^[[:space:]]*```/ && $0 !~ /^[[:space:]]+(Failure scenario|Premises|Lens|Prescription): / { print FILENAME ":" pending ": the header continues on the next line" }
    { pending = 0 }
    /^ *[0-9]+\. \[(BLOCK|HIGH|MEDIUM|LOW)\] / { pending = FNR }
  ' "$@"
}
# pr_docs_headers_without_location <file>: one line per header of a good example that does not carry a location and a defect.
pr_docs_headers_without_location() {
  grep -nE '^ *[0-9]+\. \[(BLOCK|HIGH|MEDIUM|LOW)\] ' "$1" | grep -vE '\] [^ |`:]+:[1-9][0-9]*(-[1-9][0-9]*)?: [^ ]'
}
# pr_docs_bad_coverage <files>: one line per coverage example that does not match the coverage grammar.
pr_docs_bad_coverage() {
  grep -nE ': (COVERED|PARTIAL|NOT COVERED) \(' "$@" |
    grep -vE '^[^:]+:[0-9]+:- ([^ |`:()]+(:[1-9][0-9]*(-[1-9][0-9]*)?)?|\(other changed paths\)|\(no integration suite\)): (COVERED|PARTIAL|NOT COVERED) \(.+\)$'
}
# pr_docs_wrapped_questions <files>: one line per Open Question example that continues on an indented line.
pr_docs_wrapped_questions() {
  awk '
    FNR == 1 { pending = 0 }
    pending && $0 ~ /^[[:space:]]+[^[:space:]]/ && $0 !~ /^[[:space:]]*```/ && $0 !~ /^[[:space:]]+Prescription: / { print FILENAME ":" pending ": the Open Question continues on the next line" }
    { pending = 0 }
    /^ *- ([^ :]+:[0-9]+(-[0-9]+)?|\(no file\)) - / { pending = FNR }
  ' "$@"
}

got="$(pr_docs_wrapped_headers "${pr_qa_ref_files[@]}"; pr_docs_headers_without_location "${pr_qa_ref_files[0]}")"
pr_report "pablo-code-review agent-docs: every code-qa example header is one line" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | wc -l | tr -d ' ') violations: $(printf '%s\n' "$got" | sed "s#$ROOT/##" | paste -sd ' ' -)"

got="$(pr_docs_bad_coverage "${pr_qa_ref_files[@]}")"
pr_report "pablo-code-review agent-docs: every code-qa coverage example matches the grammar" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | wc -l | tr -d ' ') violations: $(printf '%s\n' "$got" | sed "s#$ROOT/##" | paste -sd ' ' -)"

got="$(pr_docs_wrapped_questions "${pr_qa_ref_files[@]}")"
pr_report "pablo-code-review agent-docs: every code-qa Open Question example is one line" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | wc -l | tr -d ' ') violations: $(printf '%s\n' "$got" | sed "s#$ROOT/##" | paste -sd ' ' -)"

# The example report is assembled from lines of the references: finding 1 of findings-examples.md, a coverage line and a doubt.
pr_docs_root="$(cd "$(mktemp -d)" && pwd -P)"
{
  printf '## Code QA: example\ndiff: handed-in: example.patch\n\n### Findings (most severe first)\n'
  awk '$0 == "1. [BLOCK] services/orders/ShipmentService.kt:88: audit gate narrowed from OR to AND" { on = 1 } on && /^```/ { exit } on' "$pr_qa_refs/findings-examples.md"
  printf '\n### Integration Coverage\n'
  grep -E '^- services/notifications/Backoff\.kt:74: NOT COVERED \(' "$pr_qa_refs/findings-examples.md"
  printf '\n### Open Questions / Doubts\n'
  grep -E '^- services/sync/SyncJob\.kt:41 - ' "$pr_qa_refs/findings-examples.md"
  printf '\n### Verdict: BLOCK\n'
} > "$pr_docs_root/report.md"
out="$(python3 "$code_review" parse --agent code-qa "$pr_docs_root/report.md" 2>&1)"
status=$?
pr_report "pablo-code-review agent-docs: the example reports parse" \
  "$([ "$status" -eq 0 ] && echo 1 || echo 0)" \
  "exit $status, output $out"
rm -rf "$pr_docs_root"

# pablo-code-review repo_cache: the cache layout, the stderr classes and the clone at the expected head.
rc_scripts="$ROOT/skills/coding/pablo-code-review/scripts"

got="$(python3 - "$rc_scripts" <<'PY' 2>&1
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import repo_cache

root = Path("cache")
lines = [str(repo_cache.repo_dir("github.com", "acme", "widget", root))]
for segment in ("..", "", "acme/widget", ".git"):
    try:
        repo_cache.repo_dir("github.com", segment, "widget", root)
    except repo_cache.RepoError as error:
        lines.append(f"{segment!r} -> {error}")
    else:
        lines.append(f"{segment!r} -> no error")
print(" | ".join(lines))
PY
)"
pr_report "pablo-code-review repo_cache: repo_dir maps host, org and repo under the root and rejects an unsafe segment" \
  "$([ "$got" = "cache/repos/github.com/acme/widget | '..' -> invalid path segment: '..' | '' -> invalid path segment: '' | 'acme/widget' -> invalid path segment: 'acme/widget' | '.git' -> invalid path segment: '.git'" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$rc_scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from repo_cache import classify

lines = [
    "fatal: No space left on device",
    "remote: Disk quota exceeded",
    "fatal: could not read Username: terminal prompts disabled",
    "error: Authentication failed for remote",
    "fatal: repository not found",
    "fatal: the requested ref does not exist",
    "fatal: 'nope.git' does not appear to be a git repository",
    "fatal: couldn't find remote ref refs/pull/9/head",
    "fatal: no such ref",
    "fatal: unable to access remote: Could not resolve host",
    "fatal: Connection reset by peer",
    "fatal: TRANSPORT ERROR: SSL certificate problem",
    "fatal: something else went wrong",
]
print(" | ".join(f"{line} -> {classify(line)}" for line in lines))
PY
)"
pr_report "pablo-code-review repo_cache: classify reads one category from each canonical stderr line" \
  "$([ "$got" = "fatal: No space left on device -> disk | remote: Disk quota exceeded -> disk | fatal: could not read Username: terminal prompts disabled -> auth | error: Authentication failed for remote -> auth | fatal: repository not found -> not_found | fatal: the requested ref does not exist -> not_found | fatal: 'nope.git' does not appear to be a git repository -> not_found | fatal: couldn't find remote ref refs/pull/9/head -> not_found | fatal: no such ref -> not_found | fatal: unable to access remote: Could not resolve host -> network | fatal: Connection reset by peer -> network | fatal: TRANSPORT ERROR: SSL certificate problem -> network | fatal: something else went wrong -> other" ] && echo 1 || echo 0)" \
  "got '$got'"

rc_root="$(mktemp -d)"
rc_src="$rc_root/source"
rc_bare="$rc_root/remote.git"
mkdir -p "$rc_src"
git -C "$rc_src" init -q
printf 'one\n' > "$rc_src/a.txt"
git -C "$rc_src" add -A
pr_commit "$rc_src" one
rc_sha="$(git -C "$rc_src" rev-parse HEAD)"
git clone -q --bare "$rc_src" "$rc_bare"
git -C "$rc_bare" update-ref refs/pull/1/head "$rc_sha"
printf 'two\n' > "$rc_src/b.txt"
git -C "$rc_src" add -A
pr_commit "$rc_src" two
rc_moved="$(git -C "$rc_src" rev-parse HEAD)"

got="$(python3 - "$rc_scripts" "$rc_root/cache" "file://$rc_bare" "refs/pull/1/head" "$rc_sha" "$rc_moved" <<'PY' 2>&1
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from repo_cache import RepoError, ensure_head, repo_dir

cache, remote, ref, sha, moved = sys.argv[2:7]
path = repo_dir("local", "acme", "widget", Path(cache))

def plant(where: Path) -> bool:
    """Leave a witness file inside the clone; False when there is no clone to write into."""
    if not where.is_dir():
        return False
    (where / "witness").write_text("kept\n", encoding="utf-8")
    return True

ensure_head(remote, path, ref, sha)
head = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
detached = subprocess.run(["git", "-C", str(path), "symbolic-ref", "-q", "HEAD"], capture_output=True).returncode != 0
planted = plant(path)
ensure_head(remote, path, ref, sha)
kept = planted and (path / "witness").is_file()
staging = [entry.name for entry in path.parent.iterdir() if entry.name.startswith(".staging-")] if path.parent.is_dir() else []
try:
    ensure_head(remote, path, ref, moved)
except RepoError as error:
    message = str(error)
    refused = "ok" if sha in message and moved in message and "moved" in message else message
else:
    refused = "no error"
print(f"path={path.name} head={head} detached={int(detached)} kept={int(kept)} staging={len(staging)} refused={refused}")
PY
)"
pr_report "pablo-code-review repo_cache: ensure_head clones, verifies the fetched head, reuses the clone and refuses a moved PR" \
  "$([ "$got" = "path=widget head=$rc_sha detached=1 kept=1 staging=0 refused=ok" ] && echo 1 || echo 0)" \
  "got '$got', want 'path=widget head=$rc_sha detached=1 kept=1 staging=0 refused=ok'"

got="$(python3 - "$rc_scripts" "$rc_root/cache-no-ref" "file://$rc_bare" "refs/pull/99/head" <<'PY' 2>&1
import os
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from repo_cache import RepoError, ensure_head, repo_dir

# The cured categories read English stderr, so git is pinned to the C locale.
os.environ["LC_ALL"] = "C"
os.environ["LANG"] = "C"
cache, remote, ref = sys.argv[2:5]
path = repo_dir("local", "acme", "widget", Path(cache))
try:
    ensure_head(remote, path, ref, "0" * 40)
except RepoError as error:
    message = str(error)
    names = message.startswith(f"the remote or the ref does not exist: {remote}")
    print(f"names={int(names)} ref={int(ref in message)} raw={int('fatal:' in message)} message={message}")
else:
    print("no error")
PY
)"
pr_report "pablo-code-review repo_cache: a failed fetch names the remote in the cured phrase and names the ref, never the raw stderr" \
  "$([ "$got" = "names=1 ref=1 raw=0 message=the remote or the ref does not exist: file://$rc_bare (ref refs/pull/99/head)" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$rc_scripts" "$rc_root/cache-no-remote" "file://$rc_root/nope.git" <<'PY' 2>&1
import os
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from repo_cache import RepoError, ensure_head, repo_dir

# The cured categories read English stderr, so git is pinned to the C locale.
os.environ["LC_ALL"] = "C"
os.environ["LANG"] = "C"
cache, remote = sys.argv[2:4]
path = repo_dir("local", "acme", "widget", Path(cache))
try:
    ensure_head(remote, path, "refs/pull/1/head", "0" * 40)
except RepoError as error:
    message = str(error)
    print(f"raw={int('fatal:' in message)} message={message}")
else:
    print("no error")
PY
)"
pr_report "pablo-code-review repo_cache: a failed clone names the remote and, for a credential failure, the gh action" \
  "$([ "$got" = "raw=0 message=git could not authenticate against the remote: file://$rc_root/nope.git (check gh auth status and gh auth setup-git)" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$rc_scripts" "$rc_root/cache-locale-es" "$rc_root/cache-locale-c" "file://$rc_root/nope.git" <<'PY' 2>&1
import os
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from repo_cache import RepoError, ensure_head, repo_dir

# The caller locale is Spanish, the one this machine runs git in; the C run is the control.
def clone_message(cache: str) -> str:
    """The message of the RepoError a clone of a remote that does not exist raises."""
    try:
        ensure_head(sys.argv[4], repo_dir("local", "acme", "widget", Path(cache)), "refs/pull/1/head", "0" * 40)
    except RepoError as error:
        return str(error)
    return "no error"

os.environ["LC_ALL"] = "es_AR.utf8"
os.environ["LANG"] = "es_AR.utf8"
spanish = clone_message(sys.argv[2])
os.environ["LC_ALL"] = "C"
os.environ["LANG"] = "C"
latin = clone_message(sys.argv[3])
print(f"same={int(spanish == latin)} message={spanish}")
PY
)"
pr_report "pablo-code-review repo_cache: a failed clone reads the same stderr class under the caller locale and under the C locale" \
  "$([ "$got" = "same=1 message=git could not authenticate against the remote: file://$rc_root/nope.git (check gh auth status and gh auth setup-git)" ] && echo 1 || echo 0)" \
  "got '$got'"
rm -rf "$rc_root"

# refactor-planner references: the files of agents/coding/refactor-planner/references agree with the Language scope table.
# rp_refs_problems <agent-dir>: prints ok, or one sorted line per violation of the references contract.
rp_refs_problems() {
  python3 - "$@" <<'PY'
import os, re, sys

agent = sys.argv[1]
refs = os.path.join(agent, "references")
GENERIC = "detection-cues-generic.md"
problems = []

detection = open(os.path.join(refs, "detection.md"), encoding="utf-8").read().split("\n")
rows = []
if "### Language scope" in detection:
    table = []
    for line in detection[detection.index("### Language scope") + 1:]:
        if line.startswith("|"):
            table.append(line)
        elif table:
            break
    for line in table[2:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append((re.findall(r"`([^`]+)`", cells[0]), cells[1], cells[2].strip("`"), cells[3].strip("`")))
if not rows:
    problems.append("references/detection.md: no Language scope table")

for _, language, cues, examples in rows:
    for name in (cues, examples):
        if not os.path.isfile(os.path.join(refs, name)):
            problems.append(f"references/detection.md: {language} names {name}, which references/ does not hold")

if not os.path.isfile(os.path.join(refs, GENERIC)):
    problems.append(f"references/detection.md: the fallback names {GENERIC}, which references/ does not hold")

scope = []
if "### Language scope" in detection:
    for line in detection[detection.index("### Language scope") + 1:]:
        if line.startswith(("## ", "### ")):
            break
        scope.append(line)
if f"`{GENERIC}`" not in "\n".join(scope):
    problems.append(f"references/detection.md: the Language scope section does not name {GENERIC}")

named = {cues for _, _, cues, _ in rows}
for name in sorted(os.listdir(refs)):
    if re.fullmatch(r"detection-cues-.*\.md", name) and name != GENERIC and name not in named:
        problems.append(f"references/{name}: no row of the Language scope table names it")

expected = {".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript", ".java": "Java", ".scala": "Scala 2"}
mapped = {extension: language for extensions, language, _, _ in rows for extension in extensions}
for extension, language in expected.items():
    if mapped.get(extension) != language:
        problems.append(f"references/detection.md: {extension} is not mapped to {language}")

prompt = open(os.path.join(agent, "AGENT.md"), encoding="utf-8").read()
for name in sorted(set(re.findall(r"(?:<references>|\breferences)/([A-Za-z0-9._-]+\.md)", prompt))):
    if not os.path.isfile(os.path.join(refs, name)):
        problems.append(f"AGENT.md: names <references>/{name}, which references/ does not hold")

for _, _, cues, examples in rows:
    for name in (cues, examples):
        if f"<references>/{name}" not in prompt:
            problems.append(f"AGENT.md: does not name <references>/{name}")
if f"<references>/{GENERIC}" not in prompt:
    problems.append(f"AGENT.md: does not name <references>/{GENERIC}")

categories = [line[len("### "):] for line in detection if re.match(r"### A[1-4]: ", line)]
smells = {}
current = None
for line in detection:
    if line.startswith("#"):
        current = line[4:6] if re.match(r"### A[1-4]: ", line) else None
    elif current and line.startswith("|"):
        smells.setdefault(current, []).append([cell.strip() for cell in line.strip().strip("|").split("|")][0])
for category in smells:
    smells[category] = smells[category][2:]

for cues in sorted(named | {GENERIC}):
    path = os.path.join(refs, cues)
    if not os.path.isfile(path):
        continue
    lines = open(path, encoding="utf-8").read().split("\n")
    if [line[len("## "):] for line in lines if re.match(r"## A[1-4]: ", line)] != categories:
        problems.append(f"references/{cues}: headings differ from the A1 to A4 categories of detection.md")
    fed = set()
    current = None
    for line in lines:
        if line.startswith("#"):
            current = line[3:5] if re.match(r"## A[1-4]: ", line) else None
        elif current and line.startswith("|"):
            row = [cell.strip() for cell in line.strip().strip("|").split("|")][-1]
            if row in ("Feeds row", "---"):
                continue
            fed.add((current, row))
            if row not in smells.get(current, []):
                problems.append(f"references/{cues}: feeds {row}, which {current} of detection.md does not hold")
    for category, names in smells.items():
        for name in names:
            if (category, name) not in fed:
                problems.append(f"references/{cues}: no cue feeds {category} {name}")

print("\n".join(sorted(problems)) if problems else "ok")
PY
}

rp_agent="$ROOT/agents/coding/refactor-planner"

got="$(rp_refs_problems "$rp_agent" 2>&1)"
pr_report "refactor-planner references: the real tree has no problem" \
  "$([ "$got" = ok ] && echo 1 || echo 0)" \
  "output '$got'"

rp_copy="$(mktemp -d)"
rp_fresh() { rm -rf "$rp_copy/agent"; cp -R "$rp_agent" "$rp_copy/agent"; }

rp_fresh
sed 's/^### Language scope$/### Language scoped/' "$rp_agent/references/detection.md" > "$rp_copy/agent/references/detection.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a missing Language scope table is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: no Language scope table' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/^## A2: Weak encapsulation$/## A2: Weak encapsulations/' "$rp_agent/references/detection-cues-java.md" > "$rp_copy/agent/references/detection-cues-java.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a cues file whose headings differ from A1 to A4 is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-java.md: headings differ from the A1 to A4 categories of detection.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed '/| Data clump |$/d' "$rp_agent/references/detection-cues-generic.md" > "$rp_copy/agent/references/detection-cues-generic.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a smell row no cue feeds is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-generic.md: no cue feeds A3 Data clump' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
rm "$rp_copy/agent/references/detection-cues-java.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a table row naming a missing cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: Java names detection-cues-java.md, which references/ does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
: > "$rp_copy/agent/references/detection-cues-kotlin.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a cues file no table row names is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-kotlin.md: no row of the Language scope table names it' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/`\.scala`/`.sc`/' "$rp_agent/references/detection.md" > "$rp_copy/agent/references/detection.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: an extension dropped from its language row is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: .scala is not mapped to Scala 2' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
printf '\n`<references>/detection-cues-kotlin.md`\n' >> "$rp_copy/agent/AGENT.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: an AGENT.md reference to a missing file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'AGENT.md: names <references>/detection-cues-kotlin.md, which references/ does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's#`<references>/detection-examples-scala.md`#the examples#g; s#<references>/detection-examples-scala.md#the examples#g' "$rp_agent/AGENT.md" > "$rp_copy/agent/AGENT.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a table file AGENT.md no longer names is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'AGENT.md: does not name <references>/detection-examples-scala.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/| Primitive obsession |$/| Primitive obsessions |/' "$rp_agent/references/detection-cues-java.md" > "$rp_copy/agent/references/detection-cues-java.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a Feeds row detection.md does not hold is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-java.md: feeds Primitive obsessions, which A3 of detection.md does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
rm "$rp_copy/agent/references/detection-cues-generic.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a missing generic cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: the fallback names detection-cues-generic.md, which references/ does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/detection-cues-generic\.md/detection-cues-fallback.md/g' "$rp_agent/references/detection.md" > "$rp_copy/agent/references/detection.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a Language scope section that drops the generic cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: the Language scope section does not name detection-cues-generic.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's#`<references>/detection-cues-generic.md`#the generic cues#g; s#<references>/detection-cues-generic.md#the generic cues#g' "$rp_agent/AGENT.md" > "$rp_copy/agent/AGENT.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: an AGENT.md that no longer names the generic cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'AGENT.md: does not name <references>/detection-cues-generic.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/| Data clump |$/| Data clumps |/' "$rp_agent/references/detection-cues-generic.md" > "$rp_copy/agent/references/detection-cues-generic.md"
got="$(rp_refs_problems "$rp_copy/agent" 2>&1)"
pr_report "refactor-planner references: a generic Feeds row detection.md does not hold is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-generic.md: feeds Data clumps, which A3 of detection.md does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rm -rf "$rp_copy"

# refactor-planner contract: both placed files forbid prose under the Scope heading of the output template.
# rp_scope_prose_missing <file>: prints the repository-relative path when the file lacks the prohibition.
rp_scope_prose_rule='no prose paragraph and no extra line'
rp_scope_prose_missing() { grep -qF -- "$rp_scope_prose_rule" "$1" || printf '%s\n' "${1#"$ROOT"/}"; }

got="$(rp_scope_prose_missing "$rp_agent/AGENT.md"; rp_scope_prose_missing "$rp_agent/references/detection.md")"
pr_report "refactor-planner contract: both files forbid prose under Scope" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "lacks '$rp_scope_prose_rule': $(printf '%s\n' "$got" | paste -sd ' ' -)"

# code-planner contract: the references AGENT.md links exist, every reference is reachable, and the
# step line of the plan names the same slots the executor reads.
# cp_problems <agent-dir> <executor-dir>: prints ok, or one sorted line per violation.
cp_problems() {
  python3 - "$@" <<'PY'
import os, re, sys

agent, executor = sys.argv[1], sys.argv[2]
prompt = open(os.path.join(agent, "AGENT.md"), encoding="utf-8").read()
executor_prompt = open(os.path.join(executor, "AGENT.md"), encoding="utf-8").read()
refs = os.path.join(agent, "references")
problems = []

linked = sorted(set(re.findall(r"\]\(references/([A-Za-z0-9._-]+\.md)\)", prompt)))
for name in linked:
    if not os.path.isfile(os.path.join(refs, name)):
        problems.append(f"AGENT.md: links references/{name}, which references/ does not hold")

for name in sorted(os.listdir(refs)):
    if name.endswith(".md") and name not in linked:
        problems.append(f"references/{name}: no link from AGENT.md reaches it")


def slots(text):
    match = re.search(r"N\. <action>(.*?)→ verify: <check>", text)
    if not match:
        return None
    return [part.split(":")[0].strip() for part in match.group(1).split("—") if ":" in part]


planned, read = slots(prompt), slots(executor_prompt)
if planned is None:
    problems.append("AGENT.md: no step line in the form the executor reads")
elif read is None:
    problems.append("executor AGENT.md: no step line in the form the plan emits")
elif planned != read:
    problems.append(f"step line: AGENT.md names {planned}, the executor names {read}")

print("\n".join(sorted(problems)) if problems else "ok")
PY
}

cp_agent="$ROOT/agents/coding/code-planner"
cp_executor="$ROOT/agents/coding/code-implementer"

got="$(cp_problems "$cp_agent" "$cp_executor" 2>&1)"
pr_report "code-planner contract: the real tree has no problem" \
  "$([ "$got" = ok ] && echo 1 || echo 0)" \
  "output '$got'"

cp_copy="$(mktemp -d)"
cp_fresh() { rm -rf "$cp_copy/agent" "$cp_copy/executor"; cp -R "$cp_agent" "$cp_copy/agent"; cp -R "$cp_executor" "$cp_copy/executor"; }

cp_fresh
rm "$cp_copy/agent/references/test-planning.md"
got="$(cp_problems "$cp_copy/agent" "$cp_copy/executor" 2>&1)"
pr_report "code-planner contract: a link to a missing reference is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'AGENT.md: links references/test-planning.md, which references/ does not hold' && echo 1 || echo 0)" \
  "output '$got'"

cp_fresh
printf '# Notes\n' > "$cp_copy/agent/references/notes.md"
got="$(cp_problems "$cp_copy/agent" "$cp_copy/executor" 2>&1)"
pr_report "code-planner contract: a reference no link reaches is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/notes.md: no link from AGENT.md reaches it' && echo 1 || echo 0)" \
  "output '$got'"

cp_fresh
sed 's/ — tests: <T1,T2>//' "$cp_executor/AGENT.md" > "$cp_copy/executor/AGENT.md"
got="$(cp_problems "$cp_copy/agent" "$cp_copy/executor" 2>&1)"
pr_report "code-planner contract: a slot the executor stops reading is reported" \
  "$(printf '%s\n' "$got" | grep -q 'step line: AGENT.md names' && echo 1 || echo 0)" \
  "output '$got'"

rm -rf "$cp_copy"

# pablo-code-review contract: the three reporting agents read the tree the dispatch names and
# validate their own report before they deliver it.
pc_prompts=("$ROOT/agents/coding/code-reviewer/AGENT.md" "$ROOT/agents/coding/code-qa/AGENT.md" "$ROOT/agents/coding/tests-reviewer/AGENT.md")
# pc_problems <check>: one line per prompt that breaks that check, nothing when all three hold it.
pc_problems() {
  python3 - "$1" "$ROOT" <<'PY'
import re, sys

check, root = sys.argv[1], sys.argv[2]
prompts = [(agent, f"{root}/agents/coding/{agent}/AGENT.md")
           for agent in ("code-reviewer", "code-qa", "tests-reviewer")]
output_heading = {"code-reviewer": "## Output format", "code-qa": "## Output format",
                  "tests-reviewer": "## Output format"}


def headings(text):
    """The level-2 headings of the prose and the offset of each; a heading inside a fence is not one."""
    found, fence, offset = [], False, 0
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
        elif not fence and line.startswith("## "):
            found.append((offset, line))
        offset += len(line) + 1
    return found


def section(text, heading):
    """One level-2 section of a prompt, from its heading to the next one."""
    found = headings(text)
    for index, (offset, line) in enumerate(found):
        if line == heading:
            return text[offset:found[index + 1][0] if index + 1 < len(found) else len(text)]
    return None


for agent, path in prompts:
    text = open(path, encoding="utf-8").read()
    names = [line for _, line in headings(text)]
    body = section(text, "## Report validation")
    if check == "validation-section":
        if body is None:
            print(f"{agent}: no ## Report validation section")
        elif "parse --agent" not in body or "byte for byte" not in body:
            print(f"{agent}: the section names neither the validation command nor the byte-for-byte delivery")
    elif check == "validation-order":
        if body is None:
            print(f"{agent}: no ## Report validation section")
        elif names.index("## Report validation") + 1 >= len(names) or names[names.index("## Report validation") + 1] != output_heading[agent]:
            print(f"{agent}: ## Report validation does not sit directly before {output_heading[agent]}")
    elif check == "unnamed-repository":
        if not re.search(r"`repo:`", text):
            print(f"{agent}: the prompt does not name the `repo:` line")
        # The rule is one sentence a prompt wraps where its margin falls: the line breaks are
        # flattened and its words are kept.
        if not re.search(r"\[NEVER\][^\n]*\bcd\b[^\n]*a repository the dispatch does not name", " ".join(text.split())):
            print(f"{agent}: no [NEVER] rule against changing directory into a repository the dispatch does not name")
        if not re.search(r"`reviewed head <sha7>, tree <sha7>`", text):
            print(f"{agent}: the prompt does not name the `reviewed head <sha7>, tree <sha7>` line")
PY
}
# pc_unportable <files>: one line per machine path or file host the prompts carry; check_portability.sh
# already forbids the rest, so the temporary directory and the file scheme are what this case adds.
pc_unportable() { grep -HEn -e '/tmp/' -e 'file://' "$@" | sed "s#$ROOT/##"; }

got="$(pc_problems validation-section)"
pr_report "pablo-code-review contract: the three prompts validate their report before delivering it" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_problems validation-order)"
pr_report "pablo-code-review contract: the validation section sits directly before the output section" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_problems unnamed-repository)"
pr_report "pablo-code-review contract: the three prompts read only the tree the repo: line names" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_unportable "${pc_prompts[@]}")"
pr_report "pablo-code-review contract: no prompt carries an absolute path or a file host" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

# pablo-code-review contract: SKILL.md and the two READMEs describe the flow the scripts run, a
# temporary clone at the PR head and a range read from --repo or from the working directory.
pc_skill="$ROOT/skills/coding/pablo-code-review/SKILL.md"
pc_docs=("$pc_skill" "$ROOT/skills/coding/pablo-code-review/README.md" "$ROOT/agents/coding/refactor-planner/README.md")
# pc_doc_problems <check>: one line per document that breaks that check, nothing when they hold it.
pc_doc_problems() {
  python3 - "$1" "$ROOT" <<'PY'
import sys

check, root = sys.argv[1], sys.argv[2]
skill = open(f"{root}/skills/coding/pablo-code-review/SKILL.md", encoding="utf-8").read()
annex = "carries the `collect` stderr lines that name the report of that agent, verbatim"

if check == "dispatch-content":
    if "one diff file and nothing else" in skill:
        print("SKILL.md: still says a dispatch names one diff file and nothing else")
    for needle in ("`repo:`", "`validate:`", "`reviewed head <sha7>, tree <sha7>`"):
        if needle not in skill:
            print(f"SKILL.md: does not name {needle}")
elif check == "parser-message":
    if "never add the parser's message to a dispatch" in skill:
        print("SKILL.md: still forbids adding the parser's message to a dispatch")
    if annex not in skill:
        print(f"SKILL.md: does not carry the annex rule '{annex}'")
elif check == "range-repository":
    if "`--repo`" not in skill:
        print("SKILL.md: does not name `--repo`")
    elif not any(
        "range" in line and "repository" in line and "exits 2" in line and "`--repo`" in line
        for line in skill.splitlines()
    ):
        print("SKILL.md: no line names a range with no repository as an exit 2 asking for `--repo`")
elif check == "saved-report":
    if "Save each agent's final message verbatim" in skill:
        print("SKILL.md: step 3 still saves each agent's final message verbatim")
    if "overwrite its report with the new final message" in skill:
        print("SKILL.md: a re-dispatch still overwrites the report with the new final message")
    for needle in (
        "Save each agent's validated draft as",
        "the file the agent wrote at the path its dispatch names in `validate:`",
        "say so in one line to the user and keep the validated draft",
        "A dispatch with no `validate:` line has no draft",
        "its final message is saved byte for byte",
    ):
        if needle not in skill:
            print(f"SKILL.md: does not name '{needle}'")
    terms = skill.split("\n## Terms\n", 1)[-1].split("\n## ", 1)[0]
    for needle in ("scratch directory of the round", "`validate:`"):
        if needle not in terms:
            print(f"SKILL.md: Terms does not name {needle}")
elif check == "three-agents":
    for agent in ("code-reviewer", "code-qa", "tests-reviewer"):
        if agent not in skill:
            print(f"SKILL.md: does not name {agent}")
        if f"`{agent}` from `<work>/dispatch/{agent}.txt`" not in skill:
            print(f"SKILL.md: step 2 does not name the dispatch file of {agent}")
        if f"`<work>/{agent}.md`" not in skill:
            print(f"SKILL.md: step 3 does not save the draft of {agent}")
    if "In one turn, three dispatches" not in skill:
        print("SKILL.md: step 2 does not dispatch the three agents in one turn")
    if "Issue all three in one turn" not in skill:
        print("SKILL.md: the Dispatch section does not issue all three in one turn")
    if "refactor-planner" in skill:
        print("SKILL.md: still names refactor-planner, which the round no longer dispatches")
    if "--references" in skill:
        print("SKILL.md: still names --references, which the round no longer carries")
    for count in ("four agents", "four dispatches"):
        if count in skill:
            print(f"SKILL.md: still says {count}")
elif check == "root-readme":
    readme = open(f"{root}/README.md", encoding="utf-8").read()
    marker = "- The review of a change:"
    if marker not in readme:
        print("README.md: no 'The review of a change' passage")
    else:
        passage = readme.split(marker, 1)[1].split("\n## ", 1)[0]
        for agent in ("code-reviewer", "code-qa", "tests-reviewer"):
            if agent not in passage:
                print(f"README.md: the review passage does not name {agent}")
        for needle in ("refactor-planner", "mode: detect"):
            if needle in passage:
                print(f"README.md: the review passage places '{needle}' in the round")
PY
}
# pc_docs_unportable <files>: one line per machine path or file host the documents carry.
pc_docs_unportable() { grep -HnE -e '/(tmp|home)/' -e 'file://' "$@" | sed "s#$ROOT/##"; }

got="$(pc_doc_problems dispatch-content)"
pr_report "pablo-code-review contract: SKILL.md names the fields the dispatch file carries" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_doc_problems parser-message)"
pr_report "pablo-code-review contract: SKILL.md lifts only the parser-message clause of a re-dispatch" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_doc_problems range-repository)"
pr_report "pablo-code-review contract: SKILL.md names --repo and the exit 2 of a range with no repository" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_doc_problems saved-report)"
pr_report "pablo-code-review contract: SKILL.md saves the validated draft and the final message only without a validate: line" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_doc_problems three-agents)"
pr_report "pablo-code-review contract: SKILL.md names the three agents and the three dispatches" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_doc_problems root-readme)"
pr_report "pablo-code-review contract: the root README names the three reviewers and keeps refactor-planner out of the round" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_docs_unportable "${pc_docs[@]}")"
pr_report "pablo-code-review contract: no document carries an absolute path or a file host" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

# pablo-code-review contract: the coding README draws two independent pipelines, a change and a
# refactor, each flowchart numbered in the order the flow visits it, and the three review passes sit
# between the two junctions of the change pipeline.
pc_loops=("$ROOT/agents/coding/README.md" "$ROOT/skills/coding/pablo-code-review/README.md" "$ROOT/agents/README.md")
# pc_loop_problems: one line per claim a flow README breaks, nothing when they all hold it.
pc_loop_problems() {
  python3 - "$ROOT" <<'PY'
import re, sys

root = sys.argv[1]
coding = open(f"{root}/agents/coding/README.md", encoding="utf-8").read()
review = open(f"{root}/skills/coding/pablo-code-review/README.md", encoding="utf-8").read()
agents = open(f"{root}/agents/README.md", encoding="utf-8").read()

for needle in ("three read-only passes", "the junction the three reviewers share", "all three passes"):
    if needle not in coding:
        print(f"agents/coding/README.md: does not name '{needle}'")
if "The six agents here form two independent pipelines" not in coding:
    print("agents/coding/README.md: does not draw two independent pipelines from the six agents")
if "one loop" in coding:
    print("agents/coding/README.md: still draws one loop")
if "two read-only passes" in coding:
    print("agents/coding/README.md: still names two read-only passes")
flows = re.findall(r"^```mermaid\n(.*?)^```", coding, re.M | re.S)
if len(flows) != 2:
    print(f"agents/coding/README.md: holds {len(flows)} mermaid flowcharts, not the two pipelines")
else:
    change, refactor = flows
    for name, block in (("change", change), ("refactor", refactor)):
        numbers = [int(number) for number in re.findall(r'"(\d+)\. ', block)]
        if not numbers:
            print(f"agents/coding/README.md: no numbered box in the {name} flowchart")
        elif numbers != list(range(1, len(numbers) + 1)):
            print(f"agents/coding/README.md: the {name} flowchart is not numbered in flow order without a gap: {numbers}")
    labels = dict(re.findall(r'(P\d+)\[\["\d+\. ([a-z-]+)', change))
    leaving = set(re.findall(r'^    J0 --> (P\d+)', change, re.M))
    joining = set(re.findall(r'^    (P\d+) --> J1(?:\(\(" "\)\))?$', change, re.M))
    for reviewer in ("code-reviewer", "code-qa", "tests-reviewer"):
        box = next((node for node, label in labels.items() if label == reviewer), None)
        if box is None:
            print(f"agents/coding/README.md: no {reviewer} box in the change pipeline")
        elif box not in leaving:
            print(f"agents/coding/README.md: the {reviewer} box is not fed from the junction the reviewers leave")
        elif box not in joining:
            print(f"agents/coding/README.md: the {reviewer} box does not join the junction the reviewers meet at")
    for word in ("detect", "refactor-planner", "candidate"):
        if word in change:
            print(f"agents/coding/README.md: the change pipeline carries '{word}', which is not one of its boxes")
    for needle in ("end: commit, or the next objective", "mode: tdd"):
        if needle not in change:
            print(f"agents/coding/README.md: the change pipeline does not name '{needle}'")
    for needle in ("start from a scope to restructure", "refactor-planner, mode: detect", "mode: plan",
                   "candidate block", "nothing to plan", "end: commit"):
        if needle not in refactor:
            print(f"agents/coding/README.md: the refactor pipeline does not name '{needle}'")
if "three read-only review passes" not in agents:
    print("agents/README.md: does not name the three read-only review passes")
if "the refactor that follows the change" in agents:
    print("agents/README.md: still names the refactor that follows the change")
if "two read-only review passes" in agents:
    print("agents/README.md: still names two read-only review passes")
if "tests-reviewer" not in review:
    print("skills/coding/pablo-code-review/README.md: does not name tests-reviewer")
if "three agents" not in review:
    print("skills/coding/pablo-code-review/README.md: does not name the three agents")
if "three dispatches" not in review:
    print("skills/coding/pablo-code-review/README.md: does not name the three dispatches")
for count in ("four agents", "four dispatches"):
    if count in review:
        print(f"skills/coding/pablo-code-review/README.md: still says {count}")
PY
}

for doc in "${pc_loops[@]}"; do
  [ -f "$doc" ] || fail "pablo-code-review contract: the READMEs draw two independent pipelines" "missing document: ${doc#$ROOT/}"
done
got="$(pc_loop_problems)"
pr_report "pablo-code-review contract: the READMEs draw two pipelines, each flowchart numbered without a gap" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

expect "installer scenarios: install.sh" 0 tests/test_install.sh sh

if command -v pwsh >/dev/null 2>&1; then
  expect "installer scenarios: install.ps1" 0 tests/test_install.sh pwsh
elif [ -n "${CI:-}" ]; then
  fail "installer scenarios: install.ps1" "installer scenarios: install.ps1 (pwsh not found, required in CI)"
elif want "installer scenarios: install.ps1"; then
  echo "skip installer scenarios: install.ps1 (pwsh not found)"
fi

# pablo-atelier S1 kernel-contract: the closed kernel the whole run rests on.
# Every function of the module is pure, so each case hands it literals and reads
# a closed result: a value it accepted or a rejection code of the vocabulary.
atelier_scripts="skills/coding/pablo-atelier/scripts"
atelier_fix="$FIX/pablo-atelier"

expect "atelier kernel T1: the rejection vocabulary is closed and literal" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


# The two families as they are specified apart from the module: the 30 domain
# codes, the three additions among them, and the 4 protocol codes.
domain = (
    "ATTEMPT_BUDGET_EXHAUSTED",
    "ATTEMPT_IN_FLIGHT",
    "BASELINE_FAILED",
    "CHECK_DISAGREEMENT",
    "CHECK_FAILED",
    "CHECK_TIMEOUT",
    "CONFIRMATION_DENIED",
    "DECISION_INVALID",
    "DECISION_PENDING",
    "DERIVATION_PENDING",
    "DIFF_INVALID",
    "DIFF_OUTSIDE_PATHS",
    "EMPTY_DIFF",
    "ESCALATION_EXHAUSTED",
    "EVIDENCE_TOO_LARGE",
    "GOAL_INVALID",
    "HUMAN_APPROVAL_REQUIRED",
    "INVALID_TRANSITION",
    "MODEL_OUTPUT_INVALID",
    "MODEL_UNAVAILABLE",
    "OBJECTIVE_RECHECK_FAILED",
    "RESTART_LIMIT_REACHED",
    "REVIEW_BLOCKED",
    "RUN_COMPLETED",
    "SCHEMA_UNSUPPORTED",
    "TICKET_INVALID",
    "TICKET_OUTSIDE_GOAL",
    "TOOL_ENV_MISSING",
    "TOOL_REFUSED",
    "WORKSPACE_MISMATCH",
)
protocol = (
    "RUN_BUSY",
    "REQUEST_ID_CONFLICT",
    "REVISION_CONFLICT",
    "STORE_INCONSISTENT",
)
check(
    tuple(kernel.DOMAIN_REJECTION_CODES) == domain,
    "T1: the domain vocabulary is " + repr(tuple(kernel.DOMAIN_REJECTION_CODES)),
)
check(
    tuple(kernel.PROTOCOL_ERROR_CODES) == protocol,
    "T1: the protocol vocabulary is " + repr(tuple(kernel.PROTOCOL_ERROR_CODES)),
)
print("both vocabularies match the literal lists")
'

expect "atelier kernel T2: a repository path stays inside the repository" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


# Each of the six ways a path leaves the repository, and the nested path that stays in it.
rejected = (
    "/etc/passwd",
    "C:/temp/file.py",
    "src\\nested\\file.py",
    "src/../file.py",
    "src/.git/config",
    "",
)
for path in rejected:
    check(
        kernel.is_safe_repository_path(path) is False,
        "T2: accepted the path " + repr(path),
    )
check(
    kernel.is_safe_repository_path("src/nested/file.py") is True,
    "T2: refused src/nested/file.py",
)
print("six escapes are refused and a nested path is accepted")
'

expect "atelier kernel T3: the check names argv, the root and a positive integer timeout" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import os
import sys

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def document(name):
    with open(os.path.join(sys.argv[1], name), encoding="utf-8") as handle:
        return handle.read()


rejected = (
    "check-argv-empty.json",
    "check-cwd.json",
    "check-timeout-zero.json",
    "check-timeout-negative.json",
    "check-timeout-fraction.json",
    "check-timeout-boolean.json",
)
for name in rejected:
    result = kernel.parse_ticket_check(document(name))
    check(
        isinstance(result, kernel.Failure) and result.code == "TICKET_INVALID",
        "T3: " + name + " gave " + repr(result),
    )
accepted = kernel.parse_ticket_check(document("check-valid.json"))
check(
    isinstance(accepted, kernel.Pass),
    "T3: the valid check gave " + repr(accepted),
)
check(accepted.value.argv == ("python3", "-V"), "T3: argv is " + repr(accepted.value.argv))
check(accepted.value.cwd == ".", "T3: cwd is " + repr(accepted.value.cwd))
check(accepted.value.timeoutMs == 1000, "T3: timeoutMs is " + repr(accepted.value.timeoutMs))
print("six invalid checks are refused and a positive integer timeout is accepted")
' "$atelier_fix"

expect "atelier kernel T4: the run request refuses an unsupported or unknown shape" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import os
import sys

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def document(name):
    with open(os.path.join(sys.argv[1], name), encoding="utf-8") as handle:
        return handle.read()


plan = document("plan.txt").encode("utf-8")
identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
refused = (
    ("request-unknown-key.json", "TICKET_INVALID"),
    ("request-schema-2.json", "SCHEMA_UNSUPPORTED"),
    ("request-duplicate-paths.json", "TICKET_INVALID"),
    ("request-empty-paths.json", "TICKET_INVALID"),
    ("request-hash-mismatch.json", "GOAL_INVALID"),
)
for name, code in refused:
    result = kernel.parse_run_request(document(name), plan, identity)
    check(
        isinstance(result, kernel.Failure) and result.code == code,
        "T4: " + name + " gave " + repr(result),
    )
accepted = kernel.parse_run_request(document("request-valid.json"), plan, identity)
check(isinstance(accepted, kernel.Pass), "T4: the valid request gave " + repr(accepted))
check(accepted.value.runId == "run-fixture", "T4: runId is " + repr(accepted.value.runId))
check(
    accepted.value.step.ticket.allowedPaths == ("skills/coding/pablo-atelier/scripts",),
    "T4: allowedPaths is " + repr(accepted.value.step.ticket.allowedPaths),
)
print("five unsupported shapes are refused and the valid request is read")
' "$atelier_fix"

expect "atelier kernel T5: a step stays inside the approved area and uses its check" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def check_of(argv, timeout):
    return kernel.TicketCheck(argv=argv, cwd=".", timeoutMs=timeout)


area = ("skills/coding/pablo-atelier",)
approved = check_of(("python3", "-V"), 1000)
inside = kernel.contain_step(
    area,
    ("skills/coding/pablo-atelier/scripts/atelier_kernel.py",),
    approved,
    approved,
)
check(inside.ok is True, "T5: a contained step is " + repr(inside))
check(inside.code is None, "T5: a contained step carries " + repr(inside.code))
at_area = kernel.contain_step(area, ("skills/coding/pablo-atelier",), approved, approved)
check(at_area.ok is True, "T5: the area path itself is " + repr(at_area))
outside = kernel.contain_step(
    area,
    (
        "skills/coding/pablo-atelier/scripts/atelier_kernel.py",
        "skills/coding/pablo-atelier-evil/step.py",
    ),
    approved,
    approved,
)
check(outside.ok is False, "T5: a path outside the area is " + repr(outside))
check(outside.code == "TICKET_OUTSIDE_GOAL", "T5: the path rejection is " + repr(outside.code))
check(
    outside.paths == ("skills/coding/pablo-atelier-evil/step.py",),
    "T5: the rejected paths are " + repr(outside.paths),
)
for argv, timeout in ((("python3", "-W"), 1000), (("python3", "-V"), 2000)):
    changed = kernel.contain_step(
        area,
        ("skills/coding/pablo-atelier/scripts/atelier_kernel.py",),
        check_of(argv, timeout),
        approved,
    )
    check(
        changed.ok is False and changed.code == "TICKET_OUTSIDE_GOAL",
        "T5: a changed check gave " + repr(changed),
    )
print("the contained step passes and four changes are refused")
'

# The hash and the size of the literal are measured by sha256sum and wc, apart from
# the module, and the ceiling is the diff limit the plan states in bytes.
atelier_text='kernel: ñandú'
atelier_sha256="$(printf '%s' "$atelier_text" | sha256sum | cut -d' ' -f1)"
atelier_bytes="$(printf '%s' "$atelier_text" | wc -c | tr -d ' ')"
expect "atelier kernel T6: the hashes and the limits count UTF-8 bytes" 0 \
  env PYTHONPATH="$atelier_scripts" ATELIER_TEXT="$atelier_text" ATELIER_SHA256="$atelier_sha256" ATELIER_BYTES="$atelier_bytes" python3 -c '
import os

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


text = os.environ["ATELIER_TEXT"]
check(
    kernel.sha256_hex(text) == os.environ["ATELIER_SHA256"],
    "T6: the sha256 of the UTF-8 bytes is " + kernel.sha256_hex(text),
)
check(
    kernel.byte_size(text) == int(os.environ["ATELIER_BYTES"]),
    "T6: the size is " + repr(kernel.byte_size(text)),
)
check(
    kernel.byte_size(text) != len(text),
    "T6: the size counted characters, not bytes: " + repr(kernel.byte_size(text)),
)
limits = {
    "TICKET_MAX_BYTES": 65536,
    "GOAL_MAX_BYTES": 131072,
    "DIFF_MAX_BYTES": 262144,
    "CHECK_STREAM_MAX_BYTES": 1048576,
    "JUDGE_OUTPUT_MAX_BYTES": 65536,
}
for name, value in limits.items():
    check(
        getattr(kernel, name) == value,
        "T6: " + name + " is " + repr(getattr(kernel, name)) + ", want " + repr(value),
    )
accepted = kernel.enforce_evidence_ceiling("a" * 262144, 262144)
check(
    isinstance(accepted, kernel.Pass) and accepted.value == 262144,
    "T6: the diff exactly at the limit gave " + repr(accepted),
)
refused = kernel.enforce_evidence_ceiling("a" * 262145, 262144)
check(
    isinstance(refused, kernel.Failure) and refused.code == "EVIDENCE_TOO_LARGE",
    "T6: the diff one byte over the limit gave " + repr(refused),
)
print("the metrics count bytes and the ceiling accepts the limit and refuses one more")
'

expect "atelier kernel T128: a run request names the findings a repair resolves" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import json
import os
import sys

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def document(name):
    with open(os.path.join(sys.argv[1], name), encoding="utf-8") as handle:
        return handle.read()


def request(resolved):
    manifest = json.loads(document("request-valid.json"))
    manifest["resolvedFindings"] = resolved
    return json.dumps(manifest)


plan = document("plan.txt").encode("utf-8")
identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
accepted = kernel.parse_run_request(request([{"round": 1, "id": "H1"}]), plan, identity)
check(isinstance(accepted, kernel.Pass), "T128: the declared findings gave " + repr(accepted))
check(
    accepted.value.resolvedFindings == (kernel.FindingIdentity(1, "H1"),),
    "T128: the declared findings are " + repr(accepted.value.resolvedFindings),
)
absent = kernel.parse_run_request(document("request-valid.json"), plan, identity)
check(isinstance(absent, kernel.Pass), "T128: the absent declaration gave " + repr(absent))
check(
    absent.value.resolvedFindings == (),
    "T128: the absent declaration is " + repr(absent.value.resolvedFindings),
)
refused = (
    ("a repeated identity", [{"round": 1, "id": "H1"}, {"round": 1, "id": "H1"}]),
    ("a round of zero", [{"round": 0, "id": "H1"}]),
    ("a round that is no integer", [{"round": "1", "id": "H1"}]),
    ("an empty id", [{"round": 1, "id": ""}]),
    ("an unknown row key", [{"round": 1, "id": "H1", "severity": "HIGH"}]),
    ("a declaration that is no array", {"round": 1, "id": "H1"}),
    ("a row that is no object", ["H1"]),
    ("a boolean round", [{"round": True, "id": "H1"}]),
    ("an id that is no string", [{"round": 1, "id": 1}]),
    ("a round without an id", [{"round": 1}]),
    ("an id without a round", [{"id": "H1"}]),
)
for name, rows in refused:
    result = kernel.parse_run_request(request(rows), plan, identity)
    check(
        isinstance(result, kernel.Failure) and result.code == "TICKET_INVALID",
        "T128: " + name + " gave " + repr(result),
    )
print("the run request carries the findings a repair resolves and refuses eleven malformed declarations")
' "$atelier_fix"

expect "atelier kernel T133: the finding identity is spelled r<round>:<id> by one helper" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import json
import os
import sys

import atelier_machine as machine
import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def document(name):
    with open(os.path.join(sys.argv[1], name), encoding="utf-8") as handle:
        return handle.read()


helper = getattr(kernel, "finding_identity", None)
check(callable(helper), "T133: the kernel exposes no finding_identity helper: " + repr(helper))
check(helper(1, "H1") == "r1:H1", "T133: the identity of round 1 H1 is " + repr(helper(1, "H1")))
check(helper(12, "M9") == "r12:M9", "T133: the identity of round 12 M9 is " + repr(helper(12, "M9")))
sealed_rows = ({"round": 2, "id": "M9"},)
check(
    machine.finding_identities(sealed_rows) == ("r2:M9",),
    "T133: the sealed identities are " + repr(machine.finding_identities(sealed_rows)),
)
declared = (kernel.FindingIdentity(1, "H1"),)
check(
    machine.declared_identities(declared) == ("r1:H1",),
    "T133: the declared identities are " + repr(machine.declared_identities(declared)),
)
plan = document("plan.txt").encode("utf-8")
identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
manifest = json.loads(document("request-valid.json"))
manifest["resolvedFindings"] = [{"round": 1, "id": "H1"}, {"round": 1, "id": "H1"}]
repeated = kernel.parse_run_request(json.dumps(manifest), plan, identity)
check(
    isinstance(repeated, kernel.Failure)
    and repeated.code == "TICKET_INVALID"
    and repeated.detail == "resolvedFindings repeats the finding r1:H1",
    "T133: the repeated declaration gave " + repr(repeated),
)
print("the kernel spells one finding identity r<round>:<id> through one helper")
' "$atelier_fix"

# pablo-atelier S2 objective-guards: the objective guards of one implementation
# slice. Git and the ticket check arrive as injected runners, so a case hands a
# fixture or a temporary repository and reads a closed result: the evidence it
# accepted, or the rejection codes that stopped the run.
expect "atelier guards T7: a failed baseline or an unclassifiable outcome fails closed" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


class UnusedGit:
    root = "."

    def run(self, args):
        raise SystemExit("T7: git ran before the baseline gate: " + " ".join(args))


# A baseline that did not pass, by exit code, by timeout or by a check that never
# started, stops the run before git is asked anything.
recorded = kernel.WorkspaceRecord(branch="main", head="0" * 40)
for outcome in (kernel.Exit(1), kernel.Timeout(), kernel.SpawnError("no such executable")):
    baseline = kernel.BaselineEvidence(argv=("python3", "-m", "check"), outcome=outcome)
    result = kernel.evaluate_workspace(
        kernel.WorkspaceInput(recorded=recorded, baseRef="0" * 40, baseline=baseline),
        UnusedGit(),
    )
    check(result.ok is False, "T7: a failed baseline gave " + repr(result))
    check(
        tuple(error.code for error in result.error) == ("BASELINE_FAILED",),
        "T7: a failed baseline gave " + repr([error.code for error in result.error]),
    )

# A zero exit is the one baseline that continues, and a receipt that classifies
# without an error is the one check that passes.
receipt = kernel.CheckReceipt(
    argv=("python3", "-m", "check"), cwd=".", outcome=kernel.Exit(0), stdout="", stderr=""
)
classified = kernel.classify_check(receipt)
check(classified.error is None, "T7: a zero exit gave " + repr(classified.error))
check(
    classified.entry.status == "passed",
    "T7: a zero exit is " + repr(classified.entry.status),
)

# An outcome kind this build cannot classify never passes a check.
for unknown in ("exit0", 3, {"kind": "exit", "code": 0}, None):
    receipt = kernel.CheckReceipt(
        argv=("python3", "-m", "check"), cwd=".", outcome=unknown, stdout="", stderr=""
    )
    classified = kernel.classify_check(receipt)
    check(
        classified.entry.status == "failed",
        "T7: the unknown outcome " + repr(unknown) + " is " + repr(classified.entry.status),
    )
    check(
        classified.error is not None and classified.error.code == "CHECK_FAILED",
        "T7: the unknown outcome " + repr(unknown) + " gave " + repr(classified.error),
    )
print("three failed baselines are refused and four unknown outcomes fail closed")
'

expect "atelier guards T8: the workspace identity is the sealed branch and HEAD" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import os
import shutil
import subprocess
import tempfile

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def run(root, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=root, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


root = tempfile.mkdtemp(prefix="atelier-guards-t8-")
try:
    run(root, "init", "-q")
    with open(os.path.join(root, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("first line\n")
    run(root, "add", "notes.txt")
    run(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    branch = run(root, "rev-parse", "--abbrev-ref", "HEAD")
    head = run(root, "rev-parse", "HEAD")
    with open(os.path.join(root, "notes.txt"), "a", encoding="utf-8") as handle:
        handle.write("second line\n")
    git = kernel.SubprocessGitRunner(root)
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))

    # A branch or a HEAD that moved away from the sealed identity stops the run.
    for recorded in (
        kernel.WorkspaceRecord(branch="another-branch", head=head),
        kernel.WorkspaceRecord(branch=branch, head="1" * 40),
        kernel.WorkspaceRecord(branch="another-branch", head="1" * 40),
    ):
        result = kernel.evaluate_workspace(
            kernel.WorkspaceInput(recorded=recorded, baseRef=head, baseline=baseline), git
        )
        check(result.ok is False, "T8: " + repr(recorded) + " gave " + repr(result))
        codes = tuple(error.code for error in result.error)
        moved = int(recorded.branch != branch) + int(recorded.head != head)
        check(
            codes == ("WORKSPACE_MISMATCH",) * moved,
            "T8: " + repr(recorded) + " gave " + repr(codes),
        )

    # The sealed identity continues: the same branch at the same HEAD is the
    # workspace the ticket was approved on, and no rejection names it.
    accepted = kernel.evaluate_workspace(
        kernel.WorkspaceInput(
            recorded=kernel.WorkspaceRecord(branch=branch, head=head),
            baseRef=head,
            baseline=baseline,
        ),
        git,
    )
    check(accepted.ok is True, "T8: the sealed identity gave " + repr(accepted))
    check(
        all(error.code != "WORKSPACE_MISMATCH" for error in accepted.error),
        "T8: the sealed identity was refused as a mismatch: " + repr(accepted.error),
    )
    print("three moved identities are refused and the sealed one continues")
finally:
    shutil.rmtree(root, ignore_errors=True)
'

expect "atelier guards T9: an empty attempt is no implementation evidence" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import os
import shutil
import subprocess
import tempfile

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def run(root, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=root, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


root = tempfile.mkdtemp(prefix="atelier-guards-t9-")
try:
    run(root, "init", "-q")
    with open(os.path.join(root, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("first line\n")
    run(root, "add", "notes.txt")
    run(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=run(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=run(root, "rev-parse", "HEAD"),
    )
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))
    git = kernel.SubprocessGitRunner(root)

    def evaluate():
        return kernel.evaluate_workspace(
            kernel.WorkspaceInput(recorded=sealed, baseRef=sealed.head, baseline=baseline),
            git,
        )

    # A tree with neither a changed nor an untracked file against its base is no
    # evidence that anything was implemented.
    empty = evaluate()
    check(empty.ok is False, "T9: the empty attempt gave " + repr(empty))
    check(
        tuple(error.code for error in empty.error) == ("EMPTY_DIFF",),
        "T9: the empty attempt gave " + repr([error.code for error in empty.error]),
    )

    # One new file git does not track is already an attempt.
    with open(os.path.join(root, "draft.txt"), "w", encoding="utf-8") as handle:
        handle.write("draft line\n")
    attempted = evaluate()
    check(attempted.ok is True, "T9: the new file gave " + repr(attempted))
    check(
        attempted.value.untrackedFiles == ("draft.txt",),
        "T9: the new files are " + repr(attempted.value.untrackedFiles),
    )
    print("the empty attempt is refused and one untracked file is evidence")
finally:
    shutil.rmtree(root, ignore_errors=True)
'

expect "atelier guards T10: binary content and whitespace damage are refused by name" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import os
import shutil
import subprocess
import tempfile

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def run(root, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=root, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def write(root, name, data):
    mode = "wb" if isinstance(data, bytes) else "w"
    arguments = {} if isinstance(data, bytes) else {"encoding": "utf-8"}
    with open(os.path.join(root, name), mode, **arguments) as handle:
        handle.write(data)


root = tempfile.mkdtemp(prefix="atelier-guards-t10-")
try:
    run(root, "init", "-q")
    write(root, "ws.txt", "first line\nsecond line\n")
    write(root, "plain.txt", "plain line\n")
    run(root, "add", "ws.txt", "plain.txt")
    run(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=run(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=run(root, "rev-parse", "HEAD"),
    )
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))
    git = kernel.SubprocessGitRunner(root)

    def evaluate():
        return kernel.evaluate_workspace(
            kernel.WorkspaceInput(recorded=sealed, baseRef=sealed.head, baseline=baseline),
            git,
        )

    def refused(blamed):
        result = evaluate()
        check(result.ok is False, "T10: " + repr(blamed) + " gave " + repr(result))
        check(
            tuple(error.code for error in result.error) == ("DIFF_INVALID",),
            "T10: " + repr(blamed) + " gave " + repr([error.code for error in result.error]),
        )
        check(
            result.error[0].paths == (blamed,),
            "T10: " + repr(blamed) + " blamed " + repr(result.error[0].paths),
        )

    # Trailing whitespace in a tracked file.
    write(root, "ws.txt", "first line\nsecond line  \n")
    refused("ws.txt")
    run(root, "checkout", "--", "ws.txt")

    # Trailing whitespace in a file git does not track yet.
    write(root, "ws-new.txt", "new line  \n")
    refused("ws-new.txt")
    os.remove(os.path.join(root, "ws-new.txt"))

    # A binary file, which git reports as a marker instead of content.
    write(root, "blob.bin", b"binary\x00content\n")
    refused("blob.bin")
    os.remove(os.path.join(root, "blob.bin"))

    # The same tree without damage is accepted, so the guard reads the damage
    # and not the attempt itself.
    write(root, "plain.txt", "plain line\nsecond line\n")
    accepted = evaluate()
    check(accepted.ok is True, "T10: the clean attempt gave " + repr(accepted))
    check(
        accepted.value.diffCheck.output == "",
        "T10: the clean attempt reports " + repr(accepted.value.diffCheck.output),
    )
    print("binary content and both whitespace damages are refused by name")
finally:
    shutil.rmtree(root, ignore_errors=True)
'

expect "atelier guards T11: evidence over its ceiling is refused and never truncated" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import os
import shutil
import subprocess
import tempfile

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def run(root, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=root, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


class FixtureCommandRunner:
    """A check runner whose two streams are the size the case needs to measure."""

    def __init__(self, stdout="", stderr=""):
        self.root = tempfile.mkdtemp(prefix="atelier-guards-t11-runner-")
        self.stdout = stdout
        self.stderr = stderr

    def run(self, request):
        return kernel.CommandResult(
            outcome=kernel.Exit(0), stdout=self.stdout, stderr=self.stderr
        )


runners = []
root = tempfile.mkdtemp(prefix="atelier-guards-t11-")
try:
    # A diff one byte over the diff ceiling is refused, not cut down to size.
    run(root, "init", "-q")
    with open(os.path.join(root, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("first line\n")
    run(root, "add", "notes.txt")
    run(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=run(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=run(root, "rev-parse", "HEAD"),
    )
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))
    with open(os.path.join(root, "overflow.txt"), "w", encoding="utf-8") as handle:
        handle.write("a" * 262145 + "\n")
    result = kernel.evaluate_workspace(
        kernel.WorkspaceInput(recorded=sealed, baseRef=sealed.head, baseline=baseline),
        kernel.SubprocessGitRunner(root),
    )
    check(
        result.ok is False,
        "T11: the oversize diff was accepted: "
        + repr([error.code for error in result.error])
        + " with "
        + repr(kernel.byte_size(result.value.patch) if result.value else 0)
        + " bytes of patch",
    )
    check(
        tuple(error.code for error in result.error) == ("EVIDENCE_TOO_LARGE",),
        "T11: the oversize diff gave " + repr([error.code for error in result.error]),
    )
    check(
        result.value is None,
        "T11: the oversize diff kept evidence instead of refusing",
    )

    # Each stream of a check is measured against its own limit, and a stream that
    # sits exactly on the limit is kept whole.
    check_of_ticket = kernel.TicketCheck(argv=("python3", "-V"), cwd=".", timeoutMs=1000)
    for stream in ("stdout", "stderr"):
        runner = FixtureCommandRunner(**{stream: "a" * 1048577})
        runners.append(runner)
        refused = kernel.run_check(check_of_ticket, runner)
        check(
            refused.ok is False,
            "T11: the oversize " + stream + " gave " + repr(refused),
        )
        check(
            tuple(error.code for error in refused.error) == ("EVIDENCE_TOO_LARGE",),
            "T11: the oversize " + stream + " gave "
            + repr([error.code for error in refused.error]),
        )
    exact = FixtureCommandRunner(stdout="a" * 1048576)
    runners.append(exact)
    kept = kernel.run_check(check_of_ticket, exact)
    check(kept.ok is True, "T11: the stream on the limit gave " + repr(kept))
    check(
        kernel.byte_size(kept.value.stdout) == 1048576,
        "T11: the stream on the limit became " + repr(kernel.byte_size(kept.value.stdout)),
    )
    print("the oversize diff and both oversize streams are refused and the limit is kept whole")
finally:
    shutil.rmtree(root, ignore_errors=True)
    for runner in runners:
        shutil.rmtree(runner.root, ignore_errors=True)
'

expect "atelier guards T12: the path policy names every offender and contextPaths wins" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


allowed = ("skills/coding/pablo-atelier/scripts", "docs/guide.md")
context = ("docs/guide.md", "tests/run_tests.sh")
inside = "skills/coding/pablo-atelier/scripts/atelier_kernel.py"
# A sibling directory that only shares the text of the allowed path: a prefix
# comparison accepts it, containment does not.
lookalike = "skills/coding/pablo-atelier/scripts-old/atelier_kernel.py"
both_lists = "docs/guide.md"
result = kernel.evaluate_path_policy(
    kernel.PathPolicyInput(
        allowedPaths=allowed,
        contextPaths=context,
        changedFiles=(inside, lookalike, both_lists),
    )
)
check(result.ok is False, "T12: the offending attempt gave " + repr(result))
check(
    tuple(error.code for error in result.error) == ("DIFF_OUTSIDE_PATHS",) * 2,
    "T12: the offending attempt gave " + repr([error.code for error in result.error]),
)
check(
    tuple(path for error in result.error for path in error.paths) == (lookalike, both_lists),
    "T12: the policy blamed "
    + repr(tuple(path for error in result.error for path in error.paths)),
)
check(
    "contextPaths" in result.error[1].detail,
    "T12: a path in both lists was blamed as " + repr(result.error[1].detail),
)

# A change that stays inside the scope is accepted, and the value is empty.
clean = kernel.evaluate_path_policy(
    kernel.PathPolicyInput(
        allowedPaths=allowed,
        contextPaths=context,
        changedFiles=(inside, "docs/nested.md"),
    )
)
check(clean.ok is False, "T12: docs/nested.md is outside the two lists: " + repr(clean))
accepted = kernel.evaluate_path_policy(
    kernel.PathPolicyInput(allowedPaths=allowed, contextPaths=context, changedFiles=(inside,))
)
check(accepted.ok is True, "T12: the contained attempt gave " + repr(accepted))
check(accepted.value == (), "T12: the contained attempt returned " + repr(accepted.value))
print("two offenders are named exactly and containment decides the scope")
'

expect "atelier guards T13: a valid attempt leaves complete evidence and an exact receipt" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import os
import shutil
import subprocess
import tempfile
import time

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def run(root, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=root, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def write(root, name, text):
    with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
        handle.write(text)


root = tempfile.mkdtemp(prefix="atelier-guards-t13-")
try:
    run(root, "init", "-q")
    write(root, "notes.txt", "first line\n")
    write(root, "draft.txt", "draft line\n")
    run(root, "add", "notes.txt")
    run(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=run(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=run(root, "rev-parse", "HEAD"),
    )
    write(root, "notes.txt", "first line\nsecond line\n")
    runner = kernel.SubprocessCommandRunner(root)

    def ticket_with(check):
        return kernel.Ticket(
            id="t13",
            title="the guard slice",
            objective="read the workspace",
            testIntent="one check",
            allowedPaths=("notes.txt", "draft.txt"),
            contextPaths=(),
            check=check,
        )

    def evaluate(check):
        return kernel.evaluate_implementation(
            kernel.ImplementationInput(
                ticket=ticket_with(check),
                git=kernel.SubprocessGitRunner(root),
                runner=runner,
                recorded=sealed,
                baseRef=sealed.head,
                baseline=kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0)),
            )
        )

    # A green, bounded check over a tracked and a new file is complete evidence.
    green = kernel.TicketCheck(
        argv=(
            "python3",
            "-c",
            "import sys; print(\"checked\"); print(\"warn\", file=sys.stderr)",
        ),
        cwd=".",
        timeoutMs=60000,
    )
    outcome = evaluate(green)
    check(outcome.ok is True, "T13: the green attempt gave " + repr(outcome.error))
    check(outcome.error == (), "T13: the green attempt gave " + repr(outcome.error))
    evidence = outcome.evidence
    check(evidence.diff is not None, "T13: the evidence carries no diff")
    check(
        evidence.diff.files == ("draft.txt", "notes.txt"),
        "T13: the evidence names " + repr(evidence.diff.files),
    )
    for fragment in ("+++ b/notes.txt", "+++ b/draft.txt", "+second line", "+draft line"):
        check(
            fragment in evidence.diff.patch,
            "T13: the patch does not carry " + repr(fragment),
        )
    check(
        evidence.diff.sha256
        == hashlib.sha256(evidence.diff.patch.encode("utf-8")).hexdigest(),
        "T13: the patch hash is " + repr(evidence.diff.sha256),
    )
    receipt = evidence.ticketCheck
    check(receipt is not None, "T13: the evidence carries no check receipt")
    check(receipt.argv == green.argv, "T13: the receipt argv is " + repr(receipt.argv))
    check(receipt.cwd == root, "T13: the receipt cwd is " + repr(receipt.cwd))
    check(receipt.stdout == "checked\n", "T13: the receipt stdout is " + repr(receipt.stdout))
    check(receipt.stderr == "warn\n", "T13: the receipt stderr is " + repr(receipt.stderr))
    check(
        isinstance(receipt.outcome, kernel.Exit) and receipt.outcome.code == 0,
        "T13: the receipt outcome is " + repr(receipt.outcome),
    )
    check(
        evidence.guard.status == "passed",
        "T13: the guard status is " + repr(evidence.guard.status),
    )
    check(
        tuple(entry.name for entry in evidence.guard.checks)
        == ("workspace", "path-policy", "ticket-check"),
        "T13: the guard checks are " + repr([entry.name for entry in evidence.guard.checks]),
    )

    # A check that exits non-zero refuses the attempt.
    failed = evaluate(kernel.TicketCheck(argv=("python3", "-c", "import sys; sys.exit(3)"), cwd=".", timeoutMs=60000))
    check(failed.ok is False, "T13: the exit 3 attempt gave " + repr(failed.ok))
    check(
        tuple(error.code for error in failed.error) == ("CHECK_FAILED",),
        "T13: the exit 3 attempt gave " + repr([error.code for error in failed.error]),
    )

    # A check that passes its limit is stopped, and the child never survives it.
    sleeper = (
        "python3",
        "-c",
        "import os, sys, time; print(os.getpid(), flush=True); time.sleep(10)",
    )
    started = time.monotonic()
    timed_out = evaluate(kernel.TicketCheck(argv=sleeper, cwd=".", timeoutMs=200))
    elapsed = time.monotonic() - started
    check(timed_out.ok is False, "T13: the timeout attempt gave " + repr(timed_out.ok))
    check(
        tuple(error.code for error in timed_out.error) == ("CHECK_TIMEOUT",),
        "T13: the timeout attempt gave " + repr([error.code for error in timed_out.error]),
    )
    check(elapsed < 10.0, "T13: the timeout waited " + repr(round(elapsed, 1)) + " seconds")
    child = int(timed_out.evidence.ticketCheck.stdout.split()[0])
    try:
        os.kill(child, 0)
    except ProcessLookupError:
        dead = True
    else:
        dead = False
    check(dead, "T13: the child " + repr(child) + " survived the timeout")

    # A check whose executable does not exist never started, and never passes.
    missing = evaluate(
        kernel.TicketCheck(argv=("atelier-no-such-executable",), cwd=".", timeoutMs=1000)
    )
    check(missing.ok is False, "T13: the missing executable gave " + repr(missing.ok))
    check(
        tuple(error.code for error in missing.error) == ("CHECK_FAILED",),
        "T13: the missing executable gave "
        + repr([error.code for error in missing.error]),
    )
    print("the green attempt is complete evidence and three failed checks are refused")
finally:
    shutil.rmtree(root, ignore_errors=True)
'

expect "atelier guards T14: the objective recheck reports the current red and the current green" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import os
import shutil
import tempfile

import atelier_kernel as kernel


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def write(root, name, text):
    with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
        handle.write(text)


root = tempfile.mkdtemp(prefix="atelier-guards-t14-")
try:
    check_of_ticket = kernel.TicketCheck(
        argv=(
            "python3",
            "-c",
            "import sys; data = open(\"state.txt\").read().strip();"
            " print(\"observed:\" + data); sys.exit(0 if data == \"ok\" else 1)",
        ),
        cwd=".",
        timeoutMs=60000,
    )
    ticket = kernel.Ticket(
        id="t14",
        title="the objective recheck",
        objective="report the current run of the check",
        testIntent="one check that reads the workspace",
        allowedPaths=("state.txt",),
        contextPaths=(),
        check=check_of_ticket,
    )
    runner = kernel.SubprocessCommandRunner(root)

    # The workspace is broken now: the receipt says so and carries what it saw.
    write(root, "state.txt", "broken\n")
    red = kernel.recheck_objective(ticket, runner)
    check(red.ok is True, "T14: the red recheck gave " + repr(red))
    check(red.value is not None, "T14: the red recheck carries no receipt")
    check(red.value.status == "failed", "T14: the red recheck is " + repr(red.value.status))
    check(
        red.value.check.stdout == "observed:broken\n",
        "T14: the red receipt stdout is " + repr(red.value.check.stdout),
    )
    check(
        isinstance(red.value.check.outcome, kernel.Exit)
        and red.value.check.outcome.code == 1,
        "T14: the red receipt outcome is " + repr(red.value.check.outcome),
    )

    # The workspace was corrected: a second recheck runs the check again instead
    # of reporting the receipt it kept.
    write(root, "state.txt", "ok\n")
    green = kernel.recheck_objective(ticket, runner)
    check(green.ok is True, "T14: the green recheck gave " + repr(green))
    check(green.value is not None, "T14: the green recheck carries no receipt")
    check(green.value.status == "passed", "T14: the green recheck is " + repr(green.value.status))
    check(
        green.value.check.stdout == "observed:ok\n",
        "T14: the green receipt stdout is " + repr(green.value.check.stdout),
    )
    check(
        green.value.check.stdout != red.value.check.stdout,
        "T14: the green receipt reused the stale output " + repr(green.value.check.stdout),
    )
    check(
        isinstance(green.value.check.outcome, kernel.Exit)
        and green.value.check.outcome.code == 0,
        "T14: the green receipt outcome is " + repr(green.value.check.outcome),
    )
    print("the red and the green recheck each report their own fresh receipt")
finally:
    shutil.rmtree(root, ignore_errors=True)
'

# pablo-atelier S3 decision-response: the request the decision seat receives, the
# saved-answer boundary and the label code derives from the probabilities. No case
# reaches the network: a saved response file is the whole boundary.
expect "atelier decision T15: the request uses the choice contract and the response file touches no environment" 0 \
  env -u ATELIER_DECISION_BASE_URL -u ATELIER_DECISION_API_KEY -u ATELIER_DECISION_MODEL \
  PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


fixture = Path(sys.argv[1]) / "decision-response-allow.json"


class RecordedEnvironment(dict):
    """The process environment, recording every name the client reads."""

    def __init__(self, values):
        super().__init__(values)
        self.read = []

    def get(self, name, default=None):
        self.read.append(name)
        return super().get(name, default)


endpoint_names = (
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
)

environment = RecordedEnvironment({"ATELIER_DECISION_THRESHOLD": "0.80"})
resolved = decision.config_from_environment(environment, use_response_file=True)
check(isinstance(resolved, decision.Pass), "T15: the response file was refused: " + repr(resolved))
config = resolved.value
check(config.source == "response-file", "T15: the source is " + repr(config.source))
check(config.model is None, "T15: the model is " + repr(config.model))
check(config.base_url is None, "T15: the base url is " + repr(config.base_url))
check(config.api_key is None, "T15: an api key was resolved")
check(config.threshold == 0.80, "T15: the threshold is " + repr(config.threshold))
check(config.timeout_seconds == 120.0, "T15: the timeout is " + repr(config.timeout_seconds))
unread = [name for name in environment.read if name in endpoint_names]
check(unread == [], "T15: the response file read the endpoint environment: " + repr(unread))

# The four that are not the account carry a default, so a fresh clone runs
# without being configured; the environment overrides any of them.
check(
    decision.DEFAULT_THRESHOLD == 0.70,
    "T15: the default threshold is " + repr(decision.DEFAULT_THRESHOLD),
)
bare = RecordedEnvironment({"ATELIER_DECISION_BASE_URL": "https://example.test",
                            "ATELIER_DECISION_API_KEY": "synthetic",
                            "ATELIER_DECISION_MODEL": "synthetic-model"})
defaulted = decision.config_from_environment(bare, use_response_file=False)
check(isinstance(defaulted, decision.Pass), "T15: the defaulted config was refused: " + repr(defaulted))
check(defaulted.value.threshold == decision.DEFAULT_THRESHOLD,
      "T15: the threshold default is " + repr(defaulted.value.threshold))
overridden = decision.config_from_environment(
    dict(bare, ATELIER_DECISION_THRESHOLD="0.95"), use_response_file=False
)
check(isinstance(overridden, decision.Pass), "T15: the override was refused: " + repr(overridden))
check(overridden.value.threshold == 0.95,
      "T15: the override is " + repr(overridden.value.threshold))
bad = decision.config_from_environment(
    dict(bare, ATELIER_DECISION_THRESHOLD="1.5"), use_response_file=False
)
check(isinstance(bad, decision.Failure) and bad.code == "DECISION_INVALID",
      "T15: an out-of-range threshold was accepted: " + repr(bad))
no_account = decision.config_from_environment({}, use_response_file=False)
check(isinstance(no_account, decision.Failure) and no_account.code == "DECISION_INVALID",
      "T15: an endpoint without the account names was accepted: " + repr(no_account))
check("missing" in no_account.detail, "T15: the rejection does not name what is missing: " + no_account.detail)

questions = {
    "q1": decision.DecisionQuestion(
        instructions="Decide whether the step may sign its evidence.",
        criteria={
            "allow": "The step stays inside the approved paths.",
            "deny": "The step leaves the approved paths.",
            "uncertain": "The evidence does not settle either label.",
        },
    )
}
state = "{\"files\": [\"a.py\", \"b.py\"], \"step\": 3}"
built = decision.build_request("response-file", None, state, questions)
check(isinstance(built, decision.Pass), "T15: the request was refused: " + repr(built))
request = built.value
expected = (
    "{\"model\":null,\"questions\":{\"q1\":{\"criteria\":"
    "{\"allow\":\"The step stays inside the approved paths.\","
    "\"deny\":\"The step leaves the approved paths.\","
    "\"uncertain\":\"The evidence does not settle either label.\"},"
    "\"instructions\":\"Decide whether the step may sign its evidence.\","
    "\"type\":\"choice\"}},"
    "\"state\":{\"files\":[\"a.py\",\"b.py\"],\"step\":3}}"
)
check(request.text == expected, "T15: the canonical body is " + repr(request.text))
check(
    request.sha256 == hashlib.sha256(expected.encode("utf-8")).hexdigest(),
    "T15: the request hash is " + repr(request.sha256),
)
check(
    sorted(request.body) == ["model", "questions", "state"],
    "T15: the body carries " + repr(sorted(request.body)),
)
check(request.body["model"] is None, "T15: the body model is " + repr(request.body["model"]))
check(
    request.body["state"] == {"files": ["a.py", "b.py"], "step": 3},
    "T15: the body state is " + repr(request.body["state"]),
)
question = request.body["questions"]["q1"]
check(
    sorted(question) == ["criteria", "instructions", "type"],
    "T15: the question carries " + repr(sorted(question)),
)
check(question["type"] == "choice", "T15: the question type is " + repr(question["type"]))
check(
    question["criteria"]
    == {
        "allow": "The step stays inside the approved paths.",
        "deny": "The step leaves the approved paths.",
        "uncertain": "The evidence does not settle either label.",
    },
    "T15: the criteria are " + repr(question["criteria"]),
)
check(
    "ATELIER_DECISION" not in request.text,
    "T15: the body carries an environment name: " + repr(request.text),
)

named = decision.build_request("endpoint", "fixture-model", state, questions)
check(isinstance(named, decision.Pass), "T15: the endpoint request was refused: " + repr(named))
check(
    named.value.body["model"] == "fixture-model",
    "T15: the endpoint model is " + repr(named.value.body["model"]),
)

transport = decision.ResponseFileTransport(str(fixture))
decided = decision.decide(request, config.threshold, transport)
check(isinstance(decided, decision.Pass), "T15: the saved answer was refused: " + repr(decided))
evidence = decided.value
check(evidence.source == "response-file", "T15: the evidence source is " + repr(evidence.source))
check(evidence.model is None, "T15: the evidence model is " + repr(evidence.model))
check(
    evidence.requestSha256 == request.sha256,
    "T15: the evidence request hash is " + repr(evidence.requestSha256),
)
check(
    evidence.responseSha256
    == hashlib.sha256(fixture.read_text(encoding="utf-8").encode("utf-8")).hexdigest(),
    "T15: the evidence response hash is " + repr(evidence.responseSha256),
)
check(evidence.threshold == 0.80, "T15: the evidence threshold is " + repr(evidence.threshold))
print("the request carries the choice contract and a saved answer decides without environment or network")
' "$atelier_fix"

expect "atelier decision T16: the label is the highest probability, never the returned choice" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


fixtures = Path(sys.argv[1])
questions = {
    "q1": decision.DecisionQuestion(
        instructions="Decide whether the step may sign its evidence.",
        criteria={
            "allow": "The step stays inside the approved paths.",
            "deny": "The step leaves the approved paths.",
            "uncertain": "The evidence does not settle either label.",
        },
    )
}
built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
check(isinstance(built, decision.Pass), "T16: the request was refused: " + repr(built))
transport = decision.ResponseFileTransport(str(fixtures / "decision-response-allow.json"))
decided = decision.decide(built.value, 0.80, transport)
check(isinstance(decided, decision.Pass), "T16: the saved answer was refused: " + repr(decided))
evidence = decided.value
check(
    evidence.labels == {"q1": "allow"},
    "T16: the label is " + repr(evidence.labels) + " and the returned choice was deny",
)
check(
    evidence.returnedChoices == {"q1": "deny"},
    "T16: the returned choice is " + repr(evidence.returnedChoices),
)
check(
    evidence.probabilities == {"q1": {"allow": 0.8, "deny": 0.1, "uncertain": 0.1}},
    "T16: the probabilities are " + repr(evidence.probabilities),
)
check(evidence.threshold == 0.80, "T16: the threshold is " + repr(evidence.threshold))
print("the label is allow by probability while the seat answered deny by choice")
' "$atelier_fix"

expect "atelier decision T17: a maximum below the threshold or an exact tie at the top is uncertain" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def label_of(fixtures, name, threshold):
    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether the step may sign its evidence.",
            criteria={
                "allow": "The step stays inside the approved paths.",
                "deny": "The step leaves the approved paths.",
                "uncertain": "The evidence does not settle either label.",
            },
        )
    }
    built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
    check(isinstance(built, decision.Pass), "T17: the request was refused: " + repr(built))
    transport = decision.ResponseFileTransport(str(fixtures / name))
    decided = decision.decide(built.value, threshold, transport)
    check(isinstance(decided, decision.Pass), "T17: the saved answer was refused: " + repr(decided))
    return decided.value.labels["q1"]


fixtures = Path(sys.argv[1])

# A maximum that does not reach the threshold never wins by being the least
# improbable: .79 under .80 asks again.
below = label_of(fixtures, "decision-response-below-threshold.json", 0.80)
check(below == "uncertain", "T17: a maximum of .79 under .80 is " + repr(below))

# An exact tie at the top is the conservative label, whether it sits under the
# threshold or the threshold would let the alphabetically first label win.
tied = label_of(fixtures, "decision-response-tie.json", 0.80)
check(tied == "uncertain", "T17: a .45/.45/.10 tie under .80 is " + repr(tied))
tied_above = label_of(fixtures, "decision-response-tie.json", 0.40)
check(tied_above == "uncertain", "T17: a .45/.45/.10 tie over .40 is " + repr(tied_above))
print("a maximum under the threshold and an exact tie at the top are both uncertain")
' "$atelier_fix"

expect "atelier decision T18: a decisive deny is still a denial" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


fixtures = Path(sys.argv[1])
questions = {
    "q1": decision.DecisionQuestion(
        instructions="Decide whether the step may sign its evidence.",
        criteria={
            "allow": "The step stays inside the approved paths.",
            "deny": "The step leaves the approved paths.",
            "uncertain": "The evidence does not settle either label.",
        },
    )
}
built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
check(isinstance(built, decision.Pass), "T18: the request was refused: " + repr(built))
transport = decision.ResponseFileTransport(str(fixtures / "decision-response-deny.json"))
decided = decision.decide(built.value, 0.80, transport)
check(isinstance(decided, decision.Pass), "T18: the saved answer was refused: " + repr(decided))
evidence = decided.value
check(
    evidence.labels == {"q1": "deny"},
    "T18: the label is " + repr(evidence.labels) + " and the returned choice was allow",
)
check(
    evidence.returnedChoices == {"q1": "allow"},
    "T18: the returned choice is " + repr(evidence.returnedChoices),
)
check(
    evidence.probabilities == {"q1": {"allow": 0.05, "deny": 0.9, "uncertain": 0.05}},
    "T18: the probabilities are " + repr(evidence.probabilities),
)
print("a decisive deny stays a denial while the seat named allow")
' "$atelier_fix"

expect "atelier decision T19: a malformed response wins the new closed code" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def refusal(fixtures, name):
    questions = {
        "q1": decision.DecisionQuestion(
            instructions="Decide whether the step may sign its evidence.",
            criteria={
                "allow": "The step stays inside the approved paths.",
                "deny": "The step leaves the approved paths.",
                "uncertain": "The evidence does not settle either label.",
            },
        )
    }
    built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
    check(isinstance(built, decision.Pass), "T19: the request was refused: " + repr(built))
    transport = decision.ResponseFileTransport(str(fixtures / name))
    return decision.decide(built.value, 0.80, transport)


fixtures = Path(sys.argv[1])

# Every way an answer can arrive unreadable is the same closed rejection: the
# text is not JSON, it carries no answers, it skips the id that was asked, it
# skips the probabilities, or a probability is not a usable number.
malformed = (
    "decision-response-invalid.json",
    "decision-response-no-answers.json",
    "decision-response-missing-answer.json",
    "decision-response-missing-probabilities.json",
    "decision-response-boolean.json",
    "decision-response-string.json",
    "decision-response-nan.json",
    "decision-response-out-of-range.json",
)
for name in malformed:
    result = refusal(fixtures, name)
    check(
        isinstance(result, decision.Failure),
        "T19: " + name + " was read as " + repr(result),
    )
    check(
        result.code == "MODEL_OUTPUT_INVALID",
        "T19: " + name + " gave " + repr(result.code),
    )
print("eight unreadable responses are refused as MODEL_OUTPUT_INVALID")
' "$atelier_fix"

expect "atelier decision T20: confidence and joint never move the label and every metadata survives" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


fixtures = Path(sys.argv[1])
questions = {
    "q1": decision.DecisionQuestion(
        instructions="Decide whether the step may sign its evidence.",
        criteria={
            "allow": "The step stays inside the approved paths.",
            "deny": "The step leaves the approved paths.",
            "uncertain": "The evidence does not settle either label.",
        },
    )
}
built = decision.build_request("response-file", None, "{\"step\": 3}", questions)
check(isinstance(built, decision.Pass), "T20: the request was refused: " + repr(built))
request = built.value
transport = decision.ResponseFileTransport(str(fixtures / "decision-response-metadata.json"))
decided = decision.decide(request, 0.60, transport)
check(isinstance(decided, decision.Pass), "T20: the saved answer was refused: " + repr(decided))
evidence = decided.value

# The choice says deny, confidence and joint say deny, and the probabilities, which
# do not sum to one, say allow: only the probabilities and the threshold decide.
check(
    evidence.labels == {"q1": "allow"},
    "T20: the label is " + repr(evidence.labels) + " while confidence and joint say deny",
)

document = evidence.as_document()
check(
    tuple(document)
    == (
        "source",
        "model",
        "pass",
        "requestSha256",
        "responseSha256",
        "probabilities",
        "returnedChoices",
        "threshold",
        "labels",
        "confidence",
        "joint",
        "usage",
        "cost",
        "energy",
        "projection",
    ),
    "T20: the evidence document carries " + repr(tuple(document)),
)
check(
    tuple(document["projection"])
    == (
        "sha256",
        "truncated",
        "originalDiffBytes",
        "includedDiffBytes",
        "includedFiles",
        "omittedFiles",
    ),
    "T20: the evidence carries a projection of " + repr(document["projection"]),
)
check(document["source"] == "response-file", "T20: the source is " + repr(document["source"]))
check(document["model"] is None, "T20: the model is " + repr(document["model"]))
check(document["pass"] == 1, "T20: the pass is " + repr(document["pass"]))
check(
    document["requestSha256"] == request.sha256,
    "T20: the request hash is " + repr(document["requestSha256"]),
)
check(
    document["probabilities"] == {"q1": {"allow": 0.7, "deny": 0.2, "uncertain": 0.05}},
    "T20: the probabilities are " + repr(document["probabilities"]),
)
check(
    document["returnedChoices"] == {"q1": "deny"},
    "T20: the returned choices are " + repr(document["returnedChoices"]),
)
check(document["threshold"] == 0.60, "T20: the threshold is " + repr(document["threshold"]))
check(document["labels"] == {"q1": "allow"}, "T20: the labels are " + repr(document["labels"]))
check(
    document["confidence"] == {"q1": {"allow": 0.02, "deny": 0.97, "uncertain": 0.01}},
    "T20: the confidence is " + repr(document["confidence"]),
)
check(
    document["joint"] == {"q1": {"allow": 0.01, "deny": 0.98, "uncertain": 0.01}},
    "T20: the joint is " + repr(document["joint"]),
)
check(
    document["usage"] == {"input_tokens": 1234, "output_tokens": 56, "total_tokens": 1290},
    "T20: the usage is " + repr(document["usage"]),
)
check(
    document["cost"] == {"currency": "USD", "amount": 0.0123},
    "T20: the cost is " + repr(document["cost"]),
)
check(
    document["energy"] == {"joules": 42.5},
    "T20: the energy is " + repr(document["energy"]),
)
print("the label follows the probabilities and the confidence, joint, usage, cost and energy survive")
' "$atelier_fix"

# pablo-atelier S4 decision-projection: the state the decision seat receives is
# canonical, carries no credential, and is cut by whole files under a byte budget
# each pass declares for itself. No case reaches the network: a saved response is
# the whole boundary.
expect "atelier projection T21: the projection is canonical and carries no credential" 0 \
  env ATELIER_DECISION_API_KEY=fixture-decision-key-not-a-real-credential \
  ATELIER_DECISION_THRESHOLD=0.80 \
  ATELIER_DECISION_STATE_BYTES=65536 \
  ATELIER_DECISION_STATE_BYTES_SECOND=131072 \
  PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def spec_json(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def required(name):
    value = getattr(decision, name, None)
    check(value is not None, "T21: the module does not carry " + name)
    return value


ProjectionInput = required("ProjectionInput")
project_state = required("project_state")
decide_projected = required("decide_projected")
fixtures = Path(sys.argv[1])

criteria = {
    "allow": "The step stays inside the approved paths.",
    "deny": "The step leaves the approved paths.",
    "uncertain": "The evidence does not settle either label.",
}
question_one = decision.DecisionQuestion(
    instructions="Decide whether step 4 may land.", criteria=criteria
)
question_two = decision.DecisionQuestion(
    instructions="Decide whether the diff may travel whole.", criteria=criteria
)

# The same logical state, built twice with its maps in another order: a metadata
# map and a questions map inserted in a different sequence.
first = ProjectionInput(
    metadata={
        "step": 4,
        "seam": "S4 decision-projection",
        "ticket": {"id": "p4", "paths": ["a.py", "b.py"]},
    },
    questions={"q1": question_one, "q2": question_two},
    diff=(),
)
second = ProjectionInput(
    metadata={
        "ticket": {"paths": ["a.py", "b.py"], "id": "p4"},
        "seam": "S4 decision-projection",
        "step": 4,
    },
    questions={"q2": question_two, "q1": question_one},
    diff=(),
)

projected = project_state(first, 65536)
check(isinstance(projected, decision.Pass), "T21: the projection was refused: " + repr(projected))
again = project_state(second, 65536)
check(isinstance(again, decision.Pass), "T21: the second projection was refused: " + repr(again))
state = projected.value.state
check(state == again.value.state, "T21: the reordered maps gave another state: " + repr(state))
check(
    projected.value.record.sha256 == again.value.record.sha256,
    "T21: the reordered maps gave another hash: " + repr(projected.value.record.sha256),
)
check(
    projected.value.record.sha256 == hashlib.sha256(state.encode("utf-8")).hexdigest(),
    "T21: the recorded hash is not the hash of the state: "
    + repr(projected.value.record.sha256),
)

# Canonical: sorted keys, fixed separators, no padding around them.
check(state == spec_json(json.loads(state)), "T21: the state is not canonical JSON: " + repr(state))
document = json.loads(state)
check(
    list(document) == ["diff", "metadata", "questions"],
    "T21: the state carries " + repr(list(document)),
)
check(
    document["diff"]
    == {
        "files": [],
        "omittedFiles": [],
        "truncated": False,
        "originalDiffBytes": 0,
        "includedDiffBytes": 0,
    },
    "T21: an empty diff projects as " + repr(document["diff"]),
)
check(document["metadata"]["step"] == 4, "T21: the metadata is " + repr(document["metadata"]))
check(
    document["questions"]["q1"]
    == {
        "type": "choice",
        "instructions": "Decide whether step 4 may land.",
        "criteria": criteria,
    },
    "T21: the question is " + repr(document["questions"]["q1"]),
)
check(
    sorted(document["questions"]) == ["q1", "q2"],
    "T21: the questions are " + repr(sorted(document["questions"])),
)

record = projected.value.record
check(record.truncated is False, "T21: the record is truncated")
check(record.includedFiles == (), "T21: the record includes " + repr(record.includedFiles))
check(record.omittedFiles == (), "T21: the record omits " + repr(record.omittedFiles))
check(
    record.originalDiffBytes == 0 and record.includedDiffBytes == 0,
    "T21: the record measures " + repr((record.originalDiffBytes, record.includedDiffBytes)),
)
check(
    tuple(record.as_document())
    == (
        "sha256",
        "truncated",
        "originalDiffBytes",
        "includedDiffBytes",
        "includedFiles",
        "omittedFiles",
    ),
    "T21: the record carries " + repr(tuple(record.as_document())),
)

# The key sits in the environment of this very process: nothing of it may reach
# what travels or what is kept.
api_key = os.environ["ATELIER_DECISION_API_KEY"]
check(api_key != "", "T21: the environment carries no api key to keep out")
config = decision.config_from_environment(os.environ, use_response_file=True)
check(isinstance(config, decision.Pass), "T21: the config was refused: " + repr(config))
transport = decision.ResponseFileTransport(str(fixtures / "projection-response-two-questions.json"))
decided = decide_projected(config.value, 1, os.environ, first, transport)
check(isinstance(decided, decision.Pass), "T21: the decision was refused: " + repr(decided))
outcome = decided.value
check(outcome.request.state == state, "T21: the request state is " + repr(outcome.request.state))
check(
    outcome.request.sha256 == hashlib.sha256(outcome.request.text.encode("utf-8")).hexdigest(),
    "T21: the request hash is not the hash of its text",
)
for carrier, text in (
    ("the body", outcome.request.text),
    ("the state", outcome.projection.state),
    ("the record", spec_json(outcome.projection.record.as_document())),
    ("the evidence", spec_json(outcome.evidence.as_document())),
):
    check(api_key not in text, "T21: " + carrier + " carries the api key: " + repr(text))
    check(
        "ATELIER_DECISION" not in text,
        "T21: " + carrier + " carries an environment name: " + repr(text),
    )
check(
    outcome.evidence.labels == {"q1": "allow", "q2": "deny"},
    "T21: the labels are " + repr(outcome.evidence.labels),
)
print("the projection is canonical, deterministic and free of every credential the environment carries")
' "$atelier_fix"

expect "atelier projection T22: a diff that fits travels whole" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def spec_json(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def required(name):
    value = getattr(decision, name, None)
    check(value is not None, "T22: the module does not carry " + name)
    return value


DiffFile = required("DiffFile")
ProjectionInput = required("ProjectionInput")
project_state = required("project_state")
fixtures = Path(sys.argv[1])

saved = json.loads((fixtures / "projection-diff-two-files.json").read_text(encoding="utf-8"))
files = tuple(DiffFile(entry["path"], entry["patch"]) for entry in saved["files"])
check(len(files) == 2, "T22: the fixture carries " + str(len(files)) + " file(s)")
ordered = tuple(sorted(files, key=lambda item: item.path))
check(
    tuple(item.path for item in files) != tuple(item.path for item in ordered),
    "T22: the fixture is already in path order, so it proves nothing about order",
)
characters = sum(len(item.patch) for item in ordered)
original_bytes = sum(len(item.patch.encode("utf-8")) for item in ordered)
check(
    characters < original_bytes,
    "T22: the fixture content is ASCII, so it proves nothing about bytes",
)

criteria = {
    "allow": "The step stays inside the approved paths.",
    "deny": "The step leaves the approved paths.",
    "uncertain": "The evidence does not settle either label.",
}
instructions = "Decide whether the whole diff may travel."
metadata = {"step": 4, "seam": "S4 decision-projection"}
questions = {"q1": decision.DecisionQuestion(instructions=instructions, criteria=criteria)}
budget = 65536

projected = project_state(
    ProjectionInput(metadata=metadata, questions=questions, diff=files), budget
)
check(isinstance(projected, decision.Pass), "T22: the projection was refused: " + repr(projected))
state = projected.value.state
record = projected.value.record
check(
    len(state.encode("utf-8")) <= budget,
    "T22: the state is " + str(len(state.encode("utf-8"))) + " bytes over its budget",
)
check(record.truncated is False, "T22: the record was truncated with room to spare")
check(
    record.omittedFiles == (),
    "T22: the record omits " + repr(record.omittedFiles),
)
check(
    record.includedFiles == tuple(item.path for item in ordered),
    "T22: the record includes " + repr(record.includedFiles),
)
check(
    record.originalDiffBytes == original_bytes,
    "T22: the original size is " + repr(record.originalDiffBytes),
)
check(
    record.includedDiffBytes == original_bytes,
    "T22: the included size is " + repr(record.includedDiffBytes),
)
check(
    record.sha256 == hashlib.sha256(state.encode("utf-8")).hexdigest(),
    "T22: the recorded hash is " + repr(record.sha256),
)

# The whole state, spelled out: the two files in path order, each one complete.
expected = {
    "metadata": metadata,
    "questions": {
        "q1": {
            "type": "choice",
            "instructions": instructions,
            "criteria": criteria,
        }
    },
    "diff": {
        "files": [{"path": item.path, "patch": item.patch} for item in ordered],
        "omittedFiles": [],
        "truncated": False,
        "originalDiffBytes": original_bytes,
        "includedDiffBytes": original_bytes,
    },
}
check(state == spec_json(expected), "T22: the state is " + repr(state))
check("ñandú" in state, "T22: the non-ASCII content arrived escaped: " + repr(state))

carried = json.loads(state)["diff"]["files"]
check(len(carried) == 2, "T22: the state carries " + str(len(carried)) + " file(s)")
for entry, item in zip(carried, ordered):
    check(entry["path"] == item.path, "T22: the state carries " + repr(entry["path"]))
    check(
        entry["patch"] == item.patch,
        "T22: " + item.path + " did not travel whole: " + repr(entry["patch"]),
    )
print("a diff that fits the budget travels whole, in path order, with its sizes and its hash")
' "$atelier_fix"

expect "atelier projection T23: the cut is per file, ordered and UTF-8 safe" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def spec_json(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def required(name):
    value = getattr(decision, name, None)
    check(value is not None, "T23: the module does not carry " + name)
    return value


DiffFile = required("DiffFile")
ProjectionInput = required("ProjectionInput")
project_state = required("project_state")
fixtures = Path(sys.argv[1])

saved = json.loads((fixtures / "projection-diff-two-files.json").read_text(encoding="utf-8"))
files = tuple(DiffFile(entry["path"], entry["patch"]) for entry in saved["files"])
ordered = tuple(sorted(files, key=lambda item: item.path))
check(len(ordered) == 2, "T23: the fixture carries " + str(len(ordered)) + " file(s)")
first, second = ordered
check(first.path < second.path, "T23: the fixture order is " + repr([item.path for item in ordered]))

criteria = {
    "allow": "The step stays inside the approved paths.",
    "deny": "The step leaves the approved paths.",
    "uncertain": "The evidence does not settle either label.",
}
instructions = "Decide whether the whole diff may travel."
metadata = {"step": 4, "seam": "S4 decision-projection"}
questions = {"q1": decision.DecisionQuestion(instructions=instructions, criteria=criteria)}
input_value = ProjectionInput(metadata=metadata, questions=questions, diff=files)
original_bytes = sum(len(item.patch.encode("utf-8")) for item in ordered)


def expected_state(included, omitted):
    return {
        "metadata": metadata,
        "questions": {
            "q1": {
                "type": "choice",
                "instructions": instructions,
                "criteria": criteria,
            }
        },
        "diff": {
            "files": [{"path": item.path, "patch": item.patch} for item in included],
            "omittedFiles": [item.path for item in omitted],
            "truncated": bool(omitted),
            "originalDiffBytes": original_bytes,
            "includedDiffBytes": sum(
                len(item.patch.encode("utf-8")) for item in included
            ),
        },
    }


exact_budget = len(spec_json(expected_state(ordered, ())).encode("utf-8"))

# The exact budget holds both files: not one byte is wasted and nothing is left out.
fits = project_state(input_value, exact_budget)
check(isinstance(fits, decision.Pass), "T23: the exact budget was refused: " + repr(fits))
check(
    len(fits.value.state.encode("utf-8")) == exact_budget,
    "T23: the exact budget produced " + str(len(fits.value.state.encode("utf-8"))) + " bytes",
)
check(
    fits.value.state == spec_json(expected_state(ordered, ())),
    "T23: the exact budget state is " + repr(fits.value.state),
)
check(fits.value.record.truncated is False, "T23: the exact budget truncated the state")
check(fits.value.record.omittedFiles == (), "T23: the exact budget omitted " + repr(fits.value.record.omittedFiles))

# One byte less: the second file cannot enter, and what remains is whole.
short = project_state(input_value, exact_budget - 1)
check(isinstance(short, decision.Pass), "T23: the short budget was refused: " + repr(short))
state = short.value.state
record = short.value.record
check(record.truncated is True, "T23: a state over its budget was not cut")
check(record.includedFiles == (first.path,), "T23: the cut includes " + repr(record.includedFiles))
check(record.omittedFiles == (second.path,), "T23: the cut omits " + repr(record.omittedFiles))
check(
    record.originalDiffBytes == original_bytes,
    "T23: the original size is " + repr(record.originalDiffBytes),
)
check(
    record.includedDiffBytes == len(first.patch.encode("utf-8")),
    "T23: the included size is " + repr(record.includedDiffBytes),
)
check(
    record.includedDiffBytes != len(first.patch),
    "T23: the sizes count characters, not UTF-8 bytes",
)
check(
    len(state.encode("utf-8")) <= exact_budget - 1,
    "T23: the cut state is "
    + str(len(state.encode("utf-8")))
    + " bytes against a budget of "
    + str(exact_budget - 1),
)
check(
    state == spec_json(expected_state((first,), (second,))),
    "T23: the cut state is " + repr(state),
)
check(
    record.sha256 == hashlib.sha256(state.encode("utf-8")).hexdigest(),
    "T23: the recorded hash is " + repr(record.sha256),
)

# No sequence is parted: the file that travelled is the whole file, and the file
# left out appears by name only.
carried = json.loads(state)["diff"]["files"]
check(len(carried) == 1, "T23: the cut state carries " + str(len(carried)) + " file(s)")
check(
    carried[0]["patch"] == first.patch,
    "T23: the file was cut: " + repr(carried[0]["patch"]),
)
check(second.patch not in state, "T23: the omitted file travelled anyway")
check(second.path in state, "T23: the omitted file is not named")
check("señal" in state, "T23: the non-ASCII content arrived escaped: " + repr(state))
check("\ufffd" not in state, "T23: the state carries a replacement character")

# The same input under the same budget spends the same bytes.
again = project_state(input_value, exact_budget - 1)
check(isinstance(again, decision.Pass), "T23: the repeated cut was refused: " + repr(again))
check(again.value.state == state, "T23: the repeated cut gave another state")
print("the cut is per file, in path order, measured in UTF-8 bytes and never inside a sequence")
' "$atelier_fix"

expect "atelier projection T24: over-budget metadata stops before transport and each pass has its own budget" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import json
import sys
from pathlib import Path

import atelier_decision as decision


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def spec_json(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def required(name):
    value = getattr(decision, name, None)
    check(value is not None, "T24: the module does not carry " + name)
    return value


DiffFile = required("DiffFile")
ProjectionInput = required("ProjectionInput")
decide_projected = required("decide_projected")
state_budget = required("state_budget")
check(
    decision.STATE_BYTES_VARIABLE == "ATELIER_DECISION_STATE_BYTES",
    "T24: the first budget variable is " + repr(decision.STATE_BYTES_VARIABLE),
)
check(
    decision.STATE_BYTES_SECOND_VARIABLE == "ATELIER_DECISION_STATE_BYTES_SECOND",
    "T24: the second budget variable is " + repr(decision.STATE_BYTES_SECOND_VARIABLE),
)
fixtures = Path(sys.argv[1])

saved = json.loads((fixtures / "projection-diff-two-files.json").read_text(encoding="utf-8"))
files = tuple(DiffFile(entry["path"], entry["patch"]) for entry in saved["files"])
ordered = tuple(sorted(files, key=lambda item: item.path))
check(len(ordered) == 2, "T24: the fixture carries " + str(len(ordered)) + " file(s)")
first, second = ordered
original_bytes = sum(len(item.patch.encode("utf-8")) for item in ordered)

criteria = {
    "allow": "The step stays inside the approved paths.",
    "deny": "The step leaves the approved paths.",
    "uncertain": "The evidence does not settle either label.",
}
instructions = "Decide whether the whole diff may travel."
metadata = {"step": 4, "seam": "S4 decision-projection"}
questions = {"q1": decision.DecisionQuestion(instructions=instructions, criteria=criteria)}
input_value = ProjectionInput(metadata=metadata, questions=questions, diff=files)


def expected_state(included, omitted):
    return {
        "metadata": metadata,
        "questions": {
            "q1": {
                "type": "choice",
                "instructions": instructions,
                "criteria": criteria,
            }
        },
        "diff": {
            "files": [{"path": item.path, "patch": item.patch} for item in included],
            "omittedFiles": [item.path for item in omitted],
            "truncated": bool(omitted),
            "originalDiffBytes": original_bytes,
            "includedDiffBytes": sum(
                len(item.patch.encode("utf-8")) for item in included
            ),
        },
    }


one_file_budget = len(spec_json(expected_state((first,), (second,))).encode("utf-8"))
two_file_budget = len(spec_json(expected_state(ordered, ())).encode("utf-8"))
check(
    one_file_budget < two_file_budget,
    "T24: the two budgets are " + repr((one_file_budget, two_file_budget)),
)

# Each pass reads its own variable and never the variable of the other one. A pass
# with no variable of its own takes the default this module declares for that pass,
# and the second default is strictly larger than the first so the second pass can
# see more evidence than the first.
first_only = {"ATELIER_DECISION_STATE_BYTES": str(one_file_budget)}
budget = state_budget(first_only, 1)
check(isinstance(budget, decision.Pass), "T24: the first budget was refused: " + repr(budget))
check(budget.value == one_file_budget, "T24: the first budget is " + repr(budget.value))
stolen = state_budget(first_only, 2)
check(
    isinstance(stolen, decision.Pass)
    and stolen.value == decision.DEFAULT_STATE_BYTES_SECOND
    and stolen.value != one_file_budget,
    "T24: the second pass did not fall back to its own default: " + repr(stolen),
)
second_only = {"ATELIER_DECISION_STATE_BYTES_SECOND": str(two_file_budget)}
budget = state_budget(second_only, 2)
check(isinstance(budget, decision.Pass), "T24: the second budget was refused: " + repr(budget))
check(budget.value == two_file_budget, "T24: the second budget is " + repr(budget.value))
stolen = state_budget(second_only, 1)
check(
    isinstance(stolen, decision.Pass)
    and stolen.value == decision.DEFAULT_STATE_BYTES
    and stolen.value != two_file_budget,
    "T24: the first pass did not fall back to its own default: " + repr(stolen),
)
missing = state_budget({}, 1)
check(
    isinstance(missing, decision.Pass) and missing.value == decision.DEFAULT_STATE_BYTES,
    "T24: a pass without a budget did not take its default: " + repr(missing),
)
missing_second = state_budget({}, 2)
check(
    isinstance(missing_second, decision.Pass)
    and missing_second.value == decision.DEFAULT_STATE_BYTES_SECOND,
    "T24: the second pass without a budget did not take its default: " + repr(missing_second),
)
check(
    decision.DEFAULT_STATE_BYTES < decision.DEFAULT_STATE_BYTES_SECOND,
    "T24: the second default is not larger than the first",
)
refused = state_budget({"ATELIER_DECISION_STATE_BYTES": "0"}, 1)
check(
    isinstance(refused, decision.Failure) and refused.code == "DECISION_INVALID",
    "T24: an explicit budget of zero was accepted: " + repr(refused),
)


class CountedTransport:
    source = "response-file"

    def __init__(self, path):
        self.path = path
        self.calls = 0

    def fetch(self, request):
        self.calls += 1
        return decision.ResponseFileTransport(self.path).fetch(request)


config = decision.config_from_environment(
    {"ATELIER_DECISION_THRESHOLD": "0.80"}, use_response_file=True
)
check(isinstance(config, decision.Pass), "T24: the config was refused: " + repr(config))
response = str(fixtures / "projection-response-two-questions.json")

# A minimal first budget: the fixed metadata and the questions alone cannot fit,
# so no byte of diff enters and no call is paid.
minimal = {
    "ATELIER_DECISION_STATE_BYTES": "1",
    "ATELIER_DECISION_STATE_BYTES_SECOND": str(two_file_budget),
}
unpaid = CountedTransport(response)
stopped = decide_projected(config.value, 1, minimal, input_value, unpaid)
check(
    isinstance(stopped, decision.Failure),
    "T24: over-budget metadata was projected anyway: " + repr(stopped),
)
check(stopped.code == "EVIDENCE_TOO_LARGE", "T24: the rejection is " + repr(stopped.code))
check(
    unpaid.calls == 0,
    "T24: the transport was called " + str(unpaid.calls) + " time(s) before the budget stopped the pass",
)

# The second pass declares a bigger budget, and its projection is bigger: more
# files and more diff bytes, out of the same state.
growing = {
    "ATELIER_DECISION_STATE_BYTES": str(one_file_budget),
    "ATELIER_DECISION_STATE_BYTES_SECOND": str(two_file_budget),
}
paid = CountedTransport(response)
early = decide_projected(config.value, 1, growing, input_value, paid)
check(isinstance(early, decision.Pass), "T24: the first pass was refused: " + repr(early))
later = decide_projected(config.value, 2, growing, input_value, paid)
check(isinstance(later, decision.Pass), "T24: the second pass was refused: " + repr(later))
check(paid.calls == 2, "T24: the transport was called " + str(paid.calls) + " time(s)")

first_projection = early.value.projection
second_projection = later.value.projection
check(
    first_projection.record.includedFiles == (first.path,),
    "T24: the first pass included " + repr(first_projection.record.includedFiles),
)
check(
    second_projection.record.includedFiles == tuple(item.path for item in ordered),
    "T24: the second pass included " + repr(second_projection.record.includedFiles),
)
check(
    len(second_projection.record.includedFiles) > len(first_projection.record.includedFiles),
    "T24: the second pass included no more files than the first",
)
check(
    second_projection.record.includedDiffBytes > first_projection.record.includedDiffBytes,
    "T24: the second pass carried no more diff than the first",
)
check(
    len(second_projection.state.encode("utf-8"))
    > len(first_projection.state.encode("utf-8")),
    "T24: the second projection is no bigger than the first",
)
check(first_projection.record.truncated is True, "T24: the first pass was not truncated")
check(second_projection.record.truncated is False, "T24: the second pass was truncated")
check(
    early.value.evidence.passNumber == 1 and later.value.evidence.passNumber == 2,
    "T24: the passes are " + repr((early.value.evidence.passNumber, later.value.evidence.passNumber)),
)
earlier_document = early.value.evidence.as_document()
check(
    earlier_document["pass"] == 1 and later.value.evidence.as_document()["pass"] == 2,
    "T24: the evidence passes are "
    + repr((earlier_document["pass"], later.value.evidence.as_document()["pass"])),
)
print("an over-budget fixed part stops before the call, and each pass grows on its own budget")
' "$atelier_fix"

# pablo-atelier S5 run-document: one closed document per run, atomic under a lock.
# Each case drives the machine as the skill does, through its command line, and
# reads back the document it left on disk.
expect "atelier state T25: init seals the approved plan and emits the first full receipt" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


base = tempfile.mkdtemp(prefix="atelier-state-t25-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-fixture",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 5,
            "ticket": {
                "id": "T-5",
                "title": "run document",
                "objective": "close the run document",
                "testIntent": "a corrupt document is refused",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 run-document",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T25: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )

    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    document_keys = (
        "schemaVersion",
        "runId",
        "repo",
        "request",
        "requestSha256",
        "approvedPlanText",
        "approvedPlanSha256",
        "approval",
        "workspace",
        "state",
        "revision",
        "receipts",
        "attempts",
        "planDecision",
        "attempt",
        "review",
        "pendingOperation",
        "verdict",
    )
    check(
        sorted(document) == sorted(document_keys),
        "T25: the document carries " + repr(sorted(document)),
    )
    check(document["schemaVersion"] == 1, "T25: schemaVersion is " + repr(document["schemaVersion"]))
    check(document["runId"] == "run-fixture", "T25: runId is " + repr(document["runId"]))
    check(document["state"] == "initialized", "T25: state is " + repr(document["state"]))
    check(document["revision"] == 1, "T25: revision is " + repr(document["revision"]))
    check(document["request"] == manifest, "T25: the sealed request is " + repr(document["request"]))
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    check(
        document["requestSha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "T25: requestSha256 is " + repr(document["requestSha256"]),
    )
    check(
        document["approvedPlanText"] == plan_bytes.decode("utf-8"),
        "T25: the sealed plan text differs from the approved plan",
    )
    check(
        document["approvedPlanSha256"] == hashlib.sha256(plan_bytes).hexdigest(),
        "T25: approvedPlanSha256 is " + repr(document["approvedPlanSha256"]),
    )
    check(
        document["approval"] == {"approval": "approved", "approvedAt": "2026-01-01T00:00:00Z"},
        "T25: approval is " + repr(document["approval"]),
    )
    check(
        document["workspace"] == {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "T25: workspace is " + repr(document["workspace"]),
    )
    check(
        document["repo"]["name"] == "repo"
        and document["repo"]["branch"] == "run-branch"
        and document["repo"]["head"] == head,
        "T25: the measured repository is " + repr(document["repo"]),
    )
    check(
        document["attempts"] == {"implementation": 0, "repair": 0, "review": 0, "decision": 0},
        "T25: attempts are " + repr(document["attempts"]),
    )
    for key in ("planDecision", "attempt", "review", "pendingOperation", "verdict"):
        check(document[key] is None, "T25: " + key + " is " + repr(document[key]))
    check(
        len(document["receipts"]) == 1,
        "T25: the run starts with " + repr(len(document["receipts"])) + " receipts",
    )
    receipt = document["receipts"][0]
    receipt_keys = (
        "requestId",
        "payloadSha256",
        "revision",
        "from",
        "requested",
        "outcome",
        "code",
        "guard",
        "reason",
        "paths",
        "attemptRef",
        "artifactSha256",
        "createdAt",
        "decision",
        "operation",
    )
    check(
        sorted(receipt) == sorted(receipt_keys),
        "T25: the receipt carries " + repr(sorted(receipt)),
    )
    check(receipt["requestId"] == "R-1", "T25: requestId is " + repr(receipt["requestId"]))
    check(receipt["revision"] == 1, "T25: the receipt revision is " + repr(receipt["revision"]))
    check(
        receipt["from"] is None and receipt["requested"] == "init",
        "T25: the receipt asks " + repr(receipt["requested"]) + " from " + repr(receipt["from"]),
    )
    check(
        receipt["outcome"] == "advanced",
        "T25: the receipt outcome is " + repr(receipt["outcome"]),
    )
    check(receipt["paths"] == [], "T25: the receipt paths are " + repr(receipt["paths"]))
    check(
        receipt["attemptRef"] is None and receipt["operation"] is None,
        "T25: the receipt refers to "
        + repr(receipt["attemptRef"])
        + " and "
        + repr(receipt["operation"]),
    )
    for key in ("code", "guard", "decision"):
        check(
            key in receipt and receipt[key] is None,
            "T25: the failure field " + key + " is " + repr(receipt.get(key, "absent")),
        )
    for key in ("payloadSha256", "artifactSha256"):
        check(
            isinstance(receipt[key], str) and len(receipt[key]) == 64,
            "T25: " + key + " is " + repr(receipt[key]),
        )
    check(
        isinstance(receipt["createdAt"], str) and receipt["createdAt"].endswith("Z"),
        "T25: createdAt is " + repr(receipt["createdAt"]),
    )
    check(
        json.loads(output) == receipt,
        "T25: the machine printed " + repr(output) + " beside the receipt " + repr(receipt),
    )
    print("init sealed the plan and emitted the first full receipt")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T26: an identical replay is idempotent byte for byte" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


base = tempfile.mkdtemp(prefix="atelier-state-t26-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-fixture",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 5,
            "ticket": {
                "id": "T-5",
                "title": "run document",
                "objective": "close the run document",
                "testIntent": "a corrupt document is refused",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 run-document",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    init_arguments = (
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )

    first_status, first_output, first_error = machine_run(run_dir, *init_arguments)
    check(
        first_status == 0,
        "T26: the first init exited "
        + str(first_status)
        + " printing "
        + repr(first_output)
        + " and "
        + repr(first_error),
    )
    document_path = os.path.join(run_dir, "run.json")
    with open(document_path, "rb") as handle:
        before_bytes = handle.read()
    before_stat = os.stat(document_path)
    before_document = json.loads(before_bytes.decode("utf-8"))

    second_status, second_output, second_error = machine_run(run_dir, *init_arguments)
    check(
        second_status == 0,
        "T26: the replay exited "
        + str(second_status)
        + " printing "
        + repr(second_output)
        + " and "
        + repr(second_error),
    )
    with open(document_path, "rb") as handle:
        after_bytes = handle.read()
    after_stat = os.stat(document_path)
    check(after_bytes == before_bytes, "T26: the replay rewrote the document")
    check(
        (after_stat.st_ino, after_stat.st_mtime_ns) == (before_stat.st_ino, before_stat.st_mtime_ns),
        "T26: the replay replaced the document, inode "
        + str(before_stat.st_ino)
        + " became "
        + str(after_stat.st_ino),
    )
    check(
        second_output == first_output,
        "T26: the replay printed " + repr(second_output) + " beside " + repr(first_output),
    )
    after_document = json.loads(after_bytes.decode("utf-8"))
    check(after_document == before_document, "T26: the replay changed the document")
    check(after_document["revision"] == 1, "T26: the replay left revision " + repr(after_document["revision"]))
    check(
        len(after_document["receipts"]) == 1,
        "T26: the replay left " + repr(len(after_document["receipts"])) + " receipts",
    )
    check(
        after_document["attempts"]
        == before_document["attempts"]
        == {"implementation": 0, "repair": 0, "review": 0, "decision": 0},
        "T26: the replay moved the attempt counters to " + repr(after_document["attempts"]),
    )
    check(
        json.loads(second_output) == before_document["receipts"][0],
        "T26: the replay returned " + repr(second_output) + " instead of the original receipt",
    )
    print("the identical replay returned the original receipt and wrote nothing")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T27: an id conflict, a stale revision and a repair declaration, empty or not, mutate nothing" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def manifest_for(plan_bytes, head):
    return {
        "schemaVersion": 1,
        "runId": "run-fixture",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 5,
            "ticket": {
                "id": "T-5",
                "title": "run document",
                "objective": "close the run document",
                "testIntent": "a corrupt document is refused",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 run-document",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [],
    }


def refusal_code(output):
    try:
        return json.loads(output)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


base = tempfile.mkdtemp(prefix="atelier-state-t27-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        approved_bytes = handle.read()
    other_bytes = b"# Another approved plan\n\nA second plan that was approved later.\n"
    approved_plan = os.path.join(base, "plan.txt")
    other_plan = os.path.join(base, "plan-other.txt")
    for path, content in ((approved_plan, approved_bytes), (other_plan, other_bytes)):
        with open(path, "wb") as handle:
            handle.write(content)
    approved_request = os.path.join(base, "request.json")
    other_request = os.path.join(base, "request-other.json")
    write_json(approved_request, manifest_for(approved_bytes, head))
    write_json(other_request, manifest_for(other_bytes, head))
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    document_path = os.path.join(run_dir, "run.json")

    first_status, first_output, first_error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        approved_request,
        "--plan",
        approved_plan,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        first_status == 0,
        "T27: the first init exited "
        + str(first_status)
        + " printing "
        + repr(first_output)
        + " and "
        + repr(first_error),
    )
    with open(document_path, "rb") as handle:
        committed_bytes = handle.read()
    committed = json.loads(committed_bytes.decode("utf-8"))

    conflict_status, conflict_output, conflict_error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        other_request,
        "--plan",
        other_plan,
        "--request-id",
        "R-1",
        "--expected-revision",
        "1",
    )
    check(
        conflict_status == 2,
        "T27: the reused id exited "
        + str(conflict_status)
        + " printing "
        + repr(conflict_output)
        + " and "
        + repr(conflict_error),
    )
    check(
        refusal_code(conflict_output) == "REQUEST_ID_CONFLICT",
        "T27: the reused id reported " + repr(conflict_output),
    )
    with open(document_path, "rb") as handle:
        after_conflict = handle.read()
    check(after_conflict == committed_bytes, "T27: the reused id mutated the document")

    stale_status, stale_output, stale_error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        approved_request,
        "--plan",
        approved_plan,
        "--request-id",
        "R-2",
        "--expected-revision",
        "0",
    )
    check(
        stale_status == 2,
        "T27: the stale revision exited "
        + str(stale_status)
        + " printing "
        + repr(stale_output)
        + " and "
        + repr(stale_error),
    )
    check(
        refusal_code(stale_output) == "REVISION_CONFLICT",
        "T27: the stale revision reported " + repr(stale_output),
    )
    with open(document_path, "rb") as handle:
        after_stale = handle.read()
    check(after_stale == committed_bytes, "T27: the stale revision mutated the document")
    check(
        json.loads(after_stale.decode("utf-8"))["requestSha256"] == committed["requestSha256"]
        and json.loads(after_stale.decode("utf-8"))["approvedPlanSha256"]
        == committed["approvedPlanSha256"],
        "T27: a refused request changed the sealed hashes",
    )
    check(
        json.loads(after_stale.decode("utf-8"))["revision"] == 1
        and len(json.loads(after_stale.decode("utf-8"))["receipts"]) == 1,
        "T27: the refused requests moved the revision",
    )
    declaring_request = os.path.join(base, "request-declaring.json")
    declaring = manifest_for(approved_bytes, head)
    declaring["resolvedFindings"] = [{"round": 1, "id": "H1"}]
    write_json(declaring_request, declaring)
    declaring_status, declaring_output, declaring_error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        declaring_request,
        "--plan",
        approved_plan,
        "--request-id",
        "R-3",
        "--expected-revision",
        "1",
    )
    check(
        declaring_status == 2,
        "T27: the repair declaration exited "
        + str(declaring_status)
        + " printing "
        + repr(declaring_output)
        + " and "
        + repr(declaring_error),
    )
    check(
        refusal_code(declaring_output) == "TICKET_INVALID",
        "T27: the repair declaration reported " + repr(declaring_output),
    )
    with open(document_path, "rb") as handle:
        after_declaring = handle.read()
    check(after_declaring == committed_bytes, "T27: the repair declaration mutated the document")
    empty_request = os.path.join(base, "request-empty.json")
    empty = manifest_for(approved_bytes, head)
    empty["resolvedFindings"] = []
    write_json(empty_request, empty)
    empty_run = os.path.join(base, "run-empty")
    os.makedirs(empty_run)
    empty_status, empty_output, empty_error = machine_run(
        empty_run,
        "init",
        "--repo",
        repo,
        "--request",
        empty_request,
        "--plan",
        approved_plan,
        "--request-id",
        "R-4",
        "--expected-revision",
        "0",
    )
    check(
        empty_status == 2,
        "T27: the empty repair declaration exited "
        + str(empty_status)
        + " printing "
        + repr(empty_output)
        + " and "
        + repr(empty_error),
    )
    check(
        refusal_code(empty_output) == "TICKET_INVALID",
        "T27: the empty repair declaration reported " + repr(empty_output),
    )
    check(
        os.listdir(empty_run) == [],
        "T27: the empty repair declaration sealed " + repr(os.listdir(empty_run)),
    )
    print("a reused id, a stale revision and a repair declaration, empty or not, were refused without sealing a document")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T28: a second writer is refused while the lock is taken" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def refusal_code(output):
    try:
        return json.loads(output)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


base = tempfile.mkdtemp(prefix="atelier-state-t28-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-fixture",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 5,
            "ticket": {
                "id": "T-5",
                "title": "run document",
                "objective": "close the run document",
                "testIntent": "a corrupt document is refused",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 run-document",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    init_arguments = (
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )

    lock_path = os.path.join(run_dir, "run.lock")
    with open(lock_path, "w", encoding="utf-8") as handle:
        handle.write("another writer\n")
    busy_status, busy_output, busy_error = machine_run(run_dir, *init_arguments)
    check(
        busy_status == 2,
        "T28: the second writer exited "
        + str(busy_status)
        + " printing "
        + repr(busy_output)
        + " and "
        + repr(busy_error),
    )
    check(
        refusal_code(busy_output) == "RUN_BUSY",
        "T28: the second writer reported " + repr(busy_output),
    )
    check(
        not os.path.exists(os.path.join(run_dir, "run.json")),
        "T28: the second writer committed a document while the lock was taken",
    )
    check(
        os.path.exists(lock_path),
        "T28: the second writer removed a lock it never took",
    )
    check(
        sorted(os.listdir(run_dir)) == ["run.lock"],
        "T28: the run directory holds " + repr(sorted(os.listdir(run_dir))),
    )

    os.unlink(lock_path)
    free_status, free_output, free_error = machine_run(run_dir, *init_arguments)
    check(
        free_status == 0,
        "T28: the same mutation with the lock free exited "
        + str(free_status)
        + " printing "
        + repr(free_output)
        + " and "
        + repr(free_error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    check(document["revision"] == 1, "T28: the released lock left revision " + repr(document["revision"]))
    check(
        sorted(os.listdir(run_dir)) == ["config.json", "run.json"],
        "T28: the released lock left " + repr(sorted(os.listdir(run_dir))),
    )
    print("the taken lock refused the writer, and the free lock let the same mutation through")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T29: a corrupt state is refused and never repaired" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def refusal_code(output):
    try:
        return json.loads(output)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


base = tempfile.mkdtemp(prefix="atelier-state-t29-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-fixture",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 5,
            "ticket": {
                "id": "T-5",
                "title": "run document",
                "objective": "close the run document",
                "testIntent": "a corrupt document is refused",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 run-document",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    document_path = os.path.join(run_dir, "run.json")

    init_status, init_output, init_error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        init_status == 0,
        "T29: init exited "
        + str(init_status)
        + " printing "
        + repr(init_output)
        + " and "
        + repr(init_error),
    )
    with open(document_path, "rb") as handle:
        healthy_bytes = handle.read()
    healthy = json.loads(healthy_bytes.decode("utf-8"))

    status, status_output, status_error = machine_run(run_dir, "status", "--json")
    check(
        status == 0,
        "T29: status of the healthy document exited "
        + str(status)
        + " printing "
        + repr(status_output)
        + " and "
        + repr(status_error),
    )
    check(
        json.loads(status_output) == healthy,
        "T29: status printed " + repr(status_output) + " for the healthy document",
    )
    summary_status, summary_output, summary_error = machine_run(run_dir, "status")
    check(
        summary_status == 0 and summary_output.strip() != "",
        "T29: the plain status exited "
        + str(summary_status)
        + " printing "
        + repr(summary_output)
        + " and "
        + repr(summary_error),
    )

    first_receipt = healthy["receipts"][0]
    unmonotonic = dict(healthy)
    unmonotonic["receipts"] = [
        first_receipt,
        dict(first_receipt, revision=3, requestId="R-2"),
        dict(first_receipt, revision=2, requestId="R-3"),
    ]
    unmonotonic["revision"] = 2
    corruptions = (
        ("malformed JSON", b"{ this is not json\n"),
        ("unknown key", (json.dumps(dict(healthy, supervisor="nobody"), indent=2) + "\n").encode("utf-8")),
        ("bad request hash", (json.dumps(dict(healthy, requestSha256="0" * 64), indent=2) + "\n").encode("utf-8")),
        ("non-monotonic receipts", (json.dumps(unmonotonic, indent=2) + "\n").encode("utf-8")),
    )
    for label, corrupt in corruptions:
        with open(document_path, "wb") as handle:
            handle.write(corrupt)
        status, output, error = machine_run(run_dir, "status", "--json")
        check(
            status == 2,
            "T29: "
            + label
            + " exited "
            + str(status)
            + " printing "
            + repr(output)
            + " and "
            + repr(error),
        )
        check(
            refusal_code(output) == "STORE_INCONSISTENT",
            "T29: " + label + " reported " + repr(output),
        )
        with open(document_path, "rb") as handle:
            after = handle.read()
        check(
            after == corrupt,
            "T29: " + label + " was rewritten instead of refused",
        )
        check(
            sorted(os.listdir(run_dir)) == ["config.json", "run.json"],
            "T29: " + label + " left " + repr(sorted(os.listdir(run_dir))),
        )
    print("four corrupt documents were refused and left byte for byte as they were found")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T30: a domain rejection registers a receipt and keeps the phase" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


red_check = {"argv": ["python3", "-c", "raise SystemExit(1)"], "cwd": ".", "timeoutMs": 30000}

base = tempfile.mkdtemp(prefix="atelier-state-t30-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-fixture",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": red_check,
        },
        "step": {
            "number": 5,
            "ticket": {
                "id": "T-5",
                "title": "run document",
                "objective": "close the run document",
                "testIntent": "a corrupt document is refused",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": red_check,
            },
            "dispatch": "mode: tdd",
            "seam": "S5 run-document",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)
    document_path = os.path.join(run_dir, "run.json")

    init_status, init_output, init_error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        init_status == 0,
        "T30: init exited "
        + str(init_status)
        + " printing "
        + repr(init_output)
        + " and "
        + repr(init_error),
    )

    baseline_status, baseline_output, baseline_error = machine_run(
        run_dir, "baseline", "--request-id", "B-1", "--expected-revision", "1"
    )
    check(
        baseline_status == 1,
        "T30: the red baseline exited "
        + str(baseline_status)
        + " printing "
        + repr(baseline_output)
        + " and "
        + repr(baseline_error),
    )
    receipt = json.loads(baseline_output)
    check(
        receipt["code"] == "BASELINE_FAILED",
        "T30: the rejection carries " + repr(receipt["code"]),
    )
    check(
        receipt["outcome"] == "rejected",
        "T30: the rejection outcome is " + repr(receipt["outcome"]),
    )
    check(
        receipt["guard"] is not None and receipt["guard"]["status"] == "failed",
        "T30: the rejection guard is " + repr(receipt["guard"]),
    )

    with open(document_path, "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    check(document["revision"] == 2, "T30: the rejection left revision " + repr(document["revision"]))
    check(document["state"] == "initialized", "T30: the rejection left state " + repr(document["state"]))
    check(
        len(document["receipts"]) == 2,
        "T30: the document holds " + repr(len(document["receipts"])) + " receipts",
    )
    check(
        document["receipts"][-1] == receipt,
        "T30: the committed receipt is " + repr(document["receipts"][-1]) + " beside " + repr(receipt),
    )
    check(
        document["receipts"][-1]["from"] == "initialized",
        "T30: the rejection came from " + repr(document["receipts"][-1]["from"]),
    )
    check(
        document["attempts"] == {"implementation": 0, "repair": 0, "review": 0, "decision": 0},
        "T30: the rejection moved the counters to " + repr(document["attempts"]),
    )
    check(document["verdict"] is None, "T30: the rejection set the verdict " + repr(document["verdict"]))
    check(
        sorted(os.listdir(run_dir)) == ["config.json", "run.json"],
        "T30: the rejection left " + repr(sorted(os.listdir(run_dir))),
    )
    print("the red baseline committed a rejection receipt and stayed in the phase")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S6 workflow-transitions: the pure transitions of one run.
# Each case drives the machine as the skill does, through its command line, and
# reads back the document and the receipts it left on disk. The prelude below is
# shared by the nine cases: one run at a time, its repository under a temporary
# directory the case removes when it ends.
atelier_workflow_python='
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(("git",) + args, cwd=directory, capture_output=True, text=True, check=True)
    return completed.stdout.strip()


def git_raw(directory, *args):
    completed = subprocess.run(("git",) + args, cwd=directory, capture_output=True, text=True, check=True)
    return completed.stdout


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_json(path):
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def document_of(run):
    return read_json(os.path.join(run, "run.json"))


def revision_of(run):
    return document_of(run)["revision"]


def call(run, *args):
    completed = subprocess.run((sys.executable, machine, run) + tuple(args), capture_output=True, text=True)
    return completed.returncode, completed.stdout, completed.stderr


def change(run, command, *args, request_id):
    return call(run, command, *args, "--request-id", request_id, "--expected-revision", str(revision_of(run)))


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def request_document(plan_sha256, head, check_argv, allowed, area, questions, dispatch, seam, run_id):
    return {
        "schemaVersion": 1,
        "runId": run_id,
        "approvedPlan": {
            "sha256": plan_sha256,
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": list(area),
            "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-1",
                "title": "workflow transitions",
                "objective": "close the workflow transitions",
                "testIntent": "a red guard stops the review",
                "allowedPaths": list(allowed),
                "contextPaths": [],
                "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": dispatch,
            "seam": seam,
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": list(questions),
        "operations": [],
    }


def open_run(base, check_argv=("python3", "-V"), allowed=("src",), area=("src",), questions=()):
    """A repository on its run branch, its approved request and revision 1."""
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = read_bytes(os.path.join(fixtures, "plan.txt"))
    plan_path = os.path.join(base, "approved-plan.md")
    with open(plan_path, "wb") as handle:
        handle.write(plan)
    manifest = request_document(
        hashlib.sha256(plan).hexdigest(),
        head,
        check_argv,
        allowed,
        area,
        questions,
        "mode: tdd",
        "S6 workflow-transitions",
        "run-workflow",
    )
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run = os.path.join(base, "run")
    os.makedirs(run)
    status, output, error = call(
        run,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "the fixture run could not be opened: " + str(status) + " " + repr(output) + " " + repr(error),
    )
    return {
        "base": base,
        "repo": repo,
        "run": run,
        "head": head,
        "request": manifest,
        "plan": plan_path,
        "dispatch": manifest["step"]["dispatch"],
    }


def baseline_of(ctx, request_id="B-1"):
    return change(ctx["run"], "baseline", request_id=request_id)


def implementation(ctx, report="workflow-report-done.md"):
    """Open and seal the approved step, record its report, pass the guards and commit it."""
    status, output, error = change(ctx["run"], "implement-start", request_id="I-1")
    check(status == 0, "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "implement-record", "--report", os.path.join(fixtures, report), request_id="I-2"
    )
    check(status == 0, "implement-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    status, output, error = change(ctx["run"], "guard", "--scope", "attempt", request_id="G-1")
    check(status == 0, "guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    return commit(ctx["repo"], "implement the step")


def review_work(ctx, round_number, items, head=None, base=None):
    """The work dir one code-review round leaves, from the real diff and one items fixture."""
    head = head or git(ctx["repo"], "rev-parse", "HEAD")
    base = base or ctx["head"]
    slug = "repo-" + base + ".." + head
    work = os.path.join(ctx["run"], "review", slug + "-r" + str(round_number) + ".work")
    os.makedirs(work, exist_ok=True)
    patch = git_raw(
        ctx["repo"], "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", base + ".." + head
    )
    with open(os.path.join(work, "diff.patch"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(patch)
    write_json(
        os.path.join(work, "items.json"),
        items if isinstance(items, dict) else read_json(os.path.join(fixtures, items)),
    )
    write_json(
        os.path.join(work, "manifest.json"),
        {
            "schema": "pablo-code-review/manifest/v1",
            "target": {"kind": "range", "text": base + ".." + head, "repo": "repo"},
            "slug": slug,
            "round": round_number,
            "head_sha": head,
            "worktree_head": head,
            "diff": "diff.patch",
            "files": [],
            "prior": [],
        },
    )
    return work


def confirming(items, rows):
    """The item list of a fixture with the confirmation rows a delta round answers with."""
    document = read_json(os.path.join(fixtures, items))
    document["confirmations"] = rows
    return document


def confirmation_row(finding, status="resolved", reason="the repair changed it"):
    """One confirmation row answering a finding the previous round left blocking."""
    return dict(finding, status=status, reason=reason)


def review_ready(base, items="workflow-items-clean.json"):
    """A run whose first review is open at the committed implementation."""
    ctx = open_run(base)
    status, output, error = baseline_of(ctx)
    check(status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    ctx["commit"] = implementation(ctx)
    status, output, error = change(ctx["run"], "review-start", request_id="V-1")
    check(status == 0, "review-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    ctx["items"] = items
    return ctx


def repair_manifest(ctx, path, plan_fixture="workflow-repair-plan.md", allowed=("src",), check_argv=("python3", "-V"), dispatch="mode: tdd", number=1, resolved=None):
    """A repair manifest of the shape the run request has, based on the head the repair starts from."""
    plan = read_bytes(os.path.join(fixtures, plan_fixture))
    document = request_document(
        hashlib.sha256(plan).hexdigest(),
        git(ctx["repo"], "rev-parse", "HEAD"),
        check_argv,
        allowed,
        ("src",),
        (),
        dispatch,
        "S6 workflow-transitions",
        "run-workflow",
    )
    document["step"]["number"] = number
    if resolved is None:
        sealed = document_of(ctx["run"])["review"] or {}
        resolved = [
            {"round": finding["round"], "id": finding["id"]}
            for finding in sealed.get("findings") or []
        ]
    document["resolvedFindings"] = resolved
    write_json(path, document)
    return path


def repair_reports(base, count=1, name="workflow-report-done.md"):
    """A reports dir holding exactly `count` copies of one S7 report."""
    directory = os.path.join(base, "reports-" + str(count))
    os.makedirs(directory, exist_ok=True)
    for index in range(count):
        shutil.copyfile(
            os.path.join(fixtures, name), os.path.join(directory, "report-" + str(index) + ".md")
        )
    return directory


def repair_cycle(ctx, base, round_number, block=True):
    """One repair cycle: open, seal the plan, record the report, pass the guards and commit."""
    status, output, error = change(ctx["run"], "repair-open", request_id="P-" + str(round_number))
    check(status == 0, "repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    manifest = repair_manifest(ctx, os.path.join(base, "repair-manifest-" + str(round_number) + ".json"))
    status, output, error = change(
        ctx["run"],
        "repair-start",
        "--plan",
        os.path.join(fixtures, "workflow-repair-plan.md"),
        "--manifest",
        manifest,
        request_id="Q-" + str(round_number),
    )
    check(status == 0, "repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "repair-record", "--reports", repair_reports(base), request_id="X-" + str(round_number)
    )
    check(status == 0, "repair-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return " + str(10 + round_number) + "\n")
    status, output, error = change(ctx["run"], "guard", "--scope", "attempt", request_id="H-" + str(round_number))
    check(status == 0, "the repair guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    return commit(ctx["repo"], "repair the step " + str(round_number))
'

expect "atelier workflow T31: the implementation is dispatched after its opening transition and a closed report replays" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t31-")
try:
    ctx = open_run(base)
    status, output, error = baseline_of(ctx)
    check(status == 0, "T31: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["state"] == "baselined", "T31: the green baseline left " + repr(document["state"]))
    check(
        document["receipts"][-1]["outcome"] == "advanced" and document["receipts"][-1]["code"] is None,
        "T31: the green baseline receipt is " + repr(document["receipts"][-1]),
    )

    # An initialization alone dispatches nothing: the opening transition comes first.
    alone = open_run(os.path.join(base, "alone"))
    status, output, error = change(alone["run"], "implement-start", request_id="I-1")
    check(status == 1, "T31: the dispatch before its transition exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "INVALID_TRANSITION",
        "T31: the early dispatch carries " + repr(json.loads(output)["code"]),
    )
    alone_document = document_of(alone["run"])
    check(
        alone_document["state"] == "initialized" and alone_document["attempts"]["implementation"] == 0,
        "T31: the early dispatch left " + repr(alone_document["state"]) + " and " + repr(alone_document["attempts"]),
    )
    check(alone_document["attempt"] is None, "T31: the early dispatch sealed " + repr(alone_document["attempt"]))

    # The opening transition prints the approved dispatch and seals its hash.
    status, output, error = change(ctx["run"], "implement-start", request_id="I-1")
    check(status == 0, "T31: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(output == ctx["dispatch"], "T31: implement-start printed " + repr(output))
    document = document_of(ctx["run"])
    check(document["state"] == "implementation-open", "T31: the opening left " + repr(document["state"]))
    check(
        document["attempts"] == {"implementation": 1, "repair": 0, "review": 0, "decision": 0},
        "T31: the opening moved the counters to " + repr(document["attempts"]),
    )
    attempt = document["attempt"]
    check(attempt["kind"] == "implementation" and attempt["number"] == 1, "T31: the attempt is " + repr(attempt))
    check(attempt["baseHead"] == ctx["head"], "T31: the attempt base is " + repr(attempt["baseHead"]))
    check(
        attempt["dispatchSha256"] == hashlib.sha256(ctx["dispatch"].encode("utf-8")).hexdigest(),
        "T31: the sealed dispatch hash is " + repr(attempt["dispatchSha256"]),
    )
    check(attempt["seam"] == "S6 workflow-transitions", "T31: the sealed seam is " + repr(attempt["seam"]))
    check(attempt["reportSha256s"] == [], "T31: the opening sealed " + repr(attempt["reportSha256s"]))
    check(attempt["commitReceipt"] is None, "T31: the opening registered " + repr(attempt["commitReceipt"]))
    check(
        document["receipts"][-1]["attemptRef"] == {"kind": "implementation", "attempt": 1},
        "T31: the opening receipt refers to " + repr(document["receipts"][-1]["attemptRef"]),
    )

    # A report without its four sections seals nothing.
    status, output, error = change(
        ctx["run"],
        "implement-record",
        "--report",
        os.path.join(fixtures, "workflow-report-partial.md"),
        request_id="I-2",
    )
    check(status == 1, "T31: the partial report exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "TICKET_INVALID",
        "T31: the partial report carries " + repr(json.loads(output)["code"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "implementation-open", "T31: the partial report left " + repr(document["state"]))
    check(document["attempt"]["reportSha256s"] == [], "T31: the partial report sealed " + repr(document["attempt"]))

    # A closed report is sealed once, with the hash of its bytes.
    report_path = os.path.join(fixtures, "workflow-report-done.md")
    status, output, error = change(ctx["run"], "implement-record", "--report", report_path, request_id="I-3")
    check(status == 0, "T31: implement-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["state"] == "implementation-recorded", "T31: the record left " + repr(document["state"]))
    check(
        document["attempt"]["reportSha256s"] == [hashlib.sha256(read_bytes(report_path)).hexdigest()],
        "T31: the sealed reports are " + repr(document["attempt"]["reportSha256s"]),
    )
    sealed_receipt = json.loads(output)
    check(
        document["receipts"][-1] == sealed_receipt,
        "T31: the committed receipt is " + repr(document["receipts"][-1]) + " beside " + repr(sealed_receipt),
    )
    sealed_document = read_bytes(os.path.join(ctx["run"], "run.json"))

    # The replay returns what was sealed and leaves the document byte for byte.
    status, output, error = call(
        ctx["run"], "implement-record", "--report", report_path, "--request-id", "I-3", "--expected-revision", "3"
    )
    check(status == 0, "T31: the record replay exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(json.loads(output) == sealed_receipt, "T31: the record replay printed " + repr(output))
    check(
        read_bytes(os.path.join(ctx["run"], "run.json")) == sealed_document,
        "T31: the record replay changed the document",
    )
    status, output, error = call(ctx["run"], "implement-start", "--request-id", "I-1", "--expected-revision", "2")
    check(status == 0, "T31: the opening replay exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(output == ctx["dispatch"], "T31: the opening replay printed " + repr(output))
    check(
        read_bytes(os.path.join(ctx["run"], "run.json")) == sealed_document,
        "T31: the opening replay changed the document",
    )
    document = document_of(ctx["run"])
    check(
        document["attempts"]["implementation"] == 1 and document["revision"] == 5,
        "T31: the replays left " + repr(document["attempts"]) + " at revision " + repr(document["revision"]),
    )
    print("the opening sealed the dispatch, the closed report was sealed once and both replays reproduced the document")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T32: a failed implementation guard stops the review and no stored allow overrides it" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t32-")
try:
    check_argv = ("python3", "-c", "import os, sys; sys.exit(1 if os.path.exists(\"src/red.txt\") else 0)")
    ctx = open_run(base, check_argv=check_argv)
    status, output, error = baseline_of(ctx)
    check(status == 0, "T32: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "implement-start", request_id="I-1")
    check(status == 0, "T32: implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "implement-record", "--report", os.path.join(fixtures, "workflow-report-done.md"), request_id="I-2"
    )
    check(status == 0, "T32: implement-record exited " + str(status) + ": " + repr(output) + " " + repr(error))

    # A decision that allowed the operation is stored before the guard measures the attempt.
    stored_allow = {
        "kind": "commit",
        "status": "allowed",
        "decision": {"source": "response-file", "pass": 1, "labels": {"commit": "allow"}},
    }
    document = document_of(ctx["run"])
    document["pendingOperation"] = stored_allow
    write_json(os.path.join(ctx["run"], "run.json"), document)

    # A path outside the approved step wins, whatever the stored allow says.
    with open(os.path.join(ctx["repo"], "docs-outside.md"), "w", encoding="utf-8") as handle:
        handle.write("outside the approved step\n")
    status, output, error = change(ctx["run"], "guard", "--scope", "attempt", request_id="G-1")
    check(status == 1, "T32: the out-of-scope guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["code"] == "DIFF_OUTSIDE_PATHS", "T32: the out-of-scope guard carries " + repr(receipt["code"]))
    check(
        receipt["paths"] == ["docs-outside.md"],
        "T32: the out-of-scope guard blames " + repr(receipt["paths"]),
    )
    check(
        receipt["guard"]["status"] == "failed",
        "T32: the out-of-scope guard is " + repr(receipt["guard"]),
    )
    check(
        any("docs-outside.md" in entry["detail"] for entry in receipt["guard"]["checks"]),
        "T32: the guard receipt names no file: " + repr(receipt["guard"]),
    )
    check(receipt["operation"] is None, "T32: the guard receipt carries " + repr(receipt["operation"]))
    document = document_of(ctx["run"])
    check(
        document["state"] == "implementation-recorded",
        "T32: the failed guard left " + repr(document["state"]),
    )
    check(document["review"] is None, "T32: the failed guard sealed a review: " + repr(document["review"]))
    check(
        document["pendingOperation"] == stored_allow,
        "T32: the failed guard changed the stored decision to " + repr(document["pendingOperation"]),
    )
    check(
        git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"],
        "T32: the failed guard moved HEAD to " + repr(git(ctx["repo"], "rev-parse", "HEAD")),
    )

    # The review cannot open over a failed guard.
    status, output, error = change(ctx["run"], "review-start", request_id="V-1")
    check(status == 1, "T32: the review over a failed guard exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "INVALID_TRANSITION",
        "T32: the review over a failed guard carries " + repr(json.loads(output)["code"]),
    )
    document = document_of(ctx["run"])
    check(
        document["state"] == "implementation-recorded" and document["review"] is None,
        "T32: the review over a failed guard left " + repr(document["state"]) + " and " + repr(document["review"]),
    )
    check(
        document["attempts"] == {"implementation": 1, "repair": 0, "review": 0, "decision": 0},
        "T32: the review over a failed guard moved the counters to " + repr(document["attempts"]),
    )

    # A red check wins the same way, with the stored allow still in place.
    os.unlink(os.path.join(ctx["repo"], "docs-outside.md"))
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "red.txt"), "w", encoding="utf-8") as handle:
        handle.write("the approved check is red over this file\n")
    status, output, error = change(ctx["run"], "guard", "--scope", "attempt", request_id="G-2")
    check(status == 1, "T32: the red check guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["code"] == "CHECK_FAILED", "T32: the red check guard carries " + repr(receipt["code"]))
    document = document_of(ctx["run"])
    check(
        document["state"] == "implementation-recorded",
        "T32: the red check guard left " + repr(document["state"]),
    )
    check(
        document["pendingOperation"] == stored_allow and document["review"] is None,
        "T32: the red check guard changed " + repr(document["pendingOperation"]) + " or " + repr(document["review"]),
    )
    check(
        git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"] and os.path.exists(os.path.join(ctx["repo"], "notes.txt")),
        "T32: the red check guard ran an operation: HEAD is " + repr(git(ctx["repo"], "rev-parse", "HEAD")),
    )
    print("a failed guard names its code, keeps the phase and no stored allow opens the review")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T33: a fresh PASS review without a blocking severity leaves the review clean" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t33-")
try:
    ctx = review_ready(base)
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T33: the opening left " + repr(document["state"]))
    review = document["review"]
    check(review["head"] == ctx["commit"], "T33: the sealed head is " + repr(review["head"]))
    check(
        review["objective"] == ctx["head"] + ".." + ctx["commit"],
        "T33: the sealed objective is " + repr(review["objective"]),
    )
    check(review["round"] == 1, "T33: the sealed round is " + repr(review["round"]))
    check(
        review["outDir"] == os.path.join(os.path.realpath(ctx["run"]), "review"),
        "T33: the sealed output directory is " + repr(review["outDir"]),
    )
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T33: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(
        receipt["outcome"] == "advanced" and receipt["code"] is None,
        "T33: the clean review receipt is " + repr(receipt),
    )
    check(
        receipt["guard"]["name"] == "review-gate" and receipt["guard"]["status"] == "passed",
        "T33: the clean review guard is " + repr(receipt["guard"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-clean", "T33: the clean review left " + repr(document["state"]))
    check(document["review"]["verdict"] == "PASS", "T33: the review verdict is " + repr(document["review"]["verdict"]))
    check(document["review"]["gate"] == "clean", "T33: the review gate is " + repr(document["review"]["gate"]))
    check(
        document["review"]["workDir"] == os.path.realpath(work),
        "T33: the sealed work dir is " + repr(document["review"]["workDir"]),
    )
    check(
        document["review"]["itemsSha256"] == hashlib.sha256(read_bytes(os.path.join(work, "items.json"))).hexdigest(),
        "T33: the sealed items hash is " + repr(document["review"]["itemsSha256"]),
    )
    check(
        document["review"]["counts"] == {name: 0 for name in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "GAP", "QUESTION", "FYI")},
        "T33: the review counts are " + repr(document["review"]["counts"]),
    )
    check(
        document["attempts"] == {"implementation": 1, "repair": 0, "review": 1, "decision": 0},
        "T33: the clean review moved the counters to " + repr(document["attempts"]),
    )
    check(document["verdict"] is None, "T33: the clean review closed the run as " + repr(document["verdict"]))
    print("a fresh PASS review with no blocking severity closed clean and sealed its items")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T34: a MEDIUM item blocks even though the review verdict is PASS" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t34-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T34: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["code"] is None, "T34: the blocking review receipt carries " + repr(receipt["code"]))
    check(
        receipt["guard"]["status"] == "failed" and receipt["guard"]["name"] == "review-gate",
        "T34: the gate guard is " + repr(receipt["guard"]),
    )
    check(
        any(entry["name"] == "medium-count" and entry["status"] == "failed" for entry in receipt["guard"]["checks"]),
        "T34: the gate names no MEDIUM count: " + repr(receipt["guard"]),
    )
    check(
        any(entry["name"] == "verdict" and entry["status"] == "passed" for entry in receipt["guard"]["checks"]),
        "T34: the gate did not read the PASS verdict: " + repr(receipt["guard"]),
    )
    check(receipt["paths"] == ["src/example.py"], "T34: the blocking review blames " + repr(receipt["paths"]))
    document = document_of(ctx["run"])
    check(document["state"] == "review-recorded", "T34: the blocking review left " + repr(document["state"]))
    check(document["review"]["verdict"] == "PASS", "T34: the recorded verdict is " + repr(document["review"]["verdict"]))
    check(document["review"]["gate"] == "blocked", "T34: the recorded gate is " + repr(document["review"]["gate"]))
    check(
        document["review"]["counts"]["MEDIUM"] == 1,
        "T34: the recorded counts are " + repr(document["review"]["counts"]),
    )
    check(
        document["attempts"]["repair"] == 0,
        "T34: the blocking review moved the repair counter to " + repr(document["attempts"]["repair"]),
    )
    print("a MEDIUM item blocked a PASS review and the repair is required")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T35: BLOCK, HIGH and a gating agent verdict block, and a stale head or target is refused" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t35-")
try:
    for name in ("workflow-items-block.json", "workflow-items-high.json", "workflow-items-agent-gated.json"):
        ctx = review_ready(os.path.join(base, name), items=name)
        work = review_work(ctx, 1, name)
        status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
        check(
            status == 0,
            "T35: " + name + " exited " + str(status) + ": " + repr(output) + " " + repr(error),
        )
        document = document_of(ctx["run"])
        check(
            document["state"] == "review-recorded",
            "T35: " + name + " left " + repr(document["state"]),
        )
        check(
            document["review"]["gate"] == "blocked",
            "T35: " + name + " recorded the gate " + repr(document["review"]["gate"]),
        )

    gated = document_of(os.path.join(base, "workflow-items-agent-gated.json", "run"))
    check(
        gated["review"]["verdict"] == "PASS" and gated["review"]["gate"] == "blocked",
        "T35: the gating agent left " + repr(gated["review"]) ,
    )
    check(
        gated["receipts"][-1]["guard"]["status"] == "failed"
        and any(
            entry["name"] == "agent-verdicts" and entry["status"] == "failed"
            for entry in gated["receipts"][-1]["guard"]["checks"]
        ),
        "T35: the gating agent receipt is " + repr(gated["receipts"][-1]["guard"]),
    )

    # A manifest of another head is never clean.
    stale = review_ready(os.path.join(base, "stale-head"))
    work = review_work(stale, 1, stale["items"], head=stale["head"])
    status, output, error = change(stale["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 1, "T35: the stale head exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "REVIEW_BLOCKED",
        "T35: the stale head carries " + repr(json.loads(output)["code"]),
    )
    document = document_of(stale["run"])
    check(
        document["state"] == "review-open" and document["review"]["verdict"] is None,
        "T35: the stale head left " + repr(document["state"]) + " and " + repr(document["review"]),
    )
    check(
        document["review"]["gate"] is None,
        "T35: the stale head recorded the gate " + repr(document["review"]["gate"]),
    )

    # A manifest of the sealed head and the sealed diff over another target is not the
    # sealed review either.
    foreign = review_ready(os.path.join(base, "stale-target"))
    work = review_work(foreign, 1, foreign["items"])
    sealed = document_of(foreign["run"])["review"]
    manifest = read_json(os.path.join(work, "manifest.json"))
    check(
        manifest["head_sha"] == sealed["head"],
        "T35: the stale target fixture sealed the head " + repr(manifest["head_sha"]),
    )
    check(
        manifest["target"]["text"] == sealed["objective"],
        "T35: the stale target fixture sealed " + repr(manifest["target"]["text"]),
    )
    manifest["target"]["text"] = "another-range.." + manifest["head_sha"]
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(foreign["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 1, "T35: the stale target exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "REVIEW_BLOCKED",
        "T35: the stale target carries " + repr(json.loads(output)["code"]),
    )
    document = document_of(foreign["run"])
    check(
        document["state"] == "review-open" and document["review"]["gate"] is None,
        "T35: the stale target left " + repr(document["state"]) + " and " + repr(document["review"]),
    )

    # A manifest whose target is not a record is refused, not read.
    malformed = review_ready(os.path.join(base, "malformed-target"))
    work = review_work(malformed, 1, malformed["items"])
    manifest = read_json(os.path.join(work, "manifest.json"))
    manifest["target"] = manifest["target"]["text"]
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(malformed["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 1, "T35: the malformed target exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "REVIEW_BLOCKED",
        "T35: the malformed target carries " + repr(json.loads(output)["code"]),
    )
    check("Traceback" not in error, "T35: the malformed target raised " + repr(error))
    check(
        document_of(malformed["run"])["state"] == "review-open",
        "T35: the malformed target left " + repr(document_of(malformed["run"])["state"]),
    )

    # A fresh round whose real diff is the diff of the sealed range, and only the head it
    # names is another one: the head comparison alone has to refuse it.
    oldhead = review_ready(os.path.join(base, "old-head"), items="workflow-items-clean.json")
    work = review_work(oldhead, 1, oldhead["items"])
    sealed = document_of(oldhead["run"])["review"]
    manifest = read_json(os.path.join(work, "manifest.json"))
    check(
        manifest["head_sha"] == sealed["head"],
        "T35: the old head fixture sealed the head " + repr(manifest["head_sha"]),
    )
    manifest["head_sha"] = oldhead["head"]
    check(manifest["head_sha"] != sealed["head"], "T35: the old head names the sealed head")
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(oldhead["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 1, "T35: the old head alone exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(
        json.loads(output)["code"] == "REVIEW_BLOCKED",
        "T35: the old head alone carries " + repr(json.loads(output)["code"]),
    )
    document = document_of(oldhead["run"])
    check(
        document["state"] == "review-open" and document["review"]["gate"] is None,
        "T35: the old head alone left " + repr(document["state"]) + " and " + repr(document["review"]),
    )
    check(
        document["review"]["verdict"] is None and document["attempts"]["review"] == 1,
        "T35: the old head alone recorded " + repr(document["review"]["verdict"]) + " and " + repr(document["attempts"]),
    )
    print("every blocking severity, a gating agent verdict, a stale head, a stale target, a malformed target and a review of another head were refused or blocked")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T36: two repairs get a new verdict each and a third cycle never opens" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t36-")
try:
    ctx = open_run(base)
    status, output, error = baseline_of(ctx)
    check(status == 0, "T36: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    commits = [implementation(ctx)]
    status, output, error = change(ctx["run"], "review-start", request_id="V-1")
    check(status == 0, "T36: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error))

    for cycle in range(3):
        round_number = cycle + 1
        document = document_of(ctx["run"])
        check(document["state"] == "review-open", "T36: round " + str(round_number) + " opened from " + repr(document["state"]))
        check(
            document["review"]["round"] == round_number,
            "T36: the sealed round is " + repr(document["review"]["round"]),
        )
        check(
            document["review"]["head"] == git(ctx["repo"], "rev-parse", "HEAD"),
            "T36: the sealed head is " + repr(document["review"]["head"]),
        )
        items_document = confirming(
            "workflow-items-block.json",
            [confirmation_row(finding) for finding in document["review"]["confirms"]],
        )
        work = review_work(
            ctx, round_number, items_document, base=document["review"]["rangeBase"]
        )
        status, output, error = change(
            ctx["run"], "review-record", "--work", work, request_id="W-" + str(round_number)
        )
        if cycle < 2:
            check(
                status == 0,
                "T36: round " + str(round_number) + " exited " + str(status) + ": " + repr(output) + " " + repr(error),
            )
            document = document_of(ctx["run"])
            check(
                document["state"] == "review-recorded",
                "T36: round " + str(round_number) + " left " + repr(document["state"]),
            )
            check(
                document["review"]["gate"] == "blocked",
                "T36: round " + str(round_number) + " recorded the gate " + repr(document["review"]["gate"]),
            )
            commits.append(repair_cycle(ctx, base, round_number))
            document = document_of(ctx["run"])
            check(
                document["attempts"]["repair"] == round_number,
                "T36: the repair counter is " + repr(document["attempts"]["repair"]),
            )
            check(
                document["attempt"]["kind"] == "repair" and document["attempt"]["number"] == round_number,
                "T36: the repair attempt is " + repr(document["attempt"]),
            )
            status, output, error = change(
                ctx["run"], "review-start", request_id="V-" + str(round_number + 1)
            )
            check(
                status == 0,
                "T36: the review after repair " + str(round_number) + " exited " + str(status) + ": " + repr(output),
            )
        else:
            check(
                status == 1,
                "T36: the third blocking review exited " + str(status) + ": " + repr(output),
            )
            receipt = json.loads(output)
            check(
                receipt["code"] == "ATTEMPT_BUDGET_EXHAUSTED",
                "T36: the third blocking review carries " + repr(receipt["code"]),
            )
            check(receipt["outcome"] == "rejected", "T36: the third blocking review is " + repr(receipt["outcome"]))
            document = document_of(ctx["run"])
            check(document["state"] == "failed", "T36: the budget closed the run as " + repr(document["state"]))
            check(document["verdict"] == "failed", "T36: the budget left the verdict " + repr(document["verdict"]))
            check(
                document["attempts"] == {"implementation": 1, "repair": 2, "review": 3, "decision": 0},
                "T36: the budget left the counters at " + repr(document["attempts"]),
            )
            check(document["review"]["round"] == 3, "T36: the closed run holds round " + repr(document["review"]["round"]))
            check(
                document["review"].get("findings")
                == [
                    {
                        "round": 3,
                        "id": "B1",
                        "severity": "BLOCK",
                        "location": "src/example.py:1-2",
                        "title": "the fixture finding",
                    }
                ],
                "T36: the exhausted budget sealed " + repr(document["review"].get("findings")),
            )

            # No fourth round opens, and the terminal state refuses every mutation.
            status, output, error = change(ctx["run"], "review-start", request_id="V-9")
            check(status == 1, "T36: the fourth review exited " + str(status) + ": " + repr(output))
            check(
                json.loads(output)["code"] == "RUN_COMPLETED",
                "T36: the fourth review carries " + repr(json.loads(output)["code"]),
            )
            closed = document_of(ctx["run"])
            check(closed["state"] == "failed", "T36: the refused fourth review left " + repr(closed["state"]))
            check(
                closed["attempts"]["review"] == 3 and closed["review"]["round"] == 3,
                "T36: the refused fourth review opened r" + repr(closed["review"]["round"]),
            )
            check(
                os.path.exists(os.path.join(ctx["run"], "review")) is False
                or not any(name.endswith("-r4.work") for name in os.listdir(os.path.join(ctx["run"], "review"))),
                "T36: a fourth review work dir exists",
            )

    check(len(commits) == 3, "T36: the run made " + repr(len(commits)) + " commits")
    check(
        git(ctx["repo"], "rev-list", "--count", "HEAD") == "4",
        "T36: the branch holds " + repr(git(ctx["repo"], "rev-list", "--count", "HEAD")) + " commits",
    )
    print("two repairs received a fresh verdict each and the third blocking review closed the run without r4")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T37: a repair plan cannot widen the approved step" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t37-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T37: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "repair-open", request_id="P-1")
    check(status == 0, "T37: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    plan = os.path.join(fixtures, "workflow-repair-plan.md")
    sealed_implementation = document_of(ctx["run"])["attempt"]

    # A path outside the approved step is refused before anything is dispatched.
    outside = repair_manifest(ctx, os.path.join(base, "outside.json"), allowed=("src", "docs/notes.md"))
    status, output, error = change(
        ctx["run"], "repair-start", "--plan", plan, "--manifest", outside, request_id="Q-1"
    )
    check(status == 1, "T37: the widening path exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["code"] == "TICKET_OUTSIDE_GOAL", "T37: the widening path carries " + repr(receipt["code"]))
    check(receipt["paths"] == ["docs/notes.md"], "T37: the widening path blames " + repr(receipt["paths"]))
    document = document_of(ctx["run"])
    check(document["state"] == "repair-open", "T37: the widening path left " + repr(document["state"]))
    check(
        document["attempt"] == sealed_implementation,
        "T37: the widening path sealed the attempt " + repr(document["attempt"]),
    )

    # Another check than the approved one is refused the same way.
    changed = repair_manifest(
        ctx,
        os.path.join(base, "check.json"),
        check_argv=("python3", "-c", "import sys; sys.exit(0)"),
    )
    status, output, error = change(
        ctx["run"], "repair-start", "--plan", plan, "--manifest", changed, request_id="Q-2"
    )
    check(status == 1, "T37: the changed check exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "TICKET_OUTSIDE_GOAL",
        "T37: the changed check carries " + repr(json.loads(output)["code"]),
    )
    check(
        document_of(ctx["run"])["state"] == "repair-open",
        "T37: the changed check left " + repr(document_of(ctx["run"])["state"]),
    )

    # A repair is never a refactor lane.
    refactor = repair_manifest(ctx, os.path.join(base, "refactor.json"), dispatch="mode: refactor")
    status, output, error = change(
        ctx["run"], "repair-start", "--plan", plan, "--manifest", refactor, request_id="Q-3"
    )
    check(status == 1, "T37: the refactor dispatch exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "TICKET_INVALID",
        "T37: the refactor dispatch carries " + repr(json.loads(output)["code"]),
    )
    document = document_of(ctx["run"])
    check(
        document["state"] == "repair-open" and document["attempt"] == sealed_implementation,
        "T37: the refactor dispatch left " + repr(document["state"]) + " and " + repr(document["attempt"]),
    )

    # A contained TDD plan is sealed before its step is dispatched.
    contained = repair_manifest(ctx, os.path.join(base, "contained.json"))
    status, output, error = change(
        ctx["run"], "repair-start", "--plan", plan, "--manifest", contained, request_id="Q-4"
    )
    check(status == 0, "T37: the contained plan exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["state"] == "repair-dispatched", "T37: the contained plan left " + repr(document["state"]))
    attempt = document["attempt"]
    check(attempt["kind"] == "repair" and attempt["number"] == 1, "T37: the repair attempt is " + repr(attempt))
    check(
        attempt["planSha256"] == hashlib.sha256(read_bytes(plan)).hexdigest(),
        "T37: the sealed plan hash is " + repr(attempt["planSha256"]),
    )
    check(len(attempt["steps"]) == 1, "T37: the sealed steps are " + repr(attempt["steps"]))

    # Exactly one closed report per sealed step: none and two are both refused.
    empty = os.path.join(base, "reports-empty")
    os.makedirs(empty)
    status, output, error = change(ctx["run"], "repair-record", "--reports", empty, request_id="X-1")
    check(status == 1, "T37: the missing report exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "TICKET_INVALID",
        "T37: the missing report carries " + repr(json.loads(output)["code"]),
    )
    check(
        document_of(ctx["run"])["state"] == "repair-dispatched",
        "T37: the missing report left " + repr(document_of(ctx["run"])["state"]),
    )
    status, output, error = change(
        ctx["run"], "repair-record", "--reports", repair_reports(base, 2), request_id="X-2"
    )
    check(status == 1, "T37: the extra report exited " + str(status) + ": " + repr(output))
    check(
        json.loads(output)["code"] == "TICKET_INVALID",
        "T37: the extra report carries " + repr(json.loads(output)["code"]),
    )
    status, output, error = change(
        ctx["run"], "repair-record", "--reports", repair_reports(base, 1), request_id="X-3"
    )
    check(status == 0, "T37: the exact report exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["state"] == "repair-recorded", "T37: the exact report left " + repr(document["state"]))
    check(
        document["attempt"]["reportSha256s"]
        == [hashlib.sha256(read_bytes(os.path.join(repair_reports(base, 1), "report-0.md"))).hexdigest()],
        "T37: the sealed repair reports are " + repr(document["attempt"]["reportSha256s"]),
    )
    print("a widening path, another check and a refactor dispatch were refused, and the coverage of reports was exact")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T108: a repaired review whose manifest names another head is refused" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t108-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T108: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error))
    repaired = repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T108: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    sealed = document_of(ctx["run"])["review"]
    check(
        sealed["round"] == 2 and sealed["head"] == repaired,
        "T108: the sealed review is " + repr(sealed),
    )

    # The work dir the review skill leaves after the repair, over the delta the sealed round
    # reads, with the head it names moved back to the pre-repair commit.
    work = review_work(ctx, 1, "workflow-items-clean.json", base=ctx["commit"])
    manifest = read_json(os.path.join(work, "manifest.json"))
    check(
        manifest["head_sha"] == sealed["head"] and manifest["target"]["text"] == sealed["objective"],
        "T108: the repaired work dir carries "
        + repr(manifest["head_sha"])
        + " and "
        + repr(manifest["target"]["text"]),
    )
    manifest["head_sha"] = ctx["commit"]
    write_json(os.path.join(work, "manifest.json"), manifest)
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(
        status == 1,
        "T108: the stale head of the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(
        receipt["code"] == "REVIEW_BLOCKED",
        "T108: the stale head of the repair carries " + repr(receipt["code"]),
    )
    check(
        ctx["commit"] in receipt["reason"] and sealed["head"] in receipt["reason"],
        "T108: the stale head of the repair reasons " + repr(receipt["reason"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T108: the stale head of the repair left " + repr(document["state"]))
    check(
        document["review"]["verdict"] is None
        and document["review"]["gate"] is None
        and document["review"]["workDir"] is None,
        "T108: the stale head of the repair sealed " + repr(document["review"]),
    )
    print("the repaired review refused a work dir whose manifest named the pre-repair head")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T109: a repaired review whose manifest names another round is recorded" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t109-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T109: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error))
    repaired = repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T109: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    sealed = document_of(ctx["run"])["review"]
    check(
        sealed["round"] == 2 and sealed["head"] == repaired,
        "T109: the sealed review is " + repr(sealed),
    )

    # The review skill numbers its rounds per target slug, so the fresh review of the
    # repaired range opens at round 1 over the sealed objective and the sealed head.
    work = review_work(
        ctx,
        1,
        confirming(
            "workflow-items-clean.json",
            [confirmation_row(finding) for finding in sealed["confirms"]],
        ),
        base=ctx["commit"],
    )
    manifest = read_json(os.path.join(work, "manifest.json"))
    check(manifest["round"] == 1, "T109: the repaired work dir is round " + repr(manifest["round"]))
    check(
        manifest["head_sha"] == sealed["head"] and manifest["target"]["text"] == sealed["objective"],
        "T109: the repaired work dir names "
        + repr(manifest["head_sha"])
        + " over "
        + repr(manifest["target"]["text"]),
    )
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(status == 0, "T109: the repaired review exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(
        receipt["outcome"] == "advanced" and receipt["code"] is None,
        "T109: the repaired review receipt is " + repr(receipt),
    )
    check(
        receipt["reason"] == "the fresh review of round 2 at " + repaired + " carries no blocking finding",
        "T109: the repaired review reason is " + repr(receipt["reason"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-clean", "T109: the repaired review left " + repr(document["state"]))
    check(
        document["review"]["verdict"] == "PASS" and document["review"]["gate"] == "clean",
        "T109: the repaired review sealed "
        + repr(document["review"]["verdict"])
        + " and "
        + repr(document["review"]["gate"]),
    )
    check(
        document["review"]["round"] == 2,
        "T109: the recorded review is round " + repr(document["review"]["round"]),
    )
    check(
        document["review"]["workDir"] == os.path.realpath(work),
        "T109: the sealed work dir is " + repr(document["review"]["workDir"]),
    )
    check(
        document["review"]["itemsSha256"] == hashlib.sha256(read_bytes(os.path.join(work, "items.json"))).hexdigest(),
        "T109: the sealed items hash is " + repr(document["review"]["itemsSha256"]),
    )
    print("the repaired review recorded the round 1 work dir against the sealed round 2")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T129: a blocking round seals the findings it leaves" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t129-")
try:
    blocking = review_ready(os.path.join(base, "blocking"), items="workflow-items-medium.json")
    work = review_work(blocking, 1, blocking["items"])
    status, output, error = change(blocking["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T129: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    sealed = document_of(blocking["run"])["review"]
    check(
        sealed.get("findings")
        == [
            {
                "round": 1,
                "id": "M1",
                "severity": "MEDIUM",
                "location": "src/example.py:1-2",
                "title": "the fixture finding",
            }
        ],
        "T129: the blocking round sealed " + repr(sealed.get("findings")),
    )
    clean = review_ready(os.path.join(base, "clean"), items="workflow-items-clean.json")
    work = review_work(clean, 1, clean["items"])
    status, output, error = change(clean["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T129: the clean review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        document_of(clean["run"])["review"].get("findings") == [],
        "T129: the clean round sealed "
        + repr(document_of(clean["run"])["review"].get("findings")),
    )
    print("a blocking round sealed the finding it left and a clean round sealed none")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T130: a repair manifest that does not name a blocking finding is refused before dispatch" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t130-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T130: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    status, output, error = change(ctx["run"], "repair-open", request_id="P-1")
    check(status == 0, "T130: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    sealed_attempt = document_of(ctx["run"])["attempt"]
    undeclared = repair_manifest(ctx, os.path.join(base, "undeclared.json"), resolved=[])
    status, output, error = change(
        ctx["run"],
        "repair-start",
        "--plan",
        os.path.join(fixtures, "workflow-repair-plan.md"),
        "--manifest",
        undeclared,
        request_id="Q-1",
    )
    check(
        status == 1,
        "T130: the undeclared repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] == "TICKET_INVALID", "T130: the undeclared repair carries " + repr(receipt["code"]))
    check("r1:M1" in receipt["reason"], "T130: the undeclared repair reasons " + repr(receipt["reason"]))
    document = document_of(ctx["run"])
    check(document["state"] == "repair-open", "T130: the undeclared repair left " + repr(document["state"]))
    check(
        document["attempt"] == sealed_attempt,
        "T130: the undeclared repair sealed " + repr(document["attempt"]),
    )
    check(
        document["attempts"]["repair"] == 1,
        "T130: the undeclared repair moved the counter to " + repr(document["attempts"]["repair"]),
    )
    print("a repair manifest that left its blocking finding undeclared was refused before dispatch")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T131: a manifest that names a finding no sealed review left blocking is refused" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t131-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T131: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    status, output, error = change(ctx["run"], "repair-open", request_id="P-1")
    check(status == 0, "T131: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    sealed_attempt = document_of(ctx["run"])["attempt"]
    plan = os.path.join(fixtures, "workflow-repair-plan.md")
    refused = (
        ("the unknown id", [{"round": 1, "id": "H9"}], "r1:M1"),
        ("the right id of another round", [{"round": 2, "id": "M1"}], "r1:M1"),
        ("the unknown finding beside the sealed one", [{"round": 1, "id": "M1"}, {"round": 1, "id": "H9"}], "r1:H9"),
    )
    for index, (name, rows, blamed) in enumerate(refused):
        manifest = repair_manifest(ctx, os.path.join(base, "named-" + str(index) + ".json"), resolved=rows)
        status, output, error = change(
            ctx["run"], "repair-start", "--plan", plan, "--manifest", manifest, request_id="Q-" + str(index)
        )
        check(
            status == 1,
            "T131: " + name + " exited " + str(status) + ": " + repr(output) + " " + repr(error),
        )
        receipt = json.loads(output)
        check(
            receipt["code"] == "TICKET_INVALID",
            "T131: " + name + " carries " + repr(receipt["code"]),
        )
        check(
            blamed in receipt["reason"],
            "T131: " + name + " reasons " + repr(receipt["reason"]),
        )
        document = document_of(ctx["run"])
        check(document["state"] == "repair-open", "T131: " + name + " left " + repr(document["state"]))
        check(
            document["attempt"] == sealed_attempt,
            "T131: " + name + " sealed " + repr(document["attempt"]),
        )
    print("a repair manifest naming a finding no sealed review left blocking was refused before dispatch")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T132: a manifest naming every blocking finding is sealed" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t132-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T132: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    status, output, error = change(ctx["run"], "repair-open", request_id="P-1")
    check(status == 0, "T132: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    manifest = repair_manifest(ctx, os.path.join(base, "named.json"), resolved=[{"round": 1, "id": "M1"}])
    status, output, error = change(
        ctx["run"],
        "repair-start",
        "--plan",
        os.path.join(fixtures, "workflow-repair-plan.md"),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    check(
        status == 0,
        "T132: the declared repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] is None, "T132: the sealed repair carries " + repr(receipt["code"]))
    check(receipt["outcome"] == "advanced", "T132: the sealed repair is " + repr(receipt["outcome"]))
    document = document_of(ctx["run"])
    check(document["state"] == "repair-dispatched", "T132: the sealed repair left " + repr(document["state"]))
    check(
        document["attempt"]["kind"] == "repair" and document["attempt"]["number"] == 1,
        "T132: the sealed attempt is " + repr(document["attempt"]),
    )
    print("a repair manifest naming every blocking finding was sealed before dispatch")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S11 sealed-finding: the shape of one sealed finding, at the seams the
# kernel and the machine expose. T135 reads the machine helpers directly; T136 to T139
# drive the two commands that seal and read the findings of a round.
expect "atelier workflow T135: an item seals its display location and only a blocking item becomes a finding" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import atelier_machine as machine


def check(condition, message):
    if not condition:
        raise SystemExit(message)


located = (
    (
        "a display location string",
        {"location": "src/a.py:9", "locations": [{"path": "src/z.py", "start": 1, "end": 2}]},
        "src/a.py:9",
    ),
    (
        "a location whose end equals its start",
        {"location": {"path": "src/a.py", "start": 3, "end": 3}},
        "src/a.py:3",
    ),
    ("a location without an end", {"location": {"path": "src/a.py", "start": 4}}, "src/a.py:4"),
    ("a location without a start", {"location": {"path": "src/a.py"}}, "src/a.py"),
    (
        "the first anchor of a location-less item",
        {"locations": [{"path": "src/a.py", "start": 5}]},
        "src/a.py:5",
    ),
    (
        "the first anchor with its end",
        {"locations": [{"path": "src/a.py", "start": 5, "end": 8}]},
        "src/a.py:5-8",
    ),
    ("an item without a location", {}, ""),
    ("an empty display location", {"location": "", "locations": []}, ""),
    ("a location without a path", {"location": {"start": 5}}, ""),
    ("a location whose path is empty", {"location": {"path": "", "start": 5}}, ""),
)
for name, item, expected in located:
    got = machine.item_location(item)
    check(got == expected, "T135: " + name + " gave " + repr(got) + ", expected " + repr(expected))
blocking = machine.blocking_findings(
    1,
    [
        "not-an-item",
        {"id": "L1", "severity": "LOW", "title": "the non-blocking finding", "location": "src/b.py:1"},
        {"id": "H1", "severity": "HIGH", "title": None, "location": {"path": "src/a.py", "start": 2}},
    ],
)
check(
    blocking == (machine.Finding(1, "H1", "HIGH", "src/a.py:2", ""),),
    "T135: the blocking findings are " + repr(blocking),
)
none_blocking = machine.blocking_findings(
    1, [{"id": "L1", "severity": "LOW", "title": "the non-blocking finding"}]
)
check(
    none_blocking == (),
    "T135: the non-blocking item became " + repr(none_blocking),
)
non_objects = machine.blocking_findings(1, ["not-an-item"])
check(
    non_objects == (),
    "T135: the non-object item became " + repr(non_objects),
)
print("an item seals its display location or its first anchor and only a blocking item becomes a finding")
'

expect "atelier workflow T136: a blocking round seals one row per blocking item in the shape the pipeline writes" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t136-")
try:
    ctx = review_ready(base, items="workflow-items-production.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T136: the production review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    document = document_of(ctx["run"])
    check(
        document["state"] == "review-recorded",
        "T136: the production round left " + repr(document["state"]),
    )
    sealed = document["review"]
    check(sealed.get("gate") == "blocked", "T136: the production gate is " + repr(sealed.get("gate")))
    check(
        sealed.get("findings")
        == [
            {
                "round": 1,
                "id": "H1",
                "severity": "HIGH",
                "location": "src/example.py:1-2",
                "title": "the display finding",
            },
            {
                "round": 1,
                "id": "M1",
                "severity": "MEDIUM",
                "location": "src/beta.py:7",
                "title": "the merged finding",
            },
            {
                "round": 1,
                "id": "M2",
                "severity": "MEDIUM",
                "location": "src/gamma.py:4",
                "title": "the anchor-only finding",
            },
            {
                "round": 1,
                "id": "M3",
                "severity": "MEDIUM",
                "location": "\u2014",
                "title": "the unlocated finding",
            },
        ],
        "T136: the production round sealed " + repr(sealed.get("findings")),
    )
    print("a blocking round sealed one row per blocking item with the location findings.md shows")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T137: an item without a non-empty string id is refused before any finding is sealed" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t137-")
try:
    ctx = review_ready(base, items="workflow-items-noid.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 1,
        "T137: the id-less review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] == "REVIEW_BLOCKED", "T137: the id-less review carries " + repr(receipt["code"]))
    check(
        receipt["reason"] == "items.json.items[0] carries no id",
        "T137: the id-less review reasons " + repr(receipt["reason"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T137: the id-less review left " + repr(document["state"]))
    check(
        document["review"]["findings"] == [],
        "T137: the id-less review sealed " + repr(document["review"]["findings"]),
    )
    items_path = os.path.join(work, "items.json")
    items_document = read_json(items_path)
    items_document["items"][0]["id"] = ""
    write_json(items_path, items_document)
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(
        status == 1,
        "T137: the empty id review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] == "REVIEW_BLOCKED", "T137: the empty id review carries " + repr(receipt["code"]))
    check(
        receipt["reason"] == "items.json.items[0] carries no id",
        "T137: the empty id review reasons " + repr(receipt["reason"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T137: the empty id review left " + repr(document["state"]))
    print("an item without a non-empty string id was refused before any finding was sealed")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T138: a sealed review without a positive round is refused at review-record" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t138-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    document = document_of(ctx["run"])
    document["review"].pop("round")
    write_json(os.path.join(ctx["run"], "run.json"), document)
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 1,
        "T138: the round-less review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] == "REVIEW_BLOCKED", "T138: the round-less review carries " + repr(receipt["code"]))
    check(
        receipt["reason"] == "the sealed review carries no round",
        "T138: the round-less review reasons " + repr(receipt["reason"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T138: the round-less review left " + repr(document["state"]))
    check(
        document["review"]["findings"] == [],
        "T138: the round-less review sealed " + repr(document["review"]["findings"]),
    )
    document["review"]["round"] = 0
    write_json(os.path.join(ctx["run"], "run.json"), document)
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(
        status == 1,
        "T138: the zero round review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] == "REVIEW_BLOCKED", "T138: the zero round review carries " + repr(receipt["code"]))
    check(
        receipt["reason"] == "the sealed review carries no round",
        "T138: the zero round review reasons " + repr(receipt["reason"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T138: the zero round review left " + repr(document["state"]))
    document["review"]["round"] = True
    write_json(os.path.join(ctx["run"], "run.json"), document)
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-3")
    check(
        status == 1,
        "T138: the boolean round review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(
        receipt["code"] == "REVIEW_BLOCKED",
        "T138: the boolean round review carries " + repr(receipt["code"]),
    )
    check(
        receipt["reason"] == "the sealed review carries no round",
        "T138: the boolean round review reasons " + repr(receipt["reason"]),
    )
    document = document_of(ctx["run"])
    check(
        document["state"] == "review-open",
        "T138: the boolean round review left " + repr(document["state"]),
    )
    print("a sealed review without a positive round was refused before its round was stamped")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T139: repair-start reads an absent findings list as none and ignores a row with no usable round or id" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t139-")
try:
    plan = os.path.join(fixtures, "workflow-repair-plan.md")

    # A sealed review left by the version before the findings list: no key, no finding.
    absent = review_ready(os.path.join(base, "absent"), items="workflow-items-medium.json")
    work = review_work(absent, 1, absent["items"])
    status, output, error = change(absent["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T139: the absent review exited " + str(status) + ": " + repr(output))
    status, output, error = change(absent["run"], "repair-open", request_id="P-1")
    check(status == 0, "T139: the absent repair-open exited " + str(status) + ": " + repr(output))
    document = document_of(absent["run"])
    document["review"].pop("findings")
    write_json(os.path.join(absent["run"], "run.json"), document)
    named = repair_manifest(absent, os.path.join(base, "named.json"), resolved=[{"round": 1, "id": "M1"}])
    status, output, error = change(
        absent["run"], "repair-start", "--plan", plan, "--manifest", named, request_id="Q-1"
    )
    check(status == 1, "T139: the undeclared absent repair exited " + str(status) + ": " + repr(output))
    receipt = json.loads(output)
    check(receipt["code"] == "TICKET_INVALID", "T139: the absent repair carries " + repr(receipt["code"]))
    check(
        receipt["reason"] == "the repair manifest names r1:M1, which no sealed review left blocking",
        "T139: the absent repair reasons " + repr(receipt["reason"]),
    )
    check(
        document_of(absent["run"])["state"] == "repair-open",
        "T139: the absent repair left " + repr(document_of(absent["run"])["state"]),
    )
    empty = repair_manifest(absent, os.path.join(base, "empty.json"), resolved=[])
    status, output, error = change(
        absent["run"], "repair-start", "--plan", plan, "--manifest", empty, request_id="Q-2"
    )
    check(
        status == 0,
        "T139: the empty absent repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        document_of(absent["run"])["state"] == "repair-dispatched",
        "T139: the empty absent repair left " + repr(document_of(absent["run"])["state"]),
    )

    # A sealed findings list that holds one usable row beside seven malformed ones.
    malformed = review_ready(os.path.join(base, "malformed"), items="workflow-items-medium.json")
    work = review_work(malformed, 1, malformed["items"])
    status, output, error = change(malformed["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T139: the malformed review exited " + str(status) + ": " + repr(output))
    status, output, error = change(malformed["run"], "repair-open", request_id="P-1")
    check(status == 0, "T139: the malformed repair-open exited " + str(status) + ": " + repr(output))
    document = document_of(malformed["run"])
    document["review"]["findings"] = [
        {"round": 1},
        {"id": "M1"},
        {"round": True, "id": "M1"},
        {"round": 1, "id": ""},
        "M1",
        {"round": 0, "id": "M1"},
        {"round": -1, "id": "M1"},
        {"round": 1, "id": "M1"},
    ]
    write_json(os.path.join(malformed["run"], "run.json"), document)
    empty = repair_manifest(malformed, os.path.join(base, "malformed-empty.json"), resolved=[])
    status, output, error = change(
        malformed["run"], "repair-start", "--plan", plan, "--manifest", empty, request_id="Q-1"
    )
    check(status == 1, "T139: the undeclared malformed repair exited " + str(status) + ": " + repr(output))
    receipt = json.loads(output)
    check(receipt["code"] == "TICKET_INVALID", "T139: the malformed repair carries " + repr(receipt["code"]))
    check(
        receipt["reason"] == "the repair manifest leaves the blocking finding r1:M1 of the sealed review undeclared",
        "T139: the malformed repair reasons " + repr(receipt["reason"]),
    )
    named = repair_manifest(malformed, os.path.join(base, "malformed-named.json"), resolved=[{"round": 1, "id": "M1"}])
    status, output, error = change(
        malformed["run"], "repair-start", "--plan", plan, "--manifest", named, request_id="Q-2"
    )
    check(
        status == 0,
        "T139: the declared malformed repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        document_of(malformed["run"])["state"] == "repair-dispatched",
        "T139: the declared malformed repair left " + repr(document_of(malformed["run"])["state"]),
    )
    print("an absent findings list read as none and a row with no usable round or id was ignored")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T141: a repair manifest that both widens the approved area and leaves its blocking finding undeclared is refused for the widening" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t141-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(status == 0, "T141: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "repair-open", request_id="P-1")
    check(status == 0, "T141: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    sealed_attempt = document_of(ctx["run"])["attempt"]
    plan = os.path.join(fixtures, "workflow-repair-plan.md")
    widened = repair_manifest(
        ctx, os.path.join(base, "widened.json"), allowed=("src", "docs/notes.md"), resolved=[]
    )
    status, output, error = change(
        ctx["run"], "repair-start", "--plan", plan, "--manifest", widened, request_id="Q-1"
    )
    check(status == 1, "T141: the widened repair exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["code"] == "TICKET_OUTSIDE_GOAL", "T141: the widened repair carries " + repr(receipt["code"]))
    check(receipt["paths"] == ["docs/notes.md"], "T141: the widened repair blames " + repr(receipt["paths"]))
    document = document_of(ctx["run"])
    check(document["state"] == "repair-open", "T141: the widened repair left " + repr(document["state"]))
    check(document["attempt"] == sealed_attempt, "T141: the widened repair sealed " + repr(document["attempt"]))
    print("a repair manifest that both widened the approved area and left its blocking finding undeclared was refused for the widening")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T146: a delta round that does not answer a finding is REVIEW_BLOCKED" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t146-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T146: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T146: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    work = review_work(ctx, 1, confirming("workflow-items-clean.json", []), base=previous["head"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(
        status == 1,
        "T146: the unanswered review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] == "REVIEW_BLOCKED", "T146: the unanswered review carries " + repr(receipt["code"]))
    check("r1:M1" in receipt["reason"], "T146: the unanswered review reasons " + repr(receipt["reason"]))
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T146: the unanswered review left " + repr(document["state"]))
    check(
        document["review"]["verdict"] is None and document["review"]["gate"] is None,
        "T146: the unanswered review sealed " + repr(document["review"]),
    )
    print("a delta round that did not answer a finding was REVIEW_BLOCKED and left the run review-open")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T147: a delta round that answers a finding it was not asked about is REVIEW_BLOCKED" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t147-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T147: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T147: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    asked = previous["findings"][0]
    rows = [confirmation_row(asked), confirmation_row(dict(asked, id="H9"))]
    work = review_work(ctx, 1, confirming("workflow-items-clean.json", rows), base=previous["head"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(
        status == 1,
        "T147: the over-answered review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(receipt["code"] == "REVIEW_BLOCKED", "T147: the over-answered review carries " + repr(receipt["code"]))
    check("r1:H9" in receipt["reason"], "T147: the over-answered review reasons " + repr(receipt["reason"]))
    document = document_of(ctx["run"])
    check(document["state"] == "review-open", "T147: the over-answered review left " + repr(document["state"]))
    check(
        document["review"]["verdict"] is None and document["review"]["gate"] is None,
        "T147: the over-answered review sealed " + repr(document["review"]),
    )
    print("a delta round that answered a finding it was not asked about was REVIEW_BLOCKED")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T145: a delta round that leaves a finding open blocks the gate and carries it" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t145-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T145: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T145: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    asked = previous["findings"][0]
    rows = [confirmation_row(asked, status="open", reason="the delta leaves it")]
    work = review_work(ctx, 1, confirming("workflow-items-clean.json", rows), base=previous["head"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(
        status == 0,
        "T145: the open confirmation exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(
        receipt["outcome"] == "advanced" and receipt["code"] is None,
        "T145: the open confirmation receipt is " + repr(receipt),
    )
    check(
        receipt["reason"].endswith("blocks and a repair cycle is required"),
        "T145: the open confirmation reasons " + repr(receipt["reason"]),
    )
    checks = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    check(
        checks.get("confirmation-r1-m1", {}).get("status") == "failed",
        "T145: the open confirmation checks " + repr(sorted(checks)),
    )
    document = document_of(ctx["run"])
    check(
        document["state"] == "review-recorded",
        "T145: the open confirmation left " + repr(document["state"]),
    )
    check(
        document["review"]["gate"] == "blocked",
        "T145: the open confirmation recorded the gate " + repr(document["review"]["gate"]),
    )
    check(
        document["review"]["findings"] == [asked],
        "T145: the open confirmation carried " + repr(document["review"]["findings"]),
    )
    print("a delta round that left a finding open blocked the gate and carried it with its origin round")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T144: a delta round that confirms every finding resolved leaves the gate clean" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t144-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T144: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T144: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    asked = previous["findings"][0]
    work = review_work(
        ctx,
        1,
        confirming("workflow-items-clean.json", [confirmation_row(asked)]),
        base=previous["head"],
    )
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-2")
    check(
        status == 0,
        "T144: the resolved confirmation exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    receipt = json.loads(output)
    check(
        receipt["outcome"] == "advanced" and receipt["code"] is None,
        "T144: the resolved confirmation receipt is " + repr(receipt),
    )
    checks = {entry["name"]: entry for entry in receipt["guard"]["checks"]}
    check(
        checks.get("confirmation-r1-m1") == {
            "name": "confirmation-r1-m1",
            "status": "passed",
            "detail": "r1:M1 resolved",
        },
        "T144: the resolved confirmation checks " + repr(checks.get("confirmation-r1-m1")),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-clean", "T144: the resolved confirmation left " + repr(document["state"]))
    check(
        document["review"]["gate"] == "clean",
        "T144: the resolved confirmation recorded the gate " + repr(document["review"]["gate"]),
    )
    check(
        document["review"]["findings"] == [],
        "T144: the resolved confirmation carried " + repr(document["review"]["findings"]),
    )
    print("a delta round that confirmed every finding resolved left the gate clean")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T142: the round after a repair reviews only the delta and names what it must confirm" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t142-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T142: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    previous = document_of(ctx["run"])["review"]
    repaired = repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T142: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    sealed = document_of(ctx["run"])["review"]
    check(sealed["round"] == 2, "T142: the round after the repair is " + repr(sealed["round"]))
    check(
        sealed["rangeBase"] == previous["head"],
        "T142: the round after the repair ranges from " + repr(sealed["rangeBase"]),
    )
    check(
        sealed["objective"] == previous["head"] + ".." + repaired and sealed["head"] == repaired,
        "T142: the round after the repair names " + repr(sealed["objective"]) + " at " + repr(sealed["head"]),
    )
    check(
        sealed["confirms"]
        == [
            {
                "round": 1,
                "id": "M1",
                "severity": "MEDIUM",
                "location": "src/example.py:1-2",
                "title": "the fixture finding",
            }
        ],
        "T142: the round after the repair confirms " + repr(sealed["confirms"]),
    )
    check(sealed["findings"] == [], "T142: the round after the repair sealed " + repr(sealed["findings"]))
    confirm_path = os.path.join(sealed["outDir"], "confirm-r2.json")
    check(os.path.isfile(confirm_path), "T142: the round wrote no confirm input at " + confirm_path)
    check(
        read_json(confirm_path) == {"schema": "pablo-code-review/confirms/v1", "findings": sealed["confirms"]},
        "T142: the confirm input of the round is " + repr(read_json(confirm_path)),
    )
    print("the round after a repair reviewed only the delta and named the finding it must confirm")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T143: round 1 keeps the whole approved range and confirms nothing" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t143-")
try:
    ctx = review_ready(base, items="workflow-items-clean.json")
    sealed = document_of(ctx["run"])["review"]
    check(sealed["round"] == 1, "T143: the first review is round " + repr(sealed["round"]))
    check(
        sealed["objective"] == ctx["head"] + ".." + ctx["commit"],
        "T143: the first review names " + repr(sealed["objective"]),
    )
    check(sealed["base"] == ctx["head"], "T143: the sealed base is " + repr(sealed["base"]))
    check(
        sealed.get("rangeBase") == sealed["base"],
        "T143: round 1 ranges from " + repr(sealed.get("rangeBase")),
    )
    check(sealed.get("confirms") == [], "T143: round 1 confirms " + repr(sealed.get("confirms")))
    check(sealed.get("findings") == [], "T143: round 1 leaves " + repr(sealed.get("findings")))
    check(
        os.path.exists(os.path.join(sealed["outDir"], "confirm-r1.json")) is False,
        "T143: round 1 wrote a confirm input",
    )
    print("round 1 kept the whole approved range, confirmed nothing and wrote no confirm input")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T149: a round after a block that left no finding rows reads the whole approved range" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t149-")
try:
    ctx = review_ready(base, items="workflow-items-agent-gated.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T149: the gating review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "review-recorded", "T149: the gating review left " + repr(document["state"]))
    check(
        document["review"]["gate"] == "blocked",
        "T149: the gating review recorded the gate " + repr(document["review"]["gate"]),
    )
    check(
        document["review"]["findings"] == [],
        "T149: the gating review left " + repr(document["review"]["findings"]),
    )
    repaired = repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T149: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    sealed = document_of(ctx["run"])["review"]
    check(sealed["round"] == 2, "T149: the round after the repair is " + repr(sealed["round"]))
    check(sealed["head"] == repaired, "T149: the round after the repair reads " + repr(sealed["head"]))
    check(
        sealed["rangeBase"] == ctx["head"],
        "T149: the round after the repair ranges from " + repr(sealed["rangeBase"]),
    )
    check(
        sealed["objective"] == ctx["head"] + ".." + repaired,
        "T149: the round after the repair names " + repr(sealed["objective"]),
    )
    check(sealed["confirms"] == [], "T149: the round after the repair confirms " + repr(sealed["confirms"]))
    check(
        os.path.exists(os.path.join(sealed["outDir"], "confirm-r2.json")) is False,
        "T149: the round after the repair wrote a confirm input",
    )
    print("a round after a block that left no finding rows read the whole approved range and confirmed nothing")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier workflow T150: a malformed confirmation row is REVIEW_BLOCKED and leaves the run review-open" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_workflow_python"'
base = tempfile.mkdtemp(prefix="atelier-workflow-t150-")
try:
    ctx = review_ready(base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-1")
    check(
        status == 0,
        "T150: the blocking review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    previous = document_of(ctx["run"])["review"]
    repair_cycle(ctx, base, 1)
    status, output, error = change(ctx["run"], "review-start", request_id="V-2")
    check(
        status == 0,
        "T150: the review after the repair exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    sealed = document_of(ctx["run"])["review"]
    check(
        [row["id"] for row in sealed["confirms"]] == ["M1"],
        "T150: the delta round confirms " + repr(sealed["confirms"]),
    )
    asked = sealed["confirms"][0]
    good = confirmation_row(asked)
    clean = confirming("workflow-items-clean.json", [])
    work = review_work(ctx, 1, clean, base=previous["head"])
    cases = [
        ("rows-object", {"round": 1}, "items.json.confirmations is not an array"),
        ("rows-string", ["r1:M1"], "items.json.confirmations[0] is not an object"),
        (
            "row-extra",
            [dict(good, extra=1)],
            "items.json.confirmations[0] carries the unknown field: extra",
        ),
        (
            "row-missing",
            [{key: value for key, value in good.items() if key != "reason"}],
            "items.json.confirmations[0] is missing the field: reason",
        ),
        ("round-true", [dict(good, round=True)], "items.json.confirmations[0] carries the round True"),
        ("round-zero", [dict(good, round=0)], "items.json.confirmations[0] carries the round 0"),
        ("empty-id", [dict(good, id="")], "items.json.confirmations[0] carries no id"),
        (
            "bad-severity",
            [dict(good, severity="X")],
            "items.json.confirmations[0] carries the severity " + repr("X"),
        ),
        (
            "location-number",
            [dict(good, location=3)],
            "items.json.confirmations[0].location must be a string",
        ),
        ("title-null", [dict(good, title=None)], "items.json.confirmations[0].title must be a string"),
        (
            "status-pending",
            [dict(good, status="pending")],
            "items.json.confirmations[0].status: must be resolved or open",
        ),
        (
            "reason-blank",
            [dict(good, reason="   ")],
            "items.json.confirmations[0].reason: must be null or a single non-empty line",
        ),
        (
            "reason-multiline",
            [dict(good, reason="a\nb")],
            "items.json.confirmations[0].reason: must be null or a single non-empty line",
        ),
    ]
    for index, (name, rows, want) in enumerate(cases):
        write_json(os.path.join(work, "items.json"), dict(clean, confirmations=rows))
        status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-3" + str(index))
        check(
            status == 1,
            "T150: the " + name + " review exited " + str(status) + ": " + repr(output) + " " + repr(error),
        )
        receipt = json.loads(output)
        check(
            receipt["code"] == "REVIEW_BLOCKED",
            "T150: the " + name + " review carries " + repr(receipt["code"]),
        )
        check(
            receipt["reason"] == want,
            "T150: the " + name + " review reasons " + repr(receipt["reason"]) + ", want " + repr(want),
        )
        document = document_of(ctx["run"])
        check(
            document["state"] == "review-open",
            "T150: the " + name + " review left " + repr(document["state"]),
        )
        sealed = document["review"]
        check(
            sealed["verdict"] is None and sealed["gate"] is None and sealed["workDir"] is None,
            "T150: the " + name + " review sealed " + repr(sealed),
        )
    write_json(os.path.join(work, "items.json"), dict(clean, confirmations=[good]))
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="W-9")
    check(
        status == 0,
        "T150: the corrected review exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        document_of(ctx["run"])["state"] == "review-clean",
        "T150: the corrected review left " + repr(document_of(ctx["run"])["state"]),
    )
    print("a malformed confirmation row was REVIEW_BLOCKED and left the run review-open, and the corrected row closed it")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S7 guarded-operations: the guarded operations of a run.
# Each case drives the machine as the skill does and reads back the document, the
# receipts and the repository the operation left behind. The prelude below is
# shared by the nine cases.
atelier_operation_python='
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")

os.environ["ATELIER_DECISION_THRESHOLD"] = "0.7"
os.environ["ATELIER_DECISION_STATE_BYTES"] = "65536"
os.environ["ATELIER_DECISION_STATE_BYTES_SECOND"] = "131072"
for name in ("ATELIER_DECISION_BASE_URL", "ATELIER_DECISION_API_KEY", "ATELIER_DECISION_MODEL"):
    os.environ.pop(name, None)


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(("git",) + args, cwd=directory, capture_output=True, text=True, check=True)
    return completed.stdout.strip()


def git_raw(directory, *args):
    completed = subprocess.run(("git",) + args, cwd=directory, capture_output=True, text=True, check=True)
    return completed.stdout


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_json(path):
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def document_of(run):
    return read_json(os.path.join(run, "run.json"))


def revision_of(run):
    return document_of(run)["revision"]


def call(run, *args):
    completed = subprocess.run((sys.executable, machine, run) + tuple(args), capture_output=True, text=True)
    return completed.returncode, completed.stdout, completed.stderr


def change(run, command, *args, request_id):
    return call(run, command, *args, "--request-id", request_id, "--expected-revision", str(revision_of(run)))


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def review_work(ctx, round_number=1, items="workflow-items-clean.json"):
    """The work dir one review round leaves, from the real diff and one items fixture."""
    head = git(ctx["repo"], "rev-parse", "HEAD")
    base = ctx["head"]
    slug = "repo-" + base + ".." + head
    work = os.path.join(ctx["run"], "review", slug + "-r" + str(round_number) + ".work")
    os.makedirs(work, exist_ok=True)
    patch = git_raw(
        ctx["repo"], "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", base + ".." + head
    )
    write_text(os.path.join(work, "diff.patch"), patch)
    write_json(os.path.join(work, "items.json"), read_json(os.path.join(fixtures, items)))
    write_json(
        os.path.join(work, "manifest.json"),
        {
            "schema": "pablo-code-review/manifest/v1",
            "target": {"kind": "range", "text": base + ".." + head, "repo": "repo"},
            "slug": slug,
            "round": round_number,
            "head_sha": head,
            "worktree_head": head,
            "diff": "diff.patch",
            "files": [],
            "prior": [],
        },
    )
    return work


def request_document(plan_sha256, head, check_argv, allowed, area, dispatch, seam, run_id, operations=(), context=()):
    return {
        "schemaVersion": 1,
        "runId": run_id,
        "approvedPlan": {
            "sha256": plan_sha256,
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": list(area),
            "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-1",
                "title": "guarded operations",
                "objective": "close the guarded operations",
                "testIntent": "a red guard stops the operation",
                "allowedPaths": list(allowed),
                "contextPaths": list(context),
                "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": dispatch,
            "seam": seam,
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [dict(operation) for operation in operations],
    }


def open_run(base, check_argv=("python3", "-V"), allowed=("src",), area=("src",), operations=(), context=(), files=None):
    """A repository on its run branch, its approved request and revision 1."""
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    for name, content in (files or {}).items():
        target = os.path.join(repo, name)
        if os.path.dirname(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = read_bytes(os.path.join(fixtures, "plan.txt"))
    plan_path = os.path.join(base, "approved-plan.md")
    with open(plan_path, "wb") as handle:
        handle.write(plan)
    manifest = request_document(
        hashlib.sha256(plan).hexdigest(),
        head,
        check_argv,
        allowed,
        area,
        "mode: tdd",
        "S7 guarded-operations",
        "run-operation",
        operations,
        context,
    )
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run = os.path.join(base, "run")
    os.makedirs(run)
    status, output, error = call(
        run,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "the fixture run could not be opened: " + str(status) + " " + repr(output) + " " + repr(error),
    )
    return {"base": base, "repo": repo, "run": run, "head": head, "request": manifest, "plan": plan_path}


def response_file(base, name, probabilities):
    path = os.path.join(base, name)
    write_json(path, {"answers": probabilities})
    return path


def answer(*labels):
    """The probabilities of one answer, written here so the seat is not needed."""
    return {"probabilities": dict(labels), "choice": "uncertain", "confidence": 0.5, "joint": 0.5}


def allowing(base, name="allow.json", operation_id="O-1"):
    return response_file(base, name, {operation_id: answer(("allow", 0.9), ("deny", 0.05), ("uncertain", 0.05))})


def guarded_run(base, check_argv=("python3", "-V"), allowed=("src",), operations=(), context=()):
    """A run whose attempt passed its guards, ready for the mandatory commit."""
    ctx = open_run(base, check_argv=check_argv, allowed=allowed, operations=operations, context=context)
    status, output, error = change(ctx["run"], "baseline", request_id="B-1")
    check(status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "implement-start", request_id="I-1")
    check(status == 0, "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "implement-record", "--report", os.path.join(fixtures, "workflow-report-done.md"), request_id="I-2"
    )
    check(status == 0, "implement-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write("def example():\n    return 1\n")
    status, output, error = change(ctx["run"], "guard", "--scope", "attempt", request_id="G-1")
    check(status == 0, "guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(document_of(ctx["run"])["state"] == "guarded", "the guarded run holds " + repr(document_of(ctx["run"])["state"]))
    return ctx


def open_commit(ctx, request_id="O-1"):
    return change(ctx["run"], "operation-open", "--kind", "commit", request_id=request_id)


def decide(ctx, operation_id, path, pass_number="1", request_id="O-2"):
    return change(
        ctx["run"], "operation-decide", "--pass", pass_number, "--response-file", path, request_id=request_id
    )


def execute(ctx, request_id="O-3"):
    return change(ctx["run"], "operation-execute", request_id=request_id)


def bare_remote(base, name="remote.git"):
    """A bare repository the run pushes to, under the temporary directory of the case."""
    path = os.path.join(base, name)
    subprocess.run(("git", "init", "--bare", "-q", path), check=True, capture_output=True, text=True)
    return path


def verified_run(base, name, operations, remote=None, check_argv=("python3", "-V")):
    """A run the machine walked to a sealed clean review and closed verified, ready to publish."""
    ctx = guarded_run(os.path.join(base, name), operations=operations, check_argv=check_argv)
    if remote is not None:
        git(ctx["repo"], "remote", "add", "origin", remote)
    status, output, error = open_commit(ctx, request_id="C-1")
    check(status == 0, "the verified fixture could not open its commit: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(
        ctx, "C-1", allowing(base, "allow-" + name + ".json", operation_id="C-1"), request_id="C-2"
    )
    check(status == 0, "the verified fixture could not decide its commit: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(ctx, request_id="C-3")
    check(status == 0, "the verified fixture could not commit: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "review-start", request_id="V-1")
    check(status == 0, "the verified fixture could not open its review: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "review-record", "--work", review_work(ctx), request_id="V-2"
    )
    check(status == 0, "the verified fixture could not record its review: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "verify", request_id="W-1")
    check(status == 0, "the verified fixture could not verify: " + str(status) + " " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["state"] == "verified", "the verified fixture is " + repr(document["state"]))
    ctx["verifiedHead"] = document["repo"]["head"]
    return ctx


def open_document_operation(ctx, document, name, request_id="O-1"):
    path = os.path.join(ctx["base"], name)
    write_json(path, document)
    return change(ctx["run"], "operation-open", "--operation", path, request_id=request_id)


def gh_shim(base):
    """A gh stand-in under the temporary directory: it records its argv and never reaches the net."""
    directory = os.path.join(base, "gh-bin")
    state = os.path.join(base, "gh-state")
    os.makedirs(directory, exist_ok=True)
    os.makedirs(state, exist_ok=True)
    script = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            "printf \"%s\\n\" \"$*\" >> \"$state/calls.log\"",
            "if [ \"$1 $2\" = \"pr list\" ]; then",
            "  shift 2",
            "  head=\"\"",
            "  while [ \"$#\" -gt 0 ]; do case \"$1\" in --head) head=\"$2\"; shift 2;; *) shift;; esac; done",
            "  if [ -e \"$state/pr-$head.json\" ]; then cat \"$state/pr-$head.json\"; else printf \"[]\\n\"; fi",
            "  exit 0",
            "fi",
            "if [ \"$1 $2\" = \"pr create\" ]; then",
            "  shift 2",
            "  head=\"\"",
            "  body=\"\"",
            "  while [ \"$#\" -gt 0 ]; do case \"$1\" in --head) head=\"$2\"; shift 2;; --body-file) body=\"$2\"; shift 2;; --base|--title) shift 2;; --draft) shift;; *) shift;; esac; done",
            "  if [ \"$body\" != \"\" ] && [ -e \"$body\" ]; then cp \"$body\" \"$state/published-body\"; fi",
            "  cat > \"$state/pr-$head.json\" <<JSON",
            "[{\"number\": 7, \"url\": \"https://example.invalid/repo/pull/7\", \"baseRefName\": \"main\"}]",
            "JSON",
            "  printf \"https://example.invalid/repo/pull/7\\n\"",
            "  exit 0",
            "fi",
            "printf \"the gh stand-in does not support: %s\\n\" \"$*\" >&2",
            "exit 2",
            "",
        ]
    )
    shim = os.path.join(directory, "gh")
    with open(shim, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(script)
    os.chmod(shim, 0o755)
    os.environ["PATH"] = directory + os.pathsep + os.environ.get("PATH", "")
    return state


def git_tamper_shim(base, state):
    """A git stand-in that alters the body when the guard reads the remote branch, then runs the real git."""
    real = shutil.which("git")
    check(real is not None, "T88: no git binary on PATH to stand in for")
    directory = os.path.join(base, "git-bin")
    os.makedirs(directory, exist_ok=True)
    script = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            "if [ \"$1\" = \"ls-remote\" ] && [ -e \"$state/tamper-target\" ]; then",
            "  printf \"tampered after the guard\\n\" > \"$(cat \"$state/tamper-target\")\"",
            "  : > \"$state/tampered\"",
            "  rm -f \"$state/tamper-target\"",
            "fi",
            "exec \"" + real + "\" \"$@\"",
            "",
        ]
    )
    shim = os.path.join(directory, "git")
    with open(shim, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(script)
    os.chmod(shim, 0o755)
    os.environ["PATH"] = directory + os.pathsep + os.environ.get("PATH", "")


def npm_shim(base):
    """An npm stand-in under the temporary directory: it installs a marker and never reaches the net."""
    directory = os.path.join(base, "npm-bin")
    state = os.path.join(base, "npm-state")
    os.makedirs(directory, exist_ok=True)
    os.makedirs(state, exist_ok=True)
    script = "\n".join(
        [
            "#!/usr/bin/env bash",
            "state=" + state,
            "printf \"%s\\n\" \"$*\" >> \"$state/calls.log\"",
            "if [ \"$1\" = \"install\" ]; then",
            "  : > \"$state/installed\"",
            "  exit 0",
            "fi",
            "if [ \"$1\" = \"ls\" ]; then",
            "  if [ -e \"$state/installed\" ]; then exit 0; else exit 1; fi",
            "fi",
            "printf \"the npm stand-in does not support: %s\\n\" \"$*\" >&2",
            "exit 2",
            "",
        ]
    )
    shim = os.path.join(directory, "npm")
    with open(shim, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(script)
    os.chmod(shim, 0o755)
    os.environ["PATH"] = directory + os.pathsep + os.environ.get("PATH", "")
    return state


def published_run(base, name, operations, check_argv=("python3", "-V")):
    """A verified run whose approved push already published the run branch."""
    remote = bare_remote(base, name + ".git")
    ctx = verified_run(base, name, operations, remote=remote, check_argv=check_argv)
    git(ctx["repo"], "branch", "main", ctx["head"])
    status, output, error = open_document_operation(ctx, operations[0], name + "-push.json", request_id="O-P")
    check(status == 0, "the published fixture could not open its push: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(ctx, "O-P", allowing(base, "allow-" + name + "-push.json", operation_id="O-P"), request_id="O-Q")
    check(status == 0, "the published fixture could not decide its push: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(ctx, request_id="O-R2")
    check(status == 0, "the published fixture could not push: " + str(status) + " " + repr(output) + " " + repr(error))
    return ctx


def published_operations(body_file="pr-body.md"):
    """The push and the open-pr operation of a published run, in the order the run executes them."""
    push = {"kind": "push", "operationId": "O-P", "remote": "origin"}
    pull = {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": body_file}
    return push, pull


def code_of(output):
    try:
        return json.loads(output).get("code")
    except ValueError:
        return None
'

expect "atelier operation T38: an allowed commit moves the registered head exactly once" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t38-")
try:
    ctx = guarded_run(base)
    status, output, error = open_commit(ctx)
    check(status == 0, "T38: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["operation"]["kind"] == "commit", "T38: the opening names " + repr(receipt["operation"]))
    check(receipt["operation"]["operationId"] == "O-1", "T38: the opening is " + repr(receipt["operation"]))
    check(receipt["outcome"] == "advanced", "T38: the opening carries " + repr(receipt["outcome"]))
    document = document_of(ctx["run"])
    pending = document["pendingOperation"]
    check(pending is not None, "T38: the opening registered no pending operation")
    check(pending["state"] == "guarded", "T38: the pending operation carries " + repr(pending["state"]))
    check(pending["guard"]["status"] == "passed", "T38: the frozen guard is " + repr(pending["guard"]))
    check(pending["request"]["operationId"] == "O-1", "T38: the frozen request is " + repr(pending["request"]))
    check(len(pending["projection"]["sha256"]) == 64, "T38: the projection is " + repr(pending["projection"]))
    check(pending["projection"]["includedFiles"] == ["src/example.py"], "T38: the projection carries " + repr(pending["projection"]))
    check(pending["decisions"] == [], "T38: the opening decided " + repr(pending["decisions"]))
    check(pending["intent"] is None and pending["result"] is None, "T38: the opening wrote " + repr(pending))

    path = allowing(base)
    status, output, error = decide(ctx, "O-1", path)
    check(status == 0, "T38: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    evidence = receipt["decision"]
    check(evidence["labels"]["O-1"] == "allow", "T38: the label is " + repr(evidence["labels"]))
    check(evidence["threshold"] == 0.7, "T38: the threshold is " + repr(evidence["threshold"]))
    check(evidence["source"] == "response-file" and evidence["model"] is None, "T38: the source is " + repr(evidence))
    check(evidence["pass"] == 1, "T38: the pass is " + repr(evidence["pass"]))
    check(evidence["projection"]["sha256"] == pending["projection"]["sha256"], "T38: the decision sent another projection")
    document = document_of(ctx["run"])
    pending = document["pendingOperation"]
    check(len(pending["decisions"]) == 1, "T38: the run holds " + repr(pending["decisions"]))
    check(pending["intent"] is not None, "T38: the allow registered no execution intent")
    check(pending["intent"]["operationId"] == "O-1", "T38: the intent is " + repr(pending["intent"]))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T38: the decision moved HEAD")

    status, output, error = execute(ctx)
    check(status == 0, "T38: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    head = git(ctx["repo"], "rev-parse", "HEAD")
    check(head != ctx["head"], "T38: the commit left HEAD at " + head)
    check(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", "T38: the operation made more than one commit")
    check(git(ctx["repo"], "rev-parse", "HEAD^") == ctx["head"], "T38: the commit is not the child of the sealed base")
    check(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", "T38: the tree is not clean")
    check("O-1" in git(ctx["repo"], "log", "-1", "--format=%B"), "T38: the commit message does not carry the operation id")
    document = document_of(ctx["run"])
    check(document["state"] == "guarded", "T38: the commit left the run in " + repr(document["state"]))
    check(document["repo"]["head"] == head, "T38: the registered head is " + repr(document["repo"]["head"]))
    check(document["attempt"]["commitReceipt"] == "O-3", "T38: the attempt registered " + repr(document["attempt"]["commitReceipt"]))
    pending = document["pendingOperation"]
    check(pending["result"]["status"] == "executed", "T38: the result is " + repr(pending["result"]))
    check(pending["result"]["probe"] == "present", "T38: the post-state is " + repr(pending["result"]))
    sealed_receipt = json.loads(output)
    check(sealed_receipt["operation"]["status"] == "executed", "T38: the receipt names " + repr(sealed_receipt["operation"]))
    check(sealed_receipt["operation"]["postStateSha256"] == pending["result"]["postStateSha256"], "T38: the receipt post-state is not the recorded one")
    sealed_bytes = read_bytes(os.path.join(ctx["run"], "run.json"))
    sealed_revision = str(document["revision"])

    status, output, error = call(
        ctx["run"], "operation-execute", "--request-id", "O-3", "--expected-revision", sealed_revision
    )
    check(status == 0, "T38: the replay exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(json.loads(output) == sealed_receipt, "T38: the replay printed " + repr(output))
    check(read_bytes(os.path.join(ctx["run"], "run.json")) == sealed_bytes, "T38: the replay changed the document")
    check(git(ctx["repo"], "rev-parse", "HEAD") == head, "T38: the replay moved HEAD")
    check(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", "T38: the replay made a second commit")
    print("the allowed commit moved the registered head once and its replay reproduced the document")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T39: an allow does not execute against changed or failed evidence" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t39-")
try:
    # The head moved after the seat allowed the commit: nothing is committed on top of it.
    moved = guarded_run(os.path.join(base, "moved"))
    status, output, error = open_commit(moved)
    check(status == 0, "T39: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = decide(moved, "O-1", allowing(base, "allow-moved.json"))
    check(status == 0, "T39: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error))
    outside = commit(moved["repo"], "someone else moved the head")
    status, output, error = execute(moved)
    check(status == 1, "T39: the execute over a moved head exited " + str(status) + ": " + repr(output))
    check(
        code_of(output) in ("WORKSPACE_MISMATCH", "INVALID_TRANSITION"),
        "T39: the moved head carries " + repr(code_of(output)),
    )
    check(git(moved["repo"], "rev-parse", "HEAD") == outside, "T39: the machine committed over the moved head")
    check(
        git(moved["repo"], "rev-list", "--count", moved["head"] + "..HEAD") == "1",
        "T39: the machine made a commit of its own",
    )
    check(git(moved["repo"], "log", "-1", "--format=%s") == "someone else moved the head", "T39: the head is not the outside commit")
    document = document_of(moved["run"])
    check(document["state"] == "guarded", "T39: the refused execute left " + repr(document["state"]))
    check(document["pendingOperation"]["result"] is None, "T39: the refused execute recorded " + repr(document["pendingOperation"]["result"]))

    # The approved check turned red after the allow: the guard code of the check comes back.
    red = guarded_run(
        os.path.join(base, "red"),
        check_argv=("python3", "-c", "import os, sys; sys.exit(1 if os.path.exists(\"src/red.txt\") else 0)"),
    )
    status, output, error = open_commit(red)
    check(status == 0, "T39: the red fixture could not open its operation: " + repr(output) + " " + repr(error))
    status, output, error = decide(red, "O-1", allowing(base, "allow-red.json"))
    check(status == 0, "T39: the red fixture could not decide: " + repr(output) + " " + repr(error))
    with open(os.path.join(red["repo"], "src", "red.txt"), "w", encoding="utf-8") as handle:
        handle.write("the check now fails\n")
    status, output, error = execute(red)
    check(status == 1, "T39: the execute over a red check exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "CHECK_FAILED", "T39: the red check carries " + repr(code_of(output)))
    check(git(red["repo"], "rev-parse", "HEAD") == red["head"], "T39: the machine committed with a red check")
    check(document_of(red["run"])["pendingOperation"]["result"] is None, "T39: the red check recorded a result")

    # The measured diff changed after the allow: the evidence the seat saw is not the evidence now.
    changed = guarded_run(os.path.join(base, "changed"))
    status, output, error = open_commit(changed)
    check(status == 0, "T39: the changed fixture could not open its operation: " + repr(output) + " " + repr(error))
    status, output, error = decide(changed, "O-1", allowing(base, "allow-changed.json"))
    check(status == 0, "T39: the changed fixture could not decide: " + repr(output) + " " + repr(error))
    frozen_sha256 = document_of(changed["run"])["pendingOperation"]["frozenSha256"]
    with open(os.path.join(changed["repo"], "src", "example.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# a line the seat never saw\n")
    status, output, error = execute(changed)
    check(status == 1, "T39: the execute over changed evidence exited " + str(status) + ": " + repr(output))
    check(
        code_of(output) in ("WORKSPACE_MISMATCH", "DIFF_INVALID", "CHECK_FAILED"),
        "T39: the changed evidence carries " + repr(code_of(output)),
    )
    check(git(changed["repo"], "rev-parse", "HEAD") == changed["head"], "T39: the machine committed changed evidence")
    document = document_of(changed["run"])
    check(document["pendingOperation"]["result"] is None, "T39: the changed evidence recorded a result")
    check(document["pendingOperation"]["frozenSha256"] == frozen_sha256, "T39: the frozen evidence moved")
    check(document["state"] == "guarded", "T39: the changed evidence left " + repr(document["state"]))
    print("an allow never ran against a moved head, a red check or changed evidence")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T40: a decisive denial stops the mandatory commit and closes in failure" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t40-")
try:
    ctx = guarded_run(base)
    status, output, error = open_commit(ctx)
    check(status == 0, "T40: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    denial = response_file(base, "deny.json", {"O-1": answer(("allow", 0.05), ("deny", 0.9), ("uncertain", 0.05))})
    status, output, error = decide(ctx, "O-1", denial)
    check(status == 1, "T40: the denial exited " + str(status) + ": " + repr(output))
    receipt = json.loads(output)
    check(receipt["code"] == "CONFIRMATION_DENIED", "T40: the denial carries " + repr(receipt["code"]))
    check(receipt["outcome"] == "rejected", "T40: the denial outcome is " + repr(receipt["outcome"]))
    check(receipt["decision"]["labels"]["O-1"] == "deny", "T40: the denial label is " + repr(receipt["decision"]["labels"]))
    check(receipt["operation"]["status"] == "denied", "T40: the denial operation is " + repr(receipt["operation"]))
    document = document_of(ctx["run"])
    check(document["state"] == "failed", "T40: the denial left " + repr(document["state"]))
    check(document["verdict"] == "failed", "T40: the denial left the verdict " + repr(document["verdict"]))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T40: the denial committed anyway")
    check(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "0", "T40: the denial left commits behind")
    pending = document["pendingOperation"]
    check(len(pending["decisions"]) == 1, "T40: the denial recorded " + repr(pending["decisions"]))
    check(pending["intent"] is None, "T40: the denial recorded an intent: " + repr(pending["intent"]))
    check(pending["result"] is None, "T40: the denial recorded " + repr(pending["result"]))
    sealed_revision = str(document["revision"])

    status, output, error = execute(ctx, request_id="O-4")
    check(status == 1, "T40: the execute after the denial exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "RUN_COMPLETED", "T40: the execute after the denial carries " + repr(code_of(output)))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T40: the execute after the denial committed")
    document = document_of(ctx["run"])
    check(document["state"] == "failed" and document["verdict"] == "failed", "T40: the terminal state moved")
    check(document["revision"] == int(sealed_revision) + 1, "T40: the refused execute left revision " + repr(document["revision"]))
    check(document["pendingOperation"]["result"] is None, "T40: the refused execute recorded a result")
    print("a decisive denial closed the run in failure and the mandatory commit never ran")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T41: the delete guard runs before the model and removes exactly those files" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t41-")
try:
    def delete_fixture(name, paths, context=("ctx.txt",)):
        """A baselined run whose request approved one delete of exactly those paths."""
        operation = {"kind": "delete", "operationId": "O-1", "paths": list(paths)}
        ctx = open_run(
            os.path.join(base, name),
            allowed=("src", "notes.txt"),
            operations=(operation,),
            context=context,
            files={"outside/data.txt": "outside the scope\n", "ctx.txt": "the context of the step\n", "src/keep.py": "def keep():\n    return 1\n"},
        )
        status, output, error = change(ctx["run"], "baseline", request_id="B-1")
        check(status == 0, "T41: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
        return ctx, operation

    def open_delete(ctx, operation, name):
        path = os.path.join(ctx["base"], name)
        write_json(path, operation)
        return change(ctx["run"], "operation-open", "--operation", path, request_id="O-1")

    # A path outside the approved scope is refused before any answer is read.
    outside, outside_operation = delete_fixture("outside", ("outside/data.txt",))
    status, output, error = open_delete(outside, outside_operation, "outside.json")
    check(status == 1, "T41: the outside path exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DIFF_OUTSIDE_PATHS", "T41: the outside path carries " + repr(code_of(output)))
    check(document_of(outside["run"])["pendingOperation"] is None, "T41: the outside path opened an operation")
    check(os.path.exists(os.path.join(outside["repo"], "outside", "data.txt")), "T41: the outside path was removed by the refusal")

    # A path the step declares as context is never a path the operation may remove.
    inside_context, context_operation = delete_fixture("context", ("ctx.txt",))
    status, output, error = open_delete(inside_context, context_operation, "context.json")
    check(status == 1, "T41: the context path exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DIFF_OUTSIDE_PATHS", "T41: the context path carries " + repr(code_of(output)))
    check(document_of(inside_context["run"])["pendingOperation"] is None, "T41: the context path opened an operation")
    check(os.path.exists(os.path.join(inside_context["repo"], "ctx.txt")), "T41: the context path was removed by the refusal")

    # A file that is not clean in HEAD is refused, and the model is never asked.
    dirty, dirty_operation = delete_fixture("dirty", ("notes.txt",))
    with open(os.path.join(dirty["repo"], "notes.txt"), "a", encoding="utf-8") as handle:
        handle.write("a change the run did not register\n")
    status, output, error = open_delete(dirty, dirty_operation, "dirty.json")
    check(status == 1, "T41: the dirty file exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "WORKSPACE_MISMATCH", "T41: the dirty file carries " + repr(code_of(output)))
    check(document_of(dirty["run"])["pendingOperation"] is None, "T41: the dirty file opened an operation")
    check(os.path.exists(os.path.join(dirty["repo"], "notes.txt")), "T41: the dirty file was removed by the refusal")

    # A clean allowed delete with an allow removes exactly the named files.
    valid, valid_operation = delete_fixture("valid", ("notes.txt",))
    status, output, error = open_delete(valid, valid_operation, "valid.json")
    check(status == 0, "T41: the valid delete could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    check(json.loads(output)["operation"]["kind"] == "delete", "T41: the valid opening is " + repr(output))
    status, output, error = decide(valid, "O-1", allowing(base, "allow-delete.json"))
    check(status == 0, "T41: the valid delete could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(valid)
    check(status == 0, "T41: the valid delete exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(not os.path.exists(os.path.join(valid["repo"], "notes.txt")), "T41: the named file is still on disk")
    check(os.path.exists(os.path.join(valid["repo"], "src", "keep.py")), "T41: the delete removed a file nobody named")
    check(os.path.exists(os.path.join(valid["repo"], "outside", "data.txt")), "T41: the delete removed an outside file")
    status_lines = git(valid["repo"], "status", "--porcelain", "--untracked-files=all").splitlines()
    check("D  notes.txt" in status_lines, "T41: the index holds " + repr(status_lines))
    check(len(status_lines) == 1, "T41: the delete left " + repr(status_lines))
    document = document_of(valid["run"])
    check(document["state"] == "baselined", "T41: the delete left the run in " + repr(document["state"]))
    check(
        document["pendingOperation"]["result"]["status"] == "executed",
        "T41: the delete recorded " + repr(document["pendingOperation"]["result"]),
    )
    check(
        document["pendingOperation"]["result"]["command"] == ["git", "rm", "--", "notes.txt"],
        "T41: the delete ran " + repr(document["pendingOperation"]["result"]["command"]),
    )
    print("the delete guard refused scope, context and dirty files before any model, and removed exactly the approved files")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T42: the push accepts only the registered run branch and an unforced refspec" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t42-")
try:
    push = {"kind": "push", "operationId": "O-1", "remote": "origin"}

    # Another branch is not the branch the run registered.
    other = verified_run(base, "branch", (push,), remote=bare_remote(base, "branch.git"))
    git(other["repo"], "checkout", "-q", "-b", "another-branch")
    status, output, error = open_document_operation(other, push, "branch.json")
    check(status == 1, "T42: another branch exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "WORKSPACE_MISMATCH", "T42: another branch carries " + repr(code_of(output)))

    # A forced push is not a form the contract holds.
    forced = verified_run(base, "force", (push,), remote=bare_remote(base, "force.git"))
    status, output, error = open_document_operation(
        forced, {"kind": "push", "operationId": "O-1", "remote": "origin", "force": True}, "force.json"
    )
    check(status == 1, "T42: the forced push exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T42: the forced push carries " + repr(code_of(output)))

    # A refspec of the caller is not a form the contract holds either.
    refspec = verified_run(base, "refspec", (push,), remote=bare_remote(base, "refspec.git"))
    status, output, error = open_document_operation(
        refspec,
        {"kind": "push", "operationId": "O-1", "remote": "origin", "refspec": "main:main"},
        "refspec.json",
    )
    check(status == 1, "T42: the refspec exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T42: the refspec carries " + repr(code_of(output)))

    # Another remote is not the remote the run approved.
    elsewhere = {"kind": "push", "operationId": "O-1", "remote": "backup"}
    backup = verified_run(base, "remote", (elsewhere,), remote=bare_remote(base, "remote.git"))
    git(backup["repo"], "remote", "add", "backup", os.path.join(base, "remote.git"))
    status, output, error = open_document_operation(backup, elsewhere, "remote.json")
    check(status == 1, "T42: another remote exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T42: another remote carries " + repr(code_of(output)))

    # The approved push publishes the run branch with exactly one refspec, and nothing else.
    valid = verified_run(base, "valid", (push,), remote=bare_remote(base, "valid.git"))
    status, output, error = open_document_operation(valid, push, "valid.json")
    check(status == 0, "T42: the valid push could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(valid, "O-1", allowing(base, "allow-push.json"))
    check(status == 0, "T42: the valid push could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(valid)
    check(status == 0, "T42: the valid push exited " + str(status) + ": " + repr(output) + " " + repr(error))
    remote_head = git(os.path.join(base, "valid.git"), "rev-parse", "refs/heads/run-branch")
    check(remote_head == valid["verifiedHead"], "T42: the remote branch is at " + remote_head)
    document = document_of(valid["run"])
    result = document["pendingOperation"]["result"]
    check(result["status"] == "executed", "T42: the push recorded " + repr(result))
    check(
        result["command"] == ["git", "push", "origin", "run-branch:run-branch"],
        "T42: the push ran " + repr(result["command"]),
    )
    check(result["probe"] == "present", "T42: the push post-state is " + repr(result))
    check(document["state"] == "verified", "T42: the push left the run in " + repr(document["state"]))
    print("the push accepted only the registered branch, remote and unforced refspec, and published once")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T43: the rebase invalidates the review without resetting its repair budget" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t43-")
try:
    def advance_base(ctx):
        """A base branch at the sealed base commit, advanced by one commit of its own."""
        git(ctx["repo"], "branch", "main", ctx["head"])
        git(ctx["repo"], "checkout", "-q", "main")
        with open(os.path.join(ctx["repo"], "main.txt"), "w", encoding="utf-8") as handle:
            handle.write("the base moved\n")
        git(ctx["repo"], "add", "-A")
        git(ctx["repo"], "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "advance the base")
        tip = git(ctx["repo"], "rev-parse", "main")
        git(ctx["repo"], "checkout", "-q", "run-branch")
        return tip

    rebase = {"kind": "rebase", "operationId": "O-1", "baseRef": "main"}

    # Another base is not one the run approved.
    elsewhere = verified_run(base, "base", (rebase,))
    advance_base(elsewhere)
    status, output, error = open_document_operation(
        elsewhere, {"kind": "rebase", "operationId": "O-1", "baseRef": "side"}, "base.json"
    )
    check(status == 1, "T43: another base exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T43: another base carries " + repr(code_of(output)))

    # An approved base the run branch does not come from is refused by the guard.
    unrelated = verified_run(base, "unrelated", ({"kind": "rebase", "operationId": "O-1", "baseRef": "side"},))
    git(unrelated["repo"], "checkout", "-q", "--orphan", "side")
    with open(os.path.join(unrelated["repo"], "side.txt"), "w", encoding="utf-8") as handle:
        handle.write("a history of its own\n")
    git(unrelated["repo"], "add", "side.txt")
    git(unrelated["repo"], "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "side")
    git(unrelated["repo"], "checkout", "-q", "run-branch")
    status, output, error = open_document_operation(
        unrelated, {"kind": "rebase", "operationId": "O-1", "baseRef": "side"}, "unrelated.json"
    )
    check(status == 1, "T43: the unrelated base exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "WORKSPACE_MISMATCH", "T43: the unrelated base carries " + repr(code_of(output)))

    # Another branch is not the branch the run registered.
    other = verified_run(base, "branch", (rebase,))
    advance_base(other)
    git(other["repo"], "checkout", "-q", "-b", "another-branch")
    status, output, error = open_document_operation(other, rebase, "branch.json")
    check(status == 1, "T43: another branch exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "WORKSPACE_MISMATCH", "T43: another branch carries " + repr(code_of(output)))

    # The approved rebase turns the verified run back to guarded and keeps its repair budget.
    valid = verified_run(base, "valid", (rebase,))
    tip = advance_base(valid)
    document = document_of(valid["run"])
    before = dict(document["attempts"])
    revision_before = document["revision"]
    status, output, error = open_document_operation(valid, rebase, "valid.json")
    check(status == 0, "T43: the valid rebase could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(valid, "O-1", allowing(base, "allow-rebase.json"))
    check(status == 0, "T43: the valid rebase could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(valid)
    check(status == 0, "T43: the valid rebase exited " + str(status) + ": " + repr(output) + " " + repr(error))
    head = git(valid["repo"], "rev-parse", "HEAD")
    check(head != valid["verifiedHead"], "T43: the rebase did not move HEAD")
    check(git(valid["repo"], "rev-parse", "HEAD^") == tip, "T43: the rebased head is not the child of the new base")
    document = document_of(valid["run"])
    check(document["state"] == "guarded", "T43: the rebase left the run in " + repr(document["state"]))
    check(document["review"] is None, "T43: the rebase kept the review " + repr(document["review"]))
    check(document["verdict"] is None, "T43: the rebase kept the verdict " + repr(document["verdict"]))
    check(document["attempts"]["repair"] == before["repair"], "T43: the rebase reset the repair count to " + repr(document["attempts"]))
    check(
        {key: document["attempts"][key] for key in ("implementation", "repair", "review")}
        == {key: before[key] for key in ("implementation", "repair", "review")},
        "T43: the rebase moved the counters to " + repr(document["attempts"]),
    )
    check(document["repo"]["head"] == head, "T43: the registered head is " + repr(document["repo"]["head"]))
    check(document["revision"] == revision_before + 3, "T43: the rebase left revision " + repr(document["revision"]))
    check(
        document["pendingOperation"]["result"]["command"] == ["git", "rebase", "main"],
        "T43: the rebase ran " + repr(document["pendingOperation"]["result"]["command"]),
    )
    print("the rebase accepted only the registered branch and the approved base, and invalidated the old review")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T44: the pull request is a draft of the registered branch against the registered base" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
import atelier_machine

base = tempfile.mkdtemp(prefix="atelier-operation-t44-")
try:
    push, pull = published_operations()

    def place_body(ctx):
        status, output, error = call(ctx["run"], "pr-body")
        check(status == 0, "T44: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))

    state = gh_shim(base)

    # Not a single merge variant exists in the closed contract.
    check("merge" not in atelier_machine.OPERATION_KINDS, "T44: the contract carries " + repr(atelier_machine.OPERATION_KINDS))
    check(
        sorted(atelier_machine.OPERATION_KINDS) == ["commit", "delete", "global-install", "open-pr", "push", "rebase"],
        "T44: the kinds are " + repr(atelier_machine.OPERATION_KINDS),
    )
    refused_merge = atelier_machine.parse_operation({"kind": "merge", "operationId": "O-1", "ref": "main"})
    check(isinstance(refused_merge, atelier_machine.Failure), "T44: the contract parsed a merge")
    check(refused_merge.code == "TOOL_REFUSED", "T44: the merge carries " + repr(refused_merge.code))

    # A pull request that already exists for the branch is not opened twice.
    existing = published_run(base, "existing", (push, pull))
    place_body(existing)
    with open(os.path.join(state, "pr-run-branch.json"), "w", encoding="utf-8") as handle:
        handle.write("[{\"number\": 3, \"url\": \"https://example.invalid/repo/pull/3\", \"baseRefName\": \"main\"}]\n")
    status, output, error = open_document_operation(existing, pull, "existing.json")
    check(status == 1, "T44: the existing pull request exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T44: the existing pull request carries " + repr(code_of(output)) + " " + repr(output))
    os.remove(os.path.join(state, "pr-run-branch.json"))

    # A base of its own is not a form the contract holds.
    another_base = published_run(base, "another", (push, pull))
    status, output, error = open_document_operation(
        another_base, {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": "pr-body.md", "base": "develop"}, "another.json"
    )
    check(status == 1, "T44: another base exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T44: another base carries " + repr(code_of(output)))

    # A dirty tree, a red check and a run that is not verified are refused before the tool.
    dirty = published_run(base, "dirty", (push, pull))
    place_body(dirty)
    with open(os.path.join(dirty["repo"], "src", "dirty.txt"), "w", encoding="utf-8") as handle:
        handle.write("not committed\n")
    status, output, error = open_document_operation(dirty, pull, "dirty.json")
    check(status == 1, "T44: the dirty tree exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "WORKSPACE_MISMATCH", "T44: the dirty tree carries " + repr(code_of(output)))
    os.remove(os.path.join(dirty["repo"], "src", "dirty.txt"))

    red = published_run(
        base,
        "red",
        (push, pull),
        check_argv=(
            "python3",
            "-c",
            "import subprocess, sys; sys.exit(subprocess.run([\"git\", \"config\", \"--get\", \"atelier.red\"]).returncode == 0)",
        ),
    )
    git(red["repo"], "config", "atelier.red", "1")
    place_body(red)
    status, output, error = open_document_operation(red, pull, "red.json")
    check(status == 1, "T44: the red check exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "CHECK_FAILED", "T44: the red check carries " + repr(code_of(output)) + " " + repr(error))

    guarded = guarded_run(os.path.join(base, "guarded"), operations=(pull,))
    status, output, error = open_document_operation(guarded, pull, "guarded.json")
    check(status == 1, "T44: the unverified run exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T44: the unverified run carries " + repr(code_of(output)))

    # The verified run with its push registered opens one draft against the registered base.
    valid = published_run(base, "valid", (push, pull))
    place_body(valid)
    status, output, error = open_document_operation(valid, pull, "valid.json")
    check(status == 0, "T44: the valid pull request could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(valid, "O-1", allowing(base, "allow-pr.json"))
    check(status == 0, "T44: the valid pull request could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(valid)
    check(status == 0, "T44: the valid pull request exited " + str(status) + ": " + repr(output) + " " + repr(error))
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    check(len(creates) == 1, "T44: the tool was called " + repr(creates))
    check(
        creates[0]
        == "pr create --draft --head run-branch --base main --title the run --body-file "
        + os.path.join(valid["run"], "pr-body.md"),
        "T44: the tool was called with " + repr(creates[0]),
    )
    document = document_of(valid["run"])
    result = document["pendingOperation"]["result"]
    check(result["status"] == "executed", "T44: the pull request recorded " + repr(result))
    check(result["pr"]["number"] == 7, "T44: the pull request recorded " + repr(result))
    check(result["pr"]["url"] == "https://example.invalid/repo/pull/7", "T44: the pull request recorded " + repr(result))
    check(result["pr"]["base"] == "main", "T44: the pull request recorded " + repr(result))
    check(document["state"] == "completed", "T44: the pull request left the run in " + repr(document["state"]))
    check(document["verdict"] == "verified", "T44: the pull request left the verdict " + repr(document["verdict"]))
    print("the draft pull request went out of the registered branch against the registered base, and no merge exists")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T45: the global install is pinned and the uninstall never reaches the model" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t45-")
try:
    def install_operation(argv, verify=None):
        return {
            "kind": "global-install",
            "operationId": "O-1",
            "argv": list(argv),
            "verifyArgv": list(
                verify or ("npm", "ls", "--global", "example-tool@1.2.3", "--depth=0")
            ),
        }

    pinned = install_operation(("npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"))

    def initialized(name, operation):
        ctx = open_run(os.path.join(base, name), operations=(operation,))
        check(document_of(ctx["run"])["state"] == "initialized", "T45: the fixture is not initialized")
        return ctx

    def open_install(ctx, operation, name, request_id="O-1"):
        path = os.path.join(ctx["base"], name)
        write_json(path, operation)
        return change(ctx["run"], "operation-open", "--operation", path, request_id=request_id)

    state = npm_shim(base)

    # An argument vector the run did not approve never reaches the tool or the model.
    denying = initialized("argv", pinned)
    status, output, error = open_install(
        denying, install_operation(("npm", "install", "--global", "other-tool@1.2.3", "--ignore-scripts")), "argv.json"
    )
    check(status == 1, "T45: the unapproved argv exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T45: the unapproved argv carries " + repr(code_of(output)) + " " + repr(error))

    # A range instead of an exact version is not a pinned install.
    floating = initialized("floating", install_operation(("npm", "install", "--global", "example-tool@latest", "--ignore-scripts")))
    status, output, error = open_install(
        floating, install_operation(("npm", "install", "--global", "example-tool@latest", "--ignore-scripts")), "floating.json"
    )
    check(status == 1, "T45: the floating version exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T45: the floating version carries " + repr(code_of(output)))

    # Lifecycle scripts are not approved by this contract.
    scripts = initialized("scripts", install_operation(("npm", "install", "--global", "example-tool@1.2.3")))
    status, output, error = open_install(
        scripts, install_operation(("npm", "install", "--global", "example-tool@1.2.3")), "scripts.json"
    )
    check(status == 1, "T45: the lifecycle scripts exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T45: the lifecycle scripts carry " + repr(code_of(output)))

    # A global uninstall is handled by a person and is refused before any model.
    removal = install_operation(("npm", "uninstall", "--global", "example-tool@1.2.3"))
    uninstall = initialized("uninstall", removal)
    status, output, error = open_install(uninstall, removal, "uninstall.json")
    check(status == 1, "T45: the uninstall exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T45: the uninstall carries " + repr(code_of(output)))
    status, output, error = open_install(
        uninstall,
        {"kind": "global-uninstall", "operationId": "O-1", "argv": ["npm", "uninstall", "--global", "example-tool@1.2.3"]},
        "kind.json",
        request_id="O-2",
    )
    check(status == 1, "T45: the uninstall kind exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TOOL_REFUSED", "T45: the uninstall kind carries " + repr(code_of(output)))
    for fixture in (denying, floating, scripts, uninstall):
        check(document_of(fixture["run"])["pendingOperation"] is None, "T45: a refusal opened an operation")
        check(document_of(fixture["run"])["state"] == "initialized", "T45: a refusal moved the run")
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8") if os.path.exists(os.path.join(state, "calls.log")) else ""
    check(calls == "", "T45: the tool ran for a refused install: " + repr(calls))

    # The approved pinned install runs once and its own probe turns green.
    valid = initialized("valid", pinned)
    status, output, error = open_install(valid, pinned, "valid.json")
    check(status == 0, "T45: the pinned install could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(valid, "O-1", allowing(base, "allow-install.json"))
    check(status == 0, "T45: the pinned install could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(valid)
    check(status == 0, "T45: the pinned install exited " + str(status) + ": " + repr(output) + " " + repr(error))
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    installs = [line for line in calls if line.startswith("install")]
    check(len(installs) == 1, "T45: the tool installed " + repr(installs))
    check(
        installs[0] == "install --global example-tool@1.2.3 --ignore-scripts",
        "T45: the tool ran " + repr(installs[0]),
    )
    checks = [line for line in calls if line.startswith("ls")]
    check(len(checks) == 4, "T45: the verify probe ran " + repr(checks))
    check(
        all(line == "ls --global example-tool@1.2.3 --depth=0" for line in checks),
        "T45: the verify probe ran " + repr(checks),
    )
    document = document_of(valid["run"])
    result = document["pendingOperation"]["result"]
    check(result["status"] == "executed", "T45: the install recorded " + repr(result))
    check(result["probe"] == "present", "T45: the install post-state is " + repr(result))
    check(result["command"] == ["npm", "install", "--global", "example-tool@1.2.3", "--ignore-scripts"], "T45: the install ran " + repr(result["command"]))
    check(document["state"] == "initialized", "T45: the install left the run in " + repr(document["state"]))
    print("the pinned install ran once and its probe turned green, and no uninstall reached the tool or the model")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier operation T46: an execution intent is reconciled without repeating its effect" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t46-")
try:
    # The commit happened while the document still carried only the intent.
    crashed_commit = guarded_run(os.path.join(base, "commit"))
    status, output, error = open_commit(crashed_commit)
    check(status == 0, "T46: the commit fixture could not open: " + repr(output) + " " + repr(error))
    status, output, error = decide(crashed_commit, "O-1", allowing(base, "allow-commit.json"))
    check(status == 0, "T46: the commit fixture could not decide: " + repr(output) + " " + repr(error))
    pending = document_of(crashed_commit["run"])["pendingOperation"]
    check(pending["intent"] is not None and pending["result"] is None, "T46: the intent is " + repr(pending))
    git(crashed_commit["repo"], "add", "-A")
    git(
        crashed_commit["repo"],
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        pending["request"]["message"],
    )
    crashed_head = git(crashed_commit["repo"], "rev-parse", "HEAD")
    status, output, error = execute(crashed_commit, request_id="O-9")
    check(status == 0, "T46: the commit reconciliation exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["operation"]["status"] == "reconciled", "T46: the commit records " + repr(receipt["operation"]))
    document = document_of(crashed_commit["run"])
    result = document["pendingOperation"]["result"]
    check(result["status"] == "reconciled", "T46: the commit result is " + repr(result))
    check(result["command"] == [], "T46: the reconciliation ran " + repr(result["command"]))
    check(git(crashed_commit["repo"], "rev-parse", "HEAD") == crashed_head, "T46: the reconciliation committed again")
    check(
        git(crashed_commit["repo"], "rev-list", "--count", crashed_commit["head"] + "..HEAD") == "1",
        "T46: the reconciliation left a second commit",
    )
    check(document["repo"]["head"] == crashed_head, "T46: the registered head is " + repr(document["repo"]["head"]))
    check(document["state"] == "guarded", "T46: the reconciliation left " + repr(document["state"]))

    # The push happened while the document still carried only the intent.
    push = {"kind": "push", "operationId": "O-1", "remote": "origin"}
    crashed_push = verified_run(os.path.join(base, "push"), "push", (push,), remote=bare_remote(base, "push.git"))
    status, output, error = open_document_operation(crashed_push, push, "push.json")
    check(status == 0, "T46: the push fixture could not open: " + repr(output) + " " + repr(error))
    status, output, error = decide(crashed_push, "O-1", allowing(base, "allow-push.json"))
    check(status == 0, "T46: the push fixture could not decide: " + repr(output) + " " + repr(error))
    git(crashed_push["repo"], "push", "origin", "run-branch:run-branch")
    status, output, error = execute(crashed_push, request_id="O-9")
    check(status == 0, "T46: the push reconciliation exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(crashed_push["run"])
    result = document["pendingOperation"]["result"]
    check(result["status"] == "reconciled", "T46: the push result is " + repr(result))
    check(result["command"] == [], "T46: the reconciliation pushed again: " + repr(result["command"]))
    check(result["probe"] == "present", "T46: the push post-state is " + repr(result))
    check(
        git(os.path.join(base, "push.git"), "rev-parse", "refs/heads/run-branch") == crashed_push["verifiedHead"],
        "T46: the remote branch moved",
    )

    # The delete happened while the document still carried only the intent.
    removal = {"kind": "delete", "operationId": "O-1", "paths": ["notes.txt"]}
    crashed_delete = open_run(os.path.join(base, "delete"), allowed=("src", "notes.txt"), operations=(removal,))
    status, output, error = change(crashed_delete["run"], "baseline", request_id="B-1")
    check(status == 0, "T46: the delete fixture could not baseline: " + repr(output) + " " + repr(error))
    status, output, error = open_document_operation(crashed_delete, removal, "delete.json")
    check(status == 0, "T46: the delete fixture could not open: " + repr(output) + " " + repr(error))
    status, output, error = decide(crashed_delete, "O-1", allowing(base, "allow-delete.json"))
    check(status == 0, "T46: the delete fixture could not decide: " + repr(output) + " " + repr(error))
    git(crashed_delete["repo"], "rm", "--", "notes.txt")
    status, output, error = execute(crashed_delete, request_id="O-9")
    check(status == 0, "T46: the delete reconciliation exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(crashed_delete["run"])
    result = document["pendingOperation"]["result"]
    check(result["status"] == "reconciled", "T46: the delete result is " + repr(result))
    check(result["command"] == [], "T46: the reconciliation removed again: " + repr(result["command"]))
    check(not os.path.exists(os.path.join(crashed_delete["repo"], "notes.txt")), "T46: the deleted file came back")

    # A rebase whose post-state cannot be established stops for a person instead of repeating.
    rebase = {"kind": "rebase", "operationId": "O-1", "baseRef": "main"}
    crashed_rebase = verified_run(os.path.join(base, "rebase"), "rebase", (rebase,))
    git(crashed_rebase["repo"], "branch", "main", crashed_rebase["head"])
    git(crashed_rebase["repo"], "checkout", "-q", "main")
    with open(os.path.join(crashed_rebase["repo"], "main.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base moved\n")
    git(crashed_rebase["repo"], "add", "-A")
    git(crashed_rebase["repo"], "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "advance the base")
    git(crashed_rebase["repo"], "checkout", "-q", "run-branch")
    status, output, error = open_document_operation(crashed_rebase, rebase, "rebase.json")
    check(status == 0, "T46: the rebase fixture could not open: " + repr(output) + " " + repr(error))
    status, output, error = decide(crashed_rebase, "O-1", allowing(base, "allow-rebase.json"))
    check(status == 0, "T46: the rebase fixture could not decide: " + repr(output) + " " + repr(error))
    git(crashed_rebase["repo"], "rebase", "main")
    rebased_head = git(crashed_rebase["repo"], "rev-parse", "HEAD")
    git(crashed_rebase["repo"], "checkout", "-q", "main")
    with open(os.path.join(crashed_rebase["repo"], "main-again.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base moved twice\n")
    git(crashed_rebase["repo"], "add", "-A")
    git(crashed_rebase["repo"], "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "advance the base again")
    git(crashed_rebase["repo"], "checkout", "-q", "run-branch")
    status, output, error = execute(crashed_rebase, request_id="O-9")
    check(status == 1, "T46: the unknown rebase exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "HUMAN_APPROVAL_REQUIRED", "T46: the unknown rebase carries " + repr(code_of(output)))
    check(git(crashed_rebase["repo"], "rev-parse", "HEAD") == rebased_head, "T46: the unknown rebase ran again")
    document = document_of(crashed_rebase["run"])
    check(document["pendingOperation"]["result"] is None, "T46: the unknown rebase recorded " + repr(document["pendingOperation"]["result"]))
    check(document["state"] == "verified", "T46: the unknown rebase left " + repr(document["state"]))
    print("each recorded intent was reconciled from its post-state, and the unknown rebase stopped for a person")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"
# pablo-atelier S8 decision-escalation: two passes of one seat over growing evidence,
# the recommendation of the analyst, the degradation of an unverified row, the
# terminal condition a person resolves, and the single batch of plan questions.
# Each case drives the machine as the skill does, from a run whose decision seat is
# a saved response, and reads back the document, the receipts and the repository.
atelier_escalation_python='
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")

os.environ["ATELIER_DECISION_THRESHOLD"] = "0.7"
os.environ["ATELIER_DECISION_TIMEOUT_SECONDS"] = "30"
for name in ("ATELIER_DECISION_BASE_URL", "ATELIER_DECISION_API_KEY", "ATELIER_DECISION_MODEL"):
    os.environ.pop(name, None)


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(("git",) + args, cwd=directory, capture_output=True, text=True, check=True)
    return completed.stdout.strip()


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_json(path):
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def document_of(run):
    return read_json(os.path.join(run, "run.json"))


def revision_of(run):
    return document_of(run)["revision"]


def call(run, *args):
    completed = subprocess.run((sys.executable, machine, run) + tuple(args), capture_output=True, text=True)
    return completed.returncode, completed.stdout, completed.stderr


def change(run, command, *args, request_id):
    return call(run, command, *args, "--request-id", request_id, "--expected-revision", str(revision_of(run)))


def code_of(output):
    try:
        return json.loads(output).get("code")
    except ValueError:
        return None


def reason_of(output):
    try:
        return json.loads(output).get("reason")
    except ValueError:
        return None


def fixture(name):
    return os.path.join(fixtures, name)


def body(marker):
    """A text long enough that one whole section of it spends more than a small budget."""
    lines = ["def " + marker + "():"] + ["    return " + str(index) + "  # " + marker for index in range(1, 120)]
    return "\n".join(lines) + "\n"


def request_document(plan_sha256, head, allowed, area, context, questions, run_id):
    return {
        "schemaVersion": 1,
        "runId": run_id,
        "approvedPlan": {
            "sha256": plan_sha256,
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": list(area),
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-1",
                "title": "decision escalation",
                "objective": "close the escalation of one question",
                "testIntent": "an unverified row never authorizes",
                "allowedPaths": list(allowed),
                "contextPaths": list(context),
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S8 decision-escalation",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": list(questions),
        "operations": [],
    }


def open_run(base, name, first_bytes=4096, second_bytes=200000, files=None, allowed=("src",), area=("src",), context=(), questions=()):
    """A repository on its run branch, its approved request and revision 1, with its budgets frozen."""
    os.environ["ATELIER_DECISION_STATE_BYTES"] = str(first_bytes)
    os.environ["ATELIER_DECISION_STATE_BYTES_SECOND"] = str(second_bytes)
    directory = os.path.join(base, name)
    os.makedirs(directory)
    repo = os.path.join(directory, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    for path, content in (files or {}).items():
        target = os.path.join(repo, path)
        if os.path.dirname(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = read_bytes(fixture("plan.txt"))
    plan_path = os.path.join(directory, "approved-plan.md")
    with open(plan_path, "wb") as handle:
        handle.write(plan)
    request_path = os.path.join(directory, "request.json")
    write_json(
        request_path,
        request_document(
            hashlib.sha256(plan).hexdigest(), head, allowed, area, context, questions, "run-escalation"
        ),
    )
    run = os.path.join(directory, "run")
    os.makedirs(run)
    status, output, error = call(
        run,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "the fixture run could not be opened: " + str(status) + " " + repr(output) + " " + repr(error),
    )
    return {"base": directory, "repo": repo, "run": run, "head": head, "plan": plan_path}


def escalated_run(base, name, edits=None, first_bytes=4096, second_bytes=200000, example=None):
    """A run whose attempt passed its guards, with two files the passes can cut apart."""
    files = {"src/alpha.py": body("alpha"), "src/beta.py": body("beta")}
    files.update(edits or {})
    ctx = open_run(base, name, first_bytes, second_bytes, files=files)
    status, output, error = change(ctx["run"], "baseline", request_id="B-1")
    check(status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "implement-start", request_id="I-1")
    check(status == 0, "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "implement-record", "--report", fixture("workflow-report-done.md"), request_id="I-2"
    )
    check(status == 0, "implement-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    with open(os.path.join(ctx["repo"], "src", "example.py"), "w", encoding="utf-8") as handle:
        handle.write(body("example") if example is None else example)
    status, output, error = change(ctx["run"], "guard", "--scope", "attempt", request_id="G-1")
    check(status == 0, "guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(document_of(ctx["run"])["state"] == "guarded", "the guarded run holds " + repr(document_of(ctx["run"])["state"]))
    return ctx


def open_commit(ctx, request_id="O-1"):
    status, output, error = change(ctx["run"], "operation-open", "--kind", "commit", request_id=request_id)
    check(status == 0, "operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    return ctx


def decide(ctx, name, pass_number, request_id):
    return change(
        ctx["run"],
        "operation-decide",
        "--pass",
        pass_number,
        "--response-file",
        name if os.path.isabs(name) else fixture(name),
        request_id=request_id,
    )


def recommendation(ctx, scope, name, request_id):
    return change(
        ctx["run"], "decision-analyst", "--scope", scope, "--recommendation", fixture(name), request_id=request_id
    )


def approval_file(ctx, name):
    """The approval a person writes, naming the request and the payload the run waits on."""
    needs = document_of(ctx["run"])["pendingOperation"]["escalation"]["needsHuman"]
    path = os.path.join(ctx["base"], name)
    write_json(path, {"requestId": needs["requestId"], "payloadSha256": needs["payloadSha256"]})
    return path


def human(ctx, scope, approval, plan=None, request_id="H-1"):
    args = ["--scope", scope, "--approval", approval]
    if plan is not None:
        args += ["--plan", plan]
    return change(ctx["run"], "decision-human", *args, request_id=request_id)


def escalate_to_analyst(ctx):
    """The two passes of the seat, both uncertain, over a projection that grew."""
    status, output, error = decide(ctx, "escalation-pass-uncertain.json", "1", "D-1")
    check(status == 1, "the uncertain first pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "the uncertain first pass carries " + repr(code_of(output)))
    status, output, error = decide(ctx, "escalation-pass-uncertain.json", "2", "D-2")
    check(status == 1, "the uncertain second pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "the uncertain second pass carries " + repr(code_of(output)))
    pending = document_of(ctx["run"])["pendingOperation"]
    check(pending["escalation"]["stage"] == "analyst", "the escalation is at " + repr(pending["escalation"]["stage"]))
    return pending


def escalation_of(document):
    return document["pendingOperation"]["escalation"]


def questions_of(projection):
    return json.loads(projection["state"])["questions"]


def patches_of(projection):
    return {item["path"]: item["patch"] for item in json.loads(projection["state"])["diff"]["files"]}
'

expect "atelier operation T77: the open-pr body file is the one inside the run directory" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
import atelier_machine


def call_in(directory, run, *args):
    completed = subprocess.run(
        (sys.executable, machine, run) + tuple(args), capture_output=True, text=True, cwd=directory
    )
    return completed.returncode, completed.stdout, completed.stderr


for name in ("/" + "tmp" + "/" + "outside.md", "../outside.md", ".git/body.md"):
    refused = atelier_machine.parse_operation(
        {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": name}
    )
    check(isinstance(refused, atelier_machine.Failure), "T77: the contract parsed " + repr(name))
    check(refused.code == "TOOL_REFUSED", "T77: " + repr(name) + " carries " + repr(refused.code))
accepted = atelier_machine.parse_operation(
    {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": "pr-body.md"}
)
check(isinstance(accepted, atelier_machine.Pass), "T77: the relative body file was refused: " + repr(accepted))
check(accepted.value.bodyFile == "pr-body.md", "T77: the contract names " + repr(accepted.value.bodyFile))
print("T77: an open-pr body file outside the run directory is refused by the contract")

base = tempfile.mkdtemp(prefix="atelier-operation-t77-")
try:
    push, pull = published_operations()
    state = gh_shim(base)
    decoy = os.path.join(base, "decoy")
    os.makedirs(decoy, exist_ok=True)
    with open(os.path.join(decoy, "pr-body.md"), "w", encoding="utf-8") as handle:
        handle.write("the body of another directory\n")
    ctx = published_run(base, "inside", (push, pull))
    body_path = os.path.join(ctx["run"], "pr-body.md")
    request_path = os.path.join(base, "inside-pull.json")
    write_json(request_path, pull)

    status, output, error = call_in(
        decoy,
        ctx["run"],
        "operation-open",
        "--operation",
        request_path,
        "--request-id",
        "O-1",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    check(status == 1, "T77: the unreadable body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "TOOL_REFUSED", "T77: the unreadable body carries " + repr(code_of(output)) + " " + repr(output))
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    check(
        checks["body"]["detail"] == "TOOL_REFUSED: the approved body is not readable: " + body_path,
        "T77: the body check is " + repr(checks.get("body")),
    )
    print("T77: the open-pr guard reads the body inside the run directory")

    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T77: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = call_in(
        decoy,
        ctx["run"],
        "operation-open",
        "--operation",
        request_path,
        "--request-id",
        "O-1B",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    check(status == 0, "T77: the readable body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    check(
        checks["body"]["status"] == "passed"
        and checks["body"]["detail"] == "the approved body is the projection of the verified ledger",
        "T77: the body check is " + repr(checks.get("body")),
    )
    status, output, error = decide(ctx, "O-1", allowing(base, "allow-pr.json"))
    check(status == 0, "T77: the pull request could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(ctx)
    check(status == 0, "T77: the pull request exited " + str(status) + ": " + repr(output) + " " + repr(error))
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    check(len(creates) == 1, "T77: the tool was called " + repr(creates))
    check(
        creates[0]
        == "pr create --draft --head run-branch --base main --title the run --body-file " + body_path,
        "T77: the tool was called with " + repr(creates[0]),
    )
    print("T77: the draft pull request publishes the body inside the run directory")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T47: only an unresolved first pass opens the second, and the second carries more evidence" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t47-")
try:
    # A decisive answer closes the case in one pass: a second one is never asked.
    allowed = escalated_run(base, "allowed")
    open_commit(allowed)
    status, output, error = decide(allowed, "escalation-pass-allowed.json", "1", "D-1")
    check(status == 0, "T47: the allowed first pass exited " + str(status) + ": " + repr(output) + " " + repr(error))
    receipt = json.loads(output)
    check(receipt["decision"]["pass"] == 1, "T47: the allowed pass is " + repr(receipt["decision"]["pass"]))
    check(
        receipt["decision"]["labels"] == {"O-1": "allow"},
        "T47: the allowed labels are " + repr(receipt["decision"]["labels"]),
    )
    document = document_of(allowed["run"])
    check(document["attempts"]["decision"] == 1, "T47: the allowed first pass spent " + repr(document["attempts"]["decision"]))
    check(escalation_of(document)["stage"] == "authorized", "T47: the allowed escalation is " + repr(escalation_of(document)["stage"]))
    check(len(escalation_of(document)["projections"]) == 1, "T47: the allowed escalation collected " + repr(escalation_of(document)["projections"]))
    status, output, error = decide(allowed, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    check(status == 1, "T47: the second pass after an allow exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T47: the second pass after an allow carries " + repr(code_of(output)))
    check(document_of(allowed["run"])["attempts"]["decision"] == 1, "T47: the refused second pass spent a call")

    # A decisive denial closes it with one call as well.
    denied = escalated_run(base, "denied")
    open_commit(denied)
    status, output, error = decide(denied, "escalation-pass-denied.json", "1", "D-1")
    check(status == 1, "T47: the denied first pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "CONFIRMATION_DENIED", "T47: the denied first pass carries " + repr(code_of(output)))
    check(document_of(denied["run"])["attempts"]["decision"] == 1, "T47: the denial spent a second call")

    # Only a first pass that left the question open opens the second one.
    uncertain = escalated_run(base, "uncertain")
    open_commit(uncertain)
    status, output, error = decide(uncertain, "escalation-pass-uncertain.json", "1", "D-1")
    check(status == 1, "T47: the uncertain first pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "T47: the uncertain first pass carries " + repr(code_of(output)))
    document = document_of(uncertain["run"])
    check(escalation_of(document)["stage"] == "pass-2", "T47: the uncertain escalation is " + repr(escalation_of(document)["stage"]))
    first = escalation_of(document)["projections"][0]
    check(first["omittedFiles"] != [], "T47: the first pass left nothing out: " + repr(first))
    status, output, error = decide(uncertain, "escalation-pass-allowed.json", "2", "D-2")
    check(status == 0, "T47: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(json.loads(output)["decision"]["pass"] == 2, "T47: the second pass is " + repr(json.loads(output)["decision"]["pass"]))
    document = document_of(uncertain["run"])
    escalation = escalation_of(document)
    check(len(escalation["projections"]) == 2, "T47: the escalation collected " + repr(escalation["projections"]))
    second = escalation["projections"][1]
    check(
        second["includedDiffBytes"] > first["includedDiffBytes"]
        or len(second["includedFiles"]) > len(first["includedFiles"]),
        "T47: the second projection did not grow: " + repr((first["includedDiffBytes"], second["includedDiffBytes"])),
    )
    check(
        second["originalDiffBytes"] == first["originalDiffBytes"],
        "T47: the two passes measured different evidence: "
        + repr((first["originalDiffBytes"], second["originalDiffBytes"])),
    )
    questions = questions_of(second)
    check(sorted(questions) == ["O-1"], "T47: the second pass asked " + repr(sorted(questions)))
    criteria = questions["O-1"]["criteria"]
    check(sorted(criteria) == ["allow", "deny", "uncertain"], "T47: the second pass carries " + repr(sorted(criteria)))
    check(
        sorted(questions_of(first)["O-1"]["criteria"]) == sorted(criteria),
        "T47: the second pass changed the closed vocabulary",
    )
    instructions = questions["O-1"]["instructions"]
    patches = patches_of(second)
    for path in first["omittedFiles"]:
        check(path in instructions, "T47: the second question does not name " + path)
        check(patches[path] in instructions, "T47: the second question does not carry " + path + " complete")
    for label in ("allow", "deny", "uncertain"):
        check(
            label + ": " in instructions,
            "T47: the second question does not state the " + label + " criterion on its own",
        )
    check(len(patches) > len(first["includedFiles"]), "T47: the second state carries " + repr(sorted(patches)))
    check(document["attempts"]["decision"] == 2, "T47: the two passes spent " + repr(document["attempts"]["decision"]))
    check(escalation["stage"] == "authorized", "T47: the escalation of an allowed second pass is " + repr(escalation["stage"]))
    check(document["pendingOperation"]["intent"] is not None, "T47: the allowed second pass recorded no intent")
    print("only an unresolved first pass opened the second, and the second carried more evidence")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T48: a denial of the analyst closes without executing" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t48-")
try:
    ctx = escalated_run(base, "denied")
    open_commit(ctx)
    pending = escalate_to_analyst(ctx)
    check(len(pending["decisions"]) == 2, "T48: the run decided " + repr(pending["decisions"]))
    check(pending["result"] is None, "T48: the escalation executed " + repr(pending["result"]))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T48: the escalation moved HEAD")
    status, output, error = recommendation(ctx, "operation", "escalation-analyst-deny.json", "A-1")
    check(status == 1, "T48: the denial exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "CONFIRMATION_DENIED", "T48: the denial carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    check(document["state"] == "failed", "T48: the denial left the run in " + repr(document["state"]))
    check(document["verdict"] == "failed", "T48: the denial left the verdict " + repr(document["verdict"]))
    check(document["pendingOperation"]["result"] is None, "T48: the denial executed " + repr(document["pendingOperation"]["result"]))
    check(document["pendingOperation"]["intent"] is None, "T48: the denial recorded an intent")
    check(escalation_of(document)["analyst"]["labels"] == {"O-1": "deny"}, "T48: the row reads " + repr(escalation_of(document)["analyst"]))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T48: the denial moved HEAD")
    check(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") != "", "T48: the denial left the workspace clean")
    status, output, error = change(ctx["run"], "operation-execute", request_id="X-1")
    check(status == 1, "T48: the execute after a denial exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "RUN_COMPLETED", "T48: the execute after a denial carries " + repr(code_of(output)))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T48: the execute after a denial moved HEAD")
    print("the analyst denied the operation and no effect of the operation ever ran")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T49: an allow of the analyst executes only with non-empty evidence and never beats a guard" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t49-")
try:
    # Verified evidence authorizes, and the operation runs under every guard again.
    verified = escalated_run(base, "verified")
    open_commit(verified)
    escalate_to_analyst(verified)
    status, output, error = recommendation(verified, "operation", "escalation-analyst-allow-verified.json", "A-1")
    check(status == 0, "T49: the verified allow exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(verified["run"])
    check(document["pendingOperation"]["intent"] is not None, "T49: the verified allow recorded no intent")
    check(escalation_of(document)["analyst"]["labels"] == {"O-1": "allow"}, "T49: the verified row is " + repr(escalation_of(document)["analyst"]))
    status, output, error = change(verified["run"], "operation-execute", request_id="X-1")
    check(status == 0, "T49: the verified execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(git(verified["repo"], "rev-list", "--count", verified["head"] + "..HEAD") == "1", "T49: the verified allow made other commits")

    # Inferred evidence authorizes too.
    inferred = escalated_run(base, "inferred")
    open_commit(inferred)
    escalate_to_analyst(inferred)
    status, output, error = recommendation(inferred, "operation", "escalation-analyst-allow-inferred.json", "A-1")
    check(status == 0, "T49: the inferred allow exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(inferred["run"], "operation-execute", request_id="X-1")
    check(status == 0, "T49: the inferred execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(git(inferred["repo"], "rev-list", "--count", inferred["head"] + "..HEAD") == "1", "T49: the inferred allow made other commits")

    # An unverified row is degraded by code, and the run stops for a person.
    unverified = escalated_run(base, "unverified")
    open_commit(unverified)
    escalate_to_analyst(unverified)
    status, output, error = recommendation(unverified, "operation", "escalation-analyst-allow-unverified.json", "A-1")
    check(status == 1, "T49: the unverified allow exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "DECISION_PENDING", "T49: the unverified allow carries " + repr(code_of(output)))
    document = document_of(unverified["run"])
    needs = escalation_of(document)["needsHuman"]
    check(needs is not None, "T49: the unverified allow recorded no human condition")
    check(needs["state"] == "NEEDS_HUMAN", "T49: the human condition is " + repr(needs["state"]))
    check(
        escalation_of(document)["analyst"]["labels"] == {"O-1": "uncertain"},
        "T49: the unverified row was not degraded: " + repr(escalation_of(document)["analyst"]),
    )
    check("decision-human" in needs["resumeCommand"], "T49: the human condition names no resume command: " + repr(needs))
    check(document["pendingOperation"]["intent"] is None, "T49: the degraded allow recorded an intent")
    status, output, error = change(unverified["run"], "operation-execute", request_id="X-1")
    check(status == 1, "T49: the execute after a degraded allow exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "CONFIRMATION_DENIED", "T49: the execute after a degraded allow carries " + repr(code_of(output)))
    check(git(unverified["repo"], "rev-parse", "HEAD") == unverified["head"], "T49: the degraded allow moved HEAD")

    # A person may approve it, and the guard still decides: a changed workspace never runs.
    approval = approval_file(unverified, "approval.json")
    status, output, error = human(unverified, "operation", approval, request_id="H-1")
    check(status == 0, "T49: the human approval exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(document_of(unverified["run"])["pendingOperation"]["intent"] is not None, "T49: the approval recorded no intent")
    with open(os.path.join(unverified["repo"], "src", "example.py"), "a", encoding="utf-8") as handle:
        handle.write("# a line the seat never saw\n")
    status, output, error = change(unverified["run"], "operation-execute", request_id="X-2")
    check(status == 1, "T49: the changed guard exited " + str(status) + ": " + repr(output))
    check(
        code_of(output) in ("WORKSPACE_MISMATCH", "DIFF_INVALID", "CHECK_FAILED"),
        "T49: the changed guard carries " + repr(code_of(output)),
    )
    check(git(unverified["repo"], "rev-parse", "HEAD") == unverified["head"], "T49: the approval beat the changed guard")
    check(
        document_of(unverified["run"])["pendingOperation"]["result"] is None,
        "T49: the changed guard recorded a result",
    )
    print("an allow of the analyst ran only with non-empty evidence, and no approval beat a guard")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T50: a malformed output is auditable through the escalation" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t50-")
try:
    # A malformed first pass opens the second one and leaves its own receipt.
    ctx = escalated_run(base, "recovered")
    open_commit(ctx)
    status, output, error = decide(ctx, "escalation-response-invalid.json", "1", "D-1")
    check(status == 1, "T50: the malformed first pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "MODEL_OUTPUT_INVALID", "T50: the malformed first pass carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    check(escalation_of(document)["stage"] == "pass-2", "T50: the malformed escalation is " + repr(escalation_of(document)["stage"]))
    check(document["receipts"][-1]["code"] == "MODEL_OUTPUT_INVALID", "T50: the receipt reads " + repr(document["receipts"][-1]["code"]))
    status, output, error = decide(ctx, "escalation-pass-allowed.json", "2", "D-2")
    check(status == 0, "T50: the second pass exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    codes = [receipt["code"] for receipt in document["receipts"]]
    check("MODEL_OUTPUT_INVALID" in codes, "T50: the run forgot the malformed pass: " + repr(codes))
    last = document["receipts"][-1]
    check(last["decision"]["pass"] == 2, "T50: the recovered receipt carries " + repr(last["decision"]["pass"]))
    check(last["decision"]["labels"] == {"O-1": "allow"}, "T50: the recovered labels are " + repr(last["decision"]["labels"]))
    check(last["decision"]["projection"]["sha256"] == escalation_of(document)["projections"][1]["sha256"], "T50: the recovered receipt carries another projection")
    check(escalation_of(document)["stage"] == "authorized", "T50: the recovered escalation is " + repr(escalation_of(document)["stage"]))
    check(document["pendingOperation"]["intent"] is not None, "T50: the recovered allow recorded no intent")

    # Two malformed passes leave the question to the analyst.
    lost = escalated_run(base, "lost")
    open_commit(lost)
    status, output, error = decide(lost, "escalation-response-invalid.json", "1", "D-1")
    check(status == 1, "T50: the first malformed pass exited " + str(status) + ": " + repr(output))
    status, output, error = decide(lost, "escalation-response-invalid.json", "2", "D-2")
    check(status == 1, "T50: the second malformed pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "MODEL_OUTPUT_INVALID", "T50: the second malformed pass carries " + repr(code_of(output)))
    document = document_of(lost["run"])
    check(escalation_of(document)["stage"] == "analyst", "T50: the two malformed passes leave " + repr(escalation_of(document)["stage"]))
    check(len(escalation_of(document)["projections"]) == 2, "T50: the two malformed passes collected " + repr(escalation_of(document)["projections"]))
    check(document["attempts"]["decision"] == 2, "T50: the two malformed passes spent " + repr(document["attempts"]["decision"]))
    check(document["pendingOperation"]["intent"] is None, "T50: the malformed passes recorded an intent")
    check(document["state"] == "guarded", "T50: the malformed passes left " + repr(document["state"]))
    print("a malformed pass stayed auditable and the run escalated over it")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T51: the plan questions form one batch before implementing and a wider plan is declared first" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t51-")
try:
    plan_files = {"src/alpha.py": body("alpha"), "src/beta.py": body("beta")}
    ctx = open_run(base, "batch", 4096, 200000, files=plan_files, questions=("Q-1", "Q-2"))
    status, output, error = change(ctx["run"], "baseline", request_id="B-1")
    check(status == 0, "T51: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "implement-start", request_id="I-0")
    check(status == 1, "T51: implement-start before the batch exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "T51: implement-start before the batch carries " + repr(code_of(output)))

    # Several questions travel in one single first request.
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "1", "--response-file", fixture("escalation-plan-first.json"), request_id="P-1"
    )
    check(status == 1, "T51: the first batch pass exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "DECISION_PENDING", "T51: the first batch pass carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    check(document["attempts"]["decision"] == 1, "T51: the first batch spent " + repr(document["attempts"]["decision"]))
    decision = document["planDecision"]
    check(decision["closed"] is False, "T51: the open batch reads " + repr(decision["closed"]))
    check(decision["labels"] == {"Q-1": "allow"}, "T51: the open batch settled " + repr(decision["labels"]))
    check(len(decision["escalation"]["projections"]) == 1, "T51: the first pass collected " + repr(decision["escalation"]["projections"]))
    first = decision["escalation"]["projections"][0]
    check(sorted(questions_of(first)) == ["Q-1", "Q-2"], "T51: the first request asked " + repr(sorted(questions_of(first))))
    check(first["omittedFiles"] != [], "T51: the first pass left nothing out: " + repr(first))

    # The subset the first pass left open travels in one single second request.
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "2", "--response-file", fixture("escalation-plan-second.json"), request_id="P-2"
    )
    check(status == 0, "T51: the second batch pass exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["attempts"]["decision"] == 2, "T51: the second batch spent " + repr(document["attempts"]["decision"]))
    decision = document["planDecision"]
    check(decision["closed"] is True, "T51: the closed batch reads " + repr(decision["closed"]))
    check(decision["labels"] == {"Q-1": "allow", "Q-2": "allow"}, "T51: the closed batch settled " + repr(decision["labels"]))
    second = decision["escalation"]["projections"][1]
    check(sorted(questions_of(second)) == ["Q-2"], "T51: the second request asked " + repr(sorted(questions_of(second))))
    check(
        second["includedDiffBytes"] > first["includedDiffBytes"] or len(second["includedFiles"]) > len(first["includedFiles"]),
        "T51: the second plan projection did not grow",
    )

    # A second batch is refused, and a batch after implementing is refused too.
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "1", "--response-file", fixture("escalation-plan-first.json"), request_id="P-3"
    )
    check(status == 1, "T51: the second batch exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T51: the second batch carries " + repr(code_of(output)))
    check(document_of(ctx["run"])["attempts"]["decision"] == 2, "T51: the second batch spent a call")
    status, output, error = change(ctx["run"], "implement-start", request_id="I-1")
    check(status == 0, "T51: implement-start after the batch exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "1", "--response-file", fixture("escalation-plan-first.json"), request_id="P-4"
    )
    check(status == 1, "T51: the later batch exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T51: the later batch carries " + repr(code_of(output)))
    check(document_of(ctx["run"])["attempts"]["decision"] == 2, "T51: the later batch spent a call")

    # A wider plan may never choose a context path.
    outside = open_run(
        base,
        "outside",
        4096,
        200000,
        files={"src/secret/locked.py": body("locked")},
        allowed=("src/secret",),
        area=("src",),
        context=("src/secret",),
        questions=("Q-1",),
    )
    status, output, error = change(outside["run"], "baseline", request_id="B-1")
    check(status == 0, "T51: the outside baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        outside["run"], "plan-decide", "--pass", "1", "--response-file", fixture("escalation-plan-first.json"), request_id="P-1"
    )
    check(status == 1, "T51: the context path batch exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "TICKET_OUTSIDE_GOAL", "T51: the context path batch carries " + repr(code_of(output)))
    check(document_of(outside["run"])["attempts"]["decision"] == 0, "T51: the context path batch spent a call")

    # The analyst covers the questions the two passes left open, and a person closes them
    # with a raw approved plan whose hash replaces the approval the run had.
    widened = open_run(base, "widened", 4096, 200000, files=plan_files, questions=("Q-1", "Q-2"))
    status, output, error = change(widened["run"], "baseline", request_id="B-1")
    check(status == 0, "T51: the widened baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        widened["run"], "plan-decide", "--pass", "1", "--response-file", fixture("escalation-plan-unresolved.json"), request_id="P-1"
    )
    check(status == 1, "T51: the unresolved batch exited " + str(status) + ": " + repr(output))
    status, output, error = change(
        widened["run"], "plan-decide", "--pass", "2", "--response-file", fixture("escalation-plan-still-uncertain.json"), request_id="P-2"
    )
    check(status == 1, "T51: the still uncertain batch exited " + str(status) + ": " + repr(output))
    status, output, error = recommendation(widened, "plan", "escalation-analyst-plan-unverified.json", "A-1")
    check(status == 1, "T51: the unverified plan row exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "DECISION_PENDING", "T51: the unverified plan row carries " + repr(code_of(output)))
    document = document_of(widened["run"])
    needs = document["planDecision"]["escalation"]["needsHuman"]
    check(needs is not None, "T51: the plan batch recorded no human condition")
    check(needs["state"] == "NEEDS_HUMAN", "T51: the plan human condition is " + repr(needs["state"]))
    check(document["planDecision"]["closed"] is False, "T51: the degraded row closed the batch")
    approval = os.path.join(base, "plan-approval.json")
    write_json(approval, {"requestId": needs["requestId"], "payloadSha256": needs["payloadSha256"]})
    status, output, error = human(widened, "plan", approval, plan=fixture("escalation-plan-widened.md"), request_id="H-1")
    check(status == 0, "T51: the human plan exit " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(widened["run"])
    check(document["planDecision"]["closed"] is True, "T51: the human plan did not close the batch")
    widened_plan = read_bytes(fixture("escalation-plan-widened.md"))
    check(document["approvedPlanSha256"] == hashlib.sha256(widened_plan).hexdigest(), "T51: the approval did not replace the plan")
    check(document["approvedPlanText"] == widened_plan.decode("utf-8"), "T51: the approved plan text is " + repr(document["approvedPlanText"][:40]))
    status, output, error = change(widened["run"], "implement-start", request_id="I-1")
    check(status == 0, "T51: implement-start after the human plan exited " + str(status) + ": " + repr(output) + " " + repr(error))
    print("the plan questions closed as one batch and a wider plan arrived only through a person")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T52: a second pass that adds no evidence is refused without spending the call" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t52-")
try:
    ctx = escalated_run(
        base,
        "identical",
        edits={"src/alpha.py": "def alpha():\n    return 1\n", "src/beta.py": "def beta():\n    return 2\n"},
        example="def example():\n    return 3\n",
    )
    open_commit(ctx)
    status, output, error = decide(ctx, "escalation-pass-uncertain.json", "1", "D-1")
    check(status == 1, "T52: the uncertain first pass exited " + str(status) + ": " + repr(output))
    document = document_of(ctx["run"])
    check(escalation_of(document)["stage"] == "pass-2", "T52: the escalation is " + repr(escalation_of(document)["stage"]))
    check(document["attempts"]["decision"] == 1, "T52: the first pass spent " + repr(document["attempts"]["decision"]))
    revision = document["revision"]
    first = escalation_of(document)["projections"][0]
    check(first["truncated"] is False, "T52: the first pass cut " + repr(first["truncated"]))
    # The answer file does not exist: a call would have said so, so the code never made one.
    status, output, error = decide(ctx, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    check(status == 1, "T52: the second pass without growth exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T52: the second pass without growth carries " + repr(code_of(output)))
    check("adds no evidence" in reason_of(output), "T52: the rejection reads " + repr(reason_of(output)))
    document = document_of(ctx["run"])
    check(document["revision"] == revision + 1, "T52: the rejection left revision " + repr(document["revision"]))
    check(document["state"] == "guarded", "T52: the rejection left the run in " + repr(document["state"]))
    check(document["attempts"]["decision"] == 1, "T52: the refused second pass spent " + repr(document["attempts"]["decision"]))
    check(len(document["pendingOperation"]["decisions"]) == 1, "T52: the refused second pass decided " + repr(document["pendingOperation"]["decisions"]))
    check(len(escalation_of(document)["projections"]) == 1, "T52: the refused second pass projected " + repr(escalation_of(document)["projections"]))
    check(document["pendingOperation"]["intent"] is None, "T52: the refused second pass recorded an intent")
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T52: the refused second pass moved HEAD")
    print("a second pass over the same evidence was refused without spending the call")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T122: a second pass that cannot grow hands the operation to the analyst without paying the call" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t122-")
try:
    capped = {"src/alpha.py": "def alpha():\n    return 1\n", "src/beta.py": "def beta():\n    return 2\n"}
    ctx = escalated_run(base, "capped", edits=capped, example="def example():\n    return 3\n")
    open_commit(ctx)
    status, output, error = decide(ctx, "escalation-pass-uncertain.json", "1", "D-1")
    check(status == 1, "T122: the uncertain first pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "T122: the uncertain first pass carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    check(escalation_of(document)["stage"] == "pass-2", "T122: the escalation is " + repr(escalation_of(document)["stage"]))
    check(escalation_of(document)["projections"][0]["truncated"] is False, "T122: the first pass cut its projection")
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = decide(ctx, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    check(status == 1, "T122: the second pass without growth exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T122: the second pass without growth carries " + repr(code_of(output)))
    check("adds no evidence" in reason_of(output), "T122: the refusal reads " + repr(reason_of(output)))
    check("analyst" in reason_of(output), "T122: the refusal names no consequence: " + repr(reason_of(output)))
    document = document_of(ctx["run"])
    check(escalation_of(document)["stage"] == "analyst", "T122: the refused second pass leaves the escalation at " + repr(escalation_of(document)["stage"]))
    check(document["attempts"]["decision"] == 1, "T122: the refused second pass spent " + repr(document["attempts"]["decision"]))
    check(len(escalation_of(document)["projections"]) == 1, "T122: the refused second pass projected " + repr(len(escalation_of(document)["projections"])))
    check(len(document["pendingOperation"]["decisions"]) == 1, "T122: the refused second pass recorded a decision")
    check(document["state"] == "guarded", "T122: the refusal left the run in " + repr(document["state"]))
    check(document["pendingOperation"]["intent"] is None, "T122: the refusal recorded an intent")
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T122: the refusal moved HEAD")
    # The analyst answers with the evidence the first pass paid for, and the operation runs once.
    status, output, error = recommendation(ctx, "operation", "escalation-analyst-allow-verified.json", "A-1")
    check(status == 0, "T122: the verified allow exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(escalation_of(document)["analyst"]["labels"] == {"O-1": "allow"}, "T122: the analyst row is " + repr(escalation_of(document)["analyst"]))
    check(document["pendingOperation"]["intent"] is not None, "T122: the verified allow recorded no intent")
    status, output, error = change(ctx["run"], "operation-execute", request_id="X-1")
    check(status == 0, "T122: the execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(document_of(ctx["run"])["pendingOperation"]["result"] is not None, "T122: the execute recorded no result")
    commits = git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")
    check(commits == "1", "T122: the execution made " + repr(commits) + " commits")
    print("a second pass that could not grow handed the operation to the analyst, which settled it")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T123: a plan question no second pass can enlarge is answered by the analyst" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t123-")
try:
    capped = {"src/alpha.py": "def alpha():\n    return 1\n", "src/beta.py": "def beta():\n    return 2\n"}
    ctx = open_run(base, "capped-plan", 4096, 200000, files=capped, questions=("Q-1", "Q-2"))
    status, output, error = change(ctx["run"], "baseline", request_id="B-1")
    check(status == 0, "T123: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "1", "--response-file", fixture("escalation-plan-unresolved.json"), request_id="P-1"
    )
    check(status == 1, "T123: the first batch pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "T123: the first batch pass carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    check(decision["escalation"]["stage"] == "pass-2", "T123: the batch is at " + repr(decision["escalation"]["stage"]))
    check(decision["labels"] == {"Q-2": "allow"}, "T123: the first batch pass settled " + repr(decision["labels"]))
    check(decision["escalation"]["projections"][0]["truncated"] is False, "T123: the first batch pass cut its projection")
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "2", "--response-file", os.path.join(base, "no-such-answer.json"), request_id="P-2"
    )
    check(status == 1, "T123: the second batch pass without growth exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T123: the second batch pass without growth carries " + repr(code_of(output)))
    check("adds no evidence" in reason_of(output), "T123: the refusal reads " + repr(reason_of(output)))
    check("analyst" in reason_of(output), "T123: the refusal names no consequence: " + repr(reason_of(output)))
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    check(document["revision"] == revision + 1, "T123: the refusal left revision " + repr(document["revision"]))
    check(decision["escalation"]["stage"] == "analyst", "T123: the refused batch leaves the escalation at " + repr(decision["escalation"]["stage"]))
    check(decision["closed"] is False, "T123: the refusal closed the batch")
    check(decision["labels"] == {"Q-2": "allow"}, "T123: the refusal changed the settled labels to " + repr(decision["labels"]))
    check(document["attempts"]["decision"] == 1, "T123: the refused batch spent " + repr(document["attempts"]["decision"]))
    check(len(decision["escalation"]["projections"]) == 1, "T123: the refused batch projected " + repr(len(decision["escalation"]["projections"])))
    check(document["state"] == "baselined", "T123: the refusal left the run in " + repr(document["state"]))
    # The analyst is accepted: an Unverified row reaches the block a person signs.
    status, output, error = recommendation(ctx, "plan", "escalation-analyst-plan-unverified.json", "A-1")
    check(status == 1, "T123: the unverified plan row exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "DECISION_PENDING", "T123: the unverified plan row carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    escalation = decision["escalation"]
    needs = escalation["needsHuman"]
    check(needs is not None, "T123: the analyst recorded no human condition")
    check(needs["state"] == "NEEDS_HUMAN", "T123: the human condition is " + repr(needs["state"]))
    check(needs["scope"] == "plan", "T123: the human condition covers " + repr(needs["scope"]))
    check(needs["questions"] == ["Q-1"], "T123: the human condition covers " + repr(needs["questions"]))
    check("decision-human" in needs["resumeCommand"], "T123: the human condition names no resume command: " + repr(needs))
    check(escalation["analyst"]["labels"] == {"Q-1": "uncertain"}, "T123: the unverified row was not degraded: " + repr(escalation["analyst"]))
    check(decision["closed"] is False, "T123: the degraded row closed the batch")
    check(decision["labels"] == {"Q-2": "allow"}, "T123: the analyst changed the settled labels to " + repr(decision["labels"]))
    check(document["state"] == "baselined", "T123: the analyst left the run in " + repr(document["state"]))
    print("a plan question no second pass could enlarge reached the analyst and stopped for a person")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T124: the analyst decides with the evidence it has after a second pass it never paid" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t124-")
try:
    capped = {"src/alpha.py": "def alpha():\n    return 1\n", "src/beta.py": "def beta():\n    return 2\n"}
    example = "def example():\n    return 3\n"

    # A verified denial closes the run after the refusal, and the effect never runs.
    denied = escalated_run(base, "refused-denied", edits=capped, example=example)
    open_commit(denied)
    status, output, error = decide(denied, "escalation-pass-uncertain.json", "1", "D-1")
    check(status == 1, "T124: the uncertain first pass exited " + str(status) + ": " + repr(output))
    status, output, error = decide(denied, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    check(status == 1, "T124: the refused second pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T124: the refused second pass carries " + repr(code_of(output)))
    check(escalation_of(document_of(denied["run"]))["stage"] == "analyst", "T124: the refusal leaves the escalation at " + repr(escalation_of(document_of(denied["run"]))["stage"]))
    status, output, error = recommendation(denied, "operation", "escalation-analyst-deny.json", "A-1")
    check(status == 1, "T124: the denial exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "CONFIRMATION_DENIED", "T124: the denial carries " + repr(code_of(output)))
    document = document_of(denied["run"])
    check(document["state"] == "failed", "T124: the denial left the run in " + repr(document["state"]))
    check(document["verdict"] == "failed", "T124: the denial left the verdict " + repr(document["verdict"]))
    check(document["pendingOperation"]["result"] is None, "T124: the denial executed the operation")
    check(document["pendingOperation"]["intent"] is None, "T124: the denial recorded an intent")
    check(git(denied["repo"], "rev-parse", "HEAD") == denied["head"], "T124: the denial moved HEAD")
    status, output, error = change(denied["run"], "operation-execute", request_id="X-1")
    check(status == 1, "T124: the execute after a denial exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "RUN_COMPLETED", "T124: the execute after a denial carries " + repr(code_of(output)))
    check(git(denied["repo"], "rev-parse", "HEAD") == denied["head"], "T124: the execute after a denial moved HEAD")

    # An Unverified allow is degraded by code after the refusal, and the run stops for a person.
    unverified = escalated_run(base, "refused-unverified", edits=capped, example=example)
    open_commit(unverified)
    status, output, error = decide(unverified, "escalation-pass-uncertain.json", "1", "D-1")
    check(status == 1, "T124: the uncertain first pass exited " + str(status) + ": " + repr(output))
    status, output, error = decide(unverified, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    check(status == 1, "T124: the refused second pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "INVALID_TRANSITION", "T124: the refused second pass carries " + repr(code_of(output)))
    status, output, error = recommendation(unverified, "operation", "escalation-analyst-allow-unverified.json", "A-1")
    check(status == 1, "T124: the unverified allow exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "DECISION_PENDING", "T124: the unverified allow carries " + repr(code_of(output)))
    document = document_of(unverified["run"])
    needs = escalation_of(document)["needsHuman"]
    check(needs is not None, "T124: the unverified allow recorded no human condition")
    check(needs["state"] == "NEEDS_HUMAN", "T124: the human condition is " + repr(needs["state"]))
    check(needs["scope"] == "operation", "T124: the human condition covers " + repr(needs["scope"]))
    check("decision-human" in needs["resumeCommand"], "T124: the human condition names no resume command: " + repr(needs))
    check(escalation_of(document)["analyst"]["labels"] == {"O-1": "uncertain"}, "T124: the unverified row was not degraded: " + repr(escalation_of(document)["analyst"]))
    check(document["state"] == "guarded", "T124: the degraded allow left the run in " + repr(document["state"]))
    check(document["pendingOperation"]["intent"] is None, "T124: the degraded allow recorded an intent")
    check(document["pendingOperation"]["result"] is None, "T124: the degraded allow executed the operation")
    status, output, error = change(unverified["run"], "operation-execute", request_id="X-1")
    check(status == 1, "T124: the execute after a degraded allow exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "CONFIRMATION_DENIED", "T124: the execute after a degraded allow carries " + repr(code_of(output)))
    check(git(unverified["repo"], "rev-parse", "HEAD") == unverified["head"], "T124: the degraded allow moved HEAD")
    print("the analyst settled the operation with the evidence of the first pass the second one never paid")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T125: a second pass whose projection exceeds the frozen budget hands the operation to the analyst" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t125-")
try:
    # The second budget is frozen above the first one and below what the metadata and the omitted
    # diff weigh together, so pass 2 can never be built: the question must not stay wedged at pass-2.
    ctx = escalated_run(base, "second-budget", first_bytes=2000, second_bytes=2500)
    open_commit(ctx)
    status, output, error = decide(ctx, "escalation-pass-uncertain.json", "1", "D-1")
    check(status == 1, "T125: the uncertain first pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "T125: the uncertain first pass carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    check(escalation_of(document)["stage"] == "pass-2", "T125: the escalation is " + repr(escalation_of(document)["stage"]))
    check(document["attempts"]["decision"] == 1, "T125: the first pass spent " + repr(document["attempts"]["decision"]))
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = decide(ctx, os.path.join(base, "no-such-answer.json"), "2", "D-2")
    check(status == 1, "T125: the second pass that cannot be projected exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "EVIDENCE_TOO_LARGE", "T125: the second pass that cannot be projected carries " + repr(code_of(output)))
    check("analyst" in reason_of(output), "T125: the refusal names no consequence: " + repr(reason_of(output)))
    document = document_of(ctx["run"])
    check(escalation_of(document)["stage"] == "analyst", "T125: the refused second pass leaves the escalation at " + repr(escalation_of(document)["stage"]))
    check(document["revision"] == revision + 1, "T125: the refusal left revision " + repr(document["revision"]))
    check(document["state"] == "guarded", "T125: the refusal left the run in " + repr(document["state"]))
    check(document["attempts"]["decision"] == 1, "T125: the refused second pass spent " + repr(document["attempts"]["decision"]))
    check(len(escalation_of(document)["projections"]) == 1, "T125: the refused second pass projected " + repr(len(escalation_of(document)["projections"])))
    check(len(document["pendingOperation"]["decisions"]) == 1, "T125: the refused second pass recorded a decision")
    check(document["pendingOperation"]["intent"] is None, "T125: the refusal recorded an intent")
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T125: the refusal moved HEAD")
    # The analyst answers with the evidence the first pass paid for, and the operation runs once.
    status, output, error = recommendation(ctx, "operation", "escalation-analyst-allow-verified.json", "A-1")
    check(status == 0, "T125: the verified allow exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(escalation_of(document)["analyst"]["labels"] == {"O-1": "allow"}, "T125: the analyst row is " + repr(escalation_of(document)["analyst"]))
    check(document["pendingOperation"]["intent"] is not None, "T125: the verified allow recorded no intent")
    status, output, error = change(ctx["run"], "operation-execute", request_id="X-1")
    check(status == 0, "T125: the execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(document_of(ctx["run"])["pendingOperation"]["result"] is not None, "T125: the execute recorded no result")
    commits = git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")
    check(commits == "1", "T125: the execution made " + repr(commits) + " commits")
    print("a second pass whose projection exceeded the frozen budget handed the operation to the analyst")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T126: a plan question whose second pass cannot be projected is answered by the analyst" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t126-")
try:
    # The second budget is frozen above the first one and below what the metadata and the omitted
    # diff weigh together, so the second pass of the batch can never be built.
    ctx = open_run(
        base,
        "second-budget",
        2000,
        2500,
        files={"src/alpha.py": body("alpha"), "src/beta.py": body("beta")},
        questions=("Q-1", "Q-2"),
    )
    status, output, error = change(ctx["run"], "baseline", request_id="B-1")
    check(status == 0, "T126: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "1", "--response-file", fixture("escalation-plan-unresolved.json"), request_id="P-1"
    )
    check(status == 1, "T126: the first batch pass exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DECISION_PENDING", "T126: the first batch pass carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    check(decision["escalation"]["stage"] == "pass-2", "T126: the batch is at " + repr(decision["escalation"]["stage"]))
    check(decision["labels"] == {"Q-2": "allow"}, "T126: the first batch pass settled " + repr(decision["labels"]))
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "2", "--response-file", os.path.join(base, "no-such-answer.json"), request_id="P-2"
    )
    check(status == 1, "T126: the second batch pass that cannot be projected exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "EVIDENCE_TOO_LARGE", "T126: the second batch pass that cannot be projected carries " + repr(code_of(output)))
    check("analyst" in reason_of(output), "T126: the refusal names no consequence: " + repr(reason_of(output)))
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    check(document["revision"] == revision + 1, "T126: the refusal left revision " + repr(document["revision"]))
    check(decision["escalation"]["stage"] == "analyst", "T126: the refused batch leaves the escalation at " + repr(decision["escalation"]["stage"]))
    check(decision["closed"] is False, "T126: the refusal closed the batch")
    check(decision["labels"] == {"Q-2": "allow"}, "T126: the refusal changed the settled labels to " + repr(decision["labels"]))
    check(document["attempts"]["decision"] == 1, "T126: the refused batch spent " + repr(document["attempts"]["decision"]))
    check(len(decision["escalation"]["projections"]) == 1, "T126: the refused batch projected " + repr(len(decision["escalation"]["projections"])))
    check(document["state"] == "baselined", "T126: the refusal left the run in " + repr(document["state"]))
    # The analyst is accepted: its Unverified row reaches the block a person signs.
    status, output, error = recommendation(ctx, "plan", "escalation-analyst-plan-unverified.json", "A-1")
    check(status == 1, "T126: the unverified plan row exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "DECISION_PENDING", "T126: the unverified plan row carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    decision = document["planDecision"]
    escalation = decision["escalation"]
    check(escalation["analyst"]["labels"] == {"Q-1": "uncertain"}, "T126: the unverified row was not degraded: " + repr(escalation["analyst"]))
    needs = escalation["needsHuman"]
    check(needs is not None, "T126: the analyst recorded no human condition")
    check(needs["scope"] == "plan", "T126: the human condition covers " + repr(needs["scope"]))
    check(needs["questions"] == ["Q-1"], "T126: the human condition covers " + repr(needs["questions"]))
    check(document["state"] == "baselined", "T126: the analyst left the run in " + repr(document["state"]))
    print("a plan question whose second pass could not be projected reached the analyst and stopped for a person")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier escalation T127: a first plan pass the frozen budget cannot hold is refused with the code the projection carries and pays no call" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_escalation_python"'
base = tempfile.mkdtemp(prefix="atelier-escalation-t127-")
try:
    # The first budget is frozen at one byte, below what the metadata and the questions weigh
    # together, so pass 1 can never be projected and no byte of evidence enters it.
    ctx = open_run(base, "first-budget", first_bytes=1, questions=("Q-1", "Q-2"))
    status, output, error = change(ctx["run"], "baseline", request_id="B-1")
    check(status == 0, "T127: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["state"] == "baselined", "T127: the baseline left the run in " + repr(document["state"]))
    revision = document["revision"]
    # The answer file does not exist: a call would have said so, so this refusal pays nothing.
    status, output, error = change(
        ctx["run"], "plan-decide", "--pass", "1", "--response-file", os.path.join(base, "no-such-answer.json"), request_id="P-1"
    )
    check(status == 1, "T127: the first batch pass that cannot be projected exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "EVIDENCE_TOO_LARGE", "T127: the first batch pass that cannot be projected carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    check(document["revision"] == revision + 1, "T127: the refusal left revision " + repr(document["revision"]))
    check(document["state"] == "baselined", "T127: the refusal left the run in " + repr(document["state"]))
    check(document["planDecision"] is None, "T127: the refusal recorded a batch decision: " + repr(document["planDecision"]))
    check(document["attempts"]["decision"] == 0, "T127: the refused first pass spent " + repr(document["attempts"]["decision"]))
    print("a first plan pass the frozen budget could not hold was refused with the code the projection carries and paid no call")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S9 offline-run: one run from its approved plan to its closed verdict.
# Each case drives the machine as the skill does, through its command line, over a
# repository, a decision response file and a review work dir the case writes itself.
# Nothing reaches the net. The prelude below is shared by the four cases.
atelier_run_python='
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")

os.environ["ATELIER_DECISION_THRESHOLD"] = "0.7"
os.environ["ATELIER_DECISION_STATE_BYTES"] = "65536"
os.environ["ATELIER_DECISION_STATE_BYTES_SECOND"] = "131072"
for name in ("ATELIER_DECISION_BASE_URL", "ATELIER_DECISION_API_KEY", "ATELIER_DECISION_MODEL"):
    os.environ.pop(name, None)


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(("git",) + args, cwd=directory, capture_output=True, text=True, check=True)
    return completed.stdout.strip()


def git_raw(directory, *args):
    completed = subprocess.run(("git",) + args, cwd=directory, capture_output=True, text=True, check=True)
    return completed.stdout


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_json(path):
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def document_of(run):
    return read_json(os.path.join(run, "run.json"))


def revision_of(run):
    return document_of(run)["revision"]


def call(run, *args):
    completed = subprocess.run((sys.executable, machine, run) + tuple(args), capture_output=True, text=True)
    return completed.returncode, completed.stdout, completed.stderr


def change(run, command, *args, request_id):
    return call(run, command, *args, "--request-id", request_id, "--expected-revision", str(revision_of(run)))


def code_of(output):
    try:
        return json.loads(output).get("code")
    except ValueError:
        return None


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def request_document(plan_sha256, head, check_argv, allowed, area, dispatch, seam, run_id):
    return {
        "schemaVersion": 1,
        "runId": run_id,
        "approvedPlan": {
            "sha256": plan_sha256,
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": list(area),
            "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-1",
                "title": "offline run",
                "objective": "close one run from its plan to its verdict",
                "testIntent": "a full run emits every receipt and closes verified",
                "allowedPaths": list(allowed),
                "contextPaths": [],
                "check": {"argv": list(check_argv), "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": dispatch,
            "seam": seam,
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": [],
        "operations": [],
    }


def open_run(base, check_argv=("python3", "-V"), allowed=("src",), area=("src",), run_id="run-offline"):
    """A repository on its run branch, its approved request and revision 1."""
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "atelier")
    git(repo, "config", "user.email", "atelier")
    git(repo, "checkout", "-q", "-b", "run-branch")
    write_text(os.path.join(repo, "notes.txt"), "the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    plan = read_bytes(os.path.join(fixtures, "plan.txt"))
    plan_path = os.path.join(base, "approved-plan.md")
    with open(plan_path, "wb") as handle:
        handle.write(plan)
    manifest = request_document(
        hashlib.sha256(plan).hexdigest(),
        head,
        check_argv,
        allowed,
        area,
        "mode: tdd",
        "S9 offline-run",
        run_id,
    )
    request_path = os.path.join(base, "request.json")
    write_json(request_path, manifest)
    run = os.path.join(base, "run")
    os.makedirs(run)
    status, output, error = call(
        run,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "the fixture run could not be opened: " + str(status) + " " + repr(output) + " " + repr(error),
    )
    return {
        "base": base,
        "repo": repo,
        "run": run,
        "head": head,
        "planSha256": hashlib.sha256(plan).hexdigest(),
        "dispatch": manifest["step"]["dispatch"],
    }


def baseline_of(ctx):
    return change(ctx["run"], "baseline", request_id="B-1")


def dispatched(ctx):
    """Open the approved step and seal its closed report, without any production change."""
    status, output, error = change(ctx["run"], "implement-start", request_id="I-1")
    check(status == 0, "implement-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "implement-record", "--report", os.path.join(fixtures, "workflow-report-done.md"), request_id="I-2"
    )
    check(status == 0, "implement-record exited " + str(status) + ": " + repr(output) + " " + repr(error))


def write_step(ctx):
    """The file the approved step adds, inside its allowed path."""
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    write_text(os.path.join(ctx["repo"], "src", "example.py"), "def example():\n    return 1\n")


def write_outside(ctx):
    """A file the run never approved: it sits outside its allowed paths."""
    os.makedirs(os.path.join(ctx["repo"], "outside"), exist_ok=True)
    write_text(os.path.join(ctx["repo"], "outside", "data.txt"), "outside the approved paths\n")


def guard_attempt(ctx, request_id="G-1"):
    return change(ctx["run"], "guard", "--scope", "attempt", request_id=request_id)


def answer(*labels):
    """The probabilities of one answer, written here so no seat is needed."""
    return {"probabilities": dict(labels), "choice": "uncertain", "confidence": 0.5, "joint": 0.5}


def allowed_response(ctx, name, operation_id):
    path = os.path.join(ctx["base"], name)
    write_json(path, {"answers": {operation_id: answer(("allow", 0.9), ("deny", 0.05), ("uncertain", 0.05))}})
    return path


def open_commit(ctx, request_id="C-1"):
    return change(ctx["run"], "operation-open", "--kind", "commit", request_id=request_id)


def decide_commit(ctx, response, request_id="C-2"):
    return change(
        ctx["run"], "operation-decide", "--pass", "1", "--response-file", response, request_id=request_id
    )


def execute_commit(ctx, request_id="C-3"):
    return change(ctx["run"], "operation-execute", request_id=request_id)


def commit_step(ctx, name="allow.json"):
    """The mandatory commit of the guarded attempt, allowed by a response file."""
    status, output, error = open_commit(ctx)
    check(status == 0, "operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = decide_commit(ctx, allowed_response(ctx, name, "C-1"))
    check(status == 0, "operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = execute_commit(ctx)
    check(status == 0, "operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    return git(ctx["repo"], "rev-parse", "HEAD")


def review_work(ctx, round_number, items="workflow-items-clean.json"):
    """The work dir one review round leaves, from the real diff and one items fixture."""
    head = git(ctx["repo"], "rev-parse", "HEAD")
    base = ctx["head"]
    slug = "repo-" + base + ".." + head
    work = os.path.join(ctx["run"], "review", slug + "-r" + str(round_number) + ".work")
    os.makedirs(work, exist_ok=True)
    patch = git_raw(
        ctx["repo"], "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", base + ".." + head
    )
    write_text(os.path.join(work, "diff.patch"), patch)
    write_json(os.path.join(work, "items.json"), read_json(os.path.join(fixtures, items)))
    write_json(
        os.path.join(work, "manifest.json"),
        {
            "schema": "pablo-code-review/manifest/v1",
            "target": {"kind": "range", "text": base + ".." + head, "repo": "repo"},
            "slug": slug,
            "round": round_number,
            "head_sha": head,
            "worktree_head": head,
            "diff": "diff.patch",
            "files": [],
            "prior": [],
        },
    )
    return work


def review_clean(ctx, round_number=1):
    """Seal one review and record its fresh clean gate."""
    status, output, error = change(ctx["run"], "review-start", request_id="V-1")
    check(status == 0, "review-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "review-record", "--work", review_work(ctx, round_number), request_id="V-2"
    )
    check(status == 0, "review-record exited " + str(status) + ": " + repr(output) + " " + repr(error))


def walked_run(base, name="run", check_argv=("python3", "-V")):
    """A run that walked from its approved plan to the clean review of its commit."""
    ctx = open_run(base, check_argv=check_argv)
    status, output, error = baseline_of(ctx)
    check(status == 0, "the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    dispatched(ctx)
    write_step(ctx)
    status, output, error = guard_attempt(ctx)
    check(status == 0, "the guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    ctx["commitHead"] = commit_step(ctx, name + "-allow.json")
    review_clean(ctx)
    return ctx


def completed_run(base, name="run"):
    """A run that walked to its verdict and closed on its branch."""
    ctx = walked_run(base, name)
    status, output, error = change(ctx["run"], "verify", request_id="W-1")
    check(status == 0, "verify exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "complete", request_id="W-2")
    check(status == 0, "complete exited " + str(status) + ": " + repr(output) + " " + repr(error))
    return ctx
'

expect "atelier run T53: a full offline run emits every receipt and a deterministic verified verdict" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_run_python"'
base = tempfile.mkdtemp(prefix="atelier-run-t53-")
try:
    ctx = walked_run(base, "first")
    document = document_of(ctx["run"])
    check(document["state"] == "review-clean", "T53: the walked run is " + repr(document["state"]))
    check("verdict" in document, "T53: the document dropped the verdict key")
    check(document["verdict"] is None, "T53: the open run carries the verdict " + repr(document["verdict"]))
    requested = [receipt["requested"] for receipt in document["receipts"]]
    check(
        requested
        == [
            "init",
            "baseline",
            "implement-start",
            "implement-record",
            "guard",
            "operation-open",
            "operation-decide",
            "operation-execute",
            "review-start",
            "review-record",
        ],
        "T53: the receipts are " + repr(requested),
    )
    revisions = [receipt["revision"] for receipt in document["receipts"]]
    check(revisions == list(range(1, len(revisions) + 1)), "T53: the revisions are " + repr(revisions))
    approved = document["receipts"][0]
    check(
        approved["requested"] == "init" and approved["code"] is None and approved["outcome"] == "advanced",
        "T53: the approved plan receipt is " + repr(approved),
    )
    check(
        document["approvedPlanSha256"] == ctx["planSha256"],
        "T53: the run bound the plan " + repr(document["approvedPlanSha256"]),
    )
    executed = document["receipts"][7]
    check(executed["operation"]["kind"] == "commit", "T53: the commit receipt is " + repr(executed["operation"]))
    check(executed["operation"]["status"] == "executed", "T53: the commit status is " + repr(executed["operation"]["status"]))
    check(
        document["receipts"][6]["decision"]["labels"] == {"C-1": "allow"},
        "T53: the commit label is " + repr(document["receipts"][6]["decision"]["labels"]),
    )
    check(
        executed["paths"] == ["src/example.py"],
        "T53: the committed paths are " + repr(executed["paths"]),
    )
    check(
        "C-1" in git(ctx["repo"], "log", "-1", "--format=%s"),
        "T53: the commit message is " + repr(git(ctx["repo"], "log", "-1", "--format=%s")),
    )
    gate = document["receipts"][9]["guard"]
    check(gate["name"] == "review-gate" and gate["status"] == "passed", "T53: the review gate is " + repr(gate))
    head = git(ctx["repo"], "rev-parse", "HEAD")

    status, output, error = change(ctx["run"], "verify", request_id="W-1")
    check(status == 0, "T53: verify exited " + str(status) + ": " + repr(output) + " " + repr(error))
    verified = json.loads(output)
    check(verified["requested"] == "verify", "T53: the verification receipt is " + repr(verified["requested"]))
    check(verified["outcome"] == "advanced" and verified["code"] is None, "T53: the verification is " + repr(verified))
    check(verified["decision"] is None, "T53: the final verification read a decision " + repr(verified["decision"]))
    check(verified["guard"]["status"] == "passed", "T53: the verification guard is " + repr(verified["guard"]))
    entries = {entry["name"]: entry for entry in verified["guard"]["checks"]}
    check("ticket-check" in entries, "T53: the verification guard names " + repr(entries))
    check(entries["ticket-check"]["status"] == "passed", "T53: the fresh check is " + repr(entries["ticket-check"]))
    check(
        "python3 -V" in entries["ticket-check"]["detail"],
        "T53: the fresh check reads " + repr(entries["ticket-check"]["detail"]),
    )
    document = document_of(ctx["run"])
    check(document["state"] == "verified", "T53: the verification left " + repr(document["state"]))
    check(document["verdict"] == "verified", "T53: the verification left the verdict " + repr(document["verdict"]))

    # The verdict is deterministic: a second run over the same fixture measures the same thing.
    twin = walked_run(os.path.join(base, "second"), "second")
    status, output, error = change(twin["run"], "verify", request_id="W-1")
    check(status == 0, "T53: the twin verify exited " + str(status) + ": " + repr(output) + " " + repr(error))
    repeated = json.loads(output)
    fields = ("outcome", "code", "guard", "reason")
    check(
        {key: repeated[key] for key in fields} == {key: verified[key] for key in fields},
        "T53: the twin verification is " + repr({key: repeated[key] for key in fields}),
    )

    status, output, error = change(ctx["run"], "complete", request_id="W-2")
    check(status == 0, "T53: complete exited " + str(status) + ": " + repr(output) + " " + repr(error))
    closing = json.loads(output)
    check(closing["requested"] == "complete", "T53: the closing receipt is " + repr(closing["requested"]))
    check(closing["outcome"] == "completed", "T53: the closing outcome is " + repr(closing["outcome"]))
    check(closing["code"] is None, "T53: the closing carries " + repr(closing["code"]))
    check(closing["revision"] == verified["revision"] + 1, "T53: the closing revision is " + repr(closing["revision"]))
    document = document_of(ctx["run"])
    check(document["state"] == "completed", "T53: the closed run is " + repr(document["state"]))
    check(document["verdict"] == "verified", "T53: the closed run carries the verdict " + repr(document["verdict"]))
    check(
        git(ctx["repo"], "rev-parse", "--abbrev-ref", "HEAD") == "run-branch",
        "T53: the run branch is " + repr(git(ctx["repo"], "rev-parse", "--abbrev-ref", "HEAD")),
    )
    check(git(ctx["repo"], "rev-parse", "HEAD") == head, "T53: the closed run moved HEAD")
    check(document["repo"]["head"] == head, "T53: the registered head is " + repr(document["repo"]["head"]))
    check(
        git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "",
        "T53: the run branch holds " + repr(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all")),
    )
    print("a full offline run emitted plan, implementation, commit, review and verdict and closed verified")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier run T54: a resumed run never repeats a closed implementation or a closed commit" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_run_python"'
base = tempfile.mkdtemp(prefix="atelier-run-t54-")
try:
    ctx = open_run(base)

    def sealed(name):
        """The observable a resume must leave untouched."""
        document = document_of(ctx["run"])
        return {
            "state": document["state"],
            "revision": document["revision"],
            "attempts": document["attempts"],
            "receipts": len(document["receipts"]),
            "reports": document["attempt"]["reportSha256s"] if document["attempt"] else None,
            "head": git(ctx["repo"], "rev-parse", "HEAD"),
            "bytes": read_bytes(os.path.join(ctx["run"], "run.json")),
        }

    def resumed(before, label):
        after = sealed(label)
        check(after["state"] == before["state"], label + ": the state moved to " + repr(after["state"]))
        check(after["revision"] == before["revision"], label + ": the revision moved to " + repr(after["revision"]))
        check(after["attempts"] == before["attempts"], label + ": the counters moved to " + repr(after["attempts"]))
        check(after["receipts"] == before["receipts"], label + ": the receipts are now " + repr(after["receipts"]))
        check(after["reports"] == before["reports"], label + ": the sealed reports are now " + repr(after["reports"]))
        check(after["head"] == before["head"], label + ": HEAD moved to " + repr(after["head"]))
        check(after["bytes"] == before["bytes"], label + ": the run document was written again")

    status, output, error = baseline_of(ctx)
    check(status == 0, "T54: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    dispatched(ctx)

    # The first interruption: the step is recorded and nothing after it was run.
    recorded = sealed("implement-record")
    check(recorded["state"] == "implementation-recorded", "T54: the recorded run is " + repr(recorded["state"]))
    status, output, error = call(ctx["run"], "status")
    check(status == 0, "T54: status exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check("state=implementation-recorded" in output, "T54: status printed " + repr(output))
    status, output, error = call(ctx["run"], "status", "--json")
    check(status == 0, "T54: status --json exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(json.loads(output) == document_of(ctx["run"]), "T54: status --json printed another document")
    resumed(recorded, "T54: the status read")
    status, output, error = call(
        ctx["run"], "implement-start", "--request-id", "I-1", "--expected-revision", str(recorded["revision"])
    )
    check(status == 0, "T54: the opening replay exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(output == ctx["dispatch"], "T54: the opening replay printed " + repr(output))
    resumed(recorded, "T54: the opening replay")
    stored = document_of(ctx["run"])["receipts"][-1]
    status, output, error = call(
        ctx["run"],
        "implement-record",
        "--report",
        os.path.join(fixtures, "workflow-report-done.md"),
        "--request-id",
        "I-2",
        "--expected-revision",
        str(recorded["revision"]),
    )
    check(status == 0, "T54: the record replay exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(json.loads(output) == stored, "T54: the record replay printed " + repr(output))
    resumed(recorded, "T54: the record replay")

    # The run continues from where it stopped, and the second interruption follows the commit.
    write_step(ctx)
    status, output, error = guard_attempt(ctx)
    check(status == 0, "T54: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    commit_step(ctx, "t54-allow.json")
    committed = sealed("commit")
    check(committed["state"] == "guarded", "T54: the committed run is " + repr(committed["state"]))
    check(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", "T54: the run made " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits")
    status, output, error = call(ctx["run"], "status", "--json")
    check(status == 0, "T54: the second status exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(json.loads(output)["state"] == "guarded", "T54: the second status is " + repr(json.loads(output)["state"]))
    resumed(committed, "T54: the second status read")
    for command, arguments, request_id in (
        ("guard", ("--scope", "attempt"), "G-1"),
        ("operation-open", ("--kind", "commit"), "C-1"),
        ("operation-decide", ("--pass", "1", "--response-file", allowed_response(ctx, "t54-allow.json", "C-1")), "C-2"),
        ("operation-execute", (), "C-3"),
    ):
        status, output, error = call(
            ctx["run"], command, *arguments, "--request-id", request_id, "--expected-revision", str(committed["revision"])
        )
        check(status == 0, "T54: the replay of " + command + " exited " + str(status) + ": " + repr(output) + " " + repr(error))
        check(json.loads(output)["requestId"] == request_id, "T54: the replay of " + command + " printed " + repr(output))
        resumed(committed, "T54: the replay of " + command)
    check(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", "T54: the replays left " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits")
    document = document_of(ctx["run"])
    check(
        [receipt["requested"] for receipt in document["receipts"]].count("implement-start") == 1,
        "T54: the run sealed " + repr([receipt["requested"] for receipt in document["receipts"]]),
    )
    check(document["attempts"]["implementation"] == 1, "T54: the implementation counter is " + repr(document["attempts"]["implementation"]))
    check(document["attempts"]["review"] == 0, "T54: the review counter is " + repr(document["attempts"]["review"]))

    # A third interruption: the run is closed, and the resume of the closure repeats nothing.
    review_clean(ctx)
    status, output, error = change(ctx["run"], "verify", request_id="W-1")
    check(status == 0, "T54: verify exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "complete", request_id="W-2")
    check(status == 0, "T54: complete exited " + str(status) + ": " + repr(output) + " " + repr(error))
    closed = sealed("complete")
    check(closed["state"] == "completed", "T54: the closed run is " + repr(closed["state"]))
    status, output, error = call(ctx["run"], "status", "--json")
    check(status == 0, "T54: the closing status exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(json.loads(output)["verdict"] == "verified", "T54: the closing status carries " + repr(json.loads(output)["verdict"]))
    resumed(closed, "T54: the closing status read")
    stored_closing = document_of(ctx["run"])["receipts"][-1]
    for command, request_id in (("complete", "W-2"), ("verify", "W-1")):
        status, output, error = call(
            ctx["run"], command, "--request-id", request_id, "--expected-revision", str(closed["revision"])
        )
        check(status == 0, "T54: the replay of " + command + " exited " + str(status) + ": " + repr(output) + " " + repr(error))
        check(json.loads(output)["requestId"] == request_id, "T54: the replay of " + command + " printed " + repr(output))
        resumed(closed, "T54: the replay of " + command)
    check(
        json.loads(call(ctx["run"], "complete", "--request-id", "W-2", "--expected-revision", str(closed["revision"]))[1])
        == stored_closing,
        "T54: the replay of the closure printed another receipt",
    )
    check(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", "T54: the closure left " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits")
    print("the three interruptions resumed without repeating the recorded step, the commit or the closure")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier run T55: a change outside the approved paths never reaches a successful final state" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_run_python"'
base = tempfile.mkdtemp(prefix="atelier-run-t55-")
try:
    ctx = open_run(base)
    status, output, error = baseline_of(ctx)
    check(status == 0, "T55: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error))
    dispatched(ctx)
    write_step(ctx)
    write_outside(ctx)
    outside = os.path.join(ctx["repo"], "outside", "data.txt")

    # The attempt carries a path the run never approved: the guard names it and nothing is committed.
    status, output, error = guard_attempt(ctx)
    check(status == 1, "T55: the guard over the offender exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DIFF_OUTSIDE_PATHS", "T55: the offender carries " + repr(code_of(output)))
    rejected = json.loads(output)
    check(rejected["paths"] == ["outside/data.txt"], "T55: the offender paths are " + repr(rejected["paths"]))
    document = document_of(ctx["run"])
    check(document["state"] == "implementation-recorded", "T55: the refused guard left " + repr(document["state"]))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T55: the refused guard committed anyway")
    check(document["attempts"]["review"] == 0, "T55: the refused guard reviewed " + repr(document["attempts"]["review"]))

    # The offender goes, the attempt passes its guards and the seat allows the mandatory commit.
    os.remove(outside)
    status, output, error = guard_attempt(ctx, "G-2")
    check(status == 0, "T55: the clean guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = open_commit(ctx)
    check(status == 0, "T55: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = decide_commit(ctx, allowed_response(ctx, "t55-allow.json", "C-1"))
    check(status == 0, "T55: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error))

    # The offender comes back: the stored allow never commits it.
    write_outside(ctx)
    status, output, error = execute_commit(ctx)
    check(status == 1, "T55: the execute over the offender exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DIFF_OUTSIDE_PATHS", "T55: the allowed commit carries " + repr(code_of(output)))
    document = document_of(ctx["run"])
    check(document["state"] == "guarded", "T55: the allowed commit left " + repr(document["state"]))
    check(document["pendingOperation"]["result"] is None, "T55: the allowed commit recorded " + repr(document["pendingOperation"]["result"]))
    check(git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], "T55: the allowed commit ran anyway")

    # With the offender gone the same approved commit runs once.
    os.remove(outside)
    status, output, error = execute_commit(ctx, "C-4")
    check(status == 0, "T55: the commit exited " + str(status) + ": " + repr(output) + " " + repr(error))
    committed = git(ctx["repo"], "rev-parse", "HEAD")
    check(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD") == "1", "T55: the run left " + repr(git(ctx["repo"], "rev-list", "--count", ctx["head"] + "..HEAD")) + " commits")
    review_clean(ctx)

    # A path the run never approved reaches the committed range: the verification refuses it.
    write_outside(ctx)
    commit(ctx["repo"], "a path the run never measured")
    status, output, error = change(ctx["run"], "verify", request_id="W-1")
    check(status == 1, "T55: the verification over the stray commit exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "DIFF_OUTSIDE_PATHS", "T55: the stray commit carries " + repr(code_of(output)))
    check(json.loads(output)["paths"] == ["outside/data.txt"], "T55: the verification names " + repr(json.loads(output)["paths"]))
    document = document_of(ctx["run"])
    check(document["state"] == "review-clean", "T55: the refused verification left " + repr(document["state"]))
    check(document["verdict"] is None, "T55: the refused verification left the verdict " + repr(document["verdict"]))
    status, output, error = change(ctx["run"], "complete", request_id="W-2")
    check(status == 1, "T55: the close of an unverified run exited " + str(status) + ": " + repr(output))
    check(document_of(ctx["run"])["state"] == "review-clean", "T55: the refused close left " + repr(document_of(ctx["run"])["state"]))

    # The offender leaves and the valid run closes: no path outside the scope survives.
    git(ctx["repo"], "reset", "--hard", committed)
    check(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", "T55: the repository holds " + repr(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all")))
    status, output, error = change(ctx["run"], "verify", request_id="W-3")
    check(status == 0, "T55: the valid verification exited " + str(status) + ": " + repr(output) + " " + repr(error))
    verified = json.loads(output)
    check(verified["paths"] == ["src/example.py"], "T55: the verified paths are " + repr(verified["paths"]))
    status, output, error = change(ctx["run"], "complete", request_id="W-4")
    check(status == 0, "T55: the valid close exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(ctx["run"])
    check(document["state"] == "completed", "T55: the valid run closed in " + repr(document["state"]))
    check(document["verdict"] == "verified", "T55: the valid run carries the verdict " + repr(document["verdict"]))
    check(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", "T55: the closed run holds " + repr(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all")))
    changed = git(ctx["repo"], "diff", "--name-only", ctx["head"] + "..HEAD").split("\n")
    check(changed == ["src/example.py"], "T55: the closed range names " + repr(changed))
    check(not any(path.startswith("outside/") for path in changed), "T55: the closed range holds " + repr(changed))
    print("a path outside the approved paths was refused by the guard and again by the final verification")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier run T56: a terminal run refuses every later mutation with RUN_COMPLETED" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_run_python"'
base = tempfile.mkdtemp(prefix="atelier-run-t56-")
try:
    ctx = completed_run(base, "closed")
    document = document_of(ctx["run"])
    check(document["state"] == "completed", "T56: the closed run is " + repr(document["state"]))
    check(document["verdict"] == "verified", "T56: the closed run carries " + repr(document["verdict"]))
    head = git(ctx["repo"], "rev-parse", "HEAD")

    # Every mutation after the successful closure is refused, and it still leaves its receipt.
    for command, arguments, request_id in (
        ("guard", ("--scope", "attempt"), "T-1"),
        ("verify", (), "T-2"),
        ("complete", (), "T-3"),
        ("operation-open", ("--kind", "commit"), "T-4"),
    ):
        before = document_of(ctx["run"])
        status, output, error = change(ctx["run"], command, *arguments, request_id=request_id)
        check(status == 1, "T56: " + command + " after the closure exited " + str(status) + ": " + repr(output))
        receipt = json.loads(output)
        check(receipt["code"] == "RUN_COMPLETED", "T56: " + command + " after the closure carries " + repr(receipt["code"]))
        check(receipt["outcome"] == "rejected", "T56: " + command + " after the closure is " + repr(receipt["outcome"]))
        check(receipt["requestId"] == request_id, "T56: the receipt names " + repr(receipt["requestId"]))
        after = document_of(ctx["run"])
        check(after["state"] == "completed", "T56: " + command + " left the run in " + repr(after["state"]))
        check(after["verdict"] == "verified", "T56: " + command + " left the verdict " + repr(after["verdict"]))
        check(after["revision"] == before["revision"] + 1, "T56: " + command + " left revision " + repr(after["revision"]))
        check(receipt["revision"] == before["revision"] + 1, "T56: the receipt of " + command + " is " + repr(receipt["revision"]))
        check(len(after["receipts"]) == len(before["receipts"]) + 1, "T56: " + command + " left " + repr(len(after["receipts"])) + " receipts")
        check(git(ctx["repo"], "rev-parse", "HEAD") == head, "T56: " + command + " moved HEAD")
        check(git(ctx["repo"], "status", "--porcelain", "--untracked-files=all") == "", "T56: " + command + " left " + repr(git(ctx["repo"], "status", "--untracked-files=all")))

    # A run that closed in failure refuses the same mutations, with its own verdict untouched.
    failed = open_run(os.path.join(base, "failed"), run_id="run-failed")
    status, output, error = baseline_of(failed)
    check(status == 0, "T56: the failed fixture baseline exited " + str(status) + ": " + repr(output))
    dispatched(failed)
    write_step(failed)
    status, output, error = guard_attempt(failed)
    check(status == 0, "T56: the failed fixture guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = open_commit(failed)
    check(status == 0, "T56: the failed fixture open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    denial = os.path.join(failed["base"], "deny.json")
    write_json(denial, {"answers": {"C-1": answer(("allow", 0.05), ("deny", 0.9), ("uncertain", 0.05))}})
    status, output, error = decide_commit(failed, denial)
    check(status == 1, "T56: the denial exited " + str(status) + ": " + repr(output) + " " + repr(error))
    document = document_of(failed["run"])
    check(document["state"] == "failed", "T56: the denial left " + repr(document["state"]))
    check(document["verdict"] == "failed", "T56: the denial left the verdict " + repr(document["verdict"]))
    for command, request_id in (("verify", "T-5"), ("complete", "T-6")):
        before = document_of(failed["run"])
        status, output, error = change(failed["run"], command, request_id=request_id)
        check(status == 1, "T56: " + command + " after the failure exited " + str(status) + ": " + repr(output))
        receipt = json.loads(output)
        check(receipt["code"] == "RUN_COMPLETED", "T56: " + command + " after the failure carries " + repr(receipt["code"]))
        after = document_of(failed["run"])
        check(after["state"] == "failed", "T56: " + command + " left the failed run in " + repr(after["state"]))
        check(after["verdict"] == "failed", "T56: " + command + " left the failed verdict " + repr(after["verdict"]))
        check(after["revision"] == before["revision"] + 1, "T56: " + command + " left revision " + repr(after["revision"]))
        check(len(after["receipts"]) == len(before["receipts"]) + 1, "T56: " + command + " left " + repr(len(after["receipts"])) + " receipts")
    check(git(failed["repo"], "rev-parse", "HEAD") == failed["head"], "T56: the failed run committed after its denial")
    print("a completed run and a failed run both refused every later mutation with RUN_COMPLETED")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S10 published-artifact: the skill is published as one artifact, with its
# dependencies declared, its index row, its dated changelog entry and no configured identity.
expect "atelier artifact T57: the skill declares its dependencies and its contracts without another runtime" 0 \
  python3 -c '
import glob
import os
import sys

root, scripts, fixtures = sys.argv[1], sys.argv[2], sys.argv[3]
skill = os.path.join(root, "skills", "coding", "pablo-atelier")
sys.path.insert(0, os.path.join(root, "scripts"))
from check_repo import SKILL_REF_RE, parse_frontmatter

problems = []


def check(ok, message):
    if not ok:
        problems.append(message)


def text_of(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


skill_text = text_of(os.path.join(skill, "SKILL.md"))
fields, error = parse_frontmatter(skill_text)
check(error is None, "T57: the frontmatter does not parse: " + str(error))
fields = fields if isinstance(fields, dict) else {}
check(fields.get("name") == "pablo-atelier", "T57: the name is " + repr(fields.get("name")))
summary = fields.get("summary", "")
check(0 < len(summary) <= 100, "T57: the summary is " + repr(summary) + " with " + str(len(summary)) + " characters")
check(fields.get("model") is None, "T57: the frontmatter carries the harness field model: " + repr(fields.get("model")))
description = fields.get("description", "")
check(len(description) >= 20, "T57: the description is shorter than a routing line")

published = {}
for path in glob.glob(os.path.join(root, "skills", "*", "*", "SKILL.md")):
    parsed, broken = parse_frontmatter(text_of(path))
    if broken is None and isinstance(parsed, dict):
        published[parsed.get("name")] = path
dependencies = set(SKILL_REF_RE.findall(skill_text))
check(
    dependencies == {"pablo-code-review", "find-pi-session"},
    "T57: the declared dependencies are " + repr(sorted(dependencies)),
)
for dependency in sorted(dependencies):
    check(dependency in published, "T57: the dependency skill:" + dependency + " is not published")
    check("skill:" + dependency in description, "T57: the description does not name skill:" + dependency)

required = (
    "## Harness prerequisite",
    "## Dependencies",
    "## The sequence",
    "## Configuration",
    "## How a label is decided",
    "## Escalation",
    "## Operations",
    "## Fail closed",
    "## Never",
    "HUMAN_APPROVAL_REQUIRED",
    "**Approved run:**",
    "**Corrida aprobada:**",
    "**Irreversible operations in a run:**",
    "**Operaciones irreversibles en corrida:**",
    "code-implementer",
    "mode: tdd",
    "seam confirmed:",
    "code-planner",
    "analyst",
    "code-review",
    "status --json",
    "init",
    "baseline",
    "plan-decide",
    "implement-start",
    "implement-record",
    "guard --scope attempt",
    "review-start",
    "review-record",
    "repair-open",
    "repair-start",
    "repair-record",
    "verify",
    "complete",
    "operation-open",
    "operation-decide",
    "operation-execute",
    "decision-analyst",
    "decision-human",
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
    "so a run that declares plan questions or an operation still needs them before the",
    "final verification 4 KiB, verdict 1 KiB",
    "config.json",
    "DECISION_PENDING",
    "CONFIRMATION_DENIED",
    "MODEL_UNAVAILABLE",
    "MODEL_OUTPUT_INVALID",
    "ATTEMPT_BUDGET_EXHAUSTED",
    "RUN_COMPLETED",
    "REVIEW_BLOCKED",
    "INVALID_TRANSITION",
    "needsHuman",
)
# A needle is a phrase of the runbook, not a byte sequence of one of its lines: both sides are read
# with their runs of whitespace collapsed, so a re-wrap of a sentence keeps the case green while a
# reworded one still reddens it.
flat_skill_text = " ".join(skill_text.split())
for needle in required:
    check(
        " ".join(needle.split()) in flat_skill_text,
        "T57: the skill does not carry " + repr(needle),
    )

found = set()
for directory, subdirectories, names in os.walk(skill):
    subdirectories[:] = [name for name in subdirectories if name != "__pycache__"]
    for name in names:
        if name.endswith(".pyc"):
            continue
        found.add(os.path.relpath(os.path.join(directory, name), skill))
expected = {
    "README.md",
    "SKILL.md",
    "scripts/atelier_decision.py",
    "scripts/atelier_kernel.py",
    "scripts/atelier_machine.py",
    "scripts/atelier_pr_body.py",
}
check(found == expected, "T57: the artifact holds " + repr(sorted(found)))
for name in ("atelier_decision.py", "atelier_kernel.py", "atelier_machine.py", "atelier_pr_body.py"):
    check(
        os.path.isfile(os.path.join(scripts, name)),
        "T57: the skill runs no script named " + name,
    )
for name in ("pyproject.toml", "setup.py", "setup.cfg", "package.json", "__init__.py", "__main__.py"):
    check(
        not glob.glob(os.path.join(skill, "**", name), recursive=True),
        "T57: the artifact carries a runtime entry point: " + name,
    )

runner = text_of(os.path.join(root, "tests", "run_tests.sh"))
fixture_names = sorted(os.path.basename(path) for path in glob.glob(os.path.join(fixtures, "*")))
orphans = [name for name in fixture_names if name not in runner]
check(not orphans, "T57: no case of the runner names the fixtures " + repr(orphans))

if problems:
    for problem in problems:
        print(problem)
    sys.exit(1)
print(
    str(len(found))
    + " files, "
    + str(len(dependencies))
    + " dependencies, "
    + str(len(required))
    + " required strings and "
    + str(len(fixture_names))
    + " named fixtures checked"
)
' "$ROOT" "$atelier_scripts" "$atelier_fix"

expect "atelier artifact T58: the generated catalog and the dated changelog describe the artifact" 0 \
  python3 -c '
import os
import re
import sys

root = sys.argv[1]
with open(os.path.join(root, "skills", "README.md"), encoding="utf-8") as handle:
    index_text = handle.read()
with open(os.path.join(root, "CHANGELOG.md"), encoding="utf-8") as handle:
    changelog_text = handle.read()

ROW = "[`pablo-atelier`](./coding/pablo-atelier/SKILL.md)"
DATED = "## 2026-12-15"
ARTIFACT = "`skills/coding/pablo-atelier/"
ENTRY = re.compile(r"^- (`[^`]+`(?:, `[^`]+`| and `[^`]+`)*):\s+\S")


def dated_block(text):
    lines = text.split("\n")
    if DATED not in lines:
        return None
    start = lines.index(DATED)
    block = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        block.append(line)
    return block


def without_block(text, heading):
    lines = text.split("\n")
    if heading not in lines:
        return text
    start = lines.index(heading)
    end = start + 1
    while end < len(lines) and not lines[end].startswith("## "):
        end += 1
    return "\n".join(lines[:start] + lines[end:])


def scan(index, changelog):
    problems = []
    if ROW not in index:
        problems.append("T58: the generated index does not list pablo-atelier with its path")
    headings = [line for line in changelog.split("\n") if line.startswith("## ")]
    if not headings or headings[0] != DATED:
        problems.append("T58: the newest changelog block is " + repr(headings[0] if headings else None))
    block = dated_block(changelog)
    if block is None:
        problems.append("T58: the changelog carries no " + DATED + " block")
        return problems
    entries = [line for line in block if ENTRY.match(line)]
    if not entries:
        problems.append("T58: the " + DATED + " block holds no entry whose first element is a path")
    if not any(ARTIFACT in line for line in entries):
        problems.append("T58: no entry of the block names " + ARTIFACT)
    return problems


problems = scan(index_text, changelog_text)
if not scan(index_text.replace(ROW, ""), changelog_text):
    problems.append("T58: the case stays green without the index row")
if not scan(index_text, without_block(changelog_text, DATED)):
    problems.append("T58: the case stays green without the dated block")

if problems:
    for problem in problems:
        print(problem)
    sys.exit(1)
print("the index row and the dated changelog block both describe pablo-atelier, and each one alone turns the case red")
' "$ROOT"

expect "atelier artifact T140: the runbook pairs the widening refusal with TICKET_OUTSIDE_GOAL and both repair-start rows name resolvedFindings" 0 \
  python3 -c '
import os
import sys

root = sys.argv[1]
skill = os.path.join(root, "skills", "coding", "pablo-atelier")
REPAIR = "### 9. Repair"
ROW = "| `M repair-start"


def read(name):
    with open(os.path.join(skill, name), encoding="utf-8") as handle:
        return handle.read()


def flat(text):
    return " ".join(text.split())


def repair_section(text):
    at = text.index(REPAIR)
    after = text.find("### ", at + len(REPAIR))
    return flat(text[at:after if after != -1 else len(text)])


def command_rows(text):
    return [flat(line) for line in text.split("\n") if flat(line).startswith(ROW)]


problems = []
skill_text = read("SKILL.md")
readme_text = read("README.md")
if REPAIR not in skill_text:
    problems.append("T140: the runbook carries no " + REPAIR + " section")
else:
    section = repair_section(skill_text)
    if "widen" not in section:
        problems.append("T140: the repair step states no widening refusal")
    else:
        at = section.index("widen")
        clause = section[at:section.index(".", at)]
        if "TICKET_OUTSIDE_GOAL" not in clause:
            problems.append("T140: the widening clause names no TICKET_OUTSIDE_GOAL: " + clause)
        if "TICKET_INVALID" in clause:
            problems.append("T140: the widening clause names TICKET_INVALID: " + clause)
for name, text in (("SKILL.md", skill_text), ("README.md", readme_text)):
    rows = command_rows(text)
    if len(rows) != 1:
        problems.append("T140: " + name + " carries " + str(len(rows)) + " repair-start command rows")
    elif "resolvedFindings" not in rows[0]:
        problems.append("T140: the repair-start row of " + name + " names no resolvedFindings: " + rows[0])
if problems:
    for problem in problems:
        print(problem)
    sys.exit(1)
print("the widening refusal names TICKET_OUTSIDE_GOAL and both repair-start rows name resolvedFindings")
' "$ROOT"

expect "atelier artifact T59: no configured provider or model identity enters a versioned file" 0 \
  python3 -c '
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
MODEL_VALUE = "atelier-synthetic-primary-model-value"
SECOND_VALUE = "atelier-synthetic-second-pass-budget"
MODEL_LINE = "model: synthetic-identity"
RUNNER = "tests/run_tests.sh"


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def value_hits(paths):
    hits = []
    for path in paths:
        try:
            data = read(path)
        except OSError:
            continue
        for value in (MODEL_VALUE, SECOND_VALUE):
            if value.encode("utf-8") in data:
                hits.append(path + " carries " + value)
    return hits


def frontmatter_model(path):
    try:
        text = read(path).decode("utf-8", "replace")
    except OSError:
        return False
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            return False
        if line.startswith("model:"):
            return True
    return False


listed = subprocess.run(
    ["git", "-C", root, "ls-files", "--cached", "--others", "--exclude-standard"],
    capture_output=True,
    text=True,
)
if listed.returncode != 0:
    print("T59: git ls-files exited " + str(listed.returncode) + ": " + listed.stderr.strip())
    sys.exit(1)
scanned = [os.path.join(root, rel) for rel in listed.stdout.split("\n") if rel]
# The runner defines the two synthetic values this case searches for, so the scan
# leaves it out, the way the portability check leaves out its own patterns.
scanned = [path for path in scanned if os.path.relpath(path, root) != RUNNER]
problems = value_hits(scanned)
for path in scanned:
    if os.path.basename(path) == "SKILL.md" and frontmatter_model(path):
        problems.append(os.path.relpath(path, root) + " carries model: in its frontmatter")

# Control positive: a temporary copy of the published skill, with either value in it,
# is reported by the same two readers, so the scan above can go red.
base = tempfile.mkdtemp(prefix="atelier-artifact-t59-")
try:
    source = os.path.join(root, "skills", "coding", "pablo-atelier", "SKILL.md")
    first = os.path.join(base, "first.md")
    shutil.copyfile(source, first)
    with open(first, "a", encoding="utf-8") as handle:
        handle.write("\n" + MODEL_VALUE + "\n")
    if not value_hits([first]):
        problems.append("T59: the value scan does not report a copy that carries " + MODEL_VALUE)
    second = os.path.join(base, "second.md")
    with open(second, "w", encoding="utf-8") as handle:
        handle.write("budget: " + SECOND_VALUE + "\n")
    if not value_hits([second]):
        problems.append("T59: the value scan does not report a copy that carries " + SECOND_VALUE)
    overridden = os.path.join(base, "overridden", "SKILL.md")
    os.makedirs(os.path.dirname(overridden))
    lines = open(source, encoding="utf-8").read().split("\n")
    with open(overridden, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines[:1] + [MODEL_LINE] + lines[1:]))
    if not frontmatter_model(overridden):
        problems.append("T59: the frontmatter reader does not report model: in a temporary copy")
    if value_hits([overridden]):
        problems.append("T59: the frontmatter control carries a configured value and confuses the two readers")
finally:
    shutil.rmtree(base, ignore_errors=True)

fixture = os.path.join(root, "tests", "fixtures", "pablo-atelier", "pr-body")
fixture_document = json.loads(read(os.path.join(fixture, "ledger.json")).decode("utf-8"))
for index, receipt in enumerate(fixture_document["receipts"]):
    record = receipt.get("decision")
    if record is None:
        continue
    if record.get("source") != "response-file" or record.get("model") is not None:
        problems.append(
            "T59: the fixture decision "
            + str(index + 1)
            + " carries the source "
            + repr(record.get("source"))
            + " and the model "
            + repr(record.get("model"))
        )
model_lines = [
    line
    for line in read(os.path.join(fixture, "body.md")).decode("utf-8").split("\n")
    if line.strip().startswith("model:")
]
if model_lines != ["  model: not recorded (response-file)"] * 3:
    problems.append("T59: the versioned golden carries the model lines " + repr(model_lines))

if problems:
    for problem in problems:
        print(problem)
    sys.exit(1)
print(str(len(scanned)) + " versioned files carry neither synthetic value and no skill frontmatter declares a model")
' "$ROOT"

expect "atelier artifact T60: the documented subcommands are exactly the parser subcommands" 0 \
  python3 -c '
import argparse
import os
import re
import sys

root = sys.argv[1]
skill = os.path.join(root, "skills", "coding", "pablo-atelier", "SKILL.md")
scripts = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts")
UNDOCUMENTED = "t60-synthetic-command"
ROW = re.compile(r"`M\s+([a-z][a-z0-9-]*)")


def commands_section(text):
    lines = text.split("\n")
    if "## Commands" not in lines:
        return []
    start = lines.index("## Commands")
    section = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        section.append(line)
    return section


def documented_commands(text):
    commands = []
    for line in commands_section(text):
        columns = line.split("|")
        if line.startswith("|") and len(columns) > 2:
            found = ROW.search(columns[1])
            if found:
                commands.append(found.group(1))
    return commands


def parser_commands(module):
    for action in module.build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return list(action.choices)
    return []


def repeated(names):
    return sorted({name for name in names if names.count(name) > 1})


def compare(documented, accepted):
    problems = []
    if not documented:
        problems.append("the Commands table documents no subcommand")
    if not accepted:
        problems.append("the parser registers no subcommand")
    if repeated(documented):
        problems.append("the Commands table repeats " + repr(repeated(documented)))
    if repeated(accepted):
        problems.append("the parser registers " + repr(repeated(accepted)) + " twice")
    for name in sorted(set(documented) - set(accepted)):
        problems.append("the Commands table documents and the parser refuses " + repr(name))
    for name in sorted(set(accepted) - set(documented)):
        problems.append("the parser accepts and the Commands table does not document " + repr(name))
    return problems


sys.path.insert(0, scripts)
import atelier_machine

with open(skill, encoding="utf-8") as handle:
    documented = documented_commands(handle.read())
accepted = parser_commands(atelier_machine)
problems = compare(documented, accepted)

mutants = (
    ("one documented command removed", documented[1:], accepted),
    ("one undocumented subcommand added", documented, accepted + [UNDOCUMENTED]),
)
detected = 0
for label, left, right in mutants:
    if compare(left, right):
        detected += 1
    else:
        problems.append("the comparison stays green with " + label)

if problems:
    for problem in problems:
        print("T60: " + problem)
    sys.exit(1)
print(
    "T60: "
    + str(len(documented))
    + " documented commands and "
    + str(len(accepted))
    + " parser subcommands compared, "
    + str(detected)
    + " of 2 mutations detected"
)
' "$ROOT"

expect "atelier state T106: init freezes the default configuration when only the account variables are set" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
ACCOUNT = (
    ("ATELIER_DECISION_BASE_URL", "https://example.test/v1/systemone"),
    ("ATELIER_DECISION_API_KEY", "fixture-account-key-not-a-real-credential"),
    ("ATELIER_DECISION_MODEL", "fixture-account-model"),
)
NUMBERS = (
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
DEFAULTS = {
    "stateBytes": 65536,
    "stateBytesSecond": 131072,
    "threshold": 0.7,
    "timeoutSeconds": 120.0,
}


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


for name in NUMBERS:
    os.environ.pop(name, None)
for name, value in ACCOUNT:
    os.environ[name] = value

base = tempfile.mkdtemp(prefix="atelier-state-t106-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-default-config",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-106",
                "title": "default configuration",
                "objective": "freeze the four defaults at init",
                "testIntent": "only the account variables are set",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 configuration",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T106: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    config_path = os.path.join(run_dir, "config.json")
    check(
        os.path.isfile(config_path),
        "T106: init wrote no config.json and printed " + repr(output) + " and " + repr(error),
    )
    with open(config_path, "rb") as handle:
        sealed = json.loads(handle.read().decode("utf-8"))
    check(
        sealed.get("config") == DEFAULTS,
        "T106: the frozen configuration is " + repr(sealed.get("config")),
    )
    print("the four defaults were frozen under the account variables alone")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# The model alone makes the environment configure the decision seat, and the four
# values it freezes are still the defaults: only the account names are set.
expect "atelier state T107: init freezes defaults when only ATELIER_DECISION_MODEL is set" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
CLEARED = (
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
DEFAULTS = {
    "stateBytes": 65536,
    "stateBytesSecond": 131072,
    "threshold": 0.7,
    "timeoutSeconds": 120.0,
}


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


for name in CLEARED:
    os.environ.pop(name, None)
os.environ["ATELIER_DECISION_MODEL"] = "fixture-account-model"

base = tempfile.mkdtemp(prefix="atelier-state-t107-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-model-only-config",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-107",
                "title": "model-only configuration",
                "objective": "freeze the four defaults at init",
                "testIntent": "only the model is set",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 configuration",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T107: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    config_path = os.path.join(run_dir, "config.json")
    check(
        os.path.isfile(config_path),
        "T107: init wrote no config.json and printed " + repr(output) + " and " + repr(error),
    )
    with open(config_path, "rb") as handle:
        sealed = json.loads(handle.read().decode("utf-8"))
    check(
        sealed.get("config") == DEFAULTS,
        "T107: the frozen configuration is " + repr(sealed.get("config")),
    )
    print("the four defaults were frozen under the model variable alone")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# A manifest that declares a question or an operation makes a run whose frozen
# configuration cannot be read, so init freezes the four code defaults even when
# the environment names no decision variable at all.
expect "atelier state T110: init always freezes the configuration, including with an empty decision environment" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
CLEARED = (
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
DEFAULTS = {
    "stateBytes": 65536,
    "stateBytesSecond": 131072,
    "threshold": 0.7,
    "timeoutSeconds": 120.0,
}


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


for name in CLEARED:
    os.environ.pop(name, None)

base = tempfile.mkdtemp(prefix="atelier-state-t110-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-empty-decision-environment",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-110",
                "title": "empty decision environment",
                "objective": "freeze the four code defaults at init",
                "testIntent": "the environment names no decision variable",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 configuration",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [
            {"kind": "commit", "operationId": "O-1", "message": "record the change"}
        ],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T110: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    config_path = os.path.join(run_dir, "config.json")
    check(
        os.path.isfile(config_path),
        "T110: init wrote no config.json and printed " + repr(output) + " and " + repr(error),
    )
    with open(config_path, "rb") as handle:
        sealed = json.loads(handle.read().decode("utf-8"))
    check(
        sealed.get("config") == DEFAULTS,
        "T110: the frozen configuration is " + repr(sealed.get("config")),
    )
    print("the four code defaults were frozen with no decision variable in the environment")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# The base URL and the key each turn the freeze on by themselves: one of the two
# variables alone, with the other ten names set to nothing, freezes the four values.
expect "atelier state T111: the base URL and the key each turn the frozen configuration on" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
CLEARED = (
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
ACCOUNT = (
    ("base-url", "ATELIER_DECISION_BASE_URL", "https://example.test/v1/systemone"),
    ("api-key", "ATELIER_DECISION_API_KEY", "fixture-account-key-not-a-real-credential"),
)
DEFAULTS = {
    "stateBytes": 65536,
    "stateBytesSecond": 131072,
    "threshold": 0.7,
    "timeoutSeconds": 120.0,
}


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="atelier-state-t111-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-one-operand-config",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-111",
                "title": "one operand",
                "objective": "freeze the four values from one account variable",
                "testIntent": "the base URL alone and the key alone",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 configuration",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    for label, name, value in ACCOUNT:
        for cleared in CLEARED:
            os.environ.pop(cleared, None)
        os.environ[name] = value
        run_dir = os.path.join(base, "run-" + label)
        os.makedirs(run_dir)
        status, output, error = machine_run(
            run_dir,
            "init",
            "--repo",
            repo,
            "--request",
            request_path,
            "--plan",
            plan_path,
            "--request-id",
            "R-1",
            "--expected-revision",
            "0",
        )
        check(
            status == 0,
            "T111: with the "
            + label
            + " init exited "
            + str(status)
            + " printing "
            + repr(output)
            + " and "
            + repr(error),
        )
        config_path = os.path.join(run_dir, "config.json")
        check(
            os.path.isfile(config_path),
            "T111: with the "
            + label
            + " init wrote no config.json and printed "
            + repr(output)
            + " and "
            + repr(error),
        )
        with open(config_path, "rb") as handle:
            sealed = json.loads(handle.read().decode("utf-8"))
        check(
            sealed.get("config") == DEFAULTS,
            "T111: with the " + label + " the frozen configuration is " + repr(sealed.get("config")),
        )
    print("the base URL alone and the key alone each froze the four values")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# The baseline is the behaviour T106 no longer asserts: a run whose configuration
# was frozen at init reaches its baseline and stays there.
expect "atelier state T112: a run whose configuration was frozen at init reaches its baseline" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
ACCOUNT = (
    ("ATELIER_DECISION_BASE_URL", "https://example.test/v1/systemone"),
    ("ATELIER_DECISION_API_KEY", "fixture-account-key-not-a-real-credential"),
    ("ATELIER_DECISION_MODEL", "fixture-account-model"),
)
NUMBERS = (
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


for name in NUMBERS:
    os.environ.pop(name, None)
for name, value in ACCOUNT:
    os.environ[name] = value

base = tempfile.mkdtemp(prefix="atelier-state-t112-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-frozen-configuration-baseline",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-112",
                "title": "baseline of a frozen run",
                "objective": "reach the baseline of a run whose configuration was frozen at init",
                "testIntent": "the frozen configuration is read and the baseline advances",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 baseline",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T112: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    status, output, error = machine_run(
        run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "1"
    )
    check(
        status == 0,
        "T112: the baseline exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    check(document["state"] == "baselined", "T112: the baseline left " + repr(document["state"]))
    print("the run frozen at init reached its baseline")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# A numeric decision value that init cannot read is not an absent one: the seat
# would replace it with its default, so init refuses it with DECISION_INVALID
# before any value is frozen, and a threshold that spells the number is accepted.
expect "atelier state T113: an empty or unparsable numeric decision value refuses init with DECISION_INVALID" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
CLEARED = (
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
OPERANDS = (
    (
        "ATELIER_DECISION_THRESHOLD",
        "",
        "ATELIER_DECISION_THRESHOLD must be a number between 0 and 1, got \x27\x27",
    ),
    (
        "ATELIER_DECISION_TIMEOUT_SECONDS",
        "",
        "ATELIER_DECISION_TIMEOUT_SECONDS must be a positive number of seconds",
    ),
    (
        "ATELIER_DECISION_STATE_BYTES",
        "",
        "ATELIER_DECISION_STATE_BYTES must be a positive number of bytes",
    ),
    (
        "ATELIER_DECISION_STATE_BYTES_SECOND",
        "",
        "ATELIER_DECISION_STATE_BYTES_SECOND must be a positive number of bytes",
    ),
    (
        "ATELIER_DECISION_THRESHOLD",
        "80%",
        "ATELIER_DECISION_THRESHOLD must be a number between 0 and 1, got \x2780%\x27",
    ),
)


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def refusal_code(output):
    try:
        return json.loads(output)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


def refusal_detail(output):
    try:
        return json.loads(output)["error"]["detail"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


base = tempfile.mkdtemp(prefix="atelier-state-t113-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-unreadable-decision-value",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-113",
                "title": "unreadable decision value",
                "objective": "refuse a numeric decision value that init cannot read",
                "testIntent": "an empty numeric value and an unparsable threshold",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 configuration",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    for position, (name, value, expected) in enumerate(OPERANDS):
        for cleared in CLEARED:
            os.environ.pop(cleared, None)
        os.environ[name] = value
        run_dir = os.path.join(base, "run-" + str(position) + "-" + name)
        os.makedirs(run_dir)
        status, output, error = machine_run(
            run_dir,
            "init",
            "--repo",
            repo,
            "--request",
            request_path,
            "--plan",
            plan_path,
            "--request-id",
            "R-1",
            "--expected-revision",
            "0",
        )
        label = "T113: with " + name + " = " + repr(value)
        check(
            status == 2,
            label + " init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
        )
        check(
            refusal_code(output) == "DECISION_INVALID",
            label + " init refused with " + repr(refusal_code(output)),
        )
        check(
            refusal_detail(output) == expected,
            label + " the refusal detail is " + repr(refusal_detail(output)),
        )
        for written in ("config.json", "run.json"):
            check(
                not os.path.exists(os.path.join(run_dir, written)),
                label + " init wrote " + written,
            )
    print("each numeric value init cannot read refused init with DECISION_INVALID")

    for cleared in CLEARED:
        os.environ.pop(cleared, None)
    os.environ["ATELIER_DECISION_THRESHOLD"] = "0.80"
    run_dir = os.path.join(base, "run-accepted")
    os.makedirs(run_dir)
    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T113: with ATELIER_DECISION_THRESHOLD = "
        + repr("0.80")
        + " init exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error),
    )
    config_path = os.path.join(run_dir, "config.json")
    check(
        os.path.isfile(config_path),
        "T113: with ATELIER_DECISION_THRESHOLD = "
        + repr("0.80")
        + " init wrote no config.json and printed "
        + repr(output)
        + " and "
        + repr(error),
    )
    with open(config_path, "rb") as handle:
        sealed = json.loads(handle.read().decode("utf-8"))
    check(
        sealed["config"]["threshold"] == 0.8,
        "T113: the frozen threshold is " + repr(sealed["config"]["threshold"]),
    )
    check(
        os.path.isfile(os.path.join(run_dir, "run.json")),
        "T113: with ATELIER_DECISION_THRESHOLD = " + repr("0.80") + " init wrote no run.json",
    )
    print(
        "each numeric value init cannot read refused init with DECISION_INVALID, "
        "and a named threshold was still frozen"
    )
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S5 configuration: a numeric decision value that spells no finite number is refused
# like one that does not parse, so a guard that refuses only unparsable text cannot stay green.
expect "atelier state T114: a non-finite decision value refuses init with DECISION_INVALID" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
CLEARED = (
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
NON_FINITE = ("nan", "inf")
OPERANDS = tuple(
    (name, value)
    for name in (
        "ATELIER_DECISION_THRESHOLD",
        "ATELIER_DECISION_TIMEOUT_SECONDS",
        "ATELIER_DECISION_STATE_BYTES",
        "ATELIER_DECISION_STATE_BYTES_SECOND",
    )
    for value in NON_FINITE
)


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def refusal_code(output):
    try:
        return json.loads(output)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "no error document in " + repr(output)


base = tempfile.mkdtemp(prefix="atelier-state-t114-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-non-finite-decision-value",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-114",
                "title": "non-finite decision value",
                "objective": "refuse a numeric decision value that names no finite number",
                "testIntent": "each of the four numeric names fed a non-finite value",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 configuration",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    for position, (name, value) in enumerate(OPERANDS):
        for cleared in CLEARED:
            os.environ.pop(cleared, None)
        os.environ[name] = value
        run_dir = os.path.join(base, "run-" + str(position) + "-" + name)
        os.makedirs(run_dir)
        status, output, error = machine_run(
            run_dir,
            "init",
            "--repo",
            repo,
            "--request",
            request_path,
            "--plan",
            plan_path,
            "--request-id",
            "R-1",
            "--expected-revision",
            "0",
        )
        label = "T114: with " + name + " = " + repr(value)
        check(
            status == 2,
            label + " init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
        )
        check(
            refusal_code(output) == "DECISION_INVALID",
            label + " init refused with " + repr(refusal_code(output)),
        )
        for written in ("config.json", "run.json"):
            check(
                not os.path.exists(os.path.join(run_dir, written)),
                label + " init wrote " + written,
            )
    print("each non-finite numeric decision value refused init with DECISION_INVALID")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S5 configuration: the refusal of a decision value the seat cannot read names exactly the
# variable that carried it and no other, so a detail built from a prefix the four names share cannot
# satisfy the case.
expect "atelier state T115: the refusal of an unreadable decision value names exactly that name" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
CLEARED = (
    "ATELIER_DECISION_BASE_URL",
    "ATELIER_DECISION_API_KEY",
    "ATELIER_DECISION_MODEL",
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
)
NAMES = (
    "ATELIER_DECISION_THRESHOLD",
    "ATELIER_DECISION_TIMEOUT_SECONDS",
    "ATELIER_DECISION_STATE_BYTES",
    "ATELIER_DECISION_STATE_BYTES_SECOND",
)
OPERANDS = tuple((name, value) for name in NAMES for value in ("abc", ""))


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


def refusal(output):
    try:
        document = json.loads(output)
        return document["error"]["code"], document["error"]["detail"]
    except (ValueError, KeyError, TypeError):
        return "no error document", "no error document in " + repr(output)


def carried(detail):
    """Return every decision name the detail carries as a whole token.

    An underscore is a word character, so a name that appears only inside a
    longer name, as STATE_BYTES does inside STATE_BYTES_SECOND, is not carried.
    """
    return tuple(
        name
        for name in NAMES
        if re.search("(?<![A-Z_])" + name + "(?![A-Z_])", detail) is not None
    )


base = tempfile.mkdtemp(prefix="atelier-state-t115-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    manifest = {
        "schemaVersion": 1,
        "runId": "run-unreadable-decision-value",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-115",
                "title": "unreadable decision value",
                "objective": "name the variable that carried the value the seat could not read",
                "testIntent": "each of the four numeric names fed an unreadable value",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 30000},
            },
            "dispatch": "mode: tdd",
            "seam": "S5 configuration",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    for position, (name, value) in enumerate(OPERANDS):
        for cleared in CLEARED:
            os.environ.pop(cleared, None)
        os.environ[name] = value
        run_dir = os.path.join(base, "run-" + str(position) + "-" + name)
        os.makedirs(run_dir)
        status, output, error = machine_run(
            run_dir,
            "init",
            "--repo",
            repo,
            "--request",
            request_path,
            "--plan",
            plan_path,
            "--request-id",
            "R-1",
            "--expected-revision",
            "0",
        )
        label = "T115: with " + name + " = " + repr(value)
        check(
            status == 2,
            label + " init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
        )
        code, detail = refusal(output)
        check(code == "DECISION_INVALID", label + " init refused with " + repr(code))
        opening = detail.split()[0] if detail.split() else ""
        check(
            opening == name,
            label + " the detail opens with " + repr(opening) + " in " + repr(detail),
        )
        check(
            carried(detail) == (name,),
            label + " the detail names " + repr(carried(detail)) + " in " + repr(detail),
        )
    print("each refusal named exactly the decision variable that carried the unreadable text")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# The ledger records what the approved check printed, not only that it finished:
# the ticket-check entry of the guard receipt carries the exit code and a bounded
# tail of the output, so a reader of the run document sees the last lines the
# command printed, and a runaway log cannot grow the document without limit.
expect "atelier state T116: a passing check records its exit code and the tail of its output" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
EARLY_LINE = "atelier early line"
TAIL_LINE = "atelier check tail T116"
PRINTED = (EARLY_LINE, "second line", "third line", "fourth line", TAIL_LINE)
CHECK = ["python3", "-c", "; ".join("print(" + repr(line) + ")" for line in PRINTED)]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="atelier-state-t116-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    approved_check = {"argv": CHECK, "cwd": ".", "timeoutMs": 30000}
    manifest = {
        "schemaVersion": 1,
        "runId": "run-passing-check-tail",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": approved_check,
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-116",
                "title": "passing check tail",
                "objective": "record the exit code and the tail of a check that passed",
                "testIntent": "a passing check whose output ends with a known line",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": approved_check,
            },
            "dispatch": "mode: tdd",
            "seam": "S5 baseline",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T116: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    status, output, error = machine_run(
        run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "1"
    )
    check(
        status == 0,
        "T116: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    check(document["state"] == "baselined", "T116: the baseline left " + repr(document["state"]))
    guard = document["receipts"][-1]["guard"]
    entries = guard["checks"]
    check(
        len(entries) == 1 and entries[0]["name"] == "ticket-check",
        "T116: the guard records " + repr(entries),
    )
    detail = entries[0]["detail"]
    check(
        "finished with exit 0" in detail,
        "T116: the detail records " + repr(detail),
    )
    tail = detail.splitlines()[-3:]
    check(
        tail == ["third line", "fourth line", TAIL_LINE],
        "T116: the detail ends with the lines " + repr(tail) + " in " + repr(detail),
    )
    print("a passing check left its exit code and the last lines it printed in the guard receipt")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T117: a failing check records its exit code and the failing output" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
EARLY_LINE = "atelier early line"
TAIL_LINE = "atelier check tail T117"
PRINTED = (EARLY_LINE, "second line", "third line", "fourth line", "fifth line")
CHECK = [
    "python3",
    "-c",
    "; ".join("print(" + repr(line) + ")" for line in PRINTED)
    + "; import sys; print(" + repr(TAIL_LINE)
    + ", file=sys.stderr); sys.exit(3)",
]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="atelier-state-t117-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    approved_check = {"argv": CHECK, "cwd": ".", "timeoutMs": 30000}
    manifest = {
        "schemaVersion": 1,
        "runId": "run-failing-check-tail",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": approved_check,
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-117",
                "title": "failing check tail",
                "objective": "record the exit code and the failing output of a check",
                "testIntent": "a failing check whose last printed line is known",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": approved_check,
            },
            "dispatch": "mode: tdd",
            "seam": "S5 baseline",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T117: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    status, output, error = machine_run(
        run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "1"
    )
    check(
        status == 1,
        "T117: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    receipt = document["receipts"][-1]
    check(
        receipt["code"] == "BASELINE_FAILED",
        "T117: the baseline refused with " + repr(receipt["code"]),
    )
    entries = receipt["guard"]["checks"]
    check(
        len(entries) == 1 and entries[0]["name"] == "ticket-check",
        "T117: the guard records " + repr(entries),
    )
    detail = entries[0]["detail"]
    check("exited 3" in detail, "T117: the detail records " + repr(detail))
    tail = detail.splitlines()[1:]
    check(
        tail == ["stdout:", "third line", "fourth line", "fifth line", "stderr:", TAIL_LINE],
        "T117: the detail holds the labelled tails " + repr(tail) + " in " + repr(detail),
    )
    print("a failing check left its exit code and the last lines it printed in the guard receipt")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# The recorded tail is per stream and labelled, so the last line of either stream
# survives whichever stream printed last: the four cases below drive the two bounds
# of that bound, the blank-line filter and the empty tail.
expect "atelier state T118: the recorded tail keeps the last three lines of each stream and the last 400 characters of a long line" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
EARLY = ("one", "two", "three", "four", "five", "six")
PROGRESS = ("alpha", "beta", "gamma", "delta", "epsilon", "zeta")
LONG = "atelier long line " + "x" * 900 + " end of the long line"
CHECK = [
    "python3",
    "-c",
    "; ".join(
        ["import sys"]
        + ["print(" + repr(line) + ")" for line in EARLY]
        + ["print(" + repr(line) + ", file=sys.stderr)" for line in PROGRESS]
        + ["print(" + repr(LONG) + ", file=sys.stderr)"]
    ),
]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="atelier-state-t118-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    approved_check = {"argv": CHECK, "cwd": ".", "timeoutMs": 30000}
    manifest = {
        "schemaVersion": 1,
        "runId": "run-check-tail-bounds",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": approved_check,
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-118",
                "title": "bounded per-stream tail",
                "objective": "record the last lines of each stream and the last characters of a long line",
                "testIntent": "a passing check that prints six lines on each stream and one long line",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": approved_check,
            },
            "dispatch": "mode: tdd",
            "seam": "S5 baseline",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T118: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    status, output, error = machine_run(
        run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "1"
    )
    check(
        status == 0,
        "T118: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    check(
        document["state"] == "baselined",
        "T118: the baseline left " + repr(document["state"]),
    )
    entries = document["receipts"][-1]["guard"]["checks"]
    check(
        len(entries) == 1 and entries[0]["name"] == "ticket-check",
        "T118: the guard records " + repr(entries),
    )
    detail = entries[0]["detail"]
    lines = detail.splitlines()
    check(
        lines[0] == " ".join(CHECK) + " finished with exit 0",
        "T118: the detail starts with " + repr(lines[0]),
    )
    check(
        lines[1:] == ["stdout:", "four", "five", "six", "stderr:", LONG[-400:]],
        "T118: the detail records the tails " + repr(lines[1:]) + " in " + repr(detail),
    )
    print("the recorded tail keeps the last three lines of each stream and the last 400 characters of a long line")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T119: a verdict printed on stdout after the progress lines on stderr survives in the guard detail" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
PROGRESS = ("progress one", "progress two", "progress three", "progress four")
VERDICT = "FAILED test_parse"
CHECK = [
    "python3",
    "-c",
    "; ".join(
        ["import sys"]
        + ["print(" + repr(line) + ", file=sys.stderr)" for line in PROGRESS]
        + ["print(" + repr(VERDICT) + ")", "raise SystemExit(3)"]
    ),
]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="atelier-state-t119-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    approved_check = {"argv": CHECK, "cwd": ".", "timeoutMs": 30000}
    manifest = {
        "schemaVersion": 1,
        "runId": "run-stdout-verdict-tail",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": approved_check,
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-119",
                "title": "stdout verdict tail",
                "objective": "keep the verdict a failing check prints on stdout",
                "testIntent": "a failing check that writes progress to stderr and its verdict to stdout",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": approved_check,
            },
            "dispatch": "mode: tdd",
            "seam": "S5 baseline",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T119: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    status, output, error = machine_run(
        run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "1"
    )
    check(
        status == 1,
        "T119: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    receipt = document["receipts"][-1]
    check(
        receipt["code"] == "BASELINE_FAILED",
        "T119: the baseline refused with " + repr(receipt["code"]),
    )
    entries = receipt["guard"]["checks"]
    check(
        len(entries) == 1 and entries[0]["name"] == "ticket-check",
        "T119: the guard records " + repr(entries),
    )
    detail = entries[0]["detail"]
    lines = detail.splitlines()
    check(
        VERDICT in lines,
        "T119: the detail records " + repr(lines) + " in " + repr(detail),
    )
    check(
        lines[1:]
        == [
            "stdout:",
            VERDICT,
            "stderr:",
            "progress two",
            "progress three",
            "progress four",
        ],
        "T119: the detail records the tails " + repr(lines[1:]) + " in " + repr(detail),
    )
    print("the verdict a check printed on stdout after its progress lines survives in the guard detail")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T120: a blank line a check prints leaves no empty line in the guard detail" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
PRINTED = ("alpha", "", "beta")
CHECK = ["python3", "-c", "; ".join("print(" + repr(line) + ")" for line in PRINTED)]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="atelier-state-t120-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    approved_check = {"argv": CHECK, "cwd": ".", "timeoutMs": 30000}
    manifest = {
        "schemaVersion": 1,
        "runId": "run-blank-line-tail",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": approved_check,
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-120",
                "title": "blank line tail",
                "objective": "keep the guard detail free of the blank lines a check prints",
                "testIntent": "a passing check that prints a blank line between two lines",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": approved_check,
            },
            "dispatch": "mode: tdd",
            "seam": "S5 baseline",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T120: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    status, output, error = machine_run(
        run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "1"
    )
    check(
        status == 0,
        "T120: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    check(
        document["state"] == "baselined",
        "T120: the baseline left " + repr(document["state"]),
    )
    entries = document["receipts"][-1]["guard"]["checks"]
    check(
        len(entries) == 1 and entries[0]["name"] == "ticket-check",
        "T120: the guard records " + repr(entries),
    )
    detail = entries[0]["detail"]
    lines = detail.splitlines()
    check(
        lines[1:] == ["stdout:", "alpha", "beta"],
        "T120: the detail records " + repr(lines[1:]) + " in " + repr(detail),
    )
    print("the blank line a check printed left no empty line in the guard detail")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier state T121: a check that prints nothing leaves the bare finished detail with no trailing newline" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c '
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = sys.argv[1]
fixtures = sys.argv[2]
machine = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts", "atelier_machine.py")
CHECK = ["python3", "-c", "raise SystemExit(0)"]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def git(directory, *args):
    completed = subprocess.run(
        ("git",) + args, cwd=directory, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def machine_run(run_dir, *args):
    completed = subprocess.run(
        (sys.executable, machine, run_dir) + tuple(args), capture_output=True, text=True
    )
    return completed.returncode, completed.stdout, completed.stderr


base = tempfile.mkdtemp(prefix="atelier-state-t121-")
try:
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "checkout", "-q", "-b", "run-branch")
    with open(os.path.join(repo, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("the base of the run\n")
    git(repo, "add", "notes.txt")
    git(repo, "-c", "user.name=atelier", "-c", "user.email=atelier", "commit", "-q", "-m", "base")
    head = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(fixtures, "plan.txt"), "rb") as handle:
        plan_bytes = handle.read()
    plan_path = os.path.join(base, "plan.txt")
    with open(plan_path, "wb") as handle:
        handle.write(plan_bytes)
    approved_check = {"argv": CHECK, "cwd": ".", "timeoutMs": 30000}
    manifest = {
        "schemaVersion": 1,
        "runId": "run-silent-check-tail",
        "approvedPlan": {
            "sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "approval": "approved",
            "approvedAt": "2026-01-01T00:00:00Z",
            "areaScope": ["skills/coding/pablo-atelier"],
            "check": approved_check,
        },
        "step": {
            "number": 1,
            "ticket": {
                "id": "T-121",
                "title": "silent check tail",
                "objective": "keep the bare finished detail of a check that prints nothing",
                "testIntent": "a passing check that prints no line on either stream",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts"],
                "contextPaths": [],
                "check": approved_check,
            },
            "dispatch": "mode: tdd",
            "seam": "S5 baseline",
        },
        "workspace": {"repo": "repo", "branch": "run-branch", "baseCommit": head},
        "planQuestions": ["Q-1"],
        "operations": [],
    }
    request_path = os.path.join(base, "request.json")
    with open(request_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir)

    status, output, error = machine_run(
        run_dir,
        "init",
        "--repo",
        repo,
        "--request",
        request_path,
        "--plan",
        plan_path,
        "--request-id",
        "R-1",
        "--expected-revision",
        "0",
    )
    check(
        status == 0,
        "T121: init exited " + str(status) + " printing " + repr(output) + " and " + repr(error),
    )
    status, output, error = machine_run(
        run_dir, "baseline", "--request-id", "R-2", "--expected-revision", "1"
    )
    check(
        status == 0,
        "T121: the baseline exited "
        + str(status)
        + " printing "
        + repr(output)
        + " and "
        + repr(error),
    )
    with open(os.path.join(run_dir, "run.json"), "rb") as handle:
        document = json.loads(handle.read().decode("utf-8"))
    check(
        document["state"] == "baselined",
        "T121: the baseline left " + repr(document["state"]),
    )
    entries = document["receipts"][-1]["guard"]["checks"]
    check(
        len(entries) == 1 and entries[0]["name"] == "ticket-check",
        "T121: the guard records " + repr(entries),
    )
    detail = entries[0]["detail"]
    check(
        detail == " ".join(CHECK) + " finished with exit 0",
        "T121: the detail records " + repr(detail),
    )
    print("a check that printed nothing left the bare finished detail and no trailing newline")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# pablo-atelier S12 pr-body: the verified ledger becomes the body of its pull request,
# projected behind a white list, bounded per section and sanitized before cutting.
atelier_pr_body_python='
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

fixtures = sys.argv[1]
root = sys.argv[2]
scripts = os.path.join(root, "skills", "coding", "pablo-atelier", "scripts")
sys.path.insert(0, scripts)
import atelier_decision as decision
import atelier_pr_body as pr_body

machine = os.path.join(scripts, "atelier_machine.py")
FIXTURE = os.path.join(fixtures, "pr-body")


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def ledger():
    with open(os.path.join(FIXTURE, "ledger.json"), encoding="utf-8") as handle:
        return json.load(handle)


def copy_document(document):
    return json.loads(json.dumps(document))


def open_run(document, base=None, items=None):
    """A run directory holding the ledger, its frozen configuration and the items.json it links."""
    run = base or tempfile.mkdtemp(prefix="atelier-pr-body-")
    shutil.copyfile(os.path.join(FIXTURE, "config.json"), os.path.join(run, "config.json"))
    work = os.path.join(run, "review", "round-2")
    os.makedirs(work, exist_ok=True)
    source = items if items is not None else read_bytes(os.path.join(FIXTURE, "items.json"))
    with open(os.path.join(work, "items.json"), "wb") as handle:
        handle.write(source)
    document = copy_document(document)
    document["review"]["workDir"] = work
    with open(os.path.join(run, "run.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return run


def bundle(run):
    with open(os.path.join(run, "run.json"), encoding="utf-8") as handle:
        document = json.load(handle)
    linked = document["review"]["itemsSha256"]
    work = document["review"]["workDir"]
    return pr_body.EvidenceBundle(document, {linked: read_bytes(os.path.join(work, "items.json"))})


def code_of(output):
    try:
        data = json.loads(output)
    except ValueError:
        return None
    return data.get("error", {}).get("code") if isinstance(data, dict) else None


def section_of(text, title):
    start = text.index("## " + title)
    end = text.find("\n\n## ", start)
    return text[start:] if end < 0 else text[start:end]


def call(run, *args, environ=None):
    env = dict(os.environ)
    for name in ("ATELIER_DECISION_BASE_URL", "ATELIER_DECISION_API_KEY", "ATELIER_DECISION_MODEL"):
        env.pop(name, None)
    env.update(environ or {})
    done = subprocess.run(
        (sys.executable, machine, run) + tuple(args), capture_output=True, text=True, env=env
    )
    return done.returncode, done.stdout, done.stderr


def sealed_body_file(name):
    document = ledger()
    operations = [copy_document(entry) for entry in document["request"]["operations"]]
    for entry in operations:
        if entry["kind"] == "open-pr":
            entry["bodyFile"] = name
    document["request"]["operations"] = operations
    document["requestSha256"] = hashlib.sha256(
        decision.canonical_json(document["request"]).encode("utf-8")
    ).hexdigest()
    return document


def store_of(run):
    entries = {}
    for directory, _, names in os.walk(run):
        for name in names:
            path = os.path.join(directory, name)
            entries[os.path.relpath(path, run)] = hashlib.sha256(read_bytes(path)).hexdigest()
    return entries
'

expect "atelier pr body T61: the body enumerates every piece of evidence without omitting a guard" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
base = tempfile.mkdtemp(prefix="atelier-pr-body-t61-")
run = open_run(ledger(), base)
status, output, error = call(run, "pr-body")
check(status == 0, "T61: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
written = read_bytes(os.path.join(run, "pr-body.md"))
golden = read_bytes(os.path.join(FIXTURE, "body.md"))
check(written == golden, "T61: the body is not the golden: " + repr(written[:600]))
text = written.decode("utf-8")
for needle in (
    "# atelier run PR-1",
    "## baseline",
    "baseline guard: passed (baseline)",
    "## guards",
    "receipt 5: guard attempt passed",
    "receipt 10: review-record review-gate failed",
    "receipt 14: guard attempt passed",
    "receipt 19: review-record review-gate passed",
    "## objective check",
    "argv: tests/run\\_tests.sh",
    "timeoutMs: 420000",
    "stdout:",
    "stderr:",
    "## review rounds",
    "counts: BLOCK=0, HIGH=0, MEDIUM=0, LOW=1, NIT=2, GAP=0, QUESTION=1, FYI=0",
    "items.json sha256: ",
    "## repairs",
    "repair 1 opened: revision 11",
    "repair 2: none (0)",
    "## decisions",
    "requestSha256:",
    "responseSha256:",
    "## final verification",
    "verification guard: passed (verification)",
    "## verdict",
    "verdict: verified",
    "## binding",
    "evidenceSha256: ",
):
    check(needle in text, "T61: the body omits " + repr(needle))
for hidden in (
    "O-1",
    "request-O-1",
    "/run/atelier/PR-1",
    "the approved plan of the pr body",
    "input_tokens",
    "energy_joules",
    "confidence",
    "joint",
    "atelier/workflow/review",
):
    check(hidden not in text, "T61: the body carries " + repr(hidden))
' "$atelier_fix" "$ROOT"

expect "atelier pr body T62: the same ledger produces the same body with no network and no environment" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
run = open_run(ledger())
before = read_bytes(os.path.join(run, "run.json"))
one = pr_body.build_pr_body(bundle(run))
two = pr_body.build_pr_body(bundle(run))
check(isinstance(one, pr_body.Pass), "T62: the first build was refused: " + repr(one))
check(isinstance(two, pr_body.Pass), "T62: the second build was refused: " + repr(two))
check(one.value.text == two.value.text, "T62: the two builds differ")
check(one.value.sha256 == two.value.sha256, "T62: the body hash moved between builds")
check(one.value.evidenceSha256 == two.value.evidenceSha256, "T62: the evidence hash moved between builds")
verified = pr_body.verify_pr_body(bundle(run), one.value.text.encode("utf-8"))
check(isinstance(verified, pr_body.Pass), "T62: the projection was refused by its own check: " + repr(verified))
check(verified.value.sha256 == one.value.sha256, "T62: the verified hash is " + repr(verified))
check(verified.value.evidenceSha256 == one.value.evidenceSha256, "T62: the verified evidence hash is " + repr(verified))
other = pr_body.verify_pr_body(bundle(run), one.value.text.encode("utf-8") + b"model wrote this\n")
check(isinstance(other, pr_body.Failure), "T62: bytes that are not the projection were accepted")
check(other.code == "WORKSPACE_MISMATCH", "T62: bytes that are not the projection report " + repr(other))
source = read_bytes(os.path.join(scripts, "atelier_pr_body.py")).decode("utf-8")
imports = [
    line.split()[1].split(".")[0]
    for line in source.split("\n")
    if line.startswith("import ") or line.startswith("from ")
]
check(
    all(
        name in ("__future__", "re", "dataclasses", "typing", "types", "atelier_kernel")
        for name in imports
    ),
    "T62: the module imports " + repr(sorted(set(imports))),
)
PROBE = """
import builtins
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

scripts, fixture = sys.argv[1], sys.argv[2]
sys.path.insert(0, scripts)
import atelier_pr_body as pr_body

with open(os.path.join(fixture, "ledger.json"), encoding="utf-8") as handle:
    document = json.load(handle)
with open(os.path.join(fixture, "items.json"), "rb") as handle:
    items = handle.read()
with open(os.path.join(fixture, "body.md"), "rb") as handle:
    golden = handle.read()
bundle = pr_body.EvidenceBundle(document, {document["review"]["itemsSha256"]: items})


def raiser(*args, **kwargs):
    raise AssertionError("the projection touched a forbidden boundary")


class Poison(dict):
    def __getitem__(self, key):
        raise AssertionError("the projection read the environment")

    def get(self, key, default=None):
        raise AssertionError("the projection read the environment")

    def __contains__(self, key):
        raise AssertionError("the projection read the environment")


builtins.open = raiser
os.open = raiser
socket.socket = raiser
subprocess.Popen = raiser
urllib.request.urlopen = raiser
time.time = raiser
time.monotonic = raiser
os.environ = Poison()
built = pr_body.build_pr_body(bundle)
if not isinstance(built, pr_body.Pass):
    raise SystemExit("the projection was refused: " + repr(built))
verified = pr_body.verify_pr_body(bundle, built.value.text.encode("utf-8"))
if not isinstance(verified, pr_body.Pass):
    raise SystemExit("the projection was refused by its own check: " + repr(verified))
if built.value.text.encode("utf-8") != golden:
    raise SystemExit("the poisoned projection is not the golden body")
print("the projection touched no file, socket, process, http, clock or environment")
"""
probe = subprocess.run(
    (sys.executable, "-c", PROBE, scripts, FIXTURE), capture_output=True, text=True
)
check(
    probe.returncode == 0,
    "T62: the pure projection is " + repr(probe.stdout + probe.stderr),
)
check(
    "the projection touched no file" in probe.stdout,
    "T62: the purity probe printed " + repr(probe.stdout + probe.stderr),
)
status, output, error = call(run, "pr-body")
check(status == 0, "T62: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
first = read_bytes(os.path.join(run, "pr-body.md"))
status, output, error = call(run, "pr-body")
check(status == 0, "T62: the replay exited " + str(status) + ": " + repr(output) + " " + repr(error))
second = read_bytes(os.path.join(run, "pr-body.md"))
check(first == second, "T62: a second run wrote other bytes")
check(read_bytes(os.path.join(run, "run.json")) == before, "T62: pr-body mutated run.json")
payload = json.loads(output)
check(
    sorted(payload) == ["bodyBytes", "bodyFile", "bodySha256", "evidenceSha256"],
    "T62: the payload names " + repr(sorted(payload)),
)
check(payload["bodySha256"] == hashlib.sha256(first).hexdigest(), "T62: bodySha256 is " + repr(payload))
check(payload["bodyBytes"] == len(first), "T62: bodyBytes is " + repr(payload))
check(payload["evidenceSha256"] == one.value.evidenceSha256, "T62: evidenceSha256 is " + repr(payload))
os.remove(os.path.join(run, "pr-body.md"))
poisoned = call(
    run,
    "pr-body",
    environ={"ATELIER_DECISION_THRESHOLD": "not-a-number", "ATELIER_DECISION_MODEL": "atelier-synthetic-poison"},
)
check(poisoned[0] == 0, "T62: the poisoned environment exited " + str(poisoned[0]) + ": " + repr(poisoned[1]))
check(
    read_bytes(os.path.join(run, "pr-body.md")) == first,
    "T62: the decision environment moved the body",
)
' "$atelier_fix" "$ROOT"

expect "atelier pr body T63: incomplete or stale evidence never yields a reassuring body" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
stale = ledger()
stale["review"]["head"] = "4" * 40
run = open_run(stale)
status, output, error = call(run, "pr-body")
check(status == 2, "T63: a stale review exited " + str(status) + ": " + repr(output))
check(code_of(output) == "STORE_INCONSISTENT", "T63: a stale review reports " + repr(output))
check(not os.path.exists(os.path.join(run, "pr-body.md")), "T63: a stale review wrote a bodyFile")
open_state = ledger()
open_state["state"] = "completed"
run = open_run(open_state)
status, output, error = call(run, "pr-body")
check(status == 2, "T63: another state exited " + str(status) + ": " + repr(output))
check(code_of(output) == "INVALID_TRANSITION", "T63: another state reports " + repr(output))
check(
    "the body is projected from verified" in output,
    "T63: another state says " + repr(output),
)
check(not os.path.exists(os.path.join(run, "pr-body.md")), "T63: another state wrote a bodyFile")
run = open_run(ledger(), items=b"{\"schema\": \"pablo-code-review/items/v1\", \"confirmations\": []}")
status, output, error = call(run, "pr-body")
check(status == 2, "T63: a wrong artifact exited " + str(status) + ": " + repr(output))
check(code_of(output) == "STORE_INCONSISTENT", "T63: a wrong artifact reports " + repr(output))
check(not os.path.exists(os.path.join(run, "pr-body.md")), "T63: a wrong artifact wrote a bodyFile")
unpushed = ledger()
unpushed["receipts"][22]["operation"]["status"] = "open"
run = open_run(unpushed)
status, output, error = call(run, "pr-body")
check(status == 2, "T63: an unpushed run exited " + str(status) + ": " + repr(output))
check(code_of(output) == "INVALID_TRANSITION", "T63: an unpushed run reports " + repr(output))
run = open_run(ledger())
status, output, error = call(run, "pr-body")
check(status == 0, "T63: the sound ledger exited " + str(status) + ": " + repr(output))
with open(os.path.join(run, "pr-body.md"), "a", encoding="utf-8") as handle:
    handle.write("the body of a model wrote this\n")
status, output, error = call(run, "pr-body")
check(status == 0, "T63: a stale body exited " + str(status) + ": " + repr(output))
check(
    read_bytes(os.path.join(run, "pr-body.md"))
    == pr_body.build_pr_body(bundle(run)).value.text.encode("utf-8"),
    "T63: a stale body was not replaced by the projection",
)
check(
    pr_body.verify_pr_body(bundle(run), b"other bytes").code == "WORKSPACE_MISMATCH",
    "T63: verify_pr_body accepts bytes that are not the projection",
)


def rewrite(run, mutate):
    path = os.path.join(run, "run.json")
    with open(path, encoding="utf-8") as handle:
        held = json.load(handle)
    mutate(held)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(held, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sealed(operations):
    document = ledger()
    document["request"]["operations"] = operations
    document["requestSha256"] = hashlib.sha256(
        decision.canonical_json(document["request"]).encode("utf-8")
    ).hexdigest()
    return document


def closed(run, label, expected):
    status, output, error = call(run, "pr-body")
    check(status == 2, label + " exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == expected, label + " reports " + repr(output))
    check(
        not os.path.exists(os.path.join(run, "pr-body.md")),
        label + " wrote a bodyFile",
    )
    return output


run = open_run(ledger())
os.remove(os.path.join(run, "review", "round-2", "items.json"))
closed(run, "T63: a run whose linked items.json is absent", "STORE_INCONSISTENT")


def cleared(held):
    held["review"]["workDir"] = ""


def unlinked(held):
    held["review"]["itemsSha256"] = "not-a-sha256"


run = open_run(ledger())
rewrite(run, cleared)
closed(run, "T63: a run whose workDir is empty", "STORE_INCONSISTENT")
run = open_run(ledger())
rewrite(run, unlinked)
closed(run, "T63: a review that links no sha256", "STORE_INCONSISTENT")

without = [entry for entry in ledger()["request"]["operations"] if entry["kind"] != "open-pr"]
output = closed(
    open_run(sealed(without)), "T63: a request with no open-pr operation", "INVALID_TRANSITION"
)
check("0 open-pr operation(s)" in output, "T63: the empty operation count reports " + repr(output))

twice = list(ledger()["request"]["operations"])
twice.append(copy_document([entry for entry in twice if entry["kind"] == "open-pr"][0]))
output = closed(
    open_run(sealed(twice)), "T63: a request with two open-pr operations", "INVALID_TRANSITION"
)
check("2 open-pr operation(s)" in output, "T63: the doubled operation count reports " + repr(output))

absent = os.path.join(tempfile.mkdtemp(prefix="atelier-pr-body-t63-"), "absent")
status, output, error = call(absent, "pr-body")
check(status == 2, "T63: a missing run directory exited " + str(status) + ": " + repr(output))
check(code_of(output) is None, "T63: a missing run directory reports " + repr(output))
check("the run directory does not exist" in output, "T63: a missing run directory says " + repr(output))
empty_run = tempfile.mkdtemp(prefix="atelier-pr-body-t63-")
status, output, error = call(empty_run, "pr-body")
check(status == 2, "T63: an empty run directory exited " + str(status) + ": " + repr(output))
check(code_of(output) is None, "T63: an empty run directory reports " + repr(output))
check("no run document" in output, "T63: an empty run directory says " + repr(output))
check(
    not os.path.exists(os.path.join(empty_run, "pr-body.md")),
    "T63: an empty run directory wrote a bodyFile",
)
' "$atelier_fix" "$ROOT"

expect "atelier pr body T64: the real model shows in the external body and never in a versioned golden" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
MARKER = "atelier-synthetic-endpoint-model-marker"
host = ".".join(["127", "0", "0", "1"])


class Seat(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        answer = json.dumps(
            {
                "answers": {
                    "C-2": {
                        "probabilities": {"allow": 0.9, "deny": 0.05, "uncertain": 0.05},
                        "choice": "allow",
                        "confidence": 0.9,
                        "joint": None,
                    }
                }
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


server = http.server.HTTPServer((host, 0), Seat)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    config = decision.DecisionConfig(
        source="endpoint",
        threshold=0.7,
        timeout_seconds=10.0,
        base_url="http://" + host + ":" + str(server.server_address[1]),
        api_key="synthetic-seat-key",
        model=MARKER,
    )
    question = decision.DecisionQuestion(
        "answer the frozen operation",
        {"allow": "the guard passed", "deny": "the guard failed", "uncertain": "the evidence is short"},
    )
    built = decision.build_request(
        config.source, config.model, json.dumps({"state": "verified"}), {"C-2": question}, 1
    )
    check(isinstance(built, decision.Pass), "T64: the request was refused: " + repr(built))
    decided = decision.decide(
        built.value, config.threshold, decision.EndpointTransport(config.base_url, config.api_key, 10.0)
    )
    check(isinstance(decided, decision.Pass), "T64: the temporary endpoint was refused: " + repr(decided))
finally:
    server.shutdown()
    server.server_close()
document = ledger()
document["receipts"][15]["decision"] = json.loads(json.dumps(decided.value.as_document()))
run = open_run(document)
status, output, error = call(run, "pr-body")
check(status == 0, "T64: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
text = read_bytes(os.path.join(run, "pr-body.md")).decode("utf-8")
check("model: " + MARKER in text, "T64: the endpoint model is not in the body")
check(
    text.count("model: " + MARKER) == 1,
    "T64: the endpoint model appears " + repr(text.count("model: " + MARKER)) + " times",
)
check(
    text.count("model: not recorded (response-file)") == 2,
    "T64: the saved responses report " + repr(text.count("model: not recorded (response-file)")),
)
' "$atelier_fix" "$ROOT"

expect "atelier pr body T65: every cut respects its budget and marks the elision" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
whole = "\u00f1" * 1536
check(
    len(whole.encode("utf-8")) == pr_body.PR_STREAM_MAX_BYTES,
    "T65: the whole stream is " + str(len(whole.encode("utf-8"))),
)
check(pr_body.cut_stream(whole) == whole, "T65: a stream inside the limit was cut")
over = whole + "a"
check(
    len(over.encode("utf-8")) == pr_body.PR_STREAM_MAX_BYTES + 1,
    "T65: the over stream is " + str(len(over.encode("utf-8"))),
)
cut = pr_body.cut_stream(over)
check(
    len(cut.encode("utf-8")) <= pr_body.PR_STREAM_MAX_BYTES,
    "T65: the cut is " + str(len(cut.encode("utf-8"))),
)
check(cut.encode("utf-8").decode("utf-8") == cut, "T65: the cut is not valid UTF-8")
check(pr_body.ELIDED_STREAM in cut, "T65: the cut carries no elision mark")
check(cut.startswith("\u00f1\u00f1\u00f1"), "T65: the cut lost its head")
check(cut.endswith("\u00f1") or cut.endswith("a"), "T65: the cut lost its tail")
plain = "a" * (pr_body.PR_STREAM_MAX_BYTES + 1)
cut_plain = pr_body.cut_stream(plain)
check(
    len(cut_plain.encode("utf-8")) == pr_body.PR_STREAM_MAX_BYTES,
    "T65: the plain cut is " + str(len(cut_plain.encode("utf-8"))),
)
check(cut_plain.startswith("aaaa") and cut_plain.endswith("aaaa"), "T65: the cut lost its head or its tail")
check(cut_plain.index(pr_body.ELIDED_STREAM) > 1000, "T65: the mark is not between the head and the tail")
short_stream = "a" * 16
check(
    pr_body.cut_stream(short_stream, 16) == short_stream,
    "T65: a stream at its exact limit was cut",
)
for limit in (15, 14):
    lone = pr_body.cut_stream(short_stream, limit)
    check(lone == pr_body.ELIDED_STREAM, "T65: the limit " + str(limit) + " returns " + repr(lone))
    check(
        len(lone.encode("utf-8")) == 14,
        "T65: the lone mark is " + str(len(lone.encode("utf-8"))) + " bytes",
    )
document = ledger()
document["receipts"][13]["guard"]["checks"][2]["detail"] = "\u00f1" * 2048
run = open_run(document)
built = pr_body.build_pr_body(bundle(run))
check(isinstance(built, pr_body.Pass), "T65: the over stream was refused: " + repr(built))
text = built.value.text
guards = section_of(text, "guards")
check(pr_body.ELIDED_STREAM in guards, "T65: the stream inside the guards section is not marked")
BUDGETS = {
    "header": 1024,
    "baseline": 1024,
    "guards": 8192,
    "check": 8192,
    "reviews": 6144,
    "repairs": 4096,
    "decisions": 12288,
    "final": 4096,
    "verdict": 1024,
}
check(
    dict(pr_body.SECTION_BUDGETS) == BUDGETS,
    "T65: the documented budgets are " + repr(dict(pr_body.SECTION_BUDGETS)),
)
blocks = [("header", text.split("\n\n## ", 1)[0])] + [
    (name, section_of(text, title))
    for title, name in (
        ("baseline", "baseline"),
        ("guards", "guards"),
        ("objective check", "check"),
        ("review rounds", "reviews"),
        ("repairs", "repairs"),
        ("decisions", "decisions"),
        ("final verification", "final"),
        ("verdict", "verdict"),
    )
]
for name, block in blocks:
    check(
        len(block.encode("utf-8")) <= BUDGETS[name],
        "T65: the " + name + " section is " + str(len(block.encode("utf-8"))),
    )
check(len(text.encode("utf-8")) <= pr_body.PR_BODY_MAX_BYTES, "T65: the body is " + str(len(text.encode("utf-8"))))
check("verdict: verified" in text, "T65: the cut lost the verdict")
huge = ledger()
huge["receipts"] = huge["receipts"] + [copy_document(huge["receipts"][21]) for _ in range(120)]
run = open_run(huge)
try:
    pr_body.SECTION_BUDGETS["verdict"] = 1
    check(False, "T65: the budget table accepts an assignment")
except TypeError as error:
    print("T65: the budget table is immutable: " + str(error))
refused = pr_body.build_pr_body(bundle(run), budgets={name: 10 ** 7 for name in BUDGETS})
check(isinstance(refused, pr_body.Failure), "T65: a body over 48 KiB was rendered")
check(refused.code == "EVIDENCE_TOO_LARGE", "T65: a body over 48 KiB reports " + repr(refused))
rendered = pr_body.build_pr_body(bundle(run))
check(isinstance(rendered, pr_body.Pass), "T65: the bound body was refused: " + repr(rendered))
check(
    len(rendered.value.text.encode("utf-8")) <= pr_body.PR_BODY_MAX_BYTES,
    "T65: the bound body is " + str(len(rendered.value.text.encode("utf-8"))),
)
' "$atelier_fix" "$ROOT"

expect "atelier pr body T66: a long list declares what it elides and keeps the full hash" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
document = ledger()
document["receipts"] = document["receipts"] + [copy_document(document["receipts"][21]) for _ in range(40)]
run = open_run(document)
built = pr_body.build_pr_body(bundle(run))
check(isinstance(built, pr_body.Pass), "T66: the long ledger was refused: " + repr(built))
text = built.value.text
block = section_of(text, "decisions")
check(
    len(block.encode("utf-8")) <= 12288,
    "T66: the decisions section is " + str(len(block.encode("utf-8"))),
)
check(" item(s) elided]…" in block, "T66: the elided list names no count")
check(" 1 item(s) elided]…" not in block, "T66: the elided list names a count of one")
rows = [row for row in block.split("\n\n", 1)[1].split("\n") if row.startswith("decision ")]
check(len(rows) >= 2, "T66: the elided list keeps " + str(len(rows)) + " row(s)")
check(
    rows[0] == "decision 1 (operation-decide, revision 7):",
    "T66: the elided list starts with " + repr(rows[0]),
)
check(
    rows[-1] == "decision 43 (operation-decide, revision 22):",
    "T66: the elided list ends with " + repr(rows[-1]),
)
marker = "\u2026[11 item(s) elided]\u2026"
check(marker in block, "T66: the elision marker is " + repr(marker))
check(
    block.index(rows[0]) < block.index(marker) < block.index(rows[-1]),
    "T66: the elision marker is not between the first and the last decision row",
)
kept = len(rows)
total = 3 + 40
elided = [row for row in block.split("\n") if " item(s) elided]…" in row]
check(elided == ["…[" + str(total - kept) + " item(s) elided]…"], "T66: the elision marker is " + repr(elided))
check("items=" + str(total) in block, "T66: the section does not declare items=" + str(total))
complete = pr_body.build_pr_body(
    bundle(run), budgets={**pr_body.SECTION_BUDGETS, "decisions": 10 ** 7}
)
whole = section_of(complete.value.text, "decisions")
digest = hashlib.sha256(whole.encode("utf-8")).hexdigest()
check("sectionSha256=" + digest in block, "T66: the section hash is not the hash of the complete section")
check(
    built.value.evidenceSha256 == complete.value.evidenceSha256,
    "T66: the elision moved the evidence hash",
)
small = pr_body.build_pr_body(bundle(open_run(ledger())))
check(isinstance(small, pr_body.Pass), "T66: the small fixture was refused: " + repr(small))
check(section_of(small.value.text, "guards").count("receipt ") == 4, "T66: the small fixture loses a guard")

unit = pr_body.Section("demo", "## demo", ("A" * 3000, "B" * 3000, "Z"))
cutted = pr_body.cut_section(unit, 3500)
lines = cutted.split("\n")
check(len(lines) == 7, "T66: the unit cut holds " + str(len(lines)) + " line(s)")
check(lines[0] == "## demo" and lines[1] == "", "T66: the unit cut starts " + repr(lines[:2]))
check(lines[2] == "A" * 3000, "T66: the unit cut lost its first item")
check(lines[3] == "\u2026[1 item(s) elided]\u2026", "T66: the unit marker is " + repr(lines[3]))
check(lines[4] == "Z", "T66: the unit cut lost its final item")
check(lines[5] == "items=3", "T66: the unit cut declares " + repr(lines[5]))
unit_digest = hashlib.sha256(pr_body.render_section(unit).encode("utf-8")).hexdigest()
check(lines[6] == "sectionSha256=" + unit_digest, "T66: the unit hash is " + repr(lines[6]))
check(
    len(cutted.encode("utf-8")) == 3123,
    "T66: the unit cut is " + str(len(cutted.encode("utf-8"))) + " bytes",
)
check(
    "\u2026[2 item(s) elided]\u2026" not in cutted,
    "T66: the unit cut elides an item that fits",
)
print("T66: a section cut keeps its final item when only the head fits beside the elision")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T67: secrets and paths neither escape nor break Markdown, even in the elided part" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
key = "sk-" + "k" * 24
posix = "/" + "home" + "/" + "operator" + "/notes.txt"
windows = "C" + ":" + chr(92) + "Users" + chr(92) + "operator"
backticks = "``` and `` and ` in one line"
detail = (
    "tests/run_tests.sh finished with exit 0\nstdout:\nthe credential at the end: "
    + key
    + "\n"
    + posix
    + "\n"
    + windows
    + "\n"
    + backticks
    + "\nstderr:\nnone"
)
document = ledger()
document["receipts"][13]["guard"]["checks"][2]["detail"] = detail
run = open_run(document)
status, output, error = call(run, "pr-body")
check(status == 0, "T67: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
text = read_bytes(os.path.join(run, "pr-body.md")).decode("utf-8")
for escaped in (key, posix, windows, "operator"):
    check(escaped not in text, "T67: the body carries " + repr(escaped))
check("[redacted:credential]" in text, "T67: the credential is not redacted")
check("[redacted:absolute-path]" in text, "T67: the absolute path is not redacted")
check("````" in text, "T67: no fence grows past the three backticks of the content")
check(pr_body.residue_of(text) is None, "T67: the body still carries a residue: " + repr(pr_body.residue_of(text)))
long_stream = "\u00f1" * 2048 + "\n" + detail
credential_late = ledger()
credential_late["receipts"][13]["guard"]["checks"][2]["detail"] = long_stream
late = pr_body.build_pr_body(bundle(open_run(credential_late)))
check(isinstance(late, pr_body.Pass), "T67: the long stream was refused: " + repr(late))
check(key not in late.value.text, "T67: the credential of the elided stream escaped")
check("[redacted:credential]" in late.value.text, "T67: the credential of the elided stream was cut away")
straddling = ledger()
straddling["receipts"][13]["guard"]["checks"][2]["detail"] = (
    "a" * 1510 + " sk-" + "k" * 1600 + "\n" + "b" * 8
)
built = pr_body.build_pr_body(bundle(open_run(straddling)))
check(isinstance(built, pr_body.Pass), "T67: the straddling credential was refused: " + repr(built))
check(
    section_of(built.value.text, "guards").count("[redacted:credential]") == 1,
    "T67: the guards section reports "
    + repr(section_of(built.value.text, "guards").count("[redacted:credential]"))
    + " redaction(s) of the straddling credential",
)
check(
    section_of(built.value.text, "objective check").count("[redacted:credential]") == 1,
    "T67: the objective check reports "
    + repr(section_of(built.value.text, "objective check").count("[redacted:credential]"))
    + " redaction(s) of the straddling credential",
)
check(
    built.value.text.count("[redacted:credential]") == 2,
    "T67: the straddling credential is projected "
    + repr(built.value.text.count("[redacted:credential]"))
    + " time(s)",
)
check("sk-" + "kkkk" not in built.value.text, "T67: a fragment of the straddling credential survived")
check("k" * 16 not in built.value.text, "T67: the straddling credential survived")
check(
    pr_body.residue_of(built.value.text) is None,
    "T67: the straddling body carries a residue: " + repr(pr_body.residue_of(built.value.text)),
)
print("T67: a credential that straddles the cut boundary is redacted before the cut")
short = "ghp_" + "b" * 6
document = ledger()
document["receipts"][13]["guard"]["checks"][2]["detail"] = detail + "\n" + short
run = open_run(document)
built = pr_body.build_pr_body(bundle(run))
check(isinstance(built, pr_body.Failure), "T67: a residue was published")
check(built.code == "TOOL_REFUSED", "T67: a residue reports " + repr(built.code))
check(
    built.detail
    == "the body still carries a credential or an absolute-path residue after sanitization",
    "T67: the refusal detail is " + repr(built.detail),
)
check(short not in built.detail, "T67: the refusal detail echoes the credential")
status, output, error = call(run, "pr-body")
check(status == 2, "T67: a residue exited " + str(status) + ": " + repr(output))
check(code_of(output) == "TOOL_REFUSED", "T67: a residue reports " + repr(output))
check(short not in output, "T67: the refusal on stdout echoes the credential")
check(not os.path.exists(os.path.join(run, "pr-body.md")), "T67: a residue wrote a bodyFile")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T68: the projection skips rejected receipts and foreign decisions" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
def body_of(run):
    built = pr_body.build_pr_body(bundle(run))
    check(isinstance(built, pr_body.Pass), "T68: the ledger was refused: " + repr(built))
    return built.value.text


document = ledger()
rejected = copy_document(document["receipts"][19])
rejected["revision"] = 20
rejected["outcome"] = "rejected"
rejected["code"] = "OBJECTIVE_RECHECK_FAILED"
rejected["guard"]["status"] = "failed"
document["receipts"][19]["revision"] = 21
document["receipts"] = document["receipts"][:19] + [rejected] + document["receipts"][19:]
text = body_of(open_run(document))
final = section_of(text, "final verification")
check(
    "verification receipt: 21, outcome: advanced" in final,
    "T68: the final verification is " + repr(final),
)
check(
    "verification guard: passed (verification)" in final,
    "T68: the final verification guard is " + repr(final),
)
check("OBJECTIVE_RECHECK_FAILED" not in text, "T68: the body carries a rejected verification code")
check("verification receipt: 20" not in text, "T68: the body names the rejected verification")
print("T68: a rejected verification receipt never becomes the final verification")

document = ledger()
failed_baseline = copy_document(document["receipts"][1])
failed_baseline["revision"] = 2
failed_baseline["outcome"] = "rejected"
failed_baseline["code"] = "BASELINE_FAILED"
failed_baseline["guard"]["status"] = "failed"
document["receipts"][1]["revision"] = 3
document["receipts"] = document["receipts"][:1] + [failed_baseline] + document["receipts"][1:]
text = body_of(open_run(document))
baseline = section_of(text, "baseline")
check(
    "baseline receipt: 3, outcome: advanced" in baseline,
    "T68: the baseline is " + repr(baseline),
)
check("baseline guard: passed (baseline)" in baseline, "T68: the baseline guard is " + repr(baseline))
check("BASELINE_FAILED" not in text, "T68: the body carries a failed baseline code")
print("T68: a rejected baseline receipt never becomes the baseline")

document = ledger()
later = copy_document(document["receipts"][19])
later["requestId"] = "R-30"
later["revision"] = 30
document["receipts"] = document["receipts"] + [later]
text = body_of(open_run(document))
final = section_of(text, "final verification")
check(
    "verification receipt: 30, outcome: advanced" in final,
    "T68: the superseding verification is " + repr(final),
)
check("verification receipt: 20" not in text, "T68: the body names the superseded verification")
print("T68: a superseded verification receipt never becomes the final verification")

approval = "a" * 64
document = ledger()
human = copy_document(document["receipts"][15])
human["requestId"] = "R-26"
human["revision"] = 26
human["requested"] = "decision-human"
human["decision"] = {
    "source": "human",
    "labels": {"C-1": "allow"},
    "approvalSha256": approval,
}
human["operation"] = None
document["receipts"] = document["receipts"] + [human]
text = body_of(open_run(document))
decisions = section_of(text, "decisions")
rows = [row for row in decisions.split("\n") if row.startswith("decision ")]
check(len(rows) == 3, "T68: the decisions section holds " + str(len(rows)) + " rows")
check("decision-human" not in decisions, "T68: a human decision is projected as a seat decision")
check("source: human" not in decisions, "T68: a human record reaches the decisions section")
check(approval not in decisions, "T68: the approval hash reaches the decisions section")
check(
    "label allow, probabilities allow=0 deny=0 uncertain=0" not in decisions,
    "T68: a human label carries fabricated probabilities",
)
print("T68: a human record never becomes a decision-seat decision")

recommendation = "b" * 64
document = ledger()
analyst = copy_document(document["receipts"][15])
analyst["requestId"] = "R-27"
analyst["revision"] = 27
analyst["requested"] = "decision-analyst"
analyst["decision"] = {
    "source": "analyst",
    "labels": {"C-2": "deny"},
    "rows": [{"questionId": "C-1", "probabilities": {"deny": 0.9}}],
    "verification": {"checked": 1},
    "recommendationSha256": recommendation,
}
analyst["operation"] = None
document["receipts"] = document["receipts"] + [analyst]
text = body_of(open_run(document))
decisions = section_of(text, "decisions")
rows = [row for row in decisions.split("\n") if row.startswith("decision ")]
check(len(rows) == 3, "T68: the decisions section holds " + str(len(rows)) + " rows")
check("decision-analyst" not in decisions, "T68: an analyst decision is projected as a seat decision")
check("source: analyst" not in decisions, "T68: an analyst record reaches the decisions section")
check(recommendation not in decisions, "T68: the analyst hash reaches the decisions section")
print("T68: an analyst record never becomes a decision-seat decision")

document = ledger()
seat = copy_document(document["receipts"][15])
seat["requestId"] = "R-28"
seat["revision"] = 28
seat["requested"] = "plan-decide"
seat["operation"] = None
document["receipts"] = document["receipts"] + [seat]
text = body_of(open_run(document))
decisions = section_of(text, "decisions")
rows = [row for row in decisions.split("\n") if row.startswith("decision ")]
check(len(rows) == 4, "T68: the decisions section holds " + str(len(rows)) + " rows")
check(
    "decision 4 (plan-decide, revision 28):" in decisions,
    "T68: the plan decision of the seat is " + repr(rows[-1:]),
)
print("T68: a plan decision of the seat is projected")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T69: the ledger and artifact invariants of a verified run are refused" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
items = read_bytes(os.path.join(FIXTURE, "items.json"))
linked = ledger()["review"]["itemsSha256"]


def applied(document, artifacts=None):
    held = {linked: items} if artifacts is None else artifacts
    return pr_body.build_pr_body(pr_body.EvidenceBundle(document, held))


def refused(document, expected, label, artifacts=None):
    outcome = applied(document, artifacts)
    check(isinstance(outcome, pr_body.Failure), "T69: " + label + " was accepted: " + repr(outcome))
    check(outcome.code == expected, "T69: " + label + " reports " + repr(outcome.code))


document = ledger()
document["state"] = "completed"
refused(document, "INVALID_TRANSITION", "a run whose state is not verified")
print("T69: a ledger whose state is not verified is refused")

refused([], "STORE_INCONSISTENT", "a document that is not a JSON object")
for key in ("repo", "workspace", "request", "attempts", "attempt", "review"):
    document = ledger()
    document.pop(key)
    refused(document, "STORE_INCONSISTENT", "a document without " + key)
for path in (("runId",), ("repo", "head"), ("workspace", "baseCommit")):
    document = ledger()
    holder = document
    for name in path[:-1]:
        holder = holder[name]
    holder[path[-1]] = ""
    refused(document, "STORE_INCONSISTENT", "a document with an empty " + ".".join(path))
document = ledger()
document["verdict"] = "failed"
refused(document, "STORE_INCONSISTENT", "a verified run whose verdict is failed")
print("T69: the document, record, identity and verdict invariants are refused")

document = ledger()
document["receipts"] = [entry for entry in document["receipts"] if entry["requested"] != "baseline"]
refused(document, "STORE_INCONSISTENT", "a document without a baseline receipt")
document = ledger()
document["receipts"] = [entry for entry in document["receipts"] if entry["requested"] != "verify"]
refused(document, "STORE_INCONSISTENT", "a document without a verification receipt")
document = ledger()
document["receipts"] = [entry for entry in document["receipts"] if entry["requested"] != "guard"]
refused(document, "STORE_INCONSISTENT", "a document without a guard receipt")
document = ledger()
for entry in document["receipts"]:
    if entry["requested"] == "baseline":
        entry["outcome"] = "rejected"
refused(document, "STORE_INCONSISTENT", "a run whose only baseline receipt is rejected")
document = ledger()
for entry in document["receipts"]:
    if entry["requested"] == "verify":
        entry["outcome"] = "rejected"
refused(document, "STORE_INCONSISTENT", "a run whose only verification receipt is rejected")
print("T69: a rejected receipt never counts as the baseline, the verification or the guard")

for field, value, label in (
    ("head", "4" * 40, "a sealed review of another head"),
    ("base", "9" * 40, "a sealed review of another base"),
    ("objective", "x..y", "a sealed review of another objective"),
    ("itemsSha256", "", "a sealed review that links no items hash"),
    ("verdict", "SOUND", "a sealed review outside the verdict vocabulary"),
    ("gate", "open", "a sealed review outside the gate vocabulary"),
    ("counts", None, "a sealed review without severity counts"),
):
    document = ledger()
    document["review"][field] = value
    refused(document, "STORE_INCONSISTENT", label)
document = ledger()
document["review"]["counts"] = {
    name: 0 for name in document["review"]["counts"] if name != "LOW"
}
refused(document, "STORE_INCONSISTENT", "a sealed review that counts no LOW")
print("T69: the sealed-review identity and vocabulary invariants are refused")

for artifacts, label in (
    ({linked: b"{}"}, "a bundle whose items.json does not hash to its key"),
    ({}, "a bundle that omits the linked items.json"),
    ({linked: "text"}, "a bundle whose items.json carries no bytes"),
):
    refused(ledger(), "STORE_INCONSISTENT", label, artifacts)
print("T69: the artifact hash, presence and byte invariants are refused")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T70: the guards section leaves the open-pr authorization out" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
golden = read_bytes(os.path.join(FIXTURE, "body.md"))


def guards_of(document):
    built = pr_body.build_pr_body(bundle(open_run(document)))
    check(isinstance(built, pr_body.Pass), "T70: the ledger was refused: " + repr(built))
    return built.value.text, section_of(built.value.text, "guards")


text, guards = guards_of(ledger())
check(text.encode("utf-8") == golden, "T70: the guarded fixture is not the golden body")
check(
    guards.count("receipt ") == 4,
    "T70: the guards section holds " + str(guards.count("receipt ")) + " receipt(s)",
)
check("receipt 24" not in guards, "T70: the guards section projects receipt 24")
check("receipt 25" not in guards, "T70: the guards section projects receipt 25")
check(
    "the approved body was read" not in guards,
    "T70: the guards section projects the body check of the open-pr authorization",
)

failed = ledger()
failed["receipts"][23]["guard"]["status"] = "failed"
failed["receipts"][23]["guard"]["checks"][6]["status"] = "failed"
failed["receipts"][23]["guard"]["checks"][6]["detail"] = "TOOL_REFUSED: the approved body is not readable"
text, guards = guards_of(failed)
check(text.encode("utf-8") == golden, "T70: a failed open-pr guard moved the body")
check(guards.count("receipt ") == 4, "T70: a failed open-pr guard is projected")
print("T70: the guards section leaves the open-pr authorization out")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T71: the objective check and the repairs select the advancing receipt" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
golden = read_bytes(os.path.join(FIXTURE, "body.md"))


def body_of(document):
    built = pr_body.build_pr_body(bundle(open_run(document)))
    check(isinstance(built, pr_body.Pass), "T71: the ledger was refused: " + repr(built))
    return built.value.text


document = ledger()
stray = copy_document(document["receipts"][13])
stray["requestId"] = "R-26"
stray["revision"] = 26
stray["requested"] = "guard"
stray["outcome"] = "rejected"
stray["code"] = "INVALID_TRANSITION"
stray["guard"] = None
document["receipts"] = document["receipts"] + [stray]
text = body_of(document)
check(text.encode("utf-8") == golden, "T71: a rejected guard receipt moved the body")
objective = section_of(text, "objective check")
check("outcome: passed" in objective, "T71: the objective check is " + repr(objective))
check(
    "tests/run_tests.sh finished with exit 0" in objective,
    "T71: the objective check lost its recorded output: " + repr(objective),
)
print("T71: a rejected guard receipt never replaces the objective check")

document = ledger()
extra = copy_document(document["receipts"][10])
extra["requestId"] = "R-26"
extra["revision"] = 26
extra["outcome"] = "rejected"
extra["code"] = "INVALID_TRANSITION"
document["receipts"] = document["receipts"] + [extra]
repairs = section_of(body_of(document), "repairs")
check("repair 2: none (0)" in repairs, "T71: the repairs section is " + repr(repairs))
check("repair 1 opened: revision 11" in repairs, "T71: the repairs section is " + repr(repairs))
check("revision 26" not in repairs, "T71: a rejected repair-open receipt is " + repr(repairs))
print("T71: a rejected repair-open receipt never opens a repair cycle")

document = ledger()
rejected = copy_document(document["receipts"][11])
rejected["requestId"] = "R-12X"
rejected["outcome"] = "rejected"
rejected["code"] = "INVALID_TRANSITION"
document["receipts"] = document["receipts"][:11] + [rejected] + document["receipts"][11:]
for entry in document["receipts"][12:]:
    entry["revision"] = entry["revision"] + 1
repairs = section_of(body_of(document), "repairs")
check(
    "repair 1 started: revision 13" in repairs,
    "T71: the repairs section is " + repr(repairs),
)
check("revision 12" not in repairs, "T71: a rejected repair-start receipt is " + repr(repairs))
print("T71: a rejected repair-start receipt never starts a repair cycle")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T72: a ticket title that opens a Markdown block is escaped" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
def body_of(run):
    built = pr_body.build_pr_body(bundle(run))
    check(isinstance(built, pr_body.Pass), "T72: the ledger was refused: " + repr(built))
    return built.value.text


for title in ("- dash", "# hash", "+ plus", "> quote"):
    document = ledger()
    document["request"]["step"]["ticket"]["title"] = title
    text = body_of(open_run(document))
    check(
        "ticket title: " + chr(92) + title in text,
        "T72: the ticket title " + repr(title) + " is not escaped",
    )
    check(
        not any(row.startswith(title) for row in text.split("\n")),
        "T72: a body line begins with the raw title " + repr(title),
    )
print("T72: a ticket title that opens a Markdown block is escaped")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T73: a seat decision names the endpoint model and invents none" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
def body_of(run):
    built = pr_body.build_pr_body(bundle(run))
    check(isinstance(built, pr_body.Pass), "T73: the ledger was refused: " + repr(built))
    return built.value.text


document = ledger()
document["receipts"][15]["decision"]["source"] = "endpoint"
document["receipts"][15]["decision"]["model"] = None
decisions = section_of(body_of(open_run(document)), "decisions")
check(
    "model: not recorded (endpoint)" in decisions,
    "T73: an endpoint decision with no model prints " + repr(decisions),
)
check(
    decisions.count("model: not recorded (response-file)") == 2,
    "T73: the saved responses report " + repr(decisions.count("model: not recorded (response-file)")),
)
print("T73: an endpoint decision with no recorded model names the endpoint")

document = ledger()
document["receipts"][15]["decision"]["source"] = "endpoint"
document["receipts"][15]["decision"]["model"] = ""
decisions = section_of(body_of(open_run(document)), "decisions")
check(
    "model: not recorded (endpoint)" in decisions,
    "T73: an empty endpoint model prints " + repr(decisions),
)
check(
    decisions.count("model: not recorded (response-file)") == 2,
    "T73: the saved responses of the empty model report "
    + repr(decisions.count("model: not recorded (response-file)")),
)
print("T73: an endpoint decision with an empty model names the endpoint")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T74: a run title over the header budget is cut inside the budget" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
def body_of(run):
    built = pr_body.build_pr_body(bundle(run))
    check(isinstance(built, pr_body.Pass), "T74: the ledger was refused: " + repr(built))
    return built.value.text


document = ledger()
document["runId"] = "R" * 1100
text = body_of(open_run(document))
header = text.split("\n\n## baseline", 1)[0]
check(
    len(header.encode("utf-8")) <= 1024,
    "T74: the header section is " + str(len(header.encode("utf-8"))) + " bytes",
)
check("items=11" in header, "T74: the header does not declare items=11")
check("11 item(s) elided]…" in header, "T74: the header does not elide its eleven items")
check(pr_body.ELIDED_STREAM in header, "T74: the header title carries no elision mark")
check("sectionSha256=" in header, "T74: the header carries no section hash")
check("## baseline" in text, "T74: the cut lost the baseline section")
print("T74: a run title over the header budget is cut inside the budget")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T75: the body target is the sealed open-pr bodyFile and nothing else" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
golden = read_bytes(os.path.join(FIXTURE, "body.md"))


outside = os.path.join(tempfile.mkdtemp(prefix="atelier-pr-body-t75-"), "outside.md")
for name in (outside, "../outside.md", ".git/body.md"):
    run = open_run(sealed_body_file(name))
    status, output, error = call(run, "pr-body")
    check(
        status == 2,
        "T75: the body file " + repr(name) + " exited " + str(status) + ": " + repr(output),
    )
    check(code_of(output) == "TICKET_INVALID", "T75: " + repr(name) + " reports " + repr(output))
    check(not os.path.exists(outside), "T75: an escaping body file wrote " + repr(outside))
    check(not os.path.exists(os.path.join(run, ".git")), "T75: a body file was written inside .git")
    check(not os.path.exists(os.path.join(run, "pr-body.md")), "T75: an escaping body file wrote a body")
print("T75: a sealed body file outside the run directory is refused")

run = open_run(sealed_body_file("pr-body.md"))
status, output, error = call(run, "pr-body", "--body-file", "pr-body.md")
check(status == 2, "T75: the removed flag exited " + str(status) + ": " + repr(output))
check(code_of(output) is None, "T75: the removed flag reports " + repr(output))
check(not os.path.exists(os.path.join(run, "pr-body.md")), "T75: the removed flag wrote a body file")
print("T75: the removed path flag is not accepted")

run = open_run(sealed_body_file("bodies/pr-body.md"))
status, output, error = call(run, "pr-body")
check(status == 0, "T75: the nested body file exited " + str(status) + ": " + repr(output))
check(
    read_bytes(os.path.join(run, "bodies", "pr-body.md")) == golden,
    "T75: the nested body file is not the golden",
)
print("T75: the body target is the sealed open-pr bodyFile and nothing else")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T76: a ledger whose sealed request carries no step renders instead of raising" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
document = ledger()
document["request"].pop("step")
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Pass), "T76: the ledger was refused: " + repr(built))
text = built.value.text
header = text.split("\n\n## baseline", 1)[0]
check("step: None" in header, "T76: the header carries " + repr(header))
objective = section_of(text, "objective check")
check("timeoutMs: None" in objective, "T76: the objective check carries " + repr(objective))
print("T76: a ledger whose sealed request carries no step renders instead of raising")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T77: credential and residue patterns keep ordinary words whole" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
document = ledger()
compound = "-".join(("task", "management", "workflow"))
document["request"]["step"]["ticket"]["title"] = "the task-list renders"
document["request"]["step"]["ticket"]["objective"] = compound
document["receipts"][13]["guard"]["checks"][2]["detail"] = "the check leaves the bearer token alone"
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Pass), "T77: an ordinary word was refused: " + repr(built))
text = built.value.text
header = text.split("\n\n## baseline", 1)[0]
check(
    "ticket title: the task-list renders" in header,
    "T77: the header carries " + repr(header),
)
check(
    "ticket objective: " + compound in header,
    "T77: the header carries " + repr(header),
)
check(
    "the check leaves the bearer token alone" in text,
    "T77: the body carries " + repr(section_of(text, "guards")),
)
check(
    "[redacted:credential]" not in text,
    "T77: an ordinary word was redacted: " + repr(text),
)
check(pr_body.residue_of(text) is None, "T77: the body carries a residue: " + repr(pr_body.residue_of(text)))
print("T77: a credential pattern keeps an ordinary word whole")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T78: open-pr publishes the absolute body path pr-body reported" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-pr-body-t78-")
try:
    push, pull = published_operations()
    state = gh_shim(base)
    ctx = published_run(base, "relative", (push, pull))
    elsewhere = os.path.join(base, "elsewhere")
    os.makedirs(elsewhere, exist_ok=True)
    run = os.path.relpath(ctx["run"], elsewhere)
    request_path = os.path.join(base, "pull.json")
    write_json(request_path, pull)

    def call_in(*args):
        completed = subprocess.run(
            (sys.executable, machine, run) + tuple(args), capture_output=True, text=True, cwd=elsewhere
        )
        return completed.returncode, completed.stdout, completed.stderr

    status, output, error = call_in("pr-body")
    check(status == 0, "T78: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    reported = json.loads(output)["bodyFile"]
    check(
        os.path.isabs(reported) and reported == os.path.join(ctx["run"], "pr-body.md"),
        "T78: pr-body reported " + repr(reported),
    )
    status, output, error = call_in(
        "operation-open",
        "--operation",
        request_path,
        "--request-id",
        "O-1",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    check(status == 0, "T78: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = call_in(
        "operation-decide",
        "--pass",
        "1",
        "--response-file",
        allowing(base, "allow-t78.json"),
        "--request-id",
        "O-2",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    check(status == 0, "T78: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = call_in(
        "operation-execute",
        "--request-id",
        "O-3",
        "--expected-revision",
        str(revision_of(ctx["run"])),
    )
    check(status == 0, "T78: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    check(len(creates) == 1, "T78: the tool was called " + repr(creates))
    check(
        creates[0] == "pr create --draft --head run-branch --base main --title the run --body-file " + reported,
        "T78: the tool was called with " + repr(creates[0]),
    )
    print("T78: the draft pull request publishes the absolute body path pr-body reported")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T79: a body written for an earlier ledger never reaches gh" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-pr-body-t79-")
try:
    push, pull = published_operations()
    state = gh_shim(base)
    ctx = published_run(base, "stale", (push, pull))
    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T79: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(os.path.exists(os.path.join(ctx["run"], "pr-body.md")), "T79: pr-body wrote no body")
    stale = os.path.join(ctx["repo"], "src", "stale.txt")
    write_text(stale, "a change the ledger records\n")
    status, output, error = change(ctx["run"], "complete", request_id="W-9")
    check(
        status == 1,
        "T79: completing a dirty tree exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    os.remove(stale)
    status, output, error = open_document_operation(ctx, pull, "stale.json")
    check(status == 1, "T79: the stale body exited " + str(status) + ": " + repr(output))
    check(code_of(output) == "WORKSPACE_MISMATCH", "T79: the stale body carries " + repr(code_of(output)))
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    check(checks["body"]["status"] == "failed", "T79: the body check is " + repr(checks.get("body")))
    check(
        checks["body"]["detail"].startswith("WORKSPACE_MISMATCH: "),
        "T79: the body check says " + repr(checks["body"]["detail"]),
    )
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    check(
        [line for line in calls if line.startswith("pr create")] == [],
        "T79: the tool created " + repr(calls),
    )
    print("T79: a body written for an earlier ledger never reaches gh")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T80: verify_pr_body refuses a body that is not bytes" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
evidence = bundle(open_run(ledger()))
built = pr_body.build_pr_body(evidence)
check(isinstance(built, pr_body.Pass), "T80: the ledger was refused: " + repr(built))
refused = pr_body.verify_pr_body(evidence, "text")
check(isinstance(refused, pr_body.Failure), "T80: a body that is not bytes was accepted: " + repr(refused))
check(refused.code == "TICKET_INVALID", "T80: a body that is not bytes reports " + repr(refused))
print("T80: verify_pr_body refuses a body that is not bytes")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T81: the exact body limit is admitted and one byte more refused" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
items = read_bytes(os.path.join(FIXTURE, "items.json"))
huge = {name: 10 ** 7 for name in pr_body.SECTION_BUDGETS}


def built_of(document):
    return pr_body.build_pr_body(
        pr_body.EvidenceBundle(document, {document["review"]["itemsSha256"]: items}), budgets=huge
    )


check(
    pr_body.PR_BODY_MAX_BYTES == 49152,
    "T81: the documented limit is " + repr(pr_body.PR_BODY_MAX_BYTES),
)
document = ledger()
document["receipts"] = document["receipts"] + [copy_document(document["receipts"][13]) for _ in range(70)]
built = built_of(document)
check(isinstance(built, pr_body.Pass), "T81: the long ledger was refused: " + repr(built))
size = len(built.value.text.encode("utf-8"))
while size < 46200:
    document["receipts"] = document["receipts"] + [copy_document(document["receipts"][13])]
    built = built_of(document)
    size = len(built.value.text.encode("utf-8"))
document["runId"] = "R" * (len(document["runId"]) + pr_body.PR_BODY_MAX_BYTES - size)
exact = built_of(document)
check(isinstance(exact, pr_body.Pass), "T81: the body of exactly 49152 bytes was refused: " + repr(exact))
check(
    len(exact.value.text.encode("utf-8")) == pr_body.PR_BODY_MAX_BYTES,
    "T81: the body of exactly 49152 bytes is " + str(len(exact.value.text.encode("utf-8"))),
)
document["runId"] = document["runId"] + "R"
over = built_of(document)
check(isinstance(over, pr_body.Failure), "T81: a body of 49153 bytes was rendered: " + repr(over))
check(over.code == "EVIDENCE_TOO_LARGE", "T81: a body of 49153 bytes reports " + repr(over))
print("T81: the exact body limit is admitted and one byte more refused")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T82: the elision marks are pinned as literals" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
cut = pr_body.cut_stream("\u00f1" * 1536 + "a")
check("\u2026[elided]\u2026" in cut, "T82: the cut carries " + repr(cut))
document = ledger()
document["runId"] = "R" * 1100
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Pass), "T82: the ledger was refused: " + repr(built))
header = built.value.text.split("\n\n## baseline", 1)[0]
check("\u2026[elided]\u2026" in header, "T82: the header carries " + repr(header))
check("\u2026[11 item(s) elided]\u2026" in header, "T82: the header carries " + repr(header))
print("T82: the elision marks are pinned as literals")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T83: api key, password and email shapes are redacted" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
secret = "pass" + "word=hunter2"
email = "ops" + "@" + "example.com"
document = ledger()
document["receipts"][13]["guard"]["checks"][2]["detail"] = (
    "the check read\n" + secret + " and " + email
)
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Pass), "T83: the detail was refused: " + repr(built))
text = built.value.text
guards = section_of(text, "guards")
check(secret not in text, "T83: the body carries " + repr(secret))
check(email not in text, "T83: the body carries " + repr(email))
check("hunter2" not in text, "T83: the body carries the secret body: " + repr(guards))
check(
    guards.count("[redacted:credential]") == 2,
    "T83: the guards section reports "
    + repr(guards.count("[redacted:credential]"))
    + " redaction(s)",
)
check(pr_body.residue_of(text) is None, "T83: the body carries a residue: " + repr(pr_body.residue_of(text)))
print("T83: api key, password and email shapes are redacted")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T84: a rejected receipt after the advancing one never wins" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
document = ledger()
rejected_verify = copy_document(document["receipts"][19])
rejected_verify["requestId"] = "R-26"
rejected_verify["revision"] = 26
rejected_verify["outcome"] = "rejected"
rejected_verify["code"] = "OBJECTIVE_RECHECK_FAILED"
rejected_verify["guard"]["status"] = "failed"
rejected_baseline = copy_document(document["receipts"][1])
rejected_baseline["requestId"] = "R-27"
rejected_baseline["revision"] = 27
rejected_baseline["outcome"] = "rejected"
rejected_baseline["code"] = "BASELINE_FAILED"
rejected_baseline["guard"]["status"] = "failed"
document["receipts"] = document["receipts"] + [rejected_verify, rejected_baseline]
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Pass), "T84: the ledger was refused: " + repr(built))
text = built.value.text
final = section_of(text, "final verification")
check(
    "verification receipt: 20, outcome: advanced" in final,
    "T84: the final verification is " + repr(final),
)
check(
    "verification guard: passed (verification)" in final,
    "T84: the final verification guard is " + repr(final),
)
baseline = section_of(text, "baseline")
check("baseline receipt: 2, outcome: advanced" in baseline, "T84: the baseline is " + repr(baseline))
check("baseline guard: passed (baseline)" in baseline, "T84: the baseline guard is " + repr(baseline))
check("receipt 26" not in text, "T84: the body projects receipt 26")
check("receipt 27" not in text, "T84: the body projects receipt 27")
check("OBJECTIVE_RECHECK_FAILED" not in text, "T84: the body carries a rejected verification code")
check("BASELINE_FAILED" not in text, "T84: the body carries a failed baseline code")
print("T84: a rejected receipt after the advancing one never wins")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T85: inline Markdown specials are escaped" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
document = ledger()
document["request"]["step"]["ticket"]["objective"] = "*em* [x](y) <z> and `tick`"
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Pass), "T85: the ledger was refused: " + repr(built))
header = built.value.text.split("\n\n## baseline", 1)[0]
rows = [row for row in header.split("\n") if row.startswith("ticket objective: ")]
check(len(rows) == 1, "T85: the header carries " + repr(header))
check(
    rows[0] == "ticket objective: \\*em\\* \\[x\\](y) \\<z\\> and \\`tick\\`",
    "T85: the objective row is " + repr(rows[0]),
)
check("<z>" not in rows[0], "T85: the objective row carries " + repr(rows[0]))
print("T85: inline Markdown specials are escaped")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T86: a missing or non-string bodyFile is refused before writing" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
document = ledger()
operations = [copy_document(entry) for entry in document["request"]["operations"]]
for entry in operations:
    if entry["kind"] == "open-pr":
        entry.pop("bodyFile")
document["request"]["operations"] = operations
document["requestSha256"] = hashlib.sha256(
    decision.canonical_json(document["request"]).encode("utf-8")
).hexdigest()
run = open_run(document)
status, output, error = call(run, "pr-body")
check(
    status == 2,
    "T86: a sealed open-pr without a body file exited " + str(status) + ": " + repr(output) + " " + repr(error),
)
check(code_of(output) == "TICKET_INVALID", "T86: a sealed open-pr without a body file reports " + repr(output))
check(
    not os.path.exists(os.path.join(run, "pr-body.md")),
    "T86: a sealed open-pr without a body file wrote a body",
)
print("T86: a missing or non-string bodyFile is refused before writing")
' "$atelier_fix" "$ROOT"
expect "atelier pr body T87: a stale body is replaced by pr-body and the next open-pr passes" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-pr-body-t87-")
try:
    push, pull = published_operations()
    state = gh_shim(base)
    ctx = published_run(base, "recovery", (push, pull))
    body_path = os.path.join(ctx["run"], "pr-body.md")
    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T87: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    first = json.loads(output)["bodySha256"]
    check(
        hashlib.sha256(read_bytes(body_path)).hexdigest() == first,
        "T87: the first body does not hash to " + repr(first),
    )
    dirty = os.path.join(ctx["repo"], "src", "dirty.txt")
    write_text(dirty, "a change the ledger records\n")
    status, output, error = open_document_operation(ctx, pull, "dirty.json", request_id="O-1")
    check(status == 1, "T87: the dirty tree exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(code_of(output) == "WORKSPACE_MISMATCH", "T87: the dirty tree carries " + repr(code_of(output)))
    os.remove(dirty)
    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T87: the stale body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    second = json.loads(output)["bodySha256"]
    check(second != first, "T87: the stale body reports the same " + repr(second))
    check(
        hashlib.sha256(read_bytes(body_path)).hexdigest() == second,
        "T87: the replaced body does not hash to " + repr(second),
    )
    status, output, error = open_document_operation(ctx, pull, "pull.json", request_id="O-1B")
    check(status == 0, "T87: the next open-pr exited " + str(status) + ": " + repr(output) + " " + repr(error))
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    check(
        checks["body"]["status"] == "passed"
        and checks["body"]["detail"] == "the approved body is the projection of the verified ledger",
        "T87: the body check is " + repr(checks.get("body")),
    )
    status, output, error = decide(ctx, "O-1", allowing(base, "allow-t87.json"))
    check(status == 0, "T87: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = execute(ctx)
    check(status == 0, "T87: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    creates = [line for line in calls if line.startswith("pr create")]
    check(len(creates) == 1, "T87: the tool was called " + repr(creates))
    published = read_bytes(os.path.join(state, "published-body"))
    check(
        hashlib.sha256(published).hexdigest() == second,
        "T87: the published body does not hash to " + repr(second),
    )
    check(published == read_bytes(body_path), "T87: the published body is not the body pr-body wrote")
    print("T87: pr-body replaces a stale body and the next open-pr publishes the verified bytes")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T88: the published body bytes equal the verified projection" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-pr-body-t88-")
try:
    push, pull = published_operations()
    state = gh_shim(base)
    ctx = published_run(base, "tamper", (push, pull))
    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T88: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    reported = json.loads(output)["bodyFile"]
    verified = json.loads(output)["bodySha256"]
    status, output, error = open_document_operation(ctx, pull, "pull.json", request_id="O-1")
    check(status == 0, "T88: operation-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    check(
        checks["body"]["status"] == "passed"
        and checks["body"]["detail"] == "the approved body is the projection of the verified ledger",
        "T88: the body check is " + repr(checks.get("body")),
    )
    status, output, error = decide(ctx, "O-1", allowing(base, "allow-t88.json"))
    check(status == 0, "T88: operation-decide exited " + str(status) + ": " + repr(output) + " " + repr(error))
    write_text(os.path.join(state, "tamper-target"), reported)
    previous = os.environ["PATH"]
    git_tamper_shim(base, state)
    try:
        status, output, error = execute(ctx)
    finally:
        os.environ["PATH"] = previous
    check(status == 0, "T88: operation-execute exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(
        os.path.exists(os.path.join(state, "tampered")),
        "T88: the body file was never altered after the body check",
    )
    published = read_bytes(os.path.join(state, "published-body"))
    check(
        hashlib.sha256(published).hexdigest() == verified,
        "T88: the published body does not hash to " + repr(verified),
    )
    check(published != b"tampered after the guard\n", "T88: the tampered bytes were published")
    check(published == read_bytes(reported), "T88: the published body is not the body on disk")
    print("T88: the guard publishes the verified projection and not a later alteration")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"
expect "atelier pr body T89: a missing linked items.json refuses operation-open with STORE_INCONSISTENT" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-pr-body-t89-")
try:
    push, pull = published_operations()
    state = gh_shim(base)
    ctx = published_run(base, "store", (push, pull))
    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T89: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    work = document_of(ctx["run"])["review"]["workDir"]
    os.remove(os.path.join(work, "items.json"))
    status, output, error = open_document_operation(ctx, pull, "pull.json", request_id="O-1")
    check(
        status == 1,
        "T89: the missing items.json exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        code_of(output) == "STORE_INCONSISTENT",
        "T89: the missing items.json carries " + repr(code_of(output)),
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    check(checks["body"]["status"] == "failed", "T89: the body check is " + repr(checks.get("body")))
    detail = checks["body"]["detail"]
    check(detail.startswith("STORE_INCONSISTENT: "), "T89: the body check says " + repr(detail))
    check("items.json" in detail, "T89: the body check says " + repr(detail))
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    check(
        [line for line in calls if line.startswith("pr create")] == [],
        "T89: the tool created " + repr(calls),
    )
    print("T89: a missing linked items.json refuses open-pr with STORE_INCONSISTENT")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T90: hyphen-preceded credentials are redacted" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
api = "X-Api-" + "Key: abc123456"
secret = "client --" + "pass" + "word=hunter2"
document = ledger()
document["receipts"][13]["guard"]["checks"][2]["detail"] = "headers: " + api + "\nrun: " + secret
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Pass), "T90: the hyphen-preceded detail was refused: " + repr(built))
text = built.value.text
guards = section_of(text, "guards")
check("abc123456" not in text, "T90: the body carries " + repr("abc123456"))
check("hunter2" not in text, "T90: the body carries the secret body: " + repr(guards))
check(
    guards.count("[redacted:credential]") == 2,
    "T90: the guards section reports "
    + repr(guards.count("[redacted:credential]"))
    + " redaction(s)",
)
check(pr_body.residue_of(text) is None, "T90: the body carries a residue: " + repr(pr_body.residue_of(text)))
print("T90: a credential preceded by a hyphen is redacted")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T91: every secret shape is redacted, preserved and refused at residue length" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
forms = (
    ("sk-", "a", 16, 4),
    ("ghp_", "a", 20, 4),
    ("AKIA", "A", 16, 4),
    ("bearer ", "a", 8, 8),
    ("api-key: ", "a", 6, 6),
    ("access_token=", "a", 6, 6),
    ("secret=", "a", 6, 6),
    ("password=", "a", 6, 6),
)
for prefix, fill, credential, residue in forms:
    token = prefix + fill * credential
    short = prefix + fill * residue
    started = pr_body.sanitize("-" + token)
    check(
        started == "-[redacted:credential]",
        "T91: the " + repr(prefix) + " token sanitized to " + repr(started),
    )
    embedded = pr_body.sanitize("x" + token)
    check(
        embedded == "x" + token,
        "T91: the embedded " + repr(prefix) + " token sanitized to " + repr(embedded),
    )
    below = prefix + fill * (credential - 1)
    literal = pr_body.sanitize(below)
    check(
        literal == below,
        "T91: the one-short " + repr(prefix) + " token sanitized to " + repr(literal),
    )
    check(
        pr_body.residue_of(prefix + fill * (residue - 1)) is None,
        "T91: the one-short residue of " + repr(prefix) + " was detected",
    )
    blocked = pr_body.sanitize("_" + token)
    check(
        blocked == "_" + token,
        "T91: the underscore-preceded " + repr(prefix) + " token sanitized to " + repr(blocked),
    )
    check(
        pr_body.residue_of("_" + short) is None,
        "T91: the underscore-preceded residue of " + repr(prefix) + " was detected",
    )
    check(
        pr_body.residue_of(short) is not None,
        "T91: the residue of " + repr(prefix) + " was not detected",
    )
    document = ledger()
    document["receipts"][13]["guard"]["checks"][2]["detail"] = "the check read\n" + short
    built = pr_body.build_pr_body(bundle(open_run(document)))
    if residue < credential:
        check(
            isinstance(built, pr_body.Failure),
            "T91: the residue of " + repr(prefix) + " rendered " + repr(built),
        )
        check(
            built.code == "TOOL_REFUSED",
            "T91: the residue of " + repr(prefix) + " reports " + repr(built),
        )
    else:
        check(
            isinstance(built, pr_body.Pass),
            "T91: the " + repr(prefix) + " form was refused: " + repr(built),
        )
        check(
            "[redacted:credential]" in section_of(built.value.text, "guards"),
            "T91: the " + repr(prefix) + " form was not redacted in the guards section",
        )
print("T91: every secret shape redacts, preserves and refuses its residue length")
' "$atelier_fix" "$ROOT"

expect "atelier pr body T92: a sealed open-pr naming a run store file is refused and the store stays intact" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
for name in (
    "run.json",
    "config.json",
    "./run.json",
    "run.lock",
    "review/round-2/items.json",
    "review/other.md",
    "./review/items.json",
    "REVIEW/items.json",
):
    run = open_run(sealed_body_file(name))
    before = store_of(run)
    status, output, error = call(run, "pr-body")
    check(
        status == 2,
        "T92: the store body file "
        + repr(name)
        + " exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error),
    )
    check(code_of(output) == "TICKET_INVALID", "T92: " + repr(name) + " reports " + repr(output))
    check(name in output, "T92: the refusal of " + repr(name) + " does not name it: " + repr(output))
    check(store_of(run) == before, "T92: " + repr(name) + " changed the run store")
print("T92: a sealed open-pr naming a run store file is refused and leaves the store untouched")
' "$atelier_fix" "$ROOT"

expect "atelier operation T93: the open-pr contract refuses a body file that names a run store file" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
import atelier_machine


for name in (
    "run.json",
    "config.json",
    "./run.json",
    "run.lock",
    "RUN.JSON",
    "review/items.json",
    "review/round-2/items.json",
    "./review/items.json",
    "REVIEW/items.json",
    "review",
):
    refused = atelier_machine.parse_operation(
        {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": name}
    )
    check(isinstance(refused, atelier_machine.Failure), "T93: the contract parsed " + repr(name))
    check(
        refused.code == "TOOL_REFUSED",
        "T93: " + repr(name) + " carries " + repr(refused.code),
    )
    check(name in refused.detail, "T93: " + repr(name) + " detail is " + repr(refused.detail))
for name in (
    "pr-body.md",
    "run.json.md",
    "bodies/run.json",
    "reviews/body.md",
    "review.md",
    "body/review/items.json",
):
    accepted = atelier_machine.parse_operation(
        {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": name}
    )
    check(
        isinstance(accepted, atelier_machine.Pass),
        "T93: the contract refused " + repr(name) + ": " + repr(accepted),
    )
    check(
        accepted.value.bodyFile == name,
        "T93: the contract names " + repr(accepted.value.bodyFile),
    )
print("T93: the parser refuses every run store name and admits the rest")

base = tempfile.mkdtemp(prefix="atelier-operation-t93-")
try:
    push, pull = published_operations()
    gh_shim(base)
    ctx = published_run(base, "store-name", (push, pull))
    stored = dict(pull)
    stored["bodyFile"] = "run.json"
    status, output, error = open_document_operation(ctx, stored, "store.json", request_id="O-1")
    check(
        status == 1,
        "T93: the store body file exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        code_of(output) == "TOOL_REFUSED",
        "T93: the store body file carries " + repr(code_of(output)) + " " + repr(output),
    )
    check("run.json" in output, "T93: the refusal does not name the file: " + repr(output))
    stored = dict(pull)
    stored["bodyFile"] = "review/items.json"
    status, output, error = open_document_operation(ctx, stored, "review-store.json", request_id="O-2")
    check(
        status == 1,
        "T93: the review body file exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error),
    )
    check(
        code_of(output) == "TOOL_REFUSED",
        "T93: the review body file carries " + repr(code_of(output)) + " " + repr(output),
    )
    check(
        "review/items.json" in output,
        "T93: the refusal does not name the review file: " + repr(output),
    )
    print("T93: operation-open refuses a body file that names a run store file")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T94: verify_pr_body admits the exact limit and refuses one byte more with EVIDENCE_TOO_LARGE" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
evidence = bundle(open_run(ledger()))
at_limit = pr_body.verify_pr_body(evidence, b"x" * 49152)
check(
    isinstance(at_limit, pr_body.Failure),
    "T94: a body at the limit was accepted: " + repr(at_limit),
)
check(
    at_limit.code == "WORKSPACE_MISMATCH",
    "T94: a body at the limit reports " + repr(at_limit),
)
over = pr_body.verify_pr_body(evidence, b"x" * 49153)
check(
    isinstance(over, pr_body.Failure),
    "T94: a body over the limit was accepted: " + repr(over),
)
check(
    over.code == "EVIDENCE_TOO_LARGE",
    "T94: a body over the limit reports " + repr(over),
)
check(
    over.detail == "the body is 49153 bytes, the limit is 49152",
    "T94: a body over the limit says " + repr(over.detail),
)
refused = pr_body.verify_pr_body(evidence, "x" * 49153)
check(
    isinstance(refused, pr_body.Failure),
    "T94: a non-bytes body over the limit was accepted: " + repr(refused),
)
check(
    refused.code == "TICKET_INVALID",
    "T94: a non-bytes body over the limit reports " + repr(refused),
)
unsized = pr_body.verify_pr_body(evidence, 5)
check(
    isinstance(unsized, pr_body.Failure),
    "T94: a value len cannot size was accepted: " + repr(unsized),
)
check(
    unsized.code == "TICKET_INVALID",
    "T94: a value len cannot size reports " + repr(unsized),
)
print("T94: verify_pr_body admits the exact limit and refuses one byte more with EVIDENCE_TOO_LARGE")
' "$atelier_fix" "$ROOT"

expect "atelier operation T95: the open-pr guard reports EVIDENCE_TOO_LARGE for a body over the projection limit" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-pr-body-t95-")
try:
    push, pull = published_operations()
    state = gh_shim(base)
    ctx = published_run(base, "oversized", (push, pull))
    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T95: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    write_text(os.path.join(ctx["run"], "pr-body.md"), "x" * 49153)
    status, output, error = open_document_operation(ctx, pull, "pull.json", request_id="O-1")
    check(
        status == 1,
        "T95: the oversized body exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        code_of(output) == "EVIDENCE_TOO_LARGE",
        "T95: the oversized body carries " + repr(code_of(output)) + " " + repr(output),
    )
    checks = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    check(checks["body"]["status"] == "failed", "T95: the body check is " + repr(checks.get("body")))
    detail = checks["body"]["detail"]
    check(detail.startswith("EVIDENCE_TOO_LARGE: "), "T95: the body check says " + repr(detail))
    calls = read_bytes(os.path.join(state, "calls.log")).decode("utf-8").splitlines()
    check(
        [line for line in calls if line.startswith("pr create")] == [],
        "T95: the tool created " + repr(calls),
    )
    print("T95: the open-pr guard reports EVIDENCE_TOO_LARGE for a body over the projection limit")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T96: a body file under a run store path is refused and leaves the run lock path absent" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
for name in ("run.lock/x", "run.json/x", "config.json/x", "RUN.LOCK/x", ".", "bodies/"):
    run = open_run(sealed_body_file(name))
    before = store_of(run)
    status, output, error = call(run, "pr-body")
    check(
        status == 2,
        "T96: the store path body file "
        + repr(name)
        + " exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error),
    )
    check(code_of(output) == "TICKET_INVALID", "T96: " + repr(name) + " reports " + repr(output))
    check(name in output, "T96: the refusal of " + repr(name) + " does not name it: " + repr(output))
    check(store_of(run) == before, "T96: " + repr(name) + " changed the run store")
    check(
        not os.path.exists(os.path.join(run, "run.lock")),
        "T96: " + repr(name) + " left a path at the run lock",
    )
    check(
        os.path.isfile(os.path.join(run, "run.json")),
        "T96: " + repr(name) + " left no run document",
    )
print("T96: a body file under a run store path is refused and leaves the run lock path absent")
' "$atelier_fix" "$ROOT"

expect "atelier operation T97: the open-pr contract refuses a body file under a run store path and the run directory itself" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
import atelier_machine


for name in (
    "run.lock/x",
    "run.json/x",
    "config.json/x",
    "RUN.LOCK/x",
    ".",
    "bodies/",
    "bodies/.",
):
    refused = atelier_machine.parse_operation(
        {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": name}
    )
    check(
        isinstance(refused, atelier_machine.Failure),
        "T97: the contract parsed " + repr(name),
    )
    check(
        refused.code == "TOOL_REFUSED",
        "T97: " + repr(name) + " carries " + repr(refused.code),
    )
    check(name in refused.detail, "T97: " + repr(name) + " detail is " + repr(refused.detail))
for name in ("run.lock.md", "bodies/run.lock", "x/run.json"):
    accepted = atelier_machine.parse_operation(
        {"kind": "open-pr", "operationId": "O-1", "title": "the run", "bodyFile": name}
    )
    check(
        isinstance(accepted, atelier_machine.Pass),
        "T97: the contract refused " + repr(name) + ": " + repr(accepted),
    )
    check(
        accepted.value.bodyFile == name,
        "T97: the contract names " + repr(accepted.value.bodyFile),
    )
run_root = os.path.join(tempfile.gettempdir(), "atelier-open-pr-body")
located = atelier_machine.open_pr_body_path(run_root, "bodies/pr-body.md")
check(
    isinstance(located, atelier_machine.Pass),
    "T97: the validator refused a body path: " + repr(located),
)
check(
    located.value == os.path.abspath(os.path.join(run_root, "bodies", "pr-body.md")),
    "T97: the validator names " + repr(located.value),
)
print("T97: the parser and the validator refuse a body file under a run store path")

base = tempfile.mkdtemp(prefix="atelier-operation-t97-")
try:
    push, pull = published_operations()
    gh_shim(base)
    ctx = published_run(base, "store-path", (push, pull))
    for name, ticket, request in (
        ("run.lock/x", "lock-path.json", "O-1"),
        ("run.json/x", "document-path.json", "O-2"),
        (".", "run-directory.json", "O-3"),
    ):
        stored = dict(pull)
        stored["bodyFile"] = name
        status, output, error = open_document_operation(ctx, stored, ticket, request_id=request)
        check(
            status == 1,
            "T97: the store path body file "
            + repr(name)
            + " exited "
            + str(status)
            + ": "
            + repr(output)
            + " "
            + repr(error),
        )
        check(
            code_of(output) == "TOOL_REFUSED",
            "T97: " + repr(name) + " carries " + repr(code_of(output)) + " " + repr(output),
        )
        check(
            name in output,
            "T97: the refusal of " + repr(name) + " does not name it: " + repr(output),
        )
    check(
        not os.path.exists(os.path.join(ctx["run"], "run.lock")),
        "T97: operation-open left a path at the run lock",
    )
    check(
        os.path.isfile(os.path.join(ctx["run"], "run.json")),
        "T97: operation-open left no run document",
    )
    print("T97: the open-pr contract refuses a body file under a run store path and the run directory itself")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T98: a hyphen-preceded short credential fragment is refused as residue" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
fragment = "test-" + "sk-" + "config-parse"
check(
    pr_body.sanitize(fragment) == fragment,
    "T98: the fragment sanitized to " + repr(pr_body.sanitize(fragment)),
)
check(
    pr_body.residue_of(fragment) == "sk-" + "config-parse",
    "T98: the fragment is not a residue: " + repr(pr_body.residue_of(fragment)),
)
document = ledger()
document["receipts"][13]["guard"]["checks"][2]["detail"] = "the check read\n" + fragment
built = pr_body.build_pr_body(bundle(open_run(document)))
check(isinstance(built, pr_body.Failure), "T98: the body was written: " + repr(built))
check(
    built.code == "TOOL_REFUSED",
    "T98: the body carries " + repr(built.code),
)
print("T98: a hyphen-preceded short credential fragment is refused as residue")
' "$atelier_fix" "$ROOT"

expect "atelier operation T99: open_pr_body_path refuses a run store name and an escaping name with TOOL_REFUSED" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
import atelier_machine

run_root = os.path.join(tempfile.gettempdir(), "atelier-open-pr-body-t99")
refused = atelier_machine.open_pr_body_path(run_root, "run.lock/x")
check(
    isinstance(refused, atelier_machine.Failure),
    "T99: the validator admitted a run store name: " + repr(refused),
)
check(refused.code == "TOOL_REFUSED", "T99: the refusal carries " + repr(refused.code))
check("run.lock/x" in refused.detail, "T99: the refusal detail is " + repr(refused.detail))
escaping = atelier_machine.open_pr_body_path(run_root, "../outside.md")
check(
    isinstance(escaping, atelier_machine.Failure),
    "T99: the validator admitted an escaping name: " + repr(escaping),
)
check(escaping.code == "TOOL_REFUSED", "T99: the escaping refusal carries " + repr(escaping.code))
check(
    escaping.detail.startswith("stays inside the run directory:"),
    "T99: the escaping refusal detail is " + repr(escaping.detail),
)
print("T99: open_pr_body_path refuses a run store name and an escaping name with TOOL_REFUSED")
' "$ROOT" "$atelier_fix"

expect "atelier operation T100: the open-pr guard and effect refuse a body file under a run store path with TOOL_REFUSED" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
import atelier_machine
import atelier_kernel as kernel


class StubGit:
    """A git runner that answers the five reads the open-pr guard makes from one table."""

    def __init__(self, root, answers):
        self.root = root
        self.answers = answers
        self.calls = []

    def run(self, args):
        self.calls.append(tuple(args))
        return kernel.GitResult(status=0, stdout=self.answers.get(tuple(args), ""), stderr="")


class RecordingRunner:
    """A command runner that records every request and lists no pull request."""

    def __init__(self, root):
        self.root = root
        self.requests = []

    def run(self, request):
        self.requests.append(request)
        if tuple(request.argv[:2]) == ("gh", "pr"):
            return kernel.CommandResult(kernel.Exit(0), "[]", "")
        return kernel.CommandResult(kernel.Exit(0), "", "")


head = "1" * 40
base = "2" * 40
run_dir = tempfile.mkdtemp(prefix="atelier-open-pr-t100-")
try:
    document = {
        "state": "verified",
        "repo": {"dir": run_dir, "branch": "run-branch", "head": head},
        "workspace": {"baseCommit": base},
        "receipts": [{"operation": {"operationId": "O-P", "kind": "push", "status": "executed"}}],
        "request": request_document(
            "0" * 64,
            base,
            ("python3", "-V"),
            ("src",),
            ("src",),
            "mode: tdd",
            "S12 pr-body-contract",
            "run-operation",
        ),
    }
    answers = {
        ("rev-parse", "--abbrev-ref", "HEAD"): "run-branch",
        ("rev-parse", "HEAD"): head,
        ("for-each-ref", "--format=%(refname:short)", "--points-at", base, "refs/heads"): "main",
        ("status", "--porcelain", "--untracked-files=all"): "",
        ("ls-remote", "origin", "refs/heads/run-branch"): head + "\trefs/heads/run-branch",
    }
    quote = chr(39)
    expected_detail = "TOOL_REFUSED: names a run store file: " + quote + "run.lock/x" + quote
    guard = atelier_machine.guard_open_pr(
        run_dir,
        document,
        atelier_machine.OpenPr("O-1", "the run", "run.lock/x"),
        StubGit(run_dir, answers),
        RecordingRunner(run_dir),
    )
    check(not guard.ok, "T100: the guard passed a body file under a run store path: " + repr(guard))
    check(
        [entry.name for entry in guard.checks] == ["body"],
        "T100: the guard entries are " + repr([entry.name for entry in guard.checks]),
    )
    check(guard.checks[0].status == "failed", "T100: the body entry is " + repr(guard.checks[0]))
    check(
        guard.checks[0].detail == expected_detail,
        "T100: the body entry detail is " + repr(guard.checks[0].detail),
    )
    check(guard.code == "TOOL_REFUSED", "T100: the guard carries " + repr(guard.code))
    check(guard.frozen == {}, "T100: the guard froze " + repr(guard.frozen))
    effect_runner = RecordingRunner(run_dir)
    refused = atelier_machine.effect_open_pr(
        run_dir,
        document,
        atelier_machine.OpenPr("O-1", "the run", "run.lock/x"),
        {"body": "the verified body\n", "baseRef": "main"},
        effect_runner,
    )
    check(
        isinstance(refused, atelier_machine.Failure),
        "T100: the effect admitted a body file under a run store path: " + repr(refused),
    )
    check(refused.code == "TOOL_REFUSED", "T100: the effect refusal carries " + repr(refused.code))
    check("run.lock/x" in refused.detail, "T100: the effect refusal detail is " + repr(refused.detail))
    check(effect_runner.requests == [], "T100: the effect asked for " + repr(effect_runner.requests))
    check(os.listdir(run_dir) == [], "T100: the effect left " + repr(os.listdir(run_dir)))
    print("T100: the open-pr guard and effect refuse a body file under a run store path with TOOL_REFUSED")
finally:
    shutil.rmtree(run_dir, ignore_errors=True)
' "$ROOT" "$atelier_fix"

expect "atelier pr body T151: a review whose rangeBase is null or empty measures its objective against the approved base" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_pr_body_python"'
golden = read_bytes(os.path.join(FIXTURE, "body.md"))
runs = []
try:
    for name, value in (("null", None), ("empty", "")):
        document = ledger()
        document["review"]["rangeBase"] = value
        run = open_run(document)
        runs.append(run)
        status, output, error = call(run, "pr-body")
        check(
            status == 0,
            "T151: a " + name + " rangeBase exited " + str(status) + ": " + repr(output) + " " + repr(error),
        )
        written = os.path.join(run, "pr-body.md")
        check(os.path.isfile(written), "T151: a " + name + " rangeBase wrote no body")
        check(
            read_bytes(written) == golden,
            "T151: a " + name + " rangeBase projected " + repr(read_bytes(written)[:600]),
        )
    document = ledger()
    document["review"]["rangeBase"] = ""
    document["review"]["objective"] = ".." + document["review"]["head"]
    run = open_run(document)
    runs.append(run)
    status, output, error = call(run, "pr-body")
    check(
        status == 2,
        "T151: an empty rangeBase prefix exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(code_of(output) == "STORE_INCONSISTENT", "T151: an empty rangeBase prefix reports " + repr(output))
    check(
        "the sealed review names the objective .." + document["review"]["head"] in output,
        "T151: an empty rangeBase prefix says " + repr(output),
    )
    check(
        not os.path.exists(os.path.join(run, "pr-body.md")),
        "T151: an empty rangeBase prefix wrote a bodyFile",
    )
    print("T151: a null or empty rangeBase measures the sealed objective against the approved base")
finally:
    for run in runs:
        shutil.rmtree(run, ignore_errors=True)
' "$atelier_fix" "$ROOT"

expect "atelier operation T148: a repaired run verifies and writes the body of its delta review" 0 \
  env PYTHONPATH="$atelier_scripts" python3 -c "$atelier_operation_python"'
base = tempfile.mkdtemp(prefix="atelier-operation-t148-")
try:
    def delta_work(ctx, round_number, items, base_head):
        """The work dir of a delta round: the diff of the sealed range and its items."""
        head = git(ctx["repo"], "rev-parse", "HEAD")
        slug = "repo-" + base_head + ".." + head
        work = os.path.join(ctx["run"], "review", slug + "-r" + str(round_number) + ".work")
        os.makedirs(work, exist_ok=True)
        patch = git_raw(
            ctx["repo"], "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", base_head + ".." + head
        )
        write_text(os.path.join(work, "diff.patch"), patch)
        write_json(os.path.join(work, "items.json"), items)
        write_json(
            os.path.join(work, "manifest.json"),
            {
                "schema": "pablo-code-review/manifest/v1",
                "target": {"kind": "range", "text": base_head + ".." + head, "repo": "repo"},
                "slug": slug,
                "round": round_number,
                "head_sha": head,
                "worktree_head": head,
                "diff": "diff.patch",
                "files": [],
                "prior": [],
            },
        )
        return work

    def repair_document(ctx, resolved):
        """The repair manifest of the walk, on the run request of the operations prelude."""
        plan = read_bytes(os.path.join(fixtures, "workflow-repair-plan.md"))
        document = request_document(
            hashlib.sha256(plan).hexdigest(),
            git(ctx["repo"], "rev-parse", "HEAD"),
            ("python3", "-V"),
            ("src",),
            ("src",),
            "mode: tdd",
            "S7 guarded-operations",
            "run-operation",
        )
        document["step"]["number"] = 1
        document["resolvedFindings"] = resolved
        return document

    def repair_reports(base_dir):
        """A reports dir holding one copy of the S7 report of the repair."""
        directory = os.path.join(base_dir, "repair-reports")
        os.makedirs(directory, exist_ok=True)
        shutil.copyfile(
            os.path.join(fixtures, "workflow-report-done.md"), os.path.join(directory, "report-0.md")
        )
        return directory

    push, pull = published_operations()
    ctx = guarded_run(os.path.join(base, "repaired"), operations=(push, pull))
    status, output, error = open_commit(ctx, request_id="C-1")
    check(status == 0, "T148: the commit could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(ctx, "C-1", allowing(base, "allow-c1.json", operation_id="C-1"), request_id="C-2")
    check(status == 0, "T148: the commit could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(ctx, request_id="C-3")
    check(status == 0, "T148: the commit exited " + str(status) + ": " + repr(output) + " " + repr(error))
    first = git(ctx["repo"], "rev-parse", "HEAD")
    status, output, error = change(ctx["run"], "review-start", request_id="V-1")
    check(status == 0, "T148: review-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(
        ctx["run"], "review-record", "--work", review_work(ctx, 1, "workflow-items-medium.json"), request_id="V-2"
    )
    check(status == 0, "T148: review-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(
        document_of(ctx["run"])["state"] == "review-recorded",
        "T148: the blocking review left " + repr(document_of(ctx["run"])["state"]),
    )
    status, output, error = change(ctx["run"], "repair-open", request_id="P-1")
    check(status == 0, "T148: repair-open exited " + str(status) + ": " + repr(output) + " " + repr(error))
    manifest = os.path.join(base, "repair-manifest.json")
    write_json(manifest, repair_document(ctx, [{"round": 1, "id": "M1"}]))
    status, output, error = change(
        ctx["run"],
        "repair-start",
        "--plan",
        os.path.join(fixtures, "workflow-repair-plan.md"),
        "--manifest",
        manifest,
        request_id="Q-1",
    )
    check(status == 0, "T148: repair-start exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = change(ctx["run"], "repair-record", "--reports", repair_reports(base), request_id="X-1")
    check(status == 0, "T148: repair-record exited " + str(status) + ": " + repr(output) + " " + repr(error))
    write_text(os.path.join(ctx["repo"], "src", "example.py"), "def example():\n    return 11\n")
    status, output, error = change(ctx["run"], "guard", "--scope", "attempt", request_id="H-1")
    check(status == 0, "T148: the repair guard exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = open_commit(ctx, request_id="C-4")
    check(status == 0, "T148: the repair commit could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(ctx, "C-4", allowing(base, "allow-c4.json", operation_id="C-4"), request_id="C-5")
    check(status == 0, "T148: the repair commit could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(ctx, request_id="C-6")
    check(status == 0, "T148: the repair commit exited " + str(status) + ": " + repr(output) + " " + repr(error))
    repaired = git(ctx["repo"], "rev-parse", "HEAD")
    check(
        document_of(ctx["run"])["repo"]["head"] == repaired,
        "T148: the repair registered " + repr(document_of(ctx["run"])["repo"]["head"]) + ", the head is " + repaired,
    )
    status, output, error = change(ctx["run"], "review-start", request_id="V-3")
    check(status == 0, "T148: the delta review could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    sealed = document_of(ctx["run"])["review"]
    check(sealed["rangeBase"] == first, "T148: the delta round ranges from " + repr(sealed["rangeBase"]))
    check(sealed["objective"] == first + ".." + repaired, "T148: the delta round names " + repr(sealed["objective"]))
    check(
        [row["id"] for row in sealed["confirms"]] == ["M1"],
        "T148: the delta round confirms " + repr(sealed["confirms"]),
    )
    asked = sealed["confirms"][0]
    items = read_json(os.path.join(fixtures, "workflow-items-clean.json"))
    items["confirmations"] = [dict(asked, status="resolved", reason="the repair changed it")]
    work = delta_work(ctx, 1, items, first)
    status, output, error = change(ctx["run"], "review-record", "--work", work, request_id="V-4")
    check(status == 0, "T148: the delta review exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(
        document_of(ctx["run"])["state"] == "review-clean",
        "T148: the delta review left " + repr(document_of(ctx["run"])["state"]),
    )
    status, output, error = change(ctx["run"], "verify", request_id="W-1")
    check(status == 0, "T148: verify exited " + str(status) + ": " + repr(output) + " " + repr(error))
    check(document_of(ctx["run"])["state"] == "verified", "T148: verify left " + repr(document_of(ctx["run"])["state"]))
    remote = bare_remote(base, "repaired.git")
    git(ctx["repo"], "remote", "add", "origin", remote)
    git(ctx["repo"], "branch", "main", repaired)
    status, output, error = open_document_operation(ctx, push, "push.json", request_id="O-P")
    check(status == 0, "T148: the push could not open: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = decide(ctx, "O-P", allowing(base, "allow-push.json", operation_id="O-P"), request_id="O-Q")
    check(status == 0, "T148: the push could not decide: " + str(status) + " " + repr(output) + " " + repr(error))
    status, output, error = execute(ctx, request_id="O-R")
    check(status == 0, "T148: the push exited " + str(status) + ": " + repr(output) + " " + repr(error))
    status, output, error = call(ctx["run"], "pr-body")
    check(status == 0, "T148: pr-body exited " + str(status) + ": " + repr(output) + " " + repr(error))
    body = os.path.join(ctx["run"], "pr-body.md")
    check(os.path.isfile(body), "T148: pr-body wrote no body at " + body)
    text = read_bytes(body).decode("utf-8")
    check(
        "objective: " + first + ".." + repaired in text,
        "T148: the body carries no delta objective: " + text,
    )
    other = os.path.join(base, "other")
    shutil.copytree(ctx["run"], other)
    os.remove(os.path.join(other, "pr-body.md"))
    held = document_of(other)
    held["review"]["objective"] = ctx["head"] + ".." + repaired
    write_json(os.path.join(other, "run.json"), held)
    status, output, error = call(other, "pr-body")
    check(
        status == 2,
        "T148: the contradicting objective exited " + str(status) + ": " + repr(output) + " " + repr(error),
    )
    check(
        json.loads(output)["error"]["code"] == "STORE_INCONSISTENT",
        "T148: the contradicting objective carries " + repr(output),
    )
    check(
        not os.path.exists(os.path.join(other, "pr-body.md")),
        "T148: the contradicting objective wrote a body",
    )
    print("a repaired run walked verify and pr-body to the body of its delta review and refused a contradicting objective")
finally:
    shutil.rmtree(base, ignore_errors=True)
' "$ROOT" "$atelier_fix"

# --- summary ---
if [ -s "$nf_log" ]; then
  while IFS= read -r name; do
    echo "FAIL command not found: $name"
    failed=$((failed + 1))
  done < "$nf_log"
fi
rm -f "$nf_log"

if [ -n "$filter" ]; then
  echo "tests: $passed passed, $failed failed, $skipped skipped (filter: $filter)"
  if [ $((passed + failed)) -eq 0 ]; then
    echo "no case matched filter: $filter" >&2
    exit 1
  fi
else
  echo "tests: $passed passed, $failed failed"
fi
[ "$failed" -eq 0 ]

