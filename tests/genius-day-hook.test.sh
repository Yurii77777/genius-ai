#!/usr/bin/env bash
# The hook that opens the owner's day (bin/lib/day_hook.py, UserPromptSubmit): only the owner's own first message of
# a new day opens it; Firstmate's wakes, workers, sub-agents and `/day ...` never do; it is quiet on any error.
# Runs on a throwaway home with the clock in GENIUS_NOW: the real state/ and clock are never touched.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
HOMEDIR="$TMP/home"
mkdir -p "$HOMEDIR/bin/lib" "$TMP/elsewhere"
cp "$ROOT"/bin/lib/dayroll.py "$ROOT"/bin/lib/day_hook.py "$HOMEDIR/bin/lib/"

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }
unset TZ GENIUS_NOW CLAUDE_PROJECT_DIR GROK_AGENT GROK_HOOK_EVENT FM_TASK_ID FM_TASK_INBOX GENIUS_AGENT GENIUS_JUDGE
export GENIUS_LOCALE="en_US@rg=uazzzz"
CFG='{"language":"en","day":{"timezone":"Europe/Berlin"}}'
NEW=2026-12-04T09:00:00+01:00
EMPTY='{}'

fresh() {   # fresh [explicit]: the day 2026-12-03 is open with a focus; "explicit" = the owner closed it
  rm -rf "$HOMEDIR/state"; mkdir -p "$HOMEDIR/state/day"
  printf '%s' "$CFG" >"$HOMEDIR/genius.config.json"
  echo '{"opened":"2026-12-03","closed":null}' >"$HOMEDIR/state/day/state.json"
  echo '{"items":[{"text":"BL feature-PR","done":false}],"hands_off":[],"updated":"2026-12-03T10:00:00Z"}' >"$HOMEDIR/state/focus.json"
  if [ "${1:-}" = explicit ]; then
    GENIUS_HOME="$HOMEDIR" GENIUS_NOW=2026-12-03T21:00:00+01:00 /usr/bin/python3 -I "$HOMEDIR/bin/lib/dayroll.py" close >/dev/null
  fi
}
# hook <prompt> [<cwd>] [<extra json fields>] → stdout of the hook; its exit code must be 0
hook() {
  local out rc
  out="$(/usr/bin/python3 -I -c 'import json,sys; print(json.dumps({"prompt": sys.argv[1], "cwd": sys.argv[2], "hook_event_name": "UserPromptSubmit", **json.loads(sys.argv[3])}))' \
    "$1" "${2:-$HOMEDIR}" "${3:-$EMPTY}" | GENIUS_HOME="$HOMEDIR" GENIUS_NOW="${NOW:-$NEW}" /usr/bin/python3 -I "$HOMEDIR/bin/lib/day_hook.py")"
  rc=$?
  [ $rc = 0 ] || fail "the hook exited $rc"
  printf '%s' "$out"
}
opened() { /usr/bin/python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["opened"])' "$HOMEDIR/state/day/state.json"; }
ctx() { /usr/bin/python3 -I -c 'import json,sys; print(json.load(sys.stdin)["hookSpecificOutput"]["additionalContext"])'; }

test_owner_message_opens_the_day() {
  fresh
  local out; out="$(hook "what is the plan?")"
  printf '%s' "$out" | ctx | grep -q '^\[day open\]' || fail "no [day open] context: $out"
  printf '%s' "$out" | ctx | grep -q 'BL feature-PR' || fail "the brief does not name the unfinished item: $out"
  printf '%s' "$out" | /usr/bin/python3 -I -c 'import json,sys; d=json.load(sys.stdin)["hookSpecificOutput"]; assert d["hookEventName"]=="UserPromptSubmit"' ||
    fail "wrong hook event name"
  [ "$(opened)" = 2026-12-04 ] || fail "the marker did not move"
  pass "the owner's first message of a new day opens it and puts the brief into the context"
}

test_not_the_owner() {
  local p
  for p in $'⁣FIRSTMATE_OP: v1 watcher: wake' "FIRSTMATE_OP: v1 watcher: wake" "  FIRSTMATE_OP: v1 launch-brief: x" \
    ": Firstmate operational input waiting: read '/x/y.msg' and handle its contents as Firstmate operational input." \
    ": Firstmate instruction waiting: list the inbox" "[fm-from-firstmate]"$'⁣'"do it" "<task-notification><task-id>1</task-id></task-notification>" \
    "[agents-watch] bl-feat finished" "[captain] hi" "FIRSTMATE WATCHER WAKE: x" "TURN WOULD END BLIND - supervision is off." \
    "/day close" "/day" "/day open" "" "   "; do
    fresh
    [ -z "$(hook "$p")" ] || fail "a message that is not the owner's printed something: «$p»"
    [ "$(opened)" = 2026-12-03 ] || fail "a message that is not the owner's opened the day: «$p»"
  done
  fresh
  [ -z "$(hook "hello" "$TMP/elsewhere")" ] && [ "$(opened)" = 2026-12-03 ] || fail "another folder opened the day"
  [ -z "$(hook "hello" "$HOMEDIR" '{"agent_id":"sub1"}')" ] && [ "$(opened)" = 2026-12-03 ] || fail "a sub-agent opened the day"
  [ -z "$(FM_TASK_ID=ship-1 hook "hello")" ] && [ "$(opened)" = 2026-12-03 ] || fail "a worker opened the day"
  [ -z "$(GROK_AGENT=1 hook "hello")" ] && [ "$(opened)" = 2026-12-03 ] || fail "a Grok agent opened the day"
  [ -n "$(hook "hello")" ] && [ "$(opened)" = 2026-12-04 ] || fail "the owner's message after all that did not open the day"
  pass "wakes, doorbells, workers, sub-agents, other folders, empty prompts and /day never open the day; the owner's message does"
}

