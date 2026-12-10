#!/usr/bin/env bash
# Behavioral coverage for bin/fm-auto-release.sh, the default-on release (opt out
# with config/no-auto-release) of a finished worker, the day-feed line and the
# replay of spawns deferred for capacity.
# The crew-state read, the captain-call attestation and the teardown are stub
# executables, so each case pins what the tick decides and which calls it makes.
set -u

# shellcheck source=tests/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

RELEASE="$ROOT/bin/fm-auto-release.sh"
TMP_ROOT=$(fm_test_tmproot fm-auto-release)

# make_world <name>: a home with stub tools. Each stub appends its arguments to
# <world>/calls; the crew-state stub answers $FM_FAKE_CREW_STATE, the hold stub
# exits $FM_FAKE_HOLD_RC, the teardown stub exits $FM_FAKE_TEARDOWN_RC and prints
# $FM_FAKE_TEARDOWN_OUT.
make_world() {
  WORLD="$TMP_ROOT/$1"
  HOME_DIR="$WORLD/home"
  mkdir -p "$HOME_DIR"/{state,data,config,projects} "$WORLD/bin"
  : > "$WORLD/calls"
  cat > "$WORLD/bin/crew-state" <<'SH'
#!/usr/bin/env bash
printf 'crew-state %s\n' "$*" >> "${FM_FAKE_CALLS:?}"
printf 'state: %s · source: fake\n' "${FM_FAKE_CREW_STATE:-done}"
SH
  cat > "$WORLD/bin/hold" <<'SH'
#!/usr/bin/env bash
printf 'hold %s\n' "$*" >> "${FM_FAKE_CALLS:?}"
exit "${FM_FAKE_HOLD_RC:-0}"
SH
  cat > "$WORLD/bin/teardown" <<'SH'
#!/usr/bin/env bash
printf 'teardown %s\n' "$*" >> "${FM_FAKE_CALLS:?}"
[ -z "${FM_FAKE_TEARDOWN_OUT:-}" ] || printf '%s\n' "$FM_FAKE_TEARDOWN_OUT" >&2
exit "${FM_FAKE_TEARDOWN_RC:-0}"
SH
  cat > "$WORLD/bin/feed" <<'SH'
#!/usr/bin/env bash
printf 'feed %s\n' "$*" >> "${FM_FAKE_CALLS:?}"
SH
  chmod +x "$WORLD"/bin/*
}

# add_task <id> <kind> <status-line> [report]
add_task() {
  local id=$1 kind=$2 status=$3 report=${4:-}
  printf 'window=fmtest:fm-%s\nkind=%s\nharness=codex\n' "$id" "$kind" > "$HOME_DIR/state/$id.meta"
  printf '%s\n' "$status" > "$HOME_DIR/state/$id.status"
  if [ -n "$report" ]; then
    mkdir -p "$HOME_DIR/data/$id"
    printf 'report\n' > "$HOME_DIR/data/$id/report.md"
  fi
}

run_tick() {
  FM_HOME="$HOME_DIR" FM_ROOT_OVERRIDE="$HOME_DIR" FM_STATE_OVERRIDE="$HOME_DIR/state" \
    FM_DATA_OVERRIDE="$HOME_DIR/data" FM_CONFIG_OVERRIDE="$HOME_DIR/config" \
    FM_FAKE_CALLS="$WORLD/calls" \
    FM_AUTO_RELEASE_CREW_STATE_BIN="$WORLD/bin/crew-state" \
    FM_AUTO_RELEASE_HOLD_BIN="$WORLD/bin/hold" \
    FM_AUTO_RELEASE_TEARDOWN_BIN="$WORLD/bin/teardown" \
    FM_AUTO_RELEASE_FEED_BIN="$WORLD/bin/feed" \
    FM_AUTO_RELEASE_REPLAY_FOREGROUND=1 \
    "$RELEASE" tick
}

calls() { cat "$WORLD/calls"; }

test_opt_out_flag_releases_nothing() {
  make_world noflag
  : > "$HOME_DIR/config/no-auto-release"
  add_task s1 scout 'done [at=1]: report written' report
  run_tick >/dev/null
  [ -z "$(calls)" ] || fail "tick acted despite config/no-auto-release: $(calls)"
  pass "with config/no-auto-release the tick does nothing"
}

test_finished_scout_is_attested_then_torn_down_without_force() {
  local out
  make_world release
  add_task s1 scout 'done [at=1]: report written' report
  out=$(run_tick)
  [ -z "$out" ] || fail "a released scout must print nothing: $out"
  assert_contains "$(calls)" "hold complete s1 --none" "the empty decision inventory was not attested"
  assert_contains "$(calls)" "teardown s1" "the scout was not torn down"
  assert_not_contains "$(calls)" "--force" "teardown must never be forced"
  case "$(calls)" in
    *"hold complete s1 --none"*"teardown s1"*) ;;
    *) fail "the attestation must come before the teardown: $(calls)" ;;
  esac
  assert_contains "$(cat "$HOME_DIR/state/auto-release.log")" "released s1" "the release was not logged"
  pass "a scout with a report and a done status is attested, then torn down without --force"
}

test_ineligible_tasks_are_left_alone() {
  make_world ineligible
  add_task noreport scout 'done [at=1]: x'
  add_task working scout 'done [at=1]: x
working [at=2]: back to work' report
  add_task ship ship 'done [at=1]: PR checks green' report
  add_task parked scout 'done [at=1]: x' report
  : > "$HOME_DIR/state/parked.review-park"
  run_tick >/dev/null
  [ -z "$(calls | grep -E '^(hold|teardown)')" ] || fail "an ineligible task was released: $(calls)"
  make_world busy
  add_task s2 scout 'done [at=1]: x' report
  FM_FAKE_CREW_STATE=working run_tick >/dev/null
  [ -z "$(calls | grep -E '^(hold|teardown)')" ] || fail "a scout whose current state is not done was released: $(calls)"
  pass "no report, a resumed scout, a ship worker, a parked lane and a working pane are never released"
}

test_open_decision_skips_the_scout_silently() {
  local out
  make_world decision
  add_task s1 scout 'done [at=1]: report written' report
  out=$(FM_FAKE_HOLD_RC=1 run_tick)
  [ -z "$out" ] || fail "an open decision must not raise a refusal: $out"
  assert_not_contains "$(calls)" "teardown" "a scout with an open captain decision was torn down"
  pass "a scout whose attestation is refused is skipped without a wake line"
}

test_teardown_refusal_is_reported_once() {
  local out second third
  make_world refused
  add_task s1 scout 'done [at=1]: report written' report
  out=$(FM_FAKE_TEARDOWN_RC=1 FM_FAKE_TEARDOWN_OUT='REFUSED: worktree holds unlanded work' run_tick)
  assert_contains "$out" "release-refused s1" "a teardown refusal did not reach the coordinator"
  assert_contains "$out" "unlanded work" "the refusal reason was dropped"
  second=$(FM_FAKE_TEARDOWN_RC=1 FM_FAKE_TEARDOWN_OUT='REFUSED: worktree holds unlanded work' run_tick)
  [ -z "$second" ] || fail "the same refusal was reported twice: $second"
  third=$(FM_FAKE_TEARDOWN_RC=1 FM_FAKE_TEARDOWN_OUT='REFUSED: another reason' run_tick)
  assert_contains "$third" "another reason" "a different refusal must be reported"
  pass "a teardown refusal is one wake per distinct reason, and teardown is never forced"
}

# add_ship <id> <meta-extra...>: a direct-PR ship task with a real git copy whose
# HEAD is (or is not) on a remote-tracking ref. SHIP_PUSHED=0 leaves it unpushed,
# SHIP_DIRTY=1 leaves an uncommitted file.
add_ship() {
  local id=$1 wt="$WORLD/wt-$1" sha
  shift
  fm_git_init_commit "$wt"
  sha=$(git -C "$wt" rev-parse HEAD)
  [ "${SHIP_PUSHED:-1}" = 0 ] || git -C "$wt" update-ref refs/remotes/origin/main "$sha"
  [ "${SHIP_DIRTY:-0}" != 1 ] || printf 'x\n' > "$wt/dirty.txt"
  printf 'window=fmtest:fm-%s\nkind=ship\nharness=codex\nmode=direct-PR\nworktree=%s\nproject=%s\n' "$id" "$wt" "$wt" > "$HOME_DIR/state/$id.meta"
  local extra
  for extra in "$@"; do printf '%s\n' "$extra" >> "$HOME_DIR/state/$id.meta"; done
  printf 'done [at=1]: branch fm/%s pushed\n' "$id" > "$HOME_DIR/state/$id.status"
}

test_ship_without_a_pr_is_released_only_when_pushed_and_clean() {
  make_world ship
  add_ship okship pr_policy=none
  SHIP_PUSHED=0 add_ship unpushed pr_policy=none
  SHIP_DIRTY=1 add_ship dirty pr_policy=none
  add_ship nopolicy
  add_ship localonly pr_policy=none
  sed -i.bak 's/^mode=direct-PR/mode=local-only/' "$HOME_DIR/state/localonly.meta"
  run_tick >/dev/null
  assert_contains "$(calls)" "teardown okship" "a pushed, clean pr=none ship worker was not released"
  assert_not_contains "$(calls)" "teardown unpushed" "an unpushed worker was released"
  assert_not_contains "$(calls)" "teardown dirty" "a worker with uncommitted work was released"
  assert_not_contains "$(calls)" "teardown nopolicy" "a worker without pr=none was released"
  assert_not_contains "$(calls)" "teardown localonly" "a local-only worker was released"
  assert_not_contains "$(calls)" "--force" "teardown must never be forced"
  pass "a pr=none ship worker is released only when pushed and clean; local-only workers never"
}

test_ship_with_a_ready_pr_is_released_and_the_slot_is_announced() {
  local out
  make_world readypr
  add_ship pr1 pr=https://example.test/o/r/pull/7
  out=$(run_tick)
  [ -z "$out" ] || fail "a released ship worker must print nothing: $out"
  assert_contains "$(calls)" "hold complete pr1 --none" "the decision inventory was not attested"
  assert_contains "$(calls)" "teardown pr1" "a ship worker with a ready PR was not released"
  assert_not_contains "$(calls)" "--force" "teardown must never be forced"
  assert_contains "$(calls)" "feed add Звільнила слот: pr1" "the release is not in the day's feed"
  pass "a ship worker that reported its PR ready is released, with one feed line"
}

test_ship_with_a_pr_is_kept_while_working_or_unpushed_or_decision() {
  make_world keptpr
  add_ship busy pr=https://example.test/o/r/pull/1
  SHIP_PUSHED=0 add_ship unpushed pr=https://example.test/o/r/pull/2
  SHIP_DIRTY=1 add_ship dirty pr=https://example.test/o/r/pull/3
  add_ship decision pr=https://example.test/o/r/pull/4
  printf 'working [at=2]: fixing review\n' >> "$HOME_DIR/state/busy.status"
  run_tick >/dev/null
  assert_not_contains "$(calls)" "teardown busy" "a worker that resumed work was released"
  assert_not_contains "$(calls)" "teardown unpushed" "an unpushed head was released"
  assert_not_contains "$(calls)" "teardown dirty" "uncommitted work was released"
  make_world keptdecision
  add_ship decision pr=https://example.test/o/r/pull/4
  FM_FAKE_HOLD_RC=1 run_tick >/dev/null
  assert_not_contains "$(calls)" "teardown" "a ship worker with an open captain decision was released"
  assert_not_contains "$(calls)" "feed add" "a kept worker announced a release"
  pass "a PR worker that works, is unpushed, dirty or holds an open decision is kept"
}

test_parked_ship_lane_is_released() {
  make_world parkedship
  add_ship parked pr=https://example.test/o/r/pull/5
  : > "$HOME_DIR/state/parked.review-park"
  FM_FAKE_CREW_STATE=parked run_tick >/dev/null
  assert_contains "$(calls)" "teardown parked" "a ship lane parked on review was not released"
  pass "a ship lane parked on review is released"
}

test_deferred_spawn_starts_after_a_release_of_its_project() {
  local mark="$TMP_ROOT/replayed"
  make_world deferred
  rm -f "$mark"
  add_ship pr1 pr=https://example.test/o/r/pull/7
  local project
  project=$(basename "$WORLD/wt-pr1")
  printf '# project=%s\ncd %s && touch %s-first\n' "$project" "$WORLD" "$mark" > "$HOME_DIR/state/.deferred-spawn-q1"
  sleep 1
  printf '# project=%s\ncd %s && touch %s-second; exit 75\n' "$project" "$WORLD" "$mark" > "$HOME_DIR/state/.deferred-spawn-q2"
  sleep 1
  printf '# project=%s\ncd %s && touch %s-third\n' "$project" "$WORLD" "$mark" > "$HOME_DIR/state/.deferred-spawn-q3"
  printf '# project=other\ncd %s && touch %s-other\n' "$WORLD" "$mark" > "$HOME_DIR/state/.deferred-spawn-q4"
  run_tick >/dev/null
  [ -e "$mark-first" ] || fail "the oldest deferred spawn did not start after the release"
  [ -e "$mark-second" ] || fail "the second deferred spawn did not start"
  [ ! -e "$mark-third" ] || fail "a spawn after one that deferred again must wait"
  [ ! -e "$mark-other" ] || fail "a deferred spawn of another project started"
  [ ! -e "$HOME_DIR/state/.deferred-spawn-q1" ] || fail "a replayed record was kept"
  [ -e "$HOME_DIR/state/.deferred-spawn-q4" ] || fail "a record of another project was removed"
  pass "a release replays the project's deferred spawns, oldest first, until one defers again"
}

test_a_refused_teardown_replays_nothing() {
  local mark="$TMP_ROOT/replayed-refused" project
  make_world refusedreplay
  add_ship pr1 pr=https://example.test/o/r/pull/7
  project=$(basename "$WORLD/wt-pr1")
  printf '# project=%s\ncd %s && touch %s\n' "$project" "$WORLD" "$mark" > "$HOME_DIR/state/.deferred-spawn-q1"
  FM_FAKE_TEARDOWN_RC=1 FM_FAKE_TEARDOWN_OUT='REFUSED: unlanded work' run_tick >/dev/null
  [ ! -e "$mark" ] || fail "a deferred spawn started although the teardown refused"
  assert_not_contains "$(calls)" "feed add" "a refused release was announced"
  pass "a refused teardown frees nothing: no feed line, no replay"
}

test_opt_out_flag_releases_nothing
test_finished_scout_is_attested_then_torn_down_without_force
test_ineligible_tasks_are_left_alone
test_open_decision_skips_the_scout_silently
test_teardown_refusal_is_reported_once
test_ship_without_a_pr_is_released_only_when_pushed_and_clean

test_ship_with_a_ready_pr_is_released_and_the_slot_is_announced
test_ship_with_a_pr_is_kept_while_working_or_unpushed_or_decision
test_parked_ship_lane_is_released
test_deferred_spawn_starts_after_a_release_of_its_project
test_a_refused_teardown_replays_nothing

echo "# all fm-auto-release tests passed"
