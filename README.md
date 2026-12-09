# genius-ai

A knowledge base for your coding agents that only you can write, with an optional local voice.

You state a rule once. A hook finds it and gives it to the agent at the moment it matters.
An agent can read the base. It cannot add, change or remove a record: every record carries your signature,
made with Touch ID (or your Mac password) by a key in the Secure Enclave of your Mac.

macOS only.

## What it does

- [Knowledge base](#use): rules and decisions that only you can write (Touch ID or your Mac password); hooks give them to an agent when they matter.
- [Setup and check](#set-up): `bin/genius init` asks the questions once; `bin/genius check` shows what works and what does not.
- [Projects](#your-projects): the repos you attach; workers work on clones, never in your own folder.
- [Model map](#which-model-takes-which-work): a chain of agent programs and models per kind of work, with an off switch.
- [Workers](#workers): agents started by the coordinator, each in its own worktree, each reporting back.
- [Important actions](#important-actions): a merge, a push, a release or a delete runs only on your signed decision, or when you say yes.
- [Panel in Herdr](#the-panel-in-herdr): your focus, what waits for you, who works, the heavy queue, session tickets, work done today.
- [Day](#the-day-and-the-focus): `day close` and `day open` hand the work over from one day to the next.
- [Heavy queue and load guard](#heavy-queue-and-load-guard): heavy runs take turns; local model work and quiet windows come first.
- [Data guard](#data-guard): no command wipes Docker volumes or a protected database.
- [Voice](#voice): spoken replies and F5 dictation, all on your Mac.

## Where the worker machinery comes from

The scripts that start, watch, steer and land worker agents (`bin/fm-*`, `bin/backends/`, the skills and documents
they name, and their tests) come from [firstmate](https://github.com/kunchenguid/firstmate) by Kun Chen, taken at
commit `d2859c40` under the MIT licence. Its licence text is in `LICENSES/firstmate-MIT.txt`. From that commit on
the code is maintained here and does not follow firstmate's later changes.

## What you need

| what | why | how |
|---|---|---|
| A Mac with a Secure Enclave (Apple silicon, or Intel with a T2 chip); you confirm with Touch ID or your Mac password | your key lives in the Secure Enclave | — |
| Xcode Command Line Tools | builds the small signing tool once | `xcode-select --install` |
| Claude Code | runs the hooks | — |
| Ollama with `bge-m3` (optional) | search by meaning, not only by exact words | `brew install ollama && ollama pull bge-m3` |

## Set up

```sh
git clone <this repo> genius-ai
cd genius-ai
bin/genius init
```

Run `init` in a terminal: it asks questions. It goes through five steps, and each can be done again later:

| step | what it asks | again later |
|---|---|---|
| Knowledge base | nothing: it makes a new, empty base and a new key. It never replaces a base that exists | — |
| Voice | voice or text only; the language and the voice, female or male; dictation with F5 | `bin/genius voice` |
| Name | a name for the assistant, if you want one (empty answer: no name) | `bin/genius name` |
| Style | the manner of the replies: Claude Code's own, or a style of this repo | `bin/genius style` |
| Projects | the folder where your repos are, and which of them to attach | `bin/genius project …` |

Then start Claude Code in this folder. The hooks load when a session starts.

## Your projects

The tool knows only the projects you add. After a clone the list is empty.

```sh
bin/genius project list                         # the projects and their repos
bin/genius project add ~/code/my-app            # add one: by its folder…
bin/genius project add git@github.com:me/my-app.git --name my-app     # …or by its git URL
```

Adding a project clones its repo into `projects/<name>` and writes one line into `data/projects.md`. Workers work on
that clone and on worktrees made from it. Your own working folder is never touched: given a folder, the tool only
reads the repo's remote from it.

A project is told by its repo, not by a folder. A session in the clone, in a worker's worktree, or in your own
working copy of the same repo all belong to the same project, for the knowledge base and for the gate.

Each line of `data/projects.md` also says how the project delivers: `direct-PR` (a worker pushes its branch and opens
a pull request; the default) or `local-only` (no remote, a local merge). The skill `project-management` covers the
line's other options and how to remove a project.

A record of the knowledge base can belong to one project:

```
/know my-app: tests run single-threaded
```

In a session of that project, its records come first.

### Zones: one client, several projects

Records of one client may be shared by its projects, and must never reach another client's session.
Copy `docs/know.config.example.json` to `config/know.json` (not in git) and map each project to a zone:

```json
{ "stale_days": 90, "zones": { "shop": "acme", "shop-admin": "acme", "blog": "other-client" } }
```

| a session of | gets |
|---|---|
| the record's own project | the record |
| another project of the same zone | the record only if it is tagged `--zone-wide` (`bin/genius know add "<text>" --project shop --zone-wide`) |
| a project of another zone, a project with no zone, or no project | no record of a zoned project |

A record with no project is general and reaches every session. A project with no zone, and its records, work as before.
The same rule holds for the hooks, for `know search`, and for the rules put into a worker's instructions.

## Which model takes which work

`config/crew-dispatch.json` is your map: for each kind of work, a chain of profiles, best first.

```json
{ "default_effort": "medium",
  "rules": [
    { "kind": "ui",     "when": "Screens and layout against a mock-up", "use": { "harness": "claude", "model": "opus" } },
    { "kind": "review", "when": "Code review of a pull request",
      "use": [ { "harness": "codex" }, { "harness": "opencode", "model": "ollama-cloud/kimi-k3.1-pro", "provider": "ollama" } ] }
  ] }
```

The file is personal and not in git. Start from `docs/examples/crew-dispatch.json` and give each rule a short `kind`.
`default` is a chain for work that fits no rule. A `harness` is the agent program: `claude`, `codex`, `opencode`, `pi`, `grok`, `cursor`, `gemini` or `kimi`.

The coordinator names only the kind. A script chooses: the first profile of the chain whose program is installed
and which is not switched off. It records the choice, and a worker cannot be started on anything else.

```sh
bin/genius dispatch kinds                         # the kinds and their chains
bin/genius dispatch off codex -- limits ran out   # the chains skip it; the next profile is taken by itself
bin/genius dispatch on codex
bin/genius dispatch fix-login review              # choose a profile for task «fix-login», record it, print the spawn flags
bin/genius models                                 # what Claude, Codex and Ollama have left
```

A kind with no rule, or a chain with nothing left, is an error with the reason. Nothing is guessed.

## Workers

The coordinator is your Claude Code session in this folder. It does not write project code itself: it starts a worker.
Each worker gets its own git worktree of a project, a brief, and a status file to report to.
It never pushes or merges on its own word: the [gate](#important-actions) stops it, and it reports `needs-decision` instead.

```sh
bin/fm-spawn.sh <task-id> <project-dir> --mode direct-PR --yolo off     # start a worker (all options: the header of the script)
bin/fm-fleet-view.sh                                                      # who works and what each one reports
```

The scripts, the skills they use and the documents that describe them are listed in `docs/scripts.md`.
Their origin and licence are in «Where the worker machinery comes from».

## GitHub accounts

With a personal and a work account signed in to `gh`, nobody switches between them. `bin/shim/gh` is first on the
PATH of the coordinator's session and of every worker, and is the git credential helper of each project clone: it
finds which signed-in account can read the repo of the call and uses that account for that one call. The active
account stays as it is, and no token is stored. `bin/genius check` shows which account each project goes through.

## Important actions

Some actions an agent must not take on its own word: a merge, a push, a release, a command on another computer,
a delete of data, a change in a cloud account. The tool has no opinion about them. A hook only recognises that
an agent is about to do one, in which project and to which target. Then one of two things decides:

1. **your signed decision** about exactly that action, if you gave one;
2. **you, at that moment**: Claude Code stops and asks.

After a clone there are no decisions, so every important action asks. Decisions grow as you give them:

```
/gate allow push my-app feature/*           agents may push feature branches of my-app
/gate allow merge my-app develop            …and merge into its develop
/gate deny  push  *      main               nobody pushes to main, in any project
/gate ask   remote my-app prod.example.com  ask me every time, on purpose
/gate deny  data-delete * * -- never from an agent
/gate list
/gate drop  push my-app feature/*
```

Each `/gate` is confirmed with Touch ID and stored as a signed record, like `/know`. An agent cannot make one.

| kind | what it is | target |
|---|---|---|
| `merge` | a pull request is merged | the branch it lands on |
| `push` | commits or a deletion go to a remote | the remote branch |
| `release` | something is published or deployed | `workflow:<name>`, `npm-publish`, `gh-release`, `vercel` |
| `remote` | a command or files go to another computer (ssh, scp, rsync) | the host |
| `data-delete` | stored data is destroyed | `docker-volumes`, `database`, `github-repo` |
| `cloud-write` | a cloud account is changed | `aws:<service>`, `kubectl`, `gcloud`, … |
| `secret` | a secret is read out | `aws:<service>` |
| `ticket-write` | an issue, a ticket or a review is changed | `github:<owner/repo>`, `jira:<host>` |
| `external-write` | data is sent to a service on the internet | the host |
| `install` | a program is installed, updated or removed on this Mac | `brew`, `npm-global`, `curl-pipe`, … |

How a decision is found: by its exact key — kind, project, target — never by similarity of words. A decision that
names the project beats `*`; an exact target beats a pattern, a pattern beats `*`; between equals, deny wins.

What the gate does not promise:

- `allow` only makes the gate step aside. Claude Code's own permission rules still apply.
- When the gate cannot read a target for sure (`git push --all`, a target inside `$( … )`), it asks, even if you
  allowed that kind for every target.
- It reads the shell commands of Claude Code sessions. It does not see a merge clicked on a website, a script
  file that pushes from inside, or an agent of another program.
- Without the lock it works in sessions started in this folder. `sudo bin/kb-lock install` makes it work in
  every Claude Code session on this Mac, and puts its code out of an agent's reach.

`bin/genius gate test "<command>"` shows what the gate would say about a command, and runs nothing.

## The panel in Herdr

Optional. Herdr is the terminal workspace the panel lives in.
The panel is one read of your day, top to bottom:

| shelf | what it shows |
|---|---|
| Focus | your 1-3 priorities, the «hands off» lines, and the day's frame: the projects the day is about. Rows of other projects are dimmed |
| Waits for you | every decision a worker waits for and every pull request that waits for your merge; red when it names a failure or prod. While the avatar, Genius, is open (🧑 in the footer), a new wait is said aloud; it is silent when the sound is off |
| Who works | the coordinator, its workers and sub-agents, each with its state and the wait it declared («waits for CI, 12 min») |
| Heavy queue | who runs a heavy command, who waits, and why no slot is free |
| Session tickets | the tickets, pull requests and issues the coordinator worked with in this session that are still open |
| Done today | what was finished today, including the pull requests merged today |

```sh
bin/genius panel install --layout       # copy the mod into Herdr and write the layout «genius» (the old layout is kept as .bak)
bin/genius panel                        # the same panel as plain lines in a terminal; --json for scripts
bin/genius focus "ship the checkout" "fix the blog build"    # your priorities (at most 3); also: done <n> | drop <n> | clear
bin/genius focus frame shop blog --note "launch week"       # the day's frame; `frame clear` removes it
bin/genius focus hands-off "shop stays as it is"
bin/genius waits later <id> mon          # put one wait aside until a day: it leaves the shelf and returns in the morning brief
```

Project tags and the heavy command come from `config/panel.json` (personal, not in git).
### The avatar

Genius as a face of light in its own small window (macOS, Swift + SceneKit), opened by 🧑/👤 in the footer.

- **Speaks with its mouth:** the lips follow the line's own sound, for Ukrainian and English alike.
- **Shows the mood:** calm a hint of a smile; something waits for you, one brow up and an amber glow; something
  fell, a frown and red; a merge or a release, a real smile for a few seconds.
- **Lives on its own:** its gaze wanders, and every 20–60 s comes a glance aside, a half smile or a thought;
  it nods a little on loud syllables while it speaks. It does not follow the cursor.
- **A click** says aloud what waits for you now; a double click puts the last reminder aside for 2 h.
- **Reminds** you of what waits in today's focus, never as spam (at most every 45 min, 6 a day; urgent at once).
- **Pinned or free** (⌃⌥A from any app, or the right-click menu): pinned, it shows and hides with Herdr; free, it
  stays on top where you put it, and comes back to its place when Herdr is in front again.
- **Sleeps** while nobody can see it (covered, another space, the screen locked).

The window, its looks and how to change its model: [avatar/README.md](avatar/README.md).
Two more mods are in `herdr/`: `genius-footer` (a status bar with CPU and RAM, the model and context of the active space, the usage limits of Claude, Codex and Ollama, a 🔊/🔇 switch, and 🧑/👤 next to it for the avatar) and `genius-spaces` (the spaces list as tiles).
The footer has two modes: only the voice, or the voice and the avatar, Genius, in its own window; its mouth moves while any line is spoken, so there is no avatar without the voice.
👤 with the voice off turns the voice on and opens the avatar; 👤/🧑 with the voice on opens or closes only the avatar; 🔇 closes the avatar too.
🧑 (bright) means the avatar is open, 👤 (dimmed) that it is closed, ⏳ while it starts (the first start builds it, a minute or more), 👤⚠️ with the reason in its tooltip when it did not open.
`panel install` does not copy them: put them in Herdr's mods folder next to `genius-status`, with the same `root.json`.

## The day and the focus

A day is not the calendar date: it starts at 04:00 by default, so a message at 00:30 still belongs to the day before.
The block `day` of `genius.config.json` changes the time zone, the rollover hour and the working days.

```sh
bin/genius day close         # end the day: writes the day's record and state/handoff.md
bin/genius day open          # start the day: reads the handoff; waits you put aside that came due are offered
bin/genius day status        # the day, and the settings in force
bin/genius day               # what was finished today (the shelf «Done today»)
bin/genius done "released v2" --project shop      # add one finished job by hand
```

The Stop hook adds finished work to the day by itself; `done` is for a correction.
A message on a new day opens it by itself and shows the morning brief.
The skill `/day` leads through all three modes (see «Skills»).

## Heavy queue and load guard

Tests, builds and browser runs of every worker share one Mac. `bin/heavy` makes them take turns:

```sh
bin/heavy <who> -- npm test          # wait for the turn, run, free the turn; exits with the command's code
bin/heavy <who> --pg -- <command>    # a PostgreSQL-only run: its own pool of two slots
bin/heavy --json                     # who runs now and who waits (the panel reads this)
```

Two heavy runs go at once when no local model work runs and at least 6 GB of memory is free; else one.
While local model work runs (training, image generation, a loaded local model), none starts.
The same holds inside a quiet window, for example a daily meeting:

```json
{ "load": { "quiet": [ { "from": "10:55", "to": "11:30", "tz": "Europe/Berlin", "days": "mon-fri", "why": "daily" } ] } }
```

Put it in `genius.config.json`. `python3 -I bin/lib/load.py` shows what runs now and the free memory.
`load.py one-stack` allows a new stack only when none runs; `load.py normal` goes back.
`load.py hook` is a Claude Code `PreToolUse` hook for Bash: it denies a command that starts containers, a dev server or a browser test run while the guard says no.
It is not in the shipped settings: add it to your own, as the gate is added in `.claude/settings.json`.

## Data guard

`bin/lib/data_guard.py` is a `PreToolUse` hook for Bash. It refuses a command that wipes local data: `docker compose down -v`, `docker volume rm` or `prune`, `docker system prune`, `up -V`, the same with podman, and the same inside `bash -c`, `xargs`, inline Python or an npm script.
It also refuses any client call (`psql`, `pg_dump`, …) against a protected database, and a start of the app containers that write into it.
A protected database is named in `data/projects/<name>/project.json` under `"protected_db"`, for a project listed in `genius.config.json`.
Stopping a stack (`docker compose stop`) is allowed. A wipe is your own act: the refusal prints the command for you to run yourself with `!`.
`python3 -I bin/lib/data_guard.py selftest` checks the rules. Like the load hook, it is not in the shipped settings.

## Voice

Optional, and off until you choose it. Everything runs on your Mac: no cloud, no account.

Before anything is downloaded, the setup shows what this Mac has and what each part costs, and asks for a «yes»:

| part | download | memory while it works |
|---|---|---|
| spoken replies, Ukrainian (StyleTTS2) | ≈ 2 GB with the environment | ≈ 1.5 GB |
| spoken replies, English (Kokoro) | ≈ 1.3 GB with the environment | ≈ 0.7 GB |
| dictation with F5 (Whisper large-v3-turbo, Apple silicon only) | ≈ 1.5 GB | ≈ 2 GB |

The numbers on your Mac can be smaller: a model that is already in the Hugging Face cache is not downloaded again.
When the disk or the memory is not enough, the setup says so and stays with text only.

- You hear four samples (Ukrainian and English, female and male) and choose one. The choice also sets the
  language of the replies and the grammatical gender the agent uses for itself.
- With the voice on, the agent ends each reply with a short line that starts with 🔊. Only that line is spoken.
- The Ukrainian voice reads Latin too: abbreviations letter by letter (PR → пі-ар, CI → сі-ай), known words by
  ear (GitHub → гітхаб), the rest transliterated.
- In Claude Code, the message `sound off` or `sound on` (also «вимкни звук», «увімкни звук») switches it.
- Dictation: F5 records your speech and pastes the text at the cursor. macOS asks for four permissions
  (Microphone, Accessibility, Automation, and Full Disk Access when the repo is under ~/Desktop, ~/Documents
  or ~/Downloads). `voice/bin/doctor --dictation` shows each one with its fix; `voice/bin/dictate-test` is a safe self-test.
  Dictation also needs `ffmpeg` (`brew install ffmpeg`).

`voice/bin/doctor` shows the state at any time and changes nothing.

## Style

The repo ships output styles in `.claude/output-styles/`. One is there now:

- **Chuvak** — a blunt, sarcastic partner. Ukrainian, with strong language. Choose it only if you want that.

`bin/genius style` asks which one you want; `bin/genius style Chuvak` and `bin/genius style default` set it directly.
The choice is stored in `.claude/settings.local.json` (yours, not in git) and works from the next session.

## Use

Write a rule. Type it in Claude Code, in your own words:

```
/know never merge into main during working hours
```

A Touch ID window shows the text. You confirm; the record is saved exactly as you typed it. No model rewrites it.

```
/know decision we release on Thursdays          a kind: rule (default), decision or fact
```

From then on you do nothing. The hooks search the base by themselves:

| when | what is searched |
|---|---|
| you send a request | the request |
| the agent takes a step | what the agent is doing |
| the agent ends its turn with a question | the question; when the base answers it, the agent goes on |

A record is given to a session once. A weak match gives nothing: the hooks prefer silence to a wrong hint.
Each hint says when you last confirmed the record (`перевірено 2026-12-01`). A record not confirmed for more than
`stale_days` (default 90, in `config/know.json`) is marked `ЗАСТАРІЛЕ`: the agent is told to check it before it relies on it.
`bin/genius know verify <id>` says «it is still true» and moves the date to today (Touch ID).
A «?» inside a quotation, code or a table of the agent's reply is not taken for a question to you.

In a terminal:

```sh
bin/genius know list                  # every record, with its id
bin/genius know search "release"      # search the base
bin/genius know probe "<a request>"   # the scores a hook sees for this text, and which records pass its gate
bin/genius know stats                 # counts, signature, search by meaning on or off
bin/genius know drop <id>             # remove a record (Touch ID)
bin/genius know verify <id>           # «still true»: last_verified becomes today (Touch ID)
bin/genius know drafts                # what the agents proposed and you have not decided
bin/genius know sign <draft-id>       # a draft becomes a record (Touch ID shows the text)
bin/genius know reject <draft-id>     # drop a draft (no Touch ID: a draft is not in the signed list)
bin/genius know reembed               # after you install Ollama: give the old records a vector
```

### Agents propose, you sign

An agent may not write a record. It may file a draft:

```sh
bin/genius know propose "<text>" --project my-app --kind rule --source "agent: what it was doing" [--zone-wide]
```

A draft is kept in `state/know-drafts.db`, outside the base. It is not signed, no hook reads it, and no search finds it.
You see the queue with `know drafts`; `know sign` makes a draft a record (the text is shown in the Touch ID window), and
`know reject` drops it. A draft is never signed by itself. An agent runs `propose` from this folder, so the queue is the one you read.

## Skills

The repo ships skills in `.agents/skills/` (`.claude/skills` points there). Each one shows its rules with a bad and a good example, so that
weaker models can follow it too.

| skill | what it does |
|---|---|
| `/setup` | leads you through the first setup or one step of it, checks the result, and fixes what failed |
| `/project-management` | adds a project, changes how it delivers, removes one |
| `/operational-home-layout` | says where the tool keeps its code, your settings and your data, and what an agent may touch |
| `/lavish-url` | shows work for your eye — a Lavish page you can comment on, or the live URL — and takes your comments straight back into the task |
| `/bootstrap-diagnostics` | reads `bin/genius check`, tells you the one thing that is broken, and gets it fixed |
| `/diagnostic-reasoning` | finds the real cause of a failure before anything is changed: ten steps, each with a bad and a good example |
| `/day close` | ends the day: brings the work to a safe stop, frees the computer, writes the handoff `state/handoff.md` |
| `/day open` | starts a day: reads the handoff, checks every item against the live state, gives a short brief |
| `/day me` | walks you through what waits for you, one question at a time, each with its options and a recommendation |

You can also just say it: «stop for today», «where did I leave off», «what waits for me».
A handoff and a brief always have the same four sections: Needs you · Done · Running · Next.

## Where your data is

| what | where |
|---|---|
| the records, the key, the signed list | `~/Library/Application Support/genius-ai-pro/kb` |
| your language, voice, gender and the assistant's name | `genius.config.json` in this folder (not in git) |
| your projects: the list and the clones | `data/projects.md`, `projects/` in this folder (not in git) |
| your style | `.claude/settings.local.json` in this folder (not in git) |
| your zones and the age of a stale record | `config/know.json` in this folder (not in git); the template is `docs/know.config.example.json` |
| the drafts that agents proposed | `state/know-drafts.db` in this folder (not in git) |
| the voice models and their environment | `voice/models`, `voice/.venv`, `voice/tools` in this folder (not in git) |
| which records each session already got | `state/` in this folder (not in git) |

Nothing of yours is in the repo, and nothing leaves your Mac. Embeddings are made by the local Ollama.

## Why an agent cannot write

- A record counts only when its hash is in a list that your key signed. A row written straight into the
  database is not in the list: no hook shows it, and your next write removes it.
- The key signs only after Touch ID (or your Mac password). No script can sign for you.
- A guard hook refuses an agent's call that would add, drop, sign or re-stamp a record, run the signing tool, or touch the
  folder of the base. `init`, `/know`, `drop`, `sign` and `verify` are your own acts. The one write an agent may make is
  `know propose`: a draft that is not in the base.
- The day you last confirmed a record and its zone tag are in the signed hash too: a row changed around the signature is not served.

### The lock (optional, stronger)

Without the lock, the checking code is in this folder, and a process of your user can change it.

```sh
sudo bin/kb-lock install     # read the file first: it runs as root
bin/kb-lock status
sudo bin/kb-lock uninstall
```

`install` copies the checking code, your public key and the signing tool to a folder that only root can change,
and adds the hooks to the system settings of Claude Code. Then the hooks run in every Claude Code session on
this Mac, in any folder, and no session can remove them. Run `install` again after you update the code.
It matters after the update that added last_verified, drafts and zones: until then the root-owned copy does not know the
new fields, and a record written with them is not served.

## Start over

Your base is the folder `~/Library/Application Support/genius-ai-pro/kb`. To start with an empty one, move that
folder away yourself, then run `bin/genius know init`. With the lock installed, run `sudo bin/kb-lock uninstall`
first. No command of this tool deletes a base.

## When something is wrong

Run `bin/genius check`. It reads everything the tool needs — the knowledge base, the hooks, your projects and
their GitHub access, Herdr, the agent programs, the voice — and prints one line per fact, each problem with its
fix. It changes nothing.

| you see | do |
|---|---|
| `there is no base yet` | `bin/genius init` |
| `/know` answers nothing | the hooks are not loaded: start a new Claude Code session in this folder |
| `not written: the owner did not confirm` | the Touch ID window was closed or timed out: send `/know …` again |
| `signature: BROKEN` | the signed list was changed outside this tool: nothing is served and nothing is written. Put back `manifest.json` and `manifest.sig` from your backup, or start over |
| `vectors: off` | install Ollama and the model (the table at the top), then `bin/genius know reembed` |
