#!/usr/bin/env bash
# Scenario tests for the installer entry points.
#
# Usage: tests/test_install.sh <sh|pwsh>

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FIXTURE="$ROOT/tests/fixtures/install/repo"

case "${1:-}" in
  sh)
    IMPL=sh
    RUNNER=(sh)
    SCRIPT_NAME=install.sh
    ;;
  pwsh)
    IMPL=pwsh
    RUNNER=(pwsh -NoProfile -NonInteractive -File)
    SCRIPT_NAME=install.ps1
    if ! command -v pwsh >/dev/null 2>&1; then
      echo "install tests: pwsh not found" >&2
      exit 2
    fi
    ;;
  *)
    echo "usage: tests/test_install.sh <sh|pwsh>" >&2
    exit 2
    ;;
esac

passed=0
failed=0
TMPS=()
trap 'rm -rf "${TMPS[@]}"' EXIT

setup() {
  tmp="$(mktemp -d)"
  TMPS+=("$tmp")
  mkdir -p "$tmp/repo/scripts" "$tmp/target" "$tmp/home"
  cp -R "$FIXTURE/." "$tmp/repo/"
  [ -f "$ROOT/scripts/install.sh" ] && cp "$ROOT/scripts/install.sh" "$tmp/repo/scripts/"
  [ -f "$ROOT/scripts/install.ps1" ] && cp "$ROOT/scripts/install.ps1" "$tmp/repo/scripts/"
  t="$tmp/target"
  script="$tmp/repo/scripts/$SCRIPT_NAME"
}

run_install() {
  (cd "$tmp" && env -u PI_CODING_AGENT_DIR -u CLAUDE_CONFIG_DIR HOME="$tmp/home" \
    XDG_CACHE_HOME="$tmp/xdg/cache" XDG_DATA_HOME="$tmp/xdg/data" XDG_CONFIG_HOME="$tmp/xdg/config" \
    POWERSHELL_TELEMETRY_OPTOUT=1 POWERSHELL_UPDATECHECK=Off \
    "${RUNNER[@]}" "$script" "$@") >"$tmp/stdout" 2>"$tmp/stderr"
  status=$?
}

run_reference_install() {
  (cd "$tmp" && env -u PI_CODING_AGENT_DIR -u CLAUDE_CONFIG_DIR HOME="$tmp/home" \
    sh "$tmp/repo/scripts/install.sh" "$@") >"$tmp/ref-stdout" 2>"$tmp/ref-stderr"
  ref_status=$?
}

run_install_env() {
  local var="$1" value="$2"
  shift 2
  (cd "$tmp" && env -u PI_CODING_AGENT_DIR -u CLAUDE_CONFIG_DIR HOME="$tmp/home" \
    XDG_CACHE_HOME="$tmp/xdg/cache" XDG_DATA_HOME="$tmp/xdg/data" XDG_CONFIG_HOME="$tmp/xdg/config" \
    POWERSHELL_TELEMETRY_OPTOUT=1 POWERSHELL_UPDATECHECK=Off \
    "$var=$value" "${RUNNER[@]}" "$script" "$@") >"$tmp/stdout" 2>"$tmp/stderr"
  status=$?
}

run_install_no_home() {
  mkdir -p "$tmp/cwd"
  (cd "$tmp/cwd" && env -u HOME -u PI_CODING_AGENT_DIR -u CLAUDE_CONFIG_DIR \
    XDG_CACHE_HOME="$tmp/xdg/cache" XDG_DATA_HOME="$tmp/xdg/data" XDG_CONFIG_HOME="$tmp/xdg/config" \
    POWERSHELL_TELEMETRY_OPTOUT=1 POWERSHELL_UPDATECHECK=Off \
    "${RUNNER[@]}" "$script" "$@") >"$tmp/stdout" 2>"$tmp/stderr"
  status=$?
}

snapshot() {
  local dir="$1" rel
  find "$dir" ! -path "$dir" | LC_ALL=C sort | while IFS= read -r p; do
    rel="${p#"$dir"/}"
    if [ -L "$p" ]; then
      echo "L $rel -> $(readlink "$p")"
    elif [ -d "$p" ]; then
      echo "D $rel"
    else
      echo "F $rel $(cksum <"$p")"
    fi
  done
}

check() {
  local label="$1" expected="$2" found="$3"
  [ "$expected" = "$found" ] || problems="$problems${problems:+; }$label: $expected / $found"
}

t42_usage_errors_exit_2() {
  setup
  run_install --bogus --target "$t"
  check "unknown flag exits 2" "2" "$status"
  check "unknown flag is named on stderr" "yes" \
    "$(grep -qF -- '--bogus' "$tmp/stderr" && echo yes || echo no)"
  run_install --harness vim --target "$t"
  check "bad harness exits 2" "2" "$status"
  run_install --lang fr --target "$t"
  check "bad lang exits 2" "2" "$status"
  run_install --target
  check "target without a value exits 2" "2" "$status"
  run_install --target ""
  check "empty target exits 2" "2" "$status"
  check "empty target is named on stderr" "yes" \
    "$(grep -qF -- '--target' "$tmp/stderr" && echo yes || echo no)"
  check "empty target leaves home empty" "" "$(snapshot "$tmp/home")"
  check "rejected inputs leave the target empty" "" "$(snapshot "$t")"
}

normalize_report() {
  sed "s|$1|<target>|g" "$2"
}

t43_clean_install_equals_install_sh_copy() {
  setup
  local ref="$tmp/target-sh"
  mkdir "$ref"
  run_install --harness pi --target "$t"
  run_reference_install --harness pi --copy --target "$ref"
  check "ps1 clean install exits 0" "0" "$status"
  check "reference clean install exits 0" "0" "$ref_status"
  check "snapshots are equal" "$(snapshot "$ref")" "$(snapshot "$t")"
  check "manifests are byte-equal" "yes" \
    "$(cmp -s "$ref/.agentic-toolkit.manifest" "$t/.agentic-toolkit.manifest" && echo yes || echo no)"
  check "reports are equal once the target is normalized" \
    "$(normalize_report "$ref" "$tmp/ref-stdout")" "$(normalize_report "$t" "$tmp/stdout")"
  check "the summary is the copy-mode summary" \
    "install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target <target>" \
    "$(normalize_report "$t" "$tmp/stdout" | tail -n 1)"
  rm -rf "$t" "$ref"
  mkdir "$t" "$ref"
  run_install --harness claude --lang es --copy --target "$t"
  run_reference_install --harness claude --lang es --copy --target "$ref"
  check "claude es install exits alike" "$ref_status" "$status"
  check "claude es snapshots are equal" "$(snapshot "$ref")" "$(snapshot "$t")"
  check "claude es reports are equal" \
    "$(normalize_report "$ref" "$tmp/ref-stdout")" "$(normalize_report "$t" "$tmp/stdout")"
}

t44_reinstall_changes_nothing() {
  setup
  run_install --harness pi --copy --target "$t"
  local before manifest_before
  before="$(snapshot "$t")"
  manifest_before="$(cat "$t/.agentic-toolkit.manifest")"
  run_install --harness pi --copy --target "$t"
  check "reinstall exits 0" "0" "$status"
  check "reinstall leaves the snapshot identical" "$before" "$(snapshot "$t")"
  check "reinstall leaves the manifest identical" "$manifest_before" "$(cat "$t/.agentic-toolkit.manifest")"
  check "reinstall reports only unchanged objects" "13" "$(grep -c '^unchanged: ' "$tmp/stdout")"
  check "reinstall summary" \
    "install: 0 create, 0 update, 13 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t44b_manifest_stays_in_byte_order_after_a_reinstall_recreates_a_record() {
  setup
  run_install --harness pi --copy --target "$t"
  rm "$t/agents/demo-agent/AGENT.md"
  run_install --harness pi --copy --target "$t"
  check "reinstall after a removal exits 0" "0" "$status"
  check "reinstall recreates the removed file" \
    "install: 1 create, 0 update, 12 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  mkdir "$tmp/fresh"
  run_install --harness pi --copy --target "$tmp/fresh"
  check "manifest bytes equal those of a fresh install" "yes" \
    "$(cmp -s "$tmp/fresh/.agentic-toolkit.manifest" "$t/.agentic-toolkit.manifest" && echo yes || echo no)"
}

t45_uninstall_restores_the_clean_target() {
  setup
  run_install --harness pi --copy --target "$t"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall exits 0" "0" "$status"
  check "uninstall leaves the target empty" "" "$(snapshot "$t")"
  check "uninstall summary" "uninstall: 13 remove, 0 absent, 0 keep; target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  check "uninstall reports 13 removals" "13" "$(grep -c '^remove: ' "$tmp/stdout")"
  check "uninstall removes in reverse byte order" "remove: skills/demo-skill/SKILL.md" \
    "$(head -n 1 "$tmp/stdout")"
}

t46_second_uninstall_is_a_no_op() {
  setup
  run_install --harness pi --copy --target "$t"
  run_install --harness pi --target "$t" --uninstall
  run_install --harness pi --target "$t" --uninstall
  check "second uninstall exits 0" "0" "$status"
  check "second uninstall reports nothing to uninstall" \
    "uninstall: nothing to uninstall; target $t" "$(cat "$tmp/stdout")"
  check "second uninstall leaves the target empty" "" "$(snapshot "$t")"
  rm -r "$t"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall on a missing target exits 0" "0" "$status"
  check "uninstall on a missing target does not create it" "no" "$([ -e "$t" ] && echo yes || echo no)"
}

t47_dry_run_writes_nothing() {
  setup
  run_install --harness pi --copy --target "$t" --dry-run
  check "dry run exits 0" "0" "$status"
  check "dry run leaves the target empty" "" "$(snapshot "$t")"
  check "dry run summary" \
    "dry run install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; nothing written" \
    "$(tail -n 1 "$tmp/stdout")"
  local dry
  dry="$(sed '$d' "$tmp/stdout")"
  mkdir "$tmp/real"
  run_install --harness pi --copy --target "$tmp/real"
  check "dry run action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" "$dry"
  rm -r "$t"
  run_install --harness pi --copy --target "$t" --dry-run
  check "dry run on a missing target exits 0" "0" "$status"
  check "dry run does not create the target" "no" "$([ -e "$t" ] && echo yes || echo no)"
  check "dry run does not announce a created target" "no" \
    "$(grep -qF 'target created' "$tmp/stdout" && echo yes || echo no)"
  local installed
  installed="$(snapshot "$tmp/real")"
  run_install --harness pi --target "$tmp/real" --uninstall --dry-run
  check "dry-run uninstall exits 0" "0" "$status"
  check "dry-run uninstall leaves the target as installed" "$installed" "$(snapshot "$tmp/real")"
  check "dry-run uninstall summary" \
    "dry run uninstall: 13 remove, 0 absent, 0 keep; nothing written" "$(tail -n 1 "$tmp/stdout")"
  local dry_uninstall
  dry_uninstall="$(sed '$d' "$tmp/stdout")"
  run_install --harness pi --target "$tmp/real" --uninstall
  check "dry-run uninstall action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" "$dry_uninstall"
}

t48_two_full_cycles_give_the_same_result() {
  setup
  local first_install first_uninstall second_install second_uninstall
  run_install --harness pi --copy --target "$t"
  check "first install exits 0" "0" "$status"
  first_install="$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall
  check "first uninstall exits 0" "0" "$status"
  first_uninstall="$(snapshot "$t")"
  run_install --harness pi --copy --target "$t"
  check "second install exits 0" "0" "$status"
  second_install="$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall
  check "second uninstall exits 0" "0" "$status"
  second_uninstall="$(snapshot "$t")"
  check "both installs give the same snapshot" "$first_install" "$second_install"
  check "first uninstall leaves the target empty" "" "$first_uninstall"
  check "second uninstall leaves the target empty" "" "$second_uninstall"
}

