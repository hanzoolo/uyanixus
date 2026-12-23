"""The user's rule files (rules.py) and how they reach Claude (config.claude_argv, session.py).
Offline, no GTK. Sandboxed: config.RULES_DIR / config.DATA are patched to temp folders (XDG_* is the
real data on this machine), and the real rules folder is checked to be untouched."""
import hashlib
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SANDBOX = tempfile.mkdtemp(prefix="uyx-rules-")
SB_RULES, SB_DATA = os.path.join(SANDBOX, "rules"), os.path.join(SANDBOX, "data")
sys.path.insert(0, os.path.dirname(HERE))
import appsettings  # noqa: E402
import config  # noqa: E402
import rules  # noqa: E402

REAL_RULES = os.path.expanduser("~/development/uyanixus/desk/rules")
_saved = {}


def setUpModule():
    # config may already be imported (with the real paths) by an earlier test file: patch it
    for k in ("RULES_DIR", "DATA"):
        _saved[k] = getattr(config, k)
    config.RULES_DIR, config.DATA = SB_RULES, SB_DATA   # not os.environ: other test files read it


def tearDownModule():
    for k, v in _saved.items():
        setattr(config, k, v)


def tree_md5(d):
    h = hashlib.md5()
    for root, _dirs, files in sorted(os.walk(d)):
        for f in sorted(files):
            with open(os.path.join(root, f), "rb") as fh:
                h.update(f.encode() + fh.read())
    return h.hexdigest()


