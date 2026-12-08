#!/usr/bin/env bash
# The owner's panel: `bin/genius panel --json` (bin/lib/panel.py), `bin/genius focus`, `bin/genius panel install`,
# and the Herdr mod herdr/genius-status (its model under node, its view against stub modules).
# Runs on a throwaway home and a throwaway Herdr folder: the real state/, config/ and ~/.config/herdr-app are never
# touched, Herdr is never started, and no network is used (the fleet snapshot is a fixture; gh and curl are stand-ins).
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
HOMEDIR="$TMP/home"
HERDR_DIR="$TMP/herdr"
mkdir -p "$HOMEDIR/state" "$HOMEDIR/data/origin-task" "$HOMEDIR/config" "$HERDR_DIR/layouts" "$HERDR_DIR/mods"
echo "# report" >"$HOMEDIR/data/origin-task/report.md"

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

# The code runs from a copy, so whether bin/lib/day.py exists is the test's choice (never the real one, which reads gh).
CODE="$TMP/code"
mkdir -p "$CODE/bin/lib" "$CODE/herdr"
cp "$ROOT/bin/lib/panel.py" "$ROOT/bin/lib/dayroll.py" "$CODE/bin/lib/"
cp "$ROOT/bin/fm-classify-lib.sh" "$CODE/bin/"
cp -R "$ROOT/herdr/genius-status" "$CODE/herdr/"
CLAUDE_DIR="$TMP/claude"
SESSIONS="$CLAUDE_DIR/projects/$(printf '%s' "$(cd "$HOMEDIR" && pwd -P)" | tr -c 'A-Za-z0-9' '-')"
mkdir -p "$SESSIONS"
py() { GENIUS_PANEL_GH="${GH_STUB:-/usr/bin/false}" GENIUS_PANEL_CURL="${CURL_STUB:-/usr/bin/false}" CLAUDE_CONFIG_DIR="$CLAUDE_DIR" GENIUS_HOME="$HOMEDIR" HERDR_APP_HOME="$HERDR_DIR" GENIUS_PANEL_SNAPSHOT="${SNAP:-$TMP/snap.json}" /usr/bin/python3 -I "$CODE/bin/lib/panel.py" "$@"; }
jq_py() { /usr/bin/python3 -I -c "import json,sys; d=json.load(sys.stdin); $1" "${@:2}"; }

cat >"$TMP/snap.json" <<'JSON'
{"backlog": {"records": [
  {"id": "new-hold", "title": "Нове питання", "captain_actionable": true, "hold_set": "2026-12-03T10:00:00Z",
   "hold_reason": "так чи ні", "repo": "blog-nextjs", "body_lines": [], "links": []},
  {"id": "old-hold", "title": "Старе питання", "captain_actionable": true, "hold_set": "2026-12-01T10:00:00Z",
   "hold_reason": "варіанти 1 чи 2", "repo": "shop", "body_lines": ["Captain hold origin: origin-task"], "links": []},
  {"id": "dated-hold", "title": "Відкладене", "captain_actionable": false, "hold_bucket": "dated"},
  {"id": "pr-hold", "title": "З PR", "captain_actionable": true, "hold_set": "2026-12-02T10:00:00Z",
   "pr_url": "https://github.com/o/r/pull/7", "links": []}
]},
 "tasks": [
  {"id": "w-busy", "kind": "ship", "project": "/x/projects/shop", "current_state": {"state": "working", "source": "pane"},
   "endpoint": {"exists": true, "target": "default:t1"}, "backlog": {"title": "Працює"},
   "paths": {"status_log": {"last_event": {"note": "пише тести"}}}},
  {"id": "w-ci", "kind": "ship", "project": "/x/projects/shop", "current_state": {"state": "paused", "detail": "waits for CI on PR"},
   "endpoint": {"exists": true}, "backlog": {"title": "Чекає CI"}},
  {"id": "w-gone", "kind": "ship", "project": "/x/projects/shop", "current_state": {"state": "unknown"},
   "endpoint": {"exists": false}},
  {"id": "w-merge", "kind": "ship", "project": "/x/projects/blog-nextjs", "current_state": {"state": "done"},
   "endpoint": {"exists": true}, "pr": {"url": "https://github.com/o/bl/pull/9"}, "backlog": {"title": "Готове до мержу"},
   "paths": {"status_log": {"last_event": {"age_seconds": 7200}}}},
  {"id": "w-stuck", "kind": "scout", "project": "/x/projects/forum", "current_state": {"state": "blocked", "detail": "?"},
   "endpoint": {"exists": true}, "backlog": {"title": "Застряг"}}
 ]}
JSON

echo '{"tags": {"shop": "🛒 SH", "blog-nextjs": "🌐 BL"}}' >"$HOMEDIR/config/panel.json"

test_waiting() {
  local out; out="$(py --json)" || fail "panel --json failed"
  printf '%s' "$out" | jq_py '
ids=[x["id"] for x in d["waiting"]]
assert ids==["old-hold","pr-hold","new-hold","w-merge"], ids
w={x["id"]:x for x in d["waiting"]}
assert w["old-hold"]["url"].endswith("/data/origin-task/report.md") and w["old-hold"]["url"].startswith("file://"), w["old-hold"]
assert w["pr-hold"]["url"]=="https://github.com/o/r/pull/7"
assert w["new-hold"]["url"] is None and w["new-hold"]["tag"]=="🌐 BL"
assert w["w-merge"]["kind"]=="merge" and w["w-merge"]["url"]=="https://github.com/o/bl/pull/9"
assert "dated-hold" not in w
' || fail "waiting: $out"
  pass "waiting: only live holds and ready PRs, oldest first, each with its link"
}

