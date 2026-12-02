"""The registry of attached projects: genius.config.json → "projects": [{"name", "path"}]. Empty after a clone.

    bin/genius project list                     the attached projects, and whether each folder is still there
    bin/genius project add <path> [--name n]    attach a folder (the name is the folder's name by default)
    bin/genius project remove <name>            detach: the entry leaves the registry, the folder is not touched
    bin/genius project scan <folder>            the git repos in a folder that are not attached yet
    bin/genius project space <name>             open a Herdr space for the project, in the background (never a second one)
    bin/genius project offer                    the last step of `bin/genius init`: offer to attach projects

The registry holds only a name and a path. It is personal: the file is not in git.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
CONFIG = os.path.join(ROOT, "genius.config.json")


def read(config=CONFIG):
    try:
        with open(config, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        sys.exit(f"⛔ {config} is not valid JSON. Fix it by hand; nothing was changed.")
    if not isinstance(data, dict) or not isinstance(data.get("projects", []), list):
        sys.exit(f"⛔ {config}: «projects» must be a list. Fix it by hand; nothing was changed.")
    return data


def write(data, config=CONFIG):
    tmp = f"{config}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, config)


def real(path):
    return os.path.realpath(os.path.expanduser(path))


def short(path):
    """The path as it is stored: with ~ when it is under the home folder."""
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def is_repo(path):
    return os.path.exists(os.path.join(path, ".git"))


def add(path, name="", config=CONFIG):
    """Attach a folder. Returns (ok, message)."""
    full = real(path)
    if not os.path.isdir(full):
        return False, f"⛔ not a folder: {path}"
    if full == ROOT:
        return False, "⛔ this is the tool's own folder"
    name = (name or os.path.basename(full)).strip()
    if not name or "/" in name:
        return False, f"⛔ a bad name: «{name}»"
    data = read(config)
    projects = data.setdefault("projects", [])
    for p in projects:
        if p.get("name") == name:
            return False, f"⛔ the name «{name}» is taken by {p.get('path')}. Give another one: --name <name>"
        if real(p.get("path", "")) == full:
            return False, f"⛔ this folder is attached already as «{p.get('name')}»"
    projects.append({"name": name, "path": short(full)})
    write(data, config)
    return True, f"✅ attached: {name} → {short(full)}" + ("" if is_repo(full) else "   (not a git repo)")


def remove(name, config=CONFIG):
    data = read(config)
    left = [p for p in data.get("projects", []) if p.get("name") != name]
    if len(left) == len(data.get("projects", [])):
        return False, f"⛔ no project «{name}»"
    data["projects"] = left
    write(data, config)
    return True, f"✅ detached: {name}. Its folder was not touched."


def scan(folder, config=CONFIG):
    """The git repos directly inside `folder` that are not attached yet: [full path]."""
    full = real(folder)
    if not os.path.isdir(full):
        return None
    have = {real(p.get("path", "")) for p in read(config).get("projects", [])}
    out = []
    for entry in sorted(os.listdir(full), key=str.lower):
        path = os.path.join(full, entry)
        if not entry.startswith(".") and os.path.isdir(path) and is_repo(path) and real(path) not in have and real(path) != ROOT:
            out.append(real(path))
    return out


def herdr(*args):
    """(exit code, output) of a herdr-app call; (127, "") when Herdr is not installed."""
    import shutil
    import subprocess
    if not shutil.which("herdr-app"):
        return 127, ""
    try:
        r = subprocess.run(["herdr-app", *args], capture_output=True, text=True, timeout=30)
        return r.returncode, (r.stdout or r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def herdr_spaces():
    """The spaces of the open Herdr window: [{"id", "name", "folder"}], or None when Herdr cannot be read."""
    code, out = herdr("ls")
    if code:
        return None
    try:
        return [s for s in json.loads(out).get("spaces", []) if isinstance(s, dict)]
    except ValueError:
        return None


def space_of(project, spaces):
    """The Herdr space of a project: the space that carries the project's name.
    The folder of a space proves nothing: it is only where its first terminal started."""
    for s in spaces:
        if s.get("name") == project.get("name"):
            return s
    return None


def spaces_in(project, spaces):
    """Other spaces that start in the project's folder: named, so the owner can rename one instead of a new space."""
    full = real(project.get("path", ""))
    return [s for s in spaces if s.get("folder") and real(s["folder"]) == full and s.get("name") != project.get("name")]


