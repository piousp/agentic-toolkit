#!/usr/bin/env bash
# Prove that each check fails when it should.
#
# Usage: tests/run_tests.sh

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FIX="$ROOT/tests/fixtures"
cd "$ROOT" || exit 2

passed=0
failed=0

expect() {
  local label="$1" want="$2"
  shift 2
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

expect "check_repo accepts valid fixtures" 0 python3 scripts/check_repo.py --root "$FIX/valid"
expect "check_repo rejects broken fixtures" 1 python3 scripts/check_repo.py --root "$FIX/invalid"
expect "check_repo rejects a summary too long for the index" 1 python3 scripts/check_repo.py --root "$FIX/summary-bad"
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
  echo "ok   gen_index kept the real region"
  passed=$((passed + 1))
else
  echo "FAIL gen_index lost the real region"
  failed=$((failed + 1))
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
  echo "ok   check_overlap prints the cost block"
  passed=$((passed + 1))
else
  echo "FAIL check_overlap did not print the cost block"
  failed=$((failed + 1))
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

expect "check_repo rejects a dangling skill reference" 1 python3 scripts/check_repo.py --root "$FIX/refs-bad"

# find-pi-session resolves paths and stays read-only.
find_session="skills/pi-tooling/find-pi-session/scripts/find_pi_session.py"
sess="$(mktemp -d)"
out="$(PI_SESSION_ID=fixture PI_SESSION_FILE="$sess/s.jsonl" python3 "$find_session")"
if [ "$out" = "$sess/s.files" ] && [ ! -e "$out" ]; then
  echo "ok   find-pi-session resolves without creating"
  passed=$((passed + 1))
else
  echo "FAIL find-pi-session resolve: $out"
  failed=$((failed + 1))
fi

out="$(PI_SESSION_ID="fixture-$$" env -u PI_SESSION_FILE python3 "$find_session")"
if [ "$out" = "/tmp/pi/session/fixture-$$" ] && [ ! -e "$out" ]; then
  echo "ok   find-pi-session handles ephemeral sessions"
  passed=$((passed + 1))
else
  echo "FAIL find-pi-session ephemeral: $out"
  failed=$((failed + 1))
fi

PI_SESSION_ID=fixture PI_SESSION_FILE="$sess/s.jsonl" python3 "$find_session" --create >/dev/null
if [ -d "$sess/s.files" ]; then
  echo "ok   find-pi-session creates on request"
  passed=$((passed + 1))
else
  echo "FAIL find-pi-session --create did nothing"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine status reports no machine in an empty directory"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine status on an empty directory: exit $status, output $out"
  failed=$((failed + 1))
fi

out="$(python3 "$machine" "$artifacts" status --json 2>&1)"
status=$?
if [ "$status" -eq 0 ] && printf '%s\n' "$out" | grep -q '"state": "none"'; then
  echo "ok   refactor_machine status --json reports the state as JSON"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine status --json on an empty directory: exit $status, output $out"
  failed=$((failed + 1))
fi

rm -rf "$artifacts"

corrupt="$(mktemp -d)"
printf 'not json\n' > "$corrupt/refactor-state.json"
out="$(python3 "$machine" "$corrupt" status 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: cannot parse the state file '; then
  echo "ok   refactor_machine rejects a corrupt state file"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine on a corrupt state file: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine freeze seals the diff branch"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine freeze on the diff branch: exit $status, sealed $sealed, want $want, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# A directory holds one cycle: the machine refuses to start a second one.
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-02 --diff-file "$diff_fixture" --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: a machine already exists in this directory (state: freeze)'; then
  echo "ok   refactor_machine rejects a second machine in one directory"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine second freeze: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# The selector is one branch: diff or area, never both.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" --granularity module --target src 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: the exclusion is violated: pass exactly one selector branch, diff or area'; then
  echo "ok   refactor_machine rejects both selector branches in one invocation"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine exclusion: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# conventions is consumed as it arrived: four facts, no more, no fewer.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$FIX/pablo-refactor/conventions-missing-fact.json" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: conventions is missing the fact: full_suite_command$'; then
  echo "ok   refactor_machine names the conventions fact that is missing"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine conventions missing fact: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# A conventions file that is not JSON is an environment failure, not a guard.
bad="$(mktemp -d)"
printf 'not json\n' > "$bad/conventions.json"
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$bad/conventions.json" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: invalid JSON in '; then
  echo "ok   refactor_machine rejects an unreadable conventions document"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine invalid conventions JSON: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine freeze seals the area branch"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine freeze on the area branch: exit $status, sealed $sealed, want $want, output $out"
  failed=$((failed + 1))
fi
rm -rf "$repo" "$artifacts"

# The area selector names something that exists on disk.
emptydir="$(mktemp -d)"
artifacts="$(mktemp -d)"
out="$(cd "$emptydir" && python3 "$ROOT/$machine" "$artifacts" freeze --mode area --granularity module --target nosuchdir --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: selector target does not exist: nosuchdir$'; then
  echo "ok   refactor_machine rejects an area target that does not exist"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine missing area target: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$emptydir" "$artifacts"

# A function or class selector names a symbol, so it spells <path>:<symbol>.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode area --granularity function --target foo --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: a function selector is <path>:<symbol>, got: foo$'; then
  echo "ok   refactor_machine rejects a function target without a symbol"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine function target shape: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine detect seals the candidate block"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine detect: exit $status, state $state, seal $seal, want $want, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# A candidate row is complete, and the guard names the row and the field it lacks.
bad_row="$FIX/pablo-refactor/candidates-bad-row.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$bad_row" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] is missing priority$'; then
  echo "ok   refactor_machine names the candidate row and the field it lacks"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine incomplete candidate row: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# One candidate id names one candidate.
