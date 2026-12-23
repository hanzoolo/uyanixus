"""Offline tests for sidenotes.py (the user's own notes beside the sidebar), in a sandbox root.
Run: cd app && python3 -m unittest tests.test_sidenotes"""
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SANDBOX = tempfile.mkdtemp(prefix="uyanixus-sidenotes-")
os.environ["UYANIXUS_SIDENOTES"] = os.path.join(SANDBOX, "side-notes")
os.environ.setdefault("UYANIXUS_DATA", os.path.join(SANDBOX, "data"))
sys.path.insert(0, os.path.dirname(HERE))
import sidenotes  # noqa: E402

assert not sidenotes.ROOT.startswith(os.path.expanduser("~/Obsidian")), "sandbox not in effect"


class SideNotesTest(unittest.TestCase):
    def setUp(self):
        sidenotes.ROOT = tempfile.mkdtemp(prefix="sn-", dir=SANDBOX)
        self.data = tempfile.mkdtemp(prefix="data-", dir=SANDBOX)

    def test_pages_names_and_clash(self):
        a = sidenotes.new_page("Ideas")
        b = sidenotes.new_page("Ideas")
        self.assertEqual(os.path.basename(a), "Ideas.md")
        self.assertEqual(os.path.basename(b), "Ideas 2.md")
        self.assertEqual(sidenotes.clean_name("../a/b: [[x]] #t"), "a b x t")
        self.assertEqual(sidenotes.clean_name("  .hidden"), "hidden")
        self.assertEqual(os.path.basename(sidenotes.new_page("   ")), "Untitled.md")
        names = [n for n, _p, _m in sidenotes.list_pages()]
        self.assertEqual(sorted(names), ["Ideas", "Ideas 2", "Untitled"])

    def test_rename(self):
        a = sidenotes.new_page("One")
        sidenotes.new_page("Two")
        self.assertIsNone(sidenotes.rename_page(a, "Two"))        # taken
        self.assertIsNone(sidenotes.rename_page(a, "  "))         # empty
        new = sidenotes.rename_page(a, "Shopping list")
        self.assertEqual(os.path.basename(new), "Shopping list.md")
        self.assertFalse(os.path.exists(a))

    def test_write_atomic_and_conflict(self):
        p = sidenotes.new_page("Draft")
        text, m = sidenotes.read(p)
        self.assertEqual(text, "")
        m2, copy = sidenotes.write(p, "mine", m)
        self.assertIsNone(copy)
        self.assertEqual(sidenotes.read(p)[0], "mine")
        self.assertFalse([f for f in os.listdir(sidenotes.ROOT) if f.endswith(".tmp")])
        # Obsidian changed it since: ours goes to a sibling copy, theirs stays
        time.sleep(0.01)
        with open(p, "w") as fh:
            fh.write("theirs")
        os.utime(p, (m2 + 5, m2 + 5))
        got, copy = sidenotes.write(p, "mine again", m2)
        self.assertIsNone(got)
        self.assertTrue(os.path.basename(copy).startswith("Draft (UYANIXUS "))
        self.assertEqual(sidenotes.read(p)[0], "theirs")
        self.assertEqual(sidenotes.read(copy)[0], "mine again")
        with self.assertRaises(ValueError):
            sidenotes.write(os.path.join(SANDBOX, "elsewhere.md"), "x", None)

    def test_trash_moves(self):
        p = sidenotes.new_page("Old")
        to = sidenotes.trash(p, self.data)
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.isfile(to))
        self.assertTrue(to.startswith(os.path.join(self.data, "trash", "notes-")))
        self.assertIsNone(sidenotes.trash(p, self.data))           # gone already

    def test_chat_notes(self):
        cid = "20261126-120000-abcdef"
        p = sidenotes.chat_path(cid)
        self.assertEqual(p, os.path.join(sidenotes.ROOT, "chats", cid + ".md"))
        full = sidenotes.chat_text('A "quoted"\ntitle', "- [ ] call mum\n")
        self.assertTrue(full.startswith('---\nconversation: "A \'quoted\' title"\n---\n'))
        self.assertEqual(sidenotes.chat_body(full), "- [ ] call mum\n")
        sidenotes.write(p, full, None)
        dest = tempfile.mkdtemp(dir=SANDBOX)
        sidenotes.trash_chat(cid, dest)
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.isfile(os.path.join(dest, "side-note.md")))

    def test_chat_note_keeps_users_frontmatter(self):
        had = '---\ntags: [rust]\nconversation: "old"\naliases: [x]\n---\nbody\n'
        front = sidenotes.chat_front(had)
        self.assertEqual(sidenotes.chat_text("new", "body\n", front),
                         '---\ntags: [rust]\nconversation: "new"\naliases: [x]\n---\nbody\n')
        self.assertEqual(sidenotes.chat_front("no front"), "")
        self.assertTrue(sidenotes.chat_text("t", "b", "tags: [a]").startswith('---\nconversation: "t"\ntags: [a]\n---\n'))

    def test_chat_conflict_copy_goes_among_the_pages(self):
        cid = "20261127-120000-cccccc"
        p = sidenotes.chat_path(cid)
        _m, _c = sidenotes.write(p, "v1", None)
        os.utime(p, (1, 1))                                        # "Obsidian changed it"
        got, copy = sidenotes.write(p, "mine", _m, copy_name="Rust: lifetimes?")
        self.assertIsNone(got)
        self.assertEqual(os.path.dirname(copy), sidenotes.ROOT)
        self.assertTrue(os.path.basename(copy).startswith("Rust lifetimes (UYANIXUS "), copy)
        self.assertIn(copy, [q for _n, q, _t in sidenotes.list_pages()])

    def test_search(self):
        p = sidenotes.new_page("Groceries")
        sidenotes.write(p, "Buy MILK and eggs", sidenotes.read(p)[1])
        cid = "20261126-120000-abcdef"
        sidenotes.write(sidenotes.chat_path(cid), sidenotes.chat_text("milk talk", "ask about milk prices"), None)
        hits = sidenotes.search("milk")
        self.assertEqual({(k, c) for k, _p, c, _s in hits}, {("page", None), ("chat", cid)})
        self.assertIn("MILK", next(s for k, _p, _c, s in hits if k == "page"))
        self.assertEqual([k for k, *_r in sidenotes.search("groceries")], ["page"])   # by name
        self.assertEqual(sidenotes.search("talk"), [])            # frontmatter isn't searched
        self.assertEqual(sidenotes.search("  "), [])


if __name__ == "__main__":
    unittest.main()
