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
pr_refs="$ROOT/agents/coding/refactor-planner/references"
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
out="$(cd "$pr_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_out" --references "$pr_refs" 2>&1)"
status=$?
sealed="$(pr_field "$pr_work/manifest.json" sealed)"
want="$(sha256sum "$pr_work/diff.patch" 2>/dev/null | cut -d' ' -f1)"
pr_report "pablo-code-review prepare: seals the range diff it writes" \
  "$([ "$status" -eq 0 ] && [ -n "$want" ] && [ "$sealed" = "$want" ] && echo 1 || echo 0)" \
  "exit $status, sealed '$sealed', want '$want', output $out"

pr_tree="$(git -C "$pr_repo" rev-parse --show-toplevel)"
pr_script="$(pr_path "$code_review")"
pr_round_scratch="$(pr_scratch widget-main..feature-r1.work)"
want="$(printf 'mode: detect\nselector:\n  diff: { mode: diff, diff: %s/diff.patch, sealed: %s }\nreferences: %s\nrepo: %s\nvalidate: python3 %s parse --agent refactor-planner %s/refactor-planner.md\n' "$pr_work" "$want" "$pr_refs" "$pr_tree" "$pr_script" "$pr_round_scratch")"
got="$(cat "$pr_work/dispatch/refactor-planner.txt" 2>/dev/null)"
pr_report "pablo-code-review prepare: the refactor-planner dispatch carries the seal, the references dir, the tree and its validate command" \
  "$([ -n "$got" ] && [ "$got" = "$want" ] && echo 1 || echo 0)" \
  "got '$got', want '$want'"


# Without --out-dir the round lands in the default one, and the line says where.
out="$(cd "$pr_repo" && env -u PI_SESSION_FILE -u PI_SESSION_ID python3 "$code_review" prepare main..feature --references "$pr_refs" 2> "$pr_root/default.err")"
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

# The fourth reporting agent gets the same lines as the other two and no suite: line, because it discovers the
# suite command from the project's own manifest.
printf 'diff: %s/diff.patch\nrepo: %s\nvalidate: python3 %s parse --agent tests-reviewer %s/tests-reviewer.md\n' \
  "$pr_work" "$pr_tree" "$pr_script" "$pr_round_scratch" > "$pr_root/want-tests-reviewer.txt"
ok=1
cmp -s "$pr_root/want-tests-reviewer.txt" "$pr_work/dispatch/tests-reviewer.txt" || ok=0
pr_report "pablo-code-review prepare: the tests-reviewer dispatch carries the diff, the tree and its validate command" "$ok" \
  "got '$(cat "$pr_work/dispatch/tests-reviewer.txt" 2>&1 | tr '\n' '|')', want '$(cat "$pr_root/want-tests-reviewer.txt" 2>&1 | tr '\n' '|')'"

# The round's manifest names the agents it dispatched, in AGENTS order, so collect demands the four reports.
got="$(python3 -c 'import json, sys; print(",".join(json.load(open(sys.argv[1]))["agents"]))' "$pr_work/manifest.json" 2>/dev/null)"
pr_report "pablo-code-review prepare: the manifest names the four agents the round dispatched" \
  "$([ "$got" = 'code-reviewer,code-qa,tests-reviewer,refactor-planner' ] && echo 1 || echo 0)" \
  "agents '$got', want 'code-reviewer,code-qa,tests-reviewer,refactor-planner'"

# A range whose local HEAD is not the reviewed head: the four dispatch files name both heads, once.
git -C "$pr_repo" checkout -q main
pr_stale_out="$pr_root/stale-out"
mkdir "$pr_stale_out"
pr_reviewed="$(git -C "$pr_repo" rev-parse feature)"
pr_local="$(git -C "$pr_repo" rev-parse main)"
out="$(cd "$pr_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_stale_out" --references "$pr_refs" 2> "$pr_root/stale.err")"
status=$?
pr_stale_work="$pr_stale_out/widget-main..feature-r1.work"
heads="reviewed head ${pr_reviewed:0:7}, tree ${pr_local:0:7}"
warning="code-review: warning: working tree is at ${pr_local:0:7}, not the reviewed head ${pr_reviewed:0:7}"
ok=1
[ "$status" -eq 0 ] || ok=0
[ "$(cat "$pr_root/stale.err")" = "$warning" ] || ok=0
[ "$(wc -l < "$pr_root/stale.err")" -eq 1 ] || ok=0
for agent in code-reviewer code-qa tests-reviewer refactor-planner; do
  [ "$(grep -cF -- "$heads" "$pr_stale_work/dispatch/$agent.txt" 2>/dev/null)" = 1 ] || ok=0
done
[ "$(pr_field "$pr_stale_work/manifest.json" worktree_head)" = "$pr_local" ] || ok=0
[ "$(pr_field "$pr_stale_work/manifest.json" head_sha)" = "$pr_reviewed" ] || ok=0
pr_report "pablo-code-review prepare: a range whose local head is not the reviewed head names both heads in the four dispatch files" "$ok" \
  "exit $status, stderr '$(cat "$pr_root/stale.err" 2>/dev/null)', dispatch '$(cat "$pr_stale_work"/dispatch/*.txt 2>&1 | tr '\n' '|')', want '$heads', worktree_head '$(pr_field "$pr_stale_work/manifest.json" worktree_head)', head_sha '$(pr_field "$pr_stale_work/manifest.json" head_sha)'"
git -C "$pr_repo" checkout -q feature

pr_empty="$pr_root/empty"
mkdir "$pr_empty"
out="$(cd "$pr_repo" && python3 "$code_review" prepare feature..feature --out-dir "$pr_empty" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: an empty range writes nothing" \
  "$([ "$status" -eq 3 ] && [ "$out" = "No changes to review." ] && [ -z "$(ls -A "$pr_empty")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_empty")'"

pr_refused="$pr_root/refused"
mkdir "$pr_refused"
out="$(cd "$pr_repo" && python3 "$code_review" prepare nosuchref..feature --out-dir "$pr_refused" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: an unresolvable target is refused" \
  "$([ "$status" -eq 2 ] && [[ "$out" == "code-review: not a pull request URL or a resolvable git range"* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_bare="$pr_root/bare-references"
mkdir "$pr_bare" "$pr_root/bare-out"
out="$(cd "$pr_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/bare-out" --references "$pr_bare" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: references without detection.md are refused" \
  "$([ "$status" -eq 2 ] && [[ "$out" == *detection.md* ]] && [ -z "$(ls -A "$pr_root/bare-out")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_root/bare-out")'"

pr_ts="$pr_root/mixed"
mkdir -p "$pr_ts"
git -C "$pr_ts" init -q
git -C "$pr_ts" symbolic-ref HEAD refs/heads/main
printf 'a\n' > "$pr_ts/a.ts"
printf 'b\n' > "$pr_ts/b.kt"
printf 'c\n' > "$pr_ts/c.tsx"
printf 'd\n' > "$pr_ts/d.java"
printf 'e\n' > "$pr_ts/e.scala"
printf 'f\n' > "$pr_ts/f.sc"
printf 'g\n' > "$pr_ts/build.sbt"
printf 'h\n' > "$pr_ts/h.md"
printf 'i\n' > "$pr_ts/i.json"
printf 'j\n' > "$pr_ts/J.PNG"
git -C "$pr_ts" add -A
pr_commit "$pr_ts" base
git -C "$pr_ts" checkout -q -b feature
printf 'a2\n' > "$pr_ts/a.ts"
printf 'b2\n' > "$pr_ts/b.kt"
printf 'd2\n' > "$pr_ts/d.java"
printf 'e2\n' > "$pr_ts/e.scala"
printf 'f2\n' > "$pr_ts/f.sc"
printf 'g2\n' > "$pr_ts/build.sbt"
printf 'h2\n' > "$pr_ts/h.md"
printf 'i2\n' > "$pr_ts/i.json"
printf 'j2\n' > "$pr_ts/J.PNG"
git -C "$pr_ts" rm -q c.tsx
git -C "$pr_ts" add -A
pr_commit "$pr_ts" change
mkdir "$pr_root/mixed-out"
out="$(cd "$pr_ts" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/mixed-out" --references "$pr_refs" 2>&1)"
status=$?
count="$(pr_field "$pr_root/mixed-out/mixed-main..feature-r1.work/manifest.json" detect_files)"
pr_report "pablo-code-review prepare: only non-deleted code files count" \
  "$([ "$status" -eq 0 ] && [ "$count" = 6 ] && echo 1 || echo 0)" \
  "exit $status, detect_files '$count', output $out"

# pr_detect <name> <base-files> <change-script>: builds $pr_root/<name> (base commit of the space-separated files, then the change script run inside it) and prints "<exit> <detect_files>" for main..feature.
pr_detect() {
  local name="$1" repo="$pr_root/$1" file st
  mkdir -p "$repo" "$pr_root/$name-out"
  git -C "$repo" init -q
  git -C "$repo" symbolic-ref HEAD refs/heads/main
  for file in $2; do printf 'base content for %s\n' "$file" > "$repo/$file"; done
  git -C "$repo" add -A
  pr_commit "$repo" base
  git -C "$repo" checkout -q -b feature
  (cd "$repo" && eval "$3")
  git -C "$repo" add -A
  pr_commit "$repo" change
  (cd "$repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/$name-out" --references "$pr_refs" >/dev/null 2>&1)
  st=$?
  echo "$st $(pr_field "$pr_root/$name-out/$name-main..feature-r1.work/manifest.json" detect_files)"
}

got="$(pr_detect case 'J.PNG a.ts' 'echo j2 > J.PNG; echo a2 > a.ts')"
pr_report "pablo-code-review prepare: an excluded extension is excluded whatever its case" \
  "$([ "$got" = '0 1' ] && echo 1 || echo 0)" \
  "exit and detect_files '$got', want '0 1'"

got="$(pr_detect minified 'app.js app.min.js' 'echo 2 > app.js; echo 2 > app.min.js')"
pr_report "pablo-code-review prepare: a modified app.min.js is not counted next to app.js" \
  "$([ "$got" = '0 1' ] && echo 1 || echo 0)" \
  "exit and detect_files '$got', want '0 1'"

got="$(pr_detect bare 'Makefile' 'echo 2 > Makefile')"
pr_report "pablo-code-review prepare: a modified extensionless file is counted" \
  "$([ "$got" = '0 1' ] && echo 1 || echo 0)" \
  "exit and detect_files '$got', want '0 1'"

got="$(pr_detect renamein 'old.md' 'git mv old.md new.kt')"
pr_report "pablo-code-review prepare: a rename from old.md to new.kt counts one" \
  "$([ "$got" = '0 1' ] && echo 1 || echo 0)" \
  "exit and detect_files '$got', want '0 1'"

