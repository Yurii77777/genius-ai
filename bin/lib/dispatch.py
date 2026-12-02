"""dispatch — which agent program and model take a task. The coordinator names the kind of work; a script does the rest.

    bin/genius dispatch kinds                    the kinds of work and the chain of profiles behind each
    bin/genius dispatch <task-id> <kind>         choose the profile for a task and record it; prints the spawn flags
    bin/genius dispatch off <name> [-- <why>]    stop using a program, a provider or one model (limits ran out, it misbehaves)
    bin/genius dispatch on <name>                use it again
    bin/genius dispatch off                      what is switched off now

The map is config/crew-dispatch.json (personal). Each rule carries a `kind` — one short word — next to its `when`
text, and `use`: one profile or a chain of them, best first.

    {"kind": "review", "when": "Code review of a PR…", "use": [{"harness": "codex"}, {"harness": "opencode", "model": "…"}]}

The script takes the first profile of the chain whose program is installed and which is not switched off. That is
the whole choice: no quota arithmetic, no opinion of a model. It writes data/<task-id>/dispatch-resolution.json in
the form bin/fm-spawn.sh checks, so a worker cannot be started on anything else without `--dispatch-override`.

A kind with no rule, or a chain with nothing left, is an error with the reason: nothing is guessed.
`default_effort` at the top of the map is the effort of a profile that names none, for the programs that take one.
`<name>` for off/on is a harness (codex), a provider (ollama), or harness:model (opencode:ollama-cloud/kimi-k3).
Standard library only, Python 3.9.
"""
import json
import os
import shutil
import sys
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MAP = os.path.join(ROOT, "config", "crew-dispatch.json")
OFF = os.path.join(ROOT, "config", "dispatch-off.json")
TAKES_EFFORT = {"claude", "codex"}
PROGRAM = {"claude": "claude", "codex": "codex", "opencode": "opencode", "pi": "pi", "grok": "grok", "cursor": "cursor-agent",
           "gemini": "gemini", "kimi": "kimi"}


