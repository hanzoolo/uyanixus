"""Offline tests for the app's pure parts: stream parser, Markdown, store.
Run: cd app && python3 -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import events  # noqa: E402
import markdown  # noqa: E402
import store  # noqa: E402


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as fh:
        return fh.read().splitlines()


def run(lines):
    p = events.Parser()
    out = []
    for ln in lines:
        out += p.feed_line(ln if isinstance(ln, str) else json.dumps(ln))
    return p, out


def kinds(evs, kind):
    return [e for e in evs if e.kind == kind]


class ProbeStream(unittest.TestCase):
    """The real recording: echo allowed, `ls /` denied, an interjection mid-turn."""

    def setUp(self):
        self.p, self.ev = run(fixture("probe-haiku.jsonl"))

    def test_session(self):
        s = kinds(self.ev, "session")[0]
        self.assertEqual(s["session_id"], "9ce1b6f6-2169-4c0c-b544-485586147a89")
        self.assertEqual(s["model"], "claude-haiku-5-5")

    def test_text_carries_the_model(self):
        for kind in ("text", "text_delta"):
            self.assertEqual({e["model"] for e in kinds(self.ev, kind)}, {"claude-haiku-5-5"})

    def test_tool_calls_and_results_pair_up(self):
        calls = kinds(self.ev, "tool_call")
        self.assertEqual([c["summary"] for c in calls], ["echo hello-probe", "ls /"])
        res = {r["id"]: r for r in kinds(self.ev, "tool_result")}
        self.assertTrue(res[calls[0]["id"]]["ok"])
        self.assertEqual(res[calls[0]["id"]]["stdout"], "hello-probe")
        self.assertFalse(res[calls[1]["id"]]["ok"])

    def test_denied(self):
        d = kinds(self.ev, "denied")
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["tool"], "Bash")
        self.assertEqual(d[0]["input"]["command"], "ls /")

    def test_streamed_text_matches_final_key(self):
        deltas = kinds(self.ev, "text_delta")
        final = kinds(self.ev, "text")
        self.assertEqual(len(final), 1)
        self.assertTrue(deltas)
        self.assertEqual({d["key"] for d in deltas}, {final[0]["key"]})
        self.assertEqual("".join(d["text"] for d in deltas), final[0]["text"])
        self.assertIn("INTERJECT", final[0]["text"])       # the mid-turn message got through

    def test_turn_end(self):
        t = kinds(self.ev, "turn_end")[0]
        self.assertTrue(t["ok"])
        self.assertGreater(t["cost"], 0)
        self.assertGreater(t["tokens_in"], 0)
        self.assertGreater(t["context"], 0)                 # the last call's size, from message_start
        self.assertLessEqual(t["context"], t["tokens_in"])  # tokens_in sums every call of the turn

    def test_compaction(self):
        p, ev = run([{"type": "stream_event", "event": {"type": "message_start", "message": {
                         "model": "m", "usage": {"input_tokens": 2, "cache_read_input_tokens": 130000}}}},
                     {"type": "system", "subtype": "compact_boundary",
                      "compact_metadata": {"trigger": "auto", "pre_tokens": 130002}},
                     {"type": "stream_event", "event": {"type": "message_start", "message": {
                         "model": "m", "usage": {"input_tokens": 2, "cache_creation_input_tokens": 9000}}}},
                     {"type": "result", "subtype": "success", "usage": {}}])
        c = kinds(ev, "compacted")[0]
        self.assertEqual((c["trigger"], c["before"]), ("auto", 130002))
        self.assertEqual(kinds(ev, "turn_end")[0]["context"], 9002)

    def test_limits(self):
        lim = kinds(self.ev, "limits")[0]
        self.assertAlmostEqual(lim["five_hour"], 0.51)
        self.assertEqual((lim["five_hour_resets"], lim["seven_day_resets"]), (1794999600, 1795096800))
        self.assertAlmostEqual(lim["seven_day"], 0.42)

    def test_no_ask_events_for_plain_bash(self):
        self.assertFalse(kinds(self.ev, "ask_sent") + kinds(self.ev, "ask_reply"))


class InterruptStream(unittest.TestCase):
    """Real recording: Stop (control_request interrupt) mid-text, then the same process answers."""

    def test_stopped_turn_then_next(self):
        _, ev = run(fixture("interrupt-haiku.jsonl"))
        ends = kinds(ev, "turn_end")
        self.assertEqual(len(ends), 2)
        self.assertTrue(ends[0]["stopped"])
        self.assertIsNone(ends[0]["error"])
        self.assertTrue(ends[1]["ok"])
        self.assertEqual(kinds(ev, "text")[-1]["text"], "STILL-ALIVE")


def _ask_stream(command, stdout, stderr, is_error=False):
    tid = "toolu_ask1"
    return [
        {"type": "system", "subtype": "init", "session_id": "s1", "model": "m"},
        {"type": "assistant", "message": {"id": "msg1", "content": [
            {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command}}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": tid, "content": stdout, "is_error": is_error}]},
         "tool_use_result": {"stdout": stdout, "stderr": stderr}},
    ]


class AskCalls(unittest.TestCase):
    def test_plain_prompt(self):
        _, ev = run(_ask_stream('~/development/ai-bridge/ask-gemini "Draw a cat?"', "A cat.",
                                "[ask-gemini] conversation: https://gemini.google.com/app/abc"))
        sent, reply = kinds(ev, "ask_sent")[0], kinds(ev, "ask_reply")[0]
        self.assertEqual((sent["model"], sent["prompt"]), ("gemini", "Draw a cat?"))
        self.assertEqual(reply["text"], "A cat.")
        self.assertEqual(reply["url"], "https://gemini.google.com/app/abc")

    def test_merged_output_drops_link_line(self):
        # Live shape (2026-11-18): no tool_use_result, stderr merged ahead of the reply.
        s = _ask_stream("ask-gemini hi", "", "")
        s[2]["message"]["content"][0]["content"] = (
            "[ask-gemini] conversation: https://gemini.google.com/app/abc\nA reply.\n\n**More**")
        del s[2]["tool_use_result"]
        reply = kinds(run(s)[1], "ask_reply")[0]
        self.assertEqual(reply["text"], "A reply.\n\n**More**")
        self.assertEqual(reply["url"], "https://gemini.google.com/app/abc")

    def test_heredoc_and_url(self):
        cmd = ("~/development/ai-bridge/ask-chatgpt --url https://chatgpt.com/c/x <<'EOF'\n"
               "Line one\n  indented \"quote\"\nEOF")
        a = events.parse_ask(cmd)
        self.assertEqual(a["model"], "chatgpt")
        self.assertEqual(a["url"], "https://chatgpt.com/c/x")
        self.assertEqual(a["prompt"], "Line one\n  indented \"quote\"")

    def test_read_mode_and_chain(self):
        a = events.parse_ask("cd /tmp && /home/u/development/ai-bridge/ask-chatgpt --read --find 'My chat' --last 2 ; echo done")
        self.assertEqual((a["mode"], a["find"], a["prompt"]), ("read", "My chat", None))

    def test_not_an_ask(self):
        self.assertIsNone(events.parse_ask("echo task-gemini"))
        self.assertIsNone(events.parse_ask("cat ask-grok.md"))

    def test_error_reply(self):
        _, ev = run(_ask_stream("ask-grok hi", "", "Grok refused: Free tier limit reached", True))
        r = kinds(ev, "ask_reply")[0]
        self.assertFalse(r["ok"])
        self.assertEqual(r["model"], "grok")

    def test_denied_ask_has_no_reply(self):
        # Live 2026-11-18: a chained ask-chatgpt was refused; its refusal text must not
        # become a "ChatGPT" reply.
        s = _ask_stream("~/development/ai-bridge/ask-chatgpt --projects; echo x", "", "", True)
        s.insert(2, {"type": "system", "subtype": "permission_denied", "tool_name": "Bash",
                     "tool_use_id": "toolu_ask1", "decision_reason": "no approval surface"})
        s[3]["message"]["content"][0]["content"] = "Permission for this tool use was denied."
        del s[3]["tool_use_result"]
        _, ev = run(s)
        self.assertEqual(len(kinds(ev, "ask_sent")), 1)
        self.assertEqual(len(kinds(ev, "denied")), 1)
        self.assertEqual(kinds(ev, "ask_reply"), [])
        self.assertFalse(kinds(ev, "tool_result")[0]["ok"])


class Markdown(unittest.TestCase):
    def test_reply_from_grok_check(self):
        md = "### Files\n\n```bash\nls -la\n```\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |"
        b = markdown.blocks(md)
        self.assertEqual([x[0] for x in b], ["heading", "code", "table"])
        self.assertEqual(b[1][1:], ("bash", "ls -la"))
        self.assertEqual(b[2][1], [["A", "B"], ["1", "2"], ["3", "4"]])

    def test_inline_escapes_then_formats(self):
        self.assertEqual(markdown.inline("a <b> & **bold** `x<y>` *it*"),
                         "a &lt;b&gt; &amp; <b>bold</b> <tt>x&lt;y&gt;</tt> <i>it</i>")

    def test_links_and_snake_case(self):
        self.assertEqual(markdown.inline("see [docs](https://x.io/a_b) for snake_case_name"),
                         'see <a href="https://x.io/a_b">docs</a> for snake_case_name')
        self.assertIn('<a href="https://e.com/p">', markdown.inline("go https://e.com/p."))

    def test_lists_nested_and_numbered(self):
        b = markdown.blocks("- one\n  - two\n1. first\n   wrapped")
        self.assertEqual(b[0][0], "list")
        self.assertEqual(b[0][1][:2], [(0, "•", "one"), (1, "•", "two")])
        self.assertEqual(b[0][1][2], (0, "1.", "first wrapped"))

    def test_unclosed_fence_keeps_text(self):
        b = markdown.blocks("```python\nprint(1)")
        self.assertEqual(b, [("code", "python", "print(1)")])

    def test_hard_wrapped_paragraph_reflows(self):
        long1 = "The question was what to add to UYANIXUS (the bridge, the discussion desk and"
        long2 = "the GTK app) that would actually help me, not just make the system bigger."
        (kind, text), = markdown.blocks(long1 + "\n" + long2)
        self.assertEqual(kind, "para")
        self.assertNotIn("\n", text)                                  # one flowing paragraph
        short = markdown.blocks("**Aries**\nMarch 21 – April 19")[0][1]
        self.assertIn("\n", short)                                    # short lines keep their break
        hard = markdown.blocks(long1 + "  \n" + long2)[0][1]
        self.assertIn("\n", hard)                                     # two trailing spaces: a break

    def test_quote_and_rule(self):
        self.assertEqual([x[0] for x in markdown.blocks("> a\n> b\n\n---\n\ntext")],
                         ["quote", "rule", "para"])


class StructuredReplies(unittest.TestCase):
    """Callouts, stances, options, answer chips, highlights, checklists (2026-11-28)."""

    def test_callout_kinds_tones_and_titles(self):
        (k, kind, tone, glyph, fold, title, inner), = markdown.blocks("> [!decision] Use **SQLite**\n> one file")
        self.assertEqual((k, kind, tone, glyph, fold), ("callout", "decision", "amber", "◆", ""))
        self.assertEqual(title, "Use <b>SQLite</b>")
        self.assertEqual(inner, [("para", "one file")])
        self.assertEqual(markdown.blocks("> [!WARNING]\n> careful")[0][2:6], ("red", "!", "", "Warning"))
        self.assertEqual(markdown.blocks("> [!tip]\n> x")[0][2], "green")
        # Obsidian aliases and an unknown kind (a grey card titled after itself)
        self.assertEqual(markdown.blocks("> [!tldr]\n> x")[0][5], "Summary")
        self.assertEqual(markdown.blocks("> [!my-thing]\n> x")[0][2:6], ("grey", "•", "", "My thing"))
        # a plain quote stays a quote; [!x] later in a line is no callout
        self.assertEqual(markdown.blocks("> just a quote [!tip]")[0][0], "quote")

    def test_folded_and_nested_blocks(self):
        b = markdown.blocks("> [!note]- Why?\n> - one\n> - two\n>\n> ```py\n> x = 1\n> ```")[0]
        self.assertEqual((b[1], b[4], b[5]), ("note", "-", "Why?"))
        self.assertEqual([x[0] for x in b[6]], ["list", "code"])
        self.assertEqual(markdown.blocks("> [!idea]+ Open\n> x")[0][4], "+")

    def test_stances_stay_separate_blocks(self):
        b = markdown.blocks("> [!stance] ChatGPT\n> JSON\n\n> [!stance] Claude\n> SQLite")
        self.assertEqual([(x[0], x[1], x[5]) for x in b],
                         [("callout", "stance", "ChatGPT"), ("callout", "stance", "Claude")])

    def test_options_letters(self):
        (k, title, intro, opts), = markdown.blocks(
            "> [!options] Which?\n> Pick one.\n> - **A** — SQLite now\n> - **B.** JSON `later`\n"
            "> - C) third\n> - no letter\n>   wrapped")
        self.assertEqual((k, title, intro), ("options", "Which?", "Pick one."))
        self.assertEqual([(o[0], o[2]) for o in opts],
                         [("A", "SQLite now"), ("B", "JSON later"), ("C", "third"), ("D", "no letter wrapped")])
        self.assertEqual(opts[1][1], "JSON <tt>later</tt>")
        self.assertEqual(markdown.blocks("> [!options]\n> - x")[0][1], "Options")

    def test_ask_answers(self):
        (k, title, intro, answers), = markdown.blocks("> [!ask] Keep it?\n> - Yes, **keep** it\n> - No")
        self.assertEqual((k, title, intro), ("ask", "Keep it?", ""))
        self.assertEqual(answers, [("Yes, <b>keep</b> it", "Yes, keep it"), ("No", "No")])
        self.assertEqual(markdown.blocks("> [!ask]\n> Which one?")[0][1:3], ("Your call", "Which one?"))

    def test_highlight_is_escaped_and_strict(self):
        self.assertEqual(markdown.inline("a ==<key>== b"),
                         f'a <span background="{markdown.MARK_BG}" bgalpha="30%">&lt;key&gt;</span> b')
        self.assertEqual(markdown.inline("x == y == z"), "x == y == z")       # comparisons stay text
        self.assertEqual(markdown.inline("`a ==b==`"), "<tt>a ==b==</tt>")
        self.assertEqual(markdown.plain("**A** [docs](https://x.io) `c` ==d=="), "A docs c d")

    def test_checklist(self):
        (k, items), = markdown.blocks("- [ ] todo\n- [x] done\n- [link] stays\n1. [ ] numbered")
        self.assertEqual([i[1:] for i in items],
                         [("☐", "todo"), ("☑", "done"), ("•", "[link] stays"), ("1.", "[ ] numbered")])


class ModelPick(unittest.TestCase):
    def test_pretty_model(self):
        import config
        self.assertEqual([config.pretty_model(m) for m in
                          ("claude-sonnet-5-5", "claude-fable-5-2", "opus", "gpt-x", None)],
                         ["Sonnet 5.5", "Fable 5.2", "Opus 5.5", "gpt-x", ""])

    def test_argv_flags(self):
        import config
        a = config.claude_argv(resume="sid", model="sonnet", effort="high")
        self.assertEqual(a[a.index("--model"):a.index("--model") + 4], ["--model", "sonnet", "--effort", "high"])
        self.assertIn("--resume", a)
        d = config.claude_argv(model="opus", effort="default")
        self.assertNotIn("--effort", d)                     # "default": the CLI's own default
        self.assertNotIn("--model", config.claude_argv())

    def test_all_models(self):
        """2026-11-27: every model the CLI serves; aliases first (saved picks), ids unique,
        labels right, and an effort the model doesn't take never reaches --effort."""
        import config
        ids = [m for m, _l in config.CLAUDE_MODELS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[:4], ["opus", "sonnet", "haiku", "fable"])
        self.assertTrue(all(m.startswith("claude-") for m in ids[4:]))
        self.assertEqual([config.pretty_model(m) for m in ids[4:]],
                         ["Opus 5", "Opus 4.8", "Opus 4.7", "Opus 4.6", "Sonnet 5", "Sonnet 4.6", "Haiku 4.5"])
        self.assertEqual(config.pretty_model("fable"), "Fable 5.2")        # the "· usage credits" stays in the list
        self.assertEqual(config.pretty_model("claude-haiku-4-5-20251001"), "Haiku 4.5")
        self.assertEqual(config.efforts("claude-haiku-4-5"), ["default"])
        self.assertNotIn("xhigh", config.efforts("claude-opus-4-6"))
        self.assertEqual(config.efforts("claude-opus-4-8"), config.EFFORTS)
        self.assertNotIn("--effort", config.claude_argv(model="claude-haiku-4-5", effort="high"))
        self.assertNotIn("--effort", config.claude_argv(model="claude-sonnet-4-6", effort="xhigh"))
        a = config.claude_argv(model="claude-opus-4-8", effort="xhigh")
        self.assertEqual(a[a.index("--model"):a.index("--model") + 4],
                         ["--model", "claude-opus-4-8", "--effort", "xhigh"])

    def test_argv_lean(self):
        """Token diet: no skill listing, only the built-ins the desk uses, compaction on — and
        the flags sit before --allowedTools (it takes every word after it)."""
        import config
        for a in (config.claude_argv(), config.claude_argv(build={"work": "/tmp/w", "live": []})):
            self.assertIn("--disable-slash-commands", a)
            self.assertEqual(a[a.index("--tools") + 1], "Bash,Read,Edit,Write,Glob,Grep")
            self.assertEqual(a[a.index("--autocompact") + 1], str(config.autocompact()))
            self.assertGreaterEqual(config.AUTOCOMPACT, 100_000)        # the CLI's minimum
            self.assertLess(a.index("--autocompact"), a.index("--allowedTools"))
        self.assertEqual(config.DEFAULT_PICK["model"], "sonnet")
        self.assertIn(config.BUILD_MODEL, [m for m, _l in config.CLAUDE_MODELS])

    def test_build_prompt_matches_the_ask_setting(self):
        import config
        real = config.build_auto_allow
        try:
            for auto, says in ((True, "Nothing asks for approval"), (False, "wait for the user's OK")):
                config.build_auto_allow = lambda v=auto: v
                a = config.claude_argv(build={"work": "/tmp/w", "live": []})
                prompt = a[a.index("--append-system-prompt") + 1]
                self.assertIn(says, prompt)
                self.assertNotIn("{approval}", prompt)
        finally:
            config.build_auto_allow = real


