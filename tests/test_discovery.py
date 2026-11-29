import asyncio

import pytest

from app import config, db, discovery


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()


def _count():
    with db._connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]


def test_discover_saves_and_dedups(tmp_db, monkeypatch):
    videos = [
        {"tiktok_id": str(i), "url": f"https://www.tiktok.com/@nba/video/{i}", "tag": "nba",
         "author": "nba", "caption": f"clip {i}", "views": 10 * i}
        for i in (1, 2)
    ]
    monkeypatch.setattr(discovery, "_fetch_creator", lambda creator, per_creator: videos)

    assert asyncio.run(discovery.discover(["@NBA"])) == 2
    assert _count() == 2
    assert asyncio.run(discovery.discover(["@NBA"])) == 0
    assert _count() == 2


def test_add_manual_link(tmp_db, monkeypatch):
    class FakeYDL:
        def __init__(self, opts):
            pass

        def extract_info(self, url, download=False):
            return {"id": "777", "uploader": "alice", "description": "hi", "view_count": 5}

    monkeypatch.setattr(discovery.yt_dlp, "YoutubeDL", FakeYDL)
    url = "https://www.tiktok.com/@alice/video/777"

    assert asyncio.run(discovery.add_link(url, "nba")) == "Added to @nba"
    with db._connect() as conn:
        row = conn.execute("SELECT * FROM videos WHERE tiktok_id = '777'").fetchone()
    assert row["source"] == "manual"
    assert asyncio.run(discovery.add_link(url, "nba")) == "Already in pool"
