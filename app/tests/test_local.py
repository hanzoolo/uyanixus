"""localchat: the Ollama client against a fake server, and the chats on disk. No GTK, no real Ollama.

  cd app && python3 -m unittest tests.test_local
"""
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import localchat  # noqa: E402


class Fake(http.server.BaseHTTPRequestHandler):
    mode = "ok"
    seen = []           # /api/chat bodies
    calls = []          # (method, path, body) of every other call
    expires = "2026-11-26T15:04:05.123456789+01:00"

    def _pull(self, d):
        if d.get("model") == "nope:1b":
            return self._json({"error": "pull model manifest: file does not exist"}, 500)
        self.send_response(200)
        self.end_headers()
        lines = [{"status": "pulling manifest"}]
        lines += [{"status": "pulling abc", "total": 1000, "completed": c} for c in (0, 400, 1000)]
        lines += [{"status": "verifying sha256 digest"}, {"status": "success"}]
        for i, ln in enumerate(lines):
            self.wfile.write(json.dumps(ln).encode() + b"\n")
            self.wfile.flush()
            if self.mode == "slow" and i == 1:
                time.sleep(5)

    def log_message(self, *a):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tags":
            self._json({"models": [
                {"name": "big:7b", "size": 4_700_000_000, "details": {"parameter_size": "7.6B", "quantization_level": "Q4_K_M"}},
                {"name": "small:3b", "size": 2_500_000_000, "details": {"parameter_size": "3.8B"}}]})
        elif self.path == "/api/ps":
            self._json({"models": [{"name": "small:3b", "size": 3_100_000_000, "context_length": 4096,
                                    "expires_at": Fake.expires}]})
        else:
            self._json({}, 404)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n) or b"{}")
        Fake.calls.append((self.command, self.path, d))
        return d

    def do_DELETE(self):
        d = self._body()
        if d.get("model") == "nope:1b":
            return self._json({"error": "model 'nope:1b' not found"}, 404)
        self._json({})

    def do_POST(self):
        if self.path == "/api/generate":
            self._body()
            return self._json({"model": "x", "done": True, "done_reason": "load"})
        if self.path == "/api/show":
            self._body()
            return self._json({"details": {"family": "phi3", "parameter_size": "3.8B", "quantization_level": "Q4_K_M"},
                               "model_info": {"general.architecture": "phi3", "general.license": "mit",
                                              "phi3.context_length": 131072},
                               "license": "MIT License\n...", "capabilities": ["completion", "tools"]})
        if self.path == "/api/pull":
            return self._pull(self._body())
        n = int(self.headers.get("Content-Length") or 0)
        Fake.seen.append(json.loads(self.rfile.read(n)))
        if self.mode == "missing":
            return self._json({"error": "model 'x' not found"}, 404)
        self.send_response(200)
        self.end_headers()
        for piece in ("Hel", "lo ", "there"):
            self.wfile.write(json.dumps({"message": {"role": "assistant", "content": piece}, "done": False}).encode() + b"\n")
            self.wfile.flush()
            if self.mode == "slow":
                time.sleep(5)
        if self.mode == "midstream_error":
            self.wfile.write(json.dumps({"error": "out of memory"}).encode() + b"\n")
            return
        self.wfile.write(json.dumps({"message": {"content": ""}, "done": True, "eval_count": 20,
                                     "eval_duration": 4_000_000_000}).encode() + b"\n")


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.environ["UYANIXUS_OLLAMA"] = f"127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        os.environ.pop("UYANIXUS_OLLAMA", None)

    def setUp(self):
        Fake.mode, Fake.seen, Fake.calls = "ok", [], []

    def test_models_smallest_first(self):
        ms = localchat.models()
        self.assertEqual([m["name"] for m in ms], ["small:3b", "big:7b"])
        self.assertEqual(ms[1]["quant"], "Q4_K_M")
        self.assertEqual(localchat.loaded(), ["small:3b"])

    def test_stream(self):
        got = []
        r = localchat.Request("small:3b", [{"role": "user", "content": "hi"}], 2048)
        out = r.run(got.append)
        self.assertEqual(got, ["Hel", "lo ", "there"])
        self.assertEqual(out["text"], "Hello there")
        self.assertFalse(out["stopped"])
        self.assertEqual(localchat.speed(out["stats"]), "5.0 tok/s")
        sent = Fake.seen[0]
        self.assertEqual(sent["options"]["num_ctx"], 2048)
        self.assertTrue(sent["stream"])

    def test_error_in_body(self):
        Fake.mode = "missing"
        with self.assertRaisesRegex(localchat.OllamaError, "not found"):
            localchat.Request("x", [{"role": "user", "content": "hi"}]).run(lambda _t: None)

    def test_error_midstream(self):
        Fake.mode = "midstream_error"
        with self.assertRaisesRegex(localchat.OllamaError, "out of memory"):
            localchat.Request("x", [{"role": "user", "content": "hi"}]).run(lambda _t: None)

    def test_cancel_keeps_what_arrived(self):
        Fake.mode = "slow"
        got, res = [], {}
        r = localchat.Request("x", [{"role": "user", "content": "hi"}])

        def work():
            res.update(r.run(got.append))
        t = threading.Thread(target=work)
        t.start()
        for _ in range(100):
            if got:
                break
            time.sleep(0.05)
        r.cancel()
        t.join(3)
        self.assertFalse(t.is_alive(), "cancel must unblock the read")
        self.assertTrue(res["stopped"])
        self.assertEqual(res["text"], "Hel")

    def test_down(self):
        os.environ["UYANIXUS_OLLAMA"] = "127.0.0.1:1"
        try:
            with self.assertRaisesRegex(localchat.OllamaError, "isn't answering"):
                localchat.models()
            self.assertEqual(localchat.loaded(), [])
            with self.assertRaisesRegex(localchat.OllamaError, "isn't answering"):
                localchat.Request("x", [{"role": "user", "content": "hi"}]).run(lambda _t: None)
        finally:
            os.environ["UYANIXUS_OLLAMA"] = f"127.0.0.1:{self.srv.server_address[1]}"


