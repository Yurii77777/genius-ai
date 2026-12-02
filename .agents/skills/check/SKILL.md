---
name: check
description: >-
  Find out what on this computer the tool needs and does not have, or has and is broken, and get it fixed.
  Use when something that worked stopped working, after a reboot, a system update, a tool update or a move of
  the folder, when a hook or a command answers nothing, before work that needs a tool you have not used in this
  session, and when the owner says "check the setup", "why does it not work", "is everything installed",
  «перевір оточення», «чому не працює», «все встановлено».
user-invocable: true
---

# check

One command reads the whole state and changes nothing:

```
bin/genius check                 # everything
bin/genius check --no-network    # without the calls to GitHub
```

Every line is one fact. Read the mark first:

| mark | means | what you do |
|---|---|---|
| ✅ | fine | nothing; do not report it line by line |
| ⚠️ | works, but something is off | tell the owner when it touches the work at hand |
| ⛔ | a part does not work | tell the owner now, with the fix |

A line that is not ✅ carries its fix after «→». Use that fix. Do not invent another one.

## The order

1. **Run the command first.** Do not guess the cause from the symptom, and do not start by reading code.
2. **Take the ⛔ lines, then the ⚠️ lines that touch the task.** Leave the rest.
3. **Sort each fix: yours or the owner's.**
4. **After a fix, run the command again** and show that the line is ✅ now.

## Whose fix it is

| the fix | who does it |
|---|---|
| a command that only reads, or changes a file of this folder through `bin/genius …` | you |
| installing or updating a program (`brew install …`, `ollama pull …`, an update of an agent program) | the owner says «yes» first; then you run it |
| anything with `sudo`, a password, a login in a browser, Touch ID, a macOS permission | the owner, in a terminal. Give the exact command |
| `bin/genius init`, `bin/genius voice`, `sudo bin/kb-lock install` | the owner, in a terminal |

Never install or update a program the owner did not approve in this session. Never answer a login or a
permission window for them.

## Reading the lines

**Knowledge base**

```
⛔ there is no base yet
     → run in a terminal: bin/genius init
⛔ the signature of the list does not verify: no record is served
⚠️ the root-owned copy of the checks is older than this folder's code
     → run in a terminal: sudo bin/kb-lock install
⚠️ search works on exact words only: the model bge-m3 is not downloaded
     → ollama pull bge-m3 && bin/genius know reembed
```

A broken signature is serious: the agent gets no rule of the owner at all. Say exactly that, not «a warning».
«Exact words only» is not a failure: the base works, it only finds less.

**Hooks**

```
✅ registered, and every script is in place (they load when a Claude Code session starts)
```

When this line is ✅ and a hook still does nothing, the session is older than the hook: hooks load once, at the
start. The fix is a new session, not a change in the files.

```
Bad:   «The /know hook is broken, I look into the script.»
Good:  «The hooks are in place. This session started before they were added, so it never loaded them.
        Start a new Claude Code session in this folder and /know will answer.»
```

**Projects**

```
⛔ shop: the folder is missing (~/code/shop)
     → attach it again from its new place, or detach it: bin/genius project remove shop
⚠️ shop-admin: the active gh account cannot read acme/shop-admin; the account «jane-work» can
     → for work in this project: gh auth switch --user jane-work
⛔ docs-site: no signed-in gh account can read acme/docs-site
     → sign in with the account that owns it, in a terminal: gh auth login
```

The second line is the common one when the owner has a personal and a work account: a «not found» from GitHub
is then an account question, not a missing repo.

```
Bad:   «The repository acme/shop-admin does not exist or was deleted.»
Good:  «GitHub hides acme/shop-admin from the account that is active now. Your account «jane-work» can read it.
        Before work there: gh auth switch --user jane-work.»
```

A missing folder: ask where the project is now. Never detach it yourself.

**Tools, Herdr, Agents**

```
⛔ gh is not signed in                          → run in a terminal: gh auth login
⚠️ gh did not answer in time: the network, not the login, may be the cause
⚠️ herdr-app 0.1.18, hc 0.1.22: the window does not answer   → open Herdr; herdr-app status says what is wrong
✅ claude 2.1.3; codex codex-cli 0.17; opencode 1.19.6
```

A timeout is not a failed login. Check the network before you send the owner to sign in again.

The Agents line shows versions on purpose. When an agent program behaves differently than yesterday, compare its
version with the one it had when it worked. An update can change behaviour without any error.

```
Bad:   «The worker ignores the model I gave it. I try another prompt.»
Good:  «opencode was 1.19.6 yesterday and is 2.4.1 today. The behaviour changed with the update.
        Do you want it back on 1.19.6?»   ← a downgrade is an install: the owner's «yes» first
```

**Voice**

```
⛔ on, but not ready (install-possible)        → voice/bin/doctor shows what is missing; then bin/genius voice
⚠️ on, but the sound of this Mac is muted      → turn the sound on
⚠️ F5: Microphone: denied                       → (the line gives the exact step)
```

F5 permissions: one at a time, as the `setup` skill shows.

## How to tell the owner

One problem, its consequence in plain words, the fix. Not the list of everything you checked.

```
Bad:   «Knowledge base ok, hooks ok, setup ok, projects: 3 ok 1 warning, tools ok, Herdr ok, agents ok, voice off.»

Good:  «One thing is off: your active GitHub account cannot read acme/shop-admin, so I cannot see its
        pull requests. Your account «jane-work» can. Run: gh auth switch --user jane-work»

Good, when all is fine:  «Everything is in place.»
```

## After a reboot, an update, or a move of the folder

Run the check before anything else. These are the times when something quietly stops:

- a reboot ends the F5 listener and local servers; a new Claude Code session in this folder starts F5 again;
- a system or tool update can reset a macOS permission or change how a program behaves;
- a moved folder keeps its code, but macOS permissions are tied to the old path, and the root-owned lock still
  points to it: the owner runs `sudo bin/kb-lock install` from the new place.