got="$(pr_detect renameout 'old.ts' 'git mv old.ts new.md')"
pr_report "pablo-code-review prepare: a rename from old.ts to new.md counts zero" \
  "$([ "$got" = '0 0' ] && echo 1 || echo 0)" \
  "exit and detect_files '$got', want '0 0'"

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
out="$(cd "$pr_nonascii" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/cafe-out" --references "$pr_refs" 2>&1)"
status=$?
got="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["files"][0]["path"])' \
  "$pr_root/cafe-out/cafe-main..feature-r1.work/manifest.json" 2>/dev/null)"
pr_report "pablo-code-review prepare: a non-ASCII path reaches the manifest" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'src/café.ts' ] && echo 1 || echo 0)" \
  "exit $status, files[0].path '$got', output $out"

pr_head_out="$pr_root/nonascii-head-out"
got="$(pr_detect nonascii-head 'café.ts' 'echo 2 > café.ts')"
head_line="$(grep -m1 '^diff --git ' "$pr_head_out/nonascii-head-main..feature-r1.work/diff.patch" 2>/dev/null)"
pr_report "pablo-code-review prepare: the range diff names a non-ASCII path without octal escapes" \
  "$([ "$got" = '0 1' ] && [ "$head_line" = 'diff --git a/café.ts b/café.ts' ] && echo 1 || echo 0)" \
  "exit and detect_files '$got', header '$head_line'"

# pr_outside is a directory that is not a repository: a range needs --repo from there.
pr_outside="$pr_root/outside"
mkdir -p "$pr_outside" "$pr_root/outside-out"
out="$(cd "$pr_outside" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/outside-out" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a range from outside a repository and without --repo is refused" \
  "$([ "$status" -eq 2 ] && [ "$out" = 'code-review: no repository for a range target: pass --repo DIR or run prepare inside the repository' ] && [ -z "$(ls -A "$pr_root/outside-out")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_root/outside-out")'"

git -C "$pr_repo" diff main..feature > "$pr_root/range-want.patch"
pr_repo_head="$(git -C "$pr_repo" rev-parse HEAD)"
mkdir "$pr_root/repo-out"
out="$(cd "$pr_outside" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/repo-out" --references "$pr_refs" --repo "$pr_repo" 2>&1)"
status=$?
pr_repo_work="$pr_root/repo-out/widget-main..feature-r1.work"
ok=1
cmp -s "$pr_repo_work/diff.patch" "$pr_root/range-want.patch" || ok=0
[ "$(pr_field "$pr_repo_work/manifest.json" worktree_head)" = "$pr_repo_head" ] || ok=0
pr_report "pablo-code-review prepare: --repo runs the range in the repository it names" \
  "$([ "$status" -eq 0 ] && [ "$ok" -eq 1 ] && echo 1 || echo 0)" \
  "exit $status, work dir holds '$(ls -A "$pr_repo_work" 2>&1)' and '$(ls -A "$pr_root/repo-out" 2>&1)', worktree_head '$(pr_field "$pr_repo_work/manifest.json" worktree_head)', want '$pr_repo_head', output '$out'"

mkdir "$pr_root/bad-repo-out"
out="$(cd "$pr_outside" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/bad-repo-out" --references "$pr_refs" --repo "$pr_outside" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: --repo on a directory that is not a repository is refused" \
  "$([ "$status" -eq 2 ] && [ "$out" = "code-review: the --repo directory is not a git repository: $pr_outside" ] && [ -z "$(ls -A "$pr_root/bad-repo-out")" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', out-dir holds '$(ls -A "$pr_root/bad-repo-out")'"

mkdir "$pr_root/repo-pr-out"
out="$(cd "$pr_repo" && env PATH="$FIX/pablo-code-review/gh/bin:$PATH" python3 "$code_review" prepare 'https://git.example.test/acme/widget/pull/12' --out-dir "$pr_root/repo-pr-out" --references "$pr_refs" --repo "$pr_repo" 2>&1)"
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
  (cd "$dir" && python3 "$code_review" prepare main..feature --out-dir "$pr_root/wb-$1-out" --references "$pr_refs" > /dev/null 2>&1)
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

# pablo-code-review parse: the refactor-planner report.
pr_rf="$FIX/pablo-code-review/reports/refactor-planner"
pr_rf_root="$(cd "$(mktemp -d)" && pwd -P)"

out="$(python3 "$code_review" parse --agent refactor-planner "$pr_rf/valid.md" 2>"$pr_rf_root/stderr")"
status=$?
printf '%s\n' "$out" > "$pr_rf_root/valid.json"
got="$(python3 -c 'import json, sys; print(",".join(r["severity"] for r in json.load(sys.stdin)["records"]))' < "$pr_rf_root/valid.json" 2>/dev/null)"
pr_report "pablo-code-review parse refactor-planner: candidates become LOW, unresolved become QUESTION" \
  "$([ "$status" -eq 0 ] && [ "$got" = "LOW,LOW,QUESTION" ] && echo 1 || echo 0)" \
  "exit $status, severities '$got', stderr $(cat "$pr_rf_root/stderr")"

got="$(pr_record "$pr_rf_root/valid.json" rf.RF-2 locations)"
pr_report "pablo-code-review parse refactor-planner: every anchored location is kept" \
  "$([ "$got" = '[{"end": 4, "path": "src/a.ts", "start": 4}, {"end": 12, "path": "src/b.ts", "start": 9}]' ] && echo 1 || echo 0)" \
  "got '$got'"

out="$(python3 "$code_review" parse --agent refactor-planner "$pr_rf/blocked-agent.md" 2>"$pr_rf_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse refactor-planner: the agent-shape BLOCKED is declined" \
  "$([ "$status" -eq 4 ] && [ "$got" = blocked ] && [ "$(cat "$pr_rf_root/stderr")" = "code-review: refactor-planner did not review: Missing: the selector's sealed value for \`diff\`" ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_rf_root/stderr")"

out="$(python3 "$code_review" parse --agent refactor-planner "$pr_rf/blocked-detect.md" 2>"$pr_rf_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' 2>/dev/null)"
pr_report "pablo-code-review parse refactor-planner: the detection-shape BLOCKED is declined" \
  "$([ "$status" -eq 4 ] && [ "$got" = blocked ] && [ "$(cat "$pr_rf_root/stderr")" = "code-review: refactor-planner did not review: - git diff main...HEAD failed: fatal: bad revision 'main...HEAD'" ] && echo 1 || echo 0)" \
  "exit $status, status '$got', stderr $(cat "$pr_rf_root/stderr")"

miscounted="$pr_rf/invalid-summary.md"
out="$(python3 "$code_review" parse --agent refactor-planner "$miscounted" 2>&1)"
status=$?
pr_report "pablo-code-review parse refactor-planner: a Summary miscount is rejected" \
  "$([ "$status" -eq 1 ] && [[ "$out" == "code-review: $miscounted:33: "*"Summary counts differ"* ]] && echo 1 || echo 0)" \
  "exit $status, output '$out'"

out="$(python3 "$code_review" parse --agent refactor-planner "$pr_rf/valid-none.md" 2>"$pr_rf_root/stderr")"
status=$?
got="$(printf '%s\n' "$out" | python3 -c 'import json, sys; doc = json.load(sys.stdin); print(doc["status"], len(doc["records"]))' 2>/dev/null)"
pr_report "pablo-code-review parse refactor-planner: a report with no candidates parses to reviewed with zero records" \
  "$([ "$status" -eq 0 ] && [ "$got" = 'reviewed 0' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', stderr $(cat "$pr_rf_root/stderr")"

# pr_rf_variant <name> <label> <python statements over the line list L of valid.md> <line> <message>: the variant is rejected at that line with that message.
pr_rf_variant() {
  want "pablo-code-review parse refactor-planner: $2" || return 0
  local file="$pr_rf_root/variant-$1.md" variant_out variant_status
  python3 - "$pr_rf/valid.md" "$file" "$3" <<'PY'
import sys
src, dst, code = sys.argv[1:]
L = open(src).read().split("\n")
exec(code)
open(dst, "w").write("\n".join(L))
PY
  variant_out="$(python3 "$code_review" parse --agent refactor-planner "$file" 2>&1)"
  variant_status=$?
  pr_report "pablo-code-review parse refactor-planner: $2" \
    "$([ "$variant_status" -eq 1 ] && [ "$variant_out" = "code-review: $file:$4: $5" ] && echo 1 || echo 0)" \
    "exit $variant_status, output '$variant_out'"
}
pr_rf_variant title "a title line that is not the Refactor Candidates heading is rejected" \
  'L[0] = "# Refactor Candidates: feature/pay-totals"' 1 \
  'the first line is `## Refactor Candidates: <context>`'
pr_rf_variant scope-order "Scope bullets out of template order are rejected" \
  'L[4], L[5] = L[5], L[4]' 5 \
  'Scope holds, in order: Diff, Files in scope, Coverage, Out of language scope, and optionally Out of contract'
pr_rf_variant area "an Area line in a diff-mode Scope is rejected" \
  'L[3] = "- Area: src/ | Base: main"' 4 \
  'the Area line belongs to area mode; a diff-mode Scope opens with `- Diff:`'
pr_rf_variant bullet-order "candidate bullets out of order are rejected" \
  'L[11], L[12] = L[12], L[11]' 12 \
  'a block holds the bullets Evidence, Anchored in scope, Gate, Refactor direction, in that order'
pr_rf_variant anchor-token "a backticked token in Anchored in scope that is not a location is rejected" \
  'L[12] = "- Anchored in scope: `src/pay.ts:30-32` and `InvoiceLine` (added hunk)"' 13 \
  'every backticked token of Anchored in scope is `path:lines`, `InvoiceLine` is not'
pr_rf_variant priority-basis "a Priority basis line is rejected in diff mode" \
  'L.insert(16, "- Priority basis: two copies")' 17 \
  'a diff-mode report has no Priority basis line'
pr_rf_variant rf-numbering "candidates that skip an RF number are rejected" \
  'L[17] = L[17].replace("[RF-2]", "[RF-3]")' 18 \
  'candidates are numbered RF-1..RF-n, this one should be RF-2'
pr_rf_variant rf-u-numbering "unresolved entries that skip an RF-U number are rejected" \
  'L[24] = L[24].replace("[RF-U1]", "[RF-U2]")' 25 \
  'unresolved entries are numbered RF-U1..RF-Un, this one should be RF-U1'
pr_rf_variant rf-u-backwards-range "a backwards range in an unresolved entry is rejected" \
  'L[24] = L[24].replace("src/new-util.ts:5", "src/a.ts:20-10")' 25 \
  'the range ends before it starts: src/a.ts:20-10'
pr_rf_variant none-alone "a (none) entry beside real entries is rejected" \
  'L.insert(26, "- (none)")' 27 \
  '`- (none)` stands alone'
pr_rf_variant summary-trailing "a line after the Summary is rejected" \
  'L.insert(len(L) - 1, "trailing prose")' 34 \
  'nothing follows the Summary line'

detail="$pr_rf_root/detail.md"
python3 - "$pr_rf/valid.md" "$detail" <<'PY'
import sys
src, dst = sys.argv[1:]
L = open(src).read().split("\n")
L[4] = "- Files in scope: 4 (3 code: src/pay.ts) | Context files read (1-hop): 2 (src/order.ts)"
open(dst, "w").write("\n".join(L))
PY
out="$(python3 "$code_review" parse --agent refactor-planner "$detail" 2>"$pr_rf_root/detail-stderr")"
status=$?
printf '%s\n' "$out" > "$pr_rf_root/detail.json"
pr_report "pablo-code-review parse refactor-planner: a parenthetical detail after either Files in scope counter keeps the report" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_rf_root/valid.json" "$pr_rf_root/detail.json" && echo 1 || echo 0)" \
  "exit $status, records differ from the valid fixture, stderr $(cat "$pr_rf_root/detail-stderr")"

pr_rf_variant scope-detail-nested "a nested parenthesis in a Files in scope detail is rejected" \
  'L[4] = "- Files in scope: 4 (3 code: a (b)) | Context files read (1-hop): 2 (src/order.ts)"' 5 \
  'Scope holds, in order: Diff, Files in scope, Coverage, Out of language scope, and optionally Out of contract'

rm -rf "$pr_rf_root"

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
  for file in code-reviewer code-qa refactor-planner; do
    sed "s#@WORK@#$dir#g" "$pr_pipe/$file.md" > "$dir/$file.md"
  done
  echo "$dir"
}
# pr_work4 <name>: a copy of the pipeline work dir whose manifest names a fourth agent; prints its path.
pr_work4() {
  local dir
  dir="$(pr_work "$1")"
  python3 - "$dir/manifest.json" <<'PY'
import json, sys
path = sys.argv[1]
doc = json.load(open(path))
doc["agents"] = ["code-reviewer", "code-qa", "refactor-planner", "tests-reviewer"]
open(path, "w").write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
  sed "s#@WORK@#$dir#g" "$FIX/pablo-code-review/pipeline-four/tests-reviewer.md" > "$dir/tests-reviewer.md"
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
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/non-utf8-diff.out")" = 'code-review: collect ok; records: 15; groups: 3' ] && [ -e "$dir/records.json" ] && echo 1 || echo 0)" \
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
cp "$FIX/pablo-code-review/reports/refactor-planner/valid-none.md" "$dir/refactor-planner.md"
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
mate="$(pr_group_of "$dir/groups.json" qa.F1)"
pr_report "pablo-code-review collect: an FYI is never grouped" \
  "$([ "$status" -eq 0 ] && [ "$fyi" = none ] && [ "$mate" = qa.F1,rf.RF-1,qa.F3 ] && echo 1 || echo 0)" \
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

# pr_agent_field <records.json> <agent> <field>: one field of an agent's entry.
pr_agent_field() {
  python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["agents"][sys.argv[2]][sys.argv[3]])' "$@" 2>/dev/null
}

dir="$(pr_work no-code)"
cp "$FIX/pablo-code-review/diffs/no-code.patch" "$dir/diff.patch"
cp "$FIX/pablo-code-review/reports/refactor-planner/valid-none.md" "$dir/refactor-planner.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/no-code.out" 2>&1
status=$?
got="$(pr_agent_field "$dir/records.json" refactor-planner status)"
pr_report "pablo-code-review collect: a diff with no code file means the refactor-planner is not applicable" \
  "$([ "$status" -eq 0 ] && [ "$got" = not_applicable ] && echo 1 || echo 0)" \
  "exit $status, status '$got', output $(cat "$pr_c_root/no-code.out")"

dir="$(pr_work no-code-rows)"
cp "$FIX/pablo-code-review/diffs/no-code.patch" "$dir/diff.patch"
python3 "$code_review" collect "$dir" > "$pr_c_root/no-code-rows.out" 2>&1
status=$?
pr_report "pablo-code-review collect: a refactor-planner row on a diff with no code file is rejected" \
  "$([ "$status" -eq 1 ] && [ "$(cat "$pr_c_root/no-code-rows.out")" = "code-review: $dir/refactor-planner.md:11: the diff holds no code file and the report still has rows" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/no-code-rows.out")"

