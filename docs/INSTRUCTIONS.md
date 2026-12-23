# How Claude is instructed in UYANIXUS

Everything that tells the app's Claude what to do: what it reads, in what order, when, and what
it costs in tokens. It also covers how to change each part or add your own.

The short version lives in the app: **⚙ Settings › Claude Code**. It lists the same layers, with
live token counts, **View** and **Obsidian ↗** buttons, and your rules with On/Off switches.

## The one idea behind it

Claude doesn't remember anything between messages. Every message re-sends **the instructions
plus the whole conversation so far**. That has two consequences:

1. **Instructions cost tokens on every message.** A 1,000-token rule in a 30-message
   conversation is paid 30 times. That's why the files are kept short, and why Settings shows
   "≈ tokens" next to each one.
2. **Instructions are read when a session starts.** Claude Code builds its system prompt once,
   when the app starts the `claude -p` process. To pick up an edit, the process has to start
   again. The app does that for you (see *When a change takes effect*).

## The layers, in order

```
 claude -p, started by the app in ~/development/ai-desk
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │ ① Claude Code's own system prompt       built in                 not ours    │
 │ ② desk/CLAUDE.md                        auto-loaded from cwd     Markdown ✎  │
 │ ③ APP_PROMPT        (app/config.py)     --append-system-prompt   code        │
 │ ③b BUILD_PROMPT     (app/config.py)     build steps only         code        │
 │ ④ your rules        (desk/rules/*.md)   appended after ③         Markdown ✎  │
 │ ⑤ system instr.     (desk/systems/…)    a system's conversations Markdown ✎  │
 │ ⑥ project instr.    (desk/projects/…)   a project's conversations Markdown ✎ │
 └──────────────────────────────────────────────────────────────────────────────┘
        ▲ read once per session start          ▼ then, for every message:
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │ ⑦ message notes  [Kind] [Project: brief] [Context] [Images] [Fresh start]    │
 │                  — put in front of your text by the app                      │
 │    your message                                                              │
 └──────────────────────────────────────────────────────────────────────────────┘
 ⑧ on demand: Claude reads these with its Read/Grep tools only when it needs them:
    the system's brief (discussions/projects/), arch-linux and uyanixus docs,
    a note's ## Handoff, the conversation record (events.jsonl)
```

### ① Claude Code's own system prompt
This is built into the `claude` CLI: what its tools are and how to use them. It isn't ours to
change. The app keeps it small with the lean flags in `config.py` (`LEAN`: no slash commands or
skill listing, and only the six built-in tools the desk uses).

### ② Desk rules: `desk/CLAUDE.md`
- **Where:** `~/development/uyanixus/desk/CLAUDE.md`. In Obsidian it's `uyanixus/desk/CLAUDE.md`;
  `uyanixus/desk` is a link to the repo's `desk/` folder, so editing either one edits the same file.
- **How it gets in:** Claude Code loads the `CLAUDE.md` of the folder it runs in. The app runs it
  in `~/development/ai-desk`, whose `CLAUDE.md` is a link to this file. It runs *outside* the
  repo on purpose: Claude Code also loads parent folders' `CLAUDE.md`, and inside the repo the
  desk would get the builder guide as well.
- **What's in it:** which model is for what, how a discussion runs (frame it, ask well, think,
  don't relay, at most 3 exchanges), the **note template** (frontmatter, Summary … Handoff …
  Related), and the **project brief template**.
- **Used by:** the app *and* the terminal desk (`aidesk`).
- **Edit when:** you want to change how discussions run or what a saved note or brief looks like.

### ③ App rules: `APP_PROMPT` in `app/config.py`
- **How it gets in:** `--append-system-prompt`, on every session the app starts.
- **What's in it:** there are no permission prompts here, and only `ALLOWED_TOOLS` runs. It also
  covers: one bare `ask-*` per Bash call; a failed `ask-*` is not retried or diagnosed (the app
  checks and fixes the bridge itself, 2026-12-20); where the system docs are; the token habits; what
  `[Fresh start]` and `[Context]` mean; the app's own tools (`record_decision`,
  `propose_finalize`, `set_plan`, `add_project`, `screenshot`); Discussion vs Plan & build;
  how to finalize; Projects and context packs; images.
- **Read-only in Settings** (your choice, 2026-11-26). It's code because it is tied to the code:
  it names the app's tools and the exact formats the app parses. Change it in a build or a
  terminal session, and the tests run against it.

### ③b Build rules: `BUILD_PROMPT` in `app/config.py`
Added after ③ in **build steps only**. It says: work only in the build copy; one step per fresh
session; `plan_step` before and after; then stop and wait for your Continue. Like ③, it's
read-only in Settings.

