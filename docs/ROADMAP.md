# UYANIXUS — Roadmap

Build from the cheap end; each stage is useful on its own.

## Stage 0 — Bridge, always on ✅ (2026-11-12 → 13)
- [x] Playwright worker driving a dedicated Chrome over CDP
- [x] `ask-chatgpt` CLI with id-matched file protocol
- [x] ChatGPT chats/projects: `--find`, `--project`, `--read`, `--list`, `--projects`
- [x] Gemini and Grok providers (`ask-gemini`, `ask-grok`)
- [x] Chrome hidden on `special:bridge`, SUPER+SHIFT+A
- [x] `ai-bridge.service` (systemd user unit)

## Stage 1 — Discussion desk ✅ (2026-11-13)
- [x] Separate Claude session (`aidesk`) with its own rules (`desk/CLAUDE.md`)
- [x] Specialist routing (ChatGPT / Gemini / Grok), Claude's own view first,
      pushback, ≤3 exchanges then check in
- [x] Note format for `discussions/`
- [x] First real discussion
- [ ] First saved note, checked in Obsidian + Note graph

## Stage 1.5 — Hardening ⏳ (next)
- [ ] Grok: verify code blocks once its free-tier limit resets
- [ ] First commit of this repo; commit the `~/.config` pieces
- [ ] Point the service at the canonical path; retire the `ai-bridge` shortcut
      (together with the desk's permissions — see STATUS)
- [ ] `bridge.py check` for Gemini/Grok: add a `blocked`-style selector for
      Gemini's error/limit messages once one is seen
- [ ] Decide whether the worker should idle-close Chrome (saves ~1 GB) and
      relaunch on demand

## Stage 2 — GTK app ("Mission Control") ✅ built 2026-11-18, ⏳ first real use
Started on the user's call (it was the goal from the start), not on the
friction criteria this stage used to wait for.
- [x] Own window (`app/`, SUPER+U): conversations · chat · Steps
- [x] Headless `claude -p` stream-json in the desk folder; parser on recorded streams
- [x] Everything visible: every tool call, input/output, refusals, cost
- [x] Interject while it works; Stop (interrupt, process kept); resume after a crash
- [x] Direct message to one model, passed to Claude as context
- [x] Save note → "Note saved" + Open in Obsidian
- [x] Look-aware colours, cairo + no GL (41 MiB)
- [ ] First real discussion in the app (the user), and the first saved note
- [ ] Tidy-ups from that use (e.g. render Gemini `[image]`s, search conversations)

Not embedded: the chat sites themselves (see "Won't do").

## Stage 3 — Discuss → Plan → Build, one Claude memory ⏳ (2026-11-19)
The user's goal: the models discuss and finalize a project, then the *same* Claude session
builds it inside the app, consulting the models there (DECISIONS 2026-11-19).
- [x] **Phase 1 — discussion features:** stage bar, Finalize (Claude proposes, you confirm) →
      plan note + Plan tab + Approve plan, Decisions tab (who proposed, ✓ Approve), Second
      opinion on any message, direct-message chat links passed to Claude
- [x] **Phase 2 — Projects** (the user's second use case: improve the systems already built):
      a registry (4 defaults + suggestions + custom + Claude's add_project + approved plans), a
      brief per project in `discussions/projects/` that every conversation starts from and
      Claude cuts context packs from, read access to the project's folders, "N changes since
      the brief" by git
- [x] **Phase 3 — images both ways:** `ask --image` (uploads on all three sites), images in
      replies saved (ChatGPT API, Gemini/Grok page), attach/paste/drop in the app, thumbnails
      in every bubble + an image page, `screenshot(project)` (on screen via grim; the
      dashboard offscreen from a data copy), a saved note's images copied to the vault
- [x] **Phase 4 — Build mode:** "Build it here" after Approve plan; the same session resumed
      in build mode on a private **build copy** (not a worktree: see DECISIONS); edits in the
      copy free, commands and anything else asked in the app (Allow once / for this project /
      Deny); diffs in the chat; `plan_step` ticks the checklist; step mode with Continue / Run
      the rest; Review & apply (backup, 3-way merge, conflicts listed, never commits), Undo
      apply, Discard; notifications
- [x] **The Build page** (session 23): the discussion and its build as two lanes of one
      conversation, with their own pages, streams and sessions, one Claude at a time; state in the
      header, the chat and the list
- [ ] **Phase 5 — polish:** bring in a past ChatGPT chat, model status badges, strength chips

## Backlog (ideas, unscheduled)
- `--find`/`--read` for Gemini and Grok
- Save Gemini-generated images next to notes
- Glanceable bridge status (Waybar tooltip or the desk) — only if it passes
  the "worth a glance" test
- **Codex CLI** (`codex exec`, ChatGPT sign-in) for plain questions —
  official and stable; check whether the Go plan includes it
- More specialists (e.g. Claude.ai web, Perplexity) — same provider pattern

## Won't do (and why)
- **AI-vs-AI debate loops** — models converge politely, burn both plans'
  limits; the desk's "Claude critiques, user steers" is better.
- **Embedding the chat sites in a GTK WebView** — logins (Google's especially)
  refuse embedded views, and Playwright can't drive WebKitGTK.
- **Headless Chrome** — trips Cloudflare far more often; hidden-but-real
  window instead.
- **Clicking through sidebars** — breaks every redesign; ChatGPT's JSON
  endpoints are complete and faster.
