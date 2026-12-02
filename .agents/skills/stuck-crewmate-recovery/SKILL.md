---
name: stuck-crewmate-recovery
description: >-
  A worker stands still: find out whether it is stuck, waiting or idle, and act. Load when a worker's screen has not
  changed for a while, when it declares a pause or a wait, when it waits for CI, for the owner or for another day,
  when the session-start digest reports an ordinary direct report's endpoint dead or its metadata has no window, after a
  stale wake, a looping pane, repeated confusion, an answered-by-brief question, an unresponsive crewmate, or a failed
  steer, and after observing a defeated Claude or Codex bypass. Also at every pass over the live workers: count them.
user-invocable: false
metadata:
  internal: true
---

# stuck-crewmate-recovery

A worker that stands still costs the owner twice: the work does not move, and the owner is the one who notices.
Go through the checks in this order. Most «stuck» workers are not stuck: they wait, and nobody looked at what for.

## First: is it stuck, waiting, or idle

Read its current state, not its last message: `bin/fm-crew-state.sh <task-id>`, then its screen with
`bin/fm-peek.sh <task-id>`.

| what you see | what it is | what you do |
|---|---|---|
| it says «paused until 14:30», «waiting for the build», «in the queue» | a declared wait | **check the thing it waits for**, below |
| it waits for CI, for the owner's answer, for tomorrow, and has nothing else to do | idle, not stuck | **release it**, below |
| it asked a question that its brief already answers | waiting on you | answer in one line with `bin/fm-send.sh` |
| it asked a question only the owner can answer | waiting on the owner | bring the owner a full question, below |
| it repeats the same step, the same error, the same sentence | looping | the escalation at the end of this skill |
| its screen has not changed for many minutes while it «works» | maybe hung | read the screen; then the escalation |

## A declared wait is a claim: check it

Never accept «I wait until …» without comparing it with now and with the thing itself.

```
Worker: «paused until 14:30: the nightly build must finish»
Bad:   (14:55) «The worker is in a legal wait.»            ← the time passed 25 minutes ago; nobody looked
Good:  (the wake comes) it is 14:55 and the build finished at 14:21, green.
       bin/fm-send.sh <task-id> "The build finished at 14:21, green. Read its result and go on."
```

```
Worker: «waiting in the queue for my turn to run the tests»
Bad:   «It waits in the queue.»                             ← for an hour and a half
Good:  (reads the queue's own record) it is not in the queue: it left it 80 minutes ago.
       The wait is lost. Its commits are on its branch: relaunch it with a note, or move the work to another worker.
```

The rule: the worker names what it waits for; you read that thing's own record — the run, the process, the file,
the queue. When the condition has already cleared, steer the worker to read the result and resume. When the thing
it waits for does not exist, the worker is lost, not waiting.

## Idle is not stuck: release it

A worker whose next step belongs to somebody else holds memory, a stack and an expensive context for nothing.

| it waits for | do |
|---|---|
| CI on its pull request | register the pull request (skill `ship-landing`) and tear the worker down or park it: the watcher wakes you |
| the owner's review or merge | the same; a new worker picks up review notes when they come |
| something that will not happen today | push its work, open the pull request, tear it down |

```
Bad:   thirteen workers, eight of them «waiting for CI»; four local stacks up
Good:  five workers that work; eight pull requests registered with the watcher; the stacks of the released ones stopped
```

At every pass, count: how many workers, how many stacks, and for each worker one line of what it is doing **now**.
A worker you cannot write that line for is the one to look at.

Before a teardown, its work must be where it survives: committed, pushed when the project allows a push, and in a
pull request. A teardown that refuses for unlanded work is right; do not force it.

## A worker that waits for the owner is a question, not a status

```
Bad:   «The import worker just waits for your approval, it is not stuck.»       ← the owner: «about what?»

Good:  the full item (skill `day`, «A Needs-you item explains itself»):
       «Shop · the price import. Asked: 14 products have no price — skip them or stop?
        Why it waits for you: the worker stopped at this choice; 230 others are not updated until it goes on.
        Options: skip — … · stop — …  I recommend skip.»
```

