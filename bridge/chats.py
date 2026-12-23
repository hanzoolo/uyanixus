"""Find, list and read ChatGPT conversations and projects.

Works on the JSON endpoints the ChatGPT web app itself uses. The caller passes
`api(path) -> dict`, which bridge.py runs inside the logged-in page, so this
module has no browser code and can be tested with a fake `api`.

Endpoints (verified 2026-11-13; undocumented, may change):
  /backend-api/conversations?offset=&limit=&order=updated   recent chats
  /backend-api/conversations/search?query=&cursor=          server search (semantic)
  /backend-api/gizmos/snorlax/sidebar?cursor=                projects (paged)
  /backend-api/gizmos/<g-p-id>/conversations?cursor=         chats in a project
  /backend-api/conversation/<id>                             one full thread
"""

import json
import re
import time
from datetime import datetime
from urllib.parse import quote

BASE = "https://chatgpt.com"
MAX_PAGES = 20

# ChatGPT marks inline citations/entities with private-use characters:
#    kind  payload    (e.g. cite, turn0search3)
_MARKER_RE = re.compile("([^]*)?([^]*)")
_CONV_ID_RE = re.compile(r"/c/([0-9a-f][0-9a-f-]{20,})")


class Ambiguous(Exception):
    """No single match. `candidates` are chat/project dicts to show the user."""

    def __init__(self, what, query, candidates):
        self.what, self.query, self.candidates = what, query, candidates
        super().__init__(f"{what} {query!r}")

    def report(self):
        if not self.candidates:
            return f'No {self.what} matches "{self.query}".'
        lines = [f'No single {self.what} matches "{self.query}". Candidates:']
        lines += [f"- {line(c)}" for c in self.candidates]
        lines.append("Use --url with the right one (or a more exact title).")
        return "\n".join(lines)


# --------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------

def when(ts):
    """Epoch seconds or ISO string -> '12 Nov, 9:41 PM' (local, 12-hour)."""
    if ts in (None, ""):
        return ""
    try:
        if isinstance(ts, (int, float)):
            dt = datetime.fromtimestamp(ts)
        else:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone()
    except (ValueError, OverflowError, OSError):
        return ""
    return dt.strftime("%-d %b, %-I:%M %p")


def chat_url(conv_id, project=None):
    if project:
        return f"{BASE}/g/{project['short_url']}/c/{conv_id}"
    return f"{BASE}/c/{conv_id}"


def project_url(project):
    return f"{BASE}/g/{project['short_url']}/project"


def conv_id_from_url(url):
    m = _CONV_ID_RE.search(url or "")
    return m.group(1) if m else None


def line(item):
    """One-line description of a chat or project dict."""
    bits = [item.get("title") or item.get("name") or "(untitled)"]
    if item.get("project"):
        bits.append(item["project"]["name"])
    if item.get("updated"):
        bits.append(when(item["updated"]))
    bits.append(item["url"])
    return " · ".join(bits)


def _clean(text):
    def repl(m):
        kind, payload = m.group(1), m.group(2)
        if kind == "entity":  # payload like ["people","Ada Lovelace",...]
            try:
                return str(json.loads(payload)[1])
            except (ValueError, IndexError, TypeError):
                return ""
        return ""
    return _MARKER_RE.sub(repl, text)


# ChatGPT's layout markup (seen 2026-11-18): replies can carry JSX-like tags for its
# rich UI — <box gap={3}>, <row align=center>, <AsyncImage query="…"/>,
# <text color="secondary">…</text>. The Markdown inside them is the real content.
_WIDGET_TAGS = ("box", "row", "col", "column", "stack", "grid", "text")
_WIDGET_LINE = re.compile(r"^\s*<(/?)(?:%s)\b[^<>]*?(/?)>\s*$" % "|".join(_WIDGET_TAGS))
_WIDGET_IMAGE = re.compile(r"<(?:AsyncImage|Image)\b[^<>]*/>")
_WIDGET_INLINE = re.compile(r"<text\b[^<>]*>(.*?)</text>")
_FENCE = re.compile(r"^\s*(```|~~~)")


