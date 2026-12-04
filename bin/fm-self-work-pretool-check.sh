#!/usr/bin/env bash
# PreToolUse guard: the firstmate primary never writes into a project or into a
# crewmate's worktree copy.
#
# AGENTS.md hard rule 1 says the primary does not write under `projects/` or in
# a project worktree. Until this guard, only that text held the line: the Bash
# gate sees merges, pushes and releases, and fm-subagent-pretool-check.sh sees
# delegation outside the fleet, but an Edit, a Write or a shell redirect from
# the primary into a project went through unchecked.
#
# Protected roots: "$FM_HOME/projects" and "$HOME/.treehouse" (the worktree pool
# that holds every crewmate copy).
# Denied in a genuine primary home:
#   - Edit, MultiEdit, Write, NotebookEdit whose target is under a protected root;
#   - a Bash segment that writes into a protected root: a redirect (> >> &>),
#     tee, sed -i, cp/install (the last argument or -t), mv, rm, rmdir, mkdir,
#     touch, ln, chmod, chown, truncate, or dd of=.
# Allowed: every read, `git -C <path> fetch|log|status`, and a segment whose
# command is a script of this repo's bin/ (teardown, sync and the other guarded
# paths that legitimately work with the copies). A redirect is still checked
# inside such a segment.
#
# The classification is deliberately lexical and fails open: an unresolved
# variable, a path with a space, or an interpreter writing from inside its own
# code (python -c, node -e) is not seen. The guard stops the plain mistake; it
# is not a sandbox. See docs/self-work-guard.md for the complete contract.
#
# Scope (identical to bin/fm-subagent-pretool-check.sh): only a genuine primary
# home. A crewmate in its own linked worktree writes freely, because
# fm_primary_scope_matches rejects a linked task worktree.
#
# Usage:
#   <PreToolUse JSON on stdin> | bin/fm-self-work-pretool-check.sh [--claude]
#
# Exit/output contract (identical shape to bin/fm-subagent-pretool-check.sh):
#   ALLOW - exit 0 and no output.
#   DENY - exit 2, a Claude-shaped deny object on stderr, and a Grok-shaped
#          deny object on stdout unless --claude was supplied.
#   INERT - not a genuine primary home: exit 0 with no output.
#   ESCAPE - FM_ALLOW_SELF_WORK=1 in the session environment allows deliberately,
#            for a concrete captain-approved project operation (hard rule 1).
#   FAIL OPEN - malformed or empty stdin, or missing jq.
set -u

CLAUDE_MODE=0

usage() {
  cat <<'EOF'
Usage: fm-self-work-pretool-check.sh [--claude]

Reads a PreToolUse-style JSON payload on stdin (Claude/Codex tool_name and
tool_input, Grok toolName and toolInput).
Denies a write into "$FM_HOME/projects" or "$HOME/.treehouse" from the firstmate
primary: Edit, MultiEdit, Write, NotebookEdit, and a Bash redirect, tee, sed -i,
cp, mv, rm and the like. Reads, `git -C <path> fetch|log|status` and this repo's
bin/ scripts are allowed.
Silent no-op in a crewmate task worktree or any non-firstmate repo.
Exits 0 to allow and 2 to deny. FM_ALLOW_SELF_WORK=1 allows deliberately.
Malformed transport fails open.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --claude) CLAUDE_MODE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "error: unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

PAYLOAD=$(cat 2>/dev/null || true)
[ -n "$PAYLOAD" ] || exit 0
command -v jq >/dev/null 2>&1 || exit 0

TOOL=$(printf '%s' "$PAYLOAD" | jq -r '(.tool_name // .toolName // empty)' 2>/dev/null) || exit 0
[ -n "$TOOL" ] || exit 0

case "$TOOL" in
  Edit|MultiEdit|Write|NotebookEdit|Bash) ;;
  *) exit 0 ;;
esac

[ "${FM_ALLOW_SELF_WORK:-}" != "1" ] || exit 0

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd -P) || exit 0
FM_ROOT=${FM_ROOT_OVERRIDE:-$(CDPATH='' cd -- "$SCRIPT_DIR/.." 2>/dev/null && pwd -P)} || exit 0
FM_HOME=${FM_HOME:-${FM_ROOT_OVERRIDE:-$FM_ROOT}}
STATE=${FM_STATE_OVERRIDE:-$FM_HOME/state}