### ④ Your rules: `desk/rules/*.md`
These are your own instructions, one small Markdown file each, appended after ③ (and ③b) under
the heading *"The user's own rules"*. If one conflicts with the rules above, Claude follows yours,
unless it would break a tool or the note format (then it says so).

```markdown
---
title: Short answers
applies: discussion     # always | discussion | plan | build
---
Keep your own messages to at most five bullet points, unless I ask for detail.
```

| `applies:` | Claude gets it in … |
|---|---|
| `always` (default) | every session the app starts |
| `discussion` | a **Discussion** conversation's chat |
| `plan` | a **Plan & build** conversation's chat (not its build steps) |
| `build` | each **build step** |

- **Make one:** Settings › Claude Code › **New rule…**, type a name, Enter. The app creates
  `desk/rules/<name>.md` from the template and opens it in Obsidian. You can also create the file
  in Obsidian yourself.
- **On / Off:** the switch on its row. Off rules are listed in `~/.local/share/uyanixus/prefs.json`
  › `rules_off` by file name, and the file itself stays untouched.
- **Order:** by file name. Number them (`10-…`, `20-…`) to order them.
- **Broken files** (unknown `applies`, empty body, unreadable) are skipped and shown as
  "Skipped: …" in Settings. A session never fails because of a rule.
- **Not in the terminal desk:** `aidesk` runs plain `claude`, which doesn't know about this
  folder. A rule for both places belongs in `desk/CLAUDE.md`.
- **The desk can't edit its own rules.** `ALLOWED_TOOLS` lets it write only in `discussions/`.
- **Shipped rule: `structured-replies.md`** (2026-11-28). Teaches Claude the reply blocks the app
  draws as cards (`> [!decision]`, `[!warning]`, folded `[!note]-`, `[!stance] <model>`,
  `[!options]`, `[!ask]`, `==highlight==`, `- [ ]`); the parser is `app/markdown.py`. Switch it
  Off to compare with plain replies.
- **Shipped rule: `model-suggestions.md`** (2026-11-28, ≈222 tokens a message). Lets Claude
  suggest another model for the coming work with the app tool `suggest_model` (Haiku for quick,
  mechanical work; Sonnet everyday; Opus for planning, hard debugging, builds). The app shows a
  Switch / Keep card; nothing changes without Switch. Off = Claude doesn't suggest.

### ⑤ System instructions and ⑥ project instructions
How Claude should behave **in one part of your work**, like a ChatGPT / Claude.ai project's
instructions, but as Markdown notes:

| | ⑤ System | ⑥ Project |
|---|---|---|
| What it is | one of your *systems* (Dashboard, Control panel, UYANIXUS …), a conversation's "◈ system" | one of your *projects* (sidebar › PROJECTS), the group a conversation is filed in |
| Note | `desk/systems/<slug>.md` | `desk/projects/<name>.md` (renamed with the project) |
| Write it | the system's ⋯ › **Instructions…** (opens it in Obsidian; made empty the first time) | the project's **Edit…** box, or its **Obsidian ↗** button |
| Example | "Never test against the real task data; sandbox first." | "Explain like a patient tutor, one example per answer." |

- **Format:** the same as a rule (`title`, `applies: always | discussion | plan | build`, then the
  text). An empty note means no instructions. `applies: discussion` keeps a project's tone out of
  build steps.
- **Order:** after your rules, system first, then project. The most specific comes last, and
  where two conflict, the later one wins.
- **Standing, not a note in the chat.** Until 2026-11-26 a project's instructions went into the
  first message once. Compaction could summarise them away, and build steps never got them. Now
  they are part of Claude's instructions in every session of the conversation, build steps
  included, and they survive compaction.
- **Changing them:** edit the note (or the box) and the next message uses it. Moving a
  conversation to another project, or pointing it at another system, switches them the same way.
- **The brief vs instructions:** a system's brief (`discussions/projects/<slug>.md`) says *what
  the system is*, and Claude reads it on demand. Its instructions say *how to work on it*, and
  they're always on.
- **Removing a project** keeps its note. Settings lists it as "not linked", so you can delete it.
- Settings › Claude Code › *System & project instructions* lists every note, with its owner,
  *applies* and tokens.

### ⑦ Message notes (per message)
The app puts short bracketed notes in front of your text. They are set in `app/uyanixus.py`
(`send_claude`) and `projects.py`:

| Note | When |
|---|---|
| `[Kind: Discussion …]` / `[Kind: Plan & build …]` | a new session's first message; again after "Turn into …" |
| `[Project: name. Brief: … Folders: … Docs: …]` | every message in a conversation about one of your **systems** (with "changes since the brief" when the code moved on) |
| `[Context — … talked to these models directly …]` | after you sent a model something yourself; includes its chat link |
| `[Images attached: …]` | images you attached or pasted |
| `[Fresh start: …]` | after "Continue from a summary", and at every build step: start from the note's `## Handoff` |

