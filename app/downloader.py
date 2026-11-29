import logging
from pathlib import Path

import yt_dlp

from app import config

log = logging.getLogger("downloader")

MAX_BYTES = 50 * 1024 * 1024  # Telegram bot upload limit
# H.264 mp4 plays inline in Telegram; H.265 often does not.
FORMAT = "best[vcodec^=h264][ext=mp4]/best[vcodec^=avc][ext=mp4]/best[ext=mp4]/best"


def download(url: str, tiktok_id: str) -> str | None:
    try:
        tmp = Path(config.TMP_DIR)
        tmp.mkdir(parents=True, exist_ok=True)
        path = tmp / f"{tiktok_id}.mp4"
        if path.exists():
            return str(path)
        opts = {
            "quiet": True,
            "noprogress": True,
            "noplaylist": True,
            "outtmpl": str(tmp / f"{tiktok_id}.%(ext)s"),
            "format": FORMAT,
            "max_filesize": MAX_BYTES,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        return str(path) if path.exists() else None
    except Exception:
        log.exception("download failed for %s", url)
        return None
