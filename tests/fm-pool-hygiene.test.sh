#!/usr/bin/env bash
# Behavioral coverage for bin/fm-pool-hygiene.sh, the automatic pass that keeps
# the Treehouse pools small.
# `treehouse` is a stub that answers the dry-run listing from per-slot fixture
# files and destroys only a slot it labels disposable, so each case pins what
# the pass decides and which treehouse calls it makes.
set -u

# shellcheck source=tests/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

HYGIENE="$ROOT/bin/fm-pool-hygiene.sh"
TMP_ROOT=$(fm_test_tmproot fm-pool-hygiene)
DAY=86400

# make_world <name>: a home and an empty treehouse root with a stub treehouse.
# The stub appends every call to <world>/calls and refuses any --include-* flag.
# Slot fixtures: <slot>/.class (default disposable) and <slot>/.mib (default 100).
make_world() {
  WORLD="$TMP_ROOT/$1"
  HOME_DIR="$WORLD/home"
  POOLS="$WORLD/pools"
  mkdir -p "$HOME_DIR"/{state,data,config} "$POOLS" "$WORLD/bin"
  : > "$WORLD/calls"
  cat > "$WORLD/bin/treehouse" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "${FM_FAKE_CALLS:?}"
[ "${1:-}" = destroy ] || exit 0
shift
target=$1
shift
yes=0
all=0
for arg in "$@"; do
  case "$arg" in
    --include-*) exit 99 ;;
    --yes) yes=1 ;;
    --all) all=1 ;;
  esac
done
listing() {  # <slot>
  local slot=$1 n cls mib
  n=$(basename "$(dirname "$slot")")
  cls=$(cat "$slot/.class" 2>/dev/null || echo disposable)
  mib=$(cat "$slot/.mib" 2>/dev/null || echo 100)
  printf '  %s     [%s]  %s MiB  %s\n' "$n" "$cls" "$mib" "$slot"
}
if [ "$all" = 1 ]; then
  for slot in "$target"/*/*/; do
    [ -d "$slot" ] || continue
    listing "${slot%/}"
  done
  exit 0
fi
cls=$(cat "$target/.class" 2>/dev/null || echo disposable)
if [ "$yes" = 1 ] && [ "$cls" = disposable ]; then
  rm -rf "$(dirname "$target")"
fi
exit 0
SH
  chmod +x "$WORLD/bin/treehouse"
}

# make_pool <pool> <age-days>...: one slot per age, slot 1 first. Each slot is a
# git repository whose HEAD, index and reflog were last touched that many days ago.
make_pool() {
  local pool="$POOLS/$1" n=0 age slot first=1 json=
  shift
  mkdir -p "$pool"
  for age in "$@"; do
    n=$((n + 1))
    slot="$pool/$n/repo"
    mkdir -p "$slot"
    git -C "$slot" init -q
    : > "$slot/.git/index"
    mkdir -p "$slot/.git/logs"
    : > "$slot/.git/logs/HEAD"
    fm_touch_epoch "$(( $(date +%s) - age * DAY ))" \
      "$slot/.git/HEAD" "$slot/.git/index" "$slot/.git/logs/HEAD"
    [ "$first" = 1 ] || json="$json,"
    first=0
    json="$json{\"name\":\"$n\",\"path\":\"$slot\"}"
  done
  printf '{"version":4,"worktrees":[%s]}\n' "$json" > "$pool/treehouse-state.json"
}

slot_of() { printf '%s/%s/%s/repo\n' "$POOLS" "$1" "$2"; }

run_hygiene() {
  FM_HOME="$HOME_DIR" FM_ROOT_OVERRIDE="$HOME_DIR" FM_STATE_OVERRIDE="$HOME_DIR/state" \
    FM_DATA_OVERRIDE="$HOME_DIR/data" FM_CONFIG_OVERRIDE="$HOME_DIR/config" \
    TREEHOUSE_ROOT="$POOLS" FM_FAKE_CALLS="$WORLD/calls" FM_POOL_HYGIENE_FOREGROUND=1 \
    PATH="$WORLD/bin:$PATH" "$HYGIENE" "$@"
}

