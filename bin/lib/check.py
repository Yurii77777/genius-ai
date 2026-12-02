"""check — what this computer has for the tool, and what is missing or broken. Changes nothing.

    bin/genius check [--no-network] [--json]

Each line is one fact:   ✅ fine   ⚠️ works, but something is off   ⛔ a part does not work
A line that is not ✅ carries its fix after «→». Exit code 1 when any line is ⛔.
--no-network skips the checks that call GitHub.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import kb  # noqa: E402
import projects  # noqa: E402

OK, WARN, BAD = "✅", "⚠️", "⛔"
out = []


def say(mark, group, what, fix=""):
    out.append({"mark": mark, "group": group, "what": what, "fix": fix})


def run(*args, timeout=10):
    """(exit code, first line of the output); (127, "") when the program is not there."""
    if not shutil.which(args[0]):
        return 127, ""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        text = (r.stdout or r.stderr).strip()
        return r.returncode, text.split("\n")[0] if text else ""
    except subprocess.TimeoutExpired:
        return 124, "no answer in time"
    except OSError as e:
        return 1, str(e)


def read_json(path):
    """(data, error): ({}, "") when the file is missing."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), ""
    except FileNotFoundError:
        return {}, ""
    except ValueError as e:
        return None, str(e)


def gh_accounts():
    """The GitHub logins gh is signed in with."""
    try:
        r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, timeout=12)
    except (OSError, subprocess.SubprocessError):
        return []
    return list(dict.fromkeys(re.findall(r"account (\S+)", r.stdout + r.stderr)))


def gh_account_for(repo):
    """The signed-in login that can read the repo, or "" when none can. The token never leaves the process."""
    for login in gh_accounts():
        try:
            token = subprocess.run(["gh", "auth", "token", "--user", login], capture_output=True, text=True, timeout=8).stdout.strip()
            if not token:
                continue
            r = subprocess.run(["gh", "repo", "view", repo, "--json", "name", "-q", ".name"], capture_output=True, text=True,
                               timeout=12, env=dict(os.environ, GH_TOKEN=token))
            if r.returncode == 0:
                return login
        except (OSError, subprocess.SubprocessError):
            continue
    return ""


def base():
    g = "Knowledge base"
    if not os.path.exists(kb.KEY):
        return say(BAD, g, "there is no base yet", "run in a terminal: bin/genius init")
    listed = kb.listed()
    if listed is None and os.path.exists(kb.MANIFEST):
        return say(BAD, g, "the signature of the list does not verify: no record is served",
                   "put back manifest.json and manifest.sig from your backup (README «When something is wrong»)")
    say(OK, g, f"{len(listed or {})} records signed by the owner")
    if kb.LOCKED:
        code, _ = run("/usr/bin/cmp", "-s", os.path.join(HERE, "kb.py"), os.path.join(kb.LOCK, "kb.py"))
        if code:
            say(WARN, g, "the root-owned copy of the checks is older than this folder's code",
                "run in a terminal: sudo bin/kb-lock install")
        else:
            say(OK, g, "the lock is on (root owns the checks)")
    if not shutil.which("ollama"):
        return say(WARN, g, "search works on exact words only: Ollama is not installed",
                   "brew install ollama && ollama pull bge-m3 && bin/genius know reembed")
    model = os.environ.get("GENIUS_EMBED_MODEL", "bge-m3")
    try:
        with urllib.request.urlopen(os.environ.get("OLLAMA_HOST_URL", "http://127.0.0.1:11434") + "/api/tags", timeout=2) as r:
            names = [m.get("name", "") for m in json.load(r).get("models", [])]
    except (OSError, ValueError):
        return say(OK, g, "Ollama is installed; its server is not running now and starts by itself on the first search")
    if any(n == model or n.startswith(model + ":") for n in names):
        say(OK, g, f"search by meaning is on ({model})")
    else:
        say(WARN, g, f"search works on exact words only: the model {model} is not downloaded",
            f"ollama pull {model} && bin/genius know reembed")


