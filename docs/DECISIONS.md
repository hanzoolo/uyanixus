# UYANIXUS — Decision log

Newest first. Each entry: what was decided, and why. Add one whenever a
choice would be non-obvious to a future session.

## 2026-12-20

- **The app checks and repairs the bridge itself; Claude never does** (the user's ask: "doesn't cost
  that much token"). *Why:* a failed ask in a conversation made Claude retry, then try to diagnose,
  and every one of those calls re-sends the whole conversation. `bridge.py doctor` is plain Python
  run by the app: zero Claude tokens. `APP_PROMPT` tells Claude to say one line and carry on.
- **The check sends no message; it runs only on a failure or a click, never on a timer.** *Why:*
  automating these sites is against their terms, so traffic stays low (a reload per site, 2-min
  cooldown per site for automatic checks). Real asks already report each site's health for free
  (`health.json`).
- **Resend is offered, not automatic** (the user's pick). It goes straight to the model
  (`send_direct`), and Claude hears one line about it, not the prompt again.
- **The doctor stops where only the user can act** (sign-in, Cloudflare, a site limit, a redesign)
  and gives one button. A redesign gets "Copy fix prompt" for a Claude session, never an automatic
  Claude call: the user decides on those tokens.

## 2026-12-13

- **`## Brief to paste` is its own note section, separate from `## Handoff`, and written only on
  Conclude.** *Why:* Handoff is for a fresh Claude session on this machine (vault paths, app terms).
  The brief goes to another AI that has none of that, so it's written in the user's voice under
  fixed labels with no links. Writing it on every save would cost output tokens for nothing. Older
  notes get one assembled from their sections in code (`outcomes.paste_brief`): no Claude call, and
  the note is never rewritten.

## 2026-12-08

- **Research is a conversation kind; the research itself is a background `kh` job, never a chat**
  (session 64, the user's ask: "the processes must be in UYANIXUS"). *Why:* the scoping needs the
  discussion (Claude + the models), but the research is ~30 slow web-chat calls and two Opus calls:
  run in the chat it would cost the whole conversation per call and stall on bridge errors (the
  2026-11-29 note's finding). `kh run` is detached (setsid), so closing the app doesn't stop it.
- **UYANIXUS makes packs; the Knowledge Hub reader reads and practises them.** The reader stays a
  separate app (SUPER+K, the user's pick); UYANIXUS opens it with `khreader --open <pack>`.
- **Ask this pack is a Discussion with a `[Pack: …]` line, not a new kind.** It needs nothing a
  Discussion can't do (vault Read is already allowed), so no new kind, rules or permissions.
- **Plan review edits go through `kh` (plan-edit, replan), not the chat:** a ✕ is deterministic and
  free; a change request is one small Opus call with only the plan, not the conversation.

## 2026-11-28

- **The app runs from an installed, tested copy; updates are blue-green** (session 63, the
  user's picks: stable copy, the bridge too, full tests, health check). *Why:* the app ran from
  the folder every Claude session edits, so an unfinished edit broke the next start, with no way
  back. A version is one commit (`git archive`), tested beside the running one, switched by an
  atomic symlink swap, and watched on its first start by a guard from the old version that
  switches back by itself. Commits only: uncommitted work is listed, never installed.
- **No data migrations: data stays readable backwards** (the user didn't pick migrations).
  *Why:* rollback runs older code on newer data. Store records are append-only and the replay
  skips kinds it doesn't know, so the rule is simply: add kinds and keys, never change or remove
  them. If a change ever truly needs a new format, that's the time to add a migration step.
- **The bridge moves by its link, not its unit.** `~/development/ai-bridge` → `current/bridge`.
  *Why:* the unit, the desk's `ask-*` commands and the app's allowed tools all use that path, so
  no systemd file changes (auto mode can't write units anyway), and every update moves the
  bridge with the app. It restarts only when `bridge/` changed, and only between asks.
- **Live checks cost something, so they run on a press only** (Health › Live check: a few Haiku
  tokens; Check a site: drives the bridge's Chrome). Everything automatic is local.

- **Claude may suggest a model; it never switches by itself** (session 62). *Why:* the user decides,
  and a switch costs a full reread of the context on the new model (the prompt cache is per
  model), so a silent switch could cost more than it saves. The suggestion names that cost.
- **Model switches are worked out from each message's recorded model, not a new event** (session
  62). *Why:* every `user` record already holds the model and effort, so old conversations show
  their switches too, and nothing extra is written.
- **The Execution log is grouped by reply and written in plain words** (session 61). *Why:* the
  user couldn't read the per-tool list (347 rows of tool names and JSON in one conversation); a
  reply is the unit they think in ("what did it do when I asked X?"), and the header answers the
  three reasons to open the log (what it touched, what failed, what it cost) without opening rows.
  The raw command, diff and output stay one click in, for debugging.
- **No "Turn done" row** (session 61). *Why:* its time and tokens moved to the reply's header,
  and its detail was the reply text, already in the chat.
- **Structured replies use Obsidian's callout syntax** (session 59). *Why:* one syntax works in
  three places: the app draws it as cards, saved notes show the same in Obsidian, and a model that
  ignores the rule still writes readable Markdown. The custom kinds (`stance`, `options`, `ask`)
  fall back to plain titled callouts in Obsidian.
- **A click on an option or answer only fills the text box; it never sends** (session 59). *Why:*
  the user stays the one who decides and can add a line; a mis-click costs nothing.
- **The vocabulary lives in a user rule (`desk/rules/structured-replies.md`), not `desk/CLAUDE.md`
  or APP_PROMPT** (session 59). *Why:* only the app draws it (the terminal desk would show raw
  syntax), and a rule has an On/Off switch in ⚙ Claude Code, so the user can compare plain vs
  structured without code. Cost ≈368 tokens a message, paid only while On.
- **Keyboard: arrows leave an EMPTY text box; Alt+arrows work from anywhere** (session 58, the
  user's pick of four). *Why:* the text box nearly always has the keyboard, so plain arrows must
  stay the text's while there is text (Left / Right move the caret, Up / Down change lines). Edge
  rules ("Up on the first line leaves") would throw you out mid-edit. An empty box has nothing to
  edit, and Alt+arrows have no meaning in GTK text, so neither steals a key. Areas follow the
  screen: notes sits LEFT of the chat (beside the sidebar), so Alt+Right from the box goes to
  Activity, not notes. Esc still stops Claude while it works (checked first): it returns to the box
  only when nothing else wants it.
- **Up / Down in the chat go message by message; a long one scrolls first.** *Why:* tabbing lands
  on every paragraph and button; reading wants one step per message, and a reply taller than the
  view must not be skipped past.

## 2026-11-27

- **The app ships its own icons** (session 49). *Why:* the system theme (Papirus-Dark) draws
  heavy filled glyphs, and GTK 4.22 can't recolour outline (stroke) symbolic icons, so a theme-
  independent set is generated per mode from Lucide (ISC). Cost: a few KB in ~/.cache.
- **Glass is more opaque: window 0.80 dark / 0.86 light** (session 49, supersedes the 0.52/0.72
  "agreed numbers"). *Why:* text from windows behind read as ghost copies of the app's own text
  through the light blur. Opacity over Hyprland's global blur, which would change every window.

- **Appearance waits for Apply; the preview is scoped CSS** (session 56, the user's ask: pictures
  for every option, then Apply). Only Appearance stages (the user's pick): the other pages have
  nothing to see. A pick restyles only the preview: the pending sheets go through
  `appearance.scope_css` (every rule under `window.ux .ux-pv`, colours renamed `pv_*`) into two
  providers above the app's own (USER+2 base, USER+3 look), so the app behind is untouched until
  Apply: a display-wide restyle of a long chat costs ~0.6 s a click. The preview is the app's real
  widgets laid out at window size and drawn at 60% (`PreviewBin`), so Text width shows too; the
  wallpaper behind it is awww's, blurred. Closing with picks waiting asks (Apply focused); closes
  the app makes itself (a flip to Obsidian) keep the picks. Ctrl+scroll and the width toggle stay
  instant and drop a pick of the same key. Outlined is back as a Reply style (the user's ask).
- **Replies are plain text by default; guests stay marked** (session 55, the user's ask: text in a
  box read worse than ChatGPT's). Settings › Reply style: Clean (default: Claude and the Offline
  model plain, ChatGPT / Gemini / Grok and Claude's prompts to them in soft cards), Plain (no boxes;
  the name line's dot says who), Boxes (every reply in a card). No outlines in any of them: the
  outline, the padding and the tinted fill were what cost readability. All three are kept because
  a many-voice chat needs who-said-what more than ChatGPT's single voice does; the user picks.
  Your bubble sits 20 px past the column's edge (inside the 22 px padding: Full width never clips it).
- **The text box keeps the centred width; replies span the column** (session 54, the user's ask).
  Text width moves only the messages (`read_clamp(fixed=True)` for the dock and the Offline
  composer). Model bubbles lost their 40 px right margin, so a long reply has the text box's edges;
  short ones still fit their text at the left (the user's pick), yours stay on the right.
- **The chat fades at its edges with a mask, not a painted gradient** (session 54). `FadeBin`
  draws the scroller's top 16 px and bottom 28 px (× zoom) through an alpha mask, so text fades
  into whatever is behind it (Glass's see-through window too); a painted gradient would have been
  a band of a different opacity: a new line. Only the strips are masked: 16 ms/frame scrolling.
- **The zoom is a UI zoom, like a browser's** (session 53, the user's ask: with text-only zoom the
  text looked cramped in buttons that stayed the same size). `zoom.scale_css` multiplies font sizes
  and the geometry around them (padding, margin, min sizes, radii, icon sizes); borders and shadows
  keep their px so lines stay crisp. Code-side px follow too: the ring, the start-screen composer,
  the reading column and the side panels (stored at 100%, shown × zoom, so a drag survives a zoom).
  The restyle is debounced (180 ms after the last notch): laying a long chat out again costs
  ~0.6–0.7 s, once per gesture instead of once per notch; a centred "Text 120% · messages 19 px"
  display shows the size at once.
- **The usage ring sits under the text box, beside the model** (session 53, the user's ask), with
  "37% · resets 4:20 PM"; the Text width toggle sits under the box too (same setting as Settings).
- **Replies: solid, centred, 16 px by default** (session 52, the user's ask). *Why:* see-through
  bubbles over a busy desktop made replies hard to read, lines ran 1000+ px on a wide window, and
  14 px felt too small. Defaults match ChatGPT (a 768 px text column, 16 px body, line-height 1.5);
  all three are Settings › Appearance picks (Message boxes, Text width, Message text). Message text
  is the chat only (messages + the text box): the user chose that over growing the whole UI, which
  Ctrl+± still does. The column grows with the text size and zoom (~75 characters a line).
- **A toggle never moves** (session 48, the user's ask). *Why:* a control that shifts when the
  thing it controls opens makes the second click miss. The notes button is the top row's first
  item while closed and the notes head's first item while open, on the same spot. The sidebar's
  close button sits at the sidebar title row's **right end**, beside the notes button (session 51,
  the user's ask, superseding session 48's "open and close share one spot"): the two toggles are
  one reach apart; closed, the rail's open button is beside the notes button too.
- **The closed sidebar is a rail, not nothing** (session 48, ChatGPT's pattern): search, recent
  and projects work from pop-outs without giving the sidebar's width back.

- **No window header; the sidebar runs full height** (session 47, the user's ask, ChatGPT's
  layout). *Why:* a window-wide bar sat above the sidebar's own fill, so the sidebar could never
  read as one piece with the app's name, and the bar's line looked dated. The chat column's top
  row is seamless and stays nearly empty until a conversation has started; its controls then
  float as capsules. Supersedes session 40's "steps show once a kind is clicked".

- **The Model guide leads with Claude by app task, and benchmarks sit in one table** (session 53b,
  the user's ask). *Why:* the question in the app is "which model for what I'm doing here", so
  the table is keyed by UYANIXUS stages and says when to move up. Comparing figures across
  per-model cards meant scrolling, so they sit side by side. A column's best is ranked only within one
  test variant, so the highlight never implies an unfair comparison. Non-Claude picks stay in
  their own short list so nothing is said twice.

- **The Model guide is data with sources, not code** (session 46). *Why:* model facts and
  benchmarks go stale within months and vendors disagree with themselves across posts. Keeping
  them in `app/modelguide.json` with a source URL and read date per figure lets a later session
  re-check and replace them without touching the page; `modelguide.check()` refuses a figure
  without a source. Practical guidance (the task table) leads; numbers support it.

- **Settings is a dialog over the app, reached from an account menu** (session 44, the user's
  ask, modelled on the Claude app). *Why:* the full page was one long scroll that took the window
  away from the conversation. A contained card with categories keeps context and scales as
  settings are added: a new `appsettings` key lands in its section's category (`SETTING_PAGE` /
  `SECTION_PAGE`). It's a layer in the window, not a separate window, so the Look's glass applies
  and Hyprland doesn't tile it.

- **New conversation is always a normal one; a project or system is entered explicitly**
  (session 42, the user's ask). *Why:* the sidebar filter used to carry into every new
  conversation, with no visible way out. Now the top New (and Ctrl+N) goes home, a project's own
  "+ New in …" row starts one inside it, and the start screen names the context with a ✕. The
  header shows where a conversation lives as plain text, not a menu; changing it is the row ⋯
  (Move to project…, System…). The header's ⋯ went: each item had a better home.

- **The start screen uses Settings' segmented control, and its cards span the composer's width**
  (session 41). *Why:* one look for "pick one of these" across the app, and on the start screen
  every block shares the same 720 px edges, so it reads as one column.

- **The stage steps float over the chat; the header's centre is the app's name** (session 40, the
  user's ask). *Why:* the steps meant nothing on a fresh start screen, before Discussion or Plan &
  build was picked, yet they took the header's centre. They show once a kind is clicked or the
  conversation has a message. Only on the Chat page: the Build page already says where the build
  stands in its own head.

- **The model picker lists every model the CLI serves on this plan: aliases first, older models
  by full id** (session 39).
  - *Why aliases stay first:* saved picks and the defaults use them, and they follow each family's
    newest model on their own.
  - *Why full ids for the rest:* that's how the CLI reaches an older model.
  - *Why an unsupported effort becomes default:* `--effort xhigh` on Opus 4.6, or any level on
    Haiku 4.5, would at best do nothing, while the label claimed it.
  - *Why Fable stays with a label:* it works once usage credits are bought. Fable 5.1 / 5 cost the
    same and are older, so they're left out.

- **A new conversation is named by Claude Haiku, once, after the first reply** (session 38,
  the user's pick).
  - *Why after the reply:* the reply says what the conversation is about better than a greeting does.
  - *Why Haiku and not the local Ollama:* Ollama here is CPU-only and holds one model at a time, so
    it would push out the user's loaded model and take 10–30 s. Haiku with no tools and no
    settings costs a few hundred tokens and about 2 s.
  - *Why once (`title_auto` "pending"):* a failed call keeps the placeholder rather than retrying
    every turn. *Why a rename always wins:* the title is the user's.
  - *Why no session is saved:* `--no-session-persistence`, so the titling calls never show in
    Claude Code's own history.

- **The composer is a one-row pill until the text needs more; it floats on the start screen**
  (session 37, the user's picks).
  - The usage ring sits beside Send, not in the header.
  - *Why the pill:* an empty two-row capsule was 108 px of nothing.
  - *Why back to the pill only when the box is empty:* text wraps differently at the two widths,
    so a "fits one line?" test both ways would flip back and forth while you type.
  - *Why the input scroller is EXTERNAL:* an AUTOMATIC scrollbar reserves its own minimum height
    (46 px) even when hidden. A font-measured `min_content_height` keeps one line visible.
  - *Why floating is the dock moving, not a second composer:* every reference to `self.input`,
    the image strip and the drop target stay single.

## 2026-11-26

- **Project and system instructions are standing instructions in Markdown notes** (session 36,
  the user's picks).
  - A Project's are in `desk/projects/<name>.md` and a System's in `desk/systems/<slug>.md`, in
    the rule format, appended after the user's rules: system, then project.
  - They replace session 32's chat note, which was prepended to the first message once.
  - *Why:* Claude Code's autocompact can summarise a chat note away, and Claude then silently
    stops following it. Build steps never got it. Instructions in the system prompt survive
    both, at the same token cost.
  - *Why files:* every other instruction is a note in Obsidian; a box in `groups.json` wasn't.
  - The order goes from general to specific, so the project's own words win.
  - The brief stays "what the system is" (read on demand); instructions are "how to work on it"
    (always on).

- **Outcomes is a page, read from the notes** (session 35, the user's pick of "full page").
  *Why:* summaries need width to read, and the sidebar stays beside the page so you can jump
  to a conversation. Cards read `meta.json` + the note's `## Conclusion` / `## Summary`, never
  `events.jsonl` (megabytes for a long conversation), and are rebuilt on each open instead of
  kept live.
  - **Four colour groups by meaning, not one per state** (the user's pick). The groups are
    talking (grey …), decided (amber ◇), building (blue ⚒) and done (green ✓, ↗ for built
    elsewhere). *Why:* nine colours would be noise. The question at a glance is "is this
    finished, waiting on me, or still open?". The glyph carries the meaning without colour too.
  - **"Talked on since this summary"** compares `last_user` (chat lane only, so build steps
    don't count) with `summary_at`. Old conversations have no `summary_at` and never warn: no
    false alarms.
  - **Not finished = no state and untouched 3+ days**, not every open conversation. *Why:* the
    list already shows what you're in the middle of; the page is for loose ends.

- **Side notes are the user's alone** (session 34). Nothing in the send path reads `sidenotes`,
  and a window test asserts the note text never reaches Claude. *Why:* the user asked for a layer
  "that only I use"; anything Claude should know goes in the chat or a project's instructions.
  - **In the vault, `uyanixus/side-notes/`** (the user's pick): readable in Obsidian. Pages are
    named by file; a chat's note is `chats/<cid>.md` (a rename never moves it) with the title
    in frontmatter. The folder sits beside the repo's symlinks, so it's never committed.
  - **Never overwrite a newer disk copy:** Obsidian can edit the same file, so a save checks the
    mtime it loaded and, if it moved, keeps both (ours as a "(UYANIXUS <time>)" sibling).
  - **Checklists stay Obsidian Markdown** (`- [ ]`): the panel only styles and toggles the text,
    so the files read the same in both places.
  - **Sandboxed runs can't reach it:** with `UYANIXUS_DATA` set, the root defaults into the sandbox.

- **Claude's instructions are reviewable in the app; only Markdown is editable there** (session
  33, the user's call). Settings › Claude Code shows every layer (① CLI, ② `desk/CLAUDE.md`,
  ③ `APP_PROMPT`, ③b `BUILD_PROMPT`, ④ your rules, ⑤ message notes, ⑥ on demand) with ≈ tokens.
  `APP_PROMPT`/`BUILD_PROMPT` **stay in Python, view-only**. *Why:* they name the app's tools and
  the formats it parses, so a change there is a code change with tests. The long version is
  [INSTRUCTIONS.md](INSTRUCTIONS.md).
- **Your own instructions are rule files in `desk/rules/`, appended after the app's** (session 33).
  Each has `applies: always | discussion | plan | build`, an On/Off switch (`prefs.json` ›
  `rules_off`) and a token count. *Why:* the user asked to "add md" without a code change. One
  file per rule keeps each one small, switchable and visible in Obsidian (`uyanixus/desk` links
  the repo's `desk/`). The token count is there because every On rule is re-sent with every message.
  - The desk still can't edit its rules (Edit/Write only in `discussions/`).
  - The terminal `aidesk` doesn't read them; a rule for both belongs in `desk/CLAUDE.md`.
- **An edited rule applies from the next message: an idle session restarts with `--resume`**
  when the rules' text or `desk/CLAUDE.md`'s mtime changed since it started
  (`config.instructions_sig`). *Why:* Claude Code reads its system prompt and CLAUDE.md only at
  start. A busy turn is never cut. The restart re-reads the conversation without the cache once,
  which is accepted.
- **Settings › Claude Code exposes three knobs, and a stored pick beats the constant.** The knobs
  are fresh start at, compact at, and build asks. *Why:* the `config.py` constants stay the
  documented defaults (and what tests switch). Allowed tools stay **read-only** (a gloss list):
  the user grants permissions in code, never by a click.
- **The Note graph in UYANIXUS is the dashboard's page, lazy and droppable** (session 33).
  - Built on the first open (⋯ → Note graph), ticking only while shown, disposed and
    `malloc_trim`med 60 s after you leave.
  - It starts on `discussions` + `uyanixus`; the rest of the vault is one FOLDERS click away.
  - *Why:* the user wanted a graph that "doesn't affect when not using". The dashboard's
    page was already built that way, so it's reused as is (no dashboard edit) rather than copied.
    A failed import shows a notice; it never breaks the app.

- **The user's own Projects are separate from the code-linked ones** (session 32, the user's
  call). The new ones (`groups.py`) only file conversations, with an icon, a colour and optional
  instructions. The old ones (`projects.py`) carry a folder, a brief and read access. A
  conversation can be in one project *and* about one system. *Why:* systems are real parts of the
  machine; the user's groups are just for organising, and mixing them would put folder/brief
  machinery on a "Japan trip".
  - **On screen: Projects (new) and Systems (old).** *Why:* "Projects" is what ChatGPT calls them,
    and the old ones already appeared under "Your systems". Internals keep `groups`/`projects` so
    the code never mixes the two.
  - **Icon and colour are stored by name**, mapped to icon names and CSS classes in code and
    `app.css`. *Why:* nothing user-supplied reaches a path or a stylesheet, and the palette can
    change without touching the data.
  - **Deleting a project rewrites no conversation**: their `group` id stops resolving and they
    read as unfiled. Moving a conversation doesn't bump `updated` (it isn't activity).
  - **Instructions are sent like the system brief block**: on a new session or when they
    changed (hash in `group_told`), chat lane only.

- **A conversation's actions live in a ⋯ menu on its row** (session 31, the user's ask), not
  behind a hover trash icon and a double-click. *Why:* a menu says what you can do; the gestures
  had to be known. Double-click rename stays as a shortcut. The menu only *starts* each action:
  trash still confirms inline in the row (Enter goes ahead), rename is still the inline entry.
  The popover is built lazily and its item runs after it closes (the action rebuilds the row,
  which would destroy the popover's owner mid-close).

## 2026-11-25

- **A conversation is a Discussion or a Plan & build, picked at its start** (session 28, the
  user's pick over "decide at the end"). It defaults to Discussion. *Why:* most conversations
  end in an answer, not a build, and the app pushed every one toward Build. It can be switched
  later from ⋯, but not back to Discussion once there's a plan. Named "Plan & build" because
  "Project" already means a system with a brief.
- **Building elsewhere = copy a prompt + Mark as built** (the user's pick; no terminal
  launcher). *Why:* the plan note's Handoff already stands alone, so any Claude can build from
  it. Marking it built keeps the list honest ("Built elsewhere", not "Ready to build").

- **A build asks nothing** (session 26, the user's pick over "all but risky commands").
  `config.BUILD_AUTO_ALLOW` answers every permission request at once, and Steps lists each as
  "allowed (auto)". *Why:* the Nov 24 build asked ~60 times, nearly all test runs piped to
  `tail`, which "Always allow" can't cover. Starting the build is the consent. Cost: nothing
  stops a build command that writes outside the copy (Claude is told not to; Review & apply
  is still the only way Edit/Write changes reach the live project). False brings the strip back.
- **No run mode: every step waits for the user** (session 26). *Why:* "Run the rest" chained
  steps 2–13 on Nov 24 without the user's say. A step can also end unfinished (usage limit,
  error, Stop) and must not be followed by the next one. After each build turn the strip
  shows "Continue to step N+1", or "Retry step N" if the step isn't marked done.

## 2026-11-22

- **The build gets its own page and lane, linked to its discussion** (session 22, the user's ask:
  one place for both was hard to follow). *Why:* the discussion and the build answer different
  questions ("what do we want?" vs "is step 3 right?"). Mixed in one chat, neither is readable.
  The card and the list's state line keep the link visible from the discussion's side.
- **Lanes in one record, not two folders.** *Why:* the link is then built in, the record stays one
  Grep-able file for both lanes, and old conversations need no migration (the lane is inferred).
- **One Claude at a time** (the user's pick). *Why:* each lane re-sends only its own session, and
  two processes would double the usage while both run. Each build step is a fresh session
  anyway, so switching lanes between steps costs nothing extra.
- **Panels resize on a grip, not a `Gtk.Paned`** (session 22). *Why:* the panels live in
  crossfade revealers that are hidden after the fade. A Paned's position would fight that, and
  the right panel's width would be "total − position". A grip inside each revealer hides with
  its panel and keeps the box layout as it was.
- **Text size scales the CSS text, only fonts** (session 22, the user's pick: text, not the whole
  UI). *Why:* every sheet sizes text in px, and GTK scales px neither by `-gtk-dpi` nor by the
  DPI setting (measured). A regex over `font-size` before loading is how design.py already
  scales radii. **Superseded in session 53:** the zoom scales the whole design (see the top).
- **Spacing rules live at the top of app.css**, and panel insets are CSS classes, not
  `margin_*` arguments. *Why:* the mismatches came from numbers split between Python and CSS.
- **A fresh session per build step, from the note's `## Handoff`** (session 21, the user's
  idea). This replaces 2026-11-20's "one session, auto-compacted". *Why:* the build re-sent
  the whole discussion plus every earlier step's reads and edits on each call (Nov 19: 13.2M
  of 14.4M tokens). The goal "the same Claude builds it in the app" still holds where it
  matters: it's built in the app, and the user sees one chat. Claude's working memory is the
  Handoff plus one line per finished step. The conversation record stays Grep-able, so a
  missed detail costs a search, not the whole history on every call.
- **Long discussions are offered a fresh start, not forced** (past 80k). *Why:* the Handoff
  turn costs one call at the old size, and the user decides when a discussion is worth it.
- **Both model picks are the user's** (talking, building), saved separately. *Why:* the user
  asked to choose them; auto-switching to Opus, plus the prefs leak, kept them on Opus/high
  without knowing.

## 2026-11-20

- **Sonnet talks, Opus builds; one session, auto-compacted at 120k** (session 20, the user's
  choice). *Why:* 90% of a session's tokens went to its build phase, and relaying a
  discussion doesn't need the biggest model. Compaction keeps "the same Claude builds it"
  (the user's goal) instead of a fresh session for the build. A model picked by hand during
  a build stays with that conversation; prefs keep the discussion pick.
- **The headless desk runs lean** (`config.LEAN`): no skills, only the six built-in tools it
  uses. *Why:* everything in the context is paid again on every call; this halved the
  per-call baseline. Add a tool to `--tools` *and* `ALLOWED_TOOLS` if the desk ever needs one.

## 2026-11-19

- **The UI redesign: three header zones, a composer capsule, Liquid Glass** (session 19, from
  a discussion with Gemini, `discussions/2026-11-19-uyanixus-ui-redesign-liquid-glass.md`).
  *Why:* the header gave 11 controls equal weight and repeated the composer's pickers; the
  user found the app unstructured.
  - Model · effort moved to one composer chip, and Stop is the composer's Send while Claude
    works. Send stays Send once you type, because typing mid-turn feeds the running turn.
  - The usage line became a header gauge (tooltip has the details). The bridge label shows
    only when the bridge is down.
- **Glass = Hyprland's blur behind a translucent window, not CSS blur.** *Why:* GTK4 under
  cairo has no `backdrop-filter`. The window must be drawn at `opacity 1.0 override`, or the
  95 % rule makes the text see-through as well.
  - Inner layers' alphas are derived so the total over the blur matches the agreed numbers.
  - Blurred shadows only on floating chrome, because cairo pays for every blur while scrolling.
- **The app has its own Settings (`appsettings.SECTIONS`) and its own CSS layer
  (`appearance.py`, priority USER+1)** (the user's ask: more themes and settings coming).
  *Why:* a registry makes a new setting or style one entry. A forced light/dark mode derives
  its ground from the Look (with the accent kept readable), so every Look still works.
  Classic on its own Look adds no CSS: it looks as before.
  - Not `settings.py`/`themes.py`: the app's folder is first on `sys.path`, and a name used
    in `~/.config/controlpanel` would be shadowed.
- **Gemini dark blue, Grok black** (the user's pick). On dark, Grok's black box gets a silver
  edge so it still reads.
- **"Always allow" is for one simple program, never for dangerous ones** (session 18, the
  bug review). *Why:* a remembered `python3` was auto-answering `python3 x; rm -rf ~`. Now only
  a single command with no `; & | ` $( < >` or newline matches; `sudo su rm sh bash git curl
  wget dd chmod chown mv cp ln find tee kill systemctl env xargs …` are never offered
  "always"; risky variables (`LD_*`, `PATH=`, `PYTHONPATH=` …) always ask.
- **Build mode works in a private build copy, not a git worktree/branch** (session 17,
  refining the user's "own branch"). *Why:* `~/.config` had 58 uncommitted changes from
  parallel sessions and its files are the running tools, so a branch there would build on
  stale code and get in their way; UYANIXUS's repo had no commit at all. The copy
  (`DATA/builds/<conversation>/work`) has its own git history (one commit per step), the
  same safety: isolated, reversible, nothing lost.
  - **Apply never commits** (house rule: commits are the user's). It backs up each file it
    replaces (in the build and in the project's `backups/<date>-uyanixus-<slug>/`), merges a
    file another session changed meanwhile (`git merge-file`), and leaves a clash alone.
  - **Edits in the copied folder need no approval; everything else asks** in the app. Not the
    whole work dir: it also holds links to the live siblings (for imports), and a write
    through one of those would reach the live system.
  - **Permission rules with absolute paths need `//`** (`Edit(//tmp/x/**)`): a single slash
    is relative to the project, so the copy's edits kept asking (found live).
- **Images both ways, every one shown in the chat** (session 16). *Why:* the user works on
  visuals and wants Gemini to see the dashboard and to see what each model sends and gets.
  - **No confirm before a screenshot is sent** — the user's call (the recommendation was to
    ask: screenshots can show tasks and notes). Every image still shows in the chat.
  - **Hidden windows are drawn offscreen from a copy of their data**, never by switching the
    screen (house rule) and never in the dashboard's own app id (it would drive the live one).
  - **Received images are saved by the bridge as files**, so Claude can Read them and judge
    them itself instead of relaying a model's description.
  - **A saved note's images are copied to `discussions/attachments/<conversation>/`**, so
    the note shows them in Obsidian.
- **Projects: one brief per system, in the vault** (session 15). *Why:* the user wants to
  improve the systems already built (dashboard, control panel, Waybar, UYANIXUS) by
  discussing them with the models, without re-explaining and without the concept getting lost
  between AIs. The docs are too long to send (dashboard.md is 60 KB), so Claude keeps a 1–2
  page brief and sends each model the part its question needs. In the vault so the user can
  read and edit it. Projects come from the four defaults, suggestions, a custom folder,
  Claude's `add_project` (the user confirms), and approved plans that name a folder.
  - **Claude may read a project's folders, not write them**, until Build mode (checked live:
    Read allowed, Write denied).
  - **Build mode will use a git worktree**, not a branch switch: `~/.config`'s files are the
    running tools, so switching that checkout would change the live desktop.
- **UYANIXUS's goal: one Claude memory from discussion to build, inside the app** (the user,
  session 14). Models discuss and finalize a project (Claude leads), then the *same* session
  builds it in the app, consulting the models there; the user reads, steps in, decides. *Why:*
  planning on the ChatGPT web and pasting into Claude Code loses the reasoning. The user picked
  building **inside the app** over a terminal handoff (more structured and visible).
  - **Build safety: its own git branch**, Accept merges, Undo switches back (nothing deleted).
  - **Step mode by default** (pause after each step), run mode on request.
  - **Claude proposes Finalize, the user confirms**; a Finalize button is always there.
  - **One right panel, tabs** Plan · Decisions · Steps (not more panels).
- **Claude reports decisions and the plan through the app's own MCP tools**
  (`app/uyanixus_mcp.py`: record_decision, propose_finalize, set_plan; each answers
  "Recorded."). *Why:* the app already reads and stores every tool call, so the call's input is
  the structured record: no text markers to parse, and replay rebuilds it. `--strict-mcp-config`
  keeps the user's other MCP servers out of the headless desk (none was allowed anyway).
- **Side panels push the chat aside, they don't cover it** (session 11, reversing session
  10's cover-and-close pop-outs). *Why:* the user tried the covering version and wanted to read
  the conversation with the list open. They're toggled and remembered, and Steps counts while
  it's closed. A crossfade, not a slide: a slide re-wraps the whole chat on every frame.
- **Flips park the target instead of sending it home.** *Why:* the user wants the app to change
  its screen in place, like tabs, with no window flying in or dropping into the background.
  Session 10 re-tiled a cold-started Obsidian behind the app on Back. Parking is on a hidden
  special workspace because every window is 95 % opaque, and `no_anim` makes the swap instant.
  Cost: while the app is open, Obsidian isn't on its own workspace; closing the app gives it
  back.
- **Match window classes against the live machine, not memory.** *Why:* ⇄ Obsidian waited for
  class `obsidian`; Obsidian 1.15 maps as `md.obsidian.Obsidian`, so the flip never fired. The
  session-9 tests used a fake Hyprland with the same wrong class, so they passed.

## 2026-11-18

- **Stage 2 now, not after friction.** *Why:* the user said a GTK4 app was the
  goal from the start; the "wait for friction" rule was ours, not theirs.
- **Own window, chat + full Steps, direct messages too.** *Why:* the user's picks
  (over a dashboard page / a quieter view / Claude-only input).
- **Claude runs headless (`claude -p`, stream-json in and out) in
  `~/development/ai-desk`.** *Why:* the same desk rules and `ask-*` usage as
  `aidesk`; stream-json gives every event live and lets the app write messages
  in mid-turn. No terminal emulator inside the app.
- **Fixed allowlist + `--permission-prompts none`.** *Why:* a headless session
  can't show a prompt; without this a disallowed call would hang the turn. A
  refusal is immediate and visible (red notice, Steps row). The list is in
  `app/config.py`, the user's to change.
- **Stop = stream-json `interrupt`, not kill.** *Why:* verified to end the turn
  at once and keep the process (no restart, no lost context); kill + `--resume`
  stays as the crash path.
- **Direct messages only while Claude is idle, then handed to Claude as
  context.** *Why:* the bridge serves one job at a time; Claude should know
  what was said behind its back.
- **The app keeps its own record** (`~/.local/share/uyanixus/conversations/`),
  not Claude's session files. *Why:* replay needs the display events (who said
  what to whom), and Claude's internal transcript format isn't ours to depend on.
- **"You" is the look's foreground, models use palette colours.** *Why:*
  Cyberpunk's accent is the same yellow as its amber (Claude); checked by pixel.
- **`GDK_DISABLE=gl,vulkan` beside `GSK_RENDERER=cairo`.** *Why:* cairo alone
  still let GDK set up GL: 112 → 41 MiB PSS.
- **Grok code cards in `HTML_TO_MD`.** *Why:* Grok's code block is a
  `div[data-markdown-code]` with the language in a `<bdi>`, no `language-` class;
  the header text leaked out as a stray line.

## 2026-11-13

- **One project home: `~/development/uyanixus/`** (docs + `bridge/` + `desk/`,
  one Git repo). *Why:* one place to resume; the pieces had spread over three
  folders. Old paths kept as shortcuts so nothing running had to change.
- **The desk runs from `~/development/ai-desk`, its rules live in
  `desk/CLAUDE.md`.** *Why:* Claude Code loads parent-folder `CLAUDE.md` files;
  inside this repo the desk would inherit the builder guide.
- **Desk calls `ask-*` in the foreground (600 s Bash timeout).** *Why:* the
  first real discussion backgrounded the call, ended its turn, and had to
  pick the reply up later — clunky for a 10–60 s wait.
- **Optional `blocked` selector per provider.** *Why:* Grok's free-tier limit
  replaces the reply with a notice; without this the bridge waited 90 s and
  said "no reply" instead of the real reason.
- **Reading a reply never auto-waits** (`reply_text` returns "" if the element
  vanished). *Why:* Grok swapped its placeholder for the limit notice and
  Playwright hung 30 s on the vanished element.
- **Gemini gets a 180 s first-reply wait** (others 90 s). *Why:* "Gemini Auto"
  took ~60 s to start on a trivial prompt.
- **Sign-in windows open without `--class=ai-bridge`.** *Why:* the class is
  what Hyprland hides; the login window has to be visible.
- **Specialists, not debates.** The user picks one model per kind of task
  (ChatGPT: brainstorming/general · Gemini: visuals, animation, online data ·
  Grok: open takes). *Why:* the user's own intent; debate loops converge
  politely and burn both plans' limits.
- **Gemini output is text only** (images → `[image]` + chat link). *Why:*
  user's choice; image download is unverified extra work.
- **Notes go to the vault's top-level `discussions/`.** *Why:* user's choice;
  a top-level folder gets its own colour and toggle in the Note graph
  automatically.
- **Rename `chatgpt-bridge` → `ai-bridge`; `ask-*` links to one `ask`
  script.** *Why:* it serves three providers now; renaming was free before the
  first commit.
- **Chrome window class `ai-bridge` on `special:bridge`, toggled with
  SUPER+SHIFT+A.** *Why:* `--class` sets the Wayland app_id (verified), so the
  rule matches only the bridge's Chrome, never the user's own; a hidden real
  window beats headless (Cloudflare).
- **systemd user service** (`WantedBy=graphical-session.target`). *Why:* uwsm
  exports the display environment to the user manager, so a service can open
  Chrome; no terminal to babysit. Installing it is the user's step (Claude's
  auto mode blocks writing units).
- **The desk is a separate Claude session, no GUI yet.** *Why:* gives the
  "raw vs discussion Claude" separation at near-zero cost; the GTK app waits
  for real friction.
- **ChatGPT data from its own JSON endpoints, not sidebar clicking.** *Why:*
  the sidebar shows ~15 chats and changes with every redesign; the endpoints
  reach every chat and project and return the exact Markdown. Same terms
  position (the user's own logged-in page).
- **`--find` re-checks titles locally.** *Why:* ChatGPT's search is semantic
  ("PONG" returned "Table Tennis History Summary"). Ambiguity → exit 4 with
  candidates, never a guess.
- **Post into an existing chat only when the user named it.** *Why:* it writes
  in their name and feeds a ChatGPT project's memory.
- **JSON header in the message files.** *Why:* titles and project names
  contain spaces; the first `key: value` header couldn't carry them.
- **Inbox older than outbox = already answered.** *Why:* after the header
  change, the worker re-sent an old, unparseable request. mtime order holds
  regardless of format.
- **Project list cached 10 min.** *Why:* the sidebar endpoint takes ~1.2 s per
  5 projects (21 projects ≈ 6 s).
- **Transcript separators `──── You · time ────`, not `### You`.** *Why:*
  replies contain their own `###` headings.

## 2026-11-12

- **Real Google Chrome over CDP with its own profile**
  (`--user-data-dir=~/.local/share/ai-bridge/chrome-profile`). *Why:* Chrome
  136+ refuses the DevTools port on the default profile; a real Chrome (not
  Playwright's Chromium) keeps logins and looks like a normal browser.
- **`bridge.py login` launches Chrome without the DevTools port.** *Why:*
  sign-in pages are pickier about automated browsers.
- **Python Playwright from the Arch repo** (`python-playwright`). *Why:*
  matches system Python 3.14; no venv.
- **File protocol with ids + atomic writes + flock.** *Why:* never a stale or
  half-written reply; one worker at a time.
- **"Done" = Stop button gone AND text unchanged 2 s.** *Why:* either signal
  alone returned half answers.
- **`keyboard.insert_text` for prompts.** *Why:* one input event keeps
  newlines and never triggers Enter-to-send mid-prompt.
- **Selectors read from the live page, kept in one place.** *Why:* ChatGPT's
  2026 redesign had already broken every documented selector.
- **No OpenAI API.** *Why:* the user's requirement — use existing
  subscriptions. Known cost: it's against the sites' terms; keep it personal
  and low-volume.
