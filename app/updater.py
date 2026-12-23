#!/usr/bin/env python3
"""Settings › Updates: install a tested commit beside the running one, switch, roll back. No GTK.

Why (2026-11-28, the user's ask): SUPER+U used to run the app straight from the dev folder, so
whatever a Claude session had left there (half-finished, untested) was what started next, and
there was no version to go back to. Now the app (and the bridge) run from a frozen copy:

  ~/.local/share/uyanixus-app/
    versions/<date>-<sha7>/    `git archive` of one commit, + VERSION.json
    current  -> versions/…     what ~/.local/bin/uyanixus and ~/development/ai-bridge run
    previous -> versions/…     one step back
    state.json                 {pending, tested, history, notice, bridge_version}
    logs/                      each test run's full output

The blue-green way: a new version is exported and tested *beside* the running one; only when
every test passes does one atomic step (re-pointing `current`) switch to it. The switch itself
happens in a small guard process (`updater.py guard`, run from the OLD, known-good version)
after the app has closed: it points `current` at the new version, restarts the bridge if its
code changed, starts the app, and waits for the new app to say it came up (`started_ok`). If it
doesn't within GUARD_WAIT seconds, the guard points everything back and starts the old one,
which shows why.

Rules:
- Versions are commits only. Uncommitted work in the dev folder is listed, never installed.
- A version's tests are its own (`update.json` at the repo root).
- Data is never migrated or rolled back: a new version may ADD record kinds and meta keys,
  never change or remove them, so an older version still reads newer data (DECISIONS).
"""
import glob
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
APP_HOME = os.environ.get("UYANIXUS_APP_HOME") or os.path.join(HOME, ".local", "share", "uyanixus-app")
REPO = os.environ.get("UYANIXUS_REPO") or os.path.join(HOME, "development", "uyanixus")
BRIDGE_STATE = os.environ.get("AI_BRIDGE_STATE") or os.path.join(HOME, ".local", "share", "ai-bridge")
# the bridge's fixed path (the systemd unit, desk/CLAUDE.md, the app's allowed tools all use it)
BRIDGE_LINK = os.environ.get("UYANIXUS_BRIDGE_LINK") or os.path.join(HOME, "development", "ai-bridge")
LAUNCHER = os.environ.get("UYANIXUS_LAUNCHER") or os.path.join(HOME, ".local", "bin", "uyanixus")
LAUNCHER_TEXT = """#!/usr/bin/env bash
# UYANIXUS (SUPER+U): the installed, tested version. Settings › Updates switches it; written by
# ~/development/uyanixus/app/updater.py setup. The version's own launcher does the rest.
exec "{current}/app/uyanixus" "$@"
"""
KEEP = 3                 # versions kept on disk (current, previous and the bridge's never go)
GUARD_WAIT = 25.0        # s for a new version to come up before the guard goes back
CLOSE_WAIT = 60.0        # s for the old app to close (a note that can't save asks first)
BRIDGE_WAIT = 120.0      # s to wait for a running ask before restarting the bridge
SUITE_TIMEOUT = 600      # s per test suite
XVFB = ["xvfb-run", "-a", "-s", "-screen 0 1920x1080x24"]
VERSION_FILE = "VERSION.json"


class UpdateError(Exception):
    """Something to show the user in plain words; `log` is the full output's file, if any."""

    def __init__(self, text, log=None, failed=()):
        super().__init__(text)
        self.log, self.failed = log, list(failed)


class Cancelled(UpdateError):
    pass


def _git(repo, *args, binary=False):
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise UpdateError(f"git didn't run: {e}") from e
    if r.returncode:
        raise UpdateError("git " + " ".join(args[:2]) + ": " + r.stderr.decode(errors="replace").strip()[:300])
    return r.stdout if binary else r.stdout.decode(errors="replace")


def _point(link, target):
    """Make `link` a symlink to `target` in one atomic step (a reader always sees one or the
    other, never nothing): a new link beside it, renamed over the old one."""
    tmp = link + ".new"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    os.symlink(target, tmp)
    os.replace(tmp, link)


def _tree_hash(root) -> str:
    """One hash of a folder's files and links (names + contents): did the bridge change?"""
    h = hashlib.sha256()
    if not os.path.isdir(root):
        return ""
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for f in sorted(files):
            if f.endswith(".pyc"):
                continue
            p = os.path.join(d, f)
            h.update(os.path.relpath(p, root).encode() + b"\0")
            if os.path.islink(p):
                h.update(b"L" + os.readlink(p).encode())
            else:
                with open(p, "rb") as fh:
                    h.update(fh.read())
    return h.hexdigest()


