---
name: day
description: >-
  Close the day with a handoff, open the next one from it, and walk the owner through what waits for them.
  Use when the owner invokes /day (close, open, me), ends the day ("stop for today", "continue tomorrow",
  "save the progress", «зупиняємося», «на завтра», «завтра продовжимо»), starts one ("where did I leave off",
  "morning brief", «на чому зупинились», «що далі»), or asks where they are needed ("what waits for me",
  "what is this about", «що мене чекає», «де я потрібен», «про що це»).
user-invocable: true
---

# day

One person leads many streams of work and cannot hold them in the head.
This skill moves the state out of the head: into a handoff at night, back from it in the morning, and into
one clear question at a time in between.

| mode | when | changes anything? |
|---|---|---|
| `close` | the owner ends the day | `bin/genius day close` writes the day's record and the handoff; you stop only what this session started |
| `open` | the owner starts a day or comes back | nothing but the day's marker: `bin/genius day open` |
| `me` | the owner asks what waits for them, or what an item is about | nothing until the owner answers |

With no mode named, choose by the owner's words. When they fit none, ask which of the three.

## Who writes what

`bin/lib/dayroll.py` (`bin/genius day close | open | status`) owns the day: when it starts, its record, the handoff and the morning brief.
It reads records only: the focus, the done records, the operations, the fleet snapshot.
Its header owns the rollover, the settings and the files.
A hook (`bin/lib/day_hook.py`) opens a new day on the owner's first message and adds the brief to your context as `[day open] ...`.
If nobody closed the day, the hook closes it first, as «closed automatically».
Your part is the owner's words and the owner's answer, never a summary from your memory.

## Where the state comes from

Use only these. Never describe a state you did not read in this invocation.

- The projects: `bin/genius project list`. For each one, read-only, in its clone `projects/<name>`: the branch, uncommitted work,
  local branches that are in no pull request, open pull requests with their checks and conflicts, failed runs.
- The workers and what they hold: `bin/fm-bearings-snapshot.sh --json`. It is the one reader of the workers' state:
  what needs the owner, what landed, what is under way, what is queued and why. Do not rebuild that from terminals.
- The history of this session that you can see: what was asked, done, promised, and left unanswered.
- The handoff: `state/handoff.md`. Older ones: `state/handoff-<YYYY-MM-DD>.md`.
- The owner's knowledge base. The hooks bring its records by themselves; `bin/genius know search "<words>"` asks it.

After a context compaction part of the session is not visible. Say so, and report only what you can support.

## The four sections

Every handoff and every brief has exactly these four sections, in this order.
A section with nothing in it keeps its heading and one sentence that says so. Never drop a section.

1. **Needs you** — only what the owner's own act moves: a decision, a review, a merge, a key or a login, a click.
2. **Done** — what is finished, each with its proof (a merged pull request, a deployed version), not a claim.
3. **Running** — work that goes on by itself or was put on hold: where it stopped and how to pick it up.
4. **Next** — queued work, and work that waits for a date or for another task, each with its reason.

The line between «Needs you» and the rest is strict. Work in progress, a queued task, a finished task, and a wait
for somebody else are never in «Needs you». If the owner can do nothing about it now, it is not there.

It is a complete picture of now, never a list of changes since the last one.

## A «Needs you» item explains itself

The owner reads it between other work, with no context. Write each item so that it can be answered at once:

- **Where:** the project, and the thing in plain words. A pull request is its full URL; a ticket is its key with
  its title. Never a bare number, an internal id or a letter («A or B?») without what it stands for.
- **What is asked:** one question.
- **Why it waits for you:** what stands still until the answer.
- **Options:** two or three, each with what happens next.
- **I recommend:** one of them, and why.

If you cannot fill «Why it waits for you», the item is not the owner's: decide it or move it to another section.

Bad — the owner has to ask «what is this about?»:

```
1. Shop, welcome letter: A, B or C?
2. #412 waits for your word.
3. The import agent is paused, it waits for you.
```

Good — the same three, each can be answered at once:

```
1. Shop · the welcome letter for a new buyer
   Asked: which first line do we send?
   Why it waits for you: it is wording that buyers read; the letter is ready and is not sent until you choose.
   Options:
     A — «Thank you for your first order» + the order number. Short, neutral.
     B — the same + a 5 % code for the next order. Costs margin on the second order.
     C — no letter until the parcel is sent. One letter less; the buyer hears nothing for a day.
   I recommend A: it promises nothing we have not decided yet.

2. Shop · https://github.com/acme/shop/pull/412 — «Cart keeps the items after login»
   Asked: merge it into develop?
   Why it waits for you: a merge is your word. Checks are green, the review is done, nothing is being changed.
   Options: merge — it goes out with tonight's release · wait — it stays open, nothing breaks.
   I recommend merge: it fixes the cart bug two buyers reported.

3. Shop · the price import from the supplier's file
   Asked: 14 products in the file have no price. Skip them or stop the import?
   Why it waits for you: the worker stopped at this choice; 230 other products are not updated until it goes on.
   Options: skip — 230 are updated now, the 14 keep the old price · stop — nothing changes until the supplier sends a new file.
   I recommend skip: the old price is still valid for the 14.
```

Not «Needs you» at all — each belongs to another section:

```
- CI runs on pull request 415.            → Running: the owner can do nothing about it now
- The supplier promised the file by Friday. → Next: it waits for somebody else, with the date
- The search page is done and merged.      → Done, with the pull request URL
```

## close — the end of the day

1. **Bring the work to a safe stop.** A worker you started finishes its step and saves it where it survives the
   night: a commit on its branch, pushed when the project allows a push. Note where each one stopped.