for lang in java scala kotlin; do
  dir="$(pr_work "$lang")"
  cp "$FIX/pablo-code-review/diffs/$lang.patch" "$dir/diff.patch"
  python3 "$code_review" collect "$dir" > "$pr_c_root/$lang.out" 2>&1
  status=$?
  got="$(pr_agent_field "$dir/records.json" refactor-planner status)"
  pr_report "pablo-code-review collect: a $lang file keeps the refactor-planner applicable" \
    "$([ "$status" -eq 0 ] && [ "$got" = reviewed ] && echo 1 || echo 0)" \
    "exit $status, status '$got', output $(cat "$pr_c_root/$lang.out")"
done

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
cp "$pr_rf/invalid-summary.md" "$dir/refactor-planner.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/malformed.out" 2>&1
status=$?
pr_report "pablo-code-review collect: one line per malformed report, in agent order" \
  "$([ "$status" -eq 1 ] && [ "$(wc -l < "$pr_c_root/malformed.out")" -eq 3 ] && [ "$(cut -d: -f1-2 "$pr_c_root/malformed.out" | sed "s#$dir/##" | paste -sd, -)" = "code-review: code-reviewer.md,code-review: code-qa.md,code-review: refactor-planner.md" ] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/malformed.out")"

dir="$(pr_work declined)"
cp "$pr_cr/no-changes.md" "$dir/code-reviewer.md"
cp "$pr_rf/blocked-agent.md" "$dir/refactor-planner.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/declined.out" 2>&1
status=$?
want="$(printf 'code-review: code-reviewer did not review: No changes to review.\ncode-review: refactor-planner did not review: Missing: the selector'"'"'s sealed value for `diff`')"
pr_report "pablo-code-review collect: a declined review is exit 4" \
  "$([ "$status" -eq 4 ] && [ "$(cat "$pr_c_root/declined.out")" = "$want" ] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/declined.out")"

