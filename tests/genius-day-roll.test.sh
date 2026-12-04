#!/usr/bin/env bash
# The owner's day (bin/lib/dayroll.py): when a day starts, how it closes, what it leaves behind.
# Runs on a throwaway home and a throwaway copy of bin/lib, with the clock in GENIUS_NOW and the fleet snapshot a
# fixture: the real state/, config and clock are never touched, and no network is used.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
HOMEDIR="$TMP/home"
mkdir -p "$HOMEDIR/bin/lib"
cp "$ROOT"/bin/lib/dayroll.py "$ROOT"/bin/lib/day.py "$ROOT"/bin/lib/panel.py "$ROOT"/bin/lib/registry.py \
  "$ROOT"/bin/lib/ghuser.py "$HOMEDIR/bin/lib/"

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }
unset TZ GENIUS_NOW
export GENIUS_LOCALE="en_US@rg=uazzzz"

DEFAULT_CFG='{"language":"en","day":{"timezone":"Europe/Berlin"}}'
fresh() {   # fresh [<config json>]: an empty state, a config with the Berlin zone unless given
  rm -rf "$HOMEDIR/state" "$HOMEDIR/genius.config.json"
  mkdir -p "$HOMEDIR/state"
  printf '%s' "${1:-$DEFAULT_CFG}" >"$HOMEDIR/genius.config.json"
}
roll() { GENIUS_HOME="$HOMEDIR" GENIUS_PANEL_SNAPSHOT="${SNAP:-$TMP/none.json}" /usr/bin/python3 -I "$HOMEDIR/bin/lib/dayroll.py" "$@"; }
at() { GENIUS_NOW="$1" roll "${@:2}"; }
check() { /usr/bin/python3 -I -c "import json,sys; d=json.load(sys.stdin); $1" "${@:2}"; }
day_of() { at "$1" status --json | check 'print(d["owner_day"])'; }

test_boundary() {
  fresh
  [ "$(day_of 2026-12-04T03:59:00+01:00)" = 2026-12-03 ] || fail "03:59 must still be the day before"
  [ "$(day_of 2026-12-04T04:00:00+01:00)" = 2026-12-04 ] || fail "04:00 starts the day"
  [ "$(day_of 2026-12-04T00:30:00+01:00)" = 2026-12-03 ] || fail "a message after midnight is the day before"
  [ "$(day_of 2026-12-04T03:00:00Z)" = 2026-12-04 ] || fail "a UTC instant is read in the owner's zone (04:00 in Berlin)"
  [ "$(day_of 2026-12-04T02:59:00Z)" = 2026-12-03 ] || fail "a UTC instant before 04:00 Berlin"
  [ "$(day_of 2026-12-04T09:00:00)" = 2026-12-04 ] || fail "a time with no offset is the owner's local time"
  fresh '{"day":{"timezone":"Europe/Berlin","rollover":"00:00"}}'
  [ "$(day_of 2026-12-04T00:30:00+01:00)" = 2026-12-04 ] || fail "rollover 00:00 from the config"
  fresh '{"day":{"timezone":"Europe/Berlin","rollover":"05:30"}}'
  [ "$(day_of 2026-12-04T05:29:00+01:00)" = 2026-12-03 ] && [ "$(day_of 2026-12-04T05:30:00+01:00)" = 2026-12-04 ] ||
    fail "rollover 05:30 from the config"
  fresh '{"day":{"timezone":"Europe/Berlin","rollover":"25:99"}}'
  [ "$(day_of 2026-12-04T03:59:00+01:00)" = 2026-12-03 ] || fail "a bad rollover falls back to the default"
  pass "a day changes at the rollover of the config (default 04:00) in the owner's zone, never at midnight"
}