calls() { cat "$WORLD/calls"; }
wake_rows() { cat "$HOME_DIR/state/.wake-queue" 2>/dev/null || true; }

test_keeps_the_two_newest_available_slots() {
  make_world keep-two
  make_pool app 0 1 2 3 4
  run_hygiene run
  [ -d "$(slot_of app 1)" ] || fail "the newest slot was destroyed"
  [ -d "$(slot_of app 2)" ] || fail "the second newest slot was destroyed"
  for n in 3 4 5; do
    [ ! -e "$(slot_of app "$n")" ] || fail "slot $n should have been destroyed"
  done
  assert_not_contains "$(calls)" "--include" "an --include-* flag was passed to treehouse"
  pass "a pool keeps its two most recently used available slots"
}

test_an_idle_pool_loses_every_disposable_slot() {
  make_world idle
  make_pool app 5 6 9
  run_hygiene run
  for n in 1 2 3; do
    [ ! -e "$(slot_of app "$n")" ] || fail "slot $n of an idle pool survived"
  done
  assert_not_contains "$(calls)" "--include" "an --include-* flag was passed to treehouse"
  pass "a pool unused for more than three days loses all its disposable slots"
}

test_slots_treehouse_does_not_call_disposable_are_never_touched() {
  make_world protected
  make_pool app 9 9 9 9 9
  printf 'unlanded\n' > "$(slot_of app 1)/.class"
  printf 'dirty\n' > "$(slot_of app 2)/.class"
  run_hygiene run
  [ -d "$(slot_of app 1)" ] || fail "an unlanded slot was destroyed"
  [ -d "$(slot_of app 2)" ] || fail "a dirty slot was destroyed"
  [ ! -e "$(slot_of app 3)" ] || fail "an idle disposable slot survived"
  pass "unlanded and dirty slots are never destroyed"
}

test_a_slot_named_by_a_task_record_is_never_destroyed() {
  make_world task-slot
  make_pool app 9 9
  printf 'worktree=%s\nkind=ship\n' "$(slot_of app 1)" > "$HOME_DIR/state/t1.meta"
  run_hygiene run
  [ -d "$(slot_of app 1)" ] || fail "the slot of a live task record was destroyed"
  [ ! -e "$(slot_of app 2)" ] || fail "the unreferenced idle slot survived"
  pass "a slot that a task record names is never destroyed"
}

test_a_busy_slot_keeps_its_pool_from_counting_as_idle() {
  make_world busy
  make_pool app 0 9 10 11
  printf 'in-use\n' > "$(slot_of app 1)/.class"
  run_hygiene run
  [ -d "$(slot_of app 1)" ] || fail "the in-use slot was destroyed"
  [ -d "$(slot_of app 2)" ] || fail "the first kept available slot was destroyed"
  [ -d "$(slot_of app 3)" ] || fail "the second kept available slot was destroyed"
  [ ! -e "$(slot_of app 4)" ] || fail "the surplus available slot survived"
  pass "a recently used slot keeps its pool from being treated as idle"
}

test_one_wake_line_reports_the_freed_gigabytes_per_pool() {
  make_world digest
  make_pool big 9 9
  make_pool small 0 0 0
  printf '2048\n' > "$(slot_of big 1)/.mib"
  printf '1024\n' > "$(slot_of big 2)/.mib"
  printf '512\n' > "$(slot_of small 3)/.mib"
  run_hygiene run
  [ "$(wake_rows | grep -c 'pool-hygiene')" = 1 ] || fail "expected exactly one pool-hygiene wake row: $(wake_rows)"
  assert_contains "$(wake_rows)" "freed 3.5 GB" "the total freed is not reported"
  assert_contains "$(wake_rows)" "big 3.0 GB" "the freed size of the idle pool is not reported"
  assert_contains "$(wake_rows)" "small 0.5 GB" "the freed size of the busy pool is not reported"
  pass "one wake line reports the freed GB per pool"
}

