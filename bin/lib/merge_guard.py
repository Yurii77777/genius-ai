"""merge-guard — two local layers that keep code out of a protected branch except on that branch's policy.

    layer 1  PreToolUse on Bash   merge_guard.py           every Bash call of a Claude Code session here
    layer 2  git pre-push hook    merge_guard.py prepush   any push from any terminal, once installed
    selftest: python3 -I bin/lib/merge_guard.py selftest

A seat belt, not the wall
-------------------------
The owner does not use paid branch protection on GitHub, so the protection is these two
local layers. Neither is a wall. Layer 1 sees only the Bash tool calls of a Claude Code session started in
this folder, and only when `.claude/settings.json` registers it. Layer 2 sees every `git push` of the
project once `bin/genius release hooks on <name>` has put it in the repo's git config — from any terminal,
from a linked worktree, whatever the command line said, because git itself names the refs on stdin.

What they do not see: a merge made in the GitHub web window, a GraphQL mutation, the GitHub API from
another program, another computer, another clone, a Claude session started outside this folder.

Out of scope, on purpose: shell aliases, a script of the owner's own, GraphQL mutations, `gh workflow run`
(a workflow can write into a branch by itself), `gh ship`-style aliases and `git publish`. A write layer 1
cannot name is refused with the reason it could not name it, never passed quietly; for the rest, the honest
answer is that a local layer does not see it. See AGENTS.md «Release window and branch policy».

What layer 1 judges, in the standard forms:
- `gh pr merge <PR|branch|URL>` (the PR is resolved by `gh pr view`: its number, base branch and head commit);
- `gh api --method PUT …/pulls/<N>/merge` and the POST form `gh api … -f …`; a GET is not a write;
- `git push <remote> <refspec>…`, `HEAD:<branch>`, `--all`, `--delete`, and a push with no refspec.

`cd X && …`, `( … )`, `$( … )`, `git -C <dir>`, `GH_REPO=…`, `GIT_DIR=…`, `--repo=…`, pushurl and the push
config of a remote are followed: the guard judges the repository and the branch the command really writes.
The repository comes first and the project second: a full PR URL, a push URL or a `{owner}/{repo}` of the
REST API names its own repository, whatever folder the command is typed in. Both layers read a URL through
`release.norm_repo` — the exact host, an ssh alias, insteadOf — so they never disagree about a target.

Only a command position counts: `git`/`gh` inside an argument — a commit message, a grep pattern, a
heredoc body, a python -c string — is text, and the part is no write. An allow is given only to a Bash call
that is one guarded action and nothing else: a merge must stand alone in its call, and anything more goes
back to Claude Code's own question. Ways to switch layer 2 off from the command line are refused.

The policy comes from `release.py`: `"branches"` in data/projects/<name>/project.json, else the release branch's
«word+window». A project of this folder is guarded; any other repository passes untouched. A guard that
cannot load or answer still refuses the words of a write and lets every other Bash call through.
"""
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import release  # noqa: E402  (the shared policy: window, branch, approvals)
except BaseException:                 # a broken import must not stop every Bash call of the session
    release = None

# The guard's own budget, in seconds: every gh and git call takes its slice of it, and the hook answers
# before Claude Code stops it. The settings entry gives the hook 30 s; this leaves room to answer.
BUDGET = 20.0
# A cheap net before any parsing: no `gh` or `git` word, no work. Everything else is parsed, not grepped.
CANDIDATE = re.compile(r"(?:^|[^\w.-])(?:gh|git)(?:[^\w.-]|$)")
URL = re.compile(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)")
PULL = re.compile(r"repos/([^/\s]+)/([^/\s]+)/pulls/(\d+)/merge")
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# The words of a write, for a guard that cannot load or answer: only these are refused then.
WRITE_WORDS = re.compile(r"\bgh\b[^\n]*\b(?:merge|api)\b|\bgit\b[^\n]*\bpush\b")
# A heredoc body is data: the line of its operator stays a command, everything up to the terminator goes.
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
# `command`, `env`, `exec`, `nohup`, `time` and `nice` pass a command through unchanged, and so is a shell
# keyword in front of a command (`do git push …`). Anything else in front of a `git`/`gh` word (`sudo`,
# `xargs`) is a form the guard cannot name, and it refuses it.
WRAPPERS = {"command", "env", "exec", "nohup", "time", "nice",
            "do", "then", "else", "elif", "if", "while", "until"}
# Programs that run their arguments as a command: a git/gh word behind one is a write the guard cannot
# name. The same words in a text argument — a commit message, a grep pattern — are no command at all.
EXECUTORS = {"sudo", "doas", "su", "xargs", "eval", "bash", "sh", "zsh", "fish"}


# ---------------------------------------------------------------- reading a command line

def split_parts(cmd):
    """[(text, depth)]: the command cut at «&&», «||», «;», «|», newlines, subshells and command substitutions.

    Quotes keep their separators. A closing parenthesis never sticks to the text before it, so
    `(git push origin main)` gives the part `git push origin main`, not `main)`. Depth tells a part inside
    `( … )` or `$( … )` from a part of the same shell.
    """
    out, cur, quote, depth, k = [], [], None, 0, 0

    def flush():
        text = "".join(cur).strip()
        if text:
            out.append((text, depth))
        cur.clear()

    while k < len(cmd):
        ch = cmd[k]
        if quote == "'":
            cur.append(ch)
            if ch == "'":
                quote = None
            k += 1
            continue
        if quote == '"':
            if ch == "\\" and k + 1 < len(cmd):
                cur.append(ch + cmd[k + 1])
                k += 2
                continue
            if ch == '"':
                quote = None
                cur.append(ch)
                k += 1
                continue
            if ch == "$" and cmd[k + 1:k + 2] == "(":
                flush()
                depth += 1
                k += 2
                continue
            if ch == "`":
                flush()
                depth += 1
                k += 1
                continue
            cur.append(ch)
            k += 1
            continue
        if ch in "'\"":
            quote = ch
            cur.append(ch)
            k += 1
            continue
        if ch == "\\" and k + 1 < len(cmd):
            cur.append(ch + cmd[k + 1])
            k += 2
            continue
        if ch == "$" and cmd[k + 1:k + 2] == "(":
            flush()
            depth += 1
            k += 2
            continue
        if ch == "`":
            flush()
            depth += 1
            k += 1
            continue
        if ch == "(":
            flush()
            depth += 1
            k += 1
            continue
        if ch == ")":
            flush()
            depth = max(0, depth - 1)
            k += 1
            continue
        if ch in ";&|\n":
            if ch in "&|" and "".join(cur).rstrip().endswith((">", "<")):
                cur.append(ch)                     # a redirect (2>&1), not a separator
                k += 1
                continue
            flush()
            k += 1
            continue
        cur.append(ch)
        k += 1
    flush()
    return out


def unquoted(line, pos):
    """True when `pos` of this line is outside both kinds of quotes: `<<EOF` there starts a heredoc."""
    quote, i = None, 0
    while i < pos:
        ch = line[i]
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        i += 1
    return quote is None


def strip_heredocs(cmd):
    """The command without heredoc bodies: a body is data that a program reads, never a command of its own.

    `cat <<'EOF'` keeps its line; every line up to the terminator goes. A heredoc that is never closed takes
    the rest of the text with it, which is what the shell would do with a command that cannot run.
    """
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        out.append(lines[i])
        ends = [m.group(2) for m in HEREDOC.finditer(lines[i]) if unquoted(lines[i], m.start())]
        i += 1
        for end in ends:
            while i < len(lines) and lines[i].strip() != end:
                i += 1
            i += 1                                     # the terminator line itself
    return "\n".join(out)


def tokens(part):
    try:
        return shlex.split(part)
    except ValueError:
        return part.split()


def option(toks, names):
    for k, t in enumerate(toks):
        if t in names and k + 1 < len(toks):
            return toks[k + 1]
        for n in names:
            if t.startswith(n + "="):
                return t.split("=", 1)[1]
    return ""


def strip_prefix(toks):
    """(env, words, wrapped): the leading assignments, `command`/`env`-style wrappers and their flags off.

    `wrapped` says a wrapper was in front of the command: a `git`/`gh` word that then does not stand first
    (`nice -n 10 git push`) is a write the guard cannot name, not an argument of some other program.
    """  # noqa: D401
    env, i, wrapped = {}, 0, False
    while i < len(toks) and toks[i] in WRAPPERS:
        wrapped, i = True, i + 1
        while i < len(toks) and (toks[i].startswith("-") or ASSIGN.match(toks[i])):
            name, _sep, val = toks[i].partition("=")
            if ASSIGN.match(toks[i]):
                env[name] = val
            i += 1
    while i < len(toks) and ASSIGN.match(toks[i]):
        name, val = toks[i].split("=", 1)
        env[name] = val
        i += 1
    return env, toks[i:], wrapped


def program_index(words):
    """The index of the `git`/`gh` word of this command, or -1.

    Only the first word is a program position. `git`/`gh` anywhere else is an argument: a commit message, a
    grep pattern, an echo, a python -c string — text, not a command.
    """
    if words and os.path.basename(words[0]) in ("git", "gh"):
        return 0
    return -1


GIT_VALUE_GLOBAL = {"-C": "-C", "--git-dir": "--git-dir", "--work-tree": "--work-tree",
                    "--namespace": "--namespace", "--exec-path": "--exec-path", "-c": "-c"}
GIT_FLAG_GLOBAL = {"-p", "--paginate", "-P", "--no-pager", "--bare", "--no-replace-objects",
                   "--literal-pathspecs", "--no-optional-locks", "--version", "-v", "-h", "--help"}


def git_global(rest):
    """(index past the global options, {option: value}, problem) of the tokens after `git`."""
    got, i = {}, 0
    while i < len(rest):
        t = rest[i]
        if t in GIT_VALUE_GLOBAL:
            if i + 1 >= len(rest):
                return i, got, f"{t} without a value"
            got[GIT_VALUE_GLOBAL[t]] = rest[i + 1]
            i += 2
            continue
        hit = next((k for k in GIT_VALUE_GLOBAL if t.startswith(k + "=")), "")
        if hit:
            got[GIT_VALUE_GLOBAL[hit]] = t.split("=", 1)[1]
            i += 1
            continue
        if t in GIT_FLAG_GLOBAL:
            i += 1
            continue
        break
    return i, got, ""


def action_of(words):
    """{'kind': 'pr'|'api'|'push'|'config', …} when this part writes into a branch, else None."""
    idx = program_index(words)
    if idx < 0:
        return None
    base = os.path.basename(words[idx])
    rest = words[idx + 1:]
    if base == "gh":
        i = 0
        while i < len(rest) and rest[i].startswith("-"):
            i += 1
        if rest[i:i + 2] == ["pr", "merge"]:
            return {"kind": "pr", "args": rest[i + 2:]}
        if rest[i:i + 1] == ["api"]:
            return {"kind": "api", "args": rest[i + 1:]}
        return None
    i, got, problem = git_global(rest)
    sub = rest[i] if i < len(rest) else ""
    if sub == "push":
        return {"kind": "push", "args": rest[i + 1:], "global": got, "problem": problem}
    if sub == "config":
        return {"kind": "config", "args": rest[i + 1:], "global": got, "problem": problem}
    return None


def config_overrides(words):
    """The config keys a command line overrides with `-c` / `--config-env`."""
    keys = []
    for i, t in enumerate(words):
        if t == "-c" and i + 1 < len(words):
            keys.append(words[i + 1].split("=", 1)[0])
        elif t.startswith("-c") and len(t) > 2:
            keys.append(t[2:].split("=", 1)[0])
        elif t == "--config-env" and i + 1 < len(words):
            keys.append(words[i + 1].split("=", 1)[0])
        elif t.startswith("--config-env="):
            keys.append(t.split("=", 1)[1].split("=", 1)[0])
    return keys


