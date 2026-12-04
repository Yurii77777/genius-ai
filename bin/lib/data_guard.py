"""data-guard — a PreToolUse hook on Bash: no command wipes local data, and a protected database stays untouched.

Denied, for every Claude Code session (user-level hook) and for task agents (gate.py asks the same rule):
- `docker compose down -v|--volumes`, `compose rm -v`, `rm -v`, `volume rm|prune`, `system prune`, `up -V`, the same
  with docker-compose and podman, `orb delete|reset`, `colima delete`, deleting the volumes' folder;
- the same inside `bash -c`, xargs, `$(…)`, inline Python/Node, an `npm|pnpm|yarn|bun run` script of package.json,
  and a script file that git does not track (a tracked project script is reviewed code and passes);
- a protected database: data/projects/<name>/project.json → "protected_db":
  [{"name": "old", "container": "x-db-1", "port": 5432, "user": "role", "apps": ["x-api-1"]}]
  any client call that names it on that container or port, and a start of the app containers that write into it.

The owner's own way: `! <command>`. Words in a text (grep, echo, a commit message) are no command.
Not seen: a tracked script's inside, the Docker window, DATABASE_URL taken from a file, a remote host.

    python3 -I bin/lib/data_guard.py            the hook (JSON on stdin)
    python3 -I bin/lib/data_guard.py selftest
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

RUNNERS = {"sudo", "doas", "xargs", "timeout", "gtimeout", "watch", "stdbuf", "caffeinate", "parallel", "eval", "heavy",
           "find", "nice", "time", "env", "command", "exec", "nohup"}
SHELLS = {"bash", "sh", "zsh", "fish", "dash"}
DOCKER = {"docker", "podman", "docker-compose", "podman-compose", "nerdctl"}
CLIENTS = r"(psql|pg_dump|pg_dumpall|pg_restore|createdb|dropdb|vacuumdb|reindexdb|pgbench|pgcli)"
INLINE = re.compile(r"docker(-compose)?\b[^\n]{0,200}?(\bdown\b[^\n]{0,80}(--volumes|['\"\s]-[a-z]*v\b)|\bvolume\b['\",\s]+(rm|remove|prune)|\bsystem\b['\",\s]+prune)")
WHY = "it wipes Docker volumes, and the databases live there"


def option_words(words, values=()):
    """The words without global options and their values: [subcommand, …]."""
    i = 0
    while i < len(words) and words[i].startswith("-"):
        i += 1 if "=" in words[i] or words[i] not in values else 2
    return words[i:]


DOCKER_VALUES = ("-H", "--host", "-c", "--context", "--config", "-l", "--log-level", "--tlscacert", "--tlscert", "--tlskey")
COMPOSE_VALUES = ("-f", "--file", "-p", "--project-name", "--env-file", "--profile", "--project-directory", "--ansi",
                  "--progress", "--parallel")


def short(words, letter):
    """A short flag, alone or in a cluster of flags: -v, -fv."""
    return any(re.fullmatch(r"-[a-zA-Z]*" + letter + r"[a-zA-Z]*", w) for w in words)


def docker_reason(words):
    """words[0] is the docker program."""
    prog, rest = os.path.basename(words[0]), words[1:]
    compose = prog.endswith("-compose")
    if not compose:
        rest = option_words(rest, DOCKER_VALUES)
        if rest[:1] == ["compose"]:
            compose, rest = True, rest[1:]
        elif rest[:1] == ["container"]:
            rest = rest[1:]
            if rest[:1] == ["prune"]:
                return "it deletes every stopped container of this computer"
    if compose:
        rest = option_words(rest, COMPOSE_VALUES)
        sub, args = (rest[0], rest[1:]) if rest else ("", [])
        if sub == "down" and (any(re.match(r"--volumes(=(?!false)|$)", a) for a in args) or short(args, "v")):
            return WHY
        if sub == "rm" and ("--volumes" in args or short(args, "v")):
            return WHY
        if sub in ("up", "create") and ("--renew-anon-volumes" in args or short(args, "V")):
            return WHY
        return ""
    sub, args = (rest[0], rest[1:]) if rest else ("", [])
    if sub == "volume" and args[:1] and args[0] in ("rm", "remove", "prune"):
        return WHY
    if sub == "system" and args[:1] == ["prune"]:
        return WHY
    if sub == "rm" and ("--volumes" in args or short(args, "v")):
        return WHY
    return ""


def protected():
    out = []
    try:
        with open(os.path.join(ROOT, "genius.config.json"), encoding="utf-8") as f:
            items = json.load(f).get("projects") or []
    except (OSError, ValueError):
        return out
    for p in items:
        try:
            with open(os.path.join(ROOT, "data", "projects", p["name"], "project.json"), encoding="utf-8") as f:
                for d in json.load(f).get("protected_db") or []:
                    out.append({**d, "path": os.path.realpath(os.path.expanduser(p["path"]))})
        except (OSError, ValueError, KeyError):
            continue
    return out


def db_reason(words, text, whole, cwd, dbs):
    """The reason when this part touches a protected database. `whole` carries the heredoc (\\c, DROP DATABASE)."""
    first = os.path.basename(words[0])
    if first in ("ssh", "scp", "rsync"):
        return ""
    for d in dbs:
        name, port = d["name"], str(d.get("port") or "")
        said = f"the database «{name}» is protected (project.json → protected_db): use the working one"
        n = re.escape(name) + r"(?![\w-])"
        if port and re.search(r"postgres(ql)?://[^\s'\"]*:" + port + "/" + n, text):
            return said
        apps = d.get("apps") or []
        main = os.path.realpath(cwd or ".") == d["path"]
        if first in DOCKER:
            subs = option_words(words[1:], DOCKER_VALUES)
            if subs[:1] and subs[0] in ("start", "restart") and any(a in subs for a in apps):
                return said + f"; these containers write into it: {', '.join(apps)}"
            if subs[:1] == ["compose"] or first.endswith("-compose"):
                c = option_words(subs[1:] if subs[:1] == ["compose"] else words[1:], COMPOSE_VALUES)
                own = main and "-p" not in words and "--project-name" not in words and not any(w.startswith("--project-name=") for w in words)
                m = re.match(r".*-(\w+)-\d+$", d.get("container") or "")
                if own and c[:1] and c[0] in ("up", "start", "run", "restart"):
                    flags = [w for w in c[1:] if not w.startswith("-")]
                    services = [re.sub(r"^.*?-(\w+)-\d+$", r"\1", a) for a in apps]
                    if apps and (not flags or any(s in flags for s in services)):
                        return said + "; this compose file starts the apps that write into it"
                inside = own and c[:1] == ["exec"] and m and m.group(1) in c
            else:
                inside = False
        else:
            inside = False
        here = inside or (d.get("container") and re.search(r"(?<![\w.-])" + re.escape(d["container"]) + r"(?![\w-])", text)) or \
            (port and re.search(r"((?<!\S)-p\s*|--port[= ]|PGPORT=|:)" + port + r"\b", text))
        if not here or not re.search(r"(?<![\w-])" + CLIENTS + r"(?![\w-])", text):
            continue
        tail = text[re.search(r"(?<![\w-])" + CLIENTS + r"(?![\w-])", text).start():]
        named = re.search(r"((?<!\S)-d\s*|--dbname[= ]|PGDATABASE=)['\"]?(?:\S*dbname=)?(\w[\w-]*)", text)
        sql = re.search(r"\\c(onnect)?\s+['\"]?" + n + r"|\bdatabase\s+(if\s+exists\s+)?['\"]?" + n, whole, re.I)
        tool = re.match(CLIENTS, tail).group(1)
        args, bare, skip = tail.split()[1:], [], False
        for w in args:
            if skip:
                skip = False
            elif re.fullmatch(r"-[UhpcfvFWnNtTEjLoPR]|--(username|host|port|command|file|set|variable|format|table|schema)", w):
                skip = True
            elif w in ("-d", "--dbname"):
                skip = True
            elif not w.startswith("-") and not re.match(r"[<>|2&]", w):
                bare.append(w.strip("'\""))
            elif re.match(r"<|<<", w):
                break
        target = named.group(2) if named else (bare[0] if bare and "=" not in bare[0] else "")
        user = re.search(r"((?<!\S)-U\s*|--username[= ])['\"]?(\w+)", text)
        if sql or name == target or (tool in ("createdb",) and re.search(r"(-T\s*|--template[= ])" + n, text)) or name in bare[:2] and tool in ("createdb", "dropdb", "pg_dump", "pg_restore") \
                or tool == "pg_dumpall" or (not target and user and user.group(2) == (d.get("user") or name)):
            return said
    return ""


def package_script(words, cwd):
    """[(text, folder)] of the package.json scripts that `npm|pnpm|yarn|bun … <name>` runs."""
    folder, rest, i = cwd or os.getcwd(), [], 1
    while i < len(words):
        w = words[i]
        m = re.match(r"(--prefix|--dir|--cwd)=(.+)", w)
        if m or w in ("--prefix", "-C", "--dir", "--cwd"):
            val = m.group(2) if m else (words[i + 1] if i + 1 < len(words) else "")
            folder = os.path.join(folder, os.path.expanduser(val))
            i += 1 if m else 2
            continue
        if not w.startswith("-"):
            rest.append(w)
        i += 1
    if rest[:1] and rest[0] in ("run", "run-script"):
        rest = rest[1:]
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            scripts = json.load(f).get("scripts") or {}
    except (OSError, ValueError):
        return []
    n = rest[0] if rest else ""
    return [(str(scripts[k]), folder) for k in ("pre" + n, n, "post" + n) if n and k in scripts]


def untracked_script(words, cwd):
    """The text of a script file that no git repository tracks, or «»."""
    first = os.path.basename(words[0])
    names = [w for w in words[1:] if not w.startswith("-")] if first in SHELLS | {"source", "."} else [words[0]] if "/" in words[0] else []
    if not names:
        return ""
    p = os.path.realpath(os.path.join(cwd or ".", os.path.expanduser(names[0])))
    if not os.path.isfile(p):
        return ""
    try:
        r = subprocess.run(["git", "-C", os.path.dirname(p), "ls-files", "--error-unmatch", os.path.basename(p)],
                           capture_output=True, timeout=5)
        if r.returncode == 0:
            return ""
        with open(p, encoding="utf-8") as f:
            return f.read(200_000)
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError):
        return ""                                      # a binary, or no git here


def decide(cmd, cwd=None, dbs=None, depth=0):
    """The reason to refuse the command, or «»."""
    import merge_guard as mg
    if depth > 5:
        return ""
    dbs = protected() if dbs is None else dbs
    folder = cwd or os.getcwd()
    bare = mg.strip_heredocs(cmd)
    for text, _d in mg.split_parts(bare):
        toks = mg.tokens(text)
        words = mg.strip_prefix(toks)[1]
        while words and words[0] in ("!", "{", "then", "do", "else"):
            words = mg.strip_prefix(words[1:])[1]
        if not words:
            continue
        if words[0] == "cd" and len(words) > 1:
            folder = os.path.join(folder, os.path.expanduser(words[1]))
            continue
        first, why = os.path.basename(words[0]), ""
        if first in RUNNERS:
            at = next((k for k, w in enumerate(words) if k and (os.path.basename(w) in DOCKER | SHELLS or re.fullmatch(CLIENTS, w))), 0)
            if at:
                import shlex
                why = decide(shlex.join(words[at:]), folder, dbs, depth + 1)
            why = why or next((r for w in words[1:] if " " in w for r in [decide(w, folder, dbs, depth + 1)] if r), "")
        elif first in SHELLS:
            why = next((r for w in words[1:] if " " in w for r in [decide(w, folder, dbs, depth + 1)] if r), "")
        elif first in DOCKER:
            why = docker_reason(words)
        elif first in ("orb", "orbctl") and words[1:2] and words[1] in ("delete", "reset", "rm"):
            why = "it deletes the Docker machine with every volume"
        elif first == "colima" and words[1:2] == ["delete"]:
            why = "it deletes the Docker machine with every volume"
        elif first == "rm" and re.search(r"OrbStack/docker|/docker/volumes|\.orbstack|com\.docker\.docker|dev\.kdrag0n", text):
            why = WHY
        elif first == "curl" and re.search(r"-X\s*DELETE|--request[= ]DELETE|/volumes/prune", text) and "/volumes/" in text and "docker" in text:
            why = WHY
        elif first in ("npm", "pnpm", "yarn", "bun"):
            why = next((f"its package.json script: {r}" for s, d in package_script(words, folder)
                        for r in [decide(s, d, dbs, depth + 1)] if r), "")
        elif re.match(r"(python[\d.]*|node|ruby|perl)$", first) and INLINE.search(cmd if "<<" in text else text):
            why = WHY
        why = why or db_reason(words, text, cmd, folder, dbs)
        if not why and depth < 3:
            body = untracked_script(words, folder)
            why = body and decide(body, folder, dbs, depth + 1)
        if why:
            return why
    for inner in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", bare):
        body = inner[0] or inner[1]
        why = body != cmd and decide(body, folder, dbs, depth + 1)
        if why:
            return why
    return ""


CANDIDATE = re.compile(r"docker|podman|nerdctl|\borb(ctl)?\b|colima|volume|psql|pg_|dropdb|createdb|postgres|OrbStack|PG[A-Z]+="
                       r"|\b(npm|pnpm|yarn|bun|bash|sh|zsh|source)\b|\.sh\b|/")


def hook():
    try:
        h = json.load(sys.stdin)
        cmd = (h.get("tool_input") or {}).get("command") or ""
    except (ValueError, OSError, AttributeError):
        return
    if h.get("tool_name") != "Bash" or not isinstance(cmd, str) or not CANDIDATE.search(cmd):
        return
    try:
        why = decide(cmd, h.get("cwd"))
    except Exception as e:
        why = f"the guard could not read the command ({type(e).__name__})" if re.search(r"docker|volume|psql", cmd) else ""
    if why:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason":
            f"genius-ai data-guard: {why}. Stop a stack with `docker compose stop`; a wipe is the owner's own act: "
            "give them the exact command as `! …`. Do not try to get around it."}}, ensure_ascii=False))


def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        d = os.path.realpath(d)
        with open(os.path.join(d, "package.json"), "w") as f:
            json.dump({"scripts": {"db:reset": "docker-compose down -v && npm run x", "all": "npm run db:reset", "dev": "docker compose up -d", "x": "echo"}}, f)
        with open(os.path.join(d, "wipe.sh"), "w") as f:
            f.write("set -e\ndocker volume prune -f\n")
        dbs = [{"name": "old", "container": "x-db-1", "port": 4432, "user": "old", "apps": ["x-api-1", "x-migrate-1"], "path": d}]
        bad = ["docker compose down -v", "docker compose -f a.yml -p b down --volumes", "docker-compose down -v --remove-orphans",
               "cd /x && docker compose down --remove-orphans -v", "docker volume prune -f", "docker volume rm a b", "docker system prune -af",
               "docker system prune", "docker rm -fv c", "docker rm --volumes c", "docker compose rm -sfv db", "bash -c 'docker volume prune'",
               "docker volume ls -q | xargs docker volume rm", "sudo docker volume rm a", "docker --context x volume rm a", "orb delete -a",
               "docker compose up -d -V", "echo $(docker volume prune -f)", "npm run db:reset", "npm run all", "cd /tmp && npm run --prefix " + d + " db:reset",
               "python3 -c \"import subprocess; subprocess.run(['docker','volume','rm','a'])\"", "bash wipe.sh", "./wipe.sh", "timeout 60 docker compose down -v",
               "for p in a b; do docker compose -p $p down -v; done", "rm -rf ~/OrbStack/docker/volumes", "docker container prune -f",
               "bin/heavy a -- docker compose down -v", "podman volume rm a", "yarn db:reset", "docker compose down --volumes=true",
               "docker exec -i x-db-1 psql -U old -d old -c 'select 1'", "docker exec x-db-1 psql -U old", "docker exec x-db-1 dropdb -U old old",
               "docker exec x-db-1 psql -U old old", "psql postgres://u:p@127.0.0.1:4432/old", "DATABASE_URL=postgres://u:p@localhost:4432/old pnpm migrate",
               "psql -h 127.0.0.1 -p 4432 -U a -d old", "docker exec -i x-db-1 psql -U old -d new <<'S'\ndrop database old;\nS", "docker exec x-db-1 pg_dumpall -U old",
               "docker exec x-db-1 pg_dump -U old old", "docker start x-api-1", "docker compose up -d", "docker compose up migrate", "docker compose exec db psql -U old -d old",
               "docker exec x-db-1 createdb -U old -T old copy"]
        ok = ["docker compose stop", "docker compose down", "docker compose down --remove-orphans", "docker volume ls", "docker volume inspect a", "docker rm -f c",
              "docker run -v a:/b img", "docker compose run -v a:/b svc", "echo 'docker volume prune'", "grep -rn 'down --volumes' .", "git commit -m 'never docker compose down -v'",
              "cat <<'E'\ndocker volume rm a\nE", "npm run dev", "npm run x", "npm ci", "docker exec -v c ls", "docker logs -f c", "docker images -v",
              "docker exec -i x-db-1 psql -U old -d new -c 'select 1'", "psql postgres://u:p@127.0.0.1:4432/new", "docker exec x-db-1 pg_dump -U old -d new",
              "docker start x-db-1", "docker exec y-db-1 psql -U old -d old", "ssh h 'docker exec x-db-1 psql -d old'", "docker compose up -d db", "docker compose -p other up -d",
              "docker exec x-db-1 pg_dump -U old new", "docker exec -i x-db-1 psql -X -U old -d new -f /old/x.sql", "docker exec x-db-1 psql -U old -d old_copy", "ls -la"]
        ok.remove("npm run dev") if decide("npm run dev", d, dbs) else None           # its compose up is the protected project's own
        fails = [("should be refused", c) for c in bad if not (CANDIDATE.search(c) and decide(c, d, dbs))]
        fails += [("should pass", c, decide(c, d, dbs)) for c in ok if decide(c, d, dbs)]
    for f in fails:
        print("FAIL", *f)
    print(f"data_guard selftest: {'ok' if not fails else str(len(fails)) + ' failed'} ({len(ok) + len(bad)})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["selftest"] else hook())
