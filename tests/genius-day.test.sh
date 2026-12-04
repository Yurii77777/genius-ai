#!/usr/bin/env bash
# The day's finished work (bin/lib/day.py, the «Done today» shelf of the Herdr panel): the projects come from the
# registry data/projects.md, and the PRs merged today of each one are listed with the lines the Stop hook wrote.
# Runs on a throwaway copy of bin/lib with a fake gh, so no network and no real state is touched.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin/lib" "$TMP/data" "$TMP/state"
cp "$ROOT"/bin/lib/registry.py "$ROOT"/bin/lib/ghuser.py "$ROOT"/bin/lib/dayroll.py "$ROOT"/bin/lib/day.py "$TMP/bin/lib/" 2>/dev/null
cat >"$TMP/data/projects.md" <<'REG'
# Projects

- shop [direct-PR] - acme/shop (added 2026-12-02)
- app-template [direct-PR] - workorg/app-template (added 2026-12-02)
- demo [local-only] - local repo (added 2026-12-02)
REG
DAY="$(date +%Y-%m-%d)"
NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
unset GH_TOKEN

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

# A fake gh: accounts «me» (public repos) and «work» (the private workorg repos need its token); every repo has one PR merged just now, numbered by the repo's length.
# $TMP/gh-mode: «down» = every `pr list` fails, «first» = the first `pr list` of each repo fails.
FAKE="$TMP/fake-gh"
cat >"$FAKE" <<FAKE_GH
#!/usr/bin/env bash
dir="\$(dirname "\$0")"
[ "\$(cat "\$dir/gh-mode" 2>/dev/null)" = slow ] && sleep 8
case "\$1 \$2" in
  "auth status") [ "\$(cat "\$dir/gh-mode" 2>/dev/null)" = noauth ] && exit 1
    echo "  ✓ Logged in to github.com account me (keyring)"; echo "  ✓ Logged in to github.com account work (keyring)" ;;
  "auth token") echo "tok-\$4" ;;
  "repo view") case "\$3" in workorg/*) [ "\${GH_TOKEN:-}" = tok-work ] || exit 1 ;; esac; echo "\${3#*/}" ;;
  "pr list")
    repo=\$4
    echo "\$repo" >>"\$dir/calls"
    mode=\$(cat "\$dir/gh-mode" 2>/dev/null)
    [ "\$mode" = down ] && exit 1
    case "\$repo" in workorg/*) [ "\${GH_TOKEN:-}" = tok-work ] || exit 1 ;; esac
    seen="\$dir/seen-\$(printf %s "\$repo" | tr / _)"
    if [ "\$mode" = first ] && [ ! -e "\$seen" ]; then : >"\$seen"; exit 1; fi
    printf '[{"number":%s,"title":"merged in %s","mergedAt":"$NOW","author":{"login":"me"},"mergedBy":{"login":"me"}},{"number":999,"title":"a teammate","mergedAt":"$NOW","author":{"login":"other"},"mergedBy":{"login":"other"}}]\n' "\${#repo}" "\$repo" ;;
  *) exit 1 ;;
esac
FAKE_GH
chmod +x "$FAKE"
gh_mode() { printf '%s' "$1" >"$TMP/gh-mode"; rm -f "$TMP"/seen-*; }

day_json() { GENIUS_REAL_GH="$FAKE" /usr/bin/python3 -I "$TMP/bin/lib/day.py" day --json; }
has() { /usr/bin/python3 -I -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if any(sys.argv[1] in t for t in d["done_today"]) else 1)' "$1"; }

test_projects_come_from_the_registry() {
  rm -f "$TMP/state/merged-cache.json"
  local out; out="$(day_json)"
  printf '%s' "$out" | has "shop PR #" || fail "shop (first registry line) is not in the day: $out"
  printf '%s' "$out" | has "app-template PR #" || fail "a registry project is missing from the day: $out"
  printf '%s' "$out" | /usr/bin/python3 -I -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)["done_count"] == 2 else 1)' ||
    fail "the local-only project must give no PR: $out"
  pass "the day lists the merged PRs of every project of the registry"
}

test_records_are_listed_once_with_the_pr() {
  printf '{"at":"%s","project":"shop","text":"PR #%s злито в develop","source":"auto"}\n{"at":"%s","project":"demo","text":"голос налаштовано","source":"manual"}\n' \
    "$(date +%Y-%m-%dT%H:%M:%S)" "$(printf 'acme/shop' | wc -c | tr -d ' ')" "$(date +%Y-%m-%dT%H:%M:%S)" >"$TMP/state/done-$DAY.jsonl"
  local out; out="$(day_json)"
  printf '%s' "$out" | has "голос налаштовано" || fail "a hand-written record is gone: $out"
  [ "$(printf '%s' "$out" | grep -o 'PR #9' | wc -l | tr -d ' ')" = 1 ] || fail "a merged PR is listed twice: $out"
  pass "a record that names a merged PR is listed once, as the PR"
}

test_a_record_with_the_same_number_in_another_project_is_kept() {
  rm -f "$TMP/state/merged-cache.json"; gh_mode ok
  # shop's merged PR is #9 (the fake gh numbers it by the repo name's length); a record of demo says #9 too
  printf '{"at":"%s","project":"demo","text":"#9 злито у demo","source":"auto"}\n{"at":"%s","project":"demo","text":"злито https://github.com/acme/shop/pull/9 ще раз","source":"auto"}\n' \
    "$(date +%Y-%m-%dT%H:%M:%S)" "$(date +%Y-%m-%dT%H:%M:%S)" >"$TMP/state/done-$DAY.jsonl"
  local out; out="$(day_json)"
  printf '%s' "$out" | has "#9 злито у demo" || fail "a record of another project was folded into shop's PR #9: $out"
  printf '%s' "$out" | has "ще раз" && fail "a record with shop's full PR URL is listed beside the PR itself: $out"
  pass "a number is the project's own; a full PR URL folds into its repo's PR"
}

test_operations_closed_today_are_in_the_day() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/done-$DAY.jsonl"; gh_mode ok
  printf '[{"id":"o1","project":"shop","what":"Локальна завершена операція","closed":"%sT09:00:00"},{"id":"watch-x","what":"watcher noise","closed":"%sT09:05:00"},{"id":"o0","what":"вчорашня","closed":"2000-01-01T09:00:00"}]\n' "$DAY" "$DAY" >"$TMP/state/operations.closed.json"
  local out; out="$(day_json)"
  printf '%s' "$out" | has "shop Локальна завершена операція" || fail "a closed operation of today is not in the day: $out"
  printf '%s' "$out" | has "watcher noise" && fail "a watcher operation is counted as work: $out"
  printf '%s' "$out" | has "вчорашня" && fail "yesterday's operation is in today: $out"
  rm -f "$TMP/state/operations.closed.json"
  pass "operations closed today (state/operations.closed.json) are part of the day, as in the old shelf"
}

test_a_slow_gh_cannot_hold_the_call_past_the_budget() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/gh-accounts.json" "$TMP/state/done-$DAY.jsonl"; gh_mode ok
  day_json >/dev/null
  /usr/bin/python3 -I -c 'import json,sys
p = sys.argv[1]
c = json.load(open(p))
for v in c.values():
    if isinstance(v, dict):
        v["at"] = 0
json.dump(c, open(p, "w"))' "$TMP/state/merged-cache.json"
  rm -f "$TMP/state/gh-accounts.json"        # the account lookup is slow too
  gh_mode slow
  local t0 t1 out; t0="$(date +%s)"
  out="$(GENIUS_DAY_BUDGET=2 day_json)"; t1="$(date +%s)"
  gh_mode ok
  [ $((t1 - t0)) -lt 7 ] || fail "a slow gh held the call for $((t1 - t0)) s with a 2 s budget"
  printf '%s' "$out" | has "shop PR #" || fail "the last look is gone after a slow gh: $out"
  printf '%s' "$out" | has "застаріле" || fail "no stale mark after a slow gh: $out"
  pass "a slow gh (account lookup, token, list, retry) is cut by one shared deadline; the answer is valid JSON with the old rows"
}

test_the_panels_own_call_sees_a_record_of_the_stop_hook() {
  # The panel (bin/lib/panel.py) reads the day with `<root>/bin/genius day --json` from <root>.
  local R="$TMP/panel"; mkdir -p "$R/bin/lib" "$R/data" "$R/state"
  cp "$ROOT/bin/genius" "$R/bin/genius"; cp "$TMP"/bin/lib/*.py "$R/bin/lib/"; cp "$ROOT/bin/lib/done_auto.py" "$R/bin/lib/"
  cp "$TMP/data/projects.md" "$R/data/"; gh_mode ok
  /usr/bin/python3 -I -c 'import json,sys; print(json.dumps({"cwd": sys.argv[1], "last_assistant_message": "shop: ✅ версію активовано"}))' "$R" |
    env -u FM_TASK_ID /usr/bin/python3 -I "$R/bin/lib/done_auto.py" hook
  local out; out="$(cd "$R" && GENIUS_REAL_GH="$FAKE" ./bin/genius day --json)"
  printf '%s' "$out" | has "версію активовано" || fail "the panel's own call does not see the Stop hook's record: $out"
  rm -rf "$R"
  pass "the panel's own call (bin/genius day --json from the root) shows the Stop hook's record"
}

test_done_writes_a_record() {
  /usr/bin/python3 -I "$TMP/bin/lib/day.py" "done" "версію активовано" --project shop >/dev/null
  grep -q 'версію активовано' "$TMP/state/done-$DAY.jsonl" || fail "bin/genius done wrote nothing"
  pass "done writes today's record"
}

test_a_gh_error_that_passes_on_retry_loses_nothing() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/done-$DAY.jsonl"; gh_mode first
  local out; out="$(GENIUS_DAY_RETRY_WAIT=0 day_json)"
  printf '%s' "$out" | has "shop PR #" || fail "a repo whose first gh call failed is missing: $out"
  printf '%s' "$out" | has "app-template PR #" || fail "the second repo is missing: $out"
  printf '%s' "$out" | has "застаріле" && fail "the day is marked stale although the retry answered: $out"
  gh_mode ok
  pass "one failed gh call per repo is retried: the count does not jump while repos answer one by one"
}

test_gh_down_shows_the_last_known_list_marked_stale() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/done-$DAY.jsonl"; gh_mode ok
  day_json >/dev/null
  # a later look: the cache is old and gh is down
  /usr/bin/python3 -I -c 'import json,sys
p = sys.argv[1]
c = json.load(open(p))
for v in c.values():
    if isinstance(v, dict):
        v["at"] = 0
json.dump(c, open(p, "w"))' "$TMP/state/merged-cache.json"
  gh_mode down
  local out; out="$(GENIUS_DAY_RETRY_WAIT=0 day_json)"
  printf '%s' "$out" | has "shop PR #" || fail "the last known list was dropped when gh failed: $out"
  printf '%s' "$out" | has "застаріле" || fail "no stale mark although gh did not answer: $out"
  printf '%s' "$out" | /usr/bin/python3 -I -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)["done_count"] == 2 else 1)' ||
    fail "the stale mark is counted as a task: $out"
  gh_mode ok
  pass "gh down: the last known list stays, marked stale, and the mark is not a task"
}

test_a_repo_with_no_earlier_look_is_named_not_hidden() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/done-$DAY.jsonl"; gh_mode down
  local out; out="$(GENIUS_DAY_RETRY_WAIT=0 day_json)"
  printf '%s' "$out" | has "застаріле, gh не відповів: shop, app-template" || fail "the repos with no data are not named: $out"
  gh_mode ok
  pass "gh down with no earlier look: the empty list names the repos it could not read"
}

test_a_keychain_that_is_not_ready_does_not_add_teammates_prs() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/done-$DAY.jsonl"; gh_mode ok
  day_json >/dev/null                      # one look with the keychain ready: the logins are known
  /usr/bin/python3 -I -c 'import json,sys
p = sys.argv[1]
c = json.load(open(p))
for k, v in c.items():
    if isinstance(v, dict):
        v["at"] = 0
json.dump(c, open(p, "w"))' "$TMP/state/merged-cache.json"
  gh_mode noauth
  local out; out="$(day_json)"
  printf '%s' "$out" | has "a teammate" && fail "a teammate's PR appeared when gh could not list the accounts: $out"
  printf '%s' "$out" | has "shop PR #" || fail "our PR is gone: $out"
  gh_mode ok
  pass "no account list from gh: the last known logins still filter the day"
}

test_a_private_repo_is_read_with_the_token_of_its_account() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/gh-accounts.json" "$TMP/state/done-$DAY.jsonl"; gh_mode ok
  local out; out="$(day_json)"
  printf '%s' "$out" | has "app-template PR #" || fail "the private workorg repo is invisible: $out"
  printf '%s' "$out" | has "застаріле" && fail "the private repo is reported as unreadable: $out"
  pass "every registry repo is read with the token of the account that can read it"
}

test_past_the_time_budget_no_gh_call_is_made() {
  rm -f "$TMP/state/merged-cache.json" "$TMP/state/done-$DAY.jsonl" "$TMP/calls"; gh_mode ok
  day_json >/dev/null
  /usr/bin/python3 -I -c 'import json,sys
p = sys.argv[1]
c = json.load(open(p))
for v in c.values():
    if isinstance(v, dict):
        v["at"] = 0
json.dump(c, open(p, "w"))' "$TMP/state/merged-cache.json"
  rm -f "$TMP/calls"
  local out; out="$(GENIUS_DAY_BUDGET=0 day_json)"
  [ ! -s "$TMP/calls" ] || fail "gh was asked after the budget was spent: $(cat "$TMP/calls")"
  printf '%s' "$out" | has "shop PR #" || fail "the last look was dropped: $out"
  printf '%s' "$out" | has "застаріле" || fail "no stale mark for the repos read from the last look: $out"
  pass "past the time budget the rest of the repos are read from the last look, so the panel call never times out"
}

test_projects_come_from_the_registry
test_records_are_listed_once_with_the_pr
test_a_record_with_the_same_number_in_another_project_is_kept
test_operations_closed_today_are_in_the_day
test_a_slow_gh_cannot_hold_the_call_past_the_budget
test_the_panels_own_call_sees_a_record_of_the_stop_hook
test_done_writes_a_record
test_a_gh_error_that_passes_on_retry_loses_nothing
test_gh_down_shows_the_last_known_list_marked_stale
test_a_repo_with_no_earlier_look_is_named_not_hidden
test_a_keychain_that_is_not_ready_does_not_add_teammates_prs
test_a_private_repo_is_read_with_the_token_of_its_account
test_past_the_time_budget_no_gh_call_is_made
