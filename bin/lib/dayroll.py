"""The owner's day: when a day starts, how it is closed, and what it leaves behind.

    bin/genius day close [--words "<owner's words>"]   the owner ends the day: the day's record, and state/handoff.md
    bin/genius day open [--json]                       start today if it is a new day (closes the old one by itself)
    bin/genius day status [--json]                     the marker, the owner's day, and the settings in force
    (bin/lib/day_hook.py calls tick() on the owner's first message of a new day)

A day is not the calendar date. It is the local date, shifted by `day.rollover` (default 04:00), in the owner's
time zone: a message at 00:30 still belongs to the day before. Nothing here knows an hour, a weekday or a language:
every setting comes from the system and is replaced by the block `day` of genius.config.json (all keys optional,
null = take it from the system):

    timezone       IANA name; else $TZ, else /etc/localtime, else the offset of this Mac
    rollover       "HH:MM", the first minute of a new day; else 04:00
    first_weekday  mon..sun; else AppleFirstWeekday, else the region of the locale
    clock          12 | 24; else AppleICUForce24HourTime, else the region of the locale
    work_days      ["mon", ...]; else the working week of the region of the locale
    ui_language    uk | en; else `language` of the config, else the language of the locale, else en

State (personal data): state/day/state.json {"opened", "closed", "closed_by", "tz"}; the archive of a day is
state/day/<YYYY-MM-DD>.json {date, tz, closed_by, closed_at, focus, done, carried, handoff, sources}.
state/waits-later.json {id: {until, kind, project, tag, text, url, set_at}} holds the waits the owner put aside to a date
(`bin/genius waits later`, bin/lib/panel.py); `tick()` offers the ones that came due in the morning brief, once.
Every item of `carried` has a `ref` (a URL, a file, an id): a line with no source is not written down.
The summary is read from records only (the focus, the done records, the operations, the fleet snapshot), never from
an agent's memory. The clock of the tests is GENIUS_NOW (ISO 8601; with no offset it is read in the owner's zone).
Standard library only, Python 3.9. tick() never raises into a hook: the caller catches and exits 0.
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:                                 # Python < 3.9: the offset of this Mac is the only zone
    ZoneInfo = None

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
ROOT = os.environ.get("GENIUS_HOME") or os.path.dirname(os.path.dirname(HERE))
DEFAULT_ROLLOVER = "04:00"
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
LOCK_STALE = 15                                     # seconds: a lock older than this belongs to a dead process
HANDOFF_SECTIONS = ("needs", "done", "running", "next")

# Regions (CLDR) whose week starts on Sunday / Saturday; whose working week is Sunday-Thursday; whose clock is 12 h.
SUNDAY_START = set("AG AS BD BR BS BT BW BZ CA CO DM DO ET GT GU HK HN ID IL IN JM JP KE KH KR LA MH MM MO MT MX "
                   "MZ NI NP PA PE PH PK PR PT PY SA SG SV TH TT TW UM US VE VI WS YE ZA ZW".split())
SATURDAY_START = set("AE AF BH DJ DZ EG IQ IR JO KW LY OM QA SD SY".split())
SUN_THU_WEEK = set("AF BH DZ EG IL IQ JO KW LY OM QA SA SD SY YE".split())
CLOCK_12 = set("US CA AU NZ IN PH PK BD MY CO EG SA MX".split())

TEXT = {
    "uk": {
        "needs": "Потрібно від тебе", "done": "Зроблено", "running": "Триває", "next": "Далі",
        "nothing": "Тут нічого немає.", "owner_words": "Слова власника", "title": "Передача дня",
        "by_owner": "закрито тобою", "by_auto": "авто-закрито зранку",
        "yesterday": "Вчора", "done_n": "зроблено", "left_n": "недороблено", "left": "Не закінчили",
        "night": "Чекало на тебе", "ask": "На чому сьогодні? Назви проєкти/речі або «все як було».",
        "noday": "Попереднього дня в записах немає.", "back": "Повертається з відкладеного",
    },
    "en": {
        "needs": "Needs you", "done": "Done", "running": "Running", "next": "Next",
        "nothing": "Nothing here.", "owner_words": "In the owner's words", "title": "Handoff",
        "by_owner": "closed by you", "by_auto": "closed automatically this morning",
        "yesterday": "Yesterday", "done_n": "done", "left_n": "left open", "left": "Not finished",
        "night": "Waited for you", "ask": "What is today about? Name projects or things, or «as it was».",
        "noday": "No record of the day before.", "back": "Back from deferred",
    },
}

# Weekday words of `waits later <item> <when>` (lower case, apostrophes removed): any of them names the weekday.
DAY_WORDS = {
    0: "пн пон понеділок понеділка mon monday",
    1: "вт вів вівторок вівторка tue tues tuesday",
    2: "ср сер середа середу середи wed wednesday",
    3: "чт чет четвер четверга thu thur thurs thursday",
    4: "пт пят пятниця пятницю пятниці fri friday",
    5: "сб суб субота суботу суботи sat saturday",
    6: "нд нед неділя неділю неділі sun sunday",
}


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


def _defaults(key, timeout=1.0):
    """`defaults read -g <key>` of this Mac, or "" (no such key, no `defaults`, too slow)."""
    try:
        r = subprocess.run(["defaults", "read", "-g", key], capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def day_config():
    """The block `day` of genius.config.json as a dict; a missing, broken or wrong-typed config gives {}."""
    block = _read_json(_path("genius.config.json"), {}).get("day")
    return block if isinstance(block, dict) else {}


def locale():
    """(language, region) of the owner's locale: «en_US@rg=uazzzz» → ("en", "UA"). The `rg` override wins."""
    raw = os.environ.get("GENIUS_LOCALE") or _defaults("AppleLocale") or os.environ.get("LC_ALL") or \
        os.environ.get("LANG") or ""
    lang = re.match(r"([A-Za-z]{2,3})", raw)
    region = re.search(r"@rg=([a-z]{2})", raw, re.I) or re.search(r"[_-]([A-Za-z]{2})\b", raw)
    return (lang.group(1).lower() if lang else ""), (region.group(1).upper() if region else "")