duplicate="$FIX/pablo-refactor/candidates-duplicate-id.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$duplicate" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidate id RF-1 appears twice$'; then
  echo "ok   refactor_machine rejects a repeated candidate id"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine duplicate candidate id: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# detect is a transition out of freeze, and out of nothing else.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" detect --candidates "$candidates" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: illegal transition: detect runs only from freeze, the machine is in none$'; then
  echo "ok   refactor_machine rejects detect without a machine to move on"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine detect without a machine: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine detect accepts an empty candidate block"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine empty candidate block: exit $status, state $state, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# The candidate block is a list of rows, not a nested object.
not_a_list="$FIX/pablo-refactor/candidates-not-a-list.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$not_a_list" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: the candidate block is not a list$'; then
  echo "ok   refactor_machine rejects a candidate block that is not a list"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine candidate block is not a list: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# A candidate id has the shape RF-<n>.
bad_id="$FIX/pablo-refactor/candidates-bad-id.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$bad_id" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[0\] carries id CAND-1, which is not RF-<n>$'; then
  echo "ok   refactor_machine rejects a candidate id outside RF-<n>"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine candidate id shape: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# A candidate priority is one of P1, P2 or P3.
bad_priority="$FIX/pablo-refactor/candidates-bad-priority.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$bad_priority" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] carries priority P4, which is not P1, P2 or P3$'; then
  echo "ok   refactor_machine rejects a candidate priority outside P1, P2 and P3"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine candidate priority: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# A candidate category carries the refactor kind it names.
empty_category="$FIX/pablo-refactor/candidates-empty-category.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$empty_category" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] carries an empty category$'; then
  echo "ok   refactor_machine rejects an empty candidate category"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine empty candidate category: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# A candidate evidence carries the place the refactor was seen.
empty_evidence="$FIX/pablo-refactor/candidates-empty-evidence.json"
artifacts="$(mktemp -d)"
python3 "$machine" "$artifacts" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$artifacts" detect --candidates "$empty_evidence" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: candidates\[1\] carries an empty evidence$'; then
  echo "ok   refactor_machine rejects empty candidate evidence"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine empty candidate evidence: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine select records the partition it was handed"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine select: exit $status, state $state, recorded $recorded, want $want, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a partition that leaves a candidate out"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine incomplete partition: exit $status, state $state, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# The partition names the sealed block and nothing else.
unknown="$FIX/pablo-refactor/selection-unknown-id.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" select --selection "$unknown" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: the selection names RF-9, which is not in the sealed block$'; then
  echo "ok   refactor_machine rejects a selection that names an unsealed id"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine unsealed selection id: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# The two halves do not overlap: one candidate sits in one half.
both="$FIX/pablo-refactor/selection-both-halves.json"
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" select --selection "$both" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: RF-2 appears in both halves of the partition$'; then
  echo "ok   refactor_machine rejects a candidate that sits in both halves"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine overlapping halves: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# select is a transition out of detect, and out of a revised select.
