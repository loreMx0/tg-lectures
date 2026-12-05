#!/usr/bin/env python3
"""
Chrysalis TG Lectures — Authentic Telegram Desktop Dark GTK4 Client & 4x Parallel Downloader
- Far-left navigation rail (Chats / Downloads / Saved / Folder / Sign Out)
- Compact Telegram chat sidebar with exact 44x44 channel logos & multi-channel pinning
- Slim 52px Telegram chat header with exact 36x36 logo, Pin toggle, All/Videos/Images filter, Search, Older/All
- Authentic Telegram vertical video & photo message cards (exact 460x258 thumbnails, full selectable captions,
  Download / Save As… / VLC / mpv / Copy / Save action bar)
- 4x Parallel MTProto DC Chunk Downloader (512 KB chunks + cryptg AES)
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from telethon import TelegramClient  # noqa: E402
from telethon.errors import (  # noqa: E402
    FileReferenceExpiredError,
    FloodWaitError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)
from telethon.network import MTProtoSender  # noqa: E402
from telethon.tl.alltlobjects import LAYER  # noqa: E402
from telethon.tl.functions import InvokeWithLayerRequest  # noqa: E402
from telethon.tl.functions.auth import (  # noqa: E402
    ExportAuthorizationRequest,
    ImportAuthorizationRequest,
)
from telethon.tl.functions.upload import GetFileRequest  # noqa: E402
from telethon.tl.types import (  # noqa: E402
    DocumentAttributeFilename,
    DocumentAttributeVideo,
    InputDocumentFileLocation,
    InputMessagesFilterDocument,
    InputMessagesFilterPhotos,
    InputMessagesFilterVideo,
)

APP_ID = "dev.chrysalis.tglectures"
CONFIG_DIR = Path.home() / ".config" / "chrysalis-tg-lectures"
CONFIG_FILE = CONFIG_DIR / "config.json"
LIBRARY_FILE = CONFIG_DIR / "library.json"
SAVED_MSGS_FILE = CONFIG_DIR / "saved_messages.json"
DATA_DIR = Path.home() / ".local" / "share" / "chrysalis-tg-lectures"
CACHE_DIR = Path.home() / ".cache" / "chrysalis-tg-lectures"
THUMB_CACHE_DIR = CACHE_DIR / "thumbs"
AVATAR_CACHE_DIR = CACHE_DIR / "avatars"
SESSION_PATH = DATA_DIR / "session"
DEFAULT_DOWNLOAD_DIR = Path.home() / "Videos" / "Lectures"

VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".ts")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
ALL_MEDIA_EXTS = VIDEO_EXTS + IMAGE_EXTS

CHUNK_SIZE = 512 * 1024
PARALLEL_WORKERS = 4

AVATAR_PALETTE = [
    "#c0392b", "#2980b9", "#27ae60", "#8e44ad",
    "#d35400", "#16a085", "#2c3e50", "#b8860b",
]

CSS = """
* {
    border-radius: 0px;
    box-shadow: none;
}

window, .tg-root {
    background-color: #0e1621;
    color: #f5f5f5;
}

.tg-rail {
    background-color: #0e1621;
    border-right: 1px solid #090f17;
    padding: 8px 4px;
}

.rail-btn {
    background: transparent;
    color: #768c9e;
    border: none;
    border-left: 2px solid transparent;
    padding: 10px 4px;
    font-size: 10.5px;
    font-weight: 600;
}

.rail-btn:hover {
    background-color: #17212b;
    color: #d6e2ee;
}

.rail-btn-active {
    background-color: #17212b;
    color: #6ab2f2;
    border-left: 2px solid #5288c1;
    font-weight: 700;
}

.pane-left {
    background-color: #17212b;
    border-right: 1px solid #090f17;
}

.chat-canvas {
    background-color: #0e1621;
}

.toolbar-strip {
    background-color: #17212b;
    border-bottom: 1px solid #090f17;
    padding: 8px 12px;
    min-height: 46px;
}

.status-strip {
    background-color: #131c26;
    border-bottom: 1px solid #090f17;
    padding: 4px 14px;
}

entry, searchentry {
    background-color: #242f3d;
    color: #f5f5f5;
    border: 1px solid #2b3847;
    padding: 4px 8px;
    min-height: 28px;
    caret-color: #5288c1;
    font-size: 12px;
}

entry:focus, searchentry:focus {
    border-color: #5288c1;
}

.card-box {
    background-color: #17212b;
    border: 1px solid #242f3d;
    padding: 22px;
}

listbox {
    background-color: transparent;
}

listbox row {
    background-color: transparent;
    padding: 0;
}

.chat-row {
    background-color: #17212b;
    border-bottom: 1px solid #131c25;
    border-left: 2px solid transparent;
    padding: 8px 10px;
}

.chat-row-pinned {
    background-color: #192431;
    border-bottom: 1px solid #131c25;
    border-left: 2px solid #5288c1;
    padding: 8px 10px;
}

.chat-row:hover, .chat-row-pinned:hover {
    background-color: #202b36;
}

row:selected .chat-row, row:selected .chat-row-pinned {
    background-color: #2b5278;
    border-left: 2px solid #6ab2f2;
}

.avatar-box {
    border: 1px solid #243342;
    background-color: #242f3d;
}

.avatar-initials {
    color: #ffffff;
    font-weight: 700;
    font-size: 13px;
}

.msg-wrap {
    padding: 6px 20px;
}

.msg-bubble {
    background-color: #182533;
    border: 1px solid #223244;
    padding: 10px 14px;
}

.msg-bubble-card {
    background-color: #182533;
    border: 1px solid #243648;
    padding: 10px 12px;
}

.msg-sender {
    color: #6ab2f2;
    font-weight: 700;
    font-size: 12.5px;
}

.msg-body {
    color: #e8edf2;
    font-size: 13px;
}

.msg-time {
    color: #708499;
    font-size: 10.5px;
}

.msg-action-bar {
    border-top: 1px solid #223244;
    padding-top: 8px;
    margin-top: 4px;
}

.dl-row {
    background-color: #17212b;
    border-bottom: 1px solid #0e1621;
    padding: 10px 16px;
}

.dl-row:hover {
    background-color: #1d2a38;
}

.thumb-frame {
    border: 1px solid #243648;
    background-color: #0e1621;
}

.thumb-placeholder {
    color: #708499;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.6px;
}

.badge {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.4px;
    padding: 1px 6px;
    border: 1px solid #2b3847;
    background-color: #202b36;
    color: #8fa3b8;
}

.badge-accent {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.5px;
    padding: 1px 6px;
    border: 1px solid #5288c1;
    background-color: #203b57;
    color: #82c4ff;
}

.badge-pin {
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 0.5px;
    padding: 1px 4px;
    border: 1px solid #5288c1;
    background-color: #1f3954;
    color: #82c4ff;
}

.title-label {
    color: #f5f5f5;
    font-weight: 600;
    font-size: 13px;
}

.subtitle-label {
    color: #a6b7c8;
    font-size: 11.5px;
}

.dim-label {
    color: #7f91a4;
    font-size: 11px;
}

.section-header {
    color: #6ab2f2;
    font-weight: 700;
    font-size: 11px;
    letter-spacing: 0.9px;
}

.btn-primary {
    background-color: #5288c1;
    color: #ffffff;
    font-weight: 700;
    padding: 4px 11px;
    border: 1px solid #5288c1;
    font-size: 11.5px;
    min-height: 26px;
}

.btn-primary:hover {
    background-color: #6298d1;
}

.btn-subtle {
    background-color: #242f3d;
    color: #dbe4ee;
    padding: 4px 9px;
    border: 1px solid #2f3e50;
    font-size: 11.5px;
    min-height: 26px;
}

.btn-subtle:hover {
    background-color: #2e3d4f;
}

.btn-mini {
    background-color: #1f2b38;
    color: #a9bacb;
    padding: 3px 8px;
    border: 1px solid #2a3a4d;
    font-size: 11px;
    min-height: 24px;
}

.btn-mini:hover {
    background-color: #2a3a4d;
    color: #ffffff;
}

.btn-mini-active {
    background-color: #203b57;
    color: #82c4ff;
    padding: 3px 8px;
    border: 1px solid #5288c1;
    font-size: 11px;
    font-weight: 700;
    min-height: 24px;
}

.btn-filter-active {
    background-color: #2b5278;
    color: #ffffff;
    font-weight: 700;
    padding: 4px 9px;
    border: 1px solid #5288c1;
    font-size: 11px;
    min-height: 26px;
}

.btn-filter {
    background-color: #202b36;
    color: #8fa3b8;
    padding: 4px 9px;
    border: 1px solid #2b3847;
    font-size: 11px;
    min-height: 26px;
}

.btn-danger {
    padding: 4px 9px;
    border: 1px solid #8a3636;
    color: #ff8a8a;
    background-color: #2a191c;
    font-size: 11px;
    min-height: 24px;
}

.btn-danger:hover {
    background-color: #3d2025;
}

progressbar trough {
    background-color: #0e1621;
    min-height: 5px;
}

