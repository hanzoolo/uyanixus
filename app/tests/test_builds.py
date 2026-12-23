"""builds.py: the build copy, changes, Accept (plain, merged, conflict), Undo, Discard.
Everything on temp folders: a fake "live" project and a fake sibling."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("UYANIXUS_DATA", tempfile.mkdtemp(prefix="uyanixus-builds-"))

import builds  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def read(path):
    with open(path) as fh:
        return fh.read()


class BuildCopy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        builds.ROOT = os.path.join(t, "builds")
        self.live = os.path.join(t, "config", "tool")
        write(os.path.join(self.live, "app.py"), "one\ntwo\nthree\nfour\nfive\n")
        write(os.path.join(self.live, "style.css"), "a {}\n")
        write(os.path.join(self.live, "backups", "old.py"), "x\n")
        write(os.path.join(self.live, "__pycache__", "app.pyc"), "x")
        write(os.path.join(t, "config", "sibling", "lib.py"), "lib\n")
        self.b = builds.Build("conv-1", [self.live]).create()
        self.copy = self.b.copy_of(self.live)

    def tearDown(self):
        self.tmp.cleanup()

    def test_copy_is_clean_and_siblings_resolve(self):
        self.assertTrue(os.path.isfile(os.path.join(self.copy, "app.py")))
        self.assertFalse(os.path.exists(os.path.join(self.copy, "backups")))
        self.assertFalse(os.path.exists(os.path.join(self.copy, "__pycache__")))
        sib = os.path.join(self.b.work, "sibling")
        self.assertTrue(os.path.islink(sib) and os.path.isfile(os.path.join(sib, "lib.py")))
        self.assertEqual(self.b.changes(), [])
        self.assertTrue(self.b.in_copy(os.path.join(self.copy, "app.py")))
        self.assertFalse(self.b.in_copy(os.path.join(sib, "lib.py")))          # a link to the live sibling
        self.assertEqual(self.b.copies, [self.copy])
        self.assertFalse(self.b.in_copy(os.path.join(self.live, "app.py")))
        self.assertEqual(self.b.live_of(os.path.join(self.copy, "app.py")), os.path.join(self.live, "app.py"))
        self.assertEqual(builds.Build("conv-1").folders, [self.live])           # reopened from disk

    def test_changes_diff_accept_undo(self):
        write(os.path.join(self.copy, "app.py"), "one\ntwo\nTHREE\nfour\nfive\n")
        write(os.path.join(self.copy, "new.py"), "fresh\n")
        os.remove(os.path.join(self.copy, "style.css"))
        self.assertTrue(self.b.commit_step("step 1: test"))
        ch = {c["live"]: c["status"] for c in self.b.changes()}
        self.assertEqual(ch, {os.path.join(self.live, "app.py"): "changed",
                              os.path.join(self.live, "new.py"): "new",
                              os.path.join(self.live, "style.css"): "deleted"})
        d = self.b.diff(next(c for c in self.b.changes() if c["status"] == "changed"))
        self.assertIn("-three", d)
        self.assertIn("+THREE", d)
        proj_backup = os.path.join(self.tmp.name, "projbackup")
        res = self.b.accept(backup_dir=proj_backup)
        self.assertEqual(sorted(res["applied"]), sorted(ch))
        self.assertEqual(read(os.path.join(self.live, "app.py")), "one\ntwo\nTHREE\nfour\nfive\n")
        self.assertFalse(os.path.exists(os.path.join(self.live, "style.css")))
        self.assertTrue(os.path.isfile(os.path.join(proj_backup, self.live.lstrip("/"), "app.py")))
        restored, skipped = self.b.undo_accept()
        self.assertEqual(skipped, [])
        self.assertEqual(read(os.path.join(self.live, "app.py")), "one\ntwo\nthree\nfour\nfive\n")
        self.assertEqual(read(os.path.join(self.live, "style.css")), "a {}\n")
        self.assertFalse(os.path.exists(os.path.join(self.live, "new.py")))

    def test_live_changed_meanwhile_merges_or_conflicts(self):
        write(os.path.join(self.copy, "app.py"), "one\ntwo\nTHREE\nfour\nfive\n")
        write(os.path.join(self.live, "app.py"), "one\ntwo\nthree\nfour\nFIVE\n")    # another session
        res = self.b.accept()
        self.assertEqual(res["merged"], [os.path.join(self.live, "app.py")])
        self.assertEqual(read(os.path.join(self.live, "app.py")), "one\ntwo\nTHREE\nfour\nFIVE\n")
        # an overlap is a conflict: not applied
        b2 = builds.Build("conv-2", [self.live]).create()
        write(os.path.join(b2.copy_of(self.live), "app.py"), "one\ntwo\nBUILD\nfour\nFIVE\n")
        write(os.path.join(self.live, "app.py"), "one\ntwo\nOTHER\nfour\nFIVE\n")
        res = b2.accept()
        self.assertEqual(res["conflicts"], [os.path.join(self.live, "app.py")])
        self.assertEqual(read(os.path.join(self.live, "app.py")), "one\ntwo\nOTHER\nfour\nFIVE\n")

    def test_undo_skips_files_changed_after_accept(self):
        write(os.path.join(self.copy, "app.py"), "changed\n")
        self.b.accept()
        write(os.path.join(self.live, "app.py"), "someone else\n")
        restored, skipped = self.b.undo_accept()
        self.assertEqual(skipped, [os.path.join(self.live, "app.py")])
        self.assertEqual(read(os.path.join(self.live, "app.py")), "someone else\n")

    def test_apply_stopped_midway_can_be_undone(self):
        write(os.path.join(self.copy, "app.py"), "changed\n")
        write(os.path.join(self.copy, "style.css"), "b {}\n")
        os.chmod(os.path.join(self.live, "style.css"), 0o444)                 # the second write fails
        try:
            with self.assertRaises(OSError):
                self.b.accept()
        finally:
            os.chmod(os.path.join(self.live, "style.css"), 0o644)
        self.assertEqual(read(os.path.join(self.live, "app.py")), "changed\n")   # the first got through
        restored, skipped = self.b.undo_accept()                           # recorded as it went
        self.assertEqual(restored, [os.path.join(self.live, "app.py")])
        self.assertEqual(read(os.path.join(self.live, "app.py")), "one\ntwo\nthree\nfour\nfive\n")

    def test_failed_copy_leaves_nothing(self):
        bad = os.path.join(self.tmp.name, "config", "bad")
        write(os.path.join(bad, "ok.py"), "x\n")
        write(os.path.join(bad, "secret.py"), "x\n")
        os.chmod(os.path.join(bad, "secret.py"), 0o000)                      # can't be read: copy fails
        try:
            with self.assertRaises(Exception):
                builds.Build("conv-bad", [bad]).create()
        finally:
            os.chmod(os.path.join(bad, "secret.py"), 0o644)
        self.assertFalse(os.path.exists(os.path.join(builds.ROOT, "conv-bad")))

    def test_planned_project_and_discard(self):
        planned = os.path.join(self.tmp.name, "config", "planned")
        b = builds.Build("conv-3", [planned]).create()
        write(os.path.join(b.copy_of(planned), "main.py"), "print('hi')\n")
        res = b.accept()
        self.assertEqual(res["applied"], [os.path.join(planned, "main.py")])
        self.assertTrue(os.path.isfile(os.path.join(planned, "main.py")))
        b.discard()
        self.assertFalse(os.path.exists(b.dir))
        self.assertTrue(os.path.isfile(os.path.join(planned, "main.py")))       # live untouched
        self.assertTrue(os.path.isdir(self.b.dir))                              # other builds untouched
        with self.assertRaises(ValueError):
            builds.Build("../..", [planned]).discard()


if __name__ == "__main__":
    unittest.main()
