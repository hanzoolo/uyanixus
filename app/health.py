"""Settings › Updates › Health: the outside pieces UYANIXUS stands on. No GTK: tested offline.

Arch updates these under the app all the time (2026-11-28, the user's ask): the Claude Code CLI
(the app parses its stream-json output), Python / PyGObject / GTK, the bridge service, Ollama.
The updater records their versions when a version's tests pass (`tested` in its state.json);
a row turns amber when one has changed since, because the tests haven't run on it yet.

Everything here is cheap and local except two checks that run only when the user presses them:
`live_claude()` (one tiny Haiku call, a few tokens) and the bridge's per-site `check` (drives the
bridge's Chrome; the sites' terms make us keep that traffic low).
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request

import config
import events

OK, WARN, BAD, UNKNOWN = "ok", "warn", "bad", "unknown"
LABELS = {"claude": "Claude Code CLI", "python": "Python", "pygobject": "PyGObject", "gtk": "GTK"}
_GI = ("import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk; "
       "print(gi.__version__); print('%d.%d.%d' % (Gtk.get_major_version(), "
       "Gtk.get_minor_version(), Gtk.get_micro_version()))")
PROBE_PROMPT = "Reply with exactly: PONG"


def _run(argv, timeout=10.0) -> str | None:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def claude_version(out: str | None = None) -> str | None:
    """"2.1.332 (Claude Code)" → "2.1.332"."""
    if out is None:
        out = _run([config.claude_bin(), "--version"])
    return out.split()[0] if out and out.split() else None


def tool_versions() -> dict:
    """What the app runs on now: {claude, python, pygobject, gtk} (None for one not found).
    GTK and PyGObject come from a child Python, so this module never loads GTK itself."""
    out = {"claude": claude_version(), "python": platform.python_version(),
           "pygobject": None, "gtk": None}
    gi = _run([sys.executable, "-c", _GI], timeout=20)
    if gi and len(gi.splitlines()) == 2:
        out["pygobject"], out["gtk"] = gi.splitlines()
    return out


def changed(now: dict, tested: dict | None) -> list[str]:
    """The tools whose version differs from the one the tests last passed on."""
    if not tested:
        return []
    return [k for k in LABELS if now.get(k) and tested.get(k) and now[k] != tested[k]]


def bridge_active() -> bool | None:
    if not shutil.which("systemctl"):
        return None
    try:
        out = subprocess.run(["systemctl", "--user", "is-active", "ai-bridge"], capture_output=True,
                             text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() == "active"


def ollama_version(host: str | None = None) -> str | None:
    host = host or os.environ.get("UYANIXUS_OLLAMA") or "127.0.0.1:11434"
    try:
        with urllib.request.urlopen(f"http://{host}/api/version", timeout=1.5) as r:
            return json.loads(r.read().decode()).get("version")
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------- the live Claude check ----

def probe_argv() -> list[str]:
    """One Haiku turn with no tools, settings or session: the app's stream format, nothing else."""
    return [config.claude_bin(), "-p", PROBE_PROMPT, "--model", "haiku", "--tools", "",
            "--disable-slash-commands", "--strict-mcp-config", "--setting-sources", "",
            "--no-session-persistence", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages"]


def parse_probe(lines) -> tuple[bool, str]:
    """Feed the probe's stream-json through the app's own parser: does it still find a session,
    Claude's text and a clean end of turn? (ok, one plain line)."""
    p = events.Parser()
    seen, text, end, errors = set(), "", None, 0
    for line in lines:
        for ev in p.feed_line(line):
            seen.add(ev.kind)
            if ev.kind == "text":
                text += ev["text"] or ""
            elif ev.kind == "turn_end":
                end = ev.data
            elif ev.kind == "error":
                errors += 1
    missing = [k for k in ("session", "text", "turn_end") if k not in seen]
    if missing:
        return False, ("The app no longer understands Claude Code's output: no " + ", ".join(missing)
                       + " found." + (f" {errors} lines weren't JSON." if errors else ""))
    if not end.get("ok"):
        return False, f"Claude Code answered with an error: {end.get('error') or 'unknown'}"
    if "PONG" not in text.upper():
        return False, f"The format reads fine, but the reply was unexpected: {text[:80]!r}"
    return True, "Claude Code's output reads as the app expects."


def live_claude(timeout=90.0) -> tuple[bool, str]:
    try:
        r = subprocess.run(probe_argv(), capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, f"No answer in {int(timeout)} s."
    except OSError as e:
        return False, f"Couldn't start Claude Code: {e}"
    ok, line = parse_probe(r.stdout.splitlines())
    if not ok and r.returncode and r.stderr.strip():
        line += " " + r.stderr.strip().splitlines()[-1][:200]
    return ok, line


# ----------------------------------------------------------------------- the rows ----

def rows(now: dict, tested: dict | None, bridge: bool | None, ollama: str | None) -> list[dict]:
    """[{key, title, status, line}] for the Settings page, in plain words."""
    out = []
    moved = changed(now, tested)
    for k, title in LABELS.items():
        v = now.get(k)
        if not v:
            out.append({"key": k, "title": title, "status": BAD, "line": "Not found."})
        elif k in moved:
            out.append({"key": k, "title": title, "status": WARN,
                        "line": f"{v}: updated since the tests last passed (on {tested[k]}). "
                                "Run tests to check the app still works with it."})
        elif not tested:
            out.append({"key": k, "title": title, "status": UNKNOWN,
                        "line": f"{v}. No tested version yet: install one from Update."})
        else:
            out.append({"key": k, "title": title, "status": OK, "line": f"{v}, tested."})
    out.append({"key": "bridge", "title": "AI bridge", "status": OK if bridge else BAD if bridge is False
                else UNKNOWN, "line": "ai-bridge.service is running." if bridge else
                "ai-bridge.service isn't running: ChatGPT, Gemini and Grok can't answer "
                "(systemctl --user start ai-bridge)." if bridge is False else "Couldn't ask systemd."})
    out.append({"key": "ollama", "title": "Ollama", "status": OK if ollama else WARN,
                "line": f"{ollama}, reachable." if ollama else
                "Not reachable: the Offline models page won't answer (it may just be stopped)."})
    return out


# ------------------------------------------------- the bridge's sites (2026-12-20) ----
# Each site's last known state comes from the bridge's health.json, which the worker writes
# after every real ask and `bridge.py doctor` after every check: reading it costs one small
# file read, no subprocess and no site traffic. The doctor itself runs only when asked (the
# ↻ button, a failed reply), never on a timer: the sites' terms make us keep traffic low.

BRIDGE_STATE = os.environ.get("AI_BRIDGE_STATE") or os.path.join(os.path.expanduser("~"), ".local",
                                                                 "share", "ai-bridge")
GOOD = ("ok", "fixed")
# a check can't fix these, so don't run one on its own (the button still can): a site's limit,
# a long answer, and "other" (no single chat matched, a bridge bug: not the site's page)
SKIP_AUTO = ("refused", "timeout", "other")
EXIT_BUSY = 5                           # bridge.py doctor: another request holds the bridge
_protocol = None


def bridge_protocol():
    """The bridge's own protocol.py (classify lives there, one copy for both), or None."""
    global _protocol
    if _protocol is None:
        import importlib.util
        path = os.path.join(config.BRIDGE, "protocol.py")
        try:
            spec = importlib.util.spec_from_file_location("uyanixus_bridge_protocol", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _protocol = mod
        except (OSError, ImportError, SyntaxError):
            return None
    return _protocol


def classify(text: str) -> str:
    """What a failed ask's text says went wrong (protocol.classify), "" if unknown."""
    p = bridge_protocol()
    return p.classify(text) if p is not None and hasattr(p, "classify") else ""


def read_health(state: str | None = None) -> dict:
    try:
        with open(os.path.join(state or BRIDGE_STATE, "health.json"), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def site_state(entry: dict | None) -> str:
    """ok | warn | err | unknown, for one site's dot."""
    st = (entry or {}).get("status")
    if st in GOOD:
        return OK
    if st == "refused":
        return WARN
    if st in ("error", "needs_you", "broken"):
        return "err"
    return UNKNOWN


def ago(at, now) -> str:
    s = max(0, int(now - (at or 0)))
    return "just now" if s < 60 else f"{s // 60} min ago" if s < 3600 else \
        f"{s // 3600} h ago" if s < 86400 else f"{s // 86400} d ago"


def site_tip(label: str, entry: dict | None, now: float) -> str:
    if not entry:
        return f"{label}: not used or checked yet"
    return f"{label}: {entry.get('line') or entry.get('status')} ({ago(entry.get('at'), now)})"


def overall(service_on: bool, health: dict, models) -> str:
    """The account dot: err when the service is down, warn when a site is, else ok."""
    if not service_on:
        return "err"
    states = [site_state(health.get(m)) for m in models]
    return WARN if any(s in ("err", WARN) for s in states) else OK


def doctor_argv(sites, fix=True) -> list[str]:
    return [os.path.join(config.BRIDGE, "bridge.py"), "doctor", *sites, "--json",
            *(["--fix"] if fix else [])]


def parse_doctor(code: int, stdout: str, stderr: str = ""):
    """bridge.py doctor --json → list of results, or {"busy": True, "line"}; RuntimeError when
    it printed nothing usable (its last stderr line says why)."""
    line = next((ln for ln in reversed((stdout or "").splitlines()) if ln.strip()), "")
    try:
        res = json.loads(line)
    except ValueError:
        res = None
    if isinstance(res, (list, dict)):
        return res
    tail = [ln for ln in (stderr or "").splitlines() if ln.strip() and " INFO " not in ln]
    raise RuntimeError(tail[-1][:300] if tail else f"bridge.py doctor exited {code} with no result")


def real_bridge_guard():
    """A sandboxed app (tests, render.py: UYANIXUS_DATA set) must never drive the real bridge's
    Chrome: tests point config.BRIDGE at a fake one. RuntimeError if they didn't."""
    real = os.path.realpath(os.path.join(os.path.expanduser("~"), "development", "ai-bridge"))
    if os.environ.get("UYANIXUS_DATA") and os.path.realpath(config.BRIDGE) == real:
        raise RuntimeError("a sandboxed app doesn't run the real bridge's doctor "
                           "(point config.BRIDGE at a fake one)")


def doctor_timeout(n_sites: int) -> float:
    """Room for the whole ladder: service ~20 s, then per site up to ~4 page loads + waits."""
    return 60.0 + 150.0 * max(1, n_sites)


def doctor(sites, fix=True, timeout=None):
    """Run the bridge's check (and fixes). Blocking: call it from a thread."""
    real_bridge_guard()
    timeout = timeout or doctor_timeout(len(sites))
    try:
        r = subprocess.run(doctor_argv(sites, fix), capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"the check took over {int(timeout)} s") from None
    return parse_doctor(r.returncode, r.stdout, r.stderr)


def result_line(label: str, r: dict) -> str:
    """One plain sentence for a doctor result, with what it did."""
    did = "; ".join(r.get("steps") or [])
    if r.get("status") == "ok":
        return f"✓ {label} is ready."
    if r.get("status") == "fixed":
        return f"✓ {label} is ready again ({did})."
    mark = "!" if r.get("status") in ("needs_you", "refused") else "✗"
    return f"{mark} {r.get('line') or label + ': ' + str(r.get('status'))}" + (f" Tried: {did}." if did else "")


def fix_prompt(label: str, r: dict) -> str:
    """A ready prompt for a Claude session when a site changed its page (the user decides
    whether to spend the tokens)."""
    return (f"{label}'s page changed and the AI bridge can't find its prompt box any more. Update "
            f"its selectors in ~/development/uyanixus/bridge/providers.py, following "
            f"docs/OPERATIONS.md › \"Adding or fixing a provider\" (test with a throwaway PONG chat). "
            f"`bridge.py doctor --fix` already tried: {', '.join(r.get('steps') or []) or 'nothing'}.\n\n"
            f"{r.get('report') or ''}").strip()


def reply_missed_line(label: str) -> str:
    """The page checks out, but last time the reply never showed: the check can't see that part."""
    return (f"! {label}'s page loads and takes input, but last time its reply wasn't picked up. "
            f"Resend once to test. If it fails the same way, {label} changed how replies look: "
            "the selectors in providers.py need updating.")