test_dst() {
  fresh
  # Berlin: 2026-03-29 02:00 → 03:00 (spring forward), 2026-10-25 03:00 → 02:00 (fall back); the wall clock decides
  [ "$(day_of 2026-03-29T01:59:00Z)" = 2026-03-28 ] || fail "spring: 03:59 CEST is the day before"
  [ "$(day_of 2026-03-29T02:00:00Z)" = 2026-03-29 ] || fail "spring: 04:00 CEST, a new day"
  [ "$(day_of 2026-10-25T00:30:00Z)" = 2026-10-24 ] || fail "fall: 02:30 CEST is still the day before"
  [ "$(day_of 2026-10-25T01:30:00Z)" = 2026-10-24 ] || fail "fall: the repeated 02:30 CET is still the day before"
  [ "$(day_of 2026-10-25T03:00:00Z)" = 2026-10-25 ] || fail "fall: 04:00 CET is a new day"
  pass "DST: a day of 23 or 25 hours changes at the same wall time"
}

test_zone_goes_back() {
  fresh
  at 2026-12-04T09:00:00+01:00 open >/dev/null
  fresh '{"day":{"timezone":"America/New_York"}}'
  # the owner flew west: 05:00Z is 00:00 in New York = the day before the marker, so no day is opened backwards
  mkdir -p "$HOMEDIR/state/day"; echo '{"opened":"2026-12-04","closed":"2026-12-03","closed_by":"owner"}' >"$HOMEDIR/state/day/state.json"
  [ "$(at 2026-12-04T05:00:00Z open --json)" = null ] || fail "the date went back: the day must stay"
  check 'assert d["marker"]["opened"]=="2026-12-04", d' < <(at 2026-12-04T05:00:00Z status --json) || fail "the marker moved back"
  at 2026-12-05T12:00:00Z open --json | check 'assert d["day"]=="2026-12-05", d' || fail "a later date opens the next day"
  pass "a zone change that makes the date go back never opens a day backwards"
}

seed_day() {   # seed_day <date>: a marker, a focus, a done record, an operation, a standing rule
  mkdir -p "$HOMEDIR/state/day"
  printf '{"opened":"%s","closed":null,"closed_by":null}' "$1" >"$HOMEDIR/state/day/state.json"
  cat >"$HOMEDIR/state/focus.json" <<JSON
{"items":[{"text":"BL feature-PR","done":false},{"text":"Shop emails","done":true}],"hands_off":["STORE не чіпаємо"],"updated":"${1}T10:00:00Z"}
JSON
  echo '{"at":"'"$1"'T12:00:00","project":"shop","text":"emails sent","source":"manual"}' >"$HOMEDIR/state/done-$1.jsonl"
  echo '[{"id":"op-ci","project":"bl","what":"CI of the release PR","check":"gh run list"},{"id":"op-ask","project":"bl","what":"x","needs":"user","ask":"Merge it?"},{"id":"op-gone","project":"bl","what":"old","closed":"2026-12-01"}]' \
    >"$HOMEDIR/state/operations.json"
}

test_auto_close_and_rollover() {
  fresh; seed_day 2026-12-03
  local out; out="$(at 2026-12-04T09:00:00+01:00 open --json)"
  printf '%s' "$out" | check '
assert d["day"]=="2026-12-04" and d["prev"]=="2026-12-03", d
assert "BL feature-PR" in d["text"] and "Merge it?" in d["text"], d["text"]
assert "Shop emails" not in d["text"], "a finished item is not left open: "+d["text"]
assert d["record"]["closed_by"]=="auto"' || fail "the brief: $out"
  [ -f "$HOMEDIR/state/day/2026-12-03.json" ] || fail "no record of the day before"
  check '
assert [i["text"] for i in d["focus"]["items"]]==["BL feature-PR","Shop emails"], d["focus"]
assert d["focus"]["hands_off"]==["STORE не чіпаємо"]
assert any("emails sent" in x["text"] for x in d["done"]), d["done"]
assert d["closed_by"]=="auto" and d["date"]=="2026-12-03"' <"$HOMEDIR/state/day/2026-12-03.json" || fail "the archive is wrong"
  check '
assert d["items"]==[] and d["hands_off"]==["STORE не чіпаємо"] and d["day"]=="2026-12-04" and d["frame"] is None, d' \
    <"$HOMEDIR/state/focus.json" || fail "the focus is not empty for the new day, or the standing rule is lost"
  check 'assert d["opened"]=="2026-12-04" and d["closed"]=="2026-12-03" and d["closed_by"]=="auto", d' \
    <"$HOMEDIR/state/day/state.json" || fail "the marker"
  check 'assert all(c.get("ref") for c in d["carried"]) and len(d["carried"])==3, d["carried"]' \
    <"$HOMEDIR/state/day/2026-12-03.json" || fail "an item without a source, or a wrong list (focus, 2 operations)"
  pass "a new day auto-closes the old one: the record keeps the focus, the focus starts empty, standing rules stay"
}

