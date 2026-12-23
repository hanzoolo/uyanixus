# UYANIXUS — Status

**Resume here.** What works, what doesn't, and what to do next.
Last updated: **2026-12-20, bridge Check & fix; Gemini and Grok selectors fixed** (see [LOG.md](LOG.md)).

## Where we are

Stage 0 (bridge) and stage 1 (desk) are **built and in use**. **Stage 2, the
GTK4 app, is built** (2026-11-18) and tested against fakes and recorded
streams; its first real discussion is the user's next step
([ROADMAP.md](ROADMAP.md)). Stage 1.5 leftovers: first saved note, commit.

| Component | State | Notes |
|---|---|---|
| Bridge → **ChatGPT** | ✅ works | send, `--url`/`--continue`, `--find`/`--project`, `--read`/`--list`/`--projects`; replies as exact Markdown via ChatGPT's own API |
| Bridge → **Gemini** | ✅ works (re-verified 2026-12-20) | Gemini **redesigned its page** by 2026-12-20 (every ask failed: "prompt box not found"). New selectors + converter fixes: send, `--url`, images, formatting test pass. "Gemini Auto" can take ~60 s to start |
| Bridge → **Grok** | ✅ works (re-verified 2026-12-20) | its reply lost `.response-content-markdown` (asks failed "did not start a reply" since ~12-09); new `assistant` selector; send, `--url`, formatting test pass. Free tier runs out fast → `Grok refused: Free tier limit reached…` in ~9 s |
| **Bridge Check & fix** | ✅ built 2026-12-20, 🟡 not yet used live in the app | `bridge.py doctor`, `health.json`, per-site dots + ↻ in the account menu, a strip under failed replies (auto-check → Resend); ARCHITECTURE › Bridge health |
| `ai-bridge.service` | ✅ enabled, active | user unit; starts with the session; its Chrome lives on `special:bridge` (SUPER+SHIFT+A) |
| **UYANIXUS app** (SUPER+U) | 🟡 in use, fixes after first use | `app/`: chat + Steps, interject, Stop, direct messages, Save note, history. Session 11: flips swap in place (park on a hidden workspace, `no_anim`); Conversations/Steps push the chat aside. Session 12: Obsidian cold-starts hidden; flips don't move the cursor. Session 13: closing a flipped window by its own ✕ resets the button; no ✕ on the app. Session 14: Stage 3 phase 1 (stage bar, Finalize → Plan, Decisions, Second opinion). Session 15: Projects (briefs, read access, changes since the brief). Session 16: images both ways + screenshots. Session 17: Build mode (build copy, approvals, diffs, review & apply). Session 18: bug review, 9 fixes. Session 19: the UI redesign (three header zones, composer capsule, Settings page with Mode + Style, Liquid Glass), built in Build mode, applied 2026-11-22. Session 20: token diet (lean flags, autocompact 120k, context shown in Steps). Session 21: hand off by summary — each build step runs in a fresh session from the plan note's `## Handoff`; "Continue from a summary" past 80k; separate talk / build model picks. Session 22: drag-resizable panels, text size (Ctrl+scroll / Ctrl+± / Ctrl+0, ⚙ Text size), spacing pass. Session 23: the **Build page**: the discussion and its build are two lanes (own page, stream, session; one Claude at a time), Chat | Build switch with the state, a build card in the chat, the state in the list. Session 24: the **Offline models page** (⌂): plain chat with the local Ollama models, own chats in `DATA/local/`, separate from the discussions. Session 30: **Ollama controls** on the Offline page: memory strip + Unload, Keep in memory setting, warm-up on pick, Models manager (info, delete, download), per-chat Options (instructions, creativity) and Regenerate. Session 31: a **⋯ menu** on each conversation row (Rename, Move to trash…). Session 32: **your own Projects** (ChatGPT-style groups: icon, colour, optional instructions; `groups.py`); the code-linked ones are shown as **Systems**; sidebar = All · New · Search · PROJECTS · SYSTEMS · history. Session 34: the **Notes panel** (Ctrl+J): your own notes beside the sidebar, Notes pages + This chat, in the vault's `uyanixus/side-notes/`; Claude never gets them. Session 35: the **Outcomes page** (sidebar › Outcomes): one card per finished / waiting / unfinished conversation with its note's Conclusion or Summary, filters, search; state tags coloured by meaning (grey … talking · amber ◇ decided · blue ⚒ building · green ✓ done, ↗ built elsewhere) in the list too (`outcomes.py`). Session 33: ⚙ **Claude Code** (the instruction flow ①–⑥ with tokens, your rules in `desk/rules/` with On/Off, fresh start / compact / build-asks settings, allowed tools in plain words; [INSTRUCTIONS.md](INSTRUCTIONS.md)) and ⋯ → **Note graph** (the dashboard's page, lazy, dropped 60 s after leaving). Session 37: the **composer pill** (one row while empty or one line, two rows past that; the usage ring beside Send; floats mid-screen on a new conversation, ChatGPT-style). Session 38: **generated titles**: after the first reply, one Claude Haiku call names a new conversation in 3–6 words (`titler.py`; ⚙ Claude Code › Name new conversations; a rename always wins). Session 39: **every Claude model** in the picker: the four aliases (newest of each family) then Opus 5 / 4.8 / 4.7 / 4.6, Sonnet 5 / 4.6, Haiku 4.5 by full id; an effort the model doesn't take falls back to default (`config.efforts`); Fable needs usage credits on this plan (labelled). Session 26: a build asks no permissions (`BUILD_AUTO_ALLOW`); no run mode, every step waits for Continue / Retry. Session 58: **the keyboard**: arrows out of an empty text box, Alt+arrows between areas, Up/Down through the messages, the model card and header steps from the keys (`tests/test_window_keys.py`, real XTest keys). Session 59: **structured replies**: Obsidian callouts drawn as cards (decision, warning, idea …), model stances in columns, clickable option cards and answer chips, `==highlights==`, checklists; Claude's rule `desk/rules/structured-replies.md`. Session 60: the **Activity pull tab** on the right edge (click or drag to open/close; a dot when something waits). Session 61: the **Execution log in plain words, grouped by reply** (a card per reply with time, tokens, what it did and what failed; `steptext.py`). Session 62: **model switches you can see**: a divider in the chat where the model changes (why, what it rereads), the model on each reply card, Claude Code's own switches and helper models flagged, and Claude may suggest a switch (`suggest_model`, rule `model-suggestions.md`; only your Switch applies it). 101 offline + 17 Xvfb tests (`test_2_memory` fails: 218–227 MiB PSS with cairo, limit 140; also on the pre-session-38 code, so not the titler) |
| Discussion desk (`aidesk`) | ✅ works | first real discussion ran 2026-11-13 ("apple in the water" title, with ChatGPT) |
| Notes in `discussions/` | ✅ works | first note saved from the app 2026-11-18 (`2026-11-18-what-to-add-to-uyanixus.md`); readable in the app (View note) |
| Offline tests | ✅ 54 + 219 pass (2026-12-20) | bridge: `cd bridge && python3 -m unittest discover -s tests`; app: `cd app && python3 -m unittest discover -s tests -p 'test_[bcghrstlu]*.py'`; window suites: each `tests/test_window*.py` under `env -u WAYLAND_DISPLAY GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1920x1080x24"` (add `UYANIXUS_UPDATE_SKIP=memory` to skip the known `test_2_memory` failure). `update.json` runs the same. |
| Git | 🟡 this repo committed (first commit `7b451bb`, 2026-11-19, local only, no remote) | the `~/.config` pieces are still uncommitted (user decides when) |

## Next session — start here

0. **2026-12-20 (bridge Check & fix), check live:** restart the app (close it, SUPER+U).
   - Sidebar foot › your initial: under "● Bridge connected" there is a dot per site and
     **↻ Check & fix the bridge**. Press it: the activity line reports all three in ~15 s.
   - The next time a model fails in a conversation, a strip appears under its red reply. It
     checks that site by itself, then offers **Resend** (or Sign in / Open browser / Copy fix prompt).
     Claude should say one line and not retry (new APP_PROMPT rule).
   - If anything is off: `bridge.py doctor --fix` in a terminal, OPERATIONS › Health checks.
   - Idea not built: a **deep test** button (send one PONG in a throwaway chat) would also catch a
     changed *reply* selector, which the no-message check can't see. It costs one site message,
     so it would be on a button only. The user's call.

0000000000000000000000000000000000000000000000. **2026-12-13 (Outcomes cards + brief to paste), check live:** restart the app (close it, SUPER+U).
   - Sidebar › Outcomes: the cards are in **two columns** (newest left, next right), or one when
     the window is narrow. Each card reads **About** (what the conversation was about) and
     **Outcome** (its conclusion), 2 lines each, cut with "…". The buttons sit together:
     Open · View note · Details ▾ · Copy brief. Details on one card leaves the other column as it is.
   - **Card text Short | Full** (right of the filter chips): Full shows every card's whole summary
     and conclusion, lists kept. The pick is saved; Settings › Appearance › Outcome cards is the same switch.
   - Details ▾ opens Summary | Conclusion | Brief to paste inside the card. The Copy button copies
     the tab you're on and says "Copied ✓".
   - Copy brief on "Personal skill tree" → paste it into a text editor. It's put together from the
     old note, with no vault links.
   - Conclude a throwaway Discussion: the Note saved row has **Copy brief**, and the note now has
     `## Brief to paste`.

000000000000000000000000000000000000000000000. **2026-12-10 (one usage source), uncommitted, live on restart:** the usage ring reads the shared
   `~/.local/state/ai-usage/claude.json` (Waybar's and the dashboard's) and follows it live; a turn
   asks `ai-usage-collect.service` for a run instead of showing its own `rate_limit_event`;
   `limits.json` is no longer read or written (`config.USAGE_CACHE`, `limits_from_cache`,
   `_usage_changed`, `_refresh_usage`; tests in `test_hypr` + `test_window.test_c_redesign`). SUPER+U runs
   this dev folder (`app/uyanixus` → `uyanixus.py`; no installed copy exists), so it is live from the next
   app restart. Check live: the ring's % and
   "as of" time match Waybar's tooltip; after a turn, all three change together within seconds.

00000000000000000000000000000000000000000000. **Session 64 (Research + Knowledge page), check live:** restart the app (close it, SUPER+U).
   - New conversation → **Research** (third kind). Talk through a topic; press **Write the brief**.
     A brief card appears → **Plan the pack** (Opus, ~20 s) → the Research page: ✕ cards you don't
     want, type a change, **Approve & research** (a few minutes; it keeps going if you close the app).
   - Sidebar › **Knowledge**: every research job and pack; Open in Knowledge Hub, Ask this pack,
     Quiz, Extend. A real run messages your ChatGPT/Gemini accounts and spends Opus usage.

0000000000000000000000000000000000000000000. **Session 63 (Settings › Updates), one-time setup first:** nothing is live yet. The app still
   runs from the dev folder until the first install, which needs a commit:
   1. Tell Claude Code to commit the current work (63 files; it lists what goes in).
   2. `~/development/uyanixus/app/updater.py setup` (or Claude runs it): tests the commit on a
      copy (~2 min), installs it, writes `~/.local/bin/uyanixus`, moves the bridge onto the copy.
   3. Claude points SUPER+U at `~/.local/bin/uyanixus --toggle` (keybinds.conf, backed up).
   Then: Settings › Updates shows the version, Install update / Roll back, and Health.
000000000000000000000000000000000000000000. **Session 62 (model switches you can see), check live:** restart the app (close it, SUPER+U).
   - Switch the model on the card mid-chat and send: a thin line appears above your message,
     e.g. "Opus 5.5 · high from here · you switched (was Sonnet 5.5 · low) · rereads 51k tokens".
     Each reply's card in Activity › Execution log starts its time line with its model.
   - An amber line "Sonnet 5.5 answered · Claude Code switched (you picked Opus 5.5)" means Claude
     Code changed the model by itself (usage limit or overload). "helpers on Haiku 4.5" on a card
     means its subagents ran on that model.
   - ⚙ Claude Code › your rules has **Model suggestions** (On). Claude may show a card "Claude
     suggests Haiku 5.5 … for what's next"; Switch applies from your next message, Keep does
     nothing. Turn the rule Off if the suggestions get in the way.
00000000000000000000000000000000000000000. **Session 61 (Execution log in plain words), check live:** restart the app (close it, SUPER+U),
   open Activity › Execution log.
   - One card per reply: "Reply 3 · “your first words…”", then the time, seconds and tokens, then
     what it did ("read 8 files · searched 10× · changed 3 files · ran 2 commands · asked ChatGPT"),
     and a red "⚠ 1 failed: …" line when something failed. The reply Claude is on is open; the
     others are closed: click (or Tab + Enter) to see its rows.
   - Rows say what happened ("Read app/config.py, lines 40–90", "Searched for “pin_to_end” in app",
     "Ran the tests", "Changed uyanixus.py +3 −1"). Open a row for the command, the diff or the
     search, and its output: no raw JSON any more.
   - Say if a wording is unclear, or if an action you see often still shows as a bare command.
0000000000000000000000000000000000000000. **Session 60 (Activity pull tab), check live:** restart the app (close it, SUPER+U).
   - A small half-pill bulges from the middle of the chat's right edge: ‹ when Activity is closed,
     › when it's open (then it rides on the panel's edge). Click it, or drag it left to open / right
     to close. A blue dot on it means an approval or new activity is waiting.
   - It shows on the Chat and Build pages only. Closed stays closed after a restart.
   - Say if it gets in the way of the chat's scrollbar (it sits over the scrollbar's middle).
