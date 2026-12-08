"""The coordinator's own actions in the day's feed (the panel's 📜, herdr/genius-status), next to the workers' events.

    bin/genius feed add "<text>" [--url <link>] [--project <name>] [--you]   one line by hand (--you: it needs the owner)
    feed.py hook                                                             PostToolUse hook of Bash (.claude/settings.json)

The hook writes by itself, so nobody has to remember it: it reads the command and its output and records only what
really happened, with the link it printed:
  gh issue create …            → «Створила issue #N: <title>»      (the URL from the output)
  gh pr create …               → «Відкрила PR #N: <title>»
  bin/fm-pr-merge.sh …         → «Влила PR #N»                      (only after «verified: … is merged»)
  gh pr merge …                → «Влила PR #N»                      (only when the output has no error)
  bin/fm-spawn.sh …            → «Запустила воркера <id>»           (only after «spawned <id>»)
Records go to state/feed-<owner's day>.jsonl: {at, kind, project, text, url}. One file a day: the feed starts empty
every morning, old files are dropped after 14 days. The hook never fails a tool call: any error is swallowed.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
ROOT = os.environ.get("GENIUS_HOME") or os.path.dirname(os.path.dirname(HERE))
KEEP_DAYS = 14
URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/(issues|pull)/(\d+)")


def owner_day():
    try:
        import dayroll
        return dayroll.owner_day()
    except Exception:
        return datetime.now().strftime("%Y-%m-%d")


def path(day=None):
    return os.path.join(ROOT, "state", f"feed-{day or owner_day()}.jsonl")


def add(text, url=None, project="", kind="me"):
    os.makedirs(os.path.join(ROOT, "state"), exist_ok=True)
    rec = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": kind, "project": project,
           "text": text, "url": url}
    with open(path(), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    prune()


def prune():
    d = os.path.join(ROOT, "state")
    files = sorted(f for f in os.listdir(d) if re.fullmatch(r"feed-\d{4}-\d{2}-\d{2}\.jsonl", f))
    for f in files[:-KEEP_DAYS]:
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass


def read(day=None):
    out = []
    try:
        with open(path(day), encoding="utf-8") as fh:
            for line in fh:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _title(cmd):
    m = re.search(r"--title[= ](\"([^\"]*)\"|'([^']*)')", cmd)
    return (m.group(2) or m.group(3) or "").strip() if m else ""


def _repo_project(repo):
    return repo.lower()


def _runs(cmd, what):
    """True when `what` is a command this call runs (at a line start or after ; && || |, maybe after cd/env),
    not a word inside a quoted string or a test's JSON."""
    lead = r"(?:^|[;&|]\s*|\n\s*)(?:cd\s+\S+\s*&&\s*)?(?:[A-Z_]+=\S*\s+)*"
    return re.search(lead + what, _bare(cmd), re.M) is not None


def _bare(cmd):
    """The command without heredoc bodies and without what is inside quotes: only what the shell runs."""
    cmd = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n.*?^\s*\1\s*$", "", cmd, flags=re.S | re.M)
    cmd = re.sub(r"'[^']*'", "''", cmd)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', cmd)


def from_command(cmd, out):
    """(text, url, project) for one finished Bash call, or None."""
    urls = [m for m in URL.finditer(out)]
    cmd_urls = [m for m in URL.finditer(cmd)]
    if _runs(cmd, r"gh(?:-axi)?\s+issue\s+create\b") and urls:
        u = urls[-1]
        t = _title(cmd)
        return f"Створила issue #{u.group(4)}" + (f": {t}" if t else ""), u.group(0), _repo_project(u.group(2))
    if _runs(cmd, r"gh(?:-axi)?\s+pr\s+create\b") and urls:
        u = urls[-1]
        t = _title(cmd)
        return f"Відкрила PR #{u.group(4)}" + (f": {t}" if t else ""), u.group(0), _repo_project(u.group(2))
    if _runs(cmd, r"\S*fm-pr-merge\.sh\b"):
        m = re.search(r"verified: (https://\S+) is merged", out)
        if m:
            u = URL.search(m.group(1))
            return f"Влила PR #{u.group(4)}" if u else "Влила PR", m.group(1), _repo_project(u.group(2)) if u else ""
        return None
    if _runs(cmd, r"gh(?:-axi)?\s+pr\s+merge\b") and not re.search(r"(?i)\b(error|failed|not mergeable)\b", out):
        u = (cmd_urls or urls or [None])[-1]
        if u:
            return f"Влила PR #{u.group(4)}", u.group(0), _repo_project(u.group(2))
        return None
    if _runs(cmd, r"\S*fm-spawn\.sh\b"):
        m = re.search(r"^spawned (\S+)", out, re.M)
        if m:
            return f"Запустила воркера {m.group(1)}", None, ""
    return None


def hook():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            return 0
        cmd = str((data.get("tool_input") or {}).get("command") or "")
        resp = data.get("tool_response") or {}
        out = resp if isinstance(resp, str) else f"{resp.get('stdout', '')}\n{resp.get('stderr', '')}"
        got = from_command(cmd, out)
        if got:
            add(got[0], got[1], got[2])
    except Exception:
        pass
    return 0


def main(argv):
    if argv[:1] == ["hook"]:
        return hook()
    if argv[:1] == ["add"] and len(argv) > 1:
        a = argv[1:]
        opt = lambda k: a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else None
        add(a[0], opt("--url"), opt("--project") or "", "you" if "--you" in a else "me")
        return 0
    print(__doc__.split("\n\n")[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