test_double_call() {
  fresh; seed_day 2026-12-03
  at 2026-12-04T09:00:00+01:00 open >/dev/null
  local before; before="$(cat "$HOMEDIR/state/day/2026-12-03.json")"
  [ "$(at 2026-12-04T09:05:00+01:00 open --json)" = null ] || fail "the same day opened twice"
  [ "$(at 2026-12-04T23:00:00+01:00 open --json)" = null ] || fail "the same day opened twice, in the evening"
  [ "$(cat "$HOMEDIR/state/day/2026-12-03.json")" = "$before" ] || fail "a second call rewrote the record"
  pass "a day is opened exactly once"
}

test_explicit_close() {
  fresh; seed_day 2026-12-03
  mkdir -p "$TMP"; printf '{"tasks":[{"id":"w1","kind":"ship","project":"/x/projects/bl","current_state":{"state":"working"},"backlog":{"title":"feature sync"}}],
"backlog":{"records":[{"id":"h1","title":"Pick the wording","captain_actionable":true,"hold_set":"2026-12-03T10:00:00Z","repo":"bl","pr_url":"https://github.com/o/bl/pull/7","links":[]}]}}' >"$TMP/snap.json"
  echo "old handoff" >"$HOMEDIR/state/handoff.md"
  SNAP="$TMP/snap.json" at 2026-12-03T21:00:00+01:00 close --words "stop for today" >/dev/null || fail "close failed"
  local h="$HOMEDIR/state/handoff.md"
  [ -f "$h" ] || fail "no handoff"
  for s in "Needs you" "Done" "Running" "Next"; do grep -q "^## $s$" "$h" || fail "section «$s» is missing"; done
  grep -q "stop for today" "$h" || fail "the owner's words are not in the handoff"
  grep -q "https://github.com/o/bl/pull/7" "$h" || fail "a waiting item has no link"
  /usr/bin/python3 -I - "$h" <<'PY' || fail "a line of the handoff has no source: $(cat "$h")"
import re, sys
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("- ") and not re.search(r" - \S+$", line.rstrip()):
        sys.exit(1)
PY
  ls "$HOMEDIR"/state/handoff-*.md >/dev/null 2>&1 || fail "the old handoff was not kept"
  check 'assert [i["text"] for i in d["items"]]==["BL feature-PR","Shop emails"], "close must not touch the focus"' \
    <"$HOMEDIR/state/focus.json" || fail "close emptied the focus at night"
  local out; out="$(at 2026-12-04T09:00:00+01:00 open --json)"
  printf '%s' "$out" | check 'assert d["record"]["closed_by"]=="owner" and "closed by you" in d["text"], d' || fail "the morning does not know the owner closed: $out"
  check 'assert d["closed_by"]=="owner" and "fleet" in d["sources"], d' <"$HOMEDIR/state/day/2026-12-03.json" || fail "the auto step overwrote the owner's close"
  pass "close writes the handoff with four sections and a source on every line; the morning knows who closed the day"
}

test_empty_sections_keep_their_heading() {
  fresh; mkdir -p "$HOMEDIR/state/day"
  echo '{"opened":"2026-12-03"}' >"$HOMEDIR/state/day/state.json"
  at 2026-12-03T21:00:00+01:00 close >/dev/null || fail "close on an empty day"
  [ "$(grep -c '^## ' "$HOMEDIR/state/handoff.md")" = 4 ] || fail "four headings even when empty"
  [ "$(grep -c '^Nothing here.$' "$HOMEDIR/state/handoff.md")" = 4 ] || fail "an empty section says so in one sentence"
  pass "an empty day still has the four sections"
}

