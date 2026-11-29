import pytest

from app import config, db, matcher


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()


def _vid(tiktok_id, tag):
    return {"tiktok_id": str(tiktok_id), "url": f"https://t.example/{tiktok_id}", "tag": tag,
            "author": "a", "caption": "c", "views": 1}


def test_pick_no_repeats_and_mixes_tags(tmp_db):
    fid = db.add_friend("Mark", ["nba", "lakers"], 3, 1)
    db.save_videos([_vid(101, "nba"), _vid(104, "lakers"), _vid(105, "nba"), _vid(102, "lakers")])
    friend = db.get_friend_by_id(fid)

    picked = matcher.pick(friend, 3)
    assert [v["tiktok_id"] for v in picked] == ["105", "104", "102"]
    assert {v["tag"] for v in picked} == {"nba", "lakers"}

    db.add_delivery(fid, picked[0]["id"], "2026-01-01", "delivered")
    again = matcher.pick(friend, 3)
    assert picked[0]["id"] not in {v["id"] for v in again}
