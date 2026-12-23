"""Build copies: where Build mode works, apart from the live project. No GTK.

A build lives in DATA/builds/<conversation-id>/:
  work/<name>/   a copy of each project folder (no .git, backups/, caches), with its
                 siblings symlinked next to it so relative imports still resolve
                 (the dashboard imports ../controlpanel);
  work/.git      a private history: a "base" commit, then one commit per finished step;
  base.json      {live path: sha256} of the copied files — the merge base for Accept;
  before/        the live files Accept replaced (Undo accept puts them back);
  accepted.json  what Accept wrote, so Undo only restores files nobody changed since.

Why not a git worktree/branch of the project's repo (2026-11-19): ~/.config had 58
uncommitted changes from parallel sessions and its files are the running tools, so a branch
there would build on stale code and get in their way; UYANIXUS's repo had no commit at all.
Accept never commits: that stays the user's call.
"""
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import time

import config

ROOT = os.path.join(config.DATA, "builds")
SKIP = ("backups", "__pycache__", "node_modules", ".git", "*.pyc", "*.lock")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return None


def lines(text):
    """Lines for difflib, each ending in a newline (a last line without one would be glued
    onto the next diff line)."""
    return [ln if ln.endswith("\n") else ln + "\n" for ln in (text or "").splitlines(True)]


def _git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "UYANIXUS build", "GIT_AUTHOR_EMAIL": "build@uyanixus.local",
           "GIT_COMMITTER_NAME": "UYANIXUS build", "GIT_COMMITTER_EMAIL": "build@uyanixus.local"}
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=30, env=env)