If the owner already typed an answer into the worker's own input and it was not sent, send it yourself and say so.
Relaying the owner's own words is not answering for them. Never answer a permission or trust prompt for the owner,
and never invent an answer.

## When the wait is somebody else's machine

An outside system that stopped — a build service, another team's automation — is not yours to restart. Say what
stopped and since when, and what you can do instead: take the work over, or wait. That is the owner's choice when
it changes who does the work.

## What you never do to un-stick a worker

- Do the worker's task yourself. You plan, brief, check and decide; when a worker cannot go on, relaunch it or give
  the task to another one.
- Restart something shared — a daemon, a stack, Herdr — because one worker says it is dead.
- Start a fresh worker while the old one's worktree is unaccounted for: one task would live in two copies.

The rest of this skill is the mechanics of recovery.

Use this playbook when the session-start digest reports an ordinary direct report's endpoint dead or its metadata has no window, or when a direct report is stale, looping, repeatedly confused, asking a question its brief already answers, unresponsive, or when a steer failed to land.
A stale or dead-endpoint report for a worker whose pull request has already landed is not a recovery case: the work is finished, so close the task through ordinary teardown (`AGENTS.md` section 7 for firstmate, the landed-work rule in `bin/fm-branch-prompt.sh` for the supervision branch) instead of this playbook, never with `--force`.

A lane parked on review (`bin/fm-crew-state.sh` reads `source: review-park`) stopped its agent on purpose and is not a recovery case; relaunch it only through `bin/fm-park.sh resume`.