t49_foreign_file_is_never_overwritten() {
  setup
  printf 'mine' >"$t/AGENTS.md"
  run_install --harness pi --target "$t"
  check "foreign file exits 1" "1" "$status"
  check "foreign file bytes unchanged" "mine" "$(cat "$t/AGENTS.md")"
  check "foreign file is reported skipped" \
    "skip: AGENTS.md (not installed by this installer)" \
    "$(grep -x 'skip: AGENTS.md.*' "$tmp/stdout")"
  check "foreign file is not recorded" "0" \
    "$(grep -c '^file.AGENTS.md.' "$t/.agentic-toolkit.manifest")"
  check "summary counts the skipped file" \
    "install: 12 create, 0 update, 0 unchanged, 0 present, 1 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside a foreign file exits 0" "0" "$status"
  check "foreign file is the only thing left" "F AGENTS.md $(cksum <"$t/AGENTS.md")" "$(snapshot "$t")"
}

t49b_identical_foreign_file_is_present_not_managed() {
  setup
  cp "$tmp/repo/harness/PROMPT.md" "$t/AGENTS.md"
  run_install --harness pi --target "$t"
  check "identical foreign file exits 0" "0" "$status"
  check "identical foreign file is reported present" \
    "present: AGENTS.md (not managed)" "$(grep -x 'present: AGENTS.md.*' "$tmp/stdout")"
  check "identical foreign file is not recorded" "0" \
    "$(grep -c '^file.AGENTS.md.' "$t/.agentic-toolkit.manifest")"
  check "summary counts the present file" \
    "install: 12 create, 0 update, 0 unchanged, 1 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside the unmanaged file exits 0" "0" "$status"
  check "uninstall leaves the identical file" \
    "F AGENTS.md $(cksum <"$tmp/repo/harness/PROMPT.md")" "$(snapshot "$t")"
}

t49c_foreign_agent_directory_is_skipped_whole() {
  setup
  mkdir -p "$t/agents/demo-agent"
  printf 'theirs' >"$t/agents/demo-agent/AGENT.md"
  run_install --harness pi --target "$t"
  check "foreign agent directory exits 1" "1" "$status"
  check "foreign agent file bytes unchanged" "theirs" "$(cat "$t/agents/demo-agent/AGENT.md")"
  check "foreign agent directory is reported skipped" \
    "skip: agents/demo-agent (not installed by this installer)" \
    "$(grep -x 'skip: agents/demo-agent.*' "$tmp/stdout")"
  check "children of the skipped directory print no line" "1" \
    "$(grep -c '^[a-z]*: agents/demo-agent' "$tmp/stdout")"
  check "other agent is still copied" "yes" \
    "$([ -f "$t/agents/other-agent/AGENT.md" ] && echo yes || echo no)"
  check "summary counts the existing container as present and one skip" \
    "install: 8 create, 0 update, 0 unchanged, 1 present, 1 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t50_uninstall_keeps_a_modified_copy() {
  setup
  run_install --harness pi --target "$t"
  printf 'local edit\n' >>"$t/agents/demo-agent/AGENT.md"
  local edited
  edited="$(cksum <"$t/agents/demo-agent/AGENT.md")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with a modified copy exits 1" "1" "$status"
  check "modified copy is reported kept" \
    "keep: agents/demo-agent/AGENT.md (modified since install)" \
    "$(grep -x 'keep: agents/demo-agent/AGENT.md.*' "$tmp/stdout")"
  check "its directory is reported kept" "keep: agents/demo-agent (not empty)" \
    "$(grep -x 'keep: agents/demo-agent .*' "$tmp/stdout")"
  check "modified copy bytes unchanged" "$edited" "$(cksum <"$t/agents/demo-agent/AGENT.md")"
  check "only the modified copy and its ancestors are left" \
    "D agents
D agents/demo-agent
F agents/demo-agent/AGENT.md $edited" "$(snapshot "$t")"
}

t50b_reinstall_never_overwrites_a_modified_copy() {
  setup
  run_install --harness pi --target "$t"
  printf 'local edit\n' >>"$t/agents/demo-agent/AGENT.md"
  local before
  before="$(snapshot "$t")"
  run_install --harness pi --target "$t"
  check "reinstall beside a modified copy exits 1" "1" "$status"
  check "modified copy is reported skipped" \
    "skip: agents/demo-agent/AGENT.md (modified since install)" \
    "$(grep -x 'skip: agents/demo-agent/AGENT.md.*' "$tmp/stdout")"
  check "reinstall leaves the snapshot identical" "$before" "$(snapshot "$t")"
  check "summary counts the skipped copy" \
    "install: 0 create, 0 update, 12 unchanged, 0 present, 1 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t51_claude_falls_back_to_home_claude() {
  setup
  local home="$tmp/home"
  run_install --harness claude
  check "unset variable install exits 0" "0" "$status"
  check "prompt lands under HOME/.claude as a regular file" "yes" \
    "$([ -f "$home/.claude/CLAUDE.md" ] && [ ! -L "$home/.claude/CLAUDE.md" ] && echo yes || echo no)"
  check "no seed file is written" "" \
    "$(ls "$home/.claude" | grep -e settings.json -e mcp.json)"
  rm -rf "$home/.claude"
  run_install_env CLAUDE_CONFIG_DIR "" --harness claude
  check "empty variable install exits 0" "0" "$status"
  check "empty variable counts as unset" "yes" \
    "$([ -f "$home/.claude/CLAUDE.md" ] && echo yes || echo no)"
}

t52_a_manifest_with_link_records_is_refused() {
  setup
  run_reference_install --harness pi --target "$t"
  check "reference link install exits 0" "0" "$ref_status"
  local before
  before="$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with link records exits 2" "2" "$status"
  check "uninstall with link records leaves the target unchanged" "$before" "$(snapshot "$t")"
  check "uninstall with link records writes nothing to stdout" "" "$(cat "$tmp/stdout")"
  check "uninstall with link records names the manifest" "yes" \
    "$(grep -qF -- 'link records' "$tmp/stderr" && echo yes || echo no)"
  run_install --harness pi --target "$t"
  check "install with link records exits 2" "2" "$status"
  check "install with link records leaves the target unchanged" "$before" "$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall --dry-run
  check "dry-run uninstall with link records exits 2" "2" "$status"
}

t53_unreadable_inputs_exit_2_with_nothing_written() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  run_install --harness pi --target "$t"
  check "seed install exits 0" "0" "$status"
  local before
  before="$(snapshot "$t")"
  chmod 000 "$t/.agentic-toolkit.manifest"
  run_install --harness pi --target "$t"
  check "install with an unreadable manifest exits 2" "2" "$status"
  check "install with an unreadable manifest names the error" "yes" \
    "$(grep -q '^install: error: ' "$tmp/stderr" && echo yes || echo no)"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with an unreadable manifest exits 2" "2" "$status"
  check "uninstall with an unreadable manifest names the error" "yes" \
    "$(grep -q '^install: error: ' "$tmp/stderr" && echo yes || echo no)"
  chmod 644 "$t/.agentic-toolkit.manifest"
  check "an unreadable manifest leaves the target unchanged" "$before" "$(snapshot "$t")"
}

t53b_unreadable_source_directory_exits_2_with_nothing_written() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  chmod 000 "$tmp/repo/skills"
  run_install --harness pi --target "$t"
  chmod 755 "$tmp/repo/skills"
  check "an unreadable source directory exits 2" "2" "$status"
  check "an unreadable source directory names the error" "yes" \
    "$(grep -q '^install: error: ' "$tmp/stderr" && echo yes || echo no)"
  check "an unreadable source directory writes nothing" "" "$(snapshot "$t")"
}

t54_manifest_dests_differing_only_by_case_are_distinct() {
  setup
  printf '# agentic-toolkit manifest v1\ndir\tskills/Foo\t-\ndir\tskills/foo\t-\n' >"$t/.agentic-toolkit.manifest"
  run_install --harness pi --target "$t" --uninstall --dry-run
  check "case-distinct dests exit 0" "0" "$status"
  check "case-distinct dests are both reported" "absent: skills/Foo
absent: skills/foo" \
    "$(grep '^absent: ' "$tmp/stdout" | LC_ALL=C sort)"
  check "case-distinct dests report two absents" "yes" \
    "$(grep -qF '0 remove, 2 absent, 0 keep' "$tmp/stdout" && echo yes || echo no)"
}

t55_nothing_is_followed_through_a_symlinked_directory() {
  setup
  run_install --harness pi --copy --target "$t"
  mv "$t/agents/demo-agent" "$tmp/moved"
  ln -s "$tmp/moved" "$t/agents/demo-agent"
  local moved sources
  moved="$(snapshot "$tmp/moved")"
  sources="$(snapshot "$tmp/repo")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside a symlinked directory exits 1" "1" "$status"
  check "uninstall keeps the link and every record below it" "4" \
    "$(grep -c '^keep: agents/demo-agent.* (modified since install)$' "$tmp/stdout")"
  check "uninstall leaves the symlink in place" "yes" \
    "$([ -L "$t/agents/demo-agent" ] && echo yes || echo no)"
  check "uninstall leaves the moved copy untouched" "$moved" "$(snapshot "$tmp/moved")"
  check "uninstall leaves the sources untouched" "$sources" "$(snapshot "$tmp/repo")"
}

t55c_install_never_writes_through_a_symlinked_container() {
  setup
  run_install --harness pi --copy --target "$t"
  rm -r "$t/agents"
  mkdir "$tmp/foreign"
  ln -s "$tmp/foreign" "$t/agents"
  run_install --harness pi --copy --target "$t"
  check "install beside a recorded container replaced by a symlink exits 1" "1" "$status"
  check "the replaced container is reported skipped" "skip: agents (modified since install)" \
    "$(grep '^skip: ' "$tmp/stdout")"
  check "nothing is written through the symlink" "" "$(snapshot "$tmp/foreign")"
  check "summary counts the skipped container" \
    "install: 0 create, 0 update, 6 unchanged, 0 present, 1 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t56_a_directory_replaced_by_a_file_is_skipped_with_its_children() {
  setup
  run_install --harness pi --copy --target "$t"
  rm -r "$t/agents/demo-agent/references"
  printf 'mine' >"$t/agents/demo-agent/references"
  local before dry
  before="$(snapshot "$t")"
  run_install --harness pi --copy --target "$t" --dry-run
  check "dry run beside a replaced directory exits 1" "1" "$status"
  dry="$(sed '$d' "$tmp/stdout")"
  run_install --harness pi --copy --target "$t"
  check "install beside a replaced directory exits 1" "1" "$status"
  check "dry run action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" "$dry"
  check "the replaced directory is reported skipped" \
    "skip: agents/demo-agent/references (modified since install)" \
    "$(grep -x 'skip: agents/demo-agent/references.*' "$tmp/stdout")"
  check "children of the skipped directory print no line" "0" \
    "$(grep -c '^[a-z]*: agents/demo-agent/references/' "$tmp/stdout")"
  check "summary counts one skip" \
    "install: 0 create, 0 update, 11 unchanged, 0 present, 1 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  check "install writes nothing beyond the user's file" "$before" "$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside a replaced directory exits 1" "1" "$status"
  check "uninstall keeps the user's file" "mine" "$(cat "$t/agents/demo-agent/references")"
  check "uninstall reports the user's file kept" \
    "keep: agents/demo-agent/references (modified since install)" \
    "$(grep -x 'keep: agents/demo-agent/references .*' "$tmp/stdout")"
}

