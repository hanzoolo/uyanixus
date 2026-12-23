"""Offline tests for the one-slot client lock (2026-12-08): concurrent `ask`
callers take turns instead of overwriting each other's request.

Run: python3 -m unittest discover -s tests   (from the bridge folder)
"""
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A stand-in for `bridge.py watch`: same lock, same inbox/outbox rules, answers
# "echo: <prompt>" after a delay. Runs as its own process (flock is per process).
FAKE_WORKER = textwrap.dedent("""
    import sys, time
    sys.path.insert(0, sys.argv[1])
    import protocol as P
    lock = P.take_worker_lock()
    assert lock is not None
    delay = float(sys.argv[2])
    while True:
        if P.request_pending():
            fields, body = P.read(P.INBOX)
            time.sleep(delay)
            P.write_atomic(P.OUTBOX, P.render(
                {"id": fields.get("id", "manual"), "status": "ok"}, "echo: " + body.strip()))
        time.sleep(0.05)
""")


class ClientLock(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp(prefix="bridge-lock-test-")
        assert ".local/share/ai-bridge" not in self.state
        self.env = dict(os.environ, AI_BRIDGE_STATE=self.state)
        self.worker = None

    def tearDown(self):
        if self.worker:
            self.worker.kill()
            self.worker.wait()

    def start_worker(self, delay):
        self.worker = subprocess.Popen([sys.executable, "-c", FAKE_WORKER, str(ROOT), str(delay)],
                                       env=self.env)
        for _ in range(100):  # wait until it holds the worker lock
            if (Path(self.state) / "worker.lock").exists():
                break
            time.sleep(0.05)
        time.sleep(0.2)

    def ask(self, prompt, timeout=20):
        return subprocess.Popen([str(ROOT / "ask-gemini"), "-t", str(timeout), prompt],
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True)

    def test_two_callers_each_get_their_own_reply(self):
        self.start_worker(delay=1.0)
        first = self.ask("first")
        time.sleep(0.2)  # first is mid-request when second arrives
        second = self.ask("second")
        out1, err1 = first.communicate(timeout=30)
        out2, err2 = second.communicate(timeout=30)
        self.assertEqual((first.returncode, out1.strip()), (0, "echo: first"), err1)
        self.assertEqual((second.returncode, out2.strip()), (0, "echo: second"), err2)
        self.assertIn("waiting for the bridge", err2)
        self.assertNotIn("waiting for the bridge", err1)

    def test_orphaned_request_is_answered_before_the_next_one_is_sent(self):
        # A caller died after writing its request: the inbox is newer than the outbox.
        import importlib
        sys.path.insert(0, str(ROOT))
        os.environ["AI_BRIDGE_STATE"] = self.state
        import protocol as P
        P = importlib.reload(P)  # re-read the sandbox state dir
        P.write_atomic(P.OUTBOX, P.render({"id": "old", "status": "ok"}, "old"))
        time.sleep(0.05)
        P.write_atomic(P.INBOX, P.render({"id": "orphan", "provider": "gemini"}, "orphan"))
        self.start_worker(delay=1.0)
        caller = self.ask("fresh")
        out, err = caller.communicate(timeout=30)
        self.assertEqual((caller.returncode, out.strip()), (0, "echo: fresh"), err)

    def test_waits_without_sending_then_gives_up(self):
        self.start_worker(delay=0.1)
        state = Path(self.state)
        holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
            import fcntl, time
            f = open({str(state / 'client.lock')!r}, 'a')
            fcntl.flock(f, fcntl.LOCK_EX)
            print('held', flush=True)
            time.sleep(30)
        """)], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            # While another caller holds the slot, nothing is written to the inbox.
            caller = self.ask("late", timeout=1)
            time.sleep(1.0)
            self.assertIsNone(caller.poll())  # still waiting, nothing sent
            self.assertFalse((state / "to_chatgpt.md").exists())
            # Past its budget a caller gives up with None (in-process, short budget).
            import importlib
            sys.path.insert(0, str(ROOT))
            os.environ["AI_BRIDGE_STATE"] = self.state
            import protocol as P
            P = importlib.reload(P)
            t0 = time.monotonic()
            self.assertIsNone(P.take_client_lock(0.5))
            self.assertLess(time.monotonic() - t0, 2)
            # Released (holder gone) → the waiting caller sends and gets its reply.
            holder.kill()
            out, err = caller.communicate(timeout=30)
            self.assertEqual((caller.returncode, out.strip()), (0, "echo: late"), err)
        finally:
            holder.kill()
            holder.wait()


if __name__ == "__main__":
    unittest.main()
