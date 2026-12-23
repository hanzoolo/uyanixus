"""Settings › Updates (updater.py): offline, against a throwaway git repo and a temp APP_HOME.
Never the real ~/.local/share/uyanixus-app, the dev repo, systemd or the app."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import updater  # noqa: E402

REAL_HOME = os.path.join(os.path.expanduser("~"), ".local", "share", "uyanixus-app")


def sh(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


class Clock:
    """A fake monotonic clock that moves only when the guard sleeps."""

    def __init__(self):
        self.t = 0.0
        self.on_sleep = None

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s
        if self.on_sleep:
            self.on_sleep()


class UpdaterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="uyanixus-upd-")
        self.repo = os.path.join(self.tmp, "repo")
        self.home = os.path.join(self.tmp, "app-home")
        self.bstate = os.path.join(self.tmp, "bridge-state")
        os.makedirs(os.path.join(self.repo, "app"))
        os.makedirs(os.path.join(self.repo, "bridge"))
        os.makedirs(self.bstate)
        sh(self.repo, "init", "-q", "-b", "main")
        sh(self.repo, "config", "user.email", "t@example.invalid")
        sh(self.repo, "config", "user.name", "Test")
        self.write("app/uyanixus", "#!/bin/sh\n")
        self.write("bridge/bridge.py", "print('v1')\n")
        self.set_tests("0")
        self.commit("first")
        self.u = updater.Updater(home=self.home, repo=self.repo, bridge_state=self.bstate)
        self.assertNotEqual(os.path.realpath(self.u.home), os.path.realpath(REAL_HOME))
        self.u.tool_versions_fn = lambda: {"claude": "2.1.332", "python": "3.14.0", "gtk": "4.22.5",
                                           "pygobject": "3.54.0"}
        self.restarts, self.launched = [], []
        self.u.restart_bridge_fn = lambda: self.restarts.append(self.u.current()) or True
        self.u.launch_fn = self.launched.append
        self.u.launch_dev_fn = lambda: self.launched.append("dev")      # never the real dev app

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, text):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(text)

    def set_tests(self, code, extra=None):
        spec = {"tests": [{"name": "Quick", "cwd": "app",
                           "argv": [sys.executable, "-c", f"import sys; sys.exit({code})"]}] + (extra or [])}
        self.write("update.json", json.dumps(spec))

    def commit(self, msg):
        # one commit a minute apart: versions sort (and are named) by commit time
        self.n = getattr(self, "n", 0) + 1
        when = f"2026-11-28T{10 + self.n // 60:02d}:{self.n % 60:02d}:00+08:00"
        sh(self.repo, "add", "-A")
        env = dict(os.environ, GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", msg], check=True,
                       capture_output=True, env=env)
        return subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip()

    def install_switch(self, sha="HEAD"):
        vid = self.u.install(sha)
        self.u.switch(vid)
        return vid

    # ------------------------------------------------------------------------------------

    def test_check_lists_new_commits_and_uncommitted_files(self):
        c = self.u.check()
        self.assertIsNone(c["current"])
        self.assertEqual([s for _h, s in c["new"]], ["first"])
        self.assertFalse(c["installed"])
        self.install_switch()
        self.write("bridge/bridge.py", "print('v2')\n")
        self.commit("second")
        self.write("app/half.py", "x = (\n")                   # unfinished, uncommitted
        c = self.u.check()
        self.assertEqual([s for _h, s in c["new"]], ["second"])
        self.assertEqual(c["dirty"], ["app/half.py"])

    def test_install_exports_only_the_commit_and_records_the_tools(self):
        self.write("app/untracked.py", "nope\n")
        vid = self.u.install()
        root = self.u.path(vid)
        self.assertTrue(os.path.isfile(os.path.join(root, "app", "uyanixus")))
        self.assertFalse(os.path.exists(os.path.join(root, "app", "untracked.py")))
        info = self.u.info(vid)
        self.assertEqual(info["subject"], "first")
        self.assertEqual(info["tested"]["claude"], "2.1.332")
        self.assertTrue(os.path.isfile(info["log"]))
        self.assertIsNone(self.u.current())                     # installed, not switched to
        self.assertEqual(self.u.install(), vid)                  # the same commit isn't tested twice

    def test_failing_tests_change_nothing(self):
        first = self.install_switch()
        self.set_tests("1")
        self.commit("broken")
        with self.assertRaises(updater.UpdateError) as cm:
            self.u.install()
        self.assertEqual(cm.exception.failed, ["Quick"])
        with open(cm.exception.log) as fh:
            self.assertIn("exit 1", fh.read())
        self.assertEqual(self.u.current(), first)
        self.assertEqual([v["id"] for v in self.u.versions()], [first])
        self.assertFalse([d for d in os.listdir(self.u.versions_dir) if d.endswith(".tmp")])

    def test_cancel_stops_the_running_suite(self):
        self.set_tests("0", [{"name": "Slow", "cwd": "app", "argv": [sys.executable, "-c", "import time; time.sleep(30)"]}])
        self.commit("slow")
        seen = []
        with self.assertRaises(updater.Cancelled):
            self.u.install(progress=lambda _k, t: seen.append(t), cancel=lambda: any("Slow" in t for t in seen))
        self.assertEqual(self.u.versions(), [])

    def test_each_suite_runs_per_file(self):
        self.write("app/tests/test_window.py", "")
        self.write("app/tests/test_window_keys.py", "")
        self.write("update.json", json.dumps({"tests": [{"name": "Window", "cwd": "app", "display": True,
                                                          "each": "tests/test_window*.py",
                                                          "argv": ["python3", "-m", "unittest", "{module}"]}]}))
        self.commit("window")
        tmp = self.u.export("HEAD")
        s = self.u.suites(tmp)
        self.assertEqual([x["argv"][-1] for x in s], ["tests.test_window", "tests.test_window_keys"])
        self.assertTrue(all(x["display"] for x in s))
        env = self.u._env(True)
        self.assertNotIn("WAYLAND_DISPLAY", env)
        self.assertEqual((env["GDK_BACKEND"], env["UYANIXUS_UPDATE_SKIP"]), ("x11", "memory"))

    def test_switch_is_atomic_and_keeps_previous(self):
        a = self.install_switch()
        self.write("app/new.py", "x = 1\n")
        self.commit("second")
        b = self.u.install()
        self.assertEqual(self.u.switch(b), a)
        self.assertEqual((self.u.current(), self.u.previous()), (b, a))
        self.assertTrue(os.path.islink(self.u.current_link))
        self.assertFalse(os.path.exists(self.u.current_link + ".new"))
        self.assertEqual(self.u.running_from(os.path.join(self.u.current_link, "app", "new.py")), b)
        self.assertIsNone(self.u.running_from(os.path.join(self.repo, "app", "new.py")))

    def _second(self, bridge=False):
        a = self.install_switch()
        self.write("bridge/bridge.py" if bridge else "app/new.py", "print('v2')\n")
        self.commit("second")
        return a, self.u.install()

    def test_guard_switches_when_the_new_app_says_ok(self):
        a, b = self._second()
        clock = Clock()

        def comes_up(vid):
            self.launched.append(vid)
            self.u.started(vid, os.getpid())
            self.u.started_ok(vid)
        self.u.launch_fn = comes_up
        self.assertTrue(self.u.guard(b, None, sleep=clock.sleep, now=clock.now))
        self.assertEqual((self.u.current(), self.u.previous()), (b, a))
        self.assertEqual(self.launched, [b])
        self.assertEqual(self.restarts, [])                     # the bridge didn't change
        st = self.u.load()
        self.assertIsNone(st["pending"])
        self.assertTrue(st["history"][-1]["ok"])
        n = self.u.take_notice()
        self.assertTrue(n["ok"])
        self.assertIn("second", n["text"])
        self.assertIsNone(self.u.take_notice())                # said once

    def test_guard_goes_back_when_no_ok_comes(self):
        a, b = self._second(bridge=True)
        clock = Clock()
        self.assertFalse(self.u.guard(b, None, sleep=clock.sleep, now=clock.now))
        self.assertEqual(self.u.current(), a)
        self.assertEqual(self.launched, [b, a])
        self.assertEqual(self.restarts, [b, a])                 # the bridge went forward and back
        st = self.u.load()
        self.assertIsNone(st["pending"])
        self.assertFalse(st["history"][-1]["ok"])
        self.assertIn("undone", self.u.take_notice()["text"])
        self.assertTrue(os.path.isdir(self.u.path(b)))          # kept: it passed its tests

    def test_guard_goes_back_when_the_new_app_dies(self):
        a, b = self._second()
        clock = Clock()
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.u.launch_fn = lambda vid: (self.launched.append(vid), vid == b and self.u.started(vid, dead.pid))
        self.assertFalse(self.u.guard(b, None, sleep=clock.sleep, now=clock.now))
        self.assertLess(clock.t, updater.GUARD_WAIT)            # didn't wait the full time
        self.assertEqual(self.u.current(), a)
        self.assertIn("closed during start-up", self.u.take_notice()["text"])

    def test_guard_waits_for_the_old_app_and_gives_up_if_it_stays(self):
        a, b = self._second()
        clock = Clock()
        stays = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertFalse(self.u.guard(b, stays.pid, sleep=clock.sleep, now=clock.now))
        finally:
            stays.kill()
            stays.wait()
        self.assertEqual(self.u.current(), a)                   # nothing switched
        self.assertEqual(self.launched, [])
        self.assertIn("didn't close", self.u.take_notice()["text"])

    def test_a_failed_first_install_leaves_nothing_current(self):
        vid = self.u.install()
        clock = Clock()
        self.assertFalse(self.u.guard(vid, None, sleep=clock.sleep, now=clock.now))
        self.assertIsNone(self.u.current())                     # no broken "current" for SUPER+U
        self.assertEqual(self.launched, [vid, "dev"])           # back to the dev copy it came from
        self.assertTrue(os.path.isdir(self.u.path(vid)))

    def test_abort_stops_the_running_suite(self):
        import threading
        self.set_tests("0", [{"name": "Slow", "cwd": "app", "argv": [sys.executable, "-c", "import time; time.sleep(30)"]}])
        self.commit("slow")
        seen, out = [], {}

        def run():
            try:
                self.u.install(progress=lambda _k, t: seen.append(t))
            except updater.UpdateError as e:
                out["err"] = e
        th = threading.Thread(target=run)
        th.start()
        for _ in range(100):
            if any("Slow" in t for t in seen) and self.u._proc is not None:
                break
            import time
            time.sleep(0.05)
        self.u.abort()
        th.join(15)
        self.assertFalse(th.is_alive())
        self.assertIn("Slow failed", str(out["err"]))
        self.assertEqual(self.u.versions(), [])

    def test_bridge_busy_reads_only_the_header_ids(self):
        self.assertFalse(self.u.bridge_busy())

        def put(name, mid):
            with open(os.path.join(self.bstate, name), "w") as fh:
                fh.write(f'<!-- bridge {{"id": "{mid}", "provider": "gemini"}} -->\nprivate text\n')
        put("to_chatgpt.md", "abc")
        self.assertTrue(self.u.bridge_busy())                   # asked, not answered
        put("from_chatgpt.md", "abc")
        self.assertFalse(self.u.bridge_busy())

    def test_prune_keeps_current_previous_and_the_bridges(self):
        ids = []
        for n in range(6):
            self.write("app/n.py", f"n = {n}\n")
            self.commit(f"c{n}")
            ids.append(self.u.install())
        self.u.switch(ids[1])
        self.u.switch(ids[0])                                    # current = oldest, previous = 2nd
        self.u._update_state(bridge_version=ids[2])
        self.u.prune()
        self.assertEqual({v["id"] for v in self.u.versions()}, set(ids))   # 3 newest + the 3 in use
        self.u._update_state(bridge_version=None)
        self.u.prune()
        self.assertEqual({v["id"] for v in self.u.versions()}, {ids[5], ids[4], ids[3], ids[0], ids[1]})

    def test_setup_installs_writes_the_launcher_and_moves_the_bridge(self):
        link = os.path.join(self.tmp, "ai-bridge")
        os.symlink(os.path.join(self.repo, "bridge"), link)      # as on the machine today
        launcher = os.path.join(self.tmp, "bin", "uyanixus")
        vid = self.u.setup(bridge_link=link, launcher=launcher)
        self.assertEqual(self.u.current(), vid)
        self.assertEqual(os.readlink(link), os.path.join(self.u.current_link, "bridge"))
        self.assertTrue(os.path.isfile(os.path.join(link, "bridge.py")))  # resolves through current
        self.assertEqual(self.restarts, [vid])
        self.assertEqual(self.u.load()["bridge_version"], vid)
        with open(launcher) as fh:
            self.assertIn(self.u.current_link + "/app/uyanixus", fh.read())
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertEqual(self.u.setup(bridge_link=link, launcher=launcher), vid)   # again: no change
        self.assertEqual(self.restarts, [vid])
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        os.unlink(link)
        os.symlink(other, link)                                  # pointed somewhere else: left alone
        self.u.setup(bridge_link=link, launcher=launcher)
        self.assertEqual(os.readlink(link), other)

    def test_no_update_json_is_refused(self):
        os.unlink(os.path.join(self.repo, "update.json"))
        self.commit("no tests")
        with self.assertRaises(updater.UpdateError):
            self.u.install()
        self.assertEqual(self.u.versions(), [])


if __name__ == "__main__":
    unittest.main()
