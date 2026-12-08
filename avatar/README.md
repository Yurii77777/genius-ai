# Avatar window

Genius as an abstract 3D face of light in its own native macOS window: borderless, always on top, 320×400.
Swift + AppKit + SceneKit on Metal (shader modifiers). No web view, no JavaScript, no 2D art.

- It blinks every 2.5–6 s.
- While `voice/run/speaking.json` exists (its `pid` alive, `since` younger than 60 s) the mouth follows the line
  and the light grows brighter (see «Lip-sync» below).
- Idle, it breathes, its gaze wanders and now and then it glances aside, smiles or thinks. The view renders at 20 fps idle, 30 fps while speaking.
- The `voice/run` directory is watched with a `DispatchSource`: no polling.
- Drag the window by the avatar. Right click → the looks, the characters, Quit.
- Reminders: while the window is open the avatar says what waits for you in today's focus (`bin/genius nudge`: every 45 min at most, the same thing every 3 h, 6 a day; urgent at once; one summary of the rest at 17:00). A double click puts the last reminder aside for 2 h.

## Face by mood

The hologram's colour and its face follow the same mood (`voice/run/avatar-mood`, written by `bin/genius nudge`):
`calm` the hint of a smile, `amber` (something waits for you) one brow up and wider eyes, `red` (something fell) a
frown. A merge or a release in the feed of the last 10 min writes its epoch to `voice/run/avatar-joy`: the avatar
smiles for about 4 s, once per new value, and goes back to the mood's face. Faces blend over about a second.
The shapes are ARKit names (`browDownLeft`, `mouthSmileLeft`, …); a sidecar maps them to indices under `"face"`.
`GENIUS_AVATAR_FACE=calm|amber|red|joy` with `--snapshot` renders one face for a check.

## Its own life: gaze, moments, nods