t56b_a_directory_replaced_by_a_symlink_is_skipped_with_its_children() {
  setup
  run_install --harness pi --copy --target "$t"
  mv "$t/agents/demo-agent" "$tmp/moved"
  ln -s "$tmp/moved" "$t/agents/demo-agent"
  local moved dry
  moved="$(snapshot "$tmp/moved")"
  run_install --harness pi --copy --target "$t" --dry-run
  check "dry run beside a symlinked directory exits 1" "1" "$status"
  dry="$(sed '$d' "$tmp/stdout")"
  run_install --harness pi --copy --target "$t"
  check "install beside a symlinked directory exits 1" "1" "$status"
  check "dry run action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" "$dry"
  check "the symlinked directory is reported skipped" \
    "skip: agents/demo-agent (modified since install)" \
    "$(grep -x 'skip: agents/demo-agent.*' "$tmp/stdout")"
  check "children of the skipped directory print no line" "1" \
    "$(grep -c '^[a-z]*: agents/demo-agent' "$tmp/stdout")"
  check "install leaves the moved copy untouched" "$moved" "$(snapshot "$tmp/moved")"
}

expect_unreadable_source() {
  local kind="$1" rel="$2"
  chmod 000 "$tmp/repo/$rel"
  run_install --harness pi --target "$t"
  chmod u+rwx "$tmp/repo/$rel"
  check "an unreadable source $kind exits 2" "2" "$status"
  check "an unreadable source $kind is named on stderr" "1" \
    "$(grep -cE "^install: error: unreadable source $kind: .*/$rel\$" "$tmp/stderr")"
  check "an unreadable source $kind prints no report line" "" "$(cat "$tmp/stdout")"
  check "an unreadable source $kind writes nothing" "" "$(snapshot "$t")"
}

t58_an_unreadable_artifact_directory_exits_2_with_nothing_written() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  expect_unreadable_source directory agents/tools/other-agent
}

t59_an_unreadable_nested_source_file_exits_2_with_nothing_written() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  expect_unreadable_source file agents/demo/demo-agent/references/notes.md
}

t60_an_unreadable_nested_source_directory_exits_2_with_nothing_written() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  expect_unreadable_source directory agents/demo/demo-agent/references
}

t57_a_clone_path_with_glob_characters_installs_like_a_plain_path() {
  setup
  cp -R "$tmp/repo" "$tmp/repo[1]"
  local plain_repo bracket_repo mode copy_flag plain_t bracket_t plain_snapshot plain_report plain_manifest s
  plain_repo="$(cd -P "$tmp/repo" && pwd -P)"
  bracket_repo="$(cd -P "$tmp/repo[1]" && pwd -P)"
  for mode in copy link; do
    copy_flag=""
    [ "$mode" != copy ] || copy_flag="--copy"
    plain_t="$tmp/plain-$mode"
    bracket_t="$tmp/bracket-$mode"
    mkdir "$plain_t" "$bracket_t"
    script="$tmp/repo/scripts/$SCRIPT_NAME"
    run_install --harness pi $copy_flag --target "$plain_t"
    plain_snapshot="$(snapshot "$plain_t" | grep -v ' \.agentic-toolkit\.manifest ')"
    plain_snapshot="${plain_snapshot//"$plain_repo"/<repo>}"
    plain_manifest="$(cat "$plain_t/.agentic-toolkit.manifest")"
    plain_manifest="${plain_manifest//"$plain_repo"/<repo>}"
    plain_report="$(normalize_report "$plain_t" "$tmp/stdout")"
    script="$tmp/repo[1]/scripts/$SCRIPT_NAME"
    run_install --harness pi $copy_flag --target "$bracket_t"
    check "$mode install from a bracketed clone exits 0" "0" "$status"
    check "$mode install from a bracketed clone leaves the plain snapshot" "$plain_snapshot" \
      "$(s="$(snapshot "$bracket_t" | grep -v ' \.agentic-toolkit\.manifest ')"; echo "${s//"$bracket_repo"/<repo>}")"
    s="$(cat "$bracket_t/.agentic-toolkit.manifest")"
    check "$mode install from a bracketed clone writes the plain manifest" "$plain_manifest" \
      "${s//"$bracket_repo"/<repo>}"
    check "$mode install from a bracketed clone reports the plain lines" "$plain_report" \
      "$(normalize_report "$bracket_t" "$tmp/stdout")"
    check "$mode install from a bracketed clone installs something" "yes" \
      "$([ -n "$plain_snapshot" ] && echo yes || echo no)"
  done
}

t55d_a_file_replacing_a_copied_directory_drops_the_records_below_it() {
  setup
  run_install --harness pi --copy --target "$t"
  rm -r "$t/agents/demo-agent/references"
  rm -r "$tmp/repo/agents/demo/demo-agent/references"
  printf 'now a file\n' >"$tmp/repo/agents/demo/demo-agent/references"
  run_install --harness pi --copy --target "$t"
  check "reinstall with a file where a directory was exits 0" "0" "$status"
  check "the new file is recorded" "1" \
    "$(grep -c '^file.agents/demo-agent/references.' "$t/.agentic-toolkit.manifest")"
  check "no record is left below the new file" "0" \
    "$(grep -c '^[a-z]*.agents/demo-agent/references/' "$t/.agentic-toolkit.manifest")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall exits 0" "0" "$status"
  check "uninstall leaves no absent record" "0" "$(grep -c '^absent: ' "$tmp/stdout")"
  check "uninstall leaves the target empty" "" "$(snapshot "$t")"
}

t55b_a_link_replacing_a_copied_directory_drops_the_records_below_it() {
  setup
  run_install --harness pi --copy --target "$t"
  rm -rf "$t/agents/demo-agent"
  local sources
  sources="$(snapshot "$tmp/repo")"
  run_install --harness pi --target "$t"
  check "link install over a copy install exits 1" "1" "$status"
  check "no record is left below the new link" "0" \
    "$(grep -c '^[a-z]*.agents/demo-agent/' "$t/.agentic-toolkit.manifest")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall exits 0" "0" "$status"
  check "uninstall leaves the sources untouched" "$sources" "$(snapshot "$tmp/repo")"
  check "uninstall leaves the target empty" "" "$(snapshot "$t")"
}

scenario() {
  local label="$1"
  problems=""
  "$2"
  if [ -z "$problems" ]; then
    echo "ok   [$IMPL] $label"
    passed=$((passed + 1))
  else
    echo "FAIL [$IMPL] $label: $problems"
    failed=$((failed + 1))
  fi
}

t1_unknown_flag_is_usage_error() {
  setup
  run_install --bogus --target "$t"
  check "unknown flag exits 2" "2" "$status"
  check "unknown flag is named on stderr" "yes" \
    "$(grep -qF -- '--bogus' "$tmp/stderr" && echo yes || echo no)"
  check "unknown flag leaves the target empty" "" "$(snapshot "$t")"
}

t2_values_outside_closed_sets_are_rejected() {
  setup
  run_install --harness vim --target "$t"
  check "bad harness exits 2" "2" "$status"
  run_install --lang fr --target "$t"
  check "bad lang exits 2" "2" "$status"
  run_install --target
  check "target without a value exits 2" "2" "$status"
  run_install --target ""
  check "empty target exits 2" "2" "$status"
  check "empty target is named on stderr" "yes" \
    "$(grep -qF -- '--target' "$tmp/stderr" && echo yes || echo no)"
  check "empty target leaves home empty" "" "$(snapshot "$tmp/home")"
  check "rejected values leave the target empty" "" "$(snapshot "$t")"
}

t3_help_prints_usage() {
  setup
  run_install --help
  check "help exits 0" "0" "$status"
  check "help lists --uninstall" "yes" \
    "$(grep -qF -- '--uninstall' "$tmp/stdout" && echo yes || echo no)"
}

t4_target_that_is_a_file_is_environment_error() {
  setup
  printf 'keep me\n' >"$tmp/file"
  run_install --target "$tmp/file"
  check "file target exits 2" "2" "$status"
  check "file target bytes unchanged" "keep me" "$(cat "$tmp/file")"
}

t5_every_agent_in_the_real_repo_is_flattened() {
  setup
  script="$ROOT/scripts/install.sh"
  run_install --target "$t"
  local agent name missing=""
  for agent in "$ROOT"/agents/*/*/AGENT.md; do
    name="$(basename "$(dirname "$agent")")"
    [ -r "$t/agents/$name/AGENT.md" ] || missing="$missing $name"
  done
  check "every agent is readable under agents/<name>" "" "${missing# }"
}

expected_pi_link_layout() {
  local repo="$1"
  printf 'L AGENTS.md -> %s\n' "$repo/harness/PROMPT.md"
  printf 'D agents\n'
  printf 'L agents/demo-agent -> %s\n' "$repo/agents/demo/demo-agent"
  printf 'L agents/other-agent -> %s\n' "$repo/agents/tools/other-agent"
  printf 'F mcp.json %s\n' "$(cksum <"$repo/harness/mcp.example.json")"
  printf 'F settings.json %s\n' "$(cksum <"$repo/harness/settings.example.json")"
  printf 'D skills\n'
  printf 'L skills/demo-skill -> %s\n' "$repo/skills/demo/demo-skill"
}

t6_clean_pi_install_produces_the_layout() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  run_install --harness pi --target "$t"
  check "clean install exits 0" "0" "$status"
  check "clean install produces the pi link layout" "$(expected_pi_link_layout "$repo")" \
    "$(snapshot "$t" | grep -v ' \.agentic-toolkit\.manifest ')"
}

t7_clean_install_reports_each_object() {
  setup
  local expected
  expected="create: AGENTS.md
create: agents
create: agents/demo-agent
create: agents/other-agent
create: mcp.json
create: settings.json
create: skills
create: skills/demo-skill
install: 8 create, 0 update, 0 unchanged, 0 present, 0 skip; harness pi, mode link, lang en, target $t"
  run_install --harness pi --target "$t"
  check "report lists each object and the summary" "$expected" "$(cat "$tmp/stdout")"
}

sha256_of() {
  shasum -a 256 <"$1" | cut -d' ' -f1
}

t8_manifest_records_what_was_created() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  record() { printf '%s\t%s\t%s\n' "$1" "$2" "$3"; }
  {
    printf '# agentic-toolkit manifest v1\n'
    record link AGENTS.md "$repo/harness/PROMPT.md"
    record dir agents -
    record link agents/demo-agent "$repo/agents/demo/demo-agent"
    record link agents/other-agent "$repo/agents/tools/other-agent"
    record file mcp.json "$(sha256_of "$repo/harness/mcp.example.json")"
    record file settings.json "$(sha256_of "$repo/harness/settings.example.json")"
    record dir skills -
    record link skills/demo-skill "$repo/skills/demo/demo-skill"
  } >"$tmp/expected-manifest"
  run_install --harness pi --target "$t"
  check "manifest bytes match the created objects" "yes" \
    "$(cmp -s "$tmp/expected-manifest" "$t/.agentic-toolkit.manifest" && echo yes || echo no)"
}

t9_reinstall_changes_nothing() {
  setup
  run_install --harness pi --target "$t"
  local before
  before="$(snapshot "$t")"
  run_install --harness pi --target "$t"
  check "reinstall exits 0" "0" "$status"
  check "reinstall leaves the snapshot identical" "$before" "$(snapshot "$t")"
}

t10_reinstall_reports_only_unchanged_objects() {
  setup
  local expected
  expected="unchanged: AGENTS.md
unchanged: agents
unchanged: agents/demo-agent
unchanged: agents/other-agent
unchanged: mcp.json
unchanged: settings.json
unchanged: skills
unchanged: skills/demo-skill
install: 0 create, 0 update, 8 unchanged, 0 present, 0 skip; harness pi, mode link, lang en, target $t"
  run_install --harness pi --target "$t"
  run_install --harness pi --target "$t"
  check "reinstall reports unchanged objects and the summary" "$expected" "$(cat "$tmp/stdout")"
}

