"""The web chat services the bridge can drive, and everything page-specific.

When a site changes its markup, run `bridge.py check <provider>` and fix the
selector here that stopped matching. `selectors = None` means the provider has
not been set up yet (its live page has not been inspected).

Selector keys: prompt (input box), send, stop (shown while generating),
assistant (one element per reply, the Markdown body), login (only seen when
signed out), and optional `blocked` (a notice the site shows *instead of* a
reply, e.g. a usage limit — its text becomes the error).

`upload` (images, 2026-11-19, probed live): how to attach files before typing.
  input    a file <input> to fill directly, or
  open +   a button to click, then
  chooser  the menu item that opens the file chooser (Gemini has no input until then);
  attached a selector shown once a file is attached ({name} = the file name), or
           `count` = a selector whose number of matches grows by one per file.
`reply_root` = the element holding one whole reply, images included (the `assistant`
selector can be just its text part).
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    name: str             # CLI name: ask-<name>
    label: str            # shown in messages
    url: str              # start page = a new chat
    hosts: tuple          # a tab on one of these hosts belongs to this provider
    chat_re: str          # URL pattern of an open conversation (for --continue)
    selectors: dict | None
    verified: str = ""    # when the selectors were last checked on the live site
    has_library: bool = False  # --find/--read/--list/--projects (chats.py)
    first_token_timeout: int = 90  # seconds for the reply to start appearing
    upload: dict | None = None     # how to attach images (see the module docstring)
    reply_root: str = ""           # one whole reply, for its images (default: assistant)

    def in_chat(self, url):
        return bool(re.search(self.chat_re, url or ""))

    def owns(self, url):
        host = re.sub(r"^https?://([^/]+).*$", r"\1", url or "")
        return host in self.hosts


PROVIDERS = {p.name: p for p in (
    Provider(
        name="chatgpt", label="ChatGPT", url="https://chatgpt.com/",
        hosts=("chatgpt.com",), chat_re=r"/c/[0-9a-f-]{20,}",
        # The "Dil" renderer. "Stop"/"Send" are aria-labels (English UI).
        selectors={
            "prompt": 'form [role="textbox"][contenteditable="true"]',
            "send": 'form button[type="submit"]',
            "stop": 'form button[aria-label="Stop"]',
            "assistant": '[data-markdown-text-style="assistant-message"]',
            "login": '[data-testid="login-button"], button:has-text("Log in")',
        },
        verified="2026-11-12", has_library=True,
        # three hidden file inputs; this one takes several images (verified 2026-11-19)
        upload={"input": 'input[type="file"][accept="image/*"][multiple]',
                "attached": 'button[aria-label="Remove {name}"]'},
        # one turn; a generated image sits in it, outside the text element (verified 2026-11-19)
        reply_root="[data-turn-key]",
    ),
    Provider(
        name="gemini", label="Gemini", url="https://gemini.google.com/app",
        hosts=("gemini.google.com",), chat_re=r"/app/[0-9a-f]{8,}",
        # Redesigned by 2026-12-20 (was Angular + a Quill editor): atomic CSS classes, so match
        # roles/aria-labels/data-testids only. A turn = section[aria-label="You"] then
        # section[aria-label="Gemini"] (later turns "Gemini (turn 2)", hence ^=): body div, then
        # the toolbar. "Gemini Auto" may pick a thinking model: ~60 s to the first words.
        selectors={
            "prompt": '[contenteditable="true"][role="textbox"][aria-label="Ask Gemini"]',
            "send": 'button[aria-label="Send message"]',
            "stop": 'button[aria-label="Stop response"]',
            "assistant": 'section[aria-label^="Gemini"] > div:first-child',
            "login": 'a[href*="accounts.google.com/ServiceLogin"]',
        },
        verified="2026-12-20", first_token_timeout=180,
        # a plain image input sits in the page again; the chip is "Remove <name>" (2026-12-20)
        upload={"input": 'input[type="file"][accept="image/*"]',
                "attached": 'button[aria-label="Remove {name}"]'},
        reply_root='section[aria-label^="Gemini"]',
    ),
    Provider(
        name="grok", label="Grok", url="https://grok.com/",
        hosts=("grok.com",), chat_re=r"/c/[0-9a-f-]{20,}",
        # Code blocks are "code cards" (div[data-markdown-code]: header with
        # <bdi>language</bdi> + copy button, then <pre>) — handled in
        # HTML_TO_MD. `blocked` = the free-tier notice, which replaces the reply.
        # 2026-12-20: generated classes now (grok-xxxx), and the body lost its
        # .response-content-markdown class: assistant-message = h2 "Grok", the trace slot
        # (has a data-testid), the body div (no data-testid), then a section.
        selectors={
            "prompt": '.ProseMirror[contenteditable="true"][role="textbox"]',
            "send": 'button[data-testid="chat-submit"], button[type="submit"][aria-label="Send"]',
            "stop": 'button[aria-label="Stop"]',
            "assistant": '[data-testid="assistant-message"] > div:not([data-testid])',
            "blocked": '[data-testid="usage-limit-notice"]',
            "login": 'a[href*="sign-in"], a[href*="/login"]',
        },
        verified="2026-12-20",
        upload={"input": '[data-testid="drop-ui"] input[type="file"], input[type="file"]',
                "attached": '[data-testid="attachment-chips"] img[alt="{name}"], button[aria-label="Remove {name}"]'},
        reply_root='[data-testid="assistant-message"]',
    ),
)}


def get(name):
    try:
        return PROVIDERS[name]
    except KeyError:
        raise ValueError(f"unknown provider {name!r}; known: "
                         + ", ".join(PROVIDERS)) from None
