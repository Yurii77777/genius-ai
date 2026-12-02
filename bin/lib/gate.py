"""gate — an important action runs only on the owner's signed decision, or on the operator's word at that moment.

The gate has no opinion of its own. bin/lib/actions.py names the action (its kind, its target, its project);
this script looks for the owner's decision about exactly that, and when there is none, it asks the operator.
A clean install has no decisions: every important action asks. Decisions grow as the owner gives them.

    /gate allow|deny|ask <kind> [<project>|*] [<target>|*] [-- <note>]     the owner, in Claude Code (Touch ID)
    bin/genius gate allow|deny|ask <kind> [<project>|*] [<target>|*]       the same, in a terminal
    bin/genius gate drop <kind> [<project>|*] [<target>|*]                 remove a decision (Touch ID)
    bin/genius gate list                                                   every decision
    bin/genius gate test "<command>" [--cwd <folder>]                      what the gate would say; runs nothing
    (hook)  PreToolUse, Bash   gate.py hook                                Claude Code: the coordinator and Claude workers
    gate.py check --cwd <folder> --command "<command>"                     any other program: exit 2 and the reason on stderr
    gate.py opencode-plugin                                                the plugin bin/fm-spawn.sh gives an OpenCode worker

In the coordinator's session an action without a decision asks the operator. A worker has nobody to ask: there the
same action is refused, and the worker is told to stop and report `needs-decision` to its supervisor.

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
import registry  # noqa: E402
from actions import KINDS, UNKNOWN, Action  # noqa: E402

VERDICTS = ("allow", "deny", "ask")
STRENGTH = {"deny": 2, "ask": 1, "allow": 0}
RECORD = re.compile(r"^gate (allow|deny|ask) ([a-z-]+) (\S+)$")
NONE = "-"                                          # an action that belongs to no project of this tool


@dataclass(frozen=True)
class Rule:
    verdict: str         # allow | deny | ask
    kind: str            # one of actions.KINDS
    project: str         # a project's name (data/projects.md), or "*"
    target: str          # exact, a pattern with *, or "*"
    id: str = ""
    note: str = ""

    def text(self) -> str:
        return f"gate {self.verdict} {self.kind} {self.target}"

    def line(self) -> str:
        return f"{self.verdict:<5} {self.kind:<14} project {self.project:<24} target {self.target}" + (f"   — {self.note}" if self.note else "")


def rule_id(kind: str, project: str, target: str) -> str:
    return hashlib.sha1(f"gate|{kind}|{project}|{target}".encode()).hexdigest()[:16]


def project_of(action: Action) -> str:
    """The project an action belongs to. An action that names a repo belongs to that repo's project; any other
    belongs to the project of the folder it runs in. NONE when no project fits: then no project's decision does."""
    if action.repo:
        return registry.by_repo(action.repo) or NONE
    return registry.project_of(action.cwd) or NONE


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
    where = f"project {project}" if project != NONE else "no project of this tool"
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
    if HERE != kb.LOCK and os.path.exists(os.path.join(kb.LOCK, "gate.py")):
        return                                                  # the root-owned copy answers (system hooks): never twice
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
    if in_worker():                                             # a prompt in a worker's terminal waits for nobody
        _, reason = check(command, cwd)
        reply("deny", reason)
        return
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


# ---------------------------------------------------------------- workers: nobody is there to ask

WORKER_STOP = ("You are a worker: nobody at this terminal can allow it, and you cannot ask the owner yourself. "
               "Do not look for another way to do the same thing. Stop this step and report it to your supervisor "
               "with one status line that starts with `needs-decision`, naming the action and its target; then wait.")


def in_worker() -> bool:
    """A worker started by bin/fm-spawn.sh (it exports the task's inbox)."""
    return bool(os.environ.get("FM_TASK_INBOX") or os.environ.get("FM_TASK_ID"))