def strip_widgets(text):
    """Drop ChatGPT's layout tags and keep what they wrap, outside code fences.
    Tags it doesn't know are left alone: a stray tag is better than lost text."""
    if "<" not in text:
        return text
    out, depth, fence = [], 0, None
    for line in text.split("\n"):
        m = _FENCE.match(line)
        if fence:
            out.append(line)
            if m and m.group(1) == fence:
                fence = None
            continue
        if m:
            fence = m.group(1)
            out.append(line.lstrip() if depth else line)
            continue
        line = _WIDGET_INLINE.sub(r"\1", _WIDGET_IMAGE.sub("", line))
        tag = _WIDGET_LINE.match(line)
        if tag:
            closing, selfclosing = tag.group(1), tag.group(2)
            if closing:
                depth = max(0, depth - 1)
            elif not selfclosing:
                depth += 1
            continue
        if depth:
            line = line.lstrip()  # the tags' own indentation
        if not line.strip():
            if out and not out[-1].strip():
                continue
            line = ""
        out.append(line)
    return "\n".join(out).strip("\n")


def _match(query, items, key):
    """Case-insensitive: exact match, else substring match. Returns a list."""
    q = query.strip().casefold()
    exact = [i for i in items if (i.get(key) or "").strip().casefold() == q]
    if exact:
        return exact
    return [i for i in items if q in (i.get(key) or "").casefold()]


def _dedupe(items):
    seen, out = set(), []
    for i in items:
        if i["id"] not in seen:
            seen.add(i["id"])
            out.append(i)
    return out


# --------------------------------------------------------------------------
# Thread parsing
# --------------------------------------------------------------------------

def visible_messages(conv):
    """The visible branch as [(role, text, create_time)], tools and hidden
    system/context messages removed, consecutive same-role turns merged."""
    mapping = conv.get("mapping") or {}
    chain, node = [], conv.get("current_node")
    while node and node in mapping and len(chain) <= len(mapping):
        chain.append(mapping[node])
        node = mapping[node].get("parent")
    chain.reverse()

    out = []
    for n in chain:
        msg = n.get("message")
        if not msg:
            continue
        role = (msg.get("author") or {}).get("role")
        content = msg.get("content") or {}
        meta = msg.get("metadata") or {}
        if (role not in ("user", "assistant")
                or content.get("content_type") not in ("text", "multimodal_text")
                or msg.get("recipient", "all") != "all"
                or meta.get("is_visually_hidden_from_conversation")):
            continue
        parts = []
        for p in content.get("parts") or []:
            if isinstance(p, str):
                parts.append(strip_widgets(p) if role == "assistant" else p)
            elif isinstance(p, dict):
                kind = p.get("content_type", "")
                parts.append("[image]" if "image" in kind else f"[{kind or 'attachment'}]")
        for a in meta.get("attachments") or []:
            parts.append(f"[attached: {a.get('name', 'file')}]")
        text = _clean("\n\n".join(x for x in parts if x)).strip()
        if not text:
            continue
        if out and out[-1][0] == role:
            out[-1] = (role, out[-1][1] + "\n\n" + text, out[-1][2])
        else:
            out.append((role, text, msg.get("create_time")))
    return out


def last_assistant_text(conv):
    """The newest assistant message's text, from an already fetched conversation."""
    for role, text, _ in reversed(visible_messages(conv)):
        if role == "assistant":
            return text
    return ""


def last_reply_images(conv):
    """File ids of the images in the newest reply: everything after the last user message
    on the visible branch, tool messages included (image generation answers as a tool)."""
    mapping = conv.get("mapping") or {}
    chain, node = [], conv.get("current_node")
    while node and node in mapping and len(chain) <= len(mapping):
        chain.append(mapping[node])
        node = mapping[node].get("parent")
    out = []
    for n in chain:                                   # newest first
        msg = n.get("message") or {}
        if (msg.get("author") or {}).get("role") == "user":
            break
        for p in (msg.get("content") or {}).get("parts") or []:
            if isinstance(p, dict) and "image" in (p.get("content_type") or ""):
                ptr = p.get("asset_pointer") or ""
                fid = ptr.split("://", 1)[-1]
                if fid and fid not in out:
                    out.append(fid)
    out.reverse()
    return out


# --------------------------------------------------------------------------
# Library
# --------------------------------------------------------------------------

PROJECTS_TTL = 600  # seconds; the project list rarely changes


