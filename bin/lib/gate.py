"""gate — an important action runs only on the owner's signed decision, or on the operator's word at that moment.

The gate has no opinion of its own. bin/lib/actions.py names the action (its kind, its target, its project);
this script looks for the owner's decision about exactly that, and when there is none, it asks the operator.
A clean install has no decisions: every important action asks. Decisions grow as the owner gives them.

    /gate allow|deny|ask <kind> [<project>|*] [<target>|*] [-- <note>]     the owner, in Claude Code (Touch ID)
    bin/genius gate allow|deny|ask <kind> [<project>|*] [<target>|*]       the same, in a terminal
    bin/genius gate drop <kind> [<project>|*] [<target>|*]                 remove a decision (Touch ID)
    bin/genius gate list                                                   every decision
    bin/genius gate test "<command>" [--cwd <folder>]                      what the gate would say; runs nothing
    (hook)  PreToolUse, Bash   gate.py hook

A decision is a signed record of the knowledge base (kind «gate»), so only the owner can make one. It is found
by its exact key — kind, project, target — never by similarity of words.

| verdict | what happens |
|---------|--------------|
| allow   | the gate steps aside; Claude Code's own permission rules still apply |
| deny    | the action is refused, with the owner's note |
| ask     | the operator is asked every time (the same as no decision, but said on purpose) |

Which decision wins: the one that names the project beats «*»; then an exact target beats a pattern (`release/*`),
and a pattern beats «*». Between equals, deny beats ask, and ask beats allow.
A target the gate could not read for sure («?») never passes on an allow: it asks.
A failure of the gate itself, on a command that holds a gated word, asks too.

Kinds and targets: the table at the top of bin/lib/actions.py.   Self-check: python3 -I bin/lib/gate.py selftest
"""
import fnmatch
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple

HERE = os.path.dirname(os.path.realpath(__file__))
try:                                                # the root-owned copy (bin/kb-lock)
    with open(os.path.join(HERE, "root.path"), encoding="utf-8") as _f:
        ROOT = _f.read().strip()
except OSError:
    ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import actions  # noqa: E402
import kb  # noqa: E402
from actions import KINDS, UNKNOWN, Action  # noqa: E402

VERDICTS = ("allow", "deny", "ask")
STRENGTH = {"deny": 2, "ask": 1, "allow": 0}
RECORD = re.compile(r"^gate (allow|deny|ask) ([a-z-]+) (\S+)$")
NONE = "-"                                          # an action outside every attached project


@dataclass(frozen=True)
class Rule:
    verdict: str         # allow | deny | ask
    kind: str            # one of actions.KINDS
    project: str         # an attached project's name, or "*"
    target: str          # exact, a pattern with *, or "*"
    id: str = ""
    note: str = ""

    def text(self) -> str:
        return f"gate {self.verdict} {self.kind} {self.target}"

    def line(self) -> str:
        return f"{self.verdict:<5} {self.kind:<14} project {self.project:<24} target {self.target}" + (f"   — {self.note}" if self.note else "")


def rule_id(kind: str, project: str, target: str) -> str:
    return hashlib.sha1(f"gate|{kind}|{project}|{target}".encode()).hexdigest()[:16]


def projects() -> List[dict]:
    try:
        with open(os.path.join(ROOT, "genius.config.json"), encoding="utf-8") as f:
            return [p for p in (json.load(f).get("projects") or []) if isinstance(p, dict) and p.get("name")]
    except (OSError, ValueError):
        return []


def project_of(action: Action) -> str:
    """The attached project an action belongs to: by the folder it runs in, else by the repo it names."""
    cwd = os.path.realpath(action.cwd)
    best, name = "", NONE
    listed = projects()
    for p in listed:
        path = os.path.realpath(os.path.expanduser(p.get("path", "")))
        if (cwd == path or cwd.startswith(path + os.sep)) and len(path) > len(best):
            best, name = path, p["name"]
    if not action.repo:
        return name
    origin = lambda path: actions.repo_of_url(actions.git(path, "remote", "get-url", "origin"))     # noqa: E731
    if name != NONE and origin(best) == action.repo:
        return name
    for p in listed:                                            # the command names another repo than the folder's
        if origin(os.path.realpath(os.path.expanduser(p.get("path", "")))) == action.repo:
            return p["name"]
    return NONE                                                 # a repo no attached project has: no project's decision fits