def tamper_reason(env, words, act):
    """The reason this command switches the pre-push layer off, or «».

    Layer 2 is a hook of git. `--no-verify`, a `-c` that rewrites the hook, a config command that rewrites
    it, and a GIT_CONFIG_* environment all turn it off for the write in hand: each one is refused.
    """
    for name in env:
        if name.startswith("GIT_CONFIG"):
            return (f"{name}=… rewrites the git config of one command, which can switch the pre-push "
                    "merge guard off. Run the plain command instead.")
    for key in config_overrides(words):
        if key.startswith("hook.") or key == "core.hooksPath":
            return (f"-c {key}=… rewrites the hooks of one command. The pre-push merge guard cannot be "
                    "switched off from a command line.")
    if act and act["kind"] == "push" and "--no-verify" in act["args"]:
        return ("git push --no-verify skips the pre-push merge guard. Run the push without it.")
    return ""


def config_write_key(args):
    """The key a `git config …` call writes, or «» when it only reads."""
    writing = any(t in ("--unset", "--unset-all", "--add", "--replace-all", "--rename-section",
                        "--remove-section", "--edit") or t.startswith(("--unset=", "--rename-section="))
                  for t in args)
    positional = [t for t in args if not t.startswith("-")]
    for i, t in enumerate(args):
        if t in ("--file", "-f", "--blob", "--type", "-t", "--default") and i + 1 < len(args):
            positional = [x for x in positional if x != args[i + 1]]
    if not positional:
        return ""
    if len(positional) >= 2 or writing:
        return positional[0]
    return ""                                        # one argument and no flag: a read


# ---------------------------------------------------------------- the repository of a call

def repo_at(folder, env, ctx):
    """(repo, problem): the GitHub repository a gh/git call in this folder works on.

    `GIT_DIR` and `GH_REPO` change what the shell commands below it write to; a folder whose origin cannot
    be read is a problem, not an empty answer.
    """
    if env.get("GIT_DIR"):
        git_dir = env["GIT_DIR"]
        if not os.path.isabs(git_dir):
            git_dir = os.path.join(folder or ".", git_dir)
        args = ["git", "--git-dir", git_dir]
        if env.get("GIT_WORK_TREE"):
            args += ["--work-tree", env["GIT_WORK_TREE"]]
        ok, out = release.sh2(args + ["config", "--get", "remote.origin.url"], 8)
        if not ok or not out:
            return "", f"GIT_DIR={env['GIT_DIR']}: its origin cannot be read"
        repo = release.norm_repo(out)
        return repo, ("" if repo else f"GIT_DIR={env['GIT_DIR']}: its origin is no GitHub repository")
    if env.get("GH_REPO"):
        repo = release.norm_repo(env["GH_REPO"]) or env["GH_REPO"].strip()
        return repo, ("" if "/" in repo else f"GH_REPO={env['GH_REPO']} is not owner/repo")
    if not folder:
        return "", "the folder of the command is unknown"
    if not os.path.isdir(folder):
        return "", f"the folder {folder} is not there"
    if folder in ctx["repos"]:
        return ctx["repos"][folder]
    code, out = release.sh_code(["git", "-C", folder, "remote", "get-url", "origin"], 8)
    # 2 is git's «No such remote»; another failure inside a repository is an unknown, not an answer
    if code not in (0, 2) and (code < 0 or os.path.exists(os.path.join(folder, ".git"))):
        answer = ("", f"git did not answer for {folder}, so its origin is unknown")
    elif code or not out:
        answer = ("", "")                             # no git, or no origin: a confirmed answer
    else:
        repo = release.norm_repo(out)
        answer = (repo, "" if repo else f"{out} is no GitHub repository")
    ctx["repos"][folder] = answer
    return answer


# ---------------------------------------------------------------- the PR, by gh

def pr_info(repo, ref, ctx):
    """(info, why_not): the PR's number, base branch, head commit and checks, or why gh could not tell."""
    if not repo:
        return None, "the repository is unknown"
    gh = release.program("gh")
    if not gh:
        return None, "gh is not installed"
    args = [gh, "pr", "view"] + ([str(ref)] if ref else []) + \
        ["--repo", repo, "--json", "number,baseRefName,headRefOid,state,statusCheckRollup"]
    ok, out = release.sh2(args, 20)
    if not ok:
        return None, f"gh pr view {ref or '(the current branch)'} --repo {repo} failed"
    try:
        data = json.loads(out or "{}")
    except ValueError:
        return None, f"gh pr view gave no JSON for {repo}#{ref}"
    if not isinstance(data, dict) or not data.get("baseRefName") or not data.get("number"):
        return None, f"gh pr view gave no base branch for {repo}#{ref}"
    return {"number": str(data["number"]), "base": data["baseRefName"], "head": data.get("headRefOid") or "",
            "state": data.get("state") or "", "checks": data.get("statusCheckRollup") or []}, ""


def checks_state(checks, required=()):
    """(ok, detail): at least one real SUCCESS, none pending, none failed, each required check SUCCESS.

    SKIPPED and NEUTRAL are not green: a check that never ran proves nothing. A required check
    (project.json → "required_checks") must be SUCCESS on the PR's head, and a skipped one does not count.
    """
    if not checks:
        return False, "the PR has no checks"
    pending, failed, passed, skipped = [], [], [], []
    for c in checks:
        name = c.get("name") or c.get("context") or "?"
        if c.get("__typename") == "StatusContext" or ("state" in c and "status" not in c):
            st = (c.get("state") or "").upper()
            if st == "SUCCESS":
                passed.append(name)
            elif st in ("PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS"):
                pending.append(name)
            else:
                failed.append(f"{name} ({st.lower() or 'no state'})")
            continue
        st = (c.get("status") or "").upper()
        concl = (c.get("conclusion") or "").upper()
        if st and st != "COMPLETED":
            pending.append(name)
        elif concl == "SUCCESS":
            passed.append(name)
        elif concl in ("NEUTRAL", "SKIPPED"):
            skipped.append(name)
        else:
            failed.append(f"{name} ({concl.lower() or 'no conclusion'})")
    if failed:
        return False, f"{len(failed)} failed: {', '.join(failed[:3])}"
    if pending:
        return False, f"{len(pending)} not finished: {', '.join(pending[:3])}"
    missing = [r for r in required if r not in passed]
    if missing:
        return False, ("a required check did not pass: " + ", ".join(missing[:3])
                       + (f" (skipped: {', '.join(skipped[:3])})" if skipped else ""))
    if not passed:
        return False, ("every check is skipped or neutral: that is not green" if skipped
                       else "the PR has no checks")
    return True, f"all green ({len(passed)})"


# ---------------------------------------------------------------- the push, by git

PUSH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack", "--exec", "--upload-pack"}
PUSH_FLAGS = {"--all", "--mirror", "--tags", "--delete", "-d", "--prune", "--follow-tags", "--force", "-f",
              "--force-with-lease", "--no-verify", "--set-upstream", "-u", "--verbose", "-v", "-q", "--quiet",
              "--atomic", "--porcelain", "--no-thin", "--dry-run", "-n", "--progress", "--no-progress",
              "--ipv4", "--ipv6", "--thin"}


def push_args(args):
    """(repo option, refspecs, flags, problem) of the tokens after `git push`."""
    repo, refs, flags, i = "", [], set(), 0
    while i < len(args):
        t = args[i]
        if t in PUSH_VALUE:
            if i + 1 >= len(args):
                return repo, refs, flags, f"{t} without a value"
            if t == "--repo":
                repo = args[i + 1]
            i += 2
            continue
        for name in ("--repo", "--push-option", "--exec", "--receive-pack", "--upload-pack"):
            if t.startswith(name + "="):
                if name == "--repo":
                    repo = t.split("=", 1)[1]
                i += 1
                break
        else:
            if t.startswith("-"):
                flags.add(t.split("=", 1)[0])
                i += 1
                continue
            refs.append(t)
            i += 1
    return repo, refs, flags, ""


def dest_branch(dst):
    """The branch a refspec lands on; «» when it lands on something that is not a branch."""
    d = (dst or "").strip()
    if d.startswith("refs/heads/"):
        return d[len("refs/heads/"):]
    if d.startswith("refs/"):
        return ""
    return d


def git_context(folder, act, env):
    """The prefix of every git call of this push: `-C <folder>`, or the git dir the command names.

    `GIT_DIR`, `--git-dir`, `GIT_WORK_TREE` and `--work-tree` change which repository the command writes;
    the guard resolves the remote, the refs and the commits in that same context, with the folder as the
    working directory — the way the shell would run it.
    """
    opts = act.get("global") or {}
    git_dir = env.get("GIT_DIR") or opts.get("--git-dir") or ""
    work_tree = env.get("GIT_WORK_TREE") or opts.get("--work-tree") or ""
    pre = ["git"]
    if git_dir:
        pre += ["--git-dir", git_dir if os.path.isabs(git_dir) else os.path.join(folder or ".", git_dir)]
    if work_tree:
        pre += ["--work-tree", work_tree if os.path.isabs(work_tree)
                else os.path.join(folder or ".", work_tree)]
    if not git_dir and not work_tree:
        pre += ["-C", folder]
    return pre


def folder_branch(folder, ctx, pre=None):
    """(current branch, problem)."""
    pre = pre or ["git", "-C", folder]
    key = f"branch:{' '.join(pre)}"
    if key not in ctx["git"]:
        ok, out = release.sh2(pre + ["rev-parse", "--abbrev-ref", "HEAD"], 8, cwd=folder)
        branch = out.strip() if ok else ""
        ctx["git"][key] = ("" if branch == "HEAD" else branch,
                           "" if ok else f"the current branch of {folder} cannot be read")
    return ctx["git"][key]


def rev_sha(folder, rev, ctx, pre=None):
    """(sha, problem) of a revision in a folder."""
    pre = pre or ["git", "-C", folder]
    key = f"sha:{' '.join(pre)}:{rev}"
    if key in ctx["git"]:
        return ctx["git"][key]
    ok, out = release.sh2(pre + ["rev-parse", "--verify", f"{rev}^{{commit}}"], 8, cwd=folder)
    answer = (out.strip(), "") if ok and out.strip() else ("", f"the commit of {rev} cannot be read in {folder}")
    ctx["git"][key] = answer
    return answer


def default_remote(folder, ctx, pre=None):
    """The remote a push with no remote name uses: branch.<cur>.pushRemote, remote.pushDefault, origin."""
    pre = pre or ["git", "-C", folder]
    key = f"remote:{' '.join(pre)}:default"
    if key in ctx["git"]:
        return ctx["git"][key]
    branch, _problem = folder_branch(folder, ctx, pre)
    name = ""
    for conf in (f"branch.{branch}.pushRemote", "remote.pushDefault"):
        ok, out = release.sh2(pre + ["config", "--get", conf], 5, cwd=folder)
        if ok and out.strip():
            name = out.strip()
            break
    ctx["git"][key] = name or "origin"
    return ctx["git"][key]


def is_url(value):
    """True when the push target is a URL or a path, not the name of a configured remote."""
    return "://" in value or "@" in value or os.path.isabs(value) or value.startswith(("~", "./", "../"))


def remote_urls(folder, remote, ctx, pre=None):
    """(urls, problem): the URLs this push really goes to, as git itself resolves them (pushurl, insteadOf).

    Three answers are told apart, because they are not the same evidence: a URL git gives is the target; a
    remote git does not know is a confirmed «nothing is written»; a git call that did not answer is an
    unknown, and a push is never let through on an unknown.
    """
    pre = pre or ["git", "-C", folder]
    if is_url(remote):
        return [remote], ""
    if not remote:
        remote = default_remote(folder, ctx, pre)
    key = f"urls:{' '.join(pre)}:{remote}"
    if key in ctx["git"]:
        return ctx["git"][key]
    code, out = release.sh_code(pre + ["remote", "get-url", "--push", "--all", remote], 5, cwd=folder)
    if code < 0:
        answer = ([], f"git did not answer for the remote {remote!r} of {folder}")
    elif code == 0:
        answer = ([u.strip() for u in (out or "").splitlines() if u.strip()], "")
    elif code == 2:
        answer = ([], "")                              # «No such remote»: that push writes nothing
    else:
        answer = ([], f"git failed on the remote {remote!r} of {folder} (exit {code})")
    ctx["git"][key] = answer
    return answer


