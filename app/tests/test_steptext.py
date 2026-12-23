"""Offline tests for steptext: the Execution log's plain words.
Run: cd app && python3 -m unittest tests.test_steptext"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import config  # noqa: E402
import steptext  # noqa: E402

CWD = os.path.join(config.HOME, "development", "ai-desk")
BUILD = os.path.join(config.HOME, ".local/share/uyanixus/builds/20261124-220138-359647/work")


def title(name, inp, ask=None):
    return steptext.describe(name, inp, CWD, ask)[0]


class Describe(unittest.TestCase):
    def test_read(self):
        self.assertEqual(title("Read", {"file_path": CWD + "/CLAUDE.md"}), "Read CLAUDE.md")
        self.assertEqual(title("Read", {"file_path": BUILD + "/uyanixus/app/uyanixus.py",
                                        "offset": 40, "limit": 51}),
                         "Read uyanixus/app/uyanixus.py, lines 40–90")       # a build copy: no work path
        self.assertEqual(title("Read", {"file_path": config.VAULT + "/discussions/x.md"}),
                         "Read vault/discussions/x.md")
        self.assertEqual(title("Read", {"file_path": config.HOME + "/a/b/c/d.py"}), "Read …/b/c/d.py")
        self.assertEqual(steptext.describe("Read", {"file_path": "/etc/x"}, CWD)[1:], ("read", "/etc/x"))

    def test_search(self):
        self.assertEqual(title("Grep", {"pattern": "pin_to_end", "path": CWD + "/app"}),
                         "Searched for “pin_to_end” in app")
        self.assertEqual(title("Grep", {"pattern": "x", "glob": "*.py"}), "Searched for “x” in *.py")
        self.assertEqual(title("Glob", {"pattern": "app/**/*.py"}), "Looked for files app/**/*.py")

    def test_change(self):
        t, kind, key = steptext.describe("Edit", {"file_path": CWD + "/a.py", "old_string": "a\nb",
                                                  "new_string": "a\nc\nd"}, CWD)
        self.assertEqual((t, kind, key), ("Changed a.py  +2 −1", "change", CWD + "/a.py"))
        self.assertEqual(title("Write", {"file_path": CWD + "/n.md", "content": "1\n2\n3"}),
                         "Wrote n.md (3 lines)")
        self.assertEqual(title("Write", {"file_path": CWD + "/n.md", "content": "1"}), "Wrote n.md (1 line)")

    def test_bash(self):
        self.assertEqual(title("Bash", {"command": "ls", "description": "List the folder"}),
                         "Ran: List the folder")
        self.assertEqual(title("Bash", {"command": "cd ~/x && python3 -m unittest discover -s tests"}),
                         "Ran the tests")
        self.assertEqual(title("Bash", {"command": "git status --short"}), "Git: status")
        self.assertEqual(title("Bash", {"command": "grep -n pytest notes.md"}), "Searched in the shell")
        self.assertEqual(title("Bash", {"command": "env -u X xvfb-run -a python3 -W ignore -m unittest t"}),
                         "Ran the tests")
        self.assertEqual(title("Bash", {"command": "hyprctl clients -j | jq .\nmore"}),
                         "Ran `hyprctl clients -j | jq .`")
        self.assertEqual(title("Bash", {"command": "echo hi"}), "Ran `echo hi`")
        t, kind, key = steptext.describe("Bash", {"command": "~/development/ai-bridge/ask-chatgpt x"},
                                         CWD, ask={"model": "chatgpt"})
        self.assertEqual((t, kind, key), ("Asked ChatGPT", "ask", "ChatGPT"))

    def test_app_and_other_tools(self):
        self.assertEqual(title("mcp__uyanixus__plan_step", {"step": 2, "status": "done", "note": "Map"}),
                         "Plan step 2 → done: Map")
        self.assertEqual(title("mcp__uyanixus__screenshot", {"project": "uyanixus"}),
                         "Took a screenshot of uyanixus")
        self.assertEqual(title("mcp__uyanixus__brand_new", {}), "App: brand new")
        self.assertEqual(title("mcp__uyanixus__suggest_model", {"model": "haiku", "why": "x"}),
                         "Suggested switching to Haiku 5.5")
        self.assertEqual(title("mcp__libreoffice__get_text", {}), "Libreoffice: get text")
        self.assertEqual(title("WebFetch", {"url": "https://example.org/a"}), "Opened example.org")
        self.assertEqual(title("ToolSearch", {"query": "x"}), "Loaded tool definitions")
        self.assertEqual(title("Mystery", {"path": "/x"}), "Mystery · /x")
        self.assertEqual(title("Mystery", None), "Mystery")


class Detail(unittest.TestCase):
    def test_no_json(self):
        self.assertEqual(steptext.detail("Bash", {"command": "ls -la"}), "$ ls -la")
        self.assertEqual(steptext.detail("Edit", {"file_path": "/a.py", "old_string": "x", "new_string": "y"}),
                         "/a.py\n- x\n+ y")
        self.assertEqual(steptext.detail("Grep", {"pattern": "p", "path": "/a", "output_mode": "content"}),
                         "pattern: p\nin: /a\nshow: content")
        body = "\n".join(str(i) for i in range(50))
        d = steptext.detail("Write", {"file_path": "/n", "content": body})
        self.assertIn("… (10 more lines)", d)
        self.assertNotIn("{", steptext.detail("Read", {"file_path": "/a", "offset": 3}))


class Tally(unittest.TestCase):
    def test_counts_files_once(self):
        items = [("read", "a"), ("read", "a"), ("read", "b"), ("search", None), ("search", None),
                 ("change", "c"), ("change", "c"), ("run", None), ("ask", "ChatGPT"), ("ask", "ChatGPT"),
                 ("plan", None), ("other", None)]
        self.assertEqual(steptext.tally(items),
                         "read 2 files · searched 2× · changed 1 file · ran 1 command · asked ChatGPT"
                         " · updated the plan 1× · 1 other")
        self.assertEqual(steptext.tally([]), "")


if __name__ == "__main__":
    unittest.main()
