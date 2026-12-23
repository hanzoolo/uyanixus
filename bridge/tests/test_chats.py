"""Offline tests: chats.py against a fake API, plus the file protocol.

Run: python3 -m unittest discover -s tests   (from the repo root)
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# Sandbox the state dir BEFORE importing protocol (it reads the env once).
_SANDBOX = tempfile.mkdtemp(prefix="bridge-test-")
os.environ["AI_BRIDGE_STATE"] = _SANDBOX

import chats  # noqa: E402
import protocol as P  # noqa: E402

assert str(P.STATE) == _SANDBOX, "protocol must use the sandbox state dir"

PROJ_A = {"id": "g-p-aaa", "short_url": "g-p-aaa-school", "display": {"name": "SCHOOL"}}
PROJ_B = {"id": "g-p-bbb", "short_url": "g-p-bbb-shelms", "display": {"name": "SHELMS"}}


def node(nid, parent, role=None, text=None, ctype="text", **kw):
    msg = None
    if role:
        parts = kw.pop("parts", [text] if text is not None else [])
        msg = {"author": {"role": role}, "content": {"content_type": ctype, "parts": parts},
               "recipient": kw.pop("recipient", "all"), "metadata": kw.pop("metadata", {}),
               "create_time": kw.pop("create_time", 1763000000 + len(nid))}
    return nid, {"message": msg, "parent": parent}


THREAD = dict([
    node("root", None),
    node("sys", "root", "system", "hidden system", metadata={"is_visually_hidden_from_conversation": True}),
    node("u1", "sys", "user", "Review my plan", metadata={"attachments": [{"name": "plan.pdf"}]}),
    node("a1call", "u1", "assistant", "search(...)", recipient="web.run"),
    node("t1", "a1call", "tool", "X" * 6000, ctype="multimodal_text"),
    node("a1", "t1", "assistant",
         "It cites citeturn0search0 and entity[\"people\",\"Ada Lovelace\"]."),
    node("a1b", "a1", "assistant", None, ctype="multimodal_text",
         parts=[{"content_type": "image_asset_pointer"}, "Here is a chart."]),
    node("u2old", "a1b", "user", "an edited-away branch"),
    node("u2", "a1b", "user", "Thanks"),
    node("think", "u2", "assistant", "pondering", ctype="thoughts"),
    node("a2", "think", "assistant", "You're welcome"),
])
CONV = {"title": "Plan review", "gizmo_id": "g-p-aaa", "mapping": THREAD, "current_node": "a2"}


class FakeAPI:
    def __init__(self):
        self.calls = []
        self.recent = [
            {"id": "c-1111111111111111111111", "title": "SAD Assignment Review", "update_time": 1763000000},
            {"id": "c-2222222222222222222222", "title": "SAD assignment overview", "update_time": 1763000100},
            {"id": "c-3333333333333333333333", "title": "Motorcycle comparison", "update_time": "2026-11-12T10:00:00Z"},
        ]
        self.search = [{"conversation_id": "c-4444444444444444444444", "title": "Table Tennis History"},
                       {"conversation_id": "c-5555555555555555555555", "title": "Old Docker notes"}]

    def __call__(self, path):
        self.calls.append(path)
        if path.startswith("/backend-api/gizmos/snorlax/sidebar"):
            if "cursor=" not in path:
                return {"items": [{"gizmo": {"gizmo": PROJ_A}}], "cursor": "page2"}
            return {"items": [{"gizmo": {"gizmo": PROJ_B}}], "cursor": None}
        if path.startswith("/backend-api/gizmos/g-p-bbb/conversations"):
            return {"items": [{"id": "c-6666666666666666666666", "title": "MAIN SHELMS TOPIC"},
                              {"id": "c-7777777777777777777777", "title": "Schema ideas"}], "cursor": None}
        if path.startswith("/backend-api/conversations/search"):
            return {"items": self.search, "cursor": None}
        if path.startswith("/backend-api/conversations?"):
            return {"items": self.recent, "total": len(self.recent)}
        if path.startswith("/backend-api/conversation/"):
            cid = path.rsplit("/", 1)[1]
            return {**CONV, "gizmo_id": "g-p-bbb" if cid.startswith("c-5") else CONV["gizmo_id"]}
        raise AssertionError(path)


class TestLibrary(unittest.TestCase):
    def setUp(self):
        self.api = FakeAPI()
        self.lib = chats.Library(self.api)

    def test_projects_follow_cursor(self):
        names = [p["name"] for p in self.lib.projects()]
        self.assertEqual(names, ["SCHOOL", "SHELMS"])
        self.assertEqual(self.lib.projects()[1]["url"], "https://chatgpt.com/g/g-p-bbb-shelms/project")

    def test_project_list_cached_across_jobs(self):
        cache = {}
        chats.Library(self.api, cache).project("SHELMS")
        chats.Library(self.api, cache).project("school")
        sidebar = [c for c in self.api.calls if "snorlax" in c]
        self.assertEqual(len(sidebar), 2)  # 2 pages, fetched once in total
        with self.assertRaises(chats.Ambiguous):
            chats.Library(self.api, cache).project("nope")  # unknown → one refresh
        self.assertEqual(len([c for c in self.api.calls if "snorlax" in c]), 4)

    def test_project_match_case_insensitive(self):
        self.assertEqual(self.lib.project("shelms")["id"], "g-p-bbb")
        with self.assertRaises(chats.Ambiguous) as cm:
            self.lib.project("S")  # substring of both
        self.assertEqual(len(cm.exception.candidates), 2)

    def test_find_exact_beats_substring(self):
        hit = self.lib.find("sad assignment review")
        self.assertEqual(hit["id"], "c-1111111111111111111111")

    def test_find_ambiguous_lists_candidates(self):
        with self.assertRaises(chats.Ambiguous) as cm:
            self.lib.find("assignment")
        report = cm.exception.report()
        self.assertIn("SAD Assignment Review", report)
        self.assertIn("SAD assignment overview", report)

    def test_semantic_search_hits_are_only_suggestions(self):
        with self.assertRaises(chats.Ambiguous) as cm:
            self.lib.find("PONG")  # server returns "Table Tennis" — not a title match
        self.assertIn("Table Tennis History", cm.exception.report())

    def test_find_via_search_gets_project_url(self):
        hit = self.lib.find("docker notes")
        self.assertEqual(hit["url"], "https://chatgpt.com/g/g-p-bbb-shelms/c/c-5555555555555555555555")

    def test_find_in_project(self):
        hit = self.lib.find("main shelms", "SHELMS")
        self.assertEqual(hit["url"], "https://chatgpt.com/g/g-p-bbb-shelms/c/c-6666666666666666666666")
        # Scoped to the project: never falls back to the global recent list.
        self.assertFalse(any(c.startswith("/backend-api/conversations?") for c in self.api.calls))

    def test_transcript_filters_and_formats(self):
        t = self.lib.transcript("c-1111111111111111111111")
        self.assertTrue(t.startswith("# Plan review\n\nhttps://chatgpt.com/g/g-p-aaa-school/c/"))
        self.assertIn("project: SCHOOL · showing 4 of 4 messages", t)
        for gone in ("hidden system", "search(...)", "XXXX", "pondering", "edited-away", ""):
            self.assertNotIn(gone, t)
        self.assertIn("[attached: plan.pdf]", t)
        self.assertIn("It cites  and Ada Lovelace.", t)
        self.assertIn("[image]\n\nHere is a chart.", t)  # merged into the same ChatGPT block
        self.assertEqual(t.count("──── ChatGPT"), 2)
        self.assertRegex(t, r"──── You · \d+ \w{3}, \d+:\d\d [AP]M ────")

    def test_transcript_last(self):
        t = self.lib.transcript("c-1111111111111111111111", last=2)
        self.assertIn("showing 2 of 4 messages", t)
        self.assertNotIn("Review my plan", t)

    def test_last_assistant(self):
        self.assertEqual(self.lib.last_assistant("c-1111111111111111111111"), "You're welcome")

    def test_conv_id_from_url(self):
        u = "https://chatgpt.com/g/g-p-6a91-x/c/00000000-0000-0000-0000-000000000000"
        self.assertEqual(chats.conv_id_from_url(u), "00000000-0000-0000-0000-000000000000")
        self.assertIsNone(chats.conv_id_from_url("https://chatgpt.com/"))


class TestProtocol(unittest.TestCase):
    def test_roundtrip_with_awkward_values(self):
        f = {"id": "x", "find": 'SAD --> "review" {draft}', "project": "RUN(learn project)", "last": 3}
        text = P.render(f, "body\n```\ncode\n```")
        fields, body = P.parse(text)
        self.assertEqual(fields, f)
        self.assertEqual(body, "body\n```\ncode\n```\n")
        self.assertEqual(text.count("-->"), 1)

    def test_no_header_is_plain(self):
        self.assertEqual(P.parse("just a prompt"), ({}, "just a prompt"))

    def test_read_job_with_empty_body_is_picked_up(self):
        import bridge
        P.write_atomic(P.INBOX, P.render({"id": "r1", "action": "read", "url": "u"}, ""))
        self.assertEqual(bridge.next_job(None)[0]["id"], "r1")
        P.write_atomic(P.INBOX, P.render({"id": "s1", "action": "send"}, ""))
        self.assertIsNone(bridge.next_job(None))

    def test_answered_unparsable_inbox_is_not_resent(self):
        # Regression 2026-11-13: an old-format header made the worker re-send
        # a request it had answered before the upgrade.
        import bridge
        P.write_atomic(P.INBOX, "<!-- id: old timeout: 300 -->\nReply with exactly: STILL ALIVE\n")
        P.write_atomic(P.OUTBOX, "<!-- id: old status: ok -->\nSTILL ALIVE\n")
        self.assertIsNone(bridge.next_job(None))
        P.write_atomic(P.INBOX, "a new hand-written prompt\n")  # newer than the outbox
        self.assertEqual(bridge.next_job(None)[1], "a new hand-written prompt")


class TestProviders(unittest.TestCase):
    def setUp(self):
        import bridge
        import providers
        self.bridge, self.providers = bridge, providers

    def _ask_module(self):
        import importlib.util
        from importlib.machinery import SourceFileLoader
        loader = SourceFileLoader("ask_cli", str(ROOT / "ask"))  # no .py suffix
        spec = importlib.util.spec_from_loader("ask_cli", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod

    def test_cli_provider_list_matches_providers_py(self):
        self.assertEqual(set(self._ask_module().PROVIDERS), set(self.providers.PROVIDERS))

    def test_provider_from_command_name(self):
        ask = self._ask_module()
        self.assertEqual(ask.provider_from_name("/x/ask-gemini"), "gemini")
        self.assertEqual(ask.provider_from_name("ask-chatgpt"), "chatgpt")
        self.assertIsNone(ask.provider_from_name("/x/ask"))
        self.assertIsNone(ask.provider_from_name("ask-nope"))
        for link in ("ask-chatgpt", "ask-gemini", "ask-grok"):
            self.assertEqual(os.readlink(ROOT / link), "ask")

    def test_urls_and_chat_detection(self):
        g = self.providers.get("chatgpt")
        self.assertTrue(g.owns("https://chatgpt.com/g/g-p-x/c/00000000-0000-0000-0000-000000000000"))
        self.assertFalse(g.owns("https://gemini.google.com/app"))
        self.assertFalse(g.owns("https://chatgpt.com.evil.example/"))
        self.assertTrue(g.in_chat("https://chatgpt.com/c/00000000-0000-0000-0000-000000000000"))
        self.assertFalse(g.in_chat("https://chatgpt.com/"))

    def test_every_provider_has_the_selectors_the_worker_uses(self):
        for p in self.providers.PROVIDERS.values():
            if p.selectors is None:
                continue
            for key in ("prompt", "send", "stop", "assistant", "login"):
                self.assertTrue(p.selectors.get(key), f"{p.name} lacks {key}")
            self.assertTrue(p.owns(p.url), f"{p.name} start URL not on its own host")

    def test_job_validation(self):
        jp, BE = self.bridge.job_provider, self.bridge.BridgeError
        self.assertEqual(jp({"provider": "chatgpt", "action": "read"})[1], "read")
        self.assertEqual(jp({})[0].name, "chatgpt")  # hand-written inbox
        with self.assertRaisesRegex(BE, "unknown provider"):
            jp({"provider": "claude"})
        with self.assertRaisesRegex(BE, "only works with ChatGPT"):
            jp({"provider": "grok", "action": "read"})
        with self.assertRaisesRegex(BE, "only works with ChatGPT"):
            jp({"provider": "gemini", "find": "x"})
        unset = [p for p in self.providers.PROVIDERS.values() if p.selectors is None]
        for p in unset:  # until set up, a plain send says how to set it up
            with self.assertRaisesRegex(BE, "isn't set up yet"):
                jp({"provider": p.name})


class TestWidgets(unittest.TestCase):
    # Excerpt of a real ChatGPT reply (2026-11-18, "what are the zodiac signs").
    REPLY = (
        "## The 12 Zodiac Signs\n\n"
        "<box gap={3}>\n"
        "  <row align=center gap={3}>\n"
        '    <AsyncImage query="Aries zodiac sign golden ram" aspectRatio="1:1" maxWidth="76px"/>\n'
        '    <box flex="1" gap={1}>\n'
        "      **1. Aries (♈)**\n\n"
        "      March 21 – April 19\n\n"
        '      <text color="secondary" size="sm">The Ram • Fire</text>\n'
        "    </box>\n"
        "  </row>\n"
        "</box>\n\n"
        "| Element | Signs |\n|---|---|\n| 🔥 Fire | Aries, Leo, Sagittarius |")

    def test_tags_go_content_stays(self):
        self.assertEqual(chats.strip_widgets(self.REPLY), (
            "## The 12 Zodiac Signs\n\n**1. Aries (♈)**\n\nMarch 21 – April 19\n\n"
            "The Ram • Fire\n\n| Element | Signs |\n|---|---|\n| 🔥 Fire | Aries, Leo, Sagittarius |"))

    def test_code_fences_and_unknown_tags_untouched(self):
        text = "Use:\n\n```jsx\n<box gap={3}>\n  <text>hi</text>\n</box>\n```\n\nand <kbd>Ctrl</kbd>."
        self.assertEqual(chats.strip_widgets(text), text)

    def test_only_assistant_text_is_cleaned(self):
        conv = {"current_node": "b", "mapping": dict([
            node("a", None, "user", "<box>\nmine\n</box>"),
            node("b", "a", "assistant", "<box>\n  theirs\n</box>")])}
        self.assertEqual([t for _, t, _ in chats.visible_messages(conv)],
                         ["<box>\nmine\n</box>", "theirs"])


if __name__ == "__main__":
    unittest.main()