test_a_pass_that_frees_nothing_is_silent() {
  make_world quiet
  make_pool app 0 1
  run_hygiene run
  [ -z "$(wake_rows)" ] || fail "a pass that freed nothing woke the coordinator: $(wake_rows)"
  pass "a pass that frees nothing is silent"
}

test_the_thresholds_come_from_the_config() {
  make_world config
  make_pool app 0 1 2 3
  printf 'keep_available=1\nidle_days=30\n' > "$HOME_DIR/config/pool-hygiene"
  run_hygiene run
  [ -d "$(slot_of app 1)" ] || fail "the newest slot was destroyed"
  for n in 2 3 4; do
    [ ! -e "$(slot_of app "$n")" ] || fail "slot $n survived keep_available=1"
  done
  pass "keep_available and idle_days come from config/pool-hygiene"
}

test_tick_runs_once_per_interval_and_can_be_disabled() {
  make_world tick
  make_pool app 0 1 2 3
  run_hygiene tick
  [ ! -e "$(slot_of app 4)" ] || fail "the first tick did not run a pass"
  make_pool again 0 1 2 3
  run_hygiene tick
  [ -d "$(slot_of again 4)" ] || fail "a second tick inside the interval ran a pass"

  make_world tick-off
  make_pool app 0 1 2 3
  printf 'enabled=0\n' > "$HOME_DIR/config/pool-hygiene"
  run_hygiene tick
  [ -d "$(slot_of app 4)" ] || fail "a disabled tick ran a pass"
  pass "tick runs once per interval and enabled=0 turns it off"
}

test_dry_run_destroys_nothing() {
  make_world dry
  make_pool app 9 9 9
  run_hygiene run --dry >/dev/null
  for n in 1 2 3; do
    [ -d "$(slot_of app "$n")" ] || fail "a dry run destroyed slot $n"
  done
  assert_not_contains "$(calls)" "--yes" "a dry run passed --yes to treehouse"
  pass "a dry run destroys nothing"
}

test_pools_nested_under_the_root_are_found() {
  make_world nested
  mkdir -p "$POOLS/.treehouse" "$POOLS/fm-secondmate/home1/.treehouse"
  POOLS="$POOLS/.treehouse" make_pool app-aaaa 9 9
  POOLS="$POOLS/fm-secondmate/home1/.treehouse" make_pool second 9 9
  run_hygiene run
  [ ! -e "$POOLS/.treehouse/app-aaaa/1" ] || fail "a pool under <root>/.treehouse was not scanned"
  [ ! -e "$POOLS/fm-secondmate/home1/.treehouse/second/1" ] || fail "a secondmate pool was not scanned"
  pass "pools nested under the root and under secondmate homes are scanned"
}

