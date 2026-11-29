# TikTok Streak Saver

A free Telegram bot that helps you keep TikTok streaks with your friends.

Every evening it finds the newest TikToks from the creators each friend likes, posts them as **playable videos** in that friend's own Telegram topic, and reminds you until you've shared them. You do the final share in the TikTok app yourself: TikTok has no API for sending DMs, and automating your account could get it banned.

```
18:00  finds new videos from each friend's creators
18:10  downloads a few for each friend (the "preload")
19:00  posts them in each friend's topic:
         🎬 [playable video]  @nba · 75.9K views
            [▶️ Open in TikTok] [🔄 Skip] [✅ Done]
         julius · 0/3 sent  [✅ Done]
21:00  🔔 reminder in General, only for friends you haven't finished
00:00  🌙 closes the day: done → streak +1, not done → streak 0
```

You watch a video, tap **▶️ Open in TikTok**, share it to your friend, then tap **✅ Done** on that card.

---

## What you need

- A computer that stays on while the bot runs. The steps below set it up on a **Mac**, where it starts by itself; other systems are covered at the end.
- **Python 3.12 or newer** (tested on 3.15).
- A **Telegram** account.
- No paid services, no TikTok login, no API keys besides your Telegram bot token.

---

## Setup (about 15 minutes)

### 1. Create your bot in Telegram
1. Open **@BotFather** in Telegram and send `/newbot`.
2. Pick a name, then a username ending in `bot`.
3. BotFather replies with a **token** under "Use this token to access the HTTP API". Keep it private.

### 2. Create your private group
1. Create a new Telegram group (just you is fine).
2. Open the group's settings → **Edit** → turn on **Topics**.
3. Add your bot to the group, then make it an **admin** with **Manage Topics** turned on.

### 3. Get the code
```bash
git clone https://github.com/JuliusNoelMiranda18/TIKTOK-STREAK-SAVER.git
cd TIKTOK-STREAK-SAVER
```

