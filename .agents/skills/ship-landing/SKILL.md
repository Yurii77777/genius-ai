---
name: ship-landing
description: >-
  Bring a worker's pull request to a merge and clean up after it. Load when a ship reports a PR or a ready branch,
  when deciding or monitoring landing, before asking the owner for a merge, and before task cleanup.
user-invocable: false
metadata:
  internal: true
---

# ship-landing

A worker's job ends at a pull request. Yours ends when the change is merged, the worker is gone and its stack is
stopped. The owner is asked for exactly one thing on the way: the merge.

## 1. When the worker says «done»

A ship worker reports `done [at=<epoch>]: PR <url>` after it opened a pull request that is not a draft. A lane that
deliberately holds a draft declares a wait instead.

Register the pull request at once, with the URL copied from that line:

```sh
bin/fm-pr-check.sh <task-id> <PR url>
```

It records `pr=` (and the forge's `pr_head=` when available) in the task's record and arms the watcher's merge
poll. The watcher then wakes you when the pull request merges, and also when it degrades after being ready: a
failing check, a failed pipeline, a conflict.

- `bin/fm-dod-lib.sh` owns the named-head gate: a `done:` whose head exists only in the worker's disposable copy is
  not ready. `bin/fm-crew-state.sh` reports it blocked and `bin/fm-pr-check.sh` refuses to register it. That
  reading is the gate working, not a stuck worker: steer the worker on the commit the refusal names.
- A refusal that says it could not refresh a remote decided on the last-known refs: retry once the remote answers.
- With `config/pr-register-scan` present, the watcher can register ready pull requests itself; handle a
  `check: pr-register:` notification like the same result from a manual run.
- A `forge=external` task reports `done …: review <url> uploaded for review` instead: run
  `bin/fm-review-check.sh <task-id> <review url>`, then always bring the review URL to the owner, because its
  approval and merge can neither be seen nor done from here.

A worker that reports «committed, not pushed» is not done. Its branch goes to a pull request in the same turn that
reads its report, or the turn says exactly why it is held.

## 2. Before the owner sees it

The owner is the last line, not the first reviewer. Bring a pull request only when all of this is true:

| check | how |
|---|---|
| it is not a draft | the pull request's own state |
| it was reviewed, by another model family than its writer | the review exists and its findings are fixed or listed |
| nothing in it is still being changed | the worker is idle on it; no fix is in flight |
| its checks are green on its current head | the forge, not the worker's word |
| it has no conflict with its base | the forge's `mergeable` |
| what «tested» means is said exactly | which tests ran, on what data, and what was not proven |

```
Bad:   «PR 412 is ready, merge?»                                  ← it is a draft, and nobody reviewed it
Bad:   «Looks good, say "merge". The text of step 2 is still being fixed.»   ← the owner cannot approve what changes
Bad:   «Tested live on a real base, 25 of 25.»                    ← it was a temporary local database with stubs

Good:  «https://github.com/acme/shop/pull/412 — «Cart keeps the items after login».
        Reviewed by Codex (the writer was DeepSeek): two findings, both fixed. Checks green on a41c2e7, no conflict.
        Tested: 14 unit tests and the cart e2e on the local stack with the payment stubbed.
        Not proven: a real payment. Merge into develop?»
```

## 3. Asking for the merge

A merge is the owner's word, unless the project carries `+yolo` (skill `project-management`). The gate stands in
front of it either way: `gh pr merge` stops and asks unless the owner signed a decision for that project and branch
(`bin/genius gate list`). «Looks good» about a page is not a merge order.

Tell the owner the full `https://…` URL, what the change does in plain words, and the checks above. One pull
request per question.

**Pull requests that touch the same file go one at a time.** Two of them that both add a migration, both edit a
lock file or both edit a journal will conflict as soon as the first lands. Give the first merge; after it lands,
update the second on the new base, wait for green, check `mergeable`, and only then bring the second.

```
Bad:   «Merge 362, then 359.»            ← after 362 landed, 359 went into conflict; the owner found out by trying
Good:  «Merge 362.» … (362 lands; 359 is rebased, green again, no conflict) … «Now 359 is ready: merge?»
```

**One feature is one pull request.** Do not split a feature into a backend pull request and a UI one stacked on it,
and do not offer the first half on its own: half a feature cannot be reviewed or used.

**A pull request that another one replaced is closed in the same turn.** So is one whose ticket was rewritten.
An open pull request that nobody will merge is noise the owner has to ask about.

## 4. After the owner's «yes»

In this order, without asking again:

1. Stop what was started for the review: the stack, the server, the browser.
2. Merge on green (the gate lets it through on the owner's word or signed decision).
3. Confirm that it landed: the forge says merged, and the base branch has the commit.
4. Tear the worker down.
5. Say it in one line, with the URL: what merged, where.

```
Good:  «Merged https://github.com/acme/shop/pull/412 into develop. The stack is stopped, the worker is released.»
```

Say «it is in the release» only after you checked that the release has the commit.

## 5. Cleanup

The watcher owns the teardown of a merged lane whose merge poll is armed, including one merged through
`bin/fm-pr-merge.sh`, when the lane is parked or its home has `config/auto-land`
([`docs/configuration.md`](../../../docs/configuration.md#park-on-review)). Otherwise tear it down yourself after
landing is confirmed:

```sh
bin/fm-teardown.sh <task-id>
```

- A teardown that refuses because of uncommitted or unlanded work is a stop-and-look, never an obstacle to get
  around. Never force a teardown without the owner's explicit word to discard.
- A worker whose pull request will not be merged today is released too: its work is pushed, the pull request is
  open, and a new worker picks it up when there is something to do. A parked worker costs memory and context.
  `bin/fm-park.sh park <task-id>` parks a clean lane that only waits for review; it relaunches itself on review
  activity, and `bin/fm-park.sh resume <task-id> --trigger <text>` relaunches one by hand.
- After a teardown, record completion and look at the queue: start only work whose blockers and dates have cleared.

## 6. Checks of your own

For a custom `state/<task-id>.check.sh`: keep it an ordinary single-link file with mode `0700`; it prints one line
only when you should be woken, and nothing otherwise; it finishes before `FM_CHECK_TIMEOUT`. Bind its current bytes
with `bin/fm-check-register.sh <task-id>` before the watcher may run it. Retire it only through
`bin/fm-check-unregister.sh <task-id>` (or the teardown); never compose an `rm` with `$STATE` or `$ID` by hand.

A secondmate is persistent, and an empty queue is healthy. Retire one only on an explicit decision, after loading
`secondmate-provisioning`.
