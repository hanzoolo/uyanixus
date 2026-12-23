# Discussion desk

A Claude Code session just for discussions with ChatGPT, Gemini or Grok,
separate from the Claude you use for coding.

- **Start:** `aidesk` (fish function in `~/.config/fish/functions/aidesk.fish`).
  It opens a foot window titled "AI desk" running `claude` in
  `~/development/ai-desk`.
- **Rules:** [CLAUDE.md](CLAUDE.md) in this folder — routing, how a
  discussion runs, the note format. `~/development/ai-desk/CLAUDE.md` is a
  link to it, so edit it here.
- **Output:** notes in `~/Obsidian/ObsidianMain/discussions/`.
- **System & project instructions:** `systems/<slug>.md` (a system's ⋯ › Instructions…) and
  `projects/<name>.md` (a project's Edit…): how Claude works in that system / project, in every
  conversation of it, build steps included. Same format as a rule.
- **Your rules:** `rules/*.md`, extra instructions the **app** adds after its own (one file per
  rule, `applies: always | discussion | plan | build`, On/Off in the app's Settings › Claude Code).
  The terminal `aidesk` doesn't read them. How it all fits: `docs/INSTRUCTIONS.md`.
- In Obsidian this folder is `uyanixus/desk/` (a link), so you can read and edit it there.

Why the session runs from `~/development/ai-desk` and not from here: Claude
Code also loads `CLAUDE.md` files from parent folders, so a session inside
this repo would pick up the project's builder guide too.
