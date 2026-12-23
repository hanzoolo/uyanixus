#!/usr/bin/env python3
"""AI bridge worker: drive a dedicated Chrome to answer files.

    bridge.py watch               run the worker: inbox -> web chat -> outbox
    bridge.py login [provider]    open the profile to sign in (chatgpt|gemini|grok)
    bridge.py check [provider]    report whether each page selector matches now
    bridge.py doctor [sites] [--fix] [--json]   check service → Chrome → each site; fix what's safe

How it works: Chrome runs with its own profile folder and a DevTools port on
127.0.0.1. Playwright attaches to that real Chrome over CDP (it does not use
its own bundled Chromium), so the session looks like a normal browser and the
logins persist in the profile folder. Each provider gets its own tab.
Page-specific selectors live in providers.py.
"""

import argparse
import base64
import hashlib
import json
import os
import logging
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

import chats
import protocol as P
import providers

CHATGPT_URL = "https://chatgpt.com/"
SERVICE = "ai-bridge"           # systemd --user unit that runs `watch`
WINDOW_CLASS = "ai-bridge"      # Wayland app_id; Hyprland parks it on special:bridge

STABLE_SECONDS = 2.0      # reply text unchanged this long (and no stop button) = done
FIRST_TOKEN_TIMEOUT = 90  # seconds for the reply bubble to appear at all
DEFAULT_TIMEOUT = 300     # seconds for the whole reply

log = logging.getLogger("bridge")

# Converts the rendered reply DOM back into Markdown. innerText alone loses
# code fences, list markers and headings, which matter when the reply is code.
HTML_TO_MD = r"""
(root) => {
  const SKIP = new Set(['BUTTON', 'SVG', 'STYLE', 'SCRIPT', 'svg']);
  const kids = (n, d) => Array.from(n.childNodes).map(c => conv(c, d)).join('');
  function list(n, d) {
    const ordered = n.tagName === 'OL';
    let i = parseInt(n.getAttribute('start') || '1', 10);
    // Gemini (2026-12 redesign) draws the marker itself: <li><div>"1."|<svg></div><div>body</div>.
    const isMark = c => c.tagName === 'DIV' && c.nextElementSibling && !c.querySelector('img') &&
      /^\s*(\d+[.)]|[•·◦▪-])?\s*$/.test(c.textContent);
    const items = Array.from(n.children).filter(c => c.tagName === 'LI').map(li => {
      const mark = ordered ? `${i++}. ` : '- ';
      const first = li.firstElementChild;
      const parts = first && isMark(first) ? Array.from(li.childNodes).filter(c => c !== first) : null;
      const body = (parts ? parts.map(c => conv(c, d + 1)).join('') : kids(li, d + 1))
        .replace(/\n{2,}/g, '\n').trim();
      return mark + body.replace(/\n/g, '\n' + ' '.repeat(mark.length));
    });
    return '\n' + items.join('\n') + '\n\n';
  }
  function table(n) {
    const rows = Array.from(n.querySelectorAll('tr')).map(tr =>
      '| ' + Array.from(tr.children).map(c => c.innerText.trim().replace(/\|/g, '\\|')).join(' | ') + ' |');
    if (!rows.length) return '';
    const cols = n.querySelector('tr').children.length;
    rows.splice(1, 0, '|' + ' --- |'.repeat(cols));
    return '\n' + rows.join('\n') + '\n\n';
  }
  function conv(n, d) {
    if (n.nodeType === 3) return n.textContent;
    if (n.nodeType !== 1 || SKIP.has(n.tagName)) return '';
    // Chrome around replies: screen-reader labels, Gemini's code-block header
    // ("Python" + copy button) and table export footer.
    if (n.matches('.cdk-visually-hidden, .sr-only, [data-no-copy], .code-block-decoration, .table-footer')) return '';
    if (n.hasAttribute('data-markdown-rule')) return '\n---\n\n';  // Grok's <hr>
    const cls = n.classList;
    if (n.dataset.codeBlock === 'true') {
      // Dil code block: [header: icon, "Python" label, controls] [code body]
      const [head, body] = n.children;
      const label = head && [...head.children].find(c => c.tagName === 'DIV' && !c.querySelector('button'));
      const lang = label ? label.textContent.trim().toLowerCase().replace(/\s+/g, '-') : '';
      const code = (body || n).innerText.replace(/\n+$/, '');
      return '\n```' + lang + '\n' + code + '\n```\n\n';
    }
    if (n.getAttribute('data-testid') === 'code-block') {
      // Gemini (2026-12): [header: <span>Python</span>, download/copy buttons] [... <pre><code>]
      const head = n.firstElementChild;
      const label = head && head.querySelector(':scope > span');
      const lang = label ? label.textContent.trim().toLowerCase().replace(/\s+/g, '-') : '';
      const pre = n.querySelector('pre');
      const code = (pre || n).textContent.replace(/\n+$/, '');
      return '\n```' + lang + '\n' + code + '\n```\n\n';
    }
    if (n.hasAttribute('data-markdown-code')) {
      // Grok code card: [header: icon, <bdi>Python</bdi>, copy button] <pre><code>
      // (no language- class on <code>; the label is the only language source)
      const pre = n.querySelector('pre');
      const label = n.querySelector('bdi');
      const lang = label ? label.textContent.trim().toLowerCase().replace(/\s+/g, '-') : '';
      const code = (pre || n).textContent.replace(/\n+$/, '');
      return '\n```' + lang + '\n' + code + '\n```\n\n';
    }
    const attrs = n.getAttributeNames();
    if (attrs.some(a => /^data-d-default-(strong|bold)/.test(a))) return '**' + kids(n, d) + '**';
    if (attrs.some(a => /^data-d-default-(em|italic)/.test(a))) return '*' + kids(n, d) + '*';
    if (cls.contains('katex')) {
      const tex = n.querySelector('annotation[encoding="application/x-tex"]');
      return tex ? (n.closest('.katex-display') ? `\n$$${tex.textContent}$$\n` : `$${tex.textContent}$`) : n.innerText;
    }
    switch (n.tagName) {
      case 'PRE': {
        const code = n.querySelector('code') || n;
        const m = (code.className || '').match(/language-([\w+#.-]+)/);
        // Gemini puts the language in a header next to the <pre>, not on <code>.
        const deco = n.closest('code-block, .code-block');
        const label = deco && deco.querySelector('.code-block-decoration');
        const lang = m ? m[1] : label ? label.textContent.trim().split(/\s/)[0].toLowerCase() : '';
        return '\n```' + lang + '\n' + code.textContent.replace(/\n$/, '') + '\n```\n\n';
      }
      case 'CODE': return '`' + n.textContent + '`';
      case 'H1': case 'H2': case 'H3': case 'H4': case 'H5': case 'H6':
        return '\n' + '#'.repeat(+n.tagName[1]) + ' ' + kids(n, d).trim() + '\n\n';
      case 'P': return kids(n, d) + '\n\n';
      case 'BR': return '\n';
      case 'HR': return '\n---\n\n';
      case 'STRONG': case 'B': return '**' + kids(n, d) + '**';
      case 'EM': case 'I': return '*' + kids(n, d) + '*';
      case 'DEL': case 'S': return '~~' + kids(n, d) + '~~';
      case 'A': {
        const t = kids(n, d), h = n.getAttribute('href');
        return h && h !== t ? `[${t}](${h})` : t;
      }
      case 'UL': case 'OL': return list(n, d);
      case 'BLOCKQUOTE':
        return '\n' + kids(n, d).trim().split('\n').map(l => '> ' + l).join('\n') + '\n\n';
      case 'TABLE': return table(n);
      default: return kids(n, d);
    }
  }
  return conv(root, 0).replace(/\n{3,}/g, '\n\n').trim();
}
"""


