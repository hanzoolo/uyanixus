"""Shared paths and file protocol for the AI bridge.

Standard library only, so `ask` works without Playwright installed.

Message files are Markdown with one JSON header line:

    <!-- bridge {"id": "3f2a...", "action": "send", "find": "SAD review"} -->
    <body>

Inbox headers carry `id`, `provider` (chatgpt | gemini | grok), `action`
(send | read | list | projects) and the target options; outbox headers carry
the same `id`, a `status` (ok | error | timeout | ambiguous) and, after a
send, the chat `url`.
A hand-written inbox with no header is a plain send.
Both files are written atomically (temp file + rename), so a reader never
sees a half-written message.
"""

import fcntl
import json
import os
import re
from pathlib import Path

# Explicit override only. Deliberately NOT derived from XDG_DATA_HOME: on this
# machine that is already set to the real data dir, so a fallback would
# silently point tests at live state.
STATE = Path(os.environ.get("AI_BRIDGE_STATE")
             or Path.home() / ".local/share/ai-bridge")
INBOX = STATE / "to_chatgpt.md"
OUTBOX = STATE / "from_chatgpt.md"
PROFILE = STATE / "chrome-profile"
LOCK = STATE / "worker.lock"
LOG = STATE / "bridge.log"
CDP_PORT = int(os.environ.get("AI_BRIDGE_PORT", "9222"))

IMAGES = STATE / "images"      # images that came back in replies
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif"}
MAX_IMAGE = 20 * 1024 * 1024


def check_images(paths):
    """Absolute paths of the images to attach, or ValueError with the reason."""
    out = []
    for p in paths or []:
        path = os.path.abspath(os.path.expanduser(str(p)))
        ext = os.path.splitext(path)[1].lower()
        if ext not in IMAGE_TYPES:
            raise ValueError(f"not an image (png/jpg/webp/gif): {p}")
        try:
            size = os.path.getsize(path)
        except OSError:
            raise ValueError(f"image not found: {p}") from None
        if size > MAX_IMAGE:
            raise ValueError(f"image too big ({size // 1048576} MB, max 20): {p}")
        out.append(path)
    return out


_HEADER_RE = re.compile(r"\A<!-- bridge (\{.*?\}) -->[ \t]*\n?", re.S)


def parse(text):
    """Return (fields, body). A file without a valid header gives ({}, text)."""
    m = _HEADER_RE.match(text)
    if not m:
        return {}, text
    try:
        fields = json.loads(m.group(1))
    except ValueError:
        return {}, text
    return (fields if isinstance(fields, dict) else {}), text[m.end():]


def render(fields, body):
    # '>' only occurs inside JSON strings, so escaping it keeps a title like
    # "a --> b" from closing the HTML comment early.
    head = json.dumps(fields, ensure_ascii=False).replace(">", "\\u003e")
    return f"<!-- bridge {head} -->\n{body.rstrip()}\n"


def read(path):
    try:
        return parse(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def take_worker_lock():
    """Return an open, exclusively locked file, or None if a worker holds it.

    The worker keeps the returned object alive for its whole life; the kernel
    drops the lock when the process exits, so a crash never leaves it stale.
    """
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    f = open(LOCK, "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    return f


CLIENT_LOCK = STATE / "client.lock"


def request_pending():
    """True while the inbox holds a request the worker hasn't answered yet
    (same test as bridge.answered_already, inverted)."""
    try:
        inbox = INBOX.stat().st_mtime_ns
    except FileNotFoundError:
        return False
    try:
        return OUTBOX.stat().st_mtime_ns < inbox
    except FileNotFoundError:
        return True  # a request and no answer at all yet


def take_client_lock(wait_s, on_wait=None, poll=0.5):
    """The bridge has one request slot (the inbox file), so callers take turns.

    Returns an open, exclusively locked file once this caller owns the slot, or
    None after `wait_s` seconds. `on_wait()` is called once if another caller
    holds it. A caller that dies drops its lock with its process. The lock alone
    isn't enough: a caller killed after writing the inbox leaves a request the
    worker is still answering, and overwriting it then would get the new request
    skipped (outbox newer than inbox). So also wait, within the same budget, for
    any such orphan to be answered; past the budget, go ahead anyway.
    """
    import time
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    deadline = time.monotonic() + wait_s
    f = open(CLIENT_LOCK, "a")
    told = False
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                f.close()
                return None
            if not told and on_wait:
                on_wait()
                told = True
            time.sleep(poll)
    while request_pending() and worker_running() and time.monotonic() < deadline:
        if not told and on_wait:
            on_wait()
            told = True
        time.sleep(poll)
    return f


def worker_running():
    f = take_worker_lock()
    if f is None:
        return True
    f.close()  # releases the probe lock
    return False


# --------------------------------------------------------------------------
# Health (2026-12-20): what each site last did, for the app's dots and `bridge.py doctor`
# --------------------------------------------------------------------------

HEALTH = STATE / "health.json"

# What went wrong, from the bridge's own fixed messages (bridge.diagnose, BridgeError,
# `ask`). The first match wins, so the specific ones come first.
_PROBLEMS = (
    ("service", re.compile(r"worker is not running|isn't running|bridge stayed busy", re.I)),
    ("chrome", re.compile(r"Chrome (did not open|is open without|not found)|"
                          r"Browser automation failed|browser gone", re.I)),
    ("cloudflare", re.compile(r"Cloudflare", re.I)),
    ("login", re.compile(r"Not logged in|sign in again", re.I)),
    ("refused", re.compile(r" refused: ", re.I)),
    ("page", re.compile(r"prompt box not found|did not reach the .* input box|"
                        r"did not start a reply|didn't show the attached", re.I)),
    ("timeout", re.compile(r"timed? ?out|partial reply", re.I)),
)


def classify(text):
    """One word for an error text: service | chrome | cloudflare | login | refused | page |
    timeout | other ("" for no text)."""
    if not (text or "").strip():
        return ""
    for name, rx in _PROBLEMS:
        if rx.search(text):
            return name
    return "other"


def read_health():
    """{site: {status, problem, line, at}}; {} if there is none yet or it is unreadable."""
    try:
        data = json.loads(HEALTH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record_health(site, status, problem="", line="", at=None):
    """Store what `site` last did. status: ok | error | fixed | needs_you | refused | broken.
    `line` is one plain sentence (never prompt or reply text)."""
    import time
    data = read_health()
    data[site] = {"status": status, "problem": problem or "", "line": (line or "")[:300],
                  "at": int(at if at is not None else time.time())}
    write_atomic(HEALTH, json.dumps(data, ensure_ascii=False, indent=1))
    return data[site]