def hooks():
    g = "Hooks"
    data, err = read_json(os.path.join(ROOT, ".claude", "settings.json"))
    if data is None:
        return say(BAD, g, f".claude/settings.json is not valid JSON ({err}): no hook runs", "fix the file; git shows what changed")
    missing = set()
    for groups in (data.get("hooks") or {}).values():
        for grp in groups:
            for h in grp.get("hooks", []):
                for path in re.findall(r'\$CLAUDE_PROJECT_DIR/([^"\s]+)', h.get("command", "")):
                    if not os.path.exists(os.path.join(ROOT, path)):
                        missing.add(path)
    if missing:
        say(BAD, g, "a hook points to a file that is not there: " + ", ".join(sorted(missing)), "restore the file from git")
    elif not data.get("hooks"):
        say(BAD, g, "no hook is registered: nothing brings the knowledge to the agent", "restore .claude/settings.json from git")
    else:
        say(OK, g, "registered, and every script is in place (they load when a Claude Code session starts)")


def gate():
    g = "Gate"
    try:
        import gate as gate_lib
        known, broken = gate_lib.rules()
    except Exception as e:
        return say(BAD, g, f"the gate cannot read the owner's decisions ({type(e).__name__}: {e}): every important action asks",
                   "python3 -I bin/lib/gate.py selftest")
    say(OK, g, f"{len(known)} decisions of the owner; every other important action asks the operator")
    for b in broken:
        say(WARN, g, f"a gate record that cannot be read decides nothing: {b}", "bin/genius gate list · bin/genius know drop <id>")


def setup_and_projects(network):
    g = "Setup"
    cfg = projects.read()
    if cfg.get("language") in ("uk", "en") and cfg.get("gender") in ("female", "male"):
        say(OK, g, f"language {cfg['language']}, gender {cfg['gender']}")
    else:
        say(WARN, g, "the first setup is not finished: no language and gender", "run in a terminal: bin/genius init")
    local, err = read_json(os.path.join(ROOT, ".claude", "settings.local.json"))
    if local is None:
        say(WARN, g, f".claude/settings.local.json is not valid JSON ({err})", "fix it by hand, or remove it and run: bin/genius style")
    elif local.get("outputStyle"):
        sys.path.insert(0, HERE)
        import setup
        known = [n for n, _ in setup.styles()]
        if local["outputStyle"] in known:
            say(OK, g, f"style: {local['outputStyle']}")
        else:
            say(WARN, g, f"style «{local['outputStyle']}» is not one of this repo's ({', '.join(known) or 'none'}): "
                         "fine when it is your own style in ~/.claude", "")
    g = "Projects"
    listed = cfg.get("projects") or []
    if not listed:
        return say(WARN, g, "no project is attached", "bin/genius project add <path>")
    for p in listed:
        full = projects.real(p.get("path", ""))
        name = p.get("name", "?")
        if not os.path.isdir(full):
            say(BAD, g, f"{name}: the folder is missing ({p.get('path')})",
                f"attach it again from its new place, or detach it: bin/genius project remove {name}")
            continue
        if not projects.is_repo(full):
            say(WARN, g, f"{name}: not a git repo", "")
            continue
        code, url = run("git", "-C", full, "remote", "get-url", "origin")
        m = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$", url or "")
        if code or not m:
            say(OK, g, f"{name}: in place" + ("" if not code else " (no «origin» remote)"))
        elif not network or not shutil.which("gh"):
            say(OK, g, f"{name}: in place ({m.group(1)}; GitHub not asked)")
        else:
            code, text = run("gh", "repo", "view", m.group(1), "--json", "name", "-q", ".name", timeout=12)
            if code == 0:
                say(OK, g, f"{name}: in place, GitHub answers for {m.group(1)}")
            elif code == 124:
                say(WARN, g, f"{name}: GitHub did not answer in time for {m.group(1)}", "check the network, then run the check again")
            else:
                other = gh_account_for(m.group(1))
                if other:
                    say(WARN, g, f"{name}: the active gh account cannot read {m.group(1)}; the account «{other}» can",
                        f"for work in this project: gh auth switch --user {other}")
                else:
                    say(BAD, g, f"{name}: no signed-in gh account can read {m.group(1)}",
                        "sign in with the account that owns it, in a terminal: gh auth login")


