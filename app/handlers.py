import logging
import re
import sqlite3
from datetime import datetime

from telegram import InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, MessageHandler, filters

from app import config, db, delivery, discovery, jobs

# Empty when OWNER_ID is None; allow_empty=False (default) then lets nobody through.
OWNER = filters.User(user_id=config.OWNER_ID)
TEXT = filters.TEXT & ~filters.COMMAND & OWNER

log = logging.getLogger("handlers")

NAME, TAGS, COUNT = range(3)
STREAK = 5  # 3, 4 are the edit states


async def _quiet(coro):
    """Status messages must not abort a command (Telegram sometimes answers late)."""
    try:
        return await coro
    except TelegramError:
        log.exception("status message failed")


async def addfriend(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Friend's name?")
    return NAME


async def got_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.message.text.strip()
    if not name:
        await update.message.reply_text("Friend's name?")
        return NAME
    if db.get_friend(name):
        await update.message.reply_text(f"{name} already exists.")
        return ConversationHandler.END
    context.user_data["name"] = name
    await update.message.reply_text("Creators? (TikTok usernames, comma separated, e.g. nba, houseofhighlights)")
    return TAGS


async def got_tags(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    tags = [t for t in re.split(r"[,\s]+", update.message.text) if t.strip().lstrip("#@")]
    if not tags:
        await update.message.reply_text("Creators? (TikTok usernames, comma separated, e.g. nba, houseofhighlights)")
        return TAGS
    context.user_data["tags"] = tags
    await update.message.reply_text("Videos per day? (1–5)")
    return COUNT


async def got_count(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if not (text.isdigit() and 1 <= int(text) <= 5):
        await update.message.reply_text("Videos per day? (1–5)")
        return COUNT
    context.user_data["count"] = int(text)
    await update.message.reply_text(f"Current streak with {context.user_data['name']}? (days, 0 if new)")
    return STREAK


async def got_streak(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    name, tags, count = context.user_data["name"], context.user_data["tags"], context.user_data["count"]
    if not (text.isdecimal() and int(text) <= 9999):
        await update.message.reply_text(f"Current streak with {name}? (days, 0 if new)")
        return STREAK
    streak = int(text)
    try:
        topic = await context.bot.create_forum_topic(chat_id=config.GROUP_CHAT_ID, name=name)
    except TelegramError as e:
        await update.message.reply_text(f"Couldn't create topic: {e.message}")
        return ConversationHandler.END
    try:
        db.add_friend(name, tags, count, topic.message_thread_id, streak)
    except sqlite3.IntegrityError:
        await update.message.reply_text(f"{name} already exists.")
        return ConversationHandler.END
    await context.bot.send_message(
        chat_id=config.GROUP_CHAT_ID,
        message_thread_id=topic.message_thread_id,
        text=f"Videos for {name} will appear here.",
    )
    saved = db.get_friend(name)["tags"]
    await update.message.reply_text(f"Added {name} · {_tags_str(saved)} · {count}/day · 🔥{streak}")
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END


EDIT_TAGS, EDIT_COUNT = range(3, 5)


def _tags_str(tags):
    return " ".join("@" + t for t in tags)


async def friends(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.list_friends()
    if not rows:
        await update.message.reply_text("No friends yet. Use /addfriend.")
        return
    await update.message.reply_text("\n".join(
        f"{f['name']} · {_tags_str(f['tags'])} · {f['daily_count']}/day · {'paused' if f['paused'] else 'active'}"
        for f in rows
    ))


async def pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = " ".join(context.args)
    if not name:
        await update.message.reply_text("Usage: /pause <name>")
        return
    friend = db.get_friend(name)
    if not friend:
        await update.message.reply_text(f"No friend named {name}.")
        return
    paused = not friend["paused"]
    db.set_paused(name, paused)
    await update.message.reply_text(f"{friend['name']} {'paused' if paused else 'resumed'}.")


async def remove(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = " ".join(context.args)
    if not name:
        await update.message.reply_text("Usage: /remove <name>")
        return
    friend = db.get_friend(name)
    if not friend:
        await update.message.reply_text(f"No friend named {name}.")
        return
    ready = db.ready_videos(friend["id"])
    db.remove_friend(name)
    for v in ready:
        delivery._drop_file(v)  # only if no other friend still has it ready
    try:
        await context.bot.close_forum_topic(chat_id=config.GROUP_CHAT_ID, message_thread_id=friend["topic_id"])
    except TelegramError as e:
        await update.message.reply_text(f"Removed {friend['name']}. (Couldn't close its topic: {e.message})")
        return
    await update.message.reply_text(f"Removed {friend['name']}.")


async def edit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = " ".join(context.args)
    if not name:
        await update.message.reply_text("Usage: /edit <name>")
        return ConversationHandler.END
    friend = db.get_friend(name)
    if not friend:
        await update.message.reply_text(f"No friend named {name}.")
        return ConversationHandler.END
    context.user_data["edit_name"] = friend["name"]
    await update.message.reply_text(f"New creators? (send - to keep: {_tags_str(friend['tags'])})")
    return EDIT_TAGS


async def edit_tags(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    tags = None
    if text != "-":
        tags = [t for t in re.split(r"[,\s]+", text) if t.strip().lstrip("#@")]
        if not tags:
            await update.message.reply_text("New creators? (send - to keep)")
            return EDIT_TAGS
    context.user_data["edit_tags"] = tags
    current = db.get_friend(context.user_data["edit_name"])["daily_count"]
    await update.message.reply_text(f"New videos per day? (1–5, send - to keep: {current})")
    return EDIT_COUNT


async def edit_count(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    count = None
    if text != "-":
        if not (text.isdigit() and 1 <= int(text) <= 5):
            await update.message.reply_text("New videos per day? (1–5, send - to keep)")
            return EDIT_COUNT
        count = int(text)
    name = context.user_data["edit_name"]
    db.update_friend(name, tags=context.user_data["edit_tags"], daily_count=count)
    f = db.get_friend(name)
    await update.message.reply_text(f"Updated {f['name']} · {_tags_str(f['tags'])} · {f['daily_count']}/day")
    return ConversationHandler.END


async def link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /link <url> <creator>")
        return
    await update.message.reply_text(await discovery.add_link(context.args[0], context.args[-1]))


async def runnow(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    job = context.args[:1]
    if job == ["prepare"]:
        await _quiet(update.message.reply_text("Preparing…"))
        res = await delivery.prepare_all()
        await update.message.reply_text(
            "Preloaded: " + ", ".join(f"{n} +{c}" for n, c in res.items()) if res else "Nothing to prepare."
        )
        return
    if job == ["delivery"]:
        res = await delivery.deliver_all(context.bot)
        jobs.save_last_delivery(res)
        await update.message.reply_text(
            "Delivered: " + ", ".join(f"{n} {c}" for n, c in res.items()) if res else "Nothing to deliver."
        )
        return
    if job == ["reminder"]:
        await update.message.reply_text(await jobs.reminder_now(context.bot, 1))
        return
    if job == ["rollover"]:  # closes today, so the midnight run skips it (rollover:<date> guard)
        await update.message.reply_text(jobs.close_day(delivery._today()) or "Today is already closed.")
        return
    if job != ["discovery"]:
        await update.message.reply_text("Usage: /runnow discovery|prepare|delivery|reminder|rollover")
        return
    tags = db.all_creators()
    if not tags:
        await update.message.reply_text("No creators yet. Use /addfriend.")
        return
    await _quiet(update.message.reply_text("Searching " + ", ".join("@" + t for t in tags) + " …"))
    n = await discovery.discover(tags)
    await update.message.reply_text(f"Done: {n} new videos.")


async def today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.list_friends()
    if not rows:
        await update.message.reply_text("No friends yet. Use /addfriend.")
        return
    date = delivery._today()
    lines = []
    for f in rows:
        day = db.get_day(f["id"], date)
        if f["paused"]:
            state = "⏸ paused"
        elif not day:
            state = "no videos today"
        elif day["done"]:
            state = "✅ done"
        else:
            state = f"{db.sent_count(f['id'], date)}/{f['daily_count']} sent"
        lines.append(f"{f['name']} · {state}")
    if db.get_setting(f"mute:{date}"):
        lines.append("🔕 Reminders muted tonight")
    await update.message.reply_text("\n".join(lines))


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.list_friends()
    if not rows:
        await update.message.reply_text("No friends yet. Use /addfriend.")
        return
    await update.message.reply_text("\n".join(f"{f['name']} · 🔥{f['streak']} · {db.total_sent(f['id'])} sent" for f in rows))


async def mute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    key = f"mute:{delivery._today()}"
    muted = not db.get_setting(key)
    db.set_setting(key, "1" if muted else "")  # "" reads as not muted
    await update.message.reply_text("🔕 Reminders muted for tonight." if muted else "🔔 Reminders back on for tonight.")


def _schedule_str():
    return " · ".join(f"{n} {t:%H:%M}" for n, t in zip(("discovery", "prepare"), jobs.schedule()[:2]))


async def settime(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text(f"Delivery {jobs.delivery_time():%H:%M} · {_schedule_str()}")
        return
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", context.args[0])
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        await update.message.reply_text("Usage: /settime HH:MM (24-hour, e.g. 19:00)")
        return
    db.set_setting("delivery_time", f"{int(m[1]):02d}:{m[2]}")
    jobs.register(context.application)
    await update.message.reply_text(f"🕖 Delivery set to {jobs.delivery_time():%H:%M} · {_schedule_str()}")


def _dur(td):
    """"2h 13m", "47m", "3d 2h"."""
    d, m = divmod(int(td.total_seconds()) // 60, 1440)
    h, m = divmod(m, 60)
    return f"{d}d {h}h" if d else f"{h}h {m}m" if h else f"{m}m"


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    now = datetime.now(config.TZ)
    started = context.bot_data["started"]
    upcoming = [j for j in context.application.job_queue.jobs() if j.next_t]
    if upcoming:
        j = min(upcoming, key=lambda j: j.next_t)
        nxt = f"Next: {j.name} at {j.next_t.astimezone(config.TZ):%H:%M} (in {_dur(j.next_t - now)})"
    else:
        nxt = "Next: nothing scheduled"
    rows = db.list_friends()
    paused = sum(1 for f in rows if f["paused"])
    await update.message.reply_text("\n".join([
        f"🟢 Online since {started:%H:%M} ({_dur(now - started)})",
        f"Schedule: {_schedule_str()} · delivery {jobs.delivery_time():%H:%M}",
        nxt,
        f"Friends: {len(rows) - paused} active · {paused} paused",
        f"Last delivery: {db.get_setting('last_delivery') or 'none yet'}",
    ]))


async def more(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args
    n = 1
    if args and args[-1].isdigit():
        n, args = int(args[-1]), args[:-1]
    name = " ".join(args)
    if not name or not 1 <= n <= 10:
        await update.message.reply_text("Usage: /more <name> [1-10]")
        return
    friend = db.get_friend(name)
    if not friend:
        await update.message.reply_text(f"No friend named {name}.")
        return
    preparing = not db.ready_videos(friend["id"])
    if preparing:
        await _quiet(update.message.reply_text("Preparing more videos…"))
    posted, refilled = await delivery.more(context.bot, friend, n)
    if preparing and refilled:
        await _quiet(update.message.reply_text(f"✅ Done preparing: {refilled} videos ready"))
    if not posted:
        await update.message.reply_text("No more videos right now.")
        return
    await update.message.reply_text(f"Sent {posted} more to {friend['name']}.")
    context.application.create_task(delivery.prepare_friend(friend))


async def skip_cb(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if update.effective_user.id != config.OWNER_ID:
        await query.answer()
        return
    await _quiet(query.answer())  # answer first: Telegram drops answers after ~15 s, uploads take longer
    delivery_id = int(query.data.split(":")[1])
    d = db.get_delivery(delivery_id)
    friend = d and db.get_friend_by_id(d["friend_id"])
    status = await delivery.skip(context.bot, delivery_id)
    if status == "ok":  # top up the preload without making the tap wait
        context.application.create_task(delivery.prepare_friend(friend))
    elif status != "Already skipped":  # "Already skipped" stays silent
        await _quiet(context.bot.send_message(
            chat_id=config.GROUP_CHAT_ID, message_thread_id=friend["topic_id"], text=status
        ))


async def done_cb(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if update.effective_user.id != config.OWNER_ID:
        await query.answer()
        return
    name = delivery.mark_done(int(query.data.split(":")[1]))
    await _quiet(query.answer("Already done" if name is None else "Marked done"))
    if name is None:
        return
    try:
        await query.edit_message_text(f"{name} · ✅ Sent", reply_markup=None)
    except TelegramError:
        log.exception("couldn't edit summary message")


async def sent_cb(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if update.effective_user.id != config.OWNER_ID:
        await query.answer()
        return
    await _quiet(query.answer())  # before mark_sent: it edits the summary (a Telegram call)
    if not await delivery.mark_sent(context.bot, int(query.data.split(":")[1])):
        return
    msg = query.message
    markup = InlineKeyboardMarkup([[msg.reply_markup.inline_keyboard[0][0]]])  # keep only Open in TikTok
    try:
        if msg.video:
            await query.edit_message_caption(caption=f"{msg.caption} · ✅ Sent", reply_markup=markup)
        else:  # link fallback card is a text message
            await query.edit_message_text(f"{msg.text} · ✅ Sent", reply_markup=markup)
    except TelegramError:
        log.exception("couldn't edit sent card")


sent_cb_handler = CallbackQueryHandler(sent_cb, pattern=r"^sent:\d+$")
skip_cb_handler = CallbackQueryHandler(skip_cb, pattern=r"^skip:\d+$")
done_cb_handler = CallbackQueryHandler(done_cb, pattern=r"^done:\d+$")
friends_cmd = CommandHandler("friends", friends, filters=OWNER)
runnow_cmd = CommandHandler("runnow", runnow, filters=OWNER)
more_cmd = CommandHandler("more", more, filters=OWNER)
mute_cmd = CommandHandler("mute", mute, filters=OWNER)
today_cmd = CommandHandler("today", today, filters=OWNER)
stats_cmd = CommandHandler("stats", stats, filters=OWNER)
status_cmd = CommandHandler("status", status, filters=OWNER)
settime_cmd = CommandHandler("settime", settime, filters=OWNER)
link_cmd = CommandHandler("link", link, filters=OWNER)
pause_cmd = CommandHandler("pause", pause, filters=OWNER)
remove_cmd = CommandHandler("remove", remove, filters=OWNER)
edit_conv = ConversationHandler(
    entry_points=[CommandHandler("edit", edit, filters=OWNER)],
    states={
        EDIT_TAGS: [MessageHandler(TEXT, edit_tags)],
        EDIT_COUNT: [MessageHandler(TEXT, edit_count)],
    },
    fallbacks=[CommandHandler("cancel", cancel, filters=OWNER)],
)

addfriend_conv = ConversationHandler(
    entry_points=[CommandHandler("addfriend", addfriend, filters=OWNER)],
    states={
        NAME: [MessageHandler(TEXT, got_name)],
        TAGS: [MessageHandler(TEXT, got_tags)],
        COUNT: [MessageHandler(TEXT, got_count)],
        STREAK: [MessageHandler(TEXT, got_streak)],
    },
    fallbacks=[CommandHandler("cancel", cancel, filters=OWNER)],
)
