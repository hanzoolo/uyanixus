"""The user's own rule files: desk/rules/*.md, added to Claude's instructions. No GTK.

Each rule is a small Markdown file the user writes (in Obsidian: uyanixus/desk/rules/):

    ---
    title: Short answers            # optional; else the first "# heading", else the file name
    applies: always                 # always | discussion | plan | build   (default: always)
    ---
    Answer in at most five bullet points unless I ask for detail.

- always      every Claude session the app starts
- discussion  a Discussion conversation's chat
- plan        a Plan & build conversation's chat (not its build steps)
- build       each build step (Build mode)

A rule switched Off in Settings is listed in prefs.json "rules_off" (by file name). The text of
the rules that are On and match is appended to the system prompt after the app's own rules
(config.claude_argv). Claude reads them when its session starts; session.py restarts an idle
session when the text changes, so an edit applies from the next message.

A broken rule (unreadable, empty, unknown `applies`) is skipped and reported in Settings; a
session never fails over one.
"""
import os
import re

APPLIES = {"always": "Always", "discussion": "Discussions", "plan": "Plan & build",
           "build": "Build steps", "research": "Research"}
HEADER = ("## The user's own rules (desk/rules/)\n"
          "The user wrote these for you. They add to the rules above; where one conflicts, follow "
          "the user's rule, unless it would break a tool or the note format (then say so).")
TEMPLATE = """---
title: {title}
applies: always     # always | discussion | plan | build | research
---
Write the instruction here, in plain words, as you would tell Claude yourself.
"""
_FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
_HEADING = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.M)


def tokens(chars: int) -> int:
    """About how many tokens this many characters cost (English prose: ~4 chars a token)."""
    return (chars + 3) // 4


def parse(text: str, name: str) -> dict:
    """{title, applies, body, problem}. `problem` is None for a usable rule."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")   # a BOM or CRLF file (not from Obsidian)
    meta, body = {}, text
    m = _FRONT.match(text)
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            key, sep, val = line.partition(":")
            if sep:
                # a comment needs a space before its #, so "title: C# tips" keeps its #
                meta[key.strip().lower()] = re.split(r"\s#", val, maxsplit=1)[0].strip().strip("\"'")
    body = body.strip()
    h = _HEADING.search(body)
    title = meta.get("title") or (h.group(1) if h else os.path.splitext(name)[0].replace("-", " "))
    applies = (meta.get("applies") or "always").lower()
    problem = None
    if applies not in APPLIES:
        problem = f"unknown applies: {applies} (use always, discussion, plan or build)"
    elif not body:
        problem = "empty: write the instruction below the --- line"
    return {"title": title, "applies": applies, "body": body, "problem": problem}


def scan(rules_dir: str) -> list[dict]:
    """Every *.md in the folder, sorted by file name (number them to order them):
    [{name, path, title, applies, body, chars, tokens, mtime, problem}]."""
    out = []
    try:
        names = sorted(n for n in os.listdir(rules_dir) if n.endswith(".md") and not n.startswith("."))
    except OSError:
        return out
    for name in names:
        path = os.path.join(rules_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            mtime = os.path.getmtime(path)
        except (OSError, UnicodeDecodeError) as e:
            out.append({"name": name, "path": path, "title": name, "applies": "always", "body": "",
                        "chars": 0, "tokens": 0, "mtime": 0, "problem": f"unreadable: {e}"})
            continue
        r = parse(text, name)
        r.update(name=name, path=path, chars=len(r["body"]), tokens=tokens(len(r["body"])),
                 mtime=mtime)
        out.append(r)
    return out


def matches(applies: str, kind: str | None, build: bool) -> bool:
    """kind: the conversation's kind ("discussion" | "build" = Plan & build); build: a build step."""
    if applies == "always":
        return True
    if build:
        return applies == "build"
    if applies == "discussion":
        return kind in (None, "discussion")       # no kind yet: a new conversation is a Discussion
    if applies == "plan":
        return kind == "build"
    if applies == "research":
        return kind == "research"
    return False


def active(rules: list[dict], kind: str | None, build: bool, off) -> list[dict]:
    off = set(off or ())
    return [r for r in rules if not r["problem"] and r["name"] not in off
            and matches(r["applies"], kind, build)]


