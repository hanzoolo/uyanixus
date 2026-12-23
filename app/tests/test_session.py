"""ClaudeSession against tests/fake_claude.py: spawn, stream, Stop, crash + resume.
Needs only Gio (no display)."""
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gi.repository import GLib  # noqa: E402

import session  # noqa: E402

FAKE = os.path.join(HERE, "fake_claude.py")


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "argv.log")
        os.environ["FAKE_CLAUDE_LOG"] = self.log
        self.events, self.states = [], []
        self.s = session.ClaudeSession(
            self.events.append, self.states.append,
            argv_fn=lambda resume=None, name=None, **_kw: [sys.executable, FAKE] + (["--resume", resume] if resume else []),
            cwd=self.tmp.name)

    def tearDown(self):
        self.s.close()
        self.tmp.cleanup()

    def wait(self, cond, timeout=5.0):
        ctx, end = GLib.MainContext.default(), time.time() + timeout
        while not cond() and time.time() < end:
            ctx.iteration(False)
            time.sleep(0.005)
        self.assertTrue(cond(), "timed out; events: " + ", ".join(e.kind for e in self.events))

    def kinds(self, k):
        return [e for e in self.events if e.kind == k]

    def test_echo_turn(self):
        self.assertTrue(self.s.send("hello"))
        self.wait(lambda: self.kinds("turn_end"))
        self.assertEqual(self.kinds("text")[0]["text"], "echo: hello")
        self.assertEqual(self.s.session_id, "fake-session-1")
        self.assertEqual(self.states, [True, False])
        self.assertTrue(self.s.running)                # stays up for the next message

    def test_stop_keeps_process(self):
        self.s.send("SLOW story")
        self.wait(lambda: len(self.kinds("text_delta")) >= 3)
        self.s.interrupt()
        self.wait(lambda: self.kinds("turn_end"))
        self.assertTrue(self.kinds("turn_end")[0]["stopped"])
        self.assertLess(len(self.kinds("text_delta")), 50)
        self.s.send("again")
        self.wait(lambda: len(self.kinds("turn_end")) == 2)
        self.assertEqual(self.kinds("text")[-1]["text"], "echo: again")
        with open(self.log) as fh:
            self.assertEqual(len(fh.readlines()), 1)    # same process throughout

    def test_crash_then_resume(self):
        self.s.send("first")
        self.wait(lambda: self.kinds("turn_end"))
        self.s.send("CRASH")
        self.wait(lambda: self.kinds("exited"))
        ex = self.kinds("exited")[0]
        self.assertEqual(ex["code"], 3)
        self.assertIn("fake crash", ex["stderr"])
        self.assertFalse(self.s.running)
        self.assertFalse(self.s.busy)
        self.s.send("after")
        self.wait(lambda: len(self.kinds("turn_end")) == 2)
        with open(self.log) as fh:
            starts = [json.loads(x) for x in fh]
        self.assertEqual(starts[1], ["--resume", "fake-session-1"])

    def test_close_is_silent(self):
        self.s.send("hello")
        self.wait(lambda: self.kinds("turn_end"))
        self.s.close()
        ctx = GLib.MainContext.default()
        for _ in range(50):
            ctx.iteration(False)
            time.sleep(0.005)
        self.assertFalse(self.kinds("exited"))


if __name__ == "__main__":
    unittest.main()
