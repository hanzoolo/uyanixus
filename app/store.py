"""Conversations on disk: one folder per conversation under config.DATA/conversations/.

  <id>/meta.json     {id, title, created, updated, session_id, chats: {model: url}, note}
  <id>/events.jsonl  what the window shows, one record per line: {t, kind, data}

Trashed (2026-11-25): DATA/trash/<id>-<time>/{conversation/, build/, images/, trashed.json}.
Moved, not deleted; move the folders back to restore.

Two lanes (2026-11-22): the discussion ("chat") and its build ("build") share one record; every
record's data carries "lane". Records from before that have none: the window infers it
(between build_start and build_accept/build_discard → build).

Only finished things are recorded (no streaming deltas), so replaying the file rebuilds
the chat and the Steps log exactly. Writes are append-only, and meta is replaced
atomically, so a crash never leaves a half-written conversation.
"""
import json
import os
import re
import time
import uuid

ID_RE = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}")     # what Store.new() makes

# what is worth keeping; the rest (deltas, busy, thinking) is live-only
RECORDED = {"user", "direct_sent", "direct_reply", "session", "text", "tool_call", "ask_sent",
            "tool_result", "ask_reply", "denied", "turn_end", "note", "stopped", "error",
            "decision_ok", "plan_ok",               # your approvals in Decisions and Plan
            "brief",                                # Claude wrote a project's brief
            "build_start", "edit_diff", "permission", "build_accept", "build_undo",
            "build_discard",                        # Build mode
            "fresh",                                # continued from the note's Handoff, new session
            "concluded", "reopened", "built_elsewhere",   # the conversation's kind (2026-11-25)
            # a Research conversation's job (Knowledge Hub, 2026-12-08): its id, each state it
            # reached (planned, approved, running, done, failed), and extension rounds
            "research_job", "research_state", "research_round"}


class Conversation:
    def __init__(self, root: str, cid: str, meta: dict):
        self.root, self.id, self.meta = root, cid, meta
        self.lane = "chat"                   # where Claude works now; the window keeps it current

    @property
    def dir(self):
        return os.path.join(self.root, self.id)

    @property
    def title(self):
        return self.meta.get("title") or "New conversation"

    def record(self, kind: str, data: dict, lane: str | None = None) -> None:
        """Append one record, tagged with `lane` (default: self.lane). `data` isn't changed."""
        if kind not in RECORDED:
            return
        data = {**data, "lane": lane or self.lane}
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, "events.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": time.time(), "kind": kind, "data": data},
                                ensure_ascii=False) + "\n")
        self.meta["updated"] = time.time()
        if kind == "user" and data["lane"] == "chat":    # talked on: Outcomes compares it with summary_at
            self.meta["last_user"] = self.meta["updated"]
        self.save()

    def update(self, **kw) -> None:
        self.meta.update(kw)
        self.meta["updated"] = time.time()
        self.save()

    def rename(self, title: str) -> bool:
        """The user's own title (whitespace folded). An empty one is refused: False."""
        title = " ".join((title or "").split())
        if not title:
            return False
        if title != self.meta.get("title") or self.meta.get("title_auto"):
            self.update(title=title, title_auto=False)     # yours: a generated title never replaces it
        return True

    def set_chat(self, model: str, url: str | None) -> None:
        if url and self.meta.setdefault("chats", {}).get(model) != url:
            self.meta["chats"][model] = url
            self.save()

    def save(self) -> None:
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, "meta.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def events(self):
        """Recorded events, oldest first. A torn last line (crash mid-write) is skipped."""
        path = os.path.join(self.dir, "events.jsonl")
        try:
            fh = open(path, encoding="utf-8")
        except FileNotFoundError:
            return
        with fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                yield r.get("kind"), r.get("data") or {}, r.get("t")


class Store:
    def __init__(self, data_dir: str):
        self.root = os.path.join(data_dir, "conversations")

    def new(self) -> Conversation:
        cid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        now = time.time()
        # not saved until something happens in it: an unused "New" leaves no folder behind
        return Conversation(self.root, cid, {"id": cid, "title": "", "created": now,
                                             "updated": now, "session_id": None, "chats": {}})

    def list(self) -> list[Conversation]:
        out = []
        try:
            names = os.listdir(self.root)
        except FileNotFoundError:
            return out
        for name in names:
            try:
                with open(os.path.join(self.root, name, "meta.json"), encoding="utf-8") as fh:
                    meta = json.load(fh)
            except (OSError, ValueError):
                continue
            out.append(Conversation(self.root, name, meta))
        out.sort(key=lambda c: c.meta.get("updated") or 0, reverse=True)
        return out

    def get(self, cid: str) -> Conversation | None:
        return next((c for c in self.list() if c.id == cid), None)

    def trash(self, cid: str, extra=()) -> str | None:
        """Move conversation `cid` out of the list, into DATA/trash/<cid>-<time>/conversation, with
        each (name, path) in `extra` that exists (its build copy, its images) beside it. Moves only,
        never deletes: putting the folders back restores it (trashed.json says from where).
        None if `cid` isn't a conversation this store holds."""
        if not ID_RE.fullmatch(cid or ""):
            return None
        src = os.path.join(self.root, cid)
        if not os.path.isfile(os.path.join(src, "meta.json")):
            return None
        title = ""
        try:
            with open(os.path.join(src, "meta.json"), encoding="utf-8") as fh:
                title = json.load(fh).get("title") or ""
        except (OSError, ValueError):
            pass
        now = time.time()
        dest = os.path.join(os.path.dirname(self.root), "trash", f"{cid}-{int(now)}")
        os.makedirs(dest)                     # a fresh folder: never merges into an old trash entry
        moved = {"conversation": src}
        os.replace(src, os.path.join(dest, "conversation"))
        for name, path in extra:
            if name and "/" not in name and path and os.path.isdir(path):
                os.replace(path, os.path.join(dest, name))
                moved[name] = path
        with open(os.path.join(dest, "trashed.json"), "w", encoding="utf-8") as fh:
            json.dump({"id": cid, "title": title, "trashed": now, "from": moved}, fh,
                      ensure_ascii=False, indent=1)
        return dest