### 4. Install Python and the packages
On a Mac with [Homebrew](https://brew.sh), install Python if you don't have it:
```bash
brew install python
```
Then, inside the project folder:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 5. Add your settings
```bash
cp .env.example .env
```
Open `.env` and paste your bot token after `BOT_TOKEN=` (no quotes, no spaces). Leave the other two empty for now.

### 6. Find your user ID and group ID
Start the bot once by hand:
```bash
.venv/bin/python bot.py
```
- In a **private chat with your bot**, send `/id`. Copy the **User ID** into `.env` as `OWNER_ID=`.
- In **your group**, send `/id`. Copy the **Chat ID** (it starts with `-100`) into `.env` as `GROUP_CHAT_ID=`.

Stop the bot with **Ctrl+C**, then start it again so it reads the new values. Send `/start` in the private chat: it should reply **"Hi! You're the owner."** The bot only listens to you; anyone else gets no reply.

### 7. Add your first friend
In your group's **General** topic:
```
/addfriend
```
Answer the questions: name, the TikTok creators they like (usernames without `@`, e.g. `nba, houseofhighlights`), videos per day (1–5), and your current streak with them. A topic with their name appears.

Then try it right away instead of waiting for the evening:
```
/runnow discovery
/runnow prepare
/runnow delivery
```

---

## Run it all the time (Mac)

Stop the bot you started by hand (**Ctrl+C**), then run:
```bash
bin/bot-start
```
That installs it as a background service: it starts when you log in, restarts if it crashes, and keeps the Mac awake **while it's plugged in**. You get **🟢 Bot online** in Telegram each time it starts.

To use the commands from any folder, add the project's `bin` folder to your Terminal once (change the path if your project is somewhere else), then open a new Terminal window:
```bash
echo 'export PATH="$HOME/Desktop/TIKTOK-STREAK-SAVER/bin:$PATH"' >> ~/.zshrc
```

| Terminal command | What it does |
|---|---|
| `bot-start` | Start the bot (and install the service the first time) |
| `bot-stop` | Stop it until you run `bot-start` or log in again |
| `bot-status` | Running or stopped, plus the last 5 log lines |

- **Logs:** `logs/bot.log` (what the bot did) and `logs/launchd.log` (startup errors).
- **Keep the Mac plugged in and awake.** If it slept through delivery time, the missed videos arrive within about 10 minutes of waking.
- **Never run `bot.py` by hand while the service is running.** Two copies fight over Telegram and you'll see `Conflict` errors.

---

## Telegram commands

All commands work only for you (the owner). Send them in your group's General topic or in your private chat with the bot.

### Friends
| Command | What it does |
|---|---|
| `/addfriend` | Add a friend step by step: name → creators → videos per day → current streak. Creates their topic. |
| `/friends` | List everyone: `julius · @nba @houseofhighlights · 3/day · active` |
| `/edit <name>` | Change a friend's creators or videos per day (send `-` to keep a value) |
| `/pause <name>` | Pause a friend; send it again to resume |
| `/remove <name>` | Remove a friend and close their topic |
| `/cancel` | Stop `/addfriend` or `/edit` midway |

### Videos
| Command | What it does |
|---|---|
| `/more <name> [n]` | Send 1 (or up to 10) extra videos to a friend now |
| `/link <url> <creator>` | Add a TikTok link yourself to the pool |

### Day and streaks
| Command | What it does |
|---|---|
| `/today` | Who's done and who's left today |
| `/stats` | Each friend's streak 🔥 and total videos sent |
| `/mute` | Silence tonight's reminders; send again to turn them back on |
| `/settime HH:MM` | Change the delivery time (e.g. `/settime 20:30`); search and download move with it. `/settime` alone shows the schedule |
| `/status` | Is the bot alive? Uptime, schedule, next job, last delivery. No reply means it's stopped or the Mac is asleep |

### Run a step now (for testing)
| Command | What it does |
|---|---|
| `/runnow discovery` | Search the creators for new videos |
| `/runnow prepare` | Download each friend's preload |
| `/runnow delivery` | Post today's videos (posts a full set each time you run it) |
| `/runnow reminder` | Send the reminder now |
| `/runnow rollover` | Close today and update streaks (only once per day; later ✅ Done taps won't count) |

### Setup
| Command | What it does |
|---|---|
| `/id` | Show your user ID and the chat ID (works for anyone) |
| `/start` | Replies "Hi! You're the owner." if you're the owner |

### Buttons
| Button | Where | What it does |
|---|---|---|
| ▶️ Open in TikTok | each video | Opens that exact video in the TikTok app to share |
| 🔄 Skip | each video | Replaces it with another video right away |
| ✅ Done | each video | Marks that video as sent; the summary counts up |
| ✅ Done | the summary | Marks the whole day done for that friend |

---

## How videos are picked

- The bot reads each creator's **newest posts** (about 30 per run) and keeps them in a shared pool. A video already in the pool is never saved twice.
- Each friend has a **preload** of 2 × their videos per day, split evenly across their creators, always the newest ones. That's what makes Skip and `/more` instant.
- A friend never gets the same video twice.
- If the preload runs out, the bot posts "Preparing more videos…", searches deeper, then "✅ Done preparing".

---

## Other computers

The background service and `bot-*` commands are **Mac only**. On other systems you can still run the bot; keep the window open and the computer awake:

- **Linux:** follow steps 1–7 the same way, then run `.venv/bin/python bot.py`. To keep it running in the background, wrap that command in a systemd user service or `tmux`. (Not tested by this project.)
- **Windows:** install Python from python.org, then in the project folder run `py -m venv .venv`, `.venv\Scripts\pip install -r requirements.txt`, `copy .env.example .env`, and start it with `.venv\Scripts\python bot.py`. (Not tested by this project.)

---

## Troubleshooting

| You see | Why | Fix |
|---|---|---|
| `Conflict: terminated by other getUpdates request` | Two copies of the bot are running | Stop one. With the service: `bot-stop`, close any terminal running `bot.py`, then `bot-start` |
| `/start` gets no reply | `OWNER_ID` is wrong, or you edited `.env` without restarting | Check `/id`, fix `.env`, restart (`bot-stop` then `bot-start`) |
| `/status` gets no reply | The bot is stopped or the Mac is asleep | Wake the Mac, run `bot-status` / `bot-start` |
| A friend gets 0 videos | Their creators haven't been searched yet, or a username is wrong | `/runnow discovery`; check the log for `Unable to extract` and fix the name with `/edit` |
| `Message thread not found` | That friend's topic was deleted | `/remove` the friend and add them again |
| `Operation not permitted` in `logs/launchd.log` | macOS blocked access to the Desktop folder | Allow it in System Settings → Privacy & Security → Files and Folders, or move the project out of Desktop |

---

## For developers

- Run the tests: `.venv/bin/python -m pytest tests -q`
- Code: `bot.py` (entry point), `app/` (`config`, `db`, `handlers`, `discovery`, `downloader`, `matcher`, `delivery`, `jobs`).
- Data lives in `data/streak.db` (SQLite) and is never committed, along with `.env`, `tmp/` and `logs/`.
- Video search uses public TikTok creator pages via `yt-dlp`. TikTok can change or block this at any time.
