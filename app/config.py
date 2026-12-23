"""UYANIXUS app settings: paths, the models, and what the desk Claude may do.

Read this file to see exactly what the app lets Claude run. Anything not allowed
here is refused automatically (`--permission-prompts none`) and shows as a red
"denied" row in Steps — Claude never waits on a hidden prompt.
"""
import json
import os
import re
import shutil
import sys

import appsettings
import rules

HOME = os.path.expanduser("~")


def rule_path(path: str) -> str:
    """A path as Claude Code's permission rules want it: an absolute path takes a double
    slash ("//tmp/x"); a single leading slash means relative to the project (found live,
    2026-11-19: Edit(/tmp/…/**) still asked). ~/ paths stay as they are."""
    return "/" + path if path.startswith("/") and not path.startswith("//") else path
DESK = os.path.join(HOME, "development", "ai-desk")          # cwd: desk/CLAUDE.md rules apply
BRIDGE = os.path.join(HOME, "development", "ai-bridge")       # ask-<model> live here
VAULT = os.path.join(HOME, "Obsidian", "ObsidianMain")
NOTES = os.path.join(VAULT, "discussions")
DOCS = os.path.join(HOME, "development", "uyanixus", "docs")  # the vault's uyanixus/docs links here
# The user's own rule files (rules.py), shown in the vault as uyanixus/desk/rules/. UYANIXUS_RULES
# overrides it for tests.
RULES_DIR = os.environ.get("UYANIXUS_RULES") or os.path.join(HOME, "development", "uyanixus", "desk", "rules")
DESK_RULES = os.path.join(DESK, "CLAUDE.md")                  # the desk rules Claude Code loads from its cwd
REPO_DESK = os.path.join(HOME, "development", "uyanixus", "desk")
VAULT_DESK = os.path.join(VAULT, "uyanixus", "desk")          # a link to REPO_DESK: how Obsidian sees it
# A Project's / a System's own instructions (rules.scoped_prompt), one .md each. Overridable for tests.
PROJECT_INSTR = os.environ.get("UYANIXUS_PROJECT_INSTR") or os.path.join(REPO_DESK, "projects")
SYSTEM_INSTR = os.environ.get("UYANIXUS_SYSTEM_INSTR") or os.path.join(REPO_DESK, "systems")


def system_instr_path(slug: str) -> str:
    return os.path.join(SYSTEM_INSTR, f"{slug}.md")


def in_vault(path: str) -> str:
    """The path Obsidian knows a desk file by (obsidian://open needs a path inside the vault)."""
    real = os.path.realpath(path)
    if real == REPO_DESK or real.startswith(REPO_DESK + os.sep):
        return VAULT_DESK + real[len(REPO_DESK):]
    return path