class ControlTests(unittest.TestCase):
    """Memory, unload / warm up, the models manager and the chat options. Fake server only."""

    setUpClass, tearDownClass = ClientTests.setUpClass, ClientTests.tearDownClass

    def setUp(self):
        Fake.mode, Fake.seen, Fake.calls = "ok", [], []

    def test_loaded_info(self):
        (m,) = localchat.loaded_info()
        self.assertEqual((m["name"], m["size"], m["ctx"]), ("small:3b", 3_100_000_000, 4096))
        self.assertAlmostEqual(m["expires"], 1795701845.123456, places=3)    # nanoseconds cut to µs
        self.assertIsNone(localchat._epoch("garbage"))

    def test_until(self):
        self.assertEqual(localchat.until(1000 + 240, now=1000), "unloads in 4 min")
        self.assertEqual(localchat.until(1000 + 30, now=1000), "unloads in 30 s")
        self.assertEqual(localchat.until(1000 + 300 * 365 * 86400, now=1000), "stays loaded")
        self.assertEqual(localchat.until(900, now=1000), "unloading")
        self.assertEqual(localchat.until(None), "")

    def test_keep_alive_value(self):
        self.assertEqual(localchat.keep_alive_value("0"), 0)
        self.assertEqual(localchat.keep_alive_value("-1"), -1)
        self.assertEqual(localchat.keep_alive_value("30m"), "30m")
        self.assertEqual(localchat.keep_alive_value(""), "5m")

    def test_unload_and_warm(self):
        localchat.unload("small:3b")
        localchat.warm("big:7b", "30m")
        self.assertEqual(Fake.calls[0], ("POST", "/api/generate", {"model": "small:3b", "keep_alive": 0, "stream": False}))
        self.assertEqual(Fake.calls[1][2], {"model": "big:7b", "keep_alive": "30m", "stream": False})
        self.assertNotIn("prompt", Fake.calls[1][2])         # warming asks nothing

    def test_delete_named_model_only(self):
        localchat.delete("big:7b")
        self.assertEqual(Fake.calls, [("DELETE", "/api/delete", {"model": "big:7b"})])
        with self.assertRaisesRegex(localchat.OllamaError, "not found"):
            localchat.delete("nope:1b")

    def test_show(self):
        d = localchat.show("small:3b")
        self.assertEqual(d, {"family": "phi3", "params": "3.8B", "quant": "Q4_K_M", "ctx": 131072,
                             "license": "mit", "abilities": ["completion", "tools"]})

    def test_pull_progress(self):
        got = []
        out = localchat.Pull(" small:3b ").run(lambda *a: got.append(a))
        self.assertEqual(out, {"ok": True, "stopped": False})
        self.assertEqual(Fake.calls[0][2], {"model": "small:3b", "stream": True})
        self.assertIn(("pulling abc", 400, 1000), got)
        self.assertEqual(got[-1][0], "success")

    def test_pull_errors(self):
        with self.assertRaisesRegex(localchat.OllamaError, "does not exist"):
            localchat.Pull("nope:1b").run(lambda *a: None)
        with self.assertRaisesRegex(localchat.OllamaError, "isn't a model name"):
            localchat.Pull("rm -rf /").run(lambda *a: None)
        self.assertEqual(len(Fake.calls), 1)                  # a bad name never reaches Ollama

    def test_pull_cancel(self):
        Fake.mode = "slow"
        got, res = [], {}
        p = localchat.Pull("small:3b")
        t = threading.Thread(target=lambda: res.update(p.run(lambda *a: got.append(a))))
        t.start()
        for _ in range(100):
            if len(got) >= 2:
                break
            time.sleep(0.05)
        p.cancel()
        t.join(3)
        self.assertFalse(t.is_alive(), "cancel must unblock the read")
        self.assertEqual(res, {"ok": False, "stopped": True})

    def test_chat_options(self):
        r = localchat.Request("small:3b", [{"role": "user", "content": "hi"}], 2048,
                              keep_alive="0", system="  Answer briefly. ", temperature=0.2)
        r.run(lambda _t: None)
        sent = Fake.seen[0]
        self.assertEqual(sent["keep_alive"], 0)
        self.assertEqual(sent["options"], {"num_ctx": 2048, "temperature": 0.2})
        self.assertEqual(sent["messages"][0], {"role": "system", "content": "Answer briefly."})
        self.assertEqual(sent["messages"][1]["content"], "hi")
        # no options: nothing extra is sent, the model's own defaults apply
        Fake.seen = []
        localchat.Request("small:3b", [{"role": "user", "content": "hi"}]).run(lambda _t: None)
        self.assertEqual(Fake.seen[0]["options"], {"num_ctx": 4096})
        self.assertEqual(Fake.seen[0]["keep_alive"], "5m")
        self.assertEqual(Fake.seen[0]["messages"][0]["role"], "user")

    def test_system_prompt_survives_trimming(self):
        long = [{"role": "user", "content": "x" * 3000} for _ in range(20)]
        r = localchat.Request("m", long + [{"role": "user", "content": "last"}], 2048, system="Be kind.")
        self.assertEqual(r.messages[0]["role"], "system")
        self.assertEqual(r.messages[-1]["content"], "last")
        self.assertLess(sum(len(m["content"]) for m in r.messages), 2048 * localchat.CHARS_PER_TOKEN)