dir="$(pr_work renamed)"
mv "$dir/diff.patch" "$dir/changes.patch"
sed -i.bak 's#diff.patch#changes.patch#' "$dir/manifest.json" "$dir/code-reviewer.md" "$dir/code-qa.md" && rm "$dir"/*.bak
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

dir="$(pr_work summary)"
python3 "$code_review" collect "$dir" > "$pr_c_root/summary.out" 2>&1
status=$?
got="$(pr_agent_field "$dir/records.json" refactor-planner summary) | $(pr_agent_field "$dir/records.json" code-qa verdict) | $(pr_agent_field "$dir/records.json" code-reviewer verdict)"
pr_report "pablo-code-review collect: the refactor-planner summary counts candidates and unresolved" \
  "$([ "$status" -eq 0 ] && [ "$got" = '1 candidates, 1 unresolved | BLOCK | NEEDS WORK' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/summary.out")"

got="$(pr_agent_field "$pr_c_root/no-code/records.json" refactor-planner summary)"
pr_report "pablo-code-review collect: the not applicable refactor-planner says why" \
  "$([ "$got" = 'not applicable (no code file in the diff)' ] && echo 1 || echo 0)" \
  "got '$got'"

dir="$(pr_work full)"
python3 "$code_review" collect "$dir" > "$pr_c_root/full.out" 2>&1
status=$?
order="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(open(sys.argv[1]))["records"]))' "$dir/records.json")"
numbered="$(python3 -c 'import json, sys; print(";".join(g["group"] + "=" + ",".join(m["key"] for m in g["members"]) for g in json.load(open(sys.argv[1]))["groups"]))' "$dir/groups.json")"
pr_report "pablo-code-review collect: the pipeline fixture matches EXPECTED.txt" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/full.out")" = 'code-review: collect ok; records: 15; groups: 3' ] && [ "$order" = 'cr.F4,qa.Q1,rf.RF-U1,qa.C1,qa.F2,cr.F2,cr.F3,cr.F1,qa.F1,rf.RF-1,qa.F3,qa.C3,qa.Q2,cr.F5,cr.D1' ] && [ "$numbered" = 'g1=qa.Q1,rf.RF-U1;g2=qa.F2,cr.F2;g3=qa.F1,rf.RF-1,qa.F3' ] && echo 1 || echo 0)" \
  "exit $status, records '$order', groups '$numbered', output $(cat "$pr_c_root/full.out")"

dir="$(pr_work4 missing-fourth)"
rm "$dir/tests-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/missing-fourth.out" 2>&1
status=$?
pr_report "pablo-code-review collect: a manifest naming a fourth agent with no report of it is an environment error" \
  "$([ "$status" -eq 2 ] && [[ "$(cat "$pr_c_root/missing-fourth.out")" == "code-review: cannot read $dir/tests-reviewer.md: "* ]] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/missing-fourth.out")"

dir="$(pr_work4 declined-fourth)"
cp "$pr_tr/no-tests.md" "$dir/tests-reviewer.md"
python3 "$code_review" collect "$dir" > "$pr_c_root/declined-fourth.out" 2>&1
status=$?
pr_report "pablo-code-review collect: a declined fourth report is exit 4 with its line" \
  "$([ "$status" -eq 4 ] && [ "$(cat "$pr_c_root/declined-fourth.out")" = 'code-review: tests-reviewer did not review: No tests to review.' ] && [ ! -e "$dir/records.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/declined-fourth.out")"

dir="$(pr_work4 demote-fourth)"
python3 "$code_review" collect "$dir" > "$pr_c_root/demote-fourth.out" 2>&1
status=$?
got="$(pr_record "$dir/records.json" tr.F1 severity) $(pr_record "$dir/records.json" tr.F1 demoted_from) $(pr_record "$dir/records.json" tr.F2 severity) $(pr_record "$dir/records.json" tr.F2 demoted_from)"
pr_report "pablo-code-review collect: a tests-reviewer finding outside the diff becomes a question" \
  "$([ "$status" -eq 0 ] && [ "$got" = '"QUESTION" "BLOCK" "HIGH" null' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/demote-fourth.out")"

dir="$(pr_work4 four)"
python3 "$code_review" collect "$dir" > "$pr_c_root/four.out" 2>&1
status=$?
keys="$(python3 -c 'import json, sys; print(",".join(r["key"] for r in json.load(open(sys.argv[1]))["records"]))' "$dir/records.json")"
got="$(python3 -c 'import json, sys; doc = json.load(open(sys.argv[1])); print(doc["agents"]["tests-reviewer"]["verdict"] + "|" + str(doc["residual_risk"].get("tests-reviewer")))' "$dir/records.json" 2>/dev/null)"
pr_report "pablo-code-review collect: a round that dispatched four agents collects the fourth report" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/four.out")" = 'code-review: collect ok; records: 17; groups: 3' ] && [[ ",$keys," == *,tr.F1,* ]] && [[ ",$keys," == *,tr.F2,* ]] && [ "$got" = 'UNSOUND|Residual risk: src/new-util.ts changed with no test that a mutation of it reddens.' ] && echo 1 || echo 0)" \
  "exit $status, keys '$keys', got '$got', output $(cat "$pr_c_root/four.out")"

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
  "$([ "$status" -eq 0 ] && [ "$got" = 'B1,H1,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4,F1,F2' ] && echo 1 || echo 0)" \
  "exit $status, ids '$got', output $(cat "$pr_c_root/fin-ids.out")"

got="$(pr_json "$dir/items.json" 'doc["verdict"] + " " + ",".join(f"{k}={v}" for k, v in doc["counts"].items())')"
pr_report "pablo-code-review finalize: the verdict comes from final severities" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-ids.out")" = 'code-review: finalize ok; items: 13; verdict: BLOCK' ] && [ "$got" = 'BLOCK BLOCK=1,FYI=2,GAP=2,HIGH=1,LOW=2,MEDIUM=0,NIT=1,QUESTION=4' ] && echo 1 || echo 0)" \
  "exit $status, got '$got', output $(cat "$pr_c_root/fin-ids.out")"

pr_inv="$FIX/pablo-code-review/pipeline/invalid"
# pr_rejected <label> <invalid merge file> <expected stderr, one line per violation>: finalize exits 1 with exactly those lines and writes nothing.
pr_rejected() {
  local label="$1" file="$2" want="$3" dir
  want "pablo-code-review finalize: $4" || return 0
  dir="$(pr_collected "fin-$label" "$pr_inv/$file")"
  python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-$label.out" 2>&1
  status=$?
  pr_report "pablo-code-review finalize: $4" \
    "$([ "$status" -eq 1 ] && [ "$(cat "$pr_c_root/fin-$label.out")" = "$want" ] && [ ! -e "$dir/items.json" ] && [ ! -e "$dir/interpretation.template.json" ] && echo 1 || echo 0)" \
    "exit $status, output $(cat "$pr_c_root/fin-$label.out")"
}

# pr_no_groups <name>: a copy of the no-groups work dir; prints its path.
pr_no_groups() {
  mkdir -p "$pr_c_root/$1"
  cp "$FIX"/pablo-code-review/pipeline/no-groups.work/*.json "$pr_c_root/$1/"
  echo "$pr_c_root/$1"
}
# pr_four <name> <fixture dir>: a copy of a hand-built four-agent work dir; prints its path.
pr_four() {
  mkdir -p "$pr_c_root/$1"
  cp "$FIX"/pablo-code-review/pipeline-four/"$2"/*.json "$pr_c_root/$1/"
  echo "$pr_c_root/$1"
}

got="$(pr_json "$pr_c_root/fin-ids/items.json" '";".join(n["node"] + ":" + n["path"] + ":" + ",".join(n["ids"]) for n in doc["nodes"])')"
pr_report "pablo-code-review finalize: one node per non-deleted file lists the ids on it" \
  "$([ "$got" = 'n1:src/new-util.ts:N1,Q1,Q2;n2:src/order.ts:H1,L1,G1;n3:src/pay.ts:B1,L2' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(pr_json "$pr_c_root/fin-ids/items.json" 'doc["agents"] == json.load(open(sys.argv[1].replace("/items.json", "/records.json")))["agents"]')"
pr_report "pablo-code-review finalize: items.json carries the agents of records.json" \
  "$([ "$got" = 'True' ] && echo 1 || echo 0)" \
  "got '$got'"

got="$(pr_json "$pr_c_root/fin-ids/interpretation.template.json" 'doc == {
    "schema": "pablo-code-review/interpretation/v1",
    "objectives": [],
    "mermaid": {"nodes": {"n1": "", "n2": "", "n3": ""}, "edges": []},
    "items": {i: {"explanation": "", "example": None, "fix": None, "draft": None, "existing_comment": None} for i in "B1,H1,L1,L2,N1,G1,G2,Q1,Q2,Q3,Q4".split(",")},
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
    for i in doc["items"] if i["id"] == "H1")')"
want="$(pr_record "$pr_c_root/fin-ids/records.json" cr.F2 title | tr -d '"')"
pr_report "pablo-code-review finalize: a merged subset takes the highest severity and the lead title" \
  "$([ "$got" = "HIGH;code-qa,code-reviewer;src/order.ts:12;qa.F2,cr.F2;$want" ] && echo 1 || echo 0)" \
  "got '$got', want title '$want'"

got="$(pr_json "$pr_c_root/fin-ids/items.json" '(
    [i["locations"] for i in doc["items"] if i["id"] == "B1"]
    == [[{"path": "src/pay.ts", "start": 30, "end": 30}, {"path": "src/pay.ts", "start": 30, "end": 32}, {"path": "src/pay.ts", "start": 44, "end": 44}]]
    and [i["merge_reason"] for i in doc["items"] if i["id"] in ("B1", "L1")]
    == ["The retry smell is the cause of the double charge; the logging gap is separate.", None]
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

item = merged(record("cr.F1", "code-reviewer", "QUESTION", "HIGH"), record("rf.RF-U1", "refactor-planner", "QUESTION"))
print(item.severity, item.demoted_from, item.title)
item = merged(record("qa.F1", "code-qa", "LOW"), record("rf.RF-1", "refactor-planner", "LOW"))
print(item.title, item.sources)
only = lambda *names: verdict(tuple(number(tuple(
    apply_merge(tuple(record(f"qa.F{n}", "code-qa", name) for n, name in enumerate(names)), (), {"schema": "pablo-code-review/merge/v1", "decisions": []})
))))[0]
print(only("HIGH", "FYI"), only("MEDIUM", "FYI", "FYI"), only("FYI"), only("BLOCK", "HIGH"))
PY
)"
pr_report "pablo-code-review finalize: a merged item keeps the lead's demoted_from; the verdict ignores MEDIUM and FYI" \
  "$([ "$got" = "$(printf 'QUESTION HIGH cr.F1\nqa.F1 (%s)\nNEEDS WORK PASS PASS BLOCK' "'code-qa', 'refactor-planner'")" ] && echo 1 || echo 0)" \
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
    "refactor-planner": {"status": "reviewed", "summary": "0 candidates, 0 unresolved"},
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
    "refactor-planner": {"status": "reviewed", "summary": "0 candidates, 0 unresolved"},
}
print(verdict(items, agents)[0])
PY
)"
pr_report "pablo-code-review finalize: a three-agent round with no tests-reviewer report keeps its PASS" \
  "$([ "$got" = "PASS" ] && echo 1 || echo 0)" \
  "got '$got'"

pr_rejected several merge-several.json \
  'code-review: merge.json: g1: qa.F9 is not a member of g1
code-review: merge.json: g2: cr.F2 is in no subset
code-review: merge.json: g3: subset 1 holds more than one record of code-qa: qa.F1, qa.F3' \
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

dir="$(pr_no_groups fin-nogroups-empty)"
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

dir="$(pr_no_groups fin-nogroups)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-nogroups.out" 2>&1
status=$?
pr_report "pablo-code-review finalize: no groups and no merge.json is accepted" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-nogroups.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/fin-nogroups.out")"

dir="$(pr_collected fin-nomerge)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-nomerge.out" 2>&1
status=$?
pr_report "pablo-code-review finalize: groups without merge.json are rejected" \
  "$([ "$status" -eq 1 ] && [ "$(cat "$pr_c_root/fin-nomerge.out")" = 'code-review: groups.json holds 3 candidate groups: merge.json is required' ] && [ ! -e "$dir/items.json" ] && echo 1 || echo 0)" \
  "exit $status, output $(cat "$pr_c_root/fin-nomerge.out")"

pr_rejected missing-member merge-missing-member.json \
  'code-review: merge.json: g2: cr.F2 is in no subset' \
  "a member left out is rejected"

pr_rejected invented-key merge-invented-key.json \
  'code-review: merge.json: g2: qa.F9 is not a member of g2' \
  "a key outside the group is rejected"

pr_rejected same-source merge-same-source.json \
  'code-review: merge.json: g3: subset 1 holds more than one record of code-qa: qa.F1, qa.F3' \
  "two records of one agent in a subset are rejected"

pr_rejected two-subsets merge-two-subsets.json \
  'code-review: merge.json: g1: qa.Q1 is in two subsets' \
  "a member in two subsets is rejected"

pr_rejected empty-subset merge-empty-subset.json \
  'code-review: merge.json: g1: subset 3 is empty' \
  "an empty subset is rejected"

pr_rejected groups merge-groups.json \
  'code-review: merge.json: g1: decided twice
code-review: merge.json: g3: has no decision
code-review: merge.json: g9: unknown group' \
  "a group with no decision, decided twice or unknown is rejected, all reported sorted"

pr_rejected bad-reason merge-bad-reason.json \
  'code-review: merge.json: g1: reason must be one non-empty line
code-review: merge.json: g2: reason must be one non-empty line' \
  "an empty or multi-line reason is rejected"

pr_rejected top-level merge-top-level.json \
  'code-review: merge.json: schema must be "pablo-code-review/merge/v1"
code-review: merge.json: unknown key notes' \
  "a wrong schema or an unknown top-level key is rejected"

pr_rejected no-decisions merge-no-decisions.json \
  'code-review: merge.json: missing key decisions' \
  "a missing top-level key is rejected"

pr_rejected shape merge-shape.json \
  'code-review: merge.json: decisions[1]: must be {"group": <string>, "items": [[<record key>, ...], ...], "reason": <string>}
code-review: merge.json: decisions[2]: must be {"group": <string>, "items": [[<record key>, ...], ...], "reason": <string>}
code-review: merge.json: g1: has no decision
code-review: merge.json: g2: has no decision' \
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

dir="$(pr_four fin-mixed-merge merge.work)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-mixed-merge.out" 2>&1
status=$?
got="$(pr_json "$dir/items.json" '"|".join(i["id"] + ":" + i["severity"] + ":" + ",".join(i["sources"]) + ":" + i["location"] + ":" + ",".join(m["key"] for m in i["members"]) for i in doc["items"])')"
pr_report "pablo-code-review finalize: a subset mixing a tests-reviewer record with another agent's names both sources; a lone tests-reviewer subset keeps its tier" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-mixed-merge.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && [ "$got" = 'H1:HIGH:tests-reviewer:src/order.ts:13:tr.F2|M1:MEDIUM:code-qa,tests-reviewer:src/order.ts:10-14:qa.F1,tr.F1' ] && echo 1 || echo 0)" \
  "exit $status, items '$got', output $(cat "$pr_c_root/fin-mixed-merge.out")"

# The same records under a three-agent manifest: the round dispatched no tests-reviewer, so nothing gates the verdict.
dir="$(pr_four fin-four-gate gate.work)"
python3 "$code_review" finalize "$dir" > "$pr_c_root/fin-four-gate.out" 2>&1
status=$?
counts="$(pr_json "$dir/items.json" '"BLOCK=" + str(doc["counts"]["BLOCK"]) + ",HIGH=" + str(doc["counts"]["HIGH"]) + ",MEDIUM=" + str(doc["counts"]["MEDIUM"]) + ",LOW=" + str(doc["counts"]["LOW"]) + ",NIT=" + str(doc["counts"]["NIT"]) + ",GAP=" + str(doc["counts"]["GAP"]) + ",QUESTION=" + str(doc["counts"]["QUESTION"]) + ",FYI=" + str(doc["counts"]["FYI"])')"
three="$(pr_four fin-three-gate gate.work)"
python3 - "$three/records.json" <<'PY'
import json, sys
path = sys.argv[1]
doc = json.load(open(path))
del doc["agents"]["tests-reviewer"]
json.dump(doc, open(path, "w"), indent=2, sort_keys=True)
PY
python3 "$code_review" finalize "$three" > "$pr_c_root/fin-three-gate.out" 2>&1
status2=$?
pr_report "pablo-code-review finalize: an UNSOUND tests-reviewer round with no BLOCK or HIGH item is NEEDS WORK" \
  "$([ "$status" -eq 0 ] && [ "$(cat "$pr_c_root/fin-four-gate.out")" = 'code-review: finalize ok; items: 2; verdict: NEEDS WORK' ] && [ "$counts" = 'BLOCK=0,HIGH=0,MEDIUM=1,LOW=1,NIT=0,GAP=0,QUESTION=0,FYI=0' ] && [ "$status2" -eq 0 ] && [ "$(cat "$pr_c_root/fin-three-gate.out")" = 'code-review: finalize ok; items: 2; verdict: PASS' ] && echo 1 || echo 0)" \
  "exit $status/$status2, counts '$counts', outputs $(cat "$pr_c_root/fin-four-gate.out") / $(cat "$pr_c_root/fin-three-gate.out")"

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
  'doc["items"]["B1"]["draft"] += "\n```ts\nx\n```"' \
  'code-review: interpretation.json: items.B1.draft: a fenced code block needs an item with exactly one location that carries a line'

pr_render_rejected block-no-location "a fenced block on an item with no location is rejected" \
  'doc["items"]["Q4"]["draft"] += "\n```ts\nx\n```"' \
  'code-review: interpretation.json: items.Q4.draft: a fenced code block needs an item with exactly one location that carries a line'

pr_validate_is block-whole-file "a fenced block on an item with a whole-file location is rejected" \
  'next(i for i in items_doc["items"] if i["id"] == "L2")["locations"] = [{"path": "src/pay.ts", "start": None, "end": None}]' \
  'interpretation.json: items.L2.draft: a fenced code block needs an item with exactly one location that carries a line'

pr_render_rejected unfetched-comment "an existing_comment id that comments.json does not hold is rejected" \
  'doc["items"]["H1"]["existing_comment"] = 9999' \
  'code-review: interpretation.json: items.H1.existing_comment: comment id 9999 is not in comments.json'

pr_render_rejected comments-absent "an existing_comment is rejected when comments.json is absent" \
  'import os; os.remove(os.path.join(os.path.dirname(path), "comments.json"))' \
  'code-review: interpretation.json: items.H1.existing_comment: must be null when comments.json is absent or not checked'

pr_validate_is comments-not-checked "an existing_comment is rejected when comments.json was not checked" \
  'comments["status"] = "not_checked"; comments["comments"] = []' \
  'interpretation.json: items.H1.existing_comment: must be null when comments.json is absent or not checked'

pr_render_rejected no-plus-one "an already-raised draft must open with +1" \
  'doc["items"]["H1"]["draft"] = "Could we rethrow after logging?"' \
  'code-review: interpretation.json: items.H1.draft: must start with "+1" when existing_comment is set'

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
  for file in code-reviewer code-qa refactor-planner; do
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

# A round that dispatched four agents: both reports name the fourth one and print its findings, its gaps and its test rows.
pr_four_golden="$FIX/pablo-code-review/pipeline-four/expected-report.md"
pr_four_all_golden="$FIX/pablo-code-review/pipeline-four/expected-report-all.md"
pr_four_findings_golden="$FIX/pablo-code-review/pipeline-four/expected-findings.md"
pr_four_agents="- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, tests-reviewer UNSOUND, refactor-planner 1 candidates, 1 unresolved"
# pr_pipeline4 <name> [seed]: a four-agent copy of the pipeline fixture at $pr_c_root/<name>/w goes through collect, finalize and render, then findings; the report lands in $pr_c_root/<name>/acme-widget-pr12-r1.md, the findings in its -findings.md and render's output in $pr_c_root/<name>/render.out.
pr_pipeline4() {
  local out="$pr_c_root/$1" work seed="${2:-0}"
  mkdir -p "$out"
  work="$(pr_work4 "$1/w")"
  cp "$pr_merge" "$work/merge.json"
  env PYTHONHASHSEED="$seed" python3 "$code_review" collect "$work" > /dev/null 2>&1 &&
    env PYTHONHASHSEED="$seed" python3 "$code_review" finalize "$work" > /dev/null 2>&1 &&
    cp "$FIX/pablo-code-review/pipeline-four/interpretation.json" "$work"/ &&
    env PYTHONHASHSEED="$seed" python3 "$code_review" render "$work" > "$out/render.out" 2>&1 &&
    env PYTHONHASHSEED="$seed" python3 "$code_review" findings "$work" > /dev/null 2>&1
}

pr_pipeline4 golden-four
status=$?
pr_p4="$pr_c_root/golden-four"
pr_rep4="$pr_p4/acme-widget-pr12-r1.md"
pr_report "pablo-code-review render: the report of a four-agent round equals its golden" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_rep4" "$pr_four_golden" && echo 1 || echo 0)" \
  "exit $status, $(diff "$pr_four_golden" "$pr_rep4" 2>&1 | head -10)"
pr_found4="$pr_p4/acme-widget-pr12-r1-findings.md"
pr_report "pablo-code-review findings: the findings report of a four-agent round equals its golden" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_found4" "$pr_four_findings_golden" && echo 1 || echo 0)" \
  "exit $status, $(diff "$pr_four_findings_golden" "$pr_found4" 2>&1 | head -10)"
pr_report "pablo-code-review render: both reports of a four-agent round name tests-reviewer with its verdict, between code-qa and refactor-planner" \
  "$(grep -qxF -- "$pr_four_agents" "$pr_rep4" && grep -qxF -- "$pr_four_agents" "$pr_found4" && echo 1 || echo 0)" \
  "report: $(grep -n '^- Agents' "$pr_rep4" 2>&1), findings: $(grep -n '^- Agents' "$pr_found4" 2>&1)"

# --show widens a four-agent round the way it widens a three-agent one.
pr_p4_all="$pr_c_root/golden-four-all"
mkdir -p "$pr_p4_all"
cp -R "$pr_p4/w" "$pr_p4_all/w"
env PYTHONHASHSEED=0 python3 "$code_review" render "$pr_p4_all/w" --show "$pr_show_all" > "$pr_p4_all/render.out" 2>&1
status=$?
pr_rep4_all="$pr_p4_all/acme-widget-pr12-r1.md"
pr_report "pablo-code-review render: --show brings every tier back on a four-agent round and the widened report equals its golden" \
  "$([ "$status" -eq 0 ] && cmp -s "$pr_rep4_all" "$pr_four_all_golden" && echo 1 || echo 0)" \
  "exit $status, $(diff "$pr_four_all_golden" "$pr_rep4_all" 2>&1 | head -10)"

# pr_four_rows <name>: the four-agent round at $pr_c_root/<name>/w with one tests-reviewer test row and one tests-reviewer gap added to its items.json, in the shape the parser gives them; prints the work dir.
pr_four_rows() {
  mkdir -p "$pr_c_root/$1"
  cp -R "$pr_p4/w" "$pr_c_root/$1/w"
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

dir="$(pr_four_rows four-rows)"
out="$(python3 "$code_review" findings "$dir" 2>&1)"
status=$?
found="$pr_c_root/four-rows/acme-widget-pr12-r1-findings.md"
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
  "$([ "$(grep -cxF -- 'Suggested fix:' "$pr_rep" 2>/dev/null)" = 4 ] && pr_has 'const requestId = idempotencyKey(order.id);' && echo 1 || echo 0)" "fix block missing"
pr_report "pablo-code-review render: an item whose location is outside the diff carries no fragment" \
  "$([ "$(awk '/^### Q3 QUESTION/,/^### Q4 QUESTION/' "$pr_rep_all" | grep -cx '```')" = 0 ] && echo 1 || echo 0)" "fragment present"
pr_report "pablo-code-review render: the default tiers leave the lower ones out and name them at the end" \
  "$([ "$(grep -cx '^### B1 BLOCK pay.ts:30-32: a retry after a gateway timeout charges the card twice' "$pr_rep")" = 1 ] && ! grep -qx '### L1 LOW order.ts:15: Branch a | b can be one lookup' "$pr_rep" && pr_has '## Not shown' && pr_has '- LOW: 2 items (L1, L2); ask "show the LOW items"' && pr_has '- NIT: 1 item (N1); ask "show the NIT items"' && pr_has '- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"' && echo 1 || echo 0)" "tier filter did not hold"
pr_report "pablo-code-review render: the machine half of the round is written beside the report" \
  "$([ -f "$pr_g/acme-widget-pr12-r1.items.json" ] && [ "$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["items"]))' "$pr_g/acme-widget-pr12-r1.items.json")" = 11 ] && ! grep -q '^items: ' "$pr_rep" && echo 1 || echo 0)" "machinery file missing or the header still carries the items"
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
  "$(pr_has 'Already raised by jdoe (https://git.example.test/acme/widget/pull/12#discussion_r9001, open)' && echo 1 || echo 0)" "line missing"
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
doc["items"]["H1"]["existing_comment"] = None' \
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
    verdict = re.fullmatch(r"# Verdict: (BLOCK|HIGH|NEEDS WORK|PASS|[A-Z ]+) \(1 block, 1 high, 0 medium, 2 low, 1 nit, 2 gap, 4 question; FYI not counted: 2\)", first)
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
  "| B1 | BLOCK | [pay.ts:30-32]($pr_blob/src/pay.ts#L30-L32) (+2) | code-qa, refactor-planner | a retry after a gateway timeout charges the card twice |" \
  "Locations: [pay.ts:30]($pr_blob/src/pay.ts#L30), [pay.ts:30-32]($pr_blob/src/pay.ts#L30-L32), [pay.ts:44]($pr_blob/src/pay.ts#L44)" \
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
  "| B1 | BLOCK | pay.ts:30-32 (+2) | code-qa, refactor-planner | a retry after a gateway timeout charges the card twice |" \
  "Locations: pay.ts:30, pay.ts:30-32, pay.ts:44"
pr_report "pablo-code-review render: a round with no web URL has no link in the report" \
  "$([ "$status" -eq 0 ] && ! grep -q '](http' "$pr_vrep" && echo 1 || echo 0)" "a link was written"
pr_variant_has short-collision "two paths of the report with the same file name show their directory in the tables, the heading, the Locations line and the diagram" \
  'item = next(i for i in items_doc["items"] if i["id"] == "H1"); item["location"] = "lib/order.ts:12"; item["locations"] = [{"path": "lib/order.ts", "start": 10, "end": 14}, {"path": "lib/order.ts", "start": 12, "end": 12}]' \
  "| H1 | HIGH | [lib/order.ts:12]($pr_blob/lib/order.ts#L12) (+1) | code-qa, code-reviewer | The catch block returns an empty total |" \
  "| G1 | GAP | [src/order.ts:10]($pr_blob/src/order.ts#L10) | code-qa | checkout with a discount code is tested, the discount above the subtotal is not |" \
  "### H1 HIGH lib/order.ts:12: The catch block returns an empty total" \
  "### G1 GAP src/order.ts:10: checkout with a discount code is tested, the discount above the subtotal is not" \
  "Locations: [lib/order.ts:10-14]($pr_blob/lib/order.ts#L10-L14), [lib/order.ts:12]($pr_blob/lib/order.ts#L12)" \
  '  n2["src/order.ts: order total calculation (H1, L1, G1)"]'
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
  "$(grep -q 'breaks: true' "$pr_html" && grep -qx '^Sources: code-qa #1 (BLOCK); refactor-planner RF-1 (P1)$' "$pr_rep" && grep -q '^Locations: \[pay.ts:30\]' "$pr_rep" && echo 1 || echo 0)" "line break handling missing"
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

pr_variant_has agents-not-applicable "the agents line says refactor-planner is not applicable" \
  'items_doc["agents"]["refactor-planner"]["summary"] = "not applicable (no code file in the diff)"' \
  '- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, refactor-planner not applicable (no code file in the diff)'

pr_variant_golden edges-reversed "edges are written sorted by node index whatever their order in the interpretation" \
  'doc["mermaid"]["edges"].reverse()'

pr_variant_golden items-reversed "items are written sorted by severity and id whatever their order in items.json" \
  'items_doc["items"].reverse()'

pr_variant_has quote-path "a double quote in a path is written as #quot; in the flowchart" \
  'items_doc["nodes"][0]["path"] = "src/a\"b.ts"' \
  '  n1["a#quot;b.ts: new rounding helper (N1, Q1, Q2)"]'

pr_variant_has medium-tier "a round with no BLOCK, HIGH or GAP falls to the MEDIUM tier" \
  'for i in [j for j in items_doc["items"] if j["severity"] != "FYI"]:
    i["severity"] = {"BLOCK": "MEDIUM", "HIGH": "MEDIUM", "GAP": "LOW"}.get(i["severity"], i["severity"])' \
  '| B1 | MEDIUM | [pay.ts:30-32]('"$pr_blob"'/src/pay.ts#L30-L32) (+2) | code-qa, refactor-planner | a retry after a gateway timeout charges the card twice |' \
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
  "$([ "$status" -eq 0 ] && grep -qxF -- 'No findings.' "$pr_vrep" && grep -q '^- QUESTION: 11 items ' "$pr_vrep" && echo 1 || echo 0)" \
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
pr_render_rejected shape-existing-comment-type "an existing_comment that is not an id is rejected" 'doc["items"]["H1"]["existing_comment"] = [9001]' \
  "${T}items.H1.existing_comment: comment id [9001] is not in comments.json"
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
  "$(pr_py 'sys.path.insert(0, sys.argv[2]); import code_review; from pathlib import Path; r = code_review.previous_round(Path(sys.argv[3]), "acme-widget-pr12"); print(1 if r and r[0] == 1 and r[1]["head_sha"].startswith("0123456") and len(r[2]["items"]) == 11 and open(sys.argv[3] + "/acme-widget-pr12-r1.md").read().split("\n---\n", 1)[1].lstrip().startswith("# Verdict: ") and open(sys.argv[4]).read().split("\n---\n", 1)[1].lstrip().startswith("# Verdict: ") else 0)' "$ROOT/skills/coding/pablo-code-review/scripts" "$pr_g" "$pr_rr_template")" "prior round unreadable"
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
  pr_rr_stdout="$(cd "$pr_rr_repo" && python3 "$code_review" prepare "${2:-main..feature}" --out-dir "$1" --references "$pr_refs" 2> "$pr_rr_root/stderr")"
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
  "$(printf '%s\n' "$pr_rr_stdout" | sed -n 3,4p | paste -sd'~' - | grep -qxF -- '| Prior item | Title | Status |~|---|---|---|' && pr_rr_has '| r1:H1 | The catch block returns an empty total | open |' && pr_rr_has '| r1:L1 | Branch a \| b can be one lookup | open |' && [ "$(printf '%s\n' "$pr_rr_stdout" | grep -c '| open |$')" = 11 ] && echo 1 || echo 0)" \
  "stdout '$pr_rr_stdout'"

pr_rr_r1_ids='r1:B1,r1:H1,r1:L1,r1:L2,r1:N1,r1:G1,r1:G2,r1:Q1,r1:Q2,r1:Q3,r1:Q4'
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
  "$([ "$pr_rr_status" -eq 0 ] && pr_rr_has_line '| r1:H1 | The catch block returns an empty total | resolved: the catch block rethrows now |' && pr_rr_has_line '| r1:B1 | a retry after a gateway timeout charges the card twice | open (now B1) |' && pr_rr_has_line '| r1:L2 | the retry count is read from a mutable module variable | outdated: the retry code moved to another file |' && [ "$(pr_rr_front "$pr_rr_report_file" 'doc["head_sha"]')" = "$pr_rr_round2_head" ] && [ "$(pr_rr_front "$pr_rr_report_file" 'doc["prior"][1]')" = "{'current_id': None, 'id': 'r1:H1', 'reason': 'the catch block rethrows now', 'status': 'resolved', 'title': 'The catch block returns an empty total'}" ] && [ "$(pr_rr_front "$pr_rr_report_file" 'len(doc["prior"])')" = 11 ] && echo 1 || echo 0)" \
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
  "$([ "$pr_rr_status" -eq 3 ] && [ "$(pr_rr_row 1)" = "No changes since round r2 (head ${pr_rr_head:0:7})." ] && [ "$(pr_rr_row 5)" = '| r2:B1 | a retry after a gateway timeout charges the card twice | open |' ] && [ "$(pr_rr_row 15)" = '| r2:Q4 | Is a negative total an accepted refund flow? Impact: finding 1 changes tier - ask the ticket owner | open |' ] && [ "$(pr_rr_row 16)" = '| r1:B1 | a retry after a gateway timeout charges the card twice | open (now B1) |' ] && [ "$(pr_rr_row 17)" = '| r1:H1 | The catch block returns an empty total | resolved: the catch block rethrows now |' ] && [ "$(printf '%s\n' "$pr_rr_stdout" | grep -c '^| r[12]:')" = 22 ] && echo 1 || echo 0)" \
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
pr_rr_round_sums() { (cd "$1" && sha256sum items.json code-reviewer.md code-qa.md refactor-planner.md); }

pr_rr_later="$(git -C "$pr_rr_repo" rev-parse feature)"
pr_rr_cont="$pr_rr_root/continue-report"
pr_rr_prepare "$pr_rr_cont"
pr_rr_cont_work="$pr_rr_cont/widget-main..feature-r1.work"
cp "$pr_r_base"/items.json "$pr_rr_cont_work"/
cp "$pr_pipe"/code-reviewer.md "$pr_pipe"/code-qa.md "$pr_pipe"/refactor-planner.md "$pr_rr_cont_work"/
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
out="$(cd "$pr_g_repo" && pr_gh env TMPDIR="$(pr_g_tmp fetched)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_out" --references "$pr_refs" 2> "$pr_g_root/stderr")"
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
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_tmp1" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/one-out" --references "$pr_refs" 2> "$pr_g_root/one.err")"
status=$?
pr_g_work1="$pr_g_root/one-out/acme-widget-pr12-r1.work"
got="$(git -C "$pr_g_clone1" rev-parse HEAD 2>&1) $(git -C "$pr_g_clone1" symbolic-ref -q HEAD > /dev/null 2>&1 && echo attached || echo detached)"
pr_report "pablo-code-review prepare: a PR is reviewed from a temporary clone when the cwd is not a repository" \
  "$([ "$status" -eq 0 ] && [ "$out" = "code-review: prepared r1; work: $pr_g_work1" ] && cmp -s "$pr_g_work1/diff.patch" "$pr_gh_dir/pr.diff" && [ "$got" = "$pr_g_head detached" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', clone holds '$(ls -A "$pr_g_clone1" 2>&1 | tr '\n' ' ')', head '$got', want '$pr_g_head detached', stderr '$(cat "$pr_g_root/one.err" 2>/dev/null)'"

# The four dispatch files name the clone the agents read and the command that validates their report, and the
# scratch of the round starts empty.
pr_g_disp_tmp="$(pr_g_tmp dispatch)"
mkdir "$pr_g_root/dispatch-out"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_disp_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/dispatch-out" --references "$pr_refs" 2> "$pr_g_root/dispatch.err")"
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
printf 'mode: detect\nselector:\n  diff: { mode: diff, diff: %s/diff.patch, sealed: %s }\nreferences: %s\nrepo: %s\nvalidate: python3 %s parse --agent refactor-planner %s/refactor-planner.md\n' \
  "$pr_g_disp_work" "$(pr_field "$pr_g_disp_work/manifest.json" sealed)" "$pr_refs" "$pr_g_disp_clone" "$pr_script" "$pr_g_disp_scratch" > "$pr_g_root/want-refactor-planner.txt"
cmp -s "$pr_g_root/want-refactor-planner.txt" "$pr_g_disp_work/dispatch/refactor-planner.txt" || ok=0
[ -z "$(cat "$pr_g_root/dispatch.err" 2>/dev/null)" ] || ok=0
[ -z "$(grep -l '^reviewed head ' "$pr_g_disp_work"/dispatch/*.txt 2>/dev/null)" ] || ok=0
[ -d "$pr_g_disp_scratch" ] && [ -z "$(ls -A "$pr_g_disp_scratch")" ] || ok=0
pr_report "pablo-code-review prepare: a PR dispatch names the clone and the validate command, and the round's scratch starts empty" "$ok" \
  "exit $status, dispatch '$(cat "$pr_g_disp_work"/dispatch/*.txt 2>&1 | tr '\n' '|' )', want '$(cat "$pr_g_root"/want-*.txt 2>&1 | tr '\n' '|' )', stderr '$(cat "$pr_g_root/dispatch.err" 2>/dev/null)', scratch holds '$(ls -A "$pr_g_disp_scratch" 2>&1)'"

# A draft the agent validated survives a prepare of another round of the target and not a re-prepare of the same round.
printf 'draft\n' > "$pr_g_disp_scratch/code-reviewer.md"
(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_disp_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/dispatch-other" --references "$pr_refs" > /dev/null 2>&1)
kept="gone"
[ -f "$pr_g_disp_scratch/code-reviewer.md" ] && kept="there"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_disp_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/dispatch-out" --references "$pr_refs" 2>&1)"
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
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_val_tmp" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/validate-out" --references "$pr_refs" 2>&1)"
status=$?
pr_g_val_work="$pr_g_root/validate-out/acme-widget-pr12-r1.work"
pr_g_val_scratch="$pr_g_val_tmp/pablo-code-review/scratch/acme-widget-pr12-r1.work"
ok=1
detail=""
for agent in code-reviewer code-qa refactor-planner; do
  pr_g_validate "$agent" "$FIX/pablo-code-review/reports/$agent/valid.md"
  [ "$val_status" -eq 0 ] || { ok=0; detail="$detail | $agent: exit $val_status, $val_out"; }
done
pr_report "pablo-code-review prepare: the validate line of each dispatch accepts that agent's own report" "$ok" \
  "exit $status$detail"

sed 's/Lens: data/Lens: guess/' "$FIX/pablo-code-review/reports/code-qa/valid.md" > "$pr_g_root/broken-code-qa.md"
sed 's/^|---|---|---|---|---|---|---|$/|---|---|---|---|---|/' "$FIX/pablo-code-review/reports/code-reviewer/valid.md" > "$pr_g_root/broken-code-reviewer.md"
sed 's/### Summary: 2 candidates/### Summary: 3 candidates/' "$FIX/pablo-code-review/reports/refactor-planner/valid.md" > "$pr_g_root/broken-refactor-planner.md"
ok=1
detail=""
for agent in code-reviewer code-qa refactor-planner; do
  pr_g_validate "$agent" "$pr_g_root/broken-$agent.md"
  [ "$val_status" -eq 1 ] || { ok=0; detail="$detail | $agent: exit $val_status, $val_out"; }
done
pr_report "pablo-code-review prepare: the same validate line refuses a report that breaks its grammar" "$ok" \
  "exit $status$detail"

pr_g_tmp2="$(pr_g_tmp two)"
pr_g_clone2="$pr_g_tmp2/pablo-code-review/repos/git.example.test/acme/widget"
(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_tmp2" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/two-first" --references "$pr_refs" > /dev/null 2>&1)
printf 'witness\n' > "$pr_g_clone2/witness" 2> /dev/null
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$pr_g_tmp2" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/two-second" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a second prepare of the same PR reuses the clone" \
  "$([ "$status" -eq 0 ] && [ "$out" = "code-review: prepared r1; work: $pr_g_root/two-second/acme-widget-pr12-r1.work" ] && [ -f "$pr_g_clone2/witness" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', clone holds '$(ls -A "$pr_g_clone2" 2>&1 | tr '\n' ' ')'"

pr_g_other="$pr_g_root/other"
git clone -q "$pr_g_repo" "$pr_g_other"
git -C "$pr_g_other" checkout -q main
out="$(cd "$pr_g_other" && pr_gh env TMPDIR="$(pr_g_tmp three)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/three-out" --references "$pr_refs" 2> "$pr_g_root/three.err")"
status=$?
pr_g_work3="$pr_g_root/three-out/acme-widget-pr12-r1.work"
got="$(pr_field "$pr_g_work3/manifest.json" worktree_head)"
pr_report "pablo-code-review prepare: a PR prepare from a repository at another commit prints no warning and names the reviewed head" \
  "$([ "$status" -eq 0 ] && [ -z "$(cat "$pr_g_root/three.err" 2>/dev/null)" ] && [ "$got" = "$pr_g_head" ] && echo 1 || echo 0)" \
  "exit $status, stderr '$(cat "$pr_g_root/three.err" 2>/dev/null)', worktree_head '$got', want '$pr_g_head'"

out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$(pr_g_tmp four)" FAKE_GH_HEAD_OID="$pr_g_base" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/four-out" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a clone that lands on another head than the advertised one is refused" \
  "$([ "$status" -eq 2 ] && printf '%s' "$out" | grep -q 'the PR moved while preparing' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_g_noref="$pr_g_root/widget-noref.git"
pr_g_remote "$pr_g_noref"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$(pr_g_tmp five)" FAKE_GH_ORIGIN="file://$pr_g_noref" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/five-out" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: a remote without the pull request ref is refused naming the ref" \
  "$([ "$status" -eq 2 ] && printf '%s' "$out" | grep -q 'refs/pull/12/head' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_g_missing="file://$pr_g_root/no-such-remote.git"
out="$(cd "$pr_g_plain" && pr_gh env TMPDIR="$(pr_g_tmp six)" FAKE_GH_ORIGIN="$pr_g_missing" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/six-out" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: an unreachable remote is refused with a cured message that names it" \
  "$([ "$status" -eq 2 ] && printf '%s' "$out" | grep -qF -- "$pr_g_missing" && ! printf '%s' "$out" | grep -q 'fatal:' && echo 1 || echo 0)" \
  "exit $status, output '$out'"

pr_g_sess="$pr_g_root/sess"
mkdir "$pr_g_sess"
out="$(cd "$pr_g_repo" && pr_gh env -u PI_SESSION_ID TMPDIR="$(pr_g_tmp sess)" PI_SESSION_FILE="$pr_g_sess/s.jsonl" python3 "$code_review" prepare "$pr_g_url" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: inside pi the session dir is the default" \
  "$([ "$status" -eq 0 ] && [ -f "$pr_g_sess/s.files/acme-widget-pr12-r1.work/manifest.json" ] && [ ! -e "$pr_g_repo/.code-review" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', session dir holds '$(ls -A "$pr_g_sess")'"

out="$(cd "$pr_g_repo" && pr_gh env -u PI_SESSION_ID -u PI_SESSION_FILE TMPDIR="$(pr_g_tmp dotcode)" python3 "$code_review" prepare "$pr_g_url" --references "$pr_refs" 2>&1)"
status=$?
pr_report "pablo-code-review prepare: outside pi ./.code-review/ is used and ignores itself" \
  "$([ "$status" -eq 0 ] && [ -f "$pr_g_repo/.code-review/acme-widget-pr12-r1.work/manifest.json" ] && [ "$(cat "$pr_g_repo/.code-review/.gitignore" 2>/dev/null)" = '*' ] && [ -z "$(git -C "$pr_g_repo" status --porcelain)" ] && echo 1 || echo 0)" \
  "exit $status, output '$out', .code-review holds '$(ls -A "$pr_g_repo/.code-review" 2>&1)', git status '$(git -C "$pr_g_repo" status --porcelain)'"

mkdir "$pr_g_root/failed"
out="$(cd "$pr_g_repo" && pr_gh env FAKE_GH_FAIL=1 python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/failed" --references "$pr_refs" 2>&1)"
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
out="$(cd "$pr_g_repo" && pr_gh env TMPDIR="$(pr_g_tmp same)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/same" --references "$pr_refs" 2>/dev/null)"
status=$?
pr_report "pablo-code-review prepare: a PR whose head is unchanged since the last round writes nothing" \
  "$([ "$status" -eq 3 ] && [ "$(printf '%s\n' "$out" | sed -n 1p)" = "No changes since round r1 (head ${pr_g_head:0:7})." ] && [ "$(ls -A "$pr_g_root/same")" = "acme-widget-pr12-r1.items.json
acme-widget-pr12-r1.md" ] && echo 1 || echo 0)" \
  "exit $status, stdout '$out', out-dir holds '$(ls -A "$pr_g_root/same")'"

pr_g_round "$pr_g_root/moved" "ffffffffffffffffffffffffffffffffffffffff" 1
out="$(cd "$pr_g_repo" && pr_gh env TMPDIR="$(pr_g_tmp moved)" python3 "$code_review" prepare "$pr_g_url" --out-dir "$pr_g_root/moved" --references "$pr_refs" 2>&1)"
status=$?
got="$(pr_json "$pr_g_root/moved/acme-widget-pr12-r2.work/manifest.json" 'str(doc["round"]) + " " + str(len(doc["prior"]))')"
pr_report "pablo-code-review prepare: a PR whose head moved opens the next round with the prior items" \
  "$([ "$status" -eq 0 ] && [ "$got" = '2 11' ] && echo 1 || echo 0)" \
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
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments ok; comments: 9' ] && [ "$(pr_json "$pr_m_doc" '9002 in doc["candidates"]["H1"]')" = True ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', H1 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]["H1"]')'"

pr_report "pablo-code-review comments: a comment 4 lines away is not a candidate" \
  "$([ "$status" -eq 0 ] && [ "$(pr_json "$pr_m_doc" '9003 in doc["candidates"]["H1"]')" = False ] && [ "$(pr_json "$pr_m_doc" '9003 in doc["candidates"]["L1"]')" = True ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', H1 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]["H1"]')', L1 candidates '$(pr_json "$pr_m_doc" 'doc["candidates"]["L1"]')'"

pr_m_fail="$(pr_m_copy comments-fail)"
pr_comments "$pr_m_fail" FAKE_GH_FAIL=1
got="$(pr_json "$pr_m_fail/comments.json" 'doc["status"] + "|" + doc["reason"] + "|" + str(len(doc["comments"])) + "|" + str(len(doc["candidates"]))')"
pr_report "pablo-code-review comments: a failed fetch records not checked" \
  "$([ "$status" -eq 0 ] && [ "$pr_m_out" = 'code-review: comments not checked: fake gh: simulated failure' ] && [ "$got" = 'not_checked|fake gh: simulated failure|0|0' ] && echo 1 || echo 0)" \
  "exit $status, output '$pr_m_out', comments.json '$got'"

mkdir "$pr_g_root/range-out"
(cd "$pr_g_repo" && pr_gh python3 "$code_review" prepare main..feature --out-dir "$pr_g_root/range-out" --references "$pr_refs" > /dev/null 2>&1)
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
  "$([ "$(pr_json "$pr_m_doc" '",".join(sorted(doc["candidates"]))')" = 'B1,G1,G2,H1,L1,L2,N1,Q1,Q2,Q3,Q4' ] && echo 1 || echo 0)" \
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
  out="$(cd "$pr_cli_repo" && python3 "$code_review" prepare main..feature --out-dir "$pr_c_root/cli-out" --references "$pr_refs" 2>&1)"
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
# rp_refs_problems <agent-dir> [<scripts-dir>]: prints ok, or one sorted line per violation of the references contract.
rp_refs_problems() {
  python3 - "$@" <<'PY'
import ast, os, re, sys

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

if len(sys.argv) > 2:
    source = open(os.path.join(sys.argv[2], "review_model.py"), encoding="utf-8").read()
    found = re.search(r"^EXCLUDED_EXTENSIONS\b[^=]*=\s*(\(.*?\))", source, re.M | re.S)
    excluded = set()
    capture = False
    for line in detection:
        if line == "| Category | Excluded extensions |":
            capture = True
        elif capture and not line.startswith("|"):
            break
        elif capture:
            excluded.update(re.findall(r"`([^`]+)`", line.strip().strip("|").split("|")[1]))
    if not found or set(ast.literal_eval(found.group(1))) != excluded:
        problems.append("review_model.EXCLUDED_EXTENSIONS differs from the excluded extensions of detection.md")

print("\n".join(sorted(problems)) if problems else "ok")
PY
}

rp_agent="$ROOT/agents/coding/refactor-planner"
rp_scripts="$ROOT/skills/coding/pablo-code-review/scripts"

got="$(rp_refs_problems "$rp_agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: the real tree has no problem" \
  "$([ "$got" = ok ] && echo 1 || echo 0)" \
  "output '$got'"

rp_copy="$(mktemp -d)"
rp_fresh() { rm -rf "$rp_copy/agent"; cp -R "$rp_agent" "$rp_copy/agent"; }

rp_fresh
sed 's/^### Language scope$/### Language scoped/' "$rp_agent/references/detection.md" > "$rp_copy/agent/references/detection.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a missing Language scope table is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: no Language scope table' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/^## A2: Weak encapsulation$/## A2: Weak encapsulations/' "$rp_agent/references/detection-cues-java.md" > "$rp_copy/agent/references/detection-cues-java.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a cues file whose headings differ from A1 to A4 is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-java.md: headings differ from the A1 to A4 categories of detection.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed '/| Data clump |$/d' "$rp_agent/references/detection-cues-generic.md" > "$rp_copy/agent/references/detection-cues-generic.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a smell row no cue feeds is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-generic.md: no cue feeds A3 Data clump' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
rm "$rp_copy/agent/references/detection-cues-java.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a table row naming a missing cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: Java names detection-cues-java.md, which references/ does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
: > "$rp_copy/agent/references/detection-cues-kotlin.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a cues file no table row names is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-kotlin.md: no row of the Language scope table names it' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/`\.scala`/`.sc`/' "$rp_agent/references/detection.md" > "$rp_copy/agent/references/detection.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: an extension dropped from its language row is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: .scala is not mapped to Scala 2' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
printf '\n`<references>/detection-cues-kotlin.md`\n' >> "$rp_copy/agent/AGENT.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: an AGENT.md reference to a missing file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'AGENT.md: names <references>/detection-cues-kotlin.md, which references/ does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's#`<references>/detection-examples-scala.md`#the examples#g; s#<references>/detection-examples-scala.md#the examples#g' "$rp_agent/AGENT.md" > "$rp_copy/agent/AGENT.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a table file AGENT.md no longer names is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'AGENT.md: does not name <references>/detection-examples-scala.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/| Primitive obsession |$/| Primitive obsessions |/' "$rp_agent/references/detection-cues-java.md" > "$rp_copy/agent/references/detection-cues-java.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a Feeds row detection.md does not hold is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-java.md: feeds Primitive obsessions, which A3 of detection.md does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
rm "$rp_copy/agent/references/detection-cues-generic.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a missing generic cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: the fallback names detection-cues-generic.md, which references/ does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/detection-cues-generic\.md/detection-cues-fallback.md/g' "$rp_agent/references/detection.md" > "$rp_copy/agent/references/detection.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a Language scope section that drops the generic cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection.md: the Language scope section does not name detection-cues-generic.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's#`<references>/detection-cues-generic.md`#the generic cues#g; s#<references>/detection-cues-generic.md#the generic cues#g' "$rp_agent/AGENT.md" > "$rp_copy/agent/AGENT.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: an AGENT.md that no longer names the generic cues file is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'AGENT.md: does not name <references>/detection-cues-generic.md' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
sed 's/| Data clump |$/| Data clumps |/' "$rp_agent/references/detection-cues-generic.md" > "$rp_copy/agent/references/detection-cues-generic.md"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_scripts" 2>&1)"
pr_report "refactor-planner references: a generic Feeds row detection.md does not hold is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'references/detection-cues-generic.md: feeds Data clumps, which A3 of detection.md does not hold' && echo 1 || echo 0)" \
  "output '$got'"

rp_fresh
rm -rf "$rp_copy/scripts"
mkdir "$rp_copy/scripts"
sed 's/"\.yml",//' "$rp_scripts/review_model.py" > "$rp_copy/scripts/review_model.py"
got="$(rp_refs_problems "$rp_copy/agent" "$rp_copy/scripts" 2>&1)"
pr_report "refactor-planner references: an extension review_model drops while detection.md keeps it is reported" \
  "$(printf '%s\n' "$got" | grep -qxF 'review_model.EXCLUDED_EXTENSIONS differs from the excluded extensions of detection.md' && echo 1 || echo 0)" \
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

# pablo-code-review contract: the four reporting agents read the tree the dispatch names and
# validate their own report before they deliver it.
pc_prompts=("$ROOT/agents/coding/code-reviewer/AGENT.md" "$ROOT/agents/coding/code-qa/AGENT.md" "$ROOT/agents/coding/refactor-planner/AGENT.md" "$ROOT/agents/coding/tests-reviewer/AGENT.md")
# pc_problems <check>: one line per prompt that breaks that check, nothing when all four hold it.
pc_problems() {
  python3 - "$1" "$ROOT" <<'PY'
import re, sys

check, root = sys.argv[1], sys.argv[2]
prompts = [(agent, f"{root}/agents/coding/{agent}/AGENT.md")
           for agent in ("code-reviewer", "code-qa", "refactor-planner", "tests-reviewer")]
output_heading = {"code-reviewer": "## Output format", "code-qa": "## Output format",
                  "refactor-planner": "## Final output (non-negotiable)",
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
    elif check == "detect-dispatch" and agent == "refactor-planner":
        blocks = [block for block in re.findall(r"^```.*?\n(.*?)^```", text, re.M | re.S) if block.startswith("mode: detect")]
        if not blocks:
            print(f"{agent}: no fenced dispatch block opening with `mode: detect`")
            continue
        for field in ("repo:", "validate:"):
            if not re.search(rf"^{field}", blocks[0], re.M):
                print(f"{agent}: the dispatch block does not name the top-level `{field}` field")
PY
}
# pc_unportable <files>: one line per machine path or file host the prompts carry; check_portability.sh
# already forbids the rest, so the temporary directory and the file scheme are what this case adds.
pc_unportable() { grep -HEn -e '/tmp/' -e 'file://' "$@" | sed "s#$ROOT/##"; }

got="$(pc_problems validation-section)"
pr_report "pablo-code-review contract: the four prompts validate their report before delivering it" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_problems validation-order)"
pr_report "pablo-code-review contract: the validation section sits directly before the output section" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_problems unnamed-repository)"
pr_report "pablo-code-review contract: the four prompts read only the tree the repo: line names" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_problems detect-dispatch)"
pr_report "pablo-code-review contract: the refactor-planner dispatch names repo: and validate:" \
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
elif check == "four-agents":
    for agent in ("code-reviewer", "code-qa", "refactor-planner", "tests-reviewer"):
        if agent not in skill:
            print(f"SKILL.md: does not name {agent}")
    if "In one turn, four dispatches" not in skill:
        print("SKILL.md: step 2 does not dispatch the four agents in one turn")
    if "`tests-reviewer` from `<work>/dispatch/tests-reviewer.txt`" not in skill:
        print("SKILL.md: step 2 does not name the dispatch file of tests-reviewer")
    if "`<work>/tests-reviewer.md`" not in skill:
        print("SKILL.md: step 3 does not save the draft of tests-reviewer")
    if "Issue all four in one turn" not in skill:
        print("SKILL.md: the Dispatch section does not issue all four in one turn")
    for count in ("three agents", "three dispatches"):
        if count in skill:
            print(f"SKILL.md: still says {count}")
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

got="$(pc_doc_problems four-agents)"
pr_report "pablo-code-review contract: SKILL.md names the four agents and the fourth dispatch" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

got="$(pc_docs_unportable "${pc_docs[@]}")"
pr_report "pablo-code-review contract: no document carries an absolute path or a file host" \
  "$([ -z "$got" ] && echo 1 || echo 0)" \
  "$(printf '%s\n' "$got" | paste -sd ' | ' -)"

# pablo-code-review contract: the loop the documents draw sends one diff to three read-only passes at
# once, and the flowchart of the coding README numbers every box in the order the flow visits it.
pc_loops=("$ROOT/agents/coding/README.md" "$ROOT/skills/coding/pablo-code-review/README.md" "$ROOT/agents/README.md")
# pc_loop_problems: one line per claim a loop README breaks, nothing when they all hold it.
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
if "The six agents here form one loop" not in coding:
    print("agents/coding/README.md: does not count the six agents of the loop")
if "two read-only passes" in coding:
    print("agents/coding/README.md: still names two read-only passes")
flow = re.search(r"^```mermaid\n(.*?)^```", coding, re.M | re.S)
if flow is None:
    print("agents/coding/README.md: no mermaid flowchart")
else:
    block = flow.group(1)
    numbers = [int(number) for number in re.findall(r'"(\d+)\. ', block)]
    if not numbers:
        print("agents/coding/README.md: no numbered box in the flowchart")
    elif numbers != list(range(1, len(numbers) + 1)):
        print(f"agents/coding/README.md: the boxes are not numbered in flow order without a gap: {numbers}")
    fed = re.search(r'^    J0 --> (P\d+)\[\["(\d+)\. tests-reviewer', block, re.M)
    if fed is None:
        print("agents/coding/README.md: no tests-reviewer box fed from the junction the reviewers leave")
    elif f"\n    {fed.group(1)} --> J1" not in block:
        print("agents/coding/README.md: the tests-reviewer box does not join the junction the reviewers meet at")
if "three read-only review passes" not in agents:
    print("agents/README.md: does not name the three read-only review passes")
if "two read-only review passes" in agents:
    print("agents/README.md: still names two read-only review passes")
if "tests-reviewer" not in review:
    print("skills/coding/pablo-code-review/README.md: does not name tests-reviewer")
if "four agents" not in review:
    print("skills/coding/pablo-code-review/README.md: does not name the four agents")
if "four dispatches" not in review:
    print("skills/coding/pablo-code-review/README.md: does not name the four dispatches")
for count in ("three agents", "three dispatches"):
    if count in review:
        print(f"skills/coding/pablo-code-review/README.md: still says {count}")
PY
}

for doc in "${pc_loops[@]}"; do
  [ -f "$doc" ] || fail "pablo-code-review contract: the loop READMEs describe three read-only passes" "missing document: ${doc#$ROOT/}"
done
got="$(pc_loop_problems)"
pr_report "pablo-code-review contract: the loop READMEs carry three read-only passes and a flowchart without a gap" \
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

