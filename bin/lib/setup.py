"""The questions of the first setup. Each one can be asked again later; an answer changes only its own setting.

    bin/genius init                 everything in order: knowledge base → voice → avatar → name → style → projects
    bin/genius voice                voice or text only, the language and the voice (female / male), dictation,
                                    then the avatar of that voice
    bin/genius avatar               the avatar's look: two colours of the voice's character (female or male)
    bin/genius name [<name>|none]   the name the owner gives the assistant (optional)
    bin/genius style [<name>|default]   the manner of the replies: Claude Code's own, or a style of this repo

It asks in a terminal. Nothing is downloaded before it shows the size, the memory it needs, and gets a «yes».
The answers go to genius.config.json (language, gender, avatar, name, voice; bin/lib/registry.py) and .claude/settings.local.json (outputStyle).
Both files are personal and are not in git.
"""
import json
import os
import platform
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
VOICE = os.path.join(ROOT, "voice")
LOCAL = os.path.join(ROOT, ".claude", "settings.local.json")
STYLES = os.path.join(ROOT, ".claude", "output-styles")
GB = 1024 ** 3
PERSONAS = [("uk", "female", "Українська · жіночий"), ("uk", "male", "Українська · чоловічий"),
            ("en", "female", "English · female"), ("en", "male", "English · male")]
# The avatar window's looks (avatar/run, GENIUS_AVATAR_LOOK): two of the female character, two of the male one.
AVATARS = {"female": [("cyan", "Cyan"), ("pink", "Pink")], "male": [("blue", "Blue"), ("green", "Bright green")]}
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(VOICE, "lib"))
import registry  # noqa: E402


def tty():
    return sys.stdin.isatty() and sys.stdout.isatty()


