"""Markdown (as the bridge returns it) → blocks with Pango markup. No GTK: tested offline.

Covers what model replies actually use: headings, paragraphs, bullet / numbered lists,
fenced code, pipe tables, block quotes, rules, and inline **bold**, *italic*, `code`,
~~strike~~ and [links](url). Everything else stays as escaped text — never broken markup.

Structured replies (2026-11-28, the user's ask: replies read like a plain chat log). Claude marks
what a part of its reply *is* with Obsidian's own callout syntax, so a saved note reads the same
in Obsidian and a model that ignores it still writes plain Markdown:

    > [!decision] Store tasks in SQLite        a card by meaning (decision, warning, idea, tip …)
    > [!note]- Why not JSON?                    "-" folded, "+" foldable but open
    > [!stance] ChatGPT                         one model's position; back-to-back ones sit in columns
    > [!options] Which way?                     lettered choices (list items); a click fills the text box
    > [!ask] Keep the old file?                 a question with suggested answers (list items) as chips
    ==key words==                               highlighted;  - [ ] / - [x]  checklist items
"""
import os
import re
from html import escape

_FENCE = re.compile(r"^\s*(```|~~~)\s*([\w+#.-]*)\s*$")
_HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
# A line that is only an image with a local path: the bridge writes ![image](/abs/path) for
# images a model sent back; Obsidian-style ![[file]] embeds are kept as text.
_IMAGE = re.compile(r"^\s*!\[([^\]]*)\]\((/[^)\s]+|~/[^)\s]+)\)\s*$")
_TROW = re.compile(r"^\s*\|.*\|\s*$")
_TSEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")

_CODE = re.compile(r"`([^`\n]+)`")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__")
_ITAL = re.compile(r"(?<![*\w])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![*\w])|(?<![_\w])_(?=\S)([^_\n]+?)(?<=\S)_(?![_\w])")
_STRIKE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_BARE = re.compile(r"(?<![\"'=>])\bhttps?://[^\s<]+[^\s<.,;:!?)\]'\"]")
_MARK = re.compile(r"==(?=[^\s=])(.+?)(?<=[^\s=])==")
_CALLOUT = re.compile(r"^\[!([\w-]+)\]([+-]?)\s*(.*?)\s*$")
_CHECK = re.compile(r"^\[([ xX])\]\s+(.*)$")
# an option's own letter: "**A** — text", "**A.** text", "A) text"
_LETTER = re.compile(r"^(?:\*\*([A-Z0-9])[.):]?\*\*[.):]?|([A-Z])[.):])\s*(?:[—–:-]\s*)?(.*)$")
MARK_BG = "#e5b93a"     # ==highlight==: a highlighter amber at 30 %, reads on dark and light

# callout kind → (tone, glyph, default title). Tones are CSS classes (app.css: .md-callout.t-*),
# coloured from the mode's palette. Obsidian's own kinds are here too, so its notes read right.
_KINDS = {}
for _names, _meta in (
        (("decision", "decided"), ("amber", "◆", "Decision")),
        (("important",), ("amber", "!", "Important")),
        (("differ", "disagree"), ("amber", "≠", "Where they differ")),
        (("warning", "caution", "attention"), ("red", "!", "Warning")),
        (("danger", "error", "bug"), ("red", "!", "Danger")),
        (("failure", "fail", "missing"), ("red", "✕", "Failed")),
        (("idea",), ("blue", "✦", "Idea")),
        (("info", "note"), ("blue", "i", "Note")),
        (("question", "help", "faq"), ("blue", "?", "Question")),
        (("todo",), ("blue", "☐", "To do")),
        (("example",), ("blue", "›", "Example")),
        (("tip", "hint"), ("green", "➤", "Tip")),
        (("success", "check", "done"), ("green", "✓", "Done")),
        (("agree", "agreed"), ("green", "✓", "Where they agree")),
        (("summary", "abstract", "tldr"), ("grey", "≡", "Summary")),
        (("quote", "cite"), ("grey", "❝", "Quote")),
        (("stance",), ("grey", "", "")),
        (("options", "choices", "choose"), ("blue", "⇄", "Options")),
        (("ask", "your-call"), ("blue", "?", "Your call"))):
    for _n in _names:
        _KINDS[_n] = _meta


def callout_kind(kind: str) -> tuple[str, str, str]:
    """(tone, glyph, default title) for a callout kind; an unknown kind is a grey card titled
    after itself (Obsidian does the same)."""
    k = kind.lower()
    return _KINDS.get(k) or ("grey", "•", k.replace("-", " ").capitalize())


def plain(text: str) -> str:
    """Markdown → the words only (for a click that puts an option into the text box)."""
    text = _LINK.sub(lambda m: m.group(1), text)
    text = re.sub(r"\*\*|__|`|==|~~", "", text)
    return " ".join(text.split())


def inline(text: str) -> str:
    """One line of Markdown → Pango markup (escaped first, so model text can't break it)."""
    slots = []

    def keep(markup):
        slots.append(markup)
        return f"\x00{len(slots) - 1}\x00"

    text = _CODE.sub(lambda m: keep(f"<tt>{escape(m.group(1), quote=False)}</tt>"), text)
    text = _LINK.sub(lambda m: keep(f'<a href="{escape(m.group(2))}">{escape(m.group(1), quote=False)}</a>'),
                     text)
    text = _BARE.sub(lambda m: keep(f'<a href="{escape(m.group(0))}">{escape(m.group(0), quote=False)}</a>'),
                     text)
    text = escape(text, quote=False)
    text = _BOLD.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = _ITAL.sub(lambda m: f"<i>{m.group(1) or m.group(2)}</i>", text)
    text = _STRIKE.sub(lambda m: f"<s>{m.group(1)}</s>", text)
    text = _MARK.sub(lambda m: f'<span background="{MARK_BG}" bgalpha="30%">{m.group(1)}</span>', text)
    return re.sub(r"\x00(\d+)\x00", lambda m: slots[int(m.group(1))], text)