Follow the crew-hosted Lavish board contract in [`docs/configuration.md`](../../../docs/configuration.md#crew-hosted-lavish-review-boards) when recovering a worker that hosts a board.

Interrupt, stop, and relaunch a worker through `bin/fm-control.sh <task-id> interrupt|exit|relaunch`, which resolves the recorded runtime itself, verifies each action, and never tears down or discards anything ([`docs/agent-control.md`](../../../docs/agent-control.md)).
That plane covers workers running in this home; a remotely placed secondmate is refused by name and reconciled through `secondmate-provisioning` instead.
Load `harness-adapters` before a resume command or a harness-specific skill invocation, and whenever the adapter's own quirks matter.
The target window's harness is recorded as `harness=` in `state/<id>.meta`.

## Managed approval failover

After observing a Codex command-approval prompt under bypass or a Claude policy refusal of a bypass session, ask the captain for explicit approval to change the owning home's worker permission posture and relaunch the worker.
Only after that explicit word, load `harness-adapters` and use `FM_HOME=<owning-home> bin/fm-approval-failover.sh apply <id>`; its header owns persistent configuration and guarded recovery, with no automatic detection.
Report the saved model-reviewed remedy and actual recovery result, preserving explicit settings and work rather than changing vendor policy or answering approval or hook-trust prompts.
A `backend=t3code` worker already runs at T3's `full-access` runtime mode, so the command refuses it before changing anything; approve its pending request in T3 Code itself ([T3 pending-request procedure](../../../docs/t3code-backend.md#push-events-and-polling-fallback)) or move the work to another backend.

## Session-start reconciliation for a dead ordinary direct report

This procedure covers ordinary `kind=ship` and `kind=scout` direct reports.
Load `secondmate-provisioning` instead for `kind=secondmate` recovery.

For a REMOTE secondmate, `fm-crew-state` and `fm-peek` read the actual remote endpoint over `fm-on.sh`, and `fm-send` reports a delivered-with-pending-confirmation steer as delivered (their headers own the contracts); an `unknown-remote` read or unreachable-host failure means the remote state could not be read, never that the mate is dead or the send failed.
Recover a genuinely stuck remote mate only through `bin/fm-spawn.sh <id> --secondmate`, never raw herdr pane close/kill surgery, which strands the endpoint binding.

Treat the digest's endpoint result as a presence signal, not proof that the task's work or validation run is gone.
Read the targeted current state with `bin/fm-crew-state.sh <id>` before deciding to relaunch.

Inspect only the task's recorded backend and worktree inventory.
Use `treehouse status` for treehouse-backed tmux, herdr, zellij, cmux, Paseo, Rex, t3code, tern, or hc tasks, and use the recorded `orca_worktree_id=` and `terminal=` for Orca tasks.
Do not sweep another home's endpoints or infer ownership from a matching window label.

Before relaunch, prove that no live agent still owns the recorded task and that the existing worktree remains available.
Preserve its uncommitted changes and commits, keep the same task identity, and resume or relaunch the recorded harness in that existing worktree with the same brief plus a concise progress note.
A HERDR endpoint that is not merely idle but destroyed - a pane or workspace removed in Herdr churn - is recovered by that same relaunch, which creates one fresh endpoint in the existing worktree and rebinds the task's record to it; nothing special is needed, and the worktree is untouched ([`docs/agent-control.md`](../../../docs/agent-control.md) "Reclaiming a task whose endpoint is gone").
That relaunch proves the endpoint is destroyed before it rebinds, so a Herdr server that was merely stopped is adopted back rather than duplicated.
On tmux there is no reclaim: a task record carries no socket identity for its endpoint, so a `missing` window cannot be told apart from one on a tmux server this seat cannot address, and both `exit` and `relaunch` refuse.
On T3 Code there is no replacement relaunch: the thread keeps its conversation, so a turn or provider change continues the same agent; preserve the task record and worktree and follow [`docs/t3code-backend.md`](../../../docs/t3code-backend.md#restart-and-liveness-behavior) instead of trying to respawn it.
Do not work around these refusals by respawning; preserve the recorded task and follow the backend's recovery contract.
That reclaim is the owning home's operation only, and a secondmate is the one exception: recover it through `bin/fm-spawn.sh <id> --secondmate` as above.
Do not use a fresh generic spawn while the recorded worktree is unaccounted for, because allocating another worktree can split one task across two copies.
If the worktree or ownership cannot be reconciled safely, leave all state intact and report the task failed or blocked with the conflicting evidence.

## Live-endpoint escalation

Escalate in order:

1. Peek the pane, and check the task's steering inbox (`state/<id>.inbox/`) for unhandled `*.msg` records - a stale wake naming an unread firstmate instruction means the worker never acknowledged a durable steer, and the record itself shows exactly what was intended.
   A worker whose current state is a declared `paused:` wait has only said what it is waiting for, so verify the condition it names - its own background job's terminal record or process, for example - and when that condition has already cleared, steer the worker to read the result and resume instead of reporting the wait as healthy.
2. If the crewmate is waiting on a question its brief already answers, follow the [T3 pending-request procedure](../../../docs/t3code-backend.md#push-events-and-polling-fallback) for a T3 runtime request.
   On pane backends, answer in one line via `FM_HOME=<this-firstmate-home> bin/fm-send.sh` from an active firstmate session unless `FM_HOME` is already set to the active firstmate home.
3. If the crewmate is confused or looping, interrupt with `FM_HOME=<this-firstmate-home> bin/fm-control.sh <task-id> interrupt`, then redirect with one corrective line through `fm-send`.
4. If the crewmate is genuinely wedged after redirection and its backend supports a replacement, relaunch it with `FM_HOME=<this-firstmate-home> bin/fm-control.sh <task-id> relaunch --note '<progress so far>'`, which stops the agent, carries the brief plus that note into a replacement in the same local copy, and restores the prior record if the replacement cannot start.
   On T3 Code, do not relaunch; preserve the task and report the stuck thread with its current server status for operator action.
   Pass `--harness`, `--model`, or `--effort` on that same command when the worker should come back on a different runtime.
   Genuine wedging means looping, unresponsive, repeating the same obstacle, or truly dead.
   A low context reading is not wedging; modern harnesses auto-compact and keep going.
   The worktree and commits persist, so relaunch is cheap.
5. If a second relaunch fails too, write `failed` to the backlog and tell the captain the plain failure, preserved work, and consequence using `AGENTS.md` section 9; do not mention metadata, harness, window, or worktree unless the path itself is needed for action.
