"""Projects: existing systems (or planned ones) that conversations attach to. No GTK.

A project is a name, its code folder(s), the docs that describe it, and a **brief** in the
vault (`discussions/projects/<slug>.md`): the short, living overview every conversation in
the project starts from, and that Claude cuts a context pack from for each model. The user's
second use case, 2026-11-19: improve the systems Claude already built without re-explaining
them, and without the concept getting lost between the AIs.

Registry: DATA/projects.json  {slug: {name, folders, docs, created, brief_commit, brief_at}}.
"""
import json
import os
import re
import subprocess
import time

import config

HOME = config.HOME
DOTFILES = os.path.join(config.VAULT, "arch-linux", "dotfiles")
BRIEFS = os.path.join(config.NOTES, "projects")
REGISTRY = "projects.json"


def _d(name):
    return os.path.join(DOTFILES, name)


# One per system doc, folder filled in. DEFAULTS are added on first run (the user's pick).
SUGGESTED = {
    "dashboard": {"name": "Dashboard", "folders": [os.path.join(HOME, ".config", "taskbar")],
                  "docs": [_d("dashboard.md"), _d("notegraph.md"), _d("tasks.md"), _d("pomodoro.md")]},
    "controlpanel": {"name": "Control panel + Looks",
                     "folders": [os.path.join(HOME, ".config", "controlpanel")],
                     "docs": [_d("controlpanel.md"), _d("themes.md"), _d("applications.md"),
                              _d("gtk4-styling.md")]},
    "waybar": {"name": "Waybar + panels",
               "folders": [os.path.join(HOME, ".config", "waybar"), os.path.join(HOME, ".config", "hypr", "panels")],
               "docs": [_d("waybar.md"), _d("panels.md")]},
    "uyanixus": {"name": "UYANIXUS", "folders": [os.path.join(HOME, "development", "uyanixus")],
                 "docs": [os.path.join(config.DOCS, "STATUS.md"), os.path.join(config.DOCS, "ARCHITECTURE.md")]},
    "mako": {"name": "Notifications (mako)", "folders": [os.path.join(HOME, ".config", "mako")],
             "docs": [_d("mako.md")]},
    "hyprland": {"name": "Hyprland", "folders": [os.path.join(HOME, ".config", "hypr")],
                 "docs": [_d("hypr.md")]},
}
DEFAULTS = ("dashboard", "controlpanel", "waybar", "uyanixus")


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s[:40] or "project"


def brief_path(slug):
    return os.path.join(BRIEFS, f"{slug}.md")


class Projects:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, REGISTRY)
        self.items = {}
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
            self.items = d if isinstance(d, dict) else {}
            fresh = False
        except FileNotFoundError:
            fresh = True
        except (OSError, ValueError):
            fresh = False                              # unreadable: don't overwrite it with defaults
        if fresh:
            for slug in DEFAULTS:
                self.add(SUGGESTED[slug]["name"], SUGGESTED[slug]["folders"], SUGGESTED[slug]["docs"],
                         slug=slug, save=False)
            self.save()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.items, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def add(self, name, folders, docs=(), slug=None, save=True):
        """Register a project; returns its slug. A second project on the same folder isn't
        added: the existing one is returned."""
        folders = [os.path.abspath(os.path.expanduser(f)) for f in folders if f]
        same = self.by_folder(folders[0]) if folders else None
        if same:
            return same
        base = slug or slugify(name)
        slug, n = base, 2
        while slug in self.items:
            slug, n = f"{base}-{n}", n + 1
        self.items[slug] = {"name": name.strip() or slug, "folders": folders,
                            "docs": [os.path.abspath(os.path.expanduser(d)) for d in docs if d],
                            "created": time.time(), "brief_commit": None, "brief_at": None}
        if save:
            self.save()
        return slug

    def remove(self, slug):
        """Forget the project (its brief note stays in the vault)."""
        if self.items.pop(slug, None) is not None:
            self.save()

    def get(self, slug):
        return self.items.get(slug) if slug else None

    def by_folder(self, folder):
        folder = os.path.abspath(os.path.expanduser(folder))
        return next((s for s, p in self.items.items() if folder in p.get("folders", [])), None)

    def suggestions(self):
        """Suggested projects not added yet whose folder exists: [(slug, entry)]."""
        return [(s, e) for s, e in SUGGESTED.items()
                if s not in self.items and not self.by_folder(e["folders"][0])
                and os.path.isdir(e["folders"][0])]

    def allow_bash(self, slug, prefix):
        """Build mode: the user allowed commands starting with `prefix` for this project."""
        p = self.items.get(slug)
        if p is None or not prefix:
            return
        if prefix not in p.setdefault("allowed_bash", []):
            p["allowed_bash"].append(prefix)
            self.save()

    def brief_written(self, slug):
        """Claude wrote or edited the brief: remember which code it describes."""
        p = self.items.get(slug)
        if p is None:
            return
        p["brief_commit"] = head(p["folders"][0]) if p.get("folders") else None
        p["brief_at"] = time.time()
        self.save()


def _git(folder, *args):
    try:
        r = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def head(folder):
    """The commit a folder's repo is at, or None (no git, or no commit yet)."""
    return _git(folder, "rev-parse", "HEAD") if os.path.isdir(folder) else None


def changes_since(project):
    """Commits and files under the project's folders since its brief: {commits, files}, or
    None when there's nothing to compare (no brief commit, no git)."""
    since = project.get("brief_commit")
    if not since:
        return None
    commits, files = 0, []
    for folder in project.get("folders", []):
        top = _git(folder, "rev-parse", "--show-toplevel")
        if not top:
            continue
        n = _git(folder, "rev-list", "--count", f"{since}..HEAD", "--", folder)
        if n is None:
            return None                                # the brief commit isn't in this repo
        commits += int(n or 0)
        out = _git(folder, "diff", "--name-only", f"{since}..HEAD", "--", folder) or ""
        files += [os.path.join(top, f) for f in out.splitlines() if f]
    return {"commits": commits, "files": files}


def context_block(slug, project, changes):
    """The note prepended to the first message of a project conversation (and after the code
    moved past the brief): where the brief is, what to read, what changed."""
    tilde = lambda p: p.replace(HOME, "~")  # noqa: E731
    bp = brief_path(slug)
    brief = tilde(bp) if os.path.exists(bp) else f"none yet ({tilde(bp)}): write it first"
    lines = [f"[Project: {project['name']}. Brief: {brief}.",
             "Folders: " + ", ".join(tilde(f) for f in project.get("folders", [])) + ".",
             "Docs: " + (", ".join(tilde(d) for d in project.get("docs", [])) or "none") + "."]
    if changes and changes["commits"]:
        shown = ", ".join(tilde(f) for f in changes["files"][:12])
        more = f" (+{len(changes['files']) - 12} more)" if len(changes["files"]) > 12 else ""
        lines.append(f"Since the brief: {changes['commits']} commit(s), files: {shown}{more}. "
                     "Offer to refresh the brief.")
    return " ".join(lines) + "]"
