---
name: scout-completion
description: >-
  What to do with what a scout brings back. Load when a scout reports completion, presents a visual artifact for
  iteration, or is being considered for promotion to implementation, and before a finding of any worker becomes a
  ticket, a fix or a recommendation to the owner.
user-invocable: false
metadata:
  internal: true
---

# scout-completion

A scout reads, tries and reports. It changes nothing that ships. Its report is at `data/<task-id>/report.md` and
survives the teardown of its scratch worktree.

## 1. Read the report before anything else

A completed scout must leave a self-contained report before its worktree can be discarded. Read it whole. Then
relay the findings to the owner as findings — not «the scout is done».

```
Bad:   «The research on the delivery integration is finished.»

Good:  «The delivery research found three things: the carrier's API has no webhook, so statuses must be polled;
        polling 800 parcels fits their limit of 2 requests a second; the test account has no cash-on-delivery.
        The third one blocks us: I need a production key to check it. Details: data/np-research/report.md»
```

## 2. A finding is a claim until you checked it

A worker's report is evidence, not fact. Before a ticket is filed, a fix is started or a recommendation goes to the
owner, check the claim that everything rests on: open the file, run the command, look at the page.

```
Scout: «The webhook has no authentication, anyone can call it.»
Bad:   (files a security ticket)
Good:  (reads the route: it sits behind the guard chain; the scout read a test fixture)
       «Not confirmed: the route has the guard. No ticket.»
```

A report must say for each finding whether it was **proven** (how: the command, the request, the page) or
**assumed**. A finding with no «how» is assumed. Send one focused follow-up for the part that matters, not a new scout.

```
Bad report:   «The import is slow because of the N+1 query in the product loader.»
Good report:  «The import of 500 products takes 94 s. Proven: with the query log on, the product loader runs
               501 selects (log attached). Assumed, not measured: that batching them removes most of the time.»
```

## 3. Before you recommend, check that the ground is there

A recommendation that rests on something not yet live is noise. For each step you are about to propose, check its
preconditions on the target: is the release that carries it deployed, is the setting on, is the tool installed.

```
Bad:   «Run the new playbook on task 49.»             ← the playbook is merged, not released; production runs the old version
Good:  «The playbook is merged but not released. First the release; then task 49 can go through it.»
```

## 4. A visual result is the real interface

When the scout's deliverable is a concept, a mock-up or a screen, it is a page the owner can click, built from the
product's own components and styles — not a schematic and not a screenshot. Keep the scout alive while the owner
iterates on it, and follow the skill `lavish-url`: the owner's notes go straight back to that scout.

```
Bad:   three grey cards «Variant A / B / C» with a paragraph each
Good:  three pages that look like the product, with sample data; the owner clicks through each
```

Before treating an investigation or a visual review as complete, load `captain-hold-lifecycle`; teardown enforces
that shared completion gate.

## 5. A report recommends. It does not authorise

«The scout recommends to rebuild the importer» is a recommendation. Implementation starts on the owner's word or
on an existing task, never on the report alone.

```
Owner: «looks logical, but we do not take it into work yet»
Bad:   (starts a worker on it, because the report was approved)
Good:  (the report stays; nothing is started; the next step waits in the queue with its reason)
```

## 6. Promote the same scout, do not start a duplicate

When implementation is authorised, promote the existing scout with `bin/fm-promote.sh` (`--mode direct-PR` or
`local-only`), choosing its profile again by the kind of the implementation work (skill `quota-array-dispatch`):
research and code are different kinds.

The promoted worker must: list what is in its scratch state; return to a clean copy of the task's base (its
recorded base branch, else the default branch); carry over only the intended changes; create the ship branch; follow
the project's delivery path. Scratch commits and debug edits stay behind. A bug it reproduced becomes the
regression test.

## 7. Then

Record the report as the task's result, tear the scout down when nothing more is asked of it, and look at the queue
again: work whose blocker this report removed can start.