def tools(network):
    g = "Tools"
    code, text = run("git", "--version")
    say(OK if code == 0 else BAD, g, text or "git is missing", "" if code == 0 else "xcode-select --install")
    if not shutil.which("gh"):
        say(WARN, g, "gh is not installed: pull requests and checks of the projects cannot be read", "brew install gh && gh auth login")
    elif network:
        code, text = run("gh", "auth", "status", timeout=12)
        if code == 0:
            say(OK, g, "gh is signed in")
        elif code == 124:
            say(WARN, g, "gh did not answer in time: the network, not the login, may be the cause", "check the network first")
        else:
            say(BAD, g, "gh is not signed in", "run in a terminal: gh auth login")
    g = "Herdr"
    if not shutil.which("herdr-app"):
        say(WARN, g, "not installed: projects have no spaces of their own; everything else works", "")
    else:
        _, app = run("herdr-app", "--version")
        _, core = run("hc", "--version")
        spaces = projects.herdr_spaces()
        if spaces is None:
            say(WARN, g, f"{app}, {core}: the window does not answer", "open Herdr; herdr-app status says what is wrong")
        else:
            say(OK, g, f"{app}, {core}: the window answers, {len(spaces)} spaces")
    g = "Review"
    if shutil.which("lavish-axi"):
        say(OK, g, "lavish-axi is installed: the owner can comment on a page itself")
    else:
        say(WARN, g, "lavish-axi is not installed: reviews go by live URL and chat only", "")
    g = "Agents"
    found = []
    for name in ("claude", "codex", "opencode"):
        code, text = run(name, "--version", timeout=8)
        if code == 0 and text:
            found.append(f"{name} {text[:40]}")
    say(OK if found else WARN, g, "; ".join(found) if found else "no agent program found (claude, codex, opencode)",
        "" if found else "install the one you use")


def voice():
    g = "Voice"
    v = (projects.read().get("voice") or {})
    if not v.get("enabled"):
        return say(OK, g, "off (turn it on: bin/genius voice)")
    sys.path.insert(0, os.path.join(ROOT, "voice", "lib"))
    try:
        import doctor
        lang = projects.read().get("language") or "all"
        langs = ["uk", "en"] if lang == "all" else [lang]
        r = doctor.report(langs, v.get("dictation") == "on", False)
    except Exception as e:                                   # the voice has its own doctor: never let it break this one
        return say(BAD, g, f"the voice check failed: {e}", "voice/bin/doctor")
    if r["verdict"] == "ready":
        say(OK, g, "on, and everything it needs is installed")
    elif r["machine"]["audio"]["muted"]:
        say(WARN, g, "on, but the sound of this Mac is muted", "turn the sound on")
    else:
        say(BAD, g, f"on, but not ready ({r['verdict']})", "voice/bin/doctor shows what is missing; then bin/genius voice")
    for p in (r.get("dictation_permissions") or []):
        if isinstance(p, dict) and p.get("state") not in (None, "ok", "granted", "not-needed"):
            say(WARN, g, f"F5: {p.get('name', '?')}: {p.get('why', '')}", p.get("fix", ""))


def main():
    a = sys.argv[1:]
    network = "--no-network" not in a
    for step in (base, hooks, gate, lambda: setup_and_projects(network), lambda: tools(network), voice):
        try:
            step()
        except SystemExit as e:                              # a broken config stops its reader: report it as a line
            say(BAD, "Setup", str(e), "")
    if "--json" in a:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        group = None
        for line in out:
            if line["group"] != group:
                group = line["group"]
                print(f"\n{group}")
            print(f"  {line['mark']} {line['what']}" + (f"\n       → {line['fix']}" if line["fix"] and line["mark"] != OK else ""))
        bad = sum(l["mark"] == BAD for l in out)
        warn = sum(l["mark"] == WARN for l in out)
        print(f"\n{'All in place.' if not bad and not warn else f'{bad} broken, {warn} to look at.'}")
    sys.exit(1 if any(l["mark"] == BAD for l in out) else 0)


if __name__ == "__main__":
    main()
