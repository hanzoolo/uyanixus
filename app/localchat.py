"""Offline chat with the local Ollama models: the client and the chats on disk. No GTK.

Deliberately separate from the discussion app: nothing here knows about Claude, the bridge,
events.py or store.py. The only shared thing is `config.DATA` (the data directory).

  <DATA>/local/<id>/meta.json       {id, title, model, created, updated, system?, temperature?}
  <DATA>/local/<id>/messages.jsonl  {t, role: user|assistant, content, model?, stats?} per line

Messages are appended and meta is replaced atomically, like store.py, so a crash never
leaves a half-written chat (Regenerate rewrites messages.jsonl, also atomically). Only finished
replies are written (a stopped reply is kept as the text that had arrived, marked `stopped`).

Besides the chat: what's in memory and for how long (/api/ps), unload / warm up, and the models
manager (pull, delete, show). All plain HTTP to Ollama: nothing here needs root.

The Ollama on this machine is CPU-only, one model at a time (OLLAMA_NUM_PARALLEL=1) and binds
127.0.0.1:11434 only; see arch-linux docs/local-ai.md.
"""
import datetime
import http.client
import json
import os
import re
import shutil
import socket
import time
import uuid

DEFAULT_HOST = "127.0.0.1:11434"
CTX_CHOICES = (2048, 4096, 8192)
DEFAULT_CTX = 4096          # Ollama's own default on this machine (no GPU → 4096)
DEFAULT_KEEP = "5m"         # how long a model stays in RAM after a reply (Ollama's own default)
# the creativity presets a chat can pick (None = the model's own default)
TEMPERATURES = ((None, "Model default"), (0.2, "Precise"), (0.7, "Balanced"), (1.0, "Creative"))
CHARS_PER_TOKEN = 3.5       # a rough, slightly pessimistic estimate; only used to trim history


def host() -> str:
    """UYANIXUS_OLLAMA overrides (tests use a fake server); never OLLAMA_HOST, which can be 0.0.0.0."""
    return os.environ.get("UYANIXUS_OLLAMA") or DEFAULT_HOST


class OllamaError(Exception):
    """Something to show the user in plain words."""


def _connect(timeout):
    h, _, p = host().partition(":")
    return http.client.HTTPConnection(h or "127.0.0.1", int(p or 11434), timeout=timeout)


def _detail(body: bytes) -> str:
    """Ollama's own error text from a reply body ({"error": …}), else the body itself."""
    text = body.decode("utf-8", "replace")[:300].strip()
    try:
        return json.loads(text).get("error") or text
    except (ValueError, AttributeError):
        return text


