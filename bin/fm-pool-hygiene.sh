#!/usr/bin/env bash
# fm-pool-hygiene.sh - keep the Treehouse pools under the treehouse root small.
#
# Usage:
#   fm-pool-hygiene.sh tick          rate-limited entry for the watcher's check sweep
#   fm-pool-hygiene.sh run [--dry]   one pass over every pool now (--dry destroys nothing)
#
# Idle slots keep their node_modules and build output, so a fleet that works on
# many projects fills the disk with copies nobody uses (one home reached 67 GB).
# For every pool directory that holds a treehouse-state.json under the treehouse
# root (TREEHOUSE_ROOT, default ~/.treehouse), under <root>/.treehouse and under
# <root>/fm-secondmate/*/.treehouse, a pass keeps at most
# keep_available available disposable slots, the most recently used ones, and
# destroys the rest. A pool whose newest slot was last used more than idle_days
# days ago (compared in seconds) loses every disposable slot. A slot Treehouse
# reports as in use or leased counts as used right now. A slot's last use is the newest of its
# git HEAD, index and reflog times, over every slot the pool's treehouse-state.json
# lists, in use or not; without jq a pool counts as used just now.
#
# Only `treehouse destroy` with its safe default is used, never an --include-*
# flag: Treehouse itself skips every dirty, unmerged, in-use, owner-reserved or
# leased slot, and only what it labels [disposable] is a candidate here. A slot
# that carries Firstmate's .fm-slot-owner mark (any home's), or that a
# state/*.meta record of this home names as its worktree, is never destroyed
# either. A secondmate home never starts a pass from tick: the root home's pass
# already covers the shared root.
#
# A pass that freed space appends ONE `check` wake row, `pool-hygiene: freed
# <N> GB (<pool> <n> GB, ...)`, which the next wake drain presents. A pass that
# freed nothing is silent. The pass holds state/.pool-hygiene.lock, and
# `tick` starts it detached so a long disk walk never blocks the sweep.
#
# Settings (local, gitignored config/pool-hygiene, one key=value per line, all
# optional; docs/configuration.md "Treehouse pool hygiene" owns them):
#   enabled=1          0 turns the pass off
#   keep_available=2   available disposable slots kept per pool
#   idle_days=3        days without use after which a pool loses all of them
#   interval_hours=6   minimum hours between two passes started by tick
#
# Test seams: TREEHOUSE_ROOT (the pools' root), FM_POOL_HYGIENE_FOREGROUND=1
# (tick runs the pass in the foreground).
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FM_ROOT="${FM_ROOT_OVERRIDE:-$(cd "$SCRIPT_DIR/.." && pwd)}"
FM_HOME="${FM_HOME:-$FM_ROOT}"
STATE="${FM_STATE_OVERRIDE:-$FM_HOME/state}"
CONFIG="${FM_CONFIG_OVERRIDE:-$FM_HOME/config}"
export FM_HOME FM_STATE_OVERRIDE="$STATE" FM_CONFIG_OVERRIDE="$CONFIG"

# shellcheck source=bin/fm-wake-lib.sh
. "$SCRIPT_DIR/fm-wake-lib.sh"
# shellcheck source=bin/fm-lock-lib.sh
. "$SCRIPT_DIR/fm-lock-lib.sh"

POOL_ROOT="${TREEHOUSE_ROOT:-$HOME/.treehouse}"
LOCK="$STATE/.pool-hygiene.lock"
MARKER="$STATE/.pool-hygiene-last"
LOG="$STATE/pool-hygiene.log"

hygiene_log() {  # <line>
  printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" >> "$LOG" 2>/dev/null || true
}

# setting <key> <default>: the value from config/pool-hygiene, a number only.
setting() {
  local key=$1 default=$2 value=
  [ ! -f "$CONFIG/pool-hygiene" ] \
    || value=$(sed -n "s/^[[:space:]]*${key}[[:space:]]*=[[:space:]]*\\([0-9][0-9]*\\)[[:space:]]*\$/\\1/p" "$CONFIG/pool-hygiene" | tail -n 1)
  # Decimal, whatever the leading zeros: bash arithmetic reads 08 as bad octal.
  case "$value" in ''|*[!0-9]*) value= ;; esac
  while [ "${#value}" -gt 1 ] && [ "${value#0}" != "$value" ]; do value=${value#0}; done
  [ "${#value}" -le 6 ] || value=
  printf '%s\n' "${value:-$default}"
}

file_mtime() {  # <path>: epoch seconds, or nothing
  stat -f %m "$1" 2>/dev/null || stat -c %Y "$1" 2>/dev/null || true
}

