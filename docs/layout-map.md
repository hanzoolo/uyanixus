# Layout restructure: widget map (build step 1, 2026-11-24)

Where each current widget goes. The code is all in `app/uyanixus.py`, `Window._build()` (lines ~631–1020). CSS lives in `app/styles/` (loaded by `appearance.py`). The plan is in the vault note `discussions/2026-11-24-uyanixus-layout-restructure.md`.

## Header (`Gtk.HeaderBar hb`, ~635–733). **Since 2026-11-27 (session 47): no HeaderBar; `self.topbar` (a CenterBox at the top of the chat column) holds these zones, and the app's name tops the sidebar**
| Now | Goes to |
|---|---|
| `side_btn` ☰ (left) | stays left: the sidebar toggle. **Since 2026-11-27 (session 48): off-screen; the sidebar's own collapse button and the rail's expand button (`_build_rail`, shown while the sidebar is closed) share one spot**. **Since 2026-11-28 (session 51): the collapse button is at the sidebar title row's right end, beside the notes button** |
| `new_btn_hdr` ✎ | removed (the sidebar's New conversation and Ctrl+N cover it) |
| `settings_btn` ⚙ | sidebar bottom (Settings). **Since 2026-11-27 (session 44): the account row `acct_btn` (menu: Settings, Usage, keys, guide, `bridge_lbl`); Settings is the `set_layer` dialog over the window, not a `middle` page. Session 46: its Model guide category draws `app/modelguide.json` (`_set_modelguide`)** |
| `local_btn` ⌂ | the ⋯ menu ("Offline models"). **Since 2026-11-27 (session 42): sidebar foot, above Settings, with `graph_btn`; the header's ⋯ is gone** |
| `proj_chip` + `proj_chip_pop` | the breadcrumb "Project / Conversation" (left); the project actions move to the sidebar card. **Since 2026-11-27 (session 42): removed; `crumb_ctx` shows `[icon] Project / ◈ System /` only when set (`_render_crumb`), the row ⋯ has System…** |
| `bridge_lbl` | sidebar bottom: dot + "Bridge connected" |
| `stage_pill` / `stage_lbls` (STAGES) | centre: numbered stepper; amber dot replaces the "Waiting for you" text (`build_state()` ~2367). **Since 2026-11-27 (session 40): floats over the chat (`chat_ov`), shown once a kind is clicked or a message exists; the header's centre is the "UYANIXUS" title** |
| `chat_seg` / `build_seg` (the `ux-seg` view switch) | removed; clicking stepper steps does `show_page("chat"/"build")` |
| `flip_btns["browser"/"obsidian"]` | right: icon toggles with tooltips (keep `_seg_clicked(w)`) |
| `gauge`, `gauge_bar`, `gauge_lbl`, `_gauge_tip` | right: usage ring that opens the usage popover (step 8). **Since 2026-11-27 (session 37): in the composer, left of Send** (`comp_right`) |
| `fin_btn` + `save_btn` | ONE contextual action button (Finalize plan / Save note / Review & apply); the other goes in ⋯. **Since 2026-11-27 (session 42): `save_btn` removed; `kind_btn` is "⇄ …" on the stepper pill** |
| `steps_btn` "Details · N" (count at ~1724) | Activity toggle with a count badge; tests in `tests/test_window.py` 465–503 check that label |

## Sidebar (`side`, PanelBox `PANEL_W["convs"]`, ~736–767)
| Now | Goes to |
|---|---|
| "PROJECTS" header + `add_proj_btn` / `add_proj_pop` | the project switcher card's popover ("Add project…") |
| `proj_list` (filters with `set_filter`) | the switcher card's popover list |
| `proj_bar`: `brief_btn`, `remove_btn` | project-details popover from the card (View/Edit brief, rename, remove) |
| `new_btn` "New conversation" | stays, below the card (+ Search, Ctrl+K) |
| `conv_list` | history scoped to the project, grouped TODAY/YESTERDAY, with status tags |

## Middle (`mid` = `chat_page`, in the `middle` Gtk.Stack)
| Now | Goes to |
|---|---|
| `chat_scroll` / `chat` | stays; wrap it in a Gtk.Overlay for the "N new" toast at the bottom centre (step 3). No toast widget exists yet; today the count is only on `steps_btn` |
| `comp` / `ux-capsule`, `input` | stays (step 5) |
| `target` dropdown "To …" | replaced by `@` autocomplete + token (step 6); keep `_target_changed()` logic behind it |
| `pick_btn` (model_dd, effort_dd, model_lbl) | stays as the "Claude · model · effort" chip |
| attach "+ Image" | attach icon |
| `status` (tool activity text) | removed from the composer → Activity Execution log |
| `send_btn` | round Send/Stop |
| `confirm`, `fin_strip`, `fresh_strip`, `proj_strip` | stay as strips above the composer (neutral card style) |
| `perm_strip` (Build page) | permission card: 3 px amber left border; Deny / Allow once ghost; Allow for project solid amber |
| `step_strip` (Continue / Run the rest) | Build: docked under the step detail |
| `dock` (pending_row + comp), `_place_dock()` | unchanged mechanism; the Build target becomes the step-detail column |

## Right panel (`steps_pane`, PanelBox `PANEL_W["steps"]`, ~915–936)
| Now | Goes to |
|---|---|
| `tabs` stack + StackSwitcher (Decisions, Steps) | Activity 285 px: Approvals (`dec_box` + permission requests) on top; Execution (`steps_box`) collapsed below, one `StepGroup` card per reply in plain words since session 61 (`steptext.py`); the All/Decisions/Steps filter may stay |
| `plan_box` (already on the Build page) | Build Plan column |

## Build page (`_build_page()` ~2230)
| Now | Goes to |
|---|---|
| `head`: "← Discussion", `build_from`, `build_note_btn`, `build_pill` | "View related discussion" link; state shown by the header stepper |
| `plan_sc` 340 px + `plan_box` | Plan column 216 px (Step by step / Run all, steps, Review changes · N files, Discard in ⋯) |
| `build_stream` (build_scroll/build_chat, perm_strip, step_strip, build_hint) | step detail + docked steering composer |
| Activity pull tab (`act_tab`, session 60) | overlay on the page column's right edge (`page_ov` around `middle`); click / drag toggles Activity, dot when something waits |
| Activity panel | auto-collapses on Build (`_page_changed()` ~2282), badge with the count |

## Other pages in `middle` (note, image, review, settings, local)
Unchanged; `_page_changed()` hides the header zones on "local". Keep that for the new header widgets.
