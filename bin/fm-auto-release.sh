#!/usr/bin/env bash
# fm-auto-release.sh - release a finished worker, so a slot is never held by
# work that is over, and start the queued work that was waiting for the slot.
#
# Usage:
#   fm-auto-release.sh tick
#
# On by default. The local, gitignored flag config/no-auto-release opts a home
# out (docs/configuration.md "Auto release"); with it, tick exits after one file
# test and reads nothing else. bin/fm-watch.sh runs tick on each check sweep,
# after bin/fm-park.sh tick. The same sweep's merged-lane cleanup
# (bin/fm-park.sh land) is on by default for the same reason.
#
# A task is released only when ALL of this holds:
#   - it is a scout (kind=scout) whose data/<id>/report.md exists, or a direct-PR
#     ship worker (kind=ship, mode=direct-PR) that
#       * opens no PR (pr_policy=none, no pr=), or
#       * has reported its PR ready (pr= recorded): the worker waits on CI,
#         review or the owner's merge and runs no step, so a further fix goes to
#         a NEW worker on the PR branch, never back into this one;
#     whose copy is clean and whose HEAD is reachable from a remote-tracking ref
#     other than the no-mistakes mirror (bin/fm-dod-lib.sh's
#     fm_dod_named_head_on_surviving_ref);
#   - a scout is not parked on review (a ship lane parked on review is
#     released: its agent is already stopped);
#   - its newest crew-declared status (the line bin/fm-classify-lib.sh's
#     last_crew_status_line reads) is `done`;
#   - bin/fm-crew-state.sh reads it as `state: done` (a ship lane parked on
#     review: `state: parked`), so a task whose pane is still working is left
#     alone;
#   - bin/fm-captain-hold.sh complete <id> --none accepts the attestation: that
#     command refuses while a captain decision is still open in the status
#     stream, and such a task is skipped silently (the coordinator already
#     holds that decision).
# A local-only ship worker is never released: its branch is not on a remote
# until firstmate merges it.
# The release is then bin/fm-teardown.sh <id>, never --force, so every teardown
# gate (report, captain-call completion, unlanded work, endpoint close) still
# applies and is the one owner of what "safe to remove" means.
#
# After a release: one line in the day's feed ("Звільнила слот: <id>", through
# bin/genius feed add), and every spawn that bin/fm-spawn.sh deferred for
# capacity of the same project (state/.deferred-spawn-<id>) is replayed, oldest
# first, until one defers again. A replay runs detached; the record is deleted
# before it starts, so a spawn that defers again writes a new one.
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
# FM_AUTO_RELEASE_HOLD_BIN, FM_AUTO_RELEASE_TEARDOWN_BIN,
# FM_AUTO_RELEASE_FEED_BIN, FM_AUTO_RELEASE_REPLAY_FOREGROUND=1 (replay waits).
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
FEED_BIN="${FM_AUTO_RELEASE_FEED_BIN:-$SCRIPT_DIR/genius}"
LOG="$STATE/auto-release.log"

release_log() {  # <line>
  printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" >> "$LOG" 2>/dev/null || true
}

# eligible <id> <meta>: 0 when the task may be released now.
eligible() {
  local id=$1 meta=$2 kind last verb crew wt project mode sha pr
  kind=$(fm_meta_get "$meta" kind)
  case "$kind" in
    scout)
      [ -f "$DATA/$id/report.md" ] || return 1
      [ ! -e "$STATE/$id.review-park" ] || return 1
      ;;
    ship)
      # Only a direct-PR ship: one that opens no PR (pr_policy=none) or one that
      # reported its PR ready (pr=). local-only is never released here: its
      # branch is not on a remote until firstmate merges it.
      mode=$(fm_meta_get "$meta" mode)
      [ "$mode" = direct-PR ] || return 1
      pr=$(fm_meta_get "$meta" pr)
      [ -n "$pr" ] || [ "$(fm_meta_get "$meta" pr_policy)" = none ] || return 1
      ;;
    *) return 1 ;;
  esac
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
  if [ "$kind" = ship ] && [ -e "$STATE/$id.review-park" ]; then
    case "$crew" in 'state: parked'*) return 0 ;; esac
  fi
  return 1
}

# project_name <meta>: the registered project's name (its clone directory).
project_name() {
  local project
  project=$(fm_meta_get "$1" project)
  [ -n "$project" ] || return 0
  basename "$project"
}

# replay_deferred <project-name>: start the spawns bin/fm-spawn.sh deferred for
# capacity of this project, oldest first, until one defers again (exit 75). The
# records are deleted before the replay starts. The replay is one detached job
# that outlives the watcher sweep; its output goes to state/auto-release.log.
replay_deferred() {
  local project=$1 rec cmd script="" n=0
  [ -n "$project" ] || return 0
  # shellcheck disable=SC2012,SC2045
  for rec in $(ls -tr "$STATE"/.deferred-spawn-* 2>/dev/null); do
    [ -f "$rec" ] || continue
    [ "$(sed -n '1s/^# project=//p' "$rec")" = "$project" ] || continue
    cmd=$(sed -n '2p' "$rec")
    rm -f -- "$rec"
    [ -n "$cmd" ] || continue
    n=$((n + 1))
    release_log "replay deferred spawn $(basename "$rec" | sed 's/^\.deferred-spawn-//')"
    script="$script($cmd) >> $(printf '%q' "$LOG") 2>&1 || [ \$? -ne 75 ] || exit 0
"
  done
  [ "$n" -gt 0 ] || return 0
  if [ "${FM_AUTO_RELEASE_REPLAY_FOREGROUND:-0}" = 1 ]; then
    bash -c "$script" </dev/null >/dev/null 2>&1 || true
  else
    ( exec </dev/null >/dev/null 2>&1; nohup bash -c "$script" & ) >/dev/null 2>&1 || true
  fi
}

# release_one <id>: attest the empty decision inventory, then tear down. Prints
# a `release-refused` line for a teardown refusal that is new since the last one.
release_one() {
  local id=$1 out rc=0 why marker pname
  pname=$(project_name "$STATE/$id.meta")
  marker="$STATE/.auto-release-refused-$id"
  if ! FM_HOME="$FM_HOME" fm_run_timed "$ACTION_SECS" "$HOLD_BIN" complete "$id" --none >/dev/null 2>&1; then
    return 0
  fi
  out=$(FM_HOME="$FM_HOME" fm_run_timed "$ACTION_SECS" "$TEARDOWN_BIN" "$id" 2>&1) || rc=$?
  case "$rc" in
    0|4)
      rm -f -- "$marker"
      release_log "released $id (teardown exit $rc)"
      GENIUS_HOME="$FM_HOME" "$FEED_BIN" feed add "Звільнила слот: $id" --project "$pname" >/dev/null 2>&1 || true
      replay_deferred "$pname"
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
  fm_auto_release_on "$CONFIG" || return 0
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
