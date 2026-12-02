"""kb-guard — PreToolUse: no model writes the knowledge base. Only the owner does (`/know`, or `!` in the prompt).

A model's tool call is denied when it would make, add, drop records (the Touch ID window must come only
from the owner's own command), run the signing tool, or touch the folders of the base and of its lock.
Reading through `bin/genius know list | search | stats` stays open.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from kb import APP, DIR, LOCK  # noqa: E402

DIRS = [DIR, LOCK]
BASH = [
    (r"(genius['\"]?\s+know|know\.py['\"]?)\s+(init|add|drop)\b", "writing the knowledge base"),
    (r"bin/genius['\"]?\s+init\b", "making the knowledge base"),
    (r"(genius['\"]?\s+gate|gate\.py['\"]?)\s+(allow|deny|ask|drop)\b", "making a gate decision"),
    (r"python3?\s+(-\w+\s+)*\S*gate\.py['\"]?\s+slash\b", "running the /gate script"),
    (r"python3?\s+(-\w+\s+)*\S*know_slash\.py", "running the /know script"),
    (re.escape(APP) + r"/kb(-lock)?(/|['\"\s]|$)", "the folder of the knowledge base"),
    (r"\bkbkey\b(?!\.swift)", "the signing tool"),
    (r"managed-settings\.json", "the system settings of Claude Code"),
]


def verdict(h):
    tool, ti = h.get("tool_name", ""), h.get("tool_input") or {}
    if tool == "Bash":
        for rx, what in BASH:
            if re.search(rx, ti.get("command") or ""):
                return what
    path = ti.get("file_path") or ti.get("notebook_path") or ""
    if path and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        real = os.path.realpath(os.path.expanduser(path))
        if any(real == d or real.startswith(d + os.sep) for d in DIRS):
            return "the folder of the knowledge base"
    return ""


def main():
    try:
        what = verdict(json.load(sys.stdin))
    except ValueError:
        return
    if what:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
              "permissionDecisionReason": f"{APP} kb-guard: {what}. Only the owner writes the knowledge base: "
              "give them the exact `/know <text>` or `! bin/genius know drop <id>` to run. Do not try to get around it."}}))


if __name__ == "__main__":
    main()