000000000000000000000000000000000000000. **Session 59 (structured replies), check live:** restart the app (close it, SUPER+U).
   - Claude's longer replies open with a slightly larger answer line, then cards where they fit:
     amber ◆ decision, red ! warning, blue ✦ idea / ? question, green ✓ agree, a folded "› Why …".
   - After it asks another model: the positions side by side, each with its model's dot.
   - When you have to choose: lettered option cards (click → "Go with B: …" in the box) and answer
     chips under a question (click → the answer in the box). Nothing is sent until you press Send.
   - Don't like it? ⚙ Claude Code › your rules › **Structured replies** → Off (Claude writes plain again).
00000000000000000000000000000000000000. **Session 58 (the keyboard, like the dashboard), check live:** restart the app (close it, SUPER+U).
   - Empty text box: Up goes to the newest message, Left to the sidebar (or its icon strip), Right to
     Activity when it's open. With text in the box the arrows edit the text as before.
   - Alt+Left / Alt+Right / Alt+Up / Alt+Down: the same jumps from anywhere (notes is left of the chat).
   - In the messages: Up / Down step message to message, a ring round the one you're on; a long
     reply scrolls first. Down past the newest, or Esc, goes back to the box.
   - Tab to the model chip, Enter: arrows move in the card, Enter picks, Esc closes. F2 renames.
   - Say if a key surprises you (Esc still stops Claude while it works).
