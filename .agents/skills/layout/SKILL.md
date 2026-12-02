---
name: layout
description: >-
  Where this tool keeps its code, the owner's settings, its state and the knowledge base, and which of them an
  agent may touch. Use before you look for, read, or change any file of the tool itself, and when the owner
  asks "where is", "where does it store", «де лежить», «де зберігається».
user-invocable: true
---

# layout

Two kinds of files live here. Product files are the same for everybody and are in git. Personal files belong
to this owner on this computer and are never in git.

Before you write a file of the tool, find its row. If the last column says «no», do not write it.

## Product — in git

| path | what | may an agent change it |
|---|---|---|
| `bin/genius` | the one entry command | only as a task on the tool itself |
| `bin/lib/` | the scripts behind it | only as a task on the tool itself |
| `bin/kb-lock` | puts the knowledge-base checks under root | no: it is run by the owner with sudo |
| `.claude/settings.json` | the hooks of this folder | only as a task on the tool itself |
| `.claude/skills/` | the skills | only as a task on the tool itself |
| `.claude/output-styles/` | the styles the owner can choose | only as a task on the tool itself |
| `.claude/commands/` | the `/know` and `/gate` commands | only as a task on the tool itself |
| `voice/bin`, `voice/lib`, `voice/sounds`, `voice/*.json`, `voice/requirements.*` | the voice | only as a task on the tool itself |
| `README.md` | how to set up and use | only as a task on the tool itself |

A product file never holds a name, a login, a host, a path of this owner, or a fact about their projects.

## Personal — never in git

| path | what | who writes it | may an agent change it |
|---|---|---|---|
| `genius.config.json` | attached projects; language, gender, voice | `bin/genius project …`, `bin/genius voice` | through those commands only, never by hand |
| `.claude/settings.local.json` | the chosen style; the owner's own permissions | `bin/genius style`, the owner | style: through the command; permissions: no |
| `state/handoff.md`, `state/handoff-<date>.md` | the handoffs | the `day` skill | yes, by that skill |
| `state/know-seen/` | which records each session already got | the knowledge hooks | no |
| `state/ollama.log` | the log of the local embedding server | the knowledge scripts | no |
| `voice/.venv`, `voice/models`, `voice/tools`, `voice/build`, `voice/run` | the installed voice | `voice/bin/install`, the voice itself | no |

## Outside the folder

| path | what | may an agent touch it |
|---|---|---|
| `~/Library/Application Support/genius-ai-pro/kb` | the knowledge base: records, the key, the signed list | **no. Not read, not listed, not written.** A hook refuses shell commands and writes there |
| `/Library/Application Support/genius-ai-pro/kb-lock` | the root-owned copy of the checks, when the lock is installed | **no** |
| `~/.config/herdr-app` | Herdr's own home | no: use `herdr-app` and `hc` |
| the folders of the attached projects | the owner's repos | by the rules of the task you were given there |

To see whether all of this is in place and works, run `bin/genius check` (skill `check`).

To read the knowledge base, use `bin/genius know list | search "<words>" | stats`. They show only what the owner
signed.

## Examples

Bad:

```
Owner: where are my rules stored?
You:   (runs ls "~/Library/Application Support/genius-ai-pro/kb")        ← refused by the hook, and rightly
```

Good:

```
Owner: where are my rules stored?
You:   In ~/Library/Application Support/genius-ai-pro/kb, outside this folder, so git never sees them.
       I cannot open that folder. I can show the records: (runs bin/genius know list)
```

Bad:

```
You: (edits genius.config.json by hand to add a project)                 ← the script would have checked the path
```

Good:

```
You: (runs bin/genius project add ~/code/shop)
```

Bad — a personal fact in a product file:

```
# in bin/lib/projects.py
DEFAULT = "~/code/shop"            ← a path of this owner, in a file that goes to everybody
```

Good: the path is in `genius.config.json`, written by the command.

When a file you need is in none of the tables, say so and ask before you create it. Do not invent a new place.
