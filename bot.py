from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from app import config, db, handlers


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        f"User ID: {update.effective_user.id}\nChat ID: {update.effective_chat.id}"
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id == config.OWNER_ID:
        await update.message.reply_text("Hi! You're the owner.")


def main() -> None:
    db.init_db()
    app = Application.builder().token(config.BOT_TOKEN).build()
    app.add_handler(handlers.addfriend_conv)
    app.add_handler(handlers.edit_conv)
    app.add_handler(handlers.friends_cmd)
    app.add_handler(handlers.pause_cmd)
    app.add_handler(handlers.remove_cmd)
    app.add_handler(handlers.link_cmd)
    app.add_handler(handlers.runnow_cmd)
    app.add_handler(handlers.more_cmd)
    app.add_handler(handlers.skip_cb_handler)
    app.add_handler(handlers.done_cb_handler)
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CommandHandler("start", start))
    app.run_polling()


if __name__ == "__main__":
    main()
