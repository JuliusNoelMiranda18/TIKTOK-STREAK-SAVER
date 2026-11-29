import os
import sqlite3
from contextlib import closing

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS friends (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    tags TEXT NOT NULL DEFAULT '',
    daily_count INTEGER NOT NULL,
    topic_id INTEGER,
    paused INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY,
    tiktok_id TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL,
    tag TEXT,
    author TEXT,
    caption TEXT,
    views INTEGER,
    source TEXT NOT NULL DEFAULT 'auto',
    fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY,
    friend_id INTEGER NOT NULL,
    video_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ready',
    tg_file_id TEXT,
    message_id INTEGER
);
CREATE TABLE IF NOT EXISTS days (
    friend_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    muted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (friend_id, date)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def _connect():
    # Reads config.DB_PATH at call time so tests can monkeypatch it.
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    with closing(_connect()) as conn, conn:
        conn.executescript(SCHEMA)


def _tags_csv(tags):
    cleaned = (t.strip().lstrip("#@").strip().lower() for t in tags)
    return ",".join(t for t in cleaned if t)


def _friend(row):
    if row is None:
        return None
    d = dict(row)
    d["tags"] = d["tags"].split(",") if d["tags"] else []
    return d


def add_friend(name, tags, daily_count, topic_id, streak=0):
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO friends (name, tags, daily_count, topic_id, streak) VALUES (?, ?, ?, ?, ?)",
            (name, _tags_csv(tags), daily_count, topic_id, streak),
        )
        return cur.lastrowid


def list_friends(include_paused=True):
    sql = "SELECT * FROM friends" + ("" if include_paused else " WHERE paused = 0") + " ORDER BY id"
    with closing(_connect()) as conn:
        return [_friend(r) for r in conn.execute(sql)]


def all_creators(include_paused=True):
    return sorted({t for f in list_friends(include_paused) for t in f["tags"] if t})


def get_friend(name):
    with closing(_connect()) as conn:
        return _friend(conn.execute("SELECT * FROM friends WHERE name = ?", (name,)).fetchone())


def get_friend_by_id(friend_id):
    with closing(_connect()) as conn:
        return _friend(conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone())


def update_friend(name, tags=None, daily_count=None):
    fields = {}
    if tags is not None:
        fields["tags"] = _tags_csv(tags)
    if daily_count is not None:
        fields["daily_count"] = daily_count
    if not fields:
        return False
    sets = ", ".join(f"{k} = ?" for k in fields)
    with closing(_connect()) as conn, conn:
        cur = conn.execute(f"UPDATE friends SET {sets} WHERE name = ?", (*fields.values(), name))
        return cur.rowcount > 0


def set_paused(name, paused):
    with closing(_connect()) as conn, conn:
        cur = conn.execute("UPDATE friends SET paused = ? WHERE name = ?", (int(paused), name))
        return cur.rowcount > 0


def remove_friend(name):
    friend = get_friend(name)
    if friend:
        # Also drop its rows: SQLite reuses the id, so a new friend would inherit them.
        fid = friend["id"]
        with closing(_connect()) as conn, conn:
            conn.execute("DELETE FROM friends WHERE id = ?", (fid,))
            conn.execute("DELETE FROM deliveries WHERE friend_id = ?", (fid,))
            conn.execute("DELETE FROM days WHERE friend_id = ?", (fid,))
            conn.execute("DELETE FROM settings WHERE key LIKE ?", (f"summary:{fid}:%",))
    return friend


def save_videos(videos):
    with closing(_connect()) as conn, conn:
        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO videos (tiktok_id, url, tag, author, caption, views, source)"
            " VALUES (:tiktok_id, :url, :tag, :author, :caption, :views, :source)",
            [{"source": "auto", **v} for v in videos],
        )
        return conn.total_changes - before


def unused_videos(friend_id, tags):
    # "Used" = any deliveries row for this friend, whatever its status.
    if not tags:
        return []
    marks = ",".join("?" * len(tags))
    sql = (
        f"SELECT * FROM videos WHERE tag IN ({marks})"
        " AND id NOT IN (SELECT video_id FROM deliveries WHERE friend_id = ?)"
        " ORDER BY CAST(tiktok_id AS INTEGER) DESC"
    )
    with closing(_connect()) as conn:
        return [dict(r) for r in conn.execute(sql, (*tags, friend_id))]