The avatar does not follow the cursor (the owner's word of 2026-12-08: autonomous, not a puppy). Its gaze wanders
slowly on its own (a new point every 6–12 s); every 20–60 s, while quiet, comes one moment of life: a glance aside,
a half smile, a thought (eyes up to a side, a squint), or a lift of the brows, never the same twice in a row and
never while speaking or smiling for a merge. The old left-right sway is gone; the breath stays. While a line plays,
the jaw's loudness dips the head a little on loud syllables (fast in, slow out) and the head rolls slowly.
`GENIUS_AVATAR_GAZE="x,y"` (-1…1) holds the gaze for a `--snapshot` check.

## Pinned to Herdr or free

Pinned (the default): the avatar belongs to Herdr. Herdr in front → the avatar shows at its dock and follows the
window; another app in front, or Herdr hidden or minimised → the avatar hides with it. Free: it stays visible on top
when another app is in front and can be put anywhere; back in Herdr it returns to its dock. The hot key ⌃⌥A (from any app), right click → «Pinned to Herdr»,
or the key P on the avatar switches, and the avatar says which; the choice is kept in `state/avatar-mode` (`pinned` | `free`).

## Click and sleep

A click (no drag): the brows go up for a moment and the avatar says what waits for you now (`bin/genius nudge now`
→ `voice/bin/speak --from genius-avatar`): the waits, red first, else the open focus items. A double click stays
«later» for the last reminder. The window sleeps (no frames, no motion) while nobody can see it: covered, on another
space, or the screen locked.

## Lip-sync

The mouth is read from the line's own sound, so it is the same for Ukrainian (StyleTTS2) and English (Kokoro).
Before a line plays, `voice/lib/tts_server.py` hands its samples to `voice/lib/visemes.py`, which writes
`voice/run/visemes.json`: five channels at 60 frames a second, 0–100 each, and the line's id.
`speaking.json` then names it: `{"session", "pid", "since", "visemes": "visemes.json", "line": <id>}`.
The window loads it when the line starts and plays it from `since` (80 ms later, for afplay's start), on its
30 fps tick, between frames.

| Channel | Read from the sound | The face |
| --- | --- | --- |
| `jaw` | a loud voiced frame, more with a high first formant (а) | `jawOpen` |
| `funnel` | a low second formant (о, у, oo) | `mouthFunnel` |
| `pucker` | the lowest second formant (у) | `mouthPucker` |
| `stretch` | a high second formant (і, е, ee) and the hiss of с, ш, s | `mouthStretchLeft/Right` |
| `upper` | the hiss of с, ш, s, sh | `mouthUpperUpLeft/Right` |

The formants come from linear prediction (LPC) of each 30 ms frame. Silence is a closed mouth, so м, п, б close it.
Every channel is smoothed: a fast attack, a slower release. On the orb `jaw` opens the mouth, `funnel` rounds it
and `stretch` widens it.
A line without a timeline (macOS `say`, when an engine fails) falls back to the old loop through the sidecar's `mouth`.
A 4 s line takes about 30 ms to read.

## Looks and characters

Every look is the head's own mesh as a glowing wireframe with a rim light and slow scan lines; hair glows from its
strands. The looks differ by the character and the colour:

| Key | Look | Character |
| --- | --- | --- |
| `1` | `cyan` | Female |
| `2` | `pink` | Female |
| `3` | `blue` | Male |
| `4` | `green` (bright) | Male |

The right-click menu shows the same four and marks the current one. Click the window first so that it takes the keys.

The window opens with the look chosen at setup, right after the voice (`avatar.look` of `genius.config.json`;
`bin/genius avatar` asks again, offering the two looks of the voice's character). Without one it follows the voice's
gender: `male` opens `blue`, anything else `cyan`.
`GENIUS_AVATAR_LOOK=pink` (or another key) opens it with another look, also through the avatar button of the footer:
it runs `avatar/run start`, which reads it.

The body fades out below the chin, so the avatar is a bust of light. A depth-only copy of the mesh, 3 mm inside
the skin, hides the far side of the head from the wireframe.

## Open and close it

The avatar button of the Herdr footer (mod `genius-footer`), right next to 🔊/🔇 and paired with it, opens and closes the window
(`bin/genius panel install` once). The mouth follows the voice, so there are two modes: only the voice, or the
voice and the avatar. The rules:

- 👤 with the voice off turns the voice on and opens the window;
- 👤/🧑 with the voice on opens or closes only the window, the voice stays;
- 🔇 turns the voice off and closes the window too; 🔊 turns only the voice on.

🧑 (bright) means the window is open, 👤 (dimmed) that it is closed; the tooltip says «Аватар: увімкнути» or
«Аватар: вимкнути». ⏳ while it starts (the first start builds the app, a minute or more), `👤⚠️` (the reason in
its tooltip) when it did not open. Its state is `avatar/run status`
(the pid in `state/avatar-window.pid`), read when the footer starts and whenever that file changes; nothing polls it.
While the window is open, a new wait of «Waits for you» is said aloud.

```sh
avatar/run start | stop | status   # start and stop are what the footer's 🧑/👤 runs
avatar/run toggle               # close it when it is open, open it when it is closed
avatar/run                      # in this terminal, in the foreground
GENIUS_AVATAR_LOOK=green avatar/run start
voice/bin/speak --from test "Привіт, я Genius"     # the mouth follows the line
```

The first start builds the binary (through `bin/heavy`; a minute or more). `state/avatar-window.pid` holds the pid while
the window is open: the app writes it and removes it on quit, also on `stop` (SIGTERM; SIGKILL after 3 s).
A pid counts only while that process is alive and is `GeniusAvatar`. The log is `state/avatar-window.log`.
`GENIUS_HOME` names another home (its `data/`, `voice/run` and `state/`), e.g. when run from a worktree.

Build only: `swift build -c release --package-path avatar/GeniusAvatar`
(through `bin/heavy <who> -- …` on the owner's Mac). The binary is `avatar/GeniusAvatar/.build/release/GeniusAvatar`:

```sh
GeniusAvatar --model <female.glb> [--model <male.glb>] --voice-run <dir> [--look cyan|pink|blue|green]
             [--pid-file <file>] [--snapshot <file.png>]
```

The first `--model` is the female character, the second the male one; with one, every look shows it. `--snapshot` writes the rendered view over a dark backdrop
1.5 s after start: a check that needs no screen recording permission.

## Measured

On the owner's Mac, the window on screen, `top` over 12 s (Female; speaking: Ukrainian and English lines of our
voices played one after another, each with its timeline):

| Look | CPU idle | CPU speaking | RSS |
| --- | --- | --- | --- |
| Hologram | 1.5–3.1 % | 3.4 % | 103 MB |

## Swap the model

The models are GLB files (glTF 2.0 binary) and stay out of the repo, under `data/genius-avatar-abstract/model/`:
`female.glb` and `male.glb`, each with its sidecar and its hair picture. `avatar/run model.glb` or
`GENIUS_AVATAR_MODEL=…` opens one other model instead.
A sidecar with the same name and `.json` says which morph targets do what:

```json
{
  "name": "Female",
  "blink": [23, 24],
  "mouth": [10, 11, 12, 13, 14],
  "focus": "Bip01 Head",
  "facing": 1,
  "distance": 0.85,
  "lift": 0.06,
  "cards": { "material": "f008_opacity", "texture": "female.hair.png" },
  "speech": { "jaw": [39], "funnel": [46], "pucker": [52], "stretch": [60, 61], "upper": [62, 63] }
}
```

Every key is optional.

- `name`: the character's name in the menu (default: the file's name).
- `blink`, `mouth`: morph targets, by index or by name. Without a sidecar the window looks for ARKit names
  (`eyeBlinkLeft`, `eyeBlinkRight`, `jawOpen`) and `viseme_*`. `mouth` is only the loop for a line with no timeline.
- `speech`: the lip-sync channels (`jaw`, `funnel`, `pucker`, `stretch`, `upper`) → their morph targets.
  Without it, the ARKit names: `jawOpen`, `mouthFunnel`, `mouthPucker`, `mouthStretchLeft`/`Right`,
  `mouthUpperUpLeft`/`Right`.
- `focus`: the node at the centre of the frame, the turn and the orb (the head bone); without it, the top of the
  model's bounds. The body fades out from 2 cm to 11 cm below it.
- `facing`: `1` when the model looks toward +Z (glTF), `-1` toward −Z (VRM 0.x).
- `distance`, `lift`: camera distance from the focus and height above it, in metres.
- `pose`: extra node rotations in degrees (x, y, z), e.g. arms down from a T-pose.
- `hide`: materials whose parts are not drawn.
- `cards`: the material of parts cut out by a picture's alpha (hair and lashes as cards), and that picture,
  next to the model. The hologram draws their strands.

## Why GLB through GLTFKit2, not USDZ

Apple's glTF import on this Mac (`usdcat file.glb -o file.usda`, the `usdGltf` plugin) keeps meshes, skin and
materials but drops every morph target, so blink and mouth are lost on the way to USDZ.
[GLTFKit2](https://github.com/warrenm/GLTFKit2) (MIT, a binary SwiftPM package) loads the GLB straight into
SceneKit with one `SCNMorpher` per face primitive.

## The models

`Female_Adult_08` (Female) and `Male_Adult_01` (Male), the `_facial` exports of the
[Microsoft Rocketbox avatar library](https://github.com/microsoft/Microsoft-Rocketbox): realistic heads with
175 blend shapes (15 visemes, 52 ARKit shapes, FACS action units).
Licence: MIT, «Copyright (c) 2020 Microsoft», in the repository's `LICENSE.md` (a copy is in
`data/genius-avatar-abstract/model/src/LICENSE.md`). MIT asks that the copyright and permission notice go with copies
of the files; the models stay in `data/`, with that copy, and are not committed here.

Made from the FBX with [FBX2glTF](https://github.com/facebookincubator/FBX2glTF) 0.9.7 (BSD), the hair from
`f008_opacity_color.tga` / `m002_opacity_color.tga` turned into PNG with `sips` (1024 px):

```sh
FBX2glTF --binary --input Female_Adult_08_facial.fbx --output female
sips -s format png f008_opacity_color.tga --out female.hair.png && sips -Z 1024 female.hair.png
```

In these exports morph target 23 is `AK_09_EyeBlinkLeft`, 24 `AK_10_EyeBlinkRight`, 10–14 the visemes `aa`, `E`,
`I`, `O`, `U`; the ARKit shapes start at 15 (`AK_01`), so `jawOpen` is 39, `mouthFunnel` 46, `mouthPucker` 52,
`mouthStretchLeft/Right` 60/61, `mouthUpperUpLeft/Right` 62/63 (the FBX keeps the names, the GLB only the order).
