#!/usr/bin/env bash
# Behavioral coverage for bin/fm-auto-release.sh, the opt-in (config/auto-release)
# release of a scout whose report is delivered.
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
    "$RELEASE" tick
}

calls() { cat "$WORLD/calls"; }

test_without_the_flag_nothing_is_read_or_released() {
  make_world noflag
  add_task s1 scout 'done [at=1]: report written' report
  run_tick >/dev/null
  [ -z "$(calls)" ] || fail "tick acted without config/auto-release: $(calls)"
  pass "without config/auto-release the tick does nothing"
}

test_finished_scout_is_attested_then_torn_down_without_force() {
  local out
  make_world release
  : > "$HOME_DIR/config/auto-release"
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
  : > "$HOME_DIR/config/auto-release"
  add_task noreport scout 'done [at=1]: x'
  add_task working scout 'done [at=1]: x
working [at=2]: back to work' report
  add_task ship ship 'done [at=1]: PR checks green' report
  add_task parked scout 'done [at=1]: x' report
  : > "$HOME_DIR/state/parked.review-park"
  run_tick >/dev/null
  [ -z "$(calls | grep -E '^(hold|teardown)')" ] || fail "an ineligible task was released: $(calls)"
  make_world busy
  : > "$HOME_DIR/config/auto-release"
  add_task s2 scout 'done [at=1]: x' report
  FM_FAKE_CREW_STATE=working run_tick >/dev/null
  [ -z "$(calls | grep -E '^(hold|teardown)')" ] || fail "a scout whose current state is not done was released: $(calls)"
  pass "no report, a resumed scout, a ship worker, a parked lane and a working pane are never released"
}

test_open_decision_skips_the_scout_silently() {
  local out
  make_world decision
  : > "$HOME_DIR/config/auto-release"
  add_task s1 scout 'done [at=1]: report written' report
  out=$(FM_FAKE_HOLD_RC=1 run_tick)
  [ -z "$out" ] || fail "an open decision must not raise a refusal: $out"
  assert_not_contains "$(calls)" "teardown" "a scout with an open captain decision was torn down"
  pass "a scout whose attestation is refused is skipped without a wake line"
}

test_teardown_refusal_is_reported_once() {
  local out second third
  make_world refused
  : > "$HOME_DIR/config/auto-release"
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
  : > "$HOME_DIR/config/auto-release"
  add_ship okship pr_policy=none
  SHIP_PUSHED=0 add_ship unpushed pr_policy=none
  SHIP_DIRTY=1 add_ship dirty pr_policy=none
  add_ship nopolicy
  add_ship haspr pr_policy=none pr=https://example.test/o/r/pull/1
  add_ship localonly pr_policy=none
  sed -i.bak 's/^mode=direct-PR/mode=local-only/' "$HOME_DIR/state/localonly.meta"
  run_tick >/dev/null
  assert_contains "$(calls)" "teardown okship" "a pushed, clean pr=none ship worker was not released"
  assert_not_contains "$(calls)" "teardown unpushed" "an unpushed worker was released"
  assert_not_contains "$(calls)" "teardown dirty" "a worker with uncommitted work was released"
  assert_not_contains "$(calls)" "teardown nopolicy" "a worker without pr=none was released"
  assert_not_contains "$(calls)" "teardown haspr" "a worker with a PR of its own was released"
  assert_not_contains "$(calls)" "teardown localonly" "a local-only worker was released"
  assert_not_contains "$(calls)" "--force" "teardown must never be forced"
  pass "a pr=none ship worker is released only when pushed and clean; local-only and PR-owning workers never"
}

test_without_the_flag_nothing_is_read_or_released
test_finished_scout_is_attested_then_torn_down_without_force
test_ineligible_tasks_are_left_alone
test_open_decision_skips_the_scout_silently
test_teardown_refusal_is_reported_once
test_ship_without_a_pr_is_released_only_when_pushed_and_clean

echo "# all fm-auto-release tests passed"
