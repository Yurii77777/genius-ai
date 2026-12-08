"""The avatar's reminders: what waits for the owner in today's focus, said aloud now and then, never as spam.

    bin/genius nudge [--from-panel '<json>']   the one phrase to say now, or nothing; the panel mod (herdr/genius-status)
                                               asks every minute while the avatar's window is open and hands the phrase
                                               to voice/bin/speak. --from-panel takes {"focus", "waiting"} of the panel
                                               it already read; without it the script reads them itself.
    bin/genius nudge later                     the last thing said goes aside for 2 h (a double click on the avatar)
    bin/genius nudge now                       what waits for the owner right now, as one phrase (a click on the
                                               avatar says it): the waits, red first, else the open focus items
    bin/genius nudge status                    the counters of today, as JSON
    bin/genius nudge at <HH:MM> "<text>"       a one-time reminder today (Kyiv time): said first when it is due, and put
                                               into the day's feed as 🙋 so it is seen even with the avatar closed

What is said, by these rules (the owner's word of 2026-12-08), first match wins:
  silence      a quiet window of genius.config.json (load.quiet), the voice off, a dictation recording in progress
  urgent       a wait never seen before that is red or a PR ready for the merge: at once, each once, three at most
  focus        an item of the focus opened or closed, or the frame changed: once, naming WHAT («У фокусі новий
               пункт: …», «Пункт фокусу закрито: …»); rewording an item (its next step) is silent
  summary      once a day at nudge.summary_at (default 17:00, Kyiv): one line on what waits OUTSIDE the focus
  reminder     one wait of the focus or one open priority of the focus itself (red first, then what was said
               longest ago, so waits and priorities take turns): at most every 45 min, the same wait at most every
               3 h, at most 6 a day; a wait put aside by `later` stays silent for 2 h
Away and back (the owner's word of 2026-12-08): macOS's idle time (no key, no mouse) of nudge.away_min (default 5)
means the owner is away: the avatar says nothing and only collects. The first call after he is back says one short
summary of what happened meanwhile (the day's feed since he left: what needs him first, then the latest events), and
records the away span in state/nudges.json → last_away {from, to}: the panel's feed draws the line «відійшов о …»
there and highlights what came while he was away.
Mood: the panel mod passes "mood" (calm | amber | red, its traffic light of what needs the owner); it goes to
voice/run/avatar-mood, and the avatar tints the hologram by it and wears the matching face. A merge or a release of the
feed in the last 10 min goes to voice/run/avatar-joy (its epoch): the avatar smiles once for it.
Inside the focus: the projects of the day's frame when one is set; else a wait whose project (its name, its tag or
the tag's last word, e.g. WEB) is named in an open priority; with no open priority every wait is inside. Red is always
inside. The numbers live in genius.config.json → nudge (every_min, same_every_min, per_day, later_min, summary_at).
State: state/nudges.json (this script alone writes it). The first call after a gap of 10 min (the avatar was closed)
says nothing urgent: what came meanwhile is taken as seen, so opening the avatar never fires a burst.
"""
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import panel  # noqa: E402

ROOT = panel.ROOT
TZ = "Europe/Kyiv"
DEFAULTS = {"away_min": 5, "every_min": 45, "same_every_min": 180, "per_day": 6, "later_min": 120, "summary_at": "17:00"}
STATE = os.path.join(ROOT, "state", "nudges.json")


def now_ts():
    v = os.environ.get("GENIUS_NOW")
    return float(v) if v else datetime.now(timezone.utc).timestamp()


def local(ts):
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(ts, ZoneInfo(TZ))
    except Exception:
        return datetime.fromtimestamp(ts)


def cfg():
    c = panel.config()
    n = c.get("nudge") if isinstance(c.get("nudge"), dict) else {}
    return {**DEFAULTS, **n}, c


def plain(s):
    s = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️‍]", "", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()