# Runs inside the logged-in chatgpt.com tab: fetches with the page's own
# session token. The token never leaves the page — only response bodies do.
# The token is reused for 5 minutes (each session fetch costs ~0.4 s) and
# refreshed once on a 401.
API_JS = r"""
async (path) => {
  const token = async (fresh) => {
    const c = window.__bridgeTok;
    if (!fresh && c && Date.now() - c.at < 300000) return c.tok;
    const s = await fetch('/api/auth/session').then(r => r.ok ? r.json() : {}).catch(() => ({}));
    window.__bridgeTok = s.accessToken ? {tok: s.accessToken, at: Date.now()} : null;
    return s.accessToken;
  };
  for (const fresh of [false, true]) {
    const tok = await token(fresh);
    if (!tok) return {status: 401, body: null};
    const r = await fetch(path, {headers: {Authorization: 'Bearer ' + tok}});
    if (r.status === 401 && !fresh) continue;
    let body = null;
    try { body = await r.json(); } catch (e) {}
    return {status: r.status, body};
  }
}
"""


class BridgeError(Exception):
    """A failure to report in the outbox as status: error."""


def api(page, path):
    """GET a ChatGPT web-app endpoint from inside the page; return its JSON."""
    if not page.url.startswith(CHATGPT_URL):
        page.goto(CHATGPT_URL, wait_until="domcontentloaded")
    res = page.evaluate(API_JS, path)
    status, body = res["status"], res["body"]
    if status in (401, 403):
        raise BridgeError("Not logged in to ChatGPT (API said %d). Stop the "
                          "worker and run: bridge.py login" % status)
    if status == 404:
        detail = (body or {}).get("detail")
        msg = detail.get("message") if isinstance(detail, dict) else detail
        raise BridgeError(f"Not found: {msg or path}")
    if status != 200 or not isinstance(body, dict):
        raise BridgeError(f"ChatGPT API returned {status} for {path.split('?')[0]}")
    return body


# --------------------------------------------------------------------------
# Chrome
# --------------------------------------------------------------------------

def chrome_binary():
    for name in ("google-chrome-stable", "google-chrome", "chromium"):
        path = shutil.which(name)
        if path:
            return path
    sys.exit("Google Chrome not found in PATH")


def cdp_up():
    try:
        with socket.create_connection(("127.0.0.1", P.CDP_PORT), timeout=0.5):
            pass
        with urllib.request.urlopen(
                f"http://127.0.0.1:{P.CDP_PORT}/json/version", timeout=2) as r:
            json.load(r)
        return True
    except OSError:
        return False
    except ValueError:
        return False


def launch_chrome(with_cdp, url=None):
    """Start Chrome on the dedicated profile, detached from this process."""
    P.PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    args = [chrome_binary(), f"--user-data-dir={P.PROFILE}",
            "--no-first-run", "--no-default-browser-check"]
    if with_cdp:
        # Only the worker's Chrome gets the class Hyprland hides; the sign-in
        # window (no DevTools port) must open where you can see it.
        args += [f"--class={WINDOW_CLASS}", f"--remote-debugging-port={P.CDP_PORT}",
                 "--remote-debugging-address=127.0.0.1"]
    if url:
        args.append(url)
    log.info("starting Chrome%s", " with DevTools port" if with_cdp else "")
    _children.append(subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, start_new_session=True))


# Chromes this process started. A closed one stays a zombie until it is reaped,
# and a zombie still passes os.kill(pid, 0), which made a closed Chrome look alive.
_children = []


def reap_chrome():
    _children[:] = [p for p in _children if p.poll() is None]


def profile_in_use():
    """True if a live Chrome owns the profile (SingletonLock -> host-pid)."""
    lock = P.PROFILE / "SingletonLock"
    try:
        pid = int(os.readlink(lock).rsplit("-", 1)[1])
    except (OSError, ValueError, IndexError):
        return False
    reap_chrome()
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False  # stale lock from a crash; Chrome clears it itself
    except PermissionError:
        pass
    try:
        with open(f"/proc/{pid}/stat") as f:
            if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                return False  # exited, not yet reaped by its parent
    except (OSError, IndexError):
        pass
    return True


