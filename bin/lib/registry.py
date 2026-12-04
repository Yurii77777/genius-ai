"""registry — the one list of projects, and the owner's settings.

Projects are kept the way the worker machinery keeps them: a clone of each repo in projects/<name>, and one line
per project in data/projects.md (bin/fm-project-mode.sh owns that line's format). Workers work on those clones,
never on the owner's own working folder. There is no second list.

    bin/genius project list                       the projects, their repos, and whether each clone is there
    bin/genius project add <git url | folder> [--name <name>]
                                                  clone the repo into projects/<name> and register it (direct-PR)
    bin/genius project offer                      the last step of `bin/genius init`: offer to add projects

A project is told by its repo, not by a folder: a session in the clone, in a worker's worktree or in the owner's
own working copy of the same repo all belong to the same project.

The owner's settings (language, gender, name, voice) are in genius.config.json: read() and save().
Both files are personal and are not in git. Standard library only, Python 3.9.
"""
import json
import os
import re
import subprocess
import sys
from datetime import date
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.realpath(__file__))
try:                                                # the root-owned copy (bin/kb-lock): the install's folder is written next to it
    with open(os.path.join(HERE, "root.path"), encoding="utf-8") as _f:
        ROOT = _f.read().strip()
except OSError:
    ROOT = os.path.dirname(os.path.dirname(HERE))
CONFIG = os.path.join(ROOT, "genius.config.json")
REGISTRY = os.path.join(ROOT, "data", "projects.md")
CLONES = os.path.join(ROOT, "projects")
LINE = re.compile(r"^- (.+?)(?: \[([^\]]*)\])? - (.*)$")


# ---------------------------------------------------------------- the owner's settings

