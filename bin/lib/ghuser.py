"""ghuser — which signed-in GitHub account can read a repo. Nobody switches the gh account by hand.

    ghuser.py login <cwd> [gh arguments…]     prints the login to use for this gh call, or nothing for the active one

bin/shim/gh calls it before every gh call and exports that account's token for that one process, so a personal and
a work account live side by side: the repo decides. The active account is never switched.

The repo is read from the call itself (-R/--repo, a github.com URL, an api path «repos/<owner>/<repo>/…», GH_REPO),
else from the folder's origin remote. The answer is cached in state/gh-accounts.json, because finding it asks GitHub
once per signed-in account. A repo no signed-in account can read gets no answer and is asked again next time.
No token is written anywhere. Standard library only, Python 3.9.
"""
import json
import os
import re
import subprocess
import sys
import time
from typing import List

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CACHE = os.path.join(ROOT, "state", "gh-accounts.json")
GH = os.environ.get("GENIUS_REAL_GH") or "gh"
REPO = re.compile(r"^[A-Za-z0-9][\w.-]*/[\w.-]+$")


def repo_of_url(url: str) -> str:
    m = re.search(r"github\.com[:/]+([^/\s]+)/([^/\s#?]+?)(?:\.git)?(?:[/#?].*)?$", url or "")
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def repo_of_call(cwd: str, args: List[str]) -> str:
    for i, a in enumerate(args):
        if a in ("-R", "--repo") and i + 1 < len(args):
            return repo_of_url(args[i + 1]) or (args[i + 1] if REPO.match(args[i + 1]) else "")
        if a.startswith("--repo="):
            v = a.split("=", 1)[1]
            return repo_of_url(v) or (v if REPO.match(v) else "")
    for a in args:
        if "github.com" in a and repo_of_url(a):
            return repo_of_url(a)
        m = re.search(r"(?:^|/)repos/([^/\s]+/[^/\s?]+)", a)
        if m:
            return m.group(1)
    if os.environ.get("GH_REPO"):
        return repo_of_url(os.environ["GH_REPO"]) or os.environ["GH_REPO"]
    try:
        r = subprocess.run(["/usr/bin/git", "-C", cwd, "remote", "get-url", "origin"], capture_output=True, text=True, timeout=5)
        return repo_of_url(r.stdout.strip()) if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def gh(*args: str, token: str = "", timeout: int = 12) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("GH_TOKEN", None)
    if token:
        env["GH_TOKEN"] = token
    return subprocess.run([GH, *args], capture_output=True, text=True, timeout=timeout, env=env)


def accounts() -> List[str]:
    try:
        r = gh("auth", "status")
    except (OSError, subprocess.SubprocessError):
        return []
    return list(dict.fromkeys(re.findall(r"account (\S+)", r.stdout + r.stderr)))


def reads(repo: str, token: str = "") -> bool:
    try:
        return gh("repo", "view", repo, "--json", "name", "-q", ".name", token=token).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def cache_read() -> dict:
    try:
        with open(CACHE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def login_for(repo: str) -> str:
    """The login whose token this repo needs, or "" when the active account reads it (or nobody does)."""
    if not repo or not REPO.match(repo):
        return ""
    cache = cache_read()
    if repo in cache and isinstance(cache[repo], dict):
        return cache[repo].get("login", "")
    found, known = "", False
    if reads(repo):
        known = True
    else:
        for login in accounts():
            try:
                token = gh("auth", "token", "--user", login, timeout=8).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                continue
            if token and reads(repo, token):
                found, known = login, True
                break
    if known:                                        # an unreadable repo is not cached: a login may appear later
        cache[repo] = {"login": found, "at": int(time.time())}
        try:
            os.makedirs(os.path.dirname(CACHE), exist_ok=True)
            tmp = f"{CACHE}.{os.getpid()}"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cache, f, indent=2)
                f.write("\n")
            os.replace(tmp, CACHE)
        except OSError:
            pass
    return found


def main() -> None:
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "login":
        print(login_for(repo_of_call(a[1], a[2:])))
    elif len(a) == 2 and a[0] == "repo":
        print(login_for(a[1]))
    else:
        sys.exit("usage: ghuser.py login <cwd> [gh arguments…] | repo <owner/repo>")


if __name__ == "__main__":
    main()