frozen="$(mktemp -d)"
python3 "$machine" "$frozen" freeze --mode diff --diff-spec refactor/2026-01-01 --diff-file "$diff_fixture" --conventions "$conventions" >/dev/null 2>&1
out="$(python3 "$machine" "$frozen" select --selection "$selection" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: illegal transition: select runs only from detect or select, the machine is in freeze$'; then
  echo "ok   refactor_machine rejects select on a frozen machine"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine select on a frozen machine: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine replaces a recorded partition without a new cycle"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine re-registered partition: exit $status, state $state, recorded $recorded, want $want, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine accepts a partition that selects nothing"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine empty selection: exit $status, state $state, recorded $recorded, want $want, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine plan records the dispositions of the selection"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine plan: exit $status, state $state, rows $rows, want $want_rows, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# plan runs from a registered selection, not from a block that has none.
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
out="$(python3 "$machine" "$artifacts" plan --dispositions "$dispositions" 2>&1)"
status=$?
state="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["state"])' "$artifacts/refactor-state.json" 2>/dev/null)"
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -q '^refactor-machine: illegal transition: plan runs only from select, the machine is in detect; a registered selection is required before plan$' && [ "$state" = "detect" ]; then
  echo "ok   refactor_machine rejects plan before a selection is recorded"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine plan without a selection: exit $status, state $state, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a selected candidate without a disposition row"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine selected candidate without a row: exit $status, state $state, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a row for a candidate the selection left out"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine row for an unselected candidate: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a disposition row that contradicts the sealed priority"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine contradictory priority: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a disposition row that contradicts the sealed category"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine contradictory category: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a disposition outside dispatched and deferred"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine unknown disposition: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a transition after plan"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine transition after plan: exit $status, state $state, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine runs a whole cycle on one area"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine full cycle: exit codes $codes, state $state, rows $rows"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine closes a cycle that found nothing"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine empty cycle: exit codes $select_status/$plan_status, state $state, output $select_out / $plan_out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine leaves the state untouched when detect is refused"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine refused detect: exit $status, before $before, after $after, state $state, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

# An input the machine cannot read is an environment failure, not a guard.
artifacts="$(mktemp -d)"
seeded "$artifacts" "$candidates"
missing="$artifacts/nosuch-selection.json"
out="$(python3 "$machine" "$artifacts" select --selection "$missing" 2>&1)"
status=$?
if [ "$status" -eq 2 ] && printf '%s\n' "$out" | grep -qx -F "refactor-machine: cannot read $missing"; then
  echo "ok   refactor_machine rejects a selection it cannot read"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine unreadable selection: exit $status, output $out"
  failed=$((failed + 1))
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
  echo "ok   refactor_machine rejects a dispositions document that is not JSON"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine invalid dispositions JSON: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$garbage" "$artifacts"

# Either selector branch names its own flags, and a branch that arrives without
# them is refused before the conventions document is read.
artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode diff --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qx -F 'refactor-machine: the diff branch is --diff-spec <spec> --diff-file <path>'; then
  echo "ok   refactor_machine rejects a diff branch without its flags"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine diff branch without its flags: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

artifacts="$(mktemp -d)"
out="$(python3 "$machine" "$artifacts" freeze --mode area --granularity module --conventions "$conventions" 2>&1)"
status=$?
if [ "$status" -eq 1 ] && printf '%s\n' "$out" | grep -qx -F 'refactor-machine: the area branch is --granularity <granularity> --target <target>'; then
  echo "ok   refactor_machine rejects an area branch without its target"
  passed=$((passed + 1))
else
  echo "FAIL refactor_machine area branch without its target: exit $status, output $out"
  failed=$((failed + 1))
fi
rm -rf "$artifacts"

expect "installer scenarios: install.sh" 0 tests/test_install.sh sh

if command -v pwsh >/dev/null 2>&1; then
  expect "installer scenarios: install.ps1" 0 tests/test_install.sh pwsh
elif [ -n "${CI:-}" ]; then
  echo "FAIL installer scenarios: install.ps1 (pwsh not found, required in CI)"
  failed=$((failed + 1))
else
  echo "skip installer scenarios: install.ps1 (pwsh not found)"
fi

echo "tests: $passed passed, $failed failed"
[ "$failed" -eq 0 ]
