"""The owner's panel in Herdr: one read of the day, top to bottom (herdr/genius-status draws it).

    bin/genius panel --json            the whole panel as one JSON object (the mod calls this)
    bin/genius panel                   the same, as plain lines in a terminal
    bin/genius panel install [--layout] [--tags-from <old genius-ai folder>] [--ops-from <folder>] [--dry-run]
                                       copy herdr/genius-status into Herdr's mods folder and point its root.json here;
                                       --tags-from also takes that folder's bin/heavy as "heavy" when it is executable;
                                       --layout also writes Herdr's layout `genius` (the old file is kept as .bak-<time>)
    bin/genius focus "<priority>" ["<priority>" ...]   the owner's 1–3 priorities for today / the next days
    bin/genius focus hands-off "<text>"                one more «не чіпаємо» line («shop не чіпаємо», «blog сам»)
    bin/genius focus set <n> "<text>"                  the next step of priority n replaces it (the old one is done)
    bin/genius focus done <n> | drop <n> | clear       mark a priority done, remove one, or start empty
    bin/genius focus frame <project> ... [--note "<why>"] | frame clear   the day's frame: the projects the day is about
    bin/genius waits later <id|key> <when>             put one wait aside until a date: «пн», «mon», «завтра», 2026-12-07
    bin/genius waits [list]                            what is put aside, and until when
    bin/genius focus [--json]                          what is set now; --json also carries done_today (oldest first) and
                                                       done_count, the contract of the older mod's «Done» shelf, so a
                                                       Herdr whose root.json already points here shows the day before
                                                       the new mod is installed

Sections of `panel --json`, in the order the panel shows them:
  focus     state/focus.json: {"items": [{"text", "done"}], "hands_off": [...], "updated", "day", "frame"}; written by
            `focus` and, at a new day, by bin/lib/dayroll.py. `day` is the owner's day the items were set for; `stale`
            is true when that is not today (the panel shows them dimmed as «yesterday's»). `frame` is
            {"projects": [...], "note", "set_at"} or null. With a frame, every row of waiting and tree that
            belongs to another project carries "muted": true (a project is matched by its name or its tag); a red row
            (a stuck worker, a failed operation, a wait with a red sign) is never muted. The mod folds the muted rows
            of `waiting` into one line «out of focus · N».
  waiting   what needs the owner: every captain hold that waits now (fm-fleet-snapshot.sh: hold_bucket "live") and
            every ship whose PR is done and waits for the merge. Oldest first; each with a link (PR, report) and
            "red": true when its text names a failure, prod or 🔥/🔴 (RED below). A wait the owner put aside is not
            here until its date; `later` = {"count", "items": [{id, text, project, tag, until}]} counts them (the grey
            line «deferred · N»). `bin/genius waits later <id|key> <when>` puts one aside: a captain hold through
            bin/fm-captain-hold.sh hold --until, every kind into state/waits-later.json (bin/lib/dayroll.py owns the
            file); on the day it comes due, `day open` offers it in the morning brief.
  tickets   Jira tickets, GitHub PRs and issues the coordinator worked with in its live Claude Code session (its
            newest transcript): a call on them, not a mention; the last first, each once, with a link; see tickets(). A merged
            or closed one is left out (still_open(), which keeps state/panel-tickets.json, the one file `panel` writes).
            The workers themselves are in `tree` (the left column's «Who works»).
  tree      the coordinator and the workers it started: {"name", "children": [{id, kind, harness, model, effort, state,
            project, target, terminal, wait}]}. `wait` is null, or {"what", "minutes"}: the wait the worker declared
            in its last `paused:` status line (state/<id>.status, read with bin/fm-classify-lib.sh), e.g.
            {"what": "waits for CI", "minutes": 12}; a later event of the worker ends it.
  heavy     the queue of heavy runs (stacks, browsers, builds) of this computer: `<heavy> --json`, where <heavy> is
            config/panel.json "heavy", default bin/heavy of the ops folder. {"ok": true, "holders": [{"who", "cmd",
            "since", "pool"}], "waiting": [{"who", "since", "pool", "priority"}], "slots", "pg_slots", "free", "pg_free",
            "stop": null | {"kind": "ml", "what", "gb"} | {"kind": "quiet", "what", "until"}}; "stop" names why no
            slot is given (local model work, the quiet window). No answer: {"ok": false, "why"}, and the rest stands.
  done      the day's finished work: `bin/genius day --json` when that command exists (bin/lib/day.py), else the
            records of state/done-<date>.jsonl.
  hours     {"tracked": null, "target": 8}: genius-ai-pro has no read access to the Jira worklog yet, so the panel
            shows the place with «—». A source fills `tracked` (hours, float) and `source` here when one exists.
  models    nothing: the limits line stays in the Herdr footer (mod genius-footer), unchanged.
Project tags come from config/panel.json "tags" ({"<project name>": "🌐 LW"}); a project with no tag shows its name.
Every read is bounded; a failed source gives its section empty plus one line in `errors`, never a broken panel.
Standard library only, Python 3.9.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)                                    # `python3 -I` does not: bin/lib/dayroll.py is imported lazily
ROOT = os.environ.get("GENIUS_HOME") or os.path.dirname(os.path.dirname(HERE))
CODE = os.path.dirname(os.path.dirname(HERE))
HERDR = os.environ.get("HERDR_APP_HOME") or os.path.expanduser("~/.config/herdr-app")
MOD = "genius-status"
MAX_FOCUS = 3


# ---------------------------------------------------------------- small helpers

def _path(*parts):
    return os.path.join(ROOT, *parts)


def _read_json(path, fallback):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, type(fallback)) else fallback
    except (OSError, ValueError):
        return fallback


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def _now():
    return datetime.now(timezone.utc)


def _iso(ts):
    """'2026-12-03T06:13:17Z', a bare date, or epoch seconds → aware datetime, or None."""
    if ts is None or ts == "":
        return None
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(ts, timezone.utc)
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _stamp(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _run(args, timeout, env=None, cwd=None):
    """(exit code, stdout) of a command; (124, "") on a timeout, (127, "") when it cannot start."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
        return r.returncode, r.stdout
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 127, ""


def _owner_day():
    """Today as the owner counts it (bin/lib/dayroll.py), the calendar date when that module is missing or fails."""
    try:
        import dayroll
        return dayroll.owner_day()
    except Exception:
        return date.today().isoformat()


# The words of the terminal output (`bin/genius focus`, `bin/genius panel`); the mod has its own table, model.js.
# The language is dayroll.ui_language(): the block day of genius.config.json, else `language`, else the system.
UI_WORDS = {
    "uk": {"focus": "Фокус", "yesterday": "вчорашній", "no_focus": 'фокус не задано: bin/genius focus "<пріоритет>"',
           "waiting": "Чекає на тебе", "tickets": "Тікети сесії", "heavy": "Черга heavy",
           "out_of_focus": "поза фокусом", "later": "відкладено", "until": "до"},
    "en": {"focus": "Focus", "yesterday": "yesterday's", "no_focus": 'no focus set: bin/genius focus "<priority>"',
           "waiting": "Waits for you", "tickets": "Session tickets", "heavy": "Heavy queue",
           "out_of_focus": "out of focus", "later": "deferred", "until": "until"},
}


def _ui_words():
    try:
        import dayroll
        return UI_WORDS[dayroll.ui_language()]
    except Exception:
        return UI_WORDS["uk"]


def config():
    return _read_json(_path("config", "panel.json"), {})


def tag_of(name, tags):
    return tags.get(name) or name


def project_name(path):
    """A task's project folder → the project's name: projects/<name>, or this folder's own name for the tool itself."""
    if not path:
        return ""
    path = os.path.realpath(path)
    if path == os.path.realpath(ROOT):
        return "genius-ai-pro"
    return os.path.basename(path.rstrip("/"))


# ---------------------------------------------------------------- focus

def focus_file():
    return _path("state", "focus.json")


