import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app import config, db, delivery


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "TMP_DIR", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    db.init_db()


def _vid(tiktok_id):
    return {"tiktok_id": str(tiktok_id), "url": f"https://t.example/{tiktok_id}", "tag": "nba",
            "author": "a", "caption": "c", "views": 10}


def _delivery(fid, tiktok_id, status):
    db.save_videos([_vid(tiktok_id)])
    with db._connect() as conn:
        vid = conn.execute("SELECT id FROM videos WHERE tiktok_id = ?", (str(tiktok_id),)).fetchone()["id"]
    return db.add_delivery(fid, vid, delivery._today(), status)


def test_skip_marks_skipped_and_returns_replacement(tmp_db):
    fid = db.add_friend("Mark", ["nba"], 1, 7)
    delivered_id = _delivery(fid, 100, "delivered")
    db.mark_delivered(delivered_id, "old", 55)
    ready_id = _delivery(fid, 90, "ready")
    delivery._file("90").write_bytes(b"fake mp4")

    bot = AsyncMock()
    bot.send_video.return_value = MagicMock(message_id=99, video=MagicMock(file_id="fid"))

    assert asyncio.run(delivery.skip(bot, delivered_id)) == "ok"
    assert db.get_delivery(delivered_id)["status"] == "skipped"
    bot.delete_message.assert_called_once()
    bot.send_video.assert_called_once()
    assert db.get_delivery(ready_id)["status"] == "delivered"

    assert asyncio.run(delivery.skip(bot, delivered_id)) == "Already skipped"


def test_done_marks_day_done(tmp_db):
    fid = db.add_friend("Mark", ["nba"], 2, 7)
    d1 = _delivery(fid, 100, "delivered")
    d2 = _delivery(fid, 99, "delivered")
    r = _delivery(fid, 98, "ready")

    assert delivery.mark_done(fid) == "Mark"
    assert db.is_done(fid, delivery._today())
    assert db.get_delivery(d1)["status"] == "sent"
    assert db.get_delivery(d2)["status"] == "sent"
    assert db.get_delivery(r)["status"] == "ready"
    assert delivery.mark_done(fid) is None