def ensure_chrome():
    # A Chrome that is closing keeps the profile lock for a few seconds after its
    # DevTools port is gone, so wait for it before taking it for the login window.
    for _ in range(20):
        if cdp_up():
            return
        if not profile_in_use():
            break
        time.sleep(0.5)
    else:
        # A Chrome still owns the profile but has no DevTools port (e.g. the
        # login window). Launching again would just open a tab in it.
        raise SystemExit(
            "The bridge's Chrome is open without the DevTools port (probably "
            "from `bridge.py login`). Close that Chrome window and retry.")
    launch_chrome(with_cdp=True)
    for _ in range(60):
        if cdp_up():
            return
        time.sleep(0.5)
    raise SystemExit(f"Chrome did not open DevTools on port {P.CDP_PORT}")


# --------------------------------------------------------------------------
# Page work
# --------------------------------------------------------------------------

def provider_page(context, prov):
    """This provider's tab in the bridge Chrome (opened on first use)."""
    for page in context.pages:
        if prov.owns(page.url):
            return page
    blank = [p for p in context.pages if p.url in ("about:blank", "chrome://newtab/")]
    page = blank[0] if blank else context.new_page()
    page.goto(prov.url, wait_until="domcontentloaded")
    return page


def diagnose(page, prov):
    """Explain why the prompt box is missing."""
    title = (page.title() or "").lower()
    if "just a moment" in title or page.locator("iframe[src*='challenges']").count():
        return (f"{prov.label}: a Cloudflare check is showing. Solve it in the "
                "bridge's Chrome (SUPER+SHIFT+A), then resend.")
    login = prov.selectors.get("login")
    if (login and page.locator(login).count()) or re.search(r"auth|login|signin", page.url):
        return (f"Not logged in to {prov.label}. Run: systemctl --user stop "
                f"ai-bridge; bridge.py login {prov.name}")
    return (f"{prov.label} prompt box not found at {page.url}. The page layout "
            f"may have changed; run `bridge.py check {prov.name}`.")


def open_chat(page, prov, url=None, keep_conversation=False):
    """Go to `url` (a chat or project page), stay in the current chat, or
    open a fresh chat; then wait for the input box."""
    if url:
        page.goto(url, wait_until="domcontentloaded")
    elif not (keep_conversation and prov.in_chat(page.url)):
        page.goto(prov.url, wait_until="domcontentloaded")
    try:
        page.locator(prov.selectors["prompt"]).first.wait_for(state="visible", timeout=30_000)
        return
    except Exception:
        why = diagnose(page, prov)
    # Self-heal (2026-12-20): a page that loaded wrong (a stuck spinner, a half-drawn app)
    # usually comes right on a reload. Nothing has been sent yet, so one reload is safe.
    # A login page or a Cloudflare check won't, so those go straight back to the user.
    if P.classify(why) != "page":
        raise BridgeError(why)
    log.info("%s: prompt box missing; reloading once", prov.name)
    try:
        page.reload(wait_until="domcontentloaded")
        page.locator(prov.selectors["prompt"]).first.wait_for(state="visible", timeout=20_000)
    except Exception:
        raise BridgeError(diagnose(page, prov)) from None


def send_prompt(page, prov, text):
    box = page.locator(prov.selectors["prompt"]).first
    box.click()
    # insert_text is one input event for the whole string: fast, keeps
    # newlines, and never triggers Enter-to-send halfway through.
    page.keyboard.insert_text(text)
    time.sleep(0.3)
    typed = box.evaluate("e => e.value !== undefined ? e.value : e.innerText")
    if not (typed or "").strip():
        raise BridgeError(f"Prompt text did not reach the {prov.label} input box.")
    send = page.locator(prov.selectors["send"]).first
    try:
        send.wait_for(state="visible", timeout=10_000)
        send.click()
    except Exception:
        log.warning("send button not found; pressing Enter instead")
        box.press("Enter")


# --------------------------------------------------------------------------
# Images (2026-11-19): attach before typing; keep the ones a reply brings back
# --------------------------------------------------------------------------

UPLOAD_TIMEOUT = 60       # seconds for the site to show every attached file
EMPTY_REPLY_QUIET = 30.0  # an empty reply with no picture is "done" only after this long

# The images in one reply element, once loaded (icons and avatars are skipped by size).
REPLY_IMAGES_JS = r"""
(root) => Array.from(root.querySelectorAll('img'))
  .filter(i => i.complete && i.naturalWidth >= 128 && i.naturalHeight >= 128)
  .map(i => i.currentSrc || i.src)
"""
IMAGES_LOADING_JS = r"""
(root) => Array.from(root.querySelectorAll('img')).some(i => !i.complete)
"""
# A blob: image from inside the page. Gemini's generated images are blob: URLs that a
# fetch can't read back ("Failed to fetch", 2026-11-19); drawing the loaded <img> onto a
# canvas works, so that's the fallback.
BLOB_JS = r"""
async (src) => {
  try {
    const b = await fetch(src).then(r => r.blob());
    const data = await new Promise(ok => { const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.readAsDataURL(b); });
    return {type: b.type, data: data.split(',', 2)[1]};
  } catch (e) {
    const img = Array.from(document.images).find(i => (i.currentSrc || i.src) === src);
    if (!img) throw e;
    const c = document.createElement('canvas');
    c.width = img.naturalWidth; c.height = img.naturalHeight;
    c.getContext('2d').drawImage(img, 0, 0);
    return {type: 'image/png', data: c.toDataURL('image/png').split(',', 2)[1]};
  }
}
"""


