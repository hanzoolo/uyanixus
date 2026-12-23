"""The user's own projects: groups of conversations, like ChatGPT projects. No GTK.

Naming (2026-11-26): on screen these are **Projects**; the code-linked ones in projects.py
(a folder, a brief, read access) are shown as **Systems**. Internally they stay `groups` and
`projects` so the two never get mixed up. A conversation is filed in at most one group
(meta "group") and can separately be about one system (meta "project").

A group is a name, an icon and a colour (both stored by name, never as a file path or hex, so
the CSS decides how they look), and optional instructions: a Markdown file in the instructions
folder (config.PROJECT_INSTR = desk/projects/, in Obsidian uyanixus/desk/projects/), which Claude
follows as standing instructions in every conversation of the project (rules.scoped_prompt).

Registry: DATA/groups.json  {id: {name, icon, color, file, created}} (`file`: the instructions
file's name, once there are instructions; older entries' "instructions" text moves to a file). Deleting a group
doesn't touch its conversations: their "group" id just no longer resolves, so they read as unfiled.
"""
import json
import os
import time
import uuid

import rules

REGISTRY = "groups.json"

# Adwaita symbolic icons, all present on this machine (checked 2026-11-26)
ICONS = ("folder", "starred", "user-bookmarks", "accessories-text-editor", "applications-science",
         "applications-engineering", "utilities-terminal", "applications-games", "audio-x-generic",
         "camera-photo", "applications-graphics", "emoji-food", "emoji-nature", "emoji-travel",
         "emoji-activities", "emoji-objects", "x-office-calendar", "weather-clear")
COLORS = ("grey", "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink")
DEFAULT_ICON, DEFAULT_COLOR = "folder", "blue"


def icon_name(icon):
    """The GTK icon name for a stored icon (unknown → the folder)."""
    return (icon if icon in ICONS else DEFAULT_ICON) + "-symbolic"


def color_class(color):
    """The CSS class for a stored colour (unknown → grey)."""
    return "ux-gc-" + (color if color in COLORS else "grey")


class Groups:
    def __init__(self, data_dir, instr_dir=None):
        self.path = os.path.join(data_dir, REGISTRY)
        self.instr_dir = instr_dir or os.path.join(data_dir, "project-instructions")
        self.items = {}
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
            self.items = d if isinstance(d, dict) else {}
        except OSError:
            self.items = {}
        except ValueError:                             # unreadable: keep it aside, never overwrite it
            self.items = {}
            os.replace(self.path, f"{self.path}.bad-{int(time.time())}")
        self._migrate()

    def _migrate(self):
        """Instructions typed before they were files (session 32): each becomes its project's
        file (never overwriting one), and the JSON keeps only the file name."""
        changed = False
        for gid, g in self.items.items():
            if "instructions" not in g:
                continue
            text = (g.pop("instructions") or "").strip()
            changed = True
            if text and not g.get("file"):
                name = rules.free_name(self.instr_dir, g.get("name") or gid)
                if rules.write_body(os.path.join(self.instr_dir, name), text, g.get("name") or gid):
                    g["file"] = name
                else:
                    g["instructions"] = text            # couldn't write: keep it, try next start
        if changed:
            self.save()
    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.items, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    @staticmethod
    def _clean(name=None, icon=None, color=None):
        out = {}
        if name is not None:
            out["name"] = " ".join(name.split())[:60]
        if icon is not None:
            out["icon"] = icon if icon in ICONS else DEFAULT_ICON
        if color is not None:
            out["color"] = color if color in COLORS else "grey"
        return out

    def add(self, name, icon=DEFAULT_ICON, color=DEFAULT_COLOR, instructions=""):
        """A new project; returns its id, or None for an empty name."""
        f = self._clean(name, icon, color)
        if not f["name"]:
            return None
        gid = "g-" + uuid.uuid4().hex[:8]
        while gid in self.items:
            gid = "g-" + uuid.uuid4().hex[:8]
        self.items[gid] = {**f, "created": time.time()}
        self._set_instructions(gid, instructions)
        self.save()
        return gid

    def update(self, gid, instructions=None, **fields):
        """Change name / icon / color / instructions. False if unknown or the name is empty.
        A new name takes the instructions file along when that name is free."""
        g = self.items.get(gid)
        f = self._clean(**fields)
        if g is None or ("name" in f and not f["name"]):
            return False
        if "name" in f and f["name"] != g.get("name") and g.get("file"):
            old = os.path.join(self.instr_dir, g["file"])
            new_name = rules.free_name(self.instr_dir, f["name"])
            if os.path.exists(old) and rules.slug(f["name"]) != rules.slug(g.get("name", "")):
                try:
                    os.rename(old, os.path.join(self.instr_dir, new_name))
                    g["file"] = new_name
                except OSError:
                    pass                               # keeps the old file name; still linked
        g.update(f)
        if instructions is not None:
            self._set_instructions(gid, instructions)
        self.save()
        return True

    # instructions ------------------------------------------------------------------

    def instructions_path(self, gid):
        """The project's instructions file (None while it has none)."""
        g = self.items.get(gid) or {}
        return os.path.join(self.instr_dir, g["file"]) if g.get("file") else None

    def instructions(self, gid) -> str:
        p = self.instructions_path(gid)
        return rules.read_body(p) if p else ""

    def ensure_file(self, gid):
        """The instructions file, created from the template if it doesn't exist (Open in Obsidian)."""
        g = self.items.get(gid)
        if g is None:
            return None
        p = self.instructions_path(gid)
        if p is None or not os.path.exists(p):
            name = g.get("file") or rules.free_name(self.instr_dir, g.get("name") or gid)
            p = os.path.join(self.instr_dir, name)
            if not rules.write_body(p, "", g.get("name") or gid):
                return None
            if g.get("file") != name:
                g["file"] = name
                self.save()
        return p

    def _set_instructions(self, gid, text):
        """Write the instructions to the project's file (made on the first non-empty text)."""
        g = self.items.get(gid)
        text = (text or "").strip()
        if g is None or (not text and not g.get("file")):
            return
        name = g.get("file") or rules.free_name(self.instr_dir, g.get("name") or gid)
        if rules.write_body(os.path.join(self.instr_dir, name), text, g.get("name") or gid):
            g["file"] = name

    def remove(self, gid):
        """Forget the project. Its conversations stay where they are, unfiled; its instructions
        file stays too (Settings lists it as not linked)."""
        if self.items.pop(gid, None) is not None:
            self.save()

    def get(self, gid):
        return self.items.get(gid) if gid else None

    def ordered(self):
        """[(id, entry)] by name."""
        return sorted(self.items.items(), key=lambda kv: kv[1].get("name", "").lower())