test_explicit_vs_auto() {
  fresh explicit
  hook "morning" | ctx | grep -q 'closed by you' || fail "an explicit close must say so"
  fresh
  hook "morning" | ctx | grep -q 'closed automatically' || fail "an auto close must say so"
  fresh explicit
  hook "morning" | ctx | grep -q 'What is today about?' || fail "after an explicit close the morning still asks what today is about"
  pass "the brief says who closed the day, and asks «what is today about» either way"
}

test_once_a_day() {
  fresh
  [ -n "$(hook "one")" ] || fail "first message"
  [ -z "$(hook "two")" ] || fail "second message of the day printed"
  [ -z "$(NOW=2026-12-04T23:30:00+01:00 hook "late")" ] || fail "a late message of the same day printed"
  [ -z "$(NOW=2026-12-05T03:59:00+01:00 hook "night")" ] || fail "a message before the rollover printed"
  [ -n "$(NOW=2026-12-05T04:01:00+01:00 hook "next")" ] || fail "the next day did not open"
  pass "the day opens exactly once, and the next one at the rollover"
}

test_two_sessions() {
  fresh
  local i; for i in 1 2 3 4; do hook "go $i" >"$TMP/o.$i" & done; wait
  [ "$(grep -l 'day open' "$TMP"/o.* | wc -l | tr -d ' ')" = 1 ] || fail "two sessions both got the brief"
  pass "four sessions at once: one brief"
}

test_broken_everything() {
  local what
  for what in state focus config; do
    fresh
    case $what in state) echo 'garbage' >"$HOMEDIR/state/day/state.json" ;; focus) echo '{"items":5}' >"$HOMEDIR/state/focus.json" ;;
      config) echo 'garbage' >"$HOMEDIR/genius.config.json" ;; esac
    hook "hello" >/dev/null || fail "a broken $what stopped the hook"
  done
  [ -z "$(printf 'not json' | GENIUS_HOME="$HOMEDIR" /usr/bin/python3 -I "$HOMEDIR/bin/lib/day_hook.py" 2>&1)" ] || fail "garbage on stdin made noise"
  [ -z "$(printf '' | GENIUS_HOME="$HOMEDIR" /usr/bin/python3 -I "$HOMEDIR/bin/lib/day_hook.py" 2>&1)" ] || fail "empty stdin made noise"
  fresh; : >"$HOMEDIR/state/day/.lock"   # a fresh lock held by somebody: wait at most 3 s, then stay quiet and never break the prompt
  hook "hello" >/dev/null || fail "a held lock broke the hook"
  pass "a broken marker, focus, config, stdin or a held lock: silent, exit 0"
}

test_fast() {
  fresh
  local t0 t1
  t0="$(/usr/bin/python3 -I -c 'import time; print(time.time())')"
  hook "hello" >/dev/null; hook "again" >/dev/null
  t1="$(/usr/bin/python3 -I -c 'import time; print(time.time())')"
  /usr/bin/python3 -I -c 'import sys; sys.exit(0 if float(sys.argv[2]) - float(sys.argv[1]) < 2.0 else 1)' "$t0" "$t1" ||
    fail "the hook is slow: two calls took $(/usr/bin/python3 -I -c 'import sys; print(float(sys.argv[2]) - float(sys.argv[1]))' "$t0" "$t1") s"
  pass "two calls (the opening one and the common one) take far less than 1 s each"
}

test_wired() {
  /usr/bin/python3 -I - "$ROOT/.claude/settings.json" <<'PY' || fail "the hook is not wired in .claude/settings.json (UserPromptSubmit, timeout <= 3, silent on failure)"
import json, sys
hooks = [h for g in json.load(open(sys.argv[1]))["hooks"]["UserPromptSubmit"] for h in g["hooks"]]
sys.exit(0 if any("bin/lib/day_hook.py" in h["command"] and h["command"].rstrip().endswith("|| true") and h.get("timeout", 99) <= 3 for h in hooks) else 1)
PY
  pass "the hook is wired in .claude/settings.json"
}

test_owner_message_opens_the_day
test_not_the_owner
test_explicit_vs_auto
test_once_a_day
test_two_sessions
test_broken_everything
test_fast
test_wired
