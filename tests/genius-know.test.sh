#!/usr/bin/env bash
# The knowledge base (bin/lib/know.py, kb.py, kb_guard.py): last_verified and the stale mark, drafts that an agent
# proposes and the owner signs, and zones that never leak a client's records into another client's session.
# Runs on a throwaway copy of bin/lib with its own HOME, so the real base, key and state are never touched.
# The signer is a mock: a script that signs with a test key (no Touch ID), or declines when the file `deny` exists.
# Single-threaded; no Ollama (the search works on exact words), no network.
#
# The tool of a machine with the system lock (bin/kb-lock) takes the signer and the public key from root's folder, so
# every call goes through a driver that points the module at the test's own signer and key, for this process only.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

# A fresh world: a copy of the code, an owner's home with a test key and the mock signer, a registry of projects.
# $1 = the folder of the world
world() {
  local w="$1" kbdir
  kbdir="$w/home/Library/Application Support/genius-ai-pro/kb"
  mkdir -p "$w/bin/lib" "$w/data" "$w/config" "$w/projects" "$kbdir" "$w/fakebin"
  cp "$ROOT"/bin/lib/*.py "$w/bin/lib/"
  /usr/bin/openssl ecparam -genkey -name prime256v1 -noout -out "$kbdir/priv.pem" 2>/dev/null
  /usr/bin/openssl ec -in "$kbdir/priv.pem" -pubout -out "$kbdir/pub.pem" 2>/dev/null
  : >"$kbdir/key.data"
  cat >"$kbdir/kbkey" <<'SIGNER'
#!/bin/bash
# the mock of bin/lib/kbkey.swift: `kbkey sign <key> <reason>`, the body on stdin, the signature (base64) on stdout
here="$(dirname "$0")"
if [ -e "$here/deny" ]; then echo "declined" >&2; exit 1; fi
printf '%s\n' "$3" >>"$here/asked"
/usr/bin/openssl dgst -sha256 -sign "$here/priv.pem" | /usr/bin/base64
SIGNER
  chmod +x "$kbdir/kbkey"
  cat >"$w/data/projects.md" <<'REG'
# Projects

- shop [direct-PR] - acme/shop (added 2026-12-02)
- shop-admin [direct-PR] - acme/shop-admin (added 2026-12-02)
- blog [direct-PR] - other/blog (added 2026-12-02)
- solo [direct-PR] - me/solo (added 2026-12-02)
REG
  mkdir -p "$w/projects/shop" "$w/projects/shop-admin" "$w/projects/blog" "$w/projects/solo"
}

# the driver: patch kb.py's lock paths to the test's own, then do what the script would do
cat >"$TMP/drive.py" <<'DRIVER'
import os, sys
lib = sys.argv[1]
sys.path.insert(0, lib)
import kb
kb.LOCKED = False
kb.PUB = os.path.join(kb.DIR, "pub.pem")
kb.TOOL = os.path.join(kb.DIR, "kbkey")
if sys.argv[2] == "-snippet":
    exec(compile(sys.stdin.read(), "snippet", "exec"), {"lib": lib})
else:
    import know
    sys.argv = ["know.py"] + sys.argv[2:]
    know.main()
DRIVER

W="$TMP/w"
world "$W"
KBDIR="$W/home/Library/Application Support/genius-ai-pro/kb"
export HOME="$W/home"
export PATH="$W/fakebin:/usr/bin:/bin"          # no ollama on the path: the search uses exact words, nothing is started
export OLLAMA_HOST_URL="http://127.0.0.1:9"
unset GENIUS_AGENT

knowin() { local w="$1"; shift; HOME="$w/home" /usr/bin/python3 -I "$TMP/drive.py" "$w/bin/lib" "$@"; }
know() { knowin "$W" "$@"; }
snippet() { knowin "$W" -snippet; }
guard() { printf '%s' "$1" | /usr/bin/python3 -I "$W/bin/lib/kb_guard.py"; }
asked() { [ -f "$KBDIR/asked" ] && wc -l <"$KBDIR/asked" | tr -d ' ' || echo 0; }
texts() { /usr/bin/python3 -I -c 'import json,sys; print("\n".join(r["text"] for r in json.load(sys.stdin)))'; }
# the hint a UserPromptSubmit hook gives: $1 = the folder of the session, $2 = the prompt, $3 = a session id
hint() {
  printf '{"prompt": %s, "cwd": "%s", "session_id": "%s"}' "$(/usr/bin/python3 -I -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$2")" "$1" "$3" |
    know hook
}
TODAY="$(date +%Y-%m-%d)"

# ---------------------------------------------------------------- last_verified

test_new_record_is_verified_today() {
  know add "every release needs a changelog entry written by the owner" --kind rule >/dev/null || fail "add failed"
  know list | grep -q "verified $TODAY" || fail "a new record is not verified today: $(know list)"
  out="$(hint "$W" "every release needs a changelog entry written by the owner" s-new)"
  printf '%s' "$out" | grep -q "перевірено $TODAY" || fail "the hint does not show the day: $out"
  printf '%s' "$out" | grep -q "ЗАСТАРІЛЕ (понад" && fail "a record verified today is marked stale"
  pass "a new record is verified today and the hint shows the day"
}

test_old_signature_stays_valid() {
  # a base written before last_verified existed: the old columns, the old digest, signed by the key
  local old="$TMP/old"
  world "$old"
  local d="$old/home/Library/Application Support/genius-ai-pro/kb"
  /usr/bin/python3 -I - "$d" <<'PYEOF'
import hashlib, json, sqlite3, subprocess, sys
d = sys.argv[1]
c = sqlite3.connect(d + "/knowledge.db")
c.executescript("""CREATE TABLE entries (id TEXT PRIMARY KEY, at TEXT, project TEXT, kind TEXT, who TEXT, source TEXT,
    text TEXT, context TEXT, model TEXT, vector BLOB, session TEXT);
    CREATE VIRTUAL TABLE entries_fts USING fts5(id UNINDEXED, text, context, tokenize='unicode61');""")
text = "old rule written long ago: never ship on friday evening"
rid = hashlib.sha1(text.encode()).hexdigest()[:16]
row = [rid, "2026-01-15T10:00:00+00:00", "", "rule", "", "owner", text, ""]
c.execute("INSERT INTO entries (id, at, project, kind, who, source, text, context) VALUES (?,?,?,?,?,?,?,?)",
          (row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7]))
c.execute("INSERT INTO entries_fts (id, text, context) VALUES (?,?,?)", (rid, text, ""))
c.commit()
old_digest = hashlib.sha256(json.dumps([rid, row[1], "", "rule", "owner", text, ""], ensure_ascii=False).encode()).hexdigest()
body = json.dumps({"ids": {rid: old_digest}}, sort_keys=True).encode()
open(d + "/manifest.json", "wb").write(body)
sig = subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-sign", d + "/priv.pem"], input=body, capture_output=True).stdout
open(d + "/manifest.sig", "wb").write(sig)
PYEOF
  local rid
  rid="$(/usr/bin/python3 -I -c 'import hashlib;print(hashlib.sha1(b"old rule written long ago: never ship on friday evening").hexdigest()[:16])')"
  local list
  list="$(knowin "$old" list)" || fail "list of an old base failed"
  printf '%s' "$list" | grep -q "$rid" || fail "an old signed record is not served after the migration: $list"
  printf '%s' "$list" | grep -q "verified 2026-01-15" || fail "an old record does not take its day from at: $list"
  knowin "$old" verify "$rid" >/dev/null || fail "verify of an old record failed"
  list="$(knowin "$old" list)"
  printf '%s' "$list" | grep -q "verified $TODAY" || fail "verify did not re-stamp an old record: $list"
  pass "a record signed before last_verified stays valid, takes its day from at, and verify re-stamps it"
}

test_stale_mark_and_verify() {
  echo '{"stale_days": 30}' >"$W/config/know.json"
  snippet >/dev/null <<'PYEOF'
import know
rec = know.record("the staging database is reset every monday morning early", "", "fact", "owner")
rec["at"] = rec["last_verified"] = "2025-01-10T09:00:00+00:00"
know.owner_write([rec], [], "test: an old record")
PYEOF
  out="$(hint "$W" "the staging database is reset every monday morning early" s-stale)"
  printf '%s' "$out" | grep -q "перевірено 2025-01-10 · ЗАСТАРІЛЕ (понад 30 дн.)" || fail "a stale record is not marked: $out"
  rid="$(know list | grep 'staging database' | cut -d' ' -f1)"
  know verify "$rid" >/dev/null || fail "verify failed"
  out="$(hint "$W" "the staging database is reset every monday morning early" s-fresh)"
  printf '%s' "$out" | grep -q "перевірено $TODAY" || fail "verify did not re-stamp: $out"
  printf '%s' "$out" | grep -q "ЗАСТАРІЛЕ (понад" && fail "a re-stamped record is still marked stale"
  rm -f "$W/config/know.json"
  pass "an old record is marked stale in the hint, and verify (Touch ID) clears the mark"
}

test_verify_is_a_signed_write() {
  n="$(asked)"
  rid="$(know list | grep 'changelog entry' | cut -d' ' -f1)"
  know verify "$rid" >/dev/null || fail "verify failed"
  [ "$(asked)" -eq $((n + 1)) ] || fail "verify did not ask for Touch ID"
  touch "$KBDIR/deny"
  know verify "$rid" >/dev/null 2>&1 && fail "verify went through without the owner"
  rm -f "$KBDIR/deny"
  pass "verify asks for Touch ID and does nothing without it"
}

test_a_row_written_around_the_signature_is_not_served() {
  rid="$(know list | grep 'staging database' | cut -d' ' -f1)"
  /usr/bin/python3 -I -c 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute("UPDATE entries SET last_verified=? WHERE id=?",("2099-01-01T00:00:00+00:00",sys.argv[2])); c.commit()' "$KBDIR/knowledge.db" "$rid"
  know list | grep -q "$rid" && fail "a moved last_verified is still served: the date is not in the signed digest"
  pass "a last_verified changed outside the signature makes the record unserved"
}

# ---------------------------------------------------------------- drafts

test_propose_makes_a_draft_and_nothing_else() {
  n="$(asked)"
  list_before="$(know list)"
  know propose "never run the migration on the live database without a dump" --project shop --kind rule --source "agent: shop session" >/dev/null || fail "propose failed"
  [ "$(asked)" -eq "$n" ] || fail "propose asked for Touch ID"
  [ "$(know list)" = "$list_before" ] || fail "a draft is in the list of records"
  know drafts | grep -q "never run the migration" || fail "the draft is not in the queue: $(know drafts)"
  know search "never run the migration on the live database" --project shop | grep -q "migration" && fail "a draft is found by search"
  out="$(hint "$W/projects/shop" "never run the migration on the live database without a dump" s-draft)"
  [ -z "$out" ] || fail "a hook served a draft: $out"
  /usr/bin/python3 -I -c 'import json,sys; assert "never run" not in open(sys.argv[1]).read()' "$KBDIR/manifest.json" || fail "a draft is in the signed list"
  pass "propose files an unsigned draft: no Touch ID, not in the list, not searched, never served"
}

test_propose_refuses_what_is_not_a_rule() {
  know propose "a rule that is a gate decision" --kind gate >/dev/null 2>&1 && fail "a draft of kind gate was filed"
  know propose "too short" >/dev/null 2>&1 && fail "a draft of two words was filed"
  know propose "$(printf 'long %.0s' $(seq 1 400))" >/dev/null 2>&1 && fail "a draft over the limit was filed"
  pass "propose refuses a gate, a draft of two words, and a draft over the limit"
}

test_guard_lets_propose_through_and_nothing_else() {
  local bash='{"tool_name":"Bash","tool_input":{"command":%s}}'
  for c in 'bin/genius know propose "a rule of some words" --project shop' 'bin/genius know drafts' 'bin/genius know search "x"'; do
    out="$(guard "$(printf "$bash" "$(/usr/bin/python3 -I -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$c")")")"
    [ -z "$out" ] || fail "the guard denied «$c»: $out"
  done
  for c in 'bin/genius know sign abc123' 'bin/genius know reject abc123' 'bin/genius know verify abc123' 'bin/genius know add "x y z"' 'bin/genius know drop abc123'; do
    out="$(guard "$(printf "$bash" "$(/usr/bin/python3 -I -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$c")")")"
    printf '%s' "$out" | grep -q '"permissionDecision": "deny"' || fail "the guard let «$c» through"
  done
  /usr/bin/python3 -I "$W/bin/lib/kb_guard.py" selftest >/dev/null || fail "kb_guard selftest failed"
  pass "the guard allows propose and drafts and denies sign, reject, verify, add, drop"
}

test_sign_turns_a_draft_into_a_record() {
  id="$(know drafts | head -1 | cut -d' ' -f1)"
  n="$(asked)"
  touch "$KBDIR/deny"
  know sign "$id" >/dev/null 2>&1 && fail "sign went through without the owner"
  know drafts | grep -q "$id" || fail "a declined sign dropped the draft"
  know list | grep -q "$id" && fail "a declined sign made a record"
  rm -f "$KBDIR/deny"
  know sign "$id" >/dev/null || fail "sign failed"
  [ "$(asked)" -eq $((n + 1)) ] || fail "sign did not ask for Touch ID once"
  tail -1 "$KBDIR/asked" | grep -q "never run the migration" || fail "the Touch ID window did not show the text: $(tail -1 "$KBDIR/asked")"
  know list | grep "$id" | grep -q "verified $TODAY" || fail "a signed draft is not a verified record: $(know list)"
  know drafts | grep -q "$id" && fail "the draft is still in the queue after sign"
  out="$(hint "$W/projects/shop" "never run the migration on the live database without a dump" s-signed)"
  printf '%s' "$out" | grep -q "agent: shop session" || fail "the signed record is not served with its source: $out"
  pass "sign (Touch ID, text shown) makes the draft a verified record and clears it from the queue"
}

test_reject_drops_a_draft_without_touch_id() {
  know propose "a draft that the owner does not want at all" >/dev/null || fail "propose failed"
  id="$(know drafts | head -1 | cut -d' ' -f1)"
  n="$(asked)"
  list_before="$(cat "$KBDIR/manifest.json")"
  know reject "$id" >/dev/null || fail "reject failed"
  [ "$(asked)" -eq "$n" ] || fail "reject asked for Touch ID: there is nothing signed to change"
  [ "$(cat "$KBDIR/manifest.json")" = "$list_before" ] || fail "reject changed the signed list"
  know drafts | grep -q "no drafts" || fail "the draft is still in the queue: $(know drafts)"
  pass "reject drops a draft; the signed list is untouched, so there is no Touch ID"
}

# ---------------------------------------------------------------- zones

test_zones() {
  cat >"$W/config/know.json" <<'CFG'
{"zones": {"shop": "acme", "shop-admin": "acme", "blog": "other-client"}}
CFG
  know add "shop invoices are numbered from one hundred upward" --project shop >/dev/null
  know add "acme clients pay every invoice in euros only never in dollars" --project shop --zone-wide >/dev/null
  know add "blog posts are published on tuesday morning before nine" --project blog >/dev/null
  know add "solo project keeps a diary of every change it makes" --project solo >/dev/null
  know add "all projects write the date in the iso format everywhere" >/dev/null

  s() { know search "invoices euros numbered blog posts tuesday solo diary iso format date" --project "$1" -n 20 --json | texts; }
  has() { printf '%s\n' "$1" | grep -q "$2"; }

  seen="$(s shop)"
  has "$seen" "numbered from one hundred" || fail "a project does not get its own record"
  has "$seen" "in euros only" || fail "a project does not get its zone-wide record"
  has "$seen" "iso format" || fail "a project does not get a general record"
  has "$seen" "tuesday morning" && fail "LEAK: shop got a record of another zone (blog)"
  pass "zone: a project gets its own, its zone-wide and the general records, never another zone's"

  seen="$(s shop-admin)"
  has "$seen" "in euros only" || fail "a sibling project does not get a zone-wide record"
  has "$seen" "numbered from one hundred" && fail "LEAK: a sibling got a record that is not zone-wide"
  has "$seen" "tuesday morning" && fail "LEAK: shop-admin got a record of another zone (blog)"
  pass "zone: a sibling project gets only the zone-wide records of the zone"

  seen="$(s blog)"
  has "$seen" "tuesday morning" || fail "blog does not get its own record"
  has "$seen" "in euros only" && fail "LEAK: blog got a zone-wide record of another zone"
  has "$seen" "numbered from one hundred" && fail "LEAK: blog got a record of shop"
  pass "zone: a zone-wide record does not cross into another zone"

  seen="$(s solo)"
  has "$seen" "solo project keeps" || fail "a project with no zone does not get its own record"
  has "$seen" "iso format" || fail "a project with no zone does not get a general record"
  has "$seen" "in euros only" && fail "LEAK: a project with no zone got a zone-wide record"
  has "$seen" "numbered from one hundred" && fail "LEAK: a project with no zone got a record of a zone"
  pass "zone: a project with no zone never gets a zoned record; its own and the general ones work as before"

  seen="$(know search "invoices euros numbered blog posts tuesday iso format date" --json -n 20 | texts)"
  has "$seen" "in euros only" && fail "LEAK: a search with no project got a zoned record"
  pass "zone: with no project only general records come"
}

test_zone_in_the_hooks() {
  p="acme clients pay every invoice in euros only never in dollars"
  out="$(hint "$W/projects/shop-admin" "$p" s-z1)"
  printf '%s' "$out" | grep -q "in euros only" || fail "the hook does not give a zone-wide record to a sibling: $out"
  out="$(hint "$W/projects/blog" "$p" s-z2)"
  [ -z "$out" ] || fail "LEAK: the hook gave a zoned record to another zone: $out"
  out="$(hint "$W/projects/solo" "$p" s-z3)"
  [ -z "$out" ] || fail "LEAK: the hook gave a zoned record to a project with no zone: $out"
  out="$(hint "/tmp" "$p" s-z4)"
  [ -z "$out" ] || fail "LEAK: the hook gave a zoned record outside every project: $out"
  p2="shop invoices are numbered from one hundred upward"
  out="$(hint "$W/projects/shop-admin" "$p2" s-z5)"
  [ -z "$out" ] || fail "LEAK: the hook gave a sibling a record that is not zone-wide: $out"
  pass "zone: the hooks follow the same rule (sibling gets zone-wide; another zone, no zone, no project get nothing)"
}

test_zone_in_the_brief_of_a_worker() {
  snippet <<'PYEOF' || fail "the rules of a worker's brief cross zones"
import know
ids = lambda p: {r["text"] for r in know.of_project(p)}
admin, blog = ids("shop-admin"), ids("blog")
assert any("in euros only" in t for t in admin), admin
assert not any("numbered from one hundred" in t for t in admin), admin
assert not any("euros" in t or "numbered" in t for t in blog), blog
PYEOF
  pass "zone: the rules put into a worker's brief follow the same rule"
}

test_zone_tag_is_signed() {
  rid="$(know list | grep 'in euros only' | cut -d' ' -f1)"
  /usr/bin/python3 -I -c 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute("UPDATE entries SET scope=? WHERE id=?",("",sys.argv[2])); c.commit()' "$KBDIR/knowledge.db" "$rid"
  know list | grep -q "$rid" && fail "a zone tag removed outside the signature is still served"
  pass "the zone-wide tag is signed: a row changed around the signature is not served"
}

test_new_record_is_verified_today
test_old_signature_stays_valid
test_stale_mark_and_verify
test_verify_is_a_signed_write
test_a_row_written_around_the_signature_is_not_served
test_propose_makes_a_draft_and_nothing_else
test_propose_refuses_what_is_not_a_rule
test_guard_lets_propose_through_and_nothing_else
test_sign_turns_a_draft_into_a_record
test_reject_drops_a_draft_without_touch_id
test_zones
test_zone_in_the_hooks
test_zone_in_the_brief_of_a_worker
test_zone_tag_is_signed
