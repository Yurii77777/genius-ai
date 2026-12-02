---
name: bootstrap-diagnostics
description: >-
  Find out what on this computer the tool needs and does not have, or has and is broken, and get it fixed.
  Use when something that worked stopped working, after a reboot, a system update, a tool update or a move of the folder,
  when a hook or a command answers nothing, and when the owner says "check the setup", "why does it not work",
  «перевір оточення», «чому не працює», «все встановлено».
  Also load when the session-start digest's bootstrap or network-checks section, or a standalone bin/fm-bootstrap.sh or
  bin/fm-startup-network.sh run, prints an actionable line - MISSING, MISSING_MANUAL, OUTDATED, PRESENTATION_UNAVAILABLE,
  BACKEND_INVALID, NEEDS_GH_AUTH, TANGLE, STARTUP_MEMORY_BUDGET, CREW_DISPATCH invalid, FLEET_SYNC, NETWORK_CHECKS, HOME_SUMMARY,
  BACKLOG_RECONCILE, SECONDMATE_SYNC, SECONDMATE_LIVENESS, SECONDMATE_HANDOFF, NUDGE_SECONDMATES, RECORD_HYGIENE, or FMX.
  A silent bootstrap section, or any other BOOTSTRAP_INFO fact, means no skill load.
user-invocable: true
metadata:
  internal: true
---

# bootstrap-diagnostics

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
⛔ shop: its clone is missing (projects/shop)
     → clone it again into that folder, or remove the project (skill project-management)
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

A missing clone: ask the owner before anything. Never remove a project yourself.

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

## The lines of the worker machinery's own bootstrap

`bin/genius check` reads the tool as the owner sees it. The session start also runs `bin/fm-bootstrap.sh`, which reads
what the worker machinery needs, and prints one line per problem. Silence means all is well. The same ownership table
applies: detect first, the owner's «yes» before an install or an upgrade, and no work is dispatched until the tools
it needs are present.


Handle each printed line as below, before dispatching work that depends on it.
The line formats themselves are owned by `bin/fm-bootstrap.sh`'s header; this playbook owns the response to actionable lines.
The session-start rules in `session-start-recovery` still bind: detect, then consent, then install or upgrade - never change a tool the captain has not approved in this session - and no work is dispatched until the tools it needs are present and GitHub auth is good.
When any diagnostic needs captain attention, report the plain consequence and requested action using `AGENTS.md` section 9's captain-facing translation contract; do not name the diagnostic label unless the captain needs to paste it into a command or issue.

- `MISSING: <tool> (install: <command>)` - the tool is absent; list the missing tools to the captain with a one-line purpose each plus the printed install commands, wait for consent (one approval may cover the list), then run `bin/fm-bootstrap.sh install <approved tools...>`.
  An installed tool below its floor, or one missing a required capability, reports `OUTDATED:` instead.
- `OUTDATED: <tool> (installed: <version|unparseable>; requires <floor|capability>; upgrade: <command>)` - the tool is present but below what this home needs, so it is an upgrade request, not an install.
  Report the installed version and the printed `upgrade:` command and wait for the same consent rule before running it; a printed command that is the tool's own installer means that tool ships no self-updater yet, so the upgrade reuses its install command.
  [`bin/fm-bootstrap.sh`](../../../bin/fm-bootstrap.sh) owns the floor policy, and never argue the floor down to whatever the home happens to have installed.
  For `treehouse`, the floor is 3.0.1 because 3.0.0 quarantines pre-3.0 slots, drops lease holders, and cannot read v5 state; firstmate park and secondmate spawn also need `lease` and clone-scoped pools; the requirement also covers `treehouse get` support for both `--lease` and `--root`.
  For `tasks-axi`, the requirement also covers the separate feature probe (`bin/fm-tasks-axi-lib.sh` owns the definition); `config/backlog-backend=manual` only suppresses the verbose `BOOTSTRAP_INFO: tasks-axi available` fact, not this report.
  For `quota-axi`, bootstrap requires it because firstmate reads its current output directly before resolving every crew-dispatch profile array; without it, report the requirement and do not choose around an unexamined candidate.
- `PRESENTATION_UNAVAILABLE: lavish-axi ...` - explain that visual presentation is unavailable and continue nonvisual work with plain-text decisions and reports; do not hold unrelated dispatch for installation consent.
  Do not use Lavish until it satisfies the floor owned by `bin/fm-bootstrap.sh`; when visual work needs it, request consent for the printed install or upgrade command, then rerun bootstrap to confirm compatibility before using it.
  Scout briefs check the same floor when scaffolded and ask for a text report instead of a Lavish loop, so scaffold a visual scout only after that rerun confirms compatibility.
