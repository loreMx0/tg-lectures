#!/usr/bin/env bash
# Installer for TG Lectures (GTK4 Desktop GUI + Go/Tarang TUI)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/share/chrysalis-tg-lectures"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"

mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$HOME/Videos/Lectures"

echo "=== 1. Setting up Python venv (Telethon + cryptg + system GTK4) ==="
python3 -m venv --system-site-packages "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --upgrade --quiet telethon
"$APP_DIR/venv/bin/pip" install --only-binary=:all: --quiet cryptg 2>/dev/null || true

cp "$REPO_DIR/gui/app.py" "$APP_DIR/app.py"
cp "$REPO_DIR/worker/tui_worker.py" "$APP_DIR/tui_worker.py"
chmod +x "$APP_DIR/app.py" "$APP_DIR/tui_worker.py"

cat > "$BIN_DIR/chrysalis-tg-lectures" << 'EOF'
#!/usr/bin/env bash
exec "$HOME/.local/share/chrysalis-tg-lectures/venv/bin/python" "$HOME/.local/share/chrysalis-tg-lectures/app.py" "$@"
EOF
chmod +x "$BIN_DIR/chrysalis-tg-lectures"

echo "=== 2. Building Go + Tarang TUI (tg-tui) ==="
if command -v go >/dev/null 2>&1; then
    (cd "$REPO_DIR/tui" && go mod tidy && go build -o "$BIN_DIR/tg-tui" .)
    echo "Built $BIN_DIR/tg-tui"
else
    echo "WARNING: Go (1.24+) not found; skipping tg-tui build. Install Go and re-run to build tg-tui."
fi

echo "=== 3. Installing Desktop Entries ==="
cat > "$DESKTOP_DIR/chrysalis-tg-lectures.desktop" << EOF
[Desktop Entry]
Name=TG Lectures Downloader
Comment=Download Telegram video lectures locally for offline viewing in VLC or mpv
Exec=$BIN_DIR/chrysalis-tg-lectures
Icon=video-x-generic
Terminal=false
Type=Application
Categories=AudioVideo;Video;Education;Network;
StartupWMClass=dev.chrysalis.tglectures
EOF

cat > "$DESKTOP_DIR/chrysalis-tg-tui.desktop" << EOF
[Desktop Entry]
Name=TG Lectures TUI
Comment=Terminal Telegram Lecture Downloader powered by Tarang animations
Exec=kitty --title "TG Lectures TUI" -e $BIN_DIR/tg-tui
Icon=utilities-terminal
Terminal=false
Type=Application
Categories=AudioVideo;Video;Education;Network;ConsoleOnly;
EOF

update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
echo ""
echo "Done! Launch 'chrysalis-tg-lectures' (GTK4 GUI) or 'tg-tui' (Terminal TUI)."
