# UYANIXUS — Architecture

## The picture

```
 you ──► UYANIXUS app (SUPER+U)  or  aidesk (foot)     your everyday Claude Code
          └─ Claude Code in ~/development/ai-desk        (untouched, any folder)
             (app: headless `claude -p`, stream-json;
              aidesk: interactive in a terminal)
               rules: desk/CLAUDE.md
               │  ask-chatgpt / ask-gemini / ask-grok "prompt"
               ▼
          ~/.local/share/ai-bridge/to_chatgpt.md     (request, JSON header)
               │
          bridge.py watch   ← ai-bridge.service (systemd --user)
               │  Playwright over CDP, 127.0.0.1:9222
               ▼
          Chrome  --class=ai-bridge  --user-data-dir=…/chrome-profile
          (hidden on Hyprland special:bridge; SUPER+SHIFT+A shows it)
          tabs: chatgpt.com · gemini.google.com · grok.com
               │
          ~/.local/share/ai-bridge/from_chatgpt.md   (reply, same id)
               │
               ▼
          desk Claude weighs the reply ──► note in ~/Obsidian/ObsidianMain/discussions/
```

## Components

| Piece | Where | Role |
|---|---|---|
| `bridge/ask` (+ `ask-chatgpt`, `ask-gemini`, `ask-grok` links) | this repo | CLI. Provider from the command name. Writes the request, waits for the reply with the same id, prints it. Stdlib only. |
| `bridge/bridge.py` | this repo | The worker: Chrome lifecycle, one tab per provider, sending, waiting, reply extraction, `login`/`check` commands. |
| `bridge/providers.py` | this repo | Per-site URL + CSS selectors (prompt, send, stop, assistant, login, optional blocked). The only file that should change when a site redesigns. |
| `bridge/chats.py` | this repo | ChatGPT library: projects, chat lists, search, full threads — from ChatGPT's own JSON endpoints. Pure Python; takes an `api(path)` function. |
| `bridge/protocol.py` | this repo | Paths + the file format. Stdlib only. |
| `bridge/tests/` | this repo | 21 offline tests (fake API, sandboxed state dir). |
| `bridge/ai-bridge.service` | this repo → copied to `~/.config/systemd/user/` | User service running `bridge.py watch`. |
| `desk/CLAUDE.md` | this repo, linked from `~/development/ai-desk/CLAUDE.md` | The desk's rules: routing, discussion flow, note format. |
| `aidesk` | `~/.config/fish/functions/aidesk.fish` | Opens a foot window (app-id `ai-desk`) running Claude in `~/development/ai-desk`. The terminal fallback for the app. |
| `app/` | this repo | The GTK4 app (Stage 2), see "The app" below. Launcher `app/uyanixus`, SUPER+U. |
| Hyprland rule + bind | `~/.config/hypr/hyprland.conf`, `conf.d/keybinds.conf` | `match:class ^(ai-bridge)$ → special:bridge silent`; `SUPER+SHIFT+A` toggles it. Backup: `~/.config/hypr/backups/2026-11-13-ai-bridge/`. |
| State | `~/.local/share/ai-bridge/` | `to_chatgpt.md`, `from_chatgpt.md`, `chrome-profile/` (all logins), `bridge.log`, `worker.lock`. Not in Git. |
| Notes | `~/Obsidian/ObsidianMain/discussions/` | Desk output, one note per discussion. |

