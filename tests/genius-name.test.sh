#!/usr/bin/env bash
# The assistant's name: `bin/genius name` (bin/lib/setup.py) writes it to genius.config.json,
# and the SessionStart hook (bin/lib/session_start.py) tells the session about it.
# Runs on a throwaway copy of bin/lib, so the real genius.config.json is never touched.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin/lib"
cp "$ROOT"/bin/lib/setup.py "$ROOT"/bin/lib/registry.py "$ROOT"/bin/lib/session_start.py "$TMP/bin/lib/"
CFG="$TMP/genius.config.json"

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

name_cmd() { /usr/bin/python3 -I "$TMP/bin/lib/setup.py" name "$@"; }
hook() { /usr/bin/python3 -I "$TMP/bin/lib/session_start.py" </dev/null; }
context() { hook | /usr/bin/python3 -I -c 'import json,sys; print(json.load(sys.stdin)["hookSpecificOutput"]["additionalContext"])'; }
cfg_name() { /usr/bin/python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("name","<absent>"))' "$CFG"; }

echo '{"language": "uk", "gender": "female", "voice": {"enabled": false}}' >"$CFG"

test_no_name_no_line() {
  context | grep -q 'named you' && fail "a name line appears with no name"
  context | grep -q 'The owner chose at setup' || fail "the language line is gone"
  pass "no name: no line about it"
}

test_setup_writes_and_rereads() {
  name_cmd "  Мавка  " >/dev/null || fail "setup refused a name"
  [ "$(cfg_name)" = "Мавка" ] || fail "name not saved trimmed: $(cfg_name)"
  grep -q '"language": "uk"' "$CFG" || fail "setup lost another setting"
  pass "setup writes the trimmed name and keeps the rest"
}

test_hook_with_name() {
  local out; out="$(context)"
  [ "$(printf '%s\n' "$out" | wc -l)" -eq 1 ] || fail "the name is not in the same line as the choices"
  printf '%s' "$out" | grep -q 'named you «Мавка»' || fail "hook does not say the name: $out"
  pass "hook names the assistant in the owner's-choice line"
}

test_one_line_and_length() {
  name_cmd "$(printf 'A\nB\tC %s' "$(printf 'x%.0s' $(seq 1 60))")" >/dev/null || fail "setup refused a long name"
  local n; n="$(cfg_name)"
  [ "${#n}" -le 40 ] || fail "name longer than 40: ${#n}"
  case "$n" in *$'\n'*|*$'\t'*) fail "name is not one line" ;; esac
  [ "$(context | wc -l)" -eq 1 ] || fail "a hand-edited long name breaks the one-line context"
  pass "name is one line and at most 40 characters"
}

test_hand_edited_config_is_cleaned() {
  printf '{"language":"en","gender":"male","name":"Bo\\nb\\u0007"}' >"$CFG"
  context | grep -q 'named you «Bo b»' || fail "hook did not clean a hand-edited name: $(context)"
  pass "hook cleans a hand-edited name"
}

test_empty_removes_name() {
  name_cmd "Bob" >/dev/null; name_cmd "" >/dev/null
  [ "$(cfg_name)" = "" ] || fail "empty answer did not clear the name"
  context | grep -q 'named you' && fail "line stays after the name was cleared"
  name_cmd "Bob" >/dev/null; name_cmd none >/dev/null
  [ "$(cfg_name)" = "" ] || fail "«none» did not clear the name"
  pass "empty answer or «none» means no name"
}

test_no_name_no_line
test_setup_writes_and_rereads
test_hook_with_name
test_one_line_and_length
test_hand_edited_config_is_cleaned
test_empty_removes_name
