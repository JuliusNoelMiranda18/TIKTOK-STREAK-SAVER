import pytest

from app import config, db


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()


def test_init_db_creates_tables(tmp_db):
    with db._connect() as conn:
        names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"friends", "videos", "deliveries", "days", "settings"} <= names


def test_add_and_list_friend(tmp_db):
    db.add_friend("Mark", ["NBA", "#lakers"], 2, 42)
    friends = db.list_friends()
    assert len(friends) == 1
    f = friends[0]
    assert f["name"] == "Mark"
    assert f["tags"] == ["nba", "lakers"]
    assert f["daily_count"] == 2
    assert f["topic_id"] == 42


def test_paused_friend_excluded(tmp_db):
    db.add_friend("Mark", ["nba"], 2, 42)
    db.set_paused("Mark", True)
    assert [f["name"] for f in db.list_friends(include_paused=False)] == []
    assert [f["name"] for f in db.list_friends()] == ["Mark"]