- `MISSING_MANUAL: <tool> (instructions: <url>)` - tell the captain why the tool is required and give them the printed instructions URL, but do not pass the tool to `bin/fm-bootstrap.sh install`; wait for the captain to complete the manual installation, then rerun session start to confirm the dependency is present.
- `BACKEND_INVALID: <name> (known: <names>)` - the resolved runtime backend has no verified dependency or lifecycle contract, so do not dispatch work until the invalid `FM_BACKEND` or `config/backend` value is corrected to one of the listed backends.
- `NEEDS_GH_AUTH` - ask the captain to run `! gh auth login` (interactive; you cannot run it for them).
  This probe now arrives from the deferred network stage, so it is also how an unreachable network shows up: `gh` cannot validate its token offline and reports the same failure. Confirm reachability before asking the captain to re-authenticate a credential that may be fine.
- `NETWORK_CHECKS: <what did not complete>; rerun <command>` - the deferred network stage itself could not finish, so the checks it names are simply unknown, not failed.
  Rerun the printed command; it is idempotent and re-derives every finding.
  A `hit the ...s bound` line means one of those checks is slow or unreachable - most often a remote secondmate host - and the stage stopped rather than letting it wedge; a `recorded fleet lock holder changed` line means lock line 1 no longer names the pid that requested the sweeps, because another session took the lock or this session re-anchored it, so they were skipped and belong to whichever session holds the lock now.
- `TANGLE: <remediation>` - the primary checkout is stranded on a feature branch instead of its default branch; `AGENTS.md` section 8 explains why this guard exists and what it protects.
  The work is safe on that branch ref; restore the primary to its default branch with the printed `git -C <root> checkout <default>`, then re-validate that branch in a proper worktree.
  This is the only sanctioned firstmate-initiated git write to the primary, and it is a non-destructive branch switch that strands nothing.
- `STARTUP_MEMORY_BUDGET: invalid config/startup-memory-budget - <reason>` - the visible startup-memory budget is not a safe one-line positive decimal file; do not infer the default or propagate it.
  Correct the local primary file, then rerun session start so the normal convergence path can deliver the validated value to secondmate homes.
- `CREW_DISPATCH: invalid config/crew-dispatch.json - <reason>` - the optional dispatch profile file exists but failed low-cost bootstrap validation; stop profile-based dispatch, report the actionable error, and require correction of the malformed schema, unverified harness name, or invalid harness/effort pair rather than falling back around it or selecting a bad profile.
- `FLEET_SYNC: <repo>: skipped: <reason>` - a benign one-off skip (offline, no origin, local-only); bootstrap continued, investigate only if it blocks work.
  A skip can also report the bounded fleet-refresh timeout (`FM_FLEET_SYNC_BOOTSTRAP_TIMEOUT`, or a fleet-size-aware default with a 20 second floor); a timeout never blocks startup.
  `skipped: registry entry does not resolve to a delivery posture` is the one skip that is not one-off: the clone is left alone on every bootstrap until `data/projects.md` is corrected, so run the printed `bin/fm-project-mode.sh <repo>` to read the refusal and fix the entry.
- `FLEET_SYNC: <repo>: recovered: <detail>` - the clone had drifted onto a clean detached HEAD holding no unique commits and the sync self-healed it (re-attached the default branch and fast-forwarded); no action needed, it is reported only so the self-heal is visible.
- `FLEET_SYNC: <repo>: STUCK: on <state>, N commits behind <base> - needs attention` - the clone is dirty, on a non-default branch, detached with unique commits, or diverged, so the sync left it untouched (never forcing or discarding); it will keep falling behind until you look.
  A loud STUCK, especially a growing N across bootstraps, means that clone needs hands-on attention; dispatch a crewmate or resolve it before it strands work.
- `HOME_SUMMARY: this home has never published state/home-summary.json` or `... has not been republished since <stamp>` - this home's structured summary publication has failed repeatedly, and the line carries the failure count and the newest recorded reason from `state/.home-summary-refresh.log`.
  Publication is deliberately best-effort, so it cannot change another session-start, spawn, teardown, or watcher-poll result, and the watcher runs it detached so a slow attempt cannot delay the liveness beacon.
  Read the named record for the recorded reasons, then reproduce with a direct `bin/fm-home-summary-refresh.sh` (no `--best-effort`, which is what keeps the failure quiet) so the refresh error reaches you.
  A recorded deadline means the complete refresh did not finish inside `FM_HOME_SUMMARY_TIMEOUT`, so inspect lock acquisition and producer completion before validation or publication, and fix the blocked phase rather than raising this load-bearing bound.

- `BOOTSTRAP_INFO: closed the backlog item for <id> after interrupted cleanup; its endpoint or local copy may remain and should be reconciled` - replay closed the item, but the durable transition says physical cleanup was interrupted.
  Verify process reaping, the local-copy return, and endpoint closure, then reconcile any surviving resource.
