#!/usr/bin/env bash
# Latin in a spoken line reads as Cyrillic (voice/lib/latin_uk.py): the Ukrainian voice has no Latin letters.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -I - <<'PY'
import sys; sys.path.insert(0, "voice/lib")
from latin_uk import cyrillic
cases = {
    "AF-848 готовий до мерджу": "ей-еф 848 готовий до мерджу",
    "PR #737 злито в develop": "пі-ар #737 злито в девелоп",
    "Codex перевіряє Herdr": "кодекс перевіряє хердер",
    "S47 нестабільний": "ес 47 нестабільний",
    "OK, Spartak у GitHub": "окей, спартак у гітхаб",
    "CI зелений, API": "сі-ай зелений, ей-пі-ай",
    "без латиниці 3/3": "без латиниці 3/3",
}
bad = [(k, cyrillic(k), v) for k, v in cases.items() if cyrillic(k) != v]
for k, got, want in bad:
    print(f"not ok - {k!r}: {got!r} != {want!r}")
sys.exit(1 if bad else print("ok - latin words and abbreviations read in Cyrillic") or 0)
PY
