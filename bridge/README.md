# ai-bridge

Lets Claude Code talk to web chat models — **ChatGPT, Gemini, Grok** — through
your logged-in accounts (no API), via two files, so nobody has to copy-paste
between them. Part of **project UYANIXUS** (`~/development/uyanixus`,
see its `docs/`). Lives in `uyanixus/bridge/`; `~/development/ai-bridge` is a
shortcut to it, used by the service and the desk. (Was `chatgpt-bridge`
until 2026-11-13.)

```
ask-gemini "prompt" ──► to_chatgpt.md ──► bridge.py watch ──► Chrome (one tab per site)
       ▲                                        │
       └──────────── from_chatgpt.md ◄──────────┘
```

(The file names are historical; they carry requests for every provider.)

## Setup (once)

```sh
sudo pacman -S python-playwright          # system package; no venv needed
systemctl --user stop ai-bridge            # sign-in needs the worker stopped
./bridge.py login chatgpt                  # Chrome opens on the bridge profile:
./bridge.py login gemini                   #   sign in, close the window,
./bridge.py login grok                     #   one site at a time
systemctl --user start ai-bridge
```

A new provider also needs its page selectors in `providers.py`, read off the
live page after the first sign-in (`bridge.py check <provider>` shows what
matches). Until then its `ask-<name>` says "isn't set up yet".

## Use

The worker runs as `ai-bridge.service` (user unit, starts with the graphical
session). By hand instead: `./bridge.py watch`. Its Chrome lives on Hyprland's
`special:bridge` workspace; **SUPER+SHIFT+A** shows/hides it.

Send — any provider (prints the reply; the chat URL goes to stderr):

```sh
./ask-chatgpt "Review this plan: ..."                 # new chat
./ask-gemini -f prompt.md                             # prompt from a file (or stdin)
./ask-grok --continue "and then?"                     # the chat the bridge is on now
./ask-gemini --url URL "follow-up"                    # inside a specific chat
./ask --via grok "..."                                # same as ask-grok
```

ChatGPT only — chats and projects:

```sh
./ask-chatgpt --find "SAD review" "follow-up"         # inside the chat with that title
./ask-chatgpt --project SHELMS "question"             # new chat inside a project
./ask-chatgpt --project SHELMS --find "main" "..."    # a chat inside a project
./ask-chatgpt --projects                              # project names + URLs   (read-only)
./ask-chatgpt --list [--project NAME] [--limit N]     # title · project · updated · URL
./ask-chatgpt --read --find "title" [--last N]        # whole thread as Markdown
./ask-chatgpt --read --url URL [--last N]
```

**Matching** (`--find`, `--project`) is case-insensitive: exact title, then
"title contains". Chats are searched in the recent list, then through
ChatGPT's own search — which is semantic ("PONG" finds "Table Tennis…"), so
its results only count when the title really matches. Anything other than
exactly one match sends nothing and prints the candidates (exit 4); pick one
with `--url`.

Exit codes: 0 ok · 1 error · 2 timeout (partial text) · 3 no worker ·
4 no single match.

**One request at a time.** The inbox holds one request, so `ask` takes
`client.lock` (flock) before writing it and keeps the lock until it has the
reply. A second caller (the app, a Claude session, the Knowledge Hub runner)
prints "waiting for the bridge…" and goes next. It also waits for a request
orphaned by a killed caller to be answered first. If the slot stays busy past
its own timeout + 60 s, it sends nothing and exits 1. (2026-12-08,
`protocol.take_client_lock`, `tests/test_client_lock.py`.)

**Check & fix** (2026-12-20): `./bridge.py doctor [SITE…] [--fix] [--json]` checks
the service, then the bridge's Chrome, then each site (reloads its tab and waits
for the prompt box: no message is sent). With `--fix` it repairs what's safe:
start/restart the service (or a worker stuck on one request), start Chrome, then
per site: start page → fresh tab → restart Chrome (once per run). It stops at
what only you can do: signed out (`--login SITE` stops the worker and opens the
sign-in Chrome), a Cloudflare check, a site limit, or a **redesign** (it prints
the selector table). It holds `client.lock`, so it never runs during an ask
(exit 5 = busy). Exit 0 = every site ok or fixed. **What it can't see:** that
replies are still *read*. A changed reply selector shows up only on a real ask
("did not start a reply"), which the worker records in `health.json`.