t11_existing_settings_json_is_left_as_is() {
  setup
  printf '{}x' >"$t/settings.json"
  run_install --harness pi --target "$t"
  check "existing seed exits 0" "0" "$status"
  check "existing seed bytes unchanged" "{}x" "$(cat "$t/settings.json")"
  check "existing seed is reported present" "present: settings.json" \
    "$(grep -x 'present: settings.json' "$tmp/stdout")"
  check "existing seed is not recorded" "0" \
    "$(grep -c '^file.settings.json.' "$t/.agentic-toolkit.manifest")"
}

t12_foreign_link_identical_to_the_plan_is_accepted() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  mkdir "$t/agents"
  ln -s "$repo/agents/demo/demo-agent" "$t/agents/demo-agent"
  run_install --harness pi --target "$t"
  check "identical foreign link exits 0" "0" "$status"
  check "identical foreign link is reported present" \
    "present: agents/demo-agent (not managed)" \
    "$(grep -x 'present: agents/demo-agent (not managed)' "$tmp/stdout")"
  check "identical foreign link is not recorded" "0" \
    "$(grep -c '^link.agents/demo-agent.' "$t/.agentic-toolkit.manifest")"
  check "existing agents directory is not recorded" "0" \
    "$(grep -c '^dir.agents.' "$t/.agentic-toolkit.manifest")"
}

t13_corrupt_manifest_stops_the_run_before_any_write() {
  setup
  local before bad
  for bad in "garbage" "# agentic-toolkit manifest v1
link	AGENTS.md" "# agentic-toolkit manifest v1
fifo	AGENTS.md	x" "# agentic-toolkit manifest v1
link	../escape	x"; do
    rm -rf "$t"
    mkdir "$t"
    printf '%s\n' "$bad" >"$t/.agentic-toolkit.manifest"
    before="$(snapshot "$t")"
    run_install --harness pi --target "$t"
    check "corrupt manifest exits 2" "2" "$status"
    check "corrupt manifest leaves the target unchanged" "$before" "$(snapshot "$t")"
  done
}

t14_foreign_file_is_never_overwritten() {
  setup
  printf 'mine' >"$t/AGENTS.md"
  run_install --harness pi --target "$t"
  check "foreign file exits 1" "1" "$status"
  check "foreign file bytes unchanged" "mine" "$(cat "$t/AGENTS.md")"
  check "foreign file is reported skipped" \
    "skip: AGENTS.md (not installed by this installer)" \
    "$(grep -x 'skip: AGENTS.md.*' "$tmp/stdout")"
  check "foreign file is not recorded" "0" \
    "$(grep -c '^link.AGENTS.md.' "$t/.agentic-toolkit.manifest")"
}

t14b_identical_foreign_file_is_present_not_managed() {
  setup
  cp "$tmp/repo/harness/PROMPT.md" "$t/AGENTS.md"
  run_install --harness pi --copy --target "$t"
  check "identical foreign file exits 0" "0" "$status"
  check "identical foreign file is reported present" \
    "present: AGENTS.md (not managed)" "$(grep -x 'present: AGENTS.md.*' "$tmp/stdout")"
  check "identical foreign file is not recorded" "0" \
    "$(grep -c '^file.AGENTS.md.' "$t/.agentic-toolkit.manifest")"
  check "summary counts the present file" \
    "install: 12 create, 0 update, 0 unchanged, 1 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside the unmanaged file exits 0" "0" "$status"
  check "uninstall leaves the identical file" \
    "F AGENTS.md $(cksum <"$tmp/repo/harness/PROMPT.md")" "$(snapshot "$t")"
}

t15_foreign_agent_directory_is_skipped_whole() {
  setup
  mkdir -p "$t/agents/demo-agent"
  printf 'theirs' >"$t/agents/demo-agent/AGENT.md"
  run_install --harness pi --target "$t"
  check "foreign agent directory exits 1" "1" "$status"
  check "foreign agent file bytes unchanged" "theirs" "$(cat "$t/agents/demo-agent/AGENT.md")"
  check "foreign agent directory stays a real directory" "no" \
    "$([ -L "$t/agents/demo-agent" ] && echo yes || echo no)"
  check "foreign agent directory is reported skipped" \
    "skip: agents/demo-agent (not installed by this installer)" \
    "$(grep -x 'skip: agents/demo-agent.*' "$tmp/stdout")"
  check "other agent is still linked" "yes" \
    "$([ -L "$t/agents/other-agent" ] && echo yes || echo no)"
}

t15b_manifest_stays_in_byte_order_after_a_reinstall_recreates_a_record() {
  setup
  run_install --harness pi --target "$t"
  rm "$t/skills/demo-skill" "$t/agents/demo-agent"
  run_install --harness pi --target "$t"
  check "reinstall after removing a link exits 0" "0" "$status"
  mkdir "$tmp/fresh"
  run_install --harness pi --target "$tmp/fresh"
  check "manifest bytes equal those of a fresh install" "yes" \
    "$(cmp -s "$tmp/fresh/.agentic-toolkit.manifest" "$t/.agentic-toolkit.manifest" && echo yes || echo no)"
}

t15c_missing_target_is_created_and_reported() {
  setup
  local repo new
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  new="$tmp/new-target"
  run_install --harness pi --target "$new"
  check "missing target exits 0" "0" "$status"
  check "missing target gets the pi link layout" "$(expected_pi_link_layout "$repo")" \
    "$(snapshot "$new" | grep -v ' \.agentic-toolkit\.manifest ')"
  check "summary reports the created target" \
    "install: 8 create, 0 update, 0 unchanged, 0 present, 0 skip; harness pi, mode link, lang en, target $new; target created" \
    "$(tail -n 1 "$tmp/stdout")"
  check "target itself is not recorded" "9" "$(wc -l <"$new/.agentic-toolkit.manifest" | tr -d ' ')"
  run_install --harness pi --target "$new"
  check "reinstall does not report a created target" \
    "install: 0 create, 0 update, 8 unchanged, 0 present, 0 skip; harness pi, mode link, lang en, target $new" \
    "$(tail -n 1 "$tmp/stdout")"
}

t16_uninstall_restores_the_clean_target() {
  setup
  run_install --harness pi --target "$t"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall exits 0" "0" "$status"
  check "uninstall leaves the target empty" "" "$(snapshot "$t")"
  check "uninstall reports each removal and the summary" \
    "remove: skills/demo-skill
remove: skills
remove: settings.json
remove: mcp.json
remove: agents/other-agent
remove: agents/demo-agent
remove: agents
remove: AGENTS.md
uninstall: 8 remove, 0 absent, 0 keep; target $t" \
    "$(cat "$tmp/stdout")"
}

t17_second_uninstall_is_a_no_op() {
  setup
  run_install --harness pi --target "$t"
  run_install --harness pi --target "$t" --uninstall
  run_install --harness pi --target "$t" --uninstall
  check "second uninstall exits 0" "0" "$status"
  check "second uninstall reports nothing to uninstall" \
    "uninstall: nothing to uninstall; target $t" "$(cat "$tmp/stdout")"
  check "second uninstall leaves the target empty" "" "$(snapshot "$t")"
}

t21_uninstall_tolerates_an_object_already_removed() {
  setup
  run_install --harness pi --target "$t"
  rm "$t/skills/demo-skill"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with an absent object exits 0" "0" "$status"
  check "absent object is reported" "absent: skills/demo-skill" \
    "$(grep -x 'absent: skills/demo-skill' "$tmp/stdout")"
  check "summary counts the absent object" \
    "uninstall: 7 remove, 1 absent, 0 keep; target $t" "$(tail -n 1 "$tmp/stdout")"
  check "uninstall leaves the target empty" "" "$(snapshot "$t")"
}

t23_uninstall_keeps_a_link_the_user_repointed() {
  setup
  printf 'other' >"$tmp/other"
  run_install --harness pi --target "$t"
  rm "$t/AGENTS.md"
  ln -s "$tmp/other" "$t/AGENTS.md"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with a modified link exits 1" "1" "$status"
  check "modified link is reported kept" "keep: AGENTS.md (modified since install)" \
    "$(grep -x 'keep: AGENTS.md.*' "$tmp/stdout")"
  check "summary counts the kept object" \
    "uninstall: 7 remove, 0 absent, 1 keep; target $t" "$(tail -n 1 "$tmp/stdout")"
  check "modified link is the only thing left" "L AGENTS.md -> $tmp/other" "$(snapshot "$t")"
}

t18_two_full_cycles_give_the_same_result() {
  setup
  local first_install first_uninstall second_install second_uninstall
  run_install --harness pi --target "$t"
  check "first install exits 0" "0" "$status"
  first_install="$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall
  check "first uninstall exits 0" "0" "$status"
  first_uninstall="$(snapshot "$t")"
  run_install --harness pi --target "$t"
  check "second install exits 0" "0" "$status"
  second_install="$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall
  check "second uninstall exits 0" "0" "$status"
  second_uninstall="$(snapshot "$t")"
  check "both installs give the same snapshot" "$first_install" "$second_install"
  check "first uninstall leaves the target empty" "" "$first_uninstall"
  check "second uninstall leaves the target empty" "" "$second_uninstall"
}

t19_uninstall_leaves_a_foreign_file() {
  setup
  printf 'mine' >"$t/AGENTS.md"
  run_install --harness pi --target "$t"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside a foreign file exits 0" "0" "$status"
  check "foreign file bytes unchanged" "mine" "$(cat "$t/AGENTS.md")"
  check "foreign file is the only thing left" "F AGENTS.md $(cksum <"$t/AGENTS.md")" "$(snapshot "$t")"
}

t20_uninstall_leaves_an_unmanaged_identical_link() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  mkdir "$t/agents"
  ln -s "$repo/agents/demo/demo-agent" "$t/agents/demo-agent"
  run_install --harness pi --target "$t"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside an unmanaged link exits 0" "0" "$status"
  check "unmanaged link is the only thing left" \
    "D agents
L agents/demo-agent -> $repo/agents/demo/demo-agent" "$(snapshot "$t")"
}

t22_the_real_repo_uninstalls_cleanly() {
  setup
  script="$ROOT/scripts/install.sh"
  run_install --target "$t"
  check "real repo install exits 0" "0" "$status"
  run_install --target "$t" --uninstall
  check "real repo uninstall exits 0" "0" "$status"
  check "real repo uninstall leaves the target empty" "" "$(snapshot "$t")"
}

t23b_uninstall_keeps_a_seed_file_the_user_modified() {
  setup
  run_install --harness pi --target "$t"
  printf 'edited' >"$t/settings.json"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with a modified seed file exits 1" "1" "$status"
  check "modified seed file is reported kept" "keep: settings.json (modified since install)" \
    "$(grep -x 'keep: settings.json.*' "$tmp/stdout")"
  check "modified seed file bytes unchanged" "edited" "$(cat "$t/settings.json")"
  check "modified seed file is the only thing left" "F settings.json $(cksum <"$t/settings.json")" \
    "$(snapshot "$t")"
}

t23c_uninstall_keeps_a_directory_holding_a_foreign_file() {
  setup
  run_install --harness pi --target "$t"
  printf 'mine' >"$t/agents/notes.txt"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with a non-empty directory exits 0" "0" "$status"
  check "non-empty directory is reported kept" "keep: agents (not empty)" \
    "$(grep -x 'keep: agents.*' "$tmp/stdout")"
  check "summary counts the kept directory" \
    "uninstall: 7 remove, 0 absent, 1 keep; target $t" "$(tail -n 1 "$tmp/stdout")"
  check "directory and foreign file are the only things left" \
    "D agents
F agents/notes.txt $(cksum <"$t/agents/notes.txt")" "$(snapshot "$t")"
}