def prompt(rules_dir: str, kind: str | None, build: bool, off) -> str:
    """The text appended to the system prompt; "" when no rule is On and matching."""
    act = active(scan(rules_dir), kind, build, off)
    if not act:
        return ""
    return HEADER + "\n\n" + "\n\n".join(f"### {r['title']}\n{r['body']}" for r in act)


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:60] or "rule"


def create(rules_dir: str, title: str) -> str | None:
    """A new rule file from the template (never overwrites: -2, -3 … on a clash); its path."""
    title = " ".join(title.split()) or "New rule"
    try:
        os.makedirs(rules_dir, exist_ok=True)
        base = slug(title)
        for i in range(1, 100):
            path = os.path.join(rules_dir, f"{base}{'' if i == 1 else f'-{i}'}.md")
            try:
                with open(path, "x", encoding="utf-8") as fh:
                    fh.write(TEMPLATE.format(title=title.replace("\n", " ")))
                return path
            except FileExistsError:
                continue
    except OSError:
        return None
    return None


def markdown_sections(text: str) -> list[tuple[str, int]]:
    """A Markdown file's `## ` sections with their size in tokens: [(heading, tokens)], with
    whatever stands before the first one as "(top)". For the Settings page's desk/CLAUDE.md row."""
    out, title, start, lines = [], "(top)", 0, text.splitlines(keepends=True)
    fence = False
    pos = 0
    for line in lines:
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and line.startswith("## "):
            if pos > start:
                out.append((title, tokens(pos - start)))
            title, start = line[3:].strip(), pos
        pos += len(line)
    if pos > start:
        out.append((title, tokens(pos - start)))
    return out


# ---------------------------------------------------------------- scoped instructions ----
# A Project's instructions (desk/projects/<slug>.md) and a System's (desk/systems/<slug>.md):
# the same format as a rule (title, applies, body), appended after the user's rules, most
# general first: system, then project. config.claude_argv(scoped=…) adds them.

SCOPED_TEMPLATE = """---
title: {title}
applies: always     # always | discussion | plan | build | research
# Below the closing line, write how Claude should work here (tone, focus, what to avoid).
# Claude follows it in every conversation of this project or system, build steps included.
# An empty file means no instructions.
---
{body}
"""


def scoped_prompt(entries, kind: str | None, build: bool) -> str:
    """entries = [(heading, path)]: each existing, usable file whose `applies` matches, as
    "## <heading> (<file>)" + its body. "" when none applies."""
    out = []
    for heading, path in entries or ():
        try:
            with open(path, encoding="utf-8") as fh:
                r = parse(fh.read(), os.path.basename(path))
        except (OSError, UnicodeDecodeError):
            continue
        if r["problem"] or not matches(r["applies"], kind, build):
            continue
        out.append(f"## {heading} ({os.path.basename(os.path.dirname(path))}/{os.path.basename(path)})\n"
                   f"{r['body']}")
    return "\n\n".join(out)


def read_body(path: str) -> str:
    """The instructions without their frontmatter ("" for a missing file)."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError):
        return ""
    text = text.lstrip("﻿").replace("\r\n", "\n")
    m = _FRONT.match(text)
    return (text[m.end():] if m else text).strip()


def write_body(path: str, body: str, title: str) -> bool:
    """Replace the instructions, keeping the file's frontmatter (or writing a new one)."""
    head = None
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read().lstrip("﻿").replace("\r\n", "\n")
        m = _FRONT.match(text)
        if m:
            head = text[:m.end()].rstrip("\n") + "\n"
    except (OSError, UnicodeDecodeError):
        pass
    if head is None:
        new = SCOPED_TEMPLATE.format(title=" ".join(title.split()), body=body.strip())
    else:
        new = head + body.strip() + "\n"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(new)
        os.replace(tmp, path)
    except OSError:
        return False
    return True


def free_name(folder: str, title: str) -> str:
    """A file name in `folder` from `title` that isn't taken yet (slug, slug-2, …)."""
    base = slug(title)
    for i in range(1, 1000):
        name = f"{base}{'' if i == 1 else f'-{i}'}.md"
        if not os.path.exists(os.path.join(folder, name)):
            return name
    return f"{base}-{os.getpid()}.md"
