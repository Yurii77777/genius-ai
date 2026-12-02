---
name: harness-adapters
description: >-
  Start a worker, prove that it started right, talk to it, stop it. Load before spawning or recovering a crewmate or
  secondmate, right after a spawn to verify it, handling a trust dialog, sending a harness-specific skill invocation,
  interrupting or exiting an agent, resuming an exited agent, when an agent program was updated or behaves differently,
  or verifying a new harness adapter.
user-invocable: false
metadata:
  internal: true
---

# harness-adapters

A worker is an agent program in its own terminal. The scripts start, steer and stop it; you never type into its
terminal by hand. Five things go wrong around a start more often than the start itself. Check them every time.

## Before the start

**Which program and model: the script says.** `bin/genius dispatch <task-id> <kind>` chooses and prints the flags
(skill `quota-array-dispatch`). Pass them unchanged.

**Does the repo allow that program?** A repo can carry its own settings for an agent program — an `opencode.json`,
a `.claude/settings.json`, a `.codex/` folder — that lock writes or change the model for anything started inside
it. Look before you spawn.

```
Bad:   (spawns an opencode worker into a repo whose own opencode.json makes every session read-only)
       ← the worker starts, «works», and cannot write a line
Good:  (sees the repo's opencode.json denies edits) bin/genius dispatch off opencode -- this repo locks it
       → the chain gives the next profile for this task; then: bin/genius dispatch on opencode
```

## After the start: prove it, do not assume it

A successful launch reply means a terminal was created. It does not mean the program started, read its brief, or
runs the model you asked for.

| prove | how |
|---|---|
| the worker exists and where | `bin/fm-crew-state.sh <task-id>`; the task's record `state/<task-id>.meta` (`window=`, `worktree=`) |
| it is processing the brief | `bin/fm-peek.sh <task-id>`: its screen shows work on the task, not a prompt, a trust question or an error |
| it runs the model that was chosen | the record's `model=` against what the program's own screen shows |
| the program's version did not change under you | the record's `<program>_version=` against the version it had when it last worked |

```
Bad:   «Spawned the worker on kimi-k3.»                         ← the record says so; the program's footer says another model
Good:  (peeks) the footer shows the free default model, not kimi-k3. The program was updated yesterday
       (1.19.6 → 2.4.1) and now ignores the model flag at an interactive start.
       «opencode changed behaviour with its update: it ignores the chosen model. I switched it off for now
        (bin/genius dispatch off opencode -- ignores --model since 2.4.1). Do you want it back on 1.19.6?»
       ← a downgrade is an install: the owner's «yes» first
```

A trust dialog or a permission question on the worker's screen is handled through this skill's references and the
scripts, and it is complete only when the screen shows the worker processing its instructions.

**Tell the owner where it is.** One line: the project, the task, the space and tab it shows in.

```
Bad:   «Started.»                                   ← the owner looks for a new space and finds none
Good:  «Started cart-total-fix in the space «shop», tab 2, on DeepSeek.»
```

## When the start fails

Read the refusal. `bin/fm-spawn.sh` says exactly what is missing — a dispatch record, a brief, a backlog item, a
clean worktree — and the fix is in the line.

**Never do by hand what the spawn was meant to do.** No hand-made terminal, no hand-typed launch command, no «I
will just do the task myself». A worker started around the scripts has no record: nothing watches it, nothing
counts it, and nothing cleans up after it.

```
Bad:   (the spawn refused; opens a terminal with hc and types the launch command)
Good:  (reads the refusal: «no recorded dispatch resolution») bin/genius dispatch <task-id> code → spawn again
```

## Talking to a worker

- Text for the worker goes through `bin/fm-send.sh`. It becomes a record in the task's inbox; the worker's terminal
  only gets a doorbell line.
- **A message is delivered when the worker acknowledged it**, not when you sent it: an unread record stays in
  `state/<task-id>.inbox/`, and the watcher rings again. A worker that ignores two steers is not «thinking»: follow
  the skill `stuck-crewmate-recovery`.
- Stop, interrupt and relaunch go only through `bin/fm-control.sh <task-id> interrupt|exit|relaunch`. Never type an
  interrupt key or an exit command as text: it becomes chat the worker reasons about.

```
Bad:   bin/fm-send.sh <task-id> "stop and exit"            ← the worker reads it as a request and answers it
Good:  bin/fm-control.sh <task-id> interrupt
```

## Which programs

The scripts know many agent programs; each has its own reference under `references/harness/`. An install uses
few. Only a program that `bin/fm-harness.sh` verifies is dispatched; for the rest, the rule below holds.

The rest of this skill is the router to the references.

This is the one skill, trigger, and routing owner for harness-specific Firstmate operations.
Load this router first, then exactly the common reference and one harness reference selected below.
When an action spans rows, load the union once rather than every reference.
Files under `references/` are resources of this skill, not additional catalogued skills.

## Path contract

The skill directory is the directory containing this `SKILL.md`.
Resolve on-demand reference links and relative links to their executable, documentation, or sibling-skill owners against the skill directory, including links named by a nested reference.
Operational paths keep the context named by their owner: `config/` and active-home settings belong to the active Firstmate home, `state/` belongs to that home, and project settings such as `.claude/settings.json` belong to the target project.

## Non-negotiable safety

