"""«Done today» fills itself: a Stop hook reads the coordinator's final reply and records finished work.

    (hook)  Stop   python3 -I bin/lib/done_auto.py hook   — reads the hook JSON on stdin

The list is a mechanism, not a step that the coordinator can forget. The reply is the report of the turn;
the finished work is already written there.

A line is finished work when it carries ✅, or when it says that something was merged, published, deployed,
created (a ticket or a PR) or closed, in Ukrainian or in English. Questions, proposals and «not yet» lines are
left out, and so is the 🔊 spoken line: it is a digest of the same work. A row of a table is a record only when
it also carries a work word («| ✅ сайт | 200 |» is a status, not a job). The project comes from the name at the
start of the line, or of its block (names are read from data/projects.md, the one registry). A line with no name
belongs to the session's own project. A record is dropped when the day already holds the same text, or a record
with the same PR or ticket key.

A worker's reply is not read: a crewmate (FM_TASK_ID), a sub-agent (agent_id) or a judge reports to the
coordinator, and the coordinator's reply then names the work.

Record: {"at": "<ISO>", "project": "<name>", "text": "…", "source": "auto"}
The file is state/done-<YYYY-MM-DD>.jsonl — personal data, read by bin/lib/day.py. Standard library only.
"""
import json
import os
import re
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import registry  # noqa: E402  (the one list of projects)
import dayroll  # noqa: E402  (the owner's day: the file name of the day's records)

ROOT = registry.ROOT
OWN = "genius-ai-pro"                       # the project of a session in the tool's own folder

MARK = re.compile(r"✅|✔️?|☑️?")
WORK = re.compile(
    r"\b(?:злит[оа]|злив|злила|змерджено|змерджений|вмерджено|опублікован\w*|опублікував\w*"
    r"|задеплоєн\w*|задеплоїв\w*|закрит[оа]|закрив|закрила"
    r"|створен[оа]\s+(?:тікет|задач\w+|пр|pr|issue)"
    r"|merged|published|deployed|closed"
    r"|created\s+(?:a\s+)?(?:ticket|pr|issue|pull\s+request))\b", re.I)
SKIP = re.compile(
    r"(?<!\w)(?:ще\s+не|не\s*злит|не\s*задепло|не\s*опублік|не\s*закри|не\s*змердж|не\s*готов|неготов"
    r"|not\s+yet|not\s+merged|not\s+deployed|not\s+published"
    r"|пропону|пропозиц|запропон|можна\s+(?:було\s+)?б|варто|запланован|плану"
    r"|наступн|todo|would|could|plan(?:ned)?|next\s+step"
    r"|монітор|чека|запущен|запустила|йде|in\s+progress|running)", re.I)   # stems: no end boundary, the word goes on
URL = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)")
REF = re.compile(r"#\d+|\b[A-Z][A-Z0-9]+-\d+\b|" + URL.pattern)
DONE_VERB = re.compile(                       # a plain finish at the start of a line: «Виправила збереження після сну.»
    r"^(?:я\s+)?(?:виправила|виправив|зробила|зробив|додала|додав|полагодила|полагодив|реалізувала|реалізував"
    r"|переробила|переробив|оновила|оновив|видалила|видалив|перейменувала|перейменував"
    r"|fixed|added|implemented|updated|removed|refactored|renamed|done)(?!\w)", re.I)
PLAIN_MAX = 140                               # a longer line is a story, not a summary of work
FENCE = "```"
CUT = 200


def names(root=ROOT):
    """{project: [name]} from the registry — longest first, so «shop-website-cms» wins over a shorter name."""
    reg = os.path.join(root, "data", "projects.md")
    return {p["name"]: [p["name"]] for p in registry.listed(reg, os.path.join(root, "projects"))}


def clean(line):
    s = line.strip()
    s = re.sub(r"^[-*+•]\s+", "", s)
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)           # [text](url) -> text
    s = s.replace("**", "").replace("__", "").replace("`", "")
    return " ".join(s.split()).strip()


def match_tag(line, taglist):
    """(project, rest) when the line starts with a project's name, else None."""
    for name, forms in taglist.items():
        for form in forms:
            if not line.startswith(form):
                continue
            rest = line[len(form):]
            if rest and (rest[0].isalnum() or rest[0] in "-_"):
                continue                        # a word that only begins like the name
            return name, rest.lstrip(" :·—-|>»").strip()
    return None


