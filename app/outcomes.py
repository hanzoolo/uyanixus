"""Outcomes: what each conversation ended in, readable without opening it (2026-11-26).

The window's Outcomes page shows one card per conversation that has a note or a state, with the
note's ## Conclusion (a Discussion) or ## Summary (a plan) as its excerpt. This module is the
logic only (no GTK): the state → colour group mapping shared by the list rows and the cards, the
note excerpt, the "talked on since the summary" check and the page's filters. Since 2026-12-13 also
the card's About / Outcome lines (## Summary, ## Conclusion) and paste_brief(): the text Copy brief
puts on the clipboard, a concluded note's ## Brief to paste or one assembled from older notes.

It reads meta.json (already loaded by Store.list) and the note files, never events.jsonl: a long
conversation's record is megabytes, its note a few kB.

Colour groups (four, by meaning; the glyph keeps them apart without colour too):
  talking   grey   …   no state yet, or a note saved but not concluded
  decided   amber  ◇   Planning, Ready to build
  building  blue   ⚒   Building · step N, Waiting for you · N/M, Paused · N/M
  done      green  ✓   Concluded, Applied (↗ for Built elsewhere)
Research conversations (Knowledge Hub): Brief ready / Plan ready = decided; Planning… /
Researching… = building; Pack ready = done; Research failed / stopped = talking.
"""
import os
import re

GROUPS = {"talking": ("ux-gc-grey", "…"), "decided": ("ux-gc-yellow", "◇"),
          "building": ("ux-gc-blue", "⚒"), "done": ("ux-gc-green", "✓")}

# the state's first word decides (the counters after it don't): build_state() in uyanixus.py
_PREFIX = (("Concluded", "done"), ("Applied", "done"), ("Built elsewhere", "done"),
           ("Planning", "decided"), ("Ready", "decided"),
           ("Building", "building"), ("Waiting", "building"), ("Paused", "building"),
           ("Pack ready", "done"), ("Brief ready", "decided"), ("Plan ready", "decided"),
           ("Researching", "building"))

FILTERS = (("all", "All"), ("concluded", "Concluded"), ("built", "Built"),
           ("tobuild", "To build"), ("research", "Research"), ("open", "Not finished"))

IDLE_DAYS = 3            # a conversation with no state this long untouched counts as Not finished


def state_group(build_state):
    """(group, colour class, glyph) for a list row's / card's state text; None → talking."""
    s = str(build_state or "")
    group = next((g for p, g in _PREFIX if s.lower().startswith(p.lower())), "talking")
    css, glyph = GROUPS[group]
    if s.lower().startswith("built elsewhere"):
        glyph = "↗"
    return group, css, glyph


def split_frontmatter(text):
    """A note's YAML frontmatter as [(key, value)] (list items joined), and the body."""
    if not text.startswith("---\n"):
        return [], text
    end = text.find("\n---", 4)
    if end < 0:
        return [], text
    meta = []
    for line in text[4:end].splitlines():
        if line.lstrip().startswith("- ") and meta:
            k, v = meta[-1]
            meta[-1] = (k, (v + ", " if v else "") + line.strip()[2:])
        elif ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            meta.append((k.strip(), v.split("#", 1)[0].strip()))
    return meta, text[end + 4:].lstrip("\n")


def _sections(body):
    """{heading (lower case): text} for every ## section, and the text before the first one."""
    out, cur, buf, lead = {}, None, [], []
    for line in body.splitlines():
        m = re.match(r"##\s+(.+?)\s*$", line)
        if m:
            if cur is not None:
                out.setdefault(cur, "\n".join(buf).strip())
            cur, buf = m.group(1).lower(), []
        elif cur is None:
            lead.append(line)
        else:
            buf.append(line)
    if cur is not None:
        out.setdefault(cur, "\n".join(buf).strip())
    return out, "\n".join(lead)


_cache = {}              # path → (mtime, excerpt): the page rebuilds on every open

BRIEF = "Brief to paste"   # the note section Conclude writes for use outside UYANIXUS (desk/CLAUDE.md)


