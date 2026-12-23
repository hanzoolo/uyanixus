#!/usr/bin/env bash
# Set up UYANIXUS where it expects to live, without sudo.
#
#   ./install.sh            link this checkout into place, install the bridge service
#   ./install.sh --dry-run  show what it would do
#
# Layout it creates (the app and the desk find each other by these paths):
#   ~/development/uyanixus   -> this checkout (if it isn't already here)
#   ~/development/ai-bridge  -> ~/development/uyanixus/bridge
#   ~/development/ai-desk/CLAUDE.md -> ~/development/uyanixus/desk/CLAUDE.md
#   ~/.config/systemd/user/ai-bridge.service
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dry=0; [ "${1:-}" = "--dry-run" ] && dry=1
run() { if [ "$dry" = 1 ]; then echo "would: $*"; else "$@"; fi; }
dev="$HOME/development"

missing=()
for p in python-gobject gtk4 python-playwright python-markdown; do
  pacman -Qq "$p" >/dev/null 2>&1 || missing+=("$p")
done
command -v google-chrome-stable >/dev/null || command -v google-chrome >/dev/null || command -v chromium >/dev/null \
  || missing+=("chromium")
command -v claude >/dev/null || echo "Needs Claude Code (the 'claude' command): https://docs.claude.com/en/docs/claude-code"
[ ${#missing[@]} -gt 0 ] && echo "Missing packages: ${missing[*]}  → sudo pacman -S --needed ${missing[*]}"

run mkdir -p "$dev" "$dev/ai-desk" "$HOME/.config/systemd/user"
[ "$here" = "$dev/uyanixus" ] || { [ -e "$dev/uyanixus" ] && echo "~/development/uyanixus exists already; leaving it" || run ln -s "$here" "$dev/uyanixus"; }
[ -e "$dev/ai-bridge" ] || run ln -s "$dev/uyanixus/bridge" "$dev/ai-bridge"
[ -e "$dev/ai-desk/CLAUDE.md" ] || run ln -s "$dev/uyanixus/desk/CLAUDE.md" "$dev/ai-desk/CLAUDE.md"
run cp "$here/bridge/ai-bridge.service" "$HOME/.config/systemd/user/ai-bridge.service"
run systemctl --user daemon-reload

cat <<'NEXT'

Next:
  1. Sign in to each site once (a normal Chrome window opens; sign in, then close it):
       ~/development/ai-bridge/bridge.py login chatgpt   # also: gemini, grok
  2. Start the bridge:   systemctl --user enable --now ai-bridge
  3. Open the app:       ~/development/uyanixus/app/uyanixus   (uyanArch binds it to SUPER+U)
NEXT
