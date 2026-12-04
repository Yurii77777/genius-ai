#!/usr/bin/env bash
# «Done today» fills itself: the Stop hook bin/lib/done_auto.py reads the coordinator's final reply and writes
# state/done-<today>.jsonl, and .claude/settings.json wires it. Runs on a throwaway copy of bin/lib.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin/lib" "$TMP/data"
cp "$ROOT"/bin/lib/registry.py "$ROOT"/bin/lib/dayroll.py "$ROOT"/bin/lib/done_auto.py "$TMP/bin/lib/" 2>/dev/null
cat >"$TMP/data/projects.md" <<'REG'
# Projects

- forum [direct-PR] - workorg/forum (added 2026-12-02)
- shop [direct-PR] - acme/shop (added 2026-12-02)
REG
DAY="$(date +%Y-%m-%d)"
FILE="$TMP/state/done-$DAY.jsonl"

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

# hook <reply> [cwd]: the Stop hook JSON on stdin
hook() {
  /usr/bin/python3 -I -c 'import json,sys; print(json.dumps({"cwd": sys.argv[2], "last_assistant_message": sys.argv[1]}))' "$1" "${2:-$TMP}" |
    env -u FM_TASK_ID -u GENIUS_AGENT -u GENIUS_JUDGE ${WORKER:+FM_TASK_ID=$WORKER} /usr/bin/python3 -I "$TMP/bin/lib/done_auto.py" hook
}
lines() { [ -f "$FILE" ] && wc -l <"$FILE" | tr -d ' ' || echo 0; }
field() { /usr/bin/python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).readlines()[int(sys.argv[2])])[sys.argv[3]])' "$FILE" "$1" "$2"; }

REPLY=$'forum · реліз\n- ✅ PR #967 злито в develop\nчи злити PR #13?\nПропоную задеплоїти завтра\n🔊 Злито реліз.\nshop: опубліковано сторінку цін #21'

test_reply_is_recorded() {
  hook "$REPLY"
  [ "$(lines)" = 2 ] || fail "expected 2 records, got $(lines)"
  [ "$(field 0 text)" = "PR #967 злито в develop" ] || fail "text: $(field 0 text)"
  [ "$(field 0 project)" = forum ] || fail "project: $(field 0 project)"
  [ "$(field 1 project)" = shop ] || fail "project of the second line: $(field 1 project)"
  [ "$(field 0 source)" = auto ] || fail "source: $(field 0 source)"
  pass "the reply's finished lines are recorded; a question, a proposal and the 🔊 line are not"
}

test_repeat_adds_nothing() {
  hook "$REPLY"
  hook $'forum: ✅ PR #967 злито (повтор)'
  [ "$(lines)" = 2 ] || fail "a repeat changed the day: $(lines) records"
  pass "the same reply, or the same PR in other words, adds nothing"
}

test_untagged_line_goes_to_the_session_project() {
  hook $'✅ PR #77 злито в main' "$TMP"
  [ "$(field 2 project)" = genius-ai-pro ] || fail "project: $(field 2 project)"
  pass "a line with no name belongs to the session's own project"
}

test_worker_reply_is_not_read() {
  WORKER=some-task hook $'✅ PR #500 злито в develop'
  echo '{"cwd":"'"$TMP"'","agent_id":"x","last_assistant_message":"✅ PR #501 злито"}' |
    env -u FM_TASK_ID /usr/bin/python3 -I "$TMP/bin/lib/done_auto.py" hook
  [ "$(lines)" = 3 ] || fail "a worker's reply was recorded: $(lines) records"
  pass "a crewmate's and a sub-agent's reply is not read"
}

test_unknown_folder_is_not_read() {
  hook $'✅ PR #600 злито в develop' /
  [ "$(lines)" = 3 ] || fail "a folder outside every project was recorded"
  pass "a folder that belongs to no project is not read"
}

test_plain_finish_of_the_session_project_is_recorded() {
  local before; before="$(lines)"
  hook $'Виправила збереження після сну.\n✅ Додала повтор для gh.\nЗлито https://github.com/personal/alpha/pull/91\nЯ виправила це бо так треба було, але ще довго пояснювати чому, і навіщо, і як воно взагалі працює у всіх деталях, так що рядок явно не підсумок роботи, а розповідь.'
  [ "$(lines)" = $((before + 3)) ] || fail "expected 3 new records, got $(($(lines) - before)): $(tail -n +$((before + 1)) "$FILE")"
  tail -n +$((before + 1)) "$FILE" | grep -q 'Виправила збереження після сну' || fail "the plain finish is missing"
  tail -n +$((before + 1)) "$FILE" | grep -q 'Додала повтор для gh' || fail "a ✅ line with no number is missing"
  tail -n +$((before + 1)) "$FILE" | grep -q 'pull/91' || fail "the line with a full PR URL is missing"
  pass "a plain finish, a ✅ line with no number and a full PR URL are recorded in the session's project"
}

test_same_number_in_two_projects_is_two_records() {
  local before; before="$(lines)"
  hook $'forum: ✅ #42 злито в develop\nshop: ✅ #42 опубліковано окрему зміну'
  [ "$(lines)" = $((before + 2)) ] || fail "#42 of the second project was dropped: $(tail -n +$((before + 1)) "$FILE")"
  hook $'forum: ✅ #42 злито в develop\nshop: ✅ #42 опубліковано окрему зміну'
  [ "$(lines)" = $((before + 2)) ] || fail "a repeat of both added records"
  hook $'✅ https://github.com/a/b/pull/7 злито\n✅ злито https://github.com/c/d/pull/7'
  [ "$(lines)" = $((before + 4)) ] || fail "PR #7 of two repos was folded into one: $(tail -n +$((before + 1)) "$FILE")"
  pass "the same number in two projects or two repos is two records; a repeat of each is still dropped"
}

test_negations_are_not_work() {
  local before; before="$(lines)"
  hook $'forum: ✅ #43 ще не злито\nforum: ✅ ще неготово #89\nforum: ✅ #90 не опубліковано\nforum: ✅ #91 не закрито\nforum: ✅ #92 не задеплоєно'
  [ "$(lines)" = "$before" ] || fail "a negated line was recorded: $(tail -n +$((before + 1)) "$FILE")"
  pass "«not merged», «not ready», «not published» in every ending are not work"
}

test_hook_is_wired() {
  /usr/bin/python3 -I - "$ROOT/.claude/settings.json" <<'PY' || fail "the Stop hook of done_auto.py is not in .claude/settings.json"
import json, sys
s = json.load(open(sys.argv[1]))
cmds = [h.get("command", "") for g in s["hooks"]["Stop"] for h in g["hooks"]]
sys.exit(0 if any("bin/lib/done_auto.py" in c and c.rstrip().endswith("hook 2>/dev/null || true") for c in cmds) else 1)
PY
  pass "the Stop hook is wired in .claude/settings.json"
}

test_reply_is_recorded
test_repeat_adds_nothing
test_untagged_line_goes_to_the_session_project
test_worker_reply_is_not_read
test_unknown_folder_is_not_read
test_plain_finish_of_the_session_project_is_recorded
test_same_number_in_two_projects_is_two_records
test_negations_are_not_work
test_hook_is_wired
