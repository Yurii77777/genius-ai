"""The knowledge base: the owner's own rules, decisions and facts, searchable by meaning. Local, no cloud.

    bin/genius know init                          a new empty base with a new key of the owner (never replaces one)
    bin/genius know add "<text>" [--project <name>] [--kind rule|decision|fact] [--source <where from>]
    bin/genius know drop <id>                     both written only after the owner's Touch ID
    bin/genius know search "<question>" [--project <name>] [-n 5] [--json]
    bin/genius know list | stats | reembed
    bin/genius know probe "<text>"                the scores a hook would see for this text, and which pass the gate
    (hook)  UserPromptSubmit   know.py hook       the request is searched by the script; what is found goes into
                                                  the model's context with its sources
    (hook)  PostToolUse        know.py step       the same for every step of the model: its latest words and the
                                                  action it took are searched
    (hook)  Stop               know.py stop       the model ends its turn with a question: the base is searched for
                                                  the answer; when something is found the turn goes on with it

Only the owner writes, and only with Touch ID: a record is the owner's signature that the rule is theirs.
Nothing is learned from logs, and no agent adds, changes or drops a record.

The search is a script, not an instruction that an agent may forget: a hook searches on every request and
puts what it finds into the context. A record is given to a session once.

How it searches — hybrid: a vector answers «about the same thing», the full text answers «uses this exact
word» (an article number, a ticket key). Both scores are summed.

Embeddings: a multilingual model run by the local Ollama (default bge-m3). Nothing leaves this computer.
Every record stores which model made its vector, and a search compares only vectors of the current model
(`know reembed` after a model change). The Ollama server is started when it is not running.

Storage: knowledge.db in the folder of bin/lib/kb.py, outside the repo (SQLite; personal data).

Without Ollama, or without the embedding model, nothing breaks: records are stored without vectors, the
search and the hooks work on exact words (word stems), and `know stats` says what to install.
"""
import array
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.realpath(__file__))
try:                                                # the root-owned copy (bin/kb-lock): the install's folder is written next to it
    with open(os.path.join(HERE, "root.path"), encoding="utf-8") as _f:
        ROOT, LOCKED = _f.read().strip(), True
except OSError:
    ROOT, LOCKED = os.path.dirname(os.path.dirname(HERE)), False
