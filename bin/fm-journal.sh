#!/usr/bin/env bash
# fm-journal.sh - the crew journal: honest one-line notes on how a task really
# went, from firstmate and from every worker, one parseable file per day.
#
# Usage:
#   fm-journal.sh add <who> <tag> <text...>   append one entry
#   fm-journal.sh day [YYYY-MM-DD]            print a day's entries (default: today)
#   fm-journal.sh path [YYYY-MM-DD]           print the day's file path
#   fm-journal.sh md [YYYY-MM-DD]             write the day as <day>.md beside the log, print its path
#   fm-journal.sh open [YYYY-MM-DD]           write <day>.md and a rendered <day>.html, open the html
#
# <who>  the task id of a worker, or "firstmate".
# <tag>  plan | doubt | mismatch | mood | feedback
#        feedback = an end-of-task note; doubt = unsure the approach or the
#        result is right; mismatch = the brief, the ticket or the code disagree
#        with reality; mood = how the work went; plan = a non-obvious approach.
# An entry is optional: it is written only when something was worth it - a
# surprise, a dead end, plain luck, a disagreement, a limit of one's own - and
# never to fill a slot. Entries are written in Ukrainian.
# <text> one to three first-person sentences: the concrete fact from inside the
#        work that a status line does not carry, in the writer's own shape.
#        Never blame, apology or praise; luck is named as luck.
#        At most 500 characters; newlines become spaces.
#
# Storage: $FM_HOME/data/journal/<local YYYY-MM-DD>.jsonl, one JSON object per
# line: {"at":"<ISO-8601 local with offset>","who":"..","tag":"..","text":".."}.
# Appends are single short writes, so concurrent workers do not interleave.
# Costs no model turn of its own: a worker runs it once, beside its last status line.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
HOME_DIR=${FM_HOME:-$(cd "$SCRIPT_DIR/.." && pwd)}
DIR="$HOME_DIR/data/journal"
TAGS="plan doubt mismatch mood feedback"

usage() { sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'; }

day_file() { printf '%s/%s.jsonl\n' "$DIR" "${1:-$(date +%F)}"; }

case "${1:-}" in
  add)
    [ $# -ge 4 ] || { echo "error: usage: fm-journal.sh add <who> <tag> <text...>" >&2; exit 2; }
    who=$2 tag=$3; shift 3
    case " $TAGS " in *" $tag "*) ;; *) echo "error: tag must be one of: $TAGS" >&2; exit 2 ;; esac
    case "$who" in ''|*[!A-Za-z0-9._-]*) echo "error: who must be a task id or firstmate" >&2; exit 2 ;; esac
    mkdir -p "$DIR"
    line=$(python3 -I -c '
import json, sys, datetime
who, tag, text = sys.argv[1], sys.argv[2], " ".join(sys.argv[3:])
text = " ".join(text.split())[:500]
at = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
print(json.dumps({"at": at, "who": who, "tag": tag, "text": text}, ensure_ascii=False))
' "$who" "$tag" "$@")
    printf '%s\n' "$line" >> "$(day_file)"
    ;;
  day)
    f=$(day_file "${2:-}")
    [ -f "$f" ] || { echo "no journal entries for ${2:-$(date +%F)}"; exit 0; }
    python3 -I -c '
import json, sys
for raw in open(sys.argv[1], encoding="utf-8"):
    try: e = json.loads(raw)
    except ValueError: continue
    print(e["at"][11:16], e["who"], "[" + e["tag"] + "]", e["text"])
' "$f"
    ;;
  path) day_file "${2:-}" ;;
  md|open)
    f=$(day_file "${2:-}")
    [ -f "$f" ] || { echo "no journal entries for ${2:-$(date +%F)}"; exit 0; }
    out=$(python3 -I -c '
import json, sys, html
src, mode = sys.argv[1], sys.argv[2]
day = src.rsplit("/", 1)[-1][:10]
rows = []
for raw in open(src, encoding="utf-8"):
    try: rows.append(json.loads(raw))
    except ValueError: pass
md = ["# Журнал екіпажу · " + day, ""]
for e in rows:
    md += ["### " + e["at"][11:16] + " · " + e["who"] + " · " + e["tag"], "", e["text"], ""]
base = src[:-len(".jsonl")]
open(base + ".md", "w", encoding="utf-8").write("\n".join(md))
print(base + ".md")
if mode == "open":
    tag = {"feedback": "#2f6f4f", "mood": "#7a4fa0", "doubt": "#a0612f", "mismatch": "#a02f3f", "plan": "#2f5fa0"}
    cards = "".join(
        "<article><header><time>%s</time> <b>%s</b> <span style=\"background:%s\">%s</span></header><p>%s</p></article>"
        % (e["at"][11:16], html.escape(e["who"]), tag.get(e["tag"], "#555"), e["tag"], html.escape(e["text"]))
        for e in rows)
    page = ("<!doctype html><meta charset=utf-8><title>Журнал " + day + "</title><style>"
        "body{font:16px/1.55 -apple-system,system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 20px;color:#222;background:#faf9f6}"
        "h1{font-size:26px}article{background:#fff;border-radius:10px;padding:14px 18px;margin:12px 0;box-shadow:0 1px 3px #0001}"
        "header{font-size:13px;color:#666;margin-bottom:4px}span{color:#fff;border-radius:4px;padding:1px 6px;margin-left:6px}"
        "</style><h1>Журнал екіпажу · " + day + "</h1>" + cards)
    open(base + ".html", "w", encoding="utf-8").write(page)
    print(base + ".html")
' "$f" "$1")
    if [ "$1" = open ]; then printf '%s\n' "$out"; open "$(printf '%s\n' "$out" | tail -1)"; else printf '%s\n' "$out"; fi
    ;;
  -h|--help|'') usage ;;
  *) echo "error: unknown command: $1" >&2; usage >&2; exit 2 ;;
esac
