# UYANIXUS — Operations

How to run, check and fix it. Paths use the `~/development/ai-bridge`
shortcut (→ `uyanixus/bridge`), which is what the service and the desk use.

## Everyday

| Want to… | Do |
|---|---|
| Start a discussion | `aidesk` in a terminal |
| Ask a model directly | `~/development/ai-bridge/ask-chatgpt "…"` (or `ask-gemini`, `ask-grok`) |
| Build copies | `~/.local/share/uyanixus/builds/<conversation>/` (`work/` = the copy, `before/` = what Apply replaced); Discard in the app deletes one |
| … with images | `ask-gemini --image shot.png "…"` (repeatable); replies' images land in `~/.local/share/ai-bridge/images/` |
| See/use the bridge browser | **SUPER+SHIFT+A** (again to hide) |
| Is the bridge running? | `systemctl --user status ai-bridge` |
| Stop / start / restart | `systemctl --user stop|start|restart ai-bridge` (stop also closes its Chrome, ~1 GB, unless the doctor or ⇄ Browser started that Chrome: then close it via SUPER+SHIFT+A) |
| What did it do? | `tail ~/.local/share/ai-bridge/bridge.log` (no prompt text is logged) or `journalctl --user -u ai-bridge` |
| Is each site OK? Fix it | app: account menu (sidebar foot) › dots + **↻ Check & fix the bridge**; terminal: `bridge.py doctor --fix` (~15 s for all three, no Claude tokens, no message sent) |

## Signing in (once per site, or after a logout)

```sh
systemctl --user stop ai-bridge
~/development/ai-bridge/bridge.py login gemini     # chatgpt | gemini | grok
#   a normal, visible Chrome opens → sign in → close that window
systemctl --user start ai-bridge
```
`login` refuses while the worker or the bridge's Chrome runs. It opens Chrome
**without** the DevTools port and **without** the hiding class.

## Health checks

```sh
~/development/ai-bridge/bridge.py doctor --fix      # service → Chrome → each site; repairs what's safe
~/development/ai-bridge/bridge.py doctor gemini     # one site, report only
~/development/ai-bridge/bridge.py check chatgpt     # selector counts + ChatGPT API ping
~/development/ai-bridge/bridge.py check gemini
cd ~/development/uyanixus/bridge && python3 -m unittest discover -s tests   # 21 offline tests
```
`check` with the service running attaches to the same Chrome (fine).
Expected on an idle page: `prompt 1`, `send 0` (appears only with text),
`stop 0`, `login 0`.

## Troubleshooting

| Symptom | Meaning → fix |
|---|---|
| app: a reply failed | the app checks that site by itself (strip under the reply): ✓ ready → **Resend**; "Sign in" / "Open browser" / "Copy fix prompt" for what only you can do. Same by hand: `bridge.py doctor <site> --fix` |
| doctor says ready, but asks fail with "did not start a reply" | the reply selector changed (the doctor checks the input box, not replies): fix `assistant` in `providers.py` (below). Seen on Grok 2026-12-20 |
| exit 3 "worker not running" | `systemctl --user start ai-bridge` |
| exit 1 "Not logged in to X" | sign in again (above) |
| exit 1 "Cloudflare check is showing" | SUPER+SHIFT+A, solve it, resend |
| exit 1 "X refused: …" | the site's own notice (e.g. Grok free-tier limit) — wait or upgrade; don't retry in a loop |
| exit 1 "prompt box not found" | the site changed its page → `bridge.py check X`, fix `providers.py` |
| exit 2 timeout | partial reply printed; long answers/thinking models — raise `-t` |
| exit 4 + candidates | no single chat/project matched — rerun with `--url` |
| ChatGPT reply shows `<box>`, `<row>`, `<AsyncImage …/>` | ChatGPT's layout markup; `chats.strip_widgets()` removes the known tags. A new tag name → add it to `_WIDGET_TAGS` |
| app: "Not allowed: Bash · ask-… ; …" | Claude chained a command; only a bare `ask-*` is allowed (`app/config.py` ALLOWED_TOOLS, `APP_PROMPT`) |
| reply text garbled/missing code fences | converter gap → see "Adding or fixing a provider" |
| first ask after the bridge's Chrome was closed fails | fixed 2026-11-18: the worker reconnects and reaps the old Chrome. If it comes back, check `journalctl` for "reconnecting" / "sending again" |
| app: ⇄ Browser says "the bridge's browser didn't open" | `bridge.py open` failed: `journalctl --user -u ai-bridge`; a login Chrome (no DevTools port) blocks it |
| service restarts in a loop | `journalctl --user -u ai-bridge -n 30`; often a hand-started `bridge.py watch` holding the lock |

## Adding or fixing a provider

The method used for ChatGPT, Gemini and Grok:

1. `bridge.py login <name>` (new provider: add an entry to `providers.py`
   first with `selectors=None`, and its name to `PROVIDERS` in `ask`; a test
   keeps the two lists in sync; add an `ask-<name>` symlink).
2. With Chrome running, inspect the start page: visible `textarea`/
   `[contenteditable]`, buttons with their `aria-label`s.
3. Send one formatting test (heading, lists, bold, inline code, a code block,
   a table) and record the buttons before/during/after (Send → Stop → Send).
4. Dump the reply's tag tree from a stable container; pick `assistant` so
   there is **one element per reply** containing only the Markdown body.
5. Run `bridge.reply_text(page, provider)` on it and compare with the page.
   Fix `HTML_TO_MD` for anything non-standard (it already handles ChatGPT's
   Dil spans/code blocks, Gemini's code header, Grok's code cards and rule
   divs).
6. Note anything that replaces replies (limits, errors) as `blocked`.
7. Live tests: PONG, formatting reply, multi-line prompt round-trip,
   `--continue`, `-t 5` timeout. Set `verified=` to the date.

Use your own throwaway chats for tests; when you must look at an existing
chat, print structure and lengths only, not its text.

## Updates (the app's installed copy)

| Want to… | Do |
|---|---|
| Ship what's committed | Settings › Updates › **Install update** (runs every test on a copy, ~2 min), then **Restart now** |
| Go back | Settings › Updates › **Roll back** (or Switch to on any kept version) |
| Same from a terminal | `app/updater.py check` · `app/updater.py setup` (first time; safe again) |
| Where things are | `~/.local/share/uyanixus-app/` (`versions/`, `current`, `previous`, `state.json`, `logs/`, `guard.log`) |
| Something changed under it (pacman -Syu, a new `claude`) | Settings › Updates › Health › **Run tests**; **Live check** for Claude Code's output format |
| An update was undone | the app says why on start; the new app's own output is in `~/.cache/uyanixus.log` |
| Undo the whole setup | point `~/development/ai-bridge` back at `~/development/uyanixus/bridge`, SUPER+U back at `~/development/uyanixus/app/uyanixus --toggle` (`hypr/conf.d/keybinds.conf`), restart ai-bridge |

## Restoring / undoing

- Hyprland rule + bind: backups in `~/.config/hypr/backups/2026-11-13-ai-bridge/`.
- Remove the service: `systemctl --user disable --now ai-bridge` and delete
  `~/.config/systemd/user/ai-bridge.service`.
- Logins live only in `~/.local/share/ai-bridge/chrome-profile/` (mode 700);
  deleting it signs the bridge out of everything.
