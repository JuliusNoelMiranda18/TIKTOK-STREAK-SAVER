import logging
import os
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from app import config, db, handlers, jobs

log = logging.getLogger("bot")


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        f"User ID: {update.effective_user.id}\nChat ID: {update.effective_chat.id}"
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id == config.OWNER_ID:
        await update.message.reply_text("Hi! You're the owner.")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("update failed", exc_info=context.error)
    if not isinstance(update, Update) or not update.effective_user or update.effective_user.id != config.OWNER_ID:
        return
    text = f"Command failed: {context.error}"
    try:
        if update.callback_query:
            await update.callback_query.answer(text[:200])
        elif update.effective_message:
            await update.effective_message.reply_text(text)
    except Exception:
        log.exception("couldn't report the error to the owner")


async def post_init(app: Application) -> None:
    if not config.OWNER_ID:
        log.warning("OWNER_ID not set, no online message")
        return
    try:
        await app.bot.send_message(config.OWNER_ID, "🟢 Bot online")
    except Exception:
        log.exception("couldn't send the online message")


def setup_logging() -> None:
    os.makedirs("logs", exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            RotatingFileHandler("logs/bot.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
        ],
    )
    for name in ("httpx", "apscheduler"):
        logging.getLogger(name).setLevel(logging.WARNING)


def main() -> None:
    setup_logging()
    db.init_db()
    # Telegram can answer late; uploads are 6-20 MB. Defaults (5 s) aborted commands.
    app = (
        Application.builder().token(config.BOT_TOKEN)
        .read_timeout(30).write_timeout(30).connect_timeout(15).media_write_timeout(120)
        .post_init(post_init).build()
    )
    app.bot_data["started"] = datetime.now(config.TZ)
    app.add_handler(handlers.addfriend_conv)
    app.add_handler(handlers.edit_conv)
    app.add_handler(handlers.friends_cmd)
    app.add_handler(handlers.pause_cmd)
    app.add_handler(handlers.remove_cmd)
    app.add_handler(handlers.link_cmd)
    app.add_handler(handlers.runnow_cmd)
    app.add_handler(handlers.more_cmd)
    app.add_handler(handlers.mute_cmd)
    app.add_handler(handlers.settime_cmd)
    app.add_handler(handlers.today_cmd)
    app.add_handler(handlers.stats_cmd)
    app.add_handler(handlers.status_cmd)
    app.add_handler(handlers.skip_cb_handler)
    app.add_handler(handlers.done_cb_handler)
    app.add_handler(handlers.sent_cb_handler)
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CommandHandler("start", start))
    app.add_error_handler(on_error)
    jobs.register(app)
    app.run_polling()


if __name__ == "__main__":
    main()
