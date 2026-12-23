"""Hyprland helpers for the app's flips ("⇄ Browser", "⇄ Obsidian"). No GTK; builders are pure.

A flip shows the target window (the bridge's Chrome, or Obsidian) on the app's own workspace,
floated over the app's rectangle *below the header bar*, on top. The header stays visible, so
its "← Back to chat" button is always reachable.

Back **parks** the target on a hidden special workspace with its geometry untouched (Chrome:
special:bridge, its home; Obsidian: special:uyanixus). Showing it again is one workspace move
to a window already the right size, and the app sets `no_anim` on every window it takes, so a
flip is an instant swap in place, like a tab, not a window flying in and out (the user's ask,
2026-11-19). Parking can't be "behind the app": every window is 95 % opaque (hyprland.conf),
so it would show through. Only closing the app gives windows back (release_batch).

`movewindowpixel exact` and `resizewindowpixel exact` take global layout coordinates, the
same as `hyprctl clients`' `at`/`size` (checked on Hyprland 0.56.2, 2026-11-18 and -19).
`setprop` works only as a dispatcher here (`dispatch setprop address:… no_anim 1`); the bare
`setprop` request answers "unknown request" (0.56.2, 2026-11-19).

`focuswindow` also warps the cursor to the window's middle (cursor:no_warps is 0 here), which
made every flip yank the mouse off the button (2026-11-19). Every flip batch is wrapped in
no_warp(): no_warps on for those commands only, then the user's own value back.
"""
import json
import os
import socket
import subprocess

BRIDGE_CLASS = "ai-bridge"
# Obsidian 1.15 (electron43, Wayland) maps as md.obsidian.Obsidian, its desktop-file id; older
# builds used plain "obsidian". Matching only the old name made ⇄ Obsidian wait 15 s for a window
# that never "appeared" and leave Obsidian tiled behind the app (found 2026-11-19).
OBSIDIAN_CLASSES = ("md.obsidian.Obsidian", "obsidian")
SPECIAL = "bridge"                      # special:bridge, the bridge Chrome's home
PARK = {"browser": f"special:{SPECIAL}", "obsidian": "special:uyanixus"}   # where Back puts each


