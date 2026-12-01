#!/usr/bin/env sh
# Install agents, skills, the harness prompt and seed files into a pi or
# Claude Code target.
#
# Usage: scripts/install.sh [--harness pi|claude] [--target DIR] [--lang en|es]
#                           [--copy] [--dry-run] [--uninstall] [-h|--help]

set -u

usage() {
  cat <<'USAGE'
usage: install.sh [--harness pi|claude] [--target DIR] [--lang en|es]
                  [--copy] [--dry-run] [--uninstall] [-h|--help]

  --harness H   pi (default) or claude
  --target DIR  harness directory; default per harness
  --lang L      en (default) or es
  --copy        copy files instead of creating symlinks
  --dry-run     print the actions and write nothing
  --uninstall   remove what a previous run installed
  -h, --help    print this help
USAGE
}

fail() {
  printf 'install: error: %s\n' "$1" >&2
  exit 2
}

need_value() {
  [ "$#" -ge 2 ] || fail "$1 needs a value"
}

harness=pi
lang=en
target=
mode=link
dry_run=0
uninstall=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    -h | --help) usage; exit 0 ;;
    --harness) need_value "$@"; harness=$2; shift 2 ;;
    --target) need_value "$@"; [ -n "$2" ] || fail "--target needs a non-empty value"; target=$2; shift 2 ;;
    --lang) need_value "$@"; lang=$2; shift 2 ;;
    --copy) mode=copy; shift ;;
    --dry-run) dry_run=1; shift ;;
    --uninstall) uninstall=1; shift ;;
    *) fail "unknown argument: $1" ;;
  esac
done

case "$harness" in
  pi | claude) ;;
  *) fail "invalid --harness value: $harness (expected pi or claude)" ;;
esac

case "$lang" in
  en | es) ;;
  *) fail "invalid --lang value: $lang (expected en or es)" ;;
esac

case "$harness" in
  pi)
    prompt_dest=AGENTS.md
    seed_files="settings.json mcp.json"
    env_target=${PI_CODING_AGENT_DIR:-}
    home_subdir=.pi/agent
    ;;
  claude)
    prompt_dest=CLAUDE.md
    seed_files=
    env_target=${CLAUDE_CONFIG_DIR:-}
    home_subdir=.claude
    ;;
esac

[ -n "$target" ] || target=$env_target
if [ -z "$target" ]; then
  [ -n "${HOME:-}" ] || fail "HOME is not set; pass --target DIR"
  target=$HOME/$home_subdir
fi

case "$target" in
  /*) ;;
  *) target=$PWD/$target ;;
esac

if { [ -e "$target" ] || [ -L "$target" ]; } && [ ! -d "$target" ]; then
  fail "target is not a directory: $target"
fi

LC_ALL=C
export LC_ALL

tab=$(printf '\t')
nl='
'

script_path=$0
while [ -L "$script_path" ]; do
  script_link=$(readlink "$script_path")
  case $script_link in
    /*) script_path=$script_link ;;
    *) script_path=$(dirname "$script_path")/$script_link ;;
  esac
done
ROOT=$(cd -P "$(dirname "$script_path")/.." && pwd -P)

case $lang in
  en) prompt_source=$ROOT/harness/PROMPT.md ;;
  es) prompt_source=$ROOT/harness/PROMPT.es.md ;;
esac

require_readable_dir() {
  [ -r "$1" ] && [ -x "$1" ] || fail "unreadable source directory: $1"
}

require_readable_file() {
  [ -r "$1" ] || fail "unreadable source file: $1"
}

check_artifact_tree() {
  while IFS= read -r source_entry; do
    [ -n "$source_entry" ] || continue
    if [ -d "$source_entry" ]; then
      require_readable_dir "$source_entry"
    else
      require_readable_file "$source_entry"
    fi
  done <<EOF
$(find "$1" \( -type d -o -type f \) 2>/dev/null)
EOF
}

walk_artifacts() {
  for container in agents skills; do
    [ -d "$ROOT/$container" ] || continue
    require_readable_dir "$ROOT/$container"
    marker=AGENT.md
    [ "$container" != skills ] || marker=SKILL.md
    for category_dir in "$ROOT/$container"/*/; do
      [ -d "$category_dir" ] || continue
      require_readable_dir "${category_dir%/}"
      for artifact_dir in "$category_dir"*/; do
        [ -d "$artifact_dir" ] || continue
        require_readable_dir "${artifact_dir%/}"
        [ -f "$artifact_dir$marker" ] || continue
        "$1" "${artifact_dir%/}" "$container"
      done
    done
  done
}

