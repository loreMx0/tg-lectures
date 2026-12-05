#!/usr/bin/env python3
"""
Chrysalis TG Lectures — Headless JSON-Lines Telethon Worker for tg-tui
Reuses the existing saved Telethon session, pinned channels, library.json, saved_messages.json,
and 4x parallel MTProto chunk downloader.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from telethon import TelegramClient
from telethon.errors import FileReferenceExpiredError, FloodWaitError
from telethon.network import MTProtoSender
from telethon.tl.alltlobjects import LAYER
from telethon.tl.functions import InvokeWithLayerRequest
from telethon.tl.functions.auth import ExportAuthorizationRequest, ImportAuthorizationRequest
from telethon.tl.functions.upload import GetFileRequest
from telethon.tl.types import (
    DocumentAttributeFilename,
    DocumentAttributeVideo,
    InputDocumentFileLocation,
    InputMessagesFilterDocument,
    InputMessagesFilterPhotos,
    InputMessagesFilterVideo,
)

CONFIG_DIR = Path.home() / ".config" / "chrysalis-tg-lectures"
CONFIG_FILE = CONFIG_DIR / "config.json"
LIBRARY_FILE = CONFIG_DIR / "library.json"
SAVED_MSGS_FILE = CONFIG_DIR / "saved_messages.json"
DATA_DIR = Path.home() / ".local" / "share" / "chrysalis-tg-lectures"
SESSION_PATH = DATA_DIR / "session"
DEFAULT_DOWNLOAD_DIR = Path.home() / "Videos" / "Lectures"

VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".ts")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
ALL_MEDIA_EXTS = VIDEO_EXTS + IMAGE_EXTS
CHUNK_SIZE = 512 * 1024
PARALLEL_WORKERS = 4


def emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def sanitize_filename(name: str, max_len: int = 110) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned or "lecture")[:max_len].rstrip(" .")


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


def format_duration(seconds: int | float | None) -> str:
    if not seconds:
        return "--:--"
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def extract_msg(msg: Any, chat_name: str) -> dict[str, Any]:
    doc = getattr(msg, "document", None)
    photo = getattr(msg, "photo", None)
    raw_text = (getattr(msg, "message", "") or "").strip()
    date_str = msg.date.strftime("%Y-%m-%d %H:%M") if getattr(msg, "date", None) else ""

    sender_name = chat_name
    sender = getattr(msg, "sender", None)
    if sender is not None:
        title = getattr(sender, "title", None)
        first = getattr(sender, "first_name", None) or ""
        last = getattr(sender, "last_name", None) or ""
        uname = getattr(sender, "username", None) or ""
        sender_name = title or (f"{first} {last}".strip()) or uname or chat_name

    is_video = False
    is_photo = photo is not None
    is_doc = doc is not None
    duration = 0
    orig_name = ""
    size = 0
    ext = ".jpg" if is_photo else ".mp4"

    if doc is not None:
        mime = (getattr(doc, "mime_type", "") or "").lower()
        is_video = mime.startswith("video/")
        if mime.startswith("image/"):
            is_photo = True
        size = getattr(doc, "size", 0) or 0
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
            if "." in orig_name:
                if (is_video and suf in VIDEO_EXTS) or (is_photo and suf in IMAGE_EXTS) or (not is_video and not is_photo):
                    ext = suf

    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    first_ln = lines[0] if lines else ""
    orig_stem = Path(orig_name).stem if orig_name else ""

    if is_video:
        kind = "video"
        best = first_ln or orig_stem or f"Lecture #{msg.id}"
        for ln in lines:
            if ln.lower().startswith("title:"):
                best = ln.split(":", 1)[1].strip() or best
                break
        title = strip_known_ext(best, VIDEO_EXTS)
        filename = f"{msg.id}_{sanitize_filename(title)}{ext}"
    elif is_photo:
        kind = "photo"
        title = strip_known_ext(first_ln or orig_stem or f"Image #{msg.id}", IMAGE_EXTS)
        filename = f"{msg.id}_{sanitize_filename(title)}{ext}"
    elif is_doc:
        kind = "doc"
        title = orig_name or first_ln or f"Document #{msg.id}"
        filename = f"{msg.id}_{sanitize_filename(Path(title).stem)}{ext}"
    else:
        kind = "text"
        title = first_ln[:120]
        filename = ""

    return {
        "id": msg.id,
        "kind": kind,
        "sender": sender_name,
        "text": raw_text,
        "title": title[:160],
        "ext": ext,
        "filename": filename,
        "size": size,
        "duration": format_duration(duration) if is_video else "",
        "date": date_str,
    }


async def create_dc_sender(client: TelegramClient, dc_id: int) -> MTProtoSender:
    dc = await client._get_dc(dc_id)
    same_dc = dc_id == client.session.dc_id
    sender = MTProtoSender(client.session.auth_key if same_dc else None, loggers=client._log)
    await sender.connect(
        client._connection(
            dc.ip_address, dc.port, dc.id,
            loggers=client._log, proxy=client._proxy, local_addr=client._local_addr,
        )
    )
    if not same_dc:
        auth = await client(ExportAuthorizationRequest(dc_id))
        init_req = copy.copy(client._init_request)
        init_req.query = ImportAuthorizationRequest(id=auth.id, bytes=auth.bytes)
        await sender.send(InvokeWithLayerRequest(LAYER, init_req))
    return sender


async def parallel_download(
    client: TelegramClient,
    entity: Any,
    msg: Any,
    part_path: Path,
    cancel_ev: asyncio.Event,
    progress_cb: Any,
) -> None:
    doc = getattr(msg, "document", None)
    if doc is None or not getattr(doc, "size", 0) or int(doc.size) < 2 * 1024 * 1024:
        await client.download_media(msg, file=str(part_path), progress_callback=progress_cb)
        return

    total_size = int(doc.size)
    dc_id = int(doc.dc_id)
    loc_holder = [
        InputDocumentFileLocation(
            id=doc.id, access_hash=doc.access_hash, file_reference=doc.file_reference, thumb_size=""
        )
    ]
    ref_lock = asyncio.Lock()

    async def refresh_ref() -> None:
        async with ref_lock:
            fresh = await client.get_messages(entity, ids=msg.id)
            if fresh and getattr(fresh, "document", None):
                fd = fresh.document
                loc_holder[0] = InputDocumentFileLocation(
                    id=fd.id, access_hash=fd.access_hash, file_reference=fd.file_reference, thumb_size=""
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
        n = min(PARALLEL_WORKERS, max(1, len(offsets)))
        created = await asyncio.gather(*[create_dc_sender(client, dc_id) for _ in range(n)], return_exceptions=True)
        senders = [s for s in created if isinstance(s, MTProtoSender)]
        if not senders:
            fh.close()
            await client.download_media(msg, file=str(part_path), progress_callback=progress_cb)
            return

        async def worker(idx: int) -> None:
            nonlocal received
            sender = senders[idx]
            while not queue.empty():
                if cancel_ev.is_set():
                    raise asyncio.CancelledError()
                try:
                    offset = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                chunk: bytes | None = None
                for attempt in range(5):
                    if cancel_ev.is_set():
                        raise asyncio.CancelledError()
                    try:
                        res = await sender.send(
                            GetFileRequest(location=loc_holder[0], offset=offset, limit=CHUNK_SIZE, precise=True)
                        )
                        chunk = res.bytes
                        break
                    except FileReferenceExpiredError:
                        await refresh_ref()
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
                        senders[idx] = sender
                if chunk is None:
                    raise RuntimeError(f"Failed chunk {offset}")
                fh.seek(offset)
                fh.write(chunk)
                received += len(chunk)
                progress_cb(min(received, total_size), total_size)

        await asyncio.gather(*[worker(i) for i in range(len(senders))])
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


class WorkerDaemon:
    def __init__(self) -> None:
        self.cfg = load_json(CONFIG_FILE, {})
        self.library: dict[str, dict[str, str]] = load_json(LIBRARY_FILE, {})
        self.client: TelegramClient | None = None
        self.entities: dict[int, Any] = {}
        self.chat_names: dict[int, str] = {}
        self.msg_cache: dict[tuple[int, int], Any] = {}
        self.active_dl_tasks: dict[str, tuple[asyncio.Task, asyncio.Event]] = {}

    def base_dir(self) -> Path:
        d = Path(self.cfg.get("download_dir", str(DEFAULT_DOWNLOAD_DIR)))
        d.mkdir(parents=True, exist_ok=True)
        return d

    async def start(self) -> None:
        api_id = str(self.cfg.get("api_id", "")).strip()
        api_hash = str(self.cfg.get("api_hash", "")).strip()
        if not api_id.isdigit() or not api_hash or not Path(f"{SESSION_PATH}.session").exists():
            emit({"event": "ready", "authorized": False, "error": "Sign in once via TG Lectures Downloader GUI first."})
            return

        client = TelegramClient(str(SESSION_PATH), int(api_id), api_hash)
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            emit({"event": "ready", "authorized": False, "error": "Telegram session expired."})
            return

        self.client = client
        me = await client.get_me()
        emit({
            "event": "ready",
            "authorized": True,
            "user": getattr(me, "first_name", "") or getattr(me, "username", "Telegram"),
        })

    async def handle_cmd(self, req: dict[str, Any]) -> None:
        cmd = req.get("cmd", "")
        if cmd == "dialogs":
            await self.cmd_dialogs()
        elif cmd == "messages":
            await self.cmd_messages(req)
        elif cmd == "download":
            self.cmd_download(req)
        elif cmd == "cancel":
            self.cmd_cancel(req)

    async def cmd_dialogs(self) -> None:
        if not self.client:
            emit({"event": "error", "message": "Not connected to Telegram."})
            return
        dialogs = []
        async for d in self.client.iter_dialogs(limit=150):
            kind = "CH" if d.is_channel and not d.is_group else ("GRP" if d.is_group else "DM")
            preview = ""
            if d.message and getattr(d.message, "message", None):
                preview = d.message.message.splitlines()[0].strip()[:44]
            elif d.message and getattr(d.message, "photo", None):
                preview = "[Photo]"
            elif d.message and getattr(d.message, "document", None):
                preview = "[Video / File]"
            self.entities[d.id] = d.entity
            self.chat_names[d.id] = d.name or f"Chat {d.id}"
            dialogs.append({
                "id": d.id,
                "name": self.chat_names[d.id],
                "kind": kind,
                "preview": preview,
                "date": d.date.strftime("%b %d") if d.date else "",
            })
        emit({"event": "dialogs", "items": dialogs})

    async def cmd_messages(self, req: dict[str, Any]) -> None:
        if not self.client:
            return
        chat_id = int(req["chat_id"])
        mode = req.get("mode", "all")
        offset_id = int(req.get("offset_id", 0))
        raw_limit = int(req.get("limit", 0))
        limit = None if raw_limit <= 0 else raw_limit
        entity = self.entities.get(chat_id)
        if entity is None:
            emit({"event": "error", "message": "Chat not loaded."})
            return
        chat_name = self.chat_names.get(chat_id, str(chat_id))
        items: list[dict[str, Any]] = []
        seen: set[int] = set()
        min_id = offset_id

        async def collect(flt: Any, lim: int | None) -> None:
            nonlocal min_id
            async for msg in self.client.iter_messages(entity, limit=lim, offset_id=offset_id, filter=flt):
                if min_id == 0 or msg.id < min_id:
                    min_id = msg.id
                if msg.id in seen:
                    continue
                info = extract_msg(msg, chat_name)
                if mode == "videos" and info["kind"] != "video":
                    continue
                if mode == "photos" and info["kind"] != "photo":
                    continue
                if info["kind"] == "text" and not info["text"]:
                    continue
                seen.add(msg.id)
                self.msg_cache[(chat_id, msg.id)] = msg
                # Check if saved offline
                lib_entry = self.library.get(f"{chat_id}:{msg.id}")
                saved_path = ""
                if lib_entry and Path(lib_entry.get("path", "")).exists():
                    saved_path = lib_entry["path"]
                elif info["filename"]:
                    dp = self.base_dir() / sanitize_filename(chat_name, 60) / info["filename"]
                    if dp.exists():
                        saved_path = str(dp)
                info["saved_path"] = saved_path
                items.append(info)

        if mode == "all":
            await collect(None, limit)
        elif mode == "photos":
            await collect(InputMessagesFilterPhotos, limit)
        else:
            await collect(InputMessagesFilterVideo, limit)
            await collect(InputMessagesFilterDocument, limit)

        items.sort(key=lambda x: x["id"], reverse=True)
        emit({"event": "messages", "chat_id": chat_id, "mode": mode, "append": offset_id > 0, "min_id": min_id, "items": items})

    def cmd_download(self, req: dict[str, Any]) -> None:
        chat_id = int(req["chat_id"])
        msg_id = int(req["msg_id"])
        key = f"{chat_id}:{msg_id}"
        if key in self.active_dl_tasks:
            return
        cancel_ev = asyncio.Event()
        task = asyncio.create_task(self._run_download(req, key, cancel_ev))
        self.active_dl_tasks[key] = (task, cancel_ev)

    def cmd_cancel(self, req: dict[str, Any]) -> None:
        key = str(req.get("key", ""))
        pair = self.active_dl_tasks.get(key)
        if pair:
            pair[1].set()

    async def _run_download(self, req: dict[str, Any], key: str, cancel_ev: asyncio.Event) -> None:
        chat_id = int(req["chat_id"])
        msg_id = int(req["msg_id"])
        entity = self.entities.get(chat_id)
        msg = self.msg_cache.get((chat_id, msg_id))
        if not self.client or entity is None or msg is None:
            emit({"event": "dl_error", "key": key, "error": "Message not cached."})
            self.active_dl_tasks.pop(key, None)
            return

        chat_name = self.chat_names.get(chat_id, str(chat_id))
        info = extract_msg(msg, chat_name)
        folder_rel = sanitize_folder_rel(req.get("folder", "")) or sanitize_filename(chat_name, 60)
        custom_name = strip_known_ext(req.get("name", "").strip())
        fname = f"{sanitize_filename(custom_name, 120)}{info['ext']}" if custom_name else info["filename"]
        dest = self.base_dir() / folder_rel / fname
        part = dest.with_suffix(dest.suffix + ".part")

        start_ts = time.monotonic()
        last_emit = 0.0

        def progress_cb(received: int, total: int) -> None:
            nonlocal last_emit
            if cancel_ev.is_set():
                raise asyncio.CancelledError()
            now = time.monotonic()
            if now - last_emit < 0.2 and received < total:
                return
            last_emit = now
            speed = received / max(0.1, now - start_ts)
            emit({
                "event": "dl_progress",
                "key": key,
                "name": dest.name,
                "received": received,
                "total": total,
                "speed": int(speed),
            })

        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            await parallel_download(self.client, entity, msg, part, cancel_ev, progress_cb)
            part.replace(dest)
            self.library[key] = {"path": str(dest), "thumb": str(dest) if info["kind"] == "photo" else ""}
            save_json(LIBRARY_FILE, self.library)
            emit({"event": "dl_done", "key": key, "path": str(dest), "name": dest.name})
        except asyncio.CancelledError:
            part.unlink(missing_ok=True)
            emit({"event": "dl_canceled", "key": key})
        except Exception as exc:
            part.unlink(missing_ok=True)
            emit({"event": "dl_error", "key": key, "error": str(exc)})
        finally:
            self.active_dl_tasks.pop(key, None)


async def main() -> None:
    daemon = WorkerDaemon()
    await daemon.start()
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await loop.connect_read_pipe(lambda: protocol, sys.stdin)

    while True:
        raw = await reader.readline()
        if not raw:
            break
        line = raw.decode("utf-8", errors="ignore").strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if req.get("cmd") == "quit":
                break
            asyncio.create_task(daemon.handle_cmd(req))
        except Exception as exc:
            emit({"event": "error", "message": str(exc)})

    if daemon.client:
        await daemon.client.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