def _call(method, path, payload=None, timeout=3):
    conn = _connect(timeout)
    try:
        if payload is None:
            conn.request(method, path)
        else:
            conn.request(method, path, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        resp = conn.getresponse()
        body = resp.read()
        if resp.status != 200:
            raise OllamaError(_detail(body) or f"Ollama answered {resp.status} for {path}")
        return json.loads(body or b"{}")
    except (OSError, http.client.HTTPException, ValueError) as e:
        if isinstance(e, OllamaError):
            raise
        # a refused connection, or a quick status read that hangs, means Ollama isn't up
        raise OllamaError(down_text() if isinstance(e, ConnectionRefusedError) or method == "GET"
                          else f"Ollama didn't finish {path}: {e}") from e
    finally:
        conn.close()


def _get(path, timeout=3):
    return _call("GET", path, None, timeout)


def down_text() -> str:
    return ("Ollama isn't answering at " + host() + ". Start it with "
            "`systemctl start ollama` (needs your password: run it with ! in a Claude session, "
            "or in a terminal), and check `systemctl status ollama`.")


def models() -> list[dict]:
    """Installed models: [{name, size (bytes), params, quant}], smallest first."""
    out = []
    for m in _get("/api/tags").get("models", []):
        d = m.get("details") or {}
        out.append({"name": m.get("name") or m.get("model"), "size": int(m.get("size") or 0),
                    "params": d.get("parameter_size") or "", "quant": d.get("quantization_level") or ""})
    return sorted((m for m in out if m["name"]), key=lambda m: m["size"])


def _epoch(iso: str):
    """Ollama's expires_at ('2026-11-26T15:04:05.123456789+01:00') → epoch seconds, or None.
    Go writes nanoseconds; fromisoformat takes at most microseconds, so the fraction is cut."""
    if not iso:
        return None
    iso = re.sub(r"(\.\d{6})\d+", r"\1", iso).replace("Z", "+00:00")
    try:
        return datetime.datetime.fromisoformat(iso).timestamp()
    except ValueError:
        return None


def loaded_info() -> list[dict]:
    """Models in memory right now (/api/ps): [{name, size (bytes of RAM), expires (epoch|None),
    ctx}]; [] if Ollama is down."""
    try:
        ms = _get("/api/ps").get("models", [])
    except OllamaError:
        return []
    return [{"name": m["name"], "size": int(m.get("size") or 0), "expires": _epoch(m.get("expires_at") or ""),
             "ctx": int(m.get("context_length") or 0)} for m in ms if m.get("name")]


def loaded() -> list[str]:
    """Names of the models in memory right now; [] if Ollama is down."""
    return [m["name"] for m in loaded_info()]


KEEP_FOREVER = 365 * 86400     # keep_alive -1 shows as an expiry centuries away


def until(expires, now=None) -> str:
    """'unloads in 4 min' / 'unloads in 30 s' / 'stays loaded' / '' for a loaded model's expiry."""
    if not expires:
        return ""
    left = expires - (now or time.time())
    if left > KEEP_FOREVER:
        return "stays loaded"
    if left <= 0:
        return "unloading"
    return f"unloads in {int(left)} s" if left < 60 else f"unloads in {round(left / 60)} min"


def gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB"


def keep_alive_value(setting: str):
    """The keep_alive setting as Ollama wants it: '5m' stays a duration string; '0' and '-1' must be
    numbers (Go's duration parser rejects a unitless '-1')."""
    s = str(setting or "").strip()
    return int(s) if s.lstrip("-").isdigit() else (s or DEFAULT_KEEP)


def unload(model: str) -> None:
    """Free the model's RAM now (keep_alive 0). A reply it is writing is cut off."""
    _call("POST", "/api/generate", {"model": model, "keep_alive": 0, "stream": False}, timeout=30)


def warm(model: str, keep_alive=None) -> None:
    """Load the model without asking anything, so the first reply starts at once. Blocks until it's in
    memory (tens of seconds on this CPU-only machine): call it from a worker thread."""
    _call("POST", "/api/generate", {"model": model, "stream": False,
                                    "keep_alive": keep_alive_value(keep_alive)}, timeout=600)


def delete(model: str) -> None:
    """Remove an installed model from disk (Ollama's own store; layers other models share stay)."""
    _call("DELETE", "/api/delete", {"model": model}, timeout=30)


def show(model: str) -> dict:
    """What a model is: {family, params, quant, ctx (what it was trained for), license, abilities}."""
    d = _call("POST", "/api/show", {"model": model}, timeout=10)
    det, info = d.get("details") or {}, d.get("model_info") or {}
    arch = info.get("general.architecture") or det.get("family") or ""
    lic = info.get("general.license") or next(
        (ln.strip() for ln in (d.get("license") or "").splitlines() if ln.strip()), "")
    return {"family": det.get("family") or arch, "params": det.get("parameter_size") or "",
            "quant": det.get("quantization_level") or "", "ctx": int(info.get(f"{arch}.context_length") or 0),
            "license": lic[:80], "abilities": list(d.get("capabilities") or [])}


def disk_free() -> int:
    """Free bytes where Ollama keeps its models (/var/lib/ollama, on the root filesystem here)."""
    for path in ("/var/lib/ollama", "/"):
        try:
            return shutil.disk_usage(path).free
        except OSError:
            continue
    return 0


def fit(messages: list[dict], num_ctx: int, reserve: int = 512) -> list[dict]:
    """The newest messages that fit in `num_ctx` (minus `reserve` for the reply), always keeping
    at least the last one. Ollama would cut the oldest text silently; this does it in whole messages."""
    budget = max(256, num_ctx - reserve) * CHARS_PER_TOKEN
    out, used = [], 0.0
    for m in reversed(messages):
        n = len(m["content"]) + 16
        if out and used + n > budget:
            break
        out.append({"role": m["role"], "content": m["content"]})
        used += n
    return out[::-1]


class _Stream:
    """One streamed Ollama call (JSON lines). `_stream(path, payload, on_line)` blocks (call it from a
    worker thread); `cancel()` may be called from any thread and makes the reader return at once."""

    def __init__(self):
        self._conn = None
        self._sock = None       # kept here: http.client drops conn.sock once the reply will close
        self.stopped = False

    def cancel(self):
        self.stopped = True
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)      # unblocks the reader in the worker
            except OSError:
                pass

    def _stream(self, path, payload, on_line, what) -> None:
        """Calls on_line(dict) per line until one returns True (done) or the reply ends."""
        # a cold start on the CPU loads a few GB before the first token; a pull can take long: be patient
        self._conn = _connect(600)
        try:
            self._conn.connect()
            self._sock = self._conn.sock
            if self.stopped:
                return
            self._conn.request("POST", path, json.dumps(payload).encode(), {"Content-Type": "application/json"})
            resp = self._conn.getresponse()
            if resp.status != 200:
                raise OllamaError(f"{what}: {_detail(resp.read()) or resp.status}")
            while True:
                line = resp.readline()
                if not line:
                    break
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("error"):
                    raise OllamaError(f"{what}: {d['error']}")
                if on_line(d):
                    break
        except (OSError, http.client.HTTPException) as e:
            if not self.stopped:
                raise OllamaError(down_text() if isinstance(e, ConnectionRefusedError)
                                  else f"The connection to Ollama broke: {e}") from e
        finally:
            try:
                self._conn.close()
            except OSError:
                pass