def rules() -> Tuple[List[Rule], List[str]]:
    """(the owner's signed decisions, the gate records that could not be read)."""
    if not os.path.exists(kb.DB):
        return [], []
    signed = kb.trusted()
    good, broken = [], []
    c = sqlite3.connect("file:" + kb.DB.replace(" ", "%20") + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    try:
        rows = c.execute("SELECT * FROM entries WHERE kind = 'gate'").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        c.close()
    for r in rows:
        if signed.get(r["id"]) != kb.digest(r):
            continue                                            # not signed by the owner: it does not exist
        m = RECORD.match(r["text"] or "")
        if not m or m.group(2) not in KINDS or not r["project"]:
            broken.append(f"{r['id']}: {r['text']!r} (project {r['project']!r})")
            continue
        good.append(Rule(m.group(1), m.group(2), r["project"], m.group(3), r["id"], r["context"] or ""))
    return good, broken


def decide(action: Action, project: str, known: List[Rule]) -> Tuple[str, Optional[Rule]]:
    """(verdict, the rule behind it). ("ask", None) when the owner decided nothing about this action."""
    best: Optional[Tuple[int, int, Rule]] = None
    for r in known:
        if r.kind != action.kind or r.project not in (project, "*"):
            continue
        if action.target == UNKNOWN:
            if r.target != "*" or r.verdict == "allow":         # an unread target never rides on an allow
                continue
            score = 0
        elif r.target == action.target:
            score = 2
        elif r.target == "*":
            score = 0
        elif "*" in r.target and fnmatch.fnmatchcase(action.target, r.target):
            score = 1
        else:
            continue
        key = ((10 if r.project == project else 0) + score, STRENGTH[r.verdict])
        if best is None or key > best[:2]:
            best = (key[0], key[1], r)
    return (best[2].verdict, best[2]) if best else ("ask", None)


def describe(action: Action, project: str) -> str:
    where = f"project {project}" if project != NONE else "no attached project"
    repo = f", repo {action.repo}" if action.repo else ""
    return f"{action.kind} → {action.target} ({where}{repo})"


def judge(command: str, cwd: str) -> List[Tuple[Action, str, str, Optional[Rule]]]:
    """[(action, project, verdict, rule)] for every important action in the command."""
    found = actions.recognise(command, cwd)
    if not found:
        return []
    known, _ = rules()
    out = []
    for a in found:
        project = project_of(a)
        verdict, rule = decide(a, project, known)
        out.append((a, project, verdict, rule))
    return out


def reply(decision: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def hook() -> None:
    try:
        h = json.load(sys.stdin)
    except ValueError:
        return
    if h.get("tool_name") != "Bash":
        return
    command = (h.get("tool_input") or {}).get("command") or ""
    cwd = h.get("cwd") or os.getcwd()
    try:
        judged = judge(command, cwd)
    except Exception as e:                                      # the gate broke: a gated word still gets a person
        if any(rx.search(command) for rx, _ in actions.FALLBACK):
            reply("ask", f"genius-ai-pro gate: the gate itself failed ({type(e).__name__}: {e}), and this command holds an "
                         "important action. Operator: look at the command before you allow it.")
        return
    if not judged:
        return
    denied = [(a, p, r) for a, p, v, r in judged if v == "deny"]
    if denied:
        lines = [f"• {describe(a, p)} — refused by the owner's decision «{r.text()}»" + (f": {r.note}" if r.note else "")
                 for a, p, r in denied]
        reply("deny", "genius-ai-pro gate:\n" + "\n".join(lines) +
              "\nThis is the owner's signed decision. Do not look for another way to do the same thing. "
              "Tell the owner what you wanted to do and why.")
        return
    asked = [(a, p, r) for a, p, v, r in judged if v == "ask"]
    if not asked:
        return                                                  # every action is allowed by the owner: step aside
    lines = []
    for a, p, r in asked:
        why = "the owner decided: ask every time" if r else "the owner has no decision about this"
        if a.target == UNKNOWN:
            why = "the gate could not read the target for sure"
        lines.append(f"• {describe(a, p)} — {why}")
        if a.target != UNKNOWN and not r:
            name = p if p != NONE else "*"
            lines.append(f"    to decide it for good:   /gate allow {a.kind} {name} {a.target}    or    /gate deny {a.kind} {name} {a.target}")
    reply("ask", "genius-ai-pro gate — an important action needs the operator:\n" + "\n".join(lines) +
          "\nAllow here lets this one command run. Only the owner makes a standing decision, with /gate.")


# ---------------------------------------------------------------- the owner's side

def parse_key(words: List[str]) -> Tuple[str, str, str, str]:
    """(kind, project, target, note) from «<kind> [<project>|*] [<target>|*] [-- note…]»."""
    note = ""
    if "--" in words:
        i = words.index("--")
        words, note = words[:i], " ".join(words[i + 1:])
    if not words or len(words) > 3:
        sys.exit("usage: gate allow|deny|ask <kind> [<project>|*] [<target>|*] [-- <note>]\n       kinds: " + ", ".join(KINDS))
    kind = words[0]
    project = words[1] if len(words) > 1 else "*"
    target = words[2] if len(words) > 2 else "*"
    if kind not in KINDS:
        sys.exit(f"⛔ no kind «{kind}». Kinds: " + ", ".join(KINDS))
    names = [p["name"] for p in projects()]
    if project not in names and project != "*":
        sys.exit(f"⛔ no attached project «{project}». Attached: " + (", ".join(names) or "none") + ". For every project write *")
    if target == UNKNOWN or re.search(r"\s", target):
        sys.exit(f"⛔ a target is one word without spaces, and never «{UNKNOWN}»")
    return kind, project, target, note


def write(verdict: str, words: List[str]) -> None:
    kind, project, target, note = parse_key(words)
    import know
    rule = Rule(verdict, kind, project, target, rule_id(kind, project, target), note)
    rec = {"id": rule.id, "at": datetime.now().astimezone().isoformat(timespec="seconds"), "project": project, "kind": "gate",
           "who": "owner", "source": "owner /gate", "text": rule.text(), "context": note}
    know.owner_write([rec], [], f"{kb.APP} gate: {verdict.upper()}  {kind} → {target}  in project {project}")
    print(f"✅ decided: {rule.line()}")


def drop(words: List[str]) -> None:
    kind, project, target, _ = parse_key(words)
    rid = rule_id(kind, project, target)
    if rid not in kb.trusted():
        sys.exit(f"⛔ there is no decision for {kind} · project {project} · target {target}")
    import know
    know.owner_write([], [rid], f"{kb.APP} gate: DROP the decision  {kind} → {target}  in project {project}")


def show() -> None:
    known, broken = rules()
    if not known:
        print("no decisions yet: every important action asks the operator.")
    for r in sorted(known, key=lambda r: (r.project, r.kind, r.target)):
        print(r.line())
    for b in broken:
        print(f"⚠️ a gate record that cannot be read, so it decides nothing: {b}")


def test(command: str, cwd: str) -> None:
    judged = judge(command, cwd)
    if not judged:
        print("nothing the gate cares about in this command.")
    for a, p, v, r in judged:
        print(f"{v.upper():<5} {describe(a, p)}" + (f"   ← «{r.text()}» for project {r.project}" if r else "   ← no decision of the owner"))


def slash() -> None:
    """UserPromptSubmit / UserPromptExpansion: «/gate …» typed by the owner runs here. The model is not called."""
    lock = kb.LOCK
    if HERE != lock and os.path.exists(os.path.join(lock, "gate.py")):
        return                                                  # the root-owned copy answers: never two Touch ID windows
    try:
        h = json.load(sys.stdin)
    except ValueError:
        return
    if h.get("agent_id"):
        return
    if h.get("command_name") == "gate":
        body = h.get("command_args") or ""
    else:
        m = re.match(r"\s*/gate(?:\s+(.*))?\s*$", h.get("prompt") or "", re.S)
        if not m:
            return
        body = m.group(1) or ""
    words = body.split()
    if not words:
        words = ["list"]
    if words[0] not in VERDICTS + ("drop", "list"):
        said = "usage: /gate allow|deny|ask <kind> [<project>|*] [<target>|*] [-- <note>]   ·   /gate drop …   ·   /gate list\nkinds: " + ", ".join(KINDS)
    else:
        try:
            r = subprocess.run(["/usr/bin/python3", "-I", os.path.join(HERE, "gate.py"), *words], capture_output=True, text=True, timeout=160)
            said = (r.stdout + r.stderr).strip() or "(no answer)"
        except subprocess.TimeoutExpired:
            said = "⛔ not decided: no answer in time"
    print(json.dumps({"decision": "block", "reason": said}, ensure_ascii=False))


def selftest() -> int:
    bad = 0

    def ok(cond: bool, what: str) -> None:
        nonlocal bad
        if not cond:
            bad += 1
            print("FAIL  " + what)

    A = lambda kind, target: Action(kind, target, "/x")         # noqa: E731
    R = lambda v, k, p, t: Rule(v, k, p, t, rule_id(k, p, t))   # noqa: E731
    ok(decide(A("merge", "develop"), "shop", []) == ("ask", None), "no decision → ask")
    known = [R("allow", "merge", "shop", "develop"), R("deny", "merge", "*", "main"), R("allow", "push", "shop", "feature/*"),
             R("deny", "push", "shop", "*"), R("ask", "remote", "*", "*"), R("allow", "remote", "shop", "203.0.113.7"),
             R("allow", "data-delete", "*", "*"), R("deny", "data-delete", "shop", "database")]
    v = lambda a, p: decide(a, p, known)[0]                     # noqa: E731
    ok(v(A("merge", "develop"), "shop") == "allow", "exact allow")
    ok(v(A("merge", "develop"), "docs") == "ask", "another project has no decision")
    ok(v(A("merge", "main"), "shop") == "deny" and v(A("merge", "main"), "docs") == "deny", "a * project deny covers every project")
    ok(v(A("push", "feature/cart"), "shop") == "allow", "a pattern beats *")
    ok(v(A("push", "main"), "shop") == "deny", "* deny for the rest of the project")
    ok(v(A("push", "main"), actions.UNKNOWN) == "ask", "an unknown project has no decision")
    ok(v(A("remote", "203.0.113.7"), "shop") == "allow", "the project's exact host beats the * ask")
    ok(v(A("remote", "198.51.100.9"), "shop") == "ask", "another host asks")
    ok(v(A("data-delete", "docker-volumes"), "docs") == "allow", "* allow")
    ok(v(A("data-delete", "database"), "shop") == "deny", "the project's deny beats the * allow")
    ok(v(A("data-delete", UNKNOWN), "docs") == "ask", "an unread target never rides on an allow")
    ok(decide(A("push", UNKNOWN), "shop", known)[0] == "deny", "an unread target still meets a * deny")
    both = [R("allow", "merge", "shop", "develop"), Rule("deny", "merge", "shop", "develop", "x")]
    ok(decide(A("merge", "develop"), "shop", both)[0] == "deny", "between equals deny wins")
    ok(rule_id("merge", "shop", "develop") == rule_id("merge", "shop", "develop") != rule_id("merge", "shop", "main"), "one key, one id")
    ok(RECORD.match("gate allow merge develop") and not RECORD.match("gate allow merge two words") and not RECORD.match("allow merge x"), "strict record text")
    print(f"gate selftest: {'ok' if not bad else str(bad) + ' failed'} (15)")
    return 1 if bad else 0


def main() -> None:
    a = sys.argv[1:]
    if a == ["hook"]:
        return hook()
    if a == ["slash"]:
        return slash()
    if a == ["selftest"]:
        sys.exit(selftest())
    if a in ([], ["list"]):
        return show()
    if a[0] in VERDICTS:
        return write(a[0], a[1:])
    if a[0] == "drop":
        return drop(a[1:])
    if a[0] == "test" and len(a) >= 2:
        cwd = a[a.index("--cwd") + 1] if "--cwd" in a and a.index("--cwd") + 1 < len(a) else os.getcwd()
        return test(a[1], cwd)
    sys.exit("usage: bin/genius gate list | test \"<command>\" [--cwd <folder>] | allow|deny|ask <kind> [<project>|*] [<target>|*] "
             "[-- <note>] | drop <kind> [<project>|*] [<target>|*]\n       kinds: " + ", ".join(KINDS))


if __name__ == "__main__":
    main()