check_sources() {
  require_readable_file "$prompt_source"
  for seed_file in $seed_files; do
    require_readable_file "$ROOT/harness/${seed_file%.json}.example.json"
  done
  walk_artifacts check_artifact_tree
}

check_sources

if command -v sha256sum >/dev/null 2>&1; then
  sha256_cmd=sha256sum
elif command -v shasum >/dev/null 2>&1; then
  sha256_cmd="shasum -a 256"
else
  fail "no sha256 tool found (sha256sum or shasum)"
fi

sha256_of() {
  $sha256_cmd <"$1" | cut -d' ' -f1
}

manifest=$target/.agentic-toolkit.manifest
manifest_header='# agentic-toolkit manifest v1'
valid_manifest() {
  [ -f "$manifest" ] && [ ! -L "$manifest" ] || return 1
  [ "$(head -n 1 "$manifest")" = "$manifest_header" ] || return 1
  tail -n +2 "$manifest" | awk -F '\t' '
    NF != 3 || $2 == "" || $3 == "" { bad = 1 }
    $1 != "dir" && $1 != "link" && $1 != "file" { bad = 1 }
    $1 == "dir" && $3 != "-" { bad = 1 }
    $2 ~ /^\// || $2 ~ /(^|\/)\.\.(\/|$)/ { bad = 1 }
    seen[$2]++ { bad = 1 }
    END { exit bad }
  '
}

records=
if [ -e "$manifest" ] || [ -L "$manifest" ]; then
  valid_manifest || fail "unreadable or malformed manifest: $manifest"
  records=$(tail -n +2 "$manifest")
fi

record_of() {
  printf '%s\n' "$records" | D=$1 awk -F '\t' '$2 == ENVIRON["D"] { print $1 FS $3; exit }'
}

plan=
add_plan() {
  case $2 in
    *"$tab"* | *"$nl"*) fail "path contains a tab or newline: $2" ;;
  esac
  case $3 in
    *"$tab"* | *"$nl"*) fail "path contains a tab or newline: $3" ;;
  esac
  plan="$plan${plan:+$nl}$1$tab$2$tab$3"
}

