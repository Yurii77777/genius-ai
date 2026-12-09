"""The signed list of the knowledge base: what the owner put there with Touch ID, and nothing else.

<DIR>/manifest.json  {"ids": {id: sha256 of the record}}
<DIR>/manifest.sig   its signature by the owner's Secure Enclave key (bin/lib/kbkey.swift)
A reader takes only records whose hash is in a list with a valid signature. The hash covers the date the owner
last verified the record and its zone tag too, so neither can be moved by a row written around the signature. A row written any other way
(sqlite, a script, an agent) is not in the list: no hook shows it and the next write by the owner drops it.
"""
import base64
import hashlib
import json
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
# The base has its own name: it never shares a folder, a key or a lock with another install or product.
APP = "genius-ai-pro"
# outside the repo: a folder inside it is writable for sandboxed agents, this one is not
DIR = os.path.expanduser(f"~/Library/Application Support/{APP}/kb")
DB = os.path.join(DIR, "knowledge.db")
MANIFEST, SIG = os.path.join(DIR, "manifest.json"), os.path.join(DIR, "manifest.sig")
# After `sudo bin/kb-lock install` the public key, the signing tool and this code belong to root:
# no agent and no script of this user can replace them. Without the lock they are taken from DIR.
LOCK = f"/Library/Application Support/{APP}/kb-lock"
LOCKED = os.path.exists(os.path.join(LOCK, "pub.pem"))
KEY = os.path.join(DIR, "key.data")
PUB = os.path.join(LOCK if LOCKED else DIR, "pub.pem")
TOOL = os.path.join(LOCK if LOCKED else DIR, "kbkey")
FIELDS = ("id", "at", "project", "kind", "source", "text", "context")
# Added later, signed only when they carry a value: a record written before them keeps the digest it was signed with,
# so the owner's old signatures stay valid. Once set, a change of either (a re-stamp, a zone tag) needs a new signature.
OPTIONAL = ("last_verified", "scope")


def field(r, k):
    """A column of a database row or a key of a dict; "" when the column does not exist yet (a base not migrated)."""
    try:
        return r[k] or ""
    except (KeyError, IndexError):
        return ""


def digest(r):
    vals = [field(r, k) for k in FIELDS]
    extra = [[k, field(r, k)] for k in OPTIONAL if field(r, k)]
    if extra:
        vals.append(extra)
    return hashlib.sha256(json.dumps(vals, ensure_ascii=False).encode()).hexdigest()


def verified(body, sig):
    try:
        with tempfile.NamedTemporaryFile() as s:
            s.write(sig)
            s.flush()
            return subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", PUB, "-signature", s.name],
                                  input=body, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def listed():
    """{id: hash} of the signed list; None when there is none or its signature is wrong."""
    try:
        with open(MANIFEST, "rb") as f:
            body = f.read()
        with open(SIG, "rb") as f:
            sig = f.read()
    except OSError:
        return None
    return json.loads(body)["ids"] if verified(body, sig) else None


def trusted():
    return listed() or {}


def sign(body, reason):
    """The owner's signature over `body` (Touch ID), or None when the owner did not confirm.

    The one signing path for everything that needs the owner's finger. The tool and the public key come from the lock when it is installed, so no agent can replace them.
    """
    global LAST_ERROR
    LAST_ERROR = ""
    try:
        r = subprocess.run([TOOL, "sign", KEY, reason], input=body, capture_output=True, timeout=120)
        sig = base64.b64decode(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        LAST_ERROR = f"{type(e).__name__}: {e}"
        return None
    if r.returncode:
        LAST_ERROR = r.stderr.decode(errors="replace").strip() or f"exit {r.returncode}"
        return None
    if verified(body, sig):
        return sig
    LAST_ERROR = "the signature does not match the public key"
    return None


def init():
    """A new, empty base with a new key of the owner. Never replaces one: a base that exists is left as it is."""
    src = os.path.join(os.path.dirname(os.path.realpath(__file__)), "kbkey.swift")
    if os.path.exists(KEY) or os.path.exists(os.path.join(DIR, "pub.pem")) or os.path.exists(DB) or LOCKED:
        return f"✅ the knowledge base is already there: {DIR}\n   It is left as it is."
    if os.uname().sysname != "Darwin":
        return "⛔ macOS only: the owner's key lives in the Secure Enclave of a Mac."
    if subprocess.run(["/usr/bin/xcrun", "--find", "swiftc"], capture_output=True).returncode:
        return "⛔ Xcode Command Line Tools are missing. Run:  xcode-select --install   then this command again."
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    tool = os.path.join(DIR, "kbkey")
    r = subprocess.run(["/usr/bin/xcrun", "swiftc", "-O", "-o", tool, src], capture_output=True, text=True, timeout=600)
    if r.returncode:
        return "⛔ the signing tool did not build:\n" + r.stderr.strip()[-600:]
    r = subprocess.run([tool, "init", KEY, os.path.join(DIR, "pub.pem")], capture_output=True, text=True, timeout=60)
    if r.returncode:
        return ("⛔ the key was not made: " + r.stderr.strip() +
                "\n   The key needs a Mac with a Secure Enclave (Apple silicon, or Intel with a T2 chip).")
    return (f"✅ new empty knowledge base: {DIR}\n"
            "   Write your first rule in Claude Code:   /know <text>      (Touch ID confirms it)\n"
            "   See the state:                          bin/genius know stats\n"
            "   The hooks load when a Claude Code session starts in this folder.")


def signed_write(ids, reason):
    """Ask the owner (Touch ID), then replace the list. False when the owner did not confirm."""
    body = json.dumps({"ids": ids}, sort_keys=True).encode()
    sig = sign(body, reason)
    if sig is None:
        return False
    for path, data in ((MANIFEST, body), (SIG, sig)):
        tmp = f"{path}.{os.getpid()}"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    return True