# ---------------------------------------------------------------- the zone and the clock

def _zone(name):
    if not name or ZoneInfo is None:
        return None
    try:
        return ZoneInfo(str(name).lstrip(":"))
    except Exception:                               # unknown name, no tzdata, a name with a path: not a zone
        return None


def system_timezone():
    """($TZ → /etc/localtime → the offset of this Mac) as (tzinfo, name)."""
    z = _zone(os.environ.get("TZ"))
    if z is not None:
        return z, os.environ["TZ"].lstrip(":")
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            name = target.split("zoneinfo/", 1)[1]
            if _zone(name) is not None:
                return _zone(name), name
    except OSError:
        pass
    return datetime.now().astimezone().tzinfo, "local"


def resolve_timezone(cfg=None):
    cfg = day_config() if cfg is None else cfg
    z = _zone(cfg.get("timezone")) if isinstance(cfg.get("timezone"), str) else None
    return (z, cfg["timezone"]) if z is not None else system_timezone()


def resolve_rollover(cfg=None):
    """(hours, minutes) of the first minute of a day. A bad value is the default, never an error."""
    cfg = day_config() if cfg is None else cfg
    for raw in (cfg.get("rollover"), DEFAULT_ROLLOVER):
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(raw)) if raw is not None else None
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            return int(m.group(1)), int(m.group(2))
    return 4, 0


def now():
    """The current instant, aware. GENIUS_NOW (tests) is ISO 8601; with no offset it is the owner's local time."""
    raw = os.environ.get("GENIUS_NOW")
    if raw:
        try:
            d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=resolve_timezone()[0])
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def owner_day(at=None, cfg=None):
    """'YYYY-MM-DD': the local date in the owner's zone, shifted back by the rollover. Wall-clock arithmetic, so a
    day of 23 or 25 hours (DST) changes at the same wall time."""
    cfg = day_config() if cfg is None else cfg
    tz, _ = resolve_timezone(cfg)
    h, m = resolve_rollover(cfg)
    local = (at or now()).astimezone(tz).replace(tzinfo=None)
    return (local - timedelta(hours=h, minutes=m)).date().isoformat()


def stamp(at=None, cfg=None):
    """The moment as local ISO text with its offset, in the owner's zone."""
    tz, _ = resolve_timezone(day_config() if cfg is None else cfg)
    return (at or now()).astimezone(tz).isoformat(timespec="seconds")