# slot_last_used <slot-path>: epoch of the slot's last use.
slot_last_used() {
  local slot=$1 gitdir newest=0 t path
  gitdir=$(git -C "$slot" rev-parse --absolute-git-dir 2>/dev/null) || gitdir=
  if [ -n "$gitdir" ]; then
    for path in "$gitdir/HEAD" "$gitdir/index" "$gitdir/logs/HEAD"; do
      t=$(file_mtime "$path")
      case "$t" in ''|*[!0-9]*) continue ;; esac
      [ "$t" -le "$newest" ] || newest=$t
    done
  fi
  if [ "$newest" -eq 0 ]; then
    t=$(file_mtime "$slot")
    case "$t" in ''|*[!0-9]*) ;; *) newest=$t ;; esac
  fi
  printf '%s\n' "$newest"
}

# named_by_a_task <slot-path>: 0 when the slot belongs to a live task: Firstmate's
# own owner mark (bin/fm-spawn.sh writes it, bin/fm-teardown.sh removes it, and
# it can belong to another home), or a state/*.meta of this home names it.
named_by_a_task() {
  local slot=$1 meta
  [ ! -e "${slot%/*}/.fm-slot-owner" ] && [ ! -e "$slot/.fm-slot-owner" ] || return 0
  for meta in "$STATE"/*.meta; do
    [ -f "$meta" ] || continue
    [ "$(grep -m1 '^worktree=' "$meta" 2>/dev/null | cut -d= -f2-)" != "$slot" ] || return 0
  done
  return 1
}

# preview <pool-path>: one line per slot of Treehouse's own dry run,
# "<class>\t<bytes>\t<path>", paths with ~ expanded.
preview() {
  treehouse destroy "$1" --all 2>/dev/null | awk -v home="$HOME" '
    function bytes(n, u) {
      if (u == "B") return n
      if (u == "KiB") return n * 1024
      if (u == "MiB") return n * 1048576
      if (u == "GiB") return n * 1073741824
      if (u == "TiB") return n * 1099511627776
      return 0
    }
    /^[[:space:]]+[^[:space:]]+[[:space:]]+\[[^]]+\][[:space:]]+[0-9.]+[[:space:]]+[A-Za-z]+[[:space:]]+/ {
      line = $0
      sub(/^[[:space:]]+[^[:space:]]+[[:space:]]+\[/, "", line)
      cls = line; sub(/\].*$/, "", cls)
      sub(/^[^]]*\][[:space:]]+/, "", line)
      split(line, f, /[[:space:]]+/)
      path = line; sub(/^[0-9.]+[[:space:]]+[A-Za-z]+[[:space:]]+/, "", path)
      if (substr(path, 1, 2) == "~/") path = home substr(path, 2)
      printf "%s\t%.0f\t%s\n", cls, bytes(f[1], f[2]), path
    }'
}

# pool_newest_use <pool-path>: epoch of the newest use of any slot the pool lists.
pool_newest_use() {
  local pool=$1 newest=0 t slot
  if ! command -v jq >/dev/null 2>&1; then
    date +%s
    return 0
  fi
  while IFS= read -r slot; do
    [ -n "$slot" ] && [ -d "$slot" ] || continue
    t=$(slot_last_used "$slot")
    [ "$t" -le "$newest" ] || newest=$t
  done < <(jq -r '.worktrees[]? | .path // empty' "$pool/treehouse-state.json" 2>/dev/null)
  printf '%s\n' "$newest"
}

# hygiene_pool <pool-path> <dry>: prints the bytes freed in this pool.
hygiene_pool() {
  local pool=$1 dry=$2 keep idle now newest t slot cls size active=0
  local -a cand_t=() cand_p=() cand_s=()
  local i j freed=0 kept=0 idle_pool=0 victim_path victim_size
  keep=$(setting keep_available 2)
  idle=$(setting idle_days 3)
  now=$(date +%s)
  newest=$(pool_newest_use "$pool")

  while IFS=$'\t' read -r cls size slot; do
    [ -n "$slot" ] || continue
    case "$cls" in in-use*|leased*) active=1 ;; esac
    [ "$cls" = disposable ] || continue
    if named_by_a_task "$slot"; then continue; fi
    t=$(slot_last_used "$slot")
    cand_t+=("$t"); cand_p+=("$slot"); cand_s+=("$size")
  done < <(preview "$pool")
  [ "${#cand_p[@]}" -gt 0 ] || { printf '0\n'; return 0; }

  # Seconds, not whole days: three days and an hour is past idle_days=3. A slot
  # that is in use or leased is use right now, whatever its git times say.
  [ $((now - newest)) -le $((idle * 86400)) ] || idle_pool=1
  [ "$active" -eq 0 ] || idle_pool=0

  # Newest first, so the first keep_available entries are the ones kept.
  for ((i = 0; i < ${#cand_p[@]}; i++)); do
    for ((j = i + 1; j < ${#cand_p[@]}; j++)); do
      if [ "${cand_t[$j]}" -gt "${cand_t[$i]}" ]; then
        t=${cand_t[$i]}; cand_t[i]=${cand_t[$j]}; cand_t[j]=$t
        t=${cand_p[$i]}; cand_p[i]=${cand_p[$j]}; cand_p[j]=$t
        t=${cand_s[$i]}; cand_s[i]=${cand_s[$j]}; cand_s[j]=$t
      fi
    done
  done

  for ((i = 0; i < ${#cand_p[@]}; i++)); do
    if [ "$idle_pool" -eq 0 ] && [ "$kept" -lt "$keep" ]; then
      kept=$((kept + 1))
      continue
    fi
    victim_path=${cand_p[$i]}
    victim_size=${cand_s[$i]}
    if [ "$dry" = 1 ]; then
      hygiene_log "dry: would destroy $victim_path ($victim_size bytes)"
      freed=$((freed + victim_size))
      continue
    fi
    treehouse destroy "$victim_path" --yes >/dev/null 2>&1 || true
    if [ ! -e "$victim_path" ]; then
      freed=$((freed + victim_size))
      hygiene_log "destroyed $victim_path ($victim_size bytes)"
    else
      hygiene_log "kept $victim_path: treehouse did not destroy it"
    fi
  done
  printf '%s\n' "$freed"
}

# size_label <bytes>: "N.N GB", or "N MB" below a tenth of a gigabyte.
size_label() {
  awk -v b="$1" 'BEGIN { if (b < 107374182) printf "%d MB", b / 1048576; else printf "%.1f GB", b / 1073741824 }'
}

cmd_run() {
  local dry=0 state pool freed total=0 parts='' gb
  [ "${1:-}" != --dry ] || dry=1
  command -v treehouse >/dev/null 2>&1 || return 0
  [ -d "$POOL_ROOT" ] || return 0
  # The pools Treehouse itself creates: directly under the root, under
  # <root>/.treehouse (what a --root override produces), and the local pools of
  # secondmate homes.
  for state in "$POOL_ROOT"/*/treehouse-state.json \
               "$POOL_ROOT"/.treehouse/*/treehouse-state.json \
               "$POOL_ROOT"/fm-secondmate/*/.treehouse/*/treehouse-state.json; do
    [ -f "$state" ] || continue
    pool=${state%/treehouse-state.json}
    freed=$(hygiene_pool "$pool" "$dry")
    case "$freed" in ''|*[!0-9]*) continue ;; esac
    [ "$freed" -gt 0 ] || continue
    total=$((total + freed))
    parts="${parts:+$parts, }${pool##*/} $(size_label "$freed")"
  done
  [ "$total" -gt 0 ] || return 0
  gb=$(size_label "$total")
  if [ "$dry" = 1 ]; then
    printf 'pool-hygiene: would free %s (%s)\n' "$gb" "$parts"
    return 0
  fi
  fm_wake_append check pool-hygiene "check: pool-hygiene: freed $gb ($parts)" || true
}

cmd_run_locked() {
  fm_lock_try_acquire "$LOCK" || return 0
  trap 'fm_lock_release "$LOCK"' EXIT
  cmd_run "$@"
}

cmd_tick() {
  local interval last now
  [ -d "$STATE" ] || return 0
  [ "$(setting enabled 1)" != 0 ] || return 0
  [ ! -e "$FM_HOME/.fm-secondmate-parent" ] || return 0
  interval=$(setting interval_hours 6)
  now=$(date +%s)
  last=$(file_mtime "$MARKER")
  case "$last" in ''|*[!0-9]*) last=0 ;; esac
  [ $((now - last)) -ge $((interval * 3600)) ] || return 0
  touch "$MARKER" 2>/dev/null || return 0
  if [ "${FM_POOL_HYGIENE_FOREGROUND:-0}" = 1 ]; then
    cmd_run_locked
  else
    ( "$0" run >/dev/null 2>&1 < /dev/null & )
  fi
}

case "${1:-}" in
  tick) cmd_tick ;;
  run) shift; cmd_run_locked "$@" ;;
  *) printf 'usage: fm-pool-hygiene.sh tick | run [--dry]\n' >&2; exit 2 ;;
esac
