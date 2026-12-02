"""/know: the owner's text → the knowledge base, by script. The model is not called.

    /know [project] [rule|decision|fact] <text>      project: a config name, a tag (CH) or a spoken name;
                                                     none → the tool itself. The kind by default is «rule».
A hook on UserPromptSubmit and UserPromptExpansion: it takes the typed text, runs `know add` (Touch ID shows
the text) and blocks the message, so the answer is this script's and nothing is reworded on the way.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
try:                                                # the root-owned copy (bin/kb-lock)
    with open(os.path.join(HERE, "root.path"), encoding="utf-8") as _f:
        ROOT = _f.read().strip()
except OSError:
    ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from kb import APP, LOCK  # noqa: E402
USAGE = "/know [project] [rule|decision|fact] <text>"


def names():
    """{lower-case name, tag or spoken name: the project's config name}"""
    out = {APP: APP}
    try:
        with open(os.path.join(ROOT, "genius.config.json"), encoding="utf-8") as f:
            projects = json.load(f).get("projects") or []
    except (OSError, ValueError):                   # no project is attached yet
        projects = []
    for p in projects:
        n = p["name"]
        out[n.lower()] = n
        try:
            with open(os.path.join(ROOT, "data", "projects", n, "project.json"), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        for w in (d.get("tag", "").split() or [""])[-1:] + [d.get("spoken", "")]:
            if w:
                out[w.lower()] = n
    return out


def parse(body):
    """Take the project and the kind off the front; the rest is the text, untouched. A project word counts only
    when it is typed as a setting: «shop: text» or a word the owner would not start a sentence with (latin)."""
    project, kind, known, text = APP, "rule", names(), body.strip()
    for _ in range(2):
        m = re.match(r"(\S+)\s+(.+)", text, re.S)
        if not m:
            break
        word, rest = m.group(1), m.group(2)
        key = word.rstrip(":").lower()
        if key in ("rule", "decision", "fact"):
            kind, text = key, rest
        elif key in known and (word.endswith(":") or key.isascii()):
            project, text = known[key], rest
        else:
            break
    if project == APP:                              # «shop - …»: the first word names the project and stays in the text
        first = re.match(r"\W*([\w-]+)", text)
        project = known.get(first.group(1).lower(), project) if first else project
    return project, kind, text.strip()


def body_of(h):
    if h.get("command_name") == "know":
        return h.get("command_args") or ""
    m = re.match(r"\s*/know(?:\s+(.*))?\s*$", h.get("prompt") or "", re.S)
    return (m.group(1) or "") if m else None


def main():
    lock = LOCK
    if HERE != lock and os.path.exists(os.path.join(lock, "pub.pem")):
        return                                      # the root-owned copy handles /know: never two Touch ID windows
    try:
        h = json.load(sys.stdin)
    except ValueError:
        return
    if h.get("agent_id") or os.environ.get("GENIUS_AGENT"):
        return
    body = body_of(h)
    if body is None:
        return
    project, kind, text = parse(body)
    if not text:
        said = USAGE
    else:
        try:
            r = subprocess.run(["/usr/bin/python3", "-I", os.path.join(HERE, "know.py"), "add", text,
                                "--project", project, "--kind", kind, "--source", "owner /know"],
                               capture_output=True, text=True, timeout=160)
            out = (r.stdout + r.stderr).strip()
            said = (f"✅ saved · {project} · {kind}\n{text}\n{out}" if r.returncode == 0 else f"⛔ not saved: {out}\n{text}")
        except subprocess.TimeoutExpired:
            said = f"⛔ not saved: no answer\n{text}"
    print(json.dumps({"decision": "block", "reason": said}, ensure_ascii=False))


if __name__ == "__main__":
    main()