def short(text, n=90):
    t = plain(text)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def who(row):
    tag = plain(row.get("tag")) or plain(row.get("project"))
    return ", ".join(x for x in (tag, short(row.get("text"))) if x)


def names_of(row, tags):
    name = row.get("project") or ""
    out = {name} if name else set()
    for tag in {plain(row.get("tag")), plain(panel.tag_of(name, tags)) if name else ""}:
        if tag:
            out |= {tag, tag.split()[-1]}
    return out


def in_focus(row, focus, tags):
    if row.get("red"):
        return True
    fr = focus.get("frame")
    if fr and fr.get("projects"):
        return not row.get("muted")
    texts = [i.get("text", "") for i in focus.get("items") or [] if not i.get("done")]
    if not texts or focus.get("stale"):
        return True
    blob = " ".join(texts)
    return any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", blob, re.I) for n in names_of(row, tags))


def focus_key(focus):
    """What counts as a change of the focus: an item opened or closed, or the frame's projects. Rewording an item
    (bin/genius focus set: the next step of the same item) is not a change: the avatar kept saying «Фокус змінився»
    after every such edit (the owner's bug report of 2026-12-08)."""
    fr = focus.get("frame") or {}
    raw = json.dumps([len(open_items(focus)), fr.get("projects")], ensure_ascii=False)
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def open_items(focus):
    return [i.get("text") or "" for i in focus.get("items") or [] if not i.get("done")]


def focus_change(old, new, focus, names, tail):
    """One phrase that says WHAT changed: the item added, the item closed, or the new frame."""
    added = [t for t in new if t not in old]
    gone = [t for t in old if t not in new]
    if len(new) > len(old) and added:
        return f"У фокусі новий пункт: {short(added[-1], 110)}. {tail.capitalize()}"
    if len(new) < len(old):
        left = f"Лишилось {len(new)}." if new else "Фокус порожній."
        return (f"Пункт фокусу закрито: {short(gone[0], 110)}. {left}" if gone else f"Пункт фокусу закрито. {left}")
    return f"Фокус змінився: тепер {names}, {tail}" if names else ""


def focus_names(focus, tags, inside):
    fr = focus.get("frame") or {}
    if fr.get("projects"):
        return ", ".join(fr["projects"])
    seen = []
    for r in inside:
        t = plain(r.get("tag")) or r.get("project") or ""
        if t and t not in seen:
            seen.append(t)
    return ", ".join(seen[:3])


def silent(c):
    """Why the avatar keeps quiet now, else ''."""
    try:
        import load
        why, until = load.quiet_now()
        if why:
            return f"quiet window {why} until {until}"
    except Exception:
        pass
    if not ((c.get("voice") or {}).get("enabled", True)):
        return "voice off"
    run = os.path.join(ROOT, "voice", "run")
    if os.path.exists(os.path.join(run, "speak.off")):
        return "voice off"
    pid = os.path.join(run, "recording.pid")
    try:
        with open(pid) as fh:
            os.kill(int(fh.read().strip()), 0)
        return "dictation"
    except (OSError, ValueError):
        return ""


def idle_s():
    """Seconds since the last key or mouse event (macOS IOHIDSystem); GENIUS_IDLE overrides it for tests; 0 on error."""
    if os.environ.get("GENIUS_IDLE"):
        return float(os.environ["GENIUS_IDLE"])
    try:
        import subprocess
        out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=5).stdout
        m = re.search(r'"HIDIdleTime" = (\d+)', out)
        return int(m.group(1)) / 1e9 if m else 0.0
    except Exception:
        return 0.0


