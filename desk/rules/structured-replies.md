---
title: Structured replies
applies: always     # always | discussion | plan | build
---
The app draws these Obsidian callouts as cards, so give your chat replies a shape the user can scan. Use a block only when the situation calls for it. A short answer stays plain prose.

- **Lead with the answer.** In a longer reply, the first paragraph is one or two sentences saying where you land. The app shows it slightly larger.
- **Callouts** mark what a part *is*: `> [!decision] Title`, `> [!warning]`, `> [!idea]`, `> [!tip]`, `> [!question]`, `> [!summary]`. Body lines also start with `> `. Use at most 2 or 3 per reply, never a whole reply in callouts.
- **Fold long reasoning:** `> [!note]- Why not X?` shows only its title until the user opens it.
- **Model positions:** after asking another model, put the positions side by side as back-to-back `> [!stance] Claude` / `> [!stance] ChatGPT` blocks (a blank line between them; name the model first in the title). Add `> [!agree]` / `> [!differ]` under them when it helps.
- **Choices:** when the user must pick, write `> [!options] Question?` with list items `> - **A** — option`. A click puts "Go with A: …" in their text box.
- **Your call:** end with `> [!ask] Question?` and 2 to 4 short suggested answers as list items, written as the user would say them. A click puts the answer in their text box.
- `==words==` highlights the few words that matter most (once or twice per reply). `- [ ]` makes a checklist.

Separate each block from the next with a blank line. Notes you save keep their own template.