def read(config: str = CONFIG) -> dict:
    try:
        with open(config, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        sys.exit(f"⛔ {config} is not valid JSON. Fix it by hand; nothing was changed.")
    return data if isinstance(data, dict) else {}


NAME_MAX = 40


def clean_name(raw) -> str:
    """The assistant's name as the owner gave it: one line, no control characters, at most NAME_MAX characters."""
    if not isinstance(raw, str):
        return ""
    one_line = " ".join("".join(c if c.isprintable() else " " for c in raw).split())
    return one_line[:NAME_MAX].strip()


def save(config: str = CONFIG, **changes) -> None:
    data = read(config)
    for key, value in changes.items():
        data[key] = dict(data.get(key) or {}, **value) if isinstance(value, dict) else value
    tmp = f"{config}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, config)


# ---------------------------------------------------------------- projects

def git(cwd: str, *args: str, timeout: int = 5) -> str:
    try:
        r = subprocess.run(["/usr/bin/git", "-C", cwd, *args], capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def repo_of_url(url: str) -> str:
    """owner/repo of a GitHub remote URL, else host/path, else ""."""
    m = re.search(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", url or "")
    if m:
        return f"{m.group(1)}/{m.group(2)}"
    m = re.search(r"(?:@|//)([^:/\s]+)[:/]+(.+?)(?:\.git)?/?$", url or "")
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def repo_of(folder: str) -> str:
    return repo_of_url(git(folder, "remote", "get-url", "origin")) if os.path.isdir(folder) else ""


def listed(registry: str = REGISTRY, clones: str = CLONES) -> List[Dict[str, str]]:
    """[{"name", "path", "mode", "about"}] from data/projects.md, in its order."""
    out = []
    try:
        with open(registry, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        return out
    for line in lines:
        m = LINE.match(line)
        if m:
            out.append({"name": m.group(1).strip(), "path": os.path.join(clones, m.group(1).strip()),
                        "mode": (m.group(2) or "").strip(), "about": m.group(3).strip()})
    return out


def names() -> List[str]:
    return [p["name"] for p in listed()]


def by_repo(repo: str) -> str:
    """The project whose clone has this repo as its origin, or ""."""
    if not repo:
        return ""
    for p in listed():
        if repo_of(p["path"]) == repo:
            return p["name"]
    return ""


def project_of(cwd: str, tool_name: str = "") -> str:
    """The project a folder belongs to: its clone, else any folder of the same repo. `tool_name` for the tool's own
    folder, "" for a folder that belongs to nothing."""
    cwd = os.path.realpath(os.path.expanduser(cwd or "."))
    clones = os.path.realpath(CLONES)
    if cwd.startswith(clones + os.sep):
        name = cwd[len(clones) + 1:].split(os.sep, 1)[0]
        if name in names():
            return name
    root = os.path.realpath(ROOT)
    top = git(cwd, "rev-parse", "--show-toplevel") if os.path.isdir(cwd) else ""
    if top and os.path.realpath(top) != root:
        found = by_repo(repo_of(top))
        if found:
            return found
    return tool_name if (cwd == root or cwd.startswith(root + os.sep)) else ""


def wire(clone: str) -> None:
    """Make git in this clone (and its worktrees) take GitHub credentials from bin/shim/gh: the account that can
    read the repo, not whichever account is active."""
    shim = os.path.join(ROOT, "bin", "shim", "gh")
    if not os.path.exists(shim):
        return
    key = "credential.https://github.com.helper"
    subprocess.run(["/usr/bin/git", "-C", clone, "config", "--local", "--replace-all", key, ""], capture_output=True)
    subprocess.run(["/usr/bin/git", "-C", clone, "config", "--local", "--add", key, f"!'{shim}' auth git-credential"], capture_output=True)


def add(source: str, name: str = "") -> Tuple[bool, str]:
    """Clone a repo into projects/<name> and register it. `source` is a git URL or a folder that holds a repo."""
    local = os.path.realpath(os.path.expanduser(source)) if not re.match(r"^[a-z][a-z0-9+.-]*://|^[^/\s]+@[^/\s]+:", source) else ""
    if local:
        if not os.path.exists(os.path.join(local, ".git")):
            return False, f"⛔ not a git repo: {source}"
        if local == os.path.realpath(ROOT) or local.startswith(os.path.realpath(CLONES) + os.sep):
            return False, "⛔ this folder belongs to the tool itself"
        url = git(local, "remote", "get-url", "origin")
    else:
        url = source
    name = (name or os.path.basename((url or local).rstrip("/")).replace(".git", "")).strip()
    if not name or "/" in name or name.startswith(("-", ".")):
        return False, f"⛔ a bad name: «{name}». Give one: --name <name>"
    repo = repo_of_url(url)
    for p in listed():
        if p["name"] == name:
            return False, f"⛔ the name «{name}» is taken. Give another one: --name <name>"
        if repo and repo_of(p["path"]) == repo:
            return False, f"⛔ this repo is a project already: «{p['name']}»"
    target = os.path.join(CLONES, name)
    if os.path.exists(target):
        return False, f"⛔ {target} exists and is not in the registry. Look at it before anything is put there."
    os.makedirs(CLONES, exist_ok=True)
    args = ["/usr/bin/git", "clone", "--quiet"]
    if local and url:
        args += ["--reference-if-able", local, "--dissociate"]       # objects come from the folder on this disk: fast
    args += [url or local, target]
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"⛔ the clone did not finish: {e}"
    if r.returncode:
        return False, "⛔ git could not clone it: " + (r.stderr.strip().split("\n")[-1] if r.stderr.strip() else "no reason given") + \
                      "\n   A private repo of another account: check which account can read it (bin/genius check)."
    wire(target)
    mode = "direct-PR" if url else "local-only"
    os.makedirs(os.path.dirname(REGISTRY), exist_ok=True)
    fresh = not os.path.exists(REGISTRY)
    with open(REGISTRY, "a", encoding="utf-8") as f:
        f.write(("# Projects\n\n" if fresh else "") + f"- {name} [{mode}] - {repo or 'local repo'} (added {date.today().isoformat()})\n")
    note = "" if url else "   (no remote: registered local-only)"
    return True, f"✅ project «{name}»: {repo or local} → projects/{name}, {mode}{note}"


def show() -> None:
    known = listed()
    if not known:
        print("no project yet.   Add one:  bin/genius project add <git url | folder>")
        return
    width = max(len(p["name"]) for p in known)
    for p in known:
        here = os.path.isdir(os.path.join(p["path"], ".git")) or os.path.isfile(os.path.join(p["path"], ".git"))
        print(f"{p['name']:<{width}}  [{p['mode'] or 'direct-PR'}]  " + (repo_of(p["path"]) or "no remote") if here
              else f"{p['name']:<{width}}  ⛔ its clone is missing: projects/{p['name']}")


def scan(folder: str) -> Optional[List[str]]:
    """The git repos directly inside a folder that are not projects yet."""
    full = os.path.realpath(os.path.expanduser(folder))
    if not os.path.isdir(full):
        return None
    have = {repo_of(p["path"]) for p in listed()} - {""}
    out = []
    for entry in sorted(os.listdir(full), key=str.lower):
        path = os.path.join(full, entry)
        if entry.startswith(".") or not os.path.exists(os.path.join(path, ".git")) or os.path.realpath(path) == os.path.realpath(ROOT):
            continue
        if repo_of(path) not in have:
            out.append(path)
    return out


def offer() -> None:
    """After the first setup: offer to add projects. In a terminal it asks; anywhere else it says how."""
    if listed():
        print("Projects:")
        show()
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("No project yet. Add your working repos:\n   bin/genius project add <git url | folder with the repo>")
        return
    print("No project yet. Each project is cloned into projects/, so workers never touch your own working folder.")
    while True:
        try:
            folder = input("Folder with your repos, a repo's folder, or a git URL (empty to finish): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not folder:
            return
        full = os.path.realpath(os.path.expanduser(folder))
        if not os.path.isdir(full) or os.path.exists(os.path.join(full, ".git")):
            print("  " + add(folder)[1])
            continue
        found = scan(full) or []
        if not found:
            print("  no new git repos directly in this folder")
            continue
        for i, path in enumerate(found, 1):
            print(f"  {i}. {os.path.basename(path)}   {repo_of(path) or 'no remote'}")
        try:
            pick = input("Which to add? Numbers with spaces, «all», or empty for none: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        for path in (found if pick == "all" else [found[int(n) - 1] for n in pick.split() if n.isdigit() and 0 < int(n) <= len(found)]):
            print("  " + add(path)[1])


def main() -> None:
    a = sys.argv[1:]
    name = ""
    if "--name" in a:
        i = a.index("--name")
        name = a[i + 1] if i + 1 < len(a) else ""
        del a[i:i + 2]
    if a in ([], ["list"]):
        show()
    elif len(a) == 2 and a[0] == "add":
        ok, said = add(a[1], name)
        print(said)
        sys.exit(0 if ok else 1)
    elif a == ["offer"]:
        offer()
    else:
        sys.exit("usage: bin/genius project list | add <git url | folder> [--name <name>]\n"
                 "       To remove a project, follow the skill project-management: it checks for work that is not landed first.")


if __name__ == "__main__":
    main()
