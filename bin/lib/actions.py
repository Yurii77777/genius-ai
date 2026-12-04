"""actions — read a shell command and say which important actions it holds. It names them; it never judges them.

    recognise(command, cwd) -> [Action]

An Action is typed: a kind out of KINDS, a target, and where it happens. Whether it may run is the job of
bin/lib/gate.py: the owner's signed decision, or the operator.

| kind            | what it is                                              | target                         |
|-----------------|---------------------------------------------------------|--------------------------------|
| merge           | a pull request is merged                                | the branch it lands on         |
| push            | commits or a deletion go to a remote                    | the remote branch              |
| release         | something is published or deployed                      | workflow:<name>, npm-publish…  |
| remote          | a command or files go to another computer               | the host                       |
| data-delete     | stored data is destroyed                                | docker-volumes, database, …    |
| cloud-write     | a cloud account is changed                              | aws:<service>, kubectl, …      |
| secret          | a secret is read out                                    | aws:<service>                  |
| ticket-write    | an issue, a ticket or a review of other people is changed | github:<owner/repo>, jira:<host> |
| external-write  | data is sent to a service on the internet               | the host                       |
| install         | a program is installed, updated or removed on this computer | brew, npm-global, curl-pipe… |

A target that could not be read for sure is UNKNOWN («?»). The gate never lets an unknown target pass on a
standing «allow»: it asks.

Only a command position counts. The same words inside a quoted argument, a commit message or a here-document
are text. Words behind `sudo`, `env`, `xargs`, `bash -c` and `eval` are read through.
Standard library only, Python 3.9: it runs inside a hook on a fresh Mac.
"""
import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

KINDS = ("merge", "push", "release", "remote", "data-delete", "cloud-write", "secret",
         "ticket-write", "external-write", "install")
UNKNOWN = "?"
SUB = "\x00sub\x00"                                  # stands where a $( … ) or ` … ` was


@dataclass(frozen=True)
class Action:
    kind: str            # one of KINDS
    target: str          # see the table; UNKNOWN when it could not be read for sure
    cwd: str             # the folder the command runs in
    repo: str = ""       # owner/repo when the action names one
    detail: str = ""     # the words that made it this action, for the person who reads the question

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"not a kind: {self.kind}")


# ---------------------------------------------------------------- the shell, as far as it is needed

HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "time", "nice", "caffeinate", "timeout", "builtin", "noglob"}
WRAPPER_TAKES_VALUE = {"sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T"}, "nice": {"-n"}, "env": {"-u", "-C", "-S"},
                       "timeout": {"-s", "-k", "--signal", "--kill-after"}, "caffeinate": {"-t", "-w"}}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
SEPARATORS = {";", "&&", "||", "&", "|", "|&", "(", ")", "{", "}", "\n"}


def substitutions(text: str) -> Tuple[str, List[str]]:
    """Take every $( … ) and ` … ` out of the text; return the text with a placeholder and the inner commands."""
    out, inner, i, n = [], [], 0, len(text)
    quote = ""
    while i < n:
        ch = text[i]
        if quote == "'":
            out.append(ch)
            quote = "" if ch == "'" else quote
            i += 1
        elif ch == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
        elif ch == "'" and not quote:
            quote = "'"
            out.append(ch)
            i += 1
        elif ch == '"':
            quote = "" if quote == '"' else '"'
            out.append(ch)
            i += 1
        elif text.startswith("$(", i) and not text.startswith("$((", i):
            depth, j = 1, i + 2
            while j < n and depth:
                depth += (text[j] == "(") - (text[j] == ")")
                j += 1
            inner.append(text[i + 2:j - 1])
            out.append(SUB)
            i = j
        elif ch == "`":
            j = text.find("`", i + 1)
            j = n if j < 0 else j
            inner.append(text[i + 1:j])
            out.append(SUB)
            i = j + 1
        else:
            out.append(ch)
            i += 1
    return "".join(out), inner