class AppTools(unittest.TestCase):
    """uyanixus_mcp.py: the tools Claude uses to tell the app about decisions and the plan."""

    def test_argv_loads_the_server_alone(self):
        import config
        a = config.claude_argv()
        cfg = json.loads(a[a.index("--mcp-config") + 1])
        self.assertEqual(cfg["mcpServers"]["uyanixus"]["args"], [config.MCP_SERVER])
        self.assertTrue(os.path.exists(config.MCP_SERVER))
        self.assertIn("--strict-mcp-config", a)              # the user's other MCP servers stay out
        allowed = a[a.index("--allowedTools") + 1:]
        for t in ("record_decision", "propose_finalize", "set_plan", "suggest_model"):
            self.assertIn("mcp__uyanixus__" + t, allowed)

    def test_server_over_stdio(self):
        import subprocess
        import config
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "record_decision", "arguments": {"decision": "x", "proposed_by": "user"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "rm_rf", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 5, "method": "resources/list"}]
        p = subprocess.run([sys.executable, config.MCP_SERVER], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                           capture_output=True, text=True, timeout=10)
        got = {r["id"]: r for r in map(json.loads, p.stdout.splitlines())}
        self.assertEqual(sorted(got), [1, 2, 3, 4, 5])                    # no reply to the notification
        self.assertEqual(got[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", got[1]["result"]["capabilities"])
        self.assertEqual([t["name"] for t in got[2]["result"]["tools"]],
                         ["record_decision", "propose_finalize", "set_plan", "add_project", "screenshot",
                          "plan_step", "suggest_model", "set_research_brief"])
        self.assertEqual(got[3]["result"]["content"][0]["text"], "Recorded.")
        self.assertIn("error", got[4])
        self.assertEqual(got[5]["error"]["code"], -32601)


class ProjectTests(unittest.TestCase):
    """projects.py: the registry, suggestions, monitoring by git, Claude's read access."""

    def setUp(self):
        import projects
        self.p = projects
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_then_round_trip(self):
        reg = self.p.Projects(self.tmp.name)
        self.assertEqual(sorted(reg.items), sorted(self.p.DEFAULTS))     # the user's four, first run
        folder = os.path.join(self.tmp.name, "thing")
        os.makedirs(folder)
        slug = reg.add("My Thing!", [folder])
        self.assertEqual(slug, "my-thing")
        self.assertEqual(reg.add("Again", [folder]), "my-thing")         # same folder: same project
        again = self.p.Projects(self.tmp.name)                           # reloaded, no defaults re-added
        self.assertEqual(again.get("my-thing")["folders"], [folder])
        again.remove("dashboard")
        self.assertNotIn("dashboard", self.p.Projects(self.tmp.name).items)
        if os.path.isdir(self.p.SUGGESTED["dashboard"]["folders"][0]):   # offered again once removed
            self.assertIn("dashboard", [s for s, _e in again.suggestions()])

    def test_suggestions_skip_added(self):
        reg = self.p.Projects(self.tmp.name)
        names = [s for s, _e in reg.suggestions()]
        for s in self.p.DEFAULTS:
            self.assertNotIn(s, names)

    def test_changes_since_brief(self):
        import subprocess
        repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(os.path.join(repo, "tool"))
        git = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, check=True,  # noqa: E731
                                        env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
        git("init", "-q")
        for name in ("a.py", "b.py"):
            with open(os.path.join(repo, "tool", name), "w") as fh:
                fh.write("x\n")
            git("add", ".")
            git("commit", "-qm", name)
            if name == "a.py":
                first = self.p.head(os.path.join(repo, "tool"))
        proj = {"name": "T", "folders": [os.path.join(repo, "tool")], "docs": [], "brief_commit": first}
        ch = self.p.changes_since(proj)
        self.assertEqual(ch["commits"], 1)
        self.assertEqual(ch["files"], [os.path.join(repo, "tool", "b.py")])
        self.assertIsNone(self.p.changes_since(dict(proj, brief_commit=None)))   # no brief yet
        self.assertIsNone(self.p.head(self.tmp.name))                            # no git there
        block = self.p.context_block("t", proj, ch)
        self.assertIn("[Project: T. Brief: none yet", block)
        self.assertIn("Since the brief: 1 commit(s)", block)

    def test_claude_may_read_the_project(self):
        import config
        folder = os.path.join(self.tmp.name, "proj")
        os.makedirs(folder)
        proj = {"name": "P", "folders": [folder, os.path.join(self.tmp.name, "planned-not-there")],
                "docs": [os.path.join(config.VAULT, "arch-linux", "dotfiles", "x.md")]}
        a = config.claude_argv(project=proj)
        self.assertIn(folder, a[a.index("--add-dir"):a.index("--append-system-prompt")])
        allowed = a[a.index("--allowedTools") + 1:]
        self.assertIn(f"Read(/{folder}/**)", allowed)                     # absolute: double slash
        self.assertFalse(any("planned-not-there" in x for x in a))       # a missing dir isn't passed
        self.assertFalse(any(x.startswith(("Write(/" + folder, "Edit(/" + folder, "Write(" + folder,
                                           "Edit(" + folder)) for x in allowed))
        self.assertNotIn(f"Read(/{folder}/**)", config.claude_argv())


class ImageParsing(unittest.TestCase):
    def test_ask_with_images(self):
        a = events.parse_ask('~/development/ai-bridge/ask-gemini --image /tmp/a.png -i ~/b.jpg '
                             '--url https://g/app/1 "how does this look?"')
        self.assertEqual(a["images"], ["/tmp/a.png", os.path.expanduser("~/b.jpg")])
        self.assertEqual(a["prompt"], "how does this look?")
        self.assertEqual(a["url"], "https://g/app/1")
        self.assertEqual(events.parse_ask('ask-chatgpt --image=/x/y.png hi')["images"], ["/x/y.png"])
        self.assertEqual(events.parse_ask("ask-grok hi")["images"], [])

    def test_markdown_image_lines(self):
        b = markdown.blocks("Here it is.\n\n![image](/home/u/.local/share/ai-bridge/images/x-1.png)\n\nNice?")
        self.assertEqual([x[0] for x in b], ["para", "image", "para"])
        self.assertEqual(b[1][1], "/home/u/.local/share/ai-bridge/images/x-1.png")
        self.assertEqual(markdown.blocks("![a](~/p.png)")[0][1], os.path.expanduser("~/p.png"))
        kinds = [x[0] for x in markdown.blocks("see ![x](/a.png) inline, and ![[attachments/a.png]]")]
        self.assertEqual(kinds, ["para"])                 # only whole-line local images

    def test_reply_image_lines_not_in_reply_text(self):
        self.assertEqual(events._ASK_LINK_LINE.sub("", "Red\n[ask-gemini] image: /a.png\n"
                                                       "[ask-gemini] conversation: https://g/1\n"), "Red\n")

    def test_claude_may_read_images(self):
        import config
        a = config.claude_argv()
        dirs = a[a.index("--add-dir"):a.index("--append-system-prompt")]
        self.assertIn(config.IMAGES, dirs)
        self.assertIn(config.BRIDGE_IMAGES, dirs)
        allowed = a[a.index("--allowedTools") + 1:]
        for want in (f"Read(/{config.IMAGES}/**)", f"Read(/{config.BRIDGE_IMAGES}/**)", "mcp__uyanixus__screenshot"):
            self.assertIn(want, allowed)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = store.Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_is_not_saved_until_used(self):
        c = self.s.new()
        self.assertEqual(self.s.list(), [])
        c.record("user", {"text": "hi"})
        self.assertEqual([x.id for x in self.s.list()], [c.id])

    def test_rename(self):
        c = self.s.new()
        c.record("user", {"text": "hi"})
        self.assertTrue(c.rename("  My   title "))
        self.assertEqual(self.s.get(c.id).title, "My title")       # whitespace folded, saved
        self.assertFalse(c.rename("   "))                            # empty: refused, title kept
        self.assertEqual(self.s.get(c.id).title, "My title")

    def test_trash_moves_conversation_build_and_images(self):
        c = self.s.new()
        c.update(title="Old one")
        root = self.tmp.name
        other = self.s.new()
        other.update(title="Keep me")
        build = os.path.join(root, "builds", c.id)
        images = os.path.join(root, "images", c.id)
        for d in (build, images):
            os.makedirs(d)
            open(os.path.join(d, "f"), "w").close()
        keep_img = os.path.join(root, "images", "shots")
        os.makedirs(keep_img)
        dest = self.s.trash(c.id, extra=[("build", build), ("images", images),
                                         ("missing", os.path.join(root, "nope"))])
        self.assertTrue(dest.startswith(os.path.join(root, "trash", c.id + "-")))
        self.assertEqual([x.id for x in self.s.list()], [other.id])          # gone from the list
        for name in ("conversation/meta.json", "build/f", "images/f", "trashed.json"):
            self.assertTrue(os.path.exists(os.path.join(dest, name)), name)
        self.assertFalse(os.path.exists(os.path.join(dest, "missing")))
        self.assertFalse(os.path.exists(build) or os.path.exists(images))   # moved, not copied
        self.assertTrue(os.path.isdir(keep_img))                            # neighbours untouched
        with open(os.path.join(dest, "trashed.json")) as fh:
            info = json.load(fh)
        self.assertEqual((info["id"], info["title"]), (c.id, "Old one"))
        self.assertEqual(info["from"]["build"], build)

    def test_trash_refuses_bad_ids(self):
        c = self.s.new()
        c.update(title="x")
        for bad in ("", "..", "../conversations", c.id + "/..", "20260101-000000-abc", "/etc"):
            self.assertIsNone(self.s.trash(bad), bad)
        self.assertIsNone(self.s.trash(self.s.new().id))                    # never saved: nothing to move
        self.assertEqual([x.id for x in self.s.list()], [c.id])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "trash")))

    def test_live_only_kinds_are_not_recorded(self):
        c = self.s.new()
        c.record("text_delta", {"text": "x"})
        c.record("text", {"key": "k", "text": "done"})
        self.assertEqual([k for k, _d, _t in c.events()], ["text"])

    def test_torn_line_is_skipped_and_chats_kept(self):
        c = self.s.new()
        c.record("user", {"text": "a"})
        with open(os.path.join(c.dir, "events.jsonl"), "a") as fh:
            fh.write('{"kind": "user", "da')
        c.set_chat("gemini", "https://g/1")
        again = self.s.get(c.id)
        self.assertEqual(len(list(again.events())), 1)
        self.assertEqual(again.meta["chats"], {"gemini": "https://g/1"})

    def test_newest_first(self):
        a, b = self.s.new(), self.s.new()
        a.record("user", {"text": "a"})
        b.record("user", {"text": "b"})
        a.update(title="A again")
        self.assertEqual([x.id for x in self.s.list()], [a.id, b.id])


