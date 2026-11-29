import asyncio
import logging
from datetime import datetime
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError

from app import config, db, downloader, matcher

log = logging.getLogger("delivery")


def _today():
    return datetime.now(config.TZ).date().isoformat()


def _file(tiktok_id):
    return Path(config.TMP_DIR) / f"{tiktok_id}.mp4"


def _drop_file(v):
    # Call after the row's status changed: another friend may still need the file.
    if not db.ready_count(v["id"]):
        _file(v["tiktok_id"]).unlink(missing_ok=True)


def _views(n):
    n = n or 0
    for div, suffix in ((1_000_000, "M"), (1_000, "K")):
        if n >= div:
            return f"{n / div:.1f}{suffix}"
    return str(n)


async def prepare_friend(friend) -> int:
    size = matcher.preload_size(friend)
    ready = db.ready_videos(friend["id"])
    fresh = db.unused_videos(friend["id"], friend["tags"])
    candidates = sorted(ready + fresh, key=lambda v: int(v["tiktok_id"]), reverse=True)
    kept, added = set(), 0
    today = _today()
    for v in candidates:
        if len(kept) >= size:
            break
        if "delivery_id" in v:
            kept.add(v["id"])
            continue
        path = await asyncio.to_thread(downloader.download, v["url"], v["tiktok_id"])
        if path:
            db.add_delivery(friend["id"], v["id"], today, "ready")
            kept.add(v["id"])
            added += 1
        else:
            db.add_delivery(friend["id"], v["id"], today, "failed")  # never retried
    for v in ready:
        if v["id"] not in kept:
            db.delete_delivery(v["delivery_id"])
            _drop_file(v)
    return added


async def prepare_all() -> dict[str, int]:
    return {f["name"]: await prepare_friend(f) for f in db.list_friends(include_paused=False)}


async def deliver_friend(bot, friend) -> int:
    videos = db.ready_videos(friend["id"])[: friend["daily_count"]]
    if not videos:
        return 0
    chat = dict(chat_id=config.GROUP_CHAT_ID, message_thread_id=friend["topic_id"])
    for v in videos:
        text = f"@{v['tag']} · {_views(v['views'])} views"
        markup = InlineKeyboardMarkup([[
            InlineKeyboardButton("▶️ Open in TikTok", url=v["url"]),
            InlineKeyboardButton("🔄 Skip", callback_data=f"skip:{v['delivery_id']}"),
        ]])
        path = _file(v["tiktok_id"])
        try:
            with open(path, "rb") as f:
                msg = await bot.send_video(
                    **chat, video=f, caption=text, supports_streaming=True, reply_markup=markup
                )
            db.mark_delivered(v["delivery_id"], msg.video.file_id, msg.message_id)
            _drop_file(v)
        except (OSError, TelegramError):
            log.exception("send_video failed for %s, sending link", v["tiktok_id"])
            msg = await bot.send_message(**chat, text=f"{text}\n{v['url']}", reply_markup=markup)
            db.mark_delivered(v["delivery_id"], None, msg.message_id)
            _drop_file(v)
    db.ensure_day(friend["id"], _today())
    done = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Done", callback_data=f"done:{friend['id']}")]])
    await bot.send_message(**chat, text=f"{friend['name']} · 0/{len(videos)} sent", reply_markup=done)
    return len(videos)


async def deliver_all(bot) -> dict[str, int]:
    return {f["name"]: await deliver_friend(bot, f) for f in db.list_friends(include_paused=False)}