def attach_images(page, prov, paths):
    """Attach `paths` the way the site's own button does, and wait until each one shows."""
    if not paths:
        return
    up = prov.upload
    if not up:
        raise BridgeError(f"{prov.label} can't take images through the bridge yet.")
    counter = page.locator(up["count"]) if up.get("count") else None
    before = counter.count() if counter is not None else 0
    try:
        if up.get("input"):
            page.locator(up["input"]).first.set_input_files(paths, timeout=10_000)
        else:
            page.locator(up["open"]).first.click(timeout=10_000)
            with page.expect_file_chooser(timeout=10_000) as fc:
                page.locator(up["chooser"]).first.click(timeout=10_000)
            fc.value.set_files(paths)
    except Exception as e:
        raise BridgeError(f"Couldn't attach the image(s) on {prov.label}: {e}") from None
    deadline = time.monotonic() + UPLOAD_TIMEOUT
    while time.monotonic() < deadline:
        if counter is not None:
            ready = counter.count() >= before + len(paths)
        else:
            ready = all(page.locator(up["attached"].format(name=os.path.basename(p))).count()
                        for p in paths)
        if ready:
            time.sleep(1.0)       # the site finishes its upload behind the preview
            return
        time.sleep(0.5)
    raise BridgeError(f"{prov.label} didn't show the attached image(s) within {UPLOAD_TIMEOUT} s.")


def save_image(data, mime, stem):
    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
           "image/gif": ".gif"}.get((mime or "").split(";")[0].strip(), ".png")
    P.IMAGES.mkdir(parents=True, exist_ok=True)
    path = P.IMAGES / f"{stem}{ext}"
    path.write_bytes(data)
    return str(path)


def fetch_image(page, src):
    """(bytes, mime) of an image the page shows: blobs inside the page, URLs with its cookies."""
    if src.startswith(("blob:", "data:")):
        r = page.evaluate(BLOB_JS, src)
        return base64.b64decode(r["data"]), r.get("type")
    resp = page.context.request.get(src, timeout=30_000)
    if not resp.ok:
        raise BridgeError(f"image download failed ({resp.status})")
    return resp.body(), resp.headers.get("content-type")


def reply_has_image(page, prov):
    """Does the newest reply show a loaded picture yet? (ChatGPT's generated image sits in the
    reply's turn, not in its text element, so look at the whole last turn there.)"""
    sel = prov.reply_root or prov.selectors["assistant"]
    try:
        root = page.locator(sel)
        return bool(root.count() and root.last.evaluate(REPLY_IMAGES_JS, timeout=3000))
    except Exception:
        return False


def dom_reply_images(page, prov, stem):
    """Save the images in the newest reply (Gemini, Grok); returns their paths."""
    root = page.locator(prov.reply_root or prov.selectors["assistant"])
    if not root.count():
        return []
    last = root.last
    for _ in range(30):                               # generated images load after the text
        try:
            if not last.evaluate(IMAGES_LOADING_JS, timeout=3000):
                break
        except Exception:
            break
        time.sleep(0.5)
    try:
        srcs = last.evaluate(REPLY_IMAGES_JS, timeout=3000)
    except Exception:
        return []
    out = []
    for n, src in enumerate(dict.fromkeys(srcs), 1):
        try:
            data, mime = fetch_image(page, src)
            out.append(save_image(data, mime, f"{stem}-{n}"))
        except Exception as e:
            log.warning("reply image %d not saved: %s", n, e)
    return out


def chatgpt_reply_images(page, conv, cid, stem):
    """Save the images in ChatGPT's newest reply (from the conversation already fetched)."""
    out = []
    for n, fid in enumerate(chats.last_reply_images(conv), 1):
        try:
            meta = api(page, f"/backend-api/files/download/{fid}?conversation_id={cid}&inline=false")
            url = meta.get("download_url")
            if not url:
                raise BridgeError("no download_url")
            data, mime = fetch_image(page, url)
            out.append(save_image(data, mime, f"{stem}-{n}"))
        except Exception as e:
            log.warning("ChatGPT image %d not saved: %s", n, e)
    return out


def confirm_sent(page, prov, before_count, before_blocked=0):
    """Send again if the prompt is still in the box: no reply started and the text was
    not taken. Seen on Gemini (2026-11-18) right after Chrome restarted: the first
    click landed before the page was ready. Every site empties the box on send, so a
    full box means nothing went out and a second click cannot double-post."""
    box = page.locator(prov.selectors["prompt"]).first
    assistant = page.locator(prov.selectors["assistant"])
    for _ in range(10):  # 5 s: every site empties the box the moment it takes a prompt
        if assistant.count() > before_count or blocked_count(page, prov) > before_blocked:
            return  # a reply, or the site's own refusal (wait_for_reply reports it)
        try:
            left = box.evaluate("e => e.value !== undefined ? e.value : e.innerText",
                                timeout=2000)
        except Exception:
            return  # the box went away: the page moved on to the chat
        if not (left or "").strip():
            return
        time.sleep(0.5)
    log.warning("prompt still in the %s box after 5 s; sending again", prov.label)
    send = page.locator(prov.selectors["send"]).first
    try:
        send.click(timeout=5000)
    except Exception:
        box.press("Enter")


def reply_text(page, prov):
    """Current text of the newest reply, or "" if there is none right now.
    Never waits: a reply element can vanish mid-poll (Grok swaps its
    placeholder for a usage-limit notice), and Playwright would otherwise
    auto-wait 30 s for it to come back."""
    from playwright.sync_api import Error as PWError
    loc = page.locator(prov.selectors["assistant"])
    if not loc.count():
        return ""
    try:
        return loc.last.evaluate(HTML_TO_MD, timeout=3000)
    except PWError:
        return ""


def check_blocked(page, prov, before_blocked):
    """Raise with the site's own words if it showed a 'blocked' notice."""
    if blocked_count(page, prov) > before_blocked:
        notice = page.locator(prov.selectors["blocked"]).last.inner_text(timeout=3000)
        notice = " ".join(line.strip() for line in notice.splitlines()
                          if line.strip() and line.strip() != "Upgrade")
        raise BridgeError(f"{prov.label} refused: {notice}")


def blocked_count(page, prov):
    sel = prov.selectors.get("blocked")
    return page.locator(sel).count() if sel else 0