def simple_commands(text: str) -> Optional[List[Tuple[List[str], bool]]]:
    """The command split into simple commands: [(words, is fed by a pipe)]. None when the shell syntax is broken."""
    text = text.replace("\n", " ; ")
    # A file-descriptor copy (2>&1, >&-) names no file, and the number glued before a redirection (2>file) is no word:
    # the lexer would hand both to the command as arguments, so `git push origin x 2>&1` read as pushes to 2 and 1.
    text = re.sub(r"(?<![\w$}\]])\d*[<>]&(?:\d+|-)(?!\w)", " ", text)
    text = re.sub(r"(?<![\w$}\]])\d+(?=[<>])", "", text)
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        tokens = list(lex)
    except ValueError:
        return None
    out, words, piped, skip = [], [], False, False
    for tok in tokens:
        if skip:                                     # the file name after a redirection
            skip = False
            continue
        if tok in SEPARATORS:
            if words:
                out.append((words, piped))
            piped = tok in ("|", "|&")
            words = []
        elif re.fullmatch(r"\d*[<>]+&?\d*|&>>?", tok):
            skip = not tok.endswith("&") and not re.search(r"&\d+$", tok)
        else:
            words.append(tok)
    if words:
        out.append((words, piped))
    return out


def unwrap(words: List[str]) -> Tuple[List[str], Dict[str, str], bool]:
    """Drop leading NAME=value words and wrapper programs. Returns (the words, the assignments, came through xargs)."""
    env: Dict[str, str] = {}
    opaque = False
    while words:
        w = words[0]
        if re.fullmatch(r"[A-Za-z_]\w*=.*", w):
            name, _, value = w.partition("=")
            env[name] = value
            words = words[1:]
            continue
        base = os.path.basename(w)
        if base in WRAPPERS:
            takes = WRAPPER_TAKES_VALUE.get(base, set())
            words = words[1:]
            while words and words[0].startswith("-") and words[0] != "--":
                words = words[2:] if words[0] in takes else words[1:]
            if words and words[0] == "--":
                words = words[1:]
            if base == "timeout" and words and re.fullmatch(r"[\d.]+[smhd]?", words[0]):
                words = words[1:]
            continue
        if base == "xargs":
            opaque = True
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in {"-I", "-n", "-P", "-L", "-s", "-d", "-E", "-J", "-R"} else words[1:]
            continue
        break
    return words, env, opaque


def options(words: List[str], with_value: set) -> Tuple[List[str], Dict[str, str]]:
    """Split words into positionals and options. `with_value` names the options that take the next word."""
    pos, opts, i = [], {}, 0
    while i < len(words):
        w = words[i]
        if w == "--":
            pos += words[i + 1:]
            break
        if w.startswith("--") and "=" in w:
            k, _, v = w.partition("=")
            opts[k] = v
        elif w.startswith("-") and len(w) > 1:
            if w in with_value and i + 1 < len(words):
                opts[w] = words[i + 1]
                i += 1
            else:
                opts[w] = ""
        else:
            pos.append(w)
        i += 1
    return pos, opts