class Library:
    def __init__(self, api, cache=None):
        self.api = api
        # `cache` may outlive this Library (the worker keeps one dict), so the
        # slow paged project list (~1.2 s per 5 projects) isn't refetched per job.
        self.cache = cache if cache is not None else {}

    # ---- projects ----
    def projects(self, refresh=False):
        hit = self.cache.get("projects")
        if refresh or not hit or time.monotonic() - hit[0] > PROJECTS_TTL:
            out, cursor = [], None
            for _ in range(MAX_PAGES):
                path = "/backend-api/gizmos/snorlax/sidebar?conversations_per_gizmo=0"
                if cursor:
                    path += "&cursor=" + quote(str(cursor))
                j = self.api(path)
                for it in j.get("items") or []:
                    g = (it.get("gizmo") or {}).get("gizmo") or {}
                    if g.get("id"):
                        p = {"id": g["id"], "short_url": g.get("short_url") or g["id"],
                             "name": (g.get("display") or {}).get("name") or g["id"]}
                        p["url"] = project_url(p)
                        out.append(p)
                cursor = j.get("cursor")
                if not cursor:
                    break
            self.cache["projects"] = (time.monotonic(), out)
        return self.cache["projects"][1]

    def project_by_id(self, gid):
        if not gid:
            return None
        return next((p for p in self.projects() if p["id"] == gid), None)

    def project(self, name):
        hits = _match(name, self.projects(), "name")
        if not hits:  # maybe created since the list was cached
            hits = _match(name, self.projects(refresh=True), "name")
        if len(hits) == 1:
            return hits[0]
        raise Ambiguous("project", name, hits or self.projects())

    # ---- chat lists ----
    def _chat(self, cid, title, updated, gid=None, project=None):
        project = project or self.project_by_id(gid)
        return {"id": cid, "title": title, "updated": updated,
                "project": project, "url": chat_url(cid, project)}

    def recent(self, limit=50):
        out, offset = [], 0
        while len(out) < limit:
            n = min(100, limit - len(out))
            j = self.api(f"/backend-api/conversations?offset={offset}&limit={n}&order=updated")
            items = j.get("items") or []
            out += [self._chat(i["id"], i.get("title"), i.get("update_time"), i.get("gizmo_id"))
                    for i in items]
            offset += len(items)
            if len(items) < n or offset >= (j.get("total") or 0):
                break
        return out

    def project_chats(self, project, limit=100):
        out, cursor = [], "0"
        for _ in range(MAX_PAGES):
            j = self.api(f"/backend-api/gizmos/{project['id']}/conversations"
                         f"?cursor={quote(str(cursor))}")
            out += [self._chat(i["id"], i.get("title"), i.get("update_time"), project=project)
                    for i in j.get("items") or []]
            cursor = j.get("cursor")
            if not cursor or len(out) >= limit:
                break
        return out[:limit]

    def search(self, query):
        j = self.api("/backend-api/conversations/search?query=" + quote(query) + "&cursor=")
        return [self._chat(i["conversation_id"], i.get("title"), i.get("update_time"))
                for i in j.get("items") or [] if i.get("conversation_id")]

    # ---- finding one chat ----
    def find(self, query, project_name=None):
        """Exactly one chat whose title matches `query`, else Ambiguous."""
        if project_name:
            pool = self.project_chats(self.project(project_name), limit=500)
            hits = _match(query, pool, "title")
        else:
            hits = _match(query, self.recent(limit=200), "title")
            if len(hits) != 1:
                # Server search reaches older and project chats, but it is
                # semantic ("PONG" finds "Table Tennis"), so titles are
                # re-checked here and its other results are only suggestions.
                found = self.search(query)
                hits = _dedupe(hits + _match(query, found, "title"))
                if not hits:
                    raise Ambiguous("chat", query, found[:8])
        if len(hits) == 1:
            hit = hits[0]
            if not hit["project"]:  # search results don't say which project
                gid = self.conversation(hit["id"]).get("gizmo_id")
                hit = self._chat(hit["id"], hit["title"], hit["updated"], gid)
            return hit
        raise Ambiguous("chat", query, hits[:15])

    # ---- reading ----
    def conversation(self, cid):
        return self.api(f"/backend-api/conversation/{cid}")

    def transcript(self, cid, last=None):
        conv = self.conversation(cid)
        msgs = visible_messages(conv)
        shown = msgs[-last:] if last else msgs
        project = self.project_by_id(conv.get("gizmo_id"))
        head = [f"# {conv.get('title') or '(untitled)'}", ""]
        meta = [chat_url(cid, project)]
        if project:
            meta.append(f"project: {project['name']}")
        meta.append(f"showing {len(shown)} of {len(msgs)} messages")
        head.append(" · ".join(meta))
        # Separator lines, not Markdown headings: replies have their own
        # headings, and a `### You` would be indistinguishable from them.
        blocks = []
        for role, text, ts in shown:
            who = "You" if role == "user" else "ChatGPT"
            stamp = when(ts)
            blocks.append(f"──── {who}" + (f" · {stamp}" if stamp else "") + " ────\n\n" + text)
        return "\n".join(head) + "\n\n" + "\n\n".join(blocks)

    def reply_images(self, cid):
        return last_reply_images(self.conversation(cid))

    def last_assistant(self, cid):
        return last_assistant_text(self.conversation(cid))