0000000000000000000000000000000000000. **Session 57 (review of sessions 51–56, 6 fixes):** nothing new to look at; check sessions
   51–56 below live (restart: close the app, SUPER+U). Commit when you're happy (nothing since `93612ed`).
000000000000000000000000000000000000. **Session 56 (Appearance: pictures, preview, Apply), check live:** restart the app (close it, SUPER+U), then Ctrl+, › Appearance.
   - Every option is a picture card; the preview on top is a small copy of the app over your wallpaper.
   - Pick options: only the preview changes. Apply restyles the app; Revert drops the picks; closing
     with picks waiting asks (Enter applies). Reply style has Outlined (the boxed look) again.
00000000000000000000000000000000000. **Session 55 (Reply style), check live:** restart the app (close it, SUPER+U).
   - Default Clean: Claude's replies are plain text; ChatGPT / Gemini / Grok answers in soft cards;
     no outlines anywhere; your messages a little right of the text box's edge.
   - Settings › Appearance › Reply style: try Plain (no boxes) and Boxes (every reply boxed).
00000000000000000000000000000000000. **Session 55 (the window tiles), check live:** close the app and press SUPER+U (the open
   window keeps floating until it's reopened). Alone on a workspace it fills the screen; open a
   terminal beside it and they split. If a third window squeezes it under ~924 px, say so.
0000000000000000000000000000000000. **Session 54 (text box fixed, replies centred, soft edges), check live:** restart the app (close it, SUPER+U).
   - The width toggle under the box: the messages spread out, the text box keeps its size.
   - Claude's long replies line up with the text box's edges; short ones still fit their text.
   - Scroll a long chat: lines fade out at the top and above the text box instead of being cut.
000000000000000000000000000000000. **Session 53 (UI zoom, size display, controls under the box), check live:** restart the app (close it, SUPER+U).
   - Ctrl+scroll: buttons, icons, the text box and the panels grow with the text; a "Text 120% ·
     messages 19 px" capsule shows the size. On a long chat one short pause after you stop scrolling.
   - Under the text box: Project ▾, the width toggle (Centred ⇄ Full width), then the ring with
     "37% · resets …" beside the model. Click the ring: the usage card opens upward.
000000000000000000000000000000000. **Session 53b (Model guide by app task), check live:** restart the app (close it, SUPER+U).
   - Settings › Model guide opens with "Claude in UYANIXUS": a table by stage (Discuss, Plan,
     Build, Systems, Automatic) with model, effort and when to move up, then the ladder.
   - Benchmarks: one table, models down and tests across; the best in each test is blue.
     Model cards no longer repeat the figures.
00000000000000000000000000000000. **Session 52 (easier-to-read replies), check live:** restart the app (close it, SUPER+U).
   - Replies sit in solid boxes (no desktop through them), in a centred column, at 16 px like ChatGPT.
   - Settings › Appearance: Message boxes (Solid | See-through), Text width (Centred | Full width),
     Message text (Small 14 | Regular 16 | Large 18). Each applies at once; the Offline page follows too.
0000000000000000000000000000000. **Session 51 (sidebar button beside notes), check live:** restart the app (close it, SUPER+U).
   - Sidebar open: its ⟨ button is at the sidebar's right end, right beside the notes button
     (notes closed or open). Closed: the rail's button is beside it as before.
000000000000000000000000000000. **Session 50 (whole-app review, 11 fixes):** nothing to look at unless you hit one: the
   Offline page keeps a delete question open while Ollama is off; tags you add to a chat note in
   Obsidian stay; a note that can't be saved says so (and blocks one close) instead of failing
   silently. Commit when you're happy (nothing is committed since `93612ed`).
00000000000000000000000000000. **Session 49 (icons, composer, ghost text), check live:** restart the app (close it, SUPER+U).
   - Outline icons everywhere (sidebar, strip, top row, Settings); the sidebar has no tint.
   - The box: text, then + on the left and ring + grey ↑ on the right; under it Project ▾ and the
     model. Pick a project there on a new conversation.
   - Resize over a terminal: the text behind should be much fainter. Say if Glass now feels too solid.
0000000000000000000000000000. **Session 48 (rail, notes toggle, Recents), check live:** restart the app (close it, SUPER+U).
   - Close the sidebar: a strip of icons stays. Search, Recent and Projects pop out beside it;
     the expand button is exactly where the collapse button was.
   - Open and close notes: its button stays on one spot (top row closed, notes head open).
   - New conversation: "Recent conversations" under the @ cards; View all opens the sidebar.
000000000000000000000000000. **Session 47 (seamless top + sidebar), check live:** restart the app (close it, SUPER+U).
   - No title bar and no line at the top. The sidebar runs full height: UYANIXUS, the search
     capsule, New conversation. Its ⟨ button closes it; the top row's toggle brings it back.
   - New conversation: the top is empty but for the Browser/Obsidian icons, even after picking
     Discussion or Plan & build. After the first message: title, steps, and a floating capsule.
   - Flip to Browser/Obsidian: the top strip (and its way back) stays clickable.
00000000000000000000000000. **Session 46 (Model guide), check live:** restart the app (close it, SUPER+U).
   - Settings › Model guide: the "Which model for…" table first, then effort levels, the cards and
     the sources. Search "offline" or "coding" finds rows in it.
   - Hover a model or effort level in the composer's picker: the guide's one line shows.
   - Refresh the facts later by asking Claude Code to re-check `app/modelguide.json`.
0000000000000000000000000. **Session 45 (hover model card), check live:** restart the app (close it, SUPER+U).
   - Rest the pointer on the model chip (e.g. "Sonnet 5.5 ⌄") in the message box: the card opens
     above it. MODEL on the left, EFFORT on the right; one click picks, the card stays.
   - Hover "Older models ›": the older ones slide out beside the list. Haiku 4.5 greys every effort but Default.
   - Move away: it closes after a moment. Passing over the chip quickly shouldn't open it. Typing still
     goes to the text box while it's open; Esc closes it.
000000000000000000000000. **Session 44 (Settings dialog), check live:** restart the app (close it, SUPER+U).
   - Sidebar foot: your initial and name with a bridge dot. Click it: Settings, Usage, Keyboard
     shortcuts, Full guide. Ctrl+, opens Settings from anywhere; Esc or a click outside closes it.
   - Try the search (e.g. "text"), and View on a desk rule: Back returns to the same category.
   - Ctrl+. now toggles Activity.
00000000000000000000000. **Session 43 (open at the newest message), check live:** restart the app (close it, SUPER+U).
   - Click between conversations, the long ones too: each opens at its newest message, never the first.
   - Scroll up while one is open: it stays where you put it (the "N new" toast as before).
0000000000000000000000. **Session 42 (header context), check live:** restart the app (close it, SUPER+U).
   - No ⋯ at the top right. Offline models and Note graph sit above Settings in the sidebar.
   - Click a project in the sidebar: its list starts with "+ New in …". New conversation at the
     top (or Ctrl+N) gives a normal one and the sidebar goes back to All.
   - "+ New in …": the start screen says "In … ✕"; ✕ makes it normal. The header shows
     "Project / Title" (or "◈ System / Title"); clicking the name shows that list.
   - After a first message, the steps pill ends with "⇄ Plan & build". A row's ⋯ has System….
000000000000000000000. **Session 41 (start screen spacing), check live:** restart the app (close it, SUPER+U).
   - New conversation: Discussion | Plan & build is one pill with two equal halves; the hint lines
     sit together; the three @-cards line up with the text box's edges.
   - The ring beside Send is a bare ring (no circle around it). Check Settings' segments too (classic).
00000000000000000000. **Session 40 (title + floating steps), check live:** restart the app (close it, SUPER+U).
   - The header's centre reads **UYANIXUS**; no Discuss · Plan · Build · Done up there.
   - New conversation: no steps pill. Click Discussion (or Plan & build): the pill appears, floating
     top-centre over the chat. Ctrl+N again: gone. Send a first message: it's back and stays.
   - In a Plan & build with a plan, click Plan / Build on the pill: the Build page opens.
0000000000000000000. **Session 39 (all models), check live:** restart the app (close it, SUPER+U).
   - The model chip's MODEL list: Opus 5.5, Sonnet 5.5, Haiku 5.5, Fable 5.2 · usage credits, then Opus 5,
     Opus 4.8, Opus 4.7, Opus 4.6, Sonnet 5, Sonnet 4.6, Haiku 4.5.
   - Pick Opus 4.8, send: the reply's label reads "Opus 4.8".
   - Pick Haiku 4.5: effort jumps to default (it takes none); the activity line says so.
   - Fable fails with "requires usage credits" unless credits are bought (claude.ai › usage credits).
000000000000000000. **Session 38 (generated titles), check live:** restart the app (close it, SUPER+U).
   - New conversation → send a message. The header and the list show it cut at a whole word ("…").
   - When Claude's first reply finishes, both switch to a short title within ~2–5 s (Haiku took 2.3 s in a test).
   - Rename a new conversation before its first reply ends: your name stays.
   - ⚙ › Claude Code › **Name new conversations** → Off: titles stay as your first words.
   - Old conversations keep their titles (rename them by hand from the row's ⋯ if you like).
00000000000000000. **Session 37 (composer pill, floating start screen), check live:** restart the app (close it, SUPER+U).
   - **New conversation** (Ctrl+N): the text box floats under "What should we think through?", above
     the @-cards, as one rounded row: model chip · 📎 · text · usage ring · Send.
   - Send the first message: the box moves to the bottom and stays a one-row pill (≈46 px).
   - Shift+Enter (or a long line): it splits into two rows (text on top, the "↵ to send" hint back).
     Clear the box: one row again.
   - Click the ring beside Send: the Usage popover opens (above the box). The header has no ring now.
   - Ctrl+± text size: the empty box stays one line, centred with Send. Check Light/Dark and both styles.
0000000000000000. **Session 35 (Outcomes page + coloured states), check live:** restart the app (close it, SUPER+U).
   - The list's state tags are coloured now: the two UI-redesign conversations read green **✓ Applied**.
   - Sidebar › **Outcomes** (under All conversations): the header's stage and buttons hide, the sidebar stays.
     Expect 3 cards: the two ✓ Applied ones and "what are the zodiac signs" as grey **… Note saved**
     (it has a note but was never concluded), each with its note's Summary.
   - Filter chips (All · Concluded · Built · To build · Not finished) and the search (it reads the summaries).
   - **View note** → "← Back to Outcomes" returns to the page; **Open** opens the conversation; Esc leaves.
   - Conclude a Discussion, then send one more message in it: its card should say "Talked on since this summary".
   - Check the chips read well over your wallpaper in Dark and Light (⚙ Mode).
000000000000000. **Session 34 (Notes panel), check live:** restart the app (close it, SUPER+U).
   - **Ctrl+J** (or the ✎ button beside the sidebar toggle) opens Notes between the sidebar and the chat.
   - Notes tab: **+ New page** → name it → write; it saves itself ("Saved · …" at the bottom). The file
     is `~/Obsidian/ObsidianMain/uyanixus/side-notes/<name>.md`, so Obsidian shows it too.
   - Checklists: type `- [ ] milk`, click the `[ ]` (or Ctrl+Enter); Enter continues the list. Ctrl+; = the time.
   - Hover a Claude reply → **To notes**: it lands quoted in the **This chat** tab. Switch conversation:
     This chat follows.
   - Ctrl+K: a word from a note finds the page (NOTES group) and the conversation (✎ line).
000000000000000. **Session 36 (project & system instructions), check live:** restart the app.
   - Sidebar › PROJECTS › + (or a project's ⋯ › Edit…): type instructions → Save. The note
     `uyanixus/desk/projects/<name>.md` appears in Obsidian; **Obsidian ↗** in the editor opens it.
   - In a conversation filed there, the reply follows them, and no "[This conversation is
     filed…]" note shows in the chat. Edit the note in Obsidian: the next reply follows the edit.
   - A system's ⋯ › **Instructions…** (e.g. Dashboard): write "always test in a sandbox". A
     conversation about the Dashboard, and its build steps, follow it.
   - ⚙ › Claude Code: ⑤ / ⑥ in the flow; *System & project instructions* lists both notes.
00000000000000. **Session 33 (Settings › Claude Code, your rules, Note graph), check live:** restart
   the app (close it, SUPER+U). The whole flow is explained in [INSTRUCTIONS.md](INSTRUCTIONS.md).
   - ⚙ Settings fills the window: no conversation list, Activity or header buttons; ← Back
     (or Esc) brings back exactly what was open.
   - ⚙ → scroll to **CLAUDE CODE**: read ①–⑥; **View** desk rules, App rules (read-only),
     Message notes; **Full guide**; Back returns to Settings.
   - The example rule "Short answers (example)" is **Off**. Switch it on, send a message in a
     Discussion: the reply should be ≤ 5 bullets. Switch it off: normal again (next message).
   - **New rule…** → a name → Enter: Obsidian opens `uyanixus/desk/rules/<name>.md` (if Obsidian
     doesn't show the new file at once, it's the symlinked folder: reopen it from the sidebar).
   - ⋯ → **Note graph**: discussions + uyanixus notes; FOLDERS switches the rest on; double-click
     opens Obsidian in place. Leave it and check `top`: the app idles.
0000000000000. **Session 32 (your own Projects), check live:** restart the app (close it, SUPER+U).
   - The sidebar reads All conversations · New · Search · PROJECTS (+) · SYSTEMS (+) · history.
   - **+** next to PROJECTS → name, icon, colour, instructions (optional) → Create (or Enter).
     The list switches to it; "New in <name>" starts a conversation there.
   - A conversation's **⋯ → Move to project…** → pick one: in All it shows the project's coloured icon.
   - A project's ⋯ → Edit… / Delete… (its conversations stay, unfiled). A system's ⋯ → View brief,
     Rename…, Remove….
   - Instructions: ask something in the project; Claude should follow them from the first reply.
000000000000. **Session 31 (row ⋯ menu), check live:** restart the app (close it, SUPER+U).
   - Hover a conversation in the list → **⋯** on its right → **Rename** → type → Enter (Esc cancels).
   - ⋯ → **Move to trash…** → the row asks "Move to trash?" → Keep.
   - The ⋯ stays visible while its menu is open; double-click on a row still renames.
00000000000. **Session 29 (switching + bubble sizes), check live:** restart the app (close it, SUPER+U).
   - Switch between the three conversations: each opens at its newest message (the Nov 24 one takes ~2 s).
   - Hover a row → ⋯ → Move to trash… → while it asks, click another conversation: it opens.
   - A short Claude reply sits in a bubble its own size; a long one fills the column. No size jump
     when a reply finishes.
   - The sidebar is at least 220 px: "All conversations" and "New conversation" fit.
0000000000. **Session 28 (Discussion / Plan & build), check live:** restart the app (close it, SUPER+U).
   - New conversation: the welcome has **Discussion | Plan & build**. Pick Discussion and talk
     with a model; the stepper reads Discuss → Concluded. Press **Conclude**: the note should have
     `status: settled` + `## Conclusion`, the stepper ✓ Concluded, the list row "Concluded".
   - Plan & build: Finalize → Approve → **Build elsewhere**. Paste the clipboard into `claude` in
     a terminal, then **Mark as built ✓** → Done, list row "Built elsewhere".
   - An old conversation with a plan still opens as Plan & build; ⋯ → Turn into … switches.
000000000. **Session 27 (rename + trash), check live:** restart the app (close it, SUPER+U).
   - Double-click a conversation in the list → type → Enter. Then double-click the title in the header.
     Esc cancels.
   - Hover a row → ⋯ → Move to trash… → "Move to trash?" → Keep, then really on a throwaway conversation.
     It lands in `~/.local/share/uyanixus/trash/<id>-<time>/`; move `conversation/` back to
     `conversations/<id>` to restore (and `build/`, `images/` likewise).
00000000. **Session 26 (build asks nothing, pauses per step), check live:** restart the app (close
   it, SUPER+U), then a small build → Build it here.
   - No Allow/Deny cards appear; Steps lists the commands as "allowed (auto)".
   - After each step the strip waits with "Continue to step N+1" (no Run all anywhere).
   - Stop mid-step: the strip offers "Retry step N", which runs that step again fresh.
0000000. **Session 25 (alignment pass), check live:** restart the app (close it, SUPER+U).
   - Header: every control the same height on one line; Browser/Obsidian stay icons on the Build page
     too; the stepper's numbers centred in their circles, ✓ in finished ones.
   - The header action follows the stage: Finalize plan → Save note after Plan → Review & apply during a build.
   - Sidebar: card, New/Search (Ctrl+N/Ctrl+K hints), TODAY, rows, Settings and the bridge on one left edge.
   - Build page: the plan column narrow (232 px), step text aligned past the ☐/◐/☑ marks.
   - Say where anything still looks off; backups in `app/backups/2026-11-25-alignment-pass/`.
000000. **Session 24, check live:** restart the app (close it, SUPER+U); the running one still has the old code.
   - Click ⌂ in the header. The discussion's stage pill, tabs and Finalize should hide, and Back (or Esc) should bring them back.
   - Send a message with phi4-mini. A cold start takes about 20 s ("loading…"), then it streams at about 12 tok/s.
     Try Stop mid-reply: what arrived stays, marked "stopped".
   - Close the app and reopen it. The chat should be in the list; search by a word from a reply; rename by double-click; ✕ asks inline.
   - ⚙ → Offline models → Context length (default 4096). Check a long chat still replies at 8192 and RAM holds (`free -h`).
00000. **Session 23, check live:** restart the app (SUPER+U).
   - Open the Nov 19 redesign conversation. The chat should show the discussion and one
     "🔨 … · Applied" card. **Build ✓** in the header should open the plan and its 54 diffs.
   - A small real build: discuss → Finalize. It should land on the Build page (Planning).
     Approve → Build it here.
   - Mid-step, go to Chat: the box waits ("Claude is building"). Between steps, ask
     something there; it should answer from the discussion, not the build.
   - The list row should show the state.
0000. **Session 22, check live:** restart the app (close it, SUPER+U).
   - Drag the edge between each panel and the chat. Double-click it to reset. Relaunch: are the
     widths kept?
   - Ctrl+scroll over the chat, then Ctrl+plus / Ctrl+minus / Ctrl+0. ⚙ shows the Text size card.
     Relaunch: is the size kept?
   - The spacing: header clusters, panel rows, cards and bubbles should line up. Say where
     anything still looks off.
000. **Hand off by summary (session 21):** restart the app (close it, SUPER+U).
   - Pick your models: the composer's model chip sets the talking pick; pick again while a
     build runs to set the build pick (default Opus). Your saved talking pick was Opus/high
     (the leak fixed this session), so choose it again.
   - A small UI change with Gemini: discuss → Finalize → check the note's `## Handoff` reads
     complete → Approve → Build it here. In Steps, each step starts with "Fresh session ·
     step N" and its context should stay well under 100k (Nov 19: 83k → 270k).
   - Reopen a long conversation (>80k): the "Continue from a summary" strip should offer
     itself; accept it and check the next reply knows the decisions.
00. **The redesign (session 19):**
    - ~~Hyprland opacity rule~~: added 2026-11-22 (`opacity 1.0 override 1.0 override`,
      arch-linux `dotfiles/hypr.md`); the live window reads opacity 1.
    - Restart the app (SUPER+U). Check, live:
      - the blur behind the window;
      - ⚙ → Light / Dark / Auto and Classic;
      - scrolling a long chat (does it stay smooth?);
      - PSS (`/proc/<pid>/smaps_rollup`, ~57 MiB before).
    - Tune the alphas in `appearance.TOTAL` if the blur reads too strong or weak over your
      wallpapers.
0. **The user:** restart the app (close it, SUPER+U). **Build mode, first real build:** a small
   Dashboard improvement → discuss → Finalize → Approve plan → **Build it here**; watch the
   diffs and Steps, answer the permission strip, Continue per step, **Review & apply…**, then
   restart the dashboard and check. Undo apply if not.
   Earlier checks: in a Dashboard conversation: "Have
   Gemini check how the Overview looks" — watch the 📷 screenshot, the prompt with the image,
   and Gemini's reply; attach/paste an image yourself; Save note and see the images in
   Obsidian. Also ☰ → Dashboard → **Write brief** (Claude
   writes it from the docs and code; fill its gaps), then "New in Dashboard" and discuss a
   feature with Gemini: check in Steps that Claude's prompt carries the right context. Also a
   real discussion that ends in a
   plan: watch Decisions fill (Details), take a Second opinion on one message, accept or
   decline Claude's "ready to finalize?", Approve plan, read the plan note. Next build step:
   **Stage 3 phase 5, polish** (ROADMAP), and fixes from the first real build.
   Earlier checks: With Obsidian closed, try ⇄ Obsidian
   (nothing behind the app; "Opening…", then Obsidian in place, loaded; cursor stays put). Then
   ← Back → ⇄ Obsidian (an instant swap in the same place), closing Obsidian by its own ✕ while
   flipped (the button should read "⇄ Obsidian" again), Browser ↔ Obsidian, then close the app (Obsidian
   should be back where it was), and ☰ / Ctrl+B + Steps (the chat moves aside). Then measure
   live PSS (`/proc/<pid>/smaps_rollup`, ~57 MiB before).
1. ~~Grok code-block check~~ — done 2026-11-18 (converter fixed; see LOG).
2. **First real discussion in the app + first saved note** (the user). Direct
   sends were tried 2026-11-18; the discussion itself failed on a refused chained
   command (fixed, LOG session 5). Restart the app (close, SUPER+U), resend the
   CLAUDE_CODE request, then the rest below. SUPER+U,
   e.g. "Discuss with Gemini: …", watch the bubbles and Steps, try typing
   mid-turn, Stop, one "To ChatGPT directly", then **Save note**. Then check:
   the note's frontmatter + sections match `desk/CLAUDE.md`, it shows in the
   Note graph as `discussions`, and the app's PSS (`/proc/<pid>/smaps_rollup`)
   is near the 57 MiB measured live (Wayland, idle, 2026-11-18; 41 MiB under Xvfb). Fix whatever reads badly.
3. **Commit** (only when the user says so): ~~this repo~~ (done, `7b451bb`); still in
   `~/.config`: `hypr/hyprland.conf`, `hypr/conf.d/keybinds.conf`,
   `systemd/user/ai-bridge.service`, `fish/functions/aidesk.fish`.
4. *(Optional tidy-up)* point the installed unit's `ExecStart` at
   `%h/development/uyanixus/bridge/bridge.py`, then the `~/development/ai-bridge`
   shortcut can go — **but** the desk's "don't ask again" permissions and
   `desk/CLAUDE.md` use the shortcut path, so update those in the same step.
5. **Use the app for real** for a few days; note what's missing (ROADMAP
   stage 2's open items) before adding features.

## Open questions

- Does the **Codex CLI** work on the user's ChatGPT **Go** plan? If yes, it's a
  terms-compliant option for plain new questions (not for reading old chats).
- Gemini **image saving**: deferred (text only for now). Revisit if visual
  discussions keep needing the images in notes.
- `--find`/`--read` for **Gemini/Grok**: not needed yet; ChatGPT-only.
- Should the bridge show its state somewhere glanceable (Waybar/tooltip)? Only
  if "is it running / is it busy?" becomes a real question.

## Known issues

- Selectors depend on each site's current markup and English UI labels
  ("Stop", "Send message", …). Expect breakage when a site redesigns (Gemini
  and Grok both did by 2026-12-20, both now on generated CSS classes);
  `bridge.py doctor <site> --fix` shows which one (the input box only: a reply
  selector break shows as "did not start a reply" on a real ask).
- Grok's free tier runs out quickly; that's xAI's limit, not a bug.
- The bridge's Chrome costs ~1 GB RAM while running.