def wait_for_reply(page, prov, before_count, timeout, before_blocked=0):
    """Return (status, text). Done = stop button gone + text stable."""
    start = time.monotonic()
    first_wait = min(timeout, prov.first_token_timeout)
    assistant = page.locator(prov.selectors["assistant"])
    while assistant.count() <= before_count:
        check_blocked(page, prov, before_blocked)
        if time.monotonic() - start > first_wait:
            if first_wait < prov.first_token_timeout:
                return "timeout", ""
            raise BridgeError(f"{prov.label} did not start a reply (no new message "
                              f"after {first_wait}s).")
        time.sleep(0.5)

    last, stable_since = None, time.monotonic()
    while True:
        check_blocked(page, prov, before_blocked)
        text = reply_text(page, prov)
        now = time.monotonic()
        if text != last:
            last, stable_since = text, now
        generating = page.locator(prov.selectors["stop"]).count() > 0
        if text and not generating and now - stable_since >= STABLE_SECONDS:
            return "ok", text
        # An image-only reply (image generation) has no text. It counts as done only once it
        # shows a picture, or after a long quiet: a thinking model can be silent for a while
        # with no text yet, and must not be cut off (review fix, 2026-11-19).
        if not text and not generating and (
                (now - stable_since >= 6.0 and reply_has_image(page, prov))
                or now - stable_since >= EMPTY_REPLY_QUIET):
            return "ok", text
        if now - start > timeout:
            return "timeout", text or ""
        time.sleep(0.5)


def target_url(lib, prov, f):
    """Where a job points: explicit URL, a found chat, a project (ChatGPT)."""
    if f.get("url"):
        if not prov.owns(str(f["url"])):
            raise BridgeError(f"Not a {prov.label} URL: {f['url']}")
        return f["url"]
    if f.get("find"):
        return lib.find(f["find"], f.get("project"))["url"]
    if f.get("project"):
        return lib.project(f["project"])["url"]
    return None


def do_send(page, prov, lib, f, prompt):
    """Returns (status, text, extra outbox fields)."""
    timeout = int(f.get("timeout", DEFAULT_TIMEOUT))
    open_chat(page, prov, target_url(lib, prov, f), bool(f.get("continue")))
    before = page.locator(prov.selectors["assistant"]).count()
    before_blocked = blocked_count(page, prov)
    try:
        images = P.check_images(f.get("images")) if f.get("images") else []
    except ValueError as e:
        raise BridgeError(str(e)) from None
    attach_images(page, prov, images)
    send_prompt(page, prov, prompt)
    confirm_sent(page, prov, before, before_blocked)
    status, text = wait_for_reply(page, prov, before, timeout, before_blocked)
    cid = chats.conv_id_from_url(page.url) if prov.has_library else None
    conv = None
    if status == "ok" and cid:
        # The API has ChatGPT's own Markdown; the DOM conversion is the fallback. One fetch
        # serves the text and the images (review fix: it used to fetch twice).
        try:
            conv = lib.conversation(cid)
            exact = chats.last_assistant_text(conv)
            if exact:
                text = exact
        except BridgeError as e:
            log.warning("reply via API failed (%s); using page text", e)
    got = []
    if status == "ok":
        stem = time.strftime("%Y%m%d-%H%M%S-") + str(f.get("id", "x"))[:6]
        got = chatgpt_reply_images(page, conv, cid, stem) if (cid and conv is not None) else \
            dom_reply_images(page, prov, stem)
        if got:
            text = (text.replace("[image]", "").strip() + "\n\n"
                    + "\n".join(f"![image]({p})" for p in got)).strip()
    extra = {"url": page.url, "provider": prov.name}
    if got:
        extra["images"] = got
    return status, text, extra


def do_read(page, lib, f):
    if f.get("project") and not (f.get("url") or f.get("find")):
        raise BridgeError("--read with --project also needs --find TITLE "
                          "(or use --list --project to see its chats).")
    url = (target_url(lib, providers.get("chatgpt"), f)
           if (f.get("url") or f.get("find")) else page.url)
    cid = chats.conv_id_from_url(url)
    if not cid:
        raise BridgeError("No conversation to read: give --url or --find.")
    return "ok", lib.transcript(cid, int(f["last"]) if f.get("last") else None), {}


def do_list(page, lib, f):
    limit = int(f.get("limit", 30))
    if f.get("project"):
        p = lib.project(f["project"])
        items, title = lib.project_chats(p, limit), f"Chats in project {p['name']}"
    else:
        items, title = lib.recent(limit), "Recent chats"
    lines = [f"# {title} ({len(items)})", ""] + [f"- {chats.line(i)}" for i in items]
    return "ok", "\n".join(lines), {}


def do_projects(page, lib, f):
    items = lib.projects()
    lines = [f"# Projects ({len(items)})", ""] + [f"- {i['name']} · {i['url']}" for i in items]
    return "ok", "\n".join(lines), {}


LIBRARY_ACTIONS = {"read": do_read, "list": do_list, "projects": do_projects}

_CACHE = {}  # lives as long as the worker: project list (see chats.Library)


def job_provider(f):
    """Validate a job's provider and action before touching the browser."""
    try:
        prov = providers.get(f.get("provider", "chatgpt"))
    except ValueError as e:
        raise BridgeError(str(e)) from None
    action = f.get("action", "send")
    if action != "send" and action not in LIBRARY_ACTIONS:
        raise BridgeError(f"Unknown action {action!r}")
    if action != "send" or f.get("find") or f.get("project"):
        if not prov.has_library:
            raise BridgeError(f"--{action if action != 'send' else 'find/--project'} "
                              f"only works with ChatGPT so far, not {prov.label}.")
    if prov.selectors is None:
        raise BridgeError(
            f"{prov.label} isn't set up yet. Sign in once with "
            f"`bridge.py login {prov.name}` (stop the service first); then its "
            "page selectors need to be filled in providers.py.")
    return prov, action


def run_job(page, prov, action, f, prompt):
    lib = chats.Library(lambda path: api(page, path), cache=_CACHE) if prov.has_library else None
    if action == "send":
        return do_send(page, prov, lib, f, prompt)
    return LIBRARY_ACTIONS[action](page, lib, f)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def answered_already():
    """Outbox newer than inbox = the inbox request was handled. This holds even
    when the inbox can't be parsed (e.g. an old header format after an
    upgrade), which an id comparison alone would treat as a fresh request."""
    try:
        return P.OUTBOX.stat().st_mtime_ns >= P.INBOX.stat().st_mtime_ns
    except FileNotFoundError:
        return False