test_a_real_treehouse_pool_under_an_isolated_root_is_cleaned() {
  local repo n slot out gitdir f
  command -v treehouse >/dev/null 2>&1 || { pass "real treehouse not installed: skipped"; return 0; }
  make_world real
  repo="$WORLD/repo"
  mkdir -p "$repo"
  git -C "$repo" init -q
  git -C "$repo" -c user.email=t@t -c user.name=t commit -q --allow-empty -m init
  for n in 1 2 3; do
    out=$( cd "$repo" && TREEHOUSE_ROOT="$POOLS" treehouse get --lease --no-fetch 2>/dev/null ) || { pass "treehouse get unavailable here: skipped"; return 0; }
    slot=$out
    ( cd "$repo" && TREEHOUSE_ROOT="$POOLS" treehouse return "$slot" >/dev/null 2>&1 ) || true
    gitdir=$(git -C "$slot" rev-parse --absolute-git-dir 2>/dev/null) || continue
    for f in HEAD index logs/HEAD; do
      [ ! -e "$gitdir/$f" ] || fm_touch_epoch "$(( $(date +%s) - 9 * DAY ))" "$gitdir/$f"
    done
  done
  FM_HOME="$HOME_DIR" FM_ROOT_OVERRIDE="$HOME_DIR" FM_STATE_OVERRIDE="$HOME_DIR/state" \
    FM_DATA_OVERRIDE="$HOME_DIR/data" FM_CONFIG_OVERRIDE="$HOME_DIR/config" \
    TREEHOUSE_ROOT="$POOLS" FM_POOL_HYGIENE_FOREGROUND=1 "$HYGIENE" run
  [ -z "$(find "$POOLS/.treehouse" -mindepth 3 -maxdepth 3 -name repo -print 2>/dev/null)" ] \
    || fail "slots of a real Treehouse pool survived: $(find "$POOLS/.treehouse" -mindepth 3 -maxdepth 3 -name repo)"
  pass "a real Treehouse pool under an isolated root is cleaned"
}

test_idle_is_compared_in_seconds() {
  make_world seconds
  make_pool app 3 4 5
  fm_touch_epoch "$(( $(date +%s) - 3 * DAY - 3600 ))" \
    "$(slot_of app 1)/.git/HEAD" "$(slot_of app 1)/.git/index" "$(slot_of app 1)/.git/logs/HEAD"
  run_hygiene run
  [ ! -e "$(slot_of app 1)" ] || fail "a pool whose newest slot is 3 days and 1 hour old was not treated as idle"
  pass "idle_days compares ages in seconds, not whole days"
}

test_an_in_use_slot_counts_as_use_right_now() {
  make_world in-use
  make_pool app 9 10 11 12
  printf 'in-use:123\n' > "$(slot_of app 1)/.class"
  run_hygiene run
  [ -d "$(slot_of app 1)" ] || fail "the in-use slot was destroyed"
  [ -d "$(slot_of app 2)" ] && [ -d "$(slot_of app 3)" ] || fail "an in-use slot did not keep its pool from counting as idle"
  [ ! -e "$(slot_of app 4)" ] || fail "the surplus available slot survived"
  pass "an in-use slot counts as use right now, whatever its git times say"
}

test_a_zero_padded_setting_is_read_as_decimal() {
  make_world octal
  make_pool app 0 1 2 3
  printf 'interval_hours=08\nkeep_available=02\n' > "$HOME_DIR/config/pool-hygiene"
  run_hygiene tick
  [ -d "$(slot_of app 1)" ] && [ -d "$(slot_of app 2)" ] || fail "tick failed on interval_hours=08"
  [ ! -e "$(slot_of app 4)" ] || fail "tick with interval_hours=08 ran no pass"
  pass "zero-padded settings are read as decimal numbers"
}

test_a_slot_with_an_owner_mark_is_never_destroyed() {
  make_world owner-mark
  make_pool app 9 9 9 9
  printf 'task=other-task\nhome=/some/other/home\n' > "$POOLS/app/1/.fm-slot-owner"
  printf 'task=inner\n' > "$(slot_of app 2)/.fm-slot-owner"
  run_hygiene run
  [ -d "$(slot_of app 1)" ] || fail "a slot marked by another home was destroyed"
  [ -d "$(slot_of app 2)" ] || fail "a slot with a mark inside it was destroyed"
  [ ! -e "$(slot_of app 3)" ] && [ ! -e "$(slot_of app 4)" ] || fail "unmarked idle slots survived"
  pass "a slot with a Firstmate owner mark is never destroyed"
}