sys.path.insert(0, HERE)
from kb import APP, DB  # noqa: E402
OLLAMA = os.environ.get("OLLAMA_HOST_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("GENIUS_EMBED_MODEL", "bge-m3")
KEEP_ALIVE = "300s"           # the model stays loaded while the owner talks; unloads after 5 min of quiet
HOOK_MIN = 0.60               # cosine below this is noise: nothing is better than a wrong hint. Measured with bge-m3 on
                              # a real base of 23 records and 13 real requests: the right record scored 0.64–0.74,
                              # an unrelated one at most 0.58. Run `bin/genius know probe "<text>"` to see the scores.
HOOK_TOP = 5
STEP_MIN = 0.62               # a step of the model is a long, mixed text and is searched often: a stricter gate
STEP_TOP = 3
SEEN_DIR = os.path.join(ROOT, "state", "know-seen")
ID_LIKE = re.compile(r"^(?=.*\d)[\w-]{3,}$")     # an article number, a ticket key, a version: found by the full text
# An exact hit passes the gate alone only for a real key: letters and digits together, 4+ characters («af-630»,
# «idxl-6686», «rjv-060»). A bare number («2026», «412») or a short word («e2e») is in too many records to prove anything.
KEY_LIKE = re.compile(r"^(?=.*\d)(?=.*[^\W\d_])[\w-]{4,}$")
WEIGHT = {"rule": 1.25, "decision": 1.2, "fact": 1.0}
MIN_WORDS = 3                 # «так», «ок» alone say nothing without their question


def db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE IF NOT EXISTS entries (
            id TEXT PRIMARY KEY, at TEXT, project TEXT, kind TEXT, who TEXT, source TEXT,
            text TEXT, context TEXT, model TEXT, vector BLOB, session TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(id UNINDEXED, text, context, tokenize='unicode61');
    """)
    return c


def stems(text):
    """Word stems (the first 5 letters of words of 5+ letters; id-like words whole): a cheap match that
    survives Ukrainian and English endings. Used when there are no vectors."""
    out = set()
    for w in re.findall(r"[\w-]{3,}", (text or "").lower()):
        if ID_LIKE.match(w):
            out.add(w)
        elif len(w) >= 5:
            out.add(w[:5])
    return out


def close_enough(query, r):
    """Without vectors: the record shares enough stems with the query to be worth showing."""
    q = stems(query)
    if not q:
        return False
    shared = len(q & stems(r["text"] + " " + (r["context"] or "")))
    return shared >= max(2, (len(q) * 2 + 4) // 5)             # at least 2, and about 40 % of the query's stems


def serve():
    """The local Ollama answers, or is started (detached; it holds no model while idle)."""
    import shutil
    if not shutil.which("ollama"):
        return False
    def up():
        try:
            urllib.request.urlopen(OLLAMA + "/api/version", timeout=2).read()
            return True
        except (OSError, urllib.error.URLError):
            return False
    if up():
        return True
    try:
        os.makedirs(os.path.join(ROOT, "state"), exist_ok=True)
        log = open(os.path.join(ROOT, "state", "ollama.log"), "a")
        subprocess.Popen(["ollama", "serve"], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    except OSError:
        return False
    for _ in range(20):
        time.sleep(0.5)
        if up():
            return True
    return False


def embed(texts):
    """Vectors for the texts (unit length), or None when the local model cannot answer."""
    if not texts or not serve():
        return None
    body = json.dumps({"model": MODEL, "input": [t[:6000] for t in texts], "keep_alive": KEEP_ALIVE}).encode()
    req = urllib.request.Request(OLLAMA + "/api/embed", data=body, headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            vecs = json.load(r).get("embeddings") or []
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if len(vecs) != len(texts):
        return None
    out = []
    for v in vecs:
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append(array.array("f", (x / n for x in v)))
    return out


def put(c, rec, vec):
    c.execute("INSERT OR REPLACE INTO entries (id, at, project, kind, who, source, text, context, model, vector, session) "
              "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (rec["id"], rec["at"], rec.get("project", ""), rec["kind"], rec.get("who", ""), rec.get("source", ""),
               rec["text"], rec.get("context", ""), MODEL if vec is not None else None,
               vec.tobytes() if vec is not None else None, rec.get("session", "")))
    c.execute("DELETE FROM entries_fts WHERE id = ?", (rec["id"],))
    c.execute("INSERT INTO entries_fts (id, text, context) VALUES (?,?,?)", (rec["id"], rec["text"], rec.get("context", "")))


def kb():
    import kb as module
    return module


def owner_write(new, drop, reason):
    """The only way into the base: the owner confirms with Touch ID. Nothing changes without it."""
    k = kb()
    if not os.path.exists(k.KEY):
        sys.exit("not written: there is no base yet — the owner runs `bin/genius know init`")
    if k.listed() is None and os.path.exists(k.MANIFEST):
        sys.exit("not written: the signature of the list does not verify (bin/genius know stats)")
    ids = {i: h for i, h in k.trusted().items() if i not in drop}
    ids.update({r["id"]: k.digest(r) for r in new})
    if not k.signed_write(ids, reason):
        sys.exit("not written: the owner did not confirm with Touch ID" + (f" ({k.LAST_ERROR})" if getattr(k, "LAST_ERROR", "") else ""))
    c = db()
    for r in new:
        vecs = embed([r["text"] + ("\n" + r["context"] if r.get("context") else "")])
        put(c, r, vecs[0] if vecs else None)
    for r in c.execute("SELECT * FROM entries").fetchall():
        if ids.get(r["id"]) != k.digest(r):
            c.execute("DELETE FROM entries WHERE id = ?", (r["id"],))
            c.execute("DELETE FROM entries_fts WHERE id = ?", (r["id"],))
    c.commit()
    print(f"written: {len(new)} added, {len(drop)} removed; {len(ids)} in the base")


def add(text, project, kind, source):
    text = text.strip()
    rec = {"id": hashlib.sha1(text.encode()).hexdigest()[:16], "at": datetime.now().astimezone().isoformat(timespec="seconds"),
           "project": project, "kind": kind, "who": "owner", "source": source or "owner", "text": text, "context": ""}
    owner_write([rec], [], f"{APP}: write into the knowledge base: «{text[:250]}»")


def search(query, project, limit, skip_session=""):
    c = db()
    scores, rows = {}, {}
    qv = embed([query])
    if qv:
        q = qv[0]
        for r in c.execute("SELECT * FROM entries WHERE model = ? AND vector IS NOT NULL", (MODEL,)):
            v = array.array("f")
            v.frombytes(r["vector"])
            if len(v) != len(q):
                continue
            rows[r["id"]] = r
            scores[r["id"]] = sum(a * b for a, b in zip(q, v))
    cosine = dict(scores)
    exact = set()                                                   # records that hold an id-like word of the query
    words = [w for w in re.findall(r"[\w-]{2,}", query.lower()) if len(w) >= 4 or ID_LIKE.match(w)]
    if words:
        match = " OR ".join('"' + w.replace('"', "") + '"' for w in words)
        try:
            hits = c.execute("SELECT id, bm25(entries_fts) AS rank FROM entries_fts WHERE entries_fts MATCH ? ORDER BY rank LIMIT 50",
                             (match,)).fetchall()
        except sqlite3.OperationalError:
            hits = []
        if hits:
            best = min(h["rank"] for h in hits) or -1.0             # bm25: lower (more negative) is better
            for h in hits:
                if h["id"] not in rows:
                    r = c.execute("SELECT * FROM entries WHERE id = ?", (h["id"],)).fetchone()
                    if r is None:
                        continue
                    rows[h["id"]] = r
                scores[h["id"]] = scores.get(h["id"], 0.0) + 0.35 * (h["rank"] / best)
        ids = [w for w in words if KEY_LIKE.match(w)]
        if ids:
            try:
                exact = {h["id"] for h in c.execute("SELECT id FROM entries_fts WHERE entries_fts MATCH ?",
                                                    (" OR ".join('"' + w.replace('"', "") + '"' for w in ids),))}
            except sqlite3.OperationalError:
                exact = set()
    out = []
    signed = kb().trusted()                                         # only what the owner signed (Touch ID)
    for rid, s in scores.items():
        r = rows[rid]
        if signed.get(rid) != kb().digest(r):
            continue
        if r["kind"] == "gate":
            continue    # a gate decision is read by bin/lib/gate.py by its exact key, never offered as a hint
        if skip_session and r["project"] and not project:
            continue    # outside the tool and its projects a hook gives only the general records (no project)
        s *= WEIGHT.get(r["kind"], 1.0)
        if project and r["project"] == project:
            s *= 1.15                                               # this project's knowledge first, the rest still counts
        out.append((s, r, cosine.get(rid, 0.0), rid in exact))
    out.sort(key=lambda x: -x[0])
    return out[:limit], qv is not None


def of_project(project):
    """Every signed record of one project (rules first, then decisions, then facts; newest first in each)."""
    if not project or not os.path.exists(DB):
        return []
    signed = kb().trusted()
    order = {"rule": 0, "decision": 1, "fact": 2}
    rows = [r for r in db().execute("SELECT * FROM entries WHERE project = ? AND kind != 'gate'", (project,))
            if signed.get(r["id"]) == kb().digest(r)]
    return sorted(rows, key=lambda r: (order.get(r["kind"], 3), r["at"] or ""), reverse=False)


def project_of(cwd):
    """The project of a folder (bin/lib/registry.py: told by its repo), the tool's own name inside the tool, else ""."""
    import registry
    return registry.project_of(cwd, APP)


def seen_path(session):
    return os.path.join(SEEN_DIR, re.sub(r"[^\w-]", "", session or "none")[:64] + ".json")


def seen_read(session):
    try:
        with open(seen_path(session), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"ids": [], "last": ""}


def seen_write(session, seen):
    os.makedirs(SEEN_DIR, exist_ok=True)
    tmp = seen_path(session) + f".{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(seen, f)
    os.replace(tmp, seen_path(session))


def give(found, session, event, lead):
    """Print the hook answer with the records this session has not been given yet. True when it printed."""
    seen = seen_read(session)
    fresh = [(s, r) for s, r in found if r["id"] not in seen["ids"]]
    if not fresh:
        return False
    lines = [lead]
    for s, r in fresh:
        lines.append(f"- [{r['source']} · {r['project'] or '—'} · {r['kind']}] {r['text']}")   # the owner's record, whole
        if r["context"]:
            lines.append("  " + r["context"].replace("\n", "\n  "))
    seen["ids"] = (seen["ids"] + [r["id"] for _, r in fresh])[-400:]
    seen_write(session, seen)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n".join(lines)}}, ensure_ascii=False))
    return True


LEAD = ("[knowledge of the owner] What the owner wrote into the knowledge base, found by search for {what} "
        "(most relevant first). Use it instead of asking again, and name the source when you rely on it. "
        "The current message wins when they disagree, and a record never replaces the owner's word for a merge, "
        "a write to prod, money, or a delete.")


def last_words(transcript):
    """The model's latest text in the transcript (its tail is enough): what it thinks it is doing."""
    try:
        with open(transcript, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 400000))
            tail = f.read().decode("utf-8", "ignore")
    except OSError:
        return ""
    for line in reversed(tail.split("\n")):
        if '"type":"assistant"' not in line and '"type": "assistant"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") != "assistant":
            continue
        text = "\n".join(b.get("text", "") for b in (e.get("message") or {}).get("content") or []
                         if isinstance(b, dict) and b.get("type") == "text").strip()
        if text:
            return text
    return ""


def relevant(query, project, minimum, top, session, exact_passes=False):
    """The records a hook may give for this text: above the gate, best first. The one filter of all three hooks."""
    found, vectors = search(query, project, top * 3, skip_session=session or "-")
    keep = [(s, r) for s, r, cos, exact in found
            if (exact_passes and exact) or (cos >= minimum if vectors else close_enough(query, r))]
    return keep[:top]


def questions(said):
    """The lines of a reply that ask the owner something. A «?» inside a code block, inline code, a quotation or a
    table is an example, not a question; so is the spoken 🔊 line, which repeats the reply."""
    text = re.sub(r"```.*?(```|\Z)", " ", said or "", flags=re.S)
    out = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or line.startswith(("🔊", ">", "|")):
            continue
        bare = re.sub(r"`[^`\n]*`|«[^»\n]*»|“[^”\n]*”|\"[^\"\n]*\"", " ", line)
        if re.search(r"\?[\s*_)\]]*$", bare):
            out.append(line)
    return out


def step():
    """PostToolUse: the model's latest words and the action it just took are searched."""
    try:
        h = json.load(sys.stdin)
    except ValueError:
        return
    session = h.get("session_id", "")
    ti = h.get("tool_input") or {}
    action = " ".join(str(ti.get(k, "")) for k in ("description", "prompt", "query", "pattern", "command") if ti.get(k))[:600]
    query = (last_words(h.get("transcript_path") or "")[-1200:] + "\n" + action).strip()
    if len(query.split()) < MIN_WORDS * 2:
        return
    seen = seen_read(session)
    digest = hashlib.sha1(query.encode()).hexdigest()
    if seen.get("last") == digest:                  # the same thought, another tool call: already searched
        return
    seen["last"] = digest
    seen_write(session, seen)
    found = relevant(query, project_of(h.get("cwd", "")), STEP_MIN, STEP_TOP, session)
    give(found, session, "PostToolUse", LEAD.format(what="what you are doing now"))


def stop():
    """Stop: the turn ends with a question to the owner → the base is searched for the answer."""
    try:
        h = json.load(sys.stdin)
    except ValueError:
        return
    if h.get("stop_hook_active"):
        return                                      # one search per stop: never a loop
    said = h.get("last_assistant_message") or last_words(h.get("transcript_path") or "")
    asks = questions(said)
    if not asks:
        return
    session = h.get("session_id", "")
    asked = "\n".join(asks[-3:])[:1500]
    found = relevant(asked, project_of(h.get("cwd", "")), HOOK_MIN, STEP_TOP, session)
    give(found, session, "Stop", LEAD.format(what="the question you just asked the owner")
         + " If a record below answers your question, go on with the work and say which record you relied on. "
           "If none does, end the turn again with the same question: do not guess.")


def hook():
    """UserPromptSubmit: search the request, and hand what is found to the model as context."""
    try:
        h = json.load(sys.stdin)
    except ValueError:
        return
    prompt = h.get("prompt") or ""
    if isinstance(prompt, list):
        prompt = "\n".join(b.get("text", "") for b in prompt if isinstance(b, dict))
    if len(prompt.split()) < MIN_WORDS:
        return
    project = project_of(h.get("cwd", ""))
    found = relevant(prompt[:2000], project, HOOK_MIN, HOOK_TOP, h.get("session_id", ""), exact_passes=True)
    give(found, h.get("session_id", ""), "UserPromptSubmit", LEAD.format(what="this request"))


def main():
    a = sys.argv[1:]
    if a and a[0] in ("hook", "step", "stop"):
        if not LOCKED and kb().LOCKED:
            return                                  # the root-owned copy serves (system hooks): never twice
        if not os.path.exists(DB):
            return                                  # no base yet: a hook never makes one
        return {"hook": hook, "step": step, "stop": stop}[a[0]]()
    if a == ["init"]:
        print(kb().init())
        return

    def opt(name, default=""):
        if name in a:
            i = a.index(name)
            value = a[i + 1] if i + 1 < len(a) else default
            del a[i:i + 2]
            return value
        return default
    project, kind, source, n = opt("--project"), opt("--kind", "fact"), opt("--source"), int(opt("-n", "5"))
    as_json = "--json" in a
    if as_json:
        a.remove("--json")
    if a and a[0] in ("search", "list", "reembed", "stats", "probe") and not os.path.exists(DB):
        sys.exit("there is no base yet — the owner runs `bin/genius know init`")
    if len(a) == 2 and a[0] == "search":
        found, vectors = search(a[1], project, n)
        if as_json:
            print(json.dumps([{"score": round(s, 3), **{k: r[k] for k in ("at", "project", "kind", "who", "source", "text", "context")}}
                              for s, r, _cos, _exact in found], ensure_ascii=False, indent=2))
            return
        if not vectors:
            print("(the local embedding model did not answer: exact words only)")
        for s, r, _cos, _exact in found:
            print(f"{s:.2f} · {r['kind']} · {r['project'] or '—'} · {r['source']}")
            print("   " + r["text"][:400].replace("\n", "\n   "))
        if not found:
            print("nothing found")
    elif len(a) == 2 and a[0] == "probe":
        found, vectors = search(a[1], project or project_of(os.getcwd()), 8, skip_session="-")
        print(f"gate: a request {HOOK_MIN}, a step {STEP_MIN}" + ("" if vectors else "   (no vectors: exact words only)"))
        for s, r, cos, exact in found:
            mark = "pass" if (exact or cos >= HOOK_MIN) else "    "
            print(f"  {mark}  cos {cos:.3f}{' key' if exact else '    '}  {(r['project'] or '—')[:14]:<14} {r['text'][:80]}")
    elif len(a) == 2 and a[0] == "add":
        add(a[1], project, kind, source)
    elif len(a) == 2 and a[0] == "drop":
        if a[1] not in kb().trusted():
            sys.exit(f"no record «{a[1]}»")
        owner_write([], [a[1]], f"{APP}: drop from the knowledge base the record {a[1]}")
    elif a == ["list"]:
        signed = kb().trusted()
        for r in db().execute("SELECT * FROM entries ORDER BY project, at"):
            if signed.get(r["id"]) == kb().digest(r):
                print(f"{r['id']} · {r['project'] or '—'} · {r['kind']} · {r['text']}")
    elif a == ["reembed"]:
        c = db()
        rows = [dict(r) for r in c.execute("SELECT * FROM entries WHERE vector IS NULL OR model IS NOT ?", (MODEL,))]
        done = 0
        for i in range(0, len(rows), 16):
            chunk = rows[i:i + 16]
            vecs = embed([r["text"] + ("\n" + r["context"] if r.get("context") else "") for r in chunk])
            if not vecs:
                break
            for r, v in zip(chunk, vecs):
                put(c, r, v)
                done += 1
            c.commit()
        print(f"{done} of {len(rows)} records got a vector of {MODEL}" + ("" if done == len(rows) else " — the local model did not answer"))
    elif a == ["stats"]:
        c = db()
        total = c.execute("SELECT count(*) FROM entries").fetchone()[0]
        k = kb()
        print(f"{total} rows, {len(k.trusted())} signed by the owner · model {MODEL} · {DB}")
        print("  signature: " + ("ok" if k.listed() is not None else "none" if not os.path.exists(k.MANIFEST) else "BROKEN: nothing is served"))
        print("  system lock: " + (f"on ({k.LOCK}, root)" if k.LOCKED else "off — sudo bin/kb-lock install"))
        import shutil
        if not shutil.which("ollama"):
            print("  vectors: off — Ollama is not installed. The search works on exact words. For search by meaning: "
                  f"brew install ollama && ollama pull {MODEL} && bin/genius know reembed")
        elif embed(["ok"]) is None:
            print(f"  vectors: off — the model is missing or the server does not answer: ollama pull {MODEL} && bin/genius know reembed")
        else:
            print("  vectors: on (local, nothing leaves this computer)")
        for r in c.execute("SELECT project, kind, count(*) AS n, sum(vector IS NULL) AS bare FROM entries GROUP BY 1, 2 ORDER BY 1, 2"):
            print(f"  {r['project'] or '—'} · {r['kind']}: {r['n']}" + (f" ({r['bare']} without a vector)" if r["bare"] else ""))
    else:
        sys.exit('usage: bin/genius know init | search "<question>" [--project p] [-n 5] [--json] | add "<text>" [--project p] '
                 "[--kind rule|decision|fact] [--source s] | drop <id> | list | reembed | stats | probe \"<text>\"")


if __name__ == "__main__":
    main()
