"""UserPromptSubmit hook: every message of the owner brings the day's focus and what waits for him along, so neither is
a dead list. Waits: the list of the panel's «Waits for you» (captain holds, PRs ready for a merge), each answered in
the reply that settles it (bin/fm-captain-hold.sh answer), not left to rot.

The owner's word of 2026-12-08: «кожен мій запит повинен перевіряти фокус дня». With each owner message (the filters
of bin/lib/day_hook.py: not a worker, not Firstmate's own input, only this home) the coordinator gets the open
priorities and the rule: when this request finishes or moves a priority, replace it with its next step
(`bin/genius focus set <n> "<next step>"`), or mark it done / drop it, in the same reply. Nothing is printed when
there is no focus. What the day's feed got since the owner's last update ([news]) comes first, with the rule to open
the reply with it; then state/owner-seen.json {at} is stamped: an update delivered is an update seen, so the
avatar's amber clears. (bin/lib/nudge.py stamps it too when the avatar says the summary after the owner's return.) Standard library only, no network;
it never stops a prompt.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)


def text(focus, waits=()):
    items = focus.get("items") or []
    out = []
    if items:
        lines = [f"{n}. {'✅ ' if i.get('done') else ''}{i.get('text', '')}" for n, i in enumerate(items, 1)]
        stale = " (вчорашній: спитай, що на сьогодні)" if focus.get("stale") else ""
        out.append("[focus] Фокус дня" + stale + ":\n" + "\n".join(lines) + "\n"
                   "Правило власника: якщо цей запит закриває чи просуває пункт — у цій же відповіді заміни його наступним "
                   "кроком (bin/genius focus set <n> \"<наступний крок>\"), або bin/genius focus done|drop <n>. "
                   "Новий пріоритет від власника — додай його. Скажи одним рядком, що змінила у фокусі.")
    if waits:
        lines = [f"- {w.get('id')} ({w.get('since', '')[:10]}{', ' + w['tag'] if w.get('tag') else ''}): {w.get('text', '')}"
                 for w in waits]
        out.append("[waits] Чекає на власника:\n" + "\n".join(lines) + "\n"
                   "Правило власника: список живий. Якщо цей запит відповідає на очікування чи робить його зайвим — у цій же "
                   "відповіді запиши його слова: bin/fm-captain-hold.sh answer <id> --decision-file <файл з його словами> "
                   "(--release, коли робота має йти далі). Нове рішення, якого чекаєш від нього, — постав на hold. "
                   "Скажи одним рядком, що закрила.")
    return "\n\n".join(out)


def main():
    import day_hook
    if any(os.environ.get(k) for k in day_hook.WORKER_ENV):
        return
    h = json.load(sys.stdin)
    if not isinstance(h, dict) or h.get("agent_id") or not isinstance(h.get("prompt"), str):
        return
    import panel
    root = panel.ROOT
    if not (day_hook.is_home(h.get("cwd"), root) or day_hook.is_home(os.environ.get("CLAUDE_PROJECT_DIR"), root)):
        return
    if not day_hook.owner_message(h["prompt"]):
        return
    waits = []
    try:
        c = panel.config()
        waits = panel.waiting(panel.fleet([]), c.get("tags") if isinstance(c.get("tags"), dict) else {})
    except Exception:
        pass
    t = text(panel.focus_read(), waits)
    news = ""
    try:                                                # what came since the owner last got an update: he gets it first
        from datetime import datetime, timezone
        c = panel.config()
        tags = c.get("tags") if isinstance(c.get("tags"), dict) else {}
        fresh = [r for r in panel.feed(panel.fleet([]), tags) if not r.get("seen") and r.get("kind") in ("you", "wait", "event", "me")]
        if fresh:
            lines = [f"- {(r.get('at') or '')[11:16]} UTC {r.get('tag') or r.get('project') or ''}: {r.get('text', '')}"
                     + (f" ({r['url']})" if r.get("url") else "") for r in fresh[:12]]
            news = ("[news] Нове з часу останнього апдейту власнику (стрічка дня, новіше зверху):\n" + "\n".join(lines) + "\n"
                    "Правило власника: почни відповідь з цього апдейту — коротко, що з цього потребує його, а потім відповідай "
                    "на запит. Після цього воно вважається побаченим.")
        panel._write_json(os.path.join(root, "state", "owner-seen.json"),
                          {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    except Exception:
        pass
    t = "\n\n".join(x for x in (news, t) if x)
    if t:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": t}},
                         ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        pass
    sys.exit(0)
