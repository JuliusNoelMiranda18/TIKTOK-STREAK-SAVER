from itertools import zip_longest

from app import db


def pick(friend, n):
    """The n newest unused videos across all the friend's creators (no round-robin)."""
    if n <= 0 or not friend["tags"]:
        return []
    return db.unused_videos(friend["id"], friend["tags"])[:n]


def preload_size(friend):
    return 2 * friend["daily_count"]


def preload_order(friend, candidates):
    """Round-robin over the friend's creators (tag order), each newest first; a creator that runs out drops out.
    Candidates from creators the friend no longer follows are left out."""
    by_tag = {t: [] for t in friend["tags"]}
    for v in sorted(candidates, key=lambda v: int(v["tiktok_id"]), reverse=True):
        if v["tag"] in by_tag:
            by_tag[v["tag"]].append(v)
    return [v for row in zip_longest(*by_tag.values()) for v in row if v is not None]