def focus_read():
    f = _read_json(focus_file(), {})
    items = [i for i in f.get("items", []) if isinstance(i, dict) and str(i.get("text", "")).strip()]
    hands = [str(h) for h in f.get("hands_off", []) if str(h).strip()]
    out = {"items": items, "hands_off": hands, "updated": f.get("updated")}
    upd = _iso(f.get("updated"))
    out["age_days"] = (_now() - upd).days if upd else None
    today = _owner_day()
    day = f.get("day") if isinstance(f.get("day"), str) else None
    if day is None and upd:                 # a focus written before days existed: its own day is when it was last set
        try:
            import dayroll
            day = dayroll.owner_day(upd)
        except Exception:
            day = None
    fr = f.get("frame") if isinstance(f.get("frame"), dict) else None
    projects = [str(x) for x in (fr or {}).get("projects", []) if str(x).strip()] if fr else []
    out.update({"day": day, "today": today, "stale": bool(items and day and day < today),
                "frame": {"projects": projects, "note": str(fr.get("note") or ""), "set_at": fr.get("set_at")}
                if fr and projects else None})
    return out


def _stored(f):
    """What focus_cmd must carry over when it rewrites the file: the day and the frame."""
    return {k: f[k] for k in ("day", "frame") if k in f}


def focus_cmd(args):
    f = _read_json(focus_file(), {})
    items, hands = f.get("items", []), f.get("hands_off", [])
    if not args or args == ["--json"]:
        cur = focus_read()
        if args:                            # the older mod's «Done» shelf reads done_today (oldest first) from here too
            done = done_today([])
            print(json.dumps({**cur, "done_today": list(reversed(done["items"])), "done_count": done["count"]},
                             ensure_ascii=False))
        else:
            for n, i in enumerate(cur["items"], 1):
                print(f"{'✅' if i.get('done') else '🎯'} {n}. {i['text']}")
            for h in cur["hands_off"]:
                print(f"🚫 {h}")
            if cur["frame"]:
                print("🧭 " + ", ".join(cur["frame"]["projects"]) + (f" · {cur['frame']['note']}" if cur["frame"]["note"] else ""))
            if not cur["items"] and not cur["hands_off"]:
                print(_ui_words()["no_focus"])
        return 0
    verb, rest = args[0], args[1:]
    keep = _stored(f)
    if verb == "frame":
        notes = [i for i, a in enumerate(rest) if a == "--note"]
        note = ""
        if notes:
            note = " ".join(rest[notes[0] + 1:]).strip()
            rest = rest[:notes[0]]
        names = [a.strip() for a in rest if a.strip()]
        if names == ["clear"] and not note:
            keep.pop("frame", None)
        elif not names:
            print('usage: bin/genius focus frame <project> ... [--note "<why>"] | frame clear', file=sys.stderr)
            return 2
        else:
            keep["frame"] = {"projects": names, "note": note, "set_at": _stamp(_now())}
        _write_json(focus_file(), {"items": items, "hands_off": hands, "updated": _stamp(_now()), **keep})
        return focus_cmd([])
    if verb == "clear":
        items, hands = [], []
    elif verb == "hands-off":
        text = " ".join(rest).strip()
        if not text:
            print('usage: bin/genius focus hands-off "<text>"', file=sys.stderr)
            return 2
        hands = [h for h in hands if h != text] + [text]
    elif verb == "set":                     # the next step of a priority replaces it in place
        try:
            n = int(rest[0]) - 1
            text = " ".join(rest[1:]).strip()
            if not 0 <= n < len(items) or not text:
                raise IndexError
        except (IndexError, ValueError):
            print(f'usage: bin/genius focus set <n> "<text>"   (1..{len(items)})', file=sys.stderr)
            return 2
        items[n] = {"text": text, "done": False}
    elif verb in ("done", "drop"):
        try:
            n = int(rest[0]) - 1
            if not 0 <= n < len(items):
                raise IndexError
        except (IndexError, ValueError):
            print(f"usage: bin/genius focus {verb} <n>   (1..{len(items)})", file=sys.stderr)
            return 2
        if verb == "done":
            items[n] = {**items[n], "done": True}
        else:
            items.pop(n)
    else:
        texts = [a.strip() for a in args if a.strip()]
        if len(texts) > MAX_FOCUS:
            print(f"at most {MAX_FOCUS} priorities: the panel shows what matters, not a list", file=sys.stderr)
            return 2
        items = [{"text": t, "done": False} for t in texts]
        keep["day"] = _owner_day()          # priorities set now are for today
    _write_json(focus_file(), {"items": items, "hands_off": hands, "updated": _stamp(_now()), **keep})
    return focus_cmd([])


# ---------------------------------------------------------------- the fleet: holds, merges, workers

def fleet(errors):
    """The canonical snapshot (bin/fm-fleet-snapshot.sh --json) of this home, or {} with one error line."""
    fixture = os.environ.get("GENIUS_PANEL_SNAPSHOT")
    if fixture:
        return _read_json(fixture, {})
    env = {**os.environ, "FM_HOME": ROOT, "FM_CREW_STATE_NO_FORGE": "1"}
    code, out = _run([os.path.join(CODE, "bin", "fm-fleet-snapshot.sh"), "--json"], 40, env=env, cwd=ROOT)
    try:
        data = json.loads(out) if code == 0 and out else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        errors.append(f"fleet snapshot: exit {code}")
        return {}
    return data


def _link_of(rec):
    """The one link a held task opens: its PR, a link in its row, its report, the report its body names, or the
    report of the task that raised it (Captain hold origin)."""
    if rec.get("pr_url"):
        return rec["pr_url"]
    for u in rec.get("links") or []:
        if str(u).startswith(("http://", "https://")):
            return u
    cands = [rec.get("report_path")]
    origin = ""
    for line in rec.get("body_lines") or []:
        m = re.search(r"(?:Звіт|Report|Доказ|Evidence):\s*(\S+\.md)", line)
        if m:
            cands.append(m.group(1))
        m = re.match(r"Captain hold origin:\s*(\S+)", line)
        if m:
            origin = m.group(1)
    for rid in (origin, rec.get("id")):
        if rid:
            cands.append(os.path.join("data", rid, "report.md"))
    for c in cands:
        if not c:
            continue
        p = c if os.path.isabs(c) else _path(c)
        if os.path.isfile(p):
            return "file://" + p
    return None


# A wait with one of these signs is red: the frame never folds it away. The word «prod» alone is not red: a wait that
# only mentions prod data or a prod config (2026-12-08, the owner: «чого аватар червоний») is no incident.
RED = re.compile(r"🔥|🔴|\bfail(?:ed|ing|s|ure)?\b|\boutage\b|\bвпал[аио]?\b", re.I)


def is_red(*texts):
    return bool(RED.search(" ".join(str(t or "") for t in texts)))


def waiting(snap, tags, hide_later=True):
    """Every item that needs the owner, oldest first: captain holds that wait now, and PRs ready for the merge.
    A wait the owner put aside until a date that has not come is left out (hide_later)."""
    out = []
    now = _now()
    for rec in (snap.get("backlog") or {}).get("records") or []:
        if not rec.get("captain_actionable"):
            continue
        since = _iso(rec.get("hold_set")) or _iso(rec.get("since"))
        name = rec.get("repo") or ""
        out.append({"id": rec.get("id"), "kind": "hold", "project": name, "tag": tag_of(name, tags) if name else "",
                    "text": rec.get("title") or rec.get("id"), "question": rec.get("hold_reason") or "",
                    "since": _stamp(since), "url": _link_of(rec),
                    "red": is_red(rec.get("title"), rec.get("hold_reason"))})
    for t in snap.get("tasks") or []:
        cur = (t.get("current_state") or {}).get("state")
        url = (t.get("pr") or {}).get("url")
        if t.get("kind") != "ship" or cur != "done" or not url:
            continue
        age = ((t.get("paths") or {}).get("status_log") or {}).get("last_event") or {}
        since = now.timestamp() - age["age_seconds"] if isinstance(age.get("age_seconds"), (int, float)) else None
        name = project_name(t.get("project"))
        out.append({"id": t.get("id"), "kind": "merge", "project": name, "tag": tag_of(name, tags),
                    "text": ((t.get("backlog") or {}).get("title")) or t.get("id"), "question": "мерж",
                    "since": _stamp(_iso(since)), "url": url,
                    "red": is_red((t.get("backlog") or {}).get("title"), (t.get("current_state") or {}).get("detail"))})
    if hide_later:
        out = [x for x in out if x["id"] not in deferred_ids()]
    out.sort(key=lambda x: x["since"] or "9999")
    return out


