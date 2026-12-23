"""Offline tests for bridge health (2026-12-20): classify(), health.json, the worker's
passive health notes, and `bridge.py doctor`'s check-and-fix ladder (fake service, fake
Chrome pages: no browser, no systemd).

Run: python3 -m unittest discover -s tests   (from the bridge folder)
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bridge  # noqa: E402
import protocol as P  # noqa: E402
import providers  # noqa: E402


class Sandbox(unittest.TestCase):
    """Points every protocol path into a temp dir (protocol reads AI_BRIDGE_STATE at import,
    so patch the module attributes too)."""

    def setUp(self):
        self.state = Path(tempfile.mkdtemp(prefix="bridge-doctor-test-"))
        assert ".local/share/ai-bridge" not in str(self.state)
        names = {"STATE": self.state, "HEALTH": self.state / "health.json",
                 "INBOX": self.state / "to_chatgpt.md", "OUTBOX": self.state / "from_chatgpt.md",
                 "LOCK": self.state / "worker.lock", "CLIENT_LOCK": self.state / "client.lock"}
        for k, v in names.items():
            p = mock.patch.object(P, k, v)
            p.start()
            self.addCleanup(p.stop)


# ------------------------------------------------------------------ classify ----

class Classify(unittest.TestCase):
    def test_the_bridges_own_messages(self):
        cases = {
            "Gemini prompt box not found at https://gemini.google.com/app. The page layout may "
            "have changed; run `bridge.py check gemini`.": "page",
            "Prompt text did not reach the Grok input box.": "page",
            "Gemini did not start a reply (no new message after 180s).": "page",
            "Gemini didn't show the attached image(s) within 60 s.": "page",
            "Not logged in to Gemini. Run: systemctl --user stop ai-bridge; bridge.py login gemini": "login",
            "Not logged in to ChatGPT (API said 401). Stop the service": "login",
            "Gemini: a Cloudflare check is showing. Solve it in the bridge's Chrome": "cloudflare",
            "Grok refused: Free tier limit reached. Upgrade": "refused",
            "AI bridge worker is not running. Start it with:": "service",
            "[ask-grok] the bridge stayed busy with another request; nothing was sent": "service",
            "Browser automation failed: Target closed": "chrome",
            "The bridge's Chrome is open without the DevTools port": "chrome",
            "Bridge bug: KeyError: 'x'": "other",
            "Not found: conversation": "other",
            "": "",
        }
        for text, want in cases.items():
            with self.subTest(text=text[:40]):
                self.assertEqual(P.classify(text), want)

    def test_diagnose_messages_classify_as_their_cause(self):
        """The three texts diagnose() can return, from a fake page."""
        prov = providers.get("gemini")

        class Page:
            def __init__(self, title="Gemini", url=prov.url, login=0, cf=0):
                self._t, self.url, self._login, self._cf = title, url, login, cf

            def title(self):
                return self._t

            def locator(self, sel):
                n = self._cf if "challenges" in sel else self._login if sel == prov.selectors["login"] else 0
                return mock.Mock(count=lambda: n)

        self.assertEqual(P.classify(bridge.diagnose(Page(), prov)), "page")
        self.assertEqual(P.classify(bridge.diagnose(Page(login=1), prov)), "login")
        self.assertEqual(P.classify(bridge.diagnose(Page(title="Just a moment..."), prov)), "cloudflare")


# -------------------------------------------------------------- health.json ----

class Health(Sandbox):
    def test_round_trip_and_unreadable(self):
        self.assertEqual(P.read_health(), {})
        P.record_health("gemini", "error", "page", "Gemini prompt box not found", at=100)
        P.record_health("grok", "ok", at=200)
        h = P.read_health()
        self.assertEqual(h["gemini"], {"status": "error", "problem": "page",
                                       "line": "Gemini prompt box not found", "at": 100})
        self.assertEqual(h["grok"]["status"], "ok")
        P.HEALTH.write_text("{not json")
        self.assertEqual(P.read_health(), {})

    def test_jobs_note_only_what_says_something_about_the_site(self):
        bridge.note_health({"provider": "gemini"}, "error", "page", "Gemini prompt box not found\nmore")
        self.assertEqual(P.read_health()["gemini"]["line"], "Gemini prompt box not found")
        bridge.note_health({"provider": "grok"}, "error", "refused", "Grok refused: limit")
        self.assertEqual(P.read_health()["grok"]["status"], "refused")
        bridge.note_health({}, "ok", "", "a reply")               # provider defaults to chatgpt
        self.assertEqual(P.read_health()["chatgpt"]["status"], "ok")
        # a bridge bug, a chat that didn't match, a long answer: the site's health stays
        before = P.read_health()
        bridge.note_health({"provider": "chatgpt"}, "error", "other", "Bridge bug: x")
        bridge.note_health({"provider": "chatgpt"}, "timeout", "", "partial")
        bridge.note_health({"provider": "chatgpt"}, "ambiguous", "", "candidates")
        self.assertEqual(P.read_health(), before)

    def test_the_line_never_holds_reply_text(self):
        bridge.note_health({"provider": "gemini"}, "ok", "", "SECRET reply text")
        self.assertNotIn("SECRET", P.HEALTH.read_text())


# ------------------------------------------------------- fake Chrome for doctor ----

class World:
    """One fake Chrome. `heals_on`: the first action after which the prompt box shows
    ("reload" = the check itself, "goto", "new_page", "restart", or None = never).
    `trouble`: what the page shows instead (None, "login", "cloudflare", "blocked")."""
    ORDER = ["reload", "goto", "new_page", "restart"]

    def __init__(self, prov, heals_on="reload", trouble=None, failing=()):
        self.prov, self.heals_on, self.trouble = prov, heals_on, trouble
        self.done, self.closed_chrome = [], 0
        self.failing = set(failing)       # page loads that raise (a timeout, a network error)

    def act(self, what):
        self.done.append(what)
        if what in self.failing:
            raise TimeoutError(f"{what} timed out")

    @property
    def healthy(self):
        if self.heals_on is None or self.trouble:
            return False
        return self.heals_on in self.done


class Loc:
    def __init__(self, page, sel):
        self.page, self.sel = page, sel

    @property
    def first(self):
        return self

    def _n(self):
        w, s = self.page.world, self.page.world.prov.selectors
        if self.sel == s["prompt"]:
            return int(w.healthy)
        if self.sel == s.get("login"):
            return int(w.trouble == "login")
        if self.sel == s.get("blocked"):
            return int(w.trouble == "blocked")
        if "challenges" in self.sel:
            return int(w.trouble == "cloudflare")
        return 0

    def count(self):
        return self._n()

    def wait_for(self, state=None, timeout=None):
        if not self._n():
            raise TimeoutError(self.sel)


class Page:
    def __init__(self, world, url):
        self.world, self.url, self.closed = world, url, False

    def title(self):
        return "Just a moment..." if self.world.trouble == "cloudflare" else self.world.prov.label

    def locator(self, sel):
        return Loc(self, sel)

    def reload(self, **_k):
        self.world.act("reload")

    def goto(self, url, **_k):
        self.url = url
        self.world.act("goto")

    def close(self):
        self.closed = True

    def is_closed(self):
        return self.closed


class Context:
    def __init__(self, world):
        self.world = world
        self.pages = [Page(world, world.prov.url)]

    def new_page(self):
        self.world.act("new_page")
        p = Page(self.world, "about:blank")
        self.pages.append(p)
        return p


class Browser:
    def __init__(self, world):
        self.contexts = [Context(world)]


class PW:
    def __init__(self, world):
        self.world = world
        self.chromium = mock.Mock(connect_over_cdp=lambda _url: Browser(world))


class DoctorSite(unittest.TestCase):
    def run_site(self, heals_on="reload", trouble=None, fix=True, site="gemini", failing=()):
        prov = providers.get(site)
        world = World(prov, heals_on, trouble, failing)

        def close_chrome(_b):
            world.closed_chrome += 1
            world.act("restart")
        with mock.patch.object(bridge, "ensure_chrome", lambda: None), \
                mock.patch.object(bridge, "close_chrome", close_chrome):
            res = bridge.doctor_site(PW(world), prov, fix, {})
        return res, world

    def test_a_ready_site_is_one_reload_and_nothing_else(self):
        res, w = self.run_site("reload")
        self.assertEqual((res["status"], res["steps"]), ("ok", []))
        self.assertEqual(w.done, ["reload"])

    def test_the_ladder_stops_at_the_first_step_that_works(self):
        for heals_on, steps in (("goto", ["opened the start page"]),
                                ("new_page", ["opened the start page", "opened a fresh tab"]),
                                ("restart", ["opened the start page", "opened a fresh tab",
                                             "restarted the bridge's Chrome"])):
            with self.subTest(heals_on=heals_on):
                res, w = self.run_site(heals_on)
                self.assertEqual(res["status"], "fixed")
                self.assertEqual(res["steps"], steps)
                self.assertEqual(w.closed_chrome, int(heals_on == "restart"))

    def test_a_page_load_that_fails_is_one_failed_step_not_the_end(self):
        # the check's reload times out and so does the start page: the fresh tab still fixes it
        res, w = self.run_site("new_page", failing={"reload", "goto"})
        self.assertEqual(res["status"], "fixed")
        self.assertEqual(res["steps"], ["opened the start page", "opened a fresh tab"])

    def test_a_redesigned_page_ends_broken_with_the_selector_table(self):
        res, w = self.run_site(None)
        self.assertEqual((res["status"], res["problem"], res["action"]), ("broken", "layout", "copy_fix"))
        self.assertEqual(len(res["steps"]), 3)
        self.assertIn("prompt", res["report"])
        self.assertIn(providers.get("gemini").selectors["prompt"], res["report"])

    def test_what_only_the_user_can_fix_is_not_hammered(self):
        for trouble, status, action in (("login", "needs_you", "login"),
                                        ("cloudflare", "needs_you", "browser")):
            with self.subTest(trouble=trouble):
                res, w = self.run_site(None, trouble)
                self.assertEqual((res["status"], res["problem"], res["action"]), (status, trouble, action))
                self.assertEqual(res["steps"], [])
                self.assertEqual(w.done, ["reload"])        # just the check: no reloading a login page

    def test_a_limit_notice_is_refused(self):
        res, _w = self.run_site(None, "blocked", site="grok")
        self.assertEqual(res["status"], "refused")

    def test_without_fix_it_only_reports(self):
        res, w = self.run_site(None, fix=False)
        self.assertEqual((res["status"], res["problem"], res["steps"]), ("broken", "page", []))
        self.assertEqual(w.done, ["reload"])

    def test_chrome_is_restarted_at_most_once_per_run(self):
        prov = providers.get("gemini")
        world = World(prov, None)
        state = {"restarted": True, "browser": Browser(world)}
        with mock.patch.object(bridge, "ensure_chrome", lambda: None), \
                mock.patch.object(bridge, "close_chrome", lambda _b: self.fail("restarted twice")):
            res = bridge.doctor_site(PW(world), prov, True, state)
        self.assertNotIn("restarted the bridge's Chrome", res["steps"])


# ------------------------------------------------------------ service layer ----

class DoctorService(Sandbox):
    def service(self, running, state="inactive", fix=True, comes_up=True, pending_age=None):
        calls = []
        up = {"v": running}

        def systemctl(verb):
            calls.append(verb)
            up["v"] = comes_up
            return True
        with mock.patch.object(P, "worker_running", lambda: up["v"]), \
                mock.patch.object(bridge, "service_state", lambda: state), \
                mock.patch.object(bridge, "systemctl", systemctl), \
                mock.patch.object(bridge, "pending_age", lambda: pending_age), \
                mock.patch.object(bridge, "_wait", lambda cond, s, step=0.5: cond()):
            return bridge.doctor_service(fix), calls

    def test_running_is_ok(self):
        res, calls = self.service(True, "active")
        self.assertEqual((res["status"], calls), ("ok", []))

    def test_stopped_is_started_and_failed_is_restarted(self):
        res, calls = self.service(False, "inactive")
        self.assertEqual((res["status"], calls), ("fixed", ["start"]))
        res, calls = self.service(False, "failed")
        self.assertEqual(calls, ["restart"])

    def test_one_that_wont_come_up_says_where_to_look(self):
        res, _calls = self.service(False, comes_up=False)
        self.assertEqual(res["status"], "broken")
        self.assertIn("journalctl", res["line"])

    def test_without_fix_nothing_is_started(self):
        res, calls = self.service(False, fix=False)
        self.assertEqual((res["status"], calls), ("broken", []))

    def test_a_stuck_worker_is_restarted(self):
        res, calls = self.service(True, "active", pending_age=bridge.STUCK_AFTER + 5)
        self.assertEqual((res["status"], calls), ("fixed", ["restart"]))


class Orphans(Sandbox):
    """Under the client lock a pending request has no asker left: a (re)started worker must
    not send it again (it would also drive the tabs while the doctor checks them)."""

    def pending(self, jid="dead1"):
        P.OUTBOX.write_text(P.render({"id": "old", "status": "ok"}, "old answer"))
        time.sleep(0.01)
        P.INBOX.write_text(P.render({"id": jid, "provider": "gemini"}, "an old prompt"))
        self.assertTrue(P.request_pending())

    def test_drop_answers_it_with_its_own_id(self):
        self.pending()
        self.assertTrue(bridge.drop_orphan("test"))
        self.assertFalse(P.request_pending())
        self.assertTrue(bridge.answered_already())
        fields, body = P.read(P.OUTBOX)
        self.assertEqual((fields["id"], fields["status"]), ("dead1", "error"))
        self.assertIn("Dropped by bridge.py doctor", body)
        self.assertFalse(bridge.drop_orphan("again"))

    def test_starting_a_stopped_worker_drops_it_first(self):
        self.pending()
        up = {"v": False}
        order = []

        def systemctl(verb):
            order.append(("systemctl", verb, P.request_pending()))
            up["v"] = True
            return True
        with mock.patch.object(P, "worker_running", lambda: up["v"]), \
                mock.patch.object(bridge, "service_state", lambda: "inactive"), \
                mock.patch.object(bridge, "systemctl", systemctl), \
                mock.patch.object(bridge, "_wait", lambda cond, s, step=0.5: cond()):
            res = bridge.doctor_service(True)
        self.assertEqual(order, [("systemctl", "start", False)])     # answered before the start
        self.assertIn("dropped a request left from before", res["steps"])


class RunDoctor(Sandbox):
    def test_busy_while_a_request_is_answered(self):
        P.INBOX.write_text("x")
        os.utime(P.INBOX, (time.time(), time.time()))
        with mock.patch.object(P, "worker_running", lambda: True), \
                mock.patch.object(P, "request_pending", lambda: True):
            res = bridge.run_doctor(["gemini"], fix=True)
        self.assertTrue(res.get("busy"))

    def test_a_broken_service_skips_the_sites(self):
        with mock.patch.object(P, "worker_running", lambda: False), \
                mock.patch.object(bridge, "service_state", lambda: "inactive"):
            res = bridge.run_doctor(["gemini"], fix=False)
        self.assertEqual([r["site"] for r in res], ["service"])
        self.assertEqual(P.read_health(), {})


if __name__ == "__main__":
    unittest.main()
