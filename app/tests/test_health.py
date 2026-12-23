"""Settings › Updates › Health (health.py): offline. No real Claude call, no systemd."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import health  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "probe-haiku.jsonl")
TESTED = {"claude": "2.1.332", "python": "3.14.0", "gtk": "4.22.5", "pygobject": "3.54.0"}


def pong_stream():
    """A minimal stream in Claude Code's shapes: init, the text block, the result."""
    return [json.dumps(x) for x in (
        {"type": "system", "subtype": "init", "session_id": "s1", "model": "claude-haiku-4-5", "cwd": "/"},
        {"type": "assistant", "message": {"id": "m1", "model": "claude-haiku-4-5",
                                          "content": [{"type": "text", "text": "PONG"}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "PONG",
         "duration_ms": 900, "total_cost_usd": 0.0001, "usage": {"input_tokens": 10, "output_tokens": 2}})]


class Health(unittest.TestCase):
    def test_claude_version(self):
        self.assertEqual(health.claude_version("2.1.332 (Claude Code)"), "2.1.332")
        self.assertIsNone(health.claude_version(""))

    def test_changed_since_tested(self):
        now = dict(TESTED, claude="2.1.340")
        self.assertEqual(health.changed(now, TESTED), ["claude"])
        self.assertEqual(health.changed(now, None), [])
        self.assertEqual(health.changed(dict(now, gtk=None), TESTED), ["claude"])   # not found ≠ changed

    def test_probe_reads_a_recorded_stream(self):
        with open(FIXTURE) as fh:
            ok, line = health.parse_probe(fh)
        # the recorded probe answered with something else: the format reads, the text doesn't match
        self.assertFalse(ok)
        self.assertIn("format reads fine", line)
        ok, line = health.parse_probe(pong_stream())
        self.assertTrue(ok, line)

    def test_probe_catches_a_format_change(self):
        ok, line = health.parse_probe(['{"type": "brand_new", "x": 1}', "not json"])
        self.assertFalse(ok)
        self.assertIn("no longer understands", line)
        self.assertIn("session", line)

    def test_probe_argv_is_tiny_and_tool_less(self):
        a = health.probe_argv()
        self.assertEqual(a[a.index("--model") + 1], "haiku")
        self.assertEqual(a[a.index("--tools") + 1], "")
        self.assertIn("--no-session-persistence", a)

    def test_rows(self):
        rows = {r["key"]: r for r in health.rows(dict(TESTED, claude="2.1.340"), TESTED, True, "0.13.0")}
        self.assertEqual(rows["claude"]["status"], health.WARN)
        self.assertIn("2.1.332", rows["claude"]["line"])
        self.assertEqual(rows["gtk"]["status"], health.OK)
        self.assertEqual(rows["bridge"]["status"], health.OK)
        rows = {r["key"]: r for r in health.rows(TESTED, None, False, None)}
        self.assertEqual(rows["python"]["status"], health.UNKNOWN)
        self.assertEqual(rows["bridge"]["status"], health.BAD)
        self.assertEqual(rows["ollama"]["status"], health.WARN)


# ------------------------------------------------- the bridge's sites (2026-12-20) ----

import shutil  # noqa: E402
import tempfile  # noqa: E402
import textwrap  # noqa: E402
from unittest import mock  # noqa: E402

REPO_BRIDGE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "bridge")


class BridgeSites(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="uyanixus-health-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_classify_uses_the_bridges_own_rules(self):
        with mock.patch.object(health.config, "BRIDGE", REPO_BRIDGE), mock.patch.object(health, "_protocol", None):
            self.assertEqual(health.classify("[ask-gemini] Gemini prompt box not found at https://x"), "page")
            self.assertEqual(health.classify("Grok refused: Free tier limit reached"), "refused")
            self.assertEqual(health.classify("timed out (partial reply)"), "timeout")
        # a bridge without protocol.py (or an old one): unknown, never a crash
        with mock.patch.object(health.config, "BRIDGE", self.tmp), mock.patch.object(health, "_protocol", None):
            self.assertEqual(health.classify("anything"), "")

    def test_read_health(self):
        self.assertEqual(health.read_health(self.tmp), {})
        with open(os.path.join(self.tmp, "health.json"), "w") as fh:
            json.dump({"gemini": {"status": "error", "line": "x", "at": 1}}, fh)
        self.assertEqual(health.read_health(self.tmp)["gemini"]["status"], "error")

    def test_dots(self):
        self.assertEqual(health.site_state({"status": "ok"}), "ok")
        self.assertEqual(health.site_state({"status": "fixed"}), "ok")
        self.assertEqual(health.site_state({"status": "refused"}), "warn")
        for st in ("error", "needs_you", "broken"):
            self.assertEqual(health.site_state({"status": st}), "err")
        self.assertEqual(health.site_state(None), "unknown")
        models = ("chatgpt", "gemini", "grok")
        self.assertEqual(health.overall(False, {}, models), "err")
        self.assertEqual(health.overall(True, {}, models), "ok")          # never used: not a warning
        self.assertEqual(health.overall(True, {"gemini": {"status": "error"}}, models), "warn")

    def test_tip_says_when(self):
        self.assertIn("not used or checked yet", health.site_tip("Gemini", None, 100))
        tip = health.site_tip("Gemini", {"status": "error", "line": "Gemini prompt box not found", "at": 100}, 100 + 7200)
        self.assertEqual(tip, "Gemini: Gemini prompt box not found (2 h ago)")

    def test_parse_doctor(self):
        res = health.parse_doctor(0, '[{"site": "service", "status": "ok"}]\n')
        self.assertEqual(res[0]["site"], "service")
        self.assertTrue(health.parse_doctor(5, '{"busy": true, "line": "busy"}')["busy"])
        with self.assertRaisesRegex(RuntimeError, "Chrome not found"):
            health.parse_doctor(1, "", "2026-12-20 INFO x\nGoogle Chrome not found in PATH\n")
        with self.assertRaisesRegex(RuntimeError, "exited 1"):
            health.parse_doctor(1, "not json", "")

    def test_doctor_runs_the_bridge_and_reads_its_json(self):
        fake = os.path.join(self.tmp, "bridge.py")
        with open(fake, "w") as fh:
            fh.write(textwrap.dedent(f"""\
                #!{sys.executable}
                import json, sys
                print("noise on stderr", file=sys.stderr)
                print(json.dumps([{{"site": "service", "status": "ok", "steps": []}},
                                  {{"site": "gemini", "status": "fixed", "steps": ["opened the start page"],
                                    "argv": sys.argv[1:]}}]))
                """))
        os.chmod(fake, 0o755)
        with mock.patch.object(health.config, "BRIDGE", self.tmp):
            res = health.doctor(["gemini"])
        self.assertEqual(res[1]["argv"], ["doctor", "gemini", "--json", "--fix"])
        self.assertEqual(health.result_line("Gemini", res[1]), "✓ Gemini is ready again (opened the start page).")

    def test_what_runs_on_its_own_and_for_how_long(self):
        self.assertEqual(set(health.SKIP_AUTO), {"refused", "timeout", "other"})
        self.assertGreaterEqual(health.doctor_timeout(3), 3 * 150)     # three whole ladders
        self.assertLess(health.doctor_timeout(1), health.doctor_timeout(3))

    def test_a_sandboxed_app_never_drives_the_real_bridge(self):
        real = os.path.join(os.path.expanduser("~"), "development", "ai-bridge")
        with mock.patch.dict(os.environ, {"UYANIXUS_DATA": self.tmp}), \
                mock.patch.object(health.config, "BRIDGE", real), \
                mock.patch.object(health.subprocess, "run", side_effect=AssertionError("ran it")):
            with self.assertRaisesRegex(RuntimeError, "sandboxed"):
                health.doctor(["gemini"])
        with mock.patch.dict(os.environ, {"UYANIXUS_DATA": self.tmp}), \
                mock.patch.object(health.config, "BRIDGE", self.tmp):
            health.real_bridge_guard()                                  # a fake bridge: fine

    def test_result_lines_and_fix_prompt(self):
        self.assertEqual(health.result_line("Grok", {"status": "ok"}), "✓ Grok is ready.")
        need = {"status": "needs_you", "line": "Signed out of Gemini: sign in once.", "steps": []}
        self.assertEqual(health.result_line("Gemini", need), "! Signed out of Gemini: sign in once.")
        broken = {"status": "broken", "line": "Gemini loads, but…", "steps": ["opened a fresh tab"],
                  "report": "  prompt   0  .ql-editor"}
        self.assertTrue(health.result_line("Gemini", broken).endswith("Tried: opened a fresh tab."))
        prompt = health.fix_prompt("Gemini", broken)
        self.assertIn("providers.py", prompt)
        self.assertIn(".ql-editor", prompt)


if __name__ == "__main__":
    unittest.main()
