---
name: project-management
description: >-
  Add a project, list the projects, change how a project delivers, or remove one.
  Load before adding, creating, removing, or initializing a project; cloning or registering a project is add intake
  and uses the same trigger. Use when the owner says "attach", "connect", "add a project", "remove a project",
  «підключи проєкт», «атачимо проєкт», «прибери проєкт».
user-invocable: true
metadata:
  internal: true
---

# project-management

There is one list of projects. Each project is a clone of its repo in `projects/<name>` and one line in
`data/projects.md`. Workers work on those clones and on worktrees made from them, never on the owner's own working
folder. A script keeps the list; you do not edit the clone folder by hand.

| the owner wants | the command | what it changes |
|---|---|---|
| to see the projects | `bin/genius project list` | nothing |
| to add a project | `bin/genius project add <git url \| folder> [--name <name>]` | a clone in `projects/<name>`, one line in `data/projects.md` |
| to change how a project delivers | edit its line in `data/projects.md` (below) | that line |
| to remove a project | the procedure «Remove» below | the clone and the line |

Every command prints ✅ or ⛔ with the reason. Read the line and tell the owner what it says. Do not guess the result.

A project is told by its repo, not by a folder. A session in the clone, in a worker's worktree, or in the owner's
own working copy of the same repo all belong to the same project: the knowledge base and the gate treat them as one.

## Add

1. Ask where the project is, unless the owner gave a git URL or a path. Never offer a folder from memory.
2. Run `bin/genius project add <git url | folder>`. Given a folder, it reads the repo's remote and clones from
   there; the folder itself is only used to copy objects fast. The owner's folder is not changed.
3. Show the owner the ✅ line. On ⛔, say the reason and what fixes it.

The script refuses a folder that is not a git repo, a repo that is a project already, and a name that is taken.
It is right each time: do not work around it.

Bad:

```
Owner: attach my shop project
You:   Done, attached ~/code/shop.          ← you guessed the path and did not run the command
```

Good:

```
Owner: attach my shop project
You:   Where is it? Give me its folder or its git URL.
Owner: ~/code/shop
You:   (runs bin/genius project add ~/code/shop)
       ✅ project «shop»: acme/shop → projects/shop, direct-PR.
       Workers will work on that clone. Your ~/code/shop stays yours.
```

A private repo that another account owns:

```
⛔ git could not clone it: remote: Repository not found.
   A private repo of another account: check which account can read it (bin/genius check).
You: (runs bin/genius check)  «GitHub hides acme/shop-admin from the account that is active now. Your account
      «jane-work» can read it. Run: gh auth switch --user jane-work — then I add it again.»
```

A repo with no remote is added as `local-only`: nothing of it is pushed, and its work lands by a local merge.

## How a project delivers

Each line of `data/projects.md` carries the project's standing posture. `bin/fm-project-mode.sh`'s header owns the
exact format.

```
- shop [direct-PR] - acme/shop (added 2026-12-02)
- notes [local-only] - local repo (added 2026-12-02)
- docs-site [direct-PR +yolo] - acme/docs-site (added 2026-12-02)
- partner-lib [direct-PR branch=] - partner/lib (added 2026-12-02)
```

| token | means | who decides |
|---|---|---|
| `direct-PR` | the worker pushes its branch and opens a pull request. The default | — |
| `local-only` | no remote and no pull request; work lands by a guarded local merge | set when the repo has no remote, or on the owner's word |
| `+yolo` | the coordinator may merge green, in-scope work itself. Off by default | **only the owner, in their own words, for that project** |
| `branch=<prefix>` | the prefix of worker branches (`fm/` when absent; `branch=` for none) | the owner |
| `forge=gerrit\|forgejo\|external` | the repo is not on GitHub | the owner confirms what `bin/fm-forge-detect.sh projects/<name>` proposes |

The no-mistakes pipeline is cut from this tool. A line that still says `no-mistakes` or `no-mistakes-prod-only`
delivers `direct-PR`.

Never add `+yolo` because work looks safe, because the owner approved one merge, or to save a question.

```
Bad:   Owner: «merge it»      You: (adds +yolo to the project's line so the next ones merge by themselves)
Good:  Owner: «merge it»      You: (merges that one pull request; the line stays as it is)
```

Whatever the line says, the gate still stands in front of a merge and a push (`bin/genius gate list`): the posture
says how work is delivered, the owner's gate decisions say what may run without asking.

## Create a new repo

Creating a repository on a forge is outward-facing. Propose the name, the owner or organisation and the visibility
(private unless the owner says otherwise), and get the owner's explicit «yes» to those exact values. Then create it
with `gh-axi`, and add it as above.

A repo with no commit cannot take work: a worker's spawn refuses an unborn `HEAD`. Tell the owner it needs a first
commit.

## Remove

Removal destroys the clone. It is the owner's decision for that project, in their own words.

1. Look first, read-only: work in flight or queued for the project, worktrees made from the clone, uncommitted
   files, commits that are in no remote branch.
2. If you find any of these, stop and report it. Change nothing.
3. Only when there is none and the owner's «yes» is concrete: remove `projects/<name>` and its line in
   `data/projects.md`, so the list matches what is on disk.

```
Owner: remove docs-site
Bad:   (deletes projects/docs-site)

Good:  (looks) «docs-site has one worker branch with two commits that are in no pull request:
        fm/docs-footer. Removing the project loses them. Push that branch first, or drop it?»
```

The owner's own working folder is never part of a removal. The records of the knowledge base that name the project
stay; only the owner drops a record.

## What is not here

- Rules of a project: they are records of the owner's knowledge base (`/know <project>: <rule>`), not files.
- What may run in a project without asking: `/gate` (the owner's signed decisions).