def config_push_refs(folder, remote, ctx, pre=None):
    """(refspecs, problem): the refspecs `remote.<n>.push` adds when the command names none."""
    pre = pre or ["git", "-C", folder]
    key = f"pushrefs:{' '.join(pre)}:{remote}"
    if key in ctx["git"]:
        return ctx["git"][key]
    code, out = release.sh_code(pre + ["config", "--get-all", f"remote.{remote}.push"], 5, cwd=folder)
    refs = [r.strip() for r in (out or "").splitlines() if r.strip()] if code == 0 else []
    problem = "" if code in (0, 1) else f"git did not give the push refspecs of {remote!r} in {folder}"
    ctx["git"][key] = (refs, problem)
    return ctx["git"][key]


def foreign_problem(url, ctx):
    """Why a URL of another host may still be a project's repository, or «».

    An ssh alias of ~/.ssh/config is how a remote names github.com without saying so. A name without a dot
    that ssh does not resolve to another host, with the path of a configured repository, may be exactly that
    alias: the push is refused rather than passed. A host with a dot (gitlab.com, notgithub.com) is simply
    another host, and a local path is no repository at all.
    """
    repo = release.repo_tail(url)
    host = release.url_parts(url)[0]
    if not repo or not host or "." in host:
        return ""
    real = release.ssh_host(host)
    if real and real != host:
        return ""                                      # a real alias, resolved to another host
    proj, _problem = release.project_of(repo, "", ctx["origins"])
    if not proj:
        return ""
    return (f"{url}: the host {host!r} answers to no ssh alias, and its path is the repository of "
            f"{proj['name']}: the guard cannot tell where this push goes")


def remote_repo(folder, remote, ctx, pre):
    """(repo, problem): the GitHub repository a push to `remote` writes, or why the guard cannot tell.

    It is resolved before the refspecs are read: the project of a push is known even when the set of
    branches it writes is not, and a remote of another host (GitLab, a local path) passes untouched.
    """
    if is_url(remote):
        urls = [remote]
    else:
        urls, problem = remote_urls(folder, remote, ctx, pre)
        if problem:
            return "", problem
    repos = set()
    for url in urls:
        repo = release.norm_repo(url)
        if repo:
            repos.add(repo)
            continue
        problem = foreign_problem(url, ctx)
        if problem:
            return "", problem
    if len(repos) > 1:
        return "", (f"the remote {remote!r} pushes to several repositories "
                    f"({', '.join(sorted(repos))}): the guard cannot tell which")
    return (repos.pop() if repos else ""), ""


def push_action(act, folder, ctx, env=None):
    """(targets, problem, repo): what a `git push` writes, why the guard cannot tell, and its repository.

    A target the guard cannot name — a wildcard refspec, `--mirror`, the matching refspec «:», a refspec
    from the config it cannot read, a detached head with no refspec — is a problem: the set of branches is
    unknown, and an unknown set is refused on a project with a protected branch.
    """
    pre = git_context(folder, act, env or {})
    repo_opt, refs, flags, problem = push_args(act["args"])
    if problem:
        return [], problem, ""
    if act.get("problem"):
        return [], act["problem"], ""
    if "--dry-run" in flags or "-n" in flags:
        return [], "", ""                              # a dry run writes nothing
    if not repo_opt and refs:
        repo_opt, refs = refs[0], refs[1:]
    remote = repo_opt or default_remote(folder, ctx, pre)
    repo, repo_problem = remote_repo(folder, remote, ctx, pre)
    if repo_problem:
        return [], repo_problem, ""
    if not repo:
        return [], "", ""                              # another host or a local path: not one of ours
    if "--mirror" in flags:
        return [], "git push --mirror: the set of branches it writes is every ref of the remote", repo
    current, current_problem = folder_branch(folder, ctx, pre)
    if "--all" in flags:
        ok, out = release.sh2(pre + ["for-each-ref", "--format=%(refname:short)", "refs/heads"], 8,
                              cwd=folder)
        if not ok:
            return [], f"the branches of {folder} cannot be read (git for-each-ref)", repo
        refs = [r for r in out.splitlines() if r.strip()]
    elif "--tags" in flags and not refs and "--delete" not in flags and "-d" not in flags:
        return [], "", repo                            # tags only: no branch moves
    elif not refs:
        refs, refs_problem = config_push_refs(folder, remote, ctx, pre)
        if refs_problem:
            return [], refs_problem, repo
        if not refs:
            if current_problem:
                return [], current_problem, repo
            if not current:
                return [], (f"the current branch of {folder} is detached: the branch a bare push writes "
                            "is unknown"), repo
            refs = [current]
    deleting = "--delete" in flags or "-d" in flags
    targets = []
    for raw in refs:
        ref = raw.lstrip("+")
        if "@{" in ref:
            return [], f"the refspec {raw!r} names its target by a revision expression: the guard cannot tell", repo
        if "*" in ref:
            return [], f"the refspec {raw!r} holds a wildcard: the set of branches is unknown", repo
        if deleting:
            src, dst = "", ref
        elif ":" in ref:
            src, dst = ref.split(":", 1)
        else:
            src, dst = ref, ref
        if not src and not dst:
            return [], ("the refspec «:» pushes the matching branches, whatever they are: the set of "
                        "branches is unknown"), repo
        delete_this = deleting or not src              # `git push origin :branch` deletes that branch
        branch = dest_branch(dst)
        if not branch:
            continue                                   # a tag or another ref: not a branch
        if branch == "HEAD":                           # `git push origin HEAD` writes the current branch
            if not current:
                return [], (f"the current branch of {folder} is detached: the branch "
                            f"{raw!r} writes is unknown"), repo
            branch = current
        rev = "HEAD" if src in ("", "HEAD") else src
        if delete_this:
            targets.append({"branch": branch, "head": None, "head_problem": "", "deleting": True})
            continue
        sha, sha_problem = rev_sha(folder, rev, ctx, pre)
        targets.append({"branch": branch, "head": sha, "head_problem": sha_problem})
    return targets, "", repo


# ---------------------------------------------------------------- how one write is decided

def judge(proj, repo, kind, ref, branch, head, info, head_problem="", pinned="", pin_style="flag"):
    """(verdict, reason, used) of one write into `branch` of this project.

    `verdict` is «allow», «deny», or None when this branch has no policy. `used` is the approval to record
    as used up. `head` is the commit the write carries; «» means it could not be read (`head_problem` says
    why) and None means the action carries no commit at all, as a branch deletion does. `pinned` is the
    commit the command itself makes the write conditional on (`--match-head-commit`, the REST `sha` field):
    a merge that names no commit is refused on the owner's word, because the branch can move between this
    check and the write.
    """
    name = proj["name"]
    meta = proj["meta"]
    if proj.get("state") == "broken":
        return "deny", (f"data/projects/{name}/project.json is not valid JSON, so the rules of {name} are unknown. "
                        "Nothing is written: fix the file first."), None
    if "branches" in meta and not isinstance(meta["branches"], dict):
        return "deny", (f"{name}: «branches» in data/projects/{name}/project.json is not an object, so the policy "
                        "of its branches cannot be read. Nothing is written: fix the file first."), None
    rule = meta.get("release")
    broken = release.window_problem(rule)
    if broken:
        return "deny", (f"{name}: {broken}, so the window of {name} cannot be read. Nothing is written: fix "
                        f"data/projects/{name}/project.json (bin/genius release set {name} --after 19:00)"), None
    rel, rel_problem = release.release_branch_checked(proj["path"], meta)
    expr, listed = release.policy_for(meta, branch, rel)
    if not listed and not rel:
        return "deny", (f"{name}: {rel_problem}, so {branch} may be the release branch. Nothing is written."), None
    if not listed and expr is None:
        return None, "", None                          # a branch nobody protects
    if not isinstance(expr, str) or not expr.strip():
        return "deny", (f"the policy of {name} on {branch} is {expr!r}: an empty or unreadable policy is not "
                        f"«no policy». Nothing is written: bin/genius release policy {name} {branch} "
                        "word+window"), None
    groups, why = release.parse_policy(expr)
    if groups is None:
        return "deny", (f"the policy «{expr}» of {name} on {branch} is not valid ({why}). Nothing is written: "
                        f"bin/genius release policy {name} {branch} word+window"), None
    path, appr, why_not = (release.load_approval(kind, repo, ref, branch, head)
                           if any(t in ("word", "window") for g in groups for t in g) else (None, None, ""))
    if appr is None and head == "" and head_problem and any("word" in g for g in groups):
        return "deny", (f"{ref} → {branch} of {name}: {head_problem}, so the approval cannot be tied to a "
                        "commit. Nothing is written."), None
    win = release.window(rule)
    decided = isinstance(rule, dict) and bool(rule.get("none"))   # an explicit «no window» decision
    daytime = bool(appr and appr.get("now"))
    green_ok, green_why = False, ""
    if any("green" in g for g in groups):
        if kind in ("push", "delete"):
            green_why = "a direct push cannot show the checks"
        elif info is None:
            green_why = "the checks of the PR cannot be read (gh)"
        else:
            required = meta.get("required_checks")
            green_ok, green_why = checks_state(info.get("checks") or [],
                                               [str(r) for r in required] if isinstance(required, list) else [])

    def passes(tok):
        if tok == "word":
            return appr is not None
        if tok == "window":
            # A window token needs a release decision: an explicit «none» passes, a missing one does not.
            return decided or bool(win and (win["open"] or daytime))
        return green_ok

    unmet = []
    for g in groups:
        miss = [t for t in g if not passes(t)]
        if not miss:
            if appr is not None and "word" in g and kind == "pr" and pinned != (appr.get("head") or ""):
                want = appr.get("head") or ""
                run = (f"gh api -X PUT repos/{repo}/pulls/{ref}/merge -f sha={want}" if pin_style == "field"
                       else f"gh pr merge {ref} --repo {repo} --match-head-commit {want}")
                return "deny", (f"{repo}#{ref} → {branch} of {name}: the command must name the commit the "
                                f"owner approved, or the branch can move between this check and the write. "
                                f"Nothing is written: run {run}"), None
            verb = "pushed" if kind == "push" else "merged"
            return "allow", (f"{repo}#{ref} → {branch} of {name}: the policy «{expr}» is met ({kind}, "
                             f"{verb} on the owner's terms)"), ((path, appr) if appr is not None else None)
        unmet.append(miss)

    def fix(tok):
        if tok == "word":
            if kind == "delete":
                return (f"deleting a branch is its own action, and no approval for a write covers it: "
                        f"{branch} of {name} is deleted by the owner, not on a merge word")
            said = f"the owner approves: bin/genius ok merge {repo}#{ref}"
            return said + (f" (the approval in place cannot be used: {why_not})" if why_not else "")
        if tok == "window":
            if not isinstance(rule, dict) or not (rule.get("none") or rule.get("after") or rule.get("before")):
                return (f"{name} has no release decision, and a missing one is not «no window»: "
                        f"bin/genius release set {name} --after 19:00, or bin/genius release none {name}")
            return ("wait for the window (" + release.window_line(rule) + "), or the owner approves a "
                    f"daytime release: bin/genius ok merge {repo}#{ref} --now")
        if kind in ("push", "delete"):
            return ("a direct push cannot prove the checks: push a branch and open a PR, or the owner "
                    f"approves: bin/genius ok merge {repo}#{ref}")
        return green_why + (" — wait for CI or fix the failing check" if green_ok is False else "")

    said = "; ".join("/".join(miss) + " — " + " · ".join(fix(t) for t in miss) for miss in unmet)
    return "deny", f"{repo}#{ref} → {branch} of {name}: the policy «{expr}» is not met. {said}", None


def guarded(repo, folder, ctx):
    """(project, problem): the project this write touches, or why the guard cannot tell."""
    key = f"project:{repo}:{folder}"
    if key not in ctx["project"]:
        ctx["project"][key] = release.project_of(repo, folder, ctx["origins"])
    return ctx["project"][key]