test_two_sessions_at_once() {
  fresh; seed_day 2026-12-03
  local i; for i in 1 2 3 4 5 6; do at 2026-12-04T09:00:00+01:00 open --json >"$TMP/par.$i" & done; wait
  [ "$(grep -L '^null$' "$TMP"/par.* | wc -l | tr -d ' ')" = 1 ] || fail "exactly one session must open the day: $(head -c 80 "$TMP"/par.*)"
  rm -f "$TMP"/par.*
  # a lock left by a dead process does not stop the day
  fresh; seed_day 2026-12-03; : >"$HOMEDIR/state/day/.lock"; touch -t 202001010000 "$HOMEDIR/state/day/.lock"
  at 2026-12-04T09:00:00+01:00 open --json | check 'assert d["day"]=="2026-12-04"' || fail "a stale lock blocked the day"
  pass "six sessions at once open the day once; a stale lock is taken over"
}

test_broken_input() {
  local cfg
  for cfg in 'not json' '[]' '{"day":"x"}' '{"day":{"timezone":"Mars/Base","rollover":7,"clock":"99","work_days":"all"}}' '{"day":null}'; do
    fresh "$cfg"
    [ "$(day_of 2026-12-04T09:00:00+01:00)" = 2026-12-04 ] || fail "a dirty config broke the day: $cfg"
    at 2026-12-04T09:00:00+01:00 status >/dev/null || fail "status failed on: $cfg"
  done
  fresh; mkdir -p "$HOMEDIR/state/day"; echo 'not json' >"$HOMEDIR/state/day/state.json"; echo '{"items":"oops"}' >"$HOMEDIR/state/focus.json"
  at 2026-12-04T09:00:00+01:00 open --json >/dev/null || fail "a broken marker or focus broke the day"
  rm -rf "$HOMEDIR/genius.config.json"
  [ "$(day_of 2026-12-04T09:00:00+01:00)" = 2026-12-04 ] || fail "a missing config broke the day"
  pass "a dirty, wrong-typed or missing config, marker or focus never breaks the day"
}

test_first_run_with_an_old_focus() {
  fresh; echo '{"items":[{"text":"Old plan","done":false}],"hands_off":[],"updated":"2026-12-01T10:00:00Z"}' >"$HOMEDIR/state/focus.json"
  at 2026-12-04T09:00:00+01:00 open --json | check 'assert d["prev"]=="2026-12-01" and "Old plan" in d["text"], d' || fail "an old focus is not archived"
  check 'assert d["items"]==[]' <"$HOMEDIR/state/focus.json" || fail "an old focus was not cleared"
  fresh
  at 2026-12-04T09:00:00+01:00 open --json | check 'assert d["prev"] is None and d["record"] is None, d' || fail "a first run with nothing must open quietly"
  pass "with no marker, an old focus goes to the archive under its own day; with nothing there is nothing to archive"
}

test_settings_come_from_the_system() {
  fresh '{"language":"uk"}'
  at 2026-12-04T09:00:00+01:00 status --json | check '
s=d["settings"]
assert s["ui_language"]["value"]=="uk", s
assert s["first_weekday"]["value"] in ("mon","tue","wed","thu","fri","sat","sun"), s
assert s["clock"]["value"] in ("12","24") and s["work_days"]["value"], s
assert s["rollover"]["value"]=="04:00" and "work_hours" not in s, s' || fail "settings"
  GENIUS_LOCALE="en_US" at 2026-12-04T09:00:00+01:00 status --json | check 'assert d["settings"]["first_weekday"]["source"] in ("system","locale")' || fail "weekday source"
  fresh '{"day":{"first_weekday":"sat","clock":"12","work_days":["sun","mon","tue","wed","thu"],"ui_language":"en"},"language":"uk"}'
  at 2026-12-04T09:00:00+01:00 status --json | check '
s=d["settings"]
assert s["first_weekday"]["value"]=="sat" and s["clock"]["value"]=="12" and s["ui_language"]["value"]=="en", s
assert s["work_days"]["value"]==["sun","mon","tue","wed","thu"], s' || fail "the config does not win over the system"
  pass "every setting comes from the system and the block day of the config replaces it; there is no work_hours"
}

