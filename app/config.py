import os
import sys
from datetime import time
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    sys.exit("BOT_TOKEN is missing. Copy .env.example to .env and set it.")

# Empty until the owner gets them via /id after first run.
OWNER_ID = int(os.getenv("OWNER_ID") or 0) or None
GROUP_CHAT_ID = int(os.getenv("GROUP_CHAT_ID") or 0) or None

TZ = ZoneInfo("Asia/Manila")
DISCOVERY_TIME = time(18, 0, tzinfo=TZ)
PREPARE_TIME = time(18, 10, tzinfo=TZ)
DELIVERY_TIME = time(19, 0, tzinfo=TZ)
REMINDER_TIMES = [time(21, 0, tzinfo=TZ), time(22, 30, tzinfo=TZ), time(23, 30, tzinfo=TZ)]
ROLLOVER_TIME = time(0, 0, tzinfo=TZ)

DB_PATH = "data/streak.db"
TMP_DIR = "tmp"
DEFAULT_VIDEOS_PER_DAY = 2