def _json(what, default):
    try:
        out = subprocess.run(["hyprctl", "-j", what], capture_output=True, text=True,
                             timeout=2).stdout
        return json.loads(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return default


def clients():
    return _json("clients", [])


def monitors():
    return _json("monitors", [])


def active_window():
    """The focused window as `hyprctl activewindow` gives it ({} if none), or None if
    hyprctl couldn't answer."""
    aw = _json("activewindow", None)
    return aw if isinstance(aw, dict) else None


_WARPS = None


def no_warps_value():
    """The user's cursor:no_warps (read once per process; 0 if unreadable)."""
    global _WARPS
    if _WARPS is None:
        d = _json("getoption cursor:no_warps", {})
        _WARPS = d.get("int", 0) if isinstance(d, dict) else 0
    return _WARPS


def no_warp(cmds, orig=None):
    """Run `cmds` without cursor warps: focuswindow then moves focus but leaves the mouse be."""
    if not cmds:
        return cmds
    orig = no_warps_value() if orig is None else orig
    return f"keyword cursor:no_warps 1; {cmds}; keyword cursor:no_warps {orig}"


def find(cls, clients_):
    """The first window of class `cls` (a name, or a tuple of names), or None."""
    names = cls if isinstance(cls, tuple) else (cls,)
    return next((c for c in clients_ if c.get("class") in names), None)


def by_address(addr, clients_):
    return next((c for c in clients_ if c.get("address") == addr), None)


def special_monitor(monitors_, name=SPECIAL):
    """The name of the monitor showing special:<name>, or None (a SUPER+SHIFT+A leftover)."""
    return next((m.get("name") for m in monitors_
                 if (m.get("specialWorkspace") or {}).get("name") == f"special:{name}"), None)


def snapshot(client):
    """Where a window is now, to put it back later."""
    ws = client.get("workspace") or {}
    return {"workspace": ws.get("name") or str(ws.get("id", "")), "floating": bool(client.get("floating")),
            "at": list(client.get("at") or [0, 0]), "size": list(client.get("size") or [800, 600])}


def overlay_batch(target, app, header_h, first=False, focus=True):
    """Lay `target` over the app's area below its header bar, on the app's workspace, on top.
    `first`: the app is taking this window now, so switch its animations off first.
    `focus=False`: a re-fit after the app's tile changed; leave the focus where the user put it."""
    a = target["address"]
    (x, y), (w, h) = app["at"], app["size"]
    ws = (app.get("workspace") or {}).get("id")
    cmds = [f"dispatch setprop address:{a} no_anim 1"] if first else []
    cmds.append(f"dispatch movetoworkspacesilent {ws},address:{a}")
    if not target.get("floating"):
        cmds.append(f"dispatch setfloating address:{a}")
    cmds += [f"dispatch resizewindowpixel exact {w} {max(200, h - header_h)},address:{a}",
             f"dispatch movewindowpixel exact {x} {y + header_h},address:{a}",
             f"dispatch alterzorder top,address:{a}"]
    if focus:
        cmds.append(f"dispatch focuswindow address:{a}")
    return "; ".join(cmds)


# Events after which the app's tile may have moved or changed size (2026-11-28: the app tiles,
# so a window opening or closing beside it reshapes it; a shown flip must follow). Hyprland
# sends no event for a resize alone; the app's GDK surface "layout" signal covers that.
LAYOUT_EVENTS = ("openwindow>>", "closewindow>>", "movewindow>>", "movewindowv2>>",
                 "changefloatingmode>>", "fullscreen>>")


def layout_changed(lines):
    """True if any of the event lines may have moved or resized a tiled window."""
    return any(line.startswith(LAYOUT_EVENTS) for line in lines)


def rect(client):
    """Where a window is: (workspace id, at, size), to tell whether a re-fit is needed."""
    return ((client.get("workspace") or {}).get("id"), tuple(client.get("at") or ()),
            tuple(client.get("size") or ()))


def home_batch(addr, prev, app):
    """Send a flipped window back where it was (`prev` from snapshot()) and focus the app."""
    cmds = []
    if addr and prev:
        cmds.append(f"dispatch movetoworkspacesilent {prev['workspace']},address:{addr}")
        if prev["floating"]:
            (x, y), (w, h) = prev["at"], prev["size"]
            cmds += [f"dispatch resizewindowpixel exact {w} {h},address:{addr}",
                     f"dispatch movewindowpixel exact {x} {y},address:{addr}"]
        else:
            cmds.append(f"dispatch settiled address:{addr}")
    if app:
        cmds.append(f"dispatch focuswindow address:{app['address']}")
    return "; ".join(cmds)


def park_batch(addr, park, app):
    """Back: hide a shown target on its park, geometry untouched, and focus the app."""
    cmds = [f"dispatch movetoworkspacesilent {park},address:{addr}"] if addr else []
    if app:
        cmds.append(f"dispatch focuswindow address:{app['address']}")
    return "; ".join(cmds)


def release_batch(addr, prev, app):
    """The app is closing: give a taken window its animations back and send it home."""
    cmds = [f"dispatch setprop address:{addr} no_anim 0"] if addr else []
    home = home_batch(addr, prev, app)
    return "; ".join(cmds + ([home] if home else []))


def close_special_batch(monitor, app):
    """Close a special:bridge left open by SUPER+SHIFT+A, then focus the app."""
    cmds = [f"dispatch focusmonitor {monitor}", f"dispatch togglespecialworkspace {SPECIAL}"]
    if app:
        cmds.append(f"dispatch focuswindow address:{app['address']}")
    return "; ".join(cmds)


def events_path():
    """Hyprland's event socket (pushes "name>>data" lines)."""
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "hypr",
                        os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket2.sock")


def closed_addresses(lines):
    """The windows that closed, as `0x…` like `hyprctl clients` (events drop the 0x)."""
    out = []
    for line in lines:
        if line.startswith("closewindow>>"):
            addr = line[len("closewindow>>"):].strip()
            if addr:
                out.append(addr if addr.startswith("0x") else "0x" + addr)
    return out


class Events:
    """Hyprland's event socket, read in the GLib main loop (the dashboard's pattern): complete
    lines go to `on_line`. Tells the app when a flipped window was closed by its own ✕, which
    no click of ours would notice (2026-11-19). Any failure: no events, nothing breaks."""

    RETRY = 10                                      # seconds between reconnects after Hyprland went away

    def __init__(self, on_line, path=None):
        self._on_line, self._buf, self._sock, self._watch = on_line, b"", None, None
        self._path, self._retry, self._stopped = path, None, False
        if not self._connect():
            self._schedule_retry()

    def _connect(self):
        from gi.repository import GLib               # only here: the builders above stay GTK-free
        try:
            self._sock = socket.socket(socket.AF_UNIX)
            self._sock.connect(self._path or events_path())
            self._sock.setblocking(False)
            self._buf = b""
            self._watch = GLib.io_add_watch(self._sock.fileno(), GLib.PRIORITY_DEFAULT,
                                            GLib.IOCondition.IN | GLib.IOCondition.HUP, self._ready)
            return True
        except OSError:
            self._drop()
            return False

    def _schedule_retry(self):
        """Hyprland restarted (or wasn't there yet): try again every RETRY s until close()."""
        from gi.repository import GLib
        if self._stopped or self._retry is not None:
            return

        def again():
            if self._stopped:
                self._retry = None
                return False
            if self._connect():
                self._retry = None
                return False
            return True
        self._retry = GLib.timeout_add_seconds(self.RETRY, again)

    def _ready(self, _fd, _cond):
        try:
            data = self._sock.recv(65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            self._watch = None                       # returning False removes the watch
            self._drop()
            self._schedule_retry()
            return False
        self._on_data(data)
        return True

    def _on_data(self, data):
        self._buf += data
        *done, self._buf = self._buf.split(b"\n")        # a recv can end mid-line
        for line in done:
            if line:
                self._on_line(line.decode(errors="replace"))

    def close(self):
        """Stop for good (the app is closing)."""
        self._stopped = True
        if self._retry is not None:
            from gi.repository import GLib
            GLib.source_remove(self._retry)
            self._retry = None
        self._drop()

    def _drop(self):
        if self._watch is not None:
            from gi.repository import GLib
            GLib.source_remove(self._watch)
            self._watch = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


def batch(cmds):
    """Run a batch now (used by --toggle, where a quick blocking call is fine)."""
    if not cmds:
        return
    try:
        subprocess.run(["hyprctl", "--batch", no_warp(cmds)], capture_output=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass
