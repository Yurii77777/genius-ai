#!/usr/bin/env bash
# fm-auto-release.sh - release a scout whose report is delivered, or a ship
# worker that opens no PR (pr=none) and pushed its branch, so nobody tears it
# down by hand.
#
# Usage:
#   fm-auto-release.sh tick
#
# Opt-in by the local, gitignored presence flag config/auto-release (see
# docs/configuration.md "Auto release"). Without the flag, tick exits after one
# file test and reads nothing else. bin/fm-watch.sh runs tick on each check
# sweep, after bin/fm-park.sh tick.
#
# A task is released only when ALL of this holds:
#   - it is a scout (kind=scout) whose data/<id>/report.md exists, or a ship
#     worker (kind=ship) whose record carries mode=direct-PR and pr_policy=none
#     (its brief's Delivery contract line says pr=none: it pushes its branch and
#     opens no PR) and no pr=, whose copy is clean and whose HEAD is reachable
#     from a remote-tracking ref other than the no-mistakes mirror
#     (bin/fm-dod-lib.sh's fm_dod_named_head_on_surviving_ref);
#   - it is not parked on review;
#   - its newest crew-declared status (the line bin/fm-classify-lib.sh's
#     last_crew_status_line reads) is `done`;
#   - bin/fm-crew-state.sh reads it as `state: done`, so a task whose pane is
#     still working is left alone;
#   - bin/fm-captain-hold.sh complete <id> --none accepts the attestation: that
#     command refuses while a captain decision is still open in the status
#     stream, and such a task is skipped silently (the coordinator already
#     holds that decision).
# A local-only ship worker is never released: its branch is not on a remote
# until firstmate merges it. A ship worker with a PR of its own is never
# released here either; the merge poll and bin/fm-park.sh own that lane.
# The release is then bin/fm-teardown.sh <id>, never --force, so every teardown
# gate (report, captain-call completion, unlanded work, endpoint close) still
# applies and is the one owner of what "safe to remove" means.
#
# A teardown that refuses stays a refusal: tick prints ONE line per task and
# per distinct refusal text, `release-refused <id>: <reason>`, which the watcher
# turns into one wake for the coordinator. The marker
# state/.auto-release-refused-<id> holds the refusal text last reported, so the
# same refusal is not reported again on later sweeps; a release removes it. A
# released task prints nothing (its outcome is one line in
# state/auto-release.log).
#
# tick holds state/.auto-release-tick.lock (a held lock exits silently), handles
# at most FM_AUTO_RELEASE_MAX tasks per sweep (default 3), and bounds each
# external command by FM_AUTO_RELEASE_ACTION_SECS (default 120).
#
# Test seams, the same pattern as bin/fm-park.sh: FM_AUTO_RELEASE_CREW_STATE_BIN,
# FM_AUTO_RELEASE_HOLD_BIN, FM_AUTO_RELEASE_TEARDOWN_BIN.
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FM_ROOT="${FM_ROOT_OVERRIDE:-$(cd "$SCRIPT_DIR/.." && pwd)}"
FM_HOME="${FM_HOME:-$FM_ROOT}"
STATE="${FM_STATE_OVERRIDE:-$FM_HOME/state}"
DATA="${FM_DATA_OVERRIDE:-$FM_HOME/data}"
CONFIG="${FM_CONFIG_OVERRIDE:-$FM_HOME/config}"
export FM_HOME FM_STATE_OVERRIDE="$STATE" FM_DATA_OVERRIDE="$DATA" FM_CONFIG_OVERRIDE="$CONFIG"

# shellcheck source=bin/fm-pr-lib.sh
. "$SCRIPT_DIR/fm-pr-lib.sh"
# shellcheck source=bin/fm-wake-lib.sh
. "$SCRIPT_DIR/fm-wake-lib.sh"
# shellcheck source=bin/fm-dod-lib.sh
. "$SCRIPT_DIR/fm-dod-lib.sh"
# shellcheck source=bin/fm-classify-lib.sh
. "$SCRIPT_DIR/fm-classify-lib.sh"
# shellcheck source=bin/fm-backend.sh
. "$SCRIPT_DIR/fm-backend.sh"
# shellcheck source=bin/fm-timeout-lib.sh
. "$SCRIPT_DIR/fm-timeout-lib.sh"

CREW_STATE_BIN="${FM_AUTO_RELEASE_CREW_STATE_BIN:-$SCRIPT_DIR/fm-crew-state.sh}"
HOLD_BIN="${FM_AUTO_RELEASE_HOLD_BIN:-$SCRIPT_DIR/fm-captain-hold.sh}"
TEARDOWN_BIN="${FM_AUTO_RELEASE_TEARDOWN_BIN:-$SCRIPT_DIR/fm-teardown.sh}"
ACTION_SECS="${FM_AUTO_RELEASE_ACTION_SECS:-120}"
MAX_PER_TICK="${FM_AUTO_RELEASE_MAX:-3}"
LOG="$STATE/auto-release.log"

release_log() {  # <line>
  printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" >> "$LOG" 2>/dev/null || true
}

# eligible <id> <meta>: 0 when the task may be released now.
eligible() {
  local id=$1 meta=$2 kind last verb crew wt project mode sha
  kind=$(fm_meta_get "$meta" kind)
  case "$kind" in
    scout) [ -f "$DATA/$id/report.md" ] || return 1 ;;
    ship)
      # Only a direct-PR ship whose brief says it opens no PR (pr=none, kept in
      # the record as pr_policy=none). local-only is never released here: its
      # branch is not on a remote until firstmate merges it.
      [ "$(fm_meta_get "$meta" pr_policy)" = none ] || return 1
      mode=$(fm_meta_get "$meta" mode)
      [ "$mode" = direct-PR ] || return 1
      [ -z "$(fm_meta_get "$meta" pr)" ] || return 1
      ;;
    *) return 1 ;;
  esac
  [ ! -e "$STATE/$id.review-park" ] || return 1
  last=$(last_crew_status_line "$STATE/$id.status")
  verb=$(status_line_verb "$last")
  [ "$verb" = done ] || return 1
  if [ "$kind" = ship ]; then
    wt=$(fm_meta_get "$meta" worktree)
    project=$(fm_meta_get "$meta" project)
    [ -n "$wt" ] && [ -d "$wt" ] || return 1
    git -C "$wt" rev-parse --git-dir >/dev/null 2>&1 || return 1
    [ -z "$(git -C "$wt" status --porcelain --untracked-files=all 2>/dev/null)" ] || return 1
    sha=$(git -C "$wt" rev-parse --verify HEAD 2>/dev/null) || return 1
    fm_dod_named_head_on_surviving_ref "$wt" "$project" "$mode" "$sha" || return 1
  fi
  crew=$(FM_HOME="$FM_HOME" FM_STATE_OVERRIDE="$STATE" FM_CREW_STATE_NO_FORGE=1 \
    fm_run_timed "$ACTION_SECS" "$CREW_STATE_BIN" "$id" 2>/dev/null | head -n 1) || return 1
  case "$crew" in 'state: done'*) return 0 ;; esac
  return 1
}

# release_one <id>: attest the empty decision inventory, then tear down. Prints
# a `release-refused` line for a teardown refusal that is new since the last one.
release_one() {
  local id=$1 out rc=0 why marker
  marker="$STATE/.auto-release-refused-$id"
  if ! FM_HOME="$FM_HOME" fm_run_timed "$ACTION_SECS" "$HOLD_BIN" complete "$id" --none >/dev/null 2>&1; then
    return 0
  fi
  out=$(FM_HOME="$FM_HOME" fm_run_timed "$ACTION_SECS" "$TEARDOWN_BIN" "$id" 2>&1) || rc=$?
  case "$rc" in
    0|4)
      rm -f -- "$marker"
      release_log "released $id (teardown exit $rc)"
      ;;
    *)
      why=$(printf '%s\n' "$out" | grep -m1 -E 'REFUSED|^error|refus' || printf '%s\n' "$out" | tail -n 1)
      [ -n "$why" ] || why="teardown exited $rc"
      if [ "$(cat "$marker" 2>/dev/null)" != "$why" ]; then
        printf '%s\n' "$why" > "$marker"
        release_log "refused $id: $why"
        printf 'release-refused %s: automatic release refused: %s\n' "$id" "$why"
      fi
      ;;
  esac
}

cmd_tick() {
  local meta id handled=0
  [ -e "$CONFIG/auto-release" ] || return 0
  [ -d "$STATE" ] || return 0
  fm_lock_try_acquire "$STATE/.auto-release-tick.lock" || return 0
  trap 'fm_lock_release "$STATE/.auto-release-tick.lock"' EXIT
  for meta in "$STATE"/*.meta; do
    [ -f "$meta" ] || continue
    [ "$handled" -lt "$MAX_PER_TICK" ] || break
    id=$(basename "$meta" .meta)
    fm_task_id_path_safe "$id" || continue
    eligible "$id" "$meta" || continue
    handled=$((handled + 1))
    release_one "$id"
  done
  return 0
}

case "${1:-}" in
  tick) cmd_tick ;;
  *) printf 'usage: fm-auto-release.sh tick\n' >&2; exit 2 ;;
esac