def items(text, taglist, fallback=OWN):
    """The finished lines of a reply: [(project, text)], in the order of the reply."""
    out, cur, fence = [], fallback, False
    for raw in (text or "").splitlines():
        if raw.strip().startswith(FENCE):
            fence = not fence
            continue
        line = clean(raw)
        if fence or not line:
            continue
        if line.startswith("🔊"):
            continue                            # spoken digest of the same work, not a second record
        hit = match_tag(line, taglist)
        if hit:
            cur, line = hit
            if not line:
                continue
        if "?" in line or SKIP.search(line):
            continue
        work = bool(WORK.search(line))
        lead = bool(MARK.match(line))                  # ✅ at the start: a finished item by the reply's own convention
        ref = bool(REF.search(line))
        plain = bool(DONE_VERB.match(MARK.sub("", line).strip())) and len(line) <= PLAIN_MAX
        if not (lead or (work and ref) or plain):
            continue                                    # a fragment: no ✅, no «merged + number», no plain finish
        if line.startswith("|"):
            if not work:
                continue                        # a status table row («| ✅ сайт | 200 |»), not a work list
            line = " ".join(c for c in (x.strip() for x in line.strip("|").split("|")) if c)
        s = clean(MARK.sub("", line))
        if len(s) < 4:
            continue
        out.append((cur, s[:CUT]))
    return out


def key(text):
    t = re.sub(r"[^\w\s#-]+", " ", text.casefold())
    return " ".join(t.split())


def refs(text, project=""):
    """The PRs and tickets a text names. A number is the project's own («#42» of alpha is not «#42» of beta);
    a full PR URL names its repo, so it needs no project."""
    urls = {("", f"{r}#{n}") for r, n in URL.findall(text)}
    bare = set(re.findall(r"#\d{1,6}\b", text)) | set(re.findall(r"\b[A-Z][A-Z0-9]{1,9}-\d{1,6}\b", text))
    return {(project, r) for r in bare} | urls


def same(a, b, project_a="", project_b=""):
    """The same finished work: the same text or number inside one project, or the same full PR URL."""
    ka, kb = key(a), key(b)
    if not ka or not kb:
        return False
    if refs(a, project_a) & refs(b, project_b):
        return True
    if project_a != project_b:
        return False
    return ka == kb or (len(ka) > 20 and len(kb) > 20 and (ka in kb or kb in ka))


def day_file(day, root=ROOT):
    return os.path.join(root, "state", f"done-{day}.jsonl")


def existing(day, root=ROOT):
    """[(project, text)] the day already holds."""
    out = []
    try:
        with open(day_file(day, root), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    out.append((str(r.get("project", "")), str(r.get("text", ""))))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def new_items(text, taglist, day, root=ROOT, at=None, fallback=OWN):
    """The records this reply adds: one per new finished line, duplicates of the day left out."""
    seen = existing(day, root)
    now = (at or datetime.now()).astimezone().isoformat(timespec="seconds")
    out = []
    for project, line in items(text, taglist, fallback):
        if any(same(line, t, project, p) for p, t in seen):
            continue
        seen.append((project, line))
        out.append({"at": now, "project": project, "text": line, "source": "auto"})
    return out


def append(records, day, root=ROOT):
    if not records:
        return 0
    path = day_file(day, root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(records)


def last_reply(path):
    last = ""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") != "assistant":
                    continue
                content = (e.get("message") or {}).get("content")
                t = content if isinstance(content, str) else "\n".join(
                    b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")
                if t.strip():
                    last = t
    except OSError:
        pass
    return last


def hook():
    """The Stop hook: append what the coordinator's reply reports as finished. Silent on any error."""
    if os.environ.get("FM_TASK_ID") or os.environ.get("GENIUS_AGENT") or os.environ.get("GENIUS_JUDGE"):
        return                                  # a worker's or the judge's reply is not the coordinator's report
    try:
        h = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(h, dict) or h.get("agent_id"):
        return
    project = registry.project_of(h.get("cwd") or "", OWN)
    if not project:
        return                                  # a folder that belongs to no project
    reply = h.get("last_assistant_message") or last_reply(h.get("transcript_path") or "")
    day = dayroll.owner_day()
    append(new_items(reply, names(), day, fallback=project), day)


if __name__ == "__main__":
    if sys.argv[1:] == ["hook"]:
        try:
            hook()
        except Exception:                       # a hook never breaks the turn
            pass
    else:
        sys.exit("usage: done_auto.py hook   (reads the Stop hook JSON on stdin)")