# ---------------------------------------------------------------- waits put aside until a date

def deferred_ids():
    """The ids of the waits whose date has not come (state/waits-later.json, bin/lib/dayroll.py)."""
    try:
        import dayroll
        today = _owner_day()
        return {k for k, v in dayroll.later_read().items() if v["until"] > today}
    except Exception:
        return set()


def later_summary(snap, tags):
    """{"count", "items"}: the waits put aside (file entries not yet due, and the captain holds the snapshot calls
    "dated"), each once, the nearest date first."""
    items = {}
    try:
        import dayroll
        today = _owner_day()
        for k, v in dayroll.later_read().items():
            if v["until"] > today:
                items[k] = {"id": k, "text": v.get("text") or k, "project": v.get("project") or "", "tag": v.get("tag") or "",
                            "until": v["until"]}
    except Exception:
        pass
    for rec in (snap.get("backlog") or {}).get("records") or []:
        if rec.get("hold_bucket") == "dated" and rec.get("id") and rec["id"] not in items:
            name = rec.get("repo") or ""
            items[rec["id"]] = {"id": rec["id"], "text": rec.get("title") or rec["id"], "project": name,
                                "tag": tag_of(name, tags) if name else "", "until": rec.get("hold_until") or ""}
    rows = sorted(items.values(), key=lambda x: x["until"] or "9999")
    return {"count": len(rows), "items": rows}


def _find_wait(rows, key):
    """The one row an owner's word names: its id, else a part of its id or title («SHOP-123»). A word that names none
    or several is (None, [candidates])."""
    k = key.strip().lower()
    exact = [r for r in rows if str(r["id"]).lower() == k]
    if exact:
        return exact[0], []
    part = [r for r in rows if k and (k in str(r["id"]).lower() or k in str(r["text"]).lower())]
    return (part[0], []) if len(part) == 1 else (None, part)


def waits_cmd(args):
    """`waits later <id|key> <when>` | `waits [list]`. Exit 0 done, 1 refused with the reason on stderr."""
    import dayroll
    errors = []
    cfg = config()
    tags = cfg.get("tags") if isinstance(cfg.get("tags"), dict) else {}
    snap = fleet(errors)
    today = _owner_day()
    if not args or args[0] == "list":
        for x in later_summary(snap, tags)["items"]:
            print(f"{x['tag'] or x['project']} {x['text']} · {x['until'] or '?'} · {x['id']}".strip())
        return 0
    if args[0] != "later" or len(args) < 3:
        print("usage: bin/genius waits later <id|key> <when>   (when: mon|пн|…, tomorrow|завтра, 2026-12-07) | waits [list]",
              file=sys.stderr)
        return 2
    until = dayroll.parse_when(" ".join(args[2:]), today)
    if not until:
        print(f"not a date: «{' '.join(args[2:])}». Say a weekday (пн, mon), «завтра» or YYYY-MM-DD.", file=sys.stderr)
        return 1
    if until <= today:
        print(f"{until} is not after today ({today}).", file=sys.stderr)
        return 1
    row, cands = _find_wait(waiting(snap, tags), args[1])
    if not row:
        print(("«%s» names %d waits: " % (args[1], len(cands)) + "; ".join(f"{c['id']} ({c['text']})" for c in cands))
              if cands else f"«{args[1]}» names no wait of the panel.", file=sys.stderr)
        return 1
    if row["kind"] == "hold":
        hold = os.environ.get("GENIUS_CAPTAIN_HOLD") or os.path.join(CODE, "bin", "fm-captain-hold.sh")
        reason = row.get("question") or row["text"]
        env = {**os.environ, "FM_HOME": ROOT}
        code, _ = _run([hold, "hold", str(row["id"]), "--reason", reason, "--until", until], 60, env=env, cwd=ROOT)
        if code != 0:
            print(f"the hold {row['id']} was not moved: {hold} exited {code}.", file=sys.stderr)
            return 1
    data = dayroll.later_read()
    data[str(row["id"])] = {"until": until, "kind": row["kind"], "project": row.get("project") or "", "tag": row.get("tag") or "",
                            "text": row["text"], "url": row.get("url"), "set_at": _stamp(_now())}
    dayroll.later_write(data)
    print(f"{row['id']} · {row['text']} → {until}")
    return 0


# ---------------------------------------------------------------- tickets of the coordinator's live session

GH_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/(pull|issues)/(\d+)")
JIRA_URL = re.compile(r"(https://[\w.-]+\.atlassian\.net)/browse/([A-Z][A-Z0-9]+)-(\d+)")
GH_API = re.compile(r"repos/([\w.-]+)/([\w.-]+)/(pulls|issues)/(\d+)")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?\n\s*\2\b", re.S)   # group 3: rest of the opening line
MAX_TICKETS = 30
TAIL_BYTES = 32 * 1024 * 1024
GH_PROGRAMS = ("gh", "gh-axi")
PR_VERBS = {"view", "merge", "checks", "diff", "review", "comment", "edit", "ready", "close", "reopen", "checkout",
            "update-branch", "create"}
ISSUE_VERBS = {"view", "comment", "edit", "close", "reopen", "develop", "create"}
GH_VALUE_FLAGS = {"-R", "--repo", "--json", "-q", "--jq", "-t", "--template", "-b", "--body", "--title", "-B", "--base",
                  "-H", "--head", "-F", "--body-file", "-m", "--match-head-commit", "-a", "--assignee", "-l", "--label"}
OPEN_PROGRAMS = ("open", "xdg-open", "curl", "chrome-devtools-axi")


def session_file(cfg):
    """The newest transcript of a Claude Code session started in this home: <claude dir>/projects/<this folder,
    every character that is not a letter or a digit turned into '-'>/<session>.jsonl. config/panel.json
    "session_dir" names another folder. The coordinator's own session comes first: its id is in state/.lock-session
    (a newer transcript may belong to a supervision session)."""
    folder = cfg.get("session_dir") or os.path.join(
        os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "projects",
        re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(ROOT)))
    try:
        with open(_path("state", ".lock-session"), encoding="utf-8") as fh:
            sid = fh.read().strip()
    except OSError:
        sid = ""
    if re.fullmatch(r"[\w.-]+", sid):
        own = os.path.join(os.path.expanduser(folder), sid + ".jsonl")
        if os.path.isfile(own):
            return own
    try:
        files = [os.path.join(folder, n) for n in os.listdir(os.path.expanduser(folder)) if n.endswith(".jsonl")]
    except OSError:
        return None
    files = [f for f in files if os.path.isfile(f)]
    return max(files, key=os.path.getmtime) if files else None


