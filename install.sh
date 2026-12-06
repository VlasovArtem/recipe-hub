#!/bin/bash
# Recipe Hub installer for macOS: venv + launchd agent (starts at login, restarts if it crashes).
set -euo pipefail
[ "$(id -u)" -eq 0 ] && { echo "Run without sudo: the launchd agent belongs to your user."; exit 1; }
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
# eval, not `source <(...)`: macOS's bash 3.2 reads nothing from process substitution with source.
eval "$(grep -E '^(MODEL|OLLAMA_URL|PORT)=' .env)"
MODEL="${MODEL:-qwen3.6:27b}"
if TAGS="$(curl -fsS "${OLLAMA_URL:-http://127.0.0.1:11434}/api/tags" 2>/dev/null)"; then
  grep -q "\"${MODEL}\"" <<<"$TAGS" \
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
"$DIR/hub" restart || true

echo "→ hub command"
mkdir -p "$HOME/.local/bin"
ln -sf "$DIR/hub" "$HOME/.local/bin/hub"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "  Add ~/.local/bin to your PATH to use 'hub' anywhere." ;;
esac
COMPLETION_DIR=""
for d in /opt/homebrew/share/zsh/site-functions /usr/local/share/zsh/site-functions; do
  [ -d "$d" ] && [ -w "$d" ] && { COMPLETION_DIR="$d"; break; }
done
if [ -n "$COMPLETION_DIR" ]; then
  ln -sf "$DIR/completions/_hub" "$COMPLETION_DIR/_hub"
  echo "  zsh completion installed. Open a new terminal tab (or run: exec zsh)."
else
  echo "  For zsh completion add to ~/.zshrc, before compinit:  fpath=($DIR/completions \$fpath)"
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
     hub restart
Control:   hub start | stop | restart | status | logs | open
Uninstall: hub stop && rm "$PLIST" ~/.local/bin/hub${COMPLETION_DIR:+ "$COMPLETION_DIR/_hub"}
EOF
