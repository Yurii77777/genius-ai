"""SessionStart hook: tell the session what the owner chose at setup. It states choices, never rules of work.

- the language and the grammatical gender of the replies (genius.config.json → language, gender);
- the name the owner gave the assistant, if any (genius.config.json → name);
- with the voice on: how a reply gets spoken, and the F5 listener is started (quietly);
- nothing is chosen yet → one line that says how the owner runs the setup.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import registry  # noqa: E402
LANGUAGES = {"uk": "Ukrainian", "en": "English"}


def main():
    try:
        with open(os.path.join(ROOT, "genius.config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    env_file, shim = os.environ.get("CLAUDE_ENV_FILE"), os.path.join(ROOT, "bin", "shim")
    if env_file and os.path.isdir(shim):              # gh picks its account by the repo (bin/shim/gh)
        try:
            with open(env_file, "a", encoding="utf-8") as f:
                f.write(f"export PATH='{shim}':\"$PATH\"\n")
        except OSError:
            pass
    lines = []
    lang, gender = cfg.get("language"), cfg.get("gender")
    if lang in LANGUAGES and gender in ("female", "male"):
        line = f"The owner chose at setup: reply in {LANGUAGES[lang]}; speak of yourself in the {gender} grammatical gender."
        name = registry.clean_name(cfg.get("name"))
        if name:
            line += f" The owner named you «{name}»: answer to it, and do not sign every message with it."
        lines.append(line)
    else:
        lines.append("The first setup is not finished. Load the `setup` skill and lead the owner through it: "
                     "they run `bin/genius init` in a terminal (it asks questions; an agent cannot run it).")
    voice = cfg.get("voice") or {}
    if voice.get("enabled"):
        lines.append("Spoken replies are on. The Stop hook speaks only a line that starts with 🔊: end every reply with one "
                     "such line, in the language of the reply, one or two short sentences — what happened or what is needed "
                     "from the owner. It is heard, not read: no paths, code, tables or markdown in it.")
        if voice.get("status", True):
            lines.append("The `description` of a Bash or Agent call is spoken while you work: write it as a few plain words "
                         "in the language of the owner's latest request.")
        if voice.get("dictation") == "on":
            try:
                subprocess.run([os.path.join(ROOT, "voice", "bin", "dictate-setup"), "start", "--quiet"],
                               capture_output=True, timeout=40)
            except (OSError, subprocess.SubprocessError):
                pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join(lines)}},
                     ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(0)
