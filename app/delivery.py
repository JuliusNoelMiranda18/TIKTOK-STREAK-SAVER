import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError

from app import config, db, downloader, matcher

log = logging.getLogger("delivery")
_locks = defaultdict(asyncio.Lock)  # per friend: concurrent prepares would add duplicate ready rows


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
    async with _locks[friend["id"]]:
        return await _prepare(friend)


async def _prepare(friend) -> int:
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


async def post_video(bot, friend, v) -> bool:
    """Post one ready video card in the friend's topic; True if sent as a playable video."""
    chat = dict(chat_id=config.GROUP_CHAT_ID, message_thread_id=friend["topic_id"])
    text = f"@{v['tag']} · {_views(v['views'])} views"
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("▶️ Open in TikTok", url=v["url"]),
        InlineKeyboardButton("🔄 Skip", callback_data=f"skip:{v['delivery_id']}"),
    ]])
    try:
        with open(_file(v["tiktok_id"]), "rb") as f:
            msg = await bot.send_video(
                **chat, video=f, caption=text, supports_streaming=True, reply_markup=markup
            )
        db.mark_delivered(v["delivery_id"], msg.video.file_id, msg.message_id)
        ok = True
    except (OSError, TelegramError):
        log.exception("send_video failed for %s, sending link", v["tiktok_id"])
        msg = await bot.send_message(**chat, text=f"{text}\n{v['url']}", reply_markup=markup)
        db.mark_delivered(v["delivery_id"], None, msg.message_id)
        ok = False
    _drop_file(v)
    return ok


async def deliver_friend(bot, friend) -> int:
    videos = db.ready_videos(friend["id"])[: friend["daily_count"]]
    if not videos:
        return 0
    chat = dict(chat_id=config.GROUP_CHAT_ID, message_thread_id=friend["topic_id"])
    for v in videos:
        await post_video(bot, friend, v)
    db.ensure_day(friend["id"], _today())
    done = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Done", callback_data=f"done:{friend['id']}")]])
    await bot.send_message(**chat, text=f"{friend['name']} · 0/{len(videos)} sent", reply_markup=done)
    return len(videos)


async def skip(bot, delivery_id) -> str:
    """Replace a posted video with the next ready one. Returns "ok" or a message for the owner."""
    d = db.get_delivery(delivery_id)
    if not d or d["status"] != "delivered":
        return "Already skipped"
    db.set_status(delivery_id, "skipped")  # row stays: the video never returns for this friend
    try:
        await bot.delete_message(chat_id=config.GROUP_CHAT_ID, message_id=d["message_id"])
    except TelegramError:
        log.exception("couldn't delete skipped message %s", d["message_id"])
    friend = db.get_friend_by_id(d["friend_id"])
    ready = db.ready_videos(friend["id"])
    if not ready:
        await prepare_friend(friend)
        ready = db.ready_videos(friend["id"])
    if not ready:
        return "No more videos right now"
    await post_video(bot, friend, ready[0])
    return "ok"


async def more(bot, friend, n) -> int:
    """Post up to n extra ready videos (newest first); prepare once if too few are ready."""
    ready = db.ready_videos(friend["id"])
    if len(ready) < n:
        await prepare_friend(friend)
        ready = db.ready_videos(friend["id"])
    for v in ready[:n]:
        await post_video(bot, friend, v)
    return len(ready[:n])


def mark_done(friend_id) -> str | None:
    """Mark today done. Returns the friend's name, or None if already done (or friend gone)."""
    friend, today = db.get_friend_by_id(friend_id), _today()
    if not friend or db.is_done(friend_id, today):
        return None
    db.mark_done(friend_id, today)
    return friend["name"]


async def deliver_all(bot) -> dict[str, int]:
    return {f["name"]: await deliver_friend(bot, f) for f in db.list_friends(include_paused=False)}