def check(command: str, cwd: str) -> Tuple[int, str]:
    """For a program that has no ask: (0, "") when the command may run, (2, reason) when it may not.
    A deny is a deny; an «ask» with nobody to ask is a stop. The knowledge-base guard is asked too."""
    try:
        import kb_guard
        what = kb_guard.verdict({"tool_name": "Bash", "tool_input": {"command": command}})
        if what:
            return 2, f"{kb.APP} kb-guard: {what}. {kb_guard.OWNER}"
        judged = judge(command, cwd)
    except Exception as e:
        if any(rx.search(command) for rx, _ in actions.FALLBACK):
            return 2, f"{kb.APP} gate: the gate itself failed ({type(e).__name__}: {e}) on a command with an important action. {WORKER_STOP}"
        return 0, ""
    lines = []
    for a, p, v, r in judged:
        if v == "deny":
            lines.append(f"• {describe(a, p)} — refused by the owner's decision «{r.text()}»" + (f": {r.note}" if r.note else ""))
        elif v == "ask":
            lines.append(f"• {describe(a, p)} — " + ("the target could not be read for sure" if a.target == UNKNOWN
                                                     else "the owner decided: ask every time" if r else "the owner has no decision about this"))
    if not lines:
        return 0, ""
    return 2, f"{kb.APP} gate — this needs the owner:\n" + "\n".join(lines) + "\n" + WORKER_STOP


OPENCODE_PLUGIN = r'''// The gate and the knowledge-base guard for an OpenCode worker. Written by bin/fm-spawn.sh
// (bin/lib/gate.py opencode-plugin). Before every shell command it asks __GATE__ whether the command
// holds an important action; a refusal is thrown, which stops the command and shows the reason to the agent.
import { spawn } from "node:child_process";

const GATE = __GATE_JSON__;
const GATED = /\b(git\b[^|;&]*\bpush|gh\s+pr\s+merge|pulls\/\d+\/merge|ssh|scp|rsync|aws|kubectl|docker)\b/;

function ask(command, cwd) {
  return new Promise((done) => {
    let err = "";
    const child = spawn("/usr/bin/python3", ["-I", GATE, "check", "--cwd", cwd || process.cwd(), "--command", command],
      { stdio: ["ignore", "ignore", "pipe"] });
    child.stderr.on("data", (chunk) => { err += chunk.toString(); });
    child.on("error", () => done({ code: -1, err: "" }));
    child.on("close", (code) => done({ code: code ?? -1, err }));
  });
}

async function guard(command, cwd) {
  if (!command || typeof command !== "string") return;
  const answer = await ask(command, cwd);
  if (answer.code === 2) throw new Error(answer.err.trim() || "refused by the gate");
  if (answer.code !== 0 && GATED.test(command)) {      // the gate did not answer: an important action still does not run
    throw new Error("the gate could not be asked, and this command holds an important action. Stop and report it as needs-decision.");
  }
}

// OpenCode 1
export const GeniusGate = async ({ directory, worktree }) => ({
  "tool.execute.before": async (input, output) => {
    if (input?.tool !== "bash") return;
    await guard(output?.args?.command, worktree || directory);
  },
});

// OpenCode 2
export default {
  id: "genius.gate",
  server: GeniusGate,
  setup(ctx) {
    if (!ctx?.tool?.hook) return;
    ctx.tool.hook("execute.before", async (event) => {
      if (event?.tool !== "shell") return;
      await guard(event.input?.command, ctx?.location?.project?.directory);
    });
  },
};
'''


def authoritative() -> str:
    """The gate.py a worker must ask: the root-owned copy when the lock is installed, else this one."""
    locked = os.path.join(kb.LOCK, "gate.py")
    return locked if os.path.exists(locked) else os.path.realpath(__file__)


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
    names = registry.names()
    if project not in names and project != "*":
        sys.exit(f"⛔ no project «{project}». Projects: " + (", ".join(names) or "none") + ". For every project write *")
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
    if a == ["where"]:
        print(authoritative())
        return
    if a == ["opencode-plugin"]:
        sys.stdout.write(OPENCODE_PLUGIN.replace("__GATE_JSON__", json.dumps(authoritative())).replace("__GATE__", authoritative()))
        return
    if a[:1] == ["check"] and "--command" in a:
        command = a[a.index("--command") + 1] if a.index("--command") + 1 < len(a) else ""
        cwd = a[a.index("--cwd") + 1] if "--cwd" in a and a.index("--cwd") + 1 < len(a) else os.getcwd()
        code, reason = check(command, cwd)
        if reason:
            sys.stderr.write(reason + "\n")
        sys.exit(code)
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