def _cells(row: str) -> list[str]:
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row)]


WRAP_AT = 60   # a paragraph line this long, followed by more text, was hard-wrapped


def _join_para(lines: list[str]) -> str:
    """Re-flow hard-wrapped paragraphs (notes and Claude wrap at ~80 columns) so they fill the
    bubble's width. Short lines keep their line break (addresses, verse, "label\nvalue" pairs),
    and a line ending in two spaces or a backslash is always a break, as in Markdown."""
    out = inline(lines[0].rstrip("\\").rstrip()) if len(lines) == 1 else ""
    if len(lines) == 1:
        return out
    parts = []
    for n, ln in enumerate(lines):
        hard = ln.endswith("  ") or ln.endswith("\\")
        text = inline(ln.rstrip("\\").rstrip())
        parts.append(text)
        if n < len(lines) - 1:
            parts.append(" " if len(ln.rstrip()) >= WRAP_AT and not hard else "\n")
    return "".join(parts)


def blocks(md: str) -> list[tuple]:
    """→ [("heading", level, markup) | ("para", markup) | ("list", [(indent, marker, markup)])
          | ("code", lang, text) | ("table", [[markup]], has_header) | ("quote", markup) | ("rule",)
          | ("image", path, alt)
          | ("callout", kind, tone, glyph, fold, title_markup, [inner blocks])   fold: "" | "-" | "+"
          | ("options", title_markup, intro_markup, [(letter, markup, plain)])
          | ("ask", title_markup, intro_markup, [(markup, plain)])]
    List items carry "☐" / "☑" as their marker for a checklist line."""
    lines = (md or "").replace("\r\n", "\n").split("\n")
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append(("para", _join_para(para)))
            para.clear()

    while i < len(lines):
        ln = lines[i]
        f = _FENCE.match(ln)
        if f:
            flush()
            fence, lang, body = f.group(1), f.group(2), []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                body.append(lines[i])
                i += 1
            out.append(("code", lang, "\n".join(body)))
            i += 1
            continue
        if not ln.strip():
            flush()
            i += 1
            continue
        h = _HEAD.match(ln)
        if h:
            flush()
            out.append(("heading", len(h.group(1)), inline(h.group(2))))
            i += 1
            continue
        if _RULE.match(ln):
            flush()
            out.append(("rule",))
            i += 1
            continue
        im = _IMAGE.match(ln)
        if im:
            flush()
            out.append(("image", os.path.expanduser(im.group(2)), im.group(1)))
            i += 1
            continue
        if _TROW.match(ln) and i + 1 < len(lines) and _TSEP.match(lines[i + 1]):
            flush()
            rows = [[inline(c) for c in _cells(ln)]]
            i += 2
            while i < len(lines) and _TROW.match(lines[i]):
                rows.append([inline(c) for c in _cells(lines[i])])
                i += 1
            out.append(("table", rows, True))
            continue
        if ln.lstrip().startswith(">"):
            flush()
            q = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                q.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            c = _CALLOUT.match(q[0])
            if c:
                out.append(_callout(c.group(1), c.group(2), c.group(3), q[1:]))
            else:
                out.append(("quote", "\n".join(inline(x) for x in q)))
            continue
        m = _ITEM.match(ln)
        if m:
            flush()
            items = []
            while i < len(lines):
                m = _ITEM.match(lines[i])
                if m:
                    indent = len(m.group(1).expandtabs(4)) // 2
                    mark, text = ("•" if m.group(2) in "-*+" else m.group(2)), m.group(3)
                    ck = _CHECK.match(text) if mark == "•" else None
                    if ck:                                   # - [ ] / - [x]: a checklist line
                        mark, text = ("☐" if ck.group(1) == " " else "☑"), ck.group(2)
                    items.append([indent, mark, text])
                elif lines[i].strip() and items and lines[i].startswith(" ") \
                        and not _FENCE.match(lines[i]):
                    items[-1][2] += " " + lines[i].strip()      # wrapped continuation line
                else:
                    break
                i += 1
            out.append(("list", [(d, mk, inline(t)) for d, mk, t in items]))
            continue
        para.append(ln)
        i += 1
    flush()
    return out


def _items(body: list[str]) -> tuple[list[str], list[str]]:
    """A callout body's list items (continuation lines joined) and its other text lines."""
    items, other = [], []
    for ln in body:
        m = _ITEM.match(ln)
        if m:
            items.append(m.group(3).strip())
        elif ln.strip() and items and ln.startswith(" "):
            items[-1] += " " + ln.strip()
        elif ln.strip():
            other.append(ln)
    return items, other


def _callout(kind: str, fold: str, title: str, body: list[str]) -> tuple:
    tone, glyph, default = callout_kind(kind)
    k = kind.lower()
    head = inline(title) if title else ""
    if _KINDS.get(k) is _KINDS["options"]:
        items, other = _items(body)
        opts = []
        for n, t in enumerate(items):
            m = _LETTER.match(t)
            letter, rest = ((m.group(1) or m.group(2)), m.group(3)) if m else (chr(65 + n % 26), t)
            opts.append((letter, inline(rest), plain(rest)))
        return ("options", head or default, _join_para(other) if other else "", opts)
    if _KINDS.get(k) is _KINDS["ask"]:
        items, other = _items(body)
        return ("ask", head or default, _join_para(other) if other else "",
                [(inline(t), plain(t)) for t in items])
    return ("callout", k, tone, glyph, fold, head or default, blocks("\n".join(body)))
