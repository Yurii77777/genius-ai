#!/usr/bin/env bash
# voice/lib/visemes.py: the mouth's timeline read from a line's sound (the avatar's lip-sync).
# Synthetic vowels (a pulse train through two formant resonators) must part the way the face needs: у rounds the lips,
# і spreads them, а opens the jaw most; silence keeps the mouth shut. Needs numpy: the voice's own environment
# (voice/.venv, or VISEME_PYTHON); without one the test says so and passes nothing.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

PY="${VISEME_PYTHON:-}"
for c in "$ROOT/voice/.venv/bin/python" "${GENIUS_HOME:-}/voice/.venv/bin/python"; do
  [ -z "$PY" ] && [ -x "$c" ] && "$c" -c 'import numpy' 2>/dev/null && PY="$c"
done
if [ -z "$PY" ]; then
  printf 'ok - skipped: no python with numpy (set VISEME_PYTHON or install the voice)\n'
  exit 0
fi

cat >"$TMP/run.py" <<'PY'
import json, os, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
import visemes

rate = 24000

def vowel(f1, f2, seconds=0.6, f0=210):
    """A glottal pulse train through two resonators: a crude but honest vowel."""
    n = int(rate * seconds)
    x = np.zeros(n)
    x[::int(rate / f0)] = 1.0
    for f, bw in ((f1, 80), (f2, 120)):
        r = np.exp(-np.pi * bw / rate)
        a1, a2 = -2 * r * np.cos(2 * np.pi * f / rate), r * r
        y = np.zeros(n)
        for i in range(n):
            y[i] = x[i] - a1 * (y[i - 1] if i else 0) - a2 * (y[i - 2] if i > 1 else 0)
        x = y
    return x / np.abs(x).max() * 0.5

def mean(t, ch):
    v = t[ch][len(t[ch]) // 4: -len(t[ch]) // 4]
    return sum(v) / len(v)

u, i, a = (visemes.timeline(vowel(*f), rate) for f in ((330, 700), (320, 2700), (800, 1500)))
assert mean(u, "funnel") > mean(i, "funnel") + 20, (mean(u, "funnel"), mean(i, "funnel"))
assert mean(u, "pucker") > mean(a, "pucker") + 10, (mean(u, "pucker"), mean(a, "pucker"))
assert mean(i, "stretch") > mean(u, "stretch") + 15, (mean(i, "stretch"), mean(u, "stretch"))
assert mean(a, "jaw") > mean(u, "jaw") + 10 and mean(a, "jaw") > mean(i, "jaw") + 10, (mean(a, "jaw"), mean(u, "jaw"), mean(i, "jaw"))

# silence around a vowel: the mouth is shut before it, opens on it, closes after it
line = np.concatenate([np.zeros(rate // 2), vowel(800, 1500), np.zeros(rate // 2)])
t = visemes.timeline(line, rate)
assert t["fps"] == 60 and t["frames"] == len(t["jaw"]) and abs(t["frames"] - len(line) / rate * 60) <= 1, (t["fps"], t["frames"])
assert max(t["jaw"][:20]) == 0 and max(t["jaw"][-8:]) <= 1, (t["jaw"][:20], t["jaw"][-8:])
assert max(t["jaw"][40:60]) > 50, t["jaw"][40:60]
assert all(0 <= v <= 100 for ch in visemes.CHANNELS for v in t[ch])
assert max(visemes.timeline(np.zeros(rate), rate)["jaw"]) == 0

# write(): one file, atomically, tied to its line
out = os.path.join(sys.argv[2], "visemes.json")
visemes.write(out, line, rate, "line-1")
rec = json.load(open(out))
assert rec["line"] == "line-1" and rec["fps"] == 60 and set(visemes.CHANNELS) <= set(rec), sorted(rec)
assert os.listdir(sys.argv[2]) == ["visemes.json"], os.listdir(sys.argv[2])
print("python ok")
PY
mkdir -p "$TMP/run"
"$PY" -I "$TMP/run.py" "$ROOT/voice/lib" "$TMP/run" >"$TMP/out" 2>&1 || fail "visemes: $(cat "$TMP/out")"
pass "visemes: у rounds and puckers, і spreads, а opens the jaw most; silence keeps the mouth shut; write() ties the file to its line"
