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
| `close` | the owner ends the day | writes the handoff; stops only what this session started |
| `open` | the owner starts a day or comes back | nothing: read-only |
| `me` | the owner asks what waits for them, or what an item is about | nothing until the owner answers |

With no mode named, choose by the owner's words. When they fit none, ask which of the three.

## Where the state comes from

Use only these. Never describe a state you did not read in this invocation.

- The attached projects: `bin/genius project list`. For each one, read-only: the branch, uncommitted work,
  local branches that are in no pull request, open pull requests with their checks and conflicts, failed runs.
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

1. **Collect.** Read the state from the sources above. Go through the whole visible session for three things that
   get lost: questions to the owner that nobody answered, things you promised and did not do, and every task the
   owner gave «for tomorrow» — keep the owner's own words for those.
2. **Bring the work to a safe stop.** A worker you started finishes its step and saves it where it survives the
   night: a commit on its branch, pushed when the project allows a push. Say where each one stopped.
3. **Free the computer.** Stop the stacks, servers and browsers that this session started. Leave everything else
   as it is and list what still runs.
4. **Write the handoff.** If `state/handoff.md` exists, first move it to `state/handoff-<its date>.md`. Write the
   new one from scratch:
   - a title with the date and the time; the owner's closing words, as said;
   - the four sections, grouped by project inside each; a project with problems first;
   - **On this computer:** what you stopped, and what still runs;
   - **In the owner's words:** things said today that sound like a standing rule, quoted exactly, each with the
     ready line `/know <the quote>`. Do not rephrase and do not add your own. Only the owner writes the base.
5. **Check it before you answer.** Every question to the owner is a full «Needs you» item, not a line somewhere
   in the text. Every «Done» has its proof. Nothing in the handoff depends on this session's memory.
6. **Answer** in a few lines: how many items wait for the owner, what runs overnight, where the handoff is.

Close changes nothing else: no merge, no new work, no answer given for the owner.

The shape of a handoff (a short one; a real one has more items):

```
# Handoff — Tue 2 Dec, written 21:40
The owner at 21:35: «stop for today, we go on tomorrow».

## Needs you
### Shop
1. https://github.com/acme/shop/pull/412 — «Cart keeps the items after login»
   Asked: merge it into develop? … (the full item, as above)
### Docs site
Nothing waits for you here.

## Done
### Shop
- Search page: merged, https://github.com/acme/shop/pull/409.
- Hotfix of the login error: deployed, version 1.8.3 answers on /health.

## Running
### Shop
- Price import: stopped at «14 products have no price». Branch `fix/price-import`, last commit pushed.
  To pick up: answer item 3 of Needs you, then start a worker on that branch.

## Next
### Docs site
- New start page: waits for the texts from the supplier, promised by Friday 5 Dec.
- For tomorrow, in the owner's words: «fix the order of products on the sale page, brands go in one block».

## On this computer
Stopped: the shop dev stack, one browser. Still runs: nothing started by this session.

## In the owner's words
- «a release goes out only after six in the evening»      → /know a release goes out only after six in the evening
```

Bad lines that must not be in a handoff, and why:

```
- Waiting for the owner's answer about the letter.   → a question as a line of text: it becomes a full Needs you item
- The fix is in the release.                         → no proof: give the pull request or the version
- Continue what we discussed about the cart.         → depends on this session's memory: say what exactly
```

## open — the start of a day

1. Read `state/handoff.md`. With no handoff, build the brief from the live state alone and say that there was none.
2. **Check every item against the live state.** A handoff is old the moment it is written. A pull request that
   merged overnight, a question the owner already answered, a run that finished: move or drop the item and say
   what changed. Never present an item whose subject is already done.
3. **Read what the night changed.** The handoff knows the evening; these it cannot know:

   | look at | with | what it tells you |
   |---|---|---|
   | what was due overnight (a release, a scheduled job, a nightly run named in the handoff) | the project's own check | did it happen, and did it pass |
   | the terminals of yesterday | `hc ls --all` | which still run, which ended, which were lost in a restart |
   | stacks and servers | `docker ps` | what still holds memory; what «Running» needs and is now down |
   | pull requests of «Needs you» and «Running» | their URLs | merged, closed, red, or in conflict since the evening |
   | the tool itself | `bin/genius check --no-network` | a reboot or an update that broke something |

4. Add what the live state shows and the handoff does not have.
5. Give the brief: the four sections, one line per item. The details stay in the handoff.
6. When «Needs you» is not empty, go on with `me`.

Open is read-only. If the state suggests an action, name it in its section and leave it.

What the night usually leaves, and how to say it:

```
Bad:   «Yesterday's worker is down. Do I continue its work?»          ← asked for every worker, every morning
Good:  «Running · Shop: the price-import worker was lost in the restart. Its last commit is pushed
        (fix/price-import, 21:30). It can go on from there as soon as item 2 of Needs you is answered.»

Bad:   «The page is ready for your review.»                           ← its server stopped at night
Good:  «Needs you · Shop: the new cart page waits for your look. Its server is down since the night;
        I start it when you get to this item.»

Bad:   «Release: see the handoff.»
Good:  «Done · Shop: the evening release went out at 21:43, version 1.8.3 answers on /health.»
       or
       «Needs you · Shop: the evening release failed at the type check at 21:50. Nothing was deployed;
        production is still 1.8.2. …» (the full item)
```

A worker that was interrupted is not a question by itself. If its work is saved and nothing blocks it, say where
it stopped under «Running». It becomes «Needs you» only when the owner must decide something before it goes on.

Before you give a review item in `me`, make sure its page answers: start its server first, then present the item.

## me — where the owner is needed

1. **Build the list** from three places: «Needs you» of the handoff (checked against the live state), questions
   in this session that nobody answered, and what the live state shows as waiting for the owner.
   A later message about something else does not close an earlier question. A question is closed only when
   the owner chose an option, declined it, or answered it directly. One item per subject: merge duplicates.
2. **Say how many there are, then give one** — the one you judge to matter most. Say that the order is your pick.
   Write it as a full «Needs you» item.
3. **When the owner answers, act on it,** say in one line what you did, and give the next one.
   «Later» is an answer: the item goes to «Next» with its date or condition.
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