# A coordinator transcript: one line per record, the shapes Claude Code writes.
session_line() { /usr/bin/python3 -I -c 'import json,sys; t,k=sys.argv[1],sys.argv[2]
c={"user-str": sys.argv[3], "user-text": [{"type": "text", "text": sys.argv[3]}],
   "assistant": [{"type": "text", "text": sys.argv[3]}], "tool": [{"type": "tool_result", "content": sys.argv[3]}],
   "hook": [{"type": "text", "text": "<system-reminder>" + sys.argv[3] + "</system-reminder>"}],
   "call": [{"type": "tool_use", "id": sys.argv[5] if len(sys.argv)>5 else "c1", "name": "Bash", "input": {"command": sys.argv[3]}}],
   "result": [{"type": "tool_result", "tool_use_id": sys.argv[5] if len(sys.argv)>5 else "c1", "content": sys.argv[3]}]}[k]
r={"type": t, "message": {"role": t, "content": c}}
if len(sys.argv)>4 and sys.argv[4]: r[sys.argv[4]]=True
print(json.dumps(r, ensure_ascii=False))' "$@"; }

test_tickets() {
  py --json | jq_py 'assert d["tickets"]==[], d["tickets"]' || fail "no session: tickets not empty"
  : >"$SESSIONS/old.jsonl"
  # A ticket is in the block only when a call worked with it. Words never count: the owner's message, the
  # coordinator's reply, a hook or reminder text, the output of an unrelated call, an image, a sub-agent.
  { session_line user user-str "глянь STORE-441 і ABC-12, FO-667 чекав 45 хв черги"
    session_line assistant assistant "FO-808: staging двох SHA. PR: https://github.com/o/bl/pull/667"
    session_line user hook "[genius-ai knowledge] FO-808 STORE-441 https://github.com/o/r/pull/3"
    session_line user tool "FO-999 з виводу інструмента: https://github.com/o/r/pull/1" "" c0
    session_line assistant call "gh-axi pr list -R o/r --json number,title" "" c9
    session_line user result "o/r#1 FO-999 https://github.com/o/r/pull/1" "" c9
    session_line assistant call "echo 'gh pr view 55 -R o/r STORE-441' >/dev/null" "" c8
    session_line assistant call "cat >b.md <<EOF
gh pr merge 56 -R o/r
EOF" "" c7
    session_line user user-text "що з issue https://github.com/o/r/issues/5? FO-808 і STORE-441"
    session_line assistant call "gh-axi pr view 667 -R o/bl" "" c2
    session_line user result "number: 667" "" c2
    session_line assistant call "gh pr view https://github.com/o/r/pull/12 --json title" "" c3
    session_line assistant call "cd /x && gh issue comment 5 --repo o/r --body 'STORE-441 готово'" "" c4
    session_line assistant call "gh-axi pr checks 77" "" c5
    session_line user result "o/other#77 checks: https://github.com/o/other/pull/77 and https://github.com/o/other/pull/9" "" c5
    session_line assistant call "open https://acme.atlassian.net/browse/ZZ-3" "" c6
    session_line assistant call "bin/jira-comment.sh FO-808 'staging'" "" c10
    session_line assistant call "gh pr view 400 -R o/side" "isSidechain" c11
    session_line assistant call "fm-send.sh w-merge 'go'" "" c12
    session_line assistant call "git push origin fm/w-other" "" c13
    session_line assistant call "gh-axi pr view 667 -R o/bl" "" c14
    session_line assistant assistant "STORE-441 — головний; fm/fo-808-fix не тікет, SHA-256 теж"
  } >"$SESSIONS/live.jsonl"
  touch -t 202001010000 "$SESSIONS/old.jsonl"
  echo 'branch=fm/w-merge' >"$HOMEDIR/state/w-merge.meta"
  echo '{"jira": {"FO": "https://fo.atlassian.net/"}}' >"$HOMEDIR/config/panel.json"
  py --json | jq_py '
t=d["tickets"]
ks=[x["key"] for x in t]
assert ks==["bl#667","bl#9","FO-808","ZZ-3","other#77","r#5","r#12"], ks
x={i["key"]:i for i in t}
assert x["bl#667"]=={"key":"bl#667","kind":"pr","url":"https://github.com/o/bl/pull/667","title":""}, x["bl#667"]
assert x["bl#9"]["url"]=="https://github.com/o/bl/pull/9" and x["bl#9"]["title"]=="Готове до мержу", x["bl#9"]
assert x["FO-808"]=={"key":"FO-808","kind":"jira","url":"https://fo.atlassian.net/browse/FO-808","title":""}, x["FO-808"]
assert x["ZZ-3"]["url"]=="https://acme.atlassian.net/browse/ZZ-3"
assert x["other#77"]["url"]=="https://github.com/o/other/pull/77", x["other#77"]
assert x["r#5"]["kind"]=="issue" and x["r#5"]["url"]=="https://github.com/o/r/issues/5"
assert x["r#12"]["kind"]=="pr" and x["r#12"]["url"]=="https://github.com/o/r/pull/12"
for bad in ("STORE-441","FO-667","FO-999","ABC-12","r#1","r#55","r#56","r#3","side#400","DOC-90"): assert bad not in x, bad
' || fail "tickets: $(py --json | jq_py 'print(d["tickets"])')"
  : >"$SESSIONS/live.jsonl"
  py --json | jq_py 'assert d["tickets"]==[], d["tickets"]' || fail "empty session: tickets not empty"
  { session_line user user-str "FO-808 і STORE-441, https://github.com/o/r/pull/3"
    session_line assistant assistant "PR https://github.com/o/r/pull/3, FO-667"
  } >"$SESSIONS/live.jsonl"
  py --json | jq_py 'assert d["tickets"]==[], d["tickets"]' || fail "a session of words only: tickets not empty"
  { session_line assistant call "git push origin fm/w-merge" "" a1
    session_line assistant call "gh-axi pr view 4 -R o/r" "" a2
    session_line assistant call "git fetch origin fm/w-merge" "" a3
  } >"$SESSIONS/live.jsonl"
  py --json | jq_py 'assert [x["key"] for x in d["tickets"]]==["bl#9","r#4"], d["tickets"]' \
    || fail "branch of a task with a PR: $(py --json | jq_py 'print(d["tickets"])')"
  # The coordinator's own session (state/.lock-session) wins over a newer transcript of another session.
  session_line assistant call "gh-axi pr view 4 -R o/r" "" b1 >"$SESSIONS/coord-1.jsonl"
  touch -t 202001010000 "$SESSIONS/coord-1.jsonl"
  session_line assistant call "gh-axi pr view 8 -R o/r" "" b2 >"$SESSIONS/watch-2.jsonl"
  py --json | jq_py 'assert [x["key"] for x in d["tickets"]]==["r#8"], d["tickets"]' || fail "newest transcript without a lock"
  echo coord-1 >"$HOMEDIR/state/.lock-session"
  py --json | jq_py 'assert [x["key"] for x in d["tickets"]]==["r#4"], d["tickets"]' || fail "lock-session transcript not chosen"
  echo gone-3 >"$HOMEDIR/state/.lock-session"
  py --json | jq_py 'assert [x["key"] for x in d["tickets"]]==["r#8"], d["tickets"]' || fail "missing locked transcript: no fallback"
  rm -f "$SESSIONS"/*.jsonl "$HOMEDIR/state/w-merge.meta" "$HOMEDIR/state/.lock-session"
  echo '{"tags": {"shop": "🛒 SH", "blog-nextjs": "🌐 BL"}}' >"$HOMEDIR/config/panel.json"
  pass "tickets: only what a call worked with (gh, links opened, Jira calls, a task's PR by id or branch); words, hooks, owner text, other calls' output and sub-agents add none; last first, each once"
}

# Closed work leaves the shelf. gh and curl are stand-ins that log each call and answer from a file.
test_tickets_closed() {
  local gh="$TMP/gh-stub" curl="$TMP/curl-stub" calls="$TMP/lookups" cache="$HOMEDIR/state/panel-tickets.json"
  cat >"$gh" <<SH
#!/bin/sh
[ "\$1" = auth ] && { echo "token-of-\$4"; exit 0; }
echo "gh \${GH_TOKEN:-active} \$*" >>"$calls"
cat "$TMP/gh.out"; exit \$(cat "$TMP/gh.code")
SH
  cat >"$curl" <<SH
#!/bin/sh
echo "curl \$*" >>"$calls"
cat >"$TMP/curl.stdin"
cat "$TMP/curl.out"
SH
  chmod +x "$gh" "$curl"
  export GH_STUB="$gh" CURL_STUB="$curl"
  { session_line assistant call "gh pr view 1 -R o/r" "" t1
    session_line assistant call "gh issue view 2 -R o/r" "" t2
    session_line assistant call "gh pr view 3 -R o/r" "" t3
    session_line assistant call "gh pr view 4 -R o/r" "" t4
    session_line assistant call "gh pr view 5 -R w/gone" "" t5
  } >"$SESSIONS/live.jsonl"
  rm -f "${cache:?}" "${calls:?}"
  shown() { py --json | jq_py 'print(",".join(x["key"] for x in d["tickets"]))'; }

  echo 'error: no network' >"$TMP/gh.out"; echo 1 >"$TMP/gh.code"
  [ "$(shown)" = "gone#5,r#4,r#3,r#2,r#1" ] || fail "a failed lookup hid a ticket"
  [ ! -e "$cache" ] || fail "a failed lookup was cached"
  py --json | jq_py 'assert d["errors"]==["ticket states: gh exit 1"], d["errors"]' || fail "a failed lookup is not named"

  # merged, closed issue, open, closed unmerged; the unreadable repo makes gh exit 1 with a partial answer
  echo '{"data": {"r0": null, "r1": {"n4": {"pr": "CLOSED"}, "n3": {"pr": "OPEN"}, "n2": {"issue": "CLOSED"}, "n1": {"pr": "MERGED"}}}, "errors": [{}]}' >"$TMP/gh.out"
  rm -f "${calls:?}"
  [ "$(shown)" = "gone#5,r#3" ] || fail "merged and closed ones stay: $(shown)"
  [ "$(grep -c '^gh ' "$calls")" = 1 ] || fail "not one batched call: $(cat "$calls")"

  # fresh cache: closed and open are known, only the unanswered one is asked again
  rm -f "${calls:?}"
  [ "$(shown)" = "gone#5,r#3" ] || fail "the cached answer differs"
  grep -q 'name: "r"' "$calls" && fail "a cached ticket was asked again: $(cat "$calls")"
  { session_line assistant call "gh pr view 3 -R o/r" "" t6
    session_line assistant call "gh pr view 1 -R o/r" "" t7
  } >"$SESSIONS/live.jsonl"
  rm -f "${calls:?}"
  [ "$(shown)" = "r#3" ] && [ ! -e "$calls" ] || fail "a cache hit made a call"

  # an old «open» is asked again, an old «closed» never; the repo's account is the one gh-accounts.json names
  /usr/bin/python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); [v.update(at=0) for v in d.values()]; json.dump(d,open(sys.argv[1],"w"))' "$cache"
  echo '{"o/r": {"login": "work"}}' >"$HOMEDIR/state/gh-accounts.json"
  echo '{"data": {"r0": {"n3": {"pr": "MERGED"}}}}' >"$TMP/gh.out"; echo 0 >"$TMP/gh.code"
  [ -z "$(shown)" ] || fail "a ticket merged later stays"
  grep -q '^gh token-of-work api graphql' "$calls" && grep -q 'number: 3' "$calls" && ! grep -q 'number: 1)' "$calls" \
    || fail "the second lookup: $(cat "$calls")"
  rm -f "${HOMEDIR:?}/state/gh-accounts.json" "${cache:?}" "${calls:?}"

  # Jira: a done one leaves, an open one stays; the token goes only to the tracker's own site, on stdin
  mkdir -p "$HOMEDIR/data/projects/fo"
  printf 'JIRA_URL=https://fo.atlassian.net\nJIRA_USERNAME=me@x\nJIRA_API_TOKEN=s3cret\n' >"$TMP/jira.env"
  echo '{"tracker": {"type": "jira", "keys": ["FO"], "env_file": "'"$TMP/jira.env"'"}}' >"$HOMEDIR/data/projects/fo/project.json"
  echo '{"jira": {"FO": "https://fo.atlassian.net"}}' >"$HOMEDIR/config/panel.json"
  { session_line assistant call "bin/jira.sh FO-1" "" j1
    session_line assistant call "bin/jira.sh FO-2" "" j2
    session_line assistant call "open https://other.atlassian.net/browse/ZZ-3" "" j3
  } >"$SESSIONS/live.jsonl"
  echo 'oops' >"$TMP/curl.out"
  [ "$(shown)" = "ZZ-3,FO-2,FO-1" ] || fail "a failed Jira lookup hid a ticket"
  echo '{"issues": [{"key": "FO-1", "fields": {"status": {"statusCategory": {"key": "done"}}}}, {"key": "FO-2", "fields": {"status": {"statusCategory": {"key": "indeterminate"}}}}]}' >"$TMP/curl.out"
  rm -f "${calls:?}"
  [ "$(shown)" = "ZZ-3,FO-2" ] || fail "a done Jira ticket stays: $(shown)"
  grep -q 'https://fo.atlassian.net/rest/api/3/issue/bulkfetch' "$calls" || fail "Jira call: $(cat "$calls")"
  grep -qE 's3cret|other\.atlassian|ZZ-3' "$calls" && fail "the token or a foreign site reached the call"
  grep -q '^user = "me@x:s3cret"$' "$TMP/curl.stdin" || fail "credentials not on stdin"

  # closed work takes no place among the 30: 35 merged newer ones do not push an older open one off the shelf
  { session_line assistant call "gh pr view 500 -R o/r" "" m0
    for n in $(seq 1 35); do session_line assistant call "gh pr view $n -R o/r" "" "m$n"; done
  } >"$SESSIONS/live.jsonl"
  /usr/bin/python3 -I -c 'import json; d={f"n{n}": {"pr": "MERGED"} for n in range(1,36)}; d["n500"]={"pr": "OPEN"}; print(json.dumps({"data": {"r0": d}}))' >"$TMP/gh.out"
  echo 0 >"$TMP/gh.code"
  rm -f "${cache:?}"
  [ "$(shown)" = "r#500" ] || fail "closed tickets took the places of open ones: $(shown)"

  # a new line ends a command: a gh call after a heredoc, after another line, or fed by the heredoc's own line
  { session_line assistant call "cat > b.md <<'EOF'
gh pr view 90 -R o/r
EOF
gh issue view -R o/r" "" h1
    session_line user result "https://github.com/o/r/issues/714" "" h1
    session_line assistant call "S=/tmp
gh pr view -R o/c \\
  --jq 'two
lines' 2>&1 | tail -1" "" h2
    session_line user result "https://github.com/o/c/pull/402" "" h2
    session_line assistant call "cat <<EOF | gh pr view 3 -R o/d
text
EOF" "" h3
  } >"$SESSIONS/live.jsonl"
  echo 'no answer' >"$TMP/gh.out"; rm -f "${cache:?}"
  [ "$(shown)" = "d#3,c#402,r#714" ] || fail "a gh call on a later line is lost: $(shown)"

  unset GH_STUB CURL_STUB
  rm -f "${SESSIONS:?}/live.jsonl" "${cache:?}" "${HOMEDIR:?}/data/projects/fo/project.json"
  echo '{"tags": {"shop": "🛒 SH", "blog-nextjs": "🌐 BL"}}' >"$HOMEDIR/config/panel.json"
  pass "tickets: merged and closed PRs, closed issues and done Jira tickets leave the shelf, open ones keep their order; one batched call, a cache hit makes none, a failed lookup hides nothing"
}

test_no_ops_block() {
  # the long-operations block is gone: not in the data, not in the terminal output, and an operations.json changes nothing
  echo '[{"id": "ci-live", "project": "shop", "what": "CI", "check": "printf in_progress", "started": "'"$(date -u +%Y-%m-%d)"'"}]' >"$HOMEDIR/state/operations.json"
  py --json | jq_py 'assert "ops" not in d and "ops_hidden" not in d, sorted(d)' || fail "ops is still in the panel data"
  py | grep -qiE 'Long operations|Довгі операції|in_progress' && fail "ops is still in the terminal panel"
  rm -f "$HOMEDIR/state/operations.json"
  pass "no ops block: absent from the data and the terminal output, whatever operations.json holds"
}

test_tree_waits() {
  # a worker's declared wait (its last `paused:` status line) and how long it lasts; no wait, a later event, or a stale line: none
  local now; now="$(date +%s)"
  printf 'working [at=%s]: start\npaused [at=%s]: waits for CI on PR until 2026-12-30T10:00Z\n' "$((now - 1500))" "$((now - 720))" >"$HOMEDIR/state/w-ci.status"
  printf 'paused [at=%s]: waiting on the heavy queue\nworking [at=%s]: running\n' "$((now - 900))" "$((now - 60))" >"$HOMEDIR/state/w-busy.status"
  printf 'paused [at=%s]: deploy to prod\n' "$((now - 300))" >"$HOMEDIR/state/w-merge.status"
  py --json | jq_py '
k={x["id"]:x for x in d["tree"]["children"]}
w=k["w-ci"]["wait"]
assert w["what"]=="waits for CI" and 11<=w["minutes"]<=13, w
assert k["w-busy"]["wait"] is None, "a later working line ends the wait"
assert k["w-merge"]["wait"] is None, "a worker that is not paused has no wait"
assert k["w-stuck"]["wait"] is None, "no status file, no wait"' || fail "tree waits"
  printf 'paused [at=%s]: waiting on the heavy queue\n' "$((now - 3 * 60))" >"$HOMEDIR/state/w-ci.status"
  py --json | jq_py 'k={x["id"]:x for x in d["tree"]["children"]}; w=k["w-ci"]["wait"]; assert w["what"]=="waits for heavy" and 2<=w["minutes"]<=4, w' || fail "heavy wait"
  rm -f "$HOMEDIR"/state/w-*.status
  pass "tree: a worker's declared wait («waits for CI · 12m», «waits for heavy»); none without a paused status line"
}

test_done_and_hours() {
  printf '%s\n' '{"at": "2026-12-03T09:00:00", "project": "shop", "text": "перший"}' \
    '{"at": "2026-12-03T10:00:00", "project": "", "text": "другий"}' >"$HOMEDIR/state/done-$(date +%Y-%m-%d).jsonl"
  py --json | jq_py '
assert d["done"]["items"]==["другий","shop перший"], d["done"]
assert d["done"]["count"]==2
assert d["hours"]["tracked"] is None and d["hours"]["target"]==8 and d["hours"]["note"]
' || fail "done/hours"
  pass "done today newest first; hours keep their place with no source"
}

test_done_from_day_command() {
  # bin/lib/day.py (the «Done today» owner) present: the panel and the older shelf's `focus --json` both read it.
  cat >"$CODE/bin/lib/day.py" <<'PY'
import json, sys
assert sys.argv[1:] == ["day", "--json"], sys.argv
print(json.dumps({"done_today": ["рання", "пізня"], "done_count": 2}, ensure_ascii=False))
PY
  py --json | jq_py 'assert d["done"]=={"items": ["пізня","рання"], "count": 2}, d["done"]' || fail "panel ignores day --json"
  py focus --json | jq_py 'assert d["done_today"]==["рання","пізня"] and d["done_count"]==2, d' || fail "focus --json lacks the day"
  echo 'import sys; sys.exit(1)' >"$CODE/bin/lib/day.py"
  py --json | jq_py 'assert d["errors"]==["day: exit 1"] and d["done"]["count"]==2, d' || fail "a failed day.py broke the panel"
  rm -f "$CODE/bin/lib/day.py"
  pass "done today comes from bin/genius day --json; the older shelf's focus --json carries it too"
}

test_focus() {
  py focus "Перше" "Друге" >/dev/null || fail "focus refused two"
  py focus 1 2 3 4 >/dev/null 2>&1 && fail "focus took four priorities"
  py focus hands-off "STORE не чіпаємо" >/dev/null || fail "hands-off refused"
  py focus hands-off "STORE не чіпаємо" >/dev/null
  py focus "done" 2 >/dev/null || fail "focus done failed"
  py focus --json | jq_py '
assert [i["text"] for i in d["items"]]==["Перше","Друге"] and d["items"][1]["done"] and not d["items"][0]["done"], d
assert d["hands_off"]==["STORE не чіпаємо"], d["hands_off"]
assert d["age_days"]==0
' || fail "focus state"
  py focus drop 1 >/dev/null; py focus "done" 9 >/dev/null 2>&1 && fail "focus done took a missing number"
  py --json | jq_py 'assert [i["text"] for i in d["focus"]["items"]]==["Друге"]' || fail "panel does not carry the focus"
  py focus clear >/dev/null; py focus --json | jq_py 'assert d["items"]==[] and d["hands_off"]==[]' || fail "clear"
  pass "focus: 1–3 priorities, hands-off lines, done/drop/clear, on the panel"
}

test_frame_and_new_day() {
  local noon="2026-12-04T12:00:00Z"
  py focus clear >/dev/null
  GENIUS_NOW=$noon py focus "Сьогодні" >/dev/null
  GENIUS_NOW=$noon py focus frame BL "🛒 SH" --note "відпустка в STORE" >/dev/null || fail "frame refused"
  GENIUS_NOW=$noon py focus --json | jq_py '
assert d["frame"]=={"projects":["BL","🛒 SH"],"note":"відпустка в STORE","set_at":d["frame"]["set_at"]}, d["frame"]
assert d["day"]=="2026-12-04" and d["today"]=="2026-12-04" and d["stale"] is False, d' || fail "frame / day"
  GENIUS_NOW=$noon py focus "Нове" >/dev/null; GENIUS_NOW=$noon py focus clear >/dev/null
  GENIUS_NOW=$noon py focus --json | jq_py 'assert d["frame"] and d["frame"]["projects"][0]=="BL", d' || fail "priorities or clear dropped the frame"
  py focus frame >/dev/null 2>&1 && fail "frame with no project was accepted"
  GENIUS_NOW=$noon py focus frame clear >/dev/null
  GENIUS_NOW=$noon py focus --json | jq_py 'assert d["frame"] is None, d' || fail "frame clear"
  # yesterday's focus must not look like today's: by its own day, or (a legacy file) by the day it was last set
  echo '{"items":[{"text":"Вчора","done":false}],"hands_off":[],"updated":"2026-12-03T10:00:00Z","day":"2026-12-03"}' >"$HOMEDIR/state/focus.json"
  GENIUS_NOW=$noon py focus --json | jq_py 'assert d["stale"] is True and d["day"]=="2026-12-03", d' || fail "a yesterday's focus is shown as today's"
  echo '{"items":[{"text":"Давно","done":false}],"hands_off":[],"updated":"2026-12-03T10:00:00Z"}' >"$HOMEDIR/state/focus.json"
  GENIUS_NOW=$noon py focus --json | jq_py 'assert d["stale"] is True and d["day"]=="2026-12-03", d' || fail "a legacy focus with no day is shown as today's"
  echo '{"items":[],"hands_off":["STORE не чіпаємо"],"updated":"2026-12-01T10:00:00Z","day":"2026-12-04"}' >"$HOMEDIR/state/focus.json"
  GENIUS_NOW=$noon py focus --json | jq_py 'assert d["stale"] is False, "no items, nothing to be stale: %s" % d' || fail "standing rules alone are not stale"
  # muting: other projects dim and group, nothing disappears, the red stays red
  echo '{"items":[],"hands_off":[],"day":"2026-12-04","updated":"2026-12-04T10:00:00Z","frame":{"projects":["BL"],"note":"","set_at":"2026-12-04T10:00:00Z"}}' >"$HOMEDIR/state/focus.json"
  GENIUS_NOW=$noon py --json | jq_py '
w={x["id"]:x for x in d["waiting"]}
assert w["new-hold"]["muted"] is False and w["w-merge"]["muted"] is False, "BL is in the frame (by its tag word)"
assert w["old-hold"]["muted"] is True, "shop is outside the frame"
assert w["pr-hold"]["muted"] is False, "a row of no project is never muted"
assert len(d["waiting"])==4, "nothing is hidden"
k={x["id"]:x for x in d["tree"]["children"]}
assert k["w-busy"]["muted"] is True and k["w-merge"]["muted"] is False, k
assert k["w-stuck"]["muted"] is False, "a stuck worker is red and stays visible, outside the frame too"' || fail "muting"
  echo '{"items":[],"hands_off":[],"day":"2026-12-04"}' >"$HOMEDIR/state/focus.json"
  GENIUS_NOW=$noon py --json | jq_py 'assert not any(x["muted"] for x in d["waiting"]+d["tree"]["children"]), "no frame, no muting"' || fail "muting with no frame"
  py focus clear >/dev/null; rm -f "$HOMEDIR/state/focus.json"
  # the words of the terminal output follow the owner's language (day.ui_language, else `language`), never a fixed one
  echo '{"language":"en"}' >"$HOMEDIR/genius.config.json"
  py | grep -q '^🎯 Focus' || fail "an English owner got a Ukrainian terminal panel"
  py focus | grep -q '^no focus set' || fail "an English owner got a Ukrainian focus line"
  echo '{"language":"en","day":{"ui_language":"uk"}}' >"$HOMEDIR/genius.config.json"
  py | grep -q '^🎯 Фокус' || fail "day.ui_language does not win over language"
  rm -f "$HOMEDIR/genius.config.json"
  pass "frame: set, kept by priorities, cleared; yesterday's focus is marked stale; other projects are muted (red and rowless ones never), nothing is hidden"
}

# The day's frame folds the waits of other projects; red stays; «later» puts a wait aside to a date and brings it back.
test_waits_frame_and_later() {
  local fri="2026-12-04T12:00:00Z" stub="$TMP/hold-stub.sh"
  cat >"$TMP/snap-waits.json" <<'JSON'
{"backlog": {"records": [
  {"id": "bl-hold", "title": "BL: питання", "captain_actionable": true, "hold_set": "2026-12-03T10:00:00Z", "hold_reason": "так чи ні", "repo": "blog-nextjs", "links": []},
  {"id": "sh-hold", "title": "SH: макет", "captain_actionable": true, "hold_set": "2026-12-02T10:00:00Z", "hold_reason": "варіант 1 чи 2", "repo": "shop", "links": []},
  {"id": "sh-red", "title": "SH: CI failed on prod", "captain_actionable": true, "hold_set": "2026-12-03T09:00:00Z", "hold_reason": "що робимо", "repo": "shop", "links": []},
  {"id": "fo-hold", "title": "FO-808 вибір бібліотеки", "captain_actionable": true, "hold_set": "2026-12-01T10:00:00Z", "hold_reason": "A чи B", "repo": "forum", "links": []},
  {"id": "fo-809", "title": "FO-809 інше", "captain_actionable": true, "hold_set": "2026-12-01T11:00:00Z", "hold_reason": "?", "repo": "forum", "links": []},
  {"id": "no-project", "title": "Без проєкту", "captain_actionable": true, "hold_set": "2026-12-03T11:00:00Z", "hold_reason": "?", "repo": "", "links": []}
]},
 "tasks": [{"id": "bl-merge", "kind": "ship", "project": "/x/projects/blog-nextjs", "current_state": {"state": "done"},
   "pr": {"url": "https://github.com/o/bl/pull/9"}, "backlog": {"title": "BL: готове до мержу"},
   "paths": {"status_log": {"last_event": {"age_seconds": 7200}}}}]}
JSON
  printf '#!/bin/sh\necho "$@" >>"%s"\n' "$TMP/hold.args" >"$stub"; chmod +x "$stub"
  export SNAP="$TMP/snap-waits.json" GENIUS_CAPTAIN_HOLD="$stub"
  printf '%s' '{"day":{"timezone":"Europe/Berlin"}}' >"$HOMEDIR/genius.config.json"
  rm -f "$HOMEDIR/state/waits-later.json" "$TMP/hold.args"
  local frame='{"items":[],"hands_off":[],"day":"2026-12-04","updated":"2026-12-04T10:00:00Z","frame":{"projects":["BL"],"note":"","set_at":"2026-12-04T10:00:00Z"}}'

  # no frame: everything as before, nothing folded
  echo '{"items":[],"hands_off":[],"day":"2026-12-04"}' >"$HOMEDIR/state/focus.json"
  GENIUS_NOW=$fri py --json | jq_py '
assert len(d["waiting"])==7 and not any(x["muted"] for x in d["waiting"]), "no frame: all rows, none folded"
assert d["later"]=={"count":0,"items":[]}, d["later"]' || fail "waits without a frame"
  # the frame: BL and the rows of no project stay; others fold; the red one stays and is marked
  echo "$frame" >"$HOMEDIR/state/focus.json"
  GENIUS_NOW=$fri py --json | jq_py '
w={x["id"]:x for x in d["waiting"]}
assert [w[i]["muted"] for i in ("bl-hold","bl-merge","no-project")]==[False,False,False], "frame project and no project are in"
assert [w[i]["muted"] for i in ("sh-hold","fo-hold","fo-809")]==[True,True,True], "other projects fold"
assert w["sh-red"]["red"] is True and w["sh-red"]["muted"] is False, "red outside the frame stays visible"
assert not w["sh-hold"]["red"] and not w["bl-hold"]["red"], "a plain wait is not red"
assert len(d["waiting"])==7, "nothing is dropped from the data"' || fail "waits with a frame"
  GENIUS_NOW=$fri py | grep -q '^  ▸ out of focus · 3$' || GENIUS_NOW=$fri py | grep -q '^  ▸ поза фокусом · 3$' || fail "the terminal panel has no folded line"
  GENIUS_NOW=$fri py | grep -q '🔴 .*CI failed on prod' || fail "the terminal panel hides a red wait"
  GENIUS_NOW=$fri py | grep -q 'sh-hold\|SH: макет' && fail "a folded wait is printed on the terminal panel"

  # later: the date words, in the owner's zone; a weekday is the next one, never today
  local until
  until_of() { # until_of <now> <word> [<config json>]: the date `waits later` stored for bl-merge
    [ -z "${3:-}" ] || printf '%s' "$3" >"$HOMEDIR/genius.config.json"
    rm -f "$HOMEDIR/state/waits-later.json"
    GENIUS_NOW=$1 py waits later bl-merge "$2" >/dev/null 2>&1 || { echo "ERR"; return; }
    /usr/bin/python3 -I -c "import json,sys; print(json.load(open(sys.argv[1]))['bl-merge']['until'])" "$HOMEDIR/state/waits-later.json"
  }
  local berlin='{"day":{"timezone":"Europe/Berlin"}}'
  for word in пн mon Mon Monday понеділок "понеділка"; do
    [ "$(until_of $fri "$word" "$berlin")" = 2026-12-07 ] || fail "«$word» on Friday is not Monday 2026-12-07"
  done
  [ "$(until_of $fri завтра)" = 2026-12-05 ] && [ "$(until_of $fri tomorrow)" = 2026-12-05 ] || fail "tomorrow"
  [ "$(until_of $fri 2026-12-09)" = 2026-12-09 ] || fail "an ISO date"
  [ "$(until_of $fri нд)" = 2026-12-06 ] && [ "$(until_of $fri "п'ятниця")" = 2026-12-11 ] && [ "$(until_of $fri fri)" = 2026-12-11 ] ||
    fail "a weekday that is today means next week"
  for fw in sun mon sat; do
    cfg_fw="{\"day\":{\"timezone\":\"Europe/Berlin\",\"first_weekday\":\"$fw\"}}"
    got="$(until_of $fri пн "$cfg_fw")"
    [ "$got" = 2026-12-07 ] || fail "first weekday $fw changes «пн»: $got"
  done
  # the zone and the rollover decide which day it is now: 2026-12-07T03:00Z is Monday 04:00 in Berlin, but still Sunday in UTC
  [ "$(until_of 2026-12-07T03:00:00Z пн "$berlin")" = 2026-12-14 ] || fail "Berlin, Monday 04:00: «пн» is next week"
  [ "$(until_of 2026-12-07T02:00:00Z пн '{"day":{"timezone":"UTC"}}')" = 2026-12-07 ] || fail "UTC, Monday 02:00 is still Sunday: «пн» is today's date"
  [ "$(until_of 2026-12-07T02:00:00Z пн '{"day":{"timezone":"Pacific/Auckland"}}')" = 2026-12-14 ] || fail "Auckland, Monday 15:00"
  [ "$(until_of 2026-12-07T02:00:00Z пн '{"day":{"timezone":"America/Los_Angeles"}}')" = 2026-12-07 ] || fail "Los Angeles, Sunday evening"
  [ "$(until_of 2026-12-07T02:00:00 пн '{"day":{"timezone":"UTC"}}')" = 2026-12-07 ] || fail "a time with no offset is read in the owner's zone"
  [ "$(until_of 2026-12-07T00:30:00Z пн '{"day":{"timezone":"UTC","rollover":"00:00"}}')" = 2026-12-14 ] || fail "rollover 00:00 makes it Monday"
  printf '%s' "$berlin" >"$HOMEDIR/genius.config.json"; rm -f "$HOMEDIR/state/waits-later.json" "$TMP/hold.args"

  # refusals change nothing
  for bad in "колись" "2026-12-04" "2026-12-01" "2026-02-31" ""; do
    GENIUS_NOW=$fri py waits later bl-merge $bad >/dev/null 2>&1 && fail "«$bad» was accepted as a date"
  done
  GENIUS_NOW=$fri py waits later FO-80 пн >/dev/null 2>&1 && fail "a key that names two waits was accepted"
  GENIUS_NOW=$fri py waits later nothing-like-it пн >/dev/null 2>&1 && fail "a key that names no wait was accepted"
  GENIUS_NOW=$fri py waits later bl-merge >/dev/null 2>&1 && fail "no date was accepted"
  [ ! -e "$HOMEDIR/state/waits-later.json" ] && [ ! -e "$TMP/hold.args" ] || fail "a refused command wrote something"

  # a captain hold goes through fm-captain-hold.sh hold --until; its reason is kept; a failing hold stores nothing
  GENIUS_NOW=$fri py waits later FO-808 пн >/dev/null || fail "later by a key of the title"
  grep -q '^hold fo-hold --reason A чи B --until 2026-12-07$' "$TMP/hold.args" || fail "the hold command: $(cat "$TMP/hold.args")"
  printf '#!/bin/sh\nexit 3\n' >"$stub"
  GENIUS_NOW=$fri py waits later sh-hold пн >/dev/null 2>&1 && fail "a failed hold was reported as done"
  /usr/bin/python3 -I -c "import json,sys; d=json.load(open(sys.argv[1])); assert 'sh-hold' not in d, d" "$HOMEDIR/state/waits-later.json" || fail "a failed hold was stored"
  printf '#!/bin/sh\necho "$@" >>"%s"\n' "$TMP/hold.args" >"$stub"
  GENIUS_NOW=$fri py waits later bl-merge 2026-12-08 >/dev/null || fail "later for a merge"
  [ "$(grep -c . "$TMP/hold.args")" = 1 ] || fail "a merge went through the captain hold"

  # until its date a deferred wait is not in the block; it is counted in the grey line; on the date it is back
  GENIUS_NOW=$fri py --json | jq_py '
ids=[x["id"] for x in d["waiting"]]
assert "fo-hold" not in ids and "bl-merge" not in ids and "sh-hold" in ids, ids
assert d["later"]["count"]==2 and sorted(x["id"] for x in d["later"]["items"])==["bl-merge","fo-hold"], d["later"]
assert d["later"]["items"][0]["until"]=="2026-12-07", "nearest date first"' || fail "a deferred wait is still in the block"
  GENIUS_NOW=$fri py | grep -q '⏸ .* · 2$' || fail "the terminal panel has no grey line"
  GENIUS_NOW=2026-12-07T08:00:00Z py --json | jq_py '
ids=[x["id"] for x in d["waiting"]]
assert "fo-hold" in ids and "bl-merge" not in ids, "fo-hold is due Monday, the merge waits until the 8th: %s" % ids
assert [x["id"] for x in d["later"]["items"]]==["bl-merge"], d["later"]' || fail "a wait did not come back on its date"
  GENIUS_NOW=2026-12-09T08:00:00Z py --json | jq_py 'assert d["later"]["count"]==0 and "bl-merge" in [x["id"] for x in d["waiting"]], d' || fail "nothing is deferred after the dates"
  GENIUS_NOW=$fri py waits | grep -q 'bl-merge' || fail "waits list"
  # a captain hold the snapshot itself calls dated is counted too, once
  /usr/bin/python3 -I -c "
import json,sys; d=json.load(open(sys.argv[1])); d['backlog']['records'].append({'id':'dated','title':'Датоване','captain_actionable':False,'hold_bucket':'dated','hold_until':'2026-12-10','repo':'shop'}); json.dump(d,open(sys.argv[1],'w'))" "$TMP/snap-waits.json"
  GENIUS_NOW=$fri py --json | jq_py 'assert d["later"]["count"]==3 and "dated" in [x["id"] for x in d["later"]["items"]], d["later"]' || fail "a dated hold of the snapshot is not counted"
  unset SNAP GENIUS_CAPTAIN_HOLD
  rm -f "$HOMEDIR/state/focus.json" "$HOMEDIR/state/waits-later.json" "$HOMEDIR/genius.config.json"
  pass "waits: the frame folds other projects, red and rowless waits stay; «later» (weekday, tomorrow, date; zone, rollover, first weekday) hides a wait until its date and brings it back; a hold goes through fm-captain-hold.sh --until; refusals change nothing"
}

test_broken_snapshot() {
  echo 'not json' >"$TMP/bad.json"
  GENIUS_HOME="$HOMEDIR" GENIUS_PANEL_SNAPSHOT="$TMP/bad.json" /usr/bin/python3 -I "$CODE/bin/lib/panel.py" --json | jq_py '
assert d["waiting"]==[] and d["tickets"]==[] and "focus" in d' || fail "a broken snapshot broke the panel"
  pass "a broken source leaves its sections empty, the panel stands"
}

# A stand-in for bin/heavy: `--json` prints $TMP/heavy.out and exits with $TMP/heavy.code.
fake_heavy() {
  printf '%s' "$1" >"$TMP/heavy.out"; printf '%s' "${2:-0}" >"$TMP/heavy.code"
  cat >"$TMP/heavy" <<SH
#!/bin/sh
[ "\$1" = "--json" ] || exit 9
cat "$TMP/heavy.out"; exit \$(cat "$TMP/heavy.code")
SH
  chmod +x "$TMP/heavy"
}

test_heavy() {
  local now; now="$(date +%s)"
  echo '{"heavy": "'"$TMP/heavy"'"}' >"$HOMEDIR/config/panel.json"
  fake_heavy '{"holder": null, "holders": [{"pid": 1, "who": "bl-feat", "cmd": "env CI=1 /usr/local/bin/npx playwright test --workers=1", "since": '"$((now - 600))"', "pool": "main"},
   {"pid": 2, "who": "ae-db", "cmd": "pg_ctl start", "since": '"$((now - 60))"', "pool": "pg"}],
   "waiting": [{"pid": 3, "who": "shop-ui", "cmd": "npm run build", "since": '"$((now - 300))"', "pool": "main"},
   {"pid": 4, "who": "dev-fix", "cmd": "jest", "since": '"$((now - 86400 - 120))"', "pool": "main", "priority": true}],
   "ml": [], "slots": 1, "pg_slots": 2, "quiet": ["", ""]}'
  py --json | jq_py '
q=d["heavy"]
assert q["ok"] and q["stop"] is None and q["slots"]==1 and q["free"]==0 and q["pg_free"]==1, q
assert [(h["who"],h["pool"]) for h in q["holders"]]==[("bl-feat","main"),("ae-db","pg")], q["holders"]
assert q["holders"][0]["cmd"]=="playwright test --workers=1", q["holders"][0]
assert [x["who"] for x in q["waiting"]]==["shop-ui","dev-fix"] and q["waiting"][1]["priority"], q["waiting"]
from datetime import datetime, timezone
age=(datetime.now(timezone.utc)-datetime.fromisoformat(q["waiting"][1]["since"].replace("Z","+00:00"))).total_seconds()
assert 60 < age < 600, age
assert d["errors"]==[], d["errors"]' || fail "heavy: holders and waiters $(py --json | jq_py 'print(d["heavy"])')"
  fake_heavy '{"holder": null, "holders": [], "waiting": [], "ml": [], "slots": 2, "pg_slots": 2, "quiet": ["", ""]}'
  py --json | jq_py 'q=d["heavy"]; assert q["ok"] and q["holders"]==[] and q["waiting"]==[] and q["stop"] is None and q["free"]==2, q' || fail "heavy: empty queue"
  fake_heavy '{"holders": [], "waiting": [{"pid": 3, "who": "shop-ui", "cmd": "npm run build", "since": '"$now"', "pool": "main"}],
   "ml": [{"pid": 7, "gb": 14.2, "cmd": "/opt/venv/bin/python train.py --model qwen"}], "slots": 0, "pg_slots": 0, "quiet": ["", ""]}'
  py --json | jq_py 'q=d["heavy"]; assert q["ok"] and q["slots"]==0 and q["stop"]=={"kind":"ml","what":"python train.py --model qwen","gb":14.2}, q' || fail "heavy: model work"
  fake_heavy '{"holders": [], "waiting": [], "ml": [], "slots": 0, "pg_slots": 0, "quiet": ["daily", "11:30"]}'
  py --json | jq_py 'q=d["heavy"]; assert q["stop"]=={"kind":"quiet","what":"daily","until":"11:30"}, q' || fail "heavy: quiet window"
  fake_heavy 'not json'
  py --json | jq_py 'q=d["heavy"]; assert q=={"ok": False, "why": "heavy --json: unreadable answer"}, q
assert "focus" in d and "waiting" in d' || fail "heavy: unreadable answer broke the panel"
  fake_heavy '' 3
  py --json | jq_py 'assert d["heavy"]=={"ok": False, "why": "heavy --json: exit 3"}, d["heavy"]' || fail "heavy: failed exit"
  echo '{"heavy": "'"$TMP/no-such-heavy"'"}' >"$HOMEDIR/config/panel.json"
  py --json | jq_py 'q=d["heavy"]; assert not q["ok"] and q["why"].endswith("not found"), q
assert "focus" in d' || fail "heavy: missing source broke the panel"
  echo '{"tags": {"shop": "🛒 SH", "blog-nextjs": "🌐 BL"}}' >"$HOMEDIR/config/panel.json"
  pass "heavy: holders (pg marked) and waiters with real minutes, an empty queue, no slots for model work or the quiet window; a missing or broken heavy leaves one grey line, the panel stands"
}

test_install() {
  cat >"$HERDR_DIR/layouts/main.json" <<'JSON'
{"id": "root", "type": "row", "children": [
 {"id": "sidebar", "type": "column", "children": [{"id": "sidebar-lists", "type": "column", "children": [
   {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
   {"id": "agents", "type": "block", "content": {"mod": "agents"}}]}]},
 {"id": "work", "type": "column", "children": [{"id": "status", "type": "block", "content": {"mod": "workspace-status"}}]}]}
JSON
  cat >"$HERDR_DIR/layouts/genius.json" <<'JSON'
{"id": "root", "type": "row", "children": [
 {"id": "sidebar", "type": "column", "children": [{"id": "sidebar-lists", "type": "column", "children": [
   {"id": "spaces", "type": "block", "size": {"weight": 1}, "content": {"mod": "genius-spaces"}},
   {"id": "agents", "type": "block", "content": {"mod": "agents"}},
   {"id": "genius-requests", "type": "block", "content": {"mod": "genius-status", "props": {"section": "requests"}}}]}]},
 {"id": "work", "type": "column", "children": [{"id": "status", "type": "block", "content": {"mod": "genius-footer"}}]}]}
JSON
  py install --layout --dry-run >/dev/null || fail "dry run failed"
  [ -e "$HERDR_DIR/mods/genius-status" ] && fail "dry run wrote the mod"
  mkdir -p "$HERDR_DIR/mods/genius-status"
  py install >/dev/null 2>&1 && fail "install wrote over a mod that is not ours"
  [ -e "$HERDR_DIR/mods/genius-status/main.js" ] && fail "a refused install wrote files"
  echo '{"root": "/old/genius-ai"}' >"$HERDR_DIR/mods/genius-status/root.json"
  echo '// old mod' >"$HERDR_DIR/mods/genius-status/main.js"
  mkdir -p "$HERDR_DIR/mods/genius-status/avatar"; echo x >"$HERDR_DIR/mods/genius-status/avatar/idle.png"; echo x >"$HERDR_DIR/mods/genius-status/avatar/talk.webp"
  mkdir -p "$TMP/old/data/projects/shop" "$TMP/old/data/projects/_template"
  echo '{"tag": "🛒 SH"}' >"$TMP/old/data/projects/shop/project.json"
  mkdir -p "$TMP/old/data/projects/fo" "$TMP/old/data/projects/store"
  printf 'JIRA_API_TOKEN=secret\nJIRA_URL=https://site.atlassian.net/\n' >"$TMP/old/jira.env"
  echo '{"tag": "🔥 FO", "tracker": {"type": "jira", "keys": ["FO", "DOC"], "env_file": "'"$TMP/old/jira.env"'"}}' >"$TMP/old/data/projects/fo/project.json"
  echo '{"tracker": {"type": "jira", "keys": ["STORE"], "url": "https://store.atlassian.net"}}' >"$TMP/old/data/projects/store/project.json"
  echo '{"tag": "X"}' >"$TMP/old/data/projects/_template/project.json"
  mkdir -p "$TMP/old/bin"; printf '#!/bin/sh\n' >"$TMP/old/bin/heavy"; chmod +x "$TMP/old/bin/heavy"
  echo '{}' >"$HOMEDIR/config/panel.json"
  py install --layout --tags-from "$TMP/old" >/dev/null || fail "install over the old mod (root.json → old genius-ai) failed"
  for f in main.js model.js mod.json; do cmp -s "$ROOT/herdr/genius-status/$f" "$HERDR_DIR/mods/genius-status/$f" || fail "$f not copied"; done
  [ -e "$HERDR_DIR/mods/genius-status/avatar" ] && fail "the old in-shelf avatar art stayed in the mod"
  jq_py 'assert d["root"]==sys.argv[1]' "$HOMEDIR" <"$HERDR_DIR/mods/genius-status/root.json" || fail "root.json"
  jq_py 'assert d["tags"]=={"fo": "🔥 FO", "shop": "🛒 SH"}, d' <"$HOMEDIR/config/panel.json" || fail "tags not imported"
  jq_py 'assert d["jira"]=={"FO": "https://site.atlassian.net", "DOC": "https://site.atlassian.net", "STORE": "https://store.atlassian.net"}, d
assert "secret" not in json.dumps(d)' <"$HOMEDIR/config/panel.json" || fail "Jira keys not imported"
  jq_py 'assert d["heavy"]==sys.argv[1], d' "$TMP/old/bin/heavy" <"$HOMEDIR/config/panel.json" || fail "heavy not imported"
  mkdir -p "$TMP/old2/data/projects"
  cp "$HOMEDIR/config/panel.json" "$TMP/cfg-keep.json"; echo '{}' >"$HOMEDIR/config/panel.json"
  py install --tags-from "$TMP/old2" >/dev/null || fail "install from a folder with no heavy failed"
  jq_py 'assert "heavy" not in d, d' <"$HOMEDIR/config/panel.json" || fail "heavy written with no executable bin/heavy"
  mkdir -p "$TMP/old2/bin"; printf '#!/bin/sh\n' >"$TMP/old2/bin/heavy"; chmod -x "$TMP/old2/bin/heavy"
  py install --tags-from "$TMP/old2" >/dev/null || fail "install from a folder with a plain bin/heavy failed"
  jq_py 'assert "heavy" not in d, d' <"$HOMEDIR/config/panel.json" || fail "heavy written for a bin/heavy that is not executable"
  cp "$TMP/cfg-keep.json" "$HOMEDIR/config/panel.json"
  compgen -G "$HERDR_DIR/layouts/genius.json.bak-*" >/dev/null || fail "old layout not kept"
  jq_py '
def find(n,i):
  if n.get("id")==i: return n
  for c in n.get("children",[]):
    h=find(c,i)
    if h: return h
lists=find(d,"sidebar-lists")["children"]
assert [c["id"] for c in lists]==["spaces","tree","heavy","done"] and lists[0]["content"]["mod"]=="genius-spaces", lists
w=[c["size"]["weight"] for c in lists]; share=lambda i: w[i]/sum(w)
assert 0.25<=share(0)<=0.30 and 0.20<=share(1)<=0.25, w
assert lists[1]["content"]=={"mod":"genius-status","props":{"section":"tree"}}, lists[1]
assert lists[2]["content"]=={"mod":"genius-status","props":{"section":"heavy"}}, lists[2]
assert find(d,"status")["content"]["mod"]=="genius-footer"
assert find(d,"genius-panel")["content"]=={"mod":"genius-status","props":{"section":"panel"}}
assert d["children"][-1]["id"]=="genius"
' <"$HERDR_DIR/layouts/genius.json" || fail "layout"
  py install >/dev/null || fail "a second install refused its own mod"
  pass "install: replaces the old mod, moves root.json from the old genius-ai to here, keeps spaces (25-30 % of the height) and the footer, adds the tree of who works (20-25 %), the heavy queue under it, the day's done work under it, and the panel column; tags and Jira keys come from the old project.json, heavy from its executable bin/heavy"
}

test_node_model_and_view() {
  command -v node >/dev/null 2>&1 || { pass "node model (skipped: no node)"; return; }
  local mods="$TMP/node_modules"
  mkdir -p "$mods/gpui-kit" "$mods/gpui-base" "$mods/herdr" "$TMP/mod"
  cp "$ROOT/herdr/genius-status/main.js" "$ROOT/herdr/genius-status/model.js" "$TMP/mod/"
  local kit="${HERDR_APP_HOME:-$HOME/.config/herdr-app}/gpui-kit.d.ts" known="$TMP/methods.json"
  if [ -f "$kit" ]; then
    /usr/bin/python3 -I -c 'import json,re,sys; print(json.dumps(sorted(set(re.findall(r"^\s+(\w+)<Self extends Element>", open(sys.argv[1]).read(), re.M)))))' "$kit" >"$known"
  else
    echo '[]' >"$known"
  fi
  cat >"$mods/gpui-kit/package.json" <<'JSON'
{"name": "gpui-kit", "type": "module", "main": "index.js"}
JSON
  cat >"$mods/gpui-kit/index.js" <<JSON
import { readFileSync } from "node:fs";
const known = new Set(JSON.parse(readFileSync("$known", "utf8")));
export const used = new Set();
// div() and its builders: every call is recorded; child/children keep the tree, when() runs its branch.
export function div() {
  const node = { kids: [] };
  const self = new Proxy(node, { get(t, k) {
    if (k === "kids") return t.kids;
    if (k === "then") return undefined;
    return (...a) => {
      used.add(String(k));
      if (k === "child") t.kids.push(a[0]);
      if (k === "children") t.kids.push(...a[0]);
      if (k === "when" && a[0]) a[1](self);
      return self;
    };
  } });
  return self;
}
// image() and svg() build the same kind of node as div(): a picture is a leaf of the tree.
export const image = () => div();
export const svg = () => div();
export class View {}
export const unknown = () => [...used].filter((m) => known.size && !known.has(m) && !["child", "children", "when"].includes(m));
JSON
  echo '{"name": "gpui-base", "type": "module", "main": "index.js"}' >"$mods/gpui-base/package.json"
  echo 'import { div } from "gpui-kit"; export const v_flex = div; export const h_flex = div;' >"$mods/gpui-base/index.js"
  echo '{"name": "herdr", "type": "module", "main": "index.js"}' >"$mods/herdr/package.json"
  cat >"$mods/herdr/index.js" <<'JSON'
export const state = { "genius.waits.open": true };
export const exec = async () => ({ code: 0, stdout: "{}", stderr: "" });
export const readTextFile = async () => null; export const watchFolder = () => new Promise(() => {});
export const appHome = () => "/nowhere"; export const run = () => null; export const notify = () => null;
export const theme = () => new Proxy({}, { get: (_t, k) => `#${String(k)}` });
export const shared = (k) => state[k]; export const setShared = (k, v) => { state[k] = v; return null; };
export const props = () => ({ section: "panel" }); export const checking = () => true;
export const agents = () => [{ address: "t9", pane: "p9", status: "blocked", seq: 2, title: "worker", space_name: "S" },
  { address: "t8", pane: "p8", status: "working", seq: 1, title: "busy", space_name: "S" }];
export const terminals = () => []; export const panes = () => [{ pane: "p9", cwd: "/x" }];
export const spaces = () => state.spaces ?? [];
JSON
  py --json >"$TMP/panel.json" || fail "panel json for node"
  cat >"$TMP/mod/run.mjs" <<'JSON'
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as m from "./model.js";
import Panel from "./main.js";
import { state } from "herdr";
import { unknown } from "gpui-kit";
const w = m.words("uk");
const p = JSON.parse(readFileSync(process.argv[2], "utf8"));
const now = Date.parse("2026-12-03T12:00:00Z");
assert.equal(m.age("2026-12-03T11:30:00Z", w, now), "30 хв");
assert.equal(m.age("2026-12-03T07:00:00Z", w, now), "5 год");
assert.equal(m.age("2026-12-01T07:00:00Z", w, now), "2 д");
assert.equal(m.age(null, w, now), "");
const rows = m.waitingRows(p, w, now);
assert.deepEqual(rows.map((r) => r.id), ["old-hold", "pr-hold", "new-hold", "w-merge"]);
assert.equal(rows[3].mark, "🔀"); assert.equal(rows[3].question, "мерж");
assert.ok(m.clip("а ".repeat(200), 140).length <= 140);
assert.deepEqual(m.ticketRows({ tickets: [{ key: "FO-1", kind: "jira", url: "https://a/browse/FO-1", title: "Т" }, { key: "x", kind: "pr", url: "" }] }),
  [{ key: "FO-1", url: "https://a/browse/FO-1", title: "Т", mark: "🎫" }]);
assert.deepEqual(m.ticketRows({}), []);
assert.match(m.doneRows(p, w).hours, /^⏱ затрекано — \/ 8h$/);
assert.match(m.doneRows({ hours: { tracked: 5.55, target: 8 } }, w).hours, /5\.6 \/ 8h/);
assert.deepEqual(m.requestRows([{ status: "done", seq: 1 }, { status: "working" }, { status: "blocked", seq: 0 }]).map((r) => r.agent.status), ["blocked", "done"]);
assert.deepEqual(m.newWaits(null, p), []);
assert.deepEqual(m.newWaits({ waiting: p.waiting.slice(1) }, p).map((x) => x.id), ["old-hold"]);
assert.equal(m.focusRows({ focus: { items: [], hands_off: [] } }, w).empty, true);
{
  const nd = m.focusRows({ focus: { items: [], hands_off: [], today: "2026-12-04" } }, w);
  assert.equal(nd.empty, true); assert.equal(nd.new_day, "Новий день — рамка не задана · 2026-12-04");
  assert.equal(m.focusRows({ focus: { items: [{ text: "x" }], stale: true } }, w).yesterday, "вчорашній");
  assert.equal(m.focusRows({ focus: { items: [{ text: "x" }] } }, w).yesterday, "");
  const fr = m.focusRows({ focus: { items: [], hands_off: [], frame: { projects: ["BL", "SH"], note: "відпустка" } } }, w);
  assert.equal(fr.empty, false); assert.equal(fr.frame, "🧭 рамка: BL · SH (відпустка)");
  const fz = m.framed([{ id: 1 }, { id: 2, muted: true }, { id: 3 }, { id: 4, muted: true }]);
  assert.deepEqual(fz.map((r) => r.id), [1, 3, 2, 4]); assert.equal(fz[2].outside_first, 2); assert.equal(fz[3].outside_first, undefined);
  assert.equal(m.framed([{ id: 1 }]).length, 1);
  assert.equal(m.framed([{ id: 1 }, { id: 2 }])[0].outside_first, undefined);
}
// the view renders every section from real panel data, using only methods gpui-kit has
const v = new Panel(); v.section = "panel"; v.root = "/r"; v.lang = "uk"; v.fold = { requests: false };
state["genius.panel"] = { panel: { ...p, tickets: [{ key: "STORE-441", kind: "jira", url: "https://store.atlassian.net/browse/STORE-441", title: "головний" }], focus: { items: [{ text: "Ф", done: false }, { text: "Г", done: true }], hands_off: ["не чіпаємо"], age_days: 4 } }, at: 1 };
const flat = (n, out = []) => { if (n && typeof n === "object") { for (const k of n.kids ?? []) flat(k, out); } else if (n != null) out.push(String(n)); return out; };
const text = flat(v.render()).join("\n");
for (const s of ["🎯 Фокус", "🚫 не чіпаємо", "🙋 Чекає на тебе", "🎫 Тікети сесії", "STORE-441", "головний", "фокус старий: 4 д"]) assert.ok(text.includes(s), `missing «${s}»`);
assert.ok(!text.includes("Requests"), "the Requests block is back in the right panel");
{ v.section = "requests"; const rq = flat(v.render()).join("\n"); v.section = "panel";
  for (const s of ["Requests", "чекає відповіді координатора"]) assert.ok(rq.includes(s), `section requests: missing «${s}»`); }
{
  const out = p.waiting.length - 1;
  state["genius.panel"] = { panel: { ...p, focus: { items: [{ text: "Вчорашня справа", done: false }], hands_off: [], stale: true, today: "2026-12-04",
    frame: { projects: ["BL"], note: "відпустка" } }, waiting: p.waiting.map((x, i) => ({ ...x, muted: i > 0 })) }, at: 1 };
  const ft = flat(v.render()).join("\n");
  for (const s2 of ["вчорашній", "Вчорашня справа", "🧭 рамка: BL (відпустка)", `поза фокусом · ${out}`]) assert.ok(ft.includes(s2), `frame view: missing «${s2}» in ${ft}`);
  // the rows of other projects are folded: their titles are not on the shelf until the line is opened
  assert.ok(!ft.includes("Нове питання") && !ft.includes("З PR"), `folded rows are on the shelf: ${ft}`);
  v.fold["w-out"] = true;
  const fo = flat(v.render()).join("\n");
  assert.ok(fo.includes("Нове питання") && fo.includes("З PR") && fo.includes(`поза фокусом · ${out}`), `opened line shows no rows: ${fo}`);
  v.fold["w-out"] = false;
  // red outside the frame is not muted by panel.py, so it is a row of the shelf, marked 🔴; the grey line counts what is put aside
  const rp = { ...p, focus: { items: [], hands_off: [], today: "2026-12-04", frame: { projects: ["BL"] } },
    waiting: [{ ...p.waiting[0], muted: false, red: true, text: "Прод впав" }, { ...p.waiting[1], muted: true }, { ...p.waiting[2], muted: false }],
    later: { count: 2, items: [{ id: "a", text: "FO-808", tag: "🅰️ FO", until: "2026-12-07" }, { id: "b", text: "x", tag: "", until: "2026-12-08" }] } };
  const sm = m.waitingSummary(rp, w);
  assert.deepEqual([sm.inside, sm.outside, sm.outside_label, sm.later_label], [2, 1, "поза фокусом · 1", "відкладено · 2"]);
  assert.match(sm.later_tip, /FO-808 · до 2026-12-07/);
  assert.deepEqual(m.waitingRows(rp, w, now).map((r) => [r.text, r.mark]).slice(0, 1), [["Прод впав", "🔴"]]);
  assert.equal(m.waitingRows({ ...rp, waiting: rp.waiting.map((x) => ({ ...x, muted: false })) }, w, now).length, 3);
  assert.equal(m.waitingSummary({ waiting: p.waiting }, w).outside_label, ""); assert.equal(m.waitingSummary({ waiting: p.waiting }, w).later_label, "");
  state["genius.panel"] = { panel: rp, at: 1 };
  const rt = flat(v.render()).join("\n");
  for (const s3 of ["🔴", "Прод впав", "поза фокусом · 1", "⏸ відкладено · 2"]) assert.ok(rt.includes(s3), `red/later view: missing «${s3}» in ${rt}`);
  assert.deepEqual(m.waitingRows(rp, w, now, true).length, 3);
  state["genius.panel"] = { panel: { ...p, focus: { items: [{ text: "Вчорашня справа", done: false }], hands_off: [], stale: true, today: "2026-12-04",
    frame: { projects: ["BL"], note: "відпустка" } }, waiting: p.waiting.map((x, i) => ({ ...x, muted: i > 0 })) }, at: 1 };
  state["genius.panel"] = { panel: { ...p, focus: { items: [], hands_off: [], today: "2026-12-04" } }, at: 1 };
  assert.ok(flat(v.render()).join("\n").includes("Новий день — рамка не задана · 2026-12-04"));
  state["genius.panel"] = { panel: { ...p, tickets: [{ key: "STORE-441", kind: "jira", url: "https://store.atlassian.net/browse/STORE-441", title: "головний" }], focus: { items: [{ text: "Ф", done: false }, { text: "Г", done: true }], hands_off: ["не чіпаємо"], age_days: 4 } }, at: 1 };
}
assert.deepEqual(unknown(), [], `not in gpui-kit: ${unknown()}`);
// the avatar: its own window (opened and closed by the 🧑/👤 of the footer); a new wait is said while it is open
{
  const ap = { waiting: [
    { id: "a", kind: "hold", project: "shop", tag: "🛍 SHOP", text: "🔥 Яку обкладинку брати", since: "2026-12-05T10:00:00Z" },
    { id: "b", kind: "merge", project: "shop", tag: "", text: "x".repeat(120), since: "2026-12-06T10:00:00Z" },
    { id: "c", kind: "hold", project: "blog", text: "Прод впав", red: true, since: "2026-12-07T09:00:00Z" },
    { id: "d", kind: "hold", project: "other", text: "поза рамкою", muted: true, since: "2026-12-01T09:00:00Z" } ] };
  assert.equal(m.newWaitPhrase, undefined, "the panel says new waits itself again: bin/genius nudge owns the phrases");
  assert.deepEqual([m.avatarState({ code: 0, stdout: "on\n" }), m.avatarState({ code: 0, stdout: "off\n" }), m.avatarState({ code: 1, stdout: "on" }),
    m.avatarState(null)], ["on", "off", "off", "off"]);
  // the shelf is hidden until the footer's 🙋 N opens it, avatar or not
  state["genius.waits.open"] = false; v.section = "panel"; state["genius.panel"] = { panel: ap, at: 1 };
  { const ht = flat(v.render()).join("\n"); assert.ok(!ht.includes("Яку обкладинку брати"), `the shelf shows while closed: ${ht}`); }
  state["genius.waits.open"] = true;
  { const tk = { ...ap, tickets: [{ key: "STORE-441", kind: "jira", url: "https://x/browse/STORE-441", title: "т" }] };
    state["genius.panel"] = { panel: tk, at: 1 };
    v.avatar = "on"; assert.ok(!flat(v.render()).join("\n").includes("STORE-441"), "tickets show with the avatar open");
    { const dk = flat(v.render()).join("\n"); assert.ok(dk.includes("🎯") && dk.indexOf("🎯") < dk.indexOf("Прод впав"), `focus is not pinned above the rest with the avatar: ${dk}`); }
    state["genius.panel"] = { panel: { ...tk, feed: [{ at: "2026-12-08T09:00:00Z", kind: "you", project: "web", tag: "🌐 WEB", text: "PR готовий", url: "https://x/pull/1", key: "o1" },
      { at: "2026-12-08T08:00:00Z", kind: "done", project: "", tag: "", text: "Зроблено", url: null, key: "d0" }] }, at: 1 };
    { const fd = flat(v.render()).join("\n"); assert.ok(fd.includes("📜 Стрічка дня") && fd.includes("PR готовий") && fd.includes("Зроблено"), `feed: ${fd}`); }
    assert.deepEqual(m.feedRows(state["genius.panel"].panel).map((r) => [r.mark, r.loud]), [["🙋", true], ["✅", false]]);
    assert.equal(m.feedRows(state["genius.panel"].panel, { o1: true })[0].loud, false);
    assert.equal(m.feedRows({ feed: [{ at: "2026-12-08T09:00:00Z", kind: "you", text: "x", key: "o2", seen: true }] })[0].loud, false);
    { const ap2 = { feed: [{ at: "2026-12-08T10:00:00Z", kind: "event", text: "PR", key: "o9", new: true }, { at: "2026-12-08T09:00:00Z", kind: "away", text: "відійшов о 11:00 · повернувся о 12:10", key: "away1" }] };
      assert.deepEqual(m.feedRows(ap2).map((r) => [r.fresh, r.away]), [[true, false], [false, true]]);
      state["genius.panel"] = { panel: { ...state["genius.panel"].panel, feed: ap2.feed }, at: 1 };
      assert.ok(flat(v.render()).join("\n").includes("відійшов о 11:00 · повернувся о 12:10"), "the away line is missing"); }
    state.spaces = [{ id: "s1", name: "🌐 WEB", active: true, status: "working" }, { id: "s2", name: "🛍 SHOP", active: false, status: "blocked" }, { id: "s3", name: "blog", status: null }];
    { const tm = flat(v.render()).join("\n"); assert.ok(tm.includes("👥 Команда") && tm.includes("🌐 WEB") && tm.includes("🛍 SHOP") && tm.includes("blog"), `team: ${tm}`); }
    { const tr = m.teamRows(state.spaces, [{ space: "s2", status: "blocked", tab_name: "shop-b", program: { name: "Claude Code" } }, { space: "s1", status: "working", title: "web" }], w);
      assert.deepEqual(tr.map((r) => [r.name, r.color, r.agents, r.asks]), [["🌐 WEB", "working", 1, 0], ["🛍 SHOP", "blocked", 1, 1], ["blog", "dim", 0, 0]]);
      assert.ok(tr[1].tip.includes("Claude Code · shop-b · питає"), tr[1].tip); }
    state.spaces = undefined;
    v.avatar = "off"; assert.ok(!flat(v.render()).join("\n").includes("📜"), "the feed shows without the avatar");
    v.avatar = "on";
    v.avatar = "off"; assert.ok(flat(v.render()).join("\n").includes("STORE-441"), "tickets are gone without the avatar");
    v.avatar = undefined; state["genius.panel"] = { panel: ap, at: 1 }; }
  v.section = "panel"; v.lang = "uk"; state["genius.panel"] = { panel: ap, at: 1 };
  for (const st of [undefined, "on", "off"]) {
    v.avatar = st;
    const lt = flat(v.render()).join("\n");
    assert.ok(!lt.includes("✦") && !lt.includes("👤") && !lt.includes("🧑"), `the avatar chip is back in «Waits for you» (${st}): ${lt}`);
    assert.ok(lt.includes("Яку обкладинку брати") && lt.includes("Прод впав"), `the list is gone with the avatar ${st}: ${lt}`);
    assert.ok(!lt.includes("☰"), `the old list/avatar switch is back: ${lt}`);
  }
  assert.equal(v.toggleAvatar, undefined, "the panel toggles the avatar again");
  assert.equal(m.words("uk").avatar_open, undefined);
  assert.equal(v.avatarOn(), false); v.avatar = "on"; assert.equal(v.avatarOn(), true);
  v.avatar = undefined;
  assert.equal(m.avatarSummary, undefined, "the in-shelf avatar is back");
  assert.deepEqual(unknown(), [], `not in gpui-kit: ${unknown()}`);
}
for (const sec of ["done", "requests", "tree"]) { v.section = sec; assert.ok(flat(v.render()).length > 0); }
// the day's done work lives in the left column; the right panel has no done shelf and no tracked hours anywhere
v.section = "panel"; assert.ok(!flat(v.render()).join("\n").includes("Done today"));
assert.ok(!text.includes("В роботі"), "the In work shelf is back");
assert.ok(!text.includes("Довгі операції") && !text.includes("живих операцій"), "the Long operations shelf is back");
assert.equal(m.opsRows, undefined, "opsRows is back");
assert.equal(m.words("en").ops, undefined);
assert.deepEqual([m.waitLabel({ what: "waits for CI", minutes: 12 }), m.waitLabel({ what: "deploy", minutes: 5 }), m.waitLabel({ what: "waits for heavy", minutes: 75 }), m.waitLabel(null)],
  ["waits for CI · 12m", "deploy · 5m", "waits for heavy · 1h15m", ""]);
{
  const tr = m.treeRows({ tree: { name: "c", children: [{ id: "genius-a", state: "paused", wait: { what: "waits for CI", minutes: 12 } }, { id: "genius-b", state: "working", wait: null }] } }, w);
  assert.deepEqual(tr.kids.map((k) => k.wait), ["waits for CI · 12m", ""]);
  v.section = "tree";
  state["genius.panel"] = { panel: { ...p, tree: { name: "c", children: [{ id: "genius-a", state: "paused", wait: { what: "waits for CI", minutes: 12 }, harness: "", model: "" }, { id: "genius-b", state: "working", wait: null, harness: "", model: "" }] } }, at: 1 };
  const tt = flat(v.render()).join("\n");
  assert.ok(tt.includes("⏳ waits for CI · 12m"), tt); assert.equal(tt.split("⏳").length, 2, tt);
  v.section = "panel"; state["genius.panel"] = { panel: p, at: 1 };
}
state["genius.panel"] = { panel: { ...p, tickets: [] }, at: 1 };
assert.ok(flat(v.render()).join("\n").includes("у сесії ще немає тікетів"), "no empty-tickets note");
v.section = "done"; const doneText = flat(v.render()).join("\n");
assert.ok(doneText.includes("Done today") && !doneText.includes("⏱"), doneText);
// 🏋 the heavy queue under Who works: holders, waiters, why it stands; an empty queue and a dead source are one grey line
const en = m.words("en");
const q = { ok: true, holders: [{ who: "bl-feat", cmd: "playwright test", since: "2026-12-03T11:50:00Z", pool: "main" }, { who: "ae-db", cmd: "pg_ctl start", since: "2026-12-03T11:59:00Z", pool: "pg" }],
  waiting: [{ who: "shop-ui", since: "2026-12-03T11:55:00Z", pool: "main", priority: false }], slots: 1, pg_slots: 2, free: 0, pg_free: 1, stop: null };
const hq = m.heavyRows({ heavy: q }, en, now);
assert.deepEqual(hq.holders.map((h) => [h.who, h.pg, h.age]), [["bl-feat", false, "10 min"], ["ae-db", true, "1 min"]]);
assert.deepEqual(hq.waiting.map((x) => [x.who, x.age]), [["shop-ui", "5 min"]]);
assert.equal(hq.reason, "free slots 0 of 1"); assert.equal(hq.count, 1); assert.equal(hq.free, "");
assert.equal(m.heavyRows({ heavy: { ok: true, holders: [], waiting: [], slots: 2, pg_slots: 2, free: 2, pg_free: 2, stop: null } }, en, now).free, "queue free");
const ml = m.heavyRows({ heavy: { ok: true, holders: [], waiting: [{ who: "x", since: "2026-12-03T11:00:00Z", pool: "main" }], slots: 0, pg_slots: 0, free: 0, pg_free: 0, stop: { kind: "ml", what: "python train.py", gb: 14.2 } } }, en, now);
assert.equal(ml.reason, "0 slots: model generation / training · python train.py (14.2 GB)");
assert.equal(m.heavyRows({ heavy: { ok: true, holders: [], waiting: [], slots: 0, stop: { kind: "quiet", what: "daily", until: "11:30" } } }, en, now).reason, "0 slots: quiet window «daily» until 11:30");
assert.equal(m.heavyRows({ heavy: { ok: false, why: "x: not found" } }, en, now).off, "heavy unavailable");
assert.equal(m.heavyRows({}, w, now).off, "heavy недоступний");
v.section = "heavy"; v.lang = "en";
state["genius.panel"] = { panel: { ...p, heavy: q }, at: 1 };
const hvText = flat(v.render()).join("\n");
for (const s of ["🏋 Heavy queue", "bl-feat", "playwright test", "pg", "shop-ui", "free slots 0 of 1"]) assert.ok(hvText.includes(s), `heavy: missing «${s}» in ${hvText}`);
state["genius.panel"] = { panel: { ...p, heavy: { ok: false, why: "gone" } }, at: 1 };
assert.ok(flat(v.render()).join("\n").includes("heavy unavailable"));
assert.deepEqual(unknown(), [], `not in gpui-kit: ${unknown()}`);
console.log("node ok");
JSON
  echo '{"type": "module"}' >"$TMP/mod/package.json"
  ln -s "$mods" "$TMP/mod/node_modules"
  node "$TMP/mod/run.mjs" "$TMP/panel.json" >"$TMP/node.out" 2>&1 || fail "node: $(cat "$TMP/node.out")"
  pass "mod: the model under node, and the view renders all sections with real gpui-kit methods"
}

test_waiting
test_tickets
test_tickets_closed
test_no_ops_block
test_tree_waits
test_done_and_hours
test_done_from_day_command
test_focus
test_frame_and_new_day
test_waits_frame_and_later
test_broken_snapshot
test_heavy
test_install
test_node_model_and_view