def space(name, config=CONFIG):
    """Open a Herdr space for an attached project, in the background. Never makes a second one. (ok, message)"""
    project = next((p for p in read(config).get("projects", []) if p.get("name") == name), None)
    if project is None:
        return False, f"⛔ no project «{name}». Attached: bin/genius project list"
    full = real(project.get("path", ""))
    if not os.path.isdir(full):
        return False, f"⛔ the folder is missing: {project.get('path')}"
    spaces = herdr_spaces()
    if spaces is None:
        return False, ("⛔ Herdr did not answer. Is its window open? (herdr-app status)\n"
                       "   Without Herdr the project works the same; it only has no space of its own.")
    have = space_of(project, spaces)
    if have:
        return True, f"✅ {name} has a space already ({have.get('id')}). Nothing was created."
    near = spaces_in(project, spaces)
    if near:
        names = ", ".join(f"«{s.get('name') or s.get('id')}»" for s in near)
        return False, (f"⛔ no space is called «{name}», but {names} already starts in this folder.\n"
                       f"   Rename it in Herdr to «{name}» to use it, or close it, then run this again. Nothing was created.")
    code, out = herdr("do", "space.new", "--name", name, "--folder", full, "--focus", "false")
    if code:
        return False, f"⛔ Herdr refused to make the space: {out}"
    made = space_of(project, herdr_spaces() or [])
    if not made:
        return False, f"⛔ Herdr answered, but the space is not in its list: {out}"
    return True, f"✅ space «{name}» is open in the background ({made.get('id')}), folder {short(full)}"


def show(config=CONFIG):
    projects = read(config).get("projects", [])
    if not projects:
        print("no project is attached.   Attach one:  bin/genius project add <path>")
        return
    width = max(len(p.get("name", "")) for p in projects)
    wide = max(len(p.get("path", "")) for p in projects)
    spaces = herdr_spaces()
    for p in projects:
        full = real(p.get("path", ""))
        state = "" if os.path.isdir(full) else "   ⛔ the folder is missing"
        where = ""
        if spaces is not None:
            near = spaces_in(p, spaces)
            where = ("   has its space" if space_of(p, spaces)
                     else "   no space of its own; in this folder: " + ", ".join(f"«{s.get('name') or s.get('id')}»" for s in near) if near
                     else "   no space")
        print(f"{p.get('name', ''):<{width}}  {p.get('path', ''):<{wide}}{where}{state}")


def offer(config=CONFIG):
    """After the first setup: offer to attach projects. In a terminal it asks; anywhere else it says how."""
    if read(config).get("projects"):
        print("Attached projects:")
        show(config)
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("No project is attached yet. Attach your working projects:\n"
              "   bin/genius project scan <folder with your repos>     see what is there\n"
              "   bin/genius project add <path>                        attach one")
        return
    print("No project is attached yet.")
    while True:
        try:
            folder = input("Folder with your repos, or the path of one project (empty to finish): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not folder:
            return
        full = real(folder)
        if not os.path.isdir(full):
            print(f"  not a folder: {folder}")
            continue
        if is_repo(full):
            print("  " + add(full, config=config)[1])
            continue
        found = scan(full, config) or []
        if not found:
            print("  no new git repos directly in this folder")
            continue
        for i, path in enumerate(found, 1):
            print(f"  {i}. {short(path)}")
        try:
            pick = input("Which to attach? Numbers with spaces, «all», or empty for none: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        chosen = found if pick == "all" else [found[int(n) - 1] for n in pick.split() if n.isdigit() and 0 < int(n) <= len(found)]
        for path in chosen:
            print("  " + add(path, config=config)[1])


def main():
    a = sys.argv[1:]
    name = ""
    if "--name" in a:
        i = a.index("--name")
        name = a[i + 1] if i + 1 < len(a) else ""
        del a[i:i + 2]
    if a in ([], ["list"]):
        show()
    elif len(a) == 2 and a[0] == "add":
        ok, said = add(a[1], name)
        print(said)
        sys.exit(0 if ok else 1)
    elif len(a) == 2 and a[0] == "remove":
        ok, said = remove(a[1])
        print(said)
        sys.exit(0 if ok else 1)
    elif len(a) == 2 and a[0] == "scan":
        found = scan(a[1])
        if found is None:
            sys.exit(f"⛔ not a folder: {a[1]}")
        for path in found:
            print(short(path))
        if not found:
            print("no new git repos directly in this folder")
    elif len(a) == 2 and a[0] == "space":
        ok, said = space(a[1])
        print(said)
        sys.exit(0 if ok else 1)
    elif a == ["offer"]:
        offer()
    else:
        sys.exit("usage: bin/genius project list | add <path> [--name n] | remove <name> | scan <folder> | space <name>")


if __name__ == "__main__":
    main()
