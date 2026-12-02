# genius-ai

A knowledge base for your coding agents that only you can write, with an optional local voice.

You state a rule once. A hook finds it and gives it to the agent at the moment it matters.
An agent can read the base. It cannot add, change or remove a record: every record carries your signature,
made with Touch ID by a key in the Secure Enclave of your Mac.

macOS only.

## Where the worker machinery comes from

The scripts that start, watch, steer and land worker agents (`bin/fm-*`, `bin/backends/`, the skills and documents
they name, and their tests) come from [firstmate](https://github.com/kunchenguid/firstmate) by Kun Chen, taken at
commit `d2859c40` under the MIT licence. Its licence text is in `LICENSES/firstmate-MIT.txt`. From that commit on
the code is maintained here and does not follow firstmate's later changes.

## What you need

| what | why | how |
|---|---|---|
| A Mac with Touch ID (Apple silicon, or Intel with a T2 chip) | your key lives in the Secure Enclave | — |
| Xcode Command Line Tools | builds the small signing tool once | `xcode-select --install` |
| Claude Code | runs the hooks | — |
| Ollama with `bge-m3` (optional) | search by meaning, not only by exact words | `brew install ollama && ollama pull bge-m3` |

## Set up

```sh
git clone <this repo> genius-ai
cd genius-ai
bin/genius init
```

Run `init` in a terminal: it asks questions. It goes through four steps, and each can be done again later:

| step | what it asks | again later |
|---|---|---|
| Knowledge base | nothing: it makes a new, empty base and a new key. It never replaces a base that exists | — |
| Voice | voice or text only; the language and the voice, female or male; dictation with F5 | `bin/genius voice` |
| Style | the manner of the replies: Claude Code's own, or a style of this repo | `bin/genius style` |
| Projects | the folder where your repos are, and which of them to attach | `bin/genius project …` |

Then start Claude Code in this folder. The hooks load when a session starts.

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

## Your projects

The tool knows only the projects you attach. After a clone the list is empty.

```sh
bin/genius project list                    # what is attached
bin/genius project scan ~/code             # the git repos in a folder that are not attached yet
bin/genius project add ~/code/my-app       # attach one (--name <name> to call it differently)
bin/genius project remove my-app           # detach; the folder itself is not touched
bin/genius project space my-app            # with Herdr: open a space for it, in the background
```

With Herdr installed (`herdr-app`), a project can have its own space: the space that carries the
project's name. `project space` never opens a second one, and `project list` shows which projects have theirs.
Herdr is optional; without it everything else works the same.

The list is the file `genius.config.json` in this folder: a name and a path for each project, nothing else.
It is yours and it is not in git.

A record of the knowledge base can belong to one attached project:

```
/know my-app: tests run single-threaded
```

With the lock installed (below), a session started inside that project's folder gets its records first.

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
A «?» inside a quotation, code or a table of the agent's reply is not taken for a question to you.

In a terminal:

```sh
bin/genius know list                  # every record, with its id
bin/genius know search "release"      # search the base
bin/genius know probe "<a request>"   # the scores a hook sees for this text, and which records pass its gate
bin/genius know stats                 # counts, signature, search by meaning on or off
bin/genius know drop <id>             # remove a record (Touch ID)
bin/genius know reembed               # after you install Ollama: give the old records a vector
```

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
| your language, voice and gender | `genius.config.json` in this folder (not in git) |
| your projects: the list and the clones | `data/projects.md`, `projects/` in this folder (not in git) |
| your style | `.claude/settings.local.json` in this folder (not in git) |
| the voice models and their environment | `voice/models`, `voice/.venv`, `voice/tools` in this folder (not in git) |
| which records each session already got | `state/` in this folder (not in git) |

Nothing of yours is in the repo, and nothing leaves your Mac. Embeddings are made by the local Ollama.

## Why an agent cannot write

- A record counts only when its hash is in a list that your key signed. A row written straight into the
  database is not in the list: no hook shows it, and your next write removes it.
- The key signs only after Touch ID (or your Mac password). No script can sign for you.
- A guard hook refuses an agent's call that would add or drop a record, run the signing tool, or touch the
  folder of the base. `init`, `/know` and `drop` are your own acts.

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
