import asyncio
import logging

import yt_dlp

from app import db

log = logging.getLogger("discovery")


def _fetch_creator(creator, per_creator):
    opts = {"quiet": True, "extract_flat": True, "playlistend": per_creator, "skip_download": True}
    info = yt_dlp.YoutubeDL(opts).extract_info(f"https://www.tiktok.com/@{creator}", download=False)
    return [{
        "tiktok_id": str(e["id"]),
        "url": f"https://www.tiktok.com/@{creator}/video/{e['id']}",
        "tag": creator,
        "author": e.get("uploader") or creator,
        "caption": e.get("title") or e.get("description"),
        "views": int(e.get("view_count") or 0),
    } for e in info["entries"]]


async def discover(creators, per_creator=30):
    found = []
    for c in creators:
        c = c.strip().lstrip("#@").strip().lower()
        if not c:
            continue
        try:
            found += await asyncio.to_thread(_fetch_creator, c, per_creator)
        except Exception:
            log.exception("discovery failed for creator %r", c)
    try:
        return db.save_videos(found) if found else 0
    except Exception:
        log.exception("discovery could not save videos")
        return 0


async def add_link(url, tag):
    tag = tag.strip().lstrip("#@").strip().lower()
    if not tag:
        return "Usage: /link <url> <creator>"
    try:
        opts = {"quiet": True, "skip_download": True}
        info = await asyncio.to_thread(yt_dlp.YoutubeDL(opts).extract_info, url, download=False)
        vid = str(info["id"])
        author = info.get("uploader") or info.get("uploader_id")
        saved = db.save_videos([{
            "tiktok_id": vid,
            "url": f"https://www.tiktok.com/@{author}/video/{vid}" if author else url,
            "tag": tag,
            "author": author,
            "caption": info.get("description"),
            "views": int(info.get("view_count") or 0),
            "source": "manual",
        }])
    except Exception:
        log.exception("add_link failed for %r", url)
        return "Couldn't read that link."
    return f"Added to @{tag}" if saved else "Already in pool"
