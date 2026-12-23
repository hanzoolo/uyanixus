# UYANIXUS — Brief

## The problem

The user works with Claude Code as the main assistant on Arch Linux, and also
has ChatGPT (Go), Gemini and Grok accounts on the web. Getting a second
model's view meant **copy-pasting between them by hand** — slow, and the
results lived nowhere in particular.

## What UYANIXUS does

1. **Lets Claude talk to the web models directly** — ChatGPT, Gemini, Grok —
   through the user's own logged-in accounts. No API keys, no API costs.
2. **Uses each model as a specialist**, not as debate opponents:

   | Model | The user picks it for |
   |---|---|
   | ChatGPT | brainstorming, refining ideas, general topics |
   | Gemini | visuals, animation, online data gathering |
   | Grok | open, less-filtered takes |

3. **Keeps discussion separate from coding.** The everyday Claude Code (raw,
   for coding) stays untouched; a separate **discussion desk** Claude handles
   conversations with the other models.
4. **Turns discussions into notes** the user reads later in Obsidian
   (`discussions/` in the vault): summary, who said what, decisions, open
   questions, next steps, links to the original chats.
5. **Leaves the user in control**: they can step in mid-discussion, watch or
   type into the bridge's browser (SUPER+SHIFT+A), and nothing posts into an
   existing chat unless they named it.

## Principles

- **Local and free.** Uses accounts the user already has.
- **Simple and maintainable.** Small Python tools, plain files, one systemd
  user service. No framework.
- **Build from the cheap end.** CLI first, desk second, GUI only when real use
  shows it's needed.
- **The user understands the system** (see the arch-linux CLAUDE.md §18):
  decisions and their reasons are written down ([DECISIONS.md](DECISIONS.md)).

## Honest limits

- Automating consumer chat sites is against OpenAI's, Google's and xAI's
  terms. Keep it personal and low-volume.
- Sites change their pages; the bridge then needs its selectors updated.
- Everything sent to a model goes to that company — don't send secrets.