def note_excerpt(path):
    """What a note says, for a card: {status, date, models, folder, heading, text}, or None if the
    note can't be read. text = ## Conclusion, else ## Summary, else the first paragraph."""
    try:
        mtime = os.path.getmtime(path)
    except (OSError, TypeError):
        return None
    hit = _cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return None
    meta, body = split_frontmatter(text)
    fm = dict(meta)
    secs, lead = _sections(body)
    heading, excerpt = None, ""
    for h in ("conclusion", "summary"):
        if secs.get(h):
            heading, excerpt = h.capitalize(), secs[h]
            break
    if not excerpt:                                  # no sections: the first real paragraph
        for para in re.split(r"\n\s*\n", lead if lead.strip() else body):
            p = para.strip()
            if p and not p.startswith("#"):
                excerpt = p
                break
    models = [m.strip() for m in fm.get("models", "").strip("[]").split(",") if m.strip()]
    out = {"status": fm.get("status", ""), "date": fm.get("date", ""), "models": models,
           "folder": fm.get("folder", ""), "heading": heading, "text": excerpt,
           "summary": secs.get("summary", ""), "conclusion": secs.get("conclusion", ""),
           "brief": secs.get(BRIEF.lower(), "")}
    _cache[path] = (mtime, out)
    return out


def _unlink(text):
    """Obsidian links as plain words: [[a/b|Shown]] → Shown, [[a/b]] → b (the reader has no vault)."""
    text = re.sub(r"!?\[\[[^\]|]*\|([^\]]+)\]\]", r"\1", text)
    return re.sub(r"!?\[\[(?:[^\]]*/)?([^\]/]+?)(?:#[^\]]*)?\]\]", r"\1", text)


def _empty(text):
    """A section that says nothing: blank, or only 'None' / 'None yet' / 'None explicitly …'."""
    t = re.sub(r"^\s*[-*]\s*", "", (text or "").strip())
    return not t or bool(re.match(r"none\b", t, re.I)) and "\n" not in t


def paste_brief(path):
    """The text to copy for use outside UYANIXUS: {"text", "assembled"}, or None (no note).

    A note concluded since 2026-12-13 has its own ## Brief to paste (written by Claude). An
    older one gets a brief put together from its Summary, Conclusion, Decisions, Handoff and
    Open questions (assembled=True): no Claude call, and the note isn't touched."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, TypeError):
        return None
    meta, body = split_frontmatter(text)
    secs, lead = _sections(body)
    if secs.get(BRIEF.lower()):
        return {"text": _unlink(secs[BRIEF.lower()]).strip(), "assembled": False}
    topic = dict(meta).get("topic") or next(
        (ln.lstrip("# ").strip() for ln in lead.splitlines() if ln.startswith("# ")), "")
    parts = [f"I'd like your help with this: **{topic}**." if topic else
             "I'd like your help with the idea below."]
    for label, key in (("Summary", "summary"),
                       ("What we worked out", "conclusion" if secs.get("conclusion") else "plan"),
                       ("Decisions", "decisions"), ("Details", "handoff"),
                       ("Open questions", "open questions")):
        if not _empty(secs.get(key)):
            parts.append(f"**{label}:**\n{secs[key].strip()}")
    if len(parts) == 1:                              # a note with none of those: its body
        parts.append(body.strip())
    return {"text": _unlink("\n\n".join(parts)).strip(), "assembled": True}


def is_stale(meta):
    """True when you talked on (in the discussion) after the note was written. Conversations from
    before these fields existed have no summary_at: never stale (no false alarm)."""
    s, u = meta.get("summary_at"), meta.get("last_user")
    return bool(s and u and u > s)


def entries(convs, now, idle_days=IDLE_DAYS):
    """One entry per conversation worth a card, newest first: it has a note or a state, or it
    has neither and has been left alone for `idle_days` (Not finished)."""
    out = []
    for c in convs:
        m = c.meta
        bs, note = m.get("build_state"), m.get("note")
        idle = now - (m.get("updated") or 0) > idle_days * 86400
        if not bs and not note and not (idle and m.get("session_id")):
            continue                                 # being talked about now: the list has it
        group, css, glyph = state_group(bs)
        out.append({"conv": c, "state": bs or ("Note saved" if note else "Not finished"),
                    "group": group, "css": css, "glyph": glyph, "research": m.get("kind") == "research",
                    "note": note, "excerpt": note_excerpt(note) if note else None,
                    "stale": is_stale(m), "updated": m.get("updated") or 0})
    out.sort(key=lambda e: e["updated"], reverse=True)
    return out


def matches(entry, flt, query=""):
    """Does `entry` belong under filter `flt` (FILTERS) and contain `query` (title or excerpt)?"""
    s = str(entry["state"]).lower()
    ok = {"all": True,
          "concluded": s.startswith("concluded"),
          "built": s.startswith(("applied", "built elsewhere")),
          "tobuild": entry["group"] in ("decided", "building") and not entry.get("research"),
          "research": bool(entry.get("research")),
          "open": entry["group"] == "talking"}.get(flt, True)
    if ok and query:
        q = query.lower()
        ex = entry["excerpt"] or {}
        ok = q in (entry["conv"].title or "").lower() or any(
            q in (ex.get(k) or "").lower() for k in ("text", "summary"))
    return ok