# ---------------------------------------------------------------- deferred waits (`bin/genius waits later`)

def parse_when(word, today):
    """'YYYY-MM-DD' for the owner's words «пн», «mon», «завтра», «2026-12-07», counted from `today` (the owner's day,
    so the zone and the rollover are already in it). A weekday is the next one after today, never today: on a Monday
    «пн» is a week away. The first day of the week does not matter: a weekday word names one weekday. None when the
    words are not a date."""
    w = re.sub(r"['’ʼ`]", "", str(word or "").strip().lower())
    try:
        base = datetime.strptime(today, "%Y-%m-%d")
    except ValueError:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", w):
        try:
            return datetime.strptime(w, "%Y-%m-%d").date().isoformat()
        except ValueError:
            return None
    if w in ("завтра", "tomorrow"):
        return (base + timedelta(days=1)).date().isoformat()
    for n, words in DAY_WORDS.items():
        if w in words.split():
            return (base + timedelta(days=(n - base.weekday()) % 7 or 7)).date().isoformat()
    return None


def later_file():
    return _path("state", "waits-later.json")


def later_read():
    """{id: {"until", "kind", "project", "tag", "text", "url", "set_at"}}: the waits the owner put aside until a date."""
    data = _read_json(later_file(), {})
    return {k: v for k, v in data.items() if isinstance(v, dict) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v.get("until")))}


def later_write(data):
    _write_json(later_file(), data)


def later_due(today):
    """The deferred waits whose date has come (until <= today), oldest date first."""
    return sorted(((k, v) for k, v in later_read().items() if v["until"] <= today), key=lambda kv: kv[1]["until"])


# ---------------------------------------------------------------- settings in force

def settings():
    """Every setting with its value and where it came from. Reads `defaults`, so it is for `status`, not the hook."""
    cfg = day_config()
    lang, region = locale()
    tz, tz_name = resolve_timezone(cfg)
    out = {"timezone": (tz_name, "config" if _zone(cfg.get("timezone")) else "system"),
           "rollover": ("%02d:%02d" % resolve_rollover(cfg), "config" if cfg.get("rollover") else "default")}
    fw = str(cfg.get("first_weekday") or "").lower()[:3]
    if fw in WEEKDAYS:
        out["first_weekday"] = (fw, "config")
    else:
        raw = re.search(r"(\d)", _defaults("AppleFirstWeekday"))
        n = int(raw.group(1)) if raw else 0
        if 1 <= n <= 7:
            out["first_weekday"] = (WEEKDAYS[(n - 2) % 7], "system")        # 1 = Sunday, 2 = Monday
        else:
            out["first_weekday"] = ("sun" if region in SUNDAY_START else "sat" if region in SATURDAY_START else "mon",
                                    "locale")
    clock = str(cfg.get("clock") or "")
    if clock in ("12", "24"):
        out["clock"] = (clock, "config")
    elif _defaults("AppleICUForce24HourTime") in ("1", "true"):
        out["clock"] = ("24", "system")
    else:
        out["clock"] = ("12" if region in CLOCK_12 else "24", "locale")
    wd = cfg.get("work_days")
    if isinstance(wd, list) and wd and all(str(d).lower()[:3] in WEEKDAYS for d in wd):
        out["work_days"] = ([str(d).lower()[:3] for d in wd], "config")
    else:
        out["work_days"] = (WEEKDAYS[6:] + WEEKDAYS[:4] if region in SUN_THU_WEEK else WEEKDAYS[:5], "locale")
    ui = str(cfg.get("ui_language") or _read_json(_path("genius.config.json"), {}).get("language") or lang or "en")
    out["ui_language"] = (ui if ui in TEXT else "en",
                          "config" if cfg.get("ui_language") else "language" if ui in TEXT else "default")
    return out


def ui_language(cfg=None):
    """uk | en, from the config only (no `defaults`): the hook uses it."""
    cfg = day_config() if cfg is None else cfg
    ui = str(cfg.get("ui_language") or _read_json(_path("genius.config.json"), {}).get("language") or locale()[0] or "en")
    return ui if ui in TEXT else "en"


# ---------------------------------------------------------------- the marker and the lock

def state_file():
    return _path("state", "day", "state.json")