def read_action(act, repo, folder, ctx):
    """(problem, targets, repo): what this action writes, why the guard cannot tell, and the repository.

    Every target is a dict: a PR by its canonical number, with the commit its command pins; or a branch of
    a push. The repository of the action is returned too, because the project comes second: a full PR URL, a
    push URL or a REST placeholder names its own repository, whatever folder the command is typed in.
    """
    kind = act["kind"]
    if kind == "pr":
        args = act["args"]
        ref, repo_opt, pin = "", "", ""
        auto = "--auto" in args
        i = 0
        while i < len(args):
            t = args[i]
            if t in ("-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject",
                     "--match-head-commit", "--author-email"):
                if i + 1 >= len(args):
                    return f"{t} without a value", [], ""
                if t in ("-R", "--repo"):
                    repo_opt = args[i + 1]
                elif t == "--match-head-commit":
                    pin = args[i + 1]
                i += 2
                continue
            if t.startswith("--repo=") or t.startswith("-R="):
                repo_opt = t.split("=", 1)[1]
                i += 1
                continue
            if t.startswith("--match-head-commit="):
                pin = t.split("=", 1)[1]
                i += 1
                continue
            if t.startswith("-"):
                i += 1
                continue
            if not ref:
                ref = t
            i += 1
        repo = repo_opt or repo
        if not repo:
            repo, problem = repo_at(folder, act.get("env") or {}, ctx)
            if problem:
                return problem, [], ""
        url = URL.search(ref)
        if url:
            repo, ref = f"{url.group(1)}/{url.group(2)}", url.group(3)
        elif re.fullmatch(r"[^/\s]+/[^/\s]+#\d+", ref):
            repo, ref = ref.split("#", 1)[0], ref.split("#", 1)[1]
        if "--disable-auto" in act["args"]:
            return "", [], ""                          # cancels a scheduled merge: it writes no branch
        info, why_not = pr_info(repo, ref, ctx)
        if info is None:
            return f"{repo or 'the repository'}#{ref or '?'}: {why_not}, so its base branch and commit are " \
                   "unknown", [], ""
        return "", [{"kind": "pr", "ref": info["number"], "branch": info["base"], "head": info["head"],
                     "info": info, "repo": repo, "auto": auto, "pinned": pin, "pin_style": "flag"}], repo
    if kind == "api":
        args = act["args"]
        method, path, pin = "", "", ""
        fields = False
        i = 0
        while i < len(args):
            t = args[i]
            if t in ("-X", "--method") and i + 1 < len(args):
                method = args[i + 1].upper()
                i += 2
                continue
            if t.startswith("--method="):
                method = t.split("=", 1)[1].upper()
                i += 1
                continue
            if t.startswith("-X") and len(t) > 2:
                method = t[2:].upper()
                i += 1
                continue
            if t in ("-f", "-F", "--raw-field", "--field") and i + 1 < len(args):
                name, _sep, value = args[i + 1].partition("=")
                if name.strip() == "sha":
                    pin = value
            elif t.startswith(("--field=", "--raw-field=")):
                name, _sep, value = t.split("=", 1)[1].partition("=")
                if name.strip() == "sha":
                    pin = value
            if t in ("-f", "-F", "--raw-field", "--field", "--input") or t.startswith(
                    ("--raw-field=", "--field=", "--input=")):
                fields = True
            if t.startswith("-"):
                i += 2 if t in ("-H", "--header", "--jq", "-q", "--template", "-p", "--preview",
                                "--cache", "--hostname", "-f", "-F", "--raw-field", "--field",
                                "--input", "--method", "-X") else 1
                continue
            if not path:
                path = t
            i += 1
        if "{owner}" in path or "{repo}" in path:      # filled in by gh from the current repository
            base, base_problem = repo_at(folder, act.get("env") or {}, ctx)
            if base_problem:
                return base_problem, [], ""
            owner, _sep, name = base.partition("/")
            if not owner or not name:
                return (f"{path}: gh fills {{owner}} and {{repo}} from the current repository, and this "
                        f"folder ({folder}) has none"), [], ""
            path = path.replace("{owner}", owner).replace("{repo}", name)
        m = PULL.search(path)
        if not m:
            return "", [], ""
        method = method or ("POST" if fields else "GET")
        if method not in ("PUT", "POST"):
            return "", [], ""                          # a GET of the merge endpoint writes nothing
        repo = f"{m.group(1)}/{m.group(2)}"
        info, why_not = pr_info(repo, m.group(3), ctx)
        if info is None:
            return f"{repo}#{m.group(3)}: {why_not}, so its base branch and commit are unknown", [], ""
        return "", [{"kind": "pr", "ref": info["number"], "branch": info["base"], "head": info["head"],
                     "info": info, "repo": repo, "auto": False, "pinned": pin, "pin_style": "field"}], repo
    # push
    folder = folder or ""
    global_opts = act.get("global") or {}
    if global_opts.get("-C"):
        target = global_opts["-C"]
        folder = target if os.path.isabs(target) else os.path.abspath(os.path.join(folder or ".", target))
    if not folder or not os.path.isdir(folder):
        return f"the folder of the push ({folder or '?'}) is not there", [], ""
    targets, problem, repo = push_action(act, folder, ctx, act.get("env") or {})
    if problem:
        return problem, [], repo
    if not repo:
        return "", [], ""                              # another host or a local path: untouched
    out = [{"kind": "delete" if t.get("deleting") else "push", "ref": t["branch"], "branch": t["branch"],
            "head": t["head"], "head_problem": t["head_problem"], "info": None, "repo": repo, "auto": False}
           for t in targets]
    return "", out, repo


# ---------------------------------------------------------------- the whole command

def decide(cmd, cwd):
    """(«allow»|«deny»|«ask»|None, reason, count) of the whole command.

    The repository comes first and the project second: a command that names its own repository — a full PR
    URL, a push URL, a REST placeholder — is judged on the repository it really writes, not on the one of
    the folder it is typed in.

    A deny of any part wins. An allow is given only to a Bash call that is one guarded action and nothing
    else: a merge must stand alone in its call, and any other part sends the command back to Claude Code's
    own question («ask»), so the guard never waves a compound command through on the strength of one write.
    The approval is recorded as used at the very end, only when the answer is «allow» — a refused or
    questioned call keeps the owner's word.
    """
    parts = split_parts(strip_heredocs(cmd))
    ctx = {"repos": {}, "git": {}, "origins": {}, "project": {}}
    folder = os.path.abspath(os.path.expanduser(cwd or "."))
    stack = []
    allow_reason, allowed_part, allowed_kind, pending = "", None, "", None
    writes, others = 0, 0
    for index, (text, depth) in enumerate(parts):
        while depth < len(stack):
            folder = stack.pop()
        if depth > len(stack):
            stack.append(folder)
        env, words, wrapped = strip_prefix(tokens(text))
        if not words:
            continue                                   # only assignments: the context of the command
        if words[0] == "cd":
            target = words[1] if len(words) > 1 else ""
            if not target or target == "-" or "$" in target:
                folder = ""                            # the folder is a runtime value: unknown
            else:
                here = folder or os.getcwd()
                folder = os.path.abspath(os.path.join(here, os.path.expanduser(target)))
            continue
        act = action_of(words)
        if not act:
            behind = next((w for w in words if os.path.basename(w) in ("git", "gh")), "")
            if (words[0] in EXECUTORS and CANDIDATE.search(text)) or (behind and wrapped):
                return "deny", (f"a git/gh command behind «{words[0]}» is a form this guard cannot read, "
                                "so it cannot tell what it writes. Run the plain gh/git command "
                                "instead."), 0
            others += 1
            continue
        writes += 1
        act["env"] = env
        tamper = tamper_reason(env, words, act)
        if act["kind"] == "config":
            key = config_write_key(act["args"])
            if key and (key.startswith("hook.") or key == "core.hooksPath"):
                proj, problem = guarded("", folder, ctx)
                if problem:
                    return "deny", problem + ". Nothing is written.", 0
                if proj or any(t in ("--global", "--system") for t in act["args"]):
                    return "deny", (f"git config {key} rewrites the hooks of the project(s) — a global "
                                    "one of every project. The pre-push merge guard is put in place and "
                                    "taken away by bin/genius release hooks on|off; nothing is written."), 0
            continue
        repo = ""
        if act["kind"] == "pr":
            repo = (option(act["args"], ("-R", "--repo")) or env.get("GH_REPO")
                    or repo_at(folder, env, ctx)[0])
        elif act["kind"] == "api":
            m = PULL.search(text)
            repo = f"{m.group(1)}/{m.group(2)}" if m else repo_at(folder, env, ctx)[0]
        problem, targets, action_repo = read_action(act, repo, folder, ctx)
        if action_repo:                                # a push: its repository is known before its refs
            proj, project_problem = guarded(action_repo, folder, ctx)
            if project_problem:
                return "deny", project_problem + ". Nothing is written.", 0
            if proj and tamper:
                return "deny", tamper, 0
        if problem:
            return "deny", problem + ". Nothing is written.", 0
        for target in targets:
            proj, project_problem = guarded(target["repo"], folder, ctx)
            if project_problem:
                return "deny", project_problem + ". Nothing is written.", 0
            if not proj:
                continue
            if tamper:
                return "deny", tamper, 0
            if target.get("auto"):
                rel, _p = release.release_branch_checked(proj["path"], proj["meta"])
                expr, _listed = release.policy_for(proj["meta"], target["branch"], rel)
                groups = release.parse_policy(expr)[0] if isinstance(expr, str) else None
                if groups and any(t in ("word", "window") for g in groups for t in g):
                    return "deny", (f"--auto schedules the merge: the window and the owner's word would be "
                                    f"checked now and the write would happen later. Merge "
                                    f"{target['repo']}#{target['ref']} itself, inside the window."), 0
            verdict, reason, used = judge(proj, target["repo"], target["kind"], target["ref"],
                                          target["branch"], target["head"], target["info"],
                                          target.get("head_problem", ""), target.get("pinned", ""),
                                          target.get("pin_style", "flag"))
            if verdict == "deny":
                return "deny", reason, 0
            if verdict == "allow":
                allow_reason, allowed_part, allowed_kind = reason, index, target["kind"]
                # One push is judged twice when layer 2 runs: here and in the pre-push hook. The approval
                # is spent by the hook that writes (`git push` → pre-push); a gh merge has no second layer,
                # so its approval is spent here.
                if used and target["kind"] == "pr":
                    pending = used
    if allowed_part is None:
        return None, "", 0
    if writes + others > 1:
        if allowed_kind == "pr":
            return "deny", (f"{allow_reason}. A merge must be its own Bash call: run the merge alone, and "
                            "the rest in another call — the guard answers for one write, not for a "
                            "compound command."), 0
        return "ask", (f"{allow_reason}. The same Bash call holds more than this one action, so the guard "
                        "does not answer for the rest: confirm it here."), 0
    if pending:
        path, data = pending
        if not release.consume_approval(path, data):
            return "deny", (f"{allow_reason} — but the approval could not be recorded as used, so it may "
                            "already be spent. Nothing is written: ask the owner for a new word."), 0
    return "allow", allow_reason, 0


