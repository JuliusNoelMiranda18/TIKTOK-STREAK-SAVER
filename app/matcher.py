from app import db


def pick(friend, n):
    """The n newest unused videos across all the friend's creators (no round-robin)."""
    if n <= 0 or not friend["tags"]:
        return []
    return db.unused_videos(friend["id"], friend["tags"])[:n]


def preload_size(friend):
    return 2 * friend["daily_count"]