def read_state():
    s = _read_json(state_file(), {})
    return {"opened": s.get("opened") if isinstance(s.get("opened"), str) else None,
            "closed": s.get("closed") if isinstance(s.get("closed"), str) else None,
            "closed_by": s.get("closed_by"), "tz": s.get("tz")}


class Lock:
    """state/day/.lock created with O_EXCL; a lock older than LOCK_STALE seconds is taken over. `with Lock():`;
    a lock that is not got within `wait` seconds raises TimeoutError (the hook then stays silent)."""

    def __init__(self, wait=3.0):
        self.path = _path("state", "day", ".lock")
        self.wait = wait
        self.fd = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        end = time.time() + self.wait
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > LOCK_STALE:
                        os.unlink(self.path)
                        continue
                except OSError:
                    continue
                if time.time() > end:
                    raise TimeoutError("day lock")
                time.sleep(0.02)

    def __exit__(self, *exc):
        try:
            os.close(self.fd)
            os.unlink(self.path)
        except OSError:
            pass


# ---------------------------------------------------------------- the day's record, from records only

def _focus():
    f = _read_json(_path("state", "focus.json"), {})
    items = [i for i in f.get("items", []) if isinstance(i, dict) and str(i.get("text", "")).strip()]
    return {"items": items, "hands_off": [str(h) for h in f.get("hands_off", []) if str(h).strip()],
            "frame": f.get("frame") if isinstance(f.get("frame"), dict) else None}


def _jsonl(path):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    if isinstance(r, dict):
                        out.append(r)
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _done(day):
    """The day's finished work from the local records: state/done-<day>.jsonl (bin/lib/day.py owns the file) and
    the operations closed that day (state/operations.closed.json). No gh call: the hook must not wait for a network."""
    recs = _jsonl(_path("state", "done-%s.jsonl" % day))
    for o in _read_json(_path("state", "operations.closed.json"), []):
        if isinstance(o, dict) and str(o.get("closed", "")).startswith(day) \
                and not str(o.get("id", "")).startswith(("watch-", "interrupted-")):
            recs.append({"at": o.get("closed", ""), "project": o.get("project", ""), "text": o.get("what") or o.get("id", "")})
    out = []
    for r in recs:
        text = (str(r.get("project", "")) + " " + str(r.get("text", ""))).strip()
        if text:
            out.append({"text": text[:160], "at": str(r.get("at", "")), "ref": f"state/done-{day}.jsonl"})
    return out


def _operations():
    """Operations that are not closed and not paused, from the raw file (no `check` is run here)."""
    ops = _read_json(_path("state", "operations.json"), [])
    out = []
    for o in ops if isinstance(ops, list) else []:
        if not isinstance(o, dict) or o.get("closed") or o.get("paused") or not o.get("id"):
            continue
        out.append({"kind": "needs" if o.get("needs") == "user" else "running", "project": str(o.get("project", "")),
                    "text": str(o.get("ask") or o.get("what") or o["id"])[:160], "ref": f"state/operations.json#{o['id']}"})
    return out


def _fleet():
    """What the fleet snapshot says (panel.py owns reading it): waits for the owner, work under way, PRs.
    A failed or slow snapshot gives []; the record names which sources it used."""
    try:
        import panel
        errors = []
        snap = panel.fleet(errors)
        if not snap:
            return [], False
        out = []
        for w in panel.waiting(snap, {}):
            if w.get("url"):
                out.append({"kind": "needs", "project": w["project"], "text": str(w["text"])[:160], "ref": w["url"]})
        for t in snap.get("tasks") or []:
            state = (t.get("current_state") or {}).get("state")
            pr = (t.get("pr") or {}).get("url")
            title = ((t.get("backlog") or {}).get("title")) or t.get("id")
            if t.get("kind") == "ship" and state in ("working", "paused") and t.get("id"):
                out.append({"kind": "running", "project": panel.project_name(t.get("project")), "text": str(title)[:160],
                            "ref": pr or f"state/{t['id']}.status"})
            elif pr and state != "done":
                out.append({"kind": "next", "project": panel.project_name(t.get("project")), "text": str(title)[:160],
                            "ref": pr})
        return out, True
    except Exception:
        return [], False


