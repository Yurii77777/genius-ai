---
name: setup
description: >-
  Lead the owner through the first setup of this tool, or through one step of it again: the knowledge base,
  the voice, the name, the style, the projects. Use when the session start says the setup is not finished, when the owner
  asks how to start, set up, install or initialise, what this tool can do, or says «як почати», «налаштуй»,
  «ініціалізація», «що воно вміє», and when a setup step failed.
user-invocable: true
---

# setup

The setup is one command that asks questions in a terminal. You cannot run it: it needs the owner's answers,
their ears, and their finger. Your job is to lead: say what to run, say what will be asked, then check the result
and fix what failed.

Never run `bin/genius init`, `bin/genius voice`, or `bin/genius know init | add | drop` yourself. A hook refuses
the knowledge-base ones, and all of them need a person.

## What the tool can do today

Say this when the owner asks what it is. Do not add a capability that is not in this list.

| capability | how the owner uses it |
|---|---|
| A knowledge base only the owner can write | `/know <text>` + Touch ID; hooks bring the records to the agent by themselves |
| A gate on important actions (merge, push, release, remote, delete, cloud): the owner's signed decision, or the owner asked at that moment | `/gate allow\|deny\|ask …` + Touch ID |
| Projects: each one a clone that workers work on, so the owner's own folder is never touched | `bin/genius project add …` |
| A local voice: spoken replies, dictation with F5 | chosen at setup; `sound off` / `sound on` |
| A choice of the manner of the replies | `bin/genius style` |
| The day: handoff at night, brief in the morning, one question at a time | `/day close`, `/day open`, `/day me` |

## The first setup

1. Tell the owner the one command, and that it runs in a terminal, not in this chat:

   ```
   cd <this folder> && bin/genius init
   ```

2. Tell them the six steps in one line each, so nothing surprises them:
   - **Knowledge base** — asks nothing; makes an empty base and a key in the Mac's Secure Enclave.
   - **Voice** — shows what this Mac has and what the voice costs in disk and memory, then asks: voice or text
     only. With voice: four samples to hear, then dictation yes or no. Nothing is downloaded before a «yes».
   - **Avatar** — right after the voice: two looks of the voice's character (female: cyan or pink; male: blue or bright
     green). `bin/genius avatar` asks again.
   - **Name** — optional: the name the owner gives the assistant. An empty answer means no name; never suggest one.
   - **Style** — the manner of the replies: Claude Code's own, or one of the styles of this repo.
   - **Projects** — asks for the folder with their repos and which of them to add. Each one is cloned into
     `projects/`, so it takes a while for a big repo.
3. Wait until they say it is done. Then check, each with its own command:

   | check | command | good |
   |---|---|---|
   | the base exists | `bin/genius know stats` | `signature: none` (empty) or `ok` |
   | projects are added | `bin/genius project list` | their names and repos |
   | the voice, if they chose it | `voice/bin/doctor` | `Verdict: ready` |

4. Say what works now, in the owner's words, and the one thing to try first: write a rule with `/know`.
5. The hooks, the style and the voice load when a Claude Code session starts. Say that a new session is needed.

Bad:

```
Owner: how do I start?
You:   (runs bin/genius init)                     ← it asks questions; through an agent it only prints a refusal
```

Bad:

```
Owner: how do I start?
You:   Run bin/genius init.                       ← true, and useless: they do not know what it will ask or cost
```

Good:

```
Owner: how do I start?
You:   One command, in a terminal (not here, it asks you questions):
           cd ~/tools/genius-ai && bin/genius init
       It goes through six steps:
       1. Knowledge base — asks nothing, makes an empty one with your key.
       2. Voice — shows the cost first (about 2 GB of disk and 1.5 GB of memory for Ukrainian), then asks
          «voice or text only». You can say text only and turn the voice on later.
       3. Avatar — two colours of the face of the voice you chose.
       4. Name — if you want to give me one; you may skip it.
       5. Style — how I talk to you.
       6. Projects — the folder with your repos, and which to attach.
       Tell me when it is through, and I check that everything is in place.
```

## One step again

| the owner wants | they run |
|---|---|
| to turn the voice on, or change the voice | `bin/genius voice` (in a terminal) |
| another look of the avatar | `bin/genius avatar` (in a terminal), or keys 1–4 in its window |
| a name for the assistant, or another one | `bin/genius name` (in a terminal), or `bin/genius name <name>` / `bin/genius name none` |
| another style | `bin/genius style` (in a terminal), or `bin/genius style <name>` / `bin/genius style default` |
| more projects | `bin/genius project add <git url \| folder>` — this one you may run for them (skill `project-management`) |

## When a step failed

Read what the command printed. It names the fix. Give the owner that fix as one exact step, then check again.

| the line | what to tell the owner |
|---|---|
| `⛔ a base exists … left as it is` | Nothing is wrong: the base was made before. `bin/genius know stats` shows it |
| `⛔ Xcode Command Line Tools are missing` | Run `xcode-select --install`, wait for the Apple window to finish, then `bin/genius init` again |
| `⛔ the key was not made` | The key needs a Mac with Touch ID (Apple silicon, or Intel with a T2 chip). Without one the base cannot be made |
| `⛔ Not enough disk or memory` | The voice does not fit this Mac now. Everything else works. Free space, then `bin/genius voice` |
| `⛔ The install did not finish` | `voice/bin/doctor` shows which part is missing; then `bin/genius voice` again. Files already downloaded are kept |
| `/know` answers nothing | The hooks are not loaded: start a new Claude Code session in this folder |

Dictation with F5 needs macOS permissions that only the owner can grant. Lead them one permission at a time:

1. Run `voice/bin/doctor --dictation` and read the list: ✅ granted, ⛔ missing, ❔ not known yet.
2. Take the first line that is not ✅. Tell the owner what the permission is for, in plain words, and the fix
   the line gives.
3. After they act, run `voice/bin/doctor --dictation` again. Go on until every line is ✅.

Bad:

```
You: Grant Full Disk Access, Microphone, Accessibility and Automation in System Settings.   ← four at once, no «where»
```

Good:

```
You: One permission is missing: Microphone — so that F5 can hear you.
     Run this, and click «Allow» in the window that opens:
         voice/bin/dictate-test --ask
     Tell me when you did, and I check.
```

Never grant a permission for the owner, never add a rule to their settings, and never print a secret.