def write(name, text):
    os.makedirs(config.RULES_DIR, exist_ok=True)
    with open(os.path.join(config.RULES_DIR, name), "w") as fh:
        fh.write(text)


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real = tree_md5(REAL_RULES) if os.path.isdir(REAL_RULES) else None

    @classmethod
    def tearDownClass(cls):
        assert config.RULES_DIR.startswith(SANDBOX) and config.DATA.startswith(SANDBOX)
        if cls.real is not None:
            assert tree_md5(REAL_RULES) == cls.real, "the real rules folder changed"

    def setUp(self):
        for d in (config.RULES_DIR, config.DATA):
            assert d.startswith(SANDBOX), f"not a sandbox: {d}"
            os.makedirs(d, exist_ok=True)
            for f in os.listdir(d):
                os.remove(os.path.join(d, f))

    def test_parse(self):
        r = rules.parse("---\ntitle: Short\napplies: plan   # comment\n---\nBe brief.\n", "x.md")
        self.assertEqual((r["title"], r["applies"], r["body"], r["problem"]), ("Short", "plan", "Be brief.", None))
        r = rules.parse("# From heading\nDo X.", "y.md")
        self.assertEqual((r["title"], r["applies"]), ("From heading", "always"))
        self.assertEqual(rules.parse("Do Y.", "my-rule.md")["title"], "my rule")
        self.assertIn("unknown applies", rules.parse("---\napplies: sometimes\n---\nZ", "z.md")["problem"])
        self.assertIn("empty", rules.parse("---\ntitle: T\n---\n\n", "e.md")["problem"])

    def test_parse_edge_cases(self):
        """A # inside a value stays (only " #" starts a comment); a BOM or CRLF file (made outside
        Obsidian) keeps its frontmatter, so its `applies` isn't silently lost."""
        self.assertEqual(rules.parse("---\ntitle: C# tips  # note\n---\nx", "c.md")["title"], "C# tips")
        r = rules.parse("\ufeff---\r\ntitle: Win\r\napplies: build\r\n---\r\nBody.", "w.md")
        self.assertEqual((r["title"], r["applies"], r["body"]), ("Win", "build", "Body."))

    def test_matching(self):
        m = rules.matches
        self.assertTrue(m("always", "discussion", False) and m("always", "build", True))
        self.assertTrue(m("discussion", "discussion", False) and m("discussion", None, False))
        self.assertFalse(m("discussion", "build", False) or m("discussion", "discussion", True))
        self.assertTrue(m("plan", "build", False))
        self.assertFalse(m("plan", "discussion", False) or m("plan", "build", True))
        self.assertTrue(m("build", "build", True))
        self.assertFalse(m("build", "build", False))

    def test_prompt_order_off_and_broken(self):
        write("20-b.md", "---\ntitle: B\n---\nRule B.")
        write("10-a.md", "---\ntitle: A\n---\nRule A.")
        write("30-bad.md", "---\napplies: nope\n---\nBad.")
        write("40-build.md", "---\napplies: build\n---\nOnly builds.")
        t = rules.prompt(config.RULES_DIR, "discussion", False, [])
        self.assertTrue(t.startswith(rules.HEADER))
        self.assertLess(t.index("Rule A."), t.index("Rule B."))
        self.assertNotIn("Bad.", t)
        self.assertNotIn("Only builds.", t)
        self.assertIn("Only builds.", rules.prompt(config.RULES_DIR, "build", True, []))
        self.assertNotIn("Rule A.", rules.prompt(config.RULES_DIR, "discussion", False, ["10-a.md"]))
        self.assertEqual(rules.prompt(config.RULES_DIR, "discussion", False, ["10-a.md", "20-b.md"]), "")
        bad = [r for r in rules.scan(config.RULES_DIR) if r["problem"]]
        self.assertEqual([r["name"] for r in bad], ["30-bad.md"])

    def test_argv_carries_rules_only_when_on(self):
        write("a.md", "---\napplies: discussion\n---\nSAY-PINEAPPLE")

        def sysprompt(**kw):
            a = config.claude_argv(**kw)
            return a[a.index("--append-system-prompt") + 1]
        self.assertIn("SAY-PINEAPPLE", sysprompt(kind="discussion"))
        self.assertNotIn("SAY-PINEAPPLE", sysprompt(kind="build"))
        self.assertNotIn("SAY-PINEAPPLE", sysprompt(kind="discussion", build={"work": "/tmp/w", "live": []}))
        appsettings.update_prefs(config.DATA, rules_off=["a.md"])
        self.assertNotIn("SAY-PINEAPPLE", sysprompt(kind="discussion"))
        self.assertNotIn(rules.HEADER, sysprompt(kind="discussion"))

    def test_signature_follows_edits(self):
        s0 = config.instructions_sig("discussion")
        write("a.md", "Rule.")
        s1 = config.instructions_sig("discussion")
        self.assertNotEqual(s0, s1)
        appsettings.update_prefs(config.DATA, rules_off=["a.md"])
        self.assertEqual(config.instructions_sig("discussion"), s0)

    def test_create_never_overwrites(self):
        p1 = rules.create(config.RULES_DIR, "Short answers")
        p2 = rules.create(config.RULES_DIR, "Short answers")
        self.assertEqual(os.path.basename(p1), "short-answers.md")
        self.assertEqual(os.path.basename(p2), "short-answers-2.md")
        r = rules.scan(config.RULES_DIR)[0]
        self.assertEqual((r["title"], r["applies"], r["problem"]), ("Short answers", "always", None))

    def test_settings_section(self):
        s = appsettings.Settings(config.DATA)
        self.assertEqual((config.fresh_at(), config.autocompact(), config.build_auto_allow()),
                         (config.FRESH_AT, config.AUTOCOMPACT, config.BUILD_AUTO_ALLOW))
        s.set("claude.fresh_at", "60000")
        s.set("claude.autocompact", "160000")
        s.set("claude.build_asks", "yes")
        self.assertEqual((config.fresh_at(), config.autocompact(), config.build_auto_allow()),
                         (60000, 160000, False))
        a = config.claude_argv()
        self.assertEqual(a[a.index("--autocompact") + 1], "160000")

    def test_stored_defaults_leave_the_constants_in_charge(self):
        """Settings.set() saves every key; a saved registry default must not override config.py."""
        appsettings.Settings(config.DATA).set("appearance.mode", "light")     # saves claude.* defaults too
        saved = config.BUILD_AUTO_ALLOW
        try:
            config.BUILD_AUTO_ALLOW = False
            self.assertFalse(config.build_auto_allow())
        finally:
            config.BUILD_AUTO_ALLOW = saved

    def test_scoped_instructions(self):
        """A system's, then a project's instructions; `applies` filters; missing / empty skipped;
        they reach the system prompt and the change signature."""
        sysf = os.path.join(SANDBOX, "systems", "dashboard.md")
        projf = os.path.join(SANDBOX, "projects", "rust.md")
        rules.write_body(sysf, "SYSTEM-RULE", "Dashboard")
        rules.write_body(projf, "PROJECT-RULE", "Rust")
        with open(projf) as fh:
            t = fh.read().replace("applies: always", "applies: discussion")
        with open(projf, "w") as fh:
            fh.write(t)
        sc = [("Instructions for the system", sysf), ("Instructions for the project", projf),
              ("missing", os.path.join(SANDBOX, "nope.md"))]
        txt = rules.scoped_prompt(sc, "discussion", False)
        self.assertLess(txt.index("SYSTEM-RULE"), txt.index("PROJECT-RULE"))
        self.assertIn("## Instructions for the project (projects/rust.md)", txt)
        self.assertNotIn("PROJECT-RULE", rules.scoped_prompt(sc, "discussion", True))   # build step
        self.assertIn("SYSTEM-RULE", rules.scoped_prompt(sc, "discussion", True))
        a = config.claude_argv(kind="discussion", scoped=sc)
        self.assertIn("PROJECT-RULE", a[a.index("--append-system-prompt") + 1])
        s0 = config.instructions_sig("discussion", False, sc)
        rules.write_body(projf, "CHANGED", "Rust")
        self.assertNotEqual(config.instructions_sig("discussion", False, sc), s0)
        self.assertNotEqual(config.instructions_sig("discussion", False, sc[:1]),
                            config.instructions_sig("discussion", False, sc))
        self.assertEqual(rules.read_body(projf), "CHANGED")

    def test_sections(self):
        secs = rules.markdown_sections("intro\n## One\ntext\n```\n## not a heading\n```\n## Two\nx\n")
        self.assertEqual([t for t, _n in secs], ["(top)", "One", "Two"])


class SessionRestart(unittest.TestCase):
    """send() restarts an idle process when the rules changed (no GTK main loop needed)."""

    def test_changed_rules_close_idle_process(self):
        sys.path.insert(0, os.path.dirname(HERE))
        import session
        sig = ["v1"]
        s = session.ClaudeSession(lambda e: None, lambda b: None)
        s.sig_fn = lambda kind, build, scoped=None: sig[0]
        closed, started = [], []
        s.close = lambda: (closed.append(1), setattr(s, "proc", None))
        s.start = lambda: (started.append(1), setattr(s, "proc", object()), setattr(s, "sig", s._sig()))
        s._write = lambda obj: True
        s._set_busy = lambda b: None
        s.send("hi")                                     # first start
        self.assertEqual((len(started), len(closed)), (1, 0))
        s.send("again")                                  # unchanged: same process
        self.assertEqual((len(started), len(closed)), (1, 0))
        sig[0] = "v2"
        s.send("after an edit")                          # changed: closed and started again
        self.assertEqual((len(started), len(closed)), (2, 1))
        s.busy = True
        sig[0] = "v3"
        s.send("mid-turn")                               # a turn runs: never cut it off
        self.assertEqual((len(started), len(closed)), (2, 1))


if __name__ == "__main__":
    unittest.main()