t23d_a_header_only_manifest_uninstalls_as_zero_records() {
  setup
  printf '# agentic-toolkit manifest v1\n' >"$t/.agentic-toolkit.manifest"
  run_install --harness pi --target "$t" --uninstall
  check "header-only uninstall exits 0" "0" "$status"
  check "header-only uninstall reports zero records" \
    "uninstall: 0 remove, 0 absent, 0 keep; target $t" "$(cat "$tmp/stdout")"
  check "header-only uninstall deletes the manifest" "" "$(snapshot "$t")"
}

t24_dry_run_writes_nothing() {
  setup
  run_install --harness pi --target "$t" --dry-run
  check "dry run exits 0" "0" "$status"
  check "dry run leaves the target empty" "" "$(snapshot "$t")"
}

t25_dry_run_prints_the_same_action_lines_as_the_real_run() {
  setup
  mkdir "$tmp/real"
  run_install --harness pi --target "$t" --dry-run
  local dry
  dry="$(sed '$d' "$tmp/stdout")"
  run_install --harness pi --target "$tmp/real"
  check "dry run action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" "$dry"
  check "dry run prints eight action lines" "8" "$(printf '%s\n' "$dry" | grep -c '^create: ')"
  run_install --harness pi --target "$t" --dry-run
  check "dry run summary" \
    "dry run install: 8 create, 0 update, 0 unchanged, 0 present, 0 skip; nothing written" \
    "$(tail -n 1 "$tmp/stdout")"
}

t26_dry_run_exits_as_the_real_run_would() {
  setup
  printf 'mine' >"$t/AGENTS.md"
  local before
  before="$(snapshot "$t")"
  run_install --harness pi --target "$t" --dry-run
  check "dry run beside a foreign file exits 1" "1" "$status"
  check "dry run beside a foreign file leaves the target unchanged" "$before" "$(snapshot "$t")"
  check "dry run reports the foreign file skipped" \
    "skip: AGENTS.md (not installed by this installer)" \
    "$(grep -x 'skip: AGENTS.md.*' "$tmp/stdout")"
}

t27_dry_run_uninstall_removes_nothing() {
  setup
  run_install --harness pi --target "$t"
  local installed dry
  installed="$(snapshot "$t")"
  run_install --harness pi --target "$t" --uninstall --dry-run
  check "dry-run uninstall exits 0" "0" "$status"
  check "dry-run uninstall leaves the installed snapshot" "$installed" "$(snapshot "$t")"
  dry="$(cat "$tmp/stdout")"
  run_install --harness pi --target "$t" --uninstall
  check "dry-run uninstall action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" \
    "$(printf '%s\n' "$dry" | sed '$d')"
  check "dry-run uninstall summary" \
    "dry run uninstall: 8 remove, 0 absent, 0 keep; nothing written" "$(printf '%s\n' "$dry" | tail -n 1)"
}

t28_lang_es_links_the_spanish_prompt() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  run_install --lang es --target "$t"
  check "lang es exits 0" "0" "$status"
  check "lang es links the Spanish prompt" "$repo/harness/PROMPT.es.md" "$(readlink "$t/AGENTS.md")"
}

t29_language_switch_updates_the_owned_link() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  run_install --target "$t"
  run_install --lang es --target "$t"
  check "language switch exits 0" "0" "$status"
  check "language switch links the Spanish prompt" "$repo/harness/PROMPT.es.md" \
    "$(readlink "$t/AGENTS.md")"
  check "language switch reports an update" "update: AGENTS.md" \
    "$(grep -x 'update: AGENTS.md' "$tmp/stdout")"
  check "language switch summary" \
    "install: 0 create, 1 update, 7 unchanged, 0 present, 0 skip; harness pi, mode link, lang es, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  check "manifest records the new link target" "link	$repo/harness/PROMPT.es.md" \
    "$(awk -F '\t' '$2 == "AGENTS.md" { print $1 FS $3 }' "$t/.agentic-toolkit.manifest")"
  run_install --lang es --target "$t"
  check "repeating the language switch changes nothing" \
    "install: 0 create, 0 update, 8 unchanged, 0 present, 0 skip; harness pi, mode link, lang es, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t29b_dry_run_of_an_update_prints_the_line_and_writes_nothing() {
  setup
  run_install --target "$t"
  local installed dry
  installed="$(snapshot "$t")"
  run_install --lang es --target "$t" --dry-run
  check "dry-run update exits 0" "0" "$status"
  check "dry-run update leaves the installed snapshot" "$installed" "$(snapshot "$t")"
  check "dry-run update reports the update" "update: AGENTS.md" \
    "$(grep -x 'update: AGENTS.md' "$tmp/stdout")"
  check "dry-run update summary" \
    "dry run install: 0 create, 1 update, 7 unchanged, 0 present, 0 skip; nothing written" \
    "$(tail -n 1 "$tmp/stdout")"
  dry="$(sed '$d' "$tmp/stdout")"
  run_install --lang es --target "$t"
  check "dry-run update action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" "$dry"
}

expected_claude_link_layout() {
  local repo="$1"
  printf 'L CLAUDE.md -> %s\n' "$repo/harness/PROMPT.md"
  printf 'D agents\n'
  printf 'L agents/demo-agent -> %s\n' "$repo/agents/demo/demo-agent"
  printf 'L agents/other-agent -> %s\n' "$repo/agents/tools/other-agent"
  printf 'D skills\n'
  printf 'L skills/demo-skill -> %s\n' "$repo/skills/demo/demo-skill"
}

t30_claude_layout() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  run_install --harness claude --target "$t"
  check "claude install exits 0" "0" "$status"
  check "claude install produces the claude link layout" "$(expected_claude_link_layout "$repo")" \
    "$(snapshot "$t" | grep -v ' \.agentic-toolkit\.manifest ')"
  check "claude manifest lists no seed files" "0" \
    "$(grep -c -e settings.json -e mcp.json "$t/.agentic-toolkit.manifest")"
}

t31_pi_target_comes_from_pi_coding_agent_dir() {
  setup
  run_install_env PI_CODING_AGENT_DIR "$t" --harness pi
  check "env target install exits 0" "0" "$status"
  check "agent is installed under PI_CODING_AGENT_DIR" "yes" \
    "$([ -r "$t/agents/demo-agent/AGENT.md" ] && echo yes || echo no)"
  check "home stays empty" "" "$(snapshot "$tmp/home")"
}

t32_pi_falls_back_to_home_pi_agent() {
  setup
  local home="$tmp/home"
  run_install --harness pi
  check "unset variable install exits 0" "0" "$status"
  check "prompt lands under HOME/.pi/agent" "yes" \
    "$([ -L "$home/.pi/agent/AGENTS.md" ] && echo yes || echo no)"
  rm -rf "$home/.pi"
  run_install_env PI_CODING_AGENT_DIR "" --harness pi
  check "empty variable install exits 0" "0" "$status"
  check "empty variable counts as unset" "yes" \
    "$([ -L "$home/.pi/agent/AGENTS.md" ] && echo yes || echo no)"
}

t33_claude_target_comes_from_claude_config_dir() {
  setup
  run_install_env CLAUDE_CONFIG_DIR "$t" --harness claude
  check "env target install exits 0" "0" "$status"
  check "prompt is installed under CLAUDE_CONFIG_DIR" "yes" \
    "$([ -L "$t/CLAUDE.md" ] && echo yes || echo no)"
  check "home stays empty" "" "$(snapshot "$tmp/home")"
}

t34_claude_falls_back_to_home_claude() {
  setup
  local home="$tmp/home"
  run_install --harness claude
  check "unset variable install exits 0" "0" "$status"
  check "prompt lands under HOME/.claude" "yes" \
    "$([ -L "$home/.claude/CLAUDE.md" ] && echo yes || echo no)"
  check "no seed file is written" "" \
    "$(ls "$home/.claude" | grep -e settings.json -e mcp.json)"
  rm -rf "$home/.claude"
  run_install_env CLAUDE_CONFIG_DIR "" --harness claude
  check "empty variable install exits 0" "0" "$status"
  check "empty variable counts as unset" "yes" \
    "$([ -L "$home/.claude/CLAUDE.md" ] && echo yes || echo no)"
}

expected_pi_copy_layout() {
  local repo="$1"
  printf 'F AGENTS.md %s\n' "$(cksum <"$repo/harness/PROMPT.md")"
  printf 'D agents\n'
  printf 'D agents/demo-agent\n'
  printf 'F agents/demo-agent/AGENT.md %s\n' "$(cksum <"$repo/agents/demo/demo-agent/AGENT.md")"
  printf 'D agents/demo-agent/references\n'
  printf 'F agents/demo-agent/references/notes.md %s\n' \
    "$(cksum <"$repo/agents/demo/demo-agent/references/notes.md")"
  printf 'D agents/other-agent\n'
  printf 'F agents/other-agent/AGENT.md %s\n' "$(cksum <"$repo/agents/tools/other-agent/AGENT.md")"
  printf 'F mcp.json %s\n' "$(cksum <"$repo/harness/mcp.example.json")"
  printf 'F settings.json %s\n' "$(cksum <"$repo/harness/settings.example.json")"
  printf 'D skills\n'
  printf 'D skills/demo-skill\n'
  printf 'F skills/demo-skill/SKILL.md %s\n' "$(cksum <"$repo/skills/demo/demo-skill/SKILL.md")"
}

expected_pi_copy_manifest() {
  local repo="$1"
  record() { printf '%s\t%s\t%s\n' "$1" "$2" "$3"; }
  printf '# agentic-toolkit manifest v1\n'
  record file AGENTS.md "$(sha256_of "$repo/harness/PROMPT.md")"
  record dir agents -
  record dir agents/demo-agent -
  record file agents/demo-agent/AGENT.md "$(sha256_of "$repo/agents/demo/demo-agent/AGENT.md")"
  record dir agents/demo-agent/references -
  record file agents/demo-agent/references/notes.md \
    "$(sha256_of "$repo/agents/demo/demo-agent/references/notes.md")"
  record dir agents/other-agent -
  record file agents/other-agent/AGENT.md "$(sha256_of "$repo/agents/tools/other-agent/AGENT.md")"
  record file mcp.json "$(sha256_of "$repo/harness/mcp.example.json")"
  record file settings.json "$(sha256_of "$repo/harness/settings.example.json")"
  record dir skills -
  record dir skills/demo-skill -
  record file skills/demo-skill/SKILL.md "$(sha256_of "$repo/skills/demo/demo-skill/SKILL.md")"
}

t35_copy_mode_writes_real_files_with_the_source_bytes() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  run_install --harness pi --copy --target "$t"
  check "copy install exits 0" "0" "$status"
  check "copy install produces the pi copy layout" "$(expected_pi_copy_layout "$repo")" \
    "$(snapshot "$t" | grep -v ' \.agentic-toolkit\.manifest ')"
  check "copy install creates no link" "" "$(find "$t" -type l)"
  check "copied agent equals its source" "" \
    "$(diff -r "$repo/agents/demo/demo-agent" "$t/agents/demo-agent")"
  check "copy install summary" \
    "install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  expected_pi_copy_manifest "$repo" >"$tmp/expected-manifest"
  check "copy manifest records directories and file hashes" "yes" \
    "$(cmp -s "$tmp/expected-manifest" "$t/.agentic-toolkit.manifest" && echo yes || echo no)"
}

