# UYANIXUS

**Claude discussing with ChatGPT, Gemini and Grok, in one conversation.** A GTK4 app where Claude (through Claude Code, headless) leads a discussion and brings in the web models through your own logged-in accounts. Every step stays visible, and the outcome is saved as a note in your Obsidian vault.

![UYANIXUS](docs/screenshots/app.jpg)

*Part of [uyanArch](https://github.com/hanzoolo/uyanArch). The screenshot shows a sample discussion (demo data).*

## Why I made it

I use Claude Code as my main assistant, and I also have ChatGPT, Gemini and Grok on the web. Getting a second model's view meant copying and pasting between them by hand, which was slow, and the results were not saved anywhere useful. UYANIXUS lets Claude talk to them directly and keeps the outcome as a note.

## What it does

- **Ask a specialist.** Claude can bring in ChatGPT (brainstorming, refining), Gemini (visuals, current information) and Grok (open takes) with `@` mentions, through your logged-in accounts. There are no extra API costs.
- **Watch it as a chat.** You, Claude and the models appear as messages, with every step Claude takes beside them, and you can step in, stop, or message one model directly.
- **Three kinds of conversation**: *Discussion* (think it through, end with a conclusion), *Plan & build*, and *Research*, which scopes a study pack with you and runs [Knowledge Hub](https://github.com/hanzoolo/knowledge-hub) in the background.
- **Outcomes.** Each finished conversation becomes a card (About + Outcome) and a note in the vault. *Copy brief* turns a concluded discussion into a paste-ready brief for another AI.
- **Offline models**: see and unload what Ollama holds in RAM, and manage local models.
- **Self-checking bridge**: per-site status dots. A failed reply checks its own site (costing no Claude tokens) and offers Resend.

## How it fits together

```
 UYANIXUS app (GTK4) ──► Claude Code (headless, the "desk" rules in desk/CLAUDE.md)
                               │  ask-chatgpt / ask-gemini / ask-grok
                               ▼
                    bridge/ (ai-bridge.service) ──► its own Chrome, one tab per site
                               │
                               └── replies back to Claude ──► note in <vault>/discussions/
```

- `app/`: the GTK4 app (Python), with a self-testing updater for its installed copy
- `bridge/`: the worker that drives the web UIs (Playwright over Chrome's DevTools port). See [bridge/README.md](bridge/README.md)
- `desk/`: the discussion desk's rules for Claude, and per-system notes
- `docs/`: [architecture](docs/ARCHITECTURE.md), [operations](docs/OPERATIONS.md), [decisions](docs/DECISIONS.md), [roadmap](docs/ROADMAP.md), [status](docs/STATUS.md)

## Install

Needs Arch Linux (or similar) with `python-gobject gtk4 python-playwright python-markdown`, Chrome or Chromium, and [Claude Code](https://docs.claude.com/en/docs/claude-code) signed in.

```sh
git clone https://github.com/hanzoolo/uyanixus ~/development/uyanixus
cd ~/development/uyanixus
./install.sh                                  # links ~/development/ai-bridge and ai-desk, installs the service
~/development/ai-bridge/bridge.py login chatgpt   # once per site: sign in, close the window
systemctl --user enable --now ai-bridge
~/development/uyanixus/app/uyanixus
```

The notes go to `~/Obsidian/ObsidianMain/discussions/` by default. Change `VAULT` in `app/config.py` to point at your own vault.

## A word of caution

The bridge drives the ChatGPT, Gemini and Grok **web apps** with your own accounts, the way you would by hand. Automating a web UI may be against a site's terms of service, and sites change their pages without warning (see `bridge/providers.py` when one breaks). Use it at your own risk and within each service's limits.

## Tests

```sh
cd app && python3 -m unittest discover -s tests
cd bridge && python3 -m unittest discover -s tests
```

## License

MIT, see [LICENSE](LICENSE).