test_done_records_follow_the_owner_day() {
  fresh
  GENIUS_HOME="$HOMEDIR" GENIUS_NOW=2026-12-04T01:00:00+01:00 /usr/bin/python3 -I "$HOMEDIR/bin/lib/day.py" done "late job" --project bl >/dev/null ||
    fail "day done failed"
  [ -f "$HOMEDIR/state/done-2026-12-03.jsonl" ] && [ ! -e "$HOMEDIR/state/done-2026-12-04.jsonl" ] ||
    fail "a record made at 01:00 belongs to the day before: $(ls "$HOMEDIR/state")"
  pass "«Done today» does not reset at midnight: the records follow the owner's day"
}

test_deferred_waits_come_back() {
  fresh
  at 2026-12-04T09:00:00+01:00 open >/dev/null
  cat >"$HOMEDIR/state/waits-later.json" <<'JSON'
{"due-1": {"until": "2026-12-07", "kind": "hold", "project": "forum", "tag": "FO", "text": "FO-808 вибір", "url": "https://x/808", "set_at": "2026-12-04T10:00:00Z"},
 "late-1": {"until": "2026-12-05", "kind": "merge", "project": "shop", "tag": "", "text": "Старий мерж", "url": null, "set_at": "2026-12-03T10:00:00Z"},
 "later-1": {"until": "2026-12-10", "kind": "hold", "project": "shop", "tag": "SH", "text": "Ще не пора", "url": null, "set_at": "2026-12-04T10:00:00Z"},
 "broken": {"until": "soon", "text": "No date"}}
JSON
  at 2026-12-05T09:00:00+01:00 open --json | check '
t=d["text"]
assert "Back from deferred: 1: Старий мерж (state/waits-later.json#late-1)" in t, t
assert "FO-808" not in t and "Ще не пора" not in t and "No date" not in t, t
assert d["later_back"]==["late-1"], d["later_back"]' || fail "the brief of the day after the date does not offer the late wait, or offers one that is not due"
  /usr/bin/python3 -I -c "import json,sys; d=json.load(open(sys.argv[1])); assert sorted(d)==['due-1','later-1'], sorted(d)" "$HOMEDIR/state/waits-later.json" || fail "an offered wait stays in the file, or a wait that is not due was taken"
  at 2026-12-07T09:00:00+01:00 open --json | check '
t=d["text"]
assert "Back from deferred: 1: FO FO-808 вибір (https://x/808)" in t, t
assert d["later_back"]==["due-1"], d["later_back"]' || fail "the morning brief does not offer the wait that came due"
  [ "$(at 2026-12-07T10:00:00+01:00 open --json)" = null ] || fail "the same day was opened twice"
  at 2026-12-10T09:00:00+01:00 open | grep -q 'Back from deferred: 1: SH Ще не пора' || fail "a wait is not offered on its own day"
  rm -f "$HOMEDIR/state/waits-later.json"
  at 2026-12-11T09:00:00+01:00 open | grep -q 'Back from deferred' && fail "an empty file produced a section"
  fresh
  at 2026-12-04T09:00:00+01:00 open | grep -q '^What is today about' || fail "a first run with nothing deferred changed"
  pass "a deferred wait is offered once, in the morning brief of the day its date comes (or the first one after it); a wait that is not due, or has no date, is never offered"
}

test_boundary
test_dst
test_zone_goes_back
test_auto_close_and_rollover
test_double_call
test_explicit_close
test_empty_sections_keep_their_heading
test_two_sessions_at_once
test_broken_input
test_first_run_with_an_old_focus
test_settings_come_from_the_system
test_done_records_follow_the_owner_day
test_deferred_waits_come_back