def _calls(path):
    """The coordinator's own work in the session, in order: ("use", id, command) for each Bash call of the main
    thread, ("result", id, text) for the output of such a call. Messages of the owner and of the coordinator, hook
    texts, system reminders, images and sub-agents are not read. Only the last TAIL_BYTES are read."""
    try:
        with open(path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(path) - TAIL_BYTES))
            raw = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    out, bash = [], set()
    for line in raw.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("type") not in ("user", "assistant") or rec.get("isMeta") \
                or rec.get("isSidechain"):
            continue
        content = (rec.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Bash" and rec["type"] == "assistant":
                cmd = (b.get("input") or {}).get("command")
                if isinstance(cmd, str) and b.get("id"):
                    bash.add(b["id"])
                    out.append(("use", b["id"], cmd))
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in bash and rec["type"] == "user":
                c = b.get("content")
                text = c if isinstance(c, str) else "\n".join(
                    x.get("text", "") for x in c or [] if isinstance(x, dict) and x.get("type") == "text")
                out.append(("result", b["tool_use_id"], text))
    return out


def _words(cmd):
    """The commands of a shell text as lists of words: a new line ends a command, quoted text stays one word, heredoc
    bodies are dropped, and the script of `bash -c '…'` is read too. A text that only mentions «gh pr view 5» inside quotes is no call."""
    import shlex
    cmd = HEREDOC.sub(r"\3", cmd).replace("\\\n", " ")
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()\n")
        lex.whitespace = " \t\r"
        lex.whitespace_split = True
        lex.commenters = ""
        toks = list(lex)
    except ValueError:
        return []
    lines, cur = [], []
    for t in toks:
        if t and all(c in ";&|()\n" for c in t):
            if cur:
                lines.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        lines.append(cur)
    out = []
    for words in lines:
        while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
            words = words[1:]
        if not words:
            continue
        out.append(words)
        if os.path.basename(words[0]) in ("bash", "sh", "zsh") and len(words) > 2 and re.match(r"^-\w*c\w*$", words[1]):
            out.extend(_words(words[2]) if words[2] != cmd else [])
    return out


def _gh_hits(words):
    """What a gh / gh-axi call works with: [(kind "pr"|"issue", number or None, repo "owner/name" or None)].
    The number or the repo that the call does not name is filled from the call's own output (see tickets())."""
    kind = {"pr": "pr", "issue": "issue"}.get(words[1] if len(words) > 1 else "")
    if words[1:2] == ["api"]:
        return [("pr" if m.group(3) == "pulls" else "issue", int(m.group(4)), f"{m.group(1)}/{m.group(2)}")
                for w in words[2:] for m in [GH_API.search(w)] if m]
    verbs = PR_VERBS if kind == "pr" else ISSUE_VERBS if kind == "issue" else ()
    if not kind or len(words) < 3 or words[2] not in verbs:
        return []
    repo, num, skip = None, None, False
    for i, w in enumerate(words[3:], 3):
        if skip:
            skip = False
            continue
        if w in ("-R", "--repo") and i + 1 < len(words):
            repo, skip = words[i + 1], True
        elif w.startswith("--repo="):
            repo = w.split("=", 1)[1]
        elif w in GH_VALUE_FLAGS:
            skip = True
        elif w.startswith("-"):
            continue
        elif num is None:
            m = GH_URL.search(w)
            if m:
                return [("pr" if m.group(3) == "pull" else "issue", int(m.group(4)), f"{m.group(1)}/{m.group(2)}")]
            if w.isdigit():
                num = int(w)
    return [(kind, num, repo)]


def _work_urls(words, sites):
    """The tickets a call opens or reads by a link, or a Jira call names by its key: [(key, kind, url)]."""
    prog = os.path.basename(words[0])
    out = []
    if prog in OPEN_PROGRAMS:
        for w in words[1:]:
            for m in GH_URL.finditer(w):
                out.append((f"{m.group(2)}#{m.group(4)}", "pr" if m.group(3) == "pull" else "issue", m.group(0)))
            for m in JIRA_URL.finditer(w):
                key = f"{m.group(2)}-{m.group(3)}"
                out.append((key, "jira", f"{m.group(1)}/browse/{key}"))
    jira_call = "jira" in prog.lower() or (prog == "curl" and any("atlassian.net" in w or "/rest/api/" in w for w in words)) \
        or (prog == "genius" and words[1:2] == ["ticket"]) or words[:2] == ["bin/genius", "ticket"]
    if jira_call:
        site_in_call = {}
        for w in words:
            for m in re.finditer(r"(https://[\w.-]+\.atlassian\.net)", w):
                site_in_call = m.group(1)
        for w in words[1:]:
            for m in re.finditer(r"(?<![\w-])([A-Z][A-Z0-9]+)-(\d+)(?![\w-])", w):
                site = sites.get(m.group(1)) or (site_in_call if isinstance(site_in_call, str) else "")
                key = f"{m.group(1)}-{m.group(2)}"
                if site:
                    out.append((key, "jira", f"{site}/browse/{key}"))
    return out


def _task_prs(snap):
    """The backlog tasks of this home that have a PR: [(task id, branch, PR url, title)], from the fleet snapshot and
    the launch record state/<id>.meta (branch=, pr=)."""
    rows = {}
    for rec in (snap.get("backlog") or {}).get("records") or []:
        if rec.get("id") and rec.get("pr_url"):
            rows[rec["id"]] = [rec["id"], "", rec["pr_url"], rec.get("title") or ""]
    for t in snap.get("tasks") or []:
        tid = t.get("id")
        if not tid:
            continue
        m = _meta(tid)
        url = (t.get("pr") or {}).get("url") or m.get("pr") or ""
        row = rows.setdefault(tid, [tid, "", "", ""])
        row[1] = m.get("branch") or row[1]
        row[2] = url if url.startswith("http") else row[2]
        row[3] = (t.get("backlog") or {}).get("title") or row[3]
    return [tuple(r) for r in rows.values() if r[2]]


def _short(title):
    t = re.sub(r"[*`_]+", "", title or "").strip()
    return t if len(t) <= 60 else t[:59].rstrip() + "…"


def tickets(cfg, snap=None, errors=None):
    """Jira tickets, GitHub PRs and issues the coordinator worked with in its live session, the last one first, each
    once: [{"key", "kind": "jira"|"pr"|"issue", "url", "title"}]; closed work is left out (still_open()). The sign is a call, never a mention: a gh / gh-axi
    call on a PR or issue (pr view, merge, checks, …, api), a link opened with open / curl / chrome-devtools-axi, a
    Jira call (a script of the project, curl on the API, `genius ticket`), a push or fetch of the branch of a task that
    has a PR, and a backlog task of this home with a PR whose id a call names. The words of the owner and of the
    coordinator, hook and reminder texts, images and the output of other calls do not count. A bare Jira key needs a
    site: config/panel.json "jira" ({"AF": "https://<site>.atlassian.net"}) or a link in the same call."""
    path = session_file(cfg)
    if not path:
        return []
    sites = {k: str(v).rstrip("/") for k, v in (cfg.get("jira") or {}).items() if v}
    tasks = _task_prs(snap or {})
    by_id = {t[0]: t for t in tasks}
    by_branch = {t[1]: t for t in tasks if t[1]}
    seen, pos, pending = {}, 0, {}

    def add(key, kind, url, title=""):
        nonlocal pos
        pos += 1
        seen[key] = {"key": key, "kind": kind, "url": url, "title": title or (seen.get(key) or {}).get("title", ""),
                     "at": pos}

    def add_pr(url, title=""):
        m = GH_URL.search(url or "")
        if m:
            add(f"{m.group(2)}#{m.group(4)}", "pr" if m.group(3) == "pull" else "issue", m.group(0), _short(title))

    for what, cid, text in _calls(path):
        if what == "result":
            for kind, num, repo in pending.pop(cid, []):
                want = "pull" if kind == "pr" else "issues"
                for m in GH_URL.finditer(text):
                    if m.group(3) == want and (num is None or int(m.group(4)) == num) \
                            and (repo is None or f"{m.group(1)}/{m.group(2)}" == repo):
                        add_pr(m.group(0), (next((t[3] for t in tasks if t[2] == m.group(0)), "")))
                        break
            continue
        for words in _words(text):
            prog = os.path.basename(words[0])
            if prog in GH_PROGRAMS:
                for kind, num, repo in _gh_hits(words):
                    if num is not None and repo:
                        seg = "pull" if kind == "pr" else "issues"
                        url = f"https://github.com/{repo}/{seg}/{num}"
                        add_pr(url, next((t[3] for t in tasks if t[2] == url), ""))
                    else:
                        pending.setdefault(cid, []).append((kind, num, repo))
            for key, kind, url in _work_urls(words, sites):
                add(key, kind, url, next((_short(t[3]) for t in tasks if t[2] == url), ""))
            if prog == "git" and any(w in ("push", "fetch") for w in words[1:4]):
                for w in words[2:]:
                    ref = w.split(":")[-1].lstrip("+")
                    if ref in by_branch:
                        add_pr(by_branch[ref][2], by_branch[ref][3])
            for w in words:
                for part in re.split(r"[/=:]", w):
                    base = re.sub(r"\.(status|meta|inbox|md|busy-gen|busy-state)$", "", part)
                    if base in by_id:
                        add_pr(by_id[base][2], by_id[base][3])
    rows = [{k: r[k] for k in ("key", "kind", "url", "title")} for r in sorted(seen.values(), key=lambda x: -x["at"])]
    return still_open(rows, [] if errors is None else errors)[:MAX_TICKETS]     # closed ones never take a place


# ---------------------------------------------------------------- closed work leaves the shelf

OPEN_TTL = 300              # seconds an «open» answer is trusted; «closed» is trusted for good
LOOKUP_TIMEOUT = 8


def _gh_bin():
    """The real gh, never bin/shim/gh: the shim picks an account by the folder and writes its own cache."""
    if os.environ.get("GENIUS_PANEL_GH"):
        return os.environ["GENIUS_PANEL_GH"]
    for d in os.environ.get("PATH", "").split(os.pathsep) + ["/opt/homebrew/bin", "/usr/local/bin"]:
        p = os.path.join(d, "gh")
        if d and not os.path.realpath(d).endswith(os.path.join("bin", "shim")) and os.access(p, os.X_OK):
            return p
    return None


def _github_states(urls, errors):
    """{url: closed?} from one GraphQL query per signed-in account (usually one in all). The account of a repo is the
    one bin/shim/gh already found (state/gh-accounts.json, only read here). What GitHub does not answer is not in
    the result."""
    gh = _gh_bin()
    known = _read_json(_path("state", "gh-accounts.json"), {})
    groups = {}
    for url in urls:
        m = GH_URL.search(url)
        if m:
            entry = known.get(f"{m.group(1)}/{m.group(2)}")
            login = str(entry.get("login") or "") if isinstance(entry, dict) else ""
            groups.setdefault(login, {}).setdefault((m.group(1), m.group(2)), {})[int(m.group(4))] = url
    out = {}
    for login, repos in groups.items():
        parts, names = [], {}
        for r, ((owner, name), numbers) in enumerate(repos.items()):
            fields = []
            for number, url in numbers.items():
                names[(f"r{r}", f"n{number}")] = url
                fields.append(f"n{number}: issueOrPullRequest(number: {number}) "
                              "{ ... on PullRequest { pr: state } ... on Issue { issue: state } }")
            parts.append(f'r{r}: repository(owner: "{owner}", name: "{name}") {{ {" ".join(fields)} }}')
        env = dict(os.environ)
        if gh and login:
            code, token = _run([gh, "auth", "token", "--user", login], LOOKUP_TIMEOUT)
            if code == 0 and token.strip():
                env["GH_TOKEN"] = token.strip()
        # one unreadable repo makes gh exit 1 and still print the answers for the others: read the body, not the code
        code, body = _run([gh, "api", "graphql", "-f", "query={ " + " ".join(parts) + " }"], LOOKUP_TIMEOUT,
                          env=env) if gh else (127, "")
        try:
            data = json.loads(body).get("data")
        except (ValueError, AttributeError):
            data = None
        if not isinstance(data, dict):
            errors.append(f"ticket states: gh exit {code}")
            continue
        for (repo, number), url in names.items():
            node = (data.get(repo) or {}).get(number) or {}
            state = node.get("pr") or node.get("issue")
            if state:
                out[url] = state in ("CLOSED", "MERGED")
    return out


def _jira_logins():
    """{site: (user, token)} from the Jira trackers of data/projects/*/project.json and their env_file. A token goes
    only to the site its own tracker names ("url", else JIRA_URL), never to a site a link in a session brought."""
    out = {}
    base = _path("data", "projects")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        tr = _read_json(os.path.join(base, name, "project.json"), {}).get("tracker")
        if name.startswith("_") or not isinstance(tr, dict) or tr.get("type") != "jira" or not tr.get("env_file"):
            continue
        env = tr["env_file"]
        site = str(tr.get("url") or _env_value(env, "JIRA_URL") or "").rstrip("/")
        user, token = _env_value(env, "JIRA_USERNAME"), _env_value(env, "JIRA_API_TOKEN")
        if site.startswith("https://") and user and token:
            out.setdefault(site, (user, token))
    return out


def _jira_states(rows, sites, errors):
    """{url: closed?}: one bulk read per configured site and 100 keys (status category «done»). Keys Jira does not know are simply
    not in its answer. The credentials reach curl on stdin, not in its arguments."""
    by_site = {}
    for r in rows:
        site = r["url"].split("/browse/")[0]
        if site in sites:
            by_site.setdefault(site, {})[r["key"]] = r["url"]
    logins = _jira_logins() if by_site else {}
    curl = os.environ.get("GENIUS_PANEL_CURL") or "/usr/bin/curl"
    out = {}
    batches = [(s, k, list(k)[i:i + 100]) for s, k in by_site.items() for i in range(0, len(k), 100)]
    for site, keys, batch in batches:
        if site not in logins:
            continue
        auth = ":".join(logins[site]).replace("\\", "\\\\").replace('"', '\\"')
        try:
            r = subprocess.run([curl, "-q", "-sS", "--fail", "--config", "-", "-H", "Content-Type: application/json",
                                "--data", json.dumps({"issueIdsOrKeys": batch, "fields": ["status"]}),
                                f"{site}/rest/api/3/issue/bulkfetch"],
                               input=f'user = "{auth}"\n', capture_output=True, text=True, timeout=LOOKUP_TIMEOUT)
            issues = json.loads(r.stdout).get("issues") if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
            issues = None
        if not isinstance(issues, list):
            errors.append(f"ticket states: no answer from {site}")
            continue
        for issue in issues:
            category = (((issue.get("fields") or {}).get("status") or {}).get("statusCategory") or {}).get("key")
            if issue.get("key") in keys and category:
                out[keys[issue["key"]]] = category == "done"
    return out


def still_open(rows, errors):
    """The rows without the closed ones (a merged or closed PR, a closed issue, a done Jira ticket), in the same
    order. state/panel-tickets.json keeps {url: {"closed", "at"}}: closed stays, open is asked again after OPEN_TTL
    seconds. A row nobody could answer for stays."""
    path = _path("state", "panel-tickets.json")
    cache = {u: v for u, v in _read_json(path, {}).items() if isinstance(v, dict)}
    now = int(time.time())
    ask = [r for r in rows
           if not cache.get(r["url"], {}).get("closed") and now - (cache.get(r["url"], {}).get("at") or 0) >= OPEN_TTL]
    if ask:
        cfg_sites = config().get("jira")
        sites = {str(v).rstrip("/") for v in (cfg_sites if isinstance(cfg_sites, dict) else {}).values() if v}
        found = _github_states([r["url"] for r in ask if r["kind"] != "jira"], errors)
        found.update(_jira_states([r for r in ask if r["kind"] == "jira"], sites, errors))
        if found:
            cache.update({u: {"closed": closed, "at": now} for u, closed in found.items()})
            try:
                _write_json(path, cache)
            except OSError:
                pass
    return [r for r in rows if not cache.get(r["url"], {}).get("closed")]


def _meta(task_id):
    """A worker's launch record (state/<id>.meta) as a dict: harness, model, effort, hc_terminal."""
    out = {}
    try:
        with open(_path("state", f"{task_id}.meta"), encoding="utf-8") as f:
            for line in f:
                k, sep, v = line.rstrip("\n").partition("=")
                if sep:
                    out[k] = v
    except OSError:
        pass
    return out


def _wait_what(reason):
    """A declared wait, short: «waits for CI», «waits for heavy», «deploy», else the reason's first words."""
    text = re.sub(r"\[[a-z]+=[^\]]*\]", " ", reason or "")
    text = re.sub(r"\s+until\s+\S+.*$", "", text, flags=re.I).strip()
    low = text.lower()
    for word, label in (("heavy", "waits for heavy"), ("deploy", "deploy")):
        if re.search(rf"\b{word}", low):
            return label
    if re.search(r"\bci\b", low):
        return "waits for CI"
    words = text.split()
    return " ".join(words[:4])[:28]


def declared_waits(ids):
    """{task id: {"what", "minutes"}} for each worker whose last status line is a declared `paused:` wait.
    One bash call sources bin/fm-classify-lib.sh, which owns what a declared wait is (status_declared_wait_line)."""
    lib = os.path.join(CODE, "bin", "fm-classify-lib.sh")
    ids = [i for i in ids if i and re.fullmatch(r"[\w.-]+", i)]
    if not ids or not os.path.isfile(lib):
        return {}
    script = (f'. "$1"; shift; for id in "$@"; do f="{_path("state")}/$id.status"; [ -f "$f" ] || continue; '
              'l=$(status_declared_wait_line "$f") || continue; status_is_paused "$l" || continue; '
              'printf "%s\t%s\t%s\n" "$id" "$(status_line_at_epoch "$l" 2>/dev/null)" "$l"; done')
    code, out = _run(["/bin/bash", "-c", script, "bash", lib, *ids], 10)
    now, found = _now().timestamp(), {}
    for line in out.splitlines():
        tid, at, text = (line.split("\t", 2) + ["", ""])[:3]
        what = _wait_what(text.partition(":")[2])
        if tid and what:
            found[tid] = {"what": what, "minutes": max(0, int((now - int(at)) // 60)) if at.isdigit() else None}
    return found


TREE_STATE = {"working": "working", "paused": "paused", "done": "done", "blocked": "stuck", "failed": "stuck"}


def tree(snap):
    """Who runs what: the coordinator, and every worker it started whose terminal still exists, with its model.
    Sub-agents of a worker come from Herdr itself (the mod adds them under their parent terminal)."""
    try:
        name = (_read_json(_path("genius.config.json"), {}) or {}).get("name") or "coordinator"
    except AttributeError:
        name = "coordinator"
    kids = []
    tasks = [t for t in snap.get("tasks") or [] if (t.get("endpoint") or {}).get("exists") is not False]
    waits = declared_waits([t.get("id") for t in tasks])
    for t in tasks:
        ep = t.get("endpoint") or {}
        m = _meta(t.get("id") or "")
        cs = (t.get("current_state") or {}).get("state")
        kids.append({"id": t.get("id"), "kind": t.get("kind") or m.get("kind") or "",
                     "harness": m.get("harness") or t.get("harness") or "", "model": m.get("model") or "",
                     "effort": m.get("effort") or "", "state": TREE_STATE.get(cs, "idle"),
                     "project": project_name(t.get("project")),
                     "tag": tag_of(project_name(t.get("project")), (config().get("tags") or {})) if t.get("project") else "",
                     "target": ep.get("target"), "terminal": m.get("hc_terminal") or "",
                     "wait": waits.get(t.get("id")) if cs == "paused" else None})
    rank = {"working": 0, "stuck": 1, "paused": 2, "done": 3, "idle": 4}
    kids.sort(key=lambda k: (rank.get(k["state"], 9), k["id"] or ""))
    return {"name": name, "children": kids}


# ---------------------------------------------------------------- the heavy queue

WRAPPERS = {"sh", "bash", "zsh", "env", "exec", "npx", "-c", "-lc", "-lic"}


def _short_cmd(cmd):
    """The command as the owner reads it: no env assignments or shell wrappers, the program without its path."""
    words = str(cmd or "").replace('"', " ").replace("'", " ").split()
    while words:
        env = "=" in words[0] and not words[0].startswith("-")
        if not env:
            words[0] = os.path.basename(words[0]) or words[0]
        if not env and words[0] not in WRAPPERS:
            break
        words.pop(0)
    text = " ".join(words)
    return text if len(text) <= 80 else text[:79] + "\u2026"


def heavy_queue(cfg):
    """Who holds a heavy slot and who waits for one, from `<heavy> --json` (see the module doc)."""
    root = os.path.expanduser(cfg.get("ops_root") or ROOT)
    path = os.path.expanduser(cfg.get("heavy") or os.path.join(root, "bin", "heavy"))
    if not os.access(path, os.X_OK):
        return {"ok": False, "why": f"{path}: not found"}
    code, out = _run([path, "--json"], 10, cwd=root)
    try:
        d = json.loads(out) if code == 0 and out else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or not isinstance(d.get("holders", []), list) or not isinstance(d.get("waiting", []), list):
        return {"ok": False, "why": f"heavy --json: exit {code}" if code else "heavy --json: unreadable answer"}

    def num(v, fallback=0):
        return v if isinstance(v, int) and not isinstance(v, bool) else fallback

    def stamp(x, shift=0):
        return _stamp(_iso(x.get("since") + shift)) if isinstance(x.get("since"), (int, float)) else _stamp(_iso(x.get("since")))

    holders = [{"who": str(h.get("who") or "?"), "cmd": _short_cmd(h.get("cmd")), "since": stamp(h),
                "pool": "pg" if h.get("pool") == "pg" else "main"} for h in d.get("holders") or [] if isinstance(h, dict)]
    # bin/heavy queues a priority waiter a day earlier (PRIORITY_AHEAD); the panel shows the real minutes
    waits = [{"who": str(x.get("who") or "?"), "since": stamp(x, 86400 if x.get("priority") else 0),
              "pool": "pg" if x.get("pool") == "pg" else "main", "priority": bool(x.get("priority"))}
             for x in d.get("waiting") or [] if isinstance(x, dict)]
    slots, pg_slots = num(d.get("slots")), num(d.get("pg_slots"))
    stop = None
    ml = [m for m in d.get("ml") or [] if isinstance(m, dict)]
    quiet = d.get("quiet") if isinstance(d.get("quiet"), list) else []
    if not slots and ml:
        stop = {"kind": "ml", "what": _short_cmd(ml[0].get("cmd")), "gb": ml[0].get("gb")}
    elif not slots and quiet and quiet[0]:
        stop = {"kind": "quiet", "what": str(quiet[0]), "until": str(quiet[1]) if len(quiet) > 1 else ""}
    in_pool = lambda pool: len([h for h in holders if h["pool"] == pool])
    return {"ok": True, "holders": holders, "waiting": waits, "slots": slots, "pg_slots": pg_slots,
            "free": max(slots - in_pool("main"), 0), "pg_free": max(pg_slots - in_pool("pg"), 0), "stop": stop}


# ---------------------------------------------------------------- done today and hours

def done_today(errors):
    """The day's finished work. bin/genius day --json owns it when present; else the raw records of the day."""
    day_py = os.path.join(CODE, "bin", "lib", "day.py")
    if os.path.isfile(day_py):
        code, out = _run(["/usr/bin/python3", "-I", day_py, "day", "--json"], 15, cwd=ROOT)
        try:
            d = json.loads(out) if code == 0 else None
        except ValueError:
            d = None
        if isinstance(d, dict):
            return {"items": list(reversed(d.get("done_today") or [])), "count": d.get("done_count", 0)}
        errors.append(f"day: exit {code}")
    items = []
    try:
        with open(_path("state", f"done-{_owner_day()}.jsonl"), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                items.append((str(r.get("project", "")) + " " + str(r.get("text", ""))).strip())
    except OSError:
        pass
    items.reverse()
    return {"items": items, "count": len(items)}


FEED_MAX = 80
URL_RE = re.compile(r"https?://[^\s)»\]>,;]+|file://[^\s)»\]>,;]+")


def feed(snap, tags):
    """The day's live feed, newest first: what workers reported that was worth a word (state/branch-outcomes.jsonl,
    not the silent ones; «you» when it needed the owner), the waits that appeared today, and the owner's own «done»
    lines. Each row: at (ISO), kind (you | event | wait | done), project, tag, text, url (the first link, a click
    opens it). Only today (the owner's day): the feed starts empty every morning, nothing to clean by hand."""
    day = _owner_day()
    rows = []
    for line in _tail_lines(_path("state", "branch-outcomes.jsonl"), 4000):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        ep = r.get("epoch")
        if r.get("silent") or not isinstance(ep, (int, float)) or not r.get("summary"):
            continue
        at = datetime.fromtimestamp(ep).astimezone()
        if at.strftime("%Y-%m-%d") != day:
            continue
        name = _task_project(r.get("task") or "", snap, tags)
        text = str(r["summary"])
        m = URL_RE.search(text)
        rows.append({"at": _stamp(at.astimezone(timezone.utc)), "kind": "you" if r.get("verdict") == "captain" else "event",
                     "project": name, "tag": tag_of(name, tags) if name else "", "text": text,
                     "url": m.group(0).rstrip(".") if m else None, "key": f"o{r.get('seq', ep)}"})
    for w in waiting(snap, tags):
        at = _iso(w.get("since"))
        if at and at.astimezone().strftime("%Y-%m-%d") == day:
            rows.append({"at": w["since"], "kind": "wait", "project": w.get("project", ""), "tag": w.get("tag", ""),
                         "text": w.get("text", ""), "url": w.get("url"), "key": f"w{w.get('id')}"})
    try:
        with open(_path("state", f"done-{day}.jsonl"), encoding="utf-8") as fh:
            for i, line in enumerate(fh):
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("source") == "auto":            # the Stop hook's guesses: noise in a feed
                    continue
                at = _iso(r.get("at"))
                text = str(r.get("text", ""))
                m = URL_RE.search(text)
                rows.append({"at": _stamp(at.astimezone(timezone.utc)) if at else None, "kind": "done",
                             "project": str(r.get("project", "")), "tag": tag_of(str(r.get("project", "")), tags),
                             "text": text, "url": m.group(0) if m else None, "key": f"d{i}"})
    except OSError:
        pass
    try:
        import feed as own                              # the coordinator's own actions (bin/lib/feed.py)
        for i, r in enumerate(own.read(day)):
            name = str(r.get("project") or "")
            rows.append({"at": r.get("at"), "kind": "you" if r.get("kind") == "you" else "me", "project": name,
                         "tag": tag_of(name, tags) if name else "", "text": str(r.get("text", "")),
                         "url": r.get("url"), "key": f"f{i}"})
    except Exception as e:                              # the feed is optional: the panel stands without it
        pass
    seen_at = _iso(_read_json(_path("state", "owner-seen.json"), {}).get("at"))   # bin/lib/focus_hook.py
    for r in rows:
        t = _iso(r.get("at"))
        r["seen"] = bool(seen_at and t and t <= seen_at)
    away = _read_json(_path("state", "nudges.json"), {}).get("last_away")   # bin/lib/nudge.py: the owner was away
    if isinstance(away, dict) and isinstance(away.get("from"), (int, float)):
        a, b = away["from"], away.get("to") or away["from"]
        if datetime.fromtimestamp(a).strftime("%Y-%m-%d") == day:
            for r in rows:
                t = _iso(r.get("at"))
                r["new"] = bool(t and a <= t.timestamp() <= b)
            hm = lambda x: datetime.fromtimestamp(x).strftime("%H:%M")
            rows.append({"at": _stamp(datetime.fromtimestamp(a, timezone.utc)), "kind": "away", "project": "", "tag": "",
                         "text": f"відійшов о {hm(a)} · повернувся о {hm(b)}", "url": None, "key": f"away{int(a)}"})
    rows.sort(key=lambda x: x["at"] or "", reverse=True)
    return rows[:FEED_MAX]


def _task_project(task, snap, tags):
    """A task's project: its launch record, else its backlog item, else the tag its id starts with (web-… → WEB)."""
    if not task:
        return ""
    meta = _meta(task).get("project")
    if meta:
        return project_name(meta)
    for rec in (snap.get("backlog") or {}).get("records") or []:
        if rec.get("id") == task and rec.get("repo"):
            return rec["repo"]
    head = task.split("-")[0].lower()
    for name, tag in (tags or {}).items():
        if str(tag).split()[-1].lower() == head:
            return name
    return ""


def _tail_lines(path, n):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.readlines()[-n:]
    except OSError:
        return []


def hours():
    return {"tracked": None, "target": 8, "source": None,
            "note": "Jira worklog: у genius-ai-pro ще немає доступу на читання"}


# ---------------------------------------------------------------- the whole panel

def outside_frame(frame, name, tags):
    """True when the day has a frame and this project (matched by name, tag, or the tag's last word) is not in it."""
    if not frame or not frame.get("projects") or not name:
        return False
    want = {str(x).strip().lower() for x in frame["projects"]}
    tag = tag_of(name, tags)
    return not ({name.lower(), tag.lower(), tag.split()[-1].lower()} & want)


def apply_frame(p, tags):
    """Mark the rows of other projects "muted" (see the section `focus` above). Red rows are never muted."""
    fr = p["focus"].get("frame")
    for row in p["waiting"]:
        row["muted"] = outside_frame(fr, row.get("project"), tags) and not row.get("red")
    for row in (p["tree"] or {}).get("children", []):
        row["muted"] = outside_frame(fr, row.get("project"), tags) and row.get("state") != "stuck"
    return p


def build():
    errors = []
    cfg = config()
    tags = cfg.get("tags") if isinstance(cfg.get("tags"), dict) else {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_snap = pool.submit(fleet, errors)
        f_done = pool.submit(done_today, errors)
        f_heavy = pool.submit(heavy_queue, cfg)
        snap = f_snap.result()
        done = f_done.result()
        heavy = f_heavy.result()
    return apply_frame({"schema": "genius-panel.v1", "generated": _stamp(_now()), "root": ROOT,
                        "focus": focus_read(), "waiting": waiting(snap, tags), "later": later_summary(snap, tags),
                        "tickets": tickets(cfg, snap, errors),
                        "done": done, "hours": hours(), "tree": tree(snap),
                        "heavy": heavy, "feed": feed(snap, tags), "errors": errors}, tags)


def show(p):
    f = p["focus"]
    T = _ui_words()
    print(f"🎯 {T['focus']}" + (f" ({T['yesterday']})" if f.get("stale") else ""))
    if f.get("frame"):
        print("  🧭 " + ", ".join(f["frame"]["projects"]) + (f" · {f['frame']['note']}" if f["frame"]["note"] else ""))
    for i in f["items"]:
        print(f"  {'✅' if i.get('done') else '•'} {i['text']}")
    for h in f["hands_off"]:
        print(f"  🚫 {h}")
    inside = [w for w in p["waiting"] if not w.get("muted")]
    print(f"🙋 {T['waiting']} ({len(inside)})")
    for w in inside:
        print(f"  {'🔴 ' if w.get('red') else ''}{w['tag']} {w['text']} · {w['url'] or '—'}")
    if len(inside) < len(p["waiting"]):
        print(f"  ▸ {T['out_of_focus']} · {len(p['waiting']) - len(inside)}")
    if p["later"]["count"]:
        print(f"  ⏸ {T['later']} · {p['later']['count']}")
    print(f"🎫 {T['tickets']} ({len(p['tickets'])})")
    for x in p["tickets"]:
        print(f"  {x['key']} {x['title']} · {x['url']}")
    q = p["heavy"]
    print(f"🏋 {T['heavy']} ({len(q.get('waiting') or [])})" + ("" if q["ok"] else f" · {q['why']}"))
    for x in q.get("holders") or []:
        print(f"  ▶ {x['who']} · {x['cmd']}{' · pg' if x['pool'] == 'pg' else ''}")
    for x in q.get("waiting") or []:
        print(f"  ⏳ {x['who']}")
    h = p["hours"]
    print(f"✅ Done today ({p['done']['count']}) · ⏱ {h['tracked'] if h['tracked'] is not None else '—'} / {h['target']}h")
    for e in p["errors"]:
        print(f"⚠️ {e}")


# ---------------------------------------------------------------- install into Herdr

def _ours(mod_dir):
    return os.path.isfile(os.path.join(mod_dir, "root.json"))


def _legacy_tags(folder):
    tags = {}
    base = os.path.join(os.path.expanduser(folder), "data", "projects")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        t = _read_json(os.path.join(base, name, "project.json"), {}).get("tag")
        if t and not name.startswith("_"):
            tags[name] = t
    return tags


def _env_value(path, name):
    """One NAME=value line of an env file (only that line is read; secrets next to it stay unread), or None."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            for line in fh:
                k, sep, v = line.strip().partition("=")
                if sep and k.strip() == name:
                    return v.strip().strip("'\"") or None
    except OSError:
        pass
    return None


def _legacy_jira(folder):
    """{"AF": "https://<site>.atlassian.net"}: the Jira project keys of every tracker in <folder>/data/projects/*/
    project.json, each with its site (the tracker's "url", else JIRA_URL of its env_file)."""
    out = {}
    base = os.path.join(os.path.expanduser(folder), "data", "projects")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        tr = _read_json(os.path.join(base, name, "project.json"), {}).get("tracker")
        if name.startswith("_") or not isinstance(tr, dict) or tr.get("type") != "jira":
            continue
        site = tr.get("url") or (_env_value(tr["env_file"], "JIRA_URL") if tr.get("env_file") else None)
        for k in tr.get("keys") or []:
            if site:
                out[str(k)] = site.rstrip("/")
    return out


def _legacy_heavy(folder):
    """<folder>/bin/heavy when it exists and is executable (the heavy queue the panel reads), else None."""
    path = os.path.join(os.path.expanduser(folder), "bin", "heavy")
    return path if os.path.isfile(path) and os.access(path, os.X_OK) else None


def _find(node, node_id):
    if node.get("id") == node_id:
        return node
    for c in node.get("children", []):
        hit = _find(c, node_id)
        if hit:
            return hit
    return None


# The left column under the brand: spaces, then who works (coordinator → workers → their sub-agents), then who holds
# and who waits for the heavy queue, then the day's finished work (progress of the day, no tracked hours).
# Shares of the height (spaces 25-30 %, the tree 20-25 %).
SIDEBAR_SHARE = {"spaces": 28, "tree": 22, "heavy": 18, "done": 32}


def layout_from(main, current):
    """Herdr's layout `genius`: `main` with the spaces block of the current `genius` layout kept as it is (the owner
    switches spaces there as a viewer), Herdr's agents list replaced by the tree of who works (coordinator → workers → sub-agents), and one right column with the whole panel. The status bar of the current layout stays (the models line)."""
    lay = json.loads(json.dumps(main))
    lists = _find(lay, "sidebar-lists")
    spaces = _find(current, "spaces") if current else None
    if lists is not None:
        keep = [c for c in lists.get("children", []) if c.get("id") == "spaces"]
        if spaces:
            keep = [json.loads(json.dumps(spaces))]
        for c in keep:                       # spaces take 25-30 % of the height
            c["size"] = {"weight": SIDEBAR_SHARE["spaces"]}
        keep.append({"id": "tree", "type": "block", "size": {"weight": SIDEBAR_SHARE["tree"]}, "min": 80,
                     "content": {"mod": MOD, "props": {"section": "tree"}}})
        keep.append({"id": "heavy", "type": "block", "size": {"weight": SIDEBAR_SHARE["heavy"]}, "min": 60,
                     "content": {"mod": MOD, "props": {"section": "heavy"}}})
        keep.append({"id": "done", "type": "block", "size": {"weight": SIDEBAR_SHARE["done"]}, "min": 80,
                     "content": {"mod": MOD, "props": {"section": "done"}}})
        lists["children"] = keep
    status_now = _find(current, "status") if current else None
    status = _find(lay, "status")
    if status is not None and status_now:
        status.clear()
        status.update(json.loads(json.dumps(status_now)))
    lay.setdefault("children", []).append({
        "id": "genius", "type": "column", "size": {"px": 340}, "children": [{
            "id": "genius-panel", "type": "block", "radius": 10, "border": {"width": 1, "color": "border"},
            "background": "chrome", "content": {"mod": MOD, "props": {"section": "panel"}}}]})
    return lay


# The in-shelf avatar's art of an older mod: the avatar is now its own window (avatar/run).
OLD_ART = ("avatar/idle.png", "avatar/talk.webp")


def install(args):
    dry = "--dry-run" in args
    want_layout = "--layout" in args

    def opt(name):
        return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None

    src = os.path.join(CODE, "herdr", MOD)
    dst = os.path.join(HERDR, "mods", MOD)
    if not os.path.isdir(HERDR):
        print(f"Herdr not found ({HERDR}): nothing to install.")
        return 1
    if os.path.exists(dst) and not _ours(dst):
        print(f"❌ {dst} exists and is not genius-ai's (no root.json): left as is.")
        return 1
    plan = [f"copy {src} → {dst}", f"write {dst}/root.json → {ROOT}"]
    cfg = config()
    tags_from, ops_from = opt("--tags-from"), opt("--ops-from")
    if tags_from:
        plan.append(f"tags and Jira keys from {tags_from}/data/projects/*/project.json → config/panel.json")
        if _legacy_heavy(tags_from):
            plan.append(f"heavy = {_legacy_heavy(tags_from)} → config/panel.json")
    if ops_from:
        plan.append(f"ops_root = {ops_from} → config/panel.json")
    lay_path = os.path.join(HERDR, "layouts", "genius.json")
    if want_layout:
        plan.append(f"write {lay_path} (the old one → genius.json.bak-<time>)")
    for p in plan:
        print(("would " if dry else "") + p)
    if dry:
        return 0
    files = ("main.js", "model.js", "mod.json")
    for name in files:
        if not os.path.isfile(os.path.join(src, name)):
            print(f"❌ {src}/{name} is missing")
            return 1
    os.makedirs(dst, exist_ok=True)
    for name in files:
        shutil.copyfile(os.path.join(src, name), os.path.join(dst, name))
    for name in OLD_ART:
        if os.path.isfile(os.path.join(dst, name)):
            os.remove(os.path.join(dst, name))
    if os.path.isdir(os.path.join(dst, "avatar")) and not os.listdir(os.path.join(dst, "avatar")):
        os.rmdir(os.path.join(dst, "avatar"))
    _write_json(os.path.join(dst, "root.json"), {"root": ROOT})
    if tags_from or ops_from:
        if tags_from:
            cfg["tags"] = {**_legacy_tags(tags_from), **(cfg.get("tags") or {})}
            cfg["jira"] = {**_legacy_jira(tags_from), **(cfg.get("jira") or {})}
            if _legacy_heavy(tags_from) and not cfg.get("heavy"):
                cfg["heavy"] = _legacy_heavy(tags_from)
        if ops_from:
            cfg["ops_root"] = ops_from
        _write_json(_path("config", "panel.json"), cfg)
    if want_layout:
        main = _read_json(os.path.join(HERDR, "layouts", "main.json"), {})
        if not main:
            print("❌ Herdr's layouts/main.json is missing: the layout is not written")
            return 1
        current = _read_json(lay_path, {})
        if current:
            shutil.copyfile(lay_path, f"{lay_path}.bak-{int(time.time())}")
        _write_json(lay_path, layout_from(main, current))
    print("✅ installed. Check: herdr-app check " + dst)
    return 0


def main():
    a = sys.argv[1:]
    if a[:1] == ["focus"]:
        return focus_cmd(a[1:])
    if a[:1] == ["waits"]:
        return waits_cmd(a[1:])
    if a[:1] == ["panel"]:
        a = a[1:]
    if a[:1] == ["install"]:
        return install(a[1:])
    if a in ([], ["--json"]):
        p = build()
        if a:
            print(json.dumps(p, ensure_ascii=False))
        else:
            show(p)
        return 0
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
