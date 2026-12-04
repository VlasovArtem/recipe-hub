#!/bin/bash
# Recipe Hub installer for macOS: venv + launchd agent (starts at login, restarts if it crashes).
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd)"
LABEL="com.recipehub.server"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/recipehub.log"

PY="$(command -v python3 || true)"
[ -z "$PY" ] && { echo "Install Python first:  brew install python"; exit 1; }

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env. Set VAULT_DIR (and MODEL) in it, then run ./install.sh again:"
  echo "  open -e \"$DIR/.env\""
  exit 0
fi

echo "→ Python environment"
"$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "→ Checking Ollama"
source <(grep -E '^(MODEL|OLLAMA_URL|PORT)=' .env)
if curl -fsS "${OLLAMA_URL:-http://127.0.0.1:11434}/api/tags" >/dev/null 2>&1; then
  curl -fsS "${OLLAMA_URL:-http://127.0.0.1:11434}/api/tags" | grep -q "\"${MODEL}\"" \
    || echo "  Model $MODEL not found. Run:  ollama pull $MODEL"
else
  echo "  Ollama is not running. Install it from ollama.com and open the app."
fi

echo "→ launchd agent"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$DIR/.venv/bin/python</string><string>-m</string><string>recipehub</string><string>serve</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

sleep 2
if curl -fsS "http://127.0.0.1:${PORT:-8765}/api/status" >/dev/null; then
  echo "✓ Running at http://127.0.0.1:${PORT:-8765}"
else
  echo "! Not responding yet. Check the log:  tail -f $LOG"
fi

REAL_PY="$(.venv/bin/python -c 'import os,sys; print(os.path.realpath(sys.executable))')"
cat <<EOF

Next steps
1. Phone/iPad access over Tailscale (HTTPS, tailnet only):
     tailscale serve --bg ${PORT:-8765}
   Then open https://<this-mac>.<tailnet>.ts.net on iPhone/iPad → Share → Add to Home Screen.
2. If your vault is in iCloud Drive, Documents or Desktop and the log shows
   "Operation not permitted", give Full Disk Access to:
     $REAL_PY
   (System Settings → Privacy & Security → Full Disk Access → +), then:
     launchctl kickstart -k gui/$(id -u)/$LABEL
Logs:      tail -f $LOG
Uninstall: launchctl bootout gui/$(id -u)/$LABEL && rm "$PLIST"
EOF
