# UYANIXUS — Session log

Newest first. One entry per working session: what was built, what broke and
how it was fixed, and what was learned. Detail lives in the other docs.

## 2026-12-20: bridge Check & fix; Gemini and Grok fixed

**The user asked:** a conversation stalled on "bridge errors". They wanted a cheap refresh that
checks the bridges and fixes what's broken. Decided: per-site dots + ↻ in the account menu and a
strip on the failed reply; on failure, auto-check + safe fixes, then offer Resend (no auto-resend).

**What had happened** (conversation `20261220-162418-57db9b`): Gemini failed twice with "prompt box
not found". The app's Claude then tried `bridge.py check gemini`, which was denied, and spent a ~$0.54
turn explaining. The dot stayed green (systemd only).

**Fixed (root cause):** **Gemini redesigned its page** (atomic CSS; Quill editor gone). New prompt
/ reply / upload selectors; `HTML_TO_MD` learned `[data-testid=code-block]` and lists that draw
their own marker. Later turns are `aria-label="Gemini (turn 2)"`, so a first exact-match selector
broke `--url`: hence `^=`. The new feature's own test then found **Grok** broken since ~12-09: the
reply body lost its class ("did not start a reply"; it did answer). New `assistant` selector.
Both pass PONG, `--url` and the formatting test; Gemini images too.

**Built:** `protocol.classify` + `health.json` (the worker records each job); reload-once self-heal
in `open_chat`; `bridge.py doctor` (ARCHITECTURE › Bridge health); the app's dots, ↻, `FixStrip`
(auto-check, Resend via `send_direct(kind="resend")`, Sign in / Open browser / Copy fix prompt),
Settings › Health › Check & fix a site; an `APP_PROMPT` rule (no retry or diagnosing on a failed ask).
Tests: `bridge/tests/test_doctor.py` (19), `app/tests/test_health.py` (+7), `test_window`
`test_9b_bridge_check`. The window suite now runs against a fake `bridge.py` and a sandboxed
`AI_BRIDGE_STATE`: an auto-check must never drive the real bridge from a test.

