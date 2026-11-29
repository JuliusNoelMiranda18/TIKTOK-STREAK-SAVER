# TikTok Streak Saver

A Telegram bot that finds TikToks by hashtag for each friend and posts them as playable videos in that friend's topic.
It reminds you until each friend is marked Done; you share the videos in TikTok yourself.

## First-time setup

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # then fill in BOT_TOKEN, OWNER_ID, GROUP_CHAT_ID
```

## Run on your Mac

- `bin/bot-start`: starts the bot in the background. It starts again at login and restarts if it crashes.
- `bin/bot-stop`: stops it until the next login (or the next `bin/bot-start`).
- `bin/bot-status`: running or stopped, plus the last 5 log lines.
- Logs: `logs/bot.log` (the bot) and `logs/launchd.log` (startup errors).
- Keep the Mac on power: the bot keeps it awake only while it's plugged in. If it slept through the delivery time, the missed videos arrive within about 10 minutes of waking.
- macOS may ask for access to the Desktop folder. If the log shows "Operation not permitted", allow it in System Settings → Privacy & Security → Files and Folders, or move the project out of Desktop.
