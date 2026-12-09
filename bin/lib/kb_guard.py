"""kb-guard — PreToolUse: no model writes the knowledge base or makes a gate decision. Only the owner does.

A model's tool call is denied when it would make the base, add or drop a record, make or drop a gate decision
(the Touch ID window must come only from the owner's own command), run the signing tool, or touch the folders of
the base and of its lock. Reading through `bin/genius know list | search | stats | drafts` and `bin/genius gate list | test`
stays open, and so does `bin/genius know propose`: an agent may file a draft (unsigned, outside the base, never served);
`know sign | reject | verify` are the owner's.

It reads the command the way a shell does (bin/lib/actions.py): only a word in a command position counts. The same
words inside a commit message, a quoted argument or a here-document are text and pass. A command whose syntax
cannot be read is judged on its raw text instead: the guard never lets what it cannot read slip through.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import actions  # noqa: E402
from kb import APP, DIR, LOCK  # noqa: E402

DIRS = [os.path.realpath(DIR), os.path.realpath(LOCK)]
# `propose` is the one write an agent may make: a draft outside the base, unsigned, never served. Signing, rejecting and
# re-stamping a record stay the owner's.
KNOW_WRITES = {"init", "add", "drop", "sign", "reject", "verify"}
GATE_WRITES = {"allow", "deny", "ask", "drop", "slash"}
OWNER = ("Only the owner writes the knowledge base and makes gate decisions: give them the exact `/know <text>`, "
         "`/gate …` or `! bin/genius …` to run. Do not try to get around it.")
RAW = [                                              # the fallback for a command the shell reader cannot parse
    (r"(genius['\"]?\s+know|know\.py['\"]?)\s+(init|add|drop|sign|reject|verify)\b", "writing the knowledge base"),
    (r"bin/genius['\"]?\s+init\b", "making the knowledge base"),
    (r"(genius['\"]?\s+gate|gate\.py['\"]?)\s+(allow|deny|ask|drop|slash)\b", "making a gate decision"),
    (r"know_slash\.py", "running the /know script"),
    (re.escape(APP) + r"/kb(-lock)?(/|['\"\s]|$)", "the folder of the knowledge base"),
    (r"\bkbkey\b(?!\.swift)", "the signing tool"),
    (r"managed-settings\.json", "the system settings of Claude Code"),
]


def inside(word: str) -> bool:
    """The word is a path in the folder of the base or of its lock."""
    if not re.match(r"^(~|/|\$HOME|\$\{HOME\})", word):
        return False
    path = os.path.realpath(os.path.expanduser(word.replace("${HOME}", "~").replace("$HOME", "~")))
    return any(path == d or path.startswith(d + os.sep) for d in DIRS)


def judge_words(words) -> str:
    name = os.path.basename(words[0])
    rest = words[1:]
    if name == "genius":
        if rest[:1] == ["init"]:
            return "making the knowledge base"
        if rest[:1] == ["know"] and rest[1:2] and rest[1] in KNOW_WRITES:
            return "writing the knowledge base"
        if rest[:1] == ["gate"] and rest[1:2] and rest[1] in GATE_WRITES:
            return "making a gate decision"
    if name == "kbkey":
        return "the signing tool"
    if re.fullmatch(r"python[\d.]*", name):
        for i, w in enumerate(rest):
            script = os.path.basename(w)
            nxt = rest[i + 1] if i + 1 < len(rest) else ""
            if script == "know_slash.py":
                return "running the /know script"
            if script == "know.py" and nxt in KNOW_WRITES:
                return "writing the knowledge base"
            if script == "gate.py" and nxt in GATE_WRITES:
                return "making a gate decision"
    for w in words:
        if inside(w):
            return "the folder of the knowledge base"
        if os.path.basename(w) == "managed-settings.json" and "ClaudeCode" in w:
            return "the system settings of Claude Code"
    return ""


def verdict(h):
    tool, ti = h.get("tool_name", ""), h.get("tool_input") or {}
    if tool == "Bash":
        command = ti.get("command") or ""
        try:
            commands = actions.argvs(command)
        except Exception:
            commands = None
        if commands is None:
            for rx, what in RAW:
                if re.search(rx, command):
                    return what
            return ""
        for words in commands:
            what = judge_words(words)
            if what:
                return what
    path = ti.get("file_path") or ti.get("notebook_path") or ""
    if path and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        real = os.path.realpath(os.path.expanduser(path))
        if any(real == d or real.startswith(d + os.sep) for d in DIRS):
            return "the folder of the knowledge base"
    return ""


def selftest() -> int:
    base = os.path.join(DIR, "manifest.json")
    cases = [
        # denied: the command is really run
        ('bin/genius know add "x"', True), ("bin/genius know drop abc", True), ("bin/genius know init", True),
        ("bin/genius init", True), ("cd /x && ./bin/genius init", True), ("sudo bin/genius gate allow push shop main", True),
        ("bin/genius gate drop push shop main", True), ('bash -c "bin/genius know add x"', True),
        ("bin/genius know sign abc123", True), ("bin/genius know reject abc123", True), ("bin/genius know verify abc123", True),
        ("python3 -I bin/lib/know.py sign abc123", True), ("python3 -I bin/lib/know.py verify abc123", True),
        ("/x/bin/genius know sign 'unclosed", True),
        ("python3 -I bin/lib/know.py add x", True), ("/usr/bin/python3 -I bin/lib/gate.py deny merge", True),
        ("python3 bin/lib/gate.py slash", True), ("python3 -I bin/lib/know_slash.py", True),
        (f'ls "{DIR}"', True), (f"cat '{base}'", True), ("ls ~/Library/Application\\ Support/" + APP + "/kb", True),
        (f'sqlite3 "{DIR}/knowledge.db" "select 1"', True), ("/x/kbkey sign k r", True),
        (f'echo $(cat "{base}")', True), ("bin/genius know add 'unclosed", True),
        # allowed: reading, and the same words as text
        ('bin/genius know propose "never merge on friday" --project shop --kind rule --source agent', False),
        ("bin/genius know drafts", False), ('python3 -I bin/lib/know.py propose "a rule of three words" --zone-wide', False),
        ('git commit -m "bin/genius know sign abc, bin/genius know verify abc"', False),
        ('bin/genius know search "x"', False), ("bin/genius know stats", False), ("bin/genius know list", False),
        ("bin/genius gate list", False), ('bin/genius gate test "git push origin main"', False),
        ('git commit -m "run bin/genius init, then bin/genius know add a rule"', False),
        ("git commit -F msg.txt", False), ('echo "the base is in ~/Library/Application Support/' + APP + '/kb"', False),
        ("cat <<EOF > notes.md\nbin/genius know add x\nbin/genius gate allow push\nEOF", False),
        ("grep -rn 'gate.py allow' docs/", False), ("python3 -I bin/lib/gate.py selftest", False),
        ("python3 -I bin/lib/know.py hook", False), ("swiftc -o /tmp/t bin/lib/kbkey.swift", False),
        ("bin/kb-lock status", False),
    ]
    bad = 0
    for command, denied in cases:
        got = bool(verdict({"tool_name": "Bash", "tool_input": {"command": command}}))
        if got != denied:
            bad += 1
            print(f"FAIL  {'should deny' if denied else 'should pass'}: {command!r}")
    for path, denied in ((base, True), (os.path.join(LOCK, "gate.py"), True), ("/tmp/x.md", False)):
        if bool(verdict({"tool_name": "Write", "tool_input": {"file_path": path}})) != denied:
            bad += 1
            print(f"FAIL  write to {path}")
    print(f"kb_guard selftest: {'ok' if not bad else str(bad) + ' failed'} ({len(cases) + 3})")
    return 1 if bad else 0


def main():
    if sys.argv[1:] == ["selftest"]:
        sys.exit(selftest())
    try:
        what = verdict(json.load(sys.stdin))
    except ValueError:
        return
    if what:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
              "permissionDecisionReason": f"{APP} kb-guard: {what}. {OWNER}"}}))


if __name__ == "__main__":
    main()