def collect(day, full):
    """The record of a day. full=False: local files only (the hook: no subprocess, no network). full=True adds the
    fleet snapshot (an explicit `close`)."""
    focus = _focus()
    carried = [{"kind": "next", "project": "", "text": str(i["text"])[:160], "ref": "state/focus.json"}
               for i in focus["items"] if not i.get("done")]
    carried += _operations()
    sources = ["focus", "done", "operations"]
    if full:
        extra, ok = _fleet()
        carried += extra
        if ok:
            sources.append("fleet")
    seen, kept = set(), []
    for c in carried:                               # one item once; an item with no source is not written down
        key = (c["kind"], c["ref"], c["text"])
        if c.get("ref") and key not in seen:
            seen.add(key)
            kept.append(c)
    return {"date": day, "focus": focus, "done": _done(day), "carried": kept, "sources": sources}


# ---------------------------------------------------------------- the handoff

def render_handoff(rec, words, lang):
    t = TEXT[lang]
    lines = [f"# {t['title']} - {rec['date']} ({rec['closed_at']})"]
    if words:
        lines += ["", f"> {words}"]
    for sec in HANDOFF_SECTIONS:
        lines += ["", f"## {t[sec]}"]
        if sec == "done":
            items = [{"text": d["text"], "ref": d["ref"], "project": ""} for d in rec["done"]]
        else:
            items = [c for c in rec["carried"] if c["kind"] == sec]
        if not items:
            lines.append(t["nothing"])
        for it in items:
            tag = f"{it['project']}: " if it.get("project") else ""
            lines.append(f"- {tag}{it['text']} - {it['ref']}")
    return "\n".join(lines) + "\n"


def write_handoff(rec, words, lang):
    """state/handoff.md; the old one moves to state/handoff-<its date>.md first (its mtime says the date)."""
    path = _path("state", "handoff.md")
    try:
        if os.path.exists(path):
            old = datetime.fromtimestamp(os.path.getmtime(path)).date().isoformat()
            os.replace(path, _path("state", f"handoff-{old}.md"))
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_handoff(rec, words, lang))
    return "state/handoff.md"


# ---------------------------------------------------------------- close, rollover, tick

def _archive_path(day):
    return _path("state", "day", f"{day}.json")


def _close_locked(day, by, full, words, cfg):
    """Write the record of `day` and the marker. The caller holds the lock."""
    rec = collect(day, full)
    rec.update({"tz": resolve_timezone(cfg)[1], "closed_by": by, "closed_at": stamp(cfg=cfg), "handoff": None})
    if by == "owner":
        rec["handoff"] = write_handoff(rec, words, ui_language(cfg))
    _write_json(_archive_path(day), rec)
    st = read_state()
    st.update({"closed": day, "closed_by": by, "tz": rec["tz"]})
    _write_json(state_file(), st)
    return rec


def close(words="", by="owner", full=True):
    """The owner ends the day (or the morning closes it, by="auto"). Writes the record, and for the owner the
    handoff. The focus stays as it is until the morning: the panel at night is not empty."""
    cfg = day_config()
    with Lock():
        st = read_state()
        day = st["opened"] or owner_day(cfg=cfg)
        if by == "auto" and st["closed"] == day:    # already closed by the owner: the auto-close adds nothing
            return _read_json(_archive_path(day), {})
        return _close_locked(day, by, full, words, cfg)


def _brief(prev, lang, back=()):
    """The morning text, from the record of the day before (none = the first run). `back`: the deferred waits whose
    date has come, as (id, entry); they are offered once, here."""
    t = TEXT[lang]
    out = []
    if prev:
        by = t["by_owner"] if prev.get("closed_by") == "owner" else t["by_auto"]
        left = [c for c in prev.get("carried", []) if c["kind"] != "needs"]
        night = [c for c in prev.get("carried", []) if c["kind"] == "needs"]
        out.append(f"{t['yesterday']} ({by}): {t['done_n']} {len(prev.get('done', []))}, {t['left_n']} {len(left)}.")
        if left:
            out.append(f"{t['left']}: " + "  ".join(f"{n}) {c['text']} ({c['ref']})" for n, c in enumerate(left, 1)))
        if night:
            out.append(f"{t['night']}: {len(night)}: " + "; ".join(f"{c['text']} ({c['ref']})" for c in night))
    if back:
        out.append(f"{t['back']}: {len(back)}: " + "; ".join(
            f"{(v.get('tag') + ' ') if v.get('tag') else ''}{v.get('text') or k} ({v.get('url') or 'state/waits-later.json#' + k})"
            for k, v in back))
    out.append(t["ask"])
    return "\n".join(out)


