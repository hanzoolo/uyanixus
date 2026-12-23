"""The app's own settings (the Settings page, ⚙ in the header). No GTK.

A small registry: SECTIONS lists each section and its settings, so a new setting (or a new
theme style) is one entry here; the Settings page draws whatever is listed. Values live in
DATA/prefs.json under "settings", next to the model/effort pick and the open panels.

(Named appsettings, not settings: the app's folder comes first on sys.path, ahead of
~/.config/controlpanel, so a module name used there would be shadowed.)
"""
import json
import os

PREFS_FILE = "prefs.json"

# section id, title, [(key, label, hint, [(value, label)], default)]
SECTIONS = [
    ("appearance", "Appearance", [
        ("appearance.mode", "Mode",
         "Auto follows the active Look (dark or light); Light and Dark are for this app only.",
         [("auto", "Auto"), ("light", "Light"), ("dark", "Dark")], "auto"),
        ("appearance.style", "Style",
         "Classic is the look before the redesign; Liquid Glass shows the blurred desktop "
         "through the window.",
         [("glass", "Liquid Glass"), ("classic", "Classic")], "glass"),
        # (2026-11-28, the user's ask) reading comfort: the replies' boxes, the column, the size
        ("appearance.replies", "Reply style",
         "Outlined: every reply in a box with its model's coloured outline. Boxes: the same boxes "
         "without outlines. Clean: Claude's replies are plain text, like ChatGPT, and the other "
         "models' answers sit in soft cards. Plain: no boxes at all, the name line says who speaks.",
         [("outlined", "Outlined"), ("boxes", "Boxes"), ("clean", "Clean"), ("plain", "Plain")], "clean"),
        ("appearance.bubbles", "Message boxes",
         "For the boxes that remain (your messages, the cards): Solid keeps them easy to read over "
         "any desktop; See-through lets the blurred desktop show through them (Liquid Glass only: "
         "Classic's are always solid).",
         [("solid", "Solid"), ("glass", "See-through")], "solid"),
        ("appearance.width", "Text width",
         "Centred keeps the messages in a reading column in the middle, like ChatGPT; Full width "
         "spreads them over the whole chat area. The text box stays centred either way.",
         [("centred", "Centred"), ("full", "Full width")], "centred"),
        ("appearance.text", "Message text",
         "The size of the messages and the text box (Regular is ChatGPT's, 16 px). The rest of "
         "the app keeps its size; Ctrl+scroll or Ctrl +/− makes everything bigger.",
         [("14", "Small"), ("16", "Regular"), ("18", "Large")], "16"),
        # (2026-12-13, the user's ask) the Outcomes cards: 2-line excerpts or the whole text
        ("appearance.outcomes", "Outcome cards",
         "Short: each card shows 2 lines of About and Outcome, cut with … (Details ▾ has the "
         "rest). Full: the whole summary and conclusion, lists kept. The Outcomes page has the "
         "same switch next to its filters.",
         [("short", "Short"), ("full", "Full text")], "short"),
    ]),
    ("local", "Offline models", [
        ("local.num_ctx", "Context length",
         "How much of a chat the local model sees, in tokens. Bigger remembers more but uses more "
         "RAM and is slower on this CPU-only machine; Ollama's own default here is 4096.",
         [("2048", "2048"), ("4096", "4096"), ("8192", "8192")], "4096"),
        ("local.keep_alive", "Keep in memory",
         "How long a model stays in RAM after it answers, so the next reply starts at once. It holds "
         "2–5 GB while loaded; the page's Unload button frees it any time. Ollama's own default is 5 min.",
         [("0", "Don't keep"), ("1m", "1 min"), ("5m", "5 min"), ("30m", "30 min"),
          ("-1", "Until I unload")], "5m"),
    ]),
    # read by config.py at each session start (config.fresh_at / autocompact / build_auto_allow)
    ("claude", "Claude Code", [
        ("claude.fresh_at", "Offer a fresh start at",
         "When a discussion's context passes this, the app offers \"Continue from a summary\": a new "
         "session that starts from the note's Handoff. Every message re-sends the whole context, so "
         "lower is cheaper; higher keeps more of the conversation word for word.",
         [("60000", "60k"), ("80000", "80k"), ("120000", "120k")], "80000"),
        ("claude.autocompact", "Compact at",
         "Claude Code summarises the older part of a session itself when its context reaches this. "
         "The CLI's minimum is 100k. Applies when a session next starts.",
         [("100000", "100k"), ("120000", "120k"), ("160000", "160k")], "120000"),
        ("claude.build_asks", "Build asks permission",
         "No: in Build mode every command runs at once, inside the build copy, and Steps lists it as "
         "\"allowed (auto)\". Yes: each command waits for Deny / Allow once / Always.",
         [("no", "No (auto)"), ("yes", "Yes")], "no"),
        ("claude.auto_title", "Name new conversations",
         "On: after Claude's first reply, Claude Haiku reads your first message and the start of "
         "the reply and writes a 3–6 word title (one small call, a few hundred tokens). Off: the "
         "title is your first message, cut at a whole word. Renaming always wins.",
         [("on", "On"), ("off", "Off")], "on"),
    ]),
]


def specs():
    """{key: (label, hint, options, default)} for every registered setting."""
    return {key: (lbl, hint, opts, default)
            for _sid, _title, items in SECTIONS for key, lbl, hint, opts, default in items}


def defaults():
    return {key: s[3] for key, s in specs().items()}


def valid(values) -> dict:
    """`values` with every registered key present and every value one of its options."""
    out = defaults()
    if isinstance(values, dict):
        for key, (_l, _h, opts, _d) in specs().items():
            if values.get(key) in [v for v, _lbl in opts]:
                out[key] = values[key]
    return out


def read_prefs(data_dir) -> dict:
    try:
        with open(os.path.join(data_dir, PREFS_FILE)) as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def update_prefs(data_dir, **keys) -> bool:
    """Merge `keys` into prefs.json (atomic), keeping whatever else it holds."""
    d = read_prefs(data_dir)
    d.update(keys)
    try:
        os.makedirs(data_dir, exist_ok=True)
        tmp = os.path.join(data_dir, PREFS_FILE + ".tmp")
        with open(tmp, "w") as fh:
            json.dump(d, fh)
        os.replace(tmp, os.path.join(data_dir, PREFS_FILE))
    except OSError:
        return False
    return True


class Settings:
    """The current values; set() saves at once."""

    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.values = valid(read_prefs(data_dir).get("settings"))

    def get(self, key):
        return self.values.get(key, defaults().get(key))

    def set(self, key, value) -> bool:
        """Change one setting (ignored if it isn't one of its options); True if it changed."""
        opts = specs().get(key)
        if opts is None or value not in [v for v, _l in opts[2]] or self.values.get(key) == value:
            return False
        self.values[key] = value
        # only what the user picked is stored (marked "_picks_only"), so a default left alone keeps
        # following config.py. An older file stored every key: its registry defaults weren't picks.
        stored = read_prefs(self.data_dir).get("settings")
        stored = stored if isinstance(stored, dict) else {}
        legacy, sp = not stored.get("_picks_only"), specs()
        picks = {k: v for k, v in stored.items() if k in sp and not (legacy and v == sp[k][3])}
        picks[key] = value
        picks["_picks_only"] = True
        update_prefs(self.data_dir, settings=picks)
        return True
