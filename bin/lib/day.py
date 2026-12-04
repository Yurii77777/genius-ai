"""The day's finished work, for the «Done today» shelf of the Herdr panel.

    bin/genius day [--json]                 what was finished today: the records of the Stop hook (bin/lib/done_auto.py),
                                            the lines of `bin/genius done`, and the PRs merged today in every project
    bin/genius done "<text>" [--project <name>]   add one finished job by hand (a correction, or work no reply names)
    (the panel, bin/lib/panel.py, reads `day --json` itself; it owns `bin/genius focus`)

The projects come from the registry (data/projects.md, bin/lib/registry.py), the one list: a project added there is
in the day at once. The repo of a project is on its registry line, so a clone is not needed.
File: state/done-<YYYY-MM-DD>.jsonl, one {"at", "project", "text", "source"} per line (personal data).
Standard library only, Python 3.9.
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import ghuser  # noqa: E402  (which signed-in account reads a repo)
import dayroll  # noqa: E402  (what «today» is: the owner's day, not the calendar date)
import registry  # noqa: E402  (the one list of projects)

ROOT = registry.ROOT
GH = os.environ.get("GENIUS_REAL_GH") or "gh"
REPO_FIELD = re.compile(r"^([A-Za-z0-9][\w.-]*/[\w.-]+)")


DEADLINE = [None]                               # one shared end of the call: every gh run is cut by it


def _remaining(cap):
    """Seconds a gh run may still take: its own cap, but never past the shared deadline."""
    left = cap if DEADLINE[0] is None else min(cap, DEADLINE[0] - time.time())
    return left


def _run(args, env=None, timeout=20):
    """Run a command, kill it and its children when time is up. (rc, stdout, stderr); rc None = no answer."""
    left = _remaining(timeout)
    if left <= 0:
        return None, "", ""
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                                start_new_session=True)
    except OSError:
        return None, "", ""
    try:
        out, err = proc.communicate(timeout=left)
        return proc.returncode, out, err
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, 9)                  # a script's child (sleep, curl) holds the pipe: kill the group
        except OSError:
            pass
        try:
            proc.communicate(timeout=2)
        except (subprocess.SubprocessError, OSError):
            pass
        return None, "", ""


def _sh(args, env=None):
    rc, out, _ = _run(args, env, 20)
    return out.strip() if rc == 0 else ""


def _bounded_gh(*args, token="", timeout=12):
    """ghuser.gh with the shared deadline, so the account lookup and the token cannot outlast the call."""
    env = dict(os.environ)
    env.pop("GH_TOKEN", None)
    if token:
        env["GH_TOKEN"] = token
    rc, out, err = _run([GH, *args], env, timeout)
    if rc is None:
        raise subprocess.TimeoutExpired([GH, *args], timeout)
    return subprocess.CompletedProcess([GH, *args], rc, out, err)


ghuser.gh = _bounded_gh


def _gh_env(repo, env=None):
    """The environment of a gh call for this repo: the token of the signed-in account that can read it
    (bin/lib/ghuser.py asks GitHub once per repo and remembers). The active account is never switched, and nothing
    is stored. No answer: the active account's own environment, as before."""
    try:
        login = ghuser.login_for(repo)
        token = ghuser.gh("auth", "token", "--user", login, timeout=8).stdout.strip() if login else ""
    except (OSError, subprocess.SubprocessError):
        return env
    return {**(env if env is not None else os.environ), "GH_TOKEN": token} if token else env


def _local_day(iso):
    """'2026-11-17T21:30:00Z' (UTC) or a bare date → (the owner's day string, local datetime string)."""
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return "", ""
    if d.tzinfo:
        d = d.astimezone()
        return dayroll.owner_day(d), d.strftime("%Y-%m-%dT%H:%M:%S")
    return d.date().isoformat(), d.strftime("%Y-%m-%dT%H:%M:%S")


def projects(root=ROOT):
    """[(name, owner/repo)] of the registry. The repo is on the registry line; a line with «local repo» has none."""
    out = []
    for p in registry.listed(os.path.join(root, "data", "projects.md"), os.path.join(root, "projects")):
        m = REPO_FIELD.match(p["about"])
        repo = m.group(1) if m else registry.repo_of(p["path"])
        if repo and "/" in repo and not repo.startswith(("local/", "no ")):
            out.append((p["name"], repo))
    return out


def _cache_read(cache_path):
    try:
        with open(cache_path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _cache_write(cache_path, cache):
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        tmp = f"{cache_path}.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, ensure_ascii=False)
        os.replace(tmp, cache_path)
    except OSError:
        pass


def _fetch(repo, env, since):
    """The merged PRs of a repo as a list, or None when gh did not answer. One retry: after a sleep the network
    and the keychain are not ready for a moment, and gh fails for one repo and not for the next."""
    wait = float(os.environ.get("GENIUS_DAY_RETRY_WAIT", "2"))
    for attempt in (0, 1):
        if _remaining(1) <= 0:
            return None
        out = _sh([GH, "pr", "list", "--repo", repo, "--state", "merged", "--limit", "100",
                   "--search", f"merged:>={since}", "--json", "number,title,mergedAt,author,mergedBy"], env)
        try:
            fresh = json.loads(out) if out else None
        except ValueError:
            fresh = None
        if isinstance(fresh, list):
            return fresh
        if attempt == 0 and wait:
            time.sleep(max(0, min(wait, _remaining(wait))))
    return None


def merged_today(repo, env, today, cache_path, mine=None, online=True):
    """([(mergedAt local, number, title)], status) of the PRs merged today. ONE `gh pr list` per repo, cached 5 min.
    `mine`: the user's GitHub logins; with it, only a PR that one of them wrote or merged is counted
    (a teammate's merge in a shared repo is not «our» day). `online` False: do not ask gh, show the last look.
    status: "fresh" (gh answered), "stale" (gh did not answer: the last known list is shown, from any earlier
    look), "none" (gh did not answer and there is no earlier look). It never raises, and a gh error never empties
    the list: a day that shows 1, then 5, then 10 tasks while the repos answer one by one is a lie."""
    cache = _cache_read(cache_path)
    hit = cache.get(repo) if isinstance(cache.get(repo), dict) else {}
    prs, status = hit.get("prs"), "fresh"
    if not (hit.get("day") == today and prs is not None and time.time() - hit.get("at", 0) < 300):
        since = (date.fromisoformat(today) - timedelta(days=1)).isoformat()   # UTC vs local day: filter again below
        fresh = _fetch(repo, env, since) if online else None
        if fresh is not None:
            prs = fresh
            cache[repo] = {"at": time.time(), "day": today, "prs": prs}
            _cache_write(cache_path, cache)
        else:
            status = "stale" if prs is not None else "none"
    res = []
    for x in prs or []:
        day, at = _local_day(x.get("mergedAt"))
        if mine and not ({(x.get("author") or {}).get("login"), (x.get("mergedBy") or {}).get("login")} & set(mine)):
            continue
        if day == today and x.get("number"):
            res.append((at, x["number"], str(x.get("title", ""))))
    return res, status


def _names_pr(text, project, repo, n):
    """True when the text names this merged PR: «#12» / «PR 12» of its own project, or its full URL."""
    if f"github.com/{repo}/pull/{n}" in text:
        return True
    return bool(project) and bool(re.search(rf"(?:PR\s*|#){n}\b", text))


def combine(manual, merged, today):
    """The day's finished work as strings, OLDEST first (the panel reverses it, so it shows newest first).
    manual: {at, project, text}; merged: [(at, project, number, title, repo)].
    A record that names a merged PR is shown once, as the PR: by number inside the record's own project
    (alpha's #11 is not beta's #11), or by the PR's full URL."""
    items = []
    for m in manual:
        text, project = str(m.get("text", "")), str(m.get("project", ""))
        if any(_names_pr(text, project if project == mp else "", repo, n) for _, mp, n, _, repo in merged):
            continue                            # the same merge, already listed from gh (a done_auto record)
        items.append((str(m.get("at", "")), (project + " " + text).strip()[:90]))
    for at, project, n, title, _ in merged:
        items.append((at, f"{project} PR #{n} {title}".strip()[:90]))
    items.sort(key=lambda x: x[0])
    return [t for _, t in items if t]


def closed_operations(today, root=ROOT):
    """Operations closed today (state/operations.closed.json), as records: the old shelf counted them as done.
    The watcher's own operations («watch-», «interrupted-») are not work."""
    try:
        with open(os.path.join(root, "state", "operations.closed.json"), encoding="utf-8") as fh:
            ops = json.load(fh)
    except (OSError, ValueError):
        return []
    return [{"at": o.get("closed", ""), "project": o.get("project", ""), "text": o.get("what") or o.get("id", "")}
            for o in ops if isinstance(o, dict) and str(o.get("closed", "")).startswith(today)
            and not str(o.get("id", "")).startswith(("watch-", "interrupted-"))]


def records(today, root=ROOT):
    out = []
    try:
        with open(os.path.join(root, "state", f"done-{today}.jsonl"), encoding="utf-8") as fh:
            for line in fh:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def day_work(root=ROOT, today=None, env=None):
    """The day's record: {"done_today": [...], "done_count": n}."""
    today = today or dayroll.owner_day()
    cache = os.path.join(root, "state", "merged-cache.json")
    DEADLINE[0] = time.time() + float(os.environ.get("GENIUS_DAY_BUDGET", "12"))   # the panel waits 15 s for this call
    known = _cache_read(cache)
    mine = ghuser.accounts()
    if mine:
        if known.get("_mine") != mine:
            known["_mine"] = mine
            _cache_write(cache, known)
    else:
        mine = known.get("_mine") or []         # the keychain is not ready: the last known logins, never «everyone's PRs»
    merged, stale = [], []
    for name, repo in projects(root):
        online = time.time() < DEADLINE[0]       # past the budget the rest are read from the last look, not from the network
        try:
            prs, status = merged_today(repo, _gh_env(repo, env) if online else env, today, cache, mine=mine, online=online)
        except Exception:
            prs, status = [], "none"            # a failed PR lookup never breaks the panel
        merged += [(at, name, n, t, repo) for at, n, t in prs]
        if status != "fresh":
            stale.append(name)
    done = combine(records(today, root) + closed_operations(today, root), merged, today)
    out = {"done_today": done[-200:], "done_count": len(done), "in_work": [], "stale": stale}
    if stale:                                   # the old panel prints strings only: the mark is the newest line
        out["done_today"].append("⚠️ застаріле, gh не відповів: " + ", ".join(stale))
    return out


def add_done(text, project="", root=ROOT):
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    path = os.path.join(root, "state", f"done-{dayroll.owner_day()}.jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": now, "project": project, "text": text, "source": "manual"}, ensure_ascii=False) + "\n")
    print(f"done: {text}")


def main():
    a = sys.argv[1:]
    if a[:1] == ["day"]:
        work = day_work()
        if a[1:] == ["--json"]:
            print(json.dumps(work, ensure_ascii=False))
        else:
            for line in reversed(work["done_today"]):
                print("✅ " + line)
            print(f"{work['done_count']} done today")
        return
    if a[:1] == ["done"]:
        text, project, rest = [], "", a[1:]
        while rest:
            if rest[0] == "--project" and len(rest) > 1:
                project, rest = rest[1], rest[2:]
            else:
                text.append(rest[0])
                rest = rest[1:]
        if not text:
            sys.exit('usage: bin/genius done "<text>" [--project <name>]')
        return add_done(" ".join(text), project)
    sys.exit('usage: day.py day [--json] | done "<text>" [--project <name>]')


if __name__ == "__main__":
    main()