class Request(_Stream):
    """One streamed /api/chat call. `run(on_token)` blocks (call it from a worker thread) and
    returns {"text", "stats", "stopped"}; `cancel()` may be called from any thread.

    `system` is the chat's standing instruction (sent first, never trimmed away), `temperature` None
    leaves the model's own default, `keep_alive` is how long the model stays in RAM afterwards."""

    def __init__(self, model: str, messages: list[dict], num_ctx: int = DEFAULT_CTX,
                 keep_alive=DEFAULT_KEEP, system: str = "", temperature=None):
        super().__init__()
        self.model, self.num_ctx = model, num_ctx
        self.keep_alive, self.temperature = keep_alive_value(keep_alive), temperature
        self.system = (system or "").strip()
        reserve = 512 + int(len(self.system) / CHARS_PER_TOKEN) + 8
        self.messages = ([{"role": "system", "content": self.system}] if self.system else []) \
            + fit(messages, num_ctx, reserve)

    def run(self, on_token) -> dict:
        options = {"num_ctx": self.num_ctx}
        if self.temperature is not None:
            options["temperature"] = float(self.temperature)
        text, stats = [], {}

        def line(d):
            piece = (d.get("message") or {}).get("content") or ""
            if piece:
                text.append(piece)
                on_token(piece)
            if d.get("done"):
                stats.update({k: d[k] for k in ("eval_count", "eval_duration", "prompt_eval_count",
                                                "total_duration", "load_duration") if k in d})
                return True
            return False
        self._stream("/api/chat", {"model": self.model, "messages": self.messages, "stream": True,
                                   "keep_alive": self.keep_alive, "options": options}, line, self.model)
        return {"text": "".join(text), "stats": stats, "stopped": self.stopped}


class Pull(_Stream):
    """Download a model (/api/pull). `run(on_progress)` blocks and calls on_progress(status, done, total)
    with byte counts (0, 0 for steps without a size); returns {"ok", "stopped"}. A stopped download
    keeps its finished parts, so pulling the same name again resumes it."""

    NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*(:[A-Za-z0-9._-]+)?")

    def __init__(self, model: str):
        super().__init__()
        self.model = model.strip()

    def run(self, on_progress) -> dict:
        if not self.NAME.fullmatch(self.model):
            raise OllamaError(f"“{self.model}” isn't a model name. Names look like phi4-mini or llama3.2:3b.")
        ok = []

        def line(d):
            status = d.get("status") or ""
            on_progress(status, int(d.get("completed") or 0), int(d.get("total") or 0))
            if status == "success":
                ok.append(True)
                return True
            return False
        self._stream("/api/pull", {"model": self.model, "stream": True}, line, self.model)
        return {"ok": bool(ok), "stopped": self.stopped}


