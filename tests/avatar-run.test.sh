#!/usr/bin/env bash
# avatar/run start|stop|toggle|status: the 🧑/👤 button of the Herdr footer drives the avatar window through it.
# A fake GeniusAvatar (a few lines of C: writes the pid file as the app does, then sleeps) in a throwaway home: no
# window, no build of the app, no Metal, and the owner's real state/avatar-window.pid is never touched.
# Needs cc (Xcode command line tools), as the avatar itself does.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(cd "$(mktemp -d)" && pwd -P)"
cleanup() {
  [ -r "$TMP/home/state/avatar-window.pid" ] && kill -KILL "$(cat "$TMP/home/state/avatar-window.pid")" 2>/dev/null
  rm -rf "$TMP"
}
trap cleanup EXIT

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

RUN="$ROOT/avatar/run"
mkdir -p "$TMP/home/state" "$TMP/home/data" "$TMP/fake"
: >"$TMP/home/data/model.glb"
cat >"$TMP/fake.c" <<'C'
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int main(int argc, char **argv) {
  const char *log = getenv("FAKE_ARGS");
  if (log) { FILE *f = fopen(log, "w"); for (int i = 1; i < argc; i++) fprintf(f, "%s\n", argv[i]); fclose(f); }
  for (int i = 1; i + 1 < argc; i++) if (!strcmp(argv[i], "--pid-file")) { FILE *f = fopen(argv[i + 1], "w"); fprintf(f, "%d\n", getpid()); fclose(f); }
  if (getenv("FAKE_NO_WINDOW")) return 1;
  sleep(600);
  return 0;
}
C
cc -o "$TMP/fake/GeniusAvatar" "$TMP/fake.c" || fail "cc could not build the fake window"
export GENIUS_HOME="$TMP/home" GENIUS_AVATAR_BIN="$TMP/fake/GeniusAvatar" GENIUS_AVATAR_MODEL="$TMP/home/data/model.glb"
pidf="$TMP/home/state/avatar-window.pid"

[ "$("$RUN" status)" = off ] || fail "status with no pid file"
pass "no pid file: off"

"$RUN" start || fail "start failed"
[ "$("$RUN" status)" = on ] || fail "status after start"
pid=$(cat "$pidf")
ps -p "$pid" -o comm= | grep -q 'GeniusAvatar$' || fail "the pid in the file is not the window"
"$RUN" start || fail "a second start failed"
[ "$(cat "$pidf")" = "$pid" ] || fail "a second start opened another window"
pass "start opens one window and records its pid; a second start changes nothing"

"$RUN" toggle || fail "toggle (close) failed"
[ "$("$RUN" status)" = off ] || fail "toggle did not close the window"
kill -0 "$pid" 2>/dev/null && fail "the window process is still alive"
[ -e "$pidf" ] && fail "stop left the pid file of a dead window"
pass "toggle closes a running window and clears its pid file"

"$RUN" toggle || fail "toggle (open) failed"
[ "$("$RUN" status)" = on ] || fail "toggle did not open the window"
"$RUN" stop || fail "stop failed"
"$RUN" stop || fail "a second stop failed"
[ "$("$RUN" status)" = off ] || fail "status after stop"
pass "toggle opens a closed window; stop is safe to repeat"

# A pid file that points at some other live process (a reused pid) is not the window, and stop never kills it.
sleep 600 &
other=$!
echo "$other" >"$pidf"
[ "$("$RUN" status)" = off ] || fail "a foreign live pid counts as the window"
"$RUN" stop
kill -0 "$other" 2>/dev/null || fail "stop killed a process that is not the window"
kill "$other"; wait "$other" 2>/dev/null
echo "not-a-pid" >"$pidf"
[ "$("$RUN" status)" = off ] || fail "garbage in the pid file counts as on"
pass "a stale or foreign pid file is off, and stop never touches that process"

FAKE_NO_WINDOW=1 "$RUN" start 2>"$TMP/err" && fail "start reported success for a window that did not open"
grep -q "did not open" "$TMP/err" || fail "no reason given: $(cat "$TMP/err")"
"$RUN" start /nowhere/model.glb 2>"$TMP/err" && fail "start with no model succeeded"
grep -q "no model" "$TMP/err" || fail "no model reason: $(cat "$TMP/err")"
pass "a window that fails to open or a missing model is an error with a reason"

# With no model named: the female character first, the male one second; the look comes from GENIUS_AVATAR_LOOK.
mdir="$TMP/home/data/genius-avatar-abstract/model"
mkdir -p "$mdir"; : >"$mdir/female.glb"; : >"$mdir/male.glb"
rm -f "$pidf"
mkdir -p "$TMP/herdr/layouts"; echo '{"id":"root","children":[{"id":"genius","size":{"px":312}}]}' >"$TMP/herdr/layouts/genius.json"
(unset GENIUS_AVATAR_MODEL; FAKE_ARGS="$TMP/args" GENIUS_AVATAR_LOOK=green HERDR_APP_HOME="$TMP/herdr" "$RUN" start) || fail "start with the default characters failed"
"$RUN" stop
[ "$(tr '\n' ' ' <"$TMP/args")" = "--model $mdir/female.glb --model $mdir/male.glb --voice-run $TMP/home/voice/run --pid-file $pidf --look green --dock-width 312 --dock-share 0.5 --dock-width-share 0.4 " ] \
  || fail "the window's arguments: $(tr '\n' ' ' <"$TMP/args")"
GENIUS_AVATAR_LOOK=mavka "$RUN" start 2>"$TMP/err" && fail "start with an unknown look succeeded"
grep -q "no look" "$TMP/err" || fail "no look reason: $(cat "$TMP/err")"
pass "the default characters (female first) and the look reach the window; an unknown look is an error"

# With no copy in data/, the characters shipped in the repo (avatar/models/) open.
rm -rf "$mdir"; rm -f "$pidf"
(unset GENIUS_AVATAR_MODEL; FAKE_ARGS="$TMP/args" GENIUS_AVATAR_LOOK=cyan HERDR_APP_HOME="$TMP/herdr" "$RUN" start) || fail "start with the shipped characters failed"
"$RUN" stop
tr '\n' ' ' <"$TMP/args" | grep -q -- "--model $ROOT/avatar/models/female.glb --model $ROOT/avatar/models/male.glb " \
  || fail "the shipped models did not reach the window: $(tr '\n' ' ' <"$TMP/args")"
pass "without a copy in data/, the models shipped in avatar/models/ open"
