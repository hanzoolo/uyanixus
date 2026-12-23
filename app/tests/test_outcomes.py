"""Offline tests for outcomes.py: the Outcomes page's logic (state colours, note excerpts, stale
summaries, filters) and store.py's last_user. Temp dirs only, never the live data.
Run: cd app && python3 -m unittest tests.test_outcomes"""
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import outcomes  # noqa: E402
from store import Store  # noqa: E402

CONCLUDED = """---
date: 2026-11-20
topic: Zodiac
models: [claude, chatgpt, gemini]
status: settled
---

# Zodiac

## Summary
What we talked about.

## Conclusion
**Twelve** signs; the models agreed on `dates`.

## Handoff
x
"""

PLANNED = """---
date: 2026-11-24
models:
  - claude
  - grok
status: planned
folder: ~/development/foo
---

# Foo

## Summary
The plan in short.

## Plan
- [ ] step
"""

WITH_BRIEF = CONCLUDED + """
## Brief to paste
**Goal:** a zodiac widget.
**Requirements:** colours as in [[arch-linux/dotfiles/themes|see themes]].

## Next steps
- [ ] build it
"""

DECIDED_NONE = """
## Decisions
- None yet.

## Open questions
- Which sign first? See [[dashboard]].
"""

BARE = """---
date: 2026-11-21
---

# Just a title

First paragraph here.

Second one.
"""


class StateGroupTest(unittest.TestCase):
    def test_every_state_text(self):
        cases = {"Concluded": ("done", "ux-gc-green", "✓"),
                 "Applied": ("done", "ux-gc-green", "✓"),
                 "Built elsewhere": ("done", "ux-gc-green", "↗"),
                 "Planning": ("decided", "ux-gc-yellow", "◇"),
                 "Ready to build": ("decided", "ux-gc-yellow", "◇"),
                 "Building · step 2 of 5": ("building", "ux-gc-blue", "⚒"),
                 "Waiting for you · 1/4": ("building", "ux-gc-blue", "⚒"),
                 "Paused · 3/4 done": ("building", "ux-gc-blue", "⚒"),
                 "applied": ("done", "ux-gc-green", "✓"),          # older meta: lower case
                 None: ("talking", "ux-gc-grey", "…"),
                 "": ("talking", "ux-gc-grey", "…"),
                 "Something new": ("talking", "ux-gc-grey", "…")}
        for text, want in cases.items():
            self.assertEqual(outcomes.state_group(text), want, text)


class ExcerptTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="uyanixus-outcomes-")

    def note(self, name, text):
        p = os.path.join(self.dir, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        return p

    def test_conclusion_wins_over_summary(self):
        ex = outcomes.note_excerpt(self.note("a.md", CONCLUDED))
        self.assertEqual(ex["heading"], "Conclusion")
        self.assertEqual(ex["text"], "**Twelve** signs; the models agreed on `dates`.")
        self.assertEqual(ex["models"], ["claude", "chatgpt", "gemini"])
        self.assertEqual(ex["status"], "settled")

    def test_summary_and_list_frontmatter(self):
        ex = outcomes.note_excerpt(self.note("b.md", PLANNED))
        self.assertEqual((ex["heading"], ex["text"]), ("Summary", "The plan in short."))
        self.assertEqual(ex["models"], ["claude", "grok"])
        self.assertEqual(ex["folder"], "~/development/foo")

    def test_no_sections_takes_first_paragraph(self):
        ex = outcomes.note_excerpt(self.note("c.md", BARE))
        self.assertEqual((ex["heading"], ex["text"]), (None, "First paragraph here."))

    def test_missing_note(self):
        self.assertIsNone(outcomes.note_excerpt(os.path.join(self.dir, "gone.md")))
        self.assertIsNone(outcomes.note_excerpt(None))

    def test_sections_for_the_card(self):
        ex = outcomes.note_excerpt(self.note("e.md", CONCLUDED))
        self.assertEqual(ex["summary"], "What we talked about.")
        self.assertTrue(ex["conclusion"].startswith("**Twelve**"))
        self.assertEqual(ex["brief"], "")
        ex = outcomes.note_excerpt(self.note("f.md", WITH_BRIEF))
        self.assertTrue(ex["brief"].startswith("**Goal:**"))

    def test_paste_brief_written(self):
        b = outcomes.paste_brief(self.note("g.md", WITH_BRIEF))
        self.assertFalse(b["assembled"])
        self.assertTrue(b["text"].startswith("**Goal:** a zodiac widget"))
        self.assertNotIn("[[", b["text"])
        self.assertIn("see themes", b["text"])            # [[arch-linux/dotfiles/themes|see themes]]
        self.assertNotIn("## Next steps", b["text"])       # the section ends at the next heading

    def test_paste_brief_assembled_for_older_notes(self):
        b = outcomes.paste_brief(self.note("h.md", CONCLUDED + DECIDED_NONE))
        self.assertTrue(b["assembled"])
        t = b["text"]
        self.assertTrue(t.startswith("I'd like your help with this: **Zodiac**."))
        self.assertIn("**Summary:**\nWhat we talked about.", t)
        self.assertIn("**What we worked out:**\n**Twelve**", t)
        self.assertIn("**Details:**\nx", t)
        self.assertIn("**Open questions:**", t)
        self.assertIn("dashboard", t)                      # [[dashboard]] → dashboard
        self.assertNotIn("[[", t)
        self.assertNotIn("**Decisions:**", t)              # "None yet" says nothing: dropped
        p = outcomes.paste_brief(self.note("i.md", PLANNED))
        self.assertIn("**What we worked out:**\n- [ ] step", p["text"])   # a plan's ## Plan
        bare = outcomes.paste_brief(self.note("j.md", BARE))
        self.assertIn("First paragraph here.", bare["text"])

    def test_paste_brief_missing(self):
        self.assertIsNone(outcomes.paste_brief(os.path.join(self.dir, "gone.md")))
        self.assertIsNone(outcomes.paste_brief(None))

    def test_cache_follows_mtime(self):
        p = self.note("d.md", CONCLUDED)
        self.assertEqual(outcomes.note_excerpt(p)["heading"], "Conclusion")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(PLANNED)
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.assertEqual(outcomes.note_excerpt(p)["heading"], "Summary")


class StaleTest(unittest.TestCase):
    def test_stale(self):
        self.assertTrue(outcomes.is_stale({"summary_at": 100, "last_user": 200}))
        self.assertFalse(outcomes.is_stale({"summary_at": 200, "last_user": 100}))
        self.assertFalse(outcomes.is_stale({"last_user": 200}))           # from before the fields
        self.assertFalse(outcomes.is_stale({}))

    def test_store_sets_last_user_for_chat_only(self):
        st = Store(tempfile.mkdtemp(prefix="uyanixus-outcomes-store-"))
        c = st.new()
        c.record("text", {"text": "hi"})
        self.assertNotIn("last_user", c.meta)
        c.record("user", {"text": "go on"}, lane="build")                # a build step: not talking
        self.assertNotIn("last_user", c.meta)
        c.record("user", {"text": "and?"})
        self.assertAlmostEqual(c.meta["last_user"], time.time(), delta=5)


class EntriesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="uyanixus-outcomes-entries-")
        self.st = Store(self.dir)
        self.now = time.time()
        note = os.path.join(self.dir, "n.md")
        with open(note, "w", encoding="utf-8") as fh:
            fh.write(CONCLUDED)

        def conv(title, days_ago, **meta):
            c = self.st.new()
            c.meta.update(title=title, session_id="s", **meta)
            c.save()
            c.meta["updated"] = self.now - days_ago * 86400          # save() doesn't touch it
            c.save()
            return c
        conv("concluded", 1, build_state="Concluded", note=note)
        conv("applied", 2, build_state="Applied")
        conv("ready", 0.5, build_state="Ready to build")
        conv("noted", 3.5, note=note)
        conv("fresh talk", 1)                                            # in progress: not a card
        conv("left alone", 5)                                            # idle: Not finished
        c = conv("never started", 9)
        c.meta["session_id"] = None                                      # nothing was ever sent
        c.save()

    def test_which_and_order(self):
        es = outcomes.entries(self.st.list(), self.now)
        self.assertEqual([e["conv"].title for e in es],
                         ["ready", "concluded", "applied", "noted", "left alone"])
        by = {e["conv"].title: e for e in es}
        self.assertEqual(by["noted"]["state"], "Note saved")
        self.assertEqual(by["left alone"]["state"], "Not finished")
        self.assertEqual(by["concluded"]["excerpt"]["heading"], "Conclusion")

    def test_filters(self):
        es = outcomes.entries(self.st.list(), self.now)

        def titles(flt, q=""):
            return [e["conv"].title for e in es if outcomes.matches(e, flt, q)]
        self.assertEqual(len(titles("all")), 5)
        self.assertEqual(titles("concluded"), ["concluded"])
        self.assertEqual(titles("built"), ["applied"])
        self.assertEqual(titles("tobuild"), ["ready"])
        self.assertEqual(titles("open"), ["noted", "left alone"])
        self.assertEqual(titles("all", "twelve"), ["concluded", "noted"])  # the excerpt's words
        self.assertEqual(titles("all", "LEFT"), ["left alone"])           # the title, any case


if __name__ == "__main__":
    unittest.main()