**Review (same day), 12 fixes:** a (re)started worker resent the orphaned request while the doctor
checked the tabs (now answered first: `drop_orphan`); one failed page load ended the whole ladder;
Sign in failed silently if the doctor had restarted Chrome (outside the unit, so `stop` left it:
now asked to quit over CDP; the app shows `--login`'s errors); `health.json` was written after the
outbox (stale dot, race); a failed ask's reason lives in stderr when Claude Code sends
`tool_use_result`, so the bubble said "(empty reply)" and a limit wasn't recognised; resending your
own message told Claude it was its own; a 240 s cap could kill a three-site ladder; duplicate
queued checks; non-site failures auto-checked; a sandboxed app could reach the real bridge.
Bridge 57 tests, app 221 + window suites.

**Learned:** a check that sends nothing proves the input box, not that replies are read. Passive
health from real asks covers that half. `test_2_memory` is noisy (123–145 MiB run to run, with or
without this change).

## 2026-12-13: Outcomes cards + a brief to paste elsewhere

**The user asked:** the Outcomes card and Conclude were confusing. They wanted a separate summary of
the whole conversation and a structured text to paste outside UYANIXUS to build it there. The
card's `More ▾` was far to the right and showed little. They also wanted a Copy button on Conclude.

**Built:**
- The note gains **`## Brief to paste`** (desk/CLAUDE.md, `CONCLUDE_PROMPT`), written on Conclude
  only. It stands alone for another AI under fixed labels (Goal … Start by), with no WikiLinks.
  `## Summary` now covers the whole conversation in 4–8 sentences.
- `outcomes.py`: `note_excerpt` returns `summary` / `conclusion` / `brief`. **`paste_brief(path)`**
  returns the written brief, or for older notes builds one from Summary, Conclusion (or Plan),
  Decisions, Handoff and Open questions (`assembled`). It strips `[[links]]` and drops "None yet"
  sections. Search reads the summary too.
- The card shows labelled **About** (Summary) and **Outcome** (Conclusion) lines. The buttons are
  left-aligned: Open · View note · **Details ▾** · **Copy brief**. Details opens inside the card:
  Summary | Conclusion | Brief to paste, with a Copy button whose label follows the tab.
  `_flash_copy` shows "Copied ✓" for 1.5 s and then puts back the current tab's label.
- The chat's **Note saved** row has **Copy brief** in a Discussion.

**Tests:** `test_outcomes` (+5), `test_window_outcomes` (Details next to View note by bounds,
clipboard read back, the note row). `render.py RENDER_OUTDETAILS=1`. Backups are in
`app/backups/2026-12-13-outcomes-brief/`.

**Same day, second pass (the user: card text ran edge to edge and read as wordy; they picked two
columns of cards, 2 lines each from the options).**
- The cards are now in **two equal columns**, or one when the page is under ~850 px
  (`_ColumnsLayout`).
- A FlowBox was tried first and dropped. It counted cards per line from their natural width, and
  a wrapping label's natural width is its whole text on one line, so every card took a full row.
  Homogeneous mode also gave every row the tallest card's height, which left big gaps.
- Cards are dealt left, right, … by position and stacked per column, with no row heights. Putting
  each card into the shorter column was tried and dropped: that choice is redone on every layout,
  so opening Details made other cards jump columns.
- `_plain_excerpt` joins a section into one paragraph (list items with " · "), so About and
  Outcome really stop at 2 lines. `set_lines()` cuts per paragraph, so a multi-line Conclusion had
  shown whole.
- Tests: two columns side by side with equal width, Details moves no card to the other column,
  and the excerpt is one paragraph. Backups are in `app/backups/2026-12-13-outcomes-grid/`.

Third pass (the user's ask: keep the 2-line cards, but have an option for the full text): a
**Card text Short | Full** switch at the right of the filter row, saved as the setting
`appearance.outcomes` (Settings › Appearance › Outcome cards, with its own picture in
`settingviz.py`). Full draws each section with `md_widget`, so a Conclusion's list stays a list.
Changing it in either place moves the other and refills the page at the same scroll. Test:
`test_full_text_switch`. Backups are in `app/backups/2026-12-13-outcomes-fulltext/` (settingviz.py
is in git).

## 2026-12-10: SUPER+U goes to the open window

**The user asked:** with the app already open on another workspace, SUPER+U showed nothing; it
should take them to it. **Cause:** `App.handle` only called `present()`, and with Hyprland's
`misc:focus_on_activate` off that just marks a window urgent. **Fix:** `App.bring` adds
`dispatch focuswindow address:…` (no warp), which switches to the window's workspace. Review
pass: toggle-close now also needs Hyprland's `activewindow` to be the app (`App.focused`,
`hypr.active_window`), since a stale GTK `is_active()` would have closed it instead; the flipped
path keeps plain `present()` (`flip_back`'s batch already focuses the app). 7 stubbed cases +
`tests.test_hypr` (21) pass.

## Session 64 — 2026-12-08: Research conversations + the Knowledge page (Knowledge Hub)

**The user asked:** the Knowledge Hub (verified study packs, `~/development/knowledge-hub`,
built the same day as a standalone CLI `kh` + GTK4 reader) should live in UYANIXUS: start with a
discussion of what to learn, structure it, run the research from here, plus a library, Ask the
pack, Extend and a Quiz. The reader stays its own app (SUPER+K).

**Built:**
- A third kind, **Research** (`KINDS`, stages Discuss · Plan · Research · Pack). Claude scopes the
  pack with the models; **Write the brief** (the header action) → the note's `## Research brief`
  + the new MCP tool **`set_research_brief`** → a brief card with **Plan the pack**.
- `research.py` (no GTK): runs `kh … --json` (Gio, attached) and `kh run` **detached** (`setsid`,
  JSON lines into `DATA/research/<conv>/run.jsonl`), so research survives closing the app;
  state texts for the list and Outcomes ("Plan ready", "Researching · …", "Pack ready · 74% verified").
- `research_lane.py` (a mixin of Window): the Research page (brief, plan with ✕ per card/chapter,
  "Ask Opus to change it" → `kh replan`, Approve & research, live progress from the log + `kh
  status`, result with Open in Knowledge Hub · Ask this pack · Quiz · Extend), the research card in
  the chat, and the **Knowledge** page (sidebar + rail): every job and pack from `kh list`.
- **Ask this pack**: a new Discussion with a `[Pack: …]` line (answer only from the pack, cite
  cards and sources). The desk can already Read the vault, where packs live: no new permission.
- **Extend**: question / new chapter / Gemini's suggestions / retry unverified → `kh extend` → the
  round's new cards for approval on the same page → only they are researched, only the chapters
  they touch rewritten, the same pack republished.
- **Quiz**: `kh quiz` (Opus, verified claims only) → the reader opens on the quiz.
- `store.RECORDED` + `research_job/state/round`; `rules.py` `applies: research`; Outcomes filter
  **Research**; APP_PROMPT's kind rules; desk/CLAUDE.md's `## Research brief` format.

**Tests:** `tests/fake_kh.py` + `tests/test_window_research.py` (5: kind → brief via fake Claude's
MCP → plan → ✕ → replan → approve → detached run → done; reopen; Knowledge page; Ask; Extend
round; Quiz; a failed run → Resume). All suites pass except the known `test_2_memory`.

**Learned:** `test_2_memory`'s 218–228 MiB is the test, not the app: the test imports Gtk before
`uyanixus` sets `GDK_DISABLE`, so GL loads. With the env set first (as the launcher does) the
same test measures **52 MiB** and passes. (Not changed here: it's a one-line fix in the test.)

**Review (same day, the user's ask: check for bugs, improve the UI):**
- Fixed: switching conversation while Opus planned killed the planning and lost the job; every kh
  result now goes to the conversation that started it (`_rs_conv`, `_rs_record`, `_rs_summary_to`).
- Fixed: runs in conversations that aren't open never updated; a watcher (`kh list` every 20 s,
  only while one is running) updates their tag/Outcomes and notifies when the pack is ready.
- Fixed: a failed extension round read "approved" (polled forever, no Resume); kh now reports it
  failed. A run is never started twice; the bridge is checked before starting.
- Fixed: user text starting with "-" broke kh's arguments; cards land in the right place on reopen.
- Added: a Stop button (SIGINT to kh's own pid; kh reports "stopped", Resume carries on), each
  card's focus in the plan, a time estimate before approving, "Started 9:41 PM" while running,
  chapters with Read buttons in the result, a hint to Retry unverified, the finished log hidden.
- 7 Research window tests (+ conversation switch, watcher, bridge down, option-like text, Ask card).

## Session 63 — 2026-11-29: Settings › Updates (installed copy, tested updates, rollback, health)

**The user asked:** UYANIXUS needs maintaining as it changes; an Update inside Settings that
can't break the whole system, and is reliable. Explained the blue-green idea; they picked: a
stable copy + Update in Settings, the bridge on the copy too, full tests, a health check (no
data migrations).

**Built.**
- `app/updater.py` (no GTK): versions are `git archive`s of one commit under
  `~/.local/share/uyanixus-app/versions/`; `current` / `previous` symlinks swapped atomically;
  `install` = export + the version's own `update.json` suites (window suites under xvfb-run, one
  process each) + keep; `guard` (run from the old version, detached) waits for the app to close,
  switches, restarts the bridge if `bridge/` changed and no ask is in flight, starts the app,
  waits 25 s for its OK, else switches back and starts the old one with a notice; `setup` once
  (install, launcher, bridge link); `retest`; `prune` keeps 3 + current/previous/the bridge's.
- `app/health.py`: tool versions vs the ones the tests passed on; the bridge unit; Ollama;
  Live check (one Haiku turn through `events.Parser`); per-site bridge check.
- `uyanixus.py`: Settings › **Updates** (This version + other versions with Roll back / Switch
  to; Update with the change list, uncommitted count, progress, Cancel, View log, Restart now
  refused while Claude works; Health with Check now / Run tests / Live check / Check a site);
  the start-up OK on first map; the guard's notice on start (an undone update opens the page).
- Tests: `test_updater.py` (14), `test_health.py` (6), `test_p_updates_page`,
  `test_q_older_version_reads_newer_data`; `test_2_memory` skips under the updater.
- **Real dry run** in a sandbox app home with a throwaway repo copied from the working tree:
  every suite passed on the exported copy (1 min 52 s, so the files are self-contained once
  committed); the real guard + launcher under Xvfb (no Hyprland, sandbox DATA): a good version
  reported OK in 2.3 s; one that crashes on start was undone after 25 s and the old one restarted.

**Broke → fixed.** My `.ux-confirm` rule would have restyled the chat's confirm strips (renamed
`ux-updstrip`); a copied version folder showed its old id (the folder name wins now); Health
from the dev folder ignored the installed version's tested record.

**Review (same session, the user's ask), 9 fixes:**
1. Text could vanish: crossed formatting (`**a *b** c*`, and now `**a ==b** c==`) made overlapping
   Pango tags, and a label given broken markup shows nothing. `label()` now checks the markup
   (`safe_markup`) and falls back to the plain words. Older than this session for bold/italic.
2. Reopening Settings mid-install re-enabled Install update: a second install would have
   deleted the first's copy under it. One run at a time (`_upd_running`); the page shows progress.
3. The "Updated to …" notice raced the guard (the app took notices before the guard wrote it, so
   it appeared a day later). The app now waits until the guard has finished.
4. Closing the app mid-install left the test suites running orphaned: `_closing` aborts them.
5. A failed *first* install left the broken copy as `current` (SUPER+U would open it): now no
   `current`, and the dev copy starts again.
6. The guard could start the new app while the old one still held the D-Bus name (the start is
   then only forwarded to the dying app): it waits for the name to be free.
7. A hung new app ignoring SIGTERM: SIGKILL after 4 s.
8. Logs shown in a ``` fence broke on output containing ```: `~~~` fences.
9. Small: Health's systemctl errors, a stance titled "ChatGPT's view" now gets its dot,
   `setup` says when HEAD was installed but not switched to.
Re-checked: every suite; the real guard under Xvfb, including an app that must close first
(switched in 3.4 s).

**Not live yet:** the first install needs a commit (the user's word), then `updater.py setup`
and the keybind. See STATUS. The planned `app/uyanixus --dev` flag wasn't needed: the dev
launcher only shows the installed window while that's open (same app id), and runs the dev copy
when it's closed.

## Session 62 — 2026-11-28: model switches you can see

**The user asked:** whether the Execution log shows model switches, and how a switch during a
conversation could be shown. Found: the talk / build picks and card picks added "Model →" rows,
but live only (gone after a reopen); Claude Code's own switches (fallback at a usage limit),
helper models and the Haiku naming call showed nowhere; the chat never marked a switch. They
picked: a chat divider, a fuller log, and Claude suggesting a switch (not automatic switching).

**Built.**
- Switches are worked out from the records: every `user` record already has `claude_model` and
  `effort`; `_model_switch` compares with the lane's last message (`_lane_pick`, per lane, since
  Chat and Build have their own streams). New records add `switch_why` ("you switched", "for the
  build", "Claude's suggestion") and `reread` (the last context, what the new model rereads).
  A pick still pending (Claude busy) keeps its reason for the message that uses it.
- The chat: `_switch_line`, a centred line with separators: "Opus 5.5 · high from here · you
  switched (was Sonnet 5.5 · low) · rereads 51k tokens". The reply's card gets a "Model →" row on
  reload (live, the pick-time row is already there: `_switch_logged`).
- Each reply card's meta starts with its pick ("10:50 PM · Opus 5.5 · high · 40 s · …").
- `_check_answered` on session / text events: a reported model of another family than an alias
  pick (or another version than a full-id pick) → an amber note on the card, a row, and an amber
  divider "Sonnet 5.5 answered · Claude Code switched (you picked Opus 5.5)". Once per model per
  reply; non-`claude-` names (the test fake) are skipped. Helpers: "helpers on Haiku 4.5" in the
  card's tally. The naming call logs "Named this chat “…” · Haiku" (live).
- `suggest_model` app tool (`uyanixus_mcp.py`, allowed in `config.py`): a Switch / Keep strip
  above the composer (`sug_strip`, like the project offer); Switch → `_pick_changed` + reason
  "Claude's suggestion". Unknown models and the current pick show nothing. The strip clears on a
  new message or conversation. Rule `desk/rules/model-suggestions.md` (On, ≈222 tokens).
- CSS: the divider in `app.css`; amber (`@ux_amber`) in `appearance.EXECLOG`.

**Checked.** 189 offline tests (the tool list, allowlist, steptext wording); `test_q_model_switches`
(the real send path with a card pick, reload, alias vs id, Claude Code's switch, helpers, build
lane, the suggestion card); all `test_window*` (only `test_2_memory`, 230 MiB, as before); 97
stylesheets parse; a sandbox demo conversation rendered and read. None of the user's real
conversations has an in-page switch yet (their one switch was Sonnet in the chat → Opus in the
build, two pages).

**Review (next day, 5 fixes; each new test fails on the pre-review code).** Replayed copies of all
real conversations in a sandbox: no errors, no false "Claude Code switched".
- **A message sent mid-reply is folded into that reply** by Claude Code (the records show
  `user user turn_end(queued 0)` twice), not answered as its own turn. Its card stayed "working…"
  and the next message stamped it "no end recorded". Now a turn end with nothing queued closes
  the folded cards as "answered within Reply N"; old records (no `queued` flag) read "no end
  recorded (stopped, or answered with the next message)".
- **"⚠ 2 failed" read as a failed reply**; 13 of 19 replies in one conversation showed it, all for
  steps Claude worked around (wrong paths, a bridge timeout). Now "⚠ 2 steps failed: …", and a
  failed turn says "⚠ the reply failed: <error>".
- **The suggestion card lived on the Chat page only**: a suggestion during a build was invisible.
  It's in the composer's dock now, which moves to the Build page.
- **Model ids compared by family + version** (`_model_key`): `pretty_model` reads a dated id of a
  major-only model (claude-opus-5-20260301) as "Opus 5.20260301", a false switch. Helpers are
  compared with the model that answered (an old record with no pick flagged every helper).
- **"Ran the tests" for `grep -n pytest notes.md`**: the test pattern matched the word anywhere.
  Now only `python -m unittest|pytest` (flags allowed before `-m`) or a leading `pytest`.

## Session 61 — 2026-11-28: the Execution log in plain words, grouped by reply

**The user asked:** what the Activity panel's Execution log is for, since they opened it and
couldn't follow it. It's the record of what Claude *does* (the chat is what it *says*): one real
conversation had 347 tool rows titled "Grep", "Read", "Edit", each opening onto raw JSON. Its use:
trust (what was read, changed, run), finding where a reply broke, and the token cost per reply.
They picked "plain words + group by reply" over "plain words only", "hide it" or "leave it".

**Built.**
- `app/steptext.py` (pure, `tests/test_steptext.py`): `describe()` → a row's title in words, a
  kind and a tally key ("Read uyanixus/app/uyanixus.py, lines 40–90", "Searched for “x” in app",
  "Changed a.py  +2 −1", "Ran the tests", "Git: status", "Asked ChatGPT", "Plan step 2 → done");
  paths relative to Claude's folder, inside a build copy, `vault/…` or `~/…`, at most 3 parts.
  `detail()`: `$ command`, `- old / + new` lines, `key: value`: no JSON. `tally()`: the header's
  "read 8 files · searched 10× · changed 3 files · ran 2 commands · asked …" (files counted once).
- `StepGroup` in `uyanixus.py`: an Expander per reply (title with your first words, "Build ·" on
  the build lane; time · seconds · tokens · context at the turn's end; the tally; a red ⚠ line).
  `_open_group` on each `user` event, `_end_group` on `turn_end` (no separate "Turn done" row).
  Live: the reply in progress is open, the last finished one closes; loaded: all closed.
- A message sent while Claude works is recorded `queued: true` (Claude Code queues it and ends
  each turn separately): its card says it waits, rows stay with the reply Claude is on, and each
  `turn_end` closes the oldest open card. A reply whose end was never recorded (the app or
  Claude Code stopped) says "no end recorded" when the next message arrives.
- Rows that finish under a second drop the "0 s". Permission rows read "Allowed (auto): Bash …",
  "Denied: …", "Not asked (the turn ended): …"; the session row "Started a Claude session (model)".
- CSS: `app.css` (`.step-group`, rows as lines inside the card), `styles/glass.css` (the card; row
  titles now in the UI font, details stay monospace), red in `appearance.EXECLOG`.
- Tests: `test_p_execution_log` (counts, the ⚠ line, open/closed, queued, no end, reload);
  `test_window.py`'s step assertions now go through `log_steps()` / `log_groups()`.

**Checked.** 189 offline tests; all `test_window*` (only `test_2_memory`, as before: 218–233 MiB
on both the old and the new code, measured side by side); 97 stylesheets parse (every Appearance
combination, scoped copies, `app.css`); rendered on a sandbox copy of the 347-row conversation in
Glass and Classic and read the screenshots: 19 reply cards, the failed ChatGPT/Gemini asks in red.

**Learned.**
- A collapsed `Gtk.Expander` unparents its child: `get_ancestor()` from a row inside a closed
  card returns None (found by the reload test). The row keeps a `group` reference instead.
- `@ux_red` in `app.css` stays grey: named colours from `@define-color` don't cross CSS providers,
  and app.css is its own provider. Colour rules that need `@ux_*` go in appearance.py's sheet.
  Not fixed: `.ux-rule-problem { color: @ux_red; }` in app.css (⚙ Claude Code's rule problems) is
  probably grey for the same reason.

## Session 60 — 2026-11-28: the Activity pull tab

**The user asked:** the right sidebar (Activity: Approvals + Execution log) always seemed to be
there; they wanted a small bulging tab or arrow in the middle of the right side to pop it out or
collapse it. Until now only the header's Activity button (or Ctrl+.) did that.

**Built.**
- `_build_act_tab` / `_render_act_tab` in `uyanixus.py`: a `Gtk.Button` half-pill (16 × 64 px,
  rounded on its left), an overlay on the page column. That column ends at the panel when Activity
  is open and at the window's edge when it's closed, so the tab rides the right edge with no
  position maths. ‹ / › by state; click toggles; a `GestureDrag` opens on a pull ≥ 24 px left and
  closes on a push right (the release's click is swallowed); a smaller move is a click. A dot
  while closed when `steps_new` or an unapproved decision is waiting. Hidden off Chat/Build.
- CSS in `appearance.STRUCTURED` (top provider: surface.css's `window.ux button` would repaint it).
- `test_o_activity_tab` in `test_window.py`; `test_j_side_notes`' layout check now looks one level
  up (the page sits in the tab's overlay).

**Learned.** A layout test that walks parents (`middle.get_parent()`) breaks when a wrapper is
added; app code had no such assumption (grepped).

## Session 59 — 2026-11-28: structured replies

**The user asked:** replies read like any chat: walls of text, no structure or highlights, nothing
setting a decision apart from a side remark. They wanted it more readable and different from ChatGPT,
with no fixed idea how. Proposed: a small vocabulary Claude writes, each part drawn as its own
widget. They picked all three pieces (callouts, side-by-side stances, clickable choices), used
only when the situation calls for it, with the writing rule shipping together with the drawing.

**Built.**
- `markdown.py`: Obsidian callouts `> [!kind][-+] Title` → `("callout", kind, tone, glyph, fold,
  title, inner blocks)` (inner parsed recursively; Obsidian's own kinds mapped too, unknown = grey);
  `[!options]` → lettered choices, `[!ask]` → suggested answers; `==highlight==` (a Pango span,
  amber 30 %); `- [ ]` / `- [x]` → ☐ / ☑. `plain()` for the composer text.
- `uyanixus.py`: `md_widget(md, picks, lead)` split into `_md_block` + per-kind builders;
  back-to-back stances share one row (up to three columns, the speaker's dot); a folded callout is
  an Expander; option cards and chips are buttons only in chat bubbles (`picks`), and call the
  window's new `fill_composer` (a second pick replaces the first; your own words stay above).
  Claude's short first paragraph before ≥2 more blocks is the lead line (`md-lead`).
- `appearance.py`: `STRUCTURED` CSS in the top provider (surface.css's `window.ux button` would
  repaint the cards from app.css), `@ux_amber`, `md-lead` size in `message_css`.
- `desk/rules/structured-replies.md` (applies: always, ≈368 tokens): when to use each block.
- Tests: `StructuredReplies` in `test_core.py` (7), `test_n_structured_replies` in `test_window.py`;
  `tests/render.py` takes `RENDER_REPLY=file.md`. Checked in Dark and Light renders.

**Not done (planned, dropped):** an Appearance "Structured blocks On/Off". The rule's On/Off already
turns the structure off at the source, and a callout from another model (or a note) should never
show its raw `[!tip]` again.

**Learned.** Colour bars are inset box-shadows, not a left border (cairo: a side of its own
width costs 60–80 ms frames). `test_2_memory` still fails as before (225 MiB).

## Session 58 — 2026-11-28: the keyboard (arrow keys, like the dashboard)

**The user asked:** move around the app with the arrow keys, without the mouse, as on the dashboard.
They picked both ways out of the text box: arrows from an empty box, and Alt+arrows from anywhere.

**First, a probe** (Xvfb sandbox, real XTest keys): Tab already reached nearly every button, but the
arrows never left the text box (it always has the keyboard); in the chat they wandered between
selectable text and buttons; the header steps were click-only; the model card had no way in.

**Built.**
- `_arrow_key` in the window's capture `_key`: Alt+Left/Right go to the next open area
  (sidebar or rail · notes · the page · Activity), Alt+Up/Down between the top row, the messages and
  the text box. From an **empty** box: Left / Right / Up do the same (Down: the @ cards on a new
  conversation). In the messages: Up / Down go message to message (a long one scrolls 70% of the
  view first, so it reads through); Down past the newest returns to the box. Esc, when nothing else
  wants it, returns to the box. F2 renames the conversation (the title's double-click).
- `FocusBox` + `activatable` (the dashboard's `gui.py` pattern, copied): the header's steps.
- Model card: Enter on the chip moves the keys into it (arrows, Enter picks); Esc gives them back.
- Rings only after keyboard use: `.ux-focusable` steps, and one ring round a whole message.
- Settings › About › Keyboard shortcuts lists the new keys. `tests/test_window_keys.py` (10, real keys).

**Broke → fixed (all before the user saw it).**
1. Three helper names (`_welcome`, `_stream`, `_step_message`) already existed: mine replaced the
   start screen builder and the lane router. Renamed (`_welcome_shown`, `_shown_stream`,
   `_step_to_message`); a duplicate-method check over the class now comes back empty.
2. Esc in the model card is the popover's own (the window never sees it), and a hidden focus widget
   makes GTK hand focus to the chat's scroller: the chip takes it back on the card's `closed`.
3. Jumping up to a message was pulled back to the end by `pin_to_end`: moving off the end unpins.
4. No ring on an arrowed-to message: GTK sets focus-visible only on keys it handles itself, and
   this handler takes them first, so it sets it. The look's `border-radius: 0` on plain replies
   squared the ring (the look is a higher-priority provider): rounded in `appearance.py`.

**Learned.** GTK 4 label focus selects all its text (gtk-label-select-on-focus): clear it when
focusing a message. A non-autohide popover does take keyboard focus by `grab_focus()`.

**Review (same session, 4 fixes; each new test fails on the pre-review code).**
1. At text size 80% the newest message sits ~5 px above the view's bottom, under the 8 px "more
   below" margin: Down "scrolled" forever at the end and never reached the box. Scrolls now only
   while the view can move. `test_5b` runs at 80%.
2. Up / Down took over every focus in a message, so the option cards, answer chips and folds a
   parallel session is adding (and a code block's Copy) lost GTK's arrows. Now only the message's
   text or its header buttons step; and a message is entered at its text, not its first button.
3. Stepping UP into a reply taller than the view showed its top, skipping the rest: it now shows
   its end, and Up reads back through it.
4. Esc on a sidebar row asking (Move to trash? / Remove?) left it asking while focus went to the
   box (the list then stops refreshing until it's answered): Esc is Keep now.
Checked fine: all 64 look × mode × boxes × reply sheets (and their preview-scoped copies) parse
with the rounded-ring rule. Not changed (as before, also with the mouse): sending while scrolled up
doesn't jump to your message; the "N new ↓" toast shows instead.

## Session 57 — 2026-11-28: review of sessions 51–56

**The user asked:** review the adds and changes for bugs and errors, then finalize.

**Found → fixed (6).**
1. The preview's two providers stayed loaded with Settings closed: every restyle of the app also
   matched their ~600 rules (zoom `reload_css` 22 → 50 ms). Now built on open, emptied on close;
   `reload_css` / `_render_staged` refresh them only while open.
2. My fix for 1 skipped the preview on open (`_render_staged` ran before the dialog was visible):
   it showed the app's look, not the picks, until a click. Caught by a sandbox check; reordered.
   `test_9` now asserts the preview loads on open and empties on close.
3. A second Esc while the Apply bar asked closed but kept the picks pending: now it discards (Esc
   means cancel), as Discard does. Closes the app makes itself (a flip to Obsidian) still keep them.
4. `_ClampLayout` cached the child's minimum width from any horizontal measure, also one at a
   given height: now only the unconstrained one.
5. The wallpaper texture used the deprecated `Gdk.Texture.new_for_pixbuf` (a warning per open):
   `Gdk.MemoryTexture` as render.py does; checked against the real awww wallpaper.
6. The preview's text box was clipped by a few px: 262 px tall, tighter margins.
Also: `_stops` / `_stop` merged; app.css read fresh for the preview (no class cache);
docstrings name Outlined.

**Checked, fine.** Scoped CSS: no parse errors in all 24 style × mode × reply combinations; no nested
`@` blocks in any sheet. A pick costs ~100 ms to paint with a 60-exchange chat behind. Panel widths
are consistent at 100% everywhere they're read. No leftover names from replaced code.

**Tests.** 179 offline; window tests pass but `test_2_memory`, which is process PSS (shared pages
split with whatever else runs): 154–227 MiB on the same code today, so not a regression signal.

## Session 56 — 2026-11-28: Appearance with pictures, a live preview and Apply

**The user asked:** keep the outlined replies as an option; pictures in Settings so each option's
difference is clear; all appearance settings in the visuals; changes only on Apply.

**Built.** Reply style `outlined`; `settingviz.py` (module-level cairo pictures per option, from the
pending palette); `appearance.scope_css`; `PreviewBin` (wallpaper + 60% miniature, fixed 250 px);
`_stage` / `_apply_staged` / `_revert_staged` / Apply bar; `close_settings(ask=True)` for ✕, Esc,
outside click, Ctrl+,; the card is 980×720. `render.py` takes RENDER_STAGE.

**Broke → fixed.** The first preview (an Overlay over a Backdrop) sized itself from the content's
natural height: cut off, GTK size warnings. One widget with a fixed height that draws the
wallpaper and then the scaled child fixed both. The picked card's accent ring was hidden by
surface.css's `button { box-shadow: none }` (higher priority): the ring lives there too.

**Verified.** Renders: saved vs staged (light + outlined + full) previews while the app behind
stays dark; every picture row; search finds Reply style. 179 offline tests (`test_shots` failed
once in a full run, passed alone and twice after: timing, untouched code); window tests but the
known `test_2_memory`; a new staging test (pick → app unchanged, Revert, ask on close, Apply).

## Session 55 — 2026-11-28: the window tiles

**The user asked:** open full screen unless resized, and fix its size with several windows on a
workspace. **Changed** (machine level, `~/.config/hypr/hyprland.conf`, backup
`~/.config/hypr/backups/2026-11-28-uyanixus-tiled/`): dropped `float on`, `size 1400 860`,
`center on`. A tiled window fills an empty workspace and shares it with others. The flips still
work: the target floats, and floating windows draw above tiled ones. **Measured** (Xvfb): the
window's minimum width is ~924 px with the sidebar open, ~736 closed (the top row sets it). A
half-screen tile fits; a quarter tile (~615 px) doesn't. Making the top row narrower is
the follow-up if that matters. Docs: arch-linux `dotfiles/hypr.md`, CHANGELOG.

**Review (same day, the user's ask; backups `app/backups/2026-11-28-guide-tiling-review/`):**
- *Regression from tiling, fixed:* a shown flip was laid over the app once, so a window opening
  or closing beside the now-tiled app left Chrome/Obsidian on the old rect, covering the
  newcomer. Now `_queue_refit` (debounced 150 ms) re-lays it on the GDK surface's `layout`
  signal (size) and on Hyprland's open/close/move/float/fullscreen events (`hypr.layout_changed`),
  only if `hypr.rect(app)` changed (our own moves send events too, no loop), with
  `overlay_batch(focus=False)` so a new terminal keeps the keyboard. test_window test_3b.
- *Model guide, fixed:* the table columns were fixed px while the text zooms, so at 200% the
  cells overlapped and GTK warned ("needs at least 86"). `_FixedLayout` now scales with
  `self.zoom` and never goes below the content's minimum. The Automatic row pointed to
  "Settings › Claude Code"; the setting is under Conversations. `app_tasks()` drops malformed
  stages/rows and `check()` reports them (an unhashable effort raised before). A tie for best
  marks both.
- *Seen, not changed:* at 200% the Settings dialog is ~1580 px and overflows a 1400 px window
  even without the guide (+14 px with it). That comes from the other pages, not this change.

## Session 55 — 2026-11-28: Reply style (plain replies like ChatGPT)

**The user asked:** the box around each reply makes it hard to read; ChatGPT-style apps have none.
Asked for my view: I suggested Claude plain + guests in soft cards; the user wanted all three
options (that, all plain, boxes without outline) as a setting, and their own messages nudged right.

**Built.** `appearance.replies` (clean / plain / boxes, default clean) → `appearance.reply_css`: plain
replies lose fill, outline, rim and padding (2 px, margin-top 6 px; a failed one gets a dashed red
rule); cards have no outline and half the fill; your bubble no outline, radius 18 px,
`margin-right: -20px`. `render.py` takes RENDER_REPLIES.

**Verified.** Renders: dark Glass over a wallpaper in all three, Light and Classic in Clean; code
blocks and tables keep their frames; your bubble ends 20 px past the text box. 171 offline tests;
window tests but the known `test_2_memory`.

## Session 54 — 2026-11-28: text box fixed, replies centred, soft edges

**The user asked:** the text box shouldn't change with the width toggle; text looked cut where it
scrolls (top row, above the box); Claude's box sat left of the text box: centre it, keep yours right.

**Built.** `read_clamp(fixed=True)` (dock, Offline composer); no `margin_end(40)` on model bubbles;
`FadeBin` (alpha-masked top/bottom strips via `Gtk.Snapshot.push_mask`) around the chat, Build and
Offline scrollers. Prototyped the mask under Xvfb + cairo first.

**Verified.** Probe: centred, a long Claude bubble and the capsule both span x 442–1210; Full width,
replies 74–1578 and the capsule still 442–1210. Screenshot of a mid-scroll chat: both edges fade.
Scrolling 16 ms/frame. 170 offline tests; window tests but the known `test_2_memory`.

## Session 53b — 2026-11-28: Model guide by app task, benchmarks side by side

**The user asked:** a model guide based on how they use UYANIXUS, saying which model to use for
which task, for Claude Code only, as an organised table. Also: the benchmarks were "a bunch of
lists" (one small grid per model card), so arrange them. Chose guidance only: no "your use"
column (only 3 conversations and 2 builds are recorded, too few to measure).

**Built** (backups `app/backups/2026-11-28-app-task-table/`)
- `modelguide.json` › `app_tasks`: 15 rows in 5 stages (Discuss, Plan, Build, Systems and
  projects, Automatic): task · model · effort · move up when, a grey "why" under each, then the
  escalation ladder (Haiku Low → … → Fable). Every claim is taken from figures already in the
  file. The old "Which model for…" list keeps only its @-model and offline rows ("Other models:
  when to leave Claude").
- `modelguide.py`: `app_tasks`, `model_name`, `fact`, `bench_table` (rows of published figures;
  a column's best is ranked only among the same test variant, so an "offline subset" score isn't
  put against "partial" ones; "at XHigh" counts as an effort, not a variant). `check()` refuses an
  app-task row on an older or non-Claude model, or an unknown effort.
- The page: Claude in UYANIXUS → Benchmarks (one Claude table with price, older versions and
  @ChatGPT Luna dimmed, best in accent colour; a separate offline table) → Effort → Other models
  → cards (no figure grid now) → Sources.

**Learned:** table columns in GTK4 boxes. `width_request` plus a wrapped label's
`max_width_chars` didn't hold: a long header label ("Humanity's Last Exam (with tools)") still
widened its cell. A `Gtk.BoxLayout` subclass (`_FixedLayout`) that reports an exact width does.
The best-figure colour had to go in `styles/surface.css`, whose `window.ux label { color:
inherit }` outranks app.css. `tests/render.py`'s RENDER_SCROLL now waits 600 ms (at 200 ms a long
page wasn't laid out yet, so the scroll clamped to 0).

**Tests:** test_guide 9 (app tasks, check() reports, bench_table ranking); test_window_instructions
checks the order, the highlight and that header and row cells are the same widths. Offline 165 OK.
test_window: `test_2_memory` (known) and `test_c_redesign` fail. The second fails on another
session's uncommitted move of the usage ring under the composer, not on this change.

## Session 53 — 2026-11-28: UI zoom, a size display, controls under the box

**The user asked:** zoom grows text only (cramped in its controls); a delay while resizing; show the
size while resizing; the width toggle and the usage ring (with its reset) under the text box.

**Built.** `zoom.scale_css` (fonts + padding/margin/min sizes/radii/icon sizes; borders and shadows
kept), `base_css` adds a bare `image` icon size. The ring, the start screen's composer, the reading
column (its padding too) and the side panels (`PanelBox.scale`; widths stored at 100%, drags divided
by the zoom) follow the zoom. `set_zoom` debounces (180 ms), `_show_size` shows "Text N% · messages
N px" (also on Message text). `_ClampLayout` caches the child's minimum width. Under the box:
`width_btn` (Lucide fold/unfold-horizontal) and the ring with `usage_label()` ("37% · resets 4:20 PM").

**Found.** The old "Text 110%" went to `self.status`, unparented since 2026-11-24: no size feedback
at all. The ring was built after the first CSS load, so it ignored a saved zoom.

**Measured** (sandbox, 60 exchanges, Xvfb): ~0.6–0.7 s from restyle to paint, GTK laying every
message out again; 5 notches now give 1 restyle (was one per 60 ms). Shorter needs laying out only
visible messages: not done.

**Verified.** Renders at 100% / 130% (controls grow; the column stays centred in the chat area),
the OSD captured mid-burst, the ring row; 170 offline tests; window tests but the known `test_2_memory`
(`test_c_redesign` updated for the ring's new place and the width toggle).

## Session 52 — 2026-11-28: easier-to-read replies

**The user asked:** a setting for see-through vs solid reply boxes (hard to see under Glass);
Notesnook-style editor margins (messages centred like a regular AI app); a ChatGPT-size text.

**Built.** Three Settings › Appearance rows (`appsettings.py`): Message boxes (`solid` default:
`appearance.solid_css`, opaque hex fills after the glass template), Text width (`centred` default:
`_ClampLayout` / `read_clamp` around the chat, its dock, the Build chat and the Offline page's thread +
composer; `READ_W` 768 px at 16 px, scaled by text size × zoom), Message text (14/16/18, `appearance.
message_css`; reading labels carry `md-p`, headings ×1.35/1.2/1.08, code −2 px, the text box and its
placeholder too). `render.py` takes RENDER_BUBBLES / RENDER_WIDTH / RENDER_TEXT.

**Broke → fixed.** `localpage.py` used `win` (not in scope) → `self.win`; the render hung on the
exception (GApplication kept running) — use `timeout` on Xvfb renders.

**Verified.** Xvfb renders (solid vs see-through over a wallpaper, centred vs full, 14/16/18, the
Offline page, Settings); a live toggle script: the five columns go 812 → 0 → 908 px. 162 offline
tests + window tests pass but the known `test_2_memory`.

## Session 51 — 2026-11-28: sidebar button beside the notes button

**The user asked:** put the sidebar's button at the right, near the notes button, so both are easy to reach.

**Built.** The sidebar title row is now `UYANIXUS …… [⟨]` (was `[⟨] UYANIXUS`), so the close button
sits at the sidebar's right edge, next to the notes button (top row or notes head). The rail is unchanged
(its open button was already beside notes). DECISIONS' "A toggle never moves" updated. Rendered under
Xvfb (notes closed and open); offline + window tests pass but the known `test_2_memory`.

## Session 50 — 2026-11-27: whole-app review, 11 fixes

**The user asked:** fix the five bugs found in session 49's review (in code other sessions wrote),
then review the entire app for bugs and finalize it.

**Review.** A `code-review` agent read all of `app/` (not just the diff); every finding was checked
against the code before fixing. A static pass (undefined names, `self.x` read but never set) found
nothing.

**Fixed**
- **Offline page:** while Ollama was down, a full refresh every 10 s wiped an open delete
  question and brought back a dismissed notice. Now a tick only probes (`_probe`) and rebuilds
  once the state changes.
- **Closing with a note that won't save** (vault read-only…): the window stays open once, goes
  back to the chat with the Notes panel open and says why; a second close quits. The cleanup
  steps (release flips, session, direct, offline) each run even if one fails. `save_all` tries
  both notes.
- **A note write error anywhere else** (autosave, switching conversation, closing the panel) no
  longer raises out half-way: it says "Couldn't save" and keeps the text unsaved; if the note is
  about to be replaced, its text goes to `DATA/notes-unsaved/` first.
- **Chat-note frontmatter** added in Obsidian (tags, aliases) is kept; only `conversation:` is
  set (`sidenotes.chat_front`, `chat_text(…, front)`).
- **"To notes" after an Obsidian edit** appended into an orphan copy in `chats/`. It now reloads
  the note first; the open note also reloads when the window becomes active. A chat note's
  conflict copy goes among the pages ("<title> (UYANIXUS …)"), where the list shows it.
- **Notes page rename / delete** now runs the conversation-list refresh that waited for it.
- **Titles with auto-naming off** are cut at a whole word, as Settings says.
- **Settings stores only what the user picked** (`_picks_only`), so a default left alone follows
  `config.py`; older files drop their unpicked defaults on the next change.
- **Build prompt** said "nothing asks" even with Build asks permission = Yes; the sentence now
  follows the setting (`config.BUILD_APPROVAL`).
- **Rail pop-outs and the Systems + popover** are unparented on destroy (GTK's "still has
  children" warnings on close).
- **Settings › View… over a note** you were reading: Back now returns to that note, not the chat.

**Tests:** new cases in test_settings, test_local, test_core, test_sidenotes, test_window (To
notes after an Obsidian edit), test_window_local (no rebuild while down), test_window_instructions
(close with an unsaveable note, rescue copy, notes-row refresh, Settings › View return). Backups:
`app/backups/2026-11-27-full-review/`.

## Session 49 — 2026-11-27: outline icons, an untinted sidebar, Claude's composer, the "ghost text" bug

**The user asked:** the icons looked old; the sidebar should have no colour of its own; the
composer like Claude's (+ left, ring and a grey arrow Send right; Project ▾ and model · effort
under the box; no "Manual"); and text showed "shadow copies" after resizing (stays after).

**Icons.** The system theme is Papirus-Dark (filled symbolic glyphs). The app now ships Lucide
outline icons (ISC, `app/icons/lucide/` + `LICENSE`, 32 SVGs from lucide-static 1.82.0, checked
for scripts/links). GTK 4.22 recolours *symbolic* SVGs by filling every shape (outlines became
blobs; GTK's `gpa:` stroke attributes didn't help either, tested under Xvfb), so `icons.py`
writes plain copies stroked in the mode's text colour to `~/.cache/uyanixus/icons/<hex>/` and
points the icon theme there on every `reload_css`. Widgets ask for `ux-<name>`. The Offline
models page and project icons are untouched.

**Sidebar and rail:** no `ux-panel` tint; the grip's line (sidebar) and an inset 1 px shadow
(rail) are the edges. Notes and Activity keep their tint (the user's choice).

**Composer:** always two rows (the session-37 pill went): text, then `+` · · · ring · Send. Send is
a 32 px grey round button with `ux-arrow-up` (`ux-square` as Stop; `.empty` dims it; state in
`send_btn.mode`). Under the box, `comp_under`: `proj_pick` (Projects + Systems with ✓, "No
project"/"No system"; uses `move_to_group` / `set_system`) and the model chip as plain text
("Opus 5.5  High", effort muted). The start screen's "In … ✕" line went (the picker does it).
The rules are in app.css, glass.css *and* surface.css (surface's button rule outranks app.css).

**Ghost text:** reproduced live with a sandboxed instance (own data dir and app id, floating,
resized by `hyprctl resizewindowpixel`, captured with grim; then closed). Not a redraw bug: the
"copies" were the terminals *behind* the window, through Glass's 52 % background and Hyprland's
light blur (size 8, 1 pass); a resize moves the app over different text, and the sidebar's lost
tint made it worse. `appearance.TOTAL` went window 0.52/0.72 → 0.80/0.86 (dark/light), the other
layers with it (each must stay above the window). Measured on the same patches: the background's
variation fell from sd 6–7 to ~3. Classic is fully opaque if any trace still bothers.

**Tests:** test_window (two-row composer, Send/Stop modes and icons, the Project picker, the model
label), new `tests/test_gtk_icons.py` (every used icon ships, copies stroked in the colour, a bad
colour refused). The hover test (session 45) needs `-s "-screen 0 1920x1080x24"`; it passes.
All pass except the pre-existing `test_2_memory`.

**Review (same day, /code-review + by hand).** Fixed in this session's code: a double-click on the
top row's title (rename) or a quick second click on a stepper step also maximized the window
(the WindowHandle got it too): both gestures claim now. `started()` counts a start only once
something was said (a bubble or a session), so an app notice on an empty start screen no longer
shows the steps/Activity; `_render_started` runs after the bubble is added. A reported focus loss
after the first message didn't reproduce (GTK 4.22 keeps the TextView as the window's focus
while it's re-parented); a guard stays anyway. The rail's Recent test no longer depends on
earlier tests. Found in other sessions' code, reported, not changed: the Offline page refreshes
every 10 s while Ollama is down (wipes a pending delete prompt); `_closing` doesn't guard
`notes.save_all()` (an OSError skips `release_all`); renaming/deleting a notes page drops a
deferred sidebar refresh; `title_from` cuts mid-word though Settings says "at a whole word";
`config._setting` ignores a stored value equal to the registry default (fine while they match).

## Session 48 — 2026-11-27: the icon rail, a fixed notes toggle, Recents on the start screen

**The user asked:** ChatGPT's collapsed sidebar (icons you can act from without opening it); the
sidebar and notes toggles stopped jumping (the top row's sidebar toggle came and went, shifting
the notes button); Claude's "Recent artifacts" row on the start screen, as recent conversations.
Chose: keep the @ cards (Recents below them); rail icons open small pop-outs.

**Changed**
- **The rail** (`_build_rail`): a 52 px strip shown exactly while the sidebar is closed (not on
  own pages): expand · New · Search · Recent · Projects · Outcomes · Offline models · Note graph,
  the account avatar at the bottom (`_account_menu`, now a shared builder). Search, Recent and
  Projects open pop-outs beside it (`_rail_pop`): search as you type (titles and side notes,
  `_search_convs`), the 10 latest, projects/systems → their conversations + "New in …". Ctrl+K
  with the sidebar closed opens the rail's search. Its top is a WindowHandle.
- **Fixed spots:** the sidebar's collapse button moved to the left of "UYANIXUS", on the exact
  spot of the rail's expand button (probed: both 11, 6). `side_btn` left the top row (off-screen
  mirror for set_panel). The notes button is the top row's first item while notes are closed;
  open, it hides and the notes head (now 44 px) has its own button on the same spot (probed: both
  x 60). One 30 px size for these icon buttons.
- **Recents** (`_welcome_recents`, `_recent_card`): under the @ cards, 3 cards (title, kind,
  project icon, the note's conclusion when there is one, state tag, `ago()` time), never the
  conversation being started; "Recent in X" on a "+ New in X" start screen; "View all" opens the
  sidebar there. One or two cards keep a third of the width.
- The crumb's trailing "/" hides while the title does.

**Tests:** test_window (rail replaces/returns with the sidebar and takes its 52 px, Recents
contents/click/View all, rail search + recent pop-outs, the @ cards stay), test_window_
instructions (rail and notes toggles). Two older tests hid the sidebar's search entry, which is
permanent now; those lines went. All pass except the pre-existing `test_2_memory`.

## Session 47 — 2026-11-27: seamless top, full-height ChatGPT-style sidebar

**The user asked:** the header's line looked old; the steps, Finalize and Activity showed before
the conversation had started; "New conversation" in the corner was noise; move the app's name
into a ChatGPT-like sidebar (name, a search capsule, New chat) and make the sidebar look modern.
Chose: full-height sidebar, the title shown once started, Browser/Obsidian kept as bare icons.

**Changed**
- **No window header** (`set_titlebar` not called, as the dashboard and control panel). The
  chat column has `self.topbar`, a 44 px `Gtk.CenterBox` with no fill or line: left the sidebar
  toggle (only while the sidebar is closed), notes, the crumb; centre `stage_pill` (moved out of
  the chat overlay; `ux-has-steps` padding gone); right `hdr_right`.
- **`_render_started()`** (replaces `_render_steps_float`): until the first message only the bare
  Browser/Obsidian icons show; a kind click no longer shows the steps (reverses session 40).
  Once started: steps, title, the action and Activity, and `hdr_right` becomes one floating
  capsule (`ux-floatpill`).
- **Sidebar:** "UYANIXUS" + a collapse button on top (aligned with the top row, both 44 px), an
  always-visible search capsule (Ctrl+K focuses), New conversation, All conversations,
  Outcomes; "Projects" / "Systems" / "Today" in sentence case with "+" on hover. Rows are one
  line, regular weight: projects a plain coloured icon (no tile), systems a 20 px round letter and
  "N changes" only when there are some, conversations the title + state tag (time in the
  tooltip).
- The settings dialog now covers the whole window, so its header-dimming hack went; the flip
  offset is the top row's height.

**Tests:** test_window (no titlebar, topbar contents, hidden-until-started incl. after a kind
click, the floating capsule, notes panel order, flip offset), test_window_instructions (the
sidebar toggle follows the sidebar). All pass except the pre-existing `test_2_memory`.
**Check live:** no title bar appears under Hyprland (Xvfb can't show it) and a flip keeps the top
strip clickable.

**Bug fix (same day, the user's report: "cannot be maximized or minimized"):** the HeaderBar was
the only way to maximize / restore the floating window (GTK's double-click on a titlebar;
Hyprland has no bind for it here) and to drag it. The top row and the sidebar's title row are
now wrapped in `Gtk.WindowHandle`, which gives their empty space the same titlebar behaviour.
Test: test_window checks both handles. Backup: `app/backups/2026-11-27-window-handle/`.

## Session 46 — 2026-11-27: Settings › Model guide

**The user asked:** each model's specialty, weaknesses and benchmarks in Settings, organised, so
they know when to switch. Chose: all three kinds (Claude, @-models, offline) and a few sourced
numbers per model.

**Researched (2026-11-27), never from memory:** Anthropic's launch posts for Opus 5.5, Sonnet
5.5, Haiku 5.5 and Fable 5.2, the models overview (prices, context, default effort), the
Qwen2.5-Coder report (Table 16) and the Phi-4-mini card. The four tests Anthropic reports for most
of its models were kept: Terminal-Bench 4.0, Humanity's Last Exam (with tools), OSWorld 2.1,
GDPval-AA. Each figure comes from the model's own launch post where possible. ChatGPT/Gemini/Grok
versions depend on the web plan: only GPT-6 Luna (ChatGPT Free) has figures, from Anthropic's
Haiku 5.5 table; Gemini and Grok show "—". Found along the way: Anthropic's own pages disagree
on some Opus 5.5 rows across posts (e.g. OSWorld 81.8% partial vs 87.2% offline set), so each card
cites its post and notes the variant.

**Built:** `app/modelguide.json` (the content: tasks, efforts, models, sources) and
`modelguide.py` (load, check, specialty). The page: "Which model for…" table → effort levels →
cards (Claude current four; older versions as one compact block; @-models with the version
caveat; offline) → sources with read dates. The composer picker's rows and effort levels show the
guide's line as a tooltip (effort rows keep it through `_render_pick`).

**Tests:** `tests/test_guide.py` (offline: every picker/@/offline model has an entry, every
figure a source, broken files reported); test_window_instructions test_3 checks the page, search
and tooltips. `render.py` got `RENDER_SCROLL`. Classic's monospace font widened the dialog past
920 px (long unwrapped source titles and benchmark notes); those labels wrap now.

## Session 45 — 2026-11-27: the model card opens on hover

**The user asked** for Claude's model picker to open on hover, for quick switching, with a design
made for hovering. They picked two columns (MODEL | EFFORT), with the older models behind
"Older models ›".

**Changed** (backups `app/backups/2026-11-27-hover-model-picker/`)
- The composer chip is a plain button plus a card (`_build_model_picker`). The card opens on hover
  after 150 ms (a pass-over doesn't open it), or on a click or Enter. It closes 300 ms after the
  pointer has left both the chip and the card (`_pick_hover`, one timer).
  It's `autohide=False` like the @ list, so there's no grab and typing goes on. Esc closes it,
  and it doesn't open for an @message.
- The card is parented to a holder box, not the button, so a click inside it isn't the chip's click.
  `halign=START` pins its left edge, so when "Older models ›" slides out (a SLIDE_RIGHT revealer,
  which keeps the card's height) it grows to the right and nothing under the pointer moves.
- One click picks a model or effort (`pick_model` / `pick_effort` → `_pick_changed(pick)`), and the
  card stays open for the other pick. The current row gets `ux-current` (the look's tint) and a ✓.
  Effort levels the model doesn't take are insensitive, with a tooltip. The two `Gtk.DropDown`s
  are gone.

**Tests**: `test_m_hover_model_picker` (new): pass-over, hover-open, chip→card, leave-close,
picks, Older, greyed levels, @message, Esc. The pick tests now use `pick_model` / `pick_effort`.
Window 23/24 on a 1920×1080 Xvfb screen (`test_2_memory` was already failing), local 7,
outcomes 2, instructions 4, offline 159 OK. Screenshots: Glass and Classic, dark and light.
The live data md5 was unchanged.

**Review (same session), with a real pointer** (XTest via ctypes under Xvfb):
- **Fixed: a click on a row took the keyboard from the text box.** After picking a model, typing
  went nowhere. The chip, rows and "Older models" now have `focus_on_click=False`.
- **Fixed: a click on the chip closed a card that hover had just opened.** Hover opens it at about
  the moment you'd click. `_pick_clicked()` now only closes a card that a click opened, and moving
  away still closes any card.
- **Fixed:** an effort level the model can't take counted as a change, adding a Step and closing
  the idle session. `_pick_changed` now compares after applying the model's effort rule.
  The card's hover timer is also cancelled when the window closes.
- Checked with no change needed: Esc with the pointer in the card (GTK sends the leave, so nothing
  sticks); dragging the chat scrollbar still works and releases the session-43 pin; the wheel
  releases it going up and keeps it going down.
- `test_m` asserts the first three fixes. Window 23/24 (`test_2_memory` was already failing),
  local 7, outcomes 2, instructions 4, offline 165 OK.

**Learned:** `xvfb-run`'s default screen is **640×480**. A popover that lands off-screen is unmapped
by X right away (`closed`, with no code of ours involved). `test_m` skips on a small screen, and the
window test's docstring now runs with `-s "-screen 0 1920x1080x24"`. In Xvfb (no compositor), a
Glass popover shows a black box around its rounded card. Hyprland doesn't.

## Session 44 — 2026-11-27: Settings as a dialog, opened from an account menu

**The user asked:** Settings like the Claude app: a menu from the sidebar's foot, and a contained
dialog (not the whole window) with a structured list of categories. They didn't know yet what it
should hold; Note graph and Offline models stay as they are.

**Changed**
- The sidebar foot: Offline models, Note graph, then an **account row** (initial + first name from
  `GLib.get_real_name()`, the bridge as a dot on the avatar). Its menu: Settings (Ctrl+,), Usage,
  Keyboard shortcuts, Full guide, and the bridge line (`bridge_lbl` moved there).
- **Settings is a layer over the window** (`set_layer`: a dimmed backdrop, click closes; the
  card ≤ 920 × 640, 40 px clear, `_CapLayout`). The header is outside the layer, so it's dimmed and
  untargetable while open. Not a `middle` page any more.
- Nine categories, everything from the old page re-homed: Appearance · Conversations |
  Instructions · Your rules · Systems & projects · Permissions · Usage | Offline models · About.
  New content is only what existed elsewhere: Usage repeats the ring's meters, About has the
  bridge status, the keys and where data lives.
- Search filters every category's rows as you type ("Category › Setting"); a result opens its
  category, scrolls to the row and lights it.
- View from Settings closes the dialog and opens the note page; its Back reopens the dialog on
  the same category. Obsidian ↗ closes it first.
- **Ctrl+. now toggles Activity.** Its tooltip and the start screen advertised it, but no key
  handler bound it (found while listing the shortcuts).

**Tests:** test_window_instructions test_3 rewritten (dialog over the app, Ctrl+, / Esc, account
menu, search, View → Back, Ctrl+.); test_1/test_4 read `rules_box` / `scoped_box`. All window
modules pass except the pre-existing `test_2_memory`; offline 139 OK. `render.py`:
`RENDER_PAGE=settings` + `RENDER_SETTINGS=<category>` / `RENDER_SEARCH=`, `RENDER_ROW=account`.

## Session 43 — 2026-11-27: a conversation opens at its newest message

**The user reported** that selecting a conversation showed its oldest message (the top), not the newest.

**Found.** `open()` called `scroll_to_end()`, which follows the chat's height changes on a timer:
it gave up 0.5 s after the last change, and always after 3 s. If GTK's first layout of the chat came
later than that, the view stayed at 0. Under Xvfb it never did: all three real conversations
(sandbox copy), opened from the list, Settings, Outcomes, the graph and a hidden window, landed at the end.
So the failure is the timing on the real Wayland display, not a wrong code path.

**Changed** (backups `app/backups/2026-11-27-open-at-end/`)
- `pin_to_end(scroll)` (`uyanixus.py`, beside `scroll_to_end`): the scroller stays pinned to the
  bottom however late the layout comes, and is released only by your own input. That means
  wheel/touchpad up, a press on the scrollbar, or PageUp/Home/Up, never a timer. Every `open()` pins
  again. It sets the value from idle and `queue_allocate()`s the viewport, as session 29 learned.
- `open()` pins the chat and the Build stream. The Offline page (`localpage.py`) does the same when
  a chat opens. Streaming follow, the "N new" toast and Steps keep `scroll_to_end()`.

**Tests**: `test_l_open_at_newest` (new) grows the chat 3.2 s after opening (past the old cap), checks
that a scroll-up unpins, and checks that the next open pins again. It fails on the old helper and passes
now. Window 22/23 (`test_2_memory` was already failing), window_local 7, outcomes 2, instructions 4,
offline 159 OK. The live data md5 was unchanged.

**Learned:** a test asserting "upper > N" must wait for the growth it caused. The first version
passed on the old code because the chat was already longer than N.

## Session 42 — 2026-11-27: no header ⋯, no "No system ▾" chip; where a conversation lives

**The user asked:** the header's ⋯ (New conversation, Plan & build) duplicated the sidebar; the
"No system ▾ / New conversation" chip looked messy and was buggy: after clicking a project it was
hard to get back to a normal conversation. They want a clear difference between a normal
conversation, one in a project, and one about a system.

**Found**
- The chip knew only Systems: inside a Project it still said "No system".
- The sidebar filters (`group_filter`, `proj_filter`) were sticky and `open(None)` inherited them,
  so every New conversation after clicking a project landed in it; the way out was "All
  conversations". Accepting Claude's add-a-system offer also switched the sidebar into it.

**Changed**
- Header ⋯ removed. New conversation: the sidebar and Ctrl+N. The kind switch: `kind_btn`, a
  "⇄ Plan & build" / "⇄ Discussion" button at the end of the floating stepper pill (hidden once
  it can't switch). Offline models and Note graph: the sidebar's foot, above Settings. Save note:
  the header action after a conclusion (the mid-discussion menu entry is gone; `save_btn` too).
- The crumb shows only real context, as plain buttons: `[icon] Project / ◈ System / Title`; a
  normal conversation shows its title alone. A part's click shows that list (`_render_crumb`,
  called from `refresh_list`). `proj_chip`, its popover and `_fill_chip_popover` are gone.
- `new_conversation()` (sidebar New, Ctrl+N): always a normal one, and the sidebar back to All.
  `open(None, project=, group=)` takes the context explicitly and never reads the filters.
- A project's or system's list starts with "+ New in <name>" (`new_in_row`).
- The start screen says "In ▣ Learning Rust ✕" when the new conversation has a context; ✕
  (`make_normal`) makes it a normal one before its first message.
- The row ⋯ got "System…" (systems + No system) beside "Move to project…" (`set_system`).
- `add_project(show=False)` from Claude's offer: the sidebar stays put.

**Tests:** test_window updated (crumb, New-in row, ✕, System… page, no MenuButton in the
titlebar, pill switch); tests g and h start with `new_conversation()` because an earlier test's
filter no longer leaks into `open(None)`. All window modules pass except the pre-existing
`test_2_memory`; offline suite OK. `render.py` got `RENDER_PAGE=newin`.

## Session 41 — 2026-11-27: start screen spacing pass

**The user asked:** Discussion | Plan & build looked cramped and unarranged; review the other
visuals too.

**Found (render probe)**
- The kind toggle was two bordered `mini` buttons in a `linked` box. The Look doesn't draw
  `linked`, so they touched.
- Title → toggle was 10 px, while every other gap was 24.
- The two hint lines sat 10 px apart, reading as separate paragraphs.
- The @-cards (560 px) didn't line up with the 720 px composer.
- The pill's inset was 9 / 7 px.
- The usage ring had its own bordered capsule, reading as an empty button beside Send.

**Fixed**
- `_welcome`:
  - the toggle is a `ux-seg` segment, homogeneous, with no `mini` class;
  - the title gets `margin_bottom=8`;
  - the hints are one 2 px block;
  - the cards are homogeneous and fill the composer's width.
- CSS:
  - `.ux-pill` padding is 7 px all round;
  - `.ux-capsule .ux-gauge` has no border;
  - `.ux-kindseg` buttons are roomier (30 px tall, like the composer's controls).
- `styles/surface.css`: a segment's halves drop the Look's button border and fill. The classic
  style drew a pill inside the pill. This fixes the Settings segments too.

**Tests:** `test_c_redesign` checks the segment. Window modules OK and offline 139 OK
(`test_2_memory` is pre-existing).

**Learned:** `surface.css` is in the look provider (USER+1), so it beats `app.css` (USER). A
reset for the Look's general `window.ux button` rule must go there.

## Session 40 — 2026-11-27: app title in the header, the stage steps float over the chat

**The user asked:** the Discuss · Plan · Build · Done steps showed in the header before a kind
was picked. They wanted "UYANIXUS" in the header's centre, and the steps floating in the
conversation area under it, shown once a kind is clicked or after the first message.

**Built** (`app/uyanixus.py`, `app.css`)
- `hdr_centre` holds the `ux-apptitle` label. `_sync_chrome` hides it on pages of their own, as
  before.
- `stage_pill` is an overlay on `chat_ov`: top centre, 10 px down, with a solid back in classic.
  It is built and clicked exactly as before (`_stage_clicked`), so it shows on the Chat page only.
  The Build page keeps its own head.
- `_render_steps_float()`: hidden on an untouched start screen. A kind button's `clicked`
  (`_kind_clicked`, even on the kind already picked) or the first message (`_add_chat`) shows it.
  `open()` resets `_kind_picked`. `ux-has-steps` gives the chat 54 px of top padding so the first
  message clears the pill.

**Tests:** `test_c_redesign`: the title, the pill hidden → clicked → shown, a new conversation
hides it, the first message shows it. Window modules OK and offline 139 OK; `test_2_memory` is
the known pre-existing failure.

## Session 39 — 2026-11-27: every Claude model in the picker

**The user asked** for all the Claude models they can use; the picker had four aliases only.

**Checked** each model with one tiny `claude -p` call (no tools, no settings, no saved session):
Opus 5.5 / 5 / 4.8 / 4.7 / 4.6, Sonnet 5.5 / 5 / 4.6 and Haiku 5.5 / 4.5 answer; Fable 5.2 / 5.1 / 5
stop with "requires usage credits". Mythos is for verified organisations only, not tried.

**Built** (`app/config.py`, `uyanixus.py`)
- `CLAUDE_MODELS`: the aliases first (saved picks, `DEFAULT_PICK`, `BUILD_MODEL` unchanged), then
  the older models by full id. Fable 5.2 kept, labelled "· usage credits"; Fable 5.1 / 5 left out.
- `MODEL_EFFORTS` + `efforts(model)`: Opus / Sonnet 4.6 have no xhigh, Haiku 4.5 no level at all.
  `claude_argv` drops an `--effort` the model doesn't take; the picker and `_valid_pick` set it to
  default and say so.
- `_render_model`: the live-model check compares labels; `"claude-opus-5" in "claude-opus-5-5"`
  had made a substring test wrong.
- Tests: `test_core.test_all_models`, `test_window.test_4b_older_models`; `fake_claude.py` reports
  a full id as is. 145 offline pass; Xvfb all pass but `test_2_memory` (231 MiB; failing since before 38).

## Session 38 — 2026-11-27: generated conversation titles

**The user noticed** new conversations get no real title: `_first_message()` cut the first message
at 60 characters ("hey claude, I still not satisfied with the current arrangeme"). They picked
**Claude Haiku, once**, over the local Ollama model or a smarter cut.

**Built** (`app/titler.py` new; `uyanixus.py`, `store.py`, `config.py`, `appsettings.py`)
- The first message gives a placeholder at once (`localchat.title_from`: first line, whole words, "…"),
  with `meta["title_auto"] = True`.
- On the first good `turn_end` in the chat lane, `_auto_title()` runs one `claude -p --model haiku`
  (no tools, no MCP, no setting sources, `--no-session-persistence`, cwd DATA) on the first message +
  the reply's first 1000 chars; `title_auto` → `"pending"`, so it is asked once only.
- `_auto_title_done()` finds the conversation by id (you may have switched), applies the title only
  while `title_auto` is still set, then updates the crumb, the session name and the list.
- `Conversation.rename()` sets `title_auto False`: yours always wins.
- ⚙ Claude Code › **Name new conversations** (On/Off, `config.auto_title()`).
- Tests: `tests/test_titler.py` (clean, prompt, argv, async run, timeout, rename) and
  `test_window.test_k_auto_title` (placeholder, one call, rename wins, switch away, Off).
  Window tests use `uyanixus.TITLE_ARGV` (a failing fake by default: never the real Haiku).

**Checked**: one real Haiku call: 2.3 s, "Cramped sidebar and notes layout". 144 offline tests
pass; Xvfb: all window tests pass except `test_2_memory` (218 MiB, limit 140), which fails the
same way on the code before this session (227 MiB).

## Session 37 — 2026-11-27: the composer as a pill, floating on the start screen

**The user asked** for three things: the usage ring beside Send; a smaller empty text box; and a
ChatGPT-style start screen where the text box floats in the middle. Every existing widget stays.
They picked the one-row pill.

**Built** (`app/uyanixus.py`, `app.css`, `styles/glass.css`)
- The **pill**: `[model · attach | text | ring · Send]` in one row while the text fits a line.
  Two rows once it has a newline or wraps (`_input_idle` → `_comp_layout`). Back to the pill only
  when the box is empty, decided in the idle: a replace-all empties the buffer for an instant.
- A **placeholder** over the empty text (`PLACEHOLDER_CHAT` / `PLACEHOLDER_BUILD`).
- The **usage ring** moved from the header into `comp_right`, before Send. Its code is unchanged.
- **Floating start screen**: `_welcome()` has a `slot` (between the hints and the @-cards).
  `_place_dock()` puts the dock there while the welcome is shown (`floating` class) and moves it to
  the bottom on the first message (`_add_chat`) and in `open()`. `_WideLayout` asks for 720 px but
  can shrink, so the window's minimum doesn't grow.
- `tests/render.py`: `RENDER_PAGE=new` (the start screen).

**Broke → fixed**
- The empty box was 108 px (input 46 px for an 18 px line). Probed: the AUTOMATIC vertical
  scrollbar's minimum height. Now EXTERNAL, switched to AUTOMATIC only past 180 px of text.
- With EXTERNAL the box's minimum is 0, so a window short on height squeezed it to 8 px. Fixed
  with `_input_min()`: one line from the font (re-measured after each CSS reload, so it follows
  the text size).
- Result: the empty capsule is 46 px (49 px at 150 %).

**Tests:** `test_c_redesign` checks floating → docked → floating, the pill ↔ two rows (no
flip-flop), the ring's place, and the input height. Results: offline 138 OK; window modules OK.
`test_2_memory` fails at 220 MiB both with and without this change (pre-existing).

**Learned:** a ScrolledWindow's scrollbar sets its minimum height even when it's hidden. Use
EXTERNAL plus a font-based min-content-height for a one-line box.

## Session 36 — 2026-11-26: project & system instructions (standing, as notes)

**The user asked** for ChatGPT/Claude-style project instructions for Claude Code. They already
existed (session 32: a box in the project editor), but as a one-time chat note. The user picked:
notes in Obsidian, standing instructions, build steps too, and systems as well.

**Built**
- `rules.scoped_prompt` / `read_body` / `write_body` / `free_name`.
- `config.claude_argv(scoped=)`, `instructions_sig(…, scoped)`, `PROJECT_INSTR` / `SYSTEM_INSTR`
  (env overrides for tests).
- `session.scoped`.
- `groups.py`: the `file` field, the file API, `_migrate()`; removed `context_block` /
  `instructions_tag`.
- `uyanixus.py`:
  - `_scoped()`, set before every send (both lanes); the `_group_block` / `group_told`
    insertion is gone;
  - the editor box reads and writes the note, with **Obsidian ↗**;
  - a system's ⋯ › **Instructions…**;
  - Settings › Claude Code ⑤ / ⑥ rows and a *System & project instructions* card.
- `INSTRUCTIONS.md` gained ⑤ / ⑥ (message notes are now ⑦, on demand ⑧).

**Tests:**
- `test_groups` (files, rename, migration, never overwrites) and `test_rules`
  (`scoped_prompt` order, `applies`, signature).
- `test_i_user_projects` rewritten: no chat note; `session.scoped`; an edit restarts with
  `--resume`.
- `test_window_instructions` `test_4`.
- `test_window` now sandboxes `PROJECT_INSTR` / `SYSTEM_INSTR` / `RULES_DIR`. Without that, its
  project test would have written to the real `desk/`.
- Offline 148 OK; window suites OK except the known `test_2_memory`. The real `desk/` is
  untouched. No `groups.json` existed yet, so there was nothing to migrate.

## Session 35 — 2026-11-26: the Outcomes page and coloured states

**The user asked** for a screen of finished conversations, so the summary can be read without
opening each one, plus colours for finalized / built here / built elsewhere / not finished. The
app already had the content (Conclude → `## Conclusion`, Finalize → `## Summary`) and a state tag
on each row, but every tag was the same grey and there was no place to read outcomes together.
Picked with them: a **full page** (not a sidebar toggle) and **4 colour groups**.

- `app/outcomes.py` (no GTK): `state_group()` maps a state's first word to talking / decided /
  building / done (colour class + glyph; ↗ for Built elsewhere). `note_excerpt()` reads
  Conclusion → Summary → first paragraph, cached by mtime. `entries()` returns cards for a note or
  a state, or for no state but a session idle more than 3 days. `is_stale()` and `matches()` are
  the page's filters and search. `split_frontmatter` moved here (uyanixus imports it).
- `store.py`: a chat-lane `user` record sets `meta.last_user`; saving a note sets
  `meta.summary_at`. Together they drive "Talked on since this summary". Older conversations
  have neither field, so they get no warning.
- Window: the **Outcomes** sidebar item, and an `outcomes` page in `middle`. It keeps the
  sidebar but hides the header's discussion controls and Activity. Esc / ← Back return to where
  you came from; View note's Back returns to Outcomes. Cards show:
  - the coloured tag, project icon, date and models;
  - "Built elsewhere → folder";
  - a 3-line excerpt (More ▾ only when it's longer);
  - Open / View note / Conclude… (Finalize… for a Plan & build).
- **Broke → fixed:** the tags stayed white. `styles/surface.css` (USER+1) has
  `window.ux label { color: inherit }`, and a higher provider priority beats any selector. The
  tag colours now live in that layer too, mixed toward `@ux_fg` by new `appearance.tokens()`
  `TAG_INK` / `TAG_AMBER` (more in light mode). That took light-mode amber from ~2:1 to ~4:1,
  measured from render pixels.

**Verified:**
- `test_outcomes.py` (10): every state text, excerpts, the mtime cache, stale, last_user only
  for chat, entries and filters.
- `test_window_outcomes.py` (2, Xvfb): cards and order, chip counts, filters, search, More,
  View note → Back to Outcomes, Esc, sidebar highlight, coloured row tags.
- The offline suite (146), `test_window_local` and `test_window_instructions` pass.
- `test_window` is 19/20. `test_2_memory` fails at ~149–156 MiB against its 140 MiB limit. It
  failed the same way on a copy without this change (149.2 vs 149.3 MiB), so it predates this
  session.
- `render.py` gained `RENDER_PAGE=outcomes`; rendered in Glass dark/light and Classic.

Backup: `app/backups/2026-11-26-outcomes-page/`.

## Session 34 — 2026-11-26: the Notes panel (your own notes, beside the sidebar)

**The user asked** for a layer beside the sidebar for notes only they use. Picked with them: two
tabs (**Notes** pages the same everywhere + **This chat**, one note per conversation), stored **in
the vault**, and all four extras (To notes on messages, checklists, Ctrl+; time, search).

- `app/sidenotes.py` (no GTK): `uyanixus/side-notes/<Name>.md` and `side-notes/chats/<cid>.md`
  (frontmatter `conversation: "<title>"`). Names sanitised; a clash gets " 2". Atomic writes.
  **Conflict rule:** `write()` takes the mtime the text was loaded at; if Obsidian changed the file
  since, ours goes to `<Name> (UYANIXUS <time>).md` and theirs is reloaded. Delete moves the file to
  `DATA/trash/notes-<ms>/`; a trashed conversation takes its note along (`side-note.md`). A
  sandboxed run (`UYANIXUS_DATA`) keeps its notes in the sandbox, so tests and renders can't write
  to the vault.
- `app/notespane.py` (GTK, like `localpage.py`): `Notes | This chat` switch, page list with ⋯
  (Rename… / Delete…, inline, reusing the window's row helpers), + New page (name it in its row),
  `NoteEditor` autosaves 800 ms after typing and on switch, close or hide. Checklists:
  `- [ ]`/`- [x]` tags per changed line, click the box or Ctrl+Enter, Enter continues, Enter on an
  empty item ends the list. Ctrl+; inserts "8:50 PM · Nov 26". With no page remembered, the newest opens.
- Window: a third panel (`PANEL_W["notes"]`, between the sidebar and the chat, own grip);
  `self.revs` replaces the two hard-coded revealers; width room subtracts every other open panel.
  ✎ toggle + Ctrl+J. "To notes" is added to chat-lane bubbles in `_add_chat` (quote + "— Claude · 4:25 PM").
  Ctrl+K search adds a NOTES group of pages and finds conversations by their note (✎ snippet line).

**Verified:** `test_sidenotes.py` (6; one caught the conflict rule firing on a wrong load time,
which was the test's mistake). `test_j_side_notes` (Xvfb) covers panel order, rename, autosave,
click/Ctrl+Enter/Enter checklists, Ctrl+;, To notes, This chat following, search, trash. It also
checks that **the fake Claude's messages never contain the note text**. `test_e` was updated for the
third panel width. `test_window` 19/20 (`test_2_memory` as before); `test_window_local` and
`test_window_instructions` OK; offline suite OK. The real `uyanixus/side-notes/` was never created by
tests. Rendered both tabs with `RENDER_NOTES=1|chat`. Backup: `app/backups/2026-11-26-side-notes/`.

## Session 33 — 2026-11-26: Settings › Claude Code (the instruction flow, your rules), Note graph

**The user asked** for a reviewable setting for the Markdown that instructs Claude Code, detailed
enough to follow the flow and change or add `.md` files, and whether a graph view (only drawn on
click) belongs in the app. Their picks: app/build prompts stay Python and view-only; a rules
folder for their own `.md`; a UYANIXUS-focused graph. (Ran beside session 32, which edited the
sidebar in the same files; no overlap.)

**Built**
- `rules.py` + `desk/rules/` (one example, Off): `applies: always|discussion|plan|build`, appended
  after APP_PROMPT by `config.claude_argv(kind=…)`. `session.py` restarts an idle process
  when the rules or `desk/CLAUDE.md` changed, so edits apply from the next message.
- Settings › **Claude Code**:
  - *How Claude is instructed* (①–⑥, ≈ tokens, View / Obsidian ↗, read-only prompts);
  - *Your rules* (switches, New rule…);
  - fresh start at / compact at / build asks (a stored pick beats the `config.py` constant);
  - *What Claude may do* (`ALLOWED_TOOLS` in plain words).
- The note page now returns to where it was opened from (`view_note(back=)`, `view_text`).
- ⋯ → **Note graph**: the dashboard's `GraphPage`, lazy, ticking only while shown, dropped
  after 60 s.
- Vault link `uyanixus/desk` → repo `desk/`.
- Review pass (the user's ask), three bugs found and fixed, each with a regression test:
  - **Obsidian ↗ from Settings (or a graph note) stranded you.** Obsidian was laid over the
    window while the header, with its flip-back toggle, was hidden on that page.
    `_sync_chrome()` now shows the header while a window is flipped or opening.
  - **Rule files with a BOM or CRLF lost their frontmatter**, so `applies: build` became
    "always". A `#` in a value (`C# tips`) was also cut as a comment. Both are fixed in
    `rules.parse`.
  - **The `config.py` constants were dead.** `Settings.set()` saves every key, defaults
    included, so a saved default overrode `BUILD_AUTO_ALLOW` & co. A stored registry default now
    counts as "not picked".
  - Checked and fine: rebuilding the Settings cards leaks nothing (30 reopenings, 2 rows
    alive); a rule-change restart is silent (no busy flicker, the old process's exit ignored);
    `config`'s new imports resolve for the MCP server and `shots`; the CSS blocks are intact.
- Then (the user's ask): **Settings is a page of its own** (`_own_page()`, shared with Offline and
  Note graph). No panels and no conversation controls while it's open; Back restores them.
- `docs/INSTRUCTIONS.md`: the whole flow.
- Tests: `tests/test_rules.py` (9) and `tests/test_window_instructions.py` (2, Xvfb).

**Broke → fixed**
- `test_b_review_fixes`: `build_auto_allow()` ignored `config.BUILD_AUTO_ALLOW`. Now a stored
  pick wins, else the constant.
- `test_rules` first set `UYANIXUS_DATA` in `os.environ`, which `test_hypr` reads → it patches
  `config` instead.
- The graph forced the window to ~1660 px (its toolbar doesn't shrink): it now sits in a
  sideways scroller.
- Dropping it returned only 5 of 22 MiB until `malloc_trim(0)`, as the dashboard does.

**Learned**
- Importing `notegraph_view` (and `gui`/`taskbar_core`) opens nothing in `~/.local/share`
  (checked with an audit hook): safe to load in another app.
- `test_2_memory` fails only without `GSK_RENDERER=cairo` (the live app sets it): 45 MiB with it.
- Running several `test_window*` modules in one process re-imports `test_window` under a second
  name and trips its sandbox assert. Run them one at a time.

## Session 32 — 2026-11-26: your own Projects (icon, colour, instructions); Systems

**The user asked** for ChatGPT-style projects to organise conversations, with an icon and an icon
colour, kept **separate** from the existing code-linked projects (their call: those are real parts
of the machine). Built:

- `app/groups.py` (no GTK): `DATA/groups.json` `{id: {name, icon, color, instructions, created}}`,
  ids `g-<8 hex>`. 18 Adwaita symbolic icons and 9 colours, both stored **by name**. A corrupt
  file is moved aside (`groups.json.bad-<time>`), never overwritten. Conversation meta gains `group`.
- **On screen** the new groups are **Projects** and the code-linked ones (`projects.py`) are **Systems**;
  internally they stay `groups` / `projects`. UI strings relabelled ("No system", "Add system", …);
  Claude-facing text unchanged.
- **Sidebar**: the project card is gone. All conversations · New · Search, then one scroll:
  PROJECTS (+) with coloured icon tiles, SYSTEMS (+) with the ◈ avatar, brief hint and a ⋯ (View
  brief / Rename… / Remove…, inline), then the history. One filter at a time
  (`group_filter` or `proj_filter`); New lands in it; an empty filter says so.
- **Editor** (one popover for + and Edit…): name, icon grid and swatches in the picked colour,
  optional instructions. A conversation's ⋯ gained **Move to project…** (a second page in the same
  popover); the row menu became `_row_menu_button(key, tip, items(page))`, reused by all three lists.
- **Instructions**: prepended to Claude's message on a new session or when they changed
  (meta `group_told` = a hash); chat lane only.

**Broke → fixed:** icon tiles stretched (an `hexpand` image inside a box spread the row's expand,
so the tile is the `Gtk.Image` itself). Swatches and the grid showed no colour, since a button's
colour comes from the theme's button rules; the colour now sits on a child. The current-row
highlight didn't show: `styles/surface.css` loads at USER+1 and sets `button.flat { background:
none }`, so the highlight rules live there too.

**Verified:** `test_groups.py` (7). The window suite runs `test_i_user_projects` (editor, filters,
move, instructions once and on change, delete keeps chats) and `test_8` updated for the system rows;
offline suite 119 OK. Rendered under Xvfb (`RENDER_GROUPS=1`, `RENDER_ROW=editor`); the orange icon
pixel-samples `#f2884b`, its swatch. `test_2_memory` fails as before. `test_b_review_fixes` fails from
another session's in-progress `config.build_auto_allow()` change: the test still sets the old
constant. Not touched here. Backup: `app/backups/2026-11-26-user-projects/`.

## Session 31 — 2026-11-26: a ⋯ menu on each conversation row

**The user asked** for an ellipsis button with the things they can do to a conversation, instead of
the hidden gestures from session 27 (double-click to rename, a trash icon on hover). Each row in the
sidebar now ends in **⋯** (same icon as the header's ⋯, shown on hover) with **Rename** and **Move to
trash…**. Both lead into the existing inline states (the title entry; "Move to trash? / Keep").
Double-click rename stays as a shortcut; a double-click on ⋯ itself doesn't rename.

- The popover is built on first open (`set_create_popup_func`), not one per row.
- The chosen item runs **after** the popover closes: both actions replace the row's child, which
  would destroy the button that owns the closing popover.
- While a menu is open, `refresh_list()` waits (`_row_menu`, like `_row_edit`) and runs on close.
- `.ux-open` keeps the ⋯ visible while its menu is open (the row loses `:hover` in the popover).

**Verified:** `test_g_rename_and_trash` extended (lazy popover, items, refresh waits, Rename and
Move to trash… from the menu); `test_window` 17/18 (`test_2_memory` fails as before), offline suite OK.
Rendered with the new `RENDER_ROW=menu` (writes `OUT-menu.png` too: a popover is its own surface).
The Offline page's chat list (✕ + double-click) is unchanged; it can take the same menu later.
Backup: `app/backups/2026-11-26-row-menu/`.

## Session 30 — 2026-11-26: Ollama controls on the Offline models page

**The user asked** for offline controls, like stopping the running model. The gap: **Stop** only cut
the HTTP stream, and the model stayed in RAM for Ollama's keep_alive (5 min; phi4-mini ≈ 3.1 GB loaded).
All three tiers they picked are built, all as plain HTTP to Ollama (no root):

- **Memory**: the header shows "In memory: phi4-mini · 3.1 GB · unloads in 4 min" (`/api/ps`, re-read
  every 10 s while the page is shown, since other programs load models too) and an **Unload** button
  (`keep_alive: 0`; disabled while a reply is being written). ⚙ **Keep in memory**: unload after reply /
  1 / 5 / 30 min / until I unload (`0` and `-1` go as numbers: Go's duration parser rejects "-1").
  Picking a model **warms it up** (no prompt), except under "unload after reply".
- **Models** (header toggle → `views` stack): installed list with Info (`/api/show`: family, trained
  context, licence, tools/vision), Delete with an inline confirm (unloads first), and Download
  (`/api/pull` streamed, progress bar, Stop; a stopped pull resumes). Names are checked before sending.
- **Per chat**: Options card (instructions = system prompt, never trimmed by `fit()`; creativity presets
  Model default / Precise 0.2 / Balanced 0.7 / Creative 1.0) saved in `meta.json` without bumping
  `updated`; **↻ Regenerate** drops the last reply (`Chat.drop_last_reply()`, atomic rewrite) and
  re-sends, or retries a question whose reply failed.

**Verified:** 112 offline tests (13 new in `test_local.py`: unload/warm bodies, ps parsing,
pull progress/cancel/errors, delete, options, trimming, regenerate on disk) + 6 Xvfb page tests
(3 new) pass; `test_window` 17/18, `test_2_memory` fails as before (214 MiB vs 212). Rendered both new
views (`RENDER_LOCAL=options|models`). Live, harmless only: warm phi4-mini 17.6 s → used RAM
4.4 → 7.4 GB, Unload → 4.4 GB, `/api/ps` empty. No real pull or delete was run.
Backup: `app/backups/2026-11-26-ollama-controls/`.

**Review pass (same day), fixed:** a double-click on the row's Delete sent two deletes; the second
failed "not found" and threw you out of Models (the row now turns into "Deleting…", and errors show
in the Models view). Delete during a reply did nothing and left the confirm stuck (now only the
answering model is refused, with a reason). "Ollama is not running" never cleared while the page was
open (the 10 s tick now re-reads everything while it's down). The tick rebuilt the models list and
closed an open Info or confirm (now it updates the "in memory" marks in place). Regenerate with another
model didn't record it. While a model answers, Ollama reports expiry as now + keep_alive, measured
live; the header now says "answering" instead of "unloads in 9 s". Setting label "Don't keep".
+1 Xvfb test (7), all stable over 3 runs.

## Session 29 — 2026-11-25: switching and bubble-sizing bugs

**The user reported** bugs when moving between conversations, and sizing bugs in Claude's messages.
They were reproduced under Xvfb on a sandbox copy of the real data (3 conversations), by switching
through the list.

**Found → fixed**
- **Clicking another conversation did nothing** while a row asked "Move to trash?" (session 27's guard).
  The list stopped refreshing too. Now `open()` drops any pending row rename/confirm and the header
  rename entry, and `_row_activated()` only ignores a click inside the confirming row itself.
- **A long conversation could open at its top.** `scroll_to_end()` called `set_value()` inside the
  adjustment's "changed", which fires during layout. The value was kept, but the viewport never moved
  its child. It now sets the value from an idle callback, then `queue_allocate()`s the viewport.
  It also follows height changes until they've been still for 0.5 s (at most 3 s), instead of a fixed
  0.5 s: the Nov 24 conversation (26k px) takes ~2 s to lay out on a hidden page.
- **Claude's reply jumped at the end** (Glass): streaming text was 13 px, the finished Markdown 14 px.
  `glass.css` now gives `.bubble label.streaming` 14 px as well.
- **Model bubbles always spanned the column**, even "Done.". A one-line reply of up to 80 characters
  now fits its text (`Bubble._fit`, `halign START`), and longer ones fill as before. Start-aligning every
  bubble was measured first: +0.9 s to open the 26k px conversation (GTK measures each wrapped
  label's natural width), so it is limited to short ones.
- **The sidebar at the saved 200 px cut** "All conversati…" / "New conversa…". The minimum is now
  220 px (`PANEL_W`); the saved 200 opens at 220.

**Not done**
- "Save note" disabled without a reason on a conversation continued from a summary.
  `_render_action()` was being changed by session 28 at the same time, so it was left alone.
- ChatGPT's raw `<box …><AsyncImage …>` markup shows in the zodiac conversation. That's the bridge's
  converter (`bridge/`), a separate fix.

**Tests**: offline 100 OK; window 17/18 (`test_h_switching_and_bubble_fit` new; `test_2_memory`
pre-existing); local 3 OK. The live data md5 was unchanged. Backups: `app/backups/2026-11-25-switch-sizing/`.

## Session 28 — 2026-11-25: Discussion or Plan & build; Build elsewhere

**The user asked:** most conversations are discussions across the models that end in an answer.
Some plans get built outside UYANIXUS. But the app steered every conversation to Build
(Finalize plan, `propose_finalize`, `set_plan` → Build page). **Their choices:** pick the kind
at the start; to build outside the app, copy a prompt and then mark it built.

**Changed** (backups `app/backups/2026-11-25-conversation-kind/`)
- `meta.kind`: `discussion` (the default) or `build` ("Plan & build"; not "Project", which
  means a system with a brief). It's picked with a toggle on the welcome screen, and the last
  pick is kept in prefs as `conv_kind`. Old conversations: a plan → build, else discussion
  (worked out on open). ⋯ → Turn into Plan & build / Discussion; the latter only while there's
  no plan.
- Claude learns the kind from a `[Kind: …]` line on a session's first message. `APP_PROMPT`
  holds both kinds' rules, so the cache stays warm.
- Discussion:
  - The stepper is Discuss → Concluded. The header action is Conclude, which sends
    `CONCLUDE_PROMPT` (status: settled, `## Conclusion`).
  - The note from that turn records `concluded`, and the list row says Concluded. Typing
    again records `reopened`.
  - `set_plan` there only shows the plan, with no jump.
- Plan & build: Build elsewhere copies `BUILD_ELSEWHERE` (note path + "Handoff and Plan first,
  one step at a time"). Mark as built ✓ records `built_elsewhere`: stage Done, the list row
  reads "Built elsewhere".
- `store.RECORDED` += concluded / reopened / built_elsewhere (I missed this first: nothing was
  saved, so the replay lost the stage). `desk/CLAUDE.md` gets a `## Conclusion` section.
- Tests:
  - New `test_f_conversation_kinds`. The fake Claude now strips the kind line, logging it to
    `FAKE_KIND_LOG`.
  - The plan/build tests pick Plan & build.
  - test_6/test_e give the content box a 1400 px width: under Xvfb the window sits at its
    minimum width, which follows the header, and a Discussion's two-step stepper is narrower.
  - 100 offline OK. Window: all pass except `test_2_memory` (pre-existing) and the parallel
    session's in-progress `test_h`.

**Review fixes (same session)**
- A concluded Discussion turned into Plan & build stayed at "Done", with no Finalize. It now
  goes back to Discuss (or Plan, if Claude wrote one), and "Concluded" is cleared from the
  list row.
- On replay, `concluded` is only applied in a Discussion, so a switched conversation doesn't
  come back as Done.
- A Discussion's stray plan has no Approve button; a hint points to ⋯ → Turn into Plan & build.
- An old conversation's resumed session is told its inferred kind (with the next message).
- `_concluding` / `built_elsewhere` / `kind_btns` exist from `__init__`, not only after `open()`.
- Covered in `test_f`. Window suite: 17/18 (only `test_2_memory`); offline 100 OK;
  `test_window_local` OK.

## Session 27 — 2026-11-25: rename and trash conversations

**The user asked** to rename conversation titles and delete conversations. Their choices: delete
**moves to a trash folder** (restorable), and rename works from the **list row and the header title**.

**Built**
- `store.py`:
  - `Conversation.rename()` folds whitespace and refuses an empty title.
  - `Store.trash(cid, extra)` checks the id format (`ID_RE`), then *moves* `conversations/<id>` to
    `DATA/trash/<id>-<time>/conversation`, with the build copy (`builds/<id>`) and images (`images/<id>`)
    beside it, plus a `trashed.json` (title, time, where each came from). It never deletes.
  - The vault note, its attachments and the shared `images/shots` stay where they are.
- Window:
  - A hover-only trash icon on each row asks inline, in the row: "Move to trash?", with a line about the
    build copy or "Undo apply won't be possible" if one exists. Keep / Move to trash, and Enter confirms.
  - While Claude or a direct send works in that conversation, it says so and does nothing.
  - Trashing the open conversation opens a new one first.
  - Double-click a row, or the header's conversation title, to rename. Enter saves; Esc or clicking
    away cancels. Both go through `rename_conversation()`, which keeps the open `self.conv` in step.

**Traps avoided**
- Opening a conversation rebuilds the list, so a per-row double-click gesture would lose its first
  click with the rebuilt row. The gesture sits on the ListBox (capture phase) and finds the row with
  `get_row_at_y`.
- While a row is renaming or confirming, `refresh_list()` waits (`_row_edit` / `_list_dirty`) and runs
  after.
- Clicking the already-open conversation no longer reopens it, which closed its session.

**Tests**: offline 100 OK (3 new store tests); window 15/16 (`test_g_rename_and_trash` new;
`test_2_memory` pre-existing); local 3 OK. `RENDER_ROW=rename|confirm` in `tests/render.py`. The live
data listing's md5 was unchanged by the runs, and there is no `trash/` in `~/.local/share/uyanixus`.
Backups: `app/backups/2026-11-25-rename-trash/`.

## Session 26 — 2026-11-25: Build mode asks nothing, pauses after every step

**The user asked:** no permission cards once a build starts, and a confirmation before every
step. A step can end half-done when the usage runs out, and the next one shouldn't start anyway.

**Found in the Nov 24 build record:** ~60 Bash cards, nearly all `python … tests | tail`, so
"Always allow" never matched them (chained). The user pressed "Run the rest" after step 1, and
`pace: "run"` then chained steps 2–13. When a turn ended without `plan_step done`, nothing
showed at all.

**Changed** (backups `app/backups/2026-11-25-build-confirm/`)
- `config.BUILD_AUTO_ALLOW = True`: `_permission()` allows at once and records `auto`, shown in
  Steps as "allowed (auto)". The Deny/Allow strip code is kept for False. BUILD_PROMPT says
  nothing asks.
- Run mode is gone: no Step by step / Run all toggle, no "Run the rest", no `set_pace` /
  `_auto_next`, no `pace` in the build spec or prompt. Old `pace: "run"` metas are ignored.
- `_build_turn_end` (build lane only): the strip shows after every build turn. A finished
  step gives "Step N done: … · **Continue to step N+1**". Otherwise it gives "Step N didn't
  finish (blocked / stopped / failed: … / not marked done) · **Retry step N**", which re-runs
  it fresh.
- Tests: 97 offline OK; Xvfb `test_window` 14/15 (`test_2_memory` pre-existing), `test_window_local` OK.
  Covered: auto-allowed chained commands, Retry after an unfinished step, and no chaining
  after a done step.

## Session 25 — 2026-11-25: alignment pass on the restructured layout

**The user asked** to correct what doesn't line up after the layout restructure
(`docs/layout-map.md`, vault note `discussions/2026-11-24-uyanixus-layout-restructure.md`; the
restructure's own session has no LOG entry yet) and refine it. Polish only: no arrangement or
colour changes. Measured, not eyeballed: `RENDER_PROBE=path.json` in `tests/render.py` dumps every
widget's rectangle.

**Causes found → fixed**
- Header controls were 30–38 px tall: the emoji 🌐/📄 labels made the right box 38 px and every sibling
  stretched to it. All header controls are `valign=CENTER` and **30 px** now (28 + the border), the stepper pill too.
- The flip toggles turned from icons into the words "Browser / Obsidian" on any page change
  (`_flip_labels()` set text labels). They are symbolic icons (`FLIP_ICONS`) on every page, with
  "Opening…" while one waits. ☰ and ⋯ are icons too (⋯ lost its dropdown arrow).
- Stepper numbers sat on the left of their circles (label `xalign 0`). Centred; a finished step shows ✓
  in its circle (was "Plan ✓" as text); the `·` separators are gone (spacing instead).
- The header's "one contextual action" was always Finalize plan. Now `_render_action()`: Discuss →
  Finalize plan, a build open → Review & apply, else Save note (it switches to the chat for the strip).
- Sidebar: `button.ux-projcard` never matched (a MenuButton's node is `menubutton`), so the card ran
  edge to edge; the avatar glyph was left-aligned. Every sidebar text/icon now starts 16 px in (was
  13/16/18/19). New conversation / Search / Settings have icons and faint Ctrl+N / Ctrl+K hints.
  The build-state tag moved next to the time, so "Paused · 1/3 done" is no longer cut.
- Speaker dot was an empty Label (6×18, a bar): now a 6×6 Box. The name's capsule outline came from an
  older `.bubble .badge` rule later in app.css than the "no capsule" one: merged.
- Composer row: chip, attach and Send all 30 px. Activity: text 16 px in (was 12/19); Approve on the
  card's right edge.
- Build page: the plan column grew to 393 px (a child's `hexpand` spread up through the scroller);
  pinned at 232. Plan steps are a mark column + text, so wrapped lines and notes share one edge.
  Review changes and Open Build → are tonal (`button.ux-tonal`), solid blue stays for Send/Approve/Allow.

**Tests**: offline 97 OK; window 14/15 (`test_2_memory` pre-existing), local 3 OK. `test_e` relied on
the old header's 962 px minimum width (xvfb-run's 640×480 screen keeps the window at its minimum); it
now opens one panel at a time. Header minimum width 962 → 816 px.

**Backups**: `app/backups/2026-11-25-alignment-pass/`. **Not yet seen live**: the user restarts the app.
Icons render from Papirus-Dark live (the Xvfb renders use Adwaita; the browser icon differs).

## Session 24 — 2026-11-24: the Offline models page

**The user asked** to blend UYANIXUS with their offline models, for light conversations and for
reviewing past ones. Findings: there was no Ollama app, only `ollama.service` (CPU-only, qwen2.5-coder:7b
and phi4-mini) and `ollama run`, which keeps no history. The user chose a **separate page, plain chat,
no interaction with the discussion/build pipeline**, just a comfortable layer with the app's visuals.

**Built**: `localchat.py` (no GTK: stdlib HTTP client for `/api/tags`, `/api/ps` and a streamed `/api/chat`
with a cancel that really unblocks the read; history trimmed to `num_ctx` in whole messages; its own store
in `DATA/local/`, append-only, searchable) and `localpage.py` (the page: chat list with search, inline
delete, rename, model dropdown, streamed reply with Stop, Markdown when finished, tok/s). Hooks in
`uyanixus.py` are small: the ⌂ header button, one `middle` page named `local`, Esc, Ctrl+N, and the
discussion's header zones and side panels hide while the page is open. A "local" speaker colour
(the Look's accent) in `appearance.speakers`, and a Settings section "Offline models" (context length).

**Broke → fixed**: Stop did nothing at first. `http.client` clears `conn.sock` once the reply will close,
so the cancel had nothing to shut down; the request now keeps its own socket reference. The ⌂ button
first was a text chip and raised the header's minimum width by 71 px, so it is an icon (+38 px, like ⚙).

**Real run**: phi4-mini, cold: 20 s to the first token (loading 2.5 GB on the CPU), then 12 tok/s. The page
shows "loading…" until the first token.

**Tests**: `tests/test_local.py` (13, fake Ollama), `tests/test_window_local.py` (2, Xvfb, run it in its own
process like test_window), `RENDER_PAGE=local` in `tests/render.py`. Live data was not touched (no `local/`
under `~/.local/share/uyanixus`; `prefs.json` has no `local_model`).

## Session 23 — 2026-11-22: the Build page (two lanes)

**The user asked** to separate building from the conversation: a Build flip of its own,
reached after Finalize, that clearly shows the discussion is finalized and has a build
(planning, ongoing, waiting, done) connected to it. They also wanted to save the tokens that
carrying the whole discussion into the build costs.

**On tokens**: most of that was already fixed in session 21, since each step runs fresh from
the Handoff. The Nov 19 build that cost 13.2M was earlier, and no build has run since.

**Built**: the two lanes (records tagged, old ones inferred), the Build page, the Build segment
with its state, the chat's build card and the list's state line. Also `_use_lane` (one Claude,
switched between the two sessions), lane-aware Send/Stop/Esc, and the composer dock that
moves between pages. The plan moved out of Details. See ARCHITECTURE › Two lanes.

**Checked against the real Nov 19 conversation** (a copy; md5 confirmed the original wasn't
touched): 13 messages stay in the discussion, and 26 messages + 54 diffs move to the Build page.

**Broke → fixed**: the segment label went stale between ticks (redraw on busy and plan
changes now). A harness record without a lane put a diff in the chat, so build-only kinds are
now always placed in the build.

**Tests**: test_7 / test_a / test_b updated, plus the lane flow in test_a (one Claude at a time,
no Stop across lanes, the discussion resumes its own session between steps),
`test_f_lanes_of_old_records`, and `RecordLanes`. 88 offline tests pass; 14/15 window tests
pass (`test_2_memory` fails as before). `render.py` has `RENDER_PAGE=build`.

## Session 22 — 2026-11-22: resizable panels, text size, spacing pass

**The user asked for** a draggable side bar, Ctrl+scroll / Ctrl+± text size, and spacing that
lines up between layers.

**Built**
1. **Both panels resize** on a grip at their chat edge (`_grip`, `set_panel_width`). The minimums
   are 200 / 280 px and the chat keeps 420. Double-click resets. Widths are saved in
   `prefs.json` `panel_widths`. `PanelBox` reports exactly its width.
2. **Text size** (`zoom.py`): Ctrl+scroll, Ctrl+plus/minus/0, and a Text size card in ⚙ Settings,
   from 70 to 200 %. `reload_css` puts every sheet's `font-size` through `scale_fonts`. Changes
   are coalesced (60 ms) and saved as `prefs.json` `zoom`.
3. **Spacing pass**: one rule set at the top of `app.css`. Panel surfaces sit 8 px in and their text
   16 px in. The main column shares 22 px, and header clusters line up with the panels (pixel-checked).
   Nested corners are concentric. The panel `margin_*` values moved from Python into CSS classes.
   The composer chips were drawn twice (a pill in a pill) and now are once.

**Broke → fixed (found by real XTest drags under Xvfb, not the unit test)**
- `translate_coordinates` returns `(x, y)` in PyGObject, not `(ok, x, y)`.
- A size request is only a minimum, so a Box still grows to its content's natural width.
  Overriding `do_measure` on the Box does nothing either, because a GTK4 Box measures through its
  layout manager. The fix is a `BoxLayout` subclass (`_PanelLayout`).
- Details wouldn't go below 394 px: Adwaita gives each stackswitcher text button
  `min-width: 100px`, and the tabs were homogeneous. Fixed with `min-width: 0` plus a
  non-homogeneous layout.

**Tests**: `tests/test_zoom.py` (4) and `test_e_text_size_and_panel_widths`. 87 offline tests and
13/14 window tests pass. `test_2_memory` fails as before (212 MiB vs 208 MiB on the pre-change
code: noise). `render.py` takes `RENDER_ZOOM`.

## Session 21 — 2026-11-22: hand off by summary

**The user noticed** that every prompt still used a lot of the session limit, especially for UI
work with Gemini. The Nov 19 transcript: Gemini's replies were ~3.8k tokens in total. Of
14.4M tokens, 13.2M went to the build: 66 calls, each re-sending a context that started with
the whole 83k discussion and grew to 270k. "Continue where we left" (Nov 21) resumed that
270k session and compacted it first.

**The user's idea, adopted:** on Finalize (or when a conversation gets long), Claude writes a
complete summary, the note's `## Handoff`. Builds and continued conversations then start a
**fresh session** from that summary, not the old conversation.

**Changed**
1. `desk/CLAUDE.md`: the note gets `## Handoff` (stands alone, exact values, what was
   rejected and why). `FINALIZE_PROMPT` / `SAVE_PROMPT` require it.
2. `ClaudeSession.fresh()`. **Each build step runs in its own session**: `_fresh_step` →
   `_step_message(n)` (the step, the plan note, one line per finished step, the record path,
   the models' chat links). `BUILD_PROMPT`: one step, then end the turn. Run mode: the app
   starts the next step itself; step mode waits for Continue. The step's session id lives in
   `meta.build.session_id`, the discussion's stays in `meta.session_id`.
3. **"Continue from a summary"**: a strip offered past `config.FRESH_AT` (80k).
   - If the note is older than the last message, Claude first writes the Handoff
     (`HANDOFF_PROMPT`).
   - `_go_fresh` then archives the old id (`previous_sessions`), stores `fresh_from` and puts
     `FRESH_PREFIX` before the next message.
   - After a build is applied or discarded, the conversation also goes fresh from the note.
4. Lossless fallback: the conversation's own folder (`events.jsonl`) is readable
   (`claude_argv(record=…)`); prompts say Grep it for a missing detail, never Read it whole.
5. **Models are the user's**: separate talking and build picks in prefs.json (`model`/`effort`,
   `build_model`/`build_effort`); picking during a build sets the build pick; no forced switch.
   **Leak fixed:** `_save_prefs` (panel toggles) wrote the open conversation's model as the
   default, which is how the user's prefs came to read Opus/high. It now saves panels only.

**Also: finished the redesign's apply.** The user applied the session 19 build on 2026-11-22
12:44 AM. `uyanixus.py`, `LOG.md` and `STATUS.md` were held back as conflicts with session 20,
so the window tests failed (5). They were 3-way merged against the build's base:
- `uyanixus.py`: 2 hunks (`_save_prefs` via `appsettings.update_prefs`; the gauge text with
  the context);
- the docs: both sides kept.

**Verified:** 83 offline + 13 Xvfb tests pass, except `test_2_memory` (pre-existing). The
build test runs a 3-step build: each step starts without `--resume`, run mode chains steps
3→end by itself, and the discussion id stays put. New `test_d_fresh_from_summary` covers the
offer, the Handoff turn, a reopen before sending, the prefix and reuse of a current note. Not
yet seen live: the real per-step context sizes.

## Session 20 — 2026-11-20: token diet

**The user noticed** a session burning tokens fast "while only discussing". The transcript of
2026-11-19 11:13–11:41 PM (Opus 5.5) showed 87 model calls, 14.4M cache-read tokens: the
discussion was 21 calls / ~1.3M (context 29k → 84k); the build after "proceed all steps"
was 66 calls / ~13.4M (98k → 270k). Each call re-sends the whole conversation, so cost grew
with calls × size: one Edit per call (51), big Reads of `uyanixus.py`, nothing compacted, and
a 30k fixed baseline (~9k of it the plugin skill listing).

**Changed**
1. `claude_argv`: `--disable-slash-commands`, `--tools Bash,Read,Edit,Write,Glob,Grep`,
   `--autocompact 120000` (`config.LEAN`). First call: 30.2k → 13.9k (build: 14.8k); the 6
   uyanixus tools still load.
2. Prompts: Grep then read ~150 lines; batch independent calls/edits in one response; the
   arch-linux house rules by section, not the whole file.
3. Sonnet talks, Opus builds: `DEFAULT_PICK` Sonnet, `BUILD_MODEL` Opus on Build it here,
   back to the saved pick on Discard; prefs keep the discussion pick. The user's prefs.json
   set to Sonnet (effort high kept).
4. Steps show "context Nk" per turn and a "Context compacted" step; the status bar shows it.

**Verified:** app tests 76 offline + Xvfb window tests pass except `test_2_memory` (PSS ~200
MiB vs a 140 MiB limit), which fails the same on the unchanged commit: pre-existing, open.
Not yet seen live: a real compaction event (shape `system/compact_boundary` assumed).

## Session 19 — 2026-11-19 (≈11:10 – 11:45 PM): the UI redesign, built in the app

**The first real build from the app.** The user found the UI unstructured and wanted an iOS
"Liquid Glass" look with light and dark. Claude discussed it with Gemini (screenshot sent,
two mockups back), the plan was finalized and approved, and the desk Claude built it in Build
mode, in the build copy.

**Built**
- `appsettings.py`: a Settings registry and store (prefs.json `settings`). `_save_prefs` now
  merges instead of overwriting the file.
- `appearance.py` + `styles/surface.css`, `styles/glass.css`: the Look's colours → a
  palette per mode, speaker colours, CSS at priority USER+1. It reloads live (Looks switch or
  Settings) and sets GTK's prefer-dark.
- **Header:**
  - left cluster: ☰ ✎ ⚙ and the project chip;
  - centre: the stage pill and a Chat | Browser | Obsidian switch;
  - right: Finalize, Save note, Details, and the usage gauge;
  - the bridge label shows only when the bridge is down.
- **Composer:** one capsule with chips (target, model · effort popover, + Image) and the
  activity text; Send turns into Stop while Claude works.
- **Bubbles:** actions on hover only; Gemini navy, Grok black.
- **Settings page:** ⚙ opens it, with Mode Auto/Light/Dark and Style Liquid Glass/Classic.
- `tests/render.py`: `RENDER_MODE/STYLE/BACKDROP/PAGE` (a blurred wallpaper behind the window
  stands in for Hyprland).

**Blocked → for the user:** `~/.config/hypr/hyprland.conf` is outside the build copy. One line
is needed (`opacity 1.0 override 1.0 override` for `dev.uyanixus.App`), or the glass shows the
desktop through the text too.

**Verified**
- Tests: app 81 offline + 12 under Xvfb (new `test_settings.py`, `test_c_redesign`); PSS
  44 MiB under Xvfb (41 before).
- Renders: glass dark and light (Default), glass on Cyberpunk (Settings page), Classic.

**Learned**
- Inter isn't installed; Glass falls back to Noto Sans.
- "＋" (full-width) has no glyph in the UI font.
- The header now needs ≈1130 px; the window is 1400.
- Running the window test in the same process as the offline tests fails its sandbox guard,
  by design: run them separately.

## Session 18 — 2026-11-19 (≈10:35 – 10:55 PM): bug review before real use

**The user asked** for a review for bugs before using UYANIXUS for real. Read the new paths
(Build mode, images, projects, flips); checked on the machine: no symlink in a project leaves
it, `shutil.rmtree` doesn't follow links, no undefined names.

**Fixed**
1. An always-allowed program auto-answered chained commands (`python3 x; rm -rf ~`).
2. "Always allow" was offered for `rm`, `sudo`, `git`…; `VAR=x prog` offered `VAR=x`.
3. A pending approval outlived its turn (Stop, crash, turn end): now dropped and logged.
4. Bridge: an empty reply counted as done after 6 s quiet — a thinking model could be cut
   off. Now only with a picture shown, else after 30 s. ChatGPT's reply root is
   `[data-turn-key]` (checked on the page; the first guess matched nothing).
5. Errors while making a build copy or applying left half states: notices, a failed copy is
   removed, Apply records each file as it goes (Undo works after a failure midway).
6. The "Step N done" strip stayed up after typing something else.
7. Apply during a turn did nothing silently.
8. Each ChatGPT reply fetched its conversation twice.
9. Project list: git ran on every refresh; the Hyprland listener never reconnected; a
   missing build copy said "nothing changed".

**Verified**
- Tests: app 74 + 11 under Xvfb, bridge 32. `ai-bridge` restarted; a throwaway Gemini image
  reply finished in 28 s, as soon as the picture showed.
- Not checked live: desktop notifications (tests keep them off).

## Session 17 — 2026-11-19 (≈9:50 – 10:30 PM): Build mode

**Probed live first** (throwaway Haiku, scratch folders)
- `--permission-prompts host` alone still auto-denies; with `--permission-prompt-tool stdio`
  the CLI sends `control_request` `can_use_tool` and waits for our `control_response`
  (allow + updatedInput, or deny + message). Read-only commands (`ls`) never ask.
- `~/.config`: 58 uncommitted changes → a private build copy instead of a worktree
  (DECISIONS).

**Built**
- `app/builds.py`; build-mode argv and `BUILD_PROMPT`; `ClaudeSession.set_build` / `answer`;
  `ask_permission` events; MCP `plan_step` and `screenshot(build=true)` (the dashboard drawn
  from the copy); the permission strip with "always for this project"; diff rows; the build
  bar, step mode, review page, Apply / Undo apply / Discard; notifications.

**Found and fixed while building**
- Absolute paths in permission rules need `//`: `Edit(/tmp/…)` matched nothing, so the copy's
  edits asked (live). `config.rule_path`; the image Read rules had the same bug (hidden by
  `--add-dir`).
- The copy's siblings are links to the live folders: auto-allowing the whole work dir would
  have let an edit through a link reach the live system → only the copied folders are
  auto-allowed, and `in_copy` follows links.
- A diff of text without a final newline glued "+" lines onto "−" lines.

**Verified**
- Live end to end (Haiku, scratch project, run mode): plan_step doing/done for both steps, the
  edit in the copy without asking, the check command asked and allowed, the live file
  untouched until Apply.
- Tests: app 71 + 10 under Xvfb (a whole build: strip, always-allow, diff row, step pause,
  review, apply with backup, reopen, undo, discard), bridge 29. Renders on Default and
  Cyberpunk.

## Session 16 — 2026-11-19 (≈9:25 – 9:45 PM): images both ways

**The user asked** to work on visuals: Gemini checks the dashboard's look through Claude, and
every image sent or received shows in the app. Picked: on-screen capture + offscreen render,
send without asking, images copied into notes.

**Probed live (read-only, then throwaway chats)**
- Upload: ChatGPT and Grok have hidden file inputs; Gemini has none until "Upload & tools" →
  "Upload files" (a file chooser). Ready signs: "Remove <name>" (ChatGPT, Grok), an
  attachment thumbnail (Gemini).
- Sent a red/blue square: ChatGPT "Red", Gemini "Red", Grok "blue". Asked for a drawing:
  ChatGPT's came through its API (a tool message), Gemini's is a `blob:` that fetch can't
  read → drawn onto a canvas instead. Both saved and checked.

**Built**
- Bridge: `ask --image`, `protocol.check_images`, provider `upload`/`reply_root`,
  `attach_images`, reply images (ChatGPT API, DOM + canvas), image-only replies.
- App: attach/paste/drop, thumbnails in every bubble, image page, `--image` in direct
  messages and in Claude's prompts (parsed), `screenshot` MCP tool (`shots.py`,
  `shots_dashboard.py`), images in notes.

**Verified**
- Live: the real CLI called `screenshot` (dashboard offscreen) and Read the PNG correctly.
- The offscreen render leaves the dashboard data's contents unchanged (tasks.json's mtime
  moves every minute anyway: the live dashboard re-saves it).
- Tests: app 64 + 9 under Xvfb (47 MiB), bridge 29. `ai-bridge` restarted with the new code.

## Session 15 — 2026-11-19 (≈8:40 – 9:20 PM): Projects

**The user asked** for UYANIXUS to also improve the systems Claude already built: a
conversation about, say, the dashboard starts from its overview, and ChatGPT or Gemini
discuss it without the concept getting lost. Picked: briefs in the vault, all four systems
as projects, auto-add from approved plans, adding from suggestions and by hand (and via
Claude), screenshots later (phase 3).

**Built**
- `app/projects.py`, the `add_project` MCP tool, project read access in `claude_argv`,
  `ClaudeSession.set_project`, the Projects section + filter + "+ Add" popover, the header
  chip, the add-project strip, brief detection (`brief` events), auto-add on Approve plan,
  `desk/CLAUDE.md` › Project briefs, the `APP_PROMPT` project rules.

**Fixed while building**
- The new "PROJECTS" title's hexpand propagated up and made the side panel ~530 px wide →
  `hexpand=False` on the panel. "＋" isn't in the font → "+ Add".

**Verified**
- Live, throwaway (Haiku, `--no-session-persistence`, scratch cwd): with the Dashboard
  project, Read of `~/.config/taskbar/dashboard.py` worked; a Write there was denied and no
  file appeared.
- Tests: app 55 + 8 under Xvfb (43 MiB), bridge 24. Renders on Default and Cyberpunk.

## Session 14 — 2026-11-19 (≈7:00 – 8:35 PM): the goal, and Stage 3 phase 1

**The user said** what UYANIXUS is for: the models discuss and finalize a project, then the
*same* Claude Code session builds it, inside the app, consulting the models there while the
user reads and steps in. Picked: build inside the app, all four first-version features, its
own git branch, step mode, Claude proposes Finalize, one tabbed right panel (DECISIONS).

**Found**
- A direct message's chat link never reached Claude (only the text), so Claude's next ask to
  that model could open a new chat.

**Built (phase 1)**
- `app/uyanixus_mcp.py`: the app's MCP server (record_decision, propose_finalize, set_plan).
- Stage bar; Finalize (strip + header button, `FINALIZE_PROMPT`); Details tabs Plan · Decisions ·
  Steps with Approve plan / ✓ Approve (`plan_ok`, `decision_ok` recorded); Second opinion on
  bubbles; chat links in the direct-message context; `desk/CLAUDE.md` note: `planned`,
  `folder:`, `## Plan`.

**Verified**
- Live, throwaway (`claude -p --model haiku --no-session-persistence`, scratch folder, no web
  models): the CLI connected the server, listed the 3 tools, and called record_decision with
  the exact input (after one ToolSearch: MCP tools are deferred).
- Tests: app 51 + 7 under Xvfb (45 MiB), bridge 24. Renders on Default and Cyberpunk.

## Session 13 — 2026-11-19 (≈6:40 – 6:55 PM): a flipped window's own ✕, no app ✕

**The user reported**
- You flip to Obsidian or Chrome and close it with its own ✕. The button still said
  "← Back to chat" while the chat was showing.
- The app's own ✕ is redundant; they asked to remove it.

**Found**
- Only clicks checked Hyprland. Nothing told the app that a window had closed.

**Built**
- `hypr.Events`: Hyprland's event socket in the GLib loop. `hypr.closed_addresses` reads the
  `closewindow` lines.
- `Window._on_hypr_event` forgets a closed taken window. If it was the shown one, it resets the
  button and focuses the app (no warp).
- `Gtk.HeaderBar(show_title_buttons=False)`.

**Verified**
- Live, with nothing on screen: Obsidian was started hidden and closed, and `Events` reported
  its exact address.
- Tests: app 49 + 6 under Xvfb (41 MiB), bridge 24.

## Session 12 — 2026-11-19 (≈6:15 – 6:35 PM): Obsidian opens hidden, no cursor jumps

**The user reported**
- ⇄ Obsidian with Obsidian closed: it showed behind the app first, then moved in. It looked broken.
- Every flip click moved the mouse cursor to the middle of the app.

**Found**
- The cold start was a plain `launch_default_for_uri`, so Hyprland tiled the new window on the
  app's workspace (visible through the 95 % opacity) until the poll caught it.
- `focuswindow` in every flip batch warps the cursor (`cursor:no_warps` is 0).

**Built**
- `_launch_obsidian`: `hyprctl dispatch exec "[workspace special:uyanixus silent] /usr/bin/obsidian <uri>"`.
  It's shown once the title has the vault, polled every 200 ms. Its home is then the app's workspace.
- `hypr.no_warp`: each flip batch runs with `cursor:no_warps 1`, and the original value is put back.

**Verified**
- Live, with nothing on screen: the exact launch command mapped Obsidian on `special:uyanixus`.
  Titles: "Obsidian" at 0.6 s, "ObsidianMain - Obsidian 1.15.1" at 1.25 s. No monitor showed
  the park. Closed afterwards.
- The `no_warp` wrapper around a re-focus of the active window left the cursor in place, and
  `no_warps` read 0 again.
- Tests: app 46 + 6 under Xvfb (45 MiB), bridge 24.

## Session 11 — 2026-11-19 (≈5:15 – 5:30 PM): flips swap in place, panels push

**The user reported** (after trying session 10)
- On "Back to chat", Obsidian went into the background. The flip transitions looked bad. They
  want the app to *change its screen*, with nothing collapsing into it or moving away.
- The Conversations panel covered the chat. They want it to push the chat aside.

**Cause**
- Back sent a cold-started Obsidian "home", which was a tile on the app's own workspace, so it
  re-tiled full size behind the floating app.
- Hyprland's default animations made every flip fly and resize the window in and out.

**Built**
- Park / show / release (`hypr.park_batch`, `release_batch`, `overlay_batch(first=)`,
  `Window.taken`, `release_all`). `no_anim` is on for taken windows. Only closing the app gives
  windows back.
- Push panels: crossfade revealers beside the chat, both can be open, remembered in prefs.
  Esc no longer touches them.

**Broke → fixed**
- `setprop address:… no_anim 1` (bare, or in a batch) → "unknown request" on 0.56.2. →
  `dispatch setprop …`, checked with `getprop`, on the hidden bridge Chrome and set back.
- A hidden crossfade revealer still reserved its width, so the chat wasn't full width. → set
  invisible once the fade-out ends.
- The test asserted widths against a window narrower than the header's minimum (the default
  Xvfb screen; the header needs 1245 px). → compare with the content box instead.

**Verified**
- Live on hidden workspace 9 (nothing on screen): Obsidian park → show → park twice; `at` and
  `size` unchanged; `special:uyanixus` never opened on a monitor. Then closed.
- Tests: app 44 + 6 under Xvfb, bridge 24. 42 MiB PSS under Xvfb.
- Timing: opening a panel is one 37–77 ms frame, then a fade.
- Renders: Conversations and both panels, Default and Cyberpunk. Pixels: panel (36,36,39) /
  (19,15,27) vs chat (15,15,15).

**For the user:** restart the app; try ⇄ Obsidian → Back → ⇄ Obsidian, Browser ↔ Obsidian,
closing the app (Obsidian returns home), and the panels.

## Session 10 — 2026-11-19 (≈4:40 – 5:15 PM): Obsidian flips for real, pop-out panels

**The user reported**
- ⇄ Obsidian only opened Obsidian in the background (Chrome flipped fine).
- The side panels take too much space; they want them to pop out like an AI app's sidebar.

**Found**
- Obsidian started on hidden workspace 9 and was watched for 12 s. Its class is
  **`md.obsidian.Obsidian`**, not `obsidian`. The app waited 15 s for a window it couldn't
  match, so Obsidian stayed tiled under the floating app.
- The suspected maximize race wasn't real: `fullscreen` stayed 0, and the overlay batch held
  exactly with no drift. The planned settle wait and re-apply were dropped.
- The dashboard's Obsidian check (`~/.config/taskbar/dashboard.py`, class `obsidian`) has the
  same stale class. It's outside this repo and was left for the user.

**Built**
- `hypr.OBSIDIAN_CLASSES` (both names). While a window is opening the button reads "Opening…";
  a second click cancels instead of relaunching.
- Pop-out Conversations (☰ / Ctrl+B) and Steps (with a new-step count) over a dim backdrop;
  ✎ New in the header. See ARCHITECTURE › The app.

**Broke → fixed**
- The backdrop used the palette's bg, which is lighter than Default's window fill (28 vs 15):
  it lifted the chat. → a quarter of bg at 60 %. Pixels: Default 15 → 10, Cyberpunk 15 → 7.

**Verified**
- Tests: app 41 + 6 under Xvfb (new `test_6_panels`; the flip test uses the real class and
  checks the cancel), bridge suite OK. 41 MiB PSS under Xvfb.
- Renders of each panel on Default and Cyberpunk (`tests/render.py`, new `RENDER_PANEL`).

**For the user:** restart the app (close it, SUPER+U), then try ⇄ Obsidian with Obsidian
closed and open, and the panels.

## Session 9 — 2026-11-19 (≈12:00 – 12:20 AM): flips you can always flip back from, Obsidian too

**The user reported**
- No way back to the conversation after ⇄ Browser.
- They want Obsidian to flip the same way.

**Cause:** the flip laid Chrome over the *whole* app window, header included, on a dimmed
special workspace. The only way back was SUPER+U, which isn't visible.

**Built** (see ARCHITECTURE › Flips)
- One flip mechanism for Chrome and Obsidian: the target goes onto the app's workspace,
  floats below the header, and is raised. The header button reads "← Back to chat".
- Back sends Chrome to special:bridge, and Obsidian to where it was (tiled or floating).
- The session-8 `special:uyanixus` stash is removed; the note panel's link uses the Obsidian
  flip.
- `App.handle(args)` makes SUPER+U testable; closing the app also sends a flipped window home.

**Verified**
- A live dispatcher check on the hidden bridge Chrome, via workspace 9, which wasn't on
  screen: `movetoworkspacesilent` + `setfloating` + exact resize and move landed at exactly
  [2180,158] / [1400×812]; `movetoworkspacesilent special:bridge` sent it home. Nothing
  showed on the monitors.
- Tests: app 42 + 5 under Xvfb. The flip test covers browser there and back, browser →
  Obsidian (back first), Obsidian not running → opened → overlaid, SUPER+U through
  `handle()` putting Obsidian back tiled on its workspace, and Chrome not running →
  `bridge.py open`. Bridge 24.

## Session 8 — 2026-11-18 (≈11:45 PM – 12:00 AM): Save note confirm, notes read in the app

**The user reported**
- Save note has no stop for an accidental click.
- Obsidian opened behind UYANIXUS, so they had to close the app first.

**Found (conversation log, `uyanixus.log`)**
- "Save it as a note." was sent twice, at 11:12:06 and 11:12:09.
- Obsidian was launched at 11:12:33 by the "Open in Obsidian" button on the "Note saved"
  line. It opened tiled under the floating app.
- The first saved note itself (`2026-11-18-what-to-add-to-uyanixus.md`) follows the desk
  format.

**Built** (the user chose "read it inside the app")
- An inline confirm strip with no double sends.
- The View note panel.
- "Open in Obsidian ↗" steps the app aside to `special:uyanixus`; SUPER+U brings it back.
- Markdown paragraph re-flow and top-aligned bullets: the note's 80-column wrapping showed as
  short lines, and bullets sat mid-item.

**Verified**
- Tests: app 42 + 5 under Xvfb (the new window test covers the strip, Cancel, one send for
  a double click, View note with no Obsidian, then Obsidian only after the stash), bridge 24.
- Screenshots of the strip and the panel with the real note, which was only read.

**For the user:** they still need to try the real flow.

## Session 7 — 2026-11-18 (≈11:00 – 11:45 PM): model + effort, a shade per AI

**The user asked**
- To see which Claude model the app uses, and to change it, with each message labelled
  (e.g. "Sonnet 5.5 · high").
- To tell each AI's messages apart at a glance (ChatGPT dark grey). They picked "own shade
  per AI".

**Built**
- Model and effort pickers, a header label, a per-message label, and per-conversation and
  last-used memory (see ARCHITECTURE › The app).
- Badges and kind labels on every bubble, and a shade per AI.

**Broke → fixed (during the build)**
- On Cyberpunk, ChatGPT's "grey" turned purple (mixed with the look's fg) → forced neutral.
- Grok's near-black matched the window → now darker with a purple hint.
- Test-only: the stand-in Claude reused message ids after a restart, so a new reply landed
  in an old bubble. Real ids are unique, so the stand-in now uses pid-based ids.

**Verified**
- Tests: app 38 + 4 under Xvfb (the new window test covers picking, the argv flags, a change
  during a turn applied after it, the labels, and the reopen); bridge 24.
- Pixels: Default ChatGPT (38,38,38) · Claude (58,47,31) · Gemini (41,47,60) · Grok (33,29,39)
  · window (15,15,15).
- Live: the real `claude` reported claude-haiku-5-5, then claude-sonnet-5-5, after
  `set_options` and a resumed turn.

## Session 6 — 2026-11-18 (≈8:50 – 9:15 PM): flip to the browser, tokens instead of dollars

**The user reported**
- "Show browser" glitched, and did nothing when they were already in Chrome. The Chrome tile
  filled the monitor over the floating app, so the app's button was hidden, and SUPER+U only
  called `present()` underneath. They asked for a flip instead.
- The app showed API dollar amounts, which mean nothing on the Claude plan. They wanted tokens,
  plus the session and weekly usage.

**Built**
- **⇄ Browser** (`app/hypr.py`): Chrome floats exactly over the app window on `special:bridge`.
  SUPER+U or the button flips back, focusing the right monitor first. With no Chrome running it
  calls the new `bridge.py open` and waits for the window.
- Tokens per turn, "This chat N tokens", and "Session x% · resets …  ·  Week y% · resets …"
  (12-hour), with the last values kept in `DATA/limits.json`.

**Checked**
- `movewindowpixel exact` uses global coordinates. Tested on the hidden bridge Chrome, which
  is left floating at 1400×860.
- `bridge.py open` returns in 0.14 s when Chrome is already up.
- Tests: bridge 24, app 35 + 3 under Xvfb (new `test_hypr.py`; in the window test, a fake
  Hyprland, flip there and back, and no `$` in Steps or the status line).

**Not live-tested:** the flip on the real desktop (it takes over the screen) is for the user.

## Session 5 — 2026-11-18 (≈8:20 – 8:45 PM): the user's first real use, evaluated

**What the user did** (conversation `20261118-200015-573d48`, 8:01–8:20 PM):
- They sent "what are the zodiac signs" directly to ChatGPT (27 s), then to Gemini (25 s).
- Then they asked Claude to start a new chat in their ChatGPT project CLAUDE_CODE and discuss "what can we add to our current system…".
- Stop, typing mid-turn and Save note weren't tried.

**Worked**
- Both direct sends returned complete replies with chat links.
- Claude received both direct exchanges as context.
- The resend safety net fired live on Gemini, and the chat has exactly one question.
- Refusals were shown at once, with no hanging prompt.

**Broke → fixed**
- **The discussion never started.** Claude chained `ask-chatgpt --projects; echo "exit=$?"; ask-chatgpt --help | head`. Only a bare `ask-*` is allowed, so the call was refused; its `ls` was refused too.
  - Then Claude advised editing a `settings.json` file, because it didn't know it was inside the app.
  - → The app now adds a short system note (`--append-system-prompt`, `config.APP_PROMPT`): you're in the app; the allowed list is in `app/config.py`; one bare `ask-*` per Bash call; where the system docs are.
  - → `desk/CLAUDE.md` now says one `ask-*` per Bash call.
  - → `uyanixus/docs` can now be read (`--add-dir` plus a Read rule).
- **The refused call looked like ChatGPT failing.** A red "ChatGPT" bubble showed Claude Code's refusal text.
  - → The parser emits no `ask_reply` for a refused call.
  - → The "Claude → X" bubble now reads "not sent (not allowed)" and has the failed style.
- **ChatGPT's reply showed raw layout tags.** ChatGPT's own Markdown now carries `<box>`, `<row>`, `<AsyncImage …/>` and `<text …>`.
  - → `chats.strip_widgets()` runs on every assistant part in `visible_messages()`.
  - It works outside code fences only, and leaves unknown tags alone.
  - On the user's real reply: no tags left, all 12 signs and the table kept.
- **Resend wait** cut from 10 s to 5 s.

**Verified**
- Tests: bridge 24 (3 new), app 29 + 2 under Xvfb (new: a refused ask with no reply, and the window showing "not sent" before and after replay).
- Live probe in a sandboxed window under Xvfb, real Claude:
  - "list my ChatGPT projects" ran a bare `ask-chatgpt --projects`. It went through (21 projects), with no refusals. $0.20.
  - "what does the system documentation say" Read `current-state.md`, with no `ls`. $0.23.

**Still to do (the user)**
- Restart the app: close the window, then SUPER+U.
- Resend the CLAUDE_CODE request; it posts into their real project.
- Try Stop, typing mid-turn and Save note.
- The zodiac chat keeps its raw tags: the app replays what it recorded.

## Session 4 — 2026-11-18 (≈5:45 – 6:10 PM)

**Verified**
- **First live run of the app's real path**: the real window under Xvfb
  (sandboxed data dir and app id), the real `claude` (Opus), the real bridge, one
  throwaway Gemini question. Claude → Gemini bubble, Gemini reply with link,
  turn end. 58 s, $0.29 (≈93k input tokens, mostly cached desk context). The
  status line reported **5-hour plan use at 94%**.

**Broke → fixed**
- First ask failed: `BrowserContext.new_page: … browser has been closed`. The
  bridge's Chrome had exited, but `browser.is_connected()` still said yes.
  → also check the DevTools port, and reconnect + retry once if the failure
  comes before anything was sent.
- A closed Chrome made the worker **exit** ("open without the DevTools port").
  The worker started Chrome and never reaped it, so it stayed a zombie and
  `os.kill(pid, 0)` called it alive. → keep the `Popen`s and `poll()` them;
  `profile_in_use()` treats state `Z` as gone; wait up to 10 s for a Chrome
  that is still closing.
- After a Chrome restart, one Gemini prompt sat **unsent in the box** for 180 s
  (the click landed before the page was ready). → `confirm_sent()`: if no reply
  has started and the text is still in the box after 10 s, click Send once
  more. A sent prompt always empties the box, so this can't double-post. It
  didn't fire in the retest, so it's still a safety net nobody has seen run live.
- Gemini's bubble began with `[ask-gemini] conversation: …`: the live
  stream had no `tool_use_result`, so stderr was merged into the text. → the
  parser drops that line (the bubble shows the link). Test added.

**Live launcher** (`hyprctl dispatch exec … --toggle`, as SUPER+U): floating
1400×860, 57 MiB PSS idle, 0.1 % of a core, no NVIDIA maps, no Claude process
until the first message.

**Verified after the fixes**: closing the bridge's Chrome and then asking
straight away, or 8 s later, works three times in a row with no worker
restarts. Tests: bridge 21, app 28 + 2 (Xvfb).

**Learned**
- `Popen(start_new_session=True)` without a `wait()` leaves zombies, and a
  zombie passes every "is the pid alive" check.
- About 14 throwaway Gemini chats from these tests are in the Gemini history.

## Session 3 — 2026-11-18 (≈3:30 – 4:45 PM)

**Built**
- **Stage 2: the GTK4 app** (`app/`, SUPER+U). Headless `claude -p`
  stream-json in the desk folder; chat bubbles for you / Claude / each model;
  Steps with every tool call; interject; Stop; direct messages with context
  hand-off; Save note; conversation history with replay.
- Probes against the real CLI first (haiku, ~2¢ total): event shapes, a
  denied tool, a mid-turn message, `interrupt`, and the exact allowlist rules.

**Broke → fixed**
- Grok's first real code block came back as a stray `Python` line + a bare
  fence. Grok wraps code in a "code card" (`div[data-markdown-code]`: header
  with `<bdi>Python</bdi>` + copy button, then a class-less `<pre><code>`). →
  `HTML_TO_MD` branch for the card; language from the `<bdi>`.

**Verified**: headless fixture (old vs new converter: Grok fixed, Gemini and
`language-` blocks unchanged); live Grok heading + `bash` block + table;
ChatGPT PONG + code block; 21 offline tests. Grok marked ✅.

- `aidesk` opened a fish prompt with no Claude: another session had removed
  `cc` (the background-session launcher). That session switched it to
  `claude`.
- App render: a wrapping Markdown table in a horizontal scroller became a
  tall empty column (cells measured at ~0 px). → no wrap in table cells.
- Cyberpunk's accent equals its amber, so "You" and Claude were both yellow.
  → "You" uses the look's foreground. Checked by sampling pixels.

**Learned**
- The offline tests can't exercise `HTML_TO_MD` (no browser); a headless
  Chrome `set_content` fixture compares converter versions in seconds.
- stream-json `interrupt` ends a turn and keeps the process; a message written
  mid-turn is folded into the running turn.
- `GSK_RENDERER=cairo` isn't enough for low memory: GDK still sets up GL
  (112 → 41 MiB with `GDK_DISABLE=gl,vulkan`).

## Session 2 — 2026-11-13 (≈12:30 AM – 3:00 AM)

**Built**
- **v2: ChatGPT chats and projects.** `--url`, `--find`, `--project`, `--read`,
  `--list`, `--projects` via ChatGPT's own JSON endpoints (`chats.py`). Reply
  text after a send now comes from the API as exact Markdown.
- **v3: three providers.** Renamed to `ai-bridge`; `providers.py`; `ask` +
  `ask-chatgpt|gemini|grok`. Gemini and Grok signed in by the user and their
  pages read live.
- **Always on:** `ai-bridge.service`; Chrome as `--class=ai-bridge` on
  `special:bridge`; SUPER+SHIFT+A (in the keybind sheet).
- **Discussion desk:** `aidesk`, `desk/CLAUDE.md`, vault `discussions/`. First
  real discussion ("apple in the water" title, ChatGPT) worked: own view
  first, pushback, offer to save.
- **Project UYANIXUS:** this repo and these docs; vault link `uyanixus/`.

**Broke → fixed**
- Restarting the worker after the header-format change **re-sent an old test
  prompt** ("STILL ALIVE"). → inbox-older-than-outbox rule + regression test.
- Lookups took 6–19 s. → token reused in-page; project list cached (repeat
  lookup 0.4 s).
- `### You` separators collided with replies' own headings. → `────` lines.
- The sign-in window would have been hidden by the new Hyprland rule. → only
  the worker's Chrome gets `--class`.
- Gemini's code language sat outside `<pre>`; its header text leaked into the
  reply. → converter reads the header, skips it.
- Grok: limit notice replaced the reply placeholder; bridge hung 30 s. →
  `blocked` selector + non-waiting `reply_text`.
- The desk backgrounded `ask-chatgpt`. → rule: foreground, 600 s timeout.

**Blocked / outside our control**
- Grok free tier at its usage limit all session; code-block markup unseen.
- Claude's auto mode refused to write the systemd unit and the desk's
  permission file (persistence / self-modification). The unit went into the
  repo and the user installed it; the user's `!` one-liner copied the file but
  the enable didn't take, so Claude ran `daemon-reload` + `enable --now`.

**Learned**
- Read selectors off the live page every time; a month-old guide was already
  wrong.
- A user-facing timeout should return the site's own reason when there is one.
- Claude Code inherits parent `CLAUDE.md` files — matters for where a
  secondary Claude session runs.

## Session 1 — 2026-11-12 (≈11:00 PM – 11:55 PM)

**Built**
- `chatgpt-bridge`: Playwright worker driving a dedicated Chrome over CDP;
  `ask-chatgpt` with id-matched, atomic file protocol; `login` and `check`.
- Installed `python-playwright` 1.63.0 (user ran pacman).

**Broke → fixed**
- The user's first "login" didn't reach the bridge profile (no profile folder
  existed). → launched `bridge.py login` directly; user signed in.
- Every documented ChatGPT selector was stale (the "Dil" redesign). → read
  the live DOM; bold is `span[data-d-default-strong]`, code blocks are
  `div[data-code-block]`.
- `hash()` is randomised per Python run (would re-answer hand-written inboxes
  after restart). → sha1.
- A crashed Chrome's stale `SingletonLock` would block startup. → check the
  pid is alive.

**Verified**: PONG; multi-line prompt with indentation/unicode/backticks;
`--continue`; timeout path; restart doesn't re-answer.