# Conversations (the app's own record). UYANIXUS_DATA overrides it for tests: XDG_DATA_HOME
# is already set to the real directory on this machine, so it is no sandbox.
DATA = os.environ.get("UYANIXUS_DATA") or os.path.join(HOME, ".local", "share", "uyanixus")
# Claude plan usage: the ONE cache Waybar and the dashboard read too, written only by
# ~/.config/waybar/scripts/ai-usage-collect.sh (2026-12-10). The app reads it and asks the
# collector to refresh after a turn. Under a test sandbox (UYANIXUS_DATA) both stay inside it.
_SANDBOX = bool(os.environ.get("UYANIXUS_DATA"))
USAGE_CACHE = os.environ.get("UYANIXUS_USAGE_CACHE") or (
    os.path.join(DATA, "ai-usage", "claude.json") if _SANDBOX else os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"), "ai-usage", "claude.json"))
USAGE_REFRESH = [] if _SANDBOX else ["systemctl", "--user", "start", "--no-block", "ai-usage-collect.service"]
USAGE_STALE = 900               # seconds: the same as Waybar's ai-usage.sh and the dashboard
# Images: what you attach and the screenshots the app takes (per conversation, + shots/), and
# what the models send back (the bridge saves those). Claude may read both.
IMAGES = os.path.join(DATA, "images")
BRIDGE_IMAGES = os.path.join(HOME, ".local", "share", "ai-bridge", "images")
ATTACHMENTS = os.path.join(NOTES, "attachments")   # a saved note's images, in the vault

# id, label, palette colour (from the active look), fallback on Default (Default's own tones)
SPEAKERS = {
    "you":     ("You", None, None),              # the look's foreground
    "claude":  ("Claude", "amber", "#f5a623"),
    "chatgpt": ("ChatGPT", "green", "#22c55e"),
    "gemini":  ("Gemini", "blue", "#7db0ff"),
    "grok":    ("Grok", "purple", "#c084fc"),
    "local":   ("Local", "accent", "#7db0ff"),   # the offline page's models (localchat.py); not in MODELS
}
MODELS = ("chatgpt", "gemini", "grok")

# What the desk Claude may do without asking. The desk writes `~/development/ai-bridge/ask-…`
# (desk/CLAUDE.md); rules match the command text, so both spellings are listed.
ALLOWED_TOOLS = [
    *(f"Bash({p}/ask-{m}:*)" for m in MODELS for p in ("~/development/ai-bridge", BRIDGE)),
    "Read(~/Obsidian/ObsidianMain/**)",           # finding notes for ## Related; the system docs
    "Read(~/development/uyanixus/docs/**)",       # UYANIXUS's own docs (read-only)
    "Edit(~/Obsidian/ObsidianMain/discussions/**)",
    "Write(~/Obsidian/ObsidianMain/discussions/**)",
    "Glob", "Grep",
    # the app's own tools (uyanixus_mcp.py): Claude tells the app about decisions and the plan
    "mcp__uyanixus__record_decision", "mcp__uyanixus__propose_finalize", "mcp__uyanixus__set_plan",
    "mcp__uyanixus__add_project", "mcp__uyanixus__screenshot", "mcp__uyanixus__plan_step",
    "mcp__uyanixus__suggest_model", "mcp__uyanixus__set_research_brief",
    f"Read({rule_path(IMAGES)}/**)", f"Read({rule_path(BRIDGE_IMAGES)}/**)",
]

# The app's MCP server, started by `claude -p`. --strict-mcp-config keeps the user's other MCP
# servers out of the headless desk (none of their tools is allowed here anyway).
MCP_SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uyanixus_mcp.py")
MCP_CONFIG = json.dumps({"mcpServers": {"uyanixus": {"command": sys.executable,
                                                     "args": [MCP_SERVER]}}})


# Added to Claude's system prompt: what is different about running inside the app.
# (desk/CLAUDE.md, shared with the terminal desk, holds the discussion rules.)
APP_PROMPT = f"""You are running inside the UYANIXUS app (a GTK window), not a terminal.
- There are no permission prompts. Only the tools listed in ALLOWED_TOOLS in
  ~/development/uyanixus/app/config.py run; anything else is refused at once. If something
  you need is refused, tell the user that list is where to allow it. Don't suggest
  settings.json files or running interactively.
- Run every ask-chatgpt / ask-gemini / ask-grok as ONE bare command per Bash call: no `;`,
  `&&`, `|`, `2>&1`, `echo $?` or other commands around it (a chained command is refused).
  The exit code and the stderr lines come back to you anyway. Read `--help` only when
  you need to: run it on its own. Other shell commands (ls, cat, …) are not allowed; use
  Read, Glob and Grep for files.
- If an ask-* fails (any non-zero exit), don't retry it and don't try to diagnose or fix the
  bridge: the app checks and repairs it by itself and offers the user a Resend under that
  reply. Say in one line which model failed, then carry on with the models that answered.
- "The user's system" (Arch Linux + Hyprland + hand-built GTK4 tools) is documented in
  {VAULT}/arch-linux/docs/current-state.md (then desktop.md, dev-environment.md).
  UYANIXUS itself (bridge, desk, this app) is documented in {DOCS}/ — start at STATUS.md.
  Read those instead of exploring.
- The user watches the chat live and sees every step; keep your own messages short.
- Tokens: every tool call re-sends the whole conversation, so keep it small. Grep first, then
  Read only the lines you need (about 150 at a time); don't re-read what you've already read;
  put independent tool calls (reads, greps, edits) in ONE response, not one per turn.
- "[Fresh start: …]" means this session replaced a long one: the note it names (## Handoff
  first) is the summary of everything before. If a detail is missing there, Grep the
  conversation record it names (events.jsonl: one JSON line per message); never Read it whole.
- A "[Context …]" block lists what the user sent a model directly, with that model's chat
  link: continue the same chat with `--url <link>` when you ask that model next.
- Tell the app about the discussion with your uyanixus tools (they show in the app's
  Decisions and Plan tabs and the stage bar):
  - record_decision: when something is settled (the user agrees or decides, or the discussion
    clearly lands on a choice). Not for every idea; usually none or one per turn. proposed_by
    is honest: who first put it forward (you, chatgpt, gemini, grok, or user).
  - propose_finalize: once, when the main questions look settled and it could become a plan.
    After "not yet", don't propose again until something changes.
  - set_plan: only when the user asks to finalize, right after writing the plan note.
- Kinds: a new session's first message starts with "[Kind: Discussion]" or "[Kind: Plan & build]"
  (the user picks it; "[The user turned this conversation into …]" changes it).
  - Discussion: it ends in a conclusion, not a build. Never call set_plan; propose_finalize
    means "ready to conclude". Concluding = writing the note with `status: settled` and a
    `## Conclusion` (the answer, then where the models agreed and differed), no `## Plan`.
  - Plan & build: it may end in a plan (below); the user builds it here or elsewhere.
  - Research: it ends in a research brief; the app then runs the Knowledge Hub pipeline (Opus
    plans, Gemini researches, a script checks every source, ChatGPT reviews, Opus writes) and
    makes a verified study pack. Your job is the scoping: find out what the user wants to
    learn and why, their level, the questions the pack must answer, how deep (chapters, cards),
    sources to prefer or avoid, what to include or leave out, and debates to cover. Ask the
    models when it helps ("what would a good syllabus on X cover?"). Don't research the topic
    yourself and don't write the pack. Never call set_plan; propose_finalize means "ready for
    the brief". Writing the brief = the note with `status: planned` and a `## Research brief`
    (the fields as lines, see your CLAUDE.md), then set_research_brief with the same fields.
  - "[Pack: …]" names a finished study pack: answer only from its files (pack.md, cards/,
    sources.json; Grep first), cite card ids and [Sxx] sources, mark unverified claims as
    such, and say plainly when the pack doesn't cover a question.
- Finalizing = writing the note with `status: planned`, the project folder in `folder:` if
  known, and a `## Plan` checklist of concrete steps, then set_plan with the same title,
  folder and steps.
- Projects: a "[Project: …]" block names the system this conversation is about, its brief
  (in discussions/projects/), its folders and docs. You may read those folders (not write).
  - Read the brief first; open the docs and code only when the question needs them. If
    there's no brief yet, write it first (format: "Project briefs" in your CLAUDE.md), from
    the docs and the code, and ask the user to fill what you couldn't find.
  - The other models know nothing about the system. With every question, send a context
    pack cut from the brief for that question: what it does and its features for ChatGPT,
    its look and layout for Gemini; enough to answer well, never whole docs, no personal
    details.
  - Keep the brief current: after a Finalize (and when the block says the code changed),
    update its Decisions, Recent changes and Open ideas.
  - add_project: when the user asks you to add a system as a project (they confirm it).
- Images: "[Images attached: …]" lists images the user added; Read them to see them.
  - Send images to a model with `--image <path>` (repeatable) on the ask-* command; when a
    question is visual (a look, a layout, a design), send a screenshot or the image.
  - screenshot(project): a picture of that project's window (on screen, or drawn offscreen);
    it returns the file path. Read it yourself before sending it on.
  - Images a model sends back arrive as `![image](/path)` lines: Read them before you judge.
  - The user sees every image in the chat; say which images you sent to whom."""


# Claude's model and effort, picked in the composer (alias → label). "default" effort passes
# no --effort, so the CLI's own default applies.
# The aliases come first and always mean the newest of each family (saved picks use them); then
# every older model the CLI still serves, by full id (2026-11-27, each checked with one call).
# Fable needs usage credits on the user's plan (the CLI says so and stops), hence the label;
# Fable 5.1 / 5 need them too and are left out. Mythos is for verified organisations only.
CLAUDE_MODELS = [("opus", "Opus 5.5"), ("sonnet", "Sonnet 5.5"), ("haiku", "Haiku 5.5"),
                 ("fable", "Fable 5.2 · usage credits"),
                 ("claude-opus-5", "Opus 5"), ("claude-opus-4-8", "Opus 4.8"),
                 ("claude-opus-4-7", "Opus 4.7"), ("claude-opus-4-6", "Opus 4.6"),
                 ("claude-sonnet-5", "Sonnet 5"), ("claude-sonnet-4-6", "Sonnet 4.6"),
                 ("claude-haiku-4-5", "Haiku 4.5")]
EFFORTS = ["default", "low", "medium", "high", "xhigh", "max"]
# models that take fewer effort levels than EFFORTS (xhigh came with Opus 4.7; Haiku 4.5 has none)
MODEL_EFFORTS = {"claude-opus-4-6": ["default", "low", "medium", "high", "max"],
                 "claude-sonnet-4-6": ["default", "low", "medium", "high", "max"],
                 "claude-haiku-4-5": ["default"]}


def efforts(model: str | None) -> list[str]:
    """The effort levels `model` takes ("default" = no --effort, the model's own)."""
    return MODEL_EFFORTS.get(model or "", EFFORTS)
# Two picks, both yours (2026-11-22): talking (DEFAULT_PICK until you pick) and building
# (BUILD_MODEL with your talking effort until you pick one while a build runs). "Build it here"
# switches to the build pick; leaving the build switches back. Both are saved in prefs.json.
DEFAULT_PICK = {"model": "sonnet", "effort": "default"}
BUILD_MODEL = "opus"
# Past this context a discussion offers "Continue from a summary": a fresh session from the
# note's ## Handoff (every message re-sends the whole context, so a long one costs on each call).
FRESH_AT = 80_000

# Token diet (2026-11-20). Every tool call re-sends the whole conversation, so what sits in it
# is paid again on every call. Measured with Haiku: first-call context 30.2k → 13.8k tokens.
# - no skills/slash commands: the plugin skill listing alone was ~9k tokens and the desk uses none
# - only the built-in tools the desk uses (the uyanixus MCP tools still load)
# - compact at 120k (CLI minimum 100k) instead of growing to 270k as the 2026-11-19 build did
AUTOCOMPACT = 120_000
LEAN = ["--disable-slash-commands", "--tools", "Bash,Read,Edit,Write,Glob,Grep"]


# The Settings page's "Claude Code" section (appsettings.SECTIONS "claude"): the constants above and
# BUILD_AUTO_ALLOW below are the defaults; these read the user's pick at each session start.
def _setting(key, default):
    """The user's pick in Settings if they made one; else `default` (the constant here)."""
    _lbl, _hint, opts, registry_default = appsettings.specs()[key]
    stored = appsettings.read_prefs(DATA).get("settings")
    picked = stored.get(key) if isinstance(stored, dict) else None
    # Settings.set() stores only the keys the user changed (2026-11-27). Before that it stored
    # every key, so an older prefs.json may hold registry defaults the user never picked: while
    # the constant here differs from the registry default, such a value isn't taken as a pick.
    if picked not in [v for v, _l in opts] or (picked == registry_default and default != registry_default
                                                 and not stored.get("_picks_only")):
        return default
    return picked


def autocompact() -> int:
    try:
        return max(100_000, int(_setting("claude.autocompact", str(AUTOCOMPACT))))   # the CLI's minimum
    except ValueError:
        return AUTOCOMPACT


def fresh_at() -> int:
    try:
        return int(_setting("claude.fresh_at", str(FRESH_AT)))
    except ValueError:
        return FRESH_AT


def build_auto_allow() -> bool:
    return _setting("claude.build_asks", "no" if BUILD_AUTO_ALLOW else "yes") == "no"


def auto_title() -> bool:
    return _setting("claude.auto_title", "on") == "on"


def rules_off() -> list:
    off = appsettings.read_prefs(DATA).get("rules_off")
    return off if isinstance(off, list) else []


def rules_text(kind: str | None = None, build: bool = False) -> str:
    """The user's rules that are On and match this session (rules.py); "" when none."""
    return rules.prompt(RULES_DIR, kind, build, rules_off())


def instructions_sig(kind: str | None = None, build: bool = False, scoped=None) -> tuple:
    """What Claude reads at its start that the user can change: the rules' text and when the desk
    CLAUDE.md last changed, plus this conversation's project/system files. session.py restarts
    an idle session when this differs."""
    try:
        desk = os.path.getmtime(DESK_RULES)
    except OSError:
        desk = 0
    return rules_text(kind, build), rules.scoped_prompt(scoped, kind, build), desk


def pretty_model(model_id: str | None) -> str:
    """claude-sonnet-5-5 → Sonnet 5.5; an alias → its label; anything else as it is."""
    if not model_id:
        return ""
    m = re.match(r"claude-([a-z]+)-(\d+)-(\d+)", model_id)
    if m:
        return f"{m.group(1).capitalize()} {m.group(2)}.{m.group(3)}"
    return dict(CLAUDE_MODELS).get(model_id, model_id).split(" · ")[0]


def effort_label(effort: str | None) -> str:
    return "default effort" if not effort or effort == "default" else effort


def claude_bin() -> str:
    """Hyprland's PATH lacks ~/.local/bin, where `claude` is installed."""
    path = os.environ.get("PATH", "") + os.pathsep + os.path.join(HOME, ".local", "bin")
    return shutil.which("claude", path=path) or "claude"


def project_access(project: dict | None) -> tuple[list[str], list[str]]:
    """A project conversation may *read* its folders and docs: (--add-dir dirs, Read rules)."""
    if not project:
        return [], []
    dirs = []
    for p in list(project.get("folders") or []) + [os.path.dirname(d) for d in project.get("docs") or []]:
        if p and p not in dirs and not p.startswith(VAULT + os.sep) and p != VAULT \
                and os.path.isdir(p):              # a planned project's folder may not exist yet
            dirs.append(p)                         # the vault is readable already
    return dirs, [f"Read({rule_path(d)}/**)" for d in dirs]


# the sentence BUILD_PROMPT's {approval} becomes: Settings › Build asks permission (No / Yes)
BUILD_APPROVAL = {
    True: "Nothing asks for approval in a build (the user's choice): commands (Bash) and file tools\n"
          "  run at once, so it's on you to keep every write inside the copy.",
    False: "Commands (Bash) wait for the user's OK in the app (the user's choice; ones they allowed\n"
           "  for this project run at once), edits inside the copy run at once. Keep every write\n"
           "  inside the copy.",
}
BUILD_PROMPT = """Build mode is on: you build ONE step of the approved plan, in a build copy, while
the user watches in the app.
- Fresh session per step (token diet, 2026-11-22): you don't see the discussion. The plan note's
  ## Handoff is the whole discussion, summarised; its ## Plan has the steps; the message names
  your step and what the earlier steps changed. Trust those instead of re-exploring; if a detail
  is missing, Grep the conversation record (path in the message) for it, never Read it whole.
- Work ONLY in the build copy: {copies} (inside {work}). It mirrors the live folder(s) {live};
  never write the live folder (the user applies the result with Accept after a review).
  {approval} The other folders in {work} are
  links to the LIVE system (so imports work): read them, never write them.
- For systems under ~/.config, the house rules apply: section 16 of
  ~/Obsidian/ObsidianMain/arch-linux/CLAUDE.md (Grep for "House Rules", then Read that range).
- Edit in batches: make all the edits the step needs in one response (parallel Edit calls), not
  one edit per turn; each extra turn re-sends the whole conversation.
- Your step: plan_step(step, "doing"); do it; check it in the copy (run its tests, or
  screenshot(project, build=true) for anything visual); then plan_step(step, "done", note) with
  ONE line on what changed and where (files, names): the next step's session only gets that
  line. If you can't finish it: plan_step(step, "blocked", note) and say what you need.
- Then END YOUR TURN. Don't start the next step: the user reads your step and presses Continue,
  and the app starts the next one in a fresh session.
- Ask a model when it helps (a design choice, a second look): ask-* as usual; for anything
  visual, send a screenshot of the copy with --image.
- Keep your messages short; the user sees every edit as a diff and every step in the Plan tab."""
# Build mode asks nothing (user, 2026-11-25: ~60 cards per build, nearly all test runs): every
# permission request is allowed at once and listed in Steps as "allowed (auto)". False brings
# back the Deny / Allow once / Always strip. The step pause stays: every step waits for Continue.
BUILD_AUTO_ALLOW = True


def image_dirs() -> list[str]:
    """The image folders Claude may read (made here: --add-dir needs them to exist)."""
    for d in (IMAGES, BRIDGE_IMAGES):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    return [d for d in (IMAGES, BRIDGE_IMAGES) if os.path.isdir(d)]


def claude_argv(resume: str | None = None, name: str | None = None,
                model: str | None = None, effort: str | None = None,
                project: dict | None = None, build: dict | None = None,
                record: str | None = None, kind: str | None = None, scoped=None) -> list[str]:
    """`build` = {work, copies, live: [folders], bash: [allowed prefixes]}: Build mode.
    `record` = this conversation's folder (meta.json, events.jsonl): Claude may Grep it for a
    detail the note's Handoff missed, after a fresh start.
    `kind` = the conversation's kind ("discussion" | "build"): which of the user's rules apply."""
    dirs, reads = project_access(project)
    if record and os.path.isdir(record):
        dirs, reads = [*dirs, record], [*reads, f"Read({rule_path(record)}/**)"]
    prompt, prompts, extra = APP_PROMPT, ["--permission-prompts", "none"], []
    if build:
        work = build["work"]
        dirs = [*dirs, work]
        # edits are auto-allowed in the copied folders only: work/ also holds links to the live
        # siblings (for imports), and a write through one of those would reach the live system
        extra = [f"Read({rule_path(work)}/**)"]
        for c in build.get("copies") or [work]:
            extra += [f"Edit({rule_path(c)}/**)", f"Write({rule_path(c)}/**)"]
        extra += [f"Bash({b}:*)" for b in build.get("bash") or []]
        prompts = ["--permission-prompts", "host", "--permission-prompt-tool", "stdio"]
        prompt = APP_PROMPT + "\n" + BUILD_PROMPT.format(
            approval=BUILD_APPROVAL[build_auto_allow()],
            work=work, copies=", ".join(build.get("copies") or [work]),
            live=", ".join(build.get("live") or []) or "(a new project)")
    own = rules_text(kind, bool(build))
    if own:
        prompt = prompt + "\n\n" + own
    # a System's, then a Project's own instructions (scoped = [(heading, path)], most general first)
    mine = rules.scoped_prompt(scoped, kind, bool(build))
    if mine:
        prompt = prompt + "\n\n" + mine
    argv = [claude_bin(), "-p",
            "--input-format", "stream-json", "--output-format", "stream-json",
            "--verbose", "--include-partial-messages",
            *prompts,
            "--add-dir", VAULT, DOCS, *image_dirs(), *dirs,
            "--append-system-prompt", prompt,
            "--mcp-config", MCP_CONFIG, "--strict-mcp-config",
            *LEAN, "--autocompact", str(autocompact()),
            "--allowedTools", *ALLOWED_TOOLS, *reads, *extra]
    if model:
        argv += ["--model", model]
    if effort and effort != "default" and effort in efforts(model):   # else the model's own default
        argv += ["--effort", effort]
    if name:
        argv += ["--name", name]
    if resume:
        argv += ["--resume", resume]
    return argv


def ask_bin(model: str) -> str:
    return os.path.join(BRIDGE, f"ask-{model}")


# Knowledge Hub (2026-12-08): Research conversations run its `kh` runner as a background
# process and open finished packs in its reader. KH_BIN / KH_READER override them for tests.
KNOWLEDGE_HUB = os.path.join(HOME, "development", "knowledge-hub")
RESEARCH = os.path.join(DATA, "research")          # per conversation: brief.md, run.jsonl


def kh_bin() -> str:
    return os.environ.get("KH_BIN") or os.path.join(KNOWLEDGE_HUB, "kh")


def khreader_bin() -> str:
    return os.environ.get("KH_READER") or os.path.join(KNOWLEDGE_HUB, "reader", "khreader")
