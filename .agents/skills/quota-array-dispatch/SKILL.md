---
name: quota-array-dispatch
description: >-
  Which agent program and model take a task. Load before every spawn, relaunch on another profile, or promotion,
  when a provider runs out of limits or a worker's program misbehaves, when a worker's result does not match what
  the task needed, and when the owner asks which model does what.
user-invocable: false
metadata:
  internal: true
---

# quota-array-dispatch

You do not choose a model. You name the kind of work, and a script chooses from the owner's map.

```sh
bin/genius dispatch kinds                       # the kinds, and the chain of profiles behind each
bin/genius dispatch <task-id> <kind>            # choose for a task; prints the exact spawn flags
bin/genius dispatch off <name> -- <why>         # stop using a program, a provider or one model
bin/genius dispatch on <name>
```

The map is `config/crew-dispatch.json`. It is the owner's: each kind has a chain of profiles, best first. The script
takes the first one whose program is installed and which is not switched off, records it in
`data/<task-id>/dispatch-resolution.json`, and `bin/fm-spawn.sh` refuses to start the worker on anything else.

## The order

1. Write the brief (`bin/fm-brief.sh`).
2. Name the kind: read the task, then pick one word from `bin/genius dispatch kinds`.
3. Run `bin/genius dispatch <task-id> <kind>`.
4. Pass the printed flags to `bin/fm-spawn.sh` unchanged.

```
Bad:   (starts the worker with --harness claude --model opus, because the task «looks hard»)
       ← fm-spawn refuses: the flags do not match the recorded choice. And it was not your choice to make.

Good:  bin/genius dispatch cart-total-fix code
       ✅ cart-total-fix: code → opencode:ollama-cloud/deepseek-v4.1-flash
          spawn with:  --harness opencode --model ollama-cloud/deepseek-v4.1-flash
       bin/fm-spawn.sh cart-total-fix projects/shop --mode direct-PR --yolo off --harness opencode --model ollama-cloud/deepseek-v4.1-flash
```

## Naming the kind

This is the one judgment left to you. Take it from what the work needs, not from how important it feels.

| the work | think about | typical kind |
|---|---|---|
| a screen, a layout, a visual fix against a mock-up | it must be **seen**: a model that cannot see images builds «green by the numbers» and unlike the mock-up | the map's kind for UI |
| judging a picture, a screenshot, a rendered page | the same: it needs eyes | the map's kind for looking |
| reviewing somebody's code | the reviewer must not be of the same model family as the writer | the map's kind for review |
| reading, searching, comparing, a scout's report | cheap and wide | the map's kind for research |
| many similar edits, renames, collecting data | cheap and mechanical | the map's kind for bulk work |
| a feature, a bug fix, tests | — | the map's kind for code |

The kinds are the owner's own words: read them from `bin/genius dispatch kinds`, do not assume the names above.

```
Bad:   a new order screen from a mock-up → kind «code»      ← the cheap model cannot see the mock-up
Good:  the screen → the UI kind; its API and tests may go as a second task of kind «code»

Bad:   the writer was a Codex worker, the review goes to the first profile of «review», which is Codex too
Good:  bin/genius dispatch off codex -- the writer was codex   (for this choice)
       bin/genius dispatch <review-task> review                → the next profile, another family
       bin/genius dispatch on codex
```

When no kind fits, do not bend the nearest one. Ask the owner one question: which model takes this.

## When something runs out or misbehaves

Limits ran out, a program hangs at start, a model ignores what it is told: switch it off and choose again. Do not ask
the owner which model to use while the chain still has a profile.

```
Bad:   «Codex hit its limit. Which model should I use instead?»

Good:  bin/genius dispatch off codex -- limit until 18:00
       bin/genius dispatch <task-id> review
       skipped  codex: «codex» is switched off (limit until 18:00)
       ✅ <task-id>: review → opencode:ollama-cloud/kimi-k3.1-pro
       «Codex is out of limits until 18:00; reviews go to Kimi for now.»       ← one line to the owner
```

Switch it back on when the reason is gone. `bin/genius dispatch off` shows what is off; look at it at the start of
a day, so nothing stays off by accident.

```
⛔ nothing left in the chain of «ui»:
   claude:opus@medium: «claude» is switched off (5-hour limit)
→ this one is the owner's: «UI work has only Opus in your map and it is out of limits until 15:00.
   Wait, or name another model for this task?»
```

## Effort and cost

- Effort comes from the profile, else from `default_effort` in the map. Never raise it without the owner's own word.
- Count before you add: how many workers run on the expensive profiles right now (`bin/fm-crew-state.sh`).
  Twelve workers at a high effort empty a subscription in an evening.
- More rounds of review are more tokens. A review loop has the limit the owner set; after it, list what is left
  and move on.
- A worker that only waits — for CI, for the owner, for tomorrow — is released (skill `stuck-crewmate-recovery`).
  A parked worker on an expensive profile still holds its context.

## Another profile on the owner's word

When the owner names a model for one task in their own words, that wins: pass it with
`--dispatch-override "<the owner's words>"`. An override is never your own idea.

## Changing the map

The map is the owner's. Add a rule, a kind or a profile only when the owner says so, and keep every rule's `kind`
one short word. After a change, `bin/genius dispatch kinds` must list it, and a session start must stay silent
about `CREW_DISPATCH`.