def git(cwd: str, *args: str) -> str:
    try:
        r = subprocess.run(["/usr/bin/git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def repo_of_url(url: str) -> str:
    """owner/repo of a GitHub remote URL, else host/path, else ""."""
    m = re.search(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", url or "")
    if m:
        return f"{m.group(1)}/{m.group(2)}"
    m = re.search(r"(?:@|//)([^:/\s]+)[:/]+(.+?)(?:\.git)?/?$", url or "")
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def host_of(word: str) -> str:
    """The host of user@host, host:path or a URL."""
    word = re.sub(r"^[a-z][a-z0-9+.-]*://", "", word)
    word = word.split("/", 1)[0]
    word = word.rsplit("@", 1)[-1]
    return word.split(":", 1)[0].lower()


def is_local(host: str) -> bool:
    return (not host or host in ("localhost", "0.0.0.0", "::1", "[::1]") or host.endswith(".localhost") or host.endswith(".local")
            or bool(re.fullmatch(r"127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+", host)))


# ---------------------------------------------------------------- one recogniser per program

def r_git(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    i = 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            cwd = os.path.join(cwd, os.path.expanduser(words[i + 1]))
            i += 2
        elif words[i] in ("-c", "--git-dir", "--work-tree", "--namespace", "--exec-path") and i + 1 < len(words):
            i += 2
        else:
            i += 1
    if i >= len(words) or words[i] != "push":
        return []
    pos, opts = options(words[i + 1:], {"-o", "--push-option", "--receive-pack", "--exec", "--repo", "--force-with-lease", "--signed"})
    remote = pos[0] if pos else (git(cwd, "config", f"branch.{git(cwd, 'rev-parse', '--abbrev-ref', 'HEAD')}.remote") or "origin")
    url = remote if re.search(r"[:/]", remote) else git(cwd, "remote", "get-url", "--push", remote)
    repo = repo_of_url(url)
    said = " ".join(words[i:])
    if any(o in opts for o in ("--all", "--mirror", "--tags", "--branches")) or any("*" in p for p in pos[1:]) or SUB in said:
        return [Action("push", UNKNOWN, cwd, repo, said)]
    refs = pos[1:]
    if not refs:
        head = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
        up = git(cwd, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{push}")
        branch = up.split("/", 1)[1] if "/" in up else head
        return [Action("push", branch if branch and branch != "HEAD" else UNKNOWN, cwd, repo, said)]
    out = []
    delete = "--delete" in opts or "-d" in opts
    for ref in refs:
        ref = ref.lstrip("+")
        src, sep, dst = ref.partition(":")
        branch = (dst if sep else src)
        branch = re.sub(r"^refs/heads/", "", branch)
        if branch in ("HEAD", "@"):
            branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
        note = said + ("   (deletes the branch)" if delete or (sep and not src) else "")
        out.append(Action("push", branch or UNKNOWN, cwd, repo, note))
    return out


def gh_bin() -> str:
    """bin/shim/gh of this install (it picks the account by the repo), else plain gh."""
    here = os.path.dirname(os.path.realpath(__file__))
    try:                                             # the root-owned copy knows the install by root.path
        with open(os.path.join(here, "root.path"), encoding="utf-8") as f:
            root = f.read().strip()
    except OSError:
        root = os.path.dirname(os.path.dirname(here))
    shim = os.path.join(root, "bin", "shim", "gh")
    return shim if os.access(shim, os.X_OK) else "gh"


def pr_base(cwd: str, ref: str, repo: str, env: Dict[str, str]) -> Tuple[str, str]:
    """(base branch, owner/repo) of a pull request, asked from gh. ("", repo) when gh cannot say."""
    args = [gh_bin(), "pr", "view"] + ([ref] if ref else []) + (["-R", repo] if repo else []) + \
           ["--json", "baseRefName,url", "-q", '.baseRefName + " " + .url']
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=8, cwd=cwd if os.path.isdir(cwd) else None,
                           env=dict(os.environ, **{k: v for k, v in env.items() if k.startswith("GH_")}))
    except (OSError, subprocess.SubprocessError):
        return "", repo
    if r.returncode or " " not in r.stdout:
        return "", repo
    base, url = r.stdout.strip().split(" ", 1)
    return base, repo_of_url(re.sub(r"/pull/\d+.*$", "", url)) or repo


TICKET_VERBS = {"issue": {"create", "comment", "close", "reopen", "edit", "delete", "lock", "unlock", "transfer", "pin", "unpin"},
                "pr": {"comment", "review", "close", "reopen", "edit", "ready", "lock", "unlock"}}


def r_gh(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    pos, opts = options(words[1:], {"-R", "--repo", "-X", "--method", "-f", "-F", "--field", "--raw-field", "-H", "--header",
                                    "--input", "-q", "--jq", "-t", "--template", "--json", "-b", "--body", "-F", "--body-file",
                                    "-t", "--title", "-m", "--match-head-commit", "--subject", "-a", "--assignee", "-l", "--label",
                                    "-r", "--ref", "--hostname", "-B", "--base", "-H", "--head", "--target", "-n", "--notes"})
    repo = opts.get("-R") or opts.get("--repo") or env.get("GH_REPO", "")
    repo = repo_of_url(repo) or repo
    said = " ".join(words)
    if len(pos) < 2:
        return []
    group, verb = pos[0], pos[1]
    here = repo or repo_of_url(git(cwd, "remote", "get-url", "origin"))
    if group == "pr" and verb == "merge":
        ref = pos[2] if len(pos) > 2 else ""
        if ref.startswith("http"):
            repo = repo_of_url(re.sub(r"/pull/\d+.*$", "", ref)) or repo
        base, found = pr_base(cwd, ref, repo, env)
        return [Action("merge", base or UNKNOWN, cwd, found or here, said)]
    if group == "api":
        method = (opts.get("-X") or opts.get("--method") or "").upper()
        writes = method in ("POST", "PUT", "PATCH", "DELETE") or (not method and any(o in opts for o in ("-f", "-F", "--field", "--raw-field", "--input")))
        path = next((p for p in pos[1:] if "/" in p or p in ("graphql",)), "")
        m = re.search(r"repos/([^/\s]+/[^/\s]+)/pulls/(\d+)/merge", path)
        if m and writes:
            base, found = pr_base(cwd, m.group(2), m.group(1), env)
            return [Action("merge", base or UNKNOWN, cwd, found or m.group(1), said)]
        if writes:
            m = re.search(r"repos/([^/\s]+/[^/\s]+)", path)
            return [Action("ticket-write", "github:" + (m.group(1) if m else here or UNKNOWN), cwd, m.group(1) if m else here, said)]
        return []
    if group in TICKET_VERBS and verb in TICKET_VERBS[group]:
        return [Action("ticket-write", "github:" + (here or UNKNOWN), cwd, here, said)]
    if group == "workflow" and verb == "run":
        return [Action("release", "workflow:" + (pos[2] if len(pos) > 2 else UNKNOWN), cwd, here, said)]
    if group == "release" and verb in ("create", "delete", "edit", "upload"):
        return [Action("release", "gh-release", cwd, here, said)]
    if group == "repo" and verb in ("delete", "archive"):
        return [Action("data-delete", "github-repo", cwd, (pos[2] if len(pos) > 2 else here), said)]
    return []


SSH_VALUE = set("-b -c -D -E -e -F -I -i -J -L -l -m -O -o -p -Q -R -S -W -w -B -P".split())


def r_ssh(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    pos, _ = options(words[1:], SSH_VALUE)
    name = os.path.basename(words[0])
    if name in ("ssh", "mosh"):
        host = host_of(pos[0]) if pos else UNKNOWN
        return [] if is_local(host) else [Action("remote", host or UNKNOWN, cwd, "", " ".join(words)[:200])]
    hosts = [host_of(p) for p in pos if re.match(r"^[^/\s:]+@?[^/\s:]*:", p) and not re.match(r"^[A-Za-z]:\\", p)]
    hosts = [h for h in dict.fromkeys(hosts) if not is_local(h)]
    return [Action("remote", h, cwd, "", " ".join(words)[:200]) for h in hosts]


SQL_WIPE = re.compile(r"\b(drop\s+(database|table|schema|index)|truncate(\s+table)?\s+\w+|delete\s+from\s+\w+|flushall|flushdb|dropdatabase)\b", re.I)
DB_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "mongosh", "mongo", "redis-cli", "clickhouse-client", "cockroach"}


def r_docker(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    said = " ".join(words)
    w = [x for x in words[1:] if not x.startswith("-") or x in ("-v", "--volumes", "-a", "--all")]
    flat = " ".join(words[1:])
    if w[:2] in (["volume", "rm"], ["volume", "prune"], ["volume", "remove"]):
        return [Action("data-delete", "docker-volumes", cwd, "", said)]
    if ("compose" in w[:1] or os.path.basename(words[0]) == "docker-compose") and "down" in w and re.search(r"(^|\s)(-v|--volumes)(\s|$)", flat):
        return [Action("data-delete", "docker-volumes", cwd, "", said)]
    if w[:2] == ["system", "prune"] and re.search(r"(^|\s)--volumes(\s|$)", flat):
        return [Action("data-delete", "docker-volumes", cwd, "", said)]
    if any(c in words for c in DB_CLIENTS) and SQL_WIPE.search(said):       # docker exec db psql -c "drop …"
        return [Action("data-delete", "database", cwd, "", said[:200])]
    return []


def r_db(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    said = " ".join(words)
    if os.path.basename(words[0]) in ("dropdb", "dropuser") or SQL_WIPE.search(said):
        return [Action("data-delete", "database", cwd, "", said[:200])]
    return []


AWS_READ = re.compile(r"^(describe|list|get|filter|lookup|search|head|ls|tail|wait|help|show|view|batch-get|query|scan|select|estimate|check|validate|test|simulate|preview|whoami)")
AWS_SECRET = re.compile(r"get-secret-value|get-parameter|get-parameters|get-password|get-authorization-token|get-login-password|get-session-token|decrypt")
READ_VERBS = {"get", "describe", "list", "ls", "logs", "log", "top", "explain", "version", "show", "view", "status", "whoami",
              "help", "inspect", "diff", "api-resources", "api-versions", "cluster-info", "auth", "config", "completion", "info", "search"}


def r_aws(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    pos, opts = options(words[1:], {"--profile", "--region", "--output", "--query", "--endpoint-url", "--cli-input-json",
                                    "--ca-bundle", "--color", "--cli-read-timeout", "--cli-connect-timeout"})
    if not pos or pos[0] in ("help", "--version") or "--version" in opts:
        return []
    service, op = pos[0], (pos[1] if len(pos) > 1 else "")
    said = " ".join(words)[:200]
    if service == "configure":
        return [] if op in ("list", "list-profiles", "get", "") else [Action("cloud-write", "aws:configure", cwd, "", said)]
    if AWS_SECRET.search(op) or "--with-decryption" in opts:
        return [Action("secret", "aws:" + service, cwd, "", said)]
    if not op or AWS_READ.match(op):
        return []
    return [Action("cloud-write", "aws:" + service, cwd, "", said)]


def r_cloud(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    tool = os.path.basename(words[0])
    pos, _ = options(words[1:], {"-n", "--namespace", "--context", "--project", "--region", "--zone", "-o", "--output", "--format",
                                 "-f", "--filename", "--kubeconfig", "--subscription", "-g", "--resource-group", "-l", "--selector"})
    if not pos:
        return []
    said = " ".join(words)[:200]
    if tool == "kubectl":
        return [] if pos[0] in READ_VERBS else [Action("cloud-write", "kubectl", cwd, "", said)]
    if any(p in READ_VERBS or p.startswith(("list", "describe", "get", "show")) for p in pos[:4]):
        return []
    return [Action("cloud-write", tool, cwd, "", said)]


def r_publish(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    tool = os.path.basename(words[0])
    pos, opts = options(words[1:], {"--tag", "--registry", "--otp", "--scope", "--token", "-t", "--access"})
    said = " ".join(words)[:200]
    if tool in ("npm", "pnpm", "yarn", "bun"):
        if pos[:1] == ["publish"] or pos[:2] == ["npm", "publish"]:
            return [Action("release", "npm-publish", cwd, "", said)]
        glob = any(o in opts for o in ("-g", "--global", "--location=global")) or pos[:1] == ["global"]
        if glob and any(p in pos for p in ("install", "i", "add", "update", "upgrade", "remove", "rm", "uninstall")):
            return [Action("install", "npm-global", cwd, "", said)]
        return []
    if tool == "vercel":
        if "--prod" in opts or pos[:1] in (["deploy"], ["promote"], ["rollback"], ["alias"], ["remove"], ["rm"]) or pos[:2] in (["env", "add"], ["env", "rm"]):
            return [Action("release", "vercel", cwd, "", said)]
        return [] if pos else [Action("release", "vercel", cwd, "", said)]       # a bare `vercel` deploys
    if tool in ("twine", "cargo", "gem") and ("upload" in pos[:1] or "publish" in pos[:1] or "push" in pos[:1]):
        return [Action("release", tool + "-publish", cwd, "", said)]
    return []


def r_install(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    tool = os.path.basename(words[0])
    pos, _ = options(words[1:], set())
    said = " ".join(words)[:200]
    if tool == "brew" and pos[:1] and pos[0] in ("install", "upgrade", "uninstall", "reinstall", "remove", "rm", "tap", "untap", "link", "unlink", "pin"):
        return [Action("install", "brew", cwd, "", said)]
    if tool in ("pipx", "uv") and pos[:1] in (["install"], ["upgrade"], ["uninstall"], ["tool"]) and not (tool == "uv" and pos[:1] != ["tool"]):
        return [Action("install", tool, cwd, "", said)]
    if tool in ("softwareupdate", "port", "mas") and pos:
        return [Action("install", tool, cwd, "", said)]
    return []


WRITE_DATA = {"-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--data-ascii", "-F", "--form", "--form-string",
              "--json", "-T", "--upload-file"}
CURL_VALUE = WRITE_DATA | {"-X", "--request", "-H", "--header", "-o", "--output", "-u", "--user", "-A", "--user-agent", "-e", "--referer",
                           "-b", "--cookie", "-c", "--cookie-jar", "-w", "--write-out", "-m", "--max-time", "--connect-timeout",
                           "--resolve", "--cacert", "--cert", "--key", "-x", "--proxy", "--retry", "-K", "--config", "--url"}


def r_http(words: List[str], env: Dict[str, str], cwd: str) -> List[Action]:
    tool = os.path.basename(words[0])
    pos, opts = options(words[1:], CURL_VALUE if tool == "curl" else {"--method", "--post-data", "--post-file", "--body-data", "--body-file",
                                                                       "--header", "-O", "-o", "--output-document"})
    if tool in ("http", "https", "xh"):                 # httpie: METHOD URL
        method = pos[0].upper() if pos and pos[0].upper() in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD") else ("POST" if any("=" in p for p in pos[1:]) else "GET")
        urls = [p for p in pos if re.match(r"^(https?://|[\w.-]+\.[a-z]{2,}(/|:|$))", p)]
    else:
        method = (opts.get("-X") or opts.get("--request") or opts.get("--method") or "").upper()
        if not method and (any(o in opts for o in WRITE_DATA) or any(o.startswith("--post") or o.startswith("--body") for o in opts)):
            method = "POST"
        urls = [p for p in pos + ([opts["--url"]] if opts.get("--url") else []) if "://" in p or re.match(r"^[\w.-]+\.[a-z]{2,}(/|:|$)", p)]
    if method not in ("POST", "PUT", "PATCH", "DELETE"):
        return []
    out, said = [], " ".join(words)[:200]
    for url in urls or [UNKNOWN]:
        host = UNKNOWN if url == UNKNOWN or SUB in url or "$" in url else host_of(url)
        if host != UNKNOWN and is_local(host):
            continue
        if host.endswith("atlassian.net") or "jira" in host.split("."):
            out.append(Action("ticket-write", "jira:" + host, cwd, "", said))
        elif host == "api.github.com":
            m = re.search(r"repos/([^/\s]+/[^/\s]+)/pulls/(\d+)/merge", url)
            r = re.search(r"repos/([^/\s?]+/[^/\s?]+)", url)
            if m:
                base, found = pr_base(cwd, m.group(2), m.group(1), env)
                out.append(Action("merge", base or UNKNOWN, cwd, found or m.group(1), said))
            else:
                out.append(Action("ticket-write", "github:" + (r.group(1) if r else UNKNOWN), cwd, r.group(1) if r else "", said))
        else:
            out.append(Action("external-write", host, cwd, "", said))
    return out


RECOGNISERS = {"git": r_git, "gh": r_gh, "ssh": r_ssh, "mosh": r_ssh, "scp": r_ssh, "rsync": r_ssh, "sftp": r_ssh,
               "docker": r_docker, "docker-compose": r_docker, "podman": r_docker,
               "aws": r_aws, "kubectl": r_cloud, "gcloud": r_cloud, "az": r_cloud, "doctl": r_cloud, "flyctl": r_cloud, "fly": r_cloud,
               "terraform": r_cloud, "pulumi": r_cloud, "runpodctl": r_cloud,
               "npm": r_publish, "pnpm": r_publish, "yarn": r_publish, "bun": r_publish, "vercel": r_publish, "twine": r_publish,
               "cargo": r_publish, "gem": r_publish,
               "brew": r_install, "pipx": r_install, "uv": r_install, "softwareupdate": r_install, "port": r_install, "mas": r_install,
               "curl": r_http, "wget": r_http, "http": r_http, "https": r_http, "xh": r_http,
               "dropdb": r_db, "dropuser": r_db}
for _c in DB_CLIENTS:
    RECOGNISERS[_c] = r_db
# words that must never slip through unread when the syntax cannot be parsed
FALLBACK = [(re.compile(r"\bgh\s+pr\s+merge\b|/pulls/\d+/merge"), "merge"), (re.compile(r"\bgit\b[^|;&]*\bpush\b"), "push"),
            (re.compile(r"\b(ssh|scp|rsync)\s"), "remote"), (re.compile(r"\bdocker\b.*\b(volume|--volumes|-v)\b|\bdrop\s+(database|table)\b", re.I), "data-delete"),
            (re.compile(r"\baws\s"), "cloud-write")]


def recognise(command: str, cwd: str, depth: int = 0) -> List[Action]:
    """Every important action in the command, in order. An empty list: nothing the gate cares about."""
    if depth > 4 or not command or not command.strip():
        return []
    cwd = os.path.realpath(os.path.expanduser(cwd or "."))
    body = HEREDOC.sub(lambda m: m.group(0).split("\n", 1)[0], command)        # a here-document is text
    body, inner = substitutions(body)
    out: List[Action] = []
    for sub in inner:
        out += recognise(sub, cwd, depth + 1)
    commands = simple_commands(body)
    if commands is None:                                                       # broken quotes: never guess a target
        return out + [Action(kind, UNKNOWN, cwd, "", command[:200]) for rx, kind in FALLBACK if rx.search(command)]
    previous = ""
    for words, piped in commands:
        words, env, opaque = unwrap(words)
        if not words:
            continue
        name = os.path.basename(words[0])
        if name == "cd" and len(words) > 1 and not piped:
            cwd = os.path.realpath(os.path.join(cwd, os.path.expanduser(words[1]))) if SUB not in words[1] else cwd
            previous = name
            continue
        if name in SHELLS or name == "eval":
            rest = words[1:]
            if name in SHELLS and "-c" in rest:
                script = rest[rest.index("-c") + 1] if rest.index("-c") + 1 < len(rest) else ""
                out += recognise(script, cwd, depth + 1)
            elif name == "eval":
                out += recognise(" ".join(rest), cwd, depth + 1)
            elif piped and previous in ("curl", "wget"):
                out.append(Action("install", "curl-pipe", cwd, "", "a downloaded script is run by " + name))
            previous = name
            continue
        found = RECOGNISERS[name](words, env, cwd) if name in RECOGNISERS else []
        if opaque:                                    # behind xargs the arguments are not known: the target is not either
            found = [Action(a.kind, UNKNOWN, a.cwd, a.repo, a.detail) for a in found] or \
                    [Action(kind, UNKNOWN, cwd, "", " ".join(words)[:200]) for rx, kind in FALLBACK if rx.search(" ".join(words) + " ")]
        out += found
        previous = name
    return out


def argvs(command: str, depth: int = 0) -> Optional[List[List[str]]]:
    """Every simple command of a shell command as its words, wrappers dropped, `bash -c`, `eval`, $( … ) and ` … `
    read through; a here-document is text. None when the shell syntax is broken. For guards that must tell a
    command that is run from the same words inside a quoted argument."""
    if depth > 4:
        return []
    body = HEREDOC.sub(lambda m: m.group(0).split("\n", 1)[0], command or "")
    body, inner = substitutions(body)
    out: List[List[str]] = []
    for sub in inner:
        got = argvs(sub, depth + 1)
        if got is None:
            return None
        out += got
    commands = simple_commands(body)
    if commands is None:
        return None
    for words, _ in commands:
        words, _, _ = unwrap(words)
        if not words:
            continue
        name = os.path.basename(words[0])
        script = ""
        if name in SHELLS and "-c" in words[1:] and words.index("-c") + 1 < len(words):
            script = words[words.index("-c") + 1]
        elif name == "eval":
            script = " ".join(words[1:])
        if script:
            got = argvs(script, depth + 1)
            if got is None:
                return None
            out += got
        out.append(words)
    return out


# ---------------------------------------------------------------- self-check

def selftest() -> int:
    import tempfile
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        repo = os.path.join(tmp, "shop")
        os.makedirs(repo)
        for args in (["init", "-q", "-b", "develop"], ["remote", "add", "origin", "git@github.com:acme/shop.git"],
                     ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["/usr/bin/git", "-C", repo, *args], capture_output=True)
        K = lambda cmd: [(a.kind, a.target) for a in recognise(cmd, repo)]      # noqa: E731
        cases = [
            # nothing to gate
            ("git status && git log --oneline | head", []),
            ('git commit -m "git push origin main and gh pr merge 5"', []),
            ("cat <<EOF > notes.md\ngit push origin main\naws s3 rm s3://b --recursive\nEOF", []),
            ("grep -r 'ssh root@prod' docs/", []),
            ("aws s3 ls && aws ecs describe-services --cluster c", []),
            ("curl -s https://api.example.com/health", []),
            ("curl -X POST http://localhost:3000/api/orders -d '{}'", []),
            ("ssh localhost uptime", []),
            ("docker compose down && docker ps", []),
            ("kubectl get pods -n prod", []),
            ("npm install && npm run build", []),
            ("gh pr view 12 && gh pr list && gh pr create --fill", []),
            ("gh api repos/acme/shop/pulls/12", []),
            ("psql -c 'select count(*) from orders'", []),
            # push
            ("git push", [("push", "develop")]),
            ("git push origin main", [("push", "main")]),
            ("git push origin main 2>&1; echo EXIT:${pipestatus[1]}", [("push", "main")]),
            ("git push origin main 2>/tmp/err", [("push", "main")]),
            ("git push origin HEAD:release", [("push", "release")]),
            ("git push --force origin +feature/x:main", [("push", "main")]),
            ("git push origin :old-branch", [("push", "old-branch")]),
            ("git push origin --delete old-branch", [("push", "old-branch")]),
            ("git push origin a b", [("push", "a"), ("push", "b")]),
            ("git push --all", [("push", UNKNOWN)]),
            ("git push --mirror origin", [("push", UNKNOWN)]),
            ("git -C . push origin main", [("push", "main")]),
            ("cd . && git push origin main", [("push", "main")]),
            ("sudo git push origin main", [("push", "main")]),
            ("GIT_SSH_COMMAND='ssh -i k' git push origin main", [("push", "main")]),
            ('bash -c "git push origin main"', [("push", "main")]),
            ("echo done; (git push origin main)", [("push", "main")]),
            ("git push origin $(git branch --show-current)", [("push", UNKNOWN)]),
            ("echo main | xargs git push origin", [("push", UNKNOWN)]),
            ("git push origin 'unclosed", [("push", UNKNOWN)]),
            # merge (gh cannot answer here: the base stays unknown)
            ("gh pr merge 12 --squash", [("merge", UNKNOWN)]),
            ("gh api -X PUT repos/acme/shop/pulls/12/merge", [("merge", UNKNOWN)]),
            ("curl -X PUT https://api.github.com/repos/acme/shop/pulls/12/merge", [("merge", UNKNOWN)]),
            # release
            ("gh workflow run deploy.yml --ref main", [("release", "workflow:deploy.yml")]),
            ("gh release create v1.2.3", [("release", "gh-release")]),
            ("npm publish --access public", [("release", "npm-publish")]),
            ("vercel --prod", [("release", "vercel")]),
            # remote
            ("ssh -i ~/.ssh/key root@203.0.113.7 docker ps", [("remote", "203.0.113.7")]),
            ("ssh -p 2222 deploy@prod.example.com", [("remote", "prod.example.com")]),
            ("scp build.tar deploy@prod.example.com:/srv/", [("remote", "prod.example.com")]),
            ("rsync -az dist/ web@cdn.example.com:/var/www/", [("remote", "cdn.example.com")]),
            # data
            ("docker volume rm shop_db", [("data-delete", "docker-volumes")]),
            ("docker compose down -v", [("data-delete", "docker-volumes")]),
            ("docker compose -f dev.yml down --volumes", [("data-delete", "docker-volumes")]),
            ("docker system prune -af --volumes", [("data-delete", "docker-volumes")]),
            ('psql "$DATABASE_URL" -c "DROP TABLE orders"', [("data-delete", "database")]),
            ('docker exec shop-db psql -U app -c "truncate table orders"', [("data-delete", "database")]),
            ("dropdb shop", [("data-delete", "database")]),
            ("gh repo delete acme/shop --yes", [("data-delete", "github-repo")]),
            # cloud
            ("aws s3 rm s3://bucket/x --recursive", [("cloud-write", "aws:s3")]),
            ("aws --profile prod ecs update-service --cluster c --service s", [("cloud-write", "aws:ecs")]),
            ("aws secretsmanager get-secret-value --secret-id x", [("secret", "aws:secretsmanager")]),
            ("aws ssm get-parameter --name x --with-decryption", [("secret", "aws:ssm")]),
            ("kubectl delete pod x -n prod", [("cloud-write", "kubectl")]),
            ("kubectl apply -f deploy.yml", [("cloud-write", "kubectl")]),
            # tickets
            ("gh issue comment 5 --body hi", [("ticket-write", "github:acme/shop")]),
            ("gh pr review 7 --approve -R other/repo", [("ticket-write", "github:other/repo")]),
            ("gh api -X POST repos/acme/shop/issues/5/comments -f body=hi", [("ticket-write", "github:acme/shop")]),
            ("curl -X POST https://team.atlassian.net/rest/api/3/issue -d @t.json", [("ticket-write", "jira:team.atlassian.net")]),
            # external
            ("curl -X POST https://hooks.slack.com/services/T/B/x -d '{}'", [("external-write", "hooks.slack.com")]),
            ("curl https://api.telegram.org/botX/sendMessage -d chat_id=1 -d text=hi", [("external-write", "api.telegram.org")]),
            ('curl -X POST "$WEBHOOK_URL" -d x', [("external-write", UNKNOWN)]),
            # install
            ("brew install ffmpeg", [("install", "brew")]),
            ("npm i -g opencode-ai@1.19.6", [("install", "npm-global")]),
            ("curl -fsSL https://example.com/install.sh | bash", [("install", "curl-pipe")]),
            # several at once, in order
            ("git push origin main && ssh root@203.0.113.7 'docker compose up -d'", [("push", "main"), ("remote", "203.0.113.7")]),
        ]
        for cmd, want in cases:
            got = K(cmd)
            if got != want:
                bad += 1
                print(f"FAIL  {cmd!r}\n      want {want}\n      got  {got}")
        a = recognise("git push origin main", repo)[0]
        if a.repo != "acme/shop" or a.cwd != os.path.realpath(repo):
            bad += 1
            print(f"FAIL  repo and cwd of a push: {a}")
        print(f"actions selftest: {'ok' if not bad else str(bad) + ' failed'} ({len(cases) + 1})")
    return 1 if bad else 0


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["selftest"]:
        sys.exit(selftest())
    for a in recognise(" ".join(sys.argv[1:]), os.getcwd()):
        print(a)