def prepush(argv):
    """Layer 2: the pre-push hook. `merge_guard.py prepush <remote> <url>`; git writes the refs on stdin.

    Each line is «<local ref> <local sha> <remote ref> <remote sha>». Here the targets are exact: whatever
    the command line said, whatever an alias, a script, a refspec from the config or `--mirror` did, these
    are the commits that land. The policy and the approval are the same as in layer 1, and this layer
    spends the approval of a `git push`, so one word cannot be used twice.

    Every ref is judged before any approval is spent: a push that is refused for one ref must not burn the
    word of another. A repository that is no project exits 0 at once, before stdin is even read; a project
    whose refs git did not write on stdin (the hook run by hand, a tty) is refused, because an empty answer
    here would be the whole protection gone.
    """
    if release is None:
        sys.stderr.write("genius-ai merge-guard: its own code does not load — nothing is pushed, fix the "
                         "guard first\n")
        return 1
    url = argv[1] if len(argv) > 1 else ""
    release.DEADLINE = time_mono() + BUDGET
    ctx = {"repos": {}, "git": {}, "origins": {}, "project": {}}
    try:
        repo = release.norm_repo(url)
        if not repo:
            problem = foreign_problem(url, ctx)
            if problem:
                sys.stderr.write("genius-ai merge-guard: " + problem + ". Nothing is pushed.\n")
                return 1
            return 0
        proj, problem = guarded(repo, "", ctx)
        if problem:
            sys.stderr.write("genius-ai merge-guard: " + problem + ". Nothing is pushed.\n")
            return 1
        if not proj:
            return 0
        if sys.stdin is None or sys.stdin.isatty():
            sys.stderr.write("genius-ai merge-guard: git did not write the refs of this push on stdin, so "
                             "the guard cannot tell what it updates. Nothing is pushed: run `git push`.\n")
            return 1
        spend = []
        raw = sys.stdin.read()
        for line in raw.splitlines():
            bits = line.split()
            if len(bits) < 4:
                continue
            local_ref, local_sha, remote_ref = bits[0], bits[1], bits[2]
            if not remote_ref.startswith("refs/heads/"):
                continue
            branch = remote_ref[len("refs/heads/"):]
            deleting = local_ref == "(delete)" or not local_sha.strip("0")
            head = None if deleting else local_sha
            verdict, reason, used = judge(proj, repo, "delete" if deleting else "push", branch, branch,
                                          head, None)
            if verdict == "deny":
                sys.stderr.write("genius-ai merge-guard: " + reason + "\n")
                return 1
            if used and used not in spend:
                spend.append(used)
        # The project's own linters, before the word is spent: a red lint must not burn an approval. They take
        # minutes, so the guard's budget for gh and git does not apply to them; a word that expired while they
        # ran is judged again.
        release.DEADLINE = None
        import prepush as checks
        if not checks.refs(proj, raw, (argv[0] if argv else "origin", url)):
            sys.stderr.write("genius-ai prepush: nothing is pushed. Fix it, commit, push again.\n")
            return 1
        for path, data in spend:
            if release.now() >= release.datetime.fromisoformat(data["until"]):
                sys.stderr.write("genius-ai merge-guard: the approval expired while the checks ran. Nothing is "
                                 "pushed.\n")
                return 1
        for used in spend:                             # every ref passed: only now is the word spent
            if not release.consume_approval(*used):
                sys.stderr.write("genius-ai merge-guard: an approval this push needs is already used up. "
                                 "Nothing is pushed: ask the owner for a new word.\n")
                return 1
        return 0
    except BaseException as e:                          # a push is never let through on a broken guard
        sys.stderr.write(f"genius-ai merge-guard: internal error ({type(e).__name__}: {e}) — nothing is "
                         "pushed, fix the guard first\n")
        return 1
    finally:
        release.DEADLINE = None


def broken(cmd, why):
    """(verdict, reason) of a guard that cannot answer: a write word is refused, everything else is silent.

    A broken guard must not stop the session. `pwd` is not a write and passes; a merge or a push cannot be
    judged, and a write is never let through unjudged.
    """
    if WRITE_WORDS.search(cmd):
        return "deny", (f"the merge guard {why}, so a command that writes cannot be judged. Nothing is "
                        "written: fix the guard first.")
    return None, ""


def hook():
    try:
        h = json.load(sys.stdin)
    except (ValueError, OSError, TypeError):
        return
    if not isinstance(h, dict) or h.get("tool_name") != "Bash":
        return
    cmd = (h.get("tool_input") or {}).get("command") or ""
    if not isinstance(cmd, str) or not CANDIDATE.search(cmd):
        return                                     # nothing that writes into a branch: silent, at once
    if release is None:
        verdict, reason = broken(cmd, "does not load its own policy module")
    else:
        release.DEADLINE = time_mono() + BUDGET
        try:
            verdict, reason, _n = decide(cmd, h.get("cwd") or os.getcwd())
        except BaseException as e:                 # a merge is never let through on a broken guard
            verdict, reason = broken(cmd, f"crashed ({type(e).__name__}: {e})")
        finally:
            release.DEADLINE = None
    if not verdict:
        return
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": verdict,
                                             "permissionDecisionReason": f"genius-ai merge-guard: {reason}"}},
                     ensure_ascii=False))


def time_mono():
    import time
    return time.monotonic()


# ---------------------------------------------------------------- the selftest