def next_job(done_id):
    if answered_already():
        return None
    msg = P.read(P.INBOX)
    if msg is None:
        return None
    fields, body = msg
    if not body.strip() and fields.get("action", "send") == "send":
        return None
    if "id" not in fields:
        # Hand-written inbox with no header: identify it by content + mtime.
        digest = hashlib.sha1(body.encode()).hexdigest()[:12]
        fields["id"] = f"manual-{digest}-{int(P.INBOX.stat().st_mtime)}"
    if fields["id"] == done_id:
        return None
    return fields, body.strip()


# Problems that say something about the site itself; others (a chat --find didn't match,
# a bridge bug, a long answer timing out) leave its health alone.
SITE_PROBLEMS = {"chrome", "cloudflare", "login", "refused", "page"}


def note_health(fields, status, problem, text):
    """After a job: what it tells about its site, for the app's dots (never prompt text)."""
    site = fields.get("provider", "chatgpt")
    try:
        if status == "ok":
            P.record_health(site, "ok", "", "Answered normally.")
        elif status == "error" and problem in SITE_PROBLEMS:
            P.record_health(site, "refused" if problem == "refused" else "error", problem,
                            text.strip().splitlines()[0] if text.strip() else problem)
    except OSError as e:
        log.warning("couldn't write %s: %s", P.HEALTH, e)


def cmd_watch(_args):
    lock = P.take_worker_lock()
    if lock is None:
        sys.exit("Another bridge worker is already running.")
    from playwright.sync_api import sync_playwright, Error as PWError

    # Don't re-answer the request that was already answered before a restart.
    done = P.read(P.OUTBOX)
    done_id = done[0].get("id") if done else None

    with sync_playwright() as pw:
        browser, pages = None, {}  # provider name -> its tab
        log.info("watching %s", P.INBOX)
        while True:
            job = next_job(done_id)
            if job is None:
                time.sleep(1)
                continue
            fields, prompt = job
            jid = fields["id"]
            # Log the action and target kind only, never prompt text or titles.
            target = next((k for k in ("url", "find", "project", "continue")
                           if fields.get(k)), "new")
            log.info("job %s: %s %s → %s, %d chars, %d image(s)", jid, fields.get("provider", "chatgpt"),
                     fields.get("action", "send"), target, len(prompt), len(fields.get("images") or []))
            extra = {}
            try:
                prov, action = job_provider(fields)
                for attempt in (1, 2):
                    try:
                        # is_connected() stays True for a while after Chrome is closed or
                        # crashes between jobs, so also check the DevTools port itself.
                        if browser is None or not browser.is_connected() or not cdp_up():
                            ensure_chrome()
                            browser = pw.chromium.connect_over_cdp(
                                f"http://127.0.0.1:{P.CDP_PORT}")
                            pages = {}
                        page = pages.get(prov.name)
                        if page is None or page.is_closed():
                            page = pages[prov.name] = provider_page(browser.contexts[0], prov)
                        break
                    except PWError:
                        # Nothing has been sent yet, so reconnecting once is safe.
                        if attempt == 2:
                            raise
                        log.info("job %s: browser gone before sending; reconnecting", jid)
                        browser, pages = None, {}
                status, text, extra = run_job(page, prov, action, fields, prompt)
            except chats.Ambiguous as e:
                status, text = "ambiguous", e.report()
            except BridgeError as e:
                status, text = "error", str(e)
            except PWError as e:
                # Browser closed or page navigated away mid-job: reconnect next time.
                status, text = "error", f"Browser automation failed: {e}"
                browser, pages = None, {}
            except Exception as e:  # never let one bad job kill the worker
                log.exception("job %s crashed", jid)
                status, text = "error", f"Bridge bug: {type(e).__name__}: {e}"
            problem = P.classify(text) if status == "error" else ""
            log.info("job %s: %s%s, %d chars", jid, status, f" ({problem})" if problem else "", len(text))
            # before the outbox: once `ask` has its answer, health.json already says it
            note_health(fields, status, problem, text)
            P.write_atomic(P.OUTBOX, P.render(
                {"id": jid, "status": status, **extra}, text))
            done_id = jid


def cmd_login(args):
    prov = providers.get(args.provider)
    if P.worker_running():
        sys.exit(f"Stop the worker first:  systemctl --user stop {SERVICE}\n"
                 "(or Ctrl+C if you started `bridge.py watch` by hand)")
    if cdp_up() or profile_in_use():
        sys.exit("The bridge's Chrome is already running. Close it, then rerun.")
    # No DevTools port while signing in: the page sees a completely ordinary
    # Chrome, which sign-in pages (Google's especially) are pickier about.
    launch_chrome(with_cdp=False, url=prov.url)
    print(f"Chrome opened on the bridge profile at {prov.url}\n"
          f"Sign in to {prov.label} there, then close that Chrome window and run:\n"
          f"  systemctl --user start {SERVICE}\n"
          "The login stays in", P.PROFILE)


def cmd_open(args):
    """Only make sure the worker's Chrome is up: no Playwright, no page work, so it can't
    get in the way of a running job. The worker connects to it on its next job."""
    ensure_chrome()


def cmd_check(args):
    from playwright.sync_api import sync_playwright
    prov = providers.get(args.provider)
    ensure_chrome()
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{P.CDP_PORT}")
        page = provider_page(browser.contexts[0], prov)
        page.wait_for_load_state("domcontentloaded")
        time.sleep(2)
        print("url:  ", page.url)
        print("title:", page.title())
        if prov.selectors is None:
            print(f"\n{prov.label} has no selectors yet (not set up).")
            return
        print(f"selectors (verified {prov.verified or 'never'}):")
        print(selector_report(page, prov))
        if not page.locator(prov.selectors["prompt"]).count():
            print("\n" + diagnose(page, prov))
        if not prov.has_library:
            return
        print("\nweb-app API:")
        for name, path in (("recent", "/backend-api/conversations?offset=0&limit=1&order=updated"),
                           ("projects", "/backend-api/gizmos/snorlax/sidebar?conversations_per_gizmo=0"),
                           ("search", "/backend-api/conversations/search?query=test&cursor=")):
            try:
                api(page, path)
                print(f"  {name:10} ok")
            except BridgeError as e:
                print(f"  {name:10} FAILED: {e}")
        # No browser.close(): leaving the `with` block just detaches, and
        # Chrome (and its login) stays open.