def speed(stats: dict) -> str:
    """'4.2 tok/s' from a reply's stats, or ''."""
    n, ns = stats.get("eval_count"), stats.get("eval_duration")
    return f"{n / (ns / 1e9):.1f} tok/s" if n and ns else ""


# --------------------------------------------------------------------- the chats ----

def title_from(text: str, n: int = 60) -> str:
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    line = re.sub(r"\s+", " ", line)
    if len(line) <= n:
        return line
    cut = line[:n - 1]
    if line[n - 1] != " " and cut.rfind(" ") >= n // 2:     # at a whole word, unless that loses half
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,;:.-–—") + "…"


class Chat:
    def __init__(self, root: str, meta: dict):
        self.root, self.meta = root, meta

    @property
    def id(self):
        return self.meta["id"]

    @property
    def dir(self):
        return os.path.join(self.root, self.id)

    @property
    def title(self):
        return self.meta.get("title") or "New chat"

    def add(self, role: str, content: str, **extra) -> None:
        os.makedirs(self.dir, exist_ok=True)
        rec = {"t": time.time(), "role": role, "content": content, **extra}
        with open(os.path.join(self.dir, "messages.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if role == "user" and not self.meta.get("title"):
            self.meta["title"] = title_from(content)
        self.meta["updated"] = rec["t"]
        self.save()

    def update(self, **kw) -> None:
        self.meta.update(kw)
        self.meta["updated"] = time.time()
        self.save()

    def save(self) -> None:
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, "meta.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def drop_last_reply(self) -> bool:
        """Regenerate: take the last message away if it's a reply (the one place messages.jsonl is
        rewritten; atomically, through a temp file, so a crash keeps the old file whole)."""
        msgs = self.messages()
        if not msgs or msgs[-1]["role"] != "assistant":
            return False
        path = os.path.join(self.dir, "messages.jsonl")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            for m in msgs[:-1]:
                fh.write(json.dumps(m, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
        self.meta["updated"] = time.time()
        self.save()
        return True

    def messages(self) -> list[dict]:
        """Oldest first; a torn last line (crash mid-write) is skipped."""
        out = []
        try:
            fh = open(os.path.join(self.dir, "messages.jsonl"), encoding="utf-8")
        except FileNotFoundError:
            return out
        with fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("role") in ("user", "assistant"):
                    out.append(d)
        return out


class LocalStore:
    def __init__(self, data_dir: str):
        self.root = os.path.join(data_dir, "local")

    def create(self, model: str = "") -> Chat:
        now = time.time()
        chat = Chat(self.root, {"id": time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4],
                                "title": "", "model": model, "created": now, "updated": now})
        return chat          # written on the first message, so an empty "New chat" leaves nothing

    def open(self, cid: str) -> Chat | None:
        try:
            with open(os.path.join(self.root, cid, "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
        except (OSError, ValueError):
            return None
        return Chat(self.root, meta) if isinstance(meta, dict) and meta.get("id") == cid else None

    def list(self, query: str = "") -> list[Chat]:
        """Newest first. `query` matches the title or any message's text (case-insensitive)."""
        try:
            ids = os.listdir(self.root)
        except FileNotFoundError:
            return []
        chats = [c for c in (self.open(i) for i in ids) if c]
        q = query.strip().lower()
        if q:
            chats = [c for c in chats if q in c.title.lower()
                     or any(q in m["content"].lower() for m in c.messages())]
        return sorted(chats, key=lambda c: c.meta.get("updated", 0), reverse=True)

    def delete(self, cid: str) -> bool:
        """Remove one chat's own folder (only an id this store listed: no path separators)."""
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", cid or ""):
            return False
        path = os.path.join(self.root, cid)
        if not os.path.isfile(os.path.join(path, "meta.json")):
            return False
        shutil.rmtree(path)
        return True