class FitTests(unittest.TestCase):
    def test_keeps_newest_whole_messages(self):
        msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"{i} " + "x" * 3000} for i in range(10)]
        out = localchat.fit(msgs, 4096)
        self.assertLess(len(out), 10)
        self.assertTrue(out[-1]["content"].startswith("9 "))
        self.assertEqual([m["content"][:1] for m in out], [str(i) for i in range(10 - len(out), 10)])

    def test_always_keeps_the_last(self):
        out = localchat.fit([{"role": "user", "content": "y" * 100000}], 2048)
        self.assertEqual(len(out), 1)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="uyanixus-local-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = localchat.LocalStore(self.tmp)

    def test_empty_chat_leaves_nothing(self):
        self.store.create("m")
        self.assertEqual(self.store.list(), [])
        self.assertFalse(os.path.exists(self.store.root))

    def test_roundtrip_title_search_delete(self):
        c = self.store.create("phi4-mini:latest")
        c.add("user", "How do I list open ports on Linux?\nthanks")
        c.add("assistant", "Use `ss -tlpn`.", model="phi4-mini:latest", stats={"eval_count": 5})
        d = self.store.create("m")
        d.add("user", "Write a haiku")
        time.sleep(0.01)
        d.add("assistant", "Cold moon over ice")
        self.assertEqual(self.store.open(c.id).title, "How do I list open ports on Linux?")
        self.assertEqual([m["role"] for m in self.store.open(c.id).messages()], ["user", "assistant"])
        self.assertEqual([x.id for x in self.store.list()], [d.id, c.id])      # newest first
        self.assertEqual([x.id for x in self.store.list("TLPN")], [c.id])      # message text, any case
        self.assertEqual([x.id for x in self.store.list("haiku")], [d.id])     # title
        self.assertEqual(self.store.list("nothing like this"), [])
        c.update(title="Ports")
        self.assertEqual(self.store.open(c.id).title, "Ports")
        self.assertTrue(self.store.delete(c.id))
        self.assertEqual([x.id for x in self.store.list()], [d.id])

    def test_torn_line_skipped(self):
        c = self.store.create("m")
        c.add("user", "hi")
        with open(os.path.join(c.dir, "messages.jsonl"), "a") as fh:
            fh.write('{"t": 1, "role": "assis')
        self.assertEqual(len(self.store.open(c.id).messages()), 1)

    def test_drop_last_reply(self):
        c = self.store.create("m")
        c.add("user", "one")
        c.add("assistant", "first answer", model="m")
        c.update(system="Be brief.", temperature=0.2)
        self.assertTrue(c.drop_last_reply())
        again = self.store.open(c.id)
        self.assertEqual([m["content"] for m in again.messages()], ["one"])
        self.assertEqual((again.meta["system"], again.meta["temperature"]), ("Be brief.", 0.2))
        self.assertFalse(again.drop_last_reply())             # the last one is the question: kept
        self.assertFalse(os.path.exists(os.path.join(c.dir, "messages.jsonl.tmp")))

    def test_delete_refuses_odd_ids(self):
        keep = os.path.join(self.tmp, "keep")
        os.makedirs(keep)
        for bad in ("", "..", "../keep", "/", "keep", "20260101-000000-zzzz"):
            self.assertFalse(self.store.delete(bad), bad)
        self.assertTrue(os.path.isdir(keep))

    def test_title_from(self):
        self.assertEqual(localchat.title_from("\n\n  hello   world \nsecond"), "hello world")
        self.assertEqual(len(localchat.title_from("a" * 200)), 60)
        long = "Why does my Rust borrow checker reject this closure that captures a mutable vector"
        t = localchat.title_from(long)
        self.assertTrue(t.endswith("…") and len(t) <= 60, t)
        self.assertTrue(long.startswith(t[:-1]) and long[len(t) - 1] == " ", t)   # at a whole word
        self.assertEqual(localchat.title_from("word, " * 20)[-2:], "d…")            # no ",…"


if __name__ == "__main__":
    unittest.main()