if __name__ == "__main__":
    unittest.main()


class BuildArgv(unittest.TestCase):
    def test_build_mode_flags(self):
        import config
        work = "/tmp/uyanixus-build/work"
        a = config.claude_argv(build={"work": work, "copies": [work + "/tool"], "live": ["/home/u/.config/tool"],
                                      "bash": ["python3"]})
        self.assertEqual(a[a.index("--permission-prompts") + 1], "host")
        self.assertEqual(a[a.index("--permission-prompt-tool") + 1], "stdio")
        self.assertIn(work, a[a.index("--add-dir"):a.index("--append-system-prompt")])
        allowed = a[a.index("--allowedTools") + 1:]
        for want in (f"Edit(/{work}/tool/**)", f"Write(/{work}/tool/**)", f"Read(/{work}/**)", "Bash(python3:*)"):
            self.assertIn(want, allowed)
        self.assertNotIn(f"Edit(/{work}/**)", allowed)                     # not the links to live siblings
        self.assertEqual(config.rule_path("/tmp/x"), "//tmp/x")          # Claude Code: absolute = //
        self.assertEqual(config.rule_path("~/x"), "~/x")
        self.assertFalse(any("/home/u/.config" in x for x in allowed if x.startswith(("Edit", "Write"))))   # never live
        prompt = a[a.index("--append-system-prompt") + 1]
        self.assertIn("Build mode is on", prompt)
        self.assertIn("presses Continue", prompt)                         # every step waits (2026-11-25)
        self.assertIn("[Kind: Discussion]", prompt)                       # both kinds' rules
        self.assertIn("Never call set_plan", prompt)
        self.assertNotIn("asks the user", prompt)                         # a build asks nothing
        self.assertNotIn("RUN MODE", prompt)
        self.assertIn("END YOUR TURN", prompt)                            # one step per session
        self.assertIn("## Handoff", prompt)
        rec = config.claude_argv(record="/tmp")                           # the conversation record
        self.assertIn("Read(//tmp/**)", rec)
        self.assertNotIn("Read(//nope/**)", config.claude_argv(record="/nope"))   # only if it exists
        plain = config.claude_argv()
        self.assertEqual(plain[plain.index("--permission-prompts") + 1], "none")
        self.assertNotIn("--permission-prompt-tool", plain)

    def test_permission_request_event(self):
        p = events.Parser()
        evs = p.feed({"type": "control_request", "request_id": "r1", "request": {
            "subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "touch x"},
            "description": "Create x", "blocked_path": "/tmp/x", "tool_use_id": "toolu_1"}})
        self.assertEqual([(e.kind, e["request_id"], e["tool"], e["input"]["command"]) for e in evs],
                         [("ask_permission", "r1", "Bash", "touch x")])
        self.assertEqual(p.feed({"type": "control_request", "request_id": "r2",
                                 "request": {"subtype": "something_else"}}), [])


class RecordLanes(unittest.TestCase):
    """Every record carries its lane (2026-11-22): the conversation's, or the one given."""

    def test_lane_on_every_record(self):
        s = store.Store(tempfile.mkdtemp())
        c = s.new()
        data = {"text": "hi"}
        c.record("user", data)
        c.lane = "build"
        c.record("text", {"text": "step"})
        c.record("direct_sent", {"model": "gemini", "text": "q"}, lane="chat")
        self.assertEqual(data, {"text": "hi"})                    # the caller's dict isn't changed
        got = [(k, d["lane"]) for k, d, _t in c.events()]
        self.assertEqual(got, [("user", "chat"), ("text", "build"), ("direct_sent", "chat")])