def welcome(feed, since, now):
    """«Поки тебе не було …»: what of the day's feed came after `since`, what needs the owner first."""
    def ts(x):
        d = panel._iso(x.get("at"))
        return d.timestamp() if d else 0
    new = [x for x in feed or [] if since <= ts(x) <= now]
    if not new:
        return "З поверненням. Поки тебе не було, нічого нового."
    you = [x for x in new if x.get("kind") in ("you", "wait")]
    rest = [x for x in new if x not in you]
    parts = [f"Поки тебе не було: {len(new)} {'подія' if len(new) == 1 else 'подій' if len(new) >= 5 else 'події'}."]
    if you:
        parts.append(f"Тебе чекає: {short(you[0].get('text'), 110)}" + (f" І ще {len(you) - 1}." if len(you) > 1 else "."))
    if rest:
        parts.append(f"Останнє: {short(rest[0].get('text'), 110)}.")
    return " ".join(parts)


def stamp_seen(now):
    """state/owner-seen.json: the owner got the update at `now` (the panel's feed marks what came before as seen)."""
    panel._write_json(os.path.join(ROOT, "state", "owner-seen.json"),
                      {"at": datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})


def write_mood(mood):
    """voice/run/avatar-mood: the hologram's color (calm | amber | red); the avatar reads it. Written only on a change."""
    path = os.path.join(ROOT, "voice", "run", "avatar-mood")
    try:
        with open(path, encoding="utf-8") as fh:
            if fh.read().strip() == mood:
                return
    except OSError:
        pass
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(mood + "\n")
    except OSError:
        pass


JOY = re.compile(r"^(Влила|Злила|Злито|Merged)\b|\bзлит[оаи] в (develop|main)\b|\bреліз\b.*\b(викотила|викочено|на проді)\b", re.I)