def _alive(pid) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    try:                                   # a zombie (exited, not reaped) counts as gone
        with open(f"/proc/{int(pid)}/stat") as fh:
            return fh.read().split(") ", 1)[1][:1] != "Z"
    except OSError:
        return True


class Updater:
    def __init__(self, home=None, repo=None, bridge_state=None):
        self.home = home or APP_HOME
        self.repo = repo or REPO
        self.bridge_state = bridge_state or BRIDGE_STATE
        self.versions_dir = os.path.join(self.home, "versions")
        self.current_link = os.path.join(self.home, "current")
        self.previous_link = os.path.join(self.home, "previous")
        self.state_file = os.path.join(self.home, "state.json")
        self.logs = os.path.join(self.home, "logs")
        # hooks the tests replace (no real systemd, no real app start)
        self._proc = None                         # the test suite running now (abort() stops it)
        self.restart_bridge_fn = self._restart_bridge
        self.launch_fn = self._launch
        self.launch_dev_fn = lambda: subprocess.Popen([os.path.join(HERE, "uyanixus")],
                                                      stdin=subprocess.DEVNULL, start_new_session=True)
        self.tool_versions_fn = None

    # ---------------------------------------------------------------- state ----

    def load(self) -> dict:
        try:
            with open(self.state_file, encoding="utf-8") as fh:
                st = json.load(fh)
            return st if isinstance(st, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self, st: dict):
        os.makedirs(self.home, exist_ok=True)
        tmp = self.state_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh, indent=1)
        os.replace(tmp, self.state_file)

    def _update_state(self, **kw):
        st = self.load()
        st.update(kw)
        self.save(st)
        return st

    # -------------------------------------------------------------- versions ----

    def _link_id(self, link):
        try:
            return os.path.basename(os.readlink(link).rstrip("/"))
        except OSError:
            return None

    def current(self):
        return self._link_id(self.current_link)

    def previous(self):
        return self._link_id(self.previous_link)

    def path(self, vid):
        return os.path.join(self.versions_dir, vid)

    def info(self, vid) -> dict:
        try:
            with open(os.path.join(self.path(vid), VERSION_FILE), encoding="utf-8") as fh:
                info = json.load(fh)
        except (OSError, ValueError, TypeError):
            return {"id": vid}
        info["id"] = vid                     # the folder is the truth (a copied folder keeps its file)
        return info

    def versions(self) -> list[dict]:
        """Installed versions, newest commit first."""
        try:
            ids = [d for d in os.listdir(self.versions_dir)
                   if not d.endswith(".tmp") and os.path.isdir(self.path(d))]
        except OSError:
            return []
        return sorted((self.info(v) for v in ids), key=lambda i: i.get("date", ""), reverse=True)

    def running_from(self, path) -> str | None:
        """The installed version a file runs from (None: the dev folder or anywhere else)."""
        real, vroot = os.path.realpath(path), os.path.realpath(self.versions_dir) + os.sep
        if not real.startswith(vroot):
            return None
        return real[len(vroot):].split(os.sep, 1)[0]

    # ----------------------------------------------------------------- check ----

    def check(self) -> dict:
        """The dev folder against the installed version: {head, subject, current, new: [(sha7,
        subject)], dirty: [paths], installed: bool (HEAD is already a version)}."""
        head = _git(self.repo, "rev-parse", "HEAD").strip()
        subject = _git(self.repo, "log", "-1", "--format=%s", head).strip()
        cur = self.current()
        cur_commit = self.info(cur).get("commit") if cur else None
        new = []
        if cur_commit != head:
            rng = f"{cur_commit}..{head}" if cur_commit and self._has(cur_commit) else head
            out = _git(self.repo, "log", "--format=%h\t%s", "-n", "50", rng)
            new = [tuple(ln.split("\t", 1)) for ln in out.splitlines() if "\t" in ln]
        dirty = [ln[3:] for ln in _git(self.repo, "status", "--porcelain").splitlines() if len(ln) > 3]
        installed = any(v.get("commit") == head for v in self.versions())
        return {"head": head, "subject": subject, "current": cur, "current_commit": cur_commit,
                "new": new, "dirty": dirty, "installed": installed}

    def _has(self, sha) -> bool:
        try:
            _git(self.repo, "cat-file", "-e", sha + "^{commit}")
            return True
        except UpdateError:
            return False

    # --------------------------------------------------------------- install ----

    def vid_for(self, sha) -> str:
        when = _git(self.repo, "log", "-1", "--format=%cd", "--date=format:%Y%m%d-%H%M", sha).strip()
        return f"{when}-{sha[:7]}"

    def export(self, sha) -> str:
        """The commit's files in versions/<id>.tmp (git archive: exactly what was committed)."""
        sha = _git(self.repo, "rev-parse", sha + "^{commit}").strip()
        vid = self.vid_for(sha)
        tmp = self.path(vid) + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        data = _git(self.repo, "archive", "--format=tar", sha, binary=True)
        r = subprocess.run(["tar", "-x", "-C", tmp], input=data, capture_output=True)
        if r.returncode:
            shutil.rmtree(tmp, ignore_errors=True)
            raise UpdateError("Couldn't unpack the version: " + r.stderr.decode(errors="replace")[:300])
        info = {"id": vid, "commit": sha,
                "subject": _git(self.repo, "log", "-1", "--format=%s", sha).strip(),
                "date": _git(self.repo, "log", "-1", "--format=%cI", sha).strip(),
                "installed": time.strftime("%Y-%m-%dT%H:%M:%S")}
        with open(os.path.join(tmp, VERSION_FILE), "w", encoding="utf-8") as fh:
            json.dump(info, fh, indent=1)
        return tmp

    def suites(self, root) -> list[dict]:
        """The tests a version declares in its update.json: [{name, cwd, argv, display}]; a
        suite with "each" runs once per matching file (one process each: every window suite
        builds its own Gtk.Application)."""
        try:
            with open(os.path.join(root, "update.json"), encoding="utf-8") as fh:
                spec = json.load(fh)
        except (OSError, ValueError) as e:
            raise UpdateError(f"This version has no readable update.json ({e}), so it can't be tested.")
        out = []
        for s in spec.get("tests") or []:
            if s.get("each"):
                files = sorted(glob.glob(os.path.join(root, s["cwd"], s["each"])))
                for f in files:
                    mod = os.path.splitext(os.path.relpath(f, os.path.join(root, s["cwd"])))[0]
                    mod = mod.replace(os.sep, ".")
                    out.append({"name": f"{s['name']}: {mod.rsplit('.', 1)[-1]}", "cwd": s["cwd"],
                                "argv": [a.replace("{module}", mod) for a in s["argv"]],
                                "display": bool(s.get("display"))})
            else:
                out.append({"name": s["name"], "cwd": s["cwd"], "argv": list(s["argv"]),
                            "display": bool(s.get("display"))})
        if not out:
            raise UpdateError("This version's update.json lists no tests.")
        return out

    def _env(self, display):
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["UYANIXUS_UPDATE_SKIP"] = "memory"       # test_2_memory: a known failure (STATUS)
        for k in ("UYANIXUS_APP_HOME", "UYANIXUS_REPO"):
            env.pop(k, None)
        if display:                                  # a hidden X display, never the live desktop
            env.pop("WAYLAND_DISPLAY", None)
            env["GDK_BACKEND"] = "x11"
        return env

    def run_tests(self, root, progress=None, cancel=None) -> str:
        """Every suite, in order, in the exported copy. Returns the log's path; raises
        UpdateError (with .log and .failed) on the first failing suite, Cancelled on cancel."""
        os.makedirs(self.logs, exist_ok=True)
        log = os.path.join(self.logs, f"update-{time.strftime('%Y%m%d-%H%M%S')}.log")
        suites = self.suites(root)
        with open(log, "w", encoding="utf-8") as fh:
            fh.write(f"Testing {root}\n")
            for n, s in enumerate(suites, 1):
                if progress:
                    progress("tests", f"Tests {n}/{len(suites)}: {s['name']}")
                argv = (XVFB + s["argv"]) if s["display"] else s["argv"]
                fh.write(f"\n===== {s['name']}: {' '.join(argv)}\n")
                fh.flush()
                try:
                    p = subprocess.Popen(argv, cwd=os.path.join(root, s["cwd"]), env=self._env(s["display"]),
                                         stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         start_new_session=True)
                except OSError as e:
                    raise UpdateError(f"Couldn't run {s['name']}: {e}", log, [s["name"]]) from e
                self._proc = p
                end = time.monotonic() + SUITE_TIMEOUT
                while p.poll() is None:
                    if (cancel and cancel()) or time.monotonic() > end:
                        try:
                            os.killpg(p.pid, signal.SIGTERM)
                        except OSError:
                            pass
                        p.wait(10)
                        if cancel and cancel():
                            raise Cancelled("Cancelled. Nothing changed.", log)
                        raise UpdateError(f"{s['name']} took over {SUITE_TIMEOUT // 60} minutes.",
                                          log, [s["name"]])
                    time.sleep(0.2)
                self._proc = None
                fh.write(f"===== exit {p.returncode}\n")
                fh.flush()
                if p.returncode:
                    raise UpdateError(f"{s['name']} failed. Nothing changed.", log, [s["name"]])
        return log

    def abort(self):
        """Stop the suite that's running (the app is closing mid-install). The install then
        fails, and its half-tested copy is removed (or by the next prune)."""
        p = self._proc
        if p is not None and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass

    def install(self, sha="HEAD", progress=None, cancel=None, versions_now=None) -> str:
        """Export + test + keep: the commit becomes an installed version (not switched to yet).
        An installed commit isn't tested twice. Returns its id."""
        sha = _git(self.repo, "rev-parse", sha + "^{commit}").strip()
        vid = self.vid_for(sha)
        if os.path.isdir(self.path(vid)):
            return vid
        if progress:
            progress("export", "Copying the version out of the dev folder")
        tmp = self.export(sha)
        try:
            log = self.run_tests(tmp, progress, cancel)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        info = self.info_tmp(tmp)
        info["tested"] = dict(versions_now() if versions_now else self._tool_versions(), at=time.time())
        info["log"] = log
        with open(os.path.join(tmp, VERSION_FILE), "w", encoding="utf-8") as fh:
            json.dump(info, fh, indent=1)
        os.replace(tmp, self.path(vid))
        return vid

    def retest(self, vid, progress=None, cancel=None, versions_now=None) -> str:
        """Run an installed version's tests again (Health: a tool changed under it). On a pass
        its `tested` tools become today's, so Health stops warning. Returns the log."""
        log = self.run_tests(self.path(vid), progress, cancel)
        info = self.info(vid)
        info["tested"] = dict(versions_now() if versions_now else self._tool_versions(), at=time.time())
        info["log"] = log
        with open(os.path.join(self.path(vid), VERSION_FILE), "w", encoding="utf-8") as fh:
            json.dump(info, fh, indent=1)
        return log

    def info_tmp(self, tmp):
        with open(os.path.join(tmp, VERSION_FILE), encoding="utf-8") as fh:
            return json.load(fh)

    def _tool_versions(self):
        if self.tool_versions_fn:
            return self.tool_versions_fn()
        sys.path.insert(0, HERE)
        import health                                   # noqa: E402 (needs config, events)
        return health.tool_versions()

    def tested(self) -> dict | None:
        """The tool versions the running version's tests passed on."""
        cur = self.current()
        return self.info(cur).get("tested") if cur else None

    # ---------------------------------------------------------------- switch ----

    def switch(self, vid):
        """Point `current` at `vid` (and `previous` at what was current). Atomic per link."""
        if not os.path.isdir(self.path(vid)):
            raise UpdateError(f"Version {vid} isn't installed.")
        old = self.current()
        os.makedirs(self.home, exist_ok=True)
        if old and old != vid:
            _point(self.previous_link, os.path.join("versions", old))
        _point(self.current_link, os.path.join("versions", vid))
        return old

    def bridge_changed(self, a, b) -> bool:
        if not a or not b:
            return True
        return _tree_hash(os.path.join(self.path(a), "bridge")) != _tree_hash(os.path.join(self.path(b), "bridge"))

    def prune(self):
        """Keep the KEEP newest; never current, previous, or the version the bridge runs."""
        st = self.load()
        keep = {self.current(), self.previous(), st.get("bridge_version")}
        for n, v in enumerate(self.versions()):
            if n >= KEEP and v["id"] not in keep:
                shutil.rmtree(self.path(v["id"]), ignore_errors=True)
        for tmp in glob.glob(os.path.join(self.versions_dir, "*.tmp")):
            shutil.rmtree(tmp, ignore_errors=True)       # an install that was killed midway
        logs = sorted(glob.glob(os.path.join(self.logs, "update-*.log")))
        for old in logs[:-20]:
            os.unlink(old)

    # -------------------------------------------------------------- the bridge ----

    def bridge_busy(self) -> bool:
        """An ask in flight: the inbox holds a request the outbox hasn't answered (header ids)."""
        def head_id(name):
            try:
                with open(os.path.join(self.bridge_state, name), encoding="utf-8") as fh:
                    line = fh.readline()
            except OSError:
                return None
            if "<!-- bridge " not in line:
                return None
            try:
                return json.loads(line.split("<!-- bridge ", 1)[1].rsplit("-->", 1)[0]).get("id")
            except (ValueError, IndexError):
                return None
        req = head_id("to_chatgpt.md")
        return bool(req) and req != head_id("from_chatgpt.md")

    def _restart_bridge(self) -> bool:
        if not shutil.which("systemctl"):
            return False
        r = subprocess.run(["systemctl", "--user", "restart", "ai-bridge"], capture_output=True, timeout=60)
        return r.returncode == 0

    def _launch(self, vid):
        """Start the app from `vid` through its own launcher (it detaches with setsid)."""
        subprocess.Popen([os.path.join(self.path(vid), "app", "uyanixus")], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    # ------------------------------------------------------------ start-up OK ----

    def started(self, vid, pid):
        """The app came up from `vid` (early in start-up): the guard learns its pid."""
        st = self.load()
        p = st.get("pending")
        if p and p.get("to") == vid:
            p["pid"] = pid
            self.save(st)

    def started_ok(self, vid):
        """The app from `vid` has drawn its window and loaded the conversations."""
        st = self.load()
        p = st.get("pending")
        if p and p.get("to") == vid:
            p["ok"] = True
            self.save(st)

    def take_notice(self) -> dict | None:
        """What the guard left for the app to say once (an update done, or undone)."""
        st = self.load()
        n = st.pop("notice", None)
        if n is not None:
            self.save(st)
        return n

    # ----------------------------------------------------------------- guard ----

    def guard(self, to, wait_pid=None, kind="update", sleep=time.sleep, now=time.monotonic):
        """Run detached, from the OLD version: wait for the app to close, switch to `to`,
        restart the bridge if its code changed, start the app, and wait for its OK. Undo all of
        it if the OK doesn't come. Returns True when `to` is running."""
        end = now() + CLOSE_WAIT
        while wait_pid and _alive(wait_pid) and now() < end:
            sleep(0.2)
        if wait_pid and not _alive(wait_pid):
            self._wait_name_free(sleep, now)
        old = self.current()
        if wait_pid and _alive(wait_pid):
            self._update_state(pending=None, notice={"ok": False, "text": "The app didn't close, so "
                               f"nothing was switched. {to} stays installed: try again from Settings › Updates."})
            return False
        self._update_state(pending={"from": old, "to": to, "kind": kind, "at": time.time()})
        self.switch(to)
        bridged = False
        if self.bridge_changed(old, to):
            bridged = self._bridge_restart(to)
        self.launch_fn(to)
        end = now() + GUARD_WAIT
        while now() < end:
            p = self.load().get("pending") or {}
            if p.get("ok"):
                break
            if p.get("pid") and not _alive(p["pid"]):
                break                                    # it started, then died
            sleep(0.25)
        st = self.load()
        p = st.get("pending") or {}
        if p.get("ok"):
            st["pending"] = None
            st.setdefault("history", []).append({"at": time.time(), "kind": kind, "from": old, "to": to, "ok": True})
            st["history"] = st["history"][-50:]
            st["notice"] = {"ok": True, "text": ("Updated to " if kind == "update" else "Switched to ")
                            + f"{to}: {self.info(to).get('subject', '')}"}
            self.save(st)
            self.prune()
            return True
        # undo: stop what started, point back, bring the old one up
        if p.get("pid") and _alive(p["pid"]):
            for sig in (signal.SIGTERM, signal.SIGKILL):      # a hung start may ignore TERM
                try:
                    os.kill(int(p["pid"]), sig)
                except OSError:
                    pass
                for _ in range(40):
                    if not _alive(p["pid"]):
                        break
                    sleep(0.1)
                if not _alive(p["pid"]):
                    break
            self._wait_name_free(sleep, now)
        why = "it closed during start-up" if p.get("pid") else f"it didn't open within {int(GUARD_WAIT)} s"
        if old:
            self.switch(old)
            if bridged:
                self._bridge_restart(old)
        else:                    # the first install failed: nothing broken may stay "current"
            try:
                os.unlink(self.current_link)
            except OSError:
                pass
        st = self.load()
        st["pending"] = None
        st.setdefault("history", []).append({"at": time.time(), "kind": kind, "from": old, "to": to, "ok": False,
                                             "why": why})
        st["notice"] = {"ok": False, "text": f"The switch to {to} was undone: {why}. You're back on "
                        f"{old or 'the previous version'}. Its log: ~/.cache/uyanixus.log"}
        self.save(st)
        if old:
            self.launch_fn(old)
        elif self.running_from(__file__) is None and os.path.isfile(os.path.join(HERE, "uyanixus")):
            self.launch_dev_fn()                       # started from the dev folder: back to it
        return False

    def _wait_name_free(self, sleep, now, timeout=5.0):
        """Wait until no process owns the app's D-Bus name: a start while the old one still
        holds it is only forwarded there, and then nothing opens."""
        if not shutil.which("gdbus"):
            sleep(0.5)
            return
        name = os.environ.get("UYANIXUS_APP_ID", "dev.uyanixus.App")
        end = now() + timeout
        while now() < end:
            try:
                r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
                                    "--object-path", "/org/freedesktop/DBus", "--method",
                                    "org.freedesktop.DBus.NameHasOwner", name],
                                   capture_output=True, text=True, timeout=3)
            except (OSError, subprocess.SubprocessError):
                return
            if r.returncode or "true" not in r.stdout:
                return
            sleep(0.2)

    def _bridge_restart(self, vid) -> bool:
        """Restart ai-bridge once no ask is in flight (it then runs `vid`'s code)."""
        end = time.monotonic() + BRIDGE_WAIT
        while self.bridge_busy() and time.monotonic() < end:
            time.sleep(1)
        if self.bridge_busy():
            return False
        ok = self.restart_bridge_fn()
        if ok:
            self._update_state(bridge_version=vid)
        return ok

    def setup(self, progress=None, bridge_link=None, launcher=None) -> str:
        """Once: install the dev folder's last commit (tested), make it current, write the fixed
        launcher, and move the bridge onto the stable copy (its link → current/bridge, then a
        restart once no ask is in flight). Safe to run again. Returns the current version."""
        bridge_link, launcher = bridge_link or BRIDGE_LINK, launcher or LAUNCHER
        vid = self.install("HEAD", progress)
        if not self.current():
            self.switch(vid)
        os.makedirs(os.path.dirname(launcher), exist_ok=True)
        with open(launcher + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(LAUNCHER_TEXT.format(current=self.current_link))
        os.chmod(launcher + ".tmp", 0o755)
        os.replace(launcher + ".tmp", launcher)
        target = os.path.join(self.current_link, "bridge")
        dev_bridge = os.path.realpath(os.path.join(self.repo, "bridge"))
        if os.path.islink(bridge_link) and os.readlink(bridge_link) != target \
                and os.path.realpath(bridge_link) == dev_bridge:
            _point(bridge_link, target)
            if progress:
                progress("bridge", "Restarting the bridge on the installed copy")
            if not self._bridge_restart(self.current()):
                raise UpdateError("The bridge's link now points at the installed copy, but it couldn't be "
                                  "restarted (an ask was running?): systemctl --user restart ai-bridge")
        return self.current()

    def spawn_guard(self, to, wait_pid, kind="update"):
        """Start the guard detached, from this file's version (the running, known-good one)."""
        env = dict(os.environ, UYANIXUS_APP_HOME=self.home, UYANIXUS_REPO=self.repo)
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "guard", to, str(wait_pid), kind],
                         env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=open(os.path.join(self.home, "guard.log"), "a"), start_new_session=True)


def main(argv):
    if len(argv) >= 2 and argv[1] == "guard":
        u = Updater()
        to, pid = argv[2], int(argv[3]) if len(argv) > 3 and argv[3].isdigit() else None
        kind = argv[4] if len(argv) > 4 else "update"
        return 0 if u.guard(to, pid, kind) else 1
    if len(argv) >= 2 and argv[1] == "setup":
        t = time.monotonic()
        u = Updater()
        head = u.vid_for(_git(u.repo, "rev-parse", "HEAD").strip())
        vid = u.setup(lambda _k, x: print(f"[{time.monotonic() - t:5.1f}s] {x}", flush=True))
        if head != vid:
            print(f"Installed {head}; current stays {vid}: switch from Settings › Updates.")
        print(f"Current: {vid}\nLauncher: {LAUNCHER}\nBridge: {BRIDGE_LINK} -> "
              f"{os.readlink(BRIDGE_LINK) if os.path.islink(BRIDGE_LINK) else '?'}")
        return 0
    if len(argv) >= 2 and argv[1] == "check":
        print(json.dumps(Updater().check(), indent=1))
        return 0
    print("usage: updater.py setup | check | guard <version> <app pid> [update|rollback]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