t36_copy_mode_reinstall_changes_nothing() {
  setup
  run_install --harness pi --copy --target "$t"
  local before
  before="$(snapshot "$t")"
  run_install --harness pi --copy --target "$t"
  check "copy reinstall exits 0" "0" "$status"
  check "copy reinstall leaves the snapshot identical" "$before" "$(snapshot "$t")"
  check "copy reinstall reports only unchanged objects" "13" \
    "$(grep -c '^unchanged: ' "$tmp/stdout")"
  check "copy reinstall summary" \
    "install: 0 create, 0 update, 13 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t37_copy_mode_uninstall_restores_the_clean_target() {
  setup
  run_install --harness pi --copy --target "$t"
  run_install --harness pi --target "$t" --uninstall
  check "copy uninstall exits 0" "0" "$status"
  check "copy uninstall leaves the target empty" "" "$(snapshot "$t")"
  check "copy uninstall summary" "uninstall: 13 remove, 0 absent, 0 keep; target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  run_install --harness pi --target "$t" --uninstall
  check "second copy uninstall is a no-op" "uninstall: nothing to uninstall; target $t" \
    "$(cat "$tmp/stdout")"
}

t38_uninstall_keeps_a_modified_copy() {
  setup
  run_install --harness pi --copy --target "$t"
  printf 'local edit\n' >>"$t/agents/demo-agent/AGENT.md"
  local edited
  edited="$(cksum <"$t/agents/demo-agent/AGENT.md")"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall with a modified copy exits 1" "1" "$status"
  check "modified copy is reported kept" \
    "keep: agents/demo-agent/AGENT.md (modified since install)" \
    "$(grep -x 'keep: agents/demo-agent/AGENT.md.*' "$tmp/stdout")"
  check "its directory is reported kept" "keep: agents/demo-agent (not empty)" \
    "$(grep -x 'keep: agents/demo-agent .*' "$tmp/stdout")"
  check "modified copy bytes unchanged" "$edited" "$(cksum <"$t/agents/demo-agent/AGENT.md")"
  check "only the modified copy and its ancestors are left" \
    "D agents
D agents/demo-agent
F agents/demo-agent/AGENT.md $edited" "$(snapshot "$t")"
}

t39_reinstall_refreshes_an_unmodified_copy_whose_source_changed() {
  setup
  local repo notes
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  notes=agents/demo-agent/references/notes.md
  run_install --harness pi --copy --target "$t"
  printf 'new source line\n' >>"$repo/agents/demo/demo-agent/references/notes.md"
  run_install --harness pi --copy --target "$t"
  check "refresh exits 0" "0" "$status"
  check "refresh reports an update" "update: $notes" "$(grep -x "update: $notes" "$tmp/stdout")"
  check "refreshed copy equals the new source" "" \
    "$(diff -r "$repo/agents/demo/demo-agent" "$t/agents/demo-agent")"
  check "refresh summary" \
    "install: 0 create, 1 update, 12 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  check "manifest records the new hash" "$(sha256_of "$repo/agents/demo/demo-agent/references/notes.md")" \
    "$(awk -F '\t' -v d="$notes" '$2 == d { print $3 }' "$t/.agentic-toolkit.manifest")"
  run_install --harness pi --copy --target "$t"
  check "repeating the refresh changes nothing" \
    "install: 0 create, 0 update, 13 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t40_reinstall_never_overwrites_a_modified_copy() {
  setup
  run_install --harness pi --copy --target "$t"
  printf 'local edit\n' >>"$t/agents/demo-agent/AGENT.md"
  local before
  before="$(snapshot "$t")"
  run_install --harness pi --copy --target "$t"
  check "reinstall beside a modified copy exits 1" "1" "$status"
  check "modified copy is reported skipped" \
    "skip: agents/demo-agent/AGENT.md (modified since install)" \
    "$(grep -x 'skip: agents/demo-agent/AGENT.md.*' "$tmp/stdout")"
  check "reinstall leaves the snapshot identical" "$before" "$(snapshot "$t")"
  check "summary counts the skipped copy" \
    "install: 0 create, 0 update, 12 unchanged, 0 present, 1 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t41_a_mode_change_is_refused() {
  setup
  run_install --harness pi --target "$t"
  local linked reason
  linked="$(snapshot "$t")"
  reason="installed in another mode; run --uninstall first"
  run_install --harness pi --copy --target "$t"
  check "mode change exits 1" "1" "$status"
  check "mode change leaves the links untouched" "$linked" "$(snapshot "$t")"
  check "mode change report" "skip: AGENTS.md ($reason)
unchanged: agents
skip: agents/demo-agent ($reason)
skip: agents/other-agent ($reason)
unchanged: mcp.json
unchanged: settings.json
unchanged: skills
skip: skills/demo-skill ($reason)
install: 0 create, 0 update, 4 unchanged, 0 present, 4 skip; harness pi, mode copy, lang en, target $t" \
    "$(cat "$tmp/stdout")"
  run_install --harness pi --target "$t" --uninstall
  run_install --harness pi --copy --target "$t"
  linked="$(snapshot "$t")"
  run_install --harness pi --target "$t"
  check "copy to link change exits 1" "1" "$status"
  check "copy to link change leaves the copies untouched" "$linked" "$(snapshot "$t")"
  check "copy to link change is refused with the same reason" "4" \
    "$(grep -c "^skip: .* ($reason)\$" "$tmp/stdout")"
}

t29c_reinstall_skips_a_link_the_user_repointed() {
  setup
  printf 'other' >"$tmp/other"
  run_install --harness pi --target "$t"
  rm "$t/AGENTS.md"
  ln -s "$tmp/other" "$t/AGENTS.md"
  local before
  before="$(snapshot "$t")"
  run_install --harness pi --target "$t"
  check "reinstall beside a re-pointed link exits 1" "1" "$status"
  check "re-pointed link is reported skipped" "skip: AGENTS.md (modified since install)" \
    "$(grep -x 'skip: AGENTS.md.*' "$tmp/stdout")"
  check "re-pointed link is untouched" "$before" "$(snapshot "$t")"
  check "summary counts the skipped link" \
    "install: 0 create, 0 update, 7 unchanged, 0 present, 1 skip; harness pi, mode link, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
}

t36b_copy_manifest_stays_in_byte_order_after_a_reinstall_recreates_records() {
  setup
  run_install --harness pi --copy --target "$t"
  rm -r "$t/skills/demo-skill"
  rm "$t/agents/demo-agent/AGENT.md" "$t/settings.json"
  run_install --harness pi --copy --target "$t"
  check "copy reinstall after removals exits 0" "0" "$status"
  check "copy reinstall recreates the removed objects" \
    "install: 4 create, 0 update, 9 unchanged, 0 present, 0 skip; harness pi, mode copy, lang en, target $t" \
    "$(tail -n 1 "$tmp/stdout")"
  mkdir "$tmp/fresh"
  run_install --harness pi --copy --target "$tmp/fresh"
  check "copy manifest bytes equal those of a fresh install" "yes" \
    "$(cmp -s "$tmp/fresh/.agentic-toolkit.manifest" "$t/.agentic-toolkit.manifest" && echo yes || echo no)"
}

t37b_claude_copy_round_trip_leaves_the_target_empty() {
  setup
  local repo
  repo="$(cd -P "$tmp/repo" && pwd -P)"
  run_install --harness claude --copy --target "$t"
  check "claude copy install exits 0" "0" "$status"
  check "claude copy install has no link and no seed file" "" \
    "$(find "$t" -type l; ls "$t" | grep -e settings.json -e mcp.json)"
  check "claude copy install writes CLAUDE.md with the prompt bytes" "" \
    "$(diff "$repo/harness/PROMPT.md" "$t/CLAUDE.md")"
  check "claude copy agent equals its source" "" \
    "$(diff -r "$repo/skills/demo/demo-skill" "$t/skills/demo-skill")"
  run_install --harness claude --target "$t" --uninstall
  check "claude copy uninstall exits 0" "0" "$status"
  check "claude copy uninstall leaves the target empty" "" "$(snapshot "$t")"
}

t36c_dry_run_in_copy_mode_prints_the_real_lines_and_writes_nothing() {
  setup
  run_install --harness pi --copy --target "$t" --dry-run
  check "copy dry run exits 0" "0" "$status"
  check "copy dry run leaves the target empty" "" "$(snapshot "$t")"
  check "copy dry run summary" \
    "dry run install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; nothing written" \
    "$(tail -n 1 "$tmp/stdout")"
  local dry
  dry="$(sed '$d' "$tmp/stdout")"
  mkdir "$tmp/real"
  run_install --harness pi --copy --target "$tmp/real"
  check "copy dry run action lines equal the real run's" "$(sed '$d' "$tmp/stdout")" "$dry"
  run_install --harness pi --copy --target "$tmp/real"
  printf 'local edit\n' >>"$tmp/real/agents/demo-agent/AGENT.md"
  printf 'new source line\n' >>"$tmp/repo/agents/demo/demo-agent/references/notes.md"
  local installed
  installed="$(snapshot "$tmp/real")"
  run_install --harness pi --copy --target "$tmp/real" --dry-run
  check "copy dry run beside a modified copy exits 1" "1" "$status"
  check "copy dry run of an update leaves the target unchanged" "$installed" "$(snapshot "$tmp/real")"
  dry="$(sed '$d' "$tmp/stdout")"
  run_install --harness pi --copy --target "$tmp/real"
  check "copy dry run lines equal the real run's with an update and a skip" \
    "$(sed '$d' "$tmp/stdout")" "$dry"
  check "the update and the skip are both reported" "2" \
    "$(printf '%s\n' "$dry" | grep -c -e '^update: ' -e '^skip: ')"
}

t61_an_unrecorded_symlinked_container_is_installed_through() {
  setup
  local copy_flag before_target before_other
  for copy_flag in --copy ""; do
    [ "$IMPL" = sh ] || [ -n "$copy_flag" ] || continue
    rm -rf "$t" "$tmp/other"
    mkdir "$t" "$tmp/other"
    ln -s "$tmp/other" "$t/agents"
    before_target="$(snapshot "$t")"
    run_install --harness pi $copy_flag --target "$t"
    check "[$copy_flag] install beside an unrecorded symlinked container exits 0" "0" "$status"
    check "[$copy_flag] the symlinked container is reported present" "present: agents" \
      "$(grep -x 'present: agents.*' "$tmp/stdout")"
    check "[$copy_flag] both entries are created through the symlink" "yes" \
      "$([ -e "$tmp/other/demo-agent" ] && [ -e "$tmp/other/other-agent" ] && echo yes || echo no)"
    check "[$copy_flag] the container itself is not recorded" "0" \
      "$(grep -c '^dir.agents.-$' "$t/.agentic-toolkit.manifest")"
    check "[$copy_flag] no entry is skipped" "0" "$(grep -c '^skip: ' "$tmp/stdout")"
    before_other="$(snapshot "$tmp/other")"
    run_install --harness pi $copy_flag --target "$t"
    check "[$copy_flag] reinstall exits 0" "0" "$status"
    check "[$copy_flag] reinstall creates nothing" "0" "$(grep -c '^create: ' "$tmp/stdout")"
    check "[$copy_flag] reinstall leaves the symlinked directory unchanged" "$before_other" \
      "$(snapshot "$tmp/other")"
    run_install --harness pi --target "$t" --uninstall
    check "[$copy_flag] uninstall exits 0" "0" "$status"
    check "[$copy_flag] uninstall keeps the container symlink" "yes" \
      "$([ -L "$t/agents" ] && echo yes || echo no)"
    check "[$copy_flag] uninstall leaves the symlinked directory empty" "" "$(snapshot "$tmp/other")"
    check "[$copy_flag] uninstall restores the target" "$before_target" "$(snapshot "$t")"
  done
}

manifest_dests() {
  tail -n +2 "$1/.agentic-toolkit.manifest" | cut -f2 | LC_ALL=C sort
}

disk_dests() {
  find "$1" ! -path "$1" ! -name .agentic-toolkit.manifest | sed "s|^$1/||" | LC_ALL=C sort
}

