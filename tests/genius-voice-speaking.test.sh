#!/usr/bin/env bash
# voice/run/speaking.json: tts_server writes it while a spoken line plays and removes it after; the topic sound between
# lines never writes it; a start clears a record a killed server left; `speak off` removes it.
# Runs a copy of tts_server.py in a throwaway voice/ folder with stub engines: no model, no sound, no real voice/run,
# and the owner's running tts-server is never touched (this test never calls `speak off`, which kills it).
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

mkdir -p "$TMP/voice/lib" "$TMP/voice/run" "$TMP/stubs/styletts2_inference"
cp "$ROOT/voice/lib/tts_server.py" "$ROOT/voice/lib/voice_config.py" "$ROOT/voice/lib/latin_uk.py" "$TMP/voice/lib/"
cat >"$TMP/stubs/torch.py" <<'PY'
def device(_name): return None
class LongTensor(list): pass
class no_grad:
    def __enter__(self): return self
    def __exit__(self, *a): return False
def load(_path): return None
PY
echo 'def write(*a, **k): pass' >"$TMP/stubs/soundfile.py"
cat >"$TMP/stubs/visemes.py" <<'PY'
import json
FAIL = False
def write(path, audio, rate, line):
    if FAIL:
        raise RuntimeError("no numpy")
    with open(path, "w") as f:
        json.dump({"line": line, "fps": 60, "frames": 1, "jaw": [50]}, f)
PY
echo 'def ipa(s): return s' >"$TMP/stubs/ipa_uk.py"
cat >"$TMP/stubs/ukrainian_word_stress.py" <<'PY'
class Stressifier:
    def __call__(self, s): return s
class StressSymbol: pass
PY
: >"$TMP/stubs/styletts2_inference/__init__.py"
echo 'class StyleTTS2:
    def __init__(self, **k): pass' >"$TMP/stubs/styletts2_inference/models.py"

cat >"$TMP/run.py" <<'PY'
import json, os, sys, threading, time
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
import tts_server as t

rec = os.path.join(sys.argv[3], "speaking.json")
assert t.SPEAKING == rec, (t.SPEAKING, rec)

# a spoken line: the record exists while it plays, with this session, the player's pid and a fresh time
seen = {}
def play():
    t.run_player(["/bin/sleep", "0.6"], "tab-1", speech=True)
th = threading.Thread(target=play); th.start()
for _ in range(50):
    if os.path.exists(rec):
        break
    time.sleep(0.02)
seen = json.load(open(rec))
assert seen["session"] == "tab-1" and isinstance(seen["pid"], int) and abs(time.time() - seen["since"]) < 5, seen
os.kill(seen["pid"], 0)
th.join()
assert not os.path.exists(rec), "record left after the line"
assert not [f for f in os.listdir(sys.argv[3]) if f.endswith(".tmp")], os.listdir(sys.argv[3])

# a line with its sound: visemes.json is written before it plays, speaking.json names it and its line; both go after
vis = os.path.join(sys.argv[3], "visemes.json")
th = threading.Thread(target=lambda: t.run_player(["/bin/sleep", "0.6"], "tab-5", speech=True, sound=([0.0] * 10, 24000)))
th.start()
for _ in range(50):
    if os.path.exists(rec):
        break
    time.sleep(0.02)
seen = json.load(open(rec))
assert seen.get("visemes") == "visemes.json" and seen.get("line"), seen
assert json.load(open(vis))["line"] == seen["line"], (open(vis).read(), seen)
th.join()
assert not os.path.exists(rec) and not os.path.exists(vis), os.listdir(sys.argv[3])

# a timeline that cannot be made does not stop the line: it plays, and the record names no timeline
import visemes
visemes.FAIL = True
th = threading.Thread(target=lambda: t.run_player(["/bin/sleep", "0.4"], "tab-6", speech=True, sound=([0.0], 24000)))
th.start()
for _ in range(50):
    if os.path.exists(rec):
        break
    time.sleep(0.02)
seen = json.load(open(rec))
assert "visemes" not in seen and "line" not in seen and not os.path.exists(vis), seen
th.join()
visemes.FAIL = False

# a stop in the middle of a line removes the record too
th = threading.Thread(target=lambda: t.run_player(["/bin/sleep", "5"], "tab-2", speech=True)); th.start()
for _ in range(50):
    if os.path.exists(rec):
        break
    time.sleep(0.02)
assert os.path.exists(rec)
with t.cv:
    t.current = "tab-2"
t.stop("tab-2")
th.join(3)
assert not th.is_alive() and not os.path.exists(rec), "a stopped line left the record"
with t.cv:
    t.current = None
    t.cancel.clear()

# the topic sound between lines (rest -> run_player without speech) never writes it
th =threading.Thread(target=lambda: t.run_player(["/bin/sleep", "0.3"], "tab-3")); th.start()
time.sleep(0.15)
assert not os.path.exists(rec), "the topic sound wrote the record"
th.join()

# a cancelled session plays nothing and writes nothing
with t.cv:
    t.cancel.add("*")
t.run_player(["/bin/sleep", "0.2"], "tab-4", speech=True)
assert not os.path.exists(rec)
with t.cv:
    t.cancel.clear()

# a start clears a record a killed server left
open(rec, "w").write('{"session": "x", "pid": 1, "since": 0}')
open(vis, "w").write('{}')
t.clear_speaking(); t.clear_speaking()
assert not os.path.exists(rec) and not os.path.exists(vis)
print("python ok")
PY
/usr/bin/python3 -I "$TMP/run.py" "$TMP/stubs" "$TMP/voice/lib" "$TMP/voice/run" >"$TMP/out" 2>&1 || fail "tts_server speaking.json: $(cat "$TMP/out")"
pass "tts_server: speaking.json exists while a spoken line plays (session, pid, since), goes after it and after a stop; the topic sound and a cancelled session never write it; a line with its sound names its visemes.json (removed with it), and a failed timeline still lets the line play"

grep -q 'clear_speaking()  *# a record left by a killed server' "$ROOT/voice/lib/tts_server.py" || fail "main() does not clear a stale record"
grep -Eq '^stop_server\(\) \{.*rm -f "\$sock" "\$dir/speaking.json" "\$dir/visemes.json"' "$ROOT/voice/bin/speak" || fail "speak off does not remove speaking.json and visemes.json"
pass "a server start and \`speak off\` remove a record a killed server left"