def write_joy(feed, now):
    """voice/run/avatar-joy: the epoch of the newest merge or release of the feed in the last 10 min; the avatar
    smiles once for each new value. Written only when it moves forward."""
    best = 0
    for r in feed or []:
        if not JOY.search(str(r.get("text") or "")):
            continue
        try:
            ts = datetime.strptime(str(r.get("at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
        if now - 600 <= ts <= now + 60:
            best = max(best, int(ts))
    if not best:
        return
    path = os.path.join(ROOT, "voice", "run", "avatar-joy")
    try:
        with open(path, encoding="utf-8") as fh:
            if int(fh.read().strip() or 0) >= best:
                return
    except (OSError, ValueError):
        pass
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"{best}\n")
    except OSError:
        pass


NOW_CACHE = os.path.join(ROOT, "state", "nudge-now.json")


def paused_keys(now):
    """Names and tags of projects on pause (data/projects/<name>/project.json → paused.until in the future)."""
    keys = set()
    base = os.path.join(ROOT, "data", "projects")
    for name in os.listdir(base) if os.path.isdir(base) else []:
        j = panel._read_json(os.path.join(base, name, "project.json"), {})
        until = (j.get("paused") or {}).get("until") if isinstance(j.get("paused"), dict) else None
        try:
            if until and datetime.strptime(until.replace("Z", ""), "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc).timestamp() > now:
                keys |= {name, plain(j.get("tag"))}
        except ValueError:
            continue
    return {k for k in keys if k}


def now_phrase(focus, rows, paused=frozenset()):
    """A click on the avatar: what waits right now. Red first, then the rest; with no wait, the open focus."""
    def clean(t):
        return short(re.sub(r"https?://\S+|\(\s*\)", "", str(t or "")), 110)
    waits = [r for r in rows if not r.get("muted")
             and plain(r.get("tag")) not in paused and str(r.get("project") or "") not in paused]
    waits.sort(key=lambda r: not r.get("red"))
    if waits:
        head = waits[0]
        tag = plain(head.get("tag")) or plain(head.get("project"))
        text = f"Тебе чекає: {tag + ', ' if tag else ''}{clean(head.get('text'))}"
        more = len(waits) - 1
        return text + (f". І ще {more}." if more else ".")
    items = [clean(i.get("text")) for i in (focus.get("items") or []) if not i.get("done")]
    if items:
        return "На тебе зараз нічого не чекає. У фокусі: " + "; ".join(items[:3]) + "."
    return "На тебе зараз нічого не чекає."


def read_state():
    s = panel._read_json(STATE, {})
    for k, v in (("said", {}), ("later", {}), ("seen", [])):
        if not isinstance(s.get(k), type(v)):
            s[k] = v
    return s


def panel_data(arg):
    if arg:
        d = json.loads(arg)
        return d.get("focus") or {}, d.get("waiting") or [], d.get("feed") or []
    errors = []
    c = panel.config()
    tags = c.get("tags") if isinstance(c.get("tags"), dict) else {}
    snap = panel.fleet(errors)
    p = {"focus": panel.focus_read(), "waiting": panel.waiting(snap, tags), "tree": None}
    panel.apply_frame(p, tags)
    return p["focus"], p["waiting"], panel.feed(snap, tags)


def decide(focus, rows, s, n, c, now, feed=None, idle=0.0):
    """(phrase, state) for this minute. Pure apart from the clock: the tests drive it with GENIUS_NOW."""
    tags = c.get("tags") if isinstance(c.get("tags"), dict) else {}
    day = local(now).strftime("%Y-%m-%d")
    if s.get("day") != day:
        s.update(day=day, count=0)
    ids = [r["id"] for r in rows if r.get("id")]
    first = "focus_key" not in s
    if first:                                   # the first call ever: everything that waits is taken as seen
        s.update(seen=ids, focus_key=focus_key(focus), focus_items=open_items(focus), called=now)
        return "", s
    s["later"] = {k: v for k, v in s["later"].items() if v > now}
    s["said"] = {k: v for k, v in s["said"].items() if k in ids or k.startswith("focus:")}
    inside = [r for r in rows if in_focus(r, focus, tags)]
    outside = [r for r in rows if r not in inside]
    if idle >= int(n["away_min"]) * 60:                 # away: collect, say nothing, keep «seen» for the return
        s.setdefault("away_since", now - idle)
        s["called"] = now
        return "", s
    if s.get("away_since"):                             # back: one summary, and the line in the feed
        since = s.pop("away_since")
        s["last_away"] = {"from": since, "to": now}
        s.update(seen=ids, called=now)
        if silent(c):
            return "", s                                # not said: the owner still has to get it, amber stays
        stamp_seen(now)                                 # said aloud: delivered, so seen
        return welcome(feed, since, now), s
    gap_call = now - s.get("called", now) > 600         # the avatar was closed: what came meanwhile is no news
    s["called"] = now
    if silent(c):
        return "", s                                    # «seen» stays: an urgent wait is said after the silence
    seen = set(ids if gap_call else s["seen"])
    s["seen"] = ids

    due = [x for x in s.get("at", []) if x["ts"] <= now]
    if due:
        s["at"] = [x for x in s["at"] if x["ts"] > now]
        try:
            import feed
            for x in due:
                feed.add(x["text"], kind="you")
        except Exception:
            pass
        return " ".join(f"Нагадування: {x['text']}" for x in due), s

    fresh = [r for r in rows if r.get("id") not in seen and (r.get("red") or r.get("kind") == "merge")]
    if fresh:
        fresh = sorted(fresh, key=lambda r: not r.get("red"))[:3]
        for r in fresh:
            s["said"][r["id"]] = now
        s["last_id"] = fresh[-1]["id"]
        return " ".join(f"{'Увага, червоне' if r.get('red') else 'Готове до мержу'}: {who(r)}." for r in fresh), s

    key = focus_key(focus)
    if key == s.get("focus_key"):
        s["focus_items"] = open_items(focus)            # reworded items: remember them silently
    if key != s.get("focus_key"):
        s["focus_key"] = key
        s["last_at"] = now
        old, new = s.get("focus_items"), open_items(focus)
        s["focus_items"] = new
        if old is None:                                 # no earlier list to compare with: nothing true to say
            return "", s
        names = focus_names(focus, tags, inside)
        tail = f"на тебе тут чекає {len(inside)}." if inside else "на тебе тут нічого не чекає."
        return focus_change(old, new, focus, names, tail), s

    if s.get("summary_day") != day and local(now).strftime("%H:%M") >= str(n["summary_at"]):
        s["summary_day"] = day
        if outside:
            by = {}
            for r in outside:
                t = plain(r.get("tag")) or r.get("project") or "інше"
                by[t] = by.get(t, 0) + 1
            parts = ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])[:4])
            return f"Підсумок дня поза фокусом: чекає {len(outside)}. {parts}.", s

    if s.get("count", 0) >= int(n["per_day"]) or now - s.get("last_at", 0) < int(n["every_min"]) * 60:
        return "", s
    gap = int(n["same_every_min"]) * 60
    own = [{"id": "focus:" + hashlib.sha1(i["text"].encode()).hexdigest()[:8], "kind": "focus", "text": i["text"]}
           for i in focus.get("items") or [] if i.get("text") and not i.get("done") and not focus.get("stale")]
    pick = [r for r in inside + own if r["id"] not in s["later"] and now - s["said"].get(r["id"], 0) >= gap]
    if not pick:
        return "", s
    # red first, then whatever was said longest ago (waits and the owner's own priorities take turns), then the oldest
    pick.sort(key=lambda r: (not r.get("red"), s["said"].get(r["id"], 0), r.get("since") or "9999"))
    r = pick[0]
    s["said"][r["id"]] = now
    s.update(last_at=now, last_id=r["id"], count=s.get("count", 0) + 1)
    if r.get("kind") == "focus":
        return f"Фокус дня: {short(r['text'], 140)}", s
    q = short(r.get("question"), 80) if r.get("kind") == "hold" else ""
    return f"Нагадую: {who(r)}." + (f" {q}" if q and q != short(r.get("text"), 80) else ""), s


