import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError

from app import config, db, discovery, downloader, matcher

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


def _done_markup(friend):
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Done", callback_data=f"done:{friend['id']}")]])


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
    candidates = matcher.preload_order(friend, ready + fresh)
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
        InlineKeyboardButton("✅ Done", callback_data=f"sent:{v['delivery_id']}"),
    ]])
    try:
        with open(_file(v["tiktok_id"]), "rb") as f:
            msg = await bot.send_video(
                **chat, video=f, caption=text, supports_streaming=True, reply_markup=markup
            )
        db.mark_delivered(v["delivery_id"], msg.video.file_id, msg.message_id, _today())
        ok = True
    except (OSError, TelegramError):
        log.exception("send_video failed for %s, sending link", v["tiktok_id"])
        try:
            msg = await bot.send_message(**chat, text=f"{text}\n{v['url']}", reply_markup=markup)
        except TelegramError:
            log.exception("link fallback failed for %s", v["tiktok_id"])
            return False  # row stays ready, file kept for the next try
        db.mark_delivered(v["delivery_id"], None, msg.message_id, _today())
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
    today = _today()
    db.ensure_day(friend["id"], today)
    msg = await bot.send_message(
        **chat, text=f"{friend['name']} · 0/{friend['daily_count']} sent", reply_markup=_done_markup(friend)
    )
    db.set_setting(f"summary:{friend['id']}:{today}", msg.message_id)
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
        await _notice(bot, friend, "Preparing more videos…")
        ready = await _refill(friend)
        if not ready:
            return "No more videos right now"
        await _notice(bot, friend, f"✅ Done preparing: {len(ready)} videos ready")
    await post_video(bot, friend, ready[0])
    return "ok"


async def _notice(bot, friend, text):
    """Status message in the friend's topic; a slow Telegram must not stop the skip."""
    try:
        await bot.send_message(chat_id=config.GROUP_CHAT_ID, message_thread_id=friend["topic_id"], text=text)
    except TelegramError:
        log.exception("notice failed for %s: %s", friend["name"], text)


async def _refill(friend) -> list:
    """Prepare; if still nothing is ready, fetch deeper from this friend's creators and prepare again.
    Not called under the friend's lock (prepare_friend takes it)."""
    await prepare_friend(friend)
    if not db.ready_videos(friend["id"]):
        await discovery.discover(friend["tags"], per_creator=100)
        await prepare_friend(friend)
    return db.ready_videos(friend["id"])


async def more(bot, friend, n) -> tuple[int, int | None]:
    """Post up to n extra ready videos (newest first); prepare once if too few are ready.
    Returns (posted, ready count after the refill, or None if no refill ran)."""
    ready, refilled = db.ready_videos(friend["id"]), None
    if len(ready) < n:
        ready = await _refill(friend)
        refilled = len(ready)
    for v in ready[:n]:
        await post_video(bot, friend, v)
    return len(ready[:n]), refilled


def mark_done(friend_id) -> str | None:
    """Mark today done. Returns the friend's name, or None if already done (or friend gone)."""
    friend, today = db.get_friend_by_id(friend_id), _today()
    if not friend or db.is_done(friend_id, today):
        return None
    db.mark_done(friend_id, today)
    return friend["name"]


async def mark_sent(bot, delivery_id) -> bool:
    """Mark one posted video sent and update today's summary. False if it isn't 'delivered'."""
    d = db.get_delivery(delivery_id)
    if not d or d["status"] != "delivered":
        return False
    db.set_status(delivery_id, "sent")
    friend, today = db.get_friend_by_id(d["friend_id"]), _today()
    sent = db.sent_count(friend["id"], today)
    if sent >= friend["daily_count"]:
        db.mark_done(friend["id"], today)
        text, markup = f"{friend['name']} · ✅ Sent", None
    else:
        text, markup = f"{friend['name']} · {sent}/{friend['daily_count']} sent", _done_markup(friend)
    summary = db.get_setting(f"summary:{friend['id']}:{today}")
    if summary:
        try:
            await bot.edit_message_text(
                text, chat_id=config.GROUP_CHAT_ID, message_id=int(summary), reply_markup=markup
            )
        except TelegramError:
            log.exception("couldn't update summary for %s", friend["name"])
    return True


async def deliver_all(bot) -> dict[str, int | str]:
    """{name: posted count, or "failed: <reason>"}; one friend's error doesn't stop the others."""
    res = {}
    for f in db.list_friends(include_paused=False):
        try:
            res[f["name"]] = await deliver_friend(bot, f)
        except Exception as e:
            log.exception("delivery failed for %s", f["name"])
            res[f["name"]] = f"failed: {e}"
    return res