def load_map() -> dict:
    try:
        with open(MAP, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        sys.exit("⛔ there is no config/crew-dispatch.json: no map of which model takes which work.")
    except ValueError as e:
        sys.exit(f"⛔ config/crew-dispatch.json is not valid JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("rules", []), list):
        sys.exit("⛔ config/crew-dispatch.json: «rules» must be a list.")
    return data


def chains(data: dict) -> Dict[str, List[dict]]:
    """{kind: [profile, …]} — every rule that carries a kind, plus «default»."""
    out: Dict[str, List[dict]] = {}
    for rule in data.get("rules", []):
        kind = rule.get("kind") if isinstance(rule, dict) else None
        if isinstance(kind, str) and kind and kind not in out:
            use = rule.get("use")
            out[kind] = use if isinstance(use, list) else [use] if isinstance(use, dict) else []
    default = data.get("default")
    if default:
        out.setdefault("default", default if isinstance(default, list) else [default])
    return out


def off_read() -> Dict[str, str]:
    try:
        with open(OFF, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def off_write(data: Dict[str, str]) -> None:
    os.makedirs(os.path.dirname(OFF), exist_ok=True)
    tmp = f"{OFF}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, OFF)


def label(p: dict) -> str:
    return p.get("harness", "?") + (":" + p["model"] if p.get("model") else "") + ("@" + p["effort"] if p.get("effort") else "")


def why_not(p: dict, off: Dict[str, str]) -> str:
    """Why a profile cannot be used now, or "" when it can."""
    harness = p.get("harness") or ""
    if not harness:
        return "the profile names no harness"
    for name in (harness, p.get("provider") or "", f"{harness}:{p.get('model')}" if p.get("model") else ""):
        if name and name in off:
            return f"«{name}» is switched off" + (f" ({off[name]})" if off[name] else "")
    if not shutil.which(PROGRAM.get(harness, harness)):
        return f"the program «{PROGRAM.get(harness, harness)}» is not installed"
    return ""


def choose(kind: str, data: dict, off: Dict[str, str]) -> Tuple[Optional[dict], List[str]]:
    """(the profile to use, why each earlier one was skipped). (None, reasons) when the chain has nothing left."""
    skipped = []
    for p in chains(data).get(kind, []):
        reason = why_not(p, off)
        if reason:
            skipped.append(f"{label(p)}: {reason}")
            continue
        chosen = {k: p[k] for k in ("harness", "model", "effort") if p.get(k)}
        if "effort" not in chosen and chosen["harness"] in TAKES_EFFORT and isinstance(data.get("default_effort"), str):
            chosen["effort"] = data["default_effort"]
        return chosen, skipped
    return None, skipped


RULES_BEGIN, RULES_END = "<!-- owner-rules:begin -->", "<!-- owner-rules:end -->"


def owner_rules(task: str) -> int:
    """Put the owner's signed rules that fit this task into its brief, so a worker of any program gets them: a worker
    outside Claude Code has no hook that would bring them. Returns how many. The block is rewritten on every call."""
    import re
    path = os.path.join(ROOT, "data", task, "brief.md")
    with open(path, encoding="utf-8") as f:
        brief = f.read()
    brief = re.sub(re.escape(RULES_BEGIN) + r".*?" + re.escape(RULES_END) + r"\n?", "", brief, flags=re.S)
    m = re.search(r"^# Task\n(.*?)(?=^# )", brief, re.S | re.M)
    task_text = (m.group(1) if m else brief[:3000]).strip()
    project = re.search(r"git worktree of ([^\s,]+)", brief)
    name = project.group(1) if project else ""
    query = "\n".join(l for l in task_text.split("\n") if l.strip() and not l.lstrip().startswith("#"))
    try:
        sys.path.insert(0, HERE)
        import know
        import registry
        # every signed record of this project, by its key; from the rest only what fits the task by meaning
        own = know.of_project(name)[:30] if name in registry.names() else []
        have = {r["id"] for r in own}
        general = [r for _, r in know.relevant(query[:2000], name, know.HOOK_MIN, 8, "", exact_passes=True)
                   if r["id"] not in have and r["project"] not in registry.names()]
        found = [(0, r) for r in own + general]
    except Exception:
        found = []
    if found:
        lines = [RULES_BEGIN, "## The owner's standing rules for this work",
                 "These are the owner's own signed rules, found for this task. Follow them. Where one disagrees with the task "
                 "above, do not choose: stop and report it as `needs-decision`."]
        for _, r in found:
            lines.append(f"- [{r['project'] or 'general'} · {r['kind']}] {r['text']}")
        block = "\n".join(lines) + "\n" + RULES_END + "\n"
        at = m.end() if m else len(brief)
        brief = brief[:at] + block + "\n" + brief[at:]
    tmp = f"{path}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(brief)
    os.replace(tmp, path)
    return len(found)


def flags(p: dict) -> str:
    return " ".join(f"--{k} {p[k]}" for k in ("harness", "model", "effort") if p.get(k))


def resolve(task: str, kind: str) -> None:
    data = load_map()
    known = chains(data)
    if kind not in known:
        sys.exit(f"⛔ no kind «{kind}». Kinds: " + (", ".join(known) or "none — the rules of config/crew-dispatch.json carry no `kind`"))
    folder = os.path.join(ROOT, "data", task)
    if not os.path.isfile(os.path.join(folder, "brief.md")):
        sys.exit(f"⛔ no brief for «{task}» (data/{task}/brief.md). Write the brief first: bin/fm-brief.sh")
    with open(os.path.join(folder, "brief.md"), encoding="utf-8") as f:
        if "{TASK}" in f.read():
            sys.exit(f"⛔ the brief of «{task}» still has the {{TASK}} placeholder: write the task into it first.")
    chosen, skipped = choose(kind, data, off_read())
    if chosen is None:
        sys.exit(f"⛔ nothing left in the chain of «{kind}»:\n   " + "\n   ".join(skipped or ["the chain is empty"]) +
                 "\n   Switch one on (bin/genius dispatch on <name>), or ask the owner which model takes this.")
    record = {"task": task, "status": "clear", "profile": chosen, "kind": kind, "skipped": skipped, "by": "bin/lib/dispatch.py"}
    tmp = os.path.join(folder, f"dispatch-resolution.json.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, os.path.join(folder, "dispatch-resolution.json"))
    for s in skipped:
        print(f"skipped  {s}")
    rules = owner_rules(task)
    print(f"✅ {task}: {kind} → {label(chosen)}")
    print(f"   the owner's rules put into the brief: {rules}")
    print(f"   spawn with:  {flags(chosen)}")


def show_kinds() -> None:
    data = load_map()
    off = off_read()
    known = chains(data)
    if not known:
        print("no rule of config/crew-dispatch.json carries a `kind`: add one short word to each rule.")
        return
    width = max(len(k) for k in known)
    for kind, chain in known.items():
        parts = [label(p) + (" ✗" if why_not(p, off) else "") for p in chain]
        print(f"{kind:<{width}}  " + "  →  ".join(parts))
    if any(why_not(p, off) for c in known.values() for p in c):
        print("✗ = skipped now (switched off, or its program is not installed)")
    missing = [r.get("when", "")[:50] for r in data.get("rules", []) if isinstance(r, dict) and not r.get("kind")]
    for when in missing:
        print(f"⚠️ a rule without a kind cannot be chosen by this command: «{when}…»")


def main() -> None:
    a = sys.argv[1:]
    if a in ([], ["kinds"]):
        return show_kinds()
    if a[0] in ("off", "on"):
        off = off_read()
        if a[0] == "off" and len(a) == 1:
            if not off:
                print("nothing is switched off.")
            for name, why in off.items():
                print(f"{name}" + (f"   — {why}" if why else ""))
            return
        if len(a) < 2:
            sys.exit("usage: bin/genius dispatch off|on <harness | provider | harness:model>")
        name = a[1]
        if a[0] == "off":
            off[name] = " ".join(a[3:]) if len(a) > 3 and a[2] == "--" else ""
            off_write(off)
            print(f"✅ «{name}» is switched off: the chains skip it.")
        else:
            if off.pop(name, None) is None:
                sys.exit(f"«{name}» was not switched off.")
            off_write(off)
            print(f"✅ «{name}» is back in the chains.")
        return
    if len(a) == 2:
        return resolve(a[0], a[1])
    sys.exit("usage: bin/genius dispatch kinds | <task-id> <kind> | off [<name> [-- <why>]] | on <name>")


if __name__ == "__main__":
    main()