def ready_videos(friend_id):
    # Ready deliveries joined with their video; "id" is the video id, "delivery_id" the row.
    sql = (
        "SELECT v.*, d.id AS delivery_id FROM deliveries d JOIN videos v ON v.id = d.video_id"
        " WHERE d.friend_id = ? AND d.status = 'ready'"
        " ORDER BY CAST(v.tiktok_id AS INTEGER) DESC"
    )
    with closing(_connect()) as conn:
        return [dict(r) for r in conn.execute(sql, (friend_id,))]


def add_delivery(friend_id, video_id, date, status):
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO deliveries (friend_id, video_id, date, status) VALUES (?, ?, ?, ?)",
            (friend_id, video_id, date, status),
        )
        return cur.lastrowid


def delete_delivery(delivery_id):
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM deliveries WHERE id = ?", (delivery_id,))


def get_delivery(delivery_id):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
        return dict(row) if row else None


def set_status(delivery_id, status):
    with closing(_connect()) as conn, conn:
        conn.execute("UPDATE deliveries SET status = ? WHERE id = ?", (status, delivery_id))


def mark_delivered(delivery_id, tg_file_id, message_id, date=None):
    # date = post date, so "posted/sent today" can be counted; None keeps the prepare date.
    with closing(_connect()) as conn, conn:
        conn.execute(
            "UPDATE deliveries SET status = 'delivered', tg_file_id = ?, message_id = ?,"
            " date = COALESCE(?, date) WHERE id = ?",
            (tg_file_id, message_id, date, delivery_id),
        )


def sent_count(friend_id, date):
    with closing(_connect()) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM deliveries WHERE friend_id = ? AND date = ? AND status = 'sent'",
            (friend_id, date),
        ).fetchone()[0]


def get_day(friend_id, date):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT * FROM days WHERE friend_id = ? AND date = ?", (friend_id, date)).fetchone()
        return dict(row) if row else None


def total_sent(friend_id):
    with closing(_connect()) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM deliveries WHERE friend_id = ? AND status = 'sent'", (friend_id,)
        ).fetchone()[0]


def get_setting(key):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None


def set_setting(key, value):
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))


def ensure_day(friend_id, date):
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO days (friend_id, date) VALUES (?, ?)", (friend_id, date))


def is_done(friend_id, date):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT done FROM days WHERE friend_id = ? AND date = ?", (friend_id, date)).fetchone()
        return bool(row and row["done"])


def mark_done(friend_id, date):
    # Done marks the friend's delivered videos as sent.
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO days (friend_id, date, done) VALUES (?, ?, 1)"
            " ON CONFLICT(friend_id, date) DO UPDATE SET done = 1",
            (friend_id, date),
        )
        conn.execute("UPDATE deliveries SET status = 'sent' WHERE friend_id = ? AND status = 'delivered'", (friend_id,))


def ready_count(video_id):
    # Friends still waiting on this video; tmp file is shared between them.
    with closing(_connect()) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM deliveries WHERE video_id = ? AND status = 'ready'", (video_id,)
        ).fetchone()[0]


def pending_friends(date):
    # No days row = nothing delivered that day, so nothing to remind about.
    sql = (
        "SELECT f.* FROM friends f JOIN days d ON d.friend_id = f.id"
        " WHERE d.date = ? AND d.done = 0 AND d.muted = 0 AND f.paused = 0 ORDER BY f.id"
    )
    with closing(_connect()) as conn:
        return [_friend(r) for r in conn.execute(sql, (date,))]


def rollover(date):
    # Guard insert + streak updates share one transaction, so a date is closed at most once.
    with closing(_connect()) as conn, conn:
        if not conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, '1')", (f"rollover:{date}",)).rowcount:
            return []
        rows = conn.execute(
            "SELECT f.id, f.name, f.streak, d.done FROM friends f JOIN days d ON d.friend_id = f.id"
            " WHERE d.date = ? AND f.paused = 0 ORDER BY f.id",
            (date,),
        ).fetchall()
        out = []
        for r in rows:
            streak = r["streak"] + 1 if r["done"] else 0
            conn.execute("UPDATE friends SET streak = ? WHERE id = ?", (streak, r["id"]))
            out.append({"name": r["name"], "streak": streak, "done": bool(r["done"])})
        return out
