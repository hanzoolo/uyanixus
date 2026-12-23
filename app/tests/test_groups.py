"""Offline tests for groups.py: the user's own projects (icon, colour, instructions file).
Run: cd app && python3 -m unittest tests.test_groups"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import groups  # noqa: E402


class GroupsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="uyanixus-groups-")
        self.g = groups.Groups(self.dir)

    def test_add_get_and_file(self):
        gid = self.g.add("  Japan   trip ", "emoji-travel", "orange", "  Plan on a budget.  ")
        self.assertTrue(gid.startswith("g-"))
        e = self.g.get(gid)
        self.assertEqual((e["name"], e["icon"], e["color"], e["file"]),
                         ("Japan trip", "emoji-travel", "orange", "japan-trip.md"))
        self.assertNotIn("instructions", e)                 # the text lives in the file only
        self.assertEqual(self.g.instructions(gid), "Plan on a budget.")
        with open(os.path.join(self.dir, "groups.json")) as fh:
            self.assertEqual(json.load(fh)[gid]["name"], "Japan trip")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "groups.json.tmp")))
        self.assertEqual(groups.Groups(self.dir).get(gid)["color"], "orange")   # reloads

    def test_empty_name_refused(self):
        self.assertIsNone(self.g.add("   "))
        gid = self.g.add("Rust")
        self.assertFalse(self.g.update(gid, name="  "))
        self.assertFalse(self.g.update("g-nope", name="x"))
        self.assertEqual(self.g.get(gid)["name"], "Rust")

    def test_unknown_icon_and_colour_fall_back(self):
        gid = self.g.add("X", icon="../../etc/passwd", color="#ff0000")
        e = self.g.get(gid)
        self.assertEqual((e["icon"], e["color"]), ("folder", "grey"))
        self.assertEqual(groups.icon_name("nonsense"), "folder-symbolic")
        self.assertEqual(groups.icon_name("starred"), "starred-symbolic")
        self.assertEqual(groups.color_class(None), "ux-gc-grey")
        self.assertEqual(groups.color_class("teal"), "ux-gc-teal")

    def test_update_and_order(self):
        b = self.g.add("beta")
        a = self.g.add("Alpha")
        self.assertEqual([gid for gid, _e in self.g.ordered()], [a, b])
        self.assertTrue(self.g.update(b, name="aardvark", icon="starred", color="pink"))
        self.assertEqual([gid for gid, _e in self.g.ordered()], [b, a])
        self.assertEqual(self.g.get(b)["icon"], "starred")

    def test_remove_and_dangling_id(self):
        gid = self.g.add("Gone")
        self.g.remove(gid)
        self.assertIsNone(self.g.get(gid))
        self.assertIsNone(self.g.get(None))
        self.g.remove(gid)                                  # twice: harmless

    def test_instructions_file(self):
        import rules
        gid = self.g.add("Rust")                            # no instructions: no file yet
        self.assertIsNone(self.g.instructions_path(gid))
        self.assertEqual(self.g.instructions(gid), "")
        self.g.update(gid, instructions="Explain like a tutor.")
        path = self.g.instructions_path(gid)
        self.assertEqual(os.path.dirname(path), self.g.instr_dir)
        with open(path) as fh:
            text = fh.read()
        self.assertIn("title: Rust", text)
        r = rules.parse(text, "rust.md")
        self.assertEqual((r["applies"], r["body"], r["problem"]), ("always", "Explain like a tutor.", None))
        # an edit in Obsidian (frontmatter changed) survives the editor's save
        with open(path, "w") as fh:
            fh.write("---\ntitle: Rust\napplies: discussion\n---\nOld.")
        self.g.update(gid, instructions="New.")
        r = rules.parse(open(path).read(), "rust.md")
        self.assertEqual((r["applies"], r["body"]), ("discussion", "New."))
        # rename takes the file along; emptying keeps the file (no instructions)
        self.g.update(gid, name="Rust lang")
        self.assertEqual(self.g.get(gid)["file"], "rust-lang.md")
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.g.instructions(gid), "New.")
        self.g.update(gid, instructions="")
        self.assertTrue(os.path.exists(self.g.instructions_path(gid)))
        self.assertEqual(rules.scoped_prompt([("h", self.g.instructions_path(gid))], None, False), "")
        # ensure_file makes an empty one for Open in Obsidian; never overwrites
        other = self.g.add("Other")
        p2 = self.g.ensure_file(other)
        self.assertTrue(os.path.exists(p2))
        self.assertEqual(self.g.instructions(other), "")
        self.assertEqual(self.g.ensure_file(gid), self.g.instructions_path(gid))
        # remove keeps the file
        self.g.remove(gid)
        self.assertTrue(os.path.exists(os.path.join(self.g.instr_dir, "rust-lang.md")))

    def test_migrates_old_instructions(self):
        """Session 32 kept the text in groups.json: it moves to a file once, never overwriting."""
        os.makedirs(self.g.instr_dir, exist_ok=True)
        with open(os.path.join(self.g.instr_dir, "japan.md"), "w") as fh:
            fh.write("someone else's file")
        with open(os.path.join(self.dir, "groups.json"), "w") as fh:
            json.dump({"g-1": {"name": "Japan", "icon": "folder", "color": "blue", "instructions": "Budget."},
                       "g-2": {"name": "Empty", "icon": "folder", "color": "blue", "instructions": ""}}, fh)
        g = groups.Groups(self.dir)
        self.assertEqual(g.get("g-1")["file"], "japan-2.md")
        self.assertEqual(g.instructions("g-1"), "Budget.")
        self.assertNotIn("instructions", g.get("g-1"))
        self.assertNotIn("file", g.get("g-2"))
        with open(os.path.join(self.g.instr_dir, "japan.md")) as fh:
            self.assertEqual(fh.read(), "someone else's file")
        with open(os.path.join(self.dir, "groups.json")) as fh:
            self.assertNotIn("instructions", json.load(fh)["g-1"])
        self.assertEqual(groups.Groups(self.dir).get("g-1")["file"], "japan-2.md")   # idempotent

    def test_unreadable_registry(self):
        with open(os.path.join(self.dir, "groups.json"), "w") as fh:
            fh.write("{not json")
        self.assertEqual(groups.Groups(self.dir).items, {})
        bad = [f for f in os.listdir(self.dir) if f.startswith("groups.json.bad-")]
        self.assertEqual(len(bad), 1)                       # kept aside, not overwritten later


if __name__ == "__main__":
    unittest.main()
