# TG Lectures — Telegram Offline Lecture Downloader (GTK4 GUI + Tarang TUI)

A lightweight, low-RAM Telegram video, image, and study-notes downloader built for Linux (tested on Arch Linux with Hyprland, Niri, and Openbox). Includes both a **Telegram-style dark GTK4 desktop app** and an **animated Go + Bubble Tea v2 terminal UI** powered by [`tarang`](https://github.com/vyrx-dev/tarang).

Both interfaces share the exact same Telegram session, pinned channels, offline folder library, and saved messages.

## Features

- **4x Parallel MTProto Downloader**: Uses 4 concurrent DC connections fetching 512 KB chunks with `cryptg` C-accelerated AES decryption and per-chunk retry (never restarts large lectures from 0%).
- **Multi-Download Progress**: Tracks multiple concurrent downloads simultaneously with live `%`, size, and `MB/s` speed.
- **Multi-Channel Pinning**: Pin multiple study channels so they stay at the top of the sidebar across both GUI and TUI.
- **Full Chat & Media Support**: Browse normal text messages, videos (with cached 16:9 thumbnails in GUI), images, and document attachments, with `All` / `Videos` / `Images` filters.
- **Offline Downloads Library**: Organize lectures into custom folders and subfolders with custom filenames (`Save As…` / `Move / Rename`) and launch offline playback directly in **VLC** or **mpv**.
- **Copy & Save Messages**: One-click clipboard copy (`wl-copy` / `xclip`) and local offline bookmarking into a dedicated **Saved** tab.
- **Tarang Terminal Animations (`tg-tui`)**: Smooth 24 FPS `tarang` effects (`Beams`, `Decrypt`, `Slide`, `Sweep`, `ColorShift`, `Highlight`, `Expand`, `Typewriter`) with 0% idle CPU once settled.

## Project Structure

```text
tg-lectures/
├── gui/app.py            # GTK4 Telegram-style dark desktop client
├── tui/main.go           # Animated Go + Bubble Tea v2 + Tarang TUI
├── tui/go.mod            # Go module definition
├── worker/tui_worker.py  # Headless JSON-lines Telethon 4x parallel worker
├── install.sh            # Local user installer
├── LICENSE
└── README.md
```

## Requirements

- **Python 3.11+**, `python-gobject`, `gtk4` (Arch packages: `python python-gobject gtk4`)
- **Go 1.24+** (Arch package: `go`)
- **VLC** and/or **mpv** for offline playback
- **wl-clipboard** (Wayland) or **xclip** (X11) for clipboard copy

## Installation

```bash
git clone https://github.com/<your-username>/tg-lectures.git
cd tg-lectures
chmod +x install.sh
./install.sh
```

## First-Time Setup

1. Get your `api_id` and `api_hash` from [my.telegram.org](https://my.telegram.org/apps).
2. Launch `chrysalis-tg-lectures` (GTK4 GUI) once to sign in with your phone number and Telegram login code.
3. Your session stays local at `~/.local/share/chrysalis-tg-lectures/session.session` (ignored by `.gitignore`). After signing in once, `tg-tui` connects automatically.

## TUI Keybindings (`tg-tui`)

| Key | Action |
| :--- | :--- |
| `1` / `2` / `3` | Switch between **Chats**, **Downloads**, and **Saved** tabs |
| `Tab` or `h` / `l` | Switch focus between left and right panes |
| `j` / `k` or Arrows | Move cursor up / down |
| `Enter` | Open selected channel (loads all messages by default) |
| `p` | Pin / Unpin channel (supports multiple) |
| `f` | Cycle message filter (`All` -> `Videos` -> `Images`) |
| `d` | Quick 4x parallel download |
| `S` | Save As… (custom folder & custom filename) |
| `v` / `m` | Play downloaded video in **VLC** / **mpv** |
| `c` | Copy message text to clipboard |
| `b` | Bookmark / unbookmark message to **Saved** |
| `n` | Create a new folder (in Downloads tab) |
| `/` | Search chats or messages |
| `Esc` | Clear search or cancel most recent active download |
| `q` | Quit |

## License

MIT — see [LICENSE](LICENSE).