t62_a_signal_between_create_and_record_leaves_no_unrecorded_object() {
  setup
  local real_cp shim="$tmp/shim"
  real_cp="$(command -v cp)"
  mkdir "$shim"
  printf '#!/bin/sh\ncase "$2" in */demo-agent/AGENT.md) kill -TERM "$PPID" ;; esac\nexec %s "$@"\n' "$real_cp" >"$shim/cp"
  chmod +x "$shim/cp"
  run_install_env PATH "$shim:$PATH" --harness pi --copy --target "$t"
  check "an interrupted install exits 2" "2" "$status"
  check "an interrupted install says so" "install: error: interrupted" "$(cat "$tmp/stderr")"
  check "the object copied when the signal arrived exists" "yes" \
    "$([ -f "$t/agents/demo-agent/AGENT.md" ] && echo yes || echo no)"
  check "the loop stopped before the next entry" "no" \
    "$([ -e "$t/agents/other-agent" ] && echo yes || echo no)"
  check "the manifest lists every object on disk" "$(disk_dests "$t")" "$(manifest_dests "$t")"
  run_install --harness pi --copy --target "$t"
  check "a rerun after the interruption exits 0" "0" "$status"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall after the interruption exits 0" "0" "$status"
  check "uninstall after the interruption leaves the target empty" "" "$(snapshot "$t")"
}

t63_an_unreadable_category_directory_exits_2_with_nothing_written() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  expect_unreadable_source directory agents/demo
  expect_unreadable_source directory skills/demo
}

t64_unreadable_skill_sources_exit_2_with_nothing_written() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  expect_unreadable_source directory skills/demo/demo-skill
  expect_unreadable_source file skills/demo/demo-skill/SKILL.md
}

t65_hidden_categories_are_neither_planned_nor_checked() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  local container
  for container in agents skills; do
    mkdir -p "$tmp/repo/$container/.hidden/hid-artifact"
    printf 'x\n' >"$tmp/repo/$container/.hidden/hid-artifact/AGENT.md"
    printf 'x\n' >"$tmp/repo/$container/.hidden/hid-artifact/SKILL.md"
    chmod 000 "$tmp/repo/$container/.hidden"
  done
  run_install --harness pi --copy --target "$t"
  for container in agents skills; do
    chmod u+rwx "$tmp/repo/$container/.hidden"
  done
  check "an unreadable hidden category does not fail the install" "0" "$status"
  check "nothing from a hidden category is installed" "0" "$(snapshot "$t" | grep -c hid-artifact)"
  check "the visible artifacts are installed" "yes" \
    "$([ -f "$t/agents/demo-agent/AGENT.md" ] && [ -f "$t/skills/demo-skill/SKILL.md" ] && echo yes || echo no)"
}

t66_an_unset_home_without_a_target_exits_2() {
  setup
  local harness
  for harness in pi claude; do
    run_install_no_home --harness "$harness"
    check "[$harness] no home and no target exits 2" "2" "$status"
    check "[$harness] no home and no target names the cause" \
      "install: error: HOME is not set; pass --target DIR" "$(cat "$tmp/stderr")"
    check "[$harness] no home and no target prints no report line" "" "$(cat "$tmp/stdout")"
    check "[$harness] no home and no target creates nothing in the working directory" "" \
      "$(snapshot "$tmp/cwd")"
    run_install_no_home --harness "$harness" --dry-run
    check "[$harness] the dry run exits 2 as well" "2" "$status"
  done
  run_install_no_home --target "$t"
  check "an explicit target needs no home" "0" "$status"
  check "an explicit target installs the prompt" "yes" "$([ -e "$t/AGENTS.md" ] && echo yes || echo no)"
}

t67_backslashes_in_names_are_reported_and_handled_verbatim() {
  setup
  local rel=agents/demo-agent/references
  [ "$IMPL" != sh ] || printf 'x\n' >"$tmp/repo/agents/demo/demo-agent/references/note\\tfile.md"
  run_install --harness pi --copy --target "$t"
  check "install of a source named with a backslash exits 0" "0" "$status"
  if [ "$IMPL" = sh ]; then
    check "the report names the backslash file verbatim" "create: $rel/note\\tfile.md" \
      "$(grep -F -x "create: $rel/note\\tfile.md" "$tmp/stdout")"
    check "the manifest names the backslash file verbatim" "1" \
      "$(cut -f2 "$t/.agentic-toolkit.manifest" | grep -c -F -x "$rel/note\\tfile.md")"
  fi
  printf 'mine' >"$t/$rel/\\cnote.md"
  run_install --harness pi --target "$t" --uninstall
  check "uninstall beside a foreign backslash file exits 0" "0" "$status"
  check "the directory holding the foreign backslash file is kept as not empty" \
    "keep: $rel (not empty)" "$(grep -F -x "keep: $rel (not empty)" "$tmp/stdout")"
  if [ "$IMPL" = sh ]; then
    check "the backslash source file is removed verbatim" "remove: $rel/note\\tfile.md" \
      "$(grep -F -x "remove: $rel/note\\tfile.md" "$tmp/stdout")"
  fi
  check "the foreign backslash file survives" "mine" "$(cat "$t/$rel/\\cnote.md")"
}

t68_a_tab_in_the_clone_path_exits_2_before_the_target_is_created() {
  setup
  local tab_repo="$tmp/re$(printf '\t')po" fresh="$tmp/fresh-target" dry_flag
  cp -R "$tmp/repo" "$tab_repo"
  script="$tab_repo/scripts/$SCRIPT_NAME"
  for dry_flag in "" --dry-run; do
    rm -rf "$fresh"
    run_install --harness pi $dry_flag --target "$fresh"
    check "[$dry_flag] a tab in the clone path exits 2" "2" "$status"
    check "[$dry_flag] a tab in the clone path names the error" "1" \
      "$(grep -c '^install: error: path contains a tab or newline: ' "$tmp/stderr")"
    check "[$dry_flag] a tab in the clone path prints no report line" "" "$(cat "$tmp/stdout")"
    check "[$dry_flag] the target is not created" "no" "$([ -e "$fresh" ] && echo yes || echo no)"
  done
  if [ "$IMPL" = sh ]; then
    run_install --harness pi --target "$fresh"
    check "the error names the offending source path" "1" \
      "$(grep -c -F "re$(printf '\t')po/harness/PROMPT.md" "$tmp/stderr")"
  fi
}

t69_a_dangling_symlink_target_exits_2_in_every_run() {
  setup
  local dangling="$tmp/dangling" flag
  ln -s "$tmp/nowhere" "$dangling"
  for flag in "" --dry-run --uninstall; do
    run_install --harness pi $flag --target "$dangling"
    check "[$flag] a dangling symlink target exits 2" "2" "$status"
    check "[$flag] a dangling symlink target names the error" \
      "install: error: target is not a directory: $dangling" "$(cat "$tmp/stderr")"
    check "[$flag] a dangling symlink target prints no report line" "" "$(cat "$tmp/stdout")"
    check "[$flag] the symlink is left dangling" "yes" \
      "$([ -L "$dangling" ] && [ ! -e "$tmp/nowhere" ] && echo yes || echo no)"
  done
}

t70_a_manifest_write_failure_exits_2_and_names_the_cause() {
  setup
  if [ "$(id -u)" = 0 ]; then
    return
  fi
  cp "$tmp/repo/harness/PROMPT.md" "$t/AGENTS.md"
  printf '{}\n' >"$t/settings.json"
  printf '{}\n' >"$t/mcp.json"
  mkdir "$t/agents" "$t/skills"
  chmod 555 "$t"
  run_install --harness pi --copy --target "$t"
  chmod 755 "$t"
  check "an unwritable manifest exits 2" "2" "$status"
  check "an unwritable manifest is named on stderr" "1" \
    "$(grep -c '^install: error: cannot write the manifest' "$tmp/stderr")"
  if [ "$IMPL" = pwsh ]; then
    check "the manifest error carries the cause" "1" \
      "$(grep -c '^install: error: cannot write the manifest: .\{1,\}$' "$tmp/stderr")"
  fi
  check "no manifest is left behind" "no" \
    "$([ -e "$t/.agentic-toolkit.manifest" ] && echo yes || echo no)"
}

t71_a_manifest_with_a_utf8_bom_is_rejected() {
  setup
  local flag before
  printf '\357\273\277# agentic-toolkit manifest v1\ndir\tagents\t-\n' >"$t/.agentic-toolkit.manifest"
  before="$(snapshot "$t")"
  for flag in "" --dry-run --uninstall; do
    run_install --harness pi --copy $flag --target "$t"
    check "[$flag] a manifest with a BOM exits 2" "2" "$status"
    check "[$flag] a manifest with a BOM is reported malformed" "1" \
      "$(grep -c '^install: error: unreadable or malformed manifest: ' "$tmp/stderr")"
    check "[$flag] a manifest with a BOM leaves the target unchanged" "$before" "$(snapshot "$t")"
  done
}

t72_the_script_run_through_a_symlink_resolves_the_clone() {
  setup
  local link repo_real
  repo_real="$(cd -P "$tmp/repo" && pwd -P)"
  mkdir "$tmp/bin" "$tmp/bin2"
  ln -s "$tmp/repo/scripts/install.sh" "$tmp/bin/agentic-install"
  ln -s ../repo/scripts/install.sh "$tmp/bin2/agentic-install"
  ln -s "$tmp/bin2/agentic-install" "$tmp/bin/chained"
  for link in bin/agentic-install bin2/agentic-install bin/chained; do
    rm -rf "$t"
    mkdir "$t"
    script="$tmp/$link"
    run_install --harness pi --target "$t"
    check "[$link] install through a symlink exits 0" "0" "$status"
    check "[$link] the prompt link points into the clone" "$repo_real/harness/PROMPT.md" \
      "$(readlink "$t/AGENTS.md")"
    check "[$link] the agents are linked from the clone" "$repo_real/agents/demo/demo-agent" \
      "$(readlink "$t/agents/demo-agent")"
    run_install --harness pi --target "$t" --uninstall
    check "[$link] uninstall through a symlink exits 0" "0" "$status"
    check "[$link] uninstall through a symlink leaves the target empty" "" "$(snapshot "$t")"
  done
}

if [ "$IMPL" = sh ]; then
scenario "T1 an unknown flag is a usage error" t1_unknown_flag_is_usage_error
scenario "T2 values outside the closed sets are rejected" t2_values_outside_closed_sets_are_rejected
scenario "T3 help prints usage" t3_help_prints_usage
scenario "T4 a target that is a file is an environment error" t4_target_that_is_a_file_is_environment_error
scenario "T5 every agent in the real repo is flattened" t5_every_agent_in_the_real_repo_is_flattened
scenario "T6 a clean pi install produces the layout" t6_clean_pi_install_produces_the_layout
scenario "T7 a clean install reports each object" t7_clean_install_reports_each_object
scenario "T8 the manifest records what was created" t8_manifest_records_what_was_created
scenario "T9 reinstall changes nothing" t9_reinstall_changes_nothing
scenario "T10 reinstall reports only unchanged objects" t10_reinstall_reports_only_unchanged_objects
scenario "T11 an existing settings.json is left as is" t11_existing_settings_json_is_left_as_is
scenario "T12 a foreign link identical to the plan is accepted" t12_foreign_link_identical_to_the_plan_is_accepted
scenario "T13 a corrupt manifest stops the run before any write" t13_corrupt_manifest_stops_the_run_before_any_write
scenario "T14 a foreign file is never overwritten" t14_foreign_file_is_never_overwritten
scenario "T14b an identical foreign file is present, not managed" t14b_identical_foreign_file_is_present_not_managed
scenario "T15 a foreign agent directory is skipped whole" t15_foreign_agent_directory_is_skipped_whole
scenario "T15b the manifest stays in byte order after a reinstall recreates a record" t15b_manifest_stays_in_byte_order_after_a_reinstall_recreates_a_record

