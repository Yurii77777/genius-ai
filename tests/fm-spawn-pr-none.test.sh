#!/usr/bin/env bash
# The pr=none delivery posture: a direct-PR ship worker pushes its branch and
# opens no PR. The brief records " pr=none" on the Delivery contract line,
# bin/fm-spawn.sh accepts it as a per-task decision (never a registry binding)
# and keeps it in the task record as pr_policy=none, which bin/fm-auto-release.sh
# reads. Any other mode or a bound forge refuses at scaffold time.
set -u

# shellcheck source=tests/fixtures.sh
. "$(dirname "${BASH_SOURCE[0]}")/fixtures.sh"

BRIEF="$ROOT/bin/fm-brief.sh"
TMP_ROOT=$(fm_test_tmproot fm-spawn-pr-none)

make_case() {  # <name> <id> <registry-tokens> [<brief-flags>...]
  local name=$1 id=$2 tokens=$3 content
  shift 3
  CASE_DIR="$TMP_ROOT/$name"
  HOME_DIR="$CASE_DIR/home"
  PROJECT_DIR="$CASE_DIR/project"
  POOL_DIR="$CASE_DIR/pool"
  FAKEBIN_DIR=$(make_spawn_fakebin "$CASE_DIR/fake")
  mkdir -p "$HOME_DIR/data" "$HOME_DIR/projects" "$HOME_DIR/state" "$HOME_DIR/config"
  printf 'codex\n' > "$HOME_DIR/config/crew-harness"
  printf -- '- project [%s] - fixture (added 2026-01-01)\n' "$tokens" > "$HOME_DIR/data/projects.md"
  touch "$HOME_DIR/state/.last-watcher-beat"
  git init --quiet -b main "$PROJECT_DIR"
  printf 'base\n' > "$PROJECT_DIR/README.md"
  git -C "$PROJECT_DIR" add README.md
  git -C "$PROJECT_DIR" -c user.name='Firstmate Tests' -c user.email='tests@example.invalid' commit -qm initial
  git -C "$PROJECT_DIR" worktree add --quiet --detach "$POOL_DIR" "$(git -C "$PROJECT_DIR" rev-parse HEAD)"
  FM_HOME="$HOME_DIR" "$BRIEF" "$id" project "$@" >/dev/null \
    || fail "the brief for $id should scaffold"
  content=$(cat "$HOME_DIR/data/$id/brief.md")
  content=${content//'{TASK}'/Push the branch only.}
  content=${content//'{FIRSTMATE_SPEC}'/Exercise the spawn path.}
  printf '%s\n' "$content" > "$HOME_DIR/data/$id/brief.md"
}

run_spawn() {  # <id> <args...>
  local id=$1
  shift
  fm_test_run_spawn "$HOME_DIR" "$POOL_DIR" "$FAKEBIN_DIR" "$id" "$PROJECT_DIR" "$@"
}

test_brief_records_pr_none_and_tells_the_worker_not_to_open_a_pr() {
  local id=pr-none-b1 text
  make_case brief "$id" "direct-PR" --mode direct-PR --pr none
  text=$(cat "$HOME_DIR/data/$id/brief.md")
  assert_contains "$text" "Delivery contract: mode=direct-PR pr=none" "the contract line does not carry pr=none"
  assert_contains "$text" "do NOT open a PR" "the worker is not told to open no PR"
  assert_contains "$text" "branch fm/$id pushed" "the done report is not named"
  pass "fm-brief: --pr none records the contract token and the push-only done report"
}

test_scaffold_refuses_pr_none_outside_direct_pr() {
  local out status
  make_case refuse pr-none-r0 "direct-PR" --mode direct-PR
  out=$(FM_HOME="$HOME_DIR" "$BRIEF" pr-none-r1 project --mode local-only --pr none 2>&1); status=$?
  [ "$status" -ne 0 ] || fail "local-only accepted pr=none: $out"
  assert_contains "$out" "pr=none ships mode=direct-PR" "the refusal did not say where pr=none is accepted"
  pass "fm-brief: pr=none is refused outside direct-PR"
}

test_spawn_launches_and_keeps_the_policy() {
  local id=pr-none-s1 out status
  make_case spawn "$id" "direct-PR" --mode direct-PR --pr none
  out=$(run_spawn "$id" --mode direct-PR --yolo off); status=$?
  expect_code 0 "$status" "a pr=none direct-PR spawn should launch"$'\n'"$out"
  assert_contains "$(cat "$HOME_DIR/state/$id.meta")" "pr_policy=none" "the task record does not keep pr=none"

  id=pr-none-s2
  make_case plain "$id" "direct-PR" --mode direct-PR
  out=$(run_spawn "$id" --mode direct-PR --yolo off); status=$?
  expect_code 0 "$status" "an ordinary direct-PR spawn should launch"$'\n'"$out"
  assert_not_contains "$(cat "$HOME_DIR/state/$id.meta")" "pr_policy" "an ordinary task must carry no pr_policy"
  pass "fm-spawn: pr=none launches as a per-task decision and is recorded as pr_policy=none"
}

test_brief_records_pr_none_and_tells_the_worker_not_to_open_a_pr
test_scaffold_refuses_pr_none_outside_direct_pr
test_spawn_launches_and_keeps_the_policy

echo "# all fm-spawn-pr-none tests passed"