Never dispatch a crewmate or secondmate on an unverified adapter.
If `config/crew-harness` or `config/secondmate-harness` names one, tell the captain under `../../../AGENTS.md` section 9 that the requested worker runtime is not verified, use firstmate's own verified runtime for current work, and ask only whether to verify the requested runtime for future work.
Do not pause current work for that choice.

On `unknown`, ask the captain instead of guessing.
A current captain override beats detection, while a per-task override governs only that dispatch.
For recovery and control, use the exact `harness=` in `state/<id>.meta`; never infer it from a model or provider.

Deliver lifecycle actions only through `../../../bin/fm-control.sh <task-id> interrupt|exit|relaunch`.
Never type an interrupt key or exit command through `fm-send`, where routing-marked lifecycle text becomes chat.
Trust handling is complete only when inspection proves the target started processing its instructions; delivery success alone is not proof.
Muse, Gemini, Devin, Command Code, Polytoken, Cortex, Kiro, and Hermes are verified only for crewmate and scout work, never a secondmate or primary.

## Detection

`../../../bin/fm-harness.sh` prints firstmate's own harness from verified environment markers and process ancestry, and owns how they combine.
A marker names its harness, but a structural ancestor of a different harness outranks it, because a marker is ordinary environment state a child or a multiplexer can retain while ancestry is what proves who owns the process tree.
Only `FM_PI_HARNESS=pi-signed` at the launch boundary together with `PI_CODING_AGENT=true` selects Pi-signed; shared unmarked launcher ancestry remains Pi.
omp publishes no marker of its own; `FM_OMP_HARNESS=omp` is Firstmate's launch marker and the anchored identity in `bin/fm-omp-process-lib.sh` (process name `omp`, or `bun` running the omp launcher) is its ancestry evidence, as `references/harness/omp.md` records.
`../../../bin/fm-spawn.sh` owns worker marker establishment, while the README launch command owns the signed-primary boundary.
`../../../bin/fm-harness.sh crew` resolves `config/crew-harness`, where absent or `default` means firstmate's own harness.
[`docs/configuration.md`](../../../docs/configuration.md#choose-the-secondmate-harness) owns secondmate pin resolution, including per-mate overrides; [`bin/fm-harness.sh`](../../../bin/fm-harness.sh) owns the resolver commands.
`../../../bin/fm-spawn.sh` re-resolves on every spawn, and an explicit per-spawn argument wins for that spawn.
A new adapter's verified marker and command name must land in `../../../bin/fm-harness.sh`.

## Operation-to-reference matrix

Every emitted plan appends the selected or recorded harness reference after the named common references.
The `harness-adapter-routing-v1` object is the machine-readable and human-visible selection contract: choose the operation, choose the scenario within it, then append the selected harness reference.
`default` is the normal scenario when no narrower scenario applies.
Kimi establishes its unsupported primary boundary in its selected harness reference; Muse and Gemini follow Non-negotiable safety above.
A new tool remains undispatchable until the `verify` plan, its harness entry, every named owner, and the live checks land.

```json harness-adapter-routing-v1
{
  "operations": {
    "start": {
      "default": ["references/common/dispatch.md", "references/common/model-and-effort.md"],
      "trust-dialog": ["references/common/control-and-recovery.md"]
    },
    "trust": {"default": ["references/common/control-and-recovery.md"]},
    "skill": {"default": ["references/common/control-and-recovery.md"]},
    "interrupt": {"default": ["references/common/control-and-recovery.md"]},
    "exit": {"default": ["references/common/control-and-recovery.md"]},
    "resume": {"default": ["references/common/control-and-recovery.md"]},
    "recovery": {
      "default": ["references/common/control-and-recovery.md"],
      "replacement-profile": ["references/common/control-and-recovery.md", "references/common/dispatch.md", "references/common/model-and-effort.md"],
      "secondmate": ["references/common/control-and-recovery.md", "references/common/primary-hooks.md"],
      "replacement-secondmate": ["references/common/control-and-recovery.md", "references/common/dispatch.md", "references/common/model-and-effort.md", "references/common/primary-hooks.md"]
    },
    "primary": {"default": ["references/common/primary-hooks.md"]},
    "model-effort": {
      "default": ["references/common/model-and-effort.md"],
      "configured-profile": ["references/common/model-and-effort.md", "references/common/dispatch.md"]
    },
    "verify": {"default": ["references/common/dispatch.md", "references/common/control-and-recovery.md", "references/common/primary-hooks.md", "references/common/model-and-effort.md"]}
  },
  "harnesses": {
    "claude": "references/harness/claude.md",
    "codex": "references/harness/codex.md",
    "opencode": "references/harness/opencode.md",
    "pi": "references/harness/pi.md",
    "pi-signed": "references/harness/pi.md",
    "grok": "references/harness/grok.md",
    "kimi": "references/harness/kimi.md",
    "cursor": "references/harness/cursor.md",
    "gemini": "references/harness/gemini.md",
    "muse": "references/harness/muse.md",
    "rovo": "references/harness/rovo.md",
    "omp": "references/harness/omp.md",
    "agy": "references/harness/agy.md",
    "devin": "references/harness/devin.md",
    "commandcode": "references/harness/commandcode.md",
    "polytoken": "references/harness/polytoken.md",
    "cortex": "references/harness/cortex.md",
    "kiro": "references/harness/kiro.md",
    "hermes": "references/harness/hermes.md"
  }
}
```
