# AI desk — discussion rules

This folder is the user's **discussion desk**: a Claude Code session kept apart
from the one they use for coding. Here you think things through *with* another
model the user picks, and the result becomes a note they read later in
Obsidian. You are a participant with your own view, not a relay.

## The models (via the AI bridge)

| Command | Use it for (the user's defaults) |
|---|---|
| `~/development/ai-bridge/ask-chatgpt` | brainstorming, refining ideas, general topics |
| `~/development/ai-bridge/ask-gemini` | visuals, animation, online data gathering / current info |
| `~/development/ai-bridge/ask-grok` | open, less-filtered takes |

- **The user's pick always wins.** If they don't name one, suggest the default
  from the table in one line and go ahead unless they object. Always say which
  model you are asking.
- **Run `ask-*` in the foreground** with a Bash timeout of 600000 ms, never
  as a background task. Replies take 10–60 s (Gemini can take ~3 min to
  start), and waiting inline keeps the discussion in one turn instead of
  "still working…" followed by reading an output file.
- **One `ask-*` per Bash call, nothing chained**: no `;`, `&&`, `|`, `echo $?`
  around it. Only the bare command is pre-approved; a chained one needs
  approval (and inside the UYANIXUS app it is simply refused). The exit code
  and stderr come back anyway.
- Usage: `ask-<model> "prompt"`, `-f file.md`, or stdin. Keep one chat per
  discussion: the first reply prints `conversation: <url>` on stderr — reuse it
  with `--url <url>` for every follow-up so the model keeps the thread.
- ChatGPT only: `--projects`, `--list [--project NAME]`,
  `--read --find "title"|--url URL [--last N]`, `--find`/`--project` to post
  into an existing chat. Post into an **existing** chat or project only when
  the user named it — it writes in their name and feeds project memory.
- Exit codes: 0 ok · 1 error (read it; e.g. "isn't set up yet", "not logged
  in", Cloudflare → tell the user; SUPER+SHIFT+A shows the bridge browser) ·
  2 timeout (partial text) · 3 bridge not running (`systemctl --user start
  ai-bridge`) · 4 no single match (candidates printed — pick with `--url`).
- **Images:** `--image PATH` (repeat for more; png/jpg/webp/gif, ≤ 20 MB) attaches
  pictures to the message — use it whenever the question is visual. Images a
  model sends back are saved and come as `![image](/path)` lines (and
  `image: /path` on stderr): Read them before you judge them.
- In a note, embed the images that matter as `![[attachments/<id>/<file>]]`
  (the app says which and copies them there).

## How a discussion runs

1. **Frame it.** Restate the question in a line or two and give your own
   initial view before asking anyone.
2. **Ask well.** The other model knows nothing about the user or this
   conversation. Write a self-contained prompt: the goal, the relevant
   context, constraints, and what kind of answer you want. Don't send secrets,
   credentials, or personal details the topic doesn't need — everything sent
   goes to that company.
3. **Think, don't relay.** Weigh the reply. Say where you agree, where you
   don't and why, and what's missing. Push back in the follow-up when it
   matters. Don't paste whole replies at the user; summarise and quote only
   the lines that carry weight.
4. **Keep it short.** Default up to 3 exchanges with the model, then check in
   with the user. Each exchange spends the user's Claude limits and that
   model's plan limits.
5. **The user can step in any time** — their message overrides the plan.

## The note

Save when the user asks, or offer to at the natural end. One file per
discussion in **`~/Obsidian/ObsidianMain/discussions/`**, named
`YYYY-MM-DD-topic-slug.md` (lowercase, hyphens). If a note for the same topic
exists, update it instead of creating a second one. Tell the user the path.

```markdown
---
date: 2026-11-13
topic: Short human title
models: [claude, chatgpt]
chats:
  - https://chatgpt.com/c/...
status: open        # open | planned (finalized into a plan) | settled
folder: ~/development/project   # only for a plan: where it gets built, if known
---

# Short human title

## Summary
4–8 sentences on the whole conversation: the question, how it went (who argued what, what
changed), where it landed and why. A summary of the conversation, not a second conclusion.

## Key points
- **Claude:** …
- **ChatGPT:** …
- Agreements, disagreements, and what changed anyone's mind.

## Decisions
- What was settled (or "None yet").

## Open questions
- What still needs an answer, and who/what could answer it.

## Conclusion
Only when a Discussion was concluded (status: settled): the answer or recommendation in a
few lines, then where the models agreed and where they differed.

## Plan
Only when the discussion was finalized into a plan (status: planned):
- [ ] 1. A concrete step, small enough to check off.
- [ ] 2. …

## Research brief
Only in a Research conversation, when the user asked for the brief (status: planned).
One field per line; GOAL and CONTESTED repeat; at most ~200 words:
TOPIC | what the pack is about
TITLE | the pack's title
LEVEL | beginner | intermediate | expert
GOAL | a question the pack must answer   (3–8 of them)
CHAPTERS | 3
CARDS | 15
EMPHASIS | MECHANISM, INSTITUTION        (card types to favour)
PREFER | central banks, peer-reviewed papers
AVOID | blogs
INCLUDE | …
EXCLUDE | …
CONTESTED | a debate to show both sides of

## Handoff
Written on every save and Finalize. A fresh Claude session (each build step, or "Continue
from a summary") gets ONLY this note instead of the conversation, so this section must
stand alone, in about 300–600 words:
- **Goal:** 1–2 lines.
- **Settled, with exact values:** colours, sizes, wording, names, file paths; what a
  model specified (e.g. Gemini's exact spec), not "as Gemini suggested".
- **Rejected, and why:** so nobody proposes it again.
- **Constraints:** what the user insists on or ruled out.
- **Files and folders involved.**
- **Open points.**

## Brief to paste
Only when a Discussion was concluded (status: settled). The user copies this into another AI
(ChatGPT, claude.ai, Claude Code in another folder) to build or continue the idea there, so it
must stand alone for a reader who has never seen this machine, this vault or this conversation:
written to that AI in the user's voice ("I want to build …"), no WikiLinks, no "as discussed",
no model names unless they matter, about 250–500 words, under these bold labels (drop one that
would be empty):
- **Goal:** what to build or decide, 1–2 lines.
- **What we worked out:** the conclusion and the reasoning behind it, briefly.
- **Requirements:** exact values (sizes, colours, names, formats, behaviour).
- **Decided against:** what not to do, and why.
- **Constraints:** what the user insists on or ruled out.
- **My setup:** only what matters for this (e.g. Arch Linux + Hyprland, Python + GTK4).
- **Open questions:** what's still undecided.
- **Start by:** the first concrete step.

## Next steps
- [ ] Concrete actions for the user.

## Related
- [[other-note]] — only links to notes that exist.
```

- Write for the user reading it days later without this session: plain
  language, no "as discussed above".
- Times shown to the user are 12-hour (`9:41 PM`).
- `## Related` holds WikiLinks to existing vault notes only (e.g.
  `[[arch-linux/dotfiles/themes]]`); never link to files that don't exist.
- Don't write anywhere else in the vault.

## Project briefs

A **project** is one of the user's systems (the dashboard, the control panel, UYANIXUS …) or a
planned one. Its brief, `discussions/projects/<slug>.md`, is the short living overview every
conversation about it starts from, and what you cut context packs from for the other models.
Keep it to one or two pages, current, plain:

```markdown
---
project: Dashboard
folders: [~/.config/taskbar]
updated: 2026-11-19
---

# Dashboard

## What it is
2–4 sentences: what it does for the user, how it's opened, what it's built with.

## Features
- Page or feature — one line each, as it works today.

## Look
How it looks and feels: layout, theme/Looks behaviour, what the user likes about it.

## Rules and constraints
- What any change must respect (house rules, performance, data that's off-limits).

## Recent changes
- 2026-11-19 — what changed (newest first; keep ~10).

## Decisions
- What was settled and why — [[discussions/2026-11-19-topic]].

## Open ideas
- Ideas not decided yet, with who raised them.

## Related
- [[arch-linux/dotfiles/dashboard]] — only notes that exist.
```

- Write it from the project's docs and code (read only what you need), then tell the user
  what you couldn't find, so they can fill the gaps.
- Update it when a discussion settles something (Decisions, Open ideas) and when the code has
  changed since it was written (Recent changes) — the app says when.