A note costs tokens only in the message it's in. The conversation keeps it, though, so it's
re-sent with the history.

### ⑧ On demand
Claude reads these with Read/Grep only when it needs them: a system's brief
(`discussions/projects/<slug>.md`), the arch-linux docs (`current-state.md` first), UYANIXUS's
docs (`STATUS.md` first), a note's `## Handoff`, and the conversation record (Grep, never whole).
They cost tokens only when read.

## Per kind of conversation

| | ② desk | ③ app | ③b build | ④ yours, ⑤ system, ⑥ project | ⑦ notes |
|---|---|---|---|---|---|
| **Discussion** chat | ✓ | ✓ | | `always` + `discussion` | Kind, Project (brief), Context, Images |
| **Plan & build** chat | ✓ | ✓ | | `always` + `plan` | same |
| **Research** chat | ✓ | ✓ | | `always` + `research` | same (the research itself is `kh`, no Claude session) |
| **Ask this pack** (a Discussion) | ✓ | ✓ | | `always` + `discussion` | + `[Pack: …]` (answer only from the pack) |
| **Build step** (fresh session) | ✓ | ✓ | ✓ | `always` + `build` | Fresh start (the Handoff + the step) |
| **Offline models** page | – | – | – | – | none: Ollama, not Claude; a chat's own *Options › instructions* is its system prompt |
| Terminal **`aidesk`** | ✓ | – | – | – | none |

(④–⑥ all use the same `applies:` values; ⑤ and ⑥ apply only in conversations about that
system or filed in that project.)

## When a change takes effect

- **②, ④, ⑤ and ⑥ (files):** from your **next message**. Before each message, the app compares
  your rules' text, this conversation's system and project notes, and `desk/CLAUDE.md`'s date
  with what the running Claude started with. If they
  differ and Claude is idle, it restarts the process with `--resume` (same conversation, new
  instructions). A turn that is running is never cut off.
  - **Cost:** the restarted session can't reuse the prompt cache, so that one message re-reads
    the whole conversation at full price. Edit, then send, rather than editing between every
    message.
- **Switching a rule On/Off, or the conversation's kind:** the same, from the next message.
- **③ / ③b (code):** after the app restarts (close it, SUPER+U).
- **Settings › Claude Code values:** *Offer a fresh start at* applies at once. *Compact at* and
  *Build asks permission* apply from the next session start.

## Claude Code settings (Settings › Claude Code)

| Setting | Values | What it does | Default (`config.py`) |
|---|---|---|---|
| Offer a fresh start at | 60k · 80k · 120k | past this context, offer "Continue from a summary" | `FRESH_AT` 80k |
| Compact at | 100k · 120k · 160k | Claude Code summarises old turns itself (`--autocompact`; CLI minimum 100k) | `AUTOCOMPACT` 120k |
| Build asks permission | No (auto) · Yes | Yes brings back Deny / Allow once / Always in builds | `BUILD_AUTO_ALLOW` (No) |

A value you pick that differs from the default is stored in `prefs.json` › `settings` and wins.
Otherwise the constant in `config.py` applies. A stored *default* doesn't count, because the app
saves every setting whenever any one changes.

**What Claude may do** is listed in plain words at the bottom of the section. It's
`ALLOWED_TOOLS` in `config.py`, kept read-only: changing what Claude may do is a code change on
purpose, never a click.

## Where to change what

| I want to … | Change |
|---|---|
| change how discussions run, or the note / brief format | `desk/CLAUDE.md` (Obsidian: `uyanixus/desk/CLAUDE.md`) |
| add a standing instruction ("always …", "in builds …") | a rule in `desk/rules/` (Settings › New rule…) |
| give one group of conversations its own instructions | the project's note, `desk/projects/<name>.md` (its Edit… box or Obsidian ↗) |
| tell Claude how to work on one system | the system's note, `desk/systems/<slug>.md` (its ⋯ › Instructions…) |
| change what one system's conversations know | its brief, `discussions/projects/<slug>.md` |
| change the app's own behaviour rules or tools | `APP_PROMPT` / `ALLOWED_TOOLS` in `app/config.py`: a code change |
| make long conversations cheaper | Settings › Offer a fresh start at / Compact at |

## Related
- [[STATUS]] — where UYANIXUS is now
- [[ARCHITECTURE]] — the components (`rules.py`, `config.claude_argv`, `session.py`)
- [[DECISIONS]] — why it's arranged this way