**Posting into an existing chat writes in your name** (and in a ChatGPT
project, feeds its memory). Claude reads/lists when asked, but posts into an
existing chat or project only when you named it.

## Files

Code: `bridge.py` (worker, Chrome, page driving), `providers.py` (per-site
URL + selectors), `chats.py` (ChatGPT chat/project/thread library),
`protocol.py` (paths + file format, stdlib only), `ask` (+ `ask-*` links).

State lives in `~/.local/share/ai-bridge/` (override with `AI_BRIDGE_STATE`,
e.g. for tests):

| File | Written by | Purpose |
|---|---|---|
| `to_chatgpt.md` | `ask` (or you) | the request |
| `from_chatgpt.md` | worker | the reply |
| `chrome-profile/` | Chrome | dedicated profile with all the logins |
| `bridge.log` | worker | one line per job (no prompt text); a failure carries its class, e.g. `error (page)` |
| `health.json` | worker, `doctor` | each site's last state `{status, problem, line, at}`: the app's dots |
| `worker.lock` | worker | `flock` so only one worker runs |

Each file starts with a JSON header line, e.g.
`<!-- bridge {"id": "3f2a…", "provider": "chatgpt", "action": "read", "find": "SAD review"} -->`.
Inbox actions: `send` · `read` · `list` · `projects`. The outbox has `status`
(`ok` · `error` · `timeout` · `ambiguous`) and, after a send, `url` and
`provider`. `ask` only accepts a reply whose `id` matches its request, so it
can never return a stale answer. Files are written via temp file + rename.
The worker skips an inbox that is older than the outbox (already answered),
even one it can't parse. A hand-written `to_chatgpt.md` without a header is a
plain ChatGPT send.

## How it works

- **Why a separate profile:** Chrome 136+ refuses the DevTools port on its
  default profile (`~/.config/google-chrome`), so the bridge uses its own.
- **Why real Chrome over CDP:** the worker starts `google-chrome-stable
  --user-data-dir=… --class=ai-bridge --remote-debugging-port=9222`
  (localhost only) and Playwright attaches with `connect_over_cdp`. It's a
  normal browser, not Playwright's bundled Chromium, so logins persist and the
  sites see a regular session. `bridge.py login` starts it *without* the
  DevTools port, which sign-in pages are pickier about.
- **One tab per provider**, found by host, so jobs don't reload each other.
- **Reply finished** = the site's Stop button is gone *and* the reply text has
  not changed for 2 s.
- **ChatGPT chats, projects and threads** come from the JSON endpoints the
  ChatGPT page itself uses (`chats.py`), fetched from inside the logged-in tab
  (`API_JS` in `bridge.py`); the session token stays in the page. Threads are
  ChatGPT's own Markdown; tool output (web results), hidden system messages,
  thinking and edited-away branches are dropped, citation markers stripped.
  The project list is cached 10 min (the endpoint is slow, ~1.2 s per 5
  projects).
- **Reply text:** ChatGPT's comes from that API (exact Markdown); Gemini and
  Grok are converted from the page's HTML (`HTML_TO_MD`), which is also
  ChatGPT's fallback.
- **Tests:** `python3 -m unittest discover -s tests` (offline: fake API,
  sandboxed state dir).
- **When a site changes its page:** selectors are in `providers.py`, ChatGPT
  endpoints at the top of `chats.py`; `bridge.py check <provider>` shows what
  stopped working.

## Limits

- Automating these consumer sites is against OpenAI's, Google's and xAI's
  terms of use; keep it low-volume. Captchas, Cloudflare checks or rate limits
  come back as `status: error` — solve them by hand in the bridge's Chrome
  (SUPER+SHIFT+A).
- One request at a time, across all providers.
- `--find/--read/--list/--projects` are ChatGPT-only; Gemini images come back
  as `[image]`.
