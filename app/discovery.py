import asyncio
import logging

import yt_dlp
from TikTokApi import TikTokApi

from app import db

log = logging.getLogger("discovery")


async def _fetch(api, tag, per_tag):
    videos = []
    async for v in api.hashtag(name=tag).videos(count=per_tag):
        d = v.as_dict
        author = d.get("author")
        author = author.get("uniqueId") if isinstance(author, dict) else author
        stats = d.get("statsV2") or d.get("stats") or {}
        videos.append({
            "tiktok_id": str(v.id),
            "url": f"https://www.tiktok.com/@{author}/video/{v.id}",
            "tag": tag,
            "author": author,
            "caption": d.get("desc"),
            "views": int(stats.get("playCount") or 0),
        })
    return videos


async def discover(tags, per_tag=30):
    tags = [t.strip().lstrip("#").strip().lower() for t in tags]
    found = []
    try:
        async with TikTokApi() as api:
            await api.create_sessions(num_sessions=1)  # launches a Playwright browser
            for tag in filter(None, tags):
                try:
                    found += await _fetch(api, tag, per_tag)
                except Exception:
                    log.exception("discovery failed for tag %r", tag)
    except Exception:
        log.exception("discovery could not start TikTokApi")
    return db.save_videos(found) if found else 0


async def add_link(url, tag):
    tag = tag.strip().lstrip("#").strip().lower()
    if not tag:
        return "Usage: /link <url> <tag>"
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
    return f"Added to #{tag}" if saved else "Already in pool"
