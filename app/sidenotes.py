"""Side notes: the user's own notes beside the sidebar. No GTK. Claude never gets them.

Two kinds (2026-11-26, the user's picks):
  pages   side-notes/<Name>.md        the same everywhere; the file name is the page's name
  chats   side-notes/chats/<cid>.md   one per conversation ("This chat"), frontmatter
                                      `conversation: <title>` so it reads well in Obsidian

The root is in the Obsidian vault (uyanixus/side-notes/, a real folder beside the repo's
symlinks, so never committed) and Obsidian may edit the same files. So nothing here overwrites
a newer disk copy: write() takes the mtime the text was loaded at, and if the file changed since,
ours goes to a sibling "<Name> (UYANIXUS <time>).md" and the caller reloads theirs.

Deleting moves the file to DATA/trash/notes-<time>/ (as conversations are trashed); nothing
here removes a file. UYANIXUS_SIDENOTES overrides the root; with UYANIXUS_DATA set (a sandbox)
the root is inside it, so tests and renders can't write to the vault.
"""
import os
import re
import shutil
import time

import config

# A sandboxed run (UYANIXUS_DATA set: tests, renders) never reaches the vault: its notes live in
# the sandbox unless UYANIXUS_SIDENOTES names a folder.
ROOT = (os.environ.get("UYANIXUS_SIDENOTES")
        or (os.path.join(os.environ["UYANIXUS_DATA"], "side-notes") if os.environ.get("UYANIXUS_DATA")
            else os.path.join(config.VAULT, "uyanixus", "side-notes")))
CHATS = "chats"
NAME_MAX = 60
_BAD = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')     # not in a file name, nor in an Obsidian link


def root():
    return ROOT


def clean_name(name):
    """A page name that's safe as a file name: no separators or link syntax, no leading dot."""
    n = " ".join(_BAD.sub(" ", name or "").split()).lstrip(". ")[:NAME_MAX].strip()
    return n


def page_path(name):
    return os.path.join(ROOT, name + ".md")


def chat_path(cid):
    return os.path.join(ROOT, CHATS, f"{cid}.md")


def _inside(path):
    real = os.path.realpath(path)
    top = os.path.realpath(ROOT)
    return real == top or real.startswith(top + os.sep)


def list_pages():
    """[(name, path, mtime)], newest first. Only .md files directly in the root."""
    try:
        names = os.listdir(ROOT)
    except OSError:
        return []
    out = []
    for f in names:
        p = os.path.join(ROOT, f)
        if f.endswith(".md") and not f.startswith(".") and os.path.isfile(p):
            out.append((f[:-3], p, os.path.getmtime(p)))
    return sorted(out, key=lambda t: -t[2])


def read(path):
    """(text, mtime); ("", None) when it doesn't exist yet."""
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read(), os.path.getmtime(path)
    except FileNotFoundError:
        return "", None


def _atomic(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = os.path.join(os.path.dirname(path), "." + os.path.basename(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return os.path.getmtime(path)


def write(path, text, expect_mtime, copy_name=None):
    """Save `text` if the file is still as it was loaded (mtime `expect_mtime`; None: it didn't
    exist). Returns (mtime, None) when saved, or (None, copy_path) when the file changed on disk:
    then ours went to a sibling copy and the caller should load theirs. `copy_name` puts that copy
    among the pages instead, as "<copy_name> (UYANIXUS <time>)" (a chat note's copy would sit in
    chats/ under a name that is no conversation, where the app never shows it)."""
    if not _inside(path):
        raise ValueError("outside the side-notes folder: " + path)
    now = os.path.getmtime(path) if os.path.exists(path) else None
    if now is not None and now != expect_mtime:
        base = page_path(clean_name(copy_name) or "Chat note")[:-3] if copy_name is not None else path[:-3]
        copy = f"{base} (UYANIXUS {time.strftime('%Y-%m-%d %H%M%S')}).md"
        _atomic(copy, text)
        return None, copy
    return _atomic(path, text), None


def new_page(name="Untitled"):
    """Make an empty page; returns its path. A taken name gets " 2", " 3" …"""
    base = clean_name(name) or "Untitled"
    n, cand = 2, base
    while os.path.exists(page_path(cand)):
        cand = f"{base} {n}"
        n += 1
    _atomic(page_path(cand), "")
    return page_path(cand)


def rename_page(path, name):
    """Rename a page (its file). Returns the new path, or None if refused (empty or taken)."""
    name = clean_name(name)
    new = page_path(name) if name else None
    if not new or not _inside(path) or not os.path.isfile(path):
        return None
    if new == path:
        return path
    if os.path.exists(new):
        return None
    os.replace(path, new)
    return new


def trash(path, data_dir):
    """Move a note into DATA/trash/notes-<time>/ (never deleted). Returns where it went."""
    if not _inside(path) or not os.path.isfile(path):
        return None
    dest = os.path.join(data_dir, "trash", f"notes-{int(time.time() * 1000)}")
    os.makedirs(dest)
    to = os.path.join(dest, os.path.basename(path))
    shutil.move(path, to)
    return to


def trash_chat(cid, dest_dir):
    """A conversation went to the trash (dest_dir): its chat note goes along, as side-note.md."""
    p = chat_path(cid)
    if dest_dir and os.path.isfile(p):
        shutil.move(p, os.path.join(dest_dir, "side-note.md"))


FRONT = re.compile(r"\A---\n(.*?)\n---\n?", re.S)


def chat_body(text):
    """A chat note without its frontmatter (the panel shows the body only)."""
    return FRONT.sub("", text, count=1)


def chat_front(text):
    """The frontmatter's inner lines of a chat note ("" when it has none)."""
    m = FRONT.match(text)
    return m.group(1) if m else ""


def chat_text(title, body, front=""):
    """What a chat note's file holds: the frontmatter, then the body. `front` is what the file
    had (chat_front): keys the user added in Obsidian (tags, aliases…) stay, `conversation:` is
    set to `title`."""
    t = (title or "").replace("\n", " ").replace('"', "'")
    line = f'conversation: "{t}"'
    lines = (front or "").split("\n") if front else []
    at = next((i for i, ln in enumerate(lines) if ln.startswith("conversation:")), None)
    if at is None:
        lines.insert(0, line)
    else:
        lines[at] = line
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def search(q, limit=40):
    """[(kind, path, cid|None, snippet)] whose text contains `q` (any case). kind: page | chat.
    A page also matches by its name."""
    q = (q or "").strip().lower()
    if not q:
        return []
    out = []
    for kind, folder in (("page", ROOT), ("chat", os.path.join(ROOT, CHATS))):
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for f in names:
            p = os.path.join(folder, f)
            if not f.endswith(".md") or f.startswith(".") or not os.path.isfile(p):
                continue
            text, _m = read(p)
            body = chat_body(text) if kind == "chat" else text
            low = body.lower()
            i = low.find(q)
            if i < 0 and not (kind == "page" and q in f[:-3].lower()):
                continue
            snippet = " ".join(body[max(0, i - 30): i + len(q) + 50].split()) if i >= 0 else ""
            out.append((kind, p, f[:-3] if kind == "chat" else None, snippet))
            if len(out) >= limit:
                return out
    return out
