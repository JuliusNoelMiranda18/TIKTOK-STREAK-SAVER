import asyncio
from unittest.mock import AsyncMock

import pytest

from app import config, db, delivery, jobs

DATE = "2026-11-29"


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()


def _vid_id(tiktok_id):
    db.save_videos([{"tiktok_id": str(tiktok_id), "url": f"https://t.example/{tiktok_id}", "tag": "nba",
                     "author": "a", "caption": "c", "views": 10}])
    with db._connect() as conn:
        return conn.execute("SELECT id FROM videos WHERE tiktok_id = ?", (str(tiktok_id),)).fetchone()["id"]


def _streak(name):
    return db.get_friend(name)["streak"]


def test_reminder_lists_only_pending_friends(tmp_db, monkeypatch):
    monkeypatch.setattr(delivery, "_today", lambda: DATE)
    a = db.add_friend("A", ["nba"], 1, 1)
    b = db.add_friend("B", ["nba"], 1, 2)
    db.add_friend("C", ["nba"], 1, 3)
    d = db.add_friend("D", ["nba"], 1, 4)
    db.set_paused("D", True)
    db.ensure_day(a, DATE)
    db.mark_done(b, DATE)
    db.ensure_day(d, DATE)

    bot = AsyncMock()
    assert asyncio.run(jobs.reminder_now(bot, 1)) == "Reminder sent."
    bot.send_message.assert_called_once_with(config.GROUP_CHAT_ID, "🔔 Still to send: A")

    db.set_setting(f"mute:{DATE}", "1")
    assert asyncio.run(jobs.reminder_now(bot, 1)) == "🔕 Reminders are muted tonight."
    assert bot.send_message.call_count == 1


def test_rollover_updates_streaks(tmp_db):
    ids = {}
    for name, streak in (("A", 2), ("B", 5), ("C", 4), ("D", 3)):
        ids[name] = db.add_friend(name, ["nba"], 1, 1)
        with db._connect() as conn:
            conn.execute("UPDATE friends SET streak = ? WHERE id = ?", (streak, ids[name]))
    db.set_paused("D", True)
    db.mark_done(ids["A"], DATE)
    db.ensure_day(ids["B"], DATE)
    db.mark_done(ids["D"], DATE)

    db.rollover(DATE)
    assert [_streak(n) for n in "ABCD"] == [3, 0, 4, 3]

    assert db.rollover(DATE) == []
    assert [_streak(n) for n in "ABCD"] == [3, 0, 4, 3]


def test_rollover_keeps_preload(tmp_db):
    fid = db.add_friend("A", ["nba"], 1, 1)
    ready_id = db.add_delivery(fid, _vid_id(100), DATE, "ready")
    delivered_id = db.add_delivery(fid, _vid_id(90), DATE, "delivered")
    db.ensure_day(fid, DATE)

    db.rollover(DATE)

    assert db.get_delivery(ready_id)["status"] == "ready"
    assert db.get_delivery(delivered_id)["status"] == "delivered"