def main(argv):
    n, c = cfg()
    now = now_ts()
    if argv[:1] == ["later"]:
        s = read_state()
        if not s.get("last_id"):
            print("nothing was said yet")
            return 0
        s["later"][s["last_id"]] = now + int(n["later_min"]) * 60
        panel._write_json(STATE, s)
        print(f"later: {s['last_id']} for {n['later_min']} min")
        return 0
    if argv[:1] == ["at"] and len(argv) >= 3:
        hh, mm = (int(x) for x in argv[1].split(":"))
        when = local(now).replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
        s = read_state()
        s.setdefault("at", []).append({"ts": when, "text": " ".join(argv[2:])})
        panel._write_json(STATE, s)
        print(f"at {argv[1]}: {' '.join(argv[2:])}")
        return 0
    if argv[:1] == ["now"]:
        # The panel's last read (every minute) when fresh: a click answers at once; else a read of its own.
        c = panel._read_json(NOW_CACHE, {})
        if isinstance(c, dict) and now - float(c.get("ts") or 0) < 150:
            focus, rows = c.get("focus") or {}, c.get("waiting") or []
        else:
            focus, rows, _ = panel_data(None)
        print(now_phrase(focus, rows, paused_keys(now)))
        return 0
    if argv[:1] == ["status"]:
        print(json.dumps(read_state(), ensure_ascii=False, indent=1))
        return 0
    arg = argv[argv.index("--from-panel") + 1] if "--from-panel" in argv else None
    focus, rows, feed = panel_data(arg)
    panel._write_json(NOW_CACHE, {"ts": now, "focus": focus, "waiting": rows})
    if arg:
        mood = json.loads(arg).get("mood")
        if mood in ("calm", "amber", "red"):
            write_mood(mood)
    write_joy(feed, now)
    phrase, s = decide(focus, rows, read_state(), n, c, now, feed, idle_s())
    panel._write_json(STATE, s)
    if phrase:
        print(phrase)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
