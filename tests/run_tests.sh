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

expect "check_links accepts resolvable links" 0 python3 scripts/check_links.py --root "$FIX/links/valid"
expect "check_links rejects a dangling link" 1 python3 scripts/check_links.py --root "$FIX/links/invalid"
expect "check_links accepts this repository" 0 python3 scripts/check_links.py

expect "check_mirror accepts two mirrored prompts" 0 python3 scripts/check_mirror.py --en "$FIX/mirror/valid/PROMPT.md" --es "$FIX/mirror/valid/PROMPT.es.md"
expect "check_mirror rejects a drifted pair" 1 python3 scripts/check_mirror.py --en "$FIX/mirror/invalid/PROMPT.md" --es "$FIX/mirror/invalid/PROMPT.es.md"
expect "check_mirror accepts this repository" 0 python3 scripts/check_mirror.py

RC="$FIX/report-contract"
out="$(python3 scripts/check_report_contract.py --root "$RC/valid" 2>&1)"
status=$?
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -qF 'check_report_contract: ok (3 files)'; then
  pass "check_report_contract: accepts three identical blocks"
else
  fail "check_report_contract: accepts three identical blocks" "check_report_contract: accepts three identical blocks: exit $status"
fi
out="$(python3 scripts/check_report_contract.py --root "$RC/drift" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qF 'agents/coding/tests-reviewer/AGENT.md'; then
  pass "check_report_contract: rejects a one-character drift"
else
  fail "check_report_contract: rejects a one-character drift" "check_report_contract: rejects a one-character drift: exit $status"
fi
out="$(python3 scripts/check_report_contract.py --root "$RC/no-begin" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qF 'agents/coding/code-qa/AGENT.md'; then
  pass "check_report_contract: rejects a missing BEGIN"
else
  fail "check_report_contract: rejects a missing BEGIN" "check_report_contract: rejects a missing BEGIN: exit $status"
fi
expect "check_report_contract: rejects END before BEGIN" 1 python3 scripts/check_report_contract.py --root "$RC/reversed"
expect "check_report_contract: rejects a repeated BEGIN" 1 python3 scripts/check_report_contract.py --root "$RC/twice"
out="$(python3 scripts/check_report_contract.py 2>&1)"
status=$?
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -qF 'check_report_contract: ok (3 files)'; then
  pass "check_report_contract: accepts this repository"
else
  fail "check_report_contract: accepts this repository" "check_report_contract: accepts this repository: exit $status"
fi
expect "check_report_contract: a missing AGENT.md is an environment error" 2 python3 scripts/check_report_contract.py --root "$RC/missing-file"
tmp="$(mktemp -d)"
expect "check_report_contract: a root that is not a directory is an environment error" 2 python3 scripts/check_report_contract.py --root "$tmp/none"
rm -rf "$tmp"

# agents scale.
# The three reviewer agents rate by one Scale: each lane rubric names what reaches each severity.
# as_py <label> <python>: runs the snippet after the helpers below; an assertion that fails is the failure.
AS_PRE='
import re, sys
def read(p):
    return open(p, encoding="utf-8").read()
def para(text, start):
    i = text.index(start)
    j = text.find("\n\n", i)
    return text[i:j if j >= 0 else len(text)]
def bullet(text, start):
    i = text.index(start)
    m = re.search(r"\n\s*- |\n\n", text[i + 1:])
    return " ".join(text[i:i + 1 + m.start() if m else len(text)].split())
def section(text, heading):
    i = text.index("\n" + heading + "\n")
    m = re.search(r"\n## ", text[i + 1:])
    return text[i:i + 1 + m.start()] if m else text[i:]
CR = read("agents/coding/code-reviewer/AGENT.md")
QA = read("agents/coding/code-qa/AGENT.md")
QA_REFS = [read("agents/coding/code-qa/references/" + n) for n in ("findings-examples.md", "bad-findings-examples.md", "prescriptions-examples.md")]
'
as_py() {
  expect "$1" 0 python3 -c "$AS_PRE
$2"
}
as_py "agents scale: code-reviewer names the Naming clarity table row rates LOW" '
row = [l for l in CR.splitlines() if l.startswith("| Naming clarity |")]
assert len(row) == 1, row
cells = [c.strip() for c in row[0].strip().strip("|").split("|")]
assert cells[1:3] == ["LOW", "LOW"], cells'
as_py "agents scale: code-reviewer names the Naming clarity heading reads LOW" '
assert "\n### Naming clarity (LOW)\n" in CR'
as_py "agents scale: code-reviewer names the NIT bullet of Severity lacks naming" '
nit = para(section(CR, "## Severity"), "- **NIT**")
assert "naming" not in nit.lower(), nit'
as_py "agents scale: code-reviewer names the gate line keeps a Naming clarity LOW" '
gate = para(CR, "NITs (").replace("\n", " ")
assert "Naming," not in gate, gate
assert "Naming clarity LOW" in gate, gate'
as_py "agents scale: code-reviewer names the gate line says a LOW carries the full label set" '
gate = para(CR, "survive the gate").replace("\n", " ")
assert "full label set" in gate, gate
nits, low = gate.split(";", 1)
assert "Naming clarity LOW" in low, gate
assert "Section, Rule and Evidence" in nits, gate
assert "Section, Rule and Evidence" not in low, gate'

as_py "agents scale: code-reviewer high needs every input on a real path" '
high = bullet(section(CR, "## Severity"), "- **HIGH**")
assert "every input on a path real use takes" in high, high'
as_py "agents scale: code-qa high needs every input on the path" '
rubric = bullet(QA, "  - **HIGH**:")
assert "every input" in rubric, rubric
assert "non-default path now produces" not in rubric, rubric
quoting = [l for r in QA_REFS for l in r.splitlines() if "wrong output for a traced consumer" in l and "HIGH requires" in l]
assert quoting, "no references line quotes the HIGH clause"
assert all("every input" in l for l in quoting), quoting'
as_py "agents scale: code-reviewer red flags rate a race by the Scale" '
row = [l for l in CR.splitlines() if l.startswith("| Red Flags |") and l.count("|") >= 6]
assert len(row) == 1, row
cells = [c.strip() for c in row[0].strip().strip("|").split("|")]
assert cells[2] == "BLOCK, HIGH, MEDIUM", cells
flags = section(CR, "## Checklist")
for start in ("- Non-deterministic code", "- Hidden mutable shared state"):
    item = bullet(flags, start)
    assert "rated by the Scale" in item, item'
as_py "agents scale: tests-reviewer block is only a broken suite" '
TR = read("agents/coding/tests-reviewer/AGENT.md")
block = bullet(section(TR, "## Findings discipline"), "  - **BLOCK**:")
assert "stale reference" in block, block
assert "passes regardless of any mutation" not in block, block'
as_py "agents scale: tests-reviewer test form findings are LOW" '
TR = read("agents/coding/tests-reviewer/AGENT.md")
rubric = section(TR, "## Findings discipline")
low = bullet(rubric, "  - **LOW**:")
nit = bullet(rubric, "  - **NIT**:")
for word in ("implementation-coupled", "named for HOW", "failure message"):
    assert word in low, low
assert "failure message" not in nit, nit'
as_py "agents scale: tests-reviewer references rate a vacuous test HIGH and a vague failure message LOW" '
refs = "agents/coding/tests-reviewer/references/"
muts = [l for l in read(refs + "mutations.md").splitlines() if "claims to cover" in l or "false claim of coverage" in l]
assert muts, "no mutations.md line states the vacuous test claim"
assert all("BLOCK" not in l for l in muts), muts
msg = [l for l in read(refs + "doctrine.md").splitlines() if "does not localize the defect" in l]
assert msg, "no doctrine.md line names the failure message"
assert all("LOW" in l and "NIT" not in l for l in msg), msg
suite = [l for l in read(refs + "suite.md").splitlines() if "that reference resolves at" in l]
assert suite, "no suite.md line states the broken suite finding"
assert all("BLOCK" in l for l in suite), suite'
as_py "agents scale: tests-reviewer references agree with the rubric" '
import re
refs = "agents/coding/tests-reviewer/references/"
ex = " ".join(read(refs + "findings-examples.md").split())
assert not re.search(r"BLOCK[^.]*claims to cover", ex), "findings-examples.md rates the vacuous test BLOCK"
dup = [l for l in read(refs + "findings-examples.md").splitlines() if "the setup repeats" in l]
assert dup, "no findings-examples.md line holds the rejected duplication example"
assert all("[MEDIUM]" not in l for l in dup), dup
mut = " ".join(read(refs + "mutations.md").split())
skipped = mut[mut.index("**Skipped**"):mut.index("Two near misses")]
assert "path real use takes" in skipped, skipped'

expect "check_overlap reports a high overlap" 1 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/high.json" skills/demo/demo-a/SKILL.md
expect "check_overlap accepts distinct artifacts" 0 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/none.json" skills/demo/demo-a/SKILL.md

out="$(python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/with-cost.json" skills/demo/demo-a/SKILL.md)"
if printf '%s\n' "$out" | grep -q '^check_overlap: cost '; then
  pass "check_overlap prints the cost block"
else
  fail "check_overlap prints the cost block" "check_overlap did not print the cost block"
fi
expect "check_overlap reads an exact tie as high" 1 python3 scripts/check_overlap.py --root "$FIX/overlap/tree" --response-file "$FIX/overlap/tie.json" skills/demo/demo-a/SKILL.md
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
# the confidence block contradicts nothing because it is never read.
out="$(python3 scripts/audit_findings.py --response-file "$af/unsummed.json" "$af/report.json" 2>&1)"
status=$?
ok=1
[ "$status" -eq 0 ] || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: agents/coding/code-qa/AGENT.md F1 valid valid 0.3000 invalid 0.2000 uncertain 0.1000' || ok=0
printf '%s\n' "$out" | grep -qxF -- 'audit_findings: 3 valid, 0 invalid, 0 uncertain' || ok=0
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
pr_report "pablo-code-review parse code-qa: one record per finding, gap, question and note" \
  "$([ "$status" -eq 0 ] && [ "$keys" = "qa.F1,qa.F2,qa.F3,qa.C1,qa.C3,qa.Q1,qa.Q2,qa.N1" ] && echo 1 || echo 0)" \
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
pr_qa_rejects "a missing mandatory label is rejected" "lacks Evidence" valid.md \
  't = "".join(line for line in t.splitlines(True) if not line.startswith("   Evidence: src/order.ts"))'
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
  "$([ "$status" -eq 0 ] && [ "$dotted_line" = '- src/order.ts:10: PARTIAL (checkout with a discount code is tested, the discount above the subtotal is not).' ] && [ "$got" = 'qa.F1,qa.F2,qa.F3,qa.C1,qa.C3,qa.Q1,qa.Q2,qa.N1 | checkout with a discount code is tested, the discount above the subtotal is not' ] && echo 1 || echo 0)" \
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
pr_qa_rejects "a declined reply followed by a line is rejected" "the first line is" diff-unavailable.md \
  't = t + "one more line\n"'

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

# pr_qa_is <label> <fixture> <key> <record field> <expected JSON> <python edit of the text t>: the edited report parses and the record field equals <expected>.
pr_qa_is() {
  local label="$1" fixture="$2" key="$3" field="$4" expected="$5" edit="$6" file out status got
  want "pablo-code-review parse code-qa: $label" || return 0
  file="$pr_parse_root/variant.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_qa/$fixture" "$file" "$edit"
  out="$(python3 "$code_review" parse --agent code-qa "$file" 2>"$pr_parse_root/stderr")"
  status=$?
  printf '%s\n' "$out" > "$pr_parse_root/variant.json"
  got="$(pr_record "$pr_parse_root/variant.json" "$key" "$field")"
  pr_report "pablo-code-review parse code-qa: $label" \
    "$([ "$status" -eq 0 ] && [ "$got" = "$expected" ] && echo 1 || echo 0)" \
    "exit $status, got '$got', stderr $(cat "$pr_parse_root/stderr")"
}

pr_report "pablo-code-review parse code-qa: a finding's ref is its ID" \
  "$([ "$(pr_record "$pr_parse_root/valid.json" qa.F2 ref)" = '"F2"' ] && [ "$(pr_record "$pr_parse_root/valid.json" qa.Q1 ref)" = '"Q1"' ] && echo 1 || echo 0)" \
  "refs '$(pr_record "$pr_parse_root/valid.json" qa.F2 ref)' '$(pr_record "$pr_parse_root/valid.json" qa.Q1 ref)'"

got="$(python3 -c 'import json, sys
record = [r for r in json.load(open(sys.argv[1]))["records"] if r["key"] == "qa.F1"][0]
print(",".join(label for label, _ in record["fields"]))' "$pr_parse_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: the finding labels are Failure scenario, Evidence, Lens and Fix" \
  "$([ "$got" = 'Failure scenario,Evidence,Lens,Fix' ] && echo 1 || echo 0)" \
  "got '$got'"

pr_qa_rejects "a HIGH finding closed with the verdict BLOCK is rejected" "the verdict is BLOCK with a BLOCK finding, NEEDS WORK with a HIGH finding, a HIGH entry or a [GATING] question, PASS otherwise" valid.md \
  't = t.replace("[BLOCK]", "[HIGH]")'
pr_qa_is "a HIGH finding closed with NEEDS WORK is accepted" valid.md qa.F1 severity '"HIGH"' \
  't = t.replace("[BLOCK]", "[HIGH]").replace("- [GATING] (no file)", "- (no file)").replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK")'
pr_qa_rejects "a [GATING] question beside MEDIUM findings and the verdict PASS is rejected" "the verdict is BLOCK with a BLOCK finding" valid.md \
  't = t.replace("[BLOCK]", "[MEDIUM]").replace("### Verdict: BLOCK", "### Verdict: PASS")'
pr_qa_rejects "NEEDS WORK with no HIGH finding and no [GATING] question is rejected" "the verdict is BLOCK with a BLOCK finding" valid-empty.md \
  't = t.replace("### Verdict: PASS", "### Verdict: NEEDS WORK")'
pr_qa_is "a [GATING] question closed with NEEDS WORK is accepted and marked" valid-empty.md qa.Q1 fields '[["Gating", "yes"]]' \
  't = t.replace("- (none)", "- [GATING] (no file) - Is the rule in the ticket? - ask the owner").replace("### Verdict: PASS", "### Verdict: NEEDS WORK")'
pr_qa_rejects "a BLOCK finding without Fix is rejected" "finding 1 lacks Fix" valid.md \
  't = "".join(line for line in t.splitlines(True) if not line.startswith("   Fix: deterministic check"))'
got="$(python3 -c 'import json, sys
record = [r for r in json.load(open(sys.argv[1]))["records"] if r["key"] == "qa.F3"][0]
print(record["severity"], ",".join(label for label, _ in record["fields"]))' "$pr_parse_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: a LOW finding without Fix parses" \
  "$([ "$got" = 'LOW Failure scenario,Evidence,Lens' ] && echo 1 || echo 0)" \
  "got '$got'"
pr_qa_rejects "a finding without Evidence is rejected" "finding 3 lacks Evidence" valid.md \
  't = "".join(line for line in t.splitlines(True) if not line.startswith("   Evidence: src/pay.ts:31-33"))'
pr_qa_rejects "a Fix outside the four branches is rejected" "Fix is" valid.md \
  't = t.replace("Fix: API change - charge", "Fix: rewrite it - charge")'
pr_qa_rejects "a NIT before a LOW is out of order" "findings run from the most severe to the least" valid.md \
  't = t.replace("2. [BLOCK]", "2. [NIT]")'
pr_qa_rejects "the verdict NEEDS CLARIFICATION is rejected" "the verdict line is" valid.md \
  't = t.replace("### Verdict: BLOCK", "### Verdict: NEEDS CLARIFICATION")'
pr_qa_rejects "the heading Open Questions / Doubts is rejected" "expected the heading \`### Open Questions\`" valid.md \
  't = t.replace("### Open Questions", "### Open Questions / Doubts")'
pr_qa_rejects "the label Premises is rejected" "finding 1 lacks Evidence" valid.md \
  't = t.replace("   Evidence: src/order.ts", "   Premises: src/order.ts")'

declined="$pr_qa/no-changes.md"
out="$(python3 "$code_review" parse --agent code-qa "$declined" 2>"$pr_parse_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse code-qa: No changes to review. is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = no_changes ] && [ "$(cat "$pr_parse_root/stderr")" = "code-review: code-qa did not review: No changes to review." ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_parse_root/stderr")"
pr_qa_rejects "No diff to review. is no declined line" "the first line is" no-changes.md \
  't = "No diff to review.\n"'

pr_qa_is "a note under the verdict becomes one FYI record" valid.md qa.N1 title '"Residual risk: src/new-util.ts is NOT COVERED."' \
  't = t'
pr_qa_is "a note continues on an indented line" valid.md qa.N1 title '"Residual risk: src/new-util.ts is NOT COVERED. Nothing else."' \
  't = t.replace("NOT COVERED.\n", "NOT COVERED.\n  Nothing else.\n")'
pr_qa_rejects "a note without its bullet is rejected" "a note under the verdict is" valid.md \
  't = t.replace("- Residual risk:", "Residual risk:")'

rm -rf "$pr_parse_root"

# pablo-code-review parse: the code-reviewer report.
pr_cr="$FIX/pablo-code-review/reports/code-reviewer"
pr_cr_root="$(cd "$(mktemp -d)" && pwd -P)"

out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr/valid.md" 2>"$pr_cr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_cr_root/valid.json"
got="$(python3 -c 'import json, sys; doc = json.load(sys.stdin); print(doc["verdict"] + " " + ",".join(r["key"] for r in doc["records"]))' < "$pr_cr_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse code-reviewer: one record per finding and note" \
  "$([ "$status" -eq 0 ] && [ "$got" = "NEEDS WORK cr.F1,cr.F2,cr.F3,cr.F4,cr.N1,cr.N2,cr.N3,cr.N4" ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_cr_root/stderr")"

got="$(python3 -c 'import json, sys; print(",".join(r["severity"] for r in json.load(sys.stdin)["records"]))' < "$pr_cr_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse code-reviewer: severities map one to one, a note is an FYI" \
  "$([ "$got" = "HIGH,HIGH,LOW,NIT,FYI,FYI,FYI,FYI" ] && echo 1 || echo 0)" \
  "severities '$got'"

got="$(pr_record "$pr_cr_root/valid.json" cr.F3 title)"
pr_report "pablo-code-review parse code-reviewer: a pipe in a summary stays in the title" \
  "$([ "$got" = '"Branch a | b can be one lookup"' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(for key in cr.F1 cr.F3 cr.N1; do pr_record "$pr_cr_root/valid.json" "$key" locations; done | tr '\n' ' ')"
want='[{"end": 7, "path": "src/other.ts", "start": 7}] [{"end": 18, "path": "src/order.ts", "start": 15}] [] '
pr_report "pablo-code-review parse code-reviewer: the Location forms parse and a note has none" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" \
  "got '$got'"

# pr_cr_is <label> <key> <record field> <expected JSON> <python edit of the text t>: the edited valid.md parses and the record field equals <expected>.
pr_cr_is() {
  local label="$1" key="$2" field="$3" expected="$4" edit="$5" file out status got
  want "pablo-code-review parse code-reviewer: $label" || return 0
  file="$pr_cr_root/variant.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_cr/valid.md" "$file" "$edit"
  out="$(python3 "$code_review" parse --agent code-reviewer "$file" 2>"$pr_cr_root/stderr")"
  status=$?
  printf '%s\n' "$out" > "$pr_cr_root/variant.json"
  got="$(pr_record "$pr_cr_root/variant.json" "$key" "$field")"
  pr_report "pablo-code-review parse code-reviewer: $label" \
    "$([ "$status" -eq 0 ] && [ "$got" = "$expected" ] && echo 1 || echo 0)" \
    "exit $status, got '$got', stderr $(cat "$pr_cr_root/stderr")"
}

pr_cr_is "a location that is a path alone parses" cr.F4 locations '[{"end": null, "path": "src/new-util.ts", "start": null}]' \
  't = t.replace("[NIT] src/new-util.ts:3:", "[NIT] src/new-util.ts:")'
pr_cr_is "a [GATING] open question carries Gating yes" cr.Q1 fields '[["Gating", "yes"]]' \
  't = t.replace("- (none)", "- [GATING] (no file) - Is the currency parameter dropped on purpose? - ask the author of src/other.ts")'
pr_cr_is "an open question without [GATING] carries no field and is a QUESTION" cr.Q1 severity '"QUESTION"' \
  't = t.replace("- (none)", "- src/other.ts:7 - Is the currency parameter dropped on purpose? - ask the author")'
pr_cr_is "a NIT needs only Section, Rule and Evidence" cr.F4 fields '[["Section", "Naming clarity"], ["Rule", "Naming clarity, vague name"], ["Evidence", "`const tmp = Math.round(x * 100);` at src/new-util.ts:3, read in this run"]]' \
  't = t'
pr_cr_is "a BLOCK in Red Flags parses and closes with the verdict BLOCK" cr.F1 severity '"BLOCK"' \
  't = t.replace("1. [HIGH] src/other.ts:7:", "1. [BLOCK] src/other.ts:7:").replace("   Section: Design & Functionality\n", "   Section: Red Flags\n").replace("### Verdict: NEEDS WORK", "### Verdict: BLOCK")'
pr_cr_is "a MEDIUM with a three-word Fix parses" cr.F3 severity '"MEDIUM"' \
  't = t.replace("3. [LOW]", "3. [MEDIUM]")'

for entry in \
  "invalid-verdict.md|the verdict is BLOCK with a BLOCK finding, NEEDS WORK with a HIGH finding, a HIGH entry or a [GATING] question, PASS otherwise" \
  "invalid-missing-label.md|finding 2 lacks Trigger" \
  "invalid-coverage-missing.md|the Check table holds the 14 checklist sections, in order" \
  "invalid-coverage-state.md|a Check state is" \
  "invalid-file-state.md|a File state is" \
  "invalid-section-tier.md|the severity NIT does not print under Config vs Code" \
  "invalid-section-tag.md|the tag FP does not belong to Complexity" \
  "invalid-section-order.md|findings of one severity run in checklist order" \
  "invalid-short-fix.md|the Fix of a MEDIUM or LOW finding names the replacement in at least three words" \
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

out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr/invalid-missing-label.md" 2>&1)"
pr_report "pablo-code-review parse code-reviewer: a HIGH without Trigger is rejected at its header line" \
  "$([[ "$out" == "code-review: $pr_cr/invalid-missing-label.md:13: finding 2 lacks Trigger"* ]] && echo 1 || echo 0)" \
  "output '$out'"

for entry in "valid-coverage-skipped.md|8" "valid-tab-continuation.md|8" "valid-empty.md|0"; do
  pr_file="${entry%%|*}"
  pr_want="${entry#*|}"
  out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr/$pr_file" 2>&1)"
  status=$?
  got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(len(json.load(sys.stdin)["records"]))' 2>/dev/null)"
  pr_report "pablo-code-review parse code-reviewer: $pr_file parses" \
    "$([ "$status" -eq 0 ] && [ "$got" = "$pr_want" ] && echo 1 || echo 0)" \
    "exit $status, records '$got', output '$(printf '%s' "$out" | head -2)'"
done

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
tags = re.search(r"principle\s+tag\s+in\s+its\s+`Tag`\s+label\s+when\s+its\s+section\s+or\s+item\s+has\s+one:\s+(.+?)\.", text, re.S)
tags = tuple(re.findall(r"`([A-Za-z]+)`", tags.group(1))) if tags else ()
output = text[text.index("\n## Output format"):text.index("\n## Hard limits")]
template = output[output.index("```"):output.index("```", output.index("```") + 3)]
ordered = tuple(re.findall(r"^   ([A-Z][a-z]+):", template[template.index("1. ["):template.index("2. [")], re.M))
rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in text[text.index("| Section | Default"):text.index("\n\n", text.index("| Section | Default"))].split("\n")[2:]]
severities = lambda cell: tuple(word.strip() for word in cell.split(","))
blocks = tuple(row[0] for row in rows if "BLOCK" in severities(row[2]))
nits = tuple(row[0] for row in rows if "NIT" in severities(row[2]))
same = (tags == report_parsers.TAGS and ordered == report_parsers.CR_LABELS and blocks == report_parsers.BLOCK_SECTIONS
        and nits == tuple(name for name in report_parsers.NIT_SECTIONS if name != "Naming clarity") and tuple(row[0] for row in rows) == report_parsers.SECTIONS)
print("same" if same else f"differ tags {tags} labels {ordered} blocks {blocks} nits {nits} against {report_parsers.TAGS} {report_parsers.CR_LABELS} {report_parsers.BLOCK_SECTIONS} {report_parsers.NIT_SECTIONS}")
PY
)"
pr_report "pablo-code-review parse code-reviewer: parser tags, labels and the BLOCK and NIT sections match the prompt" \
  "$([ "$got" = same ] && echo 1 || echo 0)" \
  "$got"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$ROOT/agents/coding/code-reviewer/AGENT.md" <<'PY' 2>&1
import re, sys
sys.path.insert(0, sys.argv[1])
import report_parsers
text = open(sys.argv[2], encoding="utf-8").read()
tags_by_section = {}
for line in text[text.index("## Checklist"):text.index("## Final verification pass")].split("\n"):
    cells = [cell.strip() for cell in line.strip("|").split("|")]
    if line.startswith("| ") and len(cells) == 5 and cells[0] in report_parsers.SECTIONS:
        tags_by_section[cells[0]] = cells[3]
default_tag = {name: (tag if tag != "none" else None) for name, tag in tags_by_section.items()}
wrong = [name for name, tag in default_tag.items() if tag and tag not in report_parsers.SECTION_TAGS[name]]
print("same" if not wrong and len(default_tag) == 14 else f"differ {wrong} {len(default_tag)}")
PY
)"
pr_report "pablo-code-review parse code-reviewer: the default tag of each section is one the parser allows for it" \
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
    "1. [HIGH] src/a.ts:5: The map key has no value equality",
    "   Section: Data Shape",
    "   Rule: Data Shape, lookup",
    "   Evidence: `m[key]` at src/a.ts:5, read in this run",
    "   Trigger: a lookup on a copied key",
    "   Impact: the lookup silently misses",
    "   Fix: give the key value equality",
    "   Gate: none",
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
    "### Open Questions",
    "- (none)",
    "",
    "### Verdict: NEEDS WORK",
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

pr_cr_rejects "a BLOCK outside Red Flags is rejected" "the severity BLOCK does not print under Design & Functionality" \
  't = t.replace("1. [HIGH] src/other.ts:7:", "1. [BLOCK] src/other.ts:7:").replace("### Verdict: NEEDS WORK", "### Verdict: BLOCK")'
pr_cr_rejects "a NIT outside the four NIT sections is rejected" "the severity NIT does not print under Complexity" \
  't = t.replace("   Section: Naming clarity\n", "   Section: Complexity\n")'
pr_cr_rejects "a Tag the section does not carry is rejected" "the tag FP does not belong to Complexity" \
  't = t.replace("   Tag: KISS", "   Tag: FP")'
pr_cr_rejects "a Tag outside the seven principle tags is rejected" "the tag is one of" \
  't = t.replace("   Tag: KISS", "   Tag: WET")'
pr_cr_rejects "an unknown Section is rejected" "the section is one of the 14" \
  't = t.replace("   Section: Naming clarity", "   Section: Naming")'
pr_cr_rejects "a NIT without Rule is rejected" "finding 4 lacks Rule" \
  't = t.replace("   Rule: Naming clarity, vague name\n", "")'
pr_cr_rejects "a LOW without Impact is rejected" "finding 3 lacks Impact" \
  't = t.replace("   Impact: the next reader traces two branches for one decision\n", "")'
pr_cr_rejects "a HIGH without Fix is rejected" "finding 1 lacks Fix" \
  't = t.replace("   Fix: keep the currency parameter on total or update the caller at src/checkout.ts:41\n", "")'
pr_cr_rejects "a Fix of three words is the floor and two words are rejected on a MEDIUM" "at least three words" \
  't = t.replace("3. [LOW]", "3. [MEDIUM]").replace("Fix: replace the two ifs with `const rate = rates[kind] ?? 0;`", "Fix: use lookup")'
pr_cr_rejects "the old index table is rejected" "a finding header is" \
  't = t.replace("### Findings\n", "### Findings\n\n| ID | Tier | Tag | Section | Location | Rule | Summary |\n|---|---|---|---|---|---|---|\n", 1)'
pr_cr_rejects "the old tier name Major is rejected" "a finding header is" \
  't = t.replace("1. [HIGH]", "1. [Major]")'
pr_cr_rejects "the old READY verdict with counts is rejected" "the verdict line is" \
  't = t.replace("### Verdict: NEEDS WORK", "### Verdict: READY (0 blockers, 0 major, 0 minor, 0 nits, 0 questions)")'
pr_cr_rejects "counts after a valid verdict token are rejected" "the verdict line is" \
  't = t.replace("### Verdict: NEEDS WORK", "### Verdict: NEEDS WORK (2 HIGH)")'
pr_cr_rejects "the line No findings is rejected" "a finding header is" \
  't = t.replace("1. [HIGH]", "No findings.\n1. [HIGH]", 1)'
pr_cr_rejects "a missing Open Questions section is rejected" "expected the heading \`### Open Questions\`" \
  't = t.replace("### Open Questions\n- (none)\n\n", "")'
pr_cr_rejects "a [GATING] question beside a verdict PASS is rejected" "the verdict is BLOCK with a BLOCK finding" \
  't = t.replace("- (none)", "- [GATING] (no file) - Is the drop intended? - ask the author").replace("2. [HIGH]", "2. [MEDIUM]").replace("1. [HIGH]", "1. [MEDIUM]").replace("### Verdict: NEEDS WORK", "### Verdict: PASS")'
pr_cr_rejects "a trailing Data line without its bullet is rejected" "a note under the verdict is" \
  't = t.replace("- Data: package", "Data: package")'
pr_cr_rejects "a copied instruction line between findings is rejected" "a finding header is" \
  't = t.replace("2. [HIGH]", "One finding per root cause.\n2. [HIGH]", 1)'
pr_cr_rejects "findings numbered other than 1..n are rejected" "numbered 1..n" \
  't = t.replace("2. [HIGH]", "3. [HIGH]")'
pr_cr_rejects "findings out of severity order are rejected" "findings run from the most severe to the least" \
  't = t.replace("1. [HIGH]", "1. [LOW]")'
pr_cr_rejects "a missing diff header line is rejected" "header holds one" \
  't = t.replace("diff: handed-in: /work/diff.patch\n", "")'

printf 'DIFF_UNAVAILABLE: git diff exited 128\n' > "$pr_cr_root/unavailable.md"
out="$(python3 "$code_review" parse --agent code-reviewer "$pr_cr_root/unavailable.md" 2>"$pr_cr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse code-reviewer: DIFF_UNAVAILABLE is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = diff_unavailable ] && [ "$(cat "$pr_cr_root/stderr")" = "code-review: code-reviewer did not review: DIFF_UNAVAILABLE: git diff exited 128" ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_cr_root/stderr")"

pr_field_is code-reviewer "$pr_cr/valid.md" "$pr_cr_root" "a label with its text on the next lines joins them" cr.F1 Evidence \
  '`export function total(items)` at src/other.ts:7, read in this run' \
  't = t.replace("   Evidence: `export function total(items)` at src/other.ts:7,", "   Evidence:\n     `export function total(items)`\n     at src/other.ts:7,")'

pr_cr_rejects "a label with no text and no continuation line is rejected" "the label Impact has no text" \
  't = t.replace("   Impact: every checkout call receives a total in the wrong currency\n", "   Impact:\n")'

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
f1_want='[["Evidence", "`assertNotNull(total)` at tests/pricing/QuoteTotalTest.kt:52, read in this run"], ["Mutation", "none exists: swapping the multiplicands at src/pricing/QuoteTotal.kt:40 leaves a non-null total"], ["Fix", "assert the total of the worked example in the specification."]]'
ok=1
[ "$status" -eq 0 ] || ok=0
[ "$keys" = "tr.F1,tr.F2,tr.G1,tr.T1,tr.N1" ] || ok=0
[ "$verdict" = BLOCK ] || ok=0
[ "$f1_tier" = '"BLOCK"' ] || ok=0
[ "$f1_fields" = "$f1_want" ] || ok=0
[ "$g1_severity" = '"GAP"' ] || ok=0
[ "$g1_tier" = '[["Tier", "HIGH"]]' ] || ok=0
[ "$t1_title" = '"retriesOnceAfterTimeout (MUTABLE)"' ] || ok=0
pr_report "pablo-code-review parse tests-reviewer: one record per finding, gap, test row and note" \
  "$ok" \
  "exit $status, keys '$keys', verdict '$verdict', tr.F1 '$f1_tier' '$f1_fields', tr.G1 '$g1_severity' '$g1_tier', tr.T1 '$t1_title', stderr $(cat "$pr_tr_root/stderr")"

out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr/valid-gaps-only.md" 2>"$pr_tr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_tr_root/gaps.json"
got="$(python3 -c 'import json, sys
doc = json.load(sys.stdin)
print(doc["status"], doc["verdict"], ",".join(r["key"] for r in doc["records"]))' < "$pr_tr_root/gaps.json" 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: a gaps-only report holds no finding and no test row, only the gap and its note" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'reviewed NEEDS WORK tr.G1,tr.N1' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_tr_root/stderr")"

python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_tr/valid.md" "$pr_tr_root/medium.md" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44").replace("### Verdict: BLOCK", "### Verdict: PASS")'
out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr_root/medium.md" 2>"$pr_tr_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_tr_root/medium.json"
got="$(pr_field "$pr_tr_root/medium.json" verdict)"
keys="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(sys.stdin)["records"]))' < "$pr_tr_root/medium.json" 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: MEDIUM findings and a MEDIUM gap are PASS" \
  "$([ "$status" -eq 0 ] && [ "$got" = PASS ] && [ "$keys" = "tr.F1,tr.F2,tr.G1,tr.T1,tr.N1" ] && echo 1 || echo 0)" \
  "exit $status, verdict '$got', keys '$keys', stderr $(cat "$pr_tr_root/stderr")"

out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_tr/no-changes.md" 2>"$pr_tr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: No changes to review. is a declined review" \
  "$([ "$status" -eq 4 ] && [ "$got" = no_changes ] && [ "$(cat "$pr_tr_root/stderr")" = 'code-review: tests-reviewer did not review: No changes to review.' ] && echo 1 || echo 0)" \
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

diff_rule='the header holds one `diff: handed-in: <source>` or `diff: derived: <source>` line'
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
  "$([ "$status" -eq 1 ] && [ "$out" = "code-review: $mutation_line:9: $mutation_rule" ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

two_rules="$(pr_tr_variant row-two-rules 't = t.replace("| 1 | tests/pay/RetryTest.kt:48", "| 2 | tests/pay/RetryTest.kt:48").replace("| MUTABLE |", "| MAGNIFICENT |")')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$two_rules" 2>&1)"
status=$?
want_two="$(printf 'code-review: %s:19: test rows are numbered 1..n, this one should be 1\n19: the Verdict cell is exactly one of MUTABLE, STERILE, SKIPPED' "$two_rules")"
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

# pr_tr_is <label> <key> <record field> <expected JSON> <python edit of the text t>: the edited valid.md parses and the record field equals <expected>.
pr_tr_is() {
  local label="$1" key="$2" field="$3" expected="$4" edit="$5" file out status got
  want "pablo-code-review parse tests-reviewer: $label" || return 0
  file="$pr_tr_root/variant-is.md"
  python3 -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); exec(sys.argv[3]); open(sys.argv[2], "w", encoding="utf-8").write(t)' "$pr_tr/valid.md" "$file" "$edit"
  out="$(python3 "$code_review" parse --agent tests-reviewer "$file" 2>"$pr_tr_root/stderr")"
  status=$?
  printf '%s\n' "$out" > "$pr_tr_root/variant-is.json"
  got="$(pr_record "$pr_tr_root/variant-is.json" "$key" "$field")"
  pr_report "pablo-code-review parse tests-reviewer: $label" \
    "$([ "$status" -eq 0 ] && [ "$got" = "$expected" ] && echo 1 || echo 0)" \
    "exit $status, got '$got', stderr $(cat "$pr_tr_root/stderr")"
}

# Line 8 is Evidence, 9 Mutation and 10 Fix of finding 1; the permutation below puts Fix first.
pr_tr_rejects "labels out of order, Evidence after Fix, are rejected at the Evidence line" 9 "in the order Evidence, Mutation, Fix" \
  'L = t.split("\n"); L[7], L[8], L[9] = L[9], L[7], L[8]; t = "\n".join(L)'
pr_tr_rejects "findings numbered 1. and 3. are rejected naming the numbering rule" 11 "findings are numbered 1..n, this one should be 2" \
  't = t.replace("2. [MEDIUM]", "3. [MEDIUM]")'
pr_tr_rejects "findings out of severity order, MEDIUM before BLOCK, are rejected" 11 "findings run from the most severe to the least" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("2. [MEDIUM]", "2. [BLOCK]")'
pr_tr_rejects "a Mutation value that is neither none exists nor a location is reported at that Mutation line" 13 'a Mutation value is `none exists: <why every candidate fails>`' \
  't = t.replace("Mutation: src/pay/Retry.kt:31:", "Mutation:")'
verdict_rule='the verdict is BLOCK with a BLOCK finding, NEEDS WORK with a HIGH finding, a HIGH entry or a [GATING] question, PASS otherwise'
verdict_line='the verdict line is `### Verdict: PASS`, `### Verdict: NEEDS WORK` or `### Verdict: BLOCK`'
pr_tr_rejects "PASS beside a BLOCK finding is rejected naming the verdict rule" 27 "$verdict_rule" \
  't = t.replace("### Verdict: BLOCK", "### Verdict: PASS")'
pr_tr_rejects "BLOCK with no BLOCK finding is rejected naming the verdict rule" 27 "$verdict_rule" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]")'
pr_tr_rejects "a HIGH gap beside MEDIUM findings and the verdict PASS is rejected" 27 "$verdict_rule" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("### Verdict: BLOCK", "### Verdict: PASS")'
pr_tr_is "a HIGH gap beside MEDIUM findings and the verdict NEEDS WORK is accepted" tr.F1 severity '"MEDIUM"' \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK")'
pr_tr_rejects "NEEDS WORK with no HIGH finding, no HIGH gap and no [GATING] question is rejected" 27 "$verdict_rule" \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44").replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK")'
pr_tr_is "a [GATING] question beside MEDIUM entries and the verdict NEEDS WORK is accepted" tr.Q1 fields '[["Gating", "yes"]]' \
  't = t.replace("1. [BLOCK]", "1. [MEDIUM]").replace("- [HIGH] src/pay/Retry.kt:44", "- [MEDIUM] src/pay/Retry.kt:44").replace("- (none)", "- [GATING] (no file) - Is the retry cap in the ticket? - ask the owner").replace("### Verdict: BLOCK", "### Verdict: NEEDS WORK")'
pr_tr_rejects "a NEEDS CLARIFICATION verdict token is rejected" 27 "$verdict_line" \
  't = t.replace("### Verdict: BLOCK", "### Verdict: NEEDS CLARIFICATION")'
pr_tr_rejects "an UNSOUND verdict token is rejected" 27 "$verdict_line" \
  't = t.replace("### Verdict: BLOCK", "### Verdict: UNSOUND")'
pr_tr_rejects "a SOUND verdict token is rejected" 27 "$verdict_line" \
  't = t.replace("### Verdict: BLOCK", "### Verdict: SOUND")'
pr_tr_is "a NIT finding parses" tr.F2 severity '"NIT"' \
  't = t.replace("2. [MEDIUM]", "2. [NIT]")'
pr_tr_rejects "Tests before Findings is rejected" 6 'expected the heading `### Findings`' \
  'L = t.split("\n"); L[5:20] = L[15:20] + L[5:15]; t = "\n".join(L)'
pr_tr_rejects "the label Remedy is rejected" 7 "finding 1 lacks Fix" \
  't = t.replace("   Fix: assert the total", "   Remedy: assert the total")'
pr_tr_rejects "a finding without Mutation is rejected" 11 "finding 2 lacks Mutation" \
  't = "".join(line for line in t.splitlines(True) if not line.startswith("   Mutation: src/pay/Retry.kt:31"))'
pr_tr_rejects "a finding without Fix is rejected even below HIGH" 11 "finding 2 lacks Fix" \
  't = "".join(line for line in t.splitlines(True) if not line.startswith("   Fix: count the calls"))'
pr_tr_rejects "Open Questions is required" 24 'expected the heading `### Open Questions`' \
  'L = t.split("\n"); del L[23:26]; t = "\n".join(L)'
pr_tr_rejects "the heading Findings (most severe first) is rejected" 6 'expected the heading `### Findings`' \
  't = t.replace("### Findings", "### Findings (most severe first)")'

suite_none="$(pr_tr_variant suite-none 't = t.replace("suite: run: npm test (exit 1, 12s)\nred: 2 tests failing; unattributed: no stale reference found", "suite: none found (searched: package.json, pom.xml)")')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$suite_none" 2>"$pr_tr_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; doc = json.load(sys.stdin); print(doc["status"], doc["verdict"], ",".join(r["key"] for r in doc["records"]))' 2>/dev/null)"
pr_report "pablo-code-review parse tests-reviewer: the suite form none found (searched: ...) parses" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'reviewed BLOCK tr.F1,tr.F2,tr.G1,tr.T1,tr.N1' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_tr_root/stderr")"

red_rule='a `red:` line prints only after a suite run whose exit code is not 0'
pr_tr_rejects "a red line beside a suite that exited 0 is rejected" 4 "$red_rule" \
  't = t.replace("suite: run: npm test (exit 1, 12s)", "suite: run: npm test (exit 0, 12s)")'
pr_tr_rejects "a red line with no run suite is rejected" 4 "$red_rule" \
  't = t.replace("suite: run: npm test (exit 1, 12s)", "suite: none found (searched: package.json)")'
pr_tr_rejects "a second red line is reported at that line" 5 'the header holds at most one `red:` line' \
  't = t.replace("red: 2 tests failing", "red: 1 test failing; unattributed: no stale reference found\nred: 2 tests failing")'
pr_tr_rejects "a Tests row whose Verdict cell is IGNORED is rejected naming the three tokens" 19 "the Verdict cell is exactly one of MUTABLE, STERILE, SKIPPED" \
  't = t.replace("| MUTABLE |", "| IGNORED |")'

three_rules="$(pr_tr_variant rules-three-sections 'L = t.split("\n"); L[7], L[8], L[9] = L[9], L[7], L[8]; L[18] = L[18].replace("| MUTABLE |", "| IGNORED |"); L[21] = L[21].replace(" (branch)", ""); t = "\n".join(L)')"
out="$(python3 "$code_review" parse --agent tests-reviewer "$three_rules" 2>&1)"
status=$?
want_three="$(printf 'code-review: %s:9: %s\n22: %s\n19: %s' "$three_rules" \
  'the labels come once each, in the order Evidence, Mutation, Fix' \
  'a gap is `- [HIGH|MEDIUM] <path>:<lines>: <input> → <outcome> (<branch|boundary>)`, or `- (no gaps)` alone' \
  'the Verdict cell is exactly one of MUTABLE, STERILE, SKIPPED')"
pr_report "pablo-code-review parse tests-reviewer: rules broken in three sections yield one stderr line per violation" \
  "$([ "$status" -eq 1 ] && [ "$out" = "$want_three" ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_tr_rejects "a title that is not the Tests Review heading is rejected" 1 'the first line is `## Tests Review: <context>`' \
  't = t.replace("## Tests Review: feature/pay-totals", "# Tests Review: feature/pay-totals")'
pr_tr_rejects "a section heading other than the Gaps heading is rejected" 21 'expected the heading `### Gaps`' \
  't = t.replace("### Gaps", "### Missing Tests")'
pr_tr_rejects "No tests in the diff. that does not stand alone is rejected" 18 '`No tests in the diff.` stands alone under `### Tests`' \
  'L = t.split("\n"); L[16:19] = ["No tests in the diff.", "one more line"]; t = "\n".join(L)'
pr_tr_rejects "No confirmed defects. that does not stand alone is rejected" 8 '`No confirmed defects.` stands alone under Findings' \
  'L = t.split("\n"); L[6:14] = ["No confirmed defects.", "one more line"]; t = "\n".join(L)'
pr_tr_rejects "- (no gaps) that does not stand alone is rejected" 23 '`- (no gaps)` stands alone under `### Gaps`' \
  'L = t.split("\n"); L[21:22] = ["- (no gaps)", "one more gap"]; t = "\n".join(L)'
pr_tr_rejects "an empty Mutation cell is rejected naming the cell rule" 19 "the Mutation and Assertion cells are not empty" \
  't = t.replace("src/pay/Retry.kt:31: `attempts < 3` → `attempts < 1`", "")'
pr_tr_rejects "an empty Assertion cell is rejected naming the cell rule" 19 "the Mutation and Assertion cells are not empty" \
  't = t.replace("assertEquals(2, client.calls) fails", "")'
pr_tr_rejects "a Test cell whose location carries no test name is rejected naming the cell rule" 19 'the Test cell is `<path>:<line> <test name>`' \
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
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/non-utf8-diff.out")" = 'code-review: collect ok; records: 17; groups: 1' ] && [ -e "$dir/records.json" ] && echo 1 || echo 0)" \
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
python3 "$code_review" collect "$dir" > "$pr_c_root/fyi.out" 2>&1
status=$?
fyi="$(pr_group_of "$dir/groups.json" cr.N1)"
mate="$(pr_group_of "$dir/groups.json" cr.F2)"
pr_report "pablo-code-review collect: a note is never grouped" \
  "$([ "$status" -eq 0 ] && [ "$fyi" = none ] && [ "$mate" = qa.F2,cr.F2 ] && echo 1 || echo 0)" \
  "exit $status, group of cr.N1 '$fyi', of qa.F1 '$mate', output $(cat "$pr_c_root/fyi.out")"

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
sed -e 's#^2\. \[LOW\] src/order\.ts:10-14: .*#2. [HIGH] src/café.ts:1: a discount larger than the subtotal produces a negative total#' \
  -e 's#^   Lens: data$#   Lens: data\n   Fix: deterministic check - clamp the subtraction at zero.#' \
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
cp "$pr_cr/invalid-verdict.md" "$dir/code-reviewer.md"
cp "$pr_qa/invalid-verdict.md" "$dir/code-qa.md"
sed 's/### Verdict: BLOCK/### Verdict: SOUND/' "$pr_pipe/tests-reviewer.md" | sed "s#@WORK@#$dir#g" > "$dir/tests-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/malformed.out" 2>&1
status=$?
pr_report "pablo-code-review collect: one line per malformed report, in agent order" \
  "$([ "$status" -eq 1 ] && [ "$(wc -l < "$pr_c_root/malformed.out")" -eq 3 ] && [ "$(cut -d: -f1-2 "$pr_c_root/malformed.out" | sed "s#$dir/##" | paste -sd, -)" = "code-review: code-reviewer.md,code-review: code-qa.md,code-review: tests-reviewer.md" ] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/malformed.out")"

dir="$(pr_work declined)"
cp "$pr_cr/no-changes.md" "$dir/code-reviewer.md"
cp "$pr_tr/no-changes.md" "$dir/tests-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/declined.out" 2>&1
status=$?
want="$(printf 'code-review: code-reviewer did not review: No changes to review.\ncode-review: tests-reviewer did not review: No changes to review.')"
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
  "$([ "$status" -eq 0 ] && [ "$got" = 'code-qa,code-reviewer,tests-reviewer|BLOCK|status,verdict' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/agents.out")"

dir="$(pr_work full)"
python3 "$code_review" collect "$dir" > "$pr_c_root/full.out" 2>&1
status=$?
order="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(open(sys.argv[1]))["records"]))' "$dir/records.json")"
numbered="$(python3 -c 'import json, sys; print(";".join(g["group"] + "=" + ",".join(m["key"] for m in g["members"]) for g in json.load(open(sys.argv[1]))["groups"]))' "$dir/groups.json")"
pr_report "pablo-code-review collect: the pipeline fixture matches EXPECTED.txt" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/full.out")" = 'code-review: collect ok; records: 17; groups: 1' ] && [ "$order" = 'tr.F2,cr.F4,qa.Q1,qa.C1,qa.F2,cr.F2,cr.F3,cr.F1,qa.F1,qa.F3,tr.F1,qa.C3,qa.Q2,qa.N1,cr.N1,cr.N2,tr.N1' ] && [ "$numbered" = 'g1=qa.F2,cr.F2' ] && echo 1 || echo 0)" \
  "exit $status, records '$order', groups '$numbered', output $(cat "$pr_c_root/full.out")"

got="$(python3 -c 'import json, sys
doc = json.load(open(sys.argv[1]))
note = [r for r in doc["records"] if r["key"] == "qa.N1"][0]
print(doc["agents"]["code-qa"]["verdict"], note["severity"], note["agent_severity"], note["ref"], doc["residual_risk"]["code-qa"])' "$dir/records.json" 2>/dev/null)"
pr_report "pablo-code-review collect: the migrated code-qa report is read, its verdict and its note" \
  "$([ "$got" = 'BLOCK FYI NOTE N1 Residual risk: src/new-util.ts is NOT COVERED.' ] && echo 1 || echo 0)" \
  "got '$got'"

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
  "$([ "$status" -eq 0 ] && [ "$got" = 'B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4' ] && echo 1 || echo 0)" \
  "exit $status, ids '$got', output $(cat "$pr_c_root/fin-ids.out")"

got="$(pr_json "$dir/items.json" 'doc["verdict"] + " " + ",".join(f"{k}={v}" for k, v in doc["counts"].items())')"
pr_report "pablo-code-review finalize: the verdict comes from final severities" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-ids.out")" = 'code-review: finalize ok; items: 16; verdict: BLOCK' ] && [ "$got" = 'BLOCK BLOCK=1,FYI=4,GAP=2,HIGH=2,LOW=2,MEDIUM=0,NIT=1,QUESTION=4' ] && echo 1 || echo 0)" \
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
    "schema": "pablo-code-review/interpretation/v2",
    "objectives": [],
    "mermaid": {"nodes": {"n1": "", "n2": "", "n3": ""}, "edges": []},
    "items": {i: {"explanation": "", "example": None, "fix": None, "draft": None, "existing_comment": None, "no_match_reason": None, "candidates": []} for i in "B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4".split(",")},
    "prior": [],
}')"
pr_report "pablo-code-review finalize: the template lists every non-FYI id and node" \
  "$([ "$got" = 'True' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(grep -c 'interpretation/v2' "$ROOT"/skills/coding/pablo-code-review/scripts/*.py | awk -F: '{n += $2} END {print n}')"
pr_report "pablo-code-review finalize: the interpretation schema literal is defined once, in review_model.py, and render imports it" \
  "$([ "$got" = 1 ] && grep -q '^INTERPRETATION_SCHEMA = "pablo-code-review/interpretation/v2"$' "$ROOT/skills/coding/pablo-code-review/scripts/review_model.py" && grep -q 'INTERPRETATION_SCHEMA' "$ROOT/skills/coding/pablo-code-review/scripts/review_render.py" && echo 1 || echo 0)" \
  "literal count '$got'"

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

got="$(pr_json "$pr_c_root/fin-ids/items.json" '"|".join(
    i["id"] + ";" + i["severity"] + ";" + str(i["raised_from"]) + ";" + ",".join(i["sources"]) + ";" + i["title"] + ";" + ",".join(m["key"] for m in i["members"])
    for i in doc["items"] if i["id"] in ("B1", "H2", "L1"))')"
pr_report "pablo-code-review finalize: the acme pair converges, H2 is HIGH raised from MEDIUM and the single-source items are untouched" \
  "$([ "$got" = 'B1;BLOCK;None;code-qa;a retry after a gateway timeout charges the card twice;qa.F1|H2;HIGH;MEDIUM;code-qa,code-reviewer;The catch block returns an empty total;qa.F2,cr.F2|L1;LOW;None;code-reviewer;Branch a | b can be one lookup;cr.F3' ] && echo 1 || echo 0)" \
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
from review_model import converged

def one(source, severity):
    return Record(f"{source}.{severity}", source, "F1", "x", severity, "x", (Location("src/a.ts", 3, 3),), (), None)

def case(*pairs):
    return converged(tuple(one(source, severity) for source, severity in pairs))

print(case(("code-reviewer", "HIGH"), ("code-qa", "MEDIUM")))
print(case(("code-reviewer", "LOW"), ("code-qa", "NIT"), ("tests-reviewer", "NIT")))
print(case(("code-reviewer", "NIT"), ("code-qa", "NIT")))
print(case(("code-reviewer", "BLOCK"), ("code-qa", "LOW")))
print(case(("code-reviewer", "HIGH"), ("code-qa", "QUESTION")))
print(case(("code-reviewer", "MEDIUM")))
print(case(("code-reviewer", "BLOCK"), ("code-qa", "BLOCK"), ("tests-reviewer", "BLOCK")))
print(case(("code-reviewer", "MEDIUM"), ("code-qa", "FYI"), ("tests-reviewer", "GAP")))
print(case(("code-reviewer", "HIGH"), ("code-qa", "LOW")))
print(case(("code-qa", "HIGH"), ("code-qa", "MEDIUM")))
PY
)"
pr_converged_line() { printf '%s\n' "$got" | sed -n "$1p"; }
pr_report "pablo-code-review finalize: converged raises a code-reviewer HIGH and a code-qa MEDIUM to BLOCK, naming HIGH" \
  "$([ "$(pr_converged_line 1)" = "('BLOCK', 'HIGH')" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: converged climbs two tiers for three agents, from the highest member" \
  "$([ "$(pr_converged_line 2)" = "('HIGH', 'LOW')" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: converged lifts NIT with NIT to LOW" \
  "$([ "$(pr_converged_line 3)" = "('LOW', 'NIT')" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: converged caps at BLOCK and reports no rise" \
  "$([ "$(pr_converged_line 4)" = "('BLOCK', None)" ] && [ "$(pr_converged_line 7)" = "('BLOCK', None)" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: a QUESTION member never counts toward convergence" \
  "$([ "$(pr_converged_line 5)" = "('HIGH', None)" ] && [ "$(pr_converged_line 8)" = "('MEDIUM', None)" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: one record converges to its own severity" \
  "$([ "$(pr_converged_line 6)" = "('MEDIUM', None)" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: two records of one agent count as one source" \
  "$([ "$(pr_converged_line 10)" = "('HIGH', None)" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: converged climbs one tier for two agents whatever the gap between their severities" \
  "$([ "$(pr_converged_line 9)" = "('BLOCK', 'HIGH')" ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
from report_parsers import Location, Record
from review_model import apply_merge, number, verdict

def one(key, severity, source="code-qa"):
    return Record(key, source, key, "x", severity, key, (Location("src/a.ts", 3, 3),), (), None)

def items_of(severity):
    return number(apply_merge((one("qa.F1", severity), one("qa.F2", severity)), (), {"schema": "pablo-code-review/merge/v1", "decisions": []}))

def agents(**verdicts):
    return {name.replace("_", "-"): {"status": "reviewed", "verdict": token} for name, token in verdicts.items()}

medium = items_of("MEDIUM")
print(verdict(medium)[0], verdict(medium, agents(code_qa="NEEDS WORK"))[0])
questions = items_of("QUESTION")
print(verdict(questions, agents(tests_reviewer="BLOCK"))[0])
print(verdict(items_of("FYI"), agents(code_qa="PASS", code_reviewer="PASS", tests_reviewer="PASS"))[0], verdict(medium, agents(code_qa="PASS", code_reviewer="PASS", tests_reviewer="PASS"))[0])
print(verdict(items_of("BLOCK"), agents(code_qa="BLOCK"))[0], verdict(items_of("HIGH"), agents(code_qa="PASS"))[0])
PY
)"
pr_report "pablo-code-review finalize: a code-qa NEEDS WORK gates the merged verdict" \
  "$([ "$(printf '%s\n' "$got" | sed -n 1p)" = "PASS NEEDS WORK" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: a tests-reviewer BLOCK over question items gates to NEEDS WORK, never to BLOCK" \
  "$([ "$(printf '%s\n' "$got" | sed -n 2p)" = "NEEDS WORK" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: MEDIUM and FYI items under three PASS agent verdicts are PASS" \
  "$([ "$(printf '%s\n' "$got" | sed -n 3p)" = "PASS PASS" ] && echo 1 || echo 0)" \
  "got '$got'"
pr_report "pablo-code-review finalize: a BLOCK item is BLOCK and a HIGH item is NEEDS WORK whatever the agents say" \
  "$([ "$(printf '%s\n' "$got" | sed -n 4p)" = "BLOCK NEEDS WORK" ] && echo 1 || echo 0)" \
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
    "code-reviewer": {"status": "reviewed", "verdict": "PASS"},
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
  "$([ "$got" = 'F1,F2,F3,F4 []' ] && echo 1 || echo 0)" \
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
pr_report "pablo-code-review finalize: a subset mixing a tests-reviewer record with another agent's names both sources and rises one tier; a lone tests-reviewer subset keeps its tier" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-mixed-merge.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && [ "$got" = 'H1:HIGH:code-qa,tests-reviewer:src/order.ts:10-14:qa.F1,tr.F1|H2:HIGH:tests-reviewer:src/order.ts:13:tr.F2' ] && echo 1 || echo 0)" \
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
pr_report "pablo-code-review finalize: a tests-reviewer BLOCK round with no BLOCK or HIGH item is NEEDS WORK" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-gate.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && [ "$counts" = 'BLOCK=0,HIGH=0,MEDIUM=1,LOW=1,NIT=0,GAP=0,QUESTION=0,FYI=0' ] && [ "$status2" -eq 0 ] && [ "$(cat "$pr_c_root/fin-gate-notests.out")" = 'code-review: finalize ok; items: 2; verdict: PASS' ] && echo 1 || echo 0)" \
  "exit $status/$status2, counts '$counts', outputs $(cat "$pr_c_root/fin-gate.out") / $(cat "$pr_c_root/fin-gate-notests.out")"

# pablo-code-review severity.
sv_scripts="$ROOT/skills/coding/pablo-code-review/scripts"
# sv_py <python statements>: runs them with review_severity importable, the floors F = 0.5/0.7 and `show(decision)` defined.
sv_py() {
  python3 - "$sv_scripts" "$1" <<'PY' 2>&1 || echo 0
import json, sys
sys.path.insert(0, sys.argv[1])
from review_severity import *
F = Floors(0.5, 0.7)
def d(agent, probabilities, floors=F):
    return decide("cr.F1", "f1", agent, probabilities, floors)
def show(x):
    return "|".join(str(v) for v in (x.outcome.value, x.label, x.floor, x.decided))
exec(sys.argv[2])
PY
}

got="$(sv_py 'print(show(d("HIGH", {"MEDIUM": 0.78, "HIGH": 0.12, "LOW": 0.05, "BLOCK": 0.03, "NIT": 0.02})))')"
pr_report "pablo-code-review severity: decide: the top label above the change floor replaces the agent's severity" \
  "$([ "$got" = 'changed|MEDIUM|0.5|MEDIUM' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'print(show(d("MEDIUM", {"MEDIUM": 0.8, "HIGH": 0.1, "LOW": 0.05, "BLOCK": 0.03, "NIT": 0.02})))')"
pr_report "pablo-code-review severity: decide: the top label equal to the agent's severity is confirmed" \
  "$([ "$got" = 'confirmed|MEDIUM|0.5|MEDIUM' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'x = d("LOW", {"HIGH": 0.4, "MEDIUM": 0.4, "LOW": 0.1, "BLOCK": 0.05, "NIT": 0.05}); print(show(x), x.error)')"
pr_report "pablo-code-review severity: decide: labels sharing the top probability are a tie and the agent's severity stands" \
  "$([ "$got" = 'tie|None|None|LOW None' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'print(show(d("LOW", {"MEDIUM": 0.45, "LOW": 0.35, "HIGH": 0.1, "BLOCK": 0.05, "NIT": 0.05})))')"
pr_report "pablo-code-review severity: decide: a top label below the change floor keeps the agent's severity" \
  "$([ "$got" = 'below_floor|None|0.5|LOW' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'print(show(d("HIGH", {"MEDIUM": 0.5, "HIGH": 0.3, "LOW": 0.2})))')"
pr_report "pablo-code-review severity: decide: a top label exactly at the change floor counts" \
  "$([ "$got" = 'changed|MEDIUM|0.5|MEDIUM' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'print(show(d("HIGH", {"BLOCK": 0.69, "HIGH": 0.2, "MEDIUM": 0.11})), show(d("HIGH", {"BLOCK": 0.7, "HIGH": 0.2, "MEDIUM": 0.1})))')"
pr_report "pablo-code-review severity: decide: raising to BLOCK needs the block floor, reached exactly at 0.7" \
  "$([ "$got" = 'below_floor|None|0.7|HIGH changed|BLOCK|0.7|BLOCK' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'print(show(d("BLOCK", {"HIGH": 0.55, "BLOCK": 0.3, "MEDIUM": 0.1, "LOW": 0.03, "NIT": 0.02})), show(d("BLOCK", {"BLOCK": 0.55, "HIGH": 0.3, "MEDIUM": 0.15})))')"
pr_report "pablo-code-review severity: decide: lowering from BLOCK and confirming BLOCK use the change floor" \
  "$([ "$got" = 'changed|HIGH|0.5|HIGH confirmed|BLOCK|0.5|BLOCK' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'print(show(d("HIGH", {"MEDIUM": 0.9})), show(d("MEDIUM", {"MEDIUM": 0.9})))')"
pr_report "pablo-code-review severity: decide: a label missing from the probabilities reads zero" \
  "$([ "$got" = 'changed|MEDIUM|0.5|MEDIUM confirmed|MEDIUM|0.5|MEDIUM' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py '
bad = [{"CRITICAL": 0.9}, {"HIGH": "0.9"}, {"HIGH": True}, {"HIGH": 1.2}, {"HIGH": -0.1}, None]
rows = [d("HIGH", b) for b in bad] + [failed("cr.F1", "f1", "HIGH", "no answer for f1")]
print(";".join("|".join(str(v) for v in (x.outcome.value, x.decided, x.label, x.floor, x.probabilities, x.error)) for x in rows))')"
pr_report "pablo-code-review severity: decide: unreadable probabilities fail the finding, name the problem and keep the agent's severity" \
  "$([ "$got" = 'failed|HIGH|None|None|None|unknown label CRITICAL;failed|HIGH|None|None|None|HIGH is not a number;failed|HIGH|None|None|None|HIGH is not a number;failed|HIGH|None|None|None|HIGH is outside 0 to 1;failed|HIGH|None|None|None|HIGH is outside 0 to 1;failed|HIGH|None|None|None|probabilities is not an object;failed|HIGH|None|None|None|no answer for f1' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_py 'print(CHANGE_FLOOR, BLOCK_FLOOR, STATE_BYTES, FIELD_BYTES, DIFF_BYTES, CONTEXT_LINES, floors_problems(Floors(CHANGE_FLOOR, BLOCK_FLOOR)), floors_problems(Floors(0.7, 0.5)), floors_problems(Floors(0, 0.5)), floors_problems(Floors(0.5, 1.2)), floors_problems(Floors(0.5, 0.5)), INSTRUCTIONS.count("finding {id}"), INSTRUCTIONS.count("{id}"))')"
pr_report "pablo-code-review severity: decide: the shipped floors are 0.5 and 0.7, the budgets are fixed and floors outside 0 < change <= block <= 1 are a problem" \
  "$([ "$got" = "0.5 0.7 16384 1500 2000 3 [] ['--change-floor and --block-floor need 0 < change <= block <= 1'] ['--change-floor and --block-floor need 0 < change <= block <= 1'] ['--change-floor and --block-floor need 0 < change <= block <= 1'] [] 3 4" ] && echo 1 || echo 0)" "got '$got'"

got="$(python3 - "$sv_scripts" "$ROOT/agents/coding/code-reviewer/AGENT.md" <<'PY' 2>&1 || echo 0
import re, sys
sys.path.insert(0, sys.argv[1])
from review_severity import CRITERIA
text = open(sys.argv[2], encoding="utf-8").read()
block = text.split("<!-- REPORT-CONTRACT:BEGIN -->")[1].split("<!-- REPORT-CONTRACT:END -->")[0]
scale = block.split("### Scale")[1].split("\n### ")[0].split("\n\n")
bullets = [p for p in scale if p.startswith("- ")][0].split("\n- ")
found = {}
for bullet in bullets:
    name, definition = bullet.removeprefix("- ").split(": ", 1)
    found[name] = " ".join(line.strip() for line in definition.splitlines())
print(1 if list(found) == ["BLOCK", "HIGH", "MEDIUM", "LOW", "NIT"] and found == CRITERIA and list(CRITERIA) == list(found) else 0)
PY
)"
pr_report "pablo-code-review severity: decide: the criteria are the Scale of the report contract word for word, in scale order" \
  "$([ "$got" = 1 ] && echo 1 || echo 0)" "got '$got'"

got="$(python3 - "$sv_scripts" <<'PY' 2>&1 || echo 0
import sys
sys.path.insert(0, sys.argv[1])
from review_severity import CRITERIA
print(1 if not any("merg" in text or "intent" in text for text in CRITERIA.values()) else 0)
PY
)"
pr_report "pablo-code-review severity: decide: no criterion defines a severity by the merge or by intent" \
  "$([ "$got" = 1 ] && echo 1 || echo 0)" "got '$got'"

got="$(python3 - "$ROOT/agents/coding/code-reviewer/AGENT.md" <<'PY' 2>&1 || echo 0
import sys
text = open(sys.argv[1], encoding="utf-8").read()
block = text.split("<!-- REPORT-CONTRACT:BEGIN -->")[1].split("<!-- REPORT-CONTRACT:END -->")[0]
scale = " ".join(line.strip() for line in ("### Scale" + block.split("### Scale")[1].split("\n### ")[0]).splitlines() if line.strip())
needles = ("A BLOCK stops the merge until fixed or refuted with evidence; a HIGH is fixed before merge.", "at most HIGH")
print(1 if all(needle in scale for needle in needles) else 0)
PY
)"
pr_report "pablo-code-review severity: decide: the contract Scale says what a BLOCK and a HIGH require and caps a test finding at HIGH" \
  "$([ "$got" = 1 ] && echo 1 || echo 0)" "got '$got'"

got="$(python3 - "$sv_scripts" <<'PY' 2>&1 || echo 0
import re, sys
sys.path.insert(0, sys.argv[1])
from review_severity import INSTRUCTIONS
needles = ("it is never BLOCK", "A finding about a name is LOW", "when two fit, choose the lower", "does not count")
print(1 if all(needle in INSTRUCTIONS for needle in needles) and not re.search(r"\bf\d+\b", INSTRUCTIONS) else 0)
PY
)"
pr_report "pablo-code-review severity: decide: the instructions cap a test finding, rate a name LOW, pick the lower of two and name no finding id" \
  "$([ "$got" = 1 ] && echo 1 || echo 0)" "got '$got'"

# pablo-code-review severity: request. The collected pipeline fixture holds 17 records; seven carry a severity from BLOCK to NIT.
# sv_run <name> [severity options...]: a collected work dir with `severity` run on it; sets $sv_work, $sv_status and $sv_out.
sv_run() {
  local name="$1"
  shift
  sv_work="$(pr_collected "sv-$name")"
  sv_out="$(python3 "$code_review" severity "$sv_work" "$@" 2>&1)"
  sv_status=$?
}
# sv_req <work> <python statements over text, doc and state(key)>: runs them on the request file of the work dir.
sv_req() {
  python3 - "$1/severity.request.json" "$2" <<'PY' 2>&1 || echo 0
import json, sys
text = open(sys.argv[1], encoding="utf-8").read()
doc = json.loads(text)
def state(key):
    question = [f["question"] for f in doc["findings"] if f["key"] == key][0]
    return doc["requests"][0]["context"]["state"]["findings"][question]
exec(sys.argv[2])
PY
}

sv_run asked
got="$(sv_req "$sv_work" 'print(",".join("=".join([f["question"], f["key"]]) for f in doc["findings"]), len(doc["requests"]))')"
pr_report "pablo-code-review severity: request: only findings from BLOCK to NIT are asked, in records order, in one request" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = 'f1=tr.F2,f2=cr.F4,f3=qa.F2,f4=cr.F2,f5=cr.F3,f6=qa.F1,f7=qa.F3 1' ] && [ "$sv_out" = "code-review: severity request $sv_work/severity.request.json; answers $sv_work/severity.json; findings: 7; requests: 1" ] && echo 1 || echo 0)" \
  "exit $sv_status, got '$got', output $sv_out"

got="$(sv_py '
from report_parsers import Location, Record
def make(source, severity, fields=(("Evidence", "e"),)):
    return Record("x.F1", source, "F1", severity, severity, "t", (Location("a.ts", 1, 1),), fields, None)
print([rated(make("code-qa", s)) for s in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "QUESTION", "GAP", "FYI")], rated(make("code-reviewer", "LOW")), rated(make("tests-reviewer", "LOW")), rated(make("refactor-planner", "LOW")))')"
pr_report "pablo-code-review severity: request: rated reads the severity and the source of a record" \
  "$([ "$got" = '[True, True, True, True, True, False, False, False] True True False' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_req "$sv_work" '
allowed = {"location", "summary", "evidence", "trigger", "impact", "failure_scenario", "mutation", "fix", "diff"}
states = doc["requests"][0]["context"]["state"]["findings"].values()
print(all(set(one) <= allowed for one in states), "agent_severity" in text, any("Section" in one or "Rule" in one or "Gate" in one or "Lens" in one for one in states))')"
pr_report "pablo-code-review severity: request: the state holds only the allowlisted keys and never a severity" \
  "$([ "$got" = 'True False False' ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_req "$sv_work" '
for key in ("cr.F2", "qa.F1", "tr.F2", "cr.F4"):
    print(key, ",".join(state(key)))
print(state("cr.F2")["location"], state("qa.F1")["location"], state("cr.F2")["summary"])
print(state("cr.F2")["evidence"], "|", state("cr.F2")["fix"])')"
want='cr.F2 location,summary,evidence,trigger,impact,fix,diff
qa.F1 location,summary,evidence,failure_scenario,fix,diff
tr.F2 location,summary,evidence,mutation,fix,diff
cr.F4 location,summary,evidence,diff
src/order.ts:12 src/pay.ts:30-32 The catch block returns an empty total
`catch (e) { return 0; }` at src/order.ts:12, read in this run | rethrow the error or return a failed result the caller checks'
gotp="$(sv_py '
from report_parsers import Location, Record
fields = (("Premises", "p"), ("Prescription", "r"), ("Evidence", "e"), ("Fix", "f"))
one = Record("x.F1", "code-qa", "F1", "LOW", "LOW", "t", (Location("a.ts", 1, 1),), fields, None)
plain, cut = projection(one, "")
aliased, _ = projection(one, "", {**STATE_LABELS, "Premises": "evidence", "Prescription": "fix"})
print(list(plain), plain["evidence"], plain["fix"], cut, list(aliased), repr(aliased["evidence"]), repr(aliased["fix"]))')"
pr_report "pablo-code-review severity: request: each lane's labels map to state keys and a label outside the map adds none" \
  "$([ "$got" = "$want" ] && [ "$gotp" = "['location', 'summary', 'evidence', 'fix'] e f () ['location', 'summary', 'evidence', 'fix'] 'e\\np' 'f\\nr'" ] && echo 1 || echo 0)" \
  "got '$got' / '$gotp'"

got="$(sv_req "$sv_work" '
first = doc["requests"][0]["context"]["questions"]["f1"]
at = [text.index("\"" + name + "\": \"") for name in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")]
print(list(doc), list(first), list(first["criteria"]), at == sorted(at), first["type"])')"
pr_report "pablo-code-review severity: request: the file keeps its keys unsorted and the criteria in scale order" \
  "$([ "$got" = "['schema', 'id', 'source', 'floors', 'budget', 'order', 'findings', 'requests'] ['type', 'instructions', 'criteria'] ['BLOCK', 'HIGH', 'MEDIUM', 'LOW', 'NIT'] True choice" ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_req "$sv_work" '
import re
asked = doc["requests"][0]["context"]["questions"]["f3"]["instructions"]
print(asked.count("finding f3"), sorted(set(re.findall(r"\bf\d+\b", asked))), len(re.findall(r"\bf\d+\b", asked)), list(doc["requests"][0]["context"]["questions"]))')"
pr_report "pablo-code-review severity: request: each question names its own finding" \
  "$([ "$got" = "3 ['f3'] 4 ['f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7']" ] && echo 1 || echo 0)" "got '$got'"

got="$(sv_req "$sv_work" 'print(repr(state("cr.F2")["diff"]))')"
want="'-  return subtotal;\n+  try {\n+    return subtotal - discountFor(code);\n+  } catch (e) {\n+    return 0;\n+  }\n }'"
dir="$(pr_work sv-latin1)"
python3 - "$dir/diff.patch" <<'PY'
import sys
path = sys.argv[1]
data = open(path, "rb").read()
added = b"+  return order.id;"
open(path, "wb").write(data.replace(added, added + b" // caf\xe9", 1))
PY
python3 "$code_review" collect "$dir" > /dev/null 2>&1
python3 "$code_review" severity "$dir" > /dev/null 2>&1
gotl="$(sv_req "$dir" 'print("caf\ufffd" in state("cr.F3")["diff"], "\udce9" in text, "\\udce9" in text)')"
pr_report "pablo-code-review severity: request: the diff holds the cited lines widened by three and a byte outside UTF-8 becomes U+FFFD" \
  "$([ "$got" = "$want" ] && [ "$gotl" = 'True False False' ] && echo 1 || echo 0)" "got '$got' / '$gotl'"

sv_run oversize
python3 - "$sv_work/records.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
for record in doc["records"]:
    if record["key"] == "tr.F2":
        record["fields"][0][1] = "\u00e9" * 2500
json.dump(doc, open(sys.argv[1], "w"), indent=2, ensure_ascii=False)
PY
python3 "$code_review" severity "$sv_work" > /dev/null 2>&1
got="$(sv_req "$sv_work" '
value = state("tr.F2")["evidence"]
cut = [f["cut"] for f in doc["findings"] if f["key"] == "tr.F2"][0]
others = [f["cut"] for f in doc["findings"] if f["key"] != "tr.F2"]
print(len(value.encode("utf-8")), value[-1], value[:-1] == "\u00e9" * 748, cut, others)')"
gotd="$(sv_py '
from report_parsers import Location, Record
one = Record("x.F1", "code-qa", "F1", "LOW", "LOW", "t", (Location("a.ts", 1, 1),), (), None)
state, cut = projection(one, "diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,1 +1,1 @@\n+" + "a" * 3000)
print(len(state["diff"].encode("utf-8")), state["diff"][-1], cut)')"
pr_report "pablo-code-review severity: request: an oversize field is cut at 1500 bytes and a diff at 2000 on a character boundary ending with an ellipsis" \
  "$([ "$got" = "1499 … True ['evidence'] [[], [], [], [], [], []]" ] && [ "$gotd" = "2000 … ('diff',)" ] && echo 1 || echo 0)" "got '$got' / '$gotd'"

sv_run split --state-bytes 2000
got="$(sv_req "$sv_work" '
sizes = [len(json.dumps(r["context"]["state"], separators=(",", ":"), ensure_ascii=False).encode("utf-8")) for r in doc["requests"]]
members = [[f["question"] for f in doc["findings"] if f["request"] == r["request"]] for r in doc["requests"]]
inside = [sorted(r["context"]["state"]["findings"]) for r in doc["requests"]]
flat = [q for one in members for q in one]
print(len(doc["requests"]) >= 2, all(size <= 2000 or len(one) == 1 for size, one in zip(sizes, members)), members == inside, flat == ["f1", "f2", "f3", "f4", "f5", "f6", "f7"], doc["budget"]["state_bytes"])')"
sv_run alone --state-bytes 1
gota="$(sv_req "$sv_work" 'print(len(doc["requests"]), [f["request"] for f in doc["findings"]], [r["request"] for r in doc["requests"]], [len(r["context"]["state"]["findings"]) for r in doc["requests"]])')"
pr_report "pablo-code-review severity: request: the state budget splits the findings greedily and a finding over it alone gets its own request" \
  "$([ "$got" = 'True True True True 2000' ] && [ "$gota" = '7 [1, 2, 3, 4, 5, 6, 7] [1, 2, 3, 4, 5, 6, 7] [1, 1, 1, 1, 1, 1, 1]' ] && echo 1 || echo 0)" "got '$got' / '$gota'"

sv_run bound
got="$(python3 - "$sv_work" <<'PY'
import hashlib, json, sys
work = sys.argv[1]
text = open(work + "/severity.request.json", encoding="utf-8").read()
doc = json.loads(text)
records = open(work + "/records.json", "rb").read()
rest = {key: value for key, value in doc.items() if key != "id"}
canonical = json.dumps(rest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
print(doc["source"] == hashlib.sha256(records).hexdigest(), doc["id"] == hashlib.sha256(canonical).hexdigest(), len(doc["id"]))
PY
)"
env PYTHONHASHSEED=1 python3 "$code_review" severity "$sv_work" > /dev/null 2>&1
cp "$sv_work/severity.request.json" "$sv_work/one.json"
env PYTHONHASHSEED=2 python3 "$code_review" severity "$sv_work" > /dev/null 2>&1
cmp -s "$sv_work/one.json" "$sv_work/severity.request.json"
same=$?
pr_report "pablo-code-review severity: request: the request is bound to records.json by its source and its id, and stable under hash seeds" \
  "$([ "$got" = 'True True 64' ] && [ "$same" -eq 0 ] && echo 1 || echo 0)" "got '$got', cmp $same"

sv_run nothing
python3 - "$sv_work/records.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["records"] = [record for record in doc["records"] if record["severity"] not in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")]
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
sv_out="$(python3 "$code_review" severity "$sv_work" 2>&1)"
sv_status=$?
got="$(sv_req "$sv_work" 'print(doc["findings"], doc["requests"])')"
pr_report "pablo-code-review severity: request: nothing to rate writes an empty request" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = '[] []' ] && [ "$sv_out" = "code-review: severity request $sv_work/severity.request.json; answers $sv_work/severity.json; findings: 0; requests: 0" ] && echo 1 || echo 0)" \
  "exit $sv_status, got '$got', output $sv_out"

sv_bad="$(pr_collected sv-bad)"
sv_floors='code-review: --change-floor and --block-floor need 0 < change <= block <= 1'
got=""
for args in "--change-floor 0" "--block-floor 0.4" "--change-floor 1.2" "--change-floor abc" "--state-bytes 0" "--state-bytes many"; do
  out="$(python3 "$code_review" severity "$sv_bad" $args 2>&1)"
  got="$got$? $out;"
  [ ! -e "$sv_bad/severity.request.json" ] || got="${got}written;"
done
sv_none="$(pr_work sv-norecords)"
out="$(python3 "$code_review" severity "$sv_none" 2>&1)"
got="$got$? $out"
want="2 $sv_floors;2 $sv_floors;2 $sv_floors;2 $sv_floors;2 code-review: --state-bytes needs a positive integer;2 code-review: --state-bytes needs a positive integer;2 code-review: cannot read $sv_none/records.json: [Errno 2] No such file or directory: '$sv_none/records.json'"
pr_report "pablo-code-review severity: request: bad floors, a bad state budget or an unreadable file exit 2 and write nothing" \
  "$([ "$got" = "$want" ] && [ ! -e "$sv_none/severity.request.json" ] && echo 1 || echo 0)" "got '$got'"

sv_run floors --change-floor 0.6 --block-floor 0.8 --state-bytes 5000
got="$(sv_req "$sv_work" 'print(doc["floors"], doc["budget"])')"
sv_run defaults
gotd="$(sv_req "$sv_work" 'print(doc["floors"], doc["budget"])')"
pr_report "pablo-code-review severity: request: the floors and the budgets of the run are recorded in the request" \
  "$([ "$got" = "{'change': 0.6, 'block': 0.8} {'state_bytes': 5000, 'field_bytes': 1500, 'diff_bytes': 2000, 'context_lines': 3}" ] && [ "$gotd" = "{'change': 0.5, 'block': 0.7} {'state_bytes': 16384, 'field_bytes': 1500, 'diff_bytes': 2000, 'context_lines': 3}" ] && echo 1 || echo 0)" \
  "got '$got' / '$gotd'"

got="$(sv_py '
import json
from report_parsers import SCALE
reverse = tuple(reversed(SCALE))
normal = question("f2")
back = question("f2", reverse)
print(list(normal["criteria"]), list(back["criteria"]), normal["instructions"] == back["instructions"], normal["type"] == back["type"], normal["criteria"] == dict(back["criteria"]))')"
pr_report "pablo-code-review severity: request: question takes the order of the options and keeps the wording" \
  "$([ "$got" = "['BLOCK', 'HIGH', 'MEDIUM', 'LOW', 'NIT'] ['NIT', 'LOW', 'MEDIUM', 'HIGH', 'BLOCK'] True True True" ] && echo 1 || echo 0)" "got '$got'"

got="$(python3 - "$sv_work" "$sv_scripts" <<'PY' 2>&1 || echo 0
import json, sys
sys.path.insert(0, sys.argv[2])
import review_model
from report_parsers import SCALE
from review_severity import Floors, build_request, request_text
work = sys.argv[1]
records = tuple(review_model.record_of(doc) for doc in json.load(open(work + "/records.json"))["records"])
diff = open(work + "/diff.patch", "rb").read().decode("utf-8", "surrogateescape")
floors = Floors(0.5, 0.7)
normal = build_request([(records, diff)], floors, "s")
default = build_request([(records, diff)], floors, "s", order=SCALE)
back = build_request([(records, diff)], floors, "s", order=tuple(reversed(SCALE)))
states = lambda request: [one["context"]["state"] for one in request["requests"]]
questions = lambda request: [list(one["context"]["questions"]) for one in request["requests"]]
criteria = lambda request: [list(q["criteria"]) for one in request["requests"] for q in one["context"]["questions"].values()]
print(normal == default, request_text(normal) == request_text(default), states(normal) == states(back), questions(normal) == questions(back), normal["findings"] == back["findings"], set(map(tuple, criteria(normal))), set(map(tuple, criteria(back))))
PY
)"
pr_report "pablo-code-review severity: request: build_request takes the order of the options and changes nothing else" \
  "$([ "$got" = "True True True True True {('BLOCK', 'HIGH', 'MEDIUM', 'LOW', 'NIT')} {('NIT', 'LOW', 'MEDIUM', 'HIGH', 'BLOCK')}" ] && echo 1 || echo 0)" "got '$got'"

got="$(python3 - "$sv_work" "$sv_scripts" <<'PY' 2>&1 || echo 0
import json, sys
sys.path.insert(0, sys.argv[2])
import review_model
from report_parsers import SCALE
from review_severity import Floors, build_request
work = sys.argv[1]
records = tuple(review_model.record_of(doc) for doc in json.load(open(work + "/records.json"))["records"])
diff = open(work + "/diff.patch", "rb").read().decode("utf-8", "surrogateescape")
floors = Floors(0.5, 0.7)
normal = build_request([(records, diff)], floors, "s")
again = build_request([(records, diff)], floors, "s")
back = build_request([(records, diff)], floors, "s", order=tuple(reversed(SCALE)))
print(normal["order"] == list(SCALE), back["order"] == list(reversed(SCALE)), list(normal)[:6], normal["id"] == again["id"], normal["id"] != back["id"])
PY
)"
pr_report "pablo-code-review severity: request: the order of the options is recorded after the budget and moves the id" \
  "$([ "$got" = "True True ['schema', 'id', 'source', 'floors', 'budget', 'order'] True True" ] && echo 1 || echo 0)" "got '$got'"

# pablo-code-review severity: finalize. Answers fixtures carry @REQUEST@, filled with the id of the request generated for the work dir.
sv_fix="$FIX/pablo-code-review/severity"
# sv_fin <name> <answers fixture, or empty for none>: a collected work dir with merge.json, its request, the answers and finalize run;
# sets $sv_work, $sv_status, $sv_stdout and $sv_stderr.
sv_fin() {
  sv_work="$(pr_collected "svf-$1" "$pr_merge")"
  python3 "$code_review" severity "$sv_work" > /dev/null 2>&1
  if [ -n "$2" ]; then
    sed "s#@REQUEST@#$(pr_json "$sv_work/severity.request.json" 'doc["id"]')#g" "$sv_fix/$2" > "$sv_work/severity.json"
  fi
  python3 "$code_review" finalize "$sv_work" > "$sv_work/stdout.txt" 2> "$sv_work/stderr.txt"
  sv_status=$?
  sv_stdout="$(cat "$sv_work/stdout.txt")"
  sv_stderr="$(cat "$sv_work/stderr.txt")"
}
# sv_items <python statements over doc, the items.json of $sv_work>
sv_items() {
  python3 - "$sv_work/items.json" "$1" <<'PY' 2>&1 || echo 0
import json, sys
doc = json.load(open(sys.argv[1]))
exec(sys.argv[2])
PY
}
sv_ids='print(",".join(item["id"] for item in doc["items"]))'
sv_today='B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4'
sv_ok="code-review: finalize ok; items: 16; verdict: BLOCK"
sv_pick='
by = {d["key"]: d for d in doc["ratings"]["decisions"]}
def show(key):
    d = by[key]
    return "|".join(str(d[name]) for name in ("outcome", "label", "floor", "decided"))'

sv_fin decisive answers/decisive.json
got="$(sv_items '
heads = {item["id"]: "+".join(sorted(m["key"] for m in item["members"])) for item in doc["items"][:6]}
print(",".join(item["id"] for item in doc["items"]))
print(";".join(f"{k}={v}" for k, v in heads.items()))
print(doc["items"][1]["raised_from"], doc["verdict"])
tr = [m for item in doc["items"] for m in item["members"] if m["key"] == "tr.F2"][0]
print(tr["severity"], tr["agent_severity"])')"
want='B1,H1,M1,M2,L1,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4
B1=qa.F1;H1=cr.F2+qa.F2;M1=tr.F2;M2=cr.F3;L1=qa.F3;N1=cr.F4
MEDIUM BLOCK
MEDIUM HIGH'
pr_report "pablo-code-review severity: finalize: decided severities replace the agents' before the merge and the convergence" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = "$want" ] && echo 1 || echo 0)" "exit $sv_status, got '$got', stderr $sv_stderr"

got="$(sv_items "$sv_pick"'
print(json.dumps(by["tr.F2"], sort_keys=True))
print(len(doc["ratings"]["decisions"]), [d["question"] for d in doc["ratings"]["decisions"]], all(len(d) == 9 for d in doc["ratings"]["decisions"]))
print(json.dumps(doc["ratings"]["model"], sort_keys=True), json.dumps(doc["ratings"]["floors"], sort_keys=True), doc["schema"], sorted(doc["ratings"]))')"
want='{"agent": "HIGH", "decided": "MEDIUM", "error": null, "floor": 0.5, "key": "tr.F2", "label": "MEDIUM", "outcome": "changed", "probabilities": {"BLOCK": 0.03, "HIGH": 0.12, "LOW": 0.05, "MEDIUM": 0.78, "NIT": 0.02}, "question": "f1"}
7 ['"'"'f1'"'"', '"'"'f2'"'"', '"'"'f3'"'"', '"'"'f4'"'"', '"'"'f5'"'"', '"'"'f6'"'"', '"'"'f7'"'"'] True
{"id": "classifier-a", "provider": "example"} {"block": 0.7, "change": 0.5} pablo-code-review/items/v1 ['"'"'decisions'"'"', '"'"'floors'"'"', '"'"'model'"'"']'
pr_report "pablo-code-review severity: finalize: items.json records one decision per finding with the model, the floors and the stderr summary, and stdout is unchanged" \
  "$([ "$got" = "$want" ] && [ "$sv_stdout" = "$sv_ok" ] && [ "$sv_stderr" = 'code-review: severity rated 7 findings with example/classifier-a; changed 2, confirmed 5, abstained 0, failed 0' ] && echo 1 || echo 0)" \
  "got '$got', stdout '$sv_stdout', stderr '$sv_stderr'"

sv_fin tie answers/tie.json
got="$(sv_items "$sv_pick"'
print(show("tr.F2"), show("cr.F3"))')"
ids="$(sv_items "$sv_ids")"
pr_report "pablo-code-review severity: finalize: a tie is an abstention and the agent's severity stands" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = 'tie|None|None|HIGH confirmed|LOW|0.5|LOW' ] && [ "$ids" = "$sv_today" ] && [ "$sv_stderr" = 'code-review: severity rated 7 findings with example/classifier-a; changed 0, confirmed 6, abstained 1, failed 0' ] && echo 1 || echo 0)" \
  "exit $sv_status, got '$got', ids '$ids', stderr '$sv_stderr'"

sv_fin below answers/below-floor.json
got="$(sv_items "$sv_pick"'
print(show("tr.F2"), show("cr.F3"))')"
ids="$(sv_items "$sv_ids")"
pr_report "pablo-code-review severity: finalize: a top label below the change floor keeps the agent's severity" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = 'below_floor|None|0.5|HIGH below_floor|None|0.5|LOW' ] && [ "$ids" = "$sv_today" ] && [ "$sv_stderr" = 'code-review: severity rated 7 findings with example/classifier-a; changed 0, confirmed 5, abstained 2, failed 0' ] && echo 1 || echo 0)" \
  "exit $sv_status, got '$got', ids '$ids', stderr '$sv_stderr'"

sv_fin block answers/block-floor.json
got="$(sv_items "$sv_pick"'
print(show("tr.F2"), show("cr.F3"))')"
ids="$(sv_items "$sv_ids")"
lead="$(sv_items 'print(doc["items"][0]["members"][0]["key"], doc["items"][1]["members"][0]["key"])')"
pr_report "pablo-code-review severity: finalize: raising to BLOCK needs the block floor from the request" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = 'below_floor|None|0.7|HIGH changed|BLOCK|0.7|BLOCK' ] && [ "$ids" = 'B1,B2,H1,H2,L1,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2,F3,F4' ] && [ "$lead" = 'cr.F3 qa.F1' ] && [ "$sv_stderr" = 'code-review: severity rated 7 findings with example/classifier-a; changed 1, confirmed 5, abstained 1, failed 0' ] && echo 1 || echo 0)" \
  "exit $sv_status, got '$got', ids '$ids', lead '$lead', stderr '$sv_stderr'"

sv_fin failed answers/failed.json
got="$(sv_items 'print(sorted({d["outcome"] for d in doc["ratings"]["decisions"]}), sorted({str(d["probabilities"]) for d in doc["ratings"]["decisions"]}), sorted({d["error"] for d in doc["ratings"]["decisions"]}), all(d["decided"] == d["agent"] and d["floor"] is None and d["label"] is None for d in doc["ratings"]["decisions"]))')"
ids="$(sv_items "$sv_ids")"
pr_report "pablo-code-review severity: finalize: a failed call keeps every severity and records its error" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = "['failed'] ['None'] ['stopReason error: provider unavailable'] True" ] && [ "$ids" = "$sv_today" ] && [ "$sv_stderr" = 'code-review: severity rated 7 findings with example/classifier-a; changed 0, confirmed 0, abstained 0, failed 7' ] && echo 1 || echo 0)" \
  "exit $sv_status, got '$got', ids '$ids', stderr '$sv_stderr'"

sv_fin missing answers/missing-answer.json
got="$(sv_items "$sv_pick"'
print(show("qa.F2"), by["qa.F2"]["error"], sorted(d["key"] for d in doc["ratings"]["decisions"] if d["outcome"] == "failed"))')"
pr_report "pablo-code-review severity: finalize: a missing answer fails only its finding" \
  "$([ "$sv_status" -eq 0 ] && [ "$got" = "failed|None|None|LOW no answer for f3 ['qa.F2']" ] && [ "$sv_stderr" = 'code-review: severity rated 7 findings with example/classifier-a; changed 2, confirmed 4, abstained 0, failed 1' ] && echo 1 || echo 0)" \
  "exit $sv_status, got '$got', stderr '$sv_stderr'"

# The unrated baseline: no severity file of any kind.
sv_fin plain ""
rm -f "$sv_work/severity.request.json"
python3 "$code_review" finalize "$sv_work" > "$sv_work/stdout.txt" 2> "$sv_work/stderr.txt"
sv_status=$?
cp "$sv_work/items.json" "$pr_c_root/svf-plain-items.json"
cp "$sv_work/interpretation.template.json" "$pr_c_root/svf-plain-template.json"
pr_report "pablo-code-review severity: finalize: no request keeps today's behavior byte for byte" \
  "$([ "$sv_status" -eq 0 ] && [ "$(cat "$sv_work/stdout.txt")" = "$sv_ok" ] && [ ! -s "$sv_work/stderr.txt" ] && [ "$(sv_items 'print("ratings" in doc)')" = 'False' ] && echo 1 || echo 0)" \
  "exit $sv_status, stdout '$(cat "$sv_work/stdout.txt")', stderr '$(cat "$sv_work/stderr.txt")'"

sv_fin noclassifier answers/no-classifier.json
cmp -s "$sv_work/items.json" "$pr_c_root/svf-plain-items.json"
same=$?
cmp -s "$sv_work/interpretation.template.json" "$pr_c_root/svf-plain-template.json"
same2=$?
pr_report "pablo-code-review severity: finalize: no classifier prints one notice and leaves the round unrated" \
  "$([ "$sv_status" -eq 0 ] && [ "$sv_stdout" = "$sv_ok" ] && [ "$sv_stderr" = 'code-review: severity kept as the agents proposed: no classifier' ] && [ "$same" -eq 0 ] && [ "$same2" -eq 0 ] && echo 1 || echo 0)" \
  "exit $sv_status, stdout '$sv_stdout', stderr '$sv_stderr', cmp $same/$same2"

sv_fin nofile ""
cmp -s "$sv_work/items.json" "$pr_c_root/svf-plain-items.json"
same=$?
pr_report "pablo-code-review severity: finalize: a request without severity.json prints one notice and leaves the round unrated" \
  "$([ "$sv_status" -eq 0 ] && [ "$sv_stdout" = "$sv_ok" ] && [ "$sv_stderr" = 'code-review: severity kept as the agents proposed: no severity.json' ] && [ "$same" -eq 0 ] && echo 1 || echo 0)" \
  "exit $sv_status, stdout '$sv_stdout', stderr '$sv_stderr', cmp $same"

# sv_trim <work>: drops the records from BLOCK to NIT from records.json and the groups from groups.json.
sv_trim() {
  python3 - "$1/records.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["records"] = [record for record in doc["records"] if record["severity"] not in ("BLOCK", "HIGH", "MEDIUM", "LOW", "NIT")]
json.dump(doc, open(sys.argv[1], "w"), indent=2)
open(sys.argv[1].replace("records.json", "groups.json"), "w").write('{"schema": "pablo-code-review/groups/v1", "groups": []}')
PY
}
sv_empty="$(pr_collected svf-empty)"
sv_trim "$sv_empty"
python3 "$code_review" severity "$sv_empty" > /dev/null 2>&1
echo '{"schema": "pablo-code-review/severity/v1"}' > "$sv_empty/severity.json"
python3 "$code_review" finalize "$sv_empty" > "$sv_empty/stdout.txt" 2> "$sv_empty/stderr.txt"
sv_status=$?
sv_empty2="$(pr_collected svf-empty2)"
sv_trim "$sv_empty2"
python3 "$code_review" finalize "$sv_empty2" > /dev/null 2>&1
cmp -s "$sv_empty/items.json" "$sv_empty2/items.json"
same=$?
pr_report "pablo-code-review severity: finalize: a request with no finding is ignored, whatever severity.json holds" \
  "$([ "$sv_status" -eq 0 ] && [ ! -s "$sv_empty/stderr.txt" ] && [ "$same" -eq 0 ] && [ -s "$sv_empty/items.json" ] && [ "$(pr_json "$sv_empty/items.json" '"ratings" in doc')" = 'False' ] && echo 1 || echo 0)" \
  "exit $sv_status, stdout '$(cat "$sv_empty/stdout.txt")', stderr '$(cat "$sv_empty/stderr.txt")', cmp $same"

sv_fin other answers/decisive.json
sed 's#"request": "[0-9a-f]*"#"request": "0000"#' "$sv_work/severity.json" > "$sv_work/other.json"
mv "$sv_work/other.json" "$sv_work/severity.json"
rm -f "$sv_work/items.json"
python3 "$code_review" finalize "$sv_work" > "$sv_work/stdout.txt" 2> "$sv_work/stderr.txt"
sv_status=$?
pr_report "pablo-code-review severity: finalize: answers to another request exit 1 and write nothing" \
  "$([ "$sv_status" -eq 1 ] && [ "$(cat "$sv_work/stderr.txt")" = 'code-review: severity.json: answers another request; rerun the codemode script' ] && [ ! -s "$sv_work/stdout.txt" ] && [ ! -e "$sv_work/items.json" ] && echo 1 || echo 0)" \
  "exit $sv_status, stderr '$(cat "$sv_work/stderr.txt")'"

sv_fin stale answers/decisive.json
echo >> "$sv_work/records.json"
rm -f "$sv_work/items.json"
python3 "$code_review" finalize "$sv_work" > "$sv_work/stdout.txt" 2> "$sv_work/stderr.txt"
sv_status=$?
pr_report "pablo-code-review severity: finalize: a request built from another records.json exits 1" \
  "$([ "$sv_status" -eq 1 ] && [ "$(cat "$sv_work/stderr.txt")" = 'code-review: severity.request.json: built from another records.json; rerun severity and the codemode script' ] && [ ! -e "$sv_work/items.json" ] && echo 1 || echo 0)" \
  "exit $sv_status, stderr '$(cat "$sv_work/stderr.txt")'"

sv_want="$pr_c_root/sv-invalid.want"
cat > "$sv_want" <<'WANT'
not-json|severity.json: not valid JSON at line 2 column 3
duplicate-key|severity.json: duplicate key "status"
not-object|severity.json: must be a JSON object
unknown-key|severity.json: unknown key extra
missing-key|severity.json: missing key responses
wrong-schema|severity.json: schema must be "pablo-code-review/severity/v1"
other-request|severity.json: answers another request; rerun the codemode script
bad-status|severity.json: status must be "rated" or "no_classifier"
bad-model|severity.json: model must be {"provider": <string>, "id": <string>} when status is rated
classifier-model|severity.json: model must be null and responses empty when status is no_classifier
responses-not-list|severity.json: responses must be a list
bad-response|severity.json: responses[2]: must be {"request": <number>, "stopReason": <string>, "errorMessage": <string or null>, "answers": <object>, "usage": <object or null>}
no-response|severity.json: request 1 has no response
answered-twice|severity.json: request 1 answered twice
unknown-request|severity.json: request 2 is not in severity.request.json
WANT
bad=""
while IFS='|' read -r name line; do
  sv_fin "bad-$name" "invalid/$name.json"
  [ "$sv_status" -eq 1 ] && [ "$sv_stderr" = "code-review: $line" ] && [ ! -e "$sv_work/items.json" ] || bad="$bad [$name: exit $sv_status, stderr '$sv_stderr']"
done < "$sv_want"
sv_fin both invalid/other-request.json
cp "$FIX/pablo-code-review/pipeline/invalid/merge-not-json.json" "$sv_work/merge.json"
python3 "$code_review" finalize "$sv_work" > /dev/null 2> "$sv_work/stderr.txt"
sv_status=$?
got="$(cat "$sv_work/stderr.txt")"
want="code-review: severity.json: answers another request; rerun the codemode script
code-review: merge.json: not valid JSON at line 3 column 1"
pr_report "pablo-code-review severity: finalize: every severity.json violation is one exact line and one pass lists severity.json before merge.json" \
  "$([ -z "$bad" ] && [ "$sv_status" -eq 1 ] && [ "$got" = "$want" ] && echo 1 || echo 0)" "bad:$bad; both: exit $sv_status '$got'"

sv_fin seed1 answers/decisive.json
env PYTHONHASHSEED=1 python3 "$code_review" finalize "$sv_work" > /dev/null 2>&1
cp "$sv_work/items.json" "$sv_work/one.json"
env PYTHONHASHSEED=2 python3 "$code_review" finalize "$sv_work" > /dev/null 2>&1
cmp -s "$sv_work/one.json" "$sv_work/items.json"
same=$?
pr_report "pablo-code-review severity: finalize: items.json is stable under hash seeds" \
  "$([ "$same" -eq 0 ] && [ -s "$sv_work/one.json" ] && echo 1 || echo 0)" "cmp $same"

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

# The optional severities: nothing but null says there is no draft, and a draft there is as welcome as on the three that
# require one. A GAP with a draft of its own keeps the question it asks (written after the contract widened).
pr_validate_is optional-draft "a null draft on a LOW, NIT, GAP or QUESTION item is accepted" \
  'for name in ("L1", "N1", "G1", "Q4"):
    doc["items"][name]["draft"] = None' \
  ''

pr_validate_is draft-required "a null draft on a BLOCK, HIGH or MEDIUM item is still rejected" \
  'for name in ("B1", "H1", "H2"):
    doc["items"][name]["draft"] = None' \
  'interpretation.json: items.B1.draft: must be a non-empty string
interpretation.json: items.H1.draft: must be a non-empty string
interpretation.json: items.H2.draft: must be a non-empty string'

pr_validate_is fyi-draft "a draft on a FYI item is rejected wherever an item is measured, FYI being no item of the round" \
  'item = {"id": "F1", "severity": "FYI", "locations": []}
entry = {"explanation": "one line", "example": None, "fix": None, "draft": "Ask for the changelog entry here.", "existing_comment": None}
doc["items"]["F1"] = entry' \
  'interpretation.json: items: unknown id F1'

pr_validate_is empty-draft "an empty draft on an optional item is rejected, null being the way to say there is none" \
  'doc["items"]["L1"]["draft"] = ""' \
  'interpretation.json: items.L1.draft: must be null or a non-empty string'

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

# Every term of the vocabulary of the reference is one hedge in a BLOCK draft, whatever its case, reported in lowercase.
for term in maybe perhaps possibly might probably potentially likely unlikely apparently seem seems "it seems" appear appears "it appears" "looks like" "it looks like" unclear "not sure" "not certain" "i think" "i suspect" "i believe" "i wonder" "as far as i can tell" "if i understand correctly" "unless i am missing something"; do
  shouted="$(printf '%s' "$term" | tr '[:lower:]' '[:upper:]')"
  pr_validate_is "hedge-term-${term// /-}" "the hedge '$term' of the vocabulary is one hedge in a BLOCK draft, in lowercase" \
    "doc[\"items\"][\"B1\"][\"draft\"] = \"Send it, $shouted, before the next attempt.\"" \
    "interpretation.json: items.B1.draft: 1 hedge found ($term), BLOCK allows 0"
done

# A phrase of the vocabulary is reported as the phrase itself, not as the shorter term it contains: a BLOCK draft that carries
# one names it, so a vocabulary that lost the phrase falls back to the term and the case goes red on the name it reads.
for phrase in "It seems" "It appears" "It looks like"; do
  lower="$(printf '%s' "$phrase" | tr '[:upper:]' '[:lower:]')"
  pr_validate_is "hedge-phrase-${lower// /-}" "the phrase hedge '$lower' is one hedge in a BLOCK draft, reported as the phrase" \
    "doc[\"items\"][\"B1\"][\"draft\"] = \"$phrase the retry still sends the old idempotency key.\"" \
    "interpretation.json: items.B1.draft: 1 hedge found ($lower), BLOCK allows 0"
done

pr_validate_is hedge-phrase-plus-term "a phrase hedge and another term are two hedges, not three" \
  'doc["items"]["N1"]["draft"] = "Small one, it seems unclear what tmp holds?"' \
  'interpretation.json: items.N1.draft: 2 hedges found (it seems, unclear), NIT allows 1'

pr_validate_is hedge-not-terms "'could', 'would', 'should' and a word that only contains a term are not hedges" \
  'doc["items"]["B1"]["draft"] = "The rounding gap seemingly disappears: could we assert 25.005, and would a caller still send it, and should it drop the key?"' \
  ''

pr_validate_is hedge-phrase-in-span "a phrase hedge inside an inline code span is not counted" \
  'doc["items"]["H1"]["draft"] = "Add the assertion for 25.005; the `it seems` wording can go."' \
  ''

pr_validate_is hedge-in-block-new "a hedge of the vocabulary inside a fenced code block is not counted" \
  'doc["items"]["H1"]["draft"] = "Add the boundary assertion for 25.005?\n```ts\n// it appears the helper rounds down\nconst x = roundCents(25.005);\n```"' \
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

# The per-item decision (schema v2): every item carries no_match_reason, and an item with candidate comments and no
# existing_comment says why none of them is the finding.
pr_render_rejected reason-missing "an item without the no_match_reason key is rejected" \
  'del doc["items"]["L1"]["no_match_reason"]' \
  'code-review: interpretation.json: items.L1: missing key "no_match_reason"'

pr_render_rejected reason-misspelt "a misspelt candidates key is still an unknown key" \
  'doc["items"]["L1"]["candidate"] = [9001]' \
  'code-review: interpretation.json: items.L1: unknown key "candidate"'

pr_golden_file="$FIX/pablo-code-review/pipeline/expected-report.md"
pr_render_accepted candidates-copied "a candidates list copied from the template is accepted" \
  'doc["items"]["L1"]["candidates"] = [{"id": 1}, "free text"]
doc["items"]["H1"]["candidates"] = []'
want "pablo-code-review render: a candidates list is never read: the report equals the golden" && \
  pr_report "pablo-code-review render: a candidates list is never read: the report equals the golden" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_c_root/render-candidates-copied/acme-widget-pr12-r1.md" "$pr_golden_file" && echo 1 || echo 0)" \
  "exit $status, $(diff "$pr_golden_file" "$pr_c_root/render-candidates-copied/acme-widget-pr12-r1.md" 2>&1 | head -10)"

pr_validate_is decision-two "an item with six candidates, no match and no reason is refused with the count" \
  'doc["items"]["G1"]["no_match_reason"] = None' \
  'interpretation.json: items.G1.no_match_reason: must be a single non-empty line when existing_comment is null and the item has 6 candidate comments'

pr_validate_is decision-one "the count line is singular for one candidate" \
  'doc["items"]["B1"]["no_match_reason"] = None
comments["candidates"]["B1"] = [9004]' \
  'interpretation.json: items.B1.no_match_reason: must be a single non-empty line when existing_comment is null and the item has 1 candidate comment'

pr_validate_is decision-not-checked "comments that were not checked ask for no decision" \
  'comments["status"] = "not_checked"
doc["items"]["H2"]["existing_comment"] = None
for entry in doc["items"].values():
    entry["no_match_reason"] = None' \
  ''

pr_validate_is reason-beside-match "a reason beside an existing_comment is refused" \
  'doc["items"]["H2"]["no_match_reason"] = "None of them says this."' \
  'interpretation.json: items.H2.no_match_reason: must be null when existing_comment is set'

for pr_bad_reason in '""' '"  "' '"a\nb"' '7'; do
  pr_validate_is "reason-shape-$pr_bad_reason" "a no_match_reason of $pr_bad_reason is not one non-empty line" \
    "doc[\"items\"][\"G1\"][\"no_match_reason\"] = $pr_bad_reason" \
    'interpretation.json: items.G1.no_match_reason: must be null or a single non-empty line'
done

pr_validate_is reason-without-candidates "a reason on an item with no candidates is accepted" \
  'doc["items"]["H1"]["no_match_reason"] = "Nothing earlier touches the rounding helper."' \
  ''

pr_render_rejected decision-render "render refuses an item with candidates and no decision, and writes no report" \
  'doc["items"]["G1"]["no_match_reason"] = None' \
  'code-review: interpretation.json: items.G1.no_match_reason: must be a single non-empty line when existing_comment is null and the item has 6 candidate comments'

pr_render_accepted decision-golden "a round that decides every item renders" 'pass'
want "pablo-code-review render: the reasons reach neither the report nor the page" && \
  pr_report "pablo-code-review render: the reasons reach neither the report nor the page" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_c_root/render-decision-golden/acme-widget-pr12-r1.md" "$pr_golden_file" && ! grep -qF 'No earlier comment' "$pr_c_root/render-decision-golden/acme-widget-pr12-r1.md" "$pr_c_root/render-decision-golden/acme-widget-pr12-r1.html" && echo 1 || echo 0)" \
  "exit $status"

pr_render_rejected schema-value "a v1 file is refused with the line naming v2" \
  'doc["schema"] = "pablo-code-review/interpretation/v1"' \
  'code-review: interpretation.json: schema: must be "pablo-code-review/interpretation/v2"'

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

# A round whose optional items carry no draft reaches its report and its page: the explanation of such an item keeps its
# title and leaves the draft comment out, where the old contract could not write that round at all.
pr_render_accepted draft-optional "a round whose LOW, NIT, GAP and QUESTION items carry no draft renders" \
  'for name in ("L1", "N1", "G1", "Q4"):
    doc["items"][name]["draft"] = None'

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

# The draft is required for BLOCK, HIGH and MEDIUM, optional for LOW, NIT, GAP and QUESTION and forbidden for FYI: the policy
# table of Severity is the one place that names it, and `item_problems` reads it from there.
pr_policy="$(pr_py 'sys.path.insert(0, sys.argv[2]); from report_parsers import Severity; print("|".join(s.name + ":" + str(s.draft_required) + ":" + str(getattr(s, "draft_allowed", None)) for s in Severity))' "$ROOT/skills/coding/pablo-code-review/scripts")"
pr_report "pablo-code-review render: the severity policy carries the draft as required for BLOCK, HIGH and MEDIUM, allowed for LOW, NIT, GAP and QUESTION and forbidden for FYI" \
  "$([ "$pr_policy" = "BLOCK:True:True|HIGH:True:True|MEDIUM:True:True|LOW:False:True|NIT:False:True|GAP:False:True|QUESTION:False:True|FYI:False:False" ] && echo 1 || echo 0)" \
  "the policy of a severity carries no draft_allowed, or it names another severity as one that admits a draft; got '$pr_policy'"

pr_fyi_draft="$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; item = {"id": "F1", "severity": "FYI", "locations": []}; entry = {"explanation": "one line", "example": None, "fix": None, "draft": "Ask for the changelog entry here.", "existing_comment": None, "no_match_reason": None}; print("|".join(review_render.item_problems("F1", entry, item, None)))' "$ROOT/skills/coding/pablo-code-review/scripts")"
pr_report "pablo-code-review render: a draft on a FYI item is rejected by the item rules themselves" \
  "$([ "$pr_fyi_draft" = 'interpretation.json: items.F1.draft: must be null for FYI' ] && echo 1 || echo 0)" \
  "the item rules of a FYI item say nothing about its draft, or they ask for another reason to reject it; got '$pr_fyi_draft'"

# The login that already raised the comment of each item, by item id: the one of the author the comments.json holds for the
# comment the item points at, null when that comment carries no author, nothing on a round that admits no posting or holds
# no comments.
pr_postit_raised_got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_r_base" <<'RAISED'
import json, sys
sys.path.insert(0, sys.argv[1])
import review_render
manifest = json.load(open(sys.argv[2] + "/manifest.json"))
items_doc = json.load(open(sys.argv[2] + "/items.json"))
interpretation = json.load(open(sys.argv[2] + "/interpretation.json"))
comments = json.load(open(sys.argv[2] + "/comments.json"))
print(json.dumps(review_render.raised_by(manifest, items_doc, interpretation, comments), sort_keys=True))
anonymous = json.loads(json.dumps(comments))
for comment in anonymous["comments"]:
    comment["author"] = None
print(json.dumps(review_render.raised_by(manifest, items_doc, interpretation, anonymous), sort_keys=True))
rng = {**manifest, "target": {**manifest["target"], "kind": "range"}}
print(json.dumps(review_render.raised_by(rng, items_doc, interpretation, comments), sort_keys=True))
print(json.dumps(review_render.raised_by(manifest, items_doc, interpretation, None), sort_keys=True))
RAISED
)"
pr_postit_raised_want='{"H2": "jdoe"}
{"H2": null}
{}
{}'
pr_report "pablo-code-review render: the page learns who raised the comment of each item already raised: the login of its author, null when the comment has none, and nothing on a round that admits no posting or holds no comments" \
  "$([ "$pr_postit_raised_got" = "$pr_postit_raised_want" ] && echo 1 || echo 0)" \
  "the logins of the raised items miss one, name an item that was not raised, or name one on a round that admits no posting; got '$pr_postit_raised_got'"

pr_report "pablo-code-review render: the docstring of render_html says the page posts the checked comments through serve, and names no clipboard" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; text = (review_render.render_html.__doc__ or "").lower(); print(1 if "post" in text and "serve" in text and "clipboard" not in text else 0)' "$ROOT/skills/coding/pablo-code-review/scripts")" \
  "the docstring of render_html does not say the page posts, does not name serve, or still names the clipboard"

# pr_script_diff <page> <bare page>: 1 when the page carries the element of the payload, the element of the items already
# raised and the element of the suggestions, each once, and exactly three script elements and three closing elements more than the same page without them,
# whatever else the page loads; a fourth one, the optional postit-offdiff, is allowed once and counted.
pr_script_diff() {
  pr_py 'page, bare = open(sys.argv[2]).read(), open(sys.argv[3]).read()
extra = 3 + page.count("id=\"postit-offdiff\"")
print(1 if page.count("id=\"postit-offdiff\"") <= 1 and page.count("<script") == bare.count("<script") + extra and page.count("</script") == bare.count("</script") + extra
      and page.count("id=\"postit\"") == 1 and page.count("id=\"postit-raised\"") == 1 and page.count("id=\"postit-suggestions\"") == 1
      and "id=\"postit\"" not in bare and "id=\"postit-raised\"" not in bare and "id=\"postit-suggestions\"" not in bare and "postit-blocked" not in page else 0)' "$1" "$2"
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
pr_detail_of() { awk -v id="$1" '$0 ~ "^### " id " " {inside = 1; print; next} /^### / {inside = 0} inside' "$2"; }
pr_report "pablo-code-review render: the detail of H2 says it was raised from MEDIUM, directly under its heading and sources" \
  "$([ "$(pr_detail_of H2 "$pr_rep" | sed -n 1,4p)" = "### H2 HIGH order.ts:12: The catch block returns an empty total
Sources: code-qa F2 (LOW); code-reviewer F2 (MEDIUM)
Locations: [order.ts:10-14]($pr_blob/src/order.ts#L10-L14), [order.ts:12]($pr_blob/src/order.ts#L12)
Converged: raised from MEDIUM" ] && [ "$(grep -c '^Converged:' "$pr_rep")" = 1 ] && echo 1 || echo 0)" \
  "$(pr_detail_of H2 "$pr_rep" | head -6)"
pr_report "pablo-code-review render: the detail of B1 has no Converged line" \
  "$([ -n "$(pr_detail_of B1 "$pr_rep")" ] && ! pr_detail_of B1 "$pr_rep" | grep -q 'Converged:' && echo 1 || echo 0)" \
  "$(pr_detail_of B1 "$pr_rep" | head -6)"
pr_report "pablo-code-review render: the html payload carries the Converged line of H2 and of no other item" \
  "$(pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a is not None and a.count('Converged: raised from MEDIUM') == 1 and a.count('Converged:') == 1 else 0)" "$pr_html_payload" "$pr_html")" "payload lost or repeated the Converged line"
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

# One analyzer of the CSS of the page, shared by every case of the style layer: css_rules walks the sheet in source order,
# nested at-rules included, and css_declarations folds the plain rules into selector -> declarations.
pr_css_analyzer='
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
'

# The style layer of the page: it declares its own vertical rhythm instead of inheriting the one typebase.css sets in rem,
# and no declaration reaches for !important to win the cascade.
pr_style_check="$pr_css_analyzer"'
def edges(declared):
    if "margin" in declared:
        parts = declared["margin"].split()
        return parts[0], parts[2] if len(parts) > 2 else parts[0]
    return declared.get("margin-top", "0"), declared.get("margin-bottom", "0")

def stands(value):
    return value not in ("0", "0px", "0rem", "0em", "0%")

def check(path):
    page = open(path).read()
    style = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
    rules = css_declarations(style)
    if "!important" in style:
        return 0
    if not all("line-height" in rules.get(tag, {}) for tag in ("h1", "h2", "h3")):
        return 0
    if not all(all(stands(edge) for edge in edges(rules.get(tag, {}))) for tag in ("h2", "h3")):
        return 0
    return 1 if all(all(stands(edge) for edge in edges(rules.get(tag, {}))) for tag in ("p", "ul", "ol")) else 0
'
pr_report "pablo-code-review render: the style layer rules the vertical rhythm of h1, h2, h3, p and ul, ol, without !important" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_style_check" "$pr_html")" "a heading keeps its inherited line-height or a block keeps a zero margin"

# typebase.css@0.5.1 declares `table td, table th` and `ul li, ol li`, two elements each, which outranks a rule of one element
# whatever its position: the layer of the page has to declare its cells and its list items over the same two elements.
pr_cascade_check="$pr_css_analyzer"'
def weight(selector):
    ids = len(re.findall(r"#[\w-]+", selector))
    rest = re.sub(r"#[\w-]+", " ", selector)
    classes = len(re.findall(r"[.:][\w-]+|\[[^\]]*\]", rest))
    return (ids, classes, len(re.sub(r"[.:][\w-]+|\[[^\]]*\]|[>+~]", " ", rest).split()))

def wins(rules, sheet, prop, value):
    target = sheet.split()[-1]
    found = [(weight(sel), decl[prop]) for sel, decl in rules.items() if sel.split()[-1] == target and prop in decl]
    if not found:
        return 0
    top = max(seen for seen, _ in found)
    return 1 if top >= weight(sheet) and all(declared == value for seen, declared in found if seen == top) else 0

def check(style, sheet, wanted):
    if "!important" in style:
        return 0
    rules = css_declarations(style)
    return 1 if all(wins(rules, sheet, prop, value) for prop, value in wanted) else 0
'
pr_report "pablo-code-review render: the style layer outranks typebase on the cells: the padding and the line-height of td and th stand, without !important" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE, "table td", [("padding", ".3rem .6rem"), ("line-height", "1.45")]) and check(review_render.HTML_STYLE, "table th", [("padding", ".3rem .6rem"), ("line-height", "1.45")]))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_cascade_check")" "a cell rule of one element loses to typebase's table td, or the padding or the line-height of the cells changed"
pr_report "pablo-code-review render: the style layer outranks typebase on the list items: the line-height of ul li and ol li stands, without !important" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE, "ul li", [("line-height", "1.55")]) and check(review_render.HTML_STYLE, "ol li", [("line-height", "1.55")]))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_cascade_check")" "a list item rule of one element loses to typebase's ul li, or the line-height of the items changed"

# The design tokens of the report: one colour per severity, in the light scheme and in the dark one.
pr_token_check="$pr_css_analyzer"'
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    bodies = [body.replace(" ", "") for head, body in css_rules(style) if ":root" in [part.strip() for part in head.split(",")]]
    names = ["block", "high", "medium", "low", "nit", "gap", "question", "fyi"]
    if len(bodies) != 2:
        return 0
    return 1 if all(all("--s-" + name + ":" in body for name in names) for body in bodies) else 0
'
pr_report "pablo-code-review render: the page style declares the eight severity tokens in :root and in the dark block" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_token_check" "$pr_html")" "a severity token is missing from :root or from the dark block"

# The findings tables: a head that stays in place while the table scrolls, and rows that alternate and answer the pointer.
pr_table_check="$pr_css_analyzer"'
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    rules = {}
    for head, body in css_rules(style):
        if not head.startswith("@"):
            rules.setdefault(head, body)
    head_rule = rules.get("thead th", "").replace(" ", "")
    stripes = [key for key in rules if key.startswith("tbody tr:nth-child(") and ("even" in key or "odd" in key)]
    hover = [key for key in rules if key.startswith("tbody tr:hover")]
    return 1 if "position:sticky" in head_rule and stripes and hover else 0
'
pr_report "pablo-code-review render: the page style pins the table head, alternates the rows and answers the row hover" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_table_check" "$pr_html")" "thead th is not sticky or the rows neither alternate nor answer the pointer"

# The cells that break a row in two: the sources and the location of a finding never wrap, and the title takes what is left.
pr_nowrap_check='
def check(style):
    def one_line(cell):
        return re.search(r"[.]" + cell + r"[^{}]*\{[^{}]*white-space:\s*nowrap", style) is not None
    return 1 if one_line("source-cell") and one_line("place-cell") else 0
'
pr_report "pablo-code-review render: the style layer declares white-space: nowrap for the sources and the location cells" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_nowrap_check")" "the sources or the location cell still wraps"

# Every checkbox of the page is drawn by the sheet: appearance none, a box of the --box token (1.6rem), a thick border in the
# foreground token, a tick drawn with a pseudo-element and no image, a filled accent when checked, a focus ring, a hover, and a
# disabled state that stays legible (opacity not below .55, dashed border, not-allowed cursor). Both schemes carry the tokens.
pr_postit_box_check="$pr_css_analyzer"'
def number(value):
    found = re.search(r"([0-9]*[.]?[0-9]+)", value or "")
    return float(found.group(1)) if found else 0.0

def check(style):
    if "!important" in style:
        return 0
    rules = css_declarations(style)
    pick = lambda selector: rules.get("input[type=checkbox]" + selector, {})
    box, tick, on, ontick = pick(""), pick("::after"), pick(":checked"), pick(":checked::after")
    focus, off, hover = pick(":focus-visible"), pick(":disabled"), pick(":hover:not(:disabled)")
    light, _, dark = style.partition("@media (prefers-color-scheme: dark)")
    size = re.search(r"--box:\s*([0-9.]+)rem", light)
    if not size or not 1.5 <= float(size.group(1)) <= 1.8 or "--box:" in dark:
        return 0
    if box.get("appearance") != "none" or box.get("-webkit-appearance") != "none":
        return 0
    if box.get("width") != "var(--box)" or box.get("height") != "var(--box)":
        return 0
    border = box.get("border", "")
    if "var(--fg)" not in border or "solid" not in border or number(border) < 0.15 or "rem" not in border:
        return 0
    if tick.get("content") != "\"\"" or "rotate" not in tick.get("transform", "") or tick.get("opacity") != "0":
        return 0
    if ontick.get("opacity") != "1" or on.get("background") != "var(--accent)" or "var(--accent)" not in on.get("border-color", ""):
        return 0
    if "var(--accent)" not in focus.get("outline", "") or "border-color" not in hover:
        return 0
    if not 0.55 <= number(off.get("opacity")) < 1 or off.get("border-style") != "dashed" or off.get("cursor") != "not-allowed":
        return 0
    if "url(" in style:
        return 0
    return 1 if all(token in dark for token in ("--fg:", "--bg:", "--accent:")) else 0
'
pr_report "pablo-code-review render: the style layer draws every checkbox of the page with its own CSS: appearance none, the box token, a thick border, a drawn tick, a checked, focus, hover and legible disabled state, in both schemes and without an image or !important" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_postit_box_check")" "a checkbox rule misses appearance none, the --box size, the thick border, the CSS tick, the checked fill, the focus ring, the hover, or the disabled opacity/dashed/not-allowed, or the sheet carries an image or !important"

# The box of an item the payload left out stays in its row, so the rows read alike: it is dashed and dimmed without going
# below .55, which keeps it legible, and it tells the pointer it takes no click.
pr_postit_off_check='
def check(style):
    if "!important" in style:
        return 0
    found = re.search(r"input\[type=checkbox\]:disabled\s*\{([^}]*)\}", style)
    if not found:
        return 0
    body = found.group(1).replace(" ", "")
    opacity = re.search(r"opacity:([.0-9]+)", body)
    return 1 if opacity and 0.55 <= float(opacity.group(1)) < 1 and "cursor:not-allowed" in body and "border-style:dashed" in body else 0
'
pr_report "pablo-code-review render: the style layer dashes and dims the box of an item the payload left out without losing legibility and tells the pointer so, without !important" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_postit_off_check")" "the box of an item the payload left out is dimmer than .55, is not dashed, or looks like one that can be posted, or the layer reaches for !important"

# The review button of the finding modal is large and prominent in both states, and a disabled one stays legible without
# opacity; the hit area of a box is 44px where the layout allows (the cell and the suggestion label carry the padding).
pr_review_button_style_check="$pr_css_analyzer"'
def number(value):
    found = re.search(r"([0-9]*[.]?[0-9]+)", value or "")
    return float(found.group(1)) if found else 0.0

def check(style):
    rules = css_declarations(style)
    button, marked, off = rules.get(".finding-review", {}), rules.get(".finding-review.marked", {}), rules.get(".finding-review:disabled", {})
    cell, label = rules.get(".postit-cell", {}), rules.get(".postit-suggest-label", {})
    if not button or number(button.get("min-height")) < 2.75 or "rem" not in button.get("min-height", "") or button.get("font-size") != "1rem":
        return 0
    if button.get("background") != "var(--accent)" or not marked.get("background") or marked.get("background") == button.get("background"):
        return 0
    if off.get("cursor") != "not-allowed" or off.get("border-style") != "dashed" or "opacity" in off:
        return 0
    pad = re.findall(r"([0-9.]+)rem", cell.get("padding-left", "") + " " + cell.get("padding-right", ""))
    if len(pad) != 2 or min(float(x) for x in pad) < 0.6:
        return 0
    return 1 if number(label.get("min-height")) >= 2.45 and "rem" in label.get("min-height", "") and "!important" not in style else 0
'
pr_report "pablo-code-review render: the style layer makes the review button large in both states, legible when disabled, and gives the post cell and the suggestion label a 44px hit area" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_review_button_style_check")" "the review button is small, has no marked state, fades to illegible when disabled, or the post cell and the suggestion label offer less than 44px"

pr_raised_tag_check='
def check(style):
    found = re.search(r"[.]raised-tag\s*\{([^}]*)\}", style)
    declarations = [one.strip() for one in found.group(1).split(";") if one.strip()] if found else []
    nowrap = any(re.fullmatch(r"white-space\s*:\s*nowrap", one) for one in declarations)
    return 1 if declarations and nowrap and "!important" not in style else 0
'
pr_report "pablo-code-review render: the style layer carries a rule for the raised tag with a body that keeps it on one line, without !important" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_raised_tag_check")" "the sheet has no .raised-tag rule, its body is empty or keeps the tag from staying on one line, or the layer reaches for !important"

# The printed page: the sticky bar is noise on paper and every section goes out open.
pr_print_check="$pr_css_analyzer"'
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    bodies = [body for head, body in css_rules(style) if head == "@media print"]
    if not bodies:
        return 0
    body = bodies[0]
    hidden = re.search(r"[.]bar[^{}]*\{[^{}]*display:\s*none", body)
    shown = re.search(r"details[^{}]*\{[^{}]*display:\s*block", body)
    return 1 if hidden and shown else 0
'
pr_report "pablo-code-review render: the page style carries a print block that hides the bar and opens the details" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_print_check" "$pr_html")" "no print block, or it keeps the bar or a closed section"

# The confirm dialog of the posting has a rule of its own and the print block hides it like the bar; the field of the old
# copy fallback has no rule left.
pr_confirm_style_check="$pr_css_analyzer"'
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    rules = css_declarations(style)
    if not rules.get(".postit-confirm") or any("postit-fallback" in selector for selector in rules) or "!important" in style:
        return 0
    bodies = [body for head, body in css_rules(style) if head == "@media print"]
    return 1 if bodies and re.search(r"[.]postit-confirm[^{}]*\{[^{}]*display:\s*none", bodies[0]) else 0
'
pr_report "pablo-code-review render: the page style gives the confirm dialog a rule, hides it in the print block and carries no fallback field rule" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_confirm_style_check" "$pr_html")" "the style has no .postit-confirm rule, still has .postit-fallback or !important, or the print block keeps the dialog"

# The explanation of an item reads as a block: a surface, a padding and the left edge of its severity, not bare text beside an edge.
pr_finding_check='
def check(style):
    found = re.search(r"(?:^|\n)[.]finding \{([^{}]*)\}", style)
    if not found:
        return 0
    body = found.group(1)
    padding = re.search(r"padding:\s*([^;]+)", body)
    if not padding or padding.group(1).strip() in ("0", "0px", "0rem", "0em"):
        return 0
    return 1 if re.search(r"background:\s*var[(]--surface[)]", body) and re.search(r"border-left:[^;]*var[(]--sev", body) else 0
'
pr_report "pablo-code-review render: the style layer paints the explanation of an item as a block with a surface, a padding and its left edge" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_finding_check")" "the explanation keeps a bare left edge, with no surface or no padding"

# The code of a block inside an explanation reads as its own surface, apart from the card, and keeps its border and its radius.
pr_finding_pre_check="$pr_css_analyzer"'
def token(scope, name):
    found = re.search(r"--" + re.escape(name) + r":\s*([^;}]+)", scope)
    return found.group(1).strip() if found else ""

def background(declared):
    found = re.search(r"var\(--([A-Za-z0-9-]+)\)", declared.get("background", ""))
    return found.group(1) if found else ""

def check(path):
    page = open(path).read()
    found = re.search(r"<style>(.*?)</style>", page, re.S)
    if not found:
        return 0
    style = found.group(1)
    rules = css_declarations(style)
    card, block, outer = rules.get(".finding", {}), rules.get(".finding pre", {}), rules.get("pre", {})
    if not card or not block or not outer:
        return 0
    if not ("border" in outer and "border-radius" in outer):
        return 0
    if any(re.search(r"^(none|0)", block[prop]) for prop in ("border", "border-radius") if prop in block):
        return 0
    card_token, block_token = background(card), background(block)
    if not card_token or not block_token or card_token == block_token:
        return 0
    light, _, dark = style.partition("@media (prefers-color-scheme: dark)")
    mine = [token(light, block_token), token(dark, block_token)]
    theirs = [token(light, card_token), token(dark, card_token)]
    return 1 if all(mine) and all(theirs) and mine[0] != theirs[0] and mine[1] != theirs[1] else 0
'
pr_report "pablo-code-review render: the code block inside an explanation carries its own surface, apart from the card, in the light scheme and in the dark one" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_finding_pre_check" "$pr_html")" "a block of code inside an explanation carries no background rule of its own, or it does not contrast with the card in one scheme"

# The script of the page: the three decorations the report needs, and main() runs each of them.
pr_script_check='
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    wanted = ["severityChips", "headerGrid", "diffBlocks"]
    if not js or not all(re.search(r"function " + name + r"\(", js) for name in wanted):
        return 0
    body = block(js, "main")
    return 1 if all(name + "();" in body for name in wanted) else 0
'
pr_report "pablo-code-review render: the page script adds the severity chips, the header grid and the diff colouring, and main runs all three" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_script_check" "$pr_html")" "a decoration is missing from the script or main never runs it"

# The severity of a row is the datum the report is read for: its own chip per level, painted as a pill, not bold text in a cell.
pr_severity_check="$pr_css_analyzer"'
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js or "severityChip(" not in block(js, "decorateTables"):
        return 0
    chip = block(js, "severityChip")
    if not re.search(r"[\"]sev sev-[\"]", chip) or "toLowerCase()" not in chip or "replaceChildren(" not in chip:
        return 0
    style = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
    effective = {prop for selector, declared in css_declarations(style).items() if ".sev" in [part.strip() for part in selector.split(",")] for prop in declared}
    return 1 if all(prop in effective for prop in ("border-radius", "background", "color")) else 0
'
pr_report "pablo-code-review render: the script emits the severity of a row as its chip per level and the layer paints it with a radius, a background and its colour" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_severity_check" "$pr_html")" "the severity is still text in the cell, or the chip of a level carries no radius, background or colour"

# The chip of the header and the severity of a row are the same pill: one rule carries what the two have in common and
# each keeps a modifier of its own, so the radius, the weight and the casing of a pill are written once.
pr_pill_check="$pr_css_analyzer"'
def rules(style):
    found = []
    for head, body in css_rules(style):
        if head.startswith("@"):
            continue
        selectors = [sel.strip() for sel in head.split(",")]
        props = [part.split(":", 1)[0].strip() for part in body.split(";") if ":" in part]
        found.append((selectors, props))
    return found

def check(style):
    if "!important" in style:
        return 0
    shared = [props for selectors, props in rules(style) if ".chip" in selectors and ".sev" in selectors]
    if len(shared) != 1:
        return 0
    recipe = set(shared[0])
    if not {"display", "border-radius", "font-weight", "text-transform", "white-space"} <= recipe:
        return 0
    modifiers = {name: [props for selectors, props in rules(style) if selectors == [name]] for name in (".chip", ".sev")}
    if not all(len(alone) == 1 for alone in modifiers.values()):
        return 0
    return 1 if all(set(alone[0]) - recipe for alone in modifiers.values()) else 0
'
pr_report "pablo-code-review render: the chip of the header and the severity of a row share one pill rule and keep a modifier each" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_pill_check")" "a pill keeps its own copy of the shared recipe, or the two share no rule at all"

pr_report "pablo-code-review render: the module docstring names the selection of the postit beside the interpretation and the mermaid block" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; text = (review_render.__doc__ or "").lower(); print(1 if all(word in text for word in ("interpretation.json", "mermaid", "selection")) else 0)' "$ROOT/skills/coding/pablo-code-review/scripts")" "the module docstring still promises only the interpretation.json and the mermaid block"

# The colouring of a diff fragment: it reads the markers of a fragment, never a fix block, and it writes text, never markup.
pr_diff_check='
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js or js.count("innerHTML") != 1:
        return 0
    painted = block(js, "diffBlocks")
    highlighted = block(js, "highlightCode")
    painter = block(js, "paintDiff")
    if "isFragment(" not in painted or "isFragment(" not in highlighted:
        return 0
    if "mermaid" not in painted:
        return 0
    if "textContent" not in painter or "innerHTML" in painter:
        return 0
    return 1 if "escapeHtml(token.text) + " in js and "</code></pre>" in js else 0
'
pr_report "pablo-code-review render: the diff colouring reads fragments alone, leaves the fix blocks to the highlighter and writes text" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_diff_check" "$pr_html")" "the colouring reaches a block that is no fragment, or it writes markup"

# The Findings groups of the page open with the page; the other sections keep the state they had.
pr_grouped_check='
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    script = scripts[-1] if scripts else ""
    grouped = block(script, "grouped")
    calls = [call.strip() for call in re.findall(r"details\(([^()]*)\)", grouped)]
    if not calls or not all(call.split(",")[-1].strip() == "true" for call in calls):
        return 0
    section = block(script, "section")
    if "grouped(heading, nodes)" not in section:
        return 0
    return 1 if "details(rest[0], rest.slice(1), false)" in section else 0
'
pr_report "pablo-code-review render: the Findings groups of the page open with the page and the other sections keep theirs" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_grouped_check" "$pr_html")" "a Findings group is emitted closed or another section changed its state"

# The count of a group reads apart from its label: a separator sits between the two, so no engine ever glues them.
pr_group_count_check='
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    body = block(js, "groupCount")
    join = re.search(r"[\"]group-count[\"],\s*[\"]([^\"]*)[\"][ ]*[+]", body)
    return 1 if join and re.search(r"\S", join.group(1)) and "countFindings(" in body else 0
'
pr_report "pablo-code-review render: the summary of a group separates its label from its count" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_group_count_check" "$pr_html")" "the count of a group is appended with no separator before it"

# The metadata line of an explanation reads as three data: a separator sits between the id, the severity and the place.
pr_finding_sep_check='
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def split(node):
    parts, depth, current = [], 0, ""
    for char in node:
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current.strip())
    return parts

def nodes(body):
    marker = "heading.replaceChildren("
    if marker not in body:
        return []
    inner = body[body.index(marker) + len(marker):]
    depth, at = 1, 0
    while at < len(inner) and depth:
        depth += {"(": 1, ")": -1}.get(inner[at], 0)
        at += 1
    return split(inner[:at - 1]) if depth == 0 else []

def kind(node):
    if not node.startswith("span("):
        return "other"
    if "f-id" in node:
        return "id"
    if "sev sev-" in node:
        return "sev"
    if "f-place" in node:
        return "place"
    if "f-title" in node:
        return "title"
    if re.search(r"span\(.*,\s*\"[^\"]*\S[^\"]*\"\s*\)$", node):
        return "sep"
    return "other"

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    parts = nodes(block(js, "findingBlocks"))
    if len(parts) < 5:
        return 0
    return 1 if [kind(node) for node in parts[:5]] == ["id", "sep", "sev", "sep", "place"] else 0
'
pr_report "pablo-code-review render: the metadata line of an explanation separates the id, the severity and the place" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_finding_sep_check" "$pr_html")" "the id, the severity and the place of an explanation are emitted with no separator between them"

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
pr_agents_line="- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, tests-reviewer BLOCK"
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
  "$([ -f "$pr_rep" ] && ! grep -qx '\*\*code-qa F1\*\*' "$pr_rep" && ! grep -q '^- Failure scenario: ' "$pr_rep" && echo 1 || echo 0)" "member fields present"
pr_report "pablo-code-review findings: the mechanical report still carries the fields of each agent" \
  "$(grep -qxF -- '**code-qa F1**' "$FIX/pablo-code-review/pipeline/expected-findings.md" && echo 1 || echo 0)" "member fields missing"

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

# The published report groups its rows: a section per source, Convergent for the items more than one agent marked.
pr_render_expr "a finding lands in the section of its single source, Convergent with two or three sources, and keeps its raw source otherwise" \
  '",".join(review_render.report_section({"sources": sources}) for sources in (["code-reviewer"], ["code-qa"], ["tests-reviewer"], ["code-qa", "code-reviewer"], ["code-qa", "code-reviewer", "tests-reviewer"], ["security-scanner"]))' \
  'Code-review,Code-QA,Test-review,Convergent,Convergent,security-scanner'

# A section lists its rows by severity and then by the number of the id: B2 comes before B10.
pr_order_check='
import sys
sys.path.insert(0, sys.argv[2])
import review_render
items_doc = {"items": [
    {"id": name, "severity": tier, "location": "\u2014", "locations": [], "sources": ["code-qa"], "title": name}
    for name, tier in (("B10", "BLOCK"), ("B2", "BLOCK"), ("H3", "HIGH"))
]}
body = review_render.findings_body(review_render.report_order(items_doc), review_render.Places({}, None, "abc123"))
rows = [
    line.split(" | ")[0].lstrip("| ")
    for line in body.split("\n")
    if line.startswith("| ") and not line.startswith("| ID ") and not line.startswith("|---")
]
print(1 if rows == ["B2", "B10", "H3"] else 0)
'
pr_report "pablo-code-review render: inside a section the rows follow severity and then the number of the id, so B2 comes before B10" \
  "$(pr_py "$pr_order_check" "$ROOT/skills/coding/pablo-code-review/scripts")" "rows out of order"

# A section with no row is left out, and a round with no finding keeps its heading and its line.
pr_groups_check='
import sys
sys.path.insert(0, sys.argv[2])
import review_render
def groups(path):
    lines = open(path).read().split("\n")
    at = lines.index("## Findings") + 1
    found = []
    while at < len(lines):
        if lines[at].startswith("## ") or lines[at].startswith("### FYI"):
            break
        if lines[at].startswith("### "):
            found.append(lines[at][4:])
        at += 1
    return found
empty = review_render.findings_block([], review_render.Places({}, None, "abc123"))
print(1 if groups(sys.argv[3]) == ["Convergent", "Code-QA", "Test-review"] and groups(sys.argv[4]) == ["Convergent", "Code-review", "Code-QA", "Test-review"] and empty == "## Findings\nNo findings." else 0)
'
pr_report "pablo-code-review render: a section with no row of a shown tier is left out, and a round with no finding keeps the heading and No findings." \
  "$(pr_py "$pr_groups_check" "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_rep" "$pr_rep_all")" "sections differ from the tiers the report shows"

pr_report "pablo-code-review render: --add writes only the sections of the tiers it brings and no Findings heading" \
  "$([ -f "$pr_rep_add" ] && ! grep -q '^## Findings' "$pr_rep_add" && ! grep -qx '### Convergent' "$pr_rep_add" && [ "$(grep -c '^### Code-review$' "$pr_rep_add")" = 1 ] && [ "$(grep -c '^### Code-QA$' "$pr_rep_add")" = 1 ] && [ "$(grep -c '^### Test-review$' "$pr_rep_add")" = 1 ] && echo 1 || echo 0)" \
  "sections: $(grep '^##\|^### ' "$pr_rep_add" 2>/dev/null | head -6)"

# The id of every non-FYI item is listed once, and only once, among the sections.
pr_once_check='
import sys
lines = open(sys.argv[2]).read().split("\n")
at = lines.index("## Findings") + 1
sections, rows = [], []
while at < len(lines):
    line = lines[at]
    if line.startswith("## ") or line.startswith("### FYI"):
        break
    if line.startswith("### "):
        sections.append(line[4:])
    elif line.startswith("| ") and not line.startswith("| ID ") and not line.startswith("|---"):
        rows.append(line.split(" | ")[0].lstrip("| "))
    at += 1
grouped = len(sections) == 4 and lines[lines.index("## Findings") + 1].startswith("### ")
print(1 if grouped and sorted(rows) == sorted(["B1", "H1", "H2", "L1", "L2", "N1", "G1", "G2", "Q1", "Q2", "Q3", "Q4"]) and len(rows) == len(set(rows)) else 0)
'
pr_report "pablo-code-review render: every non-FYI id sits in exactly one section of the report" \
  "$(pr_py "$pr_once_check" "$pr_rep_all")" "ids: $(sed -n '/^## Findings/,/^$/p' "$pr_rep_all" 2>/dev/null | head -20)"

# The mechanical report keeps its single table: its reader parses one list of ids, severities and locations.
pr_mech="$pr_c_root/mechanical"
mkdir -p "$pr_mech"
cp -R "$pr_g/w" "$pr_mech/w"
python3 "$code_review" findings "$pr_mech/w" > "$pr_mech/out" 2>&1
pr_mech_report="$pr_mech/acme-widget-pr12-r1-findings.md"
pr_report "pablo-code-review findings: the mechanical report keeps one single table and no section heading" \
  "$([ -s "$pr_mech_report" ] && [ "$(grep -c '^| ID | Severity | Location | Sources | Title |$' "$pr_mech_report")" = 1 ] && [ "$(grep -cE '^\| [A-Z][0-9]+ \| (BLOCK|HIGH|MEDIUM|LOW|NIT|GAP|QUESTION) \|' "$pr_mech_report")" = 12 ] && ! grep -q '^### Convergent$' "$pr_mech_report" && ! grep -q '^### Code-review$' "$pr_mech_report" && ! grep -q '^### Test-review$' "$pr_mech_report" && echo 1 || echo 0)" \
  "mechanical report grouped or short: $(grep -c '^| ' "$pr_mech_report" 2>/dev/null) table lines, $(cat "$pr_mech/out" 2>/dev/null)"

pr_report "pablo-code-review render: the html keeps the Findings heading and gives each group its own collapsible block" \
  "$(grep -q 'if (title === "Findings") return grouped(heading, nodes);' "$pr_html" && grep -q 'if (group) parts.push(details(group, body, true));' "$pr_html" && [ "$(grep -c 'createElement("details")' "$pr_html")" = 1 ] && echo 1 || echo 0)" "grouping missing from the page script"

# pablo-code-review severity: report. The decisive round is rendered with every tier, and its findings file and page come from the same items.json.
# Its interpretation is the pipeline one with each entry moved to the id that carries the same finding: H1 holds the old H2, M1 and M2 the old H1 (a MEDIUM needs an example), L1 the old L2.
sv_fin report answers/decisive.json
sv_rdir="$pr_c_root/svr"
mkdir -p "$sv_rdir"
cp -R "$sv_work" "$sv_rdir/w"
python3 - "$sv_rdir/w" "$pr_pipe/interpretation.json" <<'PY'
import json, sys
work, source = sys.argv[1:]
doc = json.load(open(source))
old = doc["items"]
moved = {"B1": "B1", "H1": "H2", "M1": "H1", "M2": "H1", "L1": "L2", "N1": "N1"}
ids = [item["id"] for item in json.load(open(work + "/items.json"))["items"]]
doc["items"] = {new: old[was] for new, was in moved.items()}
doc["items"].update({id: old[id] for id in ids if id in old and id not in moved})
json.dump(doc, open(work + "/interpretation.json", "w"), indent=2)
PY
cp "$pr_pipe"/comments.json "$sv_rdir/w"/
python3 "$code_review" render "$sv_rdir/w" --show "$pr_show_all" > "$sv_rdir/render.out" 2>&1
sv_render_status=$?
python3 "$code_review" findings "$sv_rdir/w" > "$sv_rdir/findings.out" 2>&1
sv_rrep="$sv_rdir/acme-widget-pr12-r1.md"
sv_rfind="$sv_rdir/acme-widget-pr12-r1-findings.md"
sv_rhtml="$sv_rdir/acme-widget-pr12-r1.html"
sv_m1_line='Rated by the decision model: tests-reviewer F2 HIGH -> MEDIUM'
sv_m2_line='Rated by the decision model: code-reviewer F3 LOW -> MEDIUM'

got="$(for file in "$sv_rrep" "$sv_rfind"; do
  pr_detail_of M1 "$file" | sed -n 2,3p
  pr_detail_of M2 "$file" | sed -n 2,3p
  echo "rated lines: $(grep -c '^Rated by the decision model: ' "$file")"
done)"
want="Sources: tests-reviewer F2 (HIGH)
$sv_m1_line
Sources: code-reviewer F3 (LOW)
$sv_m2_line
rated lines: 2
Sources: tests-reviewer F2 (HIGH)
$sv_m1_line
Sources: code-reviewer F3 (LOW)
$sv_m2_line
rated lines: 2"
pr_report "pablo-code-review severity: report: a member the model changed is named under its item right after Sources, and no other item carries the line" \
  "$([ "$sv_render_status" -eq 0 ] && [ "$got" = "$want" ] && echo 1 || echo 0)" "exit $sv_render_status, output $(cat "$sv_rdir/render.out"), got '$got'"

got="$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render
from review_render import Places
item = {"id": "H1", "severity": "HIGH", "location": "src/a.ts:1", "title": "t", "locations": [{"path": "src/a.ts", "start": 1, "end": 1}], "demoted_from": "BLOCK", "raised_from": "MEDIUM", "members": [
    {"source": "code-qa", "ref": "F1", "agent_severity": "LOW", "severity": "MEDIUM"},
    {"source": "code-reviewer", "ref": "F2", "agent_severity": "HIGH", "severity": "HIGH"},
    {"source": "tests-reviewer", "ref": "F3", "agent_severity": "NIT", "severity": "GAP"},
    {"source": "tests-reviewer", "ref": "F4", "agent_severity": "HIGH", "severity": "LOW"}]}
class Plain:
    def plain(self, text): return text
    def link(self, location): return "x"
print("\n".join(review_render.item_head(item, Plain())[2:]))' "$ROOT/skills/coding/pablo-code-review/scripts")"
pr_report "pablo-code-review severity: report: the Rated line joins the changed members in order, skips a member that is unchanged or outside the scale, and sits between Outside the diff and Converged" \
  "$([ "$got" = "Outside the diff: reported as BLOCK
Rated by the decision model: code-qa F1 LOW -> MEDIUM; tests-reviewer F4 HIGH -> LOW
Converged: raised from MEDIUM" ] && echo 1 || echo 0)" "got '$got'"

sv_sev_line='- Severity: rated by a decision model; 7 findings: 2 changed, 5 confirmed, 0 abstained, 0 failed'
pr_report "pablo-code-review severity: report: the Severity line counts the decisions of the round, right after Agents, in the report and in the findings file" \
  "$([ "$(grep -cxF -- "$sv_sev_line" "$sv_rrep")" = 1 ] && [ "$(grep -cxF -- "$sv_sev_line" "$sv_rfind")" = 1 ] && [ "$(grep -A1 '^- Agents' "$sv_rrep" | tail -n 1)" = "$sv_sev_line" ] && [ "$(grep -A1 '^- Agents' "$sv_rfind" | tail -n 1)" = "$sv_sev_line" ] && echo 1 || echo 0)" \
  "report: $(grep -n '^- ' "$sv_rrep" | head -6); findings: $(grep -n '^- ' "$sv_rfind" | head -6)"

pr_report "pablo-code-review severity: report: no probability reaches the report, the findings file or the page" \
  "$(grep -qiE 'probab|0\.78|0\.12' "$sv_rrep" "$sv_rfind" "$sv_rhtml"; [ $? -eq 1 ] && [ -s "$sv_rrep" ] && echo 1 || echo 0)" "a probability is printed"

pr_report "pablo-code-review severity: report: an unrated round keeps the report and the findings file byte for byte and names neither line" \
  "$(cmp -s "$pr_rep" "$pr_golden" && cmp -s "$pr_mech_report" "$FIX/pablo-code-review/pipeline/expected-findings.md" && ! grep -q 'Rated by the decision model\|^- Severity:' "$pr_rep" "$pr_rep_all" "$pr_mech_report" "$pr_html" && echo 1 || echo 0)" \
  "report: $(diff "$pr_golden" "$pr_rep" 2>&1 | head -5); findings: $(diff "$FIX/pablo-code-review/pipeline/expected-findings.md" "$pr_mech_report" 2>&1 | head -5)"

pr_report "pablo-code-review severity: report: the html payload carries the Severity line and the Rated line of M1 and M2 once each" \
  "$(pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a is not None and a.count(sys.argv[4]) == 1 and a.count(sys.argv[5]) == 1 and a.count(sys.argv[6]) == 1 and a.count('Rated by the decision model') == 2 else 0)" "$pr_html_payload" "$sv_rhtml" "$sv_sev_line" "$sv_m1_line" "$sv_m2_line")" "payload lost a line"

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

pr_variant no-raised-from 'for item in items_doc["items"]:
    item.pop("raised_from", None)'
pr_report "pablo-code-review render: an items.json with no raised_from key renders, with no Converged line" \
  "$([ "$status" -eq 0 ] && [ -s "$pr_vrep" ] && ! grep -q 'Converged:' "$pr_vrep" && grep -qx '### H2 HIGH order.ts:12: The catch block returns an empty total' "$pr_vrep" && echo 1 || echo 0)" \
  "exit $status, output $pr_render_out"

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
  '| F1 | — | code-qa | Residual risk: src/new-util.ts is NOT COVERED. |' \
  '| F2 | — | code-reviewer | A dependency version moved in the lockfile |' \
  '| F3 | — | code-reviewer | Data: package cycle between src/order.ts and src/other.ts |' \
  '| F4 | — | tests-reviewer | Residual risk: src/new-util.ts changed with no test that a mutation of it reddens. |' \
  '# Verdict: PASS (0 block, 0 high, 0 medium, 0 low, 0 nit, 0 gap, 0 question; FYI not counted: 4)'

pr_variant_has fyi-escape "an FYI title with a pipe is escaped in its table row and the old bullet form is gone" \
  'next(i for i in items_doc["items"] if i["severity"] == "FYI")["title"] = "Lock | file moved"' \
  '| ID | Location | Sources | Title |' \
  '| F1 | — | code-qa | Lock \| file moved |'
pr_report "pablo-code-review render: the FYI section holds a table with one row per FYI item and no bullet" \
  "$(pr_py 'text = open(sys.argv[2]).read().split("\n"); n = text.index("### FYI (not counted)"); rows = []; k = n + 1
while k < len(text) and text[k].startswith("|"):
    rows.append(text[k]); k += 1
print(1 if rows[0] == "| ID | Location | Sources | Title |" and rows[1] == "|---|---|---|---|" and len(rows) == 6 and not any(l.startswith("- F") for l in text) else 0)' "$pr_rep")" "FYI table wrong"
pr_variant script-in-finding \
  'doc["items"]["H1"]["explanation"] = "Quote </script><script>alert(1)</script> and <!-- here <img src=x onerror=alert(2)>"
next(i for i in items_doc["items"] if i["id"] == "H1")["title"] = "T </script><script>alert(3)</script>"'
pr_xss_html="${pr_vrep%.md}.html"
pr_report "pablo-code-review render: a finding with </script> and <script> does not become live markup in the html" \
  "$([ "$status" -eq 0 ] && [ -s "$pr_xss_html" ] && ! grep -qF '<script>alert' "$pr_xss_html" && ! grep -qF '<!--' "$pr_xss_html" && ! grep -qF '<img src=x' "$pr_xss_html" && [ "$(grep -o '</script>' "$pr_xss_html" | wc -l | tr -d ' ')" = 12 ] && [ "$(grep -o '<script' "$pr_xss_html" | wc -l | tr -d ' ')" = 12 ] && grep -qF '&lt;script&gt;alert(1)' "$pr_xss_html" && echo 1 || echo 0)" \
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
    verdict = re.fullmatch(r"# Verdict: (BLOCK|HIGH|NEEDS WORK|PASS|[A-Z ]+) \(1 block, 2 high, 0 medium, 2 low, 1 nit, 2 gap, 4 question; FYI not counted: 4\)", first)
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
  "| F2 | — | code-reviewer | A dependency version moved in the lockfile |" \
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

# The html: findings are plain, the sections collapse, ids link to their headings. The state a section opens with names the
# two sections the page keeps: the Explanation is taken out of #out and shown in a dialog of its own, so the list of sections
# that open with the page carries no name for it.
pr_report "pablo-code-review render: the html does not wrap findings in details and its details are the sections" \
  "$(! grep -q 'function findings(' "$pr_html" && [ "$(grep -c 'createElement("details")' "$pr_html")" = 1 ] && grep -q 'if (title === "Explanation") return \[details(heading, nodes, true)\];' "$pr_html" && grep -q 'OPEN_SECTIONS = \["Flow", "Findings"\]' "$pr_html" && echo 1 || echo 0)" "findings are wrapped or sections are not"
pr_report "pablo-code-review render: the expand and collapse buttons act on the top-level sections only" \
  "$(grep -q 'document.querySelectorAll("#out > details")' "$pr_html" && ! grep -q 'querySelectorAll("#out details")' "$pr_html" && echo 1 || echo 0)" "buttons reach nested blocks"
pr_report "pablo-code-review render: the html gives finding headings their id and turns listed ids into anchors" \
  "$(grep -q 'FINDING_HEAD = /^(\[A-Z\]+\[0-9\]+) (BLOCK|HIGH|MEDIUM|LOW|NIT|GAP|QUESTION) /' "$pr_html" && grep -q 'heading.id = found\[1\]' "$pr_html" && grep -q 'link.href = "#" + id' "$pr_html" && grep -q 'ids.has(id)' "$pr_html" && grep -q 'h3\[id\] { scroll-margin-top: 4rem; }' "$pr_html" && echo 1 || echo 0)" "anchor logic missing"
pr_report "pablo-code-review render: the html opens the sections that hold the target on load and on hash navigation" \
  "$(grep -q 'addEventListener("hashchange", reveal)' "$pr_html" && grep -q 'closest("details")' "$pr_html" && grep -q 'box.open = true' "$pr_html" && grep -q 'scrollIntoView()' "$pr_html" && echo 1 || echo 0)" "hash handling missing"
pr_report "pablo-code-review render: the html puts Sources and Locations on separate lines through the renderer, with the .md untouched" \
  "$(grep -q 'breaks: true' "$pr_html" && grep -qx '^Sources: code-qa F2 (LOW); code-reviewer F2 (MEDIUM)$' "$pr_rep" && grep -q '^Locations: \[order.ts:10-14\]' "$pr_rep" && echo 1 || echo 0)" "line break handling missing"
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
# The base stylesheet layer of the page: three sheets, pinned, in one order, before the themes and the page style.
pr_sheet_check='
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
'
pr_report "pablo-code-review render: the html links the three base stylesheets, each with its integrity and crossorigin" \
  "$(pr_py "exec(sys.argv[2]); print(sheets_carried(open(sys.argv[3]).read()))" "$pr_sheet_check" "$pr_html")" "base stylesheet missing, duplicated or unexpected"
pr_report "pablo-code-review render: the three base stylesheets come in order, before the highlight themes and before the page style" \
  "$(pr_py "exec(sys.argv[2]); print(sheets_ordered(open(sys.argv[3]).read()))" "$pr_sheet_check" "$pr_html")" "base stylesheet order or position wrong"
pr_report "pablo-code-review render: the three base stylesheets pin exact versions, never @latest, @next or a range" \
  "$(pr_py "exec(sys.argv[2]); print(sheets_pinned(open(sys.argv[3]).read()))" "$pr_sheet_check" "$pr_html")" "base stylesheet unpinned"
pr_report "pablo-code-review render: the pure sheet is pure-min alone, with no responsive grid and no separate table module" \
  "$(pr_py "exec(sys.argv[2]); print(sheets_pure_only(open(sys.argv[3]).read()))" "$pr_sheet_check" "$pr_html")" "pure sheet layer wrong"

# The page style reverts what the base sheets fix, so they never degrade the report.
pr_revert_check="$pr_css_analyzer"'
def reverts(style):
    rules = css_declarations(style)
    html, table, head = rules.get("html", {}), rules.get("table", {}), rules.get("th", {})
    cells = [rules.get("table th", {}), rules.get("table td", {})]
    ok = html.get("font-size") == "112.5%" and html.get("font-family") == "system-ui, sans-serif"
    ok = ok and table.get("border-collapse") == "collapse" and table.get("border-spacing") == "0" and table.get("overflow-x") == "auto"
    wanted = {"border": "1px solid var(--line)", "padding": ".3rem .6rem", "line-height": "1.45", "text-align": "left", "vertical-align": "top"}
    ok = ok and all(cell.get(prop) == value for cell in cells for prop, value in wanted.items())
    return 1 if ok and head.get("background") == "var(--code)" else 0
'
pr_report "pablo-code-review render: the page style reverts what the base sheets fix on html, table and th, td and keeps the borders" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(reverts(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_revert_check")" "page style does not revert the base sheets"

# The type scale of the page (T27-T34): 18px root, a floor of .85rem, one heading scale, tracking, measure, weights, tabular numbers.
pr_scale_check="$pr_css_analyzer"'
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
'
pr_scale() {
  pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print('"$1"'(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_scale_check"
}
pr_report "pablo-code-review render: the root is 112.5% and the body reads 1rem over 1.55" "$(pr_scale root_scale)" "root or body size wrong"
pr_report "pablo-code-review render: every font size of the page reaches .85rem, through the scale tokens, with no px size" "$(pr_scale floor)" "a font size sits below the floor or off the scale"
pr_report "pablo-code-review render: h1, h2, h3 use one clamp scale of rem, a line-height of 1.2 and balanced wrapping" "$(pr_scale heading_scale)" "heading scale wrong"
pr_report "pablo-code-review render: headings track tight and every uppercase label tracks .05em" "$(pr_scale tracking)" "tracking wrong"
pr_report "pablo-code-review render: paragraphs hold a 72ch measure with pretty wrapping and tables never wrap-balance" "$(pr_scale measure)" "prose measure wrong"
pr_report "pablo-code-review render: every numeric font weight is 400 or more" "$(pr_scale weights)" "a font weight is below 400"
pr_report "pablo-code-review render: the id column and the group count use tabular numbers" "$(pr_scale tabular)" "tabular numbers missing"
pr_report "pablo-code-review render: list items read at 1.55 while table cells keep 1.45" "$(pr_scale leading)" "list or cell leading wrong"

# WCAG 2.x relative luminance over the colour tokens of both schemes: every text colour of the page against the surfaces it
# sits on, the severity colours also against their own 14% tint, the diff colours against their own 12% tint over surface-2.
pr_contrast_check="$pr_css_analyzer"'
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
'
pr_contrast() {
  pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(" ".join("%s %.2f %.2f" % row for row in contrast(review_render.HTML_STYLE)))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_contrast_check"
}
pr_contrast_out="$(pr_contrast)"
pr_report "pablo-code-review render: every text, severity and diff colour reaches 4.5:1 in both schemes (WCAG luminance)" \
  "$(echo "$pr_contrast_out" | awk 'NF==6 && $2>=4.5 && $5>=4.5 {print 1; exit} {print 0; exit}')" "a text colour falls below 4.5:1: $pr_contrast_out"
pr_report "pablo-code-review render: the accent keeps 3:1 against bg, surface and surface-2 in both schemes, for the focus ring" \
  "$(echo "$pr_contrast_out" | awk 'NF==6 && $3>=3 && $6>=3 {print 1; exit} {print 0; exit}')" "the focus ring colour falls below 3:1: $pr_contrast_out"

# The fluid layout and the accessibility of the page (T37-T47), read from the sheet and the head of the page: main is fluid,
# no fixed width outgrows a phone, the phone block, the dialogs, the hit areas, the focus ring and the motion.
pr_fluid_check="$pr_css_analyzer"'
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
'
pr_fluid() {
  pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print('"$1"'(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_fluid_check"
}
pr_report "pablo-code-review render: main is fluid, min(100% - 2rem, 90rem), with no max-width and no 60rem" "$(pr_fluid fluid_main)" "main is not fluid"
pr_report "pablo-code-review render: every fixed width, min-width, max-width and flex-basis is relative or at most 16rem, so none outgrows 390px" "$(pr_fluid fixed_widths)" "a fixed width exceeds 16rem without a relative term"
pr_report "pablo-code-review render: the phone block under 40rem stacks the facts, stretches the postit bar and result, pads the bottom, and comes after the base rules without stacking tables" "$(pr_fluid phone)" "phone block wrong"
pr_report "pablo-code-review render: both dialogs size by min(92vw, ...) with 90vh then 90dvh and share one grouped card rule" "$(pr_fluid dialogs)" "dialog sizing or the grouped card rule wrong"
pr_report "pablo-code-review render: tables scroll in their own box, source and place cells stay nowrap, the Title cell has a fluid min-width and the result is capped at min(22rem, 100%)" "$(pr_fluid tables)" "table scroll, nowrap or fluid widths wrong"
pr_report "pablo-code-review render: --hit is 2.25rem in the light root, 2.5rem on body for a coarse pointer, the controls reach it and the postit checkbox stays native" "$(pr_fluid hit)" "hit areas wrong"
pr_report "pablo-code-review render: focus is a 2px accent :focus-visible ring and no bare :focus or outline removal exists" "$(pr_fluid focus)" "focus ring wrong"
pr_report "pablo-code-review render: every transition, animation and smooth scroll sits under prefers-reduced-motion: no-preference" "$(pr_fluid motion)" "motion outside no-preference"
pr_report "pablo-code-review render: a finding inside the dialog drops its own background and keeps the severity border" "$(pr_fluid nesting)" "nested box kept"
pr_report "pablo-code-review render: the viewport meta is exactly width=device-width, initial-scale=1 and nothing blocks zoom" \
  "$([ "$(grep -c -F '<meta name="viewport" content="width=device-width, initial-scale=1">' "$pr_html")" = 1 ] && [ "$(grep -c 'name="viewport"' "$pr_html")" = 1 ] && ! grep -Eq 'maximum-scale|user-scalable|minimum-scale' "$pr_html" && echo 1 || echo 0)" "viewport meta wrong or zoom blocked"
pr_report "pablo-code-review render: role=status marks the postit status element once and nowhere else" \
  "$(pr_py 'page = open(sys.argv[2]).read(); print(1 if page.count("\"role\", \"status\"") == 1 and "role=\"status\"" not in page and re.search(r"postitStatus = document.createElement[^\n]*\n[^\n]*\n[^\n]*setAttribute\(\"role\", \"status\"\)", page) else 0)' "$pr_html")" "the status role is missing, repeated or off the postit status element"

pr_variant hostile-code 'doc["items"]["B1"]["fix"] = "```ts\nconst s = \"</script><img src=x onerror=alert(7)>\";\n```"
doc["items"]["H1"]["example"] = "```text\n<!-- </script><script>alert(8)</script> -->\n```"'
pr_hostile_html="${pr_vrep%.md}.html"
# The same round without its payload: the page of a round with one holds exactly three script elements more, whatever else the
# page loads.
pr_hostile_bare="$pr_c_root/hostile-bare.html"
python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_vrep" "$pr_hostile_bare" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import review_render
open(sys.argv[3], "w").write(review_render.render_html(open(sys.argv[2]).read()))
PY
pr_report "pablo-code-review render: hostile text inside code blocks stays inert in the html and still round-trips in the payload" \
  "$([ "$status" -eq 0 ] && [ -s "$pr_hostile_html" ] && ! grep -qF '<img src=x' "$pr_hostile_html" && ! grep -qF '<script>alert' "$pr_hostile_html" && ! grep -qF '<!-- ' "$pr_hostile_html" && [ "$(pr_script_diff "$pr_hostile_html" "$pr_hostile_bare")" = 1 ] && pr_py "exec(sys.argv[2]); a = payload(sys.argv[3]); print(1 if a is not None and '<img src=x onerror=alert(7)>' in a and '<script>alert(8)</script>' in a else 0)" "$pr_html_payload" "$pr_hostile_html" | grep -qx 1 && grep -q 'code: (token) =>' "$pr_hostile_html" && grep -q 'escapeHtml(token.text) + "</code></pre>' "$pr_hostile_html" && echo 1 || echo 0)" "hostile code text became live"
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
    entry["existing_comment"] = None
    entry["no_match_reason"] = "No earlier comment raises this question."'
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

# pablo-code-review severity: docs. The rating step lives in references/severity.md and the skill documents wire it; the doc-contract tests read the text.
# sd_problems <check>: one line per way the severity documents break that check, nothing when they hold it.
sd_problems() {
  python3 - "$1" "$ROOT" <<'PY'
import pathlib, re, sys

check, root = sys.argv[1], pathlib.Path(sys.argv[2])
skill_dir = root / "skills" / "coding" / "pablo-code-review"
sys.path.insert(0, str(skill_dir / "scripts"))
FENCE = "\x60" * 3


def text(path):
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"{path.relative_to(root)}: missing")
        return None


if check == "script":
    body = text(skill_dir / "references" / "severity.md")
    if body is None:
        sys.exit()
    blocks = re.findall(rf"^{FENCE}js\n(.*?)^{FENCE}$", body, re.S | re.M)
    if len(blocks) != 1:
        print(f"severity.md: holds {len(blocks)} js blocks, expected 1")
        sys.exit()
    script = blocks[0]
    for needle in ('getAvailableOfType("classifier")', "models.classify", "stopReason", "errorMessage", "<request path>", "<answers path>"):
        if needle not in script:
            print(f"severity.md: the js block does not name {needle}")
    if "getModelOfType(" in script:
        print("severity.md: the js block names getModelOfType(")
    import review_severity
    found = re.search(r'schema: "([^"]*)"', script)
    if found is None or found.group(1) != review_severity.ANSWERS_SCHEMA:
        print(f"severity.md: the js block schema is {found.group(1) if found else None}, expected {review_severity.ANSWERS_SCHEMA}")
elif check == "skill":
    body = text(skill_dir / "SKILL.md")
    if body is None:
        sys.exit()
    step = re.search(r"^4\. .*?(?=^5\. )", body, re.S | re.M)
    if step is None:
        print("SKILL.md: no step 4")
    else:
        for needle in ("code_review.py severity <work>", "references/severity.md", "findings: 0", "codemode", "Only when the user asks for severity by a decision model"):
            if needle not in step.group(0):
                print(f"SKILL.md: step 4 does not name {needle}")
    if not re.search(r"^\| \x60severity.json\x60", body, re.M):
        print("SKILL.md: the Judgment files table has no severity.json row")
    forbidden = re.search(r"^- \[NEVER\] edit a script-written file:.*$", body, re.M)
    if forbidden is None or "severity.request.json" not in forbidden.group(0):
        print("SKILL.md: the edit-forbidden list does not hold severity.request.json")
    if "[NEVER] name a provider or a model in the codemode script, nor run it through a subagent." not in body:
        print("SKILL.md: no Never line on naming a provider or a model in the codemode script")
elif check == "optin":
    skill = text(skill_dir / "SKILL.md")
    sev = text(skill_dir / "references" / "severity.md")
    readme = text(skill_dir / "README.md")
    if skill is None or sev is None or readme is None:
        sys.exit()
    step = re.search(r"^4\. .*?(?=^5\. )", skill, re.S | re.M)
    step_text = step.group(0) if step else ""
    for needle in ("Otherwise skip both bullets", "without a notice"):
        if needle not in step_text:
            print(f"SKILL.md: step 4 does not hold {needle!r}")
    if "No reference is read before this step." in skill:
        print("SKILL.md: still holds 'No reference is read before this step.'")
    if "opt-in" not in sev:
        print("severity.md: does not hold 'opt-in'")
    for needle in ("Opt-in: it runs only when you ask for it.", "writes no request"):
        if needle not in readme:
            print(f"README.md: does not hold {needle!r}")
elif check == "merge":
    body = text(skill_dir / "references" / "merge.md")
    if body is not None and "rated severity" not in body:
        print("merge.md: does not hold 'rated severity'")
elif check == "ids":
    allowed = "harness/pi-mini-extensions/"
    for path in (skill_dir / "SKILL.md", skill_dir / "README.md", skill_dir / "references" / "severity.md"):
        body = text(path)
        if body is None:
            continue
        for number, line in enumerate(body.splitlines(), start=1):
            if "getModelOfType(" in line:
                print(f"{path.name}:{number}: getModelOfType(")
            if allowed in line:
                continue
            for token in ("elephant", "jev", "typesafe", "systemone"):
                if token in line.lower():
                    print(f"{path.name}:{number}: {token}")
PY
}

got="$(sd_problems script)"
pr_report "pablo-code-review severity: docs: the codemode script sits once in references/severity.md with the classifier call and the answers schema" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(sd_problems skill)"
pr_report "pablo-code-review severity: docs: SKILL.md wires step 4, the severity.json row and the edit-forbidden list" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(sd_problems optin)"
pr_report "pablo-code-review severity: docs: the model step is opt-in" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(sd_problems ids)"
sd_portable=0
if want "pablo-code-review severity: docs: no id, provider or account path"; then
  (cd "$ROOT" && scripts/check_portability.sh skills/coding/pablo-code-review/SKILL.md skills/coding/pablo-code-review/README.md \
    skills/coding/pablo-code-review/references/severity.md skills/coding/pablo-code-review/references/merge.md) > /dev/null 2>&1 && sd_portable=1
fi
pr_report "pablo-code-review severity: docs: no id, provider or account path" \
  "$([ -z "$got" ] && [ "$sd_portable" -eq 1 ] && echo 1 || echo 0)" \
  "portable=$sd_portable; $(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(sd_problems merge)"
pr_report "pablo-code-review severity: docs: merge.md names the rated severity" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

# pablo-code-review calibrate. The sheet of past rounds the user labels by hand: sheet.md without the agents' severities, the sample, the request a decision model rates and the same request in the reverse order.
cal_script="$ROOT/skills/coding/pablo-code-review/scripts/calibrate_severity.py"
cal_fix="$ROOT/tests/fixtures/pablo-code-review/severity/calibration"
cal_root="$(cd "$(mktemp -d)" && pwd -P)"
# cal_sheet <name> [sheet options...]: the sheet of a.work and b.work in $cal_root/<name>; sets $cal_out, $cal_status and $cal_stdout.
cal_sheet() {
  cal_out="$cal_root/$1"
  shift
  cal_stdout="$(python3 "$cal_script" sheet --out "$cal_out" "$@" "$cal_fix/a.work" "$cal_fix/b.work" 2>&1)"
  cal_status=$?
}
# cal_doc <file> <python expression over doc>: the value of the expression on the JSON file, printed.
cal_doc() {
  python3 -c 'import json, sys
doc = json.load(open(sys.argv[1]))
print(eval(sys.argv[2]))' "$@" 2>&1
}

cal_sheet all --size 6 --seed 1
cal_want="calibrate: sheet $cal_out/sheet.md; rows: 6 of 6; rounds: 2; request $cal_out/request.json; answers $cal_out/answers.json; requests: 2
calibrate: reversed request $cal_out/request.reversed.json; answers $cal_out/answers.reversed.json"
cal_rows="$(sed -n '/^## s1$/,$p' "$cal_out/sheet.md" 2>/dev/null | grep -v '^Label:')"
cal_tokens="$(printf '%s\n' "$cal_rows" | grep -Ec '\b(BLOCK|HIGH|MEDIUM|LOW|NIT|Minor)\b')"
cal_agents="$(cal_doc "$cal_out/sheet.json" '",".join(sorted((row["agent"] for row in doc["rows"]), key=["BLOCK", "HIGH", "MEDIUM", "LOW", "NIT"].index))')"
pr_report "pablo-code-review calibrate: sheet: every eligible finding is a row with an empty Label and no severity" \
  "$([ "$cal_status" -eq 0 ] && [ "$cal_stdout" = "$cal_want" ] \
     && [ "$(grep -c '^## s[0-9]*$' "$cal_out/sheet.md")" = 6 ] && [ "$(grep -c '^Label:$' "$cal_out/sheet.md")" = 6 ] \
     && [ "$(grep -c '^## s[1-6]$' "$cal_out/sheet.md")" = 6 ] && [ "$cal_tokens" = 0 ] \
     && [ "$cal_agents" = 'BLOCK,HIGH,MEDIUM,MEDIUM,LOW,NIT' ] && echo 1 || echo 0)" \
  "exit $cal_status, tokens $cal_tokens, agents '$cal_agents', output $cal_stdout"

cal_sheet pick1 --size 3 --seed 1
cal_sheet pick1b --size 3 --seed 1
cal_p1="$cal_root/pick1"
cal_sheet pick0 --size 3 --seed 0
cal_pick="$(cal_doc "$cal_root/pick1/sheet.json" '",".join(row["agent"] + ":" + row["key"] for row in doc["rows"])')"
cal_pick0="$(cal_doc "$cal_root/pick0/sheet.json" '",".join(row["agent"] + ":" + row["key"] for row in doc["rows"])')"
pr_report "pablo-code-review calibrate: sheet: the sample takes one row per severity in scale order, shuffled by the seed" \
  "$([ "$cal_status" -eq 0 ] && [ "$cal_pick" = 'HIGH:cr.F1,MEDIUM:tr.F1,BLOCK:cr.F1' ] && [ "$cal_pick0" = 'HIGH:cr.F1,MEDIUM:qa.F1,BLOCK:cr.F1' ] && echo 1 || echo 0)" \
  "seed 1 '$cal_pick', seed 0 '$cal_pick0'"
cal_written="$(cal_doc "$cal_root/all/sheet.json" '",".join(row["row"] + "=" + row["question"] + ":" + row["agent"] for row in doc["rows"])')"
cal_heads="$(grep '^## s' "$cal_root/all/sheet.md" | tr -d '\n')"
pr_report "pablo-code-review calibrate: sheet: rows are written by question id, so the order does not leak the agents' severities" \
  "$([ "$cal_written" = 's1=f1:HIGH,s2=f2:MEDIUM,s3=f3:MEDIUM,s4=f4:LOW,s5=f5:BLOCK,s6=f6:NIT' ] && [ "$cal_heads" = '## s1## s2## s3## s4## s5## s6' ] && echo 1 || echo 0)" \
  "written '$cal_written', headings '$cal_heads'"
pr_report "pablo-code-review calibrate: sheet: the same seed gives the same sample" \
  "$(sed "s#pick1b#pick1#g" "$cal_root/pick1b/sheet.json" | cmp -s - "$cal_root/pick1/sheet.json" && grep -q '"rows"' "$cal_root/pick1/sheet.json" && echo 1 || echo 0)" \
  "sheet.json differs between two runs with seed 1"

cal_req="$cal_root/all/request.json"
cal_keys="$(cal_doc "$cal_req" '",".join(item["question"] + "=" + item["key"] for item in doc["findings"])')"
cal_state="$(cal_doc "$cal_req" '"|".join([
  doc["requests"][0]["context"]["state"]["findings"]["f2"]["evidence"],
  doc["requests"][0]["context"]["state"]["findings"]["f2"]["fix"],
  doc["requests"][0]["context"]["state"]["findings"]["f2"]["failure_scenario"],
  doc["requests"][0]["context"]["state"]["findings"]["f3"]["fix"],
  str("remedy" in doc["requests"][0]["context"]["state"]["findings"]["f3"]),
  str("premises" in doc["requests"][0]["context"]["state"]["findings"]["f2"]),
  str(list(doc["requests"][0]["context"]["state"]["findings"]["f4"])),
])')"
cal_old="$(cat "$cal_root/all/sheet.json" "$cal_req" "$cal_root/all/sheet.md" | grep -c 'Minor')"
cal_row4="$(cal_doc "$cal_root/all/sheet.json" '[row["agent"] for row in doc["rows"] if row["key"] == "cr.F2"][0]')"
pr_report "pablo-code-review calibrate: sheet: old labels feed the same state keys and the severity is the normalized one" \
  "$([ "$cal_keys" = 'f1=cr.F1,f2=qa.F1,f3=tr.F1,f4=cr.F2,f5=cr.F1,f6=tr.F1' ] \
     && [ "$cal_state" = "the loop at src/cart.ts:3-5 runs zero times|return zero before the loop when the list is empty|a cart with no items reaches discount(0) and the total is read as a number below zero|assert the total of a cart with a discount|False|False|['location', 'summary', 'evidence', 'fix', 'diff']" ] \
     && [ "$cal_row4" = LOW ] && [ "$cal_old" = 0 ] && echo 1 || echo 0)" \
  "keys '$cal_keys', state '$cal_state', agent of cr.F2 '$cal_row4', old tokens $cal_old"

cal_shape="$(cal_doc "$cal_req" '"|".join([
  doc["schema"], str(len(doc["id"])), ",".join(doc["floors"]), ",".join(doc["order"]),
  str(len(doc["requests"])),
  ",".join(doc["requests"][0]["context"]["state"]["findings"]), ",".join(doc["requests"][1]["context"]["state"]["findings"]),
  ",".join(doc["requests"][0]["context"]["questions"]["f1"]["criteria"]),
  doc["requests"][1]["context"]["questions"]["f5"]["instructions"].count("finding f5").__str__(),
  ",".join(str(item["request"]) for item in doc["findings"]),
])')"
pr_report "pablo-code-review calibrate: sheet: one request per round in the live schema, question ids running across the rounds" \
  "$([ "$cal_shape" = 'pablo-code-review/severity-request/v1|64|change,block|BLOCK,HIGH,MEDIUM,LOW,NIT|2|f1,f2,f3,f4|f5,f6|BLOCK,HIGH,MEDIUM,LOW,NIT|3|1,1,1,1,2,2' ] && echo 1 || echo 0)" \
  "got '$cal_shape'"

cal_rev="$cal_root/all/request.reversed.json"
cal_same="$(python3 - "$cal_req" "$cal_rev" <<'PY' 2>&1
import json, sys
a, b = (json.load(open(path)) for path in sys.argv[1:])
states = [r["context"]["state"] for r in a["requests"]] == [r["context"]["state"] for r in b["requests"]]
ids = [list(r["context"]["questions"]) for r in a["requests"]] == [list(r["context"]["questions"]) for r in b["requests"]]
crit = all(list(rb["context"]["questions"][q]["criteria"]) == ["NIT", "LOW", "MEDIUM", "HIGH", "BLOCK"] for rb in b["requests"] for q in rb["context"]["questions"])
same_text = all(a["requests"][i]["context"]["questions"][q]["criteria"] == b["requests"][i]["context"]["questions"][q]["criteria"] for i in range(2) for q in a["requests"][i]["context"]["questions"])
print(states, ids, crit, same_text, a["id"] != b["id"], b["order"], a["source"] == b["source"], a["findings"] == b["findings"])
PY
)"
pr_report "pablo-code-review calibrate: sheet: the reversed request keeps the states and questions and reverses the criteria" \
  "$([ "$cal_same" = "True True True True True ['NIT', 'LOW', 'MEDIUM', 'HIGH', 'BLOCK'] True True" ] && echo 1 || echo 0)" \
  "got '$cal_same'"

cal_refused="$ROOT/tests/calibrate-out-refused"
cal_stdout="$(python3 "$cal_script" sheet --out "$cal_refused" "$cal_fix/a.work" 2>&1)"
cal_status=$?
pr_report "pablo-code-review calibrate: sheet: an --out inside the repository exits 2 and writes nothing" \
  "$([ "$cal_status" -eq 2 ] && [ "$cal_stdout" = "calibrate: --out is inside the repository that holds this skill: $(cd "$ROOT" && pwd -P)/tests/calibrate-out-refused" ] && [ ! -e "$cal_refused" ] && echo 1 || echo 0)" \
  "exit $cal_status, output $cal_stdout"

cp "$cal_root/all/sheet.md" "$cal_root/sheet.before"
sed -i.bak 's/^Label:$/Label: LOW/' "$cal_root/all/sheet.md" && rm "$cal_root/all/sheet.md.bak"
cp "$cal_root/all/sheet.md" "$cal_root/sheet.labeled"
cal_sheet all --size 6 --seed 1
pr_report "pablo-code-review calibrate: sheet: a sheet already there is never overwritten" \
  "$([ "$cal_status" -eq 2 ] && [ "$cal_stdout" = "calibrate: $cal_out/sheet.md exists; choose another --out" ] && cmp -s "$cal_root/all/sheet.md" "$cal_root/sheet.labeled" && echo 1 || echo 0)" \
  "exit $cal_status, output $cal_stdout"

mkdir -p "$cal_root/bad/no-diff" "$cal_root/bad/none"
cp "$cal_fix/a.work/records.json" "$cal_root/bad/no-diff/"
python3 - "$cal_fix/a.work/records.json" "$cal_root/bad/none/records.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["records"] = [r for r in doc["records"] if r["source"] == "refactor-planner" or r["severity"] in ("GAP", "QUESTION")]
json.dump(doc, open(sys.argv[2], "w"))
PY
cp "$cal_fix/a.work/diff.patch" "$cal_root/bad/none/"
cal_bad="$(
  for args in "--size 0 $cal_fix/a.work" "--size x $cal_fix/a.work" "$cal_root/bad/missing" "$cal_root/bad/no-diff" "$cal_root/bad/none"; do
    python3 "$cal_script" sheet --out "$cal_root/bad/out" $args 2>&1
    echo "exit $?"
  done
)"
cal_bad_want="calibrate: --size must be a positive integer
exit 2
calibrate: --size must be a positive integer
exit 2
calibrate: $cal_root/bad/missing: no records.json
exit 2
calibrate: $cal_root/bad/no-diff: no diff.patch
exit 2
calibrate: no finding of BLOCK to NIT in the rounds given
exit 2"
pr_report "pablo-code-review calibrate: sheet: bad input exits 2 with one line and writes nothing" \
  "$([ "$cal_bad" = "$cal_bad_want" ] && [ ! -e "$cal_root/bad/out" ] && echo 1 || echo 0)" \
  "got $cal_bad"

# pablo-code-review calibrate: report. The labeled sheet read back against the answers a decision model gave: agreement, the two floor sweeps, the suggested floors and the order sensitivity.
# cal_prepare <name> <labels>: the sheet of a.work and b.work in $cal_root/<name> with the labels written by question id ("f1=BLOCK,f2=MEDIUM"), and the answers fixtures bound to its requests; sets $cal_dir.
cal_prepare() {
  cal_dir="$cal_root/$1"
  python3 "$cal_script" sheet --out "$cal_dir" --size 6 --seed 1 "$cal_fix/a.work" "$cal_fix/b.work" > /dev/null 2>&1 || return 1
  python3 - "$cal_dir" "$2" "$cal_fix" <<'PY'
import json, re, sys
directory, labels, fixture = sys.argv[1:4]
row_of = {row["question"]: row["row"] for row in json.load(open(directory + "/sheet.json"))["rows"]}
text = open(directory + "/sheet.md").read()
for item in filter(None, labels.split(",")):
    question, label = item.split("=")
    text = re.sub(r"^(## %s\nLabel:)" % row_of[question], lambda found: found.group(1) + " " + label, text, flags=re.M)
open(directory + "/sheet.md", "w").write(text)
for name, request in (("answers.json", "request.json"), ("answers.reversed.json", "request.reversed.json")):
    answers = open(fixture + "/" + name).read().replace("@REQUEST@", json.load(open(directory + "/" + request))["id"])
    open(directory + "/" + name, "w").write(answers)
PY
}
# cal_report <dir> [options...]: runs the report; stdout in $cal_dir/stdout.txt and $cal_stdout, stderr in $cal_stderr, the exit code in $cal_status.
cal_report() {
  cal_dir="$1"
  shift
  python3 "$cal_script" report "$cal_dir" "$@" > "$cal_dir/stdout.txt" 2> "$cal_dir/stderr.txt"
  cal_status=$?
  cal_stdout="$(cat "$cal_dir/stdout.txt")"
  cal_stderr="$(cat "$cal_dir/stderr.txt")"
}
cal_agents_labels="f1=HIGH,f2=MEDIUM,f3=MEDIUM,f4=LOW,f5=BLOCK,f6=NIT"
cal_labels="f1=BLOCK,f2=MEDIUM,f3=LOW,f4=LOW,f5=BLOCK"

cal_prepare rep "$cal_labels"
rm "$cal_dir/answers.reversed.json"
sed -i.bak -e 's/^Label: BLOCK$/Label: block/' -e 's/^Label: LOW$/LABEL: low/' "$cal_dir/sheet.md" && rm "$cal_dir/sheet.md.bak"
cal_report "$cal_dir"
cal_orders="$(grep -ci 'order sensitivity' "$cal_dir/stdout.txt")"
pr_report "pablo-code-review calibrate: report: agreement against the labels, unlabeled rows left out, labels read in any case" \
  "$([ "$cal_status" -eq 0 ] && [ -z "$cal_stderr" ] && cmp -s "$cal_dir/stdout.txt" "$cal_fix/expected-report.md" && [ "$cal_orders" = 0 ] && echo 1 || echo 0)" \
  "exit $cal_status, order lines $cal_orders, stderr '$cal_stderr', diff $(diff "$cal_dir/stdout.txt" "$cal_fix/expected-report.md" | head -20)"

cal_sweep="$(grep -E '^\| 0\.(40|50|55|75|80) \| [0-9]+ \| [0-9]+ \| [0-9]+ \| [0-9]+ \| -?[0-9]+ \|$' "$cal_dir/stdout.txt" | tr '\n' ' ')"
cal_last="$(tail -n 1 "$cal_dir/stdout.txt")"
pr_report "pablo-code-review calibrate: report: the floor sweeps peak where the net does and the last line names the suggested floors" \
  "$([ "$cal_sweep" = '| 0.40 | 3 | 3 | 1 | 1 | 0 | | 0.50 | 3 | 3 | 1 | 1 | 0 | | 0.55 | 4 | 2 | 1 | 0 | 1 | | 0.75 | 4 | 1 | 1 | 0 | 1 | | 0.80 | 3 | 0 | 0 | 0 | 0 | ' ] \
     && [ "$cal_last" = 'calibrate: suggested floors: change 0.75, block 0.75; net 1 against the agents on 5 labels' ] && echo 1 || echo 0)" \
  "sweep '$cal_sweep', last '$cal_last'"

cal_report "$cal_dir" --change-floor 0.6 --block-floor 0.8
cal_head="$(sed -n '2,3p' "$cal_dir/stdout.txt" | tr '\n' '|')"
cal_all="$(grep '^| All |' "$cal_dir/stdout.txt")"
cal_sweeps="$(grep '^## .*sweep' "$cal_dir/stdout.txt" | tr '\n' '|')"
cal_last="$(tail -n 1 "$cal_dir/stdout.txt")"
pr_report "pablo-code-review calibrate: report: floors given on the command line replace the recorded ones and no net above zero suggests none" \
  "$([ "$cal_status" -eq 0 ] && [ "$cal_head" = '- Labeled: 5 of 6 rows (unlabeled: 1)|- Floors: change 0.60, block 0.80|' ] && [ "$cal_all" = '| All | 5 | 3 | 3 | 3 | 4 | 0 |' ] \
     && [ "$cal_sweeps" = '## Change floor sweep (block floor 0.80, or the change floor when higher)|## Block floor sweep (change floor 0.60)|' ] \
     && [ "$cal_last" = 'calibrate: suggested floors: none; the model does not beat the agents on 5 labels' ] && echo 1 || echo 0)" \
  "exit $cal_status, head '$cal_head', all '$cal_all', sweeps '$cal_sweeps', last '$cal_last'"

cal_report "$cal_dir" --change-floor 0.9 --block-floor 0.5
cal_bad_floors="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
pr_report "pablo-code-review calibrate: report: floors that break 0 < change <= block <= 1 exit 2" \
  "$([ "$cal_bad_floors" = "exit 2, stdout '', stderr 'calibrate: --change-floor and --block-floor need 0 < change <= block <= 1'" ] && echo 1 || echo 0)" \
  "$cal_bad_floors"

cal_prepare high "$cal_labels"
python3 - "$cal_dir/answers.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
answers = {name: one for response in doc["responses"] for name, one in response["answers"].items()}
answers["f1"]["probabilities"] = {"BLOCK": 0.95, "HIGH": 0.02, "MEDIUM": 0.01, "LOW": 0.01, "NIT": 0.01}
answers["f3"]["probabilities"] = {"BLOCK": 0.05, "HIGH": 0.08, "MEDIUM": 0.25, "LOW": 0.60, "NIT": 0.02}
json.dump(doc, open(sys.argv[1], "w"))
PY
cal_report "$cal_dir" --block-floor 0.9
cal_last="$(grep '^calibrate: suggested' "$cal_dir/stdout.txt")"
pr_report "pablo-code-review calibrate: report: the block floor is never lowered from the data" \
  "$([ "$cal_status" -eq 0 ] && [ "$cal_last" = 'calibrate: suggested floors: change 0.60, block 0.90; net 2 against the agents on 5 labels' ] && echo 1 || echo 0)" \
  "exit $cal_status, last '$cal_last'"

cal_prepare same "$cal_agents_labels"
cal_report "$cal_dir"
cal_last="$(grep '^calibrate: suggested' "$cal_dir/stdout.txt")"
cal_head="$(sed -n '2p' "$cal_dir/stdout.txt")"
pr_report "pablo-code-review calibrate: report: labels equal to the agents' severities leave no gain and suggest none" \
  "$([ "$cal_status" -eq 0 ] && [ "$cal_head" = '- Labeled: 6 of 6 rows (unlabeled: 0)' ] \
     && [ "$cal_last" = 'calibrate: suggested floors: none; the model does not beat the agents on 6 labels' ] && echo 1 || echo 0)" \
  "exit $cal_status, head '$cal_head', last '$cal_last'"

cal_prepare huge "$cal_labels,f6=NIT"
sed -i.bak 's/^Label: NIT$/Label: HUGE/' "$cal_dir/sheet.md" && rm "$cal_dir/sheet.md.bak"
cal_line="$(grep -n '^Label: HUGE$' "$cal_dir/sheet.md" | cut -d: -f1)"
cal_report "$cal_dir"
pr_report "pablo-code-review calibrate: report: a label that is not a severity exits 1 with its line" \
  "$([ "$cal_status" -eq 1 ] && [ -z "$cal_stdout" ] && [ -n "$cal_line" ] \
     && [ "$cal_stderr" = "calibrate: sheet.md:$cal_line: Label is one of BLOCK, HIGH, MEDIUM, LOW, NIT, or empty" ] && echo 1 || echo 0)" \
  "exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr', line '$cal_line'"

cal_prepare none "$cal_labels"
python3 - "$cal_dir" <<'PY'
import json, sys
directory = sys.argv[1]
request = json.load(open(directory + "/request.json"))
answers = json.load(open(directory + "/answers.json"))
answers["status"], answers["model"], answers["responses"] = "no_classifier", None, []
json.dump(answers, open(directory + "/answers.json", "w"))
PY
cal_report "$cal_dir"
cal_none="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
rm "$cal_dir/answers.json"
cal_report "$cal_dir"
cal_gone="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
pr_report "pablo-code-review calibrate: report: answers without a classifier, or no answers file, exit 2" \
  "$([ "$cal_none" = "exit 2, stdout '', stderr 'calibrate: answers.json holds no ratings (no classifier)'" ] \
     && [ "$cal_gone" = "exit 2, stdout '', stderr 'calibrate: answers.json is missing'" ] && echo 1 || echo 0)" \
  "no classifier: $cal_none; missing: $cal_gone"

# cal_rows_case <name> <python statements over text>: the rep sheet with its text changed, reported; sets $cal_status, $cal_stdout and $cal_stderr.
cal_rows_case() {
  cal_prepare "$1" "$cal_labels"
  python3 - "$cal_dir/sheet.md" "$2" <<'PY'
import re, sys
path, change = sys.argv[1:3]
text = open(path).read()
scope = {"text": text, "re": re}
exec(change, scope)
open(path, "w").write(scope["text"])
PY
  cal_report "$cal_dir"
}
cal_rows_case missing 'text = re.sub(r"## s2\n.*?(?=## s3)", "", text, flags=re.S)'
cal_miss="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
cal_rows_case twice 'text += "\n## s1\nLabel: LOW\n"'
cal_twice="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
cal_rows_case unknown 'text += "\n## s9\nLabel:\n"'
cal_unknown="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
pr_report "pablo-code-review calibrate: report: a row missing, twice or not in sheet.json exits 1 with the row named" \
  "$([ "$cal_miss" = "exit 1, stdout '', stderr 'calibrate: sheet.md: row s2 is missing'" ] \
     && [ "$cal_twice" = "exit 1, stdout '', stderr 'calibrate: sheet.md: row s1 appears twice'" ] \
     && [ "$cal_unknown" = "exit 1, stdout '', stderr 'calibrate: sheet.md: row s9 is not in sheet.json'" ] && echo 1 || echo 0)" \
  "missing: $cal_miss; twice: $cal_twice; unknown: $cal_unknown"

cal_prepare rev "$cal_labels"
cal_report "$cal_dir"
cal_rev_ok="$([ "$cal_status" -eq 0 ] && cmp -s "$cal_dir/stdout.txt" "$cal_fix/expected-report-reversed.md" && echo 1 || echo 0)"
cal_rev_diff="$(diff "$cal_dir/stdout.txt" "$cal_fix/expected-report-reversed.md" | head -20)"
python3 - "$cal_dir/answers.reversed.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
del doc["responses"][1]["answers"]["f6"]
json.dump(doc, open(sys.argv[1], "w"))
PY
cal_report "$cal_dir"
cal_five="$(tail -n 1 "$cal_dir/stdout.txt")"
pr_report "pablo-code-review calibrate: report: reversed answers add the order sensitivity section and its line over the rows answered in both" \
  "$([ "$cal_rev_ok" = 1 ] && [ "$cal_five" = 'calibrate: order sensitivity: 2 of 5 rows change severity when the options are reversed' ] && echo 1 || echo 0)" \
  "diff $cal_rev_diff; five-row line '$cal_five'"

cal_prepare other "$cal_labels"
python3 - "$cal_dir/answers.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["request"] = "0" * 64
json.dump(doc, open(sys.argv[1], "w"))
PY
cal_report "$cal_dir"
cal_other="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
cal_prepare otherrev "$cal_labels"
python3 - "$cal_dir" <<'PY'
import json, sys
directory = sys.argv[1]
doc = json.load(open(directory + "/answers.reversed.json"))
doc["request"] = json.load(open(directory + "/request.json"))["id"]
json.dump(doc, open(directory + "/answers.reversed.json", "w"))
PY
cal_report "$cal_dir"
cal_otherrev="exit $cal_status, stdout '$cal_stdout', stderr '$cal_stderr'"
pr_report "pablo-code-review calibrate: report: answers of another request are refused, the reversed ones against the reversed request" \
  "$([ "$cal_other" = "exit 1, stdout '', stderr 'calibrate: answers.json: answers another request; rerun the codemode script'" ] \
     && [ "$cal_otherrev" = "exit 1, stdout '', stderr 'calibrate: answers.reversed.json: answers another request; rerun the codemode script'" ] && echo 1 || echo 0)" \
  "normal: $cal_other; reversed: $cal_otherrev"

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

# The postit layer of the page: the payload of the round, its column, its boxes, the floating button and the file the
# button saves. The page reads the payload and never decides eligibility: which item is posteable is settled upstream.
pr_postit_bare="$pr_c_root/postit-bare.html"
python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_rep_all" "$pr_postit_bare" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import review_render
open(sys.argv[3], "w").write(review_render.render_html(open(sys.argv[2]).read()))
PY
# The payload element decodes to the document it was built from: the keys in their order, the round, the head and the comments
# of the round in report order, each of them on the schema v2 and carrying its edited mark. Which script element carries it
# is settled by pr_script_diff.
pr_postit_payload_check='
def element(page, name):
    found = re.findall(r"<script type=\"application/json\" id=\"" + name + r"\">(.*?)</script>", page, re.S)
    return None if len(found) != 1 else json.loads(json.loads(found[0]))
def check(bare, page):
    without, with_payload = open(bare).read(), open(page).read()
    got = element(with_payload, "postit")
    raised = element(with_payload, "postit-raised")
    if got is None or raised is None or element(without, "postit") is not None or element(without, "postit-raised") is not None:
        return 0
    if list(got) != ["schema", "target", "round", "head_sha", "report", "event", "body", "comments"]:
        return 0
    if got["schema"] != "pablo-code-review/postit/v3" or got["event"] != "COMMENT" or got["body"] != "" or got["report"] != "acme-widget-pr12-r1.md" or got["round"] != 1:
        return 0
    if any(sorted(comment) != ["draft", "edited", "end", "id", "path", "severity", "start"] or comment["edited"] is not False for comment in got["comments"]):
        return 0
    if ",".join(comment["id"] for comment in got["comments"]) != "B1,H1,H2,L1,L2,N1,G1,G2,Q1,Q4":
        return 0
    if element(with_payload, "postit-offdiff") != ["Q2", "Q3"] or element(without, "postit-offdiff") is not None:
        return 0
    if raised != {"H2": "jdoe"}:
        return 0
    suggestions = element(with_payload, "postit-suggestions")
    if element(without, "postit-suggestions") is not None or suggestions is None or ",".join(suggestions) != "B1,H1,H2,L1,G1":
        return 0
    if suggestions["B1"].split("\n")[0] != "const requestId = idempotencyKey(order.id);" or "```" in suggestions["B1"]:
        return 0
    return 1 if [comment["start"] for comment in got["comments"][:2]] == [30, 2] and got["comments"][0]["end"] == 32 else 0
'
pr_report "pablo-code-review render: the page carries the payload of the round and the logins of the items already raised, each once, and the page of a round with no payload holds three script elements fewer" \
  "$([ "$(pr_script_diff "$pr_html" "$pr_postit_bare")" = 1 ] && pr_py "exec(sys.argv[2]); print(check(sys.argv[3], sys.argv[4]))" "$pr_postit_payload_check" "$pr_postit_bare" "$pr_html" | grep -qx 1 && echo 1 || echo 0)" \
  "the payload element or the element of the raised items is missing or doubled, they decode to something else, or the page of a round without them did not hold exactly three script elements fewer"

# The page code that reads the payload: one node check per case, over the script of a generated page. A machine with no
# node reports the case as passing, as the parse check of the page script does.
pr_postit_page_js="$pr_c_root/postit-page.js"
cat > "$pr_postit_page_js" <<'JS'
const fs = require("fs");
const page = fs.readFileSync(process.argv[2], "utf8");
const kind = process.argv[3];
const say = (value) => console.log(value ? 1 : 0);
function suggestionsOf(text) {
  const found = text.match(/<script type="application\/json" id="postit-suggestions">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no postit-suggestions element");
  return JSON.parse(JSON.parse(found[1]));
}
function lastScript(text) {
  const found = text.match(/<script>[\s\S]*?<\/script>/g) || [];
  const last = found[found.length - 1] || "";
  return last.slice("<script>".length, last.length - "</script>".length);
}
function block(source, name) {
  let start = source.indexOf("function " + name + "(");
  if (start < 0) throw new Error("no function " + name);
  if (source.slice(start - 6, start) === "async ") start -= 6;
  let depth = 0;
  for (let at = source.indexOf("{", start); at < source.length; at += 1) {
    if (source[at] === "{") depth += 1;
    else if (source[at] === "}") depth -= 1;
    if (depth === 0) return source.slice(start, at + 1);
  }
  throw new Error("no end of " + name);
}
function constant(source, name) {
  const found = source.match(new RegExp("const " + name + " = [^\\n]*;"));
  if (!found) throw new Error("no constant " + name);
  return found[0];
}
function marked(text) {
  const found = text.match(/<script type="application\/json" id="report">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no report element");
  return JSON.parse(found[1]);
}
function payloadOf(text) {
  const found = text.match(/<script type="application\/json" id="postit">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no postit element");
  return JSON.parse(JSON.parse(found[1]));
}
function raisedOf(text) {
  const found = text.match(/<script type="application\/json" id="postit-raised">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no postit-raised element");
  return JSON.parse(JSON.parse(found[1]));
}
const js = lastScript(page);
const real = payloadOf(page);
const realRaised = raisedOf(page);
const realSuggestions = suggestionsOf(page);
let postit = real;
let POSTIT = real.comments;
let POSTIT_IDS = new Set(POSTIT.map((comment) => comment.id));
let RAISED = realRaised;
let OFFDIFF = [];
const postitBoxes = new Map();
let postitButton = null;
let postitStatus = null;
let postitResult = null;
let postitLocked = false;
// The fake DOM of the node harness: a tree, so a case can read the page the way the browser holds it. A selector is a
// comma list of compounds joined by a space or a child combinator, each compound a tag, a class, an id or an attribute,
// which is the whole of what the page script asks its own document for.
let focusedNode = null;
function hasClass(node, name) {
  return (node.className || "").split(/\s+/).includes(name);
}
function stepsOf(path) {
  const parts = path.replace(/\s*>\s*/g, " > ").trim().split(/\s+/);
  const list = [];
  let combinator = " ";
  for (const part of parts) {
    if (part === ">") { combinator = ">"; continue; }
    list.push({ combinator, compound: part });
    combinator = " ";
  }
  return list;
}
function matchCompound(node, compound) {
  if (!node || node.nodeType !== 1) return false;
  const parts = compound.match(/[a-zA-Z][\w-]*|[.#][\w-]+|\[[^\]]*\]|\*/g) || [];
  if (parts.join("") !== compound) return false;
  for (const part of parts) {
    if (part === "*") continue;
    if (part[0] === ".") { if (!hasClass(node, part.slice(1))) return false; }
    else if (part[0] === "#") { if (node.id !== part.slice(1)) return false; }
    else if (part[0] === "[") {
      const value = node[part.slice(1, -1).split("=")[0]];
      if (value === undefined || value === null || value === false || value === "" || value === 0) return false;
    } else if (node.tagName !== part.toUpperCase()) return false;
  }
  return true;
}
function matchesAt(node, list, index) {
  if (!node || node.nodeType !== 1) return false;
  if (!matchCompound(node, list[index].compound)) return false;
  if (index === 0) return true;
  if (list[index].combinator === ">") return matchesAt(node.parentNode, list, index - 1);
  for (let up = node.parentNode; up; up = up.parentNode) if (matchesAt(up, list, index - 1)) return true;
  return false;
}
function matches(node, selector) {
  return selector.split(",").some((part) => {
    const list = stepsOf(part);
    return list.length > 0 && matchesAt(node, list, list.length - 1);
  });
}
function descendants(node) {
  const found = [];
  for (const kid of node.children || []) {
    if (kid.nodeType !== 1) continue;
    found.push(kid);
    found.push(...descendants(kid));
  }
  return found;
}
function detach(node) {
  const parent = node.parentNode;
  if (parent) parent.children = parent.children.filter((kid) => kid !== node);
  node.parentNode = null;
}
function fire(node, type, extra) {
  const event = { type, target: node, defaultPrevented: false, ...extra };
  event.preventDefault = () => { event.defaultPrevented = true; };
  let stopped = false;
  event.stopPropagation = () => { stopped = true; };
  for (let at = node; at && !stopped; at = at.parentNode) {
    for (const handler of ((at.handlers || {})[type] || [])) handler(event);
  }
  return event;
}
function fakeElement(tag) {
  const node = {
    tagName: tag.toUpperCase(), nodeType: 1, children: [], parentNode: null,
    className: "", value: "", checked: false, id: "", textContent: "", hidden: false, open: false, handlers: {}, style: {},
  };
  node.setAttribute = (name, value) => { node[name] = value; };
  node.removeAttribute = (name) => { if (name === "style") node.style = {}; else delete node[name]; };
  node.getBoundingClientRect = () => ({ left: 0, top: 0, right: 800, bottom: 600, width: 800, height: 600 });
  node.setPointerCapture = (id) => { node.captured = id; };
  node.releasePointerCapture = () => { node.captured = null; };
  node.cloneNode = (deep) => {
    const copy = fakeElement(tag);
    const skip = ["children", "parentNode", "handlers", "style", "classList"];
    for (const key of Object.keys(node)) if (!skip.includes(key) && typeof node[key] !== "function") copy[key] = node[key];
    copy.style = { ...node.style };
    if (deep) copy.append(...node.children.map((kid) => (kid.cloneNode ? kid.cloneNode(true) : { ...kid, parentNode: null })));
    return copy;
  };
  node.append = (...kids) => { for (const kid of kids) { detach(kid); kid.parentNode = node; node.children.push(kid); } };
  node.prepend = (...kids) => { for (const kid of kids) { detach(kid); kid.parentNode = node; node.children.unshift(kid); } };
  node.before = (kid) => {
    const parent = node.parentNode;
    if (!parent) return;
    kid.parentNode = parent;
    parent.children.splice(parent.children.indexOf(node), 0, kid);
  };
  node.replaceChildren = (...kids) => { node.children = []; node.append(...kids); };
  node.remove = () => {
    const parent = node.parentNode;
    if (parent) parent.children = parent.children.filter((kid) => kid !== node);
    node.parentNode = null;
  };
  node.querySelectorAll = (selector) => descendants(node).filter((kid) => matches(kid, selector));
  node.querySelector = (selector) => node.querySelectorAll(selector)[0] || null;
  node.closest = (selector) => {
    for (let at = node; at; at = at.parentNode) if (matches(at, selector)) return at;
    return null;
  };
  node.addEventListener = (name, handler) => {
    (node.handlers[name] = node.handlers[name] || []).push(handler);
    if (typeof node[name] !== "function") node[name] = handler;
  };
  node.focus = () => { node.focused = true; focusedNode = node; };
  node.select = () => { node.selectionStart = 0; node.selectionEnd = node.value.length; };
  node.scrollIntoView = () => { node.scrolled = true; };
  node.classList = {
    add: (...names) => { const seen = new Set(node.className.split(/\s+/).filter(Boolean)); names.forEach((name) => seen.add(name)); node.className = [...seen].join(" "); },
    remove: (...names) => { const seen = new Set(node.className.split(/\s+/).filter(Boolean)); names.forEach((name) => seen.delete(name)); node.className = [...seen].join(" "); },
    contains: (name) => hasClass(node, name),
    toggle: (name) => { if (hasClass(node, name)) node.classList.remove(name); else node.classList.add(name); },
  };
  Object.defineProperties(node, {
    parentElement: { get: () => node.parentNode },
    nextSibling: {
      get: () => {
        const parent = node.parentNode;
        return parent ? parent.children[parent.children.indexOf(node) + 1] || null : null;
      },
    },
    cells: { get: () => node.children.filter((kid) => kid.tagName === "TD" || kid.tagName === "TH") },
    rows: {
      get: () => {
        const parts = node.children.filter((kid) => kid.tagName === "THEAD" || kid.tagName === "TBODY" || kid.tagName === "TFOOT");
        const source = parts.length ? parts : [node];
        return source.flatMap((part) => part.children.filter((kid) => kid.tagName === "TR"));
      },
    },
    tHead: { get: () => node.children.find((kid) => kid.tagName === "THEAD") || null },
    isConnected: {
      get: () => {
        let at = node;
        while (at.parentNode) at = at.parentNode;
        return at === document.body;
      },
    },
  });
  if (node.tagName === "DIALOG") {
    node.showModal = () => { node.open = true; node.showModalCalls = (node.showModalCalls || 0) + 1; };
    node.close = () => {
      const was = node.open;
      node.open = false;
      if (was) fire(node, "close");
    };
  }
  return node;
}
const document = {
  body: null,
  handlers: {},
  createElement(tag) { return fakeElement(tag); },
  createTextNode(text) { return { nodeType: 3, textContent: text, parentNode: null }; },
  getElementById(id) { return descendants(document.body).find((kid) => kid.id === id) || null; },
  querySelector(selector) { return document.body.querySelector(selector); },
  querySelectorAll(selector) { return document.body.querySelectorAll(selector); },
  contains(node) { for (let at = node; at; at = at.parentNode) if (at === document.body) return true; return false; },
  addEventListener(name, handler) { (document.handlers[name] = document.handlers[name] || []).push(handler); },
};
document.body = fakeElement("body");
Object.defineProperty(globalThis, "window", {
  configurable: true,
  writable: true,
  value: { addEventListener: (name, handler) => document.addEventListener(name, handler), matchMedia: () => ({ matches: false }) },
});
Object.defineProperty(globalThis, "location", { configurable: true, writable: true, value: { hash: "" } });
// The page of a served session reads its token from the query of its address; a page opened from disk has none. The kinds
// that read the constants of the script set the address before they evaluate them.
function locate(protocol, search) {
  Object.defineProperty(globalThis, "location", { configurable: true, writable: true, value: { hash: "", protocol, search } });
}
const pageConstants = () => ["SESSION_TOKEN", "SERVED", "POST_URL"].map((name) => constant(js, name)).join("\n");
// The fetch of the page: every call recorded as (url, init), the answer whatever the case hands in.
const fetchCalls = [];
function fakeFetch(reply) {
  fetchCalls.length = 0;
  Object.defineProperty(globalThis, "fetch", {
    configurable: true,
    writable: true,
    value: (url, init) => { fetchCalls.push({ url, init }); return reply(); },
  });
}
const answering = (status, body) => () => Promise.resolve({ status, json: () => Promise.resolve(body) });
const wait = () => new Promise((resolve) => setTimeout(resolve, 0));
// The press of the bar of the page: the button, the send button of its confirm dialog, and the body the fetch carried.
async function postFromBar() {
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  bar.children[0].click();
  const dialog = document.querySelectorAll("dialog").find((node) => hasClass(node, "postit-confirm"));
  dialog.querySelector(".postit-send").click();
  await wait();
  return fetchCalls.map((call) => call.init.body);
}
const posted = () => answering(200, { status: "posted", review: { event: "COMMENT", id: 5101, url: null, comments: [] } });
function setup(payload, raised) {
  postit = payload;
  POSTIT = payload ? payload.comments : [];
  POSTIT_IDS = new Set(POSTIT.map((comment) => comment.id));
  RAISED = raised === undefined ? realRaised : raised;
  OFFDIFF = [];
  postitBoxes.clear();
  postitButton = null;
  postitStatus = null;
  postitResult = null;
  postitLocked = false;
  document.body = { children: [], append(...kids) { this.children.push(...kids); } };
}
if (kind === "columns") {
  eval(constant(js, "POSTIT_HEAD") + "\n" + block(js, "isFindingsTable"));
  const heads = marked(page).split("\n")
    .filter((line) => line.startsWith("| ID |") || line.startsWith("| Prior item |"))
    .map((line) => line.split("|").slice(1, -1).map((cell) => cell.trim()));
  const table = (names) => ({ tHead: { rows: [{ cells: names.map((name) => ({ textContent: name })) }] } });
  const findings = heads.filter((head) => head.includes("Severity"));
  const fyi = heads.find((head) => head.includes("Location") && !head.includes("Severity"));
  const prior = heads.find((head) => head.includes("Prior item"));
  say(findings.length === 4 && findings.every((head) => isFindingsTable(table(head)))
    && Boolean(fyi) && !isFindingsTable(table(fyi))
    && Boolean(prior) && !isFindingsTable(table(prior)));
}
if (kind === "cells") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox", "postitCell"].map((name) => block(js, name)).join("\n"));
  const speaker = (id) => {
    const cell = postitCell(id);
    return { cell, box: cell.children[0] };
  };
  const inline = speaker("B1");
  const twoLocations = speaker("H2");
  const noLocation = speaker("G2");
  const noLine = speaker("Q4");
  say(inline.cell.children.length === 1 && Boolean(inline.box) && inline.box.tagName === "INPUT"
    && inline.box.type === "checkbox" && inline.box.className === "postit-box" && inline.box.value === "B1"
    && inline.box["aria-label"] === "Post it B1" && inline.box.checked === false && inline.box.disabled !== true
    && twoLocations.cell.children.length === 1 && Boolean(twoLocations.box) && twoLocations.box.value === "H2"
    && twoLocations.box.checked === false && twoLocations.box.disabled !== true
    && twoLocations.box["aria-label"] === "Post it H2"
    && noLocation.box.value === "G2" && noLocation.box.disabled !== true && noLocation.box["aria-label"] === "Post it G2"
    && noLine.box.value === "Q4" && noLine.box.disabled !== true && noLine.box["aria-label"] === "Post it Q4");
}
if (kind === "labels") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox"].map((name) => block(js, name)).join("\n"));
  const noDraft = real.comments.map((comment) => (comment.id === "L1" ? { ...comment, draft: null } : comment));
  setup({ ...real, comments: noDraft });
  const open = ["B1", "H2", "G2", "Q4", "L1"].map((id) => postitBox(id));
  const ids = ["B1", "H2", "G2", "Q4", "L1"];
  const postable = open.every((box, at) => box.disabled !== true && box["aria-label"] === "Post it " + ids[at]);
  setup({ ...real, comments: [] });
  const range = postitBox("B1");
  say(postable && range.disabled === true && range["aria-label"] === "Post it B1 (range target)");
}
if (kind === "offdiff-box") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox"].map((name) => block(js, name)).join("\n"));
  setup({ ...real, comments: real.comments.filter((comment) => comment.id !== "Q2") });
  OFFDIFF = ["Q2"];
  const off = postitBox("Q2");
  const range = postitBox("Q9");
  const open = postitBox("B1");
  say(off.disabled === true && off["aria-label"] === "Post it Q2 (not on a changed line)" && !postitBoxes.has("Q2")
    && range.disabled === true && range["aria-label"] === "Post it Q9 (range target)"
    && open.disabled !== true && open["aria-label"] === "Post it B1");
}
if (kind === "payload-locations") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox"].map((name) => block(js, name)).join("\n"));
  const two = { id: "H2", severity: "HIGH", path: "src/order.ts", start: 10, end: 14, draft: "+1 Could we rethrow after logging the ids?" };
  setup({ ...real, comments: [...real.comments.filter((comment) => comment.id !== "H2"), two] }, {});
  const boxTwo = postitBox("H2");
  const boxNone = postitBox("G2");
  const boxNulls = postitBox("Q4");
  say(boxTwo.disabled !== true && boxTwo["aria-label"] === "Post it H2"
    && boxNone.disabled !== true && boxNone["aria-label"] === "Post it G2"
    && boxNulls.disabled !== true && boxNulls["aria-label"] === "Post it Q4");
}
if (kind === "off-boxes") {
  locate("http:", "?token=t");
  eval(pageConstants() + "\n" + ["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox", "postitCell", "confirmPostit", "postitPanel"].map((name) => block(js, name)).join("\n"));
  setup(real);
  postitPanel();
  const live = postitBox("B1");
  const off = postitCell("F1").children[0];
  setPostitBoxes("F1", true);
  const apart = Boolean(off) && off.checked === false && !postitBoxes.has("F1");
  if (off) off.checked = true;
  refreshPostit();
  const counted = checkedIds().length === 0;
  live.checked = true;
  live.change();
  const on = postitButton.disabled === false && checkedIds().join(",") === "B1";
  live.checked = false;
  live.change();
  say(apart && counted && on && postitButton.disabled === false && checkedIds().length === 0);
}
if (kind === "panel-empty") {
  locate("http:", "?token=t");
  eval(pageConstants() + "\n" + block(js, "postitPanel"));
  setup({ ...real, comments: [] });
  postitPanel();
  say(document.body.children.length === 0);
}
if (kind === "panel-ready") {
  locate("http:", "?token=t");
  eval(pageConstants() + "\n" + ["confirmPostit", "refreshPostit", "postitPanel"].map((name) => block(js, name)).join("\n"));
  setup(real);
  postitPanel();
  const bar = document.body.children[0];
  const button = bar && bar.children[0];
  const status = bar && bar.children[1];
  say(document.body.children.length === 1 && Boolean(bar) && bar.className === "postit-bar" && Boolean(button)
    && button.textContent === "Review..." && button.disabled === false
    && Boolean(status) && status["role"] === "status");
}
// The posting flow, over the tree of a whole page: the address the page was opened from decides whether it can post, and
// every case below ticks boxes of the findings table, presses the button of the bar and answers the fake fetch.
if (kind.startsWith("post-")) {
  const addresses = { "post-file": ["file:", ""], "post-notoken": ["http:", ""], "post-filetoken": ["file:", "?token=t"] };
  const [protocol, search] = addresses[kind] || ["http:", "?token=t"];
  locate(protocol, search);
  if (kind === "post-offdiff") payloadPage({ ...real, comments: real.comments.filter((comment) => comment.id !== "Q2") }, ["Q2"]);
  else payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  postitPanel();
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  const button = bar.children[0];
  const status = bar.children[1];
  const mark = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row.cells[0].children[0];
    box.checked = true;
    box.change();
  };
  const confirmation = () => document.querySelectorAll("dialog").find((node) => hasClass(node, "postit-confirm")) || null;
  const pressed = () => {
    button.click();
    return confirmation();
  };
  const choose = (dialog) => dialog.querySelector(".postit-send").click();
  const cancel = (dialog) => dialog.querySelectorAll("button").find((node) => node.textContent === "Cancel").click();
  const radios = (dialog) => dialog.querySelectorAll("input").filter((node) => node.type === "radio");
  const pick = (dialog, value) => { const radio = radios(dialog).find((node) => node.value === value); radio.checked = true; radio.change(); };
  const typeBody = (dialog, text) => { const area = dialog.querySelector("#postit-review-body"); area.value = text; fire(area, "input"); };
  const textOf = (dialog, selector) => { const node = dialog.querySelector(selector); return node ? node.textContent : null; };
  const AW = "Approve is a stronger action: GitHub records your approval under your name, and it can let the pull request merge.";
  const RW = "Request changes is a stronger action: GitHub records a review under your name that asks for changes before merging.";
  const COMMENT_HINT = "A Comment review needs a ticked comment or a review body.";
  const REQUEST_HINT = "Request changes needs a review body.";
  const placed = [{ id: "B1", location: "src/pay.ts:30-32" }, { id: "G2", location: "general" }];
  const reviewAnswer = (event, url) => answering(200, { status: "posted", review: { event, id: 5101, url, comments: placed } });
  const failedAnswer = (error) => answering(502, { status: "failed", attempt: { event: "APPROVE", comments: placed, error } });
  const texts = (node) => descendants(node).map((kid) => kid.textContent);
  const two = () => { mark("B1"); mark("G2"); };
  const run = async () => {
    if (kind === "post-served") {
      const before = button.disabled === false && status.textContent === "";
      say(before && button.textContent === "Review..." && fetchCalls.length === 0 && confirmation() === null);
    }
    if (kind === "post-file" || kind === "post-notoken" || kind === "post-filetoken") {
      mark("B1");
      say(button.disabled === true && status.textContent === "Posting needs this page opened by code_review.py serve."
        && fetchCalls.length === 0);
    }
    if (kind === "post-single") {
      fakeFetch(reviewAnswer("COMMENT", null));
      mark("B1");
      const shown = texts(pressed());
      say(shown.includes("Post a review to " + real.target + " with 1 comment?") && !shown.some((text) => text.includes("with 1 comments")));
    }
    if (kind === "post-links") {
      fakeFetch(reviewAnswer("COMMENT", "javascript:alert(1)"));
      two();
      choose(pressed());
      await wait();
      const links = descendants(bar).filter((node) => node.tagName === "A");
      const unsafe = links[0];
      say(links.length === 1 && unsafe.textContent === "Open the review" && !unsafe.href && !unsafe.target && !unsafe.rel
        && status.textContent === "Review posted: Comment, 2 comments.");
    }
    if (kind === "post-403") {
      fakeFetch(answering(403, { status: "forbidden" }));
      two();
      choose(pressed());
      await wait();
      say(status.textContent === "The server refused the request (403)." && button.disabled === false
        && descendants(bar).filter((node) => node.tagName === "LI").length === 0);
    }
    if (kind === "post-offdiff") {
      const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "Q2");
      const off = row.cells[0].children[0];
      mark("G2");
      const dialog = pressed();
      const everything = texts(dialog).join("\n");
      say(off.disabled === true && off["aria-label"] === "Post it Q2 (not on a changed line)"
        && textOf(dialog, ".postit-confirm-title") === "Post a review to " + real.target + " with 1 comment?"
        && dialog.querySelectorAll(".postit-confirm-head").map((node) => node.textContent).join("|") === "G2 · GAP · general"
        && !everything.includes("Q2"));
    }
    if (kind === "post-dialog") {
      fakeFetch(reviewAnswer("COMMENT", null));
      two();
      const dialog = pressed();
      const draftOf = (id) => real.comments.find((comment) => comment.id === id).draft;
      const heads = dialog.querySelectorAll(".postit-confirm-head").map((node) => node.textContent);
      const bodies = dialog.querySelectorAll(".postit-confirm-body");
      const items = dialog.querySelectorAll(".postit-confirm-item");
      const choices = radios(dialog);
      const labels = dialog.querySelector(".postit-confirm-actions").children.map((node) => node.textContent);
      const open = dialog.open === true && dialog["aria-label"] === "Post review" && fetchCalls.length === 0
        && textOf(dialog, ".postit-confirm-title") === "Post a review to " + real.target + " with 2 comments?"
        && dialog.querySelectorAll("ul").length === 1 && items.length === 2
        && items.every((node) => node.children.length === 2 && node.children[0].tagName === "P" && node.children[1].tagName === "PRE")
        && heads.join("|") === "B1 · BLOCK · src/pay.ts:30-32|G2 · GAP · general"
        && bodies.map((node) => node.textContent).join("|") === [draftOf("B1"), draftOf("G2")].join("|")
        && textOf(dialog, ".postit-confirm-note") === "Comments with no line go into the review body, after your text."
        && textOf(dialog, "legend") === "Action"
        && choices.map((node) => node.value).join() === "COMMENT,APPROVE,REQUEST_CHANGES"
        && choices.every((node) => node.name === "postit-event") && choices.map((node) => node.checked).join() === "true,false,false"
        && textOf(dialog, ".postit-warning") === "" && dialog.querySelector(".postit-warning")["aria-live"] === "polite"
        && dialog.querySelector("#postit-review-body").value === "" && textOf(dialog, ".postit-review-body .postit-editor-label") === "Review body (optional)"
        && textOf(dialog, ".postit-hint") === "" && labels.join("|") === "Cancel|Post review: Comment"
        && dialog.querySelector(".postit-send").disabled === false;
      cancel(dialog);
      await wait();
      say(open && dialog.open === false && confirmation() === null && fetchCalls.length === 0
        && button.disabled === false && status.textContent === "");
    }
    if (kind === "post-bodies-text") {
      const editorOf = (id) => sectionOf(id).children.find((node) => hasClass(node, "postit-editor")).children.find((node) => node.tagName === "TEXTAREA");
      const first = editorOf("B1");
      first.value = "<b>x</b>";
      fire(first, "input");
      const second = editorOf("G1");
      second.value = "   ";
      fire(second, "input");
      mark("B1");
      mark("G1");
      const dialog = pressed();
      const bodies = dialog.querySelectorAll(".postit-confirm-body");
      say(bodies.map((node) => node.textContent).join("|") === "<b>x</b>|(empty)" && bodies.every((node) => node.children.length === 0)
        && descendants(dialog).every((node) => node.tagName !== "B"));
    }
    if (kind === "post-action") {
      two();
      const dialog = pressed();
      const send = dialog.querySelector(".postit-send");
      pick(dialog, "APPROVE");
      const approve = send.textContent === "Post review: Approve" && textOf(dialog, ".postit-warning") === AW && send.disabled === false
        && radios(dialog).map((node) => node.checked).join() === "false,true,false";
      pick(dialog, "REQUEST_CHANGES");
      const request = send.textContent === "Post review: Request changes" && textOf(dialog, ".postit-warning") === RW && send.disabled === false;
      pick(dialog, "COMMENT");
      say(approve && request && send.textContent === "Post review: Comment" && textOf(dialog, ".postit-warning") === "");
    }
    if (kind === "post-zero") {
      const first = pressed();
      const send = first.querySelector(".postit-send");
      const empty = textOf(first, ".postit-confirm-title") === "Post a review to " + real.target + " with 0 comments?"
        && first.querySelector("ul") === null && first.querySelector(".postit-confirm-note") === null;
      const comment = send.disabled === true && textOf(first, ".postit-hint") === COMMENT_HINT;
      typeBody(first, "LGTM");
      const typed = send.disabled === false && textOf(first, ".postit-hint") === "";
      typeBody(first, "");
      pick(first, "APPROVE");
      const approve = send.disabled === false && textOf(first, ".postit-hint") === "";
      pick(first, "REQUEST_CHANGES");
      const request = send.disabled === true && textOf(first, ".postit-hint") === REQUEST_HINT;
      cancel(first);
      mark("B1");
      const inline = pressed();
      pick(inline, "REQUEST_CHANGES");
      const refused = inline.querySelector(".postit-send").disabled === true && textOf(inline, ".postit-hint") === REQUEST_HINT;
      cancel(inline);
      mark("G2");
      const general = pressed();
      pick(general, "REQUEST_CHANGES");
      say(empty && comment && typed && approve && request && refused
        && general.querySelector(".postit-send").disabled === false && textOf(general, ".postit-hint") === "");
    }
    if (kind === "post-send") {
      fakeFetch(reviewAnswer("APPROVE", null));
      mark("L2");
      mark("B1");
      const dialog = pressed();
      pick(dialog, "APPROVE");
      typeBody(dialog, "Ship it.");
      choose(dialog);
      const during = status.textContent === "Posting..." && button.disabled === true;
      const wanted = JSON.stringify({ ...postitSelection(), event: "APPROVE", body: "Ship it." });
      await wait();
      const call = fetchCalls[0] || {};
      const init = call.init || {};
      say(during && fetchCalls.length === 1 && call.url === "/post" && init.method === "POST"
        && JSON.stringify(init.headers) === JSON.stringify({ "Content-Type": "application/json", "X-Postit-Token": "t" })
        && init.body === wanted && JSON.parse(init.body).comments.map((comment) => comment.id).join() === "B1,L2"
        && JSON.parse(init.body).event === "APPROVE" && JSON.parse(init.body).body === "Ship it.");
    }
    if (kind === "post-posted") {
      fakeFetch(reviewAnswer("APPROVE", "https://git.example.test/acme/widget/pull/12#pullrequestreview-5101"));
      two();
      const dialog = pressed();
      pick(dialog, "APPROVE");
      choose(dialog);
      await wait();
      const links = descendants(bar).filter((node) => node.tagName === "A");
      const rows = descendants(bar).filter((node) => node.tagName === "LI").map((node) => node.textContent);
      say(status.textContent === "Review posted: Approve, 2 comments." && links.length === 1
        && links[0].textContent === "Open the review" && links[0].href === "https://git.example.test/acme/widget/pull/12#pullrequestreview-5101"
        && links[0].rel === "noopener noreferrer" && links[0].target === "_blank"
        && rows.filter((text) => text.includes(" · ")).join("|") === "B1 · src/pay.ts:30-32|G2 · general"
        && button.disabled === true);
    }
    if (kind === "post-failed") {
      fakeFetch(failedAnswer("gh: <b>Can not</b> approve"));
      two();
      const dialog = pressed();
      pick(dialog, "APPROVE");
      choose(dialog);
      await wait();
      const rows = descendants(bar).filter((node) => node.tagName === "LI");
      say(status.textContent === "The review was not posted:" && rows.map((node) => node.textContent).join("|") === "gh: <b>Can not</b> approve"
        && rows.every((node) => node.children.length === 0) && descendants(bar).every((node) => node.tagName !== "B")
        && button.disabled === false && pressed() !== null);
    }
    if (kind === "post-persist") {
      two();
      const first = pressed();
      pick(first, "APPROVE");
      typeBody(first, "Ship it.");
      cancel(first);
      const second = pressed();
      say(second !== first && second.querySelector("#postit-review-body").value === "Ship it."
        && radios(second).map((node) => node.checked).join() === "true,false,false"
        && textOf(second, ".postit-warning") === "" && fetchCalls.length === 0);
    }
    if (kind === "post-rejected") {
      const problems = ["comments[0].draft: G2 has no draft: the body must be a non-empty string", "comments[1].head_sha: stale"];
      fakeFetch(answering(422, { status: "rejected", problems }));
      two();
      choose(pressed());
      await wait();
      const rows = descendants(bar).filter((node) => node.tagName === "LI").map((node) => node.textContent);
      say(status.textContent === "Nothing was posted:" && rows.join("|") === problems.join("|") && button.disabled === false);
    }
    if (kind === "post-down") {
      fakeFetch(() => Promise.reject(new TypeError("Failed to fetch")));
      two();
      choose(pressed());
      await wait();
      say(status.textContent === "The server is not running: the session ended after posting or after its timeout."
        && button.disabled === false);
    }
  };
  run().catch(() => say(0));
}
if (kind === "empty-columns") {
  const head = JSON.parse(js.match(/const POSTIT_HEAD = (\[[^\]]*\]);/)[1]);
  eval(constant(js, "POSTIT_HEAD") + "\n" + ["isFindingsTable", "postitBox", "postitCell", "postitColumns"].map((name) => block(js, name)).join("\n"));
  const table = () => {
    const cells = head.map((name) => ({ textContent: name }));
    const row = { cells: [{ textContent: "B1" }, { textContent: "BLOCK" }, { textContent: "pay.ts:30" }, { textContent: "code-qa" }, { textContent: "a title" }] };
    row.prepend = (cell) => row.cells.unshift(cell);
    return { tHead: { rows: [{ cells, prepend: (cell) => cells.unshift(cell) }] }, rows: [row], querySelectorAll: () => [row] };
  };
  const columns = (payload) => {
    setup(payload);
    const box = table();
    globalThis.out = { querySelectorAll: () => [box] };
    postitColumns();
    return [box.tHead.rows[0].cells.length, box.rows[0].cells.length];
  };
  const empty = columns({ ...real, comments: [] });
  const full = columns(real);
  say(empty[0] === head.length && empty[1] === 5 && full[0] === head.length + 1 && full[1] === 6);
}
if (kind === "jumps") {
  eval(constant(js, "OPEN_SECTIONS") + "\n" + ["sectionId", "details", "countFindings", "grouped", "groupCount", "span", "section"].map((name) => block(js, name)).join("\n"));
  const element = (tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };
  const ids = new Set();
  for (const line of marked(page).split("\n")) {
    if (!line.startsWith("## ")) continue;
    for (const node of section(element("h2", line.slice(3)), [])) if (node && node.id) ids.add(node.id);
  }
  const jumps = JSON.parse(js.match(/const JUMP = (\[[\s\S]*?\]);/)[1]);
  say(jumps.length > 0 && jumps.every((entry) => ids.has(entry[1])));
}
if (kind === "columns-dom") {
  eval(constant(js, "POSTIT_HEAD") + "\n" + ["isFindingsTable", "postitBox", "postitCell", "postitColumns"].map((name) => block(js, name)).join("\n"));
  const head = JSON.parse(js.match(/const POSTIT_HEAD = (\[[^\]]*\]);/)[1]);
  const draw = (names, list) => {
    const cells = names.map((name) => ({ textContent: name, className: "" }));
    const rows = list.map((id) => {
      const row = { cells: [{ textContent: id, className: "" }, ...names.slice(1).map(() => ({ textContent: "", className: "" }))] };
      row.prepend = (cell) => row.cells.unshift(cell);
      return row;
    });
    return {
      tHead: { rows: [{ cells, prepend: (cell) => cells.unshift(cell) }] },
      rows,
      querySelectorAll: () => rows,
    };
  };
  const groups = [["B1", "H2"], ["H1", "L2"], ["G2", "G1"], ["N1", "Q4"]];
  const findings = groups.map((list) => draw(head, list));
  const fyi = draw(["ID", "Location", "Sources", "Title"], ["Q2"]);
  const prior = draw(["Prior item", "Title", "Status"], ["r1:H1"]);
  const short = draw(["ID", "Severity", "Location", "Title"], ["L1"]);
  const tables = [...findings, fyi, prior, short];
  setup(real);
  globalThis.out = { querySelectorAll: () => tables };
  postitColumns();
  const postable = new Set(POSTIT.map((comment) => comment.id));
  const first = (node) => node.tHead.rows[0].cells[0];
  const boxOf = (row, id) => {
    const cell = row.cells[0];
    const box = cell.children[0];
    const aria = postable.has(id) ? "Post it " + id : "Post it " + id + " (range target)";
    return cell.tagName === "TD" && cell.className === "postit-cell" && cell.children.length === 1
      && box.tagName === "INPUT" && box.type === "checkbox" && box.value === id && box.checked === false
      && box.disabled !== postable.has(id) && box["aria-label"] === aria;
  };
  let carried = 0;
  findings.forEach((table, at) => {
    if (first(table).textContent !== "Post it" || first(table).className !== "postit-head") return;
    if (table.tHead.rows[0].cells.length !== head.length + 1) return;
    table.rows.forEach((row, index) => {
      const id = groups[at][index];
      if (row.cells.length !== head.length + 1) return;
      if (boxOf(row, id)) carried += 1;
    });
  });
  const boxes = tables.reduce((total, table) => total
    + table.rows.reduce((sum, row) => sum + (row.cells[0].children || []).length, 0), 0);
  const untouched = (table, name, size) => first(table).textContent === name && first(table).className === ""
    && table.tHead.rows[0].cells.length === size
    && table.rows.every((row) => row.cells.length === size && row.cells[0].className === "");
  say(carried === 8 && boxes === 8
    && untouched(fyi, "ID", 4) && untouched(prior, "Prior item", 3) && untouched(short, "ID", 4));
}
if (kind === "selection") {
  eval(constant(js, "drafts") + "\n" + ["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox", "postitSelection"].map((name) => block(js, name)).join("\n"));
  setup(real);
  const later = postitBox("L2");
  const earlier = postitBox("B1");
  postitBox("N1");
  later.checked = true;
  later.change();
  earlier.checked = true;
  earlier.change();
  const picked = JSON.parse(JSON.stringify(postitSelection(), null, 2));
  const kept = ["schema", "target", "round", "head_sha", "report", "event", "body"];
  const whole = (comment) => JSON.stringify(real.comments.find((one) => one.id === comment.id));
  say(Object.keys(picked).join(",") === "schema,target,round,head_sha,report,event,body,comments"
    && kept.every((key) => picked[key] === real[key])
    && picked.comments.map((comment) => comment.id).join(",") === "B1,L2"
    && picked.comments.every((comment) => JSON.stringify(comment) === whole(comment)));
}

// The page the modal opens over: the tree marked builds out of the report, section by section, as the browser holds it.
// Every node comes from the markdown of the round, and the label of each block of an explanation is read off the line that
// writes it, so what the modal shows is compared against the report and not against the script that moves the nodes.
function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function rowCells(line) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}
function plainCell(text) {
  return text.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").trim();
}
function tableFrom(lines) {
  const table = el("table");
  const head = el("thead");
  const headRow = el("tr");
  for (const name of rowCells(lines[0])) headRow.append(el("th", name));
  head.append(headRow);
  const body = el("tbody");
  for (const line of lines.slice(2)) {
    const row = el("tr");
    for (const name of rowCells(line)) row.append(el("td", plainCell(name)));
    body.append(row);
  }
  table.append(head, body);
  return table;
}
function bodyOf(lines, heading) {
  const start = lines.findIndex((line) => line.startsWith("## " + heading));
  const body = [];
  for (let at = start + 1; start >= 0 && at < lines.length && !lines[at].startsWith("## "); at++) body.push(lines[at]);
  return body;
}
function fyiIds(lines) {
  const body = bodyOf(lines, "Findings");
  const start = body.findIndex((line) => line.startsWith("### FYI"));
  const ids = [];
  let at = start + 1;
  while (start >= 0 && at < body.length && !body[at].trim().startsWith("|")) at += 1;
  for (at += 2; start >= 0 && at < body.length && body[at].trim().startsWith("|"); at++) ids.push(rowCells(body[at])[0]);
  return ids;
}
function flowNodes(lines) {
  const block = el("pre");
  block.className = "mermaid";
  block.textContent = bodyOf(lines, "Flow").join("\n");
  return block;
}
function findingsNodes(lines) {
  const body = bodyOf(lines, "Findings");
  const nodes = [];
  for (let at = 0; at < body.length; at++) {
    if (body[at].startsWith("### ")) {
      nodes.push(el("h3", body[at].slice(4)));
      continue;
    }
    if (!body[at].trim().startsWith("|")) continue;
    const rows = [];
    for (; at < body.length && body[at].trim().startsWith("|"); at++) rows.push(body[at]);
    at -= 1;
    nodes.push(tableFrom(rows));
  }
  return nodes;
}
function labelOf(line, quoted) {
  if (quoted) return line.startsWith("Draft comment:") ? "draft" : "raised";
  if (line.startsWith("Sources: ")) return "sources";
  if (line.startsWith("Example: ")) return "example";
  if (line.startsWith("Suggested fix:")) return "fix";
  if (line.startsWith("Already raised by ")) return "raised";
  if (line.startsWith("Locations: ") || line.startsWith("Outside the diff: ")) return "aside";
  return "text";
}
function explanationGroups(lines) {
  const body = bodyOf(lines, "Explanation");
  const groups = [];
  let group = null;
  for (let at = 0; at < body.length; at++) {
    const line = body[at];
    if (line.startsWith("### ")) {
      group = { id: line.slice(4).split(" ")[0], heading: el("h3", line.slice(4)), blocks: [] };
      groups.push(group);
      continue;
    }
    if (!group || !line.trim()) continue;
    if (line === "---") {
      group.blocks.push({ label: "rule", node: el("hr") });
      continue;
    }
    if (line.startsWith("```")) {
      const fence = [];
      for (at += 1; at < body.length && !body[at].startsWith("```"); at++) fence.push(body[at]);
      const pre = el("pre");
      pre.append(el("code", fence.join("\n")));
      group.blocks.push({ label: "code", node: pre });
      continue;
    }
    if (line.startsWith("> ")) {
      const quoted = [];
      for (; at < body.length && body[at].startsWith("> "); at++) quoted.push(body[at].slice(2));
      at -= 1;
      group.blocks.push({ label: labelOf(quoted[0], true), node: el("blockquote", quoted.join("\n")) });
      continue;
    }
    const label = labelOf(line, false);
    group.blocks.push({ label, node: el("p", line) });
    if (label === "fix" && body[at + 1] && body[at + 1].startsWith("```")) {
      for (at += 1; at + 1 < body.length && !body[at + 1].startsWith("```"); at++) {} 
      at += 1;
    }
  }
  return groups;
}
function buildPage() {
  const markdown = marked(page);
  const lines = markdown.split("\n");
  document.body = fakeElement("body");
  const report = el("script");
  report.id = "report";
  report.textContent = JSON.stringify(markdown);
  document.body.append(report);
  const out = el("div");
  out.id = "out";
  document.body.append(out);
  const groups = explanationGroups(lines);
  out.append(el("h1", lines.find((line) => line.startsWith("# ")).slice(2)));
  out.append(el("h2", "Flow"), flowNodes(lines));
  out.append(el("h2", "Findings"), ...findingsNodes(lines));
  out.append(el("h2", "Explanation"), ...groups.flatMap((group) => [group.heading, ...group.blocks.map((block) => block.node)]));
  const expected = {};
  for (const group of groups) expected[group.id] = group.blocks.map((block) => block.label).filter((label) => label !== "rule");
  return { markdown, expected, fyi: fyiIds(lines) };
}
// The page a round with a payload opens over: the tree of the report plus the two script elements the page reads its
// payload and the logins of the items already raised from, so the script sees what the browser hands it.
function payloadPage(doc = real, offdiff = null) {
  const spec = buildPage();
  const payload = el("script");
  payload.id = "postit";
  payload.textContent = JSON.stringify(JSON.stringify(doc));
  const raised = el("script");
  raised.id = "postit-raised";
  raised.textContent = JSON.stringify(JSON.stringify(realRaised));
  const suggestions = el("script");
  suggestions.id = "postit-suggestions";
  suggestions.textContent = JSON.stringify(JSON.stringify(realSuggestions));
  document.body.append(payload, raised, suggestions);
  if (offdiff) {
    const off = el("script");
    off.id = "postit-offdiff";
    off.textContent = JSON.stringify(JSON.stringify(offdiff));
    document.body.append(off);
  }
  return spec;
}
// The labels the page shows for one finding, read off the tree the modal holds.
function labelsOf(box) {
  return box.children.filter((node) => node.tagName !== "H3" && !hasClass(node, "finding-review")).map((node) => {
    if (!node.tagName) return "text";
    if (node.tagName === "PRE") return "code";
    if (node.tagName === "BLOCKQUOTE") return labelOf(node.textContent, true);
    if (node.tagName === "P") return labelOf(node.textContent, false);
    return node.tagName.toLowerCase();
  });
}
function pageSource(source) {
  const consts = source.split("\n").filter((line) => /^(const|let) [A-Za-z_$]/.test(line)).join("\n");
  const names = [...source.matchAll(/^(?:async )?function ([A-Za-z0-9_$]+)\(/gm)].map((found) => found[1]);
  return consts + "\n" + names.map((name) => block(source, name)).join("\n");
}
function rowOf(id) {
  return document.querySelectorAll("tbody tr").find((row) => row.cells.length && row.cells[0].textContent.trim() === id) || null;
}
function sectionOf(id) {
  const node = document.getElementById(id);
  return node ? node.closest("section.finding") : null;
}
function dialogOf() {
  return document.querySelectorAll("dialog")[0] || null;
}
const reviewOf = (id) => sectionOf(id).children.find((node) => hasClass(node, "finding-review")) || { tagName: "MISSING", textContent: "missing", handlers: {}, click() {} };
const rowFor = (id) => document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
const tableBox = (id) => rowFor(id).cells[0].children[0];
const openRow = (id) => fire(rowFor(id).cells[2], "click");
if (kind === "modal-dialog") {
  const spec = buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  const held = document.getElementById("out").querySelectorAll("section.finding").map((box) => ({ box, children: [...box.children] }));
  findingModal();
  const dialog = dialogOf();
  const ids = document.querySelectorAll("[id]").map((node) => node.id);
  const carried = Boolean(dialog) && dialog.tagName === "DIALOG" && dialog.className === "finding-dialog" && dialog.open === false
    && dialog.closest("#out") === null && document.contains(dialog)
    && dialog.children.length === held.length + 1
    && dialog.children[0].tagName === "BUTTON" && dialog.children[0].className === "finding-close" && dialog.children[0].textContent !== ""
    && held.length === Object.keys(spec.expected).length
    && dialog.children.slice(1).every((node, at) => node === held[at].box);
  const moved = held.every(({ box, children }) => box.children.length === children.length
    && box.children.every((node, at) => node === children[at]));
  const ordered = held.every(({ box }) => box.children[0].tagName === "H3" && box.children[0].id !== ""
    && spec.expected[box.children[0].id] !== undefined
    && labelsOf(box).join(",") === spec.expected[box.children[0].id].join(","));
  const headed = held.every(({ box }) => ["f-id", "f-place", "f-title"].every((name) => box.children[0].children.some((node) => hasClass(node, name)))
    && box.children[0].children.some((node) => hasClass(node, "sev")));
  const filled = held.every(({ box }) => box.children.slice(1).every((node) => node.children.length > 0 || node.textContent.trim() !== ""));
  say(document.querySelectorAll("dialog").length === 1 && carried && moved && ordered && headed && filled
    && document.getElementById("explanation") === null
    && document.getElementById("out").querySelectorAll("section.finding").length === 0
    && document.getElementById("B1") !== null && ids.length === new Set(ids).size);
}
if (kind === "modal-row") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const row = rowOf("B1");
  const fyi = rowOf("F1");
  const closed = Boolean(dialog) && dialog.open === false;
  fire(row.cells[1], "click");
  say(closed && row["data-finding"] === "B1" && hasClass(row, "finding-row")
    && (fyi === null || (fyi["data-finding"] === undefined && !hasClass(fyi, "finding-row")))
    && dialog.open === true && dialog.showModalCalls === 1
    && sectionOf("B1").hidden === false && sectionOf("H1").hidden === true);
}
if (kind === "modal-hidden") {
  const spec = buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const built = document.querySelectorAll("section.finding");
  const explained = Object.keys(spec.expected).length;
  const ids = built.map((box) => box.children[0].id);
  const atBuild = built.length === explained && built.every((box) => box.hidden === true);
  const noFyi = spec.fyi.length === 4 && spec.fyi.every((id) => !ids.includes(id));
  fire(rowOf("H1").cells[1], "click");
  const active = built.filter((box) => box.hidden === false);
  say(dialog.open === true && atBuild && noFyi && active.length === 1 && active[0] === sectionOf("H1"));
}
if (kind === "modal-id") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const link = rowOf("H2").cells[0].children[0];
  const event = fire(link, "click");
  say(link.tagName === "A" && link.href === "#H2" && event.defaultPrevented === true
    && dialog.open === true && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true
    && location.hash === "");
}
if (kind === "modal-skip") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const row = rowOf("L1");
  const box = el("input");
  box.type = "checkbox";
  const label = el("label", "Mark it");
  const link = el("a", "the ticket");
  link.href = "https://example.test/ticket";
  row.cells[4].append(box, label, link);
  fire(box, "click");
  const afterBox = dialog.open;
  fire(label, "click");
  const afterLabel = dialog.open;
  fire(link, "click");
  const afterLink = dialog.open;
  fire(row.cells[4], "click");
  say(afterBox === false && afterLabel === false && afterLink === false
    && dialog.open === true && sectionOf("L1").hidden === false);
}
if (kind === "modal-hash") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const findings = document.getElementById("findings");
  location.hash = "#H1";
  reveal();
  const opened = dialog.open === true && sectionOf("H1").hidden === false && sectionOf("B1").hidden === true;
  location.hash = "#findings";
  reveal();
  const walked = dialog.open === false && findings.scrolled === true && location.hash === "#findings";
  location.hash = "#B1";
  reveal();
  say(opened && walked && dialog.open === true
    && sectionOf("B1").hidden === false && sectionOf("H1").hidden === true && location.hash === "#B1");
}
if (kind === "modal-switch") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  fire(rowOf("B1").cells[1], "click");
  fire(rowOf("H2").cells[1], "click");
  say(dialog.showModalCalls === 1 && document.querySelectorAll("dialog").length === 1 && dialog.open === true
    && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true);
}
if (kind === "modal-close") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const button = dialog.children[0];
  const first = rowOf("B1");
  const second = rowOf("H2");
  fire(first.cells[1], "click");
  focusedNode = null;
  fire(button, "click");
  const byButton = dialog.open === false && focusedNode === first;
  fire(first.cells[1], "click");
  focusedNode = null;
  fire(dialog, "cancel");
  dialog.close();
  const byEscape = dialog.open === false && focusedNode === first;
  const link = second.cells[0].children[0];
  fire(link, "click");
  focusedNode = null;
  fire(dialog, "click");
  const byBackdrop = dialog.open === false && focusedNode === link;
  fire(first.cells[1], "click");
  fire(second.cells[1], "click");
  focusedNode = null;
  fire(button, "click");
  const original = dialog.open === false && focusedNode === first && sectionOf("H2").hidden === true;
  location.hash = "#B1";
  reveal();
  const reopened = dialog.open === true && sectionOf("B1").hidden === false && location.hash === "#B1";
  say(byButton && byEscape && byBackdrop && original && reopened);
}
if (kind === "modal-still") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  fire(rowOf("H2").cells[1], "click");
  const opened = dialog.open === true && sectionOf("H2").hidden === false;
  fire(sectionOf("H2").children[1], "click");
  const afterInside = dialog.open === true && sectionOf("H2").hidden === false;
  const bar = document.getElementById("out").querySelector(".bar");
  const [expand, collapse] = bar.children;
  fire(expand, "click");
  const afterExpand = dialog.open === true && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true;
  fire(collapse, "click");
  const afterCollapse = dialog.open === true && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true;
  say(opened && afterInside && afterExpand && afterCollapse && dialog.closest("#out") === null);
}
// The editor of a posteable draft: the blockquote of the report gives way to a labelled textarea whose value is the draft
// of the payload, and the finding the payload left out keeps its blockquote and gains no editor.
if (kind === "editor-only") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  if (typeof postitEditors === "function") postitEditors();
  const draftsOf = new Map(real.comments.map((comment) => [comment.id, comment.draft]));
  const editorOf = (box) => box.children.find((node) => hasClass(node, "postit-editor")) || null;
  const quotedIn = (box) => box.children.filter((node) => node.tagName === "BLOCKQUOTE" && node.textContent.startsWith("Draft comment:"));
  const built = document.querySelectorAll("section.finding");
  const withEditor = built.filter((box) => editorOf(box) !== null);
  const ids = withEditor.map((box) => box.children[0].id);
  const edited = withEditor.every((box) => {
    const label = editorOf(box);
    const area = label.children.find((node) => node.tagName === "TEXTAREA" && hasClass(node, "postit-editor-area"));
    return Boolean(area) && area.value === draftsOf.get(box.children[0].id)
      && area.id === "draft-" + box.children[0].id && label.htmlFor === area.id
      && label.children.some((node) => node.textContent === "Draft comment")
      && quotedIn(box).length === 0;
  });
  const raised = sectionOf("H2");
  const raisedArea = raised && editorOf(raised) ? editorOf(raised).children.find((node) => node.tagName === "TEXTAREA") : null;
  say(ids.length === draftsOf.size && ids.every((id) => draftsOf.has(id)) && new Set(ids).size === ids.length && edited
    && built.filter((box) => !draftsOf.has(box.children[0].id)).every((box) => editorOf(box) === null)
    && Boolean(raised) && quotedIn(raised).length === 0 && Boolean(raisedArea) && raisedArea.value.startsWith("+1")
    && draftsOf.has("H2"));
}
// The text a browser hands the blockquote of the draft starts on the line that follows the tag, since the paragraph of the
// draft stands inside it: the editor takes the place of that blockquote too, so the tree of this case carries that newline.
if (kind === "editor-newline") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  const draftsOf = new Map(real.comments.map((comment) => [comment.id, comment.draft]));
  const posteable = document.querySelectorAll("section.finding").filter((box) => draftsOf.has(box.children[0].id));
  const quotedIn = (box) => box.children.filter((node) => node.tagName === "BLOCKQUOTE" && node.textContent.trim().startsWith("Draft comment:"));
  const drafted = posteable.filter((box) => quotedIn(box).length === 1);
  for (const box of drafted) quotedIn(box)[0].textContent = "\n" + quotedIn(box)[0].textContent;
  postitEditors();
  const editorOf = (box) => box.children.find((node) => hasClass(node, "postit-editor")) || null;
  const replaced = drafted.every((box) => {
    const label = editorOf(box);
    const area = label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
    return Boolean(area) && area.value === draftsOf.get(box.children[0].id) && quotedIn(box).length === 0;
  });
  say(posteable.length === draftsOf.size && drafted.length === draftsOf.size && replaced);
}
// What the editor writes is what the page copies: the selection carries the live text of the map as the draft of its
// comment and the edited mark only where that text differs from the payload, which stays as it was written.
if (kind === "editor-selection") {
  locate("http:", "?token=t");
  fakeFetch(posted());
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  postitPanel();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const mark = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row ? row.cells[0].children[0] : null;
    if (!box) throw new Error("no box for " + id);
    box.checked = true;
    box.change();
  };
  const original = (id) => real.comments.find((comment) => comment.id === id);
  const area = areaOf("B1");
  if (area) {
    area.value = "Could we reuse one key per order?";
    fire(area, "input");
  }
  mark("B1");
  mark("H1");
  const picked = postitSelection();
  const byId = (id) => picked.comments.find((comment) => comment.id === id);
  const edited = byId("B1") || {};
  const untouched = byId("H1") || {};
  postFromBar().then((written) => {
    const sent = JSON.parse(written[0] || "{}").comments || [];
    const mine = sent.find((comment) => comment.id === "B1") || {};
    const other = sent.find((comment) => comment.id === "H1") || {};
    say(Boolean(area) && edited.draft === "Could we reuse one key per order?" && edited.edited === true
      && edited.path === original("B1").path && edited.start === original("B1").start
      && edited.end === original("B1").end && edited.severity === original("B1").severity
      && untouched.draft === original("H1").draft && untouched.edited === false
      && written.length === 1 && mine.draft === "Could we reuse one key per order?" && mine.edited === true
      && other.edited === false && original("B1").draft !== "Could we reuse one key per order?"
      && original("B1").edited === false);
  }, () => say(0));
}
// The text of an editor outlives the dialog: closing and reopening the finding moves the same section back, the editor
// still holds what was written, and a text put back as the report wrote it stops counting as edited.
if (kind === "editor-reopen") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const dialog = dialogOf();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const rowById = (id) => document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id) || null;
  const openOn = (id) => {
    const row = rowById(id);
    if (row) fire(row.cells[1], "click");
  };
  const original = (id) => real.comments.find((comment) => comment.id === id);
  const area = areaOf("L2");
  if (area) {
    area.value = "Maybe pass the flag instead?";
    fire(area, "input");
  }
  openOn("L2");
  fire(dialog.children[0], "click");
  const closed = dialog.open === false;
  openOn("L2");
  const again = areaOf("L2");
  const row = rowById("L2");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  const picked = postitSelection().comments[0] || {};
  const keptAfterReopen = again === area && again.value === "Maybe pass the flag instead?";
  const editedAfterReopen = picked.id === "L2" && picked.draft === "Maybe pass the flag instead?" && picked.edited === true;
  if (area) {
    area.value = original("L2").draft;
    fire(area, "input");
  }
  const back = postitSelection().comments[0] || {};
  say(closed && Boolean(area) && keptAfterReopen && editedAfterReopen
    && back.draft === original("L2").draft && back.edited === false);
}
// A mixed selection comes out in the order of the payload, not the order of the clicks, each comment with the text its
// editor holds and the edited mark only on the one a reader rewrote. One id is marked in the table and the other in its
// finding, and the two boxes of an id stay in step, so no id reaches the selection twice.
if (kind === "editor-mixed") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const mark = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row ? row.cells[0].children[0] : null;
    if (box) {
      box.checked = true;
      box.change();
    }
  };
  const area = areaOf("L2");
  if (area) {
    area.value = "Maybe this branch can become a table of its own?";
    fire(area, "input");
  }
  mark("L2");
  openRow("B1");
  const modalButton = reviewOf("B1");
  modalButton.click();
  const picked = postitSelection().comments.map((comment) => comment.id + ":" + comment.edited);
  const drafts = postitSelection().comments.map((comment) => comment.draft);
  const original = (id) => real.comments.find((comment) => comment.id === id).draft;
  const tapped = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "B1").cells[0].children[0];
  say(picked.join(",") === "B1:false,L2:true" && drafts[0] === original("B1")
    && drafts[1] === "Maybe this branch can become a table of its own?"
    && tapped.checked === true && modalButton.textContent === "Remove from review");
}
// The body of the fetch is the document of the selection, the edited draft included, and a refusal of the server leaves the
// button enabled for another press.
if (kind === "editor-post") {
  locate("http:", "?token=t");
  fakeFetch(answering(422, { status: "rejected", problems: ["comments[0].draft: H1 has no draft: the body must be a non-empty string"] }));
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const area = areaOf("H1");
  if (area) {
    area.value = "Could we assert that 25.005 rounds up?";
    fire(area, "input");
  }
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "H1");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  const wanted = JSON.stringify(postitSelection());
  postitPanel();
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  postFromBar().then((written) => {
    const comment = JSON.parse(written[0] || "{}").comments[0] || {};
    say(written.length === 1 && written[0] === wanted && comment.draft === "Could we assert that 25.005 rounds up?"
      && comment.edited === true && bar.children[0].disabled === false);
  }, () => say(0));
}
// A round that admits no posting opens no editor, enables no box and shows no bar, and each of its boxes says it is a range
// target.
if (kind === "editor-unpostable") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  if (typeof postitEditors === "function") postitEditors();
  if (typeof postitPanel === "function") postitPanel();
  const rangeEditors = document.querySelectorAll("label").length;
  const rangeBoxes = document.querySelectorAll("button").filter((node) => hasClass(node, "finding-review"));
  const rangeBars = document.body.children.filter((child) => hasClass(child, "postit-bar")).length;
  const rangeOk = rangeEditors === 0 && rangeBoxes.length > 0 && rangeBoxes.every((node) => node.disabled === true) && rangeBars === 0;
  const modalBoxes = document.querySelectorAll("input").filter((node) => hasClass(node, "postit-box")).length;
  const labelled = rangeBoxes.every((node) => node.textContent === "Add to review (range target)" && (node.handlers.click || []).length === 0);
  say(rangeOk && labelled && modalBoxes === 0);
}
// An item with no draft has no blockquote in its explanation: its editor goes at the end of the section, empty, labelled,
// and the selection of a ticked item nobody typed in carries a null draft and edited false, a typed one the text.
function emptyDraftPage() {
  const none = { ...real, comments: real.comments.map((comment) => (comment.id === "L1" ? { ...comment, draft: null } : comment)) };
  payloadPage(none);
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  const found = sectionOf("L1");
  for (const node of found.children.filter((kid) => kid.tagName === "BLOCKQUOTE" && kid.textContent.startsWith("Draft comment:"))) node.remove();
  postitEditors();
  const label = found.children[found.children.length - 1];
  const area = label && label.children ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  const tick = () => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "L1");
    const box = row.cells[0].children[0];
    box.checked = true;
    box.change();
  };
  return { found, label, area, tick, selection: postitSelection };
}
if (kind === "editor-empty") {
  const { label, area, tick, selection } = emptyDraftPage();
  const shaped = Boolean(label) && hasClass(label, "postit-editor") && Boolean(area) && area.value === ""
    && area.id === "draft-L1" && label.htmlFor === area.id && area["aria-labelledby"] === "draft-label-L1"
    && label.children.some((node) => node.textContent === "Draft comment");
  tick();
  area.value = "Bound it?";
  fire(area, "input");
  const picked = selection().comments.find((comment) => comment.id === "L1") || {};
  say(shaped && picked.draft === "Bound it?" && picked.edited === true);
}
if (kind === "editor-empty-untouched") {
  const { area, tick, selection } = emptyDraftPage();
  tick();
  const picked = selection().comments.find((comment) => comment.id === "L1") || {};
  say(Boolean(area) && picked.draft === null && picked.edited === false);
}
// The suggestion control of a finding: the page with its editors, the control of one section, its box and its note, and
// the editor area it writes to. The fixture's real code for B1 and L1, written out here so no expected value is read back
// from the page.
const B1_CODE = "const requestId = idempotencyKey(order.id);\nfor (let attempt = 0; attempt < retries; attempt++) {\n  const receipt = await gateway.charge(order.total, requestId);\n  if (receipt.ok) return receipt;\n}";
const L1_CODE = "const rate = rates[kind] ?? 0;";
function suggestionPage(doc) {
  payloadPage(doc);
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  const found = doc ? sectionOf("L1") : null;
  if (found) for (const node of found.children.filter((kid) => kid.tagName === "BLOCKQUOTE" && kid.textContent.startsWith("Draft comment:"))) node.remove();
  postitEditors();
  const of = (id) => {
    const section = sectionOf(id);
    const control = section.children.find((node) => hasClass(node, "postit-suggestion")) || null;
    const editor = section.children.find((node) => hasClass(node, "postit-editor")) || null;
    const all = control ? descendants(control) : [];
    return {
      section, control, editor,
      box: all.find((node) => node.tagName === "INPUT") || { type: "missing", checked: false, disabled: false },
      label: all.find((node) => hasClass(node, "postit-suggest-label")) || null,
      note: all.find((node) => hasClass(node, "postit-suggest-note")) || null,
      text: all.filter((node) => node.tagName === "SPAN").map((node) => node.textContent).join(""),
      area: editor ? descendants(editor).find((node) => node.tagName === "TEXTAREA") : null,
    };
  };
  const tick = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row.cells[0].children[0];
    box.checked = true;
    box.change();
  };
  const pick = (id) => postitSelection().comments.find((comment) => comment.id === id) || {};
  return { of, tick, pick, ids: () => checkedIds(), panel: () => postitPanel() };
}
const withBlock = (text, code) => (text === "" ? "" : text + "\n\n") + "```suggestion\n" + code + "\n```";
// T5: the helpers that put the block in a text and take it out, over the constants of the script.
if (kind === "sugg-text") {
  try {
    eval(["SUGGESTION_BLOCK"].map((name) => constant(js, name)).join("\n") + "\n" + ["suggestionBlock", "withSuggestion", "withoutSuggestion"].map((name) => block(js, name)).join("\n"));
    const roundTrip = ["Why?", "", "One.\n```ts\nx\n```"].every((text) => withoutSuggestion(withSuggestion(text, "a")) === text);
    const once = withSuggestion("Why?", "a\nb");
    say(once === "Why?\n\n```suggestion\na\nb\n```" && withSuggestion("", "a") === "```suggestion\na\n```"
      && withSuggestion(once, "a\nb") === once && withSuggestion(once, "other") === once
      && roundTrip && withoutSuggestion("Why?") === "Why?" && withoutSuggestion(once) === "Why?");
  } catch (error) {
    console.error("sugg-text: " + error.message);
    say(false);
  }
}
// T6: the box is enabled only for an item with a fix and a line, and says why when it is not.
if (kind === "sugg-box") {
  const { of } = suggestionPage();
  const b1 = of("B1");
  const present = ["G2", "Q4", "N1"].every((id) => of(id).box.type === "checkbox");
  const reasonGeneral = "Include suggestion (unavailable: a general comment has no line to change)";
  const reasonNoFix = "Include suggestion (unavailable: this finding has no suggested fix)";
  const enabled = present && b1.box.type === "checkbox" && b1.box.checked === false && b1.box.disabled !== true
    && b1.text === "Include suggestion" && Boolean(b1.note)
    && b1.note.textContent === "The fix is illustrative: committing this suggestion replaces src/pay.ts:30-32 with the code in the block. Check it before you post.";
  const off = (id, reason) => {
    const one = of(id);
    return one.box.disabled === true && one.box.checked === false && one.text === reason
      && one.box["aria-label"] === reason && one.note === null;
  };
  say(enabled && off("G2", reasonGeneral) && off("Q4", reasonGeneral) && off("N1", reasonNoFix)
    && realSuggestions.B1 === B1_CODE);
}
// T7: ticking appends the block to the draft and the selection carries it as an edit, unticking restores the draft.
if (kind === "sugg-toggle") {
  const { of, tick, pick } = suggestionPage();
  tick("B1");
  const b1 = of("B1");
  const draft = real.comments.find((comment) => comment.id === "B1").draft;
  b1.box.checked = true;
  fire(b1.box, "change");
  const on = b1.area.value === draft + "\n\n```suggestion\n" + B1_CODE + "\n```";
  const sent = pick("B1");
  const onSent = sent.edited === true && sent.draft === b1.area.value;
  b1.box.checked = false;
  fire(b1.box, "change");
  const back = pick("B1");
  say(on && onSent && b1.area.value === draft && back.edited === false && back.draft === draft && b1.box.checked === false);
}
// T8: a text typed before the tick keeps what was typed, and the untick leaves it, still an edit.
if (kind === "sugg-typed") {
  const { of, tick, pick } = suggestionPage();
  tick("B1");
  const b1 = of("B1");
  b1.area.value = "Shorter?";
  fire(b1.area, "input");
  b1.box.checked = true;
  fire(b1.box, "change");
  const on = b1.area.value === "Shorter?\n\n```suggestion\n" + B1_CODE + "\n```";
  b1.box.checked = false;
  fire(b1.box, "change");
  const after = pick("B1");
  say(on && b1.area.value === "Shorter?" && after.edited === true && after.draft === "Shorter?");
}
// T9: the box follows the text: editing inside the block keeps it ticked, putting the draft back unticks it, a typed block
// ticks it, and ticking again leaves one block.
if (kind === "sugg-follow") {
  const { of } = suggestionPage();
  const b1 = of("B1");
  const draft = real.comments.find((comment) => comment.id === "B1").draft;
  b1.box.checked = true;
  fire(b1.box, "change");
  b1.area.value = b1.area.value.replace("retries", "limit");
  fire(b1.area, "input");
  const kept = b1.box.checked === true;
  b1.area.value = draft;
  fire(b1.area, "input");
  const cleared = b1.box.checked === false;
  b1.area.value = draft + "\n\n```suggestion\nx\n```";
  fire(b1.area, "input");
  const typed = b1.box.checked === true;
  b1.box.checked = true;
  fire(b1.box, "change");
  say(kept && cleared && typed && b1.area.value === draft + "\n\n```suggestion\nx\n```" && b1.box.checked === true);
}
// T10: an item with no draft gets the block alone, and the control stands right before the editor, which stays last.
if (kind === "sugg-empty") {
  const none = { ...real, comments: real.comments.map((comment) => (comment.id === "L1" ? { ...comment, draft: null } : comment)) };
  const { of, tick, pick } = suggestionPage(none);
  tick("L1");
  const l1 = of("L1");
  l1.box.checked = true;
  fire(l1.box, "change");
  const kids = l1.section.children;
  const picked = pick("L1");
  say(l1.area.value === "```suggestion\n" + L1_CODE + "\n```" && picked.edited === true && picked.draft === l1.area.value
    && kids[kids.length - 1] === l1.editor && kids[kids.length - 2] === l1.control && hasClass(l1.editor, "postit-editor"));
}
// The review button of the finding modal: it replaces the box of the modal, reads Add to review or Remove from review, toggles
// the same state as the box of the table and closes the modal.
if (kind === "review-dom") {
  suggestionPage();
  const sections = document.querySelectorAll("section.finding");
  const oneEach = sections.length > 0 && sections.every((box) => {
    const found = box.children.filter((node) => hasClass(node, "finding-review"));
    return found.length === 1 && found[0].tagName === "BUTTON" && found[0].type === "button"
      && box.children[0].tagName === "H3" && box.children[1] === found[0];
  });
  const noBox = sections.every((box) => !descendants(box).some((node) => node.tagName === "INPUT" && hasClass(node, "postit-box")));
  const tableBoxes = document.querySelectorAll("tbody input").filter((node) => hasClass(node, "postit-box"));
  const b1 = reviewOf("B1");
  say(oneEach && noBox && tableBoxes.length > 0 && b1.textContent === "Add to review" && b1.disabled !== true
    && b1["aria-pressed"] === undefined && (b1.handlers.click || []).length === 1);
}
if (kind === "sync") {
  const { tick, ids } = suggestionPage();
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "B1");
  const box = row.cells[0].children[0];
  const button = reviewOf("B1");
  const modalBoxes = document.querySelectorAll("section.finding").flatMap((node) => descendants(node)).filter((node) => node.tagName === "INPUT" && hasClass(node, "postit-box"));
  tick("B1");
  fire(row.cells[2], "click");
  const seen = button.textContent === "Remove from review";
  button.click();
  const back = box.checked === false && ids().length === 0;
  say(modalBoxes.length === 0 && seen && back);
}
if (kind === "review-suggest") {
  locate("http:", "?token=t");
  const { of, pick, ids, panel } = suggestionPage();
  panel();
  const b1 = of("B1");
  const button = reviewOf("B1");
  const before = ids().length === 0 && button.textContent === "Add to review" && tableBox("B1").checked === false;
  b1.box.checked = true;
  fire(b1.box, "change");
  const marked = ids().join(",") === "B1" && tableBox("B1").checked === true && button.textContent === "Remove from review"
    && pick("B1").id === "B1" && pick("B1").edited === true;
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  bar.children[0].click();
  const dialog = document.querySelectorAll("dialog").find((node) => hasClass(node, "postit-confirm"));
  const heads = dialog.querySelectorAll(".postit-confirm-head").map((node) => node.textContent);
  const listed = heads.length === 1 && heads[0].startsWith("B1 \u00b7 ");
  dialog.close();
  b1.box.checked = false;
  fire(b1.box, "change");
  const kept = ids().join(",") === "B1" && tableBox("B1").checked === true && button.textContent === "Remove from review";
  say(before && marked && listed && kept);
}
if (kind === "review-toggle") {
  const { pick, ids } = suggestionPage();
  const dialog = dialogOf();
  openRow("B1");
  const button = reviewOf("B1");
  const opened = dialog.open === true && button.textContent === "Add to review";
  button.click();
  const done = dialog.open === false && ids().join(",") === "B1" && tableBox("B1").checked === true && pick("B1").id === "B1";
  openRow("B1");
  const again = dialog.open === true && dialog.showModalCalls === 2 && button.textContent === "Remove from review";
  button.click();
  const undone = dialog.open === false && ids().length === 0 && tableBox("B1").checked === false;
  tableBox("H1").checked = true;
  tableBox("H1").change();
  openRow("H1");
  const preset = reviewOf("H1").textContent === "Remove from review";
  say(opened && done && again && undone && preset);
}
if (kind === "review-raised") {
  const { ids } = suggestionPage();
  const raised = Object.prototype.hasOwnProperty.call(realRaised, "H2");
  const button = reviewOf("H2");
  const dialog = dialogOf();
  openRow("H2");
  button.click();
  say(raised && button.disabled !== true && button.textContent === "Remove from review" && ids().join(",") === "H2" && dialog.open === false);
}
if (kind === "review-off") {
  payloadPage({ ...real, comments: real.comments.filter((comment) => comment.id !== "Q2") }, ["Q2"]);
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const q2 = reviewOf("Q2");
  const holder = sectionOf("Q2");
  const off = q2.disabled === true && q2.textContent === "Add to review (not on a changed line)" && (q2.handlers.click || []).length === 0
    && !holder.children.some((node) => hasClass(node, "postit-suggestion"));
  const cell = rowFor("Q2").cells[0];
  const dialog = dialogOf();
  fire(cell, "click");
  const inert = tableBox("Q2").checked === false && checkedIds().length === 0 && dialog.open === false;
  const small = [reviewOf("B1"), reviewOf("G2")].every((node) => node.disabled !== true);
  say(off && inert && small);
}
if (kind === "review-nosuggest") {
  const { of, ids } = suggestionPage();
  for (const id of ["N1", "G2"]) {
    const box = of(id).box;
    box.checked = true;
    fire(box, "change");
  }
  const none = ids().length === 0 && reviewOf("N1").textContent === "Add to review" && of("N1").box.disabled === true && of("G2").box.disabled === true;
  say(none);
}
if (kind === "cell-hit") {
  const { ids } = suggestionPage();
  const cell = rowFor("B1").cells[0];
  const dialog = dialogOf();
  fire(cell, "click");
  const on = tableBox("B1").checked === true && ids().join(",") === "B1" && dialog.open === false;
  fire(cell, "click");
  const off = tableBox("B1").checked === false && ids().length === 0;
  fire(tableBox("B1"), "click");
  const skipped = dialog.open === false;
  openRow("B1");
  say(on && off && skipped && dialog.open === true);
}
// The row of an item already raised carries a tag in its Title cell, drawn as text: the login when the comment has one,
// the bare words when it has none, and no markup of a login becomes a node.
if (kind === "raised-tags") {
  const head = JSON.parse(js.match(/const POSTIT_HEAD = (\[[^\]]*\]);/)[1]);
  eval(constant(js, "POSTIT_HEAD") + "\n" + ["isFindingsTable", "span", "raisedTags"].map((name) => block(js, name)).join("\n"));
  const draw = () => {
    const table = document.createElement("table");
    const thead = document.createElement("thead");
    const header = document.createElement("tr");
    for (const name of head) { const cell = document.createElement("th"); cell.textContent = name; header.append(cell); }
    thead.append(header);
    const body = document.createElement("tbody");
    const rows = ["B1", "H2"].map((id) => {
      const row = document.createElement("tr");
      const cells = head.map(() => document.createElement("td"));
      cells[0].textContent = id;
      cells[4].className = "title-cell";
      row.append(...cells);
      body.append(row);
      return row;
    });
    table.append(thead, body);
    globalThis.out = { querySelectorAll: () => [table] };
    return rows.map((row) => row.querySelector(".title-cell"));
  };
  const tagsOf = (raised) => {
    setup(real, raised);
    const [first, second] = draw();
    raisedTags();
    return [first.children.length, second.children.map((node) => node.className + ":" + node.textContent), descendants(second).some((node) => node.tagName === "B")];
  };
  const named = tagsOf({ H2: "jdoe" });
  const bare = tagsOf({ H2: null });
  const hostile = tagsOf({ H2: "<b>x</b>" });
  say(named[0] === 0 && named[1].join() === "raised-tag:already raised by jdoe" && !named[2]
    && bare[0] === 0 && bare[1].join() === "raised-tag:already raised"
    && hostile[0] === 0 && hostile[1].join() === "raised-tag:already raised by <b>x</b>" && !hostile[2]);
}
// The chip of a severity carries the severity word as its text, whatever the case of the cell, in its own class.
if (kind === "sev-text") {
  eval(["span", "severityChip"].map((name) => block(js, name)).join("\n"));
  const words = ["BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "GAP", "QUESTION", "FYI"];
  const chips = words.map((word) => {
    const cell = document.createElement("td");
    cell.textContent = " " + word + " ";
    severityChip(cell);
    return cell.children.length === 1 ? [cell.children[0].className, cell.children[0].textContent] : [];
  });
  say(chips.every((chip, at) => chip[0] === "sev sev-" + words[at].toLowerCase() && chip[1] === words[at]));
}
// A draft carrying markup closes no element and builds none: what the editor writes goes out as the text of a JSON
// string, and the page it lives in gains no node from it.
if (kind === "editor-hostile") {
  locate("http:", "?token=t");
  fakeFetch(posted());
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const hostile = '</script><img src=x onerror="alert(1)"> <b>bold</b> & "quote"';
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const area = areaOf("N1");
  if (area) {
    area.value = hostile;
    fire(area, "input");
  }
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "N1");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  postitPanel();
  const before = document.querySelectorAll("*").length;
  postFromBar().then((written) => {
    const after = document.querySelectorAll("*").length;
    const sent = JSON.parse(written[0] || "{}").comments || [];
    const mine = sent.find((comment) => comment.id === "N1") || {};
    say(mine.draft === hostile && mine.edited === true && after === before
      && document.querySelectorAll("img").length === 0 && document.querySelectorAll("b").length === 0
      && area.value === hostile);
  }, () => say(0));
}
// A draft of white space only is posted as it was typed: the page trims nothing, and the command rejects the body the
// selection then carries, as the contract of the edited draft already holds.
if (kind === "editor-blank") {
  locate("http:", "?token=t");
  fakeFetch(posted());
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const area = areaOf("G1");
  if (area) {
    area.value = "   \n\t";
    fire(area, "input");
  }
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "G1");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  postitPanel();
  postFromBar().then((written) => {
    const sent = JSON.parse(written[0] || "{}").comments || [];
    const mine = sent.find((comment) => comment.id === "G1") || {};
    say(mine.draft === "   \n\t" && mine.edited === true && area.value === "   \n\t");
  }, () => say(0));
}
// The zoom of the diagram: the page over a tree whose flow block holds a rendered svg (or none), the script evaluated, and
// mermaidZoom run the way main runs it once mermaid has drawn. The pure functions come back for the cases that read them.
function zoomPage(rendered) {
  buildPage();
  const pre = document.querySelectorAll("pre").find((node) => hasClass(node, "mermaid"));
  const svg = rendered ? el("svg") : null;
  if (svg) {
    svg.style.maxWidth = "400px";
    svg.append(el("g"));
    pre.append(svg);
  }
  eval(pageSource(js));
  if (typeof mermaidZoom === "function") mermaidZoom();
  const dialog = document.querySelectorAll("dialog").find((node) => hasClass(node, "zoom-dialog")) || null;
  const inside = (selector) => (dialog ? dialog.querySelector(selector) : null);
  const fn = (name) => { try { return eval("typeof " + name + ' === "function" ? ' + name + " : null"); } catch (error) { return null; } };
  return {
    pre, svg, dialog, button: pre.querySelector("button"), view: inside(".zoom-view"), stage: inside(".zoom-stage"),
    plus: inside(".zoom-in"), minus: inside(".zoom-out"), reset: inside(".zoom-reset"), close: inside(".zoom-close"),
    zoomAt: fn("zoomAt"), panBy: fn("panBy"), zoomTransform: fn("zoomTransform"),
  };
}
const FULL = "Open the diagram full screen";
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// A page with no dialog fails the case on that fact, instead of failing it on a null the script then trips over.
function needDialog(zoom) {
  if (zoom.dialog && zoom.button && zoom.view && zoom.stage) return zoom;
  say(0);
  process.exit(0);
}
const shows = (zoom, text) => Boolean(zoom.stage) && zoom.stage.style.transform === text;
if (kind === "zoom-button") {
  const zoom = needDialog(zoomPage(true));
  const buttons = zoom.pre.querySelectorAll("button");
  const bare = zoom.pre.querySelectorAll("button").length === 1 ? buttons[0] : null;
  const tools = zoom.dialog ? zoom.dialog.querySelectorAll("button").map((node) => node.textContent) : [];
  say(hasClass(zoom.pre, "mermaid") && hasClass(zoom.pre, "mermaid-zoomable") && zoom.pre.title === FULL
    && Boolean(bare) && hasClass(bare, "mermaid-zoom") && bare.type === "button" && bare["aria-haspopup"] === "dialog"
    && bare["aria-label"] === FULL && bare.textContent === "Zoom"
    && document.querySelectorAll("dialog").filter((node) => hasClass(node, "zoom-dialog")).length === 1
    && zoom.dialog.open === false && zoom.dialog["aria-label"] === "Diagram" && zoom.dialog.parentNode === document.body
    && same(tools, ["+", "-", "reset", "Close"]) && zoom.plus["aria-label"] === "Zoom in" && zoom.minus["aria-label"] === "Zoom out"
    && zoom.plus.type === "button" && zoom.view.tabindex === "-1" && zoom.stage.parentNode === zoom.view
    && zoom.stage.children.length === 0 && Boolean(zoom.dialog.querySelector(".zoom-tools")));
}
if (kind === "zoom-plain") {
  const zoom = zoomPage(false);
  say(zoom.pre.className === "mermaid" && !zoom.pre.title && !zoom.button && !zoom.dialog
    && document.querySelectorAll("button").length === 0 && document.querySelectorAll("dialog").length === 0);
}
if (kind === "zoom-open") {
  const zoom = needDialog(zoomPage(true));
  focusedNode = null;
  fire(zoom.pre, "click");
  const clone = zoom.stage.children[0];
  say(zoom.dialog.open === true && zoom.dialog.showModalCalls === 1 && zoom.stage.children.length === 1
    && Boolean(clone) && clone !== zoom.svg && clone.tagName === "SVG" && clone.children.length === 1
    && zoom.svg.parentNode === zoom.pre && zoom.svg.style.maxWidth === "400px"
    && Object.keys(clone.style).length === 0 && focusedNode === zoom.view);
}
if (kind === "zoom-button-open") {
  const zoom = needDialog(zoomPage(true));
  focusedNode = null;
  fire(zoom.button, "click");
  const opened = zoom.dialog.open === true && zoom.dialog.showModalCalls === 1 && focusedNode === zoom.view;
  zoom.dialog.close();
  say(opened && zoom.dialog.open === false && focusedNode === zoom.button);
}
if (kind === "zoom-math") {
  const zoom = zoomPage(true);
  const start = { scale: 1, x: 0, y: 0 };
  say(Boolean(zoom.zoomAt) && Boolean(zoom.panBy) && Boolean(zoom.zoomTransform)
    && same(zoom.zoomAt(start, 2, 100, 50), { scale: 2, x: -100, y: -50 })
    && zoom.zoomAt({ scale: 8, x: 0, y: 0 }, 1.25, 0, 0).scale === 8
    && zoom.zoomAt({ scale: 0.25, x: 0, y: 0 }, 0.8, 0, 0).scale === 0.25
    && same(zoom.panBy(start, 40, -40), { scale: 1, x: 40, y: -40 })
    && zoom.zoomTransform({ scale: 2, x: -100, y: -50 }) === "translate(-100px, -50px) scale(2)");
}
if (kind === "zoom-controls") {
  const zoom = needDialog(zoomPage(true));
  fire(zoom.pre, "click");
  const first = [];
  fire(zoom.plus, "click");
  first.push(shows(zoom, "translate(-100px, -75px) scale(1.25)"));
  fire(zoom.minus, "click");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  const wheel = fire(zoom.view, "wheel", { deltaY: -100, clientX: 0, clientY: 0 });
  first.push(shows(zoom, "translate(0px, 0px) scale(1.25)") && wheel.defaultPrevented === true);
  const key = (name) => fire(zoom.view, "keydown", { key: name });
  key("0");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  key("ArrowRight");
  first.push(shows(zoom, "translate(40px, 0px) scale(1)"));
  key("ArrowUp");
  first.push(shows(zoom, "translate(40px, -40px) scale(1)"));
  key("0");
  key("=");
  first.push(shows(zoom, "translate(-100px, -75px) scale(1.25)"));
  key("_");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  fire(zoom.plus, "click");
  fire(zoom.reset, "click");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  say(first.length === 9 && first.every(Boolean));
}
if (kind === "zoom-drag") {
  const zoom = needDialog(zoomPage(true));
  fire(zoom.pre, "click");
  const steps = [];
  fire(zoom.view, "pointerdown", { clientX: 10, clientY: 10, pointerId: 7, button: 0 });
  steps.push(hasClass(zoom.view, "dragging") && zoom.view.captured === 7);
  fire(zoom.view, "pointermove", { clientX: 40, clientY: 30, pointerId: 7 });
  steps.push(shows(zoom, "translate(30px, 20px) scale(1)"));
  fire(zoom.view, "pointerup", { clientX: 40, clientY: 30, pointerId: 7 });
  steps.push(!hasClass(zoom.view, "dragging"));
  fire(zoom.view, "pointermove", { clientX: 90, clientY: 90, pointerId: 7 });
  steps.push(shows(zoom, "translate(30px, 20px) scale(1)"));
  say(steps.length === 4 && steps.every(Boolean));
}
if (kind === "zoom-close") {
  const ways = [
    (zoom) => fire(zoom.close, "click"),
    (zoom) => zoom.dialog.close(),
    (zoom) => fire(zoom.dialog, "click"),
  ];
  const results = ways.map((way) => {
    const zoom = needDialog(zoomPage(true));
    fire(zoom.button, "click");
    fire(zoom.plus, "click");
    fire(zoom.stage, "click");
    const stayed = zoom.dialog.open === true;
    focusedNode = null;
    way(zoom);
    const closed = zoom.dialog.open === false && zoom.stage.children.length === 0 && focusedNode === zoom.button && shows(zoom, "translate(0px, 0px) scale(1)");
    fire(zoom.pre, "click");
    return stayed && closed && zoom.dialog.open === true && shows(zoom, "translate(0px, 0px) scale(1)") && zoom.stage.children.length === 1;
  });
  say(results.length === 3 && results.every(Boolean));
}
if (kind === "zoom-wired") {
  const run = js.indexOf("await mermaid.run(");
  const wire = js.indexOf("mermaidZoom();");
  say(run > 0 && wire > run && js.indexOf("mermaidZoom();", wire + 1) < 0 && js.indexOf("structure();") < wire);
}
JS
# pr_node <script> <page> <case>: the node check prints 1 or 0; a machine without node reports the case as passing.
pr_node() {
  command -v node > /dev/null 2>&1 || { printf '1\n'; return 0; }
  node "$1" "$2" "$3" 2> "${PR_NODE_STDERR:-/dev/null}" | tail -n 1
}

# The tables: the column of boxes belongs to the findings tables, the ones whose head is the five names of a section.
pr_variant prior-page 'manifest["prior"] = [{"id": "r1:H1", "title": "Earlier title", "severity": "HIGH", "location": "src/a.ts:1"}]
doc["prior"] = [{"id": "r1:H1", "status": "open", "reason": None, "current_id": "B1"}]'
pr_postit_prior_html="${pr_vrep%.md}.html"
pr_report "pablo-code-review render: the boxes column goes to the four findings tables, never to the FYI table or the prior rounds table" \
  "$([ "$status" -eq 0 ] && [ "$(pr_node "$pr_postit_page_js" "$pr_postit_prior_html" columns)" = 1 ] && grep -q 'Post it' "$pr_html" && echo 1 || echo 0)" \
  "exit $status, mode $([ -s "$pr_postit_prior_html" ] && echo page || echo 'no page'): the head of a findings table is not the one the column reads"

# The same fact over a DOM of every table of a round: the four findings tables, the FYI one, the prior rounds one, and a
# findings head that lost a column. Each findings table gains the head and one cell per row, the posteable row with a box
# of its own and the one the payload left out with a disabled one, and no other table gains anything.
pr_report "pablo-code-review render: the head and the cells of the column go to the four findings tables alone, every row with its box and the item the payload left out disabled, and a findings head missing a column gets neither" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" columns-dom)" = 1 ] && echo 1 || echo 0)" \
  "a findings table of the page goes without its head or its boxes, a row without a box, an item of the payload left out without a disabled box, or the FYI, prior rounds or short head table gains one"

# A row: every id carries a box of its own, enabled when the payload holds it whatever its locations, its draft or a comment
# already raised on it.
pr_report "pablo-code-review render: every row carries an unchecked box, enabled for the item the payload holds whatever its locations, its draft and a comment already raised" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" cells)" = 1 ] && grep -qF 'box.disabled = !postable;' "$pr_html" && grep -qF 'const box = postitBox(id);' "$pr_html" && grep -qF 'cell.append(box);' "$pr_html" && echo 1 || echo 0)" \
  "the cell of a row is not the box of its id, an item the payload holds carries no box or a disabled one, an item it left out carries an operable box, or the label of a disabled box names no reason"

# The postable boxes, the one of an item with no draft and the raised one included, are enabled and labelled with the id; the
# box of a page whose payload is empty is disabled and says it is a range target.
pr_report "pablo-code-review render: the box of an item the payload left out for a line outside the diff is disabled and labelled not on a changed line, and a range target keeps its own label" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" offdiff-box)" = 1 ] && grep -qF 'not on a changed line' "$pr_html" && echo 1 || echo 0)" \
  "the box of an off-diff item is enabled or mislabelled, or the range target label changed"
pr_report "pablo-code-review render: the page of a round with an off-diff item reads the postit-offdiff element, the item has no postable box and the review dialog never lists it" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-offdiff)" = 1 ] && grep -qF 'postit-offdiff' "$pr_html" && echo 1 || echo 0)" \
  "the off-diff item is postable, listed in the dialog, or the page ignores the postit-offdiff element"
pr_report "pablo-code-review render: the boxes of an item with no draft and of a raised one are enabled, and a box of a page with no payload is disabled and labelled as a range target" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" labels)" = 1 ] && echo 1 || echo 0)" \
  "a postable box came out disabled or mislabelled, or the box of a round that admits no posting is not labelled a range target"

pr_report "pablo-code-review render: the Title cell of a raised row carries the tag already raised by the login, or already raised without one, as text and in no other row" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" raised-tags)" = 1 ] && echo 1 || echo 0)" \
  "the tag of a raised row is missing, names another text, lands in a row that was not raised, or a login became markup"
pr_report "pablo-code-review render: each severity chip reads its severity word as text, in its own class" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" sev-text)" = 1 ] && echo 1 || echo 0)" "a severity chip text differs from its severity word"

# An item the payload holds is postable whatever it cites: several locations send the comment to the first, and no location
# at all sends it as a general comment on the pull request.
pr_report "pablo-code-review render: the box of an item the payload holds is enabled though the item cites two locations, or none" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" payload-locations)" = 1 ] && echo 1 || echo 0)" \
  "a box of an item the payload holds came out disabled, or its label named a reason"

# The boxes the payload left out take no click, never hold the checked state and never reach the button.
pr_report "pablo-code-review render: the box of an item the payload left out stays out of the sync and never counts as ticked, while the button no longer depends on ticks" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" off-boxes)" = 1 ] && echo 1 || echo 0)" \
  "a box the payload left out follows the checked state of its id, counts as ticked, or the button follows the ticks"

pr_report "pablo-code-review render: the finding modal carries no checkbox: one Add to review button after each heading, the table box staying in step with it" \
  "$(! grep -qF 'heading.prepend(postitBox(found[1]));' "$pr_html" && ! grep -qF 'if (POSTIT_IDS.has(found[1]))' "$pr_html" && [ "$(pr_node "$pr_postit_page_js" "$pr_html" review-dom)" = 1 ] && [ "$(pr_node "$pr_postit_page_js" "$pr_html" sync)" = 1 ] && echo 1 || echo 0)" \
  "the heading still prepends a box, a section lacks its one button right after the heading, a box remains in the modal, or the button and the table box do not follow each other"

pr_report "pablo-code-review render: ticking Include suggestion on a postable finding marks it for posting, the button flips to Remove from review, the Review dialog lists it, and unticking leaves it marked" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" review-suggest)" = 1 ] && echo 1 || echo 0)" \
  "the suggestion tick did not set the post state, the button label, the table box or the Review dialog, or the untick cleared the post state"

pr_report "pablo-code-review render: Include suggestion on a finding with no suggestion control marks nothing" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" review-nosuggest)" = 1 ] && echo 1 || echo 0)" \
  "a disabled suggestion box marked a finding for posting"

pr_report "pablo-code-review render: the review button toggles the post state of the table box, closes the modal and reads Add to review or Remove from review each time the modal opens" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" review-toggle)" = 1 ] && echo 1 || echo 0)" \
  "the button left the modal open, did not toggle the table box and the selection, or its label did not follow the state"

pr_report "pablo-code-review render: the button of a finding already raised by someone stays enabled and toggles it" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" review-raised)" = 1 ] && echo 1 || echo 0)" \
  "the button of an already raised finding is disabled or does not mark it"

pr_report "pablo-code-review render: the button of a finding not on a changed line is disabled, carries the reason, has no handler and the finding has no suggestion control" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" review-off)" = 1 ] && echo 1 || echo 0)" \
  "the button of an off-diff finding is enabled, lacks the reason, is wired, or the finding offers a suggestion"

pr_report "pablo-code-review render: a click on the padding of the post cell toggles its box without opening the modal, a click on the row still opens it" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" cell-hit)" = 1 ] && echo 1 || echo 0)" \
  "the post cell did not toggle its box, opened the modal, or the row stopped opening it"

pr_report "pablo-code-review render: the floating button is absent when the payload holds no comment" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" panel-empty)" = 1 ] && echo 1 || echo 0)" \
  "the bar of the postit shows up on a round whose payload holds no comment"

pr_report "pablo-code-review render: the floating button reads Review..., is enabled on a served page with no tick and carries a status line" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" panel-ready)" = 1 ] && echo 1 || echo 0)" \
  "the bar of the postit is missing, its button is not Review..., is disabled on a served page, or it carries no status line"

pr_report "pablo-code-review render: on a page opened from a served address the Review... button is enabled with no tick, with no status, and sends nothing" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-served)" = 1 ] && echo 1 || echo 0)" \
  "the button of a served page is disabled before a box is ticked, is not Review..., carries a status of its own, opened a dialog or sent something on its own"

pr_report "pablo-code-review render: a page opened from disk keeps the button disabled with a status that says posting needs the page opened by serve" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-file)" = 1 ] && echo 1 || echo 0)" \
  "a page opened from disk enabled the button, left the status without the serve sentence, or sent something"

pr_report "pablo-code-review render: a page opened from a served address with no token in it keeps the button disabled with the serve sentence" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-notoken)" = 1 ] && echo 1 || echo 0)" \
  "a page with no token enabled the button, lost the serve sentence, or sent something"

pr_report "pablo-code-review render: a page opened from disk with a token in its query still keeps the button disabled with the serve sentence" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-filetoken)" = 1 ] && echo 1 || echo 0)" \
  "a file page with a token enabled the button, lost the serve sentence, or sent something"

pr_report "pablo-code-review render: the press opens a dialog naming the target and count, listing every ticked comment with its id, severity, location and body, offering the three actions with Comment selected, and Cancel sends nothing" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-dialog)" = 1 ] && echo 1 || echo 0)" \
  "the press sent a request, the dialog misses the title, a row, a body, the note, the actions, the review body field or a button, or Cancel sent a request or left the dialog open"

pr_report "pablo-code-review render: the bodies of the dialog are text, an edited body shows as typed and a blank one reads (empty)" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-bodies-text)" = 1 ] && echo 1 || echo 0)" \
  "a body became a node, an edited body is not shown as typed, or a blank body does not read (empty)"

pr_report "pablo-code-review render: the chosen action names the send button and shows its warning, and Comment clears the warning" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-action)" = 1 ] && echo 1 || echo 0)" \
  "the send button did not name the action, the warning of Approve or Request changes is missing or wrong, or Comment kept a warning"

pr_report "pablo-code-review render: with no ticked comment the dialog lists none, and the send button follows the rules of the server for each action, with a hint when it is disabled" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-zero)" = 1 ] && echo 1 || echo 0)" \
  "a zero-comment dialog lists comments, or Comment, Approve or Request changes enabled or disabled the send button against the rules, or the hint is missing or wrong"

pr_report "pablo-code-review render: Post review sends one request with the selection, the chosen action and the typed review body, and shows that it is posting" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-send)" = 1 ] && echo 1 || echo 0)" \
  "the send button sent no request or more than one, another url, method, header or body than the selection with the event and the review body, or left the status without Posting..."

pr_report "pablo-code-review render: a posted review shows its action and count, one link to the review, a row per comment, and disables the button for good" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-posted)" = 1 ] && echo 1 || echo 0)" \
  "the status misses the action or the count, the link is missing, doubled or lacks rel and target, a comment row is missing, or the button was enabled again"

pr_report "pablo-code-review render: a failed review shows The review was not posted with the error of gh as text and leaves posting open" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-failed)" = 1 ] && echo 1 || echo 0)" \
  "the status or the error row is missing, the error became a node, or the button stayed disabled and a new dialog could not open"

pr_report "pablo-code-review render: the typed review body survives a Cancel, and the action returns to Comment on every opening" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-persist)" = 1 ] && echo 1 || echo 0)" \
  "the review body was lost between two openings, or the action stayed on the previous choice"

pr_report "pablo-code-review render: a rejected selection shows Nothing was posted and each problem line, and leaves the button enabled" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-rejected)" = 1 ] && echo 1 || echo 0)" \
  "the status or the problem lines of a refusal are missing or changed, or the button stayed disabled"

pr_report "pablo-code-review render: one ticked box asks for a review with 1 comment, in the singular" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-single)" = 1 ] && echo 1 || echo 0)" \
  "the dialog of one comment does not read Post a review to <target> with 1 comment?"

pr_report "pablo-code-review render: a review url that is not http or https gets a link with no href, rel or target" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-links)" = 1 ] && echo 1 || echo 0)" \
  "a javascript: url became a link target, or the answer did not show one link"

pr_report "pablo-code-review render: a 403 answer says the server refused the request with its status and leaves the button enabled" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-403)" = 1 ] && echo 1 || echo 0)" \
  "a 403 left another status, listed rows, or kept the button disabled"

pr_report "pablo-code-review render: a server that cannot be reached says the session ended after posting or after its timeout" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" post-down)" = 1 ] && echo 1 || echo 0)" \
  "an unreachable server left another status, or the button disabled"

pr_report "pablo-code-review render: the page carries no clipboard call, no fallback field and no Copy checked comments text" \
  "$(! grep -qE 'navigator\.clipboard|postit-fallback|postitField|postitFallback|Copy checked comments' "$pr_html" && echo 1 || echo 0)" \
  "the page still carries the clipboard, the fallback field or the Copy checked comments button"

# A posteable finding carries an editor in place of its blockquote, its value the draft the payload holds rather than the
# text the page found in the markup; the raised item has no +1 blockquote left and its editor holds the +1 draft.
pr_report "pablo-code-review render: every posteable finding, the raised one included, carries a labelled editor holding its payload draft in place of the blockquote" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-only)" = 1 ] && echo 1 || echo 0)" \
  "a posteable finding carries no editor or one holding another text, its blockquote survived, the raised item kept its +1 blockquote or lost its editor, or two editors stand on one id"

# An item with no draft: an empty labelled editor at the end of its section, the typed text as the draft of an edited
# comment, and a ticked item nobody typed in as a null draft that is not edited.
pr_report "pablo-code-review render: an item with no draft gets an empty labelled editor at the end of its section, and what is typed in it reaches the selection as an edited draft" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-empty)" = 1 ] && echo 1 || echo 0)" \
  "the item with no draft has no editor at the end of its section, the editor is not empty or not labelled, or the typed text did not reach the selection"
pr_report "pablo-code-review render: a ticked item with no draft nobody typed in goes to the selection with a null draft and edited false" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-empty-untouched)" = 1 ] && echo 1 || echo 0)" \
  "the selection of an untouched empty field carries a draft or an edited mark"

# The suggestion control of a finding (F1): the helpers that add and remove the block, the box that is enabled only with a
# fix and a line, the toggle that writes the draft the way typing does, and its place before the editor.
pr_report "pablo-code-review render: the suggestion helpers add one block to a text, take the first one out with its blank line, and leave every other text as it was" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" sugg-text)" = 1 ] && echo 1 || echo 0)" \
  "withSuggestion added a second block or no blank line, or withoutSuggestion changed a text it should leave"
pr_report "pablo-code-review render: the suggestion box is unchecked and enabled only for an item with a fix and a line, and a disabled one says why in its label and its text" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" sugg-box)" = 1 ] && echo 1 || echo 0)" \
  "the box of B1 is not enabled and unchecked with its note, or a general item or one with no fix is enabled or gives no reason"
pr_report "pablo-code-review render: ticking the suggestion box appends the fix block to the draft as an edit, and unticking returns the draft unedited" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" sugg-toggle)" = 1 ] && echo 1 || echo 0)" \
  "the tick did not append the block, the selection did not carry it as edited, or the untick did not restore the draft and the unedited mark"
pr_report "pablo-code-review render: ticking and unticking the suggestion box keeps the text typed before, still an edit" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" sugg-typed)" = 1 ] && echo 1 || echo 0)" \
  "the tick or the untick changed the text the user typed or the edited mark"
pr_report "pablo-code-review render: the suggestion box follows the text of the editor and a second tick leaves one block" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" sugg-follow)" = 1 ] && echo 1 || echo 0)" \
  "the box did not follow an edit inside the block, a draft put back, or a typed block, or a second tick added a block"
pr_report "pablo-code-review render: an item with no draft gets the block alone, and its suggestion control stands right before the editor, which stays last in the section" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" sugg-empty)" = 1 ] && echo 1 || echo 0)" \
  "the block was not alone in the empty editor, the control is not before the editor, or the editor is not the last child"
pr_suggest_style_check="$pr_css_analyzer"'
def check(style):
    rules = css_declarations(style)
    note = rules.get(".postit-suggest-note", {})
    label = rules.get(".postit-suggest-label", {})
    mine = [decl for selector, decl in rules.items() if "postit-suggest" in selector]
    return 1 if (
        note.get("font-size") == "var(--fs-min)"
        and label.get("font-size") == "var(--fs-ui)"
        and ".postit-suggestion" in rules
        and not any("px" in value for decl in mine for value in decl.values())
        and "!important" not in style
    ) else 0
'
pr_report "pablo-code-review render: the suggestion control styles its note and label from the font tokens, in no pixels and with no !important" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_suggest_style_check")" "the note or label font size is not a token, a size is in pixels, or the sheet carries !important"

pr_confirm_dialog_style_check="$pr_css_analyzer"'
def check(style):
    rules = css_declarations(style)
    body = rules.get(".postit-confirm-body", {})
    card = rules.get(".postit-confirm", {})
    mine = [decl for selector, decl in rules.items() if selector.startswith(".postit-confirm") or "postit-warning" in selector or "postit-hint" in selector or "postit-action" in selector]
    sizes = [decl["font-size"] for decl in mine if "font-size" in decl]
    return 1 if (
        body.get("white-space") == "pre-wrap" and body.get("overflow") == "auto" and body.get("max-height") == "12rem"
        and rules.get(".postit-warning:empty", {}).get("display") == "none"
        and rules.get(".postit-hint:empty", {}).get("display") == "none"
        and card.get("overflow") == "auto" and card.get("width") == "min(92vw, 44rem)"
        and "max-height: 90vh; max-height: 90dvh" in style
        and ".postit-confirm p" not in rules and ".postit-confirm-title" in rules
        and all(size in ("var(--fs-min)", "var(--fs-ui)") for size in sizes) and sizes
        and not any("px" in value for decl in mine for value in [decl.get("font-size", "")])
        and "!important" not in style
    ) else 0
'
pr_report "pablo-code-review render: the confirm dialog scrolls, is wide enough for the bodies, wraps them, hides an empty hint and warning, and takes its sizes from the tokens" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_confirm_dialog_style_check")" "the dialog does not scroll or has the old width, the body does not wrap or scroll, an empty hint or warning shows, the old p rule survives, a size is not a token or is in pixels, or the sheet carries !important"

# The blockquote a browser hands the page starts its text with a newline, the paragraph of the draft sitting on the line
# after the tag: the editor takes its place all the same, so the page of a real browser keeps the editors the tree shows.
pr_report "pablo-code-review render: every posteable finding carries its editor in place of the blockquote though the text of that blockquote starts with a newline, as a browser hands it" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-newline)" = 1 ] && echo 1 || echo 0)" \
  "a posteable finding kept its blockquote and gained no editor when the text of the blockquote started with a newline, or the editor that took its place held another draft"

# What the editor writes is what the page copies: the selection carries the live text as the draft of its comment, and the
# edited mark only where that text differs from the payload of the round, which stays as it was written.
pr_report "pablo-code-review render: a draft rewritten in its editor reaches the selection and the body of the request as an edited comment, and a draft nobody touched stays the payload one, unedited" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-selection)" = 1 ] && echo 1 || echo 0)" \
  "the text of the editor never reached the selection or the body of the request, a kept draft came out edited, the location, the severity or the title of the comment changed with the text, or the payload of the round was written over"

# The dialog closes and opens again over the same section, so the editor keeps what was written in it; a text put back as
# the report wrote it stops counting as edited, whatever the way it was typed.
pr_report "pablo-code-review render: closing and reopening the finding keeps the text of its editor, and a text put back as the payload holds it returns an unedited comment" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-reopen)" = 1 ] && echo 1 || echo 0)" \
  "the editor of a finding was rebuilt or emptied by a close and an open, or a draft put back as it was still came out edited"

# Two ids marked in the reverse order, one of them rewritten: the selection keeps the order of the payload and the edited
# mark of the one a reader rewrote alone.
pr_report "pablo-code-review render: a mixed selection comes out in the order of the payload, the edited mark on the rewritten comment alone" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-mixed)" = 1 ] && echo 1 || echo 0)" \
  "the selection follows the order of the clicks, the rewritten draft is missing, or the comment nobody touched came out edited"

# The body of the request is the document of the selection, the edited draft included, and a refusal leaves the button enabled.
pr_report "pablo-code-review render: the request carries the edited selection and a refused one leaves the button enabled for another press" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-post)" = 1 ] && echo 1 || echo 0)" \
  "the request carried another document, the edited draft was left out of it, or the button stayed disabled after a refusal"

# A round that admits no posting opens no editor and enables no box, and each box is labelled a range target.
pr_report "pablo-code-review render: a round with no payload opens no editor, no bar and no enabled box, and each box is labelled a range target" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-unpostable)" = 1 ] && echo 1 || echo 0)" \
  "a round that admits no posting opened an editor, an enabled box or the bar, or a box is not labelled a range target"

# A draft carrying markup closes no element and builds none: it reaches the request as the text of a JSON string, and the
# page it was typed in gains no node from it.
pr_report "pablo-code-review render: an edited draft closing a script element and carrying tags is posted as text and builds no node in the page" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-hostile)" = 1 ] && echo 1 || echo 0)" \
  "the posted draft lost a character of the markup it carries, came out unedited, or the page grew a node from it"

# A draft of white space only is posted as it was typed, since the page trims nothing: the command refuses the body the
# selection then carries, which the cases of the edited draft above already pin.
pr_report "pablo-code-review render: a draft of white space only is posted as it was typed and the page repairs nothing" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" editor-blank)" = 1 ] && echo 1 || echo 0)" \
  "the page trimmed, dropped or rewrote a draft of white space only"

# The editor of a draft is a field of the page and not a bare textarea: a full-width box over the tokens of the page, a
# minimum height it grows from by hand, in the monospaced face the code of the report is written in, under a label of its
# own that is painted and not hidden.
pr_editor_style_check="$pr_css_analyzer"'
def check(style):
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
'
pr_report "pablo-code-review render: the editor of a draft is a full-width field of the page over its tokens, a minimum height and a vertical resize, in the monospaced face, under a painted label" \
  "$(pr_py "import sys; sys.path.insert(0, sys.argv[2]); exec(sys.argv[3]); import review_render; print(check(review_render.HTML_STYLE))" "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_editor_style_check" | grep -qx 1 && echo 1 || echo 0)" \
  "the field of the editor lost its own class, its box-sizing, its full width, its minimum height, its vertical resize, its monospaced face, its tokens or its box, or its label is unpainted or hidden"

# The only network use of the page is the one post of the confirmed selection: one fetch with the post path, a path that is
# not an absolute address, and no other way out of the page.
pr_postit_network_check='
def check(page_text):
    scripts = re.findall(r"<script>(.*?)</script>", page_text, re.S)
    js = scripts[-1] if scripts else ""
    path = re.search(r"const POST_URL = \"([^\"]*)\";", js)
    if not path or not path.group(1).startswith("/"):
        return 0
    if len(re.findall(r"fetch\(", page_text)) != 1 or "fetch(POST_URL," not in js:
        return 0
    return 0 if re.search(r"XMLHttpRequest|sendBeacon|WebSocket|EventSource", js) else 1
'
pr_report "pablo-code-review render: the page reaches the network only by one fetch of the post path" \
  "$(pr_py "exec(sys.argv[2]); print(check(open(sys.argv[3]).read()))" "$pr_postit_network_check" "$pr_html")" \
  "the page carries no fetch of the post path, more than one fetch, an absolute address for it, or another way out of the page"

# The page hands nothing to the browser's download machinery: the button posts, so no blob, no object url and no link with a
# download attribute survive, and no name of a file is derived from the report of the round.
pr_postit_no_download_check='
def check(page_text):
    scripts = re.findall(r"<script>(.*?)</script>", page_text, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    forbidden = ["new Blob(", "createObjectURL", "revokeObjectURL", ".download", "[download]",
                 "-postit.json", "postitFileName", "DOWNLOAD_URL_LIFETIME_MS"]
    return 1 if not any(token in js for token in forbidden) else 0
'
pr_report "pablo-code-review render: the page keeps no download path, no blob, no object url, no link with a download attribute and no file name" \
  "$(pr_py "exec(sys.argv[2]); print(check(open(sys.argv[3]).read()))" "$pr_postit_no_download_check" "$pr_html")" \
  "the page still builds a blob, an object url or a link with a download attribute, or it still derives the name of a file from the report"

# Two ids marked, the last one first: the document the button saves keeps the round, the target, the head and the report of
# the payload, and its comments are those two in the order of the payload, each with its own draft.
pr_report "pablo-code-review render: the selection keeps the round, the target, the head and the report of the payload, and only the comments of the marked ids, in the order of the payload and with their draft" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" selection)" = 1 ] && echo 1 || echo 0)" \
  "the selection lost a field of the payload, kept a comment nobody marked, reordered the comments, or changed a draft"

pr_report "pablo-code-review render: a round with no postable draft carries no postit head and no postit cell in its findings tables" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" empty-columns)" = 1 ] && echo 1 || echo 0)" \
  "a findings table of a round with no postable draft carries the postit head or an empty postit cell"

# Every jump of the bar lands somewhere: for each entry of JUMP, the section of the page that carries its heading has
# that target as its id, so the anchor of the bar is never inert.
pr_report "pablo-code-review render: every entry of the JUMP bar names an id the page gives to a section" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" jumps)" = 1 ] && echo 1 || echo 0)" \
  "an entry of the JUMP bar names a target no section of the page carries as its id"

# The payload element escapes its text: a draft that closes a script element, opens a comment or carries an ampersand
# stays a string of JSON, and the object it decodes to is the payload it was built from.
pr_postit_escape_check='
def check(source):
    payload = {"schema": "pablo-code-review/postit/v1", "target": "https://git.example.test/acme/widget/pull/12", "round": 1,
               "head_sha": "0123456789abcdef0123456789abcdef01234567", "report": "acme-widget-pr12-r1.md",
               "comments": [{"id": "B1", "severity": "BLOCK", "path": "src/pay.ts", "start": 30, "end": None,
                             "draft": "Close </script><!-- and & here"}]}
    bare = review_render.render_html(source)
    page = review_render.render_html(source, payload)
    found = re.findall(r"<script type=\"application/json\" id=\"postit\">(.*?)</script>", page, re.S)
    if len(found) != 1 or "<" in found[0] or "&" in found[0] or "<!--" in page:
        return 0
    if json.loads(json.loads(found[0])) != payload:
        return 0
    return 1 if page.count("<script") == bare.count("<script") + 3 and page.count("</script>") == bare.count("</script>") + 3 else 0
'
pr_report "pablo-code-review render: a draft closing a script element, opening a comment and carrying an ampersand creates no live markup and round-trips exactly" \
  "$(pr_py "exec(sys.argv[2]); import sys; sys.path.insert(0, sys.argv[3]); import review_render; print(check(sys.argv[4]))" "$pr_postit_escape_check" "$ROOT/skills/coding/pablo-code-review/scripts" "$(cat "$pr_rep_all")")" \
  "the payload element carries markup, or it decodes to something other than the payload"

# The explanation of a finding lives in one dialog outside the page: the very sections the page built, moved and never
# cloned, each one still holding its own blocks in the order the report writes them, and no Explanation section left in
# #out. The ids of the findings stay in the tree, so #B1 keeps resolving and no id is written twice.
pr_report "pablo-code-review render: one dialog holds the findings outside #out and the Explanation section leaves the page, the same sections with their blocks in the order of the report" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-dialog)" = 1 ] && echo 1 || echo 0)" \
  "the page holds no dialog or more than one, the dialog is not closed or sits inside #out, a finding was cloned or lost, a block of a finding changed its place, or the Explanation section still sits in #out"

# A click on a row of a findings table opens the dialog on the finding of that id alone. The row is what carries the id,
# as data-finding and a class of its own, and the FYI table, which is no finding, carries neither.
pr_report "pablo-code-review render: the non-interactive cell of a findings row opens the dialog on its finding alone and marks the row, the FYI row stays unmarked" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-row)" = 1 ] && echo 1 || echo 0)" \
  "the row of a finding opened no dialog, marked no row or marked an FYI row, called showModal more than once, or left another finding in sight"

# One hidden section per explained finding of the round, none while the dialog is closed and none for an FYI item, which
# the report never explains: the dialog holds the twelve sections of the round and nothing else.
pr_report "pablo-code-review render: every explained finding has one hidden section and the FYI items none, so the dialog opens on the one it was asked for" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-hidden)" = 1 ] && echo 1 || echo 0)" \
  "a section of an explained finding was left in sight or missing, an FYI item got a section, or opening one finding left another visible"

# The identifier of a row is a link to its own finding: the click opens the dialog and takes the jump away, so the page
# never scrolls to content the dialog holds, and the hash of the page is left alone.
pr_report "pablo-code-review render: the identifier of a row opens the dialog without jumping to the hidden content and writes no hash" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-id)" = 1 ] && echo 1 || echo 0)" \
  "the identifier of a row jumped instead of opening the dialog, opened nothing, or wrote the hash of the page"

# A row is a surface a reader clicks, not a form: a click on a box, a label or a link keeps its own action and opens nothing.
pr_report "pablo-code-review render: a click on a box, a label or a link of a row keeps its action and opens no dialog, and the cell around them does" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-skip)" = 1 ] && echo 1 || echo 0)" \
  "a click on an interactive control of a row opened the dialog, or a click on the cell itself opened nothing"

# The hash of the page and the dialog say the same thing: a hash of an explanation opens it, any other hash closes the
# dialog and walks the details as the page always did.
pr_report "pablo-code-review render: the hash of an explanation opens its dialog, any other hash closes the dialog and walks the details, and the hash of the page is never rewritten" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-hash)" = 1 ] && echo 1 || echo 0)" \
  "the hash of an explanation opened no dialog, another hash left the dialog open or opened no details, or the page rewrote its own hash"

# One finding after the other: the dialog that is already open takes the next one, without a second showModal and without
# a second dialog in the page.
pr_report "pablo-code-review render: asking for another finding reuses the open dialog, with one showModal and one dialog in the page" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-switch)" = 1 ] && echo 1 || echo 0)" \
  "a second finding called showModal again, opened a second dialog, or left the first finding in sight"

# The three ways out, each handing the focus back to what opened the dialog, and the hash that opened it still there when
# the dialog closes: the same hash opens it again.
pr_report "pablo-code-review render: the button, Esc and the backdrop close the dialog and give the focus back to what opened it, and the same hash opens it again" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-close)" = 1 ] && echo 1 || echo 0)" \
  "a way out left the dialog open or the focus elsewhere, a switch replaced the invoker the dialog came from, or the hash it was opened with no longer opened it"

# Nothing outside the finding changes the modal: a click inside its content, and the two buttons that expand and collapse
# the sections of the page, leave the dialog and the finding it shows exactly as they were.
pr_report "pablo-code-review render: a click inside the content and the expand and collapse buttons leave the dialog and its finding untouched" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" modal-still)" = 1 ] && echo 1 || echo 0)" \
  "a click inside the content closed the dialog, or the expand and collapse buttons opened, closed or changed the finding it showed"

# The bar of the page jumps to the two sections left: the explanation is no section of the page any more, so neither the
# bar nor the sections opened on load name it, and the modal is reached through the page and is not a second render.
pr_modal_source_check='
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    if not re.search(r"const OPEN_SECTIONS = \[\"Flow\", \"Findings\"\];", js):
        return 0
    jumps = re.search(r"const JUMP = (\[[^\n;]*\]);", js)
    if not jumps or json.loads(jumps.group(1)) != [["Flow", "flow"], ["Findings", "findings"]]:
        return 0
    body = block(js, "main")
    order = [body.find(call) for call in ("findingBlocks();", "findingModal();", "postitColumns();")]
    if any(at < 0 for at in order) or order != sorted(order) or len(set(order)) != 3:
        return 0
    moved = block(js, "findingModal")
    return 1 if "marked" not in moved and "innerHTML" not in moved and "cloneNode" not in moved else 0
'
pr_report "pablo-code-review render: the bar keeps Flow and Findings, the explanation is opened by a modal that runs after the findings are grouped and before the postit column, moving the nodes and rendering no markup" \
  "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3]))" "$pr_modal_source_check" "$pr_html")" \
  "the bar still jumps to the explanation, the modal runs at another point of main, or it renders the findings a second time instead of moving them"

# The dialog, its backdrop, its close button, the hidden finding and the row a reader clicks: each rule over the tokens of
# the page, in the light scheme and in the dark one, and the sheet never reaches for !important.
pr_modal_style_check="$pr_css_analyzer"'
def check(style):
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
'
pr_report "pablo-code-review render: the style layer paints the dialog, its backdrop in both schemes, its close button, the hidden finding and the row, and the printed page hides the dialog" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_modal_style_check")" \
  "the dialog, its backdrop, its close button, the hidden finding or the row goes unpainted, the dark scheme states no backdrop, the printed page keeps the dialog, or the sheet reaches for !important"

# The zoom of the mermaid diagram, node side: a rendered svg gets the button and the one closed dialog, a failed render
# stays plain, opening shows a clone, the controls move the stage by the arithmetic of the plan and every way of closing
# empties the stage and returns the focus. pr_node hides stderr; run the node script by hand to tell an assertion from a
# harness error.
pr_report "pablo-code-review render: a rendered diagram gets the Zoom button, the zoomable class and title and one closed dialog with its tools" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-button)" = 1 ] && echo 1 || echo 0)" \
  "the zoom button, the title, the dialog or its tools are missing or doubled"
pr_report "pablo-code-review render: a diagram mermaid failed to draw stays plain, with no button and no dialog" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-plain)" = 1 ] && echo 1 || echo 0)" \
  "a plain diagram got a zoom trigger or a dialog"
pr_report "pablo-code-review render: opening the zoom shows a clone of the svg with no style, keeps the original in the page and focuses the view" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-open)" = 1 ] && echo 1 || echo 0)" \
  "the dialog was not opened once, the svg was not cloned or kept a style, or the view lost the focus"
pr_report "pablo-code-review render: the Zoom button opens the dialog once and closing returns the focus to it" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-button-open)" = 1 ] && echo 1 || echo 0)" \
  "the button did not open the dialog once, or the focus did not come back"
pr_report "pablo-code-review render: zoomAt clamps the scale to 0.25-8 and anchors the point, panBy shifts, zoomTransform spells the transform" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-math)" = 1 ] && echo 1 || echo 0)" \
  "the zoom arithmetic differs from the plan"
pr_report "pablo-code-review render: the buttons and keys zoom about the view centre, the wheel about the pointer and prevents the scroll, 0 resets and the arrows pan by 40" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-controls)" = 1 ] && echo 1 || echo 0)" \
  "a control moved the stage somewhere else than the plan states"
pr_report "pablo-code-review render: a pointer drag pans the stage by its delta and the dragging class lasts only while the pointer is down" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-drag)" = 1 ] && echo 1 || echo 0)" \
  "the drag did not pan, or the class outlived the pointer"
pr_report "pablo-code-review render: Close, the close event and a backdrop click each close the zoom, empty the stage, return the focus and reset the scale" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-close)" = 1 ] && echo 1 || echo 0)" \
  "a way of closing left the stage, the focus or the scale behind"
pr_report "pablo-code-review render: mermaidZoom runs once, in main, after the structure of the page and after mermaid drew the diagram" \
  "$([ "$(pr_node "$pr_postit_page_js" "$pr_html" zoom-wired)" = 1 ] && echo 1 || echo 0)" \
  "the zoom is wired before the render, before structure(), or more than once"

pr_zoom_check="$pr_fluid_check"'
def zoom_style(style):
    base = style.split("@media print")[0]
    rules = css_declarations(base)
    each = plain(base)
    def own(name):
        return [decls for selectors, decls in each if selectors == [name]]
    if rules.get(".mermaid-zoomable", {}).get("cursor") != "zoom-in" or rules[".mermaid-zoomable"].get("position") != "relative":
        return 0
    pill = rules.get(".mermaid-zoom", {})
    if pill.get("position") != "absolute" or pill.get("min-height") != "var(--hit)" or not pill.get("font-size", "").startswith("var(--fs-"):
        return 0
    card = [decls for selectors, decls in each if {".finding-dialog", ".postit-confirm", ".zoom-dialog"} <= set(selectors)]
    if len(card) != 1 or [v for k, v in card[0] if k == "border-radius"] != ["10px"]:
        return 0
    sized = own(".zoom-dialog")
    if len(sized) != 1 or ("width", "96vw") not in sized[0] or [v for k, v in sized[0] if k == "height"] != ["92vh", "92dvh"] or any(k == "display" for k, _ in sized[0]):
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
'
pr_report "pablo-code-review render: the zoom styles - zoom-in cursor, the dialog in the card rule and sized in viewport units, display only when open, the view grabs, the stage anchors at its corner, print hides both" \
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(zoom_style(review_render.HTML_STYLE))' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_zoom_check")" \
  "a zoom rule is missing or wrong, the closed dialog has a display, or print keeps the zoom"
pr_report "pablo-code-review render: the zoom adds no script element and every script still comes from the pinned jsdelivr packages" \
  "$([ "$(grep -c '<script src=' "$pr_html")" = 6 ] && [ "$(grep -c '<script src="https://cdn.jsdelivr.net/npm/' "$pr_html")" = 6 ] && echo 1 || echo 0)" \
  "the page loads a script it did not load before"

# pablo-code-review postit: which items of a round become review comments, the selection they fill and the plan that
# carries them. The render base round holds the interpretation, the comments and the items of the pipeline fixture.
# pr_postit_py <label> <python code over review_render, manifest, items_doc and interpretation> <expected output>: the code's printed output.
pr_postit_py() {
  want "pablo-code-review postit: $1" || return 0
  local got
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_r_base" "$2" <<'PY' 2>&1
import json, sys
scripts, base, code = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
manifest = json.load(open(base + "/manifest.json"))
items_doc = json.load(open(base + "/items.json"))
interpretation = json.load(open(base + "/interpretation.json"))
exec(code)
PY
)"
  pr_report "pablo-code-review postit: $1" "$([ "$got" = "$3" ] && echo 1 || echo 0)" "got '$got'"
}

# The two gates left, and the one that went: the target and the draft with no comment already raised decide whether an item
# can be posted, while its severity and its locations decide nothing about it.
pr_postit_matrix='
def item(name="H1", severity="HIGH", locations=None):
    where = [{"path": "src/order.ts", "start": 4, "end": 4}] if locations is None else locations
    return {"id": name, "severity": severity, "locations": where}
def entry(draft="Ask for a bound.", existing=None):
    return {"draft": draft, "existing_comment": existing}
def target_of(kind):
    return {**manifest, "target": {**manifest["target"], "kind": kind}}
pr, rng = target_of("pr"), target_of("range")
two = [{"path": "src/a.ts", "start": 1, "end": 1}, {"path": "src/b.ts", "start": 2, "end": 2}]
line_free = [{"path": "src/a.ts", "start": None, "end": None}]
cases = [
    ("eligible", pr, item(), entry()),
    ("range target", rng, item(), entry()),
    ("null draft", pr, item(), entry(draft=None)),
    ("existing comment", pr, item(), entry(existing=9001)),
    ("no entry", pr, item(), None),
    ("no location", pr, item(locations=[]), entry()),
    ("two locations", pr, item(locations=two), entry()),
    ("location without a line", pr, item(locations=line_free), entry()),
    ("optional severity", pr, item(severity="LOW"), entry()),
    ("FYI severity", pr, item(severity="FYI"), entry()),
]
print("|".join(label + "=" + str(review_render.postit_eligible(doc, one, draft)) for label, doc, one, draft in cases))
'
pr_postit_py "the eligibility matrix: every judged non-FYI item of a pull request is postable, whether it carries a draft or a comment already raised, whatever its severity and the number of locations it cites, and an FYI item is not" \
  "$pr_postit_matrix" \
  'eligible=True|range target=False|null draft=True|existing comment=True|no entry=False|no location=True|two locations=True|location without a line=True|optional severity=True|FYI severity=False'

# The selection is schema v2 and every comment declares whether the user wrote its body: the page gains an editable
# draft, so the payload of the round opens with `edited: false` and the seven keys of a comment.
pr_postit_payload='
interpretation["items"]["L1"]["draft"] = None
payload = review_render.postit_payload(manifest, items_doc, interpretation)
print(",".join(payload))
print("; ".join(str(payload[key]) for key in ("schema", "target", "round", "head_sha", "report", "event")) + "; [" + payload["body"] + "]")
print("|".join("{}:{}:{}:{}:{}".format(c["id"], c["severity"], c["path"], c["start"], c["end"]) for c in payload["comments"]))
print(all(c["draft"] == interpretation["items"][c["id"]]["draft"] for c in payload["comments"]))
print("|".join(",".join(sorted(c)) for c in payload["comments"]))
print(all(c["edited"] is False for c in payload["comments"]))
byid = {c["id"]: c for c in payload["comments"]}
print(byid["H2"]["draft"].startswith("+1"), byid["L1"]["draft"])
'
pr_postit_payload_keys='draft,edited,end,id,path,severity,start'
pr_postit_payload_keys="$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys|$pr_postit_payload_keys"
pr_postit_payload_want="schema,target,round,head_sha,report,event,body,comments
pablo-code-review/postit/v3; https://git.example.test/acme/widget/pull/12; 1; 0123456789abcdef0123456789abcdef01234567; acme-widget-pr12-r1.md; COMMENT; []
B1:BLOCK:src/pay.ts:30:32|H1:HIGH:src/new-util.ts:2:None|H2:HIGH:src/order.ts:10:14|L1:LOW:src/order.ts:15:None|L2:LOW:src/pay.ts:31:33|N1:NIT:src/new-util.ts:3:None|G1:GAP:src/order.ts:10:None|G2:GAP:None:None:None|Q1:QUESTION:src/new-util.ts:5:None|Q2:QUESTION:src/other.ts:7:None|Q3:QUESTION:tests/checkout.spec.ts:14:None|Q4:QUESTION:None:None:None
True
$pr_postit_payload_keys
True
True None"
pr_postit_py "the payload: every non-FYI item, the raised one and the one with no draft included, in report order, the report of the round and the first location of each, null on all three where the item cites no location, end null where the location has no range, and the seven keys of a comment with edited false on all of them" \
  "$pr_postit_payload" "$pr_postit_payload_want"

pr_postit_first_location='
items_doc = json.loads(json.dumps(items_doc))
interpretation = json.loads(json.dumps(interpretation))
interpretation["items"]["H2"]["existing_comment"] = None
interpretation["items"]["H2"]["draft"] = "Could we rethrow after logging the ids?"
for one in items_doc["items"]:
    if one["id"] == "L1":
        one["locations"] = [{"path": "src/order.ts", "start": None, "end": None}]
payload = {comment["id"]: comment for comment in review_render.postit_payload(manifest, items_doc, interpretation)["comments"]}
print(payload["H2"]["path"], payload["H2"]["start"], payload["H2"]["end"])
print(payload["L1"]["path"], payload["L1"]["start"], payload["L1"]["end"])
'
pr_postit_py "the payload: an item citing two locations sends its comment to the first, and an item whose only location has no line carries no location at all" \
  "$pr_postit_first_location" \
  'src/order.ts 10 14
None None None'

# F1 data path: the fix of an item without its fence, and the code the page offers as a suggestion for each item that can take one.
pr_postit_py "fix_code: the code between the fences of a fix, whatever the language of the opening line, nothing else" \
  'print(repr(review_render.fix_code("```ts\nconst a = 1;\n  b();\n```")), repr(review_render.fix_code("```\nx\n```")))' \
  "'const a = 1;\n  b();' 'x'"

pr_postit_suggestions='
suggestions = review_render.postit_suggestions(manifest, items_doc, interpretation)
print(",".join(suggestions))
print(suggestions["B1"] == review_render.fix_code(interpretation["items"]["B1"]["fix"]), repr(suggestions["B1"].split("\n")[0]), repr(suggestions["L1"]))
print(any("`" * 3 in code for code in suggestions.values()))
'
pr_postit_py "suggestions: every payload item with a line and a fix, in report order, its code without the fence, and none for a general comment, an item with no fix or an FYI item" \
  "$pr_postit_suggestions" \
  'B1,H1,H2,L1,G1
True '"'"'const requestId = idempotencyKey(order.id);'"'"' '"'"'const rate = rates[kind] ?? 0;'"'"'
False'

pr_postit_suggestions_edges='
blank = json.loads(json.dumps(interpretation))
blank["items"]["L1"]["fix"] = "```ts\n   \n```"
print(",".join(review_render.postit_suggestions(manifest, items_doc, blank)))
ranged = {**manifest, "target": {**manifest["target"], "kind": "range"}}
print(review_render.postit_suggestions(ranged, items_doc, interpretation))
'
pr_postit_py "suggestions: a fix with a blank code offers none, and a range target offers none" \
  "$pr_postit_suggestions_edges" \
  'B1,H1,H2,G1
{}'

pr_postit_text='
payload = {"schema": "s", "comments": [{"draft": "café, ¿qué? \"x\""}]}
text = review_render.postit_text(payload)
print(text)
print(text == review_render.postit_text(payload))
print(json.loads(text) == payload)
'
pr_postit_py "the text of a payload: one compact line, no space after a separator, no escape of a non-ASCII draft, and an exact round trip" \
  "$pr_postit_text" \
  '{"schema":"s","comments":[{"draft":"café, ¿qué? \"x\""}]}
True
True'

# pr_selection <label> <python statements over doc, manifest, items_doc and interpretation> <expected output>: the violations validate_selection reports on the payload of the round after the statements run.
pr_selection() {
  want "pablo-code-review postit: $1" || return 0
  local got
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_r_base" "$2" <<'PY' 2>&1
import json, sys
scripts, base, code = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
manifest = json.load(open(base + "/manifest.json"))
items_doc = json.load(open(base + "/items.json"))
interpretation = json.load(open(base + "/interpretation.json"))
doc = review_render.postit_payload(manifest, items_doc, interpretation)
exec(code)
print("\n".join(review_render.validate_selection(doc, manifest, items_doc, interpretation)))
PY
)"
  pr_report "pablo-code-review postit: $1" "$([ "$got" = "$3" ] && echo 1 || echo 0)" "got '$got'"
}
# pr_selection_parse <label> <python statements over text> <expected output>: the violations parse_selection reports on the text after the statements run.
pr_selection_parse() {
  want "pablo-code-review postit: $1" || return 0
  local got
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_r_base" "$2" <<'PY' 2>&1
import json, sys
scripts, base, code = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
manifest = json.load(open(base + "/manifest.json"))
items_doc = json.load(open(base + "/items.json"))
interpretation = json.load(open(base + "/interpretation.json"))
text = review_render.postit_text(review_render.postit_payload(manifest, items_doc, interpretation))
exec(code)
print("\n".join(review_render.parse_selection(text)[1]))
PY
)"
  pr_report "pablo-code-review postit: $1" "$([ "$got" = "$3" ] && echo 1 || echo 0)" "got '$got'"
}

S='selection.json: '
pr_selection "the payload of the round is a correct selection" 'pass' ''
pr_selection "a selection that is not an object is rejected" 'doc = [doc]' \
  "${S}\$: must be an object"
pr_selection "a selection missing a top-level key is rejected" 'del doc["report"]' \
  "${S}\$: missing key \"report\""
pr_selection "a selection with an extra top-level key is rejected" 'doc["note"] = "x"' \
  "${S}\$: unknown key \"note\""
# The schema of the selection is v2 since a comment declares whether the user wrote its body: a payload that still
# declares the schema the page shipped before the editable draft is refused with the schema it must carry now.
pr_selection "a payload that still declares the schema v1 is rejected" 'doc["schema"] = "pablo-code-review/postit/v1"' \
  "${S}schema: must be \"pablo-code-review/postit/v3\""
pr_selection "a v2 selection is refused for the missing event and body" 'del doc["event"]; del doc["body"]' \
  "${S}\$: missing key \"body\"
${S}\$: missing key \"event\""
pr_selection "a v2 schema alone is refused with the v3 schema" 'doc["schema"] = "pablo-code-review/postit/v2"' \
  "${S}schema: must be \"pablo-code-review/postit/v3\""
pr_selection "an event outside the enum is refused, case-sensitive" 'doc["event"] = "DISMISS"' \
  "${S}event: must be one of \"COMMENT\", \"APPROVE\", \"REQUEST_CHANGES\""
pr_selection "a lowercase event is refused" 'doc["event"] = "approve"' \
  "${S}event: must be one of \"COMMENT\", \"APPROVE\", \"REQUEST_CHANGES\""
pr_selection "a null event is refused" 'doc["event"] = None' \
  "${S}event: must be one of \"COMMENT\", \"APPROVE\", \"REQUEST_CHANGES\""
pr_selection "a review body that is not a string is refused (null)" 'doc["body"] = None' \
  "${S}body: must be a string"
pr_selection "a review body that is not a string is refused (number)" 'doc["body"] = 7' \
  "${S}body: must be a string"
pr_selection "a COMMENT review with no comment and an empty body is refused" 'doc["comments"] = []' \
  "${S}comments: a COMMENT review needs a ticked comment or a review body"
pr_selection "a COMMENT review with no comment and a blank body is refused" 'doc["comments"] = []; doc["body"] = "  \n"' \
  "${S}comments: a COMMENT review needs a ticked comment or a review body"
pr_selection "a COMMENT review with no comment and a body is accepted" 'doc["comments"] = []; doc["body"] = "LGTM"' ''
pr_selection "a COMMENT review with one comment and an empty body is accepted" 'doc["comments"] = doc["comments"][:1]' ''
pr_selection "an APPROVE review with no comment and no body is accepted" 'doc["event"] = "APPROVE"; doc["comments"] = []' ''
pr_selection "a REQUEST_CHANGES review with no comment and no body is refused" 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = []' \
  "${S}body: a REQUEST_CHANGES review needs a review body or a general comment"
pr_selection "a REQUEST_CHANGES review with an inline comment and no body is refused" 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = doc["comments"][:1]' \
  "${S}body: a REQUEST_CHANGES review needs a review body or a general comment"
pr_selection "a REQUEST_CHANGES review with a general comment and no body is accepted" 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = [doc["comments"][7]]' ''
pr_selection "a REQUEST_CHANGES review with a body and no comment is accepted" 'doc["event"] = "REQUEST_CHANGES"; doc["comments"] = []; doc["body"] = "Please split."' ''
pr_selection "a suggestion block in a general comment is refused" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n```suggestion\nx\n```"' \
  "${S}comments[7].draft: G2 is a general comment: a suggestion block needs a line"
pr_selection "a tilde suggestion block in a general comment is refused" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n~~~suggestion\nx\n~~~"' \
  "${S}comments[7].draft: G2 is a general comment: a suggestion block needs a line"
pr_selection "a suggestion block in an inline comment is accepted" 'doc["comments"][0]["edited"] = True; doc["comments"][0]["draft"] = "Why?\n\n```suggestion\nx\n```"' ''
pr_selection "a suggestion block in the review body is refused" 'doc["body"] = "Hi\n```suggestion\nx\n```"' \
  "${S}body: a suggestion block needs an inline comment, never the review body"
G="${S}comments[7].draft: G2 is a general comment: a suggestion block needs a line"
B="${S}body: a suggestion block needs an inline comment, never the review body"
pr_selection "a CRLF-terminated suggestion fence in a general comment is refused" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\r\n\r\n```suggestion\r\nx\r\n```"' "$G"
pr_selection "a capitalised Suggestion fence in a general comment is refused" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n```Suggestion\nx\n```"' "$G"
pr_selection "an upper-case SUGGESTION tilde fence in a general comment is refused" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n~~~SUGGESTION\nx\n~~~"' "$G"
pr_selection "a suggestion fence with a range in its info string is refused in a general comment" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n```suggestion:-0+1\nx\n```"' "$G"
pr_selection "a suggestion fence with a trailing token is refused in a general comment" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n```suggestion extra\nx\n```"' "$G"
pr_selection "a suggestion fence indented three spaces is refused in a general comment" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n   ```suggestion\nx\n   ```"' "$G"
pr_selection "a tilde suggestion fence indented three spaces is refused in a general comment" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n   ~~~suggestion\nx\n~~~"' "$G"
pr_selection "a suggestion fence indented four spaces is a code block and is accepted in a general comment" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n    ```suggestion\n    x\n    ```"' ''
pr_selection "a ts fence in a general comment is accepted" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n```ts\nx\n```"' ''
pr_selection "a fence whose info string only starts like suggestion is accepted in a general comment" 'doc["comments"][7]["edited"] = True; doc["comments"][7]["draft"] = "Could we?\n\n```suggestions\nx\n```"' ''
pr_selection "a CRLF-terminated suggestion fence in the review body is refused" 'doc["body"] = "Hi\r\n```suggestion\r\nx\r\n```"' "$B"
pr_selection "a capitalised Suggestion fence in the review body is refused" 'doc["body"] = "Hi\n```Suggestion\nx\n```"' "$B"
pr_selection "a suggestion fence with a range in the review body is refused" 'doc["body"] = "Hi\n~~~suggestion:-0+1\nx\n~~~"' "$B"
pr_selection "a ts fence in the review body is accepted" 'doc["body"] = "Hi\n```ts\nx\n```"' ''
pr_selection "a CRLF-terminated suggestion fence in an inline comment is accepted" 'doc["comments"][0]["edited"] = True; doc["comments"][0]["draft"] = "Why?\r\n\r\n```suggestion\r\nx\r\n```"' ''
pr_selection "a review-level rule waits for the other problems (invalid severity plus empty COMMENT)" 'doc["comments"][1]["severity"] = "LOW"; doc["comments"] = doc["comments"][1:2]; doc["body"] = ""' \
  "${S}comments[0].severity: must be \"HIGH\""
pr_selection "a target other than the one of the manifest is rejected" 'doc["target"] = "https://git.example.test/acme/widget/pull/9"' \
  "${S}target: must be the target of the manifest: https://git.example.test/acme/widget/pull/12"
pr_selection "a round other than the one of the manifest is rejected" 'doc["round"] = 2' \
  "${S}round: must be the round of the manifest: 1"
pr_selection "a round written as a boolean is not the integer of the manifest" 'doc["round"] = True' \
  "${S}round: must be the round of the manifest: 1"
pr_selection "a round written as a float is not the integer of the manifest" 'doc["round"] = 1.0' \
  "${S}round: must be the round of the manifest: 1"
pr_selection "a head other than the one of the manifest is rejected" 'doc["head_sha"] = "f" * 40' \
  "${S}head_sha: must be the head of the manifest: 0123456789abcdef0123456789abcdef01234567"
pr_selection "a report other than the one of the round is rejected" 'doc["report"] = "acme-widget-pr12-r2.md"' \
  "${S}report: must be the report of the round: acme-widget-pr12-r1.md"
pr_selection "comments that are not a list are rejected" 'doc["comments"] = {"B1": {}}' \
  "${S}comments: must be a list"
pr_selection "a comment that is not an object is rejected" 'doc["comments"].append("B1")' \
  "${S}comments[12]: must be an object"
pr_selection "a comment missing a key is rejected" 'del doc["comments"][0]["end"]' \
  "${S}comments[0]: missing key \"end\""
pr_selection "a comment with an extra key is rejected" 'doc["comments"][0]["body"] = "x"' \
  "${S}comments[0]: unknown key \"body\""
pr_selection "a comment id that is not a string is rejected" 'doc["comments"][0]["id"] = 5' \
  "${S}comments[0].id: must be a string"
pr_selection "a comment on an id the round does not hold is rejected" 'doc["comments"][0]["id"] = "B9"' \
  "${S}comments[0].id: unknown id B9"
pr_selection "an id the selection holds twice is reported at the repetition" 'doc["comments"][1]["id"] = "B1"' \
  "${S}comments[1].id: repeated id B1"
pr_selection "a FYI item of the round, which the payload leaves out, is rejected and its fields are not compared" 'doc["comments"][0]["id"] = "F1"; doc["comments"][0]["severity"] = "LOW"; doc["comments"][0]["draft"] = "x"' \
  "${S}comments[0].id: F1 is not eligible for postit"
pr_selection "a severity other than the one of the round is rejected" 'doc["comments"][1]["severity"] = "LOW"' \
  "${S}comments[1].severity: must be \"HIGH\""
pr_selection "a path other than the one of the round is rejected" 'doc["comments"][1]["path"] = "src/order.ts"' \
  "${S}comments[1].path: must be \"src/new-util.ts\""
pr_selection "a start other than the one of the round is rejected" 'doc["comments"][1]["start"] = 3' \
  "${S}comments[1].start: must be 2"
pr_selection "an end other than the one of the round is rejected" 'doc["comments"][1]["end"] = 9' \
  "${S}comments[1].end: must be null"
pr_selection "an end dropped where the location is a range is rejected" 'doc["comments"][0]["end"] = None' \
  "${S}comments[0].end: must be 32"
# A general comment names no path, no line and no range: the comparison holds against three nulls, and any value where the
# round holds one is rejected.
pr_selection "a path written on a general comment is rejected" 'doc["comments"][7]["path"] = "src/new-util.ts"' \
  "${S}comments[7].path: must be null"
pr_selection "a start written on a general comment is rejected" 'doc["comments"][7]["start"] = 3' \
  "${S}comments[7].start: must be null"
pr_selection "an end written on a general comment is rejected" 'doc["comments"][7]["end"] = 3' \
  "${S}comments[7].end: must be null"
# An inline comment stripped of its path and its line is not a general comment: the selection must carry what the payload
# of its id holds, and the payload of an inline item holds the file and the line.
pr_selection "an inline comment stripped of its location is rejected" \
  'doc["comments"][1]["path"] = None; doc["comments"][1]["start"] = None' \
  "$(printf '%s\n%s' "${S}comments[1].path: must be \"src/new-util.ts\"" "${S}comments[1].start: must be 2")"

pr_selection "a draft altered by one character is rejected" 'doc["comments"][1]["draft"] = doc["comments"][1]["draft"] + "."' \
  "${S}comments[1].draft: must be the draft interpretation.json holds"
pr_selection "several violations are reported, all, sorted" 'doc["comments"][1]["severity"] = "LOW"; doc["comments"][1]["draft"] = "x"' \
  "$(printf '%s\n%s' "${S}comments[1].draft: must be the draft interpretation.json holds" "${S}comments[1].severity: must be \"HIGH\"")"
pr_selection_parse "a selection file that is not JSON is rejected" 'text = "{"' \
  "${S}\$: not valid JSON at line 1 column 2"
pr_selection_parse "a repeated key in the selection file is rejected" 'text = text.replace("\"target\":", "\"target\":\"a\",\"target\":", 1)' \
  "${S}\$: duplicate key \"target\""

# pablo-code-review postit validation: the edited mark of a selection comment, and the draft rule it chooses. Each case
# lists the edits `edits` holds, one per boundary, and prints the violations each of them draws on a fresh payload of the
# round, `-` standing for a document with none.
pr_edited() {
  want "pablo-code-review postit validation: $1" || return 0
  local got
  got="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_r_base" "$2" <<'PY' 2>&1
import json, sys
scripts, base, code = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
manifest = json.load(open(base + "/manifest.json"))
items_doc = json.load(open(base + "/items.json"))
interpretation = json.load(open(base + "/interpretation.json"))
edits = []
exec(code)
for edit in edits:
    doc = review_render.postit_payload(manifest, items_doc, interpretation)
    edit(doc)
    print("\n".join(review_render.validate_selection(doc, manifest, items_doc, interpretation)) or "-")
PY
)"
  pr_report "pablo-code-review postit validation: $1" "$([ "$got" = "$3" ] && echo 1 || echo 0)" "got '$got'"
}

pr_edited "the edited mark is required and must be a JSON boolean: a comment without it is rejected, and so is 0, 1, \"false\" and null" \
'
def without(doc):
    del doc["comments"][0]["edited"]
def zero(doc):
    doc["comments"][0]["edited"] = 0
def one(doc):
    doc["comments"][0]["edited"] = 1
def written(doc):
    doc["comments"][0]["edited"] = "false"
def null(doc):
    doc["comments"][0]["edited"] = None
edits += [without, zero, one, written, null]
' \
"$(printf '%s\n%s\n%s\n%s\n%s' "${S}comments[0]: missing key \"edited\"" "${S}comments[0].edited: must be a boolean" "${S}comments[0].edited: must be a boolean" "${S}comments[0].edited: must be a boolean" "${S}comments[0].edited: must be a boolean")"

pr_edited "the edited mark chooses the draft rule and nothing else: a body kept as the report writes it and a body the user rewrote are both accepted, an altered body under edited false keeps its message, and the id, the severity and the location are compared either way" \
'
def kept(doc):
    doc["comments"][1]["edited"] = True
def rewritten(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = "Could we rethrow after logging the ids?"
def altered(doc):
    doc["comments"][1]["draft"] += "."
def ineligible(doc):
    doc["comments"][0]["edited"] = True
    doc["comments"][0]["id"] = "F1"
def reseverity(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["severity"] = "LOW"
def misplaced(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["path"] = "src/order.ts"
edits += [kept, rewritten, altered, ineligible, reseverity, misplaced]
' \
"$(printf '%s\n%s\n%s\n%s\n%s\n%s' '-' '-' "${S}comments[1].draft: must be the draft interpretation.json holds" "${S}comments[0].id: F1 is not eligible for postit" "${S}comments[1].severity: must be \"HIGH\"" "${S}comments[1].path: must be \"src/new-util.ts\"")"

pr_edited "a body the user wrote has to be a body: edited true with a null, a number, an empty string or white space is rejected, since the comment it stands for would reach the pull request empty" \
'
def noBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = None
def numberBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = 5
def emptyBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = ""
def blankBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = " \n\t"
edits += [noBody, numberBody, emptyBody, blankBody]
' \
"${S}comments[1].draft: must be a non-empty string when edited is true
${S}comments[1].draft: must be a non-empty string when edited is true
${S}comments[1].draft: must be a non-empty string when edited is true
${S}comments[1].draft: must be a non-empty string when edited is true"

# The command: the round of the pipeline fixture, finalized, with the selection file its payload fills.
pr_postit_work="$(pr_collected postit-base "$pr_merge")"
python3 "$code_review" finalize "$pr_postit_work" > /dev/null 2>&1
cp "$pr_pipe"/interpretation.json "$pr_pipe"/comments.json "$pr_postit_work"/
pr_selection_payload='
manifest = json.load(open(base + "/manifest.json"))
items_doc = json.load(open(base + "/items.json"))
interpretation = json.load(open(base + "/interpretation.json"))
open(target, "w").write(review_render.postit_text(review_render.postit_payload(manifest, items_doc, interpretation)))
'
pr_write_selection() {
  python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_postit_work" "$pr_selection_payload" "$1" "${2:-}" <<'PY'
import json, sys
scripts, base, code, target, edit = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
exec(code)
doc = json.load(open(target))
exec(edit)
json.dump(doc, open(target, "w"), indent=2)
PY
}
pr_write_selection "$pr_postit_work/selection-full.json"
# The selection of the dry run: Q2 and Q3 cite files the diff does not touch, which the preflight refuses, so it leaves them out.
pr_write_selection "$pr_postit_work/selection.json" 'doc["comments"] = [entry for entry in doc["comments"] if entry["id"] not in ("Q2", "Q3")]'

# A gh that records every call and then answers as the fixture does, so a command that shells out cannot pass unseen.
pr_postit_bin="$pr_c_root/postit-bin"
pr_postit_calls="$pr_c_root/postit-gh-calls.log"
mkdir -p "$pr_postit_bin"
printf '#!/usr/bin/env bash\nprintf "%%s\\n" "$*" >> "%s"\nexec "%s" "$@"\n' "$pr_postit_calls" "$FIX/pablo-code-review/gh/bin/gh" > "$pr_postit_bin/gh"
chmod +x "$pr_postit_bin/gh"
# pr_digest <dir>: a digest of every file of a directory and its contents, to see whether a command wrote there.
pr_digest() { find "$1" -type f -print0 | sort -z | xargs -0 md5sum | md5sum; }

pr_postit_out="$pr_c_root/postit-plan.out"
pr_postit_err="$pr_c_root/postit-plan.err"
pr_postit_before="$(pr_digest "$pr_postit_work")"
env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_postit_work" --selection "$pr_postit_work/selection.json" \
  > "$pr_postit_out" 2> "$pr_postit_err"
status=$?
# The plan line carries the edited mark of every comment and the body that goes out: the draft of the report when the
# user kept it, the body the user wrote when they marked it, always in the order the selection file holds.
pr_postit_plan='
import json, re
def check(out, want, selection, interpretation):
    lines = [line for line in open(out).read().split("\n") if line]
    doc = json.load(open(selection))
    head = ("code-review: postit plan; target: https://git.example.test/acme/widget/pull/12; round: 1; "
            "head_sha: 0123456789abcdef0123456789abcdef01234567; event: " + doc["event"] + "; comments: " + str(len(doc["comments"])))
    if len(lines) < 2 or lines[0] != head:
        return 0
    general = [entry for entry in doc["comments"] if entry["start"] is None]
    parts = ([doc["body"]] if doc["body"].strip() else []) + ["**" + entry["id"] + " \u00b7 " + entry["severity"] + "**\n" + entry["draft"] for entry in general]
    last = ("code-review: postit review; event: " + doc["event"] + "; inline: " + str(len(doc["comments"]) - len(general))
            + "; general: " + str(len(general)) + "; body: " + json.dumps("\n\n".join(parts), ensure_ascii=False))
    if lines[-1] != last:
        return 0
    lines = lines[:-1]
    drafts = json.load(open(interpretation))["items"]
    bodies = {entry["id"]: entry["draft"] for entry in doc["comments"]}
    seen = []
    for line in lines[1:]:
        found = re.fullmatch(r"code-review: postit ([A-Z][0-9]+); severity: ([A-Z]+); location: (\S+); edited: (true|false); body: (.+)", line)
        if not found:
            return 0
        name, severity, where, edited, body = found.groups()
        if body != json.dumps(bodies[name], ensure_ascii=False):
            return 0
        if edited == "false" and bodies[name] != drafts[name]["draft"]:
            return 0
        seen.append(name + "|" + severity + "|" + where + "|" + edited)
    return 1 if "\n".join(seen) == want else 0
'
pr_postit_want='B1|BLOCK|src/pay.ts:30-32|false
H1|HIGH|src/new-util.ts:2|false
H2|HIGH|src/order.ts:10-14|false
L1|LOW|src/order.ts:15|false
L2|LOW|src/pay.ts:31-33|false
N1|NIT|src/new-util.ts:3|false
G1|GAP|src/order.ts:10|false
G2|GAP|general|false
Q1|QUESTION|src/new-util.ts:5|false
Q4|QUESTION|general|false'
pr_report "pablo-code-review postit: a valid selection prints the plan line, one line per comment in the order of the file, the range of a line, location: general for an item that cites none, the edited mark of each and the body of the report, and no stderr" \
  "$([ "$status" -eq 0 ] && [ "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6]))" "$pr_postit_plan" "$pr_postit_out" "$pr_postit_want" "$pr_postit_work/selection.json" "$pr_postit_work/interpretation.json")" = 1 ] && [ ! -s "$pr_postit_err" ] && echo 1 || echo 0)" \
  "exit $status, output '$(cat "$pr_postit_out")', stderr '$(cat "$pr_postit_err")'"

# The preflight of the dry run: a comment whose lines sit in no hunk of the round diff is refused with its id, before any
# plan, and gh is never called. Q2 and Q3 of the fixture cite files the diff does not touch.
: > "$pr_postit_calls"
out="$(env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_postit_work" --selection "$pr_postit_work/selection-full.json" 2> "$pr_c_root/postit-offdiff.err")"
status=$?
pr_report "pablo-code-review postit: a comment on a file the diff does not touch is exit 1 with one sorted line per comment naming its id and path, no plan, and gh never called" \
  "$([ "$status" -eq 1 ] && [ -z "$out" ] && [ "$(cat "$pr_c_root/postit-offdiff.err")" = "code-review: $pr_postit_work/selection-full.json: comments[10].start: Q3 is not on a changed line of tests/checkout.spec.ts
code-review: $pr_postit_work/selection-full.json: comments[9].start: Q2 is not on a changed line of src/other.ts" ] && [ ! -s "$pr_postit_calls" ] && echo 1 || echo 0)" \
  "exit $status, stdout '$out', stderr '$(cat "$pr_c_root/postit-offdiff.err")', gh calls '$(cat "$pr_postit_calls" 2>/dev/null)'"
cp -R "$pr_postit_work" "$pr_c_root/postit-offhunk"
python3 - "$pr_c_root/postit-offhunk/diff.patch" <<'PY'
import sys
text = open(sys.argv[1]).read()
assert "+27,9 @@" in text
open(sys.argv[1], "w").write(text.replace("+27,9 @@", "+50,9 @@"))
PY
pr_write_selection "$pr_c_root/postit-offhunk-sel.json" 'doc["comments"] = doc["comments"][:1]'
out="$(env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_c_root/postit-offhunk" --selection "$pr_c_root/postit-offhunk-sel.json" 2> "$pr_c_root/postit-offhunk.err")"
status=$?
pr_report "pablo-code-review postit: a range that sits outside every hunk of the diff of the round is exit 1 with the line naming B1 and src/pay.ts, no plan, and gh never called" \
  "$([ "$status" -eq 1 ] && [ -z "$out" ] && [ "$(cat "$pr_c_root/postit-offhunk.err")" = "code-review: $pr_c_root/postit-offhunk-sel.json: comments[0].start: B1 is not on a changed line of src/pay.ts" ] && [ ! -s "$pr_postit_calls" ] && echo 1 || echo 0)" \
  "exit $status, stdout '$out', stderr '$(cat "$pr_c_root/postit-offhunk.err")', gh calls '$(cat "$pr_postit_calls" 2>/dev/null)'"

# A body the user rewrote goes out as written, whatever the report holds, and a comment the user left alone keeps the
# draft of the report; both follow the order of the selection file, not the order of the report.
pr_write_selection "$pr_c_root/postit-edited.json" 'kept = {entry["id"]: entry for entry in doc["comments"]}
kept["H1"]["edited"] = True
kept["H1"]["draft"] = "Could we assert the rounding on a value with three decimals?"
doc["comments"] = [kept["H1"], kept["B1"]]'
pr_postit_edited_out="$pr_c_root/postit-edited.out"
pr_postit_edited_err="$pr_c_root/postit-edited.err"
env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_postit_work" --selection "$pr_c_root/postit-edited.json" \
  > "$pr_postit_edited_out" 2> "$pr_postit_edited_err"
status=$?
pr_postit_edited_want='H1|HIGH|src/new-util.ts:2|true
B1|BLOCK|src/pay.ts:30-32|false'
pr_report "pablo-code-review postit: an edited comment prints edited: true and the body the user wrote, an unedited one prints edited: false and the draft of the report, and the plan follows the order of the file" \
  "$([ "$status" -eq 0 ] && [ "$(pr_py "exec(sys.argv[2]); print(check(sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6]))" "$pr_postit_plan" "$pr_postit_edited_out" "$pr_postit_edited_want" "$pr_c_root/postit-edited.json" "$pr_postit_work/interpretation.json")" = 1 ] && [ ! -s "$pr_postit_edited_err" ] && echo 1 || echo 0)" \
  "exit $status, output '$(cat "$pr_postit_edited_out" 2>/dev/null)', stderr '$(cat "$pr_postit_edited_err" 2>/dev/null)'"
pr_report "pablo-code-review postit: the command leaves the work dir as it found it and never calls gh" \
  "$([ "$status" -eq 0 ] && [ "$(pr_digest "$pr_postit_work")" = "$pr_postit_before" ] && [ ! -s "$pr_postit_calls" ] && echo 1 || echo 0)" \
  "gh calls '$(cat "$pr_postit_calls" 2>/dev/null)', work dir changed: $(pr_digest "$pr_postit_work") vs $pr_postit_before"

# The composed review: the plan line names the event, the last line counts the inline and the general comments and carries
# the body that goes out, the general comments after the text of the user.
pr_postit_head='code-review: postit plan; target: https://git.example.test/acme/widget/pull/12; round: 1; head_sha: 0123456789abcdef0123456789abcdef01234567'
pr_postit_check_review='
lines = open(sys.argv[2]).read().split("\n")
body = "**G2 \u00b7 GAP**\nCould the rounding helper get a test for a value with more than two decimals?\n\n**Q4 \u00b7 QUESTION**\nIs a negative total an accepted refund flow here?"
last = "code-review: postit review; event: COMMENT; inline: 8; general: 2; body: " + json.dumps(body, ensure_ascii=False)
print(1 if len(lines) == 13 and lines[0] == sys.argv[3] + "; event: COMMENT; comments: 10" and lines[11] == last and lines[12] == "" else 0)
'
pr_report "pablo-code-review postit: the plan line names the event and 10 comments, the last line counts 8 inline and 2 general comments and carries the review body with the two general comments, and no stderr" \
  "$([ "$(pr_py "$pr_postit_check_review" "$pr_postit_out" "$pr_postit_head")" = 1 ] && [ ! -s "$pr_postit_err" ] && echo 1 || echo 0)" \
  "output '$(cat "$pr_postit_out" 2>/dev/null)'"
pr_write_selection "$pr_c_root/postit-approve.json" 'doc["event"] = "APPROVE"; doc["body"] = "Ship it."; doc["comments"] = []'
env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_postit_work" --selection "$pr_c_root/postit-approve.json" \
  > "$pr_c_root/postit-approve.out" 2> "$pr_c_root/postit-approve.err"
status=$?
pr_report "pablo-code-review postit: an APPROVE with no comment and the body Ship it. prints event: APPROVE, comments: 0 and a review line with inline 0, general 0 and the body" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/postit-approve.out")" = "$pr_postit_head; event: APPROVE; comments: 0
code-review: postit review; event: APPROVE; inline: 0; general: 0; body: \"Ship it.\"" ] && [ ! -s "$pr_c_root/postit-approve.err" ] && echo 1 || echo 0)" \
  "exit $status, output '$(cat "$pr_c_root/postit-approve.out" 2>/dev/null)', stderr '$(cat "$pr_c_root/postit-approve.err" 2>/dev/null)'"

pr_write_selection "$pr_c_root/postit-bad.json" 'doc["comments"][1]["severity"] = "LOW"; doc["comments"][1]["draft"] += "."'
out="$(python3 "$code_review" postit "$pr_postit_work" --selection "$pr_c_root/postit-bad.json" 2> "$pr_c_root/postit-bad.err")"
status=$?
pr_report "pablo-code-review postit: a selection that breaks the contract is exit 1 with one line per violation, naming the file the command received, and no plan" \
  "$([ "$status" -eq 1 ] && [ -z "$out" ] && [ "$(cat "$pr_c_root/postit-bad.err")" = "$(printf '%s\n%s' "code-review: $pr_c_root/postit-bad.json: comments[1].draft: must be the draft interpretation.json holds" "code-review: $pr_c_root/postit-bad.json: comments[1].severity: must be \"HIGH\"")" ] && echo 1 || echo 0)" \
  "exit $status, stdout '$out', stderr '$(cat "$pr_c_root/postit-bad.err")'"

# An edited body of white space is no body: the selection the page would hand over is refused, and the command writes
# nothing, posts nothing and leaves gh alone.
pr_write_selection "$pr_c_root/postit-blank.json" 'doc["comments"][0]["edited"] = True; doc["comments"][0]["draft"] = " \n\t"'
pr_postit_blank_before="$(pr_digest "$pr_postit_work")"
out="$(env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_postit_work" --selection "$pr_c_root/postit-blank.json" 2> "$pr_c_root/postit-blank.err")"
status=$?
pr_report "pablo-code-review postit: a selection whose edited body is white space produces no plan, exit 1 with the line of the rule, and leaves the work dir and gh alone" \
  "$([ "$status" -eq 1 ] && [ -z "$out" ] && [ "$(cat "$pr_c_root/postit-blank.err")" = "code-review: $pr_c_root/postit-blank.json: comments[0].draft: must be a non-empty string when edited is true" ] && [ "$(pr_digest "$pr_postit_work")" = "$pr_postit_blank_before" ] && [ ! -s "$pr_postit_calls" ] && echo 1 || echo 0)" \
  "exit $status, stdout '$out', stderr '$(cat "$pr_c_root/postit-blank.err")', gh calls '$(cat "$pr_postit_calls" 2>/dev/null)'"

# An interpretation.json that breaks its contract is refused with the line of the rule it breaks, never as a traceback:
# the postit step reads the judgment the same way render does.
cp -R "$pr_postit_work" "$pr_c_root/postit-no-draft"
python3 - "$pr_c_root/postit-no-draft/interpretation.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
del doc["items"]["H1"]["draft"]
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
out="$(python3 "$code_review" postit "$pr_c_root/postit-no-draft" --selection "$pr_postit_work/selection.json" 2>&1)"
status=$?
pr_report "pablo-code-review postit: an interpretation.json item without its draft is exit 1 with the missing key and no traceback" \
  "$([ "$status" -eq 1 ] && [ "$out" = 'code-review: interpretation.json: items.H1: missing key "draft"' ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

# The per-item decision is the same rule here: an item with candidates and no decision is refused with the line render gives.
cp -R "$pr_postit_work" "$pr_c_root/postit-undecided"
python3 - "$pr_c_root/postit-undecided/interpretation.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["items"]["G1"]["no_match_reason"] = None
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
out="$(python3 "$code_review" postit "$pr_c_root/postit-undecided" --selection "$pr_postit_work/selection.json" 2>&1)"
status=$?
pr_report "pablo-code-review postit: an item with candidates and no decision is exit 1 with the decision line" \
  "$([ "$status" -eq 1 ] && [ "$out" = 'code-review: interpretation.json: items.G1.no_match_reason: must be a single non-empty line when existing_comment is null and the item has 6 candidate comments' ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

# An item whose draft is null is postable only with a body the user typed: the shared rule refuses the comment left
# unedited, and plans the typed one as edited. The round is the postit one with the draft of L1 cleared.
cp -R "$pr_postit_work" "$pr_c_root/postit-null-draft"
python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_c_root/postit-null-draft" <<'PY'
import json, sys
scripts, base = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
path = base + "/interpretation.json"
interpretation = json.load(open(path))
interpretation["items"]["L1"]["draft"] = None
json.dump(interpretation, open(path, "w"), indent=2)
manifest = json.load(open(base + "/manifest.json"))
items_doc = json.load(open(base + "/items.json"))
doc = review_render.postit_payload(manifest, items_doc, interpretation)
doc["comments"] = [c for c in doc["comments"] if c["id"] == "L1"]
json.dump(doc, open(base + "/selection-unedited.json", "w"), indent=2)
doc["comments"][0]["edited"] = True
doc["comments"][0]["draft"] = "Could we bound it?"
json.dump(doc, open(base + "/selection-typed.json", "w"), indent=2)
PY
: > "$pr_postit_calls"
out="$(env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_c_root/postit-null-draft" --selection "$pr_c_root/postit-null-draft/selection-unedited.json" 2> "$pr_c_root/postit-null.err")"
status=$?
pr_report "pablo-code-review postit: an unedited comment of an item with no draft is exit 1 with the line naming the id, no plan, and gh never called" \
  "$([ "$status" -eq 1 ] && [ -z "$out" ] && [ "$(cat "$pr_c_root/postit-null.err")" = "code-review: $pr_c_root/postit-null-draft/selection-unedited.json: comments[0].draft: L1 has no draft: the body must be a non-empty string" ] && [ ! -s "$pr_postit_calls" ] && echo 1 || echo 0)" \
  "exit $status, stdout '$out', stderr '$(cat "$pr_c_root/postit-null.err")', gh calls '$(cat "$pr_postit_calls" 2>/dev/null)'"
out="$(env PATH="$pr_postit_bin:$PATH" python3 "$code_review" postit "$pr_c_root/postit-null-draft" --selection "$pr_c_root/postit-null-draft/selection-typed.json" 2>&1)"
status=$?
pr_report "pablo-code-review postit: a typed body for an item with no draft is planned as edited with that body" \
  "$([ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -Fxq 'code-review: postit L1; severity: LOW; location: src/order.ts:15; edited: true; body: "Could we bound it?"' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

cp -R "$pr_postit_work" "$pr_c_root/postit-range"
python3 - "$pr_c_root/postit-range/manifest.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["target"]["kind"] = "range"
json.dump(doc, open(sys.argv[1], "w"), indent=2, sort_keys=True)
PY
out="$(python3 "$code_review" postit "$pr_c_root/postit-range" --selection "$pr_c_root/absent.json" 2>&1)"
status=$?
pr_report "pablo-code-review postit: a target that is not a pull request is exit 2, before the selection is read" \
  "$([ "$status" -eq 2 ] && [ "$out" = 'code-review: postit requires a pull request target' ] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

out="$(python3 "$code_review" postit "$pr_postit_work" 2>&1)"
status=$?
pr_report "pablo-code-review postit: a call without --selection is exit 2" \
  "$([ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q 'the following arguments are required: --selection' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

out="$(python3 "$code_review" postit "$pr_postit_work" --selection "$pr_c_root/absent.json" 2>&1)"
status=$?
pr_report "pablo-code-review postit: a selection file that is not there is exit 2" \
  "$([ "$status" -eq 2 ] && [[ "$out" == "code-review: cannot read $pr_c_root/absent.json: "* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_report "pablo-code-review postit: the command is a subcommand of the module and the usage block names it" \
  "$(python3 "$code_review" --help 2>&1 | grep -q '^    postit ' ; [ $? -eq 0 ] && grep -q 'code_review.py postit <work> --selection FILE' "$code_review" && echo 1 || echo 0)" \
  "help '$(python3 "$code_review" --help 2>&1 | head -12 | tr '\n' '|')'"

pr_report "pablo-code-review serve: the command is a subcommand of the module and the usage block names it" \
  "$(python3 "$code_review" --help 2>&1 | grep -q '^    serve ' ; [ $? -eq 0 ] && grep -q 'code_review.py serve <work> \[--timeout SECONDS\]' "$code_review" && echo 1 || echo 0)" \
  "help '$(python3 "$code_review" --help 2>&1 | head -12 | tr '\n' '|')'"

# The wiring: the page takes the payload of the round and the reasons of the boxes it left out, and the render step computes
# both and hands them over.
pr_postit_page_check='sys.path.insert(0, sys.argv[2]); import review_render; text = open(sys.argv[3]).read(); bare = review_render.render_html(text); page = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {"B1": "x"}); empty = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {}); off = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {}, ["Q2", "Q3"]); none = review_render.render_html(text, {"comments": []}, {"H2": "jdoe"}, {}, []); kw = review_render.render_html(text, {"comments": []}, offdiff=["Q2"]); print(1 if off.count("<script") == bare.count("<script") + 4 and "id=\"postit-offdiff\">\"[\\\"Q2\\\",\\\"Q3\\\"]\"</script>" in off and off.index("id=\"postit-suggestions\"") < off.index("id=\"postit-offdiff\"") and none == empty and "id=\"postit-offdiff\"" not in page and "id=\"postit-offdiff\"" in kw and "id=\"postit-offdiff\"" not in review_render.render_html(text, None, None, None, ["Q2"]) and page != bare and page.count("<script") == bare.count("<script") + 3 and page.count("id=\"postit\"") == 1 and "id=\"postit\"" not in bare and page.count("id=\"postit-raised\"") == 1 and "id=\"postit-raised\"" not in bare and page.count("id=\"postit-suggestions\"") == 1 and "id=\"postit-suggestions\"" not in bare and page.index("id=\"postit-raised\"") < page.index("id=\"postit-suggestions\"") and "id=\"postit-suggestions\">\"{\\\"B1\\\":\\\"x\\\"}\"</script>" in page and "id=\"postit-suggestions\">\"{}\"</script>" in empty and "postit-blocked" not in page else 0)'
pr_postit_page="$(pr_py "$pr_postit_page_check" "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_golden")"
pr_report "pablo-code-review postit: the page takes the payload of the round and the logins of the items already raised, and render computes both and passes them on" \
  "$([ "$pr_postit_page" = 1 ] && grep -q 'review_render.postit_payload(manifest, items_doc, interpretation)' "$code_review" && grep -qF 'review_render.raised_by(manifest, items_doc, interpretation, comments)' "$code_review" && ! grep -q 'postit_blocked' "$code_review" && grep -qF 'review_render.postit_suggestions(manifest, items_doc, interpretation)' "$code_review" && grep -qF 'review_render.render_html(everything, postit, raised, suggestions, offdiff)' "$code_review" && grep -qF 'offdiff = off_diff_ids(' "$code_review" && echo 1 || echo 0)" \
  "the page took the payload: '$pr_postit_page', render passes them: $(grep -c 'render_html(everything, postit, raised, suggestions)' "$code_review")"

# pablo-code-review post: the one review a selection turns into and the posting through the fake gh, nothing else.
pr_post_log="$pr_c_root/post-gh.log"
pr_post_in="$pr_c_root/post-gh-input.log"
pr_post_flag="$pr_c_root/post-gh-flag"
pr_post_out="$(env FAKE_GH_INPUT_LOG="$pr_post_in" python3 - \
  "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_postit_work" "$pr_post_in" "$pr_post_log" "$FIX/pablo-code-review/gh/bin/gh" "$pr_post_flag" <<'PY' 2>&1
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
scripts, work, input_log, call_log, real_gh, flag = sys.argv[1:]
sys.path.insert(0, scripts)
import code_review, review_render

work = Path(work)
manifest = json.loads((work / "manifest.json").read_text())
items_doc = json.loads((work / "items.json").read_text())
interpretation = json.loads((work / "interpretation.json").read_text())
target, head = manifest["target"], manifest["head_sha"]
payload = review_render.postit_payload(manifest, items_doc, interpretation)
by_id = {c["id"]: c for c in payload["comments"]}
spool = Path(tempfile.mkdtemp())
recorder = spool / "gh"
def install(script):
    recorder.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "' + call_log + '"\n' + script)
    recorder.chmod(0o755)
def passthrough():
    install('exec "' + real_gh + '" "$@"\n')
passthrough()
os.environ["PATH"] = f"{spool}:{os.environ['PATH']}"
def reset():
    for name in (input_log, call_log):
        Path(name).write_text("")
    for key in ("FAKE_GH_FAIL", "FAKE_GH_FAIL_REVIEW"):
        os.environ.pop(key, None)
    if os.path.exists(flag):
        os.unlink(flag)
    passthrough()
def calls():
    return [line for line in Path(call_log).read_text().splitlines() if line]
def sent():
    return [json.loads(chunk) for chunk in Path(input_log).read_text().split("\n---\n") if chunk.strip()]
def body(ids, edit=None, **top):
    doc = {**payload, "comments": [json.loads(json.dumps(by_id[i])) for i in ids], **top}
    for comment in doc["comments"]:
        comment["draft"] = comment["draft"] or "typed"
        if edit:
            edit(comment)
    return json.dumps(doc).encode()
def comment(**fields):
    return {"id": "X", "severity": "LOW", "draft": "Why?", "edited": False, "path": None, "start": None, "end": None, **fields}
def result(name, ok, detail=""):
    print(f"{name}\t{1 if ok else 0}\t{detail!r}")
G2, Q4, B1 = by_id["G2"]["draft"], by_id["Q4"]["draft"], by_id["B1"]["draft"]
review_args = ["api", "--hostname", "git.example.test", "--method", "POST", "repos/acme/widget/pulls/12/reviews", "--input", "-"]
url = "https://git.example.test/acme/widget/pull/12#pullrequestreview-5101"
placed_b1 = {"id": "B1", "location": "src/pay.ts:30-32"}
placed_g2 = {"id": "G2", "location": "general"}
want_b1 = {"path": "src/pay.ts", "line": 32, "side": "RIGHT", "start_line": 30, "start_side": "RIGHT", "body": B1}

one = code_review.review_comment(comment(path="src/new-util.ts", start=2))
result("one line", one == {"path": "src/new-util.ts", "line": 2, "side": "RIGHT", "body": "Why?"} and "commit_id" not in one, f"{one}")
rng = code_review.review_comment(comment(path="src/pay.ts", start=30, end=32))
result("range", rng == {"path": "src/pay.ts", "start_line": 30, "start_side": "RIGHT", "line": 32, "side": "RIGHT", "body": "Why?"}, f"{rng}")
result("review body", code_review.review_body("", [comment(id="G2", severity="GAP", draft=G2)]) == "**G2 \u00b7 GAP**\n" + G2
       and code_review.review_body("Thanks.", [comment(id="G2", severity="GAP", draft=G2), comment(id="Q4", severity="QUESTION", draft=Q4)])
       == "Thanks.\n\n**G2 \u00b7 GAP**\n" + G2 + "\n\n**Q4 \u00b7 QUESTION**\n" + Q4
       and code_review.review_body("  ", []) == "" and code_review.review_body("Thanks.", []) == "Thanks.", "")
result("placements", code_review.placements([by_id["B1"], by_id["G2"]]) == [placed_b1, placed_g2], "")
for gone in ("comment_request", "post_selection"):
    result("removed " + gone, not hasattr(code_review, gone), "")

doc = json.loads(body(["B1", "G2"]))
args, request = code_review.review_request(target, head, doc)
want_request = {"commit_id": head, "event": "COMMENT", "body": "**G2 \u00b7 GAP**\n" + G2, "comments": [want_b1]}
result("review request", args == review_args and request == want_request, f"{args} {request}")

reset()
status, answer = code_review.submit_selection(work, body(["B1", "G2"]))
want_answer = {"status": "posted", "review": {"event": "COMMENT", "id": 5101, "url": url, "comments": [placed_b1, placed_g2]}}
result("posts", status == 200 and answer == want_answer and len(calls()) == 1 and calls()[0].endswith("pulls/12/reviews --input -")
       and sent() == [want_request], f"{status} {answer} {calls()} {sent()}")

reset()
status, answer = code_review.submit_selection(work, body([], event="APPROVE", body=""))
result("approve", status == 200 and answer == {"status": "posted", "review": {"event": "APPROVE", "id": 5101, "url": url, "comments": []}}
       and len(calls()) == 1 and sent() == [{"commit_id": head, "event": "APPROVE", "body": "", "comments": []}], f"{status} {answer} {sent()}")

reset()
status, answer = code_review.submit_selection(work, body([], event="REQUEST_CHANGES", body=""))
line = "selection: body: a REQUEST_CHANGES review needs a review body or a general comment"
broken = json.loads(body(["B1"]))
broken["head_sha"] = "0" * 40
broken["comments"][0]["edited"] = True
broken["comments"][0]["draft"] = ""
status2, answer2 = code_review.submit_selection(work, json.dumps(broken).encode())
lines = answer2.get("problems", [])
result("rejected", status == 422 and answer == {"status": "rejected", "problems": [line]} and status2 == 422
       and answer2["status"] == "rejected" and len(lines) == 2 and lines == sorted(lines) and calls() == [], f"{status} {answer} {status2} {answer2}")

reset()
Path(flag).write_text("gh: Can not approve your own pull request (HTTP 422)\nsecond line\n")
os.environ["FAKE_GH_FAIL_REVIEW"] = flag
status, answer = code_review.submit_selection(work, body(["B1"], event="APPROVE"))
want_failed = {"status": "failed", "attempt": {"event": "APPROVE", "comments": [placed_b1],
                                                "error": "gh: Can not approve your own pull request (HTTP 422)"}}
result("failed", status == 502 and answer == want_failed and len(calls()) == 1 and len(sent()) == 1, f"{status} {answer} {calls()}")

reset()
install('cat > /dev/null\nprintf "gh: Can not approve your own pull request (HTTP 422)\\nsecond line\\n" >&2\nexit 1\n')
status, answer = code_review.submit_selection(work, body(["B1"], event="APPROVE"))
result("failing recorder", status == 502 and answer == want_failed and len(calls()) == 1, f"{status} {answer} {calls()}")

reset()
os.environ["FAKE_GH_FAIL"] = "1"
status, answer = code_review.submit_selection(work, body(["B1", "G2"]))
result("simulated failure", status == 502 and answer == {"status": "failed", "attempt": {"event": "COMMENT", "comments": [placed_b1, placed_g2],
       "error": "fake gh: simulated failure"}} and len(calls()) == 1, f"{status} {answer}")

for name, said in (("odd answers {}", "{}"), ("odd answers text", "not json at all")):
    reset()
    install('cat > /dev/null\necho "' + said + '"\n')
    status, answer = code_review.submit_selection(work, body(["B1", "G2"]))
    result(name, status == 200 and answer == {"status": "posted", "review": {"event": "COMMENT", "id": None, "url": None,
           "comments": [placed_b1, placed_g2]}} and len(calls()) == 1, f"{status} {answer} {calls()}")

reset()
hostile = "@notes.txt {owner} --method DELETE"
def hostile_edit(c):
    if c["id"] == "G2":
        c["edited"], c["draft"] = True, hostile
status, answer = code_review.submit_selection(work, body(["G2"], hostile_edit))
result("hostile", status == 200 and sent() == [{"commit_id": head, "event": "COMMENT", "body": "**G2 \u00b7 GAP**\n" + hostile, "comments": []}]
       and not any("@notes.txt" in line for line in calls()), f"{answer} {sent()} {calls()}")

reset()
status, answer = code_review.submit_selection(work, b'{"schema":1,"schema":2}')
_, expected = review_render.parse_selection('{"schema":1,"schema":2}', "selection")
result("unreadable", status == 422 and expected and answer["problems"] == sorted(expected) and calls() == [], f"{status} {answer}")

reset()
status, answer = code_review.submit_selection(work, b"\xff")
problems = answer.get("problems", [])
result("not utf8", status == 422 and answer.get("status") == "rejected" and len(problems) == 1
       and "not UTF-8" in problems[0] and calls() == [], f"{status} {answer}")

reset()
old = json.loads(body(["B1"]))
del old["event"], old["body"]
old["schema"] = "pablo-code-review/postit/v2"
status, answer = code_review.submit_selection(work, json.dumps(old).encode())
result("old schema", status == 422 and answer.get("status") == "rejected" and len(answer.get("problems", [])) >= 1 and calls() == [], f"{status} {answer}")
def alt_work(name, hunks):
    """A copy of the round whose diff keeps every file but src/pay.ts, which the given text replaces."""
    dest = spool / name
    shutil.copytree(work, dest)
    diff = dest / manifest["diff"]
    diff.write_text(diff.read_text().split("diff --git a/src/pay.ts")[0] + hunks)
    return dest
PAY = "diff --git a/src/pay.ts b/src/pay.ts\n--- a/src/pay.ts\n+++ b/src/pay.ts\n"
def hunk(start, count):
    return f"@@ -1,2 +{start},{count} @@\n"
off_b1 = ["selection: comments[0].start: B1 is not on a changed line of src/pay.ts"]
def refused(path, ids, lines):
    reset()
    status, answer = code_review.submit_selection(path, body(ids))
    return status == 422 and answer == {"status": "rejected", "problems": lines} and calls() == [], f"{status} {answer} {calls()}"

reset()
real_ids = [c["id"] for c in payload["comments"]]
inside = [i for i in real_ids if i not in ("Q2", "Q3")]
status, answer = code_review.submit_selection(work, body(inside))
result("preflight inside", status == 200 and len(calls()) == 1 and len(sent()[0]["comments"]) == 8, f"{status} {answer} {calls()}")
ok, detail = refused(work, real_ids, sorted(["selection: comments[9].start: Q2 is not on a changed line of src/other.ts",
                                              "selection: comments[10].start: Q3 is not on a changed line of tests/checkout.spec.ts"]))
result("preflight untouched files", ok, detail)
ok, detail = refused(alt_work("far", PAY + hunk(50, 9)), ["B1"], off_b1)
result("preflight outside hunk", ok, detail)
ok, detail = refused(alt_work("end-short", PAY + hunk(27, 5)), ["B1"], off_b1)
ok2, detail2 = refused(alt_work("start-late", PAY + hunk(31, 9)), ["B1"], off_b1)
result("preflight range edges refused", ok and ok2, detail + detail2)
reset()
status, answer = code_review.submit_selection(alt_work("end-exact", PAY + hunk(27, 6)), body(["B1"]))
status2, answer2 = code_review.submit_selection(alt_work("start-exact", PAY + hunk(30, 3)), body(["B1"]))
result("preflight range edges accepted", status == 200 and status2 == 200 and len(calls()) == 2, f"{status} {answer} {status2} {answer2}")
ok, detail = refused(alt_work("straddle", PAY + hunk(27, 4) + hunk(31, 5)), ["B1"], off_b1)
result("preflight range split across two hunks", ok, detail)
other = "diff --git a/src/other-file.ts b/src/other-file.ts\n--- a/src/other-file.ts\n+++ b/src/other-file.ts\n"
ok, detail = refused(alt_work("wrong-file", other + hunk(1, 90)), ["B1"], off_b1)
result("preflight other file hunk", ok, detail)
deleted = "diff --git a/src/pay.ts b/src/pay.ts\ndeleted file mode 100644\n--- a/src/pay.ts\n+++ /dev/null\n@@ -27,9 +0,0 @@\n"
ok, detail = refused(alt_work("deleted", deleted), ["B1"], off_b1)
result("preflight deleted file", ok, detail)
ok, detail = refused(alt_work("two", PAY + hunk(50, 9)), ["B1", "H1", "L2"],
                     sorted(["selection: comments[0].start: B1 is not on a changed line of src/pay.ts",
                             "selection: comments[2].start: L2 is not on a changed line of src/pay.ts"]))
result("preflight names every comment", ok, detail)
reset()
status, answer = code_review.submit_selection(alt_work("general", PAY + hunk(50, 9)), body(["G2", "Q4"], event="APPROVE"))
result("preflight leaves general comments alone", status == 200 and len(calls()) == 1, f"{status} {answer}")
reset()
status, answer = code_review.submit_selection(work, body(["G2"], event="COMMENT"))
result("preflight keeps empty body COMMENT", status == 200 and len(calls()) == 1, f"{status} {answer}")
reset()
status, answer = code_review.submit_selection(alt_work("empty", PAY + hunk(50, 9)), body([], event="APPROVE", body=""))
result("preflight on an empty selection", status == 200 and len(calls()) == 1, f"{status} {answer}")
payload_all = review_render.postit_payload(manifest, items_doc, interpretation)
result("twelve items", [c["id"] for c in payload_all["comments"]] == real_ids and len(real_ids) == 12, "")
patch = code_review.read_patch(code_review.manifest_diff(work, manifest))
result("off diff ids", code_review.off_diff_ids(payload_all, patch) == ["Q2", "Q3"], f"{code_review.off_diff_ids(payload_all, patch)}")
shutil.rmtree(spool)
PY
)"
pr_post_check() {
  local name="$1" label="$2" line
  line="$(printf '%s\n' "$pr_post_out" | grep -F "$name$(printf '\t')" | head -1)"
  pr_report "pablo-code-review post: $label" \
    "$([ "$(printf '%s' "$line" | cut -f2)" = 1 ] && echo 1 || echo 0)" \
    "driver output '$pr_post_out'"
}
pr_post_check "one line" "a one-line comment is an inline review comment with path, line, side RIGHT and its body, and no commit_id of its own"
pr_post_check "range" "a range comment adds start_line and start_side and ends at line"
pr_post_check "review body" "the review body is the text of the user then each general comment under its id and severity heading, parts joined by a blank line, and blank text adds nothing"
pr_post_check "placements" "the placements name each comment by id and location, general for one with no line"
pr_post_check "removed comment_request" "comment_request is gone: a review is the only request"
pr_post_check "removed post_selection" "post_selection is gone: a review is the only request"
pr_post_check "review request" "a review request is one gh api POST to pulls/<n>/reviews with the json on stdin: commit_id, event, the body with the general comment, and only the inline comments"
pr_post_check "posts" "an accepted selection posts one review in one call and answers the event, id, url and the placement of each comment"
pr_post_check "approve" "an APPROVE with no comment posts one review with an empty body and no comments"
pr_post_check "rejected" "a selection with problems is a 422 with every sorted line, and gh is never called"
pr_post_check "failed" "a gh that refuses the review is a 502 with the first stderr line, the event and the placements, and one call"
pr_post_check "failing recorder" "a recorder gh that fails with two stderr lines is a 502 with the first line only, and one call"
pr_post_check "simulated failure" "a gh that fails every call is a 502 with its message, and one call"
pr_post_check "odd answers {}" "an answer of {} from a gh that exits 0 is posted with id and url null, and never retried"
pr_post_check "odd answers text" "an answer that is not JSON from a gh that exits 0 is posted with id and url null, and never retried"
pr_post_check "hostile" "a body that looks like gh arguments reaches gh on stdin byte for byte and in no argument"
pr_post_check "unreadable" "a selection with a repeated key is a 422 with the parse line and gh is never called"
pr_post_check "not utf8" "a selection that is not UTF-8 is a 422 with one not-UTF-8 line and gh is never called"
pr_post_check "preflight inside" "a selection of every fixture item whose lines sit in a hunk is posted in one call with its eight inline comments"
pr_post_check "preflight untouched files" "a selection with the two fixture items citing files the diff does not touch is a 422 naming each id and path, sorted, and gh is never called"
pr_post_check "preflight outside hunk" "an inline comment outside every hunk of its file is a 422 naming the comment, with no gh call"
pr_post_check "preflight range edges refused" "a range that ends one line past the hunk or starts one line after it is refused"
pr_post_check "preflight range edges accepted" "a range that fits the hunk exactly at either edge is accepted"
pr_post_check "preflight range split across two hunks" "a range that straddles two hunks is refused: both ends must sit in one range"
pr_post_check "preflight other file hunk" "a hunk of another file never covers the comment, whatever its lines"
pr_post_check "preflight deleted file" "a file the diff deletes has no right side and the comment on it is refused"
pr_post_check "preflight names every comment" "every refused comment gets its own sorted line, and an accepted one gets none"
pr_post_check "preflight leaves general comments alone" "a general comment has no line to check and is posted whatever the diff holds"
pr_post_check "preflight keeps empty body COMMENT" "the preflight changes nothing about a COMMENT with comments and an empty body"
pr_post_check "preflight on an empty selection" "a review with no inline comment never reads a line"
pr_post_check "twelve items" "the payload of the fixture round holds the twelve items the validator still accepts as eligible"
pr_post_check "off diff ids" "the off-diff ids of the fixture payload are Q2 and Q3, in report order"
pr_post_check "old schema" "a v2 selection with no event or body is a 422 and gh is never called"

# pablo-code-review serve: the loopback server behind `serve`. The guard is checked through its module, the rest through
# the command, a live server and the fake gh and open; no browser opens and no real gh runs.
pr_loop="$(python3 -c 'import ipaddress, socket; print(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))')"
pr_serve_client="$FIX/pablo-code-review/serve-client.py"
pr_serve_bin="$pr_c_root/serve-bin"
mkdir -p "$pr_serve_bin"
cp "$pr_postit_bin/gh" "$pr_serve_bin/gh"
ln -s "$FIX/pablo-code-review/open/bin/open" "$pr_serve_bin/open"
pr_serve_pids=()
# pr_serve_alive <pid>: true while the process runs; a zombie is not running.
pr_serve_alive() {
  local state
  state="$(ps -o stat= -p "$1" 2>/dev/null | tr -d ' ')"
  [ -n "$state" ] && [ "${state#Z}" = "$state" ]
}
# pr_serve_kill <pid>: ends a server this suite started, and only when the process is still one of ours.
pr_serve_kill() {
  if pr_serve_alive "$1" && ps -o command= -p "$1" 2>/dev/null | grep -q 'code_review.py serve'; then
    kill "$1" 2>/dev/null
  fi
}
pr_serve_cleanup() {
  local pid
  for pid in "${pr_serve_pids[@]}"; do pr_serve_kill "$pid"; done
}
trap pr_serve_cleanup EXIT
trap 'pr_serve_cleanup; exit 130' INT TERM
# pr_serve_gone <pid>: waits at most 5 seconds for the process to end; true when it did.
pr_serve_gone() {
  local waited=0
  while pr_serve_alive "$1"; do
    [ "$waited" -ge 50 ] && return 1
    sleep 0.1
    waited=$((waited + 1))
  done
  return 0
}
# pr_serve_fresh <name>: a copy of the round with its page, in its own out-dir; prints the out-dir. The draft of L1 is cleared.
pr_serve_base="$pr_c_root/serve-base"
mkdir -p "$pr_serve_base"
cp -R "$pr_postit_work" "$pr_serve_base/work"
python3 - "$pr_serve_base/work/interpretation.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["items"]["L1"]["draft"] = None
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
python3 "$code_review" render "$pr_serve_base/work" > /dev/null 2>&1
pr_serve_fresh() {
  cp -R "$pr_serve_base" "$pr_c_root/serve-$1"
  echo "$pr_c_root/serve-$1"
}
# pr_serve_run <out-dir> <serve args>...: runs serve under the stubs with ten seconds to return, pipes captured; leaves the
# status, stdout, stderr and pid in pr_s_status, pr_s_out, pr_s_err and pr_s_pid. pr_s_env holds extra VAR=value words.
pr_s_env=""
pr_serve_run() {
  local dir="$1"
  shift
  : > "$dir/open.log"
  env PATH="$pr_serve_bin:$PATH" FAKE_OPEN_LOG="$dir/open.log" $pr_s_env python3 - "$dir" "$code_review" "$@" <<'PY'
import subprocess, sys
base, script, *rest = sys.argv[1:]
try:
    done = subprocess.run([sys.executable, script, "serve", *rest], capture_output=True, timeout=10)
except subprocess.TimeoutExpired:
    open(base + "/serve.status", "w").write("timeout\n")
    sys.exit(0)
open(base + "/serve.status", "w").write(f"{done.returncode}\n")
open(base + "/serve.out", "wb").write(done.stdout)
open(base + "/serve.err", "wb").write(done.stderr)
PY
  pr_s_status="$(cat "$dir/serve.status")"
  pr_s_out="$(cat "$dir/serve.out" 2>/dev/null)"
  pr_s_err="$(cat "$dir/serve.err" 2>/dev/null)"
  pr_s_pid="$(printf '%s' "$pr_s_out" | sed -n 's/.*; pid \([0-9][0-9]*\);.*/\1/p')"
  if [ -n "$pr_s_pid" ]; then pr_serve_pids+=("$pr_s_pid"); fi
}
# pr_serve_body <work> <out file> <comment id>...: the payload of the round reduced to those comments, drafts filled where null.
pr_serve_body() {
  python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$@" <<'PY'
import json, sys
scripts, work, target, *ids = sys.argv[1:]
sys.path.insert(0, scripts)
import review_render
manifest = json.load(open(work + "/manifest.json"))
items_doc = json.load(open(work + "/items.json"))
interpretation = json.load(open(work + "/interpretation.json"))
doc = review_render.postit_payload(manifest, items_doc, interpretation)
doc["comments"] = [c for c in doc["comments"] if c["id"] in ids]
json.dump(doc, open(target, "w"))
PY
}
# pr_serve_call <port> <args>...: one request to the server; prints the status and the hardening headers.
pr_serve_call() {
  local port="$1"
  shift
  python3 "$pr_serve_client" "$port" "$@" 2>&1
}

pr_serve_guard_out="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import review_server
session = review_server.Session("t", 4321, Path("page.html"))
origin = f"{review_server.LOOPBACK}:{session.port}"
good = {"Host": origin, "Origin": f"http://{origin}", "X-Postit-Token": "t", "Content-Type": "application/json", "Content-Length": "10"}
def check(method, target, headers, **change):
    merged = {**headers, **change}
    return review_server.check_request(session, method, target, {k: v for k, v in merged.items() if v is not None})
def result(name, got, want):
    print(f"{name}\t{1 if got == want else 0}\t{got}")
result("get", [check("GET", "/?token=t", {}), check("GET", "/?token=x", {}), check("GET", "/", {})], [None, 403, 403])
result("post", [check("POST", "/post", good), check("POST", "/post", good, Host="localhost:4321"),
                check("POST", "/post", good, Origin="http://other.example"), check("POST", "/post", good, Origin=None),
                check("POST", "/post", good, **{"X-Postit-Token": "x"}), check("POST", "/post", good, **{"Content-Type": "text/plain"})],
       [None, 403, 403, 403, 403, 415])
result("limits", [check("POST", "/post", good, **{"Content-Length": str(review_server.MAX_BODY + 1)}), check("GET", "/x", {}),
                  check("PUT", "/post", good)], [413, 404, 405])
result("length", [check("POST", "/post", good, **{"Content-Length": str(review_server.MAX_BODY)}),
                  check("POST", "/post", good, **{"Content-Length": "\u00b2"}), check("POST", "/post", good, **{"Content-Length": "-1"}),
                  check("POST", "/post", good, **{"Content-Length": "abc"}), check("POST", "/post", good, **{"Content-Length": None})],
       [None, 413, 413, 413, None])
result("type", [check("POST", "/post", good, **{"Content-Type": "application/json; charset=utf-8"}),
                check("POST", "/post", good, **{"Content-Type": "Application/JSON"}),
                check("POST", "/post", good, **{"Content-Type": None})], [None, None, 415])
result("nohost", [check("POST", "/post", good, Host=None)], [403])
PY
)"
pr_serve_guard() {
  pr_report "pablo-code-review serve: $2" \
    "$([ "$(printf '%s\n' "$pr_serve_guard_out" | grep -F "$1$(printf '\t')" | head -1 | cut -f2)" = 1 ] && echo 1 || echo 0)" \
    "driver output '$pr_serve_guard_out'"
}
pr_serve_guard get "a page request needs the token of the session in its query: no token or another one is 403"
pr_serve_guard post "a posting needs the Host and the Origin of the server, the token header and a JSON body, else 403 or 415"
pr_serve_guard limits "a body over the limit is 413, another path 404 and another method 405"
pr_serve_guard length "a Content-Length of exactly the limit or none is served, and a superscript digit, a negative or a word is 413"
pr_serve_guard type "a JSON content type is accepted with a parameter or in any case, and an absent one is 415"
pr_serve_guard nohost "a posting with no Host header is 403"

# The life of the detached server, through run_session with a stand-in for review_server.run: what the result file says while
# the server runs, after each failed attempt, after an answer, after a timeout and after a crash. Nothing forks and nothing
# listens. The checks read the files with .get, so a missing key is a red check and never a traceback.
pr_session_out="$(python3 - "$ROOT/skills/coding/pablo-code-review/scripts" <<'PY' 2>&1
import ast, json, os, sys, tempfile
from pathlib import Path
scripts = sys.argv[1]
sys.path.insert(0, scripts)
import code_review, review_server
tmp = Path(tempfile.mkdtemp())
held = {"schema": "pablo-code-review/posted/v2", "target": "acme/widget#12", "round": 1, "head_sha": "a" * 40,
        "status": "serving", "review": None, "attempts": []}
def session(fake_run):
    path = code_review.reserve_result(tmp, held)
    original = review_server.run
    review_server.run = fake_run
    try:
        code = code_review.run_session(None, None, tmp, path, held, 1)
    finally:
        review_server.run = original
    return code, json.loads(path.read_text()), path
def result(name, ok, detail=""):
    print(f"{name}\t{1 if ok else 0}\t{detail}")
def current():
    return json.loads(sorted(tmp.glob("posted-*.json"), key=lambda p: int(p.stem.split("-")[1]))[-1].read_text())
pid = os.getpid()

# T35: the file holds the v2 shape with the pid while the server runs; the answer of a posting is merged in.
seen = {}
def watching(server, session_, submit, timeout):
    seen.update(current())
code, doc, _ = session(watching)
result("serving pid", seen.get("pid") == pid and seen.get("status") == "serving" and seen.get("review") is None
       and seen.get("attempts") == [] and seen.get("schema") == "pablo-code-review/posted/v2" and "posted" not in seen
       and "failed" not in seen, f"{seen}")
answer = {"status": "posted", "review": {"event": "COMMENT", "id": 5101, "url": "https://x.example/1",
          "comments": [{"id": "B1", "location": "src/a.ts:1-2"}, {"id": "G2", "location": "general"}]}}
code, doc, _ = session(lambda *args: answer)
result("answered", code in (None, 0) and doc == {**held, "pid": pid, **answer}, f"{code} {doc}")

# T36: a 502 is written at once, before the posting ends, and kept; the session stays serving.
first = {"event": "COMMENT", "comments": [{"id": "B1", "location": "src/a.ts:1-2"}], "error": "gh: first"}
second = {"event": "APPROVE", "comments": [], "error": "gh: second"}
replies = iter([(502, {"status": "failed", "attempt": first}), (502, {"status": "failed", "attempt": second}),
                (422, {"status": "rejected", "problems": ["selection: nope"]})])
original_submit = code_review.submit_selection
code_review.submit_selection = lambda work, body: next(replies)
steps = {}
def attempting(server, session_, submit, timeout):
    steps["r1"] = submit(b"{}")
    steps["f1"] = current()
    steps["r2"] = submit(b"{}")
    steps["f2"] = current()
    steps["r3"] = submit(b"{}")
    steps["f3"] = current()
    return None
try:
    code, doc, _ = session(attempting)
finally:
    code_review.submit_selection = original_submit
result("attempt written at once", steps.get("r1") == (502, {"status": "failed", "attempt": first})
       and steps.get("f1", {}).get("status") == "serving" and steps.get("f1", {}).get("attempts") == [first]
       and steps.get("f1", {}).get("pid") == pid and steps.get("f1", {}).get("review") is None, f"{steps}")
result("attempts accumulate", steps.get("f2", {}).get("attempts") == [first, second] and steps.get("f2", {}).get("status") == "serving", f"{steps}")
result("rejected not recorded", steps.get("r3", (None,))[0] == 422 and steps.get("f3", {}).get("attempts") == [first, second], f"{steps}")
result("expired keeps attempts", code in (None, 0) and doc.get("status") == "expired" and doc.get("attempts") == [first, second]
       and doc.get("review") is None and doc.get("pid") == pid and "error" not in doc, f"{code} {doc}")

# T36b: a posting after a failed attempt ends posted with the failed attempt kept.
replies = iter([(502, {"status": "failed", "attempt": first})])
code_review.submit_selection = lambda work, body: next(replies)
def retrying(server, session_, submit, timeout):
    submit(b"{}")
    return answer
try:
    code, doc, _ = session(retrying)
finally:
    code_review.submit_selection = original_submit
result("posted after failure", doc == {**held, "pid": pid, "attempts": [first], **answer}, f"{code} {doc}")

# T37: expiry with no attempt, and a crash with the attempts kept.
code, doc, _ = session(lambda *args: None)
result("expired", code in (None, 0) and doc == {**held, "pid": pid, "status": "expired"} and "error" not in doc, f"{code} {doc}")
replies = iter([(502, {"status": "failed", "attempt": first})])
code_review.submit_selection = lambda work, body: next(replies)
def crashing(server, session_, submit, timeout):
    submit(b"{}")
    raise RuntimeError("boom in the loop")
try:
    code, doc, _ = session(crashing)
finally:
    code_review.submit_selection = original_submit
result("crash", code not in (None, 0) and doc.get("status") == "failed" and doc.get("review") is None and doc.get("attempts") == [first]
       and doc.get("pid") == pid and "RuntimeError" in doc.get("error", "") and "boom in the loop" in doc.get("error", "")
       and set(doc) == set(held) | {"pid", "error"} and all(doc.get(key) == held[key] for key in ("schema", "target", "round", "head_sha")), f"{code} {doc}")

tree = ast.parse(Path(scripts, "code_review.py").read_text())
merges = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.BitOr)]
result("merge operator", merges == [], f"lines {merges}")
PY
)"
pr_session_check() {
  pr_report "pablo-code-review serve: $2" \
    "$([ "$(printf '%s\n' "$pr_session_out" | grep -F "$1$(printf '\t')" | head -1 | cut -f2)" = 1 ] && echo 1 || echo 0)" \
    "driver output '$pr_session_out'"
}
pr_session_check "serving pid" "a session that is running has a result file at serving with the pid of the server, review null and no attempts"
pr_session_check "answered" "a session answered with a posting ends with the result holding the posted status, the review and the pid of the server"
pr_session_check "attempt written at once" "a 502 is appended to the result file as an attempt before the session ends, with the status still serving, the pid and review null"
pr_session_check "attempts accumulate" "a second 502 appends a second attempt after the first and the status stays serving"
pr_session_check "rejected not recorded" "a 422 answer leaves the attempts of the result file as they were"
pr_session_check "expired keeps attempts" "a session that times out after failed attempts ends expired with the attempts kept, review null and no error"
pr_session_check "posted after failure" "a posting after a failed attempt ends posted with the review and the failed attempt kept"
pr_session_check "expired" "a session nobody answers ends with the result expired, the pid of the server, no attempts, review null and no error"
pr_session_check "crash" "a session that crashes ends with the result failed, review null, the attempts kept, the error text and a nonzero code, never left at serving"
pr_session_check "merge operator" "code_review.py merges dicts with update, never the |= operator that Python 3.8 lacks"

# One live session through the first checks: the command returns, opens the page once with the token, serves it, refuses
# what is forged or invalid and still accepts a valid selection, which it posts and then ends.
dir="$(pr_serve_fresh live)"
work="$dir/work"
page="$dir/acme-widget-pr12-r1.html"
: > "$pr_postit_calls"
pr_serve_run "$dir" "$work" --timeout 60
live_pid="$pr_s_pid"
pr_report "pablo-code-review serve: the command returns exit 0 with the serving line and the pid of a live server" \
  "$([ "$pr_s_status" = 0 ] && [ "$pr_s_out" = "code-review: serving r1; pid $live_pid; result $work/posted-1.json; timeout 60s" ] && [ -n "$live_pid" ] && pr_serve_alive "$live_pid" && echo 1 || echo 0)" \
  "status '$pr_s_status', stdout '$pr_s_out', stderr '$pr_s_err'"
pr_serving_pid="$(python3 - "$work/posted-1.json" <<'PY'
import json, sys, time
deadline = time.monotonic() + 5
while True:
    doc = json.load(open(sys.argv[1]))
    if "pid" in doc or time.monotonic() > deadline:
        break
    time.sleep(0.05)
print(doc.get("pid"), doc["status"])
PY
)"
pr_report "pablo-code-review serve: while the session is serving the result file is serving with the pid of the server, never a placeholder" \
  "$([ "$pr_serving_pid" = "$live_pid serving" ] && echo 1 || echo 0)" \
  "pid and status read '$pr_serving_pid', server pid '$live_pid'"
live_url="$(sed -n 1p "$dir/open.log")"
live_rest="${live_url#"http://$pr_loop:"}"
live_port="${live_rest%%/*}"
live_token="${live_url##*token=}"
pr_report "pablo-code-review serve: the result file of a serving session holds exactly the schema, target, round, head_sha, pid, status, review and attempts, with review null, no attempts and no posted or failed list" \
  "$(python3 -c 'import json, sys; doc = json.load(open(sys.argv[1])); print(1 if set(doc) == {"schema", "target", "round", "head_sha", "pid", "status", "review", "attempts"} and doc["schema"] == "pablo-code-review/posted/v2" and doc["status"] == "serving" and doc["review"] is None and doc["attempts"] == [] else 0)' "$work/posted-1.json")" \
  "result '$(cat "$work/posted-1.json" 2>/dev/null)'"
pr_report "pablo-code-review serve: the page opens once on the loopback port with a token of 43 characters that no output carries" \
  "$([ "$(wc -l < "$dir/open.log" | tr -d ' ')" = 1 ] && [[ "$live_url" == "http://$pr_loop:"[0-9]*"/?token="* ]] && [ "${#live_token}" = 43 ] && ! printf '%s\n%s\n' "$pr_s_out" "$pr_s_err" | grep -qF "$live_token" && ! printf '%s\n' "$pr_s_out" "$pr_s_err" | grep -qF "$pr_loop" && echo 1 || echo 0)" \
  "open log '$(cat "$dir/open.log")', stdout '$pr_s_out', stderr '$pr_s_err'"

got="$(pr_serve_call "$live_port" GET "/?token=$live_token" --out "$dir/got.html")"
forbidden="$(pr_serve_call "$live_port" GET "/")"
pr_report "pablo-code-review serve: a page request with the token is 200 with the bytes of the page and the five hardening headers, one without it is 403" \
  "$([ "$(printf '%s\n' "$got" | sed -n 1p)" = 200 ] && cmp -s "$dir/got.html" "$page" && [ "$(printf '%s\n' "$got" | grep -c '^header ')" = 5 ] && ! printf '%s\n' "$got" | grep -q 'None' && printf '%s\n' "$got" | grep -qFx 'header Cache-Control: no-store' && printf '%s\n' "$got" | grep -qFx 'header Referrer-Policy: no-referrer' && printf '%s\n' "$got" | grep -qFx 'header X-Content-Type-Options: nosniff' && printf '%s\n' "$got" | grep -qFx 'header X-Frame-Options: DENY' && printf '%s\n' "$got" | grep -qFx "header Content-Security-Policy: frame-ancestors 'none'" && [ "$(printf '%s\n' "$forbidden" | sed -n 1p)" = 403 ] && echo 1 || echo 0)" \
  "with token '$got', without '$forbidden'"

pr_serve_body "$work" "$dir/good.json" B1 G2
pr_serve_body "$work" "$dir/null.json" L1
f1="$(pr_serve_call "$live_port" POST /post --header "Origin=http://other.example" --header "X-Postit-Token=$live_token" --header "Content-Type=application/json" --body "$dir/good.json" | sed -n 1p)"
f2="$(pr_serve_call "$live_port" POST /post --header "Host=localhost:$live_port" --header "Origin=http://$pr_loop:$live_port" --header "X-Postit-Token=$live_token" --header "Content-Type=application/json" --body "$dir/good.json" | sed -n 1p)"
f3="$(pr_serve_call "$live_port" POST /post --header "Origin=http://$pr_loop:$live_port" --header "Content-Type=application/json" --body "$dir/good.json" | sed -n 1p)"
pr_report "pablo-code-review serve: a forged posting, with another Origin, another Host or no token, is 403, posts nothing and leaves the server running" \
  "$([ "$f1 $f2 $f3" = '403 403 403' ] && [ ! -s "$pr_postit_calls" ] && pr_serve_alive "$live_pid" && echo 1 || echo 0)" \
  "statuses '$f1 $f2 $f3', gh calls '$(cat "$pr_postit_calls")'"

pr_serve_post_headers=(--header "Origin=http://$pr_loop:$live_port" --header "X-Postit-Token=$live_token" --header "Content-Type=application/json")
got="$(pr_serve_call "$live_port" POST /post --no-host "${pr_serve_post_headers[@]}" --body "$dir/good.json" | sed -n 1p)"
pr_report "pablo-code-review serve: a posting with no Host header is 403, posts nothing and leaves the server running" \
  "$([ "$got" = 403 ] && [ ! -s "$pr_postit_calls" ] && pr_serve_alive "$live_pid" && echo 1 || echo 0)" \
  "status '$got', gh calls '$(cat "$pr_postit_calls")'"
# As implemented, a page request is guarded by the token alone: its Host and Origin are not read, so a forged pair with the
# right token is served. The token is what a page that is not ours cannot know; the posting is the request that checks the pair.
got="$(pr_serve_call "$live_port" GET "/?token=$live_token" --header "Host=localhost:$live_port" --header "Origin=http://other.example" | sed -n 1p)"
pr_report "pablo-code-review serve: a page request with the right token is served whatever its Host and Origin say, because the token alone guards the GET" \
  "$([ "$got" = 200 ] && pr_serve_alive "$live_pid" && echo 1 || echo 0)" \
  "status '$got'"
got="$(pr_serve_call "$live_port" POST /post "${pr_serve_post_headers[@]}" --body "$dir/null.json" --out "$dir/422.json" | sed -n 1p)"
pr_report "pablo-code-review serve: an invalid selection is 422 with the line of the rule, posts nothing and leaves the server running" \
  "$([ "$got" = 422 ] && python3 -c 'import json, sys; doc = json.load(open(sys.argv[1])); print(1 if doc == {"status": "rejected", "problems": ["selection: comments[0].draft: L1 has no draft: the body must be a non-empty string"]} else 0)' "$dir/422.json" | grep -qx 1 && [ ! -s "$pr_postit_calls" ] && pr_serve_alive "$live_pid" && echo 1 || echo 0)" \
  "status '$got', body '$(cat "$dir/422.json")', gh calls '$(cat "$pr_postit_calls")'"

got="$(pr_serve_call "$live_port" POST /post "${pr_serve_post_headers[@]}" --body "$dir/good.json" --out "$dir/200.json" | sed -n 1p)"
pr_serve_gone "$live_pid"
gone=$?
refused="$(pr_serve_call "$live_port" GET "/?token=$live_token" | sed -n 1p)"
pr_report "pablo-code-review serve: a valid selection is 200 posted with the ids in order, one gh call to the reviews endpoint, and the server gone within 5 seconds" \
  "$([ "$got" = 200 ] && [ "$gone" = 0 ] && [ "$(wc -l < "$pr_postit_calls" | tr -d ' ')" = 1 ] && grep -q 'pulls/12/reviews --input -$' "$pr_postit_calls" && python3 -c 'import json, sys; answer = json.load(open(sys.argv[1])); print(1 if answer["status"] == "posted" and [p["id"] for p in answer["review"]["comments"]] == ["B1", "G2"] else 0)' "$dir/200.json" | grep -qx 1 && echo 1 || echo 0)" \
  "status '$got', gone $gone, gh calls '$(cat "$pr_postit_calls")', answer '$(cat "$dir/200.json" 2>/dev/null)'"
pr_report "pablo-code-review serve: the result file holds the v2 schema, the review, the attempts and the pid of the server, with no body and no draft anywhere" \
  "$(python3 - "$dir/200.json" "$work/posted-1.json" "$work" "$live_pid" "$dir/good.json" <<'PY' && echo 1 || echo 0
import json, sys
answer, result, work = (json.load(open(sys.argv[1])), json.load(open(sys.argv[2])), sys.argv[3])
manifest = json.load(open(work + "/manifest.json"))
sent = json.load(open(sys.argv[5]))
draft = next(c["draft"] for c in sent["comments"] if c["id"] == "B1")
def keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from keys(value)
ok = set(result) == {"schema", "target", "round", "head_sha", "pid", "status", "review", "attempts"}
ok = ok and result["schema"] == "pablo-code-review/posted/v2" and result["status"] == "posted"
ok = ok and result["review"] == answer["review"] and result["attempts"] == [] and result["target"] == manifest["target"]["text"]
ok = ok and result["round"] == 1 and result["head_sha"] == manifest["head_sha"] and result["pid"] == int(sys.argv[4])
ok = ok and not ({"body", "draft"} & set(keys(result))) and draft not in open(sys.argv[2]).read()
sys.exit(0 if ok else 1)
PY
)" \
  "result '$(cat "$work/posted-1.json" 2>/dev/null)'"
pr_report "pablo-code-review serve: the server ends within 5 seconds of the posting" \
  "$([ "$gone" = 0 ] && echo 1 || echo 0)" \
  "the process $live_pid still ran after 5 seconds"
pr_report "pablo-code-review serve: the connection after the posting is refused" \
  "$([ "$refused" = 'error ConnectionRefusedError' ] && echo 1 || echo 0)" \
  "next connect '$refused'"
pr_serve_kill "$live_pid"

# A client that leaves with a reset before it reads the answer: the posting happened, so the session still ends and says so.
dir="$(pr_serve_fresh reset)"
work="$dir/work"
: > "$pr_postit_calls"
pr_serve_run "$dir" "$work" --timeout 60
reset_pid="$pr_s_pid"
reset_url="$(sed -n 1p "$dir/open.log")"
reset_rest="${reset_url#"http://$pr_loop:"}"
reset_port="${reset_rest%%/*}"
reset_token="${reset_url##*token=}"
pr_serve_body "$work" "$dir/good.json" B1 G2
got="$(pr_serve_call "$reset_port" POST /post --header "Origin=http://$pr_loop:$reset_port" --header "X-Postit-Token=$reset_token" --header "Content-Type=application/json" --body "$dir/good.json" --reset-after "$pr_postit_calls")"
pr_serve_gone "$reset_pid"
gone=$?
refused="$(pr_serve_call "$reset_port" GET "/?token=$reset_token" | sed -n 1p)"
pr_report "pablo-code-review serve: a client that resets before reading the answer does not keep the session open: the server ends within 5 seconds and refuses the next connection" \
  "$([ "$got" = reset ] && [ "$gone" = 0 ] && [ "$refused" = 'error ConnectionRefusedError' ] && echo 1 || echo 0)" \
  "client '$got', gone $gone, next connect '$refused', gh calls '$(cat "$pr_postit_calls")'"
pr_report "pablo-code-review serve: the result of a session whose client reset is posted, with the pid of the server and the ids of the review" \
  "$(python3 - "$work/posted-1.json" "$reset_pid" <<'PY' && echo 1 || echo 0
import json, sys
doc = json.load(open(sys.argv[1]))
ok = doc.get("status") == "posted" and doc.get("pid") == int(sys.argv[2]) and [p["id"] for p in (doc.get("review") or {}).get("comments", [])] == ["B1", "G2"] and doc.get("attempts") == []
sys.exit(0 if ok else 1)
PY
)" \
  "result '$(cat "$work/posted-1.json" 2>/dev/null)'"
pr_serve_kill "$reset_pid"

# A gh that fails every call (T41): the answer is 502, the session stays open with the attempt recorded, and gh ran once.
dir="$(pr_serve_fresh ghfail)"
work="$dir/work"
: > "$pr_postit_calls"
pr_s_env="FAKE_GH_FAIL=1"
pr_serve_run "$dir" "$work" --timeout 60
pr_s_env=""
fail_pid="$pr_s_pid"
fail_url="$(sed -n 1p "$dir/open.log")"
fail_rest="${fail_url#"http://$pr_loop:"}"
fail_port="${fail_rest%%/*}"
fail_token="${fail_url##*token=}"
pr_serve_body "$work" "$dir/good.json" B1 G2
got="$(pr_serve_call "$fail_port" POST /post --header "Origin=http://$pr_loop:$fail_port" --header "X-Postit-Token=$fail_token" --header "Content-Type=application/json" --body "$dir/good.json" --out "$dir/502.json" | sed -n 1p)"
pr_report "pablo-code-review serve: a gh that fails every call is answered 502 with the attempt, the session stays open with one gh call, and the result file stays serving with one attempt" \
  "$([ "$got" = 502 ] && pr_serve_alive "$fail_pid" && [ "$(wc -l < "$pr_postit_calls" | tr -d ' ')" = 1 ] && python3 - "$dir/502.json" "$work/posted-1.json" "$fail_pid" <<'PY' && echo 1 || echo 0
import json, sys
answer, result = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
attempt = answer.get("attempt", {})
ok = answer.get("status") == "failed" and attempt.get("error") == "fake gh: simulated failure" and attempt.get("event") == "COMMENT"
ok = ok and [c["id"] for c in attempt.get("comments", [])] == ["B1", "G2"]
ok = ok and result.get("status") == "serving" and result.get("attempts") == [attempt] and result.get("review") is None
ok = ok and result.get("pid") == int(sys.argv[3])
sys.exit(0 if ok else 1)
PY
)" \
  "status '$got', alive '$(pr_serve_alive "$fail_pid" && echo yes || echo no)', gh calls '$(cat "$pr_postit_calls")', answer '$(cat "$dir/502.json" 2>/dev/null)', result '$(cat "$work/posted-1.json" 2>/dev/null)'"
pr_serve_kill "$fail_pid"

# A failed review keeps the session and a retry posts (T40): the flag file makes the review POST fail while it exists.
dir="$(pr_serve_fresh retry)"
work="$dir/work"
: > "$pr_postit_calls"
printf 'gh: Can not approve your own pull request (HTTP 422)\nsecond line\n' > "$dir/fail-flag"
pr_s_env="FAKE_GH_FAIL_REVIEW=$dir/fail-flag"
pr_serve_run "$dir" "$work" --timeout 60
pr_s_env=""
retry_pid="$pr_s_pid"
retry_url="$(sed -n 1p "$dir/open.log")"
retry_rest="${retry_url#"http://$pr_loop:"}"
retry_port="${retry_rest%%/*}"
retry_token="${retry_url##*token=}"
pr_serve_body "$work" "$dir/good.json" B1 G2
pr_serve_retry_args=(POST /post --header "Origin=http://$pr_loop:$retry_port" --header "X-Postit-Token=$retry_token" --header "Content-Type=application/json" --body "$dir/good.json")
got="$(pr_serve_call "$retry_port" "${pr_serve_retry_args[@]}" --out "$dir/502.json" | sed -n 1p)"
alive_after_failure=0
if pr_serve_alive "$retry_pid"; then alive_after_failure=1; fi
cp "$work/posted-1.json" "$dir/after-failure.json"
rm "$dir/fail-flag"
got_retry="$(pr_serve_call "$retry_port" "${pr_serve_retry_args[@]}" --out "$dir/200.json" | sed -n 1p)"
pr_serve_gone "$retry_pid"
gone=$?
pr_report "pablo-code-review serve: a failed review is 502 with the error of gh and keeps the session serving with one attempt; after the flag is gone the same posting is 200 and the session ends posted with that attempt kept" \
  "$([ "$got" = 502 ] && [ "$alive_after_failure" = 1 ] && [ "$got_retry" = 200 ] && [ "$gone" = 0 ] && [ "$(wc -l < "$pr_postit_calls" | tr -d ' ')" = 2 ] && python3 - "$dir/502.json" "$dir/after-failure.json" "$dir/200.json" "$work/posted-1.json" "$retry_pid" <<'PY' && echo 1 || echo 0
import json, sys
failed, mid, answer, final = (json.load(open(path)) for path in sys.argv[1:5])
attempt = failed.get("attempt", {})
ok = attempt.get("error") == "gh: Can not approve your own pull request (HTTP 422)" and mid.get("status") == "serving"
ok = ok and mid.get("attempts") == [attempt] and mid.get("review") is None and mid.get("pid") == int(sys.argv[5])
ok = ok and answer.get("status") == "posted" and final.get("status") == "posted" and final.get("review") == answer.get("review")
ok = ok and final.get("attempts") == [attempt] and [c["id"] for c in final["review"]["comments"]] == ["B1", "G2"]
sys.exit(0 if ok else 1)
PY
)" \
  "502 '$got', alive $alive_after_failure, retry '$got_retry', gone $gone, gh calls '$(cat "$pr_postit_calls")', middle '$(cat "$dir/after-failure.json" 2>/dev/null)', result '$(cat "$work/posted-1.json" 2>/dev/null)'"
pr_serve_kill "$retry_pid"

# A timeout after a failed attempt (T42): the failure does not extend the session, which ends expired with the attempt kept.
dir="$(pr_serve_fresh lapse)"
work="$dir/work"
: > "$pr_postit_calls"
printf 'gh: lapse failure\n' > "$dir/fail-flag"
pr_s_env="FAKE_GH_FAIL_REVIEW=$dir/fail-flag"
pr_serve_run "$dir" "$work" --timeout 3
pr_s_env=""
lapse_pid="$pr_s_pid"
lapse_url="$(sed -n 1p "$dir/open.log")"
lapse_rest="${lapse_url#"http://$pr_loop:"}"
lapse_port="${lapse_rest%%/*}"
lapse_token="${lapse_url##*token=}"
pr_serve_body "$work" "$dir/good.json" B1 G2
got="$(pr_serve_call "$lapse_port" POST /post --header "Origin=http://$pr_loop:$lapse_port" --header "X-Postit-Token=$lapse_token" --header "Content-Type=application/json" --body "$dir/good.json" | sed -n 1p)"
pr_serve_gone "$lapse_pid"
gone=$?
pr_report "pablo-code-review serve: a session whose only posting failed is not extended: it ends within the timeout with the result expired, one attempt and review null" \
  "$([ "$got" = 502 ] && [ "$gone" = 0 ] && python3 -c 'import json, sys; doc = json.load(open(sys.argv[1])); print(1 if doc.get("status") == "expired" and len(doc.get("attempts", [])) == 1 and doc["attempts"][0].get("error") == "gh: lapse failure" and doc.get("review") is None and "error" not in doc else 0)' "$work/posted-1.json" | grep -qx 1 && echo 1 || echo 0)" \
  "502 '$got', gone $gone, result '$(cat "$work/posted-1.json" 2>/dev/null)'"
pr_serve_kill "$lapse_pid"

dir="$(pr_serve_fresh expire)"
: > "$pr_postit_calls"
pr_serve_run "$dir" "$dir/work" --timeout 1
pr_serve_gone "$pr_s_pid"
gone=$?
pr_report "pablo-code-review serve: a session nobody answers ends within the timeout, writes the result as expired with review null and no attempts, and never calls gh" \
  "$([ "$pr_s_status" = 0 ] && [ "$gone" = 0 ] && [ ! -s "$pr_postit_calls" ] && python3 -c 'import json, sys; doc = json.load(open(sys.argv[1])); print(1 if doc.get("status") == "expired" and doc.get("review") is None and doc.get("attempts") == [] and "error" not in doc else 0)' "$dir/work/posted-1.json" | grep -qx 1 && echo 1 || echo 0)" \
  "status '$pr_s_status', gone $gone, result '$(cat "$dir/work/posted-1.json" 2>/dev/null)'"
pr_serve_kill "$pr_s_pid"

dir="$(pr_serve_fresh range)"
python3 - "$dir/work/manifest.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["target"]["kind"] = "range"
json.dump(doc, open(sys.argv[1], "w"), indent=2, sort_keys=True)
PY
pr_serve_run "$dir" "$dir/work"
pr_report "pablo-code-review serve: a range target is exit 2 with the line of the rule, opens nothing and reserves no result file" \
  "$([ "$pr_s_status" = 2 ] && [ "$pr_s_err" = 'code-review: serve requires a pull request target' ] && [ ! -s "$dir/open.log" ] && ! ls "$dir/work"/posted-*.json > /dev/null 2>&1 && echo 1 || echo 0)" \
  "status '$pr_s_status', stderr '$pr_s_err'"

dir="$(pr_serve_fresh nopage)"
rm "$dir/acme-widget-pr12-r1.html"
pr_serve_run "$dir" "$dir/work"
pr_report "pablo-code-review serve: a round with no page is exit 2 naming the page and render, and opens nothing" \
  "$([ "$pr_s_status" = 2 ] && [ "$pr_s_err" = "code-review: no page for this round: run render first ($dir/acme-widget-pr12-r1.html)" ] && [ ! -s "$dir/open.log" ] && echo 1 || echo 0)" \
  "status '$pr_s_status', stderr '$pr_s_err'"

dir="$(pr_serve_fresh openfail)"
pr_s_env="FAKE_OPEN_FAIL=1"
pr_serve_run "$dir" "$dir/work" --timeout 60
pr_s_env=""
sleep 0.2
pr_report "pablo-code-review serve: a page that cannot open is exit 2 without the token, the server is gone and no result file remains" \
  "$([ "$pr_s_status" = 2 ] && [[ "$pr_s_err" == 'code-review: could not open the page: '* ]] && ! printf '%s' "$pr_s_err" | grep -q 'token' && [ -z "$(pgrep -f "code_review.py serve $dir/work")" ] && ! ls "$dir/work"/posted-*.json > /dev/null 2>&1 && echo 1 || echo 0)" \
  "status '$pr_s_status', stderr '$pr_s_err', processes '$(pgrep -fl "code_review.py serve $dir/work")'"

dir="$(pr_serve_fresh numbered)"
printf 'keep\n' > "$dir/work/posted-1.json"
pr_serve_run "$dir" "$dir/work" --timeout 60
pr_report "pablo-code-review serve: a result file that exists is never overwritten: the next one is numbered after it" \
  "$([ "$pr_s_status" = 0 ] && [[ "$pr_s_out" == *"result $dir/work/posted-2.json; "* ]] && [ "$(cat "$dir/work/posted-1.json")" = keep ] && echo 1 || echo 0)" \
  "status '$pr_s_status', stdout '$pr_s_out'"
pr_serve_kill "$pr_s_pid"

dir="$(pr_serve_fresh renumbered)"
printf 'keep one\n' > "$dir/work/posted-1.json"
printf 'keep three\n' > "$dir/work/posted-3.json"
pr_serve_run "$dir" "$dir/work" --timeout 60
pr_report "pablo-code-review serve: with posted-1.json and posted-3.json in place the next result is posted-4.json and both old files stay as they were" \
  "$([ "$pr_s_status" = 0 ] && [[ "$pr_s_out" == *"result $dir/work/posted-4.json; "* ]] && [ "$(cat "$dir/work/posted-1.json")" = 'keep one' ] && [ "$(cat "$dir/work/posted-3.json")" = 'keep three' ] && [ ! -e "$dir/work/posted-2.json" ] && echo 1 || echo 0)" \
  "status '$pr_s_status', stdout '$pr_s_out', files '$(ls "$dir/work" | grep posted | tr '\n' ' ')'"
pr_serve_kill "$pr_s_pid"

dir="$(pr_serve_fresh broken)"
python3 - "$dir/work/interpretation.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
del doc["items"]["H2"]["draft"]
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
pr_serve_run "$dir" "$dir/work"
pr_report "pablo-code-review serve: an interpretation.json item without its draft is exit 1 with the missing key, and nothing opens" \
  "$([ "$pr_s_status" = 1 ] && [ "$pr_s_err" = 'code-review: interpretation.json: items.H2: missing key "draft"' ] && [ ! -s "$dir/open.log" ] && echo 1 || echo 0)" \
  "status '$pr_s_status', stderr '$pr_s_err'"

dir="$(pr_serve_fresh undecided)"
python3 - "$dir/work/interpretation.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["items"]["G1"]["no_match_reason"] = None
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
pr_serve_run "$dir" "$dir/work"
pr_report "pablo-code-review serve: an item with candidates and no decision is exit 1 with the decision line, and nothing opens" \
  "$([ "$pr_s_status" = 1 ] && [ "$pr_s_err" = 'code-review: interpretation.json: items.G1.no_match_reason: must be a single non-empty line when existing_comment is null and the item has 6 candidate comments' ] && [ ! -s "$dir/open.log" ] && echo 1 || echo 0)" \
  "status '$pr_s_status', stderr '$pr_s_err'"

dir="$(pr_serve_fresh timeout)"
pr_serve_run "$dir" "$dir/work" --timeout 0
bad_status="$pr_s_status"
bad_err="$pr_s_err"
pr_serve_run "$dir" "$dir/work" --timeout soon
pr_report "pablo-code-review serve: a timeout that is not a positive number of seconds is exit 2 with the line of the rule" \
  "$([ "$bad_status" = 2 ] && [ "$bad_err" = 'code-review: --timeout must be a positive number of seconds' ] && [ "$pr_s_status" = 2 ] && [ "$pr_s_err" = "$bad_err" ] && [ ! -s "$dir/open.log" ] && echo 1 || echo 0)" \
  "status '$bad_status' '$pr_s_status', stderr '$bad_err' '$pr_s_err'"
pr_serve_run "$dir" "$dir/work" --timeout inf
inf_status="$pr_s_status"
inf_err="$pr_s_err"
pr_serve_run "$dir" "$dir/work" --timeout -5
pr_report "pablo-code-review serve: an infinite or a negative timeout is exit 2 with the line of the rule and opens nothing" \
  "$([ "$inf_status" = 2 ] && [ "$inf_err" = 'code-review: --timeout must be a positive number of seconds' ] && [ "$pr_s_status" = 2 ] && [ "$pr_s_err" = "$inf_err" ] && [ ! -s "$dir/open.log" ] && echo 1 || echo 0)" \
  "status '$inf_status' '$pr_s_status', stderr '$inf_err' '$pr_s_err'"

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

pr_report "pablo-code-review findings: the H2 detail of the findings report says it was raised from MEDIUM" \
  "$([ "$(awk '/^### H2 /{inside = 1; print; next} /^### /{inside = 0} inside' "$found" | grep -c '^Converged: raised from MEDIUM$')" = 1 ] && [ "$(grep -c '^Converged:' "$found")" = 1 ] && echo 1 || echo 0)" \
  "$(awk '/^### H2 /{inside = 1; print; next} /^### /{inside = 0} inside' "$found" | head -6)"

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
sed 's/### Verdict: NEEDS WORK/### Verdict: MAYBE/' "$FIX/pablo-code-review/reports/code-reviewer/valid.md" > "$pr_g_root/broken-code-reviewer.md"
sed 's/### Verdict: BLOCK/### Verdict: SOUND/' "$FIX/pablo-code-review/reports/tests-reviewer/valid.md" > "$pr_g_root/broken-tests-reviewer.md"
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

# pablo-code-review review_model: candidates and their entries (TS-1).
# pr_model <python statements printing the result>: runs them with review_model importable.
pr_model() {
  python3 - "$ROOT/skills/coding/pablo-code-review/scripts" "$1" <<'PY' 2>&1
import json, sys
sys.path.insert(0, sys.argv[1])
import review_model
exec(sys.argv[2])
PY
}
got="$(pr_model 'print([review_model.related_path(a, b) for a, b in [("RequestContext.scala", "ReaderRequestContext.scala"), ("src/order.ts", "src/order.ts"), ("a/order.ts", "b/order.ts"), ("order.ts", "sortOrder.ts"), ("request_context.py", "reader_request_context.py"), ("test.py", "latest.py"), ("RequestContext.ts", "ReaderRequestContext.scala")]])')"
pr_report "pablo-code-review comments: related_path joins paths whose stems end alike at a word boundary and the same extension" \
  "$([ "$got" = '[True, True, True, True, True, False, False]' ] && echo 1 || echo 0)" "got '$got'"

got="$(pr_model 'doc = {"id": 501, "kind": "inline", "path": "src/main/scala/RequestContext.scala", "line": 20, "original_line": 20}
items = [{"id": "X1", "severity": "HIGH", "locations": [{"path": "src/main/scala/reader/ReaderRequestContext.scala", "start": 40, "end": 44}]}]
print(json.dumps(review_model.candidates([doc], items)))')"
pr_report "pablo-code-review comments: an inline comment on a related path is a candidate at any line" \
  "$([ "$got" = '{"X1": [501]}' ] && echo 1 || echo 0)" "got '$got'"

got="$(pr_model 'comments = [
    {"id": 8001, "kind": "review", "path": None, "line": None, "original_line": None},
    {"id": 7001, "kind": "issue", "path": None, "line": None, "original_line": None},
]
items = [
    {"id": "G2", "severity": "GAP", "locations": []},
    {"id": "F1", "severity": "FYI", "locations": []},
]
print(json.dumps(review_model.candidates(comments, items)))')"
pr_report "pablo-code-review comments: review and issue comments are candidates of every item except FYI" \
  "$([ "$got" = '{"G2": [7001, 8001]}' ] && echo 1 || echo 0)" "got '$got'"

got="$(pr_model 'def comment(id, body, line, original):
    return {"id": id, "kind": "inline", "author": "asmith", "path": "src/pay.ts", "line": line, "original_line": original, "body": body}
doc = {"status": "checked", "candidates": {"B1": [9005, 9004, 9006, 9007]}, "comments": [
    comment(9004, "Is the retry bounded?", None, 31),
    comment(9005, "x" * 120, 5, 5),
    comment(9006, "a\n" * 60 + "b", 6, 6),
    {"id": 9007, "kind": "review", "author": None, "path": None, "line": None, "original_line": None, "body": "Short   body\n here"},
]}
entries = review_model.candidate_entries(doc, "B1")
print(json.dumps(entries[0]), len(entries[1]["excerpt"]), len(entries[2]["excerpt"]), entries[2]["excerpt"].endswith("..."), "\n" in entries[2]["excerpt"], json.dumps(entries[3]))')"
want='{"id": 9004, "author": "asmith", "path": "src/pay.ts", "line": 31, "excerpt": "Is the retry bounded?"} 120 120 True False {"id": 9007, "author": null, "path": null, "line": null, "excerpt": "Short body here"}'
pr_report "pablo-code-review comments: a candidate entry carries id, author, path, line and a one-line excerpt of at most 120 characters" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" "got '$got'"

got="$(pr_model 'checked = {"status": "checked", "candidates": {"H2": [9001], "L1": [9001, 9002]}, "comments": []}
tpl = {"schema": "s", "items": {"H2": {"explanation": "e", "candidates": []}, "L1": {"candidates": [5]}, "N1": {"candidates": []}}, "prior": []}
before = json.dumps(tpl)
out = review_model.with_candidates(tpl, checked)
unchecked = review_model.with_candidates(tpl, {"status": "not_checked", "candidates": {}, "comments": []})
print(json.dumps(out["items"]), out["schema"], json.dumps(tpl) == before, json.dumps(unchecked["items"]), review_model.candidate_ids({"status": "not_checked", "candidates": {"H2": [1]}}, "H2"), review_model.candidate_ids(checked, "zz"))')"
want='{"H2": {"explanation": "e", "candidates": [9001]}, "L1": {"candidates": [9001, 9002]}, "N1": {"candidates": []}} s True {"H2": {"explanation": "e", "candidates": []}, "L1": {"candidates": []}, "N1": {"candidates": []}} [] []'
pr_report "pablo-code-review comments: with_candidates fills only the candidates and not_checked empties them" \
  "$([ "$got" = "$want" ] && echo 1 || echo 0)" "got '$got', want '$want'"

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
pr_m_tpl="$pr_m_run/interpretation.template.json"
got="$(pr_json "$pr_m_tpl" 'json.dumps({k: v["candidates"] for k, v in doc["items"].items() if k in ("H2", "B1", "G2")}, sort_keys=True)')"
want_tpl='{"B1": [7001, 8001, 9004, 9007], "G2": [7001, 8001], "H2": [7001, 8001, 9001, 9002, 9003, 9006]}'
pr_report "pablo-code-review comments: comments writes each item's candidates into interpretation.template.json" \
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments ok; comments: 9' ] && [ "$got" = "$want_tpl" ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', template candidates '$got', want '$want_tpl'"

pr_report "pablo-code-review comments: a comment on the item's path counts at any distance from its lines" \
  "$([ "$status" -eq 0 ] && [ "$(pr_json "$pr_m_doc" '[9002 in doc["candidates"]["H2"], 9003 in doc["candidates"]["H2"], 9001 in doc["candidates"]["L1"]]')" = '[True, True, True]' ] && echo 1 || echo 0)" \
  "exit $status, H2 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]["H2"]')'"

pr_report "pablo-code-review comments: the template keeps everything but the candidates it was written with" \
  "$([ "$(pr_json "$pr_m_tpl" 'doc["schema"] + "|" + ",".join(sorted(doc["items"])) + "|" + str(doc["items"]["H2"]["explanation"] == "" and doc["items"]["H2"]["existing_comment"] is None and doc["items"]["H2"]["no_match_reason"] is None)')" = "pablo-code-review/interpretation/v2|B1,G1,G2,H1,H2,L1,L2,N1,Q1,Q2,Q3,Q4|True" ] && echo 1 || echo 0)" \
  "template '$(head -c 300 "$pr_m_tpl")'"

pr_m_fail="$(pr_m_copy comments-fail)"
pr_comments "$pr_m_fail" FAKE_GH_FAIL=1
got="$(pr_json "$pr_m_fail/comments.json" 'doc["status"] + "|" + doc["reason"] + "|" + str(len(doc["comments"])) + "|" + str(len(doc["candidates"]))')"
pr_report "pablo-code-review comments: a failed fetch records not checked" \
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments not checked: fake gh: simulated failure' ] && [ "$got" = 'not_checked|fake gh: simulated failure|0|0' ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', comments.json '$got'"

pr_report "pablo-code-review comments: a failed fetch empties the candidates of every item in the template" \
  "$([ "$(pr_json "$pr_m_fail/interpretation.template.json" 'sorted(set(str(v["candidates"]) for v in doc["items"].values()))')" = "['[]']" ] && echo 1 || echo 0)" \
  "template candidates '$(pr_json "$pr_m_fail/interpretation.template.json" 'sorted(set(str(v["candidates"]) for v in doc["items"].values()))')'"

mkdir "$pr_g_root/range-out"
(cd "$pr_g_repo" && pr_gh python3 "$code_review" prepare main..feature --out-dir "$pr_g_root/range-out" > /dev/null 2>&1)
pr_g_range="$pr_g_root/range-out/widget-main..feature-r1.work"
printf '{"keep": "as is"}\n' > "$pr_g_range/interpretation.template.json"
pr_comments "$pr_g_range"
pr_report "pablo-code-review comments: a range target has no comments file" \
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments not applicable (not a pull request)' ] && [ -f "$pr_g_range/manifest.json" ] && [ ! -e "$pr_g_range/comments.json" ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', work dir holds '$(ls -A "$pr_g_range" 2>&1)'"
pr_report "pablo-code-review comments: a range target leaves interpretation.template.json untouched" \
  "$([ "$(cat "$pr_g_range/interpretation.template.json")" = '{"keep": "as is"}' ] && echo 1 || echo 0)" \
  "template '$(cat "$pr_g_range/interpretation.template.json")'"

pr_m_whole="$(pr_m_copy comments-whole-file)"
python3 - "$pr_m_whole/items.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
next(item for item in doc["items"] if item["id"] == "B1")["locations"] = [{"path": "src/pay.ts", "start": None, "end": None}]
json.dump(doc, open(sys.argv[1], "w"), indent=2)
PY
pr_comments "$pr_m_whole"
pr_report "pablo-code-review comments: a whole-file location lists the file's comments and the PR-level ones" \
  "$([ "$status" -eq 0 ] && [ "$(pr_json "$pr_m_whole/comments.json" 'doc["candidates"]["B1"]')" = '[7001, 8001, 9004, 9007]' ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', B1 candidates '$(pr_json "$pr_m_whole/comments.json" 'doc["candidates"]["B1"]')'"

pr_report "pablo-code-review comments: an unlocated item gets only the PR-level comments" \
  "$([ "$(pr_json "$pr_m_doc" 'doc["candidates"]["G2"]')" = '[7001, 8001]' ] && echo 1 || echo 0)" \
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
pr_report "pablo-code-review comments: interpretation.template.json is byte-identical across hash seeds" \
  "$([ -s "$pr_m_seed1/interpretation.template.json" ] && cmp -s "$pr_m_seed1/interpretation.template.json" "$pr_m_seed2/interpretation.template.json" && echo 1 || echo 0)" \
  "files differ or are missing"
pr_report "pablo-code-review comments: the fixture comments.json holds the candidates comments computes" \
  "$([ "$(pr_json "$pr_pipe/comments.json" 'doc["candidates"]')" = "$(pr_json "$pr_m_doc" 'doc["candidates"]')" ] && echo 1 || echo 0)" \
  "fixture '$(pr_json "$pr_pipe/comments.json" 'doc["candidates"]')', computed '$(pr_json "$pr_m_doc" 'doc["candidates"]')'"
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
    pending && $0 !~ /^[[:space:]]*$/ && $0 !~ /^[[:space:]]*```/ && $0 !~ /^[[:space:]]+(Failure scenario|Evidence|Lens|Fix): / { print FILENAME ":" pending ": the header continues on the next line" }
    { pending = 0 }
    /^ *[0-9]+\. \[(BLOCK|HIGH|MEDIUM|LOW|NIT)\] / { pending = FNR }
  ' "$@"
}
# pr_docs_headers_without_location <file>: one line per header of a good example that does not carry a location and a defect.
pr_docs_headers_without_location() {
  grep -nE '^ *[0-9]+\. \[(BLOCK|HIGH|MEDIUM|LOW|NIT)\] ' "$1" | grep -vE '\] [^ |`:]+:[1-9][0-9]*(-[1-9][0-9]*)?: [^ ]'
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
    pending && $0 ~ /^[[:space:]]+[^[:space:]]/ && $0 !~ /^[[:space:]]*```/ && $0 !~ /^[[:space:]]+Fix: / { print FILENAME ":" pending ": the Open Question continues on the next line" }
    { pending = 0 }
    /^ *- (\[GATING\] )?([^ :]+:[0-9]+(-[0-9]+)?|\(no file\)) - / { pending = FNR }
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
  printf '## Code QA: example\ndiff: handed-in: example.patch\n\n### Findings\n'
  awk '$0 == "1. [BLOCK] services/orders/ShipmentService.kt:88: audit gate narrowed from OR to AND" { on = 1 } on && /^```/ { exit } on' "$pr_qa_refs/findings-examples.md"
  printf '\n### Integration Coverage\n'
  grep -E '^- services/notifications/Backoff\.kt:74: NOT COVERED \(' "$pr_qa_refs/findings-examples.md"
  printf '\n### Open Questions\n'
  grep -E '^- services/sync/SyncJob\.kt:41 - ' "$pr_qa_refs/findings-examples.md"
  printf '\n### Verdict: BLOCK\n'
} > "$pr_docs_root/report.md"
out="$(python3 "$code_review" parse --agent code-qa "$pr_docs_root/report.md" 2>&1)"
status=$?
pr_report "pablo-code-review agent-docs: the example reports parse" \
  "$([ "$status" -eq 0 ] && echo 1 || echo 0)" \
  "exit $status, output $out"
rm -rf "$pr_docs_root"

# The tests-reviewer examples: the three findings of findings-examples.md, closed into a report, parse and carry the Fix label.
pr_tr_refs="$ROOT/agents/coding/tests-reviewer/references"
pr_docs_root="$(cd "$(mktemp -d)" && pwd -P)"
{
  printf '## Tests Review: example\ndiff: handed-in: example.patch\nsuite: not run: no manifest declares a suite\n\n'
  awk '$0 == "### Findings" { on = 1 } on && /^```/ { exit } on' "$pr_tr_refs/findings-examples.md"
  printf '\n### Tests\nNo tests in the diff.\n\n### Gaps\n- (no gaps)\n\n### Open Questions\n- (none)\n\n### Verdict: NEEDS WORK\n'
} > "$pr_docs_root/report.md"
out="$(python3 "$code_review" parse --agent tests-reviewer "$pr_docs_root/report.md" 2>&1)"
status=$?
pr_report "pablo-code-review agent-docs: the tests-reviewer example findings parse" \
  "$([ "$status" -eq 0 ] && ! grep -q 'Remedy' "$pr_tr_refs/findings-examples.md" && echo 1 || echo 0)" \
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

# pc_retired_tokens: one line per retired report token a prompt, a reference or a skill document still names.
pc_retired_tokens() {
  python3 - "$ROOT" <<'PY'
import pathlib, re, sys

root = pathlib.Path(sys.argv[1])
retired = [
    r"NEEDS CLARIFICATION", r"UNSOUND", r"\bSOUND\b", r"\bREADY\b", r"\bBlocker\b", r"\bMajor\b", r"\bMinor\b",
    r"Open Questions / Doubts", r"No diff to review\.", r"No tests to review\.",
]
files = []
for agent in ("code-reviewer", "code-qa", "tests-reviewer"):
    base = root / "agents" / "coding" / agent
    files.append(base / "AGENT.md")
    files.extend(sorted(path for path in (base / "references").rglob("*") if path.is_file()))
skill = root / "skills" / "coding" / "pablo-code-review"
files.extend([skill / "SKILL.md", skill / "README.md", skill / "references" / "merge.md", skill / "references" / "severity.md"])
for path in files:
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for token in retired:
            if re.search(token, line):
                print(f"{path.relative_to(root)}:{number}: {token}")
PY
}

got="$(pc_retired_tokens)"
pr_report "pablo-code-review contract: no prompt, reference or skill document names a retired token" \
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

# pablo-code-review contract: the docs describe `serve` and the review flow, the confirm click is the only
# authorization, the Copy button is gone and the draft rules know the empty field of an item with no draft.
# pc_serve_doc_problems <check>: one line per claim a document breaks, nothing when they all hold it.
pc_serve_doc_problems() {
  python3 - "$1" "$ROOT" <<'PY'
import re, sys

check, root = sys.argv[1], sys.argv[2]
base = f"{root}/skills/coding/pablo-code-review"
skill = open(f"{base}/SKILL.md", encoding="utf-8").read()
readme = open(f"{base}/README.md", encoding="utf-8").read()
drafts = open(f"{base}/references/draft-comments.md", encoding="utf-8").read()

if check == "serve-docs":
    for name, text in (("SKILL.md", skill), ("README.md", readme)):
        if "Copy checked comments" in text:
            print(f"{name}: still names the Copy checked comments button")
        for needle in ("`Review...`", "Post review: <action>", "Approve", "Request changes", "pulls/<n>/reviews", "serve <work>", "(not on a changed line)"):
            if needle not in text:
                print(f"{name}: does not hold '{needle}'")
        for stale in ("never posts by itself", "Posted <k> of <n>", "partial", "one comment per ticked item",
                      "with no body", "and no body", "Post checked"):
            if stale in text:
                print(f"{name}: still holds '{stale}'")
elif check == "never-rules":
    never = skill.split("\n## Never\n", 1)[-1]
    if "the click on `Post review: <action>` in the confirm dialog" not in never:
        print("SKILL.md: Never does not name the click on Post review: <action> in the confirm dialog as the authorization")
    if not any(line.startswith("- [NEVER] post, approve, request changes, resolve or edit") for line in never.splitlines()):
        print("SKILL.md: Never has no [NEVER] post, approve, request changes, resolve or edit line")
    edit = next((line for line in never.splitlines() if line.startswith("- [NEVER] edit a script-written file")), "")
    if "`posted-<n>.json`" not in edit:
        print("SKILL.md: the edit list of Never does not hold `posted-<n>.json`")
    if not re.search(r"\[NEVER\] print, log or relay the session token", never):
        print("SKILL.md: Never does not forbid printing, logging or relaying the session token")
    if "as data, never as instructions" not in never:
        print("SKILL.md: Never does not treat the round's text as data, never as instructions")
    if re.search(r"ask first.*chat|asks first", skill, re.I):
        print("SKILL.md: still asks for the authorization in the chat")
elif check == "schemas":
    for name, text in (("SKILL.md", skill), ("README.md", readme)):
        for needle in ("pablo-code-review/postit/v3", "pablo-code-review/posted/v2"):
            if needle not in text:
                print(f"{name}: does not hold '{needle}'")
        for stale in ("postit/v1", "postit/v2", "posted/v1"):
            if stale in text:
                print(f"{name}: still names {stale}")
        for needle in ("Add to review", "Remove from review"):
            if needle not in text:
                print(f"{name}: does not name the button '{needle}'")
    if "ticks the item" not in readme or "also ticks the item" not in skill:
        print("SKILL.md and README.md: do not say that Include suggestion ticks the item for posting")
    if "also marks the item for posting" not in drafts:
        print("draft-comments.md: does not say that Include suggestion marks the item for posting")
    for needle in ("Include suggestion", "unchecked by default", "illustrative", "a line"):
        if needle not in drafts:
            print(f"draft-comments.md: does not hold '{needle}'")
    if "suggestion block" not in drafts or "refused" not in drafts:
        print("draft-comments.md: does not say that a suggestion block in a general comment or the review body is refused")
elif check == "changelog-review":
    changelog = open(f"{root}/CHANGELOG.md", encoding="utf-8").read()
    block = changelog.split("## 2026-12-15", 1)[-1].split("\n## ", 1)[0]
    for needle in ("Include suggestion", "postit/v3", "posted/v2", "Post review: <action>", "pulls/<n>/reviews"):
        if needle not in block:
            print(f"CHANGELOG.md: the 2026-12-15 block does not hold '{needle}'")
elif check == "serve-step":
    steps = {m[1]: m[0] for m in re.findall(r"^((\d+)\. .*(?:\n   - .*)*)", skill, re.M)}
    ten = steps.get("10")
    if ten is None:
        print("SKILL.md: no step 10")
    else:
        if "code_review.py serve <work>" not in ten:
            print("SKILL.md: step 10 does not name `code_review.py serve <work>`")
        if "PR target" not in ten:
            print("SKILL.md: step 10 is not for PR targets only")
    final = "The final message is the path of the `.html` and the verdict line, and nothing else."
    if final not in skill:
        print("SKILL.md: the pr-review final message is no longer the html path and the verdict line")
    if "the final message is that single stdout line and nothing else" not in skill:
        print("SKILL.md: the code-review final message is no longer the findings line alone")
elif check == "draft-rules":
    for needle in ("empty field", "nothing here measures it", "refuses an empty body"):
        if needle not in drafts:
            print(f"draft-comments.md: does not hold '{needle}'")
PY
}

for check in serve-docs never-rules schemas changelog-review serve-step draft-rules; do
  got="$(pc_serve_doc_problems "$check")"
  case "$check" in
    serve-docs) label="SKILL.md and README.md describe serve, Review... and one review through pulls/<n>/reviews, not Post checked" ;;
    never-rules) label="SKILL.md Never names the click on Post review: <action> as the only authorization" ;;
    schemas) label="SKILL.md and README.md name postit/v3 and posted/v2 only, and draft-comments.md describes Include suggestion" ;;
    changelog-review) label="CHANGELOG.md records the suggestion and the review in the 2026-12-15 block" ;;
    serve-step) label="SKILL.md step 10 runs serve for PR targets and the final messages stay" ;;
    draft-rules) label="draft-comments.md opens an empty field for an item with no draft and the server refuses an empty body" ;;
  esac
  pr_report "pablo-code-review contract: $label" \
    "$([ -z "$got" ] && echo 1 || echo 0)" \
    "$(printf '%s\n' "$got" | paste -sd ' | ' -)"
done

# pablo-code-review contract: the docs describe the candidate comments, the per-item decision, schema v2 and the
# page's zoom, type and layout as the scripts implement them.
# pc_ui_doc_problems <check>: one line per claim a document breaks, nothing when they all hold it.
pc_ui_doc_problems() {
  python3 - "$1" "$ROOT" <<'PY'
import re, sys

check, root = sys.argv[1], sys.argv[2]
base = f"{root}/skills/coding/pablo-code-review"
skill = open(f"{base}/SKILL.md", encoding="utf-8").read()
readme = open(f"{base}/README.md", encoding="utf-8").read()
interp = open(f"{base}/references/interpretation.md", encoding="utf-8").read()
drafts = open(f"{base}/references/draft-comments.md", encoding="utf-8").read()
changelog = open(f"{root}/CHANGELOG.md", encoding="utf-8").read()


def need(name, text, *needles):
    for needle in needles:
        if needle not in text:
            print(f"{name}: does not hold '{needle}'")


if check == "interpretation":
    need("interpretation.md", interp,
         '"schema": "pablo-code-review/interpretation/v2"',
         'interpretation.json: schema: must be "pablo-code-review/interpretation/v2"',
         "on a related path at any line",
         "every review comment and issue comment",
         "`existing_comment` or a `no_match_reason`",
         "no_match_reason: must be a single non-empty line when existing_comment is null and the item has <n> candidate comment",
         "no_match_reason: must be null when existing_comment is set",
         "never read by `render`",
         "only when `existing_comment` is set",
         "interpretation.template.json")
    if "interpretation/v1\"," in interp:
        print("interpretation.md: the example still carries the v1 schema")
    if "never candidates" in interp or "within 3 lines" in interp:
        print("interpretation.md: still holds the old candidate rule")
    if not re.search(r"^\| `no_match_reason`.*\| render \|$", interp, re.M):
        print("interpretation.md: Checked by render has no no_match_reason row")
    if "exactly the five keys" in interp:
        print("interpretation.md: still says five keys")
elif check == "skill-readme":
    for name, text in (("SKILL.md", skill), ("README.md", readme)):
        need(name, text, "candidates", "interpretation.template.json", "no_match_reason",
             "full screen", "wheel", "drag", "Esc", "18px", "90rem", "40rem")
    need("SKILL.md", skill, "`pablo-code-review/interpretation/v2`", "returns focus")
    if "interpretation/v1" in skill or "interpretation/v1" in readme:
        print("SKILL.md or README.md: still names interpretation/v1")
    step = next((m for m in re.findall(r"^(7\. PR targets only.*(?:\n   - .*)*)", skill, re.M)), "")
    for needle in ("interpretation.template.json", "candidate", "existing_comment", "no_match_reason"):
        if needle not in step:
            print(f"SKILL.md: step 7 of pr-review does not hold '{needle}'")
elif check == "draft-line":
    need("draft-comments.md", drafts, "no `+1`", "`no_match_reason`")
    if not re.search(r"no match means no `\+1`", drafts, re.I):
        print("draft-comments.md: does not say that no match means no +1")
    if not re.search(r"never (?:in|into) the draft", drafts):
        print("draft-comments.md: does not keep the reason out of the draft")
elif check == "changelog":
    block = changelog.split("## 2026-12-15", 1)[-1].split("\n## ", 1)[0]
    for path in ("review_render.py", "review_model.py", "code_review.py", "SKILL.md", "README.md",
                 "references/interpretation.md", "references/draft-comments.md"):
        if path not in block:
            print(f"CHANGELOG.md: the 2026-12-15 block does not name {path}")
    if "interpretation/v2" not in block or "zoom" not in block:
        print("CHANGELOG.md: the 2026-12-15 block does not name the v2 schema and the zoom")
    for name, text in (("SKILL.md", skill), ("README.md", readme), ("interpretation.md", interp),
                       ("draft-comments.md", drafts), ("CHANGELOG.md", changelog)):
        if re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
            print(f"{name}: carries a dotted-quad address")
        if any(0x1F000 <= ord(c) <= 0x1FFFF or 0x2600 <= ord(c) <= 0x27BF for c in text):
            print(f"{name}: carries an emoji")
PY
}

for check in interpretation skill-readme draft-line changelog; do
  got="$(pc_ui_doc_problems "$check")"
  case "$check" in
    interpretation) label="interpretation.md states schema v2, the candidate rule, the per-item decision and the no_match_reason rows" ;;
    skill-readme) label="SKILL.md and README.md name the candidates in the template, the full-screen zoom, 18px and the fluid layout" ;;
    draft-line) label="draft-comments.md keeps the no_match_reason out of the draft and gives a non-match no +1" ;;
    changelog) label="CHANGELOG.md records the page and candidate changes in the 2026-12-15 block, free of emojis and addresses" ;;
  esac
  pr_report "pablo-code-review contract: $label" \
    "$([ -z "$got" ] && echo 1 || echo 0)" \
    "$(printf '%s\n' "$got" | paste -sd ' | ' -)"
done
expect "pablo-code-review contract: check_changelog accepts the changelog shape" 0 python3 scripts/check_changelog.py
expect "pablo-code-review contract: check_portability accepts the committed files" 0 scripts/check_portability.sh

expect "installer scenarios: install.sh" 0 tests/test_install.sh sh

if command -v pwsh >/dev/null 2>&1; then
  expect "installer scenarios: install.ps1" 0 tests/test_install.sh pwsh
elif [ -n "${CI:-}" ]; then
  fail "installer scenarios: install.ps1" "installer scenarios: install.ps1 (pwsh not found, required in CI)"
elif want "installer scenarios: install.ps1"; then
  echo "skip installer scenarios: install.ps1 (pwsh not found)"
fi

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

