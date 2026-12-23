"""titler.py: the generated title of a new conversation. Offline (a fake writer, never the real Haiku).

  cd app && python3 -m unittest tests.test_titler
"""
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="uyanixus-titletest-")     # the Store below uses it directly
sys.path.insert(0, os.path.dirname(HERE))

from gi.repository import GLib  # noqa: E402

import titler  # noqa: E402
from store import Store  # noqa: E402


def wait(cond, timeout=5.0):
    ctx, end = GLib.MainContext.default(), time.time() + timeout
    while not cond() and time.time() < end:
        ctx.iteration(False)
        time.sleep(0.005)
    return cond()


class Clean(unittest.TestCase):
    def test_clean(self):
        C = titler.clean
        self.assertEqual(C("Reworking the UYANIXUS layout\n"), "Reworking the UYANIXUS layout")
        self.assertEqual(C('"Zodiac signs explained."'), "Zodiac signs explained")
        self.assertEqual(C("Title: Fixing Waybar"), "Fixing Waybar")
        self.assertEqual(C("**Fixing Waybar**"), "Fixing Waybar")
        self.assertEqual(C("\n\n  Two   spaces  \nsecond line"), "Two spaces")
        for junk in (None, "", "   \n", "I can't help with that.",
                     "This is a whole sentence that goes on and on well past any title length"):
            self.assertIsNone(C(junk), junk)
        long = C("Supercalifragilisticexpialidocious antidisestablishmentarianism pneumonoultramicroscopic")
        self.assertTrue(long.endswith("…") and len(long) <= titler.MAX, long)

    def test_prompt_and_argv(self):
        p = titler.prompt("\u2460" * 5000, "\u2461" * 5000)
        self.assertEqual(p.count("\u2460"), titler.CLIP)
        self.assertEqual(p.count("\u2461"), titler.CLIP)
        self.assertNotIn("start_of_reply", titler.prompt("hi"))
        a = titler.argv("x")
        self.assertEqual(a[a.index("--model") + 1], "haiku")
        self.assertEqual(a[a.index("--tools") + 1], "")
        self.assertEqual(a[a.index("--setting-sources") + 1], "")
        for flag in ("--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands"):
            self.assertIn(flag, a)


class Run(unittest.TestCase):
    def go(self, argv_fn):
        got = []
        titler.Titler(argv_fn).run("first", "reply", got.append)
        self.assertTrue(wait(lambda: got))
        return got

    def test_ok(self):
        self.assertEqual(self.go(lambda _p: ["printf", '"Fixing the bar."\\n']), ["Fixing the bar"])

    def test_fails(self):
        self.assertEqual(self.go(lambda _p: ["sh", "-c", "echo Title; exit 1"]), [None])
        self.assertEqual(self.go(lambda _p: ["/nonexistent/claude"]), [None])

    def test_timeout(self):
        was, titler.TIMEOUT_S = titler.TIMEOUT_S, 1
        try:
            self.assertEqual(self.go(lambda _p: ["sleep", "10"]), [None])
        finally:
            titler.TIMEOUT_S = was


class Rename(unittest.TestCase):
    def test_rename_ends_auto(self):
        c = Store(TMP).new()
        c.update(title="hey claude, what are", title_auto=True)
        self.assertTrue(c.rename("My own"))
        self.assertEqual((c.title, c.meta["title_auto"]), ("My own", False))
        # renaming to the very same text still makes it yours
        c.update(title_auto="pending")
        self.assertTrue(c.rename("My own"))
        self.assertFalse(c.meta["title_auto"])


if __name__ == "__main__":
    unittest.main()