add_copy_tree() {
  add_plan root "$2" -
  while IFS= read -r entry; do
    [ "$entry" != . ] || continue
    entry=${entry#./}
    entry_dest=$2/$entry
    if [ -d "$1/$entry" ]; then
      add_plan dir "$entry_dest" -
    else
      add_plan file "$entry_dest" "$1/$entry"
    fi
  done <<EOF
$(cd "$1" && find . \( -type d -o -type f \))
EOF
}

add_entry() {
  if [ "$mode" = copy ]; then
    add_copy_tree "$1" "$2"
  else
    add_plan link "$2" "$1"
  fi
}

add_artifact() {
  add_entry "$1" "$2/${1##*/}"
}

build_plan() {
  if [ "$mode" = copy ]; then
    add_plan file "$prompt_dest" "$prompt_source"
  else
    add_plan link "$prompt_dest" "$prompt_source"
  fi
  for seed_file in $seed_files; do
    add_plan seed "$seed_file" "$ROOT/harness/${seed_file%.json}.example.json"
  done
  add_plan dir agents -
  add_plan dir skills -
  walk_artifacts add_artifact
  plan=$(printf '%s\n' "$plan" | sort -t "$tab" -k2,2)
}

is_real_dir() {
  [ -d "$1" ] && [ ! -L "$1" ]
}

ancestors_are_real_dirs() {
  parent=$1
  while :; do
    case $parent in
      */*) parent=${parent%/*} ;;
      *) return 0 ;;
    esac
    if [ -e "$target/$parent" ] || [ -L "$target/$parent" ]; then
      if [ "$(record_of "$parent")" = "dir$tab-" ]; then
        is_real_dir "$target/$parent" || return 1
      fi
    fi
  done
}

decide() {
  ancestors_are_real_dirs "$2" || { echo "skip (modified since install)"; return; }
  if [ -e "$target/$2" ] || [ -L "$target/$2" ]; then
    case $1 in
      dir | root) planned_kind=dir ;;
      link) planned_kind=link ;;
      seed | file) planned_kind=file ;;
    esac
    recorded=$(record_of "$2")
    if [ -n "$recorded" ] && [ "${recorded%%"$tab"*}" != "$planned_kind" ]; then
      echo "skip (installed in another mode; run --uninstall first)"
      return
    fi
    case $1 in
      dir | root)
        if [ -n "$recorded" ] && ! is_real_dir "$target/$2"; then
          echo "skip (modified since install)"
          return
        fi
        ;;
    esac
    case $1 in
      dir | root) want="dir$tab-" ;;
      link) want="link$tab$3" ;;
      seed | file) want="file$tab$([ -f "$target/$2" ] && sha256_of "$target/$2")" ;;
    esac
    if [ "$(record_of "$2")" = "$want" ] \
      && { [ "$1" != link ] || [ "$(readlink "$target/$2")" = "$3" ]; }; then
      if [ "$1" = file ] && ! cmp -s "$3" "$target/$2"; then echo update; else echo unchanged; fi
    elif [ "$1" = seed ]; then
      echo present
    elif [ "$1" = dir ] && [ -d "$target/$2" ]; then
      echo present
    elif [ "$1" = link ] && [ -L "$target/$2" ] && [ "$(readlink "$target/$2")" = "$3" ] \
      && [ -z "$(record_of "$2")" ]; then
      echo "present (not managed)"
    elif [ "$1" = link ] && [ -L "$target/$2" ] \
      && [ "$(record_of "$2")" = "link$tab$(readlink "$target/$2")" ]; then
      echo update
    elif [ "$1" = file ] && [ -f "$target/$2" ] && [ ! -L "$target/$2" ] \
      && [ -z "$(record_of "$2")" ] && cmp -s "$3" "$target/$2"; then
      echo "present (not managed)"
    elif [ -n "$(record_of "$2")" ]; then
      echo "skip (modified since install)"
    else
      echo "skip (not installed by this installer)"
    fi
  else
    echo create
  fi
}

act() {
  case "$1" in
    dir | root) mkdir "$target/$2" ;;
    link) ln -s "$3" "$target/$2" ;;
    seed | file) cp "$3" "$target/$2" ;;
  esac || fail "cannot create: $2"
}

apply() {
  [ "$dry_run" -eq 0 ] || return 0
  act "$1" "$2" "$3"
  record "$1" "$2" "$3"
}

record() {
  case "$1" in
    dir | root) entry="dir$tab$2$tab-" ;;
    link) entry="link$tab$2$tab$3" ;;
    seed | file) entry="file$tab$2$tab$(sha256_of "$target/$2")" ;;
  esac
  records=$(printf '%s\n' "$records" | D=$2 awk -F '\t' '$2 != ENVIRON["D"] && index($2, ENVIRON["D"] "/") != 1')
  records="$records${records:+$nl}$entry"
}

write_manifest() {
  [ "$dry_run" -eq 0 ] || return 0
  [ -n "$records" ] || return 0
  manifest_tmp=$manifest.$$
  {
    printf '%s\n' "$manifest_header"
    printf '%s\n' "$records" | sort -t "$tab" -k2,2
  } >"$manifest_tmp" && mv "$manifest_tmp" "$manifest" && return 0
  rm -f "$manifest_tmp"
  return 1
}

finish() {
  status=$?
  trap - EXIT
  write_manifest || {
    echo "install: error: cannot write the manifest" >&2
    status=2
  }
  exit "$status"
}

trap finish EXIT
interrupted=0
trap 'interrupted=1' INT TERM HUP

stop_if_interrupted() {
  [ "$interrupted" -eq 0 ] || fail "interrupted"
}

gone=$nl

remaining_children() {
  ls -A "$target/$1" | while IFS= read -r child; do
    case "$gone" in
      *"$nl$1/$child$nl"*) ;;
      *) printf '%s\n' "$child" ;;
    esac
  done
}

discard() {
  gone="$gone$2$nl"
  [ "$dry_run" -eq 0 ] || return 0
  case $1 in
    dir) rmdir "$target/$2" ;;
    *) rm "$target/$2" ;;
  esac || fail "cannot remove: $2"
}

uninstall_outcome() {
  if [ ! -e "$target/$2" ] && [ ! -L "$target/$2" ]; then
    echo absent
    return
  fi
  ancestors_are_real_dirs "$2" || { echo "keep (modified since install)"; return; }
  case $1 in
    link)
      [ -L "$target/$2" ] && [ "$(readlink "$target/$2")" = "$3" ] && { echo remove; return; }
      ;;
    file)
      [ -f "$target/$2" ] && [ ! -L "$target/$2" ] && [ "$(sha256_of "$target/$2")" = "$3" ] \
        && { echo remove; return; }
      ;;
    dir)
      if is_real_dir "$target/$2"; then
        if [ -z "$(remaining_children "$2")" ]; then echo remove; else echo "keep (not empty)"; fi
        return
      fi
      ;;
  esac
  echo "keep (modified since install)"
}

run_uninstall() {
  if [ ! -e "$manifest" ] && [ ! -L "$manifest" ]; then
    printf 'uninstall: nothing to uninstall; target %s\n' "$target"
    return 0
  fi
  removes=0
  absents=0
  keeps=0
  modified=0
  while IFS=$tab read -r kind dest value; do
    [ -n "$kind" ] || continue
    stop_if_interrupted
    outcome=$(uninstall_outcome "$kind" "$dest" "$value")
    case ${outcome%% *} in
      remove)
        discard "$kind" "$dest"
        removes=$((removes + 1))
        ;;
      absent) absents=$((absents + 1)) ;;
      keep)
        keeps=$((keeps + 1))
        [ "$outcome" = "keep (not empty)" ] || modified=$((modified + 1))
        ;;
    esac
    case $outcome in
      *" "*) printf '%s: %s %s\n' "${outcome%% *}" "$dest" "${outcome#* }" ;;
      *) printf '%s: %s\n' "$outcome" "$dest" ;;
    esac
  done <<EOF
$(printf '%s\n' "$records" | sort -r -t "$tab" -k2,2)
EOF
  if [ "$dry_run" -eq 0 ]; then
    rm "$manifest" || fail "cannot remove the manifest"
    records=
    printf 'uninstall: %s remove, %s absent, %s keep; target %s\n' "$removes" "$absents" "$keeps" "$target"
  else
    echo "dry run uninstall: $removes remove, $absents absent, $keeps keep; nothing written"
  fi
  [ "$modified" -eq 0 ]
}

if [ "$uninstall" -eq 1 ]; then
  run_uninstall
  exit $?
fi

build_plan

target_note=
if [ ! -d "$target" ] && [ "$dry_run" -eq 0 ]; then
  mkdir -p "$target" || fail "cannot create target: $target"
  target_note="; target created"
fi

creates=0
updates=0
unchanged=0
present=0
skips=0
inside_skipped_dir() {
  ancestor=$1
  while :; do
    case $ancestor in
      */*) ancestor=${ancestor%/*} ;;
      *) return 1 ;;
    esac
    case "$skipped_dirs" in
      *"$nl$ancestor$nl"*) return 0 ;;
    esac
  done
}

skipped_dirs=$nl
while IFS=$tab read -r kind dest value; do
  stop_if_interrupted
  inside_skipped_dir "$dest" && continue
  outcome=$(decide "$kind" "$dest" "$value")
  case ${outcome%% *} in
    unchanged)
      unchanged=$((unchanged + 1))
      printf 'unchanged: %s\n' "$dest"
      ;;
    create)
      apply "$kind" "$dest" "$value"
      creates=$((creates + 1))
      printf 'create: %s\n' "$dest"
      ;;
    update)
      [ "$dry_run" -eq 1 ] || rm "$target/$dest" || fail "cannot remove: $dest"
      apply "$kind" "$dest" "$value"
      updates=$((updates + 1))
      printf 'update: %s\n' "$dest"
      ;;
    present)
      present=$((present + 1))
      printf 'present: %s%s\n' "$dest" "${outcome#present}"
      ;;
    skip)
      skips=$((skips + 1))
      case $kind in
        dir | root) skipped_dirs="$skipped_dirs$dest$nl" ;;
      esac
      printf 'skip: %s %s\n' "$dest" "${outcome#skip }"
      ;;
  esac
done <<EOF
$plan
EOF

counts="$creates create, $updates update, $unchanged unchanged, $present present, $skips skip"
if [ "$dry_run" -eq 0 ]; then
  printf 'install: %s; harness %s, mode %s, lang %s, target %s%s\n' \
    "$counts" "$harness" "$mode" "$lang" "$target" "$target_note"
else
  echo "dry run install: $counts; nothing written"
fi

[ "$skips" -eq 0 ] || exit 1