# shellcheck source=bin/fm-primary-scope-lib.sh
. "$SCRIPT_DIR/fm-primary-scope-lib.sh"
fm_primary_scope_matches "$FM_ROOT" "$STATE" || exit 0

HOME_DIR=${HOME:-}
[ -n "$HOME_DIR" ] || exit 0

CWD=$(printf '%s' "$PAYLOAD" | jq -r '(.cwd // empty)' 2>/dev/null) || CWD=""
[ -n "$CWD" ] || CWD=$PWD

# Collapse . and .. without touching the filesystem.
lexical_norm() {
  local path=$1 part out=""
  local -a parts=() stack=()
  local IFS=/
  # shellcheck disable=SC2206
  parts=($path)
  for part in "${parts[@]}"; do
    case "$part" in
      ''|.) ;;
      ..) [ "${#stack[@]}" -eq 0 ] || unset 'stack[${#stack[@]}-1]' ;;
      *) stack+=("$part") ;;
    esac
  done
  for part in "${stack[@]}"; do out="$out/$part"; done
  printf '%s' "${out:-/}"
}

# Resolve symlinks through the nearest existing ancestor, keep the rest as is.
physical_norm() {
  local path=$1 rest="" base dir
  while [ ! -e "$path" ] && [ "$path" != "/" ]; do
    base=${path##*/}
    rest="/$base$rest"
    path=${path%/*}
    [ -n "$path" ] || path=/
  done
  if [ -d "$path" ]; then
    dir=$(CDPATH='' cd -P -- "$path" 2>/dev/null && pwd -P) || { printf '%s' "$path$rest"; return; }
  else
    dir=$(CDPATH='' cd -P -- "${path%/*}" 2>/dev/null && pwd -P) || { printf '%s' "$path$rest"; return; }
    dir="${dir%/}/${path##*/}"
  fi
  [ "$dir" != "/" ] || dir=""
  printf '%s' "$dir$rest"
}

ROOTS=()
add_root() {
  local lex phys
  lex=$(lexical_norm "$1")
  phys=$(physical_norm "$lex")
  ROOTS+=("$lex")
  [ "$phys" = "$lex" ] || ROOTS+=("$phys")
}
add_root "$FM_HOME/projects"
add_root "$HOME_DIR/.treehouse"

# Echo the protected root a path falls under, or nothing.
protected_root() {
  local raw=$1 path lex phys root
  # Quotes were stripped by the caller; an unresolved expansion fails open.
  # shellcheck disable=SC2016,SC2088 # the literal text ~ and $HOME, as typed in a command
  case "$raw" in
    '~') raw=$HOME_DIR ;;
    '~/'*) raw="$HOME_DIR/${raw#\~/}" ;;
    '$HOME') raw=$HOME_DIR ;;
    '$HOME/'*) raw="$HOME_DIR/${raw#\$HOME/}" ;;
    '${HOME}') raw=$HOME_DIR ;;
    '${HOME}/'*) raw="$HOME_DIR/${raw#\$\{HOME\}/}" ;;
  esac
  case "$raw" in
    *'$'*|*'`'*|*'*'*|*'?'*|'') return 0 ;;
    /*) path=$raw ;;
    *) path="$CWD/$raw" ;;
  esac
  lex=$(lexical_norm "$path")
  phys=$(physical_norm "$lex")
  for root in "${ROOTS[@]}"; do
    case "$lex" in "$root"|"$root"/*) printf '%s' "$root"; return 0 ;; esac
    case "$phys" in "$root"|"$root"/*) printf '%s' "$root"; return 0 ;; esac
  done
  return 0
}

HIT=""
HIT_WHY=""

record_hit() {
  # $1 target as written, $2 what wrote to it
  HIT=$1
  HIT_WHY=$2
}

check_target() {
  local target=$1 why=$2
  [ -z "$HIT" ] || return 0
  [ -n "$(protected_root "$target")" ] || return 0
  record_hit "$target" "$why"
}

is_repo_bin_script() {
  local word=$1
  case "$word" in
    "$FM_ROOT"/bin/*|"$FM_HOME"/bin/*|bin/*|./bin/*) return 0 ;;
  esac
  return 1
}

# A git command that changes the repository it runs in. Reads, fetch and the
# other subcommands that only look stay allowed.
check_git() {
  local dir=$CWD sub="" a next_is_dir=0 skip=0
  local -a rest=()
  for a in "$@"; do
    if [ "$skip" -eq 1 ]; then skip=0; continue; fi
    if [ "$next_is_dir" -eq 1 ]; then
      next_is_dir=0
      case "$a" in
        /*) dir=$a ;;
        '~'*|*'$'*) dir="" ;;
        *) [ -z "$dir" ] || dir="$dir/$a" ;;
      esac
      continue
    fi
    if [ -z "$sub" ]; then
      case "$a" in
        -C) next_is_dir=1 ;;
        -c|--git-dir|--work-tree|--namespace|--exec-path) skip=1 ;;
        -*) ;;
        *) sub=$a ;;
      esac
    else
      rest+=("$a")
    fi
  done
  [ -n "$sub" ] && [ -n "$dir" ] || return 0
  case "$sub" in
    stash)
      case "${rest[0]:-}" in list|show) return 0 ;; esac
      ;;
    commit|checkout|switch|reset|merge|rebase|cherry-pick|clean|restore|rm|mv|push|pull) ;;
    worktree)
      case "${rest[0]:-}" in add|remove) ;; *) return 0 ;; esac
      ;;
    branch)
      local del=0
      for a in "${rest[@]+"${rest[@]}"}"; do
        case "$a" in -d|-D|--delete|-[a-zA-Z]*[dD]*) del=1 ;; esac
      done
      [ "$del" -eq 1 ] || return 0
      ;;
    *) return 0 ;;
  esac
  check_target "$dir" "git $sub"
}

check_segment() {
  local seg=$1 tok verb="" i n
  local -a toks=() args=()
  # Quotes are dropped, so a quoted path is read like a bare one.
  seg=${seg//\'/}
  seg=${seg//\"/}
  read -r -a toks <<< "$seg" || true
  n=${#toks[@]}
  [ "$n" -gt 0 ] || return 0

  # Redirects, anywhere in the segment.
  for ((i = 0; i < n; i++)); do
    tok=${toks[$i]}
    case "$tok" in
      '>'|'>>'|'&>'|'&>>'|[0-9]'>'|[0-9]'>>')
        [ "$((i + 1))" -lt "$n" ] || continue
        case "${toks[$((i + 1))]}" in
          '&'*|/dev/null) ;;
          *) check_target "${toks[$((i + 1))]}" "redirect" ;;
        esac
        ;;
      '>>'?*|'&>>'?*|'&>'?*|[0-9]'>>'?*)
        tok=${tok#[0-9]}; tok=${tok#&}; tok=${tok#>>}
        case "$tok" in ''|'&'*|/dev/null) ;; *) check_target "$tok" "redirect" ;; esac
        ;;
      '>'?*|[0-9]'>'?*)
        tok=${tok#[0-9]}; tok=${tok#>}
        case "$tok" in ''|'&'*|/dev/null) ;; *) check_target "$tok" "redirect" ;; esac
        ;;
    esac
  done
  [ -z "$HIT" ] || return 0

  # Find the command word: skip VAR=value, sudo, command, env, nice, time.
  for ((i = 0; i < n; i++)); do
    tok=${toks[$i]}
    case "$tok" in
      *=*|sudo|command|env|nice|time|nohup|exec) continue ;;
    esac
    break
  done
  [ "$i" -lt "$n" ] || return 0
  verb=${toks[$i]}
  if is_repo_bin_script "$verb"; then
    return 0
  fi
  case "$verb" in
    bash|sh|zsh)
      if [ "$((i + 1))" -lt "$n" ] && is_repo_bin_script "${toks[$((i + 1))]}"; then
        return 0
      fi
      ;;
  esac
  verb=${verb##*/}

  # A `cd` earlier in the command moves where the next segments are relative to.
  if [ "$verb" = "cd" ]; then
    if [ "$((i + 1))" -lt "$n" ]; then
      case "${toks[$((i + 1))]}" in
        /*) CWD=${toks[$((i + 1))]} ;;
        -*|*'$'*|'~'*) ;;
        *) CWD="$CWD/${toks[$((i + 1))]}" ;;
      esac
    fi
    return 0
  fi

  # Arguments after the verb, options kept for the few verbs that need them.
  for ((i = i + 1; i < n; i++)); do
    args+=("${toks[$i]}")
  done

  local -a files=()
  local a target_dir=""
  case "$verb" in
    tee)
      for a in "${args[@]}"; do case "$a" in -*) ;; *) files+=("$a") ;; esac; done
      ;;
    sed)
      local inplace=0
      for a in "${args[@]}"; do
        case "$a" in -i*|--in-place*) inplace=1 ;; esac
      done
      [ "$inplace" -eq 1 ] || return 0
      for a in "${args[@]}"; do case "$a" in -*) ;; *) files+=("$a") ;; esac; done
      ;;
    cp|install)
      local last="" take_next=0
      for a in "${args[@]}"; do
        if [ "$take_next" -eq 1 ]; then target_dir=$a; take_next=0; continue; fi
        case "$a" in
          -t) take_next=1 ;;
          --target-directory=*) target_dir=${a#--target-directory=} ;;
          -*) ;;
          *) last=$a ;;
        esac
      done
      if [ -n "$target_dir" ]; then files+=("$target_dir"); elif [ -n "$last" ]; then files+=("$last"); fi
      ;;
    mv|rm|rmdir|mkdir|touch|ln|chmod|chown|truncate|unlink|shred)
      for a in "${args[@]}"; do case "$a" in -*) ;; *) files+=("$a") ;; esac; done
      ;;
    dd)
      for a in "${args[@]}"; do case "$a" in of=*) files+=("${a#of=}") ;; esac; done
      ;;
    git)
      check_git "${args[@]+"${args[@]}"}"
      return 0
      ;;
    *) return 0 ;;
  esac

  for a in "${files[@]+"${files[@]}"}"; do
    check_target "$a" "$verb"
  done
  return 0
}

case "$TOOL" in
  Edit|MultiEdit|Write|NotebookEdit)
    TARGET=$(printf '%s' "$PAYLOAD" | jq -r '(.tool_input.file_path // .tool_input.notebook_path // .toolInput.file_path // .toolInput.notebook_path // empty)' 2>/dev/null) || exit 0
    [ -n "$TARGET" ] || exit 0
    check_target "$TARGET" "$TOOL"
    ;;
  Bash)
    CMD=$(printf '%s' "$PAYLOAD" | jq -r '(.tool_input.command // .toolInput.command // empty)' 2>/dev/null) || exit 0
    [ -n "$CMD" ] || exit 0
    # One segment per simple command. A here-document body is not parsed: a
    # body line that looks like a write is a false positive only when it also
    # names a protected path.
    NL=$'\n'
    CMD=${CMD//&&/$NL}
    CMD=${CMD//||/$NL}
    CMD=${CMD//;/$NL}
    CMD=${CMD//|/$NL}
    CMD=${CMD//(/ }
    CMD=${CMD//)/ }
    while IFS= read -r SEGMENT; do
      check_segment "$SEGMENT"
      [ -z "$HIT" ] || break
    done <<< "$CMD"
    ;;
esac

[ -n "$HIT" ] || exit 0

REASON="[self-work] це робота воркера: bin/fm-spawn.sh. The firstmate primary never writes into a project or a crewmate copy (AGENTS.md hard rule 1): dispatch it through bin/fm-brief.sh then bin/fm-spawn.sh (blocked: $HIT_WHY into $HIT). Launch the session with FM_ALLOW_SELF_WORK=1 only for a concrete captain-approved project operation."

json_escape() {
  printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' | tr '\n' ' '
}

ESCAPED=$(json_escape "$REASON")
printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny"},"systemMessage":"%s"}\n' "$ESCAPED" >&2
[ "$CLAUDE_MODE" -eq 1 ] || printf '{"decision":"deny","reason":"%s"}\n' "$ESCAPED"
exit 2