**Shortcuts:** `~/development/ai-bridge` → `uyanixus/bridge` (the installed
unit, the desk rules and the desk's granted permissions use this path).
`~/development/ai-desk/CLAUDE.md` → `uyanixus/desk/CLAUDE.md`.

**Why the desk runs from `~/development/ai-desk`, not `uyanixus/desk`:**
Claude Code also loads `CLAUDE.md` from parent folders. Inside this repo the
desk would inherit the builder guide (root `CLAUDE.md`) and mix "build the
project" instructions into discussions.

## The app (`app/`, Stage 2, 2026-11-18)

A GTK4 window (app id `dev.uyanixus.App`, SUPER+U → `app/uyanixus --toggle`) built around the
chat (you, Claude, ChatGPT, Gemini, Grok as messages). Two **side panels** open beside it and push
it aside; they never cover it:
- **Conversations** on the left: ☰ or Ctrl+B. ✎ New in the header does "New conversation".
- **Steps** on the right: every tool call with its input and output, refusals, timings and tokens.
  The Steps button counts new steps while the panel is closed ("Steps · 3").
- Both can be open at once (the chat is then about 745 px). Each stays open until it's toggled,
  a pick included, and the open set is kept in `prefs.json`.
- **Crossfade, not slide.** A slide changes the chat's width on every frame, so every bubble
  re-wraps each frame. The crossfade revealer takes the full width at once (one re-wrap, a
  37–77 ms frame under software rendering) and then only fades. A hidden crossfade revealer still
  reserves its width, so it's set invisible once its fade-out ends.
- Panel fill comes from the look (`speaker_css`).

| File | Role |
|---|---|
| `uyanixus.py` | Window + `Gtk.Application`. Skeleton from `~/.config/controlpanel/apps.py`; colours from `design.py` (live on a Looks switch). |
| `appsettings.py` | The Settings page's registry (`SECTIONS`: Appearance → Mode auto/light/dark, Style glass/classic) and store (`prefs.json` › `settings`, merged with the model pick and panels). No GTK. |
| `localchat.py` | The **Offline models** page's engine, no GTK: Ollama client (`models()`, `loaded_info()` = what's in RAM + expiry, `unload()` (keep_alive 0), `warm()`, `show()`, `delete()`, `disk_free()`; streamed `Request` (keep_alive, system prompt, temperature) and `Pull`, both on `_Stream` with `cancel()`; `fit()` trims history to `num_ctx`, the system prompt always kept) and `LocalStore` (`DATA/local/<id>/{meta.json,messages.jsonl}`, append-only, search over titles and text). Knows nothing about Claude, the bridge or `store.py`. `UYANIXUS_OLLAMA=host:port` overrides the server (tests). |
| `localpage.py` | The page itself (`middle` child `"local"`, opened by ⌂ in the header, Esc/Back return): past chats with search and inline delete, rename (double-click the title), model dropdown, streamed reply, Stop. Header: what's in memory ("phi4-mini · 3.1 GB · unloads in 4 min", /api/ps every 10 s while shown) + **Unload**, and **Models** (a `views` stack: the models manager — info, inline-confirm delete, download with progress/Stop). Picking a model warms it up unless ⚙ Keep in memory is "Unload after reply". Per chat: **Options** (instructions = system prompt, creativity preset) in `meta.json`, and **↻ Regenerate** (`Chat.drop_last_reply()` + re-send). No root anywhere: starting/stopping `ollama.service` stays a hint. Takes the window's helpers as `ui` so it never imports `uyanixus.py` back. While it is open the discussion's header zones, ☰/✎/project chip and both side panels are hidden. |
| `appearance.py`, `styles/` | Mode + style → CSS. `palette()` (the Look's colours, or a light/dark derived from them, accent kept readable), `speakers()`, `css()` = `@ux_*` defines + `styles/surface.css` (when the mode differs from the Look, or any non-classic style) + `styles/<style>.css`. Loaded at priority USER+1. No GTK. |
| `session.py` | One long-lived `claude -p --input-format stream-json --output-format stream-json` per conversation, cwd `~/development/ai-desk` (so `desk/CLAUDE.md` applies). Gio async, no threads. `kind` (which rules apply); `send()` restarts an idle process with `--resume` when `config.instructions_sig()` differs from its start, so an edited rule or desk CLAUDE.md applies from the next message. |
| `events.py` | Pure parser: stream-json line → UI events. A Bash call to `ask-<model>` becomes "Claude → model" + the model's reply; everything else is a step. |
| `direct.py` | "To <model> directly": runs `ask-<model>` itself, in that model's chat for this conversation. |
| `store.py` | `~/.local/share/uyanixus/conversations/<id>/{meta.json,events.jsonl}`; reopening replays the file. `rename()`; `trash()` *moves* a conversation (+ its `builds/<id>`, `images/<id>`) to `DATA/trash/<id>-<time>/` with a `trashed.json`, never deletes. |
| `markdown.py` | Reply Markdown → Pango blocks (headings, lists, code with Copy, tables, quotes). |
| `config.py` | Paths, speakers, **what Claude may do** (`ALLOWED_TOOLS`), and `APP_PROMPT` (added to Claude's system prompt: "you're in the app", one bare `ask-*` per call, where the docs are). `claude_argv(kind=…)` appends the user's rules (`rules_text`); `autocompact()`, `fresh_at()`, `build_auto_allow()` read Settings › Claude Code (a stored pick wins, else the constant); `instructions_sig()` = the rules' text + `desk/CLAUDE.md`'s mtime; `in_vault()` maps a desk file to its vault path (`uyanixus/desk` link). |
| `rules.py` | The user's rule files, `desk/rules/*.md` (frontmatter `title`, `applies: always\|discussion\|plan\|build`): `scan`, `matches`, `active`, `prompt` (the text appended after APP_PROMPT), `create` (from a template, never overwrites), `markdown_sections` (desk/CLAUDE.md's sections with token counts). Off = `prefs.json` › `rules_off` by file name. Broken files are skipped and reported. No GTK. The whole flow: [INSTRUCTIONS.md](INSTRUCTIONS.md). Also the **scoped instructions** (2026-11-26): `scoped_prompt([(heading, path)], kind, build)` (a system's `desk/systems/<slug>.md`, then a project's `desk/projects/<name>.md`, same format, same `applies`), `read_body` / `write_body` (keeps the frontmatter), `free_name`. `config.claude_argv(scoped=)` appends them after the rules; `uyanixus._scoped()` sets `session.scoped` before every send, so the restart-on-change covers edits, moves and system switches. |
| `groups.py` | The user's own Projects: `DATA/groups.json` `{id: {name, icon, color, file, created}}`. Instructions live in `config.PROJECT_INSTR/<file>` (`instructions()`, `instructions_path()`, `ensure_file()`); a rename takes the file along; remove keeps it. `_migrate()` moves session 32's `instructions` text into files once (never overwrites). No GTK. |
| `projects.py` | Projects: registry `DATA/projects.json`, `SUGGESTED`/`DEFAULTS`, briefs at `discussions/projects/<slug>.md`, `changes_since` (read-only git), `context_block`. No GTK. |
| `builds.py` | Build copies: `create` (copy the project folders as they are now, link their siblings, private git + base hashes), `changes`/`diff`, `commit_step`, `accept` (backup, copy or 3-way merge, conflicts left alone; never commits), `undo_accept`, `discard`. No GTK. |
| `shots.py`, `shots_dashboard.py` | Screenshots: `grim` of a window on a shown workspace (or Waybar's layer); else an offscreen render (the dashboard: under Xvfb, data/state/runtime copied to scratch, its window inside `dev.uyanixus.Shot.Dashboard`). |
| `uyanixus_mcp.py` | The app's own MCP server (stdio, stdlib): `record_decision`, `propose_finalize`, `set_plan`. Each answers "Recorded."; the app renders the calls' inputs from the stream. |
| `hypr.py` | The **⇄ Browser** flip: `hyprctl -j` reads, plus pure `--batch` builders. |
| `tests/` | Parser/Markdown/store (recorded real streams in `fixtures/`), session vs a fake `claude`, the window end to end under Xvfb, `render.py` for screenshots. |

How the pieces behave:
- **Layout (the redesign, 2026-11-19, session 19).**
  - The header has three zones:
    - left, one cluster: ☰ Conversations, ✎ New, ⚙ Settings, the project chip, plus
      "○ bridge …" only when the bridge is down;
    - centre: the stage pill and the `Chat | Browser | Obsidian` switch (`_seg_clicked`; the
      shown segment does nothing, Chat flips back or cancels an "Opening…");
    - right, one cluster: Finalize, Save note, Details, with the usage gauge before it (the
      5-hour share; tooltip: this chat's tokens, Session, Week, resets).
  - The composer is one capsule: the text on top, then chips for target, Claude's
    model · effort (one popover with both pickers and the "Claude: … (next message)" line) and
    + Image, the activity text, and one round button. The button is Send, or Stop while Claude
    or a direct message works and the box is empty. Once you type it's Send again: typing
    mid-turn still feeds the running turn.
  - Bubble actions (chat ↗, Second opinion, Copy) sit in a `bubble-actions` box that fades in
    on hover or focus.
  - **Settings page** (⚙, a `middle` page, Esc/Back return): drawn from `appsettings.SECTIONS`;
    a change saves and calls `reload_css()`. The **Claude Code** section (2026-11-26) adds
    custom cards, rebuilt on each open (`_fill_instructions`): *How Claude is instructed* (①–⑥
    with ≈ tokens; View opens desk files and the read-only prompts on the note page, which then
    goes back to Settings: `view_note(back=)` / `view_text`), *Your rules* (On/Off switches, New
    rule…), the three registry settings, and *What Claude may do* (`tool_glosses`, read-only).
  - **Pages of their own** (`_own_page()`): Settings (and a file opened from it with View),
    Offline models and Note graph fill the window. `_page_changed` hides the header's
    conversation controls (crumb, stage, actions, ⋯) and both side panels. `set_panel` and
    Ctrl+B/Ctrl+K don't bring a panel back there; the open set is remembered and returns with
    the chat.
  - **Note graph** (⋯ → Note graph, `middle` page `"graph"`, Esc/Back): the dashboard's
    `notegraph_view.GraphPage`, imported from `~/.config/taskbar` (appended to `sys.path`, so the
    app's module names win) on the first open. It ticks each second only while shown
    (`_graph_shown`). 60 s after you leave, it is disposed and `malloc_trim`med
    (`_release_graph`, as the dashboard does). It starts with every top-level folder hidden
    except `discussions` and `uyanixus` (`GRAPH_KEEP`), and its Obsidian links flip Obsidian in
    place. It sits in a sideways scroller, because the page doesn't shrink below its toolbar.
    Cost under Xvfb: +22 MiB while open, about +6 MiB after the drop (the imported code). No
    dashboard code was changed; a failed import shows a notice instead.
  - **Liquid Glass**: Hyprland's blur behind a translucent window (no CSS blur under cairo).
    The window needs `opacity 1.0 override` in `hyprland.conf`. Inner layers add tint so the
    total matches 0.52/0.72 (window), 0.68/0.84 (panels), 0.62/0.86 (bubbles), 0.74/0.90
    (chrome), dark/light. Shadows only on chrome and popovers.
  - Speaker fills are translucent under Glass. Gemini is navy; Grok is black (silver edge on
    dark).
  - `tests/render.py` takes `RENDER_MODE`, `RENDER_STYLE`, `RENDER_PAGE=settings`, and
    `RENDER_BACKDROP=<image>` (drawn blurred behind the window).
- **Discuss → Plan → Build → Done** (Stage 3, phase 1, 2026-11-19), for a **Plan & build**
  conversation. A **Discussion** (`meta.kind`, picked at the start, 2026-11-25) has Discuss →
  Concluded (`STAGES_BY_KIND`). Its Conclude writes a `status: settled` note and records
  `concluded`.
  - The stage pill in the header (a bar under it before the redesign).
  - Claude calls `mcp__uyanixus__*` (loaded with `--mcp-config`, `--strict-mcp-config`; MCP tools
    are deferred, so its first use shows a ToolSearch step). `apply()` turns each `tool_call`
    into UI, live and on replay:
    - `record_decision` → a row in Details › Decisions (speaker-coloured "proposed by" badge,
      ✓ Approve → a `decision_ok` event + context for Claude) and a "◆ Decision" line in chat;
    - `propose_finalize` → the "ready to become a plan?" strip (live only; Not yet tells Claude);
    - `set_plan` → Details › Plan (title, folder, checklist, Approve plan → `plan_ok`), stage Plan.
  - The header's **Finalize** asks with the same strip, then sends `FINALIZE_PROMPT`: write the
    note with `status: planned`, `folder:` and `## Plan`, then `set_plan`.
  - **Details** (the old Steps toggle) is one panel with tabs Plan · Decisions · Steps; while
    it's closed it counts what's new and reopens on the tab that changed.
- **Projects** (Stage 3 phase 2): the systems conversations are about.
  - The Conversations panel lists them on top (with "no brief yet" or "N changes since the
    brief"); a row filters the list, with "New in <project>", View/Write brief and Remove
    (two clicks; the brief stays). "+ Add" offers the suggested systems and any folder.
  - The header chip (◈ name / No project) attaches a conversation; `add_project` from
    Claude shows a confirm strip; Approve plan with a `folder` registers that folder.
  - A project conversation's process gets `--add-dir` + `Read(<folder>/**)` for its folders
    (`config.project_access`; missing dirs skipped). Attaching restarts it with `--resume`.
  - The first message (and the first after the code moved past the brief since Claude was
    told) carries `[Project: … Brief … Folders … Docs … Since the brief: N commits …]`.
  - A Write/Edit under `discussions/projects/` is a brief, not a note: a "Brief updated" row,
    and the registry records the folder's HEAD as `brief_commit`.
- **Build mode** (Stage 3 phase 4). Plan tab › **Build it here** (after Approve plan; needs a
  project or a plan folder) → `builds.Build(conv.id).create()`, `build_start`, and the session
  restarts with `--resume` in build mode (`config.claude_argv(build=…)`):
  `--permission-prompts host --permission-prompt-tool stdio`, `--add-dir <work>`,
  Edit/Write of the copied folders only, `Bash(<prefix>:*)` for commands allowed for the
  project (`projects.allow_bash`), `BUILD_PROMPT` (work only in the copy, read the rules,
  `plan_step` per step, step/run pace), `UYANIXUS_BUILD` in the env for
  `screenshot(build=true)`.
  - Permission requests (`control_request` `can_use_tool` → `ask_permission`) wait in a strip:
    Allow once / Always allow "<first word>" here (not for chained commands) / Deny (Esc);
    `ClaudeSession.answer` writes the `control_response`. A `permission` event goes to Steps.
  - Each Edit/Write in the copy becomes an `edit_diff` event: "✎ path +N −M", an expander with
    the diff in the look's green/red.
  - `plan_step` ticks the checklist (☐ ◐ ☑ ⚠) and commits the step in the copy; in step mode
    the turn's end shows "Step N done" with Continue / Run the rest.
  - **Review & apply…** opens the review page (every change with its diff); Apply →
    `build_accept`, stage Done, Undo apply (`build_undo`); Discard (two clicks) →
    `build_discard`, build mode off.
  - Notifications (`Gio.Notification`, mako) when a permission waits, a step is done or the
    build ends, only while the window isn't focused.
  - **Fresh session per step** (session 21): `_fresh_step` → `ClaudeSession.fresh()` (no
    `--resume`) + `_step_message(n)`: the step, the plan note (read its `## Handoff`), one line
    per finished step (the `plan_step` notes), the record path, the models' chat links.
    `BUILD_PROMPT` says one step, then end the turn; run mode chains the next step from
    `_build_turn_end` (via `_auto_next`). Two ids: `meta.session_id` (discussion),
    `meta.build.session_id` (current step, resumed after a restart). The model is the build
    pick (`prefs.build_model`, default `config.BUILD_MODEL`).
- **Two lanes: the discussion and its build** (session 22, the user's ask). One conversation
  folder and one `events.jsonl`. Every record's data carries `"lane": "chat"|"build"`
  (`Conversation.record`). Older records are inferred by `uyanixus.lanes()`: from build_start
  to build_accept/discard is the build, and diffs, permissions and `build_*` are always the
  build's.
  - **The Build page** (`middle` child `"build"`, header switch **Chat | Build | Browser |
    Obsidian**, shown once there's a plan).
    - The head: ← Discussion, "plan · from <discussion>", and a state pill.
    - The plan column (what was Details › Plan: checklist, pace, Approve, Build it here,
      Review & apply, Discard, Undo).
    - The build's own stream (`build_chat`), the permission and step strips, and the composer
      while a build runs.
    - Finalize (`set_plan`) opens it. Details is now Decisions · Steps.
  - **State, one source**: `build_state()` gives Planning / Ready to build / Building · step n
    of N / Waiting for you / Paused / Applied. It feeds the pill, the segment label (`Build ·
    1/3`, `Build ●`, `Build ✓`), the chat's **build card** (one card where the plan was set,
    with Open Build →) and the list row (`meta.build_state`).
  - **One Claude, one lane at a time**: `_use_lane(lane)` points the session at
    `meta.session_id` (discussion: no build flags, talk pick) or `meta.build.session_id` (build
    flags, build pick), and restarts the process. `claude_lane` is where Claude works;
    `_page_lane` is the page on screen; the composer's lane is the page's.
    - While Claude works in one lane, the other page's composer waits: no Stop or Esc across
      lanes, and a Claude send is refused with a reason.
    - Header Finalize, Save note and Handoff are always the discussion's.
  - **The composer moves**: `self.dock` (image strip + capsule) is reparented between the Chat
    and Build pages (`_place_dock`), so `self.input` stays one widget.
- **Continue from a summary** (session 21): past `config.FRESH_AT` the `fresh_strip` offers it.
  `start_fresh` reuses the note if it's newer than the last message and has `## Handoff`;
  otherwise it sends `HANDOFF_PROMPT` first. `_go_fresh` then does `fresh()`, moves the old
  id to `meta.previous_sessions`, sets `meta.fresh_from`, records a `fresh` event and puts
  `FRESH_PREFIX` (note, record path, chat links) before the next message. Applying or
  discarding a build goes fresh the same way. The conversation folder is `--add-dir` +
  `Read` (`claude_argv(record=…)`), so Claude can Grep `events.jsonl` for a missed detail.
- **Images** (Stage 3 phase 3): "Image" button, Ctrl+V of an image, or drop files → copies in
  `DATA/images/<conversation>/`, shown above the box. They go to Claude as
  `[Images attached: …]` (it may Read `DATA/images` and the bridge's images) or to a model as
  `--image`. Every bubble shows its images (scaled thumbnails; `markdown` turns a whole-line
  `![…](/local/path)` into an image block); a click opens the image page (Esc back). The
  `screenshot` tool's result becomes a "📷 Screenshot of …" row. On "Note saved", the
  conversation's images are copied to `discussions/attachments/<id>/` (Claude is told the
  names to embed).
- **Second opinion** on Claude and model bubbles (a popover of the other models): a direct
  message with the `SECOND_OPINION` template; the bubble shows a short "Second opinion on X's
  message"; the reply reaches Claude as context.
- **Save note asks first.** An inline strip above the composer ("Save this discussion as a
  note…? [Cancel] [Save note]") replaces the one-click send. The header button is insensitive
  while the strip is open and while Claude is busy. This came from the first real save,
  2026-11-18, which was sent twice by two clicks.
- **Notes are read in the app.** "Note saved" → **View note** opens a panel (a `Gtk.Stack`
  page beside the chat) showing the file read from disk. The frontmatter is shown as
  key/value pairs; Esc or Back returns to the chat.
  - **"Open in Obsidian ↗"** in the panel is the Obsidian flip, on that note.
- **Paragraph re-flow** (`markdown._join_para`). A paragraph line of 60+ characters followed
  by more text was hard-wrapped, so it joins with a space; short lines and two-space breaks
  keep their line break.
- **Claude's model and effort.** One chip sits in the message box (`config.CLAUDE_MODELS`,
  `EFFORTS`). Hovering it opens a card (`_build_model_picker`, since 2026-11-27), and it opens on
  a click too. The card has MODEL rows (the four newest, then "Older models ›", which slides the
  rest out beside them) and EFFORT rows, where levels the model doesn't take are greyed out. Each
  is one click (`pick_model` / `pick_effort`). It closes 300 ms after the pointer leaves the chip
  and the card. It's `autohide=False`, so the text box keeps the keyboard. The CLI takes the picks
  only as start flags (`--model`, `--effort`; "default effort" passes none).
  - A change closes the idle process (`ClaudeSession.set_options`), and the next message
    restarts it with `--resume`. During a turn, the change waits for `turn_end`.
  - The last pick is kept in `DATA/prefs.json`, and each conversation keeps its own in
    `meta.json` (`claude_model`, `effort`).
  - The header shows "Claude: <the model Claude Code reported> · <effort>".
  - Every Claude message is labelled with the model from `assistant.message.model` (the parser
    puts `model` on `text`/`text_delta`), plus the effort recorded on its turn's `user` event.
    Effort isn't in the stream, so the app records what it passed.
  - Verified live 2026-11-18: haiku → sonnet across a resume.
- **Message look.** Each bubble has a name badge (border in the speaker's colour) and a kind:
  Claude's model · effort, `prompt`, `reply`, `direct`, `direct reply`.
  - Each AI has its own shade, computed in `speaker_css()` from the look's bg: Claude
    amber-brown, ChatGPT neutral grey (kept grey on tinted looks), Gemini blue-grey, Grok
    near-black with a purple hint. "You" is plain.
  - A prompt bubble gets half its target model's shade.
  - Pixel-checked under the current look and Cyberpunk.
- **Flips: ⇄ Browser and ⇄ Obsidian, an in-place swap.** The target window (the bridge's
  Chrome, or Obsidian) is shown on the app's workspace, floated over the app's rectangle **below
  the header bar**, and raised (`hypr.overlay_batch`).
  - **Park, don't send home.** Back parks the target out of sight with its size and place
    unchanged (`hypr.park_batch`): Chrome on `special:bridge`, Obsidian on `special:uyanixus`.
    The next flip is then one workspace move of a window that's already the right size.
  - Parking can't be behind the app: every window is 95 % opaque (`hyprland.conf`), so it would
    show through.
  - **No animations on taken windows.** The first time, the app runs
    `dispatch setprop address:… no_anim 1`. The bare `setprop` request is "unknown" on 0.56.2;
    only the dispatcher form works. So nothing flies or resizes on screen.
  - `Window.taken` remembers each taken window's real home (`hypr.snapshot`). Only closing the
    app gives the windows back (`release_all` → `hypr.release_batch`: `no_anim 0`, then home).
    While the app is open, Obsidian lives inside it.
  - **A shown flip follows the app's tile** (2026-11-28; the app tiles since then): on the
    surface's `layout` signal and Hyprland's open/close/move events it is laid over the new
    rect, only if the rect changed, and without taking the focus (`_refit_flip`).
  - The header stays visible, so the flipped button, now "← Back to chat", is always reachable.
    The first version covered the whole window and left only SUPER+U.
  - Back is the button or SUPER+U (via `App.handle`).
  - Obsidian opens the conversation's note if it has one. A parked Obsidian with no note keeps
    its page; a cold start opens the vault.
  - If a target isn't running, the app starts it and waits up to 15 s for its window. The button
    reads "Opening…" meanwhile; a second click cancels instead of launching again.
    - Chrome: `bridge.py open`; it maps on `special:bridge` anyway.
    - Obsidian: `_launch_obsidian` runs it through Hyprland's exec with the rule
      `[workspace special:uyanixus silent]`, so it maps straight on its park. A plain launch
      mapped it as a tile behind the app first. It's shown once its title reads
      "… - Obsidian <version>" (vault drawn, ~0.4 s after it maps; capped at 3 s). Its "home"
      for `release_all` is then the app's workspace, not the park.
  - **A taken window closing by itself** (its own ✕, or quitting) is noticed through Hyprland's
    event socket (`hypr.Events`, `.socket2.sock`, the dashboard's pattern; `closewindow>>ADDR`
    without the `0x`). The app forgets it; if it was the shown one, the button goes back to "⇄ …"
    and the app takes the keyboard. Before that, only clicks checked Hyprland, so "← Back to
    chat" stayed on.
  - The header has no ✕ (`show_title_buttons=False`, the user's ask). Close with SUPER+U (when
    focused) or SUPER+Q.
  - SUPER+U while the app is open but not focused (another workspace, or just unfocused) goes to
    it: `App.bring` runs `focuswindow` after `present()`. `present()` alone only marked it urgent,
    because `misc:focus_on_activate` is off, so the key seemed to do nothing (2026-12-10).
    It closes only when `App.focused` agrees: GTK's `is_active()` *and* Hyprland's
    `activewindow` is the app (GTK alone if hyprctl fails), so a stale GTK focus can't close it.
  - **No cursor warps.** `focuswindow` moves the mouse to the focused window's middle
    (`cursor:no_warps` 0 here). Every flip batch is wrapped in `hypr.no_warp`: `no_warps 1` for
    those commands, then the user's own value back. Focus still moves, but the mouse stays put.
  - Obsidian's window class is `md.obsidian.Obsidian` (1.15, Wayland); `hypr.OBSIDIAN_CLASSES`
    also accepts the older `obsidian`.
  - Exact move and resize take global coordinates, the same as `clients`' `at`/`size`.
  - SUPER+SHIFT+A still toggles `special:bridge` the plain way; SUPER+U closes it if it was left
    open.
- **Tokens, not dollars.** The user is on the Claude plan, so the CLI's `total_cost_usd` (an
  API-price estimate) is recorded but never shown.
  - A "Turn done" step reads `18 s · 67k in · 1.5k out`.
  - The status line: `This chat 160k tokens · Session 94% · resets 10:00 PM · Week 47% · resets Sat 12:00 PM`.
  - Session and Week come from the **shared usage cache**, `$XDG_STATE_HOME/ai-usage/claude.json`
    (`config.USAGE_CACHE`). It is the one Waybar and the dashboard read, and only
    `~/.config/waybar/scripts/ai-usage-collect.sh` writes it (every 5 min). The app watches its
    folder, so a new reading shows at once, "(as of …)" the collector's time. A turn's
    `rate_limit_event` is not shown itself: it asks the collector for a run (`systemctl --user
    start --no-block ai-usage-collect.service`, at most once a minute), so all three displays
    change together (2026-12-10; `DATA/limits.json` was dropped). Under a test sandbox
    (`UYANIXUS_DATA`) the cache is `DATA/ai-usage/claude.json` and no run is asked for.
- **Permissions.** `--permission-prompts none` + `--allowedTools`: `ask-*` (both path spellings),
  Read of the vault, Edit/Write in `discussions/`, Glob, Grep. Anything else is refused at once
  (a `permission_denied` event → red notice + Steps row), so a headless turn never hangs on a
  prompt nobody can see.
- **Typing while Claude works** writes to its stdin at once; Claude Code folds it into the
  running turn (`queued_turn_count` in `result`).
- **Stop / Esc** sends a stream-json `control_request` `interrupt`: the turn ends
  (`terminal_reason: aborted_*`), the process stays for the next message. If the process
  dies, the next message restarts it with `--resume <session id>`.
- **Direct messages** wait for Claude to be idle (the bridge runs one job at a time). Each
  exchange is prepended, as a short `[Context …]` block, to your next message to Claude, with
  that model's chat link, so Claude continues the same chat (`--url`).
- **Save note** sends "save this as a note" to Claude; a successful Write/Edit under
  `discussions/` shows a "Note saved" row with **Open in Obsidian**.
- **Memory:** `GSK_RENDERER=cairo` + `GDK_DISABLE=gl,vulkan` (launcher): 41 MiB PSS
  vs 112 MiB with GDK's GL set up (measured under Xvfb, 2026-11-18).

## Research and the Knowledge page (`app/research.py`, `app/research_lane.py`; 2026-12-08)

The Knowledge Hub (`~/development/knowledge-hub`: the `kh` runner and the reader) behind a
conversation kind. Flow: Research conversation → Claude's `set_research_brief` (brief card) →
**Plan the pack** = `kh new --brief DATA/research/<conv>/brief.md --origin <conv> --json` →
Research page (plan; ✕ = `kh plan-edit`; change = `kh replan`; Approve = `kh approve`) →
`setsid -f kh run JOB --json` → `run.jsonl` (followed every 1.5 s) + `kh status --json` →
done: `research_state` recorded, a `[The research finished …]` line for Claude, a notification.

- **State:** `meta.research` = {job, dir, title, state, pack}; `meta.build_state` carries the
  text the list and Outcomes show; records `research_job`, `research_state` (plan-ready, done,
  failed), `research_round`. Reopening picks the job up again (a run still going is followed).
- **Pages:** `research` (the conversation's job) and `library` (sidebar › Knowledge: `kh list`,
  per pack Open · Ask · Quiz · Extend · Conversation). Both hide Activity like Outcomes.
- **Ask this pack:** a new Discussion, `meta.pack`, title "Ask: …", `research.PACK_LINE`.
- **Extend:** `kh extend JOB --question|--chapter|--suggestions|--retry-unverified` in the job's
  own conversation (one is made for jobs started in a terminal); a round's cards are approved
  on the Research page like the first plan (a retry round needs none).
- **Paths:** `config.kh_bin()` / `khreader_bin()` (KH_BIN / KH_READER override for tests).

## Updates (`app/updater.py`, `app/health.py`, `update.json`; 2026-11-28)

The app and the bridge run from an **installed copy** of one commit, not the dev folder:

```
~/.local/bin/uyanixus ─► ~/.local/share/uyanixus-app/current/app/uyanixus      (SUPER+U)
~/development/ai-bridge ─► ~/.local/share/uyanixus-app/current/bridge          (the unit, the desk, ask-*)
current ─► versions/<commit date>-<sha7>/   previous ─► versions/…   (3 newest kept)
```

**Blue-green:** Install update `git archive`s the dev folder's last commit into
`versions/<id>.tmp`, runs the suites its own `update.json` lists (bridge, app offline, each
`test_window*` under xvfb-run; `test_2_memory` skipped via `UYANIXUS_UPDATE_SKIP`), and keeps it
only if all pass. Restart now starts `updater.py guard` from the *running* version (known good)
and closes the app. The guard waits for it to exit, swaps `current` atomically (a new symlink
renamed over the old), restarts ai-bridge if `bridge/` differs (after any ask in flight), starts
the app and waits 25 s for it to report OK (`started` on map, `started_ok` 1.2 s later, in
`state.json`). No OK → it swaps back, restarts the bridge back, starts the old version, and leaves
a notice the old app shows. Rollback is the same switch without tests. Data is never touched
(see DECISIONS: data stays readable backwards).

**Health** compares `claude --version`, Python, PyGObject and GTK with the versions recorded when
the running version's tests passed (`VERSION.json` › `tested`); amber = changed since, Run tests
re-checks and re-records. Live check is one tool-less Haiku turn parsed by `events.Parser`.

## File protocol

```
<!-- bridge {"id": "3f2a…", "provider": "gemini", "action": "send", "url": "…"} -->
prompt text…
```

- **Images** (2026-11-19): an inbox `images: [abs paths]` (from `ask --image`, checked by
  `protocol.check_images`: png/jpg/webp/gif, ≤ 20 MB) is attached before typing
  (`attach_images`: a provider's `upload` = a file input, or Gemini's "Upload & tools" →
  "Upload files" chooser; ready when its `attached`/`count` selector shows). Images in a reply
  are saved to `STATE/images/` and appended as `![image](path)`, plus outbox `images`:
  ChatGPT from its API (`chats.last_reply_images`, tool messages included —
  `/backend-api/files/download/<id>`), Gemini/Grok from the reply's `<img>` (≥ 128 px; a
  blob that fetch can't read is drawn onto a canvas). An image-only reply counts as done
  once its reply root (ChatGPT `[data-turn-key]`, Gemini `model-response`, Grok's message)
  shows a loaded picture, or after 30 s of quiet (a thinking model must not be cut off).
- Inbox actions: `send` (default) · `read` · `list` · `projects` (the last
  three ChatGPT-only). Options: `url`, `find`, `project`, `continue`, `last`,
  `limit`, `timeout`.
- Outbox: same `id`, `status` = `ok | error | timeout | ambiguous`, and after
  a send `url` + `provider`.
- `ask` accepts only the reply whose `id` matches → never a stale answer.
- Writes are atomic (temp + rename). A `flock` allows one worker.
- **An inbox older than the outbox is never processed** (it was answered),
  even if unparseable — this fixed a real re-send after a format change.
- `>` inside the JSON is escaped so a title like `a --> b` can't end the
  comment early.

## Bridge health (`bridge.py doctor`, `health.json`; 2026-12-20)

Why: a broken site used to surface as an error in the conversation. The app's Claude then spent
turns retrying it and trying to diagnose it (a denied `bridge.py check`), and the sidebar dot stayed
green because it only asked systemd. Now the bridge keeps its own health, and the app repairs it
without Claude.

- **Passive:** after every job the worker writes the site's state to `health.json` (`ok`, or
  `error`/`refused` with `protocol.classify(text)`: `page | login | cloudflare | refused | chrome`).
  A bridge bug, an unmatched `--find` or a long answer timing out leave it alone. That costs no
  traffic: every real ask (app, aidesk, terminal) keeps the dots current.
- **Self-heal in `open_chat`:** prompt box missing and `diagnose` says neither login nor Cloudflare
  → one `reload()` before giving up (nothing has been sent yet, so it's safe).
- **`bridge.py doctor [sites] [--fix] [--json]`** holds `client.lock` and refuses while a request is
  pending (exit 5). Layers: ① service (`start`, `restart` if failed, or the inbox unanswered for
  `DEFAULT_TIMEOUT + 60` s) → ② Chrome (`ensure_chrome`; a sign-in Chrome holding the profile =
  needs you) → ③ each site: reload its tab, wait `DOCTOR_WAIT` (20 s) for the prompt box; if missing,
  login / Cloudflare / a `blocked` notice end it (`needs_you` / `refused`); otherwise
  start page → fresh tab → restart Chrome via CDP `Browser.close` (once per run; the worker
  reconnects on its next job); still missing → `broken / layout` + `report` (the `check` table).
  Results: `[{site, status: ok|fixed|needs_you|refused|broken, problem, steps, line, action}]`,
  each also written to `health.json`. `--login SITE` stops the worker, asks a Chrome that
  outlived it to quit (CDP), and runs `login`. Under the client lock a pending request has no
  asker, so before starting or restarting the worker the doctor answers it (`drop_orphan`):
  otherwise the worker would resend that old prompt and drive the tabs mid-check. A page load
  that fails (timeout, network) counts as a failed step; the ladder goes on.
- **Chrome outside the unit:** a Chrome started by the doctor (or the app's ⇄ Browser,
  `bridge.py open`) lives in the caller's cgroup, so `systemctl --user stop ai-bridge` doesn't
  close it. The worker reuses it over CDP all the same.
- **Limit:** it proves the input box, not that replies are read; a changed reply selector only
  shows on a real ask ("did not start a reply" → `page`).
- **App** (`health.py`: `read_health`, `site_state`, `overall`, `doctor`, `result_line`,
  `fix_prompt`; `classify` loads the bridge's own `protocol.py`): `_poll_bridge` (10 s) also reads
  `health.json` → one dot per site in the account menu (green ok · amber refused · red failed ·
  grey unused) and the avatar dot (red = service down, amber = a site failed last time). The menu's
  **↻ Check & fix the bridge** runs the doctor on all three. A failed `ask_reply`/`direct_reply`
  (live only) gets a `FixStrip`. Its reason comes from the reply text or, with Claude Code's
  `tool_use_result`, the `tool_result`'s stderr (`ask_errors`). The app checks that site at once
  (not for `refused`/`timeout`/`other`;
  2-min cooldown per site; while busy it retries every 8 s for ~3 min). ok/fixed enables
  **Resend** once nothing is running. Resend is `send_direct(kind="resend")`, so no Claude call, and
  Claude only hears one line about it next turn (a resent message of the *user's* goes in
  whole: Claude never saw it). The doctor gets 60 + 150 s per site; a sandboxed app
  (`UYANIXUS_DATA` set) refuses to run the real one (`health.real_bridge_guard`). The actions: Sign in (`doctor --login`, then
  Done → start the service, check again), Open browser (the ⇄ flip), Copy fix prompt (for a Claude
  session; the user decides on the tokens). `APP_PROMPT`: on a failed ask-*, no retry and no
  diagnosing, one line, carry on. Settings › Updates › Health › **Check & fix a site** runs the same.

## Sending and waiting (all providers)

1. Find the provider's tab by host (open it if missing).
2. New chat → go to the provider's start URL; `--url` → go there;
   `--continue` → stay if the tab is inside a chat. No prompt box after 30 s →
   one reload (unless signed out / Cloudflare), then the error.
3. Click the prompt box, `keyboard.insert_text(prompt)` (one input event:
   keeps newlines, never presses Enter mid-text), click Send (Enter as
   fallback).
4. Wait for a **new** reply element (provider's `first_token_timeout`: 90 s,
   Gemini 180 s). If a `blocked` notice appears instead → error with the
   site's own words.
5. Done when **the Stop button is gone and the reply text hasn't changed for
   2 s**. Overall timeout → `status: timeout` with partial text.
6. Reply text: ChatGPT → its API (exact Markdown); others → `HTML_TO_MD`
   (DOM → Markdown: headings, lists, bold/italic, code fences with language,
   tables, links, rules, LaTeX).

## ChatGPT library (`chats.py`)

Calls the endpoints the ChatGPT page itself uses, **from inside the logged-in
tab** (`API_JS` in `bridge.py`), so the session token never leaves the page.

| Need | Endpoint |
|---|---|
| recent chats | `/backend-api/conversations?offset=&limit=&order=updated` |
| search (semantic!) | `/backend-api/conversations/search?query=&cursor=` |
| projects (5 per page) | `/backend-api/gizmos/snorlax/sidebar?cursor=` |
| chats in a project | `/backend-api/gizmos/<g-p-id>/conversations?cursor=` |
| one thread | `/backend-api/conversation/<id>` → walk `current_node` → `parent` |

- Matching: exact title → unique substring → search (titles re-checked
  locally, because "PONG" finds "Table Tennis"). Otherwise exit 4 + candidates.
- Threads drop tool output, hidden/system messages, thinking, edited-away
  branches; strip citation markers; merge consecutive assistant turns.
- Endpoints take 1–2.5 s each; the project list is cached 10 min in the worker.

## Per-provider notes (as of 2026-11-13; Gemini and Grok rechecked 2026-12-20)

| | ChatGPT | Gemini | Grok |
|---|---|---|---|
| input | `form [role=textbox][contenteditable]` (ProseMirror) | `[contenteditable][role=textbox][aria-label="Ask Gemini"]` (redesign by 2026-12-20; was Quill) | `.ProseMirror[role=textbox]` (tiptap) |
| send / stop | `form button[type=submit]` / aria "Stop" | aria "Send message" / "Stop response" | `chat-submit` / aria "Stop" |
| reply | `[data-markdown-text-style=assistant-message]` | `section[aria-label^="Gemini"] > div:first-child` (turn 2+ = "Gemini (turn 2)") | `[data-testid=assistant-message] > div:not([data-testid])` (2026-12-20) |
| chat URL | `/c/<uuid>`, project `/g/<proj>/c/<uuid>` | `/app/<hex>` | `/c/<uuid>` |
| quirks | own API for exact text | atomic CSS since the redesign: match roles/aria/testids only; code = `[data-testid=code-block]` (language in its header `<span>`); its lists draw their own marker in a `<div>` (skipped); images via a plain `input[accept="image/*"]` | free-tier `usage-limit-notice` replaces replies; code in a `data-markdown-code` card, language in its `<bdi>` (checked 2026-11-18) |
