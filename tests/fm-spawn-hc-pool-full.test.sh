#!/usr/bin/env bash
# Regression test for bin/fm-spawn.sh on the hc backend when the treehouse pool
# of the spawning project is full.
#
# `treehouse get` refuses with "all N worktrees are in use ... (max_trees = N)"
# on the new terminal's screen and never leaves the project directory, so the
# spawn used to poll for 60 s, fail with a generic "did not enter an isolated
# worktree" message, and leave the empty terminal behind.
# The spawn must now refuse at once, name the pool, N/max and the finished tasks
# that still hold slots, close exactly the terminal this launch created, and
# touch no other terminal of the session.
set -u

# shellcheck source=tests/fixtures.sh
. "$(dirname "${BASH_SOURCE[0]}")/fixtures.sh"

SPAWN="$ROOT/bin/fm-spawn.sh"
TMP_ROOT=$(fm_test_tmproot fm-spawn-hc-pool-full)

# A stateful fake hc: `run` records the terminal it creates (labels and cwd) in
# <dir>/<address>.json, `get` replays it, `read` prints <dir>/screen.txt, and
# `kill`/`rm` log the address and drop the record. Every call is logged.
make_hc_pool_fakebin() {  # <dir>
  local fakebin
  fakebin=$(fm_fakebin "$1")
  fm_fake_exit0 "$fakebin" treehouse
  cat > "$fakebin/hc" <<'SH'
#!/usr/bin/env bash
set -u
D="${FAKE_HC_DIR:?}"
printf '%s\n' "$*" >> "$D/log"
cmd=${1:-}
last=""
for a in "$@"; do last=$a; done
case "$cmd" in
  --version) printf 'hc 0.1.14\n' ;;
  server) printf '{"live":0}\n' ;;
  connect) IFS= read -r _req || true; printf '{"jsonrpc":"2.0","id":1,"result":{"generation":1}}\n' ;;
  ls) printf '{"terminals":[]}\n' ;;
  run)
    cwd=""; task=""; home=""; prev=""
    for a in "$@"; do
      [ "$prev" = --cwd ] && cwd=$a
      case "$a" in
        firstmate.task=*) task=${a#firstmate.task=} ;;
        firstmate.home=*) home=${a#firstmate.home=} ;;
      esac
      prev=$a
    done
    jq -n --arg c "$cwd" --arg t "$task" --arg h "$home" \
      '{address:"t1", state:"live", cwd:$c, labels:{"firstmate.task":$t,"firstmate.home":$h}}' > "$D/t1.json"
    printf '{"address":"t1"}\n'
    ;;
  get)
    [ -f "$D/$last.json" ] || { printf '{"error":{"kind":"not_found"}}\n' >&2; exit 3; }
    cat "$D/$last.json"
    ;;
  read) cat "$D/screen.txt" 2>/dev/null ;;
  kill|rm) printf '%s %s\n' "$cmd" "$last" >> "$D/closed"; [ "$cmd" != rm ] || rm -f "$D/$last.json"; printf '{}\n' ;;
  *) printf '{}\n' ;;
esac
SH
  chmod +x "$fakebin/hc"
  printf '%s\n' "$fakebin"
}

test_full_pool_refuses_at_once_and_closes_only_its_terminal() {
  local case_dir home proj fakebin id out status started elapsed
  id=poolfull-a1
  case_dir="$TMP_ROOT/full"
  home="$case_dir/home"
  proj="$case_dir/proj"
  fakebin=$(make_hc_pool_fakebin "$case_dir/fake")
  export FAKE_HC_DIR="$case_dir/hcdir"
  mkdir -p "$FAKE_HC_DIR"
  fm_test_spawn_home "$home" codex
  fm_git_init_commit "$proj"
  fm_test_spawn_brief "$home" "$id" "Exercise the full-pool refusal."
  # A finished task of this home that still holds a slot of the project, and a
  # working one; plus a terminal of the same session that is not ours.
  printf 'project=%s\nworktree=%s/slot1\n' "$proj" "$case_dir" > "$home/state/olddone-b2.meta"
  printf 'done [at=1]: finished\n' > "$home/state/olddone-b2.status"
  printf 'project=%s\nworktree=%s/slot2\n' "$proj" "$case_dir" > "$home/state/busy-c3.meta"
  printf 'working [at=1]: busy\n' > "$home/state/busy-c3.status"
  jq -n '{address:"t9", state:"live", cwd:"/elsewhere", labels:{"firstmate.task":"fm-other","firstmate.home":"someone-else"}}' > "$FAKE_HC_DIR/t9.json"
  printf 'all 3 worktrees are in use, dirty, or locked (max_trees = 3): 1, 2, 3. Run '"'"'treehouse status'"'"' to see details\n' > "$FAKE_HC_DIR/screen.txt"

  started=$SECONDS
  out=$(FM_ROOT_OVERRIDE='' FM_HOME="$home" FM_BACKEND=hc FM_HC_BIN="$fakebin/hc" HC_SESSION=fmtest \
    FM_STATE_OVERRIDE="$home/state" FM_DATA_OVERRIDE="$home/data" \
    FM_PROJECTS_OVERRIDE="$home/projects" FM_CONFIG_OVERRIDE="$home/config" \
    FM_SPAWN_NO_GUARD=1 PATH="$fakebin:$PATH" \
    "$SPAWN" "$id" "$proj" --mode local-only --yolo off 2>&1)
  status=$?
  elapsed=$((SECONDS - started))

  expect_code 1 "$status" "a full pool must refuse the spawn"
  [ "$elapsed" -lt 30 ] || fail "refusal took ${elapsed}s instead of failing before the 60 s wait"
  assert_contains "$out" "is full (3/3)" "the refusal did not name the pool and N/max"
  assert_contains "$out" "olddone-b2" "the refusal did not name the finished task that holds a slot"
  assert_not_contains "$out" "busy-c3," "a working task must not be listed as finished"
  [ ! -e "$home/state/$id.meta" ] || fail "refused spawn published task metadata"
  assert_contains "$(cat "$FAKE_HC_DIR/closed" 2>/dev/null)" "rm t1" "the terminal this launch created was not removed"
  case "$(cat "$FAKE_HC_DIR/closed")" in
    *t9*) fail "the spawn touched a terminal it did not create" ;;
  esac
  [ -f "$FAKE_HC_DIR/t9.json" ] || fail "the foreign terminal t9 is gone"
  pass "a full pool is refused at once with its reason, and only the spawn's own terminal is closed"
}

test_full_pool_refuses_at_once_and_closes_only_its_terminal

echo "# all fm-spawn-hc-pool-full tests passed"