def selector_report(page, prov):
    """One line per selector: how many elements match it now (the `check` table)."""
    return "\n".join(f"  {name:12} {page.locator(sel).count():3}  {sel}"
                     for name, sel in prov.selectors.items())


# --------------------------------------------------------------------------
# doctor (2026-12-20): check every layer and fix what is safe to fix
# --------------------------------------------------------------------------

DOCTOR_WAIT = 20                  # seconds for a site's prompt box during a check
STUCK_AFTER = DEFAULT_TIMEOUT + 60  # a request unanswered this long = the worker is stuck
EXIT_BUSY = 5


def service_state():
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", SERVICE], capture_output=True,
                           text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return r.stdout.strip() or "unknown"


def systemctl(verb):
    try:
        return subprocess.run(["systemctl", "--user", verb, SERVICE], capture_output=True,
                              timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _wait(cond, seconds, step=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


def pending_age():
    """Seconds the inbox request has waited for an answer, or None if none is waiting."""
    if not P.request_pending():
        return None
    try:
        return time.time() - P.INBOX.stat().st_mtime
    except OSError:
        return None


def drop_orphan(why):
    """Answer the inbox request nobody waits for any more (the doctor holds the client lock, so
    its asker is gone). Without this a (re)started worker would send that old prompt again, and
    drive the tabs while the doctor checks them. Returns True if there was one."""
    if not P.request_pending():
        return False
    msg = P.read(P.INBOX)
    jid = (msg[0].get("id") if msg else None) or "orphan"
    P.write_atomic(P.OUTBOX, P.render({"id": jid, "status": "error"}, f"Dropped by bridge.py doctor: {why}"))
    log.info("doctor: dropped the unanswered request %s (%s)", jid, why)
    return True


def doctor_service(fix):
    """Layer 1, the worker. Returns a result dict for "service". Call it holding the client
    lock: any request still pending is then an orphan."""
    res = {"site": "service", "status": "ok", "problem": "", "steps": [], "line": "", "action": None}
    state = service_state()
    running = P.worker_running()
    age = pending_age()
    if running and age is not None and age > STUCK_AFTER:
        if not fix:
            res.update(status="broken", problem="service",
                       line=f"The worker has sat on one request for {int(age)} s.")
            return res
        drop_orphan(f"the worker sat on it for {int(age)} s")
        systemctl("restart")
        res["steps"].append("restarted the stuck worker")
        running = _wait(P.worker_running, 20)
    elif not running:
        if not fix:
            res.update(status="broken", problem="service", line=f"ai-bridge.service is {state}.")
            return res
        if drop_orphan("the worker wasn't running"):
            res["steps"].append("dropped a request left from before")
        systemctl("restart" if state == "failed" else "start")
        res["steps"].append(f"started ai-bridge.service (it was {state})")
        running = _wait(P.worker_running, 20)
    if not running:
        res.update(status="broken", problem="service",
                   line="ai-bridge.service won't stay up: journalctl --user -u ai-bridge -n 30")
    else:
        res.update(status="fixed" if res["steps"] else "ok",
                   line="The worker is running." if not res["steps"] else "The worker is running again.")
    return res


def close_chrome(browser):
    """Ask the bridge's Chrome to quit (the worker reconnects to a new one on its next job)."""
    try:
        browser.new_browser_cdp_session().send("Browser.close")
    except Exception:
        pass
    _wait(lambda: not cdp_up() and not profile_in_use(), 15)


def doctor_site(pw, prov, fix, state):
    """Layer 3, one site's page. `state` carries the CDP browser across sites (and whether
    Chrome was already restarted this run, which is done at most once)."""
    res = {"site": prov.name, "status": "ok", "problem": "", "steps": [], "line": "", "action": None}
    sel = prov.selectors["prompt"]

    def ready(page):
        try:
            page.locator(sel).first.wait_for(state="visible", timeout=DOCTOR_WAIT * 1000)
            return True
        except Exception:
            return False

    def connect():
        ensure_chrome()
        state["browser"] = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{P.CDP_PORT}")
        return state["browser"].contexts[0]

    def load(go):
        """A page load that fails (timeout, network) is a failed step, not the end of the
        check: the next step may still fix it."""
        try:
            go()
        except Exception as e:
            log.info("doctor: %s: %s", prov.name, str(e).splitlines()[0][:200])

    ctx = state["browser"].contexts[0] if state.get("browser") else connect()
    page = None
    for p in ctx.pages:                     # its tab as it is (provider_page would load it first)
        if prov.owns(p.url):
            page = p
            break
    if page is None:
        page = ctx.new_page()
        load(lambda: page.goto(prov.url, wait_until="domcontentloaded"))
    else:
        # The check itself: reload whatever the site's tab shows (a chat stays the same chat).
        load(lambda: page.reload(wait_until="domcontentloaded"))
    if ready(page):
        res["line"] = f"{prov.label} is ready."
        return res

    def give_up_or_continue(page):
        """None to keep fixing, or the final result for a problem only the user can solve."""
        why = diagnose(page, prov)
        problem = P.classify(why)
        if prov.selectors.get("blocked") and page.locator(prov.selectors["blocked"]).count():
            res.update(status="refused", problem="refused",
                       line=f"{prov.label} shows its own limit notice; wait, then try again.")
            return res
        if problem == "login":
            res.update(status="needs_you", problem="login", action="login",
                       line=f"Signed out of {prov.label}: sign in once in the bridge's Chrome.")
            return res
        if problem == "cloudflare":
            res.update(status="needs_you", problem="cloudflare", action="browser",
                       line=f"{prov.label} shows a Cloudflare check: solve it in the bridge's browser.")
            return res
        return None

    done = give_up_or_continue(page)
    if done or not fix:
        if not done:
            res.update(status="broken", problem="page", line=diagnose(page, prov))
        return res

    for what in ("opened the start page", "opened a fresh tab", "restarted the bridge's Chrome"):
        if what == "opened a fresh tab":
            try:
                page.close()
            except Exception:
                pass
            page = ctx.new_page()
            load(lambda: page.goto(prov.url, wait_until="domcontentloaded"))
        elif what == "restarted the bridge's Chrome":
            if state.get("restarted"):
                continue
            close_chrome(state["browser"])
            state["restarted"] = True
            ctx = connect()
            page = ctx.new_page()
            load(lambda: page.goto(prov.url, wait_until="domcontentloaded"))
        else:
            load(lambda: page.goto(prov.url, wait_until="domcontentloaded"))
        res["steps"].append(what)
        if ready(page):
            res.update(status="fixed", line=f"{prov.label} is ready again ({what}).")
            return res
        done = give_up_or_continue(page)
        if done:
            return res
    res.update(status="broken", problem="layout", action="copy_fix",
               line=(f"{prov.label} loads, but its prompt box isn't where providers.py looks: "
                     "the site probably changed its page. The selectors below need updating."),
               report=f"url:   {page.url}\ntitle: {page.title()}\n"
                      f"selectors (verified {prov.verified or 'never'}):\n" + selector_report(page, prov))
    return res


def run_doctor(sites, fix):
    """[results]; or {"busy": …} while a request is being answered."""
    lock = P.take_client_lock(3)
    if lock is None:
        return {"busy": True, "line": "Another request holds the bridge; check again when it's done."}
    try:
        age = pending_age()
        if P.worker_running() and age is not None and age <= STUCK_AFTER:
            return {"busy": True, "line": "The bridge is answering a request; check again when it's done."}
        out = [doctor_service(fix)]
        if out[0]["status"] == "broken":
            return out
        from playwright.sync_api import sync_playwright
        state = {}
        with sync_playwright() as pw:
            for name in sites:
                prov = providers.get(name)
                if prov.selectors is None:
                    continue
                try:
                    res = doctor_site(pw, prov, fix, state)
                except SystemExit as e:          # ensure_chrome: a sign-in Chrome holds the profile
                    res = {"site": name, "status": "needs_you", "problem": "chrome", "steps": [],
                           "action": None, "line": str(e)}
                except Exception as e:
                    res = {"site": name, "status": "broken", "problem": "chrome", "steps": [],
                           "action": None, "line": f"Couldn't drive the bridge's Chrome: {e}"[:300]}
                out.append(res)
                try:
                    P.record_health(name, res["status"], res["problem"], res["line"])
                except OSError as e:
                    log.warning("couldn't write %s: %s", P.HEALTH, e)
        return out
    finally:
        lock.close()


def cmd_doctor(args):
    if args.login:
        # The sign-in Chrome must be the only one on the profile: stop the worker (its Chrome
        # lives in the unit's cgroup and goes with it), then open the ordinary window.
        if P.worker_running():
            systemctl("stop")
            _wait(lambda: not P.worker_running() and not cdp_up() and not profile_in_use(), 20)
        if cdp_up():
            # Started outside the unit (by the doctor's Chrome restart or the app's ⇄ Browser),
            # so `stop` didn't take it along: ask it to quit, or login would refuse.
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                close_chrome(pw.chromium.connect_over_cdp(f"http://127.0.0.1:{P.CDP_PORT}"))
        args.provider = args.login
        cmd_login(args)
        return
    sites = args.sites or list(providers.PROVIDERS)
    unknown = [s for s in sites if s not in providers.PROVIDERS]
    if unknown:
        sys.exit(f"unknown site(s): {', '.join(unknown)} (pick from {', '.join(providers.PROVIDERS)})")
    res = run_doctor(sites, fix=args.fix)
    if args.json:
        print(json.dumps(res, ensure_ascii=False))
    elif isinstance(res, dict):
        print(res["line"])
    else:
        for r in res:
            mark = {"ok": "✓", "fixed": "✓", "refused": "!", "needs_you": "!"}.get(r["status"], "✗")
            print(f"{mark} {r['site']:8} {r['status']:9} {r['line']}")
            for st in r["steps"]:
                print(f"           · {st}")
            if r.get("report"):
                print(r["report"])
    if isinstance(res, dict):
        sys.exit(EXIT_BUSY)
    sys.exit(0 if all(r["status"] in ("ok", "fixed") for r in res) else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("watch", help="run the worker")
    sub.add_parser("open", help="start the bridge's Chrome if it isn't running (the app's ⇄ Browser)")
    for name, helptext in (("login", "open the profile to sign in"),
                           ("check", "test a provider's page selectors")):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("provider", nargs="?", default="chatgpt",
                        choices=list(providers.PROVIDERS))
    dp = sub.add_parser("doctor", help="check the service, Chrome and each site; --fix repairs "
                        "what is safe to repair")
    dp.add_argument("sites", nargs="*", metavar="SITE",
                    help=f"sites to check: {', '.join(providers.PROVIDERS)} (default: all)")
    dp.add_argument("--fix", action="store_true", help="start/restart, reload, reopen as needed")
    dp.add_argument("--json", action="store_true", help="one JSON line, for the app")
    dp.add_argument("--login", choices=list(providers.PROVIDERS), metavar="SITE",
                    help="stop the worker and open the sign-in Chrome for SITE")
    args = ap.parse_args()

    P.STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(P.LOG), logging.StreamHandler()])
    try:
        {"watch": cmd_watch, "login": cmd_login, "check": cmd_check,
         "open": cmd_open, "doctor": cmd_doctor}[args.cmd](args)
    except KeyboardInterrupt:
        log.info("stopped")


if __name__ == "__main__":
    main()