test_a_real_treehouse_slot_with_an_owner_mark_survives() {
  local repo n slot gitdir f
  local -a slots=()
  command -v treehouse >/dev/null 2>&1 || { pass "real treehouse not installed: skipped"; return 0; }
  make_world real-mark
  repo="$WORLD/repo"
  mkdir -p "$repo"
  git -C "$repo" init -q
  git -C "$repo" -c user.email=t@t -c user.name=t commit -q --allow-empty -m init
  for n in 1 2 3; do
    slot=$( cd "$repo" && TREEHOUSE_ROOT="$POOLS" treehouse get --lease --no-fetch 2>/dev/null ) || { pass "treehouse get unavailable here: skipped"; return 0; }
    slots+=("$slot")
  done
  for slot in "${slots[@]}"; do
    ( cd "$repo" && TREEHOUSE_ROOT="$POOLS" treehouse return "$slot" >/dev/null 2>&1 ) || true
    gitdir=$(git -C "$slot" rev-parse --absolute-git-dir 2>/dev/null) || continue
    for f in HEAD index logs/HEAD; do
      [ ! -e "$gitdir/$f" ] || fm_touch_epoch "$(( $(date +%s) - 9 * DAY ))" "$gitdir/$f"
    done
  done
  printf 'task=other-task\nhome=/some/other/home\n' > "$(dirname "${slots[1]}")/.fm-slot-owner"
  FM_HOME="$HOME_DIR" FM_ROOT_OVERRIDE="$HOME_DIR" FM_STATE_OVERRIDE="$HOME_DIR/state" \
    FM_DATA_OVERRIDE="$HOME_DIR/data" FM_CONFIG_OVERRIDE="$HOME_DIR/config" \
    TREEHOUSE_ROOT="$POOLS" FM_POOL_HYGIENE_FOREGROUND=1 "$HYGIENE" run
  [ -d "${slots[1]}" ] || fail "a real Treehouse slot with another home's owner mark was destroyed"
  [ ! -e "${slots[0]}" ] && [ ! -e "${slots[2]}" ] || fail "the unmarked idle slots of a real pool survived"
  pass "a real Treehouse slot with another home's owner mark survives"
}

test_a_secondmate_home_starts_no_pass_from_the_sweep() {
  make_world secondmate
  make_pool app 0 1 2 3
  printf 'route=local\n' > "$HOME_DIR/.fm-secondmate-parent"
  run_hygiene tick
  [ -d "$(slot_of app 4)" ] || fail "a secondmate home ran a pool pass from tick"
  pass "a secondmate home starts no pass from the sweep"
}

test_a_small_pass_reports_megabytes() {
  make_world megabytes
  make_pool app 9 9
  printf '40\n' > "$(slot_of app 1)/.mib"
  printf '10\n' > "$(slot_of app 2)/.mib"
  run_hygiene run
  assert_contains "$(wake_rows)" "freed 50 MB" "a small pass is not reported in MB"
  pass "a pass that frees little reports megabytes, not 0.0 GB"
}

test_keeps_the_two_newest_available_slots
test_an_idle_pool_loses_every_disposable_slot
test_slots_treehouse_does_not_call_disposable_are_never_touched
test_a_slot_named_by_a_task_record_is_never_destroyed
test_a_busy_slot_keeps_its_pool_from_counting_as_idle
test_one_wake_line_reports_the_freed_gigabytes_per_pool
test_a_pass_that_frees_nothing_is_silent
test_the_thresholds_come_from_the_config
test_tick_runs_once_per_interval_and_can_be_disabled
test_dry_run_destroys_nothing
test_pools_nested_under_the_root_are_found
test_a_real_treehouse_pool_under_an_isolated_root_is_cleaned
test_idle_is_compared_in_seconds
test_an_in_use_slot_counts_as_use_right_now
test_a_zero_padded_setting_is_read_as_decimal
test_a_slot_with_an_owner_mark_is_never_destroyed
test_a_real_treehouse_slot_with_an_owner_mark_survives
test_a_secondmate_home_starts_no_pass_from_the_sweep
test_a_small_pass_reports_megabytes

echo "# all fm-pool-hygiene tests passed"