class Build:
    def __init__(self, bid, folders=None):
        self.id = bid
        self.dir = os.path.join(ROOT, bid)
        self.work = os.path.join(self.dir, "work")
        meta = self._load("meta.json") or {}
        self.folders = folders if folders is not None else meta.get("folders", [])

    # --------------------------------------------------------------- files ----

    def _load(self, name):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def _save(self, name, data):
        os.makedirs(self.dir, exist_ok=True)
        tmp = os.path.join(self.dir, name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
        os.replace(tmp, os.path.join(self.dir, name))

    def exists(self):
        return os.path.isdir(self.work)

    def copy_of(self, live_folder):
        return os.path.join(self.work, os.path.basename(live_folder.rstrip(os.sep)))

    def live_of(self, copy_path):
        """The live path a file in the copy stands for (None if outside the copied folders)."""
        for f in self.folders:
            c = self.copy_of(f)
            if copy_path == c or copy_path.startswith(c + os.sep):
                return os.path.join(f, os.path.relpath(copy_path, c))
        return None

    @property
    def copies(self):
        """The copied folders (what Build mode may change). Everything else in work/ is a link
        to a live folder (a sibling), for imports only."""
        return [self.copy_of(f) for f in self.folders]

    def in_copy(self, path):
        """Is `path` really inside a copied folder? Links are followed: work/controlpanel is
        the live ~/.config/controlpanel, so a path through it is NOT in the copy."""
        p = os.path.realpath(os.path.abspath(os.path.expanduser(path or "")))
        return any(p == os.path.realpath(c) or p.startswith(os.path.realpath(c) + os.sep)
                   for c in self.copies)

    # --------------------------------------------------------------- start ----

    def create(self):
        """Copy the live folders (as they are now, uncommitted changes included). On an error
        the half-made copy is removed and the error raised."""
        if self.exists():
            return self
        try:
            return self._create()
        except Exception:
            if os.path.isdir(self.dir):
                self.discard()
            raise

    def _create(self):
        os.makedirs(self.work)
        base = {}
        names = {os.path.basename(f.rstrip(os.sep)) for f in self.folders}
        for f in self.folders:
            dst = self.copy_of(f)
            if os.path.isdir(f):
                shutil.copytree(f, dst, symlinks=True, ignore=shutil.ignore_patterns(*SKIP))
                for dirpath, _dirs, files in os.walk(dst):
                    for name in files:
                        cp = os.path.join(dirpath, name)
                        if os.path.isfile(cp) and not os.path.islink(cp):
                            base[self.live_of(cp)] = _sha(cp)
                parent = os.path.dirname(f.rstrip(os.sep))
                for sib in sorted(os.listdir(parent)):          # ../controlpanel etc., read through
                    sp = os.path.join(parent, sib)
                    if sib not in names and os.path.isdir(sp) and not sib.startswith("."):
                        try:
                            os.symlink(sp, os.path.join(self.work, sib))
                        except FileExistsError:
                            pass
            else:
                os.makedirs(dst)                                   # a planned project: starts empty
        self._save("base.json", base)
        self._save("meta.json", {"folders": self.folders, "created": time.time()})
        with open(os.path.join(self.work, ".gitignore"), "w") as fh:
            # the symlinked siblings are the live folders: never part of the build
            fh.write("\n".join(f"/{s}" for s in sorted(os.listdir(self.work))
                               if os.path.islink(os.path.join(self.work, s))) + "\n__pycache__/\n")
        _git(self.work, "init", "-q")
        _git(self.work, "add", "-A")
        _git(self.work, "commit", "-qm", "base: the live project when the build started", "--allow-empty")
        return self

    def commit_step(self, message):
        _git(self.work, "add", "-A")
        r = _git(self.work, "commit", "-qm", message)
        return r.returncode == 0

    # ------------------------------------------------------------- changes ----

    def changes(self):
        """[{live, copy, status: new|changed|deleted, before, after}] against the base."""
        base = self._load("base.json") or {}
        out, seen = [], set()
        for f in self.folders:
            c = self.copy_of(f)
            for dirpath, dirs, files in os.walk(c):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
                for name in files:
                    cp = os.path.join(dirpath, name)
                    if os.path.islink(cp) or name.endswith(".pyc"):
                        continue
                    live = self.live_of(cp)
                    seen.add(live)
                    if live not in base:
                        out.append({"live": live, "copy": cp, "status": "new"})
                    elif _sha(cp) != base[live]:
                        out.append({"live": live, "copy": cp, "status": "changed"})
        for live in base:
            if live not in seen:
                out.append({"live": live, "copy": None, "status": "deleted"})
        out.sort(key=lambda c: c["live"])
        return out

    def diff(self, change):
        """A unified diff of one change: the live file at the start → the build's version."""
        folder = self._folder_of(change["live"])
        rel = os.path.relpath(os.path.join(self.copy_of(folder), os.path.relpath(change["live"], folder)),
                              self.work)
        old = self._base_text(rel) if change["status"] != "new" else ""
        new = _text(change["copy"]) if change["copy"] else ""
        if old is None or new is None:
            return "(binary file)"
        name = os.path.basename(change["live"])
        return "".join(difflib.unified_diff(lines(old), lines(new),
                                            fromfile="live/" + name, tofile="build/" + name))

    def _folder_of(self, live):
        return next(f for f in self.folders if live == f or live.startswith(f + os.sep))

    def _base_text(self, rel):
        first = _git(self.work, "rev-list", "--max-parents=0", "HEAD").stdout.split()
        if not first:
            return ""
        r = _git(self.work, "show", f"{first[-1]}:{rel}")
        return r.stdout if r.returncode == 0 else ""

    # -------------------------------------------------------------- accept ----

    def accept(self, backup_dir=None):
        """Put the build's changes into the live folders, file by file. Returns
        {applied: [...], merged: [...], conflicts: [...], backup: dir}. Never commits."""
        base = self._load("base.json") or {}
        stamp = time.strftime("%Y%m%d-%H%M%S")
        before = os.path.join(self.dir, "before", stamp)
        res = {"applied": [], "merged": [], "conflicts": [], "backup": before, "written": {}}
        self._accept_res = res                          # _write_live saves it after every file
        for ch in self.changes():
            live, status = ch["live"], ch["status"]
            live_now = _sha(live) if os.path.isfile(live) else None
            if status == "new" and live_now is None:
                self._write_live(live, ch["copy"], None, before, backup_dir, res, "applied")
                continue
            unchanged = live_now == base.get(live)
            if status == "deleted":
                if unchanged:
                    self._backup(live, before, backup_dir)
                    os.remove(live)
                    res["applied"].append(live)
                    res["written"][live] = None
                    self._save_accepted(res)
                else:
                    res["conflicts"].append(live)
                continue
            if unchanged:
                self._write_live(live, ch["copy"], None, before, backup_dir, res, "applied")
                continue
            # the live file changed since the build started (another session): 3-way merge
            rel = os.path.relpath(ch["copy"], self.work)
            merged = self._merge(live, self._base_text(rel) if status != "new" else "", ch["copy"])
            if merged is None:
                res["conflicts"].append(live)
            else:
                self._write_live(live, None, merged, before, backup_dir, res, "merged")
        self._save_accepted(res)
        return res

    def _save_accepted(self, res):
        self._save("accepted.json", {"at": time.time(), "backup": res["backup"], "written": res["written"]})

    def _backup(self, live, before, backup_dir):
        if not os.path.isfile(live):
            return
        for root in filter(None, (before, backup_dir)):
            dst = os.path.join(root, live.lstrip(os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(live, dst)

    def _write_live(self, live, src, text, before, backup_dir, res, key):
        self._backup(live, before, backup_dir)
        os.makedirs(os.path.dirname(live), exist_ok=True)
        if src is not None:
            shutil.copy2(src, live)
        else:
            with open(live, "w", encoding="utf-8") as fh:
                fh.write(text)
        res[key].append(live)
        res["written"][live] = _sha(live)
        self._save_accepted(res)

    def _merge(self, live, base_text, copy):
        """git merge-file live base copy → the merged text, or None on a conflict."""
        tmp = os.path.join(self.dir, "merge")
        os.makedirs(tmp, exist_ok=True)
        paths = []
        for name, content in (("live", _text(live)), ("base", base_text), ("build", _text(copy))):
            if content is None:
                return None
            p = os.path.join(tmp, name)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(content)
            paths.append(p)
        r = subprocess.run(["git", "merge-file", "-p", *paths], capture_output=True, text=True, timeout=30)
        return r.stdout if r.returncode == 0 else None

    def undo_accept(self):
        """Put back what Accept replaced, where nobody changed the file since. → (restored, skipped)."""
        acc = self._load("accepted.json")
        if not acc:
            return [], []
        restored, skipped = [], []
        for live, wrote in acc["written"].items():
            now = _sha(live) if os.path.isfile(live) else None
            if now != wrote:
                skipped.append(live)
                continue
            saved = os.path.join(acc["backup"], live.lstrip(os.sep))
            if os.path.isfile(saved):
                shutil.copy2(saved, live)
            elif os.path.isfile(live):
                os.remove(live)                    # it was new: Undo removes it
            restored.append(live)
        os.replace(os.path.join(self.dir, "accepted.json"), os.path.join(self.dir, f"undone-{int(time.time())}.json"))
        return restored, skipped

    def discard(self):
        """Delete this build's own folder (and nothing else)."""
        d = os.path.realpath(self.dir)
        if not d.startswith(os.path.realpath(ROOT) + os.sep) or os.path.basename(d) != self.id:
            raise ValueError(f"refusing to delete {d}")
        shutil.rmtree(d)