def ask(question, allowed, default=""):
    """One answer out of `allowed` (lower case). Empty → the default. Ctrl-C or the end of input → the default."""
    while True:
        try:
            said = input(question + " ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return default
        if not said and default:
            return default
        if said in allowed:
            return said
        print("  " + " / ".join(allowed))


def gb(n):
    return f"{n / GB:.1f} GB"


def save(**changes):
    registry.save(**changes)


# ---------------------------------------------------------------- voice

def cost(report):
    """(bytes to download, RAM needed, fits) of a doctor report."""
    return report["download_bytes"], report["ram_needed"], report["fits"]["disk"] and report["fits"]["ram"]


def choose_persona(with_sound):
    print()
    for i, (lang, gender, label) in enumerate(PERSONAS, 1):
        print(f"  {i} — {label}")
        wav = os.path.join(VOICE, "sounds", f"{lang}-{gender}.wav")
        if with_sound and os.path.exists(wav):
            try:
                subprocess.run(["/usr/bin/afplay", wav], timeout=60)
            except (OSError, subprocess.SubprocessError, KeyboardInterrupt):
                pass
    pick = ask("Which one? 1–4:", ["1", "2", "3", "4"], "1")
    lang, gender, label = PERSONAS[int(pick) - 1]
    save(language=lang, gender=gender)
    print(f"  ✅ {label}")
    avatar(gender)
    return lang


# ---------------------------------------------------------------- avatar

def avatar(gender=None):
    """The avatar's look, out of the two of the voice's character. Saved as avatar.look; avatar/run opens with it."""
    gender = gender or registry.read().get("gender") or "female"
    looks = AVATARS.get(gender, AVATARS["female"])
    print("\n— Avatar —")
    print("Genius's face in its own window (the 🧑 button of the Herdr footer). The "
          + ("male" if gender == "male" else "female") + " face of your voice, as a hologram:")
    for i, (_, label) in enumerate(looks, 1):
        print(f"  {i} — {label}")
    pick = ask(f"Which one? 1–{len(looks)}   [1]:", [str(i) for i in range(1, len(looks) + 1)], "1")
    look, label = looks[int(pick) - 1]
    save(avatar={"look": look})
    print(f"  ✅ avatar: {label}. Change it later:  bin/genius avatar   ·   in the window: keys 1–4 or a right click")


def voice():
    import doctor
    full = doctor.report(["uk", "en"], True, False)
    m = full["machine"]
    arm = m["arch"] == "arm64"
    print("\n— Voice —")
    print(f"This Mac: {m['chip']}, RAM {gb(m['ram'])}, free disk {gb(m['disk_free'])}"
          + (", sound MUTED" if m["audio"]["muted"] else ""))
    print("The voice runs on this Mac only: no cloud, no account. What it costs:")
    for lang, name in (("uk", "Ukrainian"), ("en", "English")):
        size, ram, _ = cost(doctor.report([lang], False, False))
        print(f"  spoken replies, {name:<10} download {gb(size):>7}   RAM while it speaks ≈ {gb(ram)}")
    whisper = json.load(open(os.path.join(VOICE, "manifest.json"), encoding="utf-8"))["components"]["whisper"]
    print(f"  dictation with F5 (Whisper)  download up to {gb(whisper['size'])}   RAM while it listens ≈ {gb(whisper['ram'])}"
          + ("" if arm else "   — not for this Mac (Apple silicon only)"))
    print("  (a file that is already in the Hugging Face cache is not downloaded again)")
    blockers = [c for c in m["system"] if c["blocker"] and not c["ok"]]
    for c in blockers:
        print(f"  ⛔ {c['name']}: {c['fix']}")
    if blockers:
        print("The voice cannot be installed until the lines above are fixed. Text only for now.")
        choose_persona(False)
        save(voice={"enabled": False})
        return
    if ask("\n1 — voice and text   2 — text only   [2]:", ["1", "2"], "2") == "2":
        choose_persona(False)
        save(voice={"enabled": False})
        print("  ✅ text only. Turn the voice on later:  bin/genius voice")
        return
    if m["audio"]["muted"]:
        print("  The sound of this Mac is muted: turn it on to hear the four samples.")
    lang = choose_persona(True)
    dictation = arm and ask("Dictation with F5 (your speech → text at the cursor)?  1 — yes   2 — no   [2]:", ["1", "2"], "2") == "1"
    plan = doctor.report([lang], dictation, False)
    size, ram, fits = cost(plan)
    print(f"\nTo download now: {gb(size)}.   RAM while it works: ≈ {gb(ram)}.   Free disk: {gb(m['disk_free'])}.")
    if not fits:
        print("  ⛔ Not enough disk or memory on this Mac for that. Text only; nothing was downloaded.")
        save(voice={"enabled": False})
        return
    if ask("Install now?  1 — yes   2 — not now   [2]:", ["1", "2"], "2") == "2":
        save(voice={"enabled": False})
        print("  Nothing was downloaded. Later:  bin/genius voice")
        return
    done = subprocess.run([os.path.join(VOICE, "bin", "install"), "--lang", lang] + (["--dictation"] if dictation else []))
    if done.returncode:
        save(voice={"enabled": False})
        print("  ⛔ The install did not finish. The voice stays off. See what is missing:  voice/bin/doctor")
        return
    save(voice={"enabled": True, "status": True, "dictation": "on" if dictation else "skipped"})
    subprocess.run([os.path.join(VOICE, "bin", "speak"), "test"])
    heard = ask("Do you hear the voice?  1 — yes   2 — no   [1]:", ["1", "2"], "1") == "1"
    save(voice={"confirmed": heard})
    if not heard:
        print("  Check the volume and the output device, then:  voice/bin/speak test   ·   voice/bin/doctor")
    if dictation:
        print("\nF5 needs four macOS permissions. This starts the listener and shows what is missing, each with its fix:")
        subprocess.run([os.path.join(VOICE, "bin", "dictate-setup"), "start"])
        print("  After you grant them:  voice/bin/doctor --dictation   ·   self-test:  voice/bin/dictate-test")
    print("  ✅ voice on. In Claude Code:  «sound off» / «sound on»  turns it off and on.")


# ---------------------------------------------------------------- name

def set_name(raw):
    """Save the name (cleaned: one line, at most registry.NAME_MAX characters). Empty or «none» → no name."""
    name = "" if raw.strip().lower() in ("none", "-") else registry.clean_name(raw)
    save(name=name)
    return f"✅ name: {name}. It works from the next Claude Code session in this folder." if name else "✅ no name."


def name(arg=None):
    if arg is not None:
        print(set_name(arg))
        return
    current = registry.clean_name(registry.read().get("name"))
    print("\n— Name —")
    print("The owner may give the assistant a name; it answers to it. Optional.")
    try:
        if current:
            said = input(f"Name now: {current}. Enter keeps it, a new name changes it, «none» removes it: ")
        else:
            said = input("A name for the assistant (Enter — no name): ")
    except (EOFError, KeyboardInterrupt):
        print()
        return
    if said.strip() or not current:
        print("  " + set_name(said))
    else:
        print(f"  ✅ name: {current}")


# ---------------------------------------------------------------- style

def styles():
    """[(name, description)] of the output styles that ship in this repo."""
    out = []
    for fn in sorted(os.listdir(STYLES)) if os.path.isdir(STYLES) else []:
        if not fn.endswith(".md"):
            continue
        with open(os.path.join(STYLES, fn), encoding="utf-8") as f:
            head = f.read(2000)
        name = re.search(r"^name:\s*(.+)$", head, re.M)
        about = re.search(r"^description:\s*(.+)$", head, re.M)
        out.append((name.group(1).strip() if name else fn[:-3], about.group(1).strip() if about else ""))
    return out


def set_style(name, local=LOCAL):
    """Write (or, for «default», remove) outputStyle in the personal settings of this folder. Other keys stay."""
    try:
        with open(local, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    except ValueError:
        return f"⛔ {local} is not valid JSON. Fix it by hand; nothing was changed."
    if name == "default":
        data.pop("outputStyle", None)
    else:
        data["outputStyle"] = name
    os.makedirs(os.path.dirname(local), exist_ok=True)
    tmp = f"{local}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, local)
    return f"✅ style: {name}. It works from the next Claude Code session in this folder."


def style(arg=""):
    known = styles()
    if arg:
        match = [n for n, _ in known if n.lower() == arg.lower()]
        if arg.lower() != "default" and not match:
            sys.exit("⛔ no such style. Known: default, " + ", ".join(n for n, _ in known))
        print(set_style(match[0] if match else "default"))
        return
    print("\n— Style of the replies —")
    print("  1 — default: Claude Code's own manner")
    for i, (name, about) in enumerate(known, 2):
        print(f"  {i} — {name}: {about}")
    pick = ask(f"Which one? 1–{len(known) + 1}   [1]:", [str(i) for i in range(1, len(known) + 2)], "1")
    print("  " + set_style("default" if pick == "1" else known[int(pick) - 2][0]))


def main():
    a = sys.argv[1:]
    if a and a[0] == "style" and len(a) == 2:
        return style(a[1])
    if a and a[0] == "name" and len(a) == 2:
        return name(a[1])
    if not tty():
        sys.exit("This step asks questions: run it in a terminal, not through an agent.\n"
                 f"   cd {ROOT} && bin/genius {' '.join(a) or 'init'}")
    if platform.system() != "Darwin":
        sys.exit("⛔ macOS only.")
    if a == ["voice"]:
        voice()
    elif a == ["name"]:
        name()
    elif a == ["style"]:
        style()
    elif a == ["avatar"]:
        avatar()
    elif a == ["init"]:
        voice()
        name()
        style()
    else:
        sys.exit("usage: bin/genius voice | avatar | name [<name>|none] | style [<name>|default]")


if __name__ == "__main__":
    main()
