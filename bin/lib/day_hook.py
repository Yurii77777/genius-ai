"""UserPromptSubmit hook: the owner's first message of a new day opens the day (bin/lib/dayroll.py tick()).

Reads the hook's JSON on stdin, prints at most one JSON object on stdout:
{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "[day open] ..."}}
The coordinator shows that text in its first reply. The hook is silent, and exits 0, in every other case:
a worker or a sub-agent, a folder that is not this home, an empty prompt, a message of Firstmate itself, `/day ...`
(the skill opens the day), the same day, an older date, any error. Standard library only; no network, no model, no
subprocess; one small read of state/day/state.json and the config on the common path, so it stays far below 1 s.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

# What Firstmate and its watcher type into the coordinator's prompt. Claude Code strips U+2063, so the marker
# alone is not enough: the ASCII heads of every wire form of bin/fm-operational-input.sh stand here too.
NOT_THE_OWNER = ("FIRSTMATE_OP", "[fm-from-firstmate]", ": Firstmate ", "FIRSTMATE WATCHER WAKE", "TURN WOULD END BLIND",
                 "Run `bin/fm-session-start.sh`", "Supervisor escalate (", "<task-notification>", "[agents-watch]",
                 "[captain]", "[main]")
INVISIBLE = "⁣​﻿"
WORKER_ENV = ("GROK_AGENT", "GROK_HOOK_EVENT", "FM_TASK_ID", "FM_TASK_INBOX", "GENIUS_AGENT", "GENIUS_JUDGE")


def owner_message(prompt):
    """True when the prompt is something the owner typed (or dictated): not empty, not Firstmate's, not `/day`."""
    text = prompt.lstrip().lstrip(INVISIBLE).lstrip()
    if not text or prompt.lstrip().startswith("⁣"):
        return False
    if text.startswith(NOT_THE_OWNER):
        return False
    return not (text == "/day" or text.startswith(("/day ", "/day\n", "/day\t")))


def is_home(cwd, root):
    if not cwd:
        return False
    try:
        return os.path.realpath(cwd) == os.path.realpath(root)
    except OSError:
        return False


def deliver(result):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": "[day open] " + result["text"]}}, ensure_ascii=False))
    sys.stdout.flush()


def main():
    if any(os.environ.get(k) for k in WORKER_ENV):
        return
    h = json.load(sys.stdin)
    if not isinstance(h, dict) or h.get("agent_id") or not isinstance(h.get("prompt"), str):
        return
    import dayroll
    if not (is_home(h.get("cwd"), dayroll.ROOT) or is_home(os.environ.get("CLAUDE_PROJECT_DIR"), dayroll.ROOT)):
        return
    if owner_message(h["prompt"]):
        dayroll.tick(deliver)


if __name__ == "__main__":
    try:
        main()
    except BaseException:                           # a hook must never stop a prompt
        pass
    sys.exit(0)