2. **Free the computer.** Stop the stacks, servers and browsers that this session started. Leave everything else
   as it is and list what still runs.
3. **Write the day.** Run `bin/genius day close --words "<the owner's closing words, as said>"`.
   Put into the words every task the owner gave «for tomorrow», quoted. The script does the rest:
   it moves an old `state/handoff.md` to `state/handoff-<its date>.md`, writes the new one with the four sections,
   and writes the record of the day to `state/day/<date>.json`.
   Every line of it has its source; a line with no source is not written.
4. **Answer** in a few lines: how many items wait for the owner, what runs overnight, where the handoff is.
   A question to the owner that nobody answered is an operation (`bin/genius ops add ... --ask`), not a line of text.
   Things said today that sound like a standing rule go to the owner as the ready line `/know <the quote>`; only the owner writes the base.

Close changes nothing else: no merge, no new work, no answer given for the owner.
It does not clear the focus: the panel at night is not empty. The next morning does that.

The shape of a handoff (the script writes it; a short one):

```
# Handoff - 2026-12-03 (2026-12-03T21:40:02+02:00)

> the owner at 21:35: «stop for today, we go on tomorrow»

## Needs you
- shop: Cart keeps the items after login - https://github.com/acme/shop/pull/412

## Done
- shop hotfix of the login error deployed - state/done-2026-12-03.jsonl

## Running
- docs: NP sync - state/ship-1.status

## Next
- LW NP-PR - state/focus.json

```

An empty section keeps its heading and one sentence: «Nothing here.»
The detail of a «Needs you» item (what is asked, why it waits, the options, your recommendation) is in the next section; give it when you walk the owner through the list.

Bad lines that must not be in a handoff, and why:

```
- Waiting for the owner's answer about the letter.   → a question as a line of text: it becomes an operation with --ask
- The fix is in the release.                         → no proof: give the pull request or the version
- Continue what we discussed about the cart.         → depends on this session's memory: say what exactly
```

## open — the start of a day

1. The owner's first message of a new day already opened it: the hook put `[day open] ...` into your context.
   Without it (the owner typed `/day open`, or the hook did not run), run `bin/genius day open`; it prints the same text.
   It prints nothing new when today is open already: then read `state/handoff.md` and the live state.
2. **Check every item against the live state.** A brief is old the moment it is written. A pull request that
   merged overnight, a question the owner already answered, a run that finished: move or drop the item and say
   what changed. Never present an item whose subject is already done.
3. **Read what the night changed.** Load `session-start-recovery`: its section «What the night changed» lists what to
   look at and how to say it.
4. Give the brief: who closed yesterday, what is done, what is not finished (each with its link), what waited for the owner.
   Then ask once: «what is today about?». Ask it also when the owner closed the day by hand: the frame is set every morning.
5. **The owner's answer sets the day.** Up to three priorities: `bin/genius focus "<one>" "<two>"`.
   The projects the day is about: `bin/genius focus frame <project> ... [--note "<why>"]`, for example a holiday in one project.
   The panel folds the waits of the other projects into one line «out of focus · N» (a click opens it); nothing is lost and
   the red stays on the list. The owner said nothing: leave the focus empty.
   «As it was»: set the same priorities again from the brief.
6. When «Needs you» is not empty, go on with `me`.

Open writes only the day's marker and, at the owner's answer, the focus.
If the state suggests an action, name it in its section and leave it.

## me — where the owner is needed

1. **Build the list** from three places: «Needs you» of the handoff (checked against the live state), questions
   in this session that nobody answered, and what the live state shows as waiting for the owner.
   A later message about something else does not close an earlier question. A question is closed only when
   the owner chose an option, declined it, or answered it directly. One item per subject: merge duplicates.
2. **Say how many there are, then give one** — the one you judge to matter most. Say that the order is your pick.
   Write it as a full «Needs you» item.
3. **When the owner answers, act on it,** say in one line what you did, and give the next one.
   «Later» is an answer: the item goes to «Next» with its date or condition.
   «Until Monday» is a command, not a note: run `bin/genius waits later <id|key> <when>` (for example `SHOP-123 пн`;
   `<when>`: a weekday, «завтра», or YYYY-MM-DD). The wait leaves the panel's «Waits for you» until that date, shows as
   the grey line «deferred · N», and comes back in the brief of that morning (`day open`). `bin/genius waits` lists them.
   A key that names two waits is refused: ask which one.
4. Go on, one at a time, until the list is empty. Then say so in one sentence.

When the owner asks «what is this about» of one item, give that item again as a full «Needs you» item.
Do not repeat the same words louder: they did not work the first time.

How a walk goes:

```
You:   Three things wait for you. I start with the one I judge most urgent: tonight's release depends on it.
       Shop · https://github.com/acme/shop/pull/412 — «Cart keeps the items after login»
       Asked: merge it into develop? … (the full item)
Owner: merge
You:   Merged: https://github.com/acme/shop/pull/412. Two left.
       Shop · the price import from the supplier's file
       Asked: 14 products in the file have no price. Skip them or stop the import? … (the full item)
Owner: later, I will ask the supplier
You:   Moved to Next: it waits for the supplier's answer. One left.
       Shop · the welcome letter for a new buyer … (the full item)
Owner: A
You:   Letter A is on. Nothing else waits for you. The release check runs by itself.
```

An earlier question stays open until it is answered:

```
You:   … merge pull request 412?
Owner: by the way, why is the search slow on the phone?          ← about something else
You:   (answers about the search)
       Pull request 412 still waits for your word: merge it into develop?   ← the first question is not closed
```

When nothing waits for the owner, say exactly that in one sentence, and name what runs by itself.
