"""Offline tests for images (2026-11-19): validation, the ask option, ChatGPT image pointers.

Run: python3 -m unittest discover -s tests   (from the repo root)
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# protocol reads the state dir once; test_chats may have set the sandbox already
os.environ.setdefault("AI_BRIDGE_STATE", tempfile.mkdtemp(prefix="bridge-img-test-"))

import chats  # noqa: E402
import protocol as P  # noqa: E402
import providers  # noqa: E402

_SANDBOX = str(P.STATE)
assert _SANDBOX == os.environ["AI_BRIDGE_STATE"] and ".local/share/ai-bridge" not in _SANDBOX


def node(nid, parent, role, parts, ctype="multimodal_text"):
    return nid, {"parent": parent, "message": {"author": {"role": role},
                                               "content": {"content_type": ctype, "parts": parts}}}


class Images(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.png = os.path.join(self.tmp.name, "a.png")
        with open(self.png, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_images(self):
        self.assertEqual(P.check_images([self.png]), [self.png])
        rel = os.path.relpath(self.png)
        self.assertEqual(P.check_images([rel]), [self.png])               # made absolute
        with self.assertRaisesRegex(ValueError, "not an image"):
            P.check_images([os.path.join(self.tmp.name, "notes.txt")])
        with self.assertRaisesRegex(ValueError, "not found"):
            P.check_images([os.path.join(self.tmp.name, "missing.png")])
        big = os.path.join(self.tmp.name, "big.png")
        with open(big, "wb") as fh:
            fh.truncate(P.MAX_IMAGE + 1)
        with self.assertRaisesRegex(ValueError, "too big"):
            P.check_images([big])

    def test_header_round_trip(self):
        fields = {"id": "x", "provider": "gemini", "images": [self.png]}
        got, body = P.parse(P.render(fields, "look at this"))
        self.assertEqual(got["images"], [self.png])
        self.assertEqual(body.strip(), "look at this")

    def test_ask_rejects_a_bad_image_before_anything_is_sent(self):
        env = {**os.environ, "AI_BRIDGE_STATE": _SANDBOX}
        before = P.INBOX.read_bytes() if P.INBOX.exists() else None
        r = subprocess.run([sys.executable, str(ROOT / "ask"), "--via", "gemini", "--image",
                            os.path.join(self.tmp.name, "missing.png"), "hi"],
                           capture_output=True, text=True, env=env, timeout=10)
        self.assertEqual(r.returncode, 2)
        self.assertIn("image not found", r.stderr)
        self.assertEqual(P.INBOX.read_bytes() if P.INBOX.exists() else None, before)   # nothing queued

    def test_chatgpt_reply_images(self):
        mapping = dict([
            node("u1", None, "user", ["draw a cat"], "text"),
            node("t1", "u1", "tool", [{"content_type": "image_asset_pointer",
                                       "asset_pointer": "sediment://file_abc"}]),
            node("a1", "t1", "assistant", [{"content_type": "image_asset_pointer",
                                            "asset_pointer": "file-service://file-XYZ"}, "Here."]),
        ])
        conv = {"mapping": mapping, "current_node": "a1"}
        self.assertEqual(chats.last_reply_images(conv), ["file_abc", "file-XYZ"])
        older = dict(mapping, **dict([node("u2", "a1", "user", ["thanks"], "text"),
                                      node("a2", "u2", "assistant", ["ok"], "text")]))
        self.assertEqual(chats.last_reply_images({"mapping": older, "current_node": "a2"}), [])

    def test_every_provider_can_upload(self):
        for p in providers.PROVIDERS.values():
            self.assertTrue(p.upload, p.name)
            self.assertTrue(p.upload.get("input") or (p.upload.get("open") and p.upload.get("chooser")), p.name)
            self.assertTrue(p.upload.get("attached") or p.upload.get("count"), p.name)


if __name__ == "__main__":
    unittest.main()


class EmptyReplyRule(unittest.TestCase):
    """An image-only reply counts as done once it shows a picture; a silent (thinking) reply
    with no picture is not cut off after a few seconds (review fix 2026-11-19)."""

    def run_wait(self, has_image):
        import bridge
        clock = {"t": 0.0}

        class Time:
            @staticmethod
            def monotonic():
                return clock["t"]

            @staticmethod
            def sleep(s):
                clock["t"] += s

        class Loc:
            def __init__(self, n):
                self.n = n

            def count(self):
                return self.n

        class Page:
            def locator(self, sel):
                return Loc(1 if sel == prov.selectors["assistant"] else 0)   # a reply, no Stop button
        prov = providers.get("gemini")
        saved = (bridge.time, bridge.reply_text, bridge.check_blocked, bridge.reply_has_image)
        try:
            bridge.time = Time
            bridge.reply_text = lambda page, p: ""
            bridge.check_blocked = lambda page, p, b: None
            bridge.reply_has_image = lambda page, p: has_image
            status, text = bridge.wait_for_reply(Page(), prov, 0, timeout=300)
        finally:
            bridge.time, bridge.reply_text, bridge.check_blocked, bridge.reply_has_image = saved
        return status, clock["t"]

    def test_with_a_picture_done_soon(self):
        status, t = self.run_wait(True)
        self.assertEqual(status, "ok")
        self.assertLess(t, 10)

    def test_silent_without_a_picture_waits_longer(self):
        import bridge
        status, t = self.run_wait(False)
        self.assertEqual(status, "ok")
        self.assertGreaterEqual(t, bridge.EMPTY_REPLY_QUIET)


class OneFetch(unittest.TestCase):
    def test_text_and_images_from_one_conversation(self):
        mapping = dict([
            node("u1", None, "user", ["draw"], "text"),
            node("a1", "u1", "assistant", [{"content_type": "image_asset_pointer", "asset_pointer": "sediment://file_1"},
                                           "Here it is."]),
        ])
        conv = {"mapping": mapping, "current_node": "a1"}
        self.assertEqual(chats.last_assistant_text(conv), "[image]\n\nHere it is.")
        self.assertEqual(chats.last_reply_images(conv), ["file_1"])
