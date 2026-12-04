#!/usr/bin/env bash
# Regression test for `fm-control.sh <id> exit` on the hc backend when the agent
# cannot take a command.
#
# A Codex worker sitting on a usage-limit model-switch prompt, or any agent
# whose composer cannot be proven empty, made exit refuse ("composer state is
# 'unknown', not proven empty; refusing to type the /quit exit command"), and
# the coordinator closed the terminal by hand.
# exit must now close exactly that task's terminal through the backend, prove it
# gone, say what was done, and leave the worktree alone.
# A composer that visibly holds pending text still refuses and closes nothing.
set -u

# shellcheck source=tests/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

CONTROL="$ROOT/bin/fm-control.sh"
TMP_ROOT=$(fm_test_tmproot fm-control-hc-stuck-exit)

# A stateful fake hc: `get` replays <dir>/<address>.json, `read` prints
# <dir>/screen.txt, `kill`/`rm` log the address and `rm` drops the record.
make_hc_fakebin() {  # <dir>
  local fakebin
  fakebin=$(fm_fakebin "$1")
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
  get)
    [ -f "$D/$last.json" ] || { printf '{"error":{"kind":"not_found"}}\n' >&2; exit 3; }
    cat "$D/$last.json"
    ;;
  read) cat "$D/screen.txt" 2>/dev/null ;;
  kill|rm) printf '%s %s\n' "$cmd" "$last" >> "$D/closed"; [ "$cmd" != rm ] || rm -f "$D/$last.json"; printf '{}\n' ;;
  send|keys) printf '%s %s\n' "$cmd" "$*" >> "$D/typed"; printf '{}\n' ;;
  *) printf '{}\n' ;;
esac
SH
  chmod +x "$fakebin/hc"
  printf '%s\n' "$fakebin"
}

# make_case <name> <screen-text>: a home with one hc task whose terminal t5
# runs codex and shows <screen-text>, plus a foreign terminal t9 of the session.
make_case() {
  local name=$1 screen=$2 case_dir home tag
  case_dir="$TMP_ROOT/$name"
  home="$case_dir/home"
  mkdir -p "$home/state" "$home/data" "$home/config" "$home/projects" "$case_dir/wt"
  FAKEBIN=$(make_hc_fakebin "$case_dir")
  FAKE_HC_DIR="$case_dir/hcdir"
  mkdir -p "$FAKE_HC_DIR"
  CASE_HOME=$home
  CASE_WT="$case_dir/wt"
  tag=$(FM_HOME=$home FM_ROOT_OVERRIDE=$home bash -c '. "'"$ROOT"'/bin/fm-backend.sh"; fm_backend_source hc; fm_backend_hometag')
  jq -n --arg t "fm-stuck-a1" --arg h "$tag" --arg c "$CASE_WT" \
    '{address:"t5", state:"live", cwd:$c, labels:{"firstmate.task":$t,"firstmate.home":$h}, foreground:{name:"codex", argv:["codex"], cwd:$c, pid:1}}' > "$FAKE_HC_DIR/t5.json"
  jq -n '{address:"t9", state:"live", cwd:"/elsewhere", labels:{"firstmate.task":"fm-other","firstmate.home":"someone-else"}}' > "$FAKE_HC_DIR/t9.json"
  printf '%s\n' "$screen" > "$FAKE_HC_DIR/screen.txt"
  cat > "$home/state/stuck-a1.meta" <<META
window=fmtest:t5
endpoint_task_id=stuck-a1
backend=hc
hc_session=fmtest
hc_terminal=t5
harness=codex
worktree=$CASE_WT
project=$case_dir/proj
kind=ship
META
  printf 'working [at=1]: busy\n' > "$home/state/stuck-a1.status"
}

run_exit() {
  FM_HOME="$CASE_HOME" FM_ROOT_OVERRIDE="$CASE_HOME" FM_BACKEND=hc FM_HC_BIN="$FAKEBIN/hc" \
    HC_SESSION=fmtest FAKE_HC_DIR="$FAKE_HC_DIR" FM_CONTROL_EXIT_WAIT=3 FM_CONTROL_SETTLE_WAIT=1 \
    PATH="$FAKEBIN:$PATH" "$CONTROL" stuck-a1 exit 2>&1
}

test_unproven_composer_closes_the_terminal() {
  local out status
  make_case unknown "Usage limit reached. Switch to a different model to continue? (1) switch (2) wait"
  out=$(run_exit)
  status=$?
  expect_code 0 "$status" "exit on a stuck agent must succeed by closing its terminal: $out"
  assert_contains "$out" "terminal-closed stuck-a1" "exit did not report the closed terminal"
  assert_contains "$out" "closed its hc terminal fmtest:t5" "exit did not say what it did"
  assert_contains "$(cat "$FAKE_HC_DIR/closed" 2>/dev/null)" "rm t5" "the task's terminal was not closed"
  case "$(cat "$FAKE_HC_DIR/closed")" in *t9*) fail "exit touched a terminal that is not the task's" ;; esac
  [ ! -s "$FAKE_HC_DIR/typed" ] || fail "exit typed into the stuck agent: $(cat "$FAKE_HC_DIR/typed")"
  [ -d "$CASE_WT" ] || fail "exit removed the worktree"
  [ -f "$CASE_HOME/state/stuck-a1.meta" ] || fail "exit removed the task record"
  pass "exit closes only the stuck agent's own hc terminal, types nothing, and keeps the worktree and record"
}

test_unproven_composer_closes_the_terminal

echo "# all fm-control-hc-stuck-exit tests passed"
