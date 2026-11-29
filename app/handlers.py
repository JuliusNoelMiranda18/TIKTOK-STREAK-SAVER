import re
import sqlite3

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import CommandHandler, ContextTypes, ConversationHandler, MessageHandler, filters

from app import config, db

# Empty when OWNER_ID is None; allow_empty=False (default) then lets nobody through.
OWNER = filters.User(user_id=config.OWNER_ID)
TEXT = filters.TEXT & ~filters.COMMAND & OWNER

NAME, TAGS, COUNT = range(3)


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
    await update.message.reply_text("Hashtags? (comma separated, e.g. nba, lakers)")
    return TAGS


async def got_tags(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    tags = [t for t in re.split(r"[,\s]+", update.message.text) if t.strip().lstrip("#")]
    if not tags:
        await update.message.reply_text("Hashtags? (comma separated, e.g. nba, lakers)")
        return TAGS
    context.user_data["tags"] = tags
    await update.message.reply_text("Videos per day? (1–5)")
    return COUNT


async def got_count(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if not (text.isdigit() and 1 <= int(text) <= 5):
        await update.message.reply_text("Videos per day? (1–5)")
        return COUNT
    count = int(text)
    name, tags = context.user_data["name"], context.user_data["tags"]
    try:
        topic = await context.bot.create_forum_topic(chat_id=config.GROUP_CHAT_ID, name=name)
    except TelegramError as e:
        await update.message.reply_text(f"Couldn't create topic: {e.message}")
        return ConversationHandler.END
    try:
        db.add_friend(name, tags, count, topic.message_thread_id)
    except sqlite3.IntegrityError:
        await update.message.reply_text(f"{name} already exists.")
        return ConversationHandler.END
    await context.bot.send_message(
        chat_id=config.GROUP_CHAT_ID,
        message_thread_id=topic.message_thread_id,
        text=f"Videos for {name} will appear here.",
    )
    saved = db.get_friend(name)["tags"]
    await update.message.reply_text(f"Added {name} · {' '.join('#' + t for t in saved)} · {count}/day")
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END


addfriend_conv = ConversationHandler(
    entry_points=[CommandHandler("addfriend", addfriend, filters=OWNER)],
    states={
        NAME: [MessageHandler(TEXT, got_name)],
        TAGS: [MessageHandler(TEXT, got_tags)],
        COUNT: [MessageHandler(TEXT, got_count)],
    },
    fallbacks=[CommandHandler("cancel", cancel, filters=OWNER)],
)