def tick(deliver=None, force_day=None):
    """Open today if it is a new day. Returns None (same day, or an older date: never opened backwards) or
    {"day", "prev", "text", "record"}. A new day closes the old one first when nobody did (by="auto"), writes its
    record, moves the focus into it and clears the focus (hands_off stays). `deliver(result)` is called before the
    marker moves, so a brief that was not shown is offered again by the next message."""
    cfg = day_config()
    today = force_day or owner_day(cfg=cfg)
    st0 = read_state()
    if st0["opened"] and today <= st0["opened"]:
        return None                                  # the common case: no lock, no write
    with Lock(wait=0.8):                             # the hook's timeout is 3 s: never wait longer than a part of it
        st = read_state()                            # the other session may have opened the day while we waited
        if st["opened"] and today <= st["opened"]:
            return None
        prev_day, rec = st["opened"], None
        if prev_day is None:                         # no marker: a focus that has an age belongs to the day it was set
            stamp_in = _read_json(_path("state", "focus.json"), {}).get("updated")
            prev_day = None
            if stamp_in and _focus()["items"]:
                try:
                    prev_day = owner_day(datetime.fromisoformat(str(stamp_in).replace("Z", "+00:00")), cfg)
                except ValueError:
                    prev_day = None
            if prev_day and prev_day < today:
                rec = _close_locked(prev_day, "auto", False, "", cfg)
        elif st["closed"] == prev_day and os.path.exists(_archive_path(prev_day)):
            rec = _read_json(_archive_path(prev_day), {})
        else:
            rec = _close_locked(prev_day, "auto", False, "", cfg)
        lang = ui_language(cfg)
        # the focus of the day before goes into its record; the new day starts empty, the standing rules stay
        f = _read_json(_path("state", "focus.json"), {})
        if rec is not None:
            rec["focus"] = _focus()
            _write_json(_archive_path(rec["date"]), rec)
        _write_json(_path("state", "focus.json"), {"items": [], "hands_off": _focus()["hands_off"], "day": today,
                                                   "frame": None, "updated": f.get("updated")})
        back = later_due(today)
        result = {"day": today, "prev": prev_day, "text": _brief(rec, lang, back), "record": rec,
                  "later_back": [k for k, _ in back]}
        if deliver:
            deliver(result)
        if back:                                     # offered once: the wait is a normal row of the panel again
            left_over = later_read()
            for k, _ in back:
                left_over.pop(k, None)
            later_write(left_over)
        st = read_state()
        st.update({"opened": today, "tz": resolve_timezone(cfg)[1]})
        _write_json(state_file(), st)
        return result


# ---------------------------------------------------------------- the command

def status():
    st, cfg = read_state(), day_config()
    return {"owner_day": owner_day(cfg=cfg), "marker": st, "now": stamp(cfg=cfg),
            "settings": {k: {"value": v, "source": s} for k, (v, s) in settings().items()}}


def main(args):
    verb, rest = (args[0] if args else "status"), args[1:]
    as_json = "--json" in rest
    if verb == "close":
        words = ""
        if "--words" in rest and rest.index("--words") + 1 < len(rest):
            words = rest[rest.index("--words") + 1]
        rec = close(words)
        print(json.dumps(rec, ensure_ascii=False) if as_json else
              f"closed {rec['date']}: done {len(rec['done'])}, carried {len(rec['carried'])}, handoff {rec['handoff']}")
        return 0
    if verb == "open":
        res = tick()
        if as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            print(res["text"] if res else f"day {read_state()['opened']} is already open")
        return 0
    if verb == "status":
        s = status()
        if as_json:
            print(json.dumps(s, ensure_ascii=False))
        else:
            print(f"owner day {s['owner_day']} · opened {s['marker']['opened']} · closed {s['marker']['closed']} "
                  f"({s['marker']['closed_by']})")
            for k, v in s["settings"].items():
                print(f"  {k}: {v['value']}  [{v['source']}]")
        return 0
    print('usage: bin/genius day close [--words "..."] | open [--json] | status [--json]', file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