- `BOOTSTRAP_INFO: kept the captain call for <id> open with its deliverable recorded after interrupted cleanup; its endpoint or local copy may remain and should be reconciled` - replay retained the captain-held item, but physical cleanup was interrupted.
  Verify process reaping, the local-copy return, and endpoint closure without closing or lifting the captain's call, then reconcile any surviving resource.
- `BACKLOG_RECONCILE: <id>: recorded backlog close could not be replayed: <reason>` - this session start found a pending-close record carrying a close or retention transition but could not land it.
  A valid teardown record proves the transition was authorized and recorded, but physical cleanup may be partial: verify process reaping, the local-copy return, and endpoint closure before assuming those resources are gone.
  A validation error means the record cannot be trusted, so do not assume cleanup completed or follow any path or argument stored in it.
  Read the named reason, inspect the marker as inert data when validation failed, fix the record or backlog-file problem, and rerun session start so the valid recorded transition replays.
  Never delete `state/<id>.backlog-close` by hand - that can discard a completion link or captain-call retention the cleanup captured, and the surviving marker prevents the record sweep from starting the item meanwhile.
- `BACKLOG_RECONCILE: <id>: worker record exists but its backlog item could not be read: <reason>` - this home could not determine whether the item matches its worker record.
  Resolve the named backlog read problem and rerun session start; never guess by starting or closing an unreadable item.
- `BACKLOG_RECONCILE: <id>: worker record exists but its backlog item could not be moved to In flight: <reason>` - this home owns a worker whose backlog item is still queued, and the reconciliation could not correct it.
  Until it is corrected, the fleet view reads that worker as work no backlog item owns; resolve the named backlog problem and rerun session start.
- `BACKLOG_RECONCILE: code-root <file> is not this home's <file>; ...` - a tasks-axi write addressed the code root instead of this home, so the queue has already forked and either copy may hold rows the other lacks; [`docs/configuration.md`](../../../docs/configuration.md) ("Backlog backend") owns why.
  Neither copy is a safe winner: union-merge them into this home's file by task id, resolve each conflicting id to its most recent real transition, check this home's archive before treating a missing Done row as lost, and verify the merged id set equals the union of both inputs before installing it.
  Then move the code-root file aside rather than deleting it, tell the captain which rows were recovered, and run every later backlog command through `bin/fm-tasks-axi.sh`; re-linking the code-root copy is never the fix, because the next cwd-relative tasks-axi write replaces the link again.
- `RECORD_HYGIENE: <record inconsistency found in this home>` - report the finding to the captain.
  For an orphan status log, say whether it was archived to `data/<id>/status.log` by a mutating session start or only reported by a detect-only session start or heartbeat scan; `state/<id>.status` still existing means it was not archived.
  Leave any further cleanup for an explicit instruction.
- `SECONDMATE_SYNC: secondmate <id>: skipped: <reason>` - secondmate convergence left a live home on its existing checkout because the home was dirty, diverged, unsafe, on the wrong branch, missing its placement-specific target commit, unreachable, or otherwise not fast-forwardable, or because inherited local-material propagation failed; bootstrap continued, but inspect the reason because the secondmate's tracked instructions, inherited settings, or shared captain preferences may be stale after a primary update.
- `SECONDMATE_LIVENESS: secondmate <id>: skipped: <reason>|respawn failed after <cause>: <reason>` - the session-start liveness sweep could not guarantee that the registered secondmate is running a real agent process.
  Investigate the reason because that secondmate is not guaranteed live.
- `SECONDMATE_HANDOFF: secondmate <id>: pending delivery: <n> item(s)` - queued work has already left the main dispatchable backlog and remains safe in the named remote route's backlog-format outbox because backlog receipt or local outbox cleanup has not completed; [`bin/fm-backlog-handoff.sh`](../../../bin/fm-backlog-handoff.sh) owns the release contract.
  Preserve that outbox and rerun `bin/fm-backlog-handoff.sh --resume-pending` after the route, receipt, or cleanup problem is resolved; never re-add or dispatch the items from the main backlog.
  An unsafe-outbox variant requires path and file-type inspection before any retry.
- `NUDGE_SECONDMATES: secondmate <id>: send failed: <reason>` - secondmate convergence changed a running home's loaded instructions or inherited config, but the deterministic `fm-send.sh fm-<id>` re-read nudge failed.
  Inspect the reason, keep the pending marker under `state/.secondmate-nudge-pending/` intact, and rerun session start after the endpoint or metadata issue is fixed so bootstrap can retry the exact same marked send on the same local or remote route.
- `FMX: X mode on ...` / `FMX: X mode off ...` - bootstrap confirmed or removed the local Relay poll artifacts (`docs/configuration.md` "Relay (.env)"); the emitted line still carries Relay's former `X mode` wording.
  Only when a running watcher needs the cadence transition applied immediately, restart the home-scoped watcher through the emitted harness supervision protocol; bootstrap deliberately never restarts the watcher itself.