progressbar progress {
    background-color: #5288c1;
    min-height: 5px;
}
"""


def load_scaled_texture(path: Path, target_w: int, target_h: int) -> Gdk.Texture | None:
    """
    Center-crop and scale image to EXACT (target_w, target_h) pixels using GdkPixbuf.
    Prevents GTK4 Gtk.Picture from ever stretching parent boxes to intrinsic image size!
    """
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
        if pb is None:
            return None
        sw, sh = pb.get_width(), pb.get_height()
        if sw <= 0 or sh <= 0:
            return None
        scale = max(target_w / sw, target_h / sh)
        nw = max(target_w, int(round(sw * scale)))
        nh = max(target_h, int(round(sh * scale)))
        scaled = pb.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
        if scaled is None:
            return None
        ox = max(0, (nw - target_w) // 2)
        oy = max(0, (nh - target_h) // 2)
        cropped = scaled.new_subpixbuf(ox, oy, target_w, target_h)
        return Gdk.Texture.new_for_pixbuf(cropped)
    except Exception:
        return None


def load_scaled_texture(path: Path, target_w: int, target_h: int) -> Gdk.Texture | None:
    """Center-crop and scale image to exact (target_w, target_h) so GTK4 never stretches headers."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
        if pb is None:
            return None
        sw, sh = pb.get_width(), pb.get_height()
        if sw <= 0 or sh <= 0:
            return None
        scale = max(target_w / sw, target_h / sh)
        nw = max(target_w, int(round(sw * scale)))
        nh = max(target_h, int(round(sh * scale)))
        scaled = pb.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
        if scaled is None:
            return None
        ox = max(0, (nw - target_w) // 2)
        oy = max(0, (nh - target_h) // 2)
        cropped = scaled.new_subpixbuf(ox, oy, target_w, target_h)
        return Gdk.Texture.new_for_pixbuf(cropped)
    except Exception:
        return None


def load_json_file(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def save_json_file(path: Path, data: Any, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    if private:
        os.chmod(path, 0o600)


def load_config() -> dict[str, Any]:
    cfg = load_json_file(
        CONFIG_FILE,
        {
            "api_id": "",
            "api_hash": "",
            "phone": "",
            "download_dir": str(DEFAULT_DOWNLOAD_DIR),
            "pinned_chats": [],
        },
    )
    if "pinned_chats" not in cfg or not isinstance(cfg["pinned_chats"], list):
        cfg["pinned_chats"] = []
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    save_json_file(CONFIG_FILE, cfg, private=True)


def load_library() -> dict[str, dict[str, str]]:
    return load_json_file(LIBRARY_FILE, {})


def save_library(lib: dict[str, dict[str, str]]) -> None:
    save_json_file(LIBRARY_FILE, lib)


def load_saved_messages() -> list[dict[str, Any]]:
    data = load_json_file(SAVED_MSGS_FILE, [])
    return data if isinstance(data, list) else []


def save_saved_messages(items: list[dict[str, Any]]) -> None:
    save_json_file(SAVED_MSGS_FILE, items)


def copy_to_system_clipboard(text: str) -> None:
    if not text:
        return
    try:
        disp = Gdk.Display.get_default()
        if disp is not None:
            disp.get_clipboard().set(text)
    except Exception:
        pass
    try:
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            subprocess.Popen(
                ["wl-copy"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).communicate(text.encode("utf-8"), timeout=1)
        elif shutil.which("xclip"):
            subprocess.Popen(
                ["xclip", "-selection", "clipboard"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).communicate(text.encode("utf-8"), timeout=1)
    except Exception:
        pass


def sanitize_filename(name: str, max_len: int = 110) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = "lecture"
    return cleaned[:max_len].rstrip(" .")


def strip_known_ext(name: str, exts: tuple[str, ...] = ALL_MEDIA_EXTS) -> str:
    low = name.lower()
    for ext in exts:
        if low.endswith(ext):
            return name[: -len(ext)]
    return name


def sanitize_folder_rel(raw: str) -> str:
    parts = [
        sanitize_filename(p, max_len=60)
        for p in raw.replace("\\", "/").split("/")
        if p.strip() and p.strip() not in (".", "..")
    ]
    return "/".join(parts)


def format_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 B"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024 or unit == "GB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024
    return f"{val:.1f} GB"


def format_duration(seconds: int | float | None) -> str:
    if not seconds:
        return "--:--"
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def chat_initials(name: str) -> str:
    words = [w for w in re.split(r"\s+", name.strip()) if w]
    if not words:
        return "TG"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def chat_color(chat_id: int) -> str:
    idx = int(hashlib.md5(str(chat_id).encode()).hexdigest(), 16) % len(AVATAR_PALETTE)
    return AVATAR_PALETTE[idx]


def extract_message_info(msg: Any, fallback_sender: str = "") -> dict[str, Any]:
    doc = getattr(msg, "document", None)
    photo = getattr(msg, "photo", None)
    raw_text = (getattr(msg, "message", "") or "").strip()
    date_str = msg.date.strftime("%Y-%m-%d %H:%M") if getattr(msg, "date", None) else ""
    time_short = msg.date.strftime("%H:%M") if getattr(msg, "date", None) else ""

    sender_name = fallback_sender
    sender = getattr(msg, "sender", None)
    if sender is not None:
        title = getattr(sender, "title", None)
        first = getattr(sender, "first_name", None) or ""
        last = getattr(sender, "last_name", None) or ""
        uname = getattr(sender, "username", None) or ""
        sender_name = title or (f"{first} {last}".strip()) or uname or fallback_sender

    is_video = False
    is_photo = photo is not None
    is_doc = doc is not None
    duration = 0
    orig_name = ""
    size = 0
    has_thumb = is_photo
    ext = ".jpg" if is_photo else ".mp4"

    if doc is not None:
        mime = (getattr(doc, "mime_type", "") or "").lower()
        is_video = mime.startswith("video/")
        if mime.startswith("image/"):
            is_photo = True
        size = getattr(doc, "size", 0) or 0
        has_thumb = has_thumb or bool(getattr(doc, "thumbs", None))

        for attr in getattr(doc, "attributes", []) or []:
            if isinstance(attr, DocumentAttributeVideo):
                is_video = True
                duration = getattr(attr, "duration", 0) or 0
            elif isinstance(attr, DocumentAttributeFilename):
                orig_name = getattr(attr, "file_name", "") or ""

        if orig_name:
            suf = Path(orig_name).suffix.lower()
            if not is_video and suf in VIDEO_EXTS:
                is_video = True
            elif not is_video and suf in IMAGE_EXTS:
                is_photo = True

        if orig_name and "." in orig_name:
            cand = Path(orig_name).suffix.lower()
            if is_video and cand in VIDEO_EXTS:
                ext = cand
            elif is_photo and cand in IMAGE_EXTS:
                ext = cand
            elif not is_video and not is_photo:
                ext = cand
        elif is_photo and mime.startswith("image/"):
            sub = mime.split("/", 1)[1].split(";")[0]
            ext = ".jpg" if sub == "jpeg" else f".{sub}"

    caption_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    caption_first = caption_lines[0] if caption_lines else ""
    orig_stem = Path(orig_name).stem if orig_name else ""

    if is_video:
        kind = "video"
        # Look for a "Title: ..." line in caption if present (common in JEE/IAT channels)
        best_title = caption_first or orig_stem or f"Lecture #{msg.id}"
        for ln in caption_lines:
            if ln.lower().startswith("title:"):
                best_title = ln.split(":", 1)[1].strip() or best_title
                break
        title = strip_known_ext(best_title, VIDEO_EXTS)
        filename = f"{msg.id}_{sanitize_filename(title)}{ext}"
    elif is_photo:
        kind = "photo"
        title = strip_known_ext(caption_first or orig_stem or f"Image #{msg.id}", IMAGE_EXTS)
        filename = f"{msg.id}_{sanitize_filename(title)}{ext}"
    elif is_doc:
        kind = "doc"
        title = orig_name or caption_first or f"Document #{msg.id}"
        filename = f"{msg.id}_{sanitize_filename(Path(title).stem)}{ext}"
    else:
        kind = "text"
        title = ""
        filename = ""

    return {
        "msg": msg,
        "id": msg.id,
        "kind": kind,
        "sender": sender_name,
        "text": raw_text,
        "title": title[:160],
        "orig_name": orig_name,
        "ext": ext,
        "filename": filename,
        "size": size,
        "duration": duration,
        "date": date_str,
        "time": time_short,
        "has_thumb": has_thumb,
    }


async def create_dc_sender(client: TelegramClient, dc_id: int) -> MTProtoSender:
    dc = await client._get_dc(dc_id)
    same_dc = dc_id == client.session.dc_id
    sender = MTProtoSender(client.session.auth_key if same_dc else None, loggers=client._log)
    await sender.connect(
        client._connection(
            dc.ip_address,
            dc.port,
            dc.id,
            loggers=client._log,
            proxy=client._proxy,
            local_addr=client._local_addr,
        )
    )
    if not same_dc:
        auth = await client(ExportAuthorizationRequest(dc_id))
        init_req = copy.copy(client._init_request)
        init_req.query = ImportAuthorizationRequest(id=auth.id, bytes=auth.bytes)
        await sender.send(InvokeWithLayerRequest(LAYER, init_req))
    return sender


async def parallel_download_document(
    client: TelegramClient,
    chat_entity: Any,
    msg: Any,
    part_path: Path,
    cancel_check: Any,
    progress_cb: Any,
    workers: int = PARALLEL_WORKERS,
) -> None:
    doc = getattr(msg, "document", None)
    if doc is None or not getattr(doc, "size", 0):
        await client.download_media(msg, file=str(part_path), progress_callback=progress_cb)
        return

    total_size: int = int(doc.size)
    dc_id: int = int(doc.dc_id)

    if total_size < 2 * 1024 * 1024:
        await client.download_media(msg, file=str(part_path), progress_callback=progress_cb)
        return

    loc_holder = [
        InputDocumentFileLocation(
            id=doc.id,
            access_hash=doc.access_hash,
            file_reference=doc.file_reference,
            thumb_size="",
        )
    ]
    ref_lock = asyncio.Lock()

    async def refresh_file_ref() -> None:
        async with ref_lock:
            fresh = await client.get_messages(chat_entity, ids=msg.id)
            if fresh and getattr(fresh, "document", None):
                fdoc = fresh.document
                loc_holder[0] = InputDocumentFileLocation(
                    id=fdoc.id,
                    access_hash=fdoc.access_hash,
                    file_reference=fdoc.file_reference,
                    thumb_size="",
                )

    offsets = list(range(0, total_size, CHUNK_SIZE))
    queue: asyncio.Queue[int] = asyncio.Queue()
    for off in offsets:
        queue.put_nowait(off)

    part_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(part_path, "wb")
    received = 0
    senders: list[MTProtoSender] = []

    try:
        fh.truncate(total_size)
        num_workers = min(workers, max(1, len(offsets)))
        created = await asyncio.gather(
            *[create_dc_sender(client, dc_id) for _ in range(num_workers)],
            return_exceptions=True,
        )
        senders = [s for s in created if isinstance(s, MTProtoSender)]
        if not senders:
            fh.close()
            await client.download_media(msg, file=str(part_path), progress_callback=progress_cb)
            return

        async def worker_loop(sender_idx: int) -> None:
            nonlocal received
            sender = senders[sender_idx]
            while not queue.empty():
                if cancel_check():
                    raise asyncio.CancelledError("Canceled by user")
                try:
                    offset = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return

                chunk_bytes: bytes | None = None
                for attempt in range(5):
                    if cancel_check():
                        raise asyncio.CancelledError("Canceled by user")
                    try:
                        res = await sender.send(
                            GetFileRequest(
                                location=loc_holder[0],
                                offset=offset,
                                limit=CHUNK_SIZE,
                                precise=True,
                            )
                        )
                        chunk_bytes = res.bytes
                        break
                    except FileReferenceExpiredError:
                        await refresh_file_ref()
                    except FloodWaitError as fw:
                        await asyncio.sleep(min(fw.seconds, 15))
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        if attempt >= 4:
                            raise
                        await asyncio.sleep(0.6 * (attempt + 1))
                        try:
                            await sender.disconnect()
                        except Exception:
                            pass
                        sender = await create_dc_sender(client, dc_id)
                        senders[sender_idx] = sender

                if chunk_bytes is None:
                    raise RuntimeError(f"Failed chunk at offset {offset}")

                fh.seek(offset)
                fh.write(chunk_bytes)
                received += len(chunk_bytes)
                progress_cb(min(received, total_size), total_size)

        await asyncio.gather(*[worker_loop(i) for i in range(len(senders))])
        fh.flush()
    finally:
        try:
            fh.close()
        except Exception:
            pass
        for s in senders:
            try:
                await s.disconnect()
            except Exception:
                pass


class AsyncWorker:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.media_sem: asyncio.Semaphore | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.media_sem = asyncio.Semaphore(4)
        self.loop.run_forever()

    def submit(self, coro: Any) -> asyncio.Future:
        return asyncio.run_coroutine_threadsafe(coro, self.loop)


class ChrysalisTgLecturesApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.worker = AsyncWorker()
        self.cfg = load_config()
        self.library = load_library()
        self.saved_messages: list[dict[str, Any]] = load_saved_messages()
        self.client: TelegramClient | None = None
        self.dialogs_cache: list[dict[str, Any]] = []
        self.current_chat: dict[str, Any] | None = None
        self.current_messages: list[dict[str, Any]] = []
        self.chat_filter_mode: str = "all"
        self.msg_offset_id: int = 0
        self.video_offset_id: int = 0
        self.doc_offset_id: int = 0
        self.photo_offset_id: int = 0
        self.has_more_msgs: bool = False
        self.has_more_videos: bool = False
        self.has_more_docs: bool = False
        self.has_more_photos: bool = False
        self.render_generation: int = 0
        self.chat_list_generation: int = 0
        self.active_downloads: dict[tuple[int, int], asyncio.Future] = {}
        self.cancel_flags: set[tuple[int, int]] = set()
        self.pending_phone: str = ""
        self.pending_phone_hash: str = ""
        self.selected_dl_folder: str = "__ALL__"
        self.dl_media_filter: str = "all"
        self.active_section: str = "telegram"

    def _base_dir(self) -> Path:
        base = Path(self.cfg.get("download_dir", str(DEFAULT_DOWNLOAD_DIR)))
        base.mkdir(parents=True, exist_ok=True)
        return base

    def _is_pinned(self, chat_id: int) -> bool:
        return chat_id in self.cfg.get("pinned_chats", [])

    def _toggle_pin_chat(self, chat_id: int) -> None:
        pinned: list[int] = list(self.cfg.get("pinned_chats", []))
        if chat_id in pinned:
            pinned.remove(chat_id)
        else:
            pinned.append(chat_id)
        self.cfg["pinned_chats"] = pinned
        save_config(self.cfg)
        self._update_header_pin_btn()
        self._render_chat_list()

    def _update_header_pin_btn(self) -> None:
        if not self.current_chat:
            self.header_pin_btn.set_visible(False)
            return
        self.header_pin_btn.set_visible(True)
        if self._is_pinned(self.current_chat["id"]):
            self.header_pin_btn.set_label("Pinned")
            self.header_pin_btn.remove_css_class("btn-subtle")
            self.header_pin_btn.add_css_class("btn-filter-active")
        else:
            self.header_pin_btn.set_label("Pin")
            self.header_pin_btn.remove_css_class("btn-filter-active")
            self.header_pin_btn.add_css_class("btn-subtle")
        self.header_pin_btn.set_valign(Gtk.Align.CENTER)

    def _saved_msg_key(self, chat_id: int, msg_id: int) -> str:
        return f"{chat_id}:{msg_id}"

    def _is_msg_saved(self, chat_id: int, msg_id: int) -> bool:
        k = self._saved_msg_key(chat_id, msg_id)
        return any(m.get("key") == k for m in self.saved_messages)

    def _toggle_save_message(self, chat: dict[str, Any], item: dict[str, Any], btn: Gtk.Button) -> None:
        k = self._saved_msg_key(chat["id"], item["id"])
        existing_idx = next((i for i, m in enumerate(self.saved_messages) if m.get("key") == k), None)
        if existing_idx is not None:
            self.saved_messages.pop(existing_idx)
            save_saved_messages(self.saved_messages)
            btn.set_label("Save")
            btn.remove_css_class("btn-mini-active")
            btn.add_css_class("btn-mini")
        else:
            body_text = item["text"] or item["title"] or item["filename"] or "(Media message)"
            self.saved_messages.insert(
                0,
                {
                    "key": k,
                    "chat_id": chat["id"],
                    "chat_name": chat["name"],
                    "msg_id": item["id"],
                    "sender": item["sender"] or chat["name"],
                    "kind": item["kind"],
                    "date": item["date"],
                    "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "text": body_text,
                },
            )
            save_saved_messages(self.saved_messages)
            btn.set_label("Saved")
            btn.remove_css_class("btn-mini")
            btn.add_css_class("btn-mini-active")
        self._refresh_saved_view()

    def _list_folders(self) -> list[str]:
        base = self._base_dir()
        folders: list[str] = []
        for root, dirs, _files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            rel = Path(root).relative_to(base)
            if str(rel) != ".":
                folders.append(str(rel))
        return sorted(folders, key=str.lower)

    def _find_saved_path(self, chat: dict[str, Any], item: dict[str, Any]) -> Path | None:
        key = f"{chat['id']}:{item['id']}"
        entry = self.library.get(key)
        if entry:
            p = Path(entry.get("path", ""))
            if p.exists() and p.stat().st_size > 0:
                return p
        if item["filename"]:
            default_p = self._chat_download_dir(chat) / item["filename"]
            if default_p.exists() and default_p.stat().st_size > 0:
                return default_p
        return None

    def _thumb_for_local_path(self, path: Path) -> Path | None:
        if path.suffix.lower() in IMAGE_EXTS and path.exists():
            return path
        sp = str(path)
        for entry in self.library.values():
            if entry.get("path") == sp:
                tp = Path(entry.get("thumb", ""))
                if tp.exists() and tp.stat().st_size > 0:
                    return tp
        return None

    def do_activate(self) -> None:
        win = self.props.active_window
        if win:
            win.present()
            return

        self._load_css()
        self.win = Gtk.ApplicationWindow(application=self)
        self.win.set_title("Telegram Lectures")
        self.win.set_default_size(1240, 740)
        self.win.add_css_class("tg-root")

        # Main Horizontal Shell: [Far-Left Telegram Rail] + [Content Stack]
        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rail.set_size_request(76, -1)
        rail.add_css_class("tg-rail")

        self.rail_chats_btn = Gtk.Button(label="Chats")
        self.rail_chats_btn.add_css_class("rail-btn")
        self.rail_chats_btn.add_css_class("rail-btn-active")
        self.rail_chats_btn.connect("clicked", lambda _b: self._switch_section("telegram"))
        rail.append(self.rail_chats_btn)

        self.rail_dl_btn = Gtk.Button(label="Downloads")
        self.rail_dl_btn.add_css_class("rail-btn")
        self.rail_dl_btn.connect("clicked", lambda _b: self._switch_section("downloads"))
        rail.append(self.rail_dl_btn)

        self.rail_saved_btn = Gtk.Button(label="Saved")
        self.rail_saved_btn.add_css_class("rail-btn")
        self.rail_saved_btn.connect("clicked", lambda _b: self._switch_section("saved"))
        rail.append(self.rail_saved_btn)

        spacer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        spacer.set_vexpand(True)
        rail.append(spacer)

        folder_btn = Gtk.Button(label="Folder")
        folder_btn.add_css_class("rail-btn")
        folder_btn.set_tooltip_text("Open ~/Videos/Lectures")
        folder_btn.connect("clicked", self._on_open_folder)
        rail.append(folder_btn)

        self.logout_btn = Gtk.Button(label="Sign Out")
        self.logout_btn.add_css_class("rail-btn")
        self.logout_btn.set_visible(False)
        self.logout_btn.connect("clicked", self._on_logout_clicked)
        rail.append(self.logout_btn)

        shell.append(rail)

        self.root_stack = Gtk.Stack()
        self.root_stack.set_hexpand(True)
        self.root_stack.set_vexpand(True)
        self.root_stack.set_transition_type(Gtk.StackTransitionType.NONE)

        self.tg_stack = Gtk.Stack()
        self.tg_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.tg_stack.add_named(self._build_login_view(), "login")
        self.tg_stack.add_named(self._build_telegram_view(), "main")

        self.root_stack.add_named(self.tg_stack, "telegram")
        self.root_stack.add_named(self._build_downloads_view(), "downloads")
        self.root_stack.add_named(self._build_saved_view(), "saved")
        shell.append(self.root_stack)

        self.win.set_child(shell)
        self.win.present()
        self._refresh_downloads_view()
        self._refresh_saved_view()
        self._try_auto_connect()

    def _switch_section(self, section: str) -> None:
        self.active_section = section
        self.root_stack.set_visible_child_name(section)
        for name, btn in (
            ("telegram", self.rail_chats_btn),
            ("downloads", self.rail_dl_btn),
            ("saved", self.rail_saved_btn),
        ):
            if name == section:
                btn.add_css_class("rail-btn-active")
            else:
                btn.remove_css_class("rail-btn-active")
        if section == "downloads":
            self._refresh_downloads_view()
        elif section == "saved":
            self._refresh_saved_view()

    def _load_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _make_avatar_widget(self, chat_id: int, name: str, entity: Any, size: int, gen: int, is_header: bool = False) -> Gtk.Widget:
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.set_size_request(size, size)
        frame.set_halign(Gtk.Align.START)
        frame.set_valign(Gtk.Align.CENTER)
        frame.set_hexpand(False)
        frame.set_vexpand(False)
        frame.add_css_class("avatar-box")

        stack = Gtk.Stack()
        stack.set_size_request(size, size)
        stack.set_transition_type(Gtk.StackTransitionType.NONE)

        initials_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        initials_box.set_size_request(size, size)
        initials_lbl = Gtk.Label(label=chat_initials(name))
        initials_lbl.add_css_class("avatar-initials")
        initials_lbl.set_halign(Gtk.Align.CENTER)
        initials_lbl.set_valign(Gtk.Align.CENTER)
        initials_lbl.set_vexpand(True)
        initials_box.append(initials_lbl)

        bg_hex = chat_color(chat_id)
        p = Gtk.CssProvider()
        p.load_from_data(f"box {{ background-color: {bg_hex}; }}".encode("utf-8"))
        initials_box.get_style_context().add_provider(p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        stack.add_named(initials_box, "init")

        pic = Gtk.Picture()
        pic.set_size_request(size, size)
        pic.set_can_shrink(True)
        pic.set_content_fit(Gtk.ContentFit.COVER)
        stack.add_named(pic, "img")

        av_path = AVATAR_CACHE_DIR / f"{chat_id}.jpg"
        if av_path.exists() and av_path.stat().st_size > 0:
            tex = load_scaled_texture(av_path, size, size)
            if tex is not None:
                pic.set_paintable(tex)
                stack.set_visible_child_name("img")
            else:
                stack.set_visible_child_name("init")
        else:
            stack.set_visible_child_name("init")
            if entity is not None and self.client is not None:
                self.worker.submit(self._async_fetch_avatar(entity, av_path, size, stack, pic, gen, is_header))

        frame.append(stack)
        return frame

    async def _async_fetch_avatar(
        self,
        entity: Any,
        av_path: Path,
        size: int,
        stack: Gtk.Stack,
        pic: Gtk.Picture,
        gen: int,
        is_header: bool,
    ) -> None:
        try:
            assert self.client is not None
            sem = self.worker.media_sem
            if sem is None:
                return
            async with sem:
                if not is_header and gen != self.chat_list_generation:
                    return
                AVATAR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                if not av_path.exists() or av_path.stat().st_size == 0:
                    tmp = av_path.with_suffix(".jpg.part")
                    res = await self.client.download_profile_photo(entity, file=str(tmp), download_big=False)
                    if res and Path(res).exists() and Path(res).stat().st_size > 0:
                        Path(res).replace(av_path)
                    else:
                        tmp.unlink(missing_ok=True)
                        return

            def _apply() -> None:
                if not is_header and gen != self.chat_list_generation:
                    return
                if av_path.exists():
                    tex = load_scaled_texture(av_path, size, size)
                    if tex is not None:
                        pic.set_paintable(tex)
                        stack.set_visible_child_name("img")

            GLib.idle_add(_apply)
        except Exception:
            pass

    # ── Login View ──
    def _build_login_view(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_halign(Gtk.Align.CENTER)
        outer.set_valign(Gtk.Align.CENTER)
        outer.set_size_request(470, -1)
        outer.add_css_class("card-box")

        heading = Gtk.Label(label="Sign In to Telegram")
        heading.add_css_class("title-label")
        heading.set_xalign(0)
        outer.append(heading)

        info = Gtk.Label(
            label=(
                "1. Open my.telegram.org → API development tools → copy your api_id & api_hash.\n"
                "2. Enter your phone number with country code (e.g. +919876543210).\n"
                "3. Use Downloads or Saved on the left rail anytime to access offline lectures."
            )
        )
        info.set_wrap(True)
        info.set_xalign(0)
        info.add_css_class("dim-label")
        outer.append(info)

        open_api_btn = Gtk.Button(label="Open my.telegram.org in Browser")
        open_api_btn.add_css_class("btn-subtle")
        open_api_btn.connect(
            "clicked",
            lambda _b: subprocess.Popen(
                ["xdg-open", "https://my.telegram.org/apps"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ),
        )
        outer.append(open_api_btn)

        self.api_id_entry = Gtk.Entry(placeholder_text="API ID (numbers)")
        self.api_id_entry.set_text(str(self.cfg.get("api_id", "")))
        outer.append(self.api_id_entry)

        self.api_hash_entry = Gtk.Entry(placeholder_text="API Hash (32-char hex)")
        self.api_hash_entry.set_text(str(self.cfg.get("api_hash", "")))
        outer.append(self.api_hash_entry)

        self.phone_entry = Gtk.Entry(placeholder_text="Phone Number (e.g. +91...)")
        self.phone_entry.set_text(str(self.cfg.get("phone", "")))
        outer.append(self.phone_entry)

        self.send_code_btn = Gtk.Button(label="Send Login Code")
        self.send_code_btn.add_css_class("btn-primary")
        self.send_code_btn.connect("clicked", self._on_send_code_clicked)
        outer.append(self.send_code_btn)

        self.otp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.otp_box.set_visible(False)

        self.code_entry = Gtk.Entry(placeholder_text="Telegram Login Code (5 digits)")
        self.otp_box.append(self.code_entry)

        self.pass_entry = Gtk.PasswordEntry()
        self.pass_entry.set_property("placeholder-text", "2FA Password (only if enabled)")
        self.pass_entry.set_show_peek_icon(True)
        self.otp_box.append(self.pass_entry)

        self.verify_btn = Gtk.Button(label="Verify & Sign In")
        self.verify_btn.add_css_class("btn-primary")
        self.verify_btn.connect("clicked", self._on_verify_clicked)
        self.otp_box.append(self.verify_btn)
        outer.append(self.otp_box)

        self.login_status = Gtk.Label(label="")
        self.login_status.set_wrap(True)
        self.login_status.set_xalign(0)
        self.login_status.add_css_class("dim-label")
        outer.append(self.login_status)

        return outer

    # ── Telegram Chat View ──
    def _build_telegram_view(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(300)
        paned.set_wide_handle(False)

        # Left Chat List
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        left.add_css_class("pane-left")

        left_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_top.add_css_class("toolbar-strip")
        left_top.set_vexpand(False)

        self.chat_search = Gtk.SearchEntry()
        self.chat_search.set_placeholder_text("Search")
        self.chat_search.set_hexpand(True)
        self.chat_search.set_valign(Gtk.Align.CENTER)
        self.chat_search.connect("search-changed", self._render_chat_list)
        left_top.append(self.chat_search)

        refresh_chats_btn = Gtk.Button(label="↻")
        refresh_chats_btn.add_css_class("btn-subtle")
        refresh_chats_btn.set_valign(Gtk.Align.CENTER)
        refresh_chats_btn.set_tooltip_text("Refresh chats")
        refresh_chats_btn.connect("clicked", lambda _b: self._load_dialogs())
        left_top.append(refresh_chats_btn)
        left.append(left_top)

        chat_scroll = Gtk.ScrolledWindow()
        chat_scroll.set_vexpand(True)
        chat_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.chat_listbox = Gtk.ListBox()
        self.chat_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.chat_listbox.connect("row-selected", self._on_chat_selected)
        chat_scroll.set_child(self.chat_listbox)
        left.append(chat_scroll)

        paned.set_start_child(left)

        # Right Chat Panel
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.add_css_class("chat-canvas")

        # Slim 52px Telegram Chat Header (all children strictly valign=CENTER)
        right_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        right_top.add_css_class("toolbar-strip")
        right_top.set_vexpand(False)
        right_top.set_vexpand(False)

        self.header_avatar_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.header_avatar_slot.set_valign(Gtk.Align.CENTER)
        right_top.append(self.header_avatar_slot)

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        title_col.set_hexpand(True)
        title_col.set_valign(Gtk.Align.CENTER)
        self.chat_title_lbl = Gtk.Label(label="Select a channel or chat")
        self.chat_title_lbl.add_css_class("title-label")
        self.chat_title_lbl.set_xalign(0)
        self.chat_title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_col.append(self.chat_title_lbl)

        self.chat_sub_lbl = Gtk.Label(label="4x parallel downloads")
        self.chat_sub_lbl.add_css_class("dim-label")
        self.chat_sub_lbl.set_xalign(0)
        self.chat_sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_col.append(self.chat_sub_lbl)
        right_top.append(title_col)

        self.header_pin_btn = Gtk.Button(label="Pin")
        self.header_pin_btn.add_css_class("btn-subtle")
        self.header_pin_btn.set_valign(Gtk.Align.CENTER)
        self.header_pin_btn.set_valign(Gtk.Align.CENTER)
        self.header_pin_btn.set_visible(False)
        self.header_pin_btn.connect(
            "clicked",
            lambda _b: self.current_chat and self._toggle_pin_chat(self.current_chat["id"]),
        )
        right_top.append(self.header_pin_btn)

        filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        filter_box.set_valign(Gtk.Align.CENTER)
        filter_box.set_valign(Gtk.Align.CENTER)
        self.filter_all_btn = Gtk.Button(label="All")
        self.filter_all_btn.add_css_class("btn-filter-active")
        self.filter_all_btn.connect("clicked", lambda _b: self._set_chat_filter("all"))

        self.filter_vid_btn = Gtk.Button(label="Videos")
        self.filter_vid_btn.add_css_class("btn-filter")
        self.filter_vid_btn.connect("clicked", lambda _b: self._set_chat_filter("videos"))

        self.filter_img_btn = Gtk.Button(label="Images")
        self.filter_img_btn.add_css_class("btn-filter")
        self.filter_img_btn.connect("clicked", lambda _b: self._set_chat_filter("photos"))

        filter_box.append(self.filter_all_btn)
        filter_box.append(self.filter_vid_btn)
        filter_box.append(self.filter_img_btn)
        right_top.append(filter_box)

        self.msg_search = Gtk.SearchEntry()
        self.msg_search.set_placeholder_text("Search...")
        self.msg_search.set_size_request(155, -1)
        self.msg_search.set_valign(Gtk.Align.CENTER)
        self.msg_search.connect("search-changed", self._render_message_feed)
        right_top.append(self.msg_search)

        self.load_more_btn = Gtk.Button(label="Older")
        self.load_more_btn.add_css_class("btn-subtle")
        self.load_more_btn.set_valign(Gtk.Align.CENTER)
        self.load_more_btn.set_valign(Gtk.Align.CENTER)
        self.load_more_btn.set_sensitive(False)
        self.load_more_btn.connect("clicked", lambda _b: self._load_messages(append=True, load_all=False))
        right_top.append(self.load_more_btn)

        self.load_all_btn = Gtk.Button(label="All")
        self.load_all_btn.add_css_class("btn-subtle")
        self.load_all_btn.set_valign(Gtk.Align.CENTER)
        self.load_all_btn.set_valign(Gtk.Align.CENTER)
        self.load_all_btn.set_tooltip_text("Load full channel history")
        self.load_all_btn.set_sensitive(False)
        self.load_all_btn.connect("clicked", lambda _b: self._load_messages(append=True, load_all=True))
        right_top.append(self.load_all_btn)

        right.append(right_top)

        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_bar.add_css_class("status-strip")
        self.video_status_lbl = Gtk.Label(
            label="Pick a channel on the left to browse lectures, images, and messages."
        )
        self.video_status_lbl.add_css_class("dim-label")
        self.video_status_lbl.set_xalign(0)
        self.video_status_lbl.set_hexpand(True)
        status_bar.append(self.video_status_lbl)
        right.append(status_bar)

        self.msg_scroll = Gtk.ScrolledWindow()
        self.msg_scroll.set_vexpand(True)
        self.msg_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.msg_listbox = Gtk.ListBox()
        self.msg_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.msg_scroll.set_child(self.msg_listbox)
        right.append(self.msg_scroll)

        paned.set_end_child(right)
        return paned

    def _set_chat_filter(self, mode: str) -> None:
        if mode == self.chat_filter_mode:
            return
        self.chat_filter_mode = mode
        for m, btn in (
            ("all", self.filter_all_btn),
            ("videos", self.filter_vid_btn),
            ("photos", self.filter_img_btn),
        ):
            if m == mode:
                btn.remove_css_class("btn-filter")
                btn.add_css_class("btn-filter-active")
            else:
                btn.remove_css_class("btn-filter-active")
                btn.add_css_class("btn-filter")
        if self.current_chat:
            self._reset_and_load_current_chat()

    # ── Downloads (Offline Library) View ──
    def _build_downloads_view(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(275)
        paned.set_wide_handle(False)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        left.add_css_class("pane-left")

        left_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_top.add_css_class("toolbar-strip")
        left_top.set_vexpand(False)

        lbl = Gtk.Label(label="FOLDERS")
        lbl.add_css_class("section-header")
        lbl.set_hexpand(True)
        lbl.set_xalign(0)
        lbl.set_valign(Gtk.Align.CENTER)
        left_top.append(lbl)

        new_folder_btn = Gtk.Button(label="+ New Folder")
        new_folder_btn.add_css_class("btn-primary")
        new_folder_btn.set_valign(Gtk.Align.CENTER)
        new_folder_btn.connect("clicked", self._on_new_folder_clicked)
        left_top.append(new_folder_btn)
        left.append(left_top)

        folder_scroll = Gtk.ScrolledWindow()
        folder_scroll.set_vexpand(True)
        folder_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.dl_folder_listbox = Gtk.ListBox()
        self.dl_folder_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.dl_folder_listbox.connect("row-selected", self._on_dl_folder_selected)
        folder_scroll.set_child(self.dl_folder_listbox)
        left.append(folder_scroll)

        paned.set_start_child(left)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.add_css_class("chat-canvas")

        right_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        right_top.add_css_class("toolbar-strip")
        right_top.set_vexpand(False)
        right_top.set_vexpand(False)

        self.dl_title_lbl = Gtk.Label(label="All Downloaded Media")
        self.dl_title_lbl.add_css_class("title-label")
        self.dl_title_lbl.set_hexpand(True)
        self.dl_title_lbl.set_xalign(0)
        self.dl_title_lbl.set_valign(Gtk.Align.CENTER)
        self.dl_title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        right_top.append(self.dl_title_lbl)

        dl_filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        filter_box.set_valign(Gtk.Align.CENTER)
        dl_filter_box.set_valign(Gtk.Align.CENTER)
        self.dl_f_all = Gtk.Button(label="All")
        self.dl_f_all.add_css_class("btn-filter-active")
        self.dl_f_all.connect("clicked", lambda _b: self._set_dl_filter("all"))
        self.dl_f_vid = Gtk.Button(label="Videos")
        self.dl_f_vid.add_css_class("btn-filter")
        self.dl_f_vid.connect("clicked", lambda _b: self._set_dl_filter("videos"))
        self.dl_f_img = Gtk.Button(label="Images")
        self.dl_f_img.add_css_class("btn-filter")
        self.dl_f_img.connect("clicked", lambda _b: self._set_dl_filter("images"))
        dl_filter_box.append(self.dl_f_all)
        dl_filter_box.append(self.dl_f_vid)
        dl_filter_box.append(self.dl_f_img)
        right_top.append(dl_filter_box)

        self.dl_search = Gtk.SearchEntry()
        self.dl_search.set_placeholder_text("Search offline files...")
        self.dl_search.set_size_request(200, -1)
        self.dl_search.set_valign(Gtk.Align.CENTER)
        self.dl_search.connect("search-changed", self._render_downloads_list)
        right_top.append(self.dl_search)

        refresh_dl_btn = Gtk.Button(label="↻")
        refresh_dl_btn.add_css_class("btn-subtle")
        refresh_dl_btn.set_valign(Gtk.Align.CENTER)
        refresh_dl_btn.connect("clicked", lambda _b: self._refresh_downloads_view())
        right_top.append(refresh_dl_btn)

        right.append(right_top)

        dl_status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dl_status_bar.add_css_class("status-strip")
        self.dl_status_lbl = Gtk.Label(label="")
        self.dl_status_lbl.add_css_class("dim-label")
        self.dl_status_lbl.set_xalign(0)
        self.dl_status_lbl.set_hexpand(True)
        dl_status_bar.append(self.dl_status_lbl)
        right.append(dl_status_bar)

        dl_scroll = Gtk.ScrolledWindow()
        dl_scroll.set_vexpand(True)
        dl_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.dl_listbox = Gtk.ListBox()
        self.dl_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        dl_scroll.set_child(self.dl_listbox)
        right.append(dl_scroll)

        paned.set_end_child(right)
        return paned

    def _set_dl_filter(self, mode: str) -> None:
        self.dl_media_filter = mode
        for m, btn in (("all", self.dl_f_all), ("videos", self.dl_f_vid), ("images", self.dl_f_img)):
            if m == mode:
                btn.remove_css_class("btn-filter")
                btn.add_css_class("btn-filter-active")
            else:
                btn.remove_css_class("btn-filter-active")
                btn.add_css_class("btn-filter")
        self._render_downloads_list()

    # ── Saved Messages View ──
    def _build_saved_view(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.add_css_class("chat-canvas")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        top.add_css_class("toolbar-strip")
        top.set_vexpand(False)

        title = Gtk.Label(label="Saved Messages & Study Notes")
        title.add_css_class("title-label")
        title.set_hexpand(True)
        title.set_xalign(0)
        title.set_valign(Gtk.Align.CENTER)
        top.append(title)

        self.saved_search = Gtk.SearchEntry()
        self.saved_search.set_placeholder_text("Search saved messages...")
        self.saved_search.set_size_request(250, -1)
        self.saved_search.set_valign(Gtk.Align.CENTER)
        self.saved_search.connect("search-changed", self._render_saved_list)
        top.append(self.saved_search)
        box.append(top)

        st = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        st.add_css_class("status-strip")
        self.saved_status_lbl = Gtk.Label(label="")
        self.saved_status_lbl.add_css_class("dim-label")
        self.saved_status_lbl.set_xalign(0)
        st.append(self.saved_status_lbl)
        box.append(st)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.saved_listbox = Gtk.ListBox()
        self.saved_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scroll.set_child(self.saved_listbox)
        box.append(scroll)
        return box

    def _refresh_saved_view(self) -> None:
        self.rail_saved_btn.set_label(f"Saved\n({len(self.saved_messages)})")
        self._render_saved_list()

    def _render_saved_list(self, *_args: Any) -> None:
        self._clear_listbox(self.saved_listbox)
        query = self.saved_search.get_text().strip().lower()
        shown = 0

        for item in self.saved_messages:
            hay = f"{item.get('chat_name', '')} {item.get('sender', '')} {item.get('text', '')}".lower()
            if query and query not in hay:
                continue
            shown += 1
            row = Gtk.ListBoxRow()
            wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            wrap.add_css_class("msg-wrap")

            bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            bubble.set_halign(Gtk.Align.START)
            bubble.set_size_request(620, -1)
            bubble.add_css_class("msg-bubble")

            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            ch_badge = Gtk.Label(label=item.get("chat_name", "Telegram"))
            ch_badge.add_css_class("badge-accent")
            hdr.append(ch_badge)

            sender = Gtk.Label(label=item.get("sender", ""))
            sender.add_css_class("msg-sender")
            sender.set_hexpand(True)
            sender.set_xalign(0)
            hdr.append(sender)

            dt = Gtk.Label(label=item.get("date", ""))
            dt.add_css_class("msg-time")
            hdr.append(dt)

            copy_btn = Gtk.Button(label="Copy")
            copy_btn.add_css_class("btn-mini")
            copy_btn.connect("clicked", lambda b, t=item.get("text", ""): self._copy_with_feedback(t, b))
            hdr.append(copy_btn)

            rem_btn = Gtk.Button(label="Remove")
            rem_btn.add_css_class("btn-danger")
            rem_btn.connect("clicked", lambda _b, k=item.get("key"): self._remove_saved_message(k))
            hdr.append(rem_btn)
            bubble.append(hdr)

            body = Gtk.Label(label=item.get("text", ""))
            body.add_css_class("msg-body")
            body.set_xalign(0)
            body.set_wrap(True)
            body.set_selectable(True)
            bubble.append(body)

            wrap.append(bubble)
            row.set_child(wrap)
            self.saved_listbox.append(row)

        if shown == 0:
            empty = Gtk.Label(label="No saved messages yet. Click 'Save' on any message to bookmark it offline.")
            empty.add_css_class("dim-label")
            empty.set_margin_top(40)
            self.saved_listbox.append(empty)

        self.saved_status_lbl.set_text(f"{shown} saved message(s) · Offline bookmarks")

    def _remove_saved_message(self, key: str | None) -> None:
        if not key:
            return
        self.saved_messages = [m for m in self.saved_messages if m.get("key") != key]
        save_saved_messages(self.saved_messages)
        self._refresh_saved_view()
        if self.current_chat:
            self._render_message_feed()

    def _copy_with_feedback(self, text: str, btn: Gtk.Button) -> None:
        copy_to_system_clipboard(text)
        btn.set_label("Copied!")
        btn.remove_css_class("btn-mini")
        btn.add_css_class("btn-mini-active")

        def _restore() -> bool:
            try:
                btn.set_label("Copy")
                btn.remove_css_class("btn-mini-active")
                btn.add_css_class("btn-mini")
            except Exception:
                pass
            return False

        GLib.timeout_add(1400, _restore)

    # ── Downloads Logic ──
    def _scan_local_media(self) -> list[dict[str, Any]]:
        base = self._base_dir()
        items: list[dict[str, Any]] = []
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for fname in files:
                if fname.endswith(".part"):
                    continue
                p = Path(root) / fname
                suf = p.suffix.lower()
                if suf not in ALL_MEDIA_EXTS:
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                rel_folder = str(p.parent.relative_to(base))
                if rel_folder == ".":
                    rel_folder = "Unsorted"
                items.append({
                    "path": p,
                    "name": p.stem,
                    "filename": p.name,
                    "folder": rel_folder,
                    "media_type": "video" if suf in VIDEO_EXTS else "image",
                    "size": st.st_size,
                    "mtime": st.st_mtime,
                    "date": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "thumb": self._thumb_for_local_path(p),
                })
        items.sort(key=lambda x: x["mtime"], reverse=True)
        return items

    def _refresh_downloads_view(self) -> None:
        self.local_media = self._scan_local_media()
        folders = self._list_folders()

        counts: dict[str, int] = {}
        for item in self.local_media:
            counts[item["folder"]] = counts.get(item["folder"], 0) + 1

        self._clear_listbox(self.dl_folder_listbox)

        all_row = self._make_folder_row("__ALL__", "All Downloads", len(self.local_media))
        self.dl_folder_listbox.append(all_row)

        if counts.get("Unsorted", 0) > 0:
            self.dl_folder_listbox.append(self._make_folder_row("Unsorted", "Unsorted", counts["Unsorted"]))

        selected_widget = all_row
        for f in folders:
            row = self._make_folder_row(f, f, counts.get(f, 0))
            self.dl_folder_listbox.append(row)
            if f == self.selected_dl_folder:
                selected_widget = row

        if self.selected_dl_folder not in ("__ALL__", "Unsorted") and self.selected_dl_folder not in folders:
            self.selected_dl_folder = "__ALL__"
            selected_widget = all_row

        self.dl_folder_listbox.select_row(selected_widget)
        self.rail_dl_btn.set_label(f"Offline\n({len(self.local_media)})")
        self._render_downloads_list()

    def _make_folder_row(self, folder_key: str, label: str, count: int) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.folder_key = folder_key  # type: ignore[attr-defined]
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.add_css_class("chat-row")

        name_lbl = Gtk.Label(label=label)
        name_lbl.set_xalign(0)
        name_lbl.set_hexpand(True)
        name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        name_lbl.add_css_class("title-label")
        box.append(name_lbl)

        cnt = Gtk.Label(label=str(count))
        cnt.add_css_class("badge")
        box.append(cnt)

        row.set_child(box)
        return row

    def _on_dl_folder_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        fk = getattr(row, "folder_key", "__ALL__")
        self.selected_dl_folder = fk
        self.dl_title_lbl.set_text("All Downloaded Media" if fk == "__ALL__" else fk)
        self._render_downloads_list()

    def _render_downloads_list(self, *_args: Any) -> None:
        self._clear_listbox(self.dl_listbox)
        query = self.dl_search.get_text().strip().lower()
        shown = 0
        total_bytes = 0

        for item in getattr(self, "local_media", []):
            if self.selected_dl_folder != "__ALL__" and item["folder"] != self.selected_dl_folder:
                continue
            if self.dl_media_filter == "videos" and item["media_type"] != "video":
                continue
            if self.dl_media_filter == "images" and item["media_type"] != "image":
                continue
            if query and query not in item["name"].lower() and query not in item["folder"].lower():
                continue

            shown += 1
            total_bytes += item["size"]
            is_vid = item["media_type"] == "video"
            row = Gtk.ListBoxRow()
            outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            outer.add_css_class("dl-row")

            thumb_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            thumb_frame.set_size_request(144, 81)
            thumb_frame.set_valign(Gtk.Align.CENTER)
            thumb_frame.set_hexpand(False)
            thumb_frame.set_vexpand(False)
            thumb_frame.add_css_class("thumb-frame")

            tex = load_scaled_texture(item["thumb"], 144, 81) if (item["thumb"] and item["thumb"].exists()) else None
            if tex is not None:
                pic = Gtk.Picture()
                pic.set_size_request(144, 81)
                pic.set_can_shrink(True)
                pic.set_paintable(tex)
                thumb_frame.append(pic)
            else:
                ph = Gtk.Label(label=item["path"].suffix.lstrip(".").upper())
                ph.add_css_class("thumb-placeholder")
                ph.set_vexpand(True)
                ph.set_halign(Gtk.Align.CENTER)
                ph.set_valign(Gtk.Align.CENTER)
                thumb_frame.append(ph)
            outer.append(thumb_frame)

            info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            info_box.set_hexpand(True)
            info_box.set_valign(Gtk.Align.CENTER)

            title_lbl = Gtk.Label(label=item["name"])
            title_lbl.set_xalign(0)
            title_lbl.set_wrap(True)
            title_lbl.set_lines(2)
            title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            title_lbl.add_css_class("title-label")
            info_box.append(title_lbl)

            meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            folder_badge = Gtk.Label(label=item["folder"])
            folder_badge.add_css_class("badge-accent")
            meta_row.append(folder_badge)

            type_badge = Gtk.Label(label="VIDEO" if is_vid else "IMAGE")
            type_badge.add_css_class("badge")
            meta_row.append(type_badge)

            meta_lbl = Gtk.Label(label=f"{item['date']}  ·  {format_size(item['size'])}")
            meta_lbl.add_css_class("dim-label")
            meta_row.append(meta_lbl)
            info_box.append(meta_row)

            outer.append(info_box)

            btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            btns.set_valign(Gtk.Align.CENTER)

            if is_vid:
                vlc_btn = Gtk.Button(label="VLC")
                vlc_btn.add_css_class("btn-primary")
                vlc_btn.connect("clicked", lambda _b, p=item["path"]: self._launch_player("vlc", p))
                btns.append(vlc_btn)

                mpv_btn = Gtk.Button(label="mpv")
                mpv_btn.add_css_class("btn-subtle")
                mpv_btn.connect("clicked", lambda _b, p=item["path"]: self._launch_player("mpv", p))
                btns.append(mpv_btn)
            else:
                open_btn = Gtk.Button(label="Open")
                open_btn.add_css_class("btn-primary")
                open_btn.connect("clicked", lambda _b, p=item["path"]: self._launch_player("xdg-open", p))
                btns.append(open_btn)

            move_btn = Gtk.Button(label="Move / Rename")
            move_btn.add_css_class("btn-subtle")
            move_btn.connect("clicked", lambda _b, it=item: self._open_move_rename_dialog(it))

            del_btn = Gtk.Button(label="Delete")
            del_btn.add_css_class("btn-danger")
            del_btn.connect("clicked", lambda _b, it=item: self._confirm_delete_local(it))

            btns.append(move_btn)
            btns.append(del_btn)
            outer.append(btns)

            row.set_child(outer)
            self.dl_listbox.append(row)

        if shown == 0:
            empty = Gtk.Label(label="No downloaded files in this folder yet.")
            empty.add_css_class("dim-label")
            empty.set_margin_top(40)
            self.dl_listbox.append(empty)

        self.dl_status_lbl.set_text(
            f"{shown} offline file(s)  ·  {format_size(total_bytes)} total  ·  {self._base_dir()}"
        )

    # ── Custom Folder & Custom Name Dialogs ──
    def _on_new_folder_clicked(self, _btn: Gtk.Button) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Create Folder")
        dlg.set_default_size(400, -1)
        dlg.add_css_class("tg-root")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(16)
        box.set_margin_end(16)

        lbl = Gtk.Label(label="Folder name (supports subfolders like Physics/Notes):")
        lbl.set_xalign(0)
        lbl.add_css_class("subtitle-label")
        box.append(lbl)

        entry = Gtk.Entry(placeholder_text="e.g. Physics or IAT 2027/Organic Chem")
        box.append(entry)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.add_css_class("btn-subtle")
        cancel_btn.connect("clicked", lambda _b: dlg.close())

        create_btn = Gtk.Button(label="Create Folder")
        create_btn.add_css_class("btn-primary")

        def _do_create(_w: Any) -> None:
            rel = sanitize_folder_rel(entry.get_text())
            if not rel:
                return
            (self._base_dir() / rel).mkdir(parents=True, exist_ok=True)
            self.selected_dl_folder = rel
            dlg.close()
            self._refresh_downloads_view()

        create_btn.connect("clicked", _do_create)
        entry.connect("activate", _do_create)

        btns.append(cancel_btn)
        btns.append(create_btn)
        box.append(btns)
        dlg.set_child(box)
        dlg.present()
        entry.grab_focus()

    def _open_folder_and_name_dialog(
        self,
        title_text: str,
        confirm_label: str,
        default_folder: str,
        default_name: str,
        ext: str,
        on_confirm: Any,
    ) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title=title_text)
        dlg.set_default_size(490, -1)
        dlg.add_css_class("tg-root")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(16)
        box.set_margin_end(16)

        name_lbl = Gtk.Label(label=f"File Name (saved as {ext}):")
        name_lbl.set_xalign(0)
        name_lbl.add_css_class("section-header")
        box.append(name_lbl)

        name_entry = Gtk.Entry()
        name_entry.set_text(strip_known_ext(default_name))
        box.append(name_entry)

        folder_lbl = Gtk.Label(label="Choose Existing Folder:")
        folder_lbl.set_xalign(0)
        folder_lbl.set_margin_top(4)
        folder_lbl.add_css_class("section-header")
        box.append(folder_lbl)

        existing = self._list_folders()
        choices = ["(Root: Lectures/)"] + existing
        if default_folder and default_folder not in existing and default_folder != "Unsorted":
            choices.append(default_folder)

        dropdown = Gtk.DropDown.new_from_strings(choices)
        if default_folder in choices:
            dropdown.set_selected(choices.index(default_folder))
        else:
            dropdown.set_selected(0)
        box.append(dropdown)

        new_lbl = Gtk.Label(label="Or Type New Folder Name (optional, overrides dropdown):")
        new_lbl.set_xalign(0)
        new_lbl.set_margin_top(4)
        new_lbl.add_css_class("dim-label")
        box.append(new_lbl)

        new_folder_entry = Gtk.Entry(placeholder_text="e.g. Physics/Electrostatics")
        box.append(new_folder_entry)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)
        btns.set_margin_top(8)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.add_css_class("btn-subtle")
        cancel_btn.connect("clicked", lambda _b: dlg.close())

        ok_btn = Gtk.Button(label=confirm_label)
        ok_btn.add_css_class("btn-primary")

        def _submit(_w: Any) -> None:
            clean_stem = strip_known_ext(name_entry.get_text().strip())
            custom_name = sanitize_filename(clean_stem, max_len=120)
            typed_folder = sanitize_folder_rel(new_folder_entry.get_text())
            if typed_folder:
                target_dir = self._base_dir() / typed_folder
            else:
                sel_idx = dropdown.get_selected()
                if sel_idx <= 0 or sel_idx >= len(choices):
                    target_dir = self._base_dir()
                else:
                    target_dir = self._base_dir() / choices[sel_idx]
            target_dir.mkdir(parents=True, exist_ok=True)
            dest_path = target_dir / f"{custom_name}{ext}"
            dlg.close()
            on_confirm(dest_path)

        ok_btn.connect("clicked", _submit)
        name_entry.connect("activate", _submit)
        new_folder_entry.connect("activate", _submit)

        btns.append(cancel_btn)
        btns.append(ok_btn)
        box.append(btns)
        dlg.set_child(box)
        dlg.present()
        name_entry.grab_focus()

    def _open_move_rename_dialog(self, item: dict[str, Any]) -> None:
        old_path: Path = item["path"]
        default_folder = "" if item["folder"] == "Unsorted" else item["folder"]

        def _do_move(new_path: Path) -> None:
            if new_path == old_path:
                return
            try:
                new_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old_path), str(new_path))
                changed = False
                for entry in self.library.values():
                    if entry.get("path") == str(old_path):
                        entry["path"] = str(new_path)
                        changed = True
                if changed:
                    save_library(self.library)
                self._refresh_downloads_view()
                if self.current_chat:
                    self._render_message_feed()
            except Exception as exc:
                self.dl_status_lbl.set_text(f"Move failed: {exc}")

        self._open_folder_and_name_dialog(
            title_text="Move / Rename File",
            confirm_label="Save Changes",
            default_folder=default_folder,
            default_name=old_path.stem,
            ext=old_path.suffix,
            on_confirm=_do_move,
        )

    def _confirm_delete_local(self, item: dict[str, Any]) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Delete Offline File")
        dlg.set_default_size(400, -1)
        dlg.add_css_class("tg-root")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(16)
        box.set_margin_end(16)

        lbl = Gtk.Label(label=f"Delete local file:\n{item['filename']}?")
        lbl.set_wrap(True)
        lbl.set_xalign(0)
        box.append(lbl)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.add_css_class("btn-subtle")
        cancel_btn.connect("clicked", lambda _b: dlg.close())

        del_btn = Gtk.Button(label="Delete")
        del_btn.add_css_class("btn-danger")

        def _do_del(_b: Gtk.Button) -> None:
            try:
                item["path"].unlink(missing_ok=True)
                for k in list(self.library.keys()):
                    if self.library[k].get("path") == str(item["path"]):
                        del self.library[k]
                save_library(self.library)
            except Exception:
                pass
            dlg.close()
            self._refresh_downloads_view()
            if self.current_chat:
                self._render_message_feed()

        del_btn.connect("clicked", _do_del)
        btns.append(cancel_btn)
        btns.append(del_btn)
        box.append(btns)
        dlg.set_child(box)
        dlg.present()

    # ── Auth Flow ──
    def _try_auto_connect(self) -> None:
        api_id = str(self.cfg.get("api_id", "")).strip()
        api_hash = str(self.cfg.get("api_hash", "")).strip()
        if api_id.isdigit() and api_hash and Path(f"{SESSION_PATH}.session").exists():
            self.login_status.set_text("Reconnecting saved Telegram session...")
            self.worker.submit(self._async_auto_connect(int(api_id), api_hash))

    async def _async_auto_connect(self, api_id: int, api_hash: str) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            client = TelegramClient(str(SESSION_PATH), api_id, api_hash)
            await client.connect()
            if await client.is_user_authorized():
                self.client = client
                GLib.idle_add(self._enter_main_view)
            else:
                await client.disconnect()
                GLib.idle_add(self.login_status.set_text, "Session expired. Please sign in again.")
        except Exception as exc:
            GLib.idle_add(self.login_status.set_text, f"Auto-connect failed: {exc}")

    def _on_send_code_clicked(self, _btn: Gtk.Button) -> None:
        api_id_txt = self.api_id_entry.get_text().strip()
        api_hash = self.api_hash_entry.get_text().strip()
        phone = self.phone_entry.get_text().strip()

        if not api_id_txt.isdigit() or len(api_hash) < 16 or not phone.startswith("+"):
            self.login_status.set_text(
                "Enter numeric API ID, valid API Hash, and phone with country code (e.g. +91...)."
            )
            return

        self.cfg["api_id"] = api_id_txt
        self.cfg["api_hash"] = api_hash
        self.cfg["phone"] = phone
        save_config(self.cfg)

        self.send_code_btn.set_sensitive(False)
        self.login_status.set_text("Sending login code via Telegram...")
        self.worker.submit(self._async_send_code(int(api_id_txt), api_hash, phone))

    async def _async_send_code(self, api_id: int, api_hash: str, phone: str) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if self.client:
                await self.client.disconnect()
            self.client = TelegramClient(str(SESSION_PATH), api_id, api_hash)
            await self.client.connect()
            if await self.client.is_user_authorized():
                GLib.idle_add(self._enter_main_view)
                return
            sent = await self.client.send_code_request(phone)
            self.pending_phone = phone
            self.pending_phone_hash = sent.phone_code_hash

            def _ui_ok() -> None:
                self.send_code_btn.set_sensitive(True)
                self.otp_box.set_visible(True)
                self.login_status.set_text("Code sent! Check your Telegram app and enter it below.")
                self.code_entry.grab_focus()

            GLib.idle_add(_ui_ok)
        except Exception as exc:
            def _ui_err() -> None:
                self.send_code_btn.set_sensitive(True)
                self.login_status.set_text(f"Error sending code: {exc}")

            GLib.idle_add(_ui_err)

    def _on_verify_clicked(self, _btn: Gtk.Button) -> None:
        code = self.code_entry.get_text().strip()
        password = self.pass_entry.get_text()
        if not code:
            self.login_status.set_text("Enter the 5-digit Telegram login code.")
            return
        self.verify_btn.set_sensitive(False)
        self.login_status.set_text("Verifying...")
        self.worker.submit(self._async_verify(code, password))

    async def _async_verify(self, code: str, password: str) -> None:
        try:
            assert self.client is not None
            try:
                await self.client.sign_in(
                    phone=self.pending_phone,
                    code=code,
                    phone_code_hash=self.pending_phone_hash,
                )
            except SessionPasswordNeededError:
                if not password:
                    def _need_2fa() -> None:
                        self.verify_btn.set_sensitive(True)
                        self.login_status.set_text("2FA is enabled — enter your 2FA password above and click Verify.")
                        self.pass_entry.grab_focus()
                    GLib.idle_add(_need_2fa)
                    return
                await self.client.sign_in(password=password)
            GLib.idle_add(self._enter_main_view)
        except (PhoneCodeInvalidError, PhoneCodeExpiredError):
            def _bad_code() -> None:
                self.verify_btn.set_sensitive(True)
                self.login_status.set_text("Invalid or expired code. Please check or request a new code.")
            GLib.idle_add(_bad_code)
        except Exception as exc:
            def _err() -> None:
                self.verify_btn.set_sensitive(True)
                self.login_status.set_text(f"Sign-in failed: {exc}")
            GLib.idle_add(_err)

    def _enter_main_view(self) -> None:
        self.logout_btn.set_visible(True)
        self.tg_stack.set_visible_child_name("main")
        self._load_dialogs()

    def _on_logout_clicked(self, _btn: Gtk.Button) -> None:
        self.logout_btn.set_visible(False)
        self.worker.submit(self._async_logout())

    async def _async_logout(self) -> None:
        try:
            if self.client:
                await self.client.log_out()
                await self.client.disconnect()
                self.client = None
        except Exception:
            pass

        def _reset_ui() -> None:
            self.dialogs_cache.clear()
            self.current_chat = None
            self.current_messages.clear()
            self.otp_box.set_visible(False)
            self.code_entry.set_text("")
            self.pass_entry.set_text("")
            self.login_status.set_text("Signed out.")
            self.tg_stack.set_visible_child_name("login")

        GLib.idle_add(_reset_ui)

    # ── Dialogs & Messages ──
    def _load_dialogs(self) -> None:
        self.video_status_lbl.set_text("Loading Telegram chats and channels...")
        self.worker.submit(self._async_load_dialogs())

    async def _async_load_dialogs(self) -> None:
        try:
            assert self.client is not None
            dialogs = []
            async for d in self.client.iter_dialogs(limit=150):
                kind = "CH" if d.is_channel and not d.is_group else ("GRP" if d.is_group else "DM")
                last_msg = ""
                if d.message and getattr(d.message, "message", None):
                    last_msg = d.message.message.splitlines()[0].strip()[:40]
                elif d.message and getattr(d.message, "photo", None):
                    last_msg = "Photo"
                elif d.message and getattr(d.message, "document", None):
                    last_msg = "Video / File"
                last_time = d.date.strftime("%b %d") if d.date else ""
                dialogs.append({
                    "id": d.id,
                    "name": d.name or f"Chat {d.id}",
                    "kind": kind,
                    "preview": last_msg,
                    "date": last_time,
                    "entity": d.entity,
                })
            self.dialogs_cache = dialogs
            GLib.idle_add(self._render_chat_list)
            GLib.idle_add(
                self.video_status_lbl.set_text,
                f"Loaded {len(dialogs)} chats. Select a channel on the left.",
            )
        except Exception as exc:
            GLib.idle_add(self.video_status_lbl.set_text, f"Failed to load chats: {exc}")

    def _clear_listbox(self, lb: Gtk.ListBox) -> None:
        while True:
            row = lb.get_row_at_index(0)
            if row is None:
                break
            lb.remove(row)

    def _render_chat_list(self, *_args: Any) -> None:
        self.chat_list_generation += 1
        gen = self.chat_list_generation
        self._clear_listbox(self.chat_listbox)
        query = self.chat_search.get_text().strip().lower()

        pinned_ids: list[int] = list(self.cfg.get("pinned_chats", []))
        pinned_rank = {cid: idx for idx, cid in enumerate(pinned_ids)}

        ordered = sorted(
            self.dialogs_cache,
            key=lambda d: (0, pinned_rank[d["id"]]) if d["id"] in pinned_rank else (1, 0),
        )

        selected_row = None
        for item in ordered:
            if query and query not in item["name"].lower():
                continue
            is_pin = item["id"] in pinned_rank
            row = Gtk.ListBoxRow()
            row.chat_data = item  # type: ignore[attr-defined]
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.add_css_class("chat-row-pinned" if is_pin else "chat-row")

            avatar = self._make_avatar_widget(item["id"], item["name"], item["entity"], 44, gen)
            box.append(avatar)

            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            col.set_hexpand(True)
            col.set_valign(Gtk.Align.CENTER)

            top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name_lbl = Gtk.Label(label=item["name"])
            name_lbl.set_xalign(0)
            name_lbl.set_hexpand(True)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            name_lbl.add_css_class("title-label")
            top_line.append(name_lbl)

            if item["date"]:
                dt_lbl = Gtk.Label(label=item["date"])
                dt_lbl.add_css_class("msg-time")
                top_line.append(dt_lbl)
            col.append(top_line)

            bot_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            prev_lbl = Gtk.Label(label=item["preview"] or item["kind"])
            prev_lbl.set_xalign(0)
            prev_lbl.set_hexpand(True)
            prev_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            prev_lbl.add_css_class("dim-label")
            bot_line.append(prev_lbl)

            if is_pin:
                pin_badge = Gtk.Label(label="PIN")
                pin_badge.add_css_class("badge-pin")
                bot_line.append(pin_badge)
            col.append(bot_line)

            box.append(col)
            row.set_child(box)
            self.chat_listbox.append(row)
            if self.current_chat and item["id"] == self.current_chat["id"]:
                selected_row = row

        if selected_row is not None:
            self.chat_listbox.select_row(selected_row)

    def _on_chat_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        chat = getattr(row, "chat_data", None)
        if not chat:
            return
        if self.current_chat and self.current_chat["id"] == chat["id"] and self.current_messages:
            return
        self.current_chat = chat

        child = self.header_avatar_slot.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.header_avatar_slot.remove(child)
            child = nxt
        self.header_avatar_slot.append(
            self._make_avatar_widget(chat["id"], chat["name"], chat["entity"], 36, self.chat_list_generation, is_header=True)
        )
        self.chat_title_lbl.set_text(chat["name"])
        self._update_header_pin_btn()
        self._reset_and_load_current_chat()

    def _reset_and_load_current_chat(self) -> None:
        self.current_messages = []
        self.msg_offset_id = 0
        self.video_offset_id = 0
        self.doc_offset_id = 0
        self.photo_offset_id = 0
        self.has_more_msgs = True
        self.has_more_videos = True
        self.has_more_docs = True
        self.has_more_photos = True
        self.load_more_btn.set_sensitive(False)
        self.load_all_btn.set_sensitive(False)
        self._load_messages(append=False, load_all=False)

    def _load_messages(self, append: bool = False, load_all: bool = False) -> None:
        if not self.current_chat:
            return
        self.video_status_lbl.set_text("Loading entire channel history..." if load_all else "Fetching messages...")
        self.load_more_btn.set_sensitive(False)
        self.load_all_btn.set_sensitive(False)
        self.worker.submit(self._async_load_messages(self.current_chat, self.chat_filter_mode, append, load_all))

    async def _async_load_messages(self, chat: dict[str, Any], mode: str, append: bool, load_all: bool) -> None:
        try:
            assert self.client is not None
            batch_limit = None if load_all else 80
            found: list[dict[str, Any]] = []
            seen_ids = {m["id"] for m in self.current_messages} if append else set()

            m_off = self.msg_offset_id if append else 0
            v_off = self.video_offset_id if append else 0
            d_off = self.doc_offset_id if append else 0
            p_off = self.photo_offset_id if append else 0
            more_m = self.has_more_msgs if append else True
            more_v = self.has_more_videos if append else True
            more_d = self.has_more_docs if append else True
            more_p = self.has_more_photos if append else True

            if mode == "all":
                m_count = 0
                m_min = m_off
                async for msg in self.client.iter_messages(
                    chat["entity"],
                    limit=batch_limit,
                    offset_id=m_off,
                ):
                    m_count += 1
                    if m_min == 0 or msg.id < m_min:
                        m_min = msg.id
                    if msg.id in seen_ids:
                        continue
                    info = extract_message_info(msg, fallback_sender=chat["name"])
                    if info["kind"] == "text" and not info["text"]:
                        continue
                    seen_ids.add(msg.id)
                    found.append(info)
                m_off = m_min
                more_m = (batch_limit is not None) and (m_count >= batch_limit)
                more_any = more_m
            elif mode == "photos":
                p_count = 0
                p_min = p_off
                async for msg in self.client.iter_messages(
                    chat["entity"],
                    limit=batch_limit,
                    offset_id=p_off,
                    filter=InputMessagesFilterPhotos,
                ):
                    p_count += 1
                    if p_min == 0 or msg.id < p_min:
                        p_min = msg.id
                    info = extract_message_info(msg, fallback_sender=chat["name"])
                    if info["kind"] == "photo" and info["id"] not in seen_ids:
                        seen_ids.add(info["id"])
                        found.append(info)
                p_off = p_min
                more_p = (batch_limit is not None) and (p_count >= batch_limit)
                more_any = more_p
            else:
                if more_v:
                    v_count = 0
                    v_min = v_off
                    async for msg in self.client.iter_messages(
                        chat["entity"],
                        limit=batch_limit,
                        offset_id=v_off,
                        filter=InputMessagesFilterVideo,
                    ):
                        v_count += 1
                        if v_min == 0 or msg.id < v_min:
                            v_min = msg.id
                        info = extract_message_info(msg, fallback_sender=chat["name"])
                        if info["kind"] == "video" and info["id"] not in seen_ids:
                            seen_ids.add(info["id"])
                            found.append(info)
                    v_off = v_min
                    more_v = (batch_limit is not None) and (v_count >= batch_limit)

                if more_d:
                    d_count = 0
                    d_min = d_off
                    async for msg in self.client.iter_messages(
                        chat["entity"],
                        limit=batch_limit,
                        offset_id=d_off,
                        filter=InputMessagesFilterDocument,
                    ):
                        d_count += 1
                        if d_min == 0 or msg.id < d_min:
                            d_min = msg.id
                        info = extract_message_info(msg, fallback_sender=chat["name"])
                        if info["kind"] == "video" and info["id"] not in seen_ids:
                            seen_ids.add(info["id"])
                            found.append(info)
                    d_off = d_min
                    more_d = (batch_limit is not None) and (d_count >= batch_limit)
                more_any = more_v or more_d

            def _apply() -> None:
                if self.current_chat is None or self.current_chat["id"] != chat["id"]:
                    return
                if append:
                    merged = {m["id"]: m for m in self.current_messages}
                    for it in found:
                        merged[it["id"]] = it
                    self.current_messages = sorted(merged.values(), key=lambda x: x["id"], reverse=True)
                else:
                    self.current_messages = sorted(found, key=lambda x: x["id"], reverse=True)

                self.msg_offset_id = m_off
                self.video_offset_id = v_off
                self.doc_offset_id = d_off
                self.photo_offset_id = p_off
                self.has_more_msgs = more_m
                self.has_more_videos = more_v
                self.has_more_docs = more_d
                self.has_more_photos = more_p

                self.load_more_btn.set_sensitive(more_any)
                self.load_all_btn.set_sensitive(more_any)
                vid_cnt = sum(1 for m in self.current_messages if m["kind"] == "video")
                img_cnt = sum(1 for m in self.current_messages if m["kind"] == "photo")
                self.chat_sub_lbl.set_text(
                    f"{len(self.current_messages)} msgs  ·  {vid_cnt} videos  ·  {img_cnt} images"
                )
                suffix = " (click Older or All for more)" if more_any else " (all loaded)"
                self.video_status_lbl.set_text(f"Showing {len(self.current_messages)} message(s){suffix}")
                self._render_message_feed()

            GLib.idle_add(_apply)
        except Exception as exc:
            GLib.idle_add(self.video_status_lbl.set_text, f"Error loading messages: {exc}")

    def _chat_download_dir(self, chat: dict[str, Any]) -> Path:
        return self._base_dir() / sanitize_filename(chat["name"], max_len=60)

    def _thumb_cache_path(self, chat_id: int, msg_id: int) -> Path:
        return THUMB_CACHE_DIR / f"{chat_id}_{msg_id}.jpg"

    async def _async_fetch_thumb(
        self,
        msg: Any,
        thumb_path: Path,
        tw: int,
        th: int,
        thumb_stack: Gtk.Stack,
        picture: Gtk.Picture,
        generation: int,
    ) -> None:
        try:
            assert self.client is not None
            sem = self.worker.media_sem
            if sem is None:
                return
            async with sem:
                if generation != self.render_generation:
                    return
                THUMB_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                if not thumb_path.exists() or thumb_path.stat().st_size == 0:
                    tmp_path = thumb_path.with_suffix(".jpg.part")
                    result = await self.client.download_media(msg, thumb=-1, file=str(tmp_path))
                    if result and Path(result).exists() and Path(result).stat().st_size > 0:
                        Path(result).replace(thumb_path)
                    else:
                        tmp_path.unlink(missing_ok=True)
                        return

            if generation != self.render_generation:
                return

            def _apply_thumb() -> None:
                if generation != self.render_generation:
                    return
                if thumb_path.exists():
                    tex = load_scaled_texture(thumb_path, tw, th)
                    if tex is not None:
                        picture.set_paintable(tex)
                        thumb_stack.set_visible_child_name("img")

            GLib.idle_add(_apply_thumb)
        except Exception:
            pass

    def _render_message_feed(self, *_args: Any) -> None:
        self.render_generation += 1
        gen = self.render_generation
        self._clear_listbox(self.msg_listbox)
        if not self.current_chat:
            return

        chat = self.current_chat
        chat_id = chat["id"]
        query = self.msg_search.get_text().strip().lower()

        for item in self.current_messages:
            haystack = f"{item['title']} {item['text']} {item['orig_name']} {item['filename']}".lower()
            if query and query not in haystack:
                continue

            row = Gtk.ListBoxRow()
            wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            wrap.add_css_class("msg-wrap")

            if item["kind"] == "text":
                bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                bubble.set_halign(Gtk.Align.START)
                bubble.set_size_request(520, -1)
                bubble.add_css_class("msg-bubble")

                sender_lbl = Gtk.Label(label=item["sender"] or chat["name"])
                sender_lbl.add_css_class("msg-sender")
                sender_lbl.set_xalign(0)
                bubble.append(sender_lbl)

                body = Gtk.Label(label=item["text"])
                body.add_css_class("msg-body")
                body.set_xalign(0)
                body.set_wrap(True)
                body.set_max_width_chars(68)
                body.set_selectable(True)
                bubble.append(body)

                # Compact footer with Copy, Save, Timestamp
                ftr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                ftr.add_css_class("msg-action-bar")

                copy_btn = Gtk.Button(label="Copy")
                copy_btn.add_css_class("btn-mini")
                copy_btn.connect("clicked", lambda b, t=item["text"]: self._copy_with_feedback(t, b))
                ftr.append(copy_btn)

                is_saved_msg = self._is_msg_saved(chat_id, item["id"])
                save_btn = Gtk.Button(label="Saved" if is_saved_msg else "Save")
                save_btn.add_css_class("btn-mini-active" if is_saved_msg else "btn-mini")
                save_btn.connect("clicked", lambda b, c=chat, it=item: self._toggle_save_message(c, it, b))
                ftr.append(save_btn)

                tm = Gtk.Label(label=item["date"])
                tm.add_css_class("msg-time")
                tm.set_hexpand(True)
                tm.set_xalign(1)
                ftr.append(tm)
                bubble.append(ftr)

                wrap.append(bubble)
            else:
                wrap.append(self._build_media_card(chat, chat_id, item, gen))

            row.set_child(wrap)
            self.msg_listbox.append(row)

    def _build_media_card(self, chat: dict[str, Any], chat_id: int, item: dict[str, Any], gen: int) -> Gtk.Widget:
        """Authentic Telegram-style left-aligned vertical media card (video / photo / document)."""
        kind = item["kind"]
        is_video = kind == "video"
        is_photo = kind == "photo"
        saved_path = self._find_saved_path(chat, item)
        is_saved = saved_path is not None
        default_dest = self._chat_download_dir(chat) / item["filename"]
        play_target: dict[str, Path] = {"path": saved_path or default_dest}

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_halign(Gtk.Align.START)
        card.set_size_request(500 if (is_video or is_photo) else 540, -1)
        card.add_css_class("msg-bubble-card")

        # Channel / Sender name header (like Telegram)
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sender_lbl = Gtk.Label(label=item["sender"] or chat["name"])
        sender_lbl.add_css_class("msg-sender")
        sender_lbl.set_hexpand(True)
        sender_lbl.set_xalign(0)
        hdr.append(sender_lbl)

        default_tag = "VIDEO" if is_video else ("IMAGE" if is_photo else "FILE")
        status_badge = Gtk.Label(label="OFFLINE" if is_saved else default_tag)
        status_badge.add_css_class("badge-accent" if is_saved else "badge")
        hdr.append(status_badge)
        card.append(hdr)

        # Large Telegram-style 16:9 thumbnail preview for videos & photos
        thumb_path = self._thumb_cache_path(chat_id, item["id"])
        if is_video or is_photo:
            tw, th = (474, 266) if is_video else (474, 280)
            thumb_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            thumb_frame.set_size_request(tw, th)
            thumb_frame.set_hexpand(False)
            thumb_frame.set_vexpand(False)
            thumb_frame.add_css_class("thumb-frame")

            thumb_stack = Gtk.Stack()
            thumb_stack.set_size_request(tw, th)
            thumb_stack.set_transition_type(Gtk.StackTransitionType.NONE)

            placeholder = Gtk.Label(
                label=f"VIDEO  ·  {format_duration(item['duration'])}" if is_video else "IMAGE"
            )
            placeholder.add_css_class("thumb-placeholder")
            placeholder.set_halign(Gtk.Align.CENTER)
            placeholder.set_valign(Gtk.Align.CENTER)
            thumb_stack.add_named(placeholder, "placeholder")

            picture = Gtk.Picture()
            picture.set_size_request(tw, th)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            thumb_stack.add_named(picture, "img")

            if thumb_path.exists() and thumb_path.stat().st_size > 0:
                tex = load_scaled_texture(thumb_path, tw, th)
                if tex is not None:
                    picture.set_paintable(tex)
                    thumb_stack.set_visible_child_name("img")
                else:
                    thumb_stack.set_visible_child_name("placeholder")
            else:
                thumb_stack.set_visible_child_name("placeholder")
                if item.get("has_thumb"):
                    self.worker.submit(
                        self._async_fetch_thumb(item["msg"], thumb_path, tw, th, thumb_stack, picture, gen)
                    )

            thumb_frame.append(thumb_stack)
            card.append(thumb_frame)

        # Caption / Title body (just like Telegram's multi-line caption below video)
        if item["text"]:
            body = Gtk.Label(label=item["text"])
            body.add_css_class("msg-body")
            body.set_xalign(0)
            body.set_wrap(True)
            body.set_max_width_chars(62)
            body.set_selectable(True)
            card.append(body)
        else:
            title_lbl = Gtk.Label(label=item["title"])
            title_lbl.add_css_class("title-label")
            title_lbl.set_xalign(0)
            title_lbl.set_wrap(True)
            title_lbl.set_max_width_chars(62)
            title_lbl.set_selectable(True)
            card.append(title_lbl)

        # Compact file metadata line
        meta_parts = []
        if is_video:
            meta_parts.append(format_duration(item["duration"]))
        if item["size"] > 0:
            meta_parts.append(format_size(item["size"]))
        if item["orig_name"] and item["orig_name"] not in (item["text"] or ""):
            meta_parts.append(item["orig_name"])
        if meta_parts:
            meta_lbl = Gtk.Label(label="  ·  ".join(meta_parts))
            meta_lbl.add_css_class("dim-label")
            meta_lbl.set_xalign(0)
            meta_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            card.append(meta_lbl)

        # Progress bar & live download status
        dl_status_lbl = Gtk.Label(label="")
        dl_status_lbl.set_xalign(0)
        dl_status_lbl.add_css_class("dim-label")
        dl_status_lbl.set_visible(False)
        card.append(dl_status_lbl)

        key = (chat_id, item["id"])
        is_downloading = key in self.active_downloads

        prog = Gtk.ProgressBar()
        prog.set_visible(is_downloading)
        card.append(prog)

        # Clean Telegram-style action bar at bottom of bubble
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        actions.add_css_class("msg-action-bar")

        dl_btn = Gtk.Button(label="Cancel" if is_downloading else ("Re-download" if is_saved else "Download"))
        dl_btn.add_css_class("btn-subtle" if (is_saved or is_downloading) else "btn-primary")
        actions.append(dl_btn)

        save_as_btn = Gtk.Button(label="Save As…")
        save_as_btn.add_css_class("btn-subtle")
        actions.append(save_as_btn)

        vlc_btn = Gtk.Button(label="VLC" if is_video else "Open")
        vlc_btn.add_css_class("btn-primary")
        vlc_btn.set_visible(is_saved)
        vlc_btn.connect(
            "clicked",
            lambda _b, pt=play_target, vid=is_video: self._launch_player("vlc" if vid else "xdg-open", pt["path"]),
        )
        actions.append(vlc_btn)

        mpv_btn = Gtk.Button(label="mpv")
        mpv_btn.add_css_class("btn-subtle")
        mpv_btn.set_visible(is_saved and is_video)
        mpv_btn.connect("clicked", lambda _b, pt=play_target: self._launch_player("mpv", pt["path"]))
        actions.append(mpv_btn)

        copy_text = item["text"] or item["title"] or item["filename"]
        if copy_text:
            copy_btn = Gtk.Button(label="Copy")
            copy_btn.add_css_class("btn-mini")
            copy_btn.connect("clicked", lambda b, t=copy_text: self._copy_with_feedback(t, b))
            actions.append(copy_btn)

        is_saved_msg = self._is_msg_saved(chat_id, item["id"])
        save_msg_btn = Gtk.Button(label="Saved" if is_saved_msg else "Save")
        save_msg_btn.add_css_class("btn-mini-active" if is_saved_msg else "btn-mini")
        save_msg_btn.connect("clicked", lambda b, c=chat, it=item: self._toggle_save_message(c, it, b))
        actions.append(save_msg_btn)

        tm = Gtk.Label(label=item["time"] or item["date"])
        tm.add_css_class("msg-time")
        tm.set_hexpand(True)
        tm.set_xalign(1)
        actions.append(tm)

        card.append(actions)

        def _start_dl_to(
            dest: Path,
            v=item,
            c=chat,
            k=key,
            tp=thumb_path,
            pt=play_target,
            db=dl_btn,
            sb=save_as_btn,
            vb=vlc_btn,
            mb=mpv_btn,
            pb=prog,
            sl=dl_status_lbl,
            st=status_badge,
            is_vid=is_video,
        ) -> None:
            pt["path"] = dest
            self._start_or_cancel_download(v, c["entity"], dest, k, tp, db, sb, vb, mb, pb, sl, st, is_vid)

        dl_btn.connect("clicked", lambda _b, fn=_start_dl_to, d=default_dest: fn(d))

        def _on_save_as(_b: Gtk.Button, v=item, c=chat, k=key, fn=_start_dl_to) -> None:
            if k in self.active_downloads:
                return
            self._open_folder_and_name_dialog(
                title_text="Save File to Folder",
                confirm_label="Download Here",
                default_folder=sanitize_filename(c["name"], max_len=60),
                default_name=sanitize_filename(v["title"], max_len=100),
                ext=v["ext"],
                on_confirm=fn,
            )

        save_as_btn.connect("clicked", _on_save_as)
        return card

    def _start_or_cancel_download(
        self,
        item: dict[str, Any],
        chat_entity: Any,
        dest_path: Path,
        key: tuple[int, int],
        thumb_path: Path,
        dl_btn: Gtk.Button,
        save_as_btn: Gtk.Button,
        vlc_btn: Gtk.Button,
        mpv_btn: Gtk.Button,
        prog: Gtk.ProgressBar,
        status_lbl: Gtk.Label,
        status_badge: Gtk.Label,
        is_video: bool,
    ) -> None:
        if key in self.active_downloads:
            self.cancel_flags.add(key)
            dl_btn.set_sensitive(False)
            status_lbl.set_visible(True)
            status_lbl.set_text("Canceling...")
            return

        self.cancel_flags.discard(key)
        dl_btn.set_label("Cancel")
        dl_btn.remove_css_class("btn-primary")
        dl_btn.add_css_class("btn-subtle")
        save_as_btn.set_sensitive(False)
        prog.set_visible(True)
        prog.set_fraction(0.0)
        status_lbl.set_visible(True)
        status_lbl.set_text(f"Saving → {dest_path.parent.name}/{dest_path.name}...")

        fut = self.worker.submit(
            self._async_download_item(
                item, chat_entity, dest_path, key, thumb_path,
                dl_btn, save_as_btn, vlc_btn, mpv_btn, prog, status_lbl, status_badge, is_video
            )
        )
        self.active_downloads[key] = fut

    async def _async_download_item(
        self,
        item: dict[str, Any],
        chat_entity: Any,
        dest_path: Path,
        key: tuple[int, int],
        thumb_path: Path,
        dl_btn: Gtk.Button,
        save_as_btn: Gtk.Button,
        vlc_btn: Gtk.Button,
        mpv_btn: Gtk.Button,
        prog: Gtk.ProgressBar,
        status_lbl: Gtk.Label,
        status_badge: Gtk.Label,
        is_video: bool,
    ) -> None:
        part_path = dest_path.with_suffix(dest_path.suffix + ".part")
        start_ts = time.monotonic()
        last_ui_ts = 0.0

        def progress_cb(received: int, total: int) -> None:
            nonlocal last_ui_ts
            if key in self.cancel_flags:
                raise asyncio.CancelledError("Canceled by user")
            now = time.monotonic()
            if now - last_ui_ts < 0.2 and received < total:
                return
            last_ui_ts = now
            frac = min(1.0, received / total) if total > 0 else 0.0
            elapsed = max(0.1, now - start_ts)
            speed = received / elapsed

            def _update() -> None:
                prog.set_fraction(frac)
                status_lbl.set_text(
                    f"Downloading {frac * 100:.0f}%  ·  {format_size(received)} / {format_size(total)}  ·  {format_size(int(speed))}/s"
                )

            GLib.idle_add(_update)

        try:
            assert self.client is not None
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            await parallel_download_document(
                client=self.client,
                chat_entity=chat_entity,
                msg=item["msg"],
                part_path=part_path,
                cancel_check=lambda: key in self.cancel_flags,
                progress_cb=progress_cb,
                workers=PARALLEL_WORKERS,
            )
            part_path.replace(dest_path)

            lib_key = f"{key[0]}:{key[1]}"
            self.library[lib_key] = {
                "path": str(dest_path),
                "thumb": str(dest_path if item["kind"] == "photo" else (thumb_path if thumb_path.exists() else "")),
            }
            save_library(self.library)

            def _done() -> None:
                prog.set_visible(False)
                dl_btn.set_label("Re-download")
                dl_btn.remove_css_class("btn-primary")
                dl_btn.add_css_class("btn-subtle")
                dl_btn.set_sensitive(True)
                save_as_btn.set_sensitive(True)
                vlc_btn.set_visible(True)
                if is_video:
                    mpv_btn.set_visible(True)
                status_badge.set_label("OFFLINE")
                status_badge.remove_css_class("badge")
                status_badge.add_css_class("badge-accent")
                status_lbl.set_visible(False)
                self._refresh_downloads_view()

            GLib.idle_add(_done)
        except asyncio.CancelledError:
            part_path.unlink(missing_ok=True)

            def _canceled() -> None:
                prog.set_visible(False)
                dl_btn.set_label("Download")
                dl_btn.remove_css_class("btn-subtle")
                dl_btn.add_css_class("btn-primary")
                dl_btn.set_sensitive(True)
                save_as_btn.set_sensitive(True)
                status_lbl.set_text("Download canceled.")

            GLib.idle_add(_canceled)
        except Exception as exc:
            part_path.unlink(missing_ok=True)

            def _failed() -> None:
                prog.set_visible(False)
                dl_btn.set_label("Retry")
                dl_btn.set_sensitive(True)
                save_as_btn.set_sensitive(True)
                status_lbl.set_text(f"Error: {exc}")

            GLib.idle_add(_failed)
        finally:
            self.active_downloads.pop(key, None)
            self.cancel_flags.discard(key)

    def _launch_player(self, player: str, path: Path) -> None:
        if not path.exists():
            return
        subprocess.Popen(
            [player, str(path)],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def _on_open_folder(self, _btn: Gtk.Button) -> None:
        subprocess.Popen(
            ["xdg-open", str(self._base_dir())],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def main() -> int:
    app = ChrysalisTgLecturesApp()
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