def selftest():
    """Fixed clock, a temporary root, a fake gh, a throwaway key and temp git repos: no Touch ID, no network.

    Layer 1 is judged in this process. Layer 2 is a real git hook: the selftest puts it into a temp repo and
    pushes into a bare remote of the same temp folder, so the wiring itself is what is tested — both hooks
    of the repo run, a refusal stops the push, the approval is spent by this layer.
    """
    import io
    import shutil
    import tempfile
    import threading
    import time
    from datetime import datetime

    tmp = tempfile.mkdtemp(prefix="merge-guard-")
    root = os.path.join(tmp, "root")
    demo = os.path.join(root, "demo")
    spaced = os.path.join(tmp, "demo clone")
    bare = os.path.join(tmp, "bare.git")
    own_log = os.path.join(tmp, "own-hook.log")
    os.makedirs(os.path.join(root, "data", "projects", "demo"))
    git = release.program("git") or shutil.which("git") or "/usr/bin/git"

    def g(*args, cwd=None):
        return subprocess_run([git] + list(args), cwd=cwd)

    g("init", "-q", "--bare", bare)
    for path in (demo, spaced):
        g("init", "-q", path)
        g("-C", path, "remote", "add", "origin", "https://github.com/acme/demo.git")
        g("-C", path, "symbolic-ref", "HEAD", "refs/heads/main")
        g("-C", path, "config", "user.email", "selftest@genius-ai")
        g("-C", path, "config", "user.name", "selftest")
        g("-C", path, "commit", "-q", "--allow-empty", "-m", "init")
    g("-C", demo, "branch", "12", "main")
    g("-C", demo, "remote", "add", "bare", bare)
    release._PROGRAMS["git"] = git
    release.ROOT = root
    release.CLOCK = None
    release.CLOCK = datetime(2026, 11, 25, 14, 0, tzinfo=release.zone("Europe/Berlin"))
    release.DEADLINE = None

    def write_meta(extra):
        meta = {"tag": "🧪 DM", "release": {"after": "19:00", "before": "23:00", "tz": "Europe/Berlin",
                                            "branch": "main"}}
        meta.update(extra)
        release.write_json(os.path.join(root, "data", "projects", "demo", "project.json"), meta)

    write_meta({})
    release.write_json(os.path.join(root, "genius.config.json"),
                       {"language": "uk", "projects": [{"name": "demo", "path": demo}]})

    bindir = os.path.join(tmp, "bin")
    os.makedirs(bindir)
    fake = os.path.join(bindir, "gh")
    with open(fake, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\n[ -n "$GENIUS_FAKE_HANG" ] && sleep "$GENIUS_FAKE_HANG"\n'
                '[ -n "$GENIUS_FAKE_FAIL" ] && exit 1\ncat "$GENIUS_FAKE_PR"\n')
    os.chmod(fake, 0o755)
    release._PROGRAMS["gh"] = fake
    pr_file = os.path.join(tmp, "pr.json")

    def pr(base="main", checks="green", number=12, head="a" * 40):
        sample = {"green": [{"__typename": "CheckRun", "name": "build", "status": "COMPLETED",
                             "conclusion": "SUCCESS"},
                             {"__typename": "StatusContext", "context": "e2e", "state": "SUCCESS"}],
                  "red": [{"__typename": "CheckRun", "name": "build", "status": "COMPLETED",
                           "conclusion": "FAILURE"}],
                  "pending": [{"__typename": "CheckRun", "name": "e2e", "status": "IN_PROGRESS",
                               "conclusion": ""}],
                  "skipped": [{"__typename": "CheckRun", "name": "e2e", "status": "COMPLETED",
                               "conclusion": "SKIPPED"}],
                  "none": []}[checks]
        with open(pr_file, "w", encoding="utf-8") as f:
            json.dump({"number": number, "baseRefName": base, "headRefOid": head, "state": "OPEN",
                       "statusCheckRollup": sample}, f)
        os.environ["GENIUS_FAKE_PR"] = pr_file

    key = os.path.join(tmp, "key.pem")
    pub = os.path.join(tmp, "pub.pem")
    subprocess_run(["/usr/bin/openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", key],
                   check=True)
    subprocess_run(["/usr/bin/openssl", "pkey", "-in", key, "-pubout", "-out", pub], check=True)

    def real_verify(body, sig):
        b, s = os.path.join(tmp, "body"), os.path.join(tmp, "sig")
        with open(b, "wb") as f:
            f.write(body)
        with open(s, "wb") as f:
            f.write(sig)
        return subprocess_run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", pub, "-signature", s, b]
                               ).returncode == 0

    release.verify = real_verify

    def sign_bytes(body):
        b, s = os.path.join(tmp, "b"), os.path.join(tmp, "s")
        with open(b, "wb") as f:
            f.write(body)
        subprocess_run(["/usr/bin/openssl", "dgst", "-sha256", "-sign", key, "-out", s, b], check=True)
        with open(s, "rb") as f:
            return f.read()

    def approve(kind="pr", repo="acme/demo", ref="12", branch="main", head="a" * 40, now_flag=False, at=None):
        when = at or release.CLOCK
        body = release.approval_body(kind, repo, ref, branch, head, now_flag, 2, at=when)
        return release.store_approval(kind, repo, ref, body, sign_bytes(body))

    def approval_file(kind="pr", repo="acme/demo", ref="12"):
        return os.path.join(release.approvals_dir(), release.approval_slug(kind, repo, ref))

    def drop(kind="pr", repo="acme/demo", ref="12"):
        path = approval_file(kind, repo, ref)
        for p in (path, path + ".sig"):
            try:
                os.remove(p)
            except OSError:
                pass

    fails, checks = [], 0

    def check(name, ok, detail=""):
        nonlocal checks
        checks += 1
        print(("ok   " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))
        if not ok:
            fails.append(name)

    def at(hour):
        release.CLOCK = release.CLOCK.replace(hour=hour)

    def run(cmd, cwd=demo):
        verdict, why, _n = decide(cmd, cwd)
        return verdict, why

    def prepush_in(url, lines):
        old = sys.stdin
        sys.stdin = io.StringIO("".join(line + "\n" for line in lines))
        try:
            return prepush(["origin", url])
        finally:
            sys.stdin = old

    PIN = "a" * 40
    GH = f"gh pr merge 12 --repo acme/demo --merge --match-head-commit {PIN}"
    pr("main", "green")

    # 1) the window and the owner's word
    drop()
    approve(now_flag=False)
    at(14)
    v, why = run(GH)
    check("window closed + word → deny", v == "deny" and "window" in why, why[:110])
    check("the deny names the fix with --now", "--now" in why, why[:110])
    check("a refused merge keeps the approval", os.path.exists(approval_file()))
    drop()
    at(20)
    v, why = run(GH)
    check("window open + no approval → deny", v == "deny" and "word" in why, why[:110])
    check("the deny gives the exact approval command", "bin/genius ok merge acme/demo#12" in why, why[:110])
    approve()
    v, why = run(GH)
    check("window open + approval → allow", v == "allow", why[:110])
    check("the approval is one use", not os.path.exists(approval_file()))
    # 2) --now
    drop()
    at(14)
    approve(now_flag=True)
    v, why = run(GH)
    check("--now outside the window → allow", v == "allow", why[:110])
    drop()

    # 3) the signature
    os.makedirs(os.path.dirname(approval_file()), exist_ok=True)
    body = release.approval_body("pr", "acme/demo", "12", "main", "a" * 40, True, 2)
    with open(approval_file(), "wb") as f:
        f.write(body)
    at(20)
    v, why = run(GH)
    check("a hand-written approval without a signature → deny", v == "deny", why[:110])
    good = approve()
    with open(good, "wb") as f:
        f.write(body + b" ")
    v, why = run(GH)
    check("a signature over other bytes → deny", v == "deny", why[:110])
    drop()
    plain = json.dumps({"kind": "pr", "repo": "acme/demo", "ref": "12", "branch": "main", "head": "a" * 40,
                        "now": True, "at": "2026-11-25T14:00:00+02:00",
                        "until": "2026-11-25T23:59:00+02:00", "id": "x"}, sort_keys=True).encode()
    release.store_approval("pr", "acme/demo", "12", plain, sign_bytes(plain))
    v, why = run(GH)
    check("a signed approval without the fixed prefix line → deny", v == "deny", why[:110])
    drop()

    # 4) the approval is bound to the action: kind, number, base, head
    approve(branch="develop")
    v, why = run(GH)
    check("an approval for develop does not pass a merge into main", v == "deny" and "branch" in why, why[:120])
    drop()
    approve(head="b" * 40)
    v, why = run(GH)
    check("new commits after the word → deny", v == "deny" and "commit" in why, why[:120])
    drop()
    approve()                                      # the PR #12, into main
    write_meta({"branches": {"12": "word"}})
    v, why = run("git push origin 12")
    check("an approval for the PR #12 does not pass a push to the branch named 12", v == "deny", why[:120])
    drop()
    write_meta({})

    # 5) one use, and a file copied back from used/ is a used file
    approve()
    v, why = run(GH)
    check("an approval passes once", v == "allow", why[:110])
    used = os.path.join(release.approvals_dir(), "used")
    moved = sorted(os.listdir(used))
    sig = next(n for n in moved if n.endswith(".sig"))
    body_file = next(n for n in moved if not n.endswith(".sig") and "acme-demo-12" in n)
    for src, dst in ((body_file, approval_file()), (sig, approval_file() + ".sig")):
        with open(os.path.join(used, src), "rb") as f:
            data = f.read()
        with open(dst, "wb") as f:
            f.write(data)
    v, why = run(GH)
    check("an approval moved back from used/ → deny", v == "deny" and "used" in why, why[:120])
    drop()
    approve()
    data = json.loads(open(approval_file(), "rb").read()[len(release.APPROVAL_PREFIX):])
    answers = []
    barrier = threading.Barrier(2)

    def race():
        barrier.wait()
        answers.append(release.consume_approval(approval_file(), data))
    threads = [threading.Thread(target=race) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check("two parallel uses: exactly one passes the ledger", sorted(answers) == [False, True], str(answers))
    drop()

    # 6) --now under «window|word» is used up
    write_meta({"branches": {"main": "window|word"}})
    at(14)
    approve(now_flag=True)
    v, why = run(GH)
    check("--now under window|word → allow", v == "allow", why[:110])
    check("--now is used up with the merge", not os.path.exists(approval_file()))
    write_meta({})

    # 7) a compound command is never allowed as a whole: a merge must stand alone
    at(20)
    approve()
    v, why = run(GH + " && ./deploy.sh")
    check("a merge with a second action → deny, «run it alone»", v == "deny" and "alone" in why, why[:110])
    check("a compound merge keeps the approval", os.path.exists(approval_file()))
    v, why = run('cd "%s" && %s' % (demo, GH))
    check("cd <folder> && gh pr merge → still one action, allowed", v == "allow", why[:110])
    drop()
    # 8) --auto is refused where the window or the word is checked
    approve()
    v, why = run("gh pr merge 12 --repo acme/demo --auto")
    check("gh pr merge --auto → deny", v == "deny" and "auto" in why, why[:110])
    drop()

    # 8b) a merge is bound to the commit the owner approved
    approve()
    v, why = run("gh pr merge 12 --repo acme/demo --merge")
    check("a merge without --match-head-commit → deny", v == "deny" and "match-head-commit" in why, why[:140])
    check("the deny names the exact command to run", f"--match-head-commit {PIN}" in why, why[:140])
    check("a merge without the pin does not use up the approval", os.path.exists(approval_file()))
    v, why = run(f"gh pr merge 12 --repo acme/demo --merge --match-head-commit {'b' * 40}")
    check("a merge pinned to another commit → deny", v == "deny", why[:140])
    drop()

    # 9) the forms of the command line
    pr("main", "green")
    v, why = run("gh pr merge -R acme/demo 12")
    check("gh pr merge -R owner/repo 12 → judged, not read as the PR", v == "deny" and "word" in why, why[:110])
    approve()
    v, why = run(f"gh pr merge -R acme/demo 12 --match-head-commit {PIN}")
    check("gh pr merge -R owner/repo 12 with an approval → allow", v == "allow", why[:110])
    drop()
    approve()
    v, why = run(f"gh pr merge feature-x --repo acme/demo --match-head-commit {PIN}")
    check("gh pr merge <branch> with an approval for the PR → allow", v == "allow", why[:110])
    drop()
    approve()
    v, why = run(f"gh pr merge --merge --repo acme/demo --match-head-commit {PIN}")
    check("gh pr merge with no number → the current PR, judged", v == "allow", why[:110])
    drop()
    v, why = run("GH_REPO=acme/demo gh pr merge 12")
    check("GH_REPO=owner/repo from another folder → judged", v == "deny" and "word" in why, why[:110])
    v, why = run('cd "%s" && gh pr merge 12' % spaced)
    check("cd «path with spaces» && gh pr merge → judged in that folder",
          v == "deny" and "word" in why, why[:110])
    v, why = run("(cd %s && git push origin main)" % demo)
    check("(cd <folder> && git push) → judged in that folder", v == "deny" and "word" in why, why[:110])
    v, why = run("(git push origin main)")
    check("(git push origin main) → the closing bracket does not stick to the branch",
          v == "deny" and "word" in why, why[:110])
    v, why = run('git -C "%s" push origin main' % spaced)
    check('git -C "<path with spaces>" push origin main → deny', v == "deny" and "word" in why, why[:110])
    v, why = run("git -C . push origin main")
    check("git -C . push origin main (relative) → deny", v == "deny" and "word" in why, why[:110])
    other = os.path.join(tmp, "other")
    g("init", "-q", other)
    g("-C", other, "remote", "add", "origin", "https://github.com/other/thing.git")
    v, why = run("git push origin main", cwd=other)
    check("a push from another repo's folder → untouched", v is None, str(v))
    v, why = run("GIT_DIR=%s git push origin main" % os.path.join(demo, ".git"), cwd=other)
    check("GIT_DIR=<a project> from another repo's folder → judged in that git dir",
          v == "deny" and "word" in why, why[:110])
    v, why = run("git push origin HEAD:refs/heads/main")
    check("git push origin HEAD:refs/heads/main → deny", v == "deny" and "word" in why, why[:110])
    v, why = run("git push origin +HEAD:main")
    check("git push origin +HEAD:main → deny", v == "deny" and "word" in why, why[:110])
    v, why = run("git push origin HEAD")
    check("git push origin HEAD → the current branch, judged", v == "deny" and "word" in why, why[:110])
    v, why = run("sudo git push origin main")
    check("sudo git push → deny: a form the guard cannot name", v == "deny" and "plain" in why, why[:110])
    v, why = run("git push --dry-run origin main")
    check("git push --dry-run → untouched", v is None, str(v))
    v, why = run("git push origin feature-x")
    check("a push of a branch with no policy → untouched", v is None, str(v))
    v, why = run("ls -la && echo git")
    check("a command with no write in it → untouched", v is None, str(v))

    # 10) the set of targets a push names
    v, why = run("git push origin --all")
    check("git push --all with main in the repo → deny", v == "deny" and "word" in why, why[:120])
    v, why = run("git push origin --mirror")
    check("git push --mirror → deny: the set of refs is unknown", v == "deny" and "mirror" in why, why[:120])
    v, why = run("git push origin 'refs/heads/*:refs/heads/*'")
    check("a wildcard refspec → deny", v == "deny" and "wildcard" in why, why[:120])
    v, why = run("git push --repo=nosuchremote main")
    check("git push --repo=<no such remote> main → untouched", v is None, str(v))
    g("-C", demo, "remote", "add", "second", "https://github.com/acme/demo.git")
    v, why = run("git push second main")
    check("git push <second remote of the same repo> main → deny", v == "deny" and "word" in why, why[:120])
    g("-C", demo, "config", "remote.second.pushurl", "https://github.com/acme/demo.git")
    v, why = run("git push second main")
    check("a pushurl of the same repo → still judged", v == "deny" and "word" in why, why[:120])
    g("-C", demo, "config", "remote.second.pushurl", "https://github.com/other/thing.git")
    v, why = run("git push second main")
    check("a pushurl of another repo → untouched", v is None, str(v))
    g("-C", demo, "config", "--unset-all", "remote.second.pushurl")
    g("-C", demo, "config", "--unset-all", "remote.second.url")
    v, why = run("git push second main")
    check("a remote with no URL → untouched: that push writes nothing", v is None, str(v))
    v, why = run("git push nosuchremote main")
    check("a remote that does not exist → untouched, not a refusal", v is None, str(v))
    # a bare push: the remote comes from branch.<cur>.pushRemote, the refspecs from remote.<n>.push
    g("-C", demo, "config", "branch.main.pushRemote", "third")
    g("-C", demo, "config", "remote.third.url", "https://github.com/acme/demo.git")
    g("-C", demo, "config", "remote.third.push", "HEAD:refs/heads/main")
    v, why = run("git push")
    check("a bare push follows branch.<cur>.pushRemote and remote.<n>.push → deny",
          v == "deny" and "word" in why, why[:120])
    g("-C", demo, "config", "remote.third.url", "https://github.com/other/thing.git")
    v, why = run("git push")
    check("the same push to another repo → untouched", v is None, str(v))
    for conf_name in ("branch.main.pushRemote", "remote.third.url", "remote.third.push"):
        g("-C", demo, "config", "--unset-all", conf_name)

    # 11) gh api: only a write is a merge, and a write must name the approved commit
    pr("main", "green")
    approve()
    v, why = run("gh api repos/acme/demo/pulls/12/merge")
    check("a GET of the merge endpoint → untouched", v is None, str(v))
    check("a GET does not use up the approval", os.path.exists(approval_file()))
    v, why = run(f"gh api -X PUT repos/acme/demo/pulls/12/merge -f sha={PIN}")
    check("a PUT of the merge endpoint with the approved sha → allow", v == "allow", why[:110])
    drop()
    approve()
    v, why = run("gh api -X PUT repos/acme/demo/pulls/12/merge")
    check("a PUT without the sha field → deny: the merge is not bound to a commit",
          v == "deny" and "sha=" in why, why[:140])
    check("a PUT without the sha does not use up the approval", os.path.exists(approval_file()))
    v, why = run(f"gh api repos/acme/demo/pulls/12/merge -f merge_method=squash -f sha={PIN}")
    check("a POST with -f is a write → judged", v == "allow", why[:110])
    drop()
    approve()
    v, why = run("gh api -X PUT repos/{owner}/{repo}/pulls/12/merge -f sha=" + PIN)
    check("a REST path with {owner}/{repo} → the placeholders come from the folder",
          v == "allow", why[:110])
    drop()

    # 12) a broken or half-written project.json is not «no rules»
    good_meta = {"tag": "🧪 DM", "release": {"after": "19:00", "before": "23:00", "tz": "Europe/Berlin",
                                             "branch": "main"}, "branches": {"develop": "green|word"}}
    with open(os.path.join(root, "data", "projects", "demo", "project.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(good_meta)[:40])
    v, why = run(GH)
    check("a truncated project.json → deny, not «no policy»", v == "deny" and "not valid JSON" in why, why[:110])
    v, why = run("git push origin develop")
    check("a truncated project.json denies every branch of the project", v == "deny" and "not valid JSON" in why,
          why[:110])
    write_meta({"branches": {"main": ""}})
    v, why = run(GH)
    check("an empty policy string → deny, not «no policy»", v == "deny" and "empty" in why, why[:110])
    write_meta({"branches": {"main": "green+nope"}})
    v, why = run(GH)
    check("a policy with an unknown token → deny", v == "deny" and "not valid" in why, why[:110])
    write_meta({"branches": {"main": None}})
    v, why = run(GH)
    check("a policy that is not a string → deny", v == "deny", why[:110])
    write_meta({"release": {"after": "19:00", "before": "23:00", "tz": "Europe/Berlinn", "branch": "main"}})
    v, why = run(GH)
    check("an unknown time zone → deny", v == "deny" and "time zone" in why, why[:110])
    write_meta({"release": {"after": "19:00", "tz": "Europe/Berlin", "branch": "main"}})
    check("a window from 19:00 on is open at 20:00", (release.window(release.meta_of("demo")["release"], {},
                                                                    at=release.CLOCK.replace(hour=20)) or {}
                                                     ).get("open") is True)
    write_meta({"release": {"after": "19:00", "before": "02:00", "tz": "Europe/Berlin", "branch": "main"}})
    w = release.meta_of("demo")["release"]
    check("a window across midnight is open at 23:00",
          (release.window(w, {}, at=release.CLOCK.replace(hour=23)) or {}).get("open") is True)
    check("a window across midnight is open at 01:00",
          (release.window(w, {}, at=release.CLOCK.replace(hour=1)) or {}).get("open") is True)
    check("a window across midnight is closed at 12:00",
          (release.window(w, {}, at=release.CLOCK.replace(hour=12)) or {}).get("open") is False)
    write_meta({})

    # 13) green: a skipped check is not green, required_checks decide alone
    write_meta({"branches": {"develop": "green"}})
    pr("develop", "green")
    v, why = run(GH)
    check("develop green, green PR → allow", v == "allow", why[:110])
    v, why = run("gh pr merge 12 --repo acme/demo --merge")
    check("a green policy needs no --match-head-commit: no approval is involved", v == "allow", why[:110])
    pr("develop", "skipped")
    v, why = run(GH)
    check("develop green, every check SKIPPED → deny", v == "deny" and "skipped" in why, why[:110])
    pr("develop", "green")
    write_meta({"branches": {"develop": "green"}, "required_checks": ["e2e"]})
    v, why = run(GH)
    check("a required check that is green → allow", v == "allow", why[:110])
    write_meta({"branches": {"develop": "green"}, "required_checks": ["e2e", "lint"]})
    v, why = run(GH)
    check("a required check that is missing → deny", v == "deny" and "required" in why, why[:110])
    write_meta({})

    # 14) a repository of no project, and a project whose folder is not there
    pr("main", "green")
    v, why = run("gh pr merge 9 --repo other/thing --merge")
    check("a repo of no project → untouched", v is None, str(v))
    release.write_json(os.path.join(root, "genius.config.json"),
                       {"language": "uk", "projects": [{"name": "demo", "path": demo},
                                                       {"name": "gone", "path": os.path.join(tmp, "gone")}]})
    v, why = run("gh pr merge 9 --repo other/thing --merge")
    check("a project folder that is not there does not block another repo", v is None, str(v))
    release.write_json(os.path.join(root, "genius.config.json"),
                       {"language": "uk", "projects": [{"name": "demo", "path": demo}]})

    # 15) the budget: a hanging gh is a deny, not a stall
    os.environ["GENIUS_FAKE_HANG"] = "30"
    release.DEADLINE = time.monotonic() + 1.0
    started = time.monotonic()
    v, why = decide("gh pr merge 12 --repo acme/demo --merge", demo)[:2]
    spent = time.monotonic() - started
    release.DEADLINE = None
    os.environ.pop("GENIUS_FAKE_HANG")
    check("a hanging gh → deny inside the budget", v == "deny" and spent < 5, f"{v} in {spent:.1f} s")
    os.environ["GENIUS_FAKE_FAIL"] = "1"
    v, why = decide("gh pr merge 12 --repo acme/demo --merge", demo)[:2]
    os.environ.pop("GENIUS_FAKE_FAIL")
    check("gh with a non-zero exit → deny", v == "deny" and "gh" in why, why[:110])
    pr("main", "green")

    # 16) ways to switch layer 2 off
    at(20)
    v, why = run("git push --no-verify origin main")
    check("git push --no-verify → deny", v == "deny" and "no-verify" in why, why[:110])
    v, why = run("git -c hook.genius-merge-guard.event= push origin main")
    check("git -c hook.… push → deny", v == "deny" and "hook." in why, why[:110])
    v, why = run("git -c core.hooksPath=/tmp push origin main")
    check("git -c core.hooksPath=… push → deny", v == "deny" and "hooksPath" in why, why[:110])
    v, why = run("GIT_CONFIG_COUNT=1 git push origin main")
    check("GIT_CONFIG_* on a push → deny", v == "deny" and "GIT_CONFIG" in why, why[:110])
    v, why = run("git config hook.genius-merge-guard.command /bin/true")
    check("a git config write of the guard's hook → deny", v == "deny" and "hooks" in why, why[:120])
    v, why = run("git config core.hooksPath .githooks")
    check("a git config write of core.hooksPath → deny", v == "deny" and "hooksPath" in why, why[:120])
    v, why = run("git config --get core.hooksPath")
    check("reading a config key → untouched", v is None, str(v))

    # 16b) text that only mentions git/gh is no command
    write_meta({})
    at(20)
    v, why = run("echo git push origin main")
    check("an echo of a push → untouched", v is None, str(v))
    v, why = run('grep -F "gh" pr merge file')
    check("grep with the words as arguments → untouched", v is None, str(v))
    v, why = run("rg 'gh pr merge 12' .")
    check("rg with a merge pattern → untouched", v is None, str(v))
    v, why = run('git commit -m "gh pr merge 12 --repo acme/demo"')
    check("a commit message that says merge → untouched", v is None, str(v))
    v, why = run("python3 -c 'print(\"git push origin main\")'")
    check("a python -c string that says push → untouched", v is None, str(v))
    v, why = run("cat <<'EOF'\ngh pr merge 12 --repo acme/demo\ngit push origin main\nEOF")
    check("a heredoc body with a merge and a push → untouched", v is None, str(v))
    v, why = run("git push origin main\ncat <<'EOF'\ngh pr merge 1\nEOF")
    check("a heredoc after a real command does not hide it", v == "deny" and "word" in why, why[:110])
    v, why = run("echo '<<EOF'\ngit push origin main\nEOF")
    check("a heredoc marker inside quotes is no heredoc, and the push is judged",
          v == "deny" and "word" in why, why[:110])
    v, why = run("bash -c 'git push origin main'")
    check("bash -c with a push inside → deny: a form the guard cannot name", v == "deny", why[:110])
    v, why = run("for f in a; do git push origin main; done")
    check("a loop keyword in front of a push does not hide it", v == "deny" and "word" in why, why[:110])
    v, why = run("time -p git push origin main")
    check("a wrapper with its own flag in front of a push → still judged", v == "deny" and "word" in why, why[:110])
    v, why = run("nice -n 10 git push origin main")
    check("a push behind a flag and its value → deny: a form the guard cannot name", v == "deny", why[:110])
    v, why = run("env FOO=1 npm test")
    check("a wrapper over a command that holds no git/gh word → untouched", v is None, str(v))

    # 16c) the repository comes from the command, not from the folder it is typed in
    other = os.path.join(tmp, "other")
    approve()
    v, why = run(f"gh pr merge https://github.com/acme/demo/pull/12 --match-head-commit {PIN}", cwd=other)
    check("a full PR URL from another repo's folder → judged by its own repository", v == "allow", why[:110])
    drop()
    v, why = run("gh pr merge https://github.com/other/thing/pull/9", cwd=demo)
    check("a full PR URL of a repo that is no project → untouched", v is None, str(v))
    v, why = run("git push origin :")
    check("git push origin : (the matching refspec) → deny: the set is unknown",
          v == "deny" and "matching" in why, why[:120])
    v, why = run("git push origin :feature-x")
    check("git push origin :<branch with no policy> → untouched", v is None, str(v))
    approve()
    v, why = run("git push origin :main")
    check("git push origin :main → deny: a deletion is its own action, not a write",
          v == "deny" and "deleting" in why, why[:140])
    drop()
    v, why = run("git push --no-verify origin :")
    check("git push --no-verify origin : → deny for --no-verify, before the refspecs",
          v == "deny" and "no-verify" in why, why[:120])
    v, why = run("git push https://gitlab.com/acme/demo.git main")
    check("a push to GitLab → untouched", v is None, str(v))
    v, why = run(f"git push {bare} feature-x")
    check("a feature branch to a local path → untouched", v is None, str(v))
    write_meta({"branches": []})
    v, why = run(GH)
    check("«branches» that is not an object → deny", v == "deny" and "branches" in why, why[:120])
    write_meta({})
    good_git = release._PROGRAMS["git"]
    flaky = os.path.join(bindir, "git-flaky")
    with open(flaky, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\ncase "$*" in *get-url*) echo oops >&2; exit 128;; esac\nexec %s "$@"\n' % good_git)
    os.chmod(flaky, 0o755)
    release._PROGRAMS["git"] = flaky
    v, why = run("git push origin main")
    check("a remote git cannot answer for → deny, not a pass",
          v == "deny" and ("failed" in why or "did not" in why), why[:140])
    v, why = run("gh pr merge 12 -R acme/demo --merge")
    check("gh pr merge -R when git fails (128) on the project's origin → deny, not a pass",
          v == "deny" and "did not answer" in why, why[:140])
    release._PROGRAMS["git"] = good_git

    # 16d) a missing release decision is not «no window»
    at(20)
    release.write_json(os.path.join(root, "data", "projects", "demo", "project.json"), {"tag": "🧪 DM"})
    approve()
    v, why = run(GH)
    check("a missing release decision does not pass the window token",
          v == "deny" and "release set" in why, why[:140])
    drop()
    release.write_json(os.path.join(root, "data", "projects", "demo", "project.json"),
                       {"tag": "🧪 DM", "release": {"none": True}})
    approve()
    v, why = run(GH)
    check("an explicit «none» passes the window token", v == "allow", why[:120])
    drop()
    write_meta({})

    # 17) layer 2: the pre-push hook in a real repo
    write_meta({"branches": {"main": "word"}})
    release.hook_set(demo, True)
    state, detail = release.hook_state(demo)
    check("hooks on puts the product command into the git config", state == "on", f"{state} {detail}")
    listed = g("-C", demo, "hook", "list", "pre-push").stdout
    check("git hook list pre-push shows the guard", "genius-merge-guard" in listed, listed.strip())
    release.hook_set(demo, False)
    check("hooks off takes it out", release.hook_state(demo)[0] == "off", str(release.hook_state(demo)))
    old_version = release.git_version
    release.git_version = lambda: (2, 50)
    check("git older than 2.54 is refused", release.hook_state(demo)[0] == "old", str(release.hook_state(demo)))
    release.git_version = old_version

    # the wiring itself: a real push into a bare remote of this temp folder
    wrapper = os.path.join(tmp, "prepush.py")
    with open(wrapper, "w", encoding="utf-8") as f:
        f.write("import os, subprocess, sys, tempfile\n"
                f"sys.path.insert(0, {HERE!r})\n"
                "import release, merge_guard\n"
                f"release.ROOT = {root!r}\n"
                f"release._PROGRAMS['git'] = {git!r}\n"
                "real = release.norm_repo\n"
                f"release.norm_repo = lambda u: 'acme/demo' if {bare!r} in (u or '') else real(u)\n"
                "def verify(body, sig):\n"
                "    d = tempfile.mkdtemp()\n"
                "    b, s = os.path.join(d, 'b'), os.path.join(d, 's')\n"
                "    open(b, 'wb').write(body)\n"
                "    open(s, 'wb').write(sig)\n"
                "    return subprocess.run(['/usr/bin/openssl', 'dgst', '-sha256', '-verify', "
                f"{pub!r}, '-signature', s, b], capture_output=True).returncode == 0\n"
                "release.verify = verify\n"
                "sys.exit(merge_guard.prepush(sys.argv[2:]))\n")
    for key_name, value in ((f"hook.{release.HOOK_NAME}.event", "pre-push"),
                            (f"hook.{release.HOOK_NAME}.command",
                             f"/usr/bin/python3 -I {wrapper} prepush")):
        g("-C", demo, "config", "--local", key_name, value)
    os.makedirs(os.path.join(demo, ".githooks"), exist_ok=True)
    own = os.path.join(demo, ".githooks", "pre-push")
    with open(own, "w", encoding="utf-8") as f:
        f.write(f"#!/bin/sh\necho own >> {own_log}\n")
    os.chmod(own, 0o755)
    g("-C", demo, "config", "core.hooksPath", ".githooks")

    def push(*args, cwd=demo):
        r = subprocess_run([git] + ["push"] + list(args), cwd=cwd)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    code, out = push("bare", "main")
    check("layer 2 refuses a push to a protected branch", code != 0 and "merge-guard" in out, out.strip()[-160:])
    check("the project's own pre-push hook still ran", os.path.exists(own_log))
    sha = g("-C", demo, "rev-parse", "main").stdout.strip()
    real_now = datetime.now().astimezone()
    approve(kind="push", ref="main", branch="main", head=sha, at=real_now)
    code, out = push("bare", "main")
    check("layer 2 lets the push through on the owner's word", code == 0, out.strip()[-160:])
    check("layer 2 spends the approval", not os.path.exists(approval_file(kind="push", ref="main")))
    # the ledger: the same word, its files put back, does not pass a second push
    line = f"HEAD {sha} refs/heads/main " + "d" * 40
    approve(kind="push", ref="main", branch="main", head=sha)   # this process keeps the fixed clock
    first = prepush_in("https://github.com/acme/demo.git", [line])
    used = os.path.join(release.approvals_dir(), "used")
    for name in sorted(os.listdir(used)):
        if "acme-demo-main" in name:
            target = approval_file(kind="push", ref="main") + (".sig" if name.endswith(".sig") else "")
            with open(os.path.join(used, name), "rb") as f:
                data = f.read()
            with open(target, "wb") as f:
                f.write(data)
    second = prepush_in("https://github.com/acme/demo.git", [line])
    check("layer 2 spends the word once; its files put back do not pass again", first == 0 and second == 1,
          f"{first} then {second}")
    drop(kind="push", ref="main")

    worktree = os.path.join(tmp, "worktree")
    g("-C", demo, "worktree", "add", "-q", worktree, "-b", "side")
    check("git hook list pre-push shows the guard in a linked worktree",
          "genius-merge-guard" in g("-C", worktree, "hook", "list", "pre-push").stdout)
    g("-C", worktree, "commit", "-q", "--allow-empty", "-m", "side")
    code, out = push("bare", "HEAD:main", cwd=worktree)
    check("layer 2 refuses a push from a linked worktree too",
          code != 0 and "merge-guard" in out, out.strip()[-160:])
    check("the project's own hook ran from the worktree too",
          open(own_log, encoding="utf-8").read().count("own") >= 2, open(own_log, encoding="utf-8").read())

    check("layer 2 passes a repository that is no project",
          prepush_in("https://github.com/other/thing.git", ["HEAD " + "a" * 40 + " refs/heads/main 0"]) == 0)
    write_meta({})
    check("layer 2 judges a push through stdin",
          prepush_in("https://github.com/acme/demo.git",
                     ["HEAD " + "c" * 40 + " refs/heads/main " + "d" * 40]) == 1)
    check("layer 2 passes a ref that is not a branch",
          prepush_in("https://github.com/acme/demo.git",
                     ["HEAD " + "c" * 40 + " refs/tags/v1 " + "d" * 40]) == 0)

    # 17b) one identity for both layers: host case, port, .git, an ssh alias, another host
    push_line = ["HEAD " + "c" * 40 + " refs/heads/main " + "d" * 40]
    for url, want in (("https://github.com/Acme/DEMO.git", 1),
                      ("https://GITHUB.com/acme/demo", 1),
                      ("git@GITHUB.COM:acme/demo.git", 1),
                      ("ssh://git@github.com:22/acme/demo.git", 1),
                      ("https://notgithub.com/acme/demo.git", 0),
                      ("https://gitlab.com/acme/demo.git", 0),
                      (bare, 0)):
        got = prepush_in(url, push_line)
        check(f"layer 2 on {url} → {want}", got == want, str(got))
    check("ssh resolves the exact host github.com itself", release.ssh_host("github.com") == "github.com",
          release.ssh_host("github.com") or "(no answer)")
    real_ssh_host = release.ssh_host
    release.ssh_host = lambda h: "github.com" if h == "gh-alias" else real_ssh_host(h)
    check("an ssh alias of github.com is github.com",
          release.norm_repo("git@gh-alias:acme/demo.git").lower() == "acme/demo")
    release.ssh_host = real_ssh_host
    release._HOSTS.clear()
    got = prepush_in("git@no-such-alias-genius-ai:acme/demo.git", push_line)
    check("a name without a dot that no alias resolves, with a project's path → deny", got == 1, str(got))

    # 17c) layer 2 needs the refs from git, and the refs are all judged before a word is spent
    saved_stdin = sys.stdin
    sys.stdin = None
    try:
        no_stdin = prepush(["origin", "https://github.com/acme/demo.git"])
    finally:
        sys.stdin = saved_stdin
    with tempfile.TemporaryDirectory() as two:
        for name in ("one", "other"):
            subprocess_run([release.program("git"), "init", "-q", os.path.join(two, name)])
            subprocess_run([release.program("git"), "-C", os.path.join(two, name), "remote", "add", "origin",
                            f"https://github.com/acme/{name}.git"])
        os.environ["GIT_DIR"] = os.path.join(two, "other", ".git")
        try:
            got = release.repo_of_checked(os.path.join(two, "one"))
        finally:
            os.environ.pop("GIT_DIR")
    check("GIT_DIR of a worktree's hook does not answer for another project", got == ("acme/one", ""), str(got))
    check("prepush with no stdin on a project → refuse", no_stdin == 1, str(no_stdin))

    class Tty:
        def isatty(self):
            return True

        def read(self):
            return ""
    sys.stdin = Tty()
    try:
        a_tty = prepush(["origin", "https://github.com/acme/demo.git"])
    finally:
        sys.stdin = saved_stdin
    check("prepush on a tty (run by hand) on a project → refuse", a_tty == 1, str(a_tty))
    check("an empty pipe on a project → pass: nothing is updated",
          prepush_in("https://github.com/acme/demo.git", []) == 0)
    sha_main = g("-C", demo, "rev-parse", "main").stdout.strip()
    approve(kind="push", ref="main", branch="main", head=sha_main)
    check("a push with one ref that is denied spends nothing",
          prepush_in("https://github.com/acme/demo.git",
                     ["HEAD " + sha_main + " refs/heads/main " + "d" * 40,
                      "HEAD " + "c" * 40 + " refs/heads/main " + "d" * 40]) == 1)
    check("the word of the first ref survives the refusal of the second",
          os.path.exists(approval_file(kind="push", ref="main")))
    check("a deletion of the branch is not covered by the word to write it",
          prepush_in("https://github.com/acme/demo.git",
                     ["(delete) " + "0" * 40 + " refs/heads/main " + "d" * 40]) == 1)
    check("the refused deletion keeps the approval", os.path.exists(approval_file(kind="push", ref="main")))
    drop(kind="push", ref="main")

    # 18) layer 1 checks a push and leaves the approval to layer 2
    at(20)
    sha_main = g("-C", demo, "rev-parse", "main").stdout.strip()
    approve(kind="push", ref="main", branch="main", head=sha_main)
    v, why = run("git push origin main")
    check("layer 1 allows a push on the owner's word", v == "allow", why[:110])
    check("layer 1 leaves the approval to the pre-push layer", os.path.exists(approval_file(kind="push",
                                                                                           ref="main")))
    drop(kind="push", ref="main")

    # 19) the CLI: no rewrite of a broken file, the branch of the release rule kept
    with open(os.path.join(root, "data", "projects", "demo", "project.json"), "w", encoding="utf-8") as f:
        f.write('{"tag": "🧪 DM", "release": {"branch": "main"')
    before = open(os.path.join(root, "data", "projects", "demo", "project.json"), encoding="utf-8").read()
    try:
        release.set_policy("demo", "main", "word")
        refused = False
    except SystemExit:
        refused = True
    after = open(os.path.join(root, "data", "projects", "demo", "project.json"), encoding="utf-8").read()
    check("release policy refuses a broken project.json", refused and before == after, before[:60])
    write_meta({"branches": {"develop": "green|word"}})
    try:
        release.set_policy("demo", "develop", "green+")
        bad = False
    except SystemExit:
        bad = True
    check("a bad expression is refused on set", bad)
    check("the policy is not written on a bad expression",
          release.meta_of("demo").get("branches", {}).get("develop") == "green|word",
          str(release.meta_of("demo").get("branches")))
    release.set_policy("demo", "develop", " green + word | window ")
    check("a good expression is stored in one form",
          release.meta_of("demo").get("branches", {}).get("develop") == "green+word|window",
          str(release.meta_of("demo").get("branches")))
    release.set_window("demo", ["--after", "20:00", "--branch", "main"])
    meta = release.meta_of("demo")
    check("the window is written and the other keys stay",
          meta.get("release", {}).get("after") == "20:00" and meta.get("tag") == "🧪 DM"
          and meta.get("branches", {}).get("develop") == "green+word|window", str(meta))
    with open(os.path.join(root, "data", "projects", "demo", "project.json"), encoding="utf-8") as f:
        written = f.read()
    check("project.json stays 2-space JSON", '\n  "tag": "🧪 DM"' in written, written[:60])
    release.write_json(os.path.join(root, "data", "projects", "demo", "project.json"),
                       {"tag": "🧪 DM", "release": {"after": "20:00", "before": "23:00", "branch": "main",
                                                   "note": "kept"}})
    release.window_none("demo")
    meta = release.meta_of("demo")
    check("«none» is written as a decision, keeps the branch and the other keys",
          meta.get("release") == {"none": True, "branch": "main", "note": "kept"}, str(meta.get("release")))
    release.window_clear("demo")
    meta = release.meta_of("demo")
    check("«clear» keeps the release branch", meta.get("release") == {"branch": "main"}, str(meta.get("release")))
    release.write_json(os.path.join(root, "data", "projects", "demo", "project.json"), {"tag": "🧪 DM"})
    release.window_clear("demo")
    check("«clear» with no release rule removes the key", "release" not in release.meta_of("demo"),
          str(release.meta_of("demo")))

    # 20) the entry answers even when its own module cannot be imported: a write is refused, the rest
    # passes. A hook that dies makes every Bash call of the session fail, so this is the last line of
    # the guard's own safety.
    broken_lib = os.path.join(tmp, "brokenlib")
    os.makedirs(broken_lib)
    shutil.copy(os.path.join(HERE, "merge_guard.py"), os.path.join(broken_lib, "merge_guard.py"))
    with open(os.path.join(broken_lib, "release.py"), "w", encoding="utf-8") as f:
        f.write("def broken(:\n")                       # a module that does not even parse

    def as_hook(command):
        r = subprocess_run(["/usr/bin/python3", "-I", os.path.join(broken_lib, "merge_guard.py")],
                           input_text=json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                                                  "cwd": demo}))
        return r.returncode, (r.stdout or "")
    code, out = as_hook("pwd")
    check("a guard that does not load is silent for ordinary Bash", code == 0 and not out.strip(),
          f"{code} {out[:80]}")
    code, out = as_hook("gh pr merge 12 --repo acme/demo --merge")
    check("a guard that does not load refuses a merge", code == 0 and '"deny"' in out, out[:110])
    code, out = as_hook("git push origin main")
    check("a guard that does not load refuses a push", code == 0 and '"deny"' in out, out[:110])
    code, out = as_hook("git status")
    check("a guard that does not load lets a read-only git command through", not out.strip(), out[:80])

    print(f"\nmerge_guard selftest: {len(fails)} failed of {checks}" if fails
          else f"\nmerge_guard selftest: ok ({checks})")
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if fails else 0


def subprocess_run(args, check=False, cwd=None, input_text=None):
    import subprocess
    r = subprocess.run(args, capture_output=True, text=True, cwd=cwd, input=input_text)
    if check and r.returncode != 0:
        raise RuntimeError(f"{args[0]} failed: {(r.stderr or '')[:200]}")
    return r


def main():
    if sys.argv[1:] == ["selftest"]:
        return selftest()
    if sys.argv[1:2] == ["prepush"]:
        return prepush(sys.argv[2:])
    return hook()


if __name__ == "__main__":
    sys.exit(main() or 0)
