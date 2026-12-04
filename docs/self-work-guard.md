# Primary-session self-work guard

This document is the authoritative human-readable contract for the guard that stops a firstmate primary from writing into a project or into a crewmate's worktree copy.

The shipped mechanism is `bin/fm-self-work-pretool-check.sh`, a PreToolUse guard registered in tracked `.claude/settings.json`.
It is the fourth member of the primary-session guard family, beside the watcher-arm guard (`docs/arm-pretool-check.md`), the cd-guard (`docs/cd-guard.md`) and the delegation-shape guard (`docs/subagent-guard.md`).

## Why this exists

`AGENTS.md` hard rule 1 says the primary never writes to a project.
Until this guard, only that sentence held the line.
The Bash gate sees merges, pushes and releases, and the delegation guard sees tools that start untracked work.
An Edit, a Write or a shell redirect from the primary into `projects/` or into a copy under `~/.treehouse/` went through unchecked.
On 2026-12-01 the primary edited a video itself instead of dispatching a crewmate.

## What it denies

The guard fires on Edit, MultiEdit, Write, NotebookEdit and Bash in a genuine primary home.
The protected roots are `$FM_HOME/projects` and `$HOME/.treehouse`.

- A file tool whose target is under a protected root.
- A git command that changes the repository it runs in, found by `git -C <path>` or by an earlier `cd`: `commit`, `checkout`, `switch`, `reset`, `merge`, `rebase`, `cherry-pick`, `stash` (not `list` or `show`), `clean`, `restore`, `rm`, `mv`, `push`, `pull`, `worktree add|remove`, and `branch -d|-D`.
- A Bash segment that writes under a protected root: a redirect (`>`, `>>`, `&>`), `tee`, `sed -i`, `cp` or `install` into it, `mv`, `rm`, `rmdir`, `mkdir`, `touch`, `ln`, `chmod`, `chown`, `truncate`, `unlink`, `shred`, or `dd of=`.

The deny text is `[self-work] це робота воркера: bin/fm-spawn.sh`, followed by the route and the blocked target.

## What it allows

- Every read, and git that only looks: `fetch`, `status`, `log`, `diff`, `show`, `rev-parse`, `merge-base`, `branch` without a delete, `worktree list`, `stash list`.
- A copy out of a project: `cp` is judged by its target, not its source.
- A segment whose command is a script of this repo's `bin/`, such as teardown or sync.
  These are the guarded paths that legitimately work with the copies.
  A redirect added to such a segment is still checked.
- A write anywhere else, for example `state/`, `data/`, `bin/` or `/tmp`.

## Scope

The guard shares `fm_primary_scope_matches` with the delegation guard.
It fires only in a plain checkout or a marked secondmate home.
A crewmate in its own linked task worktree is out of scope, so it writes freely in its copy.
The same applies to any non-firstmate repo.

## Escape and failure modes

`FM_ALLOW_SELF_WORK=1` in the session environment releases the guard.
Use it only for a concrete captain-approved project operation under hard rule 1.
It must be set when the session is launched, so no in-session call can set it for the call that follows.

Malformed or empty stdin, a payload without a tool target, and a missing `jq` fail open.

## Limits

The classification is lexical and its threat model is agent mistakes, not a deliberate bypass.
It does not see an unresolved variable, a path with a space, an interpreter that writes from inside its own code (`python -c`, `node -e`), or a git command written as an alias.
A `cd` earlier in the same command is followed for relative paths; a `cd` in an earlier call is not.

## Validation

`tests/fm-self-work-pretool-check.test.sh` pins the behavior with a fixture primary, a linked crewmate worktree under a fake `$HOME/.treehouse`, and the tracked settings registration.