scenario "T15c a missing target is created and reported" t15c_missing_target_is_created_and_reported
scenario "T16 uninstall restores the clean target" t16_uninstall_restores_the_clean_target
scenario "T17 a second uninstall is a no-op" t17_second_uninstall_is_a_no_op
scenario "T21 uninstall tolerates an object already removed" t21_uninstall_tolerates_an_object_already_removed
scenario "T23 uninstall keeps a link the user re-pointed" t23_uninstall_keeps_a_link_the_user_repointed
scenario "T18 two full cycles give the same result" t18_two_full_cycles_give_the_same_result
scenario "T19 uninstall leaves a foreign file" t19_uninstall_leaves_a_foreign_file
scenario "T20 uninstall leaves an unmanaged identical link" t20_uninstall_leaves_an_unmanaged_identical_link
scenario "T22 the real repo uninstalls cleanly" t22_the_real_repo_uninstalls_cleanly
scenario "T23b uninstall keeps a seed file the user modified" t23b_uninstall_keeps_a_seed_file_the_user_modified
scenario "T23c uninstall keeps a directory holding a foreign file" t23c_uninstall_keeps_a_directory_holding_a_foreign_file

scenario "T23d a header-only manifest uninstalls as zero records" t23d_a_header_only_manifest_uninstalls_as_zero_records
scenario "T24 dry run writes nothing" t24_dry_run_writes_nothing
scenario "T25 dry run prints the same action lines as the real run" t25_dry_run_prints_the_same_action_lines_as_the_real_run
scenario "T26 dry run exits as the real run would" t26_dry_run_exits_as_the_real_run_would
scenario "T27 a dry-run uninstall removes nothing" t27_dry_run_uninstall_removes_nothing

scenario "T28 --lang es links the Spanish prompt" t28_lang_es_links_the_spanish_prompt
scenario "T29 a language switch updates the owned link" t29_language_switch_updates_the_owned_link
scenario "T29b a dry run of an update prints the line and writes nothing" t29b_dry_run_of_an_update_prints_the_line_and_writes_nothing

scenario "T30 the claude layout" t30_claude_layout
scenario "T31 the pi target comes from PI_CODING_AGENT_DIR" t31_pi_target_comes_from_pi_coding_agent_dir
scenario "T32 pi falls back to HOME/.pi/agent" t32_pi_falls_back_to_home_pi_agent
scenario "T33 the claude target comes from CLAUDE_CONFIG_DIR" t33_claude_target_comes_from_claude_config_dir
scenario "T34 claude falls back to HOME/.claude" t34_claude_falls_back_to_home_claude

scenario "T35 copy mode writes real files with the source bytes" t35_copy_mode_writes_real_files_with_the_source_bytes
scenario "T36 a copy-mode reinstall changes nothing" t36_copy_mode_reinstall_changes_nothing
scenario "T37 a copy-mode uninstall restores the clean target" t37_copy_mode_uninstall_restores_the_clean_target
scenario "T38 uninstall keeps a modified copy" t38_uninstall_keeps_a_modified_copy
scenario "T39 a reinstall refreshes an unmodified copy whose source changed" t39_reinstall_refreshes_an_unmodified_copy_whose_source_changed
scenario "T40 a reinstall never overwrites a modified copy" t40_reinstall_never_overwrites_a_modified_copy
scenario "T41 a mode change is refused" t41_a_mode_change_is_refused
scenario "T29c a reinstall skips a link the user re-pointed" t29c_reinstall_skips_a_link_the_user_repointed
scenario "T36b the copy manifest stays in byte order after a reinstall recreates records" t36b_copy_manifest_stays_in_byte_order_after_a_reinstall_recreates_records
scenario "T36c a dry run in copy mode prints the real lines and writes nothing" t36c_dry_run_in_copy_mode_prints_the_real_lines_and_writes_nothing
scenario "T37b a claude copy round trip leaves the target empty" t37b_claude_copy_round_trip_leaves_the_target_empty
scenario "T53 an unreadable manifest exits 2 with nothing written" t53_unreadable_inputs_exit_2_with_nothing_written
scenario "T53b an unreadable source directory exits 2 with nothing written" t53b_unreadable_source_directory_exits_2_with_nothing_written
scenario "T54 manifest dests differing only by case are distinct" t54_manifest_dests_differing_only_by_case_are_distinct
scenario "T55 nothing is followed through a symlinked directory" t55_nothing_is_followed_through_a_symlinked_directory
scenario "T55b a link replacing a copied directory drops the records below it" t55b_a_link_replacing_a_copied_directory_drops_the_records_below_it
scenario "T55c install never writes through a symlinked container" t55c_install_never_writes_through_a_symlinked_container
scenario "T55d a file replacing a copied directory drops the records below it" t55d_a_file_replacing_a_copied_directory_drops_the_records_below_it
scenario "T56 a directory replaced by a file is skipped with its children" t56_a_directory_replaced_by_a_file_is_skipped_with_its_children
scenario "T56b a directory replaced by a symlink is skipped with its children" t56b_a_directory_replaced_by_a_symlink_is_skipped_with_its_children
scenario "T57 a clone path with glob characters installs like a plain path" t57_a_clone_path_with_glob_characters_installs_like_a_plain_path
scenario "T58 an unreadable artifact directory exits 2 with nothing written" t58_an_unreadable_artifact_directory_exits_2_with_nothing_written
scenario "T59 an unreadable nested source file exits 2 with nothing written" t59_an_unreadable_nested_source_file_exits_2_with_nothing_written
scenario "T60 an unreadable nested source directory exits 2 with nothing written" t60_an_unreadable_nested_source_directory_exits_2_with_nothing_written
scenario "T61 an unrecorded symlinked container is installed through" t61_an_unrecorded_symlinked_container_is_installed_through
scenario "T62 a signal between create and record leaves no unrecorded object" t62_a_signal_between_create_and_record_leaves_no_unrecorded_object
scenario "T63 an unreadable category directory exits 2 with nothing written" t63_an_unreadable_category_directory_exits_2_with_nothing_written
scenario "T64 unreadable skill sources exit 2 with nothing written" t64_unreadable_skill_sources_exit_2_with_nothing_written
scenario "T65 hidden categories are neither planned nor checked" t65_hidden_categories_are_neither_planned_nor_checked
scenario "T66 an unset home without a target exits 2" t66_an_unset_home_without_a_target_exits_2
scenario "T67 backslashes in names are reported and handled verbatim" t67_backslashes_in_names_are_reported_and_handled_verbatim
scenario "T68 a tab in the clone path exits 2 before the target is created" t68_a_tab_in_the_clone_path_exits_2_before_the_target_is_created
scenario "T69 a dangling symlink target exits 2 in every run" t69_a_dangling_symlink_target_exits_2_in_every_run
scenario "T70 a manifest write failure exits 2 and names the cause" t70_a_manifest_write_failure_exits_2_and_names_the_cause
scenario "T71 a manifest with a UTF-8 BOM is rejected" t71_a_manifest_with_a_utf8_bom_is_rejected
scenario "T72 the script run through a symlink resolves the clone" t72_the_script_run_through_a_symlink_resolves_the_clone
fi

if [ "$IMPL" = pwsh ]; then
scenario "T42 usage errors exit 2" t42_usage_errors_exit_2
scenario "T43 a clean install equals install.sh --copy" t43_clean_install_equals_install_sh_copy
scenario "T44 a reinstall changes nothing" t44_reinstall_changes_nothing
scenario "T44b the manifest stays in byte order after a reinstall recreates a record" t44b_manifest_stays_in_byte_order_after_a_reinstall_recreates_a_record
scenario "T45 an uninstall restores the clean target" t45_uninstall_restores_the_clean_target
scenario "T46 a second uninstall is a no-op" t46_second_uninstall_is_a_no_op
scenario "T47 a dry run writes nothing" t47_dry_run_writes_nothing
scenario "T48 two full cycles give the same result" t48_two_full_cycles_give_the_same_result
scenario "T49 a foreign file is never overwritten" t49_foreign_file_is_never_overwritten
scenario "T49b an identical foreign file is present, not managed" t49b_identical_foreign_file_is_present_not_managed
scenario "T49c a foreign agent directory is skipped whole" t49c_foreign_agent_directory_is_skipped_whole
scenario "T50 uninstall keeps a modified copy" t50_uninstall_keeps_a_modified_copy
scenario "T50b a reinstall never overwrites a modified copy" t50b_reinstall_never_overwrites_a_modified_copy
scenario "T51 claude falls back to HOME/.claude" t51_claude_falls_back_to_home_claude
scenario "T52 a manifest with link records is refused" t52_a_manifest_with_link_records_is_refused
scenario "T53 an unreadable manifest exits 2 with nothing written" t53_unreadable_inputs_exit_2_with_nothing_written
scenario "T53b an unreadable source directory exits 2 with nothing written" t53b_unreadable_source_directory_exits_2_with_nothing_written
scenario "T54 manifest dests differing only by case are distinct" t54_manifest_dests_differing_only_by_case_are_distinct
scenario "T55 nothing is followed through a symlinked directory" t55_nothing_is_followed_through_a_symlinked_directory
scenario "T55c install never writes through a symlinked container" t55c_install_never_writes_through_a_symlinked_container
scenario "T55d a file replacing a copied directory drops the records below it" t55d_a_file_replacing_a_copied_directory_drops_the_records_below_it
scenario "T56 a directory replaced by a file is skipped with its children" t56_a_directory_replaced_by_a_file_is_skipped_with_its_children
scenario "T56b a directory replaced by a symlink is skipped with its children" t56b_a_directory_replaced_by_a_symlink_is_skipped_with_its_children
scenario "T57 a clone path with glob characters installs like a plain path" t57_a_clone_path_with_glob_characters_installs_like_a_plain_path
scenario "T58 an unreadable artifact directory exits 2 with nothing written" t58_an_unreadable_artifact_directory_exits_2_with_nothing_written
scenario "T59 an unreadable nested source file exits 2 with nothing written" t59_an_unreadable_nested_source_file_exits_2_with_nothing_written
scenario "T60 an unreadable nested source directory exits 2 with nothing written" t60_an_unreadable_nested_source_directory_exits_2_with_nothing_written
scenario "T61 an unrecorded symlinked container is installed through" t61_an_unrecorded_symlinked_container_is_installed_through
scenario "T63 an unreadable category directory exits 2 with nothing written" t63_an_unreadable_category_directory_exits_2_with_nothing_written
scenario "T64 unreadable skill sources exit 2 with nothing written" t64_unreadable_skill_sources_exit_2_with_nothing_written
scenario "T65 hidden categories are neither planned nor checked" t65_hidden_categories_are_neither_planned_nor_checked
scenario "T66 an unset home without a target exits 2" t66_an_unset_home_without_a_target_exits_2
scenario "T67 backslashes in names are reported and handled verbatim" t67_backslashes_in_names_are_reported_and_handled_verbatim
scenario "T68 a tab in the clone path exits 2 before the target is created" t68_a_tab_in_the_clone_path_exits_2_before_the_target_is_created
scenario "T69 a dangling symlink target exits 2 in every run" t69_a_dangling_symlink_target_exits_2_in_every_run
scenario "T70 a manifest write failure exits 2 and names the cause" t70_a_manifest_write_failure_exits_2_and_names_the_cause
scenario "T71 a manifest with a UTF-8 BOM is rejected" t71_a_manifest_with_a_utf8_bom_is_rejected
fi

echo "install tests ($IMPL): $passed passed, $failed failed"
[ "$failed" -eq 0 ]
